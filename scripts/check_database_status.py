"""
Script per verificare lo stato di tutte le tabelle nel database
"""
import sqlite3
import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

def check_database_status(db_path):
    """Verifica lo stato di tutte le tabelle"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Ottieni tutte le tabelle
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [row[0] for row in cursor.fetchall()]
    
    print("=" * 70)
    print("STATO DATABASE")
    print("=" * 70)
    print(f"\nDatabase: {db_path}")
    print(f"Tabelle totali: {len(tables)}\n")
    
    empty_tables = []
    tables_with_data = []
    
    for table in tables:
        cursor.execute(f'SELECT COUNT(*) FROM {table}')
        count = cursor.fetchone()[0]
        
        if count == 0:
            empty_tables.append(table)
            print(f"[VUOTA] {table}: {count} righe")
        else:
            tables_with_data.append((table, count))
            print(f"[OK] {table}: {count} righe")
    
    print("\n" + "=" * 70)
    print("RIEPILOGO")
    print("=" * 70)
    print(f"\nTabelle con dati: {len(tables_with_data)}")
    print(f"Tabelle vuote: {len(empty_tables)}")
    
    if empty_tables:
        print("\nTabelle vuote:")
        for t in empty_tables:
            print(f"  - {t}")
    
    if tables_with_data:
        print("\nTabelle con dati (prime 10):")
        for table, count in sorted(tables_with_data, key=lambda x: x[1], reverse=True)[:10]:
            print(f"  - {table}: {count} righe")
    
    conn.close()
    return empty_tables, tables_with_data

if __name__ == "__main__":
    db_path = "data/anetomy_database.db"
    if not os.path.exists(db_path):
        print(f"[ERRORE] Database non trovato: {db_path}")
        sys.exit(1)
    
    empty, with_data = check_database_status(db_path)
