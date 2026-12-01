#!/bin/bash
# Script per eseguire tutti i test critici FASE 0
# Uso: bash scripts/run_all_tests.sh

echo "🚀 FASE 0 - TEST CRITICI PRE-DEPLOY"
echo "===================================="
echo ""

# Test 1: Timing Attack Resistance
echo "🔒 Test 1/4: Timing Attack Resistance..."
pytest tests/test_timing_attack_resistance.py -v --tb=short
TIMING_EXIT=$?

echo ""
echo "🔒 Test 2/4: Backup Encryption..."
python scripts/test_backup_encryption.py
BACKUP_EXIT=$?

echo ""
echo "🔑 Test 3/4: Password Migration..."
python scripts/test_password_migration.py
PASSWORD_EXIT=$?

echo ""
echo "🔑 Test 4/4: API Keys Encryption..."
python scripts/test_api_keys.py
APIKEYS_EXIT=$?

echo ""
echo "===================================="
echo "📊 RISULTATI FINALI:"
echo "===================================="

if [ $TIMING_EXIT -eq 0 ]; then
    echo "✅ Timing Attack Resistance: PASS"
else
    echo "❌ Timing Attack Resistance: FAIL"
fi

if [ $BACKUP_EXIT -eq 0 ]; then
    echo "✅ Backup Encryption: PASS"
else
    echo "❌ Backup Encryption: FAIL"
fi

if [ $PASSWORD_EXIT -eq 0 ]; then
    echo "✅ Password Migration: PASS"
else
    echo "❌ Password Migration: FAIL"
fi

if [ $APIKEYS_EXIT -eq 0 ]; then
    echo "✅ API Keys Encryption: PASS"
else
    echo "❌ API Keys Encryption: FAIL"
fi

echo ""

# Exit code combinato
TOTAL_EXIT=$((TIMING_EXIT + BACKUP_EXIT + PASSWORD_EXIT + APIKEYS_EXIT))

if [ $TOTAL_EXIT -eq 0 ]; then
    echo "🎉 TUTTI I TEST PASSATI! PRONTO PER DEPLOY!"
    exit 0
else
    echo "💥 ALCUNI TEST FALLITI! VERIFICA GLI ERRORI SOPRA."
    exit 1
fi
