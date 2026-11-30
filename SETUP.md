# Install AI Video Editor on a computer

## In simple words

This folder is the video editor. To use it on a Windows PC you need three things:

1. **The editor's files.** Download them from GitHub (or copy the folder).
2. **Some free programs it uses.** The setup script installs them for you:
   - **FFmpeg** cuts and joins video and cleans the sound.
   - **Python** runs the editor's tools.
   - **Node.js** runs HyperFrames, which draws the animations, captions and graphics.
   - **Whisper** listens to the video and writes down what is said, in Urdu, Hindi, English or other languages.
3. **An AI coding agent** such as Claude Code, Codex, OpenCode or Cursor. You talk to it, and it does the editing.

Nothing is uploaded anywhere. Everything runs on your own computer, and everything is free.

### Steps (about 15-30 minutes, mostly waiting for downloads)

1. **Get the files.**
   ```
   git clone https://github.com/Isfhan/ai-video-editor.git
   ```
   Then open the `ai-video-editor` folder (or copy the folder from another PC).
2. **Run the setup.** In the folder, click the address bar, type `powershell`, press Enter, then paste:
   ```
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```
   It installs everything that is missing and finishes with a health check. If it asks for permission, click Yes.
   - If it stops and says *"restart PowerShell"*, close the window, open it again, and run the same command. It continues where it left off.
3. **Stock footage key (optional).** If you want real stock clips, get a free key from https://pixabay.com/api/docs/ (log in; the key is shown on that page). Open the file `.env` in Notepad (setup creates it) and paste the key after `PIXABAY_API_KEY=`.
4. **Your personal settings (optional).**
   - Copy `config.local.example.json` to `config.local.json` to set your language and name spelling fixes.
   - Write notes for your agent in `LOCAL.md`: your name, the kind of videos you make.
   - Both files stay private and are never uploaded to GitHub.
5. **Open your AI coding agent in the folder** and say: *"new project my-first-video"*. Then put your video clips in `raw\my-first-video\` and ask the agent to edit them.

### What you need on the computer
- Windows 10 or 11 with internet (for the first setup only).
- About 8 GB of free disk space: around 3 GB for the speech model, plus room for your videos.
- **Best:** an NVIDIA graphics card with driver **610 or newer**, for fast transcription and rendering. Without one it still works, just slower (it uses the CPU).

### Things that are NOT in the download, on purpose
- **Videos** (`raw`, `output`, `work`). Each person adds their own.
- **Keys and personal settings** (`.env`, `config.local.json`, `LOCAL.md`). They are private.
- **The `.venv` folder.** The setup builds it, because it only works on the PC where it was made.

---

## Steps for an AI agent (Claude Code, Codex, OpenCode, Cursor, ...)

You are setting up AI Video Editor in the current folder on Windows. Follow these steps in order and stop to report any failure.

1. **Confirm the location.** The current folder must contain `setup.ps1`, `requirements.txt`, `tools\ve.py`, `tools\hyper.py` and `AGENTS.md`.
2. **Run the installer** (10-minute timeout; run it in the background if possible, because of the 3 GB model download):
   `powershell -ExecutionPolicy Bypass -File .\setup.ps1`
   - Use `-SkipModel` to skip the Whisper model download; it then downloads on the first transcription.
   - Use `-SkipSkills` to skip the HyperFrames agent skills.
   - If a newly installed program is not found, PATH was not refreshed. Ask the user to restart the terminal or the agent, then run the script again. It is idempotent: it only installs what is missing.
3. **Verify** with `.venv\Scripts\python.exe tools\ve.py doctor`. Expected:
   - ffmpeg and ffprobe paths are found
   - `faster-whisper: 1.2.1`
   - `CUDA devices: 1` on an NVIDIA PC (0 is fine on a CPU-only PC)
   - all 6 fonts are listed
   - `nvenc : yes` needs NVIDIA driver 610 or newer; otherwise CPU encoding is used automatically
4. **Smoke test** (optional, about 2 minutes): `.venv\Scripts\python.exe tools\ve.py gallery` builds the template gallery and must print `lint: 0 errors`.
5. **Secrets:** the user puts `PIXABAY_API_KEY=...` in `.env`. Never print or commit it (it is git-ignored).
6. **Personal settings (optional):** offer to create `config.local.json` (from `config.local.example.json`) and `LOCAL.md` with the user's language, name spellings and preferences. Both are git-ignored.
7. **Hand over:** tell the user setup is done. Then follow `AGENTS.md` for all editing (projects in `raw\<name>\`, fix the transcript first, preview before rendering).

### What gets installed (all official sources)
| Component | Source | Why |
|---|---|---|
| FFmpeg 9.x | winget `Gyan.FFmpeg` | cutting, audio cleanup, encoding |
| Python 3.12 | winget `Python.Python.3.12` (python.org) | runs `tools\*.py` |
| Node.js LTS (22.19+) | winget `OpenJS.NodeJS.LTS` (nodejs.org) | runs HyperFrames via `npx` |
| faster-whisper 1.2.1 + NVIDIA cuBLAS/cuDNN | PyPI (`requirements.txt`) | speech-to-text on GPU or CPU |
| HyperFrames 0.9.69 (pinned) | npm, run with `npx` | HTML to MP4 rendering, preview, logos, background removal |
| HyperFrames agent skills | `npx hyperframes skills update` | design guidance, linked into supported agents' skill folders |
| Whisper large-v3 model | Hugging Face (Systran), auto-download | speech recognition |

Already included in the repository: fonts (SIL OFL), simple-icons (CC0), sound effects (Pixabay licence), mesh-gradient shader (MIT). See `THIRD_PARTY_NOTICES.md`.
