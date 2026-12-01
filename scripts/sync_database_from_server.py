"""
Script per sincronizzare i dati da anetomy_database_server.db 
a data/anetomy_database.db mantenendo le colonne aggiuntive del locale.

Questo script:
1. Fa un backup del database locale
2. Copia tutti i dati dal server al database locale
3. Mantiene le colonne aggiuntive del database locale
"""
import sqlite3
import shutil
import os
from datetime import datetime
from pathlib import Path

def backup_database(db_path, backup_dir="backups"):
    """Crea un backup del database"""
    if not os.path.exists(db_path):
        return None
    
    backup_dir_path = Path(backup_dir)
    backup_dir_path.mkdir(exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"anetomy_database_backup_{timestamp}.db"
    backup_path = backup_dir_path / backup_name
    
    shutil.copy2(db_path, backup_path)
    print(f"[BACKUP] Creato backup: {backup_path}")
    return str(backup_path)

def get_table_columns(cursor, table_name):
    """Ottiene l'elenco delle colonne di una tabella"""
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {col[1]: col for col in cursor.fetchall()}

def get_common_columns(server_cols, local_cols):
    """Trova le colonne comuni tra server e locale"""
    server_col_names = set(server_cols.keys())
    local_col_names = set(local_cols.keys())
    return server_col_names & local_col_names

def copy_table_data(server_conn, local_conn, table_name, server_cols, local_cols):
    """Copia i dati di una tabella dal server al locale"""
    server_cursor = server_conn.cursor()
    local_cursor = local_conn.cursor()
    
    # Ottieni colonne comuni
    common_cols = get_common_columns(server_cols, local_cols)
    
    if not common_cols:
        print(f"  [SKIP] {table_name}: nessuna colonna comune")
        return 0
    
    # Costruisci query SELECT dal server (solo colonne comuni)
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
        
        # Leggi i dati dal server
        server_cursor.execute(select_query)
        rows = server_cursor.fetchall()
        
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

def sync_databases(server_db_path, local_db_path):
    """Sincronizza i dati dal server al database locale"""
    
    print("=" * 70)
    print("SINCRONIZZAZIONE DATABASE")
    print("=" * 70)
    print(f"\nDatabase server: {server_db_path}")
    print(f"Database locale: {local_db_path}")
    
    # Verifica esistenza file
    if not os.path.exists(server_db_path):
        print(f"\n[ERRORE] {server_db_path} non trovato!")
        return False
    
    if not os.path.exists(local_db_path):
        print(f"\n[ERRORE] {local_db_path} non trovato!")
        return False
    
    # Crea backup del database locale
    print("\n" + "-" * 70)
    print("CREAZIONE BACKUP")
    print("-" * 70)
    backup_path = backup_database(local_db_path)
    if not backup_path:
        print("[ERRORE] Impossibile creare backup!")
        return False
    
    # Connetti ai database
    print("\n" + "-" * 70)
    print("CONNESSIONE AI DATABASE")
    print("-" * 70)
    try:
        server_conn = sqlite3.connect(server_db_path)
        server_conn.row_factory = sqlite3.Row
        server_cursor = server_conn.cursor()
        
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
    server_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [row[0] for row in server_cursor.fetchall()]
    
    print(f"\nTrovate {len(tables)} tabelle da sincronizzare")
    
    # Ordina le tabelle per gestire le dipendenze (tabelle base prima)
    # Le tabelle con foreign keys dovrebbero essere dopo quelle referenziate
    priority_tables = ['utenti', 'pazienti', 'colloqui', 'analisi']
    sorted_tables = []
    remaining_tables = []
    
    for table in tables:
        if table in priority_tables:
            sorted_tables.append(table)
        else:
            remaining_tables.append(table)
    
    sorted_tables.extend(remaining_tables)
    
    # Sincronizza ogni tabella
    print("\n" + "-" * 70)
    print("SINCRONIZZAZIONE DATI")
    print("-" * 70)
    
    total_rows = 0
    for table in sorted_tables:
        # Ottieni colonne di entrambe le tabelle
        server_cols = get_table_columns(server_cursor, table)
        local_cols = get_table_columns(local_cursor, table)
        
        if not server_cols:
            print(f"  [SKIP] {table}: non esiste nel server")
            continue
        
        if not local_cols:
            print(f"  [SKIP] {table}: non esiste nel locale")
            continue
        
        rows_copied = copy_table_data(server_conn, local_conn, table, server_cols, local_cols)
        total_rows += rows_copied
    
    # Riabilita foreign keys
    local_cursor.execute("PRAGMA foreign_keys=ON")
    local_conn.commit()
    
    # Chiudi connessioni
    server_conn.close()
    local_conn.close()
    
    print("\n" + "=" * 70)
    print("SINCRONIZZAZIONE COMPLETATA")
    print("=" * 70)
    print(f"\nTotale righe copiate: {total_rows}")
    print(f"Backup salvato in: {backup_path}")
    print(f"\n[OK] Database locale aggiornato con successo!")
    
    return True

def main():
    import sys
    
    server_db = "anetomy_database_server.db"
    local_db = "data/anetomy_database.db"
    
    # Modalità non interattiva se --yes è passato come argomento
    auto_confirm = '--yes' in sys.argv or '-y' in sys.argv
    
    # Conferma
    print("\n" + "=" * 70)
    print("ATTENZIONE: Questa operazione sovrascrivera i dati nel database locale")
    print("=" * 70)
    print(f"\nDatabase server: {server_db}")
    print(f"Database locale: {local_db}")
    print("\nUn backup del database locale verra' creato automaticamente.")
    
    if not auto_confirm:
        try:
            response = input("\nProcedere con la sincronizzazione? (s/n): ")
            if response.lower() != 's':
                print("\n[ANNULLATO] Operazione annullata dall'utente")
                return
        except (EOFError, KeyboardInterrupt):
            print("\n[ANNULLATO] Operazione annullata")
            return
    else:
        print("\n[INFO] Modalita non interattiva: procedo automaticamente...")
    
    success = sync_databases(server_db, local_db)
    
    if success:
        print("\n" + "=" * 70)
        print("PROSSIMI PASSI")
        print("=" * 70)
        print("\n1. Verifica che i dati siano stati copiati correttamente")
        print("2. Testa l'applicazione per assicurarti che tutto funzioni")
        print("3. Se tutto e' OK, puoi sostituire anetomy_database_server.db")
        print("   con il database locale aggiornato")
    else:
        print("\n[ERRORE] La sincronizzazione e' fallita. Ripristina il backup se necessario.")

if __name__ == "__main__":
    main()
