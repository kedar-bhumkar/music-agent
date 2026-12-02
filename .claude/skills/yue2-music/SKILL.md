---
name: yue2-music
description: Generate or restyle music with YuE2 in the local ComfyUI install — from a YouTube URL, an audio file, or a style prompt alone. Use when the user gives a YouTube link and asks for a cover/restyle/instrumental, asks to render a YuE2 track, wants an ABC score transcribed from audio, or asks to change a song's genre while keeping its melody.
---

# YuE2 music pipeline

Drives the local ComfyUI YuE2 nodes over the HTTP API. Two phases, always:

1. **Get an ABC score** — `transcribe` (from audio) or `genabc` (from a prompt)
2. **Render it** — `render`

Splitting them is what makes this reliable. It turns the silent empty-ABC
fallback into a checkable gate, lets `max_duration` be computed from real bar
math instead of guessed, gives a place to hand-edit riffs, and lets models be
unloaded between phases.

## Paths

All machine-specific paths come from `pipeline/config.py`, which reads
environment variables or the repo-root `.env` (copy `.env.example`). Commands
below run from the repository root.

```
ComfyUI root  <COMFY_ROOT>                 (YUE2_COMFY_ROOT)
scripts       pipeline\
ABC + lyrics  yue2\
downloads     downloads\<videoid>\         (YUE2_DOWNLOADS)
outputs       out\                         (YUE2_OUT_DIR)
```

Required models in ComfyUI: `models/checkpoints/yue2_3b_int8_convrot.safetensors`
and `models/audio_encoders/sheetsage2_bf16.safetensors`. yt-dlp and ffmpeg
must be on PATH or set via `YTDLP_EXE` / `FFMPEG_DIR`.

## Start the server

Never run `run_nvidia_gpu.bat` — it ends in `pause` and will hang. Run python
directly, in the background, and leave it up between jobs:

```bash
cd "<COMFY_ROOT>" \
  && ./python_embeded/python.exe -s ComfyUI/main.py --disable-auto-launch --port 8188
```

Then confirm with `curl -s http://127.0.0.1:8188/system_stats`. Startup is fast
here (only one custom node pack, ComfyUI-GGUF).

## The interview — MANDATORY on every URL

When the user posts a URL, **show the full numbered menu first and stop.**
Do not roll, do not download, do not render until they have answered. The
dice are only for the fields they leave blank *after* being shown the options.

Print the menu with `python -I pipeline/presets.py menu`, or inline it. Then
wait. Only once they reply:

- fields they named  -> use exactly those
- fields left blank  -> roll, coherently with what they named
- say which values were theirs and which were rolled

Rolling without showing the menu is the one failure mode to avoid here: it
takes the choice away from the user, and a 10-minute render on unwanted
settings wastes real time. Downloading and transcribing before they answer is
also premature -- the menu comes first, full stop.

The only exception is an explicit standing instruction from the user such as
"just roll everything from now on" or "surprise me".

**Unattended daily routine.** The user asked for a standing routine that picks
up to 3 songs a day from `lyrics_inbox/` and chooses styles by best guess. That
is a standing instruction: it skips the interview and follows
`pipeline/DAILY_RUNBOOK.md` and `pipeline/daily_run.py`. Everything else in this
skill (predict before rendering, earshot after, honest reporting) still applies.
The routine never fetches or invents lyrics; they come from the inbox.

## Routing — pick the intent from what the user asks

| User wants | Intent | How |
|---|---|---|
| "cover this in <genre>", keep tune + words | **cover** | `transcribe --mode melody` → `render --mode melody` with a lyrics file |
| "instrumental version" | **instrumental** | `transcribe --mode melody` → `render --mode melody`, no lyrics, exclusions in style |
| "same melody, new style, no words" | **instrumental** | as above |
| brand-new song from a prompt | **fresh** | `render --mode full` with no `--abc` |
| new song but inspect the score first | **abc** | `genabc --mode full` → edit → `render --mode melody` |
| **"keep the original vocal / just change the voice"** | **refuse** | Not possible here — see below |

### The refusal branch

YuE2 re-sings everything; it cannot preserve the source singer. If the user
wants the original vocal kept and only the timbre changed, say so plainly and
point at the separate route: UVR5 (BS-Roformer) or Demucs to split stems, then
RVC/Applio or Seed-VC on the vocal stem, then remix over the untouched
instrumental. Do not quietly produce a cover instead.

### Lyrics are always manual

SheetSage2 transcribes **notes only** — no words. There is no ASR node in this
install. For a cover, the user supplies the lyrics, in sung order, with every
repeat written out. Empty lyrics in `melody` mode gives wordless vocalise,
because the Vocal voice still has notes.

## Commands

```bash
# 1. download
python -I pipeline/yt_get.py "<youtube url>"        # prints the mp3 path last

# 2. transcribe to ABC  (melody-only is right for restyling)
python -I pipeline/yue2_pipe.py transcribe \
    --audio downloads/<id>/<id>.mp3 --mode melody --out yue2/<name>.abc

# 3. validate, and read the bar/BPM math
python -I yue2/abc_check.py yue2/<name>.abc

# 4. render
python -I pipeline/yue2_pipe.py render \
    --abc yue2/<name>.abc \
    --style-file yue2/<name>_style.txt \
    --lyrics-file yue2/<name>_lyrics.txt \
    --mode melody --name <name>

# fresh song, no source audio
python -I pipeline/yue2_pipe.py render \
    --style-file s.txt --lyrics-file l.txt --mode full --duration 240 --name fresh

# VRAM / checkpoint sanity check (~50s)
python -I pipeline/yue2_pipe.py smoke
```

Renders of a full-length song exceed foreground tool timeouts — always run
`render` with `run_in_background: true` and wait for the notification.

## Rules the node code imposes

- `mode` is only `full` or `melody`. There is no `off` to select; it is reached
  **silently** when `abc` is empty (`nodes_yue2.py:68`). `render` refuses
  `--mode melody` with an empty ABC rather than letting that happen.
- `SheetSage2AudioToABC` declares `is_output_list=True`, so it can return
  several ABC strings. Wired directly into the render node that fans out into
  multiple renders; the script concatenates them instead and says so.
- `max_duration` max is 900s. Default here is computed from the score:
  `bars x beats_per_bar x (60/BPM)`, plus 15s headroom.
- The style text must agree with the ABC's `Q:` tempo and `K:` key. A score
  transcribed at 80 BPM with "98 BPM" in the style is a real conflict.
- There is no negative-prompt field. Exclusions go inline in the style string
  (`no synth lead`, `no vocals`), the way the upstream examples do it.
- KSampler takes the **same** conditioning on positive and negative. Correct —
  YuE2 has no negative conditioning.
- Keep `VAEDecodeAudioTiled`. Pass `--full-vae` only to test the faster
  non-tiled decode.

## Writing the style string

Order: language, vocal character, genre, BPM, key, instruments, mood.
Roughly 20-40 words; much longer dilutes. Groove words that actually steer it:
`four-on-the-floor`, `backbeat drums`, `half-time drums`,
`sixteenth-note hi-hats`, `double-kick drums`, `sparse drums`.

## Outputs

Each render copies its audio to `out/<name>.flac`, normalizes its true peak to
-1 dBTP, and writes the exact submitted graph to `out/<name>.api.json`, so any
take can be reproduced or diffed. Models are unloaded via `POST /free` after
each phase. Then measure the file with earshot and report the numbers — see
**Review every render with earshot** below; that step is not optional.

## Known state

- Smoke test passed on the 16 GB RTX 4060 Ti: the int8 checkpoint loads and a
  20s **off-mode** render (empty ABC, 8 steps) completed in 52s. VRAM returned
  to 2.2 GB after `POST /free`. This does **not** establish that a full-length
  melody-mode render fits -- token count scales with `max_duration`, and the
  docs ask for 24 GB. If a long render OOMs, try `--reserve-vram`, a lower
  `--steps`, or splitting the score.
- `yue2_rock_cover.json` had a stale checkpoint name in
  `widgets_values_named`; fixed 2026-10-22.
- **CFG was off for the first ten renders.** `cfg_scale` defaults to 1.0,
  which the node's own tooltip says *disables* guidance for style and lyrics —
  the model free-runs and the style string exerts no pressure. The first ten
  takes all went out that way, and the user judged the quality poor. `render`
  now takes `--cfg`; try 1.5-3.0. Also exposed: `--temperature` (default 1.0,
  lower is more coherent), `--top-k` (default 100, lower is more focused),
  `--top-p`, `--rep-penalty`. These are the first thing to reach for on a
  quality complaint, ahead of changing the style string.
- Only one checkpoint is installed: `yue2_3b_int8_convrot` — a 3B model at
  int8. Quantization costs quality; no higher-precision local alternative
  exists. If quality still disappoints after tuning cfg/temperature, a bf16 or
  fp8 checkpoint would be the next lever, and needs a download.
- **Renders clip by default.** earshot found 8 of the first 9 takes above
  0 dBTP with clipped samples (worst +0.9 dBTP, 360 clipped). `render` now
  normalizes true peak to -1 dBTP automatically: a single exact gain, so
  dynamics are untouched. `--no-normalize` opts out. The nine pre-fix takes in
  `out/` were left as they were.
- **RETRACTED: "sharp-side enharmonic keys drift."** This was written after
  four renders from a `K:A#m` score all missed their key. The real cause was a
  regex bug in `abc_check.py` and `abc_fix.py`: octave markers were written
  `('*|,*)`, an alternation that matches `'*` first (empty), leaves the comma
  unconsumed, so `(\d*)` never reaches the digit and `A,2` counted as 1 unit
  instead of 2. Correct bars read short, and `abc_fix` "repaired" five of them
  by padding -- so every fariyaad derivative was genuinely malformed, one unit
  long in five bars, and four renders came from those files. Fixed 2026-10-23
  in abc_check, abc_fix, abc_thin and phrase_align; scores regenerated from
  the clean original; all 18 now validate at 0 problems. Do not respell keys
  on the strength of the old claim. A key miss on a *validated* score is still
  worth noting, but there is no evidence sharp-side spelling causes it.
- **A validator is only as good as its regex.** Two separate counting bugs
  were found in one session: the octave-marker alternation above, and inline
  fields (`[K:Cm]`) whose letters were matched as notes. Both produced false
  "bar error" reports; the first also drove a tool to corrupt a clean score.
  When a transcription reports bar problems, hand-check the arithmetic of one
  flagged bar before repairing anything.
- Windows console is cp1252 and video titles often are not; `yt_get.py` forces
  UTF-8 on stdout/stderr. Without it the downloader aborted before fetching.
- `abc_fix.py --set-tempo BPM` retimes a score by rewriting only the `Q:`
  header. Notes and bars are untouched, so duration scales by
  old_bpm / new_bpm. Always update the style string's BPM to match.

## Predict before rendering — MANDATORY

The user asked for feedback the moment they choose their options, not after
15 minutes of GPU. Once the score is transcribed and the style composed, and
**before** submitting the render:

```bash
python -I pipeline/predict.py --abc yue2/<name>.abc \
    --style-file yue2/<name>_style.txt \
    --lyrics-file yue2/<name>_lyrics.txt \
    --cfg <cfg_scale> --source-bpm <transcribed BPM> --name <name>
```

Every check is computed from the spec and the score — no model, no guesswork.
It flags: CFG disabled, syllable/onset ratio outside 0.45-0.75, sharp-side
key, tempo change beyond 1.4x or 0.72x, style string over 45 words, more than
six named instruments, style/score disagreement on BPM or key, bar errors, and
long generations. Each risk carries a concrete lever.

Report the HIGH and MED risks to the user with the lever for each, and let
them revise before spending the GPU time. Do not bury them after the render.
The prediction is saved to `out/<name>.predict.json`.

Then after the render, measure with earshot and **compare the two**: which
predicted risks showed up in the measurements, and which did not. That loop is
the point — it is how the predictor's thresholds get corrected over time. Say
plainly when a prediction was wrong.

What the predictor cannot see: whether the take sounds good, whether the style
came through, whether the voice suits the melody. It checks the spec for
self-defeating combinations, nothing more.

## Review every render with earshot — MANDATORY

Claude cannot hear. After **every** render, measure the file and report the
numbers. Never characterise how a take sounds without a reading behind it, and
quote the figure when reporting ("129.2 BPM against 131 asked; F minor r=0.67").

```bash
# Batch: loads the models once for the whole set. Use this.
"<EARSHOT_VENV>/Scripts/python.exe" \
    pipeline/verify_renders.py [name ...]
```

A fresh CLI process spends ~2.3 min loading CLAP + AST before it measures
anything, so never loop single calls. Add the new take to the `EXPECTED` dict
in `verify_renders.py` (asked BPM, score-implied seconds) so drift and
shortfall are computed. Full JSON lands in `out/_earshot_measure.json`.

Install: earshot in its own venv at `<EARSHOT_VENV>` (set `EARSHOT_PY`),
`[mcp]` extra only. Do NOT install the `[llm]` extra — it uploads audio to
Gemini whenever a `GEMINI_API_KEY` is present in the environment. Keep it
uninstalled so audio never leaves the machine.

### What to report, and how far to trust it

From earshot's own `docs/LIMITS.md`:

**Trustworthy — these are meters, not opinions.** Quote them plainly.
- `tempo` — verifies the render honoured the score's `Q:`
- `key` — a ranked list of `{key, r}`; report the top candidate and its `r`
- `lufs`, `true_peak_dbtp`, `lra_lu`, `clipped_samples` — level and clipping
- `decay_ms`, `digital_silence_frac`, `onset_count`, `duration` — timing

**Hints only. Say so, or do not mention them.**
- **Genre and mood are often wrong** (an upbeat track's top mood came back dark
  18% of the time). Do NOT use earshot to claim a take "is" Sufi rock or
  ambient. The style string's success is not measurable here.
- Event tags inside a busy mix: right about half the time for exposed events,
  **a quarter** for events under music. Our renders are dense full
  arrangements, so instrument identification sits in its weakest regime.
  Instrument/voice *presence* is usually right; the label is a guess.

**Cannot judge: taste.** Whether a take is good, moving, or worth keeping is
the user's call. Keep saying so.

### Reading the numbers

- **Tempo octave errors are expected on slow tracks.** 64 measured as 129.2,
  73 as 147.7, 88 as 178.2 are all 2x detector artifacts, not render faults.
  Check for a 2x or 0.5x relation before reporting drift as a problem.
- **A short `decay_ms` with a duration shortfall means a real truncation.**
  Long tails (7-18 s) are deliberate fades. `raat_dhal_edm` had 474 ms against
  a 6.1 s shortfall — that one genuinely cut off. Renders routinely finish
  5-9 s under the score's implied length; the decay figure is what tells you
  whether that mattered.
- **Key mismatch is worth chasing.** Scores in C minor, A minor and F minor
  rendered in the detected correct key. All four renders from an `A#m` score
  missed it entirely (E major, F# major, Eb minor, Ab minor) — see the
  enharmonic note under Known state.

### Commentary to give the user

A short evidence table, then what it means and what to change. Separate the
measured from the unmeasurable: say which numbers confirm the request was
honoured, flag anything objectively wrong (clipping, truncation, key drift),
and leave the musical verdict to them. Offer the specific lever for each
problem — a seed change, fewer lyric lines, a tempo that matches the score,
the key respelled.
