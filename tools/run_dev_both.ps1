# Avvia App Clinica (8501) e App Anagrafica (8502) in due finestre PowerShell separate.
# Usa Y: per la Clinica e Z: per l'Anagrafica (stesso trucco subst dei singoli script, senza conflitto tra loro).
# Imposta CLINICA_APP_URL / ANAGRAFICA_APP_URL su localhost cosi i link incrociati funzionano in locale.
#
# Esegui dalla root del progetto:
#   .\tools\run_dev_both.ps1

$ErrorActionPreference = "Stop"

$root = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    (Get-Location).Path
}
$root = $root.TrimEnd('\')
$rootEsc = $root -replace "'", "''"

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
    streamlit run app_anagrafica.py --server.port 8502 --server.address 0.0.0.0 --browser.serverAddress localhost --server.fileWatcherType none
}
finally {
    Set-Location `$root
    subst `$drive /D 2>`$null
}
"@

Start-Process -FilePath "powershell" -ArgumentList @("-NoExit", "-Command", $codeClinica) -WorkingDirectory $root
Start-Sleep -Milliseconds 500
Start-Process -FilePath "powershell" -ArgumentList @("-NoExit", "-Command", $codeAnagrafica) -WorkingDirectory $root

Write-Host ""
Write-Host "Avviate due finestre:" -ForegroundColor Green
Write-Host "  Clinica    -> http://localhost:8501"
Write-Host "  Anagrafica -> http://localhost:8502"
Write-Host "Chiudi ciascuna finestra per terminare l'app e smontare il drive (Y: o Z:)."
Write-Host ""
