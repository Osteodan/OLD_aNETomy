"""
Modulo per gestione dati anagrafici pazienti
App Anagrafica Separata - Collegamento con AIClinic tramite codice_paziente
"""

from datetime import datetime
from typing import Dict, List, Optional, Tuple
from core.logger import get_logger
from core.validators import InputValidator
import re
import sqlite3
from datetime import date


class AnagraficaModel:
    """
    Gestione dati anagrafici e identificativi dei pazienti
    
    Questa classe gestisce i dati identificativi separatamente dall'app clinica,
    mantenendo il collegamento tramite codice_paziente (P-XXXXXX)
    """
    
    def __init__(self, db_manager):
        self.db = db_manager
        self.logger = get_logger('anetomy.anagrafica')
        self._init_anagrafica_tables()
    
    def _init_anagrafica_tables(self):
        """Inizializza tabelle per dati anagrafici"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Tabella principale anagrafica
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS pazienti_anagrafica (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT UNIQUE NOT NULL,
                    nome TEXT,
                    cognome TEXT,
                    nickname TEXT,
                    codice_fiscale TEXT UNIQUE,
                    partita_iva TEXT,
                    data_nascita DATE,
                    luogo_nascita TEXT,
                    citta_residenza TEXT,
                    indirizzo_completo TEXT,
                    cap TEXT,
                    provincia TEXT,
                    telefono TEXT,
                    telefono_alternativo TEXT,
                    email TEXT,
                    pec TEXT,
                    data_registrazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_ultimo_aggiornamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    creato_da INTEGER,
                    note_anagrafiche TEXT,
                    -- Consensi
                    consenso_trattamento_dati BOOLEAN DEFAULT 0,
                    data_consenso_trattamento DATE,
                    consenso_marketing BOOLEAN DEFAULT 0,
                    data_consenso_marketing DATE,
                    consenso_ricerca_ai BOOLEAN DEFAULT 0,
                    data_consenso_ricerca_ai DATE,
                    consenso_fatturazione_ts_fse BOOLEAN DEFAULT 0,
                    data_consenso_fatturazione_ts_fse DATE,
                    consenso_prestazioni_cliniche_pagante BOOLEAN DEFAULT 0,
                    data_consenso_prestazioni_cliniche_pagante DATE,
                    -- Fatturazione
                    modalita_fatturazione TEXT,
                    codice_assicurazione TEXT,
                    -- Soft delete
                    data_eliminazione TIMESTAMP,
                    eliminato_da INTEGER,
                    motivo_eliminazione TEXT
                )
            ''')
            
            # Indici per performance
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_codice_paziente 
                ON pazienti_anagrafica(codice_paziente)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_codice_fiscale 
                ON pazienti_anagrafica(codice_fiscale)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_nome_cognome 
                ON pazienti_anagrafica(nome, cognome)
            ''')
            
            # Migration: aggiungi colonne consenso ricerca/AI se non esistono (tabella già presente)
            cursor.execute("PRAGMA table_info(pazienti_anagrafica)")
            colonne = [row[1] for row in cursor.fetchall()]
            if 'consenso_ricerca_ai' not in colonne:
                cursor.execute('ALTER TABLE pazienti_anagrafica ADD COLUMN consenso_ricerca_ai BOOLEAN DEFAULT 0')
            if 'data_consenso_ricerca_ai' not in colonne:
                cursor.execute('ALTER TABLE pazienti_anagrafica ADD COLUMN data_consenso_ricerca_ai DATE')
            if 'consenso_fatturazione_ts_fse' not in colonne:
                cursor.execute(
                    'ALTER TABLE pazienti_anagrafica ADD COLUMN consenso_fatturazione_ts_fse BOOLEAN DEFAULT 0'
                )
            if 'data_consenso_fatturazione_ts_fse' not in colonne:
                cursor.execute(
                    'ALTER TABLE pazienti_anagrafica ADD COLUMN data_consenso_fatturazione_ts_fse DATE'
                )
            if 'consenso_prestazioni_cliniche_pagante' not in colonne:
                cursor.execute(
                    'ALTER TABLE pazienti_anagrafica ADD COLUMN consenso_prestazioni_cliniche_pagante BOOLEAN DEFAULT 0'
                )
            if 'data_consenso_prestazioni_cliniche_pagante' not in colonne:
                cursor.execute(
                    'ALTER TABLE pazienti_anagrafica ADD COLUMN data_consenso_prestazioni_cliniche_pagante DATE'
                )
            if 'nickname' not in colonne:
                cursor.execute('ALTER TABLE pazienti_anagrafica ADD COLUMN nickname TEXT')
            cursor.execute(
                'CREATE INDEX IF NOT EXISTS idx_nickname ON pazienti_anagrafica(nickname)'
            )
            conn.commit()

            # Tabella firme consensi (firma digitale da portale paziente)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS consensi_firma (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    data_firma TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    firma_base64 TEXT NOT NULL,
                    ip_address TEXT,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti_anagrafica(codice_paziente)
                )
            ''')
            conn.commit()
            
            # Tabella contatti multipli
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS contatti_paziente (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    tipo_contatto TEXT NOT NULL,
                    valore TEXT NOT NULL,
                    principale BOOLEAN DEFAULT 0,
                    note TEXT,
                    data_inserimento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti_anagrafica(codice_paziente)
                )
            ''')
            
            # Tabella fatture
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS fatture_paziente (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    numero_fattura TEXT UNIQUE NOT NULL,
                    data_fattura DATE NOT NULL,
                    importo REAL NOT NULL,
                    iva REAL DEFAULT 0,
                    totale REAL NOT NULL,
                    descrizione TEXT,
                    stato TEXT DEFAULT 'emessa',
                    data_pagamento DATE,
                    metodo_pagamento TEXT,
                    file_path TEXT,
                    opposizione_ts INTEGER DEFAULT 0,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    creato_da INTEGER,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti_anagrafica(codice_paziente)
                )
            ''')
            try:
                cursor.execute("PRAGMA table_info(fatture_paziente)")
                cols_fp = [row[1] for row in cursor.fetchall()]
                if cols_fp and "opposizione_ts" not in cols_fp:
                    cursor.execute(
                        "ALTER TABLE fatture_paziente ADD COLUMN opposizione_ts INTEGER DEFAULT 0"
                    )
            except Exception:
                pass
            
            # Tabella referti
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS referti_paziente (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    tipo_referto TEXT NOT NULL,
                    data_referto DATE NOT NULL,
                    descrizione TEXT,
                    file_path TEXT,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    creato_da INTEGER,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti_anagrafica(codice_paziente)
                )
            ''')

            # Tabella invii Sistema TS (spese sanitarie) — coda operativa
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS ts_queue_spese (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    fattura_id INTEGER,
                    numero_documento TEXT,
                    data_documento DATE NOT NULL,
                    importo REAL NOT NULL,
                    pagamento_tracciato BOOLEAN DEFAULT 1,
                    opposizione BOOLEAN DEFAULT 0,
                    tipo_spesa TEXT DEFAULT 'SR',
                    flag_tipo_spesa TEXT,
                    natura_iva TEXT,
                    aliquota_iva TEXT,
                    dispositivo INTEGER DEFAULT 1,
                    protocollo TEXT,
                    stato TEXT DEFAULT 'DA_INVIARE',
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_invio TIMESTAMP,
                    esito TEXT,
                    note TEXT,
                    ricevuta_file_path TEXT,
                    FOREIGN KEY (codice_paziente) REFERENCES pazienti_anagrafica(codice_paziente),
                    FOREIGN KEY (fattura_id) REFERENCES fatture_paziente(id)
                )
                """
            )
            # Migration: se la tabella esiste già, aggiungi le nuove colonne (ts_queue_spese)
            try:
                cursor.execute("PRAGMA table_info(ts_queue_spese)")
                cols_ts = [row[1] for row in cursor.fetchall()]
                mig_cols = [
                    ("tipo_spesa", "TEXT DEFAULT 'SR'"),
                    ("flag_tipo_spesa", "TEXT"),
                    ("natura_iva", "TEXT"),
                    ("aliquota_iva", "TEXT"),
                    ("dispositivo", "INTEGER DEFAULT 1"),
                    ("protocollo", "TEXT"),
                    ("ricevuta_file_path", "TEXT"),
                ]
                for (cname, cdef) in mig_cols:
                    if cname not in cols_ts:
                        cursor.execute(f"ALTER TABLE ts_queue_spese ADD COLUMN {cname} {cdef}")
            except Exception:
                pass
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_ts_queue_stato_data
                ON ts_queue_spese(stato, date(data_documento))
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_ts_queue_codice
                ON ts_queue_spese(codice_paziente, date(data_documento))
                """
            )
            
            conn.commit()
            self.logger.log_info("Tabelle anagrafica inizializzate")

    def upsert_ts_from_fattura(
        self,
        fattura_id: int,
        pagamento_tracciato: bool = True,
        opposizione: bool = False,
        tipo_spesa: str = "SR",
        natura_iva: Optional[str] = "N2.2",
        dispositivo: int = 1,
        creato_da: Optional[int] = None,
    ) -> bool:
        """Crea (se manca) una riga TS collegata a una fattura. Idempotente per fattura_id."""
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT id, codice_paziente, numero_fattura, data_fattura, totale
                    FROM fatture_paziente
                    WHERE id = ?
                    """,
                    (int(fattura_id),),
                )
                f = cur.fetchone()
                if not f:
                    return False
                _, codice_paziente, numero, data_doc, totale = f
                # Se già presente per quella fattura, aggiorna solo flag e lascia stato invariato
                cur.execute("SELECT id FROM ts_queue_spese WHERE fattura_id = ?", (int(fattura_id),))
                existing = cur.fetchone()
                if existing:
                    cur.execute(
                        """
                        UPDATE ts_queue_spese
                        SET pagamento_tracciato = ?, opposizione = ?, tipo_spesa = ?, natura_iva = ?, dispositivo = ?
                        WHERE fattura_id = ?
                        """,
                        (
                            1 if pagamento_tracciato else 0,
                            1 if opposizione else 0,
                            (tipo_spesa or "SR").strip() or "SR",
                            (natura_iva or "").strip() or None,
                            int(dispositivo or 1),
                            int(fattura_id),
                        ),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO ts_queue_spese
                        (codice_paziente, fattura_id, numero_documento, data_documento, importo,
                         pagamento_tracciato, opposizione, tipo_spesa, natura_iva, dispositivo, stato)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'DA_INVIARE')
                        """,
                        (
                            codice_paziente,
                            int(fattura_id),
                            numero,
                            data_doc,
                            float(totale),
                            1 if pagamento_tracciato else 0,
                            1 if opposizione else 0,
                            (tipo_spesa or "SR").strip() or "SR",
                            (natura_iva or "").strip() or None,
                            int(dispositivo or 1),
                        ),
                    )
                cur.execute(
                    "UPDATE fatture_paziente SET opposizione_ts = ? WHERE id = ?",
                    (1 if opposizione else 0, int(fattura_id)),
                )
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action="upsert_ts_from_fattura", user_id=creato_da)
            return False

    def list_ts_queue(self, stati: Optional[List[str]] = None, limit: int = 500):
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                if stati:
                    ph = ",".join(["?"] * len(stati))
                    cur.execute(
                        f"""
                        SELECT id, codice_paziente, fattura_id, numero_documento, data_documento, importo,
                               pagamento_tracciato, opposizione, tipo_spesa, natura_iva, aliquota_iva, dispositivo,
                               protocollo, stato, data_creazione, data_invio, esito, note, ricevuta_file_path
                        FROM ts_queue_spese
                        WHERE stato IN ({ph})
                        ORDER BY date(data_documento) DESC, datetime(data_creazione) DESC
                        LIMIT ?
                        """,
                        (*stati, int(limit)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, codice_paziente, fattura_id, numero_documento, data_documento, importo,
                               pagamento_tracciato, opposizione, tipo_spesa, natura_iva, aliquota_iva, dispositivo,
                               protocollo, stato, data_creazione, data_invio, esito, note, ricevuta_file_path
                        FROM ts_queue_spese
                        ORDER BY date(data_documento) DESC, datetime(data_creazione) DESC
                        LIMIT ?
                        """,
                        (int(limit),),
                    )
                return cur.fetchall()
        except Exception:
            return []

    def list_ts_queue_paziente(self, codice_paziente: str, limit: int = 200):
        """Righe coda Sistema TS per un singolo paziente (tracciamento invii 730/spese)."""
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT id, fattura_id, numero_documento, data_documento, importo,
                           pagamento_tracciato, opposizione, tipo_spesa, natura_iva, dispositivo,
                           protocollo, stato, data_creazione, data_invio, esito, note, ricevuta_file_path
                    FROM ts_queue_spese
                    WHERE codice_paziente = ?
                    ORDER BY date(data_documento) DESC, datetime(data_creazione) DESC
                    LIMIT ?
                    """,
                    (codice_paziente, int(limit)),
                )
                return cur.fetchall()
        except Exception:
            return []

    def save_ts_ricevuta_file(
        self,
        ts_id: int,
        codice_paziente: str,
        file_bytes: bytes,
        original_name: str,
    ) -> Optional[str]:
        """Salva ricevuta/screenshot portale TS; restituisce path assoluto."""
        try:
            from pathlib import Path

            from core.config import Config

            base = Path(Config.ANAGRAFICA_DB_PATH).parent
            safe_cod = (codice_paziente or "_anon").strip() or "_anon"
            out_dir = base / "ts_ricevute" / safe_cod
            out_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(original_name or "").suffix.lower()
            if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
                ext = ".pdf"
            fn = f"ts_{int(ts_id)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            path = out_dir / fn
            path.write_bytes(file_bytes)
            return str(path.resolve())
        except Exception as e:
            self.logger.log_error(error=e, action="save_ts_ricevuta_file", user_id=None)
            return None

    def save_ts_ricevuta_file_bulk(self, file_bytes: bytes, original_name: str) -> Optional[str]:
        """Ricevuta unica per marcatura INVIATO in blocco (path condiviso tra le righe)."""
        try:
            from pathlib import Path

            from core.config import Config

            base = Path(Config.ANAGRAFICA_DB_PATH).parent
            out_dir = base / "ts_ricevute" / "_bulk"
            out_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(original_name or "").suffix.lower()
            if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
                ext = ".pdf"
            fn = f"bulk_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            path = out_dir / fn
            path.write_bytes(file_bytes)
            return str(path.resolve())
        except Exception as e:
            self.logger.log_error(error=e, action="save_ts_ricevuta_file_bulk", user_id=None)
            return None

    def save_fse_ricevuta_file(
        self,
        fse_id: int,
        codice_paziente: str,
        file_bytes: bytes,
        original_name: str,
    ) -> Optional[str]:
        """Salva ricevuta invio portale FSE; restituisce path assoluto."""
        try:
            from pathlib import Path

            from core.config import Config

            base = Path(Config.ANAGRAFICA_DB_PATH).parent
            safe_cod = (codice_paziente or "_anon").strip() or "_anon"
            out_dir = base / "fse_ricevute" / safe_cod
            out_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(original_name or "").suffix.lower()
            if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
                ext = ".pdf"
            fn = f"fse_{int(fse_id)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            path = out_dir / fn
            path.write_bytes(file_bytes)
            return str(path.resolve())
        except Exception as e:
            self.logger.log_error(error=e, action="save_fse_ricevuta_file", user_id=None)
            return None

    def save_fse_ricevuta_file_bulk(self, file_bytes: bytes, original_name: str) -> Optional[str]:
        """Ricevuta unica per marcatura INVIATO_MANUALE in blocco."""
        try:
            from pathlib import Path

            from core.config import Config

            base = Path(Config.ANAGRAFICA_DB_PATH).parent
            out_dir = base / "fse_ricevute" / "_bulk"
            out_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(original_name or "").suffix.lower()
            if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"):
                ext = ".pdf"
            fn = f"bulk_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}"
            path = out_dir / fn
            path.write_bytes(file_bytes)
            return str(path.resolve())
        except Exception as e:
            self.logger.log_error(error=e, action="save_fse_ricevuta_file_bulk", user_id=None)
            return None

    def mark_ts_status(
        self,
        ts_id: int,
        stato: str,
        esito: Optional[str] = None,
        note: Optional[str] = None,
        protocollo: Optional[str] = None,
        ricevuta_file_path: Optional[str] = None,
    ) -> bool:
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                if stato == "INVIATO":
                    if ricevuta_file_path is not None:
                        cur.execute(
                            """
                            UPDATE ts_queue_spese
                            SET stato = ?,
                                data_invio = CURRENT_TIMESTAMP,
                                esito = COALESCE(?, esito),
                                note = COALESCE(?, note),
                                protocollo = COALESCE(?, protocollo),
                                ricevuta_file_path = ?
                            WHERE id = ?
                            """,
                            (stato, esito, note, protocollo, ricevuta_file_path, int(ts_id)),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE ts_queue_spese
                            SET stato = ?,
                                data_invio = CURRENT_TIMESTAMP,
                                esito = COALESCE(?, esito),
                                note = COALESCE(?, note),
                                protocollo = COALESCE(?, protocollo)
                            WHERE id = ?
                            """,
                            (stato, esito, note, protocollo, int(ts_id)),
                        )
                else:
                    if ricevuta_file_path is not None:
                        cur.execute(
                            """
                            UPDATE ts_queue_spese
                            SET stato = ?,
                                esito = COALESCE(?, esito),
                                note = COALESCE(?, note),
                                protocollo = COALESCE(?, protocollo),
                                ricevuta_file_path = ?
                            WHERE id = ?
                            """,
                            (stato, esito, note, protocollo, ricevuta_file_path, int(ts_id)),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE ts_queue_spese
                            SET stato = ?,
                                esito = COALESCE(?, esito),
                                note = COALESCE(?, note),
                                protocollo = COALESCE(?, protocollo)
                            WHERE id = ?
                            """,
                            (stato, esito, note, protocollo, int(ts_id)),
                        )
                conn.commit()
            return True
        except Exception:
            return False

    def get_next_numero_fattura(self, year: Optional[int] = None) -> str:
        """
        Numero fattura semplice e modificabile: YYYY-0001, YYYY-0002, ...
        (il formato può essere cambiato manualmente dall'operatore prima di salvare).
        """
        year = int(year or date.today().year)
        prefix = f"{year}-"
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT numero_fattura FROM fatture_paziente WHERE numero_fattura LIKE ? ORDER BY numero_fattura DESC LIMIT 1",
                    (f"{prefix}%",),
                )
                row = cur.fetchone()
            if not row or not row[0]:
                return f"{prefix}0001"
            last = str(row[0])
            try:
                seq = int(last.split(prefix, 1)[1])
            except Exception:
                seq = 0
            return f"{prefix}{seq + 1:04d}"
        except Exception:
            return f"{prefix}0001"

    def crea_fattura(
        self,
        codice_paziente: str,
        numero_fattura: str,
        data_fattura: str,
        importo: float,
        iva: float,
        totale: float,
        descrizione: str = "",
        metodo_pagamento: str = "",
        file_path: Optional[str] = None,
        creato_da: Optional[int] = None,
        opposizione_ts: bool = False,
    ) -> bool:
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO fatture_paziente
                    (codice_paziente, numero_fattura, data_fattura, importo, iva, totale, descrizione,
                     metodo_pagamento, file_path, creato_da, opposizione_ts)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        codice_paziente,
                        numero_fattura,
                        data_fattura,
                        float(importo),
                        float(iva),
                        float(totale),
                        descrizione or None,
                        metodo_pagamento or None,
                        file_path,
                        creato_da,
                        1 if opposizione_ts else 0,
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="crea_fattura",
                user_id=creato_da,
                context={"codice_paziente": codice_paziente, "numero_fattura": numero_fattura},
            )
            return False

    def list_fatture(self, codice_paziente: Optional[str] = None, limit: int = 200):
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                if codice_paziente:
                    cur.execute(
                        """
                        SELECT id, codice_paziente, numero_fattura, data_fattura, importo, iva, totale,
                               descrizione, stato, data_pagamento, metodo_pagamento, file_path, opposizione_ts, data_creazione
                        FROM fatture_paziente
                        WHERE codice_paziente = ?
                        ORDER BY date(data_fattura) DESC, datetime(data_creazione) DESC
                        LIMIT ?
                        """,
                        (codice_paziente, int(limit)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, codice_paziente, numero_fattura, data_fattura, importo, iva, totale,
                               descrizione, stato, data_pagamento, metodo_pagamento, file_path, opposizione_ts, data_creazione
                        FROM fatture_paziente
                        ORDER BY date(data_fattura) DESC, datetime(data_creazione) DESC
                        LIMIT ?
                        """,
                        (int(limit),),
                    )
                return cur.fetchall()
        except Exception:
            return []
    
    def crea_paziente_anagrafico(
        self, codice_paziente: str, dati_anagrafici: Dict, user_id: Optional[int] = None
    ) -> Tuple[bool, str]:
        """
        Crea record anagrafico collegato al codice paziente.

        Returns:
            (True, "") se ok; (False, messaggio) con testo da mostrare in UI (italiano).
        """
        try:
            # Validazione codice paziente
            if not self._valida_codice_paziente(codice_paziente):
                self.logger.log_warning(
                    message=f"Codice paziente non valido: {codice_paziente}",
                    action='create_anagrafica',
                    user_id=user_id
                )
                return False, "Codice paziente non valido. Usa il formato P-XXXXXX."

            # Verifica che non esista già
            if self.get_paziente_by_codice(codice_paziente):
                self.logger.log_warning(
                    message=f"Paziente anagrafico già esistente: {codice_paziente}",
                    action='create_anagrafica',
                    user_id=user_id
                )
                return False, f"Scheda anagrafica già presente per il codice {codice_paziente}."
            
            dati = {**dati_anagrafici}
            dati["codice_fiscale"] = self._normalizza_codice_fiscale_db(dati.get("codice_fiscale"))

            # Validazione dati
            errori = self._valida_dati_anagrafici(dati)
            if errori:
                self.logger.log_warning(
                    message="Validazione dati anagrafici fallita",
                    action='create_anagrafica',
                    user_id=user_id,
                    details={'errori': errori}
                )
                return False, "Dati non validi: " + "; ".join(errori)

            cf_ins = dati.get("codice_fiscale")
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()

                if cf_ins:
                    ok_cf, msg_cf = self._assicura_codice_fiscale_disponibile(
                        cursor, cf_ins, codice_paziente, user_id, action="create_anagrafica"
                    )
                    if not ok_cf:
                        conn.rollback()
                        return False, msg_cf or "Codice fiscale non utilizzabile."
                
                cursor.execute('''
                    INSERT INTO pazienti_anagrafica 
                    (codice_paziente, nome, cognome, nickname, codice_fiscale, partita_iva,
                     data_nascita, luogo_nascita, citta_residenza, indirizzo_completo,
                     cap, provincia, telefono, telefono_alternativo, email, pec,
                     consenso_trattamento_dati, data_consenso_trattamento,
                     consenso_marketing, data_consenso_marketing,
                     consenso_ricerca_ai, data_consenso_ricerca_ai,
                     modalita_fatturazione, codice_assicurazione,
                     note_anagrafiche, creato_da)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    codice_paziente,
                    dati.get('nome'),
                    dati.get('cognome'),
                    (dati.get('nickname') or '').strip() or None,
                    cf_ins,
                    dati.get('partita_iva'),
                    dati.get('data_nascita'),
                    dati.get('luogo_nascita'),
                    dati.get('citta_residenza'),
                    dati.get('indirizzo_completo'),
                    dati.get('cap'),
                    dati.get('provincia'),
                    dati.get('telefono'),
                    dati.get('telefono_alternativo'),
                    dati.get('email'),
                    dati.get('pec'),
                    dati.get('consenso_trattamento_dati', False),
                    dati.get('data_consenso_trattamento'),
                    dati.get('consenso_marketing', False),
                    dati.get('data_consenso_marketing'),
                    0,
                    dati.get('data_consenso_ricerca_ai'),
                    dati.get('modalita_fatturazione'),
                    dati.get('codice_assicurazione'),
                    dati.get('note_anagrafiche'),
                    user_id
                ))
                
                conn.commit()
            
            self.logger.log_action(
                message=f"Paziente anagrafico creato: {codice_paziente}",
                action='create_anagrafica',
                user_id=user_id,
                paziente_id=codice_paziente,
                details={
                    'nome': dati.get('nome'),
                    'cognome': dati.get('cognome'),
                    'nickname': dati.get('nickname'),
                }
            )

            # Sync età → App Clinica (da data di nascita)
            if dati.get("data_nascita"):
                try:
                    from core.config import Config
                    from services.anagrafica_bridge import AnagraficaBridge

                    AnagraficaBridge(
                        db_clinica_path=Config.DB_PATH,
                        db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
                        api_url=None,
                    ).sync_eta_clinica_da_data_nascita(
                        codice_paziente, data_nascita=dati.get("data_nascita")
                    )
                except Exception:
                    pass
            
            return True, ""

        except sqlite3.IntegrityError as e:
            if "codice_fiscale" in str(e).lower():
                msg = (
                    "Codice fiscale già presente in archivio (vincolo univoco). "
                    "Verifica in anagrafica o usa un CF diverso."
                )
                self.logger.log_warning(
                    message=msg,
                    action="create_anagrafica",
                    user_id=user_id,
                    details={"codice_paziente": codice_paziente, "integrity": str(e)},
                )
                return False, msg
            self.logger.log_error(
                error=e,
                action="create_anagrafica",
                user_id=user_id,
                context={"codice_paziente": codice_paziente},
            )
            return False, "Errore di salvataggio su database. Riprova o contatta il supporto."

        except Exception as e:
            self.logger.log_error(
                error=e,
                action='create_anagrafica',
                user_id=user_id,
                context={'codice_paziente': codice_paziente}
            )
            return False, "Errore imprevisto durante la creazione dell'anagrafica."

    def get_paziente_by_codice(self, codice_paziente: str) -> Optional[Dict]:
        """
        Recupera dati anagrafici per codice paziente
        
        Args:
            codice_paziente: Codice paziente (P-XXXXXX)
        
        Returns:
            Dict con dati anagrafici o None se non trovato
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT 
                        id, codice_paziente, nome, cognome, nickname, codice_fiscale, partita_iva,
                        data_nascita, luogo_nascita, citta_residenza, indirizzo_completo,
                        cap, provincia, telefono, telefono_alternativo, email, pec,
                        data_registrazione, data_ultimo_aggiornamento,
                        consenso_trattamento_dati, data_consenso_trattamento,
                        consenso_marketing, data_consenso_marketing,
                        consenso_ricerca_ai, data_consenso_ricerca_ai,
                        consenso_fatturazione_ts_fse, data_consenso_fatturazione_ts_fse,
                        consenso_prestazioni_cliniche_pagante, data_consenso_prestazioni_cliniche_pagante,
                        modalita_fatturazione, codice_assicurazione,
                        note_anagrafiche
                    FROM pazienti_anagrafica
                    WHERE codice_paziente = ? AND data_eliminazione IS NULL
                ''', (codice_paziente,))
                
                row = cursor.fetchone()
                if row:
                    columns = [
                        'id', 'codice_paziente', 'nome', 'cognome', 'nickname', 'codice_fiscale', 'partita_iva',
                        'data_nascita', 'luogo_nascita', 'citta_residenza', 'indirizzo_completo',
                        'cap', 'provincia', 'telefono', 'telefono_alternativo', 'email', 'pec',
                        'data_registrazione', 'data_ultimo_aggiornamento',
                        'consenso_trattamento_dati', 'data_consenso_trattamento',
                        'consenso_marketing', 'data_consenso_marketing',
                        'consenso_ricerca_ai', 'data_consenso_ricerca_ai',
                        'consenso_fatturazione_ts_fse', 'data_consenso_fatturazione_ts_fse',
                        'consenso_prestazioni_cliniche_pagante', 'data_consenso_prestazioni_cliniche_pagante',
                        'modalita_fatturazione', 'codice_assicurazione',
                        'note_anagrafiche'
                    ]
                    return dict(zip(columns, row))
                
                return None
                
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_anagrafica',
                context={'codice_paziente': codice_paziente}
            )
            return None
    
    def cerca_paziente(self, nome: Optional[str] = None, cognome: Optional[str] = None,
                       codice_fiscale: Optional[str] = None, telefono: Optional[str] = None,
                       email: Optional[str] = None, nickname: Optional[str] = None,
                       limit: int = 20) -> List[Dict]:
        """
        Cerca paziente per dati identificativi
        
        Args:
            nome: Nome paziente (parziale)
            cognome: Cognome paziente (parziale)
            codice_fiscale: Codice fiscale esatto
            telefono: Numero telefono (parziale)
            email: Email (parziale)
            nickname: Nickname / soprannome (parziale)
            limit: Numero massimo risultati
        
        Returns:
            Lista di dizionari con dati anagrafici
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                conditions = []
                params = []
                
                if nome:
                    conditions.append("nome LIKE ?")
                    params.append(f'%{nome}%')
                
                if cognome:
                    conditions.append("cognome LIKE ?")
                    params.append(f'%{cognome}%')

                if nickname:
                    conditions.append("nickname LIKE ?")
                    params.append(f'%{nickname}%')
                
                if codice_fiscale:
                    conditions.append("codice_fiscale = ?")
                    params.append(codice_fiscale)
                
                if telefono:
                    conditions.append("(telefono LIKE ? OR telefono_alternativo LIKE ?)")
                    params.append(f'%{telefono}%')
                    params.append(f'%{telefono}%')
                
                if email:
                    conditions.append("email LIKE ?")
                    params.append(f'%{email}%')
                
                if not conditions:
                    return []
                
                where_clause = " AND ".join(conditions)
                where_clause += " AND data_eliminazione IS NULL"
                
                query = f'''
                    SELECT 
                        codice_paziente, nome, cognome, nickname, codice_fiscale,
                        telefono, email, data_nascita, citta_residenza
                    FROM pazienti_anagrafica
                    WHERE {where_clause}
                    ORDER BY cognome, nome
                    LIMIT ?
                '''
                
                params.append(limit)
                cursor.execute(query, params)
                
                rows = cursor.fetchall()
                columns = [
                    'codice_paziente', 'nome', 'cognome', 'nickname', 'codice_fiscale',
                    'telefono', 'email', 'data_nascita', 'citta_residenza'
                ]
                
                return [dict(zip(columns, row)) for row in rows]
                
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='cerca_anagrafica',
                context={'nome': nome, 'cognome': cognome, 'nickname': nickname}
            )
            return []
    
    def aggiorna_paziente_anagrafico(self, codice_paziente: str, dati_aggiornati: Dict,
                                     user_id: Optional[int] = None) -> bool:
        """
        Aggiorna dati anagrafici paziente
        
        Args:
            codice_paziente: Codice paziente
            dati_aggiornati: Dizionario con campi da aggiornare
            user_id: ID utente che aggiorna
        
        Returns:
            bool: True se aggiornamento riuscito
        """
        try:
            if not self.get_paziente_by_codice(codice_paziente):
                self.logger.log_warning(
                    message=f"Paziente anagrafico non trovato: {codice_paziente}",
                    action='update_anagrafica',
                    user_id=user_id
                )
                return False

            dati = dict(dati_aggiornati)
            if "codice_fiscale" in dati:
                dati["codice_fiscale"] = self._normalizza_codice_fiscale_db(dati.get("codice_fiscale"))
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()

                nuovo_cf = dati.get("codice_fiscale")
                if "codice_fiscale" in dati and nuovo_cf is not None:
                    ok_cf, _msg_cf = self._assicura_codice_fiscale_disponibile(
                        cursor, nuovo_cf, codice_paziente, user_id, action="update_anagrafica"
                    )
                    if not ok_cf:
                        conn.rollback()
                        return False
                
                set_parts = []
                params = []
                
                campi_validi = [
                    'nome', 'cognome', 'codice_fiscale', 'partita_iva',
                    'data_nascita', 'luogo_nascita', 'citta_residenza',
                    'indirizzo_completo', 'cap', 'provincia',
                    'telefono', 'telefono_alternativo', 'email', 'pec',
                    'consenso_trattamento_dati', 'data_consenso_trattamento',
                    'consenso_marketing', 'data_consenso_marketing',
                    'consenso_ricerca_ai', 'data_consenso_ricerca_ai',
                    'consenso_fatturazione_ts_fse', 'data_consenso_fatturazione_ts_fse',
                    'consenso_prestazioni_cliniche_pagante', 'data_consenso_prestazioni_cliniche_pagante',
                    'modalita_fatturazione', 'codice_assicurazione',
                    'note_anagrafiche'
                ]
                # Campi che possono essere esplicitamente azzerati (NULL) in update
                campi_ammessi_null = [
                    'data_consenso_trattamento', 'data_consenso_marketing', 'data_consenso_ricerca_ai',
                    'data_consenso_fatturazione_ts_fse',
                    'data_consenso_prestazioni_cliniche_pagante',
                ]
                
                for campo, valore in dati.items():
                    if campo not in campi_validi:
                        continue
                    if valore is not None:
                        set_parts.append(f"{campo} = ?")
                        params.append(valore)
                    elif campo in campi_ammessi_null:
                        set_parts.append(f"{campo} = ?")
                        params.append(None)
                
                if not set_parts:
                    return False
                
                # Aggiungi data_ultimo_aggiornamento
                set_parts.append("data_ultimo_aggiornamento = ?")
                params.append(datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                
                params.append(codice_paziente)
                
                query = f"UPDATE pazienti_anagrafica SET {', '.join(set_parts)} WHERE codice_paziente = ?"
                cursor.execute(query, params)
                conn.commit()
                
                ok = cursor.rowcount > 0

            if ok and ("data_nascita" in dati):
                try:
                    from core.config import Config
                    from services.anagrafica_bridge import AnagraficaBridge

                    AnagraficaBridge(
                        db_clinica_path=Config.DB_PATH,
                        db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
                        api_url=None,
                    ).sync_eta_clinica_da_data_nascita(
                        codice_paziente, data_nascita=dati.get("data_nascita")
                    )
                except Exception:
                    pass
            return ok

        except sqlite3.IntegrityError as e:
            if "codice_fiscale" in str(e).lower():
                self.logger.log_warning(
                    message="Codice fiscale duplicato in aggiornamento. Verifica anagrafica.",
                    action="update_anagrafica",
                    user_id=user_id,
                    details={"codice_paziente": codice_paziente, "integrity": str(e)},
                )
            else:
                self.logger.log_error(
                    error=e,
                    action="update_anagrafica",
                    user_id=user_id,
                    context={"codice_paziente": codice_paziente},
                )
            return False
                
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='update_anagrafica',
                user_id=user_id,
                context={'codice_paziente': codice_paziente}
            )
            return False

    def registra_consensi_firma_portale(
        self,
        codice_paziente: str,
        consenso_trattamento: bool,
        consenso_marketing: bool,
        consenso_ricerca_ai: bool,
        firma_base64: str,
        ip_address: Optional[str] = None,
        consenso_fatturazione_ts_fse: bool = False,
        consenso_prestazioni_cliniche_pagante: bool = False,
    ) -> bool:
        """
        Registra consensi e firma digitale dal portale paziente (firma su cellulare).
        Aggiorna pazienti_anagrafica e inserisce record in consensi_firma.
        """
        if not codice_paziente or not firma_base64 or not self.get_paziente_by_codice(codice_paziente):
            return False
        oggi = datetime.now().strftime('%Y-%m-%d')
        dati = {
            'consenso_trattamento_dati': 1 if consenso_trattamento else 0,
            'data_consenso_trattamento': oggi if consenso_trattamento else None,
            'consenso_marketing': 1 if consenso_marketing else 0,
            'data_consenso_marketing': oggi if consenso_marketing else None,
            'consenso_ricerca_ai': 1 if consenso_ricerca_ai else 0,
            'data_consenso_ricerca_ai': oggi if consenso_ricerca_ai else None,
            'consenso_fatturazione_ts_fse': 1 if consenso_fatturazione_ts_fse else 0,
            'data_consenso_fatturazione_ts_fse': oggi if consenso_fatturazione_ts_fse else None,
            'consenso_prestazioni_cliniche_pagante': 1 if consenso_prestazioni_cliniche_pagante else 0,
            'data_consenso_prestazioni_cliniche_pagante': oggi if consenso_prestazioni_cliniche_pagante else None,
        }
        if not self.aggiorna_paziente_anagrafico(codice_paziente, dati, user_id=None):
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO consensi_firma (codice_paziente, firma_base64, ip_address)
                    VALUES (?, ?, ?)
                ''', (codice_paziente, firma_base64[:500000], ip_address))  # limite size
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action='registra_consensi_firma_portale', context={'codice_paziente': codice_paziente})
            return False

    def get_ultima_firma_consensi(self, codice_paziente: str) -> Optional[Dict]:
        """Restituisce l'ultima firma consensi per il paziente (data_firma, senza firma_base64 per anteprima)."""
        if not codice_paziente:
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT id, codice_paziente, data_firma FROM consensi_firma WHERE codice_paziente = ? ORDER BY data_firma DESC LIMIT 1',
                    (codice_paziente,)
                )
                row = cursor.fetchone()
                if not row:
                    return None
                return {'id': row[0], 'codice_paziente': row[1], 'data_firma': row[2]}
        except Exception:
            return None

    def get_ultima_firma_consensi_con_immagine(self, codice_paziente: str) -> Optional[Dict]:
        """Restituisce l'ultima firma consensi con firma_base64 per generazione PDF copia al paziente."""
        if not codice_paziente:
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    'SELECT id, codice_paziente, data_firma, firma_base64 FROM consensi_firma WHERE codice_paziente = ? ORDER BY data_firma DESC LIMIT 1',
                    (codice_paziente,)
                )
                row = cursor.fetchone()
                if not row:
                    return None
                return {'id': row[0], 'codice_paziente': row[1], 'data_firma': row[2], 'firma_base64': row[3]}
        except Exception:
            return None
    
    def _valida_codice_paziente(self, codice: str) -> bool:
        """Valida formato codice paziente (P-XXXXXX)"""
        pattern = r'^P-[A-Z0-9]{6}$'
        return bool(re.match(pattern, codice))

    @staticmethod
    def _normalizza_codice_fiscale_db(cf) -> Optional[str]:
        """CF maiuscolo e senza spazi; stringa vuota → None (evita UNIQUE su '' e consente più assenti)."""
        if cf is None:
            return None
        if isinstance(cf, str):
            s = cf.strip().upper()
            return s if s else None
        return None

    def _assicura_codice_fiscale_disponibile(
        self,
        cursor,
        cf: str,
        codice_paziente: str,
        user_id: Optional[int] = None,
        action: str = "create_anagrafica",
    ) -> Tuple[bool, Optional[str]]:
        """
        Se il CF è già su un altro paziente attivo → (False, messaggio per UI).
        Se è solo su una riga soft-deleted, azzera il CF lì per sbloccare il vincolo UNIQUE.
        """
        cursor.execute(
            """
            SELECT codice_paziente, data_eliminazione
            FROM pazienti_anagrafica
            WHERE codice_fiscale = ?
            """,
            (cf,),
        )
        row = cursor.fetchone()
        if not row:
            return True, None
        altro_codice, data_elim = row
        if altro_codice == codice_paziente:
            return True, None
        if data_elim is None:
            msg_ui = (
                f"Codice fiscale già registrato per un altro paziente attivo ({altro_codice}). "
                "Usa un CF diverso o verifica in anagrafica."
            )
            self.logger.log_warning(
                message=msg_ui,
                action=action,
                user_id=user_id,
                details={"codice_fiscale": cf, "altro_codice_paziente": altro_codice},
            )
            return False, msg_ui
        cursor.execute(
            """
            UPDATE pazienti_anagrafica
            SET codice_fiscale = NULL
            WHERE codice_paziente = ? AND data_eliminazione IS NOT NULL
            """,
            (altro_codice,),
        )
        return True, None
    
    def _valida_dati_anagrafici(self, dati: Dict) -> List[str]:
        """Valida dati anagrafici e restituisce lista errori"""
        errori = []
        
        # Validazione codice fiscale se presente
        if dati.get('codice_fiscale'):
            cf = dati['codice_fiscale'].upper().strip()
            if not re.match(r'^[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]$', cf):
                errori.append("Codice fiscale non valido")
        
        # Validazione email se presente
        if dati.get('email'):
            email = dati['email'].strip()
            if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$', email):
                errori.append("Email non valida")
        
        # Validazione CAP se presente
        if dati.get('cap'):
            cap = dati['cap'].strip()
            if not re.match(r'^\d{5}$', cap):
                errori.append("CAP non valido (deve essere di 5 cifre)")
        
        return errori
    
    def elimina_paziente_anagrafico_se_assente_in_clinica(
        self,
        codice_paziente: str,
        user_id: int,
        bridge,
        paziente_model_clinica=None,
        motivo: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """
        Annulla la registrazione: soft-delete anagrafico se consentito dal bridge.

        Se in Clinica esiste solo il record minimo (es. dopo «Genera nuovo codice») senza dati clinici,
        rimuove prima il paziente dal DB clinico tramite ``paziente_model_clinica.elimina_paziente``,
        poi esegue lo soft-delete in anagrafica.
        """
        if bridge is None:
            return False, "Servizio di collegamento con App Clinica non configurato."
        ok, msg = bridge.puo_rimuovere_solo_anagrafica(codice_paziente)
        if not ok:
            return False, msg
        in_clinica = bridge.verifica_codice_paziente_clinica(codice_paziente)
        if in_clinica:
            if paziente_model_clinica is None:
                return False, (
                    "Per completare l’annullamento serve il collegamento al database clinico. "
                    "Riavvia l’app o contatta il supporto."
                )
            if not paziente_model_clinica.elimina_paziente(codice_paziente):
                return False, "Rimozione del record in App Clinica non riuscita. L’anagrafica non è stata modificata."
        if self.elimina_paziente_anagrafico(codice_paziente, user_id, motivo):
            return True, ""
        if in_clinica:
            self.logger.log_error(
                error=RuntimeError("Soft-delete anagrafica fallito dopo rimozione clinica"),
                action="delete_anagrafica_inconsistent_state",
                user_id=user_id,
                context={"codice_paziente": codice_paziente},
            )
        return False, "Eliminazione anagrafica non riuscita (record assente o già rimosso)."
    
    def elimina_paziente_anagrafico(self, codice_paziente: str, user_id: int,
                                     motivo: Optional[str] = None) -> bool:
        """
        Soft delete paziente anagrafico
        
        Args:
            codice_paziente: Codice paziente
            user_id: ID utente che elimina
            motivo: Motivo eliminazione
        
        Returns:
            bool: True se eliminazione riuscita
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE pazienti_anagrafica
                    SET data_eliminazione = ?,
                        eliminato_da = ?,
                        motivo_eliminazione = ?
                    WHERE codice_paziente = ? AND data_eliminazione IS NULL
                ''', (
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    user_id,
                    motivo,
                    codice_paziente
                ))
                
                conn.commit()
                
                self.logger.log_action(
                    message=f"Paziente anagrafico eliminato: {codice_paziente}",
                    action='delete_anagrafica',
                    user_id=user_id,
                    paziente_id=codice_paziente,
                    details={'motivo': motivo}
                )
                
                return cursor.rowcount > 0
                
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='delete_anagrafica',
                user_id=user_id,
                context={'codice_paziente': codice_paziente}
            )
            return False
