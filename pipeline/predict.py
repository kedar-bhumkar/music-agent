#!/usr/bin/env python3
"""Predict how a render will go, before spending 10-15 minutes of GPU on it.

Every check here is computable from the chosen options plus the transcribed
score -- no model, no guessing. Each risk carries the evidence it came from so
a prediction can be checked against what earshot measures afterwards.

  predict.py --abc yue2/x.abc --style-file yue2/x_style.txt \
             [--lyrics-file yue2/x_lyrics.txt] [--cfg 1.0] [--name x]

Writes out/<name>.predict.json when --name is given, so verify_renders.py can
score the prediction against the measurement.
"""
import argparse
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "yue2"))
import abc_check

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import config  # noqa: E402

OUT = pathlib.Path(config.OUT_DIR)

# Keys whose sharp-side spelling has drifted in practice. Four renders from a
# K:A#m score all missed it; C/A/F minor scores landed. See SKILL.md.
SHARP_RISK = {"A#m", "D#m", "G#m", "A#", "D#", "G#", "C#m", "F#m"}


def syllables(text):
    return sum(len(re.findall(r"[aeiou]+", l.lower()))
               for l in text.splitlines()
               if l.strip() and not l.strip().startswith("["))


def vocal_onsets(abc_path):
    src = pathlib.Path(abc_path).read_text(encoding="utf-8")
    voc, cur = [], None
    for ln in src.splitlines():
        s = ln.strip()
        if s.startswith("V:"):
            cur = s[2:].strip().split()[0] if len(s) > 2 else None
        elif cur == "Vocal" and s and not s.startswith(
                ("%", "X:", "T:", "M:", "L:", "Q:", "K:")):
            voc.append(s)
    return len(re.findall(r"[A-Ga-g][,']*\d*", " ".join(voc)))


def score_key(abc_path):
    for ln in pathlib.Path(abc_path).read_text(encoding="utf-8").splitlines():
        if ln.strip().startswith("K:"):
            return ln.strip()[2:].strip()
    return None


def assess(abc, style_text, lyrics_text, cfg, source_bpm=None):
    risks = []      # (severity, label, detail, lever)
    facts = {}

    res = abc_check.analyse(abc)
    secs, bars, bpm = abc_check.duration(abc)
    key = score_key(abc)
    facts.update(bars=bars, bpm=bpm, seconds=round(secs, 1), key=key,
                 problems=len(res["problems"]))

    # --- the one that has been wrong on every render so far ---
    if cfg is not None and cfg <= 1.0:
        risks.append((
            "HIGH", "CFG disabled",
            f"cfg_scale={cfg} turns off guidance for style and lyrics "
            f"(the node's own tooltip). The model is free-running: the style "
            f"string exerts no guidance pressure.",
            "raise cfg_scale (try 1.5-3.0) and A/B it"))

    # --- diction density ---
    if lyrics_text:
        syl = syllables(lyrics_text)
        ons = vocal_onsets(abc)
        ratio = syl / ons if ons else 0
        facts.update(syllables=syl, onsets=ons, ratio=round(ratio, 2))
        if ratio > 0.85:
            risks.append(("HIGH", "Lyrics crowded",
                          f"{syl} syllables over {ons} notes (ratio "
                          f"{ratio:.2f}); words will be rushed.",
                          "cut lines until ratio is near 0.6"))
        elif ratio > 0.75:
            risks.append(("MED", "Lyrics dense",
                          f"ratio {ratio:.2f}; diction may feel tight.",
                          "drop a line or two per verse"))
        elif ratio < 0.45:
            risks.append(("MED", "Very sparse lyrics",
                          f"ratio {ratio:.2f}; expect long melisma and "
                          f"wordless stretches.",
                          "add lines, or switch to an instrumental"))
    else:
        risks.append(("MED", "No lyrics with a vocal score",
                      "the Vocal voice still carries notes, so expect "
                      "wordless vocalise rather than a clean instrumental.",
                      "move Vocal notes into Ins, or supply lyrics"))

    # --- key spelling ---
    # RETRACTED 2026-10-23. This flagged sharp-side keys as drift-prone after
    # four renders from a K:A#m score missed their key. The real cause was a
    # regex bug that made abc_fix corrupt five bars of that score. No evidence
    # links enharmonic spelling to key drift, so the check is disabled rather
    # than deleted -- if a *validated* score drifts repeatedly, revisit it.
    if False and key and key in SHARP_RISK:   # noqa: disabled, see above
        risks.append(("MED", "Sharp-side key", "", ""))

    # --- tempo change magnitude ---
    if source_bpm and bpm:
        factor = bpm / source_bpm
        facts["tempo_factor"] = round(factor, 2)
        if factor >= 1.4 or factor <= 0.72:
            risks.append(("HIGH", "Large tempo change",
                          f"{source_bpm} -> {bpm:.0f} BPM ({factor:.2f}x). "
                          f"The melody's character will change substantially, "
                          f"not just its speed.",
                          "pick a tempo nearer the source, or accept the "
                          "re-characterisation"))
        elif factor >= 1.2 or factor <= 0.85:
            risks.append(("LOW", "Moderate tempo change",
                          f"{source_bpm} -> {bpm:.0f} BPM ({factor:.2f}x).",
                          "none needed"))

    # --- style string shape ---
    st = style_text.strip()
    words = len(st.split())
    named = len([c for c in st.split(",") if c.strip()])
    facts.update(style_words=words, style_clauses=named)
    if words > 45:
        risks.append(("MED", "Style string long",
                      f"{words} words. Upstream examples run ~20; long "
                      f"strings dilute and instruments compete.",
                      "trim to the 3-4 instruments that matter"))
    instruments = re.findall(
        r"\b(harmonium|tabla|dholak|sarangi|santoor|bansuri|sitar|tumbi|"
        r"shehnai|piano|violin|guitar|synth|supersaw|pad|bass|drums|brass|"
        r"trumpet|horn|strings|accordion|bongo|conga|organ|flute)\b",
        st, re.I)
    uniq = {i.lower() for i in instruments}
    facts["instruments_named"] = len(uniq)
    if len(uniq) > 6:
        risks.append(("MED", "Too many instruments",
                      f"{len(uniq)} named. Three to five render distinctly; "
                      f"more tend to average into mush.",
                      "keep the 3-4 that define the sound"))

    # --- BPM agreement between score and style ---
    m = re.search(r"(\d{2,3})\s*BPM", st, re.I)
    if m and bpm:
        said = int(m.group(1))
        if abs(said - bpm) > 1:
            risks.append(("HIGH", "Style/score BPM disagree",
                          f"style says {said} BPM, score is {bpm:.0f}.",
                          "make them match"))

    # --- key agreement ---
    mk = re.search(r"\b([A-G][b#]?)\s*(minor|major|m)\b", st)
    if mk and key:
        said = (mk.group(1) + ("m" if mk.group(2).startswith("m")
                               and mk.group(2) != "major" else "")).replace(" ", "")
        norm = key.replace("min", "m").strip()
        if said.rstrip("m").upper() != norm.rstrip("m").upper():
            risks.append(("MED", "Style/score key disagree",
                          f"style says {mk.group(0)}, score is K:{key}.",
                          "make them match"))

    # --- groove vs the score's meter ---
    meters = set()
    for ln in pathlib.Path(abc).read_text(encoding="utf-8").splitlines():
        if ln.strip().startswith("M:"):
            meters.add(ln.strip()[2:].strip())
    facts["meters"] = ",".join(sorted(meters)) or "?"
    six = re.search(r"\b(dadra|six-beat|6/8)\b", style_text, re.I)
    if six and meters and not any(m.startswith(("6/", "3/", "12/"))
                                  for m in meters):
        risks.append(("MED", "Groove/meter mismatch",
                      f"style asks for a 6-beat feel ({six.group(1)}) but the "
                      f"score is {facts['meters']}. The bars will not divide "
                      f"into the groove the style names.",
                      "use keherwa (8-beat, maps onto 4/4) or accept that the "
                      "tabla will fight the bar lines"))

    # --- very strong guidance can override the score ---
    if cfg is not None and cfg >= 2.5:
        risks.append(("MED", "Very strong CFG",
                      f"cfg_scale={cfg}. At 2.0 a render flipped an F minor "
                      f"score to F major; higher guidance pushes the style "
                      f"harder and can override the score's own harmony.",
                      "1.5-2.0 if the score's key and mode matter"))

    # --- generation length ---
    if secs > 300:
        risks.append(("LOW", "Long generation",
                      f"{secs/60:.1f} min. Coherence tends to loosen over "
                      f"long autoregressive runs, and this is near the "
                      f"longest we have rendered.",
                      "none; just expect more drift than a 3 min take"))

    if facts["problems"]:
        risks.append(("HIGH", "Score has bar errors",
                      f"{facts['problems']} bar(s) do not match the meter.",
                      "run abc_fix.py before rendering"))

    return facts, risks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--abc", required=True)
    ap.add_argument("--style-file", required=True)
    ap.add_argument("--lyrics-file")
    ap.add_argument("--cfg", type=float, default=1.0)
    ap.add_argument("--source-bpm", type=float)
    ap.add_argument("--name")
    a = ap.parse_args()

    style = pathlib.Path(a.style_file).read_text(encoding="utf-8")
    lyr = (pathlib.Path(a.lyrics_file).read_text(encoding="utf-8")
           if a.lyrics_file and os.path.isfile(a.lyrics_file) else "")

    facts, risks = assess(a.abc, style, lyr, a.cfg, a.source_bpm)

    print("\nSCORE FACTS")
    for k, v in facts.items():
        print(f"  {k:20} {v}")

    order = {"HIGH": 0, "MED": 1, "LOW": 2}
    risks.sort(key=lambda r: order[r[0]])
    print(f"\nPREDICTED RISKS ({len(risks)})")
    if not risks:
        print("  none -- nothing in the spec looks self-defeating")
    for sev, label, detail, lever in risks:
        print(f"\n  [{sev}] {label}")
        print(f"        {detail}")
        print(f"        lever: {lever}")

    if a.name:
        OUT.mkdir(parents=True, exist_ok=True)
        p = OUT / f"{a.name}.predict.json"
        p.write_text(json.dumps(
            {"facts": facts,
             "risks": [{"severity": s, "label": l, "detail": d, "lever": v}
                       for s, l, d, v in risks]},
            indent=2), encoding="utf-8")
        print(f"\nprediction -> {p}")


if __name__ == "__main__":
    main()
