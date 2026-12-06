# Changelog

What changed, newest first. Every change that is pushed gets a line here (see "Changelog" in [AGENTS.md](AGENTS.md)).
Sections per day: **Added**, **Changed**, **Fixed**, **Removed**.

## 2026-12-07

### Added
- Studio **Next** button on every step. Next on the Video step joins the clips and transcribes them by itself (no
  agent needed). The agent gets `transcribed` or `job_failed` events.
- Studio Video step: **Add Clips** and **Next** buttons once a clip is in.
- Studio **Projects** menu (the Project pop-up in the sidebar; a folder button on phones): switch project,
  **New Project…**, **Clear This Project…**, **Delete This Project…**.
- **Clear** asks what to keep (finished videos, transcript and cuts). Removed files go to the Recycle Bin.
- **Delete** opens the New Project screen (name first, then clips). `studio` with no project name opens it too.
- Studio **Stop / Continue** (with a confirmation): stops the jobs for a project and pauses the agent. While a
  project is stopped, heavy commands on it exit with `STOPPED`. Agents resume with `studio <name> --resume`.
- Split: pick the number of parts, see the exact lengths, then press **Apply** (or **Cancel**).
- `CHANGELOG.md` (this file).

### Changed
- Changing the number of parts moves the old part edits to `work/<project>/old_parts/` instead of deleting them.
  Clicks are applied one at a time.
- README: the "Edit your first video" walkthrough follows the current Studio (New Project screen, Next buttons,
  Stop, Projects menu).
- README: a screenshot of the New Project screen (`docs/images/studio-new-project.jpg`).
- README: new Words & Cuts and Preview screenshots in the current Studio design.

### Fixed
- Transcript checkboxes are proper squares, centred on each line and visible when unticked.
- Compare panel: long titles in wide kit fonts fit their column.
- The Studio no longer creates empty `output/<project>` folders.

### Removed
- The toolbar "your turn" button (the Next button on each step does the same).

## 2026-12-06

### Added
- Watch the edit inside the Studio: a draft render of every part replaces the separate preview app.
- Person matte on the GPU: background blur, dim and replace are about 8x faster.

### Changed
- Studio redesigned as a desktop app: Mac-style window, neutral colours, drag-and-drop clips, collapsible sidebar.

Older history: `git log`.
