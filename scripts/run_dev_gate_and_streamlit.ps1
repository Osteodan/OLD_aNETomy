# Avvia in TRE finestre: Gate (8000) + Clinica (8501) + Anagrafica (8502).
# Imposta GATE_LOGIN_URL così login unico attivo sulle app Streamlit.
#
# Dalla root del progetto:
#   .\scripts\run_dev_gate_and_streamlit.ps1
#
# Poi apri nel browser SOLO per il login:
#   http://127.0.0.1:8000

$ErrorActionPreference = "Stop"

$root = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    (Get-Location).Path
}
$root = $root.TrimEnd('\')
$rootEsc = $root -replace "'", "''"

$gatePort = if ($env:GATE_PORT) { $env:GATE_PORT } else { "8000" }

$codeGate = @"
`$ErrorActionPreference = 'Stop'
`$root = '$rootEsc'
Set-Location "`$root"
`$env:PYTHONIOENCODING = 'utf-8'
`$env:CLINICA_APP_URL = 'http://localhost:8501'
`$env:ANAGRAFICA_APP_URL = 'http://localhost:8502'
`$env:GATE_LOGIN_URL = 'http://127.0.0.1:$gatePort'
python -m uvicorn api.main:app --host 127.0.0.1 --port $gatePort
"@

$codeClinica = @"
`$ErrorActionPreference = 'Stop'
`$root = '$rootEsc'
`$drive = 'Y:'
try {
    if (Test-Path `$drive) {
        try {
            `$cur = (Get-Item `$drive).Target
            if (`$cur -and `$cur.TrimEnd('\') -eq `$root) { subst `$drive /D 2>`$null }
        } catch { }
    }
    subst `$drive "`$root"
    Set-Location "`$drive\"
    `$env:PYTHONIOENCODING = 'utf-8'
    `$env:CLINICA_APP_URL = 'http://localhost:8501'
    `$env:ANAGRAFICA_APP_URL = 'http://localhost:8502'
    `$env:GATE_LOGIN_URL = 'http://127.0.0.1:$gatePort'
    streamlit run app.py --server.port 8501 --server.fileWatcherType none
}
finally {
    Set-Location `$root
    subst `$drive /D 2>`$null
}
"@

$codeAnagrafica = @"
`$ErrorActionPreference = 'Stop'
`$root = '$rootEsc'
`$drive = 'Z:'
try {
    if (Test-Path `$drive) {
        try {
            `$cur = (Get-Item `$drive).Target
            if (`$cur -and `$cur.TrimEnd('\') -eq `$root) { subst `$drive /D 2>`$null }
        } catch { }
    }
    subst `$drive "`$root"
    Set-Location "`$drive\"
    `$env:PYTHONIOENCODING = 'utf-8'
    `$env:CLINICA_APP_URL = 'http://localhost:8501'
    `$env:ANAGRAFICA_APP_URL = 'http://localhost:8502'
    `$env:GATE_LOGIN_URL = 'http://127.0.0.1:$gatePort'
    streamlit run app_anagrafica.py --server.port 8502 --server.address 0.0.0.0 --browser.serverAddress localhost --server.fileWatcherType none
}
finally {
    Set-Location `$root
    subst `$drive /D 2>`$null
}
"@

Start-Process -FilePath "powershell" -ArgumentList @("-NoExit", "-Command", $codeGate) -WorkingDirectory $root
Start-Sleep -Milliseconds 400
Start-Process -FilePath "powershell" -ArgumentList @("-NoExit", "-Command", $codeClinica) -WorkingDirectory $root
Start-Sleep -Milliseconds 400
Start-Process -FilePath "powershell" -ArgumentList @("-NoExit", "-Command", $codeAnagrafica) -WorkingDirectory $root

Write-Host ""
Write-Host "Avviate tre finestre (lasciale aperte):" -ForegroundColor Green
Write-Host "  Login unico (gate) -> http://127.0.0.1:$gatePort"
Write-Host "  Clinica    -> http://localhost:8501"
Write-Host "  Anagrafica -> http://localhost:8502"
Write-Host "Apri il browser su http://127.0.0.1:$gatePort (serve la porta :$gatePort)" -ForegroundColor Yellow
Write-Host ""
