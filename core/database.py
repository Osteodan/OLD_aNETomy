import sqlite3
import os
import json
import time
from contextlib import contextmanager
from datetime import datetime

class DatabaseManager:
    def __init__(self, db_path):
        self.db_path = db_path
        self._original_db_path = db_path
        # Verifica che la directory del database esista e sia scrivibile
        abs_db_path = os.path.abspath(db_path)
        db_dir = os.path.dirname(abs_db_path)
        # Crea directory se non esiste (se non è root)
        if db_dir and db_dir != os.path.dirname(db_dir):  # Evita root directory
            if not os.path.exists(db_dir):
                try:
                    os.makedirs(db_dir, exist_ok=True)
                except OSError as e:
                    raise PermissionError(
                        f"Impossibile creare directory database: {db_dir}. "
                        f"Errore: {e}"
                    )
            # Verifica permessi di scrittura
            if not os.access(db_dir, os.W_OK):
                raise PermissionError(
                    f"Directory database non scrivibile: {db_dir}. "
                    f"Verifica i permessi o sposta il database in una directory locale."
                )
        
        # Verifica se il database è in OneDrive e suggerisce migrazione
        self._check_onedrive_location()
    
    def _check_onedrive_location(self):
        """Verifica se il database è in OneDrive e suggerisce migrazione"""
        abs_path = os.path.abspath(self.db_path)
        if 'onedrive' in abs_path.lower():
            # Database è in OneDrive - potrebbe causare problemi
            # Suggerisci migrazione a directory locale
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            local_data_dir = os.path.join(project_root, 'data')
            local_db_path = os.path.join(local_data_dir, os.path.basename(self.db_path))
            
            # Se il database locale non esiste e quello OneDrive sì, suggerisci migrazione
            if os.path.exists(self.db_path) and not os.path.exists(local_db_path):
                import warnings
                warnings.warn(
                    f"⚠️ Database trovato in OneDrive: {self.db_path}\n"
                    f"   Questo può causare errori I/O durante la sincronizzazione.\n"
                    f"   Esegui: python tools/migrate_database_to_local.py\n"
                    f"   per migrare il database in: {local_db_path}",
                    UserWarning
                )
    
    # ============================================
    # METODI HELPER PRIVATI
    # ============================================
    
    @contextmanager
    def get_connection(self, retries=3, retry_delay=0.1):
        """
        Context manager per connessioni al database con retry logic.

        Il retry riguarda SOLO l'apertura/setup della connessione. Dopo ``yield`` non si
        ripete mai il ciclo (un solo yield), altrimenti ``@contextmanager`` può generare
        ``RuntimeError: generator didn't stop after throw()`` se il corpo del ``with``
        solleva eccezioni catturate dal ``for`` esterno (es. sqlite3.OperationalError).
        """
        last_error = None
        conn = None

        for attempt in range(retries):
            try:
                conn = sqlite3.connect(
                    self.db_path,
                    timeout=10.0,
                    check_same_thread=False,
                )
                try:
                    conn.execute("PRAGMA journal_mode=WAL;")
                except (sqlite3.OperationalError, sqlite3.DatabaseError):
                    pass
                try:
                    conn.execute("PRAGMA synchronous=NORMAL;")
                    conn.execute("PRAGMA foreign_keys=ON;")
                except (sqlite3.OperationalError, sqlite3.DatabaseError):
                    conn.close()
                    raise
                conn.row_factory = sqlite3.Row
                break
            except (sqlite3.OperationalError, sqlite3.DatabaseError, OSError) as e:
                if conn:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
                error_msg = str(e).lower()
                if (
                    (
                        "disk i/o error" in error_msg
                        or "database is locked" in error_msg
                        or "unable to open database file" in error_msg
                        or "invalid argument" in error_msg
                    )
                    and attempt < retries - 1
                ):
                    last_error = e
                    time.sleep(retry_delay * (2 ** attempt))
                    continue
                raise

        if conn is None:
            if last_error:
                error_details = f"Database I/O error dopo {retries} tentativi.\n"
                error_details += f"Percorso database: {self.db_path}\n"
                error_details += "Possibile conflitto con OneDrive sync.\n"
                error_details += (
                    "Soluzione: Sposta il database in una directory locale non sincronizzata.\n"
                )
                error_details += f"Ultimo errore: {last_error}"
                raise sqlite3.OperationalError(error_details) from last_error
            raise sqlite3.OperationalError(
                f"Impossibile aprire il database: {self.db_path}"
            )

        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:
                pass
    
    def _format_date(self, date_value):
        """
        Formatta un valore di data per l'inserimento nel database.
        
        Args:
            date_value: Stringa, datetime o None
            
        Returns:
            Stringa formattata o None
        """
        if not date_value:
            return None
        
        if isinstance(date_value, str):
            # Se è una stringa 'None' o vuota, restituisci None
            if date_value.lower() in ['none', 'null', '']:
                return None
            # Altrimenti restituisci la stringa così com'è
            return date_value.strip()
        
        elif isinstance(date_value, datetime):
            # Formatta datetime in stringa ISO
            return date_value.isoformat()
        
        return str(date_value)
    
       
    # ============================================
    # INIZIALIZZAZIONE DATABASE
    # ============================================
    def init_all_databases(self):
        """Inizializza solo i database core (utenti, pazienti, colloqui, analisi) - Con cache per evitare reinizializzazioni"""
        # Cache per evitare reinizializzazioni multiple - usa flag persistente
        if hasattr(self, '_initialized') and self._initialized:
            return  # Già inizializzato
        
        try:
            # Auth prima del main: tabelle in init_main_db (es. _apprendimento_ai) referenziano utenti
            self.init_auth_db()
            self.init_main_db()
            # Record paziente fittizio per FK audit_log_api (chiamate Gemini senza scheda)
            try:
                from core.gemini_audit_helper import ensure_system_audit_patient

                ensure_system_audit_patient(self)
            except Exception:
                pass
            self.init_followup_db()
            self.init_privacy_db()  # 🔒 Privacy by Design - Tabelle GDPR
            # ✅ RIATTIVATO: Modulo HRV per analisi neurovegetativa
            self.init_hrv_db()
            # 🚫 DISABILITATI: Moduli esami strumentali (Myoton, Stabilometria)
            # self.init_myoton_db()
            # self.init_stabilometria_db()
            # 🛠️ SPOSTA verifica_aggiornamenti_db alla FINE
            self.verifica_aggiornamenti_db()
            self._initialized = True  # Marca come inizializzato
            # Non stampare ogni volta per ridurre output
        except Exception as e:
            # Log dell'errore (non critico, solo avviso)
            pass
        
    def init_main_db(self):
        """Inizializza il database principale"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella pazienti (con campi per Fase 1/Fase 2)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS pazienti (
                    id TEXT PRIMARY KEY,
                    data_visita DATE,
                    eta INTEGER,
                    sesso TEXT,
                    peso REAL,
                    altezza REAL,
                    data_registrazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    note TEXT,
                    creato_da INTEGER,
                    fase_progetto TEXT DEFAULT 'Fase 1',
                    dati_sintetici BOOLEAN DEFAULT 0,
                    consenso_informato BOOLEAN DEFAULT 0,
                    data_consenso TIMESTAMP
                )
            ''')
            
            # Verifica e aggiungi campi se non esistenti (per database esistenti)
            cursor.execute("PRAGMA table_info(pazienti)")
            columns_pazienti = [col[1] for col in cursor.fetchall()]
            
            # Aggiungi colonne mancanti con commit per assicurare persistenza
            if 'fase_progetto' not in columns_pazienti:
                cursor.execute('ALTER TABLE pazienti ADD COLUMN fase_progetto TEXT DEFAULT "Fase 1"')
                conn.commit()
                # Campo aggiunto
                pass
            if 'dati_sintetici' not in columns_pazienti:
                cursor.execute('ALTER TABLE pazienti ADD COLUMN dati_sintetici BOOLEAN DEFAULT 0')
                conn.commit()
                # Campo aggiunto
                pass
            if 'consenso_informato' not in columns_pazienti:
                cursor.execute('ALTER TABLE pazienti ADD COLUMN consenso_informato BOOLEAN DEFAULT 0')
                conn.commit()
                # Campo aggiunto
                pass
            if 'data_consenso' not in columns_pazienti:
                cursor.execute('ALTER TABLE pazienti ADD COLUMN data_consenso TIMESTAMP')
                conn.commit()
                # Campo aggiunto
                pass
            
            # Indici su pazienti: le colonne possono essere aggiunte dopo da PazienteModel / migrazioni
            try:
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_pazienti_stato_eliminazione ON pazienti(stato_trattamento, data_eliminazione)"
                )
            except sqlite3.OperationalError:
                pass
            try:
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_pazienti_ultimo_incontro ON pazienti(data_ultimo_incontro DESC)"
                )
            except sqlite3.OperationalError:
                pass
            try:
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_pazienti_terapista ON pazienti(terapista_referente_id)"
                )
            except sqlite3.OperationalError:
                pass
            
            # Tabella colloqui - CORRETTA: data_colloquio può essere NULL
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS colloqui (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_colloquio TIMESTAMP,  -- Rimossa DEFAULT, può essere NULL
                    testo_colloquio TEXT NOT NULL,
                    tipo_colloquio TEXT,
                    durata_minuti INTEGER,
                    note_operatore TEXT,
                    modalita_classificazione TEXT DEFAULT 'standard',  -- Modalità classificazione: 'standard' (ICD-11) o 'sportiva' (OSIICS)
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            # Migration: Aggiungi campo modalita_classificazione se non esiste
            try:
                cursor.execute("ALTER TABLE colloqui ADD COLUMN modalita_classificazione TEXT DEFAULT 'standard'")
                # Campo aggiunto
                pass
            except Exception:
                # Campo già esistente
                pass
            
            # Tabella analisi - CON note_operatore
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS analisi (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    colloquio_id INTEGER,
                    data_analisi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    analisi_soap TEXT,
                    codici_icd TEXT,
                    tart_data TEXT,
                    modello_utilizzato TEXT,
                    api_key_hash TEXT,
                    versione_analisi TEXT DEFAULT '1.0',
                    feedback_qualita INTEGER DEFAULT 0,
                    score_complessita REAL DEFAULT 0.0,
                    note_operatore TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (colloquio_id) REFERENCES colloqui (id)
                )
            ''')
            
            # Tabella apprendimento AI - Sistema di feedback per migliorare le analisi
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS _apprendimento_ai (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo_contenuto TEXT NOT NULL,  -- 'analisi_soap', 'codici_icd', 'disfunzioni', etc.
                    contenuto TEXT NOT NULL,        -- Testo originale o pattern identificato
                    correzione TEXT,                -- Correzione o esempio corretto
                    utilizzi_positivi INTEGER DEFAULT 0,
                    utilizzi_negativi INTEGER DEFAULT 0,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_ultimo_utilizzo TIMESTAMP,
                    user_id INTEGER,                -- Utente che ha fornito il feedback
                    contesto TEXT,                  -- Contesto aggiuntivo (es: tipo paziente, sintomi)
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella metriche utilizzo - Per tracciare pattern di utilizzo
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS _metriche_utilizzo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo_evento TEXT NOT NULL,
                    dati_evento TEXT,               -- JSON con dettagli evento
                    user_id INTEGER,
                    data_evento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')
            
            conn.commit()
    
    def init_auth_db(self):
        """Inizializza il database di autenticazione"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella utenti
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS utenti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    email TEXT UNIQUE,
                    password_hash TEXT NOT NULL,
                    ruolo TEXT NOT NULL DEFAULT 'operatore',
                    attivo BOOLEAN DEFAULT TRUE,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    ultimo_accesso TIMESTAMP,
                    creato_da INTEGER,
                    logo_personalizzato TEXT,
                    FOREIGN KEY (creato_da) REFERENCES utenti (id)
                )
            ''')
            
            # Migrazioni: aggiungi campi se non esistenti
            cursor.execute("PRAGMA table_info(utenti)")
            columns = [column[1] for column in cursor.fetchall()]
            
            if 'logo_personalizzato' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN logo_personalizzato TEXT')
            
            if 'rilevazioni_abilitate' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN rilevazioni_abilitate BOOLEAN DEFAULT TRUE')
                # Campo aggiunto rilevazioni_abilitate aggiunto alla tabella utenti")
            
            if 'nome_studio' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN nome_studio TEXT')
                # Campo aggiunto nome_studio aggiunto alla tabella utenti")
            
            if 'responsabile_firma' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN responsabile_firma TEXT')
                # Campo aggiunto responsabile_firma aggiunto alla tabella utenti")
            
            if 'nome' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN nome TEXT')
                # Campo aggiunto nome aggiunto alla tabella utenti")
            
            if 'cognome' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN cognome TEXT')
                # Campo aggiunto cognome aggiunto alla tabella utenti")
            
            if 'struttura' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN struttura TEXT')
                # Campo aggiunto struttura aggiunto alla tabella utenti")
            
            if 'footer_report' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN footer_report TEXT')
                # Campo aggiunto footer_report aggiunto alla tabella utenti")
            
            if 'gemini_api_key_encrypted' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN gemini_api_key_encrypted TEXT')
                # Campo aggiunto gemini_api_key_encrypted aggiunto alla tabella utenti")
            
            # Campi fiscali per PDF legali
            if 'partita_iva' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN partita_iva TEXT')
                # Campo aggiunto partita_iva aggiunto alla tabella utenti")
            
            if 'indirizzo_completo' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN indirizzo_completo TEXT')
                # Campo aggiunto indirizzo_completo aggiunto alla tabella utenti")
            
            if 'telefono' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN telefono TEXT')
                # Campo aggiunto telefono aggiunto alla tabella utenti")
            
            if 'pec' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN pec TEXT')
                # Campo aggiunto pec aggiunto alla tabella utenti")
            
            if 'codice_fiscale' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN codice_fiscale TEXT')
                # Campo aggiunto codice_fiscale aggiunto alla tabella utenti")
            
            if 'codice_destinatario' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN codice_destinatario TEXT')
                # Campo aggiunto codice_destinatario aggiunto alla tabella utenti")
            
            # Campi anagrafici per documenti legali
            if 'luogo_nascita' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN luogo_nascita TEXT')
                # Campo aggiunto luogo_nascita aggiunto alla tabella utenti")
            
            if 'data_nascita' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN data_nascita TEXT')
                # Campo aggiunto data_nascita aggiunto alla tabella utenti")
            
            if 'citta_residenza' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN citta_residenza TEXT')
                # Campo aggiunto citta_residenza aggiunto alla tabella utenti")
            
            # 🆕 PREMIUM: Campi per abbonamento premium
            if 'piano_abbonamento' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN piano_abbonamento TEXT DEFAULT "free"')
                # Campo aggiunto piano_abbonamento aggiunto alla tabella utenti")
            
            if 'data_scadenza_premium' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN data_scadenza_premium TIMESTAMP')
                # Campo aggiunto data_scadenza_premium aggiunto alla tabella utenti")

            # Piano commerciale Base / Studio / Completa (flag per utente; NULL = grandfather Completa)
            if 'product_tier' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN product_tier TEXT')

            # Dettatura cloud APS (Google Cloud STT) — opt-in + usage MVP
            if 'dettatura_cloud_opt_in' not in columns:
                cursor.execute(
                    'ALTER TABLE utenti ADD COLUMN dettatura_cloud_opt_in INTEGER DEFAULT 0'
                )
            if 'dettatura_cloud_chunks_mese' not in columns:
                cursor.execute(
                    'ALTER TABLE utenti ADD COLUMN dettatura_cloud_chunks_mese INTEGER DEFAULT 0'
                )
            if 'dettatura_cloud_bytes_mese' not in columns:
                cursor.execute(
                    'ALTER TABLE utenti ADD COLUMN dettatura_cloud_bytes_mese INTEGER DEFAULT 0'
                )
            if 'dettatura_cloud_usage_yyyymm' not in columns:
                cursor.execute(
                    'ALTER TABLE utenti ADD COLUMN dettatura_cloud_usage_yyyymm TEXT'
                )
            
            if 'sottoruolo' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN sottoruolo TEXT')
                # Campo aggiunto sottoruolo aggiunto alla tabella utenti")
            
            if 'tipo_supervisore' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN tipo_supervisore TEXT')
                # Campo aggiunto tipo_supervisore aggiunto alla tabella utenti")
            
            # Campo per stato legale (blocco accesso AI)
            if 'user_status_legale' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN user_status_legale TEXT DEFAULT "Pending"')
                # Campo aggiunto user_status_legale aggiunto alla tabella utenti")
            
            # Campo per fase progetto (Fase 1 = sandbox, Fase 2 = ricerca reale)
            if 'fase_progetto' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN fase_progetto TEXT DEFAULT "Fase 1"')
                # Campo aggiunto fase_progetto aggiunto alla tabella utenti")
            
            # Campo per controllo globale Fase 2 (admin può bloccare/sbloccare)
            if 'fase_2_abilitata' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN fase_2_abilitata BOOLEAN DEFAULT 0')
                # Campo aggiunto fase_2_abilitata aggiunto alla tabella utenti")
            
            # Campo per controllo accesso app (clinica, anagrafica, entrambe)
            if 'app_access' not in columns:
                cursor.execute('ALTER TABLE utenti ADD COLUMN app_access TEXT DEFAULT "clinica"')
                # Campo aggiunto app_access aggiunto alla tabella utenti")
                # Valori possibili: "clinica", "anagrafica", "entrambe"
                # Default "clinica" per retrocompatibilità con utenti esistenti
            
            # Tabella configurazione globale sistema (per controllo Fase 2)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS configurazione_sistema (
                    chiave TEXT PRIMARY KEY,
                    valore TEXT NOT NULL,
                    descrizione TEXT,
                    aggiornato_da INTEGER,
                    data_aggiornamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (aggiornato_da) REFERENCES utenti(id)
                )
            ''')
            
            # Inserisci configurazione default se non esiste
            cursor.execute('SELECT COUNT(*) FROM configurazione_sistema WHERE chiave = "fase_2_globale"')
            if cursor.fetchone()[0] == 0:
                cursor.execute('''
                    INSERT INTO configurazione_sistema (chiave, valore, descrizione)
                    VALUES ('fase_2_globale', '0', 'Controllo globale Fase 2: 0=disabilitata, 1=abilitata')
                ''')
                print("[OK] Configurazione sistema inizializzata")
            
            # Tabella contratti per gestione documenti legali
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS contratti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    tipo_documento TEXT NOT NULL,  -- 'contratto_co_sviluppo', 'nda'
                    stato TEXT NOT NULL DEFAULT 'Non compilato',  -- 'Non compilato', 'In compilazione', 'In attesa approvazione', 'Approvato', 'Rifiutato'
                    dati_compilati TEXT,  -- JSON con dati del form
                    contratto_letto BOOLEAN DEFAULT 0,
                    contratto_accettato BOOLEAN DEFAULT 0,
                    data_lettura TIMESTAMP,
                    data_accettazione TIMESTAMP,
                    data_invio TIMESTAMP,
                    file_path_firmato TEXT,  -- Path del PDF firmato caricato
                    data_caricamento_firmato TIMESTAMP,
                    data_approvazione TIMESTAMP,
                    data_approvazione_preliminare TIMESTAMP,  -- Data prima approvazione (inizio periodo grazia 15gg)
                    data_rifiuto TIMESTAMP,
                    pec_ricevuta BOOLEAN DEFAULT 0,  -- Flag PEC ricevuta (annulla blocco 15gg)
                    cartaceo_ricevuto BOOLEAN DEFAULT 0,  -- Flag cartaceo ricevuto (annulla blocco 15gg)
                    note_admin TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES utenti (id) ON DELETE CASCADE
                )
            ''')
            
            # Migrazioni: aggiungi campi se non esistenti
            cursor.execute("PRAGMA table_info(contratti)")
            columns_contratti = [column[1] for column in cursor.fetchall()]
            
            if 'data_approvazione_preliminare' not in columns_contratti:
                cursor.execute('ALTER TABLE contratti ADD COLUMN data_approvazione_preliminare TIMESTAMP')
                # Campo aggiunto data_approvazione_preliminare aggiunto alla tabella contratti")
            
            if 'pec_ricevuta' not in columns_contratti:
                cursor.execute('ALTER TABLE contratti ADD COLUMN pec_ricevuta BOOLEAN DEFAULT 0')
                # Campo aggiunto pec_ricevuta aggiunto alla tabella contratti")
            
            if 'cartaceo_ricevuto' not in columns_contratti:
                cursor.execute('ALTER TABLE contratti ADD COLUMN cartaceo_ricevuto BOOLEAN DEFAULT 0')
                # Campo aggiunto cartaceo_ricevuto aggiunto alla tabella contratti")
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_contratti_user_id ON contratti(user_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_contratti_stato ON contratti(stato)')

            # Messaggi / feedback dall'amministratore verso un utente (operatore, supervisore, …)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messaggi_feedback_admin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id_destinatario INTEGER NOT NULL,
                    titolo TEXT NOT NULL,
                    testo TEXT,
                    creato_da INTEGER,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    letto INTEGER NOT NULL DEFAULT 0,
                    data_lettura TIMESTAMP,
                    FOREIGN KEY (user_id_destinatario) REFERENCES utenti (id) ON DELETE CASCADE,
                    FOREIGN KEY (creato_da) REFERENCES utenti (id) ON DELETE SET NULL
                )
            ''')
            cursor.execute(
                'CREATE INDEX IF NOT EXISTS idx_messaggi_fb_dest_letto '
                'ON messaggi_feedback_admin(user_id_destinatario, letto)'
            )

            # Messaggi / richieste dagli utenti verso l'amministratore (inbox admin)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS messaggi_inbox_admin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    titolo TEXT NOT NULL,
                    testo TEXT,
                    tipo TEXT NOT NULL DEFAULT 'generico',
                    meta_json TEXT,
                    letto INTEGER NOT NULL DEFAULT 0,
                    data_creazione TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    data_lettura TEXT,
                    FOREIGN KEY (user_id) REFERENCES utenti (id) ON DELETE CASCADE
                )
            ''')
            cursor.execute(
                'CREATE INDEX IF NOT EXISTS idx_inbox_admin_letto '
                'ON messaggi_inbox_admin(letto, data_creazione)'
            )

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS richieste_piano_abbonamento (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    piano_da TEXT,
                    piano_a TEXT NOT NULL,
                    nota TEXT,
                    stato TEXT NOT NULL DEFAULT 'in_attesa',
                    data_richiesta TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')

            # Tabella per contatti report (indirizzi e telefoni per footer PDF) - DEPRECATA (mantenuta per retrocompatibilità)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS utenti_contatti_report (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    utente_id INTEGER NOT NULL,
                    tipo TEXT NOT NULL CHECK(tipo IN ('indirizzo', 'telefono')),
                    valore TEXT NOT NULL,
                    ordine INTEGER DEFAULT 0,
                    FOREIGN KEY (utente_id) REFERENCES utenti (id) ON DELETE CASCADE
                )
            ''')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_utenti_contatti_report_utente_id ON utenti_contatti_report(utente_id)')

            # Tabella sessioni
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    session_token TEXT UNIQUE NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_scadenza TIMESTAMP NOT NULL,
                    attiva BOOLEAN DEFAULT TRUE,
                    ultimo_accesso TIMESTAMP,  -- FASE 1: Campo per timeout inattività
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')
            
            # Verifica e aggiungi campo ultimo_accesso se non esiste
            cursor.execute("PRAGMA table_info(sessioni)")
            columns_sessioni = [col[1] for col in cursor.fetchall()]
            if 'ultimo_accesso' not in columns_sessioni:
                cursor.execute('ALTER TABLE sessioni ADD COLUMN ultimo_accesso TIMESTAMP')
                conn.commit()
                # Campo aggiunto ultimo_accesso aggiunto alla tabella sessioni")
            
            # Indici per ottimizzare query frequenti su sessioni
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_sessioni_token ON sessioni(session_token)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_sessioni_user_attiva ON sessioni(user_id, attiva)')
            
            # Tabella log attività
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS log_attivita (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    tipo_azione TEXT NOT NULL,
                    descrizione TEXT,
                    dati_azione TEXT,
                    data_azione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    indirizzo_ip TEXT,
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella backup
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS backup_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    nome_file TEXT NOT NULL,
                    dimensione INTEGER,
                    data_backup TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tipo_backup TEXT NOT NULL,
                    note TEXT,
                    FOREIGN KEY (user_id) REFERENCES utenti (id)
                )
            ''')
            
            # Crea utente admin predefinito se non esiste
            # Non usare AuthManager qui: aprirebbe una seconda connessione (MetricsCollector) mentre
            # questa transazione è attiva e su SQLite file-based provoca "database is locked".
            cursor.execute("SELECT COUNT(*) FROM utenti WHERE ruolo = 'admin'")
            if cursor.fetchone()[0] == 0:
                import bcrypt as _bcrypt

                _salt = _bcrypt.gensalt(rounds=12)
                password_hash = _bcrypt.hashpw(b"admin123", _salt).decode("utf-8")
                cursor.execute(
                    """
                    INSERT INTO utenti (username, email, password_hash, ruolo, attivo)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    ("admin", "admin@anetomy.com", password_hash, "admin", True),
                )

                cursor.execute(
                    """
                    INSERT INTO utenti (username, email, password_hash, ruolo, attivo, creato_da)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    ("supervisore", "supervisore@anetomy.com", password_hash, "supervisore", True, 1),
                )

            conn.commit()
    
    def init_followup_db(self):
        """Inizializza il database per il follow-up"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella followup principale - SCHEMA COMPLETO CON data_scadenza
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS followup (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_followup TEXT NOT NULL,
                    data_creazione DATE DEFAULT CURRENT_DATE,
                    data_scadenza DATE,  -- 🆕 COLONNA MANCANTE
                    descrizione TEXT,
                    completato BOOLEAN DEFAULT 0,
                    note TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            # Tabella metriche_monitoraggio - SCHEMA AGGIORNATO
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS metriche_monitoraggio (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_metrica TEXT NOT NULL,
                    valore REAL NOT NULL,
                    unita_misura TEXT NOT NULL,
                    data_rilevazione DATE NOT NULL,
                    note TEXT,
                    operatore_id INTEGER,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            # Tabella followup_pazienti - SCHEMA AGGIORNATO
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS followup_pazienti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_followup TEXT NOT NULL,
                    data_followup DATE NOT NULL,
                    note TEXT,
                    completato BOOLEAN DEFAULT 0,
                    operatore_id INTEGER,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            # Tabella controlli_pazienti (mantenuta per compatibilità)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS controlli_pazienti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tipo_controllo TEXT NOT NULL,
                    frequenza_giorni INTEGER,
                    ultimo_controllo DATE,
                    prossimo_controllo DATE,
                    attivo BOOLEAN DEFAULT TRUE,
                    note TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            conn.commit()
            print("[OK] Tabelle followup inizializzate con successo")
    
    def init_privacy_db(self):
        """🔒 Privacy by Design - Inizializza tabelle GDPR/Privacy"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella consensi pazienti
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS consensi_pazienti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_consenso TEXT NOT NULL,  -- 'dati_sanitari', 'finalita_ulteriori'
                    data_consenso TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    versione_informativa TEXT NOT NULL,
                    firma_digitale TEXT,
                    ip_address TEXT,
                    revocato BOOLEAN DEFAULT 0,
                    data_revoca TIMESTAMP,
                    note TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_consensi_paziente_tipo 
                ON consensi_pazienti(paziente_id, tipo_consenso)
            ''')
            
            # Tabella audit log API (Privacy by Design - minimizza conservazione dati)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS audit_log_api (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_api TEXT NOT NULL,  -- 'gemini', 'who'
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    versione_api TEXT,
                    successo BOOLEAN DEFAULT 1,
                    tempo_impiegato_ms INTEGER,
                    errori TEXT,  -- JSON con errori se presenti
                    dati_inviati_anonimizzati BOOLEAN DEFAULT 1,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_audit_paziente 
                ON audit_log_api(paziente_id, timestamp)
            ''')
            
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_audit_tipo 
                ON audit_log_api(tipo_api, timestamp)
            ''')
            
            conn.commit()
            print("[OK] Tabelle Privacy/GDPR inizializzate con successo")
    
    def init_tart_db(self):
        """Inizializza le tabelle per i dati TART"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale per rilevazioni TART
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tart_rilevazioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_rilevazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    nodo TEXT NOT NULL,
                    modulo TEXT NOT NULL,
                    tart_1 INTEGER DEFAULT 0,
                    tart_2 INTEGER DEFAULT 0,
                    tart_3 INTEGER DEFAULT 0,
                    tart_4 INTEGER DEFAULT 0,
                    tart_5 INTEGER DEFAULT 0,
                    note TEXT,
                    operatore_id INTEGER,
                    tipo_rilevazione TEXT DEFAULT 'PTF',
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella per sessioni di analisi PTF
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS ptf_sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_sessione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    dati_input TEXT,
                    dati_output TEXT,
                    modello_utilizzato TEXT,
                    versione_algoritmo TEXT DEFAULT '1.0',
                    note TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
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
            # Termini nuovi rilevati durante l'analisi, da sottoporre a revisione (poi arricchiscono il dizionario)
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

    def init_hrv_db(self):
        """Inizializza le tabelle per i dati HRV"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale per dati HRV
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS hrv_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_rilevazione DATE NOT NULL,
                    tipo_analisi TEXT NOT NULL,
                    fase_test TEXT NOT NULL,
                    
                    -- Parametri temporali
                    sdnn REAL,
                    rmssd REAL,
                    pnn50 REAL,
                    
                    -- Parametri spettrali
                    lf_power REAL,
                    hf_power REAL,
                    lf_hf_ratio REAL,
                    lf_nu REAL,
                    hf_nu REAL,
                    
                    -- Parametri aggiuntivi
                    mean_hr REAL,
                    stress_index REAL,
                    total_power REAL,
                    
                    -- Metadati
                    durata_rilevazione INTEGER,
                    condizioni_rilevazione TEXT,
                    note TEXT,
                    operatore_id INTEGER,
                    
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella per sessioni HRV complete
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS hrv_sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_sessione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    protocollo_utilizzato TEXT,
                    fasi_completate TEXT, -- JSON array delle fasi
                    dati_completi TEXT, -- JSON con tutti i dati
                    interpretazione_ai TEXT,
                    note_cliniche TEXT,
                    operatore_id INTEGER,
                    
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id)
                )
            ''')
            
            # Tabella per report HRV comparativi
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS hrv_report (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    periodo_analisi TEXT,
                    dati_comparativi TEXT, -- JSON con analisi comparativa
                    sintesi_clinica TEXT,
                    raccomandazioni TEXT,
                    operatore_id INTEGER,
                    
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id)
                )
            ''')
            
            conn.commit()

    def init_myoton_db(self):
        """Inizializza le tabelle per i dati Myoton"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale per misurazioni Myoton
            cursor.execute('''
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
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            # Tabella per sessioni di analisi Myoton
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS myoton_sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_sessione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tipo_sessione TEXT NOT NULL,
                    muscoli_analizzati TEXT,
                    protocollo_utilizzato TEXT,
                    dati_completi TEXT,
                    analisi_comparativa TEXT,
                    note_cliniche TEXT,
                    operatore_id INTEGER,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti (id)
                )
            ''')
            
            conn.commit()
            print("✅ Tabelle Myoton inizializzate con successo")

    def init_stabilometria_db(self):
        """Inizializza le tabelle per i dati Stabilometria"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale delle sessioni stabilometriche - SCHEMA AGGIORNATO
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stabilometria_sessioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_acquisizione DATE NOT NULL,           -- ✅ NUOVA: Data reale esame
                    data_sessione DATE NOT NULL,               -- Mantenuto per compatibilità
                    data_caricamento DATETIME DEFAULT CURRENT_TIMESTAMP,
                    tipo_analisi TEXT DEFAULT 'Stabilometria',
                    durata_esame_secondi INTEGER,
                    operatore TEXT,
                    note TEXT,
                    file_origine TEXT,
                    -- Metadati tecnici
                    n_parametri INTEGER,
                    n_campioni INTEGER,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                    UNIQUE(paziente_id, data_acquisizione, file_origine)  -- ✅ Aggiornato
                )
            ''')
            
            # Tabella per i parametri stabilometrici dettagliati
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stabilometria_parametri (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessione_id INTEGER NOT NULL,
                    parametro_nome TEXT NOT NULL,
                    parametro_valore REAL NOT NULL,
                    parametro_unita TEXT,
                    parametro_tipo TEXT DEFAULT 'base', -- 'base', 'deviazione', 'area', 'velocita', etc.
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (sessione_id) REFERENCES stabilometria_sessioni (id) ON DELETE CASCADE,
                    UNIQUE(sessione_id, parametro_nome)
                )
            ''')
            
            # Tabella per i risultati dell'analisi clinica
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stabilometria_analisi (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sessione_id INTEGER NOT NULL,
                    -- Classificazione
                    profilo_clinico TEXT DEFAULT 'Normale', -- 'Normale', 'Lieve alterazione', 'Alterato'
                    livello_stabilita TEXT DEFAULT 'Buona stabilità',
                    bilanciamento TEXT DEFAULT 'Simmetrico',
                    -- Punteggi
                    punteggio_stabilita INTEGER DEFAULT 0,
                    differenza_carico_percentuale REAL DEFAULT 0,
                    -- Indicatori chiave
                    area_oscillazione_media REAL,
                    velocita_oscillazione_media REAL,
                    lunghezza_gomitolo_media REAL,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (sessione_id) REFERENCES stabilometria_sessioni (id) ON DELETE CASCADE,
                    UNIQUE(sessione_id)
                )
            ''')
            
            # Tabella per le raccomandazioni cliniche
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stabilometria_raccomandazioni (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    analisi_id INTEGER NOT NULL,
                    tipo_raccomandazione TEXT DEFAULT 'generale', -- 'generale', 'esercizio', 'valutazione', 'monitoraggio'
                    priorita INTEGER DEFAULT 1, -- 1=alta, 2=media, 3=bassa
                    testo_raccomandazione TEXT NOT NULL,
                    -- Timestamps
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (analisi_id) REFERENCES stabilometria_analisi (id) ON DELETE CASCADE
                )
            ''')
            
            # Indici per performance
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_stabilometria_paziente_data 
                ON stabilometria_sessioni(paziente_id, data_sessione)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_stabilometria_parametri_sessione 
                ON stabilometria_parametri(sessione_id)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_stabilometria_analisi_sessione 
                ON stabilometria_analisi(sessione_id)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_stabilometria_raccomandazioni_analisi 
                ON stabilometria_raccomandazioni(analisi_id)
            ''')
            
            conn.commit()
            print("✅ Tabelle Stabilometria inizializzate con successo")

    # ❌ RIMOSSA COMPLETAMENTE: init_dialogue_tables()

    def verifica_aggiornamenti_db(self):
        """Verifica e applica aggiornamenti evolutivi al database"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Crea tabella per tracciare le migrazioni
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS _migrations (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        nome_migrazione TEXT UNIQUE NOT NULL,
                        versione TEXT NOT NULL,
                        data_applicazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # ✅ MIGRAZIONE CRITICA: Verifica e correggi schema tabella analisi
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='analisi'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(analisi)")
                    columns_analisi = [column[1] for column in cursor.fetchall()]
                    
                    # Verifica se manca note_operatore
                    if 'note_operatore' not in columns_analisi:
                        print("🔄 Aggiungendo colonna note_operatore a tabella analisi...")
                        
                        try:
                            # Aggiungi semplicemente la colonna mancante
                            cursor.execute('ALTER TABLE analisi ADD COLUMN note_operatore TEXT')
                            print("✅ Colonna note_operatore aggiunta con successo!")
                            
                            # Registra la migrazione
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_note_operatore_analisi', '2.4')
                            ''')
                            
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna note_operatore: {e}")
                    
                    if 'clinical_source_json' not in columns_analisi:
                        try:
                            cursor.execute('ALTER TABLE analisi ADD COLUMN clinical_source_json TEXT')
                            print("✅ Colonna clinical_source_json aggiunta a tabella analisi")
                        except Exception as e:
                            print(f"❌ Errore aggiunta clinical_source_json su analisi: {e}")
                
                # ✅ MIGRAZIONE: Verifica e aggiungi data_scadenza a tabella followup
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='followup'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(followup)")
                    columns_followup = [column[1] for column in cursor.fetchall()]
                    
                    # Verifica se manca data_scadenza
                    if 'data_scadenza' not in columns_followup:
                        print("🔄 Aggiungendo colonna data_scadenza a tabella followup...")
                        
                        try:
                            # Aggiungi semplicemente la colonna mancante
                            cursor.execute('ALTER TABLE followup ADD COLUMN data_scadenza DATE')
                            print("✅ Colonna data_scadenza aggiunta con successo!")
                            
                            # Registra la migrazione
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_data_scadenza_followup', '2.5')
                            ''')
                            
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna data_scadenza: {e}")
                
                # ✅ MIGRAZIONE: Aggiungi nome, cognome e struttura a tabella utenti
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='utenti'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(utenti)")
                    columns_utenti = [column[1] for column in cursor.fetchall()]
                    
                    # Verifica e aggiungi nome
                    if 'nome' not in columns_utenti:
                        print("🔄 Aggiungendo colonna nome a tabella utenti...")
                        try:
                            cursor.execute('ALTER TABLE utenti ADD COLUMN nome TEXT')
                            print("✅ Colonna nome aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_nome_utenti', '2.6')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna nome: {e}")
                    
                    # Verifica e aggiungi cognome
                    if 'cognome' not in columns_utenti:
                        print("🔄 Aggiungendo colonna cognome a tabella utenti...")
                        try:
                            cursor.execute('ALTER TABLE utenti ADD COLUMN cognome TEXT')
                            print("✅ Colonna cognome aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_cognome_utenti', '2.6')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna cognome: {e}")
                    
                    # Verifica e aggiungi struttura
                    if 'struttura' not in columns_utenti:
                        print("🔄 Aggiungendo colonna struttura a tabella utenti...")
                        try:
                            cursor.execute('ALTER TABLE utenti ADD COLUMN struttura TEXT')
                            print("✅ Colonna struttura aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_struttura_utenti', '2.6')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna struttura: {e}")
                
                # MIGRAZIONE CRITICA: Aggiungi data_acquisizione a stabilometria_sessioni
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='stabilometria_sessioni'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(stabilometria_sessioni)")
                    columns = [column[1] for column in cursor.fetchall()]
                    
                    # ✅ VERIFICA SE MANCA DATA_ACQUISIZIONE
                    if 'data_acquisizione' not in columns:
                        print("🔄 Aggiungendo colonna data_acquisizione a stabilometria_sessioni...")
                        
                        # Aggiungi la colonna
                        cursor.execute('''
                            ALTER TABLE stabilometria_sessioni 
                            ADD COLUMN data_acquisizione DATE
                        ''')
                        
                        # Copia i valori da data_sessione a data_acquisizione per sessioni esistenti
                        cursor.execute('''
                            UPDATE stabilometria_sessioni 
                            SET data_acquisizione = data_sessione 
                            WHERE data_acquisizione IS NULL
                        ''')
                        
                        # Rendi la colonna NOT NULL dopo aver popolato i dati
                        cursor.execute('''
                            CREATE TABLE IF NOT EXISTS stabilometria_sessioni_new (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                paziente_id TEXT NOT NULL,
                                data_acquisizione DATE NOT NULL,
                                data_sessione DATE NOT NULL,
                                data_caricamento DATETIME DEFAULT CURRENT_TIMESTAMP,
                                tipo_analisi TEXT DEFAULT 'Stabilometria',
                                durata_esame_secondi INTEGER,
                                operatore TEXT,
                                note TEXT,
                                file_origine TEXT,
                                n_parametri INTEGER,
                                n_campioni INTEGER,
                                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                                FOREIGN KEY (paziente_id) REFERENCES pazienti (id),
                                UNIQUE(paziente_id, data_acquisizione, file_origine)
                            )
                        ''')
                        
                        # Copia i dati
                        cursor.execute('''
                            INSERT INTO stabilometria_sessioni_new 
                            (id, paziente_id, data_acquisizione, data_sessione, data_caricamento, 
                            tipo_analisi, durata_esame_secondi, operatore, note, file_origine,
                            n_parametri, n_campioni, created_at, updated_at)
                            SELECT id, paziente_id, data_acquisizione, data_sessione, data_caricamento,
                                tipo_analisi, durata_esame_secondi, operatore, note, file_origine,
                                n_parametri, n_campioni, created_at, updated_at
                            FROM stabilometria_sessioni
                        ''')
                        
                        # Sostituisci la tabella
                        cursor.execute('DROP TABLE stabilometria_sessioni')
                        cursor.execute('ALTER TABLE stabilometria_sessioni_new RENAME TO stabilometria_sessioni')
                        
                        # Ricrea gli indici
                        cursor.execute('''
                            CREATE INDEX IF NOT EXISTS idx_stabilometria_paziente_data 
                            ON stabilometria_sessioni(paziente_id, data_acquisizione)
                        ''')
                        
                        cursor.execute('''
                            INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                            VALUES ('aggiunta_data_acquisizione_stabilometria', '2.3')
                        ''')
                        print("✅ Aggiunta colonna data_acquisizione a stabilometria_sessioni")
                
                # Migrazione: risultato_completo_json per riproporre ultima analisi (radar, ecc.)
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='stabilometria_analisi'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(stabilometria_analisi)")
                    cols_analisi = [c[1] for c in cursor.fetchall()]
                    if 'risultato_completo_json' not in cols_analisi:
                        cursor.execute('ALTER TABLE stabilometria_analisi ADD COLUMN risultato_completo_json TEXT')
                        print("✅ Aggiunta colonna risultato_completo_json a stabilometria_analisi")
                
                # ✅ MIGRAZIONE: Corregge schema tabella colloqui
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='colloqui'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(colloqui)")
                    columns_info = cursor.fetchall()
                    
                    # Controlla se data_colloquio ha DEFAULT CURRENT_TIMESTAMP
                    data_colloquio_info = None
                    for col in columns_info:
                        if col[1] == 'data_colloquio':
                            data_colloquio_info = col
                            break
                    
                    if data_colloquio_info:
                        # Il quarto elemento nella tupla è il default value
                        if data_colloquio_info[4] is not None and 'CURRENT_TIMESTAMP' in str(data_colloquio_info[4]):
                            print("🔄 Modificando schema tabella colloqui per rimuovere DEFAULT...")
                            
                            try:
                                # Crea una nuova tabella temporanea senza DEFAULT
                                cursor.execute('''
                                    CREATE TABLE IF NOT EXISTS colloqui_temp (
                                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                                        paziente_id TEXT NOT NULL,
                                        data_colloquio TIMESTAMP,
                                        testo_colloquio TEXT NOT NULL,
                                        tipo_colloquio TEXT,
                                        durata_minuti INTEGER,
                                        note_operatore TEXT,
                                        FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                                    )
                                ''')
                                
                                # Copia i dati esistenti
                                cursor.execute('''
                                    INSERT INTO colloqui_temp 
                                    (id, paziente_id, data_colloquio, testo_colloquio, 
                                    tipo_colloquio, durata_minuti, note_operatore)
                                    SELECT id, paziente_id, data_colloquio, testo_colloquio,
                                        tipo_colloquio, durata_minuti, note_operatore
                                    FROM colloqui
                                ''')
                                
                                # Sostituisci la tabella
                                cursor.execute('DROP TABLE colloqui')
                                cursor.execute('ALTER TABLE colloqui_temp RENAME TO colloqui')
                                
                                # Ricrea eventuali indici
                                cursor.execute('''
                                    CREATE INDEX IF NOT EXISTS idx_colloqui_paziente 
                                    ON colloqui(paziente_id)
                                ''')
                                cursor.execute('''
                                    CREATE INDEX IF NOT EXISTS idx_colloqui_data 
                                    ON colloqui(data_colloquio)
                                ''')
                                
                                # Registra la migrazione
                                cursor.execute('''
                                    INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                    VALUES ('correzione_schema_colloqui', '2.6')
                                ''')
                                
                                print("✅ Schema tabella colloqui corretto con successo!")
                                
                            except Exception as e:
                                print(f"❌ Errore nella correzione dello schema: {e}")
                
                # ✅ MIGRAZIONE: Aggiungi colonne per sistema di validazione apprendimenti
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='_apprendimento_ai'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(_apprendimento_ai)")
                    columns_apprendimento = [column[1] for column in cursor.fetchall()]
                    
                    # Verifica e aggiungi id_validatore
                    if 'id_validatore' not in columns_apprendimento:
                        print("🔄 Aggiungendo colonna id_validatore a tabella _apprendimento_ai...")
                        try:
                            cursor.execute('ALTER TABLE _apprendimento_ai ADD COLUMN id_validatore INTEGER')
                            cursor.execute('CREATE INDEX IF NOT EXISTS idx_apprendimento_validatore ON _apprendimento_ai(id_validatore)')
                            print("✅ Colonna id_validatore aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_id_validatore_apprendimento', '2.7')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna id_validatore: {e}")
                    
                    # Verifica e aggiungi sottoruolo_validatore
                    if 'sottoruolo_validatore' not in columns_apprendimento:
                        print("🔄 Aggiungendo colonna sottoruolo_validatore a tabella _apprendimento_ai...")
                        try:
                            cursor.execute('ALTER TABLE _apprendimento_ai ADD COLUMN sottoruolo_validatore TEXT')
                            print("✅ Colonna sottoruolo_validatore aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_sottoruolo_validatore_apprendimento', '2.7')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna sottoruolo_validatore: {e}")
                    
                    # Verifica e aggiungi stato_approvazione
                    if 'stato_approvazione' not in columns_apprendimento:
                        print("🔄 Aggiungendo colonna stato_approvazione a tabella _apprendimento_ai...")
                        try:
                            cursor.execute('ALTER TABLE _apprendimento_ai ADD COLUMN stato_approvazione TEXT DEFAULT "Pending"')
                            # Aggiorna i record esistenti a 'Approved' per retrocompatibilità
                            cursor.execute('UPDATE _apprendimento_ai SET stato_approvazione = "Approved" WHERE stato_approvazione IS NULL')
                            cursor.execute('CREATE INDEX IF NOT EXISTS idx_apprendimento_stato ON _apprendimento_ai(stato_approvazione)')
                            print("✅ Colonna stato_approvazione aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_stato_approvazione_apprendimento', '2.7')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna stato_approvazione: {e}")
                    
                    # ✅ MIGRAZIONE: Aggiungi colonna contenuto_originale_non_scrubbed per privacy selettiva
                    if 'contenuto_originale_non_scrubbed' not in columns_apprendimento:
                        print("🔄 Aggiungendo colonna contenuto_originale_non_scrubbed a tabella _apprendimento_ai...")
                        try:
                            cursor.execute('ALTER TABLE _apprendimento_ai ADD COLUMN contenuto_originale_non_scrubbed TEXT')
                            # Copia contenuto esistente come contenuto_originale_non_scrubbed (per retrocompatibilità)
                            cursor.execute('UPDATE _apprendimento_ai SET contenuto_originale_non_scrubbed = contenuto WHERE contenuto_originale_non_scrubbed IS NULL')
                            print("✅ Colonna contenuto_originale_non_scrubbed aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_contenuto_originale_non_scrubbed', '2.8')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna contenuto_originale_non_scrubbed: {e}")
                
                # ✅ MIGRAZIONE 2.9: Tabelle per audit log e versioning apprendimenti
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='audit_log_apprendimenti'")
                if not cursor.fetchone():
                    print("🔄 Creando tabella audit_log_apprendimenti...")
                    cursor.execute('''
                        CREATE TABLE IF NOT EXISTS audit_log_apprendimenti (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            apprendimento_id INTEGER NOT NULL,
                            azione TEXT NOT NULL,  -- 'created', 'approved', 'rejected', 'modified', 'deleted'
                            utente_id INTEGER,
                            sottoruolo TEXT,
                            data_azione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            motivo TEXT,
                            dettagli TEXT,  -- JSON con dettagli dell'azione
                            FOREIGN KEY (apprendimento_id) REFERENCES _apprendimento_ai (id),
                            FOREIGN KEY (utente_id) REFERENCES utenti (id)
                        )
                    ''')
                    cursor.execute('''
                        CREATE INDEX IF NOT EXISTS idx_audit_apprendimento 
                        ON audit_log_apprendimenti(apprendimento_id, data_azione)
                    ''')
                    cursor.execute('''
                        INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                        VALUES ('creazione_audit_log_apprendimenti', '2.9')
                    ''')
                    print("✅ Tabella audit_log_apprendimenti creata!")
                
                # ✅ MIGRAZIONE 2.10: Tabella storico versioni apprendimenti
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='_apprendimento_ai_storico'")
                if not cursor.fetchone():
                    print("🔄 Creando tabella _apprendimento_ai_storico...")
                    cursor.execute('''
                        CREATE TABLE IF NOT EXISTS _apprendimento_ai_storico (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            apprendimento_id INTEGER NOT NULL,
                            versione INTEGER NOT NULL,
                            correzione TEXT,
                            contesto TEXT,
                            modificato_da INTEGER,
                            data_modifica TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            motivo_modifica TEXT,
                            FOREIGN KEY (apprendimento_id) REFERENCES _apprendimento_ai (id),
                            FOREIGN KEY (modificato_da) REFERENCES utenti (id)
                        )
                    ''')
                    cursor.execute('''
                        CREATE INDEX IF NOT EXISTS idx_storico_apprendimento 
                        ON _apprendimento_ai_storico(apprendimento_id, versione)
                    ''')
                    cursor.execute('''
                        INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                        VALUES ('creazione_storico_apprendimenti', '2.10')
                    ''')
                    print("✅ Tabella _apprendimento_ai_storico creata!")
                
                # ✅ MIGRAZIONE 2.11: Indici per performance ricerca apprendimenti
                cursor.execute("SELECT name FROM sqlite_master WHERE type='index' AND name='idx_apprendimento_tipo_stato'")
                if not cursor.fetchone():
                    print("🔄 Creando indici per performance ricerca apprendimenti...")
                    cursor.execute('''
                        CREATE INDEX IF NOT EXISTS idx_apprendimento_tipo_stato 
                        ON _apprendimento_ai(tipo_contenuto, stato_approvazione)
                    ''')
                    cursor.execute('''
                        CREATE INDEX IF NOT EXISTS idx_apprendimento_score 
                        ON _apprendimento_ai(utilizzi_positivi, utilizzi_negativi)
                    ''')
                    cursor.execute('''
                        CREATE INDEX IF NOT EXISTS idx_apprendimento_validatore 
                        ON _apprendimento_ai(sottoruolo_validatore)
                    ''')
                    cursor.execute('''
                        INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                        VALUES ('creazione_indici_apprendimenti', '2.11')
                    ''')
                    print("✅ Indici per apprendimenti creati!")
                
                # ✅ MIGRAZIONE 2.12: Colonna utilizzi_totali per tracking
                cursor.execute("PRAGMA table_info(_apprendimento_ai)")
                columns = [col[1] for col in cursor.fetchall()]
                if 'utilizzi_totali' not in columns:
                    print("🔄 Aggiungendo colonna utilizzi_totali...")
                    cursor.execute('ALTER TABLE _apprendimento_ai ADD COLUMN utilizzi_totali INTEGER DEFAULT 0')
                    cursor.execute('''
                        INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                        VALUES ('aggiunta_utilizzi_totali', '2.12')
                    ''')
                    print("✅ Colonna utilizzi_totali aggiunta!")
                
                # ✅ MIGRAZIONE FASE 1: Colonna ultimo_accesso per timeout inattività
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sessioni'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(sessioni)")
                    columns_sessioni = [col[1] for col in cursor.fetchall()]
                    if 'ultimo_accesso' not in columns_sessioni:
                        print("🔄 FASE 1: Aggiungendo colonna ultimo_accesso a tabella sessioni...")
                        try:
                            cursor.execute('ALTER TABLE sessioni ADD COLUMN ultimo_accesso TIMESTAMP')
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('fase1_aggiunta_ultimo_accesso_sessioni', '7.5.0')
                            ''')
                            print("✅ FASE 1: Colonna ultimo_accesso aggiunta con successo!")
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna ultimo_accesso: {e}")
                
                # ✅ MIGRAZIONE 2.11: Aggiungi colonna vlf_power a tabella hrv_data
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='hrv_data'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(hrv_data)")
                    columns_hrv = [column[1] for column in cursor.fetchall()]
                    
                    if 'vlf_power' not in columns_hrv:
                        print("🔄 Aggiungendo colonna vlf_power a tabella hrv_data...")
                        try:
                            cursor.execute('ALTER TABLE hrv_data ADD COLUMN vlf_power REAL')
                            print("✅ Colonna vlf_power aggiunta con successo!")
                            cursor.execute('''
                                INSERT OR IGNORE INTO _migrations (nome_migrazione, versione) 
                                VALUES ('aggiunta_vlf_power_hrv', '2.11')
                            ''')
                        except Exception as e:
                            print(f"❌ Errore nell'aggiunta della colonna vlf_power: {e}")
                
                conn.commit()
                
        except Exception as e:
            print(f"❌ Errore in verifica_aggiornamenti_db: {e}")
            # Non bloccare l'applicazione per errori di migrazione

    # ============================================================================
    # METODI HRV
    # ============================================================================

    def salva_rilevazione_hrv(self, **dati_hrv):
        """Salva una rilevazione HRV nel database"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO hrv_data (
                        paziente_id, data_rilevazione, tipo_analisi, fase_test,
                        sdnn, rmssd, pnn50, lf_power, hf_power, lf_hf_ratio,
                        lf_nu, hf_nu, mean_hr, stress_index, total_power, vlf_power,
                        durata_rilevazione, condizioni_rilevazione, note, operatore_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    dati_hrv['paziente_id'], dati_hrv['data_rilevazione'], 
                    dati_hrv['tipo_analisi'], dati_hrv['fase_test'],
                    dati_hrv.get('sdnn'), dati_hrv.get('rmssd'), 
                    dati_hrv.get('pnn50'), dati_hrv.get('lf_power'),
                    dati_hrv.get('hf_power'), dati_hrv.get('lf_hf_ratio'),
                    dati_hrv.get('lf_nu'), dati_hrv.get('hf_nu'),
                    dati_hrv.get('mean_hr'), dati_hrv.get('stress_index'),
                    dati_hrv.get('total_power'), dati_hrv.get('vlf_power'),
                    dati_hrv.get('durata_rilevazione'),
                    dati_hrv.get('condizioni_rilevazione'), dati_hrv.get('note'),
                    dati_hrv.get('operatore_id')
                ))
                
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nel salvataggio HRV: {e}")
            return False

    def esiste_rilevazione_hrv(self, paziente_id, data_rilevazione, condizioni_rilevazione=None):
        """
        Verifica se esiste già una rilevazione HRV per lo stesso paziente, data e condizioni.
        Usato per evitare di salvare duplicati (stesso file importato per errore o volontariamente).
        """
        try:
            data_str = str(data_rilevazione).strip()[:10] if data_rilevazione else None
            if not data_str or len(data_str) < 10:
                return False
            cond = (condizioni_rilevazione or '').strip() or None
            with self.get_connection() as conn:
                cursor = conn.cursor()
                if cond:
                    cursor.execute('''
                        SELECT 1 FROM hrv_data 
                        WHERE paziente_id = ? AND substr(trim(data_rilevazione), 1, 10) = ? 
                          AND trim(condizioni_rilevazione) = ?
                        LIMIT 1
                    ''', (paziente_id, data_str, cond))
                else:
                    cursor.execute('''
                        SELECT 1 FROM hrv_data 
                        WHERE paziente_id = ? AND substr(trim(data_rilevazione), 1, 10) = ? 
                          AND (condizioni_rilevazione IS NULL OR trim(condizioni_rilevazione) = '')
                        LIMIT 1
                    ''', (paziente_id, data_str))
                return cursor.fetchone() is not None
        except Exception as e:
            print(f"Errore in esiste_rilevazione_hrv: {e}")
            return False

    def get_hrv_paziente(self, paziente_id, limit=100):
        """Recupera i dati HRV di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM hrv_data 
                    WHERE paziente_id = ? 
                    ORDER BY data_rilevazione DESC, id DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            print(f"Errore nel recupero dati HRV: {e}")
            return []

    def elimina_rilevazione_hrv(self, hrv_id, paziente_id=None):
        """Elimina una singola rilevazione HRV per id. Se paziente_id è fornito, verifica appartenenza."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                if paziente_id:
                    cursor.execute('DELETE FROM hrv_data WHERE id = ? AND paziente_id = ?', (hrv_id, paziente_id))
                else:
                    cursor.execute('DELETE FROM hrv_data WHERE id = ?', (hrv_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Errore eliminazione rilevazione HRV: {e}")
            return False

    def get_hrv_per_fase(self, paziente_id, fase_test, limit=10):
        """Recupera i dati HRV per una specifica fase"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM hrv_data 
                    WHERE paziente_id = ? AND fase_test = ?
                    ORDER BY data_rilevazione DESC
                    LIMIT ?
                ''', (paziente_id, fase_test, limit))
                
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            print(f"Errore nel recupero dati HRV per fase: {e}")
            return []
    
    # 🚫 RIMOSSO: Metodo duplicato salva_colloquio
    # Usare ColloquioModel.salva_colloquio_semplificato() invece
    # Questo metodo è stato rimosso per risolvere la criticità #2: Duplicazione Logica
    def salva_sessione_hrv(self, paziente_id, protocollo_utilizzato, fasi_completate, 
                          dati_completi, interpretazione_ai=None, note_cliniche=None, 
                          operatore_id=None):
        """Salva una sessione HRV completa"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO hrv_sessioni (
                        paziente_id, protocollo_utilizzato, fasi_completate,
                        dati_completi, interpretazione_ai, note_cliniche, operatore_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id, protocollo_utilizzato, json.dumps(fasi_completate),
                    json.dumps(dati_completi), interpretazione_ai, note_cliniche, operatore_id
                ))
                
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            print(f"Errore nel salvataggio sessione HRV: {e}")
            return None

    def get_sessioni_hrv_paziente(self, paziente_id, limit=20):
        """Recupera le sessioni HRV di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM hrv_sessioni 
                    WHERE paziente_id = ? 
                    ORDER BY data_sessione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                sessioni = []
                for row in cursor.fetchall():
                    sessione = dict(row)
                    # Parsa i campi JSON
                    if sessione.get('fasi_completate'):
                        sessione['fasi_completate'] = json.loads(sessione['fasi_completate'])
                    if sessione.get('dati_completi'):
                        sessione['dati_completi'] = json.loads(sessione['dati_completi'])
                    sessioni.append(sessione)
                
                return sessioni
        except Exception as e:
            print(f"Errore nel recupero sessioni HRV: {e}")
            return []

    # METODI PER ALTRE TABELLE (esistenti)
    def get_paziente_by_id(self, paziente_id):
        """Recupera un paziente per ID"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM pazienti WHERE id = ?', (paziente_id,))
            result = cursor.fetchone()
            return dict(result) if result else None

    def get_colloqui_by_paziente(self, paziente_id):
        """Recupera i colloqui di un paziente"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM colloqui WHERE paziente_id = ? ORDER BY data_colloquio DESC', (paziente_id,))
            return [dict(row) for row in cursor.fetchall()]

    def get_analisi_by_paziente(self, paziente_id):
        """Recupera le analisi di un paziente"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM analisi WHERE paziente_id = ? ORDER BY data_analisi DESC', (paziente_id,))
            return [dict(row) for row in cursor.fetchall()]

    def get_followup_by_paziente(self, paziente_id):
        """Recupera i follow-up di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT * FROM followup 
                    WHERE paziente_id = ? 
                    ORDER BY data_creazione DESC, data_scadenza
                ''', (paziente_id,))
                
                followups = []
                for row in cursor.fetchall():
                    followup = dict(row)
                    followups.append(followup)
                
                return followups
        except Exception as e:
            print(f"Errore nel recupero followup: {e}")
            return []

    def get_tart_rilevazioni_paziente(self, paziente_id, limit=50):
        """Recupera le rilevazioni TART di un paziente"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM tart_rilevazioni WHERE paziente_id = ? ORDER BY data_rilevazione DESC LIMIT ?', (paziente_id, limit))
            return [dict(row) for row in cursor.fetchall()]

    # ============================================================================
    # METODI MYOTON
    # ============================================================================

    def salva_misurazioni_myoton(self, misurazioni):
        """Salva multiple misurazioni Myoton"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                saved_count = 0
                
                for misurazione in misurazioni:
                    cursor.execute('''
                        INSERT INTO myoton_measurements 
                        (paziente_id, data_rilevazione, muscolo, pattern_originale, frequency, stiffness, decrement, 
                         relaxation, creep, lato, posizione, stato, stiffness_index, elasticity_index, 
                         viscoelastic_ratio, tissue_health_score, operatore, note, file_origine)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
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
                    ))
                    
                    saved_count += 1
                
                conn.commit()
                return {'success': True, 'saved_count': saved_count}
        except Exception as e:
            print(f"Errore nel salvataggio misurazioni Myoton: {e}")
            return {'success': False, 'error': str(e)}

    def get_misurazioni_myoton_paziente(self, paziente_id, limit=100):
        """Recupera le misurazioni Myoton di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM myoton_measurements 
                    WHERE paziente_id = ? 
                    ORDER BY data_rilevazione DESC, created_at DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            print(f"Errore nel recupero misurazioni Myoton: {e}")
            return []

    def get_muscoli_myoton_paziente(self, paziente_id):
        """Recupera i muscoli unici per un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT DISTINCT muscolo FROM myoton_measurements 
                    WHERE paziente_id = ? 
                    ORDER BY muscolo
                ''', (paziente_id,))
                
                risultati = cursor.fetchall()
                return [r['muscolo'] for r in risultati] if risultati else []
        except Exception as e:
            print(f"Errore nel recupero muscoli Myoton: {e}")
            return []

    def get_ultima_misurazione_myoton(self, paziente_id, muscolo=None):
        """Recupera l'ultima misurazione per un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                if muscolo:
                    cursor.execute('''
                        SELECT * FROM myoton_measurements 
                        WHERE paziente_id = ? AND muscolo = ?
                        ORDER BY data_rilevazione DESC, created_at DESC
                        LIMIT 1
                    ''', (paziente_id, muscolo))
                else:
                    cursor.execute('''
                        SELECT * FROM myoton_measurements 
                        WHERE paziente_id = ?
                        ORDER BY data_rilevazione DESC, created_at DESC
                        LIMIT 1
                    ''', (paziente_id,))
                
                risultato = cursor.fetchone()
                return dict(risultato) if risultato else None
        except Exception as e:
            print(f"Errore nel recupero ultima misurazione Myoton: {e}")
            return None

    def get_statistiche_muscolo_myoton(self, paziente_id, muscolo):
        """Recupera statistiche per un muscolo specifico"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT 
                        COUNT(*) as conteggio,
                        AVG(frequency) as freq_media,
                        AVG(stiffness) as stiff_media,
                        AVG(decrement) as decrement_medio,
                        AVG(relaxation) as relaxation_medio,
                        AVG(creep) as creep_medio,
                        AVG(tissue_health_score) as health_medio,
                        MIN(data_rilevazione) as prima_misurazione,
                        MAX(data_rilevazione) as ultima_misurazione
                    FROM myoton_measurements 
                    WHERE paziente_id = ? AND muscolo = ?
                ''', (paziente_id, muscolo))
                
                risultato = cursor.fetchone()
                return dict(risultato) if risultato else None
        except Exception as e:
            print(f"Errore nel recupero statistiche Myoton: {e}")
            return None

    def salva_sessione_myoton(self, paziente_id, tipo_sessione, muscoli_analizzati, 
                              protocollo_utilizzato, dati_completi, analisi_comparativa=None, 
                              note_cliniche=None, operatore_id=None):
        """Salva una sessione Myoton completa"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO myoton_sessioni (
                        paziente_id, tipo_sessione, muscoli_analizzati, protocollo_utilizzato,
                        dati_completi, analisi_comparativa, note_cliniche, operatore_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id, tipo_sessione, json.dumps(muscoli_analizzati),
                    protocollo_utilizzato, json.dumps(dati_completi), 
                    json.dumps(analisi_comparativa) if analisi_comparativa else None,
                    note_cliniche, operatore_id
                ))
                
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            print(f"Errore nel salvataggio sessione Myoton: {e}")
            return None

    def get_sessioni_myoton_paziente(self, paziente_id, limit=20):
        """Recupera le sessioni Myoton di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM myoton_sessioni 
                    WHERE paziente_id = ? 
                    ORDER BY data_sessione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                sessioni = []
                for row in cursor.fetchall():
                    sessione = dict(row)
                    # Parsa i campi JSON
                    if sessione.get('muscoli_analizzati'):
                        sessione['muscoli_analizzati'] = json.loads(sessione['muscoli_analizzati'])
                    if sessione.get('dati_completi'):
                        sessione['dati_completi'] = json.loads(sessione['dati_completi'])
                    if sessione.get('analisi_comparativa'):
                        sessione['analisi_comparativa'] = json.loads(sessione['analisi_comparativa'])
                    sessioni.append(sessione)
                
                return sessioni
        except Exception as e:
            print(f"Errore nel recupero sessioni Myoton: {e}")
            return []

    def elimina_misurazioni_myoton_paziente(self, paziente_id):
        """Elimina tutte le misurazioni Myoton di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('DELETE FROM myoton_measurements WHERE paziente_id = ?', (paziente_id,))
                cursor.execute('DELETE FROM myoton_sessioni WHERE paziente_id = ?', (paziente_id,))
                
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'eliminazione misurazioni Myoton: {e}")
            return False

    # ============================================================================
    # METODI STABILOMETRIA
    # ============================================================================

    def salva_sessione_stabilometria(self, paziente_id, data_acquisizione, data_sessione=None,
                               operatore=None, file_origine=None, n_parametri=None, n_campioni=None, tipo_analisi=None):
        """Salva una sessione di stabilometria. tipo_analisi: condizione posturale (es. Romberg, Monopodalica, Tandem)."""
        try:
            if tipo_analisi is None or (isinstance(tipo_analisi, str) and not tipo_analisi.strip()):
                tipo_analisi = 'Stabilometria'
            
            # Se data_sessione non è fornita, usa data_acquisizione
            if data_sessione is None:
                data_sessione = data_acquisizione
            
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Verifica se il paziente esiste
                cursor.execute('SELECT id FROM pazienti WHERE id = ?', (paziente_id,))
                if not cursor.fetchone():
                    print(f"❌ ERRORE - Paziente {paziente_id} non trovato")
                    return None
                
                # PRIMA VERIFICA SE LA SESSIONE ESISTE GIA' (stesso file_origine e tipo)
                cursor.execute('''
                    SELECT id FROM stabilometria_sessioni 
                    WHERE paziente_id = ? AND data_acquisizione = ? AND file_origine = ?
                ''', (paziente_id, data_acquisizione, file_origine))
                
                sessione_esistente = cursor.fetchone()
                
                if sessione_esistente:
                    # Elimina la sessione esistente (stesso file/origine) prima di risalvare
                    sessione_id = sessione_esistente[0]
                    
                    cursor.execute('''
                        DELETE FROM stabilometria_raccomandazioni 
                        WHERE analisi_id IN (SELECT id FROM stabilometria_analisi WHERE sessione_id = ?)
                    ''', (sessione_id,))
                    
                    cursor.execute('DELETE FROM stabilometria_analisi WHERE sessione_id = ?', (sessione_id,))
                    cursor.execute('DELETE FROM stabilometria_parametri WHERE sessione_id = ?', (sessione_id,))
                    cursor.execute('DELETE FROM stabilometria_sessioni WHERE id = ?', (sessione_id,))
                
                cursor.execute('''
                    INSERT INTO stabilometria_sessioni 
                    (paziente_id, data_acquisizione, data_sessione, tipo_analisi, operatore, file_origine, n_parametri, n_campioni)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, data_acquisizione, data_sessione, tipo_analisi, operatore, file_origine, n_parametri, n_campioni))
                
                sessione_id = cursor.lastrowid
                conn.commit()
                
                return sessione_id
                
        except Exception as e:
            print(f"❌ ERRORE in salva_sessione_stabilometria: {str(e)}")
            import traceback
            print(f"🔍 Traceback: {traceback.format_exc()}")
            return None

    def salva_parametri_stabilometria(self, sessione_id, parametri):
        """Salva i parametri stabilometrici per una sessione"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                parametri_salvati = 0
                
                for parametro in parametri:
                    cursor.execute('''
                        INSERT OR REPLACE INTO stabilometria_parametri 
                        (sessione_id, parametro_nome, parametro_valore, parametro_unita, parametro_tipo)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (
                        sessione_id,
                        parametro['nome'],
                        parametro['valore'],
                        parametro.get('unita', ''),
                        parametro.get('tipo', 'base')
                    ))
                    parametri_salvati += 1
                
                conn.commit()
                return parametri_salvati
                
        except Exception as e:
            print(f"Errore nel salvataggio parametri stabilometria: {e}")
            return 0

    def salva_analisi_stabilometria(self, sessione_id, profilo_clinico, livello_stabilita, 
                                  bilanciamento, punteggio_stabilita, differenza_carico_percentuale,
                                  area_oscillazione_media=None, velocita_oscillazione_media=None, 
                                  lunghezza_gomitolo_media=None):
        """Salva i risultati dell'analisi stabilometrica"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT OR REPLACE INTO stabilometria_analisi 
                    (sessione_id, profilo_clinico, livello_stabilita, bilanciamento, 
                     punteggio_stabilita, differenza_carico_percentuale,
                     area_oscillazione_media, velocita_oscillazione_media, lunghezza_gomitolo_media)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    sessione_id, profilo_clinico, livello_stabilita, bilanciamento,
                    punteggio_stabilita, differenza_carico_percentuale,
                    area_oscillazione_media, velocita_oscillazione_media, lunghezza_gomitolo_media
                ))
                
                analisi_id = cursor.lastrowid
                conn.commit()
                return analisi_id
                
        except Exception as e:
            print(f"Errore nel salvataggio analisi stabilometria: {e}")
            return None

    def update_risultato_completo_analisi_stabilometria(self, sessione_id, risultato_json_str):
        """Aggiorna il campo risultato_completo_json per la sessione (per riproporre radar/risultati)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE stabilometria_analisi SET risultato_completo_json = ? WHERE sessione_id = ?
                ''', (risultato_json_str, sessione_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Errore update risultato_completo stabilometria: {e}")
            return False

    def get_ultima_analisi_completa_stabilometria(self, paziente_id):
        """Restituisce l'ultima analisi completa (con radar) per il paziente, da DB."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT a.risultato_completo_json
                    FROM stabilometria_analisi a
                    JOIN stabilometria_sessioni s ON s.id = a.sessione_id
                    WHERE s.paziente_id = ? AND a.risultato_completo_json IS NOT NULL AND a.risultato_completo_json != ''
                    ORDER BY s.data_sessione DESC LIMIT 1
                ''', (paziente_id,))
                row = cursor.fetchone()
                if row and row[0]:
                    import json
                    return json.loads(row[0])
                return None
        except Exception as e:
            print(f"Errore get_ultima_analisi_completa_stabilometria: {e}")
            return None
        
            
    def salva_raccomandazioni_stabilometria(self, analisi_id, raccomandazioni):
        """Salva le raccomandazioni cliniche per l'analisi stabilometrica"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                raccomandazioni_salvate = 0
                
                for raccomandazione in raccomandazioni:
                    cursor.execute('''
                        INSERT INTO stabilometria_raccomandazioni 
                        (analisi_id, tipo_raccomandazione, priorita, testo_raccomandazione)
                        VALUES (?, ?, ?, ?)
                    ''', (
                        analisi_id,
                        raccomandazione.get('tipo', 'generale'),
                        raccomandazione.get('priorita', 2),
                        raccomandazione['testo']
                    ))
                    raccomandazioni_salvate += 1
                
                conn.commit()
                return raccomandazioni_salvate
                
        except Exception as e:
            print(f"Errore nel salvataggio raccomandazioni stabilometria: {e}")
            return 0

    def get_sessioni_stabilometria_paziente(self, paziente_id, limit=10):
        """Recupera le sessioni di stabilometria di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT s.*, a.profilo_clinico, a.livello_stabilita, a.bilanciamento
                    FROM stabilometria_sessioni s
                    LEFT JOIN stabilometria_analisi a ON s.id = a.sessione_id
                    WHERE s.paziente_id = ?
                    ORDER BY s.data_sessione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                colonne = [desc[0] for desc in cursor.description]
                return [dict(zip(colonne, row)) for row in cursor.fetchall()]
                
        except Exception as e:
            print(f"Errore nel recupero sessioni stabilometria: {e}")
            return []

    def get_sessioni_stabilometria_complete(self, paziente_id, limit=20):
        """Recupera le sessioni di stabilometria con tutti i campi analisi (per storico/confronti)."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT s.id, s.paziente_id, s.data_acquisizione, s.data_sessione, s.data_caricamento,
                           s.tipo_analisi, s.operatore, s.file_origine, s.n_parametri, s.n_campioni,
                           a.profilo_clinico, a.livello_stabilita, a.bilanciamento,
                           a.punteggio_stabilita, a.differenza_carico_percentuale,
                           a.area_oscillazione_media, a.velocita_oscillazione_media, a.lunghezza_gomitolo_media
                    FROM stabilometria_sessioni s
                    LEFT JOIN stabilometria_analisi a ON s.id = a.sessione_id
                    WHERE s.paziente_id = ?
                    ORDER BY s.data_sessione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                colonne = [desc[0] for desc in cursor.description]
                rows = cursor.fetchall()
                out = []
                for row in rows:
                    d = dict(zip(colonne, row))
                    if d.get('profilo_clinico') is None:
                        d['profilo_clinico'] = 'Normale'
                    if d.get('tipo_analisi') is None or d.get('tipo_analisi') == '':
                        d['tipo_analisi'] = 'Stabilometria'
                    out.append(d)
                return out
        except Exception as e:
            print(f"Errore get_sessioni_stabilometria_complete: {e}")
            return []

    def get_sessioni_stabilometria_per_tipo(self, paziente_id, tipo_analisi, limit=20):
        """Recupera le sessioni di stabilometria filtrate per tipo analisi."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT s.id, s.paziente_id, s.data_acquisizione, s.data_sessione, s.data_caricamento,
                           s.tipo_analisi, s.operatore, s.file_origine, s.n_parametri, s.n_campioni,
                           a.profilo_clinico, a.livello_stabilita, a.bilanciamento,
                           a.punteggio_stabilita, a.differenza_carico_percentuale,
                           a.area_oscillazione_media, a.velocita_oscillazione_media, a.lunghezza_gomitolo_media
                    FROM stabilometria_sessioni s
                    LEFT JOIN stabilometria_analisi a ON s.id = a.sessione_id
                    WHERE s.paziente_id = ?
                      AND COALESCE(s.tipo_analisi, 'Stabilometria') = ?
                    ORDER BY s.data_sessione DESC
                    LIMIT ?
                ''', (paziente_id, tipo_analisi, limit))
                colonne = [desc[0] for desc in cursor.description]
                rows = cursor.fetchall()
                out = []
                for row in rows:
                    d = dict(zip(colonne, row))
                    if d.get('profilo_clinico') is None:
                        d['profilo_clinico'] = 'Normale'
                    if d.get('tipo_analisi') is None or d.get('tipo_analisi') == '':
                        d['tipo_analisi'] = 'Stabilometria'
                    out.append(d)
                return out
        except Exception as e:
            print(f"Errore get_sessioni_stabilometria_per_tipo: {e}")
            return []

    def get_tipi_analisi_stabilometria_paziente(self, paziente_id):
        """Restituisce i tipi di analisi distinti per il paziente."""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT DISTINCT COALESCE(tipo_analisi, 'Stabilometria') AS tipo
                    FROM stabilometria_sessioni
                    WHERE paziente_id = ?
                    ORDER BY tipo
                ''', (paziente_id,))
                rows = cursor.fetchall()
                return [r[0] for r in rows] if rows else ['Stabilometria']
        except Exception as e:
            print(f"Errore get_tipi_analisi_stabilometria_paziente: {e}")
            return ['Stabilometria']

    def get_parametri_sessione_stabilometria(self, sessione_id):
        """Recupera i parametri di una sessione di stabilometria"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT parametro_nome, parametro_valore, parametro_unita, parametro_tipo
                    FROM stabilometria_parametri
                    WHERE sessione_id = ?
                    ORDER BY parametro_tipo, parametro_nome
                ''', (sessione_id,))
                
                return [{
                    'nome': row[0],
                    'valore': row[1],
                    'unita': row[2],
                    'tipo': row[3]
                } for row in cursor.fetchall()]
                
        except Exception as e:
            print(f"Errore nel recupero parametri stabilometria: {e}")
            return []

    def get_analisi_completa_stabilometria(self, sessione_id):
        """Recupera l'analisi completa di una sessione di stabilometria"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Recupera analisi base
                cursor.execute('''
                    SELECT * FROM stabilometria_analisi 
                    WHERE sessione_id = ?
                ''', (sessione_id,))
                
                analisi_row = cursor.fetchone()
                if not analisi_row:
                    return None
                
                colonne = [desc[0] for desc in cursor.description]
                analisi = dict(zip(colonne, analisi_row))
                
                # Recupera raccomandazioni
                cursor.execute('''
                    SELECT testo_raccomandazione, tipo_raccomandazione, priorita
                    FROM stabilometria_raccomandazioni
                    WHERE analisi_id = ?
                    ORDER BY priorita
                ''', (analisi['id'],))
                
                analisi['raccomandazioni'] = [
                    {'testo': row[0], 'tipo': row[1], 'priorita': row[2]}
                    for row in cursor.fetchall()
                ]
                
                return analisi
                
        except Exception as e:
            print(f"Errore nel recupero analisi stabilometria: {e}")
            return None

    def elimina_sessione_stabilometria_paziente(self, paziente_id):
        """Elimina tutte le sessioni stabilometria di un paziente"""
        try:
            with self.get_connection() as conn:
                cursor = conn.cursor()
                
                # Elimina in ordine per integrità referenziale
                cursor.execute('''
                    DELETE FROM stabilometria_raccomandazioni 
                    WHERE analisi_id IN (
                        SELECT id FROM stabilometria_analisi 
                        WHERE sessione_id IN (SELECT id FROM stabilometria_sessioni WHERE paziente_id = ?)
                    )
                ''', (paziente_id,))
                
                cursor.execute('''
                    DELETE FROM stabilometria_analisi 
                    WHERE sessione_id IN (SELECT id FROM stabilometria_sessioni WHERE paziente_id = ?)
                ''', (paziente_id,))
                
                cursor.execute('''
                    DELETE FROM stabilometria_parametri 
                    WHERE sessione_id IN (SELECT id FROM stabilometria_sessioni WHERE paziente_id = ?)
                ''', (paziente_id,))
                
                cursor.execute('DELETE FROM stabilometria_sessioni WHERE paziente_id = ?', (paziente_id,))
                
                conn.commit()
                return True
                
        except Exception as e:
            print(f"Errore eliminazione sessioni stabilometria: {e}")
            return False
