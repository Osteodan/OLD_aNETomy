# Un solo comando: Anagrafica (8502) + Clinica (8501) + gate (8000).
# Un solo URL da usare nel browser: http://127.0.0.1:8000
# Equivalente a:  .\tools\run_gate.ps1
#
# Dalla root del progetto:
#   .\tools\start_unified.ps1
#
# Porte già occupate: cleanup automatico (default). Non serve -KillStale.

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
    # Sempre avvio normale: cleanup automatico se 8000/8501/8502 sono occupate.
    python tools/launcher_unified.py
}
