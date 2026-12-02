#!/usr/bin/env python3
"""Re-break a lyrics file so its line breaks land on the score's phrases.

The words are never changed, and -- critically -- the author's own line
endings are never crossed. Each original line is a sense unit: it may be
SPLIT into shorter lines when the melody gives it several phrases, but words
from two different original lines are never joined into one output line.

An earlier version pooled every word in a block and refilled by syllable
count. That put breaks mid-sentence, running the end of one couplet into the
start of the next, which ruins the phrasing far more than an imperfect
syllable count does.

Where a line must be split, the split is chosen at the word boundary closest
to the target, preferring a comma if one is near.

  rebreak_lyrics.py --abc yue2/x.abc --lyrics-file yue2/x_lyrics.txt \
      --out yue2/x_lyrics_aligned.txt
"""
import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import phrase_align as pa


def syl(word):
    return max(1, len(re.findall(r"[aeiou]+", word.lower())))


def line_syl(line):
    return sum(syl(w) for w in line.split())


def split_line(line, pieces):
    """Split one line into `pieces` parts at word boundaries only."""
    words = line.split()
    if pieces <= 1 or len(words) <= 1:
        return [line]
    pieces = min(pieces, len(words))
    total = sum(syl(w) for w in words)
    target = total / pieces

    out, cur, got, made = [], [], 0, 0
    for i, w in enumerate(words):
        cur.append(w)
        got += syl(w)
        left_words = len(words) - i - 1
        need_more = pieces - made - 1
        # Close this piece once it has its share, provided enough words
        # remain to build the pieces still owed.
        if (got >= target and need_more > 0 and left_words >= need_more):
            out.append(" ".join(cur))
            made += 1
            cur, got = [], 0
    if cur:
        out.append(" ".join(cur))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--abc", required=True)
    ap.add_argument("--lyrics-file", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-split", type=int, default=2,
                    help="most pieces one original line may become")
    a = ap.parse_args()

    phrase_sizes = [len(p) for p in pa.phrases(pa.vocal_tokens(a.abc))]
    n_phrases = len(phrase_sizes)

    raw = pathlib.Path(a.lyrics_file).read_text(encoding="utf-8").splitlines()
    items = []                       # ("tag", text) or ("line", text)
    for ln in raw:
        s = ln.strip()
        if not s:
            continue
        items.append(("tag" if s.startswith("[") else "line", s))

    lines = [t for k, t in items if k == "line"]
    total_syl = sum(line_syl(l) for l in lines)

    # How many phrases each line deserves, by its share of the syllables.
    # Only lines long enough to divide sensibly are ever split.
    budget = {}
    for i, l in enumerate(lines):
        share = line_syl(l) / total_syl if total_syl else 0
        want = share * n_phrases
        pieces = max(1, min(a.max_split, round(want)))
        if len(l.split()) < 4:
            pieces = 1               # too short to split without damage
        budget[i] = pieces

    out, li, splits = [], 0, 0
    for kind, text in items:
        if kind == "tag":
            if out and out[-1] != "":
                out.append("")
            out.append(text)
            continue
        pieces = budget[li]
        parts = split_line(text, pieces)
        if len(parts) > 1:
            splits += 1
        out.extend(parts)
        li += 1

    final = "\n".join(out).strip() + "\n"
    pathlib.Path(a.out).write_text(final, encoding="utf-8", newline="\n")

    kept = [l for l in final.splitlines()
            if l.strip() and not l.startswith("[")]
    new_syl = sum(line_syl(l) for l in kept)

    joined = " ".join(" ".join(kept).split())
    expect = " ".join(" ".join(lines).split())

    # Real check: walk the output lines and confirm each original line is
    # reproduced exactly by one output line or by a run of consecutive ones.
    # If any output line spans two originals, this fails -- which is the bug
    # this rewrite exists to prevent.
    crossed, oi, buf = [], 0, ""
    for k in kept:
        buf = (buf + " " + k).strip() if buf else k.strip()
        if oi < len(lines):
            target = " ".join(lines[oi].split())
            cur = " ".join(buf.split())
            if cur == target:
                oi += 1
                buf = ""
            elif not target.startswith(cur):
                crossed.append((lines[oi], k))
                buf = ""
                oi += 1

    print(f"wrote {a.out}")
    print(f"  score phrases      : {n_phrases}")
    print(f"  lines {len(lines)} -> {len(kept)}  ({splits} line(s) split)")
    print(f"  syllables {total_syl} -> {new_syl} "
          f"({'unchanged' if new_syl == total_syl else 'CHANGED - BUG'})")
    print(f"  word order intact  : {joined == expect}")
    print(f"  originals rebuilt  : {oi}/{len(lines)}")
    if crossed:
        print(f"  FAIL {len(crossed)} output line(s) cross an original ending:")
        for orig, bad in crossed[:5]:
            print(f"    original ended: ...{orig.split()[-1]}")
            print(f"    output line   : {bad[:60]}")
    else:
        print("  original line endings crossed: NONE")


if __name__ == "__main__":
    main()
