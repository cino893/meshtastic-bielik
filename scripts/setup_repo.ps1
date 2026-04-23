param(
    [switch]$Force,
    [switch]$SkipBinaries,
    [switch]$SkipModel
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $root ".venv\Scripts\python.exe"

Set-Location $root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python is required and was not found in PATH."
}

if (-not (Test-Path $venvPython)) {
    Write-Host "== Creating virtual environment =="
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

if ((-not (Test-Path ".env")) -and (Test-Path ".env.example")) {
    Write-Host "== Creating local .env from template =="
    Copy-Item ".env.example" ".env"
}

Write-Host "== Installing Python dependencies =="
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $venvPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$args = @("scripts\setup_repo.py")
if ($Force) { $args += "--force" }
if ($SkipBinaries) { $args += "--skip-binaries" }
if ($SkipModel) { $args += "--skip-model" }

Write-Host "== Downloading local runtime assets =="
& $venvPython @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
