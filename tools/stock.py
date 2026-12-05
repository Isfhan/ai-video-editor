"""
stock.py - stock B-roll for the editor (Pixabay or Pexels; key in .env) + render progress.

  ve.py broll "<search words>"     download a clip (cached per video in work/<name>/hf/assets/broll)
  ve.py progress <video>           show the state of a running render
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import ve

BROLL = ve.ASSETS / "broll"


# ------------------------------------------------------------------ pexels
def load_env() -> dict:
    env = {}
    p = ve.ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


ALLOWED_HOSTS = ("pixabay.com", "pexels.com", "vimeocdn.com", "vimeo.com")
MAX_BYTES = 400 * 1024 * 1024   # a stock clip is never this big


def _download(url: str, out: Path, timeout: int = 180):
    """HTTPS download from the stock providers only, size-capped, written atomically."""
    from urllib.parse import urlparse
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        sys.exit(f"ERROR: refusing to download from an unexpected address: {u.scheme}://{host}")
    req = Request(url, headers={"User-Agent": "video-editor/1.0"})
    tmp = out.with_suffix(".part")
    got = 0
    try:
        with urlopen(req, timeout=timeout) as r, open(tmp, "wb") as fh:
            while chunk := r.read(1 << 20):
                got += len(chunk)
                if got > MAX_BYTES:
                    raise ValueError("download too large")
                fh.write(chunk)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(out)


def _credit(d: Path, name: str, info: dict):
    credits = d / "credits.json"
    data = json.loads(credits.read_text(encoding="utf-8")) if credits.exists() else {}
    data[name] = info
    credits.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def stock_fetch(query: str, min_dur: float = 4.0, root: Path | None = None) -> Path:
    """Stock clip from whichever provider has a key in .env (Pixabay or Pexels). Cached per query."""
    slug = re.sub(r"[^\w]+", "_", query.lower()).strip("_")[:50]
    root = Path(root) if root else BROLL
    for base in ([root, BROLL] if root != BROLL else [BROLL]):
        for sub in ("pixabay", "pexels", ""):
            hit = sorted((base / sub).glob(f"{slug}__*.mp4")) if (base / sub).exists() else []
            if hit:
                if base != root:  # reuse a clip downloaded for another video
                    dst = root / hit[0].name
                    root.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        try:
                            os.link(hit[0], dst)
                        except OSError:
                            shutil.copy2(hit[0], dst)
                    return dst
                return hit[0]
    env = {**load_env(), **os.environ}
    if env.get("PIXABAY_API_KEY"):
        return pixabay_fetch(query, slug, env["PIXABAY_API_KEY"], min_dur, root)
    if env.get("PEXELS_API_KEY"):
        return pexels_fetch(query, min_dur)
    sys.exit("ERROR: no stock-footage key. Get a free key at https://pixabay.com/api/docs/ (log in, the key is "
             "shown on that page) and add a line  PIXABAY_API_KEY=your_key  to the .env file in the project folder.")


def pixabay_fetch(query: str, slug: str, key: str, min_dur: float, root: Path | None = None) -> Path:
    d = Path(root) if root else BROLL / "pixabay"
    d.mkdir(parents=True, exist_ok=True)
    url = "https://pixabay.com/api/videos/?" + urlencode(
        {"key": key, "q": query[:100], "per_page": 20, "safesearch": "true", "order": "popular"})
    with urlopen(Request(url, headers={"User-Agent": "video-editor/1.0"}), timeout=30) as r:
        data = json.load(r)
    best = None
    for h in data.get("hits", []):
        if h.get("duration", 0) < min_dur:
            continue
        vids = [v for v in (h.get("videos") or {}).values() if v.get("url") and v.get("height", 0) >= 720]
        if not vids:
            continue
        def q(v):  # 0 = HD portrait, 1 = 1080p landscape, 2 = HD-ish portrait, 3 = other
            if v["height"] > v["width"]:
                return 0 if v["height"] >= 1280 else 2
            return 1 if v["height"] >= 1080 else 3
        v = min(vids, key=lambda v: (q(v), abs(max(v["width"], v["height"]) - 1920)))
        score = q(v)
        if best is None or score < best[0]:
            best = (score, h, v)
        if score == 0:
            break
    if not best:
        sys.exit(f"ERROR: no suitable Pixabay video for '{query}' - try different words")
    _, h, v = best
    out = d / f"{slug}__{h['id']}.mp4"
    print(f"pixabay: downloading '{query}' -> {out.name} ({v['width']}x{v['height']}, {h['duration']}s)")
    _download(v["url"], out)
    _credit(d, out.name, {"query": query, "pixabay_url": h.get("pageURL"), "author": h.get("user")})
    return out


def pexels_fetch(query: str, min_dur: float = 4.0) -> Path:
    slug = re.sub(r"[^\w]+", "_", query.lower()).strip("_")[:50]
    d = BROLL / "pexels"
    d.mkdir(parents=True, exist_ok=True)
    cached = sorted(d.glob(f"{slug}__*.mp4"))
    if cached:
        return cached[0]
    key = os.environ.get("PEXELS_API_KEY") or load_env().get("PEXELS_API_KEY")
    if not key:
        sys.exit("ERROR: PEXELS_API_KEY missing in .env")
    choice = None
    for orientation in ("portrait", "landscape"):
        url = "https://api.pexels.com/videos/search?" + urlencode(
            {"query": query, "orientation": orientation, "per_page": 15, "size": "medium"})
        req = Request(url, headers={"Authorization": key, "User-Agent": "video-editor/1.0"})
        with urlopen(req, timeout=30) as r:
            data = json.load(r)
        for v in data.get("videos", []):
            if v.get("duration", 0) < min_dur:
                continue
            files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"
                     and f.get("width") and f.get("height")]
            if orientation == "portrait":
                files = [f for f in files if f["height"] >= f["width"] and f["height"] >= 1280]
            else:
                files = [f for f in files if f["height"] >= 1080]
            if files:
                f = min(files, key=lambda f: abs(max(f["width"], f["height"]) - 1920))
                choice = (v, f)
                break
        if choice:
            break
    if not choice:
        sys.exit(f"ERROR: no suitable Pexels video for '{query}' - try a different search")
    v, f = choice
    out = d / f"{slug}__{v['id']}.mp4"
    print(f"pexels: downloading '{query}' -> {out.name} ({f['width']}x{f['height']}, {v['duration']}s)")
    _download(f["link"], out, timeout=120)
    credits = d / "credits.json"
    data = json.loads(credits.read_text(encoding="utf-8")) if credits.exists() else {}
    data[out.name] = {"query": query, "pexels_url": v.get("url"), "author": v.get("user", {}).get("name")}
    credits.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def resolve_media(src: str) -> Path:
    for pre in ("stock:", "pexels:", "pixabay:"):
        if src.startswith(pre):
            return stock_fetch(src[len(pre):].strip())
    for cand in (Path(src), BROLL / src, ve.ROOT / src):
        if cand.is_file():
            return cand.resolve()
    sys.exit(f"ERROR: b-roll not found: {src}")


def cmd_broll(args):
    p = stock_fetch(args.query, args.min_duration)
    print(p)


# ------------------------------------------------------------------ progress
def cmd_progress(args):
    video = ve.resolve_video(args.video)
    f = ve.workdir(video) / "progress.txt"
    print(f.read_text(encoding="utf-8").strip() if f.exists() else "no render has been started for this video")


def add_parsers(sub):
    p = sub.add_parser("progress", help="show the progress of a running render")
    p.add_argument("video")
    p.set_defaults(fn=cmd_progress)

    p = sub.add_parser("broll", help="download a stock clip (Pixabay or Pexels, key in .env)")
    p.add_argument("query")
    p.add_argument("--min-duration", type=float, default=4.0)
    p.set_defaults(fn=cmd_broll)
