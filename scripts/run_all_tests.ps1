# Script PowerShell per eseguire tutti i test critici FASE 0
# Uso: .\scripts\run_all_tests.ps1

Write-Host "🚀 FASE 0 - TEST CRITICI PRE-DEPLOY" -ForegroundColor Cyan
Write-Host "====================================" -ForegroundColor Cyan
Write-Host ""

$ErrorActionPreference = "Continue"
$exitCodes = @()

# Test 1: Timing Attack Resistance
Write-Host "🔒 Test 1/4: Timing Attack Resistance..." -ForegroundColor Yellow
pytest tests/test_timing_attack_resistance.py -v --tb=short
if ($LASTEXITCODE -eq 0) { $exitCodes += 0 } else { $exitCodes += 1 }

Write-Host ""
Write-Host "🔒 Test 2/4: Backup Encryption..." -ForegroundColor Yellow
python scripts/test_backup_encryption.py
if ($LASTEXITCODE -eq 0) { $exitCodes += 0 } else { $exitCodes += 1 }

Write-Host ""
Write-Host "🔑 Test 3/4: Password Migration..." -ForegroundColor Yellow
python scripts/test_password_migration.py
if ($LASTEXITCODE -eq 0) { $exitCodes += 0 } else { $exitCodes += 1 }

Write-Host ""
Write-Host "🔑 Test 4/4: API Keys Encryption..." -ForegroundColor Yellow
python scripts/test_api_keys.py
if ($LASTEXITCODE -eq 0) { $exitCodes += 0 } else { $exitCodes += 1 }

Write-Host ""
Write-Host "====================================" -ForegroundColor Cyan
Write-Host "📊 RISULTATI FINALI:" -ForegroundColor Cyan
Write-Host "====================================" -ForegroundColor Cyan

$testNames = @("Timing Attack Resistance", "Backup Encryption", "Password Migration", "API Keys Encryption")
for ($i = 0; $i -lt $exitCodes.Length; $i++) {
    if ($exitCodes[$i] -eq 0) {
        Write-Host "✅ $($testNames[$i]): PASS" -ForegroundColor Green
    } else {
        Write-Host "❌ $($testNames[$i]): FAIL" -ForegroundColor Red
    }
}

Write-Host ""

$totalFailures = ($exitCodes | Measure-Object -Sum).Sum

if ($totalFailures -eq 0) {
    Write-Host "🎉 TUTTI I TEST PASSATI! PRONTO PER DEPLOY!" -ForegroundColor Green
    exit 0
} else {
    Write-Host "💥 ALCUNI TEST FALLITI! VERIFICA GLI ERRORI SOPRA." -ForegroundColor Red
    exit 1
}
