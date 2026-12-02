#!/usr/bin/env python3
"""Daily unattended YuE2 routine: deterministic stages only.

Songs come from lyrics_inbox/ (lyrics supplied by the user -- nothing is
fetched or invented). Style choice is NOT made here: after `prep`, Claude
reads each song's facts.json and writes style.txt following DAILY_RUNBOOK.md.

  daily_run.py pick   [--max 3] [--dry-run]   choose songs, resolve YouTube
  daily_run.py prep                            download, transcribe, trim lyrics
  daily_run.py render                          predict gate, render, per song
  daily_run.py report                          earshot, mp3, cleanup, report.md

Everything heavy is written under $YUE2_DAILY_ROOT/<date>/ so it can live on a
different drive from ComfyUI. Exit code is 0 unless a guard aborts the whole run.
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import yt_get  # noqa: E402  (YTDLP, FFMPEG_DIR, JS_ARGS, run)

PROJECT = os.path.dirname(HERE)
INBOX = os.path.join(PROJECT, "lyrics_inbox")
LEDGER = os.path.join(PROJECT, "daily", "ledger.json")
import config  # noqa: E402
DAY_ROOT = config.DAILY_ROOT
TODAY = os.environ.get("YUE2_DAILY_DATE") or dt.date.today().isoformat()
DAY = os.path.join(DAY_ROOT, TODAY)
WORK = os.path.join(DAY, "work")
RAW = os.path.join(DAY, "raw")
QUEUE = os.path.join(DAY, "queue.json")

COMFY_ROOT = config.COMFY_ROOT
COMFY_INPUT = config.COMFY_INPUT
COMFY_OUTPUT = config.COMFY_OUTPUT
SERVER = config.SERVER
EARSHOT_PY = config.EARSHOT_PY

MIN_FREE_C = float(os.environ.get("YUE2_MIN_FREE_C_GB", "3")) * 1e9
DUR_MIN, DUR_MAX = 150, 390          # seconds, source video
SCORE_MIN, SCORE_MAX = 90, 420       # seconds, transcribed score
RATIO_OK = 0.72                      # predict.py's safe band is 0.45-0.75
CFG = "2.0"


def say(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- state ----
def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def ledger():
    return load_json(LEDGER, [])


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s[:40] or "song"


def seed_for(slug):
    return int(hashlib.md5(slug.encode()).hexdigest(), 16) % 9000 + 100


def py(*args, env=None, **kw):
    """Run a project script with the isolated interpreter."""
    return subprocess.run([sys.executable, "-I", *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          env=env, **kw)


# --------------------------------------------------------------- guards ----
def guard_disk():
    comfy_drive = os.path.splitdrive(os.path.abspath(COMFY_ROOT))[0] + os.sep
    free = shutil.disk_usage(comfy_drive).free
    if free < MIN_FREE_C:
        sys.exit(f"ABORT: {comfy_drive} has {free / 1e9:.1f} GB free, need "
                 f"{MIN_FREE_C / 1e9:.0f} GB. Free space there and rerun.")
    os.makedirs(DAY, exist_ok=True)
    day_drive = os.path.splitdrive(os.path.abspath(DAY_ROOT))[0] + os.sep
    if shutil.disk_usage(day_drive).free < 5e9:
        sys.exit(f"ABORT: less than 5 GB free on {day_drive}")


def server_up():
    try:
        urllib.request.urlopen(SERVER + "/system_stats", timeout=3).read()
        return True
    except Exception:
        return False


def ensure_server():
    if server_up():
        return
    say("[server] not running; starting ComfyUI")
    os.makedirs(DAY, exist_ok=True)
    log = open(os.path.join(DAY, "comfy.log"), "ab")
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen(
        [os.path.join(COMFY_ROOT, "python_embeded", "python.exe"), "-s",
         "ComfyUI/main.py", "--disable-auto-launch", "--port", "8188"],
        cwd=COMFY_ROOT, stdout=log, stderr=log, creationflags=flags)
    for _ in range(60):
        time.sleep(3)
        if server_up():
            say("[server] up")
            return
    sys.exit("ABORT: ComfyUI did not come up within 3 minutes")


# ----------------------------------------------------------------- pick ----
def parse_inbox_file(path):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    if not lines or not lines[0].startswith("#"):
        return None
    head = [h.strip() for h in lines[0].lstrip("# ").split("|")]
    if len(head) < 2:
        return None
    return {"title": head[0], "artist": head[1],
            "url": head[2] if len(head) > 2 and head[2] else None,
            "lyrics": "\n".join(lines[1:]).strip()}


def resolve_video(song):
    target = song["url"] or f"ytsearch1:{song['title']} {song['artist']}"
    r = yt_get.run([yt_get.YTDLP, "--no-playlist", "--skip-download",
                    "--print", "%(id)s|%(duration)s|%(title)s"]
                   + yt_get.JS_ARGS + [target])
    if r.returncode != 0 or "|" not in r.stdout:
        return None, f"yt-dlp lookup failed: {r.stderr.strip()[-200:]}"
    vid, dur, title = r.stdout.strip().splitlines()[0].split("|", 2)
    try:
        dur = int(float(dur))
    except ValueError:
        return None, "no duration reported"
    return {"id": vid, "duration": dur, "yt_title": title}, None


def cmd_pick(a):
    if not a.dry_run:
        guard_disk()
    done = {e["slug"] for e in ledger()}
    inbox = sorted(glob.glob(os.path.join(INBOX, "*.txt")))
    pool = [p for p in inbox if slugify(os.path.basename(p)[:-4]) not in done]
    if not pool:
        say("Nothing to do: lyrics_inbox/ has no unprocessed files.")
        return
    random.shuffle(pool)
    queue = []
    for path in pool:
        if len(queue) >= min(a.max, 3):
            break
        song = parse_inbox_file(path)
        if not song or len(song["lyrics"].split()) < 20:
            say(f"skip {os.path.basename(path)}: needs '# title | artist' "
                f"header and lyrics")
            continue
        vid, err = resolve_video(song)
        if err:
            say(f"skip {song['title']}: {err}")
            continue
        if not DUR_MIN <= vid["duration"] <= DUR_MAX:
            say(f"skip {song['title']}: video is {vid['duration']}s "
                f"(allowed {DUR_MIN}-{DUR_MAX}s)")
            continue
        slug = slugify(os.path.basename(path)[:-4])
        queue.append({"slug": slug, "inbox": path, "status": "picked",
                      **{k: song[k] for k in ("title", "artist")}, **vid})
        say(f"picked {slug}: {song['title']} / {song['artist']}  "
            f"[{vid['id']}] {vid['duration']}s")
    if a.dry_run:
        say("(dry run: nothing written)")
        return
    save_json(QUEUE, queue)
    say(f"queue -> {QUEUE}  ({len(queue)} song(s))")


# ----------------------------------------------------------------- prep ----
def abc_facts(abc):
    r = py(os.path.join(PROJECT, "yue2", "abc_check.py"), abc)
    out = r.stdout
    m = re.search(r"PROBLEMS:\s*(\d+)", out)
    d = re.search(r"DURATION:\s*(\d+) bars @ ([\d.]+) BPM = ([\d.]+)s", out)
    text = open(abc, encoding="utf-8").read()
    k = re.search(r"^K:\s*(\S+)", text, re.M)
    meters = sorted(set(re.findall(r"^M:\s*(\S+)", text, re.M)))
    if not (m and d and k):
        return None
    return {"problems": int(m.group(1)), "bars": int(d.group(1)),
            "bpm": float(d.group(2)), "seconds": float(d.group(3)),
            "key": k.group(1), "meters": meters}


def stanzas_of(text):
    """Split lyrics into stanzas on blank lines (every 4 lines if none)."""
    blocks = [b.strip().splitlines() for b in re.split(r"\n\s*\n", text.strip())
              if b.strip()]
    if len(blocks) == 1 and len(blocks[0]) > 6:
        lines = blocks[0]
        blocks = [lines[i:i + 4] for i in range(0, len(lines), 4)]
    return [[ln.strip() for ln in b if ln.strip()] for b in blocks]


def norm(lines):
    return " ".join(re.sub(r"[^\w ]", "", ln.lower()) for ln in lines)


def tag(stanzas):
    """Most repeated stanza -> [chorus]; the rest -> [verse]. Empty [intro]."""
    counts = {}
    for s in stanzas:
        counts[norm(s)] = counts.get(norm(s), 0) + 1
    chorus = max(counts, key=counts.get) if max(counts.values()) > 1 else None
    out = ["[intro]", ""]
    for s in stanzas:
        out.append("[chorus]" if norm(s) == chorus else "[verse]")
        out += s + [""]
    return "\n".join(out).rstrip() + "\n"


def trim_variants(stanzas):
    """Yield progressively shorter versions: collapse repeated lines inside
    stanzas, then cap repeated stanzas at 2, then at 1 (keeping the last)."""
    yield stanzas
    def dedupe_lines(s):
        out = []
        for ln in s:
            if not out or norm([ln]) != norm([out[-1]]):
                out.append(ln)
        return out
    v = [dedupe_lines(s) for s in stanzas]
    yield v
    for cap in (2, 1):
        seen, kept = {}, []
        for i, s in enumerate(v):
            n = norm(s)
            last = all(norm(t) != n for t in v[i + 1:])
            seen[n] = seen.get(n, 0) + 1
            if seen[n] <= cap or last:
                kept.append(s)
        yield kept
    yield [s for s in kept if len(s) > 1] or kept


def ratio_for(abc, lyrics_path, work):
    style = os.path.join(work, "_probe_style.txt")
    with open(style, "w", encoding="utf-8") as f:
        f.write("Hindi, probe\n")
    r = py(os.path.join(HERE, "predict.py"), "--abc", abc, "--style-file",
           style, "--lyrics-file", lyrics_path, "--cfg", CFG, "--source-bpm",
           "100", "--name", "_probe")
    m = re.search(r"^\s+ratio\s+([\d.]+)", r.stdout, re.M)
    return float(m.group(1)) if m else None


def download(vid, dest_mp3):
    os.makedirs(os.path.dirname(dest_mp3), exist_ok=True)
    r = yt_get.run([yt_get.YTDLP, "--no-playlist", "-x", "--audio-format",
                    "mp3", "--audio-quality", "0", "--ffmpeg-location",
                    yt_get.FFMPEG_DIR] + yt_get.JS_ARGS +
                   ["-o", dest_mp3[:-4] + ".%(ext)s",
                    f"https://www.youtube.com/watch?v={vid}"])
    return r.returncode == 0 and os.path.isfile(dest_mp3), r.stderr[-300:]


def cmd_prep(a):
    guard_disk()
    ensure_server()
    queue = load_json(QUEUE, [])
    for item in queue:
        if item["status"] != "picked":
            continue
        slug, work = item["slug"], os.path.join(WORK, item["slug"])
        os.makedirs(work, exist_ok=True)
        mp3 = os.path.join(work, f"{slug}.mp3")
        ok, err = download(item["id"], mp3)
        if not ok:
            item["status"] = f"skipped: download failed ({err.strip()[-80:]})"
            say(f"{slug}: {item['status']}")
            continue
        abc = os.path.join(work, "song.abc")
        r = py(os.path.join(HERE, "yue2_pipe.py"), "transcribe", "--audio",
               mp3, "--mode", "melody", "--out", abc)
        for stale in glob.glob(os.path.join(COMFY_INPUT, f"{slug}.*")):
            os.remove(stale)          # transcribe copies audio onto C:
        if r.returncode != 0 or not os.path.isfile(abc):
            item["status"] = f"skipped: transcribe failed ({r.stderr[-120:].strip()})"
            say(f"{slug}: {item['status']}")
            continue
        facts = abc_facts(abc)
        if not facts:
            item["status"] = "skipped: could not read score facts"
        elif facts["problems"]:
            item["status"] = f"skipped: {facts['problems']} bar problem(s)"
        elif not SCORE_MIN <= facts["seconds"] <= SCORE_MAX:
            item["status"] = f"skipped: score is {facts['seconds']:.0f}s"
        if item["status"].startswith("skipped"):
            say(f"{slug}: {item['status']}")
            continue

        song = parse_inbox_file(item["inbox"])
        best, best_ratio = None, None
        lyr_path = os.path.join(work, "lyrics.txt")
        for variant in trim_variants(stanzas_of(song["lyrics"])):
            with open(lyr_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(tag(variant))
            ratio = ratio_for(abc, lyr_path, work)
            best = tag(variant)
            best_ratio = ratio
            if ratio is not None and ratio <= RATIO_OK:
                break
        with open(lyr_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(best)
        facts.update({"ratio": best_ratio, "title": item["title"],
                      "artist": item["artist"]})
        save_json(os.path.join(work, "facts.json"), facts)
        item["status"] = "prepped"
        if best_ratio is None or best_ratio > 0.75:
            item["note"] = f"lyrics ratio {best_ratio} after trimming"
        say(f"{slug}: prepped  key {facts['key']}  {facts['bpm']:g} BPM  "
            f"{facts['seconds']:.0f}s  ratio {best_ratio}")
        if os.path.isfile(mp3):
            os.remove(mp3)            # keep D: tidy; the score is what matters
    save_json(QUEUE, queue)
    say("Next: write <work>/<slug>/style.txt for each 'prepped' song "
        "(see DAILY_RUNBOOK.md), then run `render`.")


# --------------------------------------------------------------- render ----
def cmd_render(a):
    guard_disk()
    ensure_server()
    queue = load_json(QUEUE, [])
    os.makedirs(RAW, exist_ok=True)
    env = dict(os.environ, YUE2_OUT_DIR=RAW)
    for item in queue:
        if item["status"] != "prepped":
            continue
        slug, work = item["slug"], os.path.join(WORK, item["slug"])
        style = os.path.join(work, "style.txt")
        if not os.path.isfile(style) or not open(style, encoding="utf-8").read().strip():
            item["status"] = "blocked: no style.txt written"
            say(f"{slug}: {item['status']}")
            continue
        abc, lyr = os.path.join(work, "song.abc"), os.path.join(work, "lyrics.txt")
        p = py(os.path.join(HERE, "predict.py"), "--abc", abc, "--style-file",
               style, "--lyrics-file", lyr, "--cfg", CFG, "--source-bpm",
               str(item.get("bpm") or load_json(os.path.join(work, 'facts.json'), {}).get('bpm', 100)),
               "--name", slug)
        risks = re.findall(r"\[(HIGH|MED|LOW)\]\s+(.+)", p.stdout)
        item["risks"] = [f"{s}: {t}" for s, t in risks]
        if any(s == "HIGH" for s, _ in risks):
            item["status"] = "blocked: HIGH risk " + "; ".join(
                t for s, t in risks if s == "HIGH")
            say(f"{slug}: {item['status']}")
            continue
        facts = load_json(os.path.join(work, "facts.json"), {})
        cmd = [os.path.join(HERE, "yue2_pipe.py"), "render", "--abc", abc,
               "--style-file", style, "--lyrics-file", lyr, "--mode", "melody",
               "--cfg", CFG, "--seed", str(seed_for(slug)), "--name", slug]
        for attempt in (1, 2):
            t0 = time.time()
            r = subprocess.run([sys.executable, "-I", *cmd], env=env,
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            if r.returncode == 0:
                break
            transient = "Is the ComfyUI server running" in (r.stdout + r.stderr)
            say(f"{slug}: render attempt {attempt} failed"
                f"{' (server down)' if transient else ''}")
            if attempt == 1 and transient:
                ensure_server()
            else:
                break
        flac = os.path.join(RAW, f"{slug}.flac")
        if r.returncode == 0 and os.path.isfile(flac):
            item["status"] = "rendered"
            item["render_s"] = round(time.time() - t0)
            item["seed"] = seed_for(slug)
            item["asked_bpm"] = facts.get("bpm")
            item["want_s"] = facts.get("seconds")
            item["score_key"] = facts.get("key")
        else:
            item["status"] = "failed: render " + (r.stderr or r.stdout)[-150:].strip()
        for leftover in glob.glob(os.path.join(COMFY_OUTPUT, "audio", f"{slug}*")):
            os.remove(leftover)       # ComfyUI keeps its own copy on C:
        say(f"{slug}: {item['status']}")
        save_json(QUEUE, queue)
    save_json(QUEUE, queue)


# --------------------------------------------------------------- report ----
def cmd_report(a):
    queue = load_json(QUEUE, [])
    done = [q for q in queue if q["status"] == "rendered"]
    if done:
        expected = {q["slug"]: [q["asked_bpm"], q["want_s"]] for q in done}
        save_json(os.path.join(RAW, "expected.json"), expected)
        for q in done:
            src = os.path.join(config.OUT_DIR, f"{q['slug']}.predict.json")
            if os.path.isfile(src):
                shutil.copy2(src, RAW)
        env = dict(os.environ, VERIFY_DIR=RAW, VERIFY_EXT="flac")
        r = subprocess.run([EARSHOT_PY, os.path.join(HERE, "verify_renders.py"),
                            *[q["slug"] for q in done]], env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        measure = load_json(os.path.join(RAW, "_earshot_measure.json"), {})
        say(r.stdout[-3000:])
        for q in done:
            m = measure.get(q["slug"], {})
            key = m.get("key")
            q["measured"] = {
                "tempo": m.get("tempo"), "duration": m.get("duration"),
                "key": key[0] if isinstance(key, list) and key else key,
                "lufs": m.get("lufs"), "peak": m.get("true_peak_dbtp"),
                "lra": m.get("lra_lu"), "clipped": m.get("clipped_samples"),
                "decay_ms": m.get("decay_ms")}
            flac = os.path.join(RAW, f"{q['slug']}.flac")
            mp3 = os.path.join(DAY, f"{q['slug']}.mp3")
            enc = subprocess.run(
                [config.FFMPEG, "-y",
                 "-loglevel", "error", "-i", flac, "-codec:a", "libmp3lame",
                 "-b:a", "320k", mp3], capture_output=True)
            if enc.returncode == 0 and os.path.isfile(mp3):
                os.remove(flac)
                shutil.copy2(os.path.join(RAW, f"{q['slug']}.api.json"), DAY) \
                    if os.path.isfile(os.path.join(RAW, f"{q['slug']}.api.json")) else None
                q["mp3"] = mp3
            q["status"] = "done"

    led = ledger()
    for q in queue:
        if q["status"] == "done" or q["status"].startswith(("skipped", "failed")):
            led.append({"date": TODAY, "slug": q["slug"], "title": q["title"],
                        "video_id": q.get("id"), "status": q["status"],
                        "style": (open(os.path.join(WORK, q["slug"], "style.txt"),
                                       encoding="utf-8").read().strip()
                                  if os.path.isfile(os.path.join(WORK, q["slug"], "style.txt"))
                                  else None),
                        "seed": q.get("seed"), "measured": q.get("measured")})
            if q["status"] == "done":
                os.makedirs(os.path.join(INBOX, "done"), exist_ok=True)
                try:
                    shutil.move(q["inbox"], os.path.join(INBOX, "done"))
                except OSError:
                    pass
    save_json(LEDGER, led)
    save_json(QUEUE, queue)
    write_report(queue)
    shutil.rmtree(WORK, ignore_errors=True) if a.clean else None


def write_report(queue):
    L = [f"# YuE2 daily run {TODAY}", ""]
    ok = [q for q in queue if q["status"] == "done"]
    L += ["| song | asked BPM | measured | score key | measured key | length vs score | LUFS | peak | decay |",
          "|---|---|---|---|---|---|---|---|---|"]
    for q in ok:
        m = q["measured"]
        k = m["key"]
        kstr = f"{k['key']} (r={k['r']:.2f})" if isinstance(k, dict) else str(k)
        short = (q["want_s"] - m["duration"]) if m.get("duration") else None
        L.append(f"| {q['title']} | {q['asked_bpm']:g} | {m['tempo']} | "
                 f"{q['score_key']} | {kstr} | "
                 f"{'%+.1fs short' % short if short is not None else '-'} | "
                 f"{m['lufs']} | {m['peak']} | {m['decay_ms']} ms |")
    L += ["", "## Notes", ""]
    for q in queue:
        if q["status"] != "done":
            L.append(f"- **{q['title']}**: {q['status']}")
        for r in q.get("risks", []):
            L.append(f"- {q['title']} predicted {r}")
    L += ["", "Earshot reads tempo, key, level and timing. It cannot judge "
          "genre, mood, tune accuracy or taste; that is for you to listen to.", ""]
    path = os.path.join(DAY, "report.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    say(f"report -> {path}")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("pick")
    s.add_argument("--max", type=int, default=3)
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(func=cmd_pick)
    sub.add_parser("prep").set_defaults(func=cmd_prep)
    sub.add_parser("render").set_defaults(func=cmd_render)
    s = sub.add_parser("report")
    s.add_argument("--clean", action="store_true",
                   help="delete the day's work folder afterwards")
    s.set_defaults(func=cmd_report)
    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
