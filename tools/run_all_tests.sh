#!/bin/bash
# Script per eseguire tutti i test critici FASE 0
# Uso: bash tools/run_all_tests.sh

echo "🚀 FASE 0 - TEST CRITICI PRE-DEPLOY"
echo "===================================="
echo ""

# Test 1: Timing Attack Resistance
echo "🔒 Test 1/2: Timing Attack Resistance..."
pytest tests/test_timing_attack_resistance.py -v --tb=short
TIMING_EXIT=$?

echo ""
echo "🔒 Test 2/2: Backup Encryption..."
python tools/test_backup_encryption.py
BACKUP_EXIT=$?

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

echo ""

# Exit code combinato
TOTAL_EXIT=$((TIMING_EXIT + BACKUP_EXIT))

if [ $TOTAL_EXIT -eq 0 ]; then
    echo "🎉 TUTTI I TEST PASSATI! PRONTO PER DEPLOY!"
    exit 0
else
    echo "💥 ALCUNI TEST FALLITI! VERIFICA GLI ERRORI SOPRA."
    exit 1
fi
