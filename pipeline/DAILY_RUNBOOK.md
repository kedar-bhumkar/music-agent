# Daily YuE2 routine: runbook

Run this when the schedule fires (or on request). Unattended mode: the
yue2-music interview is skipped because the user asked for a standing,
automatic routine with styles chosen by best guess.

Project: the repository root.
Day folder: `<YUE2_DAILY_ROOT>\<YYYY-MM-DD>\` (all heavy output goes here;
defaults to `daily_runs\` in the repo, set `YUE2_DAILY_ROOT` to move it).

## Rules that never bend
- Songs come only from `lyrics_inbox/` (lyrics the user supplied). Never fetch,
  scrape or invent lyrics. If the inbox is empty, say so and stop.
- Never delete the user's files. The script removes only what it created
  (stale ComfyUI input/output copies, the day's flac after mp3 conversion).
- Max 3 songs a day. Do not retry a song that failed twice.
- If a guard aborts (low disk space, ComfyUI will not start), report it and
  stop. Do not lower thresholds yourself.
- Output stays local. Nothing is published or uploaded.

## Steps
1. `python -I pipeline/daily_run.py pick --max 3`
   Nothing picked -> write the short "nothing to do" note and stop.
2. `python -I pipeline/daily_run.py prep`
   Prints key, BPM, length and lyric ratio per song. Skipped songs stay skipped.
3. For each song with status `prepped`, write
   `<YUE2_DAILY_ROOT>\<date>\work\<slug>\style.txt` (see below).
4. `python -I pipeline/daily_run.py render` (run in the background; each song
   takes about 7 to 15 minutes). Wait for the notification, then read the status
   lines. `blocked: HIGH risk` means fix the style or lyrics and rerun `render`.
5. `python -I pipeline/daily_run.py report --clean`
   Runs earshot once for the batch, makes the 320 kbps mp3s, updates
   `daily/ledger.json`, moves finished inbox files to `lyrics_inbox/done/`.
6. Reply with the report table and anything objectively wrong.

## Choosing the style (the "best guess")
Read `work/<slug>/facts.json` (key, BPM, length, meters) and the song's title.
Pick one recipe, different from the other songs today and from the last 7 days
in `daily/ledger.json`.

| Recipe | Genre | Instruments | Vocal | Groove | Fits |
|---|---|---|---|---|---|
| rock ballad | rock | rock_band | male_solo or duet_harmony | backbeat | minor key, 80 to 125 BPM |
| sufi pop-rock | sufi_rock | indian_acoustic (max 4 named) | male_nasal | keherwa | slow to mid, emotional |
| arab fusion | style per arab3 (oud, qanun, ney, darbuka, backbeat) | custom | match original | backbeat | minor key, any tempo |
| metal | metal | metal | male_deep | half_time | slow tempo only (below 110) |
| lofi | lofi | piano_led | female_sweet | sparse | quiet or romantic titles |
| 2000s Bollywood | bolly_2000s | indian_acoustic | duet_trading | keherwa | mid tempo |
| jazz | jazz | jazz_combo | female_solo | shuffle | 70 to 110 BPM |
| edm | edm | electronic | duet_harmony | four_floor | 95 to 135 BPM, avoid below 85 |

Build it with presets, always passing the score's tempo and key so the style
agrees with the ABC:

```
python -I pipeline/presets.py compose --genre G --instruments I --vocal V \
    --groove R --bpm keep --source-bpm <facts.bpm rounded> \
    --key "<facts.key as 'D minor' style>" --out <work>/<slug>/style.txt
```

Checks before saving: 20 to 40 words, 3 to 5 named instruments, BPM present,
key matches `facts.key`. Convert ABC keys: `Dm` -> "D minor", `Am` -> "A minor".

## Honest reporting
- Quote the earshot numbers. Never say a take "sounds" a certain way; genre,
  mood and tune accuracy are not measurable here.
- Known issues to flag when they appear: key misses (a score in `Gm` has missed
  five times, cause unknown), tempo read as about two thirds of the request
  (3 against 2 percussion pattern), endings that look cut (decay under 2 s with
  a length shortfall), and the tune drifting from the original (YuE2 only
  follows the ABC loosely; the exact-tune route is stems plus voice conversion).
- Compare each predicted risk with what was measured and say where the
  predictor was wrong.
