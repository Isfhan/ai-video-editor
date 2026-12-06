"""Look & sound: colour grade, DSLR-style lighting, background swap/blur and studio voice for "Edit my video".

Everything is plain FFmpeg (plus the HyperFrames person cutout for backgrounds), runs locally and is previewed on the
user's own footage before anything is rendered:

    ve.py looks <project> [--at 12.5]     preview images of every grade / light / background on one frame of the video
                                           -> work/<project>/looks/*.jpg + looks/sheet.jpg (the style picker shows them)
    ve.py voice <project> [--at 30 --dur 12] [--voice studio]
                                           before/after voice sample -> work/<project>/looks/voice_before.m4a / voice_after.m4a

fx.json (or the picker's choice in style_choice.json, used when fx.json has none):
    "look": {"grade": "natural", "light": true, "background": "none"}
      grade      natural (default) | warm | cool | cinematic | bright | moody | vivid | none
      light      true (default): DSLR look - soft lens falloff, lifted face tones, smooth skin | "strong" | false
      background none (default) | blur (DSLR bokeh) | dim | studio | color:#hex | image:<path>
                 (needs a person matte of the whole video: about 1.5 s per second of video on an NVIDIA GPU
                 with tools/matte.py, 7-15 s on a CPU; cached)
    "voice": "studio" (default) | "clean" (lighter) | "off"
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import ve

# ---------------------------------------------------------------------------------------------- colour grades
GRADES = {  # name: (label, what it does, ffmpeg filter)
    "natural": ("Natural", "Clean pro look: balanced contrast, true skin, a little pop",
                "eq=contrast=1.06:saturation=1.10:gamma=1.02,curves=master='0/0.02 0.25/0.23 0.75/0.78 1/0.98'"),
    "warm": ("Warm", "Golden-hour warmth: friendly, soft, flattering skin",
             "eq=contrast=1.05:saturation=1.12:gamma=1.03,colorbalance=rs=.04:gs=.01:bs=-.05:rm=.05:gm=.01:bm=-.05:rh=.04:bh=-.04"),
    "cool": ("Cool / Tech", "Clean blue-grey tint: tech, coding, modern",
             "eq=contrast=1.07:saturation=1.02,colorbalance=rs=-.04:bs=.06:rm=-.02:bm=.03:rh=.02:bh=-.01"),
    "cinematic": ("Cinematic", "Teal shadows, warm skin, deep contrast - the movie look",
                  "eq=contrast=1.10:saturation=1.05,curves=master='0/0.03 0.3/0.25 0.7/0.75 1/0.97',"
                  "colorbalance=rs=-.06:gs=-.01:bs=.07:rm=.04:bm=-.03:rh=.05:gh=.01:bh=-.05"),
    "bright": ("Bright & Airy", "Lifted, clean and light: lifestyle, beauty, vlogs",
               "eq=contrast=0.98:brightness=0.03:saturation=1.08:gamma=1.08,curves=master='0/0.05 0.5/0.56 1/1'"),
    "moody": ("Moody", "Darker, rich and dramatic: stories, serious talks",
              "eq=contrast=1.14:saturation=0.90:gamma=0.94,curves=master='0/0 0.35/0.27 0.75/0.74 1/0.95',colorbalance=bs=.04:bm=.02"),
    "vivid": ("Vivid", "Punchy colour for energetic short videos",
              "eq=contrast=1.10:saturation=1.30:gamma=1.01,unsharp=5:5:0.4"),
    "none": ("No grade", "Keep the camera's colours", ""),
}
BACKGROUNDS = {  # name: (label, what it does)
    "none": ("Keep background", "The real room stays as it is"),
    "blur": ("DSLR blur", "Background blurred like a big-sensor camera (bokeh)"),
    "dim": ("Spotlight", "Background darker, you stay bright"),
    "studio": ("Studio", "Soft grey studio backdrop with a light behind you"),
}


def light_filter(strong=False) -> str:
    """DSLR-ish lighting: a soft centred lens falloff (vignette), a key-light lift on the mid tones (faces) with the
    shadows kept deep, and gentle skin smoothing. (FFmpeg's vignette clips to black when moved off-centre.)"""
    ang = "PI/5" if strong else "PI/6.5"
    return (f"vignette=angle={ang}:mode=forward,"
            "curves=master='0/0 0.18/0.16 0.5/0.55 0.82/0.86 1/1',smartblur=lr=1.2:ls=-0.25:lt=-3.5")


def video_filter(look: dict | None) -> str:
    """The grade + light chain for render_core (empty when the look is off)."""
    look = look or {}
    parts = []
    g = GRADES.get(look.get("grade", "natural"), GRADES["natural"])[2]
    if g:
        parts.append(g)
    if look.get("light", True):
        parts.append(light_filter(look.get("light") == "strong"))
    return ",".join(parts)


# ---------------------------------------------------------------------------------------------- studio voice
def voice_filter(kind: str | None = None) -> str:
    """Speech cleanup chain (FFmpeg built-ins). studio: strong noise removal + broadcast EQ + compression.
    An RNNoise model in assets/models/*.rnnn (optional) is used first when present."""
    A = ve.CFG["audio"]
    kind = kind or A.get("voice", "studio")
    if kind == "off":
        return ""
    hp = A.get("highpass_hz", 80)
    if kind == "clean":
        return f"highpass=f={hp},afftdn=nf={A.get('denoise_nf', -25)}:tn=1"
    chain = []
    models = sorted((ve.ASSETS / "models").glob("*.rnnn")) if (ve.ASSETS / "models").exists() else []
    if models:
        m = Path(models[0]).resolve().as_posix().replace(":", "\\:")   # absolute, ':' escaped for the filtergraph
        chain.append(f"arnndn=m='{m}':mix=0.85")
    chain += [
        f"highpass=f={hp}:poles=2", "lowpass=f=15500",
        "afftdn=nr=30:nf=-40:tn=1",                          # adaptive broadband noise (fans, AC, hiss, traffic)
        "agate=threshold=0.028:ratio=3:attack=5:release=260:range=0.1",   # noise between words down ~20 dB
        "equalizer=f=250:t=q:w=1.1:g=-2.5",                  # less mud / boxy room
        "equalizer=f=3200:t=q:w=1.0:g=2.5",                  # presence: words cut through
        "treble=g=2.5:f=9000",                               # air / crispness
        "deesser=i=0.35:m=0.5:f=0.5",
        "acompressor=threshold=-21dB:ratio=3.2:attack=8:release=140:makeup=2.5:knee=4",
        "alimiter=limit=0.95:level=disabled",
    ]
    return ",".join(chain)


# ---------------------------------------------------------------------------------------------- backgrounds
def _npx_hf(args, cwd):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import hyper  # noqa: E402
    return hyper.npx_hf(args, cwd)


def _bg_source(kind: str, w: int, h: int) -> tuple[list, str]:
    """Extra ffmpeg input + filter that make the replacement background as [bg] (input 0 is the original)."""
    if kind == "blur":
        return [], f"[0:v]scale={w // 4}:{h // 4},boxblur=10:2,scale={w}:{h},eq=saturation=1.08:brightness=-0.02,format=yuv420p[bg]"
    if kind == "dim":
        return [], "[0:v]boxblur=6:1,eq=brightness=-0.30:saturation=0.6,vignette=angle=PI/4,format=yuv420p[bg]"
    if kind == "studio":
        return (["-f", "lavfi", "-i", f"color=c=0x6a6f7a:s={w}x{h}:r=30"],
                f"[1:v]vignette=angle=PI/2.4:x0=w*0.5:y0=h*0.36,noise=alls=3:allf=t,format=yuv420p[bg]")
    if kind.startswith("color:"):
        c = kind.split(":", 1)[1].lstrip("#")
        return ["-f", "lavfi", "-i", f"color=c=0x{c}:s={w}x{h}:r=30"], "[1:v]format=yuv420p[bg]"
    if kind.startswith("image:"):
        p = Path(kind.split(":", 1)[1])
        p = p if p.is_absolute() else ve.ROOT / p
        if not p.is_file():
            sys.exit(f"ERROR: background image not found: {p}")
        return (["-loop", "1", "-i", str(p)],
                f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=2:1,format=yuv420p[bg]")
    sys.exit(f"ERROR: unknown background '{kind}' - use none, blur, dim, studio, color:#hex or image:<path>")


def composite_background(src: Path, cutout: Path, kind: str, out: Path, still=False):
    """Person (alpha cutout) over a new background. Works for a video (src mp4 + webm) or one frame (jpg + png)."""
    w, h = _img_size(src)
    extra, bgf = _bg_source(kind, w, h)
    cut_in = ["-i", str(cutout)] if still else ["-c:v", "libvpx-vp9", "-i", str(cutout)]
    ci = 2 if extra else 1
    fc = f"{bgf};[{ci}:v]scale={w}:{h},format=yuva420p[fg];[bg][fg]overlay=0:0:shortest=1,format=yuv420p[v]" if not still else f"{bgf};[{ci}:v]scale={w}:{h},format=yuva420p[fg];[bg][fg]overlay=0:0:shortest=1,format=yuvj420p[v]"
    cmd = [ve.FFMPEG, "-y", "-v", "error", "-i", str(src), *extra, *cut_in, "-filter_complex", fc, "-map", "[v]"]
    if still:
        cmd += ["-frames:v", "1", "-q:v", "3", str(out)]
    else:
        cmd += ["-map", "0:a?", "-c:a", "copy", "-c:v", "libx264", "-preset", "medium", "-crf", "17", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("ERROR: background composite failed:\n" + r.stderr[-1500:])


def _img_size(p: Path):
    r = subprocess.run([ve.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    w, h = r.stdout.strip().split(",")[:2]
    return int(w), int(h)


def composite_mask(src: Path, mask: Path, kind: str, out: Path):
    """Person over a new background, using a grey mask video (matte.py, 320x320) upscaled here with Lanczos."""
    w, h = _img_size(src)
    extra, bgf = _bg_source(kind, w, h)
    mi = 2 if extra else 1
    fc = (f"{bgf};[{mi}:v]scale={w}:{h}:flags=lanczos,format=gray[m];[{mi + 1}:v]format=yuva420p[p];"
          f"[p][m]alphamerge[fg];[bg][fg]overlay=0:0:shortest=1,format=yuv420p[v]")
    enc = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "16", "-b:v", "0"] if ve.nvenc_works()
           else ["-c:v", "libx264", "-preset", "medium", "-crf", "17"])
    cmd = [ve.FFMPEG, "-y", "-v", "error", "-i", str(src), *extra, "-i", str(mask), "-i", str(src),
           "-filter_complex", fc, "-map", "[v]", "-map", "0:a?", "-c:a", "copy", *enc, str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("ERROR: background composite failed:\n" + r.stderr[-1500:])


def apply_background(base: Path, kind: str, wd: Path) -> Path:
    """Replace/blur the background of the whole (cut) base video. The person matte is cached per base video:
    on the GPU with matte.py when possible (minutes), otherwise HyperFrames remove-background on the CPU."""
    if not kind or kind == "none":
        return base
    import matte
    if matte.available():
        mask, stamp = wd / "base_person_mask.mkv", wd / "base_person_mask.stamp"
        key = f"{base.stat().st_size}:{base.stat().st_mtime_ns}"
        if not (mask.exists() and stamp.exists() and stamp.read_text() == key):
            print(f"finding the person in every frame for the '{kind}' background (cached) ...", flush=True)
            matte.mask_video(base, mask)
            stamp.write_text(key)
        out = wd / "base_bg.mp4"
        composite_mask(base, mask, kind, out)
        shutil.move(str(out), str(base))
        return base
    hf = wd / "hf"
    hf.mkdir(parents=True, exist_ok=True)
    cut = wd / "base_person.webm"
    stamp = wd / "base_person.stamp"
    key = f"{base.stat().st_size}:{base.stat().st_mtime_ns}"
    if not (cut.exists() and stamp.exists() and stamp.read_text() == key):
        d = ve.probe(base)["duration"]
        print(f"cutting the person out of the whole video for the '{kind}' background "
              f"(about {int(d * 12 / 60) + 1} min on a CPU, cached) ...", flush=True)
        r = _npx_hf(["remove-background", base, "-o", cut, "--quality", "best"], hf)
        if r.returncode != 0 or not cut.exists():
            print((r.stdout + r.stderr)[-800:])
            sys.exit("ERROR: remove-background failed")
        stamp.write_text(key)
    out = wd / "base_bg.mp4"
    composite_background(base, cut, kind, out)
    shutil.move(str(out), str(base))   # the new background becomes the base video (stamp is rewritten by the caller)
    return base


# ---------------------------------------------------------------------------------------------- previews
def _frame(video: Path, t: float, out: Path, vf: str = ""):
    chain = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
    chain += (("," + vf) if vf else "") + ",format=yuvj420p"
    r = subprocess.run([ve.FFMPEG, "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", chain, "-q:v", "3", str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("ERROR: preview frame failed:\n" + r.stderr[-800:])


def build_previews(project: str, at: float | None = None, backgrounds: bool = True) -> Path:
    video = ve.WORK / project / "source.mp4" if (ve.RAW / project).is_dir() else ve.resolve_video(project)
    if not video.exists():
        ve.prepare_project(project)
    wd = ve.workdir(video)
    d = wd / "looks"
    d.mkdir(parents=True, exist_ok=True)
    dur = ve.probe(video)["duration"]
    t = at if at is not None else min(dur * 0.3, 20.0)
    raw = d / "_frame.jpg"
    _frame(video, t, raw)
    _frame(video, t, d / "original.jpg")
    for g in GRADES:
        _frame(video, t, d / f"grade_{g}.jpg", video_filter({"grade": g, "light": True}))
    _frame(video, t, d / "light_off.jpg", video_filter({"grade": "natural", "light": False}))
    if backgrounds:
        png = d / "_person.png"
        r = _npx_hf(["remove-background", raw, "-o", png], wd)
        if r.returncode == 0 and png.exists():
            for b in ("blur", "dim", "studio"):
                composite_background(raw, png, b, d / f"bg_{b}.jpg", still=True)
                _frame(d / f"bg_{b}.jpg", 0, d / f"bg_{b}.jpg", video_filter({"grade": "natural"}))
        else:
            print("note: background previews skipped (remove-background failed)")
    # contact sheet
    tiles = ["original.jpg"] + [f"grade_{g}.jpg" for g in GRADES if g != "none"] + \
            [f"bg_{b}.jpg" for b in ("blur", "dim", "studio") if (d / f"bg_{b}.jpg").exists()]
    ins, lab = [], []
    for i, f in enumerate(tiles):
        ins += ["-i", str(d / f)]
        name = f.replace(".jpg", "").replace("grade_", "").replace("bg_", "bg ")
        lab.append(f"[{i}:v]scale=360:640,drawtext=text='{name}':x=14:y=14:fontsize=30:fontcolor=white:"
                   f"box=1:boxcolor=black@0.55:boxborderw=8[t{i}]")
    cols = 6
    rows = (len(tiles) + cols - 1) // cols
    layout = "|".join(f"{(i % cols) * 360}_{(i // cols) * 640}" for i in range(len(tiles)))
    fc = ";".join(lab) + ";" + "".join(f"[t{i}]" for i in range(len(tiles))) + \
        f"xstack=inputs={len(tiles)}:layout={layout}:fill=black[v]"
    r = subprocess.run([ve.FFMPEG, "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[v]", "-frames:v", "1",
                        "-q:v", "3", str(d / "sheet.jpg")], capture_output=True, text=True)
    if r.returncode != 0:
        print("note: sheet failed: " + r.stderr[-400:])
    for f in (raw, d / "_person.png"):
        f.unlink(missing_ok=True)
    print(f"look previews: {d}  (sheet: {d / 'sheet.jpg'}; {rows} rows)")
    return d


def cmd_looks(args):
    build_previews(ve.safe_name(args.project), args.at, not args.no_backgrounds)


def cmd_voice(args):
    project = ve.safe_name(args.project)
    video = ve.WORK / project / "source.mp4" if (ve.RAW / project).is_dir() else ve.resolve_video(project)
    if not video.exists():
        ve.prepare_project(project)
    d = ve.workdir(video) / "looks"
    d.mkdir(parents=True, exist_ok=True)
    dur = ve.probe(video)["duration"]
    at = args.at if args.at is not None else min(max(0.0, dur * 0.3), max(0.0, dur - args.dur))
    A = ve.CFG["audio"]
    norm = f"loudnorm=I={A['loudness_lufs']}:TP={A['true_peak']}:LRA=11"
    for name, f in (("before", norm), ("after", ",".join(x for x in (voice_filter(args.voice), norm) if x))):
        out = d / f"voice_{name}.m4a"
        r = subprocess.run([ve.FFMPEG, "-y", "-v", "error", "-ss", f"{at:.2f}", "-t", f"{args.dur}", "-i", str(video),
                            "-vn", "-af", f + ",aresample=48000", "-c:a", "aac", "-b:a", "192k", str(out)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit("ERROR: voice sample failed:\n" + r.stderr[-800:])
        print(f"{name}: {out}")
    print("listen to both (same loudness) and pick: --voice studio | clean | off")


def add_parsers(sub):
    p = sub.add_parser("looks", help="preview every colour grade / light / background on a frame of the video")
    p.add_argument("project")
    p.add_argument("--at", type=float, help="second of the source to use (default: ~30%% in)")
    p.add_argument("--no-backgrounds", action="store_true", help="skip the background previews (no cutout)")
    p.set_defaults(fn=cmd_looks)
    p = sub.add_parser("voice", help="before/after sample of the studio voice cleanup")
    p.add_argument("project")
    p.add_argument("--at", type=float)
    p.add_argument("--dur", type=float, default=12.0)
    p.add_argument("--voice", choices=["studio", "clean", "off"], default=None)
    p.set_defaults(fn=cmd_voice)
