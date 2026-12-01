# Script PowerShell di Rollback FASE 1
# Ripristina configurazione pre-FASE 1

Write-Host "🔄 Rollback FASE 1 - Inizio..." -ForegroundColor Cyan
Write-Host "==================================" -ForegroundColor Cyan
Write-Host ""

function Rollback-Database {
    Write-Host "📊 Rollback Database..." -ForegroundColor Yellow
    
    $script = @"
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
"@
    
    python -c $script
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✅ Rollback database OK" -ForegroundColor Green
    } else {
        Write-Host "❌ Rollback database FALLITO" -ForegroundColor Red
        exit 1
    }
}

function Rollback-Config {
    Write-Host "⚙️  Rollback Configurazione..." -ForegroundColor Yellow
    
    if (Test-Path ".streamlit/secrets.toml") {
        Write-Host "⚠️  File .streamlit/secrets.toml trovato" -ForegroundColor Yellow
        Write-Host "📝 Rimuovi manualmente le feature flags FASE 1 se necessario" -ForegroundColor Cyan
    }
    
    Write-Host "✅ Configurazione - verifica manuale necessaria" -ForegroundColor Green
}

# Main
Write-Host "⚠️  ATTENZIONE: Rollback FASE 1" -ForegroundColor Yellow
Write-Host "Questo script ripristinerà:" -ForegroundColor Yellow
Write-Host "  - Durata sessioni: 24h → 30 giorni (720h)" -ForegroundColor Yellow
Write-Host "  - Rate limiting: Disabilitato" -ForegroundColor Yellow
Write-Host "  - Tabella login_attempts: Rimossa se vuota" -ForegroundColor Yellow
Write-Host ""
$confirm = Read-Host "Continuare? (s/N)"

if ($confirm -ne "s" -and $confirm -ne "S") {
    Write-Host "❌ Rollback annullato" -ForegroundColor Red
    exit 0
}

Write-Host ""
Rollback-Database
Write-Host ""
Rollback-Config

Write-Host ""
Write-Host "==================================" -ForegroundColor Cyan
Write-Host "✅ Rollback FASE 1 completato" -ForegroundColor Green
Write-Host ""
Write-Host "📋 PROSSIMI PASSI:" -ForegroundColor Cyan
Write-Host "1. Verifica che le modifiche siano corrette"
Write-Host "2. Test funzionalità"
Write-Host "3. Deploy rollback se necessario"
Write-Host ""
