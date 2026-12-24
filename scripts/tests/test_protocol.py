"""Unit tests for the binary frame layer (no hardware, no PyQt6)."""

import struct
import unittest

from hipims.protocol import (
    DATA,
    GET,
    OK,
    SET,
    STATE,
    crc16,
    build_frame,
    pack_set,
    parse_data,
    parse_state,
    FrameParser,
)


class TestFraming(unittest.TestCase):
    def test_roundtrip(self):
        frame = build_frame(SET, pack_set(33, 250))
        self.assertEqual(frame[0], 0xAA)
        frames = FrameParser().feed(frame)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0][0], SET)
        self.assertEqual(frames[0][1], pack_set(33, 250))

    def test_crc_reject(self):
        frame = bytearray(build_frame(GET))
        frame[-1] ^= 0xFF
        self.assertEqual(FrameParser().feed(bytes(frame)), [])

    def test_resync(self):
        stream = b"\x00\x01" + build_frame(GET) + build_frame(GET)
        frames = FrameParser().feed(stream)
        self.assertEqual([ft for ft, _ in frames], [GET, GET])

    def test_pack_set_le(self):
        payload = pack_set(33, -25000)
        self.assertEqual(payload[0], 33)
        (value,) = struct.unpack("<i", payload[1:])
        self.assertEqual(value, -25000)

    def test_parse_state(self):
        payload = bytes((1, 1, 0, 1, 0)) + struct.pack("<4H", 7, 3, 2, 1)
        state = parse_state(payload)
        self.assertEqual(state["mode"], 1)
        self.assertEqual(state["mode_name"], "On")
        self.assertTrue(state["ready"])
        self.assertFalse(state["settings_ok"])
        self.assertTrue(state["fault_a"])
        self.assertEqual(state["tx_failures"], 7)
        self.assertEqual(state["reboots"], 2)

    def test_parse_data(self):
        header = bytes((0, 1, 1, 0, 0)) + struct.pack("<4H", 0, 0, 0, 0)
        body = header
        for addr in range(2, 48):
            body += struct.pack("<i", addr * 100)
        state, regs = parse_data(body)
        self.assertTrue(state["settings_ok"])
        self.assertEqual(regs[2], 200)
        self.assertEqual(regs[47], 4700)

    def test_crc_known(self):
        # CRC16-CCITT reflected over empty body (type, len).
        self.assertEqual(crc16(bytes((GET, 0))), 0xC308)


if __name__ == "__main__":
    unittest.main()
