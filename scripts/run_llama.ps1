# Start llama.cpp server using repo configuration
param(
    [ValidateSet("vulkan", "cpu")]
    [string]$Backend = "vulkan",
    [int]$Port = 8080,
    [int]$Ctx = 2048,
    [int]$Threads = 8
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Virtual environment not found. Run scripts\setup_repo.ps1 first."
}

Set-Location $root
& $python -m scripts.run_llama --backend $Backend --port $Port --ctx $Ctx --threads $Threads
