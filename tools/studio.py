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
<style>
:root{--bg:#0f1115;--card:#171a21;--line:#2a2f3a;--txt:#e9ecf2;--dim:#9aa3b2;--acc:#ffd84d;--ok:#3ddc84;--cut:#ff6b6b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.5 system-ui,Segoe UI,sans-serif;display:grid;grid-template-columns:260px 1fr;min-height:100vh}
nav{border-right:1px solid var(--line);padding:22px 16px;position:sticky;top:0;height:100vh}
nav h1{font-size:19px;margin:0 0 2px}nav h1 b{color:var(--acc)}nav .p{color:var(--dim);font-size:13px;margin:0 0 20px;word-break:break-all}
.st{display:flex;gap:12px;align-items:center;padding:11px 12px;border-radius:12px;cursor:pointer;margin-bottom:6px;border:1px solid transparent}
.st:hover{background:var(--card)}.st.on{background:var(--card);border-color:var(--line)}
.st i{width:28px;height:28px;border-radius:50%;display:grid;place-items:center;font-style:normal;font-weight:700;font-size:13px;background:#262b35;color:var(--dim);flex:none}
.st.done i{background:var(--ok);color:#06210f}.st.ready i{background:var(--acc);color:#111}.st.on i{outline:2px solid var(--acc)}.st b{display:block;font-size:14px}.st span{color:var(--dim);font-size:12px}
main{padding:0 34px 60px;max-width:1180px;width:100%;margin:0 auto}
.agent{position:sticky;top:0;z-index:4;background:rgba(15,17,21,.95);backdrop-filter:blur(6px);padding:16px 0 12px;border-bottom:1px solid var(--line);margin-bottom:22px;display:flex;gap:12px;align-items:center}
.dot{width:10px;height:10px;border-radius:50%;background:var(--acc);box-shadow:0 0 0 0 #ffd84d88;animation:p 1.6s infinite;flex:none}.dot.idle{background:#4a5160;animation:none}
@keyframes p{70%{box-shadow:0 0 0 10px #ffd84d00}100%{box-shadow:0 0 0 0 #ffd84d00}}
h2{font-size:24px;margin:6px 0 4px}.lead{color:var(--dim);margin:0 0 18px;max-width:760px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}
.btn{background:var(--acc);color:#111;border:0;padding:11px 20px;border-radius:10px;font-weight:700;font-size:15px;cursor:pointer}
.btn.ghost{background:transparent;color:var(--txt);border:1px solid var(--line)}.btn.go{background:var(--ok);color:#06210f}.btn:disabled{opacity:.45;cursor:default}
video,img.full{width:100%;border-radius:12px;background:#000;display:block;max-height:70vh;object-fit:contain}
.row{display:flex;gap:16px;flex-wrap:wrap;align-items:center}.muted{color:var(--dim)}
.tr{display:grid;grid-template-columns:34px 58px 1fr;gap:10px;align-items:start;padding:8px 6px;border-bottom:1px solid #20242d}
.tr .tm{color:var(--dim);font:12px/2.2 ui-monospace,monospace;cursor:pointer}.tr .tm:hover{color:var(--acc)}
.tr .tx{outline:none;padding:4px 8px;border-radius:8px;border:1px solid transparent;min-height:32px}.tr .tx:focus{border-color:var(--acc);background:#11141a}
.tr .tx.ed{border-color:#3a5;}.tr.cut .tx{text-decoration:line-through;color:#6b7280}
.kp{appearance:none;width:22px;height:22px;margin:5px 0 0;border:2px solid #4a5160;border-radius:6px;cursor:pointer;display:grid;place-items:center;background:#0b0d12}
.kp:checked{background:var(--ok);border-color:var(--ok)}.kp:checked::after{content:"✓";color:#06210f;font-weight:900;font-size:14px}
.kp:hover{border-color:var(--acc)}.tr.cut{background:#1a1213}.tr.cut .tm::after{content:" cut";color:var(--cut);font-weight:700}
.sticky{position:sticky;top:76px;z-index:3}.split{display:grid;grid-template-columns:330px 1fr;gap:20px;align-items:start}
textarea{width:100%;min-height:90px;background:#0b0d12;border:1px solid var(--line);color:var(--txt);border-radius:10px;padding:12px;font:inherit}
.fb{padding:10px 12px;border-radius:10px;background:#11141a;margin-top:8px}.fb small{color:var(--dim)}
.toast{position:fixed;right:24px;bottom:24px;background:#1d3b2a;color:#c9f5da;border:1px solid #2f6b47;padding:12px 18px;border-radius:12px;display:none;font-weight:600}
iframe{width:100%;height:82vh;border:1px solid var(--line);border-radius:14px;background:#0f1115}
.snaps{display:flex;gap:12px;overflow-x:auto;padding-bottom:6px}.snaps img{height:300px;aspect-ratio:9/16;object-fit:cover;border-radius:10px;border:1px solid var(--line);display:block}
select{background:#0b0d12;color:var(--txt);border:1px solid var(--line);border-radius:10px;padding:10px 12px;font:inherit}
.pdiv{padding:10px 6px 6px;color:var(--acc);font-weight:700;font-size:13px;border-bottom:1px solid #5a4a12;letter-spacing:.04em}
.splitc{border-color:#5a4a12;background:#1c1a12}.partc h3{margin:0 0 10px;font-size:17px}
.chip{display:inline-block;background:#262b35;color:var(--dim);border-radius:999px;padding:3px 10px;font-size:12px;margin:2px 4px 2px 0}
@media(max-width:900px){body{grid-template-columns:1fr}nav{position:static;height:auto}.split{grid-template-columns:1fr}}
</style></head><body>
<nav><h1>AI Video <b>Studio</b></h1><p class="p">__PROJECT__</p><div id="steps"></div>
<p class="muted" style="font-size:12px;margin-top:22px">Your AI agent does the work; this page shows every step and lets you change things with a click. Nothing leaves your computer.</p></nav>
<main><div class="agent"><div class="dot" id="dot"></div><div><b>Your agent:</b> <span id="say">waiting ...</span></div></div><div id="view"></div></main>
<div class="toast" id="toast"></div>
<script>
const E=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=s=>document.querySelector(s);let S=null,cur=null,edits={},keep={};
const STEPS=[["video","Video","your clips"],["transcript","Words & cuts","fix words, choose what stays"],["style","Style & look","how it looks and sounds"],["preview","Preview & changes","watch, ask, approve"],["final","Final video","download"]];
function toast(t){const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(e._t);e._t=setTimeout(()=>e.style.display="none",3500)}
async function post(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error(await r.text());return r.json()}
function fmt(s){s=Math.max(0,s);return Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0")}
function nav(){ $("#steps").innerHTML=STEPS.map((s,i)=>`<div class="st ${S.steps[s[0]]} ${cur==s[0]?"on":""}" data-k="${s[0]}"><i>${S.steps[s[0]]=="done"?"✓":i+1}</i><div><b>${s[1]}</b><span>${s[2]}</span></div></div>`).join("");
 document.querySelectorAll(".st").forEach(e=>e.onclick=()=>{cur=e.dataset.k;draw(true)})}
function pickStep(){for(const s of STEPS)if(S.steps[s[0]]!="done")return s[0];return "final"}
function vVideo(){const i=S.info;return `<h2>1. Your video</h2><p class="lead">${S.clips.length} clip(s) in <b>raw/${E(S.project)}/</b>, joined in name order. Add more clips to that folder any time.</p>`+
 (i?`<div class="card"><video controls src="/media/source.mp4" preload="metadata"></video><p class="muted" style="margin:10px 0 0">${fmt(i.duration)} long · ${i.width}×${i.height}</p></div>`:
  `<div class="card"><p>${S.clips.length?"Your agent is getting the video ready ...":"No clips yet: put your video files in <b>raw/"+E(S.project)+"/</b>."}</p></div>`)+(S.clips.length?`<div class="card">${S.clips.map(c=>`<span class="chip">${E(c)}</span>`).join("")}</div>`:"")}
function splitBox(){const p=S.split;if(!p||S.kept==null||S.kept<=p.max)return "";const ch=p.chosen,n=ch>1?ch:p.suggested;
 return `<div class="card splitc"><b>Your video is ${fmt(S.kept)} long - Reels, Shorts and TikTok take up to ${fmt(p.max)}.</b>
 <p class="muted" style="margin:4px 0 12px">Split it into parts (cut at the end of a sentence, each part gets "Part 1/${n}" on its hook), or keep one long video for YouTube.</p>`+
 (ch?`<p style="margin:0 0 12px">✅ ${ch>1?`Split into <b>${ch} parts</b>: ${p.lengths.map(fmt).join(" · ")}`:"<b>Keeping the full length.</b>"}</p>`:"")+
 `<div class="row"><select id="spn">${[2,3,4,5,6,7,8].map(k=>`<option value="${k}" ${k==n?"selected":""}>${k} parts</option>`).join("")}</select>
 <button class="btn" id="spl">${ch>1?"Change the split":"Split into parts"}</button><button class="btn ghost" id="full">Keep full length</button>
 <span class="muted" style="font-size:13px">Suggested: ${p.suggested} parts of ${p.suggested_lengths.map(fmt).join(" · ")}</span></div></div>`}
function vTranscript(){if(!S.lines.length)return `<h2>2. Words & cuts</h2><p class="lead">Your agent is writing down what you say (this takes a few minutes). It shows up here when it is ready.</p>`;
 return `<h2>2. Words & cuts</h2><p class="lead">Everything you say, line by line. <b>Click a line's words to fix them</b> (they become your subtitles). <b>Ticked lines stay in the video; untick a line to cut it.</b> Click a time to hear that moment. Then press <b>Save</b>.</p>${splitBox()}
 <div class="split"><div class="sticky"><div class="card"><video id="sv" controls src="/media/source.mp4" preload="metadata"></video>
 <p class="muted" style="margin:10px 0">Video length after cuts: <b id="kept">${S.kept!=null?fmt(S.kept):"-"}</b></p><button class="btn" id="save">Save changes</button> <button class="btn ghost" id="undo">Undo</button></div></div>
 <div class="card" style="padding:6px 10px">${S.lines.map((l,k)=>(l.part&&(k==0||S.lines[k-1].part!=l.part)?`<div class="pdiv">PART ${l.part}</div>`:"")+`<div class="tr ${(keep[l.i]??l.keep)?"":"cut"}" data-i="${l.i}"><input type="checkbox" class="kp" title="Ticked = stays in the video. Untick to cut this line." ${(keep[l.i]??l.keep)?"checked":""}><div class="tm" data-s="${l.s}">${fmt(l.s)}</div><div class="tx ${edits[l.i]!=null?"ed":""}" contenteditable="true" spellcheck="false" dir="${S.rtl?"rtl":"auto"}">${E(edits[l.i]??l.text)}</div></div>`).join("")}</div></div>`}
function bindTranscript(){document.querySelectorAll(".tr").forEach(r=>{const i=+r.dataset.i,l=S.lines.find(x=>x.i==i);
 r.querySelector(".tm").onclick=()=>{const v=$("#sv");v.currentTime=l.s;v.play()};
 const tx=r.querySelector(".tx");tx.oninput=()=>{edits[i]=tx.innerText.trim();tx.classList.add("ed")};
 r.querySelector(".kp").onchange=e=>{const k=e.target.checked;keep[i]=k;r.classList.toggle("cut",!k)}});
 const sv=$("#save");if(sv)sv.onclick=async()=>{try{let m=[];if(Object.keys(edits).length){const r=await post("/api/transcript",{edits});m.push(r.changed+" line(s) fixed")}
  const kk={};for(const[k,v]of Object.entries(keep)){const l=S.lines.find(x=>x.i==k);if(l&&l.keep!=v)kk[k]=v}
  if(Object.keys(kk).length){const r=await post("/api/cut",{keep:kk});m.push("video is now "+fmt(r.kept_seconds))}
  edits={};keep={};toast(m.length?"Saved: "+m.join(", ")+". Your agent sees it.":"Nothing changed");await load(true)}catch(e){toast("Could not save: "+e.message)}};
 const u=$("#undo");if(u)u.onclick=()=>{edits={};keep={};draw(true)};
 const sp=async n=>{try{const r=await post("/api/split",{parts:n});toast(r.parts>1?`Split into ${r.parts} parts: ${r.lengths.map(fmt).join(" · ")}`:"Keeping the full length");await load(true)}catch(e){toast("Could not split: "+e.message)}};
 const sb=$("#spl");if(sb)sb.onclick=()=>sp(+$("#spn").value);const fb=$("#full");if(fb)fb.onclick=()=>sp(1)}
function vStyle(){const c=S.choice;return `<h2>3. Style & look</h2><p class="lead">Choose what to make, the style, and (for an edit) the colour, light, background and voice. Every option has a preview.</p>`+
 (c?`<div class="card row"><div>Chosen: <b>${E(c.name)}</b> · ${c.mode=="film"?"animated film":"edit my video"}${c.look?` · colour ${E(c.look.grade)} · ${c.look.light?"DSLR light":"camera light"} · background ${E(c.look.background)}`:""}${c.voice?` · ${E(c.voice)} voice`:""}</div></div>`:"")+
 `<iframe src="/style" title="Style picker"></iframe>`}
function vPreview(){let h=`<h2>4. Preview & changes</h2><p class="lead">Watch the edit. Tell your agent what to change in your own words, or approve it for the final render.</p>`;
 if(S.preview_video)h+=`<div class="card"><video controls src="${S.preview_video}"></video></div>`;
 if(S.live_preview)h+=`<div class="card row"><div style="flex:1"><b>Live preview is ready.</b> <span class="muted">Plays the full edit in your browser.</span></div><a class="btn" href="${S.live_preview}" target="_blank" rel="noopener">Open live preview</a></div>`;
 if(S.snaps.length)h+=`<div class="card"><p class="muted" style="margin:0 0 10px">Snapshots of the edit (click one to enlarge)</p><div class="snaps">${S.snaps.map(u=>`<a href="${u}" target="_blank"><img src="${u}"></a>`).join("")}</div></div>`;
 else if(S.sheet)h+=`<div class="card"><p class="muted" style="margin:0 0 10px">Snapshots of the edit</p><img class="full" src="${S.sheet}"></div>`;
 for(const p of S.parts){h+=`<div class="card partc"><h3>Part ${p.i} <span class="muted">· ${fmt(p.kept)}</span></h3>`+(p.preview_video?`<video controls src="${p.preview_video}"></video>`:"")+
  (p.snaps.length?`<div class="snaps">${p.snaps.map(u=>`<a href="${u}" target="_blank"><img src="${u}"></a>`).join("")}</div>`:(p.preview_video?"":`<p class="muted" style="margin:0">Not built yet.</p>`))+`</div>`}
 if(!S.preview_video&&!S.live_preview&&!S.sheet&&!S.parts.some(p=>p.snaps.length||p.preview_video))h+=`<div class="card"><p>Your agent is designing the edit. Snapshots and the preview show up here.</p></div>`;
 h+=`<div class="card"><b>What should change?</b><p class="muted" style="margin:4px 0 10px">For example: "bigger subtitles", "remove the graphic at 0:20", "warmer colours", "use the comic style".</p>
 <textarea id="fbt" placeholder="Write your change request ..."></textarea><div class="row" style="margin-top:12px">${S.parts.length?`<select id="fbp"><option value="">All parts</option>${S.parts.map(p=>`<option value="${p.i}">Part ${p.i}</option>`).join("")}</select>`:""}<button class="btn ghost" id="fbs">Send to agent</button><div style="flex:1"></div>
 <button class="btn go" id="ap" ${(S.sheet||S.preview_video||S.live_preview||S.parts.some(p=>p.snaps.length||p.preview_video))?"":"disabled"}>Looks good - make the final video${S.parts.length>1?"s":""}</button></div>
 ${S.feedback.slice().reverse().map(f=>`<div class="fb">${f.type=="approve_render"?"✅ <b>Approved for the final render</b>":"💬 "+E(f.data.text)} <small>· ${E(f.t)}</small></div>`).join("")}</div>`;return h}
function bindPreview(){const b=$("#fbs");if(b)b.onclick=async()=>{let t=$("#fbt").value.trim();if(!t)return;const fp=$("#fbp");if(fp&&fp.value)t=`[Part ${fp.value}] `+t;await post("/api/feedback",{text:t});$("#fbt").value="";toast("Sent - your agent works on it");load(true)};
 const a=$("#ap");if(a)a.onclick=async()=>{await post("/api/approve");toast("Approved - your agent renders the final video");load(true)}}
function vFinal(){if(S.parts.length)return `<h2>5. Final videos</h2><p class="lead">${S.parts.length} parts, saved in <b>output/${E(S.project)}/</b> (each with an .srt subtitle file).${S.progress?" "+E(S.progress):""}</p>`+
 S.parts.map(p=>`<div class="card partc"><h3>Part ${p.i} <span class="muted">· ${fmt(p.kept)}</span></h3>`+(p.final?`<video controls src="${p.final}"></video><div class="row" style="margin-top:12px"><a class="btn" href="${p.final}" download="${E(p.final_name)}">Download ${E(p.final_name)}</a></div>`:
 `<p class="muted" style="margin:0">Not rendered yet - your agent renders it after you approve the preview.</p>`)+`</div>`).join("");
 if(!S.final)return `<h2>5. Final video</h2><p class="lead">${S.progress?E(S.progress):"After you approve the preview, your agent renders the final video. It appears here."}</p>`;
 return `<h2>5. Final video 🎉</h2><p class="lead">Saved as <b>output/${E(S.project)}/${E(S.final_name)}</b> (with an .srt subtitle file).</p><div class="card"><video controls src="${S.final}"></video>
 <div class="row" style="margin-top:12px"><a class="btn" href="${S.final}" download="${E(S.final_name)}">Download</a><span class="muted">Want changes? Go to step 4 and tell your agent.</span></div></div>`}
function draw(force){if(!force&&document.activeElement&&document.activeElement.classList.contains("tx"))return;
 nav();const v={video:vVideo,transcript:vTranscript,style:vStyle,preview:vPreview,final:vFinal}[cur]();
 if(cur=="style"&&$("#view iframe"))return;const sy=scrollY;$("#view").innerHTML=v;scrollTo(0,sy);bindTranscript();bindPreview()}
let lastKey="";
async function load(force){try{S=await (await fetch("/api/state")).json()}catch(e){$("#say").textContent="the studio server stopped";return}
 if(!cur)cur=pickStep();$("#say").textContent=S.status||"ready when you are";$("#dot").classList.toggle("idle",!S.status||S.status_age>900);
 const key=JSON.stringify([S.steps,S.lines.length,S.sheet,S.final,S.preview_video,S.live_preview,S.feedback.length,S.choice,S.kept,S.split,S.parts]);
 if(force||key!=lastKey){lastKey=key;if(cur=="transcript"&&(Object.keys(edits).length||Object.keys(keep).length)&&!force){nav();return}draw(force)}else nav()}
load(true);setInterval(()=>load(false),3000);
</script></body></html>"""


def page(project: str) -> str:
    import html
    return PAGE.replace("__PROJECT__", html.escape(project))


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
