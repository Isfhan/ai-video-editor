# AI Video Editor

Turn raw talking-head clips into a **premium, motion-graphics reel** by chatting with your AI coding agent
(Claude Code, OpenAI Codex, OpenCode, Cursor, Gemini CLI, ...). Everything runs **locally** on your computer,
and nothing is uploaded.

![The same graphic in all 10 edit styles](docs/images/styles.jpg)

```
 you:   put clips in raw/my-video/   ->   "edit my-video"
 agent: merge -> transcribe -> fix transcript -> cut -> design graphics -> snapshots -> preview -> render
 you:   follow every step in the browser Studio, change words, cuts and style with a click, approve
        -> output/my-video/my-video_final.mp4  (+ .srt subtitles)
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

## Edit your first video (5 minutes of your time)
You only talk to your AI agent, and you follow along in the **Studio**, a page in your browser
(`127.0.0.1:3003`). The agent runs every command for you.

1. **Open the Studio.** Say: *"open the studio"*. With no project open it shows the **New Project** screen.
2. **Make a project.** Type a name first (*my-first-video*) and press **Create**. Then drag your video clips
   onto the window or press **Choose Files…**. Several clips are joined in name order. (In chat:
   *"new project my-first-video"*, then copy the clips into `raw\my-first-video\`.)

   ![New Project: name it first, then drag in your clips](docs/images/studio-new-project.jpg)

3. **Press Next.** Every step has a **Next** button at the bottom. On the Video step it joins your clips and
   transcribes the speech by itself (a few minutes), then the agent fixes the transcript. You can still
   **Add Clips** before that. The five steps:

   | step | what you do |
   |---|---|
   | **1 Video** | watch your joined clips, add more, press **Next** |
   | **2 Words & Cuts** | fix any wrong word (they become your subtitles); every line is ticked, untick a line to cut it, then **Save Changes**. Over 3 minutes? Pick a number of parts for Reels/Shorts (or **Full length**) and press **Apply** |
   | **3 Style** | choose **Edit my video** or **Animated film**, a style, then colour, light, background and voice, each previewed on your own video |
   | **4 Preview** | watch the snapshots and the preview video, write what should change (**Send to Agent**), or press **Make Final Video** |
   | **5 Export** | play and download it |

   ![Words & cuts: fix the words and choose what stays](docs/images/studio-cuts.jpg)

4. **Change anything** in plain words, in the Studio or in chat (*"bigger subtitles"*, *"no graphic at 0:20"*,
   *"warmer colours"*). Nothing is rendered before you approve.

   ![Preview & changes: snapshots, change requests and the approve button](docs/images/studio-preview.jpg)

5. **Get your video** in `output\my-first-video\` (+ an `.srt` subtitle file).
   Say *"clean my-first-video"* to delete the big working files.

Not sure in step 3? Keep the first options: they always look good.

**Also in the Studio:**
- **Stop** (toolbar) pauses the agent after you confirm: any render or transcription for the project ends and
  nothing new starts until you press **Continue** (or send a change request).
- **Projects** (the Project pop-up at the top of the sidebar; the folder button on phones): switch to another
  project, **New Project…**, **Clear This Project…** (start the edit again; you choose whether finished videos
  and the transcript stay; your clips always stay) or **Delete This Project…** (the project and its clips).
  Everything removed goes to the Recycle Bin, so a mistake can be undone.
- Long videos split into parts keep earlier work: if you change the number of parts, the old part edits are
  moved to `work\<project>\old_parts\`, never deleted.

### What it does to your footage and sound (Edit my video)
- **Colour grade:** natural (default), warm, cool / tech, cinematic, bright & airy, moody, vivid.
- **DSLR light:** a soft lens fall-off, brighter face tones and smoother skin, like a big-sensor camera.
- **Background:** keep it, blur it like a DSLR (bokeh), dim it (spotlight) or replace it (grey studio, a colour,
  your own picture). Needs a cut-out of every frame: about 1.5 s per second of video with an NVIDIA
  graphics card, 7-15 s on a PC without one.
- **Studio voice (always on, also for animated films):** removes fan / AC / traffic noise and hiss between
  words, cuts the boxy room sound, adds presence and air, de-esses, compresses and sets the loudness to -14 LUFS
  (the level of Reels, TikTok and YouTube). Listen to before/after in step 3, or ask for `voice <project>`.

## Which AI agents can use it?
Any agent that can **run commands** in a terminal and **read files** can make a full edit: all the tools are plain
command-line programs and the whole playbook is in one text file, [AGENTS.md](AGENTS.md). Agents that can also
**look at images** check their own snapshots, which gives cleaner edits.

| agent | reads the playbook | looks at snapshots | notes |
|---|---|---|---|
| Claude Code | `CLAUDE.md` -> `AGENTS.md` + the `edit-video` skill | yes | best tested |
| OpenAI Codex CLI | `AGENTS.md` | yes | |
| Gemini CLI | `GEMINI.md` -> `AGENTS.md` | yes | |
| Cursor (agent mode) | `AGENTS.md` | yes | |
| OpenCode | `AGENTS.md` | depends on the model | |
| GitHub Copilot (VS Code agent mode) | `AGENTS.md` | yes | |
| Aider and others | say *"read AGENTS.md first"* | depends | works if it can run shell commands |

Tips: say *"read AGENTS.md and edit my-first-video"* if your agent does not pick it up by itself. **Animated
films** are written as code scene by scene, so they need a strong coding model; the motion edits work with any
good model.

## How the repo is organised

| Path | What it is |
|---|---|
| `AGENTS.md` | **The editing playbook.** Every agent reads it (`CLAUDE.md` / `GEMINI.md` just import it). |
| `SETUP.md`, `setup.ps1` | Installation for people and for agents. |
| `SECURITY.md` | What stays on your PC and how the tool protects you. |
| `CHANGELOG.md` | What changed, newest first. |
| `tools/ve.py` | Main command-line tool: projects, transcribe, fix, cut, render, doctor. |
| `tools/hyper.py` | Motion edit engine: layouts, themes, captions, overlays, overlap check, preview, render. |
| `tools/mg.py` | Animated explainer templates (flow, timeline, bars, code editor, phone, ...). |
| `tools/stock.py` | Optional stock footage from Pixabay / Pexels. |
| `tools/look.py` | Colour grades, DSLR light, background blur / swap, studio voice. |
| `tools/lemokit.py`, `assets/kits/` | Lemo-Opuscar looks as full edit kits (the whole video in that look). |
| `tools/parts.py` | Splits long videos into parts for Reels / Shorts. |
| `tools/studio.py`, `tools/stylepicker.py` | The browser Studio and its style picker (one local page server). |
| `tools/film.py` | Animated-film mode. |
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
| `kits` | List the Lemo-Opuscar edit kits (`--check` validates them); use one with `"theme": "lemo:<look>"` |
| `split <name>` | Over 3 min after cuts? Split into Reels/Shorts parts at sentence ends (`--parts 3`, `--parts 1` = keep full) |
| `hyper <name> --snap-only` | Build the edit and take snapshots (no render) |
| `preview <name>` | Live browser preview at `127.0.0.1:3002` |
| `hyper <name>` | Final render to `output/<name>/` |
| `studio [<name>]` | The Studio at `127.0.0.1:3003`: every step in the browser; no name = the New Project screen (agents: `--say`, `--wait`, `--events`, `--resume`) |
| `pick-style <name>` | Browser picker at `127.0.0.1:3003`: mode (edit / animated film), style (10 kits + 99 film looks), colour / light / background / voice |
| `looks <name>` | Preview every colour grade, light and background on a frame of your video |
| `voice <name>` | Before/after sample of the studio voice cleanup |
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
