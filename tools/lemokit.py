"""Lemo-Opuscar edit kits: the whole edit (panels, titles, captions, cuts, transitions, effects, film texture and
the speaker's colour) in one Lemo-Opuscar look, so nothing comes from the 10 built-in kits.

Every look that can be used for "Edit my video" has a kit file assets/kits/<slug>.json (our own values, written from the
look's STYLE.md and demo; the library itself is never changed). fx.json "theme": "lemo:<slug>" uses it; when the user
picked a Lemo-Opuscar look in the picker (mode edit), `hyper` uses it automatically.

Kit file (all keys optional except name; colours are #hex):
{
  "name": "Risograph Print", "about": "one line for the picker",
  "bg": "#F4EEE2", "bg2": "#EDE3CF",          panel background (gradient from bg to bg2)
  "alt": "#FFE800",                           alternate panel background ("theme": "light" panels)
  "texture": "halftone", "tex": "#0078BF22",  panel pattern: halftone | dots | grid | lines | hatch | scanlines | paper | grain | none
  "ink": "#1b1b1b", "sub": "#555555",         text on panels / secondary text
  "card": "#ffffff", "card_ink": "#1b1b1b",   cards, list items, boxes
  "accent": "#FF48B0", "accent2": "#0078BF", "accent3": "#FFE800",
  "accent_ink": "#111111", "accent3_ink": "#111111",   text on accent / accent3 fills (optional: black or white is picked)
  "dark": false,                              true = light text on dark panels
  "title_font": "Bricolage Grotesque", "body_font": "Jost",   built-in: Poppins Inter PlayfairI Marker Hand Mono Bangers
                                              Shrikhand Pixel Anton TiltNeon, or any family in assets/fonts/kits/fonts.json
                                              (the looks' own OFL fonts; their files and weights are added automatically)
  "title_weight": 800, "body_weight": 600, "upper": false, "tracking": "0.02em",
  "line": 0, "line_color": "#1b1b1b", "radius": 6,    outline width / colour, corner radius of boxes
  "shadow": "offset",                         none | soft | hard | offset (accent2 offset, misregistered print) | glow
  "title_mark": "block",                      underline | block | none (how titles are marked)
  "stat": "offset",                           solid | outline | offset | glow (big numbers)
  "caption": {"bg": "#F4EEE2", "ink": "#1b1b1b", "hi": "#FF48B0", "hi_ink": "#ffffff", "line": 0, "radius": 4,
              "upper": false, "font": "body", "size": 60, "plain": false},
  "speaker": "contrast(1.05) saturate(.85)",  CSS filter on the speaker video (e.g. grayscale(1) for a silent film)
  "overlay": {"kind": "grain", "opacity": 0.18},      full-frame film texture: grain | scanlines | scratches | vignette | halftone | none
  "enter": "slide",                           panels arrive: sheet | slide | wipe | flicker | pop | plot | neon | groovy | pixel | smash
  "grammar": {"cut": "punch", "punch": 1.08, "trans": "bars", "cap": "slide"},
              cut: punch | tilt | flicker | drift | glitch | step | whip;  trans: sheet | panel | bars | iris | grid | erase |
              blocks | whip | glitch | flicker | null;  cap: drop | punch | slide | flicker | bounce | wipe | type | steps | slam | pop
  "vfx": {"colors": [...], "hook": [["burst", {"shape": "shape", "n": 16}]], "enter": [...], "big": [...], "pop": [...],
          "flash": [...], "always": [...]}   effects of tools/vfx.py (burst ring sweep scan word glitch flicker grain)
}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import ve

KITS = ve.ROOT / "assets" / "kits"
LEMO_STYLES = ve.ROOT / "vendor" / "lemo-opuscar" / "styles"
BUILTIN_FONTS = {"Poppins", "Inter", "PlayfairI", "Marker", "Hand", "Mono", "Bangers", "Shrikhand", "Pixel", "Anton",
                 "TiltNeon", "Naskh", "Nastaliq"}
FONT_EXT = {".ttf", ".otf", ".woff", ".woff2"}


def available() -> list[str]:
    return sorted(p.stem for p in KITS.glob("*.json"))


def has_kit(slug: str) -> bool:
    return bool(slug) and (KITS / f"{slug}.json").is_file()


def load(slug: str) -> dict:
    f = KITS / f"{slug}.json"
    if not f.is_file():
        sys.exit(f"ERROR: no edit kit for the look '{slug}' yet (assets/kits/{slug}.json). Kits: {', '.join(available())}")
    k = json.loads(f.read_text(encoding="utf-8"))
    k["slug"] = slug
    return k


KIT_FONTS = ve.ROOT / "assets" / "fonts" / "kits"     # the looks' own OFL fonts (fonts.json: family -> files + weights)


def font_registry() -> dict:
    f = KIT_FONTS / "fonts.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _families(k: dict) -> set:
    return {k.get("title_font"), k.get("body_font")} - {None}


def _font_files(k: dict) -> list[tuple[dict, Path]]:
    """(face, file) for every font of the kit that is not built into hyper.py."""
    out, reg = [], font_registry()
    for fam in sorted(_families(k)):
        for face in reg.get(fam, []):
            src = (KIT_FONTS / face["file"]).resolve()
            if src.suffix.lower() in FONT_EXT and src.is_file() and KIT_FONTS.resolve() in src.parents:
                out.append(({"family": fam, "weight": face["weight"]}, src))
    for fd in k.get("fonts", []):                      # extra font files from the look's demo folder, if present
        src = (LEMO_STYLES / fd.get("src", "")).resolve()
        if src.suffix.lower() in FONT_EXT and src.is_file() and LEMO_STYLES.resolve() in src.parents:
            out.append((fd, src))
    return out


def _weight(family: str | None, w) -> int:
    """The nearest weight the font really has (no faked bold)."""
    faces = font_registry().get(family or "")
    if not faces:
        return int(w)
    best, w = None, int(w)
    for face in faces:
        lo, _, hi = str(face["weight"]).partition(" ")
        lo, hi = int(lo), int(hi or lo)
        cand = min(max(w, lo), hi)
        if best is None or abs(cand - w) < abs(best - w):
            best = cand
    return best


def copy_fonts(k: dict, hf: Path):
    d = hf / "assets" / "fonts" / "kit"
    d.mkdir(parents=True, exist_ok=True)
    for fd, src in _font_files(k):
        dst = d / src.name
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            dst.write_bytes(src.read_bytes())


def _fam(k: dict, which: str) -> str:
    f = k.get(f"{which}_font") or ("Poppins" if which == "title" else "Inter")
    return f'"{f}", Nastaliq'


def _texture(kind: str, c: str) -> str:
    if kind == "halftone":
        return f"radial-gradient({c} 3.2px, transparent 3.8px) 0 0 / 18px 18px"
    if kind == "dots":
        return f"radial-gradient({c} 3px, transparent 3.6px) 0 0 / 44px 44px"
    if kind == "grid":
        return (f"repeating-linear-gradient(0deg, {c} 0 2px, transparent 2px 72px), "
                f"repeating-linear-gradient(90deg, {c} 0 2px, transparent 2px 72px)")
    if kind == "lines":
        return f"repeating-linear-gradient(0deg, {c} 0 2px, transparent 2px 58px)"
    if kind == "hatch":
        return f"repeating-linear-gradient(45deg, {c} 0 2px, transparent 2px 16px)"
    if kind == "scanlines":
        return f"repeating-linear-gradient(0deg, {c} 0 2px, transparent 2px 6px)"
    if kind in ("paper", "grain"):
        from hyper import PAPER_NOISE
        return PAPER_NOISE
    return "none"


def _shadow(k: dict, size: int = 9) -> str:
    s, lc, a2 = k.get("shadow", "soft"), k.get("line_color", "#111111"), k.get("accent2", "#000000")
    return {"none": "none", "hard": f"{size}px {size}px 0 {lc}", "offset": f"{size // 2}px {size // 2}px 0 {a2}",
            "glow": f"0 0 18px {k.get('accent', '#fff')}, 0 0 46px {k.get('accent', '#fff')}88",
            "soft": "0 18px 44px #0000004d"}.get(s, "0 18px 44px #0000004d")


def _overlay_css(o: dict) -> str:
    kind, op = (o or {}).get("kind", "none"), float((o or {}).get("opacity", 0.18))
    if kind == "none":
        return ""
    from hyper import PAPER_NOISE
    bg = {"grain": f"{PAPER_NOISE}", "halftone": "radial-gradient(#000 1.6px, transparent 2.2px) 0 0 / 9px 9px",
          "scanlines": "repeating-linear-gradient(0deg, #000 0 2px, transparent 2px 5px)",
          "scratches": ("repeating-linear-gradient(90deg, transparent 0 173px, #ffffff66 173px 175px, transparent 175px 411px, "
                        "#00000055 411px 412px, transparent 412px 700px), " + PAPER_NOISE),
          "vignette": "radial-gradient(ellipse at 50% 45%, transparent 45%, #000 100%)"}.get(kind, "none")
    blend = "multiply" if kind in ("halftone", "grain", "vignette") else "overlay"
    return (f"#kitfx {{ position: absolute; inset: 0; z-index: 35; pointer-events: none; background: {bg}; "
            f"opacity: {op}; mix-blend-mode: {blend}; }}\n")


def on(color: str, k: dict | None = None, key: str = "") -> str:
    """Text colour for a fill: the kit's own value when given, else near-black or white, whichever reads better."""
    if k and k.get(key):
        return k[key]
    return "#111111" if contrast("#111111", color) >= contrast("#ffffff", color) else "#ffffff"


def title_text(k: dict) -> str:
    """Title colour: the ink, or black/white when titles sit on a colour block that hides the ink."""
    ink = k.get("ink", "#1b1b1b")
    if k.get("title_mark", "underline") != "block":
        return ink
    a3 = k.get("accent3") or k.get("accent", "#FF48B0")
    return k.get("title_ink") or (ink if contrast(ink, a3) >= 3.0 else on(a3))


def alt_text(k: dict) -> str:
    """Text on the alternate panels: the kit's ink when it reads there, else black or white."""
    ink = k.get("ink", "#1b1b1b")
    alt = k.get("alt") or k.get("bg2") or k.get("bg", "#F4EEE2")
    return k.get("alt_ink") or (ink if contrast(ink, alt) >= 3.0 else on(alt))


def css(k: dict) -> str:
    """The kit's stylesheet (same selectors as the built-in kits in tools/hyper.py)."""
    bg, bg2, alt = k.get("bg", "#F4EEE2"), k.get("bg2") or k.get("bg", "#F4EEE2"), k.get("alt") or k.get("bg2") or k.get("bg")
    ink, sub = k.get("ink", "#1b1b1b"), k.get("sub", "#555555")
    card, cink = k.get("card", "#ffffff"), k.get("card_ink") or k.get("ink", "#1b1b1b")
    a1, a2, a3 = k.get("accent", "#FF48B0"), k.get("accent2", "#0078BF"), k.get("accent3") or k.get("accent", "#FF48B0")
    line, lc, r = int(k.get("line", 0)), k.get("line_color", ink), int(k.get("radius", 10))
    bd = f"{line}px solid {lc}" if line else "none"
    tf, bf = _fam(k, "title"), _fam(k, "body")
    tw = _weight(k.get("title_font"), k.get("title_weight", 800))
    bw = _weight(k.get("body_font"), k.get("body_weight", 600))
    up = "uppercase" if k.get("upper") else "none"
    tr = k.get("tracking", "0")
    sh, sh_s = _shadow(k), _shadow(k, 6)
    tex = _texture(k.get("texture", "none"), k.get("tex", "#00000018"))
    mis = f"3px 2px 0 {a2}99, -2px -1px 0 {a1}66" if k.get("shadow") == "offset" else "none"
    mark = k.get("title_mark", "underline")
    tmark = {"block": f"linear-gradient({a3}, {a3}) no-repeat 0 0 / 100% 100%",
             "underline": f"linear-gradient({a1}, {a1}) no-repeat 0 100% / 100% 10px"}.get(mark, "none")
    stat = k.get("stat", "solid")
    stat_css = {"outline": f"color: transparent !important; -webkit-text-stroke: 6px {a1}; text-shadow: none !important;",
                "offset": f"color: {a1} !important; text-shadow: 10px 8px 0 {a2}aa !important;",
                "glow": f"color: #fff !important; text-shadow: 0 0 16px {a1}, 0 0 44px {a1}, 0 0 90px {a1} !important;"}.get(
        stat, f"color: {a1} !important; text-shadow: none !important;")
    c = k.get("caption", {})
    cbg, cink2, chi = c.get("bg", card), c.get("ink", cink), c.get("hi", a1)
    chik, cline, crad = c.get("hi_ink") or on(chi), int(c.get("line", 0)), int(c.get("radius", 8))
    a1k, a3k = on(a1, k, "accent_ink"), on(a3, k, "accent3_ink")
    alt_ink = alt_text(k)
    t_ink = title_text(k)
    cfam = tf if c.get("font") == "title" else bf
    cup = "uppercase" if c.get("upper") else "none"
    csize = int(c.get("size", 60))
    capbox = ("background: transparent; box-shadow: none;" if c.get("plain") else
              f"background: {cbg}; border: {f'{cline}px solid {lc}' if cline else 'none'}; border-radius: {crad}px; box-shadow: {sh_s};")
    cshadow = "0 0 6px #000, 0 2px 14px #000c" if c.get("plain") else "none"
    font_faces = "".join(
        f'@font-face {{ font-family: "{fd["family"]}"; font-weight: {fd.get("weight", "400")}; '
        f'src: url("assets/fonts/kit/{src.name}"); font-display: block; }}\n' for fd, src in _font_files(k))
    spk = k.get("speaker")
    return font_faces + f"""
#root {{ background: {bg}; }}
.gbg {{ background: linear-gradient(175deg, {bg} 0%, {bg2} 100%) !important; }}
.alt .gbg {{ background: {alt} !important; }}
.dots {{ left: 0; top: 0; right: 0; bottom: 0; opacity: 1 !important; background: {tex} !important; }}
.ptitle, .mg-title, .slabel, .cmph, .dd-h, .tl-t, .kw, .hookl, .pill, .stklabel, .ltname, .cardtitle span, .blabel, .quote, .stat, .ring-num {{
  font-family: {tf} !important; font-weight: {tw} !important; font-style: normal !important; text-transform: {up}; letter-spacing: {tr} !important; }}
.itxt, .fl-txt, .cmpi, .dd-i span, .srch-rt, .bar-lab, .bar-lab span, .ring-lab, .doc-h, .doc-name, .chk, .lttitle, .ksub, .tl-s, .qby, .srch-rs, .ph-item {{
  font-family: {bf} !important; font-weight: {bw} !important; font-style: normal !important; letter-spacing: 0 !important; }}
.ptitle, .mg-title, .kw, .slabel, .cmph, .quote {{ color: {ink} !important; text-shadow: {mis} !important; }}
.itxt, .fl-txt, .cmpi, .tl-t, .ring-num, .ring-lab, .dd-i, .bar-lab, .doc-h, .mg-ink {{ color: {cink} !important; text-shadow: none !important; }}
.ksub, .tl-s, .srch-rs, .mg-sub, .qby {{ color: {sub} !important; }}
.mg-title, .ptitle {{ color: {t_ink} !important; width: fit-content; max-width: 100%; margin-left: auto; margin-right: auto; padding: 0 16px 10px; background: {tmark}; }}
.content > .ptitle:not(.ctr) {{ margin-left: 0; }}
.mg-card, .cmpcol, .doc, .logotile, .icobox, .item, .mail, .code, .phone, .srch-bar {{ background: {card} !important;
  border: {bd} !important; border-radius: {r}px !important; box-shadow: {sh} !important; }}
.cmpcol:last-child {{ background: {alt} !important; }}
.cmpcol:last-child .cmph, .cmpcol:last-child .cmpi, .cmpcol:last-child .cmpi span {{ color: {alt_ink} !important; }}
{"" if mark == "block" else ".alt .ptitle, .alt .mg-title, "}.alt .kw, .alt .slabel, .alt .cmph, .alt .quote, .alt .ksub, .alt .mg-sub, .alt .qby {{ color: {alt_ink} !important; }}
.item {{ padding: 10px 26px 10px 14px; }}
.fl-ico {{ background: {a3} !important; border: {bd}; border-radius: {r}px !important; }}
.fl-arrow {{ background: {lc} !important; }} .fl-arrow:after {{ border-top-color: {lc} !important; }}
.tl-line {{ background: {lc}33 !important; }} .tl-fill {{ background: {a1} !important; }}
.tl-dot {{ background: {a1} !important; box-shadow: 0 0 0 6px {card} !important; }}
.bar-track {{ background: {card} !important; border: {bd}; border-radius: {r}px !important; }}
.bar-fill {{ background: {a1} !important; border-radius: {r}px !important; }}
.dd-b {{ border: {bd}; border-radius: {r}px !important; }}
.chk {{ background: {a2} !important; border: {bd}; border-radius: {r}px !important; color: #fff !important; }}
.stat {{ {stat_css} }}
.hlw {{ background: {a1} !important; color: {a1k} !important; border-radius: {max(4, r // 2)}px !important; }}
.hookl, .pill, .cardtitle span, .stklabel, .ltname, .blabel {{ border: {bd} !important; border-radius: {r}px !important;
  color: {cink} !important; box-shadow: {sh} !important; text-shadow: none !important; background: {card} !important; }}
.hookl:nth-child(odd), .pill, .cardtitle span, .stklabel {{ background: {a3} !important; color: {a3k} !important; }}
.lttitle {{ background: {a1} !important; color: {a1k} !important; border-radius: {r}px !important; }}
.ltbar {{ display: none; }}
.stktile {{ border: {bd}; border-radius: {r}px !important; box-shadow: {sh} !important; }}
#ring {{ border-color: {a1} !important; box-shadow: {sh} !important; }}
.flash {{ background: {a3}; }}
#prog {{ background: {a1} !important; height: 10px; }}
.capin {{ {capbox} padding: 6px 28px; gap: 0 12px; }}
.cw {{ color: {cink2} !important; text-shadow: {cshadow} !important; padding: 0 8px; border-radius: {max(4, crad // 2)}px; }}
.cw.lat {{ font-family: {cfam}; font-weight: {tw if c.get("font") == "title" else _weight(k.get("body_font"), max(600, int(bw)))}; font-size: {csize}px; line-height: 1.35; text-transform: {cup}; }}
.cw.ur {{ font-size: 84px; line-height: 1.85; }}
.cw.on {{ background: {chi}; color: {chik} !important; }}
""" + (f"#spk-move video, .cutout video, .pipv video {{ filter: {spk}; }}\n" if spk else "") + _overlay_css(k.get("overlay"))


def theme_entry(k: dict) -> dict:
    """A tools/hyper.py THEMES entry for the kit."""
    return {"accent": k.get("accent", "#FF48B0"), "accent2": k.get("accent2", "#0078BF"),
            "on": k.get("card_ink") or k.get("ink", "#111111"), "backdrop": "kit", "cap": "lemo", "grad": k.get("accent3") or k.get("accent"),
            "stops": [], "scrim": 0, "caption": "lemo", "typography": "lemo",
            "panels": "dark" if k.get("dark") else "ink", "enter": k.get("enter", "slide"), "still": True,
            "click": bool(k.get("click", False)), "impact": bool(k.get("impact", False)), "ul": "", "pip_r": int(k.get("radius", 10)) * 2}


def register(slug: str) -> str:
    """Make 'lemo:<slug>' a theme of hyper / grammar / vfx. Returns the theme name."""
    import hyper
    import grammar
    import vfx
    name = f"lemo:{slug}"
    k = load(slug)
    hyper.THEMES[name] = theme_entry(k)
    hyper.STYLE_CSS[name] = css(k)
    hyper.STYLE_INFO[name] = f"{k['name']} (Lemo-Opuscar look) - {k.get('about', '')}"
    g = {"cut": "punch", "punch": 1.08, "trans": None, "cap": "pop"}
    g.update(k.get("grammar") or {})
    grammar.GRAMMAR[name] = g
    rec = k.get("vfx") or {}
    vfx.RECIPES[name] = {m: [tuple(e) for e in v] if m != "colors" else v for m, v in rec.items()}
    return name


def kit_html() -> str:
    """The full-frame film-texture layer (styled by #kitfx; empty when the kit has no overlay)."""
    return '<div id="kitfx"></div>'


# ------------------------------------------------------------------------------------------------- checks
ENUMS = {"texture": {"halftone", "dots", "grid", "lines", "hatch", "scanlines", "paper", "grain", "none"},
         "shadow": {"none", "soft", "hard", "offset", "glow"}, "title_mark": {"underline", "block", "none"},
         "stat": {"solid", "outline", "offset", "glow"},
         "enter": {"sheet", "slide", "wipe", "flicker", "pop", "plot", "neon", "groovy", "pixel", "smash"}}
G_ENUMS = {"cut": {"punch", "tilt", "flicker", "drift", "glitch", "step", "whip"},
           "trans": {"sheet", "panel", "bars", "iris", "grid", "erase", "blocks", "whip", "glitch", "flicker", None},
           "cap": {"drop", "punch", "slide", "flicker", "bounce", "wipe", "type", "steps", "slam", "pop"}}
OVERLAYS = {"grain", "scanlines", "scratches", "vignette", "halftone", "none"}
VFX_KINDS = {"burst", "ring", "sweep", "scan", "word", "glitch", "flicker", "grain"}
FONT_NAMES = BUILTIN_FONTS - {"Naskh", "Nastaliq"}


def _lum(h: str) -> float:
    h = h.lstrip("#")[:6]
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def check(slug: str) -> list[str]:
    """Problems of a kit file (empty = fine)."""
    import re
    try:
        k = load(slug)
    except SystemExit as e:
        return [str(e)]
    except Exception as e:  # noqa: BLE001
        return [f"not valid JSON: {e}"]
    p = []
    hexre = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
    cols = {key: v for key, v in k.items() if key in ("bg", "bg2", "alt", "tex", "ink", "sub", "card", "card_ink", "accent",
                                                       "accent2", "accent3", "accent3_ink", "accent_ink", "alt_ink", "line_color")}
    cols.update({f"caption.{key}": v for key, v in (k.get("caption") or {}).items() if key in ("bg", "ink", "hi", "hi_ink")})
    for key, v in cols.items():
        if not isinstance(v, str) or not hexre.match(v):
            p.append(f"{key}: '{v}' is not a #hex colour")
    for key, allowed in ENUMS.items():
        if key in k and k[key] not in allowed:
            p.append(f"{key}: '{k[key]}' not in {sorted(allowed)}")
    for key, allowed in G_ENUMS.items():
        v = (k.get("grammar") or {}).get(key, "punch" if key == "cut" else "pop" if key == "cap" else None)
        if v not in allowed:
            p.append(f"grammar.{key}: '{v}' not allowed")
    if (k.get("overlay") or {}).get("kind", "none") not in OVERLAYS:
        p.append(f"overlay.kind: '{k['overlay'].get('kind')}' not allowed")
    for f in ("title_font", "body_font"):
        if k.get(f) and k[f] not in FONT_NAMES | set(font_registry()) and k[f] not in {d.get("family") for d in k.get("fonts", [])}:
            p.append(f"{f}: '{k[f]}' is not a bundled font ({', '.join(sorted(FONT_NAMES | set(font_registry())))})")
    for moment, evs in (k.get("vfx") or {}).items():
        if moment == "colors":
            continue
        for e in evs:
            if not (isinstance(e, list) and len(e) == 2 and e[0] in VFX_KINDS and isinstance(e[1], dict)):
                p.append(f"vfx.{moment}: bad effect {e}")
    if not p:   # readability
        c = k.get("caption") or {}
        pairs = [("ink on bg", k.get("ink", "#1b1b1b"), k.get("bg", "#F4EEE2"), 4.5),
                 ("card_ink on card", k.get("card_ink") or k.get("ink", "#1b1b1b"), k.get("card", "#ffffff"), 4.5),
                 ("titles on their block", title_text(k), (k.get("accent3") or k.get("accent", "#FF48B0")) if k.get("title_mark") == "block" else k.get("bg", "#F4EEE2"), 3.0),
                 ("text on alt panels (big titles)", alt_text(k), k.get("alt") or k.get("bg2") or k.get("bg", "#F4EEE2"), 3.0),
                 ("text on accent", on(k.get("accent", "#FF48B0"), k, "accent_ink"), k.get("accent", "#FF48B0"), 3.0),
                 ("text on accent3", on(k.get("accent3") or k.get("accent", "#FF48B0"), k, "accent3_ink"), k.get("accent3") or k.get("accent", "#FF48B0"), 3.0)]
        if not c.get("plain"):
            pairs.append(("caption ink on caption bg", c.get("ink") or k.get("card_ink") or k.get("ink", "#1b1b1b"),
                          c.get("bg") or k.get("card", "#ffffff"), 4.5))
        hi = c.get("hi") or k.get("accent", "#FF48B0")
        pairs.append(("caption hi_ink on hi", c.get("hi_ink") or on(hi), hi, 3.0))
        for name, a, b, need in pairs:
            r = contrast(a, b)
            if r < need:
                p.append(f"low contrast: {name} {r:.1f}:1 (needs {need}:1)")
    return p


def cmd_kits(args):
    slugs = args.only.split(",") if args.only else available()
    if not args.check:
        for s in slugs:
            k = load(s)
            print(f"lemo:{s:24} {k['name']} - {k.get('about', '')}")
        print(f"\n{len(slugs)} kits. Use one with fx.json \"theme\": \"lemo:<slug>\" (or pick the look in the picker).")
        return
    bad = 0
    for s in slugs:
        pr = check(s)
        if pr:
            bad += 1
            print(f"{s}:\n  " + "\n  ".join(pr))
    print(f"{len(slugs) - bad}/{len(slugs)} kits OK")
    if bad:
        sys.exit(1)


def add_parsers(sub):
    p = sub.add_parser("kits", help="list the Lemo-Opuscar edit kits (assets/kits/); --check validates them")
    p.add_argument("--check", action="store_true", help="check values, fonts and text contrast")
    p.add_argument("--only", help="comma-separated slugs")
    p.set_defaults(fn=cmd_kits)
