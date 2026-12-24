#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the period timing figure for docs/firmware-fpga(.md|_ru.md).

Usage (from anywhere):

    python scripts/make_period_timing.py

Output:

    docs/img/period-timing.svg      English labels
    docs/img/period-timing_ru.svg   Russian labels

Both files are plain SVG: vector, text-diffable, rendered by GitHub and VS Code.
Edit the geometry below and re-run instead of touching the SVG files by hand.
"""

import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "docs", "img")

# Horizontal geometry, in SVG user units: the four vertical guides.
X0, X1, X2, X3 = 160.0, 220.0, 790.0, 850.0
W, H = 920, 320

GUIDE = "#d0d7de"
WAVE = "#0969da"
TEXT = "#24292f"
NOTE = "#57606a"
BURST = "#ddf4ff"

AMP = chr(38)

TEXTS = {
    "en": {
        "axis": "time_cnt",
        "m_pre": "MARGIN_PRE 500 \u00b5s",
        "m_per": "Reg_Period cycles",
        "m_post": "MARGIN_POST 500 \u00b5s",
        "zero": "0",
        "a_start": "leg A start",
        "p_end": "period end",
        "end": "end",
        "leg_a": "HP0 leg A",
        "leg_b": "HP0 leg B",
        "leg_b_note": "delayed, optional",
        "chi": "CHi",
        "chi_note": "delay may be negative",
        "anode": "Anode HP1",
        "anode_note": "window: delay + duration",
        "pwm": "PWM burst: period = REG_ANODE_PERIOD + 1 cycles, 50 % duty cycle before dead time",
        "foot": "HP0 leg B is optional; on a tie leg A has priority, gap \u2265 1 \u00b5s. "
                "All time values are raw 50 MHz cycles.",
        "foot2": "The anode burst follows the cathode pulse: REG_ANODE_DELAY is signed and "
                 "the FPGA does not interlock the two.",
        "foot3": "The square wave asks for a 50 % duty cycle; the leg interlock subtracts the dead time "
                 "(300 ns floor + REG_ANODE_DEADTIME), so the measured pulse is shorter.",
        "title": "Period timing of the pulse generator",
    },
    "ru": {
        "axis": "time_cnt",
        "m_pre": "MARGIN_PRE 500 мкс",
        "m_per": "Reg_Period тактов",
        "m_post": "MARGIN_POST 500 мкс",
        "zero": "0",
        "a_start": "старт плеча A",
        "p_end": "конец периода",
        "end": "конец",
        "leg_a": "HP0 плечо A",
        "leg_b": "HP0 плечо B",
        "leg_b_note": "задержка, опционально",
        "chi": "CHi",
        "chi_note": "задержка может быть < 0",
        "anode": "Подложка HP1",
        "anode_note": "окно: delay + duration",
        "pwm": "пачка ШИМ: период = REG_ANODE_PERIOD + 1 такт, коэффициент заполнения 50 % до dead time",
        "foot": "Плечо B опционально; при совпадении приоритет у плеча A, пауза \u2265 1 мкс. "
                "Все значения — сырые такты 50 МГц.",
        "foot2": "Пачка на подложку идёт после импульса катода: REG_ANODE_DELAY знаковый, "
                 "ПЛИС эту очерёдность не блокирует.",
        "foot3": "Меандр задаёт коэффициент заполнения 50 %; взаимная блокировка плеч вычитает dead time "
                 "(пол 300 нс + REG_ANODE_DEADTIME), поэтому фактический импульс короче.",
        "title": "Временная диаграмма периода генератора импульсов",
    },
}


def esc(s):
    """XML-escape text; entities built from chr(38) to survive template tools."""
    return s.replace(AMP, AMP + "amp;").replace("<", AMP + "lt;").replace(">", AMP + "gt;")


def text(x, y, s, size=9.5, fill=TEXT, anchor="start", weight="normal"):
    return (f'  <text x="{x:g}" y="{y:g}" font-size="{size}" fill="{fill}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{esc(s)}</text>')


def vline(x, y1, y2):
    return (f'  <line x1="{x:g}" y1="{y1:g}" x2="{x:g}" y2="{y2:g}" '
            f'stroke="{GUIDE}" stroke-width="1" stroke-dasharray="3 3"/>')


def pulse(xa, xb, ylo, yhi):
    """Single active-high pulse against an idle-low line that spans the frame."""
    return (f'  <path d="M {X0:g} {ylo:g} H {xa:g} V {yhi:g} H {xb:g} V {ylo:g} H {X3:g}" '
            f'fill="none" stroke="{WAVE}" stroke-width="1.6" stroke-linejoin="round"/>')


def pwm(xa, xb, ylo, yhi, period=30, high=15):
    """Square-wave burst from xa to xb, then idle low to the right edge."""
    d = [f"M {X0:g} {ylo:g}", f"H {xa:g}"]
    x = xa
    while x + high <= xb:
        d += [f"V {yhi:g}", f"H {x + high:g}", f"V {ylo:g}"]
        x += period
        if x < xb:
            d.append(f"H {min(x, xb):g}")
    d.append(f"H {X3:g}")
    return ('  <path d="' + " ".join(d) + f'" fill="none" stroke="{WAVE}" '
            'stroke-width="1.4" stroke-linejoin="miter"/>')


def build(lang):
    t = TEXTS[lang]
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
        f'viewBox="0 0 {W} {H}" font-family="Segoe UI, Arial, Helvetica, sans-serif" '
        f'role="img" aria-label="{esc(t["title"])}">',
        f'  <title>{esc(t["title"])}</title>',
        f'  <rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="8" '
        f'fill="#ffffff" stroke="{GUIDE}"/>',
    ]

    # Vertical guides, broken around the tick labels so the text stays clean.
    for x in (X0, X1, X2, X3):
        p.append(vline(x, 30, 38))
        p.append(vline(x, 52, 238))

    # time_cnt dimension line with end ticks.
    p.append(f'  <line x1="{X0:g}" y1="30" x2="{X3:g}" y2="30" stroke="{NOTE}" stroke-width="1"/>')
    for x in (X0, X1, X2, X3):
        p.append(f'  <line x1="{x:g}" y1="25" x2="{x:g}" y2="35" stroke="{NOTE}" stroke-width="1"/>')

    p.append(text(14, 21, t["axis"], 9.5))
    p.append(text((X0 + X1) / 2, 19, t["m_pre"], 9, NOTE, "middle"))
    p.append(text((X1 + X2) / 2, 19, t["m_per"], 9, NOTE, "middle"))
    p.append(text((X2 + X3) / 2, 19, t["m_post"], 9, NOTE, "middle"))

    p.append(text(X0, 49, t["zero"], 9, NOTE, "middle"))
    p.append(text(X1 + 2, 49, t["a_start"], 9, NOTE, "start"))
    p.append(text(X2 - 2, 49, t["p_end"], 9, NOTE, "end"))
    p.append(text(X3, 49, t["end"], 9, NOTE, "middle"))

    # HP0 leg A: its rising edge is the leg A start, i.e. the X1 guide.
    p.append(text(14, 80, t["leg_a"]))
    p.append(pulse(X1, 300, 100, 80))

    # HP0 leg B, delayed, optional.
    p.append(text(14, 124, t["leg_b"]))
    p.append(text(14, 136, t["leg_b_note"], 8.5, NOTE))
    p.append(pulse(320, 360, 144, 124))

    # CHi, may start before leg A because the delay is signed.
    p.append(text(14, 168, t["chi"]))
    p.append(text(14, 180, t["chi_note"], 8.5, NOTE))
    p.append(pulse(170, 230, 188, 168))

    # Anode HP1 burst window with PWM; it follows the cathode pulses (legs A and B).
    p.append(text(14, 212, t["anode"]))
    p.append(text(14, 224, t["anode_note"], 8.5, NOTE))
    p.append(f'  <rect x="400" y="212" width="260" height="20" fill="{BURST}" fill-opacity="0.7"/>')
    p.append(pwm(400, 660, 232, 212))
    p.append(text((400 + 660) / 2, 252, t["pwm"], 9, NOTE, "middle"))

    p.append(text(14, 278, t["foot"], 8.5, NOTE))
    p.append(text(14, 292, t["foot2"], 8.5, NOTE))
    p.append(text(14, 306, t["foot3"], 8.5, NOTE))
    p.append("</svg>")
    return "\n".join(p) + "\n"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for lang, name in (("en", "period-timing.svg"), ("ru", "period-timing_ru.svg")):
        path = os.path.join(OUT_DIR, name)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(build(lang))
        print("written", os.path.relpath(path, ROOT))


if __name__ == "__main__":
    main()
