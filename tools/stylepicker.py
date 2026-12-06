"""Style picker: a local browser page where the user sees every edit style before an edit and picks one.

    ve.py pick-style <project>            start the page (127.0.0.1:3003) and open the browser
    ve.py pick-style <project> --wait     same, then wait until the user clicks "Use this style" (prints the choice)
    ve.py pick-style <project> --result   print the saved choice (work/<project>/style_choice.json)
    ve.py pick-style --stop               stop the page server

Two groups of styles:
- the 10 built-in motion-edit kits (tools/hyper.py THEMES), shown with assets/style-previews/<style>.jpg
  (made once with `styles` and committed; they are not rebuilt for each new video);
- the Lemo-Opuscar film looks (vendor/lemo-opuscar/styles/*): poster + demo film, streamed from the library's
  GitHub release only when the user presses play (nothing of the user's is uploaded).
The page first asks for the mode: "edit" (edit the footage) or "film" (an animated film from the voice only, film
looks only). It writes {style, name, mode, source} to work/<project>/style_choice.json; the agent reads it and continues.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work"
LEMO = ROOT / "vendor" / "lemo-opuscar" / "styles"
OURS_IMG = ROOT / "assets" / "style-previews"   # shipped once with the repo (not rebuilt per video)
PIDFILE = WORK / "_picker.pid"
PORT = 3003
FILMS = "https://github.com/lemomo-ai/lemo-opuscar/releases/download/films/"
NEEDS_IMAGE_GEN = {"manga-panels", "text-flash-cuts", "comic-history"}  # marked ✦ upstream

OUR_INFO = {  # name, tagline, good for (kept in step with hyper.STYLE_INFO / AGENTS.md)
    "paper": ("Paper", "Notebook paper, torn edges, tape, sticky notes, marker handwriting", "explainers, tips, storytelling"),
    "comic": ("Comic", "Halftone dots, action bursts, speech bubbles, comic lettering", "stories, fun tips, reactions"),
    "brutal": ("Bold Pop", "Bright flat colours, thick outlines, hard shadows, caps captions", "energetic tips, lists, hooks"),
    "neon": ("Neon", "Glowing pink/cyan tubes on a dark brick wall, flicker cuts", "night vibe, motivation, hype"),
    "retro": ("Retro 70s", "Cream paper, rainbow arcs, chunky groovy titles, film grain", "lifestyle, nostalgia, warm talks"),
    "blueprint": ("Blueprint", "White grid on blue, mono labels, plotted-in drawings", "how things work, systems, plans"),
    "terminal": ("Terminal", "Green monospace on black, scanlines, glitch cuts", "coding, tech, developer careers"),
    "chalk": ("Chalkboard", "Classroom slate, chalk handwriting, eraser wipes", "teaching, concepts, lessons"),
    "pixel": ("Pixel", "8-bit game UI, RPG dialogue boxes, LEVEL UP bursts", "gaming, coding, fun challenges"),
    "hero": ("Superhero", "Red & gold metal, 3D titles, sparks, smash-ins with camera shake", "motivation, big wins, success"),
}


def our_styles() -> list[dict]:
    out = []
    for slug, (name, line, uses) in OUR_INFO.items():
        img = OURS_IMG / f"{slug}.jpg"
        vid = OURS_IMG / f"{slug}.mp4"
        out.append({"slug": slug, "name": name, "line": line, "uses": uses, "group": "ours",
                    "img": f"/ours/{slug}.jpg" if img.exists() else "", "video": f"/ours/{slug}.mp4" if vid.exists() else ""})
    return out


def lemo_styles() -> list[dict]:
    out = []
    if not LEMO.exists():
        return out
    for d in sorted(LEMO.iterdir()):
        j = d / "style.json"
        if d.name.startswith("_") or not j.exists():
            continue
        try:
            s = json.loads(j.read_text(encoding="utf-8"))
        except Exception:
            continue
        look = ""
        sm = d / "STYLE.md"
        if sm.exists():
            for ln in sm.read_text(encoding="utf-8").splitlines():
                if ln.startswith("> "):
                    look = ln[2:].strip()
                    break
        out.append({"slug": d.name, "name": s.get("en", d.name), "line": look or s.get("line", ""), "story": s.get("line", ""),
                    "uses": ", ".join(s.get("uses", [])), "category": s.get("category_en", "Other"),
                    "num": s.get("num", "99"), "group": "lemo", "film": s.get("film", ""),
                    "img": f"/lemo/{d.name}/poster.jpg" if (d / "poster.jpg").exists() else "",
                    "video": FILMS + d.name + ".mp4", "start": s.get("frame_sec", 0),
                    "imagegen": d.name in NEEDS_IMAGE_GEN, "kit": (ROOT / "assets" / "kits" / f"{d.name}.json").exists()})
    out.sort(key=lambda s: (s["num"], s["slug"]))
    return out


def _js(obj) -> str:
    """JSON that is safe inside an inline <script> (no </script>, no HTML comments)."""
    return json.dumps(obj).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _html(t: str) -> str:
    import html
    return html.escape(t, quote=True)


def choice_file(project: str) -> Path:
    return WORK / project / "style_choice.json"


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Choose a Style - __PROJECT__</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
__UI__<style>
header{position:sticky;top:0;z-index:5;background:var(--bar);border-bottom:1px solid var(--sep);padding:0 clamp(14px,3vw,28px) 12px}
.hrow{display:flex;gap:14px;align-items:center;justify-content:space-between;height:52px}
h1{font-size:15px}.sub{color:var(--txt2);font-size:12px;margin:0}
.embed header{position:static;background:var(--win);border:0;padding-top:4px}.embed .hrow{display:none}
.modes{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.mode{text-align:left;background:var(--group);border:1px solid var(--sep);padding:12px 14px 12px 42px;border-radius:10px;cursor:pointer;position:relative}
.mode::before{content:"";position:absolute;left:14px;top:15px;width:16px;height:16px;border-radius:50%;background:var(--ctl);box-shadow:var(--shadow-ctl)}
.mode.on{border-color:var(--blue);box-shadow:0 0 0 1px var(--blue)}
.mode.on::before{background:radial-gradient(circle,#fff 0 3px,var(--blue) 3.5px);box-shadow:none}
.mode b{font-size:14px;display:block;margin-bottom:1px}.mode span{color:var(--txt2);font-size:12.5px}
.bar{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;align-items:center}
#q{flex:1;min-width:170px;max-width:320px;padding-left:30px;
 background:var(--ctl) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%23888' stroke-width='2.4' stroke-linecap='round'%3E%3Ccircle cx='10.5' cy='10.5' r='6.5'/%3E%3Cpath d='M15.5 15.5L21 21'/%3E%3C/svg%3E") no-repeat 10px center}
main{padding:4px clamp(14px,3vw,28px) 80px}
h2{font-size:13px;margin:26px 2px 2px}.gsub{color:var(--txt2);margin:0 2px 12px;font-size:12.5px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,220px),1fr));gap:22px 16px;margin-top:12px}
.card{cursor:pointer;border-radius:10px;padding:0;outline:none}
.thumb{position:relative;aspect-ratio:16/9;border-radius:9px;background:var(--group) center/cover no-repeat;box-shadow:0 0 0 .5px var(--sep),0 1px 3px rgba(0,0,0,.1);display:flex;align-items:center;justify-content:center;color:var(--txt3);font-size:12px}
.ours .thumb{background-size:cover;background-position:left center}
.card:hover .thumb{box-shadow:0 0 0 .5px var(--sep),0 4px 14px rgba(0,0,0,.16)}
.card:focus-visible .thumb{box-shadow:var(--focus)}
.meta{padding:8px 2px 0}.meta b{font-size:13.5px;font-weight:600}.meta p{margin:2px 0 4px;color:var(--txt2);font-size:12.5px;line-height:1.4;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.chosen .thumb{box-shadow:0 0 0 3px var(--blue)}
.chosen .thumb::after{content:"";position:absolute;top:8px;right:8px;width:22px;height:22px;border-radius:50%;box-shadow:0 1px 3px rgba(0,0,0,.3);
 background:var(--blue) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='3.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M5 12.5l4.5 4.5L19 7.5'/%3E%3C/svg%3E") no-repeat center}
.modal{position:fixed;inset:0;background:var(--scrim);display:none;align-items:center;justify-content:center;z-index:9;padding:24px}
.modal.on{display:flex}
.box{background:var(--win);border-radius:12px;max-width:1000px;width:100%;max-height:94vh;overflow:auto;box-shadow:var(--shadow-pop)}
.box video,.box img{width:100%;display:block;background:#000;max-height:60vh;object-fit:contain}
.info{padding:16px 20px;display:flex;gap:16px;align-items:flex-end;justify-content:space-between;flex-wrap:wrap;border-top:1px solid var(--sep);background:var(--bar)}
.info h3{font-size:18px}.info p{margin:4px 0 0;color:var(--txt2);max-width:64ch;font-size:13px}
.done{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--win);box-shadow:var(--shadow-pop);padding:11px 16px;border-radius:10px;display:none;z-index:10;font-size:13.5px;max-width:calc(100vw - 32px)}
.lk{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(46%,130px),1fr));gap:14px;padding:4px 20px 8px}
.lk .o{cursor:pointer}
.lk .o img{width:100%;aspect-ratio:9/16;object-fit:cover;display:block;border-radius:8px;box-shadow:0 0 0 .5px var(--sep)}
.lk .o b{display:block;padding:6px 2px 0;font-size:13px;font-weight:600}
.lk .o small{display:block;padding:1px 2px 4px;color:var(--txt2);font-size:12px;line-height:1.35}.lk .o.on img{box-shadow:0 0 0 3px var(--blue)}
.step{padding:18px 20px 6px}.step h3{font-size:15px}.step p{margin:3px 0 0;color:var(--txt2);max-width:72ch;font-size:13px}
.voice{display:flex;gap:12px;flex-wrap:wrap;padding:6px 20px 14px;align-items:center;font-size:13px}.voice audio{height:34px;max-width:100%}
@media (max-width:720px){
 .modes{grid-template-columns:1fr}
 .modal{padding:0;align-items:flex-end}.box{max-height:96vh;border-radius:12px 12px 0 0}
 .info .btn{flex:1}.info>div:last-child{width:100%}#q{max-width:none}
}
</style></head><body>
<header><div class="hrow"><div><h1>Choose a Style</h1><p class="sub">__PROJECT__</p></div>__TOGGLE__</div>
<div class="modes"><button class="mode on" data-m="edit"><b>Edit my video</b><span>Your footage stays. Cuts, subtitles, graphics and effects in the style you pick.</span></button>
<button class="mode" data-m="film"><b>Animated film</b><span>Only your voice and subtitles stay. The whole video is re-told as an animated film.</span></button></div>
<div class="bar"><div class="seg"><button class="tab on" data-g="ours">Edit Kits</button><button class="tab" data-g="lemo">Film Looks <span class="muted" id="nl"></span></button></div>
<input id="q" placeholder="Search" aria-label="Search styles"><select id="cat" aria-label="Category"></select></div></header>
<main id="main"></main>
<div class="modal" id="m"><div class="box"><div id="media"></div><div class="info"><div><h3 id="mt"></h3><p id="ml"></p><p id="mu"></p></div>
<div style="display:flex;gap:8px"><button class="btn" onclick="closeM()">Cancel</button><button class="btn primary" id="use">Use This Style</button></div></div></div></div>
<div class="modal" id="lm"><div class="box" style="max-width:1100px">
<div class="step"><h3>Colour, Light, Background and Voice</h3><p>Every picture is made from your own video. Pick one in each row, then click Done. Not sure? The first choices always look good.</p></div>
<div id="lkbody"><div class="step"><p>Making previews from your video. This takes about 20 seconds.</p></div></div>
<div class="info"><div><p id="lsum"></p></div><div style="display:flex;gap:8px"><button class="btn" onclick="$('#lm').classList.remove('on')">Back</button><button class="btn primary" id="ldone">Done</button></div></div></div></div>
<div class="done" id="done" role="status"></div>
<script>
const DATA=__DATA__, CHOSEN=__CHOSEN__;let group="ours",cur=null,mode=(CHOSEN&&CHOSEN.mode)||"edit";
const $=s=>document.querySelector(s);if(window.top!==window)document.documentElement.classList.add("embed");$("#nl").textContent=DATA.lemo.length;
const E=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const cats=[...new Set(DATA.lemo.map(s=>s.category))];
$("#cat").innerHTML='<option value="">All categories</option>'+cats.map(c=>`<option>${E(c)}</option>`).join("");
function card(s){const t=s.group=="ours"?'<span class="tag ready">Full edit: cuts, subtitles, graphics, effects</span>':
 (mode=="film"?(s.imagegen?'<span class="tag warn">Needs an image generator</span>':`<span class="tag ready">${E(s.category)}</span>`):
  s.kit?'<span class="tag ready">Full edit kit: the whole video in this look</span>':'<span class="tag warn">No edit kit yet: your agent can make one</span>');
 const th=s.img?`style="background-image:url('${E(s.img)}')"`:"";
 return `<div class="card ${s.group} ${CHOSEN&&CHOSEN.style==s.slug?'chosen':''}" data-slug="${E(s.slug)}" data-g="${E(s.group)}"><div class="thumb" ${th}>${s.img?"":"preview not built yet"}</div>
 <div class="meta"><b>${E(s.name)}</b><p>${E(s.line)}</p>${t}</div></div>`}
function render(){const q=$("#q").value.toLowerCase(),c=$("#cat").value;$("#cat").style.display=group=="lemo"?"":"none";
 let list=DATA[group].filter(s=>!q||(s.name+" "+s.line+" "+s.uses+" "+(s.category||"")+" "+s.slug).toLowerCase().includes(q));
 if(group=="lemo"&&c)list=list.filter(s=>s.category==c);let h="";
 if(group=="lemo"){if(mode=="edit"){const kl=list.filter(s=>s.kit);if(kl.length)h+=`<h2>Ready for a full edit</h2><p class="gsub">Captions, graphics, cuts and effects all in this look.</p><div class="grid">${kl.map(card).join("")}</div>`;list=list.filter(s=>!s.kit)}
 for(const k of cats){const l=list.filter(s=>s.category==k);if(l.length)h+=`<h2>${E(k)}</h2><div class="grid">${l.map(card).join("")}</div>`}}
 else h=`<h2>Edit kits</h2><p class="gsub">The fastest to build. Every effect is built in.</p><div class="grid">${list.map(card).join("")}</div>`;
 $("#main").innerHTML=h||'<p class="gsub" style="margin-top:30px">No style matches that search. Try another word, or clear the search box.</p>';
 document.querySelectorAll(".card").forEach(e=>e.onclick=()=>openM(DATA[e.dataset.g].find(s=>s.slug==e.dataset.slug)))}
function openM(s){cur=s;$("#mt").textContent=s.name;$("#ml").textContent=s.line;
 $("#mu").innerHTML=(s.uses?"Good for: "+E(s.uses):"")+(s.group=="lemo"?`<br>Demo film${s.film?" <i>"+E(s.film)+"</i>":""}${s.story?": "+E(s.story):""}. It streams from the internet, so it can take a few seconds to start.`+
  (mode=="film"?"<br><b>Animated film:</b> only your voice and subtitles stay, and every moment becomes a scene in this look. This takes the longest to build.":
  (cur&&cur.kit?"<br>Your whole edit (subtitles, graphics, cuts, effects) is made in this look.":"<br>This look has no edit kit yet: your agent makes one first, which takes longer.")):"");
 $("#media").innerHTML=s.video?`<video src="${E(s.video)}${s.start?"#t="+Number(s.start):""}" ${s.img?`poster="${E(s.img)}"`:""} controls autoplay muted playsinline></video>`:
  (s.img?`<img src="${E(s.img)}">`:'<p style="padding:30px">No preview picture yet. Ask your agent to make the style board.</p>');$("#m").classList.add("on")}
function closeM(){$("#m").classList.remove("on");$("#media").innerHTML=""}
$("#m").onclick=e=>{if(e.target.id=="m")closeM()};document.onkeydown=e=>{if(e.key=="Escape")closeM()};
let LOOK={grade:"natural",light:true,background:"none"},VOICE="studio";
async function save(extra){return fetch("/choose",{method:"POST",headers:{"Content-Type":"application/json"},
 body:JSON.stringify(Object.assign({style:cur.slug,name:cur.name,mode,source:cur.group=="ours"?"kit":"lemo-opuscar"},extra||{}))})}
function opt(row,val,img,title,sub,on){return `<div class="o ${on?"on":""}" data-row="${row}" data-v="${val}">${img?`<img src="/looks/${img}?${Date.now()}" onerror="this.style.display='none'">`:""}<b>${E(title)}</b><small>${E(sub)}</small></div>`}
async function lookStep(){$("#lm").classList.add("on");let st;
 for(let i=0;i<90;i++){st=await (await fetch("/looks/status")).json();if(st.ready||st.error)break;await new Promise(r=>setTimeout(r,2000))}
 if(!st.ready){$("#lkbody").innerHTML=`<div class="step"><p>The previews could not be made${st.error?" ("+E(st.error)+")":""}. Press Done to use the default look: natural colour, DSLR light and studio voice.</p></div>`;return}
 const G=st.grades,B=st.backgrounds;let h=`<div class="step"><h3>Colour grade</h3><p>The overall colour mood of your video.</p></div><div class="lk">`+
  G.map(g=>opt("grade",g[0],"grade_"+g[0]+".jpg",g[1],g[2],LOOK.grade==g[0])).join("")+`</div>`+
  `<div class="step"><h3>Light</h3><p>DSLR light: soft lens falloff, brighter face, smoother skin.</p></div><div class="lk">`+
  opt("light","on","grade_natural.jpg","DSLR light","Recommended",LOOK.light===true)+opt("light","off","light_off.jpg","Camera light","No extra light",LOOK.light===false)+`</div>`+
  `<div class="step"><h3>Background</h3><p>Blur or replace the room behind you. Anything but "Keep" cuts you out of every frame: about ${st.bg_minutes} min extra on this PC.</p></div><div class="lk">`+
  B.map(b=>opt("background",b[0],b[0]=="none"?"original.jpg":"bg_"+b[0]+".jpg",b[1],b[2],LOOK.background==b[0])).join("")+`</div>`+
  `<div class="step"><h3>Voice</h3><p>Studio voice removes fan / AC / traffic noise and room echo between words and makes the voice crisp. Listen to 12 seconds of your video:</p></div>`+
  `<div class="voice"><span>Before</span><audio controls src="/looks/voice_before.m4a?${Date.now()}"></audio><span>After (studio)</span><audio controls src="/looks/voice_after.m4a?${Date.now()}"></audio>
  <select id="vsel"><option value="studio">Studio voice (recommended)</option><option value="clean">Light cleanup</option><option value="off">Original sound</option></select></div>`;
 $("#lkbody").innerHTML=h;$("#vsel").value=VOICE;$("#vsel").onchange=e=>{VOICE=e.target.value;sum()};
 document.querySelectorAll("#lkbody .o").forEach(e=>e.onclick=()=>{const r=e.dataset.row,v=e.dataset.v;
  LOOK[r]=r=="light"?v=="on":v;document.querySelectorAll(`#lkbody .o[data-row="${r}"]`).forEach(x=>x.classList.toggle("on",x==e));sum()});sum()}
function sum(){$("#lsum").textContent=`Your choice: ${LOOK.grade} colour, ${LOOK.light?"DSLR":"camera"} light, ${LOOK.background=="none"?"own":LOOK.background} background, ${VOICE=="off"?"original":VOICE} voice`}
$("#ldone").onclick=async()=>{const r=await save({look:LOOK,voice:VOICE});if(r.ok){$("#lm").classList.remove("on");finish()}};
function finish(){const d=$("#done");d.innerHTML=`Chosen: ${E(cur.name)} (${mode=="film"?"animated film":"edit my video"}). Your agent carries on from here.`;d.style.display="block";
 document.querySelectorAll(".card").forEach(e=>e.classList.toggle("chosen",e.dataset.slug==cur.slug))}
$("#use").onclick=async()=>{if(mode=="edit"){closeM();return lookStep()}
 const r=await save({voice:"studio"});
 if(r.ok){closeM();const d=$("#done");d.innerHTML=`Chosen: ${E(cur.name)} (${mode=="film"?"animated film":"edit my video"}). Your agent carries on from here.`;d.style.display="block";
 document.querySelectorAll(".card").forEach(e=>e.classList.toggle("chosen",e.dataset.slug==cur.slug))}};
document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>{document.querySelectorAll(".tab").forEach(x=>x.classList.remove("on"));b.classList.add("on");group=b.dataset.g;render()});
function setMode(m){mode=m;document.querySelectorAll(".mode").forEach(x=>x.classList.toggle("on",x.dataset.m==m));
 const kt=document.querySelector('.tab[data-g="ours"]');kt.style.display=m=="film"?"none":"";
 group=m=="film"?"lemo":"ours";document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("on",x.dataset.g==group));render()}
document.querySelectorAll(".mode").forEach(b=>b.onclick=()=>setMode(b.dataset.m));
$("#q").oninput=render;$("#cat").onchange=render;setMode(mode);
</script></body></html>"""


CUR = {"project": ""}      # the project the page shows; the Studio's project menu can switch it while running


def switch_project(project: str):
    """Show another project (Studio project menu): the page, the API and the look previews follow it."""
    import threading
    if CUR["project"]:
        CUR["last"] = CUR["project"]      # "" = no project (it was deleted): the page shows the New Project screen
    CUR["project"] = project
    try:
        pid, _, port = PIDFILE.read_text().split()      # pid = the launcher's (the venv python starts a child)
        PIDFILE.write_text(f"{pid} {project or '-'} {port}")
    except Exception:  # noqa: BLE001
        pass
    _LOOKS["error"] = None
    if project:
        threading.Thread(target=_build_looks, args=(project,), daemon=True).start()


def make_handler(project: str):
    CUR["project"] = project

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _local(self) -> bool:
            """Only this computer's browser on this page: blocks DNS rebinding (Host) and other websites (Origin)."""
            host = (self.headers.get("Host") or "").lower()
            if host not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
                return False
            origin = self.headers.get("Origin")
            return origin is None or origin.lower() == f"http://{host}"

        def _send(self, code, body: bytes, ctype="text/html; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                 "img-src 'self' data:; media-src 'self' https://github.com https://*.githubusercontent.com; "
                                 "connect-src 'self'; frame-src 'self'; frame-ancestors 'self'; form-action 'none'; base-uri 'none'")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, f: Path, ctype: str):
            """Serve a file with HTTP Range support (video seeking)."""
            size = f.stat().st_size
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            if m:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with f.open("rb") as fh:
                fh.seek(start)
                left = end - start + 1
                try:
                    while left > 0:
                        chunk = fh.read(min(1 << 20, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass

        def do_GET(self):
            if not self._local():
                return self._send(403, b"forbidden", "text/plain")
            path = unquote(urlparse(self.path).path)
            project = CUR["project"]
            import studio
            if not project and path in ("/", "/studio", "/style", "/index.html"):
                return self._send(200, studio.home_page().encode("utf-8"))
            if not project and path == "/api/state":
                return self._send(200, b'{"home": true}', "application/json")
            if path in ("/", "/studio"):
                return self._send(200, studio.page(project).encode("utf-8"))
            if path == "/api/projects":
                return self._send(200, json.dumps(studio.projects(project), ensure_ascii=False).encode("utf-8"), "application/json")
            if path == "/api/state":
                return self._send(200, json.dumps(studio.state(project), ensure_ascii=False).encode("utf-8"), "application/json")
            if path.startswith("/media/"):
                f = studio.media_path(project, path[7:])
                if f is None or not f.is_file():
                    return self._send(404, b"not found", "text/plain")
                return self._file(f, {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png"}.get(f.suffix.lower(), "application/octet-stream"))
            if path in ("/style", "/index.html"):
                cf = choice_file(project)
                try:
                    chosen = _js(json.loads(cf.read_text(encoding="utf-8"))) if cf.exists() else "null"
                except Exception:  # noqa: BLE001
                    chosen = "null"
                data = _js({"ours": our_styles(), "lemo": lemo_styles()})
                import ui
                html = (PAGE.replace("__UI__", ui.UI_HEAD).replace("__TOGGLE__", ui.UI_TOGGLE).replace("__DATA__", data)
                        .replace("__CHOSEN__", chosen).replace("__PROJECT__", _html(project)))
                return self._send(200, html.encode("utf-8"))
            if path.startswith("/ui/fonts/"):
                import ui
                f = ui.font_path(path[10:])
                if f is None:
                    return self._send(404, b"not found", "text/plain")
                return self._file(f, "font/woff2" if f.suffix == ".woff2" else "font/ttf")
            if path == "/looks/status":
                return self._send(200, json.dumps(looks_status(project)).encode(), "application/json")
            base, rel = None, None
            if path.startswith("/looks/"):
                base, rel = WORK / project / "looks", path[7:]
            elif path.startswith("/ours/"):
                base, rel = OURS_IMG, path[6:]
            elif path.startswith("/lemo/"):
                base, rel = LEMO, path[6:]
            if base is not None:
                f = (base / rel).resolve()
                if base.resolve() in f.parents and f.is_file() and f.suffix.lower() in (".jpg", ".png", ".mp4", ".m4a"):
                    ctype = {".jpg": "image/jpeg", ".png": "image/png", ".mp4": "video/mp4", ".m4a": "audio/mp4"}[f.suffix.lower()]
                    return self._send(200, f.read_bytes(), ctype)
            self._send(404, b"not found", "text/plain")

        def do_POST(self):
            project = CUR["project"]
            if not project and urlparse(self.path).path not in ("/api/project/new", "/api/project/open"):
                return self._send(409, json.dumps({"error": "no project is open"}).encode(), "application/json")
            project = project or CUR.get("last", "")       # create/open from the New Project screen
            if urlparse(self.path).path == "/api/clip":  # a video file dropped on the Studio page
                if not self._local() or (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/octet-stream":
                    return self._send(403, b"forbidden", "text/plain")
                import studio
                try:
                    name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
                    r = studio.add_clip(project, name, self.rfile, int(self.headers.get("Content-Length", "0")))
                    return self._send(200, json.dumps(r).encode(), "application/json")
                except Exception as e:  # noqa: BLE001
                    self.close_connection = True
                    return self._send(400, json.dumps({"error": str(e)[:300]}).encode(), "application/json")
            if not self._local() or (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._send(403, b"forbidden", "text/plain")
            path = urlparse(self.path).path
            if path.startswith("/api/"):
                import studio
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                    d = json.loads(self.rfile.read(min(n, 200000)) or b"{}")
                    r = studio.api_post(project, path, d)
                    if isinstance(r, dict) and "open" in r:
                        switch_project(r["open"])
                    return self._send(200, json.dumps(r).encode(), "application/json")
                except KeyError:
                    return self._send(404, b"not found", "text/plain")
                except Exception as e:  # noqa: BLE001
                    return self._send(400, json.dumps({"error": str(e)[:300]}).encode(), "application/json")
            if path != "/choose":
                return self._send(404, b"not found", "text/plain")
            try:
                n = int(self.headers.get("Content-Length", "0"))
                d = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                ok = {s["slug"]: s["name"] for s in our_styles() + lemo_styles()}
                if d.get("style") not in ok:
                    raise ValueError("unknown style")
                mode = d.get("mode", "edit")
                if mode not in ("edit", "film") or (mode == "film" and d["style"] in OUR_INFO):
                    raise ValueError("an animated film needs a Lemo-Opuscar look")
                rec = {"style": d["style"], "name": ok[d["style"]], "mode": mode,
                       "source": "kit" if d["style"] in OUR_INFO else "lemo-opuscar",
                       "chosen_at": time.strftime("%Y-%m-%d %H:%M:%S")}
                if d.get("voice") in ("studio", "clean", "off"):
                    rec["voice"] = d["voice"]
                lk = d.get("look")
                if mode == "edit" and isinstance(lk, dict):
                    import look as L
                    rec["look"] = {"grade": lk.get("grade") if lk.get("grade") in L.GRADES else "natural",
                                   "light": bool(lk.get("light", True)),
                                   "background": lk.get("background") if lk.get("background") in L.BACKGROUNDS else "none"}
                cf = choice_file(project)
                cf.parent.mkdir(parents=True, exist_ok=True)
                cf.write_text(json.dumps(rec, indent=2), encoding="utf-8")
                import studio
                studio.log_event(project, "style_chosen", rec)
                self._send(200, b'{"ok":true}', "application/json")
            except Exception as e:  # noqa: BLE001
                self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")
    return H


_LOOKS = {"error": None, "busy": False}


def looks_status(project: str) -> dict:
    import look as L
    d = WORK / project / "looks"
    ready = (d / "grade_natural.jpg").exists() and (d / "voice_after.m4a").exists() and not _LOOKS["busy"]
    src = WORK / project / "source.mp4"
    mins = 0
    if src.exists():
        try:
            import ve
            edl = WORK / project / "edl.json"   # the cut length when the cut exists, else the whole video
            secs = (sum(x["end"] - x["start"] for x in json.loads(edl.read_text(encoding="utf-8"))["segments"])
                    if edl.exists() else ve.probe(src)["duration"])
            import matte
            mins = int(secs * matte.seconds_per_second() / 60) + 1
        except Exception:  # noqa: BLE001
            pass
    return {"ready": ready, "error": _LOOKS["error"], "bg_minutes": mins,
            "grades": [[k, v[0], v[1]] for k, v in L.GRADES.items() if k != "none"],
            "backgrounds": [[k, v[0], v[1]] for k, v in L.BACKGROUNDS.items() if k == "none" or (d / f"bg_{k}.jpg").exists()]}


def _build_looks(project: str):
    """Preview pictures (grades, light, backgrounds) and the voice before/after, from the user's own video."""
    d = WORK / project / "looks"
    if (d / "grade_natural.jpg").exists() and (d / "voice_after.m4a").exists():
        return
    if not (WORK / project / "source.mp4").exists() and not (ROOT / "raw" / project).is_dir():
        _LOOKS["error"] = "no video for this project yet"
        return
    _LOOKS["busy"] = True
    try:
        import argparse
        import look as L
        L.build_previews(project)
        L.cmd_voice(argparse.Namespace(project=project, at=None, dur=12.0, voice=None))
    except SystemExit as e:
        _LOOKS["error"] = str(e)[:300]
    except Exception as e:  # noqa: BLE001
        _LOOKS["error"] = str(e)[:300]
    finally:
        _LOOKS["busy"] = False


def serve(project: str, port: int = PORT):
    import threading
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if project:
        threading.Thread(target=_build_looks, args=(project,), daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(project)).serve_forever()


def _running() -> int | None:
    if not PIDFILE.exists():
        return None
    try:
        pid = int(PIDFILE.read_text().split()[0])
    except Exception:
        return None
    try:
        if os.name == "nt":
            r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
            return pid if str(pid) in r.stdout else None
        os.kill(pid, 0)
        return pid
    except Exception:
        return None


def stop():
    pid = _running()
    if pid:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        else:
            os.kill(pid, 15)
        print("style picker stopped")
    else:
        print("style picker was not running")
    PIDFILE.unlink(missing_ok=True)


def start(project: str, port: int = PORT, open_browser: bool = True, path: str = "/style") -> str:
    stop_quiet = _running()
    if stop_quiet:  # restart for this project
        stop()
    WORK.mkdir(parents=True, exist_ok=True)
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    p = subprocess.Popen([sys.executable, str(Path(__file__)), "serve", project, str(port)], cwd=str(ROOT),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         creationflags=flags, start_new_session=(os.name != "nt"))
    PIDFILE.write_text(f"{p.pid} {project or '-'} {port}")
    url = f"http://127.0.0.1:{port}{path}"
    time.sleep(0.8)
    if open_browser:
        webbrowser.open(url)
    return url


def wait(project: str, since: float, timeout: float) -> dict | None:
    cf = choice_file(project)
    end = time.time() + timeout
    while time.time() < end:
        if cf.exists() and cf.stat().st_mtime >= since:
            return json.loads(cf.read_text(encoding="utf-8"))
        time.sleep(1)
    return None


def cmd_pick_style(args):
    if args.stop:
        return stop()
    if not args.project:
        sys.exit("give the project name, e.g. pick-style my-video")
    import ve
    project = ve.safe_name(args.project)
    if args.result:
        cf = choice_file(project)
        print(cf.read_text(encoding="utf-8") if cf.exists() else "no style chosen yet")
        return
    since = time.time()
    url = start(project, args.port, not args.no_open)
    print(f"style picker: {url}  (open it in your browser; Ctrl+click the link)")
    n = len(lemo_styles())
    print(f"10 motion edit kits + {n} Lemo-Opuscar film looks" + ("" if n else " (library missing: git submodule update --init)"))
    if args.wait:
        print(f"waiting for the user to press 'Use this style' (up to {int(args.timeout)} s) ...", flush=True)
        rec = wait(project, since, args.timeout)
        print(json.dumps(rec, indent=2) if rec else "no choice yet - ask the user which style they want")


def add_parsers(sub):
    p = sub.add_parser("pick-style", help="open the style picker page in the browser (user picks the edit style)")
    p.add_argument("project", nargs="?")
    p.add_argument("--wait", action="store_true", help="wait until the user picks a style, then print it")
    p.add_argument("--timeout", type=float, default=900, help="seconds to wait with --wait (default 900)")
    p.add_argument("--result", action="store_true", help="print the saved choice")
    p.add_argument("--stop", action="store_true", help="stop the picker server")
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    p.add_argument("--port", type=int, default=PORT)
    p.set_defaults(fn=cmd_pick_style)


if __name__ == "__main__" and len(sys.argv) >= 3 and sys.argv[1] == "serve":
    serve(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else PORT)
