"""Unit tests for the binary frame layer (no hardware, no PyQt6)."""

import struct
import unittest

from hipims.protocol import (
    DATA,
    ERR,
    ERR_FORMAT,
    GET,
    MAX_PAYLOAD,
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
    crc16,
    pack_mode,
    pack_set,
    parse_data,
    parse_state,
    value_valid,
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

    def test_bad_crc_then_valid_same_feed(self):
        bad = bytearray(build_frame(GET))
        bad[-1] ^= 0xFF
        frames = FrameParser().feed(bytes(bad) + build_frame(PING))
        self.assertEqual([ft for ft, _ in frames], [PING])

    def test_bad_length_resync(self):
        stream = b"\xAA\x02" + bytes((MAX_PAYLOAD + 1,)) + b"\x00" * 8 + build_frame(GET)
        frames = FrameParser().feed(stream)
        self.assertEqual([ft for ft, _ in frames], [GET])

    def test_partial_then_reset(self):
        parser = FrameParser()
        frame = build_frame(GET)
        self.assertEqual(parser.feed(frame[:3]), [])
        parser.reset()
        self.assertEqual([ft for ft, _ in parser.feed(build_frame(STATUS))], [STATUS])

    def test_payload_limit(self):
        with self.assertRaises(ValueError):
            build_frame(GET, b"\x00" * (MAX_PAYLOAD + 1))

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
        for addr in range(2, 49):
            body += struct.pack("<i", addr * 100)
        state, regs = parse_data(body)
        self.assertTrue(state["settings_ok"])
        self.assertEqual(regs[2], 200)
        self.assertEqual(regs[47], 4700)
        self.assertEqual(regs[48], 4800)

    def test_crc_known(self):
        # CRC16-CCITT reflected over empty body (type, len).
        self.assertEqual(crc16(bytes((GET, 0))), 0xC308)


class TestRanges(unittest.TestCase):
    def test_boundaries(self):
        self.assertTrue(value_valid(2, 0))
        self.assertTrue(value_valid(2, 8338607))
        self.assertFalse(value_valid(2, -1))
        self.assertFalse(value_valid(2, 8338608))
        self.assertTrue(value_valid(3, 0))
        self.assertTrue(value_valid(3, 8388607))
        self.assertFalse(value_valid(3, -1))
        self.assertFalse(value_valid(3, 8388608))
        self.assertTrue(value_valid(4, 0))
        self.assertTrue(value_valid(4, 1))
        self.assertFalse(value_valid(4, 2))
        self.assertTrue(value_valid(5, -25000))
        self.assertTrue(value_valid(5, 8363607))
        self.assertFalse(value_valid(5, -25001))
        self.assertFalse(value_valid(5, 8363608))
        self.assertTrue(value_valid(31, 1))
        self.assertFalse(value_valid(31, -1))
        self.assertTrue(value_valid(32, 8388607))
        self.assertFalse(value_valid(32, 8388608))
        self.assertTrue(value_valid(33, 8363607))
        self.assertFalse(value_valid(33, 8363608))
        self.assertTrue(value_valid(35, 0))
        self.assertTrue(value_valid(35, 100))
        self.assertFalse(value_valid(35, 101))
        self.assertFalse(value_valid(35, -1))
        self.assertTrue(value_valid(48, 0))
        self.assertTrue(value_valid(48, 1))
        self.assertFalse(value_valid(48, 2))
        self.assertFalse(value_valid(48, -1))

    def test_all_channels(self):
        for ch in range(12):
            self.assertTrue(value_valid(ch_enable(ch), 0))
            self.assertTrue(value_valid(ch_enable(ch), 1))
            self.assertFalse(value_valid(ch_enable(ch), 2))
            self.assertTrue(value_valid(ch_delay(ch), -25000))
            self.assertTrue(value_valid(ch_delay(ch), 8363607))
            self.assertFalse(value_valid(ch_delay(ch), 8363608))
            self.assertTrue(value_valid(ch_width(ch), 0))
            self.assertTrue(value_valid(ch_width(ch), 8388607))
            self.assertFalse(value_valid(ch_width(ch), -1))
        self.assertEqual(ch_enable(7), 28)
        self.assertEqual(ch_enable(8), 36)

    def test_reserved_addresses(self):
        for addr in (0, 1, 49, 255):
            self.assertFalse(value_valid(addr, 0))


if __name__ == "__main__":
    unittest.main()
