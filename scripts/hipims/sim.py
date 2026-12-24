"""In-process HiPIMS device simulator for GUI development without hardware.

Mirrors the firmware side of techdocs/handoff/deepseek/2026-12-24-uart-protocol.md:
GET/DATA, SET/OK|ERR, MODE/STATE, RESET/STATE, STATUS/STATE, PING/OK.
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
    build_frame,
    ch_delay,
    parse_state,
    FrameParser,
    DELAY_MIN,
    DELAY_MAX,
    REG_PERIOD,
    NUM_REGS,
)

_MODE = ("Off", "On", "Test")


class SimHipims:
    def __init__(self) -> None:
        self.registers: dict[int, int] = {addr: 0 for addr in range(NUM_REGS)}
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

    def _status_payload(self) -> bytes:
        head = bytes((self.mode, int(self.ready), int(self.settings_ok),
                      int(self.fault_a), int(self.fault_b)))
        return head + struct.pack("<4H", self.tx_failures, self.nack_count,
                                  self.reboots, self.losses)

    def _is_delay(self, addr: int) -> bool:
        if addr in (5, 33):
            return True
        for ch in range(12):
            if addr == ch_delay(ch):
                return True
        return False

    def _handle(self, frame_type: int, payload: bytes) -> bytes:
        if frame_type == PING:
            return build_frame(OK, bytes((PING,)))
        if frame_type == STATUS:
            return build_frame(STATE, self._status_payload())
        if frame_type == GET:
            body = self._status_payload()
            for addr in range(REG_PERIOD, NUM_REGS):
                body += struct.pack("<i", self.registers.get(addr, 0))
            return build_frame(DATA, body)
        if frame_type == RESET:
            return build_frame(STATE, self._status_payload())
        if frame_type == MODE:
            if len(payload) != 1 or payload[0] > 2:
                return build_frame(ERR, bytes((MODE, ERR_FORMAT)))
            self.mode = payload[0]
            return build_frame(STATE, self._status_payload())
        if frame_type == SET:
            if len(payload) != 5:
                return build_frame(ERR, bytes((SET, ERR_FORMAT)))
            addr = payload[0]
            (value,) = struct.unpack("<i", payload[1:5])
            if addr < REG_PERIOD or addr >= NUM_REGS:
                return build_frame(ERR, bytes((SET, ERR_RANGE)))
            if self._is_delay(addr) and not (DELAY_MIN <= value <= DELAY_MAX):
                return build_frame(ERR, bytes((SET, ERR_RANGE)))
            self.registers[addr] = value
            self.last_set = (addr, value)
            self.settings_ok = all(
                DELAY_MIN <= self.registers[a] <= DELAY_MAX
                for a in range(REG_PERIOD, NUM_REGS) if self._is_delay(a)
            )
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

    def ping(self) -> bool:
        return self.device.handle(build_frame(PING))[:3] == bytes((0xAA, OK, 1))

    def get(self):
        payload = self.device.handle(build_frame(GET))
        frames = FrameParser().feed(payload)
        assert frames and frames[0][0] == DATA
        from .protocol import parse_data
        return parse_data(frames[0][1])

    def set_register(self, addr: int, value: int) -> None:
        from .protocol import pack_set
        payload = self.device.handle(build_frame(SET, pack_set(addr, value)))
        frames = FrameParser().feed(payload)
        assert frames
        ftype, fpayload = frames[0]
        if ftype == ERR:
            raise RuntimeError(f"SET {addr} rejected: code {fpayload[1] if len(fpayload) > 1 else '?'}")

    def mode(self, value: int) -> dict:
        from .protocol import pack_mode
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
