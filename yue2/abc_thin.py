#!/usr/bin/env python3
"""Merge ornamental short notes so the Vocal line has ~one note per syllable.

SheetSage2 transcribes every pitch movement as its own note, so an ornamented
Indian vocal line comes back with far more onsets than the singer has
syllables (466 onsets against 287 syllables on one 5-minute song, with 70% of
the notes single sixteenths). YuE2 maps syllables to onsets, so the surplus
forces the model either to hold words across several notes or to cram them.

Merging runs of consecutive short notes into one longer note keeps the
rhythm, the bar arithmetic and the total duration exactly, while bringing the
onset count down toward the syllable count. The first note of each run keeps
its pitch -- that is where the syllable lands; the glide through the rest of
the run is what gets dropped.

This changes the melody: ornaments are lost. That is the trade for clean
diction, and it only ever applies to the Vocal voice -- Ins is untouched.

  abc_thin.py <in.abc> <out.abc> [--target-onsets N] [--max-merge N]
"""
import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import abc_check

NOTE = re.compile(r"([A-Ga-gz])([,']*)(\d*)")
INLINE = re.compile(r"\[[A-Za-z]:[^\]]*\]")


def parse_bar(bar):
    """Bar text -> list of (pitch, octave, duration). z is a rest."""
    out = []
    bar = INLINE.sub("", bar)
    for m in NOTE.finditer(bar):
        out.append([m.group(1), m.group(2), int(m.group(3) or 1)])
    return out


def render_bar(items):
    s = ""
    for p, o, d in items:
        s += f"{p}{o}" + (str(d) if d != 1 else "")
    return s


def thin_bar(items, max_merge, short=1):
    """Merge runs of consecutive <=short notes, keeping the first pitch."""
    out, i, merged = [], 0, 0
    while i < len(items):
        p, o, d = items[i]
        if p == "z" or d > short:
            out.append([p, o, d])
            i += 1
            continue
        run_dur, j = d, i + 1
        while (j < len(items) and items[j][0] != "z"
               and items[j][2] <= short
               and (j - i + 1) <= max_merge):
            run_dur += items[j][2]
            j += 1
        if j - i > 1:
            merged += (j - i) - 1
        out.append([p, o, run_dur])
        i = j
    return out, merged


def count_onsets(path):
    src = pathlib.Path(path).read_text(encoding="utf-8")
    cur, n = None, 0
    for ln in src.splitlines():
        s = ln.strip()
        if s.startswith("V:"):
            cur = s[2:].strip().split()[0] if len(s) > 2 else None
            continue
        if re.match(r"^[XTMLQK%]", s) or not s or cur != "Vocal":
            continue
        for m in NOTE.finditer(s):
            if m.group(1) != "z":
                n += 1
    return n


def thin(src, dst, max_merge):
    lines = pathlib.Path(src).read_text(encoding="utf-8").splitlines()
    cur, out, total_merged = None, [], 0
    for ln in lines:
        s = ln.strip()
        if s.startswith("V:"):
            cur = s[2:].strip().split()[0] if len(s) > 2 else None
            out.append(ln)
            continue
        if not s or s.startswith("%") or re.match(r"^[XTMLQK]:", s):
            out.append(ln)
            continue
        if cur != "Vocal":
            out.append(ln)
            continue
        bars = s.split("|")
        new = []
        for b in bars:
            raw = b.strip()
            if not raw or re.match(r"^Z\d*$", raw):
                new.append(b)
                continue
            items = parse_bar(raw)
            before = sum(d for _, _, d in items)
            thinned, m = thin_bar(items, max_merge)
            after = sum(d for _, _, d in thinned)
            if after != before:          # never alter a bar's length
                new.append(b)
                continue
            total_merged += m
            new.append(render_bar(thinned))
        out.append("|".join(new))
    pathlib.Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8",
                                 newline="\n")
    return total_merged


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--target-onsets", type=int,
                    help="stop at the smallest merge width that reaches this")
    ap.add_argument("--max-merge", type=int, default=2,
                    help="most notes to fuse into one (default 2)")
    a = ap.parse_args()

    before_onsets = count_onsets(a.src)
    before = abc_check.analyse(a.src)
    print(f"before: {before_onsets} vocal onsets, bars {before['bars']}, "
          f"{len(before['problems'])} problem(s)")

    widths = ([2, 3, 4] if a.target_onsets else [a.max_merge])
    for w in widths:
        merged = thin(a.src, a.dst, w)
        after_onsets = count_onsets(a.dst)
        after = abc_check.analyse(a.dst)
        print(f"  max-merge {w}: {before_onsets} -> {after_onsets} onsets "
              f"({merged} merges), bars {after['bars']}, "
              f"{len(after['problems'])} problem(s)")
        if a.target_onsets and after_onsets <= a.target_onsets:
            break

    final = abc_check.analyse(a.dst)
    if final["bars"] != before["bars"]:
        print("WARNING bar counts changed -- do not use")
    if final["problems"]:
        print(f"WARNING {len(final['problems'])} bar problem(s) introduced")
        for p in final["problems"][:5]:
            print("   ", p)
    else:
        print("bar arithmetic intact, 0 problems")


if __name__ == "__main__":
    main()
