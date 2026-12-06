"""Studio: the whole edit as simple steps in the browser (same local server as the style picker, 127.0.0.1:3003).

    ve.py studio <project>                 open the studio page for a project
    ve.py studio <project> --say "text"    tell the user what the agent is doing (shown on top of the page)
    ve.py studio <project> --wait          wait for the user's next action and print it as JSON lines:
                                            transcript_edited, cut_edited, split_chosen, style_chosen, feedback,
                                            approve_render, clips_added (video files dropped on the page: run prepare),
                                            start_edit (the user clicked Next on the Video step; the Studio itself
                                              runs prepare + transcribe in the background),
                                            transcribed (that finished: read and fix the transcript, then cut),
                                            job_failed (it did not: data.error; see work/<p>/studio_job.log),
                                            stop (the user clicked Stop: end running jobs, start nothing new),
                                            resume (the user clicked Continue),
                                            project_opened (the page now shows data.project: follow it),
                                            project_cleared (work files of the project deleted; raw/ kept)
    ve.py studio <project> --events        print the actions not read yet (no waiting)
    ve.py studio <project> --resume        clear a Stop (when the user says in chat to go on)

Steps on the page: 1 Video (drop video files on the window to add them to raw/<project>/), 2 Words & Cuts (edit
words, tick lines to keep/cut, split long videos), 3 Style (the picker), 4 Preview (snapshots / preview, ask for
changes, approve), 5 Export (the final videos).
Edits made on the page are applied directly to work/<project>/transcript.json and edl.json; every action is also
logged in work/<project>/studio_events.jsonl so any AI agent can react to it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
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


def stopped(project: str) -> bool:
    """The user clicked Stop and has not asked for anything since (Continue, a change request or an approval)."""
    f = _events_file(project)
    if not f.exists():
        return False
    last = None
    for x in f.read_text(encoding="utf-8").splitlines():
        if x.strip():
            t = json.loads(x)["type"]
            if t in ("stop", "resume", "feedback", "approve_render", "split_chosen", "clips_added"):
                last = t
    return last == "stop"


def _has_event(project: str, kind: str) -> bool:
    f = _events_file(project)
    return f.exists() and f'"type": "{kind}"' in f.read_text(encoding="utf-8")


def _job_running(project: str) -> bool:
    f = WORK / project / "studio_job.pid"
    if not f.exists():
        return False
    try:
        pid = int(f.read_text().split()[0])
        if os.name == "nt":
            r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
            return str(pid) in r.stdout
        os.kill(pid, 0)
        return True
    except Exception:  # noqa: BLE001
        return False


def start_job(project: str):
    """Next on the Video step: join the clips and transcribe right away (no agent needed for this part), in the
    background. When done, a `transcribed` event tells the agent to read and fix the words."""
    if _job_running(project) or (WORK / project / "transcript.json").exists():
        return
    (WORK / project).mkdir(parents=True, exist_ok=True)
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
    log = open(WORK / project / "studio_job.log", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(Path(__file__).with_name("ve.py")), "studio-job", project], cwd=str(ve.ROOT),
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags,
                         start_new_session=(os.name != "nt"), env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    (WORK / project / "studio_job.pid").write_text(str(p.pid))
    say(project, "Joining your clips and writing down what you say (a few minutes) ...")


def cmd_studio_job(args):
    project = ve.safe_name(args.project)
    py, vep = sys.executable, str(Path(__file__).with_name("ve.py"))
    try:
        say(project, "Joining your clips ...")
        r = subprocess.run([py, vep, "prepare", project])
        if r.returncode:
            raise RuntimeError("joining the clips failed")
        say(project, "Writing down what you say (a few minutes) ...")
        r = subprocess.run([py, vep, "transcribe", project])
        if r.returncode or not (WORK / project / "transcript.json").exists():
            raise RuntimeError("the transcription failed")
        n = len(ve.load_json(WORK / project / "transcript.json").get("segments", []))
        log_event(project, "transcribed", {"lines": n})
        say(project, "Your words are ready. Your agent checks them now; you can fix lines in Words & Cuts too.")
    except Exception as e:  # noqa: BLE001
        log_event(project, "job_failed", {"error": str(e)})
        say(project, f"Something went wrong: {e}. Ask your agent to look at it.")
    finally:
        (WORK / project / "studio_job.pid").unlink(missing_ok=True)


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
    return _latest([parts.final_path(project, create=False), parts.final_path(project, "film", create=False)])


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
    """The newest playable preview: the animated film's preview, or the edit's draft (hyper <p> --draft
    --out work/<p>/preview.mp4), so the whole edit can be watched inside the Studio."""
    c = [p for p in (WORK / project / "film" / "preview.mp4", WORK / project / "preview.mp4") if p.exists()]
    return max(c, key=lambda p: p.stat().st_mtime) if c else None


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
            if edl["kept_duration"] > parts.max_part():   # exact lengths of every choice, shown before Apply
                top = min(8, max(sug["parts"] + 2, 4))
                split["options"] = {"1": [round(edl["kept_duration"], 2)],
                                    **{str(n): parts.plan(project, n)["lengths"] for n in range(2, top + 1)}}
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
            "feedback": feedback[-12:], "split": split, "parts": plist, "stopped": stopped(project),
            "started": bool(tr or _has_event(project, "start_edit"))}


# ------------------------------------------------------------------------------------------------- projects
def projects(current: str) -> list:
    """Projects in raw/ for the project menu (part folders are not projects)."""
    out = []
    for d in sorted((p for p in RAW.iterdir() if p.is_dir()), key=lambda p: p.name.lower()) if RAW.is_dir() else []:
        wd = WORK / d.name
        st = ("finished" if (ve.OUT / d.name).is_dir() and any((ve.OUT / d.name).glob("*.mp4")) else
              "edited" if (wd / "fx.json").exists() or any(WORK.glob(d.name + "-part*/fx.json")) else
              "transcribed" if (wd / "transcript.json").exists() else
              "new" if not ve.project_clips(d.name) else "clips")
        out.append({"name": d.name, "clips": len(ve.project_clips(d.name)), "state": st, "current": d.name == current})
    return out


def _part_dirs(project: str) -> list:
    """work/<project>-partN folders that belong to this project."""
    out = []
    for d in WORK.glob(project + "-part*"):
        try:
            if d.is_dir() and json.loads((d / "part.json").read_text(encoding="utf-8")).get("parent") == project:
                out.append(d)
        except Exception:  # noqa: BLE001
            pass
    return out


def new_project(current: str, name: str) -> dict:
    name = re.sub(r"[^\w\-]+", "-", str(name).strip()).strip("-")[:60]
    if not name:
        raise ValueError("type a name for the project")
    name = ve.safe_name(name)
    if (RAW / name).exists():
        raise ValueError(f"a project called {name} already exists")
    (RAW / name).mkdir(parents=True)
    return open_project(current, name, new=True)


def open_project(current: str, name: str, new: bool = False) -> dict:
    name = ve.safe_name(str(name))
    if not (RAW / name).is_dir():
        raise ValueError("no such project")
    if current and name != current:
        log_event(current, "project_opened", {"project": name, "new": new})   # the agent watching this project follows
        log_event(name, "project_opened", {"project": name, "new": new})
    return {"open": name}


KEEP_TRANSCRIPT = ("transcript.json", "transcript.txt", "transcript.srt", "edl.json", "edl.txt", "clips.json",
                   "source.mp4", "source.stamp", "studio_events.jsonl", "studio_events.pos")


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else 0


def _trash(p: Path):
    """Send a folder to the Recycle Bin (Windows), so a mistaken clear can be undone; elsewhere delete it."""
    import shutil
    if not p.exists():
        return
    if os.name == "nt":
        ps = ("Add-Type -AssemblyName Microsoft.VisualBasic; [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory("
              "$env:VE_TRASH, 'OnlyErrorDialogs', 'SendToRecycleBin')")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env={**os.environ, "VE_TRASH": str(p)},
                       capture_output=True, timeout=600)
        if not p.exists():
            return
    shutil.rmtree(p, ignore_errors=True)


def clear_info(project: str) -> dict:
    """What a clear would touch, with sizes, for the Clear dialog."""
    wd = WORK / project
    keep_t = sum(_size(wd / n) for n in KEEP_TRANSCRIPT if n not in ("source.mp4", "source.stamp"))
    outs = [f for f in (ve.OUT / project).glob("*") if f.is_file()] if (ve.OUT / project).is_dir() else []
    return {"project": project,
            "work_mb": round((_size(wd) + sum(_size(d) for d in _part_dirs(project))) / 1e6),
            "has_transcript": (wd / "transcript.json").exists(), "transcript_kb": round(keep_t / 1e3),
            "finished": len([f for f in outs if f.suffix.lower() == ".mp4"]), "finished_mb": round(sum(_size(f) for f in outs) / 1e6),
            "clips": len(ve.project_clips(project)) if (RAW / project).is_dir() else 0, "clips_mb": round(_size(RAW / project) / 1e6)}


def clear_project(project: str, keep_finished: bool = True, keep_transcript: bool = True, keep_clips: bool = True) -> dict:
    """Start a project again. Always removed: the edit (fx.json, style, parts, snapshots, previews, renders' working
    files). The user chooses what stays: finished videos (output/<p>), transcript + cuts (and the joined video, so no
    new transcription), original clips (raw/<p>). Finished videos and clips that are removed go to the Recycle Bin."""
    import shutil
    wd = WORK / project
    freed = sum(_size(d) for d in _part_dirs(project))
    for d in _part_dirs(project):
        shutil.rmtree(d, ignore_errors=True)
    if wd.is_dir():
        for p in list(wd.iterdir()):
            if keep_transcript and p.name in KEEP_TRANSCRIPT:
                continue
            freed += _size(p)
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    if not keep_finished and (ve.OUT / project).exists():
        freed += _size(ve.OUT / project)
        _trash(ve.OUT / project)
    if not keep_clips and (RAW / project).exists():
        freed += _size(RAW / project)
        _trash(RAW / project)
    if not keep_clips:
        # the project is gone: only its event log stays, so an agent watching it learns that, and which project the
        # user opens or creates next (project_opened); the page goes to the New Project screen
        if wd.is_dir():
            for p in list(wd.iterdir()):
                if p.name not in ("studio_events.jsonl", "studio_events.pos"):
                    shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
        log_event(project, "project_deleted", {"finished_videos_kept": keep_finished and any((ve.OUT / project).glob("*.mp4"))})
        return {"freed_mb": round(freed / 1e6), "removed_project": True, "open": ""}
    log_event(project, "project_cleared", {"kept": [k for k, v in (("finished videos", keep_finished),
              ("transcript", keep_transcript), ("clips", keep_clips)) if v]})
    return {"freed_mb": round(freed / 1e6), "removed_project": False}


# ------------------------------------------------------------------------------------------------- actions
MAX_CLIP = 50 * 1024 ** 3


def add_clip(project: str, name: str, stream, size: int) -> dict:
    """Save a video file dropped on the Studio page into raw/<project>/ (a new file; existing clips are never
    touched). Written under a temporary name first, so a stopped upload never leaves a half clip behind."""
    base = Path(str(name).replace("\\", "/")).name.strip()
    stem, ext = base.rsplit(".", 1) if "." in base else (base, "")
    ext = "." + ext.lower()
    if ext not in ve.VIDEO_EXT:
        raise ValueError("only video files can be added (" + ", ".join(sorted(e[1:] for e in ve.VIDEO_EXT)) + ")")
    if not 0 < size <= MAX_CLIP:
        raise ValueError("this file is empty or too large")
    stem = re.sub(r"[^\w\-. ()]+", "_", stem).strip(" .")[:120] or "clip"
    d = RAW / project
    d.mkdir(parents=True, exist_ok=True)
    dst, k = d / f"{stem}{ext}", 2
    while dst.exists():
        dst, k = d / f"{stem} ({k}){ext}", k + 1
    tmp = dst.with_name(dst.name + ".uploading")
    left = size
    try:
        with tmp.open("xb") as fh:
            while left > 0:
                chunk = stream.read(min(1 << 20, left))
                if not chunk:
                    raise ValueError("the copy stopped before the end of the file")
                fh.write(chunk)
                left -= len(chunk)
        tmp.replace(dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    log_event(project, "clips_added", {"file": dst.name, "bytes": size})
    return {"ok": True, "file": dst.name}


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
    if path == "/api/project/new":
        return new_project(project, d.get("name", ""))
    if path == "/api/project/open":
        return open_project(project, d.get("name", ""))
    if path == "/api/project/clear":
        return clear_project(project, bool(d.get("keep_finished", True)), bool(d.get("keep_transcript", True)),
                             bool(d.get("keep_clips", True)))
    if path == "/api/project/clearinfo":
        return clear_info(project)
    if path == "/api/start":            # the user clicked Next on the Video step: join the clips and transcribe
        if not ve.project_clips(project):
            raise ValueError("add a video clip first")
        log_event(project, "start_edit", {"clips": len(ve.project_clips(project))})
        start_job(project)
        return {"ok": True}
    if path == "/api/stop":
        log_event(project, "stop", {})
        say(project, "Stopped. Your agent will not do anything more until you click Continue or ask for something.")
        return {"ok": True}
    if path == "/api/resume":
        log_event(project, "resume", {})
        say(project, "Continuing. Your agent picks up where it stopped.")
        return {"ok": True}
    if path == "/api/approve":
        log_event(project, "approve_render", {"what": "final render"})
        return {"ok": True}
    raise KeyError(path)


# ------------------------------------------------------------------------------------------------- page
PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>__PROJECT__ - Video Editor</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
__UI__<style>
html,body{height:100%;overflow:hidden}
.app{height:100dvh;display:grid;grid-template-columns:236px minmax(0,1fr);grid-template-rows:52px minmax(0,1fr);grid-template-areas:"side tb" "side main";transition:grid-template-columns .28s cubic-bezier(.3,.7,.2,1)}
.app.collapsed{grid-template-columns:0px minmax(0,1fr)}
.app.collapsed .side{visibility:hidden;border-right-color:transparent;transition:visibility 0s .28s}
#sbt{margin-left:-6px}#sbt[aria-expanded=false]{color:var(--txt)}
.side{grid-area:side;background:var(--side);border-right:1px solid var(--sep);display:flex;flex-direction:column;padding:12px 10px;overflow:hidden auto;min-width:0;white-space:nowrap}
.brand{display:flex;align-items:center;gap:9px;height:32px;padding:0 6px;margin:0 0 8px}
.brand .icon{width:26px;height:26px;border-radius:7px}.brand .icon svg{width:16px;height:16px}.brand b{font-size:13.5px}
.projrow{display:flex;align-items:center;gap:4px;margin:0 2px 14px}
.ppop{flex:1;min-width:0;height:28px;display:flex;align-items:center;gap:6px;padding:0 6px 0 10px;border:0;border-radius:7px;background:var(--ctl);box-shadow:var(--shadow-ctl);color:var(--txt);font:inherit;font-size:13px;font-weight:500;text-align:left;cursor:pointer}
.ppop .pn{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ppop .chev{width:13px;height:13px;color:var(--txt2);flex:none}
.ppop:focus-visible,.pbtn:focus-visible{outline:2px solid var(--blue);outline-offset:1px}
.pbtn{width:28px;height:28px;flex:none;border:0;border-radius:7px;background:var(--ctl);box-shadow:var(--shadow-ctl);color:var(--txt2);display:grid;place-items:center;cursor:pointer;padding:0}
.pbtn svg{width:14px;height:14px}.pbtn:hover{color:var(--txt)}.pbtn.red:hover{color:#e5484d}
#projm{display:none}
.menu{position:fixed;z-index:30;left:10px;top:56px;width:min(300px,calc(100vw - 20px));box-sizing:border-box;padding:5px;border-radius:10px;background:var(--win);box-shadow:0 12px 36px rgba(0,0,0,.28),0 0 0 .5px rgba(0,0,0,.25);max-height:60vh;overflow:auto}
.menu .mh{font-size:11px;font-weight:600;color:var(--txt3);padding:6px 9px 4px}
.menu button{display:flex;align-items:center;gap:8px;width:100%;padding:6px 9px;border:0;border-radius:6px;background:none;color:var(--txt);font:inherit;font-size:13px;text-align:left;cursor:pointer}
.menu button:hover,.menu button:focus-visible{background:var(--blue);color:#fff;outline:none}
.menu button:hover small,.menu button:focus-visible small{color:rgba(255,255,255,.8)}
.menu button .ck{width:14px;flex:none;color:var(--blue-txt)}.menu button:hover .ck{color:#fff}
.menu button .nm{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.menu small{font-size:11px;color:var(--txt3)}
.menu hr{border:0;border-top:1px solid var(--sep);margin:5px 4px}
.menu button.red{color:#e5484d}.menu button.red:hover{background:#e5484d;color:#fff}
.icon{width:30px;height:30px;border-radius:8px;background:linear-gradient(180deg,#48484a,#1c1c1e);display:grid;place-items:center;flex:none;box-shadow:0 1px 2px rgba(0,0,0,.25)}
.icon svg{width:18px;height:18px}
.sh{font-size:11.5px;font-weight:600;color:var(--txt3);padding:12px 10px 4px}
.item{display:flex;align-items:center;gap:9px;min-height:30px;padding:4px 10px;border-radius:7px;cursor:pointer;font-size:13.5px;user-select:none}
.item svg.i{width:17px;height:17px;color:var(--blue-txt);flex:none}
.item:hover{background:var(--hover)}.item.on{background:var(--fill)}
.item .l{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.item .r{font-size:12px;color:var(--txt3);display:flex;align-items:center;gap:6px}
.item .r svg{width:13px;height:13px;color:var(--txt3)}
.bdot{width:8px;height:8px;border-radius:50%;background:var(--blue);flex:none}
.pdot{width:7px;height:7px;border-radius:50%;border:1.5px solid var(--txt3);flex:none}.pdot.ok{background:var(--green-fill);border-color:var(--green-fill)}
.sfoot{margin-top:auto;padding:14px 10px 4px;font-size:11.5px;color:var(--txt3);display:flex;gap:7px;align-items:center}.sfoot svg{width:13px;height:13px;flex:none}
.tb{grid-area:tb;display:flex;align-items:center;gap:12px;padding:0 10px 0 14px;background:var(--bar);border-bottom:1px solid var(--sep);min-width:0}
.ttl{min-width:0;flex:0 1 auto}.ttl b{display:block;font-size:14px;line-height:1.2}.ttl span{display:block;font-size:11.5px;color:var(--txt2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:220px}
.act{flex:1 1 auto;min-width:0;max-width:560px;margin:0 auto;height:30px;display:flex;align-items:center;justify-content:center;gap:8px;padding:0 12px;border-radius:7px;background:var(--fill2);font-size:12.5px;color:var(--txt2)}
.act span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.act .spin{width:12px;height:12px}
.act.stopped{color:var(--txt)}
#stopb[hidden]{display:none}#stopb{gap:6px}#stopb svg{width:13px;height:13px}
dialog.alert{width:min(300px,calc(100vw - 40px));border:0;border-radius:12px;padding:20px 18px 16px;background:var(--win);color:var(--txt);text-align:center;box-shadow:0 20px 60px rgba(0,0,0,.35),0 0 0 .5px rgba(0,0,0,.25)}
dialog.alert::backdrop{background:rgba(0,0,0,.25)}
dialog.alert .dico{width:44px;height:44px;margin:0 auto 10px;border-radius:11px;display:grid;place-items:center;background:var(--fill2);color:#e5484d}
dialog.alert .dico svg{width:22px;height:22px}
dialog.alert h2{font-size:14px;font-weight:600;margin:0 0 6px}dialog.alert p{font-size:12px;line-height:1.45;color:var(--txt2);margin:0 0 16px}
dialog.alert .dbtn{display:flex;gap:8px}dialog.alert .dbtn .btn{flex:1;justify-content:center}
dialog.alert .dico.blue{color:var(--blue-txt)}
dialog.alert input[type=text]{width:100%;box-sizing:border-box;margin:0 0 4px;font:inherit;font-size:13px;color:var(--txt)}
dialog.alert .err{color:#e5484d;min-height:16px;margin:2px 0 10px;font-size:11.5px}
dialog.alert.wide{width:min(360px,calc(100vw - 40px))}
dialog.alert .keep{text-align:left;border-radius:8px;background:var(--group);margin:0 0 10px}
dialog.alert .keep label{display:flex;gap:10px;align-items:flex-start;padding:9px 11px;cursor:pointer;font-size:12.5px}
dialog.alert .keep label+label{border-top:1px solid var(--sep)}
dialog.alert .keep .chk{margin-top:1px}dialog.alert .keep small{display:block;color:var(--txt2);font-size:11px;margin-top:1px}
dialog.alert .keep label.off small{color:#e5484d}
dialog.alert .note{font-size:11.5px;margin:0 0 14px;min-height:15px}
dialog.alert .ckl{display:flex;gap:8px;align-items:center;justify-content:center;font-size:12px;margin:0 0 16px;cursor:pointer}
.btn.primary.danger{background:#e5484d;border-color:#e5484d}.btn.primary.danger:hover{background:#d93c41}
.tbr{display:flex;align-items:center;gap:6px;flex:none}
main{grid-area:main;display:flex;flex-direction:column;min-height:0;min-width:0;background:var(--win)}
#view{flex:1;overflow-y:auto;overflow-x:hidden}
.inner{max-width:1060px;margin:0 auto;padding:26px 32px 48px}
.intro{color:var(--txt2);font-size:14.5px;margin:0 0 22px;max-width:70ch}.intro b{color:var(--txt)}
h1{font-size:26px;margin:0 0 6px;letter-spacing:-.02em}
.gh{font-size:13px;font-weight:600;margin:24px 4px 8px;display:flex;align-items:center;gap:10px}
.gh .muted{font-weight:400}
.group{background:var(--group);border:1px solid var(--sep);border-radius:10px;overflow:hidden}
.gr{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 14px;min-height:42px}
.gr+.gr{border-top:1px solid var(--sep)}
.gr .k{color:var(--txt)}.gr .v{color:var(--txt2);text-align:right;min-width:0;overflow:hidden;text-overflow:ellipsis}
.gr .ci{display:flex;gap:10px;align-items:center;min-width:0}.gr .ci svg{width:16px;height:16px;color:var(--txt2);flex:none}
.pad{padding:14px}
video,img.full{width:100%;display:block;background:#000;max-height:62vh;object-fit:contain}
.group>video{border-radius:0}
.drop-zone{border:2px dashed var(--ctl-line);border-radius:12px;padding:44px 20px;text-align:center;color:var(--txt2)}
.drop-zone svg{width:40px;height:40px;color:var(--txt3)}.drop-zone b{display:block;color:var(--txt);font-size:16px;margin:10px 0 4px}
.drop-zone .btn{margin-top:14px}
.split .seg{margin:4px 0}.split .gr>div{min-width:0;flex:1}
.split p{margin:0;color:var(--txt2)}.split p b{color:var(--txt)}
.split .sbtn{display:flex;gap:8px;justify-content:flex-end;margin-top:10px}
.ed{display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:22px;align-items:start}
.viewer{position:sticky;top:0}
.viewer .group video{max-height:46vh}
.tbl{border:1px solid var(--sep);border-radius:10px;overflow:hidden;background:var(--win)}
.th,.tr{display:grid;grid-template-columns:46px 58px minmax(0,1fr);align-items:center}
.th{position:sticky;top:0;z-index:2;background:var(--bar);border-bottom:1px solid var(--sep);font-size:12px;font-weight:600;color:var(--txt2);height:30px;align-items:center}
.th div{padding:0 10px}
.tr{border-bottom:1px solid var(--sep)}
.tr:nth-of-type(even){background:var(--fill2)}
.tr>*{padding:6px 10px}
.tr .c{display:flex;justify-content:center;align-items:center;align-self:stretch}
.tr .c .chk{width:18px;height:18px;border-radius:5px}
.tr .tm{color:var(--txt2);background:none;border:0;cursor:pointer;text-align:left;line-height:30px;border-radius:5px;font-variant-numeric:tabular-nums}
.tr .tm:hover{color:var(--blue-txt)}
.tr .tx{outline:none;margin:4px 6px;padding:4px 8px;border-radius:6px;min-height:30px;box-shadow:inset 0 0 0 1px transparent;line-height:1.5}
.tr .tx[dir=rtl]{font-family:Nastaliq,InterUI,sans-serif;font-size:18px;line-height:2.1}
.tr .tx:hover{box-shadow:inset 0 0 0 1px var(--sep)}.tr .tx:focus{background:var(--win);box-shadow:var(--focus)}
.tr .tx.chg{box-shadow:inset 0 0 0 1px var(--blue)}
.tr.cut .tx{color:var(--txt3);text-decoration:line-through}.tr.cut .tm{color:var(--txt3)}.tr.cut{background:var(--red-soft)}
.pdiv{padding:8px 12px;font-size:12px;font-weight:600;color:var(--txt2);background:var(--bar);border-bottom:1px solid var(--sep);position:sticky;top:30px;z-index:1}
.big{font-size:28px;font-weight:650;letter-spacing:-.02em;color:var(--txt)}
iframe{width:100%;height:min(80vh,1100px);border:1px solid var(--sep);border-radius:10px;background:var(--win);display:block}
.strip{display:flex;gap:8px;overflow-x:auto;padding:12px 14px;scroll-snap-type:x mandatory}.strip a{flex:none;scroll-snap-align:start}
.strip img{height:clamp(200px,32vh,300px);aspect-ratio:9/16;object-fit:cover;border-radius:6px;display:block;box-shadow:0 0 0 .5px var(--sep)}
.state{display:flex;align-items:center;gap:7px;font-size:12.5px;color:var(--txt2)}
textarea{width:100%;min-height:84px;resize:vertical;display:block}
.hist .gr{font-size:13.5px}.hist small{color:var(--txt3);white-space:nowrap}
.foot{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 20px;min-height:56px;border-top:1px solid var(--sep);background:var(--bar)}
.foot .fl{color:var(--txt2);font-size:13px;min-width:0}.foot .fl b{color:var(--txt)}.foot .fr{display:flex;gap:8px;flex:none}
.foot:empty{display:none}.foot .btn svg{width:14px;height:14px}.foot .btn.primary svg{margin:0 -3px 0 2px}
.tabbar{display:none}
.dropov{position:fixed;inset:0;z-index:50;display:none;align-items:center;justify-content:center;background:var(--scrim);padding:24px}
.dropov.on{display:flex}
.dropov div{background:var(--win);border-radius:14px;box-shadow:var(--shadow-pop);padding:40px 56px;text-align:center;outline:2px dashed var(--blue);outline-offset:-12px;pointer-events:none}
.dropov svg{width:44px;height:44px;color:var(--blue-txt)}.dropov b{display:block;font-size:17px;margin:10px 0 4px}.dropov span{color:var(--txt2)}
.up{position:fixed;right:16px;bottom:16px;z-index:40;width:320px;max-width:calc(100vw - 32px);background:var(--win);border-radius:12px;box-shadow:var(--shadow-pop);padding:12px 14px;display:none}
.up b{display:block;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.up small{color:var(--txt2)}
.bar{height:5px;border-radius:3px;background:var(--fill);margin:8px 0 4px;overflow:hidden}.bar i{display:block;height:100%;width:0;background:var(--blue);transition:width .2s}
.toast{position:fixed;left:50%;transform:translateX(-50%);bottom:76px;z-index:45;background:var(--win);box-shadow:var(--shadow-pop);padding:10px 16px;border-radius:10px;display:none;font-size:13.5px;max-width:calc(100vw - 32px)}
@media (max-width:1100px){.app{grid-template-columns:200px minmax(0,1fr)}.ed{grid-template-columns:minmax(0,1fr) 250px}.inner{padding:22px 22px 40px}}
@media (max-width:820px){
 .app{grid-template-columns:minmax(0,1fr);grid-template-rows:auto minmax(0,1fr) auto;grid-template-areas:"tb" "main" "tabs"}
 .side{display:none}#sbt{display:none}#projm{display:grid}.menu{top:50px;left:8px}
 .tb{flex-wrap:wrap;padding:8px 10px 8px 14px;gap:8px}.act{order:3;flex:1 1 100%;max-width:none;justify-content:flex-start}
 .ttl{flex:1}.ttl span{max-width:none}
 .tabbar{grid-area:tabs;display:grid;grid-template-columns:repeat(5,1fr);background:var(--bar);border-top:1px solid var(--sep);padding:6px 4px calc(6px + env(safe-area-inset-bottom))}
 .tab{display:flex;flex-direction:column;align-items:center;gap:3px;font-size:10.5px;font-weight:500;color:var(--txt2);background:none;border:0;cursor:pointer;position:relative;padding:2px 0}
 .tab svg{width:22px;height:22px}.tab.on{color:var(--blue-txt)}
 .tab .bdot{position:absolute;top:0;left:calc(50% + 9px)}
 .ed{grid-template-columns:minmax(0,1fr)}.viewer{position:static;order:-1}.viewer .group video{max-height:34vh}
 .inner{padding:18px 14px 32px}h1{font-size:22px}
 .th,.tr{grid-template-columns:38px 50px minmax(0,1fr)}
 .foot{padding:10px 14px;flex-wrap:wrap}.foot .fr{flex:1 1 100%}.foot .fr .btn{flex:1}
 .gr{flex-wrap:wrap}
}
</style></head><body>
<div class="app">
 <aside class="side" id="side">
  <div class="brand"><div class="icon"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"><rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="M16 10.5l5-3v9l-5-3z"/></svg></div><b>Video Editor</b></div>
  <div class="sh">Project</div>
  <div class="projrow"><button class="ppop" id="projb" type="button" aria-haspopup="menu" aria-expanded="false" title="__PROJECT__ (switch, new, clear or delete)"><span class="pn">__PROJECT__</span><svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 10l4-4 4 4M8 14l4 4 4-4"/></svg></button><button class="pbtn" id="pclr" type="button" title="Clear project: start again (keeps your clips)" aria-label="Clear project"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v3.8h3.8"/></svg></button><button class="pbtn red" id="pdel" type="button" title="Delete project" aria-label="Delete project"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 7h15M9.5 7V5h5v2M6.5 7l1 12.5h9l1-12.5M10 11v5M14 11v5"/></svg></button></div>
  <div class="sh">Steps</div><div id="steps"></div>
  <div id="partsnav"></div>
  <div class="sfoot"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="5" y="11" width="14" height="9.5" rx="2"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/></svg>Everything stays on this computer</div>
 </aside>
 <header class="tb"><button class="tbtn" id="sbt" type="button" aria-controls="side" aria-expanded="true" title="Hide Sidebar"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M9.5 5v14"/><path d="M5.5 8.5h2M5.5 11h2M5.5 13.5h2" stroke-linecap="round"/></svg></button><button class="tbtn" id="projm" type="button" aria-haspopup="menu" aria-expanded="false" title="Projects" aria-label="Projects"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg></button><div class="ttl"><b id="ttl">Video</b><span>__PROJECT__</span></div>
  <div class="act" id="act"><i class="spin" id="spin"></i><span id="say">Connecting ...</span></div>
  <div class="tbr"><span id="turn"></span><button class="btn" id="stopb" type="button" hidden></button>__TOGGLE__</div></header>
 <main><div id="view"></div><div class="foot" id="foot"></div></main>
 <nav class="tabbar" id="tabs" aria-label="Steps"></nav>
</div>
<div class="menu" id="pmenu" role="menu" hidden></div>
<dialog class="alert" id="stopdlg" aria-labelledby="stoph"><div class="dico"><svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor"/></svg></div>
 <h2 id="stoph">Stop your agent?</h2><p>Anything it is building or rendering for this video is stopped, and it starts nothing new until you click Continue. Finished videos and your edits are kept.</p>
 <div class="dbtn"><button class="btn" id="stopno" autofocus>Cancel</button><button class="btn primary danger" id="stopyes">Stop</button></div></dialog>
<dialog class="alert" id="newdlg" aria-labelledby="newh"><form method="dialog" id="newf"><div class="dico blue"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M12 11v5M9.5 13.5h5"/></svg></div>
 <h2 id="newh">New Project</h2><p>One project is one video. Give it a short name, then drop its clips on the window.</p>
 <input id="newn" type="text" placeholder="e.g. python-tips" maxlength="60" autocomplete="off" spellcheck="false" aria-label="Project name"><p class="err" id="newe"></p>
 <div class="dbtn"><button class="btn" type="button" id="newno">Cancel</button><button class="btn primary" type="submit" id="newyes">Create</button></div></form></dialog>
<dialog class="alert wide" id="clrdlg" aria-labelledby="clrh"><div class="dico"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 7h15M9.5 7V5h5v2M6.5 7l1 12.5h9l1-12.5M10 11v5M14 11v5"/></svg></div>
 <h2 id="clrh"><span id="clrv">Clear</span> <span id="clrp"></span>?</h2><p id="clrt"></p>
 <div class="keep" id="clrk"></div><p class="note" id="clrn"></p>
 <div class="dbtn"><button class="btn" id="clrno" autofocus>Cancel</button><button class="btn primary danger" id="clryes">Clear</button></div></dialog>
<input type="file" id="pick" accept="video/*,.mkv,.mts" multiple hidden>
<div class="dropov" id="dropov"><div><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 15V4M7.5 8.5L12 4l4.5 4.5"/><path d="M4 14v4.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V14"/></svg><b>Drop to add these clips</b><span>They are copied into raw/__PROJECT__/</span></div></div>
<div class="up" id="up"><b id="upn"></b><div class="bar"><i id="upb"></i></div><small id="ups"></small></div>
<div class="toast" id="toast" role="status"></div>
<script>
const E=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=s=>document.querySelector(s);let S=null,cur=null,edits={},keep={},jump=null,splitPick=null;
const I={video:'<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M10.2 9.4v5.2l4.4-2.6z"/>',
 transcript:'<path d="M4.5 5h15a1 1 0 0 1 1 1v9.5a1 1 0 0 1-1 1H10l-4.5 3.5v-3.5h-1a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z"/><path d="M8 9.3h8M8 12.3h5"/>',
 style:'<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1 0 1.5-.7 1.5-1.5 0-1.2-1-1.5-1-2.5 0-.8.7-1.4 1.5-1.4h1.6a4.9 4.9 0 0 0 4.9-4.9c0-3.8-3.8-6.7-8.5-6.7z"/><circle cx="7.6" cy="11.6" r="1.1"/><circle cx="10" cy="7.6" r="1.1"/><circle cx="14.6" cy="7.6" r="1.1"/>',
 preview:'<circle cx="12" cy="12" r="8.5"/><path d="M10.3 8.9v6.2l5-3.1z"/>',
 final:'<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 14.5v4A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-4"/>',
 check:'<path d="M5 12.5l4.5 4.5L19 7.5"/>',stop:'<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',play:'<path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none"/>',film:'<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 4v16M16 4v16M4 9h4M4 15h4M16 9h4M16 15h4"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',chev:'<path d="M9.5 6l6 6-6 6"/>'};
const svg=(k,c="i")=>`<svg class="${c}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${I[k]}</svg>`;
const STEPS=[["video","Video"],["transcript","Words & Cuts"],["style","Style"],["preview","Preview"],["final","Export"]];
const SHORT={video:"Video",transcript:"Words",style:"Style",preview:"Preview",final:"Export"};
function toast(t){const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(e._t);e._t=setTimeout(()=>e.style.display="none",4000)}
async function post(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});if(!r.ok)throw new Error((await r.text()).slice(0,200));return r.json()}
function fmt(s){s=Math.max(0,s);return Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0")}
const busy=()=>!!(S&&!S.stopped&&S.status&&S.status_age!=null&&S.status_age<=900);
function need(){if(S.stopped)return null;if(!S.clips.length)return ["video","Add Clips"];if(!S.started)return ["video","Next Step"];const p=S.split;
 if(S.steps.transcript=="done"&&p&&S.kept!=null&&S.kept>p.max&&!p.chosen)return ["transcript","Choose Length"];
 if(S.steps.transcript=="done"&&S.steps.style!="done")return ["style","Pick a Style"];
 if(S.steps.preview=="ready")return ["preview","Review Preview"];return null}
function badge(k){const n=need(),st=S.steps[k];if(n&&n[0]==k&&st!="done")return '<span class="bdot" title="Your turn"></span>';
 if(st=="done")return svg("check","");return ""}
function nav(){
 $("#steps").innerHTML=STEPS.map(s=>`<div class="item ${cur==s[0]?"on":""}" data-k="${s[0]}" tabindex="0" role="button" ${cur==s[0]?'aria-current="page"':""}>${svg(s[0])}<span class="l">${s[1]}</span><span class="r">${badge(s[0])}</span></div>`).join("");
 $("#tabs").innerHTML=STEPS.map(s=>`<button class="tab ${cur==s[0]?"on":""}" data-k="${s[0]}">${svg(s[0],"")}${SHORT[s[0]]}${badge(s[0]).includes("bdot")?'<span class="bdot"></span>':""}</button>`).join("");
 $("#partsnav").innerHTML=S.parts.length?`<div class="sh">Parts</div>`+S.parts.map(p=>`<div class="item" data-part="${p.i}" tabindex="0" role="button"><span class="pdot ${p.final||p.snaps.length||p.preview_video?"ok":""}"></span><span class="l">Part ${p.i}</span><span class="r">${fmt(p.kept)}</span></div>`).join(""):"";
 document.querySelectorAll("[data-k]").forEach(e=>{e.onclick=()=>go(e.dataset.k);e.onkeydown=v=>{if(v.key=="Enter"||v.key==" "){v.preventDefault();go(e.dataset.k)}}});
 document.querySelectorAll("[data-part]").forEach(e=>e.onclick=()=>{jump=e.dataset.part;go(S.steps.final=="done"?"final":"preview")});
 $("#ttl").textContent=STEPS.find(s=>s[0]==cur)[1];
 const n=need();$("#turn").innerHTML=n&&cur!=n[0]?`<button class="btn primary" id="tb">${E(n[1])}</button>`:"";const b=$("#tb");if(b)b.onclick=()=>go(n[0]);
 $("#say").textContent=S.status?S.status:"Your agent is waiting for you.";$("#act").title=S.status||"";$("#spin").style.display=busy()?"":"none";
 const sb=$("#stopb");sb.hidden=!S.clips.length;sb.classList.toggle("primary",S.stopped);$("#act").classList.toggle("stopped",S.stopped);
 sb.innerHTML=S.stopped?svg("play","")+"Continue":svg("stop","")+"Stop";sb.title=S.stopped?"Let your agent go on":"Stop your agent: nothing more is built or rendered until you continue";
 const run=async()=>{sb.disabled=true;try{await post(S.stopped?"/api/resume":"/api/stop");toast(S.stopped?"Your agent will continue.":"Stopped. Your agent will not do anything more until you click Continue.")}catch(e){toast("Could not reach the Studio: "+e.message)}sb.disabled=false;load(true)};
 const dl=$("dialog.alert");sb.onclick=()=>{if(S.stopped)return run();dl.showModal()};
 $("#stopno").onclick=()=>dl.close();$("#stopyes").onclick=()=>{dl.close();run()}}
function go(k){cur=k;draw(true);$("#view").scrollTop=0;if(jump){const e=document.getElementById("part"+jump);if(e)e.scrollIntoView({block:"start"});jump=null}}
function pickStep(){const n=need();if(n)return n[0];for(const s of STEPS)if(S.steps[s[0]]!="done")return s[0];return "final"}
function vVideo(){const i=S.info,n=S.clips.length;
 if(!n)return {h:`<h1>Add your video</h1><p class="intro">Drop your video clips here. They are joined in name order, then your agent writes down what you say and starts the edit.</p>
  <div class="drop-zone">${svg("film","")}<b>Drag video clips here</b>MP4, MOV, MKV and other video files<br><button class="btn primary" id="add">Choose Files…</button></div>`};
 let h=`<h1>Your video</h1><p class="intro">${n} clip${n>1?"s":""}, joined in name order. Drag more clips onto this window to add them.</p>`;
 h+=i?`<div class="group"><video controls src="/media/source.mp4" preload="metadata"></video></div>`:`<div class="group"><div class="gr"><span class="state">${busy()?'<i class="spin"></i>Your agent is joining your clips into one video.':"Not joined yet. Your agent joins the clips into one video when it prepares the edit."}</span></div></div>`;
 if(i)h+=`<div class="gh">Details</div><div class="group"><div class="gr"><span class="k">Length</span><span class="v">${fmt(i.duration)}</span></div>${S.kept!=null?`<div class="gr"><span class="k">After cuts</span><span class="v">${fmt(S.kept)}</span></div>`:""}<div class="gr"><span class="k">Size</span><span class="v">${i.width} × ${i.height}</span></div>${S.parts.length?`<div class="gr"><span class="k">Parts</span><span class="v">${S.parts.length}</span></div>`:""}<div class="gr"><span class="k">Folder</span><span class="v">raw/${E(S.project)}/</span></div></div>`;
 h+=`<div class="gh">Clips</div><div class="group">${S.clips.map(c=>`<div class="gr"><span class="ci">${svg("film","")}${E(c)}</span></div>`).join("")}<div class="gr"><span class="muted">Or drag files onto this window</span><button class="btn" id="add">${svg("plus","")}Add Clips…</button></div></div>`;
 const nx=`<button class="btn primary" id="${S.started?"vnext":"vstart"}">Next: Words & Cuts${svg("chev","")}</button>`;
 return {h,f:`<div class="fl">${S.started?(S.lines.length?"Your words are ready.":"Your agent is working on your words."):`<b>${n} clip${n>1?"s":""}</b> ready. Add more, or go on.`}</div><div class="fr"><button class="btn" id="fadd">${svg("plus","")}Add Clips…</button>${nx}</div>`}}
function splitBox(){const p=S.split;if(!p||S.kept==null||S.kept<=p.max)return "";const ch=p.chosen,top=Math.min(8,Math.max(p.suggested+2,4));
 if(splitPick==ch)splitPick=null;const sel=splitPick||ch||0;
 let seg=`<button data-n="1" class="${sel==1?"on":""}">Full length</button>`;for(let n=2;n<=top;n++)seg+=`<button data-n="${n}" class="${sel==n?"on":""}">${n} parts</button>`;
 const O=p.options||{},L=(n)=>O[n]||(n==ch?p.lengths:n==p.suggested?p.suggested_lengths:null);
 const parts=(n)=>`${n} parts${L(n)?": "+L(n).map(fmt).join(", "):""}`;
 let msg;
 if(splitPick){const made=S.parts.some(x=>x.snaps.length||x.preview_video||x.final);
  msg=(splitPick==1?`One ${fmt(S.kept)} video, good for YouTube.`:`${parts(splitPick)}. Each ends on a full sentence.`)+
   (ch?` Now: ${ch==1?"full length":ch+" parts"}.`:"")+(made?` <b>The current part edits will be put aside and made again.</b>`:"");}
 else msg=ch==1?`One ${fmt(S.kept)} video, good for YouTube.`:ch>1?`${parts(ch)}. Each ends on a full sentence and opens with “Part 1/${ch}”.`:`Reels, Shorts and TikTok take up to ${fmt(p.max)}. Suggested: <b>${p.suggested} parts</b> (${p.suggested_lengths.map(fmt).join(", ")}). Pick one and click Apply.`;
 const btns=splitPick?`<div class="sbtn"><button class="btn" id="spc">Cancel</button><button class="btn primary" id="spa">Apply</button></div>`:"";
 return `<div class="gh">Length<span class="muted">${fmt(S.kept)} after cuts</span></div><div class="group split"><div class="gr"><div><div class="seg" role="group" aria-label="Split into parts">${seg}</div><p style="margin-top:8px">${msg}</p>${btns}</div></div></div>`}
function vTranscript(){if(!S.lines.length)return S.started||!S.clips.length?{h:`<h1>Words & Cuts</h1><p class="intro">${S.clips.length?"Your agent is writing down everything you say. This takes a few minutes.":"Add your video first."}</p>${S.clips.length?`<div class="group"><div class="gr"><span class="state">${S.stopped?"Stopped":'<i class="spin"></i>Listening to your video …'}</span></div></div>`:""}`}
  :{h:`<h1>Words & Cuts</h1><p class="intro">Your clips are ready. Start, and your agent joins them and writes down everything you say.</p>`,f:`<div class="fl"></div><div class="fr"><button class="btn primary" id="vstart">Start${svg("chev","")}</button></div>`};
 const rows=S.lines.map((l,k)=>(l.part&&(k==0||S.lines[k-1].part!=l.part)?`<div class="pdiv">Part ${l.part}</div>`:"")+`<div class="tr ${(keep[l.i]??l.keep)?"":"cut"}" data-i="${l.i}"><div class="c"><input type="checkbox" class="chk" aria-label="Keep this line" title="Keep in the video" ${(keep[l.i]??l.keep)?"checked":""}></div><button class="tm tc" title="Play from here">${fmt(l.s)}</button><div class="tx ${edits[l.i]!=null?"chg":""}" contenteditable="true" spellcheck="false" dir="${S.rtl?"rtl":"auto"}">${E(edits[l.i]??l.text)}</div></div>`).join("");
 return {h:`<h1>Words & Cuts</h1><p class="intro">Click any line to fix its words; they become your subtitles. Untick a line to cut it from the video. Click a time to play that moment.</p>${splitBox()}
 <div class="gh">Transcript</div><div class="ed"><div class="tbl"><div class="th"><div>Keep</div><div>Time</div><div>Words</div></div>${rows}</div>
 <div class="viewer"><div class="group"><video id="sv" controls src="/media/source.mp4" preload="metadata"></video><div class="gr"><span class="k">After cuts</span><span class="big" id="kept">${S.kept!=null?fmt(S.kept):"–"}</span></div></div></div></div>`,f:saveFoot()}}
function changes(){let n=Object.keys(edits).length;for(const[k,v]of Object.entries(keep)){const l=S.lines.find(x=>x.i==k);if(l&&l.keep!=v)n++}return n}
function saveFoot(){const n=changes();return `<div class="fl">${n?`<b>${n} unsaved change${n==1?"":"s"}</b>`:"All changes saved"}</div><div class="fr"><button class="btn" id="undo" ${n?"":"disabled"}>Revert</button><button class="btn primary" id="save" ${n?"":"disabled"}>Save Changes</button></div>`}
function refreshFoot(){if(cur!="transcript")return;$("#foot").innerHTML=saveFoot();addNext();bindFoot()}
/* a Next button on every step's bar (the Video step brings its own, which also starts the edit) */
const NX={transcript:"style",style:"preview",preview:"final"};
function addNext(){const to=NX[cur];if(!to)return;const ft=$("#foot");
 if(!ft.querySelector(".fr"))ft.innerHTML=`<div class="fl"></div><div class="fr"></div>`;
 const pri=[...ft.querySelectorAll(".btn.primary")].some(b=>!b.disabled),b=document.createElement("button");
 b.className="btn"+(pri?"":" primary");b.id="gonext";b.innerHTML=`Next: ${STEPS.find(s=>s[0]==to)[1]}${svg("chev","")}`;
 b.onclick=()=>{if(cur=="transcript"&&changes())return toast("Save or revert your changes first.");go(to)};
 ft.querySelector(".fr").appendChild(b)}
function bindFoot(){const sv=$("#save"),u=$("#undo"),ap=$("#ap");
 if(u)u.onclick=()=>{edits={};keep={};draw(true)};
 if(sv)sv.onclick=async()=>{try{let m=[];if(Object.keys(edits).length){const r=await post("/api/transcript",{edits});m.push(r.changed+" line"+(r.changed==1?"":"s")+" fixed")}
  const kk={};for(const[k,v]of Object.entries(keep)){const l=S.lines.find(x=>x.i==k);if(l&&l.keep!=v)kk[k]=v}
  if(Object.keys(kk).length){const r=await post("/api/cut",{keep:kk});m.push("the video is now "+fmt(r.kept_seconds))}
  edits={};keep={};toast(m.length?"Saved: "+m.join(", ")+".":"Nothing to save.");await load(true)}catch(e){toast("Could not save: "+e.message)}};
 if(ap)ap.onclick=async()=>{ap.disabled=true;await post("/api/approve");toast("Approved. Your agent is making the final video"+(S.parts.length>1?"s.":"."));load(true)}}
function redrawSplit(){const g=$(".split");if(!g)return;const w=document.createElement("div");w.innerHTML=splitBox();g.previousElementSibling.remove();g.replaceWith(...w.children);bindView()}
function bindView(){document.querySelectorAll(".tr").forEach(r=>{const i=+r.dataset.i,l=S.lines.find(x=>x.i==i);
 r.querySelector(".tm").onclick=()=>{const v=$("#sv");v.currentTime=l.s;v.play()};
 const tx=r.querySelector(".tx");tx.oninput=()=>{edits[i]=tx.innerText.trim();tx.classList.add("chg");refreshFoot()};
 r.querySelector(".chk").onchange=e=>{keep[i]=e.target.checked;r.classList.toggle("cut",!e.target.checked);refreshFoot()}});
 document.querySelectorAll(".split .seg button").forEach(b=>b.onclick=()=>{splitPick=+b.dataset.n;redrawSplit()});
 const sc=$("#spc");if(sc)sc.onclick=()=>{splitPick=null;redrawSplit()};
 const sa=$("#spa");if(sa)sa.onclick=async()=>{sa.disabled=true;sc.disabled=true;sa.innerHTML=`<i class="spin"></i>Applying`;
  try{const r=await post("/api/split",{parts:splitPick});splitPick=null;toast(r.parts>1?`Split into ${r.parts} parts: ${r.lengths.map(fmt).join(", ")}.`:"Keeping the full length.");await load(true)}catch(e){sa.disabled=false;sc.disabled=false;sa.textContent="Apply";toast("Could not split: "+e.message)}};
 const a=$("#add");if(a)a.onclick=()=>$("#pick").click();
 const fa=$("#fadd");if(fa)fa.onclick=()=>$("#pick").click();
 const vn=$("#vnext");if(vn)vn.onclick=()=>go("transcript");
 const vs=$("#vstart");if(vs)vs.onclick=async()=>{vs.disabled=true;try{await post("/api/start");cur="transcript";await load(true);$("#view").scrollTop=0}catch(e){vs.disabled=false;toast("Could not start: "+e.message)}};
 const fb=$("#fbs");if(fb)fb.onclick=async()=>{let t=$("#fbt").value.trim();if(!t){$("#fbt").focus();return}const fp=$("#fbp");if(fp&&fp.value)t=`[Part ${fp.value}] `+t;
  await post("/api/feedback",{text:t});$("#fbt").value="";toast("Sent. Your agent is working on it.");load(true)};bindFoot()}
function vStyle(){const c=S.choice;let h=`<h1>Style</h1><p class="intro">${c?"This is what your agent uses. Pick again below to change it.":"Choose what to make, then a style. For an edit you also choose colour, light, background and voice; every option shows a preview made from your own video."}</p>`;
 if(c){const r=(k,v)=>`<div class="gr"><span class="k">${k}</span><span class="v">${v}</span></div>`;
  h+=`<div class="group">${r("Style",E(c.name))}${r("Make",c.mode=="film"?"Animated film":"Edit my video")}${c.look?r("Colour",E(c.look.grade))+r("Light",c.look.light?"DSLR light":"Camera light")+r("Background",c.look.background=="none"?"Your own":E(c.look.background)):""}${c.voice?r("Voice",c.voice=="off"?"Original sound":E(c.voice)):""}</div><div class="gh">Change the style</div>`}
 return {h:h+`<iframe src="/style" title="Style picker"></iframe>`}}
function hasPrev(){if(S.parts.length)return S.parts.every(p=>p.snaps.length||p.preview_video);return !!(S.sheet||S.preview_video||S.live_preview)}
const strip=a=>`<div class="strip">${a.map(u=>`<a href="${u}" target="_blank" rel="noopener"><img src="${u}" alt="Snapshot of the edit" loading="lazy"></a>`).join("")}</div>`;
function vPreview(){const pl=S.parts.length>1?"s":"";let h=`<h1>Preview</h1><p class="intro">Look through the edit. Ask for changes in your own words, or approve it and your agent makes the final video${pl}.</p>`;
 if(S.live_preview)h+=`<div class="group"><div class="gr"><span class="ci">${svg("preview","")}Live preview of the full edit</span><a class="btn" href="${S.live_preview}" target="_blank" rel="noopener">Open Preview</a></div></div>`;
 if(S.preview_video)h+=`<div class="gh">Preview video</div><div class="group"><video controls src="${S.preview_video}"></video></div>`;
 if(S.snaps.length)h+=`<div class="gh">Snapshots</div><div class="group">${strip(S.snaps)}</div>`;else if(S.sheet)h+=`<div class="gh">Snapshots</div><div class="group"><img class="full" src="${S.sheet}" alt="Snapshots of the edit"></div>`;
 for(const p of S.parts){const ok=p.snaps.length||p.preview_video;h+=`<div class="gh" id="part${p.i}">Part ${p.i}<span class="muted">${fmt(p.kept)}</span></div><div class="group">`+(p.preview_video?`<video controls src="${p.preview_video}"></video>`:"")+
  (p.snaps.length?strip(p.snaps):(ok?"":`<div class="gr"><span class="state">${S.stopped?"Stopped":busy()?'<i class="spin"></i>Waiting for your agent to build this part':"Not built yet"}</span></div>`))+`</div>`}
 if(!S.parts.length&&!hasPrev())h+=`<div class="group"><div class="gr"><span class="state">${S.stopped?"Stopped.":!S.clips.length?"Add your video first.":S.steps.style!="done"?"Pick a style first; then your agent designs the edit.":'<i class="spin"></i>Your agent is designing the edit. Snapshots show up here.'}</span></div></div>`;
 h+=`<div class="gh">Ask for changes</div><div class="group"><div class="pad"><textarea id="fbt" placeholder="For example: bigger subtitles, remove the graphic at 0:20, warmer colours"></textarea></div><div class="gr" style="border-top:0;padding-top:0">${S.parts.length?`<select id="fbp" aria-label="Which part"><option value="">All parts</option>${S.parts.map(p=>`<option value="${p.i}">Part ${p.i}</option>`).join("")}</select>`:"<span></span>"}<button class="btn" id="fbs">Send to Agent</button></div></div>`;
 if(S.feedback.length)h+=`<div class="gh">History</div><div class="group hist">${S.feedback.slice().reverse().map(f=>`<div class="gr"><span>${f.type=="approve_render"?"<b>Approved for the final video"+pl+"</b>":E(f.data.text)}</span><small>${E(f.t)}</small></div>`).join("")}</div>`;
 const appr=S.feedback.length&&S.feedback[S.feedback.length-1].type=="approve_render";
 const f=`<div class="fl">${appr?`<b>Approved.</b> Your agent is making the final video${pl}.`:hasPrev()?`Happy with it? Your agent makes the final video${pl} next.`:(S.parts.length?"You can approve once every part is built.":"You can approve once there is something to look at.")}</div><div class="fr"><button class="btn primary lg" id="ap" ${hasPrev()&&!appr?"":"disabled"}>Make Final Video${pl}</button></div>`;
 return {h,f}}
function vFinal(){const o=`output/${E(S.project)}/`;
 if(S.parts.length)return {h:`<h1>Export</h1><p class="intro">${S.parts.length} parts, saved in <b>${o}</b> with a subtitle file (.srt) for each.${S.progress?" "+E(S.progress):""}</p>`+S.parts.map(p=>`<div class="gh" id="part${p.i}">Part ${p.i}<span class="muted">${fmt(p.kept)}</span></div><div class="group">`+
  (p.final?`<video controls src="${p.final}"></video><div class="gr"><span class="v" style="text-align:left">${E(p.final_name)}</span><a class="btn" href="${p.final}" download="${E(p.final_name)}">Download</a></div>`:`<div class="gr"><span class="state">Made after you approve the preview</span></div>`)+`</div>`).join("")};
 if(!S.final)return {h:`<h1>Export</h1><p class="intro">${S.progress?E(S.progress):"After you approve the preview, your agent makes the final video. It shows up here to watch and download."}</p>`};
 return {h:`<h1>Your video is ready</h1><p class="intro">Saved in <b>${o}</b> with a subtitle file (.srt). Want a change? Ask in Preview.</p><div class="group"><video controls src="${S.final}"></video><div class="gr"><span class="v" style="text-align:left">${E(S.final_name)}</span><a class="btn primary" href="${S.final}" download="${E(S.final_name)}">Download</a></div></div>`}}
function draw(force){const ae=document.activeElement;if(!force&&ae&&(ae.classList.contains("tx")||(ae.id=="fbt"&&ae.value)))return nav();
 nav();const v={video:vVideo,transcript:vTranscript,style:vStyle,preview:vPreview,final:vFinal}[cur]();
 $("#foot").innerHTML=v.f||"";addNext();
 if(cur=="style"&&$("#view iframe")){const t=document.createElement("div");t.innerHTML=v.h;const g=t.querySelector(".group"),og=$("#view .group");if(g&&og)og.outerHTML=g.outerHTML;bindView();return}
 const sv=$("#view").scrollTop;$("#view").innerHTML=`<div class="inner">${v.h}</div>`;$("#view").scrollTop=sv;bindView()}
let lastKey="";
async function load(force){let N;try{N=await (await fetch("/api/state")).json()}catch(e){$("#say").textContent="The Studio stopped. Ask your agent to start it again.";$("#spin").style.display="none";return}
 if(N.home||(S&&N.project!=S.project)){location.reload();return}S=N;
 if(!cur)cur=pickStep();
 const key=JSON.stringify([S.steps,S.lines.length,S.sheet,S.final,S.preview_video,S.live_preview,S.feedback.length,S.choice,S.kept,S.split,S.parts,S.clips,S.info,S.started,S.stopped]);
 if(force||key!=lastKey){lastKey=key;if(cur=="transcript"&&changes()&&!force){nav();return}draw(force)}else nav()}
// drag and drop video files onto the window
const VEXT=/\.(mp4|mov|mkv|avi|webm|m4v|mts|3gp|wmv)$/i;let dragN=0;
const hasFiles=e=>e.dataTransfer&&[...e.dataTransfer.types].includes("Files");
addEventListener("dragenter",e=>{if(!hasFiles(e))return;e.preventDefault();dragN++;$("#dropov").classList.add("on")});
addEventListener("dragover",e=>{if(hasFiles(e))e.preventDefault()});
addEventListener("dragleave",e=>{if(!hasFiles(e))return;if(--dragN<=0){dragN=0;$("#dropov").classList.remove("on")}});
addEventListener("drop",e=>{if(!hasFiles(e))return;e.preventDefault();dragN=0;$("#dropov").classList.remove("on");addFiles([...e.dataTransfer.files])});
$("#pick").onchange=e=>{addFiles([...e.target.files]);e.target.value=""};
function sendFile(f,i,n){return new Promise(res=>{const x=new XMLHttpRequest();x.open("POST","/api/clip?name="+encodeURIComponent(f.name));x.setRequestHeader("Content-Type","application/octet-stream");
 $("#upn").textContent=`Adding ${f.name}`;$("#ups").textContent=n>1?`File ${i} of ${n}`:"";$("#upb").style.width="0";$("#up").style.display="block";
 x.upload.onprogress=p=>{if(p.lengthComputable){$("#upb").style.width=(100*p.loaded/p.total)+"%";$("#ups").textContent=`${n>1?`File ${i} of ${n}, `:""}${Math.round(100*p.loaded/p.total)}%`}};
 x.onload=()=>{let r={};try{r=JSON.parse(x.responseText)}catch(_){}res(x.status==200?{ok:1,file:r.file}:{err:r.error||("error "+x.status)})};x.onerror=()=>res({err:"the copy was interrupted"});x.send(f)})}
async function addFiles(fs){const ok=fs.filter(f=>VEXT.test(f.name)),bad=fs.length-ok.length;
 if(!ok.length){toast("Only video files can be added (MP4, MOV, MKV, …).");return}
 let done=[],err=null;for(let i=0;i<ok.length;i++){const r=await sendFile(ok[i],i+1,ok.length);if(r.ok)done.push(r.file);else{err=r.err;break}}
 $("#up").style.display="none";
 toast(err?`Could not add ${ok[done.length].name}: ${err}`:`Added ${done.length} clip${done.length>1?"s":""}${bad?` (${bad} other file${bad>1?"s":""} skipped)`:""}. Your agent prepares the video again.`);load(true)}
// collapsible sidebar (remembered; Control-Command-S on a Mac, Ctrl+Alt+S elsewhere, like the View menu of a Mac app)
const MAC=/Mac|iPhone|iPad/.test(navigator.platform),KEY=MAC?"⌃⌘S":"Ctrl+Alt+S";
/* ---- projects: switch, new, clear ---- */
const pm=$("#pmenu"),pb=$("#projb");
function closeMenu(){pm.hidden=true;pb.setAttribute("aria-expanded","false");$("#projm").setAttribute("aria-expanded","false")}
const PST={new:"no clips yet",clips:"clips added",transcribed:"in progress",edited:"in progress",finished:"finished"};
pb.onclick=e=>openMenu(e,pb);$("#projm").onclick=e=>openMenu(e,$("#projm"));
async function openMenu(e,btn){e.stopPropagation();if(!pm.hidden)return closeMenu();let L=[];try{L=await (await fetch("/api/projects")).json()}catch(_){}
 pm.innerHTML=`<div class="mh">Projects</div>`+L.map(p=>`<button role="menuitem" data-open="${E(p.name)}"><span class="ck">${p.current?svg("check",""):""}</span><span class="nm">${E(p.name)}</span><small>${PST[p.state]||""}</small></button>`).join("")+
  `<hr><button role="menuitem" id="mnew"><span class="ck"></span><span class="nm">New Project…</span></button><button role="menuitem" id="mclr"><span class="ck"></span><span class="nm">Clear This Project…</span></button><button role="menuitem" class="red" id="mdel"><span class="ck"></span><span class="nm">Delete This Project…</span></button>`;
 const br=btn.getBoundingClientRect();pm.style.top=(br.bottom+6)+"px";pm.style.left=Math.max(8,br.left)+"px";pm.hidden=false;btn.setAttribute("aria-expanded","true");(pm.querySelector("[data-open]:not(:has(svg))")||pm.querySelector("button")).focus();
 pm.querySelectorAll("[data-open]").forEach(b=>b.onclick=async()=>{closeMenu();if(b.dataset.open==S.project)return;try{await post("/api/project/open",{name:b.dataset.open});location.reload()}catch(e){toast("Could not open it: "+e.message)}});
 $("#mnew").onclick=()=>{closeMenu();$("#newn").value="";$("#newe").textContent="";$("#newdlg").showModal()};
 $("#mclr").onclick=()=>{closeMenu();openClear(false)};$("#mdel").onclick=()=>{closeMenu();openClear(true)}}
let delMode=false;$("#pclr").onclick=()=>openClear(false);$("#pdel").onclick=()=>openClear(true);
async function openClear(del){delMode=del;let I;try{I=await post("/api/project/clearinfo")}catch(e){return toast("Could not read the project: "+e.message)}
 const mb=m=>m>=1000?(m/1000).toFixed(1)+" GB":m+" MB",row=(id,on,t,d,gone)=>`<label data-gone="${E(gone)}"><input type="checkbox" class="chk" id="${id}" ${on?"checked":""}><span>Keep ${t}<small>${d}</small></span></label>`;
 $("#clrp").textContent=I.project;
 $("#clrk").innerHTML=(I.finished?row("kf",1,"finished videos",`${I.finished} video${I.finished==1?"":"s"}, ${mb(I.finished_mb)} in output/`,"Finished videos go to the Recycle Bin."):"")+
  (I.has_transcript?row("kt",1,"transcript and cuts","Your fixed words and cuts; no need to transcribe again","The transcript and cuts are deleted; the video is transcribed again next time."):"")+
  "";if(del)$("#clrk").innerHTML=I.finished?row("kf",1,"finished videos",`${I.finished} video${I.finished==1?"":"s"}, ${mb(I.finished_mb)} in output/`,"Finished videos go to the Recycle Bin."):"";
 $("#clrv").textContent=del?"Delete":"Clear";
 $("#clrt").textContent=del?(I.clips?`The project and its ${I.clips} clip${I.clips==1?"":"s"} (${mb(I.clips_mb)}) go to the Recycle Bin, and you start a new project.`:"This project has no clips. It is removed and you start a new project.")+(I.finished?" Choose what to keep:":"")
  :"The edit is removed: style, graphics, parts, snapshots and previews. Your clips stay."+($("#clrk").innerHTML?" Choose what to keep:":"");
 $("#clrk").style.display=$("#clrk").innerHTML?"":"none";
 const upd=()=>{const g=[...$("#clrk").querySelectorAll("label")].filter(l=>{const off=!l.querySelector("input").checked;l.classList.toggle("off",off);return off}).map(l=>l.dataset.gone);
  $("#clrn").textContent=g.join(" ");$("#clryes").textContent=delMode?"Delete Project":"Clear"};
 $("#clrk").querySelectorAll("input").forEach(c=>c.onchange=upd);upd();$("#clrdlg").showModal()}
addEventListener("click",e=>{if(!pm.hidden&&!pm.contains(e.target))closeMenu()});
pm.addEventListener("keydown",e=>{const b=[...pm.querySelectorAll("button")],i=b.indexOf(document.activeElement);
 if(e.key=="Escape"){const o=$("#projm").getAttribute("aria-expanded")=="true"?$("#projm"):pb;closeMenu();o.focus()}else if(e.key=="ArrowDown"||e.key=="ArrowUp"){e.preventDefault();b[(i+(e.key=="ArrowDown"?1:b.length-1))%b.length].focus()}});
$("#newno").onclick=()=>$("#newdlg").close();
$("#newf").onsubmit=async e=>{e.preventDefault();const n=$("#newn").value.trim();if(!n){$("#newe").textContent="Type a name first.";return}
 $("#newyes").disabled=true;try{await post("/api/project/new",{name:n});location.reload()}catch(x){let m=x.message;try{m=JSON.parse(m).error}catch(_){}$("#newe").textContent=m;$("#newyes").disabled=false}};
$("#clrno").onclick=()=>$("#clrdlg").close();
$("#clryes").onclick=async()=>{const b=$("#clryes");b.disabled=true;try{const k=id=>{const c=$("#"+id);return c?c.checked:true};
 const r=await post("/api/project/clear",{keep_finished:k("kf"),keep_transcript:delMode?false:k("kt"),keep_clips:!delMode});$("#clrdlg").close();
 if(r.removed_project){location.reload();return}
 else{toast(`Cleared. ${r.freed_mb} MB freed.`);cur=null;await load(true)}}catch(x){toast("Could not clear: "+x.message)}b.disabled=false};
function setSide(open,save){$(".app").classList.toggle("collapsed",!open);const b=$("#sbt");b.setAttribute("aria-expanded",open);
 b.title=(open?"Hide Sidebar":"Show Sidebar")+" ("+KEY+")";b.setAttribute("aria-label",open?"Hide sidebar":"Show sidebar");if(save)localStorage.setItem("ve-sidebar",open?"open":"closed")}
$("#sbt").onclick=()=>setSide($(".app").classList.contains("collapsed"),true);
addEventListener("keydown",e=>{if(e.code=="KeyS"&&e.ctrlKey&&(MAC?e.metaKey:e.altKey&&!e.metaKey)){e.preventDefault();$("#sbt").click()}});
$(".app").style.transition="none";setSide(localStorage.getItem("ve-sidebar")!="closed",false);requestAnimationFrame(()=>requestAnimationFrame(()=>$(".app").style.transition=""));
load(true);setInterval(()=>load(false),3000);
</script></body></html>"""


HOME = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>New Project - Video Editor</title>
<meta name="viewport" content="width=device-width,initial-scale=1">__UI__<style>
html,body{height:100%;margin:0}body{display:flex;flex-direction:column;background:var(--win);color:var(--txt)}
.tb{height:52px;display:flex;align-items:center;gap:10px;padding:0 14px;background:var(--bar);border-bottom:1px solid var(--sep);flex:none}
.tb .icon{width:28px;height:28px;border-radius:7px;background:linear-gradient(180deg,#48484a,#1c1c1e);display:grid;place-items:center}
.tb .icon svg{width:17px;height:17px}.tb b{font-size:13.5px;flex:1}
main{flex:1;overflow:auto;display:flex;justify-content:center;padding:48px 20px}
.card{width:min(460px,100%)}
h1{font-size:24px;font-weight:700;margin:0 0 6px;letter-spacing:-.01em}.intro{color:var(--txt2);margin:0 0 22px;font-size:13.5px;line-height:1.5}
.step{display:flex;gap:10px;align-items:center;font-size:12px;font-weight:600;color:var(--txt2);margin:0 0 7px}
.num{width:20px;height:20px;border-radius:50%;background:var(--blue);color:#fff;display:grid;place-items:center;font-size:11px;flex:none}
.num.off{background:var(--fill2);color:var(--txt3)}
form{display:flex;gap:8px;margin:0 0 6px}form input{flex:1;min-width:0;font:inherit;font-size:14px;color:var(--txt);height:34px;box-sizing:border-box}
form .btn{height:34px}
.err{color:#e5484d;font-size:12px;min-height:17px;margin:0 0 14px}
input.need{box-shadow:0 0 0 3px rgba(10,114,232,.45)}
.drop{border:2px dashed var(--ctl-line);border-radius:12px;padding:30px 18px;text-align:center;color:var(--txt3);font-size:13px;transition:.15s}
.drop svg{width:34px;height:34px;display:block;margin:0 auto 8px}
.drop b{display:block;color:var(--txt2);margin-bottom:3px}
.drop.held{border-color:var(--blue);color:var(--txt2)}.drop.held b{color:var(--txt)}
body.dragging .drop{border-color:var(--blue);background:var(--fill2)}
.gh{font-size:12px;font-weight:600;color:var(--txt2);margin:28px 0 7px}
.list{border-radius:10px;background:var(--group);overflow:hidden}
.list button{display:flex;align-items:center;gap:10px;width:100%;padding:10px 12px;border:0;background:none;color:var(--txt);font:inherit;font-size:13px;text-align:left;cursor:pointer}
.list button+button{border-top:1px solid var(--sep)}.list button:hover{background:var(--fill2)}
.list span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.list small{color:var(--txt3);font-size:11.5px}
.list svg{width:12px;height:12px;color:var(--txt3)}
</style></head><body>
<header class="tb"><div class="icon"><svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"><rect x="3" y="6" width="13" height="12" rx="2.5"/><path d="M16 10.5l5-3v9l-5-3z"/></svg></div><b>Video Editor</b>__TOGGLE__</header>
<main><div class="card">
 <h1>New Project</h1><p class="intro">One project is one video. Name it first, then add the clips you filmed for it.</p>
 <div class="step"><span class="num">1</span>Name your project</div>
 <form id="f"><input id="n" type="text" placeholder="e.g. python-tips" maxlength="60" autocomplete="off" spellcheck="false" aria-label="Project name" autofocus><button class="btn primary" id="go" type="submit">Create</button></form>
 <p class="err" id="e"></p>
 <div class="step"><span class="num off" id="n2">2</span>Add your clips</div>
 <div class="drop" id="d"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M7.5 5v14M16.5 5v14M3.5 9.5h4M3.5 14.5h4M16.5 9.5h4M16.5 14.5h4"/></svg><b id="dt">Name the project first</b><span id="ds">Then drag your video clips here.</span></div>
 <div id="old"></div>
</div></main>
<script>
const $=s=>document.querySelector(s),E=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const VEXT=/\.(mp4|mov|mkv|avi|webm|m4v|mts|3gp|wmv)$/i;let held=[],dn=0;
async function post(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})});const t=await r.text();if(!r.ok){let m=t;try{m=JSON.parse(t).error}catch(_){}throw new Error(m)}return JSON.parse(t)}
function showHeld(){const d=$("#d");d.classList.toggle("held",held.length>0);
 $("#dt").textContent=held.length?`${held.length} clip${held.length>1?"s":""} ready`:"Name the project first";
 $("#ds").textContent=held.length?"They are added when you click Create.":"Then drag your video clips here."}
addEventListener("dragenter",e=>{e.preventDefault();dn++;document.body.classList.add("dragging")});
addEventListener("dragleave",()=>{if(--dn<=0){dn=0;document.body.classList.remove("dragging")}});
addEventListener("dragover",e=>e.preventDefault());
addEventListener("drop",e=>{e.preventDefault();dn=0;document.body.classList.remove("dragging");
 const fs=[...e.dataTransfer.files].filter(f=>VEXT.test(f.name));if(!fs.length){$("#e").textContent="Those are not video files.";return}
 held=held.concat(fs);showHeld();const n=$("#n");if(!n.value.trim()){n.classList.add("need");n.focus();$("#e").textContent="Give the project a name to add these clips."}});
$("#n").oninput=()=>{$("#n").classList.remove("need");$("#e").textContent=""};
function send(f){return new Promise((ok,no)=>{const x=new XMLHttpRequest();x.open("POST","/api/clip?name="+encodeURIComponent(f.name));x.setRequestHeader("Content-Type","application/octet-stream");
 x.onload=()=>x.status==200?ok():no(new Error((x.responseText||"").slice(0,200)));x.onerror=()=>no(new Error("the copy stopped"));x.send(f)})}
$("#f").onsubmit=async e=>{e.preventDefault();const n=$("#n").value.trim();if(!n){$("#n").classList.add("need");$("#e").textContent="Type a name first.";$("#n").focus();return}
 const b=$("#go");b.disabled=true;$("#n").disabled=true;
 try{await post("/api/project/new",{name:n});$("#n2").classList.remove("off");
  for(let i=0;i<held.length;i++){$("#dt").textContent=`Adding clip ${i+1} of ${held.length} …`;$("#ds").textContent=held[i].name;await send(held[i])}
  location.reload()}catch(x){$("#e").textContent=x.message;b.disabled=false;$("#n").disabled=false}};
fetch("/api/projects").then(r=>r.json()).then(L=>{if(!L.length)return;const P={new:"no clips yet",clips:"clips added",transcribed:"in progress",edited:"in progress",finished:"finished"};
 $("#old").innerHTML=`<div class="gh">Or open a project</div><div class="list">`+L.map(p=>`<button data-p="${E(p.name)}"><span>${E(p.name)}</span><small>${P[p.state]||""}</small><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M9 6l6 6-6 6"/></svg></button>`).join("")+`</div>`;
 document.querySelectorAll("[data-p]").forEach(b=>b.onclick=async()=>{try{await post("/api/project/open",{name:b.dataset.p});location.reload()}catch(x){$("#e").textContent=x.message}})}).catch(()=>{});
</script></body></html>"""


def home_page() -> str:
    """The New Project screen: shown when no project is open (after one is deleted)."""
    import ui
    return HOME.replace("__UI__", ui.UI_HEAD).replace("__TOGGLE__", ui.UI_TOGGLE)


def page(project: str) -> str:
    import html
    import ui
    return PAGE.replace("__UI__", ui.UI_HEAD).replace("__TOGGLE__", ui.UI_TOGGLE).replace("__PROJECT__", html.escape(project))


# ------------------------------------------------------------------------------------------------- CLI
def cmd_studio(args):
    import stylepicker
    if not args.project:                         # no project yet: the Studio opens on the New Project screen
        if args.wait:                            # wait until the user creates or opens a project on that screen
            pid_f, end = WORK / "_picker.pid", time.time() + args.timeout
            while time.time() < end:
                try:
                    cur = pid_f.read_text().split()[1]
                except Exception:  # noqa: BLE001
                    cur = "-"
                if cur != "-":
                    print(json.dumps({"type": "project_opened", "data": {"project": cur}}))
                    return
                time.sleep(1.5)
            print("no project yet")
            return
        if args.say is not None or args.events or args.resume:
            sys.exit("ERROR: give the project name")
        url = stylepicker.start("", args.port, not args.no_open, path="/")
        print(f"studio: {url}  (New Project screen: the user names the project and drops the clips. Run  studio --wait  "
              f"to learn the project name, then follow it with  studio <name> --wait)")
        return
    project = ve.safe_name(args.project)
    if args.say is not None:
        say(project, args.say)
        print("status shown in the studio:", args.say)
        return
    if args.resume:
        log_event(project, "resume", {"by": "agent"})
        read_new_events(project)
        print("stop cleared")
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
    j = sub.add_parser("studio-job", help=argparse.SUPPRESS)
    j.add_argument("project")
    j.set_defaults(fn=cmd_studio_job)
    p = sub.add_parser("studio", help="open the browser studio: every step of the edit, editable by the user")
    p.add_argument("project", nargs="?", help="project name (none: open the New Project screen)")
    p.add_argument("--say", help="status text shown to the user on top of the studio page")
    p.add_argument("--wait", action="store_true", help="wait for the user's next action on the page and print it")
    p.add_argument("--events", action="store_true", help="print the user's actions not read yet")
    p.add_argument("--resume", action="store_true", help="clear the user's Stop (when they ask in chat to go on)")
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--no-open", action="store_true")
    p.add_argument("--port", type=int, default=3003)
    p.set_defaults(fn=cmd_studio)
