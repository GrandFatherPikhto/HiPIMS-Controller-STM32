#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Summarise a logic analyzer CSV export (KingstVIS and similar).

The CSV has a `Time[s]` column followed by one column per channel; every row
is a sample where the state changes.

Usage:

    python scripts/capture_summary.py signal/2026-12-24_02-07-50.csv
    python scripts/capture_summary.py signal/<file>.csv --window -500 1500

The optional --window prints every edge inside the given microsecond range
(relative to the file's time zero) and the burst windows of the fast channels.
"""

import argparse
import io
import sys


def load(path):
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
    return names, edges


def summary(names, edges):
    for ch, ev in edges.items():
        if not ev:
            print(f"ch{ch} {names[ch]}: no edges")
            continue
        rises = [t for t, v in ev if v == 1]
        falls = [t for t, v in ev if v == 0]
        widths = [f - r for r, f in zip(rises, falls) if f > r]
        print(f"ch{ch} {names[ch]}: edges {len(ev)}, pulses {len(rises)}")
        if rises:
            print(f"    first rise {rises[0] * 1e6:12.3f} us")
        if len(rises) > 1:
            gaps = [b - a for a, b in zip(rises, rises[1:])]
            print(f"    rise-to-rise {min(gaps) * 1e6:12.3f} .. {max(gaps) * 1e6:12.3f} us")
        if widths:
            print(f"    pulse width  {min(widths) * 1e6:12.3f} .. {max(widths) * 1e6:12.3f} us")


def window(names, edges, t_lo_us, t_hi_us):
    lo, hi = t_lo_us * 1e-6, t_hi_us * 1e-6
    events = sorted((t, ch, v) for ch, ev in edges.items() for t, v in ev if lo <= t <= hi)
    print(f"\nedges between {t_lo_us:g} and {t_hi_us:g} us:")
    for t, ch, v in events:
        print(f"  {t * 1e6:12.3f} us  ch{ch} {names[ch]}  {'rise' if v else 'fall'}")

    print("\nburst windows of the fast channels:")
    for ch, ev in edges.items():
        rises = [t for t, v in ev if v == 1]
        if len(rises) < 4 or (rises[1] - rises[0]) > 100e-6:
            continue
        frames = [[rises[0], rises[0], 1]]
        for t in rises[1:]:
            if t - frames[-1][1] > 100e-6:
                frames.append([t, t, 1])
            else:
                frames[-1][1] = t
                frames[-1][2] += 1
        print(f"  ch{ch} {names[ch]}: {len(frames)} bursts")
        for a, b, n in frames[:3]:
            print(f"      {a * 1e6:12.3f} .. {b * 1e6:12.3f} us  span {(b - a) * 1e6:8.3f} us, {n} pulses")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csv", help="CSV export from the logic analyzer")
    ap.add_argument("--window", nargs=2, type=float, metavar=("LO_US", "HI_US"),
                    help="also list edges and burst windows in this microsecond range")
    args = ap.parse_args()

    names, edges = load(args.csv)
    summary(names, edges)
    if args.window:
        window(names, edges, *args.window)


if __name__ == "__main__":
    sys.exit(main())
