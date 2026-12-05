---
name: edit-video
description: Edit the user's videos from raw/<project>/ - merge shots, fix the transcript, cut silences/fillers/bad takes, then a full HyperFrames motion edit decided from the transcript (split screens, picture-in-picture, background swap, logos of what is mentioned, motion-graphics explainers, animated captions). Use whenever the user asks to edit, cut, caption, reformat or make reels/shorts, or drops new videos in raw/.
---

# Edit video

Open the browser Studio first (`studio <name>`, see "The Studio" in AGENTS.md), keep it updated with
`studio <name> --say "..."` and read the user's clicks with `studio <name> --events` / `--wait`.
Follow the **Workflow** section of `AGENTS.md` in the repository root, step by step (0 Project, 1 Inspect,
2 Transcribe + fix, 3 Cut, 3b over 3 min after cuts: ask "split into parts or keep full length?" (`split <name>`, then edit every part),
4 Ask the mode and style (`pick-style <name> --wait`: browser picker; the user picks "Edit my video" or
"Animated film", a style and, for edits, colour / light / background / voice: see "Look & sound"), 5 Design fx.json, 6 Build + look + a draft preview in the Studio, wait for the user's OK,
7 Render + verify). For `"mode": "film"` follow "Animated film mode" in AGENTS.md instead of steps 5-7
(`film-prep`, write the film, `film-render --stills`, `film-render`, the user's OK, `--final`). Read `LOCAL.md` first if it
exists (the user's personal preferences).

Quality bar: every video must look like a premium, professionally edited reel. Decide every effect from what is
said, prefer motion graphics over stock footage, never ship overlaps, and always look at snapshots before
rendering.
