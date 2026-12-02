#!/usr/bin/env python3
"""Compare a score's vocal phrases against a lyrics file's line breaks.

The global syllable/onset ratio can look healthy while individual lines are
badly matched: a line that ends on a long held note gets its last syllable
stretched, and a line starting with no rest before it gets rushed. That is a
per-phrase problem, so measure per phrase.

A phrase here is a run of vocal notes bounded by a rest of >= GAP units (or a
whole-bar rest). Within a phrase, each note onset is one singable position,
and the longest note tells you where a syllable will be held.

  phrase_align.py --abc yue2/x.abc --lyrics-file yue2/x_lyrics.txt
"""
import argparse
import pathlib
import re

TOKEN = re.compile(r"(?:(Z)(\d*))|(?:([A-Ga-g])([,']*)(\d*))|(?:(z)(\d*))")
INLINE = re.compile(r"\[[A-Za-z]:[^\]]*\]")
# Phrase boundary, in L: units. Must match the score's own resolution: at
# L:1/16 these melodies separate phrases with single-unit rests, so a
# quarter-note threshold (4) merges several real phrases into one 40-note
# block and invents "extreme stretch" that is not there. 1 is right here.
GAP = 1


def vocal_tokens(abc_path):
    """Yield (kind, value) for the Vocal voice: ('n', dur) or ('r', dur)."""
    src = pathlib.Path(abc_path).read_text(encoding="utf-8")
    L_num, L_den = 1, 16
    cur = None
    out = []
    for ln in src.splitlines():
        s = ln.strip()
        if not s or s.startswith("%"):
            continue
        if s.startswith("L:"):
            a, b = s[2:].split("/")
            L_num, L_den = int(a), int(b)
            continue
        if s.startswith("V:"):
            cur = s[2:].strip().split()[0] if len(s) > 2 else None
            continue
        if re.match(r"^[XTMQK]:", s) or cur != "Vocal":
            continue
        s = INLINE.sub("", s)
        for m in TOKEN.finditer(s):
            if m.group(1):                      # whole-bar rest Zn
                bars = int(m.group(2) or 1)
                out.append(("r", bars * 16))
            elif m.group(3):                    # a note
                out.append(("n", int(m.group(5) or 1)))
            elif m.group(6):                    # a rest zn
                out.append(("r", int(m.group(7) or 1)))
    return out


def phrases(tokens):
    """Group note onsets into phrases split on rests of >= GAP units."""
    out, cur = [], []
    for kind, dur in tokens:
        if kind == "n":
            cur.append(dur)
        elif dur >= GAP and cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def syllables(line):
    return len(re.findall(r"[aeiou]+", line.lower()))


def lyric_lines(path):
    return [l.strip() for l in
            pathlib.Path(path).read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.strip().startswith("[")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--abc", required=True)
    ap.add_argument("--lyrics-file", required=True)
    ap.add_argument("--show", type=int, default=24)
    a = ap.parse_args()

    ph = phrases(vocal_tokens(a.abc))
    lines = lyric_lines(a.lyrics_file)

    print(f"score phrases : {len(ph)}")
    print(f"lyric lines   : {len(lines)}")
    print(f"total onsets  : {sum(len(p) for p in ph)}")
    print(f"total syllabs : {sum(syllables(l) for l in lines)}")

    print(f"\n{'#':>3} {'onsets':>6} {'longest':>7} {'syll':>5} {'delta':>6}  verdict")
    print("-" * 56)
    bad = 0
    for i in range(max(len(ph), len(lines))):
        p = ph[i] if i < len(ph) else None
        l = lines[i] if i < len(lines) else None
        ons = len(p) if p else 0
        longest = max(p) if p else 0
        syl = syllables(l) if l else 0
        if not p:
            print(f"{i+1:>3} {'-':>6} {'-':>7} {syl:>5} {'':>6}  "
                  f"LINE WITH NO PHRASE")
            bad += 1
            continue
        if not l:
            print(f"{i+1:>3} {ons:>6} {longest:>7} {'-':>5} {'':>6}  "
                  f"PHRASE WITH NO WORDS (vocalise)")
            continue
        d = syl - ons
        if d >= 3:
            v, bad = f"CROWDED  +{d} syllables", bad + 1
        elif d <= -3:
            v, bad = f"STRETCHED {d} (held notes)", bad + 1
        else:
            v = "ok"
        if longest >= 8:
            v += f"  | long note {longest}u -> sustain"
        print(f"{i+1:>3} {ons:>6} {longest:>7} {syl:>5} {d:>+6}  {v}")
        if i + 1 >= a.show:
            print(f"    ... {max(len(ph), len(lines)) - a.show} more")
            break

    print(f"\nmismatched lines: {bad} / {min(len(ph), len(lines))}")
    if len(ph) != len(lines):
        print(f"STRUCTURAL: {len(lines)} lines against {len(ph)} phrases -- "
              f"the model must guess where to break, which is what produces "
              f"a stretched word followed by a rushed one.")


if __name__ == "__main__":
    main()
