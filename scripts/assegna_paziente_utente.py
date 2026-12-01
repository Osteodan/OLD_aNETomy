"""
Script per assegnare un paziente a un utente (come referente)
"""
import sys
import os

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Aggiungi il percorso del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import DatabaseManager
from core.config import Config

def assegna_paziente(paziente_id, user_id):
    """Assegna un paziente a un utente come referente"""
    db_path = Config.DB_PATH
    db_manager = DatabaseManager(db_path)
    
    # Verifica che il paziente esista
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        
        # Verifica paziente
        cursor.execute('SELECT id FROM pazienti WHERE id = ?', (paziente_id,))
        if not cursor.fetchone():
            print(f"❌ Paziente {paziente_id} non trovato")
            return False
        
        # Verifica utente
        cursor.execute('SELECT id, username, ruolo FROM utenti WHERE id = ?', (user_id,))
        user = cursor.fetchone()
        if not user:
            print(f"❌ Utente {user_id} non trovato")
            return False
        
        print(f"✅ Utente trovato: {user[1]} (ruolo: {user[2]})")
        
        # Aggiorna referente
        cursor.execute('''
            UPDATE pazienti 
            SET terapista_referente_id = ?
            WHERE id = ?
        ''', (str(user_id), paziente_id))
        
        conn.commit()
        
        print(f"✅ Paziente {paziente_id} assegnato a utente {user_id} ({user[1]})")
        return True

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Uso: python assegna_paziente_utente.py <paziente_id> <user_id>")
        print("\nEsempio: python assegna_paziente_utente.py P-5AB618 1")
        sys.exit(1)
    
    paziente_id = sys.argv[1]
    user_id = sys.argv[2]
    
    assegna_paziente(paziente_id, user_id)
