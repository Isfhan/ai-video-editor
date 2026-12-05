"""Style-matched VFX layer for the HyperFrames edit (deterministic HTML + GSAP, no files needed).

Every style has a recipe: which effects fire on which moments of the edit.
  moments: "hook"  (start of the video)      "enter" (a graphic layout arrives)
           "big"   (stat / ring / logo / card: a punchline graphic)
           "flash" (a shot or topic change)  "pop"   (a callout or sticker appears)
  effects: burst (particles: confetti, spark, pixel, star, dust, shape)  ring (shockwave)
           sweep (light streak across the frame)  scan (scan line top to bottom)
           word  (comic starburst: POW! BAM! ...)  glitch (RGB split + slice bars)
           flicker (neon power stutter)            grain (persistent film grain + vignette)

fx.json:
  "vfx": "off" | "low" | "normal" (default) | "high"      how many automatic effects
  "vfxEvents": [{"at": 12.3, "kind": "burst"|"ring"|"sweep"|"scan"|"word"|"glitch"|"flicker",
                 "x": 540, "y": 800, "text": "BOOM"}]        extra effects at ORIGINAL video seconds
"""
from __future__ import annotations

import math
import random

W, H = 1080, 1920
WORDS = ["POW!", "BAM!", "BOOM!", "WHAM!", "ZAP!", "KAPOW!"]

# recipes: moment -> list of (effect, options). Colours are per style.
RECIPES = {
    "paper": {
        "colors": ["#E0402F", "#FFD84D", "#2B59C3", "#fffdf6", "#7EC8A0"],
        "hook": [("burst", {"shape": "confetti", "n": 26})],
        "big": [("burst", {"shape": "confetti", "n": 30})],
        "pop": [("burst", {"shape": "confetti", "n": 10, "spread": 220})],
        "flash": [("sweep", {"color": "#fffdf6"})],
    },
    "comic": {
        "colors": ["#FFD23F", "#E6392E", "#1E6BFF", "#ffffff"],
        "hook": [("burst", {"shape": "star", "n": 16})],
        "enter": [("ring", {"color": "#111111", "width": 18})],
        "big": [("word", {}), ("burst", {"shape": "star", "n": 22})],
        "flash": [("word", {})],
        "pop": [("burst", {"shape": "star", "n": 8, "spread": 200})],
    },
    "brutal": {
        "colors": ["#FF4D8D", "#FFD23F", "#3D7BFF", "#111111", "#2BD9A6"],
        "hook": [("burst", {"shape": "shape", "n": 18})],
        "enter": [("burst", {"shape": "shape", "n": 10, "spread": 360})],
        "big": [("ring", {"color": "#111111", "width": 16}), ("burst", {"shape": "shape", "n": 24})],
        "pop": [("burst", {"shape": "shape", "n": 8, "spread": 200})],
    },
    "neon": {
        "colors": ["#FF3EA5", "#2DE2E6", "#FFE45E", "#ffffff"],
        "hook": [("flicker", {}), ("ring", {"color": "#FF3EA5", "glow": True, "width": 10})],
        "enter": [("flicker", {})],
        "big": [("ring", {"color": "#FF3EA5", "glow": True, "width": 10}), ("burst", {"shape": "spark", "n": 22})],
        "flash": [("flicker", {})],
        "pop": [("burst", {"shape": "spark", "n": 10, "spread": 200})],
    },
    "retro": {
        "colors": ["#C8442A", "#E8742A", "#F2B33D", "#2A8C82", "#FFF6E4"],
        "always": [("grain", {"opacity": 0.22})],
        "hook": [("ring", {"rainbow": True})],
        "big": [("ring", {"rainbow": True}), ("burst", {"shape": "confetti", "n": 22})],
        "flash": [("sweep", {"color": "#F2B33D"})],
        "pop": [("burst", {"shape": "confetti", "n": 8, "spread": 200})],
    },
    "blueprint": {
        "colors": ["#EAF4FF", "#FFD166", "#7FDBFF"],
        "hook": [("scan", {"color": "#EAF4FF"})],
        "enter": [("scan", {"color": "#EAF4FF"})],
        "big": [("ring", {"color": "#FFD166", "dashed": True, "width": 5}), ("scan", {"color": "#FFD166"})],
        "flash": [("scan", {"color": "#7FDBFF"})],
    },
    "terminal": {
        "colors": ["#39FF88", "#C8FFD4", "#FFB000"],
        "hook": [("glitch", {})],
        "enter": [("glitch", {"short": True})],
        "big": [("glitch", {}), ("burst", {"shape": "pixel", "n": 18})],
        "flash": [("glitch", {})],
    },
    "chalk": {
        "colors": ["#F4F1E8", "#FFE27A", "#FF8FB1", "#7FD1FF"],
        "hook": [("burst", {"shape": "dust", "n": 16})],
        "enter": [("burst", {"shape": "dust", "n": 10, "spread": 300})],
        "big": [("ring", {"color": "#F4F1E8", "width": 8}), ("burst", {"shape": "dust", "n": 20})],
        "pop": [("burst", {"shape": "dust", "n": 8, "spread": 200})],
    },
    "pixel": {
        "colors": ["#FFEC27", "#FF004D", "#29ADFF", "#00E436", "#FFF1E8"],
        "hook": [("burst", {"shape": "pixel", "n": 22})],
        "enter": [("burst", {"shape": "pixel", "n": 12, "spread": 320})],
        "big": [("burst", {"shape": "pixel", "n": 28}), ("word", {"text": "LEVEL UP!", "pixel": True})],
        "flash": [("glitch", {"short": True})],
        "pop": [("burst", {"shape": "pixel", "n": 8, "spread": 200})],
    },
    "hero": {
        "colors": ["#FFC83D", "#FFE9A8", "#E2231A", "#ffffff"],
        "hook": [("sweep", {"color": "#FFC83D"}), ("burst", {"shape": "spark", "n": 24})],
        "enter": [("ring", {"color": "#FFC83D", "glow": True, "width": 12}), ("sweep", {"color": "#FFC83D"})],
        "big": [("ring", {"color": "#FFC83D", "glow": True, "width": 14}), ("burst", {"shape": "spark", "n": 34}),
                ("sweep", {"color": "#ffffff"})],
        "flash": [("ring", {"color": "#E2231A", "glow": True, "width": 16}), ("burst", {"shape": "spark", "n": 20})],
        "pop": [("burst", {"shape": "spark", "n": 10, "spread": 220})],
    },
}

# where a layout's graphic sits, roughly (canvas y of its centre)
LAYOUT_Y = {"split_reverse": 520, "split": 1250, "broll": 720, "card": 640, "pip": 640, "pip_circle": 700, "bg_swap": 560}
LEVELS = {"off": set(), "low": {"hook", "big"}, "normal": {"hook", "enter", "big", "flash", "pop"},
          "high": {"hook", "enter", "big", "flash", "pop"}}


def plan(style: str, layouts: list, overlays: list, flashes: list, total: float, level: str = "normal",
         manual: list | None = None) -> list:
    """Effect events [{at, kind, opts, x, y}] for this edit (edited-timeline seconds)."""
    rec = RECIPES.get(style)
    want = LEVELS.get(level, LEVELS["normal"])
    ev = []
    if rec:
        def add(moment, t, x=540, y=760, seed=0):
            if moment not in want or t >= total - 0.4:
                return
            for k, (kind, opts) in enumerate(rec.get(moment, [])):
                ev.append({"at": t, "kind": kind, "opts": dict(opts), "x": x, "y": y, "seed": seed * 10 + k})
        add("hook", 0.15, y=560, seed=1)
        for i, L in enumerate(layouts):
            y = LAYOUT_Y.get(L["type"], 760)
            big = L.get("panel", {}).get("kind") in ("stat", "ring", "logo", "icon") or L["type"] == "card"
            add("big" if big else "enter", L["start"] + (0.45 if big else 0.3), y=y, seed=100 + i)
            if level == "high" and not big and L["end"] - L["start"] > 8:
                add("pop", (L["start"] + L["end"]) / 2, y=y, seed=300 + i)
        for i, f in enumerate(flashes):
            add("flash", f, seed=500 + i)
        for i, o in enumerate(overlays):
            if o["type"] in ("callout", "sticker"):
                add("pop", o["start"] + 0.1, y=330 if o["type"] == "callout" else 420, seed=700 + i)
        for kind, opts in rec.get("always", []):
            if want:
                ev.append({"at": 0.0, "kind": kind, "opts": dict(opts, dur=total), "x": 0, "y": 0, "seed": 0})
    for i, m in enumerate(manual or []):
        base = (rec or {}).get("big", [("burst", {"shape": "spark", "n": 20})])
        opts = next((dict(o) for k, o in base if k == m["kind"]), {})
        if m.get("text"):
            opts["text"] = m["text"]
        ev.append({"at": m["at"], "kind": m["kind"], "opts": opts, "x": m.get("x", 540), "y": m.get("y", 760), "seed": 900 + i,
                   "placed": "x" in m or "y" in m})
    for e in ev:
        e["colors"] = (rec or {}).get("colors", ["#ffffff", "#FFD84D"])
    return sorted(ev, key=lambda e: e["at"])


def _wrap(B, e, dur, z=45, track=0):
    wid = B.uid("vx")
    B.html.append(f'<div id="{wid}" class="clip vfx" data-start="{e["at"]:.3f}" data-duration="{dur:.3f}" data-track-index="{13 if track is None else 14 + track % 4}" '
                  f'style="position:absolute;left:0;top:0;width:{W}px;height:{H}px;z-index:{z};pointer-events:none;overflow:hidden">')
    return wid


def _burst(B, e, k):
    o, r = e["opts"], random.Random(e["seed"] * 7919 + 13)
    shape, n, spread = o.get("shape", "spark"), int(o.get("n", 16)), o.get("spread", 520)
    dur = 1.3
    _wrap(B, e, dur, track=k)
    t0 = e["at"]
    for i in range(n):
        pid = B.uid("pt")
        c = r.choice(e["colors"])
        if shape == "confetti":
            w, h, css = r.randint(12, 20), r.randint(24, 38), f"background:{c};border-radius:3px"
        elif shape == "pixel":
            s = r.choice([14, 18, 24]); w = h = s; css = f"background:{c};box-shadow:4px 4px 0 #0008"
        elif shape == "star":
            s = r.randint(30, 56); w = h = s
            css = f"background:{c};clip-path:polygon(50% 0,61% 35%,98% 35%,68% 57%,79% 91%,50% 70%,21% 91%,32% 57%,2% 35%,39% 35%);" \
                  f"filter:drop-shadow(3px 3px 0 #111)"
        elif shape == "dust":
            s = r.randint(26, 70); w = h = s; css = f"background:radial-gradient(circle,{c}aa 0,{c}33 45%,transparent 70%);border-radius:50%"
        elif shape == "shape":
            s = r.randint(26, 46); w = h = s
            css = f"background:{c};border:5px solid #111;" + r.choice(["border-radius:50%", "border-radius:6px", "border-radius:50% 0"])
        else:  # spark
            s = r.randint(7, 14); w = h = s; css = f"background:#fff;border-radius:50%;box-shadow:0 0 8px 3px {c},0 0 22px 6px {c}"
        B.html.append(f'<div id="{pid}" style="position:absolute;left:{e["x"] - w / 2:.0f}px;top:{e["y"] - h / 2:.0f}px;'
                      f'width:{w}px;height:{h}px;{css};opacity:0"></div>')
        ang = r.uniform(0, 6.283)
        dist = r.uniform(0.35, 1.0) * spread
        dx, dy = math.cos(ang) * dist, math.sin(ang) * dist
        fall = r.uniform(80, 260) if shape in ("confetti", "pixel", "star", "shape") else r.uniform(-40, 60)
        rot = r.uniform(-540, 540) if shape != "spark" else 0
        d = r.uniform(0.8, 1.2)
        ease = "steps(8)" if shape == "pixel" else "power3.out"
        B.tw(f'tl.set("#{pid}",{{opacity:1,scale:{0.3 if shape != "dust" else 0.5}}},{t0:.3f});')
        B.tw(f'tl.to("#{pid}",{{x:{dx:.0f},y:{dy:.0f},scale:1,rotation:{rot:.0f},duration:{d * 0.55:.2f},ease:"{ease}"}},{t0:.3f});')
        B.tw(f'tl.to("#{pid}",{{y:{dy + fall:.0f},opacity:0,duration:{d * 0.6:.2f},ease:"power1.in"}},{t0 + d * 0.5:.3f});')
    B.html.append('</div>')


def _ring(B, e, k):
    o = e["opts"]
    dur = 0.9
    _wrap(B, e, dur, track=k)
    rings = [("#C8442A", 0), ("#E8742A", 0.07), ("#F2B33D", 0.14), ("#2A8C82", 0.21)] if o.get("rainbow") else [(o.get("color", "#fff"), 0)]
    for col, delay in rings:
        rid = B.uid("rg")
        wdt = o.get("width", 10)
        glow = f"box-shadow:0 0 24px {col},inset 0 0 24px {col};" if o.get("glow") else ""
        style = "dashed" if o.get("dashed") else "solid"
        B.html.append(f'<div id="{rid}" style="position:absolute;left:{e["x"] - 450}px;top:{e["y"] - 450}px;width:900px;height:900px;'
                      f'border-radius:50%;border:{wdt}px {style} {col};{glow}opacity:0"></div>')
        B.tw(f'tl.fromTo("#{rid}",{{scale:0.08,opacity:1}},{{scale:1.15,opacity:0,duration:0.75,ease:"power2.out"}},{e["at"] + delay:.3f});')
    B.html.append('</div>')


def _sweep(B, e, k):
    col = e["opts"].get("color", "#ffffff")
    _wrap(B, e, 0.7, z=46, track=k)
    sid = B.uid("sw")
    B.html.append(f'<div id="{sid}" style="position:absolute;left:0;top:-300px;width:260px;height:2600px;rotate:18deg;'
                  f'background:linear-gradient(90deg,transparent,{col}22 30%,{col}aa 50%,{col}22 70%,transparent);mix-blend-mode:screen"></div>')
    B.tw(f'tl.fromTo("#{sid}",{{x:-700}},{{x:1500,duration:0.6,ease:"power2.inOut"}},{e["at"]:.3f});')
    B.html.append('</div>')


def _scan(B, e, k):
    col = e["opts"].get("color", "#ffffff")
    _wrap(B, e, 0.8, z=46, track=k)
    sid = B.uid("sc")
    B.html.append(f'<div id="{sid}" style="position:absolute;left:0;top:0;width:{W}px;height:120px;'
                  f'background:linear-gradient(180deg,transparent,{col}26 70%,{col} 96%,transparent);opacity:.9"></div>')
    B.tw(f'tl.fromTo("#{sid}",{{y:-140}},{{y:{H},duration:0.7,ease:"power1.inOut"}},{e["at"]:.3f});')
    B.html.append('</div>')


def _word(B, e, k):
    o, r = e["opts"], random.Random(e["seed"] * 31 + 5)
    text = o.get("text") or r.choice(WORDS)
    _wrap(B, e, 1.0, z=47, track=k)
    wid = B.uid("wd")
    x, y = r.choice([300, 780]), 470   # upper corner, clear of the centred graphic and the captions
    if e.get("placed"):                # fx.json vfxEvents with explicit "x"/"y" (e.g. to keep a face clear)
        x, y = e["x"], e["y"]
    if o.get("pixel"):
        inner = (f'<div style="font:700 74px Pixel;color:#FFEC27;text-shadow:5px 5px 0 #FF004D,10px 10px 0 #000;white-space:nowrap">'
                 f'{text}</div>')
        bg = ""
    else:
        inner = (f'<div style="font:400 96px Bangers;letter-spacing:.04em;color:#E6392E;-webkit-text-stroke:5px #111;paint-order:stroke fill;'
                 f'text-shadow:6px 6px 0 #111;white-space:nowrap">{text}</div>')
        bg = ("background:#FFD23F;clip-path:polygon(50% 0,60% 22%,84% 8%,78% 34%,100% 42%,80% 58%,94% 84%,66% 76%,54% 100%,42% 78%,"
              "14% 92%,22% 64%,0 52%,20% 36%,8% 12%,36% 22%);")
    B.html.append(f'<div id="{wid}" style="position:absolute;left:{x - 260}px;top:{y - 170}px;width:520px;height:340px;display:flex;'
                  f'align-items:center;justify-content:center;{bg}opacity:0">{inner}</div>')
    B.tw(f'tl.fromTo("#{wid}",{{scale:0.2,rotation:-18,opacity:1}},{{scale:1,opacity:1,rotation:{r.choice([-8, 7])},duration:0.32,ease:"back.out(3)"}},{e["at"]:.3f});')
    B.tw(f'tl.to("#{wid}",{{scale:1.15,opacity:0,duration:0.25,ease:"power2.in"}},{e["at"] + 0.7:.3f});')
    B.html.append('</div>')


def _glitch(B, e, k):
    r = random.Random(e["seed"] * 17 + 3)
    steps = 4 if e["opts"].get("short") else 7
    _wrap(B, e, 0.08 * steps + 0.1, z=46, track=k)
    for _ in range(3):
        gid = B.uid("gl")
        B.html.append(f'<div id="{gid}" style="position:absolute;left:0;width:{W}px;top:0;height:60px;opacity:0;mix-blend-mode:difference;'
                      f'background:{r.choice(e["colors"])}"></div>')
        for s in range(steps):
            t = e["at"] + s * 0.08
            B.tw(f'tl.set("#{gid}",{{opacity:{r.choice([0, 0.9, 0.6])},y:{r.randint(0, H - 80)},height:{r.randint(10, 90)},x:{r.randint(-60, 60)}}},{t:.3f});')
        B.tw(f'tl.set("#{gid}",{{opacity:0}},{e["at"] + steps * 0.08:.3f});')
    for s in range(steps):
        dx = r.choice([-10, -6, 6, 10])
        B.tw(f'tl.set("#speaker",{{filter:"drop-shadow({dx}px 0 0 #ff004dcc) drop-shadow({-dx}px 0 0 #00e5ffcc)"}},{e["at"] + s * 0.08:.3f});')
    B.tw(f'tl.set("#speaker",{{clearProps:"filter"}},{e["at"] + steps * 0.08:.3f});')
    B.html.append('</div>')


def _flicker(B, e, k):
    _wrap(B, e, 0.45, z=44, track=k)
    fid = B.uid("fk")
    B.html.append(f'<div id="{fid}" style="position:absolute;inset:0;background:#000;opacity:0"></div>')
    for dt, op in [(0, 0.55), (0.05, 0), (0.1, 0.4), (0.14, 0), (0.22, 0.25), (0.27, 0)]:
        B.tw(f'tl.set("#{fid}",{{opacity:{op}}},{e["at"] + dt:.3f});')
    B.html.append('</div>')


def _grain(B, e, k):
    noise = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='260' height='260'>"
             "<filter id='g'><feTurbulence type='fractalNoise' baseFrequency='.95' numOctaves='2' stitchTiles='stitch'/>"
             "<feColorMatrix values='0 0 0 0 .5  0 0 0 0 .4  0 0 0 0 .3  0 0 0 .9 0'/></filter>"
             "<rect width='100%' height='100%' filter='url(%23g)'/></svg>\")")
    noise = noise.replace('"', "&quot;").replace("<", "%3C").replace(">", "%3E")   # it lives in a style attribute
    op = e["opts"].get("opacity", 0.2)
    _wrap(B, e, e["opts"]["dur"], z=39, track=None)
    B.html.append(f'<div style="position:absolute;inset:0;background:{noise};opacity:{op};mix-blend-mode:multiply"></div>'
                  f'<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,transparent 55%,#3a1a0a55 100%)"></div>')
    B.html.append('</div>')


EFFECTS = {"burst": _burst, "ring": _ring, "sweep": _sweep, "scan": _scan, "word": _word, "glitch": _glitch,
           "flicker": _flicker, "grain": _grain}


def render(B, events: list):
    for k, e in enumerate(events):
        fn = EFFECTS.get(e["kind"])
        if fn:
            fn(B, e, k)
