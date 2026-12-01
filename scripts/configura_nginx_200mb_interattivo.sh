#!/bin/bash

# Script interattivo per configurare Nginx per upload fino a 200MB
# Questo script ti guida passo-passo nella configurazione

set -e

echo "=========================================="
echo "Configurazione Nginx per Upload 200MB"
echo "Script Interattivo"
echo "=========================================="
echo ""

# Colori
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Verifica Nginx
if ! command -v nginx &> /dev/null; then
    echo -e "${RED}ERRORE: Nginx non è installato!${NC}"
    exit 1
fi

echo -e "${GREEN}[OK]${NC} Nginx trovato"
echo ""

# Trova file di configurazione
echo "Cercando file di configurazione Nginx..."
echo ""

# File principale
NGINX_CONF="/etc/nginx/nginx.conf"
if [ -f "$NGINX_CONF" ]; then
    echo "1. File principale: $NGINX_CONF"
fi

# Siti disponibili
SITES_AVAILABLE="/etc/nginx/sites-available"
if [ -d "$SITES_AVAILABLE" ]; then
    echo "2. Directory sites-available: $SITES_AVAILABLE"
    echo "   File trovati:"
    ls -1 "$SITES_AVAILABLE" | sed 's/^/      - /'
fi

# Siti abilitati
SITES_ENABLED="/etc/nginx/sites-enabled"
if [ -d "$SITES_ENABLED" ]; then
    echo "3. Directory sites-enabled: $SITES_ENABLED"
    echo "   File trovati:"
    ls -1 "$SITES_ENABLED" | sed 's/^/      - /'
fi

echo ""
echo "Quale file vuoi configurare?"
echo "  1) File principale nginx.conf (raccomandato)"
echo "  2) File specifico in sites-available"
echo "  3) Tutti i file rilevanti (automatico)"
echo ""
read -p "Scegli (1/2/3): " scelta

case $scelta in
    1)
        CONFIG_FILE="$NGINX_CONF"
        ;;
    2)
        echo ""
        echo "Inserisci il nome del file (senza percorso):"
        read filename
        CONFIG_FILE="$SITES_AVAILABLE/$filename"
        if [ ! -f "$CONFIG_FILE" ]; then
            echo -e "${RED}ERRORE: File non trovato!${NC}"
            exit 1
        fi
        ;;
    3)
        CONFIG_FILE="all"
        ;;
    *)
        echo -e "${RED}Scelta non valida!${NC}"
        exit 1
        ;;
esac

echo ""
echo "=========================================="
echo "Applicazione modifiche"
echo "=========================================="
echo ""

if [ "$CONFIG_FILE" = "all" ]; then
    # Configura tutti i file
    FILES_TO_CONFIG=("$NGINX_CONF")
    
    if [ -d "$SITES_AVAILABLE" ]; then
        while IFS= read -r file; do
            FILES_TO_CONFIG+=("$SITES_AVAILABLE/$file")
        done < <(ls -1 "$SITES_AVAILABLE" 2>/dev/null || true)
    fi
    
    for file in "${FILES_TO_CONFIG[@]}"; do
        if [ -f "$file" ]; then
            echo "Configurando: $file"
            bash -c "$(cat <<'SCRIPT'
                FILE="$1"
                BACKUP="${FILE}.backup.$(date +%Y%m%d_%H%M%S)"
                cp "$FILE" "$BACKUP"
                
                # Aggiungi client_max_body_size se non presente
                if ! grep -q "client_max_body_size" "$FILE"; then
                    if grep -q "http {" "$FILE"; then
                        sed -i '/^[[:space:]]*http[[:space:]]*{/a\    client_max_body_size 200m;' "$FILE"
                    elif grep -q "server {" "$FILE"; then
                        sed -i '/^[[:space:]]*server[[:space:]]*{/a\    client_max_body_size 200m;' "$FILE"
                    fi
                fi
                
                # Aggiungi timeout
                if ! grep -q "client_body_timeout" "$FILE"; then
                    sed -i '/client_max_body_size/a\    client_body_timeout 300s;' "$FILE"
                fi
                
                if ! grep -q "proxy_read_timeout" "$FILE" && grep -q "proxy_pass" "$FILE"; then
                    sed -i '/proxy_pass/a\        proxy_read_timeout 300s;' "$FILE"
                fi
                
                echo -e "${GREEN}[OK]${NC} Configurato: $FILE"
                echo "   Backup: $BACKUP"
SCRIPT
            )" _ "$file"
            echo ""
        fi
    done
else
    # Configura un singolo file
    BACKUP="${CONFIG_FILE}.backup.$(date +%Y%m%d_%H%M%S)"
    cp "$CONFIG_FILE" "$BACKUP"
    echo -e "${GREEN}[OK]${NC} Backup creato: $BACKUP"
    echo ""
    
    # Mostra contenuto attuale
    echo "Contenuto attuale (prime 20 righe):"
    head -20 "$CONFIG_FILE" | cat -n
    echo ""
    
    # Applica modifiche
    if ! grep -q "client_max_body_size" "$CONFIG_FILE"; then
        if grep -q "http {" "$CONFIG_FILE"; then
            sed -i '/^[[:space:]]*http[[:space:]]*{/a\    client_max_body_size 200m;' "$CONFIG_FILE"
            echo -e "${GREEN}[OK]${NC} Aggiunto client_max_body_size"
        elif grep -q "server {" "$CONFIG_FILE"; then
            sed -i '/^[[:space:]]*server[[:space:]]*{/a\    client_max_body_size 200m;' "$CONFIG_FILE"
            echo -e "${GREEN}[OK]${NC} Aggiunto client_max_body_size"
        fi
    else
        echo -e "${YELLOW}[INFO]${NC} client_max_body_size già presente"
    fi
    
    if ! grep -q "client_body_timeout" "$CONFIG_FILE"; then
        sed -i '/client_max_body_size/a\    client_body_timeout 300s;' "$CONFIG_FILE"
        echo -e "${GREEN}[OK]${NC} Aggiunto client_body_timeout"
    fi
    
    if ! grep -q "proxy_read_timeout" "$CONFIG_FILE" && grep -q "proxy_pass" "$CONFIG_FILE"; then
        sed -i '/proxy_pass/a\        proxy_read_timeout 300s;' "$CONFIG_FILE"
        echo -e "${GREEN}[OK]${NC} Aggiunto proxy_read_timeout"
    fi
fi

echo ""
echo "=========================================="
echo "Verifica configurazione"
echo "=========================================="
echo ""

if nginx -t; then
    echo -e "${GREEN}[OK]${NC} Configurazione valida!"
    echo ""
    read -p "Vuoi ricaricare Nginx ora? (s/n): " reload
    if [ "$reload" = "s" ] || [ "$reload" = "S" ]; then
        systemctl reload nginx 2>/dev/null || service nginx reload 2>/dev/null
        echo -e "${GREEN}[OK]${NC} Nginx ricaricato!"
    else
        echo "Ricorda di eseguire: sudo systemctl reload nginx"
    fi
else
    echo -e "${RED}[ERRORE]${NC} Configurazione non valida!"
    echo "Ripristina il backup se necessario"
    exit 1
fi

echo ""
echo -e "${GREEN}✅ Configurazione completata!${NC}"
echo ""
