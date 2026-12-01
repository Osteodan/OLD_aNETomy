import sqlite3
from datetime import datetime
import json
from typing import List, Dict, Optional

class ClinicalDialogueManager:
    """
    Gestore centrale del dialogo clinico paziente-terapista
    Sistema per tracciamento evolutivo e contesto AI-aware
    """
    
    def __init__(self, db_manager, paziente_model, colloquio_model):
        self.db = db_manager
        self.paziente_model = paziente_model
        self.colloquio_model = colloquio_model
        self._init_dialogue_tables()
    
    def _init_dialogue_tables(self):
        """Inizializza le tabelle specifiche per il sistema dialogue-based"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella per sessioni dialogo attive
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sessioni_dialogo_attive (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    terapista_id INTEGER NOT NULL,
                    data_inizio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_ultimo_scambio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    stato TEXT DEFAULT 'attiva',  -- 'attiva', 'pausa', 'completata'
                    contesto_iniziale TEXT,       -- Contesto clinico iniziale
                    sintesi_parziale TEXT,        -- Sintesi progressiva
                    numero_scambi INTEGER DEFAULT 0,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (terapista_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella per tracciamento evolutivo tra incontri
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tracciamento_evolutivo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    colloquio_id INTEGER NOT NULL,
                    tipo_evoluzione TEXT NOT NULL,  -- 'sintomo', 'funzionale', 'emotivo'
                    descrizione TEXT NOT NULL,
                    evoluzione TEXT NOT NULL,       -- 'migliorato', 'peggiorato', 'stabile', 'nuovo'
                    intensita INTEGER DEFAULT 3,    -- 1-5 scala intensità
                    evidenze TEXT,                  -- Evidenze dal dialogo
                    data_rilevazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (colloquio_id) REFERENCES colloqui (id)
                )
            ''')
            
            # Tabella per pattern clinici ricorrenti
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS pattern_clinici (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    pattern_type TEXT NOT NULL,     -- 'sintomatologico', 'comportamentale', 'temporale'
                    descrizione TEXT NOT NULL,
                    frequenza_rilevazione INTEGER DEFAULT 1,
                    primo_rilevamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    ultimo_rilevamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    confermato BOOLEAN DEFAULT FALSE,
                    note_cliniche TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            conn.commit()
    
    def avvia_sessione_dialogo(self, paziente_id: str, terapista_id: int, contesto_iniziale: str = None) -> Optional[int]:
        """
        Avvia una nuova sessione di dialogo clinico
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Verifica se esiste già una sessione attiva
                cursor.execute('''
                    SELECT id FROM sessioni_dialogo_attive 
                    WHERE paziente_id = ? AND stato = 'attiva'
                ''', (paziente_id,))
                
                sessione_esistente = cursor.fetchone()
                if sessione_esistente:
                    print(f"🔄 Sessione già attiva: {sessione_esistente[0]}")
                    return sessione_esistente[0]
                
                # Crea nuova sessione
                cursor.execute('''
                    INSERT INTO sessioni_dialogo_attive 
                    (paziente_id, terapista_id, contesto_iniziale)
                    VALUES (?, ?, ?)
                ''', (paziente_id, terapista_id, contesto_iniziale))
                
                sessione_id = cursor.lastrowid
                conn.commit()
                
                print(f"✅ Nuova sessione dialogo avviata: {sessione_id}")
                return sessione_id
                
        except Exception as e:
            print(f"❌ Errore nell'avvio sessione dialogo: {e}")
            return None
    
    def aggiungi_scambio_dialogo(self, sessione_id: int, tipo_attore: str, contenuto: str, 
                               tipo_contenuto: str = "testo", emoticon: str = None, 
                               importanza: int = 1) -> bool:
        """
        Aggiunge uno scambio al dialogo in tempo reale
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Ottieni il prossimo numero di sequenza
                cursor.execute('''
                    SELECT COALESCE(MAX(sequenza), 0) + 1 
                    FROM scambi_dialogo 
                    WHERE colloquio_id IN (
                        SELECT id FROM colloqui 
                        WHERE id IN (
                            SELECT colloquio_id FROM sessioni_dialogo_attive 
                            WHERE id = ?
                        )
                    )
                ''', (sessione_id,))
                
                prossima_sequenza = cursor.fetchone()[0]
                
                # Trova il colloquio_id associato alla sessione
                cursor.execute('''
                    SELECT colloquio_id FROM sessioni_dialogo_attive WHERE id = ?
                ''', (sessione_id,))
                
                risultato = cursor.fetchone()
                if not risultato:
                    print("❌ Nessun colloquio associato alla sessione")
                    return False
                
                colloquio_id = risultato[0]
                
                # Inserisci lo scambio
                cursor.execute('''
                    INSERT INTO scambi_dialogo 
                    (colloquio_id, tipo_attore, contenuto, tipo_contenuto, sequenza, emoticon, importanza)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (colloquio_id, tipo_attore, contenuto, tipo_contenuto, prossima_sequenza, emoticon, importanza))
                
                # Aggiorna la sessione
                cursor.execute('''
                    UPDATE sessioni_dialogo_attive 
                    SET numero_scambi = numero_scambi + 1,
                        data_ultimo_scambio = CURRENT_TIMESTAMP
                    WHERE id = ?
                ''', (sessione_id,))
                
                conn.commit()
                print(f"✅ Scambio aggiunto alla sessione {sessione_id} (seq: {prossima_sequenza})")
                return True
                
        except Exception as e:
            print(f"❌ Errore nell'aggiunta scambio dialogo: {e}")
            return False
    
    def completa_sessione_dialogo(self, sessione_id: int, sintesi_finale: str = None) -> bool:
        """
        Completa una sessione di dialogo e genera sintesi
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Aggiorna lo stato della sessione
                cursor.execute('''
                    UPDATE sessioni_dialogo_attive 
                    SET stato = 'completata',
                        sintesi_parziale = ?
                    WHERE id = ?
                ''', (sintesi_finale, sessione_id))
                
                # Ottieni il colloquio_id per aggiornare i metadati
                cursor.execute('''
                    SELECT colloquio_id, paziente_id FROM sessioni_dialogo_attive WHERE id = ?
                ''', (sessione_id,))
                
                risultato = cursor.fetchone()
                if risultato:
                    colloquio_id, paziente_id = risultato
                    
                    # Aggiorna i metadati del colloquio
                    cursor.execute('''
                        UPDATE colloqui 
                        SET sintesi_automatica = ?,
                            score_complessita = (
                                SELECT COUNT(*) * 0.1 
                                FROM scambi_dialogo 
                                WHERE colloquio_id = ? AND importanza >= 3
                            )
                        WHERE id = ?
                    ''', (sintesi_finale, colloquio_id, colloquio_id))
                    
                    # Aggiorna statistiche paziente
                    self.paziente_model.aggiorna_dopo_incontro(paziente_id)
                
                conn.commit()
                print(f"✅ Sessione {sessione_id} completata con sintesi")
                return True
                
        except Exception as e:
            print(f"❌ Errore nel completamento sessione: {e}")
            return False
    
    def get_contesto_evolutivo_paziente(self, paziente_id: str, limite_incontri: int = 10) -> Dict:
        """
        Ottiene il contesto evolutivo completo del paziente per AI analysis
        """
        try:
            contesto = {
                'paziente_id': paziente_id,
                'incontri_recenti': [],
                'evoluzione_sintomi': [],
                'pattern_ricorrenti': [],
                'sintesi_evolutiva': ''
            }
            
            # Recupera incontri recenti
            colloqui = self.colloquio_model.get_colloqui_paziente(paziente_id)
            incontri_recenti = colloqui[:limite_incontri]
            
            for incontro in incontri_recenti:
                incontro_dettaglio = {
                    'id': incontro['id'],
                    'data': incontro['data_colloquio'],
                    'tipo': incontro['tipo_colloquio'],
                    'sintesi': incontro.get('sintesi_automatica', ''),
                    'score_complessita': incontro.get('score_complessita', 0),
                    'temi_principali': self._parse_json_field(incontro.get('temi_principali'))
                }
                
                # Aggiungi scambi dialogici
                scambi = self.colloquio_model.get_scambi_colloquio(incontro['id'])
                incontro_dettaglio['scambi_importanti'] = [
                    s for s in scambi if s.get('importanza', 1) >= 3
                ][:5]  # Limita a 5 scambi importanti
                
                contesto['incontri_recenti'].append(incontro_dettaglio)
            
            # Recupera evoluzione sintomi
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT tipo_evoluzione, descrizione, evoluzione, intensita, data_rilevazione
                    FROM tracciamento_evolutivo
                    WHERE paziente_id = ?
                    ORDER BY data_rilevazione DESC
                    LIMIT 10
                ''', (paziente_id,))
                
                for row in cursor.fetchall():
                    contesto['evoluzione_sintomi'].append({
                        'tipo': row[0],
                        'descrizione': row[1],
                        'evoluzione': row[2],
                        'intensita': row[3],
                        'data': row[4]
                    })
            
            # Recupera pattern ricorrenti
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT pattern_type, descrizione, frequenza_rilevazione, ultimo_rilevamento
                    FROM pattern_clinici
                    WHERE paziente_id = ? AND confermato = 1
                    ORDER BY frequenza_rilevazione DESC
                    LIMIT 5
                ''', (paziente_id,))
                
                for row in cursor.fetchall():
                    contesto['pattern_ricorrenti'].append({
                        'tipo': row[0],
                        'descrizione': row[1],
                        'frequenza': row[2],
                        'ultimo_rilevamento': row[3]
                    })
            
            # Genera sintesi evolutiva
            contesto['sintesi_evolutiva'] = self._genera_sintesi_evolutiva(contesto)
            
            return contesto
            
        except Exception as e:
            print(f"❌ Errore nel recupero contesto evolutivo: {e}")
            return {}
    
    def analizza_evoluzione_sintomi(self, paziente_id: str, nuovo_colloquio_id: int) -> List[Dict]:
        """
        Analizza l'evoluzione dei sintomi rispetto agli incontri precedenti
        """
        try:
            evoluzioni = []
            
            # Recupera incontro precedente
            colloqui = self.colloquio_model.get_colloqui_paziente(paziente_id)
            if len(colloqui) < 2:
                return evoluzioni  # Primo incontro, nessun confronto
            
            incontro_precedente = colloqui[1]  # [0] è il corrente
            incontro_corrente = colloqui[0]
            
            # Confronto base (placeholder per integrazione AI avanzata)
            confronto = self.colloquio_model.get_confronto_incontri(
                paziente_id, incontro_precedente['id'], incontro_corrente['id']
            )
            
            if confronto:
                # Estrai evoluzioni significative
                analisi_differenze = self._analizza_differenze_incontri(confronto)
                
                # Salva le evoluzioni rilevate
                for evoluzione in analisi_differenze:
                    self._salva_evoluzione_rilevata(
                        paziente_id, nuovo_colloquio_id, evoluzione
                    )
                    evoluzioni.append(evoluzione)
            
            return evoluzioni
            
        except Exception as e:
            print(f"❌ Errore nell'analisi evoluzione sintomi: {e}")
            return []
    
    def _analizza_differenze_incontri(self, confronto: Dict) -> List[Dict]:
        """
        Analizza le differenze tra due incontri (placeholder per AI)
        """
        evoluzioni = []
        
        # Analisi semplificata - in produzione si userebbe AI
        if 'differenze_temporali' in confronto:
            giorni_tra_incontri = confronto['differenze_temporali']['giorni_tra_incontri']
            
            if giorni_tra_incontri > 30:
                evoluzioni.append({
                    'tipo_evoluzione': 'temporale',
                    'descrizione': 'Lungo intervallo tra incontri',
                    'evoluzione': 'monitorare',
                    'intensita': 2,
                    'evidenze': f'{giorni_tra_incontri} giorni tra incontri'
                })
        
        return evoluzioni
    
    def _salva_evoluzione_rilevata(self, paziente_id: str, colloquio_id: int, evoluzione: Dict):
        """
        Salva un'evoluzione rilevata nel tracciamento
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO tracciamento_evolutivo 
                    (paziente_id, colloquio_id, tipo_evoluzione, descrizione, evoluzione, intensita, evidenze)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id, colloquio_id,
                    evoluzione['tipo_evoluzione'],
                    evoluzione['descrizione'],
                    evoluzione['evoluzione'],
                    evoluzione['intensita'],
                    evoluzione.get('evidenze', '')
                ))
                
                conn.commit()
                
        except Exception as e:
            print(f"❌ Errore nel salvataggio evoluzione: {e}")
    
    def _genera_sintesi_evolutiva(self, contesto: Dict) -> str:
        """
        Genera una sintesi evolutiva automatica (placeholder per AI)
        """
        if not contesto['incontri_recenti']:
            return "Nessun incontro precedente registrato"
        
        num_incontri = len(contesto['incontri_recenti'])
        evoluzioni = len(contesto['evoluzione_sintomi'])
        pattern = len(contesto['pattern_ricorrenti'])
        
        sintesi = f"""
        **SINTESI EVOLUTIVA PAZIENTE {contesto['paziente_id']}**
        
        - **Incontri totali analizzati**: {num_incontri}
        - **Evoluzioni rilevate**: {evoluzioni}
        - **Pattern identificati**: {pattern}
        
        **Trend principale**: {'Stabile' if evoluzioni == 0 else 'In evoluzione'}
        **Raccomandazione**: {'Monitoraggio continuo' if num_incontri < 3 else 'Analisi approfondita pattern'}
        """
        
        return sintesi.strip()
    
    def _parse_json_field(self, field_value):
        """Parser sicuro per campi JSON"""
        if not field_value:
            return []
        try:
            return json.loads(field_value)
        except:
            return []
    
    def get_sessione_attiva_paziente(self, paziente_id: str) -> Optional[Dict]:
        """
        Ottiene la sessione attiva per un paziente, se esiste
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM sessioni_dialogo_attive 
                    WHERE paziente_id = ? AND stato = 'attiva'
                    ORDER BY data_ultimo_scambio DESC
                    LIMIT 1
                ''', (paziente_id,))
                
                row = cursor.fetchone()
                if row:
                    columns = [desc[0] for desc in cursor.description]
                    return dict(zip(columns, row))
                return None
                
        except Exception as e:
            print(f"❌ Errore nel recupero sessione attiva: {e}")
            return None
    
    def get_timeline_completa_paziente(self, paziente_id: str) -> List[Dict]:
        """
        Ottiene la timeline completa del paziente con tutti i dati integrati
        """
        try:
            timeline = []
            
            # Recupera tutti i colloqui con scambi
            colloqui = self.colloquio_model.get_timeline_clinica_paziente(paziente_id)
            
            for colloquio in colloqui:
                evento = {
                    'tipo': 'colloquio',
                    'id': colloquio['id'],
                    'data': colloquio['data_colloquio'],
                    'dettagli': colloquio,
                    'evoluzioni_associate': []
                }
                
                # Aggiungi evoluzioni associate a questo colloquio
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    
                    cursor.execute('''
                        SELECT * FROM tracciamento_evolutivo
                        WHERE colloquio_id = ?
                        ORDER BY intensita DESC
                    ''', (colloquio['id'],))
                    
                    for row in cursor.fetchall():
                        columns = [desc[0] for desc in cursor.description]
                        evento['evoluzioni_associate'].append(dict(zip(columns, row)))
                
                timeline.append(evento)
            
            return sorted(timeline, key=lambda x: x['data'], reverse=True)
            
        except Exception as e:
            print(f"❌ Errore nel recupero timeline completa: {e}")
            return []
