"""Machine-specific settings for the music-agent pipeline.

Every path that differs between machines is read here, from (in order):
  1. a real environment variable, e.g. YUE2_COMFY_ROOT
  2. a `.env` file at the repository root (KEY=VALUE lines; gitignored)
  3. the default below

Copy `.env.example` to `.env` and fill in your own paths. Nothing in this file
should ever hold a real path, token or key.
"""
import os
import pathlib
import shutil

PROJECT = str(pathlib.Path(__file__).resolve().parent.parent)


def _load_dotenv(path):
    vals = {}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return vals


_DOTENV = _load_dotenv(os.path.join(PROJECT, ".env"))


def get(name, default=""):
    return os.environ.get(name) or _DOTENV.get(name) or default


def _which_dir(exe):
    found = shutil.which(exe)
    return os.path.dirname(found) if found else ""


# ComfyUI portable root: the folder holding python_embeded\ and ComfyUI\.
COMFY_ROOT = get("YUE2_COMFY_ROOT", r"<COMFY_ROOT>")
COMFY_INPUT = os.path.join(COMFY_ROOT, "ComfyUI", "input")
COMFY_OUTPUT = os.path.join(COMFY_ROOT, "ComfyUI", "output")
SERVER = get("YUE2_SERVER", "http://127.0.0.1:8188")

CKPT = get("YUE2_CKPT", "yue2_3b_int8_convrot.safetensors")
AUDIO_ENCODER = get("YUE2_AUDIO_ENCODER", "sheetsage2_bf16.safetensors")

# External tools. Defaults look on PATH.
YTDLP = get("YTDLP_EXE", shutil.which("yt-dlp") or "yt-dlp")
FFMPEG_DIR = get("FFMPEG_DIR", _which_dir("ffmpeg"))
_ffmpeg_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
FFMPEG = (os.path.join(FFMPEG_DIR, _ffmpeg_name) if FFMPEG_DIR
          else shutil.which("ffmpeg") or "ffmpeg")
NODE = get("NODE_EXE", shutil.which("node") or "")
# Python inside earshot's own venv (optional; only for measuring renders).
EARSHOT_PY = get("EARSHOT_PY", r"<EARSHOT_VENV>\Scripts\python.exe")

# Working folders. Defaults live inside the repo and are gitignored.
OUT_DIR = get("YUE2_OUT_DIR", os.path.join(PROJECT, "out"))
DOWNLOADS = get("YUE2_DOWNLOADS", os.path.join(PROJECT, "downloads"))
DAILY_ROOT = get("YUE2_DAILY_ROOT", os.path.join(PROJECT, "daily_runs"))
