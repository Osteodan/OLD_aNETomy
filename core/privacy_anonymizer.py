"""
Privacy by Design - Anonimizzazione Dati Sanitari
Modulo per de-identificazione dinamica dei dati prima dell'invio a API esterne

Requisiti GDPR:
- Art. 25 GDPR: Privacy by Design
- Art. 32 GDPR: Misure di sicurezza tecniche
- Art. 9 GDPR: Trattamento dati sanitari (categoria particolare)
"""

import re
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import logging

# Configurazione logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Import per JSON (usato in AuditLogger)
import json

# Pattern codice paziente: solo P- seguito da 6 caratteri alfanumerici (es. P-FD622F)
# Usato dal bridge Anagrafica–Clinica per trasmettere solo questo formato; non devono passare nomi, cognomi o dati fiscali.
CODICE_PAZIENTE_PATTERN = re.compile(r"^P-[A-Za-z0-9]{6}$")

# SpaCy: una sola volta per processo, e solo al primo uso (non all'avvio Clinica / handoff Anagrafica).
_SPACY_IT = None
_SPACY_EN = None
_SPACY_LOAD_ATTEMPTED = False


def _load_spacy_models_once():
    """Carica it_core_news_lg / en_core_web_sm una sola volta (condivisi tra PrivacyAnonymizer)."""
    global _SPACY_IT, _SPACY_EN, _SPACY_LOAD_ATTEMPTED
    if _SPACY_LOAD_ATTEMPTED:
        return _SPACY_IT, _SPACY_EN
    _SPACY_LOAD_ATTEMPTED = True
    try:
        import spacy
        _SPACY_IT = spacy.load("it_core_news_lg")
        logger.info("✅ Modello Spacy it_core_news_lg caricato con successo")
    except ImportError:
        logger.warning(
            "⚠️ Spacy non installato. Installare con: pip install spacy && "
            "python -m spacy download it_core_news_lg"
        )
    except OSError:
        if not hasattr(PrivacyAnonymizer, "_spacy_warning_shown"):
            logger.info(
                "ℹ️ Modello Spacy opzionale non trovato. Anonimizzazione funziona con regex. "
                "Per migliorare: python -m spacy download it_core_news_lg"
            )
            PrivacyAnonymizer._spacy_warning_shown = True
    except Exception as e:
        logger.warning(f"⚠️ Errore nel caricamento modello Spacy: {e}")
    try:
        import spacy
        _SPACY_EN = spacy.load("en_core_web_sm")
        logger.info("✅ Modello Spacy en_core_web_sm caricato (anonimizzazione testi in inglese)")
    except Exception:
        _SPACY_EN = None
    return _SPACY_IT, _SPACY_EN


def valid_codice_paziente(codice: Optional[str]) -> bool:
    """
    Verifica che l'identificativo sia esclusivamente un codice paziente nel formato P-XXXXXX.
    Usato dal bridge Anagrafica–Clinica per impedire il passaggio di nomi, cognomi o dati fiscali.
    """
    if not codice or not isinstance(codice, str):
        return False
    return bool(CODICE_PAZIENTE_PATTERN.match(codice.strip()))


class PrivacyAnonymizer:
    """
    Classe per anonimizzazione/de-identificazione dati sanitari
    
    Funzionalità:
    - Identificazione e sostituzione PII (Personally Identifiable Information)
    - Sanificazione date esatte
    - Sostituzione nomi propri con etichette generiche
    - Conservazione solo dati antropometrici necessari
    """
    
    def __init__(self):
        """Inizializza l'anonymizer con pattern e configurazioni (SpaCy lazy al primo anonymize)."""
        self._init_patterns()
        self._init_replacements()
        self.nlp = None
        self.nlp_en = None
        self._nlp_ready = False

    def _ensure_nlp(self):
        """Collega i modelli SpaCy condivisi (caricati al primo uso, non all'avvio app)."""
        if self._nlp_ready:
            return
        self.nlp, self.nlp_en = _load_spacy_models_once()
        self._nlp_ready = True

    def _init_patterns(self):
        """Inizializza pattern regex per identificazione PII"""
        
        # Pattern per nomi propri (italiano comune)
        # Nota: Pattern base, può essere migliorato con NLP
        self.name_patterns = [
            r'\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\b',  # Nome Cognome
            r'\b(Sig\.|Sig\.ra|Dott\.|Dott\.ssa|Dr\.|Dr\.ssa)\s+([A-Z][a-z]+)\s+([A-Z][a-z]+)\b',  # Titoli
        ]
        
        # Pattern per indirizzi (migliorati per catturare meglio)
        self.address_patterns = [
            # Via/Viale/Piazza + nome via + numero civico + città + CAP
            r'\b(Via|Viale|Piazza|Corso|Largo|Piazzale|Strada|Contrada)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:\s+\d+[a-z]?)?(?:\s*,\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)?(?:\s+\d{5})?\b',
            # CAP + Città
            r'\b\d{5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b',
            # Solo via + nome + numero (senza città)
            r'\b(Via|Viale|Piazza|Corso|Largo|Piazzale|Strada|Contrada)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+\d+[a-z]?\b',
        ]
        
        # Pattern per telefoni
        #
        # Note:
        # - Evitare falsi positivi su date "compatte" tipo "16 051965" (MMYYYY) o anni.
        # - Richiedere una lunghezza minima complessiva >= 8 cifre (tipico telefono).
        # - Consentire separatori comuni: spazio, punto, trattino.
        self.phone_patterns = [
            # +39 opzionale, poi gruppi di 2-4 cifre separati da spazio/punto/trattino
            r'(?<!\d)(?:\+39[\s\.-]?)?(?:\d{2,4}[\s\.-]?){2,4}\d{2,4}(?!\d)',
            # Sequenza cifre lunga (8-13) con separatori opzionali
            r'(?<!\d)(?:\d[\s\.-]?){8,13}(?!\d)',
        ]
        
        # Pattern per email
        self.email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        
        # Pattern per codice fiscale
        self.cf_pattern = r'\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b'

        # Pattern per Partita IVA (IT + 11 cifre o solo 11 cifre in contesto)
        self.vat_pattern = r'\b(?:IT)?\s*(\d{11})\b'

        # Pattern per IBAN (Italia e generico EU). Esempio IT60X0542811101000000123456
        self.iban_pattern = r'\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b'

        # Pattern per URL e IP (possono contenere identificativi, referral, hostname interno)
        self.url_pattern = r'\bhttps?://[^\s)]+'
        self.ip_pattern = r'\b(?:\d{1,3}\.){3}\d{1,3}\b'

        # Pattern targa italiana moderna (AA123BB) + varianti con spazi/trattini
        self.license_plate_pattern = r'\b[A-Z]{2}[\s\-]?\d{3}[\s\-]?[A-Z]{2}\b'
        
        # Pattern per date esatte (DD/MM/YYYY, DD-MM-YYYY, etc.)
        self.date_patterns = [
            r'\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b',  # DD/MM/YYYY
            r'\b(\d{4})[/-](\d{1,2})[/-](\d{1,2})\b',  # YYYY/MM/DD
        ]

        # Pattern per date "compatte" o mal formattate, tipiche da trascrizioni:
        # - "16 051965" (DD + MMYYYY) oppure "16 051965." con punteggiatura
        self.date_compact_pattern = r'\b(\d{1,2})\s+(\d{2})(\d{4})\b'
        
        # Pattern per date in formato testuale italiano (es: "7 agosto 2000", "il 7 agosto 2000")
        italian_months = r'gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre'
        self.date_text_pattern = rf'\b(il\s+)?(\d{{1,2}})\s+({italian_months})\s+(\d{{4}})\b'
        
        # Pattern per anni isolati (es: "nel 1993", "anno 2000")
        # Cattura anni tra 1900 e anno corrente, preceduti da parole temporali
        from datetime import datetime
        current_year = datetime.now().year
        # Include anche "dal 1998", "dalla 2001" ecc. (molto comuni nel parlato clinico)
        self.year_pattern = rf'\b(nel|nell\'|del|dell\'|anno|l\'anno|durante il|nel corso del|dal|dalla|dallo|dai|dagli)\s+(\d{{4}})\b'
        self.year_min = 1900
        self.year_max = current_year
        
        # Pattern per nomi di parenti (es: "mia sorella X", "mio fratello Y")
        self.relative_patterns = [
            r'\b(mia|mio|di mia|di mio)\s+(sorella|fratello|madre|padre|moglie|marito|figlia|figlio|zia|zio|nonna|nonno|nipote)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b',
        ]
        
        # Pattern per titoli medici con nomi (es: "dottor Loberti", "dott. Rossi")
        self.medical_title_patterns = [
            r'\b(dottor|dottora|dott\.|dott\.ssa|dr\.|dr\.ssa)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b',
        ]
        
        # Pattern per età esplicita (da sostituire con range)
        self.age_pattern = r'\b(\d{1,3})\s+anni\b'
        
        # Pattern per riferimenti aziendali/strutture
        self.company_patterns = [
            r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\s+(Studio|Clinica|Centro|Ospedale)\b',
        ]

        # Pattern per numeri documento / carta d'identità (heuristic: alfanumerico 5-14)
        # Esempi: "carta di identità ... CD347HB", "numero cd347hb"
        self.document_id_patterns = [
            r"\b(carta\s+d['’]?identit[aà]|carta\s+di\s+identit[aà]|documento|n\.?|numero)\s*(?:è|:)?\s*(?:n\.?|numero)?\s*([A-Za-z]{1,3}\d{2,}[A-Za-z0-9]{0,10})\b",
        ]

        # Pattern per località citate in frasi comuni (born/lives) quando la NER non è disponibile
        # Esempi: "nato a roma", "vive a parigi"
        self.simple_location_patterns = [
            r"\b(nato|nata)\s+a\s+([A-Za-zÀ-ÖØ-öø-ÿ' -]{2,})\b",
            r"\b(vive|abita|risiede)\s+a\s+([A-Za-zÀ-ÖØ-öø-ÿ' -]{2,})\b",
        ]

        # Inglese: località in frasi tipiche da dialogo / anamnesi
        self.english_location_patterns = [
            r"\b(?:was\s+)?born\s+in\s+([A-Za-z][A-Za-z\-]{2,40})\b",
            r"\b(?:live|lives|living)\s+in\s+([A-Za-z][A-Za-z\-]{2,40})\b",
            r"\b(?:come|coming)\s+from\s+([A-Za-z][A-Za-z\-]{2,40})\b",
        ]

        # Mesi inglesi (date testuali)
        self.english_months_map = {
            "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
            "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
        }
        en_m = "|".join(self.english_months_map.keys())
        # "29 may 1996", "the 29 may 1996"
        self.date_english_dmy_pattern = rf"\b(?:the\s+)?(\d{{1,2}})\s+({en_m})\s+(\d{{4}})\b"
        # "may 29, 1996" / "May 29 1996"
        self.date_english_mdy_pattern = rf"\b({en_m})\s+(\d{{1,2}})\s*,?\s*(\d{{4}})\b"

        # Introduzione nome in inglese (anche tutto minuscolo da trascrizione)
        self.english_name_intro_patterns = [
            r"\byour name\s+([a-z]+(?:\s+[a-z]+){0,2})\b",
            r"\bmy name is\s+([a-z]+(?:\s+[a-z]+){0,2})\b",
            r"\bcall me\s+([a-z]+(?:\s+[a-z]+){0,2})\b",
            r"\b(?:i'?m|i am)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
        ]
    
    def _init_replacements(self):
        """Inizializza etichette generiche per sostituzione"""
        self.replacements = {
            'nome_paziente': '[Paziente]',
            'nome_medico': '[Medico]',
            'nome_terapista': '[Terapista]',
            'localita': '[Località]',
            'indirizzo': '[Indirizzo]',
            'telefono': '[Telefono]',
            'email': '[Email]',
            'codice_fiscale': '[CF]',
            'data_esatta': '[Data]',
            'eta_esatta': '[Età]',
            'struttura': '[Struttura]',
            'documento': '[Documento]',
            'familiare': '[Familiare]',
        }
    
    def _resolve_known_names(
        self,
        paziente_id: Optional[str],
        known_names: Optional[List[str]] = None,
    ) -> List[str]:
        """Nomi da anagrafica / caller (prioritari sullo scrub regex)."""
        out: List[str] = []
        seen = set()

        def _add(s: Optional[str]) -> None:
            t = str(s or "").strip()
            if len(t) < 2:
                return
            key = t.lower()
            if key in seen:
                return
            seen.add(key)
            out.append(t)

        for n in known_names or []:
            _add(n)
            # Split Nome Cognome
            parts = re.split(r"\s+", str(n or "").strip())
            for p in parts:
                if len(p) >= 3 and p[0].isalpha():
                    _add(p)

        if paziente_id and valid_codice_paziente(paziente_id):
            # Anagrafica è DB separato: lookup best-effort, mai bloccare l'anonimizzazione.
            try:
                from core.config import Config

                anag_path = getattr(Config, "ANAGRAFICA_DB_PATH", None) or getattr(
                    Config, "DB_ANAGRAFICA_PATH", None
                )
                if anag_path:
                    import sqlite3

                    with sqlite3.connect(str(anag_path)) as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT nome, cognome FROM pazienti_anagrafica "
                            "WHERE codice_paziente = ? LIMIT 1",
                            (paziente_id,),
                        )
                        row = cur.fetchone()
                        if row:
                            _add(row[0])
                            _add(row[1])
                            _add(f"{row[0] or ''} {row[1] or ''}".strip())
            except Exception as e:
                logger.debug("known_names anagrafica skip: %s", e)
        return out

    def anonymize_text(
        self,
        text: str,
        paziente_id: Optional[str] = None,
        data_riferimento: Optional[datetime] = None,
        known_names: Optional[List[str]] = None,
    ) -> Tuple[str, Dict]:
        """
        Anonimizza un testo rimuovendo tutte le PII
        
        Args:
            text: Testo da anonimizzare
            paziente_id: ID paziente (opzionale, per logging + lookup anagrafica)
            data_riferimento: Data di riferimento per calcolo date relative (opzionale, default: oggi)
                            Se fornita, viene usata per calcolare riferimenti temporali precisi
                            (es: se colloquio è nel 2026, "nel 1993" diventa "33 anni fa")
            known_names: Nomi/cognomi noti da forzare (oltre anagrafica)
            
        Returns:
            Tuple[str, Dict]: (testo anonimizzato, mappa sostituzioni)
        """
        if not text:
            return "", {}

        # SpaCy solo qui: non rallenta get_app / passaggio Anagrafica → Clinica
        self._ensure_nlp()
        
        anonymized_text = text
        substitutions = {}
        resolved_names = self._resolve_known_names(paziente_id, known_names)
        
        # Usa data_riferimento se fornita, altrimenti usa oggi
        if data_riferimento is None:
            data_riferimento = datetime.now()
        
        try:
            # ORDINE OTTIMIZZATO: Pattern più specifici per primi, nomi per ultimi
            
            # 1. Sostituisci email PRIMA (pattern molto specifico, evita conflitti con nomi)
            anonymized_text, email_subs = self._anonymize_emails(anonymized_text)
            substitutions.update(email_subs)
            
            # 2. Sostituisci codice fiscale PRIMA (pattern molto specifico)
            anonymized_text, cf_subs = self._anonymize_cf(anonymized_text)
            substitutions.update(cf_subs)

            # 2a. Dialoghi in inglese: "your name …", "my name is …" (prima di altri token)
            anonymized_text, en_intro_subs = self._anonymize_english_name_intros(anonymized_text)
            substitutions.update(en_intro_subs)

            # 2b. IBAN / P.IVA / URL / IP (altri identificativi forti)
            anonymized_text, iban_subs = self._anonymize_iban(anonymized_text)
            substitutions.update(iban_subs)
            anonymized_text, vat_subs = self._anonymize_vat(anonymized_text)
            substitutions.update(vat_subs)
            anonymized_text, url_subs = self._anonymize_urls(anonymized_text)
            substitutions.update(url_subs)
            anonymized_text, ip_subs = self._anonymize_ips(anonymized_text)
            substitutions.update(ip_subs)
            
            # 3. Sostituisci indirizzi (pattern specifico, prima dei nomi)
            anonymized_text, addr_subs = self._anonymize_addresses(anonymized_text)
            substitutions.update(addr_subs)
            
            # 4. Sostituisci telefoni
            anonymized_text, phone_subs = self._anonymize_phones(anonymized_text)
            substitutions.update(phone_subs)
            
            # 5. Sanifica date esatte (converti in riferimenti relativi)
            anonymized_text, date_subs = self._sanitize_dates(anonymized_text, data_riferimento)
            substitutions.update(date_subs)

            # 5b. Sanifica date "compatte" (es: "16 051965")
            anonymized_text, compact_subs = self._sanitize_compact_dates(anonymized_text, data_riferimento)
            substitutions.update(compact_subs)

            # 5c. Date in inglese (es. "29 may 1996", "May 29, 1996")
            anonymized_text, en_date_subs = self._sanitize_english_dates(anonymized_text, data_riferimento)
            substitutions.update(en_date_subs)
            
            # 6. Sostituisci età esplicita con range
            anonymized_text, age_subs = self._anonymize_age(anonymized_text)
            substitutions.update(age_subs)
            
            # 7. Sostituisci riferimenti aziendali
            anonymized_text, company_subs = self._anonymize_companies(anonymized_text)
            substitutions.update(company_subs)

            # 7b. Sostituisci numeri documento (carta d'identità ecc.)
            anonymized_text, doc_subs = self._anonymize_document_ids(anonymized_text)
            substitutions.update(doc_subs)

            # 7d. Targhe veicoli (spesso identificate nel racconto)
            anonymized_text, plate_subs = self._anonymize_license_plates(anonymized_text)
            substitutions.update(plate_subs)

            # 7c. Sostituisci località in frasi semplici (fallback quando non c'è NER)
            anonymized_text, loc_subs = self._anonymize_simple_locations(anonymized_text)
            substitutions.update(loc_subs)
            
            # 8. Sostituisci nomi propri PER ULTIMI (per evitare sovrascritture su pattern più complessi)
            anonymized_text, name_subs = self._anonymize_names(
                anonymized_text, known_names=resolved_names
            )
            substitutions.update(name_subs)
            
            logger.info(f"Anonimizzazione completata per paziente {paziente_id}: {len(substitutions)} sostituzioni")
            
        except Exception as e:
            logger.error(f"Errore durante anonimizzazione: {e}")
            # In caso di errore, restituisci testo originale (meglio non processare che rischiare)
            return text, {}
        
        return anonymized_text, substitutions
    
    def _anonymize_names(
        self,
        text: str,
        known_names: Optional[List[str]] = None,
    ) -> Tuple[str, Dict]:
        """Sostituisce nomi propri con etichette generiche"""
        substitutions = {}
        anonymized = text

        # 0) Pattern contestuali (es. "dr. Rossi", "dottor Bianchi", "mia sorella Anna")
        # Nota: questi pattern erano definiti in _init_patterns ma non venivano mai applicati.
        try:
            # Titoli medici + nome/cognome (o singolo cognome)
            for pattern in getattr(self, "medical_title_patterns", []) or []:
                for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
                    full = m.group(0)
                    if full and full in anonymized:
                        anonymized = anonymized.replace(full, "[Medico]")
                        substitutions[f"medical_{full}"] = "[Medico]"

            # Parentela + nome (riduce rischio re-identificazione tramite terzi)
            for pattern in getattr(self, "relative_patterns", []) or []:
                for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
                    full = m.group(0)
                    if full and full in anonymized:
                        anonymized = anonymized.replace(full, "[Familiare]")
                        substitutions[f"relative_{full}"] = "[Familiare]"
        except Exception as e:
            logger.debug(f"Pattern contestuali nomi non applicati: {e}")

        # 0b) Nomi noti da anagrafica / caller
        for name in sorted(known_names or [], key=len, reverse=True):
            if not name or len(name) < 2:
                continue
            rx = re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE)
            if rx.search(anonymized):
                anonymized = rx.sub("[Paziente]", anonymized)
                substitutions[f"name_known_{name}"] = "[Paziente]"

        # 0c) «Il paziente Luca» / «paziente Marco»
        try:
            rx_paz = re.compile(
                r"(?i)\b((?:il|la)\s+)?paziente\s+"
                r"([A-ZÀÉÈÌÒÙ][a-zàèéìòù']{2,})"
                r"(?=\s*[,.;:·•…]|\s+\d|\s+(?:anni|si|riferisce|presenta|ha|è|e')\b|$)"
            )

            def _repl_paz(m: re.Match) -> str:
                art = (m.group(1) or "").strip()
                substitutions[f"name_paziente_{m.group(2)}"] = "[Paziente]"
                return f"{art} paziente".strip() if art else "paziente"

            anonymized = rx_paz.sub(_repl_paz, anonymized)
        except Exception:
            pass

        mostly_en = self._text_is_mostly_english(anonymized)

        # Spacy inglese (opzionale): su testo prevalentemente in inglese funziona meglio del modello IT
        if self.nlp_en and mostly_en:
            try:
                doc_en = self.nlp_en(anonymized)
                names_en = sorted(
                    {ent.text.strip() for ent in doc_en.ents if ent.label_ == "PERSON" and len(ent.text.strip()) > 2},
                    key=len,
                    reverse=True,
                )
                for name in names_en:
                    if name in anonymized:
                        anonymized = anonymized.replace(name, "[Paziente]")
                        substitutions[f"name_en_spacy_{name}"] = "[Paziente]"
                logger.debug("Spacy EN: identificati %s nomi", len(names_en))
            except Exception as e:
                logger.debug(f"Spacy EN nomi non applicato: {e}")
        
        # Usa Spacy italiano solo se il testo non è prevalentemente in inglese (evita falsi PER)
        if self.nlp and not mostly_en:
            try:
                doc = self.nlp(anonymized)
                names_found = set()
                
                # Identifica entità di tipo PERSON
                for ent in doc.ents:
                    if ent.label_ == "PER":  # Person
                        name = ent.text.strip()
                        if name and len(name) > 2:  # Evita abbreviazioni troppo corte
                            names_found.add(name)
                
                # Sostituisci nomi identificati da Spacy
                for name in sorted(names_found, key=len, reverse=True):
                    if name in anonymized:
                        anonymized = anonymized.replace(name, '[Paziente]')
                        substitutions[f'name_spacy_{name}'] = '[Paziente]'
                
                logger.debug("Spacy IT: identificati %s nomi", len(names_found))
            except Exception as e:
                logger.warning(f"Errore nell'uso di Spacy per identificazione nomi: {e}")
        
        # Fallback SEMPRE: nomi comuni italiani (anche se SpaCy è attivo ma ha missato)
        if not mostly_en:
            common_names = [
                'Mario', 'Luigi', 'Giuseppe', 'Francesco', 'Antonio', 'Giovanni',
                'Luca', 'Marco', 'Andrea', 'Matteo', 'Alessandro', 'Lorenzo',
                'Davide', 'Paolo', 'Stefano', 'Riccardo', 'Simone', 'Fabio',
                'Roberto', 'Michele', 'Daniele', 'Nicola', 'Gabriele', 'Tommaso',
                'Maria', 'Anna', 'Giulia', 'Francesca', 'Laura', 'Sara',
                'Chiara', 'Elena', 'Valentina', 'Alessia', 'Martina', 'Silvia',
                'Paola', 'Elisa', 'Federica', 'Giorgia', 'Sofia', 'Lucia',
                'Rossi', 'Russo', 'Ferrari', 'Esposito', 'Bianchi', 'Romano',
            ]
            
            for name in common_names:
                if re.search(r'\b' + re.escape(name) + r'\b', anonymized, flags=re.IGNORECASE):
                    anonymized = re.sub(
                        r'\b' + re.escape(name) + r'\b',
                        '[Paziente]',
                        anonymized,
                        flags=re.IGNORECASE,
                    )
                    substitutions[f'name_{name}'] = '[Paziente]'
        
        # Pattern per nomi/cognomi composti (es. "Daniele Della Posta", "Maria De Luca", "Luca Di Stefano")
        # - Gestisce particelle italiane comuni: De/Di/Del/Della/Dello/Degli/Dei/Da
        # - Accetta cognome composto in 2-3 token oltre al nome
        compound_surname = r"(?:De|Di|Del|Della|Dello|Degli|Dei|Da)"
        compound_fullname_pattern = rf"\b([A-Z][a-z]+)\s+({compound_surname}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
        try:
            for m in list(re.finditer(compound_fullname_pattern, anonymized)):
                full_name = m.group(0).strip()
                if full_name and full_name in anonymized:
                    anonymized = anonymized.replace(full_name, "[Paziente]")
                    substitutions[f"name_compound_{full_name}"] = "[Paziente]"
        except Exception:
            pass

        # Pattern per "Nome Cognome" (fallback aggiuntivo)
        # BUGFIX: la condizione precedente `full_name not in anonymized` impediva SEMPRE la sostituzione.
        try:
            for m in list(re.finditer(r'\b([A-Z][a-z]+)\s+([A-Z][a-z]+)\b', anonymized)):
                full_name = m.group(0).strip()
                if full_name and full_name in anonymized:
                    anonymized = anonymized.replace(full_name, "[Paziente]")
                    substitutions[f"name_{full_name}"] = "[Paziente]"
        except Exception:
            pass

        anonymized = re.sub(
            r"(?i)\b((?:il|la)\s+)?paziente\s*\[paziente\]",
            lambda m: f"{(m.group(1) or '').strip()} paziente".strip() or "paziente",
            anonymized,
        )
        
        return anonymized, substitutions
    
    def _anonymize_addresses(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce indirizzi con [Indirizzo]"""
        substitutions = {}
        anonymized = text
        addresses_found = []
        
        # Trova tutti gli indirizzi prima di sostituirli (per evitare sovrapposizioni)
        for pattern in self.address_patterns:
            matches = list(re.finditer(pattern, text, re.IGNORECASE))
            for match in matches:
                address = match.group(0).strip()
                # Evita duplicati
                if address not in addresses_found:
                    addresses_found.append(address)
        
        # Sostituisci gli indirizzi trovati (dal più lungo al più corto per evitare problemi)
        addresses_found.sort(key=len, reverse=True)
        
        for address in addresses_found:
            # Sostituisci solo se non è già stato sostituito
            if address in anonymized:
                anonymized = anonymized.replace(address, '[Indirizzo]')
                substitutions[f'address_{address}'] = '[Indirizzo]'
        
        return anonymized, substitutions
    
    def _anonymize_phones(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce numeri di telefono con [Telefono]"""
        substitutions = {}
        anonymized = text
        
        for pattern in self.phone_patterns:
            matches = re.finditer(pattern, anonymized)
            for match in matches:
                phone = match.group(0)
                if not phone:
                    continue

                # Normalizza: conta solo le cifre per evitare falsi positivi (es. MMYYYY).
                digits_only = re.sub(r'\D', '', phone)
                if len(digits_only) < 8:
                    continue

                # Evita intercettare pattern tipici di date compresse (MMYYYY = 6 cifre) o anni (4 cifre).
                if len(digits_only) in (4, 6):
                    continue

                # Evita intercettare date compatte tipo DDMMYYYY (8 cifre) anche se catturate da regex telefono.
                if len(digits_only) == 8:
                    try:
                        dd = int(digits_only[0:2])
                        mm = int(digits_only[2:4])
                        yyyy = int(digits_only[4:8])
                        # Heuristic: un telefono difficilmente è un DDMMYYYY valido tra 1900 e anno corrente+1.
                        from datetime import datetime
                        if 1 <= dd <= 31 and 1 <= mm <= 12 and 1900 <= yyyy <= datetime.now().year + 1:
                            continue
                    except Exception:
                        pass

                if phone in anonymized:
                    anonymized = anonymized.replace(phone, '[Telefono]')
                    substitutions[f'phone_{phone}'] = '[Telefono]'
        
        return anonymized, substitutions
    
    def _anonymize_emails(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce email con [Email]"""
        substitutions = {}
        anonymized = text
        
        matches = re.finditer(self.email_pattern, text)
        for match in matches:
            email = match.group(0)
            anonymized = anonymized.replace(email, '[Email]')
            substitutions[f'email_{email}'] = '[Email]'
        
        return anonymized, substitutions
    
    def _anonymize_cf(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce codice fiscale con [CF]"""
        substitutions = {}
        anonymized = text
        
        matches = re.finditer(self.cf_pattern, text, re.IGNORECASE)
        for match in matches:
            cf = match.group(0)
            anonymized = anonymized.replace(cf, '[CF]')
            substitutions[f'cf_{cf}'] = '[CF]'
        
        return anonymized, substitutions

    def _anonymize_vat(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce Partita IVA con [PIVA] (solo in contesti plausibili o con prefisso IT)."""
        substitutions = {}
        anonymized = text
        pattern = getattr(self, "vat_pattern", None)
        if not pattern:
            return anonymized, substitutions

        # Contesto: "p.iva", "partita iva", "vat"
        ctx = re.compile(r'\b(p\.?\s*iva|partita\s+iva|vat)\b', re.IGNORECASE)
        for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
            raw = m.group(0)
            digits = m.group(1) if m.lastindex and m.lastindex >= 1 else None
            if not digits:
                continue
            # Accetta se vicino c'è contesto, oppure se raw include "IT"
            window_start = max(0, m.start() - 20)
            window_end = min(len(anonymized), m.end() + 20)
            window = anonymized[window_start:window_end]
            if ("IT" in raw.upper()) or ctx.search(window):
                if digits in anonymized:
                    anonymized = anonymized.replace(digits, "[PIVA]")
                    substitutions[f"vat_{digits}"] = "[PIVA]"
        return anonymized, substitutions

    def _anonymize_iban(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce IBAN con [IBAN]."""
        substitutions = {}
        anonymized = text
        pattern = getattr(self, "iban_pattern", None)
        if not pattern:
            return anonymized, substitutions

        for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
            iban = m.group(0)
            if not iban:
                continue
            # Riduce falsi positivi: IBAN ha tipicamente >= 15 caratteri
            iban_compact = re.sub(r'\s+', '', iban)
            if len(iban_compact) < 15:
                continue
            if iban in anonymized:
                anonymized = anonymized.replace(iban, "[IBAN]")
                substitutions[f"iban_{iban}"] = "[IBAN]"
        return anonymized, substitutions

    def _anonymize_urls(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce URL con [URL]."""
        substitutions = {}
        anonymized = text
        pattern = getattr(self, "url_pattern", None)
        if not pattern:
            return anonymized, substitutions
        for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
            url = m.group(0)
            if url and url in anonymized:
                anonymized = anonymized.replace(url, "[URL]")
                substitutions[f"url_{url}"] = "[URL]"
        return anonymized, substitutions

    def _anonymize_ips(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce indirizzi IP con [IP]."""
        substitutions = {}
        anonymized = text
        pattern = getattr(self, "ip_pattern", None)
        if not pattern:
            return anonymized, substitutions
        for m in list(re.finditer(pattern, anonymized)):
            ip = m.group(0)
            if not ip:
                continue
            # Validazione semplice 0-255
            try:
                parts = [int(p) for p in ip.split(".")]
                if len(parts) != 4 or any(p < 0 or p > 255 for p in parts):
                    continue
            except Exception:
                continue
            if ip in anonymized:
                anonymized = anonymized.replace(ip, "[IP]")
                substitutions[f"ip_{ip}"] = "[IP]"
        return anonymized, substitutions

    def _anonymize_license_plates(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce targhe veicoli con [Targa]."""
        substitutions = {}
        anonymized = text
        pattern = getattr(self, "license_plate_pattern", None)
        if not pattern:
            return anonymized, substitutions
        for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
            plate = m.group(0)
            if plate and plate in anonymized:
                anonymized = anonymized.replace(plate, "[Targa]")
                substitutions[f"plate_{plate}"] = "[Targa]"
        return anonymized, substitutions
    
    def _sanitize_dates(self, text: str, data_riferimento: datetime = None) -> Tuple[str, Dict]:
        """
        Sanifica date esatte convertendole in riferimenti relativi
        
        Args:
            text: Testo da sanificare
            data_riferimento: Data di riferimento per calcolo date relative (default: oggi)
                            Se fornita, viene usata per calcolare riferimenti temporali precisi
                            (es: se colloquio è nel 2026, "nel 1993" diventa "33 anni fa")
        
        Esempio:
        "Il 15/03/2024 ha avuto dolore" → "Circa 2 settimane fa ha avuto dolore"
        "Sono stato operato nel 1993" → "Sono stato operato 33 anni fa" (se data_riferimento = 2026)
        """
        substitutions = {}
        anonymized = text
        
        # Usa data_riferimento se fornita, altrimenti usa oggi
        if data_riferimento is None:
            data_riferimento = datetime.now()
        
        today = data_riferimento
        
        # 1. Sanifica date complete (DD/MM/YYYY, YYYY/MM/DD)
        for pattern in self.date_patterns:
            matches = re.finditer(pattern, text)
            for match in matches:
                date_str = match.group(0)
                try:
                    # Prova a parsare la data
                    if '/' in date_str:
                        parts = date_str.split('/')
                    elif '-' in date_str:
                        parts = date_str.split('-')
                    else:
                        continue
                    
                    # Determina formato (DD/MM/YYYY o YYYY/MM/DD)
                    if len(parts[0]) == 4:  # YYYY/MM/DD
                        date_obj = datetime(int(parts[0]), int(parts[1]), int(parts[2]))
                    else:  # DD/MM/YYYY
                        date_obj = datetime(int(parts[2]), int(parts[1]), int(parts[0]))
                    
                    # Calcola differenza
                    delta = today - date_obj
                    
                    # Converti in riferimento relativo (preciso per anni, approssimato per periodi brevi)
                    if delta.days < 7:
                        relative = "pochi giorni fa"
                    elif delta.days < 30:
                        weeks = delta.days // 7
                        relative = f"circa {weeks} settimane fa"
                    elif delta.days < 365:
                        months = delta.days // 30
                        relative = f"circa {months} mesi fa"
                    else:
                        # Per anni, calcolo preciso (non usare "circa")
                        years = delta.days // 365
                        relative = f"{years} anni fa"
                    
                    anonymized = anonymized.replace(date_str, relative)
                    substitutions[f'date_{date_str}'] = relative
                    
                except (ValueError, IndexError):
                    # Se non riesci a parsare, sostituisci con [Data]
                    anonymized = anonymized.replace(date_str, '[Data]')
                    substitutions[f'date_{date_str}'] = '[Data]'
        
        # 2. Sanifica date in formato testuale italiano (es: "7 agosto 2000", "il 7 agosto 2000")
        italian_months = {
            'gennaio': 1, 'febbraio': 2, 'marzo': 3, 'aprile': 4,
            'maggio': 5, 'giugno': 6, 'luglio': 7, 'agosto': 8,
            'settembre': 9, 'ottobre': 10, 'novembre': 11, 'dicembre': 12
        }
        matches = re.finditer(self.date_text_pattern, anonymized, re.IGNORECASE)
        for match in matches:
            full_match = match.group(0)  # "il 7 agosto 2000"
            day = int(match.group(2))  # "7"
            month_name = match.group(3).lower()  # "agosto"
            year = int(match.group(4))  # "2000"
            
            try:
                month = italian_months[month_name]
                date_obj = datetime(year, month, day)
                
                # Calcola differenza
                delta = today - date_obj
                
                # Converti in riferimento relativo
                if delta.days < 7:
                    relative = "pochi giorni fa"
                elif delta.days < 30:
                    weeks = delta.days // 7
                    relative = f"circa {weeks} settimane fa"
                elif delta.days < 365:
                    months_count = delta.days // 30
                    relative = f"circa {months_count} mesi fa"
                else:
                    years_count = delta.days // 365
                    relative = f"{years_count} anni fa"
                
                anonymized = anonymized.replace(full_match, relative)
                substitutions[f'date_text_{full_match}'] = relative
                
            except (ValueError, KeyError, IndexError):
                # Se non riesci a parsare, sostituisci con [Data]
                anonymized = anonymized.replace(full_match, '[Data]')
                substitutions[f'date_text_{full_match}'] = '[Data]'
        
        # 3. Sanifica anni isolati (es: "nel 1993", "anno 2000")
        matches = re.finditer(self.year_pattern, anonymized, re.IGNORECASE)
        for match in matches:
            full_match = match.group(0)  # "nel 1993"
            year_str = match.group(2)  # "1993"
            
            try:
                year = int(year_str)
                
                # Verifica che sia un anno valido
                if self.year_min <= year <= self.year_max:
                    # Calcola differenza in anni
                    years_ago = today.year - year
                    
                    # Converti in riferimento relativo
                    if years_ago < 1:
                        relative = "quest'anno"
                    elif years_ago == 1:
                        relative = "l'anno scorso"
                    elif years_ago < 5:
                        relative = f"{years_ago} anni fa"
                    elif years_ago < 10:
                        relative = f"{years_ago} anni fa"
                    elif years_ago < 20:
                        relative = f"{years_ago} anni fa"
                    else:
                        # Usa sempre il valore preciso (es: 33 anni fa, non "circa 30 anni fa")
                        relative = f"{years_ago} anni fa"
                    
                    # Sostituisci mantenendo la preposizione
                    preposition = match.group(1)  # "nel", "nell'", etc.
                    anonymized = anonymized.replace(full_match, f"{preposition} {relative}")
                    substitutions[f'year_{year}'] = relative
                    
            except (ValueError, IndexError):
                continue
        
        return anonymized, substitutions

    def _sanitize_compact_dates(self, text: str, data_riferimento: datetime = None) -> Tuple[str, Dict]:
        """
        Sanifica date in formati compatti tipici di trascrizioni, es. "16 051965" (DD + MMYYYY).
        Converte, se possibile, in riferimento relativo; altrimenti sostituisce con [Data].
        """
        substitutions = {}
        anonymized = text

        if data_riferimento is None:
            data_riferimento = datetime.now()

        pattern = getattr(self, "date_compact_pattern", None)
        if not pattern:
            return anonymized, substitutions

        for m in list(re.finditer(pattern, anonymized)):
            raw = m.group(0)
            day_s = m.group(1)
            month_s = m.group(2)
            year_s = m.group(3)
            try:
                day = int(day_s)
                month = int(month_s)
                year = int(year_s)
                date_obj = datetime(year, month, day)
                delta = data_riferimento - date_obj
                if delta.days < 0:
                    # Data futura o parsing ambiguo: maschera
                    relative = "[Data]"
                elif delta.days < 7:
                    relative = "pochi giorni fa"
                elif delta.days < 30:
                    weeks = max(1, delta.days // 7)
                    relative = f"circa {weeks} settimane fa"
                elif delta.days < 365:
                    months = max(1, delta.days // 30)
                    relative = f"circa {months} mesi fa"
                else:
                    years = max(1, delta.days // 365)
                    relative = f"{years} anni fa"
            except Exception:
                relative = "[Data]"

            if raw and raw in anonymized:
                anonymized = anonymized.replace(raw, relative)
                substitutions[f"date_compact_{raw}"] = relative

        return anonymized, substitutions

    @staticmethod
    def _text_is_mostly_english(text: str) -> bool:
        """Euristica leggera: testo prevalentemente in inglese (dialoghi / note)."""
        if not text or not isinstance(text, str):
            return False
        sample = f" {text.lower()[:4000]} "
        en_markers = (
            " the ", " was ", " born ", " your ", " how ", " what ", " you ", " are ",
            " name ", " old ", " from ", " live ", " i'm ", " i am ", " whats ", " where ",
        )
        it_markers = (
            " il ", " la ", " di ", " che ", " sono ", " nato ", " stata ", " stato ",
            " come ", " anche ", " perché ", " perchè ",
        )
        en_c = sum(1 for m in en_markers if m in sample)
        it_c = sum(1 for m in it_markers if m in sample)
        # Frasi tipiche da dialogo (anche senza spazi " the " attorno, es. "Whats, your name")
        if any(
            x in sample
            for x in (
                " your name",
                " my name ",
                " how old ",
                " born in ",
                " i was ",
                " whats",
                "what's",
            )
        ):
            en_c += 4
        return en_c >= 2 and en_c >= it_c

    def _delta_to_relative_phrase(self, today: datetime, date_obj: datetime) -> str:
        """Converte (oggi - data) in una frase relativa coerente con il resto dell'anonimizzatore."""
        delta = today - date_obj
        if delta.days < 0:
            return "[Data]"
        if delta.days < 7:
            return "pochi giorni fa"
        if delta.days < 30:
            weeks = max(1, delta.days // 7)
            return f"circa {weeks} settimane fa"
        if delta.days < 365:
            months = max(1, delta.days // 30)
            return f"circa {months} mesi fa"
        years = max(1, delta.days // 365)
        return f"{years} anni fa"

    def _sanitize_english_dates(self, text: str, data_riferimento: datetime = None) -> Tuple[str, Dict]:
        """Sanifica date testuali in inglese (DD month YYYY, month DD, YYYY)."""
        substitutions: Dict[str, str] = {}
        anonymized = text
        if data_riferimento is None:
            data_riferimento = datetime.now()
        today = data_riferimento
        months = getattr(self, "english_months_map", None) or {}

        dmy_pat = getattr(self, "date_english_dmy_pattern", None)
        if dmy_pat:
            for m in list(re.finditer(dmy_pat, anonymized, re.IGNORECASE)):
                raw = m.group(0)
                day = int(m.group(1))
                month_name = m.group(2).lower()
                year = int(m.group(3))
                try:
                    month = months[month_name]
                    date_obj = datetime(year, month, day)
                    relative = self._delta_to_relative_phrase(today, date_obj)
                except Exception:
                    relative = "[Data]"
                if raw and raw in anonymized:
                    anonymized = anonymized.replace(raw, relative)
                    substitutions[f"date_en_dmy_{raw}"] = relative

        mdy_pat = getattr(self, "date_english_mdy_pattern", None)
        if mdy_pat:
            for m in list(re.finditer(mdy_pat, anonymized, re.IGNORECASE)):
                raw = m.group(0)
                month_name = m.group(1).lower()
                day = int(m.group(2))
                year = int(m.group(3))
                try:
                    month = months[month_name]
                    date_obj = datetime(year, month, day)
                    relative = self._delta_to_relative_phrase(today, date_obj)
                except Exception:
                    relative = "[Data]"
                if raw and raw in anonymized:
                    anonymized = anonymized.replace(raw, relative)
                    substitutions[f"date_en_mdy_{raw}"] = relative

        return anonymized, substitutions

    def _anonymize_english_name_intros(self, text: str) -> Tuple[str, Dict]:
        """Maschera nomi introdotti in frasi inglesi comuni (anche minuscoli da trascrizione)."""
        substitutions: Dict[str, str] = {}
        anonymized = text
        for pattern in getattr(self, "english_name_intro_patterns", []) or []:
            for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
                full = m.group(0)
                if full and full in anonymized:
                    anonymized = anonymized.replace(full, "[Paziente]")
                    substitutions[f"en_name_intro_{full}"] = "[Paziente]"
        return anonymized, substitutions

    def _anonymize_document_ids(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce numeri documento (carta d'identità ecc.) con [Documento]."""
        substitutions = {}
        anonymized = text
        patterns = getattr(self, "document_id_patterns", []) or []
        for pattern in patterns:
            for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
                full = m.group(0)
                doc_id = m.group(2) if m.lastindex and m.lastindex >= 2 else None
                if doc_id and doc_id in anonymized:
                    anonymized = anonymized.replace(doc_id, "[Documento]")
                    substitutions[f"doc_{doc_id}"] = "[Documento]"
                elif full and full in anonymized:
                    anonymized = anonymized.replace(full, "[Documento]")
                    substitutions[f"doc_{full}"] = "[Documento]"
        return anonymized, substitutions

    def _anonymize_simple_locations(self, text: str) -> Tuple[str, Dict]:
        """
        Fallback semplice per località in frasi comuni ("nato a X", "vive a Y").
        Non tenta di anonimizzare tutte le città: solo contesti ad alta probabilità di PII.
        """
        substitutions = {}
        anonymized = text
        patterns = (getattr(self, "simple_location_patterns", []) or []) + (
            getattr(self, "english_location_patterns", []) or []
        )
        for pattern in patterns:
            for m in list(re.finditer(pattern, anonymized, re.IGNORECASE)):
                full = m.group(0)
                loc = m.group(2) if m.lastindex and m.lastindex >= 2 else None
                if not loc and m.lastindex and m.lastindex >= 1:
                    # Pattern inglesi: un solo gruppo cattura la località (es. born in Turkey)
                    loc = m.group(1)
                # Evita di mangiare troppo testo: tronca a primo separatore comune
                if loc:
                    loc_clean = re.split(r"[.,;\n]", loc, maxsplit=1)[0].strip()
                    if loc_clean and loc_clean in anonymized:
                        anonymized = anonymized.replace(loc_clean, "[Località]")
                        substitutions[f"loc_{loc_clean}"] = "[Località]"
                elif full and full in anonymized:
                    anonymized = anonymized.replace(full, "[Località]")
                    substitutions[f"loc_{full}"] = "[Località]"
        return anonymized, substitutions
    
    def _anonymize_age(self, text: str) -> Tuple[str, Dict]:
        """
        Sostituisce età esplicita con range
        
        Nota: Pattern migliorato per evitare conflitti con date già processate
        (es: "circa 30 anni fa" non deve essere riconosciuto come età)
        """
        substitutions = {}
        anonymized = text
        
        # Pattern migliorato: deve essere seguito da "anni" ma NON da "anni fa" (che indica una data)
        # Cattura solo "X anni" senza "fa" dopo
        age_pattern_improved = r'\b(\d{1,3})\s+anni\b(?!\s+fa)'
        
        matches = re.finditer(age_pattern_improved, text)
        for match in matches:
            age = int(match.group(1))
            
            # Verifica che non sia già parte di una data processata
            # (es: "circa 30 anni fa" non deve essere processato)
            match_text = match.group(0)
            match_start = match.start()
            
            # Controlla se già parte di un range età / data processata
            # (es. «circa 50-60 anni», «oltre 70 anni», «30 anni fa»)
            if match_start > 0:
                before_text = text[max(0, match_start - 16):match_start].lower()
                if (
                    "circa" in before_text
                    or "oltre" in before_text
                    or "fa" in before_text
                    or re.search(r"\d\s*-\s*$", before_text)
                ):
                    continue
            
            # Converti in range
            if age < 18:
                age_range = "minorenne"
            elif age < 30:
                age_range = "circa 20-30 anni"
            elif age < 40:
                age_range = "circa 30-40 anni"
            elif age < 50:
                age_range = "circa 40-50 anni"
            elif age < 60:
                age_range = "circa 50-60 anni"
            elif age < 70:
                age_range = "circa 60-70 anni"
            else:
                age_range = "oltre 70 anni"
            
            anonymized = anonymized.replace(match_text, age_range)
            substitutions[f'age_{age}'] = age_range
        
        return anonymized, substitutions
    
    def _anonymize_companies(self, text: str) -> Tuple[str, Dict]:
        """Sostituisce riferimenti aziendali/strutture con [Struttura]"""
        substitutions = {}
        anonymized = text
        
        for pattern in self.company_patterns:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                company = match.group(0)
                anonymized = anonymized.replace(company, '[Struttura]')
                substitutions[f'company_{company}'] = '[Struttura]'
        
        return anonymized, substitutions
    
    def prepare_anthropometric_data(self, paziente_data: Dict) -> Dict:
        """
        Prepara dati antropometrici anonimizzati per invio API
        
        Mantiene solo: età, peso, altezza (già anonimi)
        Rimuove: nome, cognome, codice fiscale, indirizzo, telefono, email
        """
        safe_data = {
            'eta': paziente_data.get('eta'),
            'peso': paziente_data.get('peso'),
            'altezza': paziente_data.get('altezza'),
            'sesso': paziente_data.get('sesso'),  # Anonimo
        }
        
        # Rimuovi tutti i campi identificativi
        excluded_fields = [
            'nome', 'cognome', 'codice_fiscale', 'telefono', 
            'email', 'indirizzo', 'data_nascita', 'id'
        ]
        
        for field in excluded_fields:
            if field in safe_data:
                del safe_data[field]
        
        return safe_data


class ConsentManager:
    """
    Gestore consensi GDPR per controllo accesso AI
    """
    
    def __init__(self, db_manager):
        self.db = db_manager
        self._init_consensi_table()
    
    def _init_consensi_table(self):
        """Inizializza tabella consensi pazienti"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS consensi_pazienti (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    tipo_consenso TEXT NOT NULL,  -- 'dati_sanitari', 'finalita_ulteriori'
                    data_consenso TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    versione_informativa TEXT NOT NULL,  -- Versione informativa al momento del consenso
                    firma_digitale TEXT,
                    ip_address TEXT,
                    revocato BOOLEAN DEFAULT 0,
                    data_revoca TIMESTAMP,
                    note TEXT,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')
            
            # Indice per ricerca rapida
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_consensi_paziente_tipo 
                ON consensi_pazienti(paziente_id, tipo_consenso)
            ''')
            
            conn.commit()
    
    def verifica_consenso_ai(self, paziente_id: str, versione_informativa_richiesta: str = "1.0") -> bool:
        """
        Verifica se il paziente ha dato consenso valido per analisi AI
        
        Args:
            paziente_id: ID paziente
            versione_informativa_richiesta: Versione informativa richiesta
            
        Returns:
            bool: True se consenso valido e aggiornato
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT versione_informativa, revocato, data_consenso
                    FROM consensi_pazienti
                    WHERE paziente_id = ? AND tipo_consenso = 'dati_sanitari'
                    AND (revocato IS NULL OR revocato = 0)
                    ORDER BY data_consenso DESC
                    LIMIT 1
                ''', (paziente_id,))
                
                result = cursor.fetchone()
                
                if not result:
                    logger.warning(f"Nessun consenso trovato per paziente {paziente_id}")
                    return False
                
                versione_consenso, revocato, data_consenso = result
                
                # Verifica che il consenso sia aggiornato all'ultima versione
                if versione_consenso != versione_informativa_richiesta:
                    logger.warning(f"Consenso non aggiornato per paziente {paziente_id}: {versione_consenso} vs {versione_informativa_richiesta}")
                    return False
                
                return True
                
        except Exception as e:
            logger.error(f"Errore verifica consenso: {e}")
            return False
    
    def registra_consenso(self, paziente_id: str, tipo_consenso: str, 
                         versione_informativa: str, firma_digitale: str = None, 
                         ip_address: str = None) -> bool:
        """
        Registra un nuovo consenso nel database
        
        Args:
            paziente_id: ID paziente
            tipo_consenso: 'dati_sanitari' o 'finalita_ulteriori'
            versione_informativa: Versione informativa
            firma_digitale: Hash firma digitale (opzionale)
            ip_address: IP address (opzionale)
            
        Returns:
            bool: True se registrato con successo
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO consensi_pazienti 
                    (paziente_id, tipo_consenso, versione_informativa, firma_digitale, ip_address)
                    VALUES (?, ?, ?, ?, ?)
                ''', (paziente_id, tipo_consenso, versione_informativa, firma_digitale, ip_address))
                
                conn.commit()
                logger.info(f"Consenso registrato per paziente {paziente_id}, tipo: {tipo_consenso}")
                return True
                
        except Exception as e:
            logger.error(f"Errore registrazione consenso: {e}")
            return False
    
    def revoca_consenso(self, paziente_id: str, tipo_consenso: str) -> bool:
        """
        Revoca un consenso esistente
        
        Args:
            paziente_id: ID paziente
            tipo_consenso: Tipo consenso da revocare
            
        Returns:
            bool: True se revocato con successo
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE consensi_pazienti
                    SET revocato = 1, data_revoca = CURRENT_TIMESTAMP
                    WHERE paziente_id = ? AND tipo_consenso = ? AND revocato = 0
                ''', (paziente_id, tipo_consenso))
                
                conn.commit()
                logger.info(f"Consenso revocato per paziente {paziente_id}, tipo: {tipo_consenso}")
                return True
                
        except Exception as e:
            logger.error(f"Errore revoca consenso: {e}")
            return False


class AuditLogger:
    """
    Logger per audit trail chiamate API esterne
    """
    
    def __init__(self, db_manager):
        self.db = db_manager
        self._init_audit_table()
    
    def _init_audit_table(self):
        """Inizializza tabella audit log"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            # Prima crea la tabella se non esiste (schema completo per DB nuovi)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS audit_log_api (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    paziente_id TEXT NOT NULL,
                    user_id INTEGER,  -- ID utente che ha fatto la chiamata (costi personali)
                    tipo_api TEXT NOT NULL,  -- 'gemini', 'who'
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    versione_api TEXT,
                    successo BOOLEAN DEFAULT 1,
                    tempo_impiegato_ms INTEGER,
                    errori TEXT,  -- JSON con errori se presenti
                    dati_inviati_anonimizzati BOOLEAN DEFAULT 1,  -- Flag che conferma anonimizzazione
                    prompt_tokens INTEGER DEFAULT 0,
                    output_tokens INTEGER DEFAULT 0,
                    total_tokens INTEGER DEFAULT 0,
                    thoughts_tokens INTEGER DEFAULT 0,
                    cached_tokens INTEGER DEFAULT 0,
                    input_cost_usd REAL DEFAULT 0.0,
                    output_cost_usd REAL DEFAULT 0.0,
                    total_cost_usd REAL DEFAULT 0.0,
                    FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                )
            ''')

            # Colonne attuali DOPO il CREATE (altrimenti PRAGMA vuoto + ADD user_id duplicava la colonna)
            cursor.execute("PRAGMA table_info(audit_log_api)")
            columns = [row[1] for row in cursor.fetchall()]

            # Aggiungi colonne se non esistono (per database esistenti creati senza alcune colonne)
            if 'user_id' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN user_id INTEGER')
            
            if 'prompt_tokens' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN prompt_tokens INTEGER DEFAULT 0')
            if 'output_tokens' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN output_tokens INTEGER DEFAULT 0')
            if 'total_tokens' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN total_tokens INTEGER DEFAULT 0')
            if 'thoughts_tokens' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN thoughts_tokens INTEGER DEFAULT 0')
            if 'cached_tokens' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN cached_tokens INTEGER DEFAULT 0')
            if 'input_cost_usd' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN input_cost_usd REAL DEFAULT 0.0')
            if 'output_cost_usd' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN output_cost_usd REAL DEFAULT 0.0')
            if 'total_cost_usd' not in columns:
                cursor.execute('ALTER TABLE audit_log_api ADD COLUMN total_cost_usd REAL DEFAULT 0.0')
            
            # Indici per ricerca
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_audit_paziente 
                ON audit_log_api(paziente_id, timestamp)
            ''')
            
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_audit_tipo 
                ON audit_log_api(tipo_api, timestamp)
            ''')
            
            # 🆕 Indice per user_id (per query costi per utente)
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_audit_user 
                ON audit_log_api(user_id, timestamp)
            ''')
            
            conn.commit()
    
    def log_api_call(self, paziente_id: str, tipo_api: str, versione_api: str,
                    successo: bool, tempo_impiegato_ms: int, errori: List[str] = None,
                    token_data: Optional[Dict] = None, cost_data: Optional[Dict] = None,
                    user_id: Optional[int] = None):
        """
        Registra chiamata API esterna nell'audit log con token e costi.
        
        IMPORTANTE: Ogni utente ha la propria API key, quindi user_id è CRITICO
        per tracciare correttamente i costi personali di ciascun utente.
        
        Args:
            paziente_id: ID paziente (anonimo)
            user_id: ID utente che ha fatto la chiamata (CRITICO per costi personali)
            tipo_api: 'gemini' o 'who'
            versione_api: Versione API utilizzata
            successo: True se chiamata riuscita
            tempo_impiegato_ms: Tempo impiegato in millisecondi
            errori: Lista errori (opzionale)
            token_data: Dict con token counts (opzionale)
            cost_data: Dict con costi calcolati (opzionale)
        """
        try:
            # 🆕 Recupera user_id da session_state se non fornito
            if user_id is None:
                try:
                    import streamlit as st
                    if st.session_state.get('user'):
                        user_id = st.session_state.user.get('user_id')
                except:
                    pass  # Se streamlit non disponibile, continua senza user_id
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                errori_json = None
                if errori:
                    import json
                    errori_json = json.dumps(errori)
                
                # Estrai dati token e costi
                prompt_tokens = token_data.get('prompt_token_count', 0) if token_data else 0
                output_tokens = token_data.get('candidates_token_count', 0) if token_data else 0
                total_tokens = token_data.get('total_token_count', 0) if token_data else 0
                thoughts_tokens = token_data.get('thoughts_token_count', 0) if token_data else 0
                cached_tokens = token_data.get('cached_content_token_count', 0) if token_data else 0
                
                input_cost = cost_data.get('input_cost', 0.0) if cost_data else 0.0
                output_cost = cost_data.get('output_cost', 0.0) if cost_data else 0.0
                total_cost = cost_data.get('total_cost', 0.0) if cost_data else 0.0
                
                cursor.execute('''
                    INSERT INTO audit_log_api 
                    (paziente_id, user_id, tipo_api, versione_api, successo, tempo_impiegato_ms, errori, 
                     dati_inviati_anonimizzati, prompt_tokens, output_tokens, total_tokens, 
                     thoughts_tokens, cached_tokens, input_cost_usd, output_cost_usd, total_cost_usd)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, user_id, tipo_api, versione_api, successo, tempo_impiegato_ms, errori_json, True,
                      prompt_tokens, output_tokens, total_tokens, thoughts_tokens, cached_tokens,
                      input_cost, output_cost, total_cost))
                
                conn.commit()
                logger.info(f"Audit log registrato: {tipo_api} per paziente {paziente_id} | User: {user_id} | Costo: ${total_cost:.6f}")
                
        except Exception as e:
            logger.error(f"Errore registrazione audit log: {e}")

