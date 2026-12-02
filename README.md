# music-agent

A Claude Code skill and a set of Python scripts that drive **YuE2** (lyrics-to-song
generation) inside a local **ComfyUI** install. You can:

- **Cover** a song in a new genre, keeping its tune and words
- Make an **instrumental** version of a song's melody in a new style
- Generate a **fresh song** from a style prompt and your own lyrics
- Run an **unattended daily routine** that renders up to 3 songs a day from a lyrics inbox

Everything runs locally on your GPU. No cloud API, token or key is needed.

The skill (`.claude/skills/yue2-music/SKILL.md`) makes Claude Code run the
pipeline the careful way. It asks you what you want before spending GPU time.
It checks the score and the style for conflicts, predicts risks before
rendering, and measures every render afterwards instead of guessing how it sounds.

> **What this cannot do:** YuE2 re-sings everything with a new voice. It cannot
> keep the original singer's vocal. For that, see
> [Keeping the original vocal](#keeping-the-original-vocal-the-refusal-branch).

---

## Quick start: just talk to Claude

Once [installed](#installation), you don't need any of the Python commands
further down. Open Claude Code in the repo folder and ask in plain words:

```bash
cd music-agent
claude
```

Claude picks up the `yue2-music` skill from what you ask. You can also call it
by name: `/yue2-music <your request>`. Start ComfyUI first (see
[step 0](#0-start-comfyui)), or ask Claude to start it for you.

### Example 1: cover a song in a new genre

**You:**

```
Cover this in rock: https://www.youtube.com/watch?v=<VIDEO_ID>
```

**Claude shows the option menu and waits.** It downloads and renders nothing
until you answer:

```
GENRE / STYLE
   1. ambient             9. flamenco           17. orchestral
   2. bolly_2000s        10. folk               18. prog
   3. bolly_70s          11. funk               19. reggae
   4. bolly_90s          12. ghazal             20. rock
   5. classical          13. gospel             21. sufi
   6. disco              14. jazz               22. sufi_rock
   7. drill              15. lofi               23. synthwave
   8. edm                16. metal              24. trance

INSTRUMENT PALETTE
   1. acoustic_min        6. indian_acoustic    11. piano_led
   2. bolly_retro         7. indian_full        12. qawwali
   3. electronic          8. jazz_combo         13. retro_synth
   4. folk_acoustic       9. metal              14. rock_band
   5. fusion             10. orchestral         15. strings_only

VOCAL
   1. crowd               5. female_solo         9. male_nasal
   2. duet_harmony        6. female_sweet       10. male_solo
   3. duet_trading        7. instrumental       11. qawwali_chorus
   4. female_chorus       8. male_deep          12. vocalise

GROOVE
   1. backbeat            5. half_time           9. sixteenths
   2. dadra               6. keherwa            10. sparse
   3. double_kick         7. no_drums
   4. four_floor          8. shuffle

BPM
    1. keep       keep the source tempo
    2. slow       60-75
    3. ballad     76-92
    4. mid        93-110
    5. brisk      111-128
    6. dance      129-140
    7. fast       141-165
   or any exact number, e.g. 112

LYRICS
    1. mine        you paste the words
    2. original    I write them, fitted to the melody
    3. none        instrumental

Leave any line blank and it is chosen at random, coherently with your other picks.
```

**You answer with only what you care about.** Use numbers or names, in any order:

```
genre 20, instruments 14, vocal 10, bpm keep, lyrics mine
```

Then paste the lyrics when Claude asks. Write them in sung order, with every
repeat written out:

```
[Verse]
first line as it is sung
second line as it is sung

[Chorus]
chorus line
chorus line
```

**Claude takes it from there.** It says which values were yours and which
were rolled (here, groove was blank, so it picks something like `backbeat`).
Then it downloads, transcribes and checks the score, and shows you the
predicted risks **before** using the GPU. For example:

```
Predicted risks: 1 MED
  - lyric/onset ratio 0.81 (safe band 0.45-0.75): too many words for the notes.
    Lever: drop a repeated chorus line, or thin the score.
Go ahead, or revise first?
```

After the render (about 7-15 minutes for a full song), you get the file path
and a short table of **measured** numbers. Claude doesn't give an opinion on
how it sounds:

```
out/mysong_rock.flac
| tempo | 103.4 BPM (asked 104) | key | A minor, r=0.71 |
| peak  | -1.0 dBTP, 0 clipped  | length | 251 s of 258 s, decay 9.2 s (a fade, not a cut) |
```

*(The numbers above are illustrative.)* Then it suggests the next lever: a new
seed, a different BPM, fewer lyric lines, or a higher `cfg`.

### Example 2: the shortest possible requests

| You type | What Claude does |
|---|---|
| `Instrumental lofi version of <url>` | Menu first, with genre = lofi and lyrics = none already filled in. You answer the rest or leave it blank. |
| `Cover <url>, surprise me` | Skips the menu and rolls every option, then tells you what it rolled. |
| `Just roll everything from now on` | A standing instruction: no more menus this session. |
| `Write a new synthwave song about night drives, female vocal` | A fresh song with no source audio. Claude writes the style, and the lyrics if you want, then renders. |
| `Same as last one but jazz` | Re-renders the existing score with a new style, with no new download or transcription. |
| `Make it slower, 84 BPM` | Retimes the score and updates the style so the two agree. |
| `Re-roll with a different seed` | Same spec, new seed. |
| `Keep the original singer, just change the music` | **Refuses**, explains why YuE2 can't do it, and points to the stem-split + voice-conversion route. |
| `Run today's daily batch` | Follows the [daily routine](#the-unattended-daily-routine) for songs in `lyrics_inbox/`. |

### What each menu option means

| Menu | Picks | Notes |
|---|---|---|
| **Genre / style** | 24 genres, from `ambient` to `trance` | Sets the genre words and the mood in the style string |
| **Instrument palette** | 15 named sets, such as `rock_band`, `indian_acoustic`, `jazz_combo` | Each palette names 3-5 instruments. More than that dilutes the style. |
| **Vocal** | solo, duet, chorus, `instrumental` or `vocalise` | `instrumental` adds `no vocals, no singing` to the style. `vocalise` sings the melody without words. |
| **Groove** | `backbeat`, `four_floor`, `half_time`, `keherwa`, `dadra`, `shuffle`, ... | Drum feel. These are the groove words that actually steer YuE2. |
| **BPM** | `keep`, a range name, or an exact number | `keep` is safest. Changing the tempo by more than about 1.4× tends to mangle the melody, and the predictor warns you about it. |
| **Lyrics** | `mine`, `original`, `none` | `mine`: you paste them. `original`: Claude writes new words fitted to the melody. `none`: an instrumental. |

Want to hear the options before choosing? `presets/` holds the style string
behind each option, for making audition clips.

The Python commands in the rest of this README are what Claude runs for you.
You need them only to run the pipeline by hand or to script it.

---

## Contents

0. [Quick start: just talk to Claude](#quick-start-just-talk-to-claude)
1. [How it works](#how-it-works)
2. [Prerequisites](#prerequisites)
3. [Installation](#installation)
4. [Configuration](#configuration)
5. [Using it through Claude Code (the skill)](#using-it-through-claude-code-the-skill)
6. [The full workflow, step by step](#the-full-workflow-step-by-step)
7. [Choosing a route](#choosing-a-route)
8. [Writing the style string](#writing-the-style-string)
9. [Presets and the option menu](#presets-and-the-option-menu)
10. [Predict before rendering](#predict-before-rendering)
11. [Measuring renders with earshot](#measuring-renders-with-earshot)
12. [The unattended daily routine](#the-unattended-daily-routine)
13. [Command reference](#command-reference)
14. [Repository layout](#repository-layout)
15. [Troubleshooting and known behaviour](#troubleshooting-and-known-behaviour)
16. [Copyright and privacy](#copyright-and-privacy)

---

## How it works

Every job has two phases:

1. **Get an ABC score.** Either `transcribe` one from audio with SheetSage2, or
   `genabc` one from a text prompt.
2. **Render it** to audio with YuE2 (`render`).

Splitting the job in two is what makes it reliable:

- An empty score would otherwise make YuE2 fall back **silently** to a
  free-running mode. With two phases, that becomes a check you can see.
- `max_duration` is computed from real bar arithmetic
  (`bars × beats_per_bar × 60 / BPM`, plus 15 s of headroom) instead of a guess.
- You can inspect and hand-edit the score (fix bars, retime, add riffs) before rendering.
- Models are unloaded between phases (`POST /free`), which keeps VRAM free.

```mermaid
flowchart TD
    A[YouTube URL / audio file / prompt] --> B{Interview: show option menu}
    B --> C[yt_get.py: download mp3]
    C --> D[yue2_pipe.py transcribe: SheetSage2 to ABC]
    B -->|fresh song| H
    D --> E[abc_check.py: validate bars, BPM, length]
    E --> F[presets.py compose: style string]
    F --> G[predict.py: risk check before GPU time]
    G -->|HIGH risk| F
    G --> H[yue2_pipe.py render: YuE2 in ComfyUI]
    H --> I[out/name.flac normalized to -1 dBTP + name.api.json]
    I --> J[verify_renders.py: earshot measures tempo, key, loudness]
    J --> K[Compare prediction vs measurement and report]
```

The scripts talk to ComfyUI over its HTTP API (`/prompt`, `/history`,
`/object_info`, `/free`). Each graph is built in API format. Before a graph is
submitted, every node class and input name in it is checked against
`/object_info`.

---

## Prerequisites

### Hardware

| Item | Requirement |
|---|---|
| GPU | NVIDIA, CUDA-capable. **16 GB VRAM** (RTX 4060 Ti) is tested with the int8 checkpoint. Upstream docs ask for **24 GB** for full-length renders. |
| Disk | Room for ComfyUI, the two model files, and renders. Measured FLAC renders here ran from under 1 MB (short preset demos) to about 73 MB (a full-length song). |
| OS | **Windows 10/11** is what this was built and tested on. The scripts are plain Python and should port to Linux with path changes, but that has not been tested. |

### Software

| Tool | Why | Notes |
|---|---|---|
| **ComfyUI** (portable build, with the core YuE2 nodes) | Runs YuE2 and SheetSage2 | You need a ComfyUI version that ships `comfy_extras/nodes_yue2.py`. The portable Windows build includes its own Python (`python_embeded`). |
| **YuE2 checkpoint** | The song model | `ComfyUI/models/checkpoints/yue2_3b_int8_convrot.safetensors` |
| **SheetSage2 audio encoder** | Audio to ABC transcription | `ComfyUI/models/audio_encoders/sheetsage2_bf16.safetensors` |
| **Python 3.10+** | Runs the pipeline scripts | Standard library only. The scripts need no `pip install`. |
| **yt-dlp** | Downloads audio from YouTube | Only for the URL route. Keep it up to date (`yt-dlp -U`). |
| **ffmpeg** | Audio conversion, true-peak normalization | On PATH, or set `FFMPEG_DIR` |
| **Node.js** (optional) | JS runtime for yt-dlp's YouTube extraction | Without a JS runtime, yt-dlp may silently drop formats. Set `NODE_EXE`. |
| **[earshot](https://github.com/Leonxlnx/earshot)** (optional, recommended) | Measures each render (tempo, key, loudness, clipping) | Install in its **own venv** with the `[mcp]` extra only. **Do not** install the `[llm]` extra: it uploads audio to Gemini. |
| **Claude Code** (optional) | Runs the skill: interview, routing, reporting | The scripts also work by hand without it. |

Both model files are linked from ComfyUI's own YuE2 blueprints
(`ComfyUI/blueprints/Music Cover (YuE2).json`):

- [`checkpoints/yue2_3b_int8_convrot.safetensors`](https://huggingface.co/Comfy-Org/YuE2/resolve/main/checkpoints/yue2_3b_int8_convrot.safetensors)
- [`audio_encoders/sheetsage2_bf16.safetensors`](https://huggingface.co/Comfy-Org/YuE2/resolve/main/audio_encoders/sheetsage2_bf16.safetensors)

Put them under `ComfyUI/models/` in the subfolder shown. The file names above
are the ones the scripts expect by default. If yours differ, set `YUE2_CKPT`
and `YUE2_AUDIO_ENCODER`.

---

## Installation

```bash
# 1. Clone
git clone https://github.com/<your-github-user>/music-agent.git
cd music-agent

# 2. Configure your paths
copy .env.example .env        # Windows (use `cp` on Linux/macOS)
#    then edit .env -- at minimum set YUE2_COMFY_ROOT

# 3. Check that the models are where ComfyUI expects them
#    <COMFY_ROOT>\ComfyUI\models\checkpoints\yue2_3b_int8_convrot.safetensors
#    <COMFY_ROOT>\ComfyUI\models\audio_encoders\sheetsage2_bf16.safetensors

# 4. (optional) earshot for measurements, in its own venv
#    git clone https://github.com/Leonxlnx/earshot <EARSHOT_DIR>
#    python -m venv <EARSHOT_DIR>\.venv
#    <EARSHOT_DIR>\.venv\Scripts\pip install -e "<EARSHOT_DIR>[mcp]"   # NOT [llm]
#    then set EARSHOT_PY in .env
```

### Install the skill into Claude Code

The skill is already inside the repo, at `.claude/skills/yue2-music/SKILL.md`.
Claude Code picks up project skills automatically when you open a session
**in the repository root**:

```bash
cd music-agent
claude
```

To make the skill available in every project, copy the folder to
`~/.claude/skills/yue2-music/` instead. The commands in the skill are written
relative to the repo root, so run them from there.

---

## Configuration

All machine-specific values live in `pipeline/config.py`. It reads them in
this order:

1. a real environment variable
2. the repo-root `.env` file (gitignored, so it is never committed)
3. a built-in default

| Variable | Default | Purpose |
|---|---|---|
| `YUE2_COMFY_ROOT` | *(required)* | ComfyUI portable root (holds `python_embeded\` and `ComfyUI\`) |
| `YUE2_SERVER` | `http://127.0.0.1:8188` | ComfyUI API address |
| `YUE2_CKPT` | `yue2_3b_int8_convrot.safetensors` | YuE2 checkpoint file name |
| `YUE2_AUDIO_ENCODER` | `sheetsage2_bf16.safetensors` | SheetSage2 encoder file name |
| `YTDLP_EXE` | `yt-dlp` on PATH | yt-dlp binary |
| `FFMPEG_DIR` | folder of `ffmpeg` on PATH | ffmpeg `bin` folder |
| `NODE_EXE` | `node` on PATH | JS runtime for yt-dlp |
| `EARSHOT_PY` | placeholder | Python inside earshot's venv |
| `YUE2_OUT_DIR` | `./out` | Renders, graphs and predictions |
| `YUE2_DOWNLOADS` | `./downloads` | Downloaded source audio |
| `YUE2_DAILY_ROOT` | `./daily_runs` | Daily routine working folders |
| `YUE2_MIN_FREE_C_GB` | `3` | Daily routine aborts if the ComfyUI drive has less free space than this |

---

## Using it through Claude Code (the skill)

With Claude Code open in the repo, just ask in plain words:

| You say | What happens |
|---|---|
| "Cover this in sufi rock: `<youtube url>`" | Interview → download → transcribe → you supply lyrics → predict → render → measure |
| "Make an instrumental jazz version of `<url>`" | Same, with no lyrics and exclusions (`no vocals`) in the style |
| "Write me a new synthwave song about night drives" | Fresh song: `render --mode full` with no score |
| "Generate a score first, I want to edit it" | `genabc` → you edit → `render --mode melody` |
| "Keep the original singer but change the music" | **Refused, with an explanation and the alternative route** (see below) |

### The interview (always first)

When you give a URL, the skill **prints the full numbered option menu and
stops**. It downloads nothing and renders nothing until you answer:

```
GENRE / STYLE        1. ambient  2. bolly_2000s ... 20. rock  21. sufi ... 24. trance
INSTRUMENT PALETTE   1. acoustic_min ... 14. rock_band  15. strings_only
VOCAL                1. crowd  2. duet_harmony ... 10. male_solo  12. vocalise
GROOVE               1. backbeat ... 6. keherwa ... 10. sparse
BPM                  keep | slow 60-75 | ballad 76-92 | mid 93-110 | brisk | dance | fast | exact number
LYRICS               mine | original | none
```

Answer with whatever you care about, for example `genre 20, vocal 10, bpm keep`.
Anything you leave blank is **rolled at random**, in a way that fits the
choices you made, and the skill tells you which values were yours and which
were rolled. To skip the menu for good, say *"just roll everything from now on"*.

### Lyrics are always yours

SheetSage2 transcribes **notes only, not words**, and there is no speech
recognition in this pipeline. For a cover, you paste the lyrics **in sung
order, with every repeat written out**, using `[Verse]` / `[Chorus]` tags.
In melody mode, empty lyrics give a wordless vocalise, because the vocal voice
in the score still has notes to sing.

### What the skill always does

- Runs `predict.py` and reports HIGH and MEDIUM risks **before** rendering, so you can revise
- Runs long renders in the background
- Measures every render with earshot and quotes the numbers ("129.2 BPM against 131 asked; F minor r=0.67")
- Never claims a take "sounds" like a genre. Taste is your call.

---

## The full workflow, step by step

Below is the manual version of what the skill does. Run everything from the
repo root. `python -I` runs Python in isolated mode, which is a good habit
when the scripts handle downloaded files.

### 0. Start ComfyUI

Don't use `run_nvidia_gpu.bat`. It ends in `pause`, which hangs an automated
run. Start Python directly and leave the server running between jobs:

```bash
cd "<COMFY_ROOT>"
python_embeded\python.exe -s ComfyUI\main.py --disable-auto-launch --port 8188
```

Check it is up:

```bash
curl -s http://127.0.0.1:8188/system_stats
```

Optional sanity check (~50 s: loads the checkpoint, renders 20 s, frees VRAM):

```bash
python -I pipeline/yue2_pipe.py smoke
```

### 1. Download the source (cover / instrumental routes)

```bash
python -I pipeline/yt_get.py "https://www.youtube.com/watch?v=<VIDEO_ID>"
# -> downloads/<VIDEO_ID>/<VIDEO_ID>.mp3   (path printed on the last line)
```

Each download goes into its own empty folder, named by video ID. Video titles
often contain characters that break Windows paths, so the ID is used instead.

### 2. Transcribe to ABC

```bash
python -I pipeline/yue2_pipe.py transcribe \
    --audio downloads/<VIDEO_ID>/<VIDEO_ID>.mp3 \
    --mode melody --out yue2/mysong.abc
```

`--mode melody` (melody only, no chords) is the right choice for restyling,
because it gives the new arrangement freedom. SheetSage2 can return several
ABC strings. The script joins them into one score and tells you when it does.

### 3. Validate the score

```bash
python -I yue2/abc_check.py yue2/mysong.abc
```

```
TOTAL BARS: {'Vocal': 8, 'Ins': 8}
TEMPO: 1/4 = 96 BPM
DURATION: 8 bars @ 96 BPM = 20.0s (0.33 min)   -> suggest max_duration 35
PROBLEMS: 0
```

If it reports bar errors, **work out one flagged bar by hand before
repairing anything**. Past validator bugs produced false bar errors, and one
of them led a tool to "fix" a score that was actually correct.

Optional score tools:

```bash
python -I yue2/abc_fix.py in.abc out.abc --set-tempo 104   # retime: rewrites Q: only
python -I yue2/abc_thin.py in.abc out.abc --target-onsets 120   # merge notes to fit fewer syllables
python -I pipeline/abc_slice.py in.abc --bars                  # bar count + start times
python -I pipeline/abc_slice.py in.abc parts 0:16 16:40        # split into sections
```

`--set-tempo` scales the duration by `old_bpm / new_bpm`. **Always update the
BPM in the style string to match.**

### 4. Prepare lyrics (cover route)

Write `yue2/mysong_lyrics.txt` in sung order with section tags. Two helpers
fit the lines to the melody's phrases:

```bash
python -I pipeline/phrase_align.py --abc yue2/mysong.abc --lyrics-file yue2/mysong_lyrics.txt
python -I pipeline/rebreak_lyrics.py --abc yue2/mysong.abc \
    --lyrics-file yue2/mysong_lyrics.txt --out yue2/mysong_lyrics_aligned.txt
```

### 5. Compose the style string

```bash
python -I pipeline/presets.py compose --genre sufi_rock --instruments indian_acoustic \
    --vocal male_nasal --groove keherwa --bpm keep --source-bpm 96 \
    --key "A minor" --out yue2/mysong_style.txt
```

Or write it by hand. See [Writing the style string](#writing-the-style-string).

### 6. Predict

```bash
python -I pipeline/predict.py --abc yue2/mysong.abc \
    --style-file yue2/mysong_style.txt --lyrics-file yue2/mysong_lyrics.txt \
    --cfg 2.0 --source-bpm 96 --name mysong
```

Fix any HIGH risk before going on. See [Predict before rendering](#predict-before-rendering).

### 7. Render

```bash
python -I pipeline/yue2_pipe.py render \
    --abc yue2/mysong.abc \
    --style-file yue2/mysong_style.txt \
    --lyrics-file yue2/mysong_lyrics.txt \
    --mode melody --cfg 2.0 --name mysong_sufirock
```

A full-length song takes roughly **7-15 minutes**. Output:

- `out/mysong_sufirock.flac`, normalized to a true peak of **-1 dBTP** (one exact gain, so dynamics are unchanged)
- `out/mysong_sufirock.api.json`, the exact graph that was submitted, so any take can be reproduced or diffed

### 8. Measure

Add the take to `EXPECTED` in `pipeline/verify_renders.py`, as
`"mysong_sufirock": (96, 315.0)`: the requested BPM and the length in seconds
that the score implies. Then:

```bash
"<EARSHOT_VENV>/Scripts/python.exe" pipeline/verify_renders.py mysong_sufirock
```

Full results go to `out/_earshot_measure.json`.

### Try it without a source song

`examples/` holds an original 8-bar demo score with matching lyrics and style:

```bash
python -I yue2/abc_check.py examples/demo_tune.abc
python -I pipeline/predict.py --abc examples/demo_tune.abc \
    --style-file examples/demo_style.txt --lyrics-file examples/demo_lyrics.txt \
    --cfg 2.0 --source-bpm 96 --name demo
python -I pipeline/yue2_pipe.py render --abc examples/demo_tune.abc \
    --style-file examples/demo_style.txt --lyrics-file examples/demo_lyrics.txt \
    --mode melody --cfg 2.0 --name demo
```

---

## Choosing a route

| You want | Route | Commands |
|---|---|---|
| Same tune and words, new genre | **cover** | `transcribe --mode melody` → `render --mode melody` + lyrics |
| Same tune, new style, no words | **instrumental** | `transcribe --mode melody` → `render --mode melody`, no lyrics, `no vocals, no singing` in style |
| Brand-new song | **fresh** | `render --mode full --duration 240`, no `--abc` |
| New song, but inspect the score first | **abc** | `genabc --mode full` → edit → `render --mode melody` |
| Keep the original vocal | **not possible here** | see below |

```bash
# fresh song, no source audio
python -I pipeline/yue2_pipe.py render --style-file s.txt --lyrics-file l.txt \
    --mode full --duration 240 --cfg 2.0 --name fresh

# generate a score you can edit
python -I pipeline/yue2_pipe.py genabc --style-file s.txt --lyrics-file l.txt \
    --mode full --out yue2/new.abc
```

### Keeping the original vocal (the refusal branch)

YuE2 re-sings the melody with a new voice. It cannot keep the original
singer. The skill says so plainly instead of quietly making a cover. The route
that does keep the vocal is outside this repo:

1. Split stems with **UVR5 (BS-Roformer)** or **Demucs**
2. Change the voice on the vocal stem with **RVC / Applio** or **Seed-VC**
3. Remix it over the untouched instrumental

### Rules the YuE2 nodes impose

- `mode` is only `full` or `melody`. An **empty ABC silently switches** to a
  free-running mode, so `render` refuses `--mode melody` with an empty score.
- `max_duration` tops out at **900 s**.
- There is **no negative prompt**. Put exclusions inline in the style:
  `no synth lead`, `no vocals`.
- KSampler gets the **same** conditioning on positive and negative. That is
  correct: YuE2 has no negative conditioning.
- `VAEDecodeAudioTiled` is the default. `--full-vae` tries the faster
  non-tiled decode, which uses more VRAM.

---

## Writing the style string

Order: **language, vocal character, genre, BPM, key, instruments, mood**,
then exclusions. Aim for 20-40 words. Much longer dilutes it.

```
English, warm male lead vocal, acoustic folk pop, 96 BPM, A minor,
fingerpicked acoustic guitar, upright bass, brushed snare, soft piano,
backbeat drums, gentle and hopeful, no synth
```

- **BPM and key must match the score's `Q:` and `K:`.** A score transcribed at
  80 BPM with "98 BPM" in the style is a real conflict.
- Name at most 5-6 instruments.
- Groove words that actually steer the result: `four-on-the-floor`,
  `backbeat drums`, `half-time drums`, `sixteenth-note hi-hats`,
  `double-kick drums`, `sparse drums`.

---

## Presets and the option menu

```bash
python -I pipeline/presets.py menu      # the numbered menu the interview shows
python -I pipeline/presets.py list      # every option with its text
python -I pipeline/presets.py random    # roll a full random spec
python -I pipeline/presets.py compose --genre metal --out style.txt   # the rest is randomized
```

`presets/` holds ready-made example style strings for each menu axis (genre,
instrument palette, vocal, groove, BPM). They were used to build audition
reels that compare options side by side.

---

## Predict before rendering

`predict.py` checks the spec against the score **with no model and no GPU**.
It flags:

| Check | Why it matters | Lever |
|---|---|---|
| CFG disabled (`--cfg 1.0`) | The style and lyrics exert no pull | Use 1.5-3.0 |
| Syllable/onset ratio outside 0.45-0.75 | Too many or too few words for the notes | Trim lyrics, or `abc_thin.py` |
| Tempo change beyond 1.4× or 0.72× | The melody gets mangled | Pick a closer BPM |
| Style string over 45 words | Diluted conditioning | Cut adjectives |
| More than 6 named instruments | Muddy arrangement | Drop some |
| Style vs score disagree on BPM or key | Conflicting instructions | Make them match |
| Bar errors in the score | Misaligned render | `abc_check.py`, then fix |
| Very long generation | VRAM / truncation risk | Slice the score |

The prediction is saved to `out/<name>.predict.json`. After the render,
compare it with the earshot numbers: which predicted risks showed up, and
which didn't. That loop is how the thresholds get corrected over time.

---

## Measuring renders with earshot

Claude cannot hear, and neither can a script. earshot provides **meters**.

**Trust these** (quote them plainly): tempo, key (top candidate and its `r`),
LUFS, true peak, LRA, clipped samples, decay time, digital silence, onset
count, duration.

**These are hints only**: genre and mood labels (often wrong), and instrument
tags inside a dense mix (right about a quarter of the time for instruments
under the music).

**It cannot judge** whether a take is good. That is the listener's call.

How to read the numbers:

- **Tempo octave errors are normal on slow tracks.** A 64 BPM song measured as
  129 BPM is a 2× detector artifact. Check for a 2× or 0.5× relation before
  calling it drift.
- **A short `decay_ms` combined with a length shortfall means a real
  truncation.** Long tails of 7-18 s are deliberate fades. Renders often end
  5-9 s before the length the score implies, and the decay figure tells you
  whether that matters.
- **Key mismatches are worth chasing.** Check the score validates cleanly
  first, then try a different seed.

---

## The unattended daily routine

A standing routine that renders **up to 3 songs a day** from `lyrics_inbox/`.
It chooses styles by best guess. It skips the interview because you set it up
once, but it still predicts before rendering and measures afterwards.

```bash
python -I pipeline/daily_run.py pick --max 3   # choose songs, resolve each one's YouTube video
python -I pipeline/daily_run.py prep           # download, transcribe, trim lyrics -> facts.json
#   -> write <YUE2_DAILY_ROOT>/<date>/work/<slug>/style.txt per song (Claude does this)
python -I pipeline/daily_run.py render         # predict gate + render (run in background)
python -I pipeline/daily_run.py report --clean # earshot, 320k mp3s, ledger, report.md
```

Rules it never bends:

- Songs come **only** from `lyrics_inbox/`. It never fetches, scrapes or invents lyrics.
- It deletes only files it created, never yours.
- At most 3 songs a day. A song that fails twice is not retried.
- If a guard aborts (low disk space, or ComfyUI won't start), it reports and stops.
- Output stays local.

Inbox format and recipe table: `lyrics_inbox/README.md` and
`pipeline/DAILY_RUNBOOK.md`. Schedule it **locally**, for example with Windows
Task Scheduler starting a Claude Code session in the repo that follows the
runbook. A cloud-scheduled agent can't reach your local GPU or ComfyUI.

---

## Command reference

| Script | Subcommand / args | Key flags |
|---|---|---|
| `pipeline/yue2_pipe.py` | `smoke` | none |
| | `transcribe` | `--audio`, `--mode {melody,full}`, `--out` |
| | `genabc` | `--style-file`, `--lyrics-file`, `--mode`, `--seed`, `--out` |
| | `render` | `--abc`, `--style-file`, `--lyrics-file`, `--mode`, `--seed`, `--duration`, `--steps`, `--name`, `--format {flac,mp3,opus}`, `--cfg`, `--temperature`, `--top-p`, `--top-k`, `--rep-penalty`, `--full-vae`, `--no-normalize` |
| `pipeline/yt_get.py` | `<url>` | `--dir-name` |
| `pipeline/predict.py` | | `--abc`, `--style-file`, `--lyrics-file`, `--cfg`, `--source-bpm`, `--name` |
| `pipeline/presets.py` | `list`, `menu`, `random`, `compose` | `--genre`, `--instruments`, `--vocal`, `--groove`, `--bpm`, `--key`, `--source-bpm`, `--language`, `--mood`, `--out` |
| `pipeline/verify_renders.py` | `[name ...]` | env `VERIFY_DIR`, `VERIFY_EXT` |
| `pipeline/daily_run.py` | `pick`, `prep`, `render`, `report` | `--max`, `--dry-run`, `--clean` |
| `pipeline/abc_slice.py` | `<in.abc> <prefix> <start:end>...` or `<in.abc> --bars` | none |
| `pipeline/phrase_align.py` | | `--abc`, `--lyrics-file`, `--show` |
| `pipeline/rebreak_lyrics.py` | | `--abc`, `--lyrics-file`, `--out`, `--max-split` |
| `yue2/abc_check.py` | `<score.abc>` | none |
| `yue2/abc_fix.py` | `<in.abc> <out.abc>` | `--set-tempo BPM` |
| `yue2/abc_thin.py` | `<src> <dst>` | `--target-onsets`, `--max-merge` |

Sampling levers to try first on a quality complaint, before rewriting the style:

| Flag | Default | Effect |
|---|---|---|
| `--cfg` | 1.0 in the node (**disables guidance**) | 1.5-3.0 makes the style and lyrics actually steer the result |
| `--temperature` | 1.0 | Lower is more coherent and wanders less |
| `--top-k` | 100 | Lower is more focused |
| `--seed` | random | Change it to re-roll |

---

## Repository layout

```
music-agent/
├── .claude/skills/yue2-music/SKILL.md   # the Claude Code skill
├── pipeline/
│   ├── config.py           # all machine paths (env / .env)
│   ├── yue2_pipe.py        # ComfyUI driver: smoke, transcribe, genabc, render
│   ├── yt_get.py           # YouTube -> mp3 in its own folder
│   ├── predict.py          # pre-render risk check
│   ├── presets.py          # option menu + style composer
│   ├── verify_renders.py   # earshot batch measurement
│   ├── daily_run.py        # unattended daily routine
│   ├── DAILY_RUNBOOK.md    # runbook for the routine
│   ├── abc_slice.py        # split a score into bar ranges
│   ├── phrase_align.py     # map lyric lines to melodic phrases
│   └── rebreak_lyrics.py   # re-break lyric lines to fit phrases
├── yue2/                   # score tools; your .abc/.txt files go here (gitignored)
│   ├── abc_check.py        # validator: bars, tempo, duration
│   ├── abc_fix.py          # repair bar lengths / retime
│   └── abc_thin.py         # merge notes to lower the onset count
├── presets/                # example style strings per menu axis
├── examples/               # original demo score, lyrics, style
├── lyrics_inbox/           # daily-routine inbox (contents gitignored)
├── .env.example            # copy to .env and fill in
└── README.md
```

Folders created at run time, all gitignored: `out/`, `downloads/`, `daily_runs/`, `daily/`.

---

## Troubleshooting and known behaviour

| Symptom | Cause / fix |
|---|---|
| `GET /system_stats failed ... Is the ComfyUI server running?` | Start the server (step 0). Check `YUE2_SERVER`. |
| Render ignores the style | `--cfg` left at 1.0, which **disables** guidance. Use 1.5-3.0. |
| Output sounds random or has no melody | The ABC was empty and the node fell back silently. Run `abc_check.py`. `render` refuses `--mode melody` with an empty score. |
| Out of memory on a long render | Lower `--steps`, start ComfyUI with `--reserve-vram`, or split the score with `abc_slice.py`. 16 GB is enough for the int8 model on shorter takes. |
| Clipping | Renders often overshoot 0 dBTP. `render` normalizes to -1 dBTP by default. `--no-normalize` turns that off. |
| Measured tempo is 2× or 0.5× the request | A detector octave error, not a render fault |
| Measured tempo is about 2/3 of the request | A 3-against-2 percussion pattern confuses the detector |
| The ending sounds cut | Check `decay_ms`: under ~2 s, combined with a length shortfall, means a real truncation. Raise `--duration`. |
| `abc_check` reports bar errors on a fresh transcription | Work out one flagged bar by hand first. Validator regex bugs have produced false reports before. |
| yt-dlp fails or finds few formats | `yt-dlp -U`, and set `NODE_EXE` so yt-dlp has a JS runtime |
| `UnicodeEncodeError` printing a video title | Windows console is cp1252. `yt_get.py` already forces UTF-8. If you see this elsewhere, set `PYTHONIOENCODING=utf-8`. |
| Quality is still poor after tuning | The only checkpoint here is a 3B int8 model, and quantization costs quality. A bf16 or fp8 checkpoint is the next lever. |

---

## Copyright and privacy

- This repo ships **no audio, no lyrics of existing songs, and no transcribed
  scores of existing songs**. Those files are gitignored (`out/`,
  `downloads/`, `lyrics_inbox/*`, `yue2/*.abc`, `yue2/*.txt`). The only score
  and lyrics included, in `examples/`, are original.
- Covering, transcribing or downloading copyrighted music may require
  permission from the rights holders where you live. Use this for personal
  experimentation and respect the terms of the sites you download from.
- No API keys or tokens are used. Machine paths live in your local `.env`,
  which is gitignored. Keep earshot's `[llm]` extra uninstalled so audio never
  leaves your machine.
