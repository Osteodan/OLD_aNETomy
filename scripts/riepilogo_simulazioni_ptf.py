"""
Script per generare un riepilogo delle simulazioni PTF create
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
import sqlite3

def genera_riepilogo():
    """Genera un riepilogo completo delle simulazioni PTF"""
    db = DatabaseManager(Config.DB_PATH)
    tart = TartModel(db)
    
    print("=" * 80)
    print("RIEPILOGO SIMULAZIONI PTF")
    print("=" * 80)
    
    # Statistiche generali
    with db.get_connection() as conn:
        cursor = conn.cursor()
        
        # Totale rilevazioni CSV
        cursor.execute('''
            SELECT COUNT(*) FROM tart_rilevazioni 
            WHERE note LIKE '%CSV%' AND tipo_rilevazione = 'PTF'
        ''')
        totale_csv = cursor.fetchone()[0]
        
        # Pazienti con dati CSV
        cursor.execute('''
            SELECT COUNT(DISTINCT paziente_id) FROM tart_rilevazioni 
            WHERE note LIKE '%CSV%' AND tipo_rilevazione = 'PTF'
        ''')
        pazienti_csv = cursor.fetchone()[0]
        
        # Sessioni per paziente
        cursor.execute('''
            SELECT paziente_id, COUNT(DISTINCT DATE(data_rilevazione)) as sessioni, COUNT(*) as nodi
            FROM tart_rilevazioni 
            WHERE note LIKE '%CSV%' AND tipo_rilevazione = 'PTF'
            GROUP BY paziente_id
            ORDER BY sessioni DESC, nodi DESC
            LIMIT 10
        ''')
        top_pazienti = cursor.fetchall()
        
        print(f"\n📊 Statistiche Generali:")
        print(f"   - Totale rilevazioni CSV: {totale_csv}")
        print(f"   - Pazienti con dati CSV: {pazienti_csv}")
        
        print(f"\n🏆 Top 10 Pazienti per Sessioni:")
        for paz_id, sessioni, nodi in top_pazienti:
            print(f"   - {paz_id}: {sessioni} sessioni, {nodi} nodi")
        
        # Verifica valori TART
        cursor.execute('''
            SELECT 
                COUNT(*) as totale,
                SUM(CASE WHEN tart_1 > 0 OR tart_2 > 0 OR tart_3 > 0 OR tart_4 > 0 OR tart_5 > 0 THEN 1 ELSE 0 END) as con_valori,
                AVG(tart_1 + tart_2 + tart_3 + tart_4 + tart_5) / 5.0 as media_tart
            FROM tart_rilevazioni 
            WHERE note LIKE '%CSV%' AND tipo_rilevazione = 'PTF'
        ''')
        stats = cursor.fetchone()
        
        print(f"\n📈 Statistiche Valori TART:")
        print(f"   - Rilevazioni con valori TART > 0: {stats[1]}/{stats[0]}")
        print(f"   - Media TART: {stats[2]:.2f}")
    
    print("\n" + "=" * 80)
    print("✅ Riepilogo completato")
    print("=" * 80)

if __name__ == "__main__":
    genera_riepilogo()
