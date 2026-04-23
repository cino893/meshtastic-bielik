# Start the Meshtastic <-> Bielik bridge
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Virtual environment not found. Run scripts\setup_repo.ps1 first."
}

Set-Location $root
& $python -m src.bridge
