# ---------------------------------------------------------------------------------------------
# AI Video Editor - one-click setup for a new Windows PC
#
# Run from the project folder in PowerShell:
#     powershell -ExecutionPolicy Bypass -File .\setup.ps1
# Options:
#     -SkipModel        do not pre-download the Whisper speech model (~3 GB)
#     -SkipSkills       do not install the HyperFrames agent skills
#
# Safe to run again any time: it only installs what is missing.
# Everything comes from official sources: winget (Microsoft), python.org, nodejs.org, PyPI, npm.
# ---------------------------------------------------------------------------------------------
param([switch]$SkipModel, [switch]$SkipSkills)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Step($msg)  { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Ok($msg)    { Write-Host "    OK  $msg" -ForegroundColor Green }
function Warn($msg)  { Write-Host "    !!  $msg" -ForegroundColor Yellow }
function Have($cmd)  { return [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Winget-Install($id, $name) {
    Write-Host "    installing $name ($id) with winget ..."
    winget install --id $id -e --source winget --accept-source-agreements --accept-package-agreements --silent | Out-Host
    Refresh-Path
}

# 1. winget -----------------------------------------------------------------------------------
Step "Checking winget (Windows package manager)"
if (-not (Have "winget")) {
    throw "winget is missing. Install 'App Installer' from the Microsoft Store, then run this script again."
}
Ok "winget found"

# 2. FFmpeg -----------------------------------------------------------------------------------
Step "FFmpeg (video/audio processing)"
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if ((Have "ffmpeg") -or $ff) { Ok "FFmpeg already installed" } else { Winget-Install "Gyan.FFmpeg" "FFmpeg"; Ok "FFmpeg installed" }

# 3. Python 3.12 ------------------------------------------------------------------------------
Step "Python 3.12"
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) { Winget-Install "Python.Python.3.12" "Python 3.12" }
if (-not (Test-Path $py)) { $py = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $py) { throw "Python 3.12 could not be found after installing. Restart PowerShell and run setup again." }
Ok "Python: $py"

# 4. Node.js (needed for HyperFrames, which runs with npx) -------------------------------------
Step "Node.js 22.19 or newer"
$needNode = $true
if (Have "node") {
    $v = (node --version).TrimStart("v").Split(".")
    if ([int]$v[0] -gt 22 -or ([int]$v[0] -eq 22 -and [int]$v[1] -ge 19)) { $needNode = $false }
}
if ($needNode) { Winget-Install "OpenJS.NodeJS.LTS" "Node.js LTS" }
if (-not (Have "node")) { throw "Node.js not found after installing. Restart PowerShell and run setup again." }
Ok ("Node.js " + (node --version))

# 5. Python environment + packages --------------------------------------------------------------
Step "Python environment (.venv) and packages"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $py -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip --quiet
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt --quiet
# GPU person matte: onnxruntime-gpu replaces the CPU-only onnxruntime (same module name)
& .\.venv\Scripts\python.exe -m pip uninstall -y onnxruntime --quiet 2>$null
& .\.venv\Scripts\python.exe -m pip install -r requirements-gpu.txt --quiet
Ok "packages installed"

# 6. HyperFrames (pinned) ------------------------------------------------------------------------
Step "HyperFrames video engine (downloads once, pinned version 0.9.69)"
npx --yes hyperframes@0.9.69 --version | Out-Host
Ok "HyperFrames ready"

# 7. HyperFrames agent skills (optional) -----------------------------------------------------------
if (-not $SkipSkills) {
    Step "HyperFrames agent skills (design guidance for Claude Code, Codex, OpenCode, ...)"
    try { npx --yes hyperframes@0.9.69 skills update | Out-Host; Ok "skills installed" }
    catch { Warn "skills could not be installed now - you can run later: npx hyperframes skills update" }
}

# 7b. Lemo-Opuscar style library (git submodule, ~210 MB) ------------------------------------------
Step "Lemo-Opuscar film style library (vendor\lemo-opuscar)"
if (Test-Path "vendor\lemo-opuscar\styles") { Ok "style library present" }
elseif (-not (Have "git")) { Warn "git is not installed - install it (winget install Git.Git), then run this script again" }
elseif (Test-Path ".git") {
    git submodule update --init --recursive | Out-Host
    if (Test-Path "vendor\lemo-opuscar\styles") { Ok "style library downloaded" } else { Warn "could not fetch it - run later: git submodule update --init" }
} else {
    # project downloaded as a ZIP (no .git): clone the pinned version directly
    git clone https://github.com/lemomo-ai/lemo-opuscar vendor\lemo-opuscar | Out-Host
    git -C vendor\lemo-opuscar checkout -q 439b98af08b04400f8fd8a8dd19cd773c0c96532
    if (Test-Path "vendor\lemo-opuscar\styles") { Ok "style library downloaded" } else { Warn "could not fetch the style library" }
}

# 8. Folders + secrets file -------------------------------------------------------------------------
Step "Project folders and .env"
foreach ($d in "raw", "output", "work", "assets\music", "assets\intro", "assets\outro", "assets\logo", "assets\broll") {
    New-Item -ItemType Directory -Force $d | Out-Null
}
if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") { Copy-Item ".env.example" ".env" } else { "PIXABAY_API_KEY=" | Out-File -Encoding utf8 ".env" }
    Warn ".env created - paste your Pixabay key into it (optional, only for stock footage)"
} else { Ok ".env exists" }

# 9. Whisper model (optional, ~3 GB) ---------------------------------------------------------------
if (-not $SkipModel) {
    Step "Downloading the Whisper speech model large-v3 (~3 GB, one time)"
    & .\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'tools'); import ve; m,d=ve.load_whisper('large-v3'); print('model ready on', d)"
}

# 10. Health check ------------------------------------------------------------------------------------
Step "Health check"
& .\.venv\Scripts\python.exe tools\ve.py doctor
Write-Host "`nSetup finished." -ForegroundColor Green
Write-Host "Next: open your AI coding agent (Claude Code, Codex, OpenCode, Cursor...) in this folder and say:  new project <name>"
Write-Host "GPU note: for fast GPU video encoding, keep your NVIDIA driver at version 610 or newer."
