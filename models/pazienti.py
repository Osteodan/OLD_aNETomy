from core.utils import GeneratoreCodiciPaziente, get_local_ip
from core.validators import InputValidator
from datetime import datetime, timedelta
from core.config import Config
import sqlite3
import secrets
import qrcode
import io
import base64
import streamlit as st  # Per cache
from core.anagrafica_access_codici import is_tipo_consulente_clinico
from core.logger import get_logger
from core.segreteria_terapista import (
    id_supervisore_terapista_per_segretaria_conn,
    terapista_referente_id_effettivo_per_creatore_conn,
)


def _stesso_user_id_db(a, b) -> bool:
    """Confronto stabile tra ID utente da DB/session (int, str, float legittimi)."""
    if a is None or b is None:
        return False
    sa, sb = str(a).strip(), str(b).strip()
    if sa == sb:
        return True
    try:
        return int(float(sa)) == int(float(sb))
    except (ValueError, TypeError, OverflowError):
        return False


class PazienteModel:
    def __init__(self, db_manager):
        self.db = db_manager
        self.codice_generator = GeneratoreCodiciPaziente()
        self.logger = get_logger('anetomy.pazienti')
        self._init_pazienti_table()
        self._init_pazienti_operatori_autorizzati_table()
        self._init_portal_tokens_table()
        self._init_portal_pin_table()
        self._init_portal_config_table()
        self._init_portale_bacheca_table()
        self._init_portale_questionari_tables()
        self._init_appuntamenti_table()

    def _ensure_consensi_pazienti_per_ai(
        self,
        codice_paziente: str,
        consenso_informato: bool,
        user_fase_progetto: str,
    ) -> None:
        """
        La verifica pre-AI (`ConsentManager.verifica_consenso_ai`) legge `consensi_pazienti`.
        Se l'operatore conferma solo il flag su `pazienti`, senza riga in `consensi_pazienti`
        l'analisi AI resta bloccata: allineiamo il record quando in Fase 2 c'è consenso.
        """
        if not consenso_informato or (user_fase_progetto or "").strip() != "Fase 2":
            return
        try:
            from core.privacy_anonymizer import ConsentManager

            cm = ConsentManager(self.db)
            if not cm.verifica_consenso_ai(codice_paziente, Config.VERSIONE_INFORMATIVA_PRIVACY):
                cm.registra_consenso(
                    codice_paziente,
                    "dati_sanitari",
                    Config.VERSIONE_INFORMATIVA_PRIVACY,
                )
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="ensure_consensi_pazienti_per_ai",
                paziente_id=codice_paziente,
                context={"fase": user_fase_progetto},
            )
    
    def _init_portal_tokens_table(self):
        """Tabella token per accesso portale paziente (validità 18 mesi, studio Fase 2)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portal_paziente_token (
                    codice_paziente TEXT PRIMARY KEY,
                    token TEXT UNIQUE NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_scadenza TIMESTAMP NOT NULL
                )
            ''')
            conn.commit()
    
    def _init_portal_pin_table(self):
        """Tabella PIN portale paziente: hash del PIN scelto dal paziente al primo accesso."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portal_paziente_pin (
                    codice_paziente TEXT PRIMARY KEY,
                    pin_hash TEXT NOT NULL,
                    data_impostazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.commit()
    
    def _init_portal_config_table(self):
        """Configurazione funzioni portale: quali sono attive (fase ricerca: solo bacheca; resto su richiesta a pagamento)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    bacheca_attiva INTEGER DEFAULT 1,
                    prenotazioni_attiva INTEGER DEFAULT 0,
                    documenti_attiva INTEGER DEFAULT 0,
                    cartella_attiva INTEGER DEFAULT 0,
                    data_aggiornamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            cursor.execute('SELECT COUNT(*) FROM portale_config WHERE id = 1')
            if cursor.fetchone()[0] == 0:
                cursor.execute('''
                    INSERT INTO portale_config (id, bacheca_attiva, prenotazioni_attiva, documenti_attiva, cartella_attiva)
                    VALUES (1, 1, 0, 0, 0)
                ''')
            conn.commit()
    
    def _init_portale_bacheca_table(self):
        """Messaggi/avvisi bacheca per il paziente (lettura in portale)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_bacheca (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    titolo TEXT NOT NULL,
                    testo TEXT NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    creato_da INTEGER,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti(id)
                )
            ''')
            conn.commit()

    def _init_appuntamenti_table(self):
        """Agenda studio: appuntamenti condivisi Smart + Portale (sola lettura paziente)."""
        try:
            from services.appuntamenti_store import ensure_appuntamenti_table

            ensure_appuntamenti_table(self.db.db_path)
        except Exception:
            pass

    def _init_portale_questionari_tables(self):
        """Tabelle per questionari in bacheca: template, domande, assegnazioni, risposte."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_questionari (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    titolo TEXT NOT NULL,
                    descrizione TEXT,
                    creato_da INTEGER,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    attivo INTEGER DEFAULT 1
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_questionari_domande (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    questionario_id INTEGER NOT NULL,
                    ordine INTEGER NOT NULL DEFAULT 1,
                    testo_domanda TEXT NOT NULL,
                    tipo_risposta TEXT NOT NULL,
                    opzioni TEXT,
                    FOREIGN KEY (questionario_id) REFERENCES portale_questionari(id)
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_questionari_assegnati (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    questionario_id INTEGER NOT NULL,
                    codice_paziente TEXT NOT NULL,
                    assegnato_da INTEGER,
                    data_assegnazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    scadenza DATE,
                    stato TEXT NOT NULL DEFAULT 'da_compilare',
                    data_compilazione TIMESTAMP,
                    FOREIGN KEY (questionario_id) REFERENCES portale_questionari(id)
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_questionari_risposte (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assegnazione_id INTEGER NOT NULL,
                    domanda_id INTEGER NOT NULL,
                    valore TEXT NOT NULL,
                    data_invio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (assegnazione_id) REFERENCES portale_questionari_assegnati(id),
                    FOREIGN KEY (domanda_id) REFERENCES portale_questionari_domande(id)
                )
            ''')
            conn.commit()
    
    def _init_pazienti_table(self):
        """Inizializza tabella pazienti - VERSIONE ALLINEATA AL DB REALE"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # 🆕 CREA TABELLA CON TUTTI I CAMPI DEL DB REALE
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
                    data_primo_incontro TEXT,
                    stato_trattamento TEXT DEFAULT 'attivo',
                    terapista_referente_id TEXT,
                    data_ultimo_incontro TEXT,
                    numero_incontri TEXT,
                    note_sistema TEXT,
                    data_eliminazione TEXT,
                    eliminato_da TEXT,
                    motivo_eliminazione TEXT,
                    data_scadenza TEXT
                )
            ''')
            
            # ✅ VERIFICA E AGGIUNGI EVENTUALI CAMPI MANCANTI
            cursor.execute("PRAGMA table_info(pazienti)")
            colonne_esistenti = [col[1] for col in cursor.fetchall()]
            
            # Aggiungi colonne mancanti con tipi corretti
            colonne_da_aggiungere = {
                'data_primo_incontro': 'TEXT',
                'stato_trattamento': 'TEXT DEFAULT "attivo"',
                'terapista_referente_id': 'TEXT',
                'data_ultimo_incontro': 'TEXT',
                'numero_incontri': 'TEXT',
                'note_sistema': 'TEXT',
                'data_eliminazione': 'TEXT',
                'eliminato_da': 'TEXT',
                'motivo_eliminazione': 'TEXT',
                'data_scadenza': 'TEXT',
                'consenso_informato': 'BOOLEAN DEFAULT 0',
                'data_consenso': 'TIMESTAMP',
                'fase_progetto': 'TEXT DEFAULT "Fase 1"',
                'dati_sintetici': 'BOOLEAN DEFAULT 0',
                # Quadro anagrafico stabile (anamnesi persistente operatore-approvata):
                # comorbidità, interventi passati, terapie croniche di base. Iniettato nel prompt
                # SOAP come "fatti stabili" da integrare in subjective.storia_clinica.
                'anamnesi_persistente': 'TEXT',
                # Repository automatico fatti anamnestici (Core Anamnesis) — JSON, vedi core/anamnesi_master_core.py
                'core_anamnesi_json': 'TEXT',
            }
            
            for campo, tipo in colonne_da_aggiungere.items():
                if campo not in colonne_esistenti:
                    try:
                        cursor.execute(f'ALTER TABLE pazienti ADD COLUMN {campo} {tipo}')
                        self.logger.log_info(
                            message=f"Campo {campo} aggiunto alla tabella pazienti",
                            details={'campo': campo, 'tipo': tipo}
                        )
                    except Exception as e:
                        self.logger.log_error(
                            error=e,
                            action='add_table_column',
                            context={'campo': campo, 'tipo': tipo}
                        )
            
            conn.commit()
            self.logger.log_info("Tabella pazienti allineata con database reale")
    
    def crea_nuovo_paziente(self, dati_paziente, user_id=None):
        """
        METODO COMPATIBILE - Crea paziente con dati anonimi
        ✅ AGGIORNATO: Aggiunta validazione input
        """
        try:
            # ✅ VALIDAZIONE INPUT
            errori = InputValidator.validate_paziente_data(dati_paziente)
            if errori:
                # ✅ LOG STRUTTURATO: Validazione fallita
                self.logger.log_warning(
                    message="Validazione dati paziente fallita",
                    action='create_paziente',
                    user_id=user_id,
                    details={'errori': errori, 'dati_ricevuti': {k: v for k, v in dati_paziente.items() if k != 'note'}}
                )
                return None
            
            codice_paziente = self.codice_generator.genera_codice_semplice()
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                terapista_ref = (
                    terapista_referente_id_effettivo_per_creatore_conn(conn, user_id)
                    if user_id is not None
                    else None
                )
                terapista_db = str(terapista_ref) if terapista_ref is not None else None

                # Estrai nuovi campi (con default)
                fase_progetto = dati_paziente.get('fase_progetto', 'Fase 1')
                dati_sintetici = 1 if dati_paziente.get('dati_sintetici', False) else 0
                consenso_informato = 1 if dati_paziente.get('consenso_informato', False) else 0
                
                cursor.execute('''
                    INSERT INTO pazienti 
                    (id, data_visita, eta, sesso, peso, altezza, note, creato_da, 
                     data_primo_incontro, stato_trattamento, terapista_referente_id, numero_incontri,
                     fase_progetto, dati_sintetici, consenso_informato)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    codice_paziente,
                    dati_paziente.get('data_visita'),
                    dati_paziente.get('eta'),
                    dati_paziente.get('sesso'),
                    dati_paziente.get('peso'),
                    dati_paziente.get('altezza'),
                    dati_paziente.get('note'),
                    user_id,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'attivo',
                    terapista_db,
                    '0',
                    fase_progetto,
                    dati_sintetici,
                    consenso_informato
                ))
                
                conn.commit()

            fase_progetto = dati_paziente.get('fase_progetto', 'Fase 1')
            self._ensure_consensi_pazienti_per_ai(
                codice_paziente,
                bool(consenso_informato),
                fase_progetto,
            )
            
            # ✅ LOG STRUTTURATO: Paziente creato con successo
            self.logger.log_action(
                message=f"Paziente creato con successo: {codice_paziente}",
                action='create_paziente',
                user_id=user_id,
                paziente_id=codice_paziente,
                details={
                    'eta': dati_paziente.get('eta'),
                    'sesso': dati_paziente.get('sesso'),
                    'stato': 'attivo'
                }
            )
            
            return codice_paziente
            
        except Exception as e:
            # ✅ LOG STRUTTURATO: Errore creazione paziente
            self.logger.log_error(
                error=e,
                action='create_paziente',
                user_id=user_id,
                context={'dati_paziente': {k: v for k, v in dati_paziente.items() if k != 'note'}}
            )
            return None

    def modifica_paziente(self, paziente_id, dati_aggiornati):
        """Aggiorna i dati di un paziente esistente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Costruisci dinamicamente la query UPDATE
                set_parts = []
                params = []
                
                # Campi validi per l'aggiornamento
                campi_validi = [
                    'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                    'note', 'stato_trattamento', 'terapista_referente_id',
                    'data_ultimo_incontro', 'numero_incontri', 'note_sistema',
                    'anamnesi_persistente'
                ]
                
                for campo, valore in dati_aggiornati.items():
                    if campo in campi_validi and valore is not None:
                        # Gestione speciale per date
                        if campo in ['data_visita', 'data_ultimo_incontro'] and isinstance(valore, datetime):
                            valore = valore.strftime('%Y-%m-%d %H:%M:%S')
                        
                        set_parts.append(f"{campo} = ?")
                        params.append(valore)
                
                if not set_parts:
                    return False  # Nessun campo valido da aggiornare
                
                # Aggiungi l'ID paziente ai parametri
                params.append(paziente_id)
                
                # Esegui l'UPDATE
                query = f"UPDATE pazienti SET {', '.join(set_parts)} WHERE id = ?"
                cursor.execute(query, params)
                conn.commit()
                
                aggiornato = cursor.rowcount > 0
                if aggiornato:
                    try:
                        self.invalida_cache_paziente_byid(paziente_id)
                    except Exception:
                        pass
                return aggiornato
                
        except Exception as e:
            # ✅ LOG STRUTTURATO: Errore aggiornamento paziente
            self.logger.log_error(
                error=e,
                action='update_paziente',
                paziente_id=paziente_id,
                context={'dati_aggiornati': {k: v for k, v in dati_aggiornati.items() if k != 'note'}}
            )
            return False
    
    def aggiorna_dati_clinici_per_codice(
        self,
        codice_paziente: str,
        data_visita,
        eta=None,
        sesso=None,
        peso=None,
        altezza=None,
        note=None,
        *,
        user_id=None,
        user_role=None,
        tipo_supervisore=None,
        user_fase_progetto: str = "Fase 1",
        consenso_informato: bool = False,
        dati_sintetici: bool = None,
    ):
        """
        Aggiorna solo campi clinici (no anagrafica) per un codice P- già presente in App Clinica
        (tipicamente creato da App Anagrafica / bridge).

        In Fase 2: ``dati_sintetici=True`` = esercitazione (niente consenso);
        ``False`` = partecipante reale (consenso obbligatorio).
        In Fase 1 i dati sono sempre trattati come sintetici.
        """
        try:
            codice_paziente = (codice_paziente or "").strip().upper()
            if not InputValidator.validate_paziente_id(codice_paziente):
                return False, "Codice paziente non valido (formato atteso: P-XXXXXX)."

            fase = (user_fase_progetto or "Fase 1").strip()
            if fase == "Fase 1":
                is_sintetico = True
            elif dati_sintetici is None:
                is_sintetico = False  # Fase 2: default reale se non specificato
            else:
                is_sintetico = bool(dati_sintetici)

            if fase == "Fase 2" and not is_sintetico and not consenso_informato:
                return False, (
                    "Per un **partecipante reale** in Fase 2 è obbligatorio "
                    "confermare il consenso informato (oppure seleziona dati inventati / esercitazione)."
                )

            paziente = self.get_paziente_by_id(codice_paziente)
            if not paziente:
                return (
                    False,
                    "Codice non trovato in App Clinica. Salva prima il paziente in App Anagrafica "
                    "(o attendi la sincronizzazione), poi riprova.",
                )

            if user_id is not None and not self.verifica_accesso_paziente(
                codice_paziente, user_id, user_role, tipo_supervisore
            ):
                return False, "Non hai permesso di aggiornare i dati clinici per questo codice."

            dati_val = {
                "data_visita": data_visita,
                "eta": eta,
                "sesso": sesso if sesso else None,
                "peso": peso,
                "altezza": altezza,
                "note": note,
            }
            errori = InputValidator.validate_paziente_data(dati_val)
            if errori:
                return False, "; ".join(errori)

            if hasattr(data_visita, "isoformat"):
                data_visita_db = data_visita.isoformat()
            else:
                data_visita_db = str(data_visita) if data_visita else None

            ds_flag = 1 if is_sintetico else 0
            cons_flag = 0 if is_sintetico else (1 if consenso_informato else 0)
            data_consenso = (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S") if cons_flag else None
            )
            fase_db = fase if fase in ("Fase 1", "Fase 2") else "Fase 1"

            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE pazienti SET
                        data_visita = ?,
                        eta = ?,
                        sesso = ?,
                        peso = ?,
                        altezza = ?,
                        note = ?,
                        consenso_informato = ?,
                        data_consenso = COALESCE(?, data_consenso),
                        dati_sintetici = ?,
                        fase_progetto = ?
                    WHERE id = ?
                    """,
                    (
                        data_visita_db,
                        eta,
                        dati_val["sesso"],
                        peso,
                        altezza,
                        note,
                        cons_flag,
                        data_consenso if cons_flag else None,
                        ds_flag,
                        fase_db,
                        codice_paziente,
                    ),
                )
                conn.commit()
                if cursor.rowcount < 1:
                    return False, "Nessun aggiornamento eseguito."

            self._ensure_consensi_pazienti_per_ai(
                codice_paziente,
                bool(cons_flag),
                fase_db,
            )

            self.logger.log_action(
                message=f"Dati clinici aggiornati per {codice_paziente}",
                action="update_dati_clinici",
                user_id=user_id,
                paziente_id=codice_paziente,
                details={"fase": user_fase_progetto, "dati_sintetici": bool(ds_flag)},
            )
            # Bust cache get_paziente_by_id (v2/v3): altrimenti la dashboard rilegge lo stub
            # e reindirizza di nuovo a «Salva dati clinici».
            try:
                self.invalida_cache_paziente_byid(codice_paziente)
            except Exception:
                pass
            for _prefix in ("paziente_", "paziente_byid_v2_", "paziente_byid_v3_"):
                _ck = f"{_prefix}{codice_paziente}"
                for k in (_ck, f"{_ck}_time"):
                    if k in st.session_state:
                        del st.session_state[k]
            return True, codice_paziente

        except Exception as e:
            self.logger.log_error(
                error=e,
                action="update_dati_clinici",
                user_id=user_id,
                paziente_id=codice_paziente,
            )
            return False, f"Errore durante il salvataggio: {e}"

    def crea_nuovo_paziente_anonimo(self, terapista_referente_id=None):
        """Crea un nuovo paziente completamente anonimo - SOLO CODICE"""
        try:
            codice_paziente = self.codice_generator.genera_codice_semplice()
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                eff_ref = None
                if terapista_referente_id is not None:
                    eff_ref = terapista_referente_id_effettivo_per_creatore_conn(
                        conn, terapista_referente_id
                    )
                terapista_db = str(eff_ref) if eff_ref is not None else None

                cursor.execute('''
                    INSERT INTO pazienti 
                    (id, data_primo_incontro, stato_trattamento, terapista_referente_id, numero_incontri)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    codice_paziente,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'attivo',
                    terapista_db,
                    '0'
                ))
                
                conn.commit()
            
            # Genera QR Code automaticamente
            qr_code_data = self.genera_qr_code(codice_paziente)
            
            return {
                'successo': True,
                'codice_paziente': codice_paziente,
                'qr_code': qr_code_data,
                'messaggio': 'Paziente creato anonimamente. Usa il QR Code per le visite successive.'
            }
            
        except Exception as e:
            self.logger.error(f"Errore nella creazione del paziente anonimo: {e}")
            return {'successo': False, 'errore': str(e)}
    
    def genera_qr_code(self, codice_paziente):
        """Genera un QR Code per il paziente"""
        try:
            # Crea QR Code
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=4,
            )
            qr.add_data(codice_paziente)
            qr.make(fit=True)
            
            img = qr.make_image(fill_color="black", back_color="white")
            
            # Converti in base64 per visualizzazione web
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            buffer.seek(0)
            
            img_str = base64.b64encode(buffer.getvalue()).decode()
            return f"data:image/png;base64,{img_str}"
            
        except Exception as e:
            # ✅ LOG STRUTTURATO: Errore generazione QR Code
            self.logger.log_error(
                error=e,
                action='generate_qr_code',
                paziente_id=codice_paziente
            )
            return None
    
    # Durata token portale: 18 mesi (studio Fase 2)
    DURATA_TOKEN_PORTALE_GIORNI = 18 * 30  # 540 giorni
    
    def genera_o_recupera_token_portale(self, codice_paziente, base_url=None):
        """
        Genera o recupera il token per il portale paziente (validità 18 mesi).
        Restituisce token, URL completo e data scadenza.
        L'URL punta sempre all'App ANAGRAFICA (portale paziente). Se config è localhost,
        usa l'IP di rete mantenendo la porta configurata per l'Anagrafica (es. 8502).
        """
        def _build_url(tok, url_base):
            from urllib.parse import urlparse
            base = (url_base or Config.ANAGRAFICA_APP_URL or '').strip().rstrip('/')
            if not base:
                return ""
            if 'localhost' in base or '127.0.0.1' in base:
                p = urlparse(base)
                port = p.port if p.port is not None else 8502
                base = f"{p.scheme or 'http'}://{get_local_ip()}:{port}"
            return f"{base}?portale=1&token={tok}"

        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT token, data_scadenza FROM portal_paziente_token WHERE codice_paziente = ?',
                    (codice_paziente,)
                )
                row = cursor.fetchone()
                now = datetime.now()
                if row:
                    token, data_scadenza_str = row
                    try:
                        scadenza = datetime.fromisoformat(str(data_scadenza_str).strip())
                    except ValueError:
                        try:
                            scadenza = datetime.strptime(str(data_scadenza_str)[:19], '%Y-%m-%d %H:%M:%S')
                        except Exception:
                            scadenza = now
                    if scadenza > now:
                        url = _build_url(token, base_url)
                        return {
                            'token': token,
                            'url': url,
                            'data_scadenza': data_scadenza_str,
                        }
                token = secrets.token_urlsafe(32)
                scadenza = now + timedelta(days=self.DURATA_TOKEN_PORTALE_GIORNI)
                data_scadenza_str = scadenza.strftime('%Y-%m-%d %H:%M:%S')
                cursor.execute('''
                    INSERT OR REPLACE INTO portal_paziente_token (codice_paziente, token, data_creazione, data_scadenza)
                    VALUES (?, ?, ?, ?)
                ''', (codice_paziente, token, now.strftime('%Y-%m-%d %H:%M:%S'), data_scadenza_str))
                conn.commit()
                url = _build_url(token, base_url)
                return {'token': token, 'url': url, 'data_scadenza': data_scadenza_str}
        except Exception as e:
            self.logger.log_error(error=e, action='genera_o_recupera_token_portale', paziente_id=codice_paziente)
            return None
    
    def genera_qr_code_portale(self, codice_paziente, base_url=None):
        """Genera QR Code che codifica l'URL del portale paziente (con token). base_url per accesso da cellulare."""
        info = self.genera_o_recupera_token_portale(codice_paziente, base_url=base_url)
        if not info or not info.get('url'):
            return None
        try:
            qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
            qr.add_data(info['url'])
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            buffer.seek(0)
            img_str = base64.b64encode(buffer.getvalue()).decode()
            return f"data:image/png;base64,{img_str}"
        except Exception as e:
            self.logger.log_error(error=e, action='genera_qr_code_portale', paziente_id=codice_paziente)
            return None
    
    def resetta_pin_portale(self, codice_paziente: str) -> bool:
        """
        Rimuove il PIN del portale per il paziente (es. "Ho dimenticato il PIN").
        Al prossimo accesso il paziente dovrà impostare un nuovo PIN.
        """
        if not codice_paziente or not codice_paziente.strip():
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM portal_paziente_pin WHERE codice_paziente = ?', (codice_paziente.strip(),))
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action='resetta_pin_portale', paziente_id=codice_paziente)
            return False
    
    def aggiungi_messaggio_bacheca(self, codice_paziente: str, titolo: str, testo: str, creato_da: int = None) -> bool:
        """Aggiunge un messaggio in bacheca per il paziente (visibile nel portale)."""
        if not codice_paziente or not titolo or not titolo.strip():
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO portale_bacheca (codice_paziente, titolo, testo, creato_da)
                    VALUES (?, ?, ?, ?)
                ''', (codice_paziente.strip(), (titolo or '').strip()[:500], (testo or '')[:10000], creato_da))
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action='aggiungi_messaggio_bacheca', paziente_id=codice_paziente)
            return False
    
    def get_messaggi_bacheca_paziente(self, codice_paziente: str):
        """Elenco messaggi bacheca per un paziente (per dashboard operatore)."""
        if not codice_paziente or not codice_paziente.strip():
            return []
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT id, titolo, testo, data_creazione, creato_da
                    FROM portale_bacheca
                    WHERE codice_paziente = ?
                    ORDER BY data_creazione DESC
                ''', (codice_paziente.strip(),))
                rows = cursor.fetchall()
                return [{'id': r[0], 'titolo': r[1], 'testo': r[2], 'data_creazione': r[3], 'creato_da': r[4]} for r in rows]
        except Exception as e:
            self.logger.log_error(error=e, action='get_messaggi_bacheca_paziente', paziente_id=codice_paziente)
            return []
    
    def get_paziente_by_id(self, paziente_id):
        """Recupera un paziente per ID - VERSIONE SICURA E STABILE"""
        try:
            from core.anagrafica_access_codici import norm_codice_paziente

            paziente_id_lookup = norm_codice_paziente(paziente_id)
        except Exception:
            paziente_id_lookup = str(paziente_id or "").strip()

        # Cache manuale nel session_state per evitare problemi con @st.cache_data su metodi di istanza.
        # Suffisso v3: bust cache dopo aggiunta colonna anamnesi_persistente (serve al prompt SOAP).
        cache_key = f'paziente_byid_v3_{paziente_id_lookup}'
        cache_time_key = f'{cache_key}_time'
        import time
        
        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            if time.time() - cache_time < 120:  # Cache 2 minuti
                return st.session_state[cache_key]
        
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ CORREZIONE: query esplicita con solo colonne necessarie
                cursor.execute('''
                    SELECT 
                        id, data_visita, eta, sesso, peso, altezza, 
                        data_registrazione, note, creato_da, data_primo_incontro,
                        stato_trattamento, terapista_referente_id, data_ultimo_incontro,
                        numero_incontri, note_sistema, fase_progetto, dati_sintetici,
                        consenso_informato, anamnesi_persistente
                    FROM pazienti 
                    WHERE id = ? AND data_eliminazione IS NULL
                ''', (paziente_id_lookup,))
                
                row = cursor.fetchone()
                if row:
                    columns = [
                        'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                        'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                        'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                        'numero_incontri', 'note_sistema', 'fase_progetto', 'dati_sintetici',
                        'consenso_informato', 'anamnesi_persistente',
                    ]
                    result = dict(zip(columns, row))
                    # Salva in cache
                    st.session_state[cache_key] = result
                    st.session_state[cache_time_key] = time.time()
                    return result
                return None
                
        except Exception as e:
            self.logger.error(f"Errore recupero paziente {paziente_id_lookup}: {e}")
            return None

    def invalida_cache_paziente_byid(self, paziente_id):
        """Invalida la cache in session_state di get_paziente_by_id (prefissi v2/v3) per uno specifico paziente.

        Da chiamare dopo modifica_paziente / aggiornamenti dell'anamnesi persistente, così la lettura
        successiva ricarica dal DB e la nuova anamnesi finisce subito nei prompt SOAP.
        """
        try:
            from core.anagrafica_access_codici import norm_codice_paziente
            pid = norm_codice_paziente(paziente_id)
        except Exception:
            pid = str(paziente_id or "").strip()
        if not pid:
            return
        keys_to_remove = set()
        for key in list(st.session_state.keys()):
            if not key.startswith('paziente_byid_'):
                continue
            base = key[:-len('_time')] if key.endswith('_time') else key
            if base.endswith(f'_{pid}'):
                keys_to_remove.add(base)
                keys_to_remove.add(f'{base}_time')
        for k in keys_to_remove:
            try:
                if k in st.session_state:
                    del st.session_state[k]
            except Exception:
                pass
    
    def aggiorna_dopo_incontro(self, paziente_id):
        """Aggiorna statistiche dopo un incontro"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE pazienti 
                    SET numero_incontri = CAST(numero_incontri AS INTEGER) + 1,
                        data_ultimo_incontro = ?
                    WHERE id = ?
                ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), paziente_id))
                
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"Errore nell'aggiornamento statistiche: {e}")
            return False
    
    def get_paziente_con_contesto(self, paziente_id):
        """Ottiene paziente con metadati evolutivi"""
        paziente = self.get_paziente_by_id(paziente_id)
        if not paziente:
            return None
        
        # Aggiungi metadati evolutivi
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Data primo colloquio
            cursor.execute('SELECT MIN(data_colloquio) FROM colloqui WHERE paziente_id = ?', (paziente_id,))
            primo_colloquio = cursor.fetchone()[0]
            if primo_colloquio:
                paziente['data_primo_colloquio'] = primo_colloquio
            
            # Data ultimo colloquio
            cursor.execute('SELECT MAX(data_colloquio) FROM colloqui WHERE paziente_id = ?', (paziente_id,))
            ultimo_colloquio = cursor.fetchone()[0]
            paziente['data_ultimo_colloquio'] = ultimo_colloquio
            
            # Numero analisi effettuate
            cursor.execute('SELECT COUNT(*) FROM analisi WHERE paziente_id = ?', (paziente_id,))
            paziente['numero_analisi'] = cursor.fetchone()[0]
            
            # Calcolo giorni trattamento
            if paziente.get('data_primo_incontro'):
                try:
                    data_primo = datetime.strptime(paziente['data_primo_incontro'], '%Y-%m-%d %H:%M:%S')
                    giorni = (datetime.now() - data_primo).days
                    paziente['giorni_trattamento'] = max(1, giorni)
                except:
                    paziente['giorni_trattamento'] = 1
        
        return paziente
    
    def aggiorna_stato_trattamento(self, paziente_id, nuovo_stato):
        """Aggiorna stato trattamento (attivo/completato/archiviato)"""
        stati_validi = ['attivo', 'completato', 'archiviato']
        
        if nuovo_stato not in stati_validi:
            raise ValueError(f"Stato non valido. Usa: {stati_validi}")
        
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'UPDATE pazienti SET stato_trattamento = ? WHERE id = ?',
                    (nuovo_stato, paziente_id)
                )
                conn.commit()
                
                return cursor.rowcount > 0
        except Exception as e:
            self.logger.error(f"Errore nell'aggiornamento stato trattamento: {e}")
            return False
    
    def _get_pazienti_accessibili_ids(self, user_id, user_role=None, tipo_supervisore=None):
        """
        Restituisce gli ID dei pazienti accessibili per un utente.
        - Operatori: solo pazienti a cui hanno accesso (referente o autorizzato)
        - Supervisori Consulente Clinico: tutti i pazienti (accesso completo)
        - Supervisori (non Consulente Clinico): pazienti loro + pazienti degli operatori che hanno creato (anche se tipo_supervisore in profilo è vuoto)
        - Admin: tutti i pazienti (accesso completo)
        - Fase 1: tutti i pazienti sintetici sono visibili a tutti gli utenti (dati condivisi per test)
        """
        try:
            # Normalizza tipo_supervisore: gestisce None e stringa vuota
            if tipo_supervisore:
                tipo_supervisore = str(tipo_supervisore).strip()
                if not tipo_supervisore:
                    tipo_supervisore = None
            else:
                tipo_supervisore = None
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                pazienti_ids = set()
                
                # Admin e Consulente Clinico hanno accesso completo a tutti i pazienti
                # IMPORTANTE: Solo se tipo_supervisore è esattamente 'Consulente Clinico'
                # Se tipo_supervisore è None o vuoto, NON dare accesso completo
                wr_local = str(user_role or "").strip().lower() or ""
                is_admin = wr_local == "admin"
                is_consulente_clinico = wr_local == "supervisore" and is_tipo_consulente_clinico(
                    tipo_supervisore
                )
                
                if is_admin or is_consulente_clinico:
                    cursor.execute('''
                        SELECT DISTINCT p.id
                        FROM pazienti p
                        WHERE p.data_eliminazione IS NULL
                    ''')
                    for row in cursor.fetchall():
                        pazienti_ids.add(row[0])
                    return list(pazienti_ids)

                ref_ter = [str(user_id)]
                sup_seg = id_supervisore_terapista_per_segretaria_conn(conn, user_id)
                if sup_seg is not None:
                    ref_ter.append(str(sup_seg))
                ph_ref = ",".join(["?"] * len(ref_ter))
                
                # 1. Pazienti sintetici in Fase 1 creati dal sistema sono visibili a tutti (dati condivisi per test)
                # Solo quelli creati dal sistema (creato_da IS NULL o 0) o se l'utente è referente
                cursor.execute(f'''
                    SELECT DISTINCT p.id
                    FROM pazienti p
                    WHERE p.dati_sintetici = 1 
                      AND p.fase_progetto = 'Fase 1'
                      AND p.data_eliminazione IS NULL
                      AND (p.terapista_referente_id IN ({ph_ref}) OR p.creato_da IS NULL OR p.creato_da = 0)
                ''', tuple(ref_ter))
                
                for row in cursor.fetchall():
                    pazienti_ids.add(row[0])
                
                # 2. Pazienti dove l'utente è referente o autorizzato
                cursor.execute(f'''
                    SELECT DISTINCT p.id
                    FROM pazienti p
                    WHERE p.terapista_referente_id IN ({ph_ref}) 
                      AND p.data_eliminazione IS NULL
                    
                    UNION
                    
                    SELECT DISTINCT p.id
                    FROM pazienti p
                    INNER JOIN pazienti_operatori_autorizzati poa ON p.id = poa.paziente_id
                    WHERE poa.operatore_id = ?
                      AND p.data_eliminazione IS NULL
                ''', (*ref_ter, user_id))
                
                for row in cursor.fetchall():
                    pazienti_ids.add(row[0])
                
                # 3. Supervisore non «Consulente Clinico»: anche pazienti dei profili creati da questo utente
                # (operatori clinici, segreteria, ecc.: tutti i ``creato_da = supervisore``.)
                if wr_local == "supervisore" and not is_consulente_clinico:
                    cursor.execute(
                        """
                        SELECT id FROM utenti
                        WHERE creato_da = ?
                        """,
                        (user_id,),
                    )
                    operatori_ids = [row[0] for row in cursor.fetchall()]
                    
                    if operatori_ids:
                        # Ottieni i pazienti accessibili a questi operatori
                        placeholders = ','.join(['?'] * len(operatori_ids))
                        cursor.execute(f'''
                            SELECT DISTINCT p.id
                            FROM pazienti p
                            WHERE p.terapista_referente_id IN ({placeholders})
                              AND p.data_eliminazione IS NULL
                            
                            UNION
                            
                            SELECT DISTINCT p.id
                            FROM pazienti p
                            INNER JOIN pazienti_operatori_autorizzati poa ON p.id = poa.paziente_id
                            WHERE poa.operatore_id IN ({placeholders})
                              AND p.data_eliminazione IS NULL
                        ''', (*operatori_ids, *operatori_ids))
                        
                        # Aggiungi tutti i pazienti degli operatori (il supervisore può vederli)
                        for row in cursor.fetchall():
                            pazienti_ids.add(row[0])
                
                return list(pazienti_ids)
        except Exception as e:
            self.logger.error(f"Errore nel recupero pazienti accessibili: {e}")
            return []
    
    def get_pazienti_ids_per_registro_consenso(self, user_id, user_role=None, tipo_supervisore=None):
        """
        Pazienti di cui mostrare i consensi in `consensi_pazienti` per l'utente indicato.

        Admin e supervisore «Consulente Clinico» non ricevono mai l'elenco globale: solo pazienti
        di cui sono referente o operatore autorizzato (coerente con privacy in UI per-utente).
        Altri ruoli: stessa estensione degli accessi clinici (_get_pazienti_accessibili_ids).
        """
        if user_id is None:
            return []
        role = (user_role or "").strip()
        tipo = tipo_supervisore
        if tipo is not None:
            tipo = str(tipo).strip() or None
        role_l = str(role or "").strip().lower()
        is_dump_globale = role_l == "admin" or (
            role_l == "supervisore" and is_tipo_consulente_clinico(tipo)
        )
        if is_dump_globale:
            return self.get_pazienti_ids_solo_referente_autorizzato(user_id)
        return self._get_pazienti_accessibili_ids(user_id, user_role, tipo_supervisore)

    def get_pazienti_ids_solo_referente_autorizzato(self, user_id):
        """
        Restituisce gli ID pazienti per i quali l'utente è referente O autorizzato.
        Nessuna eccezione per admin/supervisore: tutti i ruoli vedono solo i propri.
        Usato dall'App Anagrafica per accesso esclusivo alle proprie anagrafiche.
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                ref_ter = [str(user_id)]
                sup_seg = id_supervisore_terapista_per_segretaria_conn(conn, user_id)
                if sup_seg is not None:
                    ref_ter.append(str(sup_seg))
                ph_ref = ",".join(["?"] * len(ref_ter))
                cursor.execute(f'''
                    SELECT DISTINCT p.id
                    FROM pazienti p
                    WHERE p.terapista_referente_id IN ({ph_ref})
                      AND p.data_eliminazione IS NULL
                    UNION
                    SELECT DISTINCT p.id
                    FROM pazienti p
                    INNER JOIN pazienti_operatori_autorizzati poa ON p.id = poa.paziente_id
                    WHERE poa.operatore_id = ?
                      AND p.data_eliminazione IS NULL
                ''', (*ref_ter, user_id))
                return [row[0] for row in cursor.fetchall()]
        except Exception as e:
            self.logger.error(f"Errore get_pazienti_ids_solo_referente_autorizzato: {e}")
            return []
    
    def get_pazienti_accessibili_ids(self, user_id, user_role=None, tipo_supervisore=None):
        """
        Restituisce gli ID (chiavi interne) dei pazienti accessibili a un utente.
        Stessa logica di _get_pazienti_accessibili_ids (supervisori vedono anche pazienti degli operatori creati).
        Usato per allineare l'accesso della segreteria a quello del supervisore che la crea.
        """
        return self._get_pazienti_accessibili_ids(user_id, user_role, tipo_supervisore)

    def filtra_codici_con_scheda_clinica_attiva(self, codici_paziente):
        """
        Restituisce solo i codici che hanno una riga non eliminata in ``pazienti`` (DB clinico).

        L'App Anagrafica può contenere identità (``pazienti_anagrafica``) prima della scheda clinica:
        senza questo filtro, un Consulente Clinico vedrebbe codici non apribili in Clinica
        (``verifica_accesso_paziente`` fallisce se ``get_paziente_by_id`` non trova la riga).
        """
        if not codici_paziente:
            return []
        seen = set()
        unique = []
        for c in codici_paziente:
            if not c:
                continue
            if c in seen:
                continue
            seen.add(c)
            unique.append(c)
        chunk_size = 400
        found = set()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                for i in range(0, len(unique), chunk_size):
                    chunk = unique[i : i + chunk_size]
                    placeholders = ",".join(["?"] * len(chunk))
                    cursor.execute(
                        f"""
                        SELECT id FROM pazienti
                        WHERE data_eliminazione IS NULL AND id IN ({placeholders})
                        """,
                        chunk,
                    )
                    for row in cursor.fetchall():
                        found.add(row[0])
            return [c for c in unique if c in found]
        except Exception as e:
            self.logger.error(f"Errore filtra_codici_con_scheda_clinica_attiva: {e}")
            return []
    
    def get_pazienti_operatore(self, user_id, user_role=None, tipo_supervisore=None):
        """
        Restituisce la lista completa dei pazienti accessibili per un operatore.
        Considera il ruolo dell'utente per determinare quali pazienti mostrare.
        
        Args:
            user_id: ID dell'utente
            user_role: Ruolo dell'utente (opzionale, se None viene recuperato dal database)
            tipo_supervisore: Tipo di supervisore (opzionale, se None viene recuperato dal database)
        
        Returns:
            Lista di dizionari con i dati dei pazienti accessibili
        """
        try:
            # Ottieni il ruolo e tipo_supervisore se non forniti
            if not user_role or (user_role == 'supervisore' and tipo_supervisore is None):
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT ruolo, tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        if not user_role:
                            user_role = result[0]
                        if user_role == 'supervisore' and tipo_supervisore is None:
                            tipo_supervisore_db = result[1]
                            # Normalizza subito: gestisce None e stringa vuota
                            if tipo_supervisore_db:
                                tipo_supervisore = str(tipo_supervisore_db).strip()
                                if not tipo_supervisore:
                                    tipo_supervisore = None
                            else:
                                tipo_supervisore = None
                    else:
                        if not user_role:
                            user_role = 'operatore'  # Default
            
            # Normalizza tipo_supervisore: gestisce None e stringa vuota (se non già normalizzato)
            if tipo_supervisore:
                tipo_supervisore = str(tipo_supervisore).strip()
                if not tipo_supervisore:
                    tipo_supervisore = None
            else:
                tipo_supervisore = None
            
            
            # Ottieni gli ID dei pazienti accessibili
            pazienti_ids = self._get_pazienti_accessibili_ids(user_id, user_role, tipo_supervisore)
            
            if not pazienti_ids:
                return []
            
            # Recupera i dati completi dei pazienti
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Costruisci la query con placeholders
                placeholders = ','.join(['?'] * len(pazienti_ids))
                cursor.execute(f'''
                    SELECT 
                        p.id,
                        p.data_visita,
                        p.eta,
                        p.sesso,
                        p.peso,
                        p.altezza,
                        p.data_registrazione,
                        p.note,
                        p.creato_da,
                        p.data_primo_incontro,
                        p.stato_trattamento,
                        p.terapista_referente_id,
                        p.data_ultimo_incontro,
                        p.numero_incontri,
                        p.dati_sintetici,
                        p.fase_progetto,
                        (SELECT COUNT(*) FROM colloqui c 
                         WHERE c.paziente_id = p.id 
                         AND c.data_analisi IS NOT NULL 
                         AND c.data_analisi != '') as colloqui_analizzati,
                        CASE 
                            WHEN (p.dati_sintetici = 1 OR p.dati_sintetici = '1') THEN 'sandbox'
                            WHEN p.terapista_referente_id = ? THEN 'referente'
                            ELSE 'autorizzato'
                        END as tipo_accesso
                    FROM pazienti p
                    WHERE p.id IN ({placeholders})
                      AND p.data_eliminazione IS NULL
                    ORDER BY p.data_ultimo_incontro DESC, p.data_registrazione DESC
                ''', (str(user_id), *pazienti_ids))
                
                # La query restituisce 18 colonne: 16 campi paziente + colloqui_analizzati + tipo_accesso
                columns = [
                    'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza',
                    'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                    'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                    'numero_incontri', 'dati_sintetici', 'fase_progetto', 'colloqui_analizzati', 'tipo_accesso'
                ]
                
                pazienti = []
                for row in cursor.fetchall():
                    # Assicurati che il numero di colonne corrisponda
                    if len(row) == len(columns):
                        paziente_dict = dict(zip(columns, row))
                    else:
                        # Fallback: crea dizionario con colonne disponibili
                        paziente_dict = {}
                        for i, col in enumerate(columns):
                            if i < len(row):
                                paziente_dict[col] = row[i]
                            else:
                                paziente_dict[col] = None
                        # Se manca colloqui_analizzati, calcolalo
                        if 'colloqui_analizzati' not in paziente_dict or paziente_dict['colloqui_analizzati'] is None:
                            paziente_id = paziente_dict.get('id')
                            if paziente_id:
                                try:
                                    cursor.execute('''
                                        SELECT COUNT(*) FROM colloqui 
                                        WHERE paziente_id = ? 
                                        AND data_analisi IS NOT NULL 
                                        AND data_analisi != ''
                                    ''', (paziente_id,))
                                    paziente_dict['colloqui_analizzati'] = cursor.fetchone()[0] or 0
                                except:
                                    paziente_dict['colloqui_analizzati'] = 0
                            else:
                                paziente_dict['colloqui_analizzati'] = 0
                    pazienti.append(paziente_dict)
                
                return pazienti
                
        except Exception as e:
            self.logger.error(f"Errore nel recupero pazienti operatore: {e}")
            return []

    def get_statistiche_ricerca_paziente(self, user_id, user_role=None, tipo_supervisore=None):
        """
        Conteggi allineati a ``get_pazienti_operatore`` (stesso ``tipo_accesso`` / accessi).

        - totale_db: tutti i partecipanti non eliminati (sistema)
        - miei_accessibili: partecipanti che l'utente può aprire (come in «I Miei Pazienti»)
        - sandbox / come_referente / come_autorizzato / pazienti_attivi: solo sul sottoinsieme accessibile
        """
        empty = {
            "totale_db": 0,
            "miei_accessibili": 0,
            "sandbox": 0,
            "come_referente": 0,
            "come_autorizzato": 0,
            "pazienti_attivi": 0,
        }
        if user_id is None:
            return dict(empty)
        uid = str(user_id).strip()
        # Stesso criterio di PaginaMieiPazienti: ruolo in minuscolo per _get_pazienti_accessibili_ids
        role_l = (user_role or "").strip().lower() or None
        # Normalizza tipo_supervisore come in _get_pazienti_accessibili_ids
        if tipo_supervisore:
            tipo_supervisore = str(tipo_supervisore).strip() or None
        else:
            tipo_supervisore = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COUNT(*) FROM pazienti WHERE data_eliminazione IS NULL"
                )
                totale_db = int(cursor.fetchone()[0] or 0)

            ids = self._get_pazienti_accessibili_ids(user_id, role_l, tipo_supervisore)
            miei_accessibili = len(ids) if ids else 0
            if not ids:
                out = dict(empty)
                out["totale_db"] = totale_db
                out["miei_accessibili"] = 0
                return out

            # Stesso CASE di get_pazienti_operatore per sandbox / referente / autorizzato
            sandbox_cond = (
                "(p.dati_sintetici = 1 OR p.dati_sintetici = '1') AND p.fase_progetto = 'Fase 1'"
            )
            agg_sql = f"""
                SELECT
                    COUNT(*) AS n,
                    SUM(CASE WHEN {sandbox_cond} THEN 1 ELSE 0 END) AS sandbox,
                    SUM(CASE WHEN NOT ({sandbox_cond})
                              AND p.terapista_referente_id IS NOT NULL
                              AND CAST(p.terapista_referente_id AS TEXT) = ?
                         THEN 1 ELSE 0 END) AS ref,
                    SUM(CASE WHEN NOT ({sandbox_cond})
                              AND (p.terapista_referente_id IS NULL
                                   OR CAST(p.terapista_referente_id AS TEXT) != ?)
                         THEN 1 ELSE 0 END) AS aut,
                    SUM(CASE WHEN p.stato_trattamento = 'attivo' THEN 1 ELSE 0 END) AS attivi
                FROM pazienti p
                WHERE p.data_eliminazione IS NULL
                  AND ({{id_filter}})
            """

            def _run_agg(where_fragment: str, params: tuple) -> tuple:
                with self.db.get_connection() as conn:
                    c = conn.cursor()
                    c.execute(agg_sql.format(id_filter=where_fragment), params)
                    row = c.fetchone()
                    return (
                        int(row["n"] or 0),
                        int(row["sandbox"] or 0),
                        int(row["ref"] or 0),
                        int(row["aut"] or 0),
                        int(row["attivi"] or 0),
                    )

            is_admin = role_l == "admin"
            is_cc = role_l == "supervisore" and tipo_supervisore == "Consulente Clinico"
            if is_admin or is_cc:
                n, sb, rf, au, att = _run_agg("1=1", (uid, uid))
            else:
                chunk_size = 350
                n = sb = rf = au = att = 0
                for i in range(0, len(ids), chunk_size):
                    chunk = ids[i : i + chunk_size]
                    ph = ",".join(["?"] * len(chunk))
                    cn, csb, crf, cau, catt = _run_agg(
                        f"p.id IN ({ph})",
                        (uid, uid, *chunk),
                    )
                    n += cn
                    sb += csb
                    rf += crf
                    au += cau
                    att += catt

            return {
                "totale_db": totale_db,
                "miei_accessibili": miei_accessibili,
                "sandbox": sb,
                "come_referente": rf,
                "come_autorizzato": au,
                "pazienti_attivi": att,
            }
        except Exception as e:
            self.logger.error(f"Errore get_statistiche_ricerca_paziente: {e}")
            return dict(empty)

    def get_statistiche_attivita_utente(self, user_id):
        """
        Conteggi sull'attività dell'account (non sul totale accessibile / DB globale).

        - registrati: pazienti creati da questo utente (``creato_da``)
        - come_referente: pazienti con ``terapista_referente_id`` = utente
        - accesso_ricevuto: pazienti in cui l'utente è operatore autorizzato (non già referente)
        - autorizzati_da_lui: pazienti di cui è referente e su cui ha concesso almeno
          un'autorizzazione (esclude sync automatici su pazienti di altri / id di sistema)
        """
        empty = {
            "registrati": 0,
            "come_referente": 0,
            "accesso_ricevuto": 0,
            "autorizzati_da_lui": 0,
            "totale_db": 0,
        }
        if user_id is None:
            return dict(empty)
        uid = str(user_id).strip()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COUNT(*) FROM pazienti WHERE data_eliminazione IS NULL"
                )
                totale_db = int(cursor.fetchone()[0] or 0)

                cursor.execute(
                    """
                    SELECT COUNT(*) FROM pazienti
                    WHERE data_eliminazione IS NULL
                      AND creato_da IS NOT NULL
                      AND CAST(creato_da AS TEXT) = ?
                    """,
                    (uid,),
                )
                registrati = int(cursor.fetchone()[0] or 0)

                cursor.execute(
                    """
                    SELECT COUNT(*) FROM pazienti
                    WHERE data_eliminazione IS NULL
                      AND terapista_referente_id IS NOT NULL
                      AND CAST(terapista_referente_id AS TEXT) = ?
                    """,
                    (uid,),
                )
                come_referente = int(cursor.fetchone()[0] or 0)

                cursor.execute(
                    """
                    SELECT COUNT(DISTINCT poa.paziente_id)
                    FROM pazienti_operatori_autorizzati poa
                    INNER JOIN pazienti p ON p.id = poa.paziente_id
                    WHERE p.data_eliminazione IS NULL
                      AND CAST(poa.operatore_id AS TEXT) = ?
                      AND (
                        p.terapista_referente_id IS NULL
                        OR CAST(p.terapista_referente_id AS TEXT) != ?
                      )
                    """,
                    (uid, uid),
                )
                accesso_ricevuto = int(cursor.fetchone()[0] or 0)

                cursor.execute(
                    """
                    SELECT COUNT(DISTINCT poa.paziente_id)
                    FROM pazienti_operatori_autorizzati poa
                    INNER JOIN pazienti p ON p.id = poa.paziente_id
                    WHERE p.data_eliminazione IS NULL
                      AND poa.autorizzato_da IS NOT NULL
                      AND CAST(poa.autorizzato_da AS TEXT) = ?
                      AND p.terapista_referente_id IS NOT NULL
                      AND CAST(p.terapista_referente_id AS TEXT) = ?
                      AND substr(poa.paziente_id, 1, 2) != '__'
                    """,
                    (uid, uid),
                )
                autorizzati_da_lui = int(cursor.fetchone()[0] or 0)

            return {
                "registrati": registrati,
                "come_referente": come_referente,
                "accesso_ricevuto": accesso_ricevuto,
                "autorizzati_da_lui": autorizzati_da_lui,
                "totale_db": totale_db,
            }
        except Exception as e:
            self.logger.error(f"Errore get_statistiche_attivita_utente: {e}")
            return dict(empty)

    def cerca_pazienti(self, criterio, valore, user_id=None, user_role=None, tipo_supervisore=None):
        """Cerca pazienti - VERSIONE MIGLIORATA con due tipi di date e filtraggio per accesso"""
        try:
            # ✅ VALIDAZIONE: Verifica che valore non sia None o vuoto
            if valore is None:
                return []
            
            # Converti a stringa e pulisci
            if not isinstance(valore, str):
                valore = str(valore)
            
            valore = valore.strip()
            
            # ✅ VALIDAZIONE: Se valore è vuoto dopo strip, ritorna lista vuota
            if not valore:
                return []
            
            # Ottieni gli ID dei pazienti accessibili per questo utente
            pazienti_accessibili_ids = None
            if user_id:
                role_cerca = (user_role or "").strip().lower() or None
                tipo_cerca = tipo_supervisore
                if tipo_cerca:
                    tipo_cerca = str(tipo_cerca).strip() or None
                pazienti_accessibili_ids = self._get_pazienti_accessibili_ids(
                    user_id, role_cerca, tipo_cerca
                )
                if not pazienti_accessibili_ids:
                    # Se l'utente non ha accesso a nessun paziente, ritorna lista vuota
                    return []
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                mappatura_criteri = {
                    'codice': 'p.id',
                    'eta': 'p.eta',
                    'sesso': 'p.sesso',
                    'stato': 'p.stato_trattamento',
                    'data_registrazione': 'p.data_registrazione',  # ✅ Data prima registrazione
                    'data_incontri': 'c.data_colloquio'  # ✅ Date degli incontri/colloqui
                }
                
                criterio_db = mappatura_criteri.get(criterio, 'p.id')
                
                # Costruisci la condizione di filtro per gli ID accessibili
                filtro_accesso = ""
                if pazienti_accessibili_ids:
                    placeholders = ','.join(['?'] * len(pazienti_accessibili_ids))
                    filtro_accesso = f"AND p.id IN ({placeholders})"
                
                # ✅ RICERCA PER DATA REGISTRAZIONE (primo ingresso nel sistema)
                if criterio == 'data_registrazione':
                    valore_pulito = valore  # Già pulito sopra
                    
                    if len(valore_pulito) == 7 and valore_pulito[4] == '-':  # YYYY-MM
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c 
                                 WHERE c.paziente_id = p.id 
                                 AND c.data_analisi IS NOT NULL 
                                 AND c.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            WHERE strftime('%Y-%m', p.data_registrazione) = ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY p.data_registrazione DESC LIMIT 10
                        '''
                        params = [valore_pulito]
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                    
                    elif len(valore_pulito) == 4 and valore_pulito.isdigit():  # YYYY
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c 
                                 WHERE c.paziente_id = p.id 
                                 AND c.data_analisi IS NOT NULL 
                                 AND c.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            WHERE strftime('%Y', p.data_registrazione) = ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY p.data_registrazione DESC LIMIT 10
                        '''
                        params = [valore_pulito]
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                    
                    else:  # Ricerca generica
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c 
                                 WHERE c.paziente_id = p.id 
                                 AND c.data_analisi IS NOT NULL 
                                 AND c.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            WHERE p.data_registrazione LIKE ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY p.data_registrazione DESC LIMIT 10
                        '''
                        params = [f'%{valore_pulito}%']
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                
                # ✅ RICERCA PER DATA INCONTRI (colloqui clinici effettivi)
                elif criterio == 'data_incontri':
                    valore_pulito = valore  # Già pulito sopra
                    
                    if len(valore_pulito) == 7 and valore_pulito[4] == '-':  # YYYY-MM
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c2 
                                 WHERE c2.paziente_id = p.id 
                                 AND c2.data_analisi IS NOT NULL 
                                 AND c2.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            JOIN colloqui c ON p.id = c.paziente_id
                            WHERE strftime('%Y-%m', c.data_colloquio) = ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY c.data_colloquio DESC LIMIT 10
                        '''
                        params = [valore_pulito]
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                    
                    elif len(valore_pulito) == 4 and valore_pulito.isdigit():  # YYYY
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c2 
                                 WHERE c2.paziente_id = p.id 
                                 AND c2.data_analisi IS NOT NULL 
                                 AND c2.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            JOIN colloqui c ON p.id = c.paziente_id
                            WHERE strftime('%Y', c.data_colloquio) = ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY c.data_colloquio DESC LIMIT 10
                        '''
                        params = [valore_pulito]
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                    
                    else:  # Ricerca generica
                        query = f'''
                            SELECT DISTINCT
                                p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                                p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                                p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                                p.numero_incontri, p.note_sistema,
                                (SELECT COUNT(*) FROM colloqui c2 
                                 WHERE c2.paziente_id = p.id 
                                 AND c2.data_analisi IS NOT NULL 
                                 AND c2.data_analisi != '') as colloqui_analizzati
                            FROM pazienti p
                            JOIN colloqui c ON p.id = c.paziente_id
                            WHERE c.data_colloquio LIKE ? 
                            AND p.data_eliminazione IS NULL 
                            {filtro_accesso}
                            ORDER BY c.data_colloquio DESC LIMIT 10
                        '''
                        params = [f'%{valore_pulito}%']
                        if pazienti_accessibili_ids:
                            params.extend(pazienti_accessibili_ids)
                        cursor.execute(query, tuple(params))
                
                else:
                    # Query normale per altri criteri
                    # ✅ CORREZIONE: Usa valore già pulito
                    query = f'''
                        SELECT 
                            p.id, p.data_visita, p.eta, p.sesso, p.peso, p.altezza, 
                            p.data_registrazione, p.note, p.creato_da, p.data_primo_incontro,
                            p.stato_trattamento, p.terapista_referente_id, p.data_ultimo_incontro,
                            p.numero_incontri, p.note_sistema,
                            (SELECT COUNT(*) FROM colloqui c 
                             WHERE c.paziente_id = p.id 
                             AND c.data_analisi IS NOT NULL 
                             AND c.data_analisi != '') as colloqui_analizzati
                        FROM pazienti p
                        WHERE {criterio_db} LIKE ? AND p.data_eliminazione IS NULL 
                        {filtro_accesso}
                        ORDER BY p.data_registrazione DESC LIMIT 10
                    '''
                    
                    params = [f'%{valore}%']
                    if pazienti_accessibili_ids:
                        params.extend(pazienti_accessibili_ids)
                    cursor.execute(query, tuple(params))
                
                rows = cursor.fetchall()
                # Determina il numero di colonne in base alla query eseguita
                num_cols = len(rows[0]) if rows else 0
                if num_cols == 15:  # Query con colloqui_analizzati
                    columns = [
                        'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                        'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                        'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                        'numero_incontri', 'note_sistema', 'colloqui_analizzati'
                    ]
                else:  # Query senza colloqui_analizzati (compatibilità retroattiva)
                    columns = [
                        'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                        'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                        'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                        'numero_incontri', 'note_sistema'
                    ]
                    # Aggiungi colloqui_analizzati = 0 se non presente
                    for row in rows:
                        if len(row) == 14:
                            row = list(row) + [0]  # Aggiungi 0 per colloqui_analizzati
                
                risultati = [dict(zip(columns, row)) for row in rows]
                return risultati
                
        except Exception as e:
            # Log errore senza print (può essere gestito con logging in futuro)
            return []
    
    def get_pazienti_attivi(self):
        """Ottiene tutti i pazienti con trattamento attivo - VERSIONE SICURA E OTTIMIZZATA"""
        # Cache manuale nel session_state per evitare problemi con @st.cache_data su metodi di istanza
        cache_key = 'pazienti_attivi'
        cache_time_key = f'{cache_key}_time'
        import time
        
        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            if time.time() - cache_time < 60:  # Cache 60 secondi
                return st.session_state[cache_key]
        
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ CORREZIONE: query esplicita
                cursor.execute('''
                    SELECT 
                        id, data_visita, eta, sesso, peso, altezza, 
                        data_registrazione, note, creato_da, data_primo_incontro,
                        stato_trattamento, terapista_referente_id, data_ultimo_incontro,
                        numero_incontri, note_sistema
                    FROM pazienti 
                    WHERE stato_trattamento = 'attivo' AND data_eliminazione IS NULL
                    ORDER BY data_ultimo_incontro DESC
                ''')
                
                rows = cursor.fetchall()
                # Determina il numero di colonne in base alla query eseguita
                num_cols = len(rows[0]) if rows else 0
                if num_cols == 15:  # Query con colloqui_analizzati
                    columns = [
                        'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                        'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                        'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                        'numero_incontri', 'note_sistema', 'colloqui_analizzati'
                    ]
                    result = [dict(zip(columns, row)) for row in rows]
                else:  # Query senza colloqui_analizzati (compatibilità retroattiva)
                    columns = [
                        'id', 'data_visita', 'eta', 'sesso', 'peso', 'altezza', 
                        'data_registrazione', 'note', 'creato_da', 'data_primo_incontro',
                        'stato_trattamento', 'terapista_referente_id', 'data_ultimo_incontro',
                        'numero_incontri', 'note_sistema'
                    ]
                    # Aggiungi colloqui_analizzati = 0 se non presente
                    risultati = []
                    for row in rows:
                        row_dict = dict(zip(columns, row))
                        row_dict['colloqui_analizzati'] = 0
                        risultati.append(row_dict)
                    result = risultati
                
                # Salva in cache
                st.session_state[cache_key] = result
                st.session_state[cache_time_key] = time.time()
                return result
        except Exception as e:
            self.logger.error(f"Errore nel recupero pazienti attivi: {e}")
            return []

    def _elimina_riga_pazienti_con_purge_fk(self, cursor, paziente_id: str) -> None:
        """
        Elimina la riga in `pazienti` dopo aver rimosso i figli che referenziano `pazienti(id)`.

        1) Ripete più passate: per ogni tabella (≠ pazienti), PRAGMA foreign_key_list → se la FK
        punta a `pazienti(id)`, DELETE FROM tabella WHERE colonna = codice.
        2) Se dopo i tentativi DELETE pazienti dà ancora IntegrityError, disattiva temporaneamente
        foreign_keys e ripete il DELETE (ultima risorsa; può lasciare orfani se qualche schema è anomalo).
        """
        pid = str(paziente_id).strip()
        try:
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
            table_names = [r[0] for r in cursor.fetchall()]
        except Exception:
            table_names = []

        for sweep in range(45):
            deleted_children = 0
            for t in table_names:
                if t == "pazienti":
                    continue
                try:
                    cursor.execute(f'PRAGMA foreign_key_list("{t}")')
                    fks = cursor.fetchall()
                except Exception:
                    continue
                for fk in fks:
                    if not fk or len(fk) < 5:
                        continue
                    ref_table = fk[2]
                    from_col = fk[3]
                    to_col = fk[4] or "id"
                    if str(ref_table).lower() != "pazienti":
                        continue
                    if str(to_col).lower() != "id":
                        continue
                    try:
                        cursor.execute(
                            f'DELETE FROM "{t}" WHERE "{from_col}" = ?',
                            (pid,),
                        )
                        deleted_children += cursor.rowcount or 0
                    except Exception:
                        pass
            try:
                cursor.execute("DELETE FROM pazienti WHERE id = ?", (pid,))
                if cursor.rowcount and cursor.rowcount > 0:
                    print(f"[OK] Eliminato paziente {pid}")
                    return
            except sqlite3.IntegrityError:
                if deleted_children == 0 and sweep >= 12:
                    break
                continue
            except Exception as ex:
                self.logger.log_warning(
                    f"elimina_paziente: DELETE pazienti sweep {sweep} per {pid}: {ex}",
                    paziente_id=pid,
                    action="elimina_paziente_sweep_delete",
                )
                break

        rc = 0
        try:
            cursor.execute("PRAGMA foreign_keys=OFF")
            cursor.execute("DELETE FROM pazienti WHERE id = ?", (pid,))
            rc = cursor.rowcount or 0
        except Exception as ex:
            self.logger.log_error(
                ex,
                paziente_id=pid,
                action="elimina_paziente_fk_off",
            )
            raise
        finally:
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
            except Exception:
                pass
        if rc > 0:
            self.logger.log_warning(
                f"elimina_paziente: DELETE pazienti per {pid} eseguito con foreign_keys=OFF "
                "(verificare orfani se il problema si ripete).",
                paziente_id=pid,
                action="elimina_paziente_fk_off_ok",
            )
            print(f"[OK] Eliminato paziente {pid} (fallback FK off)")
            return

        cursor.execute("SELECT 1 FROM pazienti WHERE id = ? LIMIT 1", (pid,))
        if cursor.fetchone():
            err = RuntimeError(
                f"Riga pazienti ancora presente per {pid} dopo purge FK e fallback (schema o vincolo non gestito)."
            )
            self.logger.log_error(err, paziente_id=pid, action="elimina_paziente_still_present")
            raise err

    def elimina_paziente(self, paziente_id):
        """
        Elimina completamente un paziente e tutti i dati correlati
        ✅ VERSIONE CORRETTA: Include tutte le tabelle e gestisce correttamente l'ordine
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ ORDINE CRITICO: Elimina prima le tabelle correlate, poi quelle principali
                
                # 1. Tabelle correlate ai colloqui / dialogo (prima dei colloqui)
                # NOTA: usare sempre paziente_id: la variante "WHERE colloquio_id IN (...)" fallisce se la colonna
                # non esiste nello schema oppure lascia righe (solo paziente_id) che bloccano FK su pazienti.
                try:
                    cursor.execute(
                        "DELETE FROM tracciamento_evolutivo WHERE paziente_id = ?",
                        (paziente_id,),
                    )
                    if cursor.rowcount > 0:
                        self.logger.log_info(
                            f"Eliminati {cursor.rowcount} record da tracciamento_evolutivo per paziente {paziente_id}"
                        )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione tracciamento_evolutivo: {e}")
                
                try:
                    cursor.execute(
                        "DELETE FROM sessioni_dialogo_attive WHERE paziente_id = ?",
                        (paziente_id,),
                    )
                    if cursor.rowcount > 0:
                        self.logger.log_info(
                            f"Eliminati {cursor.rowcount} record da sessioni_dialogo_attive per paziente {paziente_id}"
                        )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione sessioni_dialogo_attive: {e}")
                
                # 2. Elimina tutte le tabelle principali con paziente_id
                tabelle_correlate = [
                    'analisi',  # Prima delle analisi (per resettare data_analisi nei colloqui)
                    'colloqui',
                    'followup',
                    'followup_pazienti',
                    'controlli_pazienti',
                    'metriche_monitoraggio',
                    'tart_rilevazioni',
                    'referti_radiologici',
                    'consensi_pazienti',
                    'pazienti_operatori_autorizzati',
                    'audit_log_api',
                    'pattern_clinici',
                    'ptf_sessioni'
                ]
                
                for tabella in tabelle_correlate:
                    try:
                        cursor.execute(f'DELETE FROM {tabella} WHERE paziente_id = ?', (paziente_id,))
                        if cursor.rowcount > 0:
                            self.logger.log_info(f"Eliminati {cursor.rowcount} record da {tabella} per paziente {paziente_id}")
                    except Exception as e:
                        self.logger.log_warning(f"Errore eliminazione da {tabella}: {e}")
                
                # 3. Elimina tabelle strumentali (con gestione tabelle correlate)
                # Myoton
                try:
                    cursor.execute("DELETE FROM myoton_sessioni WHERE paziente_id = ?", (paziente_id,))
                    if cursor.rowcount > 0:
                        self.logger.log_info(f"Eliminati {cursor.rowcount} record da myoton_sessioni per paziente {paziente_id}")
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione myoton_sessioni: {e}")
                
                try:
                    cursor.execute("DELETE FROM myoton_measurements WHERE paziente_id = ?", (paziente_id,))
                    if cursor.rowcount > 0:
                        self.logger.log_info(f"Eliminati {cursor.rowcount} record da myoton_measurements per paziente {paziente_id}")
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione myoton_measurements: {e}")
                
                # HRV
                try:
                    cursor.execute("DELETE FROM hrv_report WHERE paziente_id = ?", (paziente_id,))
                    if cursor.rowcount > 0:
                        self.logger.log_info(f"Eliminati {cursor.rowcount} record da hrv_report per paziente {paziente_id}")
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione hrv_report: {e}")
                
                try:
                    cursor.execute("DELETE FROM hrv_sessioni WHERE paziente_id = ?", (paziente_id,))
                    if cursor.rowcount > 0:
                        self.logger.log_info(f"Eliminati {cursor.rowcount} record da hrv_sessioni per paziente {paziente_id}")
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione hrv_sessioni: {e}")
                
                try:
                    cursor.execute("DELETE FROM hrv_data WHERE paziente_id = ?", (paziente_id,))
                    print(f"[OK] Eliminati {cursor.rowcount} record da hrv_data")
                except Exception as e:
                    print(f"[WARN] hrv_data: {e}")
                
                # Stabilometria (usa metodo specializzato se disponibile)
                if hasattr(self.db, 'elimina_sessione_stabilometria_paziente'):
                    try:
                        if self.db.elimina_sessione_stabilometria_paziente(paziente_id):
                            print(f"[OK] Eliminati dati stabilometria (tutte le tabelle correlate)")
                    except Exception as e:
                        print(f"[WARN] stabilometria (metodo): {e}")
                else:
                    # Fallback manuale
                    try:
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
                        cursor.execute("DELETE FROM stabilometria_sessioni WHERE paziente_id = ?", (paziente_id,))
                        print(f"[OK] Eliminati dati stabilometria")
                    except Exception as e:
                        print(f"[WARN] stabilometria: {e}")
                
                # 3b. Portale / bacheca / questionari (FK o vincoli verso pazienti.id = codice)
                # Obbligatorio prima di DELETE FROM pazienti se PRAGMA foreign_keys=ON.
                try:
                    cursor.execute(
                        """
                        DELETE FROM portale_questionari_risposte
                        WHERE assegnazione_id IN (
                            SELECT id FROM portale_questionari_assegnati WHERE codice_paziente = ?
                        )
                        """,
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione portale_questionari_risposte: {e}")
                try:
                    cursor.execute(
                        "DELETE FROM portale_questionari_assegnati WHERE codice_paziente = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione portale_questionari_assegnati: {e}")
                try:
                    cursor.execute(
                        "DELETE FROM portale_bacheca WHERE codice_paziente = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione portale_bacheca: {e}")
                try:
                    cursor.execute(
                        "DELETE FROM portal_paziente_token WHERE codice_paziente = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione portal_paziente_token: {e}")
                try:
                    cursor.execute(
                        "DELETE FROM portal_paziente_pin WHERE codice_paziente = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione portal_paziente_pin: {e}")
                
                # 3c. Altre tabelle con FK verso pazienti (non sempre presenti in tutti i DB)
                try:
                    cursor.execute(
                        "DELETE FROM analisi_evolutive WHERE paziente_id = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione analisi_evolutive: {e}")
                try:
                    cursor.execute(
                        "DELETE FROM gait_sessioni WHERE paziente_id = ?",
                        (paziente_id,),
                    )
                except Exception as e:
                    self.logger.log_warning(f"Errore eliminazione gait_sessioni: {e}")
                
                # 4. Elimina riga pazienti: sweep dinamico su tutte le FK verso pazienti(id) + fallback
                self._elimina_riga_pazienti_con_purge_fk(cursor, paziente_id)
                
                conn.commit()
            
            return True
            
        except Exception as e:
            print(f"[ERR] Errore nell'eliminazione del paziente: {e}")
            import traceback
            traceback.print_exc()
            return False

    def elimina_paziente_completo(self, paziente_id):
        """
        Elimina completamente un paziente e tutti i dati correlati
        ✅ VERSIONE CORRETTA: Usa lo stesso metodo di elimina_paziente per consistenza
        """
        # Delega a elimina_paziente che ora gestisce tutto correttamente
        return self.elimina_paziente(paziente_id)

    def _purge_figli_colloqui(self, cursor, colloqui_ids) -> int:
        """Elimina record figli che bloccano DELETE colloqui (FK) o restano orfani."""
        if not colloqui_ids:
            return 0
        n = 0
        placeholders = ",".join(["?"] * len(colloqui_ids))
        for sql in (
            f"DELETE FROM tracciamento_evolutivo WHERE colloquio_id IN ({placeholders})",
            f"DELETE FROM termini_nuovi_da_revisione WHERE colloquio_id IN ({placeholders})",
            f"DELETE FROM tart_rilevazioni WHERE colloquio_id IN ({placeholders})",
            f"DELETE FROM scambi_dialogo WHERE colloquio_id IN ({placeholders})",
            f"DELETE FROM analisi WHERE colloquio_id IN ({placeholders})",
        ):
            try:
                cursor.execute(sql, list(colloqui_ids))
                n += max(0, int(cursor.rowcount or 0))
            except Exception as e:
                print(f"[WARN] purge figli colloqui: {e}")
        # Schema attuale: sessioni_dialogo_attive ha paziente_id, non colloquio_id
        return n

    def elimina_dati_parziali_paziente(self, paziente_id, tipi_dati):
        """
        Elimina selettivamente i dati del paziente.

        Restituisce ``(ok, messaggio)``.
        ``ok`` è True se la transazione è andata a buon fine (anche con 0 record eliminati).
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                eliminazioni_effettuate = 0
                errori_parziali = []
                
                # ✅ ORDINE CRITICO: Elimina prima le tabelle correlate, poi quelle principali
                # Questo evita problemi con foreign keys e garantisce una pulizia completa
                
                # ✅ PRIMA PASSATA: Elimina le tabelle che hanno foreign keys verso altre
                # (analisi ha foreign key verso colloqui, quindi va eliminata prima)
                tipi_ordinati = []
                if "analisi" in tipi_dati:
                    tipi_ordinati.append("analisi")
                if "colloqui" in tipi_dati:
                    tipi_ordinati.append("colloqui")
                
                # Aggiungi gli altri tipi nell'ordine originale
                for tipo in tipi_dati:
                    if tipo not in tipi_ordinati:
                        tipi_ordinati.append(tipo)
                
                for tipo in tipi_ordinati:
                    try:
                        if tipo == "colloqui":
                            # ✅ PRIMA recupera gli ID dei colloqui per eliminare le tabelle correlate
                            cursor.execute("SELECT id FROM colloqui WHERE paziente_id = ?", (paziente_id,))
                            colloqui_ids = [row[0] for row in cursor.fetchall()]
                            
                            if colloqui_ids:
                                n_figli = self._purge_figli_colloqui(cursor, colloqui_ids)
                                eliminazioni_effettuate += n_figli
                                print(f"[OK] Purgati {n_figli} record figli dei colloqui")
                                # Sessioni dialogo: solo per paziente_id (schema senza colloquio_id)
                                try:
                                    cursor.execute(
                                        "DELETE FROM sessioni_dialogo_attive WHERE paziente_id = ?",
                                        (paziente_id,),
                                    )
                                    print(
                                        f"[OK] Eliminati {cursor.rowcount} record da sessioni_dialogo_attive"
                                    )
                                    eliminazioni_effettuate += max(0, int(cursor.rowcount or 0))
                                except Exception as e:
                                    print(f"[WARN] sessioni_dialogo_attive: {e}")
                            
                            # ✅ INFINE elimina i colloqui
                            cursor.execute("DELETE FROM colloqui WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminati {cursor.rowcount} colloqui")
                        
                        elif tipo == "analisi":
                            # ✅ PRIMA recupera i colloquio_id delle analisi da eliminare
                            cursor.execute('''
                                SELECT DISTINCT colloquio_id 
                                FROM analisi 
                                WHERE paziente_id = ? AND colloquio_id IS NOT NULL
                            ''', (paziente_id,))
                            risultati = cursor.fetchall()
                            colloqui_con_analisi = [row[0] for row in risultati if row[0] is not None]

                            # Artefatti derivati dall'analisi (TART da SOAP, ecc.)
                            if colloqui_con_analisi:
                                try:
                                    ph = ",".join(["?"] * len(colloqui_con_analisi))
                                    cursor.execute(
                                        f"DELETE FROM tart_rilevazioni WHERE colloquio_id IN ({ph})",
                                        colloqui_con_analisi,
                                    )
                                    print(
                                        f"[OK] Eliminate {cursor.rowcount} tart_rilevazioni legate alle analisi"
                                    )
                                    eliminazioni_effettuate += max(0, int(cursor.rowcount or 0))
                                except Exception as e:
                                    print(f"[WARN] tart pre-analisi: {e}")
                            
                            # ✅ POI elimina le analisi (PRIMA dei colloqui per evitare problemi con foreign keys)
                            cursor.execute("DELETE FROM analisi WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} analisi")
                            
                            # ✅ INFINE resetta data_analisi per TUTTI i colloqui del paziente che avevano analisi
                            # (solo se i colloqui non sono stati eliminati)
                            if "colloqui" not in tipi_ordinati or tipi_ordinati.index("colloqui") > tipi_ordinati.index("analisi"):
                                if colloqui_con_analisi:
                                    placeholders = ','.join(['?'] * len(colloqui_con_analisi))
                                    cursor.execute(f'''
                                        UPDATE colloqui 
                                        SET data_analisi = NULL 
                                        WHERE id IN ({placeholders}) AND paziente_id = ?
                                    ''', colloqui_con_analisi + [paziente_id])
                                    rows_updated = cursor.rowcount
                                    print(f"[RESET] Resettato data_analisi per {rows_updated} colloqui")
                                else:
                                    # Resetta comunque data_analisi per tutti i colloqui del paziente (per sicurezza)
                                    cursor.execute('''
                                        UPDATE colloqui 
                                        SET data_analisi = NULL 
                                        WHERE paziente_id = ? AND data_analisi IS NOT NULL
                                    ''', (paziente_id,))
                                    rows_updated = cursor.rowcount
                                    if rows_updated > 0:
                                        print(f"[RESET] Resettato data_analisi per {rows_updated} colloqui (pulizia completa)")
                        
                        elif tipo == "followup":
                            # Elimina anche followup_pazienti e controlli_pazienti
                            try:
                                cursor.execute("DELETE FROM followup_pazienti WHERE paziente_id = ?", (paziente_id,))
                                print(f"[OK] Eliminati {cursor.rowcount} record da followup_pazienti")
                            except Exception as e:
                                print(f"[WARN] followup_pazienti: {e}")
                            
                            try:
                                cursor.execute("DELETE FROM controlli_pazienti WHERE paziente_id = ?", (paziente_id,))
                                print(f"[OK] Eliminati {cursor.rowcount} record da controlli_pazienti")
                            except Exception as e:
                                print(f"[WARN] controlli_pazienti: {e}")
                            
                            cursor.execute("DELETE FROM followup WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminati {cursor.rowcount} followup")
                        
                        elif tipo == "metriche":
                            cursor.execute("DELETE FROM metriche_monitoraggio WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} metriche")
                        
                        elif tipo == "referti_radiologici":
                            cursor.execute("DELETE FROM referti_radiologici WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminati {cursor.rowcount} referti radiologici")
                        
                        elif tipo == "metriche_ematochimiche":
                            # Le metriche ematochimiche sono in metriche_monitoraggio con tipo specifico
                            cursor.execute('''
                                DELETE FROM metriche_monitoraggio 
                                WHERE paziente_id = ? 
                                AND (tipo_metrica LIKE '%PCR%' OR tipo_metrica LIKE '%VES%' 
                                     OR tipo_metrica LIKE '%creatinina%' OR tipo_metrica LIKE '%eGFR%'
                                     OR tipo_metrica LIKE '%ALT%' OR tipo_metrica LIKE '%AST%'
                                     OR tipo_metrica LIKE '%bilirubina%' OR tipo_metrica LIKE '%glicemia%'
                                     OR tipo_metrica LIKE '%HbA1c%' OR tipo_metrica LIKE '%emoglobina%'
                                     OR tipo_metrica LIKE '%vitamina D%' OR tipo_metrica LIKE '%sodio%'
                                     OR tipo_metrica LIKE '%potassio%' OR tipo_metrica LIKE '%globuli bianchi%'
                                     OR tipo_metrica LIKE '%WBC%')
                            ''', (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} metriche ematochimiche")
                        
                        elif tipo == "tart_data":
                            # Elimina solo dati PTF (tipo_rilevazione = 'PTF')
                            cursor.execute("DELETE FROM tart_rilevazioni WHERE paziente_id = ? AND tipo_rilevazione = 'PTF'", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} rilevazioni TART (PTF)")
                        
                        elif tipo == "disfunzione_somatica_data":
                            # ✅ MIGLIORAMENTO: Elimina disfunzioni somatiche con match robusto (gestisce spazi e case)
                            cursor.execute("""
                                DELETE FROM tart_rilevazioni 
                                WHERE paziente_id = ? 
                                AND (tipo_rilevazione = 'Disfunzione_Somatica'
                                     OR LOWER(TRIM(COALESCE(tipo_rilevazione, ''))) = 'disfunzione_somatica'
                                     OR tipo_rilevazione LIKE '%Disfunzione%Somatica%')
                            """, (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} disfunzioni somatiche")
                        
                        elif tipo == "trigger_point_data":
                            # Elimina solo trigger points (tipo_rilevazione = 'Trigger_Point')
                            cursor.execute("DELETE FROM tart_rilevazioni WHERE paziente_id = ? AND tipo_rilevazione = 'Trigger_Point'", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminati {cursor.rowcount} trigger points")
                        
                        elif tipo == "myoton_data":
                            # ✅ Elimina prima myoton_sessioni, poi myoton_measurements
                            try:
                                cursor.execute("DELETE FROM myoton_sessioni WHERE paziente_id = ?", (paziente_id,))
                                print(f"[OK] Eliminate {cursor.rowcount} sessioni Myoton")
                            except Exception as e:
                                print(f"[WARN] myoton_sessioni: {e}")
                            
                            cursor.execute("DELETE FROM myoton_measurements WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminate {cursor.rowcount} misurazioni Myoton")
                        
                        elif tipo == "stabilometria_data":
                            # ✅ Usa il metodo specializzato che gestisce tutte le tabelle correlate
                            if hasattr(self.db, 'elimina_sessione_stabilometria_paziente'):
                                if self.db.elimina_sessione_stabilometria_paziente(paziente_id):
                                    eliminazioni_effettuate += 1
                                    print(f"[OK] Eliminati dati stabilometria (tutte le tabelle correlate)")
                            else:
                                # Fallback: elimina manualmente
                                try:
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
                                    cursor.execute("DELETE FROM stabilometria_sessioni WHERE paziente_id = ?", (paziente_id,))
                                    eliminazioni_effettuate += cursor.rowcount
                                    print(f"[OK] Eliminati {cursor.rowcount} sessioni stabilometria")
                                except Exception as e:
                                    print(f"[WARN] stabilometria: {e}")
                        
                        elif tipo == "hrv_data":
                            # ✅ Elimina tutte le tabelle HRV correlate
                            try:
                                cursor.execute("DELETE FROM hrv_report WHERE paziente_id = ?", (paziente_id,))
                                print(f"[OK] Eliminati {cursor.rowcount} report HRV")
                            except Exception as e:
                                print(f"[WARN] hrv_report: {e}")
                            
                            try:
                                cursor.execute("DELETE FROM hrv_sessioni WHERE paziente_id = ?", (paziente_id,))
                                print(f"[OK] Eliminate {cursor.rowcount} sessioni HRV")
                            except Exception as e:
                                print(f"[WARN] hrv_sessioni: {e}")
                            
                            cursor.execute("DELETE FROM hrv_data WHERE paziente_id = ?", (paziente_id,))
                            eliminazioni_effettuate += cursor.rowcount
                            print(f"[OK] Eliminati {cursor.rowcount} dati HRV")
                            
                    except Exception as e:
                        print(f"[WARN] Errore nell'eliminazione di {tipo}: {e}")
                        import traceback
                        traceback.print_exc()
                        errori_parziali.append(f"{tipo}: {e}")
                        # ✅ Continua con gli altri tipi anche se uno fallisce
                        # (alcune tabelle potrebbero non esistere)
                        continue
                
                # ✅ Commit finale: tutte le eliminazioni vengono applicate insieme in una transazione
                conn.commit()
                print(f"[OK] Commit completato: {eliminazioni_effettuate} eliminazioni effettuate")
                if errori_parziali and eliminazioni_effettuate <= 0:
                    return False, (
                        "Nessun dato eliminato. Dettagli: " + "; ".join(errori_parziali)
                    )
                if eliminazioni_effettuate <= 0:
                    return True, (
                        "Nessun record da eliminare per i tipi selezionati "
                        "(già assenti o filtro senza corrispondenze)."
                    )
                msg = f"Eliminati {eliminazioni_effettuate} record."
                if errori_parziali:
                    msg += " Avvisi: " + "; ".join(errori_parziali)
                return True, msg
                
        except Exception as e:
            print(f"[ERR] Errore generale eliminazione dati: {e}")
            import traceback
            traceback.print_exc()
            return False, str(e)

    def identifica_paziente_da_qr(self, qr_data, user_id=None, user_role=None, tipo_supervisore=None):
        """Identifica un paziente dai dati del QR code e verifica l'accesso"""
        try:
            # Recupera tipo_supervisore se non fornito e l'utente è supervisore
            if user_id and user_role == 'supervisore' and tipo_supervisore is None:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        tipo_supervisore = result[0]
            
            # Estrai il codice paziente dal QR data
            if 'data:image/png;base64,' in qr_data:
                # È un'immagine QR code, non possiamo decodificarla qui
                return {'trovato': False, 'errore': 'QR code image non supportato per decodifica'}
            else:
                # Presumiamo che sia il codice paziente diretto
                codice_paziente = qr_data.strip()
                paziente = self.get_paziente_by_id(codice_paziente)
                
                if paziente:
                    # Verifica accesso se user_id è fornito
                    if user_id:
                        if not self.verifica_accesso_paziente(codice_paziente, user_id, user_role, tipo_supervisore):
                            return {'trovato': False, 'errore': 'Non hai accesso a questo paziente'}
                    
                    return {
                        'trovato': True,
                        'paziente': {
                            'id': paziente['id'],
                            'data_primo_incontro': paziente.get('data_primo_incontro'),
                            'stato_trattamento': paziente.get('stato_trattamento', 'attivo')
                        }
                    }
                else:
                    return {'trovato': False, 'errore': 'Paziente non trovato'}
                    
        except Exception as e:
            self.logger.error(f"Errore nell'identificazione da QR: {e}")
            return {'trovato': False, 'errore': str(e)}

    def verifica_accesso_paziente(self, paziente_id, user_id, user_role=None, tipo_supervisore=None):
        """Verifica se un utente ha accesso a un paziente"""
        try:
            wr = str(user_role or "").strip().lower() or None
            # Normalizza tipo_supervisore: gestisce None e stringa vuota
            if tipo_supervisore:
                tipo_supervisore = str(tipo_supervisore).strip()
                if not tipo_supervisore:
                    tipo_supervisore = None
            else:
                tipo_supervisore = None
            
            paziente = self.get_paziente_by_id(paziente_id)
            if not paziente:
                return False
            
            # Admin e Consulente Clinico hanno accesso completo a tutti i pazienti
            # IMPORTANTE: Solo se tipo_supervisore è esattamente 'Consulente Clinico'
            # Se tipo_supervisore è None o vuoto, NON dare accesso completo
            if wr == 'admin':
                return True
            
            is_consulente_clinico = wr == "supervisore" and is_tipo_consulente_clinico(tipo_supervisore)
            if is_consulente_clinico:
                return True
            
            # I pazienti sintetici in Fase 1 sono accessibili a tutti (dati condivisi per test)
            dati_sintetici = paziente.get('dati_sintetici')
            if (dati_sintetici == 1 or dati_sintetici == '1' or dati_sintetici is True) and paziente.get('fase_progetto') == 'Fase 1':
                return True
            
            # Il terapista referente ha sempre accesso (confronto normalizzato: DB può restituire int o testo)
            if _stesso_user_id_db(paziente.get('terapista_referente_id'), user_id):
                return True
            
            # Verifica se l'utente è autorizzato
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                sup_seg = id_supervisore_terapista_per_segretaria_conn(conn, user_id)
                if sup_seg is not None and _stesso_user_id_db(
                    paziente.get("terapista_referente_id"), sup_seg
                ):
                    return True
                try:
                    from core.anagrafica_access_codici import norm_codice_paziente

                    pid_auth = norm_codice_paziente(paziente_id)
                except Exception:
                    pid_auth = str(paziente_id or "").strip()
                cursor.execute('''
                    SELECT COUNT(*) FROM pazienti_operatori_autorizzati
                    WHERE paziente_id = ? AND operatore_id = ?
                ''', (pid_auth, user_id))
                
                count = cursor.fetchone()[0]
                if count > 0:
                    return True
                
                # Supervisore non «Consulente Clinico»: accesso ai pazienti in cui referente è un operatore creato da questo profilo
                if wr == "supervisore" and not is_consulente_clinico:
                    terapista_id = paziente.get("terapista_referente_id")
                    if terapista_id:
                        cursor.execute(
                            """
                            SELECT COUNT(*) FROM utenti
                            WHERE id = ? AND creato_da = ?
                            """,
                            (terapista_id, user_id),
                        )
                        if cursor.fetchone()[0] > 0:
                            return True
                
                return False
        except Exception as e:
            self.logger.error(f"Errore nella verifica accesso: {e}")
            return False
    
    def aggiorna_paziente(self, paziente_id, dati_aggiornati):
        """Alias per modifica_paziente - per compatibilità"""
        return self.modifica_paziente(paziente_id, dati_aggiornati)

    def _init_pazienti_operatori_autorizzati_table(self):
        """Inizializza la tabella per gli operatori autorizzati ai pazienti"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS pazienti_operatori_autorizzati (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    operatore_id INTEGER NOT NULL,
                    autorizzato_da INTEGER,
                    data_autorizzazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    permessi_anagrafici INTEGER DEFAULT 0,
                    permessi_soap INTEGER DEFAULT 0,
                    permessi_metriche INTEGER DEFAULT 0,
                    permessi_strumentali INTEGER DEFAULT 0,
                    permessi_followup INTEGER DEFAULT 0,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id),
                    FOREIGN KEY (operatore_id) REFERENCES utenti(id),
                    UNIQUE(paziente_id, operatore_id)
                )
            ''')
            conn.commit()
    
    def get_operatori_autorizzati(self, paziente_id):
        """Ottiene la lista degli operatori autorizzati per un paziente"""
        try:
            # Inizializza la tabella se non esiste
            self._init_pazienti_operatori_autorizzati_table()
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT 
                        poa.operatore_id,
                        poa.data_autorizzazione,
                        poa.permessi_anagrafici,
                        poa.permessi_soap,
                        poa.permessi_metriche,
                        poa.permessi_strumentali,
                        poa.permessi_followup,
                        u.username,
                        u.struttura as nome_studio
                    FROM pazienti_operatori_autorizzati poa
                    JOIN utenti u ON poa.operatore_id = u.id
                    WHERE poa.paziente_id = ?
                    ORDER BY poa.data_autorizzazione DESC
                ''', (paziente_id,))
                
                rows = cursor.fetchall()
                operatori = []
                for row in rows:
                    operatori.append({
                        'operatore_id': row[0],
                        'data_autorizzazione': row[1],
                        'permessi': {
                            'anagrafici': bool(row[2]),
                            'soap': bool(row[3]),
                            'metriche': bool(row[4]),
                            'strumentali': bool(row[5]),
                            'followup': bool(row[6])
                        },
                        'username': row[7],
                        'nome_studio': row[8]
                    })
                return operatori
        except Exception as e:
            print(f"Errore nel recupero operatori autorizzati: {e}")
            return []
    
    def aggiungi_operatore_autorizzato(self, paziente_id, operatore_id, autorizzato_da, permessi):
        """Aggiunge un operatore autorizzato a un paziente"""
        try:
            # Inizializza la tabella se non esiste
            self._init_pazienti_operatori_autorizzati_table()
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                # Segreteria (operatore + solo App Anagrafica): autorizzato_da deve coincidere con il supervisore creatore
                cursor.execute(
                    '''
                    SELECT ruolo, COALESCE(app_access, 'clinica'), creato_da
                    FROM utenti WHERE id = ?
                    ''',
                    (operatore_id,),
                )
                op_row = cursor.fetchone()
                if op_row:
                    _ruolo, app_acc, creato_da_op = op_row
                    if (
                        _ruolo == 'operatore'
                        and (app_acc or '').strip().lower() == 'anagrafica'
                        and creato_da_op is not None
                        and int(autorizzato_da) != int(creato_da_op)
                    ):
                        return False
                
                cursor.execute('''
                    INSERT OR REPLACE INTO pazienti_operatori_autorizzati
                    (paziente_id, operatore_id, autorizzato_da, 
                     permessi_anagrafici, permessi_soap, permessi_metriche, 
                     permessi_strumentali, permessi_followup)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id,
                    operatore_id,
                    autorizzato_da,
                    permessi.get('anagrafici', 0),
                    permessi.get('soap', 0),
                    permessi.get('metriche', 0),
                    permessi.get('strumentali', 0),
                    permessi.get('followup', 0)
                ))
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'aggiunta operatore autorizzato: {e}")
            return False
    
    def rimuovi_operatore_autorizzato(self, paziente_id, operatore_id):
        """Rimuove l'autorizzazione di un operatore per un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    DELETE FROM pazienti_operatori_autorizzati
                    WHERE paziente_id = ? AND operatore_id = ?
                ''', (paziente_id, operatore_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Errore nella rimozione operatore autorizzato: {e}")
            return False
    
    def get_user_studio_name(self, user_id):
        """Ottiene il nome dello studio (struttura) di un utente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT struttura FROM utenti WHERE id = ?', (user_id,))
                result = cursor.fetchone()
                return result[0] if result and result[0] else None
        except Exception as e:
            print(f"Errore nel recupero nome studio: {e}")
            return None
    
    def verifica_stessa_struttura(self, user_id1, user_id2):
        """Verifica se due utenti appartengono alla stessa struttura"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT u1.struttura, u2.struttura
                    FROM utenti u1, utenti u2
                    WHERE u1.id = ? AND u2.id = ?
                ''', (user_id1, user_id2))
                result = cursor.fetchone()
                if result and result[0] and result[1]:
                    return result[0] == result[1]
                return False
        except Exception as e:
            print(f"Errore nella verifica stessa struttura: {e}")
            return False
    
    def aggiorna_permessi_operatore(self, paziente_id, operatore_id, permessi):
        """Aggiorna i permessi di un operatore per un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE pazienti_operatori_autorizzati
                    SET permessi_anagrafici = ?,
                        permessi_soap = ?,
                        permessi_metriche = ?,
                        permessi_strumentali = ?,
                        permessi_followup = ?
                    WHERE paziente_id = ? AND operatore_id = ?
                ''', (
                    permessi.get('anagrafici', 0),
                    permessi.get('soap', 0),
                    permessi.get('metriche', 0),
                    permessi.get('strumentali', 0),
                    permessi.get('followup', 0),
                    paziente_id,
                    operatore_id
                ))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"Errore nell'aggiornamento permessi: {e}")
            return False
    
    def get_statistiche_paziente(self, paziente_id):
        """Ottiene statistiche complete del paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                statistiche = {}
                
                # Conteggio colloqui
                cursor.execute('SELECT COUNT(*) FROM colloqui WHERE paziente_id = ?', (paziente_id,))
                statistiche['numero_colloqui'] = cursor.fetchone()[0]
                
                # Conteggio analisi
                cursor.execute('SELECT COUNT(*) FROM analisi WHERE paziente_id = ?', (paziente_id,))
                statistiche['numero_analisi'] = cursor.fetchone()[0]
                
                # Conteggio follow-up
                cursor.execute('SELECT COUNT(*) FROM followup WHERE paziente_id = ?', (paziente_id,))
                statistiche['numero_followup'] = cursor.fetchone()[0]
                
                # Data primo colloquio
                cursor.execute('SELECT MIN(data_colloquio) FROM colloqui WHERE paziente_id = ?', (paziente_id,))
                statistiche['data_primo_colloquio'] = cursor.fetchone()[0]
                
                # Data ultimo colloquio
                cursor.execute('SELECT MAX(data_colloquio) FROM colloqui WHERE paziente_id = ?', (paziente_id,))
                statistiche['data_ultimo_colloquio'] = cursor.fetchone()[0]
                
                return statistiche
                
        except Exception as e:
            print(f"Errore nel recupero statistiche: {e}")
            return {}
