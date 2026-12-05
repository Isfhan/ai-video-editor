# Third-party notices

The project's own code is licensed under Apache-2.0 (see `LICENSE`). The following third-party material is either
**bundled** in this repository under its own license, or **downloaded at setup/run time** (not redistributed here).

## Bundled in this repository

| Asset | Path | License |
|---|---|---|
| Noto Nastaliq Urdu, Noto Naskh Arabic | `assets/fonts/` | SIL Open Font License 1.1 (`OFL-*.txt` next to each font) |
| Poppins | `assets/fonts/` | SIL Open Font License 1.1 |
| Inter | `assets/fonts/` | SIL Open Font License 1.1 |
| Playfair Display | `assets/fonts/` | SIL Open Font License 1.1 |
| Caveat (bold, latin subset) | `assets/fonts/Caveat-Bold.woff2` | SIL Open Font License 1.1 (`OFL-Caveat.txt`) |
| JetBrains Mono | `assets/fonts/JetBrainsMono-*.woff2` | SIL Open Font License 1.1 (`OFL-JetBrainsMono.txt`) |
| Bangers | `assets/fonts/Bangers-Regular.woff2` | SIL Open Font License 1.1 (`OFL-Bangers.txt`) |
| Shrikhand | `assets/fonts/Shrikhand-Regular.woff2` | SIL Open Font License 1.1 (`OFL-Shrikhand.txt`) |
| Pixelify Sans | `assets/fonts/PixelifySans.woff2` | SIL Open Font License 1.1 (`OFL-PixelifySans.txt`) |
| Anton | `assets/fonts/Anton-Regular.woff2` | SIL Open Font License 1.1 (`OFL-Anton.txt`) |
| Tilt Neon | `assets/fonts/TiltNeon-Regular.woff2` | SIL Open Font License 1.1 (`OFL-TiltNeon.txt`) |
| Permanent Marker | `assets/fonts/PermanentMarker-Regular.woff2` | Apache-2.0 (`LICENSE-PermanentMarker.txt`) |
| simple-icons (brand icon paths, exported to JSON) | `assets/icons/simple-icons.json` | CC0 1.0 (`assets/icons/SIMPLE-ICONS-LICENSE.md`). Brand marks remain trademarks of their owners. |
| Sound effects (pop, whoosh, riser, impact, sparkle, click) | `assets/sfx/` | Pixabay Content License (`assets/sfx/CREDITS.md`), sourced via the HyperFrames media skill. Free for commercial use; do not redistribute them as a standalone sound pack. |
| "shaders" library (mesh-gradient backgrounds) | `assets/shaders/shaders.iife.js` | MIT (`assets/shaders/shaders.THIRD-PARTY-LICENSES.txt`) |
| "frontend-design" agent skill by Anthropic (anthropics/skills), design guidance used for the Studio and style picker pages | `.claude/skills/frontend-design/` | Apache-2.0 (`.claude/skills/frontend-design/LICENSE.txt`) |

| RNNoise speech model "somnolent-hogwash" (GregorR/rnnoise-models, speech over recording noise), used by FFmpeg `arnndn` for the studio voice | `assets/models/sh.rnnn` | No license needed: the author states the trained models are not creative work and not subject to copyright (repository README). |

## Git submodule (fetched by `git clone --recursive` or `setup.ps1`, not copied into this repo)

| Component | Path | License |
|---|---|---|
| Lemo-Opuscar film style library (lemomo-ai), pinned commit `439b98a` | `vendor/lemo-opuscar/` | Code MIT; Markdown docs and style recipes CC BY-NC 4.0 plus the authors' extra permission to use and adapt them for your own films (including commercial), but not to republish the recipes themselves; demo films and pictures CC BY 4.0. The Clawd mascot and third-party marks in it are not licensed. See `vendor/lemo-opuscar/LICENSE` and `LICENSES/`. |
| Edit kits adapted from the Lemo-Opuscar looks | `assets/kits/` | Our own short settings (colours, fonts, motion choices) written from the looks' style recipes, used to edit your own videos under the authors' permission to adapt them; the recipes themselves are not copied. Look names and ideas credit Lemo-Opuscar (lemomo-ai). |
| 32 font families used by the edit kits (Limelight, Oswald, Josefin Sans, Poiret One, VT323, IBM Plex Sans/Mono, Jost, Inter Tight, Barlow, Barlow Condensed, Dela Gothic One, IM Fell English, Old Standard TT, Cormorant Garamond, Cinzel, Uncial Antiqua, Newsreader, Kalam, Patrick Hand, Architects Daughter, Rajdhani, Share Tech Mono, Fraunces, Bricolage Grotesque, Archivo, League Gothic, Alfa Slab One, Courier Prime, Big Shoulders Display, Space Mono, Silkscreen), from the Google Fonts repository | `assets/fonts/kits/` | SIL Open Font License 1.1; each font's licence is in `assets/fonts/kits/licenses/`. |

## Downloaded or used at runtime (not included here)

| Component | How it is obtained | License |
|---|---|---|
| HyperFrames (HeyGen) | `npx hyperframes@0.9.69` | Apache-2.0 |
| FFmpeg | winget `Gyan.FFmpeg` | LGPL/GPL (build dependent) |
| faster-whisper, CTranslate2 | PyPI | MIT |
| Whisper large-v3 weights (Systran/faster-whisper-large-v3) | Hugging Face | MIT |
| NVIDIA cuBLAS / cuDNN runtime | PyPI (`nvidia-*`) | NVIDIA license |
| GSAP | CDN (jsDelivr), loaded by compositions | GreenSock standard "no charge" license |
| Brand logos | `hyperframes media-use resolve --type logo` (theSVG / GitHub / favicon) | Trademarks of their owners; used to refer to the brand |
| Stock b-roll | Pixabay / Pexels APIs (user's own key) | Pixabay / Pexels licenses |
