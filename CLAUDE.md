# CLAUDE.md

All project instructions are in AGENTS.md (shared by every coding agent):

@AGENTS.md

Personal, git-ignored notes (if present):

@LOCAL.md

## Claude Code specifics
- The `edit-video` skill (`.claude/skills/edit-video/SKILL.md`) triggers the AGENTS.md workflow for any editing request.
- The HyperFrames agent skills (`/hyperframes`, `/hyperframes-registry`, `/media-use`, ...) can be installed with
  `npx hyperframes skills update`; use them as design references.
- Run long steps (transcribe, cutouts, renders) with `run_in_background` and read the snapshot JPGs with the Read tool.
