"""Shared look of the local web pages (Studio + style picker): fonts, light/dark colour tokens, base controls and
the theme switch. Pages put UI_HEAD inside <head> (inline: the pages' CSP allows inline styles only) and UI_TOGGLE
where the switch should sit. Fonts are served by the page server from /ui/fonts/ (local files only).

Design: a calm desktop-app look in the spirit of macOS. Neutral greys, one system-blue accent, green and red only
for meaning (kept, cut, approved). The Mac's own system font on a Mac, Inter everywhere else. Controls follow the
desktop conventions people already know: push buttons, segmented controls, checkboxes, grouped lists, sheets.
"""
from __future__ import annotations

from pathlib import Path

import ve

# served at /ui/fonts/<name>: the only files the route can return
FONT_FILES = {
    "Inter.ttf": ve.FONTS / "Inter.ttf",
    "Mono.woff2": ve.FONTS / "JetBrainsMono-Regular.woff2",
    "Nastaliq.ttf": ve.FONTS / "NotoNastaliqUrdu.ttf",
}


def font_path(name: str) -> Path | None:
    f = FONT_FILES.get(name)
    return f if f and f.is_file() else None


UI_CSS = r"""
@font-face{font-family:"InterUI";src:url(/ui/fonts/Inter.ttf);font-weight:100 900;font-display:swap}
@font-face{font-family:"TC";src:url(/ui/fonts/Mono.woff2);font-display:swap}
@font-face{font-family:"Nastaliq";src:url(/ui/fonts/Nastaliq.ttf);font-display:swap}
:root{color-scheme:light;
 --win:#ffffff;--side:#f2f2f4;--bar:#f8f8f9;--group:#f5f5f7;--ctl:#ffffff;--seg-on:#ffffff;--ctl-line:rgba(0,0,0,.15);
 --sep:rgba(0,0,0,.09);--fill:rgba(120,120,128,.14);--fill2:rgba(120,120,128,.07);--hover:rgba(0,0,0,.045);
 --txt:#1d1d1f;--txt2:#6e6e73;--txt3:#a1a1a6;
 --blue:#0071e3;--blue-txt:#0066cc;--on-blue:#ffffff;--blue-soft:rgba(0,113,227,.1);
 --green:#1f8a3b;--green-fill:#28a745;--red:#d70015;--red-soft:rgba(215,0,21,.06);--orange:#b25000;
 --shadow-ctl:0 0 0 .5px rgba(0,0,0,.12),0 1px 1.5px rgba(0,0,0,.1);
 --shadow-pop:0 0 0 .5px rgba(0,0,0,.12),0 20px 50px rgba(0,0,0,.2);
 --focus:0 0 0 3.5px rgba(0,113,227,.35);--scrim:rgba(0,0,0,.22)}
:root[data-theme=dark]{color-scheme:dark;
 --win:#1e1e1e;--side:#28282a;--bar:#252527;--group:#2a2a2c;--ctl:#3a3a3c;--seg-on:#636366;--ctl-line:rgba(255,255,255,.12);
 --sep:rgba(255,255,255,.09);--fill:rgba(120,120,128,.28);--fill2:rgba(120,120,128,.12);--hover:rgba(255,255,255,.06);
 --txt:#f5f5f7;--txt2:#a1a1a6;--txt3:#6e6e73;
 --blue:#0a72e8;--blue-txt:#4ea1ff;--on-blue:#ffffff;--blue-soft:rgba(10,132,255,.16);
 --green:#32d74b;--green-fill:#248a3d;--red:#ff6961;--red-soft:rgba(255,69,58,.08);--orange:#ffa94d;
 --shadow-ctl:0 0 0 .5px rgba(0,0,0,.5),inset 0 .5px 0 rgba(255,255,255,.12);
 --shadow-pop:0 0 0 .5px rgba(255,255,255,.12),0 24px 60px rgba(0,0,0,.55);
 --focus:0 0 0 3.5px rgba(10,132,255,.45);--scrim:rgba(0,0,0,.45)}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--win);color:var(--txt);font:400 14px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text",InterUI,"Segoe UI",system-ui,sans-serif;
 letter-spacing:-.006em;-webkit-font-smoothing:antialiased}
h1,h2,h3{font-weight:650;letter-spacing:-.015em;margin:0}
b,strong{font-weight:600}
a{color:var(--blue-txt);text-decoration:none}
button,input,select,textarea{font:inherit;color:inherit;letter-spacing:inherit}
:focus-visible{outline:none;box-shadow:var(--focus)!important}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:30px;padding:0 14px;border:0;border-radius:7px;background:var(--ctl);color:var(--txt);
 box-shadow:var(--shadow-ctl);font-size:13.5px;font-weight:500;cursor:pointer;white-space:nowrap;text-decoration:none}
.btn:active{filter:brightness(.94)}
.btn.primary{background:var(--blue);color:var(--on-blue);box-shadow:0 0 0 .5px rgba(0,0,0,.12),0 1px 1.5px rgba(0,0,0,.12)}
.btn.lg{height:36px;padding:0 20px;font-size:14.5px;border-radius:8px}
.btn:disabled{opacity:.45;cursor:default;filter:none}
.btn svg{width:15px;height:15px}
input,select,textarea{background:var(--ctl);border:0;box-shadow:var(--shadow-ctl);border-radius:7px;padding:6px 10px;min-height:30px}
textarea{line-height:1.45}
select{padding-right:28px;appearance:none;cursor:pointer;
 background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='14' viewBox='0 0 10 14'%3E%3Cpath d='M2 5l3-3 3 3M2 9l3 3 3-3' fill='none' stroke='%23888' stroke-width='1.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E");
 background-repeat:no-repeat;background-position:right 9px center}
.seg{display:inline-flex;background:var(--fill);border-radius:8px;padding:2px;gap:2px;max-width:100%;overflow-x:auto}
.seg button{border:0;background:none;padding:4px 14px;border-radius:6px;font-size:13px;font-weight:500;cursor:pointer;white-space:nowrap;color:var(--txt)}
.seg button:hover{background:var(--hover)}
.seg button.on{background:var(--seg-on);box-shadow:var(--shadow-ctl)}
.chk{appearance:none;width:16px;height:16px;min-height:0;padding:0;margin:0;border-radius:4px;background:var(--ctl);box-shadow:inset 0 0 0 1.5px rgba(128,128,128,.6);cursor:pointer;display:inline-grid;place-items:center;flex:none}
.chk:checked{background:var(--blue);box-shadow:none}
.chk:checked::after{content:"";width:4px;height:8px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg) translate(-.5px,-1px)}
.muted{color:var(--txt2)}
.tc{font-family:TC,ui-monospace,"SF Mono",Menlo,monospace;font-size:12px;letter-spacing:0;font-variant-numeric:tabular-nums}
.tag{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--txt2)}
.tag::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--txt3);flex:none}
.tag.ready::before{background:var(--green-fill)}.tag.warn::before{background:var(--orange)}
.spin{width:14px;height:14px;border-radius:50%;border:2px solid var(--fill);border-top-color:var(--txt2);animation:spin .9s linear infinite;flex:none}
@keyframes spin{to{transform:rotate(360deg)}}
.tbtn{display:inline-grid;place-items:center;width:32px;height:28px;border-radius:7px;border:0;background:transparent;cursor:pointer;flex:none;color:var(--txt2)}
.tbtn:hover{background:var(--hover);color:var(--txt)}.tbtn svg{width:17px;height:17px}
.tbtn .sun{display:none}:root[data-theme=dark] .tbtn .sun{display:block}:root[data-theme=dark] .tbtn .moon{display:none}
::-webkit-scrollbar{width:11px;height:11px}::-webkit-scrollbar-thumb{background:var(--fill);border-radius:10px;border:3px solid transparent;background-clip:content-box}
::-webkit-scrollbar-thumb:hover{background-color:var(--txt3)}::-webkit-scrollbar-track{background:transparent}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation-duration:2s!important}}
"""

UI_JS = r"""
(function(){const k="ve-theme",r=document.documentElement;
 const pick=()=>localStorage.getItem(k)||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");
 const set=t=>{r.dataset.theme=t};set(pick());
 window.toggleTheme=()=>{const t=r.dataset.theme=="dark"?"light":"dark";localStorage.setItem(k,t);set(t)};
 addEventListener("storage",e=>{if(e.key==k)set(pick())});
 matchMedia("(prefers-color-scheme: dark)").addEventListener("change",()=>{if(!localStorage.getItem(k))set(pick())});})();
"""

UI_HEAD = (f"<style>{UI_CSS}</style><script>{UI_JS}</script>"
           '<meta name="color-scheme" content="light dark">')

UI_TOGGLE = ('<button class="tbtn" type="button" onclick="toggleTheme()" title="Light or dark appearance" aria-label="Switch between light and dark appearance">'
             '<svg class="moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M20.5 13.4A8.5 8.5 0 1 1 10.6 3.5a6.6 6.6 0 0 0 9.9 9.9z"/></svg>'
             '<svg class="sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">'
             '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M2.5 12h2M19.5 12h2M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg></button>')
