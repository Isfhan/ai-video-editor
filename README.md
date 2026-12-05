# AI Video Editor

Turn raw talking-head clips into a **premium, motion-graphics reel** by chatting with your AI coding agent
(Claude Code, OpenAI Codex, OpenCode, Cursor, Gemini CLI, ...). Everything runs **locally** on your computer,
and nothing is uploaded.

```
 you:   put clips in raw/my-video/   ->   "edit my-video in the paper style"
 agent: merge -> transcribe -> fix transcript -> cut -> design graphics -> snapshots -> preview -> render
 you:   get output/my-video/my-video_final.mp4  (+ .srt subtitles)
```

The agent works like a senior editor. It transcribes the speech, fixes the transcript, cuts silences, fillers
and bad takes, then designs the edit from what is said: split screens, picture-in-picture, background swaps,
official logos of the tools mentioned, animated explainer graphics, word-by-word captions and sound design. It
checks every layout for overlaps and shows you a browser preview before rendering.

Built on [HyperFrames](https://hyperframes.heygen.com) (HTML to video), FFmpeg and Whisper. Works great for
Urdu, Hindi and English, and any language Whisper supports.

## Set up on a new computer

**Easiest: let your AI agent do it.** Clone the repo, open your agent in the folder and paste:

> Read SETUP.md and set up this project on this computer. Follow the "Steps for an AI agent" section and tell
> me when it is done.

**Or by hand (Windows):**
```powershell
git clone --recursive https://github.com/Isfhan/ai-video-editor.git
cd ai-video-editor
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
The script installs FFmpeg, Python 3.12, Node.js, the Python packages, HyperFrames, the Lemo-Opuscar style library and the
Whisper model, then
runs a health check. It is safe to run again. Details and troubleshooting: [SETUP.md](SETUP.md).

## Edit your first video
1. Tell your agent: **"new project my-first-video"**.
2. Put your clips in `raw\my-first-video\` (several shots are merged in order).
3. Tell your agent: **"edit my-first-video"**. It opens the style picker in your browser. Choose what to make:
   - **Edit my video**: your footage with cuts, captions, motion graphics and effects, or
   - **Animated film**: only your voice and subtitles stay, and the whole video is re-told as an animated film
     (80s anime, cartoons, ink wash, newsreel, ... any Lemo-Opuscar look).

   Then watch the previews and click the style you want (or say it up front: *"in the paper style"*,
   *"as an 80s anime film"*).
4. Look at the snapshots it shows you, ask for changes, watch the browser preview, then let it render.
5. When you are happy: *"clean my-first-video"* removes the large working files.

## How the repo is organised

| Path | What it is |
|---|---|
| `AGENTS.md` | **The editing playbook.** Every agent reads it (`CLAUDE.md` / `GEMINI.md` just import it). |
| `SETUP.md`, `setup.ps1` | Installation for people and for agents. |
| `tools/ve.py` | Main command-line tool: projects, transcribe, fix, cut, render, doctor. |
| `tools/hyper.py` | Motion edit engine: layouts, themes, captions, overlays, overlap check, preview, render. |
| `tools/mg.py` | Animated explainer templates (flow, timeline, bars, code editor, phone, ...). |
| `tools/stock.py` | Optional stock footage from Pixabay / Pexels. |
| `tools/hf_template/` | HyperFrames project template (pins the engine version). |
| `config.json` | Shared defaults (theme, captions, audio loudness, encoding). |
| `vendor/lemo-opuscar/` | [Lemo-Opuscar](https://github.com/lemomo-ai/lemo-opuscar) film-style library (git submodule, ~100 style recipes the agent can borrow from). |
| `assets/` | Bundled fonts, icons, sound effects, shaders. Your own logo/music/intro/outro go in the empty folders. |
| `.claude/skills/edit-video/` | Claude Code skill that starts the editing workflow. |
| `raw/` `work/` `output/` | Your clips, temporary working files, finished videos. **Never committed.** |

## Looks
- **10 edit styles** (your agent asks which one before every edit):

  | style | look |
  |---|---|
  | `paper` | notebook / grid paper, torn edges, tape, sticky notes, marker handwriting (default) |
  | `comic` | comic book: halftone dots, action bursts, speech bubbles |
  | `neon` | glowing neon signs on a dark brick wall |
  | `retro` | 70s groovy: rainbow arcs, chunky titles, bouncy |
  | `hero` | superhero movie: red & gold metal, shiny 3D titles, sparks, smash-ins |
  | `pixel` | 8-bit video-game UI, RPG dialogue boxes |
  | `blueprint` | engineering drawing: white grid on blue, technical labels |
  | `brutal` | Bold Pop: bright flat colours, thick black outlines, hard shadows |
  | `terminal` | hacker / coding: green monospace on black, scanlines |
  | `chalk` | chalkboard: slate, chalk handwriting, hand-drawn boxes |

  **See them all on your own footage:** `.venv\Scripts\python.exe tools\ve.py styles <project>` writes
  `output\_styles\style-board.jpg`.
- **Captions:** each style has a matching caption look (paper strip, narration box, neon tube, groovy pill,
  blueprint label, sticker box, console, chalk, pill, karaoke, box, pop). Urdu/Arabic-script aware.
- **Layouts:** split screen, reversed split, picture-in-picture (box or circle), framed card, full-screen
  cutaway, background swap (speaker cut out, big words behind them).
- **16 explainer templates:** flow, timeline, bar chart, percentage ring, do/don't, CV mockup, typing email,
  code editor, search, phone app, list, compare, stat, logo, kinetic text, quote. See them all:
  `.venv\Scripts\python.exe tools\ve.py gallery --theme paper`.
- **Edit grammar per style:** each style cuts differently: its own jump-cut camera moves, transitions and
  caption motion (comic panel smashes, hero whip-pans, retro iris, pixel blocks, ...).
- **VFX per style:** confetti, comic POW! bursts, neon flicker, film grain, scan lines, glitches, chalk dust,
  pixel bursts, hero sparks and shockwaves, timed to the graphics automatically.
- **Also:** official logos, stickers, name cards, hook titles, zooms, flash transitions, sound effects, safe
  zones for the TikTok/Reels/Shorts buttons, GPU (NVENC) rendering.

## Personal settings (private, git-ignored)
- `config.local.json`: overrides `config.json` (language, name spelling fixes, default theme). Start from
  `config.local.example.json`.
- `LOCAL.md`: notes for your agent (your name, language, content style, hardware).
- `.env`: API keys (Pixabay, optional, for stock footage). Start from `.env.example`.

Copy these three files yourself when you move to a new computer; they are never pushed to GitHub.

## Commands
`.venv\Scripts\python.exe tools\ve.py <command>` (your agent runs these for you):

| Command | Does |
|---|---|
| `doctor` | Health check of the installation |
| `list`, `new <name>` | Show projects / create `raw/<name>/` |
| `prepare`, `probe`, `frames` | Merge shots, inspect the video |
| `transcribe`, `fix` | Speech to text, then correct it |
| `plan`, `cut` | Find silences and bad takes, cut them |
| `hyper <name> --snap-only` | Build the edit and take snapshots (no render) |
| `preview <name>` | Live browser preview at `127.0.0.1:3002` |
| `hyper <name>` | Final render to `output/<name>/` |
| `pick-style <name>` | Browser style picker at `127.0.0.1:3003`: mode (edit / animated film), 10 edit kits + 99 Lemo-Opuscar film looks |
| `film-prep`, `film-render <name>` | Animated-film mode: voice + subtitle timings, stills, preview, `--final` |
| `styles [<name>]` | Style board: the same demo in every style, to pick one |
| `gallery [--theme X]` | Snapshot every graphic template |
| `clean <name> [--all]` | Delete the working files of a project |

## Requirements
Windows 10/11 (macOS/Linux untested), about 8 GB free disk space, internet for the first setup. Best: an NVIDIA
GPU with driver 610+ (it also works on CPU, just slower).

## License
Apache-2.0, see [LICENSE](LICENSE). Bundled fonts, icons, sounds and shader library keep their own licenses:
see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The Lemo-Opuscar submodule keeps its own
license (code MIT, style docs CC BY-NC 4.0 with extra rights for your own films; see its `LICENSE`). Contributions welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
