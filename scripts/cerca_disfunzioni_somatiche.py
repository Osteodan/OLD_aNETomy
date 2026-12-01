#!/usr/bin/env python3
"""
Script per cercare tutti i pazienti con disfunzioni somatiche
"""
import sqlite3
import os

def main():
    db_paths = ['anetomy_database.db', 'anetomy_database_server.db']
    
    for db_path in db_paths:
        if not os.path.exists(db_path):
            continue
        
        print(f"\n{'='*80}")
        print(f"DATABASE: {db_path}")
        print(f"{'='*80}\n")
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Cerca tutte le disfunzioni somatiche
        cursor.execute("""
            SELECT DISTINCT paziente_id, COUNT(*) as count
            FROM tart_rilevazioni 
            WHERE tipo_rilevazione LIKE '%Disfunzione%Somatica%'
               OR tipo_rilevazione = 'Disfunzione_Somatica'
               OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = 'disfunzione_somatica'
            GROUP BY paziente_id
            ORDER BY count DESC
        """)
        
        rows = cursor.fetchall()
        print(f"Trovati {len(rows)} pazienti con disfunzioni somatiche:\n")
        
        for paziente_id, count in rows:
            print(f"  Paziente ID: {paziente_id}, Disfunzioni: {count}")
            
            # Mostra dettagli
            cursor.execute("""
                SELECT id, nodo, modulo, tipo_rilevazione, data_rilevazione
                FROM tart_rilevazioni 
                WHERE paziente_id = ? AND (
                    tipo_rilevazione LIKE '%Disfunzione%Somatica%'
                    OR tipo_rilevazione = 'Disfunzione_Somatica'
                    OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = 'disfunzione_somatica'
                )
                ORDER BY data_rilevazione DESC
                LIMIT 3
            """, (paziente_id,))
            
            dettagli = cursor.fetchall()
            for det in dettagli:
                print(f"    - ID rilevazione: {det[0]}, Nodo: {det[1]}, Tipo: '{det[3]}', Data: {det[4]}")
            print()
        
        # Cerca anche pazienti con ID simile
        cursor.execute("""
            SELECT DISTINCT paziente_id
            FROM tart_rilevazioni 
            WHERE paziente_id LIKE '%482%' OR paziente_id LIKE '%FC4%'
        """)
        
        similar = cursor.fetchall()
        if similar:
            print(f"\nPazienti con ID simile a P-482FC4:")
            for row in similar:
                print(f"  - {row[0]}")
        
        conn.close()

if __name__ == '__main__':
    main()
