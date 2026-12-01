# Un solo comando: Anagrafica (8502) + Clinica (8501) + gate (8000).
# Un solo URL da usare nel browser: http://127.0.0.1:8000
# Equivalente a:  .\scripts\run_gate.ps1
#
# Dalla root del progetto:
#   .\scripts\start_unified.ps1

$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { Split-Path -Parent $PSScriptRoot } else { (Get-Location).Path }
Set-Location $root
python scripts/launcher_unified.py
