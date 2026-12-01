# Avvio unificato: Anagrafica (8502) -> Clinica (8501) -> Gate FastAPI (8000).
# Un solo URL nel browser dopo l'avvio: http://127.0.0.1:8000
#
# Solo il gate senza Streamlit (debug):  .\scripts\run_gate_solo.ps1
#
# Esegui dalla root del progetto:
#   .\scripts\run_gate.ps1

$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { Split-Path -Parent $PSScriptRoot } else { (Get-Location).Path }
Set-Location $root

$env:PYTHONIOENCODING = "utf-8"
python scripts/launcher_unified.py
