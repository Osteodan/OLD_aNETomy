import builtins
import os
import requests
import re
from datetime import datetime, timedelta
from urllib.parse import quote
from core.config import Config


def _who_entity_resolve_verbose() -> bool:
    """False se ANETOMY_WHO_QUIET=1: meno log durante risoluzione URI→codice (molti 404 sono normali)."""
    return os.getenv("ANETOMY_WHO_QUIET", "").lower() not in ("1", "true", "yes")

# Timeout HTTP ricerca WHO (secondi): evita attese lunghe su endpoint lenti
WHO_HTTP_TIMEOUT = 14

# Release ICD-11 allineata agli altri endpoint del servizio (vedi swagger WHO)
WHO_ICD_RELEASE_ID = "2025-01"

# Cap chiamate HTTP in una risoluzione URI→codice (evita tempesta parent/child su hit fuzzy)
WHO_ENTITY_RESOLVE_HTTP_BUDGET = 8


def _who_log(*args, **kwargs):
    """Stampa su stdout sicura per Windows cp1252 (emoji / Unicode nel messaggio o nelle variabili)."""
    try:
        builtins.print(*args, **kwargs)
    except UnicodeEncodeError:
        line = " ".join(str(a).encode("ascii", errors="replace").decode("ascii") for a in args)
        builtins.print(line, end=kwargs.get("end", "\n"), flush=kwargs.get("flush", False))


# Condivisi tra tutte le istanze WHOService (Streamlit ricrea spesso il client)
_WHO_TRANSLATE_CACHE = {}
_WHO_TRANSLATE_CACHE_MAX = 400
_WHO_GEMINI_MODEL = None
_WHO_GEMINI_MODEL_NAME = None


class WHOService:
    """Client WHO ICD-11/ICF API con traduzione Gemini automatica"""
    
    def __init__(self, client_id=None, client_secret=None, db_manager=None):
        self.client_id = client_id or Config.WHO_CLIENT_ID
        self.client_secret = client_secret or Config.WHO_CLIENT_SECRET
        self._db_manager = db_manager
        self.token = None
        self.token_expiry = None
        self.base_url = "https://id.who.int"
        self.auth_url = "https://icdaccessmanagement.who.int/connect/token"
        # None = illimitato (legacy); int = GET rimanenti in questo batch di risoluzione
        self._entity_resolve_http_left = None

    def _begin_entity_resolve_budget(self, max_http=None):
        """Attiva un budget GET per evitare ricorsioni parent/child su liste grosse."""
        n = WHO_ENTITY_RESOLVE_HTTP_BUDGET if max_http is None else int(max_http)
        self._entity_resolve_http_left = max(0, n)

    def _end_entity_resolve_budget(self) -> None:
        self._entity_resolve_http_left = None

    def _consume_entity_resolve_http(self) -> bool:
        """False se il budget è esaurito (salta ulteriore GET)."""
        left = self._entity_resolve_http_left
        if left is None:
            return True
        if left <= 0:
            return False
        self._entity_resolve_http_left = left - 1
        return True
        
    def authenticate(self):
        """Autentica con le WHO API"""
        if not self.client_id or not self.client_secret:
            _who_log("❌ WHO API: Credenziali mancanti (client_id o client_secret)")
            return False
        
        # Se il token è ancora valido, riutilizzalo
        if self.token and self.token_expiry and datetime.now() < self.token_expiry:
            return True
            
        try:
            auth = (self.client_id, self.client_secret)
            data = {
                'grant_type': 'client_credentials',
                'scope': 'icdapi_access'
            }
            headers = {
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            _who_log(f"🔐 WHO API: Tentativo autenticazione...")
            response = requests.post(
                self.auth_url,
                auth=auth,
                data=data,
                headers=headers,
                timeout=30
            )
            
            if response.status_code == 200:
                token_data = response.json()
                self.token = token_data.get('access_token')
                expires_in = token_data.get('expires_in', 3600)
                self.token_expiry = datetime.now() + timedelta(seconds=expires_in - 60)
                _who_log("✅ WHO API: Autenticazione riuscita")
                return True
            else:
                _who_log(f"❌ WHO API: Autenticazione fallita - Status code: {response.status_code}")
                if response.status_code == 401:
                    _who_log("❌ WHO API: Credenziali non valide")
                try:
                    error_data = response.json()
                    _who_log(f"❌ WHO API: Errore: {error_data}")
                except:
                    _who_log(f"❌ WHO API: Risposta: {response.text[:200]}")
                return False
                
        except Exception as e:
            _who_log(f"❌ WHO API: Errore durante l'autenticazione: {str(e)}")
            import traceback
            traceback.print_exc()
            return False
    
    @staticmethod
    def _salta_traduzione_per_codice_o_icf(query: str) -> bool:
        """True se la stringa è quasi certamente un codice classificazione: niente Gemini.

        Copre MMS (`ME84.0`, `NC12.20`), post-coordinati (`NC12.20&XK8G`, stem/`&XK…`)
        e ICF (`d450`, `b710.1`). Le frasi cliniche con spazi restano traducibili.
        """
        q = (query or "").strip()
        if not q or len(q) > 48:
            return False
        # Frase libera (termine WHO EN/IT): non è un codice
        if any(ch.isspace() for ch in q):
            return False
        ql = q.lower()
        # ICF tipico: lettera minuscola + cifra
        if re.match(r"^[a-z]\d[\w.]*$", ql):
            return True
        # MMS / ICD-11 tabellare, anche post-coordinato con & o /
        # es. NC12.20&XK8G, ME84.0, BA00.Z, NA07.09/XK9K
        if re.match(
            r"^[A-Za-z][A-Za-z0-9.]{0,20}(&[A-Za-z][A-Za-z0-9.]{0,20})*(/[A-Za-z0-9.]+)?$",
            q,
        ) and re.search(r"\d", q):
            return True
        return False

    @staticmethod
    def _cache_traduzione_set(key_norm: str, value: str):
        global _WHO_TRANSLATE_CACHE
        if len(_WHO_TRANSLATE_CACHE) >= _WHO_TRANSLATE_CACHE_MAX:
            _WHO_TRANSLATE_CACHE.clear()
        _WHO_TRANSLATE_CACHE[key_norm] = value

    @staticmethod
    def _get_gemini_model():
        global _WHO_GEMINI_MODEL, _WHO_GEMINI_MODEL_NAME
        if _WHO_GEMINI_MODEL is not None:
            return _WHO_GEMINI_MODEL
        try:
            import google.generativeai as genai
        except ImportError:
            return None
        _first = getattr(Config, "GEMINI_MODEL_NON_SOAP_FIRST", None) or "gemini-2.5-flash-lite"
        _first = str(_first).strip() or "gemini-2.5-flash-lite"
        _rest = (
            "gemini-2.5-flash",
            "gemini-2.0-flash",
            "gemini-1.5-flash",
            "gemini-pro",
        )
        for name in (_first,) + tuple(n for n in _rest if n != _first):
            try:
                _WHO_GEMINI_MODEL = genai.GenerativeModel(name)
                _WHO_GEMINI_MODEL_NAME = name
                return _WHO_GEMINI_MODEL
            except Exception:
                continue
        return None

    @staticmethod
    def _normalizza_query_ricerca(query) -> str:
        """Ultimo segmento se la query è una catena ``A → B → B`` (storico/Gemini)."""
        q = str(query or "").strip()
        if not q:
            return q
        if "→" in q or "->" in q:
            parts = re.split(r"\s*(?:→|->)\s*", q)
            parts = [p.strip() for p in parts if p and str(p).strip()]
            if parts:
                q = parts[-1]
        return q.strip()

    def _translate_with_gemini(self, query, api_key=None):
        """Traduce termine italiano in inglese usando Gemini AI"""
        query = self._normalizza_query_ricerca(query)
        if not query:
            return query
        key_norm = query.lower()
        if key_norm in _WHO_TRANSLATE_CACHE:
            return _WHO_TRANSLATE_CACHE[key_norm]

        if self._salta_traduzione_per_codice_o_icf(query):
            self._cache_traduzione_set(key_norm, query)
            return query

        query_lower = query.lower().strip()
        
        # Dizionario base di traduzioni comuni
        traduzioni_comuni = {
            'mal di testa': 'headache',
            'cefalea': 'headache',
            'mal di schiena': 'back pain',
            'lombalgia': 'lumbar pain',
            'dolore lombare': 'lumbar pain',
            'cervicalgia': 'neck pain',
            'dolore cervicale': 'neck pain',
            'dolore': 'pain',
            'disfunzione': 'dysfunction',
            'limitazione': 'limitation',
            'mobilità': 'mobility',
            'camminare': 'walking',
            'correre': 'running',
            'equilibrio': 'balance',
            'respirazione': 'breathing',
            'deglutizione': 'swallowing',
            'parlare': 'speaking',
            'mangiare': 'eating',
            'scrivere': 'writing',
            'leggere': 'reading',
            'visione': 'vision',
            'udito': 'hearing',
            'cognizione': 'cognition',
            'memoria': 'memory',
            'linguaggio': 'language',
            'bruxismo': 'bruxism',
            'cervicalgia': 'neck pain',
        }
        
        # Controlla se è già in inglese (parole comuni)
        english_terms = ['walking', 'running', 'pain', 'vision', 'hearing', 'balance', 
                        'mobility', 'cognition', 'memory', 'language', 'breathing',
                        'swallowing', 'speaking', 'eating', 'writing', 'reading',
                        'headache', 'back', 'lumbar', 'neck', 'dysfunction', 'limitation']
        
        # Se contiene termini inglesi comuni, probabilmente è già in inglese
        if any(term in query_lower for term in english_terms):
            self._cache_traduzione_set(key_norm, query)
            return query

        # Rete di sicurezza: codice clinico senza spazi (anche post-coord. lungo)
        if self._sembra_codice_clinico_who(query) and not any(ch.isspace() for ch in query):
            self._cache_traduzione_set(key_norm, query)
            return query
        
        # Prova traduzione dal dizionario
        if query_lower in traduzioni_comuni:
            translated = traduzioni_comuni[query_lower]
            _who_log(f"🌐 WHO API: Traduzione '{query}' -> '{translated}' (dizionario)")
            self._cache_traduzione_set(key_norm, translated)
            return translated
        
        # Cerca traduzioni parziali (se la query contiene una parola del dizionario)
        for it_term, en_term in traduzioni_comuni.items():
            if it_term in query_lower:
                translated = query_lower.replace(it_term, en_term)
                _who_log(f"🌐 WHO API: Traduzione parziale '{query}' -> '{translated}'")
                self._cache_traduzione_set(key_norm, translated)
                return translated
        
        # Se c'è API key Gemini, prova traduzione con AI (modello riusato)
        if api_key:
            try:
                import google.generativeai as genai
                genai.configure(api_key=api_key)
                model = self._get_gemini_model()
                if model:
                    prompt = (
                        "Traduci questo termine medico italiano in inglese. "
                        "Rispondi SOLO con la traduzione, senza spiegazioni.\n\n"
                        f"Termine: {query}"
                    )
                    import time as _time

                    _t0 = _time.perf_counter()
                    response = model.generate_content(prompt)
                    _elapsed_ms = int((_time.perf_counter() - _t0) * 1000)
                    if self._db_manager:
                        try:
                            from core.gemini_audit_helper import log_gemini_generate_content_audit

                            log_gemini_generate_content_audit(
                                self._db_manager,
                                response,
                                _WHO_GEMINI_MODEL_NAME or "gemini-2.5-flash",
                                "who_translate",
                                successo=bool(
                                    response and hasattr(response, "text") and response.text
                                ),
                                tempo_ms=_elapsed_ms,
                            )
                        except Exception:
                            pass
                    if response and hasattr(response, "text"):
                        translated = response.text.strip().strip("\"'.,;:")
                        _who_log(f"🌐 WHO API: Traduzione Gemini '{query}' -> '{translated}'")
                        self._cache_traduzione_set(key_norm, translated)
                        return translated
            except Exception as e:
                _who_log(f"⚠️ WHO API: Errore traduzione Gemini: {str(e)}")
        
        # Fallback: usa query originale
        _who_log(f"⚠️ WHO API: Nessuna traduzione trovata per '{query}', uso originale (potrebbe non funzionare)")
        self._cache_traduzione_set(key_norm, query)
        return query
    
    @staticmethod
    def _normalize_icd_token(code: str) -> str:
        if not code:
            return ""
        s = str(code).strip()
        # Confronta sullo stem pre-post-coordinazione (NC12.20&XK8G ≈ NC12.20)
        if "&" in s:
            s = s.split("&", 1)[0].strip()
        if "/" in s:
            s = s.split("/", 1)[0].strip()
        return re.sub(r"[^a-zA-Z0-9]", "", s).lower()

    @staticmethod
    def _unwrap_who_scalar(val):
        """Normalizza valori WHO (stringa, numero o oggetto JSON-LD)."""
        if val is None:
            return ""
        if isinstance(val, str):
            return val.strip()
        if isinstance(val, (int, float)):
            return str(val).strip()
        if isinstance(val, dict):
            for k in ("@value", "value", "@code"):
                if k in val and val[k] not in (None, ""):
                    return WHOService._unwrap_who_scalar(val[k])
            if val.get("codingPart") not in (None, ""):
                return WHOService._unwrap_who_scalar(val["codingPart"])
            return ""
        return str(val).strip() if val else ""

    @classmethod
    def _sembra_codice_clinico_who(cls, s: str) -> bool:
        """
        True se sembra un codice MMS/ICF mostrato in clinica, non un ID interno WHO
        (es. solo cifre lunghe, UUID).
        """
        if not s or not isinstance(s, str):
            return False
        t = s.strip()
        if not t or len(t) > 36:
            return False
        if t.isdigit():
            return False
        if re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-", t, re.I):
            return False
        has_let = any(c.isalpha() for c in t)
        has_dig = any(c.isdigit() for c in t)
        return has_let and has_dig

    @classmethod
    def _codice_da_browser_url_who(cls, browser_url: str) -> str:
        if not browser_url or "#" not in browser_url:
            return ""
        frag = browser_url.split("#")[-1].replace("!", "").strip()
        if not frag:
            return ""
        return frag if cls._sembra_codice_clinico_who(frag) else ""

    def _estrai_codice_superficiale_entity(self, entity: dict) -> str:
        """Solo campi del risultato search: mai l'ID numerico finale dell'URI."""
        if not isinstance(entity, dict):
            return ""
        for key in ("theCode", "code", "@code"):
            raw = entity.get(key)
            s = self._unwrap_who_scalar(raw)
            if s and self._sembra_codice_clinico_who(s):
                return s
        bu = entity.get("browserUrl") or ""
        s = self._codice_da_browser_url_who(bu)
        if s:
            return s
        return ""

    def _risolvi_codice_who_per_entita(
        self, entity: dict, is_icf: bool, *, allow_network: bool = True
    ) -> str:
        """
        Codice MMS/ICF canonico: prima campi + hash URL plausibili, altrimenti GET
        linearizzazione (get_entity_code) — evita ID seriali dall'URI.
        """
        _ = is_icf
        s = self._estrai_codice_superficiale_entity(entity).strip()
        if self._sembra_codice_clinico_who(s):
            return s
        if not allow_network:
            return ""
        uri = (entity.get("@id") or entity.get("id") or "").strip()
        if not uri:
            return ""
        try:
            resolved = self.get_entity_code(uri)
        except Exception:
            resolved = None
        rs = str(resolved).strip() if resolved else ""
        return rs if self._sembra_codice_clinico_who(rs) else ""

    def risolvi_codice_da_entita_ricerca_who(self, entity: dict, is_icf: bool) -> str:
        """API pubblica per UI e servizi: stesso codice della verifica automatica."""
        return self._risolvi_codice_who_per_entita(entity, is_icf)

    @classmethod
    def _icd_tokens_equivalent(cls, a: str, b: str) -> bool:
        """Confronto codici MMS (es. MG30.0 vs MG30, MA00.0 vs MA00)."""
        na, nb = cls._normalize_icd_token(a), cls._normalize_icd_token(b)
        if not na or not nb:
            return False
        if na == nb:
            return True
        short, long = (na, nb) if len(na) <= len(nb) else (nb, na)
        # ICF tipo d450 / d45: prefisso breve con lettera+digit iniziale
        icf_style = bool(re.match(r"^[a-z]\d", short))
        if icf_style:
            min_prefix = 2 if len(short) <= 3 else 3
        else:
            min_prefix = 4
        if len(short) < min_prefix:
            return False
        return long.startswith(short)

    @classmethod
    def _varianti_query_codice_who(cls, codice_str: str, is_icf: bool) -> list:
        """Più tentativi di ricerca sullo stesso codice (post-coord., maiuscole, ICF compatto)."""
        s = (codice_str or "").strip()
        if not s:
            return []
        out = []
        seen = set()

        def add(x: str):
            x = (x or "").strip()
            if not x:
                return
            k = x.lower()
            if k in seen:
                return
            seen.add(k)
            out.append(x)

        add(s)
        if is_icf:
            add(s.lower())
            compact = re.sub(r"[^a-zA-Z0-9]", "", s)
            if compact and compact.lower() != s.lower():
                add(compact)
        else:
            add(s.upper())
            nospace = re.sub(r"\s+", "", s)
            if nospace.lower() != s.lower():
                add(nospace)
            # Post-coordinazione ICD-11: stem prima di & (NC12.20&XK8G → NC12.20)
            if "&" in s:
                stem = s.split("&", 1)[0].strip()
                add(stem)
                add(stem.upper())
            if "/" in s:
                stem = s.split("/")[0].strip()
                add(stem)
                add(stem.upper())
        return out[:8]

    @classmethod
    def _testi_condizione_e_descrizione_who(cls, codice: dict, codice_ai: str = "") -> list:
        """
        Stringhe da usare per ricerca testuale WHO: condizione, descrizioni, parti tra parentesi
        (es. italiano + inglese), ordinate dalla più lunga (più specifica).
        """
        chunks = []
        seen = set()

        def maybe_add(t: str):
            t = (t or "").strip()
            if len(t) < 3:
                return
            if codice_ai and cls._normalize_icd_token(t) == cls._normalize_icd_token(
                str(codice_ai)
            ):
                return
            tl = t.lower()
            if tl in seen:
                return
            seen.add(tl)
            chunks.append(t)

        for key in (
            "condizione",
            "descrizione",
            "descrizione_codice",
            "descrizione_who",
        ):
            v = codice.get(key)
            if not isinstance(v, str):
                continue
            v = v.strip()
            if not v:
                continue
            maybe_add(v)
            maybe_add(v.split("(")[0].strip())
            for m in re.finditer(r"\(([^)]+)\)", v):
                maybe_add(m.group(1).strip())

        chunks.sort(key=len, reverse=True)
        return chunks[:5]

    def _search_who_codice_multivariante(
        self, codice_str: str, is_icf: bool, api_key
    ):
        """Prima ricerca WHO che restituisce destinationEntities non vuoti."""
        for q in self._varianti_query_codice_who(codice_str, is_icf):
            try:
                r = (
                    self.search_icf(q, api_key)
                    if is_icf
                    else self.search_icd11(q, api_key)
                )
            except Exception:
                continue
            ents = (r or {}).get("destinationEntities") or []
            if ents:
                return r
        return None

    @classmethod
    def _voce_classificazione_is_icf(cls, codice: dict, codice_str: str) -> bool:
        """
        Nel JSON salvato `tipo` è di solito «attuale»/«pregresso», NON «ICF» vs «ICD-11».
        Serve per scegliere search_icf vs search_icd11 sulla WHO API.

        Se il codice è già in forma MMS/ICD-11 (es. MB44.2) ma la riga ha ancora
        `fonte_codifica` ICF da un suggerimento precedente, va usata la ricerca MMS —
        altrimenti `verifica_codici_con_who_api` interroga l’ICF su «MB44.2» e genera
        log enormi / esiti incoerenti.
        """
        if not isinstance(codice, dict):
            return False
        _tipo = str(codice.get("tipo") or "").strip().upper()
        if _tipo == "ICF":
            return True
        if _tipo == "ICD-11":
            return False
        s = (codice_str or "").strip()
        # Output tipico Gemini/ICF: lettera minuscola + cifra (d450, b710.0, d4551)
        icf_shaped = (
            len(s) >= 2 and s[0].isalpha() and s[0].islower() and s[1].isdigit()
        )
        if icf_shaped:
            return True
        # Codice clinico espanso ma non in forma ICF classica → ICD-11/MMS (non fidarsi di fonte ICF ereditata)
        if s and cls._sembra_codice_clinico_who(s):
            return False
        _fc = str(codice.get("fonte_codifica") or "").strip().lower()
        if _fc in ("funzionamento_o_a", "icf_paziente", "icf_terapista"):
            return True
        if str(codice.get("schema_codifica") or "").strip().upper() == "ICF":
            return True
        return False

    def _who_allinea_primo_risultato_condizione_en(
        self,
        codice: dict,
        codice_ai: str,
        is_icf: bool,
        api_key,
        entities: list,
        *,
        solo_se_nessun_match_equivalente: bool,
    ) -> bool:
        """
        Allinea il codice al primo risultato WHO della ricerca su condizione (inglese).
        L'AI può proporre un MMS errato pur avendo tradotto bene la condizione: la WHO
        restituisce il codice canonico della ricerca testuale.
        """
        if not entities:
            return False
        for entity in entities:
            ec = self._risolvi_codice_who_per_entita(entity, is_icf)
            if ec and self._icd_tokens_equivalent(codice_ai, str(ec)):
                codice["verificato_who"] = True
                codice["descrizione_who"] = re.sub(
                    r"<[^>]+>", "", str(entity.get("title", "") or "")
                )
                codice["link_who"] = (
                    entity.get("browserUrl") or entity.get("id") or entity.get("@id")
                )
                if ec != codice_ai:
                    codice["codice_icd11"] = ec
                codice["who_allineamento"] = "match_WHO_equivalente_ad_AI"
                return True
        if not solo_se_nessun_match_equivalente:
            return False
        entity = entities[0]
        ec = self._risolvi_codice_who_per_entita(entity, is_icf)
        if not ec:
            return False
        prev = (codice_ai or "").strip()
        if prev and not self._icd_tokens_equivalent(prev, str(ec)):
            codice["codice_suggerito_da_ai"] = prev
            codice["warning"] = (
                f"Codice proposto dall'AI ({prev}) allineato al codice WHO {ec} "
                f"(primo risultato ricerca su condizione EN)."
            )
        codice["codice_icd11"] = ec
        codice["verificato_who"] = True
        codice["descrizione_who"] = re.sub(
            r"<[^>]+>", "", str(entity.get("title", "") or "")
        )
        codice["link_who"] = entity.get("browserUrl") or entity.get("id") or entity.get("@id")
        codice["who_allineamento"] = "primo_risultato_WHO_su_condizione_EN"
        return True

    def _who_fallback_ricerca_condizione_en(
        self, codice: dict, codice_ai: str, is_icf: bool, api_key
    ) -> bool:
        """
        Ricerca WHO su testi clinici (condizione, descrizioni, testo tra parentesi)
        + allineamento al primo risultato / match equivalente.
        """
        for label in self._testi_condizione_e_descrizione_who(codice, codice_ai):
            try:
                r = (
                    self.search_icf(label, api_key)
                    if is_icf
                    else self.search_icd11(label, api_key)
                )
            except Exception:
                continue
            ents = (r or {}).get("destinationEntities") or []
            if not ents:
                continue
            if self._who_allinea_primo_risultato_condizione_en(
                codice,
                codice_ai,
                is_icf,
                api_key,
                ents,
                solo_se_nessun_match_equivalente=True,
            ):
                return True
        return False

    def _who_request_headers(self):
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "Accept-Language": "en",
            "API-Version": "v2",
        }

    @staticmethod
    def _quote_code_for_who_codeinfo_path(code: str) -> str:
        return quote(
            str(code).strip(),
            safe="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.",
        )

    def _get_who_entity_json(self, entity_uri: str):
        if not entity_uri or not self.token:
            return None
        uri = entity_uri.strip()
        if not uri.startswith("http"):
            if uri.startswith("/"):
                uri = f"{self.base_url}{uri}"
            else:
                uri = f"{self.base_url}/icd/entity/{uri}"
        try:
            r = requests.get(
                uri,
                headers=self._who_request_headers(),
                timeout=WHO_HTTP_TIMEOUT,
            )
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return None

    def _fetch_linearization_codeinfo(self, linearization_name: str, code: str):
        c = self._quote_code_for_who_codeinfo_path(code)
        url = (
            f"{self.base_url}/icd/release/11/{WHO_ICD_RELEASE_ID}/"
            f"{linearization_name}/codeinfo/{c}"
        )
        try:
            r = requests.get(
                url,
                headers=self._who_request_headers(),
                params={"flexiblemode": "true"},
                timeout=WHO_HTTP_TIMEOUT,
            )
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        return None

    def _search_entity_from_codeinfo(self, info: dict, linearization_name: str):
        _ = linearization_name
        if not isinstance(info, dict):
            return None
        uri = (info.get("stemId") or info.get("@id") or "").strip()
        code = (
            self._unwrap_who_scalar(info.get("simplifiedCode"))
            or self._unwrap_who_scalar(info.get("code"))
            or self._unwrap_who_scalar(info.get("stemCode"))
        )
        code = str(code).strip() if code else ""
        if not uri and not code:
            return None
        ent = {}
        if uri:
            ent["@id"] = uri
            ent["id"] = uri
        if code:
            ent["theCode"] = code
            ent["code"] = code
        if uri:
            detail = self._get_who_entity_json(uri)
            if isinstance(detail, dict):
                if detail.get("browserUrl"):
                    ent["browserUrl"] = detail["browserUrl"]
                tit = detail.get("title")
                if tit is not None:
                    ent["title"] = tit
        return ent if ent else None

    def _linearization_search_params(self, query: str, use_flexisearch: bool) -> dict:
        return {
            "q": query,
            "useFlexisearch": "true" if use_flexisearch else "false",
            "medicalCodingMode": "true",
        }

    def _foundation_search_params(self, query: str, use_flexisearch: bool) -> dict:
        return {
            "q": query,
            "useFlexisearch": "true" if use_flexisearch else "false",
            "releaseId": WHO_ICD_RELEASE_ID,
        }

    def _search_via_codeinfo_variants(self, raw_query: str, linearization_name: str):
        is_icf = linearization_name.lower() == "icf"
        for v in self._varianti_query_codice_who(raw_query, is_icf):
            info = self._fetch_linearization_codeinfo(linearization_name, v)
            if not info:
                continue
            ent = self._search_entity_from_codeinfo(info, linearization_name)
            if ent:
                return {"destinationEntities": [ent]}
        return None

    @classmethod
    def _sembra_codice_icf_stile(cls, s: str) -> bool:
        """ICF tipico: minuscola + cifra (es. d450, b710.1)."""
        t = (s or "").strip()
        if len(t) < 2:
            return False
        return t[0].isalpha() and t[0].islower() and t[1].isdigit()

    @classmethod
    def _sembra_codice_mms_stile(cls, s: str) -> bool:
        """Codice MMS / tabellare ICD-11: esclude solo-stile ICF (evita codeinfo MMS su d450)."""
        t = (s or "").strip()
        if cls._sembra_codice_icf_stile(t):
            return False
        return cls._salta_traduzione_per_codice_o_icf(t) or cls._sembra_codice_clinico_who(t)

    def _ricerca_who_richiede_match_codice(self, qstrip: str) -> bool:
        """True se l'input è quasi certamente un codice: i risultati fuzzy vanno filtrati."""
        return bool(
            self._salta_traduzione_per_codice_o_icf(qstrip)
            or self._sembra_codice_icf_stile(qstrip)
        )

    def _filtra_entita_search_per_codice(
        self, results: dict, qstrip: str, is_icf: bool
    ):
        """
        Se la query è un codice, tieni solo entità il cui MMS/ICF è equivalente al codice richiesto.
        Restituisce None se la lista andrebbe scartata del tutto (nessun match preciso).
        """
        if not results or not isinstance(results, dict):
            return None
        dest = results.get("destinationEntities") or []
        if not dest:
            return None
        if not self._ricerca_who_richiede_match_codice(qstrip):
            return results
        filtered = []
        # Preferisci codice superficiale; deep-resolve solo con budget (no tempesta parent/child)
        self._begin_entity_resolve_budget(WHO_ENTITY_RESOLVE_HTTP_BUDGET)
        try:
            for e in dest[:40]:
                if not isinstance(e, dict):
                    continue
                ec = self._estrai_codice_superficiale_entity(e)
                if not ec:
                    ec = self._risolvi_codice_who_per_entita(e, is_icf) or ""
                if ec and self._icd_tokens_equivalent(qstrip, str(ec)):
                    filtered.append(e)
        finally:
            self._end_entity_resolve_budget()
        if not filtered:
            return None
        out = dict(results)
        out["destinationEntities"] = filtered
        return out

    def search_icd11(self, query, api_key=None, use_flexisearch=True):
        """Cerca ICD-11 con traduzione automatica Gemini.

        Nota: il secondo argomento posizionale è **api_key** (Gemini per traduzione IT→EN).
        """
        if not self.authenticate():
            _who_log(f"❌ WHO API: Autenticazione fallita per ricerca ICD-11")
            return None

        try:
            query = self._normalizza_query_ricerca(query)
            query = self._translate_with_gemini(query, api_key)
            qstrip = (query or "").strip()
            _who_log(f"🔍 WHO API: Ricerca ICD-11 per '{query}'")

            # Codice MMS: risoluzione diretta prima della ricerca testuale (evita match fuzzy tipo ME84 → 8E49)
            if self._sembra_codice_mms_stile(qstrip):
                ci_first = self._search_via_codeinfo_variants(qstrip, "mms")
                if ci_first:
                    _who_log(
                        f"✅ WHO API: MMS da codeinfo (preciso) per '{query}'"
                    )
                    return ci_first

            endpoints_to_try = [
                f"{self.base_url}/icd/release/11/{WHO_ICD_RELEASE_ID}/mms/search",
                f"{self.base_url}/icd/entity/search",
            ]
            headers = self._who_request_headers()
            flex_rounds = (False, True) if use_flexisearch else (False,)

            for use_flex in flex_rounds:
                for endpoint in endpoints_to_try:
                    if "/mms/search" in endpoint:
                        params = self._linearization_search_params(query, use_flex)
                    else:
                        params = self._foundation_search_params(query, use_flex)

                    _who_log(
                        f"🔍 WHO API: Tentativo endpoint: {endpoint} flex={use_flex}"
                    )
                    response = requests.get(
                        endpoint,
                        params=params,
                        headers=headers,
                        timeout=WHO_HTTP_TIMEOUT,
                    )

                    if response.status_code == 200:
                        results = response.json()
                        if (
                            results
                            and isinstance(results, dict)
                            and "destinationEntities" in results
                        ):
                            entities_count = len(results.get("destinationEntities") or [])
                            if entities_count:
                                refined = self._filtra_entita_search_per_codice(
                                    results, qstrip, False
                                )
                                if refined is None:
                                    _who_log(
                                        f"⚠️ WHO API: Scartati {entities_count} risultati "
                                        f"non corrispondenti al codice '{query}'"
                                    )
                                    continue
                                entities_count = len(
                                    refined.get("destinationEntities") or []
                                )
                                _who_log(
                                    f"✅ WHO API: Trovati {entities_count} risultati per '{query}'"
                                )
                                return refined
                            _who_log(
                                f"⚠️ WHO API: Lista vuota destinationEntities per '{query}'"
                            )
                        else:
                            _who_log(
                                f"⚠️ WHO API: Risposta senza destinationEntities per '{query}'"
                            )
                            _who_log(f"   Risposta: {str(results)[:200]}")
                    else:
                        _who_log(
                            f"⚠️ WHO API: Status code {response.status_code} per endpoint {endpoint}"
                        )
                        if response.status_code == 401:
                            _who_log("❌ WHO API: Token non valido o scaduto")
                            self.token = None
                        elif response.status_code == 404:
                            _who_log(f"⚠️ WHO API: Endpoint non trovato: {endpoint}")
                        else:
                            try:
                                error_data = response.json()
                                _who_log(f"❌ WHO API: Errore: {error_data}")
                            except Exception:
                                _who_log(f"❌ WHO API: Risposta: {response.text[:200]}")

            if self._sembra_codice_clinico_who(qstrip) or self._salta_traduzione_per_codice_o_icf(
                qstrip
            ):
                ci = self._search_via_codeinfo_variants(qstrip, "mms")
                if ci:
                    _who_log(f"✅ WHO API: Risolto tramite codeinfo MMS per '{query}'")
                    return ci

            _who_log(f"❌ WHO API: Nessun risultato per '{query}'")
            return None

        except Exception as e:
            _who_log(f"❌ WHO API: Errore durante la ricerca ICD-11: {str(e)}")
            import traceback
            traceback.print_exc()
            return None

    def search_icf(self, query, api_key=None):
        """Cerca ICF con traduzione automatica Gemini"""
        if not self.authenticate():
            _who_log(f"❌ WHO API: Autenticazione fallita (client_id: {bool(self.client_id)}, client_secret: {bool(self.client_secret)})")
            return None

        try:
            query = self._translate_with_gemini(query, api_key)
            qstrip = (query or "").strip()
            _who_log(f"🔍 WHO API: Ricerca ICF per '{query}'")

            if (
                self._salta_traduzione_per_codice_o_icf(qstrip)
                or self._sembra_codice_icf_stile(qstrip)
                or self._sembra_codice_clinico_who(qstrip)
            ):
                ci_first = self._search_via_codeinfo_variants(qstrip, "icf")
                if ci_first:
                    _who_log(
                        f"✅ WHO API: ICF da codeinfo (preciso) per '{query}'"
                    )
                    return ci_first

            endpoints_to_try = [
                f"{self.base_url}/icd/release/11/{WHO_ICD_RELEASE_ID}/icf/search",
                f"{self.base_url}/icd/entity/search",
            ]
            headers = self._who_request_headers()

            for use_flex in (False, True):
                for endpoint in endpoints_to_try:
                    if "/icf/search" in endpoint:
                        params = self._linearization_search_params(query, use_flex)
                    else:
                        params = self._foundation_search_params(query, use_flex)

                    response = requests.get(
                        endpoint,
                        params=params,
                        headers=headers,
                        timeout=WHO_HTTP_TIMEOUT,
                    )

                    if response.status_code == 200:
                        results = response.json()
                        if results and "destinationEntities" in results:
                            n = len(results.get("destinationEntities") or [])
                            if n:
                                refined = self._filtra_entita_search_per_codice(
                                    results, qstrip, True
                                )
                                if refined is None:
                                    _who_log(
                                        f"⚠️ WHO API: Scartati {n} risultati ICF "
                                        f"non corrispondenti al codice '{query}'"
                                    )
                                    continue
                                n2 = len(refined.get("destinationEntities") or [])
                                _who_log(
                                    f"✅ WHO API: Trovati {n2} risultati ICF per '{query}'"
                                )
                                return refined
                            _who_log(
                                f"⚠️ WHO API: Lista vuota destinationEntities per '{query}'"
                            )
                        else:
                            _who_log(
                                f"⚠️ WHO API: Risposta senza destinationEntities per '{query}'"
                            )
                    else:
                        _who_log(
                            f"⚠️ WHO API: Status code {response.status_code} per endpoint {endpoint}"
                        )
                        if response.status_code == 401:
                            _who_log("❌ WHO API: Token non valido o scaduto")
                            self.token = None
                        elif response.status_code == 404:
                            _who_log(f"⚠️ WHO API: Endpoint non trovato: {endpoint}")

            if self._sembra_codice_clinico_who(qstrip) or self._salta_traduzione_per_codice_o_icf(
                qstrip
            ):
                ci = self._search_via_codeinfo_variants(qstrip, "icf")
                if ci:
                    _who_log(f"✅ WHO API: Risolto tramite codeinfo ICF per '{query}'")
                    return ci

            _who_log(f"❌ WHO API: Nessun risultato ICF per '{query}'")
            return None

        except Exception as e:
            _who_log(f"❌ WHO API: Errore durante la ricerca ICF: {str(e)}")
            import traceback
            traceback.print_exc()
            return None
    
    def auto_coding(self, text, linearization="icd", api_key=None, max_results=5):
        """
        Suggerisce codici ICD-11 o ICF basati su testo libero usando l'endpoint auto-coding
        
        Args:
            text: Testo libero da analizzare (es. "dolore lombare", "difficoltà camminare")
            linearization: "icd" per ICD-11 MMS o "icf" per ICF (default: "icd")
            api_key: API key Gemini per traduzione italiana (opzionale)
            max_results: Numero massimo di risultati da restituire (default: 5)
        
        Returns:
            Lista di dizionari con codice, titolo, e match score, oppure None se errore
        """
        if not self.authenticate():
            _who_log(f"❌ WHO API: Autenticazione fallita per auto-coding")
            return None
        
        try:
            # Traduci il testo in inglese se necessario
            text_translated = self._translate_with_gemini(text, api_key)
            _who_log(f"🔍 WHO API: Auto-coding per '{text}' -> '{text_translated}' (linearization: {linearization})")
            
            # Endpoint auto-coding (versione 2.4+)
            endpoint = f"{self.base_url}/icd/release/11/{WHO_ICD_RELEASE_ID}/{linearization}/autocomplete"
            
            params = {
                'q': text_translated,
                'useFlexisearch': 'true',
                'flatResults': 'true'
            }
            
            headers = {
                'Authorization': f'Bearer {self.token}',
                'Accept': 'application/json',
                'Accept-Language': 'en',
                'API-Version': 'v2'
            }
            
            response = requests.get(endpoint, params=params, headers=headers, timeout=30)
            
            if response.status_code == 200:
                results = response.json()
                
                # L'endpoint auto-coding può restituire risultati in diversi formati
                suggestions = []
                
                if isinstance(results, list):
                    # Se è una lista diretta
                    for item in results[:max_results]:
                        if isinstance(item, dict):
                            code = item.get('theCode') or item.get('code') or item.get('@code')
                            title = item.get('title', {}).get('@value', '') if isinstance(item.get('title'), dict) else item.get('title', '')
                            # Estrai match score se disponibile
                            score = item.get('matchScore') or item.get('score') or 1.0
                            
                            if code or title:
                                suggestions.append({
                                    'code': code or '',
                                    'title': title or '',
                                    'score': score,
                                    'uri': item.get('@id') or item.get('id') or ''
                                })
                
                elif isinstance(results, dict):
                    # Se è un dizionario, cerca destinationEntities o altri campi
                    if 'destinationEntities' in results:
                        entities = results['destinationEntities']
                        for entity in entities[:max_results]:
                            code = entity.get('theCode') or entity.get('code') or entity.get('@code')
                            title = entity.get('title', {}).get('@value', '') if isinstance(entity.get('title'), dict) else entity.get('title', '')
                            score = entity.get('matchScore') or entity.get('score') or 1.0
                            
                            if code or title:
                                suggestions.append({
                                    'code': code or '',
                                    'title': title or '',
                                    'score': score,
                                    'uri': entity.get('@id') or entity.get('id') or ''
                                })
                
                if suggestions:
                    _who_log(f"✅ WHO API: Trovati {len(suggestions)} suggerimenti per '{text_translated}'")
                    return suggestions
                else:
                    _who_log(f"⚠️ WHO API: Nessun suggerimento trovato per '{text_translated}'")
                    return []
            
            else:
                _who_log(f"⚠️ WHO API: Status code {response.status_code} per auto-coding endpoint")
                if response.status_code == 401:
                    _who_log("❌ WHO API: Token non valido o scaduto")
                    self.token = None
                elif response.status_code == 404:
                    _who_log(f"⚠️ WHO API: Endpoint auto-coding non trovato: {endpoint}")
                    # Prova con endpoint alternativo
                    return self._fallback_search(text_translated, linearization, api_key, max_results)
                else:
                    try:
                        error_data = response.json()
                        _who_log(f"❌ WHO API: Errore: {error_data}")
                    except:
                        _who_log(f"❌ WHO API: Risposta: {response.text[:200]}")
                return None
                
        except Exception as e:
            _who_log(f"❌ WHO API: Errore durante auto-coding: {str(e)}")
            import traceback
            traceback.print_exc()
            return None
    
    def _fallback_search(self, text, linearization, api_key, max_results):
        """Fallback: usa search normale se auto-coding non è disponibile"""
        _who_log(f"🔄 WHO API: Fallback a ricerca normale per '{text}'")
        if linearization == "icf":
            results = self.search_icf(text, api_key)
        else:
            results = self.search_icd11(text, api_key)
        
        if results and 'destinationEntities' in results:
            suggestions = []
            for entity in results['destinationEntities'][:max_results]:
                code = entity.get('theCode') or entity.get('code')
                title = entity.get('title', {}).get('@value', '') if isinstance(entity.get('title'), dict) else entity.get('title', '')
                if code or title:
                    suggestions.append({
                        'code': code or '',
                        'title': title or '',
                        'score': 1.0,
                        'uri': entity.get('@id') or entity.get('id') or ''
                    })
            return suggestions if suggestions else None
        return None
    
    def get_entity_code(self, entity_uri, depth=0, max_depth=2):
        """Ottiene il codice MMS/ICF da un URI di entità
        
        Args:
            entity_uri: URI dell'entità
            depth: Profondità corrente della ricorsione (per evitare loop infiniti)
            max_depth: Profondità massima consentita
        """
        if not self.authenticate():
            return None
        
        _wlev = _who_entity_resolve_verbose()
        _wl = _who_log if _wlev else (lambda *a, **k: None)

        # Protezione contro ricorsione infinita
        if depth > max_depth:
            _wl(f"⚠️ WHO API: Profondità massima raggiunta ({max_depth}), interrompo ricerca")
            return None

        # Budget HTTP esaurito (filtro risultati / liste grosse)
        if self._entity_resolve_http_left is not None and self._entity_resolve_http_left <= 0:
            _wl("⚠️ WHO API: budget risoluzione entità esaurito, interrompo")
            return None
        
        try:
            _wl(f"🔍 WHO API: get_entity_code chiamato con URI originale: {entity_uri}")
            
            # Normalizza l'URI
            if not entity_uri.startswith('http'):
                if entity_uri.startswith('/'):
                    entity_uri = f"https://id.who.int{entity_uri}"
                else:
                    entity_uri = f"https://id.who.int/icd/entity/{entity_uri}"
            
            _wl(f"🔍 WHO API: URI normalizzato: {entity_uri}")
            
            # Se l'URI contiene già /mms/ o /icf/, usalo direttamente
            if '/mms/' in entity_uri:
                _wl(f"🔍 WHO API: URI contiene già /mms/, uso direttamente")
                mms_uri = entity_uri
            elif '/icf/' in entity_uri:
                _wl(f"🔍 WHO API: URI contiene già /icf/, salto MMS e vado direttamente a ICF")
                mms_uri = None
            else:
                # Prova prima con MMS (ICD-11)
                mms_uri = entity_uri.replace(
                    '/icd/entity/', f'/icd/release/11/{WHO_ICD_RELEASE_ID}/mms/'
                )
                if mms_uri == entity_uri:
                    # Se non contiene /icd/entity/, prova ad aggiungere
                    if '/entity/' in entity_uri:
                        mms_uri = entity_uri.replace(
                            '/entity/', f'/release/11/{WHO_ICD_RELEASE_ID}/mms/'
                        )
                    else:
                        # Estrai l'ID e costruisci l'URI
                        entity_id = entity_uri.split('/')[-1]
                        mms_uri = f"https://id.who.int/icd/release/11/{WHO_ICD_RELEASE_ID}/mms/{entity_id}"
            
            headers = {
                'Authorization': f'Bearer {self.token}',
                'Accept': 'application/json',
                'Accept-Language': 'en',
                'API-Version': 'v2'
            }
            
            # Prova MMS solo se non è None
            if mms_uri:
                if not self._consume_entity_resolve_http():
                    _wl("⚠️ WHO API: budget esaurito prima di GET MMS")
                    return None
                _wl(f"🔍 WHO API: Tentativo recupero codice MMS da: {mms_uri}")
                response = requests.get(mms_uri, headers=headers, timeout=10)
            
                _wl(f"📊 WHO API: Status code MMS: {response.status_code}")
                
                if response.status_code == 200:
                    try:
                        entity_data = response.json()
                        _wl(f"📋 WHO API: Chiavi disponibili nella risposta MMS: {list(entity_data.keys())[:10]}")
                        
                        # Debug: mostra il valore del campo 'code' se presente
                        if 'code' in entity_data:
                            code_value = entity_data.get('code')
                            _wl(f"🔍 WHO API: Campo 'code' trovato: '{code_value}' (tipo: {type(code_value).__name__})")
                        
                        # Cerca il codice in vari campi possibili (unwrap oggetti WHO)
                        code = self._unwrap_who_scalar(entity_data.get('code'))
                        if not code:
                            code = self._unwrap_who_scalar(entity_data.get('theCode'))
                        if not code:
                            code = self._unwrap_who_scalar(entity_data.get('@code'))
                        if not code:
                            code = self._unwrap_who_scalar(entity_data.get('codeValue'))
                        
                        # Se ancora non c'è codice, prova a estrarre da browserUrl
                        if not code and 'browserUrl' in entity_data:
                            browser_url = entity_data.get('browserUrl', '')
                            extracted = self._codice_da_browser_url_who(browser_url)
                            if extracted:
                                code = extracted
                        
                        # Se ancora non c'è, prova a recuperare dal primo child (se disponibile)
                        if not code and 'child' in entity_data:
                            children = entity_data.get('child', [])
                            if isinstance(children, list) and children:
                                # Prova a recuperare il codice dal primo child
                                first_child_uri = children[0]
                                if isinstance(first_child_uri, str):
                                    _wl(f"🔍 WHO API: Tentativo recupero codice dal primo child: {first_child_uri}")
                                    child_code = self.get_entity_code(first_child_uri, depth=depth+1, max_depth=max_depth)
                                    if child_code:
                                        code = child_code
                        
                        # Se ancora non c'è, prova a recuperare dal parent (se disponibile)
                        if not code and 'parent' in entity_data:
                            parents = entity_data.get('parent', [])
                            if isinstance(parents, list) and parents:
                                # Prova a recuperare il codice dal parent
                                parent_uri = parents[0]
                                if isinstance(parent_uri, str):
                                    _wl(f"🔍 WHO API: Tentativo recupero codice dal parent: {parent_uri}")
                                    parent_code = self.get_entity_code(parent_uri, depth=depth+1, max_depth=max_depth)
                                    if parent_code:
                                        code = parent_code
                        
                        # Mai usare il segmento numerico dell'URI come codice MMS
                        if not code and '@id' in entity_data:
                            entity_id = entity_data.get('@id', '').split('/')[-1].replace('!', '')
                            if entity_id and self._sembra_codice_clinico_who(entity_id):
                                code = entity_id
                        
                        _wl(f"🔍 WHO API: Codice estratto: '{code}' (tipo: {type(code).__name__ if code else 'None'})")
                        
                        if code:
                            code_str = str(code).strip()
                            if code_str and self._sembra_codice_clinico_who(code_str):
                                _wl(f"✅ WHO API: Codice MMS trovato: {code_str}")
                                return code_str
                        
                        _wl(f"⚠️ WHO API: Nessun codice nei campi standard MMS")
                        _wl(f"   Risposta completa (primi 500 caratteri): {str(entity_data)[:500]}")
                    except Exception as e:
                        _wl(f"⚠️ WHO API: Errore parsing JSON MMS: {str(e)}")
                        _wl(f"   Risposta raw (primi 500 caratteri): {response.text[:500]}")
                else:
                    _wl(f"⚠️ WHO API: Status code MMS non 200: {response.status_code}")
                    if response.status_code == 404:
                        _wl(f"   Endpoint MMS non trovato")
                    elif response.status_code == 401:
                        _wl(f"   Token non valido, forzo nuova autenticazione")
                        self.token = None
                    else:
                        try:
                            error_data = response.json()
                            _wl(f"   Errore: {error_data}")
                        except:
                            _wl(f"   Risposta: {response.text[:200]}")
            
            # Prova con ICF
            if '/icf/' in entity_uri:
                # Se l'URI contiene già /icf/, usalo direttamente
                icf_uri = entity_uri
                _wl(f"🔍 WHO API: URI contiene già /icf/, uso direttamente: {icf_uri}")
            else:
                icf_uri = entity_uri.replace(
                    '/icd/entity/', f'/icd/release/11/{WHO_ICD_RELEASE_ID}/icf/'
                )
                if icf_uri == entity_uri:
                    if '/entity/' in entity_uri:
                        icf_uri = entity_uri.replace(
                            '/entity/', f'/release/11/{WHO_ICD_RELEASE_ID}/icf/'
                        )
                    else:
                        entity_id = entity_uri.split('/')[-1]
                        icf_uri = f"https://id.who.int/icd/release/11/{WHO_ICD_RELEASE_ID}/icf/{entity_id}"
            
            _wl(f"🔍 WHO API: Tentativo recupero codice ICF da: {icf_uri}")
            if not self._consume_entity_resolve_http():
                _wl("⚠️ WHO API: budget esaurito prima di GET ICF")
                return None
            response = requests.get(icf_uri, headers=headers, timeout=10)
            
            _wl(f"📊 WHO API: Status code ICF: {response.status_code}")
            
            if response.status_code == 200:
                try:
                    entity_data = response.json()
                    _wl(f"📋 WHO API: Chiavi disponibili nella risposta ICF: {list(entity_data.keys())[:10]}")
                    
                    # Debug: mostra il valore del campo 'code' se presente
                    if 'code' in entity_data:
                        code_value = entity_data.get('code')
                        _wl(f"🔍 WHO API: Campo 'code' trovato: '{code_value}' (tipo: {type(code_value).__name__})")
                    
                    # Cerca il codice in vari campi possibili (unwrap)
                    code = self._unwrap_who_scalar(entity_data.get('code'))
                    if not code:
                        code = self._unwrap_who_scalar(entity_data.get('theCode'))
                    if not code:
                        code = self._unwrap_who_scalar(entity_data.get('@code'))
                    if not code:
                        code = self._unwrap_who_scalar(entity_data.get('codeValue'))
                    
                    if not code and 'browserUrl' in entity_data:
                        extracted = self._codice_da_browser_url_who(entity_data.get('browserUrl', ''))
                        if extracted:
                            code = extracted
                    
                    # Se ancora non c'è, prova a recuperare dal primo child (se disponibile)
                    if not code and 'child' in entity_data:
                        children = entity_data.get('child', [])
                        if isinstance(children, list) and children:
                            first_child_uri = children[0]
                            if isinstance(first_child_uri, str):
                                _wl(f"🔍 WHO API: Tentativo recupero codice dal primo child ICF: {first_child_uri}")
                                child_code = self.get_entity_code(first_child_uri, depth=depth+1, max_depth=max_depth)
                                if child_code:
                                    code = child_code
                    
                    # Se ancora non c'è, prova a recuperare dal parent (se disponibile)
                    if not code and 'parent' in entity_data:
                        parents = entity_data.get('parent', [])
                        if isinstance(parents, list) and parents:
                            parent_uri = parents[0]
                            if isinstance(parent_uri, str):
                                _wl(f"🔍 WHO API: Tentativo recupero codice dal parent ICF: {parent_uri}")
                                parent_code = self.get_entity_code(parent_uri, depth=depth+1, max_depth=max_depth)
                                if parent_code:
                                    code = parent_code
                    
                    _wl(f"🔍 WHO API: Codice estratto: '{code}' (tipo: {type(code).__name__ if code else 'None'})")
                    
                    if code:
                        code_str = str(code).strip()
                        if code_str and self._sembra_codice_clinico_who(code_str):
                            _wl(f"✅ WHO API: Codice ICF trovato: {code_str}")
                            return code_str
                    else:
                        _wl(f"⚠️ WHO API: Nessun codice nei campi standard ICF")
                        _wl(f"   Risposta completa (primi 500 caratteri): {str(entity_data)[:500]}")
                except Exception as e:
                    _wl(f"⚠️ WHO API: Errore parsing JSON ICF: {str(e)}")
                    _wl(f"   Risposta raw (primi 500 caratteri): {response.text[:500]}")
            else:
                _wl(f"⚠️ WHO API: Status code ICF non 200: {response.status_code}")
                if response.status_code == 404:
                    _wl(f"   Endpoint ICF non trovato")
                elif response.status_code == 401:
                    _wl(f"   Token non valido, forzo nuova autenticazione")
                    self.token = None
                else:
                    try:
                        error_data = response.json()
                        _wl(f"   Errore: {error_data}")
                    except:
                        _wl(f"   Risposta: {response.text[:200]}")
            
            # Se MMS e ICF hanno fallito, prova a recuperare l'entità base direttamente
            # Questo può funzionare per entità che non sono in linearizzazioni specifiche
            if '/icd/entity/' in entity_uri:
                if not self._consume_entity_resolve_http():
                    _wl("⚠️ WHO API: budget esaurito prima di GET entità base")
                    return None
                _wl(f"🔍 WHO API: Tentativo recupero entità base da: {entity_uri}")
                response = requests.get(entity_uri, headers=headers, timeout=10)
                
                _wl(f"📊 WHO API: Status code entità base: {response.status_code}")
                
                if response.status_code == 200:
                    try:
                        entity_data = response.json()
                        _wl(f"📋 WHO API: Chiavi disponibili nella risposta entità base: {list(entity_data.keys())[:10]}")
                        
                        code = self._unwrap_who_scalar(entity_data.get('code'))
                        if not code:
                            code = self._unwrap_who_scalar(entity_data.get('theCode'))
                        if not code:
                            code = self._unwrap_who_scalar(entity_data.get('@code'))
                        
                        if not code and 'browserUrl' in entity_data:
                            extracted = self._codice_da_browser_url_who(entity_data.get('browserUrl', ''))
                            if extracted:
                                code = extracted
                        
                        # Se ancora non c'è, prova a recuperare dal primo child (se disponibile)
                        if not code and 'child' in entity_data:
                            children = entity_data.get('child', [])
                            if isinstance(children, list) and children:
                                first_child_uri = children[0]
                                if isinstance(first_child_uri, str):
                                    _wl(f"🔍 WHO API: Tentativo recupero codice dal primo child entità base: {first_child_uri}")
                                    child_code = self.get_entity_code(first_child_uri, depth=depth+1, max_depth=max_depth)
                                    if child_code:
                                        code = child_code
                        
                        # Se ancora non c'è, prova a recuperare dal parent (se disponibile)
                        if not code and 'parent' in entity_data:
                            parents = entity_data.get('parent', [])
                            if isinstance(parents, list) and parents:
                                parent_uri = parents[0]
                                if isinstance(parent_uri, str):
                                    _wl(f"🔍 WHO API: Tentativo recupero codice dal parent entità base: {parent_uri}")
                                    parent_code = self.get_entity_code(parent_uri, depth=depth+1, max_depth=max_depth)
                                    if parent_code:
                                        code = parent_code
                        
                        # Se non c'è codice diretto, prova a cercare in linearizzazioni disponibili
                        if not code and 'linearizationUri' in entity_data:
                            linearization_uris = entity_data.get('linearizationUri', [])
                            if isinstance(linearization_uris, list) and linearization_uris:
                                # Prova la prima linearizzazione disponibile
                                lin_uri = linearization_uris[0]
                                _wl(f"🔍 WHO API: Trovata linearizzazione disponibile: {lin_uri}")
                                if not self._consume_entity_resolve_http():
                                    _wl("⚠️ WHO API: budget esaurito prima di GET linearizzazione")
                                    return None
                                lin_response = requests.get(lin_uri, headers=headers, timeout=10)
                                if lin_response.status_code == 200:
                                    lin_data = lin_response.json()
                                    code = self._unwrap_who_scalar(lin_data.get('code'))
                                    if not code:
                                        code = self._unwrap_who_scalar(lin_data.get('theCode'))
                                    if code and self._sembra_codice_clinico_who(code):
                                        _wl(f"✅ WHO API: Codice trovato tramite linearizzazione: {code}")
                                        return code.strip()
                        
                        if code and self._sembra_codice_clinico_who(str(code)):
                            code_str = str(code).strip()
                            _wl(f"✅ WHO API: Codice trovato nell'entità base: {code_str}")
                            return code_str
                    except Exception as e:
                        _wl(f"⚠️ WHO API: Errore parsing JSON entità base: {str(e)}")
                        _wl(f"   Risposta raw (primi 500 caratteri): {response.text[:500]}")
                else:
                    _wl(f"⚠️ WHO API: Status code entità base non 200: {response.status_code}")
            
            # Prova a estrarre da altri campi della risposta originale
            _wl(f"⚠️ WHO API: Codice non trovato nei campi standard")
            return None
                    
        except Exception as e:
            _who_log(f"❌ WHO API: Errore durante recupero codice: {str(e)}")
            import traceback
            traceback.print_exc()
            return None

    def verifica_codici_con_who_api(self, codici_icd, api_key=None):
        """Verifica i codici ICD/ICF suggeriti da Gemini con WHO API"""
        try:
            if not self.authenticate():
                for c in codici_icd or []:
                    if isinstance(c, dict):
                        c["warning"] = (
                            "WHO: credenziali mancanti o autenticazione fallita "
                            "(nessuna verifica eseguita)"
                        )
                return codici_icd
            
            codici_verificati = 0
            codici_non_trovati = 0
            codici_con_nd = 0
            
            for idx, codice in enumerate(codici_icd):
                # 🆕 VALIDAZIONE: Assicura che codice sia un dizionario
                if not isinstance(codice, dict):
                    continue

                # Già risolto su tabella MMS locale (PDF → CSV): salta chiamate WHO
                if codice.get("salta_verifica_who"):
                    continue

                # 🆕 VALIDAZIONE: Assicura che problema_n esista (può essere None)
                if 'problema_n' not in codice:
                    codice['problema_n'] = None
                
                _raw_code = codice.get('codice_icd11')
                if _raw_code is None or (isinstance(_raw_code, str) and not _raw_code.strip()):
                    _raw_code = codice.get('codice')
                codice_str = str(_raw_code).strip() if _raw_code not in (None, '') else ''
                condizione = codice.get('condizione', '') or ''
                is_icf = self._voce_classificazione_is_icf(codice, codice_str)
                
                if not codice_str or codice_str in ['N/A', 'N/D', 'n/a', 'n/d']:
                    codici_con_nd += 1
                    
                    if condizione:
                        try:
                            nd_ok = False
                            for term in self._testi_condizione_e_descrizione_who(codice, ""):
                                if is_icf:
                                    risultati = self.search_icf(term, api_key)
                                else:
                                    risultati = self.search_icd11(term, api_key)
                                if not risultati or "destinationEntities" not in risultati:
                                    continue
                                entities = risultati["destinationEntities"]
                                if not entities:
                                    continue
                                entity = entities[0]
                                entity_code = self._risolvi_codice_who_per_entita(entity, is_icf)
                                if entity_code:
                                    codice["codice_icd11"] = entity_code
                                    codice["verificato_who"] = True
                                    tit = entity.get("title", "") or ""
                                    tit = (
                                        tit.get("@value", "")
                                        if isinstance(tit, dict)
                                        else str(tit)
                                    )
                                    codice["descrizione_who"] = re.sub(r"<[^>]+>", "", tit)
                                    codice["link_who"] = (
                                        entity.get("browserUrl")
                                        or entity.get("id")
                                        or entity.get("@id")
                                    )
                                    codici_verificati += 1
                                    nd_ok = True
                                    break
                            if nd_ok:
                                continue
                        except Exception:
                            pass
                    
                    codice['verificato_who'] = False
                    codice['warning'] = '⚠️ Codice non disponibile e ricerca fallita'
                    codici_non_trovati += 1
                    continue
                
                try:
                    risultati = self._search_who_codice_multivariante(
                        codice_str, is_icf, api_key
                    )
                    
                    if risultati and 'destinationEntities' in risultati:
                        entities = risultati['destinationEntities']
                        
                        trovato = False
                        for entity in entities:
                            entity_code = self._risolvi_codice_who_per_entita(entity, is_icf)
                            if not entity_code:
                                continue
                            
                            if self._icd_tokens_equivalent(codice_str, str(entity_code)):
                                trovato = True
                                codice['verificato_who'] = True
                                codice['descrizione_who'] = re.sub(r'<[^>]+>', '', str(entity.get('title', '') or ''))
                                codice['link_who'] = entity.get('browserUrl') or entity.get('id') or entity.get('@id')
                                if entity_code and entity_code != codice_str:
                                    codice['codice_icd11'] = entity_code
                                codici_verificati += 1
                                break
                        
                        if not trovato:
                            if self._who_fallback_ricerca_condizione_en(
                                codice, codice_str, is_icf, api_key
                            ):
                                trovato = True
                                codici_verificati += 1
                        
                        if not trovato:
                            codice['verificato_who'] = False
                            codice['warning'] = f'⚠️ Codice {codice_str} non trovato su WHO'
                            codici_non_trovati += 1
                    
                    else:
                        if self._who_fallback_ricerca_condizione_en(
                            codice, codice_str, is_icf, api_key
                        ):
                            codici_verificati += 1
                        else:
                            codice['verificato_who'] = False
                            codice['warning'] = f'⚠️ Codice {codice_str} non trovato su WHO'
                            codici_non_trovati += 1
                
                except Exception:
                    codice['verificato_who'] = 'errore'
                    codice['warning'] = f'⚠️ Errore verifica codice'
            
            return codici_icd
        
        except Exception as e:
            return codici_icd