# DualHealth: first-time setup on Windows 10 / 11 (see docs/WINDOWS_HANDOVER.md, section 3).
#
# Run from the project folder in PowerShell:
#     powershell -ExecutionPolicy Bypass -File tools\windows\setup.ps1
#
# What it does (nothing else; safe to run again):
#   1. checks Windows version, git and uv (installs uv for this user if missing: the official installer)
#   2. uv sync: Python 3.12 + every dependency into .venv (the same versions as on the Mac, from uv.lock)
#   3. runs the read-only platform check and saves platform-check.json (send it back to the agent)
#   4. runs the fast part of the test suite (no simulator windows): protocol, storage, monitor, diagnostics
# It never changes Windows settings, never installs drivers (ViGEmBus/HidHide are separate, later, by choice).

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
Write-Host "DualHealth setup in $(Get-Location)" -ForegroundColor Cyan

$build = [System.Environment]::OSVersion.Version.Build
$name = if ($build -ge 22000) { "Windows 11" } else { "Windows 10" }
Write-Host "System: $name (build $build)"
if ($build -lt 17763) { Write-Warning "Windows 10 older than 1809: Qt 6 needs 1809 or newer. Update Windows first." }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Warning "git not found. Install it from https://git-scm.com/download/win (defaults are fine), then run again."
    exit 1
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "Installing uv (Python manager) for this user..."
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}

Write-Host "`n[1/3] Installing Python 3.12 and the dependencies (uv sync)..." -ForegroundColor Cyan
uv sync

Write-Host "`n[2/3] Platform check (read-only; plug in or pair the DualSense first for the controller part)..." -ForegroundColor Cyan
uv run python tools/platform_check.py --json platform-check.json

Write-Host "`n[3/3] Fast tests (no app windows)..." -ForegroundColor Cyan
$env:QT_QPA_PLATFORM = "offscreen"
uv run pytest -q -p no:cacheprovider tests/test_input_report.py tests/test_output_report.py tests/test_feature.py `
    tests/test_monitor.py tests/test_history_safety.py tests/test_settings_persist.py tests/test_recorder.py `
    tests/test_diagnostics.py tests/test_other_pads.py tests/test_games_check.py

Write-Host "`nDone. Start the app with:  uv run python -m dualsense_health" -ForegroundColor Green
Write-Host "Full test suite (about 30 min):  uv run pytest -q" -ForegroundColor Green
