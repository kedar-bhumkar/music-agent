#!/usr/bin/env python3
"""Download a YouTube URL's audio as mp3 into its own fresh directory.

Each download gets an empty directory of its own under downloads/ (or $YUE2_DOWNLOADS),
named by video id. Files are named by video id too -- real titles contain
characters like | and ? that break Windows paths.

Usage:
  yt_get.py <url> [--dir-name NAME]
Prints the absolute path of the resulting mp3 on the last line.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

# A Windows console is often cp1252; video titles routinely contain characters it cannot
# encode. Force UTF-8 with replacement so printing metadata never aborts a
# download.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (machine paths: see .env.example)
YTDLP = config.YTDLP
FFMPEG_DIR = config.FFMPEG_DIR
DOWNLOADS = config.DOWNLOADS

# YouTube extraction without a JS runtime is deprecated and silently drops
# formats. Only deno is enabled by default; point NODE_EXE at node if you use it.
NODE = config.NODE
JS_ARGS = ["--js-runtimes", "node"] if NODE and os.path.isfile(NODE) else []


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("--dir-name", help="override the destination folder name")
    a = p.parse_args()

    for exe, label in ((YTDLP, "yt-dlp"), (config.FFMPEG, "ffmpeg")):
        if not (os.path.isfile(exe) or shutil.which(exe)):
            sys.exit(f"{label} not found at {exe}")

    # Metadata first, so the directory can be named by video id.
    meta = run([YTDLP, "--no-playlist", "--dump-single-json",
                "--skip-download"] + JS_ARGS + [a.url])
    if meta.returncode != 0:
        sys.exit(f"yt-dlp metadata failed:\n{meta.stderr[:2000]}")
    info = json.loads(meta.stdout)
    vid = info.get("id") or "unknown"
    title = info.get("title", "")
    dur = info.get("duration")
    print(f"title    : {title}")
    print(f"video id : {vid}")
    if dur:
        print(f"duration : {dur}s ({dur // 60}:{dur % 60:02d})")

    dest = os.path.join(DOWNLOADS, a.dir_name or vid)
    if os.path.isdir(dest) and os.listdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest, exist_ok=True)

    dl = run([YTDLP, "--no-playlist", "-x",
              "--audio-format", "mp3", "--audio-quality", "0"]
             + (["--ffmpeg-location", FFMPEG_DIR] if FFMPEG_DIR else [])
             + JS_ARGS +
             ["-o", os.path.join(dest, "%(id)s.%(ext)s"),
              a.url])
    if dl.returncode != 0:
        sys.exit(f"yt-dlp download failed:\n{dl.stderr[-3000:]}")

    mp3s = [f for f in os.listdir(dest) if f.lower().endswith(".mp3")]
    if not mp3s:
        sys.exit(f"no mp3 produced in {dest}\n{dl.stdout[-2000:]}")
    path = os.path.join(dest, mp3s[0])
    print(f"size     : {os.path.getsize(path) / 1e6:.1f} MB")
    print(path)


if __name__ == "__main__":
    main()
