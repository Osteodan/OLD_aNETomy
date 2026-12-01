# Build deploy zip for aNETomy AI_Clinic (code only; no DB/secrets/venv)
$ErrorActionPreference = "Stop"
$src = "C:\Users\sfeno\Desktop\aNETomy_2.1\aNETomy"
$prev = "C:\Users\sfeno\Desktop\aNETomy"
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
$desktop = "C:\Users\sfeno\Desktop"
$staging = Join-Path $env:TEMP ("aNETomy_deploy_" + $stamp)
$zipPath = Join-Path $desktop ("aNETomy_AI_Clinic_deploy_" + $stamp + ".zip")

if (-not (Test-Path $src)) { throw "Sorgente mancante: $src" }
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

$excludeDirNames = @(
  "venv", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
  ".git", "node_modules", "backups", "logs", "consensi_firmati", "contratti_firmati",
  ".cursor", "htmlcov", "dist", "build", "_tmp_soap", "_tmp_soap_extract"
)

function Test-SkipDir([string]$name) {
  return $excludeDirNames -contains $name
}

function Test-SkipFile([string]$name) {
  $patterns = @(
    "*.pyc", "*.pyo", "*.db", "*.db-journal", "*.db-wal", "*.db-shm",
    "*.log", ".env", "secrets.toml", "*.zip"
  )
  foreach ($g in $patterns) {
    if ($name -like $g) { return $true }
  }
  return $false
}

function Copy-TreeFiltered([string]$from, [string]$to) {
  New-Item -ItemType Directory -Path $to -Force | Out-Null
  Get-ChildItem -LiteralPath $from -Force | ForEach-Object {
    if ($_.PSIsContainer) {
      if (Test-SkipDir $_.Name) { return }
      Copy-TreeFiltered $_.FullName (Join-Path $to $_.Name)
    } else {
      if (Test-SkipFile $_.Name) { return }
      Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $to $_.Name) -Force
    }
  }
}

Write-Host "Staging da: $src"
Copy-TreeFiltered $src $staging

$dataSrc = Join-Path $src "data"
$dataDir = Join-Path $staging "data"
New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
if (Test-Path $dataSrc) {
  Get-ChildItem $dataSrc -File -Force | ForEach-Object {
    if (-not (Test-SkipFile $_.Name)) {
      Copy-Item $_.FullName (Join-Path $dataDir $_.Name) -Force
    }
  }
  Get-ChildItem $dataSrc -Directory -Force | ForEach-Object {
    if (Test-SkipDir $_.Name) { return }
    Copy-TreeFiltered $_.FullName (Join-Path $dataDir $_.Name)
  }
}

foreach ($d in @("logs", "backups", "consensi_firmati", "contratti_firmati")) {
  $p = Join-Path $staging $d
  New-Item -ItemType Directory -Path $p -Force | Out-Null
  Set-Content -Path (Join-Path $p ".gitkeep") -Value "" -Encoding ascii
}

$istr = @"
aNETomy / AI_Clinic — pacchetto deploy $stamp
=============================================

Contenuto: codice aggiornato da aNETomy_2.1 (SENZA database, secrets, venv).

Sul server (es. ~/MiniApp/AI_Clinic):
1. Ferma i servizi (streamlit / gate / uvicorn).
2. Backup obbligatorio di:
   - data/*.db
   - .streamlit/secrets.toml
   - .env (se presente)
   - consensi_firmati/, contratti_firmati/, backups/
3. Sostituisci i file di CODICE con quelli di questo zip
   (oppure estrai in cartella nuova e ricopia data/ + secrets dalla vecchia).
4. NON sovrascrivere data/*.db ne secrets.toml con file di sviluppo.
5. Se serve: nel venv del server → pip install -r requirements.txt
6. Riavvia i servizi.

Copia locale precedente aggiornata anche in: C:\Users\sfeno\Desktop\aNETomy
(data/ e secrets preservati).
"@
Set-Content -Path (Join-Path $staging "ISTRUZIONI_DEPLOY.txt") -Value $istr -Encoding UTF8

if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Write-Host "Creo zip: $zipPath"
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath -CompressionLevel Optimal
$sizeMB = [math]::Round((Get-Item $zipPath).Length / 1MB, 2)
Write-Host ("ZIP OK: {0} ({1} MB)" -f $zipPath, $sizeMB)

# Aggiorna copia locale Desktop\aNETomy preservando data/secrets/venv
if (Test-Path $prev) {
  Write-Host "Aggiorno copia locale $prev ..."
  $preserveTop = @("data", "venv", ".venv", "backups", "logs", "consensi_firmati", "contratti_firmati")
  Get-ChildItem -LiteralPath $staging -Force | ForEach-Object {
    $dest = Join-Path $prev $_.Name
    if ($_.PSIsContainer) {
      if ($preserveTop -contains $_.Name) {
        if ($_.Name -eq "data" -and (Test-Path $dest)) {
          Get-ChildItem $_.FullName -File -Force | ForEach-Object {
            if ($_.Extension -notin @(".db", ".db-journal", ".db-wal", ".db-shm")) {
              Copy-Item $_.FullName (Join-Path $dest $_.Name) -Force
            }
          }
          Get-ChildItem $_.FullName -Directory -Force | ForEach-Object {
            $subDest = Join-Path $dest $_.Name
            Copy-Item $_.FullName $subDest -Recurse -Force
          }
        }
        return
      }
      if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
      Copy-Item $_.FullName $dest -Recurse -Force
    } else {
      Copy-Item $_.FullName $dest -Force
    }
  }
  # .streamlit: aggiorna config ma non secrets.toml
  $stSrc = Join-Path $src ".streamlit"
  $stDst = Join-Path $prev ".streamlit"
  if (Test-Path $stSrc) {
    New-Item -ItemType Directory -Path $stDst -Force | Out-Null
    Get-ChildItem $stSrc -File -Force | ForEach-Object {
      if ($_.Name -ne "secrets.toml") {
        Copy-Item $_.FullName (Join-Path $stDst $_.Name) -Force
      }
    }
  }
  Write-Host "Copia locale aggiornata (data/secrets/venv intatti)."
} else {
  Write-Host "ATTENZIONE: $prev non esiste, salto aggiornamento copia locale."
}

Remove-Item $staging -Recurse -Force
Write-Host "DONE"
Write-Output $zipPath
