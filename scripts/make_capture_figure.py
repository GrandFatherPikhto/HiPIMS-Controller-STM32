#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build the capture figure for docs/hardware-tests(.md|_ru.md) from a CSV export.

Usage:

    python scripts/make_capture_figure.py

Input (not in git, `*.csv` is ignored):

    signal/2026-12-24_02-07-50.csv

Output:

    docs/img/capture-2026-12-24.svg      English labels
    docs/img/capture-2026-12-24_ru.svg   Russian labels

Analyzer wiring of that capture:

    ch0 HP0_A_CTL (cathode leg A)   ch2 HP1_A_CTL (anode leg A)   ch4 CH0
    ch1 HP0_B_CTL (cathode leg B)   ch3 HP1_B_CTL (anode leg B)   ch5 CH1
                                                                   ch6 CH2

The time scale is relative to the leg A start (t = 0). Pulse positions and widths
printed in the figure are measured from the file, not hard-coded.
"""

import argparse
import io
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT, "signal", "2026-12-24_02-07-50.csv")

T_LO, T_HI = -300.0, 400.0          # microseconds shown
W, H = 960, 366
X_LABEL = 14.0
X0, X1 = 200.0, 940.0
RULER_Y = 48.0
ROW_LOW0 = 100.0
ROW_STEP = 36.0
PULSE_H = 16.0

GUIDE = "#d0d7de"
TEXT = "#24292f"
NOTE = "#57606a"
CATHODE = "#0969da"
ANODE = "#8250df"
SYNC = "#1a7f37"

AMP = chr(38)

CHANNELS = [
    # analyzer channel, board signal, colour, detail prefix (en, ru)
    (0, "HP0_A_CTL", CATHODE, "cathode leg A", "катод, плечо A"),
    (1, "HP0_B_CTL", CATHODE, "cathode leg B", "катод, плечо B"),
    (2, "HP1_A_CTL", ANODE, "anode leg A", "анод, плечо A"),
    (3, "HP1_B_CTL", ANODE, "anode leg B", "анод, плечо B"),
    (4, "CH0", SYNC, "sync output", "выход синхр."),
    (5, "CH1", SYNC, "sync output", "выход синхр."),
    (6, "CH2", SYNC, "sync output", "выход синхр."),
]

TEXTS = {
    "en": {
        "title": "Logic analyzer capture, 10 ms period",
        "axis": "t, µs",
        "start": "leg A start",
        "footer": [
            "Capture signal/2026-12-24_02-07-50.csv, KingstVIS LA5016; time is measured from the leg A start.",
            "The anode substrate (HP1) burst follows the cathode pulse; REG_ANODE_DELAY is set in the menu "
            "and the FPGA does not interlock it.",
        ],
    },
    "ru": {
        "title": "Запись логического анализатора, период 10 мс",
        "axis": "t, мкс",
        "start": "старт плеча A",
        "footer": [
            "Запись signal/2026-12-24_02-07-50.csv, KingstVIS LA5016; время от старта плеча A.",
            "Пачка на анодную подложку (HP1) идёт после импульса катода; REG_ANODE_DELAY задаётся в меню "
            "и ПЛИС эту очерёдность не блокирует.",
        ],
    },
}


def esc(s):
    """XML-escape text; entities built from chr(38) to survive template tools."""
    return s.replace(AMP, AMP + "amp;").replace("<", AMP + "lt;").replace(">", AMP + "gt;")


def text(x, y, s, size=9.5, fill=TEXT, anchor="start", weight="normal"):
    return (f'  <text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{esc(s)}</text>')


def load(path):
    """Return {channel_index: [(t_seconds, level), ...]}."""
    with io.open(path, "r", encoding="utf-8", errors="replace") as fh:
        names = [h.strip() for h in fh.readline().rstrip("\n").split(",")[1:]]
        edges = {i: [] for i in range(len(names))}
        prev = None
        for line in fh:
            if not line.strip():
                continue
            parts = line.rstrip("\n").split(",")
            t = float(parts[0])
            vals = [int(p) for p in parts[1:1 + len(names)]]
            if prev is not None:
                for i, (a, b) in enumerate(zip(prev, vals)):
                    if a != b:
                        edges[i].append((t, b))
            prev = vals
    return edges


def intervals(edges, t_lo, t_hi):
    """High intervals inside [t_lo, t_hi] (seconds), clipped to the window."""
    level = 0
    for t, v in edges:
        if t <= t_lo:
            level = v
        else:
            break
    out = []
    start = t_lo if level else None
    for t, v in edges:
        if t <= t_lo or t > t_hi:
            continue
        if v == 1 and start is None:
            start = t
        elif v == 0 and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        out.append((start, t_hi))
    return out


def bursts(edges, t_lo, t_hi):
    """Group high intervals into bursts (a gap above 50 us starts a new group)."""
    groups = []
    for a, b in intervals(edges, t_lo, t_hi):
        if groups and a - groups[-1][-1][1] < 50e-6:
            groups[-1].append((a, b))
        else:
            groups.append([(a, b)])
    return groups


def median_period_us(group):
    starts = [a for a, _ in group]
    if len(starts) < 3:
        return None
    return statistics.median(b - a for a, b in zip(starts, starts[1:])) * 1e6


def wave(edges, x_of, y_lo, y_hi, t_lo_s, t_hi_s, colour, stroke=1.5):
    level = 0
    for t, v in edges:
        if t <= t_lo_s:
            level = v
        else:
            break
    d = [f"M {x_of(t_lo_s):.1f} {(y_hi if level else y_lo):.0f}"]
    for t, v in edges:
        if t_lo_s < t <= t_hi_s:
            d.append(f"H {x_of(t):.1f}")
            d.append(f"V {(y_hi if v else y_lo):.0f}")
    d.append(f"H {x_of(t_hi_s):.1f}")
    return ('  <path d="' + " ".join(d) + f'" fill="none" stroke="{colour}" '
            f'stroke-width="{stroke}" stroke-linejoin="miter"/>')


def build(edges, lang):
    t = TEXTS[lang]
    t_lo_s, t_hi_s = T_LO * 1e-6, T_HI * 1e-6
    span = X1 - X0

    def x_of(t_seconds):
        return X0 + (t_seconds * 1e6 - T_LO) * span / (T_HI - T_LO)

    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Arial, Helvetica, sans-serif" '
        f'role="img" aria-label="{esc(t["title"])}">',
        f'  <title>{esc(t["title"])}</title>',
        f'  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="8" '
        f'fill="#ffffff" stroke="{GUIDE}"/>',
    ]

    # Time ruler.
    p.append(f'  <line x1="{X0:.1f}" y1="{RULER_Y:.1f}" x2="{X1:.1f}" y2="{RULER_Y:.1f}" '
             f'stroke="{NOTE}" stroke-width="1"/>')
    for tick in range(int(T_LO), int(T_HI) + 1, 100):
        x = x_of(tick * 1e-6)
        p.append(f'  <line x1="{x:.1f}" y1="{RULER_Y - 6:.1f}" x2="{x:.1f}" '
                 f'y2="{RULER_Y + 6:.1f}" stroke="{NOTE}" stroke-width="1"/>')
        p.append(text(x, RULER_Y - 12, f"{tick:d}", 9, NOTE, "middle"))
    p.append(text(X_LABEL, RULER_Y - 12, t["axis"], 9.5, TEXT))

    # Leg A start marker.
    x_zero = x_of(0.0)
    y_bottom = ROW_LOW0 + ROW_STEP * (len(CHANNELS) - 1) + 4
    p.append(f'  <line x1="{x_zero:.1f}" y1="{RULER_Y:.1f}" x2="{x_zero:.1f}" '
             f'y2="{y_bottom:.1f}" stroke="{GUIDE}" stroke-width="1" stroke-dasharray="3 3"/>')
    p.append(text(x_zero + 5, RULER_Y + 18, t["start"], 8.5, NOTE))

    # Signal rows.
    for i, (ch, signal, colour, det_en, det_ru) in enumerate(CHANNELS):
        low = ROW_LOW0 + i * ROW_STEP
        high = low - PULSE_H
        p.append(text(X_LABEL, low - 8, f"ch{ch}  {signal}", 9.5, TEXT))
        groups = bursts(edges[ch], t_lo_s, t_hi_s)
        if groups:
            first = groups[0]
            a = first[0][0] * 1e6
            b = first[-1][1] * 1e6
            detail = f"{det_ru if lang == 'ru' else det_en}, {a:.0f} .. {b:.0f} µs"
        else:
            detail = det_ru if lang == "ru" else det_en
        p.append(text(X_LABEL, low + 3, detail, 8.5, NOTE))
        # A PWM burst is 60 pulses across ~120 us: keep the strokes thin so the
        # individual pulses stay visible at this time scale.
        stroke = 1.0 if groups and len(groups[0]) > 3 else 1.5
        p.append(wave(edges[ch], x_of, low, high, t_lo_s, t_hi_s, colour, stroke))

    # Footnotes.
    for i, line in enumerate(t["footer"]):
        p.append(text(X_LABEL, 336 + 14 * i, line, 8.5, NOTE))

    p.append("</svg>")
    return "\n".join(p) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--csv", default=CSV_PATH, help="logic analyzer CSV export")
    args = ap.parse_args()

    edges = load(args.csv)
    out_dir = os.path.join(ROOT, "docs", "img")
    os.makedirs(out_dir, exist_ok=True)
    for lang, name in (("en", "capture-2026-12-24.svg"), ("ru", "capture-2026-12-24_ru.svg")):
        path = os.path.join(out_dir, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(build(edges, lang))
        print("written", os.path.relpath(path, ROOT))

    # Quick sanity print of the measured pulse windows.
    for ch, signal, _colour, _en, _ru in CHANNELS:
        groups = bursts(edges[ch], T_LO * 1e-6, T_HI * 1e-6)
        if not groups:
            print(f"  ch{ch} {signal}: no pulses in the window")
            continue
        g = groups[0]
        us = f"{g[0][0] * 1e6:.1f} .. {g[-1][1] * 1e6:.1f}"
        period = median_period_us(g)
        extra = f", PWM period {period:.2f} us" if period else ""
        print(f"  ch{ch} {signal}: {len(g)} pulse(s) at {us} us{extra}")


if __name__ == "__main__":
    main()
