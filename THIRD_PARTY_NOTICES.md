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
| Permanent Marker | `assets/fonts/PermanentMarker-Regular.woff2` | Apache-2.0 (`LICENSE-PermanentMarker.txt`) |
| simple-icons (brand icon paths, exported to JSON) | `assets/icons/simple-icons.json` | CC0 1.0 (`assets/icons/SIMPLE-ICONS-LICENSE.md`). Brand marks remain trademarks of their owners. |
| Sound effects (pop, whoosh, riser, impact, sparkle, click) | `assets/sfx/` | Pixabay Content License (`assets/sfx/CREDITS.md`), sourced via the HyperFrames media skill. Free for commercial use; do not redistribute them as a standalone sound pack. |
| "shaders" library (mesh-gradient backgrounds) | `assets/shaders/shaders.iife.js` | MIT (`assets/shaders/shaders.THIRD-PARTY-LICENSES.txt`) |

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
