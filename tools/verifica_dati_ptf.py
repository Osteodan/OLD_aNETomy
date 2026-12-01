"""
Script per verificare i dati PTF recuperati per l'analisi
"""
import sys
import os

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Aggiungi il percorso del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.tart import TartModel
from core.database import DatabaseManager
from core.config import Config

def verifica_dati_ptf(paziente_id):
    """Verifica i dati PTF per un paziente"""
    db = DatabaseManager(Config.DB_PATH)
    tart = TartModel(db)
    
    print(f"🔍 Verifica dati PTF per paziente: {paziente_id}\n")
    
    # Recupera sessioni PTF
    sessions = tart.get_ptf_session_data(
        paziente_id, 
        include_disfunzione_somatica=True
    )
    
    print(f"📊 Sessioni PTF trovate: {len(sessions)}")
    
    if not sessions:
        print("❌ Nessuna sessione PTF trovata")
        return
    
    # Mostra la sessione più recente
    session_date = sorted(sessions.keys(), reverse=True)[0]
    session_data = sessions[session_date]
    
    print(f"\n📅 Sessione più recente: {session_date}")
    print(f"📋 Nodi con dati: {len(session_data)}")
    
    # Mostra prime 10 rilevazioni
    print("\n📊 Prime 10 rilevazioni:")
    for i, data in enumerate(session_data[:10]):
        nodo = data.get('nodo', 'N/A')
        tart_vals = [
            data.get('tart_1', 0),
            data.get('tart_2', 0),
            data.get('tart_3', 0),
            data.get('tart_4', 0),
            data.get('tart_5', 0)
        ]
        tipo = data.get('tipo_rilevazione', 'PTF')
        modulo = data.get('modulo', 'N/A')
        print(f"  {i+1}. {nodo} ({modulo}) - Tipo: {tipo} - TART: {tart_vals}")
    
    # Statistiche
    print("\n📈 Statistiche:")
    total_tart = sum(sum([d.get(f'tart_{i}', 0) for i in range(1, 6)]) for d in session_data)
    nodi_con_tart = sum(1 for d in session_data if any(d.get(f'tart_{i}', 0) > 0 for i in range(1, 6)))
    print(f"  - Nodi con TART > 0: {nodi_con_tart}/{len(session_data)}")
    print(f"  - Totale TART: {total_tart}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        paziente_id = sys.argv[1]
    else:
        paziente_id = input("Inserisci il codice paziente: ").strip()
    
    verifica_dati_ptf(paziente_id)
