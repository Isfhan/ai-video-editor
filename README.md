# AI Video Editor

An open-source, **agent-driven video editor**. Drop your raw shots in a folder, ask your AI coding agent
(Claude Code, OpenAI Codex, OpenCode, Cursor, Gemini CLI, ...) to edit them, and get a premium, motion-graphics
reel. Everything runs **locally** on your computer, and nothing is uploaded.

The agent works like a senior editor. It transcribes the speech, fixes the transcript, cuts silences, fillers
and bad takes, then designs the edit from what is said: split screens, picture-in-picture, background swaps,
official logos of the tools mentioned, animated explainer graphics, word-by-word captions and sound design. It
checks every layout for overlaps and shows you a browser preview before rendering.

Built on [HyperFrames](https://hyperframes.heygen.com) (HTML to video), FFmpeg and Whisper. Works great for
Urdu, Hindi and English, and any language Whisper supports.

## Features
- **Multi-shot projects:** put many clips in `raw/<project>/` and they are merged automatically.
- **Transcription + correction:** Whisper large-v3 on the GPU, then the agent fixes errors line by line.
- **Smart cuts:** silences, filler words, repeated takes.
- **Layouts:** split screen, reversed split, picture-in-picture (box or circle), framed card, full-screen
  cutaway, background swap (speaker cut out, big words behind them).
- **16 motion-graphics templates:** flow, timeline, bar chart, percentage ring, do/don't, CV mockup, typing
  email, code editor, search, phone app, list, compare, stat, logo, kinetic text, quote (`ve.py gallery`).
- **Themes:** Mono Pro (default), Midnight, Sunset and Emerald (animated shader backgrounds), Classic.
- **Captions:** Editorial Emphasis (default), pill, karaoke, box, neon, pop. Urdu/Arabic-script aware.
- **Safe zones:** text stays clear of the TikTok/Reels/Shorts UI; an overlap validator checks every frame.
- **Logos, stickers, name cards, hook titles, zooms, flash transitions, sound effects.**
- **Browser preview** before rendering, then GPU (NVENC) rendering.

## Quick start (Windows)
```powershell
git clone https://github.com/Isfhan/ai-video-editor.git
cd ai-video-editor
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```
Then open your AI coding agent in the folder and say: **"new project my-first-video"**. Put your clips in
`raw\my-first-video\` and ask it to edit them. Full guide: [SETUP.md](SETUP.md).

## Works with any coding agent
All instructions live in **[AGENTS.md](AGENTS.md)** (the open standard read by Codex, OpenCode, Cursor and
others). `CLAUDE.md` and `GEMINI.md` simply import it, and Claude Code also gets an `edit-video` skill. The tools
are plain command-line programs, so any agent that can run shell commands can drive them. An agent that can
view images reviews the snapshots itself.

## Personal settings (not committed)
- `config.local.json`: overrides `config.json` (language, name spelling fixes, theme...). See
  `config.local.example.json`.
- `LOCAL.md`: private notes for your agent (your name, content style, hardware).
- `.env`: API keys (Pixabay for optional stock footage). See `.env.example`.

## Commands
`.venv\Scripts\python.exe tools\ve.py <command>`: `list`, `new`, `prepare`, `transcribe`, `fix`, `plan`, `cut`,
`hyper --snap-only`, `preview`, `hyper` (render), `gallery`, `clean`, `doctor`. See [AGENTS.md](AGENTS.md).

## Requirements
Windows 10/11 (macOS/Linux untested), about 8 GB free disk space, internet for the first setup. Best: an NVIDIA
GPU with driver 610+ (it also works on CPU, just slower). `setup.ps1` installs FFmpeg, Python 3.12, Node.js,
the Python packages, HyperFrames and the Whisper model.

## License
Apache-2.0, see [LICENSE](LICENSE). Bundled fonts, icons, sounds and shader library keep their own licenses:
see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Contributions welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
