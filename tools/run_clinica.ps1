# Avvia App Clinica (Streamlit). Prima porta libera tra 8501-8510.
# exit $LASTEXITCODE per Apri_Clinica.bat

$ErrorActionPreference = "Stop"

$root = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    (Get-Location).Path
}
$root = $root.ToString().TrimEnd('\')
Set-Location $root

if (-not (Test-Path -LiteralPath (Join-Path $root "app.py"))) {
    Write-Host "ERRORE: app.py non trovato in: $root" -ForegroundColor Red
    exit 1
}

$pyExe = $null
foreach ($rel in @("venv_verifica\Scripts\python.exe", "venv\Scripts\python.exe")) {
    $c = Join-Path $root $rel
    if (Test-Path -LiteralPath $c) {
        $pyExe = $c
        break
    }
}

$streamlitCmd = $null
if (-not $pyExe) {
    foreach ($rel in @("venv_verifica\Scripts\streamlit.exe", "venv\Scripts\streamlit.exe")) {
        $candidate = Join-Path $root $rel
        if (Test-Path -LiteralPath $candidate) {
            $streamlitCmd = $candidate
            break
        }
    }
    if (-not $streamlitCmd) {
        $streamlitCmd = "streamlit"
    }
}

# True se qualcosa e' gia' in ascolto (meglio di TcpListener solo su Loopback, che su Windows puo' dare falsi negativi)
function Test-PortListenInUse {
    param([int]$Port)
    try {
        $c = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
        if ($c.Count -gt 0) { return $true }
    } catch { }
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $Port)
        $listener.Start()
        return $false
    } catch {
        return $true
    } finally {
        if ($null -ne $listener) {
            try { $listener.Stop() } catch { }
        }
    }
}

function Get-FirstAvailablePort {
    param([int]$Start = 8501, [int]$End = 8510)
    for ($p = $Start; $p -le $End; $p++) {
        if (Test-PortListenInUse -Port $p) { continue }
        return $p
    }
    return $null
}

$port = Get-FirstAvailablePort
if (-not $port) {
    Write-Host "ERRORE: tutte le porte 8501-8510 sono occupate. Chiudi altre finestre Streamlit o Anagrafica." -ForegroundColor Red
    exit 1
}

if ($port -ne 8501) {
    Write-Host ("Porta 8501 gia' in uso. Avvio Clinica sulla {0}: http://localhost:{0}" -f $port) -ForegroundColor Yellow
} else {
    Write-Host ("App Clinica: http://localhost:{0}" -f $port) -ForegroundColor Green
}

if (-not $pyExe) {
    Write-Host "[Info] Nessun venv nella cartella: si usa Python/Streamlit dal PATH." -ForegroundColor DarkGray
}

# Copia locale sperimentale: mostra sezione Audio→ASR in Clinica (override con =0)
if (-not $env:ANETOMY_COLLOQUIO_ASR) {
    $env:ANETOMY_COLLOQUIO_ASR = "1"
}

function Invoke-ClinicaStreamlit {
    param([int]$Port)
    $stArgs = @("run", "app.py", "--server.port", "$Port", "--server.fileWatcherType", "none")
    if ($pyExe) {
        & $pyExe -c "import scipy" 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Dipendenze mancanti nel venv. Esegui:" -ForegroundColor Red
            Write-Host ('  "{0}" -m pip install -r requirements.txt' -f $pyExe) -ForegroundColor Cyan
            exit 1
        }
        & $pyExe -m streamlit @stArgs
        return $LASTEXITCODE
    }
    if (($streamlitCmd -ne "streamlit") -and (Test-Path -LiteralPath $streamlitCmd)) {
        & $streamlitCmd @stArgs
        return $LASTEXITCODE
    }
    if (Get-Command streamlit -ErrorAction SilentlyContinue) {
        & streamlit @stArgs
        return $LASTEXITCODE
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m streamlit @stArgs
        return $LASTEXITCODE
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m streamlit @stArgs
        return $LASTEXITCODE
    }
    Write-Host "ERRORE: non trovo streamlit ne python nel PATH." -ForegroundColor Red
    return 1
}

$code = Invoke-ClinicaStreamlit -Port $port
if ($null -eq $code) { $code = 0 }
exit $code
