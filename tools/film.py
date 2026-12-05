"""Animated-film mode: keep only the voice (and subtitles) of a cut video and re-tell it as an animated film
in a Lemo-Opuscar look, rendered frame by frame from a canvas page (the library's page contract).

    ve.py film-prep <project> [--size 1080x1920]      voice + word timings + a starter page in work/<project>/film/
    ve.py film-render <project> --stills 1.5,9,20     render still frames + a contact sheet (look before rendering)
    ve.py film-render <project> [--fps 24]            render the film, add the voice (-14 LUFS) -> work/<project>/film/preview.mp4
    ve.py film-render <project> --final               after the user's OK: copy to output/<project>/<project>_film.mp4 (+ .srt)

Run after `transcribe`, the transcript fixes and `cut` (the film follows the cut, edl.json). The agent writes the
film itself in work/<project>/film/film.js: shots timed to the words in words.json (EDITED seconds), drawn with the
chosen style's engine imported from /styles/<slug>/demo/*.js (served from vendor/lemo-opuscar; never modify the
library: copy a module next to film.js to change it). The page contract: window.render(t), window.DUR, window.READY.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import ve

LEMO = ve.ROOT / "vendor" / "lemo-opuscar"
FONTS = ve.ROOT / "assets" / "fonts"
RTL = {"ur", "ar", "fa", "ps", "sd"}


def _project(name: str) -> tuple[Path, Path]:
    wd = ve.WORK / ve.safe_name(name)
    if not (wd / "edl.json").exists() or not (wd / "transcript.json").exists():
        sys.exit(f"ERROR: {wd} needs transcript.json and edl.json first (transcribe, fix, plan/cut)")
    return wd, wd / "film"


def _edited_words(wd: Path) -> tuple[list, list, float, str]:
    edl = json.loads((wd / "edl.json").read_text(encoding="utf-8"))["segments"]
    tr = json.loads((wd / "transcript.json").read_text(encoding="utf-8"))

    def m(t):
        off = 0.0
        for s in edl:
            if s["start"] - 1e-3 <= t <= s["end"] + 1e-3:
                return off + min(max(t, s["start"]), s["end"]) - s["start"]
            off += s["end"] - s["start"]
        return None

    words = []
    for si, s in enumerate(tr["segments"]):
        for w in s.get("words", []):
            a = m(w["start"])
            if a is None:
                continue
            b = m(w["end"])
            b = b if b is not None and b > a else a + .25
            words.append({"w": w["word"].strip(), "s": round(a, 3), "e": round(b, 3), "seg": si})
    lines, cur = [], []
    for w in words:   # subtitle lines: <= 4 words, a new line at a segment change or a pause > 0.5 s
        if cur and (len(cur) >= 4 or w["seg"] != cur[-1]["seg"] or w["s"] - cur[-1]["e"] > .5):
            lines.append(cur)
            cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    subs = [{"t": " ".join(x["w"] for x in L), "s": L[0]["s"], "e": max(L[-1]["e"], L[0]["s"] + .6)} for L in lines]
    for i in range(len(subs) - 1):
        subs[i]["e"] = round(min(subs[i]["e"] + .25, subs[i + 1]["s"]), 3)
    i = len(subs) - 1
    while i > 0:      # a flash shorter than 0.5 s joins the line before
        if subs[i]["e"] - subs[i]["s"] < .5 and subs[i]["s"] - subs[i - 1]["e"] < .05:
            subs[i - 1]["t"] += " " + subs[i]["t"]
            subs[i - 1]["e"] = subs[i]["e"]
            subs.pop(i)
        i -= 1
    dur = round(sum(s["end"] - s["start"] for s in edl), 3)
    return words, subs, dur, tr.get("language", "en")


STARTER = r"""// Animated film for __NAME__ (__DUR__ s, __W__x__H__). Written by the agent for the chosen Lemo-Opuscar look.
// Import the look's engine from the library, e.g.:
//   import { cel, path, poly } from '/styles/cel-anime-80s/demo/cel.js';
// Shots are timed to words.json (EDITED seconds = the voice track). Subtitles sit low (centre y = SUB_Y).
const W = __W__, H = __H__, DUR = __DUR__, SUB_Y = __SUBY__, RTL = __RTL__;
const cv = document.getElementById('out'), g = cv.getContext('2d');
let WORDS = [], SUBS = [];

const SHOTS = [            // [start, end, draw(g, t, lt)]
  [0, DUR, (g, t, lt) => { g.fillStyle = '#20182c'; g.fillRect(0, 0, W, H); }],
];

function subtitles(t) {
  const s = SUBS.find(x => t >= x.s && t < x.e); if (!s) return;
  g.save(); g.font = `400 64px ${RTL ? '"Nast"' : '"Body"'}`; g.direction = RTL ? 'rtl' : 'ltr';
  g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round';
  g.strokeStyle = '#120a1e'; g.lineWidth = 12; g.strokeText(s.t, W / 2, SUB_Y);
  g.fillStyle = '#fff0a0'; g.fillText(s.t, W / 2, SUB_Y); g.restore();
}
window.render = t => {
  g.setTransform(1, 0, 0, 1, 0, 0);
  const sh = SHOTS.find(s => t >= s[0] && t < s[1]) || SHOTS[SHOTS.length - 1];
  g.save(); sh[2](g, t, t - sh[0]); g.restore();
  subtitles(t);
};
window.DUR = DUR;
const d = await (await fetch('words.json')).json(); WORDS = d.words; SUBS = d.subs;
await Promise.all(['400 64px "Nast"', '400 64px "Body"', '400 60px "Title"'].map(f => document.fonts.load(f, 'Aa')));
window.render(0); window.READY = true;
"""
PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>__NAME__ - animated film</title>
<style>
@font-face{font-family:"Nast";src:url(fonts/NotoNastaliqUrdu.ttf)}
@font-face{font-family:"Body";src:url(fonts/Inter.ttf)}
@font-face{font-family:"Title";src:url(fonts/Anton-Regular.woff2)}
html,body{margin:0;background:#000;overflow:hidden}canvas{position:absolute;left:0;top:0;display:block}
</style></head><body><canvas id="out" width="__W__" height="__H__"></canvas>
<script type="module" src="film.js"></script></body></html>
"""


def cmd_film_prep(args):
    wd, fd = _project(args.project)
    w, h = (int(x) for x in args.size.lower().split("x"))
    words, subs, dur, lang = _edited_words(wd)
    (fd / "fonts").mkdir(parents=True, exist_ok=True)
    for f in ("NotoNastaliqUrdu.ttf", "Inter.ttf", "Anton-Regular.woff2", "Poppins-Black.ttf"):
        if (FONTS / f).exists():
            shutil.copy2(FONTS / f, fd / "fonts" / f)
    (fd / "words.json").write_text(json.dumps({"lang": lang, "dur": dur, "words": words, "subs": subs}, ensure_ascii=False, indent=0), encoding="utf-8")
    # the voice of the cut: the kept parts of source.mp4 joined (same cut as the edit)
    edl = json.loads((wd / "edl.json").read_text(encoding="utf-8"))["segments"]
    parts = "".join(f"[0:a]atrim={s['start']:.3f}:{s['end']:.3f},asetpts=PTS-STARTPTS[a{i}];" for i, s in enumerate(edl))
    import look
    vf = look.voice_filter(getattr(args, "voice", None))   # studio voice cleanup (noise, EQ, compression)
    fc = parts + "".join(f"[a{i}]" for i in range(len(edl))) + f"concat=n={len(edl)}:v=0:a=1" + (f",{vf}" if vf else "") + "[out]"
    ve.run([ve.FFMPEG, "-v", "error", "-y", "-i", wd / "source.mp4", "-filter_complex", fc, "-map", "[out]",
            "-c:a", "aac", "-b:a", "192k", fd / "voice.m4a"])
    made = []
    if not (fd / "index.html").exists():
        (fd / "index.html").write_text(PAGE.replace("__NAME__", args.project).replace("__W__", str(w)).replace("__H__", str(h)), encoding="utf-8")
        made.append("index.html")
    if not (fd / "film.js").exists():
        js = (STARTER.replace("__NAME__", args.project).replace("__DUR__", str(dur)).replace("__W__", str(w)).replace("__H__", str(h))
              .replace("__SUBY__", str(int(h * .78))).replace("__RTL__", "true" if lang in RTL else "false"))
        (fd / "film.js").write_text(js, encoding="utf-8")
        made.append("film.js (starter)")
    print(f"film folder: {fd}")
    print(f"voice.m4a + words.json: {len(words)} words, {len(subs)} subtitle lines, {dur:.2f} s, language {lang}")
    if made:
        print("written: " + ", ".join(made))
    print("next: write the shots in film.js, then: film-render " + args.project + " --stills 1,5,10")


def _node_render(fd: Path, extra: list) -> None:
    if not (LEMO / "core" / "render").exists():
        sys.exit("ERROR: Lemo-Opuscar library missing: git submodule update --init")
    r = subprocess.run(["node", *extra], cwd=LEMO, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit("ERROR rendering the film page:\n" + "\n".join((r.stderr or r.stdout).strip().splitlines()[-20:]))


def cmd_film_render(args):
    wd, fd = _project(args.project)
    if not (fd / "film.js").exists():
        sys.exit("ERROR: run film-prep first")
    size = args.size
    rel = Path("..") / ".." / fd.relative_to(ve.ROOT)          # the renderer runs from the library folder
    if args.stills:
        times = [t.strip() for t in args.stills.split(",") if t.strip()]
        sd = fd / "stills"
        sd.mkdir(exist_ok=True)
        _node_render(fd, ["core/render/still.mjs", str(rel), *times, "--size", size, "--prefix", "s", "--out", str(rel / "stills")])
        ims = [sd / f"s{t}.jpg" for t in times]
        ims = [p for p in ims if p.exists()]
        if ims:
            w = 240
            cmd = [ve.FFMPEG, "-v", "error", "-y"]
            for p in ims:
                cmd += ["-i", p]
            cols = min(9, len(ims))
            fw, fh = (int(x) for x in size.split("x"))
            hh = int(w * fh / fw)
            lay = "|".join(f"{(i % cols) * w}_{(i // cols) * hh}" for i in range(len(ims)))
            fc = "".join(f"[{i}]scale={w}:{hh}[v{i}];" for i in range(len(ims))) + "".join(f"[v{i}]" for i in range(len(ims)))
            fc += f"xstack=inputs={len(ims)}:layout={lay}:fill=black" if len(ims) > 1 else "null"
            ve.run(cmd + ["-filter_complex", fc, sd / "sheet.jpg"])
            print(f"stills: {sd}\\sheet.jpg ({len(ims)} frames) - look at it before rendering")
        return
    if args.final:
        prev = fd / "preview.mp4"
        if not prev.exists():
            sys.exit("ERROR: render the preview first (film-render without --final) and get the user's OK")
        od = ve.OUT / args.project
        od.mkdir(parents=True, exist_ok=True)
        dst = od / f"{args.project}_film.mp4"
        shutil.copy2(prev, dst)
        d = json.loads((fd / "words.json").read_text(encoding="utf-8"))
        ve.write_srt([(s["s"], s["e"], s["t"]) for s in d["subs"]], od / f"{args.project}_film.srt")
        print(f"final: {dst}")
        return
    silent = fd / "film_silent.mp4"
    _node_render(fd, ["core/render/video.mjs", str(rel), "--fps", str(args.fps), "--workers", str(args.workers),
                      "--size", size, "--out", str(rel / "film_silent.mp4")])
    ve.run([ve.FFMPEG, "-v", "error", "-y", "-i", silent, "-i", fd / "voice.m4a", "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-crf", "20", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-shortest", fd / "preview.mp4"])
    print(f"preview: {fd / 'preview.mp4'}  (open it for the user and wait for their OK, then --final)")


def add_parsers(sub):
    p = sub.add_parser("film-prep", help="animated-film mode: voice + word timings + starter page in work/<name>/film/")
    p.add_argument("project")
    p.add_argument("--size", default="1080x1920", help="film size (default 1080x1920 vertical)")
    p.add_argument("--voice", choices=["studio", "clean", "off"], help="voice cleanup (default: config audio.voice = studio)")
    p.set_defaults(fn=cmd_film_prep)
    p = sub.add_parser("film-render", help="animated-film mode: stills, preview with the voice, or --final copy to output/")
    p.add_argument("project")
    p.add_argument("--stills", help="comma-separated EDITED seconds: render stills + a contact sheet only")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--size", default="1080x1920")
    p.add_argument("--final", action="store_true", help="copy the approved preview to output/<name>/<name>_film.mp4 + .srt")
    p.set_defaults(fn=cmd_film_render)
