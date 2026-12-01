"""
Script per importare dati da un backup criptato nel database locale.
Decripta il backup e sincronizza i dati mantenendo le colonne aggiuntive del locale.

Uso:
    python scripts/import_from_encrypted_backup.py "percorso/backup.encrypted"
"""
import sqlite3
import shutil
import os
import sys
from datetime import datetime
from pathlib import Path

# Aggiungi il path del progetto
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.crypto_manager import CryptoManager

def decrypt_backup_file(encrypted_backup_path):
    """Decripta un file di backup criptato"""
    if not os.path.exists(encrypted_backup_path):
        print(f"[ERRORE] File non trovato: {encrypted_backup_path}")
        return None
    
    try:
        # Leggi il file criptato
        with open(encrypted_backup_path, 'rb') as f:
            encrypted_data = f.read()
        
        # Decripta
        print(f"[INFO] Decrittazione backup in corso...")
        decrypted_data = CryptoManager.decrypt_backup_file(encrypted_data)
        
        if decrypted_data is None:
            print("[ERRORE] Impossibile decriptare il backup. Verifica ENCRYPTION_KEY.")
            return None
        
        # Salva temporaneamente il backup decriptato
        temp_backup_path = encrypted_backup_path.replace('.encrypted', '_decrypted_temp.db')
        with open(temp_backup_path, 'wb') as f:
            f.write(decrypted_data)
        
        print(f"[OK] Backup decriptato salvato in: {temp_backup_path}")
        return temp_backup_path
        
    except Exception as e:
        print(f"[ERRORE] Errore durante la decrittazione: {e}")
        import traceback
        traceback.print_exc()
        return None

def get_table_columns(cursor, table_name):
    """Ottiene l'elenco delle colonne di una tabella"""
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {col[1]: col for col in cursor.fetchall()}

def get_common_columns(backup_cols, local_cols):
    """Trova le colonne comuni tra backup e locale"""
    backup_col_names = set(backup_cols.keys())
    local_col_names = set(local_cols.keys())
    return backup_col_names & local_col_names

def copy_table_data(backup_conn, local_conn, table_name, backup_cols, local_cols):
    """Copia i dati di una tabella dal backup al locale"""
    backup_cursor = backup_conn.cursor()
    local_cursor = local_conn.cursor()
    
    # Ottieni colonne comuni
    common_cols = get_common_columns(backup_cols, local_cols)
    
    if not common_cols:
        print(f"  [SKIP] {table_name}: nessuna colonna comune")
        return 0
    
    # Costruisci query SELECT dal backup (solo colonne comuni)
    common_cols_list = sorted(common_cols)
    select_query = f"SELECT {', '.join(common_cols_list)} FROM {table_name}"
    
    # Costruisci query INSERT/REPLACE nel locale
    # Usa tutte le colonne del locale
    all_local_cols = sorted(local_cols.keys())
    
    # Crea la lista di placeholder: ? per colonne comuni, NULL per colonne aggiuntive
    placeholders = []
    for col in all_local_cols:
        if col in common_cols:
            placeholders.append('?')
        else:
            # Per colonne aggiuntive, usa il valore di default o NULL
            col_info = local_cols[col]
            default = col_info[4]  # default value
            if default is not None and str(default).upper() != 'NULL':
                # Rimuovi parentesi e virgolette dal default se presente
                default_str = str(default).strip("'\"")
                placeholders.append(f"'{default_str}'")
            else:
                placeholders.append('NULL')
    
    insert_query = f"INSERT OR REPLACE INTO {table_name} ({', '.join(all_local_cols)}) VALUES ({', '.join(placeholders)})"
    
    try:
        # Svuota la tabella locale (se non è una tabella di sistema)
        if not table_name.startswith('sqlite_'):
            local_cursor.execute(f"DELETE FROM {table_name}")
        
        # Leggi i dati dal backup
        backup_cursor.execute(select_query)
        rows = backup_cursor.fetchall()
        
        # Inserisci i dati nel locale
        inserted = 0
        for row in rows:
            # Crea una tupla con i valori SOLO per le colonne comuni
            # Le colonne aggiuntive useranno i valori di default nella query
            values = []
            for col in common_cols_list:
                idx = common_cols_list.index(col)
                values.append(row[idx])
            
            local_cursor.execute(insert_query, tuple(values))
            inserted += 1
        
        local_conn.commit()
        print(f"  [OK] {table_name}: {inserted} righe copiate")
        return inserted
        
    except Exception as e:
        local_conn.rollback()
        print(f"  [ERRORE] {table_name}: {e}")
        import traceback
        print(f"  [DEBUG] Traceback: {traceback.format_exc()}")
        return 0

def backup_local_database(local_db_path, backup_dir="backups"):
    """Crea un backup del database locale prima dell'importazione"""
    if not os.path.exists(local_db_path):
        return None
    
    backup_dir_path = Path(backup_dir)
    backup_dir_path.mkdir(exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"anetomy_database_backup_before_import_{timestamp}.db"
    backup_path = backup_dir_path / backup_name
    
    shutil.copy2(local_db_path, backup_path)
    print(f"[BACKUP] Creato backup: {backup_path}")
    return str(backup_path)

def import_from_backup(encrypted_backup_path, local_db_path):
    """Importa i dati dal backup criptato nel database locale"""
    
    print("=" * 70)
    print("IMPORTAZIONE DATI DA BACKUP CRIPTATO")
    print("=" * 70)
    print(f"\nBackup criptato: {encrypted_backup_path}")
    print(f"Database locale: {local_db_path}")
    
    # Verifica esistenza file
    if not os.path.exists(encrypted_backup_path):
        print(f"\n[ERRORE] {encrypted_backup_path} non trovato!")
        return False
    
    if not os.path.exists(local_db_path):
        print(f"\n[ERRORE] {local_db_path} non trovato!")
        return False
    
    # Crea backup del database locale
    print("\n" + "-" * 70)
    print("CREAZIONE BACKUP")
    print("-" * 70)
    backup_path = backup_local_database(local_db_path)
    if not backup_path:
        print("[ERRORE] Impossibile creare backup!")
        return False
    
    # Decripta il backup
    print("\n" + "-" * 70)
    print("DECRITTAZIONE BACKUP")
    print("-" * 70)
    decrypted_backup_path = decrypt_backup_file(encrypted_backup_path)
    if not decrypted_backup_path:
        return False
    
    # Connetti ai database
    print("\n" + "-" * 70)
    print("CONNESSIONE AI DATABASE")
    print("-" * 70)
    try:
        backup_conn = sqlite3.connect(decrypted_backup_path)
        backup_conn.row_factory = sqlite3.Row
        backup_cursor = backup_conn.cursor()
        
        local_conn = sqlite3.connect(local_db_path)
        local_conn.row_factory = sqlite3.Row
        local_cursor = local_conn.cursor()
        
        # Disabilita temporaneamente foreign keys per evitare problemi
        local_cursor.execute("PRAGMA foreign_keys=OFF")
        local_conn.commit()
        
    except Exception as e:
        print(f"[ERRORE] Impossibile connettersi ai database: {e}")
        return False
    
    # Ottieni elenco tabelle (escludi tabelle di sistema)
    backup_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [row[0] for row in backup_cursor.fetchall()]
    
    print(f"\nTrovate {len(tables)} tabelle da importare")
    
    # Ordina le tabelle per gestire le dipendenze (tabelle base prima)
    priority_tables = ['utenti', 'pazienti', 'colloqui', 'analisi']
    sorted_tables = []
    remaining_tables = []
    
    for table in tables:
        if table in priority_tables:
            sorted_tables.append(table)
        else:
            remaining_tables.append(table)
    
    sorted_tables.extend(remaining_tables)
    
    # Importa ogni tabella
    print("\n" + "-" * 70)
    print("IMPORTAZIONE DATI")
    print("-" * 70)
    
    total_rows = 0
    for table in sorted_tables:
        # Ottieni colonne di entrambe le tabelle
        backup_cols = get_table_columns(backup_cursor, table)
        local_cols = get_table_columns(local_cursor, table)
        
        if not backup_cols:
            print(f"  [SKIP] {table}: non esiste nel backup")
            continue
        
        if not local_cols:
            print(f"  [SKIP] {table}: non esiste nel locale")
            continue
        
        rows_copied = copy_table_data(backup_conn, local_conn, table, backup_cols, local_cols)
        total_rows += rows_copied
    
    # Riabilita foreign keys
    local_cursor.execute("PRAGMA foreign_keys=ON")
    local_conn.commit()
    
    # Chiudi connessioni
    backup_conn.close()
    local_conn.close()
    
    # Rimuovi file temporaneo decriptato
    try:
        if os.path.exists(decrypted_backup_path):
            os.remove(decrypted_backup_path)
            print(f"\n[INFO] File temporaneo rimosso: {decrypted_backup_path}")
    except Exception as e:
        print(f"[WARNING] Impossibile rimuovere file temporaneo: {e}")
    
    print("\n" + "=" * 70)
    print("IMPORTAZIONE COMPLETATA")
    print("=" * 70)
    print(f"\nTotale righe importate: {total_rows}")
    print(f"Backup salvato in: {backup_path}")
    print(f"\n[OK] Database locale aggiornato con successo!")
    
    return True

def main():
    # Percorso del backup dalla riga di comando o default
    if len(sys.argv) > 1:
        encrypted_backup_path = sys.argv[1]
    else:
        # Usa path normalizzato per evitare problemi con backslash
        encrypted_backup_path = os.path.normpath(r"C:\Users\sfeno\Downloads\anetomy_backup_20260122_195743_completo.db.encrypted")
    
    local_db = "data/anetomy_database.db"
    
    # Conferma
    print("\n" + "=" * 70)
    print("ATTENZIONE: Questa operazione sovrascrivera i dati nel database locale")
    print("=" * 70)
    print(f"\nBackup criptato: {encrypted_backup_path}")
    print(f"Database locale: {local_db}")
    print("\nUn backup del database locale verra' creato automaticamente.")
    
    # Modalità non interattiva se --yes è passato
    auto_confirm = '--yes' in sys.argv or '-y' in sys.argv
    
    if not auto_confirm:
        try:
            response = input("\nProcedere con l'importazione? (s/n): ")
            if response.lower() != 's':
                print("\n[ANNULLATO] Operazione annullata dall'utente")
                return
        except (EOFError, KeyboardInterrupt):
            print("\n[ANNULLATO] Operazione annullata")
            return
    else:
        print("\n[INFO] Modalita non interattiva: procedo automaticamente...")
    
    success = import_from_backup(encrypted_backup_path, local_db)
    
    if success:
        print("\n" + "=" * 70)
        print("PROSSIMI PASSI")
        print("=" * 70)
        print("\n1. Verifica che i dati siano stati importati correttamente")
        print("2. Testa l'applicazione per assicurarti che tutto funzioni")
        print("3. Il database locale ora contiene i dati del backup criptato")
    else:
        print("\n[ERRORE] L'importazione e' fallita. Ripristina il backup se necessario.")

if __name__ == "__main__":
    main()
