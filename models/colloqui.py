import sqlite3
from datetime import datetime
import json
import logging
from typing import Optional
import streamlit as st  # Per cache
from core.date_utils import DateUtils
from core.validators import InputValidator, ValidationError

# Privacy by Design - Import anonimizzazione
from core.privacy_anonymizer import PrivacyAnonymizer

# Configura logger
logger = logging.getLogger(__name__)

# Ordine colonne per SELECT esplicita (allineato a migrazioni ALTER)
COLLOQUI_SELECT_FIELDS = (
    "id",
    "paziente_id",
    "data_colloquio",
    "testo_colloquio",
    "tipo_colloquio",
    "durata_minuti",
    "note_operatore",
    "data_creazione",
    "data_analisi",
    "sintesi_automatica",
    "temi_principali",
    "score_complessita",
    "evoluzione_sintomi",
    "stato_emotivo",
    "modalita_classificazione",
    "tipo_rilevazione_anatomica",
    "testo_colloquio_grezzo",
    "testo_colloquio_pulito",
    "testo_colloquio_pulito_verificato",
    "testo_colloquio_pulito_verificato_at",
    "step1_snapshot_json",
    "profilo_percorso_json",
    "acquisizione_modo",
    "acquisizione_segmenti_json",
)


class ColloquioModel:
    def __init__(self, db_manager):
        """Costruttore che accetta il database manager"""
        self.db = db_manager
        # 🔒 Privacy by Design - Inizializza anonimizzatore
        self.anonymizer = PrivacyAnonymizer()
        self._init_colloqui_table()
        self._init_scambi_dialogo_table()
        self._correggi_date_corrotte()  # 🆕 CORREZIONE AUTOMATICA DATE CORROTTE

    @staticmethod
    def _row_to_colloquio(row):
        if not row:
            return None
        from core.colloquio_archivio_testi import arricchisci_colloquio

        n = len(COLLOQUI_SELECT_FIELDS)
        if len(row) < n:
            row = tuple(row) + (None,) * (n - len(row))
        elif len(row) > n:
            row = row[:n]
        return arricchisci_colloquio(dict(zip(COLLOQUI_SELECT_FIELDS, row)))

    @staticmethod
    def _select_colloqui_sql():
        return ", ".join(COLLOQUI_SELECT_FIELDS)

    @staticmethod
    def invalidate_colloqui_list_cache(paziente_id):
        """
        Invalida la lista colloqui in session_state Streamlit.
        Necessario dopo INSERT/UPDATE/DELETE: get_colloqui_paziente e lo storico UI
        riusano la stessa chiave con TTL 30–60s, altrimenti il nuovo colloquio non compare.
        """
        if not paziente_id:
            return
        try:
            cache_key = f"colloqui_{paziente_id}"
            cache_time_key = f"{cache_key}_time"
            for k in (cache_key, cache_time_key):
                if k in st.session_state:
                    del st.session_state[k]
            try:
                from core.colloquio_cache_meta import invalidate_cache_meta_colloqui

                invalidate_cache_meta_colloqui(paziente_id)
            except Exception:
                for k in (
                    f"colloqui_meta_{paziente_id}",
                    f"colloqui_meta_{paziente_id}_time",
                    f"analisi_timeline_{paziente_id}",
                    f"analisi_timeline_{paziente_id}_time",
                ):
                    st.session_state.pop(k, None)
        except Exception:
            pass
    
    def _init_colloqui_table(self):
        """Inizializza la tabella colloqui con campi per sistema dialogue-based"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS colloqui (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_colloquio TIMESTAMP,                         -- MODIFICATO: PRIMA di testo_colloquio!
                    testo_colloquio TEXT NOT NULL,                    -- Testo originale (compatibilità)
                    tipo_colloquio TEXT,
                    durata_minuti INTEGER,
                    note_operatore TEXT,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_analisi TIMESTAMP,                           -- 🆕 DATA ANALISI AGGIUNTA
                    -- NUOVI CAMPI PER SISTEMA DIALOGUE-BASED --
                    sintesi_automatica TEXT,                          -- Sintesi generata da AI
                    temi_principali TEXT,                             -- Temi discussi (JSON)
                    score_complessita REAL,                           -- Score complessità incontro
                    evoluzione_sintomi TEXT,                          -- Evoluzione rispetto precedente
                    stato_emotivo TEXT,                               -- Stato emotivo rilevato
                    modalita_classificazione TEXT DEFAULT 'standard',  -- Modalità classificazione: 'standard' (ICD-11) o 'sportiva' (OSIICS)  
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            # Aggiungi i nuovi campi se non esistono (migration automatica)
            nuovi_campi = [
                ('sintesi_automatica', 'TEXT'),
                ('temi_principali', 'TEXT'),
                ('score_complessita', 'REAL'),
                ('evoluzione_sintomi', 'TEXT'),
                ('stato_emotivo', 'TEXT'),
                ('data_analisi', 'TIMESTAMP'),
                ('modalita_classificazione', "TEXT DEFAULT 'standard'"),  # 🆕 Modalità classificazione
                ('tipo_rilevazione_anatomica', "TEXT DEFAULT 'PTF,Disfunzione_Somatica,Trigger_Point'"),  # 🆕 Tipo rilevazione anatomica
                ('testo_colloquio_grezzo', 'TEXT'),
                ('testo_colloquio_pulito', 'TEXT'),
                ('testo_colloquio_pulito_verificato', 'INTEGER DEFAULT 0'),
                ('testo_colloquio_pulito_verificato_at', 'TIMESTAMP'),
                ('step1_snapshot_json', 'TEXT'),  # 🆕 Snapshot Step 1 stabile (estrazione clinica congelata) riusato nelle rianalisi
                ('step1_clinical_extract', 'TEXT'),
                ('step1_clinical_extract_json', 'TEXT'),
                ('step1_clinical_extract_hash', 'TEXT'),
                ('step1_clinical_extract_model', 'TEXT'),
                ('step1_clinical_extract_updated_at', 'TIMESTAMP'),
                ('step1_source_replaced', 'INTEGER DEFAULT 0'),
                ('step1_source_replaced_at', 'TIMESTAMP'),
                ('step1_source_original_chars', 'INTEGER'),
                ('profilo_percorso_json', 'TEXT'),  # Profilo seduta (operatore): tipo/natura per colloquio
                ('acquisizione_modo', "TEXT DEFAULT 'colloquio'"),  # colloquio | solo_terapista
                ('acquisizione_segmenti_json', 'TEXT'),  # meta span mic clinico_o
            ]
            
            for campo, tipo in nuovi_campi:
                try:
                    cursor.execute(f'ALTER TABLE colloqui ADD COLUMN {campo} {tipo}')
                    logger.info(f"Campo {campo} aggiunto alla tabella colloqui")
                except Exception as e:
                    # Il campo esiste già, continua
                    pass
            
            conn.commit()

    def _init_scambi_dialogo_table(self):
        """Inizializza la tabella per gli scambi dialogici paziente-terapista"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS scambi_dialogo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    colloquio_id INTEGER NOT NULL,
                    tipo_attore TEXT NOT NULL,                       -- 'paziente' o 'terapista'
                    contenuto TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tipo_contenuto TEXT DEFAULT 'testo',             -- 'testo', 'domanda', 'risposta', 'osservazione'
                    sequenza INTEGER NOT NULL,                       -- Ordine nello scambio
                    emoticon TEXT,                                   -- Emoticon/indicatore emotivo
                    importanza INTEGER DEFAULT 1,                    -- 1-5 (importanza clinica)
                    FOREIGN KEY (colloquio_id) REFERENCES colloqui (id) ON DELETE CASCADE
                )
            ''')
            
            conn.commit()

    def _correggi_date_corrotte(self):
        """CORREZIONE AUTOMATICA: Sistema le date corrotte nel database"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Conta i record con date problematiche
                cursor.execute('''
                    SELECT COUNT(*) as problematiche 
                    FROM colloqui 
                    WHERE data_colloquio IS NULL 
                       OR TRIM(data_colloquio) = '' 
                       OR LOWER(TRIM(data_colloquio)) IN ('none', 'null', 'undefined')
                ''')
                count_problematiche = cursor.fetchone()[0]
                
                # SOLO PER COLLOQUI VERAMENTE SENZA DATA
                if count_problematiche > 0:
                    cursor.execute('''
                        UPDATE colloqui 
                        SET data_colloquio = datetime('now') 
                        WHERE data_colloquio IS NULL 
                           OR TRIM(data_colloquio) = '' 
                           OR LOWER(TRIM(data_colloquio)) IN ('none', 'null', 'undefined')
                    ''')
                    
                    righe_corrette = cursor.rowcount
                    conn.commit()
                    
                    if righe_corrette > 0:
                        logger.info(f"Corrette {righe_corrette} date corrotte nella tabella colloqui")
                    
                    return righe_corrette
                else:
                    return 0
                
        except Exception as e:
            logger.error(f"Errore nella correzione date corrotte: {e}")
            return 0

    def _formatta_data_sicura(self, data_input):
        """🆕 FORMATTAZIONE SICURA: Converte qualsiasi input data in formato DB sicuro"""
        if data_input is None:
            return None
        
        try:
            # Se è una stringa
            if isinstance(data_input, str):
                data_input = data_input.strip()
                
                if not data_input or data_input.lower() in ['none', 'null', '']:
                    return None
                
                # Prova a parsare per verificare che sia valida
                try:
                    # Prova vari formati
                    for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S.%f']:
                        try:
                            dt = datetime.strptime(data_input, fmt)
                            result = dt.strftime('%Y-%m-%d %H:%M:%S')
                            return result
                        except:
                            continue
                    
                    return None
                        
                except Exception as e:
                    logger.warning(f"Errore parsing data '{data_input}': {e}")
                    return None
            
            # Se è un oggetto datetime
            elif isinstance(data_input, datetime):
                result = data_input.strftime('%Y-%m-%d %H:%M:%S')
                return result
            
            # Altri casi
            else:
                logger.warning(f"Tipo sconosciuto {type(data_input)} per '{data_input}'")
                return None
                
        except Exception as e:
            logger.error(f"Errore generale in _formatta_data_sicura per '{data_input}': {e}")
            return None

    
    def salva_colloquio_semplificato(
        self,
        paziente_id,
        testo_colloquio,
        data_colloquio=None,
        data_analisi=None,
        tipo_colloquio="Colloquio Anamnestico",
        modalita_classificazione="standard",
        tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point",
        acquisizione_modo=None,
        acquisizione_segmenti_json=None,
        note_operatore=None,
    ):
        """
        Salva un colloquio unificato nel database (versione semplificata).
        ✅ AGGIORNATO: Usa DateUtils e validazione input
        
        Args:
            paziente_id: ID del paziente
            testo_colloquio: Testo del colloquio da salvare
            data_colloquio: Data del colloquio (opzionale, default ora corrente)
            data_analisi: Data dell'analisi (opzionale)
            tipo_colloquio: Tipo di colloquio - "Colloquio Anamnestico" o "Valutazione Palpatoria"
            modalita_classificazione: Modalità classificazione - "standard" (ICD-11) o "sportiva" (OSIICS)
            acquisizione_modo: ``colloquio`` | ``solo_terapista`` (default ``colloquio``; no UI select)
            acquisizione_segmenti_json: meta JSON span mic ``clinico_o``
            note_operatore: note / reinterpretazione clinico (campo separato dal grezzo)
            
        Returns:
            Tupla (id_colloquio, num_sostituzioni_anonimizzazione): id inserito o None in caso di errore;
            num_sostituzioni_anonimizzazione è len(mappa) restituita dall'anonimizzatore (0 se errore o vuoto).
        """
        try:
            # ✅ VALIDAZIONE INPUT
            errori = InputValidator.validate_colloquio_data(paziente_id, testo_colloquio, data_colloquio)
            if errori:
                logger.error(f"Errore validazione colloquio: {', '.join(errori)}")
                logger.error(f"Errori validazione: {', '.join(errori)}")
                return None, 0
            
            # ✅ FORMATTAZIONE DATE CON DateUtils
            data_colloquio_formattata = DateUtils.format_for_db(data_colloquio) or DateUtils.get_current_timestamp()
            data_analisi_formattata = DateUtils.format_for_db(data_analisi)
            
            num_sostituzioni_anon = 0
            # 🔒 PRIVACY BY DESIGN - Anonimizza il testo PRIMA del salvataggio nel database
            try:
                # Usa la data del colloquio come riferimento per calcolo date relative
                data_riferimento = None
                if data_colloquio:
                    if isinstance(data_colloquio, str):
                        # Prova a parsare la data
                        try:
                            data_riferimento = datetime.strptime(data_colloquio, '%Y-%m-%d %H:%M:%S')
                        except:
                            try:
                                data_riferimento = datetime.strptime(data_colloquio, '%Y-%m-%d')
                            except:
                                data_riferimento = datetime.now()
                    elif isinstance(data_colloquio, datetime):
                        data_riferimento = data_colloquio
                    else:
                        data_riferimento = datetime.now()
                else:
                    data_riferimento = datetime.now()
                
                # Anonimizza il testo
                testo_anonimizzato, substitutions = self.anonymizer.anonymize_text(
                    testo_colloquio, 
                    paziente_id, 
                    data_riferimento=data_riferimento
                )
                
                num_sostituzioni_anon = len(substitutions) if substitutions else 0
                if substitutions:
                    logger.info(f"Anonimizzazione colloquio: {num_sostituzioni_anon} sostituzioni per paziente {paziente_id}")
                
                testo_grezzo = testo_anonimizzato.strip()
                
            except Exception as e:
                logger.error(f"Errore durante anonimizzazione colloquio: {e}")
                testo_grezzo = testo_colloquio.strip()
                num_sostituzioni_anon = 0

            try:
                from core.acquisizione_sessione import canonicalize_segment_markers

                testo_grezzo = canonicalize_segment_markers(testo_grezzo)
            except Exception:
                pass

            testo_clean = testo_grezzo
            # Referto pulito: solo da Step 1 AI dopo analisi — non copiare il grezzo
            testo_pulito_bozza = None
            _notes = (str(note_operatore).strip() if note_operatore is not None else "") or None
            
            # Calcola durata approssimativa (circa 1 minuto ogni 100 caratteri)
            durata_minuti = max(1, len(testo_grezzo) // 100)
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()

                # Compatibilità schema: inserisce solo colonne presenti nel DB corrente.
                cursor.execute("PRAGMA table_info(colloqui)")
                colonne_presenti = {row[1] for row in cursor.fetchall()}

                try:
                    from core.acquisizione_sessione import normalize_modo

                    _acq_modo = normalize_modo(acquisizione_modo)
                except Exception:
                    _acq_modo = "colloquio"
                _acq_seg = None
                if acquisizione_segmenti_json is not None:
                    _acq_seg = str(acquisizione_segmenti_json).strip() or None
                # Se manca meta JSON, deriva span dai marcatori nel grezzo
                if not _acq_seg:
                    try:
                        from core.acquisizione_sessione import (
                            parse_segment_spans,
                            segmenti_to_json,
                        )

                        _spans = parse_segment_spans(testo_grezzo)
                        if _spans:
                            _acq_seg = segmenti_to_json(
                                [
                                    {
                                        "source_segment": s["source_segment"],
                                        "start": s["start"],
                                        "end": s["end"],
                                        "text": (s.get("text") or "")[:500],
                                    }
                                    for s in _spans
                                ]
                            )
                    except Exception:
                        _acq_seg = None

                valori = {
                    "paziente_id": paziente_id,
                    "data_colloquio": data_colloquio_formattata,
                    "testo_colloquio": testo_clean,
                    "testo_colloquio_grezzo": testo_grezzo,
                    "testo_colloquio_pulito": testo_pulito_bozza,
                    "testo_colloquio_pulito_verificato": 0,
                    "tipo_colloquio": tipo_colloquio,
                    "durata_minuti": durata_minuti,
                    "note_operatore": _notes,
                    "data_analisi": data_analisi_formattata,
                    "modalita_classificazione": modalita_classificazione,
                    "tipo_rilevazione_anatomica": tipo_rilevazione_anatomica,
                    "acquisizione_modo": _acq_modo,
                    "acquisizione_segmenti_json": _acq_seg,
                }

                colonne_insert = [c for c in valori.keys() if c in colonne_presenti]
                placeholders = ", ".join(["?"] * len(colonne_insert))
                sql = f"INSERT INTO colloqui ({', '.join(colonne_insert)}) VALUES ({placeholders})"
                params = tuple(valori[c] for c in colonne_insert)
                cursor.execute(sql, params)
                
                colloquio_id = cursor.lastrowid
                conn.commit()

                self.invalidate_colloqui_list_cache(paziente_id)
                
                # Log del successo
                logger.info(f"Colloquio salvato con ID {colloquio_id} per paziente {paziente_id}")
                
                return colloquio_id, num_sostituzioni_anon
                
        except Exception as e:
            # Log dell'errore
            logger.error(f"Errore salvataggio colloquio per {paziente_id}: {str(e)}")
            
            return None, 0


    def _sembra_data(self, testo):
        """Controlla se una stringa sembra una data"""
        if not testo or not isinstance(testo, str):
            return False
        
        testo = testo.strip()
        
        # Pattern data: YYYY-MM-DD HH:MM:SS
        import re
        pattern_data = r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$'
        pattern_data_semplice = r'^\d{4}-\d{2}-\d{2}$'
        
        if re.match(pattern_data, testo) or re.match(pattern_data_semplice, testo):
            return True
        
        # Controllo manuale
        parti = testo.split()
        if len(parti) >= 2 and ':' in parti[1]:
            return True
        
        return False

    def salva_colloquio(
        self,
        paziente_id,
        testo_colloquio,
        tipo_colloquio="Unificato",
        durata_minuti=None,
        note_operatore=None,
        data_colloquio=None,
        modalita_classificazione="standard",
        acquisizione_modo=None,
        acquisizione_segmenti_json=None,
    ):
        """
        Metodo compatibile che usa il nuovo sistema semplificato.
        ✅ AGGIORNATO: Wrapper per salva_colloquio_semplificato (ritorna tupla id, n_sostituzioni_anon).
        """
        return self.salva_colloquio_semplificato(
            paziente_id,
            testo_colloquio,
            data_colloquio,
            None,
            tipo_colloquio,
            modalita_classificazione,
            acquisizione_modo=acquisizione_modo,
            acquisizione_segmenti_json=acquisizione_segmenti_json,
            note_operatore=note_operatore,
        )

    def aggiorna_testo_colloquio_pulito(self, colloquio_id, testo: str, *, origine: str = "manuale") -> bool:
        """
        Aggiorna solo la bozza/estratto pulito (Step 1 o modifica terapista).
        Il grezzo resta fino a `verifica_pulizia_colloquio`.

        origine='ai': salvataggio automatico post-analisi — valida solo struttura, non similarità al grezzo.
        origine='manuale': validazione completa (struttura + non copia del grezzo).
        """
        if colloquio_id is None or testo is None:
            return False
        from core.colloquio_archivio_testi import (
            normalizza_referto_step1,
            referto_valido_per_archivio,
            testo_grezzo as _testo_grezzo_coll,
        )
        from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

        testo_s = normalizza_referto_step1(str(testo).strip())
        if not testo_s:
            testo_s = str(testo).strip()
        if not testo_s:
            return False
        paziente_id = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cols = self._select_colloqui_sql()
                cursor.execute(
                    f"SELECT {cols} FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cursor.fetchone()
                coll = self._row_to_colloquio(row) if row else {}
                paziente_id = coll.get("paziente_id") if coll else None
                grezzo = _testo_grezzo_coll(coll) if coll else ""
                if origine == "ai":
                    if not sembra_trascrizione_clinica_organizzata(testo_s):
                        logger.warning(
                            "Rifiutato salvataggio AI colloquio %s: struttura Step 1 assente",
                            colloquio_id,
                        )
                        return False
                else:
                    ok, msg = referto_valido_per_archivio(grezzo, testo_s)
                    if not ok:
                        logger.warning(
                            "Rifiutato aggiornamento referto colloquio %s: %s",
                            colloquio_id,
                            msg,
                        )
                        return False
                cursor.execute(
                    """
                    UPDATE colloqui
                    SET testo_colloquio_pulito = ?,
                        durata_minuti = ?,
                        testo_colloquio_pulito_verificato = 0
                    WHERE id = ?
                    """,
                    (testo_s, max(1, len(testo_s) // 100), colloquio_id),
                )
                conn.commit()
            if paziente_id:
                self.invalidate_colloqui_list_cache(paziente_id)
            logger.info("Testo colloquio pulito aggiornato (in attesa verifica) id=%s", colloquio_id)
            return True
        except Exception as e:
            logger.error(f"Errore aggiorna_testo_colloquio_pulito {colloquio_id}: {e}")
            return False

    def aggiorna_testo_colloquio(self, colloquio_id, testo: str) -> bool:
        """Alias retrocompatibile → aggiorna bozza pulita."""
        return self.aggiorna_testo_colloquio_pulito(colloquio_id, testo)

    def get_step1_snapshot(self, colloquio_id) -> dict | None:
        """
        Restituisce lo snapshot Step 1 stabile (estrazione clinica congelata) del colloquio.

        Lo snapshot è prodotto alla prima analisi e riusato nelle rianalisi successive,
        così la trascrizione organizzata Step 1 (e quindi la SOAP a valle) resta stabile.
        Ritorna None se assente o non decodificabile.
        """
        if colloquio_id is None:
            return None
        try:
            import json

            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT step1_snapshot_json FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cursor.fetchone()
            if not row or not row[0]:
                return None
            data = json.loads(row[0])
            return data if isinstance(data, dict) else None
        except Exception as e:
            logger.warning("get_step1_snapshot %s: %s", colloquio_id, e)
            return None

    def salva_step1_snapshot(self, colloquio_id, snapshot: dict, *, overwrite: bool = True) -> bool:
        """
        Persiste lo snapshot Step 1 stabile sul colloquio.

        overwrite=False: non sovrascrive uno snapshot già presente (utile per congelare
        il primo Step 1). overwrite=True (default): aggiorna sempre (es. input cambiato).
        """
        if colloquio_id is None or not isinstance(snapshot, dict):
            return False
        try:
            import json

            blob = json.dumps(snapshot, ensure_ascii=False)
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if not overwrite:
                    cursor.execute(
                        "SELECT step1_snapshot_json FROM colloqui WHERE id = ?",
                        (colloquio_id,),
                    )
                    row = cursor.fetchone()
                    if row and row[0]:
                        return False
                cursor.execute(
                    "UPDATE colloqui SET step1_snapshot_json = ? WHERE id = ?",
                    (blob, colloquio_id),
                )
                conn.commit()
            logger.info("Snapshot Step 1 salvato per colloquio %s", colloquio_id)
            return True
        except Exception as e:
            logger.error("salva_step1_snapshot %s: %s", colloquio_id, e)
            return False

    def cancella_step1_snapshot(self, colloquio_id) -> bool:
        """Invalida lo snapshot Step 1: la prossima analisi rigenera l'estrazione clinica."""
        if colloquio_id is None:
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE colloqui SET step1_snapshot_json = NULL WHERE id = ?",
                    (colloquio_id,),
                )
                conn.commit()
            return True
        except Exception as e:
            logger.error("cancella_step1_snapshot %s: %s", colloquio_id, e)
            return False

    def _clear_step1_cache_columns_sql(self) -> str:
        return """
            step1_snapshot_json = NULL,
            step1_clinical_extract = NULL,
            step1_clinical_extract_json = NULL,
            step1_clinical_extract_hash = NULL,
            step1_clinical_extract_model = NULL,
            step1_clinical_extract_updated_at = NULL,
            step1_source_replaced = 0,
            step1_source_replaced_at = NULL
        """

    def apply_reset_step1_dopo_elimina_analisi_on_cursor(
        self, cursor, colloquio_id
    ) -> Optional[str]:
        """
        Pulisce artefatti Step 1 sul colloquio usando il cursor della transazione corrente.

        Ritorna ``paziente_id`` se l'UPDATE è stato eseguito, altrimenti ``None``.
        Non fa ``commit`` (lascia la gestione al chiamante).
        """
        if colloquio_id is None or cursor is None:
            return None
        cursor.execute(
            """
            SELECT paziente_id, testo_colloquio_grezzo,
                   COALESCE(testo_colloquio_pulito_verificato, 0)
            FROM colloqui WHERE id = ?
            """,
            (colloquio_id,),
        )
        row = cursor.fetchone()
        if not row:
            return None
        paziente_id, grezzo_raw, verificato = row[0], row[1], int(row[2] or 0)
        grezzo = str(grezzo_raw or "").strip()
        cache_sql = self._clear_step1_cache_columns_sql()
        if verificato:
            cursor.execute(
                f"""
                UPDATE colloqui
                SET data_analisi = NULL,
                    {cache_sql}
                WHERE id = ?
                """,
                (colloquio_id,),
            )
        elif grezzo:
            cursor.execute(
                f"""
                UPDATE colloqui
                SET data_analisi = NULL,
                    testo_colloquio = ?,
                    testo_colloquio_pulito = NULL,
                    testo_colloquio_pulito_verificato = 0,
                    testo_colloquio_pulito_verificato_at = NULL,
                    {cache_sql}
                WHERE id = ?
                """,
                (grezzo, colloquio_id),
            )
        else:
            cursor.execute(
                "SELECT testo_colloquio_pulito FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            pulito_only = cursor.fetchone()
            pulito_txt = str(pulito_only[0] or "").strip() if pulito_only else ""
            if pulito_txt:
                cursor.execute(
                    f"""
                    UPDATE colloqui
                    SET data_analisi = NULL,
                        testo_colloquio = ?,
                        testo_colloquio_pulito = NULL,
                        testo_colloquio_pulito_verificato = 0,
                        testo_colloquio_pulito_verificato_at = NULL,
                        {cache_sql}
                    WHERE id = ?
                    """,
                    (pulito_txt, colloquio_id),
                )
            else:
                cursor.execute(
                    f"""
                    UPDATE colloqui
                    SET data_analisi = NULL,
                        testo_colloquio_pulito = NULL,
                        testo_colloquio_pulito_verificato = 0,
                        testo_colloquio_pulito_verificato_at = NULL,
                        {cache_sql}
                    WHERE id = ?
                    """,
                    (colloquio_id,),
                )
        return str(paziente_id) if paziente_id is not None else ""

    def reset_step1_dopo_elimina_analisi(self, colloquio_id) -> bool:
        """
        Pulisce artefatti Step 1 sul colloquio dopo eliminazione analisi.

        - bozza non verificata e cache Step 1: sempre rimosse;
        - bozza verificata dal terapista: preservata;
        - se esiste grezzo archiviato, ripristina `testo_colloquio` (annulla minimizzazione post-Step1).

        Preferire ``apply_reset_step1_dopo_elimina_analisi_on_cursor`` nella stessa
        transazione del DELETE analisi (evita ``database is locked`` con Streamlit).
        """
        if colloquio_id is None:
            return False
        paziente_id = None
        last_err: Optional[Exception] = None
        for attempt in range(4):
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    paziente_id = self.apply_reset_step1_dopo_elimina_analisi_on_cursor(
                        cursor, colloquio_id
                    )
                    if paziente_id is None:
                        return False
                    conn.commit()
                self.invalidate_colloqui_list_cache(paziente_id or None)
                return True
            except Exception as e:
                last_err = e
                msg = str(e).lower()
                if "locked" in msg or "busy" in msg:
                    import time

                    time.sleep(0.15 * (attempt + 1))
                    continue
                logger.error("reset_step1_dopo_elimina_analisi %s: %s", colloquio_id, e)
                return False
        logger.error(
            "reset_step1_dopo_elimina_analisi %s: %s",
            colloquio_id,
            last_err,
        )
        return False

    def reset_step1_tutti_colloqui_paziente(self, paziente_id) -> int:
        """
        Reset Step 1 su tutti i colloqui del paziente (usato quando non restano analisi).

        Non tocca ``anamnesi_persistente`` (nota libera operatore).
        """
        if not paziente_id:
            return 0
        n = 0
        try:
            with self.db.get_connection() as conn:
                rows = conn.execute(
                    "SELECT id FROM colloqui WHERE paziente_id = ?",
                    (str(paziente_id),),
                ).fetchall()
            for row in rows or []:
                if self.reset_step1_dopo_elimina_analisi(row[0]):
                    n += 1
            try:
                with self.db.get_connection() as conn:
                    conn.execute(
                        """
                        DELETE FROM termini_nuovi_da_revisione
                        WHERE colloquio_id IN (
                            SELECT id FROM colloqui WHERE paziente_id = ?
                        )
                        """,
                        (str(paziente_id),),
                    )
                    conn.commit()
            except Exception:
                pass
            self.invalidate_colloqui_list_cache(paziente_id)
        except Exception as e:
            logger.error("reset_step1_tutti_colloqui_paziente %s: %s", paziente_id, e)
        return n

    def svuota_bozza_step1(self, colloquio_id) -> bool:
        """
        Svuota bozza Step 1 e rimuove la copia anonimizzata del grezzo ASR.

        Azzera trascrizione organizzata, grezzo, cache Step 1 e data analisi.
        Per ripetere l'analisi reimportare il file ASR originale (`ripristina_grezzo_da_asr_testo`).
        """
        if colloquio_id is None:
            return False
        paziente_id = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT paziente_id FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return False
                paziente_id = row[0]
                cache_sql = self._clear_step1_cache_columns_sql()
                cursor.execute(
                    f"""
                    UPDATE colloqui
                    SET testo_colloquio = '',
                        testo_colloquio_grezzo = NULL,
                        testo_colloquio_pulito = NULL,
                        testo_colloquio_pulito_verificato = 0,
                        testo_colloquio_pulito_verificato_at = NULL,
                        data_analisi = NULL,
                        {cache_sql}
                    WHERE id = ?
                    """,
                    (colloquio_id,),
                )
                conn.commit()
            self.invalidate_colloqui_list_cache(paziente_id)
            return True
        except Exception as e:
            logger.error("svuota_bozza_step1 %s: %s", colloquio_id, e)
            return False

    def ripristina_grezzo_da_asr_testo(
        self,
        colloquio_id,
        testo_asr_raw: str,
    ) -> tuple[bool, int]:
        """
        Reimporta trascrizione ASR grezza sul colloquio esistente (stesso ID).

        Bonifica artefatti, anonimizza una sola volta, salva grezzo e azzera bozza Step 1.
        Ritorna (ok, numero_sostituzioni_anonimizzazione).
        """
        from core.colloquio_grezzo_repair import (
            anonimizza_grezzo_una_volta,
            repair_grezzo_anonymization_artifacts,
        )

        if colloquio_id is None:
            return False, 0
        raw = (testo_asr_raw or "").strip()
        if not raw:
            return False, 0
        paziente_id = None
        data_colloquio = None
        with self.db.get_connection() as conn:
            row = conn.execute(
                "SELECT paziente_id, data_colloquio FROM colloqui WHERE id = ?",
                (colloquio_id,),
            ).fetchone()
        if not row:
            return False, 0
        paziente_id, data_colloquio = row[0], row[1]
        repaired, _ = repair_grezzo_anonymization_artifacts(raw)
        data_ref = self._parse_data_colloquio_per_anonim(data_colloquio)
        grezzo_finale, n_anon = anonimizza_grezzo_una_volta(
            repaired,
            paziente_id=paziente_id,
            data_riferimento=data_ref,
        )
        if not grezzo_finale:
            return False, 0
        ok = self.aggiorna_testo_colloquio_grezzo(colloquio_id, grezzo_finale)
        return ok, n_anon

    def _parse_data_colloquio_per_anonim(self, raw) -> datetime:
        from core.date_utils import DateUtils

        if isinstance(raw, datetime):
            return raw
        if raw:
            parsed = DateUtils.parse_date(str(raw))
            if parsed:
                return parsed
        return datetime.now()

    def aggiorna_testo_colloquio_grezzo(
        self,
        colloquio_id,
        testo_grezzo_anon: str,
    ) -> bool:
        """Aggiorna trascrizione grezza; azzera referto AI (va rigenerato con analisi)."""
        if colloquio_id is None or testo_grezzo_anon is None:
            return False
        testo_g = str(testo_grezzo_anon).strip()
        if not testo_g:
            return False
        paziente_id = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT paziente_id FROM colloqui WHERE id = ?", (colloquio_id,))
                row = cursor.fetchone()
                if row:
                    paziente_id = row[0]
                cache_sql = self._clear_step1_cache_columns_sql()
                cursor.execute(
                    f"""
                    UPDATE colloqui
                    SET testo_colloquio = ?,
                        testo_colloquio_grezzo = ?,
                        testo_colloquio_pulito = NULL,
                        testo_colloquio_pulito_verificato = 0,
                        testo_colloquio_pulito_verificato_at = NULL,
                        durata_minuti = ?,
                        {cache_sql}
                    WHERE id = ?
                    """,
                    (testo_g, testo_g, max(1, len(testo_g) // 100), colloquio_id),
                )
                conn.commit()
            if paziente_id:
                self.invalidate_colloqui_list_cache(paziente_id)
            return True
        except Exception as e:
            logger.error("Errore aggiorna_testo_colloquio_grezzo %s: %s", colloquio_id, e)
            return False

    def verifica_pulizia_colloquio(self, colloquio_id, testo_pulito_finale: str | None = None) -> bool:
        """
        Conferma il referto clinico Step 1: promuove il pulito, cancella il grezzo dal DB.
        """
        if colloquio_id is None:
            return False
        from core.colloquio_archivio_testi import (
            normalizza_referto_step1,
            referto_valido_per_archivio,
            testo_grezzo as _testo_grezzo_coll,
        )

        paziente_id = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cols = self._select_colloqui_sql()
                cursor.execute(
                    f"SELECT {cols} FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return False
                coll = self._row_to_colloquio(row)
                paziente_id = coll.get("paziente_id")
                base = (testo_pulito_finale or coll.get("testo_colloquio_pulito") or "").strip()
                if not base:
                    return False
                pulito = normalizza_referto_step1(base)
                grezzo = _testo_grezzo_coll(coll)
                ok, msg = referto_valido_per_archivio(grezzo, pulito)
                if not ok:
                    logger.warning("Verifica referto colloquio %s rifiutata: %s", colloquio_id, msg)
                    return False
                now = DateUtils.get_current_timestamp()
                cursor.execute(
                    """
                    UPDATE colloqui
                    SET testo_colloquio = ?,
                        testo_colloquio_pulito = ?,
                        testo_colloquio_grezzo = NULL,
                        testo_colloquio_pulito_verificato = 1,
                        testo_colloquio_pulito_verificato_at = ?
                    WHERE id = ?
                    """,
                    (pulito, pulito, now, colloquio_id),
                )
                conn.commit()
            if paziente_id:
                self.invalidate_colloqui_list_cache(paziente_id)
            logger.info("Pulizia colloquio verificata, grezzo rimosso id=%s", colloquio_id)
            return True
        except Exception as e:
            logger.error("Errore verifica_pulizia_colloquio %s: %s", colloquio_id, e)
            return False

    def aggiorna_data_analisi(self, colloquio_id, data_analisi=None):
        """Aggiorna la data di analisi di un colloquio"""
        data_analisi_formattata = self._formatta_data_sicura(data_analisi)
        paziente_id = None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT paziente_id FROM colloqui WHERE id = ?", (colloquio_id,))
            row = cursor.fetchone()
            if row:
                paziente_id = row[0]
            cursor.execute('''
                UPDATE colloqui 
                SET data_analisi = ?
                WHERE id = ?
            ''', (data_analisi_formattata, colloquio_id))
            conn.commit()

        if paziente_id:
            self.invalidate_colloqui_list_cache(paziente_id)
        
        logger.info(f"Data analisi aggiornata per colloquio {colloquio_id}: {data_analisi_formattata}")
        return True
    
    def salva_colloquio_dialogico(self, paziente_id, scambi_dialogo, metadata_incontro):
        """
        Salva un colloquio come sequenza di scambi dialogici
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # 🆕 CORREZIONE: Gestione sicura date
                data_colloquio = self._formatta_data_sicura(metadata_incontro.get('data_colloquio'))
                data_analisi = self._formatta_data_sicura(metadata_incontro.get('data_analisi')) if metadata_incontro.get('data_analisi') else None
                
                # Crea record colloquio principale
                cursor.execute('''
                    INSERT INTO colloqui 
                    (paziente_id, testo_colloquio, tipo_colloquio, durata_minuti, 
                     note_operatore, data_colloquio, data_analisi, sintesi_automatica, temi_principali,
                     score_complessita, evoluzione_sintomi, stato_emotivo, modalita_classificazione)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id,
                    metadata_incontro.get('testo_riassuntivo', ''),
                    metadata_incontro.get('tipo_colloquio', 'Dialogico'),
                    metadata_incontro.get('durata_minuti', 30),
                    metadata_incontro.get('note_operatore', ''),
                    data_colloquio,  # 🆕 DATA SICURA
                    data_analisi,    # 🆕 DATA SICURA
                    metadata_incontro.get('sintesi_automatica'),
                    metadata_incontro.get('temi_principali'),
                    metadata_incontro.get('score_complessita'),
                    metadata_incontro.get('evoluzione_sintomi'),
                    metadata_incontro.get('stato_emotivo'),
                    metadata_incontro.get('modalita_classificazione', 'standard')
                ))
                
                colloquio_id = cursor.lastrowid
                
                # Salva gli scambi dialogici
                for i, scambio in enumerate(scambi_dialogo):
                    cursor.execute('''
                        INSERT INTO scambi_dialogo 
                        (colloquio_id, tipo_attore, contenuto, tipo_contenuto, sequenza, emoticon, importanza)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        colloquio_id,
                        scambio.get('tipo_attore'),
                        scambio.get('contenuto'),
                        scambio.get('tipo_contenuto', 'testo'),
                        i + 1,
                        scambio.get('emoticon'),
                        scambio.get('importanza', 1)
                    ))
                
                conn.commit()
                logger.info(f"Colloquio dialogico salvato con ID: {colloquio_id} e {len(scambi_dialogo)} scambi")
                self.invalidate_colloqui_list_cache(paziente_id)
                return colloquio_id
                
        except Exception as e:
            logger.error(f"Errore nel salvataggio colloquio dialogico: {e}")
            return None
    
    def get_colloqui_paziente_meta(self, paziente_id):
        """
        Solo metadati leggeri (id, data, tipo, modalità) — per timeline, selettori, tema OSICS.
        Evita grezzo/pulito/step1/profilo che rallentano l'apertura UI e gonfiano session_state.
        """
        cache_key = f"colloqui_meta_{paziente_id}"
        cache_time_key = f"{cache_key}_time"
        import time

        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            cached = st.session_state.get(cache_key)
            # Se cache vecchia senza modalita_classificazione, rinfresca
            if (
                time.time() - cache_time < 60
                and isinstance(cached, list)
                and (
                    not cached
                    or isinstance(cached[0], dict)
                    and "modalita_classificazione" in cached[0]
                )
            ):
                return cached

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, paziente_id, data_colloquio, tipo_colloquio, modalita_classificazione
                FROM colloqui
                WHERE paziente_id = ?
                ORDER BY
                    CASE WHEN data_colloquio IS NULL THEN 0 ELSE 1 END DESC,
                    data_colloquio DESC,
                    id DESC
                """,
                (paziente_id,),
            )
            result = [
                {
                    "id": row[0],
                    "paziente_id": row[1],
                    "data_colloquio": row[2],
                    "tipo_colloquio": row[3],
                    "modalita_classificazione": row[4] or "standard",
                }
                for row in cursor.fetchall()
            ]
            st.session_state[cache_key] = result
            st.session_state[cache_time_key] = time.time()
            return result

    def get_colloqui_paziente(self, paziente_id):
        """Ottiene tutti i colloqui di un paziente ordinati per data colloquio"""
        # Cache manuale nel session_state per evitare problemi con @st.cache_data su metodi di istanza
        cache_key = f'colloqui_{paziente_id}'
        cache_time_key = f'{cache_key}_time'
        import time
        
        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            if time.time() - cache_time < 60:  # Cache 60 secondi
                return st.session_state[cache_key]
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cols = self._select_colloqui_sql()
            cursor.execute(
                f"""
                SELECT {cols} FROM colloqui
                WHERE paziente_id = ?
                ORDER BY
                    CASE WHEN data_colloquio IS NULL THEN 0 ELSE 1 END DESC,
                    data_colloquio DESC
                """,
                (paziente_id,),
            )
            result = [self._row_to_colloquio(row) for row in cursor.fetchall()]
            
            # Salva in cache
            st.session_state[cache_key] = result
            st.session_state[cache_time_key] = time.time()
            return result

    def get_colloqui_analizzati(self, paziente_id):
        """Ottiene solo i colloqui che hanno una data di analisi"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cols = self._select_colloqui_sql()
            cursor.execute(
                f"""
                SELECT {cols} FROM colloqui
                WHERE paziente_id = ? AND data_analisi IS NOT NULL AND data_analisi != ''
                ORDER BY data_analisi DESC
                """,
                (paziente_id,),
            )
            return [self._row_to_colloquio(row) for row in cursor.fetchall()]

    def get_colloqui_non_analizzati(self, paziente_id):
        """Ottiene solo i colloqui che NON hanno una data di analisi"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cols = self._select_colloqui_sql()
            cursor.execute(
                f"""
                SELECT {cols} FROM colloqui
                WHERE paziente_id = ? AND (data_analisi IS NULL OR data_analisi = '')
                ORDER BY data_colloquio DESC
                """,
                (paziente_id,),
            )
            return [self._row_to_colloquio(row) for row in cursor.fetchall()]

    def get_scambi_colloquio(self, colloquio_id):
        """Ottiene tutti gli scambi dialogici di un colloquio"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT * FROM scambi_dialogo 
                WHERE colloquio_id = ? 
                ORDER BY sequenza ASC
            ''', (colloquio_id,))
            
            scambi = cursor.fetchall()
            
            columns = [
                'id', 'colloquio_id', 'tipo_attore', 'contenuto', 'timestamp',
                'tipo_contenuto', 'sequenza', 'emoticon', 'importanza'
            ]
            
            return [dict(zip(columns, row)) for row in scambi]
    
    def get_timeline_clinica_paziente(self, paziente_id):
        """Ottiene timeline completa degli incontri con evoluzione"""
        colloqui = self.get_colloqui_paziente(paziente_id)
        
        timeline = []
        for colloquio in colloqui:
            # Aggiungi scambi dialogici a ogni colloquio
            colloquio['scambi'] = self.get_scambi_colloquio(colloquio['id'])
            timeline.append(colloquio)
        
        return timeline
    
    def get_confronto_incontri(self, paziente_id, incontro1_id, incontro2_id):
        """Confronta due incontri per analisi evolutiva"""
        incontro1 = self.get_colloquio_by_id(incontro1_id)
        incontro2 = self.get_colloquio_by_id(incontro2_id)
        
        if not incontro1 or not incontro2:
            return None
        
        # Ottieni scambi per entrambi gli incontri
        incontro1['scambi'] = self.get_scambi_colloquio(incontro1_id)
        incontro2['scambi'] = self.get_scambi_colloquio(incontro2_id)
        
        confronto = {
            'incontro_precedente': incontro1,
            'incontro_corrente': incontro2,
            'differenze_temporali': {
                'giorni_tra_incontri': self._calcola_giorni_tra_incontri(incontro1, incontro2),
                'durata_totale_variazione': incontro2.get('durata_minuti', 0) - incontro1.get('durata_minuti', 0)
            },
            'analisi_evolutiva': {
                'sintomi_migliorati': [],
                'sintomi_peggiorati': [],
                'nuovi_sintomi': [],
                'sintomi_risolti': []
            }
        }
        
        return confronto
    
    def _calcola_giorni_tra_incontri(self, incontro1, incontro2):
        """🆕 CALCOLO SICURO: Calcola i giorni tra due incontri con gestione errori"""
        try:
            data1_str = incontro1.get('data_colloquio', '')
            data2_str = incontro2.get('data_colloquio', '')
            
            if not data1_str or not data2_str:
                return 0
                
            data1 = datetime.strptime(data1_str, '%Y-%m-%d %H:%M:%S')
            data2 = datetime.strptime(data2_str, '%Y-%m-%d %H:%M:%S')
            return (data2 - data1).days
        except Exception as e:
            logger.warning(f"Errore calcolo giorni tra incontri: {e}")
            return 0
    
    def genera_sintesi_automatica_incontro(self, colloquio_id):
        """Genera sintesi automatica dell'incontro (placeholder per integrazione AI)"""
        scambi = self.get_scambi_colloquio(colloquio_id)
        
        if not scambi:
            return "Nessuno scambio dialogico disponibile"
        
        # Estrai contenuti principali
        contenuti_paziente = [s['contenuto'] for s in scambi if s['tipo_attore'] == 'paziente']
        contenuti_terapista = [s['contenuto'] for s in scambi if s['tipo_attore'] == 'terapista']
        
        sintesi = f"""
        **SINTESI INCONTRO {colloquio_id}**
        
        **Scambi Paziente ({len(contenuti_paziente)}):**
        {', '.join(contenuti_paziente[:3])}...
        
        **Scambi Terapista ({len(contenuti_terapista)}):**
        {', '.join(contenuti_terapista[:3])}...
        
        **Totale scambi:** {len(scambi)}
        """
        
        return sintesi.strip()

    # METODI ESISTENTI PER COMPATIBILITÀ
    def get_colloqui_by_paziente(self, paziente_id):
        """Metodo alternativo per compatibilità con dashboard"""
        return self.get_colloqui_paziente(paziente_id)

    def elimina_colloquio_e_contenuti(self, colloquio_id, paziente_id=None):
        """
        Elimina un singolo colloquio e i record correlati (analisi, scambi dialogo, termini, ecc.).
        Se paziente_id è valorizzato, verifica che il colloquio appartenga a quel paziente.
        Restituisce (ok: bool, messaggio_errore_o_None).
        """
        try:
            fatti_per_analisi: dict = {}
            analisi_ids: list = []
            pid = None
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT id, paziente_id FROM colloqui WHERE id = ?", (colloquio_id,))
                row = cursor.fetchone()
                if not row:
                    return False, "Colloquio non trovato"
                _, pid = row
                if paziente_id is not None and pid != paziente_id:
                    return False, "Il colloquio non corrisponde al paziente selezionato"

                # Snapshot SOAP/id prima del DELETE (per prune repository + memoria)
                try:
                    cursor.execute(
                        "SELECT id, analisi_soap FROM analisi WHERE colloquio_id = ?",
                        (colloquio_id,),
                    )
                    for aid, soap_raw in cursor.fetchall() or []:
                        analisi_ids.append(aid)
                        soap_obj = None
                        if isinstance(soap_raw, str) and soap_raw.strip():
                            try:
                                soap_obj = json.loads(soap_raw)
                            except Exception:
                                soap_obj = None
                        elif isinstance(soap_raw, dict):
                            soap_obj = soap_raw
                        fatti = []
                        if isinstance(soap_obj, dict):
                            try:
                                from core.anamnesi_master_core import estrai_fatti_da_soap

                                fatti = estrai_fatti_da_soap(soap_obj)
                            except Exception:
                                fatti = []
                        fatti_per_analisi[aid] = fatti
                        fatti_per_analisi[str(aid)] = fatti
                except Exception:
                    analisi_ids = []
                    fatti_per_analisi = {}

                cursor.execute("PRAGMA foreign_keys=OFF")
                cid = (colloquio_id,)

                def _try(sql: str, params=cid):
                    try:
                        cursor.execute(sql, params)
                    except sqlite3.OperationalError as e:
                        logger.warning("elimina_colloquio skip tabella: %s", e)

                _try("DELETE FROM tracciamento_evolutivo WHERE colloquio_id = ?")
                _try("DELETE FROM sessioni_dialogo_attive WHERE colloquio_id = ?")
                _try("DELETE FROM termini_nuovi_da_revisione WHERE colloquio_id = ?")
                _try("DELETE FROM tart_rilevazioni WHERE colloquio_id = ?")
                cursor.execute("DELETE FROM analisi WHERE colloquio_id = ?", cid)
                cursor.execute("DELETE FROM scambi_dialogo WHERE colloquio_id = ?", cid)
                cursor.execute("DELETE FROM colloqui WHERE id = ?", cid)
                conn.commit()
                cursor.execute("PRAGMA foreign_keys=ON")
            self.invalidate_colloqui_list_cache(pid)
            # Repository + memoria stabile: non lasciare prosa/fatti dell'analisi cancellata
            if pid is not None:
                try:
                    from core.anamnesi_master_core import pulisci_repository_dopo_elimina_analisi
                    from models.analisi import (
                        _invalida_cache_analisi_by_id,
                        _invalida_cache_analisi_paziente,
                    )

                    pulisci_repository_dopo_elimina_analisi(
                        self.db,
                        str(pid),
                        analisi_ids=analisi_ids,
                        fatti_per_analisi=fatti_per_analisi,
                    )
                    _invalida_cache_analisi_paziente(pid)
                    for aid in analisi_ids:
                        _invalida_cache_analisi_by_id(aid)
                except Exception:
                    logger.exception(
                        "pulizia repository/memoria post elimina colloquio %s",
                        colloquio_id,
                    )
            logger.info("Eliminato colloquio id=%s (paziente %s)", colloquio_id, pid)
            return True, None
        except Exception as e:
            logger.exception("elimina_colloquio_e_contenuti")
            return False, str(e)

    def get_colloquio_by_id(self, colloquio_id):
        """Recupera un colloquio specifico per ID. Usa SELECT esplicita per garantire ordine colonne (modalita_classificazione per tab OSIICS)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cols = self._select_colloqui_sql()
            cursor.execute(
                f"SELECT {cols} FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cursor.fetchone()
            return self._row_to_colloquio(row)

    def set_profilo_percorso_colloquio(self, colloquio_id, profilo_json: str) -> bool:
        """Salva il profilo percorso (JSON) sulla seduta/colloquio."""
        if colloquio_id is None:
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE colloqui SET profilo_percorso_json = ? WHERE id = ?",
                    (profilo_json, colloquio_id),
                )
                conn.commit()
            try:
                # invalida cache lista se presente
                row = self.get_colloquio_by_id(colloquio_id)
                if row and row.get("paziente_id"):
                    self.invalidate_colloqui_list_cache(row["paziente_id"])
            except Exception:
                pass
            return True
        except Exception as e:
            logger.warning("set_profilo_percorso_colloquio fallito: %s", e)
            return False

    def get_colloqui_senza_analisi(self, paziente_id):
        """Recupera i colloqui che non hanno ancora un'analisi SOAP"""
        # 🆕 USA IL NUOVO METODO CHE CONTROLLA data_analisi
        return self.get_colloqui_non_analizzati(paziente_id)

    def ha_analisi_esistente(self, colloquio_id):
        """Verifica se esiste già un'analisi per questo colloquio"""
        colloquio = self.get_colloquio_by_id(colloquio_id)
        return colloquio and colloquio.get('data_analisi') is not None and colloquio['data_analisi'] != ''

    def reset_e_ricrea_tabella(self):
        """Svuota e ricrea la tabella colloqui (per correggere dati corrotti)"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Elimina le tabelle esistenti
            cursor.execute('DROP TABLE IF EXISTS scambi_dialogo')
            cursor.execute('DROP TABLE IF EXISTS colloqui')
            
            # Ricrea le tabelle con struttura corretta
            cursor.execute('''
                CREATE TABLE colloqui (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    data_colloquio TIMESTAMP,                         -- MODIFICATO: PRIMA di testo_colloquio!
                    testo_colloquio TEXT NOT NULL,
                    tipo_colloquio TEXT,
                    durata_minuti INTEGER,
                    note_operatore TEXT,
                    data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    data_analisi TIMESTAMP,                           -- 🆕 DATA ANALISI
                    sintesi_automatica TEXT,
                    temi_principali TEXT,
                    score_complessita REAL,
                    evoluzione_sintomi TEXT,                          -- 🆕 CORRETTO: sintomi non simtomi
                    stato_emotivo TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                )
            ''')
            
            cursor.execute('''
                CREATE TABLE scambi_dialogo (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    colloquio_id INTEGER NOT NULL,
                    tipo_attore TEXT NOT NULL,
                    contenuto TEXT NOT NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    tipo_contenuto TEXT DEFAULT 'testo',
                    sequenza INTEGER NOT NULL,
                    emoticon TEXT,
                    importanza INTEGER DEFAULT 1,
                    FOREIGN KEY (colloquio_id) REFERENCES colloqui (id) ON DELETE CASCADE
                )
            ''')
            
            conn.commit()
            logger.info("Tabelle colloqui e scambi_dialogo resettate con successo")
    
    def diagnostica_colloqui_paziente(self, paziente_id):
        """Diagnostica completa dei colloqui di un paziente - Solo per uso interno"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Verifica schema
                cursor.execute("PRAGMA table_info(colloqui)")
                columns_info = cursor.fetchall()
                
                # Conta colloqui
                cursor.execute("SELECT COUNT(*) FROM colloqui WHERE paziente_id = ?", (paziente_id,))
                count = cursor.fetchone()[0]
                
                # Recupera tutti i dati
                cursor.execute('''
                    SELECT 
                        id,
                        data_colloquio,
                        data_creazione,
                        data_analisi,
                        LENGTH(TRIM(data_colloquio)) as len_data_colloquio,
                        TRIM(data_colloquio) as data_colloquio_trimmed,
                        typeof(data_colloquio) as tipo_data
                    FROM colloqui 
                    WHERE paziente_id = ?
                    ORDER BY id DESC
                ''', (paziente_id,))
                
                risultati = cursor.fetchall()
                
                return {
                    'count': count,
                    'colloqui': risultati,
                    'schema': columns_info
                }
                
        except Exception as e:
            logger.error(f"Errore diagnostica colloqui per paziente {paziente_id}: {e}")
            return None

    def _get_data_alternativa(self, colloquio):
        """Ottiene una data alternativa se data_colloquio non è disponibile"""
        # Prova in ordine: data_analisi, data_creazione, datetime.now()
        if colloquio.get('data_analisi'):
            return colloquio['data_analisi']
        elif colloquio.get('data_creazione'):
            return colloquio['data_creazione']
        else:
            return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def formatta_data_per_visualizzazione(self, data_str):
        """Formatta una data stringa per la visualizzazione"""
        if not data_str or str(data_str).strip().lower() in ['none', 'null', '']:
            return "Data non disponibile"
        
        try:
            data_str = str(data_str).strip()
            
            # Prova vari formati
            formats = [
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%d %H:%M:%S.%f',
                '%Y-%m-%d %H:%M',
                '%Y-%m-%d',
                '%d/%m/%Y %H:%M:%S',
                '%d/%m/%Y %H:%M',
                '%d/%m/%Y'
            ]
            
            for fmt in formats:
                try:
                    dt = datetime.strptime(data_str, fmt)
                    # Formatta in italiano
                    if ':' in fmt:
                        return dt.strftime('%d/%m/%Y %H:%M')
                    else:
                        return dt.strftime('%d/%m/%Y')
                except:
                    continue
            
            # Se nessun formato funziona, restituisci la stringa originale
            return data_str
            
        except Exception as e:
            logger.warning(f"Errore formattazione data '{data_str}': {e}")
            return data_str

    def correggi_dati_corotti_paziente(self, paziente_id):
        """Corregge i dati corrotti per un paziente specifico"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # 1. Trova i colloqui con dati invertiti
                cursor.execute('''
                    SELECT id, testo_colloquio, tipo_colloquio, data_colloquio, evoluzione_sintomi
                    FROM colloqui 
                    WHERE paziente_id = ? AND testo_colloquio LIKE '____-__-__ __:__:__'
                ''', (paziente_id,))
                
                colloqui_corrotti = cursor.fetchall()
                
                if not colloqui_corrotti:
                    logger.info(f"Nessun dato corrotto trovato per paziente {paziente_id}")
                    return 0
                
                logger.info(f"Trovati {len(colloqui_corrotti)} colloqui con dati corrotti per paziente {paziente_id}")
                
                correzioni = 0
                
                for row in colloqui_corrotti:
                    colloquio_id, testo_corrotto, tipo_corrotto, data_corrotto, evoluzione_corrotto = row
                    
                    # CORREZIONE: Scambia i valori
                    # Se testo_colloquio è una data, e tipo_colloquio è il testo reale...
                    if testo_corrotto and ' ' in testo_corrotto and ':' in testo_corrotto:
                        # 1. Sposta testo_colloquio (che è una data) in data_colloquio
                        nuova_data_colloquio = testo_corrotto
                        
                        # 2. Sposta tipo_colloquio (che è il testo) in testo_colloquio
                        nuovo_testo_colloquio = tipo_corrotto if tipo_corrotto else ''
                        
                        # 3. Imposta tipo_colloquio a 'Unificato'
                        nuovo_tipo_colloquio = 'Unificato'
                        
                        # 4. Gestisci evoluzione_sintomi se contiene una data
                        nuova_evoluzione = evoluzione_corrotto
                        if evoluzione_corrotto and ' ' in evoluzione_corrotto and ':' in evoluzione_corrotto:
                            # Sposta in data_analisi
                            cursor.execute('''
                                UPDATE colloqui 
                                SET data_analisi = ?
                                WHERE id = ?
                            ''', (evoluzione_corrotto, colloquio_id))
                            nuova_evoluzione = None
                        
                        # Esegui correzione
                        cursor.execute('''
                            UPDATE colloqui 
                            SET testo_colloquio = ?,
                                tipo_colloquio = ?,
                                data_colloquio = ?,
                                evoluzione_sintomi = ?
                            WHERE id = ?
                        ''', (
                            nuovo_testo_colloquio,
                            nuovo_tipo_colloquio,
                            nuova_data_colloquio,
                            nuova_evoluzione,
                            colloquio_id
                        ))
                        
                        correzioni += 1
                        logger.info(f"Correzione applicata per colloquio {colloquio_id}")
                
                conn.commit()
                logger.info(f"Totale correzioni applicate per paziente {paziente_id}: {correzioni}")
                return correzioni
                
        except Exception as e:
            logger.error(f"Errore nella correzione dati corrotti per paziente {paziente_id}: {e}")
            return 0