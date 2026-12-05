# Security and privacy

AI Video Editor is built to keep your videos and keys on your own computer.

## What stays local
- **Your videos never leave your PC.** Transcription (Whisper), cutting, colour grading, background cut-outs,
  voice cleanup and rendering all run locally. Nothing is uploaded.
- **The only internet traffic:**
  - setup downloads, all from official sources (winget, python.org, nodejs.org, PyPI, npm, Hugging Face, GitHub);
  - the pinned HyperFrames engine (`npx hyperframes@0.9.69`) and GSAP from jsDelivr (checked with an integrity hash);
  - stock footage searches with your own Pixabay/Pexels key: only the search words are sent;
  - official logos of brands you mention;
  - Lemo-Opuscar demo films, streamed from GitHub only when you press play in the style picker.

## Built-in protections
- **Local web pages only.** The style picker (`127.0.0.1:3003`), the preview (`127.0.0.1:3002`) and the film
  renderer listen on `127.0.0.1` only, so other devices on your network cannot reach them.
- **The picker accepts requests only from itself.** It rejects:
  - other websites (Origin check);
  - DNS-rebinding tricks (Host check);
  - form posts (JSON only).

  It also sends a strict Content-Security-Policy, escapes every text it shows, and only serves files from its
  own preview folders.
- **Safe project names.** Project names are checked (letters, numbers, `-`, `_`), so no command can reach
  outside `raw/`, `work/` or `output/`.
- **Stock downloads are restricted.** They are HTTPS only, from the providers' own domains, size-capped, and
  written to a temporary file first.
- **No shell commands built from text.** Every external program runs with an argument list, never through a
  shell.
- **Your originals in `raw/` are never changed or deleted.** `clean` only removes the working folder
  (and, with `--all`, the finished files).

## Your secrets
- API keys live in `.env`; personal settings live in `config.local.json` and `LOCAL.md`. All three are
  git-ignored and never pushed.
- Agents are told never to print or commit keys (see `AGENTS.md`).
- Do not paste keys into chat with your agent. Put them in `.env` yourself.

## Reporting a problem
Open a GitHub issue without any secrets in it, or contact the maintainer privately for anything sensitive.
