"""Shared look of the local web pages (Studio + style picker): fonts, light/dark colour tokens, base components,
and the theme switch. Pages put UI_HEAD inside <head> (inline: the pages' CSP allows inline styles only) and
UI_TOGGLE where the switch should sit. Fonts are served by the page server from /ui/fonts/ (local files only).
"""
from __future__ import annotations

from pathlib import Path

import ve

# served at /ui/fonts/<name>: the only files the route can return
FONT_FILES = {
    "Inter.ttf": ve.FONTS / "Inter.ttf",
    "Bricolage.ttf": ve.ROOT / "assets" / "fonts" / "kits" / "BricolageGrotesque-opsz-wdth-wght.ttf",
    "Mono.woff2": ve.FONTS / "JetBrainsMono-Regular.woff2",
    "Nastaliq.ttf": ve.FONTS / "NotoNastaliqUrdu.ttf",
}


def font_path(name: str) -> Path | None:
    f = FONT_FILES.get(name)
    return f if f and f.is_file() else None


UI_CSS = r"""
@font-face{font-family:"UI";src:url(/ui/fonts/Inter.ttf);font-weight:100 900;font-display:swap}
@font-face{font-family:"Display";src:url(/ui/fonts/Bricolage.ttf);font-weight:200 800;font-display:swap}
@font-face{font-family:"UIMono";src:url(/ui/fonts/Mono.woff2);font-display:swap}
@font-face{font-family:"Nastaliq";src:url(/ui/fonts/Nastaliq.ttf);font-display:swap}
:root{color-scheme:dark;
 --bg:#0b0d12;--bg2:#0f1218;--card:#141821;--card2:#1a1f2a;--line:#252b38;--line2:#323a4a;
 --txt:#eef1f6;--dim:#97a0b3;--faint:#5f687b;
 --acc:#ffc53d;--acc2:#ff8a3d;--on-acc:#1b1300;--acc-soft:#ffc53d1f;
 --ok:#34d399;--ok-soft:#34d3991f;--ok-ink:#a7f3d0;--cut:#f87171;--cut-soft:#f871711a;--warn:#fbbf24;--warn-soft:#fbbf241f;
 --shadow:0 1px 0 #ffffff08 inset,0 18px 50px #00000059;--ring:0 0 0 3px #ffc53d55;
 --glass:rgba(11,13,18,.78);--r:16px;--r2:12px}
:root[data-theme=light]{color-scheme:light;
 --bg:#f5f6f8;--bg2:#eef0f4;--card:#ffffff;--card2:#f6f7fa;--line:#e2e6ee;--line2:#cfd5e0;
 --txt:#11151d;--dim:#5a6375;--faint:#9aa2b2;
 --acc:#f2a900;--acc2:#ff6a1a;--on-acc:#1b1300;--acc-soft:#f2a9001f;
 --ok:#0f9f6e;--ok-soft:#0f9f6e14;--ok-ink:#0b6b4b;--cut:#dc3b3b;--cut-soft:#dc3b3b12;--warn:#b7791f;--warn-soft:#b7791f14;
 --shadow:0 1px 2px #0f172a0f,0 12px 34px #0f172a14;--ring:0 0 0 3px #f2a90055;--glass:rgba(245,246,248,.82)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--txt);font:15px/1.55 UI,system-ui,"Segoe UI",sans-serif;
 -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
body::before{content:"";position:fixed;inset:-20% -10% auto auto;width:60vw;height:60vw;max-width:900px;max-height:900px;pointer-events:none;z-index:0;
 background:radial-gradient(closest-side,var(--acc-soft),transparent 70%);filter:blur(10px)}
h1,h2,h3,.display{font-family:Display,UI,sans-serif;letter-spacing:-.02em}
a{color:inherit}
button,input,select,textarea{font:inherit;color:inherit}
:focus-visible{outline:none;box-shadow:var(--ring)!important;border-radius:10px}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--acc);color:var(--on-acc);border:0;
 padding:11px 20px;border-radius:12px;font-weight:700;font-size:15px;cursor:pointer;text-decoration:none;
 box-shadow:0 6px 18px -6px var(--acc);transition:transform .12s,filter .12s,box-shadow .12s;white-space:nowrap}
.btn:hover{filter:brightness(1.06);transform:translateY(-1px)}.btn:active{transform:none}
.btn.ghost{background:var(--card);color:var(--txt);border:1px solid var(--line2);box-shadow:none}
.btn.ghost:hover{border-color:var(--acc)}
.btn.go{background:var(--ok);color:#04110b;box-shadow:0 6px 18px -6px var(--ok)}
.btn:disabled{opacity:.4;cursor:default;transform:none;filter:none}
input,select,textarea{background:var(--card);border:1px solid var(--line2);border-radius:12px;padding:10px 12px;transition:border-color .12s}
input:focus,select:focus,textarea:focus{border-color:var(--acc)}
.muted{color:var(--dim)}
.chip{display:inline-flex;align-items:center;gap:6px;background:var(--card2);border:1px solid var(--line);color:var(--dim);border-radius:999px;padding:4px 12px;font-size:12.5px;margin:2px 4px 2px 0}
.tag{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;background:var(--card2);color:var(--dim);margin-top:10px}
.tag.ready{background:var(--ok-soft);color:var(--ok)}.tag.warn{background:var(--warn-soft);color:var(--warn)}
.tag::before{content:"";width:6px;height:6px;border-radius:50%;background:currentColor}
.themebtn{display:inline-grid;place-items:center;width:40px;height:40px;border-radius:12px;border:1px solid var(--line2);background:var(--card);cursor:pointer;flex:none;color:var(--txt)}
.themebtn:hover{border-color:var(--acc)}.themebtn svg{width:19px;height:19px}
.themebtn .sun{display:none}:root[data-theme=light] .themebtn .sun{display:block}:root[data-theme=light] .themebtn .moon{display:none}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-thumb{background:var(--line2);border-radius:10px;border:2px solid var(--bg)}
::-webkit-scrollbar-track{background:transparent}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""

UI_JS = r"""
(function(){const k="ve-theme",r=document.documentElement;
 const pick=()=>localStorage.getItem(k)||(matchMedia("(prefers-color-scheme: light)").matches?"light":"dark");
 const set=t=>{r.dataset.theme=t};set(pick());
 window.toggleTheme=()=>{const t=r.dataset.theme=="light"?"dark":"light";localStorage.setItem(k,t);set(t)};
 addEventListener("storage",e=>{if(e.key==k)set(pick())});
 matchMedia("(prefers-color-scheme: light)").addEventListener("change",()=>{if(!localStorage.getItem(k))set(pick())});})();
"""

UI_HEAD = (f"<style>{UI_CSS}</style><script>{UI_JS}</script>"
           '<meta name="color-scheme" content="dark light">')

UI_TOGGLE = ('<button class="themebtn" type="button" onclick="toggleTheme()" title="Light / dark mode" aria-label="Switch light or dark mode">'
             '<svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
             '<svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">'
             '<circle cx="12" cy="12" r="4.2"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')
