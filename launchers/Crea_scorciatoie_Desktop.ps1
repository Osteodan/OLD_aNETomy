# Crea sul Desktop due scorciatoie con icona: Clinica e Anagrafica.
# Esegui una volta (tasto destro -> Esegui con PowerShell), dalla cartella launchers o dalla root:
#   powershell -ExecutionPolicy Bypass -File ".\launchers\Crea_scorciatoie_Desktop.ps1"

$ErrorActionPreference = "Stop"

$launchers = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
$root = (Resolve-Path (Join-Path $launchers "..")).Path

$batClinica = Join-Path $launchers "Apri_Clinica.bat"
$batAnag = Join-Path $launchers "Apri_Anagrafica.bat"

if (-not (Test-Path $batClinica)) { throw "File non trovato: $batClinica" }
if (-not (Test-Path $batAnag)) { throw "File non trovato: $batAnag" }

$desktop = [Environment]::GetFolderPath("Desktop")
$wsh = New-Object -ComObject WScript.Shell

# Icone distinte (risorse di sistema Windows; funzionano su Win10/11)
$icoClinica = "$env:SystemRoot\System32\imageres.dll,100"
$icoAnag = "$env:SystemRoot\System32\imageres.dll,77"

function New-Shortcut {
    param([string]$Path, [string]$Target, [string]$Icon, [string]$Desc, [string]$WorkDir)
    $s = $wsh.CreateShortcut($Path)
    $s.TargetPath = $Target
    $s.WorkingDirectory = $WorkDir
    $s.IconLocation = $Icon
    $s.Description = $Desc
    $s.Save()
}

New-Shortcut -Path (Join-Path $desktop "aNETomy Clinica.lnk") -Target $batClinica -Icon $icoClinica `
    -Desc "aNETomy App Clinica (localhost:8501)" -WorkDir $root
New-Shortcut -Path (Join-Path $desktop "aNETomy Anagrafica.lnk") -Target $batAnag -Icon $icoAnag `
    -Desc "aNETomy App Anagrafica — localhost:8502 sul PC; da telefono usa http://IP_LAN:8502 (stessa Wi-Fi)" -WorkDir $root

Write-Host "Scorciatoie create sul Desktop:" -ForegroundColor Green
Write-Host "  - aNETomy Clinica.lnk"
Write-Host "  - aNETomy Anagrafica.lnk"
Write-Host ""
Write-Host "Le icone usano imageres.dll di sistema. Puoi cambiarle: tasto destro sulla scorciatoia -> Proprieta -> Cambia icona."
