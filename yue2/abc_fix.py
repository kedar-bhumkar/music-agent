"""Repair bars whose duration does not match the meter, and optionally retime.

SheetSage2 occasionally emits a bar that is short (or long) by a few units.
Short bars are padded with a trailing rest; long bars are reported but left
alone, since trimming would have to decide which note to shorten.

  abc_fix.py <in.abc> <out.abc> [--set-tempo BPM]

Retiming with --set-tempo rewrites only the Q: header. Notes and bars are
untouched, so the score plays at the new tempo and its duration scales by
old_bpm / new_bpm.
"""
import re
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import abc_check

# Octave markers must be one character class. r"('*|,*)" matches '* first
# (empty), leaves the comma unconsumed, and (\d*) then cannot reach the digit,
# so A,2 counted as 1 unit. That made correct bars look short, and this tool
# "repaired" them by padding -- corrupting five bars of a clean score.
NOTE = re.compile(r"([A-Ga-gz])([,']*)(\d*)")
ZBAR = re.compile(r"^Z(\d*)$")
# Inline fields such as [K:Cm] appear mid-bar; their letters are not notes.
INLINE = re.compile(r"\[[A-Za-z]:[^\]]*\]")


def bar_len(bar):
    bar = INLINE.sub("", bar)
    return sum(int(n) if n else 1 for _, _, n in NOTE.findall(bar))


def fix(src, dst):
    lines = pathlib.Path(src).read_text(encoding="utf-8").splitlines()
    L_num, L_den = 1, 16
    meter = {"Vocal": (4, 4), "Ins": (4, 4)}
    voice = None
    out = []
    padded = long_bars = 0

    for line in lines:
        s = line.strip()
        if not s or s.startswith("%"):
            out.append(line); continue
        if re.match(r"^[XTMLQK]:", s):
            if s.startswith("L:"):
                a, b = s[2:].split("/"); L_num, L_den = int(a), int(b)
            elif s.startswith("M:"):
                a, b = s[2:].split("/")
                if voice:
                    meter[voice] = (int(a), int(b))
                else:
                    for v in meter:
                        meter[v] = (int(a), int(b))
            out.append(line); continue
        if s.startswith("V:"):
            n = s[2:].strip().split()[0]
            if n in ("Vocal", "Ins"):
                voice = n
            out.append(line); continue
        if voice is None:
            out.append(line); continue

        expect = int(round((meter[voice][0] / meter[voice][1]) / (L_num / L_den)))
        parts = s.split("|")
        rebuilt = []
        for t in parts:
            raw = t.strip()
            if not raw or ZBAR.match(raw):
                rebuilt.append(t); continue
            n = bar_len(raw)
            if n < expect:
                deficit = expect - n
                rebuilt.append(t + ("z" if deficit == 1 else f"z{deficit}"))
                padded += 1
            else:
                if n > expect:
                    long_bars += 1
                    print(f"  LONG  bar '{raw}' = {n} units, expected "
                          f"{expect} (left as-is)")
                rebuilt.append(t)
        out.append("|".join(rebuilt))

    pathlib.Path(dst).write_text("\n".join(out) + "\n", encoding="utf-8",
                                 newline="\n")
    return padded, long_bars


def set_tempo(path, bpm):
    """Rewrite the Q: header in place. Returns (old_bpm, new_bpm)."""
    p = pathlib.Path(path)
    lines = p.read_text(encoding="utf-8").splitlines()
    old = None
    for i, line in enumerate(lines):
        if line.strip().startswith("Q:"):
            m = re.search(r"=\s*(\d+)", line)
            if m:
                old = int(m.group(1))
            lines[i] = f"Q:1/4={bpm}"
            break
    else:
        raise SystemExit("no Q: header found -- cannot set tempo")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return old, bpm


if __name__ == "__main__":
    argv = sys.argv[1:]
    bpm = None
    if "--set-tempo" in argv:
        i = argv.index("--set-tempo")
        try:
            bpm = int(argv[i + 1])
        except (IndexError, ValueError):
            sys.exit("--set-tempo needs an integer BPM")
        del argv[i:i + 2]
    if len(argv) != 2:
        sys.exit("usage: abc_fix.py <in.abc> <out.abc> [--set-tempo BPM]")
    src, dst = argv[0], argv[1]

    before = abc_check.analyse(src)
    print(f"before: {len(before['problems'])} problem(s), "
          f"bars {before['bars']}")
    padded, longs = fix(src, dst)
    print(f"padded {padded} short bar(s); {longs} long bar(s) left alone")
    after = abc_check.analyse(dst)
    print(f"after : {len(after['problems'])} problem(s), bars {after['bars']}")
    for p in after["problems"][:10]:
        print("  ", p)
    if before["bars"] != after["bars"]:
        print("WARNING bar counts changed -- inspect before using")
    if bpm is not None:
        o, n = set_tempo(dst, bpm)
        secs, nbars, _ = abc_check.duration(dst)
        print(f"tempo : {o} -> {n} BPM  ({nbars} bars = {secs:.1f}s "
              f"/ {secs / 60:.2f} min)")
