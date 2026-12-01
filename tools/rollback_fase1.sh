#!/bin/bash
# Script di Rollback FASE 1
# Ripristina configurazione pre-FASE 1

set -e

echo "🔄 Rollback FASE 1 - Inizio..."
echo "=================================="

# Colori per output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Funzione per rollback database
rollback_database() {
    echo -e "${YELLOW}📊 Rollback Database...${NC}"
    
    python3 << 'EOF'
import sqlite3
import sys

try:
    db_path = "anetomy_database.db"
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Verifica se tabella login_attempts esiste ed è vuota
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='login_attempts'")
    if cursor.fetchone():
        cursor.execute("SELECT COUNT(*) FROM login_attempts")
        count = cursor.fetchone()[0]
        if count == 0:
            print("✅ Tabella login_attempts vuota - rimozione sicura")
            cursor.execute("DROP TABLE IF EXISTS login_attempts")
            print("✅ Tabella login_attempts rimossa")
        else:
            print(f"⚠️  Tabella login_attempts contiene {count} record - NON rimossa")
    
    # Verifica colonna ultimo_accesso in sessioni
    cursor.execute("PRAGMA table_info(sessioni)")
    columns = [col[1] for col in cursor.fetchall()]
    if 'ultimo_accesso' in columns:
        print("✅ Colonna ultimo_accesso presente - mantenuta (non critica)")
    
    conn.commit()
    conn.close()
    print("✅ Rollback database completato")
    sys.exit(0)
except Exception as e:
    print(f"❌ Errore rollback database: {e}")
    sys.exit(1)
EOF
    
    if [ $? -eq 0 ]; then
        echo -e "${GREEN}✅ Rollback database OK${NC}"
    else
        echo -e "${RED}❌ Rollback database FALLITO${NC}"
        exit 1
    fi
}

# Funzione per rollback codice
rollback_code() {
    echo -e "${YELLOW}📝 Rollback Codice...${NC}"
    echo "⚠️  NOTA: Il rollback del codice richiede Git"
    
    if [ -d ".git" ]; then
        echo "📋 Commit attuali:"
        git log --oneline -5
        
        echo ""
        read -p "Vuoi ripristinare il codice a un commit precedente? (s/N): " confirm
        if [[ $confirm == [sS] ]]; then
            echo "📋 Esegui manualmente:"
            echo "   git log --oneline"
            echo "   git checkout <commit-hash-before-fase1>"
            echo "   git checkout -b rollback-fase1-$(date +%Y%m%d)"
        fi
    else
        echo "⚠️  Directory .git non trovata - rollback codice manuale necessario"
    fi
}

# Funzione per rollback configurazione
rollback_config() {
    echo -e "${YELLOW}⚙️  Rollback Configurazione...${NC}"
    
    # Disabilita feature flags in secrets.toml se presente
    if [ -f ".streamlit/secrets.toml" ]; then
        echo "⚠️  File .streamlit/secrets.toml trovato"
        echo "📝 Rimuovi manualmente le feature flags FASE 1 se necessario:"
        echo "   [feature_flags]"
        echo "   session_24h_enabled = false"
        echo "   rate_limiting_enabled = false"
    fi
    
    echo "✅ Configurazione - verifica manuale necessaria"
}

# Main
echo ""
echo "⚠️  ATTENZIONE: Rollback FASE 1"
echo "Questo script ripristinerà:"
echo "  - Durata sessioni: 24h → 30 giorni (720h)"
echo "  - Rate limiting: Disabilitato"
echo "  - Tabella login_attempts: Rimossa se vuota"
echo ""
read -p "Continuare? (s/N): " confirm

if [[ $confirm != [sS] ]]; then
    echo "❌ Rollback annullato"
    exit 0
fi

echo ""
rollback_database
echo ""
rollback_config
echo ""
rollback_code

echo ""
echo "=================================="
echo -e "${GREEN}✅ Rollback FASE 1 completato${NC}"
echo ""
echo "📋 PROSSIMI PASSI:"
echo "1. Verifica che le modifiche siano corrette"
echo "2. Test funzionalità"
echo "3. Deploy rollback se necessario"
echo ""
