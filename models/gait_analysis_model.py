# models/gait_analysis_model.py
import pandas as pd
import sqlite3
from datetime import datetime
import json
import io

class GaitAnalysisModel:
    def __init__(self, db_manager):
        self.db = db_manager
    
    def init_gait_tables(self):
        """Inizializza le tabelle per i dati di Gait Analysis"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale sessioni gait
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS gait_sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_acquisizione DATE NOT NULL,
                    data_caricamento DATETIME DEFAULT CURRENT_TIMESTAMP,
                    tipo_esame TEXT NOT NULL, -- 'IWALK', 'ITUG', 'ISway', etc.
                    protocollo_utilizzato TEXT,
                    durata_esame_secondi REAL,
                    n_cicli_cammino INTEGER,
                    operatore TEXT,
                    note TEXT,
                    file_origine TEXT,
                    -- Metadati dal file
                    study_name TEXT,
                    subject_id TEXT,
                    session_date TEXT,
                    test_date TEXT,
                    sensor_placement TEXT,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    UNIQUE(paziente_id, data_acquisizione, file_origine)
                )
            ''')
            
            # Tabella parametri gait principali
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS gait_parametri (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessione_id INTEGER NOT NULL,
                    parametro_nome TEXT NOT NULL,
                    parametro_valore REAL,
                    parametro_unita TEXT,
                    valore_normativo_medio REAL,
                    valore_normativo_sd REAL,
                    coef_variazione_normativo REAL,
                    percentile REAL,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (sessione_id) REFERENCES gait_sessioni (id) ON DELETE CASCADE,
                    UNIQUE(sessione_id, parametro_nome)
                )
            ''')
            
            # Tabella per dati ciclo per ciclo
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS gait_cicli (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessione_id INTEGER NOT NULL,
                    numero_ciclo INTEGER NOT NULL,
                    lato TEXT NOT NULL, -- 'L' (left), 'R' (right), 'Overall'
                    -- Parametri principali per ciclo
                    stride_length REAL,
                    stride_velocity REAL,
                    cadence REAL,
                    gait_cycle_time REAL,
                    double_support REAL,
                    swing REAL,
                    stance REAL,
                    rom_shank REAL,
                    rom_knee REAL,
                    peak_shank_velocity REAL,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (sessione_id) REFERENCES gait_sessioni (id) ON DELETE CASCADE,
                    UNIQUE(sessione_id, numero_ciclo, lato)
                )
            ''')
            
            # Tabella analisi clinica
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS gait_analisi (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessione_id INTEGER NOT NULL,
                    -- Classificazione
                    profilo_clinico TEXT DEFAULT 'Normale',
                    livello_simmetria TEXT DEFAULT 'Simmetrico',
                    -- Punteggi
                    punteggio_funzionale INTEGER DEFAULT 0,
                    indice_asimmetria REAL DEFAULT 0,
                    -- Indicatori chiave
                    velocita_cammino_media REAL,
                    lunghezza_passo_media REAL,
                    cadenza_media REAL,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (sessione_id) REFERENCES gait_sessioni (id) ON DELETE CASCADE,
                    UNIQUE(sessione_id)
                )
            ''')
            
            # Tabella raccomandazioni
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS gait_raccomandazioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    analisi_id INTEGER NOT NULL,
                    tipo_raccomandazione TEXT DEFAULT 'generale',
                    priorita INTEGER DEFAULT 2,
                    testo_raccomandazione TEXT NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (analisi_id) REFERENCES gait_analisi (id) ON DELETE CASCADE
                )
            ''')
            
            # Indici per performance
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_gait_paziente_data 
                ON gait_sessioni(paziente_id, data_acquisizione)
            ''')
            
            conn.commit()
    
    def carica_da_csv(self, uploaded_file, paziente_id, operatore="Sistema"):
        """Carica e processa file CSV di Gait Analysis"""
        try:
            # Leggi il file CSV
            content = uploaded_file.read().decode('utf-8')
            lines = content.split('\n')
            
            # Estrai metadati dalle prime righe
            metadati = self._estrai_metadati_gait(lines)
            
            # Processa i dati delle misurazioni
            dati_gait = self._processa_dati_gait(lines)
            
            # Salva nel database
            sessione_id = self._salva_sessione_gait(
                paziente_id, metadati, dati_gait, operatore, uploaded_file.name
            )
            
            if sessione_id:
                # Esegui analisi automatica
                analisi = self._analisi_gait_automatica(dati_gait)
                self._salva_analisi_gait(sessione_id, analisi)
                
                return {
                    'success': True,
                    'sessione_id': sessione_id,
                    'n_parametri': len(dati_gait),
                    'metadati': metadati
                }
            else:
                return {'error': 'Errore nel salvataggio della sessione'}
                
        except Exception as e:
            return {'error': f'Errore nel caricamento file: {str(e)}'}
    
    def _estrai_metadati_gait(self, lines):
        """Estrai metadati dalle prime righe del file"""
        metadati = {}
        
        for line in lines[:20]:  # Cerca nei primi 20 righe
            if ',' in line:
                parts = line.split(',', 1)
                key = parts[0].strip()
                value = parts[1].strip() if len(parts) > 1 else ""
                
                # Mappa chiavi importanti
                if 'Study Name' in key:
                    metadati['study_name'] = value
                elif 'Subject Public ID' in key:
                    metadati['subject_id'] = value
                elif 'Session Date' in key:
                    metadati['session_date'] = value
                elif 'Test Date' in key:
                    metadati['test_date'] = value
                elif 'Session Type' in key:
                    metadati['tipo_esame'] = value
                elif 'Sensor Placement' in key:
                    metadati['sensor_placement'] = value
                elif 'File Name' in key:
                    metadati['file_name'] = value
        
        # Determina tipo di esame
        if 'tipo_esame' in metadati:
            if 'IWalk' in metadati['tipo_esame']:
                metadati['tipo_esame_codice'] = 'IWALK'
            elif 'ITUG' in metadati['tipo_esame']:
                metadati['tipo_esame_codice'] = 'ITUG'
            elif 'ISway' in metadati['tipo_esame']:
                metadati['tipo_esame_codice'] = 'ISWAY'
            else:
                metadati['tipo_esame_codice'] = 'GAIT'
        
        return metadati
    
    def _processa_dati_gait(self, lines):
        """Processa i dati delle misurazioni gait"""
        dati = []
        in_sezione_misurazioni = False
        
        for line in lines:
            line = line.strip()
            
            if not line:
                continue
                
            # Cerca l'inizio delle misurazioni
            if 'Measure, Normative Mean,' in line:
                in_sezione_misurazioni = True
                continue
                
            if in_sezione_misurazioni:
                # Processa riga di misurazione
                if line.startswith('Gait:') or line.startswith('Turn:'):
                    misurazione = self._processa_riga_misurazione(line)
                    if misurazione:
                        dati.append(misurazione)
        
        return dati
    
    def _processa_riga_misurazione(self, line):
        """Processa una singola riga di misurazione"""
        try:
            parts = line.split(',')
            if len(parts) < 8:
                return None
                
            misurazione = {
                'parametro': parts[0].strip(),
                'normative_mean': self._safe_float(parts[1]),
                'normative_sd': self._safe_float(parts[2]),
                'normative_cov': self._safe_float(parts[3]),
                'mean': self._safe_float(parts[5]),
                'cov': self._safe_float(parts[6]),
                'percentile': self._safe_float(parts[7])
            }
            
            return misurazione
            
        except Exception:
            return None
    
    def _safe_float(self, value):
        """Converte in float in modo sicuro"""
        try:
            return float(value.strip()) if value.strip() else 0.0
        except:
            return 0.0
    
    def _salva_sessione_gait(self, paziente_id, metadati, dati_gait, operatore, file_name):
        """Salva una sessione di gait analysis"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Estrai data acquisizione
                data_acquisizione = self._estrai_data_gait(metadati)
                
                # Verifica se esiste già
                cursor.execute('''
                    SELECT id FROM gait_sessioni 
                    WHERE paziente_id = ? AND data_acquisizione = ? AND file_origine = ?
                ''', (paziente_id, data_acquisizione, file_name))
                
                if cursor.fetchone():
                    # Elimina sessione esistente
                    self._elimina_sessione_esistente(paziente_id, data_acquisizione, file_name)
                
                # Inserisci nuova sessione
                cursor.execute('''
                    INSERT INTO gait_sessioni 
                    (paziente_id, data_acquisizione, tipo_esame, protocollo_utilizzato,
                     operatore, file_origine, study_name, subject_id, session_date, 
                     test_date, sensor_placement)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id, data_acquisizione,
                    metadati.get('tipo_esame_codice', 'GAIT'),
                    metadati.get('tipo_esame', ''),
                    operatore, file_name,
                    metadati.get('study_name', ''),
                    metadati.get('subject_id', ''),
                    metadati.get('session_date', ''),
                    metadati.get('test_date', ''),
                    metadati.get('sensor_placement', '')
                ))
                
                sessione_id = cursor.lastrowid
                
                # Salva parametri
                self._salva_parametri_gait(sessione_id, dati_gait)
                
                conn.commit()
                return sessione_id
                
        except Exception as e:
            print(f"Errore salvataggio sessione gait: {e}")
            return None
    
    def _estrai_data_gait(self, metadati):
        """Estrai e converti la data dall'header"""
        try:
            date_str = metadati.get('test_date') or metadati.get('session_date')
            if date_str:
                # Esempio: "Tue Nov 11 12:47:14 CET 2025"
                from datetime import datetime
                # Rimuovi il fuso orario per semplicità
                date_str_clean = ' '.join(date_str.split()[:5])
                return datetime.strptime(date_str_clean, '%a %b %d %H:%M:%S %Y').date()
        except:
            pass
        
        return datetime.now().date()
    
    def _salva_parametri_gait(self, sessione_id, dati_gait):
        """Salva i parametri gait nel database"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                for dato in dati_gait:
                    cursor.execute('''
                        INSERT INTO gait_parametri 
                        (sessione_id, parametro_nome, parametro_valore, 
                         valore_normativo_medio, valore_normativo_sd, 
                         coef_variazione_normativo, percentile)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        sessione_id,
                        dato['parametro'],
                        dato['mean'],
                        dato['normative_mean'],
                        dato['normative_sd'],
                        dato['normative_cov'],
                        dato['percentile']
                    ))
                
                conn.commit()
                return True
                
        except Exception as e:
            print(f"Errore salvataggio parametri gait: {e}")
            return False
    
    def _analisi_gait_automatica(self, dati_gait):
        """Esegui analisi automatica dei dati gait"""
        analisi = {
            'profilo_clinico': 'Normale',
            'livello_simmetria': 'Simmetrico',
            'punteggio_funzionale': 0,
            'indice_asimmetria': 0,
            'velocita_cammino_media': 0,
            'lunghezza_passo_media': 0,
            'cadenza_media': 0,
            'raccomandazioni': []
        }
        
        # Estrai parametri chiave
        parametri = {d['parametro']: d for d in dati_gait}
        
        # Analisi velocità
        if 'Gait: Stride Velocity (%stature/s)' in parametri:
            velocita = parametri['Gait: Stride Velocity (%stature/s)']['mean']
            analisi['velocita_cammino_media'] = velocita
            
            if velocita < 70:
                analisi['profilo_clinico'] = 'Alterato'
                analisi['raccomandazioni'].append({
                    'testo': 'Velocità del cammino ridotta - Valutare forza muscolare e equilibrio',
                    'tipo': 'funzionale',
                    'priorita': 1
                })
        
        # Analisi asimmetria
        if 'Gait: Stride Length Asym. (%)' in parametri:
            asimmetria = parametri['Gait: Stride Length Asym. (%)']['mean']
            analisi['indice_asimmetria'] = asimmetria
            
            if asimmetria > 10:
                analisi['livello_simmetria'] = 'Asimmetrico'
                analisi['raccomandazioni'].append({
                    'testo': 'Asimmetria significativa nel cammino - Valutare cause biomeccaniche',
                    'tipo': 'simmetria',
                    'priorita': 2
                })
        
        # Analisi cadenza
        if 'Gait: Cadence (steps/min)' in parametri:
            cadenza = parametri['Gait: Cadence (steps/min)']['mean']
            analisi['cadenza_media'] = cadenza
        
        # Calcola punteggio funzionale
        analisi['punteggio_funzionale'] = self._calcola_punteggio_funzionale(parametri)
        
        return analisi
    
    def _calcola_punteggio_funzionale(self, parametri):
        """Calcola punteggio funzionale basato su parametri chiave"""
        punteggio = 100
        
        # Penalità per velocità ridotta
        if 'Gait: Stride Velocity (%stature/s)' in parametri:
            velocita = parametri['Gait: Stride Velocity (%stature/s)']['mean']
            if velocita < 70:
                punteggio -= 20
            elif velocita < 80:
                punteggio -= 10
        
        # Penalità per asimmetria
        if 'Gait: Stride Length Asym. (%)' in parametri:
            asimmetria = parametri['Gait: Stride Length Asym. (%)']['mean']
            if asimmetria > 15:
                punteggio -= 15
            elif asimmetria > 10:
                punteggio -= 10
        
        return max(0, punteggio)
    
    def _salva_analisi_gait(self, sessione_id, analisi):
        """Salva i risultati dell'analisi gait"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Salva analisi principale
                cursor.execute('''
                    INSERT INTO gait_analisi 
                    (sessione_id, profilo_clinico, livello_simmetria, 
                     punteggio_funzionale, indice_asimmetria,
                     velocita_cammino_media, cadenza_media)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    sessione_id,
                    analisi['profilo_clinico'],
                    analisi['livello_simmetria'],
                    analisi['punteggio_funzionale'],
                    analisi['indice_asimmetria'],
                    analisi['velocita_cammino_media'],
                    analisi.get('cadenza_media', 0)
                ))
                
                analisi_id = cursor.lastrowid
                
                # Salva raccomandazioni
                for racc in analisi.get('raccomandazioni', []):
                    cursor.execute('''
                        INSERT INTO gait_raccomandazioni 
                        (analisi_id, tipo_raccomandazione, priorita, testo_raccomandazione)
                        VALUES (?, ?, ?, ?)
                    ''', (analisi_id, racc['tipo'], racc['priorita'], racc['testo']))
                
                conn.commit()
                return True
                
        except Exception as e:
            print(f"Errore salvataggio analisi gait: {e}")
            return False
    
    def get_sessioni_paziente(self, paziente_id, limit=20):
        """Recupera le sessioni gait di un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT s.*, a.profilo_clinico, a.livello_simmetria, a.punteggio_funzionale
                    FROM gait_sessioni s
                    LEFT JOIN gait_analisi a ON s.id = a.sessione_id
                    WHERE s.paziente_id = ?
                    ORDER BY s.data_acquisizione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                colonne = [desc[0] for desc in cursor.description]
                return [dict(zip(colonne, row)) for row in cursor.fetchall()]
                
        except Exception as e:
            print(f"Errore recupero sessioni gait: {e}")
            return []
    
    def get_parametri_principali_sessione(self, sessione_id):
        """Recupera i parametri principali di una sessione"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT parametro_nome, parametro_valore, valore_normativo_medio, percentile
                    FROM gait_parametri
                    WHERE sessione_id = ?
                    AND parametro_nome IN (
                        'Gait: Stride Velocity (%stature/s)',
                        'Gait: Stride Length (%stature)',
                        'Gait: Cadence (steps/min)',
                        'Gait: Stride Length Asym. (%)',
                        'Gait: Swing Asym. (%)'
                    )
                ''', (sessione_id,))
                
                return {row[0]: {
                    'valore': row[1],
                    'normativo': row[2],
                    'percentile': row[3]
                } for row in cursor.fetchall()}
                
        except Exception as e:
            print(f"Errore recupero parametri gait: {e}")
            return {}