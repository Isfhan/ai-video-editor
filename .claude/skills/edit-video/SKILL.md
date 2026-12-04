---
name: edit-video
description: Edit the user's videos from raw/<project>/ - merge shots, fix the transcript, cut silences/fillers/bad takes, then a full HyperFrames motion edit decided from the transcript (split screens, picture-in-picture, background swap, logos of what is mentioned, motion-graphics explainers, animated captions). Use whenever the user asks to edit, cut, caption, reformat or make reels/shorts, or drops new videos in raw/.
---

# Edit video

Follow the **Workflow** section of `AGENTS.md` in the repository root, step by step (0 Project, 1 Inspect,
2 Transcribe + fix, 3 Cut, 4 Ask the style (`pick-style <name> --wait`: browser picker, user clicks a style), 5 Design fx.json, 6 Build + look +
browser preview, wait for the user's OK, 7 Render + verify). Read `LOCAL.md` first if it
exists (the user's personal preferences).

Quality bar: every video must look like a premium, professionally edited reel. Decide every effect from what is
said, prefer motion graphics over stock footage, never ship overlaps, and always look at snapshots before
rendering.
