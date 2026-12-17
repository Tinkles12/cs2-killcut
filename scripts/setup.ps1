$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv was not found. Install it from https://docs.astral.sh/uv/ first."
}

# Keep the cache and managed Python inside the project so setup works even in
# environments where the user profile is not writable by the current process.
$env:UV_CACHE_DIR = Join-Path $Root ".uv-cache"
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Root ".uv-python"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python 3.12 virtual environment..."
    uv venv .venv --python 3.12
}

Write-Host "Installing cs2-killcut and its dependencies..."
uv pip install --python ".venv\Scripts\python.exe" -e ".[dev]"

Write-Host "Installing CS2 Video Generator and FFmpeg..."
& ".venv\Scripts\python.exe" "scripts\bootstrap_tools.py"

Write-Host ""
Write-Host "Setup complete. Try:"
Write-Host "  .venv\Scripts\killcut.exe doctor"
Write-Host "  .venv\Scripts\killcut.exe plan YOUR_DEMO.dem --weapon awp --top 0"
Write-Host "  .venv\Scripts\killcut.exe render YOUR_DEMO.dem --weapon awp --top 0 --out out\highlights.mp4"
