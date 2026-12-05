"""Studio: the whole edit as simple steps in the browser (same local server as the style picker, 127.0.0.1:3003).

    ve.py studio <project>                 open the studio page for a project
    ve.py studio <project> --say "text"    tell the user what the agent is doing (shown on top of the page)
    ve.py studio <project> --wait          wait for the user's next action and print it as JSON lines:
                                            transcript_edited, cut_edited, style_chosen, feedback, approve_render
    ve.py studio <project> --events        print the actions not read yet (no waiting)

Steps on the page: 1 Video, 2 Transcript & cut (edit words, click lines to keep/cut), 3 Style & look (the picker),
4 Preview & changes (snapshots / preview, ask for changes, approve), 5 Final video.
Edits made on the page are applied directly to work/<project>/transcript.json and edl.json; every action is also
logged in work/<project>/studio_events.jsonl so any AI agent can react to it.
"""
from __future__ import annotations

import json
import re
import socket
import sys
import time
from pathlib import Path

import ve

WORK, OUT, RAW = ve.WORK, ve.OUT, ve.RAW


# ------------------------------------------------------------------------------------------------- events
def _events_file(project: str) -> Path:
    return WORK / project / "studio_events.jsonl"


def log_event(project: str, kind: str, data=None):
    f = _events_file(project)
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "type": kind, "data": data}, ensure_ascii=False) + "\n")


def read_new_events(project: str) -> list:
    f, pos_f = _events_file(project), WORK / project / "studio_events.pos"
    if not f.exists():
        return []
    pos = int(pos_f.read_text()) if pos_f.exists() else 0
    lines = f.read_text(encoding="utf-8").splitlines()
    pos_f.write_text(str(len(lines)))
    return [json.loads(x) for x in lines[pos:] if x.strip()]


def say(project: str, text: str):
    f = WORK / project / "studio_status.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"text": text[:300], "t": time.time()}, ensure_ascii=False), encoding="utf-8")


# ------------------------------------------------------------------------------------------------- state
def _latest(paths) -> Path | None:
    paths = [p for p in paths if p.is_file()]
    return max(paths, key=lambda p: p.stat().st_mtime) if paths else None


def snapshot_sheet(project: str) -> Path | None:
    wd = WORK / project
    return _latest(list((wd / "hf" / ".hyperframes" / "artifacts" / "snapshots").glob("*/contact-sheet.jpg"))
                   + [wd / "film" / "stills" / "sheet.jpg"])


def snapshot_frames(project: str) -> list:
    """The single frames of the newest snapshot run (shown as tiles)."""
    sheet = snapshot_sheet(project)
    if not sheet or sheet.name != "contact-sheet.jpg":
        return []
    return sorted(sheet.parent.glob("frame-*.png"))[:12]


def final_video(project: str) -> Path | None:
    import parts
    return _latest([parts.final_path(project), parts.final_path(project, "film")])


def _part_index(project: str, name: str):
    """'p2/snap/frame-1.png' -> ('<project>-part2', 'snap/frame-1.png') for the parts of a split video."""
    import parts
    if name.startswith("p") and "/" in name:
        i, rest = name[1:].split("/", 1)
        if i.isdigit():
            pn = parts.part_name(project, int(i))
            if pn in parts.parts_of(project):
                return pn, rest
    return None, name


def preview_video(project: str) -> Path | None:
    p = WORK / project / "film" / "preview.mp4"
    return p if p.exists() else None


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.2)
        return s.connect_ex(("127.0.0.1", port)) == 0


def state(project: str) -> dict:
    wd = WORK / project
    j = lambda p: ve.load_json(p) if p.exists() else None  # noqa: E731
    tr, edl, choice = j(wd / "transcript.json"), j(wd / "edl.json"), j(wd / "style_choice.json")
    st = j(wd / "studio_status.json") or {}
    clips = [c.name for c in ve.project_clips(project)] if (RAW / project).is_dir() else []
    info = None
    if (wd / "source.mp4").exists():
        try:
            i = ve.probe(wd / "source.mp4")
            info = {"duration": round(i["duration"], 1), "width": i["width"], "height": i["height"]}
        except Exception:  # noqa: BLE001
            pass
    lines = []
    if tr:
        keep = [(s["start"], s["end"]) for s in (edl or {}).get("segments", [])] if edl else None
        for i, s in enumerate(tr.get("segments", [])):
            d = max(0.01, s["end"] - s["start"])
            kept = True if keep is None else sum(max(0, min(e, s["end"]) - max(b, s["start"])) for b, e in keep) / d > 0.5
            lines.append({"i": i, "s": round(s["start"], 2), "e": round(s["end"], 2), "text": s["text"].strip(), "keep": kept})
    import parts
    sp = parts.split_info(project)
    split = None
    if edl and tr:
        try:
            sug = parts.plan(project) if edl["kept_duration"] > parts.max_part() else {"parts": 1, "lengths": [edl["kept_duration"]]}
            split = {"max": parts.max_part(), "suggested": sug["parts"], "suggested_lengths": sug["lengths"],
                     "chosen": sp["parts"] if sp else None, "lengths": sp["lengths"] if sp else []}
        except Exception:  # noqa: BLE001
            pass
    plist = []
    for pn in parts.parts_of(project):
        i = parts.part_info(pn)["index"]
        pe = j(WORK / pn / "edl.json") or {}
        f, pv, sn = final_video(pn), preview_video(pn), snapshot_frames(pn)
        plist.append({"i": i, "name": pn, "kept": round(pe.get("kept_duration", 0), 1),
                      "snaps": [f"/media/p{i}/snap/{x.name}?{int(x.stat().st_mtime)}" for x in sn],
                      "preview_video": f"/media/p{i}/preview.mp4?{int(pv.stat().st_mtime)}" if pv else "",
                      "final": f"/media/p{i}/final.mp4?{int(f.stat().st_mtime)}" if f else "", "final_name": f.name if f else ""})
    if sp and sp.get("parts", 1) > 1:
        for l in lines:
            l["part"] = next((k for k, (a, b) in enumerate(sp["ranges"], 1) if l["s"] < b), len(sp["ranges"]))
    sheet, fin, prev = snapshot_sheet(project), final_video(project), preview_video(project)
    prog = wd / "progress.txt"
    feedback = [e for e in (json.loads(x) for x in _events_file(project).read_text(encoding="utf-8").splitlines() if x.strip())
                if e["type"] in ("feedback", "approve_render")] if _events_file(project).exists() else []
    approved = bool(feedback) and feedback[-1]["type"] == "approve_render"
    steps = {
        "video": "done" if info else ("ready" if clips else "todo"),
        "transcript": "done" if tr else "todo",
        "style": "done" if choice else "todo",
        "preview": "done" if approved else ("ready" if (sheet or prev or _port_open(3002) or any(p["snaps"] or p["preview_video"] for p in plist)) else "todo"),
        "final": "done" if (all(p["final"] for p in plist) if plist else fin) else "todo",
    }
    return {"project": project, "status": st.get("text", ""), "status_age": round(time.time() - st.get("t", 0)) if st else None,
            "clips": clips, "info": info, "lines": lines,
            "rtl": (tr or {}).get("language") in ("ur", "ar", "fa", "he", "ps", "sd", "yi"), "kept": round(edl["kept_duration"], 1) if edl else None,
            "choice": choice, "mode": (choice or {}).get("mode", "edit"), "steps": steps,
            "sheet": f"/media/sheet.jpg?{int(sheet.stat().st_mtime)}" if sheet else "",
            "snaps": [f"/media/snap/{f.name}?{int(f.stat().st_mtime)}" for f in snapshot_frames(project)],
            "preview_video": f"/media/preview.mp4?{int(prev.stat().st_mtime)}" if prev else "",
            "final": f"/media/final.mp4?{int(fin.stat().st_mtime)}" if fin else "", "final_name": fin.name if fin else "",
            "live_preview": "http://127.0.0.1:3002/" if _port_open(3002) else "",
            "progress": prog.read_text(encoding="utf-8").strip()[-200:] if prog.exists() else "",
            "feedback": feedback[-12:], "split": split, "parts": plist}


# ------------------------------------------------------------------------------------------------- actions
def save_transcript(project: str, edits: dict) -> int:
    wd = WORK / project
    tr = ve.load_json(wd / "transcript.json")
    n = 0
    for k, text in edits.items():
        i = int(k)
        text = " ".join(str(text).split())[:2000]
        if 0 <= i < len(tr["segments"]) and text and text != tr["segments"][i]["text"].strip():
            ve._retime(tr["segments"][i], text)
            n += 1
    if n:
        ve.save_json(wd / "transcript.json", tr)
        ve.write_transcript_txt(tr, wd / "transcript.txt")
        log_event(project, "transcript_edited", {"lines": sorted(int(k) for k in edits)})
    return n


def save_cut(project: str, keep: dict) -> float:
    wd = WORK / project
    tr, edl = ve.load_json(wd / "transcript.json"), ve.load_json(wd / "edl.json")
    segs = [[s["start"], s["end"]] for s in edl["segments"]]
    on, off = [], []
    for k, v in keep.items():
        s = tr["segments"][int(k)]
        (on if v else off).append((s["start"], s["end"]))
    if off:
        segs = ve.subtract_ranges(segs, off)
    if on:
        segs = ve.merge_ranges(segs + [list(r) for r in on], gap=0.0)
    segs = [s for s in segs if s[1] - s[0] >= 0.1]
    ve.write_edl(wd / "source.mp4", segs, edl["duration"], tr, edl.get("note", "") + " | studio")
    log_event(project, "cut_edited", {"keep": [int(k) for k, v in keep.items() if v], "cut": [int(k) for k, v in keep.items() if not v]})
    return round(sum(e - s for s, e in segs), 1)


def media_path(project: str, name: str) -> Path | None:
    pn, rest = _part_index(project, name)
    if pn:
        return media_path(pn, rest) if rest in ("final.mp4", "preview.mp4") or rest.startswith("snap/") else None
    wd = WORK / project
    if name == "source.mp4":
        return wd / "source.mp4"
    if name == "sheet.jpg":
        return snapshot_sheet(project)
    if name == "final.mp4":
        return final_video(project)
    if name == "preview.mp4":
        return preview_video(project)
    if name == "contact.jpg":
        return wd / "contact.jpg"
    if name.startswith("snap/"):
        f = name[5:]
        return next((p for p in snapshot_frames(project) if p.name == f), None)
    return None


def _resplit(project: str):
    """Keep the parts in step with the transcript and the cut (same number of parts)."""
    import parts
    sp = parts.split_info(project)
    if sp and sp.get("parts", 1) > 1:
        parts.apply(project, sp["parts"])


def api_post(project: str, path: str, d: dict):
    if path == "/api/transcript":
        r = {"changed": save_transcript(project, d.get("edits") or {})}
        _resplit(project)
        return r
    if path == "/api/cut":
        r = {"kept_seconds": save_cut(project, d.get("keep") or {})}
        _resplit(project)
        return r
    if path == "/api/split":
        import parts
        n = int(d.get("parts", 0))
        if not 1 <= n <= 12:
            raise ValueError("parts must be 1-12")
        p = parts.apply(project, n)
        log_event(project, "split_chosen", {"parts": p["parts"], "lengths": p["lengths"]})
        return {"parts": p["parts"], "lengths": p["lengths"]}
    if path == "/api/feedback":
        text = str(d.get("text", "")).strip()[:2000]
        if not text:
            raise ValueError("empty message")
        log_event(project, "feedback", {"text": text})
        return {"ok": True}
    if path == "/api/approve":
        log_event(project, "approve_render", {"what": "final render"})
        return {"ok": True}
    raise KeyError(path)


# ------------------------------------------------------------------------------------------------- page
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Studio - __PROJECT__</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
__UI__<style>
header.top{position:sticky;top:0;z-index:8;background:var(--glass);backdrop-filter:blur(16px) saturate(1.3);-webkit-backdrop-filter:blur(16px);border-bottom:1px solid var(--rule)}
.wrap{max-width:1180px;margin:0 auto;padding:0 clamp(14px,3vw,36px)}
.bar{display:flex;align-items:center;gap:14px;padding:14px 0 4px}
.brand{display:flex;align-items:center;gap:9px;font:760 21px/1 Brico;font-stretch:78%}
.brand svg{width:30px;height:30px;flex:none}
.proj{color:var(--dim);font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;padding-left:14px;border-left:1px solid var(--rule2)}
.fill{flex:1}
.privacy{font-size:13px;color:var(--dim)}
.track{position:relative;padding:12px 0 12px}
.ruler{height:10px;margin-bottom:6px;opacity:.9;
 background:repeating-linear-gradient(90deg,var(--rule2) 0 1px,transparent 1px 60px) left bottom/100% 10px no-repeat,
 repeating-linear-gradient(90deg,var(--rule2) 0 1px,transparent 1px 12px) left bottom/100% 4px no-repeat}
#steps{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px}
.clip{position:relative;height:52px;border-radius:8px;padding:7px 12px;cursor:pointer;display:flex;flex-direction:column;justify-content:center;overflow:hidden;
 border:1px dashed var(--rule2);color:var(--dim);background:repeating-linear-gradient(135deg,transparent 0 7px,var(--panel2) 7px 9px)}
.clip b{font-weight:650;font-size:15px;line-height:1.15;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.clip b i{font-style:normal}
.clip small{font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;opacity:.9}
.clip.done{border:1px solid transparent;background:var(--k);color:var(--on-clip)}
.clip.ready{border:1.5px solid var(--k);background:color-mix(in srgb,var(--k) 20%,var(--bg));color:var(--txt)}
.clip:hover{filter:brightness(1.07)}
.clip.on{box-shadow:0 0 0 2px var(--bg),0 0 0 4px var(--k)}
#ph{position:absolute;top:8px;bottom:6px;width:2px;margin-left:-4px;background:var(--tally);left:0;transition:left .45s cubic-bezier(.3,.7,.2,1);pointer-events:none;z-index:2}
#ph::before{content:"";position:absolute;top:0;left:-6px;border:7px solid transparent;border-top:9px solid var(--tally);border-bottom:0}
.now{display:flex;align-items:center;gap:10px 12px;flex-wrap:wrap;padding:0 0 14px;font-size:14.5px}
.dot{width:9px;height:9px;border-radius:50%;background:var(--tally);flex:none;animation:p 1.6s infinite}
.dot.idle{background:var(--faint);animation:none}
@keyframes p{50%{opacity:.25}}
#say{color:var(--dim);flex:1 1 260px;min-width:0}#say b{color:var(--txt)}
.turn{display:inline-flex;align-items:center;gap:8px;border:1.5px solid var(--tally);background:var(--tally-soft);color:var(--txt);padding:6px 14px;border-radius:999px;font-weight:650;font-size:14px;cursor:pointer}
.turn::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--tally);flex:none}
span.turn{cursor:default}
main{padding:36px 0 140px}
h2{font-size:clamp(36px,5.4vw,58px);margin:0 0 12px}
.lead{color:var(--dim);margin:0 0 28px;max-width:64ch;font-size:16.5px}.lead b{color:var(--txt)}
.panel{background:var(--panel);border:1px solid var(--rule);border-radius:14px;padding:18px;box-shadow:var(--lift)}
.sec{margin:0 0 30px}
h3{font-size:25px;margin:0 0 6px}
video,img.full{width:100%;border-radius:10px;background:#000;display:block;max-height:68vh;object-fit:contain}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.meta{color:var(--dim);margin:12px 0 0;font-size:14.5px}
.clips{margin-top:12px}.clips span{display:inline-block;background:var(--panel2);border-radius:6px;padding:2px 9px;margin:3px 4px 0 0;font-size:13.5px}
.decide{border-left:4px solid var(--tally);background:var(--panel);border-radius:4px 14px 14px 4px;padding:18px 20px;margin-bottom:28px;box-shadow:var(--lift)}
.decide p{margin:0;color:var(--dim);max-width:70ch}
.opts{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.opt{border:1.5px solid var(--rule2);background:transparent;border-radius:10px;padding:9px 14px;cursor:pointer;text-align:left;line-height:1.3}
.opt b{display:block;font-size:15px}.opt small{color:var(--dim);font-size:13px}
.opt:hover{border-color:var(--tally)}.opt.on{border-color:var(--tally);background:var(--tally-soft)}
.opt .sg{display:block;color:var(--tally);font-weight:650;font-size:12.5px}
.ed{display:grid;grid-template-columns:minmax(240px,330px) minmax(0,1fr);gap:26px;align-items:start}
.side{position:sticky;top:var(--hh,200px)}
.len{margin:14px 0 0;font-size:14px;color:var(--dim)}.len b{font:760 34px/1 Brico;font-stretch:78%;color:var(--txt);display:block;margin-top:4px}
.lines{background:var(--panel);border:1px solid var(--rule);border-radius:14px;padding:6px}
.tr{display:grid;grid-template-columns:28px 50px minmax(0,1fr);gap:10px;align-items:start;padding:6px 8px;border-radius:8px}
.tr:hover{background:var(--panel2)}
.tr .tm{color:var(--dim);line-height:2.7;cursor:pointer;background:none;border:0;padding:0;text-align:left}.tr .tm:hover{color:var(--tally)}
.tr .tx{outline:none;padding:5px 10px;border-radius:8px;border:1px solid transparent;min-height:34px}
.tr .tx[dir=rtl]{font-family:Nastaliq,Brico,sans-serif;font-size:19px;line-height:2.15}
.tr .tx:hover{border-color:var(--rule2)}.tr .tx:focus{border-color:var(--tally);background:var(--bg)}
.tr .tx.chg{border-color:var(--ok);border-style:dashed}
.tr.cut{background:var(--cut-soft)}.tr.cut .tx{text-decoration:line-through;color:var(--faint)}
.kp{appearance:none;width:22px;height:22px;margin:7px 0 0;border:2px solid var(--rule2);border-radius:6px;cursor:pointer;display:grid;place-items:center;background:var(--bg)}
.kp:checked{background:var(--ok);border-color:var(--ok)}
.kp:checked::after{content:"";width:6px;height:11px;border:solid var(--panel);border-width:0 2.5px 2.5px 0;transform:rotate(45deg) translate(-1px,-1px)}
.kp:hover{border-color:var(--tally)}
.pdiv{display:flex;align-items:center;gap:10px;padding:16px 8px 6px;font-weight:650;font-size:14.5px;color:var(--tally)}
.pdiv::after{content:"";flex:1;height:1px;background:var(--tally);opacity:.35}
.savebar{position:fixed;left:50%;bottom:18px;transform:translate(-50%,160%);transition:transform .25s;z-index:9;display:flex;gap:12px;align-items:center;
 background:var(--panel);border:1px solid var(--rule2);box-shadow:0 18px 50px -12px #0009;border-radius:14px;padding:10px 10px 10px 18px;max-width:calc(100vw - 24px)}
.savebar.on{transform:translate(-50%,0)}#dirty{font-weight:600;white-space:nowrap}
iframe{width:100%;height:min(84vh,1150px);border:1px solid var(--rule);border-radius:14px;background:var(--bg)}
.part{padding:24px 0;border-top:1px solid var(--rule)}.part:first-child{border-top:0;padding-top:0}
.part h3 .muted{font:400 16px Brico;margin-left:10px}
.snaps{display:flex;gap:10px;overflow-x:auto;padding:4px 0 8px;scroll-snap-type:x mandatory}.snaps a{scroll-snap-align:start;flex:none}
.snaps img{height:clamp(220px,36vh,340px);aspect-ratio:9/16;object-fit:cover;border-radius:10px;border:1px solid var(--rule);display:block}
.wait{display:flex;gap:12px;align-items:center;color:var(--dim)}
.sp{width:20px;height:20px;border-radius:50%;border:2.5px solid var(--rule2);border-top-color:var(--tally);animation:r 1s linear infinite;flex:none}
@keyframes r{to{transform:rotate(360deg)}}
.ask textarea{width:100%;min-height:100px;resize:vertical;margin:12px 0}
.hist{margin-top:14px}.fb{padding:10px 0;border-top:1px solid var(--rule);font-size:14.5px}.fb small{color:var(--faint);margin-left:8px}
.approve{display:flex;gap:16px 24px;align-items:center;justify-content:space-between;flex-wrap:wrap;padding:22px;border-radius:14px;border:1.5px solid var(--ok);background:var(--ok-soft)}
.approve p{margin:0;color:var(--dim)}.approve .btn{background:var(--ok);color:var(--on-ok)}
.toast{position:fixed;left:50%;transform:translateX(-50%);bottom:22px;background:var(--txt);color:var(--bg);padding:11px 18px;border-radius:12px;display:none;font-weight:600;z-index:20;max-width:calc(100vw - 32px)}
:root{--on-ok:#05140d}:root[data-theme=light]{--on-ok:#fff}
@media (max-width:960px){.ed{grid-template-columns:minmax(0,1fr)}.side{position:static}.side video{max-height:42vh}}
@media (max-width:640px){
 header.top{position:static}.privacy,.proj{display:none}
 .clip{height:48px;padding:4px 2px;align-items:center;text-align:center}.clip small{display:none}.clip b{font-size:11.5px;font-weight:600;display:flex;flex-direction:column;line-height:1.1;max-width:100%}.clip b i{font:760 17px/1 Brico;font-stretch:78%}
 main{padding-top:26px}.panel{padding:14px}
 .tr{grid-template-columns:24px 44px minmax(0,1fr);gap:7px;padding:6px 4px}
 .row .btn,.approve .btn,.approve>div{flex:1 1 100%}.opt{flex:1 1 calc(50% - 8px)}
 .savebar{left:12px;right:12px;transform:translateY(160%)}.savebar.on{transform:none}.savebar .btn{flex:1}#dirty{display:none}
}
</style></head><body>
<header class="top"><div class="wrap">
 <div class="bar"><div class="brand"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><rect x="2.5" y="7" width="20" height="18" rx="4" stroke="currentColor" stroke-width="2.4"/><path d="M22.5 13.2l6.5-3.7v13l-6.5-3.7" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/><circle cx="8.8" cy="12.6" r="2.7" style="fill:var(--tally)"/></svg>Studio</div>
 <div class="proj">__PROJECT__</div><div class="fill"></div><span class="privacy">Runs only on this computer</span>__TOGGLE__</div>
 <div class="track"><div class="ruler"></div><ol id="steps" aria-label="Steps"></ol><div id="ph"></div></div>
 <div class="now" aria-live="polite"><span class="dot" id="dot"></span><span id="say">Connecting to your agent ...</span><span id="turn"></span></div>
</div></header>
<main class="wrap"><div id="view"></div></main>
<div class="savebar" id="savebar"><span id="dirty"></span><button class="btn ghost" id="undo">Undo</button><button class="btn" id="save">Save changes</button></div>
<div class="toast" id="toast" role="status"></div>
<script>
const E=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=s=>document.querySelector(s);let S=null,cur=null,edits={},keep={};
const STEPS=[["video","Video"],["transcript","Words"],["style","Style"],["preview","Preview"],["final","Final"]];
function toast(t){const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(e._t);e._t=setTimeout(()=>e.style.display="none",3800)}
async function post(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
function fmt(s){s=Math.max(0,s);return Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0")}
function need(){if(!S.clips.length)return ["video","add your video clips"];const p=S.split;
 if(S.steps.transcript=="done"&&p&&S.kept!=null&&S.kept>p.max&&!p.chosen)return ["transcript","split into parts or keep it long?"];
 if(S.steps.transcript=="done"&&S.steps.style!="done")return ["style","pick a style"];
 if(S.steps.preview=="ready")return ["preview","watch the preview"];
 if(S.steps.final=="done")return ["final","download your video"];return null}
function sub(k){const n=need(),st=S.steps[k];if(n&&n[0]==k&&st!="done")return "Your turn";
 return st=="done"?"Done":st=="ready"?(k=="video"?"Getting ready":"Ready to watch"):"Not yet"}
function ph(){const on=document.querySelector(".clip.on");if(on)$("#ph").style.left=on.offsetLeft+"px"}
function nav(){$("#steps").innerHTML=STEPS.map((s,i)=>`<li class="clip ${S.steps[s[0]]} ${cur==s[0]?"on":""}" style="--k:var(--c${i+1})" data-k="${s[0]}" tabindex="0" role="button" ${cur==s[0]?'aria-current="step"':""}><b><i>${i+1}</i> ${s[1]}</b><small>${sub(s[0])}</small></li>`).join("");
 document.querySelectorAll(".clip").forEach(e=>{e.onclick=()=>go(e.dataset.k);e.onkeydown=v=>{if(v.key=="Enter"||v.key==" "){v.preventDefault();go(e.dataset.k)}}});
 ph();const n=need();$("#turn").innerHTML=n?(cur!=n[0]?`<button class="turn" id="tb">Your turn: ${E(n[1])}</button>`:`<span class="turn">Your turn: ${E(n[1])}</span>`):"";
 const b=$("#tb");if(b)b.onclick=()=>go(n[0]);document.documentElement.style.setProperty("--hh",($("header.top").offsetHeight+18)+"px")}
addEventListener("resize",()=>{if(S)ph()});
function go(k){cur=k;draw(true);scrollTo(0,0)}
function pickStep(){const n=need();if(n)return n[0];for(const s of STEPS)if(S.steps[s[0]]!="done")return s[0];return "final"}
function clipList(){return S.clips.length?`<div class="clips">${S.clips.map(c=>`<span>${E(c)}</span>`).join("")}</div>`:""}
function vVideo(){const i=S.info,n=S.clips.length;let h=`<h2>Your video</h2><p class="lead">${n?`${n} clip${n>1?"s":""} from <b>raw/${E(S.project)}/</b>, joined in name order. Add more clips to that folder whenever you like.`:`Put your video files in the folder <b>raw/${E(S.project)}/</b>. Your agent picks them up from there.`}</p>`;
 if(i)h+=`<div class="panel"><video controls src="/media/source.mp4" preload="metadata"></video><p class="meta">${fmt(i.duration)} long, ${i.width}×${i.height}</p>${clipList()}</div>`;
 else if(n)h+=`<div class="panel"><div class="wait"><div class="sp"></div>Your agent is joining your clips into one video.</div>${clipList()}</div>`;return h}
function splitBox(){const p=S.split;if(!p||S.kept==null||S.kept<=p.max)return "";const ch=p.chosen,top=Math.min(8,Math.max(p.suggested+2,4));
 let o=`<button class="opt ${ch==1?"on":""}" data-n="1"><b>Keep full length</b><small>One ${fmt(S.kept)} video, for YouTube</small></button>`;
 for(let n=2;n<=top;n++){const L=ch==n&&p.lengths?p.lengths:(n==p.suggested?p.suggested_lengths:null);
  o+=`<button class="opt ${ch==n?"on":""}" data-n="${n}"><b>${n} parts${n==p.suggested?'<span class="sg">suggested</span>':""}</b><small>${L?L.map(fmt).join(", "):"about "+fmt(S.kept/n)+" each"}</small></button>`}
 return `<div class="decide"><h3>${ch?(ch>1?`Split into ${ch} parts`:"Keeping the full length"):`Your video is ${fmt(S.kept)} long`}</h3><p>Reels, Shorts and TikTok take videos up to ${fmt(p.max)}. Each part ends on a full sentence and opens with “Part 1/${ch>1?ch:p.suggested}” on its title. ${ch?"You can change this at any time.":"Choose one:"}</p><div class="opts">${o}</div></div>`}
function vTranscript(){if(!S.lines.length)return `<h2>Words and cuts</h2><p class="lead">Your agent is writing down everything you say. It takes a few minutes and shows up here when it is ready.</p><div class="panel"><div class="wait"><div class="sp"></div>Listening to your video ...</div></div>`;
 return `<h2>Words and cuts</h2><p class="lead">Every line you say. <b>Click a line to fix its words</b>: they become your subtitles. <b>Untick a line to cut it</b> from the video. Click a time to hear that moment.</p>${splitBox()}
 <div class="ed"><div class="side"><div class="panel"><video id="sv" controls src="/media/source.mp4" preload="metadata"></video><p class="len">Length after cuts<b id="kept">${S.kept!=null?fmt(S.kept):"-"}</b></p></div></div>
 <div class="lines">${S.lines.map((l,k)=>(l.part&&(k==0||S.lines[k-1].part!=l.part)?`<div class="pdiv">Part ${l.part}</div>`:"")+`<div class="tr ${(keep[l.i]??l.keep)?"":"cut"}" data-i="${l.i}"><input type="checkbox" class="kp" aria-label="Keep this line" title="Ticked: stays in the video. Untick to cut it." ${(keep[l.i]??l.keep)?"checked":""}><button class="tm tc" title="Play from here">${fmt(l.s)}</button><div class="tx ${edits[l.i]!=null?"chg":""}" contenteditable="true" spellcheck="false" dir="${S.rtl?"rtl":"auto"}">${E(edits[l.i]??l.text)}</div></div>`).join("")}</div></div>`}
function changes(){let n=Object.keys(edits).length;for(const[k,v]of Object.entries(keep)){const l=S.lines.find(x=>x.i==k);if(l&&l.keep!=v)n++}return n}
function dirtyBar(){const n=cur=="transcript"?changes():0;$("#savebar").classList.toggle("on",n>0);$("#dirty").textContent=n+" unsaved change"+(n==1?"":"s")}
function bindTranscript(){document.querySelectorAll(".tr").forEach(r=>{const i=+r.dataset.i,l=S.lines.find(x=>x.i==i);
 r.querySelector(".tm").onclick=()=>{const v=$("#sv");v.currentTime=l.s;v.play()};
 const tx=r.querySelector(".tx");tx.oninput=()=>{edits[i]=tx.innerText.trim();tx.classList.add("chg");dirtyBar()};
 r.querySelector(".kp").onchange=e=>{keep[i]=e.target.checked;r.classList.toggle("cut",!e.target.checked);dirtyBar()}});
 document.querySelectorAll(".opt").forEach(b=>b.onclick=async()=>{try{const r=await post("/api/split",{parts:+b.dataset.n});toast(r.parts>1?`Split into ${r.parts} parts: ${r.lengths.map(fmt).join(", ")}`:"Keeping the full length");await load(true)}catch(e){toast("Could not split: "+e.message)}})}
$("#save").onclick=async()=>{try{let m=[];if(Object.keys(edits).length){const r=await post("/api/transcript",{edits});m.push(r.changed+" line"+(r.changed==1?"":"s")+" fixed")}
 const kk={};for(const[k,v]of Object.entries(keep)){const l=S.lines.find(x=>x.i==k);if(l&&l.keep!=v)kk[k]=v}
 if(Object.keys(kk).length){const r=await post("/api/cut",{keep:kk});m.push("the video is now "+fmt(r.kept_seconds))}
 edits={};keep={};toast(m.length?"Saved: "+m.join(", ")+". Your agent sees it.":"Nothing to save");await load(true)}catch(e){toast("Could not save: "+e.message)}};
$("#undo").onclick=()=>{edits={};keep={};draw(true)};
function vStyle(){const c=S.choice;let s="Choose what to make, then a style. For an edit you also choose colour, light, background and voice. Every option shows a preview made from your own video.";
 if(c){s=`You chose <b>${E(c.name)}</b> to ${c.mode=="film"?"turn your talk into an animated film":"edit your video"}`;
  if(c.look)s+=`, with ${E(c.look.grade)} colour, ${c.look.light?"DSLR light":"camera light"} and ${c.look.background=="none"?"your own background":E(c.look.background)+" background"}`;
  if(c.voice)s+=`. Sound: ${c.voice=="off"?"original":E(c.voice)+" voice"}`;s+=". Pick again below to change it."}
 return `<h2>Style and look</h2><p class="lead">${s}</p><iframe src="/style" title="Style picker"></iframe>`}
function hasPrev(){return !!(S.sheet||S.preview_video||S.live_preview||S.parts.some(p=>p.snaps.length||p.preview_video))}
function snaps(a){return `<div class="snaps">${a.map(u=>`<a href="${u}" target="_blank" rel="noopener"><img src="${u}" alt="Snapshot of the edit" loading="lazy"></a>`).join("")}</div>`}
function vPreview(){const pl=S.parts.length>1?"s":"",busy=S.status&&S.status_age<900;let h=`<h2>Preview</h2><p class="lead">Watch the edit. Ask for changes in your own words, or approve it and your agent makes the final video${pl}.</p>`;
 if(S.live_preview)h+=`<div class="sec row"><a class="btn" href="${S.live_preview}" target="_blank" rel="noopener">Play the full edit</a><span class="muted">Opens the live preview in a new tab.</span></div>`;
 if(S.preview_video)h+=`<div class="sec panel"><video controls src="${S.preview_video}"></video></div>`;
 if(S.snaps.length)h+=`<div class="sec"><h3>Snapshots</h3><p class="muted" style="margin:0 0 10px">Click one to see it full size.</p>${snaps(S.snaps)}</div>`;
 else if(S.sheet)h+=`<div class="sec panel"><img class="full" src="${S.sheet}" alt="Snapshots of the edit"></div>`;
 if(S.parts.length)h+=`<div class="sec">`+S.parts.map(p=>`<div class="part"><h3>Part ${p.i}<span class="muted">${fmt(p.kept)}</span></h3>`+(p.preview_video?`<video controls src="${p.preview_video}"></video>`:"")+
  (p.snaps.length?snaps(p.snaps):(p.preview_video?"":`<div class="wait">${busy?'<div class="sp"></div>':""}<span>Not built yet. Snapshots show up here when your agent has built this part.</span></div>`))+`</div>`).join("")+`</div>`;
 else if(!hasPrev())h+=`<div class="sec panel"><div class="wait"><div class="sp"></div>Your agent is designing the edit. Snapshots and the preview show up here.</div></div>`;
 h+=`<div class="sec panel ask"><h3>What should change?</h3><p class="muted" style="margin:0">For example: “bigger subtitles”, “remove the graphic at 0:20”, “warmer colours”, “use the comic style”.</p>
 <textarea id="fbt" placeholder="Write your change here"></textarea><div class="row">${S.parts.length?`<select id="fbp" aria-label="Which part"><option value="">All parts</option>${S.parts.map(p=>`<option value="${p.i}">Part ${p.i}</option>`).join("")}</select>`:""}<button class="btn ghost" id="fbs">Send to your agent</button></div>
 ${S.feedback.length?`<div class="hist">${S.feedback.slice().reverse().map(f=>`<div class="fb">${f.type=="approve_render"?"<b>Approved for the final video</b>":E(f.data.text)}<small>${E(f.t)}</small></div>`).join("")}</div>`:""}</div>
 <div class="approve"><div><h3>Happy with it?</h3><p>${hasPrev()?`Your agent makes the final video${pl} next.`:"You can approve once there is something to watch."}</p></div><button class="btn big" id="ap" ${hasPrev()?"":"disabled"}>Looks good, make the final video${pl}</button></div>`;return h}
function bindPreview(){const b=$("#fbs");if(b)b.onclick=async()=>{let t=$("#fbt").value.trim();if(!t){$("#fbt").focus();return}const fp=$("#fbp");if(fp&&fp.value)t=`[Part ${fp.value}] `+t;
  await post("/api/feedback",{text:t});$("#fbt").value="";toast("Sent. Your agent is working on it.");load(true)};
 const a=$("#ap");if(a)a.onclick=async()=>{await post("/api/approve");toast("Approved. Your agent is making the final video.");load(true)}}
function vFinal(){const o=`output/${E(S.project)}/`;
 if(S.parts.length)return `<h2>Final videos</h2><p class="lead">${S.parts.length} parts, saved in <b>${o}</b> with a subtitle file (.srt) for each.${S.progress?" "+E(S.progress):""}</p>`+S.parts.map(p=>`<div class="part"><h3>Part ${p.i}<span class="muted">${fmt(p.kept)}</span></h3>`+
  (p.final?`<video controls src="${p.final}"></video><div class="row" style="margin-top:12px"><a class="btn" href="${p.final}" download="${E(p.final_name)}">Download part ${p.i}</a></div>`:`<p class="muted" style="margin:0">Not made yet. Your agent makes it after you approve the preview.</p>`)+`</div>`).join("");
 if(!S.final)return `<h2>Final video</h2><p class="lead">${S.progress?E(S.progress):"After you approve the preview, your agent makes the final video. It shows up here to watch and download."}</p>`;
 return `<h2>Your video is ready</h2><p class="lead">Saved as <b>${o}${E(S.final_name)}</b> with a subtitle file (.srt).</p><div class="panel"><video controls src="${S.final}"></video><div class="row" style="margin-top:14px"><a class="btn" href="${S.final}" download="${E(S.final_name)}">Download video</a><span class="muted">Want a change? Go to Preview and tell your agent.</span></div></div>`}
function draw(force){const ae=document.activeElement;if(!force&&ae&&(ae.classList.contains("tx")||(ae.id=="fbt"&&ae.value)))return nav();
 nav();const v={video:vVideo,transcript:vTranscript,style:vStyle,preview:vPreview,final:vFinal}[cur]();
 if(cur=="style"&&$("#view iframe")){const t=document.createElement("div");t.innerHTML=v;$("#view .lead").innerHTML=t.querySelector(".lead").innerHTML;return}
 const sy=scrollY;$("#view").innerHTML=v;scrollTo(0,sy);bindTranscript();bindPreview();dirtyBar()}
let lastKey="";
async function load(force){try{S=await (await fetch("/api/state")).json()}catch(e){$("#say").textContent="The studio stopped. Ask your agent to start it again.";$("#dot").classList.add("idle");return}
 if(!cur)cur=pickStep();const live=S.status&&S.status_age<=900;
 $("#say").innerHTML=S.status?`<b>Your agent:</b> ${E(S.status)}`:"Your agent is waiting for you.";$("#dot").classList.toggle("idle",!live);
 const key=JSON.stringify([S.steps,S.lines.length,S.sheet,S.final,S.preview_video,S.live_preview,S.feedback.length,S.choice,S.kept,S.split,S.parts]);
 if(force||key!=lastKey){lastKey=key;if(cur=="transcript"&&changes()&&!force){nav();return}draw(force)}else ph()}
load(true);setInterval(()=>load(false),3000);
</script></body></html>"""


def page(project: str) -> str:
    import html
    import ui
    return PAGE.replace("__UI__", ui.UI_HEAD).replace("__TOGGLE__", ui.UI_TOGGLE).replace("__PROJECT__", html.escape(project))


# ------------------------------------------------------------------------------------------------- CLI
def cmd_studio(args):
    import stylepicker
    project = ve.safe_name(args.project)
    if args.say is not None:
        say(project, args.say)
        print("status shown in the studio:", args.say)
        return
    if args.events:
        for e in read_new_events(project):
            print(json.dumps(e, ensure_ascii=False))
        return
    if args.wait:
        end = time.time() + args.timeout
        while time.time() < end:
            ev = read_new_events(project)
            if ev:
                for e in ev:
                    print(json.dumps(e, ensure_ascii=False))
                return
            time.sleep(1.5)
        print("no action from the user yet")
        return
    (WORK / project).mkdir(parents=True, exist_ok=True)
    read_new_events(project)            # only actions from now on are "new"
    url = stylepicker.start(project, args.port, not args.no_open, path="/")
    print(f"studio: {url}  (the whole edit as steps in the browser; Ctrl+click the link)")
    print(f"next: keep the user informed with  studio {project} --say \"...\"  and read their clicks with  studio {project} --wait")


def add_parsers(sub):
    p = sub.add_parser("studio", help="open the browser studio: every step of the edit, editable by the user")
    p.add_argument("project")
    p.add_argument("--say", help="status text shown to the user on top of the studio page")
    p.add_argument("--wait", action="store_true", help="wait for the user's next action on the page and print it")
    p.add_argument("--events", action="store_true", help="print the user's actions not read yet")
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--port", type=int, default=3003)
    p.set_defaults(fn=cmd_studio)
