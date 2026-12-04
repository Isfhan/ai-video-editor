"""Edit grammar per style: the style changes HOW the video is cut, not only how it looks.

For every style:
  cut    how a jump cut on the speaker feels (outside graphic layouts)
           punch  - alternate punch-in zoom              tilt   - punch-in + a comic-panel tilt
           drift  - slow Ken-Burns push between cuts      step   - blocky stepped zoom (8-bit)
           whip   - whip-pan blur into a hard punch-in    glitch - glitch hit + digital zoom
           flicker- neon power stutter + punch
  punch  zoom factor of the punch-ins
  trans  signature transition when the edit switches between the speaker and a graphic layout
           sheet (paper sheet slides across)   panel (comic panel smashes in and away)
           bars (colour bars wipe)             iris (rainbow circle iris)
           grid (blueprint grid wipe)          erase (chalkboard eraser swipe)
           blocks (pixel block dissolve)       whip (light streak + motion blur)
           glitch / flicker (vfx.py effects)
  cap    how each caption arrives: drop, punch, slide, flicker, bounce, wipe, type, steps, slam
"""
from __future__ import annotations

import random

W, H = 1080, 1920

GRAMMAR = {
    "paper":     {"cut": "punch",   "punch": 1.07, "trans": "sheet",   "cap": "drop"},
    "comic":     {"cut": "tilt",    "punch": 1.14, "tilt": 2.5, "trans": "panel", "cap": "punch"},
    "brutal":    {"cut": "punch",   "punch": 1.13, "trans": "bars",    "cap": "slide"},
    "neon":      {"cut": "flicker", "punch": 1.08, "trans": "flicker", "cap": "flicker"},
    "retro":     {"cut": "drift",   "punch": 1.07, "trans": "iris",    "cap": "bounce"},
    "blueprint": {"cut": "punch",   "punch": 1.08, "trans": "grid",    "cap": "wipe"},
    "terminal":  {"cut": "glitch",  "punch": 1.10, "trans": "glitch",  "cap": "type"},
    "chalk":     {"cut": "punch",   "punch": 1.06, "trans": "erase",   "cap": "wipe"},
    "pixel":     {"cut": "step",    "punch": 1.12, "trans": "blocks",  "cap": "steps"},
    "hero":      {"cut": "whip",    "punch": 1.18, "trans": "whip",    "cap": "slam"},
}
DEFAULT = {"cut": "punch", "punch": 1.1, "trans": None, "cap": "pop"}


def get(style: str) -> dict:
    return GRAMMAR.get(style, DEFAULT)


# ---------------------------------------------------------------- captions
def cap_in(g: dict, el: str, t: float) -> str:
    """GSAP tween for a caption box arriving at time t."""
    k = g.get("cap")
    if k == "drop":
        return f'tl.fromTo("{el}",{{y:-40,rotation:-4,opacity:0}},{{y:0,rotation:0,opacity:1,duration:0.22,ease:"back.out(2)"}},{t:.3f});'
    if k == "punch":
        return f'tl.fromTo("{el}",{{scale:1.5,rotation:-6,opacity:0}},{{scale:1,rotation:0,opacity:1,duration:0.18,ease:"back.out(3)"}},{t:.3f});'
    if k == "slide":
        return f'tl.fromTo("{el}",{{y:70,opacity:0}},{{y:0,opacity:1,duration:0.16,ease:"power4.out"}},{t:.3f});'
    if k == "flicker":
        return "".join(f'tl.set("{el}",{{opacity:{o}}},{t + dt:.3f});' for dt, o in [(0, 0.2), (0.04, 1), (0.08, 0.3), (0.12, 1)])
    if k == "bounce":
        return f'tl.fromTo("{el}",{{scale:0.4,opacity:0}},{{scale:1,opacity:1,duration:0.4,ease:"elastic.out(1,0.5)"}},{t:.3f});'
    if k == "wipe":
        return f'tl.fromTo("{el}",{{clipPath:"inset(0% 100% 0% 0%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:0.22,ease:"power2.out"}},{t:.3f});'
    if k == "type":
        return f'tl.fromTo("{el}",{{clipPath:"inset(0% 100% 0% 0%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:0.2,ease:"steps(6)"}},{t:.3f});'
    if k == "steps":
        return f'tl.fromTo("{el}",{{scale:0.3,opacity:1}},{{scale:1,opacity:1,duration:0.16,ease:"steps(4)"}},{t:.3f});'
    if k == "slam":
        return (f'tl.fromTo("{el}",{{scale:1.7,opacity:0,filter:"blur(10px)"}},'
                f'{{scale:1,opacity:1,filter:"blur(0px)",duration:0.16,ease:"power4.in"}},{t:.3f});')
    return f'tl.fromTo("{el}",{{scale:0.8}},{{scale:1,duration:0.16,ease:"back.out(2.5)"}},{t:.3f});'


# ---------------------------------------------------------------- jump cuts
def cut_moves(B, g: dict, cuts: list, in_layout, total: float, events: list):
    """Speaker camera on jump cuts outside graphic layouts. May add vfx events (glitch / flicker)."""
    kind, p = g.get("cut", "punch"), g.get("punch", 1.1)
    free = [c for c in cuts if not in_layout(c)]
    for k, c in enumerate(free):
        on = k % 2 == 0
        if kind == "tilt":
            rot = g.get("tilt", 2.5) * (1 if k % 4 == 0 else -1) if on else 0
            B.tw(f'tl.fromTo("#spk-punch",{{scale:{p * 1.08 if on else 1.06:.3f},rotation:{rot * 1.6:.2f}}},'
                 f'{{scale:{p if on else 1},rotation:{rot:.2f},duration:0.18,ease:"power3.out",immediateRender:false}},{c:.3f});')
        elif kind == "drift":  # slow push between this cut and the next
            nxt = next((x for x in cuts if x > c + 0.3), total)
            a, b = (1.0, p) if on else (p, 1.0)
            B.tw(f'tl.fromTo("#spk-punch",{{scale:{a}}},{{scale:{b},duration:{max(0.3, nxt - c):.3f},ease:"none",immediateRender:false}},{c:.3f});')
        elif kind == "step":
            B.tw(f'tl.to("#spk-punch",{{scale:{p if on else 1},duration:0.15,ease:"steps(3)"}},{c:.3f});')
        elif kind == "whip":
            dx = 160 if k % 2 == 0 else -160
            B.tw(f'tl.fromTo("#spk-punch",{{x:{dx},scale:{p if on else 1.04},filter:"blur(16px)"}},'
                 f'{{x:0,filter:"blur(0px)",duration:0.2,ease:"power3.out",immediateRender:false}},{c:.3f});')
        else:
            B.tw(f'tl.set("#spk-punch",{{scale:{p if on else 1}}},{c:.3f});')
        if kind == "glitch":
            events.append({"at": c, "kind": "glitch", "opts": {"short": True}, "x": 540, "y": 960, "seed": 4000 + k})
        if kind == "flicker":
            events.append({"at": c, "kind": "flicker", "opts": {}, "x": 540, "y": 960, "seed": 4000 + k})


def switch_times(layouts: list) -> list:
    """Moments the edit switches speaker <-> graphic (layout starts, and ends that return to the speaker)."""
    out = []
    prev_end = -9.0
    for i, L in enumerate(layouts):
        out.append(L["start"])   # speaker -> graphic, or graphic -> graphic
        nxt = layouts[i + 1] if i + 1 < len(layouts) else None
        if not nxt or nxt["start"] - L["end"] >= 0.6:
            out.append(L["end"])
        prev_end = L["end"]
    return sorted(set(round(t, 3) for t in out if t > 0.5))


# ---------------------------------------------------------------- transitions (cover the switch at time t)
def _clip(B, t0, dur, k, z=35):
    wid = B.uid("tr")
    B.html.append(f'<div id="{wid}" class="clip trans" data-start="{t0:.3f}" data-duration="{dur:.3f}" data-track-index="{18 + k % 3}" '
                  f'style="position:absolute;left:0;top:0;width:{W}px;height:{H}px;z-index:{z};pointer-events:none;overflow:hidden">')
    return wid


def _sheet(B, t, k):
    t0 = t - 0.28
    _clip(B, t0, 0.6, k)
    sid = B.uid("ts")
    r = random.Random(k)
    edge = ", ".join(f"{6 + r.random() * 5:.1f}% {y}%" for y in range(0, 101, 4))
    B.html.append(f'<div id="{sid}" style="position:absolute;left:0;top:-200px;width:1500px;height:2320px;rotate:4deg;'
                  f'background:#f7efdc;box-shadow:-30px 0 60px #0006;clip-path:polygon({edge}, 100% 100%, 100% 0%)"></div>')
    B.tw(f'tl.fromTo("#{sid}",{{x:1150}},{{x:-1600,duration:0.56,ease:"power2.inOut"}},{t0:.3f});')
    B.html.append('</div>')


def _panel(B, t, k):
    t0 = t - 0.2
    _clip(B, t0, 0.45, k)
    pid = B.uid("tp")
    B.html.append(f'<div id="{pid}" style="position:absolute;left:-60px;top:-60px;width:1200px;height:2040px;box-sizing:border-box;'
                  f'border:26px solid #111;background:radial-gradient(#E6392E55 32%,transparent 36%) 0 0/34px 34px,#FFD23F"></div>')
    rot = -12 if k % 2 == 0 else 12
    B.tw(f'tl.fromTo("#{pid}",{{scale:0.05,rotation:{rot}}},{{scale:1,rotation:0,duration:0.2,ease:"power3.in"}},{t0:.3f});')
    B.tw(f'tl.to("#{pid}",{{scale:0.05,rotation:{-rot},duration:0.2,ease:"power3.out"}},{t0 + 0.22:.3f});')
    B.html.append('</div>')


def _bars(B, t, k):
    t0 = t - 0.25
    _clip(B, t0, 0.6, k)
    cols = ["#FF4D8D", "#FFD23F", "#3D7BFF", "#111111"]
    for i, c in enumerate(cols):
        bid = B.uid("tb")
        B.html.append(f'<div id="{bid}" style="position:absolute;left:0;top:{i * 480}px;width:{W}px;height:482px;background:{c};'
                      f'border-bottom:8px solid #111"></div>')
        B.tw(f'tl.fromTo("#{bid}",{{xPercent:-101}},{{xPercent:0,duration:0.2,ease:"power4.out"}},{t0 + i * 0.03:.3f});')
        B.tw(f'tl.to("#{bid}",{{xPercent:101,duration:0.2,ease:"power4.in"}},{t0 + 0.3 + i * 0.03:.3f});')
    B.html.append('</div>')


def _iris(B, t, k):
    t0 = t - 0.25
    _clip(B, t0, 0.55, k)
    iid = B.uid("ti")
    B.html.append(f'<div id="{iid}" style="position:absolute;left:{W / 2 - 1300}px;top:{H / 2 - 1300}px;width:2600px;height:2600px;border-radius:50%;'
                  'background:repeating-radial-gradient(circle,#C8442A 0 90px,#E8742A 90px 180px,#F2B33D 180px 270px,#2A8C82 270px 360px,#F6E7C8 360px 450px)"></div>')
    B.tw(f'tl.fromTo("#{iid}",{{scale:0}},{{scale:1,duration:0.25,ease:"power2.in"}},{t0:.3f});')
    B.tw(f'tl.to("#{iid}",{{scale:0,duration:0.28,ease:"power2.out"}},{t0 + 0.26:.3f});')
    B.html.append('</div>')


def _grid(B, t, k):
    t0 = t - 0.25
    _clip(B, t0, 0.55, k)
    gid = B.uid("tg")
    B.html.append(f'<div id="{gid}" style="position:absolute;inset:0;background:'
                  'repeating-linear-gradient(0deg,#ffffff40 0 2px,transparent 2px 120px),repeating-linear-gradient(90deg,#ffffff40 0 2px,transparent 2px 120px),'
                  '#0d3b78;border-bottom:6px solid #FFD166"></div>')
    B.tw(f'tl.fromTo("#{gid}",{{clipPath:"inset(0% 0% 100% 0%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:0.25,ease:"power2.in"}},{t0:.3f});')
    B.tw(f'tl.to("#{gid}",{{clipPath:"inset(100% 0% 0% 0%)",duration:0.28,ease:"power2.out"}},{t0 + 0.26:.3f});')
    B.html.append('</div>')


def _erase(B, t, k):
    t0 = t - 0.3
    _clip(B, t0, 0.62, k)
    eid = B.uid("te")
    B.html.append(f'<div id="{eid}" style="position:absolute;left:0;top:-300px;width:1700px;height:2520px;rotate:-8deg;'
                  'background:radial-gradient(ellipse at 20% 50%,#ffffff22,transparent 40%),linear-gradient(90deg,transparent,#2f4a3a 12%,#23382c 88%,transparent)"></div>')
    B.tw(f'tl.fromTo("#{eid}",{{x:-1750}},{{x:1150,duration:0.6,ease:"power1.inOut"}},{t0:.3f});')
    B.html.append('</div>')


def _blocks(B, t, k):
    t0 = t - 0.22
    _clip(B, t0, 0.5, k)
    r = random.Random(k * 13 + 1)
    cols, rows = 5, 9
    cw, ch = W / cols, H / rows
    palette = ["#1D2B53", "#7E2553", "#FF004D", "#29ADFF", "#000000"]
    cells = [(i, j) for i in range(cols) for j in range(rows)]
    r.shuffle(cells)
    for n, (i, j) in enumerate(cells):
        bid = B.uid("tk")
        B.html.append(f'<div id="{bid}" style="position:absolute;left:{i * cw:.0f}px;top:{j * ch:.0f}px;width:{cw + 1:.0f}px;height:{ch + 1:.0f}px;'
                      f'background:{r.choice(palette)};opacity:0"></div>')
        d = n / len(cells) * 0.16
        B.tw(f'tl.fromTo("#{bid}",{{scale:0,opacity:1}},{{scale:1,opacity:1,duration:0.05,ease:"steps(2)"}},{t0 + d:.3f});')
        B.tw(f'tl.to("#{bid}",{{scale:0,duration:0.05,ease:"steps(2)"}},{t0 + 0.24 + d:.3f});')
    B.html.append('</div>')


def _whip(B, t, k):
    t0 = t - 0.16
    _clip(B, t0, 0.4, k, z=36)
    sid, fid = B.uid("tw"), B.uid("tf")
    B.html.append(f'<div id="{sid}" style="position:absolute;left:0;top:0;width:2400px;height:{H}px;'
                  'background:linear-gradient(90deg,transparent 0%,#FFC83D55 30%,#fff 50%,#FFC83D55 70%,transparent 100%);filter:blur(6px)"></div>'
                  f'<div id="{fid}" style="position:absolute;inset:0;background:#fff;opacity:0"></div>')
    B.tw(f'tl.fromTo("#{sid}",{{x:-2400}},{{x:{W},duration:0.3,ease:"power2.inOut"}},{t0:.3f});')
    B.tw(f'tl.fromTo("#{fid}",{{opacity:0.75}},{{opacity:0,duration:0.22,ease:"power2.out"}},{t:.3f});')
    B.tw(f'tl.fromTo("#spk-punch",{{filter:"blur(14px)",x:{-90 if k % 2 else 90}}},{{filter:"blur(0px)",x:0,duration:0.22,ease:"power3.out",immediateRender:false}},{t:.3f});')
    B.html.append('</div>')


TRANS = {"sheet": _sheet, "panel": _panel, "bars": _bars, "iris": _iris, "grid": _grid, "erase": _erase,
         "blocks": _blocks, "whip": _whip}


def transitions(B, g: dict, layouts: list, total: float, events: list):
    kind = g.get("trans")
    if not kind:
        return 0
    times = [t for t in switch_times(layouts) if t < total - 0.5]
    for k, t in enumerate(times):
        if kind in TRANS:
            TRANS[kind](B, t, k)
        else:   # glitch / flicker come from vfx.py
            events.append({"at": max(0, t - 0.1), "kind": kind, "opts": {}, "x": 540, "y": 960, "seed": 6000 + k})
    return len(times)
