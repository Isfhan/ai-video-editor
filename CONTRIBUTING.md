# Contributing

Thanks for helping! The project is a set of Python CLI tools driven by an AI coding agent (see `AGENTS.md`).

- **Setup:** follow `SETUP.md` (`setup.ps1` on Windows).
- **Before a pull request:** run `ve.py gallery` and one real edit with `hyper <name> --snap-only`. Lint must show
  0 errors and the overlap validator must print no `OVERLAP` lines. Look at the snapshots.
- **New motion-graphics template:** add it to `tools/mg.py` (`KINDS`, CSS, `natural_height`/`NAT_W`, `build`),
  add a sample to `GALLERY` in `tools/hyper.py`, and document it in the table in `AGENTS.md`.
- **New theme / caption style:** `THEMES` and `caption_css` in `tools/hyper.py`.
- **Never commit** videos, `.env`, `config.local.json`, `LOCAL.md` or `work/` (all git-ignored).
- **Bundled assets** must be openly licensed; list them in `THIRD_PARTY_NOTICES.md`.
- Keep `AGENTS.md` as the single source of instructions; `CLAUDE.md` and `GEMINI.md` only import it.
