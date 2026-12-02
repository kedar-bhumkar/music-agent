#!/usr/bin/env python3
"""Slice a two-voice SheetSage ABC score into bar ranges.

Each slice keeps the full header (X/T/M/L/Q/V/K) and both voices, so it is a
valid score on its own. Multi-bar rests (Z4) are expanded so slicing can land
inside them, mid-score meter changes are carried as inline [M:x/y] fields, and
a tie dangling at the end of a slice is dropped.

  abc_slice.py <in.abc> <out_prefix> <start:end> [<start:end> ...]
      bars are 0-based, end exclusive. Writes <out_prefix>_s1.abc, _s2.abc ...
  abc_slice.py <in.abc> --bars      # print bar count and per-bar start time
"""
import pathlib
import re
import sys

BAR_SPLIT = re.compile(r"\|")
MULTIREST = re.compile(r"^Z(\d*)$")


def parse(path):
    src = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    header, voices, meter = [], {}, {}
    cur, in_body = None, False
    for ln in src:
        s = ln.strip()
        if not in_body:
            header.append(ln)
            if s.startswith("K:"):
                in_body = True
            continue
        if not s or s.startswith("%"):
            continue
        if s.startswith("V:"):
            cur = s[2:].strip().split()[0]
            voices.setdefault(cur, [])
            meter.setdefault(cur, "4/4")
            continue
        if s.startswith("M:"):
            meter[cur] = s[2:].strip()
            voices[cur].append(("M", meter[cur]))
            continue
        for chunk in BAR_SPLIT.split(s):
            chunk = chunk.strip()
            if not chunk:
                continue
            m = MULTIREST.match(chunk)
            if m:
                for _ in range(int(m.group(1) or 1)):
                    voices[cur].append(("B", "Z"))
            else:
                voices[cur].append(("B", chunk))
    return header, voices


def bars_with_meter(items, start_meter="4/4"):
    """[(meter, bar_text)] with the meter in force at each bar."""
    out, m = [], start_meter
    for kind, val in items:
        if kind == "M":
            m = val
        else:
            out.append((m, val))
    return out


def bar_units(meter, L=16):
    a, b = meter.split("/")
    return int(a) * L // int(b)


def write_slice(header, voices, a, b, path):
    hdr_meter = next((h.strip()[2:].strip() for h in header if h.strip().startswith("M:")), "4/4")
    lines = list(header)
    for v, items in voices.items():
        bars = bars_with_meter(items, hdr_meter)[a:b]
        if bars:
            bars[-1] = (bars[-1][0], bars[-1][1].rstrip("-"))
        lines.append(f"V: {v}")
        run, prev = [], hdr_meter
        for m, txt in bars:
            if m != prev:
                if run:
                    lines.append("|".join(run) + "|")
                    run = []
                lines.append(f"M:{m}")
                prev = m
            run.append(txt)
        if run:
            lines.append("|".join(run) + "|")
    pathlib.Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    src = sys.argv[1]
    header, voices = parse(src)
    if sys.argv[2] == "--bars":
        q = next(h for h in header if h.startswith("Q:"))
        bpm = float(q.split("=")[1])
        hdr_meter = next((h.strip()[2:].strip() for h in header if h.strip().startswith("M:")), "4/4")
        bars = bars_with_meter(voices["Vocal"], hdr_meter)
        t = 0.0
        for i, (m, _) in enumerate(bars):
            print(f"{i:3d} {t:7.2f}s {m}")
            t += bar_units(m) * 60 / bpm / 4
        print(f"total {len(bars)} bars, {t:.1f}s")
        return
    prefix = sys.argv[2]
    for n, rng in enumerate(sys.argv[3:], 1):
        a, b = (int(x) for x in rng.split(":"))
        write_slice(header, voices, a, b, f"{prefix}_s{n}.abc")
        print(f"wrote {prefix}_s{n}.abc  bars {a}-{b - 1}")


if __name__ == "__main__":
    main()
