"""
Servizio di collegamento tra App Clinica e App Anagrafica
Gestisce la comunicazione e sincronizzazione tra le due app.

REGOLA TECNICA (Manuale GDPR Sez. 8.5.2): Questo modulo trasferisce esclusivamente
chiavi alfanumeriche di associazione (es. codice_paziente P-XXXXXX). Non processare
mai campi Nome, Cognome o CF verso il modulo clinico/AI.

REGOLA PRIVACY (Manuale GDPR Sez. 22.4): Nei log di sistema la Sincronizzazione
Bridge NON deve mai registrare in chiaro nomi, cognomi o altri dati identificativi
presenti nel database anagrafico. Sono ammessi solo: codice_paziente (es. P-XXXXXX),
conteggi e statistiche aggregate.
"""

import os
import sqlite3
import json
from urllib.parse import unquote
import hmac
import hashlib
import time
import base64
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import bcrypt
from core.logger import get_logger
from core.privacy_anonymizer import valid_codice_paziente
from core.segreteria_terapista import terapista_referente_id_effettivo_per_creatore_conn

# Secret per token pin_ok (verifica PIN già inserito senza richiederlo a ogni navigazione)
_PORTALE_PIN_OK_SECRET = os.environ.get("PORTALE_PIN_OK_SECRET", "anetomy_portale_pin_ok_v1").encode("utf-8")
# Valido quanto il link portale (18 mesi ≈ 540 giorni): evita che il paziente debba reinserire il PIN
# a ogni chiusura del browser, allineando la persistenza alla validità del token portale.
_PORTALE_PIN_OK_VALIDITA_SECONDI = 18 * 30 * 24 * 60 * 60  # 18 mesi ≈ 540 giorni


def _portal_token_variants(raw: Optional[str]) -> list:
    """Varianti minime del token in query string (come Copia_Last + unquote)."""
    if raw is None:
        return []
    s = str(raw).strip()
    if not s:
        return []
    seen = set()
    out = []
    for v in (s, unquote(s)):
        if v and v not in seen:
            seen.add(v)
            out.append(v)
    if " " in s and s.replace(" ", "+") not in seen:
        out.append(s.replace(" ", "+"))
    return out


def _parse_portale_data_scadenza(value) -> Optional[datetime]:
    """
    data_scadenza nel DB può essere 'YYYY-MM-DD HH:MM:SS', con 'T', con microsecondi, o solo data.
    Il confronto SQL come stringa su formati misti può invalidare link validi (regressione vs Copia_Last).
    """
    if value is None:
        return None
    s = str(value).strip().replace("T", " ", 1)
    if not s:
        return None
    for fmt, maxlen in (
        ("%Y-%m-%d %H:%M:%S.%f", 26),
        ("%Y-%m-%d %H:%M:%S", 19),
    ):
        try:
            return datetime.strptime(s[:maxlen], fmt)
        except ValueError:
            continue
    if len(s) >= 10:
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d")
        except ValueError:
            pass
    return None


class AnagraficaBridge:
    """
    Bridge per comunicazione tra App Clinica (AIClinic) e App Anagrafica
    
    Supporta diversi metodi di comunicazione:
    1. Database condiviso (stessa macchina)
    2. API REST (app separate su macchine diverse)
    3. File system condiviso (fallback)
    """
    
    def __init__(self, db_clinica_path: str, db_anagrafica_path: Optional[str] = None,
                 api_url: Optional[str] = None):
        """
        Inizializza il bridge
        
        Args:
            db_clinica_path: Path al database clinico (anetomy_database.db)
            db_anagrafica_path: Path al database anagrafico (anetomy_anagrafica.db)
            api_url: URL API app anagrafica (se app separata)
        """
        self.db_clinica_path = db_clinica_path
        self.db_anagrafica_path = db_anagrafica_path
        self.api_url = api_url
        self.logger = get_logger('anetomy.bridge')
        
        # Determina modalità di comunicazione
        self.mode = self._determina_modo_comunicazione()
        
        # Inizializza database sincronizzazione se necessario
        if self.mode == 'database':
            self._init_sync_database()
    
    def _determina_modo_comunicazione(self) -> str:
        """
        Determina il modo di comunicazione tra le app
        
        Returns:
            'database': Database condiviso (stessa macchina)
            'api': API REST (app separate)
            'filesystem': File system condiviso (fallback)
        """
        # Se abbiamo path database anagrafico e esiste, usa database
        if self.db_anagrafica_path and os.path.exists(self.db_anagrafica_path):
            return 'database'
        
        # Se abbiamo URL API, usa API
        if self.api_url:
            return 'api'
        
        # Fallback: filesystem
        return 'filesystem'
    
    def _init_sync_database(self):
        """Inizializza database minimale per sincronizzazione codici paziente"""
        if not self.db_anagrafica_path:
            return
        
        try:
            # Crea directory se non esiste
            db_dir = os.path.dirname(self.db_anagrafica_path)
            if db_dir and not os.path.exists(db_dir):
                os.makedirs(db_dir, exist_ok=True)
            
            # Crea tabella sincronizzazione nel database anagrafico
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sync_codici_paziente (
                    codice_paziente TEXT PRIMARY KEY,
                    esiste_clinica BOOLEAN DEFAULT 0,
                    esiste_anagrafica BOOLEAN DEFAULT 0,
                    data_sync TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    note TEXT
                )
            ''')
            
            conn.commit()
            conn.close()
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='init_sync_database',
                context={'db_path': self.db_anagrafica_path}
            )

    def _ensure_fse_queue_table(self, cursor) -> None:
        """Crea tabella coda documenti FSE nel DB anagrafico se non esiste."""
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS fse_queue_documenti (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codice_paziente TEXT NOT NULL,
                tipo_documento TEXT NOT NULL,
                data_prestazione TEXT,
                payload_soap_json TEXT,
                payload_meta_json TEXT,
                pdf_bytes BLOB,
                pdf_sha256 TEXT,
                stato TEXT DEFAULT 'DA_INVIARE',
                scadenza_invio TEXT,
                creato_da INTEGER,
                data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                note TEXT,
                ricevuta_file_path TEXT
            )
            """
        )
        try:
            cursor.execute("PRAGMA table_info(fse_queue_documenti)")
            _fse_cols = [row[1] for row in cursor.fetchall()]
            if _fse_cols and "ricevuta_file_path" not in _fse_cols:
                cursor.execute("ALTER TABLE fse_queue_documenti ADD COLUMN ricevuta_file_path TEXT")
        except Exception:
            pass
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_fse_queue_codice_paziente
            ON fse_queue_documenti(codice_paziente, data_creazione)
            """
        )
        cursor.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_fse_queue_stato_scadenza
            ON fse_queue_documenti(stato, scadenza_invio)
            """
        )

    def enqueue_documento_fse(
        self,
        codice_paziente: str,
        tipo_documento: str,
        data_prestazione: Optional[str],
        soap_payload: Optional[Dict],
        meta_payload: Optional[Dict],
        pdf_bytes: Optional[bytes] = None,
        creato_da: Optional[int] = None,
        note: str = "",
    ) -> Tuple[bool, str]:
        """
        Inserisce un documento (SOAP + metadati + PDF opzionale) nella coda FSE in App Anagrafica.
        Pensato per VPS unica: Clinica -> Anagrafica (DB condiviso).
        """
        if not valid_codice_paziente(codice_paziente):
            return False, "Codice paziente non valido"
        if not tipo_documento or not str(tipo_documento).strip():
            return False, "Tipo documento mancante"
        if not self.db_anagrafica_path or not os.path.exists(self.db_anagrafica_path):
            return False, "Database anagrafico non disponibile"

        try:
            payload_soap_json = json.dumps(soap_payload or {}, ensure_ascii=False)
            payload_meta_json = json.dumps(meta_payload or {}, ensure_ascii=False)
        except Exception:
            payload_soap_json = "{}"
            payload_meta_json = "{}"

        # Scadenza 5 giorni: se manca la data prestazione, la lasciamo NULL e la calcolerà l'Anagrafica/UI
        scadenza = None
        try:
            if data_prestazione and str(data_prestazione).strip():
                # accetta "YYYY-MM-DD" o datetime string; prendiamo i primi 10 chars se parsabile
                dp = str(data_prestazione).strip()
                if len(dp) >= 10:
                    base = dp[:10]
                    dt_obj = datetime.strptime(base, "%Y-%m-%d")
                    scadenza = (dt_obj + timedelta(days=5)).strftime("%Y-%m-%d")
        except Exception:
            scadenza = None

        pdf_hash = None
        if pdf_bytes:
            try:
                pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
            except Exception:
                pdf_hash = None

        try:
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            self._ensure_fse_queue_table(cursor)
            cursor.execute(
                """
                INSERT INTO fse_queue_documenti
                (codice_paziente, tipo_documento, data_prestazione, payload_soap_json, payload_meta_json,
                 pdf_bytes, pdf_sha256, stato, scadenza_invio, creato_da, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'DA_INVIARE', ?, ?, ?)
                """,
                (
                    str(codice_paziente).strip(),
                    str(tipo_documento).strip(),
                    (str(data_prestazione).strip() if data_prestazione else None),
                    payload_soap_json,
                    payload_meta_json,
                    sqlite3.Binary(pdf_bytes) if pdf_bytes else None,
                    pdf_hash,
                    scadenza,
                    int(creato_da) if creato_da is not None else None,
                    (note or "")[:500],
                ),
            )
            conn.commit()
            conn.close()
            # Log solo con codice paziente (no PII)
            self.logger.log_action(
                message=f"Documento inserito in coda FSE per {codice_paziente}",
                action="enqueue_documento_fse",
                paziente_id=codice_paziente,
            )
            return True, "Documento inserito in coda FSE (Anagrafica)"
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="enqueue_documento_fse",
                context={"codice_paziente": codice_paziente},
            )
            return False, f"Errore enqueue FSE: {str(e)}"
    
    def verifica_codice_paziente_clinica(self, codice_paziente: str) -> bool:
        """
        Verifica se un codice paziente esiste nell'app clinica
        
        Args:
            codice_paziente: Codice paziente (P-XXXXXX)
        
        Returns:
            bool: True se esiste
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        try:
            if not os.path.exists(self.db_clinica_path):
                return False
            
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT COUNT(*) FROM pazienti 
                WHERE id = ? AND data_eliminazione IS NULL
            ''', (codice_paziente,))
            
            count = cursor.fetchone()[0]
            conn.close()
            
            return count > 0
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='verifica_codice_clinica',
                context={'codice_paziente': codice_paziente}
            )
            return False
    
    def ha_dati_clinici_che_bloccano_annullamento_registrazione(self, codice_paziente: str) -> bool:
        """
        True se in App Clinica esiste **qualsiasi** record collegato al codice **oltre** la sola riga in `pazienti`.

        Usa PRAGMA foreign_key_list su tutte le tabelle (come per la rimozione sicura dello stub): così
        conteggiano anche consensi, portale, audit, tabelle aggiunte in futuro, ecc.
        """
        if not valid_codice_paziente(codice_paziente):
            return True
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return True
        codice_paziente = str(codice_paziente).strip()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
                table_names = [r[0] for r in cursor.fetchall()]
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
                                f'SELECT COUNT(*) FROM "{t}" WHERE "{from_col}" = ?',
                                (codice_paziente,),
                            )
                            if cursor.fetchone()[0] > 0:
                                return True
                        except Exception:
                            continue
                return False
            finally:
                conn.close()
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="ha_dati_clinici_che_bloccano_annullamento_registrazione",
                context={"codice_paziente": codice_paziente},
            )
            return True
    
    def puo_rimuovere_solo_anagrafica(self, codice_paziente: str) -> Tuple[bool, str]:
        """
        Annullamento da **solo App Anagrafica** è consentito solo se:
        - il codice **non** è presente in Clinica (anagrafica isolata), oppure
        - in Clinica c’è **solo** la riga minima in `pazienti` (nessun altro record collegato: nessun colloquio,
          consenso, portale, ecc.).

        Se esiste **qualsiasi** altro dato in Clinica collegato al codice, l’eliminazione va fatta dall’App Clinica.

        Returns:
            (True, "") se l'operazione è consentita.
            (False, messaggio) se non consentita o se non è possibile verificare il DB clinico.
        """
        if not valid_codice_paziente(codice_paziente):
            return False, "Codice paziente non valido."
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False, (
                "Impossibile verificare la presenza in App Clinica: database clinico non disponibile. "
                "Contattare l'amministratore o usare la cancellazione dall'App Clinica."
            )
        if not self.verifica_codice_paziente_clinica(codice_paziente):
            return True, ""
        if self.ha_dati_clinici_che_bloccano_annullamento_registrazione(codice_paziente):
            return False, (
                "In App Clinica risultano **dati oltre il solo codice** (es. colloqui, consensi, portale, "
                "registrazioni strumentali o altre tabelle collegate). "
                "Per eliminare in sicurezza usa **solo l’App Clinica** (eliminazione completa dal referente)."
            )
        return True, ""
    
    def verifica_codice_paziente_anagrafica(self, codice_paziente: str) -> bool:
        """
        Verifica se un codice paziente esiste nell'app anagrafica
        
        Args:
            codice_paziente: Codice paziente (P-XXXXXX)
        
        Returns:
            bool: True se esiste
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        if self.mode == 'api':
            return self._verifica_codice_via_api(codice_paziente)
        
        try:
            if not self.db_anagrafica_path or not os.path.exists(self.db_anagrafica_path):
                return False
            
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT COUNT(*) FROM pazienti_anagrafica 
                WHERE codice_paziente = ? AND data_eliminazione IS NULL
            ''', (codice_paziente,))
            
            count = cursor.fetchone()[0]
            conn.close()
            
            return count > 0
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='verifica_codice_anagrafica',
                context={'codice_paziente': codice_paziente}
            )
            return False
    
    def _verifica_codice_via_api(self, codice_paziente: str) -> bool:
        """Verifica codice paziente via API REST"""
        try:
            import requests
            
            response = requests.get(
                f"{self.api_url}/api/paziente/{codice_paziente}/exists",
                timeout=5
            )
            
            if response.status_code == 200:
                data = response.json()
                return data.get('exists', False)
            
            return False
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='verifica_codice_api',
                context={'codice_paziente': codice_paziente, 'api_url': self.api_url}
            )
            return False
    
    def _ensure_consensi_table_clinica(self, cursor) -> None:
        """Crea tabella consensi_pazienti nel DB clinica se non esiste (stesso schema di ConsentManager)."""
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS consensi_pazienti (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paziente_id TEXT NOT NULL,
                tipo_consenso TEXT NOT NULL,
                data_consenso TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                versione_informativa TEXT NOT NULL,
                firma_digitale TEXT,
                ip_address TEXT,
                revocato BOOLEAN DEFAULT 0,
                data_revoca TIMESTAMP,
                note TEXT
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_consensi_paziente_tipo
            ON consensi_pazienti(paziente_id, tipo_consenso)
        ''')
    
    def sincronizza_consenso_ricerca_ai(self, codice_paziente: str, versione_informativa: str = "1.0") -> bool:
        """
        Scrive in App Clinica il consenso ricerca/AI registrato in Anagrafica.
        La Clinica potrà verificare il consenso senza dipendere in tempo reale dall'Anagrafica.
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        try:
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                self.logger.log_warning(
                    message="DB clinica non disponibile per sync consenso",
                    action='sincronizza_consenso_ricerca_ai',
                    details={'codice_paziente': codice_paziente}
                )
                return False
            
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                self._ensure_consensi_table_clinica(cursor)
                cursor.execute('''
                    INSERT INTO consensi_pazienti
                    (paziente_id, tipo_consenso, versione_informativa, firma_digitale, ip_address)
                    VALUES (?, 'dati_sanitari', ?, NULL, NULL)
                ''', (codice_paziente, versione_informativa))
                cursor.execute('''
                    UPDATE pazienti SET consenso_informato = 1, data_consenso = ?
                    WHERE id = ? AND data_eliminazione IS NULL
                ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), codice_paziente))
                conn.commit()
                self.logger.log_info(
                    message=f"Consenso ricerca AI sincronizzato in clinica per {codice_paziente}",
                    paziente_id=codice_paziente
                )
                return True
            finally:
                conn.close()
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='sincronizza_consenso_ricerca_ai',
                context={'codice_paziente': codice_paziente}
            )
            return False
    
    def revoca_consenso_ricerca_ai_in_clinica(self, codice_paziente: str) -> bool:
        """
        Revoca in App Clinica il consenso ricerca/AI (quando in Anagrafica viene tolto).
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        try:
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                return False
            
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    UPDATE consensi_pazienti
                    SET revocato = 1, data_revoca = ?
                    WHERE paziente_id = ? AND tipo_consenso = 'dati_sanitari' AND (revocato IS NULL OR revocato = 0)
                ''', (datetime.now().strftime('%Y-%m-%d %H:%M:%S'), codice_paziente))
                cursor.execute('''
                    UPDATE pazienti SET consenso_informato = 0, data_consenso = NULL
                    WHERE id = ? AND data_eliminazione IS NULL
                ''', (codice_paziente,))
                conn.commit()
                self.logger.log_info(
                    message=f"Consenso ricerca AI revocato in clinica per {codice_paziente}",
                    paziente_id=codice_paziente
                )
                return True
            finally:
                conn.close()
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='revoca_consenso_ricerca_ai_in_clinica',
                context={'codice_paziente': codice_paziente}
            )
            return False
    
    def ha_consenso_valido_in_clinica(self, codice_paziente: str) -> bool:
        """
        Verifica se in App Clinica esiste almeno un consenso valido (non revocato)
        per il paziente. Usato in Fase 2 per consentire la creazione anagrafica
        solo se il consenso è già stato registrato in Clinica.
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        try:
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                return False
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    SELECT 1 FROM consensi_pazienti
                    WHERE paziente_id = ? AND tipo_consenso = 'dati_sanitari'
                    AND (revocato IS NULL OR revocato = 0)
                    LIMIT 1
                ''', (codice_paziente,))
                return cursor.fetchone() is not None
            finally:
                conn.close()
        except Exception:
            return False

    def paziente_fase2_reale_in_clinica(self, codice_paziente: str) -> bool:
        """
        True se in App Clinica il record è un partecipante Fase 2 con dati non sintetici.
        Per questi soggetti la creazione anagrafica da codice clinica richiede consenso
        ``dati_sanitari`` già registrato in Clinica. Pazienti solo Fase 1 (anche pregressi)
        possono essere collegati all'anagrafica senza quella riga.
        """
        if not valid_codice_paziente(codice_paziente):
            return False
        try:
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                return False
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT fase_progetto, dati_sintetici FROM pazienti
                    WHERE id = ? AND data_eliminazione IS NULL
                    """,
                    (codice_paziente,),
                )
                row = cursor.fetchone()
                if not row:
                    return False
                fase = (row[0] or "").strip()
                ds = row[1]
                sintetico = ds in (1, "1", True)
                return fase == "Fase 2" and not sintetico
            finally:
                conn.close()
        except Exception:
            return False
    
    def valida_token_portale(self, token: str) -> Optional[str]:
        """
        Verifica se il token del portale paziente è valido (presente e non scaduto).
        Legge dal DB clinico la tabella portal_paziente_token.
        
        Args:
            token: Token ricevuto dall'URL (?portale=1&token=...)
        
        Returns:
            codice_paziente (P-XXXXXX) se valido, None se token assente o scaduto
        """
        if not token or not str(token).strip():
            return None
        try:
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                return None
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                now = datetime.now()
                for t in _portal_token_variants(token):
                    if not t:
                        continue
                    cursor.execute(
                        """
                        SELECT codice_paziente, data_scadenza FROM portal_paziente_token
                        WHERE token = ?
                        """,
                        (t,),
                    )
                    row = cursor.fetchone()
                    if not row:
                        continue
                    codice, raw_scad = row[0], row[1]
                    exp = _parse_portale_data_scadenza(raw_scad)
                    if exp is None:
                        # Fallback stesso criterio Copia_Last (solo stringa ISO senza T)
                        try:
                            now_str = now.strftime("%Y-%m-%d %H:%M:%S")
                            if str(raw_scad).strip() > now_str:
                                return codice
                        except Exception:
                            pass
                        continue
                    if exp > now:
                        return codice
                return None
            finally:
                conn.close()
        except Exception:
            return None
    
    def _ensure_portal_pin_table(self) -> None:
        """Crea la tabella portal_paziente_pin nel DB clinico se non esiste (per uso da solo app anagrafica)."""
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portal_paziente_pin (
                    codice_paziente TEXT PRIMARY KEY,
                    pin_hash TEXT NOT NULL,
                    data_impostazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            conn.commit()
            conn.close()
        except Exception:
            pass
    
    def has_pin_impostato(self, codice_paziente: str) -> bool:
        """
        Verifica se il paziente ha già impostato un PIN per il portale.
        """
        if not valid_codice_paziente(codice_paziente) or not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False
        self._ensure_portal_pin_table()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                'SELECT 1 FROM portal_paziente_pin WHERE codice_paziente = ?',
                (codice_paziente.strip(),)
            )
            row = cursor.fetchone()
            conn.close()
            return row is not None
        except Exception:
            return False
    
    def imposta_pin_portale(self, codice_paziente: str, pin_plain: str) -> bool:
        """
        Salva il PIN del portale (hash bcrypt) per il paziente.
        """
        if not valid_codice_paziente(codice_paziente) or not pin_plain or not pin_plain.strip():
            return False
        pin_plain = pin_plain.strip()
        if len(pin_plain) < 4 or len(pin_plain) > 12:
            return False
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False
        self._ensure_portal_pin_table()
        try:
            pin_hash = bcrypt.hashpw(pin_plain.encode('utf-8'), bcrypt.gensalt())
            pin_hash_hex = pin_hash.hex()
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute('''
                INSERT OR REPLACE INTO portal_paziente_pin (codice_paziente, pin_hash, data_impostazione)
                VALUES (?, ?, ?)
            ''', (codice_paziente.strip(), pin_hash_hex, now))
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False
    
    def verifica_pin_portale(self, codice_paziente: str, pin_plain: str) -> bool:
        """
        Verifica se il PIN inserito corrisponde a quello salvato per il paziente.
        """
        if not valid_codice_paziente(codice_paziente) or not pin_plain or not pin_plain.strip():
            return False
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False
        self._ensure_portal_pin_table()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                'SELECT pin_hash FROM portal_paziente_pin WHERE codice_paziente = ?',
                (codice_paziente.strip(),)
            )
            row = cursor.fetchone()
            conn.close()
            if not row:
                return False
            pin_hash_hex = row[0]
            pin_hash = bytes.fromhex(pin_hash_hex)
            return bcrypt.checkpw(pin_plain.strip().encode('utf-8'), pin_hash)
        except Exception:
            return False
    
    def resetta_pin_portale(self, codice_paziente: str) -> bool:
        """
        Rimuove il PIN del portale per il paziente (la struttura può usarlo per "Ho dimenticato il PIN").
        """
        if not valid_codice_paziente(codice_paziente) or not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('DELETE FROM portal_paziente_pin WHERE codice_paziente = ?', (codice_paziente.strip(),))
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False

    def genera_pin_ok_token(self, codice_paziente: str) -> str:
        """
        Genera un token da mettere in URL (pin_ok) dopo che il paziente ha inserito il PIN.
        """
        if not valid_codice_paziente(codice_paziente):
            return ""
        expiry = int(time.time()) + _PORTALE_PIN_OK_VALIDITA_SECONDI
        msg = f"{codice_paziente.strip()}:{expiry}"
        sig = hmac.new(_PORTALE_PIN_OK_SECRET, msg.encode("utf-8"), hashlib.sha256).hexdigest()
        raw = f"{expiry}.{sig}"
        return base64.urlsafe_b64encode(raw.encode("utf-8")).decode("ascii").rstrip("=")

    def verifica_pin_ok_token(self, codice_paziente: str, token: str) -> bool:
        """
        Verifica il token pin_ok dall'URL. Se valido e non scaduto, il paziente non deve reinserire il PIN.
        """
        if not valid_codice_paziente(codice_paziente) or not token or not token.strip():
            return False
        try:
            raw = base64.urlsafe_b64decode(token.strip() + "==").decode("utf-8")
            expiry_str, sig = raw.split(".", 1)
            expiry = int(expiry_str)
            if expiry <= time.time():
                return False
            msg = f"{codice_paziente.strip()}:{expiry}"
            expected = hmac.new(_PORTALE_PIN_OK_SECRET, msg.encode("utf-8"), hashlib.sha256).hexdigest()
            return hmac.compare_digest(expected, sig)
        except Exception:
            return False

    def _ensure_portal_config_table(self) -> None:
        """Crea portale_config se non esiste (per uso da solo app anagrafica)."""
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return
        try:
            conn = sqlite3.connect(self.db_clinica_path)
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
            conn.close()
        except Exception:
            pass

    def get_funzioni_portale_attive(self) -> dict:
        """
        Restituisce quali funzioni del portale sono attive (fase ricerca: bacheca; resto su richiesta a pagamento).
        Ritorno: {'bacheca': bool, 'prenotazioni': bool, 'documenti': bool, 'cartella': bool}
        """
        out = {'bacheca': True, 'prenotazioni': False, 'documenti': False, 'cartella': False}
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return out
        self._ensure_portal_config_table()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                'SELECT bacheca_attiva, prenotazioni_attiva, documenti_attiva, cartella_attiva FROM portale_config WHERE id = 1'
            )
            row = cursor.fetchone()
            conn.close()
            if row:
                out['bacheca'] = bool(row[0])
                out['prenotazioni'] = bool(row[1])
                out['documenti'] = bool(row[2])
                out['cartella'] = bool(row[3])
        except Exception:
            pass
        return out

    def set_funzioni_portale(
        self,
        *,
        bacheca: Optional[bool] = None,
        prenotazioni: Optional[bool] = None,
        documenti: Optional[bool] = None,
        cartella: Optional[bool] = None,
    ) -> bool:
        """Aggiorna flag portale_config (solo campi passati)."""
        if not self.db_clinica_path:
            return False
        self._ensure_portal_config_table()
        cur_vals = self.get_funzioni_portale_attive()
        if bacheca is not None:
            cur_vals["bacheca"] = bool(bacheca)
        if prenotazioni is not None:
            cur_vals["prenotazioni"] = bool(prenotazioni)
        if documenti is not None:
            cur_vals["documenti"] = bool(documenti)
        if cartella is not None:
            cur_vals["cartella"] = bool(cartella)
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE portale_config
                SET bacheca_attiva = ?, prenotazioni_attiva = ?,
                    documenti_attiva = ?, cartella_attiva = ?,
                    data_aggiornamento = CURRENT_TIMESTAMP
                WHERE id = 1
                """,
                (
                    1 if cur_vals["bacheca"] else 0,
                    1 if cur_vals["prenotazioni"] else 0,
                    1 if cur_vals["documenti"] else 0,
                    1 if cur_vals["cartella"] else 0,
                ),
            )
            conn.commit()
            conn.close()
            return True
        except Exception:
            return False

    def _ensure_appuntamenti_table(self) -> None:
        if not self.db_clinica_path:
            return
        try:
            from services.appuntamenti_store import ensure_appuntamenti_table

            ensure_appuntamenti_table(self.db_clinica_path)
        except Exception:
            pass

    def list_appuntamenti_giorno(
        self,
        giorno: str,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        if not self.db_clinica_path:
            return []
        from services.appuntamenti_store import list_appuntamenti_giorno

        self._ensure_appuntamenti_table()
        return list_appuntamenti_giorno(
            self.db_clinica_path,
            giorno,
            includi_annullati=includi_annullati,
            operatore_id=operatore_id,
        )

    def list_appuntamenti_range(
        self,
        data_da: str,
        data_a: str,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        if not self.db_clinica_path:
            return []
        from services.appuntamenti_store import list_appuntamenti_range

        self._ensure_appuntamenti_table()
        return list_appuntamenti_range(
            self.db_clinica_path,
            data_da,
            data_a,
            includi_annullati=includi_annullati,
            operatore_id=operatore_id,
        )

    def get_appuntamento(self, appuntamento_id: int) -> Optional[Dict[str, Any]]:
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import get_appuntamento

        self._ensure_appuntamenti_table()
        try:
            return get_appuntamento(self.db_clinica_path, int(appuntamento_id))
        except Exception:
            return None

    def list_appuntamenti_paziente(
        self,
        codice_paziente: str,
        *,
        solo_futuri: bool = False,
        limit: int = 50,
        per_portale: bool = False,
    ) -> List[Dict[str, Any]]:
        if not valid_codice_paziente(codice_paziente):
            return []
        if not self.db_clinica_path:
            return []
        from services.appuntamenti_store import list_appuntamenti_paziente

        self._ensure_appuntamenti_table()
        return list_appuntamenti_paziente(
            self.db_clinica_path,
            codice_paziente.strip(),
            solo_futuri=solo_futuri,
            limit=limit,
            per_portale=per_portale,
        )

    def crea_appuntamento(
        self,
        *,
        codice_paziente: str,
        data: str,
        ora: str,
        durata_minuti: int = 60,
        stato: str = "confermato",
        note: Optional[str] = None,
        sede: Optional[str] = None,
        trattamento_id: Optional[int] = None,
        trattamento_nome: Optional[str] = None,
        operatore_id: Optional[int] = None,
        creato_da: Optional[int] = None,
        abilita_portale: bool = True,
    ) -> Optional[Dict[str, Any]]:
        if not valid_codice_paziente(codice_paziente):
            return None
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import OverlapError, crea_appuntamento

        self._ensure_appuntamenti_table()
        try:
            row = crea_appuntamento(
                self.db_clinica_path,
                codice_paziente=codice_paziente.strip(),
                data=data,
                ora=ora,
                durata_minuti=durata_minuti,
                stato=stato,
                note=note,
                sede=sede,
                trattamento_id=trattamento_id,
                trattamento_nome=trattamento_nome,
                operatore_id=operatore_id,
                creato_da=creato_da,
            )
        except OverlapError:
            raise
        except Exception as e:
            self.logger.warning("crea_appuntamento fallita: %s", type(e).__name__)
            return None
        if abilita_portale:
            try:
                self.set_funzioni_portale(prenotazioni=True)
            except Exception:
                pass
        return row

    def aggiorna_appuntamento(
        self,
        appuntamento_id: int,
        *,
        data: Optional[str] = None,
        ora: Optional[str] = None,
        durata_minuti: Optional[int] = None,
        note: Optional[str] = None,
        stato: Optional[str] = None,
        sede: Optional[str] = None,
        trattamento_id: Optional[int] = None,
        trattamento_nome: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import OverlapError, aggiorna_appuntamento

        self._ensure_appuntamenti_table()
        try:
            return aggiorna_appuntamento(
                self.db_clinica_path,
                int(appuntamento_id),
                data=data,
                ora=ora,
                durata_minuti=durata_minuti,
                note=note,
                stato=stato,
                sede=sede,
                trattamento_id=trattamento_id,
                trattamento_nome=trattamento_nome,
            )
        except OverlapError:
            raise
        except Exception as e:
            self.logger.warning("aggiorna_appuntamento fallita: %s", type(e).__name__)
            return None

    def annulla_appuntamento(self, appuntamento_id: int) -> Optional[Dict[str, Any]]:
        return self.aggiorna_appuntamento(int(appuntamento_id), stato="annullato")

    def list_agenda_trattamenti(
        self, *, solo_attivi: bool = True, operatore_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        if not self.db_clinica_path:
            return []
        from services.appuntamenti_store import list_trattamenti

        self._ensure_appuntamenti_table()
        return list_trattamenti(
            self.db_clinica_path,
            solo_attivi=solo_attivi,
            operatore_id=operatore_id,
        )

    def crea_agenda_trattamento(
        self,
        *,
        nome: str,
        durata_minuti: int = 60,
        colore: Optional[str] = None,
        operatore_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import crea_trattamento

        self._ensure_appuntamenti_table()
        try:
            return crea_trattamento(
                self.db_clinica_path,
                nome=nome,
                durata_minuti=durata_minuti,
                colore=colore,
                operatore_id=operatore_id,
            )
        except Exception:
            return None

    def aggiorna_agenda_trattamento(
        self,
        trattamento_id: int,
        *,
        nome: Optional[str] = None,
        durata_minuti: Optional[int] = None,
        colore: Optional[str] = None,
        attivo: Optional[bool] = None,
        operatore_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import aggiorna_trattamento

        self._ensure_appuntamenti_table()
        try:
            return aggiorna_trattamento(
                self.db_clinica_path,
                int(trattamento_id),
                nome=nome,
                durata_minuti=durata_minuti,
                colore=colore,
                attivo=attivo,
                operatore_id=operatore_id,
            )
        except Exception:
            return None

    def get_appuntamenti_portale(self, codice_paziente: str) -> List[Dict[str, Any]]:
        """Vista paziente: prossimi + recenti (solo propri, senza dati di altri)."""
        if not valid_codice_paziente(codice_paziente):
            return []
        futuri = self.list_appuntamenti_paziente(
            codice_paziente, solo_futuri=True, limit=30, per_portale=True
        )
        storici = self.list_appuntamenti_paziente(
            codice_paziente, solo_futuri=False, limit=40, per_portale=True
        )
        seen = {r["id"] for r in futuri}
        passati = [r for r in storici if r["id"] not in seen][:15]
        # Portale: prima i prossimi (ordine crescente), poi storico
        return futuri + passati

    def risposta_paziente_appuntamento(
        self,
        codice_paziente: str,
        appuntamento_id: int,
        *,
        azione: str,
        nota: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Conferma / annulla / richiedi spostamento dal portale.
        ACL: solo ``codice_paziente`` del token può agire sui propri appuntamenti.
        """
        if not valid_codice_paziente(codice_paziente):
            return None
        if not self.db_clinica_path:
            return None
        from services.appuntamenti_store import (
            AppuntamentoPazienteError,
            risposta_paziente_appuntamento,
        )

        self._ensure_appuntamenti_table()
        try:
            return risposta_paziente_appuntamento(
                self.db_clinica_path,
                int(appuntamento_id),
                codice_paziente=codice_paziente.strip(),
                azione=azione,
                nota=nota,
            )
        except AppuntamentoPazienteError:
            raise
        except Exception as e:
            self.logger.warning(
                "risposta_paziente_appuntamento fallita: %s", type(e).__name__
            )
            return None

    def agenda_giorno_timeline(
        self,
        giorno: str,
        *,
        includi_annullati: bool = False,
        operatore_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Timeline giorno (busy/free) + conflitti — stessa fonte Smart Agenda."""
        from services.appuntamenti_store import (
            AGENDA_GIORNO_FINE,
            AGENDA_GIORNO_INIZIO,
            AGENDA_SLOT_DURATA_UI,
            calcola_timeline_giorno,
            espandi_liberi_in_inizi,
            finestre_libere_label,
            flag_overlapping_appointments,
            get_fascia_operatore,
            list_trattamenti,
            pause_per_giorno,
        )

        if not self.db_clinica_path:
            return {
                "giorno": (giorno or "")[:10],
                "items": [],
                "timeline": [],
                "slot_inizi": [],
                "finestre_libere": [],
                "conflitti": 0,
                "fascia": {"inizio": AGENDA_GIORNO_INIZIO, "fine": AGENDA_GIORNO_FINE},
                "operatore_id": operatore_id,
            }
        self._ensure_appuntamenti_table()
        day = (giorno or "").strip()[:10]
        items = self.list_appuntamenti_giorno(
            day, includi_annullati=includi_annullati, operatore_id=operatore_id
        )
        flagged, n_conf = flag_overlapping_appointments(items)
        by_id = {r["id"]: r for r in flagged}
        if operatore_id is not None:
            fascia = get_fascia_operatore(self.db_clinica_path, int(operatore_id))
            pause_day = pause_per_giorno(
                self.db_clinica_path, int(operatore_id), day
            )
        else:
            fascia = {"inizio": AGENDA_GIORNO_INIZIO, "fine": AGENDA_GIORNO_FINE}
            pause_day = []
        timeline = calcola_timeline_giorno(
            flagged,
            day,
            giorno_inizio=fascia["inizio"],
            giorno_fine=fascia["fine"],
            pause=pause_day,
        )
        for block in timeline:
            if block.get("kind") == "busy" and block.get("appt"):
                aid = block["appt"].get("id")
                if aid in by_id:
                    block["appt"] = by_id[aid]
                    block["sovrapposto"] = by_id[aid].get("sovrapposto")
        free = [b for b in timeline if b.get("kind") == "free"]
        dur_ui = AGENDA_SLOT_DURATA_UI
        try:
            tratt = list_trattamenti(
                self.db_clinica_path,
                solo_attivi=True,
                operatore_id=int(operatore_id) if operatore_id is not None else None,
            )
            if tratt:
                dur_ui = int(tratt[0].get("durata_minuti") or dur_ui)
        except Exception:
            pass
        slot_inizi = espandi_liberi_in_inizi(free, durata_minuti=dur_ui)
        return {
            "giorno": day,
            "items": flagged,
            "timeline": timeline,
            "slot_inizi": slot_inizi,
            "finestre_libere": finestre_libere_label(free),
            "slot_durata_ui": dur_ui,
            "conflitti": n_conf,
            "fascia": fascia,
            "operatore_id": operatore_id,
        }

    def _ensure_portale_bacheca_table(self) -> None:
        """Crea portale_bacheca se non esiste."""
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portale_bacheca (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    codice_paziente TEXT NOT NULL,
                    titolo TEXT NOT NULL,
                    testo TEXT NOT NULL,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    creato_da INTEGER
                )
            ''')
            conn.commit()
            conn.close()
        except Exception:
            pass

    def get_bacheca_paziente(self, codice_paziente: str) -> list:
        """
        Messaggi bacheca per il paziente (sola lettura per portale). Ordine per data decrescente.
        """
        if not valid_codice_paziente(codice_paziente):
            return []
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return []
        self._ensure_portale_bacheca_table()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, titolo, testo, data_creazione
                FROM portale_bacheca
                WHERE codice_paziente = ?
                ORDER BY data_creazione DESC
            ''', (codice_paziente.strip(),))
            rows = cursor.fetchall()
            conn.close()
            return [{'id': r[0], 'titolo': r[1], 'testo': r[2], 'data_creazione': r[3]} for r in rows]
        except Exception:
            return []

    def _ensure_portale_questionari_tables(self) -> None:
        """Crea tabelle questionari portale se non esistono."""
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''CREATE TABLE IF NOT EXISTS portale_questionari (
                id INTEGER PRIMARY KEY AUTOINCREMENT, titolo TEXT NOT NULL, descrizione TEXT,
                creato_da INTEGER, data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP, attivo INTEGER DEFAULT 1)''')
            cursor.execute('''CREATE TABLE IF NOT EXISTS portale_questionari_domande (
                id INTEGER PRIMARY KEY AUTOINCREMENT, questionario_id INTEGER NOT NULL, ordine INTEGER NOT NULL DEFAULT 1,
                testo_domanda TEXT NOT NULL, tipo_risposta TEXT NOT NULL, opzioni TEXT,
                FOREIGN KEY (questionario_id) REFERENCES portale_questionari(id))''')
            cursor.execute('''CREATE TABLE IF NOT EXISTS portale_questionari_assegnati (
                id INTEGER PRIMARY KEY AUTOINCREMENT, questionario_id INTEGER NOT NULL, codice_paziente TEXT NOT NULL,
                assegnato_da INTEGER, data_assegnazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP, scadenza DATE,
                stato TEXT NOT NULL DEFAULT 'da_compilare', data_compilazione TIMESTAMP,
                FOREIGN KEY (questionario_id) REFERENCES portale_questionari(id))''')
            cursor.execute('''CREATE TABLE IF NOT EXISTS portale_questionari_risposte (
                id INTEGER PRIMARY KEY AUTOINCREMENT, assegnazione_id INTEGER NOT NULL, domanda_id INTEGER NOT NULL,
                valore TEXT NOT NULL, data_invio TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (assegnazione_id) REFERENCES portale_questionari_assegnati(id),
                FOREIGN KEY (domanda_id) REFERENCES portale_questionari_domande(id))''')
            conn.commit()
            conn.close()
        except Exception:
            pass

    def get_questionari_da_compilare(self, codice_paziente: str) -> list:
        """Assegnazioni con stato da_compilare per il paziente (scadenza opzionale: oggi o nulla)."""
        if not valid_codice_paziente(codice_paziente):
            return []
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return []
        self._ensure_portale_questionari_tables()
        oggi = datetime.now().strftime("%Y-%m-%d")
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT a.id, a.questionario_id, q.titolo, a.data_assegnazione, a.scadenza
                FROM portale_questionari_assegnati a
                JOIN portale_questionari q ON q.id = a.questionario_id
                WHERE a.codice_paziente = ? AND a.stato = 'da_compilare'
                AND (a.scadenza IS NULL OR a.scadenza >= ?)
                ORDER BY a.data_assegnazione DESC
            ''', (codice_paziente.strip(), oggi))
            rows = cursor.fetchall()
            conn.close()
            return [{'id': r[0], 'questionario_id': r[1], 'titolo': r[2], 'data_assegnazione': r[3], 'scadenza': r[4]} for r in rows]
        except Exception:
            return []

    def get_domande_questionario(self, questionario_id: int) -> list:
        """Domande di un questionario per la compilazione."""
        if not questionario_id:
            return []
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return []
        self._ensure_portale_questionari_tables()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, ordine, testo_domanda, tipo_risposta, opzioni
                FROM portale_questionari_domande WHERE questionario_id = ? ORDER BY ordine
            ''', (questionario_id,))
            out = []
            for r in cursor.fetchall():
                opzioni = None
                if r[4]:
                    try:
                        opzioni = json.loads(r[4])
                    except Exception:
                        pass
                out.append({'id': r[0], 'ordine': r[1], 'testo_domanda': r[2], 'tipo_risposta': r[3], 'opzioni': opzioni})
            conn.close()
            return out
        except Exception:
            return []

    def get_assegnazione_for_portale(self, assegnazione_id: int, codice_paziente: str) -> Optional[dict]:
        """Dettaglio assegnazione solo se appartiene al paziente e è da_compilare."""
        if not assegnazione_id or not valid_codice_paziente(codice_paziente):
            return None
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return None
        self._ensure_portale_questionari_tables()
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute('''
                SELECT a.id, a.questionario_id, a.codice_paziente, a.stato, q.titolo, q.descrizione
                FROM portale_questionari_assegnati a
                JOIN portale_questionari q ON q.id = a.questionario_id
                WHERE a.id = ? AND a.codice_paziente = ? AND a.stato = 'da_compilare'
            ''', (assegnazione_id, codice_paziente.strip()))
            row = cursor.fetchone()
            conn.close()
            if not row:
                return None
            return {'id': row[0], 'questionario_id': row[1], 'codice_paziente': row[2], 'stato': row[3], 'titolo': row[4], 'descrizione': row[5] or ''}
        except Exception:
            return None

    def get_problema_principale_paziente(self, codice_paziente: str) -> str:
        """Etichetta breve da ultima analisi (codici attuali / motivo consulto)."""
        if not valid_codice_paziente(codice_paziente):
            return ""
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return ""
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT analisi_soap, codici_icd
                FROM analisi
                WHERE paziente_id = ?
                ORDER BY data_analisi DESC, id DESC
                LIMIT 1
                """,
                (codice_paziente.strip(),),
            )
            row = cursor.fetchone()
            conn.close()
            if not row:
                return ""
            soap, codici = row[0], row[1]
            if isinstance(soap, str):
                try:
                    soap = json.loads(soap)
                except Exception:
                    soap = {}
            if isinstance(codici, str):
                try:
                    codici = json.loads(codici)
                except Exception:
                    codici = []
            from core.checkin_problema_principale import problema_principale_da_analisi
            return problema_principale_da_analisi({"analisi_soap": soap, "codici_icd": codici})
        except Exception:
            return ""

    def get_sintomi_checkin_paziente(self, codice_paziente: str) -> dict:
        """Primario + altri sintomi P1 per il questionario «Come sta oggi»."""
        empty = {"primario": "", "altri": []}
        if not valid_codice_paziente(codice_paziente):
            return empty
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return empty
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT analisi_soap, codici_icd
                FROM analisi
                WHERE paziente_id = ?
                ORDER BY data_analisi DESC, id DESC
                LIMIT 1
                """,
                (codice_paziente.strip(),),
            )
            row = cursor.fetchone()
            cs = None
            try:
                cursor.execute(
                    """
                    SELECT clinical_source_json
                    FROM analisi
                    WHERE paziente_id = ?
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT 1
                    """,
                    (codice_paziente.strip(),),
                )
                r2 = cursor.fetchone()
                if r2:
                    cs = r2[0]
            except Exception:
                cs = None
            conn.close()
            if not row:
                return empty
            soap, codici = row[0], row[1]
            if isinstance(soap, str):
                try:
                    soap = json.loads(soap)
                except Exception:
                    soap = {}
            if isinstance(codici, str):
                try:
                    codici = json.loads(codici)
                except Exception:
                    codici = []
            if isinstance(cs, str):
                try:
                    cs = json.loads(cs)
                except Exception:
                    cs = {}
            from core.checkin_problema_principale import sintomi_checkin_da_analisi

            return sintomi_checkin_da_analisi(
                {
                    "analisi_soap": soap,
                    "codici_icd": codici,
                    "clinical_source_json": cs,
                }
            )
        except Exception:
            return empty

    def salva_risposte_questionario(self, assegnazione_id: int, codice_paziente: str, risposte: dict) -> bool:
        """Salva risposte (domanda_id -> valore) e marca assegnazione come compilata."""
        ass = self.get_assegnazione_for_portale(assegnazione_id, codice_paziente)
        if not ass:
            return False
        if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return False
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            for domanda_id, valore in risposte.items():
                if valore is None:
                    continue
                if isinstance(valore, (list, dict)):
                    valore = json.dumps(valore)
                else:
                    valore = str(valore).strip()
                if not valore:
                    continue
                cursor.execute(
                    'INSERT INTO portale_questionari_risposte (assegnazione_id, domanda_id, valore) VALUES (?, ?, ?)',
                    (assegnazione_id, domanda_id, valore[:10000]),
                )
            cursor.execute(
                "UPDATE portale_questionari_assegnati SET stato = 'compilato', data_compilazione = ? WHERE id = ?",
                (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), assegnazione_id),
            )
            conn.commit()
            conn.close()
            try:
                from core.database import DatabaseManager
                from models.questionari_portale import QuestionariPortaleModel
                dbm = DatabaseManager(self.db_clinica_path)
                qm = QuestionariPortaleModel(dbm)
                qm.sync_compilazione_portale_a_metriche_storico(assegnazione_id, codice_paziente)
            except Exception as sync_e:
                self.logger.log_error(
                    error=sync_e,
                    action="salva_risposte_questionario_sync_storico",
                    paziente_id=codice_paziente,
                )
            return True
        except Exception:
            return False

    def get_logo_referente_portale(self, codice_paziente: str) -> Optional[str]:
        """
        Restituisce il path del logo personalizzato del professionista referente del paziente.
        """
        if not valid_codice_paziente(codice_paziente) or not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return None
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute(
                    'SELECT terapista_referente_id FROM pazienti WHERE id = ? AND data_eliminazione IS NULL',
                    (codice_paziente,)
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None
                referente_id = row[0]
                cursor.execute(
                    'SELECT logo_personalizzato FROM utenti WHERE id = ? AND logo_personalizzato IS NOT NULL AND logo_personalizzato != \'\'',
                    (referente_id,)
                )
                logo_row = cursor.fetchone()
                if not logo_row or not logo_row[0]:
                    return None
                path = logo_row[0].strip()
                return path if os.path.exists(path) else None
            finally:
                conn.close()
        except Exception:
            return None

    def get_dati_referente_portale(self, codice_paziente: str) -> Optional[Dict]:
        """
        Restituisce nome, cognome, struttura e footer_report del professionista referente del paziente.
        """
        if not valid_codice_paziente(codice_paziente) or not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
            return None
        try:
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "SELECT terapista_referente_id FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
                    (codice_paziente,),
                )
                row = cursor.fetchone()
                if not row or not row[0]:
                    return None
                referente_id = row[0]
                cursor.execute(
                    "SELECT nome, cognome, struttura, footer_report FROM utenti WHERE id = ?",
                    (referente_id,),
                )
                ref = cursor.fetchone()
                if not ref:
                    return None
                columns = ["nome", "cognome", "struttura", "footer_report"]
                out = dict(zip(columns, ref))
                out["nome"] = out.get("nome") or ""
                out["cognome"] = out.get("cognome") or ""
                out["struttura"] = out.get("struttura") or ""
                out["footer_report"] = (out.get("footer_report") or "").strip() or None
                return out
            finally:
                conn.close()
        except Exception:
            return None

    def sincronizza_codici_paziente(self) -> Dict:
        """
        Sincronizza codici paziente tra app clinica e anagrafica
        
        Returns:
            Dict con statistiche sincronizzazione
        """
        stats = {
            'solo_clinica': [],
            'solo_anagrafica': [],
            'entrambe': [],
            'errori': []
        }
        
        try:
            # Ottieni codici da app clinica
            codici_clinica = self._get_codici_clinica()
            
            # Ottieni codici da app anagrafica
            codici_anagrafica = self._get_codici_anagrafica()
            
            # Trova discrepanze
            solo_clinica = set(codici_clinica) - set(codici_anagrafica)
            solo_anagrafica = set(codici_anagrafica) - set(codici_clinica)
            entrambe = set(codici_clinica) & set(codici_anagrafica)
            
            stats['solo_clinica'] = list(solo_clinica)
            stats['solo_anagrafica'] = list(solo_anagrafica)
            stats['entrambe'] = list(entrambe)
            
            # Aggiorna database sincronizzazione
            if self.mode == 'database' and self.db_anagrafica_path:
                self._aggiorna_sync_database(stats)
            
            self.logger.log_info(
                message="Sincronizzazione codici paziente completata",
                details=stats
            )
            
        except Exception as e:
            stats['errori'].append(str(e))
            self.logger.log_error(
                error=e,
                action='sincronizza_codici'
            )
        
        return stats
    
    def _get_codici_clinica(self) -> List[str]:
        """Ottieni tutti i codici paziente dall'app clinica"""
        try:
            if not os.path.exists(self.db_clinica_path):
                return []
            
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT id FROM pazienti 
                WHERE data_eliminazione IS NULL
            ''')
            
            codici = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            return codici
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_codici_clinica'
            )
            return []
    
    def _get_codici_anagrafica(self) -> List[str]:
        """Ottieni tutti i codici paziente dall'app anagrafica"""
        if self.mode == 'api':
            return self._get_codici_via_api()
        
        try:
            if not self.db_anagrafica_path or not os.path.exists(self.db_anagrafica_path):
                return []
            
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT codice_paziente FROM pazienti_anagrafica 
                WHERE data_eliminazione IS NULL
            ''')
            
            codici = [row[0] for row in cursor.fetchall()]
            conn.close()
            
            return codici
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_codici_anagrafica'
            )
            return []
    
    def _get_codici_via_api(self) -> List[str]:
        """Ottieni codici paziente via API"""
        try:
            import requests
            
            response = requests.get(
                f"{self.api_url}/api/pazienti/codici",
                timeout=10
            )
            
            if response.status_code == 200:
                data = response.json()
                return data.get('codici', [])
            
            return []
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_codici_api',
                context={'api_url': self.api_url}
            )
            return []
    
    def _aggiorna_sync_database(self, stats: Dict):
        """Aggiorna database sincronizzazione"""
        try:
            if not self.db_anagrafica_path:
                return
            
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            
            # Aggiorna tutti i codici
            all_codici = set(stats['solo_clinica'] + stats['solo_anagrafica'] + stats['entrambe'])
            
            for codice in all_codici:
                esiste_clinica = codice in stats['entrambe'] or codice in stats['solo_clinica']
                esiste_anagrafica = codice in stats['entrambe'] or codice in stats['solo_anagrafica']
                
                cursor.execute('''
                    INSERT OR REPLACE INTO sync_codici_paziente
                    (codice_paziente, esiste_clinica, esiste_anagrafica, data_sync)
                    VALUES (?, ?, ?, ?)
                ''', (
                    codice,
                    1 if esiste_clinica else 0,
                    1 if esiste_anagrafica else 0,
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                ))
            
            conn.commit()
            conn.close()
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='aggiorna_sync_database'
            )
    
    def get_dati_anagrafici(self, codice_paziente: str) -> Optional[Dict]:
        """
        Ottiene dati anagrafici per un codice paziente
        
        Args:
            codice_paziente: Codice paziente (P-XXXXXX)
        
        Returns:
            Dict con dati anagrafici o None
        """
        if not valid_codice_paziente(codice_paziente):
            return None
        if self.mode == 'api':
            return self._get_dati_anagrafici_via_api(codice_paziente)
        
        try:
            if not self.db_anagrafica_path or not os.path.exists(self.db_anagrafica_path):
                return None
            
            conn = sqlite3.connect(self.db_anagrafica_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT 
                    codice_paziente, nome, cognome, codice_fiscale,
                    telefono, email, indirizzo_completo, data_nascita
                FROM pazienti_anagrafica
                WHERE codice_paziente = ? AND data_eliminazione IS NULL
            ''', (codice_paziente,))
            
            row = cursor.fetchone()
            conn.close()
            
            if row:
                return dict(row)
            
            return None
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_dati_anagrafici',
                context={'codice_paziente': codice_paziente}
            )
            return None
    
    def _get_dati_anagrafici_via_api(self, codice_paziente: str) -> Optional[Dict]:
        """Ottiene dati anagrafici via API"""
        try:
            import requests
            
            response = requests.get(
                f"{self.api_url}/api/paziente/{codice_paziente}",
                timeout=5
            )
            
            if response.status_code == 200:
                return response.json()
            
            return None
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='get_dati_anagrafici_api',
                context={'codice_paziente': codice_paziente}
            )
            return None
    
    def elenco_orfani_anagrafica_vs_clinica(self) -> Dict[str, List[Dict]]:
        """
        Confronta anagrafiche attive con la tabella clinica ``pazienti``.

        Returns:
            ``inseribili``: codice presente in ``pazienti_anagrafica`` e assente del tutto da ``pazienti``
            (si può creare la scheda minima con :meth:`crea_solo_codice_in_clinica`).
            ``solo_eliminata_clinica``: esiste ``pazienti.id`` ma con ``data_eliminazione`` valorizzata
            (serve ripristino manuale, non un secondo INSERT).
        """
        out_inseribili: List[Dict] = []
        out_eliminati: List[Dict] = []
        if not self.db_anagrafica_path or not os.path.exists(self.db_anagrafica_path):
            return {"inseribili": out_inseribili, "solo_eliminata_clinica": out_eliminati}
        if not os.path.exists(self.db_clinica_path):
            return {"inseribili": out_inseribili, "solo_eliminata_clinica": out_eliminati}
        try:
            conn_a = sqlite3.connect(self.db_anagrafica_path)
            cur_a = conn_a.cursor()
            cur_a.execute(
                """
                SELECT codice_paziente, creato_da
                FROM pazienti_anagrafica
                WHERE data_eliminazione IS NULL
                ORDER BY codice_paziente
                """
            )
            rows = [(str(r[0]).strip(), r[1]) for r in cur_a.fetchall() if r and r[0]]
            conn_a.close()
        except Exception as e:
            self.logger.log_error(error=e, action="elenco_orfani_anagrafica_vs_clinica", context={})
            return {"inseribili": out_inseribili, "solo_eliminata_clinica": out_eliminati}

        codes = [c for c, _ in rows if valid_codice_paziente(c)]
        clinica_by_id: Dict[str, Optional[str]] = {}
        chunk_size = 400
        try:
            conn_c = sqlite3.connect(self.db_clinica_path)
            cur_c = conn_c.cursor()
            for i in range(0, len(codes), chunk_size):
                chunk = codes[i : i + chunk_size]
                ph = ",".join(["?"] * len(chunk))
                cur_c.execute(
                    f"SELECT id, data_eliminazione FROM pazienti WHERE id IN ({ph})",
                    chunk,
                )
                for rid, del_at in cur_c.fetchall():
                    clinica_by_id[str(rid).strip()] = del_at
            conn_c.close()
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="elenco_orfani_anagrafica_vs_clinica_clinica",
                context={},
            )
            return {"inseribili": out_inseribili, "solo_eliminata_clinica": out_eliminati}

        for codice, creato_da in rows:
            if not valid_codice_paziente(codice):
                continue
            info = {"codice_paziente": codice, "creato_da_anagrafica": creato_da}
            if codice not in clinica_by_id:
                out_inseribili.append(info)
            elif clinica_by_id[codice] is not None and str(clinica_by_id[codice]).strip() != "":
                out_eliminati.append(info)
        return {"inseribili": out_inseribili, "solo_eliminata_clinica": out_eliminati}

    def allinea_orfani_con_scheda_clinica_minima(
        self,
        *,
        default_user_id: Optional[int] = None,
        dry_run: bool = True,
    ) -> Dict[str, object]:
        """
        Per ogni voce ``inseribili`` da :meth:`elenco_orfani_anagrafica_vs_clinica`, crea in clinica
        il record minimo (:meth:`crea_solo_codice_in_clinica`).

        ``creato_da_anagrafica`` deve esistere in ``utenti``; altrimenti si usa ``default_user_id``.
        """
        bucket = self.elenco_orfani_anagrafica_vs_clinica()
        inseribili = bucket["inseribili"]
        risultati_ok: List[str] = []
        risultati_ko: List[Tuple[str, str]] = []
        skipped: List[str] = []

        def _uid_ok(uid: Optional[int]) -> bool:
            if uid is None:
                return False
            try:
                conn = sqlite3.connect(self.db_clinica_path)
                cur = conn.cursor()
                cur.execute("SELECT 1 FROM utenti WHERE id = ? LIMIT 1", (int(uid),))
                ok = cur.fetchone() is not None
                conn.close()
                return ok
            except Exception:
                return False

        for item in inseribili:
            codice = item["codice_paziente"]
            cand = item.get("creato_da_anagrafica")
            uid = int(cand) if cand is not None and str(cand).strip() != "" else None
            if not _uid_ok(uid):
                uid = default_user_id if _uid_ok(default_user_id) else None
            if uid is None:
                skipped.append(codice)
                continue
            if dry_run:
                risultati_ok.append(codice)
                continue
            ok, msg = self.crea_solo_codice_in_clinica(codice, user_id=uid)
            if ok:
                risultati_ok.append(codice)
            else:
                risultati_ko.append((codice, msg))

        return {
            "dry_run": dry_run,
            "inseribili_contati": len(inseribili),
            "creati_o_simulati": risultati_ok,
            "errori": risultati_ko,
            "saltati_senza_utente_valido": skipped,
            "solo_eliminata_clinica": bucket["solo_eliminata_clinica"],
        }

    def crea_solo_codice_in_clinica(
        self,
        codice_paziente: str,
        user_id: Optional[int] = None,
        *,
        fase_progetto: Optional[str] = None,
        dati_sintetici: Optional[bool] = None,
    ) -> Tuple[bool, str]:
        """
        Crea in App Clinica solo il record minimo (id = codice) per un paziente.
        Usato quando l'identità nasce in Anagrafica: Anagrafica genera il codice,
        chiama questo metodo, poi crea il record in pazienti_anagrafica.
        Il dataset clinico resta senza PII; il codice è l'unico token di collegamento.

        Se ``fase_progetto`` / ``dati_sintetici`` assenti → Fase 1 + sintetici
        (default sicuro per sync). In Fase 2 l'UI passa il flag reale/inventato.
        """
        if not valid_codice_paziente(codice_paziente):
            return False, "Codice paziente non valido (solo formato P-XXXXXX ammesso)"
        try:
            codice_paziente = str(codice_paziente).strip()
            if self.verifica_codice_paziente_clinica(codice_paziente):
                return False, f"Codice {codice_paziente} già presente in App Clinica"
            if not os.path.exists(self.db_clinica_path):
                return False, "Database clinico non disponibile"
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            fase = (fase_progetto or "Fase 1").strip()
            if fase not in ("Fase 1", "Fase 2"):
                fase = "Fase 1"
            if fase == "Fase 1":
                ds_flag = 1
            elif dati_sintetici is None:
                ds_flag = 0
            else:
                ds_flag = 1 if dati_sintetici else 0
            conn = sqlite3.connect(self.db_clinica_path)
            cursor = conn.cursor()
            ref_tid = (
                terapista_referente_id_effettivo_per_creatore_conn(conn, user_id)
                if user_id is not None
                else None
            )
            terapista_ins = str(ref_tid) if ref_tid is not None else None
            cursor.execute('''
                INSERT INTO pazienti 
                (id, data_visita, eta, sesso, peso, altezza, note, creato_da,
                 data_primo_incontro, stato_trattamento, terapista_referente_id, numero_incontri,
                 fase_progetto, dati_sintetici, consenso_informato)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                codice_paziente,
                now[:10],
                None,
                None,
                None,
                None,
                None,
                user_id,
                now,
                'attivo',
                terapista_ins,
                '0',
                fase,
                ds_flag,
                0
            ))
            conn.commit()
            conn.close()
            self.logger.log_action(
                message=f"Record minimo creato in clinica: {codice_paziente}",
                action='crea_solo_codice_in_clinica',
                paziente_id=codice_paziente
            )
            return True, f"Codice {codice_paziente} registrato in App Clinica"
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='crea_solo_codice_in_clinica',
                context={'codice_paziente': codice_paziente}
            )
            return False, f"Errore: {str(e)}"
    
    def crea_collegamento_paziente(self, codice_paziente: str, 
                                   dati_anagrafici: Dict) -> Tuple[bool, str]:
        """
        Crea collegamento tra app clinica e anagrafica per un paziente
        
        Args:
            codice_paziente: Codice paziente (P-XXXXXX)
            dati_anagrafici: Dati anagrafici da salvare
        
        Returns:
            Tuple (successo, messaggio)
        """
        if not valid_codice_paziente(codice_paziente):
            return False, "Codice paziente non valido (solo formato P-XXXXXX ammesso)"
        # Verifica che il codice esista in app clinica
        if not self.verifica_codice_paziente_clinica(codice_paziente):
            return False, f"Codice paziente {codice_paziente} non trovato in app clinica"
        
        # Verifica che non esista già in app anagrafica
        if self.verifica_codice_paziente_anagrafica(codice_paziente):
            return False, f"Codice paziente {codice_paziente} già presente in app anagrafica"
        
        # Crea record in app anagrafica
        if self.mode == 'api':
            return self._crea_paziente_via_api(codice_paziente, dati_anagrafici)
        
        try:
            if not self.db_anagrafica_path:
                return False, "Database anagrafico non configurato"
            
            conn = sqlite3.connect(self.db_anagrafica_path)
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO pazienti_anagrafica
                (codice_paziente, nome, cognome, codice_fiscale, telefono, email,
                 indirizzo_completo, data_nascita, data_registrazione)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                codice_paziente,
                dati_anagrafici.get('nome'),
                dati_anagrafici.get('cognome'),
                dati_anagrafici.get('codice_fiscale'),
                dati_anagrafici.get('telefono'),
                dati_anagrafici.get('email'),
                dati_anagrafici.get('indirizzo_completo'),
                dati_anagrafici.get('data_nascita'),
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ))
            
            conn.commit()
            conn.close()
            
            self.logger.log_action(
                message=f"Collegamento paziente creato: {codice_paziente}",
                action='crea_collegamento',
                paziente_id=codice_paziente
            )
            
            return True, f"Paziente {codice_paziente} collegato con successo"
            
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='crea_collegamento',
                context={'codice_paziente': codice_paziente}
            )
            return False, f"Errore nella creazione collegamento: {str(e)}"
    
    def _crea_paziente_via_api(self, codice_paziente: str, dati_anagrafici: Dict) -> Tuple[bool, str]:
        """Crea paziente anagrafico via API"""
        try:
            import requests
            
            response = requests.post(
                f"{self.api_url}/api/paziente",
                json={
                    'codice_paziente': codice_paziente,
                    **dati_anagrafici
                },
                timeout=10
            )
            
            if response.status_code == 201:
                return True, f"Paziente {codice_paziente} creato via API"
            
            error_msg = response.json().get('error', 'Errore sconosciuto')
            return False, f"Errore API: {error_msg}"
            
        except Exception as e:
            return False, f"Errore connessione API: {str(e)}"

    def sync_eta_clinica_da_data_nascita(
        self,
        codice_paziente: str,
        data_nascita: Optional[Any] = None,
    ) -> Optional[int]:
        """
        Calcola l'età da ``data_nascita`` (anagrafica) e aggiorna ``pazienti.eta`` in Clinica.

        Se ``data_nascita`` è None, la legge da ``pazienti_anagrafica``.
        Restituisce l'età sincronizzata, oppure None.
        """
        if not valid_codice_paziente(codice_paziente):
            return None
        codice = str(codice_paziente).strip().upper()
        try:
            from core.date_utils import DateUtils

            dn = data_nascita
            if dn is None:
                dati = self.get_dati_anagrafici(codice)
                dn = (dati or {}).get("data_nascita") if isinstance(dati, dict) else None
            eta = DateUtils.eta_da_data_nascita(dn)
            if eta is None:
                return None
            if not self.db_clinica_path or not os.path.exists(self.db_clinica_path):
                return eta
            if not self.verifica_codice_paziente_clinica(codice):
                return eta
            conn = sqlite3.connect(self.db_clinica_path)
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE pazienti
                    SET eta = ?
                    WHERE id = ?
                      AND data_eliminazione IS NULL
                      AND (eta IS NULL OR CAST(eta AS INTEGER) != ?)
                    """,
                    (eta, codice, eta),
                )
                conn.commit()
            finally:
                conn.close()
            return eta
        except Exception as e:
            self.logger.log_error(
                error=e,
                action="sync_eta_clinica_da_data_nascita",
                context={"codice_paziente": codice},
            )
            return None
    
    def get_statistiche_sincronizzazione(self) -> Dict:
        """
        Ottiene statistiche sulla sincronizzazione tra le app
        
        Returns:
            Dict con statistiche
        """
        stats = self.sincronizza_codici_paziente()
        
        return {
            'totale_clinica': len(stats['solo_clinica']) + len(stats['entrambe']),
            'totale_anagrafica': len(stats['solo_anagrafica']) + len(stats['entrambe']),
            'solo_clinica': len(stats['solo_clinica']),
            'solo_anagrafica': len(stats['solo_anagrafica']),
            'entrambe': len(stats['entrambe']),
            'codici_solo_clinica': stats['solo_clinica'],
            'codici_solo_anagrafica': stats['solo_anagrafica'],
            'modo_comunicazione': self.mode
        }
