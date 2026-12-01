"""
Script per verificare quale database è attivo sulla VPS
Eseguire questo script sulla VPS per vedere quale database viene utilizzato
"""
import sqlite3
import os
from pathlib import Path

# Importa la configurazione
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.config import Config

print("=" * 70)
print("VERIFICA DATABASE ATTIVO SULLA VPS")
print("=" * 70)
print()

# Verifica quale database è configurato
print(f"Database configurato in Config.DB_PATH:")
print(f"  {Config.DB_PATH}")
print()

# Verifica esistenza file
project_root = Path(__file__).parent.parent
db_root = project_root / "anetomy_database.db"
db_data = project_root / "data" / "anetomy_database.db"

root_exists = db_root.exists()
data_exists = db_data.exists()

print("Esistenza file:")
print(f"  Database ROOT: {db_root}")
print(f"    Esiste: {root_exists}")
if root_exists:
    try:
        size = os.path.getsize(db_root)
        print(f"    Dimensione: {size:,} bytes ({size/1024/1024:.2f} MB)")
    except:
        pass

print(f"  Database DATA/: {db_data}")
print(f"    Esiste: {data_exists}")
if data_exists:
    try:
        size = os.path.getsize(db_data)
        print(f"    Dimensione: {size:,} bytes ({size/1024/1024:.2f} MB)")
    except:
        pass
print()

# Confronta contenuti
if root_exists:
    try:
        conn1 = sqlite3.connect(str(db_root))
        c1 = conn1.cursor()
        c1.execute('SELECT COUNT(*) FROM utenti')
        utenti_root = c1.fetchone()[0]
        c1.execute('SELECT COUNT(*) FROM pazienti')
        pazienti_root = c1.fetchone()[0]
        conn1.close()
        print(f"Database ROOT contiene:")
        print(f"  Utenti: {utenti_root}")
        print(f"  Pazienti: {pazienti_root}")
    except Exception as e:
        print(f"  Errore leggendo database ROOT: {e}")
        utenti_root = None
        pazienti_root = None
else:
    utenti_root = None
    pazienti_root = None

if data_exists:
    try:
        conn2 = sqlite3.connect(str(db_data))
        c2 = conn2.cursor()
        c2.execute('SELECT COUNT(*) FROM utenti')
        utenti_data = c2.fetchone()[0]
        c2.execute('SELECT COUNT(*) FROM pazienti')
        pazienti_data = c2.fetchone()[0]
        conn2.close()
        print(f"Database DATA/ contiene:")
        print(f"  Utenti: {utenti_data}")
        print(f"  Pazienti: {pazienti_data}")
    except Exception as e:
        print(f"  Errore leggendo database DATA/: {e}")
        utenti_data = None
        pazienti_data = None
else:
    utenti_data = None
    pazienti_data = None

print()
print("=" * 70)
print("RISULTATO")
print("=" * 70)
print()

# Determina quale è attivo (gestisce sia / che \ per Windows/Linux)
db_path_normalized = Config.DB_PATH.replace('\\', '/').lower()
if 'data/anetomy_database.db' in db_path_normalized:
    print("[ATTIVO] Database: data/anetomy_database.db")
    print("   (Priorita: database in data/ se esiste)")
    if data_exists:
        print(f"   Contiene: {utenti_data} utenti, {pazienti_data} pazienti")
elif db_path_normalized.endswith('anetomy_database.db'):
    print("[ATTIVO] Database: anetomy_database.db (root)")
    print("   (Fallback: database in root perche quello in data/ non esiste)")
    if root_exists:
        print(f"   Contiene: {utenti_root} utenti, {pazienti_root} pazienti")
else:
    print(f"[ATTIVO] Database: {Config.DB_PATH}")

print()
print("Database NON ATTIVO:")
if 'data/anetomy_database.db' in db_path_normalized and root_exists:
    print("  [NON USATO] anetomy_database.db (root) - presente ma non usato")
    print(f"     Contiene: {utenti_root} utenti, {pazienti_root} pazienti")
    print("     ATTENZIONE: Questo database non viene piu usato!")
elif db_path_normalized.endswith('anetomy_database.db') and 'data' not in db_path_normalized and data_exists:
    print("  [NON USATO] data/anetomy_database.db - presente ma non usato")
    print(f"     Contiene: {utenti_data} utenti, {pazienti_data} pazienti")

print()
print("=" * 70)
print("RACCOMANDAZIONE PER VPS")
print("=" * 70)
print()

if root_exists and data_exists:
    if 'data/anetomy_database.db' in db_path_normalized:
        print("[OK] Configurazione corretta: usa database in data/")
        print()
        print("Il database nella root e obsoleto e puo essere:")
        print("  1. Eliminato (se i dati sono gia in data/)")
        print("  2. Mantenuto come backup")
    else:
        print("[WARNING] ATTENZIONE: Sta usando il database nella root")
        print("   Dovresti usare quello in data/ per evitare conflitti")
        print()
        print("Soluzione:")
        print("  1. Assicurati che data/anetomy_database.db esista e contenga i dati")
        print("  2. Elimina o rinomina anetomy_database.db nella root")
        print("  3. Riavvia l'applicazione Streamlit")
elif root_exists and not data_exists:
    print("[INFO] Solo database nella root presente")
    print("   Questo e normale se hai appena caricato la versione")
    print("   Il database verra automaticamente usato")
elif not root_exists and data_exists:
    print("[OK] Solo database in data/ presente")
    print("   Configurazione ottimale!")
else:
    print("[WARNING] Nessun database trovato!")
    print("   L'applicazione creera un nuovo database in data/")

print()
print("=" * 70)
print("ISTRUZIONI PER VERIFICARE SULLA VPS")
print("=" * 70)
print()
print("1. Connettiti alla VPS via SSH")
print("2. Vai nella directory del progetto")
print("3. Esegui: python scripts/verifica_database_vps.py")
print()
print("Oppure verifica manualmente:")
print("  ls -lh anetomy_database.db")
print("  ls -lh data/anetomy_database.db")
print("  python -c \"from core.config import Config; print(Config.DB_PATH)\"")
