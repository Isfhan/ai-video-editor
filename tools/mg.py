"""
mg.py - reusable motion-graphics explainer templates for the HyperFrames engine.

Each template is a panel "kind" in fx.json (inside any layout: split_reverse, pip, pip_circle, broll, bg_swap...).
Times in "at" lists are ORIGINAL video seconds (remapped by hyper.py into "times").

  flow      {"kind":"flow","title":..,"steps":[{"text":"Apply","icon":"📝"},..],"at":[..]}      process with arrows
  timeline  {"kind":"timeline","title":..,"items":[{"title":"2023","sub":"First job"},..],"at":[..]}
  bars      {"kind":"bars","title":..,"items":[{"label":"Course","value":40},..],"suffix":"%"}   bar chart
  ring      {"kind":"ring","value":80,"suffix":"%","label":"of companies"}                       percent ring
  dodont    {"kind":"dodont","title":..,"do":["Plain CV",..],"dont":["AI photo",..]}              do / don't
  doc       {"kind":"doc","title":"Your CV","name":"Your Name","sections":["Skills","Projects"],"at":[..]}
  email     {"kind":"email","to":"hr@company.com","subject":"Internship application","body":"Hi, I am..."}
  code      {"kind":"code","file":"app.js","lines":["const a = 1;",..]}                           typing editor
  search    {"kind":"search","query":"software intern jobs","results":["Frontend Intern","..."]}
  phone     {"kind":"phone","title":"Jobs","items":["Frontend Intern - Lahore",..],"at":[..]}     generic app UI

Everything is generic UI (no imitation of real apps); brand marks only via "logo" fields (official files).
"""
from __future__ import annotations

import html
import json
import re

KINDS = {"flow", "timeline", "bars", "ring", "dodont", "doc", "email", "code", "search", "phone"}
UNDERLINE = ""   # height of the theme's title underline/marker ("26px", "100%"), "" = none (set by hyper.set_theme)


def title_fx(tw, tid: str, t: float):
    """Style kits (paper, chalk, brutal): the marker stroke under/behind a title draws itself on."""
    if UNDERLINE:
        tw(f'tl.fromTo("#{tid}",{{backgroundSize:"0% {UNDERLINE}"}},{{backgroundSize:"100% {UNDERLINE}",duration:0.5,ease:"power2.inOut"}},{t + 0.3:.3f});')

CSS = """
.mg-title { font: 900 78px Poppins; color: ACCENT; margin-bottom: 36px; line-height: 1.1; text-align: center; }
.light .mg-title { color: #0a0a0a; }
.mg-card { background: #ffffff10; border: 3px solid #ffffff1f; border-radius: 34px; }
.light .mg-card { background: #ffffff; border-color: #0000001a; box-shadow: 0 18px 50px #0000001f; }
.mg-ink { color: #fff; } .light .mg-ink { color: #0a0a0a; }
.mg-sub { color: #bdbdbd; } .light .mg-sub { color: #555; }
/* flow */
.fl-step { display: flex; align-items: center; gap: 24px; padding: 18px 28px; margin: 0 auto; width: 100%; }
.fl-ico { width: 88px; height: 88px; flex: none; border-radius: 30px; background: ACCENT; display: flex; align-items: center;
          justify-content: center; font-size: 60px; line-height: 1; }
.fl-ico img { width: 72%; height: 72%; object-fit: contain; }
.fl-txt { font: 900 56px Poppins; line-height: 1.1; }
.fl-arrow { width: 10px; height: 30px; margin: 4px auto 18px; background: ACCENT; border-radius: 5px; transform-origin: 50% 0; position: relative; }
.fl-arrow:after { content: ""; position: absolute; left: -13px; bottom: -14px; border: 18px solid transparent; border-top: 20px solid ACCENT; border-bottom: 0; }
/* timeline */
.tl-wrap { position: relative; padding-left: 90px; }
.tl-line { position: absolute; left: 34px; top: 20px; bottom: 20px; width: 10px; background: #ffffff2a; border-radius: 5px; }
.light .tl-line { background: #0000001f; }
.tl-fill { position: absolute; left: 34px; top: 20px; width: 10px; background: ACCENT; border-radius: 5px; transform-origin: 50% 0; }
.tl-item { position: relative; margin: 0 0 46px; }
.tl-dot { position: absolute; left: -76px; top: 12px; width: 50px; height: 50px; border-radius: 50%; background: ACCENT; box-shadow: 0 0 0 10px #0006; }
.tl-t { font: 900 66px Poppins; line-height: 1.1; } .tl-s { font: 800 46px Poppins; margin-top: 8px; }
/* bars */
.bar-row { margin-bottom: 40px; }
.bar-lab { display: flex; justify-content: space-between; font: 900 54px Poppins; margin-bottom: 14px; }
.bar-track { height: 64px; border-radius: 32px; background: #ffffff1c; overflow: hidden; }
.light .bar-track { background: #0000000f; }
.bar-fill { height: 100%; border-radius: 32px; background: ACCENT; transform-origin: 0 50%; }
/* ring */
.ring-wrap { position: relative; width: 520px; height: 520px; margin: 0 auto; }
.ring-wrap svg { transform: rotate(-90deg); }
.ring-num { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; font: 900 150px Poppins; }
.ring-lab { text-align: center; font: 900 70px Poppins; margin-top: 30px; }
/* do / don't */
.dd-h { font: 900 62px Poppins; margin: 10px 0 18px; }
.dd-i { display: flex; align-items: center; gap: 24px; font: 800 58px Poppins; margin-bottom: 22px; }
.dd-b { width: 84px; height: 84px; flex: none; border-radius: 24px; display: flex; align-items: center; justify-content: center;
        font: 900 52px Poppins; color: #fff; }
/* doc */
.doc { width: 100%; max-width: 760px; margin: 0 auto; background: #fff; border-radius: 30px; padding: 48px 52px; box-shadow: 0 30px 80px #000a; }
.doc-top { display: flex; align-items: center; gap: 30px; margin-bottom: 36px; }
.doc-av { width: 130px; height: 130px; border-radius: 50%; background: #d9d9d9; flex: none; }
.doc-name { font: 900 56px Poppins; color: #111; }
.doc-bar { height: 22px; border-radius: 11px; background: #e6e6e6; margin: 12px 0; }
.doc-sec { border-radius: 20px; padding: 16px 20px; margin: 18px -20px 0; }
.doc-h { font: 900 46px Poppins; color: #111; }
/* email */
.mail { width: 900px; margin: 0 auto; background: #fff; border-radius: 32px; overflow: hidden; box-shadow: 0 30px 80px #000a; }
.mail-head { background: #1f1f1f; color: #fff; font: 800 44px Poppins; padding: 24px 36px; }
.mail-row { font: 800 40px Poppins; color: #555; padding: 22px 36px; border-bottom: 3px solid #eee; white-space: nowrap; overflow: hidden; }
.mail-row b { color: #111; }
.mail-body { font: 700 44px Poppins; color: #111; padding: 30px 36px; min-height: 300px; line-height: 1.35; white-space: pre-wrap; }
.mail-send { margin: 0 36px 34px; display: inline-block; background: ACCENT; color: #111; font: 900 46px Poppins; padding: 18px 46px; border-radius: 20px; }
/* code */
.code { width: 920px; margin: 0 auto; background: #15171c; border-radius: 30px; overflow: hidden; box-shadow: 0 30px 80px #000a; border: 3px solid #ffffff14; }
.code-top { display: flex; align-items: center; gap: 14px; padding: 22px 28px; background: #1d2027; }
.code-dot { width: 26px; height: 26px; border-radius: 50%; }
.code-file { margin-left: 20px; font: 800 36px Poppins; color: #9aa3b2; }
.code-body { padding: 26px 30px; font: 600 40px Consolas, "Courier New", monospace; line-height: 1.6; color: #e6e6e6; white-space: pre; }
.code-ln { color: #555c6b; display: inline-block; width: 64px; }
.code-cur { display: inline-block; width: 18px; height: 44px; background: ACCENT; vertical-align: middle; }
/* search */
.srch { width: 900px; margin: 0 auto; }
.srch-bar { display: flex; align-items: center; gap: 24px; background: #fff; border-radius: 60px; padding: 26px 40px; box-shadow: 0 20px 60px #0009; }
.srch-q { font: 800 50px Poppins; color: #111; white-space: nowrap; overflow: hidden; flex: 1; }
.srch-res { margin-top: 30px; padding: 30px 36px; }
.srch-rt { font: 900 50px Poppins; } .srch-rs { font: 700 38px Poppins; margin-top: 6px; }
/* phone */
.phone { width: 560px; height: 1060px; margin: 0 auto; border-radius: 80px; background: #0a0a0a; border: 18px solid #2a2a2a; position: relative; overflow: hidden; box-shadow: 0 30px 90px #000c; }
.light .phone { border-color: #1a1a1a; }
.ph-notch { position: absolute; left: 50%; top: 18px; width: 170px; height: 40px; margin-left: -85px; border-radius: 20px; background: #000; z-index: 2; }
.ph-head { padding: 90px 40px 26px; font: 900 56px Poppins; color: #fff; background: #1b1b1b; }
.ph-item { margin: 22px 26px 0; background: #1f1f1f; border-radius: 28px; padding: 26px 28px; font: 800 38px Poppins; color: #fff; display: flex; gap: 20px; align-items: center; }
.ph-badge { width: 70px; height: 70px; flex: none; border-radius: 20px; background: ACCENT; }
"""


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def _times(pn: dict, n: int, s: float, step: float = 0.6) -> list:
    t = pn.get("times") or []
    return [max(s + 0.25, t[i]) if i < len(t) and t[i] is not None else s + 0.4 + i * step for i in range(n)]


NAT_W = {"flow": 720, "timeline": 760, "dodont": 760, "doc": 780, "ring": 600, "bars": 860,
         "email": 920, "code": 940, "search": 920, "phone": 600}


def natural_width(pn: dict) -> float:
    return NAT_W.get(pn.get("kind"), 960)


def natural_height(pn: dict) -> float | None:
    k = pn.get("kind")
    title = 130 if pn.get("title") else 0
    if k == "flow":
        n = len(pn.get("steps", []))
        return title + n * 124 + (n - 1) * 52
    if k == "timeline":
        return title + len(pn.get("items", [])) * 190
    if k == "bars":
        return title + len(pn.get("items", [])) * 160
    if k == "ring":
        return 520 + (130 if pn.get("label") else 0)
    if k == "dodont":
        return title + 2 * 100 + (len(pn.get("do", [])) + len(pn.get("dont", []))) * 106
    if k == "doc":
        return title + 330 + len(pn.get("sections", [])) * 150
    if k == "email":
        return title + 130 + 2 * 90 + 330 + 130
    if k == "code":
        return title + 110 + len(pn.get("lines", [])) * 64 + 60
    if k == "search":
        return title + 130 + len(pn.get("results", [])) * 170
    if k == "phone":
        return title + 1060
    return None


KW = r"\b(const|let|var|function|return|if|else|for|while|import|from|export|class|new|await|async|def|print|True|False|None)\b"


def _code_html(line: str) -> str:
    out = _e(line)
    out = re.sub(r"(&quot;.*?&quot;|&#x27;.*?&#x27;)", r'<span style="color:#9ece6a">\1</span>', out)
    out = re.sub(KW, r'<span style="color:#c792ea">\1</span>', out)
    out = re.sub(r"\b(\d+)\b", r'<span style="color:#ff9e64">\1</span>', out)
    return out


def build(B, pn: dict, s: float, e: float, box: str, cid: str, accent: str, tfont, resolve_logo) -> str | None:
    """Return the HTML for a motion-graphics panel (and register its tweens on B), or None if not an mg kind."""
    k = pn.get("kind")
    if k not in KINDS:
        return None
    tw = B.tw
    title = ""
    if pn.get("title"):
        tid = B.uid("mt")
        title = f'<div class="mg-title" id="{tid}" style="font-family:{tfont(pn["title"])}">{_e(pn["title"])}</div>'
        tw(f'tl.fromTo("#{tid}",{{y:-40,opacity:0}},{{y:0,opacity:1,duration:0.45,ease:"expo.out"}},{s + 0.1:.3f});')
        title_fx(tw, tid, s + 0.1)
    body = ""

    if k == "flow":
        steps = pn.get("steps", [])
        times = _times(pn, len(steps), s, 0.8)
        parts = []
        for i, st in enumerate(steps):
            st = st if isinstance(st, dict) else {"text": st}
            sid, aid = B.uid("fs"), B.uid("fa")
            ico = st.get("icon", str(i + 1))
            if st.get("logo"):
                src = resolve_logo(st["logo"])
                ico_html = f'<img src="{src}" alt="">' if src else _e(st["logo"][:2])
            else:
                ico_html = _e(ico)
            if i:
                parts.append(f'<div class="fl-arrow" id="{aid}"></div>')
                tw(f'tl.fromTo("#{aid}",{{scaleY:0}},{{scaleY:1,duration:0.3,ease:"power2.out"}},{times[i] - 0.3:.3f});')
            parts.append(f'<div class="fl-step mg-card" id="{sid}"><div class="fl-ico">{ico_html}</div>'
                         f'<div class="fl-txt mg-ink" style="font-family:{tfont(st["text"])}">{_e(st["text"])}</div></div>')
            tw(f'tl.fromTo("#{sid}",{{x:-120,opacity:0,scale:0.9}},{{x:0,opacity:1,scale:1,duration:0.5,ease:"back.out(1.6)"}},{times[i]:.3f});')
        body = "".join(parts)

    elif k == "timeline":
        items = pn.get("items", [])
        times = _times(pn, len(items), s, 0.8)
        fid = B.uid("tf")
        rows = []
        for i, it in enumerate(items):
            it = it if isinstance(it, dict) else {"title": it}
            rid = B.uid("ti")
            sub = f'<div class="tl-s mg-sub">{_e(it["sub"])}</div>' if it.get("sub") else ""
            rows.append(f'<div class="tl-item" id="{rid}"><div class="tl-dot"></div><div class="tl-t mg-ink" '
                        f'style="font-family:{tfont(it["title"])}">{_e(it["title"])}</div>{sub}</div>')
            tw(f'tl.fromTo("#{rid}",{{x:60,opacity:0}},{{x:0,opacity:1,duration:0.45,ease:"expo.out"}},{times[i]:.3f});')
        tw(f'tl.fromTo("#{fid}",{{scaleY:0}},{{scaleY:1,duration:{max(0.5, times[-1] - s):.3f},ease:"none"}},{s + 0.2:.3f});' if items else "")
        body = f'<div class="tl-wrap"><div class="tl-line"></div><div class="tl-fill" id="{fid}" style="height:calc(100% - 40px)"></div>{"".join(rows)}</div>'

    elif k == "bars":
        items = [it if isinstance(it, dict) else {"label": it, "value": 0} for it in pn.get("items", [])]
        mx = max([float(it.get("value", 0)) for it in items] + [1])
        times = _times(pn, len(items), s, 0.35)
        rows = []
        for i, it in enumerate(items):
            fid, nid = B.uid("bf"), B.uid("bn")
            v = float(it.get("value", 0))
            dec = 0 if v.is_integer() else 1
            rows.append(f'<div class="bar-row"><div class="bar-lab mg-ink"><span style="font-family:{tfont(it["label"])}">{_e(it["label"])}</span>'
                        f'<span id="{nid}">0{_e(pn.get("suffix", ""))}</span></div><div class="bar-track">'
                        f'<div class="bar-fill" id="{fid}" style="width:{max(4, v / mx * 100):.1f}%;{"background:" + it["color"] if it.get("color") else ""}"></div></div></div>')
            tw(f'tl.fromTo("#{fid}",{{scaleX:0}},{{scaleX:1,duration:0.9,ease:"expo.out"}},{times[i]:.3f});')
            tw(f'(function(){{const o={{v:0}};tl.to(o,{{v:{v},duration:0.9,ease:"expo.out",onUpdate:function(){{'
               f'document.getElementById("{nid}").textContent=o.v.toFixed({dec})+{json.dumps(pn.get("suffix", ""))};}}}},{times[i]:.3f});}})();')
        body = "".join(rows)

    elif k == "ring":
        v = float(pn.get("value", 0))
        cid2, nid = B.uid("rc"), B.uid("rn")
        circ = 2 * 3.14159 * 220
        lab = f'<div class="ring-lab mg-ink">{_e(pn["label"])}</div>' if pn.get("label") else ""
        body = (f'<div class="ring-wrap"><svg width="520" height="520"><circle cx="260" cy="260" r="220" fill="none" stroke="#8884" stroke-width="44"/>'
                f'<circle id="{cid2}" cx="260" cy="260" r="220" fill="none" stroke="{accent}" stroke-width="44" stroke-linecap="round" '
                f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{circ:.1f}"/></svg>'
                f'<div class="ring-num mg-ink" id="{nid}">0{_e(pn.get("suffix", ""))}</div></div>{lab}')
        tw(f'tl.fromTo("#{cid2}",{{strokeDashoffset:{circ:.1f}}},{{strokeDashoffset:{circ * (1 - min(v, 100) / 100):.1f},duration:1.2,ease:"expo.out"}},{s + 0.3:.3f});')
        tw(f'(function(){{const o={{v:0}};tl.to(o,{{v:{v},duration:1.2,ease:"expo.out",onUpdate:function(){{'
           f'document.getElementById("{nid}").textContent=Math.round(o.v)+{json.dumps(pn.get("suffix", ""))};}}}},{s + 0.3:.3f});}})();')

    elif k == "dodont":
        rows, t, i = [], s + 0.3, 0
        for key, head, col, mark in (("do", pn.get("do_title", "Do"), "#22c55e", "✓"), ("dont", pn.get("dont_title", "Don't"), "#ef4444", "✕")):
            items = pn.get(key, [])
            if not items:
                continue
            rows.append(f'<div class="dd-h" style="color:{col}">{_e(head)}</div>')
            times = pn.get(f"{key}_times") or []
            for j, it in enumerate(items):
                rid = B.uid("dd")
                tj = times[j] if j < len(times) and times[j] else t + i * 0.5
                rows.append(f'<div class="dd-i mg-ink" id="{rid}"><div class="dd-b" style="background:{col}">{mark}</div>'
                            f'<span style="font-family:{tfont(it)}">{_e(it)}</span></div>')
                tw(f'tl.fromTo("#{rid}",{{x:-80,opacity:0}},{{x:0,opacity:1,duration:0.4,ease:"back.out(1.7)"}},{tj:.3f});')
                i += 1
        body = "".join(rows)

    elif k == "doc":
        secs = pn.get("sections", [])
        times = _times(pn, len(secs), s, 0.8)
        did = B.uid("dc")
        rows = []
        for i, sec in enumerate(secs):
            rid = B.uid("ds")
            rows.append(f'<div class="doc-sec" id="{rid}"><div class="doc-h">{_e(sec)}</div><div class="doc-bar" style="width:92%"></div>'
                        f'<div class="doc-bar" style="width:70%"></div></div>')
            tw(f'tl.to("#{rid}",{{backgroundColor:"{accent}",duration:0.25}},{times[i]:.3f});')
            tw(f'tl.fromTo("#{rid}",{{scale:1}},{{scale:1.04,duration:0.2,yoyo:true,repeat:1}},{times[i]:.3f});')
            if i + 1 < len(secs):
                tw(f'tl.to("#{rid}",{{backgroundColor:"rgba(0,0,0,0)",duration:0.3}},{times[i + 1]:.3f});')
        body = (f'<div class="doc" id="{did}"><div class="doc-top"><div class="doc-av"></div><div style="flex:1">'
                f'<div class="doc-name">{_e(pn.get("name", "Your Name"))}</div><div class="doc-bar" style="width:80%"></div></div></div>'
                f'{"".join(rows)}</div>')
        tw(f'tl.fromTo("#{did}",{{y:120,opacity:0,rotation:-3}},{{y:0,opacity:1,rotation:0,duration:0.6,ease:"expo.out"}},{s + 0.15:.3f});')

    elif k == "email":
        mid, bid, sid = B.uid("ml"), B.uid("mb"), B.uid("ms")
        text = str(pn.get("body", ""))
        t0 = (pn.get("times") or [None])[0] or s + 0.6
        dur = max(1.0, min(e - t0 - 0.9, len(text) * 0.045))
        body = (f'<div class="mail" id="{mid}"><div class="mail-head">✉ New message</div>'
                f'<div class="mail-row">To: <b>{_e(pn.get("to", "hr@company.com"))}</b></div>'
                f'<div class="mail-row">Subject: <b>{_e(pn.get("subject", ""))}</b></div>'
                f'<div class="mail-body" id="{bid}"></div><div class="mail-send" id="{sid}">Send ➤</div></div>')
        tw(f'tl.fromTo("#{mid}",{{y:140,opacity:0}},{{y:0,opacity:1,duration:0.55,ease:"expo.out"}},{s + 0.1:.3f});')
        tw(f'(function(){{const o={{n:0}},full={json.dumps(text)};tl.to(o,{{n:full.length,duration:{dur:.2f},ease:"none",onUpdate:function(){{'
           f'document.getElementById("{bid}").textContent=full.slice(0,Math.round(o.n));}}}},{t0:.3f});}})();')
        tw(f'tl.fromTo("#{sid}",{{scale:1}},{{scale:1.15,duration:0.18,yoyo:true,repeat:1,ease:"power2.out"}},{t0 + dur + 0.2:.3f});')
        tw(f'tl.to("#{mid}",{{x:900,y:-300,rotation:12,opacity:0,duration:0.5,ease:"power3.in"}},{min(e - 0.5, t0 + dur + 0.7):.3f});')

    elif k == "code":
        lines = pn.get("lines", [])
        times = _times(pn, len(lines), s, 0.55)
        rows = []
        for i, ln in enumerate(lines):
            lid = B.uid("cl")
            rows.append(f'<div style="position:relative"><span class="code-ln">{i + 1}</span>{_code_html(ln)}'
                        f'<div id="{lid}" style="position:absolute;left:64px;right:-40px;top:0;bottom:0;background:#15171c;transform-origin:100% 50%"></div></div>')
            d = max(0.25, min(0.9, len(ln) * 0.035))
            tw(f'tl.fromTo("#{lid}",{{scaleX:1}},{{scaleX:0,duration:{d:.2f},ease:"steps({max(4, len(ln))})"}},{times[i]:.3f});')
        wid = B.uid("cw")
        body = (f'<div class="code" id="{wid}"><div class="code-top"><span class="code-dot" style="background:#ff5f57"></span>'
                f'<span class="code-dot" style="background:#febc2e"></span><span class="code-dot" style="background:#28c840"></span>'
                f'<span class="code-file">{_e(pn.get("file", "main.js"))}</span></div><div class="code-body">{"".join(rows)}</div></div>')
        tw(f'tl.fromTo("#{wid}",{{y:100,opacity:0,scale:0.95}},{{y:0,opacity:1,scale:1,duration:0.5,ease:"expo.out"}},{s + 0.1:.3f});')

    elif k == "search":
        qid = B.uid("sq")
        q = str(pn.get("query", ""))
        res = pn.get("results", [])
        t0 = (pn.get("times") or [None])[0] or s + 0.5
        dur = max(0.8, min(2.0, len(q) * 0.06))
        rows = []
        for i, r in enumerate(res):
            r = r if isinstance(r, dict) else {"title": r}
            rid = B.uid("sr")
            sub = f'<div class="srch-rs mg-sub">{_e(r["sub"])}</div>' if r.get("sub") else ""
            rows.append(f'<div class="srch-res mg-card" id="{rid}"><div class="srch-rt mg-ink">{_e(r["title"])}</div>{sub}</div>')
            tw(f'tl.fromTo("#{rid}",{{y:60,opacity:0}},{{y:0,opacity:1,duration:0.4,ease:"expo.out"}},{t0 + dur + 0.3 + i * 0.25:.3f});')
        body = (f'<div class="srch"><div class="srch-bar"><span style="font-size:52px">🔍</span><div class="srch-q" id="{qid}"></div></div>'
                f'{"".join(rows)}</div>')
        tw(f'(function(){{const o={{n:0}},full={json.dumps(q)};tl.to(o,{{n:full.length,duration:{dur:.2f},ease:"none",onUpdate:function(){{'
           f'document.getElementById("{qid}").textContent=full.slice(0,Math.round(o.n));}}}},{t0:.3f});}})();')

    elif k == "phone":
        items = pn.get("items", [])
        times = _times(pn, len(items), s, 0.5)
        pid = B.uid("ph")
        rows = []
        for i, it in enumerate(items):
            rid = B.uid("pi")
            rows.append(f'<div class="ph-item" id="{rid}"><div class="ph-badge"></div><span>{_e(it)}</span></div>')
            tw(f'tl.fromTo("#{rid}",{{x:200,opacity:0}},{{x:0,opacity:1,duration:0.45,ease:"expo.out"}},{times[i]:.3f});')
        body = (f'<div class="phone" id="{pid}"><div class="ph-notch"></div><div class="ph-head">{_e(pn.get("title", "App"))}</div>'
                f'{"".join(rows)}</div>')
        tw(f'tl.fromTo("#{pid}",{{y:160,opacity:0,rotation:4}},{{y:0,opacity:1,rotation:0,duration:0.6,ease:"expo.out"}},{s + 0.1:.3f});')

    return f'<div class="content" id="{cid}" style="{box}">{title}<div>{body}</div></div>'
