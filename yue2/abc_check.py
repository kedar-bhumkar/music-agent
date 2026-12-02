"""Validate a YuE2 ABC score and report bars, sections and timing.

Importable: analyse(path) / duration(path). Run directly for a report.

Bar counting handles `Zn` multi-bar rests (one pipe, n bars), which a naive
pipe count gets wrong -- that is the difference between 64 and 92 bars on the
afsana rock score.
"""
import re
import sys
import pathlib

# The octave markers must be ONE character class, not an alternation.
# r"('*|,*)" tries '* first, matches empty, leaves the comma unconsumed, and
# then (\d*) cannot reach the digit -- so A,2 counted as 1 unit instead of 2
# and bars full of low-octave notes were reported short when they were fine.
NOTE = re.compile(r"([A-Ga-gz])([,']*)(\d*)")
# Inline fields such as [K:Cm] appear mid-bar; their letters are not
# notes. Strip them before any note matching.
INLINE = re.compile(r"\[[A-Za-z]:[^\]]*\]")
ZBAR = re.compile(r"^Z(\d*)$")


def bar_units(bar):
    """('Z', n) for an n-bar rest, else ('BARS', duration units in the bar)."""
    bar = INLINE.sub("", bar)
    m = ZBAR.match(bar.strip())
    if m:
        return ("Z", int(m.group(1) or 1))
    total = 0
    for ch, oct_, num in NOTE.findall(bar):
        total += int(num) if num else 1
    return ("BARS", total)


def analyse(path):
    lines = pathlib.Path(path).read_text(encoding="utf-8").splitlines()
    L_num, L_den = 1, 16
    meter = {"Vocal": (4, 4), "Ins": (4, 4)}
    voice = None
    section = None
    bars = {"Vocal": 0, "Ins": 0}
    per_section = {}
    problems = []
    tempo = None                      # (beat_num, beat_den, bpm)
    # bars per (voice, meter), so meter changes mid-piece are timed correctly
    by_meter = {"Vocal": {}, "Ins": {}}

    for i, line in enumerate(lines, 1):
        s = line.strip()
        if not s:
            continue
        if s.startswith("%"):
            section = s.lstrip("% ").strip()
            per_section.setdefault(section, {"Vocal": 0, "Ins": 0,
                                             "first_line": i})
            continue
        if re.match(r"^[XTMLQK]:", s):
            if s.startswith("L:"):
                a, b = s[2:].split("/")
                L_num, L_den = int(a), int(b)
            elif s.startswith("M:"):
                a, b = s[2:].split("/")
                if voice:
                    meter[voice] = (int(a), int(b))
                else:
                    # Header M: precedes any V: line and sets the default for
                    # every voice. Without this a 6/8 score reads as 4/4.
                    for v in meter:
                        meter[v] = (int(a), int(b))
            elif s.startswith("Q:"):
                q = re.match(r"^Q:\s*(\d+)/(\d+)\s*=\s*([\d.]+)", s)
                if q:
                    tempo = (int(q.group(1)), int(q.group(2)),
                             float(q.group(3)))
            continue
        if s.startswith("V:"):
            name = s[2:].strip().split()[0]
            if name in ("Vocal", "Ins"):
                voice = name
            continue
        if voice is None:
            continue

        expect = (meter[voice][0] / meter[voice][1]) / (L_num / L_den)
        cur_m = meter[voice]
        for t in [t for t in s.split("|") if t.strip()]:
            kind, val = bar_units(t)
            n = val if kind == "Z" else 1
            bars[voice] += n
            by_meter[voice][cur_m] = by_meter[voice].get(cur_m, 0) + n
            if section:
                per_section[section][voice] += n
            if kind != "Z" and abs(val - expect) > 1e-9:
                problems.append(
                    f"line {i} [{voice}/{section}] bar '{t}' = {val} units, "
                    f"expected {int(expect)}")

    return {"bars": bars, "sections": per_section, "problems": problems,
            "tempo": tempo, "by_meter": by_meter}


def duration(path_or_result):
    """Seconds the score implies. Returns (seconds, bars, bpm) or None.

    Voices run in parallel, so the piece lasts as long as its longest voice.
    """
    r = analyse(path_or_result) if isinstance(path_or_result, (str, pathlib.Path)) \
        else path_or_result
    if not r["tempo"]:
        return None
    _, beat_den, bpm = r["tempo"]
    best, best_total = None, -1
    for voice, dist in r["by_meter"].items():
        tot = sum(dist.values())
        if tot > best_total:
            best, best_total = dist, tot
    if not best:
        return None
    seconds = 0.0
    total = 0
    for (num, den), nbars in best.items():
        beats_per_bar = num * (beat_den / den)
        seconds += nbars * beats_per_bar * (60.0 / bpm)
        total += nbars
    return seconds, total, bpm


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: abc_check.py <score.abc>")
    path = sys.argv[1]
    r = analyse(path)
    print("TOTAL BARS:", r["bars"])
    if r["tempo"]:
        print("TEMPO: %d/%d = %g BPM" % r["tempo"])
    print("\nSECTIONS (bar counts per voice):")
    for k, v in r["sections"].items():
        print(f"  {k:<12} line {v['first_line']:>3}   "
              f"Vocal={v['Vocal']:>3}  Ins={v['Ins']:>3}")
    d = duration(r)
    if d:
        print(f"\nDURATION: {d[1]} bars @ {d[2]:g} BPM = {d[0]:.1f}s "
              f"({d[0] / 60:.2f} min)   -> suggest max_duration "
              f"{min(900, round(d[0] + 15))}")
    print("\nPROBLEMS:", len(r["problems"]))
    for p in r["problems"][:40]:
        print("  ", p)


if __name__ == "__main__":
    main()
