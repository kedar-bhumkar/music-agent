#!/usr/bin/env python3
"""YuE2 ComfyUI pipeline driver.

Two-phase design:
  Phase 1  get an ABC score   -- `transcribe` (from audio) or `genabc` (from text)
  Phase 2  render it to audio -- `render`

Graphs are hand-built in API format, keyed by input name, from the schemas in
comfy_extras/nodes_yue2.py and nodes_audio_encoder.py. PrimitiveNode is a
frontend-only construct, so values are inlined; the API has no bypass, so
unused nodes are simply omitted.

Usage:
  yue2_pipe.py smoke
  yue2_pipe.py transcribe --audio song.mp3 [--mode melody|full] --out score.abc
  yue2_pipe.py genabc --style-file s.txt --lyrics-file l.txt [--mode full] --out score.abc
  yue2_pipe.py render --abc score.abc --style-file s.txt [--lyrics-file l.txt]
                      [--mode melody|full] [--seed N] [--duration SEC] [--name tag]
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402  (machine paths: see .env.example)
COMFY_ROOT = config.COMFY_ROOT
COMFY_INPUT = config.COMFY_INPUT
COMFY_OUTPUT = config.COMFY_OUTPUT
PROJECT = config.PROJECT
# YUE2_OUT_DIR lets unattended runs write to another drive.
OUT_DIR = config.OUT_DIR
SERVER = config.SERVER

CKPT = config.CKPT
AUDIO_ENCODER = config.AUDIO_ENCODER

CLIENT_ID = str(uuid.uuid4())


# ---------------------------------------------------------------- server I/O

def _post(path, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(SERVER + path, data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode("utf-8")
            return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise SystemExit(f"POST {path} failed ({e.code}):\n{detail}")


def _get(path, timeout=30):
    try:
        with urllib.request.urlopen(SERVER + path, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise SystemExit(f"GET {path} failed: {e}. Is the ComfyUI server running?")


def require_server():
    stats = _get("/system_stats", timeout=10)
    return stats["system"]["comfyui_version"]


def validate(graph):
    """Check every class and input name against /object_info before submitting."""
    problems = []
    for nid, node in graph.items():
        cls = node["class_type"]
        try:
            info = _get(f"/object_info/{cls}")
        except SystemExit:
            problems.append(f"node {nid}: unknown class {cls}")
            continue
        if cls not in info:
            problems.append(f"node {nid}: unknown class {cls}")
            continue
        spec = info[cls]["input"]
        known = set()
        for group in ("required", "optional", "hidden"):
            known |= set(spec.get(group, {}).keys())
        for name in node["inputs"]:
            if name not in known:
                problems.append(f"node {nid} ({cls}): no input named '{name}'; "
                                f"valid = {sorted(known)}")
    if problems:
        raise SystemExit("Graph validation failed:\n  " + "\n  ".join(problems))


def submit_and_wait(graph, label, poll=5.0, timeout=5400):
    validate(graph)
    resp = _post("/prompt", {"prompt": graph, "client_id": CLIENT_ID})
    if resp.get("node_errors"):
        raise SystemExit("Server rejected graph:\n"
                         + json.dumps(resp["node_errors"], indent=2))
    pid = resp["prompt_id"]
    print(f"[{label}] queued prompt_id={pid}", flush=True)

    start = time.time()
    while True:
        hist = _get(f"/history/{pid}")
        if pid in hist:
            entry = hist[pid]
            status = entry.get("status", {})
            if status.get("status_str") == "error" or not status.get("completed", True):
                msgs = status.get("messages", [])
                raise SystemExit(f"[{label}] execution error:\n"
                                 + json.dumps(msgs, indent=2)[:4000])
            print(f"[{label}] done in {time.time() - start:.0f}s", flush=True)
            return entry
        if time.time() - start > timeout:
            raise SystemExit(f"[{label}] timed out after {timeout}s")
        time.sleep(poll)


def free_models():
    try:
        _post("/free", {"unload_models": True, "free_memory": True})
        print("[free] models unloaded", flush=True)
    except SystemExit as e:
        print(f"[free] skipped: {e}", flush=True)


# ------------------------------------------------------------------- helpers

def read_text(path, what):
    if not path:
        return ""
    if not os.path.isfile(path):
        raise SystemExit(f"{what} file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def abc_duration(abc_path):
    """Seconds the score implies, via yue2/abc_check.py (single source of
    truth for bar counting -- it handles Zn multi-bar rests).

    Returns (seconds, bars, bpm) or None.
    """
    yue2_dir = os.path.join(PROJECT, "yue2")
    if yue2_dir not in sys.path:
        sys.path.insert(0, yue2_dir)
    try:
        import abc_check
    except ImportError:
        return None
    try:
        return abc_check.duration(abc_path)
    except Exception as e:
        print(f"[warn] could not time the score: {e}")
        return None


def abc_problems(abc_path):
    """Bar-length errors in the score, as a list of strings."""
    yue2_dir = os.path.join(PROJECT, "yue2")
    if yue2_dir not in sys.path:
        sys.path.insert(0, yue2_dir)
    try:
        import abc_check
        return abc_check.analyse(abc_path)["problems"]
    except Exception:
        return []


FFMPEG = shutil.which("ffmpeg") or config.FFMPEG
TARGET_TP = -1.0          # dBTP; earshot found 8 of 9 early takes clipping


def measure_true_peak(path):
    """True peak in dBTP via ffmpeg's loudnorm analysis pass, or None."""
    try:
        p = subprocess.run(
            [FFMPEG, "-hide_banner", "-nostats", "-i", path,
             "-af", "loudnorm=print_format=json", "-f", "null", "-"],
            capture_output=True, text=True, timeout=300)
    except Exception as e:
        print(f"[norm] could not run ffmpeg: {e}")
        return None
    m = re.findall(r'"input_tp"\s*:\s*"?(-?[\d.]+|inf)"?', p.stderr)
    if not m:
        return None
    try:
        return float(m[-1])
    except ValueError:
        return None


def normalize_peak(path, target=TARGET_TP):
    """Scale the file so its true peak sits at `target` dBTP.

    Peak-only: a single gain change, so relative dynamics are untouched.
    Files already at or below the target are left alone.
    """
    tp = measure_true_peak(path)
    if tp is None:
        print("[norm] true peak unreadable; left as-is")
        return None
    if tp <= target + 0.05:
        print(f"[norm] true peak {tp:+.2f} dBTP already <= {target:+.1f}; "
              f"left as-is")
        return tp
    gain = target - tp
    root, ext = os.path.splitext(path)
    tmp = f"{root}.norm{ext}"
    r = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostats", "-y", "-i", path,
         "-af", f"volume={gain:.3f}dB", "-c:a", "flac", tmp],
        capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not os.path.isfile(tmp):
        print(f"[norm] ffmpeg failed; left as-is\n{r.stderr[-400:]}")
        return tp
    os.replace(tmp, path)
    after = measure_true_peak(path)
    print(f"[norm] true peak {tp:+.2f} -> "
          f"{after:+.2f} dBTP (gain {gain:+.2f} dB)"
          if after is not None else
          f"[norm] applied {gain:+.2f} dB (was {tp:+.2f} dBTP)")
    return after


def collect_output(entry, label, name, normalize=True):
    """Copy SaveAudioAdvanced results into music_agent/out/."""
    os.makedirs(OUT_DIR, exist_ok=True)
    saved = []
    for node_out in entry.get("outputs", {}).values():
        for item in node_out.get("audio", []):
            src = os.path.join(COMFY_OUTPUT, item.get("subfolder", ""),
                               item["filename"])
            if not os.path.isfile(src):
                print(f"[{label}] WARNING missing file {src}")
                continue
            ext = os.path.splitext(item["filename"])[1]
            dst = os.path.join(OUT_DIR, f"{name}{ext}")
            n = 1
            while os.path.exists(dst):
                dst = os.path.join(OUT_DIR, f"{name}_{n}{ext}")
                n += 1
            shutil.copy2(src, dst)
            saved.append(dst)
            print(f"[{label}] saved {dst}  ({os.path.getsize(dst) / 1e6:.1f} MB)")
            if normalize:
                normalize_peak(dst)
    return saved


def collect_text(entry):
    """Pull PreviewAny text out of a history entry. Handles is_output_list."""
    chunks = []
    for node_out in entry.get("outputs", {}).values():
        for t in node_out.get("text", []):
            if isinstance(t, list):
                chunks.extend(str(x) for x in t)
            else:
                chunks.append(str(t))
    return chunks


# -------------------------------------------------------------------- graphs

def g_checkpoint(graph):
    graph["ckpt"] = {"class_type": "CheckpointLoaderSimple",
                     "inputs": {"ckpt_name": CKPT}}


def graph_render(style, lyrics, abc, mode, seed, duration, prefix,
                 steps=32, sampler="dpm_2", scheduler="sgm_uniform",
                 ks_seed=7, fmt="flac", tiled=True,
                 temperature=1.0, top_p=0.95, top_k=100,
                 repetition_penalty=1.2, cfg_scale=1.0):
    g = {}
    g_checkpoint(g)
    # cfg_scale 1.0 DISABLES guidance for style and lyrics (node tooltip).
    # The first ten renders all ran that way; raise it to make the style
    # string actually exert pressure.
    g["music"] = {"class_type": "YuE2GenerateMusic", "inputs": {
        "clip": ["ckpt", 1],
        "style": style,
        "lyrics": lyrics,
        "abc": abc,
        "seed": seed,
        "mode": mode,
        "max_duration": float(duration),
        "temperature": float(temperature),
        "top_p": float(top_p),
        "top_k": int(top_k),
        "repetition_penalty": float(repetition_penalty),
        "cfg_scale": float(cfg_scale),
    }}
    g["latent"] = {"class_type": "EmptyYuE2LatentAudio", "inputs": {
        "seconds": ["music", 1], "batch_size": 1}}
    g["ks"] = {"class_type": "KSampler", "inputs": {
        "model": ["ckpt", 0],
        "positive": ["music", 0],
        "negative": ["music", 0],
        "latent_image": ["latent", 0],
        "seed": ks_seed, "steps": steps, "cfg": 1.0,
        "sampler_name": sampler, "scheduler": scheduler, "denoise": 1.0,
    }}
    if tiled:
        g["vae"] = {"class_type": "VAEDecodeAudioTiled", "inputs": {
            "samples": ["ks", 0], "vae": ["ckpt", 2],
            "tile_size": 1920, "overlap": 128}}
    else:
        g["vae"] = {"class_type": "VAEDecodeAudio", "inputs": {
            "samples": ["ks", 0], "vae": ["ckpt", 2]}}
    g["save"] = {"class_type": "SaveAudioAdvanced", "inputs": {
        "audio": ["vae", 0], "filename_prefix": prefix, "format": fmt}}
    return g


def graph_transcribe(audio_filename, mode):
    return {
        "enc": {"class_type": "AudioEncoderLoader",
                "inputs": {"audio_encoder_name": AUDIO_ENCODER}},
        "load": {"class_type": "LoadAudio",
                 "inputs": {"audio": audio_filename}},
        "s2": {"class_type": "SheetSage2AudioToABC", "inputs": {
            "audio_encoder": ["enc", 0], "audio": ["load", 0], "mode": mode}},
        "prev": {"class_type": "PreviewAny", "inputs": {"source": ["s2", 0]}},
    }


def graph_genabc(style, lyrics, mode, seed, max_tokens=8192):
    g = {}
    g_checkpoint(g)
    g["abc"] = {"class_type": "YuE2GenerateABC", "inputs": {
        "clip": ["ckpt", 1],
        "style": style, "lyrics": lyrics, "seed": seed, "mode": mode,
        "max_abc_tokens": max_tokens, "temperature": 0.7, "top_p": 0.9,
        "top_k": 30, "repetition_penalty": 1.005, "penalty_window": 100,
    }}
    g["prev"] = {"class_type": "PreviewAny", "inputs": {"source": ["abc", 0]}}
    return g


# ------------------------------------------------------------------ commands

def cmd_smoke(a):
    ver = require_server()
    print(f"ComfyUI {ver} reachable. Running 20s text-path render (VRAM test).")
    g = graph_render(
        style="Hindi, male vocal, rock, 100 BPM, A minor, electric guitar, drums",
        lyrics="[verse]\nla la la la\nla la la la\n",
        abc="", mode="full", seed=1, duration=20.0,
        prefix="audio/smoke", steps=8)
    entry = submit_and_wait(g, "smoke", poll=4.0, timeout=1800)
    files = collect_output(entry, "smoke", "smoke_test")
    free_models()
    if files:
        print("\nSMOKE TEST PASSED -- checkpoint loads and a 20s off-mode "
              "render completes.\nNote: this does NOT prove a full-length "
              "melody-mode render fits in VRAM;\ntoken count scales with "
              "max_duration.")
    else:
        print("\nSmoke test produced no audio file; check the server log.")


def cmd_transcribe(a):
    require_server()
    src = os.path.abspath(a.audio)
    if not os.path.isfile(src):
        raise SystemExit(f"audio not found: {src}")
    os.makedirs(COMFY_INPUT, exist_ok=True)
    dst_name = os.path.basename(src)
    dst = os.path.join(COMFY_INPUT, dst_name)
    if os.path.abspath(dst) != src:
        shutil.copy2(src, dst)
        print(f"[transcribe] copied into ComfyUI/input as {dst_name}")

    g = graph_transcribe(dst_name, a.mode)
    entry = submit_and_wait(g, "transcribe", poll=4.0, timeout=3600)
    chunks = collect_text(entry)
    if not chunks:
        raise SystemExit("[transcribe] no ABC text returned")
    if len(chunks) > 1:
        print(f"[transcribe] NOTE: {len(chunks)} ABC strings returned "
              f"(is_output_list); concatenating.")
    abc = "\n".join(chunks)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(abc)
    print(f"[transcribe] wrote {a.out}  ({len(abc)} chars)")
    d = abc_duration(a.out)
    if d:
        print(f"[transcribe] score implies {d[1]} bars @ {d[2]:g} BPM "
              f"= {d[0]:.1f}s ({d[0]/60:.2f} min)")
    probs = abc_problems(a.out)
    if probs:
        print(f"[transcribe] WARNING {len(probs)} bar-length problem(s); "
              f"first few:")
        for p in probs[:5]:
            print("   ", p)
    free_models()


def cmd_genabc(a):
    require_server()
    style = read_text(a.style_file, "style")
    lyrics = read_text(a.lyrics_file, "lyrics")
    g = graph_genabc(style, lyrics, a.mode, a.seed)
    entry = submit_and_wait(g, "genabc", poll=4.0, timeout=3600)
    chunks = collect_text(entry)
    if not chunks:
        raise SystemExit("[genabc] no ABC returned")
    abc = "\n".join(chunks)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(abc)
    print(f"[genabc] wrote {a.out}  ({len(abc)} chars)")
    free_models()


def cmd_render(a):
    require_server()
    style = read_text(a.style_file, "style").strip()
    if not style:
        raise SystemExit("--style-file is required and must be non-empty")
    lyrics = read_text(a.lyrics_file, "lyrics")
    abc = read_text(a.abc, "abc") if a.abc else ""

    # Gate the silent empty-ABC -> off fallback (nodes_yue2.py line 68).
    if a.mode == "melody" and not abc.strip():
        raise SystemExit(
            "mode=melody with an empty ABC silently becomes mode=off, which "
            "generates a NEW song instead of preserving the melody.\n"
            "Pass --abc <file>, or use --mode full if you want a fresh song.")

    if abc.strip():
        probs = abc_problems(a.abc)
        if probs:
            print(f"[render] WARNING {len(probs)} bar-length problem(s) in "
                  f"{a.abc}; the server may reject the score:")
            for p in probs[:5]:
                print("   ", p)

    duration = a.duration
    if duration is None:
        d = abc_duration(a.abc) if abc.strip() else None
        if d:
            duration = min(900.0, round(d[0] + 15.0))
            print(f"[render] score = {d[1]} bars @ {d[2]:g} BPM = {d[0]:.1f}s; "
                  f"max_duration -> {duration:g}")
        else:
            duration = 240.0
            print(f"[render] no Q:/bars found; max_duration -> {duration:g}")

    name = a.name or "render"
    g = graph_render(style, lyrics, abc, a.mode, a.seed, duration,
                     f"audio/{name}", steps=a.steps,
                     tiled=not a.full_vae, fmt=a.format,
                     temperature=a.temperature, top_p=a.top_p,
                     top_k=a.top_k, repetition_penalty=a.rep_penalty,
                     cfg_scale=a.cfg)
    if a.cfg <= 1.0:
        print("[render] NOTE cfg_scale <= 1.0 disables style/lyric guidance")

    os.makedirs(OUT_DIR, exist_ok=True)
    spec_path = os.path.join(OUT_DIR, f"{name}.api.json")
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(g, f, indent=2, ensure_ascii=False)
    print(f"[render] submitted graph saved to {spec_path}")

    entry = submit_and_wait(g, "render", poll=10.0, timeout=7200)
    collect_output(entry, "render", name,
                   normalize=not getattr(a, "no_normalize", False))
    free_models()


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("smoke", help="short render to verify VRAM/checkpoint")
    sp.set_defaults(func=cmd_smoke)

    sp = sub.add_parser("transcribe", help="audio -> ABC via SheetSage2")
    sp.add_argument("--audio", required=True)
    sp.add_argument("--mode", choices=["melody", "full"], default="melody")
    sp.add_argument("--out", required=True)
    sp.set_defaults(func=cmd_transcribe)

    sp = sub.add_parser("genabc", help="style+lyrics -> ABC (no source audio)")
    sp.add_argument("--style-file", required=True)
    sp.add_argument("--lyrics-file")
    sp.add_argument("--mode", choices=["full", "melody"], default="full")
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--out", required=True)
    sp.set_defaults(func=cmd_genabc)

    sp = sub.add_parser("render", help="ABC+style+lyrics -> audio")
    sp.add_argument("--abc")
    sp.add_argument("--style-file", required=True)
    sp.add_argument("--lyrics-file")
    sp.add_argument("--mode", choices=["melody", "full"], default="melody")
    sp.add_argument("--seed", type=int, default=17)
    sp.add_argument("--duration", type=float,
                    help="max_duration seconds; default computed from the ABC")
    sp.add_argument("--steps", type=int, default=32)
    sp.add_argument("--name", help="output basename")
    sp.add_argument("--format", choices=["flac", "mp3", "opus"], default="flac")
    sp.add_argument("--full-vae", action="store_true",
                    help="use VAEDecodeAudio instead of tiled (more VRAM)")
    sp.add_argument("--no-normalize", action="store_true",
                    help=f"skip true-peak normalization to {TARGET_TP} dBTP")
    sp.add_argument("--cfg", type=float, default=1.0,
                    help="cfg_scale: guidance for style AND lyrics. 1.0 "
                         "DISABLES it (node default). Try 1.5-3.0.")
    sp.add_argument("--temperature", type=float, default=1.0,
                    help="lower = more coherent, less wandering (default 1.0)")
    sp.add_argument("--top-p", type=float, default=0.95)
    sp.add_argument("--top-k", type=int, default=100,
                    help="lower = more focused (default 100)")
    sp.add_argument("--rep-penalty", type=float, default=1.2)
    sp.set_defaults(func=cmd_render)

    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
