# Solo gate FastAPI (nessuna app Streamlit). Per uso sviluppo / debug.
# Stack completo (Anagrafica + Clinica + Gate):  .\scripts\run_gate.ps1  oppure  python scripts/launcher_unified.py
#
# Esegui dalla root del progetto:
#   .\scripts\run_gate_solo.ps1

$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { Split-Path -Parent $PSScriptRoot } else { (Get-Location).Path }
Set-Location $root

$port = if ($env:GATE_PORT) { $env:GATE_PORT } else { "8000" }

$env:PYTHONIOENCODING = "utf-8"
if (-not $env:CLINICA_APP_URL) { $env:CLINICA_APP_URL = "http://127.0.0.1:8501" }
if (-not $env:ANAGRAFICA_APP_URL) { $env:ANAGRAFICA_APP_URL = "http://127.0.0.1:8502" }
$gateUrl = "http://127.0.0.1:$port"
if (-not $env:GATE_LOGIN_URL) { $env:GATE_LOGIN_URL = $gateUrl.TrimEnd("/") }

Write-Host "=== SOLO GATE (uvicorn) — Clinica/Anagrafica NON partite ===" -ForegroundColor Yellow
Write-Host "Apri nel browser: $gateUrl" -ForegroundColor Green
Write-Host "Premi Ctrl+C per fermare." -ForegroundColor Gray
Write-Host ""

$null = Start-Job -ScriptBlock {
    param($u)
    Start-Sleep -Seconds 2
    Start-Process $u
} -ArgumentList $gateUrl

python -m uvicorn api.main:app --host 127.0.0.1 --port $port
