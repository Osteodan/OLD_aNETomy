# models/myoton_model.py
import pandas as pd
import numpy as np
from datetime import datetime

class MyotonModel:
    def __init__(self, db):
        self.db = db
        self.crea_tabella_myoton()
    
    def crea_tabella_myoton(self):
        """Crea la tabella per i dati Myoton"""
        query = """
        CREATE TABLE IF NOT EXISTS myoton_measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paziente_id TEXT NOT NULL,
            data_rilevazione DATE NOT NULL,
            muscolo TEXT NOT NULL,
            pattern_originale TEXT,
            frequency REAL NOT NULL,
            stiffness REAL NOT NULL,
            decrement REAL NOT NULL,
            relaxation REAL NOT NULL,
            creep REAL NOT NULL,
            lato TEXT NOT NULL,
            posizione TEXT NOT NULL,
            stato TEXT NOT NULL,
            stiffness_index REAL,
            elasticity_index REAL,
            viscoelastic_ratio REAL,
            tissue_health_score REAL,
            operatore TEXT,
            note TEXT,
            file_origine TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
        )
        """
        # ✅ CORREZIONE: Gestione context manager
        try:
            # Prova execute_query (vecchio stile)
            return self.db.execute_query(query)
        except AttributeError:
            try:
                # Prova connessione con context manager (nuovo stile)
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query)
                    conn.commit()
                return True
            except Exception as e:
                print(f"❌ Errore creazione tabella myoton: {e}")
                return False
    
    def salva_misurazioni_myoton(self, misurazioni):
        """Salva multiple misurazioni Myoton"""
        saved_count = 0
        
        # ✅ CORREZIONE: Salva tutte le misurazioni in una singola transazione
        try:
            # Prova execute_query (vecchio stile)
            for misurazione in misurazioni:
                query = """
                INSERT INTO myoton_measurements 
                (paziente_id, data_rilevazione, muscolo, pattern_originale, frequency, stiffness, decrement, 
                 relaxation, creep, lato, posizione, stato, stiffness_index, elasticity_index, 
                 viscoelastic_ratio, tissue_health_score, operatore, note, file_origine)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                params = (
                    misurazione['paziente_id'],
                    misurazione['data_rilevazione'],
                    misurazione['muscolo'],
                    misurazione.get('pattern_originale', ''),
                    misurazione['frequency'],
                    misurazione['stiffness'],
                    misurazione['decrement'],
                    misurazione['relaxation'],
                    misurazione['creep'],
                    misurazione['lato'],
                    misurazione['posizione'],
                    misurazione['stato'],
                    misurazione.get('stiffness_index', 0),
                    misurazione.get('elasticity_index', 0),
                    misurazione.get('viscoelastic_ratio', 0),
                    misurazione.get('tissue_health_score', 0),
                    misurazione['operatore'],
                    misurazione['note'],
                    misurazione.get('file_origine', 'importazione')
                )
                
                if self.db.execute_query(query, params):
                    saved_count += 1
                    
        except AttributeError:
            # ✅ CORREZIONE: Usa context manager per tutte le misurazioni
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    
                    for misurazione in misurazioni:
                        query = """
                        INSERT INTO myoton_measurements 
                        (paziente_id, data_rilevazione, muscolo, pattern_originale, frequency, stiffness, decrement, 
                         relaxation, creep, lato, posizione, stato, stiffness_index, elasticity_index, 
                         viscoelastic_ratio, tissue_health_score, operatore, note, file_origine)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """
                        params = (
                            misurazione['paziente_id'],
                            misurazione['data_rilevazione'],
                            misurazione['muscolo'],
                            misurazione.get('pattern_originale', ''),
                            misurazione['frequency'],
                            misurazione['stiffness'],
                            misurazione['decrement'],
                            misurazione['relaxation'],
                            misurazione['creep'],
                            misurazione['lato'],
                            misurazione['posizione'],
                            misurazione['stato'],
                            misurazione.get('stiffness_index', 0),
                            misurazione.get('elasticity_index', 0),
                            misurazione.get('viscoelastic_ratio', 0),
                            misurazione.get('tissue_health_score', 0),
                            misurazione['operatore'],
                            misurazione['note'],
                            misurazione.get('file_origine', 'importazione')
                        )
                        
                        cursor.execute(query, params)
                        saved_count += 1
                    
                    conn.commit()
                    
            except Exception as e:
                print(f"❌ Errore salvataggio batch misurazioni myoton: {e}")
                return {'success': False, 'error': str(e), 'saved_count': 0}
        
        return {'success': True, 'saved_count': saved_count}
    
    def get_misurazioni_paziente(self, paziente_id, limit=100):
        """Recupera le misurazioni Myoton di un paziente"""
        query = """
        SELECT * FROM myoton_measurements 
        WHERE paziente_id = ? 
        ORDER BY data_rilevazione DESC, created_at DESC
        LIMIT ?
        """
        # ✅ CORREZIONE: Gestione context manager
        try:
            # Prova fetch_all (vecchio stile)
            return self.db.fetch_all(query, (paziente_id, limit))
        except AttributeError:
            try:
                # Prova connessione con context manager
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query, (paziente_id, limit))
                    columns = [col[0] for col in cursor.description]
                    return [dict(zip(columns, row)) for row in cursor.fetchall()]
            except Exception as e:
                print(f"❌ Errore recupero misurazioni myoton: {e}")
                return []
    
    def get_muscoli_paziente(self, paziente_id):
        """Recupera i muscoli unici per un paziente"""
        query = """
        SELECT DISTINCT muscolo FROM myoton_measurements 
        WHERE paziente_id = ? 
        ORDER BY muscolo
        """
        # ✅ CORREZIONE: Gestione context manager
        try:
            risultati = self.db.fetch_all(query, (paziente_id,))
            return [r[0] for r in risultati] if risultati else []
        except AttributeError:
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query, (paziente_id,))
                    risultati = cursor.fetchall()
                    return [r[0] for r in risultati] if risultati else []
            except Exception as e:
                print(f"❌ Errore recupero muscoli myoton: {e}")
                return []
    
    def get_ultima_misurazione(self, paziente_id, muscolo=None):
        """Recupera l'ultima misurazione per un paziente (opzionalmente filtrata per muscolo)"""
        if muscolo:
            query = """
            SELECT * FROM myoton_measurements 
            WHERE paziente_id = ? AND muscolo = ?
            ORDER BY data_rilevazione DESC, created_at DESC
            LIMIT 1
            """
            params = (paziente_id, muscolo)
        else:
            query = """
            SELECT * FROM myoton_measurements 
            WHERE paziente_id = ?
            ORDER BY data_rilevazione DESC, created_at DESC
            LIMIT 1
            """
            params = (paziente_id,)
        
        # ✅ CORREZIONE: Gestione context manager
        try:
            risultato = self.db.fetch_one(query, params)
            return risultato
        except AttributeError:
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query, params)
                    row = cursor.fetchone()
                    if row:
                        columns = [col[0] for col in cursor.description]
                        return dict(zip(columns, row))
                    return None
            except Exception as e:
                print(f"❌ Errore recupero ultima misurazione myoton: {e}")
                return None
    
    def elimina_misurazioni_paziente(self, paziente_id):
        """Elimina tutte le misurazioni Myoton di un paziente"""
        query = "DELETE FROM myoton_measurements WHERE paziente_id = ?"
        # ✅ CORREZIONE: Gestione context manager
        try:
            return self.db.execute_query(query, (paziente_id,))
        except AttributeError:
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query, (paziente_id,))
                    conn.commit()
                    return True
            except Exception as e:
                print(f"❌ Errore eliminazione misurazioni myoton: {e}")
                return False
    
    def get_myoton_raggruppati_per_sessione(self, paziente_id, limit=1000):
        """
        Raggruppa i dati Myoton per sessione (stessa data) e ordina per data.
        La chiave è normalizzata a YYYY-MM-DD per coerenza tra timeline e Sessioni Complete.
        Returns: dict con chiave=data_rilevazione (YYYY-MM-DD), valore=list di misurazioni
        """
        misurazioni = self.get_misurazioni_paziente(paziente_id, limit=limit)
        sessioni = {}
        for m in misurazioni:
            data_raw = m.get('data_rilevazione')
            if data_raw is None:
                continue
            data = str(data_raw).strip()[:10]
            if not data or len(data) < 10:
                continue
            if data not in sessioni:
                sessioni[data] = []
            sessioni[data].append(m)
        for data in sessioni:
            sessioni[data].sort(key=lambda r: (r.get('id') or 0))
        return dict(sorted(sessioni.items(), key=lambda x: x[0], reverse=True))

    def analisi_sessione_myoton(self, misurazioni_sessione, paziente_id=None):
        """
        Analizza una sessione Myoton (stessa data) e genera una sintesi interpretativa.
        Restituisce parametri medi, range e interpretazione per timeline e Sessioni Complete.
        """
        if not misurazioni_sessione or len(misurazioni_sessione) == 0:
            return {'errore': 'Nessuna misurazione nella sessione'}

        parametri = {
            'frequency': [], 'stiffness': [], 'decrement': [], 'relaxation': [], 'creep': [],
            'tissue_health_score': [], 'stiffness_index': [], 'elasticity_index': [], 'viscoelastic_ratio': []
        }
        muscoli = set()
        lati = set()

        for m in misurazioni_sessione:
            muscoli.add(m.get('muscolo') or '')
            lati.add(m.get('lato') or '')
            for key in parametri:
                val = m.get(key)
                if val is not None:
                    try:
                        parametri[key].append(float(val))
                    except (TypeError, ValueError):
                        pass

        data_sessione = misurazioni_sessione[0].get('data_rilevazione')
        if isinstance(data_sessione, str) and len(data_sessione) > 10:
            data_sessione = data_sessione[:10]

        parametri_medi = {}
        parametri_range = {}
        for key, values in parametri.items():
            if values:
                parametri_medi[key] = float(np.mean(values))
                parametri_range[key] = {
                    'min': float(np.min(values)),
                    'max': float(np.max(values)),
                    'variazione': float(np.max(values) - np.min(values))
                }

        muscoli_testati = sorted([x for x in muscoli if x])
        interpretazione = self._interpreta_sessione_myoton(parametri_medi, len(misurazioni_sessione), muscoli_testati)

        return {
            'data_sessione': data_sessione,
            'n_misurazioni': len(misurazioni_sessione),
            'muscoli_testati': muscoli_testati,
            'lati': sorted([x for x in lati if x]),
            'parametri_medi': parametri_medi,
            'parametri_range': parametri_range,
            'interpretazione': interpretazione,
        }

    def _interpreta_sessione_myoton(self, parametri_medi, n_misurazioni, muscoli_testati):
        """Genera testo interpretativo per la sessione Myoton (stato_generale, tensione, elasticità)."""
        stato = []
        stiff = parametri_medi.get('stiffness')
        health = parametri_medi.get('tissue_health_score')
        freq = parametri_medi.get('frequency')
        decrement = parametri_medi.get('decrement')

        if stiff is not None:
            if stiff > 400:
                stato.append("Rigidità muscolare elevata")
            elif stiff > 250:
                stato.append("Rigidità moderata")
            else:
                stato.append("Rigidità nella norma")

        if health is not None:
            if health < 0.4:
                stato.append("indice salute tessutale ridotto")
            elif health >= 0.6:
                stato.append("buon indice di salute tessutale")

        if freq is not None and freq > 18:
            stato.append("frequenza di oscillazione elevata")

        stato_generale = "; ".join(stato) if stato else f"{n_misurazioni} misurazioni MyotonPRO"
        if muscoli_testati:
            stato_generale += f" — Muscoli: {', '.join(muscoli_testati[:5])}"
            if len(muscoli_testati) > 5:
                stato_generale += f" (+{len(muscoli_testati) - 5})"

        return {
            'stato_generale': stato_generale,
            'tensione_tessuti': 'elevata' if (stiff is not None and stiff > 350) else 'moderata/normale',
            'elasticita': 'ridotta' if (decrement is not None and decrement < 0.5) else 'adeguata',
        }

    def get_statistiche_muscolo(self, paziente_id, muscolo):
        """Recupera statistiche per un muscolo specifico"""
        query = """
        SELECT 
            COUNT(*) as conteggio,
            AVG(frequency) as freq_media,
            AVG(stiffness) as stiff_media,
            AVG(decrement) as decrement_medio,
            AVG(relaxation) as relaxation_medio,
            AVG(creep) as creep_medio,
            AVG(tissue_health_score) as health_medio
        FROM myoton_measurements 
        WHERE paziente_id = ? AND muscolo = ?
        """
        # ✅ CORREZIONE: Gestione context manager
        try:
            return self.db.fetch_one(query, (paziente_id, muscolo))
        except AttributeError:
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute(query, (paziente_id, muscolo))
                    row = cursor.fetchone()
                    if row:
                        columns = [col[0] for col in cursor.description]
                        return dict(zip(columns, row))
                    return None
            except Exception as e:
                print(f"❌ Errore recupero statistiche myoton: {e}")
                return None