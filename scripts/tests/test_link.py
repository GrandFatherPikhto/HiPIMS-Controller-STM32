"""Unit tests for HipimsLink request/response matching and failure modes."""

import unittest

try:
    import serial
except ImportError:  # pragma: no cover - optional in a bare Python
    serial = None

try:
    from hipims.link import HipimsLink, LinkError
    from hipims.protocol import DATA, GET, OK, PING, SET, build_frame, pack_set
    from hipims.sim import SimHipims
except ImportError:  # pragma: no cover
    HipimsLink = LinkError = None


class FakeSerial:
    def __init__(self, responder=None):
        self.responder = responder or (lambda _data: b"")
        self.rx = bytearray()
        self.written: list[bytes] = []
        self.closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.rx)

    def reset_input_buffer(self) -> None:
        self.rx.clear()

    def write(self, data: bytes) -> int:
        frame = bytes(data)
        self.written.append(frame)
        self.rx.extend(self.responder(frame))
        return len(frame)

    def flush(self) -> None:
        pass

    def read(self, n: int) -> bytes:
        if not self.rx:
            return b""
        out = bytes(self.rx[:n])
        del self.rx[:n]
        return out

    def close(self) -> None:
        self.closed = True


@unittest.skipUnless(serial is not None and HipimsLink is not None, "pyserial not installed")
class TestHipimsLink(unittest.TestCase):
    def test_sim_roundtrip(self):
        sim = SimHipims()
        fake = FakeSerial(sim.handle)
        link = HipimsLink("FAKE", timeout=0.1, ser=fake)
        self.assertTrue(link.ping())
        state, regs = link.get()
        self.assertEqual(state["mode_name"], "Off")
        self.assertEqual(len(regs), 47)
        link.set_register(3, 700)
        self.assertEqual(sim.registers[3], 700)
        self.assertEqual(link.mode(1)["mode"], 1)
        self.assertEqual(link.status()["mode"], 1)
        self.assertEqual(link.reset_fault()["mode"], 1)
        link.close()
        self.assertTrue(fake.closed)

    def test_stale_reply_ignored(self):
        sim = SimHipims()

        def responder(frame: bytes) -> bytes:
            if frame[1] == GET:
                # Wrong echo OK for SET, then valid DATA.
                stale = build_frame(OK, bytes((SET,)))
                return stale + sim.handle(frame)
            return sim.handle(frame)

        fake = FakeSerial(responder)
        link = HipimsLink("FAKE", timeout=0.1, ser=fake)
        _state, regs = link.get()
        self.assertEqual(len(regs), 47)

    def test_wrong_echo_for_set_ignored(self):
        sim = SimHipims()

        def responder(frame: bytes) -> bytes:
            return build_frame(OK, bytes((GET,))) + sim.handle(frame)

        link = HipimsLink("FAKE", timeout=0.1, ser=FakeSerial(responder))
        link.set_register(3, 700)
        self.assertEqual(sim.registers[3], 700)

    def test_range_error_keeps_link_usable(self):
        sim = SimHipims()
        fake = FakeSerial(sim.handle)
        link = HipimsLink("FAKE", timeout=0.1, ser=fake)
        with self.assertRaises(LinkError) as ctx:
            link.set_register(3, -1)
        self.assertIn("RANGE", str(ctx.exception))
        self.assertEqual(sim.registers[3], 0)
        self.assertTrue(link.ping())

    def test_timeout_desynchronises_and_does_not_retry(self):
        fake = FakeSerial(lambda _data: b"")
        link = HipimsLink("FAKE", timeout=0.05, ser=fake)
        with self.assertRaises(LinkError):
            link.status()
        self.assertEqual(len(fake.written), 1)
        with self.assertRaises(LinkError) as ctx:
            link.status()
        self.assertIn("desynchron", str(ctx.exception))
        self.assertEqual(len(fake.written), 1)

    def test_serial_exception_desynchronises(self):
        def responder(_data: bytes) -> bytes:
            raise serial.SerialException("port gone")

        link = HipimsLink("FAKE", timeout=0.05, ser=FakeSerial(responder))
        with self.assertRaises(LinkError) as ctx:
            link.status()
        self.assertIn("serial error", str(ctx.exception))
        with self.assertRaises(LinkError):
            link.status()


if __name__ == "__main__":
    unittest.main()
