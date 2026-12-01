"""
Script per verificare quale database è attivo e confrontare i contenuti
"""
import sqlite3
import os
from pathlib import Path

# Importa la configurazione
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.config import Config

print("=" * 70)
print("VERIFICA DATABASE ATTIVO")
print("=" * 70)
print()

# Verifica quale database è configurato
print(f"Database configurato in Config.DB_PATH:")
print(f"  {Config.DB_PATH}")
print()

# Verifica esistenza file
db_root = "anetomy_database.db"
db_data = "data/anetomy_database.db"

root_exists = os.path.exists(db_root)
data_exists = os.path.exists(db_data)

print("Esistenza file:")
print(f"  Database ROOT: {db_root}")
print(f"    Esiste: {root_exists}")
print(f"  Database DATA/: {db_data}")
print(f"    Esiste: {data_exists}")
print()

# Confronta contenuti
if root_exists:
    try:
        conn1 = sqlite3.connect(db_root)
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
        conn2 = sqlite3.connect(db_data)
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

# Determina quale è attivo (gestisce sia / che \ per Windows)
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
    print("     Suggerimento: Puoi eliminarlo o mantenerlo come backup")
elif db_path_normalized.endswith('anetomy_database.db') and 'data' not in db_path_normalized and data_exists:
    print("  [NON USATO] data/anetomy_database.db - presente ma non usato")
    print(f"     Contiene: {utenti_data} utenti, {pazienti_data} pazienti")

print()
print("=" * 70)
print("RACCOMANDAZIONE")
print("=" * 70)
print()

if root_exists and data_exists:
    if 'data/anetomy_database.db' in db_path_normalized:
        print("[OK] Configurazione corretta: usa database in data/")
        print()
        print("Il database nella root e obsoleto e puo essere:")
        print("  1. Eliminato (se i dati sono gia in data/)")
        print("  2. Mantenuto come backup")
        print()
        print("IMPORTANTE: Assicurati che i dati importanti siano in data/")
        print("   prima di eliminare quello nella root!")
    else:
        print("[WARNING] ATTENZIONE: Sta usando il database nella root")
        print("   Dovresti usare quello in data/ per evitare conflitti OneDrive")
        print()
        print("Soluzione: Elimina o rinomina il database nella root")
        print("   cosi verra usato automaticamente quello in data/")
