# Avvia l'App Anagrafica (porta fissa 8502, accesso da cellulare sulla LAN).
# Usa subst Z: per percorsi lunghi/OneDrive (evita Errno 22).
# Esegui dalla root: .\tools\run_anagrafica.ps1
# exit $LASTEXITCODE per Apri_Anagrafica.bat

$ErrorActionPreference = "Stop"

$root = if ($PSScriptRoot) {
    Split-Path -Parent $PSScriptRoot
} else {
    (Get-Location).Path
}
$root = $root.ToString().TrimEnd('\')

if (-not (Test-Path -LiteralPath (Join-Path $root "app_anagrafica.py"))) {
    Write-Host "ERRORE: app_anagrafica.py non trovato in: $root" -ForegroundColor Red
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

$port = 8502
if (Test-PortListenInUse -Port $port) {
    Write-Host "ERRORE: la porta $port e' gia' in uso. Chiudi l'altra finestra dell'App Anagrafica (o altro processo sulla $port)." -ForegroundColor Red
    exit 1
}

function Get-LanIPv4 {
    try {
        $row = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object {
                $_.IPAddress -notlike '127.*' -and
                $_.IPAddress -notlike '169.254.*' -and
                $_.InterfaceAlias -notmatch 'Loopback'
            } |
            Sort-Object InterfaceMetric |
            Select-Object -First 1
        if ($row) { return $row.IPAddress }
    } catch { }
    return $null
}

$lanIp = Get-LanIPv4
Write-Host ""
Write-Host "App Anagrafica (porta $port, accesso LAN abilitato)" -ForegroundColor Green
Write-Host "  Questo PC:  http://localhost:$port/"
if ($lanIp) {
    Write-Host "  Cellulare:  http://${lanIp}:$port/   (stessa Wi-Fi del PC)" -ForegroundColor Cyan
    Write-Host "  Portale:    imposta ANAGRAFICA_APP_URL=http://${lanIp}:$port" -ForegroundColor DarkGray
} else {
    Write-Host "  Cellulare:  http://IP_DEL_PC:$port/   (IP in Impostazioni > Rete)" -ForegroundColor Yellow
}
Write-Host ""

if (-not $pyExe) {
    Write-Host "[Info] Nessun venv nella cartella: si usa Python/Streamlit dal PATH." -ForegroundColor DarkGray
}

$driveLetter = "Z:"
if (Test-Path $driveLetter) {
    $current = (Get-Item $driveLetter).Target
    if ($current -and $current.TrimEnd('\') -eq $root) {
        subst $driveLetter /D 2>$null
    }
}

subst "${driveLetter}" "$root"

$stArgs = @(
    "run", "app_anagrafica.py",
    "--server.port", "$port",
    "--server.address", "0.0.0.0",
    # Senza questo Streamlit apre il browser su http://0.0.0.0:8502 (URL non valido).
    "--browser.serverAddress", "localhost",
    "--server.fileWatcherType", "none"
)

function Invoke-AnagraficaStreamlit {
    if ($pyExe) {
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

try {
    Set-Location $driveLetter
    $code = Invoke-AnagraficaStreamlit
} finally {
    Set-Location $root
    subst "${driveLetter}" /D 2>$null
}

if ($null -eq $code) { $code = 0 }
exit $code
