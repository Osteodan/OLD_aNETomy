import json
import os
from datetime import datetime

class TartModel:
    def __init__(self, db_manager):
        self.db = db_manager
        self._master_anatomia_df = None
        self._init_tart_tables()
    
    def _get_master_anatomia_df(self):
        """Master anatomia via cache process-wide (condivisa con GeminiService)."""
        if self._master_anatomia_df is not None:
            return self._master_anatomia_df
        try:
            from core.master_anatomia_cache import get_master_anatomia_df

            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self._master_anatomia_df = get_master_anatomia_df(base_dir=base_dir)
        except Exception:
            self._master_anatomia_df = None
        return self._master_anatomia_df
    
    def _resolve_nodo_per_rete_ptf(self, nodo_raw):
        """Allinea il nome nodo al `Nome_Nodo` master (stessa logica usata altrove) per matching sulla rete."""
        n = (nodo_raw or "").strip()
        if not n:
            return n
        df = self._get_master_anatomia_df()
        if df is None or getattr(df, "empty", True):
            return n
        try:
            from core.master_nodo_resolve import risolvi_nome_nodo_master
            resolved = risolvi_nome_nodo_master(n, df)
            return resolved if resolved else n
        except Exception:
            return n
    
    def get_suggerimenti_nodi_master(self, termine, limit=20):
        """
        Restituisce le ipotesi più coerenti dalla tabella master per il termine dato.
        Ritorna lista di {'nome_nodo': str, 'modulo': str} da usare in UI (es. selectbox).
        """
        df = self._get_master_anatomia_df()
        if df is None or df.empty or 'Nome_Nodo' not in df.columns:
            return []
        t = (termine or '').strip().lower()
        if len(t) < 2:
            return []
        try:
            nomi = df['Nome_Nodo'].astype(str).str.strip().str.lower()
            mod_col = 'Modulo_Biomeccanico' if 'Modulo_Biomeccanico' in df.columns else 'Modulo'
            mask = nomi.str.contains(t, regex=False, na=False)
            if 'Regione_Anatomica' in df.columns:
                reg = df['Regione_Anatomica'].astype(str).str.lower()
                mask = mask | reg.str.contains(t, regex=False, na=False)
            match = df[mask].drop_duplicates(subset=['Nome_Nodo']).head(limit)
            out = []
            for _, row in match.iterrows():
                nome = str(row.get('Nome_Nodo', '')).strip()
                modulo = str(row.get(mod_col, row.get('Modulo', '')) or '').strip()
                if nome:
                    out.append({'nome_nodo': nome, 'modulo': modulo})
            return out
        except Exception:
            return []
    
    def _init_tart_tables(self):
        """Inizializza le tabelle per i dati TART - VERSIONE COMPLETA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale TART - STRUTTURA CORRETTA
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tart_rilevazioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_rilevazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    nodo TEXT NOT NULL,
                    modulo TEXT NOT NULL,
                    tart_1 INTEGER DEFAULT 0,  -- 1a misurazione TART cronologica (0-3) [PTF] o T (Texture) [DS manuale]
                    tart_2 INTEGER DEFAULT 0,  -- 2a misurazione TART cronologica (0-3) [PTF] o A (Asymmetry) [DS manuale]
                    tart_3 INTEGER DEFAULT 0,  -- 3a misurazione TART cronologica (0-3) [PTF] o R (Restriction) [DS manuale]
                    tart_4 INTEGER DEFAULT 0,  -- 4a misurazione TART cronologica (0-3) [PTF] o T (Tenderness) [DS manuale]
                    tart_5 INTEGER DEFAULT 0,  -- 5a misurazione TART cronologica (0-3) [PTF] o SDSS_Score [DS manuale]
                    tart_globale INTEGER DEFAULT 0,  -- 🆕 Valore TART globale (0-3) estratto automaticamente dalla Sezione O (SDSS convertito) - NON confondere con misurazioni cronologiche
                    sdss_score INTEGER DEFAULT 0,  -- 🆕 SDSS (0-12) calcolato automaticamente da tart_globale - NON confondere con misurazioni cronologiche
                    note TEXT,
                    operatore_id INTEGER,
                    tipo_rilevazione TEXT DEFAULT 'PTF',  -- 'PTF' o 'Disfunzione_Somatica'
                    -- Nuovi campi per Disfunzione Somatica
                    codice_icd TEXT,  -- Codice ICD-11 (es: ME93.03)
                    codice_icf TEXT,  -- Codice ICF (es: d475)
                    qualificatore_icf INTEGER,  -- Qualificatore ICF (0-4)
                    gerarchia TEXT,  -- 'Primaria' o 'Secondaria'
                    correlata_a INTEGER,  -- ID della disfunzione primaria (se secondaria)
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id),
                    FOREIGN KEY (correlata_a) REFERENCES tart_rilevazioni (id)
                )
            ''')
            
            # 🆕 Migrazione: Aggiungi colonna colloquio_id per chiave univoca UPDATE obbligatorio
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN colloquio_id INTEGER")
            except:
                pass  # Colonna già esistente
            
            # Migrazione: Aggiungi nuove colonne se non esistono (per database esistenti)
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN codice_icd TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN codice_icf TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN qualificatore_icf INTEGER")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN gerarchia TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN correlata_a INTEGER")
            except:
                pass  # Colonna già esistente
            
            # 🆕 Migrazione: Aggiungi colonne per Trigger Points (per database esistenti)
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN intensita_dolore INTEGER")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN dolore_riferito TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN pattern_riferimento TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN attivo_vs_latente TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN risposta_twitch TEXT")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN pressione_soglia REAL")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN dati_aggiuntivi TEXT")
            except:
                pass  # Colonna già esistente
            
            # 🆕 Migrazione: Aggiungi colonna stato_rilevazione (per database esistenti)
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN stato_rilevazione TEXT DEFAULT 'Validata (Palpatoria)'")
            except:
                pass  # Colonna già esistente
            
            # 🆕 Migrazione: Aggiungi colonna tipo_attivazione (per database esistenti)
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN tipo_attivazione TEXT DEFAULT 'Robot Automatica'")
            except:
                pass  # Colonna già esistente
            
            # 🆕 Migrazione: Aggiungi colonne dedicate per valore globale TART e SDSS (per evitare confusione con misurazioni cronologiche)
            # tart_globale: valore TART globale (0-3) estratto dalla Sezione O (SDSS convertito)
            # sdss_score: SDSS (0-12) calcolato da tart_globale
            # Questi campi sono separati da tart_1-5 che sono usati per misurazioni cronologiche o parametri T-A-R-T
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN tart_globale INTEGER DEFAULT 0")
            except:
                pass  # Colonna già esistente
            
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN sdss_score INTEGER DEFAULT 0")
            except:
                pass  # Colonna già esistente
            
            # 🆕 Migrazione: Aggiungi colonna nome_originale (per database esistenti)
            try:
                cursor.execute("ALTER TABLE tart_rilevazioni ADD COLUMN nome_originale TEXT")
            except:
                pass  # Colonna già esistente
            
            conn.commit()
            
            # Tabella per i moduli TART
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tart_moduli (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT UNIQUE NOT NULL,
                    descrizione TEXT,
                    nodi TEXT NOT NULL,  -- JSON array di nodi
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Inserisci i moduli predefiniti
            moduli_predefiniti = [
                {
                    'nome': 'Modulo Podalico-Crurale DX',
                    'descrizione': 'Arto inferiore destro - componente podalica e crurale',
                    'nodi': ['Aponeurosi plantare DX', 'Fascia crurale DX', 'Capsula articolare del ginocchio DX', 
                            'Aponeurosi glutea DX', 'Fascia lata DX']
                },
                {
                    'nome': 'Modulo Podalico-Crurale SN',
                    'descrizione': 'Arto inferiore sinistro - componente podalica e crurale',
                    'nodi': ['Aponeurosi plantare SN', 'Fascia crurale SN', 'Capsula articolare del ginocchio SN', 
                            'Aponeurosi glutea SN', 'Fascia lata SN']
                },
                {
                    'nome': 'Modulo Addomino-Pelvi-Crurale DX',
                    'descrizione': 'Addome, pelvi e arto inferiore destro',
                    'nodi': ['Pube DX', 'Capsula articolare coxo-femorale DX', 'Fascia iliaca DX']
                },
                {
                    'nome': 'Modulo Addomino-Pelvi-Crurale SN',
                    'descrizione': 'Addome, pelvi e arto inferiore sinistro',
                    'nodi': ['Pube SN', 'Capsula articolare coxo-femorale SN', 'Fascia iliaca SN']
                },
                {
                    'nome': 'Modulo Costo-Toraco-Lombare',
                    'descrizione': 'Colonna dorsale, lombare e strutture costo-toraciche',
                    'nodi': ['D12', 'L1', 'L3', 'D10', 'D11', 'D8', 'D9', 'L2', 'Fascia endotoracica DX', 
                            'Fascia endotoracica SN', 'Fascia iliaca SN', 'Fascia toracolombare (lamina posteriore o superficiale) SN',
                            'Fascia toracolombare (lamina posteriore o superficiale) DX', 'L4', 'L5', 'Sacro']
                },
                {
                    'nome': 'Modulo Toraco-Costale Medio',
                    'descrizione': 'Regione toracica media e costale',
                    'nodi': ['D7', 'D6', 'D5']
                },
                {
                    'nome': 'Modulo Scapolo-Palmare DX',
                    'descrizione': 'Arto superiore destro - scapolare e palmare',
                    'nodi': ['Capsula articolare gleno-omerale DX', 'Aponeurosi palmare DX', 'Fascia brachiale DX']
                },
                {
                    'nome': 'Modulo Scapolo-Palmare SN',
                    'descrizione': 'Arto superiore sinistro - scapolare e palmare',
                    'nodi': ['Capsula articolare gleno-omerale SN', 'Aponeurosi palmare SN', 'Fascia brachiale SN']
                },
                {
                    'nome': 'Modulo Sterno-Pettorale',
                    'descrizione': 'Regione sternale e pettorale',
                    'nodi': ['Clavicola DX', 'Clavicola SN', 'Osso Sterno']
                },
                {
                    'nome': 'Modulo Cranio-Facciale',
                    'descrizione': 'Regione cranica e facciale',
                    'nodi': ['Fascia cervicale superficiale DX', 'Sfenoide', 'Fascia cervicale superficiale SN',
                            'Capsula articolare temporomandibolare DX', 'Capsula articolare temporomandibolare SN']
                },
                {
                    'nome': 'Modulo Occipito-Cervico-Toracico',
                    'descrizione': 'Occipite, cervicale e toracico superiore',
                    'nodi': ['C1', 'C2', 'Dura madre craniale DX', 'Dura madre craniale SN', 'Dura madre spinale',
                            'Fascia cervicale profonda', 'Occipite']
                }
            ]
            
            for modulo in moduli_predefiniti:
                cursor.execute('''
                    INSERT OR IGNORE INTO tart_moduli (nome, descrizione, nodi)
                    VALUES (?, ?, ?)
                ''', (modulo['nome'], modulo['descrizione'], json.dumps(modulo['nodi'])))
            
            # Tabelle aNETomy: definizioni tabelle (es. SPC) e nodi per tabella
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS anetomy_tabelle (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT UNIQUE NOT NULL,
                    descrizione TEXT,
                    tipo TEXT DEFAULT 'SPC',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS anetomy_tabella_nodi (
                    tabella_id INTEGER NOT NULL,
                    nodo TEXT NOT NULL,
                    modulo TEXT,
                    PRIMARY KEY (tabella_id, nodo),
                    FOREIGN KEY (tabella_id) REFERENCES anetomy_tabelle(id)
                )
            ''')
            # Precompilazione Tabella SPC aNETomy (55 nodi da moduli PTF)
            nodi_spc = []
            for m in moduli_predefiniti:
                nodi_spc.extend(m['nodi'])
            nodi_spc = sorted(set(nodi_spc))
            cursor.execute('INSERT OR IGNORE INTO anetomy_tabelle (id, nome, descrizione, tipo) VALUES (1, ?, ?, ?)',
                ('Tabella SPC aNETomy', '55 nodi standardizzati per analisi PTF', 'SPC'))
            for nodo in nodi_spc:
                modulo_nodo = next((m['nome'] for m in moduli_predefiniti if nodo in m['nodi']), 'Modulo Generico')
                cursor.execute('INSERT OR IGNORE INTO anetomy_tabella_nodi (tabella_id, nodo, modulo) VALUES (1, ?, ?)', (nodo, modulo_nodo))
            
            # Dizionario arricchibile per estrazione DS da Sezione O (termine -> nodo)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS dizionario_estrazione_ds (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    termine TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    nodo TEXT NOT NULL,
                    bilaterale INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    note TEXT
                )
            ''')
            # Termini nuovi rilevati durante l'analisi, da sottoporre a revisione utente (poi arricchiscono il dizionario)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS termini_nuovi_da_revisione (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    colloquio_id INTEGER NOT NULL,
                    termine TEXT NOT NULL,
                    occorrenze INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(colloquio_id, termine)
                )
            ''')
            
            conn.commit()
    
    def salva_rilevazione_tart(self, paziente_id, nodo, modulo, tart_measurements, note="", operatore_id=None, tipo_rilevazione="PTF", misurazione_numero=None, colloquio_id=None, stato_rilevazione="🤖 Automatica", data_rilevazione=None):
        """
        🆕 UPDATE OBBLIGATORIO: Salva una rilevazione TART con gestione delle 5 misurazioni cronologiche
        Usa chiave univoca: paziente_id + colloquio_id + nodo
        Se esiste già un record per questa chiave, esegue UPDATE invece di INSERT
        data_rilevazione: se fornita (es. data colloquio), viene usata come data seduta per analisi predittiva su più sedute.

        Args:
            paziente_id: ID del paziente
            nodo: Nome del nodo anatomico
            modulo: Nome del modulo anatomico
            tart_measurements: Dizionario con i valori TART o valore singolo
            note: Note aggiuntive
            operatore_id: ID dell'operatore
            tipo_rilevazione: Tipo di rilevazione ('PTF' o 'Disfunzione_Somatica')
            misurazione_numero: Numero della misurazione cronologica (1-5). Se None, usa la prossima disponibile
            colloquio_id: ID del colloquio (opzionale, ma raccomandato per chiave univoca precisa)
            stato_rilevazione: Stato della rilevazione (default: "🤖 Automatica" per dati estratti automaticamente)
            data_rilevazione: Data della seduta/visita (es. data_colloquio); se None usa CURRENT_TIMESTAMP
        """
        import logging
        logger = logging.getLogger(__name__)
        
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # 🆕 UPDATE OBBLIGATORIO: Verifica se esiste già una rilevazione per questa chiave univoca
            # 🆕 ANTI-DUPLICATO MIGLIORATO: Cerca prima per nodo nello stesso colloquio (indipendentemente dal tipo)
            # per evitare duplicati quando lo stesso nodo viene salvato con tipi diversi (PTF, Disfunzione_Somatica, ecc.)
            # Se colloquio_id è disponibile, usa quello (più preciso)
            # Altrimenti usa la data come fallback (per retrocompatibilità)
            rilevazione_esistente = None
            
            if colloquio_id:
                # 🆕 PRIORITÀ 1: Cerca per nodo nello stesso colloquio (indipendentemente dal tipo_rilevazione)
                # Questo evita duplicati quando lo stesso nodo viene salvato con tipi diversi
                cursor.execute('''
                    SELECT id, tart_1, tart_2, tart_3, tart_4, tart_5, tart_globale, sdss_score, note, data_rilevazione, tipo_attivazione, tipo_rilevazione
                    FROM tart_rilevazioni
                    WHERE paziente_id = ? AND colloquio_id = ? AND nodo = ? AND modulo = ?
                    ORDER BY data_rilevazione DESC
                    LIMIT 1
                ''', (paziente_id, colloquio_id, nodo, modulo))
                
                result = cursor.fetchone()
                if result:
                    rilevazione_esistente = {
                        'id': result[0],
                        'tart_1': result[1],
                        'tart_2': result[2],
                        'tart_3': result[3],
                        'tart_4': result[4],
                        'tart_5': result[5],
                        'tart_globale': result[6] if len(result) > 6 else 0,
                        'sdss_score': result[7] if len(result) > 7 else 0,
                        'note': result[8] if len(result) > 8 else '',
                        'data_rilevazione': result[9] if len(result) > 9 else None,
                        'tipo_attivazione': result[10] if len(result) > 10 else None,
                        'tipo_rilevazione_esistente': result[11] if len(result) > 11 else None
                    }
            else:
                # 🆕 FALLBACK: Se colloquio_id non disponibile, cerca per tipo_rilevazione + data (per retrocompatibilità)
                cursor.execute('''
                    SELECT id, tart_1, tart_2, tart_3, tart_4, tart_5, tart_globale, sdss_score, note, data_rilevazione, tipo_attivazione
                    FROM tart_rilevazioni
                    WHERE paziente_id = ? AND nodo = ? AND modulo = ? AND tipo_rilevazione = ?
                    AND DATE(data_rilevazione) = DATE('now')
                    ORDER BY data_rilevazione DESC
                    LIMIT 1
                ''', (paziente_id, nodo, modulo, tipo_rilevazione))
                
                result = cursor.fetchone()
                if result:
                    rilevazione_esistente = {
                        'id': result[0],
                        'tart_1': result[1],
                        'tart_2': result[2],
                        'tart_3': result[3],
                        'tart_4': result[4],
                        'tart_5': result[5],
                        'tart_globale': result[6] if len(result) > 6 else 0,
                        'sdss_score': result[7] if len(result) > 7 else 0,
                        'note': result[8] if len(result) > 8 else '',
                        'data_rilevazione': result[9] if len(result) > 9 else None,
                        'tipo_attivazione': result[10] if len(result) > 10 else None
                    }
            
            result = cursor.fetchone()
            if result:
                rilevazione_esistente = {
                    'id': result[0],
                    'tart_1': result[1],
                    'tart_2': result[2],
                    'tart_3': result[3],
                    'tart_4': result[4],
                    'tart_5': result[5],
                    'note': result[6],
                    'data_rilevazione': result[7],
                    'tipo_attivazione': result[8] if len(result) > 8 else None
                }
            
            # 🆕 Estrazioni automatiche: salvano SOLO tart_globale (sdss_score=0; il manuale usa SDSS→tart_globale)
            # Misurazioni cronologiche (tart_1-5) sono gestite separatamente solo per analisi predittiva
            
            # Estrai il valore TART globale
            if isinstance(tart_measurements, (int, float)):
                tart_globale_value = int(tart_measurements)
            elif isinstance(tart_measurements, dict):
                tart_globale_value = tart_measurements.get('tart_globale', tart_measurements.get('tart_score', 0))
            else:
                tart_globale_value = 0
            
            # Valida il valore TART globale
            if tart_globale_value < 0 or tart_globale_value > 3:
                raise ValueError(f"Valore TART globale deve essere tra 0 e 3, ricevuto: {tart_globale_value}")
            
            # 🆕 CALCOLO SDSS da valore TART globale (0-3) → SDSS (0-12)
            # Il valore TART globale rappresenta il SDSS convertito:
            # - TART 0 → SDSS 0-3 (media: 1.5)
            # - TART 1 → SDSS 4-6 (media: 5)
            # - TART 2 → SDSS 7-9 (media: 8)
            # - TART 3 → SDSS 10-12 (media: 11)
            # Per coerenza, usiamo il valore medio del range SDSS
            sdss_score_value = 0
            if tart_globale_value == 0:
                sdss_score_value = 1.5  # SDSS 0-3 (media)
            elif tart_globale_value == 1:
                sdss_score_value = 5    # SDSS 4-6 (media)
            elif tart_globale_value == 2:
                sdss_score_value = 8    # SDSS 7-9 (media)
            elif tart_globale_value == 3:
                sdss_score_value = 11   # SDSS 10-12 (media)
            
            # Arrotonda SDSS a intero per coerenza
            sdss_score_value = int(round(sdss_score_value))
            # Acquisizione automatica (estrazione da Sezione O): non memorizzare SDSS; resta 0 (il manuale usa SDSS → tart_globale)
            if misurazione_numero is None:
                sdss_score_value = 0
            
            # 🆕 GESTIONE MISURAZIONI CRONOLOGICHE (solo se misurazione_numero è specificato)
            # Se misurazione_numero è None, stiamo salvando un'estrazione automatica (usa solo tart_globale e sdss_score)
            # Se misurazione_numero è specificato (1-5), stiamo salvando una misurazione cronologica (usa tart_1-5)
            tart_value = 0
            if misurazione_numero is not None:
                # Determina quale misurazione cronologica salvare
                if misurazione_numero < 1 or misurazione_numero > 5:
                    raise ValueError(f"Numero misurazione deve essere tra 1 e 5, ricevuto: {misurazione_numero}")
                
                # Estrai il valore per la misurazione cronologica
                if isinstance(tart_measurements, (int, float)):
                    tart_value = int(tart_measurements)
                elif isinstance(tart_measurements, dict):
                    tart_value = tart_measurements.get(f'tart_{misurazione_numero}', tart_measurements.get('tart_score', 0))
                else:
                    tart_value = 0
                
                # Valida il valore TART per misurazione cronologica
                if tart_value < 0 or tart_value > 3:
                    raise ValueError(f"Valore TART per misurazione cronologica deve essere tra 0 e 3, ricevuto: {tart_value}")
            else:
                # 🆕 Se misurazione_numero è None, stiamo salvando un'estrazione automatica
                # NON usare tart_1-5, solo tart_globale e sdss_score
                misurazione_numero = None
            
            if rilevazione_esistente:
                # 🆕 CORREZIONE: Se esiste già una rilevazione nello stesso giorno, SEMPRE fare UPDATE
                # Trasforma l'etichetta da "Automatica" a "Validata/Manuale" invece di creare un secondo record
                
                # Recupera valori esistenti
                tart_fields = {
                    'tart_1': rilevazione_esistente.get('tart_1', 0),
                    'tart_2': rilevazione_esistente.get('tart_2', 0),
                    'tart_3': rilevazione_esistente.get('tart_3', 0),
                    'tart_4': rilevazione_esistente.get('tart_4', 0),
                    'tart_5': rilevazione_esistente.get('tart_5', 0)
                }
                
                # 🆕 GESTIONE SEPARATA: Estrazioni automatiche vs Misurazioni cronologiche
                if misurazione_numero is None:
                    # 🆕 ESTRAZIONE AUTOMATICA: Aggiorna SOLO tart_globale (sdss_score=0), NON toccare tart_1-5
                    tart_globale_value = tart_globale_value  # Valore TART globale estratto (0-3)
                    # sdss_score_value già impostato a 0 per acquisizione automatica (vedi sopra)
                    # NON modificare tart_fields (tart_1-5 rimangono invariati per misurazioni cronologiche)
                    misurazione_nuova = False  # Non è una nuova misurazione cronologica
                else:
                    # 🆕 MISURAZIONE CRONOLOGICA: Aggiorna solo tart_1-5 corrispondente, NON toccare tart_globale e sdss_score
                    # Verifica se stiamo aggiungendo una nuova misurazione o modificando una esistente
                    misurazione_esistente = tart_fields[f'tart_{misurazione_numero}'] > 0
                    misurazione_nuova = not misurazione_esistente
                    
                    # Aggiorna solo il campo della misurazione cronologica corrente
                    tart_fields[f'tart_{misurazione_numero}'] = tart_value
                    
                    # Mantieni tart_globale e sdss_score esistenti (non modificare per misurazioni cronologiche)
                    tart_globale_value = rilevazione_esistente.get('tart_globale', 0)
                    sdss_score_value = rilevazione_esistente.get('sdss_score', 0)
                
                # Aggiorna anche le note se fornite
                note_finali = note if note else rilevazione_esistente.get('note', '')
                
                # 🆕 CORREZIONE: Mantieni tipo_attivazione originale se è "Robot Automatica"
                # NON cambiare automaticamente a "Mano Manuale" durante UPDATE automatici
                # Solo la modifica manuale nella dashboard deve cambiare a "Mano Manuale"
                tipo_attivazione_aggiornato = rilevazione_esistente.get('tipo_attivazione', 'Robot Automatica')
                # NON cambiare tipo_attivazione se è già "Robot Automatica" - rimane automatica
                
                # 🆕 ANTI-DUPLICATO: Se il tipo_rilevazione è diverso, aggiornalo
                # Questo evita duplicati quando lo stesso nodo viene salvato con tipi diversi
                tipo_rilevazione_aggiornato = tipo_rilevazione
                if 'tipo_rilevazione_esistente' in rilevazione_esistente:
                    tipo_rilevazione_esistente = rilevazione_esistente.get('tipo_rilevazione_esistente')
                    if tipo_rilevazione_esistente and tipo_rilevazione_esistente != tipo_rilevazione:
                        tipo_rilevazione_aggiornato = tipo_rilevazione
                else:
                    # Se non abbiamo il tipo_rilevazione_esistente, usa quello corrente
                    tipo_rilevazione_aggiornato = tipo_rilevazione
                
                # 🆕 UPDATE OBBLIGATORIO: Aggiorna anche colloquio_id se fornito
                # ✅ CORREZIONE: Aggiorna data_rilevazione solo se stiamo aggiungendo una NUOVA misurazione (usa data colloquio se fornita)
                # Se stiamo modificando una misurazione esistente, mantieni la data originale
                if misurazione_nuova:
                    # Nuova misurazione: usa data_rilevazione (es. data colloquio) se fornita, altrimenti CURRENT_TIMESTAMP
                    dr_val = data_rilevazione if data_rilevazione else (datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                    cursor.execute('''
                        UPDATE tart_rilevazioni 
                        SET tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?, 
                            tart_globale = ?, sdss_score = ?,
                            note = ?, data_rilevazione = ?, tipo_attivazione = ?, 
                            colloquio_id = ?, tipo_rilevazione = ?, stato_rilevazione = ?
                        WHERE id = ?
                    ''', (tart_fields['tart_1'], tart_fields['tart_2'], tart_fields['tart_3'], 
                          tart_fields['tart_4'], tart_fields['tart_5'], 
                          tart_globale_value, sdss_score_value,
                          note_finali, dr_val,
                          tipo_attivazione_aggiornato, colloquio_id, tipo_rilevazione_aggiornato, 
                          stato_rilevazione, rilevazione_esistente['id']))
                else:
                    # Modifica misurazione esistente: mantieni la data originale ma aggiorna tipo_attivazione, colloquio_id, tipo_rilevazione, stato_rilevazione, tart_globale e sdss_score
                    cursor.execute('''
                        UPDATE tart_rilevazioni 
                        SET tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?, 
                            tart_globale = ?, sdss_score = ?,
                            note = ?, tipo_attivazione = ?, colloquio_id = ?, tipo_rilevazione = ?, stato_rilevazione = ?
                        WHERE id = ?
                    ''', (tart_fields['tart_1'], tart_fields['tart_2'], tart_fields['tart_3'], 
                          tart_fields['tart_4'], tart_fields['tart_5'], 
                          tart_globale_value, sdss_score_value,
                          note_finali, 
                          tipo_attivazione_aggiornato, colloquio_id, tipo_rilevazione_aggiornato, 
                          stato_rilevazione, rilevazione_esistente['id']))
                
                conn.commit()
                logger.warning(f"  - tipo_attivazione: {tipo_attivazione_aggiornato} (era: {rilevazione_esistente.get('tipo_attivazione', 'N/A')})")
                return rilevazione_esistente['id']
            else:
                # CREA una nuova rilevazione
                tart_fields = {
                    'tart_1': 0, 'tart_2': 0, 'tart_3': 0, 'tart_4': 0, 'tart_5': 0
                }
                
                # 🆕 GESTIONE SEPARATA: Estrazioni automatiche vs Misurazioni cronologiche
                if misurazione_numero is None:
                    # 🆕 ESTRAZIONE AUTOMATICA: Salva SOLO tart_globale (sdss_score=0), NON in tart_1-5
                    tart_globale_value = tart_globale_value  # Valore TART globale estratto (0-3)
                    # sdss_score_value già impostato a 0 per acquisizione automatica (vedi sopra)
                    # tart_fields rimane tutto a 0 (tart_1-5 riservati a misurazioni cronologiche future)
                    misurazione_nuova = False  # Non è una misurazione cronologica
                else:
                    # 🆕 MISURAZIONE CRONOLOGICA: Salva in tart_1-5 corrispondente, NON in tart_globale e sdss_score
                    tart_fields[f'tart_{misurazione_numero}'] = tart_value
                    tart_globale_value = 0  # Non usato per misurazioni cronologiche
                    sdss_score_value = 0     # Non usato per misurazioni cronologiche
                    misurazione_nuova = True  # Nuova misurazione cronologica
                
                # 🆕 INSERT con colloquio_id, tipo_attivazione, stato_rilevazione, tart_globale, sdss_score e data_rilevazione (data seduta se fornita)
                dr_val = data_rilevazione if data_rilevazione else (datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                cursor.execute('''
                    INSERT INTO tart_rilevazioni 
                    (paziente_id, nodo, modulo, tart_1, tart_2, tart_3, tart_4, tart_5, tart_globale, sdss_score, note, operatore_id, tipo_rilevazione, colloquio_id, tipo_attivazione, stato_rilevazione, data_rilevazione)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, nodo, modulo, 
                      tart_fields['tart_1'], tart_fields['tart_2'], tart_fields['tart_3'],
                      tart_fields['tart_4'], tart_fields['tart_5'],
                      tart_globale_value, sdss_score_value,
                      note, operatore_id, tipo_rilevazione, colloquio_id, 'Robot Automatica', stato_rilevazione, dr_val))
                
                rilevazione_id = cursor.lastrowid
                conn.commit()
                
                
                return rilevazione_id
    
    def salva_ptf_prima_misurazione_nodo(
        self,
        paziente_id,
        nodo,
        modulo,
        valore_0_3,
        operatore_id=None,
        note="P1 da tabella aNETomy",
    ):
        """
        Salva/aggiorna la **1ª misurazione PTF** (tart_1) per il nodo nel modulo.
        Usato per allineare P1 a gravità DS o per modifica manuale dalla tabella unificata.
        """
        nodo = (nodo or "").strip()
        modulo = (modulo or "").strip()
        if not nodo or not modulo:
            return None
        v = max(0, min(3, int(valore_0_3 or 0)))
        return self.salva_rilevazione_tart(
            paziente_id=paziente_id,
            nodo=nodo,
            modulo=modulo,
            tart_measurements=v,
            note=note or "P1 tabella aNETomy",
            operatore_id=operatore_id,
            tipo_rilevazione="PTF",
            misurazione_numero=1,
            colloquio_id=None,
            stato_rilevazione="✋ Manuale",
        )
    
    def salva_disfunzione_somatica(self, paziente_id, nodo, modulo, tart_t, tart_a, tart_r, tart_tenderness,
                                   note="", operatore_id=None, codice_icd=None, codice_icf=None, 
                                   qualificatore_icf=None, gerarchia=None, correlata_a=None, 
                                   stato_rilevazione="🤖 Automatica", colloquio_id=None, data_rilevazione=None):
        """
        Salva una disfunzione somatica con i 4 parametri TART separati
        🆕 MODIFICA: Supporta UPSERT basato su paziente_id + colloquio_id + nodo. data_rilevazione = data seduta (es. data_colloquio).

        Args:
            paziente_id: ID del paziente
            nodo: Nome del nodo/regione anatomica
            modulo: Nome del modulo anatomico
            tart_t: Texture (0-3) - usato anche come gravità se altri parametri sono 0
            tart_a: Asymmetry (0-3)
            tart_r: Restriction (0-3)
            tart_tenderness: Tenderness (0-3)
            note: Note aggiuntive
            operatore_id: ID dell'operatore
            codice_icd: Codice ICD-11 (es: ME93.03)
            codice_icf: Codice ICF (es: d475)
            qualificatore_icf: Qualificatore ICF (0-4)
            gerarchia: 'Primaria' o 'Secondaria'
            correlata_a: ID della disfunzione primaria (se secondaria)
            stato_rilevazione: Stato della rilevazione (default: "🤖 Automatica" per dati estratti automaticamente)
            colloquio_id: ID del colloquio (opzionale, per UPSERT preciso)
        """
        # Calcola SDSS_Score (somma T+A+R+T, max 12)
        sdss_score = tart_t + tart_a + tart_r + tart_tenderness
        
        # 🆕 Calcola valore globale per tart_1 (gravità 0-3)
        # Se tutti i parametri sono 0 tranne tart_t, usa tart_t come gravità
        if tart_a == 0 and tart_r == 0 and tart_tenderness == 0:
            valore_globale = tart_t  # Gravità diretta
        else:
            # Se ci sono parametri multipli, calcola gravità da SDSS
            if sdss_score <= 3:
                valore_globale = 0
            elif sdss_score <= 6:
                valore_globale = 1
            elif sdss_score <= 9:
                valore_globale = 2
            else:
                valore_globale = 3
        
        # Valida i valori TART
        for val, nome in [(tart_t, 'T'), (tart_a, 'A'), (tart_r, 'R'), (tart_tenderness, 'Tenderness')]:
            if val < 0 or val > 3:
                raise ValueError(f"Valore TART {nome} deve essere tra 0 e 3, ricevuto: {val}")
        
        # Valida qualificatore ICF se fornito
        if qualificatore_icf is not None and (qualificatore_icf < 0 or qualificatore_icf > 4):
            raise ValueError(f"Qualificatore ICF deve essere tra 0 e 4, ricevuto: {qualificatore_icf}")
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # 🆕 UPSERT: Cerca per nodo nello stesso colloquio (se colloquio_id disponibile)
            rilevazione_esistente = None
            if colloquio_id:
                cursor.execute('''
                    SELECT id FROM tart_rilevazioni
                    WHERE paziente_id = ? AND colloquio_id = ? AND nodo = ? AND modulo = ? AND tipo_rilevazione = 'Disfunzione_Somatica'
                    ORDER BY data_rilevazione DESC
                    LIMIT 1
                ''', (paziente_id, colloquio_id, nodo, modulo))
                result = cursor.fetchone()
                if result:
                    rilevazione_esistente = {'id': result[0]}
            else:
                # Fallback: cerca senza colloquio_id
                rilevazione_esistente = self.get_rilevazione_nodo(paziente_id, nodo, modulo, "Disfunzione_Somatica")
            
            dr_val = data_rilevazione if data_rilevazione else (datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            if rilevazione_esistente:
                # 🆕 UPDATE: Aggiorna la disfunzione esistente (data_rilevazione = data seduta se fornita)
                cursor.execute('''
                    UPDATE tart_rilevazioni 
                    SET tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?, 
                        note = ?, codice_icd = ?, codice_icf = ?, qualificatore_icf = ?,
                        gerarchia = ?, correlata_a = ?, stato_rilevazione = ?, 
                        colloquio_id = ?, data_rilevazione = ?
                    WHERE id = ?
                ''', (valore_globale, tart_t, tart_a, tart_r, tart_tenderness, note, 
                      codice_icd, codice_icf, qualificatore_icf, gerarchia, correlata_a,
                      stato_rilevazione, colloquio_id, dr_val, rilevazione_esistente['id']))
                conn.commit()
                return rilevazione_esistente['id']
            else:
                # 🆕 INSERT: Crea nuova disfunzione somatica (data_rilevazione = data seduta se fornita)
                cursor.execute('''
                    INSERT INTO tart_rilevazioni 
                    (paziente_id, nodo, modulo, tart_1, tart_2, tart_3, tart_4, tart_5, 
                     note, operatore_id, tipo_rilevazione, codice_icd, codice_icf, 
                     qualificatore_icf, gerarchia, correlata_a, stato_rilevazione, tipo_attivazione, colloquio_id, data_rilevazione)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, nodo, modulo, valore_globale, tart_t, tart_a, tart_r, tart_tenderness,
                      note, operatore_id, "Disfunzione_Somatica", codice_icd, codice_icf,
                      qualificatore_icf, gerarchia, correlata_a, stato_rilevazione, 'Robot Automatica', colloquio_id, dr_val))
                conn.commit()
                return cursor.lastrowid
    
    def update_rilevazione_ds_by_id(self, rilevazione_id, nodo, modulo, tart_t, tart_a, tart_r, tart_tenderness,
                                    note="", stato_rilevazione=None, operatore_id=None):
        """Aggiorna una rilevazione DS per id (nodo, modulo, TART, note). Usato quando il terapista corregge."""
        sdss = tart_t + tart_a + tart_r + tart_tenderness
        if tart_a == 0 and tart_r == 0 and tart_tenderness == 0:
            valore_globale = tart_t
        else:
            valore_globale = 0 if sdss <= 3 else (1 if sdss <= 6 else (2 if sdss <= 9 else 3))
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE tart_rilevazioni SET
                    nodo = ?, modulo = ?, tart_1 = ?, tart_2 = ?, tart_3 = ?, tart_4 = ?, tart_5 = ?,
                    note = ?, stato_rilevazione = COALESCE(?, stato_rilevazione), data_rilevazione = CURRENT_TIMESTAMP
                WHERE id = ? AND tipo_rilevazione = 'Disfunzione_Somatica'
            ''', (nodo, modulo, valore_globale, tart_t, tart_a, tart_r, tart_tenderness, note, stato_rilevazione, rilevazione_id))
            conn.commit()
        return True
    
    def aggiorna_dizionario_da_correzione(self, note_originale, nuovo_nodo):
        """
        Se la nota contiene "Termine: '...'", estrae il termine e aggiorna il dizionario
        con termine → nuovo_nodo (così il sistema impara dalla correzione del terapista).
        Restituisce True se il dizionario è stato aggiornato.
        """
        if not note_originale or not nuovo_nodo or not (nuovo_nodo or '').strip():
            return False
        import re
        note = str(note_originale)
        if 'Termine:' not in note and "termine:" not in note.lower():
            return False
        m = re.search(r"Termine:\s*['\"]([^'\"]+)['\"]", note, re.IGNORECASE)
        if not m:
            return False
        term = (m.group(1) or '').strip().lower()
        if len(term) < 2:
            return False
        nodo = (nuovo_nodo or '').strip()
        # Conservativo: la correzione del terapista → un solo nodo (quello scelto)
        self.aggiungi_termine_dizionario(term, nodo, bilaterale=False, note="Appreso da correzione terapista")
        return True
    
    def salva_trigger_point(self, paziente_id, nodo, modulo, intensita_dolore, 
                           dolore_riferito=None, pattern_riferimento=None, 
                           attivo_vs_latente='Latente', risposta_twitch=None,
                           pressione_soglia=None, note="", operatore_id=None,
                           dati_aggiuntivi=None, colloquio_id=None, data_rilevazione=None,
                           stato_rilevazione=None):
        """
        Salva un trigger point con tutti i suoi parametri specifici.
        
        Args:
            colloquio_id: se valorizzato (es. da analisi colloquio), UPSERT per quella seduta;
                          se None, una sola riga “corrente” per nodo+modulo (comportamento dashboard).
            data_rilevazione: timestamp seduta (es. data colloquio); default ora locale.
            stato_rilevazione: es. "🤖 Automatica" per estrazione automatica.
        """
        import json
        
        # Valida intensità dolore
        if intensita_dolore < 0 or intensita_dolore > 10:
            raise ValueError(f"Intensità dolore deve essere tra 0 e 10, ricevuto: {intensita_dolore}")
        
        # Valida attivo_vs_latente
        if attivo_vs_latente not in ['Attivo', 'Latente']:
            raise ValueError(f"attivo_vs_latente deve essere 'Attivo' o 'Latente', ricevuto: {attivo_vs_latente}")
        
        # Valida risposta_twitch se fornita
        if risposta_twitch is not None and risposta_twitch not in ['Presente', 'Assente']:
            raise ValueError(f"risposta_twitch deve essere 'Presente' o 'Assente', ricevuto: {risposta_twitch}")
        
        # Converti dati_aggiuntivi in JSON se fornito
        dati_aggiuntivi_json = None
        if dati_aggiuntivi:
            try:
                dati_aggiuntivi_json = json.dumps(dati_aggiuntivi, ensure_ascii=False)
            except Exception as e:
                print(f"⚠️ Errore conversione dati_aggiuntivi in JSON: {e}")
        
        # Quantifica trigger point per analisi (usa tart_1 per valore base)
        # tart_1 = intensità normalizzata a 0-3
        tart_1 = min(3.0, intensita_dolore / 10.0 * 3.0)
        
        # tart_2, tart_3, tart_4 = 0 per trigger points (non usati)
        tart_2 = 0
        tart_3 = 0
        tart_4 = 0
        
        # tart_5 = valore finale quantificato (0-4) per analisi funzionale
        valore_finale = tart_1
        modificatori = 0.0
        
        if attivo_vs_latente == 'Attivo':
            modificatori += 0.5
        elif attivo_vs_latente == 'Latente':
            modificatori += 0.2
        
        if risposta_twitch == 'Presente':
            modificatori += 0.3
        
        if dolore_riferito:
            modificatori += 0.2
        
        valore_finale = min(4.0, tart_1 + modificatori)
        tart_5 = valore_finale

        # Data/ora rilevazione (allineata alla seduta colloquio se passata)
        if data_rilevazione is None:
            dr_val = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        elif hasattr(data_rilevazione, 'strftime'):
            dr_val = data_rilevazione.strftime('%Y-%m-%d %H:%M:%S')
        else:
            s = str(data_rilevazione).strip()
            if not s:
                dr_val = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            elif len(s) == 10 and s[4:5] == '-' and s[7:8] == '-':
                dr_val = s + ' 00:00:00'
            else:
                dr_val = s[:19] if len(s) >= 19 else s
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            rilevazione_esistente = self.get_rilevazione_trigger_point(
                paziente_id, nodo, modulo, colloquio_id
            )
            
            if rilevazione_esistente:
                set_parts = [
                    "tart_1 = ?", "tart_2 = ?", "tart_3 = ?", "tart_4 = ?", "tart_5 = ?",
                    "note = ?", "intensita_dolore = ?", "dolore_riferito = ?",
                    "pattern_riferimento = ?", "attivo_vs_latente = ?",
                    "risposta_twitch = ?", "pressione_soglia = ?", "dati_aggiuntivi = ?",
                    "data_rilevazione = ?",
                ]
                vals = [
                    tart_1, tart_2, tart_3, tart_4, tart_5, note,
                    intensita_dolore, dolore_riferito, pattern_riferimento,
                    attivo_vs_latente, risposta_twitch, pressione_soglia,
                    dati_aggiuntivi_json, dr_val,
                ]
                if colloquio_id is not None:
                    set_parts.append("colloquio_id = ?")
                    vals.append(colloquio_id)
                if stato_rilevazione is not None:
                    set_parts.append("stato_rilevazione = ?")
                    vals.append(stato_rilevazione)
                vals.append(rilevazione_esistente['id'])
                cursor.execute(
                    f'''
                    UPDATE tart_rilevazioni 
                    SET {", ".join(set_parts)}
                    WHERE id = ?
                    ''',
                    tuple(vals),
                )
                conn.commit()
                return rilevazione_esistente['id']
            else:
                cursor.execute('''
                    INSERT INTO tart_rilevazioni 
                    (paziente_id, nodo, modulo, tart_1, tart_2, tart_3, tart_4, tart_5,
                     note, operatore_id, tipo_rilevazione, intensita_dolore, dolore_riferito,
                     pattern_riferimento, attivo_vs_latente, risposta_twitch, pressione_soglia,
                     dati_aggiuntivi, tipo_attivazione, colloquio_id, stato_rilevazione, data_rilevazione)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, nodo, modulo, tart_1, tart_2, tart_3, tart_4, tart_5,
                      note, operatore_id, "Trigger_Point", intensita_dolore, dolore_riferito,
                      pattern_riferimento, attivo_vs_latente, risposta_twitch, pressione_soglia,
                      dati_aggiuntivi_json, 'Robot Automatica', colloquio_id, stato_rilevazione, dr_val))
                conn.commit()
                return cursor.lastrowid
    
    def _determina_modulo_da_regione(self, regione):
        """Determina il modulo anatomico basato sulla regione (per disfunzione somatica)"""
        regione_lower = regione.lower()
        
        if any(term in regione_lower for term in ['cervicale', 'collo', 'nuca']):
            return "Modulo Occipito-Cervico-Toracico"
        elif any(term in regione_lower for term in ['dorsale', 'toracica', 'costale', 'torace']):
            return "Modulo Toraco-Costale Medio"
        elif any(term in regione_lower for term in ['lombare', 'lombosacrale', 'schiena']):
            return "Modulo Costo-Toraco-Lombare"
        elif any(term in regione_lower for term in ['sacro', 'sacroiliaca', 'bacino', 'pelvi']):
            return "Modulo Costo-Toraco-Lombare"
        elif any(term in regione_lower for term in ['superiore', 'spalla', 'braccio', 'gomito', 'mano']):
            # Distingui DX/SN
            if 'dx' in regione_lower or 'destro' in regione_lower:
                return "Modulo Scapolo-Palmare DX"
            elif 'sx' in regione_lower or 'sinistro' in regione_lower:
                return "Modulo Scapolo-Palmare SN"
            else:
                return "Modulo Scapolo-Palmare DX"  # Default
        elif any(term in regione_lower for term in ['inferiore', 'anca', 'ginocchio', 'gamba', 'piede']):
            # Distingui DX/SN
            if 'dx' in regione_lower or 'destro' in regione_lower:
                return "Modulo Podalico-Crurale DX"
            elif 'sx' in regione_lower or 'sinistro' in regione_lower:
                return "Modulo Podalico-Crurale SN"
            else:
                return "Modulo Podalico-Crurale DX"  # Default
        elif any(term in regione_lower for term in ['cranio', 'facciale', 'mandibola', 'atm']):
            return "Modulo Cranio-Facciale"
        else:
            return "Disfunzione_Somatica"  # Default generico
    
    def get_rilevazioni_paziente(self, paziente_id, limit=100, tipo_rilevazione=None):
        """Ottiene tutte le rilevazioni TART di un paziente"""
        import logging
        logger = logging.getLogger(__name__)
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            if tipo_rilevazione:
                # ✅ MIGLIORAMENTO: Match robusto per tipo_rilevazione (gestisce spazi e case)
                if tipo_rilevazione == 'Disfunzione_Somatica':
                    # Match esatto o case-insensitive per Disfunzione_Somatica
                    cursor.execute('''
                        SELECT * FROM tart_rilevazioni 
                        WHERE paziente_id = ? 
                        AND (tipo_rilevazione = ? 
                             OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = LOWER(?)
                             OR tipo_rilevazione LIKE '%Disfunzione%Somatica%')
                        ORDER BY data_rilevazione DESC
                        LIMIT ?
                    ''', (paziente_id, tipo_rilevazione, tipo_rilevazione, limit))
                else:
                    cursor.execute('''
                        SELECT * FROM tart_rilevazioni 
                        WHERE paziente_id = ? AND tipo_rilevazione = ?
                        ORDER BY data_rilevazione DESC
                        LIMIT ?
                    ''', (paziente_id, tipo_rilevazione, limit))
            else:
                cursor.execute('''
                    SELECT * FROM tart_rilevazioni 
                    WHERE paziente_id = ? 
                    ORDER BY data_rilevazione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
            
            # Nomi colonne dal result set della SELECT (non usare PRAGMA qui: sostituirebbe il result set e fetchall restituirebbe vuoto)
            rilevazioni = cursor.fetchall()
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
            result = [dict(zip(columns, row)) for row in rilevazioni] if rilevazioni else []
            return result
    
    # ---------- Dizionario arricchibile (termine -> nodo) per estrazione DS da Sezione O ----------
    
    def get_termini_dizionario_custom(self):
        """Restituisce i termini custom per l'estrazione DS: {'bilaterali': {termine: nodo}, 'unilaterali': {termine: nodo}}."""
        try:
            from core.dizionario_estrazione_ds import accetta_coppia_dizionario_custom
        except Exception:
            accetta_coppia_dizionario_custom = None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT termine, nodo, bilaterale FROM dizionario_estrazione_ds ORDER BY termine
            ''')
            rows = cursor.fetchall()
        bilaterali = {}
        unilaterali = {}
        for row in rows:
            termine, nodo, bilaterale = (row[0], row[1], row[2])
            t_lower = (termine or '').strip().lower()
            n_clean = (nodo or '').strip()
            if not t_lower or not n_clean:
                continue
            if accetta_coppia_dizionario_custom is not None and not accetta_coppia_dizionario_custom(termine, nodo):
                continue
            if bilaterale:
                bilaterali[t_lower] = n_clean
            else:
                unilaterali[t_lower] = n_clean
        return {'bilaterali': bilaterali, 'unilaterali': unilaterali}
    
    def aggiungi_termine_dizionario(self, termine, nodo, bilaterale=False, note=None):
        """Aggiunge o aggiorna un termine nel dizionario custom. bilaterale=True -> TERMINI_BILATERALI."""
        termine = (termine or '').strip()
        nodo = (nodo or '').strip()
        if not termine or not nodo:
            return False
        try:
            from core.dizionario_estrazione_ds import accetta_coppia_dizionario_custom
            if not accetta_coppia_dizionario_custom(termine, nodo):
                return False
        except Exception:
            pass
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO dizionario_estrazione_ds (termine, nodo, bilaterale, note)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(termine) DO UPDATE SET nodo = excluded.nodo, bilaterale = excluded.bilaterale, note = excluded.note
            ''', (termine, nodo, 1 if bilaterale else 0, note or ''))
            conn.commit()
        return True
    
    def rimuovi_termine_dizionario(self, termine):
        """Rimuove un termine dal dizionario custom."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM dizionario_estrazione_ds WHERE LOWER(TRIM(termine)) = LOWER(?)', (termine.strip(),))
            conn.commit()
        return True

    def pulisci_dizionario_estrazione_ds_incoerenti(self):
        """
        Elimina dal DB le coppie termine→nodo non più accettate (es. voci apprese male prima dei fix).
        Le stesse righe sono già ignorate in lettura da get_termini_dizionario_custom; questo libera la tabella.
        Ritorna il numero di righe eliminate.
        """
        try:
            from core.dizionario_estrazione_ds import accetta_coppia_dizionario_custom
        except Exception:
            return 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT id, termine, nodo FROM dizionario_estrazione_ds'
            )
            rows = cursor.fetchall()
            removed = 0
            for row_id, termine, nodo in rows:
                if accetta_coppia_dizionario_custom(str(termine or ''), str(nodo or '')):
                    continue
                cursor.execute('DELETE FROM dizionario_estrazione_ds WHERE id = ?', (row_id,))
                removed += 1
            conn.commit()
        return removed

    def svuota_dizionario_estrazione_ds_custom(self):
        """
        Elimina tutte le righe della tabella dizionario_estrazione_ds (solo memoria locale custom).
        I dizionari statici nell'applicazione non sono toccati.
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM dizionario_estrazione_ds')
            n = int(cursor.fetchone()[0] or 0)
            cursor.execute('DELETE FROM dizionario_estrazione_ds')
            conn.commit()
        return n
    
    def lista_termini_dizionario_custom(self):
        """Lista tutti i termini custom per la UI (id, termine, nodo, bilaterale, created_at, note)."""
        try:
            from core.dizionario_estrazione_ds import accetta_coppia_dizionario_custom
        except Exception:
            accetta_coppia_dizionario_custom = None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, termine, nodo, bilaterale, created_at, note FROM dizionario_estrazione_ds ORDER BY termine
            ''')
            rows = cursor.fetchall()
        columns = ['id', 'termine', 'nodo', 'bilaterale', 'created_at', 'note']
        out = []
        for row in rows:
            d = dict(zip(columns, row))
            if accetta_coppia_dizionario_custom is not None:
                d['attivo_estrazione'] = accetta_coppia_dizionario_custom(
                    str(d.get('termine') or ''), str(d.get('nodo') or '')
                )
            else:
                d['attivo_estrazione'] = True
            out.append(d)
        return out
    
    def get_rilevazioni_ds_per_colloquio(self, colloquio_id):
        """Ritorna le rilevazioni Disfunzione_Somatica per un colloquio (per validazione e aggiornamento dizionario)."""
        if colloquio_id is None:
            return []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, nodo, modulo, note FROM tart_rilevazioni
                WHERE colloquio_id = ? AND tipo_rilevazione = 'Disfunzione_Somatica'
                ORDER BY id
            ''', (colloquio_id,))
            rows = cursor.fetchall()
        cols = ['id', 'nodo', 'modulo', 'note']
        return [dict(zip(cols, row)) for row in rows]
    
    def get_termini_nuovi_per_colloquio(self, colloquio_id):
        """Termini rilevati in questo colloquio (Sezione O) non ancora in dizionario, in attesa di revisione."""
        if colloquio_id is None:
            return []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, termine, occorrenze, created_at FROM termini_nuovi_da_revisione
                WHERE colloquio_id = ? ORDER BY occorrenze DESC, termine
            ''', (colloquio_id,))
            rows = cursor.fetchall()
        return [{'id': r[0], 'termine': r[1], 'occorrenze': r[2], 'created_at': r[3]} for r in rows]
    
    def salva_termine_da_revisione(self, colloquio_id, termine, nodo, bilaterale=False):
        """Aggiunge il termine al dizionario e lo rimuove dalla lista in attesa per questo colloquio."""
        termine = (termine or '').strip()
        nodo = (nodo or '').strip()
        if not termine or not nodo:
            return False
        if not self.aggiungi_termine_dizionario(
            termine, nodo, bilaterale=bilaterale, note=f"Da revisione colloquio {colloquio_id}"
        ):
            return False
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM termini_nuovi_da_revisione WHERE colloquio_id = ? AND LOWER(TRIM(termine)) = LOWER(?)', (colloquio_id, termine))
            conn.commit()
        return True
    
    def scarta_termine_da_revisione(self, colloquio_id, termine):
        """Rimuove il termine dalla lista in attesa senza aggiungerlo al dizionario."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM termini_nuovi_da_revisione WHERE colloquio_id = ? AND LOWER(TRIM(termine)) = LOWER(?)', (colloquio_id, (termine or '').strip()))
            conn.commit()
        return True
    
    def salva_termini_nuovi_da_revisione(self, colloquio_id, lista_termini):
        """Salva i termini nuovi rilevati durante l'analisi (sottoposti a revisione). lista_termini = [{'termine': str, 'occorrenze': int}, ...]."""
        if colloquio_id is None or not lista_termini:
            return
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            for item in lista_termini:
                term = (item.get('termine') or '').strip()
                occ = int(item.get('occorrenze', 1))
                if not term or len(term) < 2:
                    continue
                cursor.execute('''
                    INSERT INTO termini_nuovi_da_revisione (colloquio_id, termine, occorrenze)
                    VALUES (?, ?, ?)
                    ON CONFLICT(colloquio_id, termine) DO UPDATE SET occorrenze = occorrenze + ?
                ''', (colloquio_id, term, occ, occ))
            conn.commit()
    
    def get_suggerimenti_termini_da_colloqui(self, analisi_model, limit_suggerimenti=50):
        """
        Estrae dalla Sezione O di tutte le analisi le parole/frasi che non sono già nel dizionario
        (né in quello statico né in quello custom) e le restituisce come candidati da aggiungere.
        Restituisce lista di {'termine': str, 'occorrenze': int, 'esempio_testo': str}.
        """
        import re
        import json
        custom = self.get_termini_dizionario_custom()
        tutti_termini_custom = set(custom['bilaterali'].keys()) | set(custom['unilaterali'].keys())
        # Termini statici noti (stessi chiavi usate in gemini_service)
        termini_statici = {
            'ginocchio', 'piede', 'fascia crurale', 'aponeurosi glutea', 'fascia lata', 'plantare', 'crurale', 'glutea', 'pube', 'anca',
            'fascia iliaca', 'iliaca', 'coxo-femorale', 'coxofemorale', 'spalla', 'spalle', 'scintilla', 'glutei', 'mani', 'mano',
            'aponeurosi palmare', 'fascia brachiale', 'palmare', 'brachiale', 'gleno-omerale', 'glenoomerale',
            'mandibola', 'mascella', 'temporomandibolare', 'temporo-mandibolare', 'bocca', 'scrosci', 'scrocchia',
            'fascia cervicale superficiale', 'cervicale superficiale', 'clavicola', 'dura madre craniale', 'dura madre',
            'fascia endotoracica', 'endotoracica', 'fascia toracolombare', 'toracolombare',
            'collo', 'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'cervicale', 'atlante', 'epistrofeo', 'nuca', 'occipite', 'occipitale',
            'schiena', 'lombare', 'lombari', 'lombare bassa', 'lombare alta', 'l3', 'l4', 'l5', 'sacroiliaca', 'sacroiliaco', 'sacro-iliaca',
            'l1', 'l2', 'dorsale', 'toracica', 'd5', 'd6', 'd7', 'd8', 'd9', 'd10', 'd11', 'd12', 'sacro', 'sacrale', 'costola', 'costole', 'costa', 'ileo',
            'gastrocnemio', 'semitendinoso', 'tibiale posteriore', 'cuneiforme', 'primo cuneiforme', 'retti sottocipitali',
            'sfenoide', 'dura madre spinale', 'fascia cervicale profonda', 'sterno', 'osso sterno'
        }
        gia_presenti = tutti_termini_custom | termini_statici
        
        if not analisi_model:
            return []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT id, analisi_soap FROM analisi WHERE analisi_soap IS NOT NULL AND analisi_soap != ""')
            rows = cursor.fetchall()
        candidati = {}
        for _id, soap_json in rows:
            try:
                soap = json.loads(soap_json) if isinstance(soap_json, str) else soap_json
                segni = (soap.get('objective') or {}).get('segni_clinici') or ''
                if not segni or not isinstance(segni, str):
                    continue
                testo = segni.lower()
                # Tokenizza in parole (alfanumerici + apostrofi) e bigrammi
                parole = re.findall(r"[a-zàèéìòùäöüß]+(?:'[a-z]+)?", testo)
                for i, p in enumerate(parole):
                    if len(p) < 2:
                        continue
                    if p in gia_presenti:
                        continue
                    candidati[p] = candidati.get(p, 0) + 1
                for i in range(len(parole) - 1):
                    bigram = f"{parole[i]} {parole[i+1]}"
                    if bigram in gia_presenti:
                        continue
                    if len(bigram) < 4:
                        continue
                    candidati[bigram] = candidati.get(bigram, 0) + 1
            except Exception:
                continue
        # Ordina per occorrenze decrescenti, prendi primi N
        ordinati = sorted(candidati.items(), key=lambda x: -x[1])[:limit_suggerimenti]
        out = []
        for termine, occ in ordinati:
            if occ < 1:
                continue
            # Esempio testo: prima occorrenza da una analisi
            esempio = ""
            for _id, soap_json in rows:
                try:
                    soap = json.loads(soap_json) if isinstance(soap_json, str) else soap_json
                    segni = (soap.get('objective') or {}).get('segni_clinici') or ''
                    if termine in (segni or '').lower():
                        esempio = (segni or '')[:120] + ('...' if len(segni or '') > 120 else '')
                        break
                except Exception:
                    pass
            out.append({'termine': termine, 'occorrenze': occ, 'esempio_testo': esempio})
        return out
    
    def get_rilevazioni_per_modulo(self, paziente_id, modulo, tipo_rilevazione=None):
        """Ottiene le rilevazioni TART raggruppate per modulo"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            if tipo_rilevazione:
                cursor.execute('''
                    SELECT * FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND modulo = ? AND tipo_rilevazione = ?
                    ORDER BY data_rilevazione DESC
                ''', (paziente_id, modulo, tipo_rilevazione))
            else:
                cursor.execute('''
                    SELECT * FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND modulo = ?
                    ORDER BY data_rilevazione DESC
                ''', (paziente_id, modulo))
            
            rilevazioni = cursor.fetchall()
            
            # Ottieni nomi colonne dinamicamente dal database
            cursor.execute("PRAGMA table_info(tart_rilevazioni)")
            table_info = cursor.fetchall()
            columns = [col[1] for col in table_info]  # col[1] è il nome della colonna
            
            return [dict(zip(columns, row)) for row in rilevazioni]

    def get_rilevazione_trigger_point(self, paziente_id, nodo, modulo, colloquio_id=None):
        """
        Trigger point per (paziente, nodo, modulo).
        Con colloquio_id: riga di quella seduta (UPSERT per analisi colloquio).
        Senza colloquio_id: stessa logica di get_rilevazione_nodo (più recente, legacy / dashboard manuale).
        """
        nodo = (nodo or "").strip()
        modulo = (modulo or "").strip()
        if not nodo or not modulo:
            return None
        if colloquio_id is None:
            return self.get_rilevazione_nodo(paziente_id, nodo, modulo, "Trigger_Point")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM tart_rilevazioni
                WHERE paziente_id = ? AND nodo = ? AND modulo = ? AND tipo_rilevazione = ?
                  AND colloquio_id = ?
                ORDER BY data_rilevazione DESC, id DESC
                LIMIT 1
                """,
                (paziente_id, nodo, modulo, "Trigger_Point", colloquio_id),
            )
            row = cursor.fetchone()
            if not row:
                return None
            cursor.execute("PRAGMA table_info(tart_rilevazioni)")
            table_info = cursor.fetchall()
            columns = [col[1] for col in table_info]
            return dict(zip(columns, row))

    def get_rilevazione_nodo(self, paziente_id, nodo, modulo, tipo_rilevazione="PTF"):
        """Recupera la rilevazione esistente per un nodo specifico (se esiste)"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # ✅ CORREZIONE: Verifica se ci sono più rilevazioni per lo stesso nodo
            cursor.execute('''
                SELECT COUNT(*) FROM tart_rilevazioni 
                WHERE paziente_id = ? AND nodo = ? AND modulo = ? AND tipo_rilevazione = ?
            ''', (paziente_id, nodo, modulo, tipo_rilevazione))
            
            count = cursor.fetchone()[0]
            if count > 1:
                print(f"⚠️ ATTENZIONE: Trovate {count} rilevazioni per nodo {nodo} (modulo {modulo}). Verrà usata la più recente.")
            
            # Recupera la rilevazione più recente
            cursor.execute('''
                SELECT * FROM tart_rilevazioni 
                WHERE paziente_id = ? AND nodo = ? AND modulo = ? AND tipo_rilevazione = ?
                ORDER BY data_rilevazione DESC
                LIMIT 1
            ''', (paziente_id, nodo, modulo, tipo_rilevazione))
            
            row = cursor.fetchone()
            
            if row:
                # Ottieni nomi colonne dinamicamente dal database
                cursor.execute("PRAGMA table_info(tart_rilevazioni)")
                table_info = cursor.fetchall()
                columns = [col[1] for col in table_info]  # col[1] è il nome della colonna
                result = dict(zip(columns, row))
                return result
            
            return None
    
    def get_stato_misurazioni_nodo(self, paziente_id, nodo, modulo, tipo_rilevazione="PTF"):
        """Restituisce lo stato delle 5 misurazioni TART per un nodo (quali sono già state effettuate)"""
        rilevazione = self.get_rilevazione_nodo(paziente_id, nodo, modulo, tipo_rilevazione)
        
        if not rilevazione:
            return {
                'tart_1': None, 'tart_2': None, 'tart_3': None, 'tart_4': None, 'tart_5': None,
                'prossima_misurazione': 1,
                'misurazioni_completate': 0
            }
        
        stato = {
            'tart_1': rilevazione['tart_1'] if rilevazione['tart_1'] > 0 else None,
            'tart_2': rilevazione['tart_2'] if rilevazione['tart_2'] > 0 else None,
            'tart_3': rilevazione['tart_3'] if rilevazione['tart_3'] > 0 else None,
            'tart_4': rilevazione['tart_4'] if rilevazione['tart_4'] > 0 else None,
            'tart_5': rilevazione['tart_5'] if rilevazione['tart_5'] > 0 else None,
        }
        
        # Determina la prossima misurazione da inserire
        misurazioni_completate = sum(1 for v in [stato['tart_1'], stato['tart_2'], stato['tart_3'], stato['tart_4'], stato['tart_5']] if v is not None)
        prossima = misurazioni_completate + 1 if misurazioni_completate < 5 else 5
        
        stato['prossima_misurazione'] = prossima
        stato['misurazioni_completate'] = misurazioni_completate
        stato['rilevazione_id'] = rilevazione['id']
        
        return stato
    
    def get_moduli(self):
        """Ottiene tutti i moduli TART disponibili"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('SELECT * FROM tart_moduli ORDER BY nome')
            
            moduli = cursor.fetchall()
            
            columns = ['id', 'nome', 'descrizione', 'nodi', 'data_creazione']
            
            result = []
            for row in moduli:
                modulo_dict = dict(zip(columns, row))
                modulo_dict['nodi'] = json.loads(modulo_dict['nodi'])
                result.append(modulo_dict)
            
            return result
    
    def get_nodi_ptf_standardizzati(self):
        """
        Restituisce la lista completa di tutti i 55 nodi PTF standardizzati
        dai moduli anatomici
        """
        moduli = self.get_moduli()
        nodi_ptf = set()
        
        for modulo in moduli:
            nodi_modulo = modulo.get('nodi', [])
            nodi_ptf.update(nodi_modulo)
        
        return sorted(list(nodi_ptf))
    
    def get_tabelle_anetomy(self):
        """Restituisce l'elenco delle tabelle aNETomy (es. Tabella SPC aNETomy)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT id, nome, descrizione, tipo FROM anetomy_tabelle ORDER BY id')
                rows = cursor.fetchall()
                return [{'id': r[0], 'nome': r[1], 'descrizione': r[2] or '', 'tipo': r[3] or 'SPC'} for r in rows]
        except Exception:
            return []
    
    def get_nodi_tabella_anetomy(self, tabella_id):
        """Restituisce i nomi nodo per una tabella aNETomy (per filtro DS in PTF)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT nodo FROM anetomy_tabella_nodi WHERE tabella_id = ? ORDER BY nodo', (tabella_id,))
                return [r[0] for r in cursor.fetchall()]
        except Exception:
            return []

    def get_nodi_tabella_anetomy_dettaglio(self, tabella_id):
        """Nodi della tabella con modulo (per gestione CRUD in UI)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT nodo, COALESCE(modulo,'') FROM anetomy_tabella_nodi WHERE tabella_id = ? ORDER BY nodo",
                    (tabella_id,),
                )
                return [{"nodo": (r[0] or "").strip(), "modulo": (r[1] or "").strip()} for r in cursor.fetchall()]
        except Exception:
            return []

    def aggiorna_nodo_tabella_anetomy(self, tabella_id, nodo_corrente, nodo_nuovo, modulo):
        """
        Aggiorna nome nodo e/o modulo. Se il nome cambia, elimina la riga vecchia e inserisce la nuova.
        Ritorna (ok: bool, messaggio: str).
        """
        nodo_corrente = (nodo_corrente or "").strip()
        nodo_nuovo = (nodo_nuovo or "").strip()
        modulo = (modulo or "").strip() or None
        if not nodo_corrente:
            return False, "Nodo da modificare non specificato."
        if not nodo_nuovo:
            return False, "Il nome nodo non può essere vuoto."
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT 1 FROM anetomy_tabella_nodi WHERE tabella_id = ? AND nodo = ?",
                    (tabella_id, nodo_corrente),
                )
                if not cursor.fetchone():
                    return False, "Nodo non trovato in questa tabella."
                if nodo_corrente != nodo_nuovo:
                    cursor.execute(
                        "SELECT 1 FROM anetomy_tabella_nodi WHERE tabella_id = ? AND nodo = ?",
                        (tabella_id, nodo_nuovo),
                    )
                    if cursor.fetchone():
                        return False, "Esiste già un nodo con questo nome nella tabella."
                    cursor.execute(
                        "DELETE FROM anetomy_tabella_nodi WHERE tabella_id = ? AND nodo = ?",
                        (tabella_id, nodo_corrente),
                    )
                    cursor.execute(
                        "INSERT INTO anetomy_tabella_nodi (tabella_id, nodo, modulo) VALUES (?, ?, ?)",
                        (tabella_id, nodo_nuovo, modulo),
                    )
                else:
                    cursor.execute(
                        "UPDATE anetomy_tabella_nodi SET modulo = ? WHERE tabella_id = ? AND nodo = ?",
                        (modulo, tabella_id, nodo_corrente),
                    )
                conn.commit()
            return True, "Aggiornato."
        except Exception as e:
            return False, str(e)[:200]

    def aggiungi_nodo_tabella_anetomy(self, tabella_id, nodo, modulo):
        """Inserisce un nodo nella tabella aNETomy. Ritorna (ok, messaggio)."""
        nodo = (nodo or "").strip()
        modulo = (modulo or "").strip() or None
        if not nodo:
            return False, "Il nome del nodo è obbligatorio."
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT 1 FROM anetomy_tabella_nodi WHERE tabella_id = ? AND nodo = ?",
                    (tabella_id, nodo),
                )
                if cursor.fetchone():
                    return False, "Questo nodo è già presente nella tabella."
                cursor.execute(
                    "INSERT INTO anetomy_tabella_nodi (tabella_id, nodo, modulo) VALUES (?, ?, ?)",
                    (tabella_id, nodo, modulo),
                )
                conn.commit()
            return True, "Nodo aggiunto alla tabella."
        except Exception as e:
            return False, str(e)[:200]

    def elimina_nodo_tabella_anetomy(self, tabella_id, nodo):
        """Rimuove un nodo dall'insieme tabella. Ritorna True se eliminata almeno una riga."""
        nodo = (nodo or "").strip()
        if not nodo:
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM anetomy_tabella_nodi WHERE tabella_id = ? AND nodo = ?",
                    (tabella_id, nodo),
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception:
            return False

    def get_statistiche_modulo(self, paziente_id, modulo, tipo_rilevazione=None):
        """Calcola statistiche per un modulo - VERSIONE COMPLETA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            if tipo_rilevazione:
                cursor.execute('''
                    SELECT 
                        AVG(tart_1) as avg_tart_1,
                        AVG(tart_2) as avg_tart_2, 
                        AVG(tart_3) as avg_tart_3,
                        AVG(tart_4) as avg_tart_4,
                        AVG(tart_5) as avg_tart_5,
                        COUNT(*) as totale_rilevazioni
                    FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND modulo = ? AND tipo_rilevazione = ?
                ''', (paziente_id, modulo, tipo_rilevazione))
            else:
                cursor.execute('''
                    SELECT 
                        AVG(tart_1) as avg_tart_1,
                        AVG(tart_2) as avg_tart_2, 
                        AVG(tart_3) as avg_tart_3,
                        AVG(tart_4) as avg_tart_4,
                        AVG(tart_5) as avg_tart_5,
                        COUNT(*) as totale_rilevazioni
                    FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND modulo = ?
                ''', (paziente_id, modulo))
            
            stats = cursor.fetchone()
            
            if stats and stats[0] is not None:
                return {
                    'media_tart_1': round(stats[0], 2),
                    'media_tart_2': round(stats[1], 2),
                    'media_tart_3': round(stats[2], 2),
                    'media_tart_4': round(stats[3], 2),
                    'media_tart_5': round(stats[4], 2),
                    'totale_rilevazioni': stats[5]
                }
            
            return None
    
    def get_media_tart_per_nodo(self, paziente_id, tipo_rilevazione=None):
        """Calcola la media TART per ogni nodo"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            if tipo_rilevazione:
                cursor.execute('''
                    SELECT 
                        nodo,
                        modulo,
                        AVG((tart_1 + tart_2 + tart_3 + tart_4 + tart_5) / 5.0) as media_tart,
                        COUNT(*) as misurazioni
                    FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND tipo_rilevazione = ?
                    GROUP BY nodo, modulo
                    ORDER BY media_tart DESC
                ''', (paziente_id, tipo_rilevazione))
            else:
                cursor.execute('''
                    SELECT 
                        nodo,
                        modulo,
                        AVG((tart_1 + tart_2 + tart_3 + tart_4 + tart_5) / 5.0) as media_tart,
                        COUNT(*) as misurazioni
                    FROM tart_rilevazioni 
                    WHERE paziente_id = ?
                    GROUP BY nodo, modulo
                    ORDER BY media_tart DESC
                ''', (paziente_id,))
            
            risultati = cursor.fetchall()
            
            return [{
                'nodo': row[0],
                'modulo': row[1],
                'media_tart': round(row[2], 2),
                'misurazioni': row[3]
            } for row in risultati]
    
    def elimina_rilevazione(self, rilevazione_id):
        """Elimina una rilevazione TART"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('DELETE FROM tart_rilevazioni WHERE id = ?', (rilevazione_id,))
            conn.commit()
            
            return cursor.rowcount > 0

    # ============================================================================
    # NUOVE FUNZIONI PER PTF ANALYSIS E ANALISI PREDITTIVA - MODIFICATE CRITICHE
    # ============================================================================
    
    def _converti_disfunzione_somatica_a_ptf(self, tart_1, tart_2, tart_3, tart_4, tart_5, tart_globale=None):
        """
        Converte i parametri TART ANALITICI di Disfunzione Somatica in un VALORE GLOBALE TART
        per l'analisi PTF, usando l'SDSS_Score (somma T+A+R+Tenderness, max 12).
        
        ⚠️ CONCETTO CHIAVE:
        - RILEVAZIONE ANALITICA (Disfunzione Somatica): 4 parametri TART separati
          * tart_1 = T (Texture) 0-3
          * tart_2 = A (Asymmetry) 0-3
          * tart_3 = R (Restriction) 0-3
          * tart_4 = Tenderness 0-3
          * tart_5 = SDSS_Score (somma T+A+R+Tenderness, max 12)
        
        - VALORE GLOBALE PER ANALISI: SDSS → valore TART singolo (0-3)
          basato sulle fasce SDSS:
          * SDSS 0-3 → valore TART globale = 0
          * SDSS 4-6 → valore TART globale = 1
          * SDSS 7-9 → valore TART globale = 2
          * SDSS 10-12 → valore TART globale = 3
        
        **✅ IMPORTANTE:** Il TART globale può essere utilizzato per **tutte le analisi che coinvolgono TART**,
        non solo la PTF. Questo include:
        - Analisi PTF Preliminare (singola seduta)
        - Analisi PTF Predittiva (2-5 sedute)
        - Altre analisi future che utilizzano dati TART
        
        Il valore globale viene utilizzato come valore iniziale per il nodo nelle analisi,
        rappresentando l'intensità complessiva della disfunzione.
        
        Output: Lista di 5 valori TART [valore_globale, 0, 0, 0, 0]
        - tart_1 contiene il valore globale convertito (0-3) per l'analisi PTF
        - tart_2..tart_5 sono 0 (non ci sono misurazioni cronologiche separate)
        
        Usa la stessa logica di `gravita_indice_da_record_ds` (tabella / copertura DS) così:
        - estrazioni automatiche con **tart_globale** e tart_1..5 a 0 non vanno a zero;
        - DS manuale «solo T» (tart_1 gravità, A/R/T a 0) non viene sommato come SDSS errato.
        """
        from core.modulo_ds_tabella_coverage import gravita_indice_da_record_ds
        
        tg = 0
        if tart_globale is not None:
            try:
                tg = int(tart_globale)
            except (TypeError, ValueError):
                tg = 0
        rec = {
            "tart_1": int(tart_1 or 0),
            "tart_2": int(tart_2 or 0),
            "tart_3": int(tart_3 or 0),
            "tart_4": int(tart_4 or 0),
            "tart_5": int(tart_5 or 0),
            "tart_globale": tg,
        }
        g = gravita_indice_da_record_ds(rec)
        return [int(g), 0, 0, 0, 0]
    
    @staticmethod
    def _normalize_tipo_rilevazione_for_ptf(raw):
        """Allinea varianti DB a nomi canonici (stesso criterio di get_rilevazioni_paziente per DS)."""
        s = (raw or "").strip()
        if not s:
            return "PTF"
        low = s.lower().replace(" ", "_")
        if "disfunzione" in low and "somatica" in low:
            return "Disfunzione_Somatica"
        if "trigger" in low and "point" in low:
            return "Trigger_Point"
        return s
    
    def _sql_where_tipo_rilevazione_ptf(self, solo_tipi_rilevazione, include_disfunzione_somatica):
        """
        Clausola SQL + parametri per filtrare tart_rilevazioni.
        Per Disfunzione_Somatica usa match robusto (come get_rilevazioni_paziente), non solo IN esatto.
        """
        if solo_tipi_rilevazione and len(solo_tipi_rilevazione) > 0:
            tipi = [t.strip() for t in solo_tipi_rilevazione if t and str(t).strip()]
            if not tipi:
                return self._sql_where_tipo_rilevazione_ptf(None, include_disfunzione_somatica)
            parts = []
            params = []
            for t in tipi:
                if t == "Disfunzione_Somatica":
                    parts.append(
                        "(tipo_rilevazione = ? OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = LOWER(?) "
                        "OR tipo_rilevazione LIKE ?)"
                    )
                    params.extend([t, t, "%Disfunzione%Somatica%"])
                elif t == "Trigger_Point":
                    parts.append(
                        "(tipo_rilevazione = ? OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = LOWER(?) "
                        "OR tipo_rilevazione LIKE ?)"
                    )
                    params.extend([t, t, "%Trigger%Point%"])
                else:
                    parts.append("tipo_rilevazione = ?")
                    params.append(t)
            return "(" + " OR ".join(parts) + ")", params
        if include_disfunzione_somatica:
            sql = (
                "(tipo_rilevazione = 'PTF' OR "
                "(tipo_rilevazione = ? OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = LOWER(?) OR tipo_rilevazione LIKE ?) OR "
                "(tipo_rilevazione = ? OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = LOWER(?) OR tipo_rilevazione LIKE ?))"
            )
            return sql, [
                "Disfunzione_Somatica",
                "Disfunzione_Somatica",
                "%Disfunzione%Somatica%",
                "Trigger_Point",
                "Trigger_Point",
                "%Trigger%Point%",
            ]
        return "tipo_rilevazione = 'PTF'", []
    
    def get_ptf_session_data(self, paziente_id, session_date=None, include_disfunzione_somatica=True, solo_nodi_ptf_standardizzati=False, tabella_anetomy_id=None, solo_tipi_rilevazione=None):
        """
        Recupera i dati TART completi per una sessione PTF.
        
        Args:
            paziente_id: ID del paziente
            session_date: Data specifica della sessione (opzionale)
            include_disfunzione_somatica: Se True, include anche dati Disfunzione Somatica convertiti (usato se solo_tipi_rilevazione è None)
            solo_nodi_ptf_standardizzati: Se True, include solo DS sui 55 nodi (Tabella SPC aNETomy)
            tabella_anetomy_id: Se impostato, filtra le DS ai soli nodi di questa tabella aNETomy (prioritario su solo_nodi_ptf_standardizzati)
            solo_tipi_rilevazione: Se impostato, usa solo questi tipi (es. ['Disfunzione_Somatica'], ['Trigger_Point'], ['PTF']). None = comportamento legacy (include_disfunzione_somatica)
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Prima verifica se la tabella esiste
                cursor.execute("""
                    SELECT name FROM sqlite_master 
                    WHERE type='table' AND name='tart_rilevazioni'
                """)
                
                if not cursor.fetchone():
                    print("❌ Tabella tart_rilevazioni non esiste nel database!")
                    return {}
                
                # Provenienza dati: match DS allineato a get_rilevazioni_paziente (varianti testo nel DB)
                tipo_where, tipo_params = self._sql_where_tipo_rilevazione_ptf(
                    solo_tipi_rilevazione, include_disfunzione_somatica
                )
                
                # Query corretta per dati PTF, Disfunzione Somatica e Trigger Points
                # 🆕 Include anche i campi aggiuntivi per Trigger Points
                query = f'''
                    SELECT 
                        id, paziente_id, data_rilevazione, nodo, modulo,
                        tart_1, tart_2, tart_3, tart_4, tart_5,
                        COALESCE(tart_globale, 0), COALESCE(sdss_score, 0), note,
                        operatore_id, tipo_rilevazione,
                        intensita_dolore, dolore_riferito, pattern_riferimento,
                        attivo_vs_latente, risposta_twitch, pressione_soglia, dati_aggiuntivi
                    FROM tart_rilevazioni 
                    WHERE paziente_id = ? AND ({tipo_where})
                '''
                params = [paziente_id] + list(tipo_params)
                
                if session_date:
                    query += ' AND DATE(data_rilevazione) = DATE(?)'
                    params.append(session_date)
                
                query += ' ORDER BY data_rilevazione DESC'
                
                cursor.execute(query, params)
                rilevazioni = cursor.fetchall()
                
                if not rilevazioni:
                    return {}
                
                columns = ['id', 'paziente_id', 'data_rilevazione', 'nodo', 'modulo', 
                        'tart_1', 'tart_2', 'tart_3', 'tart_4', 'tart_5',
                        'tart_globale', 'sdss_score', 'note', 
                        'operatore_id', 'tipo_rilevazione',
                        'intensita_dolore', 'dolore_riferito', 'pattern_riferimento',
                        'attivo_vs_latente', 'risposta_twitch', 'pressione_soglia', 'dati_aggiuntivi']
                
                rilevazioni_dict = [dict(zip(columns, row)) for row in rilevazioni]
                for r in rilevazioni_dict:
                    r["tipo_rilevazione"] = self._normalize_tipo_rilevazione_for_ptf(
                        r.get("tipo_rilevazione")
                    )
                
                # Filtra DS per tabella aNETomy (tabella_anetomy_id) o per 55 nodi PTF (solo_nodi_ptf_standardizzati)
                include_ds_effettivo = include_disfunzione_somatica or (solo_tipi_rilevazione and 'Disfunzione_Somatica' in solo_tipi_rilevazione)
                if include_ds_effettivo and (tabella_anetomy_id is not None or solo_nodi_ptf_standardizzati):
                    if tabella_anetomy_id is not None:
                        nodi_ammessi = set(self.get_nodi_tabella_anetomy(tabella_anetomy_id))
                    else:
                        nodi_ammessi = set(self.get_nodi_ptf_standardizzati())
                    rilevazioni_filtrate = []
                    for r in rilevazioni_dict:
                        tipo_rilevazione = r.get('tipo_rilevazione', 'PTF')
                        nodo = r.get('nodo', '')
                        if tipo_rilevazione == 'PTF':
                            rilevazioni_filtrate.append(r)
                        elif tipo_rilevazione == 'Disfunzione_Somatica':
                            if nodo in nodi_ammessi:
                                rilevazioni_filtrate.append(r)
                        elif tipo_rilevazione == 'Trigger_Point':
                            rilevazioni_filtrate.append(r)
                    rilevazioni_dict = rilevazioni_filtrate
                
                # ✅ CORREZIONE: Raggruppa per data di rilevazione E per nodo
                # Se lo stesso nodo appare più volte nella stessa data, i valori TART vengono sommati
                # (come in tart2.py dove ogni riga rappresenta un nodo con 5 misurazioni TART)
                sessions = {}
                for r in rilevazioni_dict:
                    # Estrai solo la data (YYYY-MM-DD)
                    data_completa = r.get('data_rilevazione')
                    if data_completa is None:
                        continue
                    ds = str(data_completa).strip()
                    session_key = ds.split()[0] if ds else ""
                    if not session_key:
                        continue
                    
                    if session_key not in sessions:
                        sessions[session_key] = {}
                    
                    tipo_rilevazione = r.get('tipo_rilevazione', 'PTF')
                    nodo_key = (r.get('nodo') or "").strip()
                    if tipo_rilevazione in ('Disfunzione_Somatica', 'Trigger_Point'):
                        nodo_key = self._resolve_nodo_per_rete_ptf(nodo_key)
                    if not nodo_key:
                        continue
                    
                    # ✅ CONVERSIONE: Se è Disfunzione Somatica, gravità allineata a tabella/copertura (tart_globale incluso)
                    if tipo_rilevazione == 'Disfunzione_Somatica':
                        tart_convertiti = self._converti_disfunzione_somatica_a_ptf(
                            r['tart_1'], r['tart_2'], r['tart_3'], r['tart_4'], r['tart_5'],
                            r.get('tart_globale'),
                        )
                        tart_1, tart_2, tart_3, tart_4, tart_5 = tart_convertiti
                        sdss_originale = r.get('sdss_score') or (
                            r.get('tart_5', 0) if r.get('tart_5', 0) > 0 else (
                                (r.get('tart_1') or 0) + (r.get('tart_2') or 0) + (r.get('tart_3') or 0) + (r.get('tart_4') or 0)
                            )
                        )
                        tg = r.get('tart_globale') or 0
                        note_con_prefisso = (
                            f"[DS → PTF: {tart_1}/3 | glob={tg} SDSS~{sdss_originale}] {r.get('note', '')}"
                        )
                    elif tipo_rilevazione == 'Trigger_Point':
                        # 🆕 Trigger Points: tart_1 è VAS normalizzato (0-3), tart_5 è valore finale quantificato
                        # I trigger points sono già quantificati in salva_trigger_point()
                        tart_1, tart_2, tart_3, tart_4, tart_5 = (
                            r['tart_1'], r['tart_2'], r['tart_3'], r['tart_4'], r['tart_5']
                        )
                        # Aggiungi prefisso alla nota per indicare origine e parametri trigger point
                        intensita = r.get('intensita_dolore', 'N/A')
                        dolore_rif = r.get('dolore_riferito', '')
                        stato = r.get('attivo_vs_latente', 'N/A')
                        note_con_prefisso = f"[Trigger Point - VAS: {intensita}/10, Stato: {stato}"
                        if dolore_rif:
                            note_con_prefisso += f", Riferito: {dolore_rif}"
                        note_con_prefisso += f"] {r.get('note', '')}"
                    else:
                        # Dati PTF già nel formato corretto
                        tart_1, tart_2, tart_3, tart_4, tart_5 = (
                            r['tart_1'], r['tart_2'], r['tart_3'], r['tart_4'], r['tart_5']
                        )
                        note_con_prefisso = r.get('note', '')
                    
                    # Se il nodo esiste già in questa sessione, unisci i valori TART (non sommarli!)
                    # Ogni riga contiene già tutte le 5 misurazioni cronologiche (tart_1..tart_5)
                    # Se ci sono più righe per lo stesso nodo nella stessa data, prendi quella più recente
                    # oppure unisci i valori non-zero (ogni tart_X è una misurazione cronologica separata)
                    if nodo_key in sessions[session_key]:
                        existing = sessions[session_key][nodo_key]
                        # Unisci i valori: per ogni tart_X, prendi il valore non-zero più recente
                        # Questo gestisce il caso in cui ci siano più rilevazioni per lo stesso nodo
                        merged_tart = {}
                        for i in range(1, 6):
                            existing_val = existing.get(f'tart_{i}', 0)
                            new_val = [tart_1, tart_2, tart_3, tart_4, tart_5][i-1]
                            # Prendi il valore non-zero più recente, o il maggiore se entrambi sono non-zero
                            if new_val > 0:
                                merged_tart[f'tart_{i}'] = new_val
                            elif existing_val > 0:
                                merged_tart[f'tart_{i}'] = existing_val
                            else:
                                merged_tart[f'tart_{i}'] = 0
                        
                        # 🆕 Includi campi aggiuntivi per Trigger Points anche nel merge
                        node_data = {
                            'nodo': nodo_key,
                            'tart_1': merged_tart['tart_1'],
                            'tart_2': merged_tart['tart_2'],
                            'tart_3': merged_tart['tart_3'],
                            'tart_4': merged_tart['tart_4'],
                            'tart_5': merged_tart['tart_5'],
                            'modulo': r['modulo'],  # Prendi l'ultimo modulo
                            'note': existing.get('note', '') + ' | ' + note_con_prefisso if existing.get('note') else note_con_prefisso,
                            'tipo_rilevazione': tipo_rilevazione
                        }
                        
                        # Aggiungi campi specifici per Trigger Points
                        if tipo_rilevazione == 'Trigger_Point':
                            node_data['intensita_dolore'] = r.get('intensita_dolore')
                            node_data['dolore_riferito'] = r.get('dolore_riferito')
                            node_data['pattern_riferimento'] = r.get('pattern_riferimento')
                            node_data['attivo_vs_latente'] = r.get('attivo_vs_latente')
                            node_data['risposta_twitch'] = r.get('risposta_twitch')
                            node_data['pressione_soglia'] = r.get('pressione_soglia')
                        
                        sessions[session_key][nodo_key] = node_data
                    else:
                        # Prima occorrenza del nodo in questa sessione
                        # 🆕 Includi campi aggiuntivi per Trigger Points
                        node_data = {
                            'nodo': nodo_key,
                            'tart_1': tart_1,
                            'tart_2': tart_2,
                            'tart_3': tart_3,
                            'tart_4': tart_4,
                            'tart_5': tart_5,
                            'modulo': r['modulo'],
                            'note': note_con_prefisso,
                            'tipo_rilevazione': tipo_rilevazione
                        }
                        
                        # Aggiungi campi specifici per Trigger Points
                        if tipo_rilevazione == 'Trigger_Point':
                            node_data['intensita_dolore'] = r.get('intensita_dolore')
                            node_data['dolore_riferito'] = r.get('dolore_riferito')
                            node_data['pattern_riferimento'] = r.get('pattern_riferimento')
                            node_data['attivo_vs_latente'] = r.get('attivo_vs_latente')
                            node_data['risposta_twitch'] = r.get('risposta_twitch')
                            node_data['pressione_soglia'] = r.get('pressione_soglia')
                        
                        sessions[session_key][nodo_key] = node_data
                
                # Converti i dizionari di nodi in liste per compatibilità con il codice esistente
                sessions_final = {}
                for session_key, nodi_dict in sessions.items():
                    sessions_final[session_key] = list(nodi_dict.values())
                
                return sessions_final
                
        except Exception as e:
            print(f"❌ Errore critico in get_ptf_session_data: {e}")
            import traceback
            traceback.print_exc()
            return {}

    def build_diffusion_rows_tabella_seduta(
        self,
        paziente_id,
        tabella_id,
        seduta_k,
        include_ds_fallback=True,
        includi_tutti_i_nodi=True,
    ):
        """
        Righe per simulate_ptf_diffusion: un valore per nodo in tart_1 (default **0**).
        Se includi_tutti_i_nodi=True, **ogni** nodo della tabella è presente (0 se senza PTF/DS).
        Se False, solo nodi con tensione > 0 (es. analisi predittiva per seduta).
        """
        from core.modulo_ds_tabella_coverage import inferisci_modulo_da_nodo_ptf, trova_ds_copertura_tabella

        try:
            seduta_k = max(1, min(5, int(seduta_k or 1)))
        except (TypeError, ValueError):
            seduta_k = 1
        nodi = self.get_nodi_tabella_anetomy(tabella_id) or []
        if not nodi:
            return []
        nodo_a_modulo = {}
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT nodo, COALESCE(modulo,'') FROM anetomy_tabella_nodi WHERE tabella_id = ?",
                    (tabella_id,),
                )
                for row in cur.fetchall():
                    nodo_a_modulo[(row[0] or "").strip()] = (row[1] or "").strip()
        except Exception:
            pass

        def _dk_row(r):
            x = r.get("data_rilevazione") or ""
            return str(x)[:10] if x else ""

        # Data della seduta k (finestra ultime 5 date DS): DS e PTF devono riferirsi a QUEL giorno,
        # altrimenti trova_ds_copertura vedrebbe sempre la DS più recente (lista ordinata DESC).
        data_target = self.get_data_seduta_ds_finestra_cinque(paziente_id, seduta_k)

        tutte_ds_raw = self.get_rilevazioni_paziente(
            paziente_id, tipo_rilevazione="Disfunzione_Somatica", limit=12000
        )
        tutte_ds = sorted(
            tutte_ds_raw,
            key=lambda x: x.get("data_rilevazione", ""),
            reverse=True,
        )
        if data_target:
            tutte_ds = [r for r in tutte_ds if _dk_row(r) == data_target]
        out = []
        for n in nodi:
            n = (n or "").strip()
            if not n:
                continue
            mod_r = (nodo_a_modulo.get(n) or "").strip() or inferisci_modulo_da_nodo_ptf(
                n, self.get_moduli
            )
            if not mod_r:
                mod_r = ""
            rv = {}
            if mod_r:
                rv = self.get_rilevazioni_modulo_per_misurazione(
                    paziente_id,
                    mod_r,
                    "PTF",
                    seduta_k,
                    data_giorno_ymd=data_target,
                ) or {}
            v = 0
            if n in rv:
                v = int(rv[n].get("tart_value") or 0)
            if v <= 0 and include_ds_fallback and mod_r:
                r, _ = trova_ds_copertura_tabella(
                    tutte_ds, n, mod_r, tart_get_moduli=self.get_moduli
                )
                if r:
                    t1, _, _, _, _ = self._converti_disfunzione_somatica_a_ptf(
                        r.get("tart_1", 0) or 0,
                        r.get("tart_2", 0) or 0,
                        r.get("tart_3", 0) or 0,
                        r.get("tart_4", 0) or 0,
                        r.get("tart_5", 0) or 0,
                        r.get("tart_globale"),
                    )
                    v = int(t1 or 0)
            v = max(0, min(3, int(v)))
            if includi_tutti_i_nodi or v > 0:
                out.append(
                    {
                        "nodo": n,
                        "tart_1": float(v),
                        "tart_2": 0.0,
                        "tart_3": 0.0,
                        "tart_4": 0.0,
                        "tart_5": 0.0,
                        "tipo_rilevazione": "PTF",
                        "modulo": mod_r or "",
                    }
                )
        return out

    def get_stato_completamento_modulo(self, paziente_id, modulo, tipo_rilevazione="PTF", misurazione_numero=1):
        """
        Restituisce lo stato di completamento di un modulo per una specifica misurazione
        
        Args:
            paziente_id: ID del paziente
            modulo: Nome del modulo
            tipo_rilevazione: Tipo di rilevazione (default: "PTF")
            misurazione_numero: Numero della misurazione cronologica (1-5)
        
        Returns:
            Dict con:
                - nodi_totali: Numero totale di nodi nel modulo
                - nodi_completati: Numero di nodi con misurazione presente
                - percentuale_completamento: Percentuale di completamento
                - nodi_mancanti: Lista di nodi senza misurazione
                - nodi_completati_list: Lista di nodi con misurazione presente
        """
        moduli = self.get_moduli()
        modulo_data = next((m for m in moduli if m['nome'] == modulo), None)
        
        if not modulo_data:
            return {
                'nodi_totali': 0,
                'nodi_completati': 0,
                'percentuale_completamento': 0,
                'nodi_mancanti': [],
                'nodi_completati_list': []
            }
        
        nodi_modulo = modulo_data['nodi']
        nodi_totali = len(nodi_modulo)
        
        # Recupera tutte le rilevazioni per questo modulo e misurazione
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT DISTINCT nodo 
                FROM tart_rilevazioni 
                WHERE paziente_id = ? AND modulo = ? AND tipo_rilevazione = ? 
                AND tart_{} > 0
            '''.format(misurazione_numero), (paziente_id, modulo, tipo_rilevazione))
            
            nodi_completati = [row[0] for row in cursor.fetchall()]
        
        nodi_completati_set = set(nodi_completati)
        nodi_mancanti = [n for n in nodi_modulo if n not in nodi_completati_set]
        
        # ✅ CORREZIONE: Calcola percentuale limitandola a 100% max
        # Se ci sono più nodi completati del previsto (nodi extra), la percentuale è 100%
        if nodi_totali > 0:
            percentuale = min(100.0, (len(nodi_completati) / nodi_totali * 100))
        else:
            percentuale = 0.0
        
        return {
            'nodi_totali': nodi_totali,
            'nodi_completati': len(nodi_completati),
            'percentuale_completamento': round(percentuale, 1),
            'nodi_mancanti': nodi_mancanti,
            'nodi_completati_list': nodi_completati
        }
    
    def get_stato_completamento_tutti_moduli(self, paziente_id, tipo_rilevazione="PTF", misurazione_numero=1):
        """
        Restituisce lo stato di completamento per tutti i moduli
        
        Returns:
            Lista di dict con stato completamento per ogni modulo
        """
        moduli = self.get_moduli()
        stati = []
        
        for modulo in moduli:
            stato = self.get_stato_completamento_modulo(
                paziente_id, modulo['nome'], tipo_rilevazione, misurazione_numero
            )
            stato['modulo'] = modulo['nome']
            stato['descrizione'] = modulo.get('descrizione', '')
            stati.append(stato)
        
        return stati
    
    def get_data_seduta_ds_finestra_cinque(self, paziente_id, seduta_k):
        """
        Data YYYY-MM-DD della seduta 1–5 nella finestra «ultime 5 date» con almeno una DS
        (stessa logica della tabella unificata e della cronologia sedute). None se fuori range.
        """
        tutte = self.get_rilevazioni_paziente(
            paziente_id, tipo_rilevazione="Disfunzione_Somatica", limit=12000
        )

        def _dk_row(r):
            x = r.get("data_rilevazione") or ""
            return str(x)[:10] if x else ""

        d_uniq = sorted({_dk_row(r) for r in tutte if _dk_row(r)})
        if len(d_uniq) > 5:
            d_uniq = d_uniq[-5:]
        try:
            sk = max(1, min(5, int(seduta_k or 1)))
        except (TypeError, ValueError):
            sk = 1
        if sk <= len(d_uniq):
            return d_uniq[sk - 1]
        return None

    def get_rilevazioni_modulo_per_misurazione(
        self,
        paziente_id,
        modulo,
        tipo_rilevazione="PTF",
        misurazione_numero=1,
        data_giorno_ymd=None,
    ):
        """
        Restituisce tutte le rilevazioni di un modulo per una specifica misurazione (colonna tart_N).

        Se ``data_giorno_ymd`` è ``YYYY-MM-DD``, filtra le righe a quella data (allineato alla seduta
        nella tabella unificata). Se nessuna riga coincide, ripete senza filtro data (compatibilità
        dati storici con una sola riga per nodo).
        """
        misurazione_numero = max(1, min(5, int(misurazione_numero or 1)))
        col = f"tart_{misurazione_numero}"

        def _fetch(use_date):
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if use_date:
                    cursor.execute(
                        f"""
                        SELECT nodo, {col}, id
                        FROM tart_rilevazioni
                        WHERE paziente_id = ? AND modulo = ? AND tipo_rilevazione = ?
                          AND substr(COALESCE(data_rilevazione, ''), 1, 10) = ?
                        """,
                        (paziente_id, modulo, tipo_rilevazione, use_date[:10]),
                    )
                else:
                    cursor.execute(
                        f"""
                        SELECT nodo, {col}, id
                        FROM tart_rilevazioni
                        WHERE paziente_id = ? AND modulo = ? AND tipo_rilevazione = ?
                        """,
                        (paziente_id, modulo, tipo_rilevazione),
                    )
                return cursor.fetchall()

        dg = (data_giorno_ymd or "").strip()[:10] if data_giorno_ymd else ""
        rows = _fetch(dg) if len(dg) >= 10 else _fetch(None)
        if dg and len(dg) >= 10 and not rows:
            rows = _fetch(None)

        risultati = {}
        for row in rows:
            nodo, tart_value, rilevazione_id = row
            risultati[nodo] = {
                "tart_value": tart_value if tart_value else 0,
                "rilevazione_id": rilevazione_id,
                "presente": tart_value is not None and tart_value > 0,
            }
        return risultati
    
    def get_statistiche_per_seduta(self, paziente_id):
        """
        Calcola le statistiche per seduta PTF:
        - Numero di nodi rilevati per seduta
        - Media TART complessiva per seduta (media di tutti i valori TART_1..TART_5 di tutti i nodi)
        """
        try:
            sessions = self.get_ptf_session_data(paziente_id)
            
            if not sessions:
                return []
            
            # Ordina le sessioni per data (dalla più vecchia alla più recente - cronologico)
            session_dates = sorted(sessions.keys(), reverse=False)
            
            statistiche = []
            # Enumera dalla più vecchia (1° Seduta) alla più recente
            for idx, session_date in enumerate(session_dates, 1):
                session_data = sessions[session_date]
                
                # Numero di nodi unici in questa seduta
                num_nodi = len(session_data)
                
                # Calcola la media TART complessiva
                # CORREZIONE: Ogni tart_X è una misurazione cronologica separata (0-3)
                # La media deve essere calcolata su tutti i valori TART misurati (non-zero) di tutti i nodi
                somma_tart_totale = 0
                conteggio_valori = 0
                
                for nodo_data in session_data:
                    # Per ogni nodo, considera ogni misurazione cronologica (tart_1..tart_5) come valore separato
                    # Somma solo i valori misurati (non-zero) e conta quante misurazioni ci sono
                    for i in range(1, 6):
                        valore_tart = nodo_data.get(f'tart_{i}', 0)
                        if valore_tart > 0:  # Solo valori misurati (non-zero)
                            somma_tart_totale += valore_tart
                            conteggio_valori += 1
                
                # Media TART complessiva = somma di tutti i valori TART misurati / numero di misurazioni
                # Esempio: 3 nodi con tart_1=2, tart_2=1, tart_3=0 → somma=3, conteggio=2, media=1.5
                media_tart = somma_tart_totale / conteggio_valori if conteggio_valori > 0 else 0.0
                
                statistiche.append({
                    'seduta_numero': idx,
                    'seduta_data': session_date,
                    'num_nodi': num_nodi,
                    'media_tart': round(media_tart, 2),
                    'somma_tart_totale': somma_tart_totale,
                    'conteggio_valori': conteggio_valori
                })
            
            return statistiche
            
        except Exception as e:
            print(f"❌ Errore nel calcolo statistiche per seduta: {e}")
            import traceback
            traceback.print_exc()
            return []

    def get_vas_data(self, paziente_id):
        """Recupera i dati VAS del paziente (placeholder)"""
        # Placeholder - mantenuto per compatibilità
        sessions = self.get_ptf_session_data(paziente_id)
        num_sessions = len(sessions)
        
        if num_sessions > 0:
            return [max(1, 8 - i) for i in range(num_sessions)]
        else:
            return [5]

    def get_score_complessita_clinica(self, paziente_id):
        """Recupera lo Score di Complessità Clinica (SCC) dalle analisi"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # PRIMA verifica se la colonna esiste
                cursor.execute("PRAGMA table_info(analisi)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'score_complessita' not in columns:
                    print("⚠️ Colonna score_complessita non trovata. Usando valori di default.")
                    # Fallback: usa VAS o valori simulati
                    return self._get_scc_fallback(paziente_id)
                
                # Query corretta se la colonna esiste
                cursor.execute('''
                    SELECT a.data_analisi, a.score_complessita, c.data_colloquio
                    FROM analisi a
                    LEFT JOIN colloqui c ON a.colloquio_id = c.id
                    WHERE a.paziente_id = ? 
                    AND a.score_complessita IS NOT NULL
                    AND a.score_complessita > 0
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC
                ''', (paziente_id,))
                
                results = cursor.fetchall()
                
                if not results:
                    print("⚠️ Nessun dato SCC trovato. Usando fallback.")
                    return self._get_scc_fallback(paziente_id)
                
                scc_data = []
                for row in results:
                    scc_data.append({
                        'data': row[0],
                        'value': float(row[1]),
                        'data_colloquio': row[2]
                    })
                
                print(f"✅ Trovati {len(scc_data)} valori SCC per paziente {paziente_id}")
                return scc_data
                
        except Exception as e:
            print(f"❌ Errore nel recupero SCC: {e}")
            # Fallback in caso di errore
            return self._get_scc_fallback(paziente_id)

    def get_vas_medio_per_seduta(self, paziente_id):
        """
        Recupera il VAS medio per seduta dalle analisi (stesso ordine di get_score_complessita_clinica).
        Usa assessment.vas_medio da analisi_soap o, se mancante, media di codici_icd[].vas_condizione.
        Ritorna lista di dict come get_score_complessita_clinica: [{'data', 'value', 'data_colloquio'}].
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT a.data_analisi, a.analisi_soap, a.codici_icd, c.data_colloquio
                    FROM analisi a
                    LEFT JOIN colloqui c ON a.colloquio_id = c.id
                    WHERE a.paziente_id = ?
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC
                ''', (paziente_id,))
                rows = cursor.fetchall()
            if not rows:
                return []
            import json
            out = []
            for row in rows:
                data_analisi, analisi_soap, codici_icd, data_colloquio = row[0], row[1], row[2], row[3]
                value = None
                if analisi_soap:
                    try:
                        soap = json.loads(analisi_soap) if isinstance(analisi_soap, str) else analisi_soap
                        assessment = (soap or {}).get('assessment') or {}
                        value = assessment.get('vas_medio')
                        if value is None:
                            value = assessment.get('vah')
                        if value is not None:
                            value = float(value)
                    except Exception:
                        pass
                if value is None and codici_icd:
                    try:
                        codici = json.loads(codici_icd) if isinstance(codici_icd, str) else codici_icd
                        if isinstance(codici, list):
                            vals = []
                            for c in codici:
                                if isinstance(c, dict):
                                    v = c.get('vas_condizione') or c.get('vas')
                                    if v is not None:
                                        try:
                                            vals.append(float(v))
                                        except (TypeError, ValueError):
                                            pass
                            if vals:
                                value = sum(vals) / len(vals)
                    except Exception:
                        pass
                if value is not None:
                    out.append({
                        'data': data_analisi,
                        'value': float(value),
                        'data_colloquio': data_colloquio
                    })
            return out
        except Exception as e:
            print(f"❌ Errore nel recupero VAS per seduta: {e}")
            return []

    def _get_scc_fallback(self, paziente_id):
        """Fallback per SCC quando la colonna non esiste o non ci sono dati"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Prova a recuperare dati VAS come fallback per SCC
                cursor.execute('''
                    SELECT a.data_analisi, a.codici_icd
                    FROM analisi a
                    WHERE a.paziente_id = ? 
                    AND a.codici_icd IS NOT NULL
                    ORDER BY a.data_analisi DESC
                    LIMIT 10
                ''', (paziente_id,))
                
                results = cursor.fetchall()
                
                if not results:
                    # Se non ci sono dati, genera valori simulati basati sulle sessioni PTF
                    sessions = self.get_ptf_session_data(paziente_id)
                    if sessions:
                        # Calcola SCC basato sul numero di nodi con TART > 0 (valore approssimativo)
                        scc_data = []
                        base_scc = 30.0  # Valore base SCC (scala 0-100)
                        
                        for session_date, session_data in sessions.items():
                            nodi_con_tensione = sum(1 for node in session_data 
                                                if node['tart_1'] > 0 or node['tart_2'] > 0 or node['tart_3'] > 0)
                            scc_value = min(100.0, base_scc + (nodi_con_tensione * 2.0))
                            scc_data.append({
                                'data': session_date,
                                'value': scc_value,
                                'data_colloquio': session_date
                            })
                        
                        return scc_data
                    else:
                        # Ultimo fallback: valori di default SCC (scala 0-100)
                        return [
                            {'data': '2024-01-01', 'value': 50.0, 'data_colloquio': '2024-01-01'},
                            {'data': '2024-01-15', 'value': 45.0, 'data_colloquio': '2024-01-15'},
                            {'data': '2024-02-01', 'value': 40.0, 'data_colloquio': '2024-02-01'}
                        ]
                
                # Usa i dati VAS esistenti come proxy per CCC
                ccc_data = []
                for i, row in enumerate(results):
                    # Simula miglioramento nel tempo
                    ccc_value = 6.0 - (i * 0.5)  # Da 6.0 a valori più bassi
                    ccc_value = max(3.0, min(8.0, ccc_value))  # Mantieni tra 3 e 8
                    
                    ccc_data.append({
                        'data': row[0],
                        'value': ccc_value,
                        'data_colloquio': row[0]
                    })
                
                return ccc_data
                
        except Exception as e:
            print(f"❌ Errore nel fallback CCC: {e}")
            return [
                {'data': '2024-01-01', 'value': 6.0, 'data_colloquio': '2024-01-01'},
                {'data': '2024-01-15', 'value': 5.5, 'data_colloquio': '2024-01-15'},
                {'data': '2024-02-01', 'value': 5.0, 'data_colloquio': '2024-02-01'}
            ]

    def get_vas_medio_per_seduta(self, paziente_id):
        """
        Recupera il VAS medio per seduta dalle analisi (allineato a data_colloquio).
        Per ogni analisi: da assessment.vas_medio (analisi_soap) o media di codici_icd[].vas_condizione.
        Ritorna lista di dict come get_score_complessita_clinica: [{'data', 'value', 'data_colloquio'}].
        """
        import json
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT a.data_analisi, a.analisi_soap, a.codici_icd, c.data_colloquio
                    FROM analisi a
                    LEFT JOIN colloqui c ON a.colloquio_id = c.id
                    WHERE a.paziente_id = ?
                    ORDER BY COALESCE(c.data_colloquio, a.data_analisi) DESC
                ''', (paziente_id,))
                rows = cursor.fetchall()
                if not rows:
                    return []
                out = []
                for row in rows:
                    data_analisi, analisi_soap_json, codici_icd_json, data_colloquio = row[0], row[1], row[2], row[3]
                    data_colloquio = data_colloquio or data_analisi
                    value = None
                    if analisi_soap_json:
                        try:
                            soap = json.loads(analisi_soap_json)
                            assessment = (soap or {}).get('assessment') or {}
                            value = assessment.get('vas_medio')
                            if value is not None:
                                value = float(value)
                        except Exception:
                            pass
                    if value is None and codici_icd_json:
                        try:
                            codici = json.loads(codici_icd_json)
                            if isinstance(codici, list) and codici:
                                vals = []
                                for c in codici:
                                    if isinstance(c, dict):
                                        v = c.get('vas_condizione') or c.get('vas')
                                        if v is not None:
                                            try:
                                                vals.append(float(v))
                                            except (TypeError, ValueError):
                                                pass
                                if vals:
                                    value = sum(vals) / len(vals)
                        except Exception:
                            pass
                    if value is None:
                        continue
                    out.append({
                        'data': data_analisi,
                        'value': value,
                        'data_colloquio': data_colloquio
                    })
                return out
        except Exception as e:
            print(f"❌ Errore nel recupero VAS per seduta: {e}")
            return []

    def get_historical_groups_data(self, paziente_id):
        """
        Recupera i dati storici dei gruppi G per analisi predittiva
        Restituisce una lista di sessioni con i gruppi G calcolati
        """
        sessions = self.get_ptf_session_data(paziente_id)
        historical_data = []
        
        for session_date, session_data in sessions.items():
            # Per ogni sessione, calcoliamo i gruppi G
            # Questo richiede la rete anatomica, quindi restituiamo placeholder
            # La vera implementazione sarà nella dashboard con AnatomicalNetwork
            historical_data.append({
                'session_date': session_date,
                'data_count': len(session_data),
                'total_tart': sum(
                    sum([r[f'tart_{i}'] for i in range(1, 6)]) 
                    for r in session_data
                )
            })
        
        return historical_data

    def get_complete_session_analysis(self, paziente_id, session_date):
        """
        Recupera tutti i dati per una sessione completa di analisi PTF
        """
        session_data = self.get_ptf_session_data(paziente_id, session_date)
        
        if not session_data or session_date not in session_data:
            return None
        
        current_session = session_data[session_date]
        
        # Calcola statistiche della sessione
        total_nodes = len(current_session)
        tart_totals = []
        
        for node_data in current_session:
            node_total = sum([node_data[f'tart_{i}'] for i in range(1, 6)])
            tart_totals.append(node_total)
        
        stats = {
            'session_date': session_date,
            'total_nodes': total_nodes,
            'max_tart': max(tart_totals) if tart_totals else 0,
            'min_tart': min(tart_totals) if tart_totals else 0,
            'avg_tart': sum(tart_totals) / len(tart_totals) if tart_totals else 0,
            'total_tart': sum(tart_totals)
        }
        
        return {
            'session_data': current_session,
            'statistics': stats,
            'moduli_presenti': list(set([r['modulo'] for r in current_session]))
        }

    def export_ptf_data(self, paziente_id, format='csv'):
        """
        Esporta i dati PTF per analisi esterne
        """
        sessions = self.get_ptf_session_data(paziente_id)
        
        if format == 'csv':
            # Prepara dati per CSV
            csv_data = []
            for session_date, session_data in sessions.items():
                for node_data in session_data:
                    csv_data.append({
                        'paziente_id': paziente_id,
                        'session_date': session_date,
                        'nodo': node_data['nodo'],
                        'modulo': node_data['modulo'],
                        'tart_1': node_data['tart_1'],
                        'tart_2': node_data['tart_2'],
                        'tart_3': node_data['tart_3'],
                        'tart_4': node_data['tart_4'],
                        'tart_5': node_data['tart_5'],
                        'tart_total': sum([node_data[f'tart_{i}'] for i in range(1, 6)])
                    })
            return csv_data
        
        return sessions