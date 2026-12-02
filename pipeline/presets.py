#!/usr/bin/env python3
"""Option catalogue and style-string composer for the YuE2 pipeline.

Every knob you can turn, with the values YuE2 actually responds to. Anything
left unspecified is chosen at random, so a bare URL still produces a complete,
coherent style string.

  presets.py list                      # show every option
  presets.py random                    # roll a full random spec
  presets.py compose --genre sufi --vocal female_solo --bpm 130 --out style.txt
  presets.py compose --genre metal --out style.txt     # rest randomized
"""
import argparse
import json
import random
import re
import sys

# ---------------------------------------------------------------- 1. GENRE
# Each genre carries the production descriptors that define it, minus the
# instruments (chosen separately) -- these are the texture/era words.
GENRES = {
    "sufi":        ("Sufi qawwali ballad", "devotional and yearning"),
    "sufi_rock":   ("Sufi rock fusion", "ecstatic turning romantic"),
    "ghazal":      ("contemporary cinematic ghazal", "melancholic, intimate, dignified"),
    "bolly_2000s": ("mid-2000s Bollywood pop-rock", "melancholic but danceable"),
    "bolly_90s":   ("1990s Bollywood synth-pop", "bright, filmi, nostalgic"),
    "bolly_70s":   ("1970s Bollywood orchestral pop", "carefree and breezy"),
    "rock":        ("hard rock ballad", "anguished and anthemic"),
    "metal":       ("Bollywood metal fusion", "aggressive and romantic"),
    "prog":        ("progressive rock", "expansive, shifting, cinematic"),
    "edm":         ("festival EDM", "euphoric, building, release"),
    "trance":      ("melodic trance", "hypnotic and uplifting"),
    "lofi":        ("lo-fi hip hop", "hazy, nostalgic, relaxed"),
    "jazz":        ("smoky jazz ballad", "intimate and wistful"),
    "funk":        ("funk groove", "swaggering and playful"),
    "disco":       ("1970s disco", "glittering and propulsive"),
    "reggae":      ("reggae", "loose, sunlit, swaying"),
    "orchestral":  ("full orchestral film score", "sweeping and grand"),
    "folk":        ("acoustic folk", "warm, earthy, unhurried"),
    "classical":   ("Hindustani classical fusion", "meditative and ornate"),
    "drill":       ("melodic drill", "dark, sparse, menacing"),
    "synthwave":   ("retro synthwave", "neon, driving, nocturnal"),
    "gospel":      ("gospel soul", "uplifting and communal"),
    "flamenco":    ("flamenco fusion", "fiery and dramatic"),
    "ambient":     ("ambient cinematic", "weightless and still"),
}

# ------------------------------------------------------------ 2. INSTRUMENTS
# Palettes are curated sets. Three to five named instruments render more
# distinctly than eight -- a long list makes the model average them out.
INSTRUMENTS = {
    "indian_acoustic": "harmonium, tabla and dholak, bansuri flute, sarangi, tanpura drone",
    "indian_full":     "harmonium, tabla, dholak, bansuri, sarangi, santoor, bulbul tarang, group handclaps",
    "qawwali":         "harmonium, dholak, group handclaps, tabla",
    "rock_band":       "distorted electric guitar, overdriven bass, live drum kit, Hammond organ",
    "metal":           "downtuned palm-muted guitars, double-kick drums, heavy bass, lead guitar",
    "orchestral":      "string section, French horns, trumpets, timpani, grand piano",
    "strings_only":    "violin section, cello, viola, double bass",
    "electronic":      "analog synth bass, supersaw leads, gated pads, programmed drums",
    "retro_synth":     "FM synth bass, detuned synth lead, drum machine, warm pads",
    "jazz_combo":      "upright bass, brushed drums, grand piano, muted trumpet, tenor saxophone",
    "acoustic_min":    "nylon-string guitar, upright bass, light percussion",
    "piano_led":       "grand piano, soft strings, subtle bass",
    "fusion":          "harmonium, tabla, electric guitar, synth pad, fretless bass",
    "bolly_retro":     "unison violin section, brass, accordion, bongos, dholak",
    "folk_acoustic":   "acoustic guitar, mandolin, upright bass, hand percussion",
}

# ---------------------------------------------------------------- 3. VOCALS
VOCALS = {
    "female_solo":   "solo female lead vocal with ornamental slides and melisma",
    "male_solo":     "solo male lead vocal, warm and expressive",
    "male_nasal":    "high-pitched nasal emotional male lead in the upper register with ornamental slides",
    "male_deep":     "deep male lead vocal with grit and rasp",
    "female_sweet":  "sweet warm female lead vocal, rounded and tender",
    "duet_trading":  "male and female duet vocals trading lines",
    "duet_harmony":  "male and female vocals in close harmony",
    "female_chorus": "solo female lead with a strong female backing chorus",
    "qawwali_chorus":"solo lead vocal with a strong male qawwali chorus answering every line",
    "crowd":         "lead vocal with a massive unison crowd choir",
    "instrumental":  "no vocals, no singing, no choir, no spoken words",
    "vocalise":      "wordless vocalise, humming and open-vowel singing, no lyrics",
}

# ---------------------------------------------------------------- 4. GROOVE
GROOVES = {
    "backbeat":       "backbeat drums",
    "four_floor":     "driving four-on-the-floor drums",
    "half_time":      "half-time drums, heavy and dragging",
    "sixteenths":     "sixteenth-note hi-hats, busy and urgent",
    "double_kick":    "double-kick drums",
    "sparse":         "sparse drums, open and spacious",
    "shuffle":        "shuffle swing groove",
    "keherwa":        "Keherwa taal on tabla and dholak",
    "dadra":          "slow Dadra six-beat feel on soft tabla",
    "no_drums":       "no drum kit, hand percussion only",
}

# ------------------------------------------------------------------ 5. BPM
# "keep" uses the transcribed score's own Q: tempo.
BPM_PRESETS = {
    "keep":      None,
    "slow":      (60, 75),
    "ballad":    (76, 92),
    "mid":       (93, 110),
    "brisk":     (111, 128),
    "dance":     (129, 140),
    "fast":      (141, 165),
}

LANGUAGES = ["Hindi", "Urdu", "Hindi and Urdu", "Punjabi", "English",
             "Hindi and English"]

# Tempo range that each genre actually lives in. A random BPM must come from
# here, not from the whole table -- "festival EDM, 63 BPM" is not a thing.
GENRE_BPM = {
    "sufi": (100, 135), "sufi_rock": (100, 140), "ghazal": (60, 75),
    "bolly_2000s": (95, 115), "bolly_90s": (95, 120), "bolly_70s": (105, 130),
    "rock": (70, 110), "metal": (90, 160), "prog": (80, 140),
    "edm": (124, 132), "trance": (132, 142), "lofi": (70, 90),
    "jazz": (60, 100), "funk": (95, 120), "disco": (115, 125),
    "reggae": (70, 90), "orchestral": (60, 110), "folk": (80, 110),
    "classical": (60, 120), "drill": (138, 146), "synthwave": (100, 120),
    "gospel": (70, 100), "flamenco": (90, 130), "ambient": (60, 80),
}

# Genre -> instrument palettes that actually suit it, for coherent randoms.
GENRE_FIT = {
    "sufi": ["indian_acoustic", "qawwali", "indian_full"],
    "sufi_rock": ["fusion", "indian_full", "rock_band"],
    "ghazal": ["indian_acoustic", "acoustic_min", "piano_led", "strings_only"],
    "bolly_2000s": ["retro_synth", "rock_band", "fusion"],
    "bolly_90s": ["retro_synth", "electronic", "bolly_retro"],
    "bolly_70s": ["bolly_retro", "orchestral"],
    "rock": ["rock_band", "metal"],
    "metal": ["metal", "rock_band"],
    "prog": ["rock_band", "orchestral", "electronic"],
    "edm": ["electronic"],
    "trance": ["electronic", "retro_synth"],
    "lofi": ["piano_led", "acoustic_min", "jazz_combo"],
    "jazz": ["jazz_combo", "piano_led"],
    "funk": ["rock_band", "jazz_combo"],
    "disco": ["orchestral", "retro_synth", "rock_band"],
    "reggae": ["rock_band", "acoustic_min"],
    "orchestral": ["orchestral", "strings_only"],
    "folk": ["folk_acoustic", "acoustic_min"],
    "classical": ["indian_acoustic", "indian_full", "strings_only"],
    "drill": ["electronic"],
    "synthwave": ["retro_synth", "electronic"],
    "gospel": ["piano_led", "orchestral"],
    "flamenco": ["acoustic_min", "strings_only"],
    "ambient": ["piano_led", "strings_only", "electronic"],
}

GENRE_GROOVE = {
    "sufi": ["keherwa", "four_floor", "no_drums"],
    "sufi_rock": ["four_floor", "keherwa", "backbeat"],
    "ghazal": ["dadra", "no_drums", "sparse"],
    "bolly_2000s": ["four_floor", "backbeat", "sixteenths"],
    "bolly_90s": ["four_floor", "backbeat"],
    "bolly_70s": ["backbeat", "shuffle"],
    "rock": ["backbeat", "half_time"],
    "metal": ["double_kick", "half_time"],
    "prog": ["backbeat", "half_time", "sixteenths"],
    "edm": ["four_floor", "sixteenths"],
    "trance": ["four_floor", "sixteenths"],
    "lofi": ["sparse", "backbeat"],
    "jazz": ["shuffle", "sparse"],
    "funk": ["sixteenths", "backbeat"],
    "disco": ["four_floor"],
    "reggae": ["backbeat", "sparse"],
    "orchestral": ["sparse", "no_drums"],
    "folk": ["sparse", "backbeat"],
    "classical": ["keherwa", "dadra", "no_drums"],
    "drill": ["half_time", "sparse"],
    "synthwave": ["four_floor", "backbeat"],
    "gospel": ["backbeat", "shuffle"],
    "flamenco": ["shuffle", "sparse"],
    "ambient": ["no_drums", "sparse"],
}

# Exclusions worth stating per genre -- the model keeps a rock kit otherwise.
EXCLUSIONS = {
    "sufi": "no electric guitar, no synth, no drum kit",
    "ghazal": "no drum kit, no electronic beats, no synth leads",
    "classical": "no drum kit, no synth, no electric guitar",
    "bolly_70s": "no synths",
    "folk": "no synth, no electronic drums",
    "orchestral": "no electric guitar, no synth",
    "ambient": "no drum kit",
}


def pick(d, key=None):
    """Return (key, value), choosing at random when key is None."""
    if key is None:
        key = random.choice(sorted(d))
    if key not in d:
        sys.exit(f"unknown option '{key}'. valid: {', '.join(sorted(d))}")
    return key, d[key]


def resolve(genre=None, instruments=None, vocal=None, groove=None,
            bpm=None, key=None, language=None, mood=None):
    """Fill every unspecified field with a coherent random choice."""
    g_key, (g_desc, g_mood) = pick(GENRES, genre)

    if instruments is None:
        instruments = random.choice(GENRE_FIT.get(g_key, sorted(INSTRUMENTS)))
    i_key, i_desc = pick(INSTRUMENTS, instruments)

    if vocal is None:
        vocal = random.choice(["female_solo", "male_solo", "male_deep",
                               "female_sweet", "duet_trading", "male_nasal"])
    v_key, v_desc = pick(VOCALS, vocal)

    if groove is None:
        groove = random.choice(GENRE_GROOVE.get(g_key, sorted(GROOVES)))
    gr_key, gr_desc = pick(GROOVES, groove)

    if language is None:
        language = "Hindi"

    # An exclusion cannot stand when an explicitly chosen palette or groove
    # supplies the very thing it excludes. "no electric guitar" next to "lead
    # guitar" is incoherent, and orchestral-plus-metal (symphonic metal) is a
    # real combination -- so the explicit pick wins and the genre's default
    # exclusion is dropped.
    #
    # Matching needs a keyword per clause because the exclusion and the
    # instrument are worded differently: "no drum kit" vs "double-kick drums".
    EXCL_KEYWORDS = {
        "no electric guitar":  r"\bguitars?\b",
        "no drum kit":         r"\bdrums?\b|drum kit|drum machine|hi-hat",
        "no synth":            r"\bsynth",
        "no synths":           r"\bsynth",
        "no synth leads":      r"\bsynth",
        "no electronic beats": r"programmed drums|drum machine|electronic",
        "no vocals":           r"(?!)",   # never auto-dropped
    }
    # keherwa/dadra are tabla and dholak -- hand percussion, not a kit -- so
    # they must not trigger the drum-kit keyword. no_drums states it outright.
    supply = i_desc if gr_key in ("keherwa", "dadra", "no_drums") \
        else f"{i_desc}, {gr_desc}"

    kept = []
    for clause in (c.strip() for c in
                   EXCLUSIONS.get(g_key, "no rap").split(",")):
        if not clause:
            continue
        pat = EXCL_KEYWORDS.get(clause)
        if pat and re.search(pat, supply, re.I):
            continue          # contradicted by an explicit choice
        kept.append(clause)
    excl = ", ".join(kept) or "no rap"

    return {
        "genre": g_key, "genre_desc": g_desc,
        "instruments": i_key, "instruments_desc": i_desc,
        "vocal": v_key, "vocal_desc": v_desc,
        "groove": gr_key, "groove_desc": gr_desc,
        "bpm": bpm, "key": key,
        "language": language,
        "mood": mood or g_mood,
        "exclusions": excl,
    }


def compose(spec):
    """Build the style string. Order: language, vocal, genre, tempo/key,
    instruments, groove, mood, exclusions."""
    parts = [spec["language"], spec["vocal_desc"], spec["genre_desc"]]
    if spec.get("bpm"):
        parts.append(f"{spec['bpm']} BPM")
    if spec.get("key"):
        parts.append(spec["key"])
    parts += [spec["instruments_desc"], spec["groove_desc"], spec["mood"],
              spec["exclusions"]]
    # Dedupe clauses -- a groove like "no drum kit, hand percussion only" can
    # repeat an exclusion, which wastes prompt weight on a word already said.
    seen = set()
    out = []
    for part in parts:
        if not part:
            continue
        for clause in (c.strip() for c in part.split(",")):
            low = clause.lower()
            if clause and low not in seen:
                seen.add(low)
                out.append(clause)
    return ", ".join(out)


def cmd_list(a):
    def show(title, d, wide=False):
        print(f"\n== {title} ==")
        for k in sorted(d):
            v = d[k]
            if isinstance(v, tuple):
                v = v[0]
            elif v is None:
                v = "(use the score's own tempo)"
            elif isinstance(v, tuple):
                v = str(v)
            print(f"  {k:<16} {v}")
    show("GENRE / STYLE", GENRES)
    show("INSTRUMENT PALETTES", INSTRUMENTS)
    show("VOCALS", VOCALS)
    show("GROOVE", GROOVES)
    print("\n== BPM ==")
    for k, v in BPM_PRESETS.items():
        print(f"  {k:<16} {'keep the source tempo' if v is None else f'{v[0]}-{v[1]} BPM'}")
    print("\n  or pass any exact number, e.g. --bpm 130")
    print("\n== LANGUAGE ==\n  " + ", ".join(LANGUAGES))


def cmd_menu(a):
    """Numbered menu -- pick by number, leave blank to let the dice decide."""
    def block(title, d, cols=2):
        print(f"\n{title}")
        keys = sorted(d)
        rows = (len(keys) + cols - 1) // cols
        for r in range(rows):
            line = ""
            for c in range(cols):
                i = r + c * rows
                if i < len(keys):
                    line += f"  {i+1:>2}. {keys[i]:<17}"
            print(line.rstrip())
    block("GENRE / STYLE", GENRES, 3)
    block("INSTRUMENT PALETTE", INSTRUMENTS, 3)
    block("VOCAL", VOCALS, 3)
    block("GROOVE", GROOVES, 3)
    print("\nBPM")
    ks = list(BPM_PRESETS)
    for i, k in enumerate(ks):
        v = BPM_PRESETS[k]
        print(f"   {i+1:>2}. {k:<10} "
              f"{'keep the source tempo' if v is None else f'{v[0]}-{v[1]}'}")
    print("   or any exact number, e.g. 112")
    print("\nLYRICS")
    print("    1. mine        you paste the words")
    print("    2. original    I write them, fitted to the melody")
    print("    3. none        instrumental")
    print("\nLeave any line blank and it is chosen at random, "
          "coherently with your other picks.")


def cmd_random(a):
    spec = resolve()
    if spec["bpm"] is None:
        lo, hi = GENRE_BPM.get(spec["genre"], (80, 130))
        spec["bpm"] = random.randint(lo, hi)
    print(json.dumps(spec, indent=2, ensure_ascii=False))
    print("\nstyle string:\n" + compose(spec))


def cmd_compose(a):
    bpm = a.bpm
    if bpm and bpm in BPM_PRESETS:
        rng = BPM_PRESETS[bpm]
        bpm = None if rng is None else random.randint(*rng)
    elif bpm:
        try:
            bpm = int(bpm)
        except ValueError:
            sys.exit(f"--bpm must be a number or one of: "
                     f"{', '.join(BPM_PRESETS)}")
    if bpm is None and getattr(a, "source_bpm", None):
        bpm = a.source_bpm   # 'keep' resolves to the score's own tempo
    spec = resolve(a.genre, a.instruments, a.vocal, a.groove, bpm,
                   a.key, a.language, a.mood)
    style = compose(spec)
    print("resolved spec:")
    for k in ("genre", "instruments", "vocal", "groove", "bpm", "key"):
        print(f"  {k:<13} {spec.get(k) if spec.get(k) is not None else '(from score)'}")
    print("\nstyle string:\n" + style)
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(style + "\n")
        print(f"\nwrote {a.out}")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show every option").set_defaults(func=cmd_list)
    sub.add_parser("menu", help="numbered menu to pick from").set_defaults(func=cmd_menu)
    sub.add_parser("random", help="roll a full random spec").set_defaults(func=cmd_random)
    c = sub.add_parser("compose", help="build a style string")
    c.add_argument("--genre")
    c.add_argument("--instruments")
    c.add_argument("--vocal")
    c.add_argument("--groove")
    c.add_argument("--bpm", help="exact number, a preset name, or 'keep'")
    c.add_argument("--key", help='e.g. "A minor"; omit to use the score\'s')
    c.add_argument("--source-bpm", type=int,
                   help="score tempo; written into the style when --bpm keep")
    c.add_argument("--language")
    c.add_argument("--mood")
    c.add_argument("--out")
    c.set_defaults(func=cmd_compose)
    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
