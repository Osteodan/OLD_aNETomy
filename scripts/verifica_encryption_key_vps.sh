#!/bin/bash
# Verifica se ENCRYPTION_KEY è configurata sulla VPS (senza mostrare il valore).
# Esegui dalla root del progetto: bash scripts/verifica_encryption_key_vps.sh

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"

echo "=== Verifica ENCRYPTION_KEY (root: $ROOT) ==="
echo ""

# 1. Variabile d'ambiente
if [ -n "$ENCRYPTION_KEY" ]; then
    echo "[OK] ENCRYPTION_KEY è impostata (variabile d'ambiente)"
    echo "     Lunghezza: ${#ENCRYPTION_KEY} caratteri"
else
    echo "[--] ENCRYPTION_KEY non trovata nelle variabili d'ambiente"
fi

# 2. File .env
if [ -f ".env" ]; then
    if grep -q "ENCRYPTION_KEY" .env 2>/dev/null; then
        echo "[OK] .env esiste e contiene ENCRYPTION_KEY"
    else
        echo "[--] .env esiste ma non contiene ENCRYPTION_KEY"
    fi
else
    echo "[--] File .env non trovato"
fi

# 3. .streamlit/secrets.toml
if [ -f ".streamlit/secrets.toml" ]; then
    if grep -q "ENCRYPTION_KEY" .streamlit/secrets.toml 2>/dev/null; then
        echo "[OK] .streamlit/secrets.toml esiste e contiene ENCRYPTION_KEY"
    else
        echo "[--] .streamlit/secrets.toml esiste ma non contiene ENCRYPTION_KEY"
    fi
else
    echo "[--] File .streamlit/secrets.toml non trovato"
fi

echo ""
# Riassunto
if [ -n "$ENCRYPTION_KEY" ] || { [ -f ".env" ] && grep -q "ENCRYPTION_KEY" .env 2>/dev/null; } || { [ -f ".streamlit/secrets.toml" ] && grep -q "ENCRYPTION_KEY" .streamlit/secrets.toml 2>/dev/null; }; then
    echo ">>> Risultato: ENCRYPTION_KEY risulta configurata (almeno in una fonte)."
    echo "    Per il backup periodico (cron) assicurati che lo script carichi la chiave:"
    echo "    es. in crontab: caricare .env prima di python (es. 'source .env' o 'set -a; . .env; set +a')."
else
    echo ">>> Risultato: ENCRYPTION_KEY NON trovata."
    echo "    Configurala con: python tools/setup_encryption_key.py"
    echo "    oppure crea .env con riga: ENCRYPTION_KEY=\"chiave_fernet_base64\""
    exit 1
fi
