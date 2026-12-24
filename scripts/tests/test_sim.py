"""Simulator checks: strict command lengths, ranges and mode refusals."""

import unittest

from hipims.protocol import (
    DATA,
    ERR,
    ERR_FORMAT,
    ERR_RANGE,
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
    pack_mode,
    pack_set,
)
from hipims.sim import LoopbackLink, SimHipims


def reply(sim: SimHipims, frame: bytes):
    frames = FrameParser().feed(sim.handle(frame))
    return frames[0] if frames else None


class TestSimRules(unittest.TestCase):
    def test_strict_lengths(self):
        sim = SimHipims()
        for cmd in (PING, GET, RESET, STATUS):
            ftype, payload = reply(sim, build_frame(cmd, b"x"))
            self.assertEqual(ftype, ERR)
            self.assertEqual(payload, bytes((cmd, ERR_FORMAT)))
        self.assertEqual(reply(sim, build_frame(MODE, b""))[1][1], ERR_FORMAT)
        self.assertEqual(reply(sim, build_frame(MODE, b"\x00\x00"))[1][1], ERR_FORMAT)
        self.assertEqual(reply(sim, build_frame(SET, b"\x03\x00\x00\x00"))[1][1], ERR_FORMAT)

    def test_reject_negative_width_and_keep_register(self):
        sim = SimHipims()
        ftype, payload = reply(sim, build_frame(SET, pack_set(3, -1)))
        self.assertEqual(ftype, ERR)
        self.assertEqual(payload, bytes((SET, ERR_RANGE)))
        self.assertEqual(sim.registers[3], 0)
        self.assertEqual(sim.set_count, 0)
        ftype, payload = reply(sim, build_frame(SET, pack_set(3, 8388607)))
        self.assertEqual(ftype, OK)
        self.assertEqual(sim.registers[3], 8388607)

    def test_period_and_deadtime_boundaries(self):
        sim = SimHipims()
        self.assertEqual(reply(sim, build_frame(SET, pack_set(2, 8338607)))[0], OK)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(2, 8338608)))[1][1], ERR_RANGE)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(35, 100)))[0], OK)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(35, 101)))[1][1], ERR_RANGE)

    def test_mode_refused_with_invalid_delay(self):
        sim = SimHipims()
        sim.registers[33] = 8380000  # old/corrupt flash delay
        sim._refresh_settings()
        ftype, payload = reply(sim, build_frame(MODE, pack_mode(1)))
        self.assertEqual(ftype, STATE)
        state = FrameParser().feed(build_frame(STATE, payload))[0][1]
        self.assertEqual(state[0], 0)   # mode Off
        self.assertEqual(state[2], 0)   # settings_ok false
        self.assertEqual(sim.mode, 0)
        # Fix the delay -> On works.
        reply(sim, build_frame(SET, pack_set(33, 200)))
        self.assertEqual(reply(sim, build_frame(MODE, pack_mode(1)))[1][0], 1)

    def test_mode_refused_when_link_down(self):
        sim = SimHipims()
        sim.ready = False
        ftype, payload = reply(sim, build_frame(MODE, pack_mode(2)))
        self.assertEqual(ftype, STATE)
        state = FrameParser().feed(build_frame(STATE, payload))[0][1]
        self.assertEqual(state[0], 0)
        self.assertEqual(state[1], 0)
        self.assertEqual(sim.mode, 0)

    def test_leg_a_enable(self):
        sim = SimHipims()
        self.assertEqual(sim.registers[48], 1)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(48, 0)))[0], OK)
        self.assertEqual(sim.registers[48], 0)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(48, 1)))[0], OK)
        self.assertEqual(sim.registers[48], 1)
        self.assertEqual(reply(sim, build_frame(SET, pack_set(48, 2)))[1],
                         bytes((SET, ERR_RANGE)))
        self.assertEqual(sim.registers[48], 1)

    def test_loopback_get_and_set_log(self):
        sim = SimHipims()
        link = LoopbackLink(sim)
        link.set_register(3, 200)
        link.set_register(47, 500)
        self.assertEqual(link.set_log, [(3, 200), (47, 500)])
        state, regs = link.get()
        self.assertEqual(regs[3], 200)
        self.assertEqual(regs[47], 500)
        self.assertEqual(state["mode"], 0)
        link.close()


if __name__ == "__main__":
    unittest.main()
