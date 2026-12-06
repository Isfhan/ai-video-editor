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
- Ask which edit style the user wants for every video (step 4) and show them the style board first.
- Always build and look at snapshots (`--snap-only`) before rendering. Then **always give the user a playable
  preview in the Studio (a draft render, step 6), point them to it and wait for their OK before the final render** -
  every video, every part, every re-render. The overlap validator must be clean (no `OVERLAP` lines) and lint must show 0 errors.
- Everything runs locally. Do not upload videos anywhere. Stock b-roll needs `PIXABAY_API_KEY` in `.env` -
  never print or commit it.
- Do not install other third-party video plugins or agent skills without asking the user.
- **Changelog:** every change to the repository (code, docs, styles, config) gets a short line in `CHANGELOG.md`
  under today's date (`### Added` / `### Changed` / `### Fixed` / `### Removed`, newest day first), in the same commit.
  Plain words, what the user notices. Edits of a user's video (work/, output/) are not logged.

## How to run the tools
From the repository root:
- Windows: `.venv\Scripts\python.exe tools\ve.py <command> ...`
- macOS/Linux (untested): `.venv/bin/python tools/ve.py <command> ...` (FFmpeg and Node.js 22.19+ on PATH)

The video argument is a project name (`raw/<name>/`), or a file path. Long steps (transcription, cutouts,
renders) take minutes: run them in the background and poll `progress <name>` if your agent supports that.

## Workflow

### The Studio: the user follows every step in the browser
At the start of every edit run `studio <name>` (opens `127.0.0.1:3003`) and give the user the link. It shows the
steps (Video, Words & Cuts, Style, Preview, Export) and lets the user act with clicks:
- `studio <name> --say "Transcribing your video (about 2 min) ..."` at every step, in plain words: it is shown on top
  of the page.
- The user can fix transcript lines and Keep/Cut lines (saved directly into `transcript.json` / `edl.json`), pick
  the mode, style and look (the picker is step 3 of the studio), write change requests and approve the render.
  They can also drag video files onto the Studio window: they are copied into `raw/<name>/` as new clips.
- Read their actions with `studio <name> --events` (no waiting) or `studio <name> --wait` (blocks until the next
  one; run it in the background if you can). Events: `transcript_edited`, `cut_edited`, `split_chosen`, `style_chosen`, `feedback`
  (`data.text` = the change to make), `approve_render` (= the user's OK for the final render),
  `clips_added` (`data.file` = a new clip in `raw/<name>/`: run `prepare <name>` again and redo the steps after it),
  `start_edit` (the user clicked **Next** on the Video step: the Studio itself joins the clips and transcribes in the
  background, so do not start a second transcription), then `transcribed` (inspect the video and read and fix the
  transcript, step 1-2) or `job_failed` (`data.error`, log in `work/<name>/studio_job.log`: fix it and run the steps
  yourself). Clips added to a new project before `start_edit` only wait for that click.
- **Stop:** the toolbar's Stop button logs `stop`: end any running job for the project (render, draft, transcription),
  start nothing new and keep only the `--wait` watcher. Go on after `resume` (Continue), a `feedback` or an `approve_render`.
  If the user tells you in chat to go on, run `studio <name> --resume` first so the page shows it. While stopped,
  heavy commands on the project (hyper, transcribe, render, film-prep, film-render, matte, ...) exit with `STOPPED`.
- **Projects menu** (top of the sidebar; the folder button in the toolbar on phones): the user can switch project, create one (**New Project**, makes `raw/<name>/`)
  or clear one. `project_opened` (`data.project`, `data.new`) = the Studio now shows that project: watch it instead
  (`studio <data.project> --wait`) and start its workflow when its clips arrive. **Clear** asks the user what to keep
  (finished videos, transcript + cuts; kept by default; the clips always stay) and always removes the edit (fx.json, style,
  parts, snapshots, previews); removed videos and clips go to the Recycle Bin. `project_cleared` (`data.kept`) = stop
  any job for it; it starts again from step 2 (transcript kept) or step 0 when the user asks. Never clear on your own.
  **Delete This Project** (same menu) sends the project and its clips to the Recycle Bin: `project_deleted`, and the
  Studio shows the **New Project** screen (name
  first, then clips); the next `project_opened` in the same event log names the project the user made or opened.
- `studio` with no name opens the New Project screen; `studio --wait` (no name) returns once the user creates or
  opens a project there, then follow it with `studio <name> --wait`.
- Before designing (step 5) and before rendering, check `--events`, so their edits are never missed. Chat works
  too: everything the user says in chat counts the same.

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

### 3b. Long video? Offer to split it (every video over 3 min after the cuts)
Reels, Shorts and TikTok take up to 3 minutes. Run `split <name>`: it prints the length after the cuts and, when it is
over 3:00 (`config.json` split.max_part_seconds), the suggested parts (parts = length / 3 min rounded up, cut at the end of
a sentence, about equal; 7:05 -> 3 parts of ~2:22). **Ask the user: "split into N parts, or keep the full length?"**
The Studio shows the same question in step 2 (event `split_chosen`, `data.parts`); chat works too.
- Yes: `split <name> --parts N` (the user may pick another N). Each part becomes a project `<name>-part1`, `-part2`, ...
  in `work/` sharing the same video, transcript and the main project's style choice. Then do steps 5-7 (or film mode)
  **for every part** with the part name (`hyper <name>-part1 --snap-only`, ...): its own fx.json and its own hook so
  it works alone; "Part 1/3" is added on top of the hook automatically (`"partTag": false` turns it off). Finished
  parts: `output/<name>/<name>_part1.mp4`, `_part2.mp4`, ... (film: `<name>_film_part1.mp4`). One `approve_render`
  approves all parts; feedback for one part starts with `[Part 2]`.
- No: `split <name> --parts 1` and continue with the full video.
- A transcript or cut change in the Studio re-splits automatically (same number of parts); after a cut in chat run
  `split <name> --parts N` again.
- A different number of parts moves every boundary: the old part folders (fx.json, snapshots, previews) are moved to
  `work/<name>/old_parts/<time>-<N>parts/`, never deleted. Design the new parts again (an old fx.json can be a starting point).

### 4. Choose the mode and the style (ask the user, every video)
Unless the user already said, **ask what to make and in which style before designing anything**, in the browser
style picker. The page first asks for one of two **modes**:
- **Edit my video** (`"mode": "edit"`): the footage stays; steps 5-7 below (any kit or film look).
- **Animated film** (`"mode": "film"`): only the voice and subtitles are kept and the whole video is re-told as an
  animated film in a Lemo-Opuscar look: see "Animated film mode" below. Only film looks can be picked here.
Then the style:
- `pick-style <name> --wait` starts a local page (127.0.0.1:3003) and opens it in the browser. It shows the 10
  motion-edit kits (preview images in `assets/style-previews/`, shipped with the repo, never rebuilt per video)
  and the 99 Lemo-Opuscar film looks (poster + demo film streamed from their GitHub release when played). The
  user clicks **Use this style**; the choice is saved to `work/<name>/style_choice.json` and printed, and the
  command returns. Give the user the link and tell them to pick there (run it in the background if your agent
  can; otherwise run it without `--wait` and read the choice later with `pick-style <name> --result`). The user
  may also just tell you a style name in chat. Stop the page with `pick-style --stop`.
- In mode edit the page then shows **step 3: colour grade, light, background and voice**, all previewed on the
  user's own video (built by the page itself with `looks` + `voice`). The choice is saved as `"look"` and `"voice"`
  in `style_choice.json`; `hyper` uses it automatically unless fx.json sets its own `"look"` / `"voice"` (see
  "Look & sound" below).
- Mode edit: `"source": "kit"` -> set fx.json `"theme"` to that style; `"source": "lemo-opuscar"` -> a film-look
  edit: see "Film-look edits" in the Style library section below. Mode film -> "Animated film mode".
- `styles <name>` renders the same 16 s demo (hook, split + flow, picture-in-picture + list, stat) in every style
  using a clip of their own video (`--at <second>` picks the clip, `--only paper,brutal` limits the styles), and
  writes `output/_styles/style-board.jpg` (plus one JPG per style). Look at it yourself, then point the user to it.
- The styles (fx.json `"theme"`):

| style | look | good for |
|---|---|---|
| `paper` | notebook / grid paper, torn edges, tape, sticky notes, marker handwriting (default) | explainers, tips, storytelling |
| `comic` | comic book: halftone dots, action-line bursts, speech bubbles, narration-box captions | stories, fun tips, reactions |
| `neon` | glowing pink/cyan neon tubes on a dark brick wall, panels flicker on | night vibe, motivation, hype |
| `retro` | 70s groovy: cream paper, rainbow arcs, chunky Shrikhand titles, bouncy entrances | lifestyle, nostalgia, warm talks |
| `blueprint` | engineering drawing: white grid on blue, mono labels, outlined numbers, plotted in | how things work, systems, plans |
| `hero` | superhero movie: red & gold metal, shiny 3D titles, energy sparks, smash-in with camera shake + bass hit | motivation, big wins, success stories |
| `pixel` | 8-bit video-game UI: RPG dialogue boxes, stepped pixel shadows, HP-bar charts | gaming, coding, fun challenges |
| `brutal` | Bold Pop: bright flat colours, thick black outlines, hard shadows, caps captions | energetic tips, lists, hooks |
| `terminal` | green monospace on black, scanlines, `> prompt` titles, inverted highlights | coding, tech, developer careers |
| `chalk` | classroom slate, chalk handwriting, hand-drawn boxes, wooden frame | teaching, concepts, lessons |

Every style is a kit that brings their own captions and typography, so leave
`captionStyle` unset with them. Their panels: `"theme": "light"` on a panel switches to the kit's alternate
background (grid paper, mint, blue halftone, amber terminal, black slate, ...) for rhythm.

**More looks: the Lemo-Opuscar library** (`vendor/lemo-opuscar/`, see "Style library" below) has 99 film-style
recipes. If the user wants a look that is not one of the 10 (risograph, ukiyo-e, newsreel, watercolor, ...), find
it in `vendor/lemo-opuscar/styles/README.md` and show them its `styles/<slug>/poster.jpg`.

### 5. Design the edit: write `work/<name>/fx.json`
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
**Edit grammar:** a style changes how the video is cut, not just its look (`tools/grammar.py`): jump-cut camera
moves (paper gentle punch-ins, comic tilted punches, retro slow drift, pixel stepped zooms, hero whip-pan punches,
terminal glitch cuts, neon flicker cuts), a signature transition at every switch between speaker and graphic (paper
sheet, comic panel smash, colour bars, retro iris, blueprint grid wipe, chalk eraser, pixel blocks, hero light
streak, glitch, flicker) and how captions arrive. When you change a video's style, also re-think the fx.json plan
for it (e.g. comic: more bg_swap words and callouts; hero: more stats, zooms and big moments; chalk/blueprint:
more flows and diagrams) instead of only swapping `"theme"`.
**VFX:** every style has its own effects layer (`tools/vfx.py`), fired automatically on the hook, when a graphic
arrives, on punchline graphics (stat / ring / logo / card), on flashes and on callouts: paper confetti, comic
POW!/BAM! starbursts, neon flicker, retro film grain + rainbow shockwaves, blueprint scan lines, terminal glitches,
chalk dust, pixel bursts + LEVEL UP!, hero sparks + gold shockwaves + light streaks. fx.json `"vfx"`: `off` / `low` /
`normal` (default) / `high`; `"vfxEvents": [{"at": 12.3, "kind": "burst"}]` adds one at an exact moment (kinds:
burst, ring, sweep, scan, word (+ `"text"`), glitch, flicker). Check effect moments with `--snap`.
Overlays: `hook` (from frame 0), `callouts`, `stickers`, `lowerThirds` (a new speaker), `flashes` (shot or
topic changes), `zooms` (punchlines, full shots only).

Style rules:
- Default look (`config.json`): the **paper** style. Other styles: see the table in step 4.
  Caption looks: `pill`, `karaoke`, `box`, `neon`, `pop` (each kit uses its own). Set them per video with `"theme"`,
  `"captionStyle"`, `"captionColor"` and `"emphasis": [words]` in fx.json, or `--theme` / `--caption-style` /
  `--caption-color`. Use `"theme": "light"` (white) on some panels for rhythm.
- **Paper theme** (`"theme": "paper"`, for "paper / paper-cut / notebook / collage explainer" requests): panels
  become notebook paper (`"theme": "light"` panels become grid paper) that slide in like sheets; split screens get
  torn paper edges; cards are taped and click in; titles are marker handwriting with a red underline; hook and
  callouts are sticky notes; the speaker becomes a polaroid in `pip` and a die-cut sticker in `bg_swap`. It brings
  its own paper-strip captions, so leave `captionStyle` unset. Preview any style with `gallery --theme <style>`.
- Change the visual every ~8-20 s. Graphics or b-roll should cover ~35-50% of the runtime, never wall-to-wall,
  and the same layout should not repeat twice in a row.
- B-roll must match the words; generic stock hurts retention. Use concrete English queries, e.g.
  `"stock:person scrolling phone"`.
- Default platform `reels`: text stays inside y 180-1330 px and clear of the right action rail. Use
  `--platform youtube` for long-form. The planner and validator enforce zones and report moved or dropped items.
- Keep callouts and stickers to ~1 per 15-30 s; never two things in the top band at once.

### 6. Build and look (no render)
`hyper <name> --snap-only` prints the planner report, runs the overlap validator and lint, and snapshots every
layout. **Look at the snapshots and fix anything ugly** (cramped text, covered faces, bad b-roll). Add frames
with `--snap 12.5,40` (edited-timeline seconds).
**Preview in the Studio:** once the snapshots look right, render a draft the user can play inside the Studio:
`hyper <name> --draft --out work/<name>/preview.mp4` (for split videos: every part, `<name>-partN`; a few minutes
each, run them in the background). The Studio's Preview step shows each part's snapshots and its draft video. Tell the
user with `studio <name> --say "Preview ready - tell me what to change or click Make Final Videos"`, then wait for
`feedback` (apply it, rebuild the snapshots and the draft, say so) or `approve_render` before step 7.
Optional: `preview <name>` opens the HyperFrames live preview (`127.0.0.1:3002`, frame-by-frame scrubbing; stop it
with `preview <name> --stop`). The Studio links it while it runs; it is not needed to watch the edit.

### 7. Render and verify
`hyper <name>` writes `output/<name>/<name>_final.mp4` and `.srt` (GPU NVENC encoding when the NVIDIA driver is
610+, otherwise CPU). Then `frames output/<name>/<name>_final.mp4 --count 8` and check loudness (~ -14 LUFS).
Report the path, duration before -> after, and the effects used.

## Look & sound (`tools/look.py`)
Every edit gets a colour grade, DSLR-style light and a studio voice; the background can be blurred or replaced.
- fx.json `"look": {"grade": "natural", "light": true, "background": "none"}` (or the picker's choice):
  grade `natural` (default) | `warm` | `cool` | `cinematic` | `bright` | `moody` | `vivid` | `none`;
  light `true` (soft lens fall-off, lifted face tones, skin smoothing) | `"strong"` | `false`;
  background `none` | `blur` (DSLR bokeh) | `dim` (spotlight) | `studio` | `color:#hex` | `image:<path>`.
  A background needs a person matte of the whole cut video (`tools/matte.py`, cached in
  `work/<name>/base_person_mask.mkv`): about 1.5 s per second of video on an NVIDIA GPU (onnxruntime-gpu from
  `requirements-gpu.txt`), 7-15 s on a CPU. Tell the user how long it takes before choosing one for them;
  `matte <name>` times it on its own.
- fx.json `"voice"`: `studio` (default, `config.json` audio.voice) | `clean` (lighter) | `off`. Studio = adaptive
  denoise + noise gate between words + mud cut + presence/air EQ + de-esser + compressor, then -14 LUFS. It is
  also used for the animated-film voice (`film-prep --voice`). An RNNoise model (`assets/models/*.rnnn`) is used
  first when present.
- Pick from the user's own footage: `looks <name> [--at <sec>]` -> `work/<name>/looks/*.jpg` + `sheet.jpg`;
  `voice <name> [--at <sec>]` -> `looks/voice_before.m4a` / `voice_after.m4a` (same loudness, to compare).
- Changing the look rebuilds the base video (`base.mp4`) automatically. Check a frame in the snapshots: skin must
  look natural, nothing crushed to black. Very noisy recordings: compare `--voice studio` and `clean` by ear.

## Animated film mode (`"mode": "film"`)
The whole video becomes an animated film in the chosen Lemo-Opuscar look; the real voice is the soundtrack and the
subtitles stay (low on screen). Steps 0-3 are the same (project, inspect, transcript fixes, cut). Then:
1. `film-prep <name>` writes `work/<name>/film/`: `voice.m4a` (the cut voice), `words.json` (every word and the
   subtitle lines in EDITED seconds), fonts and a starter page (`index.html` + `film.js`, the library's page
   contract: `window.render(t)`, `window.DUR`, `window.READY`). Default size 1080x1920 (`--size` to change).
2. Read the look's `STYLE.md` and its engine (`styles/<slug>/demo/*.js`). Write a short treatment from the
   transcript: who speaks (give every speaker a character and a subtitle colour), the 10-20 beats of the story
   (the claim, the joke, the numbers, the twist) and a shot for each beat, cutting every 1-3 s on the words.
   Then write `film.js`: import the engine from `/styles/<slug>/demo/...` (served from the library; to change a
   module, copy it next to `film.js`, never edit the library). Characters, places and props are drawn in code;
   lip flaps follow the word timings; titles and big words pop on the words that matter.
3. `film-render <name> --stills 1.5,6,12,...` renders frames + `stills/sheet.jpg`. Look at it and fix what is
   off (blown-out screens, faces, unreadable text) before rendering.
4. `film-render <name>` renders the film and adds the voice (-14 LUFS) -> `work/<name>/film/preview.mp4`.
   Open it for the user and wait for their OK (same rule as every edit). Then `film-render <name> --final` copies
   it to `output/<name>/<name>_film.mp4` with an `.srt`.
Styles that draw characters in code (no image generator): `cel-anime-80s` (anime), `scifi-toon`, `rubber-hose`,
`midcentury-toon`, `stick-explainer`, and every non-character look. Styles marked ✦ (`text-flash-cuts`,
`manga-panels`, `comic-history`) draw their characters with an image generator (Codex CLI,
`python core/image/gen_image.py --check` in the library): without one, keep them to type, geometry and objects,
or suggest `cel-anime-80s`. A 45 s film takes about an hour to write and a minute to render: tell the user.

## Other commands
`render <name> --style engaging` (fast ffmpeg-only edit), `clips <name> --spec highlights.json` (shorts),
`broll "<words>"`, `doctor` (health check), `merge`, `silences`, `looks`, `voice`.

## Style library: Lemo-Opuscar (`vendor/lemo-opuscar/`)
A git submodule (pinned) of [lemomo-ai/lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar): 99 film styles,
each with `styles/<slug>/STYLE.md` (look, palette, type, motion, camera grammar, sound, pitfalls), `poster.jpg`,
`style.json` and a demo film made in code (`DEMO.md`, `demo/`). Index: `styles/README.md`. If the folder is
empty, run `git submodule update --init`.
How to use it while editing:
1. **A new look for a video.** Read the chosen `STYLE.md` and translate its rules into a kit the same way the
   10 styles are built in `tools/hyper.py` (THEMES entry + CSS + caption look), `tools/vfx.py` (RECIPES) and
   `tools/grammar.py` (cuts, transition, caption motion): its palette, type, how things arrive, its camera
   grammar. Write your own code and words; do not paste the recipe text. Build it, show snapshots and the
   preview as usual. Ask the user before keeping it as a permanent 11th+ style in the repo.
2. **Improve our styles.** Close relatives: `blueprint`, `chalkboard`, `whiteboard`, `marker-paper`,
   `sketchnote`, `pixel-rpg`, `neon-tubes`, `pop-art`, `halftone-dossier`, `ascii-crt`, `papercut-red`,
   `caption-news`, `swiss-motion`. Read their motion and camera sections for ideas.
3. **Animated inserts** (intro, a 5-15 s explainer scene): their toolkit (`core/`, canvas/WebGL rendered frame
   by frame) can make a short film clip, which then goes into a `broll` layout. Follow their `AGENTS.md`,
   `DIRECTOR.md`, `TECHNIQUE.md` in a copy under `work/<name>/lemo/`; it needs `npm install` and their Python core
   packages, and takes 30-60 minutes, so ask the user first.
**Film-look edits** (mode edit + a Lemo-Opuscar look): **the whole video is in that look**: panels, titles, captions,
cuts, transitions, effects, a film texture and the speaker's colour come from the look's **edit kit**
`assets/kits/<slug>.json` (`tools/lemokit.py`; the schema is in its docstring). Nothing comes from the 10 kits.
- `hyper` uses the kit automatically when the picker choice is a Lemo-Opuscar look (or set fx.json
  `"theme": "lemo:<slug>"`). `styles <name> --only lemo:<slug>` shows it on the user's video.
- **No kit yet** (the picker says "no edit kit yet"): read the look's `STYLE.md` (colour, type & subtitles, motion,
  camera, transitions) and its poster, then write `assets/kits/<slug>.json` in your own words and values: palette,
  texture, fonts (the bundled ones: Poppins, Inter, PlayfairI, Marker, Hand, Mono, Bangers, Shrikhand, Pixel, Anton,
  TiltNeon), box/caption shapes, `speaker` filter (e.g. `grayscale(1)` for black-and-white film), `overlay`,
  `grammar` (cut, transition, caption motion) and `vfx`. Run `kits --check --only <slug>` (allowed values, fonts, text contrast), then
  `styles <name> --only lemo:<slug>` and look at the board before you design the edit. Ask the user before committing a new kit to the repo.
- Design fx.json for the look (e.g. newsreel: place/date `card`s and `timeline`s; blueprint: `flow`s and diagrams;
  caption-news: big `text` panels and `stat`s). Optional, ask first (several minutes each): 3-6 animated scene clips
  made with the library's toolkit (method 3, sized 1080x960 for `split_reverse`, 1080x1920 for `broll`) for the
  moments that carry the story.
Rules: never change files inside `vendor/lemo-opuscar/` (copy what you need into `work/<name>/`). Their docs are
CC BY-NC 4.0 with extra permission to adapt them for your own films; their code is MIT (credit it in
`THIRD_PARTY_NOTICES.md` if you copy any into `tools/`). Never use their Clawd mascot or third-party logos. Styles
marked ✦ need an image generator: skip them. Updating the pin (`git submodule update --remote vendor/lemo-opuscar`)
is the user's call.

## Repository layout
- `tools/ve.py` - toolkit (probe, frames, transcribe, fix, plan, cut, render, clips, projects, doctor)
- `tools/hyper.py` - HyperFrames engine (layouts, zones, overlap validator, themes, captions, panels, preview,
  gallery, background swap, logos, clean)
- `tools/mg.py` - motion-graphics templates; `tools/vfx.py` - style-matched VFX layer; `tools/grammar.py` - per-style cuts, transitions, caption motion; `tools/stock.py` - stock b-roll + progress
- `tools/stylepicker.py` - browser style picker (`pick-style`, mode + style); `assets/style-previews/` - its kit preview images
- `tools/film.py` - animated-film mode (`film-prep`, `film-render`)
- `tools/lemokit.py` + `assets/kits/` - Lemo-Opuscar looks as full edit kits (`"theme": "lemo:<slug>"`)
- `tools/parts.py` - split long videos into Reels/Shorts parts (`split`)
- `tools/studio.py` - the browser Studio (`studio`; served by the same local server as the picker)
- `tools/look.py` - colour grades, DSLR light, background blur / swap, studio voice (`looks`, `voice`)
- `tools/hf_template/` - HyperFrames project template (pins `hyperframes@0.9.69`)
- `CHANGELOG.md` - what changed, newest first (keep it updated, see Rules)
- `config.json` - shared defaults; `config.local.json` - personal overrides (git-ignored)
- `assets/` - fonts (OFL), icons (simple-icons, CC0), sfx (Pixabay), shaders (MIT), user folders: logo/, music/,
  intro/, outro/
- `vendor/lemo-opuscar/` - Lemo-Opuscar film-style library (git submodule; see "Style library")
