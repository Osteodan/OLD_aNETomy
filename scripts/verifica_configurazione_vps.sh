#!/bin/bash
# Script di verifica configurazione VPS per upload file 200MB
# Eseguire sulla VPS con: bash scripts/verifica_configurazione_vps.sh

echo "=========================================="
echo "VERIFICA CONFIGURAZIONE VPS - UPLOAD 200MB"
echo "=========================================="
echo ""

# Colori per output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Verifica Nginx
echo "1. Verifica Nginx..."
if systemctl is-active --quiet nginx; then
    echo -e "${GREEN}✓ Nginx è attivo${NC}"
    
    # Verifica configurazione
    if sudo nginx -t 2>&1 | grep -q "successful"; then
        echo -e "${GREEN}✓ Configurazione Nginx valida${NC}"
    else
        echo -e "${RED}✗ Errore nella configurazione Nginx${NC}"
        sudo nginx -t
    fi
    
    # Verifica client_max_body_size
    if grep -r "client_max_body_size" /etc/nginx/ 2>/dev/null | grep -q "200M\|200m"; then
        echo -e "${GREEN}✓ client_max_body_size configurato a 200MB${NC}"
        grep -r "client_max_body_size" /etc/nginx/ 2>/dev/null | head -1
    else
        echo -e "${YELLOW}⚠ client_max_body_size non trovato o non configurato a 200MB${NC}"
        echo "  Aggiungi 'client_max_body_size 200M;' nella configurazione Nginx"
    fi
else
    echo -e "${YELLOW}⚠ Nginx non è attivo${NC}"
fi

echo ""

# Verifica Apache
echo "2. Verifica Apache..."
if systemctl is-active --quiet apache2 || systemctl is-active --quiet httpd; then
    if systemctl is-active --quiet apache2; then
        APACHE_SERVICE="apache2"
        APACHE_CONF="/etc/apache2/apache2.conf"
    else
        APACHE_SERVICE="httpd"
        APACHE_CONF="/etc/httpd/conf/httpd.conf"
    fi
    
    echo -e "${GREEN}✓ Apache ($APACHE_SERVICE) è attivo${NC}"
    
    # Verifica configurazione
    if [ "$APACHE_SERVICE" = "apache2" ]; then
        if sudo apache2ctl configtest 2>&1 | grep -q "Syntax OK"; then
            echo -e "${GREEN}✓ Configurazione Apache valida${NC}"
        else
            echo -e "${RED}✗ Errore nella configurazione Apache${NC}"
            sudo apache2ctl configtest
        fi
    else
        if sudo httpd -t 2>&1 | grep -q "Syntax OK"; then
            echo -e "${GREEN}✓ Configurazione Apache valida${NC}"
        else
            echo -e "${RED}✗ Errore nella configurazione Apache${NC}"
            sudo httpd -t
        fi
    fi
    
    # Verifica LimitRequestBody
    if grep -q "LimitRequestBody.*209715200\|LimitRequestBody.*200" "$APACHE_CONF" 2>/dev/null; then
        echo -e "${GREEN}✓ LimitRequestBody configurato a 200MB${NC}"
        grep "LimitRequestBody" "$APACHE_CONF" 2>/dev/null | head -1
    else
        echo -e "${YELLOW}⚠ LimitRequestBody non trovato o non configurato a 200MB${NC}"
        echo "  Aggiungi 'LimitRequestBody 209715200' in $APACHE_CONF"
    fi
else
    echo -e "${YELLOW}⚠ Apache non è attivo${NC}"
fi

echo ""

# Verifica Streamlit config
echo "3. Verifica configurazione Streamlit..."
if [ -f ".streamlit/config.toml" ]; then
    echo -e "${GREEN}✓ File .streamlit/config.toml trovato${NC}"
    
    if grep -q "maxUploadSize.*200" .streamlit/config.toml; then
        echo -e "${GREEN}✓ maxUploadSize configurato a 200MB${NC}"
        grep "maxUploadSize" .streamlit/config.toml
    else
        echo -e "${RED}✗ maxUploadSize non configurato a 200MB${NC}"
    fi
    
    if grep -q "maxMessageSize.*200" .streamlit/config.toml; then
        echo -e "${GREEN}✓ maxMessageSize configurato a 200MB${NC}"
        grep "maxMessageSize" .streamlit/config.toml
    else
        echo -e "${YELLOW}⚠ maxMessageSize non configurato${NC}"
    fi
else
    echo -e "${RED}✗ File .streamlit/config.toml non trovato${NC}"
    echo "  Crea il file con la configurazione corretta"
fi

echo ""

# Verifica Streamlit in esecuzione
echo "4. Verifica Streamlit in esecuzione..."
if pgrep -f "streamlit" > /dev/null; then
    echo -e "${GREEN}✓ Streamlit è in esecuzione${NC}"
    ps aux | grep streamlit | grep -v grep | head -1
else
    echo -e "${YELLOW}⚠ Streamlit non sembra essere in esecuzione${NC}"
fi

echo ""
echo "=========================================="
echo "RIEPILOGO"
echo "=========================================="
echo ""
echo "Per risolvere l'errore 413, assicurati che:"
echo "1. Il web server (Nginx/Apache) abbia client_max_body_size/LimitRequestBody = 200MB"
echo "2. Streamlit abbia maxUploadSize = 200 nel config.toml"
echo "3. Tutti i servizi siano riavviati dopo le modifiche"
echo ""
echo "Vedi docs/GUIDA_CONFIGURAZIONE_VPS_SSH.md per istruzioni dettagliate"
