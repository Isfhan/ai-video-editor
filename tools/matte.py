"""Person matte for background blur / dim / replace, on the GPU when there is one.

Same model and same steps as `hyperframes remove-background` (u2net_human_seg, 320x320 input, ImageNet
normalisation, min-max scaled output, Lanczos upscale), but:
- it runs on an NVIDIA GPU through ONNX Runtime's CUDA provider (onnxruntime-gpu + the pip NVIDIA libraries
  that Whisper already uses), with the CPU as a fallback;
- ffmpeg scales every frame to 320x320 before Python sees it, and the result is a small grey mask video
  (lossless FFV1, 320x320) instead of a full-size VP9 video with alpha: the slow alpha encode is skipped and the
  mask is upscaled inside the final ffmpeg composite.

    ve.py matte <video> [--device auto|cuda|cpu]     write work/<name>/base_person_mask.mkv and time it
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import ve

SIZE = 320
MEAN = (0.485, 0.456, 0.406)
STD = (0.229, 0.224, 0.225)
MODEL = Path.home() / ".cache" / "hyperframes" / "background-removal" / "models" / "u2net_human_seg.onnx"


def _cuda_paths():
    """pip-installed NVIDIA DLLs (nvidia/*/bin in this venv) on the Windows DLL search path."""
    if os.name != "nt":
        return
    for b in (Path(sys.prefix) / "Lib" / "site-packages" / "nvidia").glob("*/bin"):
        try:
            os.add_dll_directory(str(b))
        except OSError:
            pass
        if str(b) not in os.environ["PATH"]:
            os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


def available() -> bool:
    """The model is on disk (HyperFrames downloads it on first use) and ONNX Runtime is installed."""
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return MODEL.is_file()


def seconds_per_second() -> float:
    """Rough matte time per second of video, for the time estimates shown to the user."""
    if not available():
        return 12.0                      # HyperFrames remove-background on the CPU
    import onnxruntime as ort
    return 1.6 if "CUDAExecutionProvider" in ort.get_available_providers() else 7.0


def session(device: str = "auto"):
    """(ONNX session, 'GPU'|'CPU'). A GPU that fails on the first frame falls back to the CPU."""
    import numpy as np
    _cuda_paths()
    import onnxruntime as ort
    ort.set_default_logger_severity(3)
    if device != "cpu" and "CUDAExecutionProvider" in ort.get_available_providers():
        try:
            s = ort.InferenceSession(str(MODEL), providers=["CUDAExecutionProvider"])
            s.run(None, {s.get_inputs()[0].name: np.zeros((1, 3, SIZE, SIZE), np.float32)})
            return s, "GPU"
        except Exception as e:  # noqa: BLE001
            if device == "cuda":
                sys.exit(f"ERROR: the GPU could not run the matte model: {str(e)[:300]}")
            print(f"note: GPU matte failed ({str(e)[:120]}), using the CPU", flush=True)
    return ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"]), "CPU"


def _fps(video: Path) -> str:
    r = subprocess.run([ve.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    return (r.stdout.strip().splitlines() or ["30/1"])[0] or "30/1"


def mask_video(src: Path, out: Path, device: str = "auto") -> str:
    """Write a 320x320 grey mask video (white = person) for every frame of src. Returns 'GPU' or 'CPU'."""
    import numpy as np
    sess, used = session(device)
    name = sess.get_inputs()[0].name
    fps = _fps(src)
    num, _, den = fps.partition("/")
    total = max(1, int(ve.probe(src)["duration"] * float(num) / float(den or 1)))
    dec = subprocess.Popen([ve.FFMPEG, "-v", "error", "-i", str(src), "-an", "-vf",
                            f"scale={SIZE}:{SIZE}:flags=lanczos,format=rgb24", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    tmp = out.with_name(out.stem + ".tmp" + out.suffix)
    enc = subprocess.Popen([ve.FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{SIZE}x{SIZE}",
                            "-r", fps, "-i", "-", "-c:v", "ffv1", str(tmp)], stdin=subprocess.PIPE)
    mean = np.array(MEAN, np.float32).reshape(3, 1, 1)
    std = np.array(STD, np.float32).reshape(3, 1, 1)
    fb, n, t0, last = SIZE * SIZE * 3, 0, time.time(), 0.0
    try:
        while True:
            buf = dec.stdout.read(fb)
            if len(buf) < fb:
                break
            x = np.frombuffer(buf, np.uint8).reshape(SIZE, SIZE, 3).astype(np.float32)
            x /= max(float(x.max()), 1.0)
            x = ((x.transpose(2, 0, 1) - mean) / std)[None]
            y = sess.run(None, {name: x})[0][0, 0]
            lo, hi = float(y.min()), float(y.max())
            m = np.clip(np.rint((y - lo) / ((hi - lo) or 1.0) * 255), 0, 255).astype(np.uint8)
            enc.stdin.write(m.tobytes())
            n += 1
            if time.time() - last > 15:
                last = time.time()
                el = last - t0
                print(f"  matte ({used}): {n}/{total} frames, {n / el:.0f} fps, about {max(0, total - n) / max(n / el, 1e-6) / 60:.1f} min left",
                      flush=True)
    finally:
        dec.stdout.close()
        dec.wait()
        enc.stdin.close()
        enc.wait()
    if n == 0 or enc.returncode != 0:
        tmp.unlink(missing_ok=True)
        sys.exit("ERROR: the person matte failed (no frames)")
    tmp.replace(out)
    print(f"  matte ({used}): {n} frames in {time.time() - t0:.0f}s ({n / (time.time() - t0):.0f} fps)", flush=True)
    return used


def cmd_matte(args):
    video = ve.resolve_video(args.video)
    wd = ve.workdir(video)
    src = wd / "base.mp4" if (wd / "base.mp4").exists() else video
    out = wd / "base_person_mask.mkv"
    if not available():
        sys.exit("ERROR: the matte model or onnxruntime is missing (run a background preview once to download it)")
    used = mask_video(src, out, args.device)
    print(json.dumps({"mask": str(out), "device": used}))


def add_parsers(sub):
    p = sub.add_parser("matte", help="person matte of a video (GPU when available), for background blur/replace")
    p.add_argument("video")
    p.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    p.set_defaults(fn=cmd_matte)

