# AGENTS.md - AI Video Editor

Instructions for any AI coding agent (Claude Code, OpenAI Codex, OpenCode, Cursor, Gemini CLI, Aider, ...)
working in this repository. The user drops raw video shots into `raw/<project>/` and asks you to edit them; you
are the video editor. All tools are plain command-line programs, so any agent that can run shell commands
(and ideally view images) can do the full workflow.

- **First-time setup** on a new machine: follow [SETUP.md](SETUP.md) (`setup.ps1` installs everything).
- **Personal preferences:** if `LOCAL.md` exists, read it first. It is the user's private notes (names,
  language, hardware) and is git-ignored. Personal config overrides live in `config.local.json` (git-ignored).

## Rules
- Never modify or delete files in `raw/` (originals) unless the user explicitly asks.
- **Projects:** each video is a folder `raw/<project>/` with all its shots (merged automatically). When a loose
  video appears directly in `raw/`, do not start editing: ask the user for a unique project name, run `new <name>`,
  and have them put the clips there (move the loose file yourself only if the user says so).
- One folder per project: everything lives in `work/<project>/`; finished videos go to `output/<project>/`.
  `clean <project>` removes the work folder once the user is happy.
- Always read and fix the transcript before designing the edit; you decide every effect from what is said.
- Always build and look at snapshots (`--snap-only`) before rendering; offer the browser preview before the
  final render. The overlap validator must be clean (no `OVERLAP` lines) and lint must show 0 errors.
- Everything runs locally. Do not upload videos anywhere. Stock b-roll needs `PIXABAY_API_KEY` in `.env` -
  never print or commit it.
- Do not install other third-party video plugins or agent skills without asking the user.

## How to run the tools
From the repository root:
- Windows: `.venv\Scripts\python.exe tools\ve.py <command> ...`
- macOS/Linux (untested): `.venv/bin/python tools/ve.py <command> ...` (FFmpeg and Node.js 22.19+ on PATH)

The video argument is a project name (`raw/<name>/`), or a file path. Long steps (transcription, cutouts,
renders) take minutes: run them in the background and poll `progress <name>` if your agent supports that.

## Workflow

### 0. Project
`list` shows projects and loose files. `new <name>` creates `raw/<name>/`. `prepare <name>` merges the shots
into `work/<name>/source.mp4` (other aspect ratios are fitted on a blurred copy; `work/<name>/clips.json`
holds shot boundaries, good places for `flashes`).

### 1. Inspect
`probe <name>`, `frames <name> --count 8`, then look at the JPGs: speakers, face positions, burned-in text or
logos (these become `avoid` boxes), screen recordings, shot changes. Odd audio (voice on one channel)? Check it
before editing.

### 2. Transcribe and fix the transcript (mandatory)
- `transcribe <name> [--lang ur|hi|en]`. Whisper large-v3 runs locally on the GPU or CPU, and re-checks long gaps
  automatically.
- Read `work/<name>/transcript.txt` completely and fix Whisper errors before anything else: wrong words, garbled
  phrases, English tech terms misspelled in another script, people's names, hallucinated lines over silence or
  music.
  - `fix <name> --seg 12="corrected full sentence"` (re-times the words), `--replace "old=>new"`, `--drop 7 9`.
  - For many lines, write a JSON `{index: "corrected text"}` and apply it with a short script using
    `ve._retime` (see `cmd_fix` in `tools/ve.py`).
  - Recurring misspellings go into `spelling_fixes` (in `config.local.json` for personal names).
  - Only correct what you are confident about from context; keep the speaker's language and wording.
  - Do NOT use Whisper hotwords or initial prompts for names: they made Whisper skip most Urdu speech.

### 3. Cut
`plan <name> --gap 0.4`, read `work/<name>/edl.txt`, then remove false starts, repeated takes (keep the last
good take) and off-topic parts with `cut <name> --remove A-B` (original seconds), `--drop i j`, `--add A-B`.
Tell the user briefly what you cut.

### 4. Design the edit: write `work/<name>/fx.json`
Times are ORIGINAL video seconds; use exact word times from `transcript.json`. The full schema is in the
docstrings at the top of `tools/hyper.py` and `tools/mg.py`.

**Prefer motion graphics over stock footage.** Build an explainer graphic for what is said; use stock b-roll
only when real footage clearly helps. `gallery` renders every template.

| when the speaker... | panel kind (inside a layout) |
|---|---|
| describes a process / steps in order | `flow` (steps appear when said: `"at"`) |
| tells a story over time / a career journey | `timeline` |
| lists options / requirements | `list` (`"logos"` per item for brands) |
| compares numbers / shares | `bars` |
| gives a percentage | `ring` |
| says a single number | `stat` |
| says what to do and what not to do | `dodont` (`do_at` / `dont_at` times) |
| compares two things | `compare` |
| talks about a CV, document or form | `doc` (sections light up when said) |
| talks about emailing / messaging someone | `email` (typed live, then "sent") |
| talks about code, a function or a command | `code` (typing editor with syntax colours) |
| talks about searching / googling | `search` (query types, results slide in) |
| talks about an app, a job board or a feed | `phone` (generic app screen) |
| names a brand / platform / tool | `logo` panel, `stickers`, or a callout with `"logo"` (official logo auto-fetched; `assets/logo/<slug>.svg` overrides) |
| states one key message | `text` (kinetic), `quote`, `card` title, or `bg_swap` (speaker cut out, words behind them; max ~3 per video) |

Layouts: `split_reverse` (panel top, speaker bottom), `pip` (speaker box + panel), `pip_circle`, `broll`
(full-screen panel or footage, voice continues), `card`, `bg_swap`, `split` (b-roll only in reels mode).
Overlays: `hook` (from frame 0), `callouts`, `stickers`, `lowerThirds` (a new speaker), `flashes` (shot or
topic changes), `zooms` (punchlines, full shots only).

Style rules:
- Default look (`config.json`): theme **Mono Pro** (black & white, red accent) and **Editorial Emphasis**
  captions and typography: word-by-word reveal with one big key word per caption, Playfair italic titles. Other
  themes: `midnight`, `sunset`, `emerald` (animated mesh-gradient shader), `classic`, and `paper`.
  Caption looks: `pill`, `karaoke`, `box`, `neon`, `pop`, `paper`. Set them per video with `"theme"`,
  `"captionStyle"`, `"captionColor"` and `"emphasis": [words]` in fx.json, or `--theme` / `--caption-style` /
  `--caption-color`. Use `"theme": "light"` (white) on some panels for rhythm.
- **Paper theme** (`"theme": "paper"`, for "paper / paper-cut / notebook / collage explainer" requests): panels
  become notebook paper (`"theme": "light"` panels become grid paper) that slide in like sheets; split screens get
  torn paper edges; cards are taped and click in; titles are marker handwriting with a red underline; hook and
  callouts are sticky notes; the speaker becomes a polaroid in `pip` and a die-cut sticker in `bg_swap`. It brings
  its own paper-strip captions, so leave `captionStyle` unset. Preview it with `gallery --theme paper`.
- Change the visual every ~8-20 s. Graphics or b-roll should cover ~35-50% of the runtime, never wall-to-wall,
  and the same layout should not repeat twice in a row.
- B-roll must match the words; generic stock hurts retention. Use concrete English queries, e.g.
  `"stock:person scrolling phone"`.
- Default platform `reels`: text stays inside y 180-1330 px and clear of the right action rail. Use
  `--platform youtube` for long-form. The planner and validator enforce zones and report moved or dropped items.
- Keep callouts and stickers to ~1 per 15-30 s; never two things in the top band at once.

### 5. Build and look (no render)
`hyper <name> --snap-only` prints the planner report, runs the overlap validator and lint, and snapshots every
layout. **Look at the snapshots and fix anything ugly** (cramped text, covered faces, bad b-roll). Add frames
with `--snap 12.5,40` (edited-timeline seconds).
**Browser preview:** `preview <name>` opens the live HyperFrames preview (free, local, at `127.0.0.1:3002`).
Stop it with `preview <name> --stop`.

### 6. Render and verify
`hyper <name>` writes `output/<name>/<name>_final.mp4` and `.srt` (GPU NVENC encoding when the NVIDIA driver is
610+, otherwise CPU). Then `frames output/<name>/<name>_final.mp4 --count 8` and check loudness (~ -14 LUFS).
Report the path, duration before -> after, and the effects used.

## Other commands
`render <name> --style engaging` (fast ffmpeg-only edit), `clips <name> --spec highlights.json` (shorts),
`broll "<words>"`, `doctor` (health check), `merge`, `silences`.

## Repository layout
- `tools/ve.py` - toolkit (probe, frames, transcribe, fix, plan, cut, render, clips, projects, doctor)
- `tools/hyper.py` - HyperFrames engine (layouts, zones, overlap validator, themes, captions, panels, preview,
  gallery, background swap, logos, clean)
- `tools/mg.py` - motion-graphics templates; `tools/stock.py` - stock b-roll + progress
- `tools/hf_template/` - HyperFrames project template (pins `hyperframes@0.9.69`)
- `config.json` - shared defaults; `config.local.json` - personal overrides (git-ignored)
- `assets/` - fonts (OFL), icons (simple-icons, CC0), sfx (Pixabay), shaders (MIT), user folders: logo/, music/,
  intro/, outro/
