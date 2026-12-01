# Script PowerShell per Verifica Finale Pre-Deploy
# FASE 0 - BLOCCO IMMEDIATO

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "VERIFICA FINALE PRE-DEPLOY" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

$ErrorActionPreference = "Continue"
$allPassed = $true

# Imposta encoding UTF-8
$env:PYTHONIOENCODING = "utf-8"

# 1. Test Encoding
Write-Host "1. Test Encoding..." -ForegroundColor Yellow
try {
    python -c "print('Test emoji superato')" 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Encoding OK" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Encoding test fallito" -ForegroundColor Red
        $allPassed = $false
    }
} catch {
    Write-Host "[FAIL] Errore encoding: $_" -ForegroundColor Red
    $allPassed = $false
}
Write-Host ""

# 2. Test Crittografia Base
Write-Host "2. Test Crittografia..." -ForegroundColor Yellow
try {
    python scripts/test_api_keys.py 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Crittografia OK" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Test crittografia fallito" -ForegroundColor Red
        $allPassed = $false
    }
} catch {
    Write-Host "[FAIL] Errore test crittografia: $_" -ForegroundColor Red
    $allPassed = $false
}
Write-Host ""

# 3. Test Password Migration
Write-Host "3. Test Password Migration..." -ForegroundColor Yellow
try {
    python scripts/test_password_migration.py 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Password Migration OK" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Test password migration fallito" -ForegroundColor Red
        $allPassed = $false
    }
} catch {
    Write-Host "[FAIL] Errore test password: $_" -ForegroundColor Red
    $allPassed = $false
}
Write-Host ""

# 4. Test Timing Attack
Write-Host "4. Test Timing Attack Resistance..." -ForegroundColor Yellow
try {
    python -m pytest tests/test_timing_attack_resistance.py -q 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] Timing Attack OK" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] Test timing attack fallito" -ForegroundColor Red
        $allPassed = $false
    }
} catch {
    Write-Host "[FAIL] Errore test timing attack: $_" -ForegroundColor Red
    $allPassed = $false
}
Write-Host ""

# 5. Verifica ENCRYPTION_KEY
Write-Host "5. Verifica ENCRYPTION_KEY..." -ForegroundColor Yellow
$secretsFile = ".streamlit/secrets.toml"
if (Test-Path $secretsFile) {
    $content = Get-Content $secretsFile -Raw
    if ($content -match "ENCRYPTION_KEY") {
        Write-Host "[OK] ENCRYPTION_KEY configurata" -ForegroundColor Green
    } else {
        Write-Host "[WARN] File secrets.toml esiste ma ENCRYPTION_KEY non trovata" -ForegroundColor Yellow
        $allPassed = $false
    }
} else {
    Write-Host "[WARN] File .streamlit/secrets.toml non trovato" -ForegroundColor Yellow
    Write-Host "[INFO] Esegui: python scripts/setup_encryption_key.py" -ForegroundColor Cyan
}
Write-Host ""

# 6. Verifica .gitignore
Write-Host "6. Verifica .gitignore..." -ForegroundColor Yellow
if (Test-Path ".gitignore") {
    $gitignore = Get-Content ".gitignore" -Raw
    if ($gitignore -match "secrets\.toml") {
        Write-Host "[OK] secrets.toml presente in .gitignore" -ForegroundColor Green
    } else {
        Write-Host "[WARN] secrets.toml NON presente in .gitignore" -ForegroundColor Yellow
    }
} else {
    Write-Host "[WARN] File .gitignore non trovato" -ForegroundColor Yellow
}
Write-Host ""

# Riepilogo
Write-Host "============================================" -ForegroundColor Cyan
if ($allPassed) {
    Write-Host "[SUCCESS] TUTTI I TEST PASSATI - PRONTO PER DEPLOY!" -ForegroundColor Green
    exit 0
} else {
    Write-Host "[FAIL] ALCUNI TEST FALLITI - VERIFICA ERRORI SOPRA" -ForegroundColor Red
    exit 1
}
