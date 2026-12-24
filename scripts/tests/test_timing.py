"""Pure geometry tests for the GUI timing strip (no Qt required)."""

import unittest

from hipims import protocol as p
from hipims.timing import (
    ZOOM_MAX,
    ZOOM_MIN,
    build_timeline,
    clamp_scroll,
    clamp_window,
    clamp_zoom,
    clip_segment,
    cycles_at_pixel,
    format_signed_us,
    format_us,
    relative_cycles,
    relative_us,
    relative_us_to_cycles,
    signal_bounds,
    time_ticks,
    visible_window,
    window_for_center,
    window_for_end,
    window_for_signals,
    window_for_start,
    window_ticks,
)


def base_regs() -> dict[int, int]:
    regs = {addr: 0 for addr in range(p.NUM_REGS)}
    regs[p.REG_PERIOD] = 450000          # 10 ms full period
    regs[p.REG_LEGA_ENABLE] = 1
    regs[p.REG_LEGA_WIDTH] = 10000       # 200 us
    regs[p.REG_LEGB_ENABLE] = 1
    regs[p.REG_LEGB_DELAY] = 5000        # +100 us
    regs[p.REG_LEGB_WIDTH] = 2000        # 40 us
    regs[p.REG_ANODE_ENABLE] = 1
    regs[p.REG_ANODE_PERIOD] = 100       # PWM period = 101 cycles
    regs[p.REG_ANODE_DELAY] = 11000      # +220 us
    regs[p.REG_ANODE_DURATION] = 5000    # 100 us
    regs[p.ch_enable(0)] = 1
    regs[p.ch_delay(0)] = -4000          # -80 us
    regs[p.ch_width(0)] = 2000
    regs[p.ch_enable(1)] = 1
    regs[p.ch_delay(1)] = 10000          # +200 us
    regs[p.ch_width(1)] = 250
    regs[p.ch_enable(2)] = 0             # disabled but configured
    regs[p.ch_delay(2)] = -12500
    regs[p.ch_width(2)] = 500
    return regs


class TestTimingGeometry(unittest.TestCase):
    def test_rows_and_segments(self):
        tl = build_timeline(base_regs())
        self.assertTrue(tl.valid)
        self.assertEqual(tl.period_cycles, 500000)
        self.assertEqual([r.key for r in tl.rows],
                         ["hp0a", "hp0b", "anode_a", "anode_b"] +
                         [f"ch{n}" for n in range(12)])
        self.assertEqual([r.label for r in tl.rows[:4]],
                         ["HP0 A", "HP0 B", "Подложка A", "Подложка B"])
        rows = {r.key: r for r in tl.rows}
        self.assertTrue(rows["hp0a"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 35002)])
        self.assertIn("расчётная модель leg_interlock", rows["hp0a"].details)
        self.assertTrue(rows["hp0b"].enabled)
        # Leg B's request window lies entirely inside Leg A's window:
        # the FPGA interlock passes only Leg A.
        self.assertEqual(rows["hp0b"].segments, ())
        self.assertIn("подавлен приоритетом A", rows["hp0b"].details)
        # Anode HP1: complementary legs with 15-cycle (300 ns) dead time.
        self.assertTrue(rows["anode_a"].enabled)
        self.assertEqual(rows["anode_a"].segments, ())
        pwm_a = rows["anode_a"].pwm
        self.assertIsNotNone(pwm_a)
        self.assertEqual((pwm_a.start, pwm_a.end, pwm_a.period, pwm_a.high,
                          pwm_a.offset), (36000, 41000, 101, 35, 15))
        self.assertTrue(rows["anode_b"].enabled)
        pwm_b = rows["anode_b"].pwm
        self.assertIsNotNone(pwm_b)
        self.assertEqual((pwm_b.start, pwm_b.end, pwm_b.period, pwm_b.high,
                          pwm_b.offset), (36000, 41000, 101, 36, 65))
        self.assertTrue(rows["ch0"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["ch0"].segments],
                         [(21000, 23000)])
        self.assertTrue(rows["ch1"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["ch1"].segments],
                         [(35000, 35250)])
        self.assertFalse(rows["ch2"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["ch2"].segments],
                         [(12500, 13000)])

    def test_kingst_default_colors(self):
        rows = build_timeline(base_regs()).rows
        self.assertEqual([r.color for r in rows[:7]], [
            "#c040ff", "#2d6cff", "#1eb31e", "#e6e600",
            "#ff8c1a", "#e62e2e", "#d35400",
        ])
        self.assertEqual(len({r.color for r in rows}), 16)

    def test_clipping_and_edges(self):
        self.assertIsNone(clip_segment(10, 20, 0, 0))
        self.assertIsNone(clip_segment(500, 600, 0, 500))
        seg = clip_segment(-10, 30, 0, 100)
        self.assertEqual((seg.start, seg.end), (0, 30))
        seg = clip_segment(50, 150, 0, 100)
        self.assertEqual((seg.start, seg.end), (50, 100))

        regs = base_regs()
        regs[p.ch_enable(3)] = 1
        regs[p.ch_delay(3)] = p.DELAY_MIN
        regs[p.ch_width(3)] = 100
        regs[p.ch_enable(4)] = 1
        regs[p.ch_delay(4)] = p.DELAY_MAX
        regs[p.ch_width(4)] = 100
        regs[p.ch_enable(5)] = 1
        regs[p.ch_delay(5)] = 0
        regs[p.ch_width(5)] = p.WIDTH_MAX
        rows = {r.key: r for r in build_timeline(regs).rows}
        self.assertEqual([(s.start, s.end) for s in rows["ch3"].segments], [(0, 100)])
        self.assertEqual(rows["ch4"].segments, ())
        self.assertEqual([(s.start, s.end) for s in rows["ch5"].segments],
                         [(25000, 500000)])

    def test_anode_deadtime_and_degenerate(self):
        # Extra dead time adds to the 15-cycle floor: D = 25.
        regs = base_regs()
        regs[p.REG_ANODE_DEADTIME] = 10
        rows = {r.key: r for r in build_timeline(regs).rows}
        pwm_a = rows["anode_a"].pwm
        pwm_b = rows["anode_b"].pwm
        self.assertEqual((pwm_a.high, pwm_a.offset), (25, 25))
        self.assertEqual((pwm_b.high, pwm_b.offset), (26, 75))

        # Max extra dead time (D = 115) exceeds the 50-cycle half period:
        # leg B cannot turn on, leg A keeps its request window.
        regs = base_regs()
        regs[p.REG_ANODE_DEADTIME] = 100
        rows = {r.key: r for r in build_timeline(regs).rows}
        pwm_a = rows["anode_a"].pwm
        self.assertIsNotNone(pwm_a)
        self.assertEqual((pwm_a.period, pwm_a.high, pwm_a.offset), (101, 50, 0))
        self.assertIsNone(rows["anode_b"].pwm)
        self.assertEqual(rows["anode_b"].segments, ())

        # Very short PWM period (21 cycles) with D = 15: only leg A fires.
        regs = base_regs()
        regs[p.REG_ANODE_PERIOD] = 20
        rows = {r.key: r for r in build_timeline(regs).rows}
        pwm_a = rows["anode_a"].pwm
        self.assertIsNotNone(pwm_a)
        self.assertEqual((pwm_a.period, pwm_a.high, pwm_a.offset), (21, 10, 0))
        self.assertIsNone(rows["anode_b"].pwm)

        # Period raw 0 -> 1-cycle PWM, leg B stays continuously on.
        regs = base_regs()
        regs[p.REG_ANODE_PERIOD] = 0
        rows = {r.key: r for r in build_timeline(regs).rows}
        self.assertIsNone(rows["anode_a"].pwm)
        self.assertEqual(rows["anode_a"].segments, ())
        self.assertIsNone(rows["anode_b"].pwm)
        self.assertEqual([(s.start, s.end) for s in rows["anode_b"].segments],
                         [(36000, 41000)])

    def test_leg_a_enable(self):
        regs = base_regs()
        regs[p.REG_LEGA_ENABLE] = 0
        rows = {r.key: r for r in build_timeline(regs).rows}
        self.assertFalse(rows["hp0a"].enabled)
        self.assertEqual(rows["hp0a"].segments, ())
        # With Leg A disabled its request no longer blocks Leg B.
        self.assertEqual([(s.start, s.end) for s in rows["hp0b"].segments],
                         [(30002, 32002)])
        # A legacy draft without register 48 still shows Leg A as enabled.
        regs.pop(p.REG_LEGA_ENABLE)
        rows = {r.key: r for r in build_timeline(regs).rows}
        self.assertTrue(rows["hp0a"].enabled)
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 35002)])
        self.assertEqual(rows["hp0b"].segments, ())

    def test_hp0_interlock_model(self):
        def hp0_regs(a_width, a_enable=1, b_enable=0, b_delay=0,
                     b_width=0, raw_period=0):
            regs = {addr: 0 for addr in range(p.NUM_REGS)}
            regs[p.REG_PERIOD] = raw_period
            regs[p.REG_LEGA_ENABLE] = a_enable
            regs[p.REG_LEGA_WIDTH] = a_width
            regs[p.REG_LEGB_ENABLE] = b_enable
            regs[p.REG_LEGB_DELAY] = b_delay
            regs[p.REG_LEGB_WIDTH] = b_width
            return regs

        def segments(regs):
            rows = {r.key: r for r in build_timeline(regs).rows}
            return ([(s.start, s.end) for s in rows["hp0a"].segments],
                    [(s.start, s.end) for s in rows["hp0b"].segments],
                    rows)

        # Minimum full period is 50 000 cycles (raw period 0). These
        # expectations are checked cycle by cycle against the real RTL in
        # firmware/fpga/HiPIMS-Generator/tb/tb_hp0_interlock.vhd.
        a, b, _ = segments(hp0_regs(2000, b_width=500))
        self.assertEqual(a, [(25002, 27002)])
        self.assertEqual(b, [])

        # Coincident requests: leg A wins on a tie.
        a, b, rows = segments(hp0_regs(2000, b_enable=1, b_width=2000))
        self.assertEqual(a, [(25002, 27002)])
        self.assertEqual(b, [])
        self.assertIn("подавлен приоритетом A", rows["hp0b"].details)

        # Partial overlap: B resumes after A ends and the dead time expires.
        a, b, _ = segments(hp0_regs(1000, b_enable=1, b_width=1200))
        self.assertEqual(a, [(25002, 26002)])
        self.assertEqual(b, [(26053, 26202)])

        # B starts at A's request end: same 50-cycle dead time.
        a, b, _ = segments(hp0_regs(1000, b_enable=1, b_delay=1000,
                                    b_width=600))
        self.assertEqual(a, [(25002, 26002)])
        self.assertEqual(b, [(26053, 26602)])

        # B is active first; A interrupts it, then B resumes after A ends.
        a, b, _ = segments(hp0_regs(1000, b_enable=1, b_delay=-1000,
                                    b_width=2500))
        self.assertEqual(a, [(25053, 26002)])
        self.assertEqual(b, [(24002, 25002), (26053, 26502)])

        # Leg A disabled: B is not blocked by A's configured window.
        a, b, _ = segments(hp0_regs(2000, a_enable=0, b_enable=1,
                                    b_width=1000))
        self.assertEqual(a, [])
        self.assertEqual(b, [(25002, 26002)])

        # Exact 50-cycle dead-time boundary for B after A ends:
        # 51 raw cycles still miss the counter, 52 produce one output cycle.
        a, b, _ = segments(hp0_regs(1000, b_enable=1, b_delay=1000,
                                    b_width=51))
        self.assertEqual(a, [(25002, 26002)])
        self.assertEqual(b, [])
        a, b, _ = segments(hp0_regs(1000, b_enable=1, b_delay=1000,
                                    b_width=52))
        self.assertEqual(a, [(25002, 26002)])
        self.assertEqual(b, [(26053, 26054)])

        # A window clipped by the period end wraps by the two-cycle pipeline.
        a, b, _ = segments(hp0_regs(30000, b_width=500))
        self.assertEqual(a, [(0, 2), (25002, 50000)])
        self.assertEqual(b, [])

        # Huge period must still be computed by segment jumps, not a loop
        # over millions of cycles.
        regs = hp0_regs(1000, b_enable=0, raw_period=p.PERIOD_RAW_MAX)
        tl = build_timeline(regs)
        rows = {r.key: r for r in tl.rows}
        self.assertEqual(tl.period_cycles, p.WIDTH_MAX)
        self.assertEqual([(s.start, s.end) for s in rows["hp0a"].segments],
                         [(25002, 26002)])

    def test_invalid_period(self):
        regs = base_regs()
        regs[p.REG_PERIOD] = -1
        tl = build_timeline(regs)
        self.assertFalse(tl.valid)
        self.assertIsNone(tl.period_cycles)
        self.assertEqual(len(tl.rows), 16)
        self.assertTrue(all(not r.segments and r.pwm is None for r in tl.rows))

    def test_ticks_and_format(self):
        # Full 10 ms period: zero is the Leg A start at 500 us.
        ticks = time_ticks(500000)
        self.assertEqual(ticks[0], -500.0)
        self.assertAlmostEqual(ticks[-1], 9500.0)
        self.assertIn(0.0, ticks)
        self.assertEqual(list(ticks), sorted(ticks))
        self.assertGreaterEqual(len(ticks), 4)
        self.assertEqual(time_ticks(0), ())
        self.assertEqual(format_us(1000.0), "1000")
        self.assertEqual(format_us(2.02), "2.02")
        self.assertEqual(format_signed_us(-200.0), "-200")
        self.assertEqual(format_signed_us(0.0), "0")
        self.assertEqual(format_signed_us(2.02), "2.02")
        self.assertEqual(relative_us(25000), 0.0)
        self.assertEqual(relative_us(0), -500.0)
        self.assertEqual(relative_cycles(15000), -10000)
        self.assertEqual(relative_us_to_cycles(-200.0), 15000)

    def test_zoom_window_and_ticks(self):
        self.assertEqual(ZOOM_MIN, 1)
        self.assertEqual(ZOOM_MAX, 64)
        self.assertEqual(clamp_zoom(0), 1.0)
        self.assertEqual(clamp_zoom(1000), 64.0)
        self.assertEqual(clamp_zoom("bad"), 1.0)
        self.assertEqual(clamp_scroll(-1.0), 0.0)
        self.assertEqual(clamp_scroll(2.0), 1.0)
        self.assertEqual(clamp_scroll("bad"), 0.0)

        # Zoom 1 always shows the whole period, scroll is ignored.
        self.assertEqual(visible_window(500000, 1, 0.5), (0, 500000))
        # 10x gives 50 000 cycles; scroll 0.5 centres the window.
        self.assertEqual(visible_window(500000, 10, 0.5), (225000, 50000))
        self.assertEqual(visible_window(500000, 10, 0.0), (0, 50000))
        self.assertEqual(visible_window(500000, 10, 1.0), (450000, 50000))
        self.assertEqual(visible_window(500000, 10, 9.0), (450000, 50000))
        self.assertEqual(visible_window(500000, 64, 0.0)[0], 0)
        self.assertEqual(visible_window(500000, 64, 0.0)[1], 7812)
        self.assertEqual(visible_window(0, 10, 0.5), (0, 0))

        ticks = window_ticks(250000, 50000)  # 4500..5500 us from zero
        self.assertEqual(ticks[0], 4500.0)
        self.assertEqual(ticks[-1], 5500.0)
        self.assertNotIn(0.0, ticks)
        self.assertEqual(list(ticks), sorted(ticks))
        self.assertGreaterEqual(len(ticks), 5)
        tiny = window_ticks(0, 500)  # -500..-490 us
        self.assertEqual(tiny[0], -500.0)
        self.assertAlmostEqual(tiny[-1], -490.0)
        self.assertAlmostEqual(window_ticks(1234, 0)[0], -475.32)
        full = window_ticks(0, 50000)
        self.assertEqual(full[0], -500.0)
        self.assertEqual(full[-1], 500.0)
        self.assertIn(0.0, full)

    def test_explicit_window_and_end_time(self):
        self.assertEqual(clamp_window(500000, -100, 999999), (0, 500000))
        self.assertEqual(clamp_window(500000, 600000, 100000),
                         (400000, 100000))
        self.assertEqual(window_for_end(500000, 60000, 0, 7812),
                         (0, 60000))
        # End left of the current start resets the window to the beginning.
        self.assertEqual(window_for_end(500000, 100000, 220000, 7812),
                         (0, 100000))
        # Too small span keeps the requested end and clamps the start.
        self.assertEqual(window_for_end(500000, 100000, 95000, 7812),
                         (92188, 7812))
        self.assertEqual(window_for_end(500000, 1, 0, 7812), (0, 7812))
        self.assertEqual(window_for_end(500000, 999999, 0, 7812),
                         (0, 500000))
        self.assertEqual(window_for_end(0, 100, 0, 1), (0, 0))

        # Left boundary keeps the current right edge where possible.
        self.assertEqual(window_for_start(500000, 100000, 200000, 7812),
                         (100000, 100000))
        self.assertEqual(window_for_start(500000, -500, 200000, 7812),
                         (0, 200000))
        self.assertEqual(window_for_start(500000, 999999, 200000, 7812),
                         (192188, 7812))
        self.assertEqual(window_for_start(500000, 100000, 100500, 7812),
                         (92688, 7812))
        self.assertEqual(window_for_start(0, 100, 200, 1), (0, 0))

        # A fractional zoom derived from an exact window recovers it.
        period = 500000
        span = 60000
        zoom = period / float(span)
        self.assertEqual(visible_window(period, zoom, 0.0), (0, span))
        start = 11250
        scroll = start / float(period - span)
        self.assertEqual(visible_window(period, zoom, scroll), (start, span))

    def test_cursor_pixel_mapping(self):
        # Full period window across a 704-pixel plot (x=84..788).
        self.assertEqual(cycles_at_pixel(84, 84, 788, 0, 500000), 0)
        self.assertEqual(cycles_at_pixel(436, 84, 788, 0, 500000), 250000)
        self.assertEqual(cycles_at_pixel(788, 84, 788, 0, 500000), 500000)
        # Outside the plot and degenerate windows produce no cursor.
        self.assertIsNone(cycles_at_pixel(83, 84, 788, 0, 500000))
        self.assertIsNone(cycles_at_pixel(789, 84, 788, 0, 500000))
        self.assertIsNone(cycles_at_pixel(100, 84, 84, 0, 500000))
        self.assertIsNone(cycles_at_pixel(100, 84, 788, 0, 0))
        # Zoomed/scrolled window: absolute cycles, not relative to its left edge.
        self.assertEqual(cycles_at_pixel(436, 84, 788, 22500, 5000), 25000)
        self.assertEqual(cycles_at_pixel(84, 84, 788, 22500, 5000), 22500)
        self.assertEqual(cycles_at_pixel(788, 84, 788, 22500, 5000), 27500)

    def test_window_for_center(self):
        # 1000 us span around Leg A start at 500 us -> 0..1000 us.
        self.assertEqual(window_for_center(500000, 25000, 50000), (0, 50000))
        # Smaller span is truly centred: 20 000 cycles -> 15 000..35 000.
        self.assertEqual(window_for_center(500000, 25000, 20000),
                         (15000, 20000))
        # Near the period edges the window is clamped into the period.
        self.assertEqual(window_for_center(500000, 25000, 200000),
                         (0, 200000))
        self.assertEqual(window_for_center(500000, 480000, 50000),
                         (450000, 50000))
        self.assertEqual(window_for_center(500000, 25000, 500000),
                         (0, 500000))
        self.assertEqual(window_for_center(0, 25000, 50000), (0, 0))

    def test_signal_bounds_window(self):
        tl = build_timeline(base_regs())
        # Enabled signals span CH0 (21 000..23 000) to the substrate burst
        # (36 000..41 000); the disabled CH2 (12 500..13 000) is ignored.
        self.assertEqual(signal_bounds(tl.period_cycles, tl.rows),
                         (21000, 41000))
        # 5 % margin on each side: 20 000..42 000 -> 22 000 cycles.
        self.assertEqual(window_for_signals(tl.period_cycles, tl.rows, 7812),
                         (20000, 22000))
        # A window narrower than the minimum span expands around its centre.
        self.assertEqual(window_for_signals(tl.period_cycles, tl.rows, 40000),
                         (11000, 40000))
        # Disabled rows give no bounds, and an invalid period fits nothing.
        self.assertIsNone(signal_bounds(
            tl.period_cycles, [r for r in tl.rows if r.key == "ch2"]))
        self.assertIsNone(window_for_signals(0, tl.rows, 7812))


if __name__ == "__main__":
    unittest.main()
