"""
Script per importare dati TART da CSV e creare simulazioni per analisi PTF preliminare e predittiva
"""
import sys
import os
import pandas as pd
from datetime import datetime, timedelta
import random

# Fix encoding per Windows
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Aggiungi il percorso del progetto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import DatabaseManager
from models.tart import TartModel
from core.config import Config

def mappa_moduli_csv_a_sistema(modulo_csv):
    """Mappa i nomi dei moduli dal CSV al sistema"""
    mappatura = {
        'Modulo Pelvi-Crurale DX': 'Modulo Addomino-Pelvi-Crurale DX',
        'Modulo Pelvi-Crurale SN': 'Modulo Addomino-Pelvi-Crurale SN',
        'Modulo Toraco-Lombare': 'Modulo Costo-Toraco-Lombare',
        'Modulo Toraco-Costale Medio': 'Modulo Toraco-Costale Medio',
        'Modulo Scapolo-Palmare DX': 'Modulo Scapolo-Palmare DX',
        'Modulo Scapolo-Palmare SN': 'Modulo Scapolo-Palmare SN',
        'Modulo Podalico-Crurale DX': 'Modulo Podalico-Crurale DX',
        'Modulo Podalico-Crurale SN': 'Modulo Podalico-Crurale SN',
        'Modulo Sterno-Pettorale': 'Modulo Sterno-Pettorale',
        'Modulo Cranio-Facciale': 'Modulo Cranio-Facciale',
        'Modulo Occipito-Cervico-Toracico': 'Modulo Occipito-Cervico-Toracico',
    }
    return mappatura.get(modulo_csv, modulo_csv)

def importa_dati_tart_da_csv(csv_path, paziente_id_target=None, num_sessioni=3):
    """
    Importa dati TART da CSV e crea simulazioni per analisi PTF
    
    Args:
        csv_path: Percorso del file CSV
        paziente_id_target: ID paziente target nel database (se None, usa i pazienti esistenti)
        num_sessioni: Numero di sessioni temporali da creare (per simulare evoluzione)
    """
    print("=" * 80)
    print("IMPORTAZIONE DATI TART DA CSV")
    print("=" * 80)
    
    # Leggi CSV
    print(f"\n📖 Lettura file CSV: {csv_path}")
    try:
        df = pd.read_csv(csv_path, sep=';', encoding='utf-8')
    except Exception as e:
        print(f"❌ Errore lettura CSV: {e}")
        return
    
    print(f"✅ Righe lette: {len(df)}")
    print(f"📊 Pazienti nel CSV: {df['PAZIENTE_ID'].nunique()}")
    
    # Inizializza database
    db_path = Config.DB_PATH
    if not os.path.exists(db_path):
        print(f"❌ Database non trovato: {db_path}")
        return
    
    db_manager = DatabaseManager(db_path)
    tart_model = TartModel(db_manager)
    
    # Ottieni pazienti disponibili nel database
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT id FROM pazienti 
            WHERE data_eliminazione IS NULL 
            ORDER BY data_registrazione DESC 
            LIMIT 20
        ''')
        pazienti_db = [row[0] for row in cursor.fetchall()]
    
    if not pazienti_db:
        print("❌ Nessun paziente trovato nel database")
        return
    
    print(f"\n📋 Pazienti disponibili nel database: {len(pazienti_db)}")
    
    # Raggruppa dati CSV per paziente
    pazienti_csv = df['PAZIENTE_ID'].unique()
    print(f"📋 Pazienti nel CSV: {len(pazienti_csv)}")
    
    # Mappa pazienti CSV a pazienti DB
    mappatura_pazienti = {}
    for i, paziente_csv_id in enumerate(pazienti_csv[:len(pazienti_db)]):
        mappatura_pazienti[paziente_csv_id] = pazienti_db[i]
    
    print(f"\n🔄 Mappatura pazienti CSV -> DB:")
    for csv_id, db_id in list(mappatura_pazienti.items())[:5]:
        print(f"   CSV ID {csv_id} -> DB ID {db_id}")
    
    totale_inseriti = 0
    
    # Per ogni paziente CSV, importa i dati
    for paziente_csv_id, paziente_db_id in mappatura_pazienti.items():
        dati_paziente = df[df['PAZIENTE_ID'] == paziente_csv_id]
        
        print(f"\n📊 Importazione dati per paziente {paziente_db_id} (CSV ID: {paziente_csv_id})")
        print(f"   Nodi da importare: {len(dati_paziente)}")
        
        # Crea multiple sessioni temporali per simulare evoluzione
        sessioni_da_creare = min(num_sessioni, len(dati_paziente) // 10)  # Almeno 10 nodi per sessione
        if sessioni_da_creare == 0:
            sessioni_da_creare = 1
        
        # Distribuisci i nodi tra le sessioni
        nodi_per_sessione = len(dati_paziente) // sessioni_da_creare
        nodi_rimanenti = len(dati_paziente) % sessioni_da_creare
        
        nodi_importati = 0
        for sessione_idx in range(sessioni_da_creare):
            # Calcola range di nodi per questa sessione
            start_idx = sessione_idx * nodi_per_sessione
            end_idx = start_idx + nodi_per_sessione
            if sessione_idx == sessioni_da_creare - 1:
                end_idx += nodi_rimanenti  # Ultima sessione prende i rimanenti
            
            nodi_sessione = dati_paziente.iloc[start_idx:end_idx]
            
            # Data sessione: distribuita negli ultimi 6 mesi
            giorni_fa = random.randint(0, 180) - (sessione_idx * 30)  # Sessioni distanziate di ~30 giorni
            data_sessione = (datetime.now() - timedelta(days=max(0, giorni_fa))).strftime('%Y-%m-%d %H:%M:%S')
            
            inseriti_sessione = 0
            for _, row in nodi_sessione.iterrows():
                try:
                    nodo = str(row['Nodi']).strip()
                    modulo_csv = str(row['Moduli']).strip()
                    modulo = mappa_moduli_csv_a_sistema(modulo_csv)
                    
                    # Valori TART
                    tart_measurements = {
                        'tart_1': int(row['TART_1']) if pd.notna(row['TART_1']) else 0,
                        'tart_2': int(row['TART_2']) if pd.notna(row['TART_2']) else 0,
                        'tart_3': int(row['TART_3']) if pd.notna(row['TART_3']) else 0,
                        'tart_4': int(row['TART_4']) if pd.notna(row['TART_4']) else 0,
                        'tart_5': int(row['TART_5']) if pd.notna(row['TART_5']) else 0,
                    }
                    
                    # Salva direttamente nel database per avere controllo completo sui valori TART
                    # La funzione salva_rilevazione_tart ha logica complessa, quindi usiamo SQL diretto
                    with db_manager.get_connection() as conn:
                        cursor = conn.cursor()
                        
                        # Verifica se esiste già una rilevazione per questo nodo nella stessa data
                        cursor.execute('''
                            SELECT id FROM tart_rilevazioni
                            WHERE paziente_id = ? AND nodo = ? AND modulo = ? 
                            AND tipo_rilevazione = 'PTF'
                            AND DATE(data_rilevazione) = DATE(?)
                            LIMIT 1
                        ''', (paziente_db_id, nodo, modulo, data_sessione))
                        
                        existing = cursor.fetchone()
                        
                        if existing:
                            # UPDATE
                            cursor.execute('''
                                UPDATE tart_rilevazioni
                                SET tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?,
                                    note = ?, data_rilevazione = ?
                                WHERE id = ?
                            ''', (
                                tart_measurements['tart_1'],
                                tart_measurements['tart_2'],
                                tart_measurements['tart_3'],
                                tart_measurements['tart_4'],
                                tart_measurements['tart_5'],
                                f"Importato da CSV - Paziente CSV ID: {paziente_csv_id}",
                                data_sessione,
                                existing[0]
                            ))
                        else:
                            # INSERT
                            cursor.execute('''
                                INSERT INTO tart_rilevazioni
                                (paziente_id, nodo, modulo, tart_1, tart_2, tart_3, tart_4, tart_5,
                                 note, tipo_rilevazione, data_rilevazione, stato_rilevazione)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PTF', ?, '📊 Dati simulazione CSV')
                            ''', (
                                paziente_db_id, nodo, modulo,
                                tart_measurements['tart_1'],
                                tart_measurements['tart_2'],
                                tart_measurements['tart_3'],
                                tart_measurements['tart_4'],
                                tart_measurements['tart_5'],
                                f"Importato da CSV - Paziente CSV ID: {paziente_csv_id}",
                                data_sessione
                            ))
                        
                        conn.commit()
                    
                    inseriti_sessione += 1
                    nodi_importati += 1
                    
                except Exception as e:
                    print(f"   ⚠️  Errore importazione {nodo}: {e}")
            
            print(f"   ✅ Sessione {sessione_idx + 1}/{sessioni_da_creare} ({data_sessione[:10]}): {inseriti_sessione} nodi")
        
        totale_inseriti += nodi_importati
        print(f"   ✅ Totale nodi importati per {paziente_db_id}: {nodi_importati}")
    
    print("\n" + "=" * 80)
    print(f"✅ COMPLETATO: Importati {totale_inseriti} nodi TART totali")
    print(f"📊 Pazienti processati: {len(mappatura_pazienti)}")
    print("=" * 80)
    
    return totale_inseriti

def main():
    """Funzione principale"""
    csv_path = r"C:\Users\sfeno\OneDrive\Desktop\DESKTOP\Articolo Terapia Manuale\Updated_TART_Corrected.csv"
    
    if not os.path.exists(csv_path):
        print(f"❌ File CSV non trovato: {csv_path}")
        return
    
    # Parametri configurabili
    num_sessioni = 3  # Numero di sessioni temporali per paziente (per simulare evoluzione)
    
    print(f"\n⚙️  Configurazione:")
    print(f"   - File CSV: {csv_path}")
    print(f"   - Sessioni temporali per paziente: {num_sessioni}")
    
    # Chiedi conferma
    if '--yes' not in sys.argv and '-y' not in sys.argv:
        try:
            risposta = input("\nVuoi procedere con l'importazione? (s/n): ").strip().lower()
            if risposta != 's':
                print("❌ Operazione annullata")
                return
        except EOFError:
            print("⚠️  Input non disponibile: procedo automaticamente...")
    
    importa_dati_tart_da_csv(csv_path, num_sessioni=num_sessioni)

if __name__ == "__main__":
    main()
