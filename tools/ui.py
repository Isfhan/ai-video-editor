"""Shared look of the local web pages (Studio + style picker): fonts, light/dark colour tokens, base components,
and the theme switch. Pages put UI_HEAD inside <head> (inline: the pages' CSP allows inline styles only) and
UI_TOGGLE where the switch should sit. Fonts are served by the page server from /ui/fonts/ (local files only).

Design: "the edit bay". Night (dark) is a deep indigo suite, day (light) a cool paper white. One action colour,
the red of a camera's tally light; five clip colours (one per Studio step) used only on the timeline track.
One type family (Bricolage Grotesque, condensed and heavy for titles), mono only for timecodes.
"""
from __future__ import annotations

from pathlib import Path

import ve

# served at /ui/fonts/<name>: the only files the route can return
FONT_FILES = {
    "Bricolage.ttf": ve.ROOT / "assets" / "fonts" / "kits" / "BricolageGrotesque-opsz-wdth-wght.ttf",
    "Mono.woff2": ve.FONTS / "JetBrainsMono-Regular.woff2",
    "Nastaliq.ttf": ve.FONTS / "NotoNastaliqUrdu.ttf",
}


def font_path(name: str) -> Path | None:
    f = FONT_FILES.get(name)
    return f if f and f.is_file() else None


UI_CSS = r"""
@font-face{font-family:"Brico";src:url(/ui/fonts/Bricolage.ttf);font-weight:200 800;font-stretch:75% 100%;font-display:swap}
@font-face{font-family:"TC";src:url(/ui/fonts/Mono.woff2);font-display:swap}
@font-face{font-family:"Nastaliq";src:url(/ui/fonts/Nastaliq.ttf);font-display:swap}
:root{color-scheme:dark;
 --bg:#17142c;--panel:#211d3d;--panel2:#2a2550;--rule:#37315e;--rule2:#4b4479;
 --txt:#f2f0ff;--dim:#aea8d3;--faint:#777199;
 --tally:#ff5470;--on-tally:#1d0710;--tally-soft:#ff547024;
 --ok:#3ddc97;--ok-soft:#3ddc971f;--cut:#ff8597;--cut-soft:#ff547014;--warn:#ffc65c;--warn-soft:#ffc65c1c;
 --c1:#7b93ff;--c2:#2fd3bd;--c3:#c78fff;--c4:#ffbf3c;--c5:#ff5470;--on-clip:#151229;
 --lift:0 1px 0 #ffffff0d inset,0 10px 30px -18px #000;--ring:0 0 0 3px #ff547070;--glass:rgba(23,20,44,.88);--scrim:rgba(10,8,24,.72)}
:root[data-theme=light]{color-scheme:light;
 --bg:#f7f6fc;--panel:#ffffff;--panel2:#f0eef8;--rule:#e2dff0;--rule2:#c8c3dd;
 --txt:#1a1730;--dim:#5b5680;--faint:#9a95b6;
 --tally:#d92646;--on-tally:#ffffff;--tally-soft:#d9264614;
 --ok:#0e8a5e;--ok-soft:#0e8a5e14;--cut:#c41d39;--cut-soft:#d926460d;--warn:#9a5b00;--warn-soft:#f5a62318;
 --c1:#5b78f5;--c2:#14b8a6;--c3:#a96bf0;--c4:#f5a623;--c5:#e8435f;--on-clip:#14112a;
 --lift:0 1px 2px #1a173010,0 8px 24px -16px #1a173040;--ring:0 0 0 3px #d9264650;--glass:rgba(247,246,252,.9);--scrim:rgba(26,23,48,.45)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--txt);font:400 15.5px/1.6 Brico,system-ui,"Segoe UI",sans-serif;
 -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
h1,h2,h3{font-family:Brico,sans-serif;font-stretch:78%;font-weight:760;letter-spacing:-.005em;line-height:1.05}
b,strong{font-weight:650}
a{color:inherit}
button,input,select,textarea{font:inherit;color:inherit}
:focus-visible{outline:none;box-shadow:var(--ring)!important}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--tally);color:var(--on-tally);border:1px solid transparent;
 padding:10px 18px;border-radius:10px;font-weight:650;font-size:15px;cursor:pointer;text-decoration:none;white-space:nowrap;transition:filter .12s}
.btn:hover{filter:brightness(1.08)}
.btn.ghost{background:transparent;color:var(--txt);border-color:var(--rule2)}
.btn.ghost:hover{border-color:var(--tally);filter:none}
.btn.big{padding:14px 26px;font-size:16.5px;border-radius:12px}
.btn:disabled{opacity:.38;cursor:default;filter:none}
input,select,textarea{background:var(--panel);border:1px solid var(--rule2);border-radius:10px;padding:9px 12px}
input:focus,select:focus,textarea:focus{border-color:var(--tally);outline:none}
.muted{color:var(--dim)}
.tc{font-family:TC,ui-monospace,monospace;font-size:12.5px;letter-spacing:0}
.tag{display:inline-flex;align-items:center;gap:7px;font-size:13px;color:var(--dim);margin-top:8px}
.tag::before{content:"";width:7px;height:7px;border-radius:50%;background:var(--faint);flex:none}
.tag.ready::before{background:var(--ok)}.tag.warn::before{background:var(--warn)}
.themebtn{display:inline-grid;place-items:center;width:38px;height:38px;border-radius:10px;border:1px solid var(--rule2);background:transparent;cursor:pointer;flex:none;color:var(--txt)}
.themebtn:hover{border-color:var(--tally)}.themebtn svg{width:18px;height:18px}
.themebtn .sun{display:none}:root[data-theme=light] .themebtn .sun{display:block}:root[data-theme=light] .themebtn .moon{display:none}
::-webkit-scrollbar{width:10px;height:10px}::-webkit-scrollbar-thumb{background:var(--rule2);border-radius:10px;border:2px solid var(--bg)}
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

UI_TOGGLE = ('<button class="themebtn" type="button" onclick="toggleTheme()" title="Light or dark mode" aria-label="Switch between light and dark mode">'
             '<svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>'
             '<svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">'
             '<circle cx="12" cy="12" r="4.2"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg></button>')
