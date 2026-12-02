#!/usr/bin/env python3
"""Measure rendered tracks with earshot and compare against what was asked for.

earshot's own LIMITS.md puts tempo of steady music, loudness, timing, silence
and envelope in its *trustworthy* column, and genre/mood in *hints only*. So
this reads the meters and says nothing about style.

Run with earshot's venv python so the models load once for the whole batch:
  <EARSHOT_VENV>/Scripts/python.exe pipeline/verify_renders.py [name ...]
"""
import json
import os
import pathlib
import sys

from earshot import api

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

# The daily routine points these at its own day folder; defaults keep the
# manual workflow unchanged.
OUT = pathlib.Path(os.environ.get("VERIFY_DIR") or config.OUT_DIR)
EXT = os.environ.get("VERIFY_EXT", "flac")

# name -> (asked BPM, score-implied seconds), copied from each render's log.
# Add one line per take you render, e.g.
#     "my_song_rock": (104, 257.9),
EXPECTED = {
}


def dig(d, *keys, default=None):
    """Fetch the first present key from a possibly nested result dict."""
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] is not None:
            return d[k]
    for v in (d or {}).values():
        if isinstance(v, dict):
            got = dig(v, *keys, default=None)
            if got is not None:
                return got
    return default


def main():
    extra = OUT / "expected.json"
    if extra.exists():
        EXPECTED.update({k: tuple(v) for k, v in
                         json.loads(extra.read_text(encoding="utf-8")).items()})
    names = sys.argv[1:] or list(EXPECTED)
    rows = []
    raw_dump = {}

    for name in names:
        f = OUT / f"{name}.{EXT}"
        if not f.exists():
            print(f"  MISSING {f}")
            continue
        r = api.measure(str(f), music=True)
        raw_dump[name] = r

        asked_bpm, want_s = EXPECTED.get(name, (None, None))
        rows.append({
            "name": name,
            "asked_bpm": asked_bpm,
            "meas_bpm": r.get("tempo"),
            "want_s": want_s,
            "dur_s": r.get("duration"),
            # key is a ranked list of {key, r}; keep the best candidate only
            "key": (r["key"][0] if isinstance(r.get("key"), list) and r["key"]
                    else r.get("key")),
            "lufs": r.get("lufs"),
            "peak": r.get("true_peak_dbtp"),
            "lra": r.get("lra_lu"),
            "clipped": r.get("clipped_samples"),
            # Ending evidence: a long final decay reads as a deliberate close;
            # an abrupt cut with no tail suggests truncation.
            "decay_ms": r.get("decay_ms"),
            "silence_frac": r.get("digital_silence_frac"),
            "onsets": r.get("onset_count"),
            "beat_jitter": r.get("beat_ibi_std_ms"),
        })

    def f2(v, s="{:.1f}"):
        return s.format(v) if isinstance(v, (int, float)) else "-"

    w = max((len(x["name"]) for x in rows), default=4)
    print()
    print(f"{'take':<{w}}  {'ask':>4} {'meas':>6} {'drift':>6} {'key':>5} "
          f"{'dur':>7} {'short':>6} {'LUFS':>7} {'peak':>6} {'LRA':>5} "
          f"{'decay':>7} {'clip':>5}")
    print("-" * (w + 74))
    for x in rows:
        mb, ab = x["meas_bpm"], x["asked_bpm"]
        drift = f"{mb - ab:+.1f}" if (mb is not None and ab) else "-"
        short = (f"{x['want_s'] - x['dur_s']:.1f}"
                 if (x["dur_s"] and x["want_s"]) else "-")
        k = x["key"]
        kstr = (f"{k['key']} {k['r']:.2f}" if isinstance(k, dict)
                else str(k or "-"))
        print(f"{x['name']:<{w}}  {ab if ab else '-':>4} "
              f"{f2(mb):>6} {drift:>6} {kstr:>14} "
              f"{f2(x['dur_s']):>7} {short:>6} {f2(x['lufs']):>7} "
              f"{f2(x['peak']):>6} {f2(x['lra']):>5} "
              f"{f2(x['decay_ms'], '{:.0f}'):>7} "
              f"{f2(x['clipped'], '{:.0f}'):>5}")

    # Score each prediction against what was actually measured. The point of
    # the loop is to find out which thresholds are right, so report misses.
    for x in rows:
        pf = OUT / f"{x['name']}.predict.json"
        if not pf.exists():
            continue
        pred = json.loads(pf.read_text(encoding="utf-8"))
        print(f"\nPREDICTION vs MEASUREMENT -- {x['name']}")
        want_key = (pred["facts"].get("key") or "").rstrip("m").upper()
        got = x["key"]
        got_key = (got.get("key", "") if isinstance(got, dict) else "")
        # Tonic AND mode both have to agree. Matching the tonic alone called
        # an F minor score rendered as F major a "HIT", which it is not --
        # the mode flip is exactly the kind of drift worth catching.
        raw = (pred["facts"].get("key") or "")
        want_minor = raw.rstrip().endswith("m") or "min" in raw.lower()
        got_minor = "minor" in got_key.lower()
        tonic_ok = bool(want_key) and got_key.upper().startswith(want_key)
        if tonic_ok and want_minor == got_minor:
            verdict = "HIT"
        elif tonic_ok:
            verdict = f"MODE FLIP ({'minor->major' if want_minor else 'major->minor'})"
        else:
            verdict = "MISS"
        print(f"  key    score K:{raw} -> measured {got_key or '?'}  "
              f"[{verdict}]")
        short = ((x["want_s"] - x["dur_s"])
                 if (x["dur_s"] and x["want_s"]) else None)
        if short is not None:
            print(f"  length {short:+.1f}s vs score; decay "
                  f"{x['decay_ms'] or 0:.0f} ms -> "
                  f"{'clean fade' if (x['decay_ms'] or 0) > 2000 else 'possible cut'}")
        print(f"  clipping {x['clipped']} sample(s) at "
              f"{x['peak'] if x['peak'] is not None else '?'} dBTP")
        for r in pred["risks"]:
            print(f"  [{r['severity']}] {r['label']} -- predicted; "
                  f"not measurable by earshot"
                  if r["label"] in ("CFG disabled", "Too many instruments",
                                    "Style string long", "Long generation")
                  else f"  [{r['severity']}] {r['label']}")

    dump = OUT / "_earshot_measure.json"
    dump.write_text(json.dumps(raw_dump, indent=2, default=str),
                    encoding="utf-8")
    print(f"\nfull results -> {dump}")
    if rows:
        print(f"result keys available: {sorted(raw_dump[rows[0]['name']].keys())}")


if __name__ == "__main__":
    main()
