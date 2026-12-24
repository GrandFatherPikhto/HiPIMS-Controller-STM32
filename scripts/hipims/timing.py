"""Pure period-timing geometry for the GUI signal strip (no Qt imports)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from . import protocol as p

MARGIN_PRE = 25000  # 500 us at 50 MHz, leg A start
MAX_DRAW_PULSES = 300
ZOOM_MIN = 1
ZOOM_MAX = 64
ANODE_DEAD_FLOOR = 15   # 300 ns floor in anode_channel.vhd
ANODE_DEAD_MAX = 5000   # 100 us saturation in anode_channel.vhd
HP0_DEAD_CYCLES = 50    # DEAD_TIME_CYCLES in leg_interlock.vhd (1 us @ 50 MHz)
SIGNAL_BOUNDS_PAD = 0.05  # margin around the enabled signals on fit

# Kingst-style saturated trace colours, assigned to rows in display order.
_PALETTE = [
    "#c040ff",  # HP0 A: violet
    "#2d6cff",  # HP0 B: blue
    "#1eb31e",  # Anode A: green
    "#e6e600",  # Anode B: yellow
    "#ff8c1a",  # CH0: orange
    "#e62e2e",  # CH1: red
    "#d35400",  # CH2: dark orange
    "#00b8d4",  # CH3: cyan
    "#ff4081",  # CH4: pink
    "#8bc34a",  # CH5: lime
    "#7e57c2",  # CH6: deep violet
    "#ffb300",  # CH7: amber
    "#42a5f5",  # CH8: light blue
    "#26a69a",  # CH9: teal
    "#ef5350",  # CH10: coral
    "#ab47bc",  # CH11: orchid
]


@dataclass(frozen=True)
class Segment:
    start: int
    end: int


@dataclass(frozen=True)
class PwmBurst:
    start: int
    end: int
    period: int
    high: int
    offset: int = 0


@dataclass(frozen=True)
class SignalRow:
    key: str
    label: str
    color: str
    enabled: bool
    segments: tuple[Segment, ...]
    pwm: PwmBurst | None
    details: str


@dataclass(frozen=True)
class Timeline:
    period_cycles: int | None
    rows: tuple[SignalRow, ...]
    valid: bool


def clip_segment(start: int, end: int, lo: int, hi: int) -> Segment | None:
    if hi <= lo or end <= start:
        return None
    s = max(start, lo)
    e = min(end, hi)
    return Segment(s, e) if e > s else None


def _nice_step(raw: float) -> float:
    if raw <= 0:
        return 1.0
    exp = math.floor(math.log10(raw))
    base = 10.0 ** exp
    for factor in (1.0, 2.0, 5.0, 10.0):
        if raw <= factor * base:
            return factor * base
    return 10.0 * base


def clamp_zoom(zoom: float) -> float:
    """Clamp zoom to the supported 1x..64x range; bad input falls back to 1x."""
    try:
        value = float(zoom)
    except (TypeError, ValueError):
        return float(ZOOM_MIN)
    if not math.isfinite(value):
        return float(ZOOM_MIN)
    return min(float(ZOOM_MAX), max(float(ZOOM_MIN), value))


def clamp_scroll(scroll: float) -> float:
    try:
        value = float(scroll)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(value):
        return 0.0
    return min(1.0, max(0.0, value))


def clamp_window(period_cycles: int, start_cycles: int,
                 span_cycles: int) -> tuple[int, int]:
    """Clamp an explicit visible window to [0, period_cycles]."""
    if period_cycles <= 0:
        return 0, 0
    span = max(1, min(period_cycles, int(round(span_cycles))))
    start = int(round(start_cycles))
    start = max(0, min(period_cycles - span, start))
    return start, span


def visible_window(period_cycles: int, zoom: float,
                   scroll: float) -> tuple[int, int]:
    """Return (start, span) cycles shown by the zoomed timing strip."""
    if period_cycles <= 0:
        return 0, 0
    z = clamp_zoom(zoom)
    span = max(1, min(period_cycles, int(round(period_cycles / z))))
    if span >= period_cycles:
        return 0, period_cycles
    start = int(round((period_cycles - span) * clamp_scroll(scroll)))
    start = max(0, min(period_cycles - span, start))
    return start, span


def window_for_end(period_cycles: int, end_cycles: int,
                   current_start: int, min_span: int) -> tuple[int, int]:
    """Build a visible window with the requested right edge.

    If the requested end falls left of the current start, the window is
    reset to the beginning; otherwise the current start is kept if the
    remaining span stays at least ``min_span``.
    """
    if period_cycles <= 0:
        return 0, 0
    min_span = max(1, min(period_cycles, int(round(min_span))))
    end = max(min_span, min(period_cycles, int(round(end_cycles))))
    start = int(round(current_start))
    if end <= start:
        start = 0
    elif end - start < min_span:
        start = max(0, end - min_span)
    return clamp_window(period_cycles, start, end - start)


def window_for_start(period_cycles: int, start_cycles: int,
                     current_end: int, min_span: int) -> tuple[int, int]:
    """Build a visible window with the requested left edge.

    The current right edge is kept where possible; a span smaller than
    ``min_span`` keeps the right edge and clamps the left one.
    """
    if period_cycles <= 0:
        return 0, 0
    min_span = max(1, min(period_cycles, int(round(min_span))))
    end = max(min_span, min(period_cycles, int(round(current_end))))
    start = max(0, min(period_cycles - min_span, int(round(start_cycles))))
    if start > end - min_span:
        start = end - min_span
    return clamp_window(period_cycles, start, end - start)


def relative_us(cycles: int) -> float:
    """Microseconds relative to the Leg A start (0), negative before it."""
    return (int(cycles) - MARGIN_PRE) / 50.0


def relative_cycles(cycles: int) -> int:
    """Signed cycles relative to the Leg A start (0)."""
    return int(cycles) - MARGIN_PRE


def relative_us_to_cycles(us: float) -> int:
    """Absolute cycle for a signed microsecond value relative to Leg A."""
    return MARGIN_PRE + int(round(float(us) * 50.0))


def _append_tick(ticks: list[float], value: float) -> None:
    value = 0.0 if abs(value) < 1e-9 else float(value)
    if not any(abs(tick - value) < 1e-6 for tick in ticks):
        ticks.append(value)


def _signed_ticks(start_us: float, end_us: float) -> tuple[float, ...]:
    if end_us < start_us:
        start_us, end_us = end_us, start_us
    if end_us - start_us <= 1e-9:
        return (0.0 if abs(start_us) < 1e-9 else start_us,)
    step = _nice_step((end_us - start_us) / 8.0)
    first = math.ceil((start_us - 1e-9) / step) * step
    ticks: list[float] = []
    t = first
    while t <= end_us + 1e-9:
        if t >= start_us - 1e-9:
            _append_tick(ticks, t)
        t += step
    _append_tick(ticks, start_us)
    _append_tick(ticks, end_us)
    if start_us <= 0.0 <= end_us:
        _append_tick(ticks, 0.0)
    if len(ticks) < 2:
        _append_tick(ticks, 0.0)
    ticks.sort()
    return tuple(ticks)


def time_ticks(period_cycles: int) -> tuple[float, ...]:
    """Nice signed microsecond ticks for the full period (0 = Leg A start)."""
    if period_cycles <= 0:
        return ()
    return window_ticks(0, int(period_cycles))


def window_ticks(start_cycles: int, span_cycles: int) -> tuple[float, ...]:
    """Nice signed microsecond ticks inside a visible window."""
    if span_cycles <= 0:
        return (relative_us(start_cycles),)
    start_us = relative_us(start_cycles)
    end_us = relative_us(start_cycles + span_cycles)
    return _signed_ticks(start_us, end_us)


def format_us(value: float) -> str:
    if abs(value - round(value)) < 1e-6:
        return f"{int(round(value))}"
    return f"{value:.3f}".rstrip("0").rstrip(".")


def format_signed_us(value: float) -> str:
    if abs(value) < 1e-9:
        return "0"
    sign = "-" if value < 0 else ""
    return sign + format_us(abs(value))


def _safe(regs: dict[int, int], addr: int, default: int = 0) -> int:
    value = int(regs.get(addr, default))
    return value if p.value_valid(addr, value) else default


def _row_skeletons() -> list[tuple[str, str, str, bool]]:
    rows = [
        ("hp0a", "HP0 A", _PALETTE[0], True),
        ("hp0b", "HP0 B", _PALETTE[1], False),
        ("anode_a", "Подложка A", _PALETTE[2], False),
        ("anode_b", "Подложка B", _PALETTE[3], False),
    ]
    for ch in range(p.PROBE_CHANNELS):
        rows.append((f"ch{ch}", f"CH{ch}",
                     _PALETTE[(4 + ch) % len(_PALETTE)], False))
    return rows


def _simulate_anode_legs(period: int, high_a_req: int,
                         dead: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Cycle model of anode_channel + leg_interlock for degenerate periods.

    Returns ((offset_a, high_a), (offset_b, high_b)) inside one PWM period.
    """
    a_out = b_out = 0
    a_cnt = b_cnt = dead
    states: list[tuple[int, int]] = []
    warmup = period * 4
    for n in range(warmup + period):
        phase = n % period
        r_a = 1 if phase < high_a_req else 0
        r_b = 1 - r_a
        old_a, old_b = a_out, b_out
        old_ac, old_bc = a_cnt, b_cnt
        next_a = 1 if (r_a and old_b == 0 and old_bc >= dead) else 0
        next_b = 1 if (r_b and r_a == 0 and old_a == 0 and
                       old_ac >= dead) else 0
        if old_a == 0:
            if old_ac < dead:
                old_ac += 1
        else:
            old_ac = 0
        if old_b == 0:
            if old_bc < dead:
                old_bc += 1
        else:
            old_bc = 0
        a_out, b_out = next_a, next_b
        a_cnt, b_cnt = old_ac, old_bc
        if n >= warmup:
            states.append((a_out, b_out))

    def extract(index: int) -> tuple[int, int]:
        bits = [state[index] for state in states]
        if all(bits):
            return 0, period
        if not any(bits):
            return 0, 0
        zero = bits.index(0)
        start = (zero + 1) % period
        while not bits[start]:
            start = (start + 1) % period
        length = 0
        while length < period and bits[(start + length) % period]:
            length += 1
        return (0, period) if length >= period else (start, length)

    return extract(0), extract(1)


def _anode_legs(pwm_top: int, extra_dead: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Steady-state anode PWM legs with the 300 ns floor + extra dead time.

    Mirrors anode_channel.vhd (50 % square wave, pwm_top + 1 cycles) and
    leg_interlock.vhd (A priority, dead time between legs). Returns
    ((offset_a, high_a), (offset_b, high_b)) in cycles within one period.
    """
    period = max(1, int(pwm_top) + 1)
    high_a_req = max(0, int(pwm_top)) // 2
    high_b_req = period - high_a_req
    dead = min(ANODE_DEAD_MAX, ANODE_DEAD_FLOOR + max(0, int(extra_dead)))
    if high_a_req <= dead or high_b_req <= dead:
        if period <= 20000:
            return _simulate_anode_legs(period, high_a_req, dead)
    if high_a_req > dead:
        a_off, a_high = dead, high_a_req - dead
    else:
        a_off, a_high = 0, 0
    if high_b_req > dead:
        b_off, b_high = high_a_req + dead, high_b_req - dead
    else:
        b_off, b_high = 0, 0
    return (a_off, a_high), (b_off, b_high)


def _merge_intervals(intervals: list[tuple[int, int]],
                     period: int) -> list[tuple[int, int]]:
    clipped: list[tuple[int, int]] = []
    for start, end in intervals:
        s = max(0, min(period, int(start)))
        e = max(0, min(period, int(end)))
        if e > s:
            clipped.append((s, e))
    clipped.sort()
    merged: list[list[int]] = []
    for s, e in clipped:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged]


def _pulse_channel_intervals(windows: list[tuple[int, int]],
                             period: int) -> list[tuple[int, int]]:
    """Cycles where pulse_channel outputs high for [start, end) windows.

    pulse_channel.vhd registers its comparison, so pulse_out in cycle p
    reflects time_cnt from cycle p - 1: the request is delayed by one cycle.
    """
    shifted: list[tuple[int, int]] = []
    if period <= 0:
        return shifted
    for start, end in windows:
        s = max(0, min(period, int(start)))
        e = max(0, min(period, int(end)))
        if e <= s:
            continue
        if e < period:
            shifted.append((s + 1, e + 1))
        else:
            if s + 1 < period:
                shifted.append((s + 1, period))
            shifted.append((0, 1))
    return _merge_intervals(shifted, period)


def _hp0_legs(period: int, windows_a: list[tuple[int, int]],
              windows_b: list[tuple[int, int]],
              dead: int = HP0_DEAD_CYCLES
              ) -> tuple[list[Segment], list[Segment]]:
    """Calculated steady-state HP0 A/B outputs for the real RTL.

    Models pulse_channel (one cycle of pipeline) and leg_interlock (one more
    cycle, A priority when both requests overlap, 50-cycle dead time) exactly,
    without a per-cycle loop over the whole period: each constant-request
    segment is stepped exactly for at most dead + 3 cycles and then settled.
    This is a calculated model of the FPGA, not a measured waveform.
    """
    if period <= 0:
        return [], []
    req_a = _pulse_channel_intervals(windows_a, period)
    req_b = _pulse_channel_intervals(windows_b, period)
    points = {0, period}
    for s, e in req_a:
        points.add(s)
        points.add(e)
    for s, e in req_b:
        points.add(s)
        points.add(e)
    ordered = sorted(points)
    segments: list[tuple[int, int, bool, bool]] = []
    for s, e in zip(ordered, ordered[1:]):
        if e <= s:
            continue
        ra = any(a <= s < b for a, b in req_a)
        rb = any(a <= s < b for a, b in req_b)
        segments.append((s, e, ra, rb))

    def settled(ra: bool, rb: bool) -> tuple[int, int, int, int]:
        if ra:
            return 1, 0, 0, dead
        if rb:
            return 0, 1, dead, 0
        return 0, 0, dead, dead

    def run_period(state: tuple[int, int, int, int]
                   ) -> tuple[tuple[int, int, int, int],
                              list[Segment], list[Segment]]:
        runs_a: list[Segment] = []
        runs_b: list[Segment] = []
        open_a = open_b = False
        start_a = start_b = 0

        def record(a: int, b: int, pos: int) -> None:
            nonlocal open_a, open_b, start_a, start_b
            if a and not open_a:
                start_a = pos
                open_a = True
            elif not a and open_a:
                runs_a.append(Segment(start_a, pos))
                open_a = False
            if b and not open_b:
                start_b = pos
                open_b = True
            elif not b and open_b:
                runs_b.append(Segment(start_b, pos))
                open_b = False

        for seg_start, seg_end, ra, rb in segments:
            steps = min(seg_end - seg_start, dead + 3)
            pos = seg_start
            for _ in range(steps):
                a, b, ca, cb = state
                record(a, b, pos)
                a_next = 1 if (ra and b == 0 and cb >= dead) else 0
                b_next = 1 if (rb and not ra and a == 0 and
                               ca >= dead) else 0
                ca_next = 0 if a else min(dead, ca + 1)
                cb_next = 0 if b else min(dead, cb + 1)
                state = (a_next, b_next, ca_next, cb_next)
                pos += 1
            if pos < seg_end:
                state = settled(ra, rb)
                record(state[0], state[1], pos)
        record(0, 0, period)
        return state, runs_a, runs_b

    state = (0, 0, dead, dead)
    for _ in range(2):
        state, _, _ = run_period(state)
    _state, runs_a, runs_b = run_period(state)
    return runs_a, runs_b


def build_timeline(regs: dict[int, int]) -> Timeline:
    raw_period = int(regs.get(p.REG_PERIOD, 0))
    valid = p.value_valid(p.REG_PERIOD, raw_period)
    skeletons = _row_skeletons()
    if not valid:
        rows = tuple(
            SignalRow(key, label, color, False, (), None, "Период вне диапазона")
            for key, label, color, _enabled in skeletons
        )
        return Timeline(None, rows, False)

    period = raw_period + p.PERIOD_OFFSET
    rows: list[SignalRow] = []
    colors = {key: color for key, _label, color, _enabled in skeletons}

    def add_row(key: str, label: str, color: str, enabled: bool,
                segments: list[Segment], details: str,
                pwm: PwmBurst | None = None) -> None:
        rows.append(SignalRow(key, label, color, enabled, tuple(segments),
                              pwm, details))

    # HP0 A and HP0 B go through pulse_channel + leg_interlock in the FPGA.
    # Leg A (cathode enable; missing key from an old draft means On) has
    # priority on a tie; the interlock keeps a 50-cycle (1 us) dead time
    # between the legs, so the effective outputs differ from raw requests.
    leg_a_enable = _safe(regs, p.REG_LEGA_ENABLE, 1) == 1
    leg_a_width = _safe(regs, p.REG_LEGA_WIDTH)
    leg_b_enable = _safe(regs, p.REG_LEGB_ENABLE) == 1
    leg_b_delay = _safe(regs, p.REG_LEGB_DELAY)
    leg_b_width = _safe(regs, p.REG_LEGB_WIDTH)

    seg_a = clip_segment(MARGIN_PRE, MARGIN_PRE + leg_a_width, 0, period)
    b_start = MARGIN_PRE + leg_b_delay
    seg_b = clip_segment(b_start, b_start + leg_b_width, 0, period)
    windows_a = [(seg_a.start, seg_a.end)] if (leg_a_enable and seg_a) else []
    windows_b = [(seg_b.start, seg_b.end)] if (leg_b_enable and seg_b) else []
    hp0a_segments, hp0b_segments = _hp0_legs(period, windows_a, windows_b)
    interlock_note = ("расчётная модель leg_interlock: приоритет A, "
                      "пауза 50 циклов (1 мкс)")
    a_details = f"ширина {format_us(leg_a_width / 50.0)} мкс"
    if not leg_a_enable:
        a_details += ", Leg A выключен"
    a_details += ", " + interlock_note
    add_row("hp0a", "HP0 A", colors["hp0a"], leg_a_enable,
            hp0a_segments, a_details)

    b_details = (f"задержка {format_us(leg_b_delay / 50.0)} мкс, "
                 f"ширина {format_us(leg_b_width / 50.0)} мкс")
    if not leg_b_enable:
        b_details += ", Leg B выключен"
    elif windows_b and not hp0b_segments:
        b_details += ", подавлен приоритетом A"
    b_details += ", " + interlock_note
    add_row("hp0b", "HP0 B", colors["hp0b"], leg_b_enable,
            hp0b_segments, b_details)

    # Anode PWM burst: HP1 half-bridge legs A/B with dead time
    anode_enable = _safe(regs, p.REG_ANODE_ENABLE) == 1
    anode_delay = _safe(regs, p.REG_ANODE_DELAY)
    anode_duration = _safe(regs, p.REG_ANODE_DURATION)
    anode_period_raw = _safe(regs, p.REG_ANODE_PERIOD)
    anode_extra = _safe(regs, p.REG_ANODE_DEADTIME)
    start = MARGIN_PRE + anode_delay
    window = clip_segment(start, start + anode_duration, 0, period)
    pwm_period = max(1, anode_period_raw + 1)
    dead = min(ANODE_DEAD_MAX, ANODE_DEAD_FLOOR + max(0, anode_extra))
    (a_off, a_high), (b_off, b_high) = _anode_legs(anode_period_raw,
                                                   anode_extra)
    base_details = (
        f"задержка {format_us(anode_delay / 50.0)} мкс, "
        f"окно {format_us(anode_duration / 50.0)} мкс, "
        f"ШИМ {format_us(pwm_period / 50.0)} мкс, "
        f"пауза {format_us(dead / 50.0)} мкс"
    )

    def add_anode_leg(key: str, label: str, color: str, leg: str,
                      offset: int, high: int) -> None:
        segments: list[Segment] = []
        pwm = None
        detail = f"{base_details}, плечо {leg}"
        if window is not None:
            if high >= pwm_period:
                segments = [window]
            elif high > 0:
                pwm = PwmBurst(window.start, window.end, pwm_period, high,
                               offset)
        else:
            detail += ", окно вне периода"
        if high <= 0:
            detail += ", импульсы не формируются"
        add_row(key, label, color, anode_enable, segments, detail, pwm)

    add_anode_leg("anode_a", "Подложка A", colors["anode_a"], "A",
                  a_off, a_high)
    add_anode_leg("anode_b", "Подложка B", colors["anode_b"], "B",
                  b_off, b_high)

    # CH0..CH11
    for ch in range(p.PROBE_CHANNELS):
        enabled = _safe(regs, p.ch_enable(ch)) == 1
        delay = _safe(regs, p.ch_delay(ch))
        width = _safe(regs, p.ch_width(ch))
        seg = clip_segment(MARGIN_PRE + delay, MARGIN_PRE + delay + width,
                           0, period)
        add_row(f"ch{ch}", f"CH{ch}", colors[f"ch{ch}"], enabled,
                [seg] if seg else [],
                f"задержка {format_us(delay / 50.0)} мкс, "
                f"ширина {format_us(width / 50.0)} мкс")
    return Timeline(period, tuple(rows), True)


def cycles_at_pixel(x: float, x_left: float, x_right: float,
                    start_cycles: int, span_cycles: int) -> int | None:
    """Map a plot x coordinate to an absolute cycle in the visible window.

    Returns None outside the plot or for a degenerate window, and clamps
    coordinates within half a pixel of the plot edges.
    """
    span = int(span_cycles)
    if span <= 0 or x_right <= x_left:
        return None
    if x < x_left - 0.5 or x > x_right + 0.5:
        return None
    fraction = (float(x) - float(x_left)) / float(x_right - x_left)
    fraction = min(1.0, max(0.0, fraction))
    return int(start_cycles) + int(round(fraction * span))


def window_for_center(period_cycles: int, center_cycles: int,
                      span_cycles: int) -> tuple[int, int]:
    """Return a visible window of span_cycles centred on center_cycles.

    The result is clamped to the period bounds like any other explicit window.
    """
    if period_cycles <= 0:
        return 0, 0
    span = max(1, min(int(period_cycles), int(round(span_cycles))))
    start = int(round(center_cycles - span / 2.0))
    return clamp_window(period_cycles, start, span)


def signal_bounds(period_cycles: int,
                  rows: Sequence[SignalRow]) -> tuple[int, int] | None:
    """Return the absolute cycle range covered by the enabled signals.

    Only enabled rows with actual activity (segments or a PWM burst) count;
    disabled rows keep their geometry but are ignored. Returns None when there
    is nothing to fit.
    """
    if period_cycles <= 0:
        return None
    low: int | None = None
    high: int | None = None
    for row in rows:
        if not row.enabled:
            continue
        spans = [(seg.start, seg.end) for seg in row.segments]
        if row.pwm is not None:
            spans.append((row.pwm.start, row.pwm.end))
        for start, end in spans:
            s = max(0, min(int(period_cycles), int(start)))
            e = max(0, min(int(period_cycles), int(end)))
            if e <= s:
                continue
            low = s if low is None else min(low, s)
            high = e if high is None else max(high, e)
    if low is None or high is None:
        return None
    return low, high


def window_for_signals(period_cycles: int, rows: Sequence[SignalRow],
                       min_span: int = 1,
                       pad_fraction: float = SIGNAL_BOUNDS_PAD
                       ) -> tuple[int, int] | None:
    """Visible window around the enabled signals with a small margin."""
    if period_cycles <= 0:
        return None
    bounds = signal_bounds(period_cycles, rows)
    if bounds is None:
        return None
    low, high = bounds
    span = high - low
    pad = max(1, int(round(span * max(0.0, float(pad_fraction)))))
    start = low - pad
    end = high + pad
    min_span = max(1, min(int(period_cycles), int(round(min_span))))
    if end - start < min_span:
        center = (start + end) // 2
        start = center - min_span // 2
        end = start + min_span
    return clamp_window(period_cycles, start, end - start)
