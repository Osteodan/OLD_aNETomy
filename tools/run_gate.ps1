# Avvio unificato in parallelo: Gate (8000) + Clinica (8501) + Anagrafica (8502).
# Un solo URL nel browser appena il gate è pronto: http://127.0.0.1:8000
#
# Solo il gate senza Streamlit (debug):  .\tools\run_gate_solo.ps1
#
# Esegui dalla root del progetto:
#   .\tools\run_gate.ps1
#
# Porte stale: cleanup automatico di default (non serve -KillStale).

param(
    [switch]$KillStale,    # legacy no-op (già default nel launcher)
    [switch]$NoKillStale   # opt-out raro: rifiuta se porte occupate
)

$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { Split-Path -Parent $PSScriptRoot } else { (Get-Location).Path }
Set-Location $root

$env:PYTHONIOENCODING = "utf-8"
if ($NoKillStale) {
    python tools/launcher_unified.py --no-kill-stale
} else {
    python tools/launcher_unified.py
}
