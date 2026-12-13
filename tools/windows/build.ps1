# DualHealth: build the Windows app folder (PyInstaller onedir; WINDOWS_HANDOVER §6.2, PROJECT_NOTES §71).
#
# Run from the project folder in PowerShell (a normal, non-administrator window is best):
#     powershell -ExecutionPolicy Bypass -File tools\windows\build.ps1
#
# Output: dist\DualHealth\DualHealth.exe (+ its _internal folder). Copy the whole DualHealth folder, never the .exe
# alone. One executable, three roles: the app, `--tracker` (background tracking) and `--games-check`.
# No installer yet. It never changes Windows settings and never touches your data folder (%APPDATA%\DualSenseHealth).
# Smoke test after the build, on the simulator (no controller needed):
#     dist\DualHealth\DualHealth.exe --simulate offset

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent (Split-Path -Parent $PSScriptRoot))
Write-Host "DualHealth build in $(Get-Location)" -ForegroundColor Cyan

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Warning "uv not found. Run tools\windows\setup.ps1 first."
    exit 1
}

uv sync --group packaging
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$native = "src\dualsense_health\native"
if (-not ((Test-Path "$native\libopus-0.dll") -or (Test-Path "$native\opus.dll"))) {
    Write-Warning "No libopus-0.dll in $native (§74): the build works, but the speaker over Bluetooth will say libopus is missing."
}

uv run --group packaging pyinstaller packaging\windows\DualHealth.spec --noconfirm --clean --distpath dist --workpath build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$exe = "dist\DualHealth\DualHealth.exe"
$size = "{0:N0} MB" -f ((Get-ChildItem dist\DualHealth -Recurse | Measure-Object Length -Sum).Sum / 1MB)
Write-Host "Built $exe ($size in dist\DualHealth)" -ForegroundColor Green
Write-Host "Try it on the simulator:  $exe --simulate offset"
