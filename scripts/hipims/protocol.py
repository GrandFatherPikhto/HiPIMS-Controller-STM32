"""Binary HiPIMS UART framing and payload helpers.

Frame: [0xAA][type][payload length][payload ...][CRC16 lo][CRC16 hi]
CRC16-CCITT (poly 0x1021, init 0xFFFF, reflected) over type, length, payload.

See docs/uart-protocol.md (Russian: docs/uart-protocol_ru.md).
"""

from __future__ import annotations

import struct

SYNC = 0xAA

PING = 0x01
GET = 0x02
SET = 0x03
MODE = 0x04
RESET = 0x05
STATUS = 0x06

OK = 0x80
ERR = 0x81
DATA = 0x82
STATE = 0x83

ERR_FORMAT = 1
ERR_RANGE = 2
ERR_UNKNOWN = 3

MAX_PAYLOAD = 220  # DATA = 13 + 47*4 = 201 bytes
STATE_HEADER_LEN = 13
DATA_REGS = 47  # registers 2..48

MODE_NAMES = {0: "Off", 1: "On", 2: "Test"}

# Register map (from firmware/STM32F103C8T6/LCD_Menu/include/hipims_spi.h).
REG_PERIOD = 2
REG_LEGA_WIDTH = 3
REG_LEGB_ENABLE = 4
REG_LEGB_DELAY = 5
REG_LEGB_WIDTH = 6
REG_CH_BASE = 7
REG_ANODE_BASE = 31
REG_ANODE_ENABLE = 31
REG_ANODE_PERIOD = 32
REG_ANODE_DELAY = 33
REG_ANODE_DURATION = 34
REG_ANODE_DEADTIME = 35
REG_EXTRA_CH_BASE = 36
REG_LEGA_ENABLE = 48
NUM_REGS = 49

DELAY_MIN = -25000
DELAY_MAX = 8363607
WIDTH_MAX = 8388607
PERIOD_OFFSET = 50000
PERIOD_RAW_MAX = WIDTH_MAX - PERIOD_OFFSET  # 8338607
DEADTIME_MAX = 100
PROBE_CHANNELS = 12


def ch_enable(ch: int) -> int:
    return REG_CH_BASE + ch * 3 if ch < 8 else REG_EXTRA_CH_BASE + (ch - 8) * 3


def ch_delay(ch: int) -> int:
    return ch_enable(ch) + 1


def ch_width(ch: int) -> int:
    return ch_enable(ch) + 2


def value_valid(addr: int, value: int) -> bool:
    """Same range policy as firmware hipims_spi_value_valid()."""
    if addr < REG_PERIOD or addr >= NUM_REGS:
        return False
    if addr == REG_PERIOD:
        return 0 <= value <= PERIOD_RAW_MAX
    if addr in (REG_LEGA_WIDTH, REG_LEGB_WIDTH, REG_ANODE_PERIOD, REG_ANODE_DURATION):
        return 0 <= value <= WIDTH_MAX
    if addr in (REG_LEGA_ENABLE, REG_LEGB_ENABLE, REG_ANODE_ENABLE):
        return value in (0, 1)
    if addr == REG_ANODE_DEADTIME:
        return 0 <= value <= DEADTIME_MAX
    if addr in (REG_LEGB_DELAY, REG_ANODE_DELAY):
        return DELAY_MIN <= value <= DELAY_MAX
    for ch in range(PROBE_CHANNELS):
        if addr == ch_enable(ch):
            return value in (0, 1)
        if addr == ch_delay(ch):
            return DELAY_MIN <= value <= DELAY_MAX
        if addr == ch_width(ch):
            return 0 <= value <= WIDTH_MAX
    return False


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc & 0xFFFF


def build_frame(frame_type: int, payload: bytes = b"") -> bytes:
    if len(payload) > MAX_PAYLOAD:
        raise ValueError(f"payload too long: {len(payload)}")
    body = bytes((frame_type, len(payload))) + payload
    crc = crc16(body)
    return bytes((SYNC,)) + body + bytes((crc & 0xFF, (crc >> 8) & 0xFF))


class FrameParser:
    """Incrementally parse a byte stream into CRC-valid frames."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def reset(self) -> None:
        self._buf.clear()

    def feed(self, data: bytes) -> list[tuple[int, bytes]]:
        self._buf.extend(data)
        frames: list[tuple[int, bytes]] = []
        while True:
            frame = self._try_one()
            if frame is None:
                break
            frames.append(frame)
        return frames

    def _try_one(self) -> tuple[int, bytes] | None:
        buf = self._buf
        while True:
            idx = 0
            while idx < len(buf) and buf[idx] != SYNC:
                idx += 1
            if idx:
                del buf[:idx]
            if len(buf) < 3:
                return None
            frame_type = buf[1]
            length = buf[2]
            if length > MAX_PAYLOAD:
                del buf[:1]  # bad length: resynchronise on the next 0xAA
                continue
            total = 3 + length + 2
            if len(buf) < total:
                return None
            body = bytes(buf[1 : 3 + length])
            expected = buf[3 + length] | (buf[4 + length] << 8)
            payload = bytes(buf[3 : 3 + length])
            if crc16(body) != expected:
                # Discard only the sync byte: a valid frame may already follow
                # in the same buffer, and feed() must keep parsing it.
                del buf[:1]
                continue
            del buf[:total]
            return frame_type, payload


def pack_set(addr: int, value: int) -> bytes:
    return bytes((addr,)) + struct.pack("<i", value)


def pack_mode(mode: int) -> bytes:
    return bytes((mode,))


def parse_state(payload: bytes) -> dict:
    if len(payload) < STATE_HEADER_LEN:
        raise ValueError("short STATE payload")
    mode, ready, ok, fault_a, fault_b = payload[0:5]
    tx, nack, reboots, losses = struct.unpack("<4H", payload[5:13])
    return {
        "mode": mode,
        "mode_name": MODE_NAMES.get(mode, "?"),
        "ready": bool(ready),
        "settings_ok": bool(ok),
        "fault_a": bool(fault_a),
        "fault_b": bool(fault_b),
        "tx_failures": tx,
        "nack_count": nack,
        "reboots": reboots,
        "losses": losses,
    }


def parse_data(payload: bytes) -> tuple[dict, dict[int, int]]:
    if len(payload) < STATE_HEADER_LEN + DATA_REGS * 4:
        raise ValueError("short DATA payload")
    state = parse_state(payload[:STATE_HEADER_LEN])
    regs: dict[int, int] = {}
    for i in range(DATA_REGS):
        addr = REG_PERIOD + i
        (value,) = struct.unpack_from("<i", payload, STATE_HEADER_LEN + i * 4)
        regs[addr] = value
    return state, regs
