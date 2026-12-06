"""
ve.py - local AI video editor toolkit (driven by an AI coding agent).

Subcommands:
  doctor                     check ffmpeg / python / GPU / whisper setup
  list                       list videos in raw/ and their editing state
  probe <video>              show duration, resolution, fps, audio info
  frames <video> [--count N] extract still frames so the agent can look at the video
  transcribe <video>         local Whisper transcript with word timestamps
  silences <video>           detect silent ranges with ffmpeg
  plan <video>               build work/<name>/edl.json (segments to KEEP)
  cut <video> --remove A-B   remove time ranges (seconds) from the edl
  render <video> [options]   render the edl to output/
  clips <video> --spec F     export several highlight clips described in a json
  merge <videos...> --name N join several clips into work/merged/N.mp4

Video arguments may be a path or just a file name inside raw/.
Original files in raw/ are never modified.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
OUT = ROOT / "output"
WORK = ROOT / "work"
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mts", ".3gp", ".wmv"}

FORMATS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


# ----------------------------------------------------------------- helpers
def _deep_merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        base[k] = _deep_merge(base.get(k, {}), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def load_config() -> dict:
    """config.json (shared defaults) + config.local.json (personal, git-ignored) on top."""
    with open(ROOT / "config.json", encoding="utf-8") as f:
        cfg = json.load(f)
    local = ROOT / "config.local.json"
    if local.exists():
        with open(local, encoding="utf-8") as f:
            cfg = _deep_merge(cfg, json.load(f))
    return cfg


CFG = load_config()


def find_tool(name: str) -> str:
    p = shutil.which(name)
    if p:
        return p
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages",
                           "Gyan.FFmpeg*", "*", "bin", f"{name}.exe")
    hits = glob.glob(pattern)
    if hits:
        return hits[0]
    sys.exit(f"ERROR: {name} not found. Install with: winget install Gyan.FFmpeg")


FFMPEG = find_tool("ffmpeg")
FFPROBE = find_tool("ffprobe")


def natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def project_clips(name: str) -> list:
    """Clips of a project folder raw/<name>/ in order (order.txt with one file name per line wins, else natural sort)."""
    d = RAW / name
    clips = sorted([f for f in d.iterdir() if f.suffix.lower() in VIDEO_EXT], key=natural_key)
    order = d / "order.txt"
    if order.exists():
        wanted = [ln.strip() for ln in order.read_text(encoding="utf-8").splitlines() if ln.strip()]
        by_name = {c.name: c for c in clips}
        clips = [by_name[w] for w in wanted if w in by_name] + [c for c in clips if c.name not in wanted]
    return clips


def prepare_project(name: str, force: bool = False) -> Path:
    """Merge all clips of raw/<name>/ into work/<name>/source.mp4 (single clip: linked, untouched)."""
    clips = project_clips(name)
    if not clips:
        sys.exit(f"ERROR: raw/{name}/ has no video clips yet - put the shots for this video in that folder")
    wd = WORK / name
    wd.mkdir(parents=True, exist_ok=True)
    src, stamp = wd / "source.mp4", wd / "source.stamp"
    key = json.dumps([[c.name, c.stat().st_size, int(c.stat().st_mtime)] for c in clips])
    if src.exists() and stamp.exists() and stamp.read_text() == key and not force:
        return src
    src.unlink(missing_ok=True)
    infos = [probe(c) for c in clips]
    if len(clips) == 1 and clips[0].suffix.lower() == ".mp4":
        try:
            os.link(clips[0], src)
        except OSError:
            shutil.copy2(clips[0], src)
        bounds = [{"clip": clips[0].name, "start": 0.0, "end": round(infos[0]["duration"], 3)}]
    else:
        vertical = sum(1 for i in infos if i.get("height", 0) >= i.get("width", 1)) >= len(infos) / 2
        W_, H_ = (1080, 1920) if vertical else (1920, 1080)
        fps = min(60, round(max(i.get("fps", 30) for i in infos)))
        print(f"merging {len(clips)} clips -> {W_}x{H_} {fps}fps: " + ", ".join(c.name for c in clips))
        concat_files([str(c) for c in clips], src, W_, H_, fps, blur_fill=True)
        bounds, t = [], 0.0
        for c, i in zip(clips, infos):
            bounds.append({"clip": c.name, "start": round(t, 3), "end": round(t + i["duration"], 3)})
            t += i["duration"]
    save_json(wd / "clips.json", bounds)
    stamp.write_text(key)
    print(f"project '{name}': {len(clips)} clip(s) -> {src}")
    return src


_NAME_RE = re.compile(r"^[\w][\w .\-]{0,79}$")


def safe_name(name: str | None) -> str:
    """A project name that stays inside raw/ work/ output/: letters, digits, space, '_', '-', '.'; no paths."""
    n = (name or "").strip().strip("/\\")
    if not _NAME_RE.match(n) or n.endswith(".") or ".." in n:
        sys.exit(f"ERROR: '{name}' is not a valid project name - use letters, numbers, '-' or '_' (e.g. my-video)")
    return n


def vname(video: Path) -> str:
    """Name used for work/ and output/ folders: the project name for merged projects, else the file stem."""
    if video.name == "source.mp4" and video.parent.parent == WORK:
        return video.parent.name
    return video.stem


def out_dir(video: Path) -> Path:
    d = OUT / vname(video)
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_video(arg: str) -> Path:
    name = arg.strip("/\\")
    if name and "/" not in name and "\\" not in name and (RAW / name).is_dir():
        return prepare_project(safe_name(name)).resolve()
    if name and "/" not in name and "\\" not in name and (WORK / safe_name(name) / "part.json").exists():
        return (WORK / name / "source.mp4").resolve()     # a part of a split project (tools/parts.py)
    p = Path(arg)
    for cand in (p, RAW / arg, ROOT / arg, WORK / "merged" / arg):
        if cand.is_file():
            return cand.resolve()
    # allow name without extension
    for ext in VIDEO_EXT:
        cand = RAW / (arg + ext)
        if cand.is_file():
            return cand.resolve()
    sys.exit(f"ERROR: video not found: {arg}")


def workdir(video: Path) -> Path:
    d = WORK / vname(video)
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(cmd: list, cwd: Path | None = None, capture=True) -> subprocess.CompletedProcess:
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=capture,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        tail = "\n".join((r.stderr or "").strip().splitlines()[-25:])
        sys.exit(f"ERROR running {Path(str(cmd[0])).name} (exit {r.returncode}):\n{tail}")
    return r


def fmt_t(sec: float) -> str:
    sec = max(0.0, sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def save_json(path: Path, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ probe
def probe(video: Path) -> dict:
    r = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", video])
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
    info = {"file": str(video), "duration": float(d["format"].get("duration", 0)),
            "size_mb": round(int(d["format"].get("size", 0)) / 1e6, 1),
            "has_video": v is not None, "has_audio": a is not None}
    if v:
        w, h = int(v["width"]), int(v["height"])
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        rot = int(v.get("tags", {}).get("rotate", rot))
        if abs(rot) % 180 == 90:
            w, h = h, w
        fps = 30.0
        for key in ("avg_frame_rate", "r_frame_rate"):
            num, _, den = v.get(key, "0/0").partition("/")
            try:
                val = float(num) / float(den or 1)
                if 1 <= val <= 240:
                    fps = val
                    break
            except (ValueError, ZeroDivisionError):
                pass
        info.update({"width": w, "height": h, "fps": round(fps, 3), "vcodec": v.get("codec_name"),
                     "orientation": "vertical" if h > w else ("square" if h == w else "landscape")})
    if a:
        info.update({"acodec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate", 0)),
                     "channels": a.get("channels")})
    return info


def cmd_probe(args):
    print(json.dumps(probe(resolve_video(args.video)), indent=2))


# ------------------------------------------------------------------ projects
def cmd_new(args):
    name = safe_name(re.sub(r"[^\w\-]+", "-", args.name.strip()).strip("-"))
    d = RAW / name
    d.mkdir(parents=True, exist_ok=True)
    print(f"project folder ready: {d}\nPut all the shots/clips for this video inside it "
          f"(they are merged in name order; an order.txt with one file name per line sets a custom order).")


def cmd_prepare(args):
    src = prepare_project(args.name, force=args.force)
    print(json.dumps(load_json(WORK / args.name / "clips.json"), indent=1))
    print(src)


# ------------------------------------------------------------------ transcript fixes
def _retime(seg: dict, text: str):
    """Replace a segment's text; spread its time over the new words by character length."""
    words = text.split()
    s0, e0 = seg["start"], seg["end"]
    if seg.get("words"):
        s0, e0 = seg["words"][0]["start"], seg["words"][-1]["end"]
    total = sum(len(w) + 1 for w in words) or 1
    t, out = s0, []
    for w in words:
        d = (e0 - s0) * (len(w) + 1) / total
        out.append({"start": round(t, 3), "end": round(t + d, 3), "word": w, "prob": 1.0})
        t += d
    seg["text"], seg["words"] = text, out


def cmd_fix(args):
    video = resolve_video(args.video)
    wd = workdir(video)
    tr_path = wd / "transcript.json"
    tr = load_json(tr_path)
    n = 0
    for item in args.seg or []:
        idx, _, text = item.partition("=")
        _retime(tr["segments"][int(idx)], text.strip())
        n += 1
    strip = lambda w: w.strip(".,!?؟،۔")  # noqa: E731
    for item in args.replace or []:
        old, _, new = item.partition("=>")
        ot, nt = old.split(), new.split()
        for seg in tr["segments"]:
            ws = seg.get("words") or []
            i, hit = 0, False
            while i + len(ot) <= len(ws):
                if [strip(w["word"]) for w in ws[i:i + len(ot)]] == ot:
                    s0, e0 = ws[i]["start"], ws[i + len(ot) - 1]["end"]
                    tail = ws[i + len(ot) - 1]["word"][len(strip(ws[i + len(ot) - 1]["word"])):]
                    tot = sum(len(x) + 1 for x in nt) or 1
                    t, rep_ws = s0, []
                    for k, x in enumerate(nt):
                        d = (e0 - s0) * (len(x) + 1) / tot
                        rep_ws.append({"start": round(t, 3), "end": round(t + d, 3),
                                       "word": x + (tail if k == len(nt) - 1 else ""), "prob": 1.0})
                        t += d
                    ws[i:i + len(ot)] = rep_ws
                    i += len(nt)
                    hit = True
                else:
                    i += 1
            if hit or old in seg["text"]:
                seg["text"] = " ".join(w["word"] for w in ws) if ws else seg["text"].replace(old, new)
                n += 1
    if args.drop:
        drop = {int(i) for i in args.drop}
        tr["segments"] = [s for i, s in enumerate(tr["segments"]) if i not in drop]
        n += len(drop)
    save_json(tr_path, tr)
    write_transcript_txt(tr, wd / "transcript.txt")
    write_srt(segments_to_cues(tr["segments"]), wd / "transcript.srt")
    print(f"{n} fix(es) applied -> {wd / 'transcript.txt'}")


# ------------------------------------------------------------------ list
def cmd_list(args):
    projects = sorted(p for p in RAW.iterdir() if p.is_dir()) if RAW.exists() else []
    for pr in projects:
        clips = project_clips(pr.name)
        state = []
        wd = WORK / pr.name
        if (wd / "source.mp4").exists():
            state.append("merged")
        if (wd / "transcript.json").exists():
            state.append("transcribed")
        if (wd / "fx.json").exists():
            state.append("designed")
        if (OUT / pr.name).exists() and any((OUT / pr.name).glob("*.mp4")):
            state.append("rendered")
        print(f"[project] {pr.name:30s} {len(clips)} clip(s)  {', '.join(state) or 'new'}")
    vids = sorted(p for p in RAW.iterdir() if p.suffix.lower() in VIDEO_EXT) if RAW.exists() else []
    for v in vids:
        print(f"[loose]   {v.name}  <- not in a project folder: ask the user for a project name, then `new <name>`")
    if not vids and not projects:
        print("raw/ is empty - create a project with `new <name>` and put the clips inside raw/<name>/")
        return


# ------------------------------------------------------------------ frames
def cmd_frames(args):
    video = resolve_video(args.video)
    info = probe(video)
    d = workdir(video) / "frames"
    d.mkdir(exist_ok=True)
    for old in d.glob("*.jpg"):
        old.unlink()
    if args.times:
        times = [float(t) for t in args.times.split(",")]
    else:
        n = args.count
        times = [info["duration"] * (i + 0.5) / n for i in range(n)]
    paths = []
    for t in times:
        out = d / f"frame_{t:08.2f}.jpg"
        run([FFMPEG, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
             "-vf", "scale='min(640,iw)':-2", "-q:v", "4", out])
        paths.append(str(out))
    print("\n".join(paths))


# ------------------------------------------------------------ transcribe
def _add_cuda_dlls():
    """Make pip-installed NVIDIA DLLs (cuBLAS / cuDNN) visible on Windows."""
    if os.name != "nt":
        return
    site = Path(sys.executable).resolve().parent.parent / "Lib" / "site-packages" / "nvidia"
    for b in site.glob("*/bin"):
        os.add_dll_directory(str(b))
        os.environ["PATH"] = str(b) + os.pathsep + os.environ["PATH"]


def decode_audio_16k(video: Path):
    """Decode audio to 16 kHz mono float32 with ffmpeg (avoids PyAV version issues)."""
    import numpy as np
    r = subprocess.run([FFMPEG, "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode != 0:
        sys.exit("ERROR decoding audio: " + r.stderr.decode("utf-8", "replace")[-500:])
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def load_whisper(model_name: str, device: str = "auto"):
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    import warnings
    warnings.filterwarnings("ignore", module="huggingface_hub")
    _add_cuda_dlls()
    from faster_whisper import WhisperModel
    attempts = []
    if device in ("auto", "cuda"):
        attempts += [("cuda", "float16"), ("cuda", "int8_float16"), ("cuda", "int8")]
    if device in ("auto", "cpu"):
        attempts += [("cpu", "int8")]
    last = None
    for dev, ct in attempts:
        try:
            m = WhisperModel(model_name, device=dev, compute_type=ct)
            print(f"whisper: {model_name} on {dev} ({ct})", file=sys.stderr)
            return m, dev
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"whisper: {dev}/{ct} unavailable ({str(e).splitlines()[0][:120]})", file=sys.stderr)
    raise SystemExit(f"ERROR: could not load whisper model: {last}")


def fix_spelling(text: str) -> str:
    """Apply config spelling_fixes (whole words, case-insensitive) - e.g. the user's name."""
    for wrong, right in CFG.get("spelling_fixes", {}).items():
        text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", right, text, flags=re.IGNORECASE)
    return text


HALLUCINATIONS = {"موسیقی", "music", "[music]", "(music)", "♪", "संगीत", "تالیاں", "applause",
                  "subtitles by the amara.org community", "شکریہ"}


def is_hallucination(text: str) -> bool:
    t = re.sub(r"[\s\.\!\[\]\(\)♪]+", " ", text.lower()).strip()
    return not t or t in HALLUCINATIONS or text.strip().lower() in HALLUCINATIONS


def cmd_transcribe(args):
    video = resolve_video(args.video)
    wd = workdir(video)
    lang = args.lang or CFG.get("language", "auto")
    lang = None if lang == "auto" else lang
    model, dev = load_whisper(args.model or CFG["whisper_model"], args.device)
    t0 = time.time()
    audio = decode_audio_16k(video)
    # NOTE: Whisper hotwords badly hurt Urdu transcription in testing (missed most speech), so the
    # name is only fixed afterwards via spelling_fixes. Pass --prompt explicitly if really needed.
    hot = None

    def run_pass(chunk, offset, vad, language):
        segments, info = model.transcribe(
            chunk, language=language, word_timestamps=True, vad_filter=vad,
            vad_parameters={"min_silence_duration_ms": 400}, beam_size=5,
            condition_on_previous_text=False, initial_prompt=args.prompt, hotwords=hot,
            no_speech_threshold=0.6 if vad else 0.9, log_prob_threshold=-1.0 if vad else -2.0)
        res = []
        for s in segments:
            if not vad and s.no_speech_prob > 0.7:
                continue
            words = [{"start": round(offset + w.start, 3), "end": round(offset + w.end, 3),
                      "word": fix_spelling(w.word.strip()), "prob": round(w.probability, 3)}
                     for w in (s.words or []) if w.word.strip()]
            res.append({"start": round(offset + s.start, 3), "end": round(offset + s.end, 3),
                        "text": fix_spelling(s.text.strip()), "words": words})
        return res, info

    segs, info = run_pass(audio, 0.0, True, lang)
    lang_used = lang or info.language
    duration = len(audio) / 16000
    print(f"language: {info.language} (p={info.language_probability:.2f}), duration {fmt_t(duration)}",
          file=sys.stderr)

    # Pass 2: background music often fools the voice detector -> re-check long gaps / "music" segments
    real = [s for s in segs if not is_hallucination(s["text"])]
    gaps, prev = [], 0.0
    for s in real + [{"start": duration, "end": duration}]:
        if s["start"] - prev > 4.0:
            gaps.append((prev, s["start"]))
        prev = max(prev, s["end"])
    if gaps and not args.no_recheck:
        print(f"re-checking {len(gaps)} gap(s) without voice detection: "
              + ", ".join(f"{a:.0f}-{b:.0f}s" for a, b in gaps), file=sys.stderr)
        for a, b in gaps:
            extra, _ = run_pass(audio[int(a * 16000):int(b * 16000)], a, False, lang_used)
            real += [x for x in extra if not is_hallucination(x["text"])]
        real.sort(key=lambda s: s["start"])

    out = {"source": str(video), "language": lang_used, "duration": duration, "segments": real}
    for s in real:
        print(f"  [{fmt_t(s['start'])}] {s['text']}", file=sys.stderr)
    save_json(wd / "transcript.json", out)
    write_transcript_txt(out, wd / "transcript.txt")
    write_srt(segments_to_cues(out["segments"]), wd / "transcript.srt")
    print(f"done in {time.time() - t0:.0f}s on {dev}")
    print(f"transcript: {wd / 'transcript.txt'}")


def write_transcript_txt(tr: dict, path: Path):
    lines = [f"# {Path(tr['source']).name}  language={tr['language']}  duration={fmt_t(tr['duration'])}",
             "# [index] start -> end | text   (times in seconds in brackets for cut commands)"]
    for i, s in enumerate(tr["segments"]):
        lines.append(f"[{i}] {fmt_t(s['start'])} -> {fmt_t(s['end'])} ({s['start']:.2f}-{s['end']:.2f}) | {s['text']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------- silences
def detect_silences(video: Path, noise_db: float, min_dur: float) -> list:
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(video), "-vn",
                        "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    sil, start = [], None
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            sil.append((start, float(m.group(1))))
            start = None
    if start is not None:
        sil.append((start, probe(video)["duration"]))
    return sil


def cmd_silences(args):
    video = resolve_video(args.video)
    p = CFG["plan"]
    sil = detect_silences(video, args.noise or p["silence_noise_db"], args.min or p["silence_min_duration"])
    total = sum(e - s for s, e in sil)
    for s, e in sil:
        print(f"{s:9.2f} - {e:9.2f}  ({e - s:.2f}s)")
    print(f"{len(sil)} silences, {total:.1f}s total")


# ------------------------------------------------------------------- plan
def norm_word(w: str) -> str:
    w = re.sub(r"[\s\.\,\!\?\;\:\"'،۔؟।…\-]+", "", w.lower())
    return re.sub(r"(.)\1+", r"\1", w)


def merge_ranges(ranges: list, gap: float = 0.0) -> list:
    out = []
    for s, e in sorted(ranges):
        if out and s <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return out


def subtract_ranges(keep: list, remove: list) -> list:
    res = []
    for s, e in keep:
        cur = [[s, e]]
        for rs, re_ in remove:
            nxt = []
            for a, b in cur:
                if re_ <= a or rs >= b:
                    nxt.append([a, b])
                else:
                    if rs > a:
                        nxt.append([a, rs])
                    if re_ < b:
                        nxt.append([re_, b])
            cur = nxt
        res.extend(cur)
    return res


def words_in(tr: dict | None, s: float, e: float) -> str:
    if not tr:
        return ""
    ws = [w["word"] for seg in tr["segments"] for w in seg["words"]
          if (w["start"] + w["end"]) / 2 >= s and (w["start"] + w["end"]) / 2 <= e]
    return " ".join(ws)


def write_edl(video: Path, segs: list, duration: float, tr: dict | None, note: str):
    wd = workdir(video)
    segs = [[round(s, 3), round(e, 3)] for s, e in segs if e - s > 0.05]
    kept = sum(e - s for s, e in segs)
    edl = {"source": str(video), "duration": round(duration, 3), "note": note,
           "kept_duration": round(kept, 3), "removed_duration": round(duration - kept, 3),
           "segments": [{"start": s, "end": e, "text": words_in(tr, s, e)} for s, e in segs]}
    save_json(wd / "edl.json", edl)
    lines = [f"# EDL for {video.name}: keep {len(segs)} segments, {fmt_t(kept)} of {fmt_t(duration)} "
             f"(removing {duration - kept:.1f}s)"]
    prev = 0.0
    for i, (s, e) in enumerate(segs):
        if s - prev > 0.05:
            lines.append(f"      --- cut {prev:.2f}-{s:.2f} ({s - prev:.2f}s) ---")
        lines.append(f"[{i}] {s:.2f}-{e:.2f} ({e - s:.1f}s) | {words_in(tr, s, e)}")
        prev = e
    if duration - prev > 0.05:
        lines.append(f"      --- cut {prev:.2f}-{duration:.2f} ({duration - prev:.2f}s) ---")
    (wd / "edl.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(lines[0])
    print(f"edl: {wd / 'edl.json'}\nreadable: {wd / 'edl.txt'}")


def cmd_plan(args):
    video = resolve_video(args.video)
    wd = workdir(video)
    info = probe(video)
    dur = info["duration"]
    p = CFG["plan"]
    tr_path = wd / "transcript.json"
    tr = load_json(tr_path) if tr_path.exists() and not args.silence_only else None
    if args.keep_all:
        write_edl(video, [[0, dur]], dur, tr, "keep everything")
        return
    if tr:
        fillers = {norm_word(f) for f in CFG["fillers"]}
        if args.soft_fillers:
            fillers |= {norm_word(f) for f in CFG["soft_fillers"]}
        ranges, removed_fillers, filler_ranges = [], [], []
        for seg in tr["segments"]:
            for w in seg["words"]:
                if norm_word(w["word"]) in fillers:
                    removed_fillers.append(w["word"])
                    filler_ranges.append((w["start"], w["end"]))
                    continue
                ranges.append([w["start"], w["end"]])
        # glue words separated by short pauses into speech blocks
        blocks = merge_ranges(ranges, gap=args.gap if args.gap is not None else p["max_word_gap"])
        segs = [[max(0.0, s - p["pad_before"]), min(dur, e + p["pad_after"])] for s, e in blocks]
        segs = merge_ranges(segs, gap=0.05)
        # cut the filler words themselves, without eating into neighbouring words
        if filler_ranges:
            allw = sorted((w["start"], w["end"]) for seg in tr["segments"] for w in seg["words"])
            cuts = []
            for fs, fe in filler_ranges:
                prev_end = max([e for s, e in allw if e <= fs + 0.01 and (s, e) != (fs, fe)], default=fs)
                next_start = min([s for s, e in allw if s >= fe - 0.01 and (s, e) != (fs, fe)], default=fe)
                cuts.append((max(prev_end + 0.03, fs - 0.05), min(next_start - 0.03, fe + 0.05)))
            segs = subtract_ranges(segs, [c for c in cuts if c[1] > c[0]])
        note = f"transcript-based; removed fillers: {removed_fillers}"
        print(f"fillers removed ({len(removed_fillers)}): {' '.join(removed_fillers) or '-'}")
    else:
        sil = detect_silences(video, p["silence_noise_db"], p["silence_min_duration"])
        pad = 0.12
        sil = [[s + pad, e - pad] for s, e in sil if e - s > 2 * pad]
        segs = subtract_ranges([[0.0, dur]], sil)
        note = "silence-based (no transcript)"
    segs = [s for s in segs if s[1] - s[0] >= p["min_segment"]]
    write_edl(video, segs, dur, tr, note)


def parse_range(r: str):
    a, _, b = r.partition("-")
    return float(a), float(b)


def cmd_cut(args):
    video = resolve_video(args.video)
    wd = workdir(video)
    edl = load_json(wd / "edl.json")
    tr_path = wd / "transcript.json"
    tr = load_json(tr_path) if tr_path.exists() else None
    segs = [[s["start"], s["end"]] for s in edl["segments"]]
    if args.remove:
        segs = subtract_ranges(segs, [parse_range(r) for r in args.remove])
    if args.drop:
        idx = {int(i) for i in args.drop}
        segs = [s for i, s in enumerate(segs) if i not in idx]
    if args.add:
        segs = merge_ranges(segs + [list(parse_range(r)) for r in args.add], gap=0.0)
    if args.trim_start is not None:
        segs = subtract_ranges(segs, [(0, args.trim_start)])
    if args.trim_end is not None:
        segs = subtract_ranges(segs, [(args.trim_end, edl["duration"] + 1)])
    segs = [s for s in segs if s[1] - s[0] >= 0.1]
    write_edl(video, segs, edl["duration"], tr, edl.get("note", "") + " | edited")


# --------------------------------------------------------------- captions
PUNCT_END = tuple(".?!,،۔؟।")


def segments_to_cues(segments: list) -> list:
    return [(s["start"], s["end"], s["text"]) for s in segments if s["text"]]


def remap_words(tr: dict, segs: list) -> list:
    """Map transcript words onto the edited timeline."""
    out, offset = [], 0.0
    allwords = [(si, w) for si, seg in enumerate(tr["segments"]) for w in seg["words"]]
    for ki, (s, e) in enumerate(segs):
        for si, w in allwords:
            mid = (w["start"] + w["end"]) / 2
            if s <= mid <= e:
                ns = offset + max(w["start"], s) - s
                ne = offset + min(w["end"], e) - s
                # group key changes at sentence boundaries AND at cuts
                out.append({"start": ns, "end": max(ne, ns + 0.05), "word": w["word"], "grp": (si, ki)})
        offset += e - s
    return out


def group_cues(words: list, max_words: int, max_dur: float, gap_break: float = 0.6) -> list:
    cues, cur = [], []
    for w in words:
        # let a sentence-final word join the current line instead of standing alone
        tail_ok = w["word"].endswith(PUNCT_END) and len(cur) <= max_words and w["start"] - (cur[-1]["end"] if cur else 0) < 0.3
        if cur and ((len(cur) >= max_words and not tail_ok) or w["end"] - cur[0]["start"] > max_dur
                    or w["start"] - cur[-1]["end"] > gap_break
                    or w.get("grp", (0,))[0] != cur[-1].get("grp", (0,))[0]):
            cues.append(cur)
            cur = []
        cur.append(w)
        if w["word"].endswith(PUNCT_END) and len(cur) >= 2:
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    res = []
    for i, c in enumerate(cues):
        start, end = c[0]["start"], c[-1]["end"]
        if i + 1 < len(cues):  # keep caption up until next one if the gap is small
            nxt = cues[i + 1][0]["start"]
            end = nxt if nxt - end < 0.4 else end + 0.2
        res.append((start, end, " ".join(w["word"] for w in c), c))
    return res


def srt_time(t: float) -> str:
    ms = int(round(max(0, t) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(cues: list, path: Path):
    lines = []
    for i, c in enumerate(cues, 1):
        s, e, t = c[0], c[1], c[2]
        lines += [str(i), f"{srt_time(s)} --> {srt_time(e)}", t, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def ass_time(t: float) -> str:
    cs = int(round(max(0, t) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def hex_to_ass(hexcol: str, alpha: int = 0) -> str:
    h = hexcol.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper().replace("&H", "&H", 1)


def ass_escape(t: str) -> str:
    return t.replace("{", "(").replace("}", ")").replace("\r", "").replace("\n", "\\N")


def font_for_text(text: str, latin: str) -> str:
    fonts = CFG["captions"]["fonts"]
    if re.search(r"[؀-ۿݐ-ݿﭐ-﻿]", text):
        return fonts.get("ur", latin)
    if re.search(r"[ऀ-ॿ]", text):
        return fonts.get("hi", latin)
    return latin


def write_ass(cues: list, path: Path, W: int, H: int, lang: str, style: str, fx_events=(), margin=None):
    """cues: (start, end, text, words). style: classic | box | pop. fx_events: dicts kind/start/end/text."""
    fonts = CFG["captions"]["fonts"]
    brand = CFG.get("brand", {})
    accent = hex_to_ass(brand.get("accent", "#FFD400"))
    highlight = hex_to_ass(brand.get("highlight", brand.get("accent", "#FFD400"))) + "&"
    title_font = brand.get("title_font", "Arial Black")
    font = fonts.get(lang, fonts["default"])
    vertical = H > W
    base = min(W, H)
    size = base * (0.075 if vertical else 0.06)
    if style == "pop":
        size *= 1.12
    if lang == "ur":
        size *= 2.4  # Nastaliq glyphs render ~half size for their line height
    size = round(size)
    margin_v = round(H * (margin if margin is not None else ((0.26 if style == "pop" else 0.22) if vertical else 0.08)))
    margin_lr = round(W * 0.06)
    if style == "box":
        border, outline, shadow, back = 3, round(size * 0.18), 0, "&H80000000"
    elif style == "pop":
        border, outline, shadow, back = 1, max(3, round(size * 0.09)), max(2, round(size * 0.05)), "&H96000000"
    else:
        border, outline, shadow, back = 1, max(2, round(size * 0.07)), round(size * 0.03), "&H64000000"
    hook_size = round(base * (0.095 if vertical else 0.075))
    call_size = round(base * (0.085 if vertical else 0.065))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},&H00FFFFFF,&H000000FF,&H00000000,{back},-1,0,0,0,100,100,0,0,{border},{outline},{shadow},2,{margin_lr},{margin_lr},{margin_v},1
Style: Hook,{title_font},{hook_size},&H00141414,&H000000FF,{accent},&H96000000,-1,0,0,0,100,100,0,0,3,{round(hook_size * 0.28)},{round(hook_size * 0.08)},8,{margin_lr},{margin_lr},{round(H * 0.11)},1
Style: Callout,{title_font},{call_size},&H00141414,&H000000FF,{accent},&H96000000,-1,0,0,0,100,100,0,0,3,{round(call_size * 0.3)},{round(call_size * 0.08)},8,{margin_lr},{margin_lr},{round(H * (0.17 if vertical else 0.08))},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for c in cues:
        s, e, t = c[0], c[1], c[2]
        words = c[3] if len(c) > 3 else None
        if style == "pop" and words:
            for k, w in enumerate(words):
                ks = s if k == 0 else w["start"]
                ke = words[k + 1]["start"] if k + 1 < len(words) else e
                if ke - ks < 0.02:
                    continue
                parts = []
                for j, ww in enumerate(words):
                    txt = ass_escape(ww["word"])
                    if j == k:
                        parts.append(f"{{\\c{highlight}\\fscx110\\fscy110}}{txt}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                    else:
                        parts.append(txt)
                pre = "{\\fad(70,0)}" if k == 0 else ""
                ev.append(f"Dialogue: 0,{ass_time(ks)},{ass_time(ke)},Default,,0,0,0,,{pre}{' '.join(parts)}")
        else:
            ev.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Default,,0,0,0,,{ass_escape(t)}")
    for fx in fx_events:
        txt = ass_escape(fx["text"])
        fn = font_for_text(fx["text"], title_font)
        fn_tag = f"\\fn{fn}" if fn != title_font else ""
        if fx["kind"] == "hook":
            anim = "\\fad(120,250)\\fscx55\\fscy55\\t(0,180,\\fscx106\\fscy106)\\t(180,280,\\fscx100\\fscy100)"
            sty = "Hook"
        else:
            anim = "\\fad(0,200)\\fscx40\\fscy40\\t(0,150,\\fscx110\\fscy110)\\t(150,240,\\fscx100\\fscy100)"
            sty = "Callout"
        ev.append(f"Dialogue: 1,{ass_time(fx['start'])},{ass_time(fx['end'])},{sty},,0,0,0,,{{{anim}{fn_tag}}}{txt}")
    path.write_text(head + "\n".join(ev) + "\n", encoding="utf-8")


# ----------------------------------------------------------------- render
def encoder_args(preview: bool) -> list:
    enc = CFG["encode"]
    if nvenc_works():
        v = ["-c:v", "h264_nvenc", "-preset", "p1" if preview else "p5", "-rc", "vbr",
             "-cq", "32" if preview else str(enc["nvenc_cq"]), "-b:v", "0"]
    else:
        v = ["-c:v", "libx264", "-preset", "ultrafast" if preview else "medium",
             "-crf", "30" if preview else str(enc["x264_crf"])]
    return v + ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]


_NVENC = None


def nvenc_works() -> bool:
    global _NVENC
    if _NVENC is None:
        r = subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1",
                            "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True, text=True)
        _NVENC = r.returncode == 0
    return _NVENC


def output_size(info: dict, fmt: str) -> tuple:
    if fmt in FORMATS:
        return FORMATS[fmt]
    w, h = info["width"], info["height"]
    return w - w % 2, h - h % 2


def apply_style(opts, info):
    """--style engaging turns on the whole 'teaching reel' look."""
    if getattr(opts, "style", "basic") != "engaging":
        return
    if opts.format == "keep":
        opts.format = "9:16" if info["height"] > info["width"] else (
            "1:1" if info["height"] == info["width"] else "16:9")
    opts.enhance = True
    opts.punch_zoom = True
    opts.progress_bar = True
    opts.sfx = True
    if opts.captions != "none":
        opts.captions = "burn"
        opts.caption_style = opts.caption_style or "pop"
        opts.words_per_caption = opts.words_per_caption or 3


def remap_time(t: float, segs: list):
    """Original-video time -> edited-timeline time (snaps forward if t falls inside a cut)."""
    off = 0.0
    for s, e in segs:
        if t < s:
            return off
        if t <= e:
            return off + t - s
        off += e - s
    return None


def video_pieces(segs: list, zooms: list, punch: float | None) -> list:
    """Split kept segments into pieces with a zoom factor. punch = alternate jump-cut zoom."""
    pieces = []
    for i, (s, e) in enumerate(segs):
        base = (1.0 if i % 2 == 0 else punch) if punch else 1.0
        cuts = {s, e}
        for zs, ze, _ in zooms:
            for b in (zs, ze):
                if s + 0.2 < b < e - 0.2:
                    cuts.add(b)
        pts = sorted(cuts)
        for a, b in zip(pts, pts[1:]):
            mid = (a + b) / 2
            hit = next(((zs, zz) for zs, ze, zz in zooms if zs <= mid <= ze), None)
            if hit:
                pieces.append((a, b, hit[1], abs(a - hit[0]) < 0.25))
            else:
                pieces.append((a, b, base, False))
    return pieces


def ensure_sfx() -> dict:
    """Generate simple sound effects locally (no downloads, no licensing issues)."""
    d = ASSETS / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    specs = {
        "pop": "aevalsrc='0.9*sin(2*PI*(500+3500*t)*t)*exp(-t*35)':s=48000:d=0.18",
        "whoosh": "aevalsrc='(random(0)*2-1)*pow(sin(PI*t/0.5),2)':s=48000:d=0.5",
    }
    post = {"pop": "aformat=channel_layouts=stereo",
            "whoosh": "bandpass=f=1800:width_type=o:w=2.5,highpass=f=300,volume=1.6,aformat=channel_layouts=stereo"}
    out = {}
    for name, src in specs.items():
        p = d / f"{name}.wav"
        if not p.exists():
            run([FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", src, "-af", post[name], p])
        out[name] = p
    return out


def reframe_chain(i: int, z: float, ramp: bool, opts, W: int, H: int, fps: float) -> list:
    """Statements turning trimmed piece [p{i}] into [v{i}] at WxH with zoom z."""
    fy = CFG.get("brand", {}).get("focus_y", 0.35)
    cy = opts.crop_y if opts.crop_y != 0.5 else fy
    cx = opts.crop_x
    st = []
    if opts.format in FORMATS and opts.fit == "blur":
        st.append(f"[p{i}]split=2[pb{i}][pf{i}]")
        st.append(f"[pb{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=25:2[pbb{i}]")
        st.append(f"[pf{i}]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos[pff{i}]")
        cur = f"[pbb{i}][pff{i}]overlay=(W-w)/2:(H-h)/2,setsar=1"
        if z > 1.001 and not ramp:
            cur += f",crop=iw/{z}:ih/{z}:(iw-ow)*{cx}:(ih-oh)*{cy},scale={W}:{H}:flags=lanczos"
    else:
        zc = 1.0 if ramp else z
        cur = (f"[p{i}]crop=w='min(iw,ih*{W}/{H})/{zc}':h='min(ih,iw*{H}/{W})/{zc}'"
               f":x='(iw-ow)*{cx}':y='(ih-oh)*{cy}',scale={W}:{H}:flags=lanczos,setsar=1")
    if ramp and z > 1.001:
        n = max(2, round(0.35 * fps))
        cur += (f",zoompan=z='if(lt(on,{n}),1+({z}-1)*(1-pow(1-on/{n},2)),{z})'"
                f":x='(iw-iw/zoom)*{cx}':y='(ih-ih/zoom)*{cy}':d=1:s={W}x{H}:fps={fps},setsar=1")
    st.append(cur + f"[v{i}]")
    return st


def build_graph(ctx: dict, audio_only=False, loudnorm=None) -> str:
    A = CFG["audio"]
    opts, info, segs, W, H = ctx["opts"], ctx["info"], ctx["segs"], ctx["W"], ctx["H"]
    L = []
    has_a = info["has_audio"]
    total = sum(e - s for s, e in segs)
    fps = min(60, round(info["fps"], 3))

    # ---- audio pieces (original segments, short fades against clicks)
    if has_a:
        for i, (s, e) in enumerate(segs):
            d = e - s
            fd = min(0.015, d / 4)
            L.append(f"[0:a:0]atrim=start={s:.3f}:end={e:.3f},asetpts=PTS-STARTPTS,"
                     f"aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"afade=t=in:d={fd:.3f},afade=t=out:st={d - fd:.3f}:d={fd:.3f}[a{i}]")
        L.append("".join(f"[a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=0:a=1[acat]")
    else:
        L.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={total:.3f}[acat]")

    # ---- video pieces (may be split further for zooms)
    if not audio_only:
        pieces = ctx["pieces"]
        for i, (s, e, z, ramp) in enumerate(pieces):
            L.append(f"[0:v:0]trim=start={s:.3f}:end={e:.3f},setpts=PTS-STARTPTS,fps={fps}[p{i}]")
            L.extend(reframe_chain(i, z, ramp, opts, W, H, fps))
        L.append("".join(f"[v{i}]" for i in range(len(pieces))) + f"concat=n={len(pieces)}:v=1:a=0[vcat]")
        chain = "[vcat]"
        filters = []
        if getattr(opts, "enhance", False):
            if getattr(opts, "look", None) is not None:   # HyperFrames base: denoise + colour grade + DSLR light
                import look as _look
                filters.append(",".join(x for x in ("hqdn3d=2:1.5:4:4,unsharp=5:5:0.6:5:5:0", _look.video_filter(opts.look)) if x))
            else:
                filters.append("hqdn3d=2:1.5:4:4,unsharp=5:5:0.8:5:5:0,eq=contrast=1.05:saturation=1.15:gamma=1.02")
        if ctx.get("ass_name"):
            fontsdir = os.path.relpath(FONTS, WORK / "x").replace("\\", "/")
            filters.append(f"subtitles=filename={ctx['ass_name']}:fontsdir='{fontsdir}'")
        if filters:
            L.append(f"{chain}{','.join(filters)}[vfx]")
            chain = "[vfx]"
        if getattr(opts, "progress_bar", False):
            bh = max(6, round(H * 0.007))
            col = CFG.get("brand", {}).get("accent", "#FFD400").lstrip("#")
            L.append(f"color=c=0x{col}:s={W}x{bh}:r={fps}[pbar]")
            L.append(f"{chain}[pbar]overlay=x='-w+w*t/{total:.3f}':y=H-h:shortest=1[vpb]")
            chain = "[vpb]"
        tail = ",scale=-2:540" if opts.preview else ""
        L.append(f"{chain}format=yuv420p{tail}[vout]")

    # ---- audio chain
    ach = "[acat]"
    if opts.clean_audio and has_a:
        import look as _look
        vf = _look.voice_filter(getattr(opts, "voice", None))
        if vf:
            L.append(f"{ach}{vf}[acl]")
            ach = "[acl]"
    if ctx.get("music_idx") is not None:
        mv = opts.music_volume if opts.music_volume is not None else A["music_volume"]
        fade_st = max(0.0, total - 2.5)
        L.append(f"[{ctx['music_idx']}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={mv},"
                 f"afade=t=in:d=1.5,afade=t=out:st={fade_st:.2f}:d=2.5[mus]")
        if opts.duck:
            L.append(f"{ach}asplit=2[voice][sc]")
            L.append("[mus][sc]sidechaincompress=threshold=0.03:ratio=10:attack=15:release=400[duck]")
            L.append("[voice][duck]amix=inputs=2:duration=first:normalize=0[amx]")
        else:
            L.append(f"{ach}[mus]amix=inputs=2:duration=first:normalize=0[amx]")
        ach = "[amx]"
    sfx = ctx.get("sfx_events") or []
    if sfx:
        vol = CFG["audio"].get("sfx_volume", 0.35)
        labels = []
        for k, (t, idx) in enumerate(sfx):
            ms = int(t * 1000)
            L.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"adelay={ms}|{ms},volume={vol}[sx{k}]")
            labels.append(f"[sx{k}]")
        L.append(f"{ach}{''.join(labels)}amix=inputs={len(labels) + 1}:duration=first:normalize=0[asfx]")
        ach = "[asfx]"
    I, TP = A["loudness_lufs"], A["true_peak"]
    if not opts.normalize:
        L.append(f"{ach}anull[aout]")
    elif loudnorm is None:  # measurement pass (or single pass fallback)
        L.append(f"{ach}loudnorm=I={I}:TP={TP}:LRA=11:print_format=json,aresample=48000[aout]")
    else:
        m = loudnorm
        L.append(f"{ach}loudnorm=I={I}:TP={TP}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
                 f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
                 f":offset={m['target_offset']}:linear=true,aresample=48000[aout]")
    return ";\n".join(L)


def load_fx(path) -> dict:
    if not path:
        return {}
    p = Path(path)
    if not p.is_file():
        sys.exit(f"ERROR: fx file not found: {path}")
    return load_json(p)


def render_core(video: Path, segs: list, out_path: Path, opts, tag: str = "main", fx: dict | None = None) -> dict:
    info = probe(video)
    wd = workdir(video)
    apply_style(opts, info)
    W, H = output_size(info, opts.format)
    segs = [(max(0.0, s), min(info["duration"], e)) for s, e in segs if e - s > 0.05]
    if not segs:
        sys.exit("ERROR: no segments to render")
    total = sum(e - s for s, e in segs)
    fx = fx or {}

    # ---- effects timeline (fx.json uses ORIGINAL video times)
    fx_events, sfx_times = [], []
    hook = fx.get("hook")
    if hook and hook.get("text"):
        d = float(hook.get("duration", 3.0))
        fx_events.append({"kind": "hook", "start": 0.0, "end": min(total, d), "text": hook["text"]})
        sfx_times.append((0.05, "whoosh"))
    for c in fx.get("callouts", []):
        t = remap_time(float(c["at"]), segs)
        if t is None or t >= total - 0.3:
            continue
        fx_events.append({"kind": "callout", "start": t, "end": min(total, t + float(c.get("duration", 2.5))),
                          "text": c["text"]})
        sfx_times.append((t, "pop"))
    zooms = []
    for z in fx.get("zooms", []):
        zs, ze = float(z["start"]), float(z["end"])
        zooms.append((zs, ze, float(z.get("scale", 1.25))))
        t = remap_time(zs, segs)
        if t is not None and t < total - 0.3:
            sfx_times.append((t, "whoosh"))
    punch = CFG.get("brand", {}).get("punch_zoom", 1.1) if getattr(opts, "punch_zoom", False) else None
    pieces = video_pieces(segs, zooms, punch)

    # ---- captions
    ass_name, srt_out, cues, lang = None, None, [], opts.caption_lang or "default"
    tr_path = wd / "transcript.json"
    if opts.captions != "none":
        if not tr_path.exists():
            print("note: no transcript - captions skipped (run transcribe first)")
        else:
            tr = load_json(tr_path)
            lang = opts.caption_lang or tr.get("language", "default")
            words = remap_words(tr, segs)
            mw = CFG["captions"]["max_words_vertical" if H > W else "max_words_landscape"]
            if opts.words_per_caption:
                mw = opts.words_per_caption
            cues = group_cues(words, mw, CFG["captions"]["max_duration"])
            srt_out = out_path.with_suffix(".srt")
            write_srt(cues, srt_out)
            if opts.captions != "burn":
                cues = []
    if cues or fx_events:
        ass_name = f"captions_{tag}.ass"
        write_ass(cues, wd / ass_name, W, H, lang, opts.caption_style or CFG["captions"]["style"], fx_events,
                  margin=getattr(opts, "caption_margin", None))

    # ---- inputs
    inputs = ["-i", video]
    music_idx = None
    if opts.music:
        mp = Path(opts.music)
        if not mp.is_file():
            mp = ASSETS / "music" / opts.music
        if not mp.is_file():
            sys.exit(f"ERROR: music not found: {opts.music}")
        inputs += ["-stream_loop", "-1", "-i", mp.resolve()]
        music_idx = 1
    sfx_events = []
    if getattr(opts, "sfx", False) and sfx_times:
        files = ensure_sfx()
        idx_of = {}
        for name in sorted({n for _, n in sfx_times}):
            idx_of[name] = len(inputs) // 2
            inputs += ["-i", files[name]]
        sfx_events = [(t, idx_of[n]) for t, n in sorted(sfx_times)]

    ctx = {"opts": opts, "info": info, "segs": segs, "pieces": pieces, "W": W, "H": H,
           "music_idx": music_idx, "sfx_events": sfx_events, "ass_name": ass_name}

    loud = None
    if opts.normalize:
        gf = wd / f"graph_{tag}_measure.txt"
        gf.write_text(build_graph(ctx, audio_only=True), encoding="utf-8")
        r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", *map(str, inputs), "-/filter_complex", str(gf),
                            "-map", "[aout]", "-f", "null", "-"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=wd)
        js = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
        if r.returncode == 0 and js:
            loud = json.loads(js[-1])
            if loud["input_i"] in ("-inf", "inf"):
                loud = None
        if loud is None:
            print("note: loudness measurement failed - using single-pass loudnorm")

    g = build_graph(ctx, loudnorm=loud)
    if opts.normalize and loud is None:
        g = g.replace(":print_format=json", "")
    gf = wd / f"graph_{tag}.txt"
    gf.write_text(g, encoding="utf-8")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    extras = [k for k in ("enhance", "punch_zoom", "progress_bar", "sfx") if getattr(opts, k, False)]
    print(f"rendering {out_path.name}: {len(segs)} segments ({len(pieces)} pieces), {fmt_t(total)}, {W}x{H}"
          f"{' preview' if opts.preview else ''} | fx: {len(fx_events)} titles, {len(zooms)} zooms"
          f"{' | ' + ', '.join(extras) if extras else ''} ...")
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *inputs, "-/filter_complex", gf,
         "-map", "[vout]", "-map", "[aout]", *encoder_args(opts.preview), "-t", f"{total:.3f}", out_path], cwd=wd)
    return {"output": str(out_path), "duration": round(total, 2), "size": f"{W}x{H}",
            "seconds": round(time.time() - t0, 1), "srt": str(srt_out) if srt_out else None}


def concat_files(files: list, out_path: Path, W: int, H: int, fps: float, preview=False, blur_fill=False):
    inputs, L = [], []
    for i, f in enumerate(files):
        inputs += ["-i", f]
        info = probe(Path(f))
        same = abs(info.get("width", W) / max(1, info.get("height", H)) - W / H) < 0.02
        if blur_fill and not same:  # other aspect ratio: fit on a blurred copy of itself
            L.append(f"[{i}:v:0]split=2[b{i}][f{i}]")
            L.append(f"[b{i}]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:3[bb{i}]")
            L.append(f"[f{i}]scale={W}:{H}:force_original_aspect_ratio=decrease[ff{i}]")
            L.append(f"[bb{i}][ff{i}]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps},format=yuv420p[v{i}]")
        else:
            L.append(f"[{i}:v:0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                     f"setsar=1,fps={fps},format=yuv420p[v{i}]")
        if info["has_audio"]:
            L.append(f"[{i}:a:0]aformat=sample_rates=48000:channel_layouts=stereo[a{i}]")
        else:
            L.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={info['duration']:.3f}[a{i}]")
    n = len(files)
    L.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[vout][aout]")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    gf = out_path.with_suffix(".graph.txt")
    gf.write_text(";\n".join(L), encoding="utf-8")
    run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *inputs, "-/filter_complex", gf,
         "-map", "[vout]", "-map", "[aout]", *encoder_args(preview), out_path])
    gf.unlink(missing_ok=True)


def find_asset(name: str | None, sub: str) -> Path | None:
    if not name:
        return None
    for cand in (Path(name), ASSETS / sub / name):
        if cand.is_file():
            return cand.resolve()
    sys.exit(f"ERROR: {sub} file not found: {name}")


def cmd_render(args):
    video = resolve_video(args.video)
    wd = workdir(video)
    edl_path = Path(args.edl) if args.edl else wd / "edl.json"
    if edl_path.exists() and not args.no_edl:
        segs = [(s["start"], s["end"]) for s in load_json(edl_path)["segments"]]
    else:
        segs = [(0.0, probe(video)["duration"])]
        print("note: no edl - rendering the full video")
    fx_path = args.fx or (wd / "fx.json" if (wd / "fx.json").exists() and not args.no_fx else None)
    fx = load_fx(fx_path)
    if fx_path:
        print(f"effects: {fx_path}")
    suffix = "_preview" if args.preview else (args.suffix or "_edited")
    out = Path(args.out).resolve() if args.out else out_dir(video) / f"{vname(video)}{suffix}.mp4"
    intro, outro = find_asset(args.intro, "intro"), find_asset(args.outro, "outro")
    if intro or outro:
        main_out = wd / "main_tmp.mp4"
        res = render_core(video, segs, main_out, args, fx=fx)
        info = probe(main_out)
        files = [str(p) for p in (intro, main_out, outro) if p]
        print("joining intro/outro ...")
        concat_files(files, out, info["width"], info["height"], min(60, round(probe(video)["fps"], 3)),
                     args.preview)
        if res.get("srt") and intro:  # shift captions by intro length
            shift_srt(Path(res["srt"]), out.with_suffix(".srt"), probe(intro)["duration"])
        elif res.get("srt"):
            shutil.move(res["srt"], out.with_suffix(".srt"))
        res["output"] = str(out)
        res["duration"] = round(probe(out)["duration"], 2)
        main_out.unlink(missing_ok=True)
    else:
        res = render_core(video, segs, out, args, fx=fx)
    src_d = probe(video)["duration"]
    print(json.dumps({**res, "original_duration": round(src_d, 2)}, indent=2, ensure_ascii=False))


def shift_srt(src: Path, dst: Path, sec: float):
    def sh(m):
        h, mi, s, ms = map(int, m.groups())
        t = h * 3600 + mi * 60 + s + ms / 1000 + sec
        return srt_time(t)
    txt = re.sub(r"(\d\d):(\d\d):(\d\d),(\d\d\d)", sh, src.read_text(encoding="utf-8"))
    dst.write_text(txt, encoding="utf-8")
    if src != dst:
        src.unlink(missing_ok=True)


def cmd_clips(args):
    """spec json: {"clips": [{"name": "hook", "ranges": [[12.0, 40.5]]}, ...]}"""
    video = resolve_video(args.video)
    spec = load_json(Path(args.spec))
    base_fx = load_fx(args.fx)
    results = []
    for c in spec["clips"]:
        fx = c.get("fx", base_fx)  # per-clip fx (original video times) or shared
        ranges = c.get("ranges") or [[c["start"], c["end"]]]
        name = re.sub(r"[^\w\-]+", "_", c.get("name", f"clip{len(results) + 1}"))
        out = out_dir(video) / f"{vname(video)}_{name}.mp4"
        results.append(render_core(video, [tuple(r) for r in ranges], out, args, tag=name, fx=fx))
    print(json.dumps(results, indent=2, ensure_ascii=False))


def cmd_merge(args):
    files = [str(resolve_video(v)) for v in args.videos]
    info = probe(Path(files[0]))
    W, H = output_size(info, args.format or "keep")
    out = WORK / "merged" / f"{args.name}.mp4"
    concat_files(files, out, W, H, min(60, round(info["fps"], 3)))
    print(f"merged -> {out}\n(use '{args.name}.mp4' as the video name for the next steps)")


# ----------------------------------------------------------------- doctor
def cmd_doctor(args):
    print("ffmpeg :", FFMPEG)
    print("ffprobe:", FFPROBE)
    print("python :", sys.version.split()[0], sys.executable)
    print("nvenc  :", "yes" if nvenc_works() else "no (libx264 fallback)")
    try:
        _add_cuda_dlls()
        import ctranslate2
        import faster_whisper
        print("faster-whisper:", faster_whisper.__version__, "| ctranslate2:", ctranslate2.__version__,
              "| CUDA devices:", ctranslate2.get_cuda_device_count())
    except Exception as e:  # noqa: BLE001
        print("faster-whisper: NOT OK", e)
    fonts = sorted(p.name for p in FONTS.iterdir() if p.suffix in (".ttf", ".otf", ".woff2"))
    print("fonts  :", fonts or "none in assets/fonts")
    lemo = ROOT / "vendor" / "lemo-opuscar" / "styles"
    n = len([d for d in lemo.iterdir() if (d / "STYLE.md").exists() and not d.name.startswith("_")]) if lemo.exists() else 0
    print("styles :", f"Lemo-Opuscar library, {n} styles" if n else "Lemo-Opuscar library missing (git submodule update --init)")


# ------------------------------------------------------------------- main
def add_render_opts(p):
    p.add_argument("--format", default="keep", choices=["keep", *FORMATS.keys()])
    p.add_argument("--fit", default="crop", choices=["crop", "blur"],
                   help="crop = fill frame, blur = whole picture on blurred background")
    p.add_argument("--crop-x", type=float, default=0.5, help="0=left 0.5=center 1=right")
    p.add_argument("--crop-y", type=float, default=0.5, help="0=top 0.5=center 1=bottom")
    p.add_argument("--captions", default="srt", choices=["burn", "srt", "none"])
    p.add_argument("--style", default="basic", choices=["basic", "engaging"],
                   help="engaging = upscale+enhance, pop captions, jump-cut zooms, progress bar, sfx")
    p.add_argument("--fx", help="effects json (hook, callouts, zooms); default work/<name>/fx.json")
    p.add_argument("--no-fx", action="store_true", help="ignore work/<name>/fx.json")
    p.add_argument("--enhance", action="store_true", help="denoise + sharpen + color boost")
    p.add_argument("--punch-zoom", action="store_true", help="alternate zoom on jump cuts")
    p.add_argument("--progress-bar", action="store_true")
    p.add_argument("--sfx", action="store_true", help="pop/whoosh on titles and zooms")
    p.add_argument("--caption-style", choices=["classic", "box", "pop"])
    p.add_argument("--caption-lang", help="ur / hi / en - picks caption font")
    p.add_argument("--caption-margin", type=float, help="caption distance from bottom as fraction of height (e.g. 0.08 low, 0.26 default reels, 0.45 middle)")
    p.add_argument("--words-per-caption", type=int)
    p.add_argument("--no-clean", dest="clean_audio", action="store_false", help="skip denoise/highpass")
    p.add_argument("--no-normalize", dest="normalize", action="store_false", help="skip loudness normalization")
    p.add_argument("--music", help="file in assets/music or a path")
    p.add_argument("--music-volume", type=float)
    p.add_argument("--no-duck", dest="duck", action="store_false")
    p.add_argument("--preview", action="store_true", help="fast low-res draft")


START_HERE = """AI Video Editor - you normally do not type these commands: ask your AI agent in plain words.

  1. "new project my-video"      -> put your clips in raw/my-video/
  2. "edit my-video"             -> a page opens in your browser: pick Edit or Animated film, a style,
                                    then colour / light / background / voice (previews of your own video)
  3. check the snapshots and the browser preview, ask for changes, say OK
  4. your video: output/my-video/my-video_final.mp4 (+ .srt)

Health check: ve.py doctor     All commands: ve.py -h     The playbook for agents: AGENTS.md
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    sub.add_parser("list").set_defaults(fn=cmd_list)

    p = sub.add_parser("probe"); p.add_argument("video"); p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("new", help="create a project folder raw/<name>/ for one video's clips")
    p.add_argument("name"); p.set_defaults(fn=cmd_new)
    p = sub.add_parser("prepare", help="merge a project's clips into work/<name>/source.mp4")
    p.add_argument("name"); p.add_argument("--force", action="store_true"); p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("fix", help="correct transcript errors (re-times words automatically)")
    p.add_argument("video")
    p.add_argument("--seg", action="append", help='N=corrected full text of segment N (index from transcript.txt)')
    p.add_argument("--replace", action="append", help="old=>new  (every occurrence)")
    p.add_argument("--drop", nargs="+", help="segment indexes to delete (hallucinations)")
    p.set_defaults(fn=cmd_fix)

    p = sub.add_parser("frames"); p.add_argument("video")
    p.add_argument("--count", type=int, default=6); p.add_argument("--times", help="comma separated seconds")
    p.set_defaults(fn=cmd_frames)

    p = sub.add_parser("transcribe"); p.add_argument("video")
    p.add_argument("--lang", help="ur, hi, en, auto"); p.add_argument("--model")
    p.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"])
    p.add_argument("--prompt", help="initial prompt: names / terms to spell correctly")
    p.add_argument("--no-recheck", action="store_true", help="skip second pass over long gaps")
    p.set_defaults(fn=cmd_transcribe)

    p = sub.add_parser("silences"); p.add_argument("video")
    p.add_argument("--noise", type=float); p.add_argument("--min", type=float)
    p.set_defaults(fn=cmd_silences)

    p = sub.add_parser("plan"); p.add_argument("video")
    p.add_argument("--gap", type=float, help="max pause (s) kept inside speech")
    p.add_argument("--soft-fillers", action="store_true", help="also cut matlab/yaani/acha...")
    p.add_argument("--silence-only", action="store_true", help="ignore transcript")
    p.add_argument("--keep-all", action="store_true", help="no cuts")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("cut"); p.add_argument("video")
    p.add_argument("--remove", action="append", help="A-B seconds, repeatable")
    p.add_argument("--drop", nargs="+", help="segment indexes from edl.txt")
    p.add_argument("--add", action="append", help="A-B seconds to restore")
    p.add_argument("--trim-start", type=float); p.add_argument("--trim-end", type=float)
    p.set_defaults(fn=cmd_cut)

    p = sub.add_parser("render"); p.add_argument("video"); add_render_opts(p)
    p.add_argument("--edl"); p.add_argument("--no-edl", action="store_true")
    p.add_argument("--out"); p.add_argument("--suffix")
    p.add_argument("--intro"); p.add_argument("--outro")
    p.set_defaults(fn=cmd_render)

    p = sub.add_parser("clips"); p.add_argument("video"); p.add_argument("--spec", required=True)
    add_render_opts(p); p.set_defaults(fn=cmd_clips)

    p = sub.add_parser("merge"); p.add_argument("videos", nargs="+"); p.add_argument("--name", required=True)
    p.add_argument("--format", choices=["keep", *FORMATS.keys()])
    p.set_defaults(fn=cmd_merge)

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import stock  # noqa: E402  (b-roll download + progress)
    stock.add_parsers(sub)
    import hyper  # noqa: E402  (HyperFrames engine + clean)
    hyper.add_parsers(sub)
    import stylepicker  # noqa: E402  (browser style picker)
    stylepicker.add_parsers(sub)
    import film  # noqa: E402  (animated-film mode)
    film.add_parsers(sub)
    import look  # noqa: E402  (colour grade, DSLR light, backgrounds, studio voice)
    look.add_parsers(sub)
    import studio  # noqa: E402  (browser studio: every step, editable by the user)
    studio.add_parsers(sub)
    import parts  # noqa: E402  (split long videos into Reels/Shorts parts)
    parts.add_parsers(sub)
    import lemokit  # noqa: E402  (Lemo-Opuscar looks as edit kits)
    lemokit.add_parsers(sub)
    import matte  # noqa: E402  (person matte on the GPU for background blur / replace)
    matte.add_parsers(sub)

    args = ap.parse_args()
    if not getattr(args, "fn", None):
        print(START_HERE)
        return
    _check_stop(args)
    args.fn(args)


HEAVY = {"transcribe", "render", "clips", "hyper", "film-prep", "film-render", "matte", "styles", "looks", "voice"}


def _check_stop(args):
    """The user clicked Stop in the Studio: heavy work on that project (or one of its parts) does not start."""
    v = getattr(args, "video", None) or getattr(args, "project", None)
    if args.cmd not in HEAVY or not v:
        return
    name = Path(str(v)).name if (RAW / str(v)).is_dir() or (WORK / str(v)).is_dir() else None
    if not name:
        return
    import parts, studio  # noqa: E401
    pi = parts.part_info(name)
    project = pi["parent"] if pi else name
    if studio.stopped(project):
        sys.exit(f"STOPPED: the user clicked Stop in the Studio for '{project}'. Do not start work on it. Wait for "
                 f"Continue (event resume) or a request; if the user says in chat to go on, run  studio {project} --resume")


if __name__ == "__main__":
    main()
