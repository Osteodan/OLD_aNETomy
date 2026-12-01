"""
Script per confrontare la struttura di anetomy_database_server.db 
con data/anetomy_database.db
"""
import sqlite3
import os

def get_database_schema(db_path):
    """Ottiene lo schema completo di un database SQLite"""
    if not os.path.exists(db_path):
        return None
    
    schema = {
        'tables': {},
        'indexes': [],
        'triggers': []
    }
    
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Ottieni tutte le tabelle
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
        tables = [row[0] for row in cursor.fetchall()]
        
        for table in tables:
            # Ottieni la struttura della tabella
            cursor.execute(f"PRAGMA table_info({table})")
            columns = cursor.fetchall()
            
            # Ottieni la CREATE TABLE statement
            cursor.execute(f"SELECT sql FROM sqlite_master WHERE type='table' AND name='{table}'")
            create_stmt = cursor.fetchone()
            
            schema['tables'][table] = {
                'columns': columns,
                'create_statement': create_stmt[0] if create_stmt else None
            }
        
        # Ottieni gli indici
        cursor.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")
        schema['indexes'] = cursor.fetchall()
        
        # Ottieni i trigger
        cursor.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL")
        schema['triggers'] = cursor.fetchall()
        
        conn.close()
        return schema
    except Exception as e:
        print(f"Errore leggendo {db_path}: {e}")
        return None

def compare_schemas(schema1, schema2, name1="Server DB", name2="Local DB"):
    """Confronta due schemi e restituisce le differenze"""
    differences = []
    
    if schema1 is None:
        differences.append(f"{name1} non esiste o non può essere letto")
        return differences
    
    if schema2 is None:
        differences.append(f"{name2} non esiste o non può essere letto")
        return differences
    
    # Confronta tabelle
    tables1 = set(schema1['tables'].keys())
    tables2 = set(schema2['tables'].keys())
    
    # Tabelle solo in DB1
    only_in_1 = tables1 - tables2
    if only_in_1:
        differences.append(f"Tabelle solo in {name1}: {sorted(only_in_1)}")
    
    # Tabelle solo in DB2
    only_in_2 = tables2 - tables1
    if only_in_2:
        differences.append(f"Tabelle solo in {name2}: {sorted(only_in_2)}")
    
    # Confronta struttura delle tabelle comuni
    common_tables = tables1 & tables2
    for table in sorted(common_tables):
        cols1 = {col[1]: col for col in schema1['tables'][table]['columns']}
        cols2 = {col[1]: col for col in schema2['tables'][table]['columns']}
        
        # Colonne solo in DB1
        only_cols_1 = set(cols1.keys()) - set(cols2.keys())
        if only_cols_1:
            differences.append(f"Tabella '{table}': colonne solo in {name1}: {sorted(only_cols_1)}")
        
        # Colonne solo in DB2
        only_cols_2 = set(cols2.keys()) - set(cols1.keys())
        if only_cols_2:
            differences.append(f"Tabella '{table}': colonne solo in {name2}: {sorted(only_cols_2)}")
        
        # Confronta tipo e proprietà delle colonne comuni
        common_cols = set(cols1.keys()) & set(cols2.keys())
        for col_name in common_cols:
            col1 = cols1[col_name]
            col2 = cols2[col_name]
            
            # Confronta tipo
            if col1[2] != col2[2]:  # tipo
                differences.append(f"Tabella '{table}', colonna '{col_name}': tipo diverso ({name1}: {col1[2]}, {name2}: {col2[2]})")
            
            # Confronta not null
            if col1[3] != col2[3]:  # notnull
                differences.append(f"Tabella '{table}', colonna '{col_name}': NOT NULL diverso ({name1}: {col1[3]}, {name2}: {col2[3]})")
            
            # Confronta default
            if col1[4] != col2[4]:  # default
                differences.append(f"Tabella '{table}', colonna '{col_name}': DEFAULT diverso ({name1}: {col1[4]}, {name2}: {col2[4]})")
    
    # Confronta indici
    idx1 = {idx[0] for idx in schema1['indexes']}
    idx2 = {idx[0] for idx in schema2['indexes']}
    if idx1 != idx2:
        only_idx_1 = idx1 - idx2
        only_idx_2 = idx2 - idx1
        if only_idx_1:
            differences.append(f"Indici solo in {name1}: {sorted(only_idx_1)}")
        if only_idx_2:
            differences.append(f"Indici solo in {name2}: {sorted(only_idx_2)}")
    
    return differences

def main():
    server_db = "anetomy_database_server.db"
    local_db = "data/anetomy_database.db"
    
    print("=" * 70)
    print("CONFRONTO STRUTTURA DATABASE")
    print("=" * 70)
    print(f"\nDatabase di riferimento: {server_db}")
    print(f"Database locale: {local_db}")
    print("-" * 70)
    
    # Verifica esistenza file
    if not os.path.exists(server_db):
        print(f"\n[ERRORE] {server_db} non trovato!")
        return
    
    if not os.path.exists(local_db):
        print(f"\n[ERRORE] {local_db} non trovato!")
        return
    
    # Leggi gli schemi
    print("\nLettura schema database di riferimento...")
    schema_server = get_database_schema(server_db)
    
    print("Lettura schema database locale...")
    schema_local = get_database_schema(local_db)
    
    if schema_server is None:
        print(f"[ERRORE] Impossibile leggere {server_db}")
        return
    
    if schema_local is None:
        print(f"[ERRORE] Impossibile leggere {local_db}")
        return
    
    # Mostra statistiche
    print("\n" + "=" * 70)
    print("STATISTICHE")
    print("=" * 70)
    print(f"\nDatabase di riferimento ({server_db}):")
    print(f"  Tabelle: {len(schema_server['tables'])}")
    print(f"  Indici: {len(schema_server['indexes'])}")
    print(f"  Trigger: {len(schema_server['triggers'])}")
    
    print(f"\nDatabase locale ({local_db}):")
    print(f"  Tabelle: {len(schema_local['tables'])}")
    print(f"  Indici: {len(schema_local['indexes'])}")
    print(f"  Trigger: {len(schema_local['triggers'])}")
    
    # Confronta
    print("\n" + "=" * 70)
    print("RISULTATO CONFRONTO")
    print("=" * 70)
    
    differences = compare_schemas(schema_server, schema_local, 
                                   name1="Server DB", name2="Local DB")
    
    if not differences:
        print("\n[OK] SUCCESSO: I database hanno la STESSA STRUTTURA!")
        print("\nElenco tabelle comuni:")
        for table in sorted(schema_server['tables'].keys()):
            num_cols = len(schema_server['tables'][table]['columns'])
            print(f"   - {table} ({num_cols} colonne)")
    else:
        print("\n[WARNING] TROVATE DIFFERENZE:")
        for i, diff in enumerate(differences, 1):
            print(f"   {i}. {diff}")
    
    # Mostra elenco tabelle dettagliato
    print("\n" + "=" * 70)
    print("DETTAGLIO TABELLE")
    print("=" * 70)
    
    all_tables = set(schema_server['tables'].keys()) | set(schema_local['tables'].keys())
    for table in sorted(all_tables):
        in_server = table in schema_server['tables']
        in_local = table in schema_local['tables']
        
        if in_server and in_local:
            cols_server = len(schema_server['tables'][table]['columns'])
            cols_local = len(schema_local['tables'][table]['columns'])
            if cols_server == cols_local:
                print(f"[OK] {table}: {cols_server} colonne (identica)")
            else:
                print(f"[DIFF] {table}: {cols_server} colonne (server) vs {cols_local} colonne (local)")
        elif in_server:
            print(f"[SERVER ONLY] {table}: solo in Server DB ({len(schema_server['tables'][table]['columns'])} colonne)")
        else:
            print(f"[LOCAL ONLY] {table}: solo in Local DB ({len(schema_local['tables'][table]['columns'])} colonne)")

if __name__ == "__main__":
    main()
