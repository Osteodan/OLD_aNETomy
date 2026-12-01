#!/bin/bash

# Script per configurare automaticamente Nginx per upload fino a 200MB
# Eseguire sulla VPS come root o con sudo

set -e  # Esce se c'è un errore

echo "=========================================="
echo "Configurazione Nginx per Upload 200MB"
echo "=========================================="
echo ""

# Colori per output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Verifica che Nginx sia installato
if ! command -v nginx &> /dev/null; then
    echo -e "${RED}ERRORE: Nginx non è installato!${NC}"
    echo "Installa Nginx con: sudo apt-get install nginx"
    exit 1
fi

echo -e "${GREEN}[OK]${NC} Nginx trovato"
echo ""

# Trova il file di configurazione principale
NGINX_CONF="/etc/nginx/nginx.conf"
if [ ! -f "$NGINX_CONF" ]; then
    echo -e "${RED}ERRORE: File di configurazione Nginx non trovato in $NGINX_CONF${NC}"
    exit 1
fi

echo -e "${GREEN}[OK]${NC} File di configurazione trovato: $NGINX_CONF"
echo ""

# Crea backup del file di configurazione
BACKUP_FILE="${NGINX_CONF}.backup.$(date +%Y%m%d_%H%M%S)"
cp "$NGINX_CONF" "$BACKUP_FILE"
echo -e "${GREEN}[OK]${NC} Backup creato: $BACKUP_FILE"
echo ""

# Verifica se le impostazioni sono già presenti
if grep -q "client_max_body_size 200m" "$NGINX_CONF"; then
    echo -e "${YELLOW}[INFO]${NC} client_max_body_size già configurato"
else
    # Aggiungi client_max_body_size nel blocco http
    if grep -q "http {" "$NGINX_CONF"; then
        # Cerca la riga dopo "http {" e aggiungi client_max_body_size
        sed -i '/^[[:space:]]*http[[:space:]]*{/a\    client_max_body_size 200m;' "$NGINX_CONF"
        echo -e "${GREEN}[OK]${NC} Aggiunto client_max_body_size 200m"
    else
        echo -e "${YELLOW}[WARNING]${NC} Blocco http non trovato nel formato atteso"
    fi
fi

# Aggiungi timeout se non presenti
if ! grep -q "client_body_timeout" "$NGINX_CONF"; then
    sed -i '/client_max_body_size/a\    client_body_timeout 300s;' "$NGINX_CONF"
    echo -e "${GREEN}[OK]${NC} Aggiunto client_body_timeout 300s"
fi

if ! grep -q "proxy_read_timeout" "$NGINX_CONF"; then
    sed -i '/client_body_timeout/a\    proxy_read_timeout 300s;' "$NGINX_CONF"
    echo -e "${GREEN}[OK]${NC} Aggiunto proxy_read_timeout 300s"
fi

echo ""

# Cerca file di configurazione per Streamlit nei siti disponibili
SITES_AVAILABLE="/etc/nginx/sites-available"
SITES_ENABLED="/etc/nginx/sites-enabled"

if [ -d "$SITES_AVAILABLE" ]; then
    echo "Cercando configurazioni Streamlit in $SITES_AVAILABLE..."
    
    # Trova file che potrebbero essere per Streamlit
    STREAMLIT_CONFIGS=$(find "$SITES_AVAILABLE" -type f \( -name "*streamlit*" -o -name "*default*" -o -name "*aiclinic*" -o -name "*anetomy*" \) 2>/dev/null || true)
    
    if [ -n "$STREAMLIT_CONFIGS" ]; then
        echo -e "${GREEN}[OK]${NC} Trovate configurazioni:"
        echo "$STREAMLIT_CONFIGS"
        echo ""
        
        for config_file in $STREAMLIT_CONFIGS; do
            echo "Configurando: $config_file"
            
            # Crea backup
            BACKUP_CONFIG="${config_file}.backup.$(date +%Y%m%d_%H%M%S)"
            cp "$config_file" "$BACKUP_CONFIG"
            echo -e "${GREEN}[OK]${NC} Backup: $BACKUP_CONFIG"
            
            # Aggiungi client_max_body_size nel blocco server se non presente
            if ! grep -q "client_max_body_size" "$config_file"; then
                if grep -q "server {" "$config_file"; then
                    sed -i '/^[[:space:]]*server[[:space:]]*{/a\    client_max_body_size 200m;' "$config_file"
                    echo -e "${GREEN}[OK]${NC} Aggiunto client_max_body_size in $config_file"
                fi
            fi
            
            # Aggiungi timeout nel blocco location proxy se presente
            if grep -q "location.*proxy_pass" "$config_file"; then
                if ! grep -q "proxy_read_timeout" "$config_file"; then
                    sed -i '/proxy_pass/a\        proxy_read_timeout 300s;' "$config_file"
                    echo -e "${GREEN}[OK]${NC} Aggiunto proxy_read_timeout in $config_file"
                fi
            fi
            
            echo ""
        done
    else
        echo -e "${YELLOW}[INFO]${NC} Nessuna configurazione specifica trovata in sites-available"
        echo "Le modifiche sono state applicate al file principale nginx.conf"
    fi
else
    echo -e "${YELLOW}[INFO]${NC} Directory sites-available non trovata"
    echo "Le modifiche sono state applicate al file principale nginx.conf"
fi

echo ""
echo "=========================================="
echo "Verifica configurazione"
echo "=========================================="
echo ""

# Testa la configurazione Nginx
if nginx -t; then
    echo -e "${GREEN}[OK]${NC} Configurazione Nginx valida!"
    echo ""
    echo "=========================================="
    echo "Riavvio Nginx"
    echo "=========================================="
    echo ""
    
    # Riavvia Nginx
    if systemctl reload nginx 2>/dev/null || service nginx reload 2>/dev/null; then
        echo -e "${GREEN}[OK]${NC} Nginx ricaricato con successo!"
    else
        echo -e "${YELLOW}[WARNING]${NC} Impossibile ricaricare Nginx automaticamente"
        echo "Esegui manualmente: sudo systemctl reload nginx"
    fi
else
    echo -e "${RED}[ERRORE]${NC} Configurazione Nginx non valida!"
    echo ""
    echo "Ripristinando backup..."
    cp "$BACKUP_FILE" "$NGINX_CONF"
    echo -e "${GREEN}[OK]${NC} Backup ripristinato"
    echo ""
    echo "Controlla gli errori sopra e riprova"
    exit 1
fi

echo ""
echo "=========================================="
echo "Configurazione completata!"
echo "=========================================="
echo ""
echo -e "${GREEN}✅ Nginx configurato per upload fino a 200MB${NC}"
echo ""
echo "Modifiche applicate:"
echo "  - client_max_body_size: 200m"
echo "  - client_body_timeout: 300s"
echo "  - proxy_read_timeout: 300s"
echo ""
echo "Backup salvati in:"
echo "  - $BACKUP_FILE"
if [ -n "$STREAMLIT_CONFIGS" ]; then
    for config_file in $STREAMLIT_CONFIGS; do
        echo "  - ${config_file}.backup.*"
    done
fi
echo ""
echo "Per verificare lo stato di Nginx:"
echo "  sudo systemctl status nginx"
echo ""
echo "Per vedere i log:"
echo "  sudo tail -f /var/log/nginx/error.log"
echo ""
