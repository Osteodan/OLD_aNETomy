"""
Script per aggiornare analisi esistenti con trigger points e disfunzioni somatiche
estraendoli dal testo del colloquio
"""

import sys
import os
import io
import json

# Fix encoding for Windows
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import DatabaseManager
from core.config import Config
from models.analisi import AnalisiModel
from models.colloqui import ColloquioModel
from services.gemini_service import GeminiService
from models.tart import TartModel

print("=" * 80)
print("AGGIORNAMENTO ANALISI ESISTENTI CON TRIGGER POINTS E DISFUNZIONI SOMATICHE")
print("=" * 80)

db = DatabaseManager(Config.DB_PATH)
analisi_model = AnalisiModel(db)
colloquio_model = ColloquioModel(db)
gemini_service = GeminiService()
tart_model = TartModel(db)

# Recupera tutte le analisi senza trigger points o disfunzioni somatiche
print("\n📊 Recupero analisi da aggiornare...")
with db.get_connection() as conn:
    cursor = conn.cursor()
    cursor.execute('''
        SELECT a.id, a.paziente_id, a.colloquio_id, a.analisi_soap, c.testo_colloquio
        FROM analisi a
        JOIN colloqui c ON a.colloquio_id = c.id
        WHERE c.testo_colloquio IS NOT NULL 
          AND c.testo_colloquio != ''
        ORDER BY a.data_analisi DESC
        LIMIT 20
    ''')
    
    analisi_list = cursor.fetchall()
    print(f"✅ Trovate {len(analisi_list)} analisi da verificare\n")

if not analisi_list:
    print("❌ Nessuna analisi trovata")
    sys.exit(0)

aggiornate = 0
errore = 0

for idx, (analisi_id, paziente_id, colloquio_id, soap_json, testo_colloquio) in enumerate(analisi_list, 1):
    print(f"\n{'='*80}")
    print(f"ANALISI {idx}: ID={analisi_id}, Paziente={paziente_id}")
    print(f"{'='*80}")
    
    # Parse SOAP esistente
    try:
        if isinstance(soap_json, str):
            soap_dict = json.loads(soap_json)
        else:
            soap_dict = soap_json or {}
    except Exception as e:
        print(f"❌ Errore parsing SOAP: {e}")
        errore += 1
        continue
    
    # Verifica se ha già trigger points o disfunzioni
    has_tp = False
    has_ds = False
    
    if 'objective' in soap_dict:
        objective = soap_dict['objective']
        has_tp = 'trigger_points' in objective and len(objective.get('trigger_points', [])) > 0
        has_ds = 'disfunzioni_somatiche' in objective and len(objective.get('disfunzioni_somatiche', [])) > 0
    
    if has_tp and has_ds:
        print(f"✅ Già aggiornata (ha trigger points e disfunzioni somatiche)")
        continue
    
    # Estrai trigger points e disfunzioni dal testo
    print(f"🔍 Estrazione dal testo del colloquio...")
    
    trigger_points = []
    disfunzioni_somatiche = []
    
    try:
        # Estrai trigger points
        if testo_colloquio and len(testo_colloquio.strip()) > 10:
            trigger_points = gemini_service._estrai_trigger_points_da_testo(testo_colloquio)
            print(f"  ✅ Trigger points estratti: {len(trigger_points)}")
        
        # Estrai disfunzioni somatiche
        disfunzioni_somatiche = gemini_service._estrai_disfunzione_somatica_da_testo(testo_colloquio)
        print(f"  ✅ Disfunzioni somatiche estratte: {len(disfunzioni_somatiche)}")
    except Exception as e:
        print(f"  ❌ Errore estrazione: {e}")
        errore += 1
        continue
    
    # Aggiorna SOAP
    if 'objective' not in soap_dict:
        soap_dict['objective'] = {}
    
    # Aggiungi trigger points se estratti
    if trigger_points:
        trigger_points_formattati = []
        for tp in trigger_points:
            trigger_points_formattati.append({
                'nodo_specifico': tp.get('nodo_specifico', 'N/A'),
                'regione': tp.get('regione', 'N/A'),
                'tessuto': tp.get('tessuto', 'Muscolare'),
                'modulo': tp.get('modulo', 'N/A'),
                'intensita_dolore': tp.get('intensita_dolore', 0),
                'dolore_riferito': tp.get('dolore_riferito'),
                'pattern_riferimento': tp.get('pattern_riferimento'),
                'attivo_vs_latente': tp.get('attivo_vs_latente', 'Latente'),
                'risposta_twitch': tp.get('risposta_twitch'),
                'note': tp.get('note', '')
            })
        soap_dict['objective']['trigger_points'] = trigger_points_formattati
        print(f"  ✅ Trigger points aggiunti alla SOAP")
    
    # Aggiungi disfunzioni somatiche se estratte
    if disfunzioni_somatiche:
        disfunzioni_formattate = []
        for ds in disfunzioni_somatiche:
            nodo = ds.get('nodo_specifico', ds.get('nodo', 'N/A'))
            regione = ds.get('regione', ds.get('regione_anatomica', 'N/A'))
            tessuto = ds.get('tessuto', 'N/A')
            tart_t = ds.get('tart_t', ds.get('t', 0))
            tart_a = ds.get('tart_a', ds.get('a', 0))
            tart_r = ds.get('tart_r', ds.get('r', 0))
            tart_tenderness = ds.get('tart_tenderness', ds.get('tenderness', 0))
            sdss = tart_t + tart_a + tart_r + tart_tenderness
            
            disfunzioni_formattate.append({
                'nodo_specifico': nodo,
                'regione': regione,
                'tessuto': tessuto,
                'tart': {
                    'T': tart_t,
                    'A': tart_a,
                    'R': tart_r,
                    'Tenderness': tart_tenderness
                },
                'sdss_score': sdss,
                'codice_icd': ds.get('codice_icd'),
                'codice_icf': ds.get('codice_icf'),
                'note': ds.get('note', ds.get('motivazione', ''))
            })
        soap_dict['objective']['disfunzioni_somatiche'] = disfunzioni_formattate
        print(f"  ✅ Disfunzioni somatiche aggiunte alla SOAP")
    
    # Salva SOAP aggiornata
    try:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE analisi 
                SET analisi_soap = ?
                WHERE id = ?
            ''', (json.dumps(soap_dict, ensure_ascii=False), analisi_id))
            conn.commit()
        
        print(f"  ✅ SOAP aggiornata nel database")
        aggiornate += 1
        
        # Salva anche nel database tart_rilevazioni
        if trigger_points:
            try:
                gemini_service._salva_trigger_points_automatici(
                    paziente_id, trigger_points, tart_model, None, colloquio_id
                )
                print(f"  ✅ Trigger points salvati in tart_rilevazioni")
            except Exception as e:
                print(f"  ⚠️ Errore salvataggio trigger points: {e}")
        
        if disfunzioni_somatiche:
            try:
                gemini_service._salva_disfunzioni_somatiche_automatiche(
                    paziente_id, disfunzioni_somatiche, tart_model, None
                )
                print(f"  ✅ Disfunzioni somatiche salvate in tart_rilevazioni")
            except Exception as e:
                print(f"  ⚠️ Errore salvataggio disfunzioni: {e}")
        
    except Exception as e:
        print(f"  ❌ Errore salvataggio: {e}")
        errore += 1
        import traceback
        traceback.print_exc()

print("\n" + "=" * 80)
print(f"RIEPILOGO: {aggiornate} analisi aggiornate, {errore} errori")
print("=" * 80)
