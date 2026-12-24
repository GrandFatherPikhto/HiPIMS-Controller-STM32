"""In-process HiPIMS device simulator for GUI development without hardware.

Mirrors the firmware side: GET/DATA, SET/OK|ERR, MODE/STATE, RESET/STATE,
STATUS/STATE, PING/OK, strict payload lengths and the shared register ranges.
"""

from __future__ import annotations

import struct

from .protocol import (
    DATA,
    ERR,
    ERR_FORMAT,
    ERR_RANGE,
    ERR_UNKNOWN,
    GET,
    MODE,
    OK,
    PING,
    RESET,
    SET,
    STATE,
    STATUS,
    FrameParser,
    build_frame,
    ch_delay,
    ch_enable,
    ch_width,
    DELAY_MAX,
    DELAY_MIN,
    NUM_REGS,
    PROBE_CHANNELS,
    REG_ANODE_DELAY,
    REG_LEGA_ENABLE,
    REG_LEGB_DELAY,
    REG_PERIOD,
    parse_state,
    pack_mode,
    pack_set,
    parse_data,
    value_valid,
)


class SimHipims:
    def __init__(self) -> None:
        self.registers: dict[int, int] = {addr: 0 for addr in range(NUM_REGS)}
        self.registers[REG_LEGA_ENABLE] = 1  # storage_init default
        self.mode = 0
        self.ready = True
        self.settings_ok = True
        self.fault_a = False
        self.fault_b = False
        self.tx_failures = 0
        self.nack_count = 0
        self.reboots = 0
        self.losses = 0
        self._parser = FrameParser()
        self.last_set = None
        self.set_count = 0
        self.set_log: list[tuple[int, int]] = []
        self.mode_count = 0

    def _status_payload(self) -> bytes:
        head = bytes((self.mode, int(self.ready), int(self.settings_ok),
                      int(self.fault_a), int(self.fault_b)))
        return head + struct.pack("<4H", self.tx_failures, self.nack_count,
                                  self.reboots, self.losses)

    def _is_delay(self, addr: int) -> bool:
        if addr in (REG_LEGB_DELAY, REG_ANODE_DELAY):
            return True
        for ch in range(PROBE_CHANNELS):
            if addr == ch_delay(ch):
                return True
        return False

    def _refresh_settings(self) -> None:
        self.settings_ok = all(
            DELAY_MIN <= self.registers.get(a, 0) <= DELAY_MAX
            for a in range(REG_PERIOD, NUM_REGS) if self._is_delay(a)
        )

    def _state_reply(self) -> bytes:
        return build_frame(STATE, self._status_payload())

    def _handle(self, frame_type: int, payload: bytes) -> bytes:
        if frame_type == PING:
            if len(payload) != 0:
                return build_frame(ERR, bytes((PING, ERR_FORMAT)))
            return build_frame(OK, bytes((PING,)))
        if frame_type == STATUS:
            if len(payload) != 0:
                return build_frame(ERR, bytes((STATUS, ERR_FORMAT)))
            self._refresh_settings()
            return self._state_reply()
        if frame_type == GET:
            if len(payload) != 0:
                return build_frame(ERR, bytes((GET, ERR_FORMAT)))
            self._refresh_settings()
            body = self._status_payload()
            for addr in range(REG_PERIOD, NUM_REGS):
                body += struct.pack("<i", self.registers.get(addr, 0))
            return build_frame(DATA, body)
        if frame_type == RESET:
            if len(payload) != 0:
                return build_frame(ERR, bytes((RESET, ERR_FORMAT)))
            self._refresh_settings()
            if not self.settings_ok:
                self.mode = 0
            return self._state_reply()
        if frame_type == MODE:
            if len(payload) != 1 or payload[0] > 2:
                return build_frame(ERR, bytes((MODE, ERR_FORMAT)))
            requested = payload[0]
            self._refresh_settings()
            if self.ready and requested == self.mode:
                return self._state_reply()
            # A failed manual switch always falls back to Off; invalid delays
            # or a lost link refuse On/Test, mirroring hipims_sync_select().
            self.mode = 0
            if requested != 0 and not self.settings_ok:
                return self._state_reply()
            if not self.ready:
                return self._state_reply()
            self.mode = requested
            if requested != 0:
                self.mode_count += 1
            return self._state_reply()
        if frame_type == SET:
            if len(payload) != 5:
                return build_frame(ERR, bytes((SET, ERR_FORMAT)))
            addr = payload[0]
            (value,) = struct.unpack("<i", payload[1:5])
            if not value_valid(addr, value):
                return build_frame(ERR, bytes((SET, ERR_RANGE)))
            self.registers[addr] = value
            self.last_set = (addr, value)
            self.set_count += 1
            self.set_log.append((addr, value))
            self._refresh_settings()
            return build_frame(OK, bytes((SET,)))
        return build_frame(ERR, bytes((frame_type, ERR_UNKNOWN)))

    def handle(self, data: bytes) -> bytes:
        out = bytearray()
        for frame_type, payload in self._parser.feed(data):
            out.extend(self._handle(frame_type, payload))
        return bytes(out)


class LoopbackLink:
    """Adapter presenting SimHipims through the HipimsLink request API."""

    def __init__(self, device: SimHipims) -> None:
        self.device = device
        self.port = "SIM"
        self.set_log: list[tuple[int, int]] = []

    def close(self) -> None:
        pass

    def _reply(self, frame: bytes):
        frames = FrameParser().feed(self.device.handle(frame))
        assert frames, "simulator produced no reply"
        return frames[0]

    def ping(self) -> bool:
        ftype, payload = self._reply(build_frame(PING))
        return ftype == OK and payload == bytes((PING,))

    def get(self):
        payload = self.device.handle(build_frame(GET))
        frames = FrameParser().feed(payload)
        assert frames and frames[0][0] == DATA
        return parse_data(frames[0][1])

    def set_register(self, addr: int, value: int) -> None:
        payload = self.device.handle(build_frame(SET, pack_set(addr, value)))
        frames = FrameParser().feed(payload)
        assert frames
        ftype, fpayload = frames[0]
        if ftype == ERR:
            code = fpayload[1] if len(fpayload) > 1 else "?"
            raise RuntimeError(f"SET {addr} rejected: code {code}")
        self.set_log.append((addr, value))

    def mode(self, value: int) -> dict:
        payload = self.device.handle(build_frame(MODE, pack_mode(value)))
        frames = FrameParser().feed(payload)
        assert frames and frames[0][0] == STATE
        return parse_state(frames[0][1])

    def reset_fault(self) -> dict:
        payload = self.device.handle(build_frame(RESET))
        frames = FrameParser().feed(payload)
        assert frames and frames[0][0] == STATE
        return parse_state(frames[0][1])

    def status(self) -> dict:
        payload = self.device.handle(build_frame(STATUS))
        frames = FrameParser().feed(payload)
        assert frames and frames[0][0] == STATE
        return parse_state(frames[0][1])
