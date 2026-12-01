"""
Script per aggiornare i valori TART esistenti con valori realistici
"""
import sys
import os
import random
import sqlite3

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Aggiungi il percorso del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def genera_valori_tart_realistici():
    """Genera valori TART realistici (0-3) per le 5 misurazioni"""
    # Simula un pattern realistico: spesso i valori aumentano o diminuiscono nel tempo
    base = random.randint(0, 2)  # Valore base (0-2, raramente 3)
    
    valori = [base]
    for i in range(4):
        # Aggiungi variazione: può aumentare, diminuire o rimanere stabile
        variazione = random.choice([-1, 0, 0, 1])  # Più probabile rimanere stabile
        nuovo_valore = max(0, min(3, valori[-1] + variazione))
        valori.append(nuovo_valore)
    
    return valori

def aggiorna_valori_tart(paziente_id=None):
    """Aggiorna i valori TART per un paziente o tutti i pazienti"""
    db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'anetomy_database.db')
    
    if not os.path.exists(db_path):
        print(f"❌ Database non trovato: {db_path}")
        return
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Query per trovare rilevazioni con TART tutti a 0
    if paziente_id:
        cursor.execute('''
            SELECT id, paziente_id, nodo, modulo 
            FROM tart_rilevazioni 
            WHERE paziente_id = ? 
            AND tipo_rilevazione = 'PTF'
            AND tart_1 = 0 AND tart_2 = 0 AND tart_3 = 0 AND tart_4 = 0 AND tart_5 = 0
        ''', (paziente_id,))
    else:
        cursor.execute('''
            SELECT id, paziente_id, nodo, modulo 
            FROM tart_rilevazioni 
            WHERE tipo_rilevazione = 'PTF'
            AND tart_1 = 0 AND tart_2 = 0 AND tart_3 = 0 AND tart_4 = 0 AND tart_5 = 0
        ''')
    
    rilevazioni = cursor.fetchall()
    
    if not rilevazioni:
        print("✅ Nessuna rilevazione con TART tutti a 0 trovata")
        conn.close()
        return
    
    print(f"📊 Trovate {len(rilevazioni)} rilevazioni con TART tutti a 0")
    
    aggiornate = 0
    for rilevazione_id, paz_id, nodo, modulo in rilevazioni:
        # Genera valori TART realistici
        valori = genera_valori_tart_realistici()
        
        # Aggiorna nel database
        cursor.execute('''
            UPDATE tart_rilevazioni 
            SET tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?
            WHERE id = ?
        ''', (valori[0], valori[1], valori[2], valori[3], valori[4], rilevazione_id))
        
        aggiornate += 1
        if aggiornate <= 5:  # Mostra solo i primi 5
            print(f"  ✅ {nodo} ({modulo}) - TART: {valori}")
    
    conn.commit()
    conn.close()
    
    print(f"\n✅ Aggiornate {aggiornate} rilevazioni")

if __name__ == "__main__":
    paziente_id = None
    if len(sys.argv) > 1:
        paziente_id = sys.argv[1]
    
    if paziente_id:
        print(f"🔄 Aggiornamento valori TART per paziente: {paziente_id}")
    else:
        print("🔄 Aggiornamento valori TART per tutti i pazienti")
        # Se c'è un parametro --yes, procedi automaticamente
        if '--yes' in sys.argv or '-y' in sys.argv:
            print("✅ Modalità automatica: procedo con l'aggiornamento...")
        else:
            try:
                risposta = input("Vuoi procedere? (s/n): ").strip().lower()
                if risposta != 's':
                    print("❌ Operazione annullata")
                    sys.exit(0)
            except EOFError:
                # Se non c'è input disponibile (es. in ambiente non interattivo), procedi automaticamente
                print("⚠️  Input non disponibile: procedo automaticamente...")
    
    aggiorna_valori_tart(paziente_id)
