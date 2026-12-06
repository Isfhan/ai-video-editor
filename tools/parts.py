"""Split a long video into parts (for Reels / Shorts / TikTok, which cap at about 3 minutes).

    ve.py split <project>              show the suggested parts (no change)
    ve.py split <project> --parts 3    split into 3 parts at sentence ends
    ve.py split <project> --parts 1    keep the full length (undo a split)

Run after the transcript fixes and the cut: the length that counts is the length after the cuts.
Every part becomes its own small project work/<project>-part<N>/ that shares the same video (source.mp4 is a hard
link, no copy), with the transcript and only that part's piece of the cut (edl.json). Edit each part like any project
(`hyper <project>-part1`, `film-prep <project>-part1`, ...). The style choice of the main project is used for every
part. Finished parts are saved as output/<project>/<project>_part<N>.mp4 (film: <project>_film_part<N>.mp4).
work/<project>/split.json records the choice; part folders carry part.json {parent, index, count, start, end}.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import threading
import time
from pathlib import Path

import ve

WORK, OUT = ve.WORK, ve.OUT
SENTENCE_END = tuple(".?!۔؟।")
_LOCK = threading.Lock()          # the Studio may send several split clicks at once: apply them one by one


def max_part() -> float:
    return float(ve.CFG.get("split", {}).get("max_part_seconds", 180))


def part_name(project: str, i: int) -> str:
    return f"{project}-part{i}"


def part_info(name: str) -> dict | None:
    """part.json of a part project (None for a normal project)."""
    f = WORK / name / "part.json"
    return ve.load_json(f) if f.exists() else None


def split_info(project: str) -> dict | None:
    f = WORK / project / "split.json"
    return ve.load_json(f) if f.exists() else None


def parts_of(project: str) -> list[str]:
    s = split_info(project)
    if not s or s.get("parts", 1) <= 1:
        return []
    return [part_name(project, i) for i in range(1, s["parts"] + 1) if (WORK / part_name(project, i)).is_dir()]


def _load(project: str):
    wd = WORK / project
    if not (wd / "edl.json").exists() or not (wd / "transcript.json").exists():
        sys.exit(f"ERROR: {project} needs the transcript and the cut first (transcribe, fix, plan/cut)")
    return wd, ve.load_json(wd / "edl.json"), ve.load_json(wd / "transcript.json")


def suggest_parts(kept: float) -> int:
    return max(1, math.ceil(kept / max_part() - 0.02))


def plan(project: str, n: int | None = None) -> dict:
    """Boundaries (original seconds) that cut the edited video into n parts of about equal length at line ends."""
    wd, edl, tr = _load(project)
    segs = [(s["start"], s["end"]) for s in edl["segments"]]
    kept = sum(e - s for s, e in segs)
    auto = n is None
    n = suggest_parts(kept) if auto else max(1, int(n))
    lines = [s for s in tr["segments"] if s.get("words") or s.get("text", "").strip()]
    while True:
        cands = []                               # (edited time, original boundary, is sentence end)
        for a, b in zip(lines, lines[1:]):
            t = ve.remap_time(a["end"], segs)
            if t is None or ve.remap_time(b["start"], segs) is None:
                continue
            gap = max(0.0, b["start"] - a["end"])
            cut = a["end"] + min(0.25, gap / 2)
            cands.append((t, cut, a["text"].strip().endswith(SENTENCE_END)))
        bounds, last = [], 0.0
        for k in range(1, n):
            target = k * kept / n
            ok = [c for c in cands if c[0] > last + 20 and c[0] < kept - 20]
            if not ok:
                break
            best = min(ok, key=lambda c: abs(c[0] - target) + (0 if c[2] else 4))
            bounds.append(best)
            last = best[0]
        edges = [0.0] + [b[0] for b in bounds] + [kept]
        lens = [round(b - a, 2) for a, b in zip(edges, edges[1:])]
        if auto and max(lens) > max_part() and n < 12:
            n += 1
            continue
        break
    cuts = [b[1] for b in bounds]
    ranges = list(zip([0.0] + cuts, cuts + [edl["duration"] + 1]))
    return {"parts": len(lens), "kept": round(kept, 2), "lengths": lens, "ranges": [[round(a, 3), round(b, 3)] for a, b in ranges],
            "max_part": max_part()}


def _link(src: Path, dst: Path):
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        return
    dst.unlink(missing_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _archive(project: str, d: Path, stamp: str):
    """Move a part folder of an older split to work/<project>/old_parts/<stamp>/ (never delete an edit plan)."""
    dest = WORK / project / "old_parts" / stamp / d.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        d.replace(dest)
    except OSError:
        shutil.copytree(d, dest, dirs_exist_ok=True)
        shutil.rmtree(d, ignore_errors=True)


def apply(project: str, n: int | None = None) -> dict:
    """Split (n >= 2) or keep the full length (n == 1). Safe to run again after the cut changes."""
    with _LOCK:
        return _apply(project, n)


def _apply(project: str, n: int | None = None) -> dict:
    wd, edl, tr = _load(project)
    old = split_info(project) or {}
    if n is not None and int(n) <= 1:
        p = {"parts": 1, "kept": round(edl["kept_duration"], 2), "lengths": [round(edl["kept_duration"], 2)], "ranges": []}
    else:
        p = plan(project, n)
    # A new number of parts moves every boundary: the old part folders (their fx.json, snapshots, previews) are
    # moved to work/<project>/old_parts/ so a click never loses an edit. Same number (a re-split after a cut):
    # the folders stay and only their cut is updated below.
    if p["parts"] != old.get("parts", 1):
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{old.get('parts', 1)}parts"
        for i in range(1, max(old.get("parts", 1), p["parts"], 1) + 1):
            d = WORK / part_name(project, i)
            if d.is_dir() and (d / "part.json").exists():
                _archive(project, d, stamp)
    ve.save_json(wd / "split.json", p)
    if p["parts"] <= 1:
        return p
    segs = [(s["start"], s["end"]) for s in edl["segments"]]
    for i, (a, b) in enumerate(p["ranges"], 1):
        name = part_name(project, i)
        pd = WORK / name
        pd.mkdir(parents=True, exist_ok=True)
        _link(wd / "source.mp4", pd / "source.mp4")
        for f in ("transcript.json", "transcript.txt", "transcript.srt", "clips.json"):
            if (wd / f).exists():
                shutil.copy2(wd / f, pd / f)
        part_segs = [(max(s, a), min(e, b)) for s, e in segs if min(e, b) - max(s, a) > 0.1]
        ve.save_json(pd / "part.json", {"parent": project, "index": i, "count": p["parts"], "start": a, "end": b})
        ve.write_edl(pd / "source.mp4", part_segs, edl["duration"], tr, f"part {i}/{p['parts']} of {project}")
    return p


def parent_file(name: str, fname: str) -> Path | None:
    """A file of the main project, for a part that has none of its own (style_choice.json, fx defaults)."""
    pi = part_info(name)
    if not pi:
        return None
    f = WORK / pi["parent"] / fname
    return f if f.exists() else None


def final_path(name: str, kind: str = "final", ext: str = ".mp4", create: bool = True) -> Path:
    """output path of a finished video: output/<p>/<p>_final.mp4, or for a part output/<parent>/<parent>_part2.mp4."""
    pi = part_info(name)
    if pi:
        d = OUT / pi["parent"]
        stem = f"{pi['parent']}_part{pi['index']}" if kind == "final" else f"{pi['parent']}_{kind}_part{pi['index']}"
    else:
        d = OUT / name
        stem = f"{name}_{kind}"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d / f"{stem}{ext}"


def _m(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def cmd_split(args):
    project = ve.safe_name(args.project)
    if part_info(project):
        sys.exit("ERROR: this is already a part - split the main project instead")
    if args.parts is None:
        wd, edl, _ = _load(project)
        kept = edl["kept_duration"]
        p = plan(project)
        print(f"{project}: {_m(kept)} after cuts (Reels/Shorts limit {_m(max_part())})")
        if p["parts"] <= 1:
            print("short enough - no split needed")
        else:
            print(f"suggested: {p['parts']} parts of " + ", ".join(_m(x) for x in p["lengths"]))
            print(f"ask the user: split into {p['parts']} parts, or keep the full length?  ->  split {project} --parts {p['parts']}  |  --parts 1")
        return
    p = apply(project, args.parts)
    if p["parts"] <= 1:
        print(f"{project}: keeping the full length ({_m(p['kept'])})")
        return
    print(f"{project}: {p['parts']} parts - " + ", ".join(f"{part_name(project, i)} {_m(x)}" for i, x in enumerate(p["lengths"], 1)))
    print(f"edit each part like a project (hyper {part_name(project, 1)} ...); finished parts go to output/{project}/{project}_partN.mp4")


def add_parsers(sub):
    p = sub.add_parser("split", help="split a long video (over 3 min after cuts) into parts for Reels/Shorts")
    p.add_argument("project")
    p.add_argument("--parts", type=int, help="number of parts (1 = keep the full length); omit to see the suggestion")
    p.set_defaults(fn=cmd_split)
