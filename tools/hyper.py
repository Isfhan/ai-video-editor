"""
hyper.py - HyperFrames edit engine for ve.py (HTML + GSAP -> MP4, rendered locally by `hyperframes`).

  ve.py hyper <video> [--draft] [--start S --end E] [--snap-only]   build + check + render
  ve.py clean <video> [--all]                                         delete the video's work folder

Everything for one video lives in work/<name>/ :
  transcript.*, edl.*, fx.json, base.mp4 (cut + cleaned + upscaled), hf/ (HyperFrames project, b-roll, sfx)
Final file: output/<name>_final.mp4 (+ .srt)

fx.json - ALL TIMES ARE ORIGINAL VIDEO SECONDS (as in transcript.txt):
{
  "hook":     {"text": "Line 1\\nLine 2", "duration": 3, "y": 760},  # "y" optional: top px when a face sits at the default spot
                                         # a part of a split video gets "Part 2/3" on top ("partTag": false = off)
  "avoid":    [[x, y, w, h]],          # burned-in text/logos in the speaker video (canvas px) - kept clear in "full"
  "captionY": 1250,                     # optional caption centre (px) for full-screen speaker shots
  "layouts":  [{"start": 86, "end": 94, "type": "split", "panel": {...}}, ...],
  "callouts": [{"at": 12.3, "duration": 2.5, "text": "API Route", "emoji": "🔥"}],
  "lowerThirds": [{"at": 41.9, "duration": 4, "name": "Rabi", "title": "Software Intern"}],
  "zooms":    [{"start": 30, "end": 33, "scale": 1.2}],
  "flashes":  [{"at": 41.4}],
  "stickers": [{"at": 167.2, "duration": 2.6, "logo": "LinkedIn", "label": "Got in via LinkedIn"}]  # or "icon"/"emoji"
}
callouts may carry "logo": "Gmail" (official logo in the pill) or "emoji".
layout types : split (speaker top / panel bottom), split_reverse (panel top / speaker bottom),
               pip (panel full, speaker in rounded box; "corner": "tr"|"tl"), pip_circle (speaker bubble),
               broll (full cutaway, no speaker), card (speaker framed card + "title"),
               bg_swap (speaker cut out over the panel; text panels sit BEHIND the person)
panel kinds  : {"kind":"broll","src":"stock:<words>"|file,"label":..}
               {"kind":"list","title":..,"items":[..],"at":[times],"logos":["LinkedIn",null,..]}
               {"kind":"logo","logo":"GitHub","label":..,"sub":..}    (official logo, auto-fetched)
               {"kind":"text","text":..,"sub":..}
               {"kind":"icon","icon":"github"|"🏢","label":..,"sub":..}
               {"kind":"stat","value":5,"prefix":"","suffix":"+","label":..}
               {"kind":"compare","left":{"title":..,"items":[..]},"right":{...}}
               {"kind":"quote","text":..,"by":..}
Any panel may set "theme": "light" (white) - default black (config brand.panel_theme).
fx "theme": a style - paper, comic, brutal, neon, retro, blueprint, terminal, chalk, pixel, hero (see STYLE_INFO).
Style kits (paper, brutal, terminal, chalk) bring their own captions; "light" on a panel = the kit's alternate background.
`ve.py styles <project>` renders a style board (same demo in every style) to pick one before editing.
Legacy keys "splits" (-> split) and "brolls" (-> broll) still work.
Zone rules (no overlaps): each layout reserves fixed boxes for captions / callouts / lower-thirds / panel
content; overlays that do not fit a layout are moved or dropped (reported), then a geometric validator
and `hyperframes lint` run before rendering.
"""
from __future__ import annotations

import copy
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import ve
import stock
import mg
import vfx
import grammar

HF_VERSION = "0.9.69"
W, H = 1080, 1920
ACCENT = ve.CFG.get("brand", {}).get("accent", "#FFD400")

# Visual themes. backdrop "mesh" = animated WebGPU mesh-gradient shader (HyperFrames registry, MIT) behind panels.
THEMES = {
    # ---- "style kits": full looks with their own CSS (STYLE_CSS), captions and typography.
    # panels: "ink" = dark text on light panels | "dark" = light text on dark panels ("light" panels -> .alt variant)
    # enter: how full-screen panels arrive: "sheet" (crooked paper slide) | "slide" | "wipe" | "flicker"
    # torn: torn-paper edges on split screens | still: background pattern does not drift | click: click sfx on land
    # ul: title underline/marker that draws on (background-size height) | pip_r: corner radius of the speaker box
    # paper explainer: notebook / grid paper sheets, torn edges, tape, sticky notes, marker handwriting
    "paper":    {"accent": "#E0402F", "accent2": "#2B59C3", "on": "#1d1b17", "backdrop": "kit", "cap": "paper",
                 "grad": "#FFD84D", "stops": [], "scrim": 0, "caption": "paper", "typography": "paper",
                 "panels": "ink", "enter": "sheet", "torn": True, "still": True, "click": True, "ul": "26px", "pip_r": 40},
    # bold pop (neo-brutalism): flat bright colours, thick black outlines, hard offset shadows, punchy caps
    "brutal":   {"accent": "#FF4D8D", "accent2": "#3D7BFF", "on": "#111111", "backdrop": "kit", "cap": "brutal",
                 "grad": "#FFD23F", "stops": [], "scrim": 0, "caption": "brutal", "typography": "brutal",
                 "panels": "ink", "enter": "slide", "still": True, "click": True, "ul": "100%", "pip_r": 28},
    # terminal: hacker / coding look - phosphor green monospace on black, scanlines, inverted highlights
    "terminal": {"accent": "#39FF88", "accent2": "#FFB000", "on": "#04110a", "backdrop": "kit", "cap": "terminal",
                 "grad": "#39FF88", "stops": [], "scrim": 0, "caption": "terminal", "typography": "terminal",
                 "panels": "dark", "enter": "flicker", "still": True, "ul": "", "pip_r": 8},
    # chalkboard: classroom slate, chalk handwriting, hatched chalk fills, wooden frame around the speaker
    "chalk":    {"accent": "#FF8FB1", "accent2": "#7FD1FF", "on": "#1b2a21", "backdrop": "kit", "cap": "chalk",
                 "grad": "#FFE27A", "stops": [], "scrim": 0, "caption": "chalk", "typography": "chalk",
                 "panels": "dark", "enter": "wipe", "still": True, "ul": "26px", "pip_r": 14},
    # comic book: halftone dots, action-line bursts, speech bubbles, narration boxes, Bangers lettering
    "comic":    {"accent": "#E6392E", "accent2": "#1E6BFF", "on": "#111111", "backdrop": "kit", "cap": "comic",
                 "grad": "#FFD23F", "stops": [], "scrim": 0, "caption": "comic", "typography": "comic",
                 "panels": "ink", "enter": "pop", "still": True, "click": True, "ul": "", "pip_r": 6},
    # blueprint: engineering drawing - blue paper, white grid, mono labels, outlined numbers, plotted in
    "blueprint": {"accent": "#FFD166", "accent2": "#7FDBFF", "on": "#0d3b78", "backdrop": "kit", "cap": "blueprint",
                  "grad": "#FFD166", "stops": [], "scrim": 0, "caption": "blueprint", "typography": "blueprint",
                  "panels": "dark", "enter": "plot", "still": True, "ul": "5px", "pip_r": 0},
    # neon sign: glowing pink/cyan tubes on a dark brick wall, flickers on
    "neon":     {"accent": "#FF3EA5", "accent2": "#2DE2E6", "on": "#ffffff", "backdrop": "kit", "cap": "neon-sign",
                 "grad": "#FF3EA5", "stops": [], "scrim": 0, "caption": "neon-sign", "typography": "neon",
                 "panels": "dark", "enter": "neon", "still": True, "ul": "", "pip_r": 32},
    # retro 70s: cream paper, rainbow arcs, chunky Shrikhand titles, stacked offset shadows, groovy bounce
    "retro":    {"accent": "#E8742A", "accent2": "#2A8C82", "on": "#4A2513", "backdrop": "kit", "cap": "retro",
                 "grad": "#F2B33D", "stops": [], "scrim": 0, "caption": "retro", "typography": "retro",
                 "panels": "ink", "enter": "groovy", "still": True, "click": True, "ul": "12px", "pip_r": 60},
    # pixel: 8-bit video-game UI - RPG dialogue boxes, stepped pixel shadows, segmented HP bars
    "pixel":    {"accent": "#FFEC27", "accent2": "#FF004D", "on": "#1D2B53", "backdrop": "kit", "cap": "pixel",
                 "grad": "#FFEC27", "stops": [], "scrim": 0, "caption": "pixel", "typography": "pixel",
                 "panels": "dark", "enter": "pixel", "still": True, "click": True, "ul": "", "pip_r": 0},
    # superhero: comic-movie hero look - red & gold metal, shiny 3D titles, energy glow, smash-in with shake + bass hit
    "hero":     {"accent": "#FFC83D", "accent2": "#E2231A", "on": "#3a0600", "backdrop": "kit", "cap": "hero",
                 "grad": "#FFC83D", "stops": [], "scrim": 0, "caption": "hero", "typography": "hero",
                 "panels": "dark", "enter": "smash", "still": True, "impact": True, "ul": "", "pip_r": 12},
}
THEME = dict(THEMES["paper"])

# one-line descriptions, shown by `styles` and when asking the user which style to use
STYLE_INFO = {
    "paper": "Paper explainer - notebook paper, torn edges, tape, sticky notes, marker handwriting (default)",
    "comic": "Comic book - halftone dots, action bursts, speech bubbles, bold comic lettering",
    "brutal": "Bold Pop - bright flat colours, thick black outlines, hard shadows, punchy captions",
    "neon": "Neon sign - glowing pink/cyan tubes on a dark brick wall, flickers on",
    "retro": "Retro 70s - cream paper, rainbow arcs, chunky groovy titles, bouncy",
    "blueprint": "Blueprint - engineering drawing, white grid on blue, technical labels",
    "terminal": "Terminal - hacker / coding look, green monospace on black, scanlines",
    "chalk": "Chalkboard - classroom slate, chalk handwriting, hand-drawn boxes",
    "pixel": "Pixel - 8-bit video-game UI, RPG dialogue boxes, HP-bar charts",
    "hero": "Superhero - red & gold metal, shiny 3D titles, energy glow, smash-in with camera shake",
}


def set_theme(name: str):
    global THEME, ACCENT
    if name.startswith("lemo:") and name not in THEMES:     # a Lemo-Opuscar look as a full edit kit (tools/lemokit.py)
        import lemokit
        lemokit.register(name[5:])
    THEME = dict(THEMES.get(name, THEMES["paper"]), name=name)
    ACCENT = THEME["accent"]
    mg.UNDERLINE = THEME.get("ul") or ""


INK, STICKY, TAPE = "#1d1b17", "#FFD84D", "rgba(255,236,168,.82)"
# fractal-noise paper fibre + red title squiggle (inline SVG, no files needed)
PAPER_NOISE = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='320' height='320'>"
               "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.8' numOctaves='3' stitchTiles='stitch'/>"
               "<feColorMatrix values='0 0 0 0 .42  0 0 0 0 .35  0 0 0 0 .24  0 0 0 .32 0'/></filter>"
               "<rect width='100%' height='100%' filter='url(%23n)'/></svg>\")")
SQUIGGLE = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400 26' preserveAspectRatio='none'>"
            "<path d='M5 15 C 60 5, 115 23, 175 13 S 295 5, 395 14' fill='none' stroke='%23E0402F' stroke-width='8' "
            "stroke-linecap='round'/></svg>\")")
TAPE_CSS = f"content: ''; position: absolute; left: 50%; top: -22px; width: 150px; height: 42px; margin-left: -75px; " \
           f"background: {TAPE}; box-shadow: 0 2px 5px #0002; rotate: -3deg; z-index: 3;"
MARKER = "Marker, Nastaliq"
PAPER_CSS = f"""
#root {{ background: {PAPER_NOISE}, #efe6d2; }}
.gbg {{ background: {PAPER_NOISE}, radial-gradient(ellipse at 50% 38%, #fbf6ea 0%, #f2e9d6 68%, #e4d7bc 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important;
         background-image: linear-gradient(90deg, transparent 126px, #e0574a70 126px, #e0574a70 130px, transparent 130px),
                           repeating-linear-gradient(180deg, transparent 0 66px, #6f9fd450 66px 69px) !important; }}
.alt .gbg {{ background: {PAPER_NOISE}, linear-gradient(170deg, #fdfcf8 0%, #f3f0e6 100%) !important; }}
.alt .dots {{ background-image: repeating-linear-gradient(0deg, #8fb3dc40 0 2px, transparent 2px 60px),
                                 repeating-linear-gradient(90deg, #8fb3dc40 0 2px, transparent 2px 60px) !important; }}
.pin.sheet {{ box-shadow: 0 30px 80px #000a; }}
.pin.torn {{ background: #fbf8f0; }}
/* handwriting */
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname,
.cardtitle span, .blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name {{
  font-family: {MARKER} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0 !important; }}
.ksub, .tl-s, .qby, .srch-rs, .lttitle, .ph-item {{ font-family: Hand, Nastaliq !important; font-weight: 700 !important; }}
.ksub, .tl-s, .qby, .srch-rs {{ font-size-adjust: 0.5; }}
.ptitle, .mg-title, .kw, .stat, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h {{ color: {INK} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs {{ color: #5b5346 !important; }}
.stat, .qby {{ color: var(--accent) !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 12px 26px;
  background: {SQUIGGLE} no-repeat 0 100% / 100% 26px; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
/* paper cards: off-white, tape, a little crooked */
.mg-card, .cmpcol, .doc, .logotile, .icobox {{ position: relative; background: #fffdf7 !important; border: none !important;
  border-radius: 6px !important; box-shadow: 0 2px 0 #0000000d, 0 16px 30px #00000033 !important; }}
.mg-card::before, .cmpcol::before, .doc::before, .logotile::before, .icobox::before, .hookl::before, .pill::before,
.cardtitle span::before, .capin::before {{ {TAPE_CSS} }}
.fl-step::before {{ display: none; }}
.fl-step:nth-child(4n+1), .cmpcol:first-child, .srch-res:nth-child(odd) {{ rotate: -1.4deg; }}
.fl-step:nth-child(4n+3), .cmpcol:last-child, .srch-res:nth-child(even) {{ rotate: 1.2deg; }}
.doc {{ rotate: -1.5deg; }} .logotile {{ rotate: -4deg; }} .icobox {{ rotate: 3deg; }}
.mail, .code, .phone {{ box-shadow: 0 30px 60px #0005 !important; rotate: 1deg; }}
.srch-bar {{ border: 4px solid {INK}; box-shadow: 6px 8px 0 {INK} !important; }}
.fl-ico {{ background: {STICKY} !important; border: 5px solid {INK}; border-radius: 46% 54% 50% 50% / 52% 46% 54% 48% !important; }}
.fl-arrow {{ background: {INK} !important; }} .fl-arrow:after {{ border-top-color: {INK} !important; }}
.tl-line {{ background: #1d1b1724 !important; }} .tl-fill {{ background: var(--accent) !important; }}
.tl-dot {{ background: var(--accent) !important; box-shadow: 0 0 0 7px #fffdf7, 0 0 0 11px {INK} !important; }}
.bar-track {{ background: #1d1b1712 !important; border-radius: 6px !important; border: 3px solid {INK}; }}
.bar-fill {{ background: {STICKY}; border-radius: 3px 12px 4px 10px !important; }}
.dd-b {{ border-radius: 46% 54% 50% 50% / 52% 46% 54% 48% !important; border: 4px solid {INK}; }}
.cmph {{ color: {INK} !important; }}
.item {{ background: #fffdf7; padding: 8px 28px 8px 14px; border-radius: 6px; box-shadow: 0 2px 0 #0000000d, 0 12px 24px #0000002b; }}
.item:nth-child(even) {{ rotate: -1deg; }} .item:nth-child(odd) {{ rotate: 0.8deg; }}
.chk {{ background: transparent !important; border: 6px solid {INK}; border-radius: 46% 54% 50% 50% / 52% 46% 54% 48% !important;
        font-family: Marker !important; font-weight: 400 !important; color: {INK} !important; }}
.hlw {{ background: {STICKY} !important; border-radius: 4px 18px 6px 14px !important; rotate: -1.5deg; }}
/* overlays: sticky notes, tape, die-cut stickers */
.hookl, .pill, .cardtitle span {{ position: relative; border: none !important; border-radius: 4px !important;
  color: {INK} !important; box-shadow: 0 3px 0 #00000014, 0 18px 36px #0008 !important; }}
.pill {{ background: {STICKY} !important; rotate: -2deg; }}
.cardtitle span {{ background: {STICKY} !important; }}
.stktile {{ border-radius: 44px !important; box-shadow: 0 0 0 14px #fff, 0 22px 44px #0007 !important; rotate: -6deg; }}
.stklabel {{ background: {STICKY} !important; color: {INK} !important; border-radius: 4px !important; rotate: 2deg; }}
.ltname {{ background: #fffdf7 !important; color: {INK} !important; border-radius: 4px !important; rotate: -1.5deg; }}
.lttitle {{ background: {STICKY} !important; color: {INK} !important; border-radius: 4px !important; font-size: 50px !important; }}
.ltbar {{ background: radial-gradient(circle at 35% 35%, #ff8a7a, #b8231a) !important; box-shadow: 0 5px 8px #0007; }}
.blabel {{ background: #fffdf7 !important; color: {INK} !important; border-radius: 4px; rotate: -1.5deg; box-shadow: 0 14px 30px #0006; }}
#ring {{ border-color: #fffdf6 !important; border-width: 48px !important; box-shadow: 0 30px 70px #0008 !important; }}
#ring::before {{ content: ''; position: absolute; left: 50%; top: -70px; width: 380px; height: 110px; margin-left: -190px;
  background: {TAPE}; rotate: -4deg; box-shadow: 0 4px 10px #0003; }}
.cutout video {{ filter: drop-shadow(7px 0 0 #fff) drop-shadow(-7px 0 0 #fff) drop-shadow(0 7px 0 #fff) drop-shadow(0 -7px 0 #fff)
  drop-shadow(0 24px 30px #0006); }}
.flash {{ background: #fffdf4; }}
#prog {{ background: var(--accent) !important; height: 10px; }}
"""


# ---- Bold Pop (neo-brutalism)
BK = "#111111"
POP_BG, POP_PINK, POP_YEL, POP_BLUE = "#FFF1DC", "#FF4D8D", "#FFD23F", "#3D7BFF"
HARD = f"8px 8px 0 {BK}"
BRUTAL_CSS = f"""
#root {{ background: {POP_BG}; }}
.gbg {{ background: {POP_BG} !important; }}
.alt .gbg {{ background: #CFEFEA !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-size: 44px 44px !important;
         background-image: radial-gradient({BK}26 3px, transparent 3.6px) !important; }}
.ptitle, .mg-title, .slabel, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span, .blabel, .ring-lab {{
  font-family: Poppins, Nastaliq !important; font-weight: 900 !important; font-style: normal !important; text-transform: uppercase; letter-spacing: 0 !important; }}
.itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .quote, .doc-h, .tl-s, .ksub, .qby, .lttitle {{
  font-family: Inter, Nastaliq !important; font-weight: 800 !important; font-style: normal !important; letter-spacing: -0.01em !important; }}
.ptitle, .mg-title, .kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .cmph {{ color: {BK} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs {{ color: #3a3a3a !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 16px;
  background: linear-gradient({POP_YEL}, {POP_YEL}) no-repeat 0 62% / 100% 100%; background-size: 100% 100%; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .doc, .logotile, .icobox, .item, .mail, .code, .phone, .srch-bar {{ background: #fff !important;
  border: 6px solid {BK} !important; border-radius: 18px !important; box-shadow: {HARD} !important; }}
.code, .phone {{ background: #1b1b1b !important; }}
.item {{ padding: 10px 26px 10px 14px; }}
.fl-ico {{ background: {POP_YEL} !important; border: 5px solid {BK}; border-radius: 14px !important; }}
.fl-arrow {{ background: {BK} !important; }} .fl-arrow:after {{ border-top-color: {BK} !important; }}
.tl-line {{ background: {BK}22 !important; }} .tl-fill {{ background: {BK} !important; }}
.tl-dot {{ background: {POP_PINK} !important; box-shadow: 0 0 0 6px {BK} !important; }}
.bar-track {{ background: #fff !important; border: 5px solid {BK}; border-radius: 14px !important; box-shadow: 6px 6px 0 {BK}; }}
.bar-fill {{ background: {POP_PINK}; border-radius: 0 !important; }}
.dd-b {{ border: 5px solid {BK}; border-radius: 12px !important; }}
.chk {{ background: #fff !important; border: 5px solid {BK}; border-radius: 14px !important; color: {BK} !important; }}
.stat {{ color: {POP_PINK} !important; -webkit-text-stroke: 7px {BK}; paint-order: stroke fill; text-shadow: 10px 10px 0 {BK} !important; }}
.ring-num {{ font-family: Poppins !important; font-weight: 900 !important; }}
.hlw {{ background: {POP_PINK} !important; color: #fff !important; border: 5px solid {BK}; border-radius: 12px !important; box-shadow: 5px 5px 0 {BK}; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ border: 6px solid {BK} !important; border-radius: 16px !important;
  color: {BK} !important; box-shadow: {HARD} !important; }}
.pill, .cardtitle span, .stklabel {{ background: {POP_YEL} !important; }}
.ltname, .blabel {{ background: #fff !important; }}
.lttitle {{ background: {POP_PINK} !important; color: #fff !important; border: 5px solid {BK}; border-radius: 12px !important; box-shadow: 5px 5px 0 {BK}; }}
.ltbar {{ display: none; }}
.stktile {{ border: 6px solid {BK}; border-radius: 30px !important; box-shadow: {HARD} !important; rotate: -5deg; }}
#ring {{ border-color: {BK} !important; border-width: 30px !important; box-shadow: 18px 18px 0 {BK} !important; }}
.cutout video {{ filter: drop-shadow(6px 0 0 {BK}) drop-shadow(-6px 0 0 {BK}) drop-shadow(0 6px 0 {BK}) drop-shadow(0 -6px 0 {BK}) drop-shadow(16px 16px 0 {BK}); }}
.flash {{ background: {POP_YEL}; }}
#prog {{ background: {POP_PINK} !important; height: 12px; }}
"""

# ---- Terminal (hacker / coding)
T_BG, T_GRN, T_TXT, T_DIM, T_AMB = "#050b07", "#39FF88", "#C8FFD4", "#6FAE84", "#FFB000"
MONO = "Mono, Nastaliq"
TERMINAL_CSS = f"""
#root {{ background: {T_BG}; }}
.gbg {{ background: radial-gradient(ellipse at 50% 42%, #0d2216 0%, #07130c 55%, {T_BG} 100%) !important; }}
.alt .gbg {{ background: radial-gradient(ellipse at 50% 42%, #221a06 0%, #120d03 60%, #080601 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important;
         background-image: repeating-linear-gradient(0deg, #00000066 0 2px, transparent 2px 5px),
                           repeating-linear-gradient(90deg, {T_GRN}08 0 1px, transparent 1px 60px),
                           repeating-linear-gradient(0deg, {T_GRN}08 0 1px, transparent 1px 60px) !important; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span,
.blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name,
.ksub, .tl-s, .qby, .srch-rs, .lttitle, .ph-item, .chk {{
  font-family: {MONO} !important; font-weight: 700 !important; font-style: normal !important; letter-spacing: -0.02em !important; text-transform: none; }}
.ptitle, .mg-title {{ color: {T_GRN} !important; text-shadow: 0 0 18px {T_GRN}66 !important; }}
.mg-title::before, .ptitle::before {{ content: '> '; color: {T_AMB}; }}
.mg-title::after, .ptitle::after {{ content: ''; display: inline-block; width: 0.5em; height: 0.95em; margin-left: 10px; vertical-align: -0.12em; background: {T_GRN}; }}
.kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .cmph, .mg-ink {{ color: {T_TXT} !important; text-shadow: 0 0 10px {T_GRN}33 !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub {{ color: {T_DIM} !important; }}
.stat {{ color: {T_GRN} !important; text-shadow: 0 0 30px {T_GRN}88 !important; }}
.qby {{ color: {T_AMB} !important; }}
.mg-card, .cmpcol, .item, .logotile, .icobox, .srch-bar {{ background: #0b1a10 !important; border: 3px solid {T_GRN}55 !important;
  border-radius: 6px !important; box-shadow: 0 0 30px {T_GRN}1a !important; }}
.logotile, .stktile {{ background: #e9fff0 !important; }}
.item {{ padding: 8px 24px 8px 12px; }}
.srch-q {{ color: {T_TXT} !important; font-family: {MONO} !important; }}
.fl-ico {{ background: {T_GRN} !important; border-radius: 6px !important; }}
.fl-arrow {{ background: {T_GRN} !important; }} .fl-arrow:after {{ border-top-color: {T_GRN} !important; }}
.tl-line {{ background: {T_GRN}22 !important; }} .tl-fill {{ background: {T_GRN} !important; }}
.tl-dot {{ background: {T_GRN} !important; border-radius: 4px !important; box-shadow: 0 0 16px {T_GRN} !important; }}
.bar-track {{ background: {T_GRN}12 !important; border: 2px solid {T_GRN}66; border-radius: 4px !important; }}
.bar-fill {{ background: repeating-linear-gradient(90deg, {T_GRN} 0 22px, transparent 22px 30px) !important; border-radius: 0 !important; }}
.chk {{ background: transparent !important; border: 3px solid {T_GRN}; border-radius: 4px !important; color: {T_GRN} !important; }}
.hlw {{ background: {T_GRN} !important; color: #04110a !important; border-radius: 0 !important; text-shadow: none !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: #04110aee !important; color: {T_GRN} !important;
  border: 3px solid {T_GRN} !important; border-radius: 6px !important; box-shadow: 0 0 34px {T_GRN}44 !important; text-shadow: 0 0 12px {T_GRN}88; }}
.hookl:nth-child(odd) {{ background: {T_GRN} !important; color: #04110a !important; text-shadow: none; }}
.lttitle {{ background: {T_AMB} !important; color: #120d03 !important; border-radius: 4px !important; }}
.ltbar {{ background: {T_GRN} !important; border-radius: 2px !important; width: 18px !important; height: auto !important; align-self: stretch; }}
.stktile {{ border: 3px solid {T_GRN}; border-radius: 10px !important; box-shadow: 0 0 34px {T_GRN}55 !important; }}
#ring {{ border-color: {T_GRN} !important; border-width: 14px !important; box-shadow: 0 0 60px {T_GRN}66 !important; }}
.cutout video {{ filter: drop-shadow(0 0 4px {T_GRN}) drop-shadow(0 0 18px {T_GRN}88); }}
.flash {{ background: {T_GRN}; }}
#prog {{ background: {T_GRN} !important; height: 8px; box-shadow: 0 0 14px {T_GRN}; }}
"""

# ---- Chalkboard
C_BOARD, C_CHALK, C_YEL, C_PINK, C_BLUE = "#23382c", "#F4F1E8", "#FFE27A", "#FF8FB1", "#7FD1FF"
CHALK_DUST = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='360' height='360'>"
              "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.7' numOctaves='3' stitchTiles='stitch'/>"
              "<feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 .22 -.05'/></filter>"
              "<rect width='100%' height='100%' filter='url(%23n)'/></svg>\")")
CHALK_MASK = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='200' height='200'>"
              "<filter id='m'><feTurbulence type='fractalNoise' baseFrequency='1.1' numOctaves='2' stitchTiles='stitch'/>"
              "<feColorMatrix values='0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  -3.2 0 0 0 2.6'/></filter>"
              "<rect width='100%' height='100%' filter='url(%23m)'/></svg>\")")
CHALK_LINE = SQUIGGLE.replace("%23E0402F", "%23FFE27A")
HANDBOX = "border-radius: 18px 30px 16px 34px / 30px 16px 34px 18px"
CHALK_CSS = f"""
#root {{ background: {C_BOARD}; }}
.gbg {{ background: {CHALK_DUST}, radial-gradient(ellipse at 28% 72%, #ffffff12 0%, transparent 38%),
        radial-gradient(ellipse at 74% 22%, #ffffff0e 0%, transparent 34%),
        radial-gradient(ellipse at 50% 45%, #2f4a3a 0%, {C_BOARD} 60%, #172219 100%) !important; }}
.alt .gbg {{ background: {CHALK_DUST}, radial-gradient(ellipse at 30% 70%, #ffffff10 0%, transparent 40%),
        radial-gradient(ellipse at 50% 45%, #33363a 0%, #222427 62%, #151618 100%) !important; }}
.dots {{ display: none; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname,
.cardtitle span, .blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .chk {{
  font-family: {MARKER} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0.01em !important; }}
.ksub, .tl-s, .qby, .srch-rs, .lttitle {{ font-family: Hand, Nastaliq !important; font-weight: 700 !important; font-size-adjust: 0.5; }}
.ptitle, .mg-title, .kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .cmph, .mg-ink,
.stat, .hookl, .pill, .stklabel, .ltname, .cardtitle span, .blabel {{
  color: {C_CHALK} !important; text-shadow: 0 0 3px #ffffff55 !important; -webkit-mask-image: {CHALK_MASK}; mask-image: {CHALK_MASK}; }}
.ksub, .tl-s, .srch-rs, .mg-sub {{ color: #c9d6cc !important; }}
.stat {{ color: {C_YEL} !important; }} .qby, .lttitle {{ color: {C_YEL} !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 12px 26px;
  background: {CHALK_LINE} no-repeat 0 100% / 100% 26px; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .item, .logotile, .icobox, .doc, .mail, .code, .phone, .srch-bar {{ background: #ffffff0a !important;
  border: 4px solid {C_CHALK}cc !important; {HANDBOX} !important; box-shadow: none !important; }}
.logotile, .stktile {{ background: {C_CHALK} !important; }}
.doc, .mail {{ background: {C_CHALK} !important; }}
.srch-q {{ color: {C_CHALK} !important; }}
.item {{ padding: 8px 24px 8px 12px; }}
.fl-ico {{ background: transparent !important; border: 4px solid {C_YEL}; border-radius: 50% 46% 54% 48% / 48% 54% 46% 52% !important; }}
.fl-arrow {{ background: {C_CHALK} !important; }} .fl-arrow:after {{ border-top-color: {C_CHALK} !important; }}
.tl-line {{ background: #ffffff22 !important; }} .tl-fill {{ background: {C_YEL} !important; }}
.tl-dot {{ background: {C_PINK} !important; box-shadow: none !important; border-radius: 50% 46% 54% 48% !important; }}
.bar-track {{ background: transparent !important; border: 4px solid {C_CHALK}aa; {HANDBOX} !important; }}
.bar-fill {{ background: repeating-linear-gradient(45deg, {C_YEL} 0 10px, {C_YEL}77 10px 16px) !important; border-radius: 8px 18px 10px 16px !important; }}
.dd-b {{ background: transparent !important; border: 4px solid currentColor; border-radius: 50% 46% 54% 48% !important; }}
.chk {{ background: transparent !important; border: 4px solid {C_CHALK}; border-radius: 50% 46% 54% 48% / 48% 54% 46% 52% !important; color: {C_CHALK} !important; }}
.hlw {{ background: linear-gradient(transparent 68%, {C_PINK} 68%, {C_PINK} 84%, transparent 84%) !important; color: {C_CHALK} !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: {C_BOARD}f2 !important; border: 4px solid {C_CHALK}cc !important;
  {HANDBOX} !important; box-shadow: 0 16px 40px #0008 !important; -webkit-mask-image: none; mask-image: none; }}
.hookl:nth-child(odd), .pill {{ color: {C_YEL} !important; }}
.ltbar {{ display: none; }}
.stktile {{ border: 4px solid {C_CHALK}; {HANDBOX} !important; box-shadow: 0 16px 40px #0008 !important; rotate: -4deg; }}
#ring {{ border-color: #8a5a32 !important; border-width: 40px !important;
  box-shadow: inset 0 0 0 6px #6b4424, 0 24px 60px #000a !important; }}
.cutout video {{ filter: drop-shadow(5px 0 0 {C_CHALK}) drop-shadow(-5px 0 0 {C_CHALK}) drop-shadow(0 5px 0 {C_CHALK}) drop-shadow(0 -5px 0 {C_CHALK}) drop-shadow(0 20px 30px #0008); }}
.flash {{ background: {C_CHALK}; }}
#prog {{ background: {C_YEL} !important; height: 10px; }}
"""

# ---- Comic book: halftone dots, action-line bursts, narration boxes, speech bubbles, Bangers lettering
CM_INK, CM_RED, CM_YEL, CM_BLUE, CM_PAPER = "#111111", "#E6392E", "#FFD23F", "#1E6BFF", "#FFF6E0"
COMIC = "Bangers, Nastaliq"
COMIC_HARD = f"10px 10px 0 {CM_INK}"
COMIC_CSS = f"""
#root {{ background: {CM_PAPER}; }}
.gbg {{ background: repeating-conic-gradient(from 0deg at 50% 46%, #FFE27A 0 5deg, #FFD23F 5deg 10deg) !important; }}
.alt .gbg {{ background: repeating-conic-gradient(from 0deg at 50% 46%, #BFE6FF 0 5deg, #A6DBFF 5deg 10deg) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-size: 30px 30px !important;
         background-image: radial-gradient({CM_RED}38 32%, transparent 36%) !important;
         -webkit-mask-image: radial-gradient(ellipse at 50% 46%, transparent 30%, #000 85%); mask-image: radial-gradient(ellipse at 50% 46%, transparent 30%, #000 85%); }}
.alt .dots {{ background-image: radial-gradient({CM_BLUE}38 32%, transparent 36%) !important; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span,
.blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name, .chk, .lttitle {{
  font-family: {COMIC} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0.03em !important; text-transform: uppercase; }}
.ksub, .tl-s, .qby, .srch-rs, .ph-item {{ font-family: Inter, Nastaliq !important; font-weight: 800 !important; font-style: normal !important; }}
.kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .cmph, .mg-ink {{ color: {CM_INK} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub {{ color: #333 !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 4px 26px;
  color: {CM_INK} !important; text-shadow: none !important; border: 6px solid {CM_INK}; box-shadow: 8px 8px 0 {CM_INK}; rotate: -1.5deg;
  background: linear-gradient(#fff, #fff) no-repeat 0 0 / 100% 100%, {CM_YEL}; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .doc, .logotile, .icobox, .item, .mail, .code, .phone, .srch-bar {{ background: #fff !important;
  border: 6px solid {CM_INK} !important; border-radius: 4px !important; box-shadow: {COMIC_HARD} !important; }}
.code, .phone {{ background: #1b1b1b !important; }}
.item {{ padding: 10px 26px 10px 14px; }}
.item:nth-child(even), .cmpcol:last-child {{ rotate: 1deg; }} .item:nth-child(odd), .cmpcol:first-child {{ rotate: -1deg; }}
.fl-ico {{ background: {CM_YEL} !important; border: 5px solid {CM_INK}; border-radius: 50% !important; }}
.fl-arrow {{ background: {CM_INK} !important; }} .fl-arrow:after {{ border-top-color: {CM_INK} !important; }}
.tl-line {{ background: {CM_INK}22 !important; }} .tl-fill {{ background: {CM_RED} !important; }}
.tl-dot {{ background: {CM_YEL} !important; box-shadow: 0 0 0 6px {CM_INK} !important; }}
.bar-track {{ background: #fff !important; border: 5px solid {CM_INK}; border-radius: 4px !important; box-shadow: 6px 6px 0 {CM_INK}; }}
.bar-fill {{ background: radial-gradient(#00000030 30%, transparent 34%) 0 0 / 16px 16px, {CM_RED} !important; border-radius: 0 !important; }}
.dd-b {{ border: 5px solid {CM_INK}; border-radius: 50% !important; }}
.chk {{ background: {CM_YEL} !important; border: 5px solid {CM_INK}; border-radius: 50% !important; color: {CM_INK} !important; }}
.stat {{ color: {CM_YEL} !important; font-size: 300px !important; -webkit-text-stroke: 10px {CM_INK}; paint-order: stroke fill;
  text-shadow: 14px 14px 0 {CM_RED}, 20px 20px 0 {CM_INK} !important; rotate: -4deg; }}
.ring-num {{ font-size: 150px !important; }}
.hlw {{ background: {CM_RED} !important; color: #fff !important; border: 5px solid {CM_INK}; border-radius: 4px !important; box-shadow: 5px 5px 0 {CM_INK}; }}
/* speech bubbles and narration boxes */
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ position: relative; border: 6px solid {CM_INK} !important;
  color: {CM_INK} !important; box-shadow: {COMIC_HARD} !important; }}
.hookl, .pill {{ background: #fff !important; border-radius: 48px !important; }}
.hookl:nth-child(odd) {{ background: {CM_YEL} !important; }}
.pill::after {{ content: ''; position: absolute; left: 70px; bottom: -44px; border-left: 22px solid transparent; border-right: 22px solid transparent;
  border-top: 40px solid {CM_INK}; rotate: 14deg; }}
.cardtitle span, .stklabel, .blabel {{ background: {CM_YEL} !important; border-radius: 2px !important; }}
.ltname {{ background: #fff !important; border-radius: 2px !important; rotate: -1.5deg; }}
.lttitle {{ background: {CM_RED} !important; color: #fff !important; border: 5px solid {CM_INK}; border-radius: 2px !important; box-shadow: 5px 5px 0 {CM_INK}; }}
.ltbar {{ display: none; }}
.stktile {{ border: 6px solid {CM_INK}; border-radius: 50% !important; box-shadow: {COMIC_HARD} !important; rotate: -6deg; }}
#ring {{ border-color: {CM_INK} !important; border-width: 22px !important; box-shadow: 0 0 0 12px {CM_YEL}, 16px 16px 0 12px {CM_INK} !important; }}
.cutout video {{ filter: drop-shadow(8px 0 0 #fff) drop-shadow(-8px 0 0 #fff) drop-shadow(0 8px 0 #fff) drop-shadow(0 -8px 0 #fff)
  drop-shadow(5px 0 0 {CM_INK}) drop-shadow(-5px 0 0 {CM_INK}) drop-shadow(0 -5px 0 {CM_INK}) drop-shadow(16px 16px 0 {CM_INK}); }}
.flash {{ background: #fff; }}
#prog {{ background: {CM_RED} !important; height: 12px; }}
"""

# ---- Blueprint: engineering drawing - blue paper, white grid, technical mono labels, outlined numbers
BP_BG, BP_LINE, BP_YEL, BP_CYAN = "#0d3b78", "#EAF4FF", "#FFD166", "#7FDBFF"
BP_GRID = (f"repeating-linear-gradient(0deg, #ffffff2e 0 2px, transparent 2px 150px), repeating-linear-gradient(90deg, #ffffff2e 0 2px, transparent 2px 150px), "
           f"repeating-linear-gradient(0deg, #ffffff12 0 1px, transparent 1px 30px), repeating-linear-gradient(90deg, #ffffff12 0 1px, transparent 1px 30px)")
BP_CORNERS = (f"linear-gradient({BP_LINE}, {BP_LINE}) 0 0 / 34px 4px no-repeat, linear-gradient({BP_LINE}, {BP_LINE}) 0 0 / 4px 34px no-repeat, "
              f"linear-gradient({BP_LINE}, {BP_LINE}) 100% 100% / 34px 4px no-repeat, linear-gradient({BP_LINE}, {BP_LINE}) 100% 100% / 4px 34px no-repeat")
BLUEPRINT_CSS = f"""
#root {{ background: {BP_BG}; }}
.gbg {{ background: radial-gradient(ellipse at 50% 40%, #1a5aa8 0%, {BP_BG} 62%, #072650 100%) !important; }}
.alt .gbg {{ background: radial-gradient(ellipse at 50% 40%, #16324f 0%, #0b1f36 62%, #06121f 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-image: {BP_GRID} !important; }}
.ptitle, .mg-title, .slabel, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span, .blabel, .ring-lab,
.itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .doc-h, .doc-name, .chk, .lttitle {{
  font-family: {MONO} !important; font-weight: 700 !important; font-style: normal !important; letter-spacing: 0.06em !important; text-transform: uppercase; }}
.ksub, .tl-s, .qby, .srch-rs, .ph-item, .quote {{ font-family: Hand, Nastaliq !important; font-weight: 700 !important; font-style: normal !important; font-size-adjust: 0.5; }}
.ptitle, .mg-title, .kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-lab, .dd-i, .bar-lab, .cmph, .mg-ink {{ color: {BP_LINE} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub, .qby {{ color: {BP_CYAN} !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 30px 22px;
  background: linear-gradient({BP_YEL}, {BP_YEL}) no-repeat 0 100% / 100% 5px; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .item, .icobox, .srch-bar {{ background: {BP_CORNERS}, #ffffff0c !important;
  border: 2px dashed {BP_LINE}aa !important; border-radius: 0 !important; box-shadow: none !important; }}
.logotile, .stktile {{ background: {BP_LINE} !important; border-radius: 0 !important; box-shadow: 0 0 0 4px {BP_BG}, 0 0 0 7px {BP_LINE} !important; }}
.doc, .mail, .code, .phone {{ border: 3px solid {BP_LINE} !important; border-radius: 6px !important; box-shadow: 14px 14px 0 #ffffff1f !important; }}
.item {{ padding: 8px 24px 8px 12px; }}
.fl-ico {{ background: transparent !important; border: 3px solid {BP_YEL}; border-radius: 50% !important; }}
.fl-arrow {{ background: {BP_LINE} !important; }} .fl-arrow:after {{ border-top-color: {BP_LINE} !important; }}
.tl-line {{ background: repeating-linear-gradient(180deg, {BP_LINE}66 0 10px, transparent 10px 18px) !important; }} .tl-fill {{ background: {BP_YEL} !important; }}
.tl-dot {{ background: {BP_BG} !important; border: 4px solid {BP_YEL}; box-shadow: 0 0 0 8px {BP_BG}, 0 0 0 10px {BP_LINE}66 !important; }}
.bar-track {{ background: transparent !important; border: 3px solid {BP_LINE}; border-radius: 0 !important; }}
.bar-fill {{ background: repeating-linear-gradient(45deg, {BP_YEL} 0 6px, transparent 6px 14px) !important; border-radius: 0 !important; }}
.dd-b {{ background: transparent !important; border: 3px solid currentColor; border-radius: 0 !important; }}
.chk {{ background: transparent !important; border: 3px solid {BP_YEL}; border-radius: 0 !important; color: {BP_YEL} !important; }}
.stat, .ring-num {{ font-family: {MONO} !important; font-weight: 700 !important; color: transparent !important;
  -webkit-text-stroke: 4px {BP_LINE}; text-shadow: none !important; letter-spacing: -0.02em !important; }}
.stat {{ background: linear-gradient({BP_YEL}, {BP_YEL}) no-repeat 50% 100% / 70% 5px; padding-bottom: 20px; }}
.hlw {{ background: transparent !important; color: {BP_YEL} !important; border: 3px solid {BP_YEL}; border-radius: 50% !important; padding: 0 20px; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: {BP_CORNERS}, {BP_BG}f0 !important; color: {BP_LINE} !important;
  border: 3px solid {BP_LINE} !important; border-radius: 0 !important; box-shadow: 10px 10px 0 #00000055 !important; }}
.hookl:nth-child(odd), .pill {{ color: {BP_YEL} !important; }}
.lttitle {{ background: {BP_YEL} !important; color: {BP_BG} !important; border-radius: 0 !important; }}
.ltbar {{ display: none; }}
#ring {{ border-color: {BP_LINE} !important; border-width: 6px !important; box-shadow: 0 0 0 14px {BP_BG}, 0 0 0 17px {BP_LINE}88, 0 24px 50px #0008 !important; }}
.cutout video {{ filter: drop-shadow(4px 0 0 {BP_LINE}) drop-shadow(-4px 0 0 {BP_LINE}) drop-shadow(0 4px 0 {BP_LINE}) drop-shadow(0 -4px 0 {BP_LINE}) drop-shadow(18px 18px 0 #00000055); }}
.flash {{ background: {BP_LINE}; }}
#prog {{ background: {BP_YEL} !important; height: 8px; }}
"""

# ---- Neon sign: glowing tubes on a dark brick wall
NE_BG, NE_PINK, NE_CYAN, NE_YEL, NE_WHITE = "#08060d", "#FF3EA5", "#2DE2E6", "#FFE45E", "#FFF2FA"
NEON = "TiltNeon, Nastaliq"
def glow(c, s=1.0):
    return f"0 0 {4*s:.0f}px #fff, 0 0 {10*s:.0f}px {c}, 0 0 {24*s:.0f}px {c}, 0 0 {48*s:.0f}px {c}"
NE_BRICK = ("repeating-linear-gradient(0deg, #00000088 0 4px, transparent 4px 64px), "
            "repeating-linear-gradient(90deg, #00000088 0 4px, transparent 4px 140px)")
NEON_CSS = f"""
#root {{ background: {NE_BG}; }}
.gbg {{ background: radial-gradient(ellipse at 50% 38%, #3a1640 0%, #1a0d22 45%, {NE_BG} 100%) !important; }}
.alt .gbg {{ background: radial-gradient(ellipse at 50% 38%, #0f3240 0%, #0a1a24 45%, #05080c 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: .55 !important; background-image: {NE_BRICK} !important; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span,
.blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name, .chk, .lttitle,
.ksub, .tl-s, .qby, .srch-rs {{ font-family: {NEON} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0.02em !important; }}
.ptitle, .mg-title, .stat, .hookl, .pill, .cardtitle span {{ color: {NE_WHITE} !important; text-shadow: {glow(NE_PINK)} !important; }}
.kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .cmph, .mg-ink, .stklabel, .ltname, .blabel {{
  color: #EFFFFF !important; text-shadow: {glow(NE_CYAN, .8)} !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub, .qby {{ color: {NE_YEL} !important; text-shadow: 0 0 10px {NE_YEL}88 !important; }}
.mg-card, .cmpcol, .item, .icobox, .srch-bar {{ background: #ffffff06 !important; border: 4px solid #CFFFFF !important; border-radius: 28px !important;
  box-shadow: 0 0 10px {NE_CYAN}, 0 0 26px {NE_CYAN}88, inset 0 0 14px {NE_CYAN}66 !important; }}
.cmpcol:last-child {{ border-color: #FFD6EE !important; box-shadow: 0 0 10px {NE_PINK}, 0 0 26px {NE_PINK}88, inset 0 0 14px {NE_PINK}66 !important; }}
.cmpcol:last-child .cmph {{ text-shadow: {glow(NE_PINK, .8)} !important; }}
.logotile, .stktile {{ border-radius: 40px !important; box-shadow: 0 0 0 5px #FFD6EE, 0 0 22px 6px {NE_PINK}, 0 0 60px {NE_PINK}88 !important; }}
.doc, .mail, .code, .phone {{ border-radius: 20px !important; box-shadow: 0 0 0 4px #CFFFFF, 0 0 24px {NE_CYAN}, 0 0 60px {NE_CYAN}66 !important; }}
.item {{ padding: 8px 26px 8px 14px; }}
.fl-ico {{ background: transparent !important; border: 4px solid #FFD6EE; border-radius: 50% !important; box-shadow: 0 0 12px {NE_PINK}, inset 0 0 10px {NE_PINK}; }}
.fl-arrow {{ background: {NE_YEL} !important; box-shadow: 0 0 12px {NE_YEL}; }} .fl-arrow:after {{ border-top-color: {NE_YEL} !important; }}
.tl-line {{ background: #ffffff14 !important; }} .tl-fill {{ background: #FFD6EE !important; box-shadow: 0 0 14px {NE_PINK}, 0 0 30px {NE_PINK}; }}
.tl-dot {{ background: {NE_YEL} !important; box-shadow: 0 0 14px {NE_YEL}, 0 0 34px {NE_YEL} !important; }}
.bar-track {{ background: #ffffff08 !important; border: 3px solid #CFFFFF; border-radius: 999px !important; box-shadow: 0 0 12px {NE_CYAN}88; }}
.bar-fill {{ background: #FFD6EE !important; border-radius: 999px !important; box-shadow: 0 0 14px {NE_PINK}, 0 0 30px {NE_PINK}; }}
.dd-b {{ background: transparent !important; border: 4px solid currentColor; border-radius: 50% !important; box-shadow: 0 0 14px currentColor; }}
.chk {{ background: transparent !important; border: 4px solid #CFFFFF; border-radius: 50% !important; color: #EFFFFF !important; box-shadow: 0 0 12px {NE_CYAN}; }}
.stat {{ font-size: 280px !important; }}
.hlw {{ background: transparent !important; color: {NE_WHITE} !important; text-shadow: {glow(NE_PINK)} !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: #0b0712e6 !important; border: 4px solid #FFD6EE !important; border-radius: 26px !important;
  box-shadow: 0 0 12px {NE_PINK}, 0 0 30px {NE_PINK}88, inset 0 0 12px {NE_PINK}66 !important; }}
.stklabel, .ltname, .blabel {{ border-color: #CFFFFF !important; box-shadow: 0 0 12px {NE_CYAN}, 0 0 30px {NE_CYAN}88, inset 0 0 12px {NE_CYAN}66 !important; }}
.lttitle {{ background: transparent !important; color: {NE_YEL} !important; border: 3px solid {NE_YEL}; border-radius: 999px !important; text-shadow: 0 0 12px {NE_YEL}; box-shadow: 0 0 14px {NE_YEL}88; }}
.ltbar {{ display: none; }}
#ring {{ border-color: #FFD6EE !important; border-width: 8px !important; box-shadow: 0 0 16px {NE_PINK}, 0 0 46px {NE_PINK}, inset 0 0 16px {NE_PINK} !important; }}
.cutout video {{ filter: drop-shadow(0 0 3px #fff) drop-shadow(0 0 10px {NE_PINK}) drop-shadow(0 0 30px {NE_PINK}); }}
.flash {{ background: #FFD6EE; }}
#prog {{ background: {NE_PINK} !important; height: 8px; box-shadow: 0 0 16px {NE_PINK}; }}
"""

# ---- Retro 70s: cream paper, groovy rainbow arcs, chunky Shrikhand titles, stacked offset shadows
RT_CREAM, RT_BROWN, RT_ORG, RT_RUST, RT_MUST, RT_TEAL = "#F6E7C8", "#4A2513", "#E8742A", "#C8442A", "#F2B33D", "#2A8C82"
SHRIKHAND = "Shrikhand, Nastaliq"
RT_ARCS = (f"radial-gradient(circle at 0% 100%, {RT_RUST} 0 150px, {RT_ORG} 150px 230px, {RT_MUST} 230px 310px, {RT_TEAL} 310px 390px, transparent 390px), "
           f"radial-gradient(circle at 100% 0%, {RT_TEAL} 0 110px, {RT_MUST} 110px 180px, {RT_ORG} 180px 250px, {RT_RUST} 250px 320px, transparent 320px)")
RETRO_CSS = f"""
#root {{ background: {RT_CREAM}; }}
.gbg {{ background: {PAPER_NOISE}, radial-gradient(ellipse at 50% 42%, #FBF1DC 0%, {RT_CREAM} 60%, #EBD5AA 100%) !important; }}
.alt .gbg {{ background: {PAPER_NOISE}, repeating-linear-gradient(90deg, #F2D9A6 0 60px, #F6E2B8 60px 120px) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-image: {RT_ARCS} !important; }}
.alt .dots {{ display: none; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span, .blabel, .quote {{
  font-family: {SHRIKHAND} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0 !important; }}
.tl-t, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .doc-h, .doc-name, .chk, .lttitle,
.ksub, .tl-s, .qby, .srch-rs, .ph-item {{ font-family: Poppins, Nastaliq !important; font-weight: 800 !important; font-style: normal !important; letter-spacing: -0.01em !important; }}
.ptitle, .mg-title, .kw, .slabel, .cmph, .quote {{ color: {RT_BROWN} !important; text-shadow: 4px 4px 0 {RT_MUST} !important; }}
.itxt, .fl-txt, .cmpi, .tl-t, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .mg-ink {{ color: {RT_BROWN} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub {{ color: #8A5A3A !important; }}
.qby {{ color: {RT_RUST} !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 18px 24px;
  background: linear-gradient({RT_ORG}, {RT_ORG}) no-repeat 0 100% / 100% 12px; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .doc, .logotile, .icobox, .item, .mail, .code, .phone, .srch-bar {{ background: #FFF6E4 !important;
  border: 5px solid {RT_BROWN} !important; border-radius: 34px !important; box-shadow: 9px 9px 0 {RT_ORG}, 9px 9px 0 5px {RT_BROWN} !important; }}
.code, .phone {{ background: #2b1a10 !important; }}
.cmpcol:last-child {{ background: {RT_MUST} !important; }}
.item {{ padding: 10px 28px 10px 14px; border-radius: 999px !important; }}
.fl-ico {{ background: {RT_MUST} !important; border: 5px solid {RT_BROWN}; border-radius: 50% !important; }}
.fl-arrow {{ background: {RT_BROWN} !important; }} .fl-arrow:after {{ border-top-color: {RT_BROWN} !important; }}
.tl-line {{ background: {RT_BROWN}22 !important; }} .tl-fill {{ background: linear-gradient(180deg, {RT_RUST}, {RT_ORG}, {RT_MUST}, {RT_TEAL}) !important; }}
.tl-dot {{ background: {RT_ORG} !important; box-shadow: 0 0 0 6px #FFF6E4, 0 0 0 11px {RT_BROWN} !important; }}
.bar-track {{ background: #FFF6E4 !important; border: 5px solid {RT_BROWN}; border-radius: 999px !important; }}
.bar-fill {{ background: linear-gradient(90deg, {RT_RUST}, {RT_ORG}, {RT_MUST}) !important; border-radius: 999px !important; }}
.dd-b {{ border: 5px solid {RT_BROWN}; border-radius: 50% !important; }}
.chk {{ background: {RT_TEAL} !important; border: 5px solid {RT_BROWN}; border-radius: 50% !important; color: #fff !important; }}
.stat {{ color: {RT_CREAM} !important; font-size: 270px !important; -webkit-text-stroke: 8px {RT_BROWN}; paint-order: stroke fill;
  text-shadow: 6px 6px 0 {RT_MUST}, 12px 12px 0 {RT_ORG}, 18px 18px 0 {RT_RUST}, 24px 24px 0 {RT_BROWN} !important; }}
.hlw {{ background: {RT_ORG} !important; color: #FFF6E4 !important; border-radius: 999px !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ border: 5px solid {RT_BROWN} !important; border-radius: 999px !important;
  color: {RT_BROWN} !important; box-shadow: 8px 8px 0 {RT_BROWN} !important; text-shadow: none !important; }}
.hookl, .ltname, .blabel {{ background: #FFF6E4 !important; }}
.hookl:nth-child(odd), .pill, .cardtitle span, .stklabel {{ background: {RT_MUST} !important; }}
.lttitle {{ background: {RT_ORG} !important; color: #FFF6E4 !important; border: 4px solid {RT_BROWN}; border-radius: 999px !important; }}
.ltbar {{ display: none; }}
.stktile {{ border: 5px solid {RT_BROWN}; border-radius: 50% !important; box-shadow: 8px 8px 0 {RT_BROWN} !important; rotate: -6deg; }}
#ring {{ border-color: {RT_ORG} !important; border-width: 22px !important;
  box-shadow: 0 0 0 10px {RT_MUST}, 0 0 0 20px {RT_TEAL}, 0 0 0 26px {RT_BROWN}, 14px 18px 0 26px #4A251355 !important; }}
.cutout video {{ filter: drop-shadow(7px 0 0 #FFF6E4) drop-shadow(-7px 0 0 #FFF6E4) drop-shadow(0 7px 0 #FFF6E4) drop-shadow(0 -7px 0 #FFF6E4)
  drop-shadow(14px 14px 0 {RT_ORG}); }}
.flash {{ background: {RT_MUST}; }}
#prog {{ background: {RT_ORG} !important; height: 12px; }}
"""

# ---- Pixel: 8-bit video-game UI - RPG dialogue boxes, stepped pixel shadows, segmented HP bars
PX_NAVY, PX_PLUM, PX_RED, PX_ORG, PX_YEL, PX_GRN, PX_BLUE, PX_WHITE, PX_BK = "#1D2B53", "#7E2553", "#FF004D", "#FFA300", "#FFEC27", "#00E436", "#29ADFF", "#FFF1E8", "#000000"
PIXEL = "Pixel, Nastaliq"
PX_BOX = f"0 0 0 6px {PX_BK}, 12px 12px 0 6px {PX_BK}"
PIXEL_CSS = f"""
#root {{ background: {PX_NAVY}; }}
.gbg {{ background: linear-gradient(180deg, #0b1230 0 22%, #121c40 22% 44%, {PX_NAVY} 44% 66%, #25356a 66% 84%, #2e4380 84% 100%) !important; }}
.alt .gbg {{ background: linear-gradient(180deg, #2a0b22 0 22%, #3d1030 22% 44%, #561840 44% 66%, {PX_PLUM} 66% 84%, #93305f 84% 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-size: 48px 48px !important;
         background-image: conic-gradient(#ffffff0a 25%, transparent 0 50%, #ffffff0a 0 75%, transparent 0) !important; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span,
.blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name, .chk, .lttitle,
.ksub, .tl-s, .qby, .srch-rs, .ph-item {{ font-family: {PIXEL} !important; font-weight: 700 !important; font-style: normal !important; letter-spacing: 0.02em !important; }}
.ksub, .tl-s, .qby, .srch-rs {{ font-weight: 500 !important; }}
.ptitle, .mg-title {{ color: {PX_YEL} !important; text-shadow: 5px 5px 0 {PX_RED}, 10px 10px 0 {PX_BK} !important; }}
.kw, .slabel, .itxt, .fl-txt, .cmpi, .tl-t, .quote, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .cmph, .mg-ink {{ color: {PX_WHITE} !important; text-shadow: 4px 4px 0 {PX_BK} !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub, .qby {{ color: {PX_BLUE} !important; }}
.mg-card, .cmpcol, .item, .icobox, .srch-bar {{ background: {PX_NAVY} !important; border: 6px solid {PX_WHITE} !important; border-radius: 0 !important; box-shadow: {PX_BOX} !important; }}
.cmpcol:last-child {{ background: {PX_PLUM} !important; }}
.logotile, .stktile {{ border-radius: 0 !important; box-shadow: 0 0 0 8px {PX_WHITE}, 0 0 0 14px {PX_BK}, 16px 16px 0 14px {PX_BK} !important; }}
.doc, .mail, .code, .phone {{ border-radius: 0 !important; box-shadow: 0 0 0 6px {PX_WHITE}, 0 0 0 12px {PX_BK}, 16px 16px 0 12px {PX_BK} !important; }}
.item {{ padding: 8px 26px 8px 14px; }}
.fl-ico {{ background: {PX_ORG} !important; border: 5px solid {PX_BK}; border-radius: 0 !important; }}
.fl-arrow {{ background: {PX_YEL} !important; }} .fl-arrow:after {{ border-top-color: {PX_YEL} !important; }}
.tl-line {{ background: #ffffff22 !important; }} .tl-fill {{ background: {PX_GRN} !important; }}
.tl-dot {{ background: {PX_YEL} !important; border-radius: 0 !important; box-shadow: 0 0 0 6px {PX_BK} !important; }}
.bar-track {{ background: {PX_BK} !important; border: 6px solid {PX_WHITE}; border-radius: 0 !important; box-shadow: 0 0 0 6px {PX_BK}; }}
.bar-fill {{ background: repeating-linear-gradient(90deg, {PX_GRN} 0 24px, #008751 24px 30px) !important; border-radius: 0 !important; }}
.dd-b {{ border: 5px solid {PX_BK}; border-radius: 0 !important; }}
.chk {{ background: {PX_GRN} !important; border: 5px solid {PX_BK}; border-radius: 0 !important; color: {PX_BK} !important; }}
.stat {{ color: {PX_YEL} !important; text-shadow: 8px 8px 0 {PX_RED}, 16px 16px 0 {PX_BK} !important; }}
.hlw {{ background: {PX_RED} !important; color: {PX_WHITE} !important; border-radius: 0 !important; box-shadow: 5px 5px 0 {PX_BK}; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: {PX_NAVY} !important; color: {PX_WHITE} !important;
  border: 6px solid {PX_WHITE} !important; border-radius: 0 !important; box-shadow: {PX_BOX} !important; text-shadow: 4px 4px 0 {PX_BK}; }}
.hookl:nth-child(odd), .pill, .stklabel {{ color: {PX_YEL} !important; }}
.lttitle {{ background: {PX_RED} !important; color: {PX_WHITE} !important; border-radius: 0 !important; box-shadow: 0 0 0 5px {PX_BK}; }}
.ltbar {{ display: none; }}
#ring {{ border-color: {PX_WHITE} !important; border-width: 12px !important; border-radius: 0 !important; box-shadow: 0 0 0 10px {PX_BK}, 16px 16px 0 10px {PX_BK} !important; }}
.cutout video {{ filter: drop-shadow(6px 0 0 {PX_WHITE}) drop-shadow(-6px 0 0 {PX_WHITE}) drop-shadow(0 6px 0 {PX_WHITE}) drop-shadow(0 -6px 0 {PX_WHITE})
  drop-shadow(12px 12px 0 {PX_BK}); }}
.flash {{ background: {PX_WHITE}; }}
#prog {{ background: repeating-linear-gradient(90deg, {PX_GRN} 0 24px, #008751 24px 30px) !important; height: 12px; }}
"""

# ---- Superhero: comic-movie hero look - red & gold metal, shiny 3D titles, energy glow, speed lines,
#      smash-in entrances with camera shake and a bass impact (original design, no studio branding)
HR_BLACK, HR_RED, HR_DRED, HR_GOLD, HR_WHITE = "#0a0203", "#E2231A", "#6E0A0A", "#FFC83D", "#FFF8EC"
HERO = "Anton, Nastaliq"
HR_METAL = "linear-gradient(180deg, #FFFBE6 0%, #FFE27A 30%, #F5A90F 52%, #B86E00 58%, #FFD95A 78%, #FFF4C2 100%)"
HR_PLATE = f"linear-gradient(180deg, #B3140F 0%, #7A0B0B 55%, #4A0505 100%)"
HR_3D = f"drop-shadow(0 3px 0 #7a1200) drop-shadow(0 6px 0 #3a0600) drop-shadow(0 0 26px {HR_RED}cc)"
HR_SPEED = "repeating-conic-gradient(from 0deg at 50% 42%, #ffffff10 0 0.6deg, transparent 0.6deg 7deg)"
HR_SPARKS = ", ".join(f"radial-gradient(circle at {x}% {y}%, #FFE9A8 0 {r}px, {HR_GOLD}66 {r + 1}px, transparent {r * 4}px)"
                      for x, y, r in [(12, 18, 3), (84, 12, 2), (70, 34, 2), (22, 62, 2), (90, 70, 3), (8, 86, 2), (58, 92, 2), (40, 8, 2)])
HERO_CSS = f"""
#root {{ background: {HR_BLACK}; }}
#speaker {{ filter: contrast(1.12) saturate(1.15); }}
.gbg {{ background: radial-gradient(ellipse 70% 40% at 50% 42%, #ff3b2a66 0%, transparent 70%),
        radial-gradient(ellipse at 50% 42%, #5a0808 0%, #2a0405 45%, {HR_BLACK} 100%) !important; }}
.alt .gbg {{ background: radial-gradient(ellipse 70% 40% at 50% 42%, {HR_GOLD}55 0%, transparent 70%),
        radial-gradient(ellipse at 50% 42%, #3a2a06 0%, #1a1203 50%, #080501 100%) !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background-image: {HR_SPARKS}, {HR_SPEED} !important; }}
.ptitle, .mg-title, .slabel, .stat, .ring-num, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span,
.blabel, .itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .quote, .doc-h, .doc-name, .chk, .lttitle {{
  font-family: {HERO} !important; font-weight: 400 !important; font-style: normal !important; letter-spacing: 0.02em !important; text-transform: uppercase; }}
.ksub, .tl-s, .qby, .srch-rs, .ph-item {{ font-family: Inter, Nastaliq !important; font-weight: 700 !important; letter-spacing: 0.02em !important; }}
.ptitle, .mg-title, .stat, .ring-num, .cmph, .quote, .slabel {{ color: transparent !important; background: {HR_METAL} !important;
  -webkit-background-clip: text !important; background-clip: text !important; text-shadow: none !important; filter: {HR_3D}; }}
.ptitle, .mg-title {{ font-size-adjust: 0.62; }}
.kw, .itxt, .fl-txt, .cmpi, .tl-t, .ring-lab, .dd-i, .bar-lab, .doc-h, .mg-ink {{ color: {HR_WHITE} !important; text-shadow: 0 3px 0 #000, 0 0 18px #000 !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub, .qby {{ color: {HR_GOLD} !important; }}
.mg-title, .ptitle {{ width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 10px; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .item, .icobox, .srch-bar {{ background: {HR_PLATE} !important; border: 4px solid {HR_GOLD} !important; border-radius: 10px !important;
  box-shadow: 0 0 0 3px #3a0600, 0 0 34px {HR_RED}88, inset 0 2px 0 #ffffff40, inset 0 -6px 14px #00000066 !important; }}
.cmpcol:last-child {{ background: linear-gradient(180deg, #1c2a4a, #0c1428) !important; }}
.logotile, .stktile {{ border-radius: 50% !important; box-shadow: 0 0 0 8px {HR_GOLD}, 0 0 0 14px {HR_RED}, 0 0 60px {HR_RED}, 0 30px 60px #000 !important; }}
.doc, .mail, .code, .phone {{ border-radius: 14px !important; box-shadow: 0 0 0 5px {HR_GOLD}, 0 0 50px {HR_RED}aa, 0 40px 80px #000 !important; }}
.item {{ padding: 8px 28px 8px 14px; }}
.fl-ico {{ background: {HR_METAL} !important; border-radius: 50% !important; box-shadow: 0 0 0 4px #3a0600, 0 0 22px {HR_GOLD}; }}
.fl-arrow {{ background: {HR_GOLD} !important; }} .fl-arrow:after {{ border-top-color: {HR_GOLD} !important; }}
.tl-line {{ background: #ffffff1a !important; }} .tl-fill {{ background: linear-gradient(180deg, {HR_GOLD}, {HR_RED}) !important; box-shadow: 0 0 20px {HR_RED}; }}
.tl-dot {{ background: {HR_GOLD} !important; box-shadow: 0 0 0 5px {HR_DRED}, 0 0 0 8px {HR_GOLD}, 0 0 30px {HR_GOLD} !important; }}
.bar-track {{ background: #00000066 !important; border: 3px solid {HR_GOLD}; border-radius: 8px !important; }}
.bar-fill {{ background: linear-gradient(180deg, #ff6a4a, {HR_RED} 50%, #8a0c0c) !important; border-radius: 4px !important; box-shadow: 0 0 22px {HR_RED}; }}
.dd-b {{ border: 3px solid {HR_GOLD}; border-radius: 50% !important; }}
.chk {{ background: {HR_METAL} !important; border-radius: 50% !important; color: #3a0600 !important; box-shadow: 0 0 16px {HR_GOLD}aa; }}
.stat {{ font-size: 300px !important; }}
.hlw {{ background: {HR_METAL} !important; color: #3a0600 !important; border-radius: 6px !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ background: {HR_PLATE} !important; color: {HR_WHITE} !important;
  border: 4px solid {HR_GOLD} !important; border-radius: 8px !important; text-shadow: 0 3px 0 #3a0600 !important;
  box-shadow: 0 0 0 3px #3a0600, 0 0 40px {HR_RED}aa, inset 0 2px 0 #ffffff40, 0 24px 50px #000c !important; }}
.hookl:nth-child(odd), .pill, .stklabel {{ color: {HR_GOLD} !important; }}
.lttitle {{ background: {HR_METAL} !important; color: #3a0600 !important; border-radius: 6px !important; text-shadow: none !important; }}
.ltbar {{ display: none; }}
#ring {{ border-color: {HR_GOLD} !important; border-width: 10px !important; box-shadow: 0 0 0 6px {HR_RED}, 0 0 50px {HR_RED}, 0 30px 70px #000 !important; }}
.cutout video {{ filter: drop-shadow(0 0 3px {HR_GOLD}) drop-shadow(0 0 22px {HR_RED}) drop-shadow(0 0 50px {HR_RED}88); }}
.flash {{ background: radial-gradient(circle at 50% 45%, #fff 0%, {HR_GOLD} 45%, {HR_RED} 100%); }}
#prog {{ background: linear-gradient(90deg, {HR_RED}, {HR_GOLD}) !important; height: 10px; box-shadow: 0 0 16px {HR_RED}; }}
"""

STYLE_CSS = {"paper": PAPER_CSS, "brutal": BRUTAL_CSS, "terminal": TERMINAL_CSS, "chalk": CHALK_CSS,
             "comic": COMIC_CSS, "blueprint": BLUEPRINT_CSS, "neon": NEON_CSS, "retro": RETRO_CSS,
             "pixel": PIXEL_CSS, "hero": HERO_CSS}


def torn_clip(pin_h: int, edge: str, seed: int, inner: bool = False) -> str:
    """Jagged paper-tear polygon for a split panel ('bottom' or 'top' edge). inner=True is the coloured paper
    surface, a few px further in, so the white fibrous core of the tear shows between the two edges."""
    import random
    rnd, rin = random.Random(seed), random.Random(seed * 7 + 3)
    pts = []
    n = 56
    for i in range(n + 1):
        x = min(100.0, max(0.0, i * 100 / n + (rnd.uniform(-0.6, 0.6) if 0 < i < n else 0)))
        d = 6 + 26 * rnd.random()
        if inner:
            d += 6 + 10 * rin.random()
        pts.append((x, d))
    if edge == "bottom":
        edge_pts = [f"{x:.2f}% {pin_h - d:.1f}px" for x, d in reversed(pts)]
        return "polygon(0% 0px, 100% 0px, " + ", ".join(edge_pts) + ")"
    edge_pts = [f"{x:.2f}% {d:.1f}px" for x, d in pts]
    return "polygon(" + ", ".join(edge_pts) + f", 100% {pin_h}px, 0% {pin_h}px)"


EMPHASIS: set = set()   # words forced to get the editorial emphasis (fx "emphasis")
VFX_EVENTS: list = []   # style-matched effects (tools/vfx.py), planned in cmd_hyper
CAPTION: dict = {}   # {"style": pill|karaoke|box|neon|pop|color, "color": "#hex"} - overrides the theme's caption look


UR_STOP = set("""ہے ہیں تھا تھی تھے ہو ہوں ہوا ہوئی گا گی گے کہ تو میں نے کو کی کے کا سے پر پہ اور بھی جو یہ وہ آپ ہم
مجھے مجھ میرا میری میرے اپنے اپنی اپنا اس ان کر کریں کرنا کرتے کرتی کیا کچھ نا نہ نہیں ہی بس اب پھر جی ہاں
بھائی مطلب بیسیکلی یعنی صحیح اچھا بالکل بلکل لیکن کیونکہ اگر جب تب کہیں کوئی کون کس کیسے کیوں ایک دو والے والا""".split())
EN_STOP = set("the a an and or to of in on for is are was it this that you i we he she they my your so but if then just like".split())


def pick_emphasis(words: list, force: set) -> int | None:
    """Index of the one word in a caption group that gets the big editorial emphasis (or None)."""
    best, best_score = None, 0.0
    for i, w in enumerate(words):
        t = re.sub(r"[\s\.,!?؟،۔:;\"'()]+", "", w["w"])
        if not t:
            continue
        low = t.lower()
        if low in force or t in force:
            return i
        if t in UR_STOP or low in EN_STOP:
            continue
        score = len(t) + (3 if re.search(r"[A-Za-z]", t) else 0) + (2 if re.search(r"\d", t) else 0)
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= 4 and len(words) >= 2 else None


def caption_css(style: str, color: str | None) -> str:
    """Caption looks (inspired by the HyperFrames caption catalog). `color` = highlight colour of the spoken word."""
    c = color or "var(--accent)"
    if style == "editorial":
        col = color or "var(--accent)"
        return f""".cw {{ color: #F5F0D0 !important; text-shadow: 0 0 5px #000, 0 0 5px #000, 0 2px 12px rgba(0,0,0,.75), 0 4px 24px rgba(0,0,0,.45) !important; opacity: 0; }}
.cw.ed-n.ur {{ font-family: Nastaliq; font-size: 86px; line-height: 1.9; }}
.cw.ed-n.lat {{ font: 600 66px Inter; letter-spacing: -0.01em; }}
.cw.ed-e.ur {{ font-family: Naskh; font-weight: 700; font-size: 128px; line-height: 1.25; color: {col} !important; }}
.cw.ed-e.lat {{ font-family: PlayfairI; font-style: italic; font-weight: 800; font-size: 118px; line-height: 1.0; color: {col} !important; }}
.capin {{ align-items: baseline; gap: 0 20px; }}
"""
    if style == "paper":  # words on a taped paper strip, the spoken word gets a highlighter swipe
        return f""".capin {{ position: relative; background: {PAPER_NOISE}, #fffdf6; padding: 6px 34px 10px; border-radius: 4px; gap: 0 14px;
  box-shadow: 0 3px 0 #00000014, 0 18px 36px #0008; rotate: -1.2deg; }}
.cap:nth-of-type(odd) .capin {{ rotate: 1deg; }}
.cw {{ color: {INK} !important; text-shadow: none !important; padding: 0 8px; border-radius: 4px 14px 5px 12px; }}
.cw.lat {{ font: 400 64px Marker; line-height: 1.35; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ background: {color or STICKY}; color: {INK} !important; }}
"""
    if style == "brutal":  # white sticker box, thick outline, hard shadow; spoken word on a pink block
        return f""".capin {{ background: #fff; border: 6px solid {BK}; border-radius: 18px; padding: 6px 26px; gap: 0 12px; box-shadow: {HARD}; }}
.cw {{ color: {BK} !important; text-shadow: none !important; padding: 0 8px; border-radius: 10px; }}
.cw.lat {{ font: 900 60px Poppins; text-transform: uppercase; line-height: 1.3; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ background: {color or POP_PINK}; color: #fff !important; }}
"""
    if style == "terminal":  # console line; the spoken word is "selected" (inverted)
        return f""".capin {{ background: {T_BG}e6; border: 2px solid {T_GRN}77; border-radius: 6px; padding: 6px 24px; gap: 0 14px; box-shadow: 0 0 30px {T_GRN}22; }}
.cw {{ color: {T_TXT} !important; text-shadow: 0 0 10px {T_GRN}55 !important; padding: 0 6px; }}
.cw.lat {{ font: 700 56px Mono; line-height: 1.4; }}
.cw.ur {{ font-size: 82px; line-height: 1.85; }}
.cw.on {{ background: {color or T_GRN}; color: #04110a !important; text-shadow: none !important; }}
"""
    if style == "chalk":  # chalk on a slate strip; spoken word in yellow chalk with an underline
        return f""".capin {{ background: {C_BOARD}ee; border: 4px solid {C_CHALK}bb; {HANDBOX}; padding: 6px 30px 10px; gap: 0 14px; box-shadow: 0 16px 36px #0009; }}
.cw {{ color: {C_CHALK} !important; text-shadow: 0 0 3px #ffffff55 !important; padding: 0 6px; }}
.cw.lat {{ font: 400 62px Marker; line-height: 1.35; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ color: {color or C_YEL} !important; background: linear-gradient(transparent 82%, {color or C_YEL} 82%, {color or C_YEL} 90%, transparent 90%); }}
"""
    if style == "comic":  # yellow narration box, comic lettering; the spoken word turns red and pops
        return f""".capin {{ background: {CM_YEL}; border: 6px solid {CM_INK}; border-radius: 2px; padding: 4px 26px; gap: 0 14px; box-shadow: {COMIC_HARD}; rotate: -1deg; }}
.cap:nth-of-type(odd) .capin {{ rotate: 1deg; }}
.cw {{ color: {CM_INK} !important; text-shadow: none !important; padding: 0 6px; }}
.cw.lat {{ font: 400 70px Bangers; letter-spacing: .03em; text-transform: uppercase; line-height: 1.3; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ color: {color or CM_RED} !important; }}
"""
    if style == "blueprint":  # white technical label on blueprint blue; the spoken word is boxed in yellow
        return f""".capin {{ background: {BP_CORNERS}, {BP_BG}ee; border: 3px solid {BP_LINE}; padding: 6px 26px; gap: 0 14px; box-shadow: 10px 10px 0 #00000055; }}
.cw {{ color: {BP_LINE} !important; text-shadow: none !important; padding: 0 8px; outline: 3px solid transparent; }}
.cw.lat {{ font: 700 56px Mono; text-transform: uppercase; letter-spacing: .04em; line-height: 1.4; }}
.cw.ur {{ font-size: 82px; line-height: 1.85; }}
.cw.on {{ color: {color or BP_YEL} !important; outline-color: {color or BP_YEL}; }}
"""
    if style == "neon-sign":  # glowing words in a dark tube frame; the spoken word lights up pink
        return f""".capin {{ background: #0b0712d9; border: 3px solid #CFFFFF; border-radius: 30px; padding: 4px 30px; gap: 0 16px;
  box-shadow: 0 0 10px {NE_CYAN}, 0 0 26px {NE_CYAN}77, inset 0 0 12px {NE_CYAN}55; }}
.cw {{ color: #EFFFFF !important; text-shadow: 0 0 8px {NE_CYAN}aa !important; }}
.cw.lat {{ font: 400 66px TiltNeon; line-height: 1.35; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ color: {NE_WHITE} !important; text-shadow: {glow(color or NE_PINK)} !important; }}
"""
    if style == "retro":  # cream pill, chunky groovy words; the spoken word on an orange blob
        return f""".capin {{ background: #FFF6E4; border: 5px solid {RT_BROWN}; border-radius: 999px; padding: 4px 38px; gap: 0 12px; box-shadow: 8px 8px 0 {RT_BROWN}; }}
.cw {{ color: {RT_BROWN} !important; text-shadow: none !important; padding: 0 12px; border-radius: 999px; }}
.cw.lat {{ font: 400 62px Shrikhand; line-height: 1.4; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ background: {color or RT_ORG}; color: #FFF6E4 !important; }}
"""
    if style == "pixel":  # RPG dialogue box; the spoken word turns yellow
        return f""".capin {{ background: {PX_NAVY}; border: 6px solid {PX_WHITE}; padding: 4px 26px; gap: 0 16px; box-shadow: {PX_BOX}; }}
.cw {{ color: {PX_WHITE} !important; text-shadow: 4px 4px 0 {PX_BK} !important; }}
.cw.lat {{ font: 700 60px Pixel; line-height: 1.4; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ color: {color or PX_YEL} !important; }}
"""
    if style == "hero":  # heavy white caps with a dark outline; the spoken word turns shiny gold
        return f""".capin {{ gap: 0 18px; padding: 10px 70px; background: linear-gradient(90deg, transparent, #0a0203d9 18%, #0a0203d9 82%, transparent);
  border-top: 2px solid; border-bottom: 2px solid; border-image: linear-gradient(90deg, transparent, {HR_GOLD} 30%, {HR_GOLD} 70%, transparent) 1; }}
.cw {{ color: {HR_WHITE} !important; -webkit-text-stroke: 3px #1a0000; paint-order: stroke fill;
  text-shadow: 0 5px 0 #1a0000, 0 0 24px #000c !important; }}
.cw.lat {{ font: 400 84px Anton; text-transform: uppercase; letter-spacing: .02em; line-height: 1.2; }}
.cw.ur {{ font-size: 86px; line-height: 1.85; -webkit-text-stroke: 0; }}
.cw.on {{ color: {color or HR_GOLD} !important; text-shadow: 0 5px 0 #7a1200, 0 0 30px {HR_RED}, 0 0 60px {HR_RED}aa !important; }}
"""
    if style == "pill":
        bg = f"background: {color};" if color else "background: var(--grad);"
        return f""".cw.on {{ {bg} color: #fff !important; text-shadow: none; border-radius: 16px; padding: 0 14px; box-shadow: 0 8px 24px #0007; }}
"""
    if style == "karaoke":
        return f""".cw {{ text-shadow: 0 0 0 #000, 5px 5px 0 #000, -5px -5px 0 #000, 5px -5px 0 #000, -5px 5px 0 #000, 0 5px 0 #000, 0 -5px 0 #000, 5px 0 0 #000, -5px 0 0 #000, 0 10px 18px #000c !important; }}
.cw.on {{ color: {color or '#FFE14D'} !important; }}
"""
    if style == "box":
        return f""".capin {{ background: rgba(10,10,10,.72); border-radius: 26px; padding: 4px 30px; box-shadow: 0 14px 40px #0008; }}
.cw {{ text-shadow: none !important; }}
.cw.on {{ color: {color or '#FF3B30'} !important; }}
"""
    if style == "neon":
        col = color or "#39FF88"
        return f""".cw {{ text-shadow: 0 0 4px #000, 0 0 14px rgba(255,255,255,.45), 0 4px 14px #000a !important; }}
.cw.on {{ color: {col} !important; text-shadow: 0 0 6px {col}, 0 0 22px {col}, 0 0 44px {col}, 0 4px 10px #000 !important; }}
"""
    if style == "pop":
        return f""".cw.on {{ color: {color or '#22C55E'} !important; transform: scale(1.25) !important; }}
"""
    return f""".cw.on {{ color: {c} !important; }}
"""


def theme_css() -> str:
    t = THEME
    grad = t.get("grad") or f"linear-gradient(120deg, {t['accent']} 0%, {t['accent2']} 100%)"
    css = (CSS_TEMPLATE + mg.CSS)
    for sel_bg in ("background: ACCENT;", "background: ACCENT; "):
        css = css.replace(sel_bg, "background: var(--grad);")
    css = css.replace("ACCENT", "var(--accent)")
    root = f":root {{ --accent: {t['accent']}; --accent2: {t['accent2']}; --grad: {grad}; --on: {t['on']}; }}\n"
    extra = """
.hlw, .stklabel, .pill, .lttitle { color: var(--on) !important; }
.cw.on { color: var(--accent); }
"""
    extra += caption_css(CAPTION.get("style") or t["cap"], CAPTION.get("color"))
    if t["backdrop"] == "mesh":
        extra += f""".panel:not(.light) .gbg {{ background: rgba(0,0,0,{t['scrim']}) !important; }}
.panel:not(.light) .dots {{ opacity: .45; }}
.mg-card, .cmpcol {{ background: rgba(255,255,255,.08) !important; border-color: rgba(255,255,255,.18) !important; }}
.light .mg-card, .light .cmpcol {{ background: #ffffff !important; border-color: #0000001a !important; }}
#backdrop {{ position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; z-index: 1; }}
"""
    if THEME.get("typography") == "editorial":
        extra += """.ptitle, .mg-title, .slabel, .quote, .hookl, .cardtitle span, .ltname {
  font-family: PlayfairI !important; font-style: italic !important; font-weight: 800 !important; letter-spacing: -0.01em; }
.stat, .ring-num { font-family: PlayfairI !important; font-style: italic !important; font-weight: 900 !important; }
.itxt, .fl-txt, .tl-t, .dd-i, .cmpi, .kw, .srch-rt, .bar-lab { font-family: Inter !important; font-weight: 700 !important; letter-spacing: -0.01em; }
.ksub, .tl-s, .lttitle, .srch-rs { font-family: Inter !important; font-weight: 500 !important; }
"""
    # modern soft-pill lower third
    extra += """.ltname { background: #ffffff !important; color: #0f1115 !important; border-radius: 999px !important; padding: 12px 38px !important; box-shadow: 0 16px 46px #0006; }
.ltbar { border-radius: 50% !important; width: 26px !important; height: 26px; align-self: center; margin-right: 18px !important; }
.lttitle { border-radius: 999px !important; padding: 8px 26px !important; margin-left: 8px; }
.pill { border: none !important; box-shadow: 0 16px 44px #0009, inset 0 0 0 3px #ffffff33 !important; }
"""
    extra += STYLE_CSS.get(t.get("name"), "")
    return root + css + extra


def backdrop_html(total: float) -> str:
    """Host for the animated mesh-gradient shader (one shader per page)."""
    if THEME.get("backdrop") != "mesh":
        return ""
    return (f'<div id="backdrop" data-composition-id="backdrop" data-composition-src="compositions/backdrop.html" '
            f'data-start="0" data-duration="{total:.3f}" data-width="1080" data-height="1920" data-track-index="0"></div>')


def write_backdrop(hf: Path, total: float):
    comp = hf / "compositions"
    (comp / "lib").mkdir(parents=True, exist_ok=True)
    for f in ("shaders.iife.js", "shaders.THIRD-PARTY-LICENSES.txt"):
        link_or_copy(ve.ASSETS / "shaders" / f, comp / "lib" / f)
    n = len(THEME["stops"])
    stops = [{"color": c, "position": round(i / max(1, n - 1), 3)} for i, c in enumerate(THEME["stops"])]
    props = json.dumps({"stops": stops, "swirl": 0.35, "drift": 0.6, "count": 5, "smoothness": 2.4, "speed": 0.35})
    (comp / "backdrop.html").write_text(f"""<!doctype html>
<html><head><meta charset="utf-8" />
<style>[data-composition-id="backdrop"] canvas[data-shader] {{ position: absolute; inset: 0; width: 1080px; height: 1920px; display: block; background: #000; }}</style>
</head><body>
<div data-composition-id="backdrop" data-start="0" data-duration="{total:.3f}" data-width="1080" data-height="1920" data-requires-webgpu data-no-timeline
     style="position: relative; width: 1080px; height: 1920px; overflow: hidden; background: #000">
  <canvas data-shader="MeshGradient" data-shader-props='{props}' width="1080" height="1920"></canvas>
</div>
<script src="lib/shaders.iife.js"></script>
</body></html>
""", encoding="utf-8")
FOCUS_Y = 634  # face height in the speaker frame (px)

# ------------------------------------------------------------------ geometry per layout
# speaker transform: clip-box (inset px: t r b l round), clip transform (x, y, scale, origin 0 0),
# framing (move y, move scale, origin 50% FOCUS_Y)
FULL = {"inset": (0, 0, 0, 0, 0), "x": 0, "y": 0, "s": 1, "my": 0, "ms": 1, "alpha": 1, "ring": 0}


PLATFORM = "reels"   # "reels" (TikTok/Reels/Shorts UI-safe) or "youtube"
SAFE_TOP, SAFE_BOTTOM, RAIL_X = 180, 1330, 920   # text band + right action rail (reels)
CAP_FULL = 1150   # caption centre in full-screen shots (set per video)
CROP_BOTTOM = H   # boxed views (pip/card) end above wide burned-in text of the source (set from fx "avoid")


def geo() -> dict:
    """Layout geometry for the current platform."""
    if PLATFORM == "reels":
        return {"D": 1000, "cap_x": 80, "cap_w": 840, "top_y": 200, "text_w": 830,
                "pip": {"s": 0.30, "x": 716, "y": 200}, "circle": {"cx": 250, "cy": 370, "r": 160},
                "card": {"s": 0.58, "y": 360}, "pip_cap": 1215, "default_cap": 1225}   # lowest caption inside the app-safe band
    return {"D": 960, "cap_x": 60, "cap_w": 960, "top_y": 150, "text_w": 900,
            "pip": {"s": 0.36, "x": 640, "y": 120}, "circle": {"cx": 290, "cy": 360, "r": 210},
            "card": {"s": 0.66, "y": 320}, "pip_cap": 1745, "default_cap": 1300}


def speaker_state(layout: dict) -> dict:
    t, g = layout["type"], geo()
    D = g["D"]
    if t == "split":
        return {**FULL, "inset": (0, 0, H - D, 0, 0), "my": D / 2 - FOCUS_Y, "ms": 1.08}
    if t == "split_reverse":
        return {**FULL, "inset": (D, 0, 0, 0, 0), "my": (D + H) / 2 - FOCUS_Y - 40, "ms": 1.08}
    if t == "pip":
        pp = g["pip"]
        corner = "tr" if PLATFORM == "reels" else layout.get("corner", "tr")  # reels: content needs the left column
        x = pp["x"] if corner == "tr" else W - pp["x"] - W * pp["s"]
        return {**FULL, "inset": (0, 0, H - CROP_BOTTOM, 0, THEME.get("pip_r", 250)), "x": x, "y": pp["y"], "s": pp["s"], "ring": 1, "ms": 1.25, "my": 120}
    if t == "pip_circle":
        c, r = g["circle"], 560
        s = c["r"] / r
        return {**FULL, "inset": (FOCUS_Y - r, 0, H - (FOCUS_Y + r), 0, r), "x": c["cx"] - 540 * s,
                "y": c["cy"] - FOCUS_Y * s, "s": s, "ring": 1, "ms": 1.7, "my": 60}
    if t == "card":
        cd = g["card"]
        return {**FULL, "inset": (0, 0, H - CROP_BOTTOM, 0, 70), "x": (W - W * cd["s"]) / 2, "y": cd["y"], "s": cd["s"], "ring": 1}
    if t in ("broll", "bg_swap"):
        return {**FULL, "alpha": 0}
    return dict(FULL)


def boxes_for(layout_type: str | None, cap_full: int) -> dict:
    """Reserved boxes (x, y, w, h) per layout. None = not allowed in this layout."""
    t, g = layout_type or "full", geo()
    D, CAP_H = g["D"], 210
    reels = PLATFORM == "reels"
    if t in ("split", "split_reverse"):
        cap = D
    elif t in ("pip", "pip_circle", "card"):
        cap = g["pip_cap"]
    else:
        cap = cap_full
    b = {"caption": (g["cap_x"], cap - CAP_H // 2, g["cap_w"], CAP_H), "callout": None, "lower": None,
         "content": None, "speaker": None, "label": None}
    if t in ("full", "broll", "split"):
        b["callout"] = (90, g["top_y"], g["text_w"], 130)
    if t == "full":
        b["lower"] = (50, cap - CAP_H // 2 - 230, 760, 180)
    if t == "split":
        b["lower"] = (50, D - CAP_H // 2 - 230, 760, 180)
        b["speaker"] = (0, 0, W, D)
        b["label"] = (50, D + 125, 760, 90)
        b["content"] = None if reels else (60, D + 130, 960, H - D - 170)
    if t == "split_reverse":
        b["content"] = (60, g["top_y"], g["text_w"], D - CAP_H // 2 - g["top_y"] - 30)
        b["speaker"] = (0, D, W, H - D)
    if t == "pip":
        pp = g["pip"]
        bw, bh = W * pp["s"], CROP_BOTTOM * pp["s"]
        b["speaker"] = (pp["x"], pp["y"], bw, bh)
        if reels:
            b["content"] = (60, g["top_y"], pp["x"] - 60 - 40, cap - CAP_H // 2 - g["top_y"] - 40)
        else:
            b["content"] = (60, pp["y"] + bh + 50, 960, cap - CAP_H // 2 - pp["y"] - bh - 90)
        b["label"] = (60, cap - CAP_H // 2 - 130, 760, 90)
    if t == "pip_circle":
        c = g["circle"]
        b["speaker"] = (c["cx"] - c["r"], c["cy"] - c["r"], 2 * c["r"], 2 * c["r"])
        top = c["cy"] + c["r"] + 40
        b["content"] = (60, top, g["text_w"], cap - CAP_H // 2 - top - 30)
    if t == "card":
        cd = g["card"]
        b["title"] = (90, g["top_y"], g["text_w"], cd["y"] - g["top_y"] - 20)
        b["content"] = b["title"]
        b["speaker"] = ((W - W * cd["s"]) / 2, cd["y"], W * cd["s"], CROP_BOTTOM * cd["s"])
    if t == "broll":
        b["label"] = (50, cap - CAP_H // 2 - 130, 760, 90)
        # full-screen graphic panels: between the top pop-up band and the captions
        b["content"] = (60, g["top_y"] + 170, g["text_w"], cap - CAP_H // 2 - g["top_y"] - 170 - 30)
    if t == "bg_swap":  # person cut out (glides down) over a new background; words above / behind the head
        b["content"] = (60, g["top_y"], g["text_w"], 360)
        b["label"] = (50, cap - CAP_H // 2 - 130, 760, 90)
    return b


def intersects(a, b) -> bool:
    return a and b and a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


# ------------------------------------------------------------------ helpers
def esc(s) -> str:
    return html.escape(str(s), quote=True)


def has_urdu(s: str) -> bool:
    return bool(re.search(r"[؀-ۿ]", s))


def tfont(s: str) -> str:
    return "Nastaliq" if has_urdu(s) else "Poppins"


_ICONS: dict | None = None


def simple_icon(slug: str):
    """Brand icon (simple-icons, CC0) from assets/icons/simple-icons.json."""
    global _ICONS
    if _ICONS is None:
        f = ve.ASSETS / "icons" / "simple-icons.json"
        _ICONS = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return _ICONS.get(slug)


_LOGO_HF: Path | None = None


def resolve_logo(name: str) -> str | None:
    """Official brand logo via `hyperframes media-use resolve --type logo` (theSVG / GitHub / favicon), cached.
    A file assets/logo/<slug>.(svg|png|webp|jpg) provided by the user wins."""
    if not name or _LOGO_HF is None:
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    for ext in (".svg", ".png", ".webp", ".jpg"):
        if (_LOGO_HF / "assets" / "logos" / f"{slug}{ext}").exists():
            return f"assets/logos/{slug}{ext}"
    for ext in (".svg", ".png", ".webp", ".jpg"):
        user = ve.ASSETS / "logo" / f"{slug}{ext}"
        if user.exists():
            link_or_copy(user, _LOGO_HF / "assets" / "logos" / f"{slug}{ext}")
            return f"assets/logos/{slug}{ext}"
    r = npx_hf(["media-use", "resolve", "--type", "logo", "--intent", name, "--project", "."], _LOGO_HF)
    m = re.search(r"\u2192\s*(\S+\.(?:svg|png|webp|jpg))", r.stdout + r.stderr)
    if not m or not (_LOGO_HF / m.group(1)).exists():
        print(f"logo: could not resolve '{name}'")
        return None
    ext = Path(m.group(1)).suffix
    dst = _LOGO_HF / "assets" / "logos" / f"{slug}{ext}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(_LOGO_HF / m.group(1), dst)
    print(f"logo: {name} -> {dst.name}")
    return f"assets/logos/{dst.name}"


def fit_font(text: str, max_w: float, base: int, minimum: int = 38, ratio: float = 0.64, extra_em: float = 0.0) -> int:
    """Font size so a single line of Poppins Black fits max_w (estimate, ~0.64 em per char)."""
    n = max(1, len(text))
    return int(max(minimum, min(base, max_w / (n * ratio + extra_em))))


def fit_scale(pn: dict, w: float, h: float) -> float:
    """Scale factor so a panel's natural layout (sized for a 960 px wide box) fits the zone."""
    kind = pn.get("kind")
    nat_w = 960
    if kind in mg.KINDS:
        nat_h = mg.natural_height(pn) or 800
        return max(0.4, min(1.0, w / mg.natural_width(pn), h / nat_h))
    if kind == "list":
        nat_w = 760
    if kind == "list" or kind == "_list":
        items = pn.get("items", [])
        longest = max([len(x) for x in items] + [1])
        nat_h = (140 if pn.get("title") else 0) + len(items) * 150
        nat_w = max(960, 146 + longest * 74 * 0.6)
    elif kind == "text":
        chars = len(str(pn.get("text", "")))
        lines = max(1, round(chars * 98 * 0.62 / 900 + 0.5))
        nat_h = lines * 118 + (90 if pn.get("sub") else 0)
    elif kind == "stat":
        nat_h = 260 + (100 if pn.get("label") else 0)
    elif kind in ("icon", "logo"):
        nat_h = 380 + (100 if pn.get("label") else 0) + (80 if pn.get("sub") else 0)
    elif kind == "compare":
        n = max(len(pn.get("left", {}).get("items", [])), len(pn.get("right", {}).get("items", [])))
        nat_h = (130 if pn.get("title") else 0) + 210 + n * 100
    elif kind == "quote":
        nat_h = max(1, round(len(str(pn.get("text", ""))) * 84 * 0.6 / 900 + 0.5)) * 100 + 100
    else:
        return 1.0
    return max(0.45, min(1.0, w / nat_w, h / nat_h))


def link_or_copy(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        return
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


# ------------------------------------------------------------------ base video
def build_base(video: Path, segs: list, args, info: dict) -> Path:
    wd = ve.workdir(video)
    base, stamp = wd / "base.mp4", wd / "base.stamp"
    fmt = "9:16" if info["height"] >= info["width"] else "16:9"
    lk = getattr(args, "look", None) or {}
    voice = getattr(args, "voice", None) or ve.CFG["audio"].get("voice", "studio")
    key = json.dumps({"segs": segs, "fmt": fmt, "music": getattr(args, "music", None), "look": lk, "voice": voice, "v": 2})
    if base.exists() and stamp.exists() and stamp.read_text() == key and not args.rebuild_base:
        print("base video up to date (reusing)")
        return base
    b = copy.copy(args)
    b.format, b.fit, b.captions, b.style = fmt, "crop", "none", "basic"
    b.enhance, b.punch_zoom, b.progress_bar, b.sfx = True, False, False, False
    b.caption_style = b.caption_lang = b.words_per_caption = None
    b.crop_x, b.crop_y, b.preview = 0.5, 0.5, False
    b.clean_audio, b.normalize, b.duck = True, True, True
    b.music_volume = getattr(args, "music_volume", None)
    b.look, b.voice = lk, voice
    r = ve.render_core(video, segs, base, b, tag="base", fx={})
    import look
    look.apply_background(base, lk.get("background", "none"), wd)   # blur / studio / colour / image (cutout, cached)
    stamp.write_text(key)
    print(f"base video ready ({r['seconds']}s)")
    return base


# ------------------------------------------------------------------ timeline planning
def plan_timeline(fx: dict, segs: list, total: float, hf: Path):
    R = lambda t: ve.remap_time(float(t), segs)  # noqa: E731
    report = []

    def span(d, dur_default=2.5):
        s = R(d["at"]) if "at" in d else R(d["start"])
        if s is None or s >= total - 0.2:
            return None
        if "duration" in d:
            e = s + float(d["duration"])
        elif "end" in d:
            e = R(d["end"])
            e = total if e is None else e
        else:
            e = s + dur_default
        e = min(total, e)
        return (round(s, 3), round(e, 3)) if e - s > 0.25 else None

    layouts = []
    raw = list(fx.get("layouts", []))
    raw += [{**x, "type": "split"} for x in fx.get("splits", [])]
    raw += [{"start": x["start"], "end": x["end"], "type": "broll",
             "panel": {"kind": "broll", "src": x["src"], "label": x.get("label")}} for x in fx.get("brolls", [])]
    for L in sorted(raw, key=lambda x: float(x.get("start", x.get("at", 0)))):
        sp = span(L, 4)
        if not sp:
            continue
        if layouts and sp[0] < layouts[-1]["end"] + 0.05:
            report.append(f"layout {L['type']} at {L.get('start')} overlaps the previous layout - trimmed")
            sp = (layouts[-1]["end"] + 0.05, sp[1])
            if sp[1] - sp[0] < 1.0:
                report.append("  ...too short after trimming - dropped")
                continue
        pn = dict(L.get("panel") or {})
        if PLATFORM == "reels" and L["type"] == "split" and pn.get("kind") not in (None, "broll"):
            report.append(f"{pn.get('kind')} panel at {L.get('start')}: split -> split_reverse (text must stay above the app UI)")
            L = {**L, "type": "split_reverse"}
        if pn.get("at"):
            pn["times"] = [R(t) if R(t) is not None else sp[0] for t in pn["at"]]
        for key in ("do_at", "dont_at"):
            if pn.get(key):
                pn[key.replace("_at", "_times")] = [R(t) if R(t) is not None else sp[0] for t in pn[key]]
        if pn.get("kind") == "broll":
            p = stock.stock_fetch(pn["src"][6:].strip(), 3.0, hf / "assets" / "broll") if pn["src"].startswith("stock:") \
                else stock.resolve_media(pn["src"])
            dst = hf / "assets" / "broll" / p.name
            if p.resolve() != dst.resolve():
                link_or_copy(p, dst)
            pn["file"] = f"assets/broll/{p.name}"
            pn["srcDur"] = ve.probe(dst)["duration"]
        layouts.append({"type": L["type"], "start": sp[0], "end": sp[1], "panel": pn,
                        "corner": L.get("corner", "tr"), "title": L.get("title")})

    def layout_at(t):
        for L in layouts:
            if L["start"] - 0.05 <= t <= L["end"] + 0.05:
                return L
        return None

    def layouts_during(s, e):
        return [L for L in layouts if L["start"] < e and s < L["end"]]

    overlays = []
    hook = fx.get("hook")
    top_busy = []  # (s, e) occupancy of the top band
    if hook and hook.get("text"):
        he = min(total, float(hook.get("duration", 3)))
        overlays.append({"type": "hook", "start": 0.0, "end": he, "text": hook["text"], "y": hook.get("y")})
        top_busy.append((0.0, he))
    for c in sorted(fx.get("callouts", []), key=lambda c: float(c["at"])):
        sp = span(c)
        if not sp:
            continue
        s, e = sp
        for bs, be in top_busy:  # wait for the top band to be free (max 1.5 s)
            if s < be and bs < e:
                shift = be + 0.1 - s
                s, e = s + shift, e + shift
        if s - sp[0] > 1.5:
            report.append(f"callout '{c['text']}' dropped (top band busy)")
            continue
        bad = [L for L in layouts_during(s, e) if boxes_for(L["type"], 0)["callout"] is None]
        if bad:
            report.append(f"callout '{c['text']}' dropped (layout {bad[0]['type']} has no callout zone)")
            continue
        overlays.append({"type": "callout", "start": s, "end": min(total, e), "text": c["text"], "emoji": c.get("emoji"),
                         "logo": c.get("logo")})
        top_busy.append((s, e))
    for c in sorted(fx.get("stickers", []), key=lambda c: float(c["at"])):  # logo / icon pop with a label
        sp = span(c, 2.6)
        if not sp:
            continue
        s, e = sp
        for bs, be in top_busy:
            if s < be and bs < e:
                shift = be + 0.1 - s
                s, e = s + shift, e + shift
        lbl = c.get("label") or c.get("logo") or ""
        if s - sp[0] > 1.5:
            report.append(f"sticker '{lbl}' dropped (top band busy)")
            continue
        bad = [L for L in layouts_during(s, e) if boxes_for(L["type"], 0)["callout"] is None]
        if bad:
            report.append(f"sticker '{lbl}' dropped (layout {bad[0]['type']} has no top zone)")
            continue
        overlays.append({"type": "sticker", "start": s, "end": min(total, e), "label": c.get("label"),
                         "logo": c.get("logo"), "icon": c.get("icon"), "emoji": c.get("emoji")})
        top_busy.append((s, e))
    for lt in fx.get("lowerThirds", []):
        sp = span(lt, 4)
        if not sp:
            continue
        Ls = layouts_during(*sp)
        types = {L["type"] for L in Ls} or {"full"}
        if len(types) > 1 or not (types <= {"full", "split"}):
            report.append(f"lower third '{lt['name']}' dropped (layout {types} has no lower-third zone)")
            continue
        overlays.append({"type": "lower", "start": sp[0], "end": sp[1], "name": lt["name"], "title": lt.get("title"),
                         "layout": next(iter(types))})
    zooms = []
    for z in fx.get("zooms", []):
        sp = span(z)
        if sp and not layouts_during(*sp):
            zooms.append({"start": sp[0], "end": sp[1], "scale": float(z.get("scale", 1.2))})
        elif sp:
            report.append(f"zoom at {z['start']} skipped (inside a layout)")
    flashes = [R(f["at"]) for f in fx.get("flashes", []) if R(f["at"]) is not None]
    return layouts, overlays, zooms, flashes, layout_at, report


def caption_center_full(fx: dict) -> int:
    hi = SAFE_BOTTOM - 105 if PLATFORM == "reels" else 1700
    if fx.get("captionY"):
        return min(hi, int(fx["captionY"]))
    av = fx.get("avoid") or []
    if av:
        top = min(a[1] for a in av)
        return max(900, min(hi, top - 125))
    return min(hi, geo()["default_cap"])


def validate(layouts, overlays, cues, cap_full, avoid, layout_at, total) -> list:
    """Sample the timeline and check that reserved boxes never intersect."""
    problems = []
    t = 0.0
    seen = set()
    while t < total:
        L = layout_at(t)
        lt = L["type"] if L else "full"
        b = boxes_for(lt, cap_full)
        active = []
        if any(c["s"] <= t < c["e"] for c in cues):
            active.append(("caption", b["caption"]))
        for o in overlays:
            if o["start"] <= t < o["end"]:
                key = {"hook": "callout", "callout": "callout", "sticker": "callout", "lower": "lower"}[o["type"]]
                box = (b[key] if o["type"] not in ("hook", "sticker") or b[key] is None
                       else (90, geo()["top_y"] - 10, geo()["text_w"], 300 if o["type"] == "hook" else 340))
                if box is None:
                    problems.append(f"{t:.1f}s: {o['type']} shown in layout {lt} without a zone")
                else:
                    active.append((o["type"], box))
        if L and b["content"] and not (lt == "broll" and L["panel"].get("kind") == "broll"):
            active.append(("panel", b["content"]))
        if b["speaker"] and lt in ("pip", "pip_circle", "card"):
            active.append(("speaker-box", b["speaker"]))
        if lt in ("full", "broll"):
            for a in avoid:
                active.append(("burned-in", tuple(a)))
        if PLATFORM == "reels":
            for n, bx in active:
                if n in ("caption", "callout", "hook", "lower", "panel") and bx and (bx[1] < SAFE_TOP - 25 or bx[1] + bx[3] > SAFE_BOTTOM + 5):
                    k = ("band", n, lt)
                    if k not in seen:
                        seen.add(k)
                        problems.append(f"{t:.1f}s [{lt}]: {n} outside the app-safe band {SAFE_TOP}-{SAFE_BOTTOM}px")
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                (n1, b1), (n2, b2) = active[i], active[j]
                if lt == "card" and ({n1, n2} <= {"panel", "speaker-box"} or {n1, n2} == {"caption", "speaker-box"}):
                    continue
                if intersects(b1, b2):
                    k = (n1, n2, lt)
                    if k not in seen:
                        seen.add(k)
                        problems.append(f"{t:.1f}s [{lt}]: {n1} overlaps {n2}")
        t += 0.25
    return problems


# ------------------------------------------------------------------ HTML building
CSS_TEMPLATE = """
@font-face { font-family: "Poppins"; font-weight: 900; src: url("assets/fonts/Poppins-Black.ttf"); }
@font-face { font-family: "Poppins"; font-weight: 800; src: url("assets/fonts/Poppins-ExtraBold.ttf"); }
@font-face { font-family: "Nastaliq"; src: url("assets/fonts/NotoNastaliqUrdu.ttf"); }
@font-face { font-family: "Inter"; font-weight: 100 900; src: url("assets/fonts/Inter.ttf"); }
@font-face { font-family: "PlayfairI"; font-style: italic; font-weight: 400 900; src: url("assets/fonts/PlayfairDisplay-Italic.ttf"); }
@font-face { font-family: "Naskh"; font-weight: 400 700; src: url("assets/fonts/NotoNaskhArabic.ttf"); }
@font-face { font-family: "Marker"; src: url("assets/fonts/PermanentMarker-Regular.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Hand"; font-weight: 700; src: url("assets/fonts/Caveat-Bold.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Mono"; font-weight: 400; src: url("assets/fonts/JetBrainsMono-Regular.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Mono"; font-weight: 700; src: url("assets/fonts/JetBrainsMono-Bold.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Bangers"; src: url("assets/fonts/Bangers-Regular.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Shrikhand"; src: url("assets/fonts/Shrikhand-Regular.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Pixel"; font-weight: 400 700; src: url("assets/fonts/PixelifySans.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "Anton"; src: url("assets/fonts/Anton-Regular.woff2") format("woff2"); font-display: block; }
@font-face { font-family: "TiltNeon"; src: url("assets/fonts/TiltNeon-Regular.woff2") format("woff2"); font-display: block; }
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { width: 1080px; height: 1920px; overflow: hidden; background: #000; }
#root { position: relative; width: 1080px; height: 1920px; overflow: hidden; background: #050505; }
.layer { position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; }
#spk-clip { z-index: 20; overflow: hidden; transform-origin: 0 0; }
#spk-punch, #spk-move { position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; transform-origin: 540px 634px; }
#spk-move video { width: 1080px; height: 1920px; object-fit: cover; display: block; }
#ring { z-index: 21; position: absolute; border: 38px solid ACCENT; opacity: 0; transform-origin: 0 0; box-shadow: 0 0 0 10px #0006; }
.panel { position: absolute; left: 0; width: 1080px; overflow: hidden; z-index: 10; }
.pin { position: absolute; left: 0; top: 0; width: 100%; height: 100%; }
.panel video { position: absolute; left: 0; top: 0; width: 100%; height: 100%; object-fit: cover; }
.gbg { position: absolute; inset: 0; background: linear-gradient(170deg, #161616 0%, #0a0a0a 55%, #050505 100%); }
.dots { position: absolute; left: -200px; top: -200px; right: -200px; bottom: -200px;
        background-image: repeating-linear-gradient(45deg, #ffffff0b 0 3px, transparent 3px 46px); opacity: 1; }
.content { position: absolute; display: flex; flex-direction: column; justify-content: center; }
.ptitle { font: 900 84px Poppins; color: ACCENT; margin-bottom: 40px; line-height: 1.1; }
.item { display: flex; align-items: center; gap: 30px; margin-bottom: 34px; }
.chk { width: 116px; height: 116px; flex: none; border-radius: 30px; background: #ffffff22; display: flex;
       align-items: center; justify-content: center; font: 900 66px Poppins; color: #111; }
.itxt { font: 800 74px Poppins; color: #fff; line-height: 1.1; }
.ktext { display: flex; flex-wrap: wrap; justify-content: center; gap: 6px 26px; text-align: center; }
.kw { display: inline-block; font: 900 98px Poppins; color: #fff; line-height: 1.12; text-shadow: 0 8px 30px #0009; }
.ksub { margin-top: 34px; text-align: center; font: 800 52px Poppins; color: #bdbdbd; }
.hlw { background: ACCENT; color: #0a0a0a !important; padding: 0 14px; border-radius: 12px; text-shadow: none !important; }
.logotile { width: 340px; height: 340px; border-radius: 96px; background: #fff; display: flex; align-items: center;
            justify-content: center; margin: 0 auto 40px; box-shadow: 0 24px 70px #0008, 0 0 0 12px ACCENT; }
.logotile img { width: 66%; height: 66%; object-fit: contain; }
.light .gbg { background: linear-gradient(170deg, #ffffff 0%, #f6f6f6 60%, #ececec 100%); }
.light .dots { background-image: repeating-linear-gradient(45deg, #0000000a 0 3px, transparent 3px 46px); }
.light .ptitle { color: #0a0a0a; }
.light .itxt, .light .kw, .light .slabel, .light .cmpi, .light .quote { color: #0a0a0a; text-shadow: none; }
.light .chk { background: #00000012; }
.light .ksub { color: #555; }
.light .stat { color: #0a0a0a; text-shadow: none; }
.light .cmpcol { background: #0000000a; border-color: #00000018; }
.light .logotile { box-shadow: 0 18px 50px #0003, 0 0 0 12px ACCENT; }
.light .blabel { background: #0a0a0acc; }
.stk { display: flex; flex-direction: column; align-items: center; }
.stktile { width: 200px; height: 200px; border-radius: 56px; background: #fff; display: flex; align-items: center; justify-content: center;
           box-shadow: 0 18px 50px #000a, 0 0 0 10px ACCENT; }
.stktile img { width: 68%; height: 68%; object-fit: contain; }
.stklabel { margin-top: 22px; font: 900 58px Poppins; color: #0a0a0a; background: ACCENT; padding: 8px 30px; border-radius: 18px; box-shadow: 0 12px 34px #0009; }
.pilllogo { width: 74px; height: 74px; border-radius: 22px; background: #fff; display: flex; align-items: center; justify-content: center; }
.pilllogo img { width: 76%; height: 76%; object-fit: contain; }
.cutout { position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; z-index: 22; }
.cutout video { width: 1080px; height: 1920px; object-fit: cover; display: block; }
.stat { text-align: center; font: 900 260px Poppins; color: ACCENT; line-height: 1; text-shadow: 0 12px 40px #0009; }
.slabel { text-align: center; font: 900 80px Poppins; color: #fff; margin-top: 10px; }
.icobox { width: 340px; height: 340px; border-radius: 96px; display: flex; align-items: center; justify-content: center;
          margin: 0 auto 40px; box-shadow: 0 24px 70px #000a, 0 0 0 12px ACCENT; }
.cmp { display: flex; gap: 30px; width: 100%; }
.cmpcol { flex: 1 1 0; min-width: 0; overflow-wrap: break-word; background: #ffffff14; border-radius: 40px; padding: 44px 24px; border: 4px solid #ffffff22; }
.cmph { font: 900 80px Poppins; margin-bottom: 30px; text-align: center; }
.cmpi { font: 800 60px Poppins; color: #fff; margin: 22px 0; text-align: center; line-height: 1.15; }
.quote { font: 900 84px Poppins; color: #fff; line-height: 1.18; text-align: center; }
.qby { margin-top: 30px; font: 800 50px Poppins; color: ACCENT; text-align: center; }
.blabel { position: absolute; left: 50px; bottom: 50px; padding: 16px 32px; border-radius: 22px; background: #000b;
          font: 800 50px Poppins; color: #fff; }
.cap { position: absolute; left: 60px; width: 960px; height: 210px; z-index: 40; display: flex; align-items: center; justify-content: center; }
.capin { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 0 22px; }
.cw { display: inline-block; color: #fff; text-shadow: 0 0 7px #000, 0 0 7px #000, 0 0 3px #000, 0 8px 20px #000c; }
.cw.ur { font-family: Nastaliq; font-size: 92px; line-height: 1.95; }
.cw.lat { font: 900 68px Poppins; }
.ovl { position: absolute; z-index: 50; left: 0; width: 1080px; display: flex; flex-direction: column; align-items: center; }
.hookl { font: 900 84px Poppins; color: #111; padding: 8px 38px; border-radius: 22px; margin-bottom: 18px; box-shadow: 0 16px 44px #000a; }
.pill { display: flex; align-items: center; gap: 20px; font: 900 64px Poppins; color: #111; background: ACCENT;
        padding: 16px 40px; border-radius: 999px; border: 6px solid #111; box-shadow: 0 14px 40px #000a; }
.lt { position: absolute; z-index: 50; left: 50px; display: flex; }
.ltbar { width: 18px; background: ACCENT; border-radius: 9px; margin-right: 24px; }
.ltname { font: 900 68px Poppins; color: #fff; background: #111d; padding: 10px 30px; border-radius: 16px; }
.lttitle { display: inline-block; margin-top: 12px; font: 800 42px Poppins; color: #111; background: ACCENT; padding: 8px 24px; border-radius: 12px; }
.flash { position: absolute; inset: 0; z-index: 60; background: #fff; opacity: 0; }
#prog { position: absolute; left: 0; bottom: 0; height: 14px; width: 1080px; background: ACCENT; z-index: 70; transform-origin: 0 50%; }
.cardtitle { position: absolute; left: 60px; width: 960px; top: 100px; height: 200px; z-index: 30; display: flex; align-items: center; justify-content: center; text-align: center; }
.cardtitle span { font: 900 72px Poppins; color: #111; background: #FFD400; padding: 12px 34px; border-radius: 22px; line-height: 1.15; box-shadow: 0 14px 40px #000a; }
"""


class Builder:
    def __init__(self):
        self.html: list[str] = []
        self.js: list[str] = []
        self.n = 0

    def uid(self, p="e"):
        self.n += 1
        return f"{p}{self.n}"

    def tw(self, s: str):
        self.js.append(s)


def st_js(st: dict) -> str:
    t, r, b, l, rad = st["inset"]
    return (f'{{clipPath:"inset({t:.0f}px {r:.0f}px {b:.0f}px {l:.0f}px round {rad:.0f}px)",x:{st["x"]:.1f},y:{st["y"]:.1f},'
            f'scale:{st["s"]},autoAlpha:{st["alpha"]}}}')


def build_panel(B: Builder, L: dict, total: float) -> None:
    pn, t = L["panel"], L["type"]
    s, e = L["start"], L["end"]
    pid = B.uid("pn")
    D = geo()["D"]
    if t == "split":
        top, h, frm = D, H - D, "yPercent:100"
    elif t == "split_reverse":
        top, h, frm = 0, D, "yPercent:-100"
    else:
        top, h, frm = 0, 1920, "opacity:0"
    dur = round(e - s + 0.5, 3)
    zones = boxes_for(t, CAP_FULL)
    b = zones["content"]
    lb = zones.get("label")
    inner = []
    kind = pn.get("kind")
    paper = THEME.get("backdrop") == "kit"   # a style kit (paper, brutal, terminal, chalk)
    # panel box (canvas px) and the sliding sheet ("pin") inside it. Paper splits get a torn edge that overlaps
    # the speaker a little, plus room for the paper's drop shadow.
    TEAR, SH = 44, 40
    torn = bool(THEME.get("torn")) and t in ("split", "split_reverse")
    if torn and t == "split_reverse":
        p_top, p_h, pin_top, pin_h = 0, h + TEAR + SH, 0, h + TEAR
    elif torn:
        p_top = top - TEAR - SH
        p_h, pin_top, pin_h = H - p_top, SH, h + TEAR
    else:
        p_top, p_h, pin_top, pin_h = top, h, 0, h
    origin = p_top + pin_top   # canvas y of the sheet's top edge
    clip_out = clip_in = ""
    if torn:
        edge = "bottom" if t == "split_reverse" else "top"
        seed = int(s * 100)
        clip_out = f'clip-path:{torn_clip(pin_h, edge, seed)};'
        clip_in = f' style="clip-path:{torn_clip(pin_h, edge, seed, inner=True)}"'
    if kind == "broll":
        clip_d, src_d, k = e - s + 0.5, max(0.5, pn.get("srcDur", 5) - 0.05), 0
        vs = []
        while k * src_d < clip_d:
            vid = B.uid("bv")
            vs.append(f'<video id="{vid}" src="{pn["file"]}" data-start="{s + k * src_d:.3f}" '
                      f'data-duration="{min(src_d, clip_d - k * src_d):.3f}" data-track-index="2" muted playsinline></video>')
            k += 1
        inner.append("".join(vs))
        if pn.get("label") and lb:
            inner.append(f'<div class="blabel" id="{B.uid("bl")}" style="bottom:auto;left:{lb[0]}px;top:{lb[1] - origin}px">{esc(pn["label"])}</div>')
    else:
        dots = B.uid("dt")
        inner.append(f'<div class="gbg"{clip_in}></div><div class="dots" id="{dots}"{clip_in}></div>')
        if not THEME.get("still"):  # kit backgrounds (ruled paper, scanlines...) stay still
            B.tw(f'tl.fromTo("#{dots}",{{x:0,y:0}},{{x:52,y:52,duration:{e - s:.3f},ease:"none"}},{s:.3f});')
        if b is None:
            b = (60, 160, 960, 1600)
        cy = b[1] - origin
        k = fit_scale(pn, b[2], b[3])
        box = (f'left:{b[0]}px;top:{cy}px;width:{b[2] / k:.0f}px;height:{b[3] / k:.0f}px;'
               f'transform:scale({k:.3f});transform-origin:0 0'
               + (';justify-content:flex-start' if t == "bg_swap" else ''))
        cid = B.uid("ct")
        mg_html = mg.build(B, pn, s, e, box, cid, ACCENT, tfont, resolve_logo)
        if mg_html:
            inner.append(mg_html)
        elif kind == "list":
            items = pn.get("items", [])
            times = pn.get("times") or [s + 0.4 + i * 0.7 for i in range(len(items))]
            rows = []
            tid = B.uid("lt")
            for i, it in enumerate(items):
                rid, kid = B.uid("li"), B.uid("ck")
                logos = pn.get("logos") or []
                lg = resolve_logo(logos[i]) if i < len(logos) and logos[i] else None
                lgh = f'<div class="pilllogo" style="width:96px;height:96px;flex:none"><img src="{lg}" alt=""></div>' if lg else ""
                rows.append(f'<div class="item" id="{rid}"><div class="chk" id="{kid}">{i + 1}</div>{lgh}'
                            f'<div class="itxt" style="font-family:{tfont(it)}">{esc(it)}</div></div>')
                ti = max(s + 0.3, times[i])
                B.tw(f'tl.fromTo("#{rid}",{{x:-140,opacity:0}},{{x:0,opacity:1,duration:0.4,ease:"back.out(1.7)"}},{ti:.3f});')
                B.tw(f'tl.to("#{kid}",{{backgroundColor:"{ACCENT}",duration:0.2}},{ti + 0.15:.3f});')
                B.tw(f'tl.set("#{kid}",{{textContent:"✓"}},{ti + 0.15:.3f});')
            title = f'<div class="ptitle" id="{tid}">{esc(pn["title"])}</div>' if pn.get("title") else ""
            if title:
                B.tw(f'tl.fromTo("#{tid}",{{scale:0.5,opacity:0}},{{scale:1,opacity:1,duration:0.4,ease:"back.out(2)"}},{s + 0.15:.3f});')
                mg.title_fx(B.tw, tid, s + 0.15)
            inner.append(f'<div class="content" id="{cid}" style="{box}">{title}{"".join(rows)}</div>')
        elif kind == "text":
            words = str(pn.get("text", "")).split()
            ws = []
            for i, w in enumerate(words):
                wid = B.uid("kw")
                hl = ' hlw' if i % 3 == 1 else ''
                ws.append(f'<span class="kw{hl}" id="{wid}" style="font-family:{tfont(w)}">{esc(w)}</span>')
                B.tw(f'tl.fromTo("#{wid}",{{y:70,opacity:0,scale:0.7}},{{y:0,opacity:1,scale:1,duration:0.35,ease:"back.out(2)"}},{s + 0.2 + i * 0.09:.3f});')
            sub = f'<div class="ksub">{esc(pn["sub"])}</div>' if pn.get("sub") else ""
            inner.append(f'<div class="content" id="{cid}" style="{box}"><div class="ktext">{"".join(ws)}</div>{sub}</div>')
        elif kind == "stat":
            nid = B.uid("st")
            v = pn.get("value", 0)
            dec = 0 if float(v).is_integer() else 1
            B.tw(f'(function(){{const o={{v:0}};tl.to(o,{{v:{v},duration:0.9,ease:"power3.out",onUpdate:function(){{'
                 f'document.getElementById("{nid}").textContent="{esc(pn.get("prefix", ""))}"+o.v.toFixed({dec})+"{esc(pn.get("suffix", ""))}";}}}},{s + 0.2:.3f});}})();')
            B.tw(f'tl.fromTo("#{nid}",{{scale:0.4}},{{scale:1,duration:0.5,ease:"back.out(2)"}},{s + 0.2:.3f});')
            lab = f'<div class="slabel">{esc(pn["label"])}</div>' if pn.get("label") else ""
            inner.append(f'<div class="content" id="{cid}" style="{box}"><div class="stat" id="{nid}">{esc(pn.get("prefix", ""))}0{esc(pn.get("suffix", ""))}</div>{lab}</div>')
        elif kind == "logo" or (kind == "icon" and re.fullmatch(r"[A-Za-z][A-Za-z0-9 .\-]+", pn.get("icon", ""))
                                 and not simple_icon(pn.get("icon", "").lower())):
            src = resolve_logo(pn.get("logo") or pn.get("icon"))
            iid = B.uid("lg")
            tile = (f'<div class="logotile" id="{iid}"><img src="{src}" alt=""></div>' if src else
                    f'<div class="logotile" id="{iid}"><span style="font:900 120px Poppins;color:#111">{esc((pn.get("logo") or "?")[:2])}</span></div>')
            lab = f'<div class="slabel">{esc(pn["label"])}</div>' if pn.get("label") else ""
            sub = f'<div class="ksub" style="color:{ACCENT}">{esc(pn["sub"])}</div>' if pn.get("sub") else ""
            B.tw(f'tl.fromTo("#{iid}",{{scale:0,rotation:-15}},{{scale:1,rotation:0,duration:0.55,ease:"back.out(1.8)"}},{s + 0.15:.3f});')
            inner.append(f'<div class="content" id="{cid}" style="{box}">{tile}{lab}{sub}</div>')
        elif kind == "icon":
            ic = simple_icon(pn.get("icon", "")) if re.fullmatch(r"[a-z0-9.\-]+", pn.get("icon", "")) else None
            iid = B.uid("ic")
            if ic:
                fill = "#111" if ic["hex"].upper() in ("F7DF1E", "FFA116", "61DAFB", "25D366", "6FDA44") else "#fff"
                glyph = f'<svg viewBox="0 0 24 24" width="200" height="200"><path d="{ic["path"]}" fill="{fill}"/></svg>'
                bg = f'#{ic["hex"]}'
            else:
                glyph = f'<span style="font-size:190px;line-height:1">{esc(pn.get("icon", "⭐"))}</span>'
                bg = "#ffffff"
            lab = f'<div class="slabel">{esc(pn["label"])}</div>' if pn.get("label") else ""
            sub = f'<div class="ksub" style="color:{ACCENT}">{esc(pn["sub"])}</div>' if pn.get("sub") else ""
            B.tw(f'tl.fromTo("#{iid}",{{scale:0,rotation:-20}},{{scale:1,rotation:0,duration:0.5,ease:"back.out(2)"}},{s + 0.15:.3f});')
            inner.append(f'<div class="content" id="{cid}" style="{box}"><div class="icobox" id="{iid}" style="background:{bg}">{glyph}</div>{lab}{sub}</div>')
        elif kind == "compare":
            cols = []
            for side, col in (("left", "#ff6b6b"), ("right", "#4ade80")):
                d = pn.get(side, {})
                cl = B.uid("cc")
                its = "".join(f'<div class="cmpi">{esc(x)}</div>' for x in d.get("items", []))
                # a long word in a wide kit font (Limelight, Anton caps + tracking) must fit its half of the panel
                lw = max((len(x) for x in str(d.get("title", "")).split()), default=1)
                fs = min(80, int(390 / max(1, lw) / 0.85))
                cols.append(f'<div class="cmpcol" id="{cl}"><div class="cmph" style="color:{col};font-size:{fs}px !important">{esc(d.get("title", ""))}</div>{its}</div>')
                B.tw(f'tl.fromTo("#{cl}",{{y:120,opacity:0}},{{y:0,opacity:1,duration:0.45,ease:"back.out(1.6)"}},{s + (0.2 if side == "left" else 0.6):.3f});')
            ctl = B.uid("ctt")
            title = f'<div class="ptitle ctr" id="{ctl}" style="text-align:center">{esc(pn["title"])}</div>' if pn.get("title") else ""
            if title:
                mg.title_fx(B.tw, ctl, s + 0.1)
            inner.append(f'<div class="content" id="{cid}" style="{box}">{title}<div class="cmp">{"".join(cols)}</div></div>')
        elif kind == "quote":
            qid = B.uid("q")
            by = f'<div class="qby">— {esc(pn["by"])}</div>' if pn.get("by") else ""
            B.tw(f'tl.fromTo("#{qid}",{{opacity:0,y:60}},{{opacity:1,y:0,duration:0.5,ease:"power3.out"}},{s + 0.2:.3f});')
            inner.append(f'<div class="content" id="{cid}" style="{box}"><div id="{qid}"><div class="quote">“{esc(pn.get("text", ""))}”</div>{by}</div></div>')
    pin = B.uid("pi")
    theme = pn.get("theme") or L.get("theme") or ve.CFG.get("brand", {}).get("panel_theme", "dark")
    if paper:  # kit panels: "ink" = dark text on light, "dark" = light text on dark; "light" panels -> .alt variant
        cls = "panel" + (" light" if THEME.get("panels") == "ink" else "") + (" alt" if theme == "light" else "")
        pcls = "pin torn" if torn else ("pin sheet" if THEME.get("enter") == "sheet" else "pin")
    else:
        cls, pcls = "panel" + (" light" if theme == "light" else ""), "pin"
    pstyle = (f'top:{p_top}px;height:{p_h}px;visibility:hidden'
              + (f';z-index:25;filter:drop-shadow(0 {14 if t == "split_reverse" else -14}px 16px rgba(0,0,0,.45))' if torn else ""))
    B.html.append(f'<div id="{pid}" class="{cls}" style="{pstyle}">'
                  f'<div class="{pcls}" id="{pin}" style="top:{pin_top}px;height:{pin_h}px;{clip_out}">{"".join(inner)}</div></div>')
    B.tw(f'tl.set("#{pid}",{{autoAlpha:1}},{s - 0.05:.3f});')
    B.tw(f'tl.set("#{pid}",{{autoAlpha:0}},{s - 0.05 + dur:.3f});')
    enter = THEME.get("enter") if paper and not torn and t not in ("split", "split_reverse") else None
    if enter == "sheet":  # a sheet of paper slides in crooked, and is pulled away sideways
        B.tw(f'tl.fromTo("#{pin}",{{yPercent:104,rotation:7}},{{yPercent:0,rotation:0,duration:0.55,ease:"power3.out"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{xPercent:-112,rotation:-9,duration:0.45,ease:"power3.in"}},{e:.3f});')
    elif enter == "slide":  # hard, snappy slide up with a little overshoot
        B.tw(f'tl.fromTo("#{pin}",{{yPercent:100}},{{yPercent:0,duration:0.5,ease:"back.out(1.3)"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{yPercent:-100,duration:0.4,ease:"power3.in"}},{e:.3f});')
    elif enter == "wipe":  # drawn on left to right, erased right to left
        B.tw(f'tl.fromTo("#{pin}",{{clipPath:"inset(0% 100% 0% 0%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:0.6,ease:"power2.inOut"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{clipPath:"inset(0% 0% 0% 100%)",duration:0.45,ease:"power2.in"}},{e:.3f});')
    elif enter == "flicker":  # CRT power-on flicker / power-off
        B.tw(f'tl.fromTo("#{pin}",{{opacity:0,scaleY:0.02}},{{opacity:1,scaleY:1,duration:0.35,ease:"steps(5)"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{opacity:0,scaleY:0.02,duration:0.3,ease:"steps(4)"}},{e:.3f});')
    elif enter == "pop":  # comic panel punches in, tilted, and flies out
        B.tw(f'tl.fromTo("#{pin}",{{scale:0.4,rotation:-12,opacity:0}},{{scale:1,rotation:0,opacity:1,duration:0.45,ease:"back.out(2.2)"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{scale:1.3,rotation:8,opacity:0,duration:0.35,ease:"power3.in"}},{e:.3f});')
    elif enter == "plot":  # plotted top to bottom like a printer, wiped away upwards
        B.tw(f'tl.fromTo("#{pin}",{{clipPath:"inset(0% 0% 100% 0%)"}},{{clipPath:"inset(0% 0% 0% 0%)",duration:0.7,ease:"power1.inOut"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{clipPath:"inset(100% 0% 0% 0%)",duration:0.4,ease:"power2.in"}},{e:.3f});')
    elif enter == "neon":  # tube sign stutters on, then switches off
        for k, (dt, op) in enumerate([(0, 0), (0.05, 0.7), (0.1, 0.1), (0.16, 0.9), (0.21, 0.3), (0.28, 1)]):
            B.tw(f'tl.set("#{pin}",{{opacity:{op}}},{s + dt:.3f});')
        B.tw(f'tl.set("#{pin}",{{opacity:0.4}},{e:.3f});')
        B.tw(f'tl.set("#{pin}",{{opacity:1}},{e + 0.06:.3f});')
        B.tw(f'tl.to("#{pin}",{{opacity:0,duration:0.2,ease:"power2.in"}},{e + 0.12:.3f});')
    elif enter == "pixel":  # blocky stepped zoom in / out
        B.tw(f'tl.fromTo("#{pin}",{{scale:0,opacity:1}},{{scale:1,duration:0.35,ease:"steps(6)"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{scale:0,duration:0.3,ease:"steps(5)"}},{e:.3f});')
    elif enter == "smash":  # smashes in from big and blurred, the frame shakes on impact, blasts out
        B.tw(f'tl.fromTo("#{pin}",{{scale:2.2,opacity:0,filter:"blur(30px)"}},{{scale:1,opacity:1,filter:"blur(0px)",duration:0.28,ease:"power4.in"}},{s:.3f});')
        for k, (dx, dy) in enumerate([(-18, 10), (14, -12), (-10, 6), (7, -5), (-3, 2), (0, 0)]):
            B.tw(f'tl.to("#{pin}",{{x:{dx},y:{dy},duration:0.04,ease:"none"}},{s + 0.28 + k * 0.04:.3f});')
        B.tw(f'tl.to("#{pin}",{{scale:1.4,opacity:0,filter:"blur(18px)",duration:0.3,ease:"power3.in"}},{e:.3f});')
    elif enter == "groovy":  # bouncy swirl in, swirl out
        B.tw(f'tl.fromTo("#{pin}",{{scale:0.7,rotation:-8,yPercent:30,opacity:0}},{{scale:1,rotation:0,yPercent:0,opacity:1,duration:0.6,ease:"elastic.out(1,0.6)"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{scale:0.7,rotation:8,yPercent:-30,opacity:0,duration:0.4,ease:"back.in(1.6)"}},{e:.3f});')
    else:
        to_val = "opacity:1" if frm.startswith("opacity") else frm.split(":")[0] + ":0"
        B.tw(f'tl.fromTo("#{pin}",{{{frm}}},{{{to_val},duration:0.45,ease:"power3.out"}},{s:.3f});')
        B.tw(f'tl.to("#{pin}",{{{"opacity:0" if t not in ("split", "split_reverse") else frm},duration:0.4,ease:"power3.in"}},{e:.3f});')
    if t == "card" and L.get("title"):
        ctid = B.uid("cd")
        tb = zones["title"]
        B.html.append(f'<div id="{ctid}" class="clip cardtitle" data-start="{s:.3f}" data-duration="{e - s:.3f}" data-track-index="3" '
                      f'style="left:{tb[0]}px;top:{tb[1]}px;width:{tb[2]}px;height:{tb[3]}px">'
                      f'<span id="{ctid}i" style="font-family:{tfont(L["title"])};font-size:{min(72, max(44, fit_font(L["title"], 2 * (tb[2] - 70), 72)))}px">{esc(L["title"])}</span></div>')
        B.tw(f'tl.fromTo("#{ctid}i",{{y:-60,opacity:0}},{{y:0,opacity:1,duration:0.45,ease:"back.out(1.8)"}},{s + 0.2:.3f});')


def head_top(cutout: Path, t: float):
    """Top edge (canvas px) of the person in a cutout, from its alpha channel."""
    import numpy as np
    r = subprocess.run([ve.FFMPEG, "-v", "error", "-c:v", "libvpx-vp9", "-ss", f"{t:.2f}", "-i", str(cutout), "-frames:v", "1",
                        "-vf", "alphaextract,scale=270:480", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    if r.returncode != 0 or len(r.stdout) < 270 * 480:
        return None
    a = np.frombuffer(r.stdout[:270 * 480], dtype=np.uint8).reshape(480, 270)
    rows = np.where((a > 128).mean(axis=1) > 0.04)[0]
    return int(rows[0] * 4) if len(rows) else None


_SFX_LEN: dict = {}


def sfx_len(src: str) -> float:
    if src not in _SFX_LEN:
        f = ve.ASSETS / "sfx" / Path(src).name
        _SFX_LEN[src] = ve.probe(f)["duration"] if f.exists() else 1.0
    return _SFX_LEN[src]


def build_html(*, total, fps, cues, rtl, layouts, overlays, zooms, flashes, cuts, cap_full, sfx_list) -> str:
    B = Builder()
    if backdrop_html(total):
        B.html.append(backdrop_html(total))
    # speaker
    B.html.append('<div id="spk-clip" class="layer"><div id="spk-punch"><div id="spk-move">'
                  f'<video id="speaker" src="assets/base.mp4" data-start="0" data-duration="{total:.3f}" data-track-index="0" '
                  'data-has-audio="true" playsinline></video></div></div></div><div id="ring"></div>')
    B.tw(f"tl.set('#spk-clip',{st_js(FULL)},0);")
    prev_end, prev_state = -1.0, FULL
    D = 0.45
    for i, L in enumerate(layouts):
        st = speaker_state(L)
        frm = prev_state if L["start"] - prev_end < 0.6 else FULL
        B.tw(f'tl.fromTo("#spk-clip",{st_js(frm)},{{...{st_js(st)},duration:{D},ease:"power3.inOut",immediateRender:false}},{L["start"]:.3f});')
        B.tw(f'tl.fromTo("#spk-move",{{y:0,scale:1}},{{y:{st["my"]},scale:{st["ms"]},duration:{D},ease:"power3.inOut",immediateRender:false}},{L["start"]:.3f});')
        B.tw(f'tl.set("#spk-punch",{{scale:1,rotation:0,x:0}},{L["start"]:.3f});')
        if st["ring"]:
            t_, r_, b_, l_, rad = st["inset"]
            # ring lives in canvas space: offset = clip transform + scaled inset (clip-path is scaled with the clip)
            B.tw(f'tl.set("#ring",{{left:0, top:0, width:{W - l_ - r_}, height:{H - t_ - b_}, borderRadius:{rad}, '
                 f'x:{st["x"] + l_ * st["s"]:.1f}, y:{st["y"] + t_ * st["s"]:.1f}, scale:{st["s"]}}},{L["start"]:.3f});')
            B.tw(f'tl.fromTo("#ring",{{opacity:0}},{{opacity:1,duration:0.3,immediateRender:false}},{L["start"] + D - 0.1:.3f});')
            B.tw(f'tl.to("#ring",{{opacity:0,duration:0.15}},{L["end"] - 0.05:.3f});')
        nxt = layouts[i + 1] if i + 1 < len(layouts) else None
        if not nxt or nxt["start"] - L["end"] >= 0.6:
            B.tw(f'tl.fromTo("#spk-clip",{st_js(st)},{{...{st_js(FULL)},duration:{D},ease:"power3.inOut",immediateRender:false}},{L["end"]:.3f});')
            B.tw(f'tl.fromTo("#spk-move",{{y:{st["my"]},scale:{st["ms"]}}},{{y:0,scale:1,duration:{D},ease:"power3.inOut",immediateRender:false}},{L["end"]:.3f});')
        prev_end, prev_state = L["end"], st
        build_panel(B, L, total)
        if L["type"] == "bg_swap" and L.get("cutout"):
            cw, cv = B.uid("cw"), B.uid("cv")
            s0, e0 = L["start"], L["end"]
            B.html.append(f'<div class="cutout" id="{cw}" style="visibility:hidden"><video id="{cv}" src="{L["cutout"]}" '
                          f'data-start="{L["cut_start"]:.3f}" data-duration="{L["cut_dur"]:.3f}" data-track-index="1" '
                          f'data-layout-allow-occlusion muted playsinline></video></div>')
            B.tw(f'tl.set("#{cw}",{{autoAlpha:1}},{s0:.3f});')
            sh = L.get("shift", 0)
            if sh:  # glide the person down to make room for the words, and back before the swap ends
                B.tw(f'tl.fromTo("#{cw}",{{y:0}},{{y:{sh},duration:0.6,ease:"power3.inOut",immediateRender:false}},{s0 + 0.05:.3f});')
                B.tw(f'tl.to("#{cw}",{{y:0,duration:0.5,ease:"power3.inOut"}},{e0 - 0.5:.3f});')
            B.tw(f'tl.to("#{cw}",{{opacity:0,duration:0.3,ease:"power2.in"}},{e0 + 0.12:.3f});')
            B.tw(f'tl.set("#{cw}",{{autoAlpha:0}},{e0 + 0.45:.3f});')

    def in_layout(t):
        return any(L["start"] - 0.1 <= t <= L["end"] + 0.5 for L in layouts)

    # the style's edit grammar (tools/grammar.py): jump-cut camera moves + signature transitions
    G = grammar.get(THEME.get("name", ""))
    cut_events = []
    grammar.cut_moves(B, G, cuts, in_layout, total, cut_events)
    grammar.transitions(B, G, layouts, total, cut_events)
    for ev in cut_events:
        ev.setdefault("colors", vfx.RECIPES.get(THEME.get("name", ""), {}).get("colors", ["#ffffff", "#FFD84D"]))
    VFX_EVENTS.extend(cut_events)
    for z in zooms:
        B.tw(f'tl.to("#spk-punch",{{scale:{z["scale"]},duration:0.45,ease:"power2.out"}},{z["start"]:.3f});')
        B.tw(f'tl.to("#spk-punch",{{scale:1,duration:0.35,ease:"power2.inOut"}},{max(z["start"] + 0.5, z["end"] - 0.35):.3f});')

    # captions (position depends on the layout at cue start)
    def layout_type_at(t):
        for L in layouts:
            if L["start"] <= t < L["end"]:
                return L["type"]
        return "full"

    def join_spans(spans, rtl):
        # In RTL captions, keep runs of consecutive Latin words in reading order (e.g. "Cloud Primero").
        if not rtl:
            return "".join(spans)
        out, run = [], []
        for sp in spans + [None]:
            if sp is not None and ' lat"' in sp:
                run.append(sp)
                continue
            if len(run) > 1:
                out.append('<span class="ltrrun" style="display:inline-flex;direction:ltr;gap:inherit;align-items:inherit">' + "".join(run) + '</span>')
            else:
                out.extend(run)
            run = []
            if sp is not None:
                out.append(sp)
        return "".join(out)

    for c in cues:
        cid = B.uid("cp")
        box = boxes_for(layout_type_at(c["s"] + 0.05), cap_full)["caption"]
        spans = []
        editorial = CAPTION.get("style") == "editorial"
        emph = pick_emphasis(c["words"], EMPHASIS) if editorial else None
        for j, w in enumerate(c["words"]):
            wid = B.uid("w")
            cls = "ur" if has_urdu(w["w"]) else "lat"
            ws = max(c["s"], w["s"])
            we = c["words"][j + 1]["s"] if j + 1 < len(c["words"]) else c["e"]
            if editorial:
                kind = "ed-e" if j == emph else "ed-n"
                spans.append(f'<span class="cw {kind} {cls}" id="{wid}">{esc(w["w"])}</span>')
                if kind == "ed-e":
                    dx = 70 if rtl else -70
                    B.tw(f'tl.fromTo("#{wid}",{{opacity:0,x:{dx}}},{{opacity:1,x:0,duration:0.22,ease:"power3.out"}},{ws:.3f});')
                else:
                    B.tw(f'tl.fromTo("#{wid}",{{opacity:0,scale:1.12}},{{opacity:1,scale:1,duration:0.1,ease:"power2.out"}},{ws:.3f});')
                continue
            spans.append(f'<span class="cw {cls}" id="{wid}">{esc(w["w"])}</span>')
            B.tw(f'tl.set("#{wid}",{{attr:{{class:"cw {cls} on"}},scale:1.1}},{ws:.3f});')
            if we < c["e"] - 0.01:
                B.tw(f'tl.set("#{wid}",{{attr:{{class:"cw {cls}"}},scale:1}},{max(we, ws + 0.04):.3f});')
        B.html.append(f'<div id="{cid}" class="clip cap" data-start="{c["s"]:.3f}" data-duration="{max(0.1, c["e"] - c["s"]):.3f}" '
                      f'data-track-index="4" style="left:{box[0]}px;width:{box[2]}px;top:{box[1]}px"><div class="capin" id="{cid}i" style="direction:{"rtl" if rtl else "ltr"}">'
                      f'{join_spans(spans, rtl)}</div></div>')
        B.tw(grammar.cap_in(G, f"#{cid}i", c["s"]))

    # overlays
    for o in overlays:
        oid = B.uid("ov")
        dur = o["end"] - o["start"]
        if o["type"] == "hook":
            lines = o["text"].split("\n")
            ls = []
            for i, ln in enumerate(lines):
                lid = B.uid("hk")
                bg = "var(--grad);color:var(--on)" if i % 2 == 0 else "#fff"
                rot = -2 if i % 2 == 0 else 2
                fs = fit_font(ln, geo()["text_w"] - 80, 84)
                ls.append(f'<div class="hookl" id="{lid}" style="background:{bg};font-family:{tfont(ln)};font-size:{fs}px">{esc(ln)}</div>')
                B.tw(f'tl.fromTo("#{lid}",{{scale:0,rotation:{rot * 4}}},{{scale:1,rotation:{rot},duration:0.45,ease:"back.out(2)"}},{o["start"] + 0.05 + i * 0.12:.3f});')
                B.tw(f'tl.to("#{lid}",{{scale:0,opacity:0,duration:0.25,ease:"power2.in"}},{o["end"] - 0.25:.3f});')
            B.html.append(f'<div id="{oid}" class="clip ovl" data-start="{o["start"]:.3f}" data-duration="{dur:.3f}" data-track-index="5" style="top:{o.get("y") or geo()["top_y"] - 10}px;left:90px;width:{geo()["text_w"]}px">{"".join(ls)}</div>')
        elif o["type"] == "callout":
            pid = B.uid("pl")
            lsrc = resolve_logo(o["logo"]) if o.get("logo") else None
            emo = (f'<span class="pilllogo"><img src="{lsrc}" alt=""></span>' if lsrc else
                   f'<span style="font-size:62px">{esc(o["emoji"])}</span>' if o.get("emoji") else "")
            B.html.append(f'<div id="{oid}" class="clip ovl" data-start="{o["start"]:.3f}" data-duration="{dur:.3f}" data-track-index="5" style="top:{geo()["top_y"]}px;left:90px;width:{geo()["text_w"]}px">'
                          f'<div class="pill" id="{pid}" style="font-family:{tfont(o["text"])};font-size:{fit_font(o["text"], geo()["text_w"] - 100, 64, extra_em=1.4 if o.get("emoji") else 0)}px">{emo}{esc(o["text"])}</div></div>')
            B.tw(f'tl.fromTo("#{pid}",{{scale:0}},{{scale:1,duration:0.4,ease:"back.out(2.2)"}},{o["start"]:.3f});')
            B.tw(f'tl.to("#{pid}",{{scale:0,duration:0.22,ease:"power2.in"}},{o["end"] - 0.22:.3f});')
        elif o["type"] == "sticker":
            tid = B.uid("sk")
            ic = simple_icon(o["icon"]) if o.get("icon") else None
            lsrc = resolve_logo(o["logo"]) if o.get("logo") else None
            if lsrc:
                glyph = f'<img src="{lsrc}" alt="">'
            elif ic:
                glyph = f'<svg viewBox="0 0 24 24" width="130" height="130"><path d="{ic["path"]}" fill="#{ic["hex"]}"/></svg>'
            else:
                glyph = f'<span style="font-size:120px;line-height:1">{esc(o.get("emoji") or "*")}</span>'
            lab = (f'<div class="stklabel" style="font-size:{fit_font(o["label"], geo()["text_w"] - 80, 58)}px">{esc(o["label"])}</div>'
                   if o.get("label") else "")
            B.html.append(f'<div id="{oid}" class="clip ovl" data-start="{o["start"]:.3f}" data-duration="{dur:.3f}" data-track-index="5" '
                          f'style="top:{geo()["top_y"]}px;left:90px;width:{geo()["text_w"]}px"><div class="stk" id="{tid}">'
                          f'<div class="stktile">{glyph}</div>{lab}</div></div>')
            B.tw(f'tl.fromTo("#{tid}",{{scale:0,rotation:-12,y:-40}},{{scale:1,rotation:0,y:0,duration:0.55,ease:"back.out(1.9)"}},{o["start"]:.3f});')
            B.tw(f'tl.to("#{tid}",{{scale:0,opacity:0,duration:0.25,ease:"power3.in"}},{o["end"] - 0.25:.3f});')
        elif o["type"] == "lower":
            box = boxes_for(o["layout"], cap_full)["lower"]
            iid = B.uid("lt")
            title = f'<div><span class="lttitle">{esc(o["title"])}</span></div>' if o.get("title") else ""
            B.html.append(f'<div id="{oid}" class="clip lt" data-start="{o["start"]:.3f}" data-duration="{dur:.3f}" data-track-index="5" style="top:{box[1]}px">'
                          f'<div id="{iid}" style="display:flex"><div class="ltbar"></div><div><div class="ltname">{esc(o["name"])}</div>{title}</div></div></div>')
            B.tw(f'tl.fromTo("#{iid}",{{x:-900}},{{x:0,duration:0.55,ease:"power3.out"}},{o["start"]:.3f});')
            B.tw(f'tl.to("#{iid}",{{x:-900,duration:0.4,ease:"power3.in"}},{o["end"] - 0.4:.3f});')
    for f in flashes:
        fid = B.uid("fl")
        B.html.append(f'<div id="{fid}w" class="clip" data-start="{f:.3f}" data-duration="0.4" data-track-index="6" style="position:absolute;inset:0;z-index:60">'
                      f'<div class="flash" id="{fid}"></div></div>')
        B.tw(f'tl.fromTo("#{fid}",{{opacity:0.9}},{{opacity:0,duration:0.35,ease:"power2.out"}},{f:.3f});')
    vfx.render(B, VFX_EVENTS)
    B.html.append('<div id="prog"></div>')
    if THEME.get("name", "").startswith("lemo:"):
        B.html.append('<div id="kitfx"></div>')      # the look's full-frame film texture (tools/lemokit.py)
    B.tw(f'tl.fromTo("#prog",{{scaleX:0}},{{scaleX:1,duration:{total:.3f},ease:"none"}},0);')
    for k, (t, src, vol) in enumerate(sfx_list):
        d = min(sfx_len(src), max(0.2, total - t))
        B.html.append(f'<audio id="sfx{k}" src="{src}" data-start="{t:.3f}" data-duration="{d:.2f}" data-track-index="{8 + k % 4}" data-volume="{vol}"></audio>')

    return f"""<!doctype html>
<html lang="en" data-resolution="portrait">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1080, height=1920" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js" integrity="sha384-XmJ9SoHtVOHoQUcKvFAzVXwdkKo1Ie3bhmSoIAkcdsHGaIrVJIkmozyq0FJeb/Ly" crossorigin="anonymous"></script>
<style>{theme_css()}</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{total:.3f}" data-fps="{fps}" data-width="{W}" data-height="{H}">
{chr(10).join(B.html)}
</div>
<script>
window.__timelines = window.__timelines || {{}};
const tl = gsap.timeline({{ paused: true }});
{chr(10).join(B.js)}
window.__timelines["main"] = tl;
</script>
</body>
</html>
"""


# ------------------------------------------------------------------ command
def npx_hf(args: list, cwd: Path, capture=True):
    npx = shutil.which("npx.cmd") or shutil.which("npx")
    cmd = [npx, "--yes", f"hyperframes@{HF_VERSION}", *map(str, args)]
    if capture:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return subprocess.run(cmd, cwd=cwd)


def cmd_hyper(args):
    video = ve.resolve_video(args.video)
    wd = ve.workdir(video)
    info = ve.probe(video)
    if info["height"] < info["width"]:
        sys.exit("ERROR: the HyperFrames engine currently supports vertical (9:16) videos")
    edl_path = wd / "edl.json"
    segs = ([(s["start"], s["end"]) for s in ve.load_json(edl_path)["segments"]] if edl_path.exists()
            else [(0.0, info["duration"])])
    total = round(sum(e - s for s, e in segs), 3)
    fx = ve.load_json(wd / "fx.json") if (wd / "fx.json").exists() else {}
    global PLATFORM, CROP_BOTTOM
    PLATFORM = args.platform or fx.get("platform") or ve.CFG.get("brand", {}).get("platform", "reels")
    wide = [a for a in (fx.get("avoid") or []) if a[2] >= W * 0.5 and a[1] > H * 0.4]
    CROP_BOTTOM = min([a[1] for a in wide] + [H])
    import parts
    import lemokit
    cf = wd / "style_choice.json" if (wd / "style_choice.json").exists() else parts.parent_file(ve.vname(video), "style_choice.json")
    choice = ve.load_json(cf) if cf else {}     # a part uses the main project's choice
    picked = (f"lemo:{choice['style']}" if choice.get("source") == "lemo-opuscar" and lemokit.has_kit(choice.get("style", ""))
              else choice.get("style") if choice.get("source") == "kit" else None)
    theme = getattr(args, "theme", None) or fx.get("theme") or picked or ve.CFG.get("brand", {}).get("theme", "paper")
    set_theme(theme)
    # a theme with its own look (paper) wins over the config defaults; fx.json / CLI still override it
    THEME["typography"] = fx.get("typography") or THEME.get("typography") or ve.CFG.get("brand", {}).get("typography", "default")
    EMPHASIS.clear()
    EMPHASIS.update(w.lower() for w in fx.get("emphasis", []))
    CAPTION.clear()
    CAPTION.update({"style": getattr(args, "caption_style", None) or fx.get("captionStyle") or THEME.get("caption")
                    or ve.CFG.get("captions", {}).get("highlight_style"),
                    "color": getattr(args, "caption_color", None) or fx.get("captionColor") or ve.CFG.get("captions", {}).get("highlight_color")})
    print(f"platform: {PLATFORM} | theme: {theme}")
    hf = wd / "hf"
    for sub in ("assets/fonts", "assets/sfx", "assets/broll"):
        (hf / sub).mkdir(parents=True, exist_ok=True)

    part = parts.part_info(ve.vname(video))
    args.look = fx.get("look") or choice.get("look") or {}       # colour grade, DSLR light, background (tools/look.py)
    args.voice = fx.get("voice") or choice.get("voice") or ve.CFG["audio"].get("voice", "studio")
    print(f"look: {args.look or 'natural grade + DSLR light'} | voice: {args.voice}")
    base = build_base(video, segs, args, info)
    link_or_copy(base, hf / "assets" / "base.mp4")
    if (hf / "assets" / "base.mp4").stat().st_size != base.stat().st_size:
        (hf / "assets" / "base.mp4").unlink()
        link_or_copy(base, hf / "assets" / "base.mp4")
    for f in ("NotoNastaliqUrdu.ttf", "Poppins-Black.ttf", "Poppins-ExtraBold.ttf", "Inter.ttf", "PlayfairDisplay-Italic.ttf",
              "NotoNaskhArabic.ttf", "PermanentMarker-Regular.woff2", "Caveat-Bold.woff2", "JetBrainsMono-Regular.woff2",
              "JetBrainsMono-Bold.woff2", "Bangers-Regular.woff2", "Shrikhand-Regular.woff2", "TiltNeon-Regular.woff2", "PixelifySans.woff2", "Anton-Regular.woff2"):
        link_or_copy(ve.FONTS / f, hf / "assets" / "fonts" / f)
    for f in (ve.ASSETS / "sfx").glob("*.mp3"):
        link_or_copy(f, hf / "assets" / "sfx" / f.name)
    if theme.startswith("lemo:"):
        lemokit.copy_fonts(lemokit.load(theme[5:]), hf)
    global _LOGO_HF
    _LOGO_HF = hf
    tmpl = Path(__file__).resolve().parent / "hf_template"
    for f in ("package.json", "hyperframes.json", "meta.json"):
        if (tmpl / f).exists() and not (hf / f).exists():
            shutil.copy2(tmpl / f, hf / f)

    # captions
    cues, rtl = [], False
    if (wd / "transcript.json").exists() and not args.no_captions:
        tr = ve.load_json(wd / "transcript.json")
        rtl = tr.get("language") in ("ur", "ar", "fa")
        words = ve.remap_words(tr, segs)
        grouped = ve.group_cues(words, args.words_per_caption or 3, 2.6)
        cues = [{"s": round(c[0], 3), "e": round(c[1], 3),
                 "words": [{"s": round(w["start"], 3), "w": w["word"]} for w in c[3]]} for c in grouped]
        ve.write_srt(grouped, parts.final_path(ve.vname(video), ext=".srt"))

    if part and fx.get("partTag", True):          # "Part 2/3" on top of the hook of every part
        tag, hook = f"Part {part['index']}/{part['count']}", dict(fx.get("hook") or {})
        if "part" not in hook.get("text", "").lower():
            hook["text"] = tag + ("\n" + hook["text"] if hook.get("text") else "")
            hook.setdefault("duration", 2.5)
        fx = dict(fx, hook=hook)
    layouts, overlays, zooms, flashes, layout_at, report = plan_timeline(fx, segs, total, hf)
    cap_full = caption_center_full(fx)
    global CAP_FULL
    CAP_FULL = cap_full
    cuts, off = [], 0.0
    for s, e in segs[:-1]:
        off += e - s
        cuts.append(round(off, 3))

    # background swap: cut the speaker out of the base video (HyperFrames remove-background, cached)
    for L in layouts:
        if L["type"] != "bg_swap":
            continue
        cs, ce = max(0.0, L["start"] - 0.15), min(total, L["end"] + 0.5)
        key = f"cut_{cs:.2f}_{ce:.2f}".replace(".", "_")
        out = hf / "assets" / "cutouts" / f"{key}.webm"
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            chunk = out.with_suffix(".src.mp4")
            ve.run([ve.FFMPEG, "-y", "-v", "error", "-ss", f"{cs:.3f}", "-t", f"{ce - cs:.3f}", "-i", base, "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "30", chunk])
            print(f"cutting out the speaker {cs:.1f}-{ce:.1f}s (about {int((ce - cs) * 30 / 1.1)} s on CPU) ...")
            r = npx_hf(["remove-background", chunk, "-o", out], hf)
            chunk.unlink(missing_ok=True)
            if r.returncode != 0 or not out.exists():
                print((r.stdout + r.stderr)[-800:])
                sys.exit("ERROR: remove-background failed")
        L["cutout"], L["cut_start"], L["cut_dur"] = f"assets/cutouts/{out.name}", cs, ce - cs
        head = head_top(out, 0.15 + (L["end"] - L["start"]) / 2)
        need = geo()["top_y"] + 360   # text block 200-560 px
        L["shift"] = int(max(0, min(420, need - head))) if head is not None else 0
        print(f"bg_swap {L['start']:.1f}s: head top at {head}px -> person glides down {L['shift']}px")

    # sound design (Pixabay-licensed sfx from the HyperFrames media skill)
    SFX = lambda n: f"assets/sfx/{n}.mp3"  # noqa: E731
    sfx = []
    if any(o["type"] == "hook" for o in overlays):
        sfx += [(0.0, SFX("whoosh-cinematic"), 0.45), (0.12, SFX("impact-bass-1"), 0.3)]
    for L in layouts:
        sfx.append((L["start"], SFX("riser") if L["type"] == "bg_swap" else SFX("whoosh-short"), 0.35))
        if THEME.get("click"):  # the sheet lands / the card clicks into place
            sfx.append((L["start"] + 0.45, SFX("click-soft"), 0.5))
        elif THEME.get("impact"):  # bass hit when the panel smashes in
            sfx.append((L["start"] + 0.28, SFX("impact-bass-1"), 0.5))
        for t in (L["panel"].get("times") or []):
            sfx.append((t, SFX("click-soft"), 0.55))
        if L["panel"].get("kind") in ("stat", "logo", "icon"):
            sfx.append((L["start"] + 0.2, SFX("sparkle"), 0.35))
    for o in overlays:
        if o["type"] == "callout":
            sfx.append((o["start"], SFX("pop"), 0.45))
        if o["type"] == "sticker":
            sfx += [(o["start"], SFX("pop"), 0.45), (o["start"] + 0.15, SFX("sparkle"), 0.25)]
        if o["type"] == "lower":
            sfx.append((o["start"], SFX("whoosh"), 0.3))
    for z in zooms:
        sfx.append((z["start"], SFX("whoosh-short"), 0.25))
    for f in flashes:
        sfx.append((f, SFX("impact-bass-1"), 0.35))
    sfx = sorted(x for x in sfx if x[0] < total - 0.3)

    manual = []
    for m in fx.get("vfxEvents", []):
        t = ve.remap_time(float(m["at"]), segs)
        if t is not None:
            manual.append(dict(m, at=t))
    VFX_EVENTS[:] = vfx.plan(THEME.get("name", ""), layouts, overlays, flashes, total, str(fx.get("vfx", "normal")), manual)
    if VFX_EVENTS:
        print(f"vfx: {len(VFX_EVENTS)} effects ({THEME.get('name')} style)")

    problems = validate(layouts, overlays, cues, cap_full, fx.get("avoid") or [], layout_at, total)
    for r in report:
        print("plan:", r)
    for p in problems:
        print("OVERLAP:", p)
    if problems and not args.force:
        sys.exit(f"ERROR: {len(problems)} overlap problem(s) - fix fx.json (or --force)")

    if THEME.get("backdrop") == "mesh":
        write_backdrop(hf, total)
    page = build_html(total=total, fps=round(min(60, info["fps"])), cues=cues, rtl=rtl, layouts=layouts,
                      overlays=overlays, zooms=zooms, flashes=flashes, cuts=cuts, cap_full=cap_full, sfx_list=sfx)
    (hf / "index.html").write_text(page, encoding="utf-8")
    counts = {}
    for L in layouts:
        counts[L["type"]] = counts.get(L["type"], 0) + 1
    print(f"composition: {total:.1f}s | layouts {counts} | {len(overlays)} overlays | {len(zooms)} zooms | "
          f"{len(cues)} captions | {len(sfx)} sfx")

    r = npx_hf(["lint", "."], hf)
    lint_out = (r.stdout + r.stderr)
    m = re.search(r"(\d+) error(?:\(s\)|s)?, (\d+) warning(?:\(s\)|s)?", lint_out)
    print("lint:", m.group(0) if m else lint_out.strip()[-400:])
    if m and int(m.group(1)) > 0:
        print(lint_out[-3000:])
        sys.exit("ERROR: lint errors")

    if getattr(args, "preview", False):
        r = npx_hf(["preview", "--background"], hf)
        st = npx_hf(["preview", "--status"], hf)
        txt = st.stdout + st.stderr + r.stdout + r.stderr
        urls = re.findall(r"Studio\s+(https?://\S+)", txt) or re.findall(r"https?://(?:localhost|127\.0\.0\.1):\d+\S*", txt)
        print("PREVIEW:", urls[0] if urls else txt[-600:])
        print("Open that link in your browser to watch the edit before rendering "
              f"(stop it with: ve.py preview {args.video} --stop).")
        return
    if args.snap or args.snap_only:
        times = args.snap or ",".join(f"{(L['start'] + L['end']) / 2:.2f}" for L in layouts) or "1,5,10"
        print("snapshot times (edited timeline):", times)
        r = npx_hf(["snapshot", ".", "--at", times], hf)
        sheet = re.findall(r"(\S+contact-sheet\.jpg)", r.stdout + r.stderr)
        print("snapshots:", sheet[-1] if sheet else (r.stdout + r.stderr)[-500:])
    if args.snap_only:
        return

    out = Path(args.out).resolve() if args.out else parts.final_path(ve.vname(video))
    br = ve.CFG.get("encode", {}).get("final_bitrate", "10M")
    rargs = ["render", ".", "-o", out, "--quiet"] + (["--quality", "draft"] if args.draft else
                                                      ["--video-bitrate", br, "--max-bitrate", ve.CFG.get("encode", {}).get("max_bitrate", "14M")])
    if args.start is not None:
        rargs += ["--start", args.start]
    if args.end is not None:
        rargs += ["--end", args.end]
    if args.workers:
        rargs += ["--workers", args.workers]
    if ve.nvenc_works():  # NVIDIA hardware encoding (needs driver 610+ for this FFmpeg); Chrome capture already uses the GPU
        rargs += ["--gpu"]
        print("encoder: NVENC (GPU)")
    else:
        print("encoder: CPU (update the NVIDIA driver to 610+ to enable GPU encoding)")
    print(f"rendering {out.name} with HyperFrames ... (progress: ve.py progress {video.name})")
    t0 = time.time()
    (wd / "progress.txt").write_text(f"{out.name}: rendering with HyperFrames (started {time.strftime('%H:%M:%S')})\n")
    r = npx_hf(rargs, hf, capture=False)
    el = time.time() - t0
    (wd / "progress.txt").write_text(f"{out.name}: {'DONE' if r.returncode == 0 else 'FAILED'} in {int(el // 60)}m{int(el % 60):02d}s\n")
    if r.returncode != 0:
        sys.exit(f"ERROR: hyperframes render failed (exit {r.returncode})")
    print(json.dumps({"output": str(out), "duration": total, "original_duration": round(info["duration"], 2),
                      "render_seconds": round(el, 1)}, indent=2))


def cmd_preview(args):
    if args.stop:
        name = args.video.strip("/\\")
        video = ve.WORK / name / "source.mp4" if (ve.RAW / name).is_dir() else ve.resolve_video(args.video)
        hf = ve.WORK / ve.vname(video) / "hf"
        r = npx_hf(["preview", "--stop"], hf)
        print((r.stdout + r.stderr).strip()[-300:] or "preview stopped")
        return
    a = _default_args(args.video)
    a.preview = True
    a.platform = args.platform
    cmd_hyper(a)


def _default_args(video: str, **kw):
    import argparse
    d = dict(video=video, out=None, draft=False, start=None, end=None, workers=None, snap=None, snap_only=False,
             force=False, no_captions=False, words_per_caption=None, music=None, music_volume=None,
             rebuild_base=False, platform=None, preview=False, theme=None, caption_style=None, caption_color=None)
    d.update(kw)
    return argparse.Namespace(**d)


GALLERY = [
    {"kind": "flow", "title": "Hiring Process", "steps": [{"text": "Apply", "icon": "📝"}, {"text": "HR Round", "icon": "🤝"},
                                                          {"text": "Coding Test", "icon": "💻"}, {"text": "Offer!", "icon": "🎉"}]},
    {"kind": "timeline", "title": "My Journey", "items": [{"title": "2023", "sub": "Started coding"}, {"title": "2024", "sub": "First internship"},
                                                          {"title": "2025", "sub": "Full-time developer"}]},
    {"kind": "bars", "title": "Time Spent", "items": [{"label": "Coding", "value": 60}, {"label": "Meetings", "value": 25},
                                                      {"label": "Learning", "value": 15}], "suffix": "%"},
    {"kind": "ring", "value": 80, "suffix": "%", "label": "skip AI-generated CVs"},
    {"kind": "dodont", "title": "Your CV", "do": ["Plain & professional", "Real projects"], "dont": ["AI photos", "Fake skills"]},
    {"kind": "doc", "title": "The Perfect CV", "name": "Your Name", "sections": ["Skills", "Projects", "GitHub + LinkedIn"]},
    {"kind": "email", "to": "hr@company.com", "subject": "Internship application",
     "body": "Hi! I'm a CS student and I'd love to join your team as an intern."},
    {"kind": "code", "file": "app.js", "lines": ["const skills = ['js', 'react'];", "function apply(company) {", "  return send(cv, company);", "}"]},
    {"kind": "search", "query": "software engineering intern", "results": [{"title": "Frontend Intern", "sub": "Lahore - Remote"},
                                                                          {"title": "Backend Intern", "sub": "Karachi - Onsite"}]},
    {"kind": "phone", "title": "Jobs", "items": ["Frontend Intern", "React Developer", "QA Intern", "UI Designer"]},
    {"kind": "list", "title": "Before You Apply", "items": ["Basic Concepts", "Core Programming", "OOP"]},
    {"kind": "compare", "title": "Course vs Internship", "left": {"title": "Course", "items": ["Basics", "Theory"]},
     "right": {"title": "Internship", "items": ["Real work", "Team"]}},
    {"kind": "stat", "value": 10, "prefix": "5-", "label": "Companies"},
    {"kind": "logo", "logo": "LinkedIn", "label": "Best platform", "sub": "for internships"},
    {"kind": "text", "text": "Build your concepts before using AI"},
    {"kind": "quote", "text": "Know every line of your own code", "by": "Senior dev"},
]


def cmd_gallery(args):
    """Showcase of every panel template (dark + light) -> output/_gallery/."""
    wd = ve.WORK / "_gallery"
    wd.mkdir(parents=True, exist_ok=True)
    seg = 4.5
    total = len(GALLERY) * seg + 1
    src = wd / "source.mp4"
    if not src.exists() or abs(ve.probe(src)["duration"] - total) > 0.5:
        ve.run([ve.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x202020:s=1080x1920:r=30:d={total}",
                "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo", "-t", f"{total}", "-c:v", "libx264", "-preset", "veryfast",
                "-c:a", "aac", "-shortest", src])
    layouts = []
    for i, pn in enumerate(GALLERY):
        pn = dict(pn, theme="light" if i % 2 else "dark")
        layouts.append({"start": 0.5 + i * seg, "end": 0.5 + i * seg + seg - 0.6, "type": "broll", "panel": pn})
    ve.save_json(wd / "fx.json", {"layouts": layouts})
    (wd / "edl.json").unlink(missing_ok=True)
    a = _default_args(str(src), no_captions=True, snap_only=not args.render, draft=args.render, theme=args.theme,
                      snap=",".join(f"{0.5 + i * seg + 3.2:.1f}" for i in range(len(GALLERY))))
    if args.render:
        a.snap = None
    cmd_hyper(a)


DEMO_WORDS = ("So today I will show you how to get your first internship . "
              "First build strong basics then apply on LinkedIn every day . "
              "Most students never do this . Eighty percent skip it").split()


def cmd_styles(args):
    """Style board: the same short demo (hook, split + flow, pip + list, stat) rendered in every style,
    4 snapshots per style -> output/_styles/style-board.jpg (+ one JPG per style). With a video/project,
    the demo uses a 16 s clip of it, so the user sees their own footage in each style."""
    themes = [t.strip() for t in args.only.split(",")] if args.only else list(STYLE_INFO)
    bad = [t for t in themes if t not in THEMES and not t.startswith("lemo:")]
    if bad:
        sys.exit(f"unknown style(s): {bad} - choose from {list(THEMES)}")
    out = ve.OUT / "_styles"
    out.mkdir(parents=True, exist_ok=True)
    dur = 16.5
    demo = ve.WORK / "_styles_demo.mp4"
    if args.video:
        src = ve.resolve_video(args.video)
        at = args.at if args.at is not None else min(20.0, max(0.0, ve.probe(src)["duration"] - dur - 1))
        vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
        ve.run([ve.FFMPEG, "-y", "-v", "error", "-ss", f"{at:.2f}", "-t", f"{dur}", "-i", src, "-vf", vf, "-r", "30",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", demo])
    else:
        ve.run([ve.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"gradients=s=1080x1920:r=30:d={dur}:speed=0.01",
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{dur}", "-c:v", "libx264", "-preset", "veryfast",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", demo])
    # demo transcript (English) and edit
    segs, cur, t = [], [], 0.4
    for w in DEMO_WORDS:
        if w == ".":
            segs.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur), "words": cur})
            cur, t = [], t + 0.35
            continue
        cur.append({"start": round(t, 2), "end": round(t + 0.3, 2), "word": w, "prob": 1.0})
        t += 0.36
    if cur:
        segs.append({"start": cur[0]["start"], "end": cur[-1]["end"], "text": " ".join(x["word"] for x in cur), "words": cur})
    fx = {"hook": {"text": "Your FIRST\ninternship", "duration": 2.8},
          "layouts": [
              {"start": 3.2, "end": 7.8, "type": "split_reverse", "panel": {
                  "kind": "flow", "title": "The Plan", "at": [3.6, 4.4, 5.2],
                  "steps": [{"text": "Learn basics", "icon": "📚"}, {"text": "Apply daily", "icon": "🚀"}, {"text": "Get hired", "icon": "🎉"}]}},
              {"start": 8.3, "end": 12.3, "type": "pip", "panel": {
                  "kind": "list", "title": "Your CV", "items": ["Real projects", "GitHub link", "One page"], "at": [8.6, 9.0, 9.4]}},
              {"start": 12.8, "end": 16.2, "type": "broll", "panel": {"kind": "stat", "value": 80, "suffix": "%", "label": "skip this step"}}]}
    snaps = "1.6,6.6,11.2,15.0"
    board_rows = []
    base_from = None
    for th in themes:
        fn = th.replace(":", "-")          # lemo:<look> -> a file-safe name
        d = ve.WORK / f"_style-{fn}"
        d.mkdir(parents=True, exist_ok=True)
        src = d / "source.mp4"
        src.unlink(missing_ok=True)
        link_or_copy(demo, src)
        ve.save_json(d / "transcript.json", {"language": "en", "segments": segs})
        ve.save_json(d / "fx.json", dict(fx, theme=th))
        (d / "edl.json").unlink(missing_ok=True)
        if base_from and not (d / "base.mp4").exists():   # the cut/cleaned base video is the same for every style
            for f in ("base.mp4", "base.stamp"):
                shutil.copy2(base_from / f, d / f)
        print(f"\n=== style: {th} - {STYLE_INFO.get(th, '')}")
        cmd_hyper(_default_args(str(src), snap=snaps, snap_only=True, theme=th))
        base_from = base_from or d
        shots = ve.WORK / f"_style-{fn}" / "hf" / ".hyperframes" / "artifacts" / "snapshots"
        latest = max(shots.iterdir(), key=lambda p: p.stat().st_mtime)
        frames = sorted(latest.glob("frame-*.png"))[:4]
        row = out / f"{fn}.jpg"
        label = STYLE_INFO.get(th, th).replace(":", "\\:").replace("'", "").replace(",", "\\,")
        inputs = sum([["-i", str(f)] for f in frames], [])
        filt = "".join(f"[{i}:v]scale=360:640[s{i}];" for i in range(len(frames)))
        filt += "".join(f"[s{i}]" for i in range(len(frames))) + f"hstack=inputs={len(frames)},pad=iw:ih+90:0:90:color=0x141414," \
                f"drawtext=fontfile=assets/fonts/Poppins-Black.ttf:text='{label}':x=24:y=28:fontsize=28:fontcolor=white"
        ve.run([ve.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex", filt, "-frames:v", "1", "-q:v", "3", row],
               cwd=ve.ROOT)
        board_rows.append(row)
        shutil.rmtree(ve.OUT / f"_style-{fn}", ignore_errors=True)   # demo captions .srt, not needed
    if len(board_rows) > 1:
        inputs = sum([["-i", str(r)] for r in board_rows], [])
        ve.run([ve.FFMPEG, "-y", "-v", "error", *inputs, "-filter_complex",
                "".join(f"[{i}:v]" for i in range(len(board_rows))) + f"vstack=inputs={len(board_rows)}",
                "-frames:v", "1", "-q:v", "3", out / "style-board.jpg"])
    print("\nSTYLE BOARD:", out / ("style-board.jpg" if len(board_rows) > 1 else board_rows[0].name))
    for r in board_rows:
        print("  ", r)


def cmd_clean(args):
    name = args.video.strip("/\\")
    if name and "/" not in name and "\\" not in name and (ve.RAW / name).is_dir():
        name = ve.safe_name(name)          # project: never merge just to delete
        video, original = ve.WORK / name / "source.mp4", ve.RAW / name
    else:
        video = ve.resolve_video(args.video)
        original = video
    wd = ve.WORK / ve.vname(video)
    import parts
    dirs = [wd] + [ve.WORK / pn for pn in parts.parts_of(ve.vname(video))]   # with the parts of a split video
    if not wd.exists():
        print(f"nothing to clean in {wd}")
    for d in dirs:
        if d.exists():
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) / 1e6
            shutil.rmtree(d)
            print(f"removed {d} ({size:.0f} MB)")
    if args.all:
        for f in list(ve.OUT.glob(f"{ve.vname(video)}_*")) + [ve.OUT / ve.vname(video)]:
            if f.is_dir():
                shutil.rmtree(f)
            elif f.exists():
                f.unlink()
            print(f"removed {f}")
    print(f"kept: original {original}" + ("" if args.all else f" and finished files in {ve.OUT}"))


def add_parsers(sub):
    p = sub.add_parser("hyper", help="HyperFrames render (layouts, split/PiP, graphics, captions)")
    p.add_argument("video")
    p.add_argument("--out")
    p.add_argument("--draft", action="store_true", help="fast draft quality")
    p.add_argument("--start", type=float)
    p.add_argument("--end", type=float)
    p.add_argument("--workers")
    p.add_argument("--snap", help="comma separated seconds to snapshot before rendering")
    p.add_argument("--snap-only", action="store_true", help="build + lint + snapshots, no render")
    p.add_argument("--force", action="store_true", help="render even if the overlap validator complains")
    p.add_argument("--no-captions", action="store_true")
    p.add_argument("--words-per-caption", type=int)
    p.add_argument("--music")
    p.add_argument("--music-volume", type=float)
    p.add_argument("--rebuild-base", action="store_true")
    p.add_argument("--platform", choices=["reels", "youtube"], help="reels = keep text clear of TikTok/Reels/Shorts UI")
    p.add_argument("--preview", action="store_true", help="build, then open the browser preview instead of rendering")
    p.add_argument("--theme", help="visual theme: a kit (paper, comic, ...) or lemo:<look> (default from fx.json / the picker / config)")
    p.add_argument("--caption-style", choices=["editorial", "pill", "karaoke", "box", "neon", "pop", "color", "paper", "brutal", "terminal", "chalk", "comic", "blueprint", "neon-sign", "retro", "pixel", "hero"])
    p.add_argument("--caption-color", help="highlight colour of the spoken word, e.g. #FFE14D")
    p.set_defaults(fn=cmd_hyper)

    p = sub.add_parser("preview", help="open the edit in the HyperFrames browser preview (no render)")
    p.add_argument("video")
    p.add_argument("--stop", action="store_true", help="stop the preview server")
    p.add_argument("--platform", choices=["reels", "youtube"])
    p.set_defaults(fn=cmd_preview)

    p = sub.add_parser("gallery", help="snapshot (or --render) a showcase of every motion-graphics template")
    p.add_argument("--render", action="store_true")
    p.add_argument("--theme", help="theme to show the templates in (a kit or lemo:<look>)")
    p.set_defaults(fn=cmd_gallery)

    p = sub.add_parser("styles", help="style board: the same demo in every edit style (to pick a style before editing)")
    p.add_argument("video", nargs="?", help="project / video to use as the demo footage (default: a plain gradient)")
    p.add_argument("--at", type=float, help="start second of the 16 s demo clip taken from the video")
    p.add_argument("--only", help="comma-separated styles, e.g. paper,brutal")
    p.set_defaults(fn=cmd_styles)

    p = sub.add_parser("clean", help="delete work/<video>/ (keeps raw original and output)")
    p.add_argument("video")
    p.add_argument("--all", action="store_true", help="also delete this video's files in output/")
    p.set_defaults(fn=cmd_clean)
