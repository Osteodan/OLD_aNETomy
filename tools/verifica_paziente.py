"""
Script per verificare lo stato di un paziente nel database
"""
import sys
import os
import sqlite3

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Aggiungi il percorso del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def verifica_paziente(paziente_id):
    """Verifica lo stato di un paziente"""
    db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'anetomy_database.db')
    
    if not os.path.exists(db_path):
        print(f"❌ Database non trovato: {db_path}")
        return
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Verifica se il paziente esiste (senza filtro data_eliminazione)
    cursor.execute('''
        SELECT id, data_registrazione, data_eliminazione, stato_trattamento
        FROM pazienti 
        WHERE id = ?
    ''', (paziente_id,))
    
    row = cursor.fetchone()
    
    if not row:
        print(f"❌ Paziente {paziente_id} NON ESISTE nel database")
        print("\n📋 Pazienti disponibili nel database:")
        cursor.execute('''
            SELECT id, data_registrazione, data_eliminazione 
            FROM pazienti 
            ORDER BY data_registrazione DESC 
            LIMIT 10
        ''')
        for r in cursor.fetchall():
            stato = "❌ Eliminato" if r[2] else "✅ Attivo"
            print(f"  {r[0]} - {r[1]} - {stato}")
    else:
        paziente_id_db, data_reg, data_elim, stato = row
        print(f"✅ Paziente {paziente_id} ESISTE nel database")
        print(f"  Data registrazione: {data_reg}")
        print(f"  Data eliminazione: {data_elim if data_elim else 'NULL (attivo)'}")
        print(f"  Stato trattamento: {stato}")
        
        if data_elim:
            print(f"\n⚠️  PROBLEMA: Il paziente è stato eliminato (data_eliminazione: {data_elim})")
            print("   Questo è il motivo per cui non viene trovato dalla ricerca!")
            
            # Chiedi se ripristinare
            risposta = input("\nVuoi ripristinare il paziente? (s/n): ").strip().lower()
            if risposta == 's':
                cursor.execute('''
                    UPDATE pazienti 
                    SET data_eliminazione = NULL, 
                        eliminato_da = NULL,
                        motivo_eliminazione = NULL
                    WHERE id = ?
                ''', (paziente_id,))
                conn.commit()
                print(f"✅ Paziente {paziente_id} ripristinato!")
        
        # Verifica rilevazioni PTF
        cursor.execute('''
            SELECT COUNT(*) 
            FROM tart_rilevazioni 
            WHERE paziente_id = ? AND tipo_rilevazione = 'PTF'
        ''', (paziente_id,))
        count_ptf = cursor.fetchone()[0]
        print(f"\n📊 Rilevazioni PTF: {count_ptf}")
    
    conn.close()

if __name__ == "__main__":
    if len(sys.argv) > 1:
        paziente_id = sys.argv[1]
    else:
        paziente_id = input("Inserisci il codice paziente da verificare: ").strip()
    
    verifica_paziente(paziente_id)
