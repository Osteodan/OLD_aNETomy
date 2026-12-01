"""
Script per verificare tutte le tabelle che contengono dati del paziente
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.config import Config
from core.database import DatabaseManager

print("=" * 70)
print("VERIFICA TABELLE CON DATI PAZIENTE")
print("=" * 70)
print()

db = DatabaseManager(Config.DB_PATH)

with db.get_connection() as conn:
    cursor = conn.cursor()
    
    # Ottieni tutte le tabelle
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tabelle = [row[0] for row in cursor.fetchall()]
    
    print(f"Trovate {len(tabelle)} tabelle nel database")
    print()
    
    # Cerca tabelle con colonna paziente_id
    tabelle_con_paziente = []
    for tabella in tabelle:
        try:
            cursor.execute(f"PRAGMA table_info({tabella})")
            colonne = cursor.fetchall()
            colonne_nomi = [col[1] for col in colonne]
            
            if 'paziente_id' in colonne_nomi:
                # Conta record
                cursor.execute(f"SELECT COUNT(*) FROM {tabella}")
                count = cursor.fetchone()[0]
                tabelle_con_paziente.append((tabella, count, colonne_nomi))
        except Exception as e:
            print(f"Errore verificando {tabella}: {e}")
    
    print("=" * 70)
    print("TABELLE CON COLONNA paziente_id:")
    print("=" * 70)
    print(f"{'Tabella':<40} {'Record':<10} {'Colonne'}")
    print("-" * 70)
    
    for tabella, count, colonne in sorted(tabelle_con_paziente):
        colonne_str = ', '.join(colonne[:5])
        if len(colonne) > 5:
            colonne_str += f" ... ({len(colonne)} totali)"
        print(f"{tabella:<40} {count:<10} {colonne_str}")
    
    print()
    print("=" * 70)
    print("TABELLE ATTUALMENTE PULITE NEI METODI:")
    print("=" * 70)
    
    # Tabelle in elimina_paziente
    tabelle_elimina_paziente = [
        'colloqui', 'analisi', 'followup_pazienti', 
        'metriche_monitoraggio', 'myoton_measurements', 
        'tart_rilevazioni'
    ]
    
    # Tabelle in elimina_paziente_completo
    tabelle_elimina_completo = [
        'colloqui', 'analisi', 'followup', 
        'metriche_monitoraggio', 'tart_rilevazioni',
        'myoton_measurements', 'stabilometria_sessioni', 'hrv_data'
    ]
    
    # Tabelle in elimina_dati_parziali_paziente
    tabelle_parziali = {
        'colloqui': 'colloqui',
        'analisi': 'analisi',
        'followup': 'followup',
        'metriche': 'metriche_monitoraggio',
        'tart_data': 'tart_rilevazioni',
        'myoton_data': 'myoton_measurements'
    }
    
    print("\n1. elimina_paziente():")
    for tabella in tabelle_elimina_paziente:
        esiste = any(t[0] == tabella for t in tabelle_con_paziente)
        status = "OK" if esiste else "MANCANTE"
        print(f"   {status:<10} {tabella}")
    
    print("\n2. elimina_paziente_completo():")
    for tabella in tabelle_elimina_completo:
        esiste = any(t[0] == tabella for t in tabelle_con_paziente)
        status = "OK" if esiste else "MANCANTE"
        print(f"   {status:<10} {tabella}")
    
    print("\n3. elimina_dati_parziali_paziente():")
    for tipo, tabella in tabelle_parziali.items():
        esiste = any(t[0] == tabella for t in tabelle_con_paziente)
        status = "OK" if esiste else "MANCANTE"
        print(f"   {status:<10} {tipo} -> {tabella}")
    
    print()
    print("=" * 70)
    print("TABELLE CON paziente_id NON INCLUSE NELLA PULIZIA:")
    print("=" * 70)
    
    tabelle_pulite = set(tabelle_elimina_paziente + tabelle_elimina_completo + list(tabelle_parziali.values()))
    tabelle_mancanti = []
    
    for tabella, count, _ in tabelle_con_paziente:
        if tabella not in tabelle_pulite and tabella != 'pazienti':
            tabelle_mancanti.append((tabella, count))
    
    if tabelle_mancanti:
        for tabella, count in sorted(tabelle_mancanti):
            print(f"   MANCANTE: {tabella:<40} ({count} record)")
    else:
        print("   Nessuna tabella mancante!")
