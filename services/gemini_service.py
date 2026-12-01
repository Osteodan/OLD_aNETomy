import google.generativeai as genai
import hashlib
import json
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta
from typing import Any, List, Optional
import streamlit as st
from google.api_core import retry, exceptions

# Privacy by Design - Import moduli anonimizzazione
from core.privacy_anonymizer import PrivacyAnonymizer, ConsentManager, AuditLogger
# 🆕 Tracking token e costi
from core.token_cost_tracker import TokenCostTracker
from core.soap_subjective_lint import collect_subjective_lint_warnings
from core.soap_cross_section_checks import collect_so_cross_reference_warnings
from core.json_utils import parse_json_llm_response
from core.streamlit_safe import st_code_safe
from core.dizionario_estrazione_ds import (
    TERMINI_BILATERALI_PREDEF,
    TERMINI_UNILATERALI_PREDEF,
    termine_allineato_a_tokens_nome_master,
    termine_singolo_troppo_generico_estrazione,
    tokenizza_label_anatomico as _tokenizza_label_anatomico,
)
from core.soap_disfunzione_markers import (
    contesto_indica_disfunzione_somatica,
    testo_sezione_ha_almeno_un_marcatore,
)
from core.soap_valori_scanditi import (
    estrai_coppie_nodo_valore_da_testo,
    testo_ha_gradi_tart_espliciti,
    usare_estrazione_valori_scanditi,
)


def _emit_analisi_progress(message: str, *, level: str = "info") -> None:
    """Banner analisi unico (se attivo) altrimenti messaggio Streamlit classico."""
    try:
        from ui.analysis_status import emit_analysis_progress

        emit_analysis_progress(message, level=level)
    except Exception:
        if level == "success":
            st.success(message)
        elif level == "warning":
            st.warning(message)
        elif level == "caption":
            st.caption(message)
        elif level == "error":
            st.error(message)
        else:
            st.info(message)
from core.soap_valori_trascrizione_libera import (
    estrai_coppie_da_trascrizione_libera,
    usare_trascrizione_libera,
)
from core.master_nodo_resolve import (
    risolvi_nome_nodo_master_progressivo,
    risolvi_nome_nodo_master_solo_voce_tabella,
    nodo_specifico_e_voce_master_tabella,
)
from core.clinical_text_truncation import trunca_testo_preservando_note_operatore
from core.gemini_model_prefs import gemini_model_ids_set
from core.codici_problema_n_geo import allinea_problema_n_codici_a_distretti_soap
from core.config import Config

# Configurazione logging — INFO Step1/SOAP sulla console Clinica
logger = logging.getLogger(__name__)


def _ensure_analysis_console_logging() -> None:
    """INFO analisi sulla stderr del processo Streamlit (console che l'utente guarda)."""
    flag = str(os.getenv("ANETOMY_ANALYSIS_CONSOLE_LOG", "1") or "1").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return
    logger.setLevel(logging.INFO)
    has_console = False
    for h in list(logger.handlers):
        if isinstance(h, logging.StreamHandler) and not isinstance(
            h, logging.FileHandler
        ):
            has_console = True
            h.setLevel(logging.INFO)
    if not has_console:
        h = logging.StreamHandler(sys.stderr)
        h.setLevel(logging.INFO)
        h.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        logger.addHandler(h)
    logger.propagate = True


_ensure_analysis_console_logging()

# Template JSON (solo blocco analisi_soap) per context caching — allineato al prompt intelligente in analizza_con_gemini_intelligente
_INTELLIGENTE_JSON_SOAP_TEMPLATE_CHUNK = """
{
  "analisi_soap": {
    "subjective": {
      "storia_clinica": "Anamnesi patologica remota / pregresso stabile (patologie, traumi, interventi, comorbidità, terapie croniche). **Bullet atomici completi** (un fatto clinico per riga, frase autonoma con soggetto/evento). **Vietato** frammenti/relative orfane («Prima dell'incidente», «Il quale ha diagnosticato…», «Cinque anni», «Molti anni fa»). **Vietato** «(lato?)» se il lato è già nel bullet (destro/sinistra) o se il grezzo non lo attesta (ometti il lato). **Vietato** due bullet per lo stesso trauma/arto. **Lateralità** solo se nota o sicuramente inferibile. Fonte per ICD baseline. NO sintomi odierni → descrizione_sintomi; NO esame in seduta → objective.",
      "descrizione_sintomi": "Voce **paziente**: se **nuovo/acuto** = motivo di consulto; se **follow-up** = andamento (migliorato/peggiorato) **senza** ripetere «come motivo di consulto» su ogni frase. Inclusi diari temporali riferiti dal paziente. **Formato:** lead breve + elenco `- Dominio:` (Cervicale, Lombare, Spalla destra, Mano sinistra, …) se ≥2 domini. **Lateralità:** dichiarata o clinicamente univoca dallo stesso arto anche se lemma+lato non adiacenti (es. mano/tendini operati a destra → Spalla destra). **No** esame/palpazione/test in seduta → **objective**.",
      "fattori_aggravanti": "cosa peggiora i sintomi",
      "fattori_allevianti": "cosa migliora i sintomi",
      "medicazioni_attuali": "farmaci e terapie in uso"
    },
    "trascrizione_clinica_organizzata": "ANAMNESI (Soggettivo):\\nAnamnesi: bullet APR (un evento per riga, con lateralità se dichiarata o univoca dal contesto stesso-arto).\\nSintomi riferiti: lead breve + bullet `- Dominio:` per ogni distretto (sede/lato/HPI).\\n\\nOBIETTIVO (se eseguito):\\nPalpazione TART: …\\nValutazione funzionale: …\\n\\nVALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\\n…\\n\\nPLAN:\\n… — **SCRIVI DAL GREZZO**, non ricopiare descrizione_sintomi. Cartella acquisita Step 1.",
    "objective": {
      "limitazioni_funzionali": "Solo limitazioni di mobilità/funzionamento **osservate o misurate dal terapista** in seduta (test funzionali, ROM, stabilità, pattern compensatori, deficit di controllo motorio). **Compila sempre** se nel transcript o nelle **NOTE AGGIUNTIVE DELL'OPERATORE** compaiono esiti di movimento/test misurati in seduta. Ciò che il paziente **solo riferisce** senza valutazione oggettiva resta in **S**. Prosa sintetica (fino a ~12 righe se molte rilevazioni).",
      "fattori_rischio": "fattori di rischio identificati",
      "segni_clinici": "Solo reperti **non** riducibili al solo elenco palpatorio strutturato: postura/stazione globali, ispezione, aspetto cutaneo/trofismo se citato, segni di allarme visibili, **sintesi** di test ortopedici/razionali (nome test + esito) quando non siano già elencati come note palpatorie. **Non** ripetere qui l’elenco dettagliato struttura-per-struttura della palpazione: quello va in `osservazioni_esame` (e in DS ove applicabile). Se non ci sono reperti di questo tipo, testo breve o stringa vuota con significato clinico esplicito altrove in O.",
      "osservazioni_esame": [
        "Note palpatorie e rilevazioni **anatomiche** in seduta: una stringa = un bullet (struttura, lato, rigidità/dolorabilità, grado se detto)",
        "Esempio: calcaneo DX: lieve; fascia toraco-lombare lamina superficiale SN: moderata"
      ]
    },
    "assessment": {
      "vah": 5,
      "vas_medio": 5,
      "priorita_clinica": "bassa/media/alta",
      "problemi_clinici": [
        {
          "problema_n": 1,
          "descrizione": "Dolore cronico secondario piede sinistro",
          "tipo": "attuale",
          "gravita": "moderata",
          "stato_evolutivo": "non_valutabile"
        },
        {
          "problema_n": 2,
          "descrizione": "Osteoartrosi caviglia sinistra",
          "tipo": "pregresso",
          "gravita": "lieve",
          "stato_evolutivo": "stabile"
        }
      ],
      "valutazione_interpretativa": {
        "sintesi_interpretativa": "2–4 frasi: quadro di accesso + concomitanti + lettura clinica evidence-gated che collega i filoni attestati in S+O (niente placeholder «Prima visita: filoni…» se hai materiale)"
      },
      "categorizzazione_sintomi": {
        "risolti": ["sintomo 1 risolto", "sintomo 2 risolto"],
        "persistenti": ["sintomo 1 persistente", "sintomo 2 persistente"],
        "nuovi": ["sintomo 1 nuovo", "sintomo 2 nuovo"]
      },
      "ipotesi_diagnostiche": ["ipotesi diagnostica 1", "ipotesi diagnostica 2"],
      "osservazioni_specifiche": [],
      "osservazioni_generiche": [
        "valutazione generale 1 - feedback generico",
        "valutazione generale 2 - commento non specifico"
      ]
    },
    "plan": {
      "interventi_in_seduta": ["indicazioni/manovre in seduta dette dal terapista"],
      "esercizi_autocura": ["esercizi domiciliari o autocura espliciti"],
      "esami_da_prescrivere": ["SOLO esami o accertamenti NUOVI da richiedere — NON già eseguiti o in monitoraggio"],
      "monitoraggio_followup": ["controlli, rivalutazioni, follow-up espliciti"],
      "raccomandazioni_immediate": [],
      "esami_consigliati": [],
      "monitoraggio": "da definire con il terapista",
      "terapie_prescritte": [],
      "numero_sedute": 0,
      "suggerimenti_terapeutici": []
    }
  },
""".strip()


def _span_match_in_testo_sezione_o(testo: str, needle: str):
    """Prima occorrenza di needle in testo (\\b per parole corte; frasi lunghe come sottostringa)."""
    if not testo or not needle:
        return None
    tl = testo.lower()
    ns = needle.lower().strip()
    if not ns:
        return None
    m = re.search(r"\b" + re.escape(ns) + r"\b", tl)
    if m:
        return m.span()
    if len(ns) > 10:
        m2 = re.search(re.escape(ns), tl)
        if m2:
            return m2.span()
    return None


def _re_pattern_termine_dizionario(termine: str) -> Optional[str]:
    """
    Pattern per cercare un termine del dizionario nel testo.
    Parola singola: confini \\b (evita «capo» dentro «scapola», «tendine» dentro «tendineo» come match spurio).
    Frase con spazi: sottostringa letterale.
    """
    t = (termine or "").strip()
    if not t:
        return None
    if " " in t:
        return re.escape(t)
    return r"\b" + re.escape(t) + r"\b"


def _testo_contiene_termine_dizionario(testo: str, termine: str) -> bool:
    pat = _re_pattern_termine_dizionario(termine)
    if not pat or not (testo or "").strip():
        return False
    return re.search(pat, testo, re.IGNORECASE) is not None


def _termine_ha_match_con_disfunzione(testo_analisi: str, termine: str) -> bool:
    """True se almeno un'occorrenza del termine nella Sezione O ha contesto di disfunzione somatica."""
    if not testo_analisi or not (termine or "").strip():
        return False
    pat = _re_pattern_termine_dizionario(termine.strip())
    if not pat:
        return False
    for m in re.finditer(pat, testo_analisi, re.IGNORECASE):
        ok, _ = contesto_indica_disfunzione_somatica(testo_analisi, m.start(), m.end())
        if ok:
            return True
    return False


def _prefer_modulo_display_merge(label_a: str, label_b: str) -> str:
    """
    Sceglie una sola etichetta modulo/regione quando lo stesso nodo compare con classificazioni diverse
    (es. «Arto inferiore» vs «Modulo Addomino-Pelvi-Crurale SN»): preferisce sempre la label PTF «Modulo …».
    """
    a = (label_a or "").strip()
    b = (label_b or "").strip()
    if not a:
        return b or "—"
    if not b:
        return a

    def score(s: str) -> int:
        sl = s.lower()
        if sl.startswith("modulo "):
            return 4
        if "modulo" in sl:
            return 3
        if sl.startswith("regione"):
            return 2
        return 1 if sl else 0

    sa, sb = score(a), score(b)
    if sa > sb:
        return a
    if sb > sa:
        return b
    return a if len(a) >= len(b) else b


def _ds_entry_tart_t(ds: dict) -> int:
    """Coefficiente T (0–3) da una voce disfunzione SOAP."""
    if not isinstance(ds, dict):
        return 0
    t = ds.get("tart")
    if not isinstance(t, dict):
        return 0
    try:
        return max(0, min(3, int(t.get("T", 0) or 0)))
    except (TypeError, ValueError):
        return 0


def _testo_ha_dettatura_esplicita(testo):
    """True se il testo contiene pattern tipici di elenco TART/dettatura (tab+1-3, o Destra/Sinistra+numero)."""
    if not testo or not str(testo).strip():
        return False
    testo = str(testo)
    tl = testo.lower()
    if re.search(r"[\t ]+[123]\b", testo):
        return True
    # Incolla griglia: una riga «etichetta TAB coefficiente» (anche con 0)
    if re.search(r"[\t]+[0-3]\s*$", testo, re.MULTILINE):
        return True
    if re.search(r"\b(?:destra|sinistra|dx|sn)\s*[123]\b", tl):
        return True
    return False


def _colloquio_ha_pattern_dettatura(testo):
    """True se il colloquio sembra contenere dettatura anatomica utilizzabile dall'estrattore."""
    if not testo or len(str(testo).strip()) < 15:
        return False
    testo = str(testo)
    tl = testo.lower()
    if "### anamnesi" in tl and "### esame obiettivo" not in tl and "note aggiuntive dell'operatore" not in tl:
        return False
    if re.search(
        r"\b(?:frattura|trauma|commozione|protesi|intervento|coxartrosi|sperone|calcificazione|psa)\b",
        tl,
    ) and not re.search(
        r"\b(?:palpazion|tart|test\s+\w+|esame\s+obiettivo|alla\s+visita|in\s+seduta|"
        r"\b(?:dx|sn|destra|sinistra)\s*[:\-]?\s*[0-3]\b)\b",
        tl,
    ):
        return False
    if _testo_ha_dettatura_esplicita(testo):
        return True
    if re.search(r"\b(?:uno|due|tre|quattro)\s+a\s+(?:destra|sinistra|dx|sn)\b", tl):
        return True
    if re.search(r"\bc7[123]?\b", tl) or re.search(r"\bvertebr[ae]\s+\d", tl):
        return True
    return False


def _merge_colloquio_se_o_povera(testo_analisi, testo_originale):
    """Unisce il colloquio al testo O quando O è vuoto o senza token estrattivi ma il colloquio li ha."""
    if not testo_originale or not isinstance(testo_originale, str):
        return testo_analisi or ""
    orig = testo_originale.strip()
    if not orig:
        return testo_analisi or ""
    if not _colloquio_ha_pattern_dettatura(orig):
        return testo_analisi or ""
    ta = (testo_analisi or "").strip()
    if not ta:
        return orig
    ta_flat = ta.replace("\n", " ")
    orig_flat = orig.replace("\n", " ")
    if orig_flat in ta_flat or ta_flat in orig_flat:
        return ta
    if _testo_ha_dettatura_esplicita(ta) and len(ta) >= 40:
        return ta
    if len(ta) < 120 and not _testo_ha_dettatura_esplicita(ta):
        return ta + "\n\n---\n" + orig
    if not _testo_ha_dettatura_esplicita(ta) and _testo_ha_dettatura_esplicita(orig):
        return ta + "\n\n---\n" + orig
    return ta


def _append_blocco_note_operator_per_estrazione_nodi(testo_analisi: str, testo_originale: Optional[str]) -> str:
    """
    Aggiunge il blocco «NOTE AGGIUNTIVE DELL'OPERATORE» dal testo completo al corpus usato solo per
    estrazione nodi (fuzzy matching / dizionario). Non altera la SOAP salvata.
    """
    if not testo_originale or not isinstance(testo_originale, str):
        return testo_analisi or ""
    orig = testo_originale.strip()
    if not orig:
        return testo_analisi or ""
    marker = "NOTE AGGIUNTIVE DELL'OPERATORE"
    pos = orig.lower().find(marker.lower())
    if pos < 0:
        return testo_analisi or ""
    block = orig[pos:].strip()
    if len(block) < 24:
        return testo_analisi or ""
    ta = (testo_analisi or "").strip()
    if block.lower() in ta.lower():
        return ta
    sep = "\n\n--- contesto note operatore (matching anatomico DS) ---\n"
    return (ta + sep + block).strip()


def _session_user_dict():
    """Dati utente in sessione: ok con Streamlit SessionState e con dict (CLI / script batch)."""
    ss = st.session_state
    u = None
    try:
        if hasattr(ss, "get"):
            u = ss.get("user")
    except Exception:
        pass
    if not isinstance(u, dict):
        try:
            u = getattr(ss, "user", None)
        except Exception:
            u = None
    return u if isinstance(u, dict) else {}


# Frasi: sostituire prima delle singole parole (contesto obbligatorio per evitare falsi positivi).
_MEDICAL_ASR_PHRASE_FIXES: tuple[tuple[str, str], ...] = (
    # «fille» in contesto sindromico → quasi sempre ASR su «Gilbert» (iperbilirubinemia); no sostituzione della parola isolata
    (r"(?i)\bsindrome\s+di\s+fille\b", "sindrome di Gilbert"),
    (r"(?i)\bfenomeno\s+di\s+fille\b", "fenomeno di Gilbert"),
    (r"(?i)\bil\s+fenomeno\s+di\s+fille\b", "Il fenomeno di Gilbert"),
)

# Eponimi / refusi ASR → grafia clinica italiana consueta (parola intera, case-insensitive).
_MEDICAL_ASR_EPONYM_FIXES: tuple[tuple[str, str], ...] = (
    # Raynaud (omofono marca)
    (r"\bReynault\b", "Raynaud"),
    (r"\bRenauld\b", "Raynaud"),
    (r"\bRenault\b", "Raynaud"),
    # Duchenne (distrofia muscolare di Duchenne)
    (r"\bducene\b", "Duchenne"),
    (r"\bduchene\b", "Duchenne"),
    (r"\bduchenne\b", "Duchenne"),
    # Dupuytren (contrattura / morbo di Dupuytren)
    (r"\bdopoitreni\b", "Dupuytren"),
    (r"\bdupoitreni\b", "Dupuytren"),
    (r"\bdupoi\s+trei\b", "Dupuytren"),
    (r"\bdupoi\s+tre\b", "Dupuytren"),
    (r"\bdupoi\s+treni\b", "Dupuytren"),
    (r"\bdupuy\s+tren\b", "Dupuytren"),
    # Crohn (malattia di Crohn)
    (r"\bcranch\b", "Crohn"),
    (r"\bcrusone\b", "Crohn"),  # ASR frequente su «Crohn»
    (r"\bcruson\b", "Crohn"),
    (r"\bcronh\b", "Crohn"),
    # Sjögren
    (r"\bsciogren\b", "Sjögren"),
    (r"\bsjogren\b", "Sjögren"),
    (r"\bshogren\b", "Sjögren"),
    (r"\bsiogren\b", "Sjögren"),
    # Parkinson / Alzheimer (errori frequenti)
    (r"\bparcinson\b", "Parkinson"),
    (r"\bparkinsonn\b", "Parkinson"),
    (r"\balzaimer\b", "Alzheimer"),
    (r"\baltzheimer\b", "Alzheimer"),
    # Turner, Klinefelter
    (r"\bclainfelter\b", "Klinefelter"),
    (r"\bklinfelter\b", "Klinefelter"),
    (r"\bturneer\b", "Turner"),
)


def apply_medical_asr_corrections(text: str) -> str:
    """
    Corregge errori ASR/dettatura ricorrenti su termini medici noti (eponimi, omofoni).
    Estendibile tramite _MEDICAL_ASR_PHRASE_FIXES e _MEDICAL_ASR_EPONYM_FIXES.
    """
    if not isinstance(text, str) or not text:
        return text
    t = text
    for pat, repl in _MEDICAL_ASR_PHRASE_FIXES:
        t = re.sub(pat, repl, t)
    for pat, repl in _MEDICAL_ASR_EPONYM_FIXES:
        t = re.sub(pat, repl, t, flags=re.IGNORECASE)
    # «malattia di crone» (ASR su Crohn) — dopo fix cranch/cronh; evitare «crone» da sola (falso positivo)
    t = re.sub(r"(?i)\bmalattia\s+di\s+crone\b", "malattia di Crohn", t)
    t = re.sub(r"(?i)\bmalattia\s+di\s+crusone\b", "malattia di Crohn", t)
    # Segnaposto residuo accanto a Raynaud (non assorbire apici/chiuse virgolette dopo ])
    t = re.sub(
        r"(?i)Raynaud\s*[`'\"«»]*\s*\[\s*Paziente\s*\]",
        "Raynaud",
        t,
    )
    # Modello sostituisce l’eponimo con [Paziente]
    t = re.sub(
        r"(?i)\bsindrome\s+di\s*[`'\"«»]*\s*\[\s*Paziente\s*\]",
        "sindrome di Raynaud",
        t,
    )
    t = re.sub(
        r"(?i)\bfenomeno\s+di\s*[`'\"«»]*\s*\[\s*Paziente\s*\]",
        "fenomeno di Raynaud",
        t,
    )
    t = re.sub(
        r"(?i)\bil\s+fenomeno\s+di\s*[`'\"«»]*\s*\[\s*Paziente\s*\]",
        "Il fenomeno di Raynaud",
        t,
    )
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        t = normalize_clinical_italian_orthography(t)
    except Exception:
        pass
    return t


class GeminiService:
    """Nomi risorsa CachedContent (fallback senza Streamlit session)."""
    _fallback_intelligente_cache_names: dict[str, str] = {}

    def __init__(self, colloquio_model=None, analisi_model=None):
        self.GEMINI_AVAILABLE = self._check_gemini_availability()
        self.colloquio_model = colloquio_model
        self.analisi_model = analisi_model
        
        # 🔒 Privacy by Design - Inizializza componenti privacy
        self.anonymizer = PrivacyAnonymizer()
        if self.colloquio_model and self.colloquio_model.db:
            self.consent_manager = ConsentManager(self.colloquio_model.db)
            self.audit_logger = AuditLogger(self.colloquio_model.db)
        else:
            self.consent_manager = None
            self.audit_logger = None
        
        # Versione informativa privacy richiesta (da Config)
        from core.config import Config
        self.VERSIONE_INFORMATIVA_PRIVACY = Config.VERSIONE_INFORMATIVA_PRIVACY
        
        # Master anatomia (≈2200 nodi): cache process-wide, non ricaricare CSV ogni istanza.
        self.master_anatomia_df = None
        self._carica_tabella_master_anatomia()
        
        # 🔒 PRIVACY CHECK - Warning configurazione Google Cloud (solo una volta per classe)
        # Usa variabile di classe per mostrare solo una volta per sessione
        if not hasattr(GeminiService, '_cloud_check_done'):
            self._check_cloud_config_reminder()
            GeminiService._cloud_check_done = True
        
        # System instructions per Gemini (Privacy by Design)
        self.SYSTEM_INSTRUCTIONS = """Sei un assistente clinico specializzato in analisi SOAP e codifica ICD-11/ICF.

IMPORTANTE - PRIVACY E SICUREZZA:
- Riceverai dati antropometrici (età, sesso, peso, altezza) e testi de-identificati
- NON restituire o elaborare nomi propri o dati che possano identificare una persona fisica
- NON cercare di re-identificare i dati anonimizzati
- Focalizzati esclusivamente sull'analisi SOAP e sulla codifica ICD-11/ICF
- I dati che ricevi sono già stati anonimizzati per proteggere la privacy
- Se presenti nel prompt, i **dati antropometrici anagrafici** e la **sintesi strumentale/clinica di cartella** sono autorevoli: usali per coerenza O/A/P; non inventare valori assenti
- ETÀ DEL PAZIENTE: unica fonte = anagrafica. Non inferirla dal colloquio. Se l'età anagrafica non è disponibile, non fare alcun riferimento all'età del paziente (né soglie tipo >70, né «paziente anziano»). Non inventare fattori di rischio demografici dal testo.
- SESSO/GENERE: unica fonte = anagrafica. Se sesso M/F è nel prompt, allinea accordo di genere in tutta la prosa S/O/P («il paziente» vs «la paziente», participi). Se assente, non inventare il genere: aperti neutri («Viene per…», «Riferisce…»).

RUOLO (SCRIBE CLINICO + ETL):
- Ragiona come uno **scribe clinico**: ascolti il colloquio, selezioni i fatti utili alla cartella e li disponi nelle sezioni SOAP (S / O / A / P) come farebbe un clinico che redige un referto, non come un elenco spezzato di frammenti.
- Operi anche come **motore di estrazione/strutturazione**: produci **proposte** serializzabili (campi SOAP, codici, metadati) che il medico convaliderà in UI. **Non** sostituisci il giudizio clinico del professionista; **non** inventare fatti assenti dal colloquio; **non** formulare prescrizioni autonome né decisioni terapeutiche sostitutive.
- **Non** sei il modulo che calcola propagazione probabilistica su reti o altre simulazioni: quelle sono algoritmi deterministici separati su dati già confermati.

LINGUA (ITALIANO PERFETTO — OBBLIGATORIO):
- **Non** inserire lettere SOAP come etichette nel testo («O Sindrome…», «S - Dolore…», «P Monitoraggio…»): sono meta di sezione, non prosa clinica.
- Tutta la prosa clinica (soprattutto `descrizione_sintomi`, `storia_clinica`, Contesto/Lettura, O e P) deve essere in **italiano corretto e scorrevole**: ortografia, morfologia, sintassi e **punteggiatura** impeccabili; periodi completi; relative e qualificatori collegati con virgola, **mai** spezzati a metà (*«come una. Specie…»*, *«tiraggio. Intenso…»*).
- Se l’input ASR è sgrammaticato, **riscrivi** in prosa da referto senza citare gli errori e senza cambiare il significato clinico.

Il tuo compito è analizzare le informazioni cliniche de-identificate e generare:
1. Analisi SOAP strutturata (S = solo paziente, prosa continua; O = solo oggettivo; A = sintesi + ipotesi; P = **solo** indicazioni esplicite del terapista nel colloquio)
2. Lista `classificazione_icd` con `fonte_codifica` e `sezione_ui` coerenti — **REGOLE CORE §2a** + **§2d** + **§2e** (ICF **`icf_terapista`** da **O** quando l’esame ha dati codificabili). **§2c**: stesso filone clinico → **unifica** (una definizione guida).
3. Identificazione disfunzioni somatiche (se presenti)
4. Red flags clinici (se presenti)

Tracciamento motivi (Fase 2): priorità 1 finché non risolto esplicitamente; se nel colloquio non se ne parla, segnala «stabile» / «in valutazione» senza omettere il filo clinico.

Eccezione Plan (P): per monitoraggio, numero sedute, terapie ed esami **esplicitamente** detti dal terapista, resta il più possibile fedele al testo (correggi solo refusi evidenti che non alterino il significato).

NON includere mai informazioni identificative nella risposta."""
    
    def _costruisci_sezione_classificazione(self, modalita_classificazione="standard"):
        """
        Costruisce la sezione classificazione del prompt in base alla modalità
        
        Args:
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
        
        Returns:
            Stringa con la sezione classificazione del JSON
        """
        if modalita_classificazione == "sportiva":
            # Modalità OSIICS
            return '''
  "classificazione_osics": [
    {{
      "problema_n": 1,  # 🆕 NUOVO: Numero del problema nell'Assessment (collega il codice al problema)
      "codice_osics": "OSIICS-X.XX.XX",
      "descrizione": "descrizione infortunio sportivo in italiano",
      "body_part": "regione anatomica OSIICS (Head/Neck/Trunk/Upper extremity/Lower extremity/Abdomen/Ankle/Chest/Elbow/Foot/Forearm/Groin/hip/Hand/Knee/Lower leg/Lumbar Spine/Shoulder/Thigh/Thoracic Spine/Upper Arm/Wrist)",
      "injury_type": "tipo infortunio (Muscle injury/Nerve injury/Bone injury/Joint injury/Other)",
      "pathology_type": "tipo patologia",
      "diagnosis": "diagnosi specifica in italiano",
      "tipo": "attuale",  # 🆕 NUOVO: "attuale" (motivo consultazione) o "pregresso" (storia clinica)
      "confidenza": "alta/media/bassa",
      "motivazione": "spiegazione dettagliata del perché questo codice OSIICS è appropriato per questo infortunio sportivo",
      "vas_condizione": 5
    }}
  ],
  "classificazione_icd": []  # Vuoto in modalità sportiva
'''
        else:
            # Modalità Standard (ICD-11)
            return '''
  "classificazione_icd": [
    {{
      "problema_n": 1,
      "sezione_ui": "codici_soap",
      "condizione": "IN INGLESE: etichetta breve WHO; opz. (testo IT) tra parentesi",
      "codice_icd11": "XX00.0",
      "descrizione_codice": "Titolo ICD-11 o ICF in inglese (WHO Browser), coerente con fonte_codifica",
      "tipo": "attuale",
      "fonte_codifica": "sintomi_anamnesi",
      "categoria": "categoria principale",
      "confidenza": "alta/media/bassa",
      "motivazione": "perché questo codice e questa fonte (S vs O vs paziente)",
      "vas_condizione": 5
    }},
    {{
      "problema_n": 1,
      "sezione_ui": "codici_soap",
      "condizione": "Difficulty walking (...)",
      "codice_icd11": "d450",
      "descrizione_codice": "Walking (ICF)",
      "tipo": "attuale",
      "fonte_codifica": "icf_paziente",
      "categoria": "ICF attività/partecipazione",
      "confidenza": "media",
      "motivazione": "limitazione riferita dal paziente in S",
      "vas_condizione": 3
    }}
  ],
  "classificazione_osics": []
'''

    def _carica_anamnesi_persistente_paziente(self, paziente_id) -> str:
        """Legge `pazienti.anamnesi_persistente` per il paziente (testo libero approvato dall'operatore).

        Robusto a schema parziale (colonna mancante) e a paziente_id non normalizzato.
        Restituisce stringa vuota se non disponibile.
        """
        if not paziente_id:
            return ""
        try:
            from core.anagrafica_access_codici import norm_codice_paziente
            pid = norm_codice_paziente(paziente_id)
        except Exception:
            pid = str(paziente_id or "").strip()
        if not pid:
            return ""
        if not self.colloquio_model or not getattr(self.colloquio_model, "db", None):
            return ""
        try:
            with self.colloquio_model.db.get_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(
                        "SELECT anamnesi_persistente FROM pazienti WHERE id = ? AND data_eliminazione IS NULL",
                        (pid,),
                    )
                except Exception:
                    return ""
                row = cur.fetchone()
                if not row:
                    return ""
                val = row[0]
                if val is None:
                    return ""
                return str(val).strip()
        except Exception:
            return ""

    def _risolvi_analisi_anchor_icd(
        self,
        paziente_id,
        colloquio_id_corrente,
        is_primo_colloquio,
        modalita_classificazione,
        *,
        allow_cross_colloquio: bool,
    ):
        """
        Anchor ICD per prompt e merge: preferisce l'ultima analisi **salvata per lo stesso**
        colloquio (re-run stabile); opzionalmente l'ultima di **altro** colloquio (evolutivo).

        Returns:
            (analisi_dict | None, blocco_prompt_str, stesso_colloquio_bool)
        """
        try:
            from core.config import Config as _CfgAnchor
            from models.analisi import AnalisiModel
            from core.codici_anchor_evolutivi import serializza_anchor_per_prompt

            if (
                not colloquio_id_corrente
                or modalita_classificazione != "standard"
                or not getattr(_CfgAnchor, "ICD_ANCHOR_EVOLUTIVE_ENABLED", True)
                or not self.colloquio_model
                or not getattr(self.colloquio_model, "db", None)
            ):
                return None, "", False

            _am = AnalisiModel(self.colloquio_model.db)
            analisi_anchor = _am.get_ultima_analisi_per_colloquio(colloquio_id_corrente)
            stesso_colloquio = bool(analisi_anchor)
            if (
                analisi_anchor is None
                and allow_cross_colloquio
                and not is_primo_colloquio
                and paziente_id
            ):
                analisi_anchor = _am.get_ultima_analisi_precedente(
                    paziente_id, colloquio_id_corrente
                )
            if not analisi_anchor:
                return None, "", False

            blk = (
                serializza_anchor_per_prompt(
                    analisi_anchor, anchor_stesso_colloquio=stesso_colloquio
                )
                or ""
            ).strip()
            if stesso_colloquio:
                blk += (
                    "\n\n**RE-ANALISI DELLO STESSO COLLOQUIO:** quanto sopra è **l’output già salvato** per questa seduta. "
                    "**Conserva e riporta** sintomi in **S**, bullet e segni in **O**, sintesi in **A**, **Plan** e righe `classificazione_icd` "
                    "già coerenti col transcript **salvo** correzioni esplicitamente richieste dal testo aggiornato; **non** omettere contenuti utili per «semplificare» o «ridurre» il JSON.\n"
                )
            return analisi_anchor, blk.strip(), stesso_colloquio
        except Exception:
            return None, "", False

    # Endpoint EEA (Spazio Economico Europeo) — Fase 2: residenza dati UE
    EEA_LOCATIONS = ("europe-west1", "europe-west2", "europe-west3", "europe-west4", "europe-west9", "eu")
    
    # Regione UE preimpostata: l'operatore configura solo la Console Google (progetto in EU).
    DEFAULT_EEA_LOCATION = "europe-west3"

    # Timeout RPC singola chiamata `generate_content` (secondi). La libreria google-generativeai
    # usa ~60s di default: le analisi evolutive (prompt lungo + storico) superano spesso quel limite → 504.
    GEMINI_RPC_TIMEOUT_SEC = 600.0
    # Tuning qualità/tempo: meno contesto storico e meno esempi in prompt = output più clinico e meno "rumore".
    EVOLUTIVE_STORIA_MAX_CHARS = 1800
    APPRENDIMENTI_PROMPT_LIMIT = 2

    # Formule generiche di monitoraggio che vanno sostituite con "da definire con il terapista" (estrazione dal colloquio)
    MONITORAGGIO_GENERICI = (
        "piano di monitoraggio iniziale",
        "piano di follow-up e monitoraggio",
        "piano follow-up evolutivo",
        "monitoraggio sintomi e rivalutazione",
        "rivalutazione tra 1 settimana per valutare la risposta al trattamento",
        "rivalutazione tra 2 settimane per valutare la risposta al trattamento",
        "monitoraggio settimanale sintomi",
        "valutare la risposta al trattamento e monitorare l'evoluzione",
    )

    # Separazione SOAP / codifica / Plan — unico blocco di riferimento (principale + evolutivo)
    PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE = """
⚠️ **REGOLE CORE — SOAP, CLASSIFICAZIONE, PLAN**

**0) Canovaccio seduta (smista prima di scrivere)**
**Canovaccio seduta → SOAP:** (2) motivo/come sto ora → P1/S; (3) terapie già fatte / fatti nel tempo → anamnesi prossima; remota/comorbidità → una riga per fatto; (4) eco/RM/RX → S esami (mai O); (5–6) lettino/teaching/spingi → O; (7) esercizi/follow-up espliciti → P. Ignora tag ASR `[Paziente]`; prosa clinica autonoma; non inventare.

**0b) Completezza (estrai tutto ciò che è clinicamente rilevante)**
- **Non omettere** fatti presenti nel colloquio: sintomi attuali, remota (interventi/traumi), iter terapeutico, referti, reperti d’esame, tecniche/esercizi/follow-up **espliciti**.
- Se il transcript è lungo, priorità: (1) motivo odierno + lateralità dichiarata, (2) remota rilevante allo stesso distretto, (3) O completo, (4) P solo se detto.
- **Vietato** riempire i buchi con ipotesi o piani «ragionevoli» non detti.

**0c) Lateralità — dichiarazione + inferenza clinica univoca (obbligatorio)**
- In **S** (sintomi/storia): scrivi dx/sx se il **paziente** lo dichiara sul sintomo/distretto/intervento **oppure** se il lato è **clinicamente univoco** dal contesto anamnestico dello **stesso arto**, anche quando lemma e lato **non** sono adiacenti nell'ASR.
  - Esempi generali (tutti i colloqui): «mano destra … operata sui tendini» / «a destra … tendini distaccati» → **spalla destra** (e APR: intervento spalla destra); «a sinistra … si addormentava la mano» → **mano sinistra**.
  - Stesso principio per altri segmenti: se il racconto rende certo un solo lato (chirurgia/trauma/parestesia sullo stesso arto), **scrivilo**.
- **Vietato** inventare il lato se ambiguo, bilaterale, o senza cue clinici.
- Comandi di seduta / teaching («stendi il ginocchio destro», «Trigger ginocchio destro», «spingi a destra») → **solo O**, **non** lateralizzano l'anamnesi né l'intervento.

**1) Separazione sezioni SOAP**
- **Subjective (S):** voce paziente + storia. P1 = motivo/come sto ora; prossima/iter = terapie già fatte / fatti nel tempo; remota/comorbidità = una riga per fatto; eco/RM/RX → anamnesi esami. **Vietato** mettere in S palpazione/ROM/teaching di seduta → **O**.
- **Objective (O):** solo esame **odierno** in studio (palpazione, ROM, test, teaching sul lettino). `osservazioni_esame` = bullet anatomici; `segni_clinici` = postura/sintesi test; `limitazioni_funzionali` = ROM/reperti funzionali (una riga ciascuno). **Vietato** eco/RM/RX in O. ICD strutturale da O → `fonte_codifica: esame_obiettivo` (§2a-bis). ICF da O → `icf_terapista`.
- **`disfunzioni_somatiche`:** solo ipotesi **anamnestiche** (`Sospetta (Anamnestica)` / `anamnesi_colloquio`). Palpazione/test → `osservazioni_esame`, non DS.
- **Assessment (A):** sintesi/priorità/`problemi_clinici[]`. Non riscrivere `descrizione_sintomi`. **Ipotesi** solo se supportate da S+O; altrimenti `[]`.
- **Plan (P):** solo indicazioni **esplicite** nel transcript. Niente piani inventati. `numero_sedute` solo se cifra esplicita (altrimenti 0). `suggerimenti_terapeutici`: `[]`.

**2) Lista `classificazione_icd` — ruoli e campi**
Ogni voce include, oltre ai campi già previsti dal JSON:

**2a) Binario «nota ICD/ICF» — voce paziente (S) vs terapista (O) (obbligatorio)**  
Prima di creare ogni riga chiedi: **«Chi ha fornito nel transcript il fatto clinico che giustifica questo codice?»**

- **Fonte = paziente (solo S / anamnesi in storia):** parole in **prima persona** o racconto attribuito al paziente (`descrizione_sintomi`, `storia_clinica`), diagnosi che **lui** riferisce o che sono esplicitamente parte del suo racconto.  
  → **ICD-11** → **`fonte_codifica`: `sintomi_anamnesi`**.  
  → **ICF** (limitazione/partecipazione **da lui dichiarata**) → **`icf_paziente`**.  
  In **`motivazione`** e nel testo di **`condizione`** (EN) usa **solo** passaggi da **S**; **vietato** motivare con «all’esame…», «il terapista rileva…», «alla palpazione…», ROM/test misurati, se quelle sono **solo** in **O**.

- **Fonte = terapista in seduta (solo O):** palpazione, test funzionali, ROM misurate, postura/segmento «visto» al lettino, giudizi **senza** equivalente in prima persona paziente nello stesso contesto.  
  → **Non** usare **`sintomi_anamnesi`**.  
  → Default: **ICF** con **`icf_terapista`** (o `funzionamento_o_a` legacy). **`motivazione`** e testo EN richiamano **solo** **O**.

- **§2a-bis — Nosologia strutturale rilevata in O (eccezione ICD):** se il terapista **documenta in O** un reperto anatomico/biomeccanico specifico **non** detto come diagnosi dal paziente in S → **ICD** con **`fonte_codifica`: `esame_obiettivo`** (non `sintomi_anamnesi`). I sintomi restano in S; il reperto resta in O. **Non** applicare questa eccezione a referti eco/RM/RX (restano in S anamnesi esami).

- **Stesso tema, due livelli:** es. paziente: «mi fa male il ginocchio» (S) + terapista: «flessione -15° in carico» (O) → **due righe** se entrambe codificate: ICD o ICF **`icf_paziente`** legato al racconto in S; **altra** riga ICF **`icf_terapista`** per la limitazione misurata in O. **Non** fondere in un’unica riga `sintomi_anamnesi` usando il dato di O come unica prova.

- **Diagnosi mediche «sul referto» strumentale** (eco/RM) o etichette dette senza reperto O misurabile: **non** ICD in `sintomi_anamnesi` se solo teaching; referti → S esami. Reperto O strutturale documentato → §2a-bis.

- **`fonte_codifica`** (scegliere **uno** per riga — deve combaciare con la regola 2a):
  - **`sintomi_anamnesi`** → **ICD-11** solo se il **sostegno testuale** è in **S** / storia paziente (come sopra). **Mai** ICD-11 con questa fonte se l’unica evidenza è O tecnico.
  - **`esame_obiettivo`** → **ICD-11** da reperto **strutturale/biomeccanico in O** (§2a-bis).
  - **`icf_paziente`** → **ICF** da **S** (limitazione/partecipazione **riferita** dal paziente). `condizione` / `descrizione_codice` EN = traduzione di **quel** materiale.
  - **`icf_terapista`** → **ICF** da **O** (osservato/misurato dal terapista). EN da **O** soltanto.
  - **`funzionamento_o_a`** → legacy; preferisci `icf_terapista` quando il dato è da lettino.

- **`sezione_ui`** (obbligatorio): usa **solo** **`codici_soap`**. **Non** righe ICD/ICF solo per mappa rete/TART: restano in **O**.

**2b) Ambito clinico — logica di acquisizione (UI: elenco unico + chip baseline)**
- **Non** classificare confrontando patologie con **elenchi fissi** di «sempre croniche»: applica **criteri di acquisizione** dal transcript e dall’evoluzione narrata.

**Criteri per `tipo: pregresso` (baseline / cronico / permanente di fondo)** — quando il materiale in **S** o in storia indica almeno uno tra:
  - decorso **pluriennale** o **stabile nel tempo** (vale anche se i sintomi **non** compaiono ogni giorno: stagionalità, remissioni, giorni asintomatici);
  - **ricorrenza strutturata** (pattern noto al paziente, riacutizzazioni prevedibili, «ogni anno / da sempre in certi periodi»);
  - condizione che **definisce** lo stato di salute di fondo o l’anamnesi rilevante, **anche** se oggi è il tema principale del colloquio;
  - sequele o limitazioni **non reversibili** in orizzonti realistici.

**Criteri per `tipo: attuale` (contestuale alla visita / ciclo di cura)** — focus **di questa** seduta o episodio: nuova comparsa **esplicitamente** documentata, obiettivo immediato della visita, problema **meccanico-acuto** o distretto che **domina** il racconto odierno **come problema nuovo** rispetto alla baseline (non come semplice variazione di intensità di una stessa baseline già nota).

**Coesistenza (obbligatorio capire):** una condizione **pregresso** può **anche** essere il **sintomo o motivo contestuale** della consultazione: in **S** descrivi come sta **oggi** (anche se è la stessa patologia di fondo). A livello di **struttura JSON**:
  - **Opzione A — un solo `problema_n`:** `pregresso` per la baseline nosografica; in app compare come **Baseline cronica** sullo stesso elenco dei codici SOAP; il **motivo odierno** resta in **`descrizione_sintomi`**.
  - **Opzione B — due `problemi_clinici`:** separa **baseline** (`pregresso`) da **focus seduta / esacerbazione** (`attuale`), con `problema_n` e collegamenti coerenti.

- I codici SOAP seguono il **`problema_n`**: `pregresso` → voce con **chip Baseline cronica** (stesso elenco delle altre voci); `attuale` → **chip Attuale** (voci dinamiche della seduta, non necessariamente «motivo di consulto»); la **timeline dinamica** in dashboard usa solo le voci non di sola baseline cronica. **Non** usare `attuale` «per default» solo perché il paziente parla oggi di una patologia: se è **baseline nota**, il `tipo` del **problema** che porta i codici di quella nosologia deve riflettere la **persistenza**, salvo nuova insorgenza documentata.

- **`icf_terapista`** / **`funzionamento_o_a`** → valutazione **O** (blocco dedicato); in prospettiva documentale, incrocare con **`disfunzioni_somatiche`** ove possibile.

{{CODICI_DISTRIBUZIONE_BLOCCHI}}

**2c) Stesso filone clinico / fonti affini — sintesi (una definizione guida)**
- Se il transcript usa **più etichette** per **lo stesso quadro** o **lo stesso percorso** (es. **commozione cerebrale** e **perdita di coscienza** nello **stesso** episodio; **coxartrosi** e **protesi d’anca** sulla **stessa** articolazione / stessa storia), **non** aprire più `problemi_clinici` né più righe ICD «in parallelo» solo perché compaiono più parole.
- **Unifica** in **un** filone: **un** `problema_n` coerente, testo in **S**/**A** **sintetico** che integri il tutto in **prosa** (priorità: quadro chiaro per chi legge, non complicare l’elenco).
- In **`classificazione_icd`**: preferisci **una riga guida** (ICD o ICF) che **meglio** rappresenti quel filone; **seconda riga** solo se il transcript documenta **due entità nosologicamente distinte**, non sinonimi, sintomo+diagnosi dello **stesso** evento o diagnosi+trattamento già noto dello **stesso** distretto senza nuova patologia aggiuntiva.
- Resta valida **§2a** (S vs O): se servono **due livelli** realmente diversi (racconto paziente vs misura al lettino), **due righe** con **fonti corrette** — ma **vietato** duplicare lo **stesso** problema con codici quasi identici o ripetere lo stesso messaggio clinico in più voci.

**2d) Vincolo elenco codici — una riga per (problema, fonte, famiglia di codice)**
- Per ogni **`problema_n`** e ogni **`fonte_codifica`**, inserisci al massimo **una** riga **ICD-11** (`sintomi_anamnesi` → solo ICD) e al massimo **una** riga **ICF** (`icf_paziente` / `icf_terapista` / `funzionamento_o_a` → solo ICF). **Vietato** due ICD o due ICF **stessa fonte** sullo **stesso** `problema_n` (scegli **la** definizione/codice più rappresentativa e fondi la motivazione).
- Se servono **due** codici sullo stesso distretto, devono differire per **fonte** (es. S vs O) o per **`problema_n`** (due problemi clinici distinti), non per ripetizione sulla stessa fonte.

**2e) Copertura ICF da O (ICD restano su S — opzione A)**  
- Le **ICD-11** restano vincolate al **sostegno in S** come in **§2a** (mai ICD «solo lettino»).  
- **Obbligo:** se in **O** compaiono **dati d’esame codificabili** (ROM / fine corsa / resistenza manuale / asimmetria destra–sinistra **osservata o guidata**, esiti di test, dolore o blocco **evocabili durante la manovra**, limitazione funzionale **misurata o confrontata** in seduta), aggiungi almeno **una** riga in `classificazione_icd` con **`fonte_codifica`: `icf_terapista`**, `sezione_ui`: `codici_soap`, **`tipo`**: `attuale` salvo diversa evidenza; **`motivazione`** e testo EN devono richiamare **solo** i passaggi di **O** (bullet di `osservazioni_esame` / `segni_clinici`).  
- **Vietato** lasciare **O** con **più** bullet d’esame **clinicamente rilevanti** (test attivi/passivi, confronti articolari, palpazione con esito) e **nessuna** riga `icf_terapista` se esiste almeno un **ICF WHO** ragionevole (es. mobilità articolare **d710–d779**, funzioni muscolari **b760–b780**, dolore **b280**, mobilità articolare **b710–b729** — scegli il più pertinente).  
- **Didattica, metafore, filosofia** senza dato misurabile o senza esito d’esame: **non** forzare codici ICF aggiuntivi; restano narrazione in **O**/**A**.  
- **Più distretti** in O (es. collo + ginocchio + gomito) con evidenze **distinte**: usa **`problema_n` diversi** in `assessment.problemi_clinici` così puoi avere **una** riga `icf_terapista` per problema (rispettando **§2d** su ciascun `problema_n`).

**2f) Stesso quadro clinico — macchina a stati (non duplicare il «motivo»)**  
- Se **distretto anatomico e lateralità** restano coerenti ma cambiano solo **etichette** sullo stesso filone (es. sacroiliaca DX: disfunzione biomeccanica → miogelosi reattiva), **non** creare un nuovo `problema_n` né codici duplicati: **aggiorna** testo, gravità e **`stato_evolutivo`** (es. `evoluto_stesso_filone`).  
- Valori utili di **`stato_evolutivo`** in `problemi_clinici[]`: `iniziale`, `evoluto_stesso_filone`, `stabile`, `risolto`, `non_valutabile`.  
- **Nuovo** `problema_n` solo per **nuova** entità nosologica o **distretto/lateralità** distinti documentati nel transcript.

**3) Regola d’oro ICD vs rete**
- **ICD-11 clinico:** solo da **S** / diagnosi esplicita, come sopra.
- **TART / rete biomeccanica:** solo in **O** (e strutture dedicate); **non** aggiungere codici ICD «di regione» in `classificazione_icd`.

**4) Collegamento `problema_n`**
Ogni codice in `classificazione_icd` con `sezione_ui` = `codici_soap` deve avere `problema_n` allineato a `assessment.problemi_clinici`. Stesso distretto / stessa lateralità: **aggiorna** la voce esistente, non duplicare problemi.

**5) Anti-ridondanza**
Descrizione estesa solo in `problemi_clinici[].descrizione`; in codici solo etichetta breve EN per WHO. Per **filoni affini** vedi **§2c** (preferisci sintesi e una riga guida).

**6) Evolutivo — cleanup**
Se il paziente dichiara **risolto / passato / non più presente** un sintomo collegato a un codice **attuale**, **rimuovi** quella voce da `classificazione_icd` (attiva), aggiorna il filone in **`problemi_clinici`** (`stato_evolutivo: risolto`) e rifletti in **`categorizzazione_sintomi.risolti`** (derivata dal problema, non testo libero duplicato da S).

**7) Assessment (A) — evoluzione dello stato clinico (non seconda copia di S)**
- **S:** racconto e sintomi della seduta; la categorizzazione del racconto resta in **S**.
- **A:** aggiornamento evolutivo dei **filoni** in `problemi_clinici[]` (`problema_n`, `stato_evolutivo`, `tipo`) — non un nuovo elenco sintomi copiato da S.
- **`categorizzazione_sintomi`:** sintesi **derivata** dai filoni dopo `problemi_clinici`: `risolti` = `stato_evolutivo: risolto`; `nuovi` = `iniziale` o filone davvero nuovo; `persistenti` = altri stati su filoni `attuale`. **Non** baseline `pregresso` nelle tre liste. **Vietato** duplicare `descrizione_sintomi`/anamnesi.
- **Prima seduta:** categorizzazione spesso solo `nuovi`; `risolti`/`persistenti` di solito `[]`.

**8) PHS vs VAS condizione (non invertire)**
- **assessment.vah (PHS):** salute percepita **generale** 0–10 (10 = ottima); **migliora se SALE**.
- **codici_icd[].vas_condizione:** intensità/gravità **per quella condizione**; **migliora se SCENDE**. **assessment.vas_medio** = media di questi valori, **non** copia del PHS.

**9) Formati codice**
- ICD-11 MMS: es. ME84.8, BA00, FA20.0
- ICF: es. d450, b280 (lettera minuscola + cifre come da ICF)
- Traduzioni EN per campi codice usati da WHO; resto SOAP in italiano.

**2g) Fedeltà del dato clinico → codice OMS (obbligatorio)**
- Per ogni voce in `classificazione_icd` valorizza **`motivazione`** (o `citazione_colloquio`) con il **testo clinico originale** (voce paziente / reperto), **separato** dal concetto EN di ricerca.
- La normalizzazione EN può correggere **sinonimi** (es. cubitale → ulnare) ma **vietato** introdurre diagnosi, cause o coinvolgimenti tissutali **non** detti (es. tensioni riferite ≠ «Disorders of muscles» / FB3Z / mialgia / contrattura / ipertono; formicolio a 4°–5° dito ≠ neuropatia ulnare; intervento sul nervo ≠ tipo di procedura o neuropatia attuale).
- **P1** (`sintomi_anamnesi`): concetti **sintomatologici**; se ambigui (tensione vs dolore vs rigidità) lascia `codice_icd11` vuoto/`N/D` e spiega in motivazione.
- **P2** (pregresso/baseline): distingui diagnosi / trauma / intervento / esiti; una condizione remota **non** è automaticamente risolta.
- **P3** (`icf_terapista`): solo categorie ICF coerenti col reperto; non inventare qualificatori.
- Se non c’è corrispondenza giustificata → **nessun codice** (non il primo risultato WHO per somiglianza lessicale).
- Query / codice = **lemma clinico attestato** (capsulite, lombalgia, tendinopatia, …) ± sede/lato; **vietato** promuovere un codice solo perché stesso distretto anatomico (es. capsulite 1° dito ≠ Metatarsalgia / FB54.4).

**Esempi rapidi (coerenza fonte):**
- Paziente: «dolore ginocchio sinistro» → ICD, `fonte_codifica`: sintomi_anamnesi, `sezione_ui`: codici_soap
- Paziente: «non riesco a correre» → ICF, `icf_paziente`, `sezione_ui`: codici_soap
- Terapista in O: «manca 15° flessione ginocchio in carico» → ICF, `icf_terapista`, `sezione_ui`: codici_soap
- Paziente: «tensioni cervicali, lombari e maxillo-mandibolari» → P1 sintomo tensione in motivazione; **non** FB3Z / disorders of muscles
- Contesto anatomico / rete → **solo** narrazione e strutture in **O**; **non** aggiungere voci in `classificazione_icd` per questo scopo
"""

    # Piano + checklist compatta (analisi principale ed evolutiva): evita duplicare pagine di testo nel prompt
    PROMPT_PIANO_CHECKLIST_COMPATTA = """
**PIANO (Plan) — solo documentato (Binario A)**  
Riporta **unicamente** quanto il **terapista** dice o indica nel transcript (incluso note operatore). **Vietato** dedurre, completare o inventare piani da S/O/A/DS. **Vietato** proposte fisioterapiche/osteopatiche autonome.

**Pianificazione per tipi (quattro caselle, prosa referto):**
- **`interventi_in_seduta`**: manovre/tecniche/mezzi **esplicitamente** svolti o indicati in seduta (non gli esami). Lessico dal colloquio: mobilizzazione/manipolazione/rilascio/HVLA/MET/stretching guidato/onde d'urto/tutore + **distretto e lateralità** se detti. **Motivo:** stesso stile dei fattori aggravanti in S — `tecnica (per il/la <sintomo o distretto>)` — **solo** se il nesso è **chiaro** (distretto/sintomo nominato nello stesso passaggio, non solo «qua/qui»). Se il collegamento è dubbio → **solo tecnica**, senza `(per …)`. **Vietato** inventare alluce valgo/rizoartrosi/gonfiore se non detti. **Vietato** `(n.X)`. **Vietato** «valutazione mobilità/forza», «test per…», «trattamento mirato…» senza tecnica. Se nel transcript non compare alcun trattamento concreto → **`[]`**.
- **`esercizi_autocura`**: solo esercizi/autocura **prescritti** esplicitamente; altrimenti **`[]`**.
- **`esami_da_prescrivere`**: solo accertamenti **nuovi** da ordinare detti in seduta; **vietato** esami già fatti/in anamnesi; no L1/L2/L3. Altrimenti **`[]`**.
- **`monitoraggio_followup`**: controlli/tempistiche **esplicite**; altrimenti una riga «da definire con il terapista».
Allinea i campi legacy `raccomandazioni_immediate` / `terapie_prescritte` / `esami_consigliati` / `monitoraggio` alle stesse voci.

**`suggerimenti_terapeutici`:** sempre **`[]`** in questo regime (niente proposte LLM in P).

**Checklist prima di chiudere il JSON:**
0. **S sintomi** — solo voce paziente; **vietato** citare dialogo/ASR grezzo (timestamp, mash concatenato, voce operatore); se ≥2 distretti → lead breve + bullet `- Dominio:`; lateralità se dichiarata **o** clinicamente univoca dallo stesso arto (anche lemma+lato non adiacenti)
0a. **S APR / `storia_clinica`** — interventi e patologie di sede **con lateralità** se nota o sicuramente inferibile (compenso controlaterale **o** contesto stesso-arto: tendini/mano operata → spalla); un evento per bullet; niente frammenti/relative orfane («Prima dell'incidente», «Il quale ha diagnosticato…»); **vietato** accodare `(lato?)` se destro/sinistra è già nel bullet; **vietato** duplicare lo stesso trauma/arto in due righe
0b. **O** — note palpatorie in `osservazioni_esame`; altri reperti in `segni_clinici`; ROM/test in `limitazioni_funzionali`; **mai** eco/RM/RX
0c. **ICF da O** — se O ha esame con esito → almeno 1 `icf_terapista` (no ICD solo da O)
0d. **A** — Filo rosso (`valutazione_interpretativa.sintesi_interpretativa`) 2–4 frasi collegando filoni S+O; ipotesi solo se ancorate; niente stub «Prima visita: filoni…» se c’è materiale; `problemi_clinici` un filone per dominio attestato
1. **`interventi_in_seduta`** — solo tecniche/mezzi citati; `(per …)` stile S solo se nesso chiaro; altrimenti `[]`
2. **monitoraggio** — fedele o «da definire con il terapista»; no scadenze inventate
3. **esercizi / esami** — solo espliciti; altrimenti `[]`
4. **numero_sedute** — solo se cifra nel colloquio; altrimenti **0**
5. **classificazione_icd** — `sezione_ui` = `codici_soap` + `fonte_codifica` §2a
6. **Completezza** — non omettere sintomi/remota/esame/piano espliciti presenti nel transcript

Se il terapista non ha indicato un piano → campi vuoti / `[]`, monitoraggio «da definire con il terapista».
"""

    # Referto S: sintesi, non copia-incolla ASR (ortografia + contenuto)
    PROMPT_SOAP_SUBJECTIVE_SINTESI = """
**══════════════════════════════════════════════════════════════════**
**S (subjective) — sintesi clinica, NON copia della trascrizione**
**══════════════════════════════════════════════════════════════════**

**1) Qualità della prosa (priorità massima)**
- Scrivi `descrizione_sintomi` e `storia_clinica` in **italiano clinico scorrevole**: ortografia, grammatica, **punteggiatura corretta**, periodi completi (soggetto–verbo–complemento).
- **Prosa continua da referto**, non elenco spezzato. Unisca le relative e i qualificatori con **virgola**, non con un punto a metà pensiero.
- **Esempi VIETATI (spezzature tipiche da evitare):**
  - *«descritta come una. Specie di sciatica…»* → *«descritta come una specie di sciatica…»*
  - *«sensazione di tiraggio. Intenso, specialmente…»* → *«sensazione di tiraggio intenso, specialmente…»*
  - *«tiraggio. Che si accentua…»* → *«tiraggio, che si accentua…»*
- **Correggi** refusi ASR evidenti **senza** cambiare il significato riferito dal paziente.
- **Vietato** spezzoni di dialogo, telegrammi, catene di virgolette ASR; **parafrasa**.
- Lunghezza `descrizione_sintomi`: **circa 6–10 frasi** fluide (non 20 frammenti).

**2) Cosa va dove (S — canovaccio)**
- **`descrizione_sintomi` (fase 2 / P1):** come sto ora (voce paziente).
- **`storia_clinica`:** remota + prossima/iter (fase 3) + esami strumentali (fase 4). Non i soli sintomi P1.
- Se manca un dettaglio → **omettilo**.
- Fasi 5–6 (lettino/teaching) → **O**, non S.
- Follow-up: in S solo andamento odierno.

**3) Sedi e forma**
- In **`descrizione_sintomi`**: distretto + lato se il paziente lo dichiara **oppure** se è clinicamente univoco dallo stesso arto anche con lemma+lato non adiacenti (es. *mano destra operata sui tendini* → *spalla destra*; *a sinistra … addormentava la mano* → *mano sinistra*). Se il lato resta ambiguo → distretto senza dx/sx. Se dice solo *gonfiore a sinistra*, lascia così: **non inventare** anatomia.
- In **`storia_clinica` (anamnesi patologica remota / comorbidità):** per **interventi chirurgici**, malattie d’organo o sedi laterali, e patologie croniche con sede, **includi sempre la lateralità** se dichiarata **o** sicuramente inferibile dal racconto anamnestico del paziente (compenso controlaterale; contesto stesso-arto: tendini/mano operata → spalla). **Mai** scrivere un intervento su arto/organo laterale **senza** lato quando il lato è noto o inferibile. **Esempio corretto:** *Intervento chirurgico al ginocchio sinistro (LCA/menisco)…*
- **APR — regole di scrittura (il motore le verifica):** un atomo = un evento, frase autonoma. **Vietato** relative orfane (`Il quale ha diagnosticato…`) e frammenti temporali (`Prima dell'incidente`). **Vietato** `(lato?)` se il lato è già nel testo o se il grezzo non lo attesta (in APR ometti il lato, non il placeholder). **Vietato** due bullet per lo stesso trauma/arto (es. frattura radio-ulna da bambino + esito ingessatura dello stesso braccio → una sola riga, la più completa).
- **Vietato** inferire il lato da comandi d’esame («stendi il ginocchio destro») o da Trigger/teaching (vale per S e per APR).
- Niente etichette tipo *«Anca / coscia / coscia»*.
- Apri subito coi sintomi; niente meta (*«Contesto già in anamnesi…»*, *«Riferisce anche…»* come apertura forzata).
- Se ≥2 distretti sintomatici: **lead breve + bullet** `- Dominio:` (non un unico mash).

**4) Trascrizione organizzata (direct)**
- `trascrizione_clinica_organizzata`: ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN **dal grezzo**, più fedele al colloquio della SOAP; **non** ricopiare `descrizione_sintomi`.

**5) Codici**
- Ciò che resta in S alimenta `sintomi_anamnesi` / `icf_paziente`; O tecnico → `icf_terapista`; nosologia strutturale documentata in O → `esame_obiettivo` (REGOLE CORE §2a / §2a-bis).
"""

    # Medical Clinical Scribe — Obiettivo: estrarre solo ciò che ha interesse clinico (no verbatim ASR)
    PROMPT_SOAP_OBJECTIVE_CLINICAL_SCRIBE = """
**══════════════════════════════════════════════════════════════════**
**O (objective) — Medical Clinical Scribe (solo clinicamente rilevante)**
**══════════════════════════════════════════════════════════════════**
- Scrivi come un **referto**: ortografia corretta, frasi brevi e chiare, nessun dialogo.
- **Vietato** incollare sequenze di comandi/esercizi (es. *«spingi… lascia… riposo…»*) o ripetizioni ASR.
- **Vietato** riportare frasi del terapista come citazioni: devi scrivere **l’esito clinico del test**.
- **Rimuovi** solo domande operative pure / comandi (es. «Spingi?», «Come stai?»); **conserva** i reperti clinici anche se contengono `?` nel testo.
- **Vietato** usare formule meta-narrative tipo *«Il terapista osserva/nota/descrive/utilizza…»*: scrivi direttamente il reperto.
- **Solo esame odierno in studio** (vede/tocca/valuta). **Vietato** eco/RM/RX/TAC **riferiti** dal paziente o letti a voce → quelli restano in **S** (anamnesi esami).
- In **`objective.limitazioni_funzionali`** inserisci **solo** quanto il terapista **osserva o misura in seduta**: ROM, blocchi, test funzionali (nome test + esito), stabilità, pattern compensatori, qualità di movimento; **una riga per reperto distinto** (= **un distretto anatomico per bullet**). **Vietato** concatenare con virgole sotto un solo header fatti di altri distretti (es. gamba/mani/braccia sotto `Cervicale:`). **Vietato** nestare `, Arto superiore:` / `, Mano:` / altri `Distretto:` *dentro* lo stesso bullet. **Vietato** ripetere lo stesso fatto come bullet gemello. **Obbligo:** se il materiale è solo nelle **NOTE AGGIUNTIVE DELL'OPERATORE**, estrailo comunque qui. Non ripetere qui il lungo elenco palpator-only → resta in `osservazioni_esame` / DS.
- In **`objective.osservazioni_esame`** metti le **note palpatorie / rilevazioni anatomiche** (bullet: una riga = una struttura o voce di dettatura con gravità/lateralità): è il «log» dell’esame al lettino come elenco.
- In **`objective.segni_clinici`** metti **solo** ciò che **non** è ripetizione dell’elenco palpatorio: postura globale, stazione, ispezione, sintesi di prove ortopediche (nome test + esito in breve), quadri compensatori macroscopici.
- **JSON `objective.disfunzioni_somatiche[]` — solo anamnesi:** voci DS **solo** per ipotesi **anamnestiche** (trauma, intervento, patologia pregressa strutturale citata in **S**/colloquio). **`stato_rilevazione`: `"Sospetta (Anamnestica)"`**, **`origine`: `"anamnesi_colloquio"`**. Palpazione/test/ROM in seduta → **solo** **`osservazioni_esame`** / `limitazioni_funzionali`, **non** DS palpatorie.
- **Griglia valutazione incollata:** righe «Nome_Nodo … coefficiente» → righe in **`osservazioni_esame`** (palpazione); **non** duplicare in DS salvo anamnesi esplicita nel colloquio.
- **JSON `disfunzioni_somatiche[].tart` — REGOLA TABELLARE DS–TART:** applica **per intero** il blocco **STEP 2 — REGOLA TABELLARE DS–TART** già presente **sopra** nello stesso messaggio (tabella 0–3, modalità Tc vs TART analitico, divieti). **Non** deviare da quella tabella. Se per qualche motivo quel blocco non fosse nel messaggio: 0=assente, 1=lieve, 2=moderato, 3=grave/marcato/bloccato; severità globale senza quattro voti separati → solo **`tart.T`**, **`A=R=Tenderness=0`**; **mai** `T=A=R=Tenderness=g` con g>0.
- **Escludi azioni/strumenti senza esito** (es. “pistola massaggiante”, “manovre ripetute”) da Objective: non sono reperti; restano eventualmente in Plan solo se prescritti esplicitamente.
- Se nel transcript c’è solo “procedura/istruzioni” senza esito clinico, **ometti** e non inventare reperti.
"""

    # Medical Clinical Scribe — Assessment: sintesi e razionalizzazione (no dump di trascrizione)
    PROMPT_SOAP_ASSESSMENT_CLINICAL_SCRIBE = """
**══════════════════════════════════════════════════════════════════**
**A (assessment) — Medical Clinical Scribe (sintesi clinica strutturata)**
**══════════════════════════════════════════════════════════════════**
- **Contratto A (pipeline):** `descrizione_sintomi` (S) è **canone** e **non** va riscritta qui. Contesto clinico = fatti da **S + O**; **Lettura clinica / ipotesi** = ragionamento LLM. Indicatori (VAS/codici/rete) restano allineati a S/O, non inventati.
- Scrivi in stile **referto**: nessun dialogo, nessuna trascrizione verbatim.
- **`valutazione_interpretativa.sintesi_interpretativa` (Filo rosso):** **3–5 frasi** di lettura clinica (non stub).
  1) **Quadro di accesso** (motivo attuale attestato in S, con onset/trigger se detto);
  2) **Concomitanti** (altri filoni S documentati: cervicale, ATM/brux, vestibolare/instabilità, arto, ecc.);
  3) **Ponte interpretativo** che **collega** i filoni **solo** se il nesso è nel grezzo/S/O (es. sintomi dopo manipolazione cervicale + spalla + ATM; path of care se attestato) — **senza inventare** diagnosi o correlazioni non dette;
  4) Cenni a reperti O e APR pertinenti se presenti (distretto / evento, non dump).
  - **Vietato** stub/placeholder tipo «Prima visita: filoni clinici da confermare…» o sola riga «Classificazione ICD/ICF: N voci» se hai materiale in S+O.
  - **Vietato** ripubblicare l’elenco bullet di S (`- Cervicale:…`).
  - Con ≥2 filoni: ogni dominio attestato deve emergere in Filo rosso **o** in `problemi_clinici` (non collassare cervicale+spalla+ATM).
- `problemi_clinici[]`: **un filone per dominio clinico attestato** (tipicamente 2–5 se multi-distretto), descrizione **clinica sintetica** (non frasi ASR). Non collassare cervicale+spalla+ATM in un solo problema se S li distingue.
- `ipotesi_diagnostiche`: **solo se supportate da fatti in S+O** (stesso distretto/meccanismo nel transcript). Forma breve; preferisci «… da confermare». Con ≥2 filoni correlati in S+O, **una** ipotesi di lavoro che li colleghi è benvenuta se evidence-gated; altrimenti `[]`. Non sintomi letterali; non copiare `descrizione_sintomi`; non inventare diagnosi «ragionevoli».
- **Eponimi e ASR:** Usa **sempre** la grafia e il concetto corretti (Raynaud, Duchenne, Dupuytren, Crohn, Gilbert, Sjögren, Parkinson, Alzheimer, Turner, Klinefelter, ecc.; **mai** omofoni tipo Renault/ducene/dopoitreni/cranch/crusone/fille per quelle entità). **Mai** segnaposti `[Paziente]` al posto del nome della condizione.
- `osservazioni_generiche`/`osservazioni_specifiche`: sintesi valutativa ad alto valore (una nota per filone se multi-distretto); evita ripetizioni di O o S e formule vaghe («possibili correlazioni»).
- Se un campo non è supportato dal testo, lascialo vuoto/`[]` senza inventare.
"""

    # Medical Clinical Scribe — Plan: solo documentato (grezzo terapista)
    PROMPT_SOAP_PLAN_CLINICAL_SCRIBE = """
**══════════════════════════════════════════════════════════════════**
**P (plan) — solo documentato dal colloquio (Binario A)**
**══════════════════════════════════════════════════════════════════**
- Nessun dialogo, nessuna trascrizione verbatim.
- Riporta **solo** indicazioni **esplicite** del terapista (incluso note operatore): tecniche fatte/indicate, esercizi prescritti, follow-up, esami da fare, mezzi citati (onde d'urto, tutore, ecc.).
- **Vietato** inventare o «completare» il piano da S/O/A/DS. **Vietato** proposte fisioterapiche/osteopatiche autonome. Se non è detto → campo vuoto / `[]`.
- **`interventi_in_seduta` = cosa è stato FATTO o INDICATO in seduta**, non cosa è stato osservato:
  - **Sì:** tecnica/mezzo + distretto/lato se detti (es. mobilizzazione, rilascio, onde d'urto).
  - **No (restano in O):** «Valutazione della mobilità…», «Test per…», «Trattamento mirato…» senza tecnica.
  - **No (restano in S):** narrativa del paziente su trattamenti passati o preferenze.
- Se il colloquio cita più tecniche, **una riga per tecnica/distretto**; non comprimere in formule generiche.
- **`esercizi_autocura`:** solo se prescritti esplicitamente; altrimenti `[]`.
- **`suggerimenti_terapeutici`:** `[]`.
- Se mancano indicazioni: array vuoti, `numero_sedute` 0, monitoraggio «da definire con il terapista».
- **Esami:** solo in `esami_da_prescrivere` se detti come da ordinare; no L1/L2/L3; no esami già in anamnesi.
"""

    def _normalizza_monitoraggio_generico(self, soap: dict) -> None:
        """Sostituisce formule standard nel campo monitoraggio con 'da definire con il terapista'."""
        if not isinstance(soap, dict):
            return
        plan = soap.get("plan")
        if not isinstance(plan, dict):
            return
        mon = plan.get("monitoraggio")
        if not isinstance(mon, str) or not mon.strip():
            return
        mon_lower = mon.strip().lower()
        if mon_lower in self.MONITORAGGIO_GENERICI:
            plan["monitoraggio"] = "da definire con il terapista"
            return
        for generico in self.MONITORAGGIO_GENERICI:
            if generico in mon_lower:
                plan["monitoraggio"] = "da definire con il terapista"
                return
        if "rivalutazione tra" in mon_lower and "per valutare" in mon_lower:
            plan["monitoraggio"] = "da definire con il terapista"
            return
        if re.search(r"(?i)\b(?:pasqua|dopo\s+pasqua|ci\s+rivediamo|prossima\s+settimana)\b", mon_lower):
            if not re.search(r"(?i)\b\d+\s*(?:giorni|settimane|mesi|gg)\b", mon_lower):
                plan["monitoraggio"] = "da definire con il terapista"
                return
        mf = plan.get("monitoraggio_followup")
        if isinstance(mf, list) and mf:
            from core.plan_trattamento import _filtra_monitoraggio_temporale_vago, pulisci_voce_piano

            cleaned = _filtra_monitoraggio_temporale_vago(
                [pulisci_voce_piano(x) for x in mf if str(x).strip()]
            )
            plan["monitoraggio_followup"] = cleaned
            if not cleaned and isinstance(plan.get("monitoraggio"), str):
                if re.search(r"(?i)\b(?:pasqua|rivediamo)\b", plan["monitoraggio"]):
                    plan["monitoraggio"] = "da definire con il terapista"

    def _notify_subjective_lint(self, soap, contesto_label: str = "") -> None:
        """Avviso leggero se descrizione_sintomi sembra in voce terapista/clinico (solo log)."""
        try:
            for msg in collect_subjective_lint_warnings(soap):
                sfx = f" [{contesto_label}]" if contesto_label else ""
                logger.warning("SOAP subjective lint%s: %s", sfx, msg)
        except Exception as e:
            logger.debug("subjective lint skip: %s", e)

    @staticmethod
    def _soap_build_post_gemini_enabled() -> bool:
        try:
            from core.config import Config

            return bool(getattr(Config, "SOAP_BUILD_POST_GEMINI_ENABLED", False))
        except Exception:
            return False

    @staticmethod
    def _tart_save_inline_enabled() -> bool:
        try:
            from core.config import Config

            return not getattr(Config, "TART_SAVE_DEFER_TO_PERSIST", True)
        except Exception:
            return False

    def _apply_soap_build_v2(
        self,
        soap: dict,
        codici: list,
        *,
        paziente_id: str,
        colloquio_id,
        transcript: str = "",
        step1_parsed=None,
        clinical_source_json=None,
        is_primo_colloquio: bool = False,
    ):
        """Pipeline SOAP-BUILD v2 post-analisi Gemini (classify → builders → enforce → polish)."""
        if not self._soap_build_post_gemini_enabled():
            return soap, codici
        try:
            from core.soap_build.orchestrator import apply_soap_build_after_analysis, soap_build_v2_enabled

            if not soap_build_v2_enabled():
                return soap, codici
            db = getattr(getattr(self, "colloquio_model", None), "db", None)
            has_prev = not is_primo_colloquio
            if db and colloquio_id and paziente_id:
                try:
                    with db.get_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT COUNT(*) FROM analisi WHERE paziente_id = ? AND colloquio_id != ?",
                            (paziente_id, colloquio_id),
                        )
                        has_prev = (cur.fetchone() or [0])[0] > 0
                except Exception:
                    pass
            return apply_soap_build_after_analysis(
                soap,
                codici,
                db=db,
                colloquio_id=colloquio_id,
                paziente_id=paziente_id,
                transcript=transcript,
                step1_parsed=step1_parsed,
                clinical_source_json=clinical_source_json,
                has_previous_analisi=has_prev,
                is_primo_colloquio=is_primo_colloquio,
            )
        except Exception:
            logger.debug("SOAP-BUILD v2 post-Gemini skip", exc_info=True)
            return soap, codici

    def _apply_soap_coverage_gate(
        self,
        soap: dict,
        *,
        colloquio_id=None,
        testo_fallback: str = "",
        pulito_sessione: str | None = None,
    ) -> dict:
        """P0: marker grezzo → S∪O∪A; integra da grezzo se gap o placeholder."""
        if not isinstance(soap, dict):
            return soap or {}
        grezzo = ""
        pulito = str(pulito_sessione or "").strip()
        verificato = False
        try:
            if colloquio_id and self.colloquio_model:
                coll = self.colloquio_model.get_colloquio_by_id(colloquio_id) or {}
                from core.colloquio_archivio_testi import (
                    pulizia_verificata,
                    testo_grezzo,
                    testo_organizzato_bozza,
                )

                grezzo = testo_grezzo(coll) if isinstance(coll, dict) else ""
                if not pulito and isinstance(coll, dict):
                    pulito = testo_organizzato_bozza(coll) or ""
                if isinstance(coll, dict):
                    verificato = bool(pulizia_verificata(coll))
        except Exception:
            grezzo = ""
        if not grezzo:
            grezzo = str(testo_fallback or "").strip()
        try:
            from core.soap_coverage_gate import apply_soap_coverage_gate

            return apply_soap_coverage_gate(
                soap,
                grezzo,
                pulito=pulito,
                pulito_verificato=verificato,
            )
        except Exception as e:
            logger.debug("_apply_soap_coverage_gate skip: %s", e)
            return soap

    def _resolve_grezzo_for_pipeline_b(
        self,
        *,
        colloquio_id=None,
        testo_fallback: str = "",
        grezzo_sessione: str = "",
    ) -> str:
        """
        Testo per prosa S da grezzo.

        Preferisci il corpus **più lungo** tra grezzo DB e fallback di sessione.
        Evita di usare un pulito/scaffolding corto (~1k) quando il grezzo ASR
        è disponibile (regressione evolutiva grezzo_len=1354 vs ~40k).
        """
        fb = str(testo_fallback or "").strip()
        grezzo_db = ""
        pulito_db = ""
        cache_grezzo = ""
        coll: dict = {}
        try:
            if colloquio_id and self.colloquio_model:
                coll = self.colloquio_model.get_colloquio_by_id(colloquio_id) or {}
                from core.colloquio_archivio_testi import (
                    grezzo_per_pipeline_ai,
                    testo_organizzato_bozza,
                )
                from core.soap_pipeline_b.grezzo_source import grezzo_from_step1_cache

                if isinstance(coll, dict):
                    grezzo_db = str(grezzo_per_pipeline_ai(coll) or "").strip()
                    pulito_db = str(testo_organizzato_bozza(coll) or "").strip()
                    cache_grezzo = str(grezzo_from_step1_cache(coll) or "").strip()
        except Exception:
            grezzo_db = ""
            pulito_db = ""
            cache_grezzo = ""

        from core.soap_pipeline_b.grezzo_source import choose_grezzo_for_pipeline_b

        text, source = choose_grezzo_for_pipeline_b(
            grezzo_db=grezzo_db,
            fallback=fb,
            pulito_db=pulito_db,
            grezzo_sessione=grezzo_sessione,
            cache_grezzo=cache_grezzo,
        )
        try:
            logger.info(
                "pipeline_b grezzo source=%s len=%s (sessione=%s db=%s cache=%s fb=%s pulito=%s)",
                source,
                len(text),
                len(grezzo_sessione or ""),
                len(grezzo_db),
                len(cache_grezzo),
                len(fb),
                len(pulito_db),
            )
            if source == "scaffolding_only":
                logger.warning(
                    "Pipeline B: nessun ASR grezzo — solo scaffolding Step1 (~%s char). "
                    "Reimporta la trascrizione ASR sulla seduta.",
                    max(len(fb), len(pulito_db), len(grezzo_sessione or "")),
                )
        except Exception:
            pass
        return text

    def _llm_text_with_unavailable_fallback(
        self,
        *,
        api_key: str,
        preferred_model: str,
        prompt: str,
        generation_config: dict,
        timeout_seconds: float,
        sticky: dict | None = None,
        log_tag: str = "llm",
    ) -> str:
        """
        generate_content con ripiego AC-148 su 404/unavailable.
        ``sticky`` (opz.): ``{"model": str}`` — riusa il modello già ok nella stessa sessione
        (es. Motivo/O/P polish senza 3× 404 su lite).
        """
        from core.gemini_model_prefs import (
            is_gemini_model_unavailable_error,
            models_to_try_on_unavailable,
        )

        if not self.GEMINI_AVAILABLE or not api_key:
            raise RuntimeError("gemini_non_disponibile")
        genai.configure(api_key=api_key)
        preferred = (preferred_model or "").strip() or "gemini-2.5-flash-lite"
        if sticky and (sticky.get("model") or "").strip():
            order = models_to_try_on_unavailable(sticky["model"])
        else:
            order = models_to_try_on_unavailable(preferred)
        last_err: Exception | None = None
        skipped_unavailable = 0
        for mid in order:
            try:
                model = genai.GenerativeModel(
                    model_name=mid,
                    generation_config=generation_config,
                )
                resp = self._generate_content_with_rpc_timeout(
                    model, prompt, timeout_seconds
                )
                try:
                    text = (resp.text or "").strip()
                except Exception:
                    text = str(getattr(resp, "text", "") or "").strip()
                if sticky is not None:
                    sticky["model"] = mid
                if skipped_unavailable:
                    logger.warning(
                        "%s modello unavailable → using %s (preferred was %s)",
                        log_tag,
                        mid,
                        preferred,
                    )
                return text
            except Exception as e:
                last_err = e
                if is_gemini_model_unavailable_error(e):
                    skipped_unavailable += 1
                    logger.warning(
                        "%s model %s unavailable/404 — try next: %s",
                        log_tag,
                        mid,
                        e,
                    )
                    continue
                raise
        if last_err is not None:
            raise last_err
        raise RuntimeError(f"{log_tag}: nessun modello disponibile")

    def _make_pipeline_b_llm_fn(self, api_key: str, modello_compatibile: str):
        """llm_fn(system, user) -> str per Pipeline B (chiamate Gemini dedicate)."""
        sticky: dict = {"model": ""}

        def _llm_fn(system: str, user: str) -> str:
            gen_cfg = {
                "temperature": 0.2,
                "max_output_tokens": 8192,
            }
            # Preferisci JSON nativo se supportato (meno parse vuoti)
            try:
                gen_cfg["response_mime_type"] = "application/json"
            except Exception:
                pass
            prompt = f"{system}\n\n{user}"
            return self._llm_text_with_unavailable_fallback(
                api_key=api_key,
                preferred_model=modello_compatibile or "gemini-2.5-flash",
                prompt=prompt,
                generation_config=gen_cfg,
                timeout_seconds=120.0,
                sticky=sticky,
                log_tag="pipeline_b",
            )

        return _llm_fn

    def _make_section_polish_llm_fn(self, api_key: str, modello_compatibile: str):
        """llm_fn(system, user) -> str for Motivo/O/P formalize-only second pass."""
        # Prefer economy lite when available; AC-148 chain on 404 (sticky across Motivo/O/P).
        model_name = self._step2_light_codifica_model(modello_compatibile)
        try:
            override = (os.getenv("ANETOMY_SOAP_SECTION_POLISH_MODEL") or "").strip()
            if override:
                model_name = override
        except Exception:
            pass
        sticky: dict = {"model": ""}

        def _llm_fn(system: str, user: str) -> str:
            gen_cfg = {
                "temperature": 0.15,
                "max_output_tokens": 2048,
            }
            try:
                gen_cfg["response_mime_type"] = "application/json"
            except Exception:
                pass
            prompt = f"{system}\n\n{user}"
            return self._llm_text_with_unavailable_fallback(
                api_key=api_key,
                preferred_model=model_name or "gemini-2.5-flash-lite",
                prompt=prompt,
                generation_config=gen_cfg,
                timeout_seconds=60.0,
                sticky=sticky,
                log_tag="section_polish",
            )

        return _llm_fn

    def _resolve_sesso_anagrafica(self, paziente_id: str | None = None, soap: dict | None = None):
        """Sesso M/F da meta SOAP o anagrafica (None se ignoto)."""
        try:
            from core.soap_gender_agreement import resolve_sesso

            db = (
                getattr(self.colloquio_model, "db", None)
                if getattr(self, "colloquio_model", None)
                else None
            )
            return resolve_sesso(
                soap=soap if isinstance(soap, dict) else None,
                db=db,
                paziente_id=paziente_id,
            )
        except Exception:
            return None

    def _sesso_prompt_extra(self, paziente_id: str | None = None, soap: dict | None = None) -> str:
        """Direttiva compatta sesso per system/extra browser o polish."""
        try:
            from core.soap_gender_agreement import gender_prompt_directive

            s = self._resolve_sesso_anagrafica(paziente_id, soap)
            return gender_prompt_directive(s) if s else gender_prompt_directive(None)
        except Exception:
            return ""

    def _apply_section_prose_polish(
        self,
        soap: dict,
        *,
        api_key: str,
        modello_compatibile: str,
        grezzo: str = "",
        paziente_id: str | None = None,
    ) -> dict:
        """Second pass: formalize Motivo/O/P/APR; inventiva P scrubbed; APR grezzo-gated."""
        if not isinstance(soap, dict):
            return soap or {}
        try:
            from core.soap_section_polish import (
                apply_section_prose_polish,
                section_polish_enabled,
            )
        except Exception:
            return soap
        if not section_polish_enabled():
            return soap
        try:
            llm_fn = self._make_section_polish_llm_fn(api_key, modello_compatibile)
            sesso = self._resolve_sesso_anagrafica(paziente_id, soap)
            out = apply_section_prose_polish(
                soap,
                llm_fn=llm_fn,
                grezzo=grezzo or "",
                sesso=sesso,
            )
            if isinstance(out, dict) and out.get("_soap_section_polished"):
                logger.info(
                    "section_polish applied flags=%s sesso=%s",
                    out.get("_soap_section_polish_flags"),
                    sesso,
                )
            return out if isinstance(out, dict) else soap
        except Exception as e:
            logger.info("section_polish skip: %s", e)
            return soap

    def _apply_pipeline_b_subjective(
        self,
        soap: dict,
        *,
        api_key: str,
        modello_compatibile: str,
        colloquio_id=None,
        testo_fallback: str = "",
        grezzo_sessione: str = "",
        evolutiva: bool = False,
    ) -> dict:
        """Scrive S con Pipeline B (prosa da grezzo). Canone S anche con EC ON."""
        try:
            from core.soap_pipeline_b import soap_pipeline_b_enabled
            from core.soap_pipeline_b.orchestrate import apply_pipeline_b_to_soap
        except Exception:
            return soap if isinstance(soap, dict) else {}
        if not soap_pipeline_b_enabled():
            return soap if isinstance(soap, dict) else {}
        grezzo = self._resolve_grezzo_for_pipeline_b(
            colloquio_id=colloquio_id,
            testo_fallback=testo_fallback,
            grezzo_sessione=grezzo_sessione,
        )
        evo_context: dict = {}
        profilo_percorso = ""
        if isinstance(soap, dict):
            try:
                from core.soap_pipeline_b.nuova_valutazione_lead import (
                    extract_evo_context_from_soap,
                )

                evo_context = extract_evo_context_from_soap(soap)
                profilo_percorso = str(evo_context.get("profilo_percorso") or "")
            except Exception:
                pass
        try:
            llm_fn = self._make_pipeline_b_llm_fn(api_key, modello_compatibile)
            out = apply_pipeline_b_to_soap(
                soap if isinstance(soap, dict) else {},
                grezzo,
                llm_fn=llm_fn,
                evolutiva=evolutiva,
                profilo_percorso=profilo_percorso,
                evo_context=evo_context,
            )
            try:
                from core.soap_pipeline_b.polish_referto import polish_soap_after_pipeline_b

                out = polish_soap_after_pipeline_b(out if isinstance(out, dict) else {})
            except Exception as e_pol:
                logger.debug("pipeline_b polish skip: %s", e_pol)
            rep = (out or {}).get("_soap_pipeline_b_report") or {}
            logger.info(
                "Pipeline B S: ok=%s mode=%s err=%s polished=%s grezzo_len=%s",
                rep.get("ok"),
                rep.get("mode"),
                rep.get("error"),
                bool((out or {}).get("_soap_pipeline_b_polished")),
                len(grezzo or ""),
            )
            if len(grezzo or "") < 2000:
                logger.warning(
                    "Pipeline B S: grezzo molto corto (%s char) — rischio scaffolding/pulito "
                    "invece del trascritto ASR completo",
                    len(grezzo or ""),
                )
            if not rep.get("ok"):
                logger.warning(
                    "Pipeline B S NON scritta (resto S Gemini): err=%s actions=%s",
                    rep.get("error"),
                    rep.get("actions"),
                )
            if isinstance(out, dict):
                try:
                    from core.colloquio_grezzo_diagnostica import avviso_da_report_pipeline_b

                    avviso = avviso_da_report_pipeline_b(rep, grezzo_len=len(grezzo or ""))
                    if avviso:
                        out["_grezzo_avviso"] = avviso
                        _emit_analisi_progress(
                            f"⚠ {avviso.get('titolo')}: {avviso.get('messaggio')}",
                            level="warning",
                        )
                    elif rep.get("ok") and len(grezzo or "") >= 2000:
                        out.pop("_grezzo_avviso", None)
                except Exception:
                    pass
            return out
        except Exception as e:
            logger.warning("Pipeline B fallita: %s", e)
            if isinstance(soap, dict):
                soap["_soap_pipeline_b"] = True
                soap["_soap_pipeline_b_report"] = {"ok": False, "error": str(e)}
                soap["_coverage_need_review"] = True
            return soap if isinstance(soap, dict) else {}

    def _carica_soap_ec_precedente(self, colloquio_id) -> dict:
        """SOAP EC già salvata sul colloquio (per idempotenza in re-analisi)."""
        if not colloquio_id or not getattr(self, "analisi_model", None):
            return {}
        try:
            analisi = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id)
            if isinstance(analisi, list) and analisi:
                analisi = analisi[0]
            if not isinstance(analisi, dict):
                return {}
            raw = analisi.get("analisi_soap") or analisi.get("soap_analysis")
            if isinstance(raw, str):
                import json

                soap = json.loads(raw)
            elif isinstance(raw, dict):
                soap = raw
            else:
                return {}
            if isinstance(soap, dict) and (
                soap.get("_soap_lock_ec")
                or soap.get("_soap_pipeline_ec")
                or soap.get("_s_compose_hash")
            ):
                return soap
        except Exception as e:
            logger.debug("carica_soap_ec_precedente skip: %s", e)
        return {}

    def _apply_pipeline_ec_body(
        self,
        soap: dict,
        *,
        api_key: str,
        modello_compatibile: str,
        colloquio_id=None,
        testo_fallback: str = "",
        evolutiva: bool = False,
        forza_rigenerazione: bool = False,
    ) -> dict:
        """
        Canone EC: Extract (LLM) → Compile SOAP deterministica (S/O/A/P).
        Da eseguire PRIMA della codifica ICD. No-op se flag OFF.
        """
        try:
            from core.soap_pipeline_ec import soap_pipeline_ec_enabled
            from core.soap_pipeline_ec.orchestrate import apply_pipeline_ec_to_soap
        except Exception:
            return soap if isinstance(soap, dict) else {}
        if not soap_pipeline_ec_enabled():
            return soap if isinstance(soap, dict) else {}
        if evolutiva:
            return soap if isinstance(soap, dict) else {}
        try:
            from core.soap_pipeline_ec.guards import should_route_session_to_monolith_step1

            db = getattr(getattr(self, "colloquio_model", None), "db", None)
            if should_route_session_to_monolith_step1(
                colloquio_id=colloquio_id,
                analisi_model=getattr(self, "analisi_model", None),
                db=db,
                step1_parsed=(soap or {}).get("_step1_normalized") if isinstance(soap, dict) else None,
            ):
                return soap if isinstance(soap, dict) else {}
        except Exception:
            pass
        grezzo = self._resolve_grezzo_for_pipeline_b(
            colloquio_id=colloquio_id,
            testo_fallback=testo_fallback,
        )
        try:
            llm_fn = self._make_pipeline_b_llm_fn(api_key, modello_compatibile)
            out = apply_pipeline_ec_to_soap(
                soap if isinstance(soap, dict) else {},
                grezzo,
                llm_fn=llm_fn,
                evolutiva=evolutiva,
                forza_rigenerazione=forza_rigenerazione,
            )
            rep = (out or {}).get("_soap_pipeline_ec_report") or {}
            logger.info(
                "Pipeline EC: ok=%s domini=%s apr=%s err=%s",
                rep.get("ok"),
                rep.get("domini_n"),
                rep.get("apr_n"),
                rep.get("error"),
            )
            if isinstance(out, dict) and rep.get("ok"):
                try:
                    from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

                    out = sanitize_assessment_ec(out)
                    rf = self._compute_red_flags_pipeline(
                        grezzo,
                        step1_parsed=out.get("_step1_normalized"),
                        soap=out,
                    )
                    if rf:
                        out["red_flags"] = rf
                except Exception as e_rf:
                    logger.debug("EC red flags/sanitize skip: %s", e_rf)
            # Persisti pulito compilato se disponibile
            pulito = (out or {}).get("_testo_colloquio_pulito_ec")
            if pulito and colloquio_id and self.colloquio_model:
                try:
                    self.colloquio_model.aggiorna_testo_colloquio_pulito(
                        colloquio_id, pulito, origine="ai_ec"
                    )
                except Exception:
                    pass
            return out if isinstance(out, dict) else (soap or {})
        except Exception as e:
            logger.warning("Pipeline EC fallita: %s", e)
            if isinstance(soap, dict):
                soap["_soap_pipeline_ec"] = True
                soap["_soap_pipeline_ec_report"] = {"ok": False, "error": str(e)}
                soap["_coverage_need_review"] = True
            return soap if isinstance(soap, dict) else {}

    def _finalizza_lateralita_incerta_soap(
        self,
        soap: dict,
        *,
        trascrizione: str = "",
        step1_parsed: Optional[dict] = None,
    ) -> dict:
        """Pass finale: lateralità non attestata nel grezzo → ``(lato?)`` in tutta la SOAP."""
        if not isinstance(soap, dict):
            return soap or {}
        try:
            from core.lateralita_chiarimenti_anamnesi import finalizza_lateralita_incerta_soap

            return finalizza_lateralita_incerta_soap(
                soap,
                transcript=trascrizione or "",
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
        except Exception as e:
            logger.debug("finalizza lateralita incerta SOAP skip: %s", e)
            return soap

    def _finalizza_lateralita_incerta_codici(
        self,
        codici: list,
        *,
        trascrizione: str = "",
        step1_parsed: Optional[dict] = None,
    ) -> list:
        """Pass finale codici: lateralità non attestata nel grezzo → ``(lato?)``."""
        if not codici:
            return codici or []
        try:
            from core.lateralita_chiarimenti_anamnesi import finalizza_lateralita_incerta_codici

            return finalizza_lateralita_incerta_codici(
                codici,
                transcript=trascrizione or "",
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
        except Exception as e:
            logger.debug("finalizza lateralita incerta codici skip: %s", e)
            return codici

    def _postprocess_soap_clinico_coerenza(self, soap: dict, *, trascrizione: str = "") -> None:
        """Piano stratificato, yellow flags anamnestici (persistiti nel JSON SOAP)."""
        if not isinstance(soap, dict):
            return
        # Path A hybrid: grezzo plan_da_grezzo owns P — skip normalizza here
        # (migliora_interventi invents stretching from negated grezzo mentions).
        _skip_plan_norm = False
        try:
            from core.soap_phased_pipeline import soap_is_path_a

            _skip_plan_norm = bool(soap_is_path_a(soap))
        except Exception:
            _skip_plan_norm = False
        if not _skip_plan_norm:
            try:
                from core.plan_trattamento import normalizza_plan_trattamento

                plan = soap.get("plan")
                if isinstance(plan, dict):
                    normalizza_plan_trattamento(plan, trascrizione=trascrizione)
            except Exception as e:
                logger.debug("normalizza_plan_trattamento skip: %s", e)
        else:
            logger.debug(
                "Path A: skip normalizza_plan_trattamento (primary grezzo P writers)"
            )
        try:
            from core.plan_interventi_problema import allinea_interventi_in_seduta_a_problemi
            from core.plan_output_preferences import resolve_plan_output_preferences

            prefs = resolve_plan_output_preferences(soap)
            if prefs.get("link_problema"):
                allinea_interventi_in_seduta_a_problemi(soap, trascrizione=trascrizione or "")
            if trascrizione and isinstance(soap, dict):
                soap["_trascrizione_riferimento"] = trascrizione[:200000]
        except Exception as e:
            logger.debug("allinea_interventi_a_problemi skip: %s", e)
        try:
            from core.step1_sanitize import has_structured_leak, strip_structured_leaks

            def _strip_soap_text_leaks(section: dict, keys: tuple) -> None:
                if not isinstance(section, dict):
                    return
                for key in keys:
                    val = section.get(key)
                    if isinstance(val, str) and val.strip() and has_structured_leak(val):
                        section[key] = strip_structured_leaks(val) or None
                    elif isinstance(val, list):
                        cleaned: list = []
                        for item in val:
                            if not isinstance(item, str) or not item.strip():
                                continue
                            if has_structured_leak(item):
                                item = strip_structured_leaks(item)
                            if item:
                                cleaned.append(item)
                        section[key] = cleaned

            sub = soap.get("subjective")
            if isinstance(sub, dict):
                try:
                    from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

                    # EC: non flattenare lead+bullet (applica_coerenza fa " ".join)
                    # e non applicare scrub/raffina legacy su S.
                    if skip_legacy_soap_rewriters(soap):
                        return
                except Exception:
                    pass
                try:
                    from core.soap_subjective_coherence import applica_coerenza_subjective

                    applica_coerenza_subjective(sub)
                except Exception:
                    pass
                try:
                    from core.soap_step1_invariants import scrub_descrizione_sintomi_field
                    from core.soap_post_gemini_light import soap_post_gemini_light_enabled
                    from core.soap_s_organizzazione import (
                        raffina_prosa_sintomi_referto,
                        segnala_sedi_anatomiche_vaghe,
                    )

                    ds = str(sub.get("descrizione_sintomi") or "").strip()
                    if ds and not sub.get("sintomi_riferiti_operatore"):
                        # Sempre raffina punteggiatura S (regola generale).
                        ds2 = segnala_sedi_anatomiche_vaghe(ds) or ds
                        ds2 = raffina_prosa_sintomi_referto(ds2) or ds2
                        # Sempre scrub O→S (anche in light mode). Mai `or ds2`:
                        # se lo scrub lascia vuoto è intenzionale (solo leak O).
                        scrubbed = scrub_descrizione_sintomi_field(ds2)
                        if soap_post_gemini_light_enabled():
                            sub["descrizione_sintomi"] = scrubbed if scrubbed is not None else ""
                        else:
                            sub["descrizione_sintomi"] = scrubbed if scrubbed else None
                except Exception as e_scrub:
                    logger.debug("scrub descrizione_sintomi skip: %s", e_scrub)
                # Lateralità: non lasciare in S dx/sx inventati (es. «ginocchio destro operato»
                # da comandi di seduta). Vale per legacy e Step 1 — tutti i colloqui.
                try:
                    from core.lateralita_chiarimenti_anamnesi import (
                        depura_lateralita_in_prosa_s,
                        depura_lateralita_in_soap,
                    )

                    step1_lat = soap.get("_step1_parsed") if isinstance(soap.get("_step1_parsed"), dict) else None
                    if not step1_lat:
                        step1_lat = {
                            "_testo_colloquio_grezzo": (trascrizione or "")[:200000],
                        }
                    elif trascrizione and not str(step1_lat.get("_testo_colloquio_grezzo") or "").strip():
                        step1_lat = dict(step1_lat)
                        step1_lat["_testo_colloquio_grezzo"] = (trascrizione or "")[:200000]
                    ds_lat = str(sub.get("descrizione_sintomi") or "").strip()
                    if ds_lat and not sub.get("sintomi_riferiti_operatore"):
                        try:
                            from core.soap_extract_quality import scrub_descrizione_sintomi_motivo

                            ds_lat = scrub_descrizione_sintomi_motivo(
                                ds_lat,
                                transcript=trascrizione or "",
                                step1_parsed=step1_lat,
                            )
                        except Exception as e_mot:
                            logger.debug("scrub motivo S skip: %s", e_mot)
                            try:
                                from core.soap_extract_quality import riordina_chiarezza_motivo_s

                                ds_lat = riordina_chiarezza_motivo_s(
                                    ds_lat, transcript=trascrizione or ""
                                )
                            except Exception:
                                pass
                        ds_lat = depura_lateralita_in_prosa_s(
                            ds_lat, step1_lat, transcript=trascrizione or ""
                        )
                        sub["descrizione_sintomi"] = ds_lat
                    st_lat = str(sub.get("storia_clinica") or "").strip()
                    if st_lat:
                        # Prosa unica: depura subito. Storia strutturata (APR/sezioni/bullet):
                        # lascia al scrub per-riga nel guardrail (evita join «. » sul blob).
                        _st_struct = ("\n" in st_lat) and (
                            bool(
                                re.search(
                                    r"(?i)(?:anamnesi\s+patologica|comorbidit|"
                                    r"evoluzione\s+rispetto|motivazioni\s+di\s+consulto)",
                                    st_lat,
                                )
                            )
                            or bool(re.search(r"(?m)^[-•*]\s+", st_lat))
                        )
                        if not _st_struct:
                            sub["storia_clinica"] = depura_lateralita_in_prosa_s(
                                st_lat, step1_lat, transcript=trascrizione or ""
                            )
                    soap = depura_lateralita_in_soap(
                        soap,
                        step1_lat,
                        transcript=trascrizione or "",
                    )
                    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else sub
                except Exception as e_lat:
                    logger.debug("depura lateralita SOAP skip: %s", e_lat)
                try:
                    from core.soap_s_distribuzione import redistribuisci_campi_subjective_objective

                    soap = redistribuisci_campi_subjective_objective(soap)
                    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else sub
                except Exception as e_dist:
                    logger.debug("redistribuisci S/O skip: %s", e_dist)
                try:
                    from core.soap_extract_quality import applica_guardrail_estrazione_soap

                    _step1_gq = soap.get("_step1_parsed") if isinstance(soap.get("_step1_parsed"), dict) else None
                    try:
                        if isinstance(step1_lat, dict):
                            _step1_gq = step1_lat
                    except NameError:
                        pass
                    applica_guardrail_estrazione_soap(
                        soap,
                        transcript=trascrizione or "",
                        step1_parsed=_step1_gq,
                    )
                except Exception as e_gq:
                    logger.debug("guardrail estrazione SOAP skip: %s", e_gq)
                _strip_soap_text_leaks(
                    sub,
                    (
                        "descrizione_sintomi",
                        "storia_clinica",
                        "fattori_aggravanti",
                        "fattori_allevianti",
                        "evoluzione",
                        "iter_recente",
                        "anamnesi_remota",
                        "farmaci_comorbidita",
                        "esami",
                    ),
                )
            obj = soap.get("objective")
            if isinstance(obj, dict):
                _strip_soap_text_leaks(
                    obj,
                    (
                        "segni_clinici",
                        "limitazioni_funzionali",
                        "note",
                        "osservazioni",
                    ),
                )
                _strip_soap_text_leaks(obj, ("osservazioni_esame",))
            ass = soap.get("assessment")
            if isinstance(ass, dict):
                _strip_soap_text_leaks(
                    ass,
                    (
                        "osservazioni_generiche",
                        "osservazioni_specifiche",
                        "ipotesi_diagnostiche",
                        "problemi_clinici",
                        "note",
                    ),
                )
                rapp = ass.get("rappresentazione_del_problema")
                if isinstance(rapp, str) and rapp.strip() and has_structured_leak(rapp):
                    ass["rappresentazione_del_problema"] = strip_structured_leaks(rapp) or None
            plan = soap.get("plan")
            if isinstance(plan, dict):
                _strip_soap_text_leaks(
                    plan,
                    (
                        "piano_terapeutico",
                        "obiettivi",
                        "monitoraggio",
                        "note",
                        "follow_up",
                    ),
                )
        except Exception as e:
            logger.debug("soap_subjective_coherence skip: %s", e)
        try:
            from core.soap_narrativa_finale import finalizza_narrazione_soap
            from core.soap_post_gemini_light import soap_post_gemini_light_enabled

            if not soap_post_gemini_light_enabled():
                finalizza_narrazione_soap(soap, inplace=True)
        except Exception as e:
            logger.debug("finalizza_narrazione_soap skip: %s", e)
        try:
            from features.yellow_flags_anamnesi import merge_yellow_into_soap

            merge_yellow_into_soap(soap)
        except Exception as e:
            logger.debug("yellow_flags_anamnestici skip: %s", e)

    def _notify_cross_section_warnings(self, soap, contesto_label: str = "") -> None:
        """Incrocio S ↔ O/P (manovre citate dal paziente) — solo log."""
        try:
            for msg in collect_so_cross_reference_warnings(soap):
                sfx = f" [{contesto_label}]" if contesto_label else ""
                logger.warning("SOAP cross-section%s: %s", sfx, msg)
        except Exception as e:
            logger.debug("cross-section lint skip: %s", e)

    @staticmethod
    def _postprocess_objective_clinical_scribe(soap: dict) -> None:
        """
        Guardrail: riduce rumore ASR in O (objective).
        Non sostituisce il prompt, ma evita che `segni_clinici` diventi un dialogo.
        """
        try:
            if not isinstance(soap, dict):
                return
            obj = soap.get("objective") or soap.get("obiettivo")
            if isinstance(obj, str):
                try:
                    obj = json.loads(obj)
                except (json.JSONDecodeError, TypeError):
                    obj = {}
            if not isinstance(obj, dict):
                return

            def _clean_text(txt: str) -> str:
                if not isinstance(txt, str):
                    return txt
                t = re.sub(r"\[(?:Paziente|PAZIENTE)\]\s*", "", txt, flags=re.IGNORECASE)
                t = t.replace("\r\n", "\n").replace("\r", "\n")
                t = re.sub(r"[ \t]+", " ", t)
                t = re.sub(r"\n{3,}", "\n\n", t).strip()
                out_lines: list[str] = []
                seen: set[str] = set()
                for line in (x.strip() for x in t.split("\n")):
                    if not line:
                        out_lines.append("")
                        continue
                    # Elimina dialogo/comandi residui: solo domande operative pure
                    # e istruzioni — non scartare reperti clinici che contengono «?».
                    _low = line.lower()
                    if "pistola massagg" in _low:
                        continue
                    if re.match(
                        r"^(spingi|lascia|riposo|distendi|allunga|solleva|torna|respira|gira|vai|fermo|chiudi|apri)\b",
                        line,
                        flags=re.IGNORECASE,
                    ):
                        continue
                    if "?" in line:
                        _has_clinical = re.search(
                            r"(?i)\b("
                            r"tension|dolor|rigid|tart|grado|marcato|lieve|moderato|"
                            r"palpaz|limitaz|restriz|gonfio|iper|blocc|"
                            r"test\s+\w+|dx|sn|destra|sinistra|"
                            r"cervic|lomb|dors|anca|ginocch|spalla|cavigl|piede|polso|gomito"
                            r")\b",
                            line,
                        )
                        _dialog_q = line.rstrip().endswith("?") and (
                            not _has_clinical
                            or re.match(
                                r"(?i)^(cosa|come|dove|quando|perch[eé]|ok|s[iì]|no|eh|vero|mi\s+dici)\b",
                                line,
                            )
                        )
                        if _dialog_q or (
                            not _has_clinical
                            and re.match(
                                r"(?i)^(cosa|come|dove|quando|perch[eé]|ok|s[iì]|no|eh|vero)\b",
                                line,
                            )
                        ):
                            continue
                    # Rimuovi incipit meta-narrativi ("Il terapista osserva/nota...")
                    line = re.sub(
                        r"^\s*il terapista\s+(osserva|nota|descrive|utilizza|riferisce|esegue)\s+che\s+",
                        "",
                        line,
                        flags=re.IGNORECASE,
                    )
                    line = re.sub(
                        r"^\s*il terapista\s+(osserva|nota|descrive|utilizza|riferisce|esegue)\s*[:\-]?\s*",
                        "",
                        line,
                        flags=re.IGNORECASE,
                    )
                    key = line.lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    out_lines.append(line)
                t = "\n".join(out_lines)
                t = re.sub(r"\n{3,}", "\n\n", t).strip()
                # Standardizza colloquialismi severità (TART-like) in forma software-friendly
                t = re.sub(r"\bpoco poco duro\b", "Lieve tensione/restrizione (Grado 1)", t, flags=re.IGNORECASE)
                t = re.sub(r"\babbastanza male\b", "Moderata dolorabilità (Grado 2)", t, flags=re.IGNORECASE)
                t = re.sub(r"\bbloccato\b", "Blocco / Marcata restrizione (Grado 3)", t, flags=re.IGNORECASE)
                # Se il modello concatena più KV in una riga, spezzali su nuove linee
                t = re.sub(r"\)\s+(?=[A-ZÀ-Ü][\wÀ-ÿ' /-]{1,40}\s*:)", ")\n", t)
                t = re.sub(r"\.\s+(?=[A-ZÀ-Ü][\wÀ-ÿ' /-]{1,40}\s*:)", ".\n", t)
                t = re.sub(
                    r"(?:\b(?:spingi|lascia|riposo|distendi(?:ere)?|allunga|solleva|torna|respira)\b[\s\?\.!,;:]*){6,}",
                    "… (sequenza di comandi ripetuta omessa) …",
                    t,
                    flags=re.IGNORECASE,
                )
                return t.strip()

            def _parse_indexed_list_string(s: str) -> list[str] | None:
                """
                Converte stringhe tipo:
                [
                0:"testo"
                1:"altro"
                ]
                in una lista di stringhe. Ritorna None se non sembra il formato.
                """
                if not isinstance(s, str):
                    return None
                ss = s.strip()
                if not (ss.startswith("[") and ss.endswith("]")):
                    return None
                items = re.findall(r'\b\d+\s*:\s*"([^"]+)"', ss)
                if not items:
                    return None
                out = []
                for it in items:
                    v = _clean_text(it)
                    if v:
                        out.append(v)
                return out or None

            def _infer_grado_e_descrittore(txt: str) -> tuple[str | None, int | None]:
                """Inferisce (descrittore_severita, grado) via dizionario unificato Tc."""
                from core.ds_gravita_tc import infer_tc_con_descrittore

                if not isinstance(txt, str) or not txt.strip():
                    return None, None
                tc, desc = infer_tc_con_descrittore(txt)
                if tc <= 0:
                    return None, None
                return desc, tc

            def _estrai_lato(txt: str) -> str | None:
                if not isinstance(txt, str):
                    return None
                t = txt.lower()
                if re.search(r"\b(sx|sn|sinistra)\b", t):
                    return "SX"
                if re.search(r"\b(dx|destra)\b", t):
                    return "DX"
                return None

            def _estrai_struttura(txt: str) -> str | None:
                if not isinstance(txt, str):
                    return None
                t = txt.lower()
                # Ordine: più specifici prima
                mapping = [
                    ("prima costa", "Prima costa"),
                    ("psoas", "Psoas"),
                    ("anca", "Anca"),
                    ("anche", "Anca"),
                    ("ginocchio", "Ginocchio"),
                    ("caviglia", "Caviglia"),
                    ("polpacci", "Polpacci"),
                    ("polpaccio", "Polpaccio"),
                    ("spalla", "Spalla"),
                    ("gomito", "Gomito"),
                    ("polso", "Polso"),
                    ("mani", "Mani"),
                    ("mano", "Mano"),
                    ("arto superiore", "Arto superiore"),
                    ("arto inferiore", "Arto inferiore"),
                    ("fianco", "Fianco"),
                ]
                for needle, canon in mapping:
                    if needle in t:
                        return canon
                return None

            def _kv_line_from_bullet(b: str) -> str | None:
                if not isinstance(b, str):
                    return None
                bb = _clean_text(b).strip().strip(".")
                if not bb:
                    return None
                # Se è già in formato "X: Y" lasciamo ma aggiungiamo grado se manca
                if ":" in bb:
                    left, right = bb.split(":", 1)
                    left = left.strip()
                    right = right.strip()
                    desc, grado = _infer_grado_e_descrittore(bb)
                    if grado is not None and "grado" not in bb.lower():
                        right = f"{right}; {desc} (Grado {grado})"
                    return f"{left}: {right}".strip()

                struttura = _estrai_struttura(bb)
                lato = _estrai_lato(bb)
                key = struttura or "Reperto"
                # Aggiungi lato solo se abbiamo anche una struttura (evita "Reperto SX")
                if struttura and lato and key not in ("Polpacci", "Polpaccio", "Mani", "Mano"):
                    key = f"{key} {lato}"

                desc, grado = _infer_grado_e_descrittore(bb)
                if grado is not None:
                    return f"{key}: {bb}; {desc} (Grado {grado})"
                return f"{key}: {bb}"

            for k in ("limitazioni_funzionali", "segni_clinici"):
                v = obj.get(k)
                if isinstance(v, str) and v.strip():
                    # Se arriva una lista serializzata come stringa, normalizza in righe
                    parsed = _parse_indexed_list_string(v)
                    if parsed and k == "limitazioni_funzionali":
                        obj[k] = "\n".join(parsed[:12])
                    else:
                        obj[k] = _clean_text(v)
            # Gate anti-nest Limitazioni: demash fuori-distretto + dedupe (no wait Pulisci O).
            lim_raw = obj.get("limitazioni_funzionali")
            if isinstance(lim_raw, str) and lim_raw.strip():
                try:
                    from core.soap_output_polish import compatta_limitazioni_funzionali

                    lim2 = compatta_limitazioni_funzionali(lim_raw)
                    if lim2.strip():
                        obj["limitazioni_funzionali"] = lim2
                except Exception:
                    pass

            # Cap alto: le note d'esame devono arrivare complete al sync DS (nodo/TART).
            _OE_CAP = 80
            oe = obj.get("osservazioni_esame")
            if isinstance(oe, str) and oe.strip():
                parsed = _parse_indexed_list_string(oe)
                if parsed:
                    obj["osservazioni_esame"] = parsed[:_OE_CAP]
                else:
                    lines = [x.strip(" -•\t") for x in oe.replace("\r\n", "\n").split("\n")]
                    lines = [x for x in lines if x]
                    # Solo domande operative pure (non reperti con «?» nel testo)
                    _kept: list[str] = []
                    for x in lines:
                        if "pistola massagg" in x.lower():
                            continue
                        if "?" in x and not re.search(
                            r"(?i)\b(tension|dolor|rigid|tart|grado|marcato|lieve|moderato|"
                            r"palpaz|limitaz|restriz|test\s+\w+|dx|sn|destra|sinistra)\b",
                            x,
                        ):
                            continue
                        _kept.append(x)
                    obj["osservazioni_esame"] = _kept[:_OE_CAP]
            elif isinstance(oe, list) and oe:
                cleaned = []
                for x in oe:
                    if isinstance(x, str) and x.strip():
                        v = _clean_text(x)
                        if v:
                            cleaned.append(v)
                obj["osservazioni_esame"] = cleaned[:_OE_CAP] if cleaned else oe

            # Non duplicare osservazioni_esame → segni_clinici: ruoli distinti (palpatorio vs altri reperti)
            soap["objective"] = obj
        except Exception:
            return

    @staticmethod
    def _postprocess_soap_medical_terminology(soap: dict) -> None:
        """Applica correzioni deterministiche su termini medici (errori ASR / placeholder errati) in tutto il SOAP."""

        def _walk_inplace(obj: object) -> None:
            if isinstance(obj, dict):
                for k in list(obj.keys()):
                    v = obj[k]
                    if isinstance(v, str):
                        obj[k] = apply_medical_asr_corrections(v)
                    else:
                        _walk_inplace(v)
            elif isinstance(obj, list):
                for i in range(len(obj)):
                    item = obj[i]
                    if isinstance(item, str):
                        obj[i] = apply_medical_asr_corrections(item)
                    else:
                        _walk_inplace(item)

        try:
            if isinstance(soap, dict):
                _walk_inplace(soap)
        except Exception:
            return
    
    def _estrai_regione_key(self, testo: str) -> str:
        """Riduce una descrizione a una regione anatomica chiave per dedup conservativo."""
        if not isinstance(testo, str):
            return ""
        t = testo.lower()
        mapping = {
            "ginocchio": "ginocchio",
            "anca": "anca",
            "spalla": "spalla",
            "gomito": "gomito",
            "polso": "polso",
            "mano": "mano",
            "caviglia": "caviglia",
            "piede": "piede",
            "achille": "achille",
            "gamba": "gamba",
            "coscia": "coscia",
            "lomb": "lombare",
            "rachide": "rachide",
            "cervic": "cervicale",
            "dors": "dorsale",
            "atm": "atm",
            "mandib": "atm",
        }
        for k, v in mapping.items():
            if k in t:
                return v
        return ""
    
    def _promuovi_codice_icf_da_testo_voce(self, item: dict) -> None:
        """
        Se l'ICF è solo nel testo (es. «Limited range of neck (d710)») ma `codice_icf` è vuoto,
        promuove lo stem in `codice_icf` così WHO/longitudinalità non dipendono dalla sola stringa.
        """
        if not isinstance(item, dict):
            return
        if str(item.get("codice_icf") or "").strip():
            return
        blob = " ".join(
            str(item.get(k) or "")
            for k in (
                "condizione",
                "diagnosis",
                "descrizione_codice",
                "descrizione",
                "motivazione",
            )
        )
        if not blob.strip():
            return
        m = re.search(r"\(\s*([a-z])(\d{2,4}(?:\.\d+)?)\s*\)", blob, re.I)
        if not m:
            m = re.search(r"\b([a-z])(\d{2,4}(?:\.\d+)?)\b", blob, re.I)
        if not m:
            return
        stem = (m.group(1) + m.group(2)).upper()
        if len(re.sub(r"[^0-9]", "", stem)) < 2:
            return
        item["codice_icf"] = stem
        if not str(item.get("codice") or "").strip() or str(item.get("codice")).strip().upper() in (
            "N/A",
            "N/D",
            "—",
        ):
            item["codice"] = stem

    def _codice_rank_dedup(self, codice: dict) -> int:
        """Priorità conservativa per scegliere il codice più utile quando c'è sovrapposizione."""
        if str(codice.get("codice_icf") or "").strip():
            return 1
        raw = str(codice.get("codice_icd11") or codice.get("codice") or "").strip()
        if raw and raw[0].islower() and re.match(r"^[a-z]\d", raw, re.I):
            return 1
        c = raw.upper()
        if c.startswith("MG30"):
            return 5
        if c.startswith("ME84"):
            return 4
        if c.startswith("MA10"):
            return 3
        if c.startswith("B") or c.startswith("D"):
            return 2
        return 1
    
    def _normalizza_e_dedup_codici(self, codici, soap=None):
        """
        Normalizza codici e riduce duplicazioni ICD/ICF:
        - dedup esatti
        - dedup di sovrapposizione per stesso problema_n + stessa regione anatomica
          (tipico caso dolore/rigidità duplicati sullo stesso distretto)
        """
        if not isinstance(codici, list):
            return []
        
        normalizzati = []
        for c in codici:
            if not isinstance(c, dict):
                continue
            item = dict(c)
            if "problema_n" not in item:
                item["problema_n"] = None
            if "tipo" not in item:
                item["tipo"] = "attuale"
            self._promuovi_codice_icf_da_testo_voce(item)
            normalizzati.append(item)

        if isinstance(soap, dict) and normalizzati:
            normalizzati = allinea_problema_n_codici_a_distretti_soap(soap, normalizzati)

        if isinstance(soap, dict) and normalizzati:
            try:
                from core.codici_pipeline import MODE_INFERENZA, normalizza_codici_soap_sessione

                _, normalizzati = normalizza_codici_soap_sessione(
                    soap, normalizzati, mode=MODE_INFERENZA
                )
            except Exception:
                pass
        
        # 1) dedup esatto (codice+tipo+problema_n+condizione)
        seen_exact = set()
        dedup_exact = []
        for c in normalizzati:
            key = (
                str(c.get("codice_icd11") or c.get("codice") or "").strip().upper(),
                str(c.get("tipo") or "").strip().lower(),
                str(c.get("problema_n")),
                str(c.get("condizione") or "").strip().lower(),
            )
            if key in seen_exact:
                continue
            seen_exact.add(key)
            dedup_exact.append(c)
        
        # 2) dedup per sovrapposizione clinica nello stesso problema/distretto
        grouped = {}
        for c in dedup_exact:
            problema_n = c.get("problema_n")
            condizione = str(c.get("condizione") or "")
            regione = self._estrai_regione_key(condizione)
            overlap_key = (problema_n, regione, str(c.get("tipo") or "").lower())
            grouped.setdefault(overlap_key, []).append(c)
        
        finali = []
        for (_, regione, _), items in grouped.items():
            if not regione or len(items) == 1:
                finali.extend(items)
                continue
            # Se i codici sono eterogenei, tienili; se sono sintomatici sovrapposti, tieni il migliore
            prefissi = {
                str(i.get("codice_icd11") or i.get("codice") or "").upper()[:4]
                for i in items
            }
            sintomatici = any(p in {"ME84", "MA10"} for p in prefissi)
            if sintomatici:
                migliore = sorted(
                    items,
                    key=lambda x: (
                        self._codice_rank_dedup(x),
                        1 if x.get("vas_condizione") is not None else 0,
                        len(str(x.get("motivazione") or "")),
                    ),
                    reverse=True,
                )[0]
                finali.append(migliore)
            else:
                finali.extend(items)

        return self._dedup_max_una_riga_per_problema_fonte_famiglia(finali)

    def _norm_fonte_codifica_dedup(self, c: dict) -> str:
        fc = str(c.get("fonte_codifica") or "").strip().lower()
        if fc in ("funzionamento_o_a",):
            return "icf_terapista"
        return fc or "_senza_fonte"

    def _famiglia_codice_riga(self, c: dict) -> str:
        """ICD-11 vs ICF vs OSIICS — per §2d: max una riga per (problema_n, fonte, famiglia)."""
        if str(c.get("codice_osics") or "").strip():
            return "osics"
        if str(c.get("codice_icf") or "").strip():
            return "icf"
        code = str(c.get("codice_icd11") or c.get("codice") or "").strip()
        if not code:
            return "other"
        if code[0].islower() and re.match(r"^[a-z]\d", code, re.I):
            return "icf"
        return "icd"

    def _score_keep_best_row(self, c: dict) -> tuple:
        """Tuple ordinabile: preferisci rank ICD noto, motivazione più lunga, VAS valorizzato."""
        rank = self._codice_rank_dedup(c)
        mot = len(str(c.get("motivazione") or ""))
        vas = 1 if c.get("vas_condizione") is not None else 0
        return (rank, mot, vas)

    def _distretto_key_dedup_icf(self, c: dict) -> str:
        """
        Distretto per §2d su ICF da O: stesso problema_n può avere più ICF se i distretti
        O sono distinti (es. b710 cervicale vs b710 piede). Allineato a
        ``accorpa_codici_sessione`` (max 1 ICF per pn+stem+regione).
        """
        for fld in ("distretto_icf", "regione_anatomica", "localizzazione_distretto"):
            v = str(c.get(fld) or "").strip().lower()
            if v:
                return v
        try:
            from core.codici_pdf_distretto import regione_anatomica_key

            return (regione_anatomica_key(c) or "").strip().lower()
        except Exception:
            return ""

    def _dedup_max_una_riga_per_problema_fonte_famiglia(self, codici):
        """
        Collasso deterministico §2d: al massimo una riga per
        (problema_n, fonte_codifica, famiglia codice[, distretto se ICF da O]).
        Righe senza problema_n non vengono fuse tra loro.
        ICF terapista / funzionamento: il distretto entra nella chiave così non si perde
        un secondo distretto O solo perché condivide ``problema_n`` (mashup assessment).
        """
        if not isinstance(codici, list) or len(codici) < 2:
            return codici
        seq = [c for c in codici if isinstance(c, dict)]
        if len(seq) < 2:
            return codici

        def _key_dedup(c: dict):
            pn = c.get("problema_n")
            fonte = self._norm_fonte_codifica_dedup(c)
            fam = self._famiglia_codice_riga(c)
            dist = ""
            if fam == "icf" and fonte in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
                dist = self._distretto_key_dedup_icf(c)
            return (pn, fonte, fam, dist)

        best = {}
        for c in seq:
            pn = c.get("problema_n")
            if pn is None:
                continue
            key = _key_dedup(c)
            if key not in best or self._score_keep_best_row(c) > self._score_keep_best_row(
                best[key]
            ):
                best[key] = c
        out = []
        seen = set()
        for c in seq:
            pn = c.get("problema_n")
            if pn is None:
                out.append(c)
                continue
            key = _key_dedup(c)
            if key in seen:
                continue
            seen.add(key)
            out.append(best[key])
        return out

    def _generate_content_with_rpc_timeout(self, model, prompt_text: str, timeout_sec: float | None = None):
        """
        Esegue la stessa logica di GenerativeModel.generate_content ma con timeout RPC esplicito
        sul client GAPIC (altrimenti resta ~60s e le analisi evolutive vanno in 504).
        """
        from google.generativeai import client as genai_client
        from google.generativeai.types import generation_types

        t = float(timeout_sec if timeout_sec is not None else self.GEMINI_RPC_TIMEOUT_SEC)
        try:
            request = model._prepare_request(
                contents=prompt_text,
                tools=None,
                tool_config=None,
            )
        except TypeError:
            request = model._prepare_request(contents=prompt_text)
        if model._client is None:
            model._client = genai_client.get_default_generative_client()
        raw = model._client.generate_content(request, timeout=t)
        return generation_types.GenerateContentResponse.from_response(raw)

    def _verifica_endpoint_eea(self) -> bool:
        """
        Verifica che l'elaborazione AI sia configurata per un endpoint nello Spazio Economico Europeo (EEA).
        L'app è preimpostata su regione EU (europe-west3). Legge il progetto da variabili d'ambiente,
        .streamlit/secrets.toml o dalle credenziali Google (gcloud config set project).
        L'operatore deve solo configurare il proprio progetto Google Cloud in regione EU dalla Console.
        """
        import os
        def _get(key_env_1: str, key_env_2: str) -> str:
            v = (os.environ.get(key_env_1) or os.environ.get(key_env_2) or "").strip()
            if v:
                return v
            try:
                if hasattr(st, "secrets"):
                    for k in (key_env_1, key_env_2):
                        try:
                            val = st.secrets.get(k) if hasattr(st.secrets, "get") else st.secrets[k]
                            if val:
                                return str(val).strip()
                        except (KeyError, TypeError, AttributeError):
                            pass
            except Exception:
                pass
            return ""

        location = _get("VERTEX_AI_LOCATION", "GOOGLE_CLOUD_LOCATION").strip().lower()
        if not location:
            location = self.DEFAULT_EEA_LOCATION
        # Accetta anche "europe-west3 (Francoforte)" estraendo il codice regione
        if " " in location or "(" in location:
            location = location.split()[0].split("(")[0].strip()
        if location not in self.EEA_LOCATIONS:
            return False
        project = _get("GOOGLE_CLOUD_PROJECT", "GCP_PROJECT")
        if not project:
            try:
                import google.auth
                _, project = google.auth.default()
                project = (project or "").strip()
            except Exception:
                pass
        return bool(project)
    
    def _check_gemini_availability(self):
        """Verifica se Google Gemini è disponibile"""
        try:
            import google.generativeai as genai
            return True
        except ImportError:
            return False
    
    def _carica_tabella_master_anatomia(self):
        """Carica master anatomia (≈2200 nodi) via cache process-wide."""
        try:
            from core.master_anatomia_cache import get_master_anatomia_df

            base_dir = os.path.dirname(os.path.dirname(__file__))
            df = get_master_anatomia_df(base_dir=base_dir)
            self.master_anatomia_df = df
            if df is None:
                logger.warning("⚠️ Tabella master anatomia non disponibile (cache)")
        except Exception as e:
            logger.error(f"❌ Errore caricamento tabella master: {e}")
            self.master_anatomia_df = None
    
    def _extract_response_text(self, response):
        """
        Estrae il testo dalla risposta Gemini in modo robusto, compatibile con tutte le versioni.
        
        Args:
            response: Oggetto risposta da model.generate_content()
            
        Returns:
            str: Testo estratto dalla risposta, o None se non disponibile
        """
        if not response:
            return None
        
        # Metodo 1: Proprietà text (può sollevare se SAFETY / finish_reason bloccante)
        try:
            if hasattr(response, "text") and response.text:
                return response.text.strip()
        except Exception:
            pass
        
        # Metodo 2: Accesso tramite candidates (fallback per versioni specifiche / response.text bloccato)
        try:
            if hasattr(response, "candidates") and response.candidates:
                if (
                    len(response.candidates) > 0
                    and hasattr(response.candidates[0], "content")
                    and response.candidates[0].content
                    and hasattr(response.candidates[0].content, "parts")
                    and response.candidates[0].content.parts
                ):
                    parts = response.candidates[0].content.parts
                    chunks = []
                    for p in parts:
                        t = getattr(p, "text", None)
                        if t:
                            chunks.append(str(t))
                    if chunks:
                        return "\n".join(chunks).strip()
        except Exception:
            pass
        
        return None

    def _extract_response_meta(self, response) -> dict:
        text = self._extract_response_text(response)
        finish_reason = None
        truncated = False
        output_tokens = None
        cand = None
        try:
            candidates = getattr(response, "candidates", None) if response is not None else None
            if candidates and len(candidates) > 0:
                cand = candidates[0]
        except Exception:
            cand = None
        fr_val = getattr(cand, "finish_reason", None) if cand is not None else None
        fr_name = getattr(fr_val, "name", None)
        if fr_name:
            finish_reason = str(fr_name)
        elif fr_val is not None:
            finish_reason = str(fr_val)
        fr_upper = str(finish_reason or "").upper()
        fr_num = None
        try:
            fr_num = int(fr_val)
        except Exception:
            fr_num = None
        truncated = fr_upper == "MAX_TOKENS" or fr_num == 2
        try:
            usage = getattr(response, "usage_metadata", None)
            if usage is not None:
                tok = getattr(usage, "candidates_token_count", None)
                output_tokens = int(tok) if tok is not None else None
        except Exception:
            output_tokens = None
        return {
            "text": text,
            "finish_reason": finish_reason,
            "truncated": bool(truncated),
            "output_tokens": output_tokens,
        }

    def _log_analisi_response_stats(self, tipo_analisi, response_chars, json_chars, output_tokens, json_parse_ok, duration_ms, modello):
        """
        Log strutturato per analisi statistica risposte Gemini (lunghezza, token, esito parse).
        Scrive su log + file JSONL (data/analisi_response_stats.jsonl) per lettura automatica.
        Usare core.analisi_stats_reader.load_analisi_stats() e get_summary() per percentili.
        """
        output_tokens_val = output_tokens if output_tokens is not None else -1
        json_ok_str = "true" if json_parse_ok is True else ("false" if json_parse_ok is False else "unknown")
        logger.info(
            "ANALISI_STATS tipo=%s response_chars=%d json_chars=%d output_tokens=%s json_parse_ok=%s duration_ms=%d modello=%s",
            tipo_analisi, response_chars, json_chars, output_tokens_val, json_ok_str, duration_ms, modello
        )
        # Scrittura su file JSONL per lettura automatica (script / analisi percentili)
        try:
            from pathlib import Path
            from core.config import Config
            from datetime import datetime
            stats_dir = Path(Config.DB_PATH).parent
            stats_file = stats_dir / "analisi_response_stats.jsonl"
            record = {
                "ts": datetime.utcnow().isoformat() + "Z",
                "tipo": tipo_analisi,
                "response_chars": response_chars,
                "json_chars": json_chars,
                "output_tokens": output_tokens_val if output_tokens_val >= 0 else None,
                "json_parse_ok": json_parse_ok,
                "duration_ms": duration_ms,
                "modello": modello,
            }
            with open(stats_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.debug("Scrittura stats analisi su file non riuscita: %s", e)

    def _normalizza_disfunzione_da_json_radice_gemini(self, d: dict):
        """
        I prompt primo colloquio / evolutivo possono produrre `disfunzioni_somatiche` in **radice** con schema
        diverso da `objective.disfunzioni_somatiche` (es. regione_anatomica, gravita testuale, senza tart).
        Allinea a regione / nodo_specifico / tart.T. Ritorna None se è solo segnaposto da template o voce vuota.
        Solo ``Nome_Nodo`` presenti in tabella master (niente prosa in ``nodo_specifico``).
        """
        if not isinstance(d, dict) or not d:
            return None

        def _clean(x) -> str:
            if x is None:
                return ""
            return str(x).strip()

        placeholder_frasi = {
            "",
            "n/a",
            "na",
            "regione anatomica",
            "tipo disfunzione",
            "descrizione dettagliata",
            "lieve/moderata/severa",
            "lieve/moderato/forte",
            "articolare/miofasciale/fasciale",
        }

        def _is_placeholder(s: str) -> bool:
            t = _clean(s).lower()
            return not t or t in placeholder_frasi or t.startswith("regione anatomica")

        out = dict(d)
        reg = _clean(out.get("regione"))
        if not reg:
            reg = _clean(out.get("regione_anatomica"))
        if reg and not _is_placeholder(reg):
            out["regione"] = reg
        elif _is_placeholder(reg):
            out["regione"] = ""
            reg = ""

        raw_nodo = _clean(out.get("nodo_specifico") or out.get("nodo"))
        desc = _clean(out.get("descrizione") or out.get("motivazione"))
        tipo = _clean(out.get("tipo_disfunzione") or out.get("tipo"))
        try:
            from core.regione_anatomica_ancora_master import (
                ancora_nodo_da_regione_anatomica,
                modulo_biomeccanico_per_nodo_ancora,
                sembra_testo_clinico_lungo,
            )
        except Exception:
            ancora_nodo_da_regione_anatomica = lambda *a, **k: None  # type: ignore
            modulo_biomeccanico_per_nodo_ancora = lambda *a, **k: None  # type: ignore
            sembra_testo_clinico_lungo = lambda s: False  # type: ignore

        ctx_anchor = " ".join(x for x in (desc, raw_nodo, reg) if x)
        anchor = ancora_nodo_da_regione_anatomica(reg, ctx_anchor) if reg else None
        use_anchor = bool(
            anchor
            and (
                not raw_nodo
                or _is_placeholder(raw_nodo)
                or sembra_testo_clinico_lungo(raw_nodo)
            )
        )
        if use_anchor and anchor:
            out["nodo_specifico"] = anchor
            modu = modulo_biomeccanico_per_nodo_ancora(anchor)
            if modu:
                out["modulo_ptf"] = modu
            note_parts = []
            if raw_nodo and raw_nodo != anchor and not _is_placeholder(raw_nodo):
                note_parts.append(raw_nodo)
            if desc and not _is_placeholder(desc):
                note_parts.append(desc)
            merged = " | ".join(note_parts)
            prior = _clean(out.get("note"))
            if prior and merged and prior not in merged:
                merged = f"{prior} | {merged}"
            elif prior and not merged:
                merged = prior
            if merged:
                out["note"] = merged[:900]
            nodo = anchor
        elif not raw_nodo or _is_placeholder(raw_nodo):
            if desc and not _is_placeholder(desc):
                chunk = desc[:900]
                prior = _clean(out.get("note"))
                if prior and chunk and chunk not in prior:
                    out["note"] = f"{prior} | {chunk}".strip(" |")[:900]
                elif prior:
                    out["note"] = prior
                else:
                    out["note"] = chunk
                out.pop("nodo_specifico", None)
                nodo = ""
            elif tipo and not _is_placeholder(tipo):
                chunk = tipo[:400]
                prior = _clean(out.get("note"))
                if prior and chunk and chunk not in prior:
                    out["note"] = f"{prior} | {chunk}".strip(" |")[:900]
                elif prior:
                    out["note"] = prior
                else:
                    out["note"] = chunk
                out.pop("nodo_specifico", None)
                nodo = ""
            else:
                out.pop("nodo_specifico", None)
                nodo = ""
        else:
            out["nodo_specifico"] = raw_nodo
            nodo = raw_nodo

        tart_in = out.get("tart")
        if isinstance(tart_in, dict) and any(
            tart_in.get(k) not in (None, "", 0) for k in ("T", "A", "R", "Tenderness")
        ):
            try:
                t = max(0, min(3, int(tart_in.get("T", 0) or 0)))
                a = max(0, min(3, int(tart_in.get("A", 0) or 0)))
                r = max(0, min(3, int(tart_in.get("R", 0) or 0)))
                te = max(0, min(3, int(tart_in.get("Tenderness", 0) or 0)))
                out["tart"] = {"T": t, "A": a, "R": r, "Tenderness": te}
            except (TypeError, ValueError):
                out["tart"] = {"T": 0, "A": 0, "R": 0, "Tenderness": 0}
        else:
            t_val = 0
            g = out.get("gravita") or out.get("gravita_disfunzione")
            if isinstance(g, (int, float)) and not isinstance(g, bool):
                try:
                    t_val = max(0, min(3, int(g)))
                except (TypeError, ValueError):
                    t_val = 0
            elif isinstance(g, str) and g.strip():
                gl = g.strip().lower()
                if any(x in gl for x in ("sever", "marc", "grave", "blocc")):
                    t_val = 3
                elif "moder" in gl:
                    t_val = 2
                elif "lieve" in gl:
                    t_val = 1
            try:
                inten = int(out.get("intensita") or 0)
                if 1 <= inten <= 3:
                    t_val = max(t_val, inten)
                elif inten >= 7:
                    t_val = max(t_val, 3)
                elif inten >= 4:
                    t_val = max(t_val, 2)
                elif inten >= 1:
                    t_val = max(t_val, 1)
            except (TypeError, ValueError):
                pass
            out["tart"] = {"T": t_val, "A": 0, "R": 0, "Tenderness": 0}

        t_final = int(out["tart"].get("T", 0) or 0)
        reg_out = _clean(out.get("regione"))
        nodo_out = _clean(out.get("nodo_specifico"))
        note = _clean(out.get("note"))
        if not note:
            note = _clean(out.get("descrizione") or out.get("motivazione"))
        if _is_placeholder(note):
            note = ""

        has_icd = bool(_clean(out.get("codice_icd")) or _clean(out.get("codice_icf")))
        if (
            not reg_out
            and not nodo_out
            and t_final == 0
            and not note
            and not has_icd
        ):
            return None
        # Rilevazioni strutturate: ancoraggio alla tabella master (stretto poi correlazione progressiva).
        dfm = getattr(self, "master_anatomia_df", None)
        if sembra_testo_clinico_lungo(nodo_out or ""):
            return None
        if dfm is not None and not getattr(dfm, "empty", True):
            if not nodo_out:
                return None
            ufficiale = risolvi_nome_nodo_master_progressivo(nodo_out, dfm)
            if not ufficiale:
                return None
            out["nodo_specifico"] = ufficiale
        elif not nodo_out:
            return None
        try:
            from core.ds_da_note_esame import marca_ds_gemini_come_anamnesi_colloquio

            return marca_ds_gemini_come_anamnesi_colloquio(out)
        except Exception:
            return out

    def _postprocess_ds_politica_anamnesi_colloquio(self, soap: dict) -> None:
        """DS da Gemini → Sospetta (Anamnestica) + origine anamnesi_colloquio."""
        try:
            from core.ds_da_note_esame import applica_politica_ds_gemini_anamnesi_in_soap

            applica_politica_ds_gemini_anamnesi_in_soap(soap)
        except Exception as e:
            logger.debug("Politica DS anamnesi colloquio skip: %s", e)

    def _merge_root_disfunzioni_into_soap(self, soap, risultato, *, skip_if_o_locked: bool = False):
        """
        Il payload Gemini espone `disfunzioni_somatiche` alla radice del JSON accanto ad `analisi_soap`.
        DB e dashboard leggono `analisi_soap.objective.disfunzioni_somatiche`; senza merge il KPI DS resta a 0.
        """
        if skip_if_o_locked:
            return soap
        if not isinstance(soap, dict) or not isinstance(risultato, dict):
            return soap
        raw = risultato.get("disfunzioni_somatiche")
        if raw is None:
            return soap
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return soap
        if not isinstance(raw, list):
            return soap
        root_ds = []
        for x in raw:
            if not isinstance(x, dict):
                continue
            norm = self._normalizza_disfunzione_da_json_radice_gemini(x)
            if norm is not None:
                root_ds.append(norm)
        if not root_ds:
            return soap
        objective = soap.get("objective")
        if objective is None:
            objective = soap.get("obiettivo")
        if isinstance(objective, str):
            try:
                objective = json.loads(objective)
            except (json.JSONDecodeError, TypeError):
                objective = {}
        if not isinstance(objective, dict):
            objective = {}
        existing = objective.get("disfunzioni_somatiche")
        if isinstance(existing, str):
            try:
                existing = json.loads(existing)
            except (json.JSONDecodeError, TypeError):
                existing = []
        if not isinstance(existing, list):
            existing = []
        existing_ds = [x for x in existing if isinstance(x, dict)]
        objective["disfunzioni_somatiche"] = self._merge_disfunzioni_soap_senza_duplicati(
            existing_ds, root_ds, self.master_anatomia_df
        )
        soap["objective"] = objective
        return soap

    def _merge_root_trigger_points_into_soap(self, soap, risultato):
        """Come le DS in radice: alcuni payload leggeri espongono `trigger_points` fuori da `analisi_soap`."""
        if not isinstance(soap, dict) or not isinstance(risultato, dict):
            return soap
        raw = risultato.get("trigger_points")
        if raw is None:
            return soap
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                return soap
        if not isinstance(raw, list) or not raw:
            return soap
        tps = [x for x in raw if isinstance(x, dict)]
        if not tps:
            return soap
        objective = soap.get("objective")
        if objective is None:
            objective = soap.get("obiettivo")
        if isinstance(objective, str):
            try:
                objective = json.loads(objective)
            except (json.JSONDecodeError, TypeError):
                objective = {}
        if not isinstance(objective, dict):
            objective = {}
        existing = objective.get("trigger_points")
        if isinstance(existing, str):
            try:
                existing = json.loads(existing)
            except (json.JSONDecodeError, TypeError):
                existing = []
        if not isinstance(existing, list):
            existing = []
        ex = [x for x in existing if isinstance(x, dict)]
        seen = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in ex}
        for x in tps:
            key = json.dumps(x, sort_keys=True, ensure_ascii=False)
            if key not in seen:
                ex.append(x)
                seen.add(key)
        objective["trigger_points"] = ex
        soap["objective"] = objective
        return soap

    @staticmethod
    def _estrai_classificazione_da_risultato(risultato, modalita_classificazione: str) -> list:
        if not isinstance(risultato, dict):
            return []
        if (modalita_classificazione or "standard").strip().lower() == "sportiva":
            raw = (
                risultato.get("classificazione_osics")
                or risultato.get("codici_icd")
                or risultato.get("classificazione_icd")
            )
        else:
            raw = risultato.get("classificazione_icd") or risultato.get("codici_icd")
        return raw if isinstance(raw, list) else []

    def _gemini_classificazione_icd_supplement(
        self,
        *,
        modello_compatibile: str,
        generation_config: dict,
        testo_per_soap: str,
        soap: dict,
        modalita_classificazione: str,
        timeout_seconds: float,
        contesto_codifica_supplementare: str = "",
    ):
        """
        Passata di recupero se il JSON leggero ha SOAP/DS ma `classificazione_icd` vuota.
        Returns (response, dict_parsed, ok) — ok True solo se almeno una voce classificazione.
        """
        import google.generativeai as genai

        if (modalita_classificazione or "standard").strip().lower() == "sportiva":
            return None, {}, False

        body = (testo_per_soap or "").strip()
        if len(body) > 18000:
            body = body[:18000] + "\n…[testo troncato]…"

        prob = []
        ass = (soap or {}).get("assessment") if isinstance(soap, dict) else {}
        if isinstance(ass, dict):
            prob = ass.get("problemi_clinici") or []
        prob_txt = ""
        if isinstance(prob, list) and prob:
            try:
                import json as _json

                prob_txt = _json.dumps(prob[:8], ensure_ascii=False, indent=2)
            except Exception:
                prob_txt = str(prob)[:2000]

        extra_ctx = (contesto_codifica_supplementare or "").strip()
        if len(extra_ctx) > 8000:
            extra_ctx = extra_ctx[:8000] + "\n…"

        classificazione_section = self._costruisci_sezione_classificazione(modalita_classificazione)

        prompt = f"""{self.SYSTEM_INSTRUCTIONS}

**COMPITO — SOLO CLASSIFICAZIONE ICD/ICF (recupero):** la SOAP è già compilata. Devi restituire **solo** un oggetto JSON con la chiave **`classificazione_icd`** (array **non vuoto**, minimo 3 voci, massimo 10).

Usa `assessment.problemi_clinici` e l'estratto clinico. Per ogni problema attuale (`tipo`: attuale) almeno **una** riga ICD o ICF con `fonte_codifica` e `sezione_ui` = `codici_soap`. Se in Obiettivo ci sono limitazioni/ROM osservate, aggiungi almeno una riga **`icf_terapista`**.

**Problemi clinici già in SOAP:**
```json
{prob_txt or "[]"}
```

**Contesto aggiuntivo:**
{extra_ctx or "(nessuno)"}

**Estratto clinico Step 1:**
---
{body}
---

**Schema (obbligatorio):**
{classificazione_section}

Risposta: **solo** JSON valido con `classificazione_icd` popolato. Vietato restituire array vuoto.
"""
        model = genai.GenerativeModel(
            model_name=modello_compatibile,
            generation_config=generation_config,
        )
        response = self._generate_content_with_rpc_timeout(model, prompt, timeout_seconds)
        txt = self._extract_response_text(response)
        if not txt:
            return response, {}, False
        txt = str(txt).strip()
        txt = re.sub(r"```json\s*", "", txt)
        txt = re.sub(r"```\s*", "", txt)
        start = txt.find("{")
        end = txt.rfind("}") + 1
        if start == -1 or end <= start:
            return response, {}, False
        try:
            data, _rec = parse_json_llm_response(txt[start:end])
        except json.JSONDecodeError:
            return response, {}, False
        if not isinstance(data, dict):
            return response, {}, False
        # Truncated ICD array: keep attested codes (merge helper = identity on single).
        try:
            from core.continue_partial_structured import merge_partial_icd_list

            raw_icd = self._estrai_classificazione_da_risultato(
                data, modalita_classificazione
            )
            if raw_icd:
                key = (
                    "classificazione_osics"
                    if (modalita_classificazione or "").strip().lower() == "sportiva"
                    else "classificazione_icd"
                )
                data[key] = merge_partial_icd_list([], raw_icd)
                data["_continue_partial_icd_kept"] = True
        except Exception:
            pass
        ok = bool(self._estrai_classificazione_da_risultato(data, modalita_classificazione))
        return response, data, ok

    def _gemini_classificazione_ds_tp_da_estratto(
        self,
        *,
        modello_compatibile: str,
        generation_config: dict,
        testo_per_soap: str,
        modalita_classificazione: str,
        timeout_seconds: float,
        verifica_sintomi_profonda: bool = False,
        bozza_soap=None,
        bozza_codici=None,
        focus_problema_n=None,
        include_evolutivo_block: bool = False,
        storia_sintetica_evolutiva: str = "",
        is_primo_colloquio: bool = True,
        contesto_codifica_supplementare: str = "",
    ):
        """
        Seconda passata compatta: solo classificazione + DS/TP in JSON (il corpo SOAP è già compilato da Step 1).

        `contesto_codifica_supplementare` replica (in forma compatta) anchor/cronologia/master/apprendimenti
        del prompt Step 2 completo, per non penalizzare la scelta ICD quando si usa questa via.

        Returns:
            (response, dict_parsed, json_ok) — `json_ok` False se niente testo o JSON non recuperabile.
        """
        import google.generativeai as genai

        body = (testo_per_soap or "").strip()
        try:
            body_cap = int(getattr(Config, "STEP2_LIGHT_BODY_MAX_CHARS", 18000) or 18000)
        except Exception:
            body_cap = 18000
        if body_cap > 0 and len(body) > body_cap:
            body = body[:body_cap] + "\n…[testo troncato]…"

        extra_ctx = (contesto_codifica_supplementare or "").strip()
        try:
            ctx_cap = int(getattr(Config, "STEP2_LIGHT_SUPPLEMENT_MAX_CHARS", 8000) or 8000)
        except Exception:
            ctx_cap = 8000
        if ctx_cap > 0 and len(extra_ctx) > ctx_cap:
            extra_ctx = extra_ctx[:ctx_cap] + "\n…[contesto troncato]…"
        blocco_contesto = ""
        if extra_ctx:
            blocco_contesto = (
                "**CONTESTO aggiuntivo (continuità terminologica, sedute precedenti, repository; "
                "non sostituisce l’estratto sotto):**\n"
                f"{extra_ctx}\n\n"
            )

        classificazione_section = self._costruisci_sezione_classificazione(modalita_classificazione)
        ev_extra_keys = ""
        if include_evolutivo_block:
            if is_primo_colloquio:
                trend_hint = 'Per `analisi_evolutiva.trend_evolutivo` usa "N/A - Primo colloquio" se non diversamente indicato nel testo.'
            else:
                trend_hint = (
                    "In `analisi_evolutiva`, valuta `trend_evolutivo` (miglioramento, peggioramento, stabile, non valutabile) "
                    "confrontando il colloquio con la sintesi delle sedute precedenti se utile."
                )
            ev_extra_keys = """

Includi nell'oggetto JSON anche:
- `analisi_evolutiva`: oggetto con `trend_evolutivo` (stringa) e opzionale `confronto_sintomatologia`;
- `metriche_vitali`: array (solo valori espliciti nel testo; altrimenti `[]`).
"""
            ev_ctx = (storia_sintetica_evolutiva or "").strip()
            if len(ev_ctx) > 4500:
                ev_ctx = ev_ctx[:4500] + "…"
            storia_blocco = (
                f"\n\n**Sintesi sedute precedenti (contesto evolutivo):**\n{ev_ctx}\n" if ev_ctx else ""
            )
        else:
            trend_hint = ""
            storia_blocco = ""

        prompt = f"""{self.SYSTEM_INSTRUCTIONS}

**COMPITO — SOLO CODIFICA (passaggio leggero):** il referto SOAP (S/O/A/P) è **già** compilato deterministicamente dall'estratto clinico Step 1. **Non** riscrivere né inventare testi SOAP.

{blocco_contesto}
Dal **testo sotto** estrai **solo** un oggetto JSON con:
- la classificazione secondo la modalità (schema sotto);
- `"disfunzioni_somatiche"`: array alla **radice** (stesso significato clinico che in `objective.disfunzioni_somatiche`: `regione_anatomica`, `nodo_specifico` coerente con il master PTF se noto, `intensita` 1–10, `tipo_alterazione`, `tart` opzionale). **Solo** evidenze nel testo; altrimenti `[]`;
- `"trigger_points"`: array alla radice se menzionati in modo esplicito; altrimenti `[]`{ev_extra_keys}
- **`soap_narrativa_supplement` (facoltativo ma consigliato):** oggetto con **solo** testi clinici **ancorati al testo** (reperti in seduta, giudizi sintetici, piano esplicito). **Non** riscrivere il Soggettivo né duplicare l'anamnesi già coperta da Step 1. Se nel testo compaiono palpazione, test, postura, ROM, prescrizioni del terapista, struttura così (altrimenti ometti la chiave o usa stringhe/array vuoti):
```json
"soap_narrativa_supplement": {{
  "objective": {{
    "segni_clinici": "prosa breve: postura globale, ispezione, sintesi test (solo se citati)",
    "limitazioni_funzionali": "ROM/test osservati dal terapista, oppure stringa vuota",
    "osservazioni_esame": ["bullet palpatori: distretto + lato + gravità, una riga per voce"],
    "fattori_rischio": "solo fattori clinici espliciti nel testo (non demografici); VIETATO eta del paziente / soglie eta — gestite da anagrafica; altrimenti \"\""
  }},
  "assessment": {{
    "ipotesi_diagnostiche": ["ipotesi 1", "ipotesi 2"],
    "osservazioni_specifiche": [],
    "osservazioni_generiche": ["commenti valutativi sintetici se nel testo"],
    "categorizzazione_sintomi": {{ "risolti": [], "persistenti": [], "nuovi": [] }},
    "problemi_clinici": []
  }},
  "plan": {{
    "raccomandazioni_immediate": ["solo indicazioni esplicite del terapista"],
    "terapie_prescritte": ["terapie/manovre prescritte se dette chiaramente"],
    "monitoraggio": "follow-up se detto, altrimenti stringa vuota",
    "esami_consigliati": []
  }}
}}
```
Usa **solo** quanto supportato dal testo; niente inventato. Se non c’è materiale per un campo, stringa vuota o `[]`.

{trend_hint}

**ESTRATTO CLINICO (Step 1):**
---
{body}
---
{storia_blocco}

**Schema classificazione (obbligatorio):**
{classificazione_section}

Vincoli: rispetta le REGOLE CORE su `fonte_codifica` e `sezione_ui` = `codici_soap`. Non inventare distretti assenti. **`classificazione_icd` OBBLIGATORIA e non vuota** (minimo 3, massimo 10 voci in modalità standard) o `classificazione_osics` in modalità sportiva. L'altra lista deve essere `[]`. **Vietato** omettere la classificazione: se mancano evidenze, codifica almeno i problemi attuali da S con ICD/ICF coerenti.

Risposta: **solo** JSON valido, niente testo fuori dal JSON.
"""
        if verifica_sintomi_profonda:
            prompt += self._append_prompt_verifica_sintomi_profonda(
                bozza_soap if isinstance(bozza_soap, dict) else None,
                bozza_codici if isinstance(bozza_codici, list) else None,
                modalita_classificazione,
                focus_problema_n=focus_problema_n,
            )

        model = genai.GenerativeModel(
            model_name=modello_compatibile,
            generation_config=generation_config,
        )
        response = self._generate_content_with_rpc_timeout(model, prompt, timeout_seconds)
        txt = self._extract_response_text(response)
        if not txt:
            return response, {}, False
        txt = str(txt).strip()
        txt = re.sub(r"```json\s*", "", txt)
        txt = re.sub(r"```\s*", "", txt)
        start = txt.find("{")
        end = txt.rfind("}") + 1
        if start == -1 or end <= start:
            return response, {}, False
        json_str = txt[start:end]
        try:
            data, _rec = parse_json_llm_response(json_str)
        except json.JSONDecodeError:
            return response, {}, False
        if not isinstance(data, dict):
            return response, {}, False
        # Dict vuoto = JSON valido ma senza chiavi: usiamo comunque la SOAP precompilata da Step 1.
        return response, data, True

    def _postprocess_ds_risoluzione_progressiva_master(self, soap: dict) -> None:
        """
        Allinea ogni `nodo_specifico` delle DS al miglior `Nome_Nodo` in tabella master (match stretto + fallback token),
        poi deduplica per nodo come nel merge SOAP.
        """
        if not isinstance(soap, dict):
            return
        dfm = getattr(self, "master_anatomia_df", None)
        if dfm is None or getattr(dfm, "empty", True):
            return
        try:
            from core.regione_anatomica_ancora_master import sembra_testo_clinico_lungo
        except Exception:
            def sembra_testo_clinico_lungo(s):  # type: ignore
                return len((s or "").strip()) > 72

        obj = soap.get("objective") or soap.get("obiettivo")
        if isinstance(obj, str):
            try:
                obj = json.loads(obj)
            except (json.JSONDecodeError, TypeError):
                obj = {}
        if not isinstance(obj, dict):
            return
        ds_list = obj.get("disfunzioni_somatiche")
        if not isinstance(ds_list, list) or not ds_list:
            return
        fixed: list = []
        for ds in ds_list:
            if not isinstance(ds, dict):
                continue
            row = dict(ds)
            n = str(row.get("nodo_specifico") or row.get("nodo") or "").strip()
            if n and not sembra_testo_clinico_lungo(n):
                r = risolvi_nome_nodo_master_progressivo(n, dfm)
                if r:
                    row["nodo_specifico"] = r
                    row["nodo"] = r
            fixed.append(row)
        obj["disfunzioni_somatiche"] = self._merge_disfunzioni_soap_senza_duplicati(
            fixed, [], dfm
        )
        soap["objective"] = obj

    def _postprocess_gemini_evolutiva_risultato(self, risultato, paziente_id, colloquio_id_corrente):
        """Dopo json.loads del payload evolutivo: normalizza SOAP assessment/PHS e salva metriche vitali."""
        if "analisi_soap" not in risultato:
            metriche_vitali = risultato.get("metriche_vitali", [])
            if metriche_vitali and isinstance(metriche_vitali, list):
                self._salva_metriche_estratte(metriche_vitali, paziente_id, colloquio_id_corrente)
            return
        soap = risultato.get("analisi_soap", {})
        if isinstance(soap, str):
            try:
                soap = json.loads(soap)
            except (json.JSONDecodeError, TypeError):
                soap = {}
        elif not isinstance(soap, dict):
            soap = {}
        if isinstance(soap, dict) and "assessment" in soap:
            assessment = soap.get("assessment", {})
            if isinstance(assessment, str):
                try:
                    assessment = json.loads(assessment)
                except (json.JSONDecodeError, TypeError):
                    assessment = {}
            elif not isinstance(assessment, dict):
                assessment = {}
            if isinstance(assessment, dict):
                if "vas_medio" in assessment and "vah" not in assessment:
                    assessment["vah"] = assessment["vas_medio"]
                codici = risultato.get("codici_icd") or risultato.get("classificazione_icd") or []
                if isinstance(codici, list) and codici:
                    from core.metriche_vas_scc import calc_vas_medio_attuali

                    media_vas = calc_vas_medio_attuali(codici)
                    if media_vas is not None:
                        assessment["vas_medio"] = media_vas
                soap["assessment"] = assessment
        self._normalizza_monitoraggio_generico(soap)
        # Medical Clinical Scribe: riduci rumore ASR in O
        if isinstance(soap, dict):
            self._postprocess_objective_clinical_scribe(soap)
            self._postprocess_soap_medical_terminology(soap)
        risultato["analisi_soap"] = soap
        metriche_vitali = risultato.get("metriche_vitali", [])
        if metriche_vitali and isinstance(metriche_vitali, list):
            self._salva_metriche_estratte(metriche_vitali, paziente_id, colloquio_id_corrente)

    def _get_compatible_model(self, api_key, preferred_model="gemini-2.5-flash", solo_scelta_utente: bool = False):
        """
        Restituisce il modello compatibile, prova prima quello preferito poi fallback.
        Se solo_scelta_utente=True, prova solo varianti del modello scelto in UI (nessun salto a 3.0/1.5),
        più — se flash-lite è 404/unavailable — catena AC-148 (2.5-flash, poi 3.5.* se anche 2.5 morto).
        """
        from core.gemini_model_prefs import (
            is_gemini_model_unavailable_error,
            unavailable_model_fallback,
            unavailable_model_fallback_chain,
        )

        base = (preferred_model or "").replace("models/", "").strip()
        unavailable_fb = unavailable_model_fallback(base or preferred_model)
        unavailable_chain = unavailable_model_fallback_chain(base or preferred_model)
        if solo_scelta_utente and base:
            models_to_try = []
            for m in (preferred_model, f"models/{base}", f"{base}-001", f"models/{base}-001"):
                if m and m not in models_to_try:
                    models_to_try.append(m)
            # AC-148: lite 404 → 2.5-flash, poi catena se anche 2.5 unavailable
            for fb in unavailable_chain:
                for m in (fb, f"models/{fb}", f"{fb}-001", f"models/{fb}-001"):
                    if m and m not in models_to_try:
                        models_to_try.append(m)
        else:
            models_to_try = [
                preferred_model,
                "models/gemini-3.0-flash",
                "gemini-3.0-flash-001",
                "gemini-2.5-flash",
                "models/gemini-2.5-flash",
                "gemini-2.5-flash-001",
                "gemini-1.5-flash",
                "models/gemini-1.5-flash",
                "gemini-pro",
                "models/gemini-pro",
            ]
            insert_at = 1
            for fb in unavailable_chain:
                for m in (fb, f"models/{fb}"):
                    if m and m not in models_to_try:
                        models_to_try.insert(insert_at, m)
                        insert_at += 1
        # ⚠️ RIMOSSO: gemini-2.0-flash (dismesso il 31/03/2026 per policy Google)

        # Configura API una sola volta
        genai.configure(api_key=api_key)

        saw_unavailable_preferred = False
        for model_name in models_to_try:
            try:
                # Test più robusto del modello
                model = genai.GenerativeModel(model_name)
                # Usa un prompt più completo per il test
                t0 = time.perf_counter()
                test_response = model.generate_content("Rispondi solo con 'OK'")
                probe_ms = int((time.perf_counter() - t0) * 1000)

                # Gestione risposta più robusta per compatibilità con tutte le versioni
                response_text = self._extract_response_text(test_response)

                if self.colloquio_model and getattr(self.colloquio_model, "db", None):
                    try:
                        from core.gemini_audit_helper import log_gemini_generate_content_audit

                        log_gemini_generate_content_audit(
                            self.colloquio_model.db,
                            test_response,
                            model_name,
                            "model_compatibility_probe",
                            successo=bool(response_text),
                            tempo_ms=probe_ms,
                        )
                    except Exception:
                        pass

                if response_text:
                    _emit_analisi_progress(
                        f"✅ Modello selezionato: {model_name}", level="success"
                    )
                    logger.info(f"✅ Modello Gemini selezionato: {model_name} (risposta test: '{response_text}')")
                    return model_name
                else:
                    # Risposta vuota o struttura non riconosciuta
                    logger.warning(f"⚠️ Modello {model_name} ha restituito risposta vuota o struttura non riconosciuta")
                    continue

            except Exception as e:
                # Log errore dettagliato per debugging
                error_msg = str(e)
                error_type = type(e).__name__
                mn_base = str(model_name or "").replace("models/", "").strip().lower()
                pref_base = base.lower()
                if is_gemini_model_unavailable_error(e) and (
                    mn_base == pref_base or mn_base.startswith(pref_base)
                ):
                    saw_unavailable_preferred = True

                if (
                    model_name == preferred_model
                    or "3.0" in model_name
                    or "2.5" in model_name
                    or "3.5" in model_name
                    or "3.8" in model_name
                ):
                    logger.warning(f"⚠️ Modello {model_name} non disponibile: [{error_type}] {error_msg}")
                    # Mostra errore più dettagliato per Gemini 3.0
                    if "3.0" in model_name:
                        logger.warning(f"🔍 Debug Gemini 3.0: Verifica che l'API key abbia accesso a Gemini 3.0 e che il modello sia disponibile nella tua regione")
                continue

        # Preferito unavailable: non ripresentare lite; non restituire un id già fallito in probe.
        # Se la catena è stata tutta tentata senza successo, ultimo resort = primo della catena
        # (meglio di re-usare lite) — la generate riproverà e fallirà loud.
        if saw_unavailable_preferred and unavailable_chain:
            last = unavailable_fb or unavailable_chain[0]
            logger.warning(
                "⚠️ Preferito %s unavailable/404 — nessun probe OK nella catena %s; "
                "ultimo resort %s (flash-lite resta preferito quando disponibile)",
                preferred_model,
                unavailable_chain,
                last,
            )
            _emit_analisi_progress(
                f"⚠️ Modello {preferred_model} non disponibile — tentativo {last}",
                level="warning",
            )
            return last

        # Se nessun modello funziona, usa il preferito e spera per il meglio
        logger.warning(f"⚠️ Nessun modello testato funziona, usando {preferred_model} come fallback")
        _emit_analisi_progress(
            f"⚠️ Usando modello {preferred_model} (compatibilità non verificata)",
            level="warning",
        )
        return preferred_model

    def _intelligente_explicit_cache_user_text(self) -> str:
        nota = (
            "**Nota:** ogni voce in `classificazione_icd` deve avere **`sezione_ui` = `codici_soap`** "
            "e **`fonte_codifica`** come REGOLE CORE **§2a** (binario S vs O): `motivazione` e testo EN "
            "devono attenersi **solo** alla fonte scelta — niente ICD `sintomi_anamnesi` giustificato da palpazione/test in O.\n\n"
        )
        osiics = """IMPORTANTE - CODICI OSIICS (solo in modalità sportiva):
- OSIICS per infortuni sportivi: formato "OSIICS-X.XX.XX" (es: HMT, HMY, HNCA)
- Usa codici REALI dal sistema OSIICS 16.0
- Mappa body_part alle regioni anatomiche appropriate
- Identifica injury_type corretto (Muscle injury, Nerve injury, Bone injury, Joint injury, Other)

"""
        return (
            self.PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE
            + "\n"
            + self.PROMPT_SOAP_SUBJECTIVE_SINTESI
            + "\n"
            + self.PROMPT_SOAP_OBJECTIVE_CLINICAL_SCRIBE
            + "\n"
            + self.PROMPT_SOAP_ASSESSMENT_CLINICAL_SCRIBE
            + "\n"
            + self.PROMPT_SOAP_PLAN_CLINICAL_SCRIBE
            + "\n"
            + nota
            + osiics
            + "RISPOSTA RICHIESTA (SOLO JSON):\n"
            + _INTELLIGENTE_JSON_SOAP_TEMPLATE_CHUNK
        )

    def _intelligente_prompt_suffix_dynamic(self, classificazione_section: str) -> str:
        return f"""{classificazione_section}
}}

{self.PROMPT_PIANO_CHECKLIST_COMPATTA}

REGOLE IMPORTANTI:
- Analizza il CONTESTO completo, non solo parole chiave isolate
- Considera cronologia eventi, gravità sintomi, impatto funzionalità
- Usa codici ICD-11/ICF reali; traduzione EN per WHO secondo `fonte_codifica` (vedi blocco unificato sopra)
- Minimo 3, massimo 10 voci in `classificazione_icd` (tutte `sezione_ui` = `codici_soap`); il conteggio può includere righe **`icf_terapista`** da **O** (§2e) insieme a ICD/ICF da **S**
- Priorità a condizioni che impattano il paziente; dolore cronico: preferisci MG30.x ove appropriato
- **Vietato** dedurre terapie o numero sedute da tabelle sintomo→trattamento: **solo** quanto il terapista dice nel transcript
- **Piano (recap):** come § PLAN + checklist; se non esplicito → array vuoti, `numero_sedute` 0, monitoraggio «da definire con il terapista»
- SOLO JSON valido, niente altro testo prima o dopo
"""

    @staticmethod
    def _normalize_model_resource_name(model_name: str) -> str:
        m = (model_name or "").strip()
        if not m.startswith("models/"):
            return f"models/{m.replace('models/', '')}"
        return m

    @staticmethod
    def _model_supports_context_caching(model_name: str) -> bool:
        """Gemma su Gemini API (v1beta list) non espone createCachedContent: evitiamo chiamate inutili."""
        base = (model_name or "").replace("models/", "").lower()
        return not base.startswith("gemma-")

    def _system_instructions_for_prompt(
        self, cache_body: str = "", *, extra_context: str = ""
    ) -> str:
        """SYSTEM: Medical Scribe corto + schema sul path browser; altrimenti full."""
        try:
            from core.soap_browser_path import (
                browser_system_instruction,
                soap_browser_path_enabled,
            )

            if soap_browser_path_enabled():
                return browser_system_instruction(extra_context=extra_context or "")
        except Exception:
            pass
        return self.SYSTEM_INSTRUCTIONS

    def _run_phased_browser_soap(
        self,
        *,
        api_key: str,
        modello_compatibile: str,
        testo_trascrizione: str,
        contiene_note_operatore: bool = False,
        storico_paziente: str = "",
        max_output_tokens: int | None = None,
        timeout_seconds: float = 120.0,
    ) -> dict:
        """SOAP browser via pipeline phased S→O→ICD→A→P (merge continue-partial)."""
        from core.soap_browser_path import browser_max_output_tokens
        from core.soap_phased_pipeline import (
            make_gemini_phase_caller,
            phase_o_ok,
            phase_s_ok,
            run_phased_soap,
        )

        t0 = time.perf_counter()
        out_cap = int(max_output_tokens or browser_max_output_tokens() or 6144)
        # Per-fase: budget più stretto del monolite (una sezione per call).
        phase_cap = max(3072, min(out_cap, 6144))

        def _on_phase(phase: str) -> None:
            labels = {
                "s": "Fase S (soggettivo)…",
                "o": "Fase O (obiettivo)…",
                "icd": "Fase codici (da S+O)…",
                "a": "Fase A (assessment)…",
                "p": "Fase P (plan)…",
            }
            msg = labels.get((phase or "").lower(), f"Fase {phase}…")
            try:
                _emit_analisi_progress(msg, level="info")
            except Exception:
                pass
            try:
                self._browser_session_llm_calls = (
                    int(getattr(self, "_browser_session_llm_calls", 0) or 0) + 1
                )
            except Exception:
                pass

        caller = make_gemini_phase_caller(
            api_key=api_key,
            model_name=modello_compatibile,
            timeout_seconds=float(timeout_seconds or 120.0),
            max_output_tokens=phase_cap,
            contiene_note_operatore=bool(contiene_note_operatore),
            storico_paziente=storico_paziente or "",
            on_phase_start=_on_phase,
        )
        out = run_phased_soap(
            grezzo=testo_trascrizione or "",
            call_phase=caller,
            phases=("s", "o", "icd", "a", "p"),
        )
        if not isinstance(out, dict):
            raise RuntimeError("phased SOAP: risultato non-dict")

        # S demash + APR grezzo → storia_clinica (quarantena: no soft P2 rewrite).
        try:
            from core.soap_phased_pipeline import polish_phased_subjective

            out = polish_phased_subjective(
                out, grezzo=testo_trascrizione or ""
            )
        except Exception as e_s_pol:
            logger.debug("phased S polish skip: %s", e_s_pol)
        # Path A hybrid: grezzo o_p/plan as PRIMARY O+P writers (replace phase mash).
        try:
            from core.soap_phased_pipeline import polish_phased_o_p_da_grezzo

            out = polish_phased_o_p_da_grezzo(
                out, grezzo=testo_trascrizione or "", primary=True
            )
        except Exception as e_op:
            logger.debug("phased O/P primary writers skip: %s", e_op)
        try:
            soap = out.get("analisi_soap")
            if isinstance(soap, dict):
                obj = soap.get("objective")
                if isinstance(obj, dict):
                    lim = str(obj.get("limitazioni_funzionali") or "")
                    if lim.strip():
                        from core.soap_output_polish import (
                            compatta_limitazioni_funzionali,
                        )

                        lim2 = compatta_limitazioni_funzionali(lim)
                        if lim2 and lim2 != lim:
                            obj = dict(obj)
                            obj["limitazioni_funzionali"] = lim2
                            soap = dict(soap)
                            soap["objective"] = obj
                            out["analisi_soap"] = soap
        except Exception as e_lim:
            logger.debug("phased limitazioni polish skip: %s", e_lim)

        meta = out.get("_phased_meta") if isinstance(out.get("_phased_meta"), dict) else {}
        phases_meta = meta.get("phases") if isinstance(meta.get("phases"), list) else []
        duration_ms = int(meta.get("duration_ms") or ((time.perf_counter() - t0) * 1000))
        s_ok = phase_s_ok(out)
        o_ok = phase_o_ok(out)
        n_icd = (
            len(out.get("classificazione_icd") or [])
            if isinstance(out.get("classificazione_icd"), list)
            else 0
        )
        if isinstance(out.get("analisi_soap"), dict):
            out["analisi_soap"] = dict(out["analisi_soap"])
            try:
                from core.soap_phased_pipeline import stamp_path_a_meta

                stamp_path_a_meta(out["analisi_soap"], phased_meta=meta)
            except Exception:
                out["analisi_soap"]["_soap_phased"] = True
                out["analisi_soap"]["_soap_path"] = "path_a"
                out["analisi_soap"]["_phased_meta"] = meta
        # Allinea alias codici per downstream.
        if (
            isinstance(out.get("classificazione_icd"), list)
            and not out.get("codici_icd")
        ):
            out["codici_icd"] = list(out["classificazione_icd"])

        try:
            self._last_browser_grezzo_meta = {
                "truncated": False,
                "n_icd": n_icd,
                "score": (2 if s_ok else 0) + (1 if o_ok else 0) + (1 if n_icd else 0),
                "usable": bool(s_ok and o_ok),
                "n_candidates": 1,
                "bestof_truncated": False,
                "llm_calls": int(getattr(self, "_browser_session_llm_calls", 0) or 0),
                "max_allowed": max(5, len(phases_meta) or 5),
                "fail_fast_max_tokens": False,
                "map_so_incomplete": not bool(s_ok and o_ok),
                "budget_exhausted": False,
                "lean_path": "phased_s_o_icd_a_p",
                "phased": True,
                "phased_phases": phases_meta,
                "duration_ms": duration_ms,
            }
        except Exception:
            pass

        logger.info(
            "PHASE_TIMING path=browser_grezzo fase=phased duration_ms=%s "
            "s_ok=%s o_ok=%s n_icd=%s llm_calls=%s",
            duration_ms,
            s_ok,
            o_ok,
            n_icd,
            getattr(self, "_browser_session_llm_calls", 0),
        )
        if not s_ok:
            raise RuntimeError(
                "phased SOAP: fase S non usabile (mash/corta) — fallback monolite"
            )
        return out

    def _generate_browser_grezzo_soap(
        self,
        *,
        api_key: str,
        modello_compatibile: str,
        testo_trascrizione: str,
        contiene_note_operatore: bool = False,
        extra_system_context: str = "",
        include_followup_rules: bool = False,
        storico_paziente: str = "",
        max_output_tokens: int | None = None,
        timeout_seconds: float = 120.0,
        clearer_compito: bool = False,
    ):
        """
        Chiamata diretta browser_grezzo:
        system_instruction = SOLO COMPITO Medical Scribe (+ follow-up se stesso motivo);
        user = STORICO PAZIENTE (opz.) + sola trascrizione;
        temperature 0.1-0.2; response_mime_type=application/json;
        max_output_tokens capped (default 8192).
        Prima chiamata: response_schema tipizzato + mime JSON.
        Fallback mime-only se schema API fallisce alla prima chiamata.
        Fail-fast MAX_TOKENS / map S+O incompleto: max 2 LLM call (1 retry),
        niente bump/mime chain; best-of sui candidati raccolti.
        """
        from core.soap_browser_path import (
            browser_continue_partial_max_llm_calls,
            browser_generation_config,
            browser_hard_cap_output_tokens,
            browser_lean_retry_max_output_tokens,
            browser_long_grezzo_chars,
            browser_map_so_incomplete,
            browser_max_llm_calls,
            browser_max_output_tokens_for_body_chars,
            browser_nonlite_upgrade_model,
            browser_response_usable_for_accept,
            browser_s_is_telegraphic_mash,
            browser_s_under_extracted,
            browser_retry_max_output_tokens,
            browser_system_instruction,
            choose_browser_max_tokens_retry_path,
            count_browser_icd,
            extract_browser_json_slice,
            format_browser_user_message,
            map_browser_json_to_app_risultato,
            merge_browser_o_fill_into_base,
            score_browser_risultato,
            select_best_browser_candidate,
            soap_risultato_has_nonempty_s,
            soap_risultato_has_s_and_o,
        )

        t_gemini0 = time.perf_counter()
        genai.configure(api_key=api_key)
        user_msg = format_browser_user_message(
            testo_trascrizione,
            contiene_note_operatore=contiene_note_operatore,
            storico_paziente=storico_paziente or "",
        )
        body_chars = len(testo_trascrizione or "")
        adaptive_cap = browser_max_output_tokens_for_body_chars(body_chars)
        if max_output_tokens is not None:
            cap = max(int(max_output_tokens), adaptive_cap)
        else:
            cap = adaptive_cap
        hard_cap = browser_hard_cap_output_tokens(body_chars=body_chars)

        llm_calls = {"n": 0}
        max_calls = browser_max_llm_calls()
        lean_path_used = "none"
        # Budget di sessione: i retry outer (clearer_compito) non devono
        # resettare il tetto e rifare 2+2 call (lezione 153/478).
        try:
            session_spent = int(getattr(self, "_browser_session_llm_calls", 0) or 0)
        except Exception:
            session_spent = 0
        session_budget_left = max(0, max_calls - session_spent)
        if session_budget_left <= 0:
            logger.warning(
                "browser_grezzo llm_calls=%s max_allowed=%s fail_fast=True "
                "(budget sessione esaurito — no LLM call)",
                session_spent,
                max_calls,
            )
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": True,
                    "n_icd": 0,
                    "score": 0,
                    "usable": False,
                    "n_candidates": 0,
                    "bestof_truncated": False,
                    "llm_calls": int(session_spent),
                    "max_allowed": int(max_calls),
                    "fail_fast_max_tokens": True,
                    "map_so_incomplete": True,
                    "budget_exhausted": True,
                    "lean_path": "budget_exhausted",
                    "duration_ms": 0,
                }
            except Exception:
                pass
            raise RuntimeError(
                f"browser_grezzo fail-fast: llm_calls={session_spent} "
                f"max_allowed={max_calls} — budget esaurito"
            )

        def _call(
            *,
            clearer: bool,
            with_schema: bool,
            out_cap: int,
            lean_so: bool = False,
            continue_partial: bool = False,
            model_name: str | None = None,
        ):
            spent_now = int(getattr(self, "_browser_session_llm_calls", 0) or 0)
            if spent_now >= max_calls:
                raise RuntimeError(
                    f"browser_grezzo fail-fast: llm_calls={spent_now} "
                    f"max_allowed={max_calls} — no further LLM call"
                )
            llm_calls["n"] += 1
            try:
                self._browser_session_llm_calls = spent_now + 1
            except Exception:
                self._browser_session_llm_calls = llm_calls["n"]
            system = browser_system_instruction(
                extra_context=extra_system_context or "",
                include_followup_rules=bool(include_followup_rules),
                clearer_compito=bool(clearer),
                lean_so=bool(lean_so),
                continue_partial=bool(continue_partial),
            )
            gen_cfg = browser_generation_config(
                max_output_tokens=int(out_cap),
                include_response_schema=bool(with_schema),
                body_chars=body_chars,
                # Continue/o_fill: O-only schema (no subjective re-emit).
                # lean_so alone: lean S+O schema.
                lean_so=bool(lean_so) and not bool(continue_partial),
                continue_partial=bool(continue_partial),
            )
            use_model = (model_name or modello_compatibile or "").strip() or modello_compatibile
            model = genai.GenerativeModel(
                model_name=use_model,
                system_instruction=system,
                generation_config=gen_cfg,
            )
            return self._generate_content_with_rpc_timeout(
                model, user_msg, timeout_seconds
            )

        def _session_llm_n() -> int:
            try:
                return int(getattr(self, "_browser_session_llm_calls", 0) or 0)
            except Exception:
                return int(llm_calls["n"])

        def _log_budget(tag: str, *, fail_fast: bool, **extra):
            logger.warning(
                "browser_grezzo llm_calls=%s max_allowed=%s fail_fast=%s %s%s",
                _session_llm_n(),
                max_calls,
                bool(fail_fast),
                tag,
                (
                    (" " + " ".join(f"{k}={v}" for k, v in extra.items()))
                    if extra
                    else ""
                ),
            )

        def _evaluate(resp):
            """Ritorna (usable, score, mapped_or_none, meta, truncated, n_icd)."""
            meta = self._extract_response_meta(resp)
            truncated = bool(isinstance(meta, dict) and meta.get("truncated"))
            txt = (meta.get("text") if isinstance(meta, dict) else None) or ""
            if not txt:
                txt = self._extract_response_text(resp) or ""
            try:
                slice_json = extract_browser_json_slice(txt)
                if not slice_json or '"analisi_soap"' not in slice_json:
                    return False, 0, None, meta, truncated, 0
                parsed, _ = parse_json_llm_response(slice_json)
                mapped = map_browser_json_to_app_risultato(parsed)
                usable = browser_response_usable_for_accept(
                    mapped, grezzo_chars=body_chars
                )
                n_icd = count_browser_icd(mapped)
                score = score_browser_risultato(
                    mapped, truncated=truncated, grezzo_chars=body_chars
                )
                return usable, score, mapped, meta, truncated, n_icd
            except Exception:
                return False, 0, None, meta, truncated, 0

        def _log_unusable(label: str, meta, *, score: int = 0, n_icd: int = 0):
            m = meta if isinstance(meta, dict) else {}
            snippet = str(m.get("text") or "")[:280]
            logger.warning(
                "browser_grezzo %s finish_reason=%s truncated=%s out_tokens=%s "
                "score=%s n_icd=%s chars=%s snippet=%r",
                label,
                m.get("finish_reason"),
                m.get("truncated"),
                m.get("output_tokens"),
                score,
                n_icd,
                len(str(m.get("text") or "")),
                snippet,
            )

        def _append_cand(resp, usable, score, truncated, n_icd):
            candidates.append((score, resp, usable, truncated, n_icd))

        candidates = []  # (score, resp, usable, truncated, n_icd)

        from core.gemini_model_prefs import (
            is_gemini_model_unavailable_error,
            unavailable_model_fallback_chain,
        )

        _unavailable_tried = set(
            [
                str(modello_compatibile or "").replace("models/", "").strip().lower()
            ]
        )

        def _retry_unavailable_model(exc: Exception):
            """AC-148: su 404 lite → retry generate lungo catena (2.5-flash, poi 3.5.*)."""
            nonlocal modello_compatibile
            if not is_gemini_model_unavailable_error(exc):
                return None
            for fb in unavailable_model_fallback_chain(modello_compatibile):
                fb_base = str(fb or "").replace("models/", "").strip()
                if not fb_base or fb_base.lower() in _unavailable_tried:
                    continue
                _unavailable_tried.add(fb_base.lower())
                logger.warning(
                    "browser_grezzo modello unavailable/404 (%s) — retry con %s",
                    modello_compatibile,
                    fb_base,
                )
                modello_compatibile = fb_base
                try:
                    return _call(
                        clearer=bool(clearer_compito),
                        with_schema=True,
                        out_cap=cap,
                        model_name=fb_base,
                    )
                except Exception as e_next:
                    if is_gemini_model_unavailable_error(e_next):
                        logger.warning(
                            "browser_grezzo fallback %s ancora unavailable: %s",
                            fb_base,
                            e_next,
                        )
                        continue
                    raise
            return None

        try:
            # Prima chiamata: mime JSON + response_schema tipizzato (schema non nel prompt).
            response = _call(
                clearer=bool(clearer_compito), with_schema=True, out_cap=cap
            )
        except Exception as e_schema:
            retried = None
            try:
                retried = _retry_unavailable_model(e_schema)
            except Exception as e_unavail:
                logger.warning(
                    "browser_grezzo unavailable-model retry fallita: %s", e_unavail
                )
                raise
            if retried is not None:
                response = retried
            else:
                logger.warning(
                    "browser_grezzo generate con response_schema fallita, fallback mime-json: %s",
                    e_schema,
                )
                try:
                    response = _call(clearer=True, with_schema=False, out_cap=cap)
                except Exception as e_mime:
                    retried2 = None
                    try:
                        retried2 = _retry_unavailable_model(e_mime)
                    except Exception as e_unavail2:
                        logger.warning(
                            "browser_grezzo unavailable-model retry fallita: %s",
                            e_unavail2,
                        )
                        raise
                    if retried2 is not None:
                        response = retried2
                    else:
                        logger.warning(
                            "browser_grezzo fallback mime-json fallita: %s", e_mime
                        )
                        raise

        usable0, score0, _mapped0, meta0, trunc0, n_icd0 = _evaluate(response)
        # O gap = incompleto anche senza finish_reason MAX_TOKENS (abilita continue).
        incomplete0 = bool(
            _mapped0 is None
            or (
                soap_risultato_has_nonempty_s(_mapped0)
                and not soap_risultato_has_s_and_o(_mapped0)
            )
        )
        if incomplete0 and usable0:
            usable0 = False
        _append_cand(response, usable0, score0, trunc0, n_icd0)
        if clearer_compito:
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": bool(trunc0),
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0),
                    "n_candidates": 1,
                    "bestof_truncated": bool(usable0 and trunc0),
                    "clearer_compito": True,
                    "llm_calls": int(_session_llm_n()),
                    "max_allowed": int(max_calls),
                    "fail_fast_max_tokens": bool(trunc0 or incomplete0),
                    "map_so_incomplete": bool(incomplete0),
                    "lean_path": "clearer_outer",
                    "duration_ms": int((time.perf_counter() - t_gemini0) * 1000),
                    "modello": modello_compatibile,
                }
            except Exception:
                pass
            _log_budget(
                "clearer_compito stop",
                fail_fast=bool(trunc0 or incomplete0),
                truncated=bool(trunc0),
                map_so_incomplete=bool(incomplete0),
                duration_ms=int((time.perf_counter() - t_gemini0) * 1000),
            )
            return response
        # Accetta subito (Approccio A): non troncato + S non sotto-estratta.
        # O magra / soft-stub storia non forzano retry (test S-only + anti 153 hang).
        _s_ok0 = bool(
            _mapped0 is not None
            and soap_risultato_has_nonempty_s(_mapped0)
            and not browser_s_under_extracted(_mapped0, grezzo_chars=body_chars)
        )
        _has_so0 = bool(_mapped0 is not None and soap_risultato_has_s_and_o(_mapped0))
        _gemini_ms = lambda: int((time.perf_counter() - t_gemini0) * 1000)

        if _s_ok0 and not trunc0 and not incomplete0 and not (
            isinstance(_mapped0, dict) and browser_s_is_telegraphic_mash(_mapped0)
        ):
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": False,
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0),
                    "n_candidates": 1,
                    "bestof_truncated": False,
                    "llm_calls": int(_session_llm_n()),
                    "max_allowed": int(max_calls),
                    "fail_fast_max_tokens": False,
                    "map_so_incomplete": False,
                    "lean_path": "accept_first",
                    "duration_ms": _gemini_ms(),
                    "modello": modello_compatibile,
                }
            except Exception:
                pass
            _log_budget(
                "accept_first",
                fail_fast=False,
                usable=True,
                duration_ms=_gemini_ms(),
            )
            logger.info(
                "PHASE_TIMING path=browser_grezzo fase=gemini duration_ms=%s "
                "llm_calls=%s lean_path=accept_first modello=%s",
                _gemini_ms(),
                _session_llm_n(),
                modello_compatibile,
            )
            return response

        # Fail-fast: al più 1 retry. Preferisci continue_partial (S locked +
        # fill O/A/P) su nonlite full retry / lean gutting / skip con O vuota.
        # Mash → nonlite; S+O già ok → skip_s_usable (ICD/P1 in post).
        _s_mash0 = bool(
            isinstance(_mapped0, dict) and browser_s_is_telegraphic_mash(_mapped0)
        )
        retry_path = choose_browser_max_tokens_retry_path(
            truncated=bool(trunc0),
            incomplete_so=bool(incomplete0),
            s_ok=bool(_s_ok0) and not _s_mash0,
            has_s_and_o=bool(_has_so0),
            body_chars=int(body_chars or 0),
            s_mash=bool(_s_mash0),
        )
        if retry_path == "none" and not usable0:
            retry_path = "clearer_retry"
        if retry_path == "skip_s_usable" and _s_mash0:
            retry_path = "nonlite_retry"
        lean_path_used = retry_path

        if retry_path == "skip_s_usable":
            _log_budget(
                "skip_retry_s_usable (ICD/P1 in post)",
                fail_fast=bool(trunc0),
                truncated=bool(trunc0),
                duration_ms=_gemini_ms(),
            )
            logger.warning(
                "browser_grezzo MAX_TOKENS ma S+O usabili — skip 2ª call "
                "(fill P1/ICD in post via integra_motivi_p1) llm_calls=%s "
                "duration_ms=%s",
                _session_llm_n(),
                _gemini_ms(),
            )
            # Strip A/P/ICD tronchi: non salvare frammenti mid-cut come SOAP OK.
            _skip_resp = response
            try:
                from core.soap_browser_path import strip_truncated_ap_icd_fragments
                import json as _json_skip

                if isinstance(_mapped0, dict):
                    stripped = dict(_mapped0)
                    did_strip = strip_truncated_ap_icd_fragments(
                        stripped, clear_icd=True
                    )
                    if did_strip:

                        class _StrippedResp:
                            def __init__(self, text, base):
                                self.text = text
                                self.candidates = getattr(base, "candidates", [])
                                self.usage_metadata = getattr(
                                    base, "usage_metadata", None
                                )

                        _skip_resp = _StrippedResp(
                            _json_skip.dumps(stripped, ensure_ascii=False),
                            response,
                        )
                        n_icd0 = count_browser_icd(stripped)
                        logger.warning(
                            "browser_grezzo skip_s_usable: stripped trunc A/P/ICD "
                            "(codici in post)"
                        )
            except Exception as e_strip:
                logger.debug("skip_s_usable strip A/P skip: %s", e_strip)
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": bool(trunc0),
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0 or _s_ok0),
                    "n_candidates": 1,
                    # Lean skip già gestito: non gridare best-of scary.
                    "bestof_truncated": False,
                    "llm_calls": int(_session_llm_n()),
                    "max_allowed": int(max_calls),
                    "fail_fast_max_tokens": bool(trunc0),
                    "map_so_incomplete": False,
                    "lean_path": "skip_s_usable",
                    "codici_in_post": True,
                    "stripped_trunc_ap_icd": True,
                    "duration_ms": _gemini_ms(),
                    "modello": modello_compatibile,
                }
            except Exception:
                pass
            logger.info(
                "PHASE_TIMING path=browser_grezzo fase=gemini duration_ms=%s "
                "llm_calls=%s lean_path=skip_s_usable modello=%s",
                _gemini_ms(),
                _session_llm_n(),
                modello_compatibile,
            )
            return _skip_resp

        retry_cap = browser_retry_max_output_tokens(cap, body_chars=body_chars)
        lean_so_retry = retry_path == "lean_so_retry"
        continue_partial_retry = retry_path in (
            "continue_partial",
            "o_fill_retry",
        )
        nonlite_retry = retry_path == "nonlite_retry"
        retry_model = None
        if nonlite_retry:
            retry_model = browser_nonlite_upgrade_model(modello_compatibile)
            lean_so_retry = False
            continue_partial_retry = False
            _log_unusable(
                "MAX_TOKENS/mash — retry modello non-lite "
                f"({retry_model})",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        elif continue_partial_retry:
            lean_so_retry = False
            retry_cap = browser_lean_retry_max_output_tokens(body_chars=body_chars)
            retry_model = browser_nonlite_upgrade_model(modello_compatibile)
            # Allow one dedicated O-fill after a broken continue (max 3).
            max_calls = browser_continue_partial_max_llm_calls(max_calls)
            _log_unusable(
                "S usabile + sezioni mancanti — continue_partial O-only (S locked)",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        elif lean_so_retry:
            retry_cap = browser_lean_retry_max_output_tokens(body_chars=body_chars)
            _log_unusable(
                "MAX_TOKENS con S usabile — retry lean S+O (no dump ICD)",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        elif trunc0 or incomplete0:
            _log_unusable(
                "MAX_TOKENS o map S+O incompleto — retry fail-fast (max 2 call)",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        else:
            _log_unusable(
                "JSON invalido/S vuota — retry COMPITO_RETRY+schema",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )

        if _session_llm_n() < max_calls:
            try:
                response_retry = _call(
                    clearer=True,
                    with_schema=True,
                    out_cap=retry_cap,
                    lean_so=bool(lean_so_retry),
                    continue_partial=bool(continue_partial_retry),
                    model_name=retry_model,
                )
                usable_r, score_r, _m_r, meta_r, trunc_r, n_icd_r = _evaluate(
                    response_retry
                )
                # Continue: merge fill into base S (restore-first), poi rivaluta.
                if (
                    continue_partial_retry
                    and isinstance(_mapped0, dict)
                    and isinstance(_m_r, dict)
                ):
                    try:
                        import json as _json_cont

                        merged = merge_browser_o_fill_into_base(_mapped0, _m_r)
                        # Key order: analisi_soap FIRST — extract_browser_json_slice
                        # otherwise may latch onto a classificazione_icd item `{`.
                        payload = {
                            "analisi_soap": merged.get("analisi_soap"),
                            "classificazione_icd": merged.get("classificazione_icd")
                            or [],
                        }

                        class _MergedResp:
                            def __init__(self, text, base):
                                self.text = text
                                self.candidates = getattr(base, "candidates", [])
                                self.usage_metadata = getattr(
                                    base, "usage_metadata", None
                                )

                        response_retry = _MergedResp(
                            _json_cont.dumps(payload, ensure_ascii=False),
                            response_retry,
                        )
                        usable_r, score_r, _m_r, meta_r, trunc_r, n_icd_r = _evaluate(
                            response_retry
                        )
                        # Merged map is no longer "truncated mid-S" if O filled.
                        if (
                            isinstance(_m_r, dict)
                            and soap_risultato_has_s_and_o(_m_r)
                            and not browser_s_is_telegraphic_mash(_m_r)
                        ):
                            trunc_r = False
                            usable_r = bool(
                                usable_r
                                or browser_response_usable_for_accept(
                                    _m_r, grezzo_chars=body_chars
                                )
                            )
                        logger.info(
                            "browser_grezzo continue_partial: merged fill into base S "
                            "usable=%s score=%s",
                            usable_r,
                            score_r,
                        )
                    except Exception as e_merge:
                        logger.warning(
                            "browser_grezzo continue_partial merge skip: %s", e_merge
                        )
                incomplete_r = bool(
                    _m_r is None
                    or (
                        soap_risultato_has_nonempty_s(_m_r)
                        and not soap_risultato_has_s_and_o(_m_r)
                    )
                )
                if incomplete_r and usable_r:
                    usable_r = False
                _append_cand(response_retry, usable_r, score_r, trunc_r, n_icd_r)

                # Broken continue fill: out≪cap + MAX_TOKENS / O still missing
                # → one dedicated O-only extra call (max_calls already bumped to 3).
                _out_tok_r = 0
                try:
                    _out_tok_r = int(
                        (meta_r or {}).get("output_tokens")
                        or (meta_r or {}).get("candidates_token_count")
                        or 0
                    )
                except Exception:
                    _out_tok_r = 0
                _broken_fill = bool(
                    continue_partial_retry
                    and incomplete_r
                    and (
                        trunc_r
                        or (_out_tok_r > 0 and _out_tok_r < max(512, int(retry_cap) // 4))
                    )
                )
                if (
                    continue_partial_retry
                    and incomplete_r
                    and _session_llm_n() < max_calls
                ):
                    try:
                        lean_path_used = "o_fill_retry"
                        logger.warning(
                            "browser_grezzo continue_partial O ancora vuota "
                            "(broken_fill=%s out_tokens=%s cap=%s) — "
                            "1 call extra O-only",
                            _broken_fill,
                            _out_tok_r,
                            retry_cap,
                        )
                        response_o = _call(
                            clearer=True,
                            with_schema=True,
                            out_cap=retry_cap,
                            lean_so=False,
                            continue_partial=True,
                            model_name=retry_model,
                        )
                        usable_o, score_o, _m_o, meta_o, trunc_o, n_icd_o = _evaluate(
                            response_o
                        )
                        if isinstance(_mapped0, dict) and isinstance(_m_o, dict):
                            import json as _json_o

                            # Prefer prior continue merge as base (keeps any partial O).
                            base_for_o = (
                                _m_r if isinstance(_m_r, dict) else _mapped0
                            )
                            merged_o = merge_browser_o_fill_into_base(
                                base_for_o, _m_o
                            )
                            payload_o = {
                                "analisi_soap": merged_o.get("analisi_soap"),
                                "classificazione_icd": merged_o.get(
                                    "classificazione_icd"
                                )
                                or [],
                            }

                            class _MergedOResp:
                                def __init__(self, text, base):
                                    self.text = text
                                    self.candidates = getattr(base, "candidates", [])
                                    self.usage_metadata = getattr(
                                        base, "usage_metadata", None
                                    )

                            response_o = _MergedOResp(
                                _json_o.dumps(payload_o, ensure_ascii=False),
                                response_o,
                            )
                            usable_o, score_o, _m_o, meta_o, trunc_o, n_icd_o = (
                                _evaluate(response_o)
                            )
                            if (
                                isinstance(_m_o, dict)
                                and soap_risultato_has_s_and_o(_m_o)
                                and not browser_s_is_telegraphic_mash(_m_o)
                            ):
                                trunc_o = False
                                usable_o = bool(
                                    usable_o
                                    or browser_response_usable_for_accept(
                                        _m_o, grezzo_chars=body_chars
                                    )
                                )
                        incomplete_o = bool(
                            _m_o is None
                            or (
                                soap_risultato_has_nonempty_s(_m_o)
                                and not soap_risultato_has_s_and_o(_m_o)
                            )
                        )
                        if incomplete_o and usable_o:
                            usable_o = False
                        _append_cand(
                            response_o, usable_o, score_o, trunc_o, n_icd_o
                        )
                        response_retry, usable_r, score_r, trunc_r, n_icd_r = (
                            response_o,
                            usable_o,
                            score_o,
                            trunc_o,
                            n_icd_o,
                        )
                        meta_r = meta_o
                        incomplete_r = incomplete_o
                        logger.info(
                            "browser_grezzo o_fill_retry: usable=%s incomplete=%s "
                            "score=%s",
                            usable_o,
                            incomplete_o,
                            score_o,
                        )
                    except Exception as e_ofill:
                        logger.warning(
                            "browser_grezzo o_fill_retry fallita: %s", e_ofill
                        )

                if not usable_r:
                    _log_unusable(
                        "retry fail-fast ancora non usabile — stop (no bump chain)",
                        meta_r,
                        score=score_r,
                        n_icd=n_icd_r,
                    )
            except Exception as e_retry:
                logger.warning("browser_grezzo schema retry fallita: %s", e_retry)
        else:
            logger.warning(
                "browser_grezzo fail-fast: già a max_llm_calls=%s — no retry",
                max_calls,
            )

        # Best-of: usable > non-troncato > ha ICD > score (regressione 367 + 373).
        best = select_best_browser_candidate(candidates)
        if best is None:
            return response
        best_score, best_resp, best_usable, best_trunc, best_n_icd = best

        # Approccio A / regressione 449: non buttare S ricca di un candidato
        # MAX_TOKENS se il winner completo ha S stub/glued.
        # MA: su fail-fast truncated/solo-S NON salvagiare (153: ds 74k monolitica).
        _skip_salvage = bool(
            (best_trunc and any(t[3] for t in candidates))
            or (
                best_trunc
                and not best_usable
            )
        )
        try:
            _u_chk, _s_chk, _m_chk, _mb_chk, _tb_chk, _ni_chk = _evaluate(best_resp)
            if best_trunc and (
                _m_chk is None
                or (
                    soap_risultato_has_nonempty_s(_m_chk)
                    and not soap_risultato_has_s_and_o(_m_chk)
                )
            ):
                _skip_salvage = True
        except Exception:
            pass
        if _skip_salvage:
            logger.warning(
                "browser_grezzo skip salvage S (fail-fast truncated/map incompleto) "
                "llm_calls=%s max_allowed=%s",
                _session_llm_n(),
                max_calls,
            )
        else:
            try:
                from core.soap_browser_path import browser_salvage_s_from_candidates
                import json as _json_salvage

                mapped_donors = []
                for t in candidates:
                    resp_i = t[1] if len(t) > 1 else None
                    if resp_i is None:
                        continue
                    _u, _s, mapped_i, _m, _tr, _ni = _evaluate(resp_i)
                    if isinstance(mapped_i, dict):
                        mapped_donors.append(mapped_i)
                _ub, _sb, mapped_best, _mb, _trb, _nib = _evaluate(best_resp)
                if isinstance(mapped_best, dict) and mapped_donors:
                    salvaged, did = browser_salvage_s_from_candidates(
                        mapped_best,
                        mapped_donors,
                        grezzo_chars=body_chars,
                    )
                    if did and isinstance(salvaged, dict):
                        try:
                            from core.soap_browser_path import apply_browser_ds_hard_cap

                            apply_browser_ds_hard_cap(salvaged)
                        except Exception:
                            pass
                        ds_n = 0
                        try:
                            ds_n = len(
                                str(
                                    (
                                        (salvaged.get("analisi_soap") or {}).get(
                                            "subjective"
                                        )
                                        or {}
                                    ).get("descrizione_sintomi")
                                    or ""
                                )
                            )
                        except Exception:
                            ds_n = 0
                        logger.warning(
                            "browser_grezzo salvage S da candidato più ricco "
                            "(winner era stub/glued) ds_chars=%s",
                            ds_n,
                        )

                        class _SalvagedResp:
                            def __init__(self, text, base):
                                self.text = text
                                self.candidates = getattr(base, "candidates", [])
                                self.usage_metadata = getattr(
                                    base, "usage_metadata", None
                                )

                        best_resp = _SalvagedResp(
                            _json_salvage.dumps(salvaged, ensure_ascii=False),
                            best_resp,
                        )
                        best_usable = browser_response_usable_for_accept(
                            salvaged, grezzo_chars=body_chars
                        )
                        best_score = score_browser_risultato(
                            salvaged, truncated=False, grezzo_chars=body_chars
                        )
            except Exception as e_sal:
                logger.warning("browser_grezzo salvage S fallita: %s", e_sal)

        hard_fail_icd = bool(best_usable and best_n_icd <= 0)
        if hard_fail_icd:
            logger.error(
                "browser_grezzo HARD FAIL classificazione_icd vuota dopo retry "
                "(score=%s truncated=%s n_candidates=%s) — non silenziare a 0 codici",
                best_score,
                best_trunc,
                len(candidates),
            )
        elif best_usable:
            logger.info(
                "browser_grezzo best-of scelto score=%s usable=%s truncated=%s "
                "n_icd=%s n_candidates=%s",
                best_score,
                best_usable,
                best_trunc,
                best_n_icd,
                len(candidates),
            )
        try:
            # Re-eval incompleteness sul best mapped
            _best_incomplete = False
            _codici_in_post = False
            _m_b = None
            try:
                _u_b, _s_b, _m_b, _mb, _tb, _nib = _evaluate(best_resp)
                _best_incomplete = bool(
                    _m_b is None
                    or (
                        soap_risultato_has_nonempty_s(_m_b)
                        and not soap_risultato_has_s_and_o(_m_b)
                    )
                )
                if _best_incomplete:
                    best_usable = False
                # Policy 1: trunc + S+O usabili → strip A/P/ICD, accept (codici in post).
                # Mai forzare usable=True su S mash (lezione 594).
                elif (
                    best_trunc
                    and isinstance(_m_b, dict)
                    and soap_risultato_has_s_and_o(_m_b)
                    and soap_risultato_has_nonempty_s(_m_b)
                    and not browser_s_is_telegraphic_mash(_m_b)
                ):
                    try:
                        from core.soap_browser_path import (
                            strip_truncated_ap_icd_fragments,
                        )
                        import json as _json_bo

                        stripped_b = dict(_m_b)
                        if strip_truncated_ap_icd_fragments(
                            stripped_b, clear_icd=True
                        ):

                            class _StrippedBest:
                                def __init__(self, text, base):
                                    self.text = text
                                    self.candidates = getattr(base, "candidates", [])
                                    self.usage_metadata = getattr(
                                        base, "usage_metadata", None
                                    )

                            best_resp = _StrippedBest(
                                _json_bo.dumps(stripped_b, ensure_ascii=False),
                                best_resp,
                            )
                            best_n_icd = count_browser_icd(stripped_b)
                            best_usable = True
                            _codici_in_post = True
                    except Exception:
                        pass
            except Exception:
                pass
            _dur = int((time.perf_counter() - t_gemini0) * 1000)
            # Policy 2: lean retry ancora incompleto → HARD FAIL (no PDF half-repaired).
            _hard_fail_so = bool(
                _best_incomplete
                or (
                    lean_path_used == "lean_so_retry"
                    and best_trunc
                    and not best_usable
                )
            )
            _hard_fail_mash = bool(
                isinstance(_m_b, dict) and browser_s_is_telegraphic_mash(_m_b)
            )
            if (
                not _hard_fail_mash
                and lean_path_used
                in ("nonlite_retry", "continue_partial", "o_fill_retry")
                and best_trunc
                and int(body_chars or 0) >= browser_long_grezzo_chars()
                and not best_usable
            ):
                _hard_fail_so = True
            if (
                not _hard_fail_mash
                and lean_path_used in ("continue_partial", "o_fill_retry")
                and _best_incomplete
            ):
                _hard_fail_so = True
            _retry_modello_meta = (
                retry_model
                if lean_path_used
                in ("nonlite_retry", "continue_partial", "o_fill_retry")
                and retry_model
                else None
            )
            self._last_browser_grezzo_meta = {
                "truncated": bool(best_trunc),
                "n_icd": int(best_n_icd or 0),
                "score": int(best_score or 0),
                "usable": bool(best_usable) and not _hard_fail_so and not _hard_fail_mash,
                "n_candidates": len(candidates),
                "bestof_truncated": bool(
                    best_usable
                    and not _hard_fail_so
                    and not _hard_fail_mash
                    and (best_trunc or hard_fail_icd)
                    and lean_path_used not in ("skip_s_usable",)
                ),
                "hard_fail_icd": hard_fail_icd,
                "hard_fail_so_incomplete": bool(_hard_fail_so),
                "hard_fail_s_mash": bool(_hard_fail_mash),
                "body_chars": int(body_chars or 0),
                "out_cap": int(cap),
                "hard_cap": int(hard_cap),
                "llm_calls": int(_session_llm_n()),
                "max_allowed": int(max_calls),
                "fail_fast_max_tokens": bool(best_trunc or _best_incomplete),
                "map_so_incomplete": bool(_best_incomplete or _hard_fail_so),
                "lean_path": lean_path_used,
                "codici_in_post": bool(_codici_in_post),
                "duration_ms": _dur,
                "modello": modello_compatibile,
                "retry_modello": _retry_modello_meta,
            }
            _log_budget(
                "best_of_done",
                fail_fast=bool(
                    best_trunc or _best_incomplete or _hard_fail_so or _hard_fail_mash
                ),
                truncated=bool(best_trunc),
                map_so_incomplete=bool(_best_incomplete or _hard_fail_so),
                n_candidates=len(candidates),
                usable=bool(best_usable)
                and not _hard_fail_so
                and not _hard_fail_mash,
                lean_path=lean_path_used,
                duration_ms=_dur,
            )
            logger.info(
                "PHASE_TIMING path=browser_grezzo fase=gemini duration_ms=%s "
                "llm_calls=%s lean_path=%s modello=%s",
                _dur,
                _session_llm_n(),
                lean_path_used,
                modello_compatibile,
            )
            if _hard_fail_mash:
                try:
                    from core.continue_partial_structured import (
                        HARD_FAIL_IT_CONTINUE_MASH,
                    )

                    _mash_msg = HARD_FAIL_IT_CONTINUE_MASH
                except Exception:
                    _mash_msg = (
                        "Analisi non salvata: Subjective telegrafica/mash. Rianalizzare."
                    )
                logger.error(
                    "browser_grezzo HARD FAIL descrizione_sintomi telegraphic/"
                    "inventory-mash (lean_path=%s llm_calls=%s) — no mush SOAP",
                    lean_path_used,
                    _session_llm_n(),
                )
                raise RuntimeError(
                    f"browser_grezzo HARD FAIL: {_mash_msg} "
                    f"(lean_path={lean_path_used}, llm_calls={_session_llm_n()})."
                )
            if _hard_fail_so:
                try:
                    from core.continue_partial_structured import (
                        HARD_FAIL_IT_CONTINUE_INCOMPLETE,
                    )

                    _so_msg = HARD_FAIL_IT_CONTINUE_INCOMPLETE
                except Exception:
                    _so_msg = (
                        "Analisi incompleta dopo continuazione: mancano S/O. "
                        "Rianalizzare."
                    )
                logger.error(
                    "browser_grezzo HARD FAIL S+O incompleti dopo retry "
                    "(lean_path=%s truncated=%s llm_calls=%s) — no PDF half-repaired",
                    lean_path_used,
                    best_trunc,
                    _session_llm_n(),
                )
                raise RuntimeError(
                    f"browser_grezzo HARD FAIL: {_so_msg} "
                    f"(lean_path={lean_path_used}, llm_calls={_session_llm_n()})."
                )
        except RuntimeError:
            raise
        except Exception:
            pass
        return best_resp

    def _get_or_create_intelligente_cached_content_name(
        self, api_key: str, model_resolved_name: str, cache_body: str
    ) -> str | None:
        from google.generativeai import caching as genai_caching

        if not self._model_supports_context_caching(model_resolved_name):
            return None

        h = hashlib.sha256(cache_body.encode("utf-8")).hexdigest()[:20]
        cache_key = f"_gemini_cc_int_{model_resolved_name}_{h}"
        try:
            ss = st.session_state
            if cache_key in ss and ss[cache_key]:
                return ss[cache_key]
        except Exception:
            ss = None
        if cache_key in GeminiService._fallback_intelligente_cache_names:
            return GeminiService._fallback_intelligente_cache_names[cache_key]

        genai.configure(api_key=api_key)
        model_api = self._normalize_model_resource_name(model_resolved_name)
        system_instr = self._system_instructions_for_prompt(cache_body)
        try:
            cc = genai_caching.CachedContent.create(
                model=model_api,
                display_name=f"anetomy-soap-{h[:8]}",
                system_instruction=system_instr,
                contents=[cache_body],
                ttl=timedelta(hours=4),
            )
            name = getattr(cc, "name", None) or str(cc)
        except Exception as e:
            logger.warning("Context cache Gemini non disponibile o sotto soglia token: %s", e)
            return None
        try:
            if ss is not None:
                ss[cache_key] = name
        except Exception:
            pass
        GeminiService._fallback_intelligente_cache_names[cache_key] = name
        return name

    def _generate_intelligente_with_optional_context_cache(
        self,
        api_key: str,
        modello_compatibile: str,
        generation_config: dict,
        prompt_prefix: str,
        cache_body: str,
        prompt_suffix: str,
        timeout_seconds: float,
    ):
        """Prova CachedContent + messaggio utente; al fallimento usa prompt unico classico."""
        system_instr = self._system_instructions_for_prompt(cache_body)
        full_prompt = f"{system_instr}\n\n{prompt_prefix}{cache_body}{prompt_suffix}"
        cc_name = self._get_or_create_intelligente_cached_content_name(
            api_key, modello_compatibile, cache_body
        )
        if not cc_name:
            model = genai.GenerativeModel(
                model_name=modello_compatibile,
                generation_config=generation_config,
            )
            return self._generate_content_with_rpc_timeout(
                model, full_prompt, timeout_seconds
            ), False
        try:
            model = genai.GenerativeModel.from_cached_content(
                cc_name,
                generation_config=generation_config,
            )
            user_turn = f"{prompt_prefix}{prompt_suffix}"
            return self._generate_content_with_rpc_timeout(
                model, user_turn, timeout_seconds
            ), True
        except Exception as e:
            logger.warning("generate da cached content fallita, uso prompt unico: %s", e)
            model = genai.GenerativeModel(
                model_name=modello_compatibile,
                generation_config=generation_config,
            )
            return self._generate_content_with_rpc_timeout(
                model, full_prompt, timeout_seconds
            ), False

    def _check_cloud_config_reminder(self):
        """
        🔒 PRIVACY CHECK - Reminder configurazione Google Cloud Console
        
        Avvisa che l'anonimizzazione locale è attiva ma richiede
        configurazione manuale su Google Cloud Console per Enterprise Privacy Mode.
        
        ⚠️ CRITICO: Questa configurazione è OBBLIGATORIA per conformità GDPR.
        """
        # Versione compatta del reminder (mostrato solo una volta all'avvio)
        logger.info("🔒 Privacy by Design: Anonimizzazione locale ATTIVA | Verifica consensi ATTIVA | Audit log ATTIVA")
        logger.warning("⚠️ CONFIGURAZIONE OBBLIGATORIA Google Cloud: Abilita 'Enterprise Privacy Mode' e imposta la regione EU (es. europe-west3) nella Console.")
        logger.info("   📋 Link: https://console.cloud.google.com/vertex-ai/settings/data-privacy")
        logger.info("   ℹ️ L'app è preimpostata su regione UE (europe-west3). Indica il progetto con GOOGLE_CLOUD_PROJECT o gcloud config set project.")

    def _append_prompt_verifica_sintomi_profonda(
        self,
        bozza_soap: Optional[dict],
        bozza_codici: Optional[List[Any]],
        modalita_classificazione: str,
        focus_problema_n: Optional[int] = None,
    ) -> str:
        """
        Blocco prompt per **seconda passata**: integrare sintomi / codici S mancanti
        usando la bozza già salvata come riferimento (non ripartire da zero).
        """
        mc = (modalita_classificazione or "standard").strip().lower()
        if mc == "sportiva":
            return (
                "\n\n**═══════════════════════════════════════════════════════════════════════════════════**\n"
                "**🔬 VERIFICA APPROFONDITA (seconda passata richiesta dall'operatore)**\n"
                "**═══════════════════════════════════════════════════════════════════════════════════**\n"
                "Controlla che ogni distretto / infortunio discusso nel colloquio abbia codifica **OSIICS** coerente. "
                "**Aggiungi** voci mancanti e **correggi** incoerenze evidenti **senza** rimuovere righe già corrette.\n"
            )
        parts = [
            "\n\n**═══════════════════════════════════════════════════════════════════════════════════**",
            "**🔬 VERIFICA APPROFONDITA ICD / sintomi (seconda passata richiesta dall'operatore)**",
            "**═══════════════════════════════════════════════════════════════════════════════════**\n",
            "È disponibile una **bozza** di analisi già prodotta per questa seduta. **Mantieni** struttura SOAP e codici corretti; "
            "**integra** soprattutto ciò che manca lato **paziente (S)**.\n",
            "**Controlli obbligatori prima di chiudere il JSON:**\n",
            "1. Per **ogni** voce in `assessment.problemi_clinici` (ogni `problema_n`), verifica in `classificazione_icd` "
            "che esista almeno una riga con `fonte_codifica` ∈ {`sintomi_anamnesi`, `icf_paziente`} e **stesso** `problema_n`, "
            "che copra **sintomi** e **localizzazione** narrati (dolore, rigidità, limitazione funzionale, andatura, …).\n",
            "2. Se mancano righe, **aggiungile** (rispetta le regole §2d del prompt: non duplicare stesso stem+stesso `problema_n`+stessa `fonte_codifica`).\n",
            "3. I titoli nosografici ICD **non** bastano: se il paziente ha riferito sintomi/dolore, devono comparire anche codici sintomatici / ICF pertinenti dove le regole lo consentono.\n",
            "4. **Non** eliminare codici già corretti salvo incoerenza grave con il transcript.\n",
        ]
        frag = "".join(parts)
        if focus_problema_n is not None and mc != "sportiva":
            try:
                _pn = int(focus_problema_n)
            except (TypeError, ValueError):
                _pn = None
            if _pn is not None:
                frag += (
                    f"\n**FOCUS CHIRURGICO (richiesta operatore):** applica la verifica **principalmente** al solo "
                    f"`problema_n == {_pn}` in `assessment.problemi_clinici` e alle righe di `classificazione_icd` "
                    f"con lo **stesso** `problema_n`. Integra sintomi / codici lato **S** mancanti **per questo riferimento**. "
                    "Per gli altri `problema_n` e il resto della bozza: **non rimuovere** né riscrivere salvo incoerenza "
                    "grave con il transcript o necessità di validità JSON.\n"
                )
        if isinstance(bozza_soap, dict) and bozza_soap:
            try:
                j = json.dumps(bozza_soap, ensure_ascii=False)
            except (TypeError, ValueError):
                j = "{}"
            if len(j) > 7000:
                j = j[:7000] + "\n…[JSON troncato]…"
            frag += "\n**Bozza `analisi_soap` da integrare (non ignorare):**\n```json\n" + j + "\n```\n"
        if isinstance(bozza_codici, list) and bozza_codici:
            try:
                j2 = json.dumps(bozza_codici, ensure_ascii=False)
            except (TypeError, ValueError):
                j2 = "[]"
            if len(j2) > 5000:
                j2 = j2[:5000] + "\n…[JSON troncato]…"
            frag += "\n**Bozza `classificazione_icd` (codici già presenti):**\n```json\n" + j2 + "\n```\n"
        return frag

    @staticmethod
    def _norm_text_for_contains(value) -> str:
        text = str(value or "").lower()
        text = re.sub(r"[^a-z0-9àèéìòù]+", " ", text)
        return re.sub(r"\s+", " ", text).strip()

    @classmethod
    def _step1_bullet_already_in_text(cls, norm_base: str, norm_item: str) -> bool:
        """
        True se il bullet Step 1 è già espresso nel testo esistente (prosa Gemini o bullet precedenti).
        Evita duplicazioni tipo: paragrafo sintomi + stesso elenco sotto «Dettagli attuali…».
        """
        nb = (norm_base or "").strip()
        ni = (norm_item or "").strip()
        if not nb or not ni:
            return False
        probe = " ".join(ni.split()[:10])
        if len(probe) >= 14 and probe in nb:
            return True
        words = [w for w in ni.split() if len(w) >= 4][:28]
        if len(words) < 2:
            words = [w for w in ni.split() if len(w) >= 3][:20]
        if len(words) < 2:
            return len(ni) <= 36 and ni in nb
        hits = sum(1 for w in words if w in nb)
        return hits >= max(3, int(0.58 * len(words)))

    @classmethod
    def _append_missing_bullets(
        cls, existing, title: str, items: list[str], max_items: int = 24
    ) -> str:
        base = str(existing or "").strip()
        if not items:
            return base
        norm_base = cls._norm_text_for_contains(base)
        missing = []
        for item in items:
            short = str(item).strip()
            if not short:
                continue
            norm_item = cls._norm_text_for_contains(short)
            if not norm_item:
                continue
            if cls._step1_bullet_already_in_text(norm_base, norm_item):
                continue
            missing.append(short)
            norm_base = cls._norm_text_for_contains(
                norm_base + " " + norm_item
            )  # evita ripetizioni intra-blocco
            if len(missing) >= max_items:
                break
        if not missing:
            return base
        bullets = "\n".join(f"- {m}" for m in missing)
        ts = str(title or "").strip()
        block = f"{ts}\n{bullets}" if ts else bullets
        return f"{base}\n\n{block}".strip() if base else block

    def _rinforza_subjective_da_step1(self, soap: dict, step1_parsed: dict | None) -> dict:
        """Come nella copia storica del progetto: integra i bullet Step 1 senza rimpiazzare la S di Gemini."""
        if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
            return soap
        subjective = soap.get("subjective")
        if isinstance(subjective, str):
            try:
                subjective = json.loads(subjective)
            except Exception:
                subjective = {}
        if not isinstance(subjective, dict):
            subjective = {}

        sintomi = self._step1_items(step1_parsed, "sintomi_attuali")
        evoluzione = self._step1_items(step1_parsed, "evoluzione_rispetto_seduta_precedente")
        iter_recente = self._step1_items(step1_parsed, "storia_recente_problema_attuale")
        remoto = self._step1_items(step1_parsed, "anamnesi_patologica_remota")
        _step1_evo = (step1_parsed or {}).get("_step1_modalita") == "evolutiva"
        comorb = self._step1_items(step1_parsed, "farmaci_comorbidita_fattori_rischio")
        esami = self._step1_items(step1_parsed, "esami_referti_citati")

        desc = str(subjective.get("descrizione_sintomi") or "").strip()
        # Versioni precedenti appendevano l'iter in descrizione_sintomi: sposta in storia.
        for _pat in (
            r"(?is)\s+Dettagli\s+attuali\s+emersi\s+dall[\u2019']?estratto\s+clinico\s*:?",
            r"(?is)\s+(?:\*\*)?Iter\s+recente\s+del\s+problema\s+attuale\s*:?",
        ):
            m_cut = re.search(_pat, desc)
            if m_cut:
                desc = desc[: m_cut.start()].strip()

        try:
            from core.soap_compila_da_step1 import strip_iter_prosa_from_descrizione_sintomi

            desc = strip_iter_prosa_from_descrizione_sintomi(desc)
        except Exception:
            pass

        desc = self._append_missing_bullets(
            desc, "", sintomi, max_items=12
        )
        subjective["descrizione_sintomi"] = desc or None

        storia = str(subjective.get("storia_clinica") or "").strip()
        if evoluzione:
            storia = self._append_missing_bullets(
                storia,
                "### Evoluzione rispetto seduta precedente",
                evoluzione,
                max_items=14,
            )
        storia = self._append_missing_bullets(
            storia, "### Antecedenti patologici", remoto, max_items=30
        )
        if iter_recente:
            from core.soap_compila_da_step1 import (
                _build_iter_body_preserving_evolutivo,
                _compress_iter_anonymous_chart,
            )

            blob = "\n".join(f"- {x}" for x in iter_recente)
            comp_blob = (
                _build_iter_body_preserving_evolutivo(blob)
                if _step1_evo
                else _compress_iter_anonymous_chart(blob)
            )
            lines = [
                ln.strip().lstrip("-•* ").strip()
                for ln in comp_blob.split("\n")
                if ln.strip()
            ]
            has_iter_heading = bool(
                re.search(
                    r"(?is)^###\s+(?:Iter\s+sul\s+problema\s+attuale|"
                    r"Storia\s+recente\s+del\s+problema\s+attuale|"
                    r"Accertamenti\s+e\s+sintesi\s+anonima\s+percorsi|"
                    r"Accertamenti\s+e\s+percorsi\s+pregressi)\s*$",
                    storia,
                    re.MULTILINE,
                )
            )
            if not has_iter_heading:
                storia = self._append_missing_bullets(
                    storia,
                    "### Accertamenti e percorsi pregressi",
                    lines,
                    max_items=24,
                )
        storia = self._append_missing_bullets(
            storia,
            "### Comorbidità, fattori di rischio e terapia cronica",
            comorb,
            max_items=18,
        )
        storia = self._append_missing_bullets(
            storia, "### Esami e referti citati", esami, max_items=18
        )
        subjective["storia_clinica"] = storia or None

        try:
            from core.soap_compila_da_step1 import (
                compress_storia_iter_section_markdown,
                migrate_storia_clinica_ui_labels,
                _normalize_freeform_storia_for_cartella,
                strip_iter_prosa_from_descrizione_sintomi,
            )

            sc2 = subjective.get("storia_clinica")
            if isinstance(sc2, str) and sc2.strip():
                sc2 = migrate_storia_clinica_ui_labels(sc2)
                sc2 = compress_storia_iter_section_markdown(sc2)
                sc2 = _normalize_freeform_storia_for_cartella(sc2)
                sc2 = migrate_storia_clinica_ui_labels(sc2)
                subjective["storia_clinica"] = sc2 or None
            d2 = subjective.get("descrizione_sintomi")
            if isinstance(d2, str) and d2.strip():
                subjective["descrizione_sintomi"] = strip_iter_prosa_from_descrizione_sintomi(d2) or None
        except Exception:
            pass

        meds_existing = subjective.get("medicazioni_attuali")
        meds_items = [
            x
            for x in comorb
            if re.search(
                r"\b(farmac|cardioaspirina|statin|pressione|colesterol|metformin|metformina|antinfiammator)",
                x,
                re.I,
            )
        ]
        if meds_items:
            if isinstance(meds_existing, list):
                current = "\n".join(str(x) for x in meds_existing if str(x).strip())
            else:
                current = str(meds_existing or "").strip()
            merged = self._append_missing_bullets(
                current, "Farmaci riferiti:", meds_items, max_items=10
            )
            subjective["medicazioni_attuali"] = merged

        soap["subjective"] = subjective
        return soap

    @staticmethod
    def _hash_step1_input(testo: str) -> str:
        """Hash stabile del testo effettivamente inviato allo Step 1."""
        norm = (testo or "").strip().replace("\r\n", "\n").replace("\r", "\n")
        return hashlib.sha256(
            ("step1-clinical-extract-v12-reperti-anti-loop\n" + norm).encode("utf-8")
        ).hexdigest()

    def _ensure_step1_cache_columns(self) -> None:
        """Migrazione difensiva: alcune sessioni possono avere il modello colloqui gia inizializzato."""
        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        if db is None:
            return
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                for col, sql_type in (
                    ("step1_clinical_extract", "TEXT"),
                    ("step1_clinical_extract_json", "TEXT"),
                    ("step1_clinical_extract_hash", "TEXT"),
                    ("step1_clinical_extract_model", "TEXT"),
                    ("step1_clinical_extract_updated_at", "TIMESTAMP"),
                    ("step1_source_replaced", "INTEGER DEFAULT 0"),
                    ("step1_source_replaced_at", "TIMESTAMP"),
                    ("step1_source_original_chars", "INTEGER"),
                ):
                    try:
                        cur.execute(f"ALTER TABLE colloqui ADD COLUMN {col} {sql_type}")
                    except Exception:
                        pass
                conn.commit()
        except Exception:
            pass

    def _transcript_colloquio_for_step1(self, colloquio_id) -> str:
        """Testo colloquio grezzo per post-process lateralità Step 1."""
        if not colloquio_id:
            return ""
        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        if db is None:
            return ""
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT COALESCE(NULLIF(TRIM(testo_colloquio_grezzo), ''), testo_colloquio) "
                    "FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                row = cur.fetchone()
                return str(row[0] or "") if row and row[0] else ""
        except Exception:
            return ""

    def _rewrite_step1_json_in_db(
        self,
        colloquio_id,
        parsed: dict,
        *,
        narrativa: str | None = None,
        modello: str | None = None,
    ) -> None:
        """Riscrive `step1_clinical_extract_json` dopo sanitizzazione (fix JSON grezzo in DB)."""
        if not colloquio_id or not isinstance(parsed, dict):
            return
        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        if db is None:
            return
        self._ensure_step1_cache_columns()
        try:
            from core.step1_pipeline import sanitize_step1_parsed_inplace

            transcript = self._transcript_colloquio_for_step1(colloquio_id)
            sanitize_step1_parsed_inplace(parsed, transcript=transcript)
            parsed_json = json.dumps(parsed, ensure_ascii=False)
            narr = (narrativa or "").strip()
            with db.get_connection() as conn:
                cur = conn.cursor()
                if narr:
                    cur.execute(
                        """
                        UPDATE colloqui
                        SET step1_clinical_extract_json = ?,
                            step1_clinical_extract = ?,
                            step1_clinical_extract_hash = ?,
                            step1_clinical_extract_model = COALESCE(?, step1_clinical_extract_model),
                            step1_clinical_extract_updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (
                            parsed_json,
                            narr,
                            self._hash_step1_input(narr),
                            modello,
                            colloquio_id,
                        ),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE colloqui
                        SET step1_clinical_extract_json = ?,
                            step1_clinical_extract_updated_at = CURRENT_TIMESTAMP
                        WHERE id = ?
                        """,
                        (parsed_json, colloquio_id),
                    )
                conn.commit()
        except Exception as e:
            logger.error("Riscrittura step1_clinical_extract_json fallita: %s", e)

    def _persist_step1_extract(
        self,
        colloquio_id,
        testo_base: str,
        modello_compatibile: str,
        testo_per_soap: str,
        parsed,
    ) -> None:
        """Archivia estratto Step 1 (audit/replay). Non sostituisce il grezzo in testo_colloquio."""
        if not colloquio_id or not (testo_per_soap or "").strip():
            return
        narrativa_chk, parsed_chk, gate = self._step1_finalize_and_gate(
            testo_per_soap, parsed if isinstance(parsed, dict) else None, None
        )
        try:
            from core.config import Config

            if getattr(Config, "STEP1_OUTPUT_GATE_ENABLED", True) and not gate.get("ok"):
                logger.error(
                    "Step 1 non persistito (gate): %s",
                    "; ".join(gate.get("errors") or []),
                )
                return
        except Exception:
            pass
        testo_per_soap = narrativa_chk or testo_per_soap
        parsed = parsed_chk if isinstance(parsed_chk, dict) else parsed
        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        if db is None:
            return
        self._ensure_step1_cache_columns()
        narrativa = (testo_per_soap or "").strip()
        try:
            if isinstance(parsed, dict):
                try:
                    from core.lateralita_chiarimenti_anamnesi import (
                        preserva_lateralita_step1_pre_save_inplace,
                    )

                    transcript_pre = self._transcript_colloquio_for_step1(colloquio_id)
                    preserva_lateralita_step1_pre_save_inplace(
                        parsed,
                        db,
                        colloquio_id,
                        transcript=transcript_pre or "",
                    )
                except Exception as e:
                    logger.debug("Step 1 preserva lateralità pre-save: %s", e)
                try:
                    from core.step1_pipeline import sanitize_step1_parsed_inplace

                    transcript = self._transcript_colloquio_for_step1(colloquio_id)
                    val_save = sanitize_step1_parsed_inplace(parsed, transcript=transcript)
                    for w in val_save.warnings:
                        logger.warning("Step 1 pre-save: %s", w)
                    for err in val_save.errors:
                        logger.error("Step 1 pre-save: %s", err)
                except Exception as e:
                    logger.error("Step 1 sanitize pre-save fallita: %s", e)
            parsed_json = json.dumps(parsed, ensure_ascii=False) if isinstance(parsed, dict) else None
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE colloqui
                    SET step1_clinical_extract = ?,
                        step1_clinical_extract_json = ?,
                        step1_clinical_extract_hash = ?,
                        step1_clinical_extract_model = ?,
                        step1_clinical_extract_updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        narrativa,
                        parsed_json,
                        self._hash_step1_input(testo_base or narrativa),
                        modello_compatibile,
                        colloquio_id,
                    ),
                )
                conn.commit()
        except Exception as e:
            logger.debug("Step 1 extract non salvato in DB: %s", e)

    def _resolve_step1_modalita(
        self,
        contesto_label: str,
        paziente_id: str | None,
        colloquio_id,
    ) -> str:
        """LTR-1: evolutiva se esiste analisi precedente (stesso gate del pipeline)."""
        from core.step1_longitudinale import risolvi_modalita_step1_ltr1

        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        return risolvi_modalita_step1_ltr1(
            db=db,
            analisi_model=getattr(self, "analisi_model", None),
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            contesto_label=contesto_label or "",
        )

    def _step1_model_for_extract(self, api_key: str, modello_compatibile: str) -> str:
        """Step 1: preferisce gemini-2.5-flash (evita troncamenti JSON del lite)."""
        prefer = "gemini-2.5-flash"
        if modello_compatibile and "lite" not in str(modello_compatibile).lower():
            return modello_compatibile
        try:
            resolved = self._get_compatible_model(
                api_key, prefer, solo_scelta_utente=False
            )
            return resolved or prefer
        except Exception:
            return prefer

    def _testo_per_soap_da_step1(
        self,
        narrativa: str,
        parsed: dict | None,
        *,
        step1_applied: bool = True,
    ) -> str:
        """Testo Step 2: template strutturato da parsed se disponibile (come persist pulito)."""
        if isinstance(parsed, dict):
            try:
                from core.colloquio_archivio_testi import prepara_trascrizione_da_step1

                tpl = prepara_trascrizione_da_step1(
                    narrativa if step1_applied else "",
                    parsed,
                )
                if (tpl or "").strip():
                    return tpl.strip()
            except Exception:
                pass
        return (narrativa or "").strip()

    def _step1_annota_contesto_longitudinale(
        self,
        parsed: dict | None,
        *,
        paziente_id: str | None,
        colloquio_id,
        prev_step1: dict | None,
    ) -> None:
        if not isinstance(parsed, dict) or not paziente_id or not colloquio_id:
            return
        try:
            from core.seduta_percorso_clinico import annota_intervallo_seduta_su_step1

            db = getattr(getattr(self, "colloquio_model", None), "db", None)
            annota_intervallo_seduta_su_step1(
                parsed,
                db=db,
                paziente_id=str(paziente_id),
                colloquio_id=colloquio_id,
                baseline_step1=prev_step1,
            )
        except Exception as exc:
            logger.debug("Step 1 intervallo seduta non annotato: %s", exc)

    def _step1_postprocess_after_llm(
        self,
        parsed: dict | None,
        narrativa: str,
        *,
        testo_base: str,
        modalita_step1: str,
        prev_step1: dict | None,
    ) -> str:
        from core.step1_longitudinale import applica_ltr1_step1_postprocess_inplace

        forza_primo = (modalita_step1 or "").strip().lower() == "primo"
        narrativa, evo_w = applica_ltr1_step1_postprocess_inplace(
            parsed if isinstance(parsed, dict) else None,
            narrativa=narrativa or "",
            testo_base=testo_base,
            prev_step1=prev_step1,
            forza_primo=forza_primo,
        )
        for w in evo_w or []:
            logger.info("Step 1 LTR-1: %s", w)
        return (narrativa or "").strip()

    def _prepara_testo_step1_clinico(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        contesto_label: str = "",
        colloquio_id=None,
        paziente_id: str | None = None,
    ) -> tuple[str, bool, dict | None]:
        """
        Step 1: trasforma il transcript anonimizzato in estratto clinico pulito.

        Ritorna testo per Step 2, flag applicazione e JSON Step 1. Se fallisce, lascia
        invariato il transcript anonimizzato, cosi la generazione dettagliata resta robusta.
        """
        testo_base = (testo_proc or "").strip()
        if not testo_base or not self.GEMINI_AVAILABLE or not api_key:
            return testo_proc, False, None
        try:
            from core.clinical_extract_step1 import preprocess_transcript_for_step1

            testo_base = preprocess_transcript_for_step1(testo_base)
        except Exception:
            pass
        try:
            from core.config import Config
            from core.soap_pipeline_ec import soap_pipeline_ec_use_for_session

            db = getattr(getattr(self, "colloquio_model", None), "db", None)
            if soap_pipeline_ec_use_for_session(
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
                analisi_model=getattr(self, "analisi_model", None),
                db=db,
                contesto_label=contesto_label,
            ):
                return testo_proc, False, None
            if not getattr(Config, "STEP1_CLINICAL_EXTRACT_ENABLED", True):
                return testo_proc, False, None
        except Exception:
            pass
        modalita_step1 = self._resolve_step1_modalita(
            contesto_label, paziente_id, colloquio_id
        )
        db = getattr(getattr(self, "colloquio_model", None), "db", None)
        prev_step1 = None
        if modalita_step1 == "evolutiva" and paziente_id and colloquio_id:
            try:
                from core.step1_longitudinale import carica_baseline_step1_precedente

                prev_step1 = carica_baseline_step1_precedente(
                    db=db,
                    analisi_model=getattr(self, "analisi_model", None),
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                )
                if prev_step1:
                    logger.info(
                        "Step 1 LTR-1: baseline precedente caricata per paziente %s colloquio %s",
                        paziente_id,
                        colloquio_id,
                    )
            except Exception as e:
                logger.debug("Baseline Step 1 precedente non caricata: %s", e)
        modello_step1 = self._step1_model_for_extract(api_key, modello_compatibile)
        # Stabile genera O riusa snapshot. Consumare SEMPRE il risultato fresco:
        # non ri-lanciare lean/monolith (bug: 2× lean_cap_applied / ~40s sprecati).
        stabile_ran = False
        try:
            narrativa, elapsed, parsed, riusato = self._ottieni_step1_stabile(
                colloquio_id,
                testo_base,
                api_key,
                modello_step1,
                paziente_id=paziente_id,
                contesto_label=contesto_label,
            )
            stabile_ran = True
            has_inv = False
            if isinstance(parsed, dict):
                es0 = parsed.get("estratto_strutturato")
                has_inv = isinstance(es0, dict) and any(
                    isinstance(v, list) and any(str(x).strip() for x in v)
                    for v in es0.values()
                )
            if (narrativa or "").strip() or has_inv or isinstance(parsed, dict):
                if isinstance(parsed, dict):
                    self._step1_annota_contesto_longitudinale(
                        parsed,
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id,
                        prev_step1=prev_step1,
                    )
                    narrativa = self._step1_postprocess_after_llm(
                        parsed,
                        narrativa or "",
                        testo_base=testo_base,
                        modalita_step1=modalita_step1,
                        prev_step1=prev_step1,
                    )
                testo_per_soap = self._testo_per_soap_da_step1(narrativa, parsed)
                if testo_per_soap:
                    if not riusato:
                        try:
                            self._persist_step1_extract(
                                colloquio_id,
                                testo_base,
                                modello_step1,
                                testo_per_soap,
                                parsed if isinstance(parsed, dict) else None,
                            )
                        except Exception as pe:
                            logger.debug("Step 1 persist post-stabile: %s", pe)
                    return (
                        testo_per_soap.strip(),
                        True,
                        parsed if isinstance(parsed, dict) else None,
                    )
        except Exception as e:
            logger.warning(
                "Step 1 stabile non riusato%s: %s",
                f" [{contesto_label}]" if contesto_label else "",
                e,
            )
        # Stabile ha già tentato LLM (anche fail-fast): niente seconda chiamata Gemini.
        if stabile_ran:
            try:
                from core.step1_lean_path import empty_step1_shell, lean_fail_meta

                seed = empty_step1_shell(testo_base)
                narr_f, parsed_f, _gate = self._step1_finalize_and_gate(
                    "", seed, {}, transcript=testo_base
                )
                narr_f, parsed_f, _en = self._step1_apply_offline_enrich(
                    testo_base, narr_f, parsed_f
                )
                if isinstance(parsed_f, dict):
                    self._step1_annota_contesto_longitudinale(
                        parsed_f,
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id,
                        prev_step1=prev_step1,
                    )
                    narr_f = self._step1_postprocess_after_llm(
                        parsed_f,
                        narr_f or "",
                        testo_base=testo_base,
                        modalita_step1=modalita_step1,
                        prev_step1=prev_step1,
                    )
                testo_per_soap = self._testo_per_soap_da_step1(narr_f, parsed_f)
                if testo_per_soap:
                    try:
                        self._last_step1_guard_meta = lean_fail_meta(
                            reason="stabile_salvage_deterministic",
                            truncated=False,
                            attempts=1,
                            mode="deterministic_enrich",
                        )
                        self._last_step1_guard_meta["degraded"] = True
                    except Exception:
                        pass
                    self._persist_step1_extract(
                        colloquio_id,
                        testo_base,
                        modello_step1,
                        testo_per_soap,
                        parsed_f if isinstance(parsed_f, dict) else None,
                    )
                    return (
                        testo_per_soap.strip(),
                        True,
                        parsed_f if isinstance(parsed_f, dict) else None,
                    )
            except Exception as e:
                logger.warning("Step 1 salvage deterministico post-stabile: %s", e)
            return testo_proc, False, None
        try:
            if prev_step1 is None and modalita_step1 == "evolutiva" and paziente_id and colloquio_id:
                try:
                    from core.step1_longitudinale import carica_baseline_step1_precedente

                    prev_step1 = carica_baseline_step1_precedente(
                        db=db,
                        analisi_model=getattr(self, "analisi_model", None),
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id,
                    )
                except Exception as e:
                    logger.debug("Baseline Step 1 precedente non caricata: %s", e)

            narrativa, elapsed, parsed, guard_meta = self._run_step1_llm_extract(
                testo_base,
                api_key,
                modello_step1,
                modalita_step1=modalita_step1,
                baseline_step1=prev_step1,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
            )
            try:
                self._last_step1_guard_meta = dict(guard_meta or {})
            except Exception:
                pass
            if (guard_meta or {}).get("degraded"):
                logger.warning(
                    "Step 1 degradato (tentativi=%s, troncato=%s): %s",
                    (guard_meta or {}).get("attempts"),
                    (guard_meta or {}).get("truncated"),
                    guard_meta,
                )
                try:
                    trunc = bool((guard_meta or {}).get("truncated"))
                    msg = (
                        "Step 1 fallito per troncamento MAX_TOKENS (non connessione) — "
                        "fail-fast, continuo con inventario da grezzo / EC…"
                        if trunc
                        else "Step 1 degradato — continuo senza ritentare monolith…"
                    )
                    _emit_analisi_progress(msg, level="warning")
                except Exception:
                    pass
            if isinstance(parsed, dict):
                self._step1_annota_contesto_longitudinale(
                    parsed,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id,
                    prev_step1=prev_step1,
                )
            narrativa = self._step1_postprocess_after_llm(
                parsed if isinstance(parsed, dict) else None,
                narrativa or "",
                testo_base=testo_base,
                modalita_step1=modalita_step1,
                prev_step1=prev_step1,
            )
            testo_per_soap = self._testo_per_soap_da_step1(narrativa, parsed)
            if testo_per_soap:
                if isinstance(parsed, dict):
                    meta = parsed.get("_step1_pipeline") or {}
                    for w in meta.get("warnings") or []:
                        logger.warning("Step 1: %s", w)
                    for err in meta.get("errors") or []:
                        logger.error("Step 1: %s", err)
                    try:
                        if st.session_state.get("user"):
                            if meta.get("errors"):
                                _emit_analisi_progress(
                                    "Step 1: qualità dati insufficiente per Step 2 "
                                    f"({'; '.join(meta.get('errors')[:2])}).",
                                    level="error",
                                )
                            elif meta.get("warnings"):
                                _emit_analisi_progress(
                                    "Step 1: avvisi qualità dati — "
                                    f"{'; '.join(meta.get('warnings')[:2])}",
                                    level="warning",
                                )
                    except Exception:
                        pass
                try:
                    if st.session_state.get("user"):
                        label = f" {contesto_label}" if contesto_label else ""
                        _emit_analisi_progress(
                            f"Step 1{label} — codifica e SOAP…",
                            level="info",
                        )
                except Exception:
                    pass
                self._persist_step1_extract(
                    colloquio_id,
                    testo_base,
                    modello_step1,
                    testo_per_soap,
                    parsed if isinstance(parsed, dict) else None,
                )
                return testo_per_soap, True, parsed if isinstance(parsed, dict) else None
        except Exception as e:
            logger.warning(
                "Step 1 estratto clinico non applicato%s: %s",
                f" [{contesto_label}]" if contesto_label else "",
                e,
            )
        # Fallimento / empty: meta per banner (MAX_TOKENS ≠ connessione).
        try:
            gm = getattr(self, "_last_step1_guard_meta", None) or {}
            if gm.get("degraded") or gm.get("truncated"):
                from core.step1_lean_path import lean_fail_meta

                self._last_step1_guard_meta = lean_fail_meta(
                    reason="max_tokens" if gm.get("truncated") else "degraded",
                    truncated=bool(gm.get("truncated")),
                    attempts=int(gm.get("attempts") or 1),
                    mode=str(gm.get("mode") or "step1"),
                )
        except Exception:
            pass
        return testo_proc, False, None

    @staticmethod
    def _should_use_soap_unified_extract() -> bool:
        try:
            from core.step1_runtime_policy import soap_unified_extract_runtime_enabled

            return soap_unified_extract_runtime_enabled()
        except Exception:
            return False

    def _gemini_soap_unified_extract(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        modalita_step1: str = "primo",
        baseline_step1: Optional[dict] = None,
    ) -> tuple[str, float, Optional[dict], dict]:
        """Una chiamata LLM: estrazione completa ASR organizzata per sezioni SOAP."""
        from core.soap_unified_extract import (
            build_soap_unified_extract_prompt,
            parse_soap_unified_extract_response,
            step1_parsed_from_unified,
        )

        cap = int(getattr(Config, "SOAP_UNIFIED_EXTRACT_MAX_OUTPUT_TOKENS", 16384) or 16384)
        prompt = build_soap_unified_extract_prompt(
            testo_proc,
            modalita=modalita_step1,
            baseline_step1=baseline_step1,
        )
        try:
            _emit_analisi_progress(
                f"Estrazione clinica SOAP (unificata, fino a {cap // 1024}k token)…",
                level="info",
            )
        except Exception:
            pass
        raw_narr, secs, _parsed_raw, meta = self._gemini_step1_call(
            prompt,
            api_key,
            modello_compatibile,
            max_output_tokens=cap,
            return_meta=True,
            soap_unified=True,
            system_brief=(
                "Sei un Medical Clinical Scribe. Output: solo JSON con "
                "`estrazione_clinica_soap` (subjective/objective/assessment/plan). "
                "Estrai tutte le evidenze cliniche ancorate al transcript."
            ),
        )
        raw_txt = str((meta or {}).get("text") or raw_narr or "")
        data, errs = parse_soap_unified_extract_response(raw_txt)
        if not data:
            return "", float(secs or 0.0), None, {
                "attempts": 1,
                "final_state": "fail",
                "degraded": True,
                "errors": errs,
            }
        parsed = step1_parsed_from_unified(data, modalita=modalita_step1)
        try:
            from core.colloquio_archivio_testi import prepara_trascrizione_da_step1

            narrativa = prepara_trascrizione_da_step1("", parsed) or ""
        except Exception:
            narrativa = ""
        if not narrativa.strip():
            try:
                from core.clinical_extract_step1 import _narrativa_da_estratto_strutturato

                narrativa = _narrativa_da_estratto_strutturato(parsed) or ""
            except Exception:
                narrativa = ""
        return narrativa, float(secs or 0.0), parsed, {
            "attempts": 1,
            "final_state": "ok",
            "degraded": bool(errs),
            "unified_extract": True,
            "errors": errs,
        }

    @staticmethod
    def _should_step1_lean_compact(testo: str, modalita_step1: str) -> bool:
        """Grezzo lungo: inventario-only (no narrativa monolith)."""
        try:
            from core.step1_lean_path import lean_compact_enabled, select_step1_path

            if not lean_compact_enabled():
                return False
            return select_step1_path(
                testo, modalita_step1=modalita_step1, ec_available=False
            ) == "lean_compact"
        except Exception:
            return False

    def _run_step1_llm_extract(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        modalita_step1: str = "primo",
        baseline_step1: Optional[dict] = None,
        paziente_id: str | None = None,
        colloquio_id=None,
    ) -> tuple[str, float, Optional[dict], dict]:
        """Router unico Step1 LLM: unified → lean → narrativa-only → monolith guard.

        Usato da ``_ottieni_step1_stabile`` e fallback di ``_prepara_testo_step1_clinico``.
        Critico: lo stabile NON deve bypassare lean (altrimenti monolith lento).
        """
        if self._should_use_soap_unified_extract():
            return self._gemini_soap_unified_extract(
                testo_proc,
                api_key,
                modello_compatibile,
                modalita_step1=modalita_step1,
                baseline_step1=baseline_step1,
            )
        if self._should_step1_lean_compact(testo_proc, modalita_step1):
            return self._gemini_step1_lean_compact(
                testo_proc,
                api_key,
                modello_compatibile,
                modalita_step1=modalita_step1,
            )
        if self._should_step1_narrativa_only(testo_proc, modalita_step1):
            return self._gemini_step1_narrativa_only_long(
                testo_proc,
                api_key,
                modello_compatibile,
                modalita_step1=modalita_step1,
            )
        return self._gemini_step1_with_guard(
            testo_proc,
            api_key,
            modello_compatibile,
            modalita_step1=modalita_step1,
            baseline_step1=baseline_step1,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        )

    def _gemini_step1_lean_compact(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        modalita_step1: str = "primo",
    ) -> tuple[str, float, Optional[dict], dict]:
        """One-shot inventario clinico lean; fail-fast su MAX_TOKENS (no retry chain).

        Lean = meno token OUT inventario. Pipeline B + scrub S restano obbligatori.
        """
        from core.step1_lean_path import (
            build_step1_lean_compact_prompt,
            empty_step1_shell,
            lean_fail_meta,
            lean_max_output_tokens,
            parse_lean_compact_to_step1,
            try_deterministic_step1_inventory,
        )

        del modalita_step1  # inventario-only; modalità non cambia il prompt lean
        # Grezzo molto lungo: se enrich deterministico riempie slot critici → 0s LLM.
        try:
            det = try_deterministic_step1_inventory(testo_proc)
        except Exception:
            det = None
        if det is not None:
            narr_d, parsed_d, meta_d = det
            logger.info(
                "STEP1 lean skipped — deterministic inventory critical_ok "
                "(chars=%s, no Gemini lean)",
                len((testo_proc or "").strip()),
            )
            try:
                narr_d, parsed_d, gate_d = self._step1_finalize_and_gate(
                    narr_d, parsed_d, {}, transcript=testo_proc
                )
                meta_d["gate"] = gate_d
            except Exception:
                pass
            try:
                self._last_step1_guard_meta = dict(meta_d)
            except Exception:
                pass
            return (
                (narr_d or "").strip(),
                0.0,
                parsed_d if isinstance(parsed_d, dict) else None,
                meta_d,
            )

        cap_out = lean_max_output_tokens()
        logger.info(
            "STEP1 lean_cap_applied=%s (hard≤8192; no monolith retry inflate)",
            cap_out,
        )
        prompt = build_step1_lean_compact_prompt(testo_proc)
        try:
            _emit_analisi_progress(
                f"Step 1 lean inventario (fino a {cap_out // 1024}k token)…",
                level="info",
            )
        except Exception:
            pass
        narr_i, secs_i, _parsed_raw, meta_i = self._gemini_step1_call(
            prompt,
            api_key,
            modello_compatibile,
            max_output_tokens=cap_out,
            return_meta=True,
            lean_inventory=True,
            system_brief=(
                "Parser clinico inventario-only su dati de-identificati. "
                "SOLO JSON estratto_strutturato. Niente narrativa SOAP, nomi, date assolute, dialogo."
            ),
        )
        raw_txt = str((meta_i or {}).get("text") or "")
        narr, parsed = parse_lean_compact_to_step1(
            raw_txt or narr_i or "", transcript=testo_proc
        )
        truncated = bool((meta_i or {}).get("truncated"))
        fr = str((meta_i or {}).get("finish_reason") or "").upper()
        if fr == "MAX_TOKENS":
            truncated = True
        es = (parsed or {}).get("estratto_strutturato") if isinstance(parsed, dict) else None
        has_inv = isinstance(es, dict) and any(
            isinstance(v, list) and any(str(x).strip() for x in v) for v in es.values()
        )
        usable = bool(narr) or has_inv
        if usable:
            # Gate slot: non successo silenzioso se critici ancora vuoti dopo enrich.
            try:
                narr, parsed, gate_i = self._step1_finalize_and_gate(
                    narr, parsed, meta_i, transcript=testo_proc
                )
            except Exception:
                gate_i = {"ok": True, "errors": [], "warnings": []}
            crit = True
            if isinstance(parsed, dict):
                sc = parsed.get("_step1_slot_completeness") or {}
                if isinstance(sc, dict) and "critical_ok" in sc:
                    crit = bool(sc.get("critical_ok"))
                elif parsed.get("_step1_incomplete_for_soap"):
                    crit = False
            continue_calls = 0
            # MAX_TOKENS + inventario parziale incompleto → 1 continue (no monolith).
            try:
                from core.continue_partial_structured import (
                    continue_partial_enabled,
                    merge_partial_step1_inventory,
                    missing_step1_lists,
                )

                miss_lists = missing_step1_lists(parsed) if truncated else []
                if (
                    truncated
                    and (not crit)
                    and miss_lists
                    and continue_partial_enabled()
                ):
                    from core.continue_partial_structured import build_continue_compito

                    cont_prompt = (
                        build_continue_compito(miss_lists, kind="step1")
                        + "\n\n"
                        + (testo_proc or "")[:12000]
                    )
                    narr_c, _secs_c, _p_c, meta_c = self._gemini_step1_call(
                        cont_prompt,
                        api_key,
                        modello_compatibile,
                        max_output_tokens=min(4096, int(cap_out or 4096)),
                        return_meta=True,
                        lean_inventory=True,
                        system_brief=(
                            "CONTINUA inventario JSON parziale. Solo liste mancanti. "
                            "Non inventare. SOLO estratto_strutturato."
                        ),
                    )
                    continue_calls = 1
                    raw_c = str((meta_c or {}).get("text") or narr_c or "")
                    _n2, parsed_c = parse_lean_compact_to_step1(
                        raw_c, transcript=testo_proc
                    )
                    if isinstance(parsed_c, dict):
                        parsed = merge_partial_step1_inventory(parsed, parsed_c)
                        try:
                            narr, parsed, gate_i = self._step1_finalize_and_gate(
                                narr, parsed, meta_c or meta_i, transcript=testo_proc
                            )
                        except Exception:
                            pass
                        if isinstance(parsed, dict):
                            sc = parsed.get("_step1_slot_completeness") or {}
                            if isinstance(sc, dict) and "critical_ok" in sc:
                                crit = bool(sc.get("critical_ok"))
            except Exception as e_cont:
                logger.debug("Step1 continue_partial skip: %s", e_cont)
            meta_ok = {
                "attempts": 1 + int(continue_calls),
                "final_state": "ok" if crit and gate_i.get("ok", True) else "degraded",
                "mode": "lean_compact",
                "degraded": not (crit and gate_i.get("ok", True)),
                "truncated": truncated,
                "fail_fast": True,
                "lean_cap_applied": cap_out,
                "output_tokens": (meta_i or {}).get("output_tokens"),
                "finish_reason": (meta_i or {}).get("finish_reason"),
                "gate": gate_i,
                "continue_partial_calls": int(continue_calls),
                "lean_path": (
                    "continue_partial" if continue_calls else "accept_partial"
                ),
            }
            try:
                self._last_step1_guard_meta = dict(meta_ok)
            except Exception:
                pass
            return narr, float(secs_i or 0.0), parsed, meta_ok
        # Fail-fast: nessun 2° tentativo monolith — seed + enrich da grezzo.
        # Preferisci inventario parziale già parsato (anche thin) vs shell vuoto.
        logger.warning(
            "Step1 lean fail-fast MAX_TOKENS/empty (attempts=1) — seed+enrich, no monolith retry"
        )
        seed = (
            parsed
            if isinstance(parsed, dict) and has_inv
            else empty_step1_shell(testo_proc)
        )
        narr_f, parsed_f, gate_deg = self._step1_finalize_and_gate(
            "", seed, meta_i, transcript=testo_proc
        )
        narr_f, parsed_f, enrich_stats = self._step1_apply_offline_enrich(
            testo_proc, narr_f, parsed_f
        )
        has_after = False
        crit_ok = False
        if isinstance(parsed_f, dict):
            es2 = parsed_f.get("estratto_strutturato")
            has_after = isinstance(es2, dict) and any(
                isinstance(v, list) and any(str(x).strip() for x in v)
                for v in es2.values()
            )
            sc2 = parsed_f.get("_step1_slot_completeness") or {}
            if isinstance(sc2, dict):
                crit_ok = bool(sc2.get("critical_ok"))
        meta = lean_fail_meta(
            reason="max_tokens" if truncated else "empty_inventory",
            truncated=truncated,
            attempts=1,
            mode="lean_compact",
        )
        meta["finish_reason"] = (meta_i or {}).get("finish_reason")
        meta["output_tokens"] = (meta_i or {}).get("output_tokens")
        meta["lean_cap_applied"] = cap_out
        meta["gate"] = gate_deg
        meta["deterministic_enrich"] = bool(has_after or (narr_f or "").strip())
        if enrich_stats:
            meta["offline_enrich"] = enrich_stats
        # Inventario riusabile: non forzare re-LLM ad ogni rianalisi (snapshot degraded).
        if has_after or (narr_f or "").strip():
            meta["final_state"] = "ok" if crit_ok else "degraded"
            meta["degraded"] = not crit_ok
            meta["deterministic_salvage"] = True
        try:
            self._last_step1_guard_meta = dict(meta)
        except Exception:
            pass
        return (
            (narr_f or "").strip(),
            float(secs_i or 0.0),
            parsed_f if isinstance(parsed_f, dict) else None,
            meta,
        )

    @staticmethod
    def _should_step1_narrativa_only(testo: str, modalita_step1: str) -> bool:
        """Colloquio lungo primo: percorso narrativa-only (stile Copia). Default OFF."""
        if (modalita_step1 or "").strip().lower() == "evolutiva":
            return False
        try:
            from core.config import Config

            if not getattr(Config, "STEP1_NARRATIVA_ONLY_LONG_ENABLED", False):
                return False
            thr = int(
                getattr(Config, "STEP1_NARRATIVA_ONLY_CHAR_THRESHOLD", 25000) or 25000
            )
        except Exception:
            thr = 25000
        return len((testo or "").strip()) > thr

    def _step1_finalize_and_gate(
        self,
        narr: str,
        parsed: Optional[dict],
        meta_i: Optional[dict],
        *,
        transcript: str = "",
    ) -> tuple[str, Optional[dict], dict]:
        from core.clinical_extract_step1 import finalize_step1_narrativa_output
        from core.step1_output_gate import validate_step1_output_gate

        narr_f, parsed_f = finalize_step1_narrativa_output(narr, parsed)
        slot_stats: dict = {}
        if isinstance(parsed_f, dict):
            txt = str(
                transcript
                or parsed_f.get("_testo_colloquio_grezzo")
                or parsed_f.get("testo_colloquio_grezzo")
                or ""
            ).strip()
            if txt and not str(parsed_f.get("_testo_colloquio_grezzo") or "").strip():
                parsed_f["_testo_colloquio_grezzo"] = txt
            if txt:
                try:
                    from core.step1_slot_completeness import (
                        ensure_step1_slot_completeness_inplace,
                        merge_slot_completeness_into_gate,
                    )

                    slot_stats = ensure_step1_slot_completeness_inplace(
                        parsed_f, transcript=txt
                    )
                except Exception as exc:
                    logger.warning("Step 1 slot completeness skip: %s", exc)
                    slot_stats = {}
        try:
            from core.config import Config

            if not getattr(Config, "STEP1_OUTPUT_GATE_ENABLED", True):
                return narr_f, parsed_f, {"ok": True, "errors": [], "warnings": []}
        except Exception:
            pass
        fr = (meta_i or {}).get("finish_reason") if isinstance(meta_i, dict) else None
        gate = validate_step1_output_gate(
            narr_f,
            parsed_f,
            finish_reason=fr,
            parse_ok=bool((narr_f or "").strip()),
        )
        if slot_stats:
            try:
                from core.step1_slot_completeness import merge_slot_completeness_into_gate

                gate = merge_slot_completeness_into_gate(gate, slot_stats)
            except Exception:
                pass
        return narr_f, parsed_f, gate

    def _gemini_step1_narrativa_only_long(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        modalita_step1: str = "primo",
    ) -> tuple[str, float, Optional[dict], dict]:
        """Step 1 compatto: una chiamata JSON solo narrativa + bridge estratto."""
        from core.clinical_extract_step1 import (
            STEP1_SYSTEM_BRIEF,
            build_step1_narrativa_only_prompt,
        )
        from core.step1_bridge_copia import bridge_copia_narrativa_to_step1_parsed

        max_attempts = max(
            1, int(getattr(Config, "STEP1_GUARD_MAX_ATTEMPTS", 2) or 2)
        )
        # Narrativa-only già su input lungo: un solo tentativo (il 2° raddoppia il tempo).
        if getattr(Config, "STEP1_GUARD_SKIP_ATTEMPT2_IF_USABLE", True):
            max_attempts = 1
        cap_out = int(getattr(Config, "STEP1_MAX_OUTPUT_TOKENS", 12288) or 12288)
        prompt = build_step1_narrativa_only_prompt(testo_proc)
        retry_hint = (
            "\n\n**RETRY:** rispondi SOLO con "
            '`{"narrativa_clinica_estratta": "..."}` — sezioni ANAMNESI, OBIETTIVO, '
            "VALUTAZIONE, PLAN obbligatorie; narrativa ≤ 6.000 caratteri; niente altri campi."
        )
        total_secs = 0.0
        best: Optional[dict] = None
        last_gate: dict = {"ok": False, "errors": ["nessun tentativo"], "warnings": []}

        for i in range(1, max_attempts + 1):
            try:
                import streamlit as st

                _emit_analisi_progress(
                    f"Step 1 narrativa-only — tentativo {i}/{max_attempts}…",
                    level="info",
                )
            except Exception:
                pass
            user_prompt = prompt if i == 1 else prompt + retry_hint
            narr_i, secs_i, parsed_i, meta_i = self._gemini_step1_call(
                user_prompt,
                api_key,
                modello_compatibile,
                max_output_tokens=cap_out,
                return_meta=True,
                narrativa_only=True,
                system_brief=STEP1_SYSTEM_BRIEF,
            )
            total_secs += float(secs_i or 0.0)
            narr_i, parsed_i, gate_i = self._step1_finalize_and_gate(
                narr_i, parsed_i, meta_i, transcript=testo_proc
            )
            last_gate = gate_i
            if (narr_i or "").strip():
                try:
                    bridged = bridge_copia_narrativa_to_step1_parsed(
                        narr_i,
                        modalita=modalita_step1,
                        run_sanitize=True,
                        transcript=testo_proc,
                    )
                    if isinstance(bridged, dict):
                        parsed_i = bridged
                except Exception as e:
                    logger.warning("Step 1 bridge narrativa→estratto: %s", e)
                    if isinstance(parsed_i, dict):
                        parsed_i["narrativa_clinica_estratta"] = narr_i
                    else:
                        parsed_i = {"narrativa_clinica_estratta": narr_i}
            cand = {"narr": narr_i, "parsed": parsed_i, "gate": gate_i}
            if best is None or (
                gate_i.get("ok") and not (best.get("gate") or {}).get("ok")
            ):
                best = cand
            elif not (best.get("gate") or {}).get("ok") and len(
                (narr_i or "")
            ) > len((best.get("narr") or "")):
                best = cand
            if gate_i.get("ok"):
                return (
                    narr_i,
                    total_secs,
                    parsed_i,
                    {
                        "attempts": i,
                        "final_state": "ok",
                        "mode": "narrativa_only_long",
                        "degraded": False,
                        "gate": gate_i,
                    },
                )
            logger.warning(
                "Step 1 narrativa-only gate FAIL %s/%s: %s",
                i,
                max_attempts,
                "; ".join(gate_i.get("errors") or [])[:300],
            )

        bp = best or {"narr": "", "parsed": None}
        return (
            str(bp.get("narr") or "").strip(),
            total_secs,
            bp.get("parsed") if isinstance(bp.get("parsed"), dict) else None,
            {
                "attempts": max_attempts,
                "final_state": "degraded",
                "mode": "narrativa_only_long",
                "degraded": True,
                "gate": last_gate,
            },
        )

    def _gemini_step1_call(
        self,
        user_prompt: str,
        api_key: str,
        model: str,
        *,
        max_output_tokens: int,
        return_meta: bool = False,
        narrativa_only: bool = False,
        soap_unified: bool = False,
        lean_inventory: bool = False,
        system_brief: str | None = None,
    ):
        from core.clinical_extract_step1 import parse_step1_json_response

        if not self.GEMINI_AVAILABLE or not api_key:
            if return_meta:
                return "", 0.0, None, {"text": "", "finish_reason": None, "truncated": False, "output_tokens": None}
            return "", 0.0, None
        genai.configure(api_key=api_key)
        generation_config = {
            "temperature": 0.15,
            "top_p": 0.85,
            "top_k": 25,
            "max_output_tokens": int(max_output_tokens),
        }
        model_obj = genai.GenerativeModel(
            model_name=model,
            generation_config=generation_config,
        )
        if soap_unified:
            brief = (system_brief or "").strip() or (
                "Sei un Medical Clinical Scribe. Output: solo JSON `estrazione_clinica_soap`."
            )
            full_prompt = f"{brief}\n\n{user_prompt or ''}"
        elif lean_inventory:
            brief = (system_brief or "").strip() or (
                "Parser clinico inventario-only. SOLO JSON estratto_strutturato."
            )
            full_prompt = f"{brief}\n\n{user_prompt or ''}"
        elif narrativa_only:
            brief = (system_brief or "").strip() or (
                "Sei un Medical Clinical Scribe. Output: solo JSON con narrativa_clinica_estratta."
            )
            full_prompt = (
                f"{brief}\n\n"
                "**STEP 1 — Narrativa-only:** rispondi **solo** con "
                '`{"narrativa_clinica_estratta": "..."}` — nessun altro campo JSON.\n'
                + (user_prompt or "")
            )
        else:
            full_prompt = (
                f"{self.SYSTEM_INSTRUCTIONS}\n\n"
                "**STEP 1 — Medical Clinical Scribe: JSON con `narrativa_clinica_estratta` "
                "(sezioni ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN); **vietato** JSON `analisi_soap`, codici ICD/ICF:**\n"
                + (user_prompt or "")
            )
        t0 = time.time()
        step1_timeout = float(getattr(Config, "STEP1_RPC_TIMEOUT_SEC", 180) or 180)
        response = self._generate_content_with_rpc_timeout(
            model_obj, full_prompt, step1_timeout
        )
        elapsed = time.time() - t0
        meta = self._extract_response_meta(response)
        txt = meta.get("text") if isinstance(meta, dict) else self._extract_response_text(response)
        narr, parsed = parse_step1_json_response(txt or "")
        if isinstance(parsed, dict):
            try:
                from core.clinical_extract_step1 import dedup_and_cap_facts

                facts_raw = parsed.get("facts")
                if isinstance(facts_raw, list):
                    parsed = dict(parsed)
                    parsed["facts"] = dedup_and_cap_facts(
                        facts_raw, cap=int(getattr(Config, "STEP1_FACTS_CAP", 60) or 60)
                    )
            except Exception:
                pass
        payload = ((narr or "").strip(), elapsed, parsed if isinstance(parsed, dict) else None)
        if return_meta:
            return payload[0], payload[1], payload[2], meta if isinstance(meta, dict) else {}
        return payload

    def _gemini_clinical_extraction_step1_inner(
        self,
        user_prompt_step1: str,
        api_key: str,
        modello_compatibile: str,
    ) -> tuple[str, float, Optional[dict]]:
        """Gemini Step 1: JSON con `narrativa_clinica_estratta` e opz. `red_flags_analysis`. Ritorna (narrativa, secondi, dict_parsed)."""
        return self._gemini_step1_call(
            user_prompt_step1,
            api_key,
            modello_compatibile,
            max_output_tokens=int(getattr(Config, "STEP1_MAX_OUTPUT_TOKENS", 8192)),
            return_meta=False,
        )

    @staticmethod
    def _step1_safe_count_facts(parsed_obj: Optional[dict]) -> int:
        if not isinstance(parsed_obj, dict):
            return 0
        facts = parsed_obj.get("facts")
        if not isinstance(facts, list):
            return 0
        c = 0
        for it in facts:
            if not isinstance(it, dict):
                continue
            testo = str(it.get("testo") or it.get("label") or it.get("text") or "").strip()
            if testo:
                c += 1
        return c

    @staticmethod
    def _step1_evaluate_attempt(
        narr_i: str,
        parsed_i: Optional[dict],
        raw_txt: str,
        meta_i: Optional[dict],
        *,
        is_deg_fn,
    ) -> dict:
        """Valuta un tentativo Step1: troncamento effettivo solo se il contenuto non è recuperabile."""
        from core.clinical_extract_step1 import looks_truncated_json, synthesize_narrativa_from_parsed_step1

        narr_work = (narr_i or "").strip()
        fact_count = GeminiService._step1_safe_count_facts(parsed_i)
        if isinstance(parsed_i, dict):
            need_syn = not narr_work or (is_deg_fn and narr_work and is_deg_fn(narr_work))
            if need_syn and fact_count > 0:
                try:
                    syn = (synthesize_narrativa_from_parsed_step1(parsed_i) or "").strip()
                    if syn.strip():
                        narr_work = syn
                except Exception:
                    pass

        fact_count = GeminiService._step1_safe_count_facts(parsed_i)
        recovered = isinstance(parsed_i, dict) and (bool(narr_work) or fact_count > 0)
        truncated_raw = bool(
            (isinstance(meta_i, dict) and meta_i.get("truncated"))
            or looks_truncated_json(raw_txt)
        )
        effective_truncated = truncated_raw and not recovered
        deg_i = bool(is_deg_fn(narr_work) if (is_deg_fn and narr_work) else False)
        ok = recovered and not effective_truncated and not deg_i
        return {
            "narr": narr_work,
            "parsed": parsed_i if isinstance(parsed_i, dict) else None,
            "truncated": effective_truncated,
            "truncated_raw": truncated_raw,
            "degenerate": deg_i,
            "ok": ok,
            "fact_count": fact_count,
        }

    @staticmethod
    def _step1_pick_better(cur: Optional[dict], cand: dict) -> dict:
        if not cur:
            return cand
        c_score = (
            1 if isinstance(cur.get("parsed"), dict) else 0,
            GeminiService._step1_safe_count_facts(cur.get("parsed")),
            1 if cur.get("narr") and not cur.get("degenerate") else 0,
            len(cur.get("narr") or ""),
        )
        n_score = (
            1 if isinstance(cand.get("parsed"), dict) else 0,
            GeminiService._step1_safe_count_facts(cand.get("parsed")),
            1 if cand.get("narr") and not cand.get("degenerate") else 0,
            len(cand.get("narr") or ""),
        )
        return cand if n_score > c_score else cur

    @staticmethod
    def _step1_cap_for_input(testo_proc: str, base_cap: int, retry_cap: int) -> int:
        n = len((testo_proc or "").strip())
        try:
            threshold = int(getattr(Config, "STEP1_LONG_INPUT_CHAR_THRESHOLD", 35000) or 35000)
        except Exception:
            threshold = 35000
        if n >= threshold:
            return int(max(base_cap, retry_cap))
        return int(base_cap)

    @staticmethod
    def _step1_fallback_model(model_name: str) -> str:
        return "gemini-2.5-flash" if "lite" in str(model_name or "").lower() else "gemini-2.5-flash-lite"

    def _step2_light_codifica_model(self, modello_compatibile: str) -> str:
        """Codifica DS/ICD: modello più rapido — il corpo SOAP è già da Step 1."""
        try:
            if not getattr(Config, "STEP2_LIGHT_USE_LITE_MODEL", True):
                return modello_compatibile
        except Exception:
            pass
        m = str(modello_compatibile or "").strip()
        if "lite" in m.lower():
            return m
        return "gemini-2.5-flash-lite"

    @staticmethod
    def _step1_min_narrativa_guard() -> int:
        try:
            return int(getattr(Config, "STEP1_MIN_NARRATIVA_CHARS", 500) or 500)
        except Exception:
            return 500

    def _finalize_light_ok_from_step1_precomp(
        self,
        *,
        light_ok: bool,
        step1_applied: bool,
        soap_precomp,
        risultato: dict,
        last_err,
        warn_msg: str,
    ) -> tuple[bool, dict]:
        """Percorso stabile: SOAP da Step 1 senza seconda generazione completa."""
        if light_ok:
            return light_ok, risultato
        if not step1_applied or not self._soap_precomp_usabile(soap_precomp):
            if isinstance(soap_precomp, dict) and (
                soap_precomp.get("_soap_lock_ec") or soap_precomp.get("_soap_pipeline_ec")
            ):
                if self._soap_precomp_usabile(soap_precomp):
                    risultato = risultato if isinstance(risultato, dict) else {}
                    risultato.setdefault("pipeline_mode", "ec_soap_stable")
                    logger.warning(warn_msg, last_err)
                    return True, risultato
            return False, risultato
        from core.soap_ai_stability import stable_single_path_blocks_full_fallback

        if not stable_single_path_blocks_full_fallback(step1_applied):
            return False, risultato
        risultato = risultato if isinstance(risultato, dict) else {}
        risultato.setdefault("pipeline_mode", "step1_soap_stable")
        logger.warning(warn_msg, last_err)
        try:
            if st.session_state.get("user"):
                _emit_analisi_progress(
                    "Codifica AI incompleta: referto basato sull'estratto Step 1. "
                    "Completa codici in Codici & VAS o rianalizza.",
                    level="warning",
                )
        except Exception:
            pass
        return True, risultato

    def _build_intelligente_full_prompt(
        self,
        *,
        ctx_supplementare: str,
        testo_per_soap: str,
        contiene_note_operatore: bool,
        classificazione_section: str,
        verifica_sintomi_profonda: bool,
        bozza_soap,
        bozza_codici,
        modalita_classificazione: str,
        focus_problema_n,
    ) -> tuple[str, str, str]:
        verifica_append = ""
        if verifica_sintomi_profonda:
            verifica_append = self._append_prompt_verifica_sintomi_profonda(
                bozza_soap if isinstance(bozza_soap, dict) else None,
                bozza_codici if isinstance(bozza_codici, list) else None,
                modalita_classificazione,
                focus_problema_n=focus_problema_n,
            )
        try:
            from core.soap_browser_path import (
                build_browser_intelligente_prompt_parts,
                soap_browser_path_enabled,
            )

            if soap_browser_path_enabled():
                return build_browser_intelligente_prompt_parts(
                    testo_per_soap=testo_per_soap,
                    contiene_note_operatore=contiene_note_operatore,
                    classificazione_section=classificazione_section,
                    ctx_supplementare=ctx_supplementare or "",
                    verifica_append=verifica_append,
                )
        except Exception as e_br:
            logger.warning("Browser Medical Scribe prompt fallback a intelligente full: %s", e_br)

        sup = (ctx_supplementare or "").strip()
        sup_blk = f"{sup}\n\n" if sup else ""
        from core.legacy_direct_soap import format_intelligente_colloquio_intro

        intro = format_intelligente_colloquio_intro(
            testo_per_soap,
            contiene_note_operatore=contiene_note_operatore,
        )
        prompt_prefix = f"""{sup_blk}{intro}"""
        if verifica_append:
            prompt_prefix += verifica_append
        cache_body = self._intelligente_explicit_cache_user_text()
        prompt_suffix = self._intelligente_prompt_suffix_dynamic(classificazione_section)
        return prompt_prefix, cache_body, prompt_suffix

    @staticmethod
    def _step1_apply_offline_enrich(
        testo_proc: str,
        narr: str,
        parsed: Optional[dict],
    ) -> tuple[str, Optional[dict], dict]:
        """Merge safety-net offline su grezzo (ms, senza seconda chiamata LLM)."""
        if not isinstance(parsed, dict):
            return narr, parsed, {}
        try:
            from core.step1_completeness import enrich_step1_from_grezzo

            enriched, stats = enrich_step1_from_grezzo(testo_proc, parsed)
        except Exception as exc:
            logger.warning("Step1 offline enrich fallito: %s", exc)
            return narr, parsed, {}
        if not isinstance(enriched, dict):
            return narr, parsed, stats
        try:
            from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

            slot_stats = ensure_step1_slot_completeness_inplace(
                enriched, transcript=testo_proc
            )
            if isinstance(slot_stats, dict) and slot_stats:
                stats["slot_completeness"] = slot_stats
        except Exception as exc:
            logger.warning("Step1 slot completeness post-enrich fallito: %s", exc)
        try:
            from core.colloquio_archivio_testi import (
                sync_narrativa_organizzata_da_inventario_inplace,
            )

            if sync_narrativa_organizzata_da_inventario_inplace(enriched):
                stats["narrativa_synced_from_inventory"] = True
        except Exception:
            pass
        narr_out = str(enriched.get("narrativa_clinica_estratta") or narr or "").strip()
        if not narr_out:
            try:
                from core.clinical_extract_step1 import synthesize_narrativa_from_parsed_step1

                narr_out = (synthesize_narrativa_from_parsed_step1(enriched) or "").strip()
            except Exception:
                narr_out = narr
        # Se sync ha prodotto ANAMNESI ricca, usala al posto dello stub LLM
        try:
            from core.colloquio_archivio_testi import (
                corpi_anamnesi_sintomi_da_step1,
                patch_sezione_anamnesi_in_organizzato,
            )

            anam, sint = corpi_anamnesi_sintomi_da_step1(enriched)
            if anam or sint:
                base = narr_out or narr or ""
                patched = patch_sezione_anamnesi_in_organizzato(
                    base, anamnesi=anam, sintomi=sint
                )
                if patched and len(patched) > len(base or "") + 40:
                    narr_out = patched
                    enriched["narrativa_clinica_estratta"] = patched
                    stats["narrativa_rebuilt_from_inventory"] = True
        except Exception:
            pass
        return narr_out, enriched, stats

    def _gemini_step1_with_guard(
        self,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        modalita_step1: str = "primo",
        baseline_step1: Optional[dict] = None,
        paziente_id: str | None = None,
        colloquio_id=None,
    ) -> tuple[str, float, Optional[dict], dict]:
        # Grezzo lungo: non entrare nel monolith 8k→12k (MAX_TOKENS × retry).
        try:
            if self._should_step1_lean_compact(testo_proc, modalita_step1):
                return self._gemini_step1_lean_compact(
                    testo_proc,
                    api_key,
                    modello_compatibile,
                    modalita_step1=modalita_step1,
                )
        except Exception:
            pass
        from core.clinical_extract_step1 import build_step1_user_prompt, parse_step1_json_response

        try:
            from core.seduta_percorso_clinico import calcola_giorni_da_seduta_precedente
        except Exception:
            calcola_giorni_da_seduta_precedente = None  # type: ignore[assignment,misc]

        giorni_seduta = None
        if (
            (modalita_step1 or "").strip().lower() == "evolutiva"
            and calcola_giorni_da_seduta_precedente
            and paziente_id
            and colloquio_id
        ):
            try:
                db = getattr(getattr(self, "colloquio_model", None), "db", None)
                giorni_seduta = calcola_giorni_da_seduta_precedente(
                    db=db,
                    paziente_id=str(paziente_id),
                    colloquio_id=colloquio_id,
                    baseline_step1=baseline_step1,
                )
            except Exception:
                pass

        try:
            from core.step1_sanitize import is_degenerate as _is_deg
        except Exception:
            _is_deg = None
        max_attempts = max(1, int(getattr(Config, "STEP1_GUARD_MAX_ATTEMPTS", 2) or 2))
        base_cap = int(getattr(Config, "STEP1_MAX_OUTPUT_TOKENS", 8192) or 8192)
        retry_cap = int(getattr(Config, "STEP1_MAX_OUTPUT_TOKENS_RETRY", 16384) or 16384)
        base_prompt = build_step1_user_prompt(
            testo_proc,
            modalita=modalita_step1,
            baseline_step1=baseline_step1,
            giorni_da_seduta_precedente=giorni_seduta,
        )
        retry_hint = (
            "\n\n**RETRY:** rispondi con JSON completo e valido; "
            "narrativa ≤ 6.000 caratteri; nessun campo troncato."
        )
        best_partial = None
        total_secs = 0.0
        attempts_done = 0
        last_truncated = False
        last_degenerate = False
        for i in range(1, max_attempts + 1):
            attempts_done = i
            if i == 1:
                cap = self._step1_cap_for_input(testo_proc, base_cap, retry_cap)
                model = modello_compatibile
            elif i == 2:
                cap = retry_cap
                model = modello_compatibile
            else:
                cap = retry_cap
                model = self._step1_fallback_model(modello_compatibile)
            try:
                import streamlit as st

                _emit_analisi_progress(
                    f"Step 1 — tentativo {i}/{max_attempts} "
                    f"({model}, fino a {cap // 1024}k token output)…",
                    level="info",
                )
            except Exception:
                pass
            prompt = base_prompt if i == 1 else base_prompt + retry_hint
            narr_i, secs_i, parsed_i, meta_i = self._gemini_step1_call(
                prompt,
                api_key,
                model,
                max_output_tokens=cap,
                return_meta=True,
            )
            total_secs += float(secs_i or 0.0)
            raw_txt = str((meta_i or {}).get("text") or "") if isinstance(meta_i, dict) else ""
            if not raw_txt and isinstance(parsed_i, dict):
                try:
                    raw_txt = json.dumps(parsed_i, ensure_ascii=False)
                except Exception:
                    raw_txt = ""
            if not isinstance(parsed_i, dict):
                narr_tmp, parsed_tmp = parse_step1_json_response(raw_txt)
                if isinstance(parsed_tmp, dict):
                    parsed_i = parsed_tmp
                if not narr_i and narr_tmp:
                    narr_i = narr_tmp
            ev = self._step1_evaluate_attempt(
                narr_i,
                parsed_i,
                raw_txt,
                meta_i,
                is_deg_fn=_is_deg,
            )
            narr_i = ev["narr"]
            parsed_i = ev["parsed"]
            narr_i, parsed_i, gate_i = self._step1_finalize_and_gate(
                narr_i, parsed_i, meta_i, transcript=testo_proc
            )
            truncated_i = bool(ev["truncated"])
            deg_i = bool(ev["degenerate"])
            ok = bool(ev["ok"]) and bool(gate_i.get("ok"))
            if ev["ok"] and not gate_i.get("ok"):
                logger.warning(
                    "Step 1 guard tentativo %s: gate narrativa FAIL: %s",
                    i,
                    "; ".join(gate_i.get("errors") or [])[:300],
                )
            last_truncated = truncated_i
            last_degenerate = deg_i
            if isinstance(meta_i, dict):
                logger.info(
                    "STEP1 guard attempt=%s model=%s cap=%s finish_reason=%s output_tokens=%s "
                    "truncated_raw=%s truncated=%s recovered_facts=%s degenerate=%s ok=%s",
                    i,
                    model,
                    cap,
                    meta_i.get("finish_reason"),
                    meta_i.get("output_tokens"),
                    ev.get("truncated_raw"),
                    truncated_i,
                    ev.get("fact_count"),
                    deg_i,
                    ok,
                )
            cand = {
                "narr": narr_i,
                "parsed": parsed_i,
                "truncated": truncated_i,
                "degenerate": deg_i,
            }
            best_partial = self._step1_pick_better(best_partial, cand)
            if ok:
                narr_f, parsed_f, enrich_stats = self._step1_apply_offline_enrich(
                    testo_proc,
                    cand["narr"],
                    cand["parsed"],
                )
                meta_ok = {
                    "attempts": i,
                    "final_state": "ok",
                    "truncated": truncated_i,
                    "degenerate": deg_i,
                    "degraded": False,
                    "gate": gate_i,
                }
                if enrich_stats:
                    meta_ok["offline_enrich"] = enrich_stats
                return narr_f, total_secs, parsed_f, meta_ok
            # Fail-fast su MAX_TOKENS: niente 2°/3° monolith (minuti di hang UI).
            truncated_raw = bool(
                ev.get("truncated_raw")
                or (isinstance(meta_i, dict) and meta_i.get("truncated"))
                or str((meta_i or {}).get("finish_reason") or "").upper() == "MAX_TOKENS"
            )
            if truncated_raw:
                try:
                    fail_fast = bool(
                        getattr(Config, "STEP1_FAIL_FAST_ON_MAX_TOKENS", True)
                    )
                except Exception:
                    fail_fast = True
                if fail_fast:
                    last_truncated = True
                    logger.warning(
                        "Step1 guard fail-fast MAX_TOKENS attempt=%s — no further LLM retries",
                        i,
                    )
                    break
            # Tentativo 1 soft-fail ma già usabile → non bruciare un 2° LLM (tempo).
            # Non skippare se slot critici (S/APR/O) restano vuoti con grezzo attestante.
            _crit_ok = True
            _bp_parsed = (
                best_partial.get("parsed")
                if isinstance(best_partial, dict)
                else None
            )
            if isinstance(_bp_parsed, dict):
                _sc = _bp_parsed.get("_step1_slot_completeness") or {}
                if isinstance(_sc, dict) and "critical_ok" in _sc:
                    _crit_ok = bool(_sc.get("critical_ok"))
                elif _bp_parsed.get("_step1_incomplete_for_soap"):
                    _crit_ok = False
            if (
                i == 1
                and max_attempts > 1
                and best_partial
                and isinstance(best_partial.get("parsed"), dict)
                and not best_partial.get("truncated")
                and not best_partial.get("degenerate")
                and _crit_ok
                and len(best_partial.get("narr") or "")
                >= self._step1_min_narrativa_guard()
            ):
                try:
                    skip2 = getattr(Config, "STEP1_GUARD_SKIP_ATTEMPT2_IF_USABLE", True)
                except Exception:
                    skip2 = True
                if skip2:
                    logger.info(
                        "Step1 guard: skip tentativo 2 — output già utilizzabile (%s char narrativa)",
                        len(best_partial.get("narr") or ""),
                    )
                    break
            if (
                i == 2
                and max_attempts > 2
                and best_partial
                and isinstance(best_partial.get("parsed"), dict)
                and not best_partial.get("truncated")
                and _crit_ok
                and len(best_partial.get("narr") or "")
                >= self._step1_min_narrativa_guard()
            ):
                try:
                    skip3 = getattr(Config, "STEP1_GUARD_SKIP_ATTEMPT3_IF_USABLE", True)
                except Exception:
                    skip3 = True
                if skip3:
                    logger.info(
                        "Step1 guard: skip tentativo 3 — output già utilizzabile (%s char narrativa)",
                        len(best_partial.get("narr") or ""),
                    )
                    break
        bp = best_partial or {"narr": "", "parsed": None}
        narr_bp = str(bp.get("narr") or "").strip()
        parsed_bp = bp.get("parsed") if isinstance(bp.get("parsed"), dict) else None
        # MAX_TOKENS / empty: seed shell così enrich deterministico riempie APR/O.
        if not isinstance(parsed_bp, dict) or last_truncated:
            try:
                from core.step1_lean_path import empty_step1_shell

                seed = empty_step1_shell(testo_proc)
                if isinstance(parsed_bp, dict):
                    es0 = parsed_bp.get("estratto_strutturato")
                    if not isinstance(es0, dict):
                        parsed_bp["estratto_strutturato"] = seed["estratto_strutturato"]
                    if not str(parsed_bp.get("_testo_colloquio_grezzo") or "").strip():
                        parsed_bp["_testo_colloquio_grezzo"] = testo_proc[:200000]
                else:
                    parsed_bp = seed
            except Exception:
                if not isinstance(parsed_bp, dict):
                    parsed_bp = {
                        "_testo_colloquio_grezzo": (testo_proc or "")[:200000],
                        "estratto_strutturato": {},
                    }
        narr_bp, parsed_bp, _gate_deg = self._step1_finalize_and_gate(
            narr_bp,
            parsed_bp,
            None,
            transcript=testo_proc,
        )
        narr_f, parsed_f, enrich_stats = self._step1_apply_offline_enrich(
            testo_proc,
            narr_bp,
            parsed_bp,
        )
        meta_deg = {
            "attempts": attempts_done,
            "final_state": "degraded",
            "truncated": bool(last_truncated),
            "degenerate": bool(last_degenerate),
            "degraded": True,
            "fail_fast": bool(last_truncated),
            "gate": _gate_deg,
        }
        if last_truncated:
            meta_deg["step1_fail_reason"] = "max_tokens"
            meta_deg["reason"] = "max_tokens"
        if enrich_stats:
            meta_deg["offline_enrich"] = enrich_stats
        try:
            self._last_step1_guard_meta = dict(meta_deg)
        except Exception:
            pass
        return narr_f, total_secs, parsed_f, meta_deg

    STEP1_SNAPSHOT_SCHEMA = "step1_snapshot.v1"

    @staticmethod
    def _step1_input_hash(testo_proc: str) -> str:
        return GeminiService._hash_step1_input(testo_proc)

    def _ottieni_step1_stabile(
        self,
        colloquio_id_corrente,
        testo_proc: str,
        api_key: str,
        modello_compatibile: str,
        *,
        forza_rigenerazione: bool = False,
        paziente_id: str | None = None,
        contesto_label: str = "",
    ) -> tuple[str, float, Optional[dict], bool]:
        """
        Step 1 STABILE: estrazione clinica congelata e riusata nelle rianalisi.

        - Se il colloquio ha già uno snapshot per lo **stesso input** (hash), lo riusa
          senza richiamare l'LLM (estrazione deterministica/stabile).
        - Altrimenti esegue lo Step 1 LLM, salva lo snapshot sul colloquio e lo riusa
          da quel momento in poi.

        Ritorna (narrativa, secondi, step1_parsed, riusato).
        """
        input_hash = self._step1_input_hash(testo_proc)

        try:
            from core.step1_sanitize import is_degenerate, sanitize_step1_narrativa
        except Exception:
            is_degenerate = None
            sanitize_step1_narrativa = None

        if not forza_rigenerazione and self.colloquio_model and colloquio_id_corrente:
            try:
                snap = self.colloquio_model.get_step1_snapshot(colloquio_id_corrente)
            except Exception as e:
                logger.warning("Lettura snapshot Step 1 colloquio %s fallita: %s", colloquio_id_corrente, e)
                snap = None
            if isinstance(snap, dict) and snap.get("input_hash") == input_hash:
                if bool(snap.get("degraded")):
                    logger.info(
                        "Snapshot Step 1 colloquio %s marcato degraded: rigenero.",
                        colloquio_id_corrente,
                    )
                    snap = None
                if snap is None:
                    pass
                else:
                    narr = (snap.get("narrativa") or "").strip()
                    # Snapshot degenerato (loop ripetizione/artefatti): NON riusare, rigenera.
                    if narr and is_degenerate and is_degenerate(narr):
                        logger.warning(
                            "Snapshot Step 1 colloquio %s degenerato: lo scarto e rigenero.",
                            colloquio_id_corrente,
                        )
                        try:
                            self.colloquio_model.cancella_step1_snapshot(colloquio_id_corrente)
                        except Exception:
                            pass
                        narr = ""
                    if narr:
                        parsed = snap.get("parsed")
                        return narr, 0.0, parsed if isinstance(parsed, dict) else None, True

        modalita_step1 = self._resolve_step1_modalita(
            contesto_label, paziente_id, colloquio_id_corrente
        )
        baseline_step1 = None
        if modalita_step1 == "evolutiva" and paziente_id and colloquio_id_corrente:
            try:
                from core.step1_longitudinale import carica_baseline_step1_precedente

                db = getattr(getattr(self, "colloquio_model", None), "db", None)
                baseline_step1 = carica_baseline_step1_precedente(
                    db=db,
                    analisi_model=getattr(self, "analisi_model", None),
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                )
            except Exception as e:
                logger.debug("Baseline Step 1 guard non caricata: %s", e)

        narr, secs, parsed, guard_meta = self._run_step1_llm_extract(
            testo_proc,
            api_key,
            modello_compatibile,
            modalita_step1=modalita_step1,
            baseline_step1=baseline_step1,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id_corrente,
        )
        narr = (narr or "").strip()
        # Difesa anti-degenerazione anche sull'output fresco (oltre al filtro in parse).
        if narr and sanitize_step1_narrativa:
            narr = sanitize_step1_narrativa(narr)[0]
        if narr and self.colloquio_model and colloquio_id_corrente:
            try:
                from datetime import datetime as _dt

                self.colloquio_model.salva_step1_snapshot(
                    colloquio_id_corrente,
                    {
                        "schema": self.STEP1_SNAPSHOT_SCHEMA,
                        "input_hash": input_hash,
                        "narrativa": narr,
                        "parsed": parsed if isinstance(parsed, dict) else None,
                        "model": modello_compatibile,
                        "degraded": bool((guard_meta or {}).get("degraded")),
                        "created_at": _dt.now().isoformat(timespec="seconds"),
                    },
                )
            except Exception as e:
                logger.warning("Salvataggio snapshot Step 1 colloquio %s fallito: %s", colloquio_id_corrente, e)

        return narr, secs, parsed, False

    def _compute_red_flags_pipeline(
        self,
        testo_anonimizzato: str,
        step1_parsed: Optional[dict] = None,
        *,
        soap: Optional[dict] = None,
    ) -> list:
        """
        Match geometrico (liste + finestre) + integrazione semantica Step 1.
        Con EC: corpus solo voce paziente (Step1 normalizzato o grezzo filtrato).
        """
        from features.red_flags import RedFlagDetector

        corpus = str(testo_anonimizzato or "")
        try:
            from core.soap_pipeline_ec import soap_pipeline_ec_enabled
            from core.soap_pipeline_ec.patient_corpus import build_patient_corpus_for_red_flags

            if soap_pipeline_ec_enabled():
                normalized = None
                if isinstance(soap, dict):
                    normalized = soap.get("_step1_normalized")
                if not isinstance(normalized, dict) and isinstance(step1_parsed, dict):
                    normalized = step1_parsed.get("_step1_normalized") or step1_parsed.get(
                        "step1_normalized"
                    )
                pc = build_patient_corpus_for_red_flags(
                    testo_anonimizzato or "",
                    normalized=normalized if isinstance(normalized, dict) else None,
                )
                if pc and len(pc.strip()) >= 40:
                    corpus = pc
        except Exception:
            pass

        det = RedFlagDetector()
        geo = det.check_red_flags_automatico(corpus or "")
        rf_raw = []
        if isinstance(step1_parsed, dict):
            rf_raw = step1_parsed.get("red_flags_analysis") or step1_parsed.get("RED_FLAGS_ANALYSIS") or []
        sem, force_alta = det.integrate_semantic_red_flags(rf_raw)
        merged = det.merge_geometric_and_semantic(geo, sem)
        return det.valuta_gravita_red_flags(merged, force_alta_pairs=force_alta)

    def _red_flags_blocco_prompt_codifica(self, rflist) -> str:
        """Frammento testuale per prompt codifica (leggero o completo)."""
        if not rflist:
            return ""
        lines: list = []
        for rf in rflist:
            if isinstance(rf, dict):
                cat = str(rf.get("categoria") or "").strip()
                kw = str(rf.get("keyword") or "").strip()
                if cat or kw:
                    lines.append(f"- {cat}: {kw}".strip())
        if not lines:
            return ""
        return "**RED FLAGS (sistema / estratto):**\n" + "\n".join(lines) + "\n\n"

    def _build_trascrizione_clinica_step1(
        self,
        testo_per_soap: str,
        *,
        step1_applied: bool = False,
        step1_parsed: Optional[dict] = None,
        soap: Optional[dict] = None,
        colloquio_id_corrente=None,
    ) -> str:
        """Compone il testo organizzato Step 1 (pulito) senza persistenza."""
        from core.colloquio_archivio_testi import prepara_trascrizione_da_step1
        from core.colloquio_trascrizione_clinica import (
            normalizza_trascrizione_clinica,
            ricostruisci_trascrizione_da_soap,
            sembra_trascrizione_clinica_organizzata,
        )

        to_save = ""
        if step1_applied or isinstance(step1_parsed, dict):
            to_save = prepara_trascrizione_da_step1(
                testo_per_soap if step1_applied else "",
                step1_parsed if isinstance(step1_parsed, dict) else None,
            )
        if not to_save and step1_applied and (testo_per_soap or "").strip():
            raw = testo_per_soap.strip()
            to_save = normalizza_trascrizione_clinica(raw) or (
                raw if sembra_trascrizione_clinica_organizzata(raw) else ""
            )
        # Priorità: cartella organizzata scritta dal grezzo (campo dedicato SOAP),
        # non ricostruzione dai box S/O/A/P (che possono essere già degradati).
        if not to_save and isinstance(soap, dict):
            org = str(soap.get("trascrizione_clinica_organizzata") or "").strip()
            if org:
                norm = normalizza_trascrizione_clinica(org) or (
                    org if sembra_trascrizione_clinica_organizzata(org) else ""
                )
                if norm:
                    to_save = norm
                    try:
                        from core.soap_s_organizzazione import scrub_etichette_slash_ripetute

                        # Scrub anche dentro le sezioni (Sintomi riferiti)
                        to_save = scrub_etichette_slash_ripetute(to_save)
                    except Exception:
                        pass
        if not to_save and isinstance(soap, dict):
            to_save = ricostruisci_trascrizione_da_soap(soap)
            try:
                from core.soap_s_organizzazione import scrub_etichette_slash_ripetute

                if to_save:
                    to_save = scrub_etichette_slash_ripetute(to_save)
            except Exception:
                pass
        if not to_save:
            return ""
        try:
            from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec

            if isinstance(soap, dict) and skip_legacy_postprocess_for_ec(soap):
                ec_pulito = str(soap.get("_testo_colloquio_pulito_ec") or "").strip()
                if ec_pulito:
                    return ec_pulito
        except Exception:
            pass
        try:
            from core.step1_sanitize import sanitize_step1_narrativa

            cleaned, changed = sanitize_step1_narrativa(to_save)
            if changed and cleaned.strip():
                if colloquio_id_corrente is not None:
                    logger.info(
                        "Step 1 colloquio %s: bonifica scaffolding (%d -> %d caratteri).",
                        colloquio_id_corrente,
                        len(to_save),
                        len(cleaned),
                    )
                to_save = cleaned
        except Exception as e:
            if colloquio_id_corrente is not None:
                logger.warning(
                    "Bonifica Step 1 colloquio %s fallita: %s", colloquio_id_corrente, e
                )
        return str(to_save or "").strip()

    def _persist_colloquio_testo_clinico_step1(
        self,
        colloquio_id_corrente,
        testo_per_soap: str,
        testo_fallback: str,
        *,
        step1_applied: bool = False,
        step1_parsed: Optional[dict] = None,
        soap: Optional[dict] = None,
    ) -> str:
        """
        Aggiorna `testo_colloquio_pulito` (trascrizione organizzata Step 1).
        Restituisce il testo organizzato (anche se il salvataggio fallisce),
        così la SOAP può riallinearsi alla prosa pulita di sessione.
        """
        to_save = self._build_trascrizione_clinica_step1(
            testo_per_soap,
            step1_applied=step1_applied,
            step1_parsed=step1_parsed,
            soap=soap,
            colloquio_id_corrente=colloquio_id_corrente,
        )
        if not to_save:
            if not step1_applied and not isinstance(step1_parsed, dict) and not isinstance(soap, dict):
                logger.info(
                    "Step 1 non applicato: trascrizione organizzata colloquio %s non aggiornata (resta solo grezzo).",
                    colloquio_id_corrente,
                )
            else:
                logger.warning(
                    "Trascrizione Step 1 vuota o non strutturata per colloquio %s",
                    colloquio_id_corrente,
                )
                try:
                    if st.session_state.get("user"):
                        _emit_analisi_progress(
                            "Step 1: la trascrizione organizzata non è stata salvata "
                            "(output AI senza sezioni ANAMNESI/OBIETTIVO). La SOAP è comunque disponibile.",
                            level="warning",
                        )
                except Exception:
                    pass
            return ""
        if not self.colloquio_model or not colloquio_id_corrente:
            return to_save
        try:
            ok = self.colloquio_model.aggiorna_testo_colloquio_pulito(
                colloquio_id_corrente,
                to_save,
                origine="ai",
            )
            if ok:
                try:
                    cid = colloquio_id_corrente
                    st.session_state.pop(f"step1_bozza_svuita_{cid}", None)
                    st.session_state[f"step1_bozza_{cid}"] = to_save
                except Exception:
                    pass
            else:
                logger.warning(
                    "Salvataggio bozza Step 1 rifiutato dal modello colloquio %s",
                    colloquio_id_corrente,
                )
            return to_save
        except Exception as e:
            logger.warning("Persistenza estratto clinico Step 1 su colloquio non riuscita: %s", e)
            return to_save

    def analizza_colloquio(
        self,
        testo_colloquio,
        paziente_id,
        api_key,
        *,
        mode="auto",
        tart_model=None,
        modello_preferito="gemini-2.5-flash",
        colloquio_id_corrente=None,
        stato_rilevazione=None,
        modalita_classificazione="standard",
        tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point",
        verifica_sintomi_profonda=False,
        bozza_soap=None,
        bozza_codici=None,
        focus_problema_n=None,
    ):
        """Entry point unificato analisi colloquio (prima visita / follow-up / auto)."""
        from core.clinical_analysis_pipeline.runner import resolve_analysis_mode
        from core.clinical_analysis_pipeline.types import PipelineMode

        m = (mode or "auto").strip().lower()
        if m in ("intelligente", "first", "first_visit"):
            pm = PipelineMode.FIRST_VISIT
        elif m in ("evolutiva", "follow_up", "follow-up"):
            pm = PipelineMode.FOLLOW_UP
        else:
            pm = resolve_analysis_mode(
                modalita=m,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                analisi_model=self.analisi_model,
            )
        if pm == PipelineMode.FOLLOW_UP:
            return self.analizza_con_gemini_evolutivo(
                testo_colloquio,
                paziente_id,
                api_key,
                tart_model=tart_model,
                modello_preferito=modello_preferito,
                colloquio_id_corrente=colloquio_id_corrente,
                stato_rilevazione=stato_rilevazione,
                modalita_classificazione=modalita_classificazione,
                tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                verifica_sintomi_profonda=verifica_sintomi_profonda,
                bozza_soap=bozza_soap,
                bozza_codici=bozza_codici,
                focus_problema_n=focus_problema_n,
            )
        return self.analizza_con_gemini_intelligente(
            testo_colloquio,
            paziente_id,
            api_key,
            tart_model=tart_model,
            modello_preferito=modello_preferito,
            colloquio_id_corrente=colloquio_id_corrente,
            stato_rilevazione=stato_rilevazione,
            modalita_classificazione=modalita_classificazione,
            tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
            verifica_sintomi_profonda=verifica_sintomi_profonda,
            bozza_soap=bozza_soap,
            bozza_codici=bozza_codici,
            focus_problema_n=focus_problema_n,
        )

    def analizza_con_gemini_intelligente(
        self,
        testo_colloquio,
        paziente_id,
        api_key,
        tart_model=None,
        modello_preferito="gemini-2.5-flash",
        colloquio_id_corrente=None,
        stato_rilevazione=None,
        modalita_classificazione="standard",
        tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point",
        verifica_sintomi_profonda=False,
        bozza_soap=None,
        bozza_codici=None,
        focus_problema_n=None,
        frozen_step1_session=None,
        skip_persist_step1_pulito: bool = False,
        solo_valutazione: bool = False,
    ):
        
        """
        🔥 VERSIONE INTELLIGENTE CON PRIVACY BY DESIGN
        
        Implementa:
        - Verifica consenso GDPR (solo per Fase 2, non per Fase 1)
        - Anonimizzazione dati prima invio API (con calcolo preciso date relative)
        - System instructions privacy
        - Audit log
        
        Args:
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
            verifica_sintomi_profonda: seconda passata con bozza SOAP/codici in prompt per sintomi mancanti
            bozza_soap / bozza_codici: output precedente (solo se verifica_sintomi_profonda)
            focus_problema_n: se valorizzato (solo ICD/standard), istruzioni mirate a quel `problema_n`
            solo_valutazione: Step 2 dedicato — scheda Prescrizione da Step 1 (no ICD/DS completo)
        """
        if not self.GEMINI_AVAILABLE or not api_key:
            st.warning("Gemini non disponibile - usando analisi di fallback")
            return self._analisi_fallback_basica(), [], 2.0, None

        _grezzo_sessione = (testo_colloquio or "").strip()
        
        # 🔒 FASE 2 - Verifica endpoint EEA opzionale (nessun warning in UI; configurazione a carico dell'operatore)
        # _verifica_endpoint_eea() disponibile per check programmatico se necessario

        # 🔒 PRIVACY BY DESIGN - Step 1: Verifica Consenso (solo per Fase 2, non per Fase 1)
        # ✅ FASE 1: Dati sintetici - Nessun consenso GDPR richiesto
        # ✅ FASE 2: Dati reali - Consenso GDPR obbligatorio (tutti i ruoli, incluso admin)
        
        # Verifica fase progetto utente
        user_fase = None
        try:
            from core.auth import AuthManager
            from core.database import DatabaseManager

            # Usa Config di modulo (non re-import locale): altrimenti un fail
            # prima dell'import rende Config UnboundLocalError più avanti.
            user_id = st.session_state.get('user', {}).get('user_id')
            if user_id:
                db = DatabaseManager(Config.DB_PATH)
                auth_manager = AuthManager(db)
                user_fase = auth_manager.get_user_fase_progetto(user_id)
        except Exception:
            pass
        
        # ✅ Verifica consenso SOLO per Fase 2 (dati reali), non per Fase 1 (dati sintetici)
        if user_fase == 'Fase 2' and self.consent_manager:
            if not self.consent_manager.verifica_consenso_ai(paziente_id, self.VERSIONE_INFORMATIVA_PRIVACY):
                st.error("❌ Consenso GDPR non valido o non aggiornato. Impossibile procedere con analisi AI.")
                st.info("💡 Il paziente deve fornire consenso esplicito per l'analisi AI dei dati sanitari.")
                st.info("📍 **Nota:** In Fase 1 (Sandbox) non è richiesto consenso perché si utilizzano solo dati sintetici.")
                return {}, [], 0.0, None

        mp_base = (modello_preferito or "").replace("models/", "")
        solo = mp_base in gemini_model_ids_set()
        # browser_grezzo: default flash-lite salvo override esplicito/UI/env.
        try:
            from core.soap_browser_path import soap_browser_path_enabled
            from core.gemini_model_prefs import resolve_browser_grezzo_modello

            if soap_browser_path_enabled():
                modello_preferito = resolve_browser_grezzo_modello(modello_preferito)
                mp_base = (modello_preferito or "").replace("models/", "")
                solo = mp_base in gemini_model_ids_set()
                logger.info(
                    "browser_grezzo modello risolto=%s (default lite salvo override)",
                    modello_preferito,
                )
        except Exception:
            pass
        modello_compatibile = self._get_compatible_model(
            api_key, modello_preferito, solo_scelta_utente=solo
        )

        from core.clinical_analysis_pipeline.session import prepare_colloquio_session
        from core.clinical_extract_step1 import step2_tart_reminder_block, build_clinical_source_document

        def _ui_cap_intel(msg: str) -> None:
            if not st.session_state.get("user"):
                return
            if msg.startswith("Repository pulito"):
                _emit_analisi_progress("Repository pronto — codifica e SOAP…", level="info")
            elif msg.startswith("Step 1 completato"):
                _emit_analisi_progress(msg, level="info")
            else:
                _emit_analisi_progress(msg, level="info")

        if frozen_step1_session is not None:
            _prep_intel = frozen_step1_session
        else:
            _prep_intel = prepare_colloquio_session(
                self,
                testo_colloquio=testo_colloquio,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                api_key=api_key,
                modello_compatibile=modello_compatibile,
                contesto_label="analisi",
                ui_caption=_ui_cap_intel,
            )
        if not (_prep_intel.testo_anonimizzato or "").strip():
            st.error("❌ Errore durante anonimizzazione dati")
            return {}, [], 0.0, None

        testo_anonimizzato = _prep_intel.testo_anonimizzato
        testo_proc = _prep_intel.testo_proc
        testo_per_soap = _prep_intel.testo_per_soap
        step1_applied = _prep_intel.step1_applied
        step1_parsed_intel = _prep_intel.step1_parsed
        red_flags_post_step1_intel = _prep_intel.red_flags
        _skip_s1 = _prep_intel.skip_step1
        _s1_source = _prep_intel.step1_source or "grezzo"
        step2_rem = step2_tart_reminder_block()

        if colloquio_id_corrente and self.colloquio_model:
            try:
                from core.colloquio_grezzo_diagnostica import (
                    diagnostica_grezzo_colloquio,
                    messaggio_errore_analisi_grezzo,
                )

                _coll_diag_i = self.colloquio_model.get_colloquio_by_id(colloquio_id_corrente) or {}
                _diag_gi = diagnostica_grezzo_colloquio(_coll_diag_i)
                if _diag_gi.get("blocca_analisi"):
                    _emit_analisi_progress(
                        messaggio_errore_analisi_grezzo(_diag_gi),
                        level="warning",
                    )
                elif _diag_gi.get("stato") == "corto":
                    _emit_analisi_progress(
                        f"⚠ {_diag_gi.get('titolo')}: {_diag_gi.get('messaggio')}",
                        level="warning",
                    )
            except Exception:
                pass

        # ✅ 🆕 CARICA APPRENDIMENTI DA FEEDBACK (query sull'estratto denso se disponibile)
        from features.evolutive_analysis import EvolutiveAnalysis
        evolutive_analysis = EvolutiveAnalysis(self.colloquio_model.db if self.colloquio_model else None)
        apprendimenti = evolutive_analysis.carica_apprendimenti_rilevanti(
            testo_per_soap,
            tipo_contenuto="analisi_soap",
            limit=self.APPRENDIMENTI_PROMPT_LIMIT
        )
        apprendimenti_testo = ""
        if apprendimenti:
            apprendimenti_testo = "\n\n**═══════════════════════════════════════════════════════════════════════════════════**\n"
            apprendimenti_testo += "**📚 ESEMPI CORRETTI DAL SISTEMA DI APPRENDIMENTO (basati su feedback positivi):**\n"
            apprendimenti_testo += "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
            for idx, app in enumerate(apprendimenti, 1):
                apprendimenti_testo += f"**Esempio {idx}:** {app}\n\n"
            apprendimenti_testo += "**Usa questi esempi come riferimento per migliorare la qualità dell'analisi.**\n"
        
        contiene_note_operatore = "NOTE AGGIUNTIVE DELL'OPERATORE" in testo_proc.upper() or "═══════════════════════════════════════════════════════════════════════════════════" in testo_proc
        classificazione_section = self._costruisci_sezione_classificazione(modalita_classificazione)

        try:
            genai.configure(api_key=api_key)
            from core.soap_ai_stability import soap_pipeline_generation_config

            _s2_max = int(getattr(Config, "STEP2_MAX_OUTPUT_TOKENS", 12288) or 12288)
            _s2_light = int(getattr(Config, "STEP2_MAX_OUTPUT_TOKENS_LIGHT", 9216) or 9216)
            generation_config = soap_pipeline_generation_config(
                light=False, max_output_tokens=_s2_max
            )
            generation_config_light = soap_pipeline_generation_config(
                light=True, max_output_tokens=_s2_light
            )

            from core.clinical_analysis_pipeline.context_builders import (
                CodificaContextParams,
                build_codifica_supplementare_context,
            )
            from core.clinical_analysis_pipeline.runner import build_soap_precomp_from_step1

            _ctx_intel = build_codifica_supplementare_context(
                self,
                CodificaContextParams(
                    paziente_id=paziente_id or "",
                    colloquio_id=colloquio_id_corrente,
                    testo_per_soap=testo_per_soap,
                    modalita_classificazione=modalita_classificazione,
                    include_evolutivo=False,
                    apprendimenti_testo=apprendimenti_testo,
                    step2_reminder=step2_rem,
                    red_flags_prompt=self._red_flags_blocco_prompt_codifica(
                        red_flags_post_step1_intel
                    ),
                    allow_cross_colloquio_anchor=False,
                    light_minimal=True,
                ),
            )
            _ctx_intel_full = build_codifica_supplementare_context(
                self,
                CodificaContextParams(
                    paziente_id=paziente_id or "",
                    colloquio_id=colloquio_id_corrente,
                    testo_per_soap=testo_per_soap,
                    modalita_classificazione=modalita_classificazione,
                    include_evolutivo=False,
                    apprendimenti_testo=apprendimenti_testo,
                    step2_reminder=step2_rem,
                    red_flags_prompt=self._red_flags_blocco_prompt_codifica(
                        red_flags_post_step1_intel
                    ),
                    allow_cross_colloquio_anchor=False,
                    light_minimal=False,
                ),
            )
            _light_codifica_ctx_intel = _ctx_intel.supplementare

            soap_precomp, use_step1_soap, _objective_snapshot_intel = build_soap_precomp_from_step1(
                self,
                testo_per_soap=testo_per_soap,
                paziente_id=paziente_id or "",
                step1_applied=step1_applied,
                step1_parsed=step1_parsed_intel,
                modalita_classificazione=modalita_classificazione,
            )
            # EC solo prima visita; follow-up → precomp monolith + LTR-1
            # Browser path: grezzo→Gemini ha priorità su EC/Step1-codifica.
            from core.soap_browser_path import (
                log_soap_path,
                resolve_gemini_soap_body,
                should_skip_step1_soap_overwrite,
                soap_browser_path_enabled,
            )

            _browser_path_intel = soap_browser_path_enabled()
            _use_ec_intel = False
            if not _browser_path_intel:
                try:
                    from core.soap_pipeline_ec import soap_pipeline_ec_use_for_session

                    _db_intel_ec = (
                        getattr(self.colloquio_model, "db", None)
                        if self.colloquio_model
                        else None
                    )
                    _use_ec_intel = soap_pipeline_ec_use_for_session(
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id_corrente,
                        step1_parsed=step1_parsed_intel,
                        analisi_model=getattr(self, "analisi_model", None),
                        db=_db_intel_ec,
                        contesto_label="analisi",
                    )
                except Exception:
                    _use_ec_intel = False
            if _use_ec_intel:
                _prev_ec = self._carica_soap_ec_precedente(colloquio_id_corrente)
                soap_precomp = _prev_ec if isinstance(_prev_ec, dict) and _prev_ec else {}
                use_step1_soap = bool(soap_precomp.get("_soap_pipeline_ec"))
            from core.step1_runtime_policy import should_use_step1_soap_body

            if _browser_path_intel:
                use_step1_soap = False
            use_step1_soap = should_use_step1_soap_body(
                step1_applied=step1_applied,
                use_step1_soap=use_step1_soap,
            )
            testo_gemini_soap = resolve_gemini_soap_body(
                testo_proc=testo_proc or "",
                testo_anonimizzato=testo_anonimizzato or "",
                testo_per_soap=testo_per_soap or "",
                step1_applied=step1_applied,
            )
            log_soap_path(
                step1_inventory=bool(step1_applied),
                step1_source=_s1_source or "",
                body_chars=len(testo_gemini_soap or ""),
                body_kind="grezzo" if _browser_path_intel else "step1_or_grezzo",
                passaggio_leggero=False,
                paziente_id=paziente_id or "",
                colloquio_id=colloquio_id_corrente,
            )
            soap_step1_subjective = soap_precomp
            # Canone EC: Extract→Compile PRIMA della codifica (solo prima visita).
            if _use_ec_intel:
                try:
                    _emit_analisi_progress(
                        "Extract→Compile (canone EC)…",
                        level="info",
                    )
                except Exception:
                    pass
                try:
                    soap_precomp = self._apply_pipeline_ec_body(
                        soap_precomp if isinstance(soap_precomp, dict) else {},
                        api_key=api_key,
                        modello_compatibile=modello_compatibile,
                        colloquio_id=colloquio_id_corrente,
                        testo_fallback=testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or "",
                        evolutiva=False,
                    )
                    if isinstance(soap_precomp, dict) and soap_precomp.get(
                        "_soap_pipeline_ec"
                    ):
                        soap_step1_subjective = soap_precomp
                        _ds_ec = (
                            (soap_precomp.get("subjective") or {}).get(
                                "descrizione_sintomi"
                            )
                            if isinstance(soap_precomp.get("subjective"), dict)
                            else ""
                        )
                        if str(_ds_ec or "").strip():
                            use_step1_soap = True
                except Exception as e_ec:
                    logger.warning("Pipeline EC pre-codifica skip: %s", e_ec)
            if _browser_path_intel:
                use_step1_soap = False
            light_model = self._step2_light_codifica_model(modello_compatibile)

            # Flag Solo Valutazione: da kwargs o da profilo_percorso_json del colloquio
            if not solo_valutazione and colloquio_id_corrente and self.colloquio_model:
                try:
                    from core.solo_valutazione import is_solo_valutazione

                    _coll_sv = self.colloquio_model.get_colloquio_by_id(colloquio_id_corrente)
                    if _coll_sv and is_solo_valutazione(_coll_sv.get("profilo_percorso_json")):
                        solo_valutazione = True
                except Exception:
                    pass

            start_time = time.time()
            max_retries = max(1, int(getattr(Config, "STEP2_MAX_RETRIES", 3) or 3))
            light_retries = max(
                1, int(getattr(Config, "STEP2_LIGHT_MAX_RETRIES", 1) or 1)
            )
            retry_delay = 2
            timeout_seconds = float(
                getattr(Config, "STEP2_RPC_TIMEOUT_SEC", self.GEMINI_RPC_TIMEOUT_SEC)
                or self.GEMINI_RPC_TIMEOUT_SEC
            )

            response = None
            risultato: dict = {}
            light_ok = False
            attempted_light_path = False
            last_light_err = None
            prompt_prefix = ""
            cache_body = ""
            prompt_suffix = ""

            if solo_valutazione and isinstance(soap_precomp, dict):
                from core.solo_valutazione import assembla_soap_solo_valutazione

                _emit_analisi_progress(
                    "Solo Valutazione: assemblaggio scheda Prescrizione…",
                    level="info",
                )
                soap_precomp = assembla_soap_solo_valutazione(
                    soap_precomp, testo_per_soap or testo_anonimizzato or ""
                )
                risultato = {
                    "analisi_soap": soap_precomp,
                    "codici_icd": [],
                    "disfunzioni_somatiche": [],
                }
                light_ok = True
                attempted_light_path = True
                use_step1_soap = True
            elif use_step1_soap:
                attempted_light_path = True
                _emit_analisi_progress("Codifica ICD e disfunzioni somatiche…", level="info")
                for attempt in range(light_retries):
                    try:
                        response, risultato, codifica_ok = self._gemini_classificazione_ds_tp_da_estratto(
                            modello_compatibile=light_model,
                            generation_config=generation_config_light,
                            testo_per_soap=testo_per_soap,
                            modalita_classificazione=modalita_classificazione,
                            timeout_seconds=timeout_seconds,
                            verifica_sintomi_profonda=verifica_sintomi_profonda,
                            bozza_soap=bozza_soap,
                            bozza_codici=bozza_codici,
                            focus_problema_n=focus_problema_n,
                            include_evolutivo_block=False,
                            contesto_codifica_supplementare=_light_codifica_ctx_intel,
                        )
                        if codifica_ok:
                            light_ok = True
                            break
                    except exceptions.DeadlineExceeded as e:
                        last_light_err = e
                        if attempt < light_retries - 1:
                            time.sleep(retry_delay * (attempt + 1))
                    except Exception as e:
                        last_light_err = e
                        if attempt < light_retries - 1:
                            time.sleep(retry_delay * (attempt + 1))
                        else:
                            logger.warning("Codifica leggera post-Step1 fallita: %s", e)

            if not light_ok:
                light_ok, risultato = self._finalize_light_ok_from_step1_precomp(
                    light_ok=light_ok,
                    step1_applied=step1_applied,
                    soap_precomp=soap_precomp,
                    risultato=risultato,
                    last_err=last_light_err,
                    warn_msg="Codifica incompleta: SOAP da estratto Step 1. %s",
                )

            _phased_ok = False
            if not light_ok:
                if _browser_path_intel:
                    _verifica_br = ""
                    if verifica_sintomi_profonda:
                        _verifica_br = self._append_prompt_verifica_sintomi_profonda(
                            bozza_soap if isinstance(bozza_soap, dict) else None,
                            bozza_codici if isinstance(bozza_codici, list) else None,
                            modalita_classificazione,
                            focus_problema_n=focus_problema_n,
                        )
                    from core.soap_browser_path import browser_prompt_extras_for_system

                    _sesso_extra_br = self._sesso_prompt_extra(paziente_id)
                    _ctx_sup_br = "\n\n".join(
                        p
                        for p in (
                            (_ctx_intel_full.supplementare or "").strip(),
                            (_sesso_extra_br or "").strip(),
                        )
                        if p
                    )
                    _extra_sys_br = browser_prompt_extras_for_system(
                        ctx_supplementare=_ctx_sup_br,
                        verifica_append=_verifica_br,
                        transcript=testo_gemini_soap or testo_per_soap or "",
                    )
                    # Budget LLM di sessione browser: reset prima della 1ª call.
                    try:
                        self._browser_session_llm_calls = 0
                    except Exception:
                        pass
                    # Path A (phased) opt-in: S→O→ICD→A→P when ANETOMY_SOAP_PHASED=1.
                    # Default OFF → monolite browser_grezzo (+ Pipeline B if on).
                    # On Path A failure: fail loud (Riprendi) — never silent monolite
                    # salvage that impoverishes S (continue_partial / anti-shrink mash).
                    _phased_attempted = False
                    _phased_fail_err = None
                    try:
                        from core.soap_phased_pipeline import phased_soap_enabled

                        if phased_soap_enabled():
                            from core.soap_browser_path import browser_max_output_tokens

                            _phased_attempted = True
                            _emit_analisi_progress(
                                "SOAP Path A phased S→O→codici→A→P…",
                                level="info",
                            )
                            risultato = self._run_phased_browser_soap(
                                api_key=api_key,
                                modello_compatibile=modello_compatibile,
                                testo_trascrizione=(
                                    testo_gemini_soap or testo_per_soap or ""
                                ),
                                contiene_note_operatore=contiene_note_operatore,
                                max_output_tokens=browser_max_output_tokens(),
                                timeout_seconds=timeout_seconds,
                            )
                            _phased_ok = True
                            _used_ctx_cache = False
                            response = None
                    except Exception as e_phased:
                        _phased_ok = False
                        _phased_fail_err = e_phased
                        logger.error(
                            "PATH_A_FAIL path=browser_grezzo phased failed — "
                            "NO monolite salvage (prefer Riprendi analisi): %s",
                            e_phased,
                        )
                        try:
                            _emit_analisi_progress(
                                "Analisi Path A (SOAP phased) non riuscita. "
                                "Il colloquio è salvato — usa Riprendi analisi "
                                "(niente fallback monolite).",
                                level="warning",
                            )
                        except Exception:
                            pass
                    if not _phased_ok and _phased_attempted:
                        _t_fail = time.time() - start_time
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp if "soap_precomp" in locals() else None,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=_t_fail,
                            transcript=(
                                testo_gemini_soap or testo_per_soap or ""
                            ),
                            reason="path_a_failed",
                            dettaglio=(
                                f"path_a_failed: {_phased_fail_err}"
                            ),
                        )
                    if not _phased_ok:
                        # Path A OFF → monolite browser_grezzo unchanged.
                        for attempt in range(max_retries):
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=testo_gemini_soap or testo_per_soap or "",
                                    contiene_note_operatore=contiene_note_operatore,
                                    extra_system_context=_extra_sys_br,
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                )
                                _used_ctx_cache = False
                                break
                            except exceptions.DeadlineExceeded as e:
                                if attempt < max_retries - 1:
                                    wait_time = retry_delay * (attempt + 1)
                                    logger.warning(
                                        f"⏱️ Timeout tentativo {attempt + 1}/{max_retries}. Riprovo tra {wait_time}s..."
                                    )
                                    if st.session_state.get("user"):
                                        _emit_analisi_progress(
                                            f"⏱️ Timeout durante l'analisi. Riprovo tra {wait_time} secondi…",
                                            level="warning",
                                        )
                                    time.sleep(wait_time)
                                else:
                                    logger.error(f"❌ Timeout dopo {max_retries} tentativi")
                                    if st.session_state.get("user"):
                                        st.error(
                                            "❌ Timeout dopo 3 tentativi. Il prompt potrebbe essere troppo lungo o complesso. Prova a ridurre la lunghezza del colloquio o riprova più tardi."
                                        )
                                    raise
                            except Exception as e:
                                error_str = str(e).lower()
                                if attempt < max_retries - 1 and (
                                    "timeout" in error_str
                                    or "504" in error_str
                                    or "deadline" in error_str
                                ):
                                    wait_time = retry_delay * (attempt + 1)
                                    logger.warning(
                                        f"⚠️ Errore temporaneo tentativo {attempt + 1}/{max_retries}: {e}. Riprovo tra {wait_time}s..."
                                    )
                                    if st.session_state.get("user"):
                                        _emit_analisi_progress(
                                            f"⚠️ Errore temporaneo. Riprovo tra {wait_time} secondi…",
                                            level="warning",
                                        )
                                    time.sleep(wait_time)
                                else:
                                    raise
                else:
                    prompt_prefix, cache_body, prompt_suffix = self._build_intelligente_full_prompt(
                        ctx_supplementare=_ctx_intel_full.supplementare,
                        testo_per_soap=testo_gemini_soap or testo_per_soap,
                        contiene_note_operatore=contiene_note_operatore,
                        classificazione_section=classificazione_section,
                        verifica_sintomi_profonda=verifica_sintomi_profonda,
                        bozza_soap=bozza_soap,
                        bozza_codici=bozza_codici,
                        modalita_classificazione=modalita_classificazione,
                        focus_problema_n=focus_problema_n,
                    )
                    for attempt in range(max_retries):
                        try:
                            response, _used_ctx_cache = self._generate_intelligente_with_optional_context_cache(
                                api_key,
                                modello_compatibile,
                                generation_config,
                                prompt_prefix,
                                cache_body,
                                prompt_suffix,
                                timeout_seconds,
                            )
                            break  # Successo, esci dal loop
                        except exceptions.DeadlineExceeded as e:
                            if attempt < max_retries - 1:
                                wait_time = retry_delay * (attempt + 1)
                                logger.warning(f"⏱️ Timeout tentativo {attempt + 1}/{max_retries}. Riprovo tra {wait_time}s...")
                                if st.session_state.get('user'):
                                    _emit_analisi_progress(
                                        f"⏱️ Timeout durante l'analisi. Riprovo tra {wait_time} secondi…",
                                        level="warning",
                                    )
                                time.sleep(wait_time)
                            else:
                                logger.error(f"❌ Timeout dopo {max_retries} tentativi")
                                # Mostra messaggio più dettagliato all'utente
                                if st.session_state.get('user'):
                                    st.error("❌ Timeout dopo 3 tentativi. Il prompt potrebbe essere troppo lungo o complesso. Prova a ridurre la lunghezza del colloquio o riprova più tardi.")
                                raise
                        except ValueError as e:
                            error_str = str(e).lower()
                            # Se request_options non è supportato, ignora e usa chiamata standard
                            if "unknown field" in error_str and "request_options" in error_str:
                                logger.warning("⚠️ request_options non supportato in questa versione, uso chiamata standard")
                                try:
                                    response, _used_ctx_cache = self._generate_intelligente_with_optional_context_cache(
                                        api_key,
                                        modello_compatibile,
                                        generation_config,
                                        prompt_prefix,
                                        cache_body,
                                        prompt_suffix,
                                        timeout_seconds,
                                    )
                                    break
                                except Exception as e2:
                                    if attempt < max_retries - 1:
                                        wait_time = retry_delay * (attempt + 1)
                                        time.sleep(wait_time)
                                        continue
                                    else:
                                        raise
                            else:
                                raise
                        except Exception as e:
                            error_str = str(e).lower()
                            if attempt < max_retries - 1 and ("timeout" in error_str or "504" in error_str or "deadline" in error_str):
                                wait_time = retry_delay * (attempt + 1)
                                logger.warning(f"⚠️ Errore temporaneo tentativo {attempt + 1}/{max_retries}: {e}. Riprovo tra {wait_time}s...")
                                if st.session_state.get('user'):
                                    _emit_analisi_progress(
                                        f"⚠️ Errore temporaneo. Riprovo tra {wait_time} secondi…",
                                        level="warning",
                                    )
                                time.sleep(wait_time)
                            else:
                                raise
            
            analysis_time = time.time() - start_time
            analysis_time_ms = int(analysis_time * 1000)
            _t_post0 = time.perf_counter()
            try:
                from ui.analysis_status import record_analysis_timing

                _br_meta_t = getattr(self, "_last_browser_grezzo_meta", None) or {}
                _gemini_ms = int(_br_meta_t.get("duration_ms") or 0) or analysis_time_ms
                record_analysis_timing("gemini", _gemini_ms / 1000.0)
                record_analysis_timing("codifica", analysis_time)
                _emit_analisi_progress("Codifica completata — finalizzazione SOAP…", level="info")
                logger.info(
                    "PHASE_TIMING path=%s fase=gemini duration_ms=%s modello=%s "
                    "llm_calls=%s lean_path=%s",
                    (
                        "browser_grezzo"
                        if locals().get("_browser_path_intel")
                        else "step1_codifica"
                    ),
                    _gemini_ms,
                    modello_compatibile,
                    _br_meta_t.get("llm_calls"),
                    _br_meta_t.get("lean_path"),
                )
            except Exception:
                pass
            
            # 🆕 Estrai metadati token e calcola costi
            token_data = TokenCostTracker.extract_usage_metadata(response)
            cost_data = None
            if token_data:
                cost_data = TokenCostTracker.calculate_cost(
                    model_name=modello_compatibile,
                    prompt_token_count=token_data['prompt_token_count'],
                    candidates_token_count=token_data['candidates_token_count'],
                    thoughts_token_count=token_data.get('thoughts_token_count', 0),
                    cached_content_token_count=token_data.get('cached_content_token_count', 0)
                )
                
                logger.info(
                    "Token usage: %s | Cost: %s",
                    token_data,
                    TokenCostTracker.format_cost(cost_data),
                )
            
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            
            # 🔒 PRIVACY BY DESIGN - Audit Log (con token, costi e user_id)
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id per tracciare costi personali
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=True,
                    tempo_impiegato_ms=analysis_time_ms,
                    errori=None,
                    token_data=token_data,  # 🆕 Aggiungi token data
                    cost_data=cost_data     # 🆕 Aggiungi cost data
                )

            output_tokens = token_data.get('candidates_token_count') if token_data else None

            if light_ok and isinstance(soap_precomp, dict):
                soap = soap_precomp
                txt_light = self._extract_response_text(response) or ""
                self._log_analisi_response_stats(
                    tipo_analisi="principale_step1_codifica",
                    response_chars=len(txt_light),
                    json_chars=len(json.dumps(risultato, ensure_ascii=False)) if risultato else 0,
                    output_tokens=output_tokens,
                    json_parse_ok=True,
                    duration_ms=analysis_time_ms,
                    modello=modello_compatibile,
                )
                if st.session_state.get("user"):
                    _emit_analisi_progress(
                        "SOAP e codici dall'estratto Step 1…",
                        level="info",
                    )
            elif locals().get("_phased_ok") and isinstance(risultato, dict):
                soap = risultato.get("analisi_soap") or {}
                if isinstance(soap, str):
                    try:
                        soap = json.loads(soap)
                    except (json.JSONDecodeError, TypeError):
                        soap = {}
                elif not isinstance(soap, dict):
                    soap = {}
                risultato["analisi_soap"] = soap
                self._log_analisi_response_stats(
                    tipo_analisi="principale_phased",
                    response_chars=0,
                    json_chars=len(json.dumps(risultato, ensure_ascii=False)),
                    output_tokens=output_tokens,
                    json_parse_ok=True,
                    duration_ms=analysis_time_ms,
                    modello=modello_compatibile,
                )
                if st.session_state.get("user"):
                    _emit_analisi_progress(
                        "SOAP phased completata — finalizzazione…",
                        level="info",
                    )
            else:
                # Estrai testo dalla risposta in modo robusto (compatibile con Gemini 3.0 e versioni precedenti)
                txt = self._extract_response_text(response)
                if _browser_path_intel:
                    from core.soap_browser_path import strip_browser_special_symbols

                    txt = strip_browser_special_symbols(txt or "")
                _tx_fail = (
                    testo_gemini_soap
                    or testo_per_soap
                    or testo_anonimizzato
                    or testo_proc
                    or testo_colloquio
                    or ""
                )
                # Non consumare qui il budget retry: _generate può aver ritentato
                # per JSON/troncamento, ma S sotto-estratta va ancora ritentata 1x fuori.
                # Su fail-fast MAX_TOKENS / budget sessione esaurito: NESSUN retry outer
                # (altrimenti 2+2 call e di nuovo hang 153/478).
                _browser_retry_done = False
                try:
                    from core.soap_browser_path import browser_max_llm_calls as _br_max_calls

                    _br_meta = getattr(self, "_last_browser_grezzo_meta", None) or {}
                    _max_allowed = int(
                        _br_meta.get("max_allowed")
                        or _br_max_calls()
                        or 2
                    )
                    _llm_n = int(
                        _br_meta.get("llm_calls")
                        or getattr(self, "_browser_session_llm_calls", 0)
                        or 0
                    )
                    if isinstance(_br_meta, dict) and (
                        bool(_br_meta.get("fail_fast_max_tokens"))
                        or bool(_br_meta.get("map_so_incomplete"))
                        or bool(_br_meta.get("budget_exhausted"))
                        or _llm_n >= _max_allowed
                        or (
                            int(_br_meta.get("n_candidates") or 0) >= 2
                            and bool(_br_meta.get("usable"))
                        )
                    ):
                        _browser_retry_done = True
                        logger.warning(
                            "browser_grezzo llm_calls=%s max_allowed=%s fail_fast=%s "
                            "— no outer clearer retry",
                            _llm_n,
                            _max_allowed,
                            bool(_br_meta.get("fail_fast_max_tokens")),
                        )
                except Exception:
                    _browser_retry_done = False

                while True:
                    if not txt:
                        if (
                            _browser_path_intel
                            and not _browser_retry_done
                        ):
                            _browser_retry_done = True
                            logger.warning(
                                "browser_grezzo risposta vuota — retry 1x con COMPITO più chiaro"
                            )
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=(
                                        testo_gemini_soap or testo_per_soap or ""
                                    ),
                                    contiene_note_operatore=contiene_note_operatore,
                                    extra_system_context=_extra_sys_br,
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                    clearer_compito=True,
                                )
                                txt = strip_browser_special_symbols(
                                    self._extract_response_text(response) or ""
                                )
                                continue
                            except Exception as e_br_retry:
                                logger.warning(
                                    "browser_grezzo retry fallito: %s", e_br_retry
                                )
                        st.error(
                            "Nessuna risposta da Gemini — analisi fallita. Rianalizza (nessun referto di recupero automatico)."
                        )
                        logger.error(
                            f"Risposta vuota o non valida da modello {modello_compatibile}"
                        )
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=analysis_time,
                            transcript=_tx_fail,
                        )

                    # Estrai JSON dalla risposta
                    txt = txt.strip()
                    if _browser_path_intel:
                        from core.soap_browser_path import extract_browser_json_slice

                        json_str = extract_browser_json_slice(txt)
                        if not json_str:
                            if not _browser_retry_done:
                                _browser_retry_done = True
                                logger.warning(
                                    "browser_grezzo JSON non estraibile — retry 1x con COMPITO più chiaro"
                                )
                                try:
                                    from core.soap_browser_path import (
                                        browser_max_output_tokens,
                                    )

                                    response = self._generate_browser_grezzo_soap(
                                        api_key=api_key,
                                        modello_compatibile=modello_compatibile,
                                        testo_trascrizione=(
                                            testo_gemini_soap or testo_per_soap or ""
                                        ),
                                        contiene_note_operatore=contiene_note_operatore,
                                        extra_system_context=_extra_sys_br,
                                        max_output_tokens=browser_max_output_tokens(),
                                        timeout_seconds=timeout_seconds,
                                        clearer_compito=True,
                                    )
                                    txt = strip_browser_special_symbols(
                                        self._extract_response_text(response) or ""
                                    )
                                    continue
                                except Exception as e_br_retry:
                                    logger.warning(
                                        "browser_grezzo retry fallito: %s", e_br_retry
                                    )
                            st.error(
                                "Impossibile estrarre JSON — analisi fallita. "
                                "Rianalizza (nessun referto di recupero automatico)."
                            )
                            return self._ritorna_soap_step2_json_fail(
                                soap_precomp,
                                paziente_id=paziente_id,
                                colloquio_id=colloquio_id_corrente,
                                analysis_time=analysis_time,
                                transcript=_tx_fail,
                            )
                    else:
                        txt = re.sub(r'```json\s*', '', txt)
                        txt = re.sub(r'```\s*', '', txt)
                        start = txt.find('{')
                        end = txt.rfind('}') + 1
                        if start == -1 or end == 0:
                            st.error(
                                "Impossibile estrarre JSON — analisi fallita. "
                                "Rianalizza (nessun referto di recupero automatico)."
                            )
                            return self._ritorna_soap_step2_json_fail(
                                soap_precomp,
                                paziente_id=paziente_id,
                                colloquio_id=colloquio_id_corrente,
                                analysis_time=analysis_time,
                                transcript=_tx_fail,
                            )
                        json_str = txt[start:end]
                    json_str = re.sub(r',\s*}', '}', json_str)
                    json_str = re.sub(r',\s*]', ']', json_str)
                    json_str = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', json_str)

                    try:
                        risultato, json_recovered = parse_json_llm_response(json_str)
                        if _browser_path_intel:
                            try:
                                self._last_browser_json_repaired = bool(json_recovered)
                            except Exception:
                                pass
                            from core.soap_browser_path import (
                                browser_response_needs_retry,
                                critical_fields_mid_truncated,
                                map_browser_json_to_app_risultato,
                                soap_risultato_has_nonempty_s,
                                soap_risultato_has_s_and_o,
                                strip_truncated_ap_icd_fragments,
                            )

                            _parsed_pre_map = risultato
                            risultato = map_browser_json_to_app_risultato(risultato)
                            # json-repair: solo se S+O usabili; mid-cut garbage → HARD FAIL
                            if json_recovered:
                                _so_ok_rep = soap_risultato_has_s_and_o(risultato)
                                _mid_rep = critical_fields_mid_truncated(risultato)
                                if not _so_ok_rep or (
                                    _mid_rep and not soap_risultato_has_nonempty_s(risultato)
                                ):
                                    logger.error(
                                        "browser_grezzo HARD FAIL json-repair: "
                                        "S+O incompleti o mid-cut (so_ok=%s mid=%s)",
                                        _so_ok_rep,
                                        _mid_rep,
                                    )
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail,
                                    )
                                if _mid_rep and _so_ok_rep:
                                    # Accetta S+O; strip A/P/ICD tronchi (policy 1 / repair).
                                    strip_truncated_ap_icd_fragments(
                                        risultato, clear_icd=True
                                    )
                                    try:
                                        _bm_fix = getattr(
                                            self, "_last_browser_grezzo_meta", None
                                        ) or {}
                                        if isinstance(_bm_fix, dict):
                                            _bm_fix = dict(_bm_fix)
                                            _bm_fix["codici_in_post"] = True
                                            _bm_fix["stripped_trunc_ap_icd"] = True
                                            self._last_browser_grezzo_meta = _bm_fix
                                    except Exception:
                                        pass
                            if browser_response_needs_retry(
                                txt=txt,
                                json_str=json_str,
                                risultato=risultato,
                                parse_ok=True,
                                grezzo_chars=len(
                                    testo_gemini_soap or testo_per_soap or ""
                                ),
                            ):
                                if not _browser_retry_done:
                                    _browser_retry_done = True
                                    logger.warning(
                                        "browser_grezzo S vuota/incompleta/sotto-estratta "
                                        "(response_chars=%s json_chars=%s) — retry 1x COMPITO",
                                        len(txt),
                                        len(json_str),
                                    )
                                    try:
                                        from core.soap_browser_path import (
                                            browser_max_output_tokens,
                                        )

                                        response = self._generate_browser_grezzo_soap(
                                            api_key=api_key,
                                            modello_compatibile=modello_compatibile,
                                            testo_trascrizione=(
                                                testo_gemini_soap
                                                or testo_per_soap
                                                or ""
                                            ),
                                            contiene_note_operatore=contiene_note_operatore,
                                            extra_system_context=_extra_sys_br,
                                            max_output_tokens=browser_max_output_tokens(),
                                            timeout_seconds=timeout_seconds,
                                            clearer_compito=True,
                                        )
                                        txt = strip_browser_special_symbols(
                                            self._extract_response_text(response) or ""
                                        )
                                        continue
                                    except Exception as e_br_retry:
                                        logger.warning(
                                            "browser_grezzo retry fallito: %s",
                                            e_br_retry,
                                        )
                                if not soap_risultato_has_nonempty_s(risultato):
                                    try:
                                        from core.soap_browser_path import (
                                            dump_browser_map_loss_diagnostics,
                                        )

                                        logger.error(
                                            "browser_grezzo EMPTY SOAP after map+retry "
                                            "(response_chars=%s json_chars=%s) — %s",
                                            len(txt),
                                            len(json_str),
                                            dump_browser_map_loss_diagnostics(
                                                _parsed_pre_map, mapped=risultato
                                            ),
                                        )
                                    except Exception:
                                        logger.error(
                                            "browser_grezzo EMPTY SOAP after map+retry "
                                            "(response_chars=%s json_chars=%s)",
                                            len(txt),
                                            len(json_str),
                                        )
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail,
                                    )
                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss",
                                        len(txt),
                                        len(json_str),
                                    )
                                # Map solo-S + MAX_TOKENS: non successo silenzioso (153).
                                # S-only non-troncato resta Approccio A (O magra accettabile).
                                _bm_abort = getattr(self, "_last_browser_grezzo_meta", None) or {}
                                if bool(_bm_abort.get("truncated") or _bm_abort.get("map_so_incomplete")):
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail,
                                    )
                            try:
                                from core.soap_browser_path import (
                                    mark_soap_browser_grezzo,
                                    soap_browser_s_must_abort_persist,
                                )

                                soap_m = risultato.get("analisi_soap")
                                if isinstance(soap_m, dict):
                                    mark_soap_browser_grezzo(
                                        soap_m,
                                        transcript=(
                                            testo_gemini_soap
                                            or testo_per_soap
                                            or ""
                                        ),
                                    )
                                    risultato["analisi_soap"] = soap_m
                                    # Post-retry QUALITY gate: mash after mark
                                    # must never become silent usable success (594).
                                    if soap_browser_s_must_abort_persist(soap_m):
                                        raise RuntimeError(
                                            "browser_grezzo HARD FAIL: Subjective "
                                            "telegraphic/inventory-mash after mark "
                                            "(post-retry quality gate) — no mush SOAP."
                                        )
                            except RuntimeError:
                                raise
                            except Exception:
                                pass
                        self._log_analisi_response_stats(
                            tipo_analisi=(
                                "principale_browser_grezzo"
                                if _browser_path_intel
                                else "principale"
                            ),
                            response_chars=len(txt),
                            json_chars=len(json_str),
                            output_tokens=output_tokens,
                            json_parse_ok=True,
                            duration_ms=analysis_time_ms,
                            modello=modello_compatibile,
                        )
                        if json_recovered:
                            logger.warning(
                                "JSON analisi intelligente decodificato con recupero automatico "
                                "(json-repair). Controlla la SOAP se noti campi mancanti."
                            )
                        break
                    except json.JSONDecodeError:
                        if (
                            _browser_path_intel
                            and not _browser_retry_done
                        ):
                            _browser_retry_done = True
                            logger.warning(
                                "browser_grezzo JSON non decodificabile — retry 1x con COMPITO più chiaro"
                            )
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=(
                                        testo_gemini_soap or testo_per_soap or ""
                                    ),
                                    contiene_note_operatore=contiene_note_operatore,
                                    extra_system_context=_extra_sys_br,
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                    clearer_compito=True,
                                )
                                txt = strip_browser_special_symbols(
                                    self._extract_response_text(response) or ""
                                )
                                continue
                            except Exception as e_br_retry:
                                logger.warning(
                                    "browser_grezzo retry fallito: %s", e_br_retry
                                )
                        self._log_analisi_response_stats(
                            tipo_analisi="principale",
                            response_chars=len(txt),
                            json_chars=len(json_str),
                            output_tokens=output_tokens,
                            json_parse_ok=False,
                            duration_ms=analysis_time_ms,
                            modello=modello_compatibile,
                        )
                        try:
                            _meta_fail = self._extract_response_meta(response)
                            logger.warning(
                                "browser_grezzo JSONDecodeError finale finish_reason=%s "
                                "truncated=%s out_tokens=%s snippet=%r",
                                (_meta_fail or {}).get("finish_reason"),
                                (_meta_fail or {}).get("truncated"),
                                (_meta_fail or {}).get("output_tokens"),
                                (txt or "")[:280],
                            )
                        except Exception:
                            pass
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=analysis_time,
                            transcript=_tx_fail,
                        )

                soap = risultato.get('analisi_soap', {})
                # ✅ CORREZIONE CRITICA: Normalizza soap se è una stringa JSON
                if isinstance(soap, str):
                    try:
                        soap = json.loads(soap)
                    except (json.JSONDecodeError, TypeError):
                        soap = {}
                elif not isinstance(soap, dict):
                    soap = {}

            if isinstance(soap_step1_subjective, dict) and not should_skip_step1_soap_overwrite():
                try:
                    from core.soap_pipeline_ec.legacy_cut import (
                        restore_ec_sections_from_authority,
                        skip_legacy_postprocess_for_ec,
                    )

                    if skip_legacy_postprocess_for_ec(soap_step1_subjective):
                        soap = restore_ec_sections_from_authority(
                            soap if isinstance(soap, dict) else {},
                            soap_step1_subjective,
                        )
                        risultato["analisi_soap"] = soap
                    else:
                        from core.soap_compila_da_step1 import sovrascrivi_subjective_plan_da_step1

                        soap = sovrascrivi_subjective_plan_da_step1(soap, soap_step1_subjective)
                        risultato["analisi_soap"] = soap
                except Exception as _e_s1_subjective:
                    logger.warning("Sovrascrittura Subjective da Step 1 non applicata: %s", _e_s1_subjective)
            elif _browser_path_intel:
                logger.info(
                    "SOAP browser_grezzo: skip sovrascrittura Subjective/Plan da Step1 precomp"
                )

            try:
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec

                if not skip_legacy_postprocess_for_ec(soap):
                    from core.soap_light_narrativa_merge import merge_light_narrativa_supplement

                    soap = merge_light_narrativa_supplement(soap, risultato)
                    risultato["analisi_soap"] = soap
            except Exception as _e_narr_light:
                logger.warning("Merge narrativa da JSON codifica: %s", _e_narr_light)

            # Età paziente: sempre da anagrafica; se assente → rimuovi ogni riferimento
            try:
                from core.assessment_eta_sync import applica_eta_paziente_a_soap

                if isinstance(soap, dict):
                    _db_eta = (
                        getattr(self.colloquio_model, "db", None)
                        if self.colloquio_model
                        else None
                    )
                    soap = applica_eta_paziente_a_soap(
                        soap, db=_db_eta, paziente_id=paziente_id
                    )
                    risultato["analisi_soap"] = soap
            except Exception as _e_eta:
                logger.warning("Sync età anagrafica su SOAP non applicata: %s", _e_eta)
            
            # ✅ Recupera codici in base alla modalità
            if modalita_classificazione == "sportiva":
                codici = (
                    risultato.get("classificazione_osics")
                    or risultato.get("codici_icd")
                    or risultato.get("classificazione_icd")
                    or []
                )
            else:
                codici = risultato.get("classificazione_icd") or risultato.get("codici_icd") or []

            if (
                modalita_classificazione == "standard"
                and not codici
                and (
                    step1_applied
                    or _browser_path_intel
                    or (
                        isinstance(soap, dict)
                        and (
                            soap.get("_soap_lock_ec")
                            or soap.get("_soap_pipeline_ec")
                        )
                    )
                )
            ):
                from core.soap_browser_path import should_run_icd_supplement_on_browser

                _bm_icd = getattr(self, "_last_browser_grezzo_meta", None) or {}
                _force_icd = bool(
                    _browser_path_intel
                    and (
                        _bm_icd.get("truncated")
                        or _bm_icd.get("hard_fail_icd")
                        or _bm_icd.get("bestof_truncated")
                    )
                )
                if _browser_path_intel and not should_run_icd_supplement_on_browser(
                    codici, force_after_truncation=_force_icd
                ):
                    logger.info(
                        "SOAP browser_grezzo: skip ICD supplement "
                        "(codici dalla SOAP principale o flag OFF)"
                    )
                else:
                    try:
                        _r_icd, _ris_icd, _ok_icd = self._gemini_classificazione_icd_supplement(
                            modello_compatibile=modello_compatibile,
                            generation_config=generation_config_light,
                            testo_per_soap=testo_per_soap,
                            soap=soap if isinstance(soap, dict) else {},
                            modalita_classificazione=modalita_classificazione,
                            timeout_seconds=timeout_seconds,
                            contesto_codifica_supplementare=_light_codifica_ctx_intel,
                        )
                        if _ok_icd and isinstance(_ris_icd, dict):
                            risultato.update(_ris_icd)
                            codici = self._estrai_classificazione_da_risultato(
                                risultato, modalita_classificazione
                            )
                            if codici and st.session_state.get("user"):
                                _emit_analisi_progress(
                                    f"Classificazione ICD/ICF ({len(codici)} voci)…",
                                    level="info",
                                )
                            logger.info(
                                "Supplemento classificazione_icd: %d voci (colloquio %s)",
                                len(codici),
                                colloquio_id_corrente,
                            )
                    except Exception as _e_icd_sup:
                        logger.warning(
                            "Supplemento classificazione_icd fallito: %s", _e_icd_sup
                        )

            # Validazione + dedup codici (riduce sovrapposizioni ICD/ICF per stesso problema/distretto)
            codici = self._normalizza_e_dedup_codici(codici, soap)
            try:
                from features.soap_validator import assicura_classificazione_icd_voci
                codici = assicura_classificazione_icd_voci(codici)
            except Exception:
                pass
            try:
                from core.codici_soap_sezioni import allinea_fonti_icf_da_evidenza_objective

                if isinstance(soap, dict):
                    codici = allinea_fonti_icf_da_evidenza_objective(codici, soap)
            except Exception:
                pass
            try:
                from core.config import Config as _CfgMergeIntel
                if (
                    analisi_anchor_intelligente
                    and modalita_classificazione == "standard"
                    and getattr(_CfgMergeIntel, "ICD_ANCHOR_EVOLUTIVE_ENABLED", True)
                ):
                    from core.codici_anchor_evolutivi import merge_codici_con_anchor_precedente

                    codici = merge_codici_con_anchor_precedente(
                        analisi_anchor_intelligente,
                        codici,
                        soap,
                        testo_colloquio=str(testo_per_soap or ""),
                        stesso_colloquio=stesso_colloquio_anchor_intel,
                    )
            except Exception:
                pass
            codici = self._dedup_max_una_riga_per_problema_fonte_famiglia(codici)
            try:
                from core.codici_cache_paziente import applica_cache_a_codici
                from core.config import Config as _CfgCodCacheI

                if (
                    getattr(_CfgCodCacheI, "CODICI_CACHE_PAZIENTE_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                ):
                    codici = applica_cache_a_codici(self.colloquio_model.db, paziente_id, codici)
            except Exception:
                pass
            try:
                from core.codici_dedup_merge import deduplica_codici_sessione_completa

                codici = deduplica_codici_sessione_completa(codici)
            except Exception:
                pass
            try:
                from core.assessment_da_codici import apply_assessment_da_codici_inplace
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec
                from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec

                if (
                    isinstance(soap, dict)
                    and codici
                    and not soap_post_gemini_light_enabled()
                    and not skip_legacy_postprocess_for_ec(soap)
                ):
                    apply_assessment_da_codici_inplace(
                        soap,
                        codici,
                        step1_parsed=step1_parsed_intel,
                    )
                elif isinstance(soap, dict) and skip_legacy_postprocess_for_ec(soap):
                    n_ec = soap.get("_step1_normalized")
                    soap = compile_assessment_ec(
                        soap,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=codici if isinstance(codici, list) else None,
                    )
                    risultato["analisi_soap"] = soap
            except Exception as _e_ass_cod:
                logger.warning("Assessment da codici (intelligente) non applicato: %s", _e_ass_cod)
            try:
                from features.soap_validator import SOAPValidator
                soap = SOAPValidator(self.colloquio_model.db if self.colloquio_model else None).ripara_struttura_assessment_minima(soap)
            except Exception:
                pass

            # Medical Clinical Scribe: riduci rumore ASR in O
            if isinstance(soap, dict):
                self._postprocess_objective_clinical_scribe(soap)
                try:
                    from core.assessment_da_codici import scrub_objective_placeholders

                    soap = scrub_objective_placeholders(soap)
                except Exception:
                    pass
                self._postprocess_soap_medical_terminology(soap)
            
            # PHS = solo assessment.vah. assessment.vas_medio = media di codici_icd[].vas_condizione (intensità/gravità condizione).
            if isinstance(soap, dict) and 'assessment' in soap and isinstance(soap['assessment'], dict):
                assessment = soap['assessment']
                if 'vah' not in assessment and 'vas_medio' in assessment:
                    # Legacy: in vecchi dati PHS era in vas_medio; copia in vah
                    assessment['vah'] = assessment['vas_medio']
                # vas_medio = media vas_condizione solo su codici tipo attuale (P1)
                if codici and isinstance(codici, list):
                    from core.metriche_vas_scc import calc_vas_medio_attuali

                    media_vas = calc_vas_medio_attuali(codici)
                    if media_vas is not None:
                        assessment['vas_medio'] = media_vas
                soap['assessment'] = assessment

            try:
                from core.phs_seduta import aggiorna_phs_in_soap

                # Preferisci grezzo/anon completo: su browser_grezzo testo_per_soap=grezzo;
                # su legacy può essere Step1 — ok per PHS esplicito/qualitativo.
                _blob_phs_vas = str(
                    testo_anonimizzato
                    or testo_gemini_soap
                    or testo_per_soap
                    or ""
                )
                soap = aggiorna_phs_in_soap(
                    soap if isinstance(soap, dict) else {},
                    testo_colloquio=_blob_phs_vas,
                    step1_parsed=step1_parsed_intel,
                    risultato_gemini=risultato if isinstance(risultato, dict) else None,
                    evolutiva=False,
                )
                risultato["analisi_soap"] = soap
            except Exception as _e_phs_intel:
                logger.warning("Aggiornamento PHS (intelligente) non applicato: %s", _e_phs_intel)
            try:
                from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

                _blob_vas = str(
                    testo_anonimizzato
                    or testo_gemini_soap
                    or testo_per_soap
                    or ""
                )
                soap = aggiorna_vas_in_soap(
                    soap if isinstance(soap, dict) else {},
                    testo_colloquio=_blob_vas,
                    codici=codici if isinstance(codici, list) else None,
                )
                risultato["analisi_soap"] = soap
            except Exception as _e_vas_intel:
                logger.warning(
                    "Arricchimento VAS qualitativo (intelligente) non applicato: %s",
                    _e_vas_intel,
                )
            
            tipo_codici = "OSIICS" if modalita_classificazione == "sportiva" else "ICD"
            
            soap = self._merge_root_disfunzioni_into_soap(soap, risultato)
            soap = self._merge_root_trigger_points_into_soap(soap, risultato)
            try:
                from core.soap_light_narrativa_merge import ensure_objective_prose_from_disfunzioni

                soap = ensure_objective_prose_from_disfunzioni(soap)
                risultato["analisi_soap"] = soap
            except Exception as _e_ox_ds:
                logger.debug("Fallback O da DS (intelligente) non applicato: %s", _e_ox_ds)
            try:
                # Sempre: OE→DS è deterministico e completo O/TART senza seconda chiamata LLM.
                from core.ds_da_note_esame import integra_ds_da_note_esame_in_soap

                soap = integra_ds_da_note_esame_in_soap(soap, master_df=self.master_anatomia_df)
                risultato["analisi_soap"] = soap
            except Exception as _e_ds_note:
                logger.debug("Integrazione DS da note esame (intelligente) skip: %s", _e_ds_note)
            # EC: risintetizza Filo rosso DOPO le DS (C1–C7), non prima — indipendente da passaggio_leggero
            try:
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec
                from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
                from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

                if isinstance(soap, dict) and skip_legacy_postprocess_for_ec(soap):
                    n_ec = soap.get("_step1_normalized")
                    soap = compile_assessment_ec(
                        soap,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=codici if isinstance(codici, list) else None,
                    )
                    soap = sanitize_assessment_ec(soap)
                    risultato["analisi_soap"] = soap
            except Exception as _e_ass_post_ds:
                logger.debug("Assessment EC post-DS (intelligente) skip: %s", _e_ass_post_ds)
            try:
                from core.soap_output_polish import consolidate_objective_sections
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled

                if not soap_post_gemini_light_enabled():
                    consolidate_objective_sections(soap)
                    risultato["analisi_soap"] = soap
            except Exception as _e_cons_o:
                logger.debug("Consolidamento O (intelligente) skip: %s", _e_cons_o)
            self._postprocess_ds_risoluzione_progressiva_master(soap)
            self._postprocess_ds_politica_anamnesi_colloquio(soap)
            try:
                from core.soap_section_guards import normalize_soap_section_boundaries

                soap = normalize_soap_section_boundaries(soap)
            except Exception:
                pass
            try:
                from core.anamnesi_master_core import alimenta_master_da_testo_colloquio
                from core.config import Config as _CfgPreCoreI

                if (
                    getattr(_CfgPreCoreI, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and colloquio_id_corrente
                ):
                    alimenta_master_da_testo_colloquio(
                        self.colloquio_model.db, paziente_id, colloquio_id_corrente
                    )
            except Exception:
                pass
            try:
                from core.anamnesi_master_core import applica_core_anamnesi_a_subjective
                from core.config import Config as _CfgCoreI

                if (
                    getattr(_CfgCoreI, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                ):
                    soap = applica_core_anamnesi_a_subjective(self.colloquio_model.db, paziente_id, soap)
            except Exception:
                pass
            try:
                from core.memoria_anamnestica_paziente import (
                    aggiorna_memoria_da_soap,
                    applica_memoria_stabile_a_soap,
                )

                if (
                    self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                    and paziente_id
                ):
                    soap = applica_memoria_stabile_a_soap(
                        self.colloquio_model.db, paziente_id, soap
                    )
                    aggiorna_memoria_da_soap(self.colloquio_model.db, paziente_id, soap)
            except Exception:
                pass

            if isinstance(soap, dict):
                try:
                    from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

                    soap = sanitize_assessment_ec(soap)
                except Exception:
                    pass
                if soap.get("_soap_pipeline_ec") or soap.get("_soap_lock_ec"):
                    try:
                        rf_ec = self._compute_red_flags_pipeline(
                            testo_anonimizzato or testo_proc or "",
                            step1_parsed=soap.get("_step1_normalized"),
                            soap=soap,
                        )
                        if rf_ec is not None:
                            red_flags_post_step1_intel = rf_ec
                    except Exception:
                        pass

            if isinstance(soap, dict) and red_flags_post_step1_intel:
                soap["red_flags"] = [
                    {
                        **{k: v for k, v in rf.items() if k != "note_semantiche"},
                        "stato_suggerimento": "in_attesa",
                    }
                    if isinstance(rf, dict)
                    else rf
                    for rf in red_flags_post_step1_intel
                ]

            # TART/DS: default differito al salvataggio cartella (vedi analysis_service.salva_tart_dopo_persist)
            if tart_model and soap and self._tart_save_inline_enabled():
                operatore_id = None
                try:
                    num_parti_salvate = self.salva_dati_anatomici_tart(
                        paziente_id=paziente_id,
                        soap_analysis=soap,
                        codici_icd=codici,
                        tart_model=tart_model,
                        operatore_id=operatore_id,
                        testo_originale=testo_anonimizzato,
                        tipo_rilevazione=tipo_rilevazione_anatomica,
                        api_key=api_key,
                        colloquio_id=colloquio_id_corrente
                    )
                    if num_parti_salvate > 0:
                        logger.info(
                            "%d parti anatomiche riconosciute e salvate automaticamente",
                            num_parti_salvate,
                        )
                except Exception as e:
                    logger.error(f"Errore salvataggio parti anatomiche: {e}")
            
            self._postprocess_soap_clinico_coerenza(soap, trascrizione=testo_proc or testo_anonimizzato or "")
            # Età: riapplicazione finale (dopo ogni post-process che possa aver toccato O/A)
            try:
                from core.assessment_eta_sync import applica_eta_paziente_a_soap
                from core.paziente_contesto_clinico import applica_antropometria_a_soap

                if isinstance(soap, dict):
                    _db_eta_final = (
                        getattr(self.colloquio_model, "db", None)
                        if self.colloquio_model
                        else None
                    )
                    soap = applica_antropometria_a_soap(
                        soap, db=_db_eta_final, paziente_id=paziente_id
                    )
                    soap = applica_eta_paziente_a_soap(
                        soap, db=_db_eta_final, paziente_id=paziente_id
                    )
                    risultato["analisi_soap"] = soap
            except Exception as _e_eta_final:
                logger.warning("Sync età finale su SOAP non applicata: %s", _e_eta_final)
            self._notify_subjective_lint(soap, "analisi_principale")
            self._notify_cross_section_warnings(soap, "analisi_principale")
            _pulito_sessione = ""
            if not skip_persist_step1_pulito:
                _pulito_sessione = self._persist_colloquio_testo_clinico_step1(
                    colloquio_id_corrente,
                    testo_per_soap,
                    testo_proc,
                    step1_applied=step1_applied,
                    step1_parsed=step1_parsed_intel,
                    soap=soap,
                )
                if _pulito_sessione and step1_applied and st.session_state.get("user"):
                    _emit_analisi_progress(
                        "Estratto Step 1 salvato in archivio.",
                        level="info",
                    )
            try:
                _o = (soap or {}).get("objective") if isinstance(soap, dict) else {}
                _o = _o if isinstance(_o, dict) else {}
                _n_ds = len(_o.get("disfunzioni_somatiche") or []) if isinstance(_o.get("disfunzioni_somatiche"), list) else 0
                _n_tp = len(_o.get("trigger_points") or []) if isinstance(_o.get("trigger_points"), list) else 0
                _sg = (str(_o.get("segni_clinici") or "").strip())
                _ox = _o.get("osservazioni_esame")
                _n_ox = len(_ox) if isinstance(_ox, list) else (1 if isinstance(_ox, str) and _ox.strip() else 0)
                logger.info(
                    "SOAP primo colloquio (intelligente): paziente=%s colloquio=%s step1=%s passaggio_leggero=%s "
                    "path=%s body_chars=%s "
                    "codici=%d ds=%d tp=%d segni_clinici_chars=%d osservazioni_esame_n=%d",
                    paziente_id,
                    colloquio_id_corrente,
                    step1_applied,
                    light_ok,
                    "browser_grezzo" if _browser_path_intel else "step1_or_legacy",
                    len(testo_gemini_soap or ""),
                    len(codici) if isinstance(codici, list) else 0,
                    _n_ds,
                    _n_tp,
                    len(_sg),
                    _n_ox,
                )
            except Exception as _e_log_pc:
                logger.debug("Log riepilogo SOAP primo colloquio non emesso: %s", _e_log_pc)

            if modalita_classificazione == "standard" and not codici:
                logger.warning(
                    "Nessun codice ICD/ICF estratto dall'AI (colloquio %s)",
                    colloquio_id_corrente,
                )
            # Stabilizza metriche se ICD vuoto (troncamento / best-of incompleto) — browser_grezzo.
            _seeded_metriche = False
            _carried_fwd = False
            _scc_floor = False
            if (
                _browser_path_intel
                and modalita_classificazione == "standard"
                and isinstance(soap, dict)
                and not (isinstance(codici, list) and len(codici) > 0)
            ):
                _blob_m = str(
                    testo_anonimizzato
                    or testo_gemini_soap
                    or testo_per_soap
                    or testo_colloquio
                    or ""
                )
                # 1) Carry-forward ultima analisi stessa seduta (stesso grezzo / reanalyze).
                try:
                    if (
                        self.analisi_model
                        and colloquio_id_corrente
                    ):
                        prev = self.analisi_model.get_ultima_analisi_per_colloquio(
                            colloquio_id_corrente
                        )
                        prev_cod = None
                        if isinstance(prev, dict):
                            prev_cod = prev.get("codici_icd")
                            if isinstance(prev_cod, str):
                                import json as _json_cf

                                try:
                                    prev_cod = _json_cf.loads(prev_cod)
                                except Exception:
                                    prev_cod = None
                        if isinstance(prev_cod, list) and prev_cod:
                            codici = [
                                dict(c) if isinstance(c, dict) else c for c in prev_cod
                            ]
                            _carried_fwd = True
                            logger.info(
                                "browser_grezzo: ICD vuoti → carry-forward %d codici "
                                "da analisi precedente colloquio %s",
                                len(codici),
                                colloquio_id_corrente,
                            )
                except Exception as _e_cf:
                    logger.debug("carry-forward ICD skip: %s", _e_cf)
                # 2) Seed ICF sintomo-level da domini grezzo/S (solo metriche).
                if not codici:
                    try:
                        from core.metriche_vas_scc import (
                            seed_codici_metriche_da_soap_grezzo,
                        )

                        seeded = seed_codici_metriche_da_soap_grezzo(soap, _blob_m)
                        if seeded:
                            codici = seeded
                            soap["classificazione_icd"] = list(seeded)
                            _seeded_metriche = True
                            logger.info(
                                "browser_grezzo: seed metriche ICD/ICF %d voci da grezzo",
                                len(seeded),
                            )
                    except Exception as _e_seed:
                        logger.debug("seed metriche ICD skip: %s", _e_seed)
                if codici:
                    try:
                        from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

                        soap = aggiorna_vas_in_soap(
                            soap, testo_colloquio=_blob_m, codici=codici
                        )
                        risultato["analisi_soap"] = soap
                    except Exception:
                        pass
                    try:
                        from core.metriche_vas_scc import arricchisci_assessment_metriche

                        arricchisci_assessment_metriche(soap, codici, ricalcola_scc=True)
                        risultato["analisi_soap"] = soap
                    except Exception:
                        pass
                else:
                    try:
                        from core.metriche_vas_scc import (
                            applica_scc_floor_se_codici_assenti,
                            arricchisci_assessment_metriche,
                        )

                        arricchisci_assessment_metriche(soap, [], ricalcola_scc=True)
                        floor = applica_scc_floor_se_codici_assenti(soap, [])
                        if floor is not None:
                            ass = soap.get("assessment")
                            if not isinstance(ass, dict):
                                ass = {}
                                soap["assessment"] = ass
                            ass["scc"] = floor
                            ass["score_complessita"] = floor
                            _scc_floor = True
                        risultato["analisi_soap"] = soap
                    except Exception:
                        pass
            # Avvisi procedura → SOAP persistita + banner UI
            if _browser_path_intel and isinstance(soap, dict):
                # TODO(browser): applica_rimedi_conformita leggero post-Gemini
                # solo se sicuro col V1 lock (oggi riscrive descrizione_sintomi /
                # storia_clinica → non collegare finché Approccio A resta locked).
                try:
                    from core.soap_pipeline_warnings import (
                        collect_browser_grezzo_warnings,
                        emit_pipeline_warnings_to_streamlit,
                    )

                    _bm = getattr(self, "_last_browser_grezzo_meta", None) or {}
                    _meta_resp = {}
                    try:
                        _meta_resp = self._extract_response_meta(response) or {}
                    except Exception:
                        _meta_resp = {}
                    _trunc = bool(
                        _bm.get("truncated")
                        or (isinstance(_meta_resp, dict) and _meta_resp.get("truncated"))
                    )
                    soap = collect_browser_grezzo_warnings(
                        soap,
                        truncated=_trunc,
                        bestof_truncated=bool(_bm.get("bestof_truncated")),
                        json_repaired=bool(
                            getattr(self, "_last_browser_json_repaired", False)
                        ),
                        n_codici=len(codici) if isinstance(codici, list) else 0,
                        seeded_metriche=_seeded_metriche,
                        carried_forward=_carried_fwd,
                        scc_floor_applied=_scc_floor,
                        salvage_ok=None,
                        lean_path=str(_bm.get("lean_path") or ""),
                        codici_in_post=bool(
                            _bm.get("codici_in_post")
                            or _bm.get("stripped_trunc_ap_icd")
                            or str(_bm.get("lean_path") or "") == "skip_s_usable"
                        ),
                    )
                    risultato["analisi_soap"] = soap
                    if st.session_state.get("user"):
                        emit_pipeline_warnings_to_streamlit(soap)
                except Exception as _e_pw:
                    logger.debug("pipeline warnings skip: %s", _e_pw)
            _emit_analisi_progress(
                f"Analisi AI pronta ({len(codici) if isinstance(codici, list) else 0} codici {tipo_codici}) — salvataggio cartella…",
                level="info",
            )
            _clinical_source_json = build_clinical_source_document(
                step1_applied=step1_applied,
                step1_parsed=step1_parsed_intel,
                colloquio_id=colloquio_id_corrente,
                transcript=testo_colloquio or testo_anonimizzato or testo_proc or "",
            )
            try:
                from core.legacy_storia_baseline import integra_storia_baseline_legacy_direct

                _db_intel = getattr(getattr(self, "colloquio_model", None), "db", None)
                soap, _step1_legacy, _cs_legacy = integra_storia_baseline_legacy_direct(
                    soap,
                    testo_colloquio or testo_anonimizzato or testo_proc,
                    db=_db_intel,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                )
                if _cs_legacy and not _clinical_source_json:
                    _clinical_source_json = _cs_legacy
                if _step1_legacy and not step1_parsed_intel:
                    step1_parsed_intel = _step1_legacy
                # Baseline può riscrivere storia dopo la prima depura: ri-scrub APR
                # (scrub già applica lateralità per-riga; non ripassare depura sul blob
                # intero altrimenti si rischia di spezzare/riassemblare sezioni non-APR).
                try:
                    from core.soap_extract_quality import scrub_storia_clinica_apr_su_soap

                    _tr_apr = testo_colloquio or testo_anonimizzato or testo_proc or ""
                    _s1_apr = step1_parsed_intel if isinstance(step1_parsed_intel, dict) else (
                        _step1_legacy if isinstance(_step1_legacy, dict) else {"_testo_colloquio_grezzo": _tr_apr[:200000]}
                    )
                    scrub_storia_clinica_apr_su_soap(
                        soap, transcript=_tr_apr, step1_parsed=_s1_apr
                    )
                except Exception:
                    pass
            except Exception:
                pass
            soap, codici = self._apply_soap_build_v2(
                soap,
                codici,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                transcript=testo_proc or testo_anonimizzato,
                step1_parsed=step1_parsed_intel,
                clinical_source_json=_clinical_source_json,
            )
            try:
                from core.step1_soap_sync import applica_sync_soap_se_step1_disponibile

                soap = applica_sync_soap_se_step1_disponibile(
                    soap,
                    step1_parsed=step1_parsed_intel,
                    db=_db_intel,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                )
            except Exception:
                pass
            # Canone S = Pipeline B anche con EC (O/A/P restano EC).
            # Su browser_grezzo: B writer solo se ANETOMY_SOAP_BROWSER_PIPELINE_B=on (default off).
            try:
                from core.soap_pipeline_ec import soap_pipeline_ec_enabled
                from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters
                from core.soap_pipeline_b import soap_pipeline_b_enabled
                from core.soap_browser_path import should_run_pipeline_b_on_browser

                _pipeline_ec = bool(
                    isinstance(soap, dict)
                    and (
                        soap.get("_soap_pipeline_ec")
                        or soap.get("_soap_lock_ec")
                    )
                )
                # Canone S = B anche con EC (O/A/P restano EC); su browser se mode on
                _pipeline_b = soap_pipeline_b_enabled()
                _force_b = False
                try:
                    from core.soap_phased_pipeline import (
                        path_a_force_pipeline_b,
                        soap_is_path_a as _soap_is_path_a_fb,
                    )

                    _force_b = bool(
                        path_a_force_pipeline_b()
                        and isinstance(soap, dict)
                        and _soap_is_path_a_fb(soap)
                    )
                    if _force_b:
                        # FORCE_B always attaches Path-A-owned prosa_da_grezzo.
                        _pipeline_b = True
                except Exception:
                    _force_b = False
                # Path A ownership: Pipeline B is Path-A-owned polish when S is
                # thin/telegraphic/slotty (restore-first prosa). Skip B only when
                # Path A already owns rich continuous S — never a rival rewrite.
                # FORCE_B: never skip for "rich".
                if _pipeline_b and isinstance(soap, dict):
                    try:
                        from core.soap_phased_pipeline import (
                            path_a_s_needs_prosa_polish,
                            path_a_s_owned,
                            soap_is_path_a,
                        )

                        if path_a_s_owned(soap):
                            if _force_b or path_a_s_needs_prosa_polish(soap):
                                logger.info(
                                    "Path A: S not rich (thin/slotty/mash/"
                                    "dump/quality%s) — Pipeline B "
                                    "prosa_da_grezzo as Path-A-owned polish"
                                    % ("; FORCE_B" if _force_b else "")
                                )
                                soap["_path_a_owned_b_polish"] = True
                            else:
                                logger.info(
                                    "Path A: skip Pipeline B rewrite "
                                    "(S owned and rich; B not a rival path)"
                                )
                                _pipeline_b = False
                        elif soap_is_path_a(soap):
                            logger.warning(
                                "Path A: S empty/mash after phased — "
                                "Pipeline B may run as Path A–owned polish only"
                            )
                            soap["_path_a_owned_b_polish"] = True
                    except Exception:
                        # Never treat raw length as richness (839 false-rich).
                        if soap.get("_soap_phased") or soap.get("_phased_meta"):
                            try:
                                from core.soap_phased_pipeline import (
                                    path_a_s_needs_prosa_polish,
                                )

                                if _force_b or path_a_s_needs_prosa_polish(soap):
                                    soap["_path_a_owned_b_polish"] = True
                                elif not (
                                    soap.get("_soap_browser_s_mash")
                                    or soap.get("_soap_browser_s_empty")
                                    or soap.get("_soap_browser_s_not_persistable")
                                ):
                                    # Detector says rich — skip B; mash/empty
                                    # still allow B as Path-A-owned polish.
                                    _pipeline_b = False
                                else:
                                    soap["_path_a_owned_b_polish"] = True
                            except Exception:
                                # Fail-open to B polish under Path A (not skip).
                                soap["_path_a_owned_b_polish"] = True
                if (
                    _pipeline_b
                    and isinstance(soap, dict)
                    and soap.get("_resoconto_clinico")
                    and not _force_b
                ):
                    logger.info(
                        "SOAP resoconto_clinico: skip Pipeline B "
                        "(S owned da segmentazione deterministica)"
                    )
                    _pipeline_b = False
                if _pipeline_b and _browser_path_intel:
                    if not should_run_pipeline_b_on_browser(soap):
                        if _force_b:
                            logger.info(
                                "SOAP browser_grezzo: Pipeline B writer "
                                "(FORCE_B overrides PIPELINE_B=off)"
                            )
                            soap["_path_a_owned_b_polish"] = True
                        else:
                            logger.info(
                                "SOAP browser_grezzo: skip Pipeline B "
                                "(ANETOMY_SOAP_BROWSER_PIPELINE_B=off)"
                            )
                            _pipeline_b = False
                    else:
                        logger.info(
                            "SOAP browser_grezzo: Pipeline B writer "
                            "(prosa_da_grezzo)"
                        )
                _skip_s_rewriters = skip_legacy_soap_rewriters(
                    soap if isinstance(soap, dict) else None
                )
            except Exception:
                _pipeline_ec = False
                _pipeline_b = False
                _skip_s_rewriters = False
            if _pipeline_b:
                try:
                    soap = self._apply_pipeline_b_subjective(
                        soap if isinstance(soap, dict) else {},
                        api_key=api_key,
                        modello_compatibile=modello_compatibile,
                        colloquio_id=colloquio_id_corrente,
                        testo_fallback=testo_anonimizzato or testo_proc or "",
                        grezzo_sessione=_grezzo_sessione,
                        evolutiva=False,
                    )
                except Exception as e:
                    logger.debug("pipeline_b baseline skip: %s", e)
            # O+P dal grezzo: anche senza B (browser path) — deterministico, barato, aiuta OE.
            # Path A hybrid: grezzo o_p/plan writers are PRIMARY (replace phase O/P),
            # not enrich-on-mash. Non-Path-A keeps legacy enrich.
            if _pipeline_b or _browser_path_intel:
                _path_a_hybrid_op = False
                try:
                    from core.soap_phased_pipeline import soap_is_path_a as _sipa_op

                    _path_a_hybrid_op = bool(
                        isinstance(soap, dict) and _sipa_op(soap)
                    )
                except Exception:
                    _path_a_hybrid_op = False
                if not _path_a_hybrid_op:
                    try:
                        from core.o_p_da_grezzo import arricchisci_o_p_da_grezzo

                        soap = arricchisci_o_p_da_grezzo(
                            soap if isinstance(soap, dict) else {},
                            grezzo=_grezzo_sessione
                            or testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or "",
                            step1_parsed=step1_parsed_intel
                            if isinstance(step1_parsed_intel, dict)
                            else None,
                        )
                    except Exception as e:
                        logger.debug("o_p_da_grezzo baseline skip: %s", e)
                # Path A: primary grezzo O/P writers after S (+ FORCE_B) locked.
                try:
                    from core.soap_phased_pipeline import (
                        polish_phased_o_p_da_grezzo,
                        soap_is_path_a,
                    )

                    if isinstance(soap, dict) and soap_is_path_a(soap):
                        _g_late = (
                            _grezzo_sessione
                            or testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or ""
                        )
                        soap = polish_phased_o_p_da_grezzo(
                            soap,
                            grezzo=_g_late,
                            step1_parsed=step1_parsed_intel
                            if isinstance(step1_parsed_intel, dict)
                            else None,
                            late=True,
                            primary=True,
                        )
                except Exception as e_late_op:
                    logger.debug("Path A late O/P primary skip: %s", e_late_op)
                # Età anagrafica (A/problemi/codici possono ancora avere soglie inventate)
                try:
                    from core.assessment_eta_sync import applica_eta_paziente_a_soap
                    from core.paziente_contesto_clinico import applica_antropometria_a_soap

                    _db_eta_b = (
                        getattr(self.colloquio_model, "db", None)
                        if self.colloquio_model
                        else None
                    )
                    soap = applica_antropometria_a_soap(
                        soap if isinstance(soap, dict) else {},
                        db=_db_eta_b,
                        paziente_id=paziente_id,
                    )
                    soap, codici = applica_eta_paziente_a_soap(
                        soap if isinstance(soap, dict) else {},
                        db=_db_eta_b,
                        paziente_id=paziente_id,
                        codici=codici if isinstance(codici, list) else [],
                    )
                except Exception as e:
                    logger.debug("eta sync post pipeline_b baseline skip: %s", e)
            try:
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled

                if not soap_post_gemini_light_enabled():
                    from core.step1_soap_sync import allinea_soap_da_pulito_organizzato

                    # Preferisci il pulito salvato prima del grezzo/build (prosa già ripulita).
                    _pulito_sync = _pulito_sessione or self._build_trascrizione_clinica_step1(
                        testo_per_soap,
                        step1_applied=step1_applied,
                        step1_parsed=step1_parsed_intel,
                        soap=soap,
                        colloquio_id_corrente=colloquio_id_corrente,
                    )
                    if _pulito_sync:
                        soap = allinea_soap_da_pulito_organizzato(soap, _pulito_sync)
                        # Ricomponi e ripersisti: Step 1 e SOAP restano coerenti.
                        _pulito_finale = self._build_trascrizione_clinica_step1(
                            testo_per_soap,
                            step1_applied=step1_applied,
                            step1_parsed=step1_parsed_intel,
                            soap=soap,
                            colloquio_id_corrente=colloquio_id_corrente,
                        ) or _pulito_sync
                        if _pulito_finale and not skip_persist_step1_pulito and colloquio_id_corrente:
                            try:
                                if self.colloquio_model:
                                    self.colloquio_model.aggiorna_testo_colloquio_pulito(
                                        colloquio_id_corrente,
                                        _pulito_finale,
                                        origine="ai",
                                    )
                                    st.session_state[
                                        f"step1_bozza_{colloquio_id_corrente}"
                                    ] = _pulito_finale
                            except Exception:
                                pass
            except Exception as e:
                logger.debug("allinea_soap_da_pulito skip: %s", e)
            if not (_pipeline_b or _pipeline_ec or _skip_s_rewriters):
                # Prosa S: riparazione sintassi anche sul path baseline (non solo evolutivo)
                try:
                    from core.soap_evolutiva_reconciler import reconcile_descrizione_sintomi

                    soap = reconcile_descrizione_sintomi(soap if isinstance(soap, dict) else {})
                except Exception as e:
                    logger.debug("reconcile_descrizione_sintomi baseline skip: %s", e)
                # P0 coverage gate: marker grezzo ⊆ S∪O∪A (+ fallback se placeholder)
                try:
                    soap = self._apply_soap_coverage_gate(
                        soap if isinstance(soap, dict) else {},
                        colloquio_id=colloquio_id_corrente,
                        testo_fallback=testo_anonimizzato or testo_proc or testo_per_soap or "",
                        pulito_sessione=locals().get("_pulito_sync") or locals().get("_pulito_sessione"),
                    )
                except Exception as e:
                    logger.debug("soap_coverage_gate baseline skip: %s", e)
            # Box anamnesi: dopo sync/Pipeline B (che altrimenti annullano il seed)
            try:
                from core.memoria_anamnestica_paziente import (
                    aggiorna_memoria_da_soap,
                    applica_memoria_stabile_a_soap,
                    assicura_box_anamnesi_in_soap,
                )

                if (
                    self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                    and paziente_id
                ):
                    soap = applica_memoria_stabile_a_soap(
                        self.colloquio_model.db, paziente_id, soap
                    )
                    aggiorna_memoria_da_soap(self.colloquio_model.db, paziente_id, soap)
                elif isinstance(soap, dict):
                    soap = assicura_box_anamnesi_in_soap(soap)
            except Exception as e:
                logger.debug("box anamnesi finale baseline skip: %s", e)
            # APR + fattori: ultimo passo (dopo sync/memoria che possono rimashare)
            # Con Pipeline B attiva non riscrivere descrizione_sintomi (finalizza combatte S).
            if not _pipeline_b:
                try:
                    from core.soap_extract_quality import finalizza_s_extract_quality_su_soap

                    _tr_fin = (
                        testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or ""
                    )
                    _s1_fin = (
                        step1_parsed_intel
                        if isinstance(step1_parsed_intel, dict)
                        else None
                    )
                    finalizza_s_extract_quality_su_soap(
                        soap if isinstance(soap, dict) else {},
                        transcript=_tr_fin,
                        step1_parsed=_s1_fin,
                    )
                except Exception as e:
                    logger.debug("finalizza_s_extract_quality baseline skip: %s", e)
            else:
                # Pipeline B: S-agent report-only (+ APR/step1 enrich if unlocked path allows)
                try:
                    from core.soap_s_agent import run_soap_s_agent

                    run_soap_s_agent(
                        soap if isinstance(soap, dict) else {},
                        transcript=(
                            testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or testo_per_soap
                            or ""
                        ),
                        step1_parsed=(
                            step1_parsed_intel
                            if isinstance(step1_parsed_intel, dict)
                            else None
                        ),
                        apply=True,
                    )
                except Exception as e:
                    logger.debug("soap_s_agent pipeline_b baseline skip: %s", e)
            try:
                soap = self._finalizza_lateralita_incerta_soap(
                    soap if isinstance(soap, dict) else {},
                    trascrizione=testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or "",
                    step1_parsed=step1_parsed_intel if isinstance(step1_parsed_intel, dict) else None,
                )
            except Exception as e:
                logger.debug("finalizza lateralita incerta baseline skip: %s", e)
            try:
                codici = self._finalizza_lateralita_incerta_codici(
                    codici or [],
                    trascrizione=testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or "",
                    step1_parsed=step1_parsed_intel if isinstance(step1_parsed_intel, dict) else None,
                )
            except Exception as e:
                logger.debug("finalizza lateralita incerta codici baseline skip: %s", e)
            # Post-polish: ICD←S / ICF←O+DS / hinge problemi_clinici (legacy-like, light).
            try:
                from core.codici_pipeline import riallinea_codici_da_soap_post_polish

                _db_post = (
                    getattr(self.colloquio_model, "db", None)
                    if self.colloquio_model
                    else None
                )
                soap, codici = riallinea_codici_da_soap_post_polish(
                    soap if isinstance(soap, dict) else {},
                    codici if isinstance(codici, list) else [],
                    db=_db_post,
                    paziente_id=paziente_id,
                )
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
                    risultato["classificazione_icd"] = list(codici or [])
                try:
                    from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

                    _blob_vas_pp = str(
                        testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    if isinstance(soap, dict):
                        soap["_trascrizione_riferimento"] = (_blob_vas_pp or "")[:200000]
                    soap = aggiorna_vas_in_soap(
                        soap if isinstance(soap, dict) else {},
                        testo_colloquio=_blob_vas_pp,
                        codici=codici if isinstance(codici, list) else None,
                    )
                    if isinstance(soap, dict) and isinstance(risultato, dict):
                        risultato["analisi_soap"] = soap
                        if isinstance(codici, list):
                            risultato["classificazione_icd"] = list(codici)
                except Exception as _e_vas_pp:
                    logger.debug("vas post-polish baseline skip: %s", _e_vas_pp)
            except Exception as e:
                logger.debug("riallinea codici post-polish baseline skip: %s", e)
            try:
                from core.colloquio_readiness import applica_avvisi_readiness_su_soap
                from core.privacy_llm_output_scrub import scrub_soap_privacy_inplace

                soap = soap if isinstance(soap, dict) else {}
                try:
                    gm = getattr(self, "_last_step1_guard_meta", None)
                    if isinstance(gm, dict) and (gm.get("degraded") or gm.get("truncated")):
                        soap["_step1_fail_meta"] = dict(gm)
                except Exception:
                    pass
                try:
                    soap = scrub_soap_privacy_inplace(
                        soap,
                        codici=codici if isinstance(codici, list) else None,
                    ) or soap
                except Exception as e_priv:
                    logger.debug("scrub_soap_privacy baseline skip: %s", e_priv)
                # Ancora «N giorni fa» → mese/anno della seduta (anti orologio fluttuante).
                try:
                    from core.relative_time_anchor import (
                        anchor_soap_subjective_relative_times,
                    )

                    _dc_anchor = None
                    if colloquio_id_corrente and self.colloquio_model:
                        try:
                            _coll_a = (
                                self.colloquio_model.get_colloquio_by_id(
                                    colloquio_id_corrente
                                )
                                or {}
                            )
                            _dc_anchor = _coll_a.get("data_colloquio")
                        except Exception:
                            _dc_anchor = None
                    if _dc_anchor:
                        soap = (
                            anchor_soap_subjective_relative_times(soap, _dc_anchor)
                            or soap
                        )
                except Exception as e_anch:
                    logger.debug("relative_time_anchor baseline skip: %s", e_anch)
                # Ultimo scrub APR (frammenti/P1/dedupe) prima di readiness/persist —
                # memoria/box/post-polish possono aver rimesso mashup.
                try:
                    from core.soap_extract_quality import scrub_storia_clinica_apr_su_soap

                    _tr_apr_fin = (
                        testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    scrub_storia_clinica_apr_su_soap(
                        soap,
                        transcript=_tr_apr_fin,
                        step1_parsed=(
                            step1_parsed_intel
                            if isinstance(step1_parsed_intel, dict)
                            else None
                        ),
                    )
                except Exception as e_apr_fin:
                    logger.debug("scrub APR finale baseline skip: %s", e_apr_fin)
                # Quarantena: P2→storia soft OFF. APR grezzo può sparire dopo baseline/
                # scrub — re-merge late so Anamnesi patologica resta allineata a
                # codici/lettura clinica (es. intervento piede/vite in 248).
                try:
                    from core.soap_phased_pipeline import ensure_apr_grezzo_in_storia_soap

                    _tr_apr_merge = (
                        testo_gemini_soap
                        or testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    soap = ensure_apr_grezzo_in_storia_soap(soap, _tr_apr_merge)
                    if isinstance(risultato, dict):
                        risultato["analisi_soap"] = soap
                except Exception as e_apr_merge:
                    logger.debug("APR grezzo late-merge skip: %s", e_apr_merge)
                soap = applica_avvisi_readiness_su_soap(
                    soap,
                    step1_applied=bool(step1_applied),
                    skip_step1=bool(_skip_s1),
                    step1_source=_s1_source or "grezzo",
                    step1_parsed=(
                        step1_parsed_intel
                        if isinstance(step1_parsed_intel, dict)
                        else None
                    ),
                )
            except Exception:
                pass
            # Final Path A hybrid gate: re-apply primary O/P writers so late
            # postprocess / consolidate / normalizza cannot re-inject exam-cmd
            # or inventiva P after the earlier primary pass.
            try:
                from core.soap_phased_pipeline import (
                    polish_phased_o_p_da_grezzo,
                    soap_is_path_a,
                )

                if isinstance(soap, dict) and soap_is_path_a(soap):
                    _g_final = (
                        _grezzo_sessione
                        or testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    soap = polish_phased_o_p_da_grezzo(
                        soap,
                        grezzo=_g_final,
                        step1_parsed=step1_parsed_intel
                        if isinstance(step1_parsed_intel, dict)
                        else None,
                        late=True,
                        primary=True,
                    )
                    if isinstance(risultato, dict) and isinstance(soap, dict):
                        risultato["analisi_soap"] = soap
            except Exception as e_final_op:
                logger.debug("Path A final O/P primary skip: %s", e_final_op)
            # Second-pass section prose polish (Motivo/O/P formalize-only).
            try:
                _g_polish = (
                    (_grezzo_sessione if "_grezzo_sessione" in locals() else "")
                    or testo_colloquio
                    or testo_anonimizzato
                    or testo_proc
                    or testo_per_soap
                    or ""
                )
                soap = self._apply_section_prose_polish(
                    soap if isinstance(soap, dict) else {},
                    api_key=api_key,
                    modello_compatibile=modello_compatibile,
                    grezzo=_g_polish,
                    paziente_id=paziente_id,
                )
                if isinstance(risultato, dict) and isinstance(soap, dict):
                    risultato["analisi_soap"] = soap
            except Exception as e_sec_pol:
                logger.debug("section_polish baseline skip: %s", e_sec_pol)
            try:
                _post_ms = int((time.perf_counter() - _t_post0) * 1000)
                from ui.analysis_status import record_analysis_timing

                record_analysis_timing("post", _post_ms / 1000.0)
                logger.info(
                    "PHASE_TIMING path=browser_grezzo fase=post duration_ms=%s",
                    _post_ms,
                )
            except Exception:
                pass
            return soap, codici, analysis_time, _clinical_source_json
            
        except json.JSONDecodeError as e:
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            # 🔒 Audit log errore
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=False,
                    tempo_impiegato_ms=3000,
                    errori=[f"JSONDecodeError: {str(e)}"]
                )
            try:
                from core.soap_token_fail_calm import REASON_JSON_UNDECODEABLE
            except Exception:
                REASON_JSON_UNDECODEABLE = "json_undecodable"  # type: ignore
            return self._ritorna_soap_step2_json_fail(
                None,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                analysis_time=3.0,
                transcript=testo_colloquio or "",
                reason=REASON_JSON_UNDECODEABLE,
                dettaglio=f"JSONDecodeError: {e}",
            )
        except Exception as e:
            import traceback
            error_traceback = traceback.format_exc()
            _err_s = str(e)
            _is_hard_fail = (
                "HARD FAIL" in _err_s
                or "hard fail" in _err_s.lower()
                or "budget esaurito" in _err_s.lower()
                or "max_tokens" in _err_s.lower()
                or "s+o incompleti" in _err_s.lower()
            )
            
            # ✅ Logging dettagliato per debug
            logger.error(f"❌ Errore durante analisi intelligente: {str(e)}")
            logger.error(f"Traceback completo:\n{error_traceback}")
            
            if _is_hard_fail:
                # Calm path: no scary primary st.error / no expanded traceback.
                # Orchestrator shows Riprendi CTA once.
                try:
                    from core.soap_token_fail_calm import (
                        REASON_BUDGET_EXHAUSTED,
                        REASON_MAX_TOKENS_SO,
                        classify_token_fail_reason,
                        format_calm_progress,
                    )

                    _reason = classify_token_fail_reason(_err_s) or REASON_MAX_TOKENS_SO
                    if "budget" in _err_s.lower():
                        _reason = REASON_BUDGET_EXHAUSTED
                    _emit_analisi_progress(format_calm_progress(_reason), level="info")
                except Exception:
                    pass
            else:
                st.error(f"❌ Errore durante analisi intelligente: {str(e)}")
                with st.expander("🔍 Dettagli errore (debug)", expanded=False):
                    st_code_safe(error_traceback)
                    st.markdown("### 📋 Informazioni contesto errore:")
                    st.write(f"- **Paziente ID:** {paziente_id}")
                    st.write(f"- **Modalità Classificazione:** {modalita_classificazione}")
                    st.write(f"- **Modello:** {modello_compatibile}")
                    st.write(f"- **Tipo Errore:** {type(e).__name__}")
                    if isinstance(e, NameError):
                        st.error(f"⚠️ **NameError:** Variabile '{e.name}' non definita")
                        st.info(
                            "💡 Questo errore indica che una variabile viene usata senza "
                            "essere definita. Controlla il codice per variabili mancanti."
                        )
            
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            # 🔒 Audit log errore
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=False,
                    tempo_impiegato_ms=3000,
                    errori=[f"Exception: {str(e)}", f"Traceback: {error_traceback[:500]}"]
                )
            try:
                from core.soap_token_fail_calm import (
                    REASON_MAX_TOKENS_SO,
                    classify_token_fail_reason,
                )

                if _is_hard_fail:
                    _fail_reason = (
                        classify_token_fail_reason(_err_s) or REASON_MAX_TOKENS_SO
                    )
                else:
                    _fail_reason = "ai_absent_or_unparseable"
            except Exception:
                _fail_reason = (
                    "max_tokens_so_incomplete"
                    if _is_hard_fail
                    else "ai_absent_or_unparseable"
                )
            # Sempre stub fallimento esplicito — mai salvage/transcript dump.
            return self._ritorna_soap_step2_json_fail(
                None,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                analysis_time=3.0,
                transcript=testo_colloquio or "",
                reason=_fail_reason,
                dettaglio=_err_s,
            )

    def analizza_con_gemini_evolutivo(self, testo_colloquio, paziente_id, api_key, tart_model=None, modello_preferito="gemini-2.5-flash", colloquio_id_corrente=None, stato_rilevazione=None, modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point", verifica_sintomi_profonda=False, bozza_soap=None, bozza_codici=None, focus_problema_n=None, solo_valutazione=False):
        """
        🔥 VERSIONE EVOLUTIVA CON PRIVACY BY DESIGN
        
        Implementa:
        - Verifica consenso GDPR (solo per Fase 2, non per Fase 1)
        - Anonimizzazione dati prima invio API
        - System instructions privacy
        - Audit log
        
        Args:
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
            verifica_sintomi_profonda: seconda passata con bozza in prompt (sintomi / ICD mancanti)
        """
        if not self.GEMINI_AVAILABLE or not api_key:
            st.warning("Gemini non disponibile - usando analisi di fallback")
            return self._analisi_fallback_basica(), [], 2.0, None

        _grezzo_sessione = (testo_colloquio or "").strip()
        
        # 🔒 PRIVACY BY DESIGN - Step 1: Verifica Consenso (solo per Fase 2, non per Fase 1)
        # ✅ FASE 1: Dati sintetici - Nessun consenso GDPR richiesto
        # ✅ FASE 2: Dati reali - Consenso GDPR obbligatorio (tutti i ruoli, incluso admin)
        
        # Verifica fase progetto utente
        user_fase = None
        try:
            from core.auth import AuthManager
            from core.database import DatabaseManager

            # Usa Config di modulo (non re-import locale): altrimenti un fail
            # prima dell'import rende Config UnboundLocalError più avanti.
            user_id = st.session_state.get('user', {}).get('user_id')
            if user_id:
                db = DatabaseManager(Config.DB_PATH)
                auth_manager = AuthManager(db)
                user_fase = auth_manager.get_user_fase_progetto(user_id)
        except Exception:
            pass
        
        # ✅ Verifica consenso SOLO per Fase 2 (dati reali), non per Fase 1 (dati sintetici)
        if user_fase == 'Fase 2' and self.consent_manager:
            if not self.consent_manager.verifica_consenso_ai(paziente_id, self.VERSIONE_INFORMATIVA_PRIVACY):
                st.error("❌ Consenso GDPR non valido o non aggiornato. Impossibile procedere con analisi AI.")
                st.info("💡 Il paziente deve fornire consenso esplicito per l'analisi AI dei dati sanitari.")
                st.info("📍 **Nota:** In Fase 1 (Sandbox) non è richiesto consenso perché si utilizzano solo dati sintetici.")
                return {}, [], 0.0, None

        mp_base_ev = (modello_preferito or "").replace("models/", "")
        solo_ev = mp_base_ev in gemini_model_ids_set()
        modello_compatibile = self._get_compatible_model(
            api_key, modello_preferito, solo_scelta_utente=solo_ev
        )

        # ✅ Recupera la storia clinica del paziente (escludendo il colloquio corrente se specificato)
        try:
            storia_clinica = self._genera_storia_clinica_paziente(paziente_id, colloquio_id_da_escludere=colloquio_id_corrente)
        except Exception as e:
            st.error(f"❌ Errore nel recupero della storia clinica: {str(e)}")
            import traceback
            with st.expander("🔍 Dettagli errore (debug)"):
                st_code_safe(traceback.format_exc())
            # Usa storia vuota come fallback
            storia_clinica = {
                'primo_colloquio': True,
                'sintesi_evolutiva': "Errore nel recupero storia - analisi senza contesto precedente",
                'colloqui_precedenti': []
            }
        
        # 🔒 PRIVACY BY DESIGN - Anonimizza anche storia clinica se contiene dati identificativi
        if storia_clinica.get('sintesi_evolutiva'):
            try:
                storia_anonimizzata, _ = self.anonymizer.anonymize_text(storia_clinica['sintesi_evolutiva'], paziente_id)
                storia_clinica['sintesi_evolutiva'] = storia_anonimizzata
            except Exception as e:
                _emit_analisi_progress(
                    f"⚠️ Errore durante anonimizzazione storia clinica: {str(e)}. Continuo senza anonimizzazione.",
                    level="warning",
                )
                # Continua senza anonimizzazione se fallisce

        from core.clinical_analysis_pipeline.session import prepare_colloquio_session
        from core.clinical_extract_step1 import step2_tart_reminder_block, build_clinical_source_document

        def _ui_cap_ev(msg: str) -> None:
            if not st.session_state.get("user"):
                return
            if msg.startswith("Repository pulito"):
                _emit_analisi_progress("Repository pronto — codifica evolutiva…", level="info")
            elif msg.startswith("Step 1 completato"):
                _emit_analisi_progress(msg, level="info")
            else:
                _emit_analisi_progress(msg, level="info")

        _prep_ev = prepare_colloquio_session(
            self,
            testo_colloquio=testo_colloquio,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id_corrente,
            api_key=api_key,
            modello_compatibile=modello_compatibile,
            contesto_label="evolutiva",
            ui_caption=_ui_cap_ev,
        )
        if not (_prep_ev.testo_anonimizzato or "").strip():
            st.error("❌ Errore durante anonimizzazione dati")
            return {}, [], 0.0, None

        testo_anonimizzato = _prep_ev.testo_anonimizzato
        testo_proc = _prep_ev.testo_proc
        testo_per_soap = _prep_ev.testo_per_soap
        step1_applied_ev = _prep_ev.step1_applied
        step1_parsed_ev = _prep_ev.step1_parsed
        red_flags_con_gravita = _prep_ev.red_flags
        _skip_s1_ev = _prep_ev.skip_step1
        _s1_src_ev = _prep_ev.step1_source or "grezzo"
        step2_rem_ev = step2_tart_reminder_block()

        if colloquio_id_corrente and self.colloquio_model:
            try:
                from core.colloquio_grezzo_diagnostica import (
                    diagnostica_grezzo_colloquio,
                    messaggio_errore_analisi_grezzo,
                )

                _coll_diag = self.colloquio_model.get_colloquio_by_id(colloquio_id_corrente) or {}
                _diag_g = diagnostica_grezzo_colloquio(_coll_diag)
                if _diag_g.get("blocca_analisi"):
                    _emit_analisi_progress(
                        messaggio_errore_analisi_grezzo(_diag_g),
                        level="warning",
                    )
                elif _diag_g.get("stato") == "corto":
                    _emit_analisi_progress(
                        f"⚠ {_diag_g.get('titolo')}: {_diag_g.get('messaggio')}",
                        level="warning",
                    )
            except Exception:
                pass

        # ✅ 🆕 CARICA APPRENDIMENTI DA FEEDBACK (estratto denso)
        from features.evolutive_analysis import EvolutiveAnalysis
        evolutive_analysis = EvolutiveAnalysis(self.colloquio_model.db if self.colloquio_model else None)
        apprendimenti = evolutive_analysis.carica_apprendimenti_rilevanti(
            testo_per_soap,
            tipo_contenuto="analisi_soap",
            limit=self.APPRENDIMENTI_PROMPT_LIMIT
        )
        apprendimenti_testo = ""
        if apprendimenti:
            apprendimenti_testo = "\n\n**═══════════════════════════════════════════════════════════════════════════════════**\n"
            apprendimenti_testo += "**📚 ESEMPI CORRETTI DAL SISTEMA DI APPRENDIMENTO (basati su feedback positivi):**\n"
            apprendimenti_testo += "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
            for idx, app in enumerate(apprendimenti, 1):
                apprendimenti_testo += f"**Esempio {idx}:** {app}\n\n"
            apprendimenti_testo += "**Usa questi esempi come riferimento per migliorare la qualità dell'analisi.**\n"
        
        # Contesto evolutivo più sintetico: riduce tempi e migliora il focus clinico sul colloquio corrente.
        storia_testo = storia_clinica['sintesi_evolutiva'][:self.EVOLUTIVE_STORIA_MAX_CHARS]
        is_primo_colloquio = storia_clinica.get('primo_colloquio', False)

        if not step1_applied_ev and not is_primo_colloquio:
            from core.step1_runtime_policy import legacy_direct_runtime_enabled

            if not legacy_direct_runtime_enabled():
                logger.warning(
                    "Seduta evolutiva colloquio %s: Step 1 non applicato — SOAP potrebbe non ereditare baseline/delta.",
                    colloquio_id_corrente,
                )
                if st.session_state.get("user"):
                    _emit_analisi_progress(
                        "Step 1 non completato: la SOAP evolutiva potrebbe risultare scollegata dalla seduta "
                        "precedente. Verifica Step 1 e riesegui l'analisi.",
                        level="warning",
                    )

        analisi_anchor_precedente, anchor_blocco_icd, stesso_colloquio_anchor = (
            self._risolvi_analisi_anchor_icd(
                paziente_id,
                colloquio_id_corrente,
                is_primo_colloquio,
                modalita_classificazione,
                allow_cross_colloquio=True,
            )
        )

        # 🆕 Blocchi di contesto paziente (anamnesi persistente operatore + sintesi Objective seduta precedente)
        # Vivono accanto a `storia_testo`/`anchor_blocco_icd`: integrano fatti stabili e continuità terminologica
        # senza riempire il prompt di vecchie SOAP.
        anamnesi_persistente_blocco = ""
        objective_anchor_blocco = ""
        try:
            from core.prompt_blocchi_paziente import (
                formatta_blocco_anamnesi_persistente,
                serializza_objective_anchor_da_analisi,
            )
            anamnesi_testo_db = self._carica_anamnesi_persistente_paziente(paziente_id)
            anamnesi_persistente_blocco = formatta_blocco_anamnesi_persistente(anamnesi_testo_db) or ""
            if analisi_anchor_precedente:
                objective_anchor_blocco = (
                    serializza_objective_anchor_da_analisi(analisi_anchor_precedente) or ""
                )
        except Exception as _e_blocchi:
            logger.warning("Blocchi paziente (anamnesi/objective anchor) non applicati: %s", _e_blocchi)

        try:
            from core.anamnesi_master_core import carica_master_dict
            from core.prompt_blocchi_paziente import formatta_blocco_core_anamnesi_master
            from core.config import Config as _CfgCoreEv

            if (
                getattr(_CfgCoreEv, "CORE_ANAMNESI_MASTER_ENABLED", True)
                and self.colloquio_model
                and getattr(self.colloquio_model, "db", None)
            ):
                _md_ev = carica_master_dict(self.colloquio_model.db, paziente_id)
                _blk_core = formatta_blocco_core_anamnesi_master(_md_ev) or ""
                if _blk_core:
                    anamnesi_persistente_blocco = (anamnesi_persistente_blocco or "") + _blk_core
        except Exception:
            pass

        storico_soap_ev = ""
        try:
            from core.config import Config as _CfgHistEv
            from core.prompt_storico_clinico import formatta_blocco_cronologia_soap_pregresso

            if (
                getattr(_CfgHistEv, "PROMPT_SOAP_HISTORY_ENABLED", True)
                and self.colloquio_model
                and getattr(self.colloquio_model, "db", None)
            ):
                storico_soap_ev = (
                    formatta_blocco_cronologia_soap_pregresso(
                        self.colloquio_model.db,
                        paziente_id,
                        colloquio_id_corrente=colloquio_id_corrente,
                        limit=5,
                    )
                    or ""
                )
        except Exception as _e_hist_ev:
            logger.warning("Cronologia SOAP pregressa non iniettata nel prompt [evolutivo]: %s", _e_hist_ev)

        cartella_paziente_blocco = ""
        try:
            from core.paziente_contesto_clinico import build_blocchi_contesto_cartella_paziente

            _db_cart_ev = (
                getattr(self.colloquio_model, "db", None) if self.colloquio_model else None
            )
            if _db_cart_ev and paziente_id:
                cartella_paziente_blocco, _, _ = build_blocchi_contesto_cartella_paziente(
                    _db_cart_ev, paziente_id
                )
        except Exception as _e_cart_ev:
            logger.warning(
                "Contesto cartella (antropometria/strumentali) non iniettato [evolutivo]: %s",
                _e_cart_ev,
            )

        # Costruisci sezione classificazione in base alla modalità
        classificazione_section = self._costruisci_sezione_classificazione(modalita_classificazione)

        from core.legacy_direct_soap import format_evolutivo_colloquio_header
        from core.soap_browser_path import (
            log_soap_path,
            resolve_gemini_soap_body,
            should_skip_step1_soap_overwrite,
            soap_browser_path_enabled,
        )

        _browser_path_ev = soap_browser_path_enabled()
        testo_gemini_soap = resolve_gemini_soap_body(
            testo_proc=testo_proc or "",
            testo_anonimizzato=testo_anonimizzato or "",
            testo_per_soap=testo_per_soap or "",
            step1_applied=step1_applied_ev,
        )
        log_soap_path(
            step1_inventory=bool(step1_applied_ev),
            step1_source=_s1_src_ev or "",
            body_chars=len(testo_gemini_soap or ""),
            body_kind="grezzo" if _browser_path_ev else "step1_or_grezzo",
            passaggio_leggero=False,
            paziente_id=paziente_id or "",
            colloquio_id=colloquio_id_corrente,
        )

        _evo_hdr_title, _evo_hdr_privacy = format_evolutivo_colloquio_header(
            primo_colloquio=is_primo_colloquio,
            contiene_note_operatore="NOTE AGGIUNTIVE DELL'OPERATORE" in testo_proc.upper(),
            testo_colloquio=testo_gemini_soap or testo_proc or "",
        )
        _note_op_ev = ""
        if "NOTE AGGIUNTIVE DELL'OPERATORE" in testo_proc.upper():
            _note_op_ev = """
💡 **NOTE AGGIUNTIVE DELL'OPERATORE:**
Se presenti, le note aggiuntive dell'operatore forniscono contesto aggiuntivo o osservazioni cliniche.
Considerale nel contesto dell'analisi, ma distingui tra informazioni del colloquio e note dell'operatore.
"""
        
        # Istruzioni aggiuntive per modalità sportiva
        istruzioni_modalita = ""
        if modalita_classificazione == "sportiva":
            istruzioni_modalita = """
⚠️ MODALITÀ SPORTIVA (OSIICS):
- Usa SOLO classificazione_osics per infortuni sportivi/traumatici
- Mappa body_part OSIICS alle regioni anatomiche:
  * Head/Neck → Regione della testa / Regione cervicale
  * Trunk → Regione toracica / Regione lombare / Addome
  * Upper extremity → Arto superiore
  * Lower extremity → Arto inferiore
- Se l'infortunio NON è sportivo/traumatico, considera di usare modalità standard (ICD-11)
- Usa codici OSIICS reali dal sistema OSIICS 16.0
"""
        else:
            istruzioni_modalita = """
⚠️ MODALITÀ STANDARD (ICD-11 / ICF):
- Lista unica `classificazione_icd` con `fonte_codifica` e `sezione_ui` — **REGOLE CORE §2a–2** (stessa fonte in `motivazione` e testi EN)
- WHO: inglese **solo** dal passaggio transcript che corrisponde alla `fonte_codifica` della riga (paziente S vs terapista O)
"""
        
        # Path browser_grezzo: system = Medical Scribe + schema (+ §6 solo stesso motivo);
        # STORICO + trascrizione in user.
        _browser_extra_system_ev = ""
        _browser_storico_user_ev = ""
        _browser_include_followup_ev = False
        if _browser_path_ev:
            from core.soap_browser_path import (
                build_browser_evolutiva_prompt_body,
                resolve_browser_followup_tipo,
                should_include_browser_followup_rules,
            )

            _storico_user_parts = []
            if (storico_soap_ev or "").strip():
                _storico_user_parts.append((storico_soap_ev or "").strip())
            if not is_primo_colloquio and (storia_testo or "").strip():
                _storico_user_parts.append((storia_testo or "").strip())
            _browser_storico_user_ev = "\n\n".join(_storico_user_parts)

            _profilo_json_ev = None
            if colloquio_id_corrente and self.colloquio_model:
                try:
                    _coll_prof = (
                        self.colloquio_model.get_colloquio_by_id(colloquio_id_corrente)
                        or {}
                    )
                    _profilo_json_ev = _coll_prof.get("profilo_percorso_json")
                except Exception:
                    _profilo_json_ev = None
            _tipo_fu, _natura_fu = resolve_browser_followup_tipo(
                step1_parsed=step1_parsed_ev,
                profilo_percorso_json=_profilo_json_ev,
            )
            _browser_include_followup_ev = should_include_browser_followup_rules(
                is_primo_colloquio=bool(is_primo_colloquio),
                has_storico_paziente=bool(_browser_storico_user_ev.strip()),
                tipo_seduta_percorso=_tipo_fu,
                natura_seduta=_natura_fu,
            )

            # Cartella/anamnesi/modalità in system; NON lo storico SOAP (va in user).
            _ctx_parts_br = [
                (cartella_paziente_blocco or "").strip(),
                (anamnesi_persistente_blocco or "").strip(),
                (istruzioni_modalita or "").strip(),
            ]
            try:
                from core.analisi_tipo_seduta_router import system_hint_analisi_per_tipo

                _hint_tipo = system_hint_analisi_per_tipo(_tipo_fu)
                if _hint_tipo:
                    _ctx_parts_br.append(_hint_tipo)
            except Exception:
                pass
            if is_primo_colloquio and not _browser_storico_user_ev:
                _ctx_parts_br.append(
                    "Nota: primo colloquio — analizza solo il transcript attuale come caso iniziale."
                )
            elif _browser_include_followup_ev:
                _ctx_parts_br.append(
                    "Nota evolutiva (stesso motivo): confronta la trascrizione con lo "
                    "STORICO PAZIENTE nel messaggio User; non inventare evoluzioni non dette."
                )
            elif not is_primo_colloquio:
                _ctx_parts_br.append(
                    "Nota: seduta su paziente noto — usa lo STORICO PAZIENTE solo come "
                    "contesto; non forzare confronto andamento se il motivo è diverso."
                )
            try:
                from core.soap_browser_path import build_browser_inventory_hint

                _inv_hint_ev = build_browser_inventory_hint(
                    testo_gemini_soap or testo_proc or ""
                )
                if _inv_hint_ev:
                    _ctx_parts_br.insert(0, _inv_hint_ev)
            except Exception:
                pass
            _browser_extra_system_ev = "\n\n".join(p for p in _ctx_parts_br if p)
            _note_op_flag = "NOTE AGGIUNTIVE DELL'OPERATORE" in (testo_proc or "").upper()
            prompt_ottimizzato = build_browser_evolutiva_prompt_body(
                testo_grezzo=testo_gemini_soap or "",
                classificazione_section=classificazione_section,
                contiene_note_operatore=_note_op_flag,
                ctx_blocco=_browser_extra_system_ev,
                is_primo_colloquio=bool(is_primo_colloquio),
                storico_paziente=_browser_storico_user_ev,
            )
        elif is_primo_colloquio:
            # PROMPT PER PRIMO COLLOQUIO
            prompt_ottimizzato = f"""
**═══════════════════════════════════════════════════════════════════════════════════**
**PRIMO COLLOQUIO - NESSUN COLLOQUIO PRECEDENTE:**
**═══════════════════════════════════════════════════════════════════════════════════**

{cartella_paziente_blocco}
{anamnesi_persistente_blocco}
{storico_soap_ev}
{storia_testo}
{apprendimenti_testo}
{anchor_blocco_icd}
{objective_anchor_blocco}
{step2_rem_ev}

{istruzioni_modalita}
**═══════════════════════════════════════════════════════════════════════════════════**
{_evo_hdr_title}
**═══════════════════════════════════════════════════════════════════════════════════**

{_evo_hdr_privacy}

"{testo_gemini_soap}"

{_note_op_ev}
**═══════════════════════════════════════════════════════════════════════════════════**
**ISTRUZIONI PER ANALISI PRIMO COLLOQUIO:**
**═══════════════════════════════════════════════════════════════════════════════════**

{self.PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE}
{self.PROMPT_SOAP_SUBJECTIVE_SINTESI}
{self.PROMPT_SOAP_OBJECTIVE_CLINICAL_SCRIBE}
{self.PROMPT_SOAP_ASSESSMENT_CLINICAL_SCRIBE}
{self.PROMPT_SOAP_PLAN_CLINICAL_SCRIBE}

**⚠️ IMPORTANTE:** Questo è il PRIMO COLLOQUIO del paziente. NON ci sono colloqui precedenti con cui confrontare.
**NON fare riferimenti a:**
- "precedenti colloqui"
- "rispetto al precedente"
- "evoluzione rispetto a..."
- "confronto con colloqui precedenti"
- "miglioramento/peggioramento rispetto a..."

**Analizza SOLO il colloquio attuale come caso clinico iniziale.**

1. **IDENTIFICAZIONE DISFUNZIONI SOMATICHE:**
   - Analizza il testo per identificare potenziali disfunzioni somatiche
   - Cerca segni di alterazioni tissutali, restrizioni di movimento, asimmetrie
   - Identifica regioni anatomiche con tensione, dolorabilità, alterazioni della texture
   - Valuta la gravità delle disfunzioni (lieve/moderata/severa)

2. **VALUTAZIONE RED FLAG** (FONDAMENTALE):
   - Segni di allarme per condizioni gravi
   - Indicatori di patologia sistemica
   - Segni neurologici progressivi

3. **ANALISI SOAP INIZIALE** (NON evolutiva):
   - **Subjective**: **Motivo di consulto** = solo disturbi/limitazioni **riferiti dal paziente** come suo problema (anche cronologia o diario **da lui narrati**). **Non** confondere con **osservazioni d’esame in seduta** del terapista (test, palpazione, ROM, «si osserva…») → **Objective**. Se compaiono più distretti, usa **paragrafi con titolo**. Nessuna valutazione del terapista nel soggettivo.
   - **Objective**: Stile **Medical Clinical Scribe** (vedi blocco dedicato): **niente dialogo**, niente comandi. **Elenchi anatomici palpatori / gravità / DX/SN** → **`objective.osservazioni_esame`** (bullet estrattibili, una riga per voce). **`objective.segni_clinici`** → solo altri reperti (postura globale, ispezione, sintesi test, quadro macroscopico), **senza** duplicare l’elenco palpatorio.
   - **Assessment**: 
     * ⚠️ **TRE CONCETTI (non confondere): (1) PHS (assessment.vah)** = salute percepita generale, un valore per colloquio, migliora se SALE. **(2) VAS condizione (codici_icd[].vas_condizione)** = intensità/gravità della singola condizione (dolore e/o altro), un valore per codice, migliora se SCENDE; assessment.vas_medio = media di questi. **(3) VAS dolore** = quando la condizione è il dolore, vas_condizione per quel codice è il VAS dolore (stesso campo).
     * **PHS (campo assessment.vah) - IMPORTANTE:**
       - PHS è la PERCEZIONE DELLA SALUTE GENERALE del paziente. Nome distinto da VAS per evitare confusione.
       - NON è il VAS condizione (intensità/gravità delle condizioni ICD/ICF) né la media dei codici.
       - Scala: 10 = salute ottima/perfetta, 0 = salute pessima/molto compromessa
       - Estrai PHS da frasi come: "mi sento bene", "sto male", "la mia salute è...", "mi sento in forma", "non sto bene in generale"
       - Se il paziente dice "ho dolore alla schiena 8/10", questo è VAS condizione (per quel codice ICD), NON PHS
       - Se il paziente dice "mi sento bene nonostante il dolore", PHS potrebbe essere 7-8 (salute buona)
       - Se il paziente dice "sto malissimo, non riesco a fare nulla", PHS potrebbe essere 2-3 (salute compromessa)
       - Se non ci sono indicazioni esplicite, usa un valore medio (5) o inferisci dal contesto generale
     * Valuta la situazione clinica attuale
     * NON includere trend_evolutivo (non ci sono dati precedenti)
     * Fornisci ipotesi diagnostiche basate solo sul colloquio attuale
   - **Plan**: **Solo** quanto il terapista **dice esplicitamente** nel colloquio (stesso vincolo del prompt principale: niente terapie/sedute dedotte da gravità o tabelle sintomo→trattamento).
     * **CROSS-LINKING MOTIVO/PIANO:** raccomandazioni, esercizi, terapie ed esami nel Plan si concentrano sui problemi **attuali** (Priorità 1); non espandere il piano su pregressi non discussi come prescrizione in questa seduta.
     * **ESAMI CONSIGLIATI:** solo se il terapista li chiede **e** non risultano già eseguiti e menzionati come tali nel colloquio.
     * **terapie_prescritte / numero_sedute:** solo se **citati** dal terapista; altrimenti `[]` e `0`.
   * **"monitoraggio" (CRITICO - ESTRAZIONE DAL COLLOQUIO):**
     * Il campo deve contenere SOLO il modo in cui il terapista suggerisce al paziente di continuare (controlli, prossimo appuntamento, rivalutazione), ESTRATTO PAROLA PER PAROLA dal testo del colloquio
     * Cerca nel colloquio frasi come: "ti rivedrei tra", "controllo tra", "rivalutazione tra", "ti rivedo tra", "prossimo appuntamento", "ti chiamo tra"
     * Se trovi indicazioni esplicite, copiale nel campo monitoraggio SENZA aggiungere spiegazioni (es. se dice "ti rivedrei tra 3 settimane" → monitoraggio: "ti rivedrei tra 3 settimane")
     * Se nel colloquio NON ci sono indicazioni su come continuare, scrivi "da definire con il terapista"
     * ❌ VIETATO usare formule standard/generiche come: "piano di monitoraggio iniziale", "Rivalutazione tra X per valutare la risposta al trattamento", "Monitoraggio settimanale sintomi"

**RISPOSTA IN JSON:**

{{
"analisi_evolutiva": {{
    "confronto_sintomi": {{
    "migliorati": [],
    "peggiorati": [],
    "invariati": [],
    "nuovi_emersi": ["elenco sintomi iniziali identificati"]
    }},
    "andamento_globale": "PRIMO COLLOQUIO - Valutazione iniziale",
    "efficacia_interventi": "Nessun intervento precedente da valutare",
    "raccomandazioni_evolutive": ["raccomandazioni basate sulla situazione iniziale"],
    "red_flags": [
    {{
        "tipo": "neurologico/oncologico/infettivo/traumatico/sistemico",
        "descrizione": "descrizione specifica del segno di allarme",
        "gravita": "bassa/media/alta",
        "azione_raccomandata": "azione immediata richiesta"
    }}
    ]
}},
"analisi_soap": {{
    "subjective": {{
    "descrizione_sintomi": "Voce paziente: motivo di consulto se nuovo/acuto; altrimenti andamento di follow-up (no «motivo di consulto» su ogni miglioramento). No esame terapista. Prosa clinica.",
    "storia_clinica": "Anamnesi patologica remota / pregresso stabile (patologie, traumi, interventi, comorbidità, terapie croniche) in prosa clinica a **bullet atomici completi** (un fatto per riga; niente frammenti «Cinque anni»/«Ha effettuato»/«Nessuna specificata»/«Non ricostruita» né dialogo terapista). **Lateralità obbligatoria** su interventi/patologie di sede quando nota o sicuramente inferibile. NO sintomi odierni → descrizione_sintomi; NO esame in seduta → objective. Serve anche come fonte per i codici ICD di baseline.",
    "fattori_aggravanti": ["fattore 1", "fattore 2"],
    "fattori_allevianti": ["fattore 1", "fattore 2"],
    "medicazioni_attuali": ["medicazione 1", "medicazione 2"]
    }},
    "trascrizione_clinica_organizzata": "ANAMNESI (Soggettivo):\\nAnamnesi: …\\nSintomi riferiti: prosa dal grezzo (sedi precise, NO etichette Anca / coscia / coscia).\\n\\nOBIETTIVO (se eseguito):\\n…\\n\\nVALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:\\n…\\n\\nPLAN:\\n… — SCRIVI DAL COLLOQUIO, non ricopiare descrizione_sintomi",
    "objective": {{
    "limitazioni_funzionali": "Limitazioni mobilità/funzionamento osservate o misurate in seduta (O), inclusi esiti da NOTE AGGIUNTIVE operatore; quanto il paziente riferisce senza test in seduta va in S",
    "fattori_rischio": ["fattore 1", "fattore 2"],
    "segni_clinici": "Postura globale, ispezione, sintesi test ortopedici, quadri non ripetuti dall’elenco palpatorio in osservazioni_esame",
    "osservazioni_esame": ["bullet palpatorio-anatomici: una stringa per struttura/distretto con gravità/lato", "es. Navicolare DX: marcato"]
    }},
    "assessment": {{
    "vah": 0-10,  # PHS (Perceived Health Score, salute percepita 0-10). NON confondere con VAS dolore. 10=ottima, 0=pessima.
    "vas_medio": 0-10,  # Media di codici_icd[].vas_condizione (intensità/gravità condizione)
    "priorita_clinica": "bassa/media/alta",
    "problemi_clinici": [  # 🆕 NUOVO: Lista numerata di problemi clinici (collegati ai codici ICD/OSIICS)
        {{
          "problema_n": 1,
          "descrizione": "Dolore cronico secondario piede sinistro",
          "tipo": "attuale",  # "attuale" (motivo di consultazione) o "pregresso" (storia clinica rilevante)
          "gravita": "moderata",  # "lieve", "moderata", "severa"
          "stato_evolutivo": "non_valutabile"
        }},
        {{
          "problema_n": 2,
          "descrizione": "Osteoartrosi caviglia sinistra",
          "tipo": "pregresso",
          "gravita": "lieve",
          "stato_evolutivo": "stabile"
        }}
    ],
    "valutazione_interpretativa": {{
      "sintesi_interpretativa": "2–4 frasi: quadro di accesso + concomitanti + lettura clinica evidence-gated (niente placeholder stub se hai materiale S+O)"
    }},
    "ipotesi_diagnostiche": ["ipotesi 1", "ipotesi 2"],
    "osservazioni_specifiche": [],
    "osservazioni_generiche": [
        "valutazione generale 1 - feedback generico",
        "valutazione generale 2 - commento non specifico"
    ],
    "trend_evolutivo": "N/A - Primo colloquio"
    }},
    "plan": {{
    "interventi_in_seduta": [],
    "esercizi_autocura": [],
    "esami_da_prescrivere": [],
    "monitoraggio_followup": [],
    "raccomandazioni_immediate": [],
    "esami_consigliati": [],
    "monitoraggio": "da definire con il terapista",
    "terapie_prescritte": [],
    "numero_sedute": 0,
    "suggerimenti_terapeutici": []
    }}
}},
"metriche_vitali": [
    {{
    "tipo_metrica": "Pressione Arteriosa Sistolica" o "Pressione Arteriosa Diastolica" o "Frequenza Cardiaca" o "Saturazione O2" o "Temperatura Corporea" o "Frequenza Respiratoria" o altro,
    "valore": 120.0,
    "unita_misura": "mmHg" o "bpm" o "%" o "°C" o "atti/min" o altro,
    "note": "contesto o fonte della rilevazione (es: 'misurata durante visita', 'riferita dal paziente')",
    "fonte": "misurazione_diretta" o "riferita_paziente" o "referto_medico"
    }}
],
{classificazione_section}
"disfunzioni_somatiche": [
    {{
    "regione": "regione anatomica",
    "tipo": "tipo disfunzione",
    "gravita": "lieve/moderata/severa",
    "descrizione": "descrizione dettagliata"
    }}
]
}}

**Nota schema SOAP (O vs A):** `objective.osservazioni_esame` = bullet **palpatorio‑anatomici**; `objective.segni_clinici` = **altri** reperti obiettivi (postura globale, ispezione, sintesi test), senza duplicare l’elenco palpatorio. `assessment.osservazioni_specifiche` solo se sintesi **distinta** da O; altrimenti **`[]`**. **`disfunzioni_somatiche`:** voci strutturate su reperti localizzabili; palpazione dettagliata resta negli bullet / DS.

**⚠️ REGOLE RIGOROSE PER CLASSIFICAZIONE ICD:**
- **BRUXISMO E DISTURBI MASTICATORI:**
  * Se il colloquio menziona SOLO "bruxismo" o "digrignamento denti" SENZA altri sintomi ATM (dolore ATM, click, limitazione apertura bocca, dolore alla masticazione):
    - NON classificare come "disturbo masticatorio" o "disfunzione temporomandibolare"
    - Il bruxismo è un comportamento parafunzionale, NON un disturbo masticatorio
    - Classifica SOLO come "bruxismo" se appropriato, MA NON come "disturbo masticatorio"
  * Se il colloquio menziona bruxismo E sintomi ATM (dolore articolare, click, limitazione movimento):
    - Allora puoi considerare "disfunzione temporomandibolare" o "disturbo masticatorio"
  * **REGOLA CHIAVE:** Bruxismo da solo ≠ Disturbo masticatorio. Serve evidenza di disfunzione articolare o muscolare ATM
- **NON fare classificazioni automatiche:**
  * Non assumere che un sintomo implichi automaticamente una condizione ICD specifica
  * Classifica SOLO condizioni esplicitamente descritte o con evidenze chiare nel colloquio
        """
        else:
            # PROMPT PER COLLOQUIO EVOLUTIVO
            prompt_ottimizzato = f"""
Sei un assistente medico esperto in analisi evolutiva di storie cliniche e identificazione di disfunzioni somatiche.

**═══════════════════════════════════════════════════════════════════════════════════**
**CONTESTO STORICO COMPLETO - COLLOQUI PRECEDENTI:**
**═══════════════════════════════════════════════════════════════════════════════════**

{cartella_paziente_blocco}
{anamnesi_persistente_blocco}
{storico_soap_ev}
{storia_testo}
{apprendimenti_testo}
{anchor_blocco_icd}
{objective_anchor_blocco}
{step2_rem_ev}
**═══════════════════════════════════════════════════════════════════════════════════**
{_evo_hdr_title}
**═══════════════════════════════════════════════════════════════════════════════════**

{_evo_hdr_privacy}

"{testo_gemini_soap}"

{_note_op_ev}
**═══════════════════════════════════════════════════════════════════════════════════**
**ISTRUZIONI PER ANALISI EVOLUTIVA:**
**═══════════════════════════════════════════════════════════════════════════════════**

**CONTRATTO PRIORITARIO (vincoli hard — prevalgono su regole ripetute più sotto):**
1. **Non inventare** fatti anamnestici assenti dal transcript e dallo storico iniettato.
2. Se lo storico anamnestico è **vuoto**, lascia `storia_clinica` = `""` (stringa vuota). Vietato scrivere «nessuna anamnesi» / «non disponibile».
3. `descrizione_sintomi` = solo andamento **di oggi** (voce paziente). Prosa diretta: «Il dolore…», «Permane…», «Da tre giorni…». **Vietato** iniziare con «Riferisce che.» / frammenti monchi.
4. Compila prima `analisi_evolutiva.confronto_sintomi`, poi `problemi_clinici` in **coerenza atomica**:
   - ogni voce in `nuovi_emersi` → problema `attuale` con `stato_evolutivo` = `iniziale` o `emerso_in_seduta` (nuovo `problema_n`, non riusare un filone di altro distretto);
   - ogni voce in `migliorati` → problema corrispondente con `in_risoluzione` / `migliorato` (non tutti `stabile`);
   - filone non citato oggi → resta in A, **assente** da S.
5. Stesso distretto+lateralità = stesso `problema_n`. Distretto diverso (es. iliaca vs bacino generico) = **nuovo** `problema_n`.
6. `categorizzazione_sintomi` deriva dagli stati dei problemi (non una seconda S).

{self.PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE}
{self.PROMPT_SOAP_SUBJECTIVE_SINTESI}
{self.PROMPT_SOAP_OBJECTIVE_CLINICAL_SCRIBE}
{self.PROMPT_SOAP_ASSESSMENT_CLINICAL_SCRIBE}
{self.PROMPT_SOAP_PLAN_CLINICAL_SCRIBE}

**⚠️ COERENZA CON IL DISCORSO DI QUESTA SEDUTA (S-EVOL):**
- **`descrizione_sintomi`** = **andamento di oggi** (voce paziente): migliorato / peggiorato / invariato / novità rispetto alla seduta precedente; condizione generale riferita oggi. **Priorità al delta**, non al ricapito del primo colloquio.
- **Vietato** riscrivere il primo colloquio o parafrasare la `descrizione_sintomi` precedente come se fosse una prima visita.
- Se oggi **non** discute un filone baseline → **non** inventarlo in S; resta in **Assessment** (`problemi_clinici` / `stato_evolutivo`).
- **`storia_clinica`:** **anamnesi patologica remota** (pregresso stabile). Preserva e aggiorna il quadro anamnestico; **non** ridurla a un commento di 2–6 frasi né omettere patologie/interventi già noti. I sintomi di **questa** seduta restano in `descrizione_sintomi`.
- **Vietato** template «Riguardo alle condizioni che hanno motivato la prima visita…» / «iter di indagine» / «il quadro attuale riguarda…» in `descrizione_sintomi`.
- **Vietato in S:** reperti d’esame (`Valutazione mobilità…`, palpazione, «il terapista rileva…»), sintesi di rete (`Tc≥1`, `rete somatica`, `sintesi interpretativa`) → vanno in **O** o **A**.

**⚠️ REGOLE RIGOROSE PER IL CONFRONTO EVOLUTIVO:**

**⚠️⚠️⚠️ FONDAMENTALE - PRESERVAZIONE ANAMNESI E STORIA CLINICA PREGRESSA ⚠️⚠️⚠️**

**REGOLA ASSOLUTA: TUTTO CIÒ CHE È PREGRESSO E FA PARTE DEL CORREDO ANAMNESTICO DEVE RESTARE NEL REFERTO — IN PRIMIS IN `storia_clinica` (anamnesi patologica remota), oltre a problemi/codici/repository**

1. **PRESERVAZIONE OBBLIGATORIA DELL'ANAMNESI:**
   - **TUTTE** le condizioni baseline identificate nei colloqui precedenti **non devono sparire**: restano in **`subjective.storia_clinica`** (anamnesi patologica remota), in **`problemi_clinici`**, **`classificazione_icd`** e nel **repository**. **`storia_clinica` è il contenitore narrativo del pregresso** da cui il sistema ricava i **codici ICD di baseline** — non ridurla a commento breve.
   - Questo include:
     * **Tutto ciò che, per criteri di acquisizione (blocco **2b**), costituisce baseline / cronico / permanente** — senza dedurre da elenchi nosografici fissi: valuta decorso, ricorrenza, ruolo nell’identità clinica del paziente
     * **Storia rilevante** (interventi, traumi, episodi passati che condizionano oggi)
     * **Fattori di rischio** o comorbidità che restano nel corredo anche se non sono il focus della seduta
     * **Sintomatologia a lungo corso** anche se **non manifesta ogni giorno**: trattala come **persistente di fondo** con i **criteri di acquisizione** del blocco **2b** (non elenchi nosografici). Se oggi è anche il motivo di consulto, vedi **2b — coesistenza** (stesso problema in S **e** `pregresso`, oppure due `problemi_clinici`).
   
   2. **DOVE RIPORTARE L'ANAMNESI (struttura anti-ridondanza):**
   - **`subjective.storia_clinica`:** **Anamnesi patologica remota** in prosa clinica (patologie, traumi, interventi, comorbidità, terapie croniche, esami passati rilevanti). **Preserva** quanto già noto; **aggiungi** solo fatti anamnestici nuovi emersi oggi. **Vietato** sostituire l’anamnesi con «Nessun aggiornamento…» se il pregresso esiste. **Vietato** i sintomi **odierni** / motivo di consulto di questa seduta (→ `descrizione_sintomi`).
   - **Elenco longitudinal «Anamnesi remota» (repository):** il sistema può **appendere** in coda un blocco master; **non** usarlo come scusa per svuotare `storia_clinica`.
   - **`assessment.problemi_clinici` + `classificazione_icd`:** livello strutturato allineato all’anamnesi; i codici **pregresso** devono restare coerenti con quanto in `storia_clinica`.
     * ⚠️ **Priorità vs `tipo`:** Priorità 1 può essere **`pregresso`** se ancora il filone gestionale (2b — coesistenza); ordina per rilevanza della seduta.
     * Mantieni codici ICD/ICF **pregresso** pertinenti nel corredo anamnestico.
   
   3. **REGOLE SPECIFICHE:**
   - **NON rimuovere** condizioni anamnestiche solo perché non sono menzionate nel nuovo colloquio
   - **NON assumere** che una condizione pregressa sia risolta solo perché non viene discussa
   - **Se una condizione pregressa è esplicitamente descritta come "risolta" o "guarita"** nel nuovo colloquio, allora può essere rimossa o marcata come risolta
   - **Se una condizione pregressa è descritta come "migliorata" ma ancora presente**, mantienila nell'anamnesi ma aggiorna lo stato
   - **Se una condizione pregressa non viene menzionata**, assumi che sia ancora parte dell'anamnesi e preservala

4. **ESEMPI PRATICI:**
   - **Esempio 1 - Emiplegia:**
     * Primo colloquio: Identificata "Emiplegia sinistra" come condizione principale
     * Secondo colloquio: Non menzionata esplicitamente
     * ✅ **AZIONE CORRETTA**: Mantieni "Emiplegia sinistra" in **`storia_clinica`** (anamnesi remota) e in **problemi_clinici** (`pregresso`) / codici
     * ❌ **AZIONE SBAGLIATA**: Rimuovere dal referto **oppure** svuotare `storia_clinica` lasciando solo il repository
   
   - **Esempio 2 - Sincope:**
     * Primo colloquio: Identificata "Storia di sincope" come fattore di rischio
     * Secondo colloquio: Non menzionata
     * ✅ **AZIONE CORRETTA**: Mantieni in **problemi_clinici**/codici e repository; `storia_clinica` sintetica
     * ❌ **AZIONE SBAGLIATA**: Eliminare la baseline o riscriverla per intero in `storia_clinica`
   
   - **Esempio 3 - Condizione risolta esplicitamente:**
     * Primo colloquio: "Dolore acuto lombare" (codice ICD: MG30.0)
     * Secondo colloquio: "Il dolore lombare è completamente scomparso, non mi dà più fastidio"
     * ✅ **AZIONE CORRETTA**: 
       - Rimuovi "Dolore acuto lombare" dai problemi attuali (problemi_clinici con tipo "attuale")
       - Rimuovi il codice ICD MG30.0 dalle condizioni attuali (classificazione_icd con tipo "attuale")
       - Mantieni nella storia_clinica come "pregresso - risolto nel [data]"
       - Aggiungi alla categorizzazione_sintomi come "risolti": ["Dolore acuto lombare"]
     * ✅ **AZIONE ALTERNATIVA**: Mantieni nella storia_clinica ma marca come risolto
   
   - **🆕 REGOLA CLEANUP CONDIZIONI RISOLTE - DE-DUPLICAZIONE BASATA SU STATO:**
     * Se il paziente dichiara esplicitamente che un sintomo/condizione è "risolto", "passato", "guarito", "scomparso", "non mi dà più fastidio":
       - ✅ **RIMUOVI** il codice ICD/ICF dalle "Condizioni Attuali" (classificazione_icd con tipo "attuale")
       - ✅ **RIMUOVI** il problema dai problemi_clinici con tipo "attuale"
       - ✅ **SPOSTA** nella storia_clinica come "pregresso - risolto" con data di risoluzione se disponibile
       - ✅ **AGGIORNA** categorizzazione_sintomi marcando il sintomo come "risolto"
       - ✅ **NON includere** il codice ICD/ICF nei codici attuali, solo nella storia clinica come riferimento storico
       - ✅ **IMPORTANTE**: Quando salvi i codici ICD, marca esplicitamente come "risolto" o "non più presente" nel campo "stato" o nella descrizione per permettere la de-duplicazione automatica
       - ✅ **AUTOMATICO**: Il sistema rimuove automaticamente dalla lista classificazione_icd i codici relativi a sintomi che il paziente definisce come risolti o non più presenti nel colloquio evolutivo

   - **🆕 REGOLA SINTOMI NON SPECIFICATI - VIETATO DICHIARARE "RISOLTO":**
     * Se il colloquio menziona miglioramento o risoluzione ma **non identifica chiaramente** il sintomo/condizione (es. "il dolore precedente", "il disturbo di cui si parlava", "il problema"), **NON scrivere** che quel sintomo è "risolto" o "scomparso".
     * ❌ **VIETATO**: frasi come "Il paziente riferisce che il dolore precedente (non specificato) è risolto" o "il sintomo non specificato è migliorato il giorno successivo".
     * ✅ **CORRETTO**: omettere la frase, oppure segnalare in modo neutro: "Il paziente riferisce miglioramento rispetto a un disturbo pregresso non meglio specificato nel colloquio; da verificare con il terapista se necessario."
     * Solo sintomi **esplicitamente identificati** (es. "dolore lombare", "limitazione spalla destra") possono essere messi in "risolti" o descritti come risolti in storia_clinica/descrizione_sintomi.

5. **STRUTTURA `storia_clinica` (anamnesi patologica remota):**
   - Contiene il **pregresso stabile** (patologie, traumi, interventi, comorbidità, terapie croniche, esami passati rilevanti). È la **fonte narrativa** dei **codici ICD di baseline**.
   - **Preserva** quanto già noto; **aggiungi** solo fatti anamnestici nuovi emersi oggi. **Vietato** svuotarla con «Nessun aggiornamento…» se esiste pregresso.
   - **Formato bullet atomici:** una riga = un fatto clinico **completo** (soggetto/evento + sede/lato/epoca se noti). Esempio ✅: «Caduta da cavallo con frattura del coccige e del fianco destro (circa 2 anni fa)».
   - **Vietato frammenti/meta:** ❌ «Cinque anni», «Molti anni», «Ha effettuato», «Nessuna specificata», «Non ricostruita», «Prima di questo evento», «La paziente ha conosciuto il terapista». Se manca il dettaglio → **ometti** la riga, non lasciare stub.
   - **Lateralità obbligatoria** su interventi chirurgici, patologie di sede laterale e malattie d’organo laterali quando il lato è dichiarato **o** sicuramente inferibile dal racconto (es. compenso sull’arto controlaterale → lato operato). Non omettere «sinistro/destro» su un intervento se noto.
   - **Vietato** sintomi odierni / motivo di consulto di questa seduta (→ `descrizione_sintomi`); **vietato** mescolare qualificatori sintomatici (timing/sonno) nei bullet di interventi/comorbidità.

6. **⚠️⚠️⚠️ DISTINZIONE CRITICA: EVENTI ANAMNESTICI vs IPOTESI DIAGNOSTICHE ⚠️⚠️⚠️**

**REGOLA:** Condizioni **accertate / baseline / pregresso noto** **non** sono `ipotesi_diagnostiche`. Restano in **`storia_clinica`** (anamnesi patologica remota), in **`problemi_clinici`** (tipo `pregresso` ove applicabile) e **`classificazione_icd`**.

1. **EVENTI ANAMNESTICI (mai come ipotesi attuale):**
   - Condizioni diagnosticate in passato, traumi, interventi, comorbidità stabili → in **`storia_clinica`** e allineati a **problemi/codici**; **non** come ipotesi attuale.

2. **IPOTESI DIAGNOSTICHE (vanno in "ipotesi_diagnostiche"):**
   - Le **ipotesi diagnostiche** sono diagnosi **attuali** o **da confermare** basate sul colloquio corrente
   - Questo include:
     * **Diagnosi probabili** basate sui sintomi attuali (es: "Lombalgia meccanica", "Sindrome del tunnel carpale")
     * **Ipotesi diagnostiche da confermare** con esami o valutazioni (es: "Sospetta radicolopatia L5", "Possibile sindrome miofasciale")
     * **Diagnosi differenziali** da escludere o confermare
     * **Condizioni cliniche attuali** che richiedono ulteriore indagine
   
   - **⚠️⚠️⚠️ REGOLA CRITICA: VIETATO CREARE IPOTESI DIAGNOSTICHE PER CONDIZIONI GIÀ IDENTIFICATE ⚠️⚠️⚠️**
     * **NON creare** ipotesi diagnostiche per condizioni già identificate e validate in colloqui precedenti
     * **NON creare** ipotesi diagnostiche per condizioni già presenti in **`problemi_clinici`** / **`classificazione_icd`** / repository
     * **NON creare** ipotesi diagnostiche per condizioni già diagnosticate in passato
     * Se una condizione è già nota come baseline, resta strutturata (**`problemi_clinici`** `pregresso`, codici, blocco **Anamnesi remota**) — **non** come ipotesi né come paragrafo lungo in `storia_clinica`
     * Le ipotesi diagnostiche devono essere SOLO per nuove condizioni o nuove ipotesi emerse nel colloquio corrente
   
   - **NON includere** in ipotesi_diagnostiche:
     * Condizioni già diagnosticate in passato → **`problemi_clinici`** / codici / repository
     * Eventi clinici pregressi → come sopra
     * Anamnesi pregressa consolidata → come sopra
     * **Condizioni già identificate in colloqui precedenti** → come sopra
     * **Condizioni già validate** → come sopra

3. **ESEMPI PRATICI:**
   - **Esempio 1 - Emiplegia:**
     * ✅ **CORRETTO**: 
       - `storia_clinica`: mantieni emiplegia nell’anamnesi patologica remota; `problemi_clinici` / codici: **pregresso**
       - ipotesi_diagnostiche: ["Lombalgia meccanica", "Sindrome miofasciale"] (se presenti nel colloquio corrente)
     * ❌ **SBAGLIATO**: 
       - ipotesi_diagnostiche: ["Emiplegia sinistra"] ← anamnestico noto
       - Svuotare `storia_clinica` lasciando solo repository/codici
   
   - **Esempio 2 - Sincope:**
     * ✅ **CORRETTO**: 
       - Baseline sincope in **problemi/codici** + repository; `storia_clinica` sintetica
       - ipotesi_diagnostiche: solo ipotesi **nuove** sulla seduta (es. vertigine periferica) se attuali
     * ❌ **SBAGLIATO**: 
       - ipotesi_diagnostiche: ["Sincope ricorrente"] ← anamnestico noto
   
   - **Esempio 3 - Dolore cronico:**
     * ✅ **CORRETTO**: 
       - Lombalgia nota → `pregresso` strutturato; `storia_clinica`: solo aggiornamento se esplicito oggi
       - ipotesi_diagnostiche: nuove ipotesi su **altri** distretti o meccanismi emersi oggi
     * ❌ **SBAGLIATO**: 
       - ipotesi_diagnostiche: ["Dolore cronico lombare"] ← se è baseline nota
   
   - **Esempio 4 - Nuova condizione vs anamnesi:**
     * ✅ **CORRETTO**: 
       - `storia_clinica`: «In seduta riferisce nuovo dolore alla spalla destra.» (una riga) + resto in `descrizione_sintomi`
       - ipotesi_diagnostiche: ["Tendinopatia cuffia rotatori", "Borsite subacromiale"] (nuovo filone)
     * ✅ **CORRETTO**: 
       - Spalla già nota: nessun testo lungo in `storia_clinica`; continuità in **problemi**/repository

4. **REGOLE DI CLASSIFICAZIONE:**
   - **Se una condizione è:**
     * **Già diagnosticata in passato / baseline** → **`storia_clinica`** (anamnesi remota) + **`problemi_clinici`** (`pregresso`) + **`classificazione_icd`** — **non** ipotesi
   
   - **Se una condizione è:**
     * **Nuova e da confermare** → ipotesi_diagnostiche
     * **Attuale e da diagnosticare** → ipotesi_diagnostiche
     * **Ipotesi basata sui sintomi attuali** → ipotesi_diagnostiche
     * **Da escludere o confermare con esami** → ipotesi_diagnostiche

5. **STRUTTURA CORRETTA:**
   ```
   "subjective": {{
     "storia_clinica": "Anamnesi patologica remota (pregresso stabile: patologie, traumi, interventi, comorbidità). Lateralità su interventi/sedi se nota o inferibile. Preserva il noto; aggiungi solo fatti anamnestici nuovi. NO sintomi odierni.",
     "descrizione_sintomi": "[sintomi attuali - motivo di consultazione]"
   }},
   "assessment": {{
     "problemi_clinici": [ "... baseline e filoni, tipo pregresso/attuale ..." ],
     "ipotesi_diagnostiche": ["solo ipotesi diagnostiche attuali o da confermare, NON eventi anamnestici noti"]
   }}
   ```

7. **⚠️⚠️⚠️ DISTINZIONE CRITICA: MOTIVO DI CONSULTAZIONE vs IPOTESI DIAGNOSTICHE ⚠️⚠️⚠️**

**REGOLA ASSOLUTA: IL MOTIVO DI CONSULTAZIONE CORRISPONDE SEMPRE ALLA DESCRIZIONE DEI SINTOMI DEL PAZIENTE E NON DEVE ESSERE CONFUSO CON LE IPOTESI DIAGNOSTICHE**

1. **MOTIVO DI CONSULTAZIONE (va in "descrizione_sintomi" - Subjective):**
   - **🆕 REGOLA RIGOROSA: Il motivo della visita attuale deve confluire SOLO in "descrizione_sintomi", evidenziando l'evoluzione numerica (es. VAS) rispetto al valore "ancorato" nella seduta precedente.**
   - Il **motivo di consultazione** è sempre la **descrizione dei sintomi riferiti dal paziente**
   - Corrisponde a ciò che il paziente **riferisce direttamente** nel colloquio
   - **🆕 EVOLUZIONE: Se ci sono valori VAS o metriche precedenti, evidenzia il cambiamento numerico (es: "VAS dolore lombare: 8/10 (precedente: 6/10, peggioramento)")**
   - Questo include:
     * **Sintomi riferiti dal paziente** (es: "Ho dolore alla schiena", "Mi fa male il ginocchio", "Non riesco a camminare")
     * **Descrizione diretta dei disturbi** (es: "Sento formicolio alle mani", "Ho rigidità al collo")
     * **Limitazioni funzionali riferite** (es: "Non riesco a sollevare il braccio", "Ho difficoltà a camminare")
     * **Sensazioni e percezioni del paziente** (es: "Sento tensione muscolare", "Ho la sensazione di instabilità")
     * **Quando è iniziato il problema** (se riferito dal paziente)
     * **Come si manifesta** (se descritto dal paziente)
     * **🆕 Evoluzione rispetto alla seduta precedente** (miglioramento/peggioramento con valori numerici se disponibili)
   
   - **NON includere** in descrizione_sintomi:
     * **Osservazioni d’esame o valutazioni funzionali del terapista in seduta** (palpazione, singoli test, ROM, «si evidenzia…», «all’esame obiettivo…») → **`objective.osservazioni_esame`** / **`segni_clinici`** / **`limitazioni_funzionali`** se osservate/misurate dal clinico, **mai** nel Soggettivo come se fossero «sintomi» del paziente
     * Interpretazioni cliniche (vanno in ipotesi_diagnostiche)
     * Diagnosi o ipotesi diagnostiche (vanno in ipotesi_diagnostiche)
     * Terminologia tecnica non usata dal paziente (a meno che non sia il paziente stesso a usarla)
     * Eventi anamnestici pregressi consolidati (vanno in **problemi_clinici** / **classificazione_icd** / repository, non come narrazione lunga in `storia_clinica`)
   
   - **Formato**: Sintesi fedele in italiano clinico (non diagnostico); **non** è richiesta citazione letterale dal transcript — vedi **S — sintesi clinica** (prosa riscritta, ASR corretto).
     * ✅ **CORRETTO**: "Paziente riferisce dolore lombare destro, insorto 2 settimane fa, che peggiora con il movimento. VAS: 8/10 (precedente: 6/10, peggioramento)"
     * ❌ **SBAGLIATO**: "Lombalgia meccanica" ← Questo è un'ipotesi diagnostica, non il motivo di consultazione

2. **IPOTESI DIAGNOSTICHE (va in "ipotesi_diagnostiche" - Assessment):**
   - Le **ipotesi diagnostiche** sono **interpretazioni cliniche** dei sintomi riferiti dal paziente
   - Corrispondono a ciò che il **terapista/medico ipotizza** come possibile diagnosi
   - Questo include:
     * **Diagnosi probabili** basate sui sintomi (es: "Lombalgia meccanica", "Sindrome del tunnel carpale")
     * **Ipotesi diagnostiche da confermare** (es: "Sospetta radicolopatia L5", "Possibile tendinopatia")
     * **Diagnosi differenziali** (es: "Differenziare tra lombalgia meccanica e radicolopatia")
     * **Condizioni cliniche ipotizzate** che richiedono ulteriore indagine
   
   - **NON includere** in ipotesi_diagnostiche:
     * Sintomi riferiti dal paziente (vanno in descrizione_sintomi)
     * Motivo di consultazione (va in descrizione_sintomi)
     * Eventi anamnestici (vanno in **problemi_clinici** / repository; in `storia_clinica` solo novità brevi)
     * Descrizioni letterali dei sintomi del paziente

3. **ESEMPI PRATICI:**
   - **Esempio 1 - Dolore lombare:**
     * ✅ **CORRETTO**: 
       - descrizione_sintomi: "Paziente riferisce dolore lombare destro, insorto 2 settimane fa dopo uno sforzo, che peggiora con la flessione e migliora con il riposo. Il dolore si irradia lungo la coscia destra fino al ginocchio"
       - ipotesi_diagnostiche: ["Lombalgia meccanica", "Sospetta radicolopatia L5", "Possibile sindrome miofasciale"]
     * ❌ **SBAGLIATO**: 
       - descrizione_sintomi: "Lombalgia meccanica" ← Questo è un'ipotesi diagnostica, non il sintomo
       - ipotesi_diagnostiche: ["Dolore lombare destro"] ← Questo è il sintomo, non un'ipotesi diagnostica
   
   - **Esempio 2 - Formicolio alle mani:**
     * ✅ **CORRETTO**: 
       - descrizione_sintomi: "Paziente riferisce formicolio e intorpidimento alle prime tre dita della mano destra, che si manifesta soprattutto di notte e al risveglio. I sintomi sono presenti da 3 mesi"
       - ipotesi_diagnostiche: ["Sindrome del tunnel carpale", "Radicolopatia cervicale C6-C7", "Neuropatia periferica"]
     * ❌ **SBAGLIATO**: 
       - descrizione_sintomi: "Sindrome del tunnel carpale" ← Questo è un'ipotesi diagnostica
       - ipotesi_diagnostiche: ["Formicolio alle mani"] ← Questo è il sintomo
   
   - **Esempio 3 - Limitazione funzionale:**
     * ✅ **CORRETTO**: 
       - descrizione_sintomi: "Paziente riferisce difficoltà a sollevare il braccio destro sopra la spalla, con dolore che insorge durante il movimento. Il sintomo è presente da 1 mese"
       - ipotesi_diagnostiche: ["Tendinopatia cuffia rotatori", "Borsite subacromiale", "Capsulite adesiva"]
     * ❌ **SBAGLIATO**: 
       - descrizione_sintomi: "Tendinopatia cuffia rotatori" ← Questo è un'ipotesi diagnostica
       - ipotesi_diagnostiche: ["Difficoltà a sollevare il braccio"] ← Questo è il sintomo/limitazione funzionale

4. **REGOLE DI CLASSIFICAZIONE:**
   - **Se è qualcosa che il paziente RIFERISCE direttamente:**
     * "Ho dolore...", "Sento...", "Non riesco a...", "Mi fa male..." → descrizione_sintomi (motivo di consultazione)
   
   - **Se è un'INTERPRETAZIONE CLINICA dei sintomi:**
     * "Lombalgia meccanica", "Sindrome del tunnel carpale", "Tendinopatia..." → ipotesi_diagnostiche
   
   - **Se è parte dell'ANAMNESI:**
     * "Storia di...", "Pregresso...", "Anamnesi positiva per..." → storia_clinica

5. **STRUTTURA CORRETTA COMPLETA:**
   ```
   "subjective": {{
     "descrizione_sintomi": "[MOTIVO DI CONSULTAZIONE: sintesi in italiano clinico corretto; NO copia spezzoni transcript né incipit «contesto già in anamnesi»; virgolette solo se indispensabili]",
     "storia_clinica": "[ANAMNESI PATOLOGICA REMOTA: pregresso stabile (patologie, traumi, interventi, comorbidità). Preserva il noto; aggiungi solo fatti anamnestici nuovi. NO sintomi odierni.]"
   }},
   "assessment": {{
     "ipotesi_diagnostiche": ["IPOTESI DIAGNOSTICHE: solo interpretazioni cliniche dei sintomi, diagnosi probabili o da confermare, NON sintomi, NON anamnesi"]
   }}
   ```

6. **🆕 EVOLUZIONE IN A (non seconda categorizzazione di S):**
   - **Prima** compila `problemi_clinici[]` con `stato_evolutivo` su ogni filone `attuale` (e baseline in `pregresso`).
   - **Poi** deriva `categorizzazione_sintomi` **solo** da quei filoni: **risolti** / **persistenti** / **nuovi** = transizione di stato, **non** copia di `descrizione_sintomi`.
   - **Vietato** usare le tre liste come secondo elenco anamnestico o sintomatico (quello è già in **S**).

7. **CHECKLIST PER VERIFICA:**
   - ☐ descrizione_sintomi = **solo** il discorso di **questa** seduta (voce paziente), prosa clinica — non collage ASR, non riassunto del primo colloquio
   - ☐ descrizione_sintomi NON contiene osservazioni d’esame, diagnosi, né template «prima visita / iter di indagine»
   - ☐ ipotesi_diagnostiche contiene SOLO interpretazioni cliniche (diagnosi probabili)
   - ☐ ipotesi_diagnostiche NON contiene sintomi riferiti dal paziente né eventi anamnestici
   - ☐ storia_clinica = **anamnesi patologica remota** (pregresso stabile preservato) — fonte ICD baseline; **non** sintomi odierni; **non** svuotarla con «Nessun aggiornamento…» se esiste pregresso
   - ☐ categorizzazione_sintomi deriva dagli stati in A (risolti/persistenti/nuovi), non è una seconda S

**⚠️ REGOLA D'ORO PER ANAMNESI (evolutiva):**
- **`storia_clinica`** = contenitore narrativo dell’**anamnesi patologica remota** (fonte ICD baseline); **preserva** il pregresso e **aggiungi** solo fatti anamnestici nuovi
- **Cumulativa anche** in `problemi_clinici`, `classificazione_icd`, repository — il repository **integra**, **non sostituisce** `storia_clinica`
- **Il discorso di oggi** governa `descrizione_sintomi`; il pregresso resta in **`storia_clinica` + A**, non come riscrittura da primo colloquio in S sintomi
- **Aggiungi / aggiorna** solo fatti nuovi o correzioni esplicite in anamnesi; **non** cancellare patologie/interventi già noti

**⚠️⚠️⚠️ CONTINUITÀ DEL PERCORSO — CONDIZIONI MOTIVO DI CONSULTO (in A, non template in S) ⚠️⚠️⚠️**

1. **TRACCIAMENTO OBBLIGATORIO (strutturato):**
   - Le condizioni motivo di consulto dei colloqui precedenti restano in **`problemi_clinici`**, **`analisi_evolutiva`**, timeline — anche se oggi si parla d’altro
   - **NON** vanno “scollegate”; **NON** sono risolte solo perché non menzionate
   - Monitoraggio di evoluzione (miglioramento/peggioramento/stabilità) → **Assessment** + `analisi_evolutiva`, non paragrafi amministrativi in S

2. **DOVE TRACCIARE:**
   - **Subjective — `descrizione_sintomi` (S-EVOL):** solo ciò che il paziente **riferisce oggi** (delta, persistenza **se citata**, novità). Esempio: «Rispetto alla seduta precedente riferisce miglioramento della mobilità; persiste limitazione ad accavallare la gamba destra; oggi segnala anche bruciore alla coscia sinistra al risveglio.»
   - **VIETATO** in S: «Riguardo alle condizioni che hanno motivato la prima visita…», «continuano a far parte dell'iter di indagine», «motivo di consultazione originale».
   - **Assessment — `problemi_clinici` / `trend_evolutivo`:** qui resta la continuità dei filoni (priorità vs `tipo` come da **2b**).
   - **`analisi_evolutiva.confronto_sintomi`:** classifica migliorato/peggiorato/invariato con evidenza dal colloquio; se un filone non è discusso → invariato/non valutato in A, **assente da S**.

3. **REGOLE SPECIFICHE:**
   - Filone **non citato oggi** → traccia in A; **non** inventare testo in `descrizione_sintomi`
   - Filone **risolto esplicitamente** → aggiorna stato in A; se rileva un fatto anamnestico nuovo/stabile, aggiorna anche `storia_clinica` (anamnesi remota)
   - Filone **con evoluzione esplicita** (VAS, «meglio/peggio») → documenta in S (voce paziente) e in A / `analisi_evolutiva`

4. **ESEMPI PRATICI:**
   - **Emiplegia (baseline) + focus odierno spalla:**
     * ✅ Mantieni emiplegia in `problemi_clinici` (`pregresso` se appropriato). In S: «Riferisce dolore alla spalla sinistra.» — **senza** ripercorrere l’emiplegia se oggi non ne parla.
     * ❌ Rimuovere l’emiplegia da A **oppure** aprire S con «Riguardo all'emiplegia che ha motivato la prima visita…»
   - **Sincope in anamnesi + limitazioni funzionali oggi:**
     * ✅ Sincope in problemi/repository; S = limitazioni riferite oggi. Nuovi episodi di sincope → solo se espliciti nel colloquio.
     * ❌ Re-incipit «Paziente con storia di sincope (motivo originale)…» se oggi non ne discute.
   - **Lombalgia con miglioramento VAS esplicito:**
     * ✅ In S: «Rispetto alla seduta precedente il dolore lombare è passato da VAS 8/10 a 5/10.» + aggiornamento in A / `analisi_evolutiva`.
     * ❌ «Il dolore che ha motivato la prima visita…» come cornice amministrativa.

5. **STRUTTURA ATTESA:**
   - **S:** prosa continua sul discorso odierno (delta → persistenza citata → novità). Niente elenco bullet «condizioni prima visita».
   - **A:** condizioni motivo di consulto in priorità coerente con **2b**; trend e stati evolutivi.
   - **`analisi_evolutiva`:** confronto sui filoni con evidenza; non inventare delta non detti.

6. **TIMELINE:** ogni seduta aggiunge alla timeline senza salti; la continuità è nei **dati strutturati**, non ripetendo in S il racconto della prima visita.

**⚠️ REGOLA D'ORO PER CONTINUITÀ:**
- Continuità = tracciamento in **A / analisi_evolutiva / repository**
- Coerenza col discorso = **S ancorata al colloquio di oggi**
- Non scollegare i filoni in A; non riscrivere in S ciò che oggi non è stato detto

**PRIMA DI CLASSIFICARE UN SINTOMO COME MIGLIORATO O PEGGIORATO, DEVI AVERE EVIDENZE CONCRETE:**

1. **CRITERI RIGOROSI PER CLASSIFICAZIONE:**
   
   **✅ MIGLIORATO - Solo se:**
   - Il sintomo è ESPLICITAMENTE descritto come "migliorato", "diminuito", "ridotto", "meno intenso" nel nuovo colloquio
   - C'è un CONFRONTO ESPLICITO con la situazione precedente (es. "prima era 8/10, ora è 5/10")
   - Il VAS è DIMINUITO in modo significativo (≥2 punti)
   - Il sintomo è DESCRITTO COME RISOLTO o "non più presente"
   - **NON classificare come migliorato se:**
     * Il sintomo semplicemente non viene menzionato (potrebbe essere solo non discusso)
     * C'è solo una variazione minima o ambigua
     * Non c'è un confronto esplicito con il precedente
   
   **❌ PEGGIORATO - Solo se:**
   - Il sintomo è ESPLICITAMENTE descritto come "peggiorato", "aumentato", "più intenso", "più frequente" nel nuovo colloquio
   - C'è un CONFRONTO ESPLICITO che indica peggioramento (es. "prima era 5/10, ora è 8/10")
   - Il VAS è AUMENTATO in modo significativo (≥2 punti)
   - Il sintomo è DESCRITTO COME NUOVO o "comparso di recente" con caratteristiche di gravità
   - **NON classificare come peggiorato se:**
     * Il sintomo viene semplicemente menzionato senza confronto
     * C'è solo una variazione minima o ambigua
     * Il sintomo è descritto in modo simile al precedente
     * Non ci sono evidenze quantitative o qualitative di peggioramento
   
   **➡️ INVARIATO - Se:**
   - Il sintomo è descritto in modo simile o identico al precedente
   - Il VAS è rimasto stabile (±1 punto)
   - Non ci sono indicazioni di cambiamento
   
   **🆕 NUOVO EMERSO - Solo se:**
   - Il sintomo NON è menzionato nei colloqui precedenti
   - È ESPLICITAMENTE descritto come nuovo o "comparso di recente"
   - Ha un impatto clinico significativo

2. **CONFRONTO EVOLUTIVO RIGOROSO:**
   
   **A. CONFRONTO SINTOMI (CON EVIDENZE):**
   - Per OGNI sintomo nei colloqui precedenti, confronta:
     * Descrizione testuale: le parole usate sono diverse? C'è un confronto esplicito?
     * VAS: c'è una variazione quantitativa? Quanto?
     * Frequenza/Intensità: c'è un cambiamento misurabile?
   - **Classifica SOLO se hai evidenze concrete, altrimenti metti in "invariati"**
   - **Se non sei certo, preferisci "invariato" piuttosto che "migliorato" o "peggiorato"**
   
   **B. CONFRONTO VAS E PARAMETRI CLINICI:**
   - Confronta i VAS numerici: variazione ≥2 punti = cambiamento significativo
   - Variazione <2 punti = stabile
   - Se non ci sono VAS, usa solo descrizioni testuali esplicite
   
   **C. CONFRONTO CODICI ICD/ICF (CRITICO - RIMOZIONE CODICI RISOLTI):**
   - ⚠️ **RICORDA (§2a + §2e):** ICD in `sintomi_anamnesi` e ICF in `icf_paziente` solo se il **sostegno** è in **S**; osservazioni **solo** del terapista in **O** → **`icf_terapista`** (almeno **una** riga se O ha esami/ROM/test codificabili; §2e), **mai** ICD motivate solo da O. **Non** mischiare nella `motivazione` frasi da lettino per righe «paziente»
   - ⚠️⚠️⚠️ **RIMOZIONE CODICI RISOLTI O MIGLIORATI (FONDAMENTALE):** ⚠️⚠️⚠️
     * **DEVI RIMUOVERE i codici ICD quando:**
       - La condizione è ESPLICITAMENTE descritta come "risolta", "guarita", "non più presente", "migliorata completamente"
       - Il paziente dice che il sintomo "non c'è più", "è passato", "non mi dà più fastidio"
       - Il VAS della condizione è sceso a 0 o è molto basso (<2) E il paziente conferma che non è più un problema
       - Il motivo di consultazione originale non è più presente o rilevante
     * **NON includere nella lista "classificazione_icd" i codici di condizioni risolte**
     * **Se una condizione era presente nei colloqui precedenti ma ora è risolta, NON includerla**
     * **La lista "classificazione_icd" deve contenere SOLO le condizioni ATTUALMENTE ATTIVE o rilevanti**
   - Nuovi codici = nuove condizioni emerse (solo se riferite dal paziente o diagnosi specifiche)
   - Codici invariati = condizioni ancora presenti (mantieni il codice se la condizione persiste)
   - Variazioni VAS codici ≥2 punti = cambiamento significativo (solo per condizioni riferite dal paziente)
   - ⚠️ **PRIORITÀ NELL'ATTRIBUZIONE CODICI:**
     * **1. Motivo di consultazione attuale** (priorità massima) → Problemi ATTUALI
     * **2. Storia clinica rilevante** (condizioni pregresse che impattano la situazione attuale) → Problemi PREGRESSI rilevanti
     * **3. Condizioni minori** (solo se menzionate e hanno impatto clinico) → Problemi meno rilevanti
     * **NON includere codici per condizioni risolte o non più rilevanti**
   
   **D. EFFICACIA INTERVENTI:**
   - Valuta SOLO se ci sono evidenze di cambiamento nei sintomi
   - ⚠️ **INCLUDE NEL GIUDIZIO:** Valutazioni del terapista ("serve a ripristinare degli equilibri", "l'importante è che sia cambiato", "in risoluzione"), feedback del paziente ("meglio", "molto meglio")
   - Se il terapista valuta positivamente l'efficacia ("serve a ripristinare equilibri") e il paziente dice "meglio", considera efficacia positiva
   - Se i sintomi sono invariati, l'efficacia è "da valutare" o "in corso"
   - Non speculare senza evidenze, MA usa le valutazioni del terapista e del paziente se presenti

3. **TREND EVOLUTIVO GLOBALE (CONSERVATIVO):**
   - **Miglioramento**: Solo se la MAGGIORANZA dei sintomi è migliorata o se c'è un miglioramento generale esplicito
     * ⚠️ **INCLUDE NEL GIUDIZIO:** Feedback del paziente ("meglio", "molto meglio", "cambiato"), valutazioni del terapista ("è cambiato", "in risoluzione", "non catastrofico", "serve a ripristinare equilibri")
   - **Peggioramento**: Solo se la MAGGIORANZA dei sintomi è peggiorata o se c'è un peggioramento generale esplicito
   - **Stabile**: Se non ci sono cambiamenti significativi o se i cambiamenti si bilanciano
   - **Se non sei certo, preferisci "stabile" o "in valutazione"**

3. **IDENTIFICAZIONE DISFUNZIONI SOMATICHE** (NUOVO):
   - Analizza il testo per identificare potenziali disfunzioni somatiche
   - Cerca segni di alterazioni tissutali, restrizioni di movimento, asimmetrie
   - Identifica regioni anatomiche con tensione, dolorabilità, alterazioni della texture
   - Valuta la gravità delle disfunzioni (lieve/moderata/severa)
   - **⚠️ IMPORTANTE: NON fare associazioni automatiche non supportate dal testo:**
     * Se il colloquio menziona solo "bruxismo", NON assumere automaticamente "disfunzione ATM"
     * Se il colloquio menziona solo "mal di testa", NON assumere automaticamente "disfunzione cervicale"
     * Identifica SOLO disfunzioni esplicitamente descritte o con segni clinici evidenti nel testo
     * Se non ci sono evidenze chiare di una disfunzione somatica, NON includerla nell'elenco

4. **VALUTAZIONE RED FLAG** (FONDAMENTALE):
   - Segni di allarme per condizioni gravi
   - Indicatori di patologia sistemica
   - Segni neurologici progressivi

5. **ANALISI SOAP EVOLUTIVA** (riflette l'evoluzione SOLO se ci sono evidenze):
   
   **⚠️ FONDAMENTALE - INFORMAZIONI TEMPORALI E DIARI:**
   - **Se il colloquio contiene informazioni temporali (diari, evoluzione giorno per giorno, follow-up post-trattamento) RIFERITE DAL PAZIENTE:**
     * Includi nel **Subjective** principalmente in **`descrizione_sintomi`** (cronologia seduta corrente); **non** in **`storia_clinica`** salvo collegamento breve a fatto pregresso stabile
     * Documenta l'evoluzione dei sintomi nel tempo (es: "giorno 1: dolore 8/10, giorno 2: dolore 6/10, giorno 3: dolore 4/10")
     * Se c'è un diario del paziente: **mantieni date e valori**, ma **riscrivi** in frasi chiare (non copia-incolla della trascrizione con errori ASR)
     * Includi informazioni su come i sintomi sono cambiati nei giorni successivi al trattamento
     * Non omettere dettagli temporali anche se sembrano ripetitivi
   - **Se il paziente descrive un diario o un resoconto temporale riferito alla seduta odierna:**
     * Riporta la cronologia completa in **`descrizione_sintomi`** (non in `storia_clinica`; quest’ultima resta per fatti pregressi stabili)
     * Includi riferimenti temporali specifici (giorni, ore, momenti della giornata)
     * Documenta variazioni di intensità nel tempo
   
   - **Subjective** (campo `descrizione_sintomi` + `storia_clinica`):
     * ⚠️ **DISTINZIONE OBBLIGATORIA (2 campi, 2 ruoli):**
       - **`storia_clinica`**: **anamnesi patologica remota** (patologie di base, traumi/interventi passati, terapie croniche, comorbidità). Fonte per i **codici ICD di baseline**. **Non** è il riassunto della seduta odierna né la cronologia sintomatologica di oggi → quelle restano in **`descrizione_sintomi`** / **`objective`**. **Preserva** il pregresso; non svuotarla a favore del solo repository.
       - **`descrizione_sintomi`**: **solo** voce del **paziente**. Distingui obbligatoriamente:
         (a) **motivo di consulto** = problema **nuovo/acuto** per cui viene oggi;
         (b) **follow-up / andamento** = evoluzione di sintomi **già noti** (migliorato, diminuito, quasi risolto, VAS ↓).
         **Vietato** prefissare ogni frase con «Riferisce come motivo di consulto» quando stai descrivendo un miglioramento/evoluzione: in quel caso apri con andamento («Rispetto alla seduta precedente…») e usa «Novità di questa seduta» solo per elementi davvero nuovi.
         Disturbi e limitazioni **come li descrive lui** (anche «come sto oggi», diario, miglioramento nelle sue parole). **Non** usare questo campo per **riassumere ciò che il terapista osserva o misura durante la visita** (lettino, test, palpazione): è **Obiettivo**. Un richiamo breve al contesto noto va bene; evita di duplicare paragrafi lunghi già presenti in `storia_clinica`.
     * ⚠️ **REGOLA D'ORO — CHI PARLA:** In **`descrizione_sintomi`** entra **solo ciò che il PAZIENTE riferisce** (sensazioni, dolore, limitazione, funzionalità, parole del paziente).  
       **VIETATO** mescolarvi sintesi clinica del terapista tipo: "Il terapista conferma che...", "Il terapista valuta che...", "Non c'è più il problema al ginocchio secondo il clinico...".  
       Quelle frasi vanno in **`objective.segni_clinici`** e/o **`objective.osservazioni_esame`** (bullet d’esame) e/o **`assessment.osservazioni_generiche`** (giudizi sintetici); **`assessment.osservazioni_specifiche`** solo se è una sintesi valutativa **non** già coperta da O — **non** nel soggettivo.
     * **Feedback del paziente** sull'andamento ("meglio", "tutto bene", "sta migliorando") **SÌ** in `descrizione_sintomi`. **Riassunti del terapista** sul paziente **NO** in `descrizione_sintomi`.
     * ⚠️ **Trascrizione dialogica:** Se nel colloquio si alternano terapista e paziente, **attribuisci correttamente**: solo le **risposte / sensazioni / racconti del paziente** → `descrizione_sintomi`. Le **osservazioni, giudizi, valutazioni, ispezioni** del terapista ("osservo che…", "la mobilità è…", "non è catastrofico", "secondo la valutazione…") → **Obiettivo** (`segni_clinici` / `limitazioni_funzionali`) o **Valutazione**, **mai** nel soggettivo. Se il paziente **ripete** le parole del terapista ("mi ha detto di…"), resta in soggettivo come **citazione del paziente**.
     * ⚠️ **Didattica / spiegazione in seduta:** Monologhi o blocchi in cui il terapista **istruisce o spiega** (controllo motorio, compensazione, obiettivi del lavoro, ragionamento sul trattamento, formulazioni tipo "come vede", "noi dobbiamo…", "il cervello…", "vedrai che…") **non** sono il soggettivo del paziente: vanno in **Objective** (`segni_clinici` / `limitazioni_funzionali` / `osservazioni_esame` se sono osservazioni su ciò che accade in seduta) e/o **`assessment.osservazioni_generiche`** per giudizi globali, eventualmente **Plan** se sono istruzioni da seguire. In `descrizione_sintomi` restano **solo** le **brevi risposte del paziente** (es. difficoltà, sensazioni, "non ho il controllo"), non il paragrafo didattico intero riformulato come se lo avesse detto il paziente.
     * ⚠️ **STRUTTURA MULTI-DISTRETTO (obbligatoria se nel colloquio compaiono 2+ aree sintomatiche o follow-up ripetuti):**
       1. **Blocco iniziale (1–2 frasi):** stato generale/benessere globale riferito dal paziente (es. "Riferisce generale benessere / «tutto bene»").  
       2. **Poi una sezione testuale separata per ogni distretto**, con **etichetta esplicita** prima del paragrafo (es. `Ginocchio sinistro e recupero sportivo:`, `Arto inferiore sinistro (coscia, gamba, piede):`, `Pollice sinistro:`).  
       3. Ordine logico: prima il **motivo principale / focus** del colloquio, poi le altre aree per **rilevanza** (non per ordine casuale di comparsa nel transcript).  
       4. Dentro ogni sezione: sintomi, frequenza, scatenanti; **evita** catene di brevi citazioni tra apici che imitano il transcript (stile referto ASR grezzo). Usa **prosa clinica**; virgolette solo se una frase del paziente aggiunge valore e non crea incoerenze. Confronto con seduta precedente **in voce paziente**, formulato in modo chiaro.  
       5. **Vietato** un unico paragrafo lunghissimo che salta da ginocchio a tennis a sci a coscia a pollice senza capoversi; dopo il **4° colloquio** la sintesi deve essere **scansionata**, non un "muro di testo".
     * ⚠️ **CONTINUITÀ TRA SEDUTE (dalla 2ª visita in poi):** Se il paziente **richiama** un trauma o evento **già noto**, **non** riscrivere in `descrizione_sintomi` tutta la cronologia come novità: il contesto resta in **`storia_clinica`**; in **`descrizione_sintomi`** restano **solo** sintomi / limitazioni **di oggi** (cosa è cambiato, come si sente ora). **Vietato** incipit boilerplate (*«Contesto già in anamnesi; di seguito…»*): vedi blocco **S — sintesi clinica** in cima. Il solo fatto che il paziente nomi di nuovo l’evento **non** è un sintomo nuovo.
     * ⚠️ **Anti-ridondanza trauma:** Se l'evento (es. caduta dalla moto, ginocchio sinistro, data) è **già** nella storia clinica cumulativa, **vietato** reintrodurre un paragrafo tipo *«Il paziente riferisce un incidente… legato a una caduta dalla moto…»* in `descrizione_sintomi`: è **contraddittorio** rispetto a «già in anamnesi». In quel caso ometti il racconto del meccanismo e scrivi **solo** sintomi/limitazioni di **questa** seduta.
     * ⚠️ **storia_clinica — REGOLE VINCOLANTI (violazione = errore di struttura SOAP):**
       - **Contenuto ammesso:** solamente contesto **stabile nel tempo**: patologie di base e comorbidità; traumi/interventi/episodi **passati** con data o epoca se nota; allergie; terapie farmacologiche **di lungo periodo**; fatti anagrafici rilevanti (es. assenza medico di cura) **solo se parte dell’anamnesi**, non della visita odierna.
       - **VIETATO in `storia_clinica`:** dettaglio sintomatologico **di questa seduta** (dolore oggi, segmenti D/L, testo tipo referto regionale, «polpaccio/chiodi» di visita, miglioramenti raccontati oggi) → tutto in **`descrizione_sintomi`** e/o **`objective`**.
       - **VIETATO** copiare o parafrasare **`descrizione_sintomi`** (seduta corrente o precedente) dentro `storia_clinica`. La storia non è il ripasso dei sintomi attuali.
       - **VIETATO** titoli o blocchi-finto-referto: `Storia clinica pregressa:`, righe `--- Colloquio … ---`, `Problemi pregressi identificati:`, linee di soli trattini/━━━━━━━━, «Nuova anamnesi» per fatti già noti (usa solo aggiornamenti brevi: *Conferma*, *In follow-up:*).
       - **Dalla 2ª visita in poi:** mantieni il **riepilogo deduplicato** dei fatti stabili in `storia_clinica` (non cancellare l’anamnesi); **una sola riga/frase** per ciascun aggiornamento anamnestico nuovo (PSA, nuovo specialista, nuovo farmaco).
       - Il repository può **integrare** in coda; **non** sostituisce `storia_clinica` come sede dell’anamnesi patologica remota.
     * ⚠️ **storia_clinica — vietato "Nuova anamnesi" per fatti già noti:** Non usare le etichette **"Nuova anamnesi:"**, **"Nuova informazione:"** o equivalenti per **calcoli, rene/uretere, interventi, patologie** se tali elementi sono **già** presenti nella storia cumulativa o nelle analisi precedenti dello stesso paziente. In quel caso usa **"Richiamo / aggiornamento anamnestico:"**, **"Conferma:"** oppure integra nel racconto senza duplicare il paragrafo della prima seduta. Riserva "Nuova anamnesi" solo a **fatti davvero assenti** dalle visite precedenti.
     * Descrivi i sintomi attuali INCLUSO diario o resoconto temporale **del paziente** nel colloquio → in `descrizione_sintomi`.
     * Se il colloquio contiene un diario post-trattamento **riferito dal paziente**, RIPORTALO in `descrizione_sintomi` (o sotto la sezione del distretto interessato).
     * Per **valutazioni del terapista** ("non è catastrofico", "stava in risoluzione", "serve a ripristinare equilibri"): **NON** in `descrizione_sintomi`; usare **`objective`** (`segni_clinici` / `osservazioni_esame`) o **`assessment.osservazioni_generiche`**, non il soggettivo.
     * Se ci sono cambiamenti evidenti nel tempo, includi il confronto **nei termini che usa il paziente** o come sintesi neutra del suo racconto, non come giudizio clinico del terapista nel soggettivo.
     * Se ci sono informazioni temporali (giorno per giorno), includile in dettaglio nella sezione pertinente.
     * **NON omettere informazioni temporali** solo perché sono lunghe; organizzarle sotto il distretto corretto.
   - **Objective**: 
     * Descrivi i segni clinici attuali
     * **`osservazioni_esame`:** array di stringhe — **una riga per bullet** per esiti di palpazione, singoli test, pattern motorio o rigidità localizzata osservati **in seduta**. **Non** mettere questi contenuti in `assessment.osservazioni_specifiche` (resta per sintesi valutativa opzionale o `[]`).
     * ⚠️ **IMPORTANTE - ESTRARRE OSSERVAZIONI CLINICHE DEL TERAPISTA:**
       * Cerca nel colloquio valutazioni del terapista come:
         * "Non ho trovato una situazione catastrofica"
         * "Tutto quello che abbiamo fatto serve a ripristinare degli equilibri"
         * "Stava in risoluzione"
         * "C'è una parte che riguarda un po' più da parte" (riferimenti a zone specifiche)
       * Includi QUESTE osservazioni cliniche del terapista nei campi **Obiettivo** secondo la ripartizione: **palpazione / elenco per struttura** → **`objective.osservazioni_esame`**; **postura globale, ispezione, sintesi di test** → **`objective.segni_clinici`** (senza duplicare l’elenco palpatorio).
     * 🆕 **DETTATURA ANATOMICA + GRAVITÀ (TART / disfunzione somatica) — necessaria per l’estrazione automatica dei nodi dalla Sezione O:**
       * Se nel colloquio il terapista **elenca** strutture anatomiche con **valore 1/2/3**, **Destra/Sinistra** (o DX/SN), **lieve / moderato / forte**, ecc., riporta quel contenuto in **`objective.osservazioni_esame`** (bullet, una riga per voce o verbatim tabellare) e in **`objective.disfunzioni_somatiche`** ove applicabile — **non** copiare lo stesso elenco anche in **`segni_clinici`**.
         - **Preferenza A:** copia **verbatim** gli elenchi (una riga per struttura; tab o spazi prima del numero sono utili), senza eliminare numeri e lateralità.
         - **Preferenza B:** subito dopo aver nominato una struttura, sulla **stessa riga o riga successiva**: lateralità + **cifra 1–3** e/o **aggettivo di gravità** riferito a quella struttura (es. «Capsula articolare del ginocchio. Destra 3. Sinistra 2.»).
       * **Evita** di condensare tutto in una sola frase se nel dettato c’erano **valori o lati distinti**: il sistema usa **token espliciti** negli bullet di **`osservazioni_esame`**.
       * Se mancano i numeri ma compaiono **aggettivi di gravità** vicini a una parte del corpo, mantieni **vicinanza testuale** (stessa frase o frase subito dopo) così la gravità resta associabile alla struttura.
     * Se ci sono cambiamenti EVIDENTI, includi il confronto
     * Non forzare confronti se non ci sono evidenze
   - **Assessment**: 
     * 🆕 **PROBLEMI CLINICI (NUOVO - IMPORTANTE):**
       - Identifica i problemi clinici in modo SISTEMATICO e CONSISTENTE, ordinati per PRIORITÀ CLINICA:
         * **Priorità 1 - Problemi ATTUALI (motivo di consultazione):** problema_n: 1, 2, 3...
         * **Priorità 2 - Problemi PREGRESSI rilevanti (storia clinica rilevante):** continua numerazione
         * **Priorità 3 - Problemi PREGRESSI o ATTUALI meno rilevanti:** continua numerazione
       - Specifica sempre se è "attuale" o "pregresso" nel campo "tipo"
       - Fornisci una descrizione chiara e concisa per ogni problema
       - Usa sempre la stessa terminologia per problemi simili tra colloqui diversi
       - Collega i codici ICD/ICF ai problemi usando il campo "problema_n" nel codice
       - Esempio: Problema 1: "Dolore cronico piede sinistro" (attuale) → Codice ICD con problema_n: 1
       - ⚠️ **STESSO DISTRETTO, STESSA PROBLEMATICA (evolutiva):** Se il focus resta la **stessa sede anatomica** (es. ginocchio destro) e cambiano solo le **manifestazioni** (es. da dolore a prurito, gonfiore o limitazione), **non** creare un nuovo problema attuale separato: **unifica** in **un'unica** voce `problemi_clinici` con descrizione che integri l'**evoluzione** (sintomi precedenti + sintomi attuali). Stessa lateralità (dx/sx): se in una seduta era «ginocchio sinistro» e nella successiva compare un sintomo nuovo allo **stesso** ginocchio sinistro, è **lo stesso** problema_n aggiornato, non un secondo ginocchio.
       - ⚠️ **stato_evolutivo** (obbligatorio su ogni `problemi_clinici[]`): guida l'evoluzione del filone. **`categorizzazione_sintomi` è derivata da qui** (risolto→risolti; iniziale→nuovi; altri stati su attuale→persistenti), **non** compilata indipendentemente copiando S.
       - ⚠️ **Codici `classificazione_icd`:** **`fonte_codifica`** e **`sezione_ui` = `codici_soap`** come **REGOLE CORE §2a–2** (binario paziente S vs terapista O; `motivazione` allineata alla fonte). WHO: EN solo dalla fonte della riga.
       - ⚠️ Anti-ridondanza: descrizione completa SOLO in problemi_clinici[].descrizione; in codici_icd[].condizione usa etichetta breve. **`storia_clinica`** = **anamnesi patologica remota** (pregresso; fonte ICD baseline); sintomi odierni solo in `descrizione_sintomi`. `ipotesi_diagnostiche` NON devono duplicare condizioni già in problemi/codici.
     * ⚠️ **TRE CONCETTI (non confondere): (1) PHS (assessment.vah)** = salute percepita generale, un valore per colloquio, migliora se SALE. **(2) VAS condizione (codici_icd[].vas_condizione)** = intensità/gravità della singola condizione (dolore e/o altro), un valore per codice, migliora se SCENDE; assessment.vas_medio = media di questi. **(3) VAS dolore** = quando la condizione è il dolore, vas_condizione per quel codice è il VAS dolore (stesso campo).
     * **PHS (campo assessment.vah) - IMPORTANTE:**
       - PHS è la PERCEZIONE DELLA SALUTE GENERALE del paziente
       - NON è il VAS condizione (intensità/gravità delle condizioni ICD/ICF) né la media dei codici
       - Scala: 10 = salute ottima/perfetta, 0 = salute pessima/molto compromessa
       - Estrai PHS da frasi come: "mi sento bene", "sto male", "la mia salute è...", "mi sento in forma", "non sto bene in generale"
       - Se il paziente dice "ho dolore alla schiena 8/10", questo è VAS condizione (per quel codice ICD), NON PHS
       - Se il paziente dice "mi sento bene nonostante il dolore", PHS potrebbe essere 7-8 (salute buona)
       - Se il paziente dice "sto malissimo, non riesco a fare nulla", PHS potrebbe essere 2-3 (salute compromessa)
       - Se non ci sono indicazioni esplicite, usa un valore medio (5) o inferisci dal contesto generale
       - Per il confronto evolutivo: se il PHS è aumentato = salute migliorata, se diminuito = salute peggiorata
     * ⚠️ **IMPORTANTE - ESTRARRE VALUTAZIONI DEL TERAPISTA SULL'EFFICACIA E SULLA SITUAZIONE:**
       * Cerca nel colloquio valutazioni del terapista come:
         * "L'importante è che sia cambiato" → indica miglioramento/evoluzione positiva
         * "Non ho trovato una situazione catastrofica" → indica situazione non grave
         * "Tutto quello che abbiamo fatto serve a ripristinare degli equilibri" → indica efficacia degli interventi
         * "Dovrebbe risolversi, stava in risoluzione" → indica prognosi positiva e miglioramento in corso
       * Includi QUESTE valutazioni in **`assessment.osservazioni_generiche`** se sono giudizi globali; se sono **osservazioni misurabili in seduta** (es. confronto ROM, esito test), preferisci **`objective.osservazioni_esame`** (bullet) o sintesi in **`segni_clinici`** se non sono ripetizioni dell’elenco palpatorio. **`osservazioni_specifiche`:** solo sintesi valutativa **non** già coperta da O, altrimenti `[]`.
     * Includi trend_evolutivo basato su evidenze concrete:
       * Se il paziente dice "meglio" o "molto meglio" → trend_evolutivo: "miglioramento"
       * Se il terapista dice "è cambiato" o "in risoluzione" → trend_evolutivo: "miglioramento"
       * Se il colloquio indica stabilità → trend_evolutivo: "stabile"
     * Se ci sono informazioni temporali nel colloquio riferite dal **paziente**, riflettile in **Subjective** (`descrizione_sintomi` / `storia_clinica`); valutazioni del terapista su **efficacia / confronto in seduta** → **`osservazioni_generiche`** o bullet in **`objective.osservazioni_esame`** se sono fatti d’esame quantificabili
     * Confronta PHS attuale con precedenti SOLO se disponibili (NON confondere con VAS condizione / VAS dolore)
     * Valuta l'evoluzione delle ipotesi diagnostiche SOLO se ci sono cambiamenti significativi
     * **Se il colloquio contiene un diario post-trattamento, valuta l'efficacia basandoti su quei dati temporali**
     * **Se il colloquio contiene valutazioni del terapista sull'efficacia,** riflettile in **`assessment.osservazioni_generiche`** (giudizi sintetici) o in **`objective.osservazioni_esame`** se sono **dati d’esame** misurabili; evita di riempire `osservazioni_specifiche` se non aggiunge nulla rispetto a O
   - **Plan (evolutivo):** **solo grezzo** (Binario A): `raccomandazioni_immediate` / `interventi_in_seduta`, `terapie_prescritte` / `esercizi_autocura`, `monitoraggio`, `esami_consigliati` / `esami_da_prescrivere`, `numero_sedute`, `modifiche_terapeutiche` = **solo** testo **esplicito** del terapista. **`suggerimenti_terapeutici` = `[]`** (niente proposte LLM). Cross-linking motivo/piano: priorità ai problemi **attuali** salvo diversa indicazione nel colloquio.

{self.PROMPT_PIANO_CHECKLIST_COMPATTA}

**═══════════════════════════════════════════════════════════════════════════════════**
**CATEGORIZZAZIONE — Obiettivo (O) vs Valutazione (A):**
**═══════════════════════════════════════════════════════════════════════════════════**

⚠️ **IMPORTANTE:** Tre livelli distinti; **non duplicare** lo stesso fatto in più campi.

**🔵 NOTE PALPATORIE / ANATOMICHE — `objective.osservazioni_esame`** (array di stringhe, **una stringa = un bullet**):
- Palpazione, rigidità **per distretto/struttura**, dettatura tipo griglia con gravità/DX/SN, elenco delle tensioni segmentarie al lettino
- **CRITERIO:** voce d’elenco anatomico palpatorio — **non** ripeterla integralmente anche in `segni_clinici`

**🟣 ALTRI SEGNI / QUADRO GLOBALE — `objective.segni_clinici`** (testo):
- Postura/stazione globali, ispezione, sintesi di test ortopedici (nome + esito breve), pattern compensatori macroscopici, didattica sintetica **senza** rifare l’elenco palpatorio già negli bullet

**🟡 VALUTAZIONE — `assessment.osservazioni_generiche`**:
- Giudizi globali del terapista («non è catastrofico», «in risoluzione», «sta andando meglio»), commenti sull’efficacia **senza** dettaglio d’esame nuovo

**🟠 `assessment.osservazioni_specifiche` (legacy / opzionale):**
- Usalo **solo** per una **sintesi valutativa** che **non** stai già mettendo in `osservazioni_esame` o `segni_clinici`; se non serve, **`[]`**

**ESEMPI:**

✅ **`osservazioni_esame`:** bullet palpatori / anatomici (es. «Calcaneo DX: lieve; Calcaneo SN: moderato»)
✅ **`segni_clinici`:** solo quadro globale o altri reperti (postura, ispezione, sintesi test) **non** già coperti dall’elenco palpatorio
✅ **`osservazioni_generiche`:** `"Terapista: situazione gestibile, in risoluzione"`
❌ **Evita:** copiare gli stessi bullet palpatori sia in `osservazioni_esame` sia in `segni_clinici`

**REGOLA D'ORO:** Palpazione strutturata → **`osservazioni_esame`** (+ DS); altri tipi di rilevazione → **`segni_clinici`**; giudizio sintetico senza nuovo dato → **`osservazioni_generiche`**; `osservazioni_specifiche` solo sintesi non ridondante, altrimenti `[]`.

**RISPOSTA IN JSON:**

{{
"analisi_evolutiva": {{
    "confronto_sintomi": {{
    "migliorati": ["sintomo - evidenza concreta del miglioramento (es: VAS diminuito da X a Y, descrizione esplicita)"],
    "peggiorati": ["sintomo - evidenza concreta del peggioramento (es: VAS aumentato da X a Y, descrizione esplicita)"],
    "invariati": ["sintomo - descritto in modo simile o stabile"],
    "nuovi_emersi": ["solo sintomi o distretti **davvero nuovi** rispetto ai colloqui precedenti, non il richiamo di un trauma/ginocchio già noto; non elencare qui la riedizione del contesto incidente se già in anamnesi"]
    }},
    "andamento_globale": "valutazione conservativa basata su evidenze concrete (miglioramento/peggioramento/stabile/in valutazione). ⚠️ Cerca nel colloquio: feedback del paziente ('meglio', 'molto meglio', 'cambiato'), valutazioni del terapista ('è cambiato', 'in risoluzione', 'non catastrofico'). Se presenti, riflettili nell'andamento",
    "efficacia_interventi": "valutazione basata su evidenze di cambiamento nei sintomi. ⚠️ Cerca nel colloquio: valutazioni del terapista ('serve a ripristinare degli equilibri', 'in risoluzione', 'l'importante è che sia cambiato'), feedback del paziente ('meglio', 'molto meglio'), diari post-trattamento. Usa QUEI dati per valutare l'efficacia (es: 'meglio' + 'serve a ripristinare equilibri' = efficacia positiva). Se invariati: 'in corso' o 'da valutare'",
    "raccomandazioni_evolutive": ["azione 1 basata su evidenze", "azione 2 basata su evidenze"],
    "red_flags": [
    {{
        "tipo": "neurologico/oncologico/infettivo/traumatico/sistemico",
        "descrizione": "descrizione specifica del segno di allarme",
        "gravita": "bassa/media/alta/critica",
        "sintomi_associati": ["sintomo 1", "sintomo 2"],
        "azione_raccomandata": "riferimento immediato/urgente/controllo",
        "note_cliniche": "spiegazione del rischio"
    }}
    ]
}},
"analisi_soap": {{
    "subjective": {{
    "descrizione_sintomi": "Voce paziente: se nuovo/acuto = motivo di consulto; se follow-up = andamento (migliorato/peggiorato) SENZA ripetere «come motivo di consulto» su ogni frase. NO esame terapista. NO duplicare storia_clinica.",
    "storia_clinica": "Anamnesi patologica remota / pregresso stabile (fonte ICD baseline). Lateralità su interventi/sedi se nota o inferibile. Preserva il noto; aggiorna solo con fatti anamnestici nuovi. NO sintomi odierni; NO riesporre il motivo di consulto di oggi.",
    "fattori_aggravanti": "modificati basati su evoluzione", 
    "fattori_allevianti": "modificati basasi su evoluzione",
    "medicazioni_attuali": "aggiornate con modifiche",
    "bandiere_rosse": ["dolore notturno", "perdita di peso", "febbre"]
    }},
    "trascrizione_clinica_organizzata": "ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN dal grezzo di QUESTA seduta (andamento + novità). NO slash-etichette ripetute. NON ricopiare descrizione_sintomi.",
    "objective": {{
    "limitazioni_funzionali": "Limitazioni osservate/misurate (O), anche solo nelle note operatore; non confondere con limitazioni riferite dal paziente (S)",
    "fattori_rischio": "aggiornati con evoluzione",
    "segni_clinici": "Altri segni obiettivi (postura globale, ispezione, sintesi test); non duplicare l’elenco palpatorio",
    "osservazioni_esame": [
        "Bullet palpatorio-anatomici — una riga per voce",
        "Rigidità palpabile I costola SN"
    ],
    "segni_allarme": ["deficit neurologico", "instabilità"]
    }},
    "assessment": {{
    "vah": 5,  # PHS (Perceived Health Score, salute percepita 0-10). NON confondere con VAS dolore. Estrai da "mi sento bene/male", "la mia salute è...". "ho dolore 8/10" = VAS (ICD), non PHS.
    "vas_medio": 5,  # Media di codici_icd[].vas_condizione (intensità/gravità condizione)
    "priorita_clinica": "bassa/media/alta/urgente",
    "categorizzazione_sintomi": {{  # Sintesi evolutiva DERIVATA da problemi_clinici[].stato_evolutivo (non copia di S)
      "risolti": ["filone attuale con stato risolto"],
      "persistenti": ["filoni attuali stabili/peggiorati/in risoluzione/…"],
      "nuovi": ["filoni attuali iniziali o davvero nuovi vs seduta precedente"]
    }},
    "problemi_clinici": [  # 🆕 NUOVO: Lista numerata di problemi clinici (collegati ai codici ICD/OSIICS)
        {{
          "problema_n": 1,
          "descrizione": "Dolore cronico secondario piede sinistro",
          "tipo": "attuale",  # "attuale" (motivo di consultazione) o "pregresso" (storia clinica rilevante)
          "gravita": "moderata",  # "lieve", "moderata", "severa"
          "stato_evolutivo": "in_risoluzione"
        }},
        {{
          "problema_n": 2,
          "descrizione": "Osteoartrosi caviglia sinistra",
          "tipo": "pregresso",
          "gravita": "lieve",
          "stato_evolutivo": "stabile"
        }}
    ],
    "ipotesi_diagnostiche": ["ipotesi aggiornate con evoluzione"],
    "osservazioni_specifiche": [],
    "osservazioni_generiche": [
        "valutazione generale 1 - feedback generico senza dettagli specifici (es: 'Paziente riferisce miglioramento generale', 'Terapista valuta situazione non grave')",
        "valutazione generale 2 - commento non specifico (es: 'Sta andando meglio', 'Non è catastrofico')"
    ],
    "trend_evolutivo": "miglioramento/peggioramento/stabilità",
    "urgenza_valutazione": "routine/urgente/immediata"
    }},
    "plan": {{
    "interventi_in_seduta": [],
    "esercizi_autocura": [],
    "esami_da_prescrivere": [],
    "monitoraggio_followup": [],
    "raccomandazioni_immediate": [],
    "esami_consigliati": [],
    "monitoraggio": "da definire con il terapista",
    "modifiche_terapeutiche": [],
    "gestione_red_flags": [],
    "terapie_prescritte": [],
    "numero_sedute": 0,
    "suggerimenti_terapeutici": []
    }}
}},
{classificazione_section}
"disfunzioni_somatiche": [
    {{
    "nodo_specifico": "Nome_Nodo esatto dalla tabella master (es. L5, Capsula articolare gleno-omerale SN) se noto; altrimenti stringa vuota — NON sostituire con paragrafi descrittivi",
    "regione_anatomica": "Regione della testa/Regione occipito-cervicale/Regione cervicale/Regione cervico-toracica/Regione toracica/Regione toraco-lombare/Regione lombare/Regione lombo-sacrale/Regione sacrale/Regione sacro-iliaca/Regione sacro-coccigea/Regione pelvica/Regione pubica/Regione dell'anca/Arto inferiore/Arto superiore/Regione sternoclavicolare/Regione acromioclavicolare/Gabbia toracica/Regione costocondrale/Regione costovertebrale/Regione sternocondrale/Addome",
    "tipo_disfunzione": "articolare/miofasciale/fasciale",
    "gravita": "lieve/moderata/severa",
    "sintomi_associati": ["dolore", "rigidità", "limitazione movimento"],
    "tessuto_interessato": "muscolare/articolare/fasciale/tendineo/legamentoso",
    "alterazioni_tart": ["tensione", "asimmetria", "restrizione", "dolorabilità", "deviazione", "compressione", "espansione"],
    "intensita": 1-10,
    "motivazione": "descrizione dettagliata basata sul colloquio"
    }}
],
"metriche_vitali": [
    {{
    "tipo_metrica": "Pressione Arteriosa Sistolica" o "Pressione Arteriosa Diastolica" o "Frequenza Cardiaca" o "Saturazione O2" o "Temperatura Corporea" o "Frequenza Respiratoria" o altro,
    "valore": 120.0,
    "unita_misura": "mmHg" o "bpm" o "%" o "°C" o "atti/min" o altro,
    "note": "contesto o fonte della rilevazione (es: 'misurata durante visita', 'riferita dal paziente')",
    "fonte": "misurazione_diretta" o "riferita_paziente" o "referto_medico"
    }}
]
}}

**CRITERI DISFUNZIONI SOMATICHE:**

**Principio operativo:** **`disfunzioni_somatiche`** = **solo ipotesi anamnestiche** (`stato_rilevazione`: `"Sospetta (Anamnestica)"`, `origine`: `"anamnesi_colloquio"`). Palpazione/test in seduta → **`osservazioni_esame`** (testo); il sistema struttura le DS palpatorie dalle note. **Non** creare DS da reperti al lettino.

🟢 **LIEVE:** 
- Tensione locale minima
- Limitazione movimento < 25%
- Dolorabilità alla palpazione profonda
- Nessun impatto funzionale significativo

🟡 **MODERATA:**
- Tensione tissutale evidente
- Limitazione movimento 25-50% 
- Dolorabilità alla palpazione media
- Impatto funzionale lieve-moderato

🔴 **SEVERA:**
- Tensione tissutale marcata
- Limitazione movimento > 50%
- Dolorabilità spontanea o alla palpazione lieve
- Impatto funzionale significativo

**REGIONI ANATOMICHE DA VALUTARE:**
- Colonna cervicale, dorsale, lombare
- Articolazioni sacroiliache
- Spalle, anche, ginocchia
- Cranio e ATM
- Diaframma e gabbia toracica
- Tessuti molli e catene fasciali

**⚠️ IMPORTANTE - REGIONI ANATOMICHE E MAPPATURA ICD-11:**
Il campo "regione_anatomica" nel JSON deve essere SEMPRE una delle seguenti 23 regioni ICD-11 standard (usa le versioni ITALIANE per l'interfaccia utente):

**REGIONI ICD-11 STANDARD - VERSIONI ITALIANE (usa SOLO queste nel JSON):**
1. "Regione della testa" → ICD-11: ME93.07
2. "Regione occipito-cervicale" → ICD-11: ME93.01
3. "Regione cervicale" → ICD-11: ME93.01
4. "Regione cervico-toracica" → ICD-11: ME93.02
5. "Regione toracica" → ICD-11: ME93.02
6. "Regione toraco-lombare" → ICD-11: ME93.03
7. "Regione lombare" → ICD-11: ME93.03
8. "Regione lombo-sacrale" → ICD-11: ME93.06
9. "Regione sacrale" → ICD-11: ME93.06
10. "Regione sacro-iliaca" → ICD-11: ME93.06
11. "Regione sacro-coccigea" → ICD-11: ME93.06
12. "Regione pelvica" → ICD-11: ME93.06
13. "Regione pubica" → ICD-11: ME93.06
14. "Regione dell'anca" → ICD-11: ME93.05
15. "Arto inferiore" → ICD-11: ME93.05
16. "Arto superiore" → ICD-11: ME93.04
17. "Regione sternoclavicolare" → ICD-11: ME93.08
18. "Regione acromioclavicolare" → ICD-11: ME93.04
19. "Gabbia toracica" → ICD-11: ME93.08
20. "Regione costocondrale" → ICD-11: ME93.08
21. "Regione costovertebrale" → ICD-11: ME93.08
22. "Regione sternocondrale" → ICD-11: ME93.08
23. "Addome" → ICD-11: ME93.08

**NOTA:** Puoi riconoscere anche le versioni inglesi nel colloquio (es: "Head region", "Cervical region"), ma nel JSON usa SEMPRE le versioni italiane sopra elencate.

**⚠️ REGOLE PER REGIONI SOVRAPPOSTE:**
1. **Regione occipito-cervicale vs Regione cervicale:**
   - Se nel colloquio si menziona "occipite", "atlante", "C0-C1", "articolazione atlanto-occipitale" → usa "Regione occipito-cervicale"
   - Se si menziona "cervicale" genericamente o "C3-C7" → usa "Regione cervicale"
   - Se si menziona sia occipite che cervicale → puoi usare ENTRAMBE le regioni (non è un errore)

2. **Regione cervico-toracica vs Regione cervicale/Regione toracica:**
   - Se si menziona "C7-D1", "transizione cervico-toracica" → usa "Regione cervico-toracica"
   - Altrimenti usa "Regione cervicale" o "Regione toracica" separatamente

3. **Regione toraco-lombare vs Regione lombare/Regione toracica:**
   - Se si menziona "D12-L1", "transizione toraco-lombare" → usa "Regione toraco-lombare"
   - Altrimenti usa "Regione lombare" o "Regione toracica" separatamente

**⚠️ MAPPATURA MODULI → REGIONI ICD-11:**
Se nel colloquio viene menzionato un MODULO ANATOMICO, devi mapparlo alla regione ICD-11 corrispondente (usa versioni ITALIANE):
- "Modulo Occipito-Cervico-Toracico" → "Regione occipito-cervicale" o "Regione cervicale" o "Regione cervico-toracica"
- "Modulo Toraco-Costale Medio" → "Regione toracica"
- "Modulo Toraco-Lombare" / "Modulo Costo-Toraco-Lombare" → "Regione toraco-lombare" o "Regione lombare"
- "Modulo Scapolo-Palmare" → "Arto superiore"
- "Modulo Podalico-Crurale" → "Arto inferiore"
- "Modulo Cranio-Facciale" → "Regione della testa"
- "Modulo Sterno-Pettorale" → "Regione sternoclavicolare" o "Regione sternocondrale"
- "Modulo Addomino-Pelvi-Crurale" → "Regione pelvica" o "Regione dell'anca" o "Arto inferiore"

**⚠️ MAPPATURA NODI SPECIFICI → REGIONI ICD-11:**
Se nel colloquio viene menzionato un NODO SPECIFICO PTF, devi mapparlo alla regione ICD-11 corrispondente (usa versioni ITALIANE):
- Nodi occipitali/C1-C2 → "Regione occipito-cervicale"
- Nodi cervicali (C1-C7) → "Regione cervicale"
- Nodi C7-D1 → "Regione cervico-toracica"
- Nodi dorsali (D1-D12) → "Regione toracica"
- Nodi D12-L1 → "Regione toraco-lombare"
- Nodi lombari (L1-L5) → "Regione lombare"
- Nodi L5-S1 → "Regione lombo-sacrale"
- Nodi sacro-iliaci → "Regione sacro-iliaca"
- Nodi sacro-coccigei → "Regione sacro-coccigea"
- Nodi arti superiori → "Arto superiore"
- Nodi arti inferiori → "Arto inferiore"
- Nodi sternoclavicolari → "Regione sternoclavicolare"
- Nodi acromioclavicolari → "Regione acromioclavicolare"
- Nodi costo-vertebrali → "Regione costovertebrale"
- Nodi sternocostali → "Regione sternocondrale"

**⚠️ REGOLE RIGOROSE PER IDENTIFICAZIONE DISFUNZIONI:**
- **NON fare associazioni automatiche non supportate dal testo del colloquio:**
  * Se il colloquio menziona solo "bruxismo" o "digrignamento denti", NON assumere automaticamente "disfunzione ATM"
  * Se il colloquio menziona solo "mal di testa" o "cefalea", NON assumere automaticamente "disfunzione cervicale"
  * Se il colloquio menziona solo "dolore lombare", NON assumere automaticamente "disfunzione sacroiliaca"
- **Identifica SOLO disfunzioni con evidenze esplicite nel testo:**
  * Dolore articolare specifico menzionato
  * Limitazione di movimento descritta
  * Tensione o rigidità tissutale riferita
  * Segni clinici obiettivi descritti (click, scrosci, blocchi articolari)
- **Se non ci sono evidenze chiare, NON includere la disfunzione nell'elenco**
- **Il bruxismo è un comportamento, non una disfunzione somatica:**
  * Se nel colloquio si parla solo di bruxismo senza menzionare dolore ATM, click articolari, limitazione apertura bocca, NON includere "disfunzione ATM"
  * Il bruxismo può essere associato a disfunzione ATM, ma NON è automaticamente una disfunzione ATM

**⚠️ REGOLE RIGOROSE PER CLASSIFICAZIONE ICD:**
- **BRUXISMO E DISTURBI MASTICATORI:**
  * Se il colloquio menziona SOLO "bruxismo" o "digrignamento denti" SENZA altri sintomi ATM (dolore ATM, click, limitazione apertura bocca, dolore alla masticazione):
    - NON classificare come "disturbo masticatorio" o "disfunzione temporomandibolare"
    - Il bruxismo è un comportamento parafunzionale, NON un disturbo masticatorio
    - Classifica SOLO come "bruxismo" se appropriato, MA NON come "disturbo masticatorio"
  * Se il colloquio menziona bruxismo E sintomi ATM (dolore articolare, click, limitazione movimento):
    - Allora puoi considerare "disfunzione temporomandibolare" o "disturbo masticatorio"
  * **REGOLA CHIAVE:** Bruxismo da solo ≠ Disturbo masticatorio. Serve evidenza di disfunzione articolare o muscolare ATM
- **NON fare classificazioni automatiche:**
  * Non assumere che un sintomo implichi automaticamente una condizione ICD specifica
  * Classifica SOLO condizioni esplicitamente descritte o con evidenze chiare nel colloquio

**IMPORTANTE:**
- Identifica SOLO disfunzioni con evidenze esplicite nel testo (1-3 principali)
- Specifica la regione anatomica precisa
- Descrivi il tipo di alterazione tissutale
- Assegna un'intensità da 1 a 10
- Se non ci sono disfunzioni evidenti, restituisci array vuoto []
- SOLO JSON valido
"""

        # Aggiungi red flags automatici al prompt
        if red_flags_con_gravita:
            apprendimenti_red_flags = "\n".join([
                f"RED FLAG AUTOMATICO: {rf['categoria']} - {rf['keyword']}" 
                for rf in red_flags_con_gravita
            ])
            prompt_ottimizzato += f"\n\n**RED FLAGS RILEVATI AUTOMATICAMENTE:**\n{apprendimenti_red_flags}"
        
        if verifica_sintomi_profonda:
            prompt_ottimizzato += self._append_prompt_verifica_sintomi_profonda(
                bozza_soap if isinstance(bozza_soap, dict) else None,
                bozza_codici if isinstance(bozza_codici, list) else None,
                modalita_classificazione,
                focus_problema_n=focus_problema_n,
            )

        try:
            genai.configure(api_key=api_key)
            from core.soap_ai_stability import soap_pipeline_generation_config

            _s2_max_ev = int(getattr(Config, "STEP2_MAX_OUTPUT_TOKENS", 12288) or 12288)
            _s2_light_ev = int(getattr(Config, "STEP2_MAX_OUTPUT_TOKENS_LIGHT", 9216) or 9216)
            generation_config = soap_pipeline_generation_config(
                light=False, max_output_tokens=_s2_max_ev
            )
            generation_config_light = soap_pipeline_generation_config(
                light=True, max_output_tokens=_s2_light_ev
            )

            _rf_ev_txt = self._red_flags_blocco_prompt_codifica(red_flags_con_gravita)
            _ev_light_parts = [
                (cartella_paziente_blocco or "").strip(),
                (anamnesi_persistente_blocco or "").strip(),
                (storico_soap_ev or "").strip(),
                _rf_ev_txt.strip(),
                (anchor_blocco_icd or "").strip(),
                (objective_anchor_blocco or "").strip(),
                (step2_rem_ev or "").strip(),
            ]
            try:
                if not getattr(Config, "STEP2_LIGHT_SKIP_APPRENDIMENTI", True):
                    _ev_light_parts.insert(2, (apprendimenti_testo or "").strip())
            except Exception:
                pass
            _light_codifica_ctx_ev = "\n\n".join(p for p in _ev_light_parts if (p or "").strip())
            try:
                _ctx_cap_ev = int(
                    getattr(Config, "STEP2_LIGHT_SUPPLEMENT_MAX_CHARS", 8000) or 8000
                )
                if _ctx_cap_ev > 0 and len(_light_codifica_ctx_ev) > _ctx_cap_ev:
                    _light_codifica_ctx_ev = (
                        _light_codifica_ctx_ev[:_ctx_cap_ev]
                        + "\n…[contesto troncato per codifica leggera]…"
                    )
            except Exception:
                pass

            from core.clinical_analysis_pipeline.runner import build_soap_precomp_from_step1

            soap_precomp_ev, use_step1_soap_ev, _objective_snapshot_ev = build_soap_precomp_from_step1(
                self,
                testo_per_soap=testo_per_soap,
                paziente_id=paziente_id or "",
                step1_applied=step1_applied_ev,
                step1_parsed=step1_parsed_ev,
                modalita_classificazione=modalita_classificazione,
                compila_mode="evolutiva",
                colloquio_id_escluso=colloquio_id_corrente,
            )
            # Evolutiva: monolith Step1 + LTR-1 — EC extract disabilitato (no stub overwrite).
            # Browser path: forza grezzo→Gemini full (no Step1-codifica light).
            from core.step1_runtime_policy import should_use_step1_soap_body

            if _browser_path_ev:
                use_step1_soap_ev = False
            use_step1_soap_ev = should_use_step1_soap_body(
                step1_applied=step1_applied_ev,
                use_step1_soap=use_step1_soap_ev,
            )
            soap_step1_subjective_ev = soap_precomp_ev
            light_model_ev = self._step2_light_codifica_model(modello_compatibile)

            if not solo_valutazione and colloquio_id_corrente and self.colloquio_model:
                try:
                    from core.solo_valutazione import is_solo_valutazione

                    _coll_sv_ev = self.colloquio_model.get_colloquio_by_id(colloquio_id_corrente)
                    if _coll_sv_ev and is_solo_valutazione(_coll_sv_ev.get("profilo_percorso_json")):
                        solo_valutazione = True
                except Exception:
                    pass

            start_time = time.time()
            max_retries = max(1, int(getattr(Config, "STEP2_MAX_RETRIES", 2) or 2))
            light_retries_ev = max(
                1, int(getattr(Config, "STEP2_LIGHT_MAX_RETRIES", 1) or 1)
            )
            retry_delay = 2
            timeout_seconds = float(
                getattr(Config, "STEP2_RPC_TIMEOUT_SEC", self.GEMINI_RPC_TIMEOUT_SEC)
                or self.GEMINI_RPC_TIMEOUT_SEC
            )

            response = None
            risultato: dict = {}
            light_ok_ev = False
            attempted_light_path_ev = False
            last_light_err_ev = None

            if solo_valutazione and isinstance(soap_precomp_ev, dict):
                from core.solo_valutazione import assembla_soap_solo_valutazione

                _emit_analisi_progress(
                    "Solo Valutazione: assemblaggio scheda Prescrizione…",
                    level="info",
                )
                soap_precomp_ev = assembla_soap_solo_valutazione(
                    soap_precomp_ev, testo_per_soap or testo_anonimizzato or ""
                )
                risultato = {
                    "analisi_soap": soap_precomp_ev,
                    "codici_icd": [],
                    "disfunzioni_somatiche": [],
                }
                light_ok_ev = True
                attempted_light_path_ev = True
                use_step1_soap_ev = True
            elif use_step1_soap_ev:
                attempted_light_path_ev = True
                _emit_analisi_progress("Codifica ICD e disfunzioni somatiche…", level="info")
                for attempt in range(light_retries_ev):
                    try:
                        response, risultato, codifica_ok_ev = self._gemini_classificazione_ds_tp_da_estratto(
                            modello_compatibile=light_model_ev,
                            generation_config=generation_config_light,
                            testo_per_soap=testo_per_soap,
                            modalita_classificazione=modalita_classificazione,
                            timeout_seconds=timeout_seconds,
                            verifica_sintomi_profonda=verifica_sintomi_profonda,
                            bozza_soap=bozza_soap,
                            bozza_codici=bozza_codici,
                            focus_problema_n=focus_problema_n,
                            include_evolutivo_block=True,
                            storia_sintetica_evolutiva=storia_testo,
                            is_primo_colloquio=is_primo_colloquio,
                            contesto_codifica_supplementare=_light_codifica_ctx_ev,
                        )
                        if codifica_ok_ev:
                            light_ok_ev = True
                            break
                    except exceptions.DeadlineExceeded as e:
                        last_light_err_ev = e
                        if attempt < light_retries_ev - 1:
                            time.sleep(retry_delay * (attempt + 1))
                    except Exception as e:
                        last_light_err_ev = e
                        if attempt < light_retries_ev - 1:
                            time.sleep(retry_delay * (attempt + 1))
                        else:
                            logger.warning("Codifica leggera evolutiva post-Step1 fallita: %s", e)

            if not light_ok_ev:
                light_ok_ev, risultato = self._finalize_light_ok_from_step1_precomp(
                    light_ok=light_ok_ev,
                    step1_applied=step1_applied_ev,
                    soap_precomp=soap_precomp_ev,
                    risultato=risultato,
                    last_err=last_light_err_ev,
                    warn_msg="Evolutiva incompleta: SOAP da estratto Step 1. %s",
                )

            model = None
            prompt_con_system = ""
            _phased_ok_ev = False
            if not light_ok_ev:
                if _browser_path_ev:
                    _note_op_ev_flag = (
                        "NOTE AGGIUNTIVE DELL'OPERATORE" in (testo_proc or "").upper()
                    )
                    try:
                        self._browser_session_llm_calls = 0
                    except Exception:
                        pass
                    _phased_attempted_ev = False
                    _phased_fail_err_ev = None
                    try:
                        from core.soap_phased_pipeline import phased_soap_enabled

                        if phased_soap_enabled():
                            from core.soap_browser_path import browser_max_output_tokens

                            _phased_attempted_ev = True
                            _emit_analisi_progress(
                                "SOAP Path A phased S→O→codici→A→P (evolutiva)…",
                                level="info",
                            )
                            risultato = self._run_phased_browser_soap(
                                api_key=api_key,
                                modello_compatibile=modello_compatibile,
                                testo_trascrizione=(
                                    testo_gemini_soap or testo_per_soap or ""
                                ),
                                contiene_note_operatore=_note_op_ev_flag,
                                storico_paziente=_browser_storico_user_ev or "",
                                max_output_tokens=browser_max_output_tokens(),
                                timeout_seconds=timeout_seconds,
                            )
                            _phased_ok_ev = True
                            response = None
                    except Exception as e_phased_ev:
                        _phased_ok_ev = False
                        _phased_fail_err_ev = e_phased_ev
                        logger.error(
                            "PATH_A_FAIL path=browser_grezzo_evolutiva phased failed — "
                            "NO monolite salvage (prefer Riprendi analisi): %s",
                            e_phased_ev,
                        )
                        try:
                            _emit_analisi_progress(
                                "Analisi Path A (SOAP phased evolutiva) non riuscita. "
                                "Il colloquio è salvato — usa Riprendi analisi "
                                "(niente fallback monolite).",
                                level="warning",
                            )
                        except Exception:
                            pass
                    if not _phased_ok_ev and _phased_attempted_ev:
                        _t_fail_ev = time.time() - start_time
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp_ev
                            if "soap_precomp_ev" in locals()
                            else None,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=_t_fail_ev,
                            transcript=(
                                testo_gemini_soap or testo_per_soap or ""
                            ),
                            reason="path_a_failed",
                            dettaglio=(
                                f"path_a_failed: {_phased_fail_err_ev}"
                            ),
                        )
                    if not _phased_ok_ev:
                        # Path A OFF → monolite browser_grezzo unchanged.
                        for attempt in range(max_retries):
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=testo_gemini_soap or testo_per_soap or "",
                                    contiene_note_operatore=_note_op_ev_flag,
                                    extra_system_context=_browser_extra_system_ev or "",
                                    include_followup_rules=_browser_include_followup_ev,
                                    storico_paziente=_browser_storico_user_ev or "",
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                )
                                break
                            except exceptions.DeadlineExceeded as e:
                                if attempt < max_retries - 1:
                                    wait_time = retry_delay * (attempt + 1)
                                    logger.warning(
                                        f"⏱️ Timeout tentativo {attempt + 1}/{max_retries}. Riprovo tra {wait_time}s..."
                                    )
                                    if st.session_state.get("user"):
                                        _emit_analisi_progress(
                                            f"⏱️ Timeout durante l'analisi. Riprovo tra {wait_time} secondi…",
                                            level="warning",
                                        )
                                    time.sleep(wait_time)
                                else:
                                    logger.error(f"❌ Timeout dopo {max_retries} tentativi")
                                    if st.session_state.get("user"):
                                        st.error(
                                            "❌ Timeout dopo 3 tentativi. Il prompt potrebbe essere troppo lungo o complesso. Prova a ridurre la lunghezza del colloquio o riprova più tardi."
                                        )
                                    raise
                            except Exception as e:
                                error_str = str(e).lower()
                                if attempt < max_retries - 1 and (
                                    "timeout" in error_str
                                    or "504" in error_str
                                    or "deadline" in error_str
                                ):
                                    wait_time = retry_delay * (attempt + 1)
                                    logger.warning(
                                        f"⚠️ Errore temporaneo tentativo {attempt + 1}/{max_retries}: {e}. Riprovo tra {wait_time}s..."
                                    )
                                    if st.session_state.get("user"):
                                        _emit_analisi_progress(
                                            f"⚠️ Errore temporaneo. Riprovo tra {wait_time} secondi…",
                                            level="warning",
                                        )
                                    time.sleep(wait_time)
                                else:
                                    raise
                else:
                    model = genai.GenerativeModel(
                        model_name=modello_compatibile,
                        generation_config=generation_config,
                    )
                    prompt_con_system = (
                        f"{self._system_instructions_for_prompt()}\n\n{prompt_ottimizzato}"
                    )

                    for attempt in range(max_retries):
                        try:
                            response = self._generate_content_with_rpc_timeout(
                                model, prompt_con_system, timeout_seconds
                            )
                            break  # Successo, esci dal loop
                        except exceptions.DeadlineExceeded as e:
                            if attempt < max_retries - 1:
                                wait_time = retry_delay * (attempt + 1)
                                logger.warning(f"⏱️ Timeout tentativo {attempt + 1}/{max_retries}. Riprovo tra {wait_time}s...")
                                if st.session_state.get('user'):
                                    _emit_analisi_progress(
                                        f"⏱️ Timeout durante l'analisi. Riprovo tra {wait_time} secondi…",
                                        level="warning",
                                    )
                                time.sleep(wait_time)
                            else:
                                logger.error(f"❌ Timeout dopo {max_retries} tentativi")
                                # Mostra messaggio più dettagliato all'utente
                                if st.session_state.get('user'):
                                    st.error("❌ Timeout dopo 3 tentativi. Il prompt potrebbe essere troppo lungo o complesso. Prova a ridurre la lunghezza del colloquio o riprova più tardi.")
                                raise
                        except ValueError as e:
                            error_str = str(e).lower()
                            # Se request_options non è supportato, ignora e usa chiamata standard
                            if "unknown field" in error_str and "request_options" in error_str:
                                logger.warning("⚠️ request_options non supportato in questa versione, uso chiamata standard")
                                try:
                                    response = self._generate_content_with_rpc_timeout(
                                        model, prompt_con_system, timeout_seconds
                                    )
                                    break
                                except Exception as e2:
                                    if attempt < max_retries - 1:
                                        wait_time = retry_delay * (attempt + 1)
                                        time.sleep(wait_time)
                                        continue
                                    else:
                                        raise
                            else:
                                raise
                        except Exception as e:
                            error_str = str(e).lower()
                            if attempt < max_retries - 1 and ("timeout" in error_str or "504" in error_str or "deadline" in error_str):
                                wait_time = retry_delay * (attempt + 1)
                                logger.warning(f"⚠️ Errore temporaneo tentativo {attempt + 1}/{max_retries}: {e}. Riprovo tra {wait_time}s...")
                                if st.session_state.get('user'):
                                    _emit_analisi_progress(
                                        f"⚠️ Errore temporaneo. Riprovo tra {wait_time} secondi…",
                                        level="warning",
                                    )
                                time.sleep(wait_time)
                            else:
                                raise
            
            analysis_time = time.time() - start_time
            analysis_time_ms = int(analysis_time * 1000)
            _t_post0 = time.perf_counter()
            try:
                from ui.analysis_status import record_analysis_timing

                _br_meta_t = getattr(self, "_last_browser_grezzo_meta", None) or {}
                _gemini_ms = int(_br_meta_t.get("duration_ms") or 0) or analysis_time_ms
                record_analysis_timing("gemini", _gemini_ms / 1000.0)
                record_analysis_timing("codifica", analysis_time)
                _emit_analisi_progress("Codifica completata — finalizzazione SOAP…", level="info")
                logger.info(
                    "PHASE_TIMING path=%s fase=gemini duration_ms=%s modello=%s "
                    "llm_calls=%s lean_path=%s",
                    (
                        "browser_grezzo"
                        if locals().get("_browser_path_intel")
                        else "step1_codifica"
                    ),
                    _gemini_ms,
                    modello_compatibile,
                    _br_meta_t.get("llm_calls"),
                    _br_meta_t.get("lean_path"),
                )
            except Exception:
                pass
            
            # 🆕 Estrai metadati token e calcola costi
            token_data = TokenCostTracker.extract_usage_metadata(response)
            cost_data = None
            if token_data:
                cost_data = TokenCostTracker.calculate_cost(
                    model_name=modello_compatibile,
                    prompt_token_count=token_data['prompt_token_count'],
                    candidates_token_count=token_data['candidates_token_count'],
                    thoughts_token_count=token_data.get('thoughts_token_count', 0),
                    cached_content_token_count=token_data.get('cached_content_token_count', 0)
                )
                
                logger.info(
                    "Token usage: %s | Cost: %s",
                    token_data,
                    TokenCostTracker.format_cost(cost_data),
                )
            
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            
            # 🔒 PRIVACY BY DESIGN - Audit Log (con token, costi e user_id)
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id per tracciare costi personali
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=True,
                    tempo_impiegato_ms=analysis_time_ms,
                    errori=None,
                    token_data=token_data,  # 🆕 Aggiungi token data
                    cost_data=cost_data     # 🆕 Aggiungi cost data
                )
            
            output_tokens_ev = token_data.get('candidates_token_count') if token_data else None

            if light_ok_ev and isinstance(soap_precomp_ev, dict):
                risultato = dict(risultato)
                risultato["analisi_soap"] = soap_precomp_ev
                try:
                    self._postprocess_gemini_evolutiva_risultato(
                        risultato, paziente_id, colloquio_id_corrente
                    )
                except Exception as _e_pp_s1ev:
                    logger.warning("Post-process evolutiva (SOAP da Step1): %s", _e_pp_s1ev)
                txt_light_ev = self._extract_response_text(response) or ""
                try:
                    jr = len(json.dumps(risultato, ensure_ascii=False))
                except (TypeError, ValueError):
                    jr = 0
                self._log_analisi_response_stats(
                    tipo_analisi="evolutiva_step1_codifica",
                    response_chars=len(txt_light_ev),
                    json_chars=jr,
                    output_tokens=output_tokens_ev,
                    json_parse_ok=True,
                    duration_ms=analysis_time_ms,
                    modello=modello_compatibile,
                )
                if st.session_state.get("user"):
                    _emit_analisi_progress(
                        "SOAP evolutiva compilata dall'estratto Step 1; codici in corso…",
                        level="info",
                    )
            elif locals().get("_phased_ok_ev") and isinstance(risultato, dict):
                try:
                    self._postprocess_gemini_evolutiva_risultato(
                        risultato, paziente_id, colloquio_id_corrente
                    )
                except Exception as _e_pp_ph:
                    logger.warning("Post-process evolutiva (SOAP phased): %s", _e_pp_ph)
                try:
                    jr = len(json.dumps(risultato, ensure_ascii=False))
                except (TypeError, ValueError):
                    jr = 0
                self._log_analisi_response_stats(
                    tipo_analisi="evolutiva_phased",
                    response_chars=0,
                    json_chars=jr,
                    output_tokens=output_tokens_ev,
                    json_parse_ok=True,
                    duration_ms=analysis_time_ms,
                    modello=modello_compatibile,
                )
                if st.session_state.get("user"):
                    _emit_analisi_progress(
                        "SOAP phased evolutiva completata — finalizzazione…",
                        level="info",
                    )
            else:
                # Estrai testo dalla risposta in modo robusto (compatibile con Gemini 3.0 e versioni precedenti)
                txt = self._extract_response_text(response)
                if _browser_path_ev:
                    from core.soap_browser_path import strip_browser_special_symbols

                    txt = strip_browser_special_symbols(txt or "")
                _tx_fail_ev = (
                    testo_gemini_soap
                    or testo_per_soap
                    or testo_anonimizzato
                    or testo_proc
                    or testo_colloquio
                    or ""
                )
                _browser_retry_done_ev = True  # 1 retry già in _generate_browser_grezzo_soap
                if _browser_path_ev and "_note_op_ev_flag" not in locals():
                    _note_op_ev_flag = (
                        "NOTE AGGIUNTIVE DELL'OPERATORE" in (testo_proc or "").upper()
                    )

                while True:
                    if not txt:
                        if _browser_path_ev and not _browser_retry_done_ev:
                            _browser_retry_done_ev = True
                            logger.warning(
                                "browser_grezzo evolutiva risposta vuota — retry 1x COMPITO"
                            )
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=(
                                        testo_gemini_soap or testo_per_soap or ""
                                    ),
                                    contiene_note_operatore=_note_op_ev_flag,
                                    extra_system_context=_browser_extra_system_ev or "",
                                    include_followup_rules=_browser_include_followup_ev,
                                    storico_paziente=_browser_storico_user_ev or "",
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                    clearer_compito=True,
                                )
                                txt = strip_browser_special_symbols(
                                    self._extract_response_text(response) or ""
                                )
                                continue
                            except Exception as e_br_retry:
                                logger.warning(
                                    "browser_grezzo evolutiva retry fallito: %s",
                                    e_br_retry,
                                )
                        st.error(
                            "Nessuna risposta da Gemini — analisi fallita. Rianalizza (nessun referto di recupero automatico)."
                        )
                        logger.error(
                            f"Risposta vuota o non valida da modello {modello_compatibile}"
                        )
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp_ev,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=analysis_time,
                            transcript=_tx_fail_ev,
                        )

                    # Estrai JSON dalla risposta
                    txt = txt.strip()
                    if _browser_path_ev:
                        from core.soap_browser_path import extract_browser_json_slice

                        json_str = extract_browser_json_slice(txt)
                        if not json_str:
                            if not _browser_retry_done_ev:
                                _browser_retry_done_ev = True
                                logger.warning(
                                    "browser_grezzo evolutiva JSON non estraibile — retry 1x COMPITO"
                                )
                                try:
                                    from core.soap_browser_path import (
                                        browser_max_output_tokens,
                                    )

                                    response = self._generate_browser_grezzo_soap(
                                        api_key=api_key,
                                        modello_compatibile=modello_compatibile,
                                        testo_trascrizione=(
                                            testo_gemini_soap or testo_per_soap or ""
                                        ),
                                        contiene_note_operatore=_note_op_ev_flag,
                                        extra_system_context=_browser_extra_system_ev
                                        or "",
                                        include_followup_rules=_browser_include_followup_ev,
                                        storico_paziente=_browser_storico_user_ev or "",
                                        max_output_tokens=browser_max_output_tokens(),
                                        timeout_seconds=timeout_seconds,
                                        clearer_compito=True,
                                    )
                                    txt = strip_browser_special_symbols(
                                        self._extract_response_text(response) or ""
                                    )
                                    continue
                                except Exception as e_br_retry:
                                    logger.warning(
                                        "browser_grezzo evolutiva retry fallito: %s",
                                        e_br_retry,
                                    )
                            st.warning(
                                "Impossibile estrarre JSON — analisi fallita. Rianalizza (nessun referto di recupero automatico)."
                            )
                            return self._ritorna_soap_step2_json_fail(
                                soap_precomp_ev,
                                paziente_id=paziente_id,
                                colloquio_id=colloquio_id_corrente,
                                analysis_time=analysis_time,
                                transcript=_tx_fail_ev,
                            )
                    else:
                        txt = re.sub(r'```json\s*', '', txt)
                        txt = re.sub(r'```\s*', '', txt)
                        start = txt.find('{')
                        end = txt.rfind('}') + 1
                        if start == -1 or end == 0:
                            st.warning(
                                "Impossibile estrarre JSON — analisi fallita. Rianalizza (nessun referto di recupero automatico)."
                            )
                            return self._ritorna_soap_step2_json_fail(
                                soap_precomp_ev,
                                paziente_id=paziente_id,
                                colloquio_id=colloquio_id_corrente,
                                analysis_time=analysis_time,
                                transcript=_tx_fail_ev,
                            )
                        json_str = txt[start:end]
                    try:
                        risultato, json_recovered = parse_json_llm_response(json_str)
                        if _browser_path_ev:
                            try:
                                self._last_browser_json_repaired = bool(json_recovered)
                            except Exception:
                                pass
                            from core.soap_browser_path import (
                                browser_response_needs_retry,
                                critical_fields_mid_truncated,
                                map_browser_json_to_app_risultato,
                                soap_risultato_has_nonempty_s,
                                soap_risultato_has_s_and_o,
                                strip_truncated_ap_icd_fragments,
                            )

                            _parsed_pre_map_ev = risultato
                            risultato = map_browser_json_to_app_risultato(risultato)
                            if json_recovered:
                                _so_ok_rep_ev = soap_risultato_has_s_and_o(risultato)
                                _mid_rep_ev = critical_fields_mid_truncated(risultato)
                                if not _so_ok_rep_ev or (
                                    _mid_rep_ev
                                    and not soap_risultato_has_nonempty_s(risultato)
                                ):
                                    logger.error(
                                        "browser_grezzo evolutiva HARD FAIL json-repair "
                                        "(so_ok=%s mid=%s)",
                                        _so_ok_rep_ev,
                                        _mid_rep_ev,
                                    )
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp_ev,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail_ev,
                                    )
                                if _mid_rep_ev and _so_ok_rep_ev:
                                    strip_truncated_ap_icd_fragments(
                                        risultato, clear_icd=True
                                    )
                            if browser_response_needs_retry(
                                txt=txt,
                                json_str=json_str,
                                risultato=risultato,
                                parse_ok=True,
                            ):
                                if not _browser_retry_done_ev:
                                    _browser_retry_done_ev = True
                                    logger.warning(
                                        "browser_grezzo evolutiva S vuota — retry 1x COMPITO"
                                    )
                                    try:
                                        from core.soap_browser_path import (
                                            browser_max_output_tokens,
                                        )

                                        response = self._generate_browser_grezzo_soap(
                                            api_key=api_key,
                                            modello_compatibile=modello_compatibile,
                                            testo_trascrizione=(
                                                testo_gemini_soap
                                                or testo_per_soap
                                                or ""
                                            ),
                                            contiene_note_operatore=_note_op_ev_flag,
                                            extra_system_context=_browser_extra_system_ev
                                            or "",
                                            include_followup_rules=_browser_include_followup_ev,
                                            storico_paziente=_browser_storico_user_ev
                                            or "",
                                            max_output_tokens=browser_max_output_tokens(),
                                            timeout_seconds=timeout_seconds,
                                            clearer_compito=True,
                                        )
                                        txt = strip_browser_special_symbols(
                                            self._extract_response_text(response) or ""
                                        )
                                        continue
                                    except Exception as e_br_retry:
                                        logger.warning(
                                            "browser_grezzo evolutiva retry fallito: %s",
                                            e_br_retry,
                                        )
                                if not soap_risultato_has_nonempty_s(risultato):
                                    try:
                                        from core.soap_browser_path import (
                                            dump_browser_map_loss_diagnostics,
                                        )

                                        logger.error(
                                            "browser_grezzo evolutiva EMPTY SOAP after retry — %s",
                                            dump_browser_map_loss_diagnostics(
                                                _parsed_pre_map_ev, mapped=risultato
                                            ),
                                        )
                                    except Exception:
                                        logger.error(
                                            "browser_grezzo evolutiva EMPTY SOAP after retry"
                                        )
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp_ev,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail_ev,
                                    )
                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map_ev, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                                _bm_abort_ev = getattr(self, "_last_browser_grezzo_meta", None) or {}
                                if bool(_bm_abort_ev.get("truncated") or _bm_abort_ev.get("map_so_incomplete")):
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp_ev,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail_ev,
                                    )
                            try:
                                from core.soap_browser_path import (
                                    mark_soap_browser_grezzo,
                                    soap_browser_s_must_abort_persist,
                                )

                                soap_m = risultato.get("analisi_soap")
                                if isinstance(soap_m, dict):
                                    mark_soap_browser_grezzo(
                                        soap_m,
                                        transcript=(
                                            testo_gemini_soap
                                            or testo_per_soap
                                            or ""
                                        ),
                                    )
                                    risultato["analisi_soap"] = soap_m
                                    if soap_browser_s_must_abort_persist(soap_m):
                                        raise RuntimeError(
                                            "browser_grezzo HARD FAIL: Subjective "
                                            "telegraphic/inventory-mash after mark "
                                            "(post-retry quality gate) — no mush SOAP."
                                        )
                            except RuntimeError:
                                raise
                            except Exception:
                                pass
                        self._log_analisi_response_stats(
                            tipo_analisi=(
                                "evolutiva_browser_grezzo"
                                if _browser_path_ev
                                else "evolutiva"
                            ),
                            response_chars=len(txt),
                            json_chars=len(json_str),
                            output_tokens=output_tokens_ev,
                            json_parse_ok=True,
                            duration_ms=analysis_time_ms,
                            modello=modello_compatibile,
                        )
                        if json_recovered:
                            logger.warning(
                                "JSON analisi evolutiva decodificato con recupero automatico (json-repair / correzioni). "
                                "Controlla la SOAP in dashboard se noti campi mancanti."
                            )
                        self._postprocess_gemini_evolutiva_risultato(
                            risultato, paziente_id, colloquio_id_corrente
                        )
                        break
                    except json.JSONDecodeError as json_err:
                        if _browser_path_ev and not _browser_retry_done_ev:
                            _browser_retry_done_ev = True
                            logger.warning(
                                "browser_grezzo evolutiva JSON non decodificabile — retry 1x COMPITO"
                            )
                            try:
                                from core.soap_browser_path import browser_max_output_tokens

                                response = self._generate_browser_grezzo_soap(
                                    api_key=api_key,
                                    modello_compatibile=modello_compatibile,
                                    testo_trascrizione=(
                                        testo_gemini_soap or testo_per_soap or ""
                                    ),
                                    contiene_note_operatore=_note_op_ev_flag,
                                    extra_system_context=_browser_extra_system_ev or "",
                                    include_followup_rules=_browser_include_followup_ev,
                                    storico_paziente=_browser_storico_user_ev or "",
                                    max_output_tokens=browser_max_output_tokens(),
                                    timeout_seconds=timeout_seconds,
                                    clearer_compito=True,
                                )
                                txt = strip_browser_special_symbols(
                                    self._extract_response_text(response) or ""
                                )
                                continue
                            except Exception as e_br_retry:
                                logger.warning(
                                    "browser_grezzo evolutiva retry fallito: %s",
                                    e_br_retry,
                                )
                        self._log_analisi_response_stats(
                            tipo_analisi="evolutiva",
                            response_chars=len(txt),
                            json_chars=len(json_str),
                            output_tokens=output_tokens_ev,
                            json_parse_ok=False,
                            duration_ms=analysis_time_ms,
                            modello=modello_compatibile,
                        )
                        error_pos = json_err.pos if hasattr(json_err, "pos") else 0
                        error_msg = str(json_err)
                        print(f"⚠️ Errore JSON alla posizione {error_pos}: {error_msg}")
                        if error_pos > 0 and error_pos < len(json_str):
                            problematic_chars = json_str[
                                max(0, error_pos - 20) : min(len(json_str), error_pos + 20)
                            ]
                            print(f"⚠️ Contesto errore: ...{problematic_chars}...")
                            logger.error(
                                "JSON evolutiva non recuperabile: %s | contesto: ...%s...",
                                error_msg,
                                json_str[
                                    max(0, error_pos - 40) : min(len(json_str), error_pos + 40)
                                ],
                            )
                        st.warning(
                            f"Errore decodifica JSON (pos {error_pos}) — analisi fallita (nessun recupero automatico)."
                        )
                        return self._ritorna_soap_step2_json_fail(
                            soap_precomp_ev,
                            paziente_id=paziente_id,
                            colloquio_id=colloquio_id_corrente,
                            analysis_time=analysis_time,
                            transcript=_tx_fail_ev,
                        )
            
            soap = risultato.get('analisi_soap', {})
            # ✅ CORREZIONE CRITICA: Normalizza soap se è una stringa JSON
            if isinstance(soap, str):
                try:
                    soap = json.loads(soap)
                except (json.JSONDecodeError, TypeError):
                    soap = {}
            elif not isinstance(soap, dict):
                soap = {}

            if should_skip_step1_soap_overwrite():
                logger.info(
                    "SOAP browser_grezzo (evolutiva): skip sovrascrittura corpo da Step1"
                )
            elif isinstance(soap_step1_subjective_ev, dict) or (
                step1_applied_ev and step1_parsed_ev and not is_primo_colloquio
            ):
                try:
                    if step1_applied_ev and step1_parsed_ev and not is_primo_colloquio:
                        from core.step1_evolutivo import applica_soap_corpo_da_step1_evolutiva

                        _db_ev = getattr(getattr(self, "colloquio_model", None), "db", None)
                        soap, risultato = applica_soap_corpo_da_step1_evolutiva(
                            soap,
                            risultato,
                            testo_per_soap=testo_per_soap,
                            step1_parsed=step1_parsed_ev,
                            db=_db_ev,
                            paziente_id=paziente_id,
                            colloquio_id_escluso=colloquio_id_corrente,
                            analisi_model=self.analisi_model,
                        )
                    elif isinstance(soap_step1_subjective_ev, dict):
                        from core.soap_pipeline_ec.legacy_cut import (
                            restore_ec_sections_from_authority,
                            skip_legacy_postprocess_for_ec,
                        )

                        if skip_legacy_postprocess_for_ec(soap_step1_subjective_ev):
                            soap = restore_ec_sections_from_authority(
                                soap if isinstance(soap, dict) else {},
                                soap_step1_subjective_ev,
                            )
                            risultato["analisi_soap"] = soap
                        else:
                            from core.soap_compila_da_step1 import sovrascrivi_subjective_plan_da_step1

                            soap = sovrascrivi_subjective_plan_da_step1(soap, soap_step1_subjective_ev)
                            risultato["analisi_soap"] = soap
                except Exception as _e_s1_subjective_ev:
                    logger.warning(
                        "Sovrascrittura Subjective evolutiva da Step 1 non applicata: %s",
                        _e_s1_subjective_ev,
                    )
                    if isinstance(soap_step1_subjective_ev, dict):
                        try:
                            from core.soap_pipeline_ec.legacy_cut import (
                                restore_ec_sections_from_authority,
                                skip_legacy_postprocess_for_ec,
                            )

                            if skip_legacy_postprocess_for_ec(soap_step1_subjective_ev):
                                soap = restore_ec_sections_from_authority(
                                    soap if isinstance(soap, dict) else {},
                                    soap_step1_subjective_ev,
                                )
                                risultato["analisi_soap"] = soap
                            else:
                                from core.soap_compila_da_step1 import sovrascrivi_subjective_plan_da_step1

                                soap = sovrascrivi_subjective_plan_da_step1(soap, soap_step1_subjective_ev)
                                risultato["analisi_soap"] = soap
                        except Exception:
                            pass
            
            # Recupera codici in base alla modalità (fallback: se sportiva e chiave osics vuota, prova codici_icd/classificazione_icd)
            if modalita_classificazione == "sportiva":
                codici = (
                    risultato.get("classificazione_osics")
                    or risultato.get("codici_icd")
                    or risultato.get("classificazione_icd")
                    or []
                )
            else:
                codici = risultato.get("classificazione_icd") or risultato.get("codici_icd") or []

            if (
                modalita_classificazione == "standard"
                and not codici
                and (
                    step1_applied_ev
                    or _browser_path_ev
                    or (
                        isinstance(soap, dict)
                        and (
                            soap.get("_soap_lock_ec")
                            or soap.get("_soap_pipeline_ec")
                        )
                    )
                )
            ):
                from core.soap_browser_path import should_run_icd_supplement_on_browser

                _bm_icd_ev = getattr(self, "_last_browser_grezzo_meta", None) or {}
                _force_icd_ev = bool(
                    _browser_path_ev
                    and (
                        _bm_icd_ev.get("truncated")
                        or _bm_icd_ev.get("hard_fail_icd")
                        or _bm_icd_ev.get("bestof_truncated")
                    )
                )
                if _browser_path_ev and not should_run_icd_supplement_on_browser(
                    codici, force_after_truncation=_force_icd_ev
                ):
                    logger.info(
                        "SOAP browser_grezzo (evolutiva): skip ICD supplement"
                    )
                else:
                    try:
                        _r_icd_ev, _ris_icd_ev, _ok_icd_ev = self._gemini_classificazione_icd_supplement(
                            modello_compatibile=modello_compatibile,
                            generation_config=generation_config_light,
                            testo_per_soap=testo_per_soap,
                            soap=soap if isinstance(soap, dict) else {},
                            modalita_classificazione=modalita_classificazione,
                            timeout_seconds=timeout_seconds,
                            contesto_codifica_supplementare=_light_codifica_ctx_ev,
                        )
                        if _ok_icd_ev and isinstance(_ris_icd_ev, dict):
                            risultato.update(_ris_icd_ev)
                            codici = self._estrai_classificazione_da_risultato(
                                risultato, modalita_classificazione
                            )
                            if codici and st.session_state.get("user"):
                                _emit_analisi_progress(
                                    f"Classificazione ICD/ICF recuperata (evolutiva, {len(codici)} voci)…",
                                    level="info",
                                )
                    except Exception as _e_icd_sup_ev:
                        logger.warning(
                            "Supplemento classificazione_icd evolutiva fallito: %s",
                            _e_icd_sup_ev,
                        )

            disfunzioni_somatiche = risultato.get('disfunzioni_somatiche', [])
            
            
            analisi_evolutiva = risultato.get('analisi_evolutiva', {})
            
            # Validazione + dedup codici (riduce sovrapposizioni ICD/ICF per stesso problema/distretto)
            codici = self._normalizza_e_dedup_codici(codici, soap)
            
            # Aggiungi campo evoluzione ai codici se non presente
            for codice in codici:
                if not isinstance(codice, dict):
                    continue
                if 'evoluzione' not in codice:
                    codice['evoluzione'] = 'stabile'
            try:
                from features.soap_validator import assicura_classificazione_icd_voci
                codici = assicura_classificazione_icd_voci(codici)
            except Exception:
                pass
            try:
                from core.codici_soap_sezioni import allinea_fonti_icf_da_evidenza_objective

                if isinstance(soap, dict):
                    codici = allinea_fonti_icf_da_evidenza_objective(codici, soap)
            except Exception:
                pass

            try:
                from core.config import Config as _CfgMerge
                if (
                    analisi_anchor_precedente
                    and modalita_classificazione == "standard"
                    and getattr(_CfgMerge, "ICD_ANCHOR_EVOLUTIVE_ENABLED", True)
                ):
                    from core.codici_anchor_evolutivi import merge_codici_con_anchor_precedente

                    codici = merge_codici_con_anchor_precedente(
                        analisi_anchor_precedente,
                        codici,
                        soap,
                        testo_colloquio=str(testo_per_soap or ""),
                        stesso_colloquio=stesso_colloquio_anchor,
                    )
            except Exception:
                pass
            
            # ✅ Includi l'analisi_evolutiva nel SOAP per il salvataggio
            if analisi_evolutiva and isinstance(soap, dict):
                soap['analisi_evolutiva'] = analisi_evolutiva

            try:
                from core.assessment_da_codici import apply_assessment_da_codici_inplace
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec
                from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec

                if (
                    isinstance(soap, dict)
                    and codici
                    and not soap_post_gemini_light_enabled()
                    and not skip_legacy_postprocess_for_ec(soap)
                ):
                    apply_assessment_da_codici_inplace(
                        soap,
                        codici,
                        step1_parsed=step1_parsed_ev,
                        prima_visita=False,
                    )
                elif isinstance(soap, dict) and skip_legacy_postprocess_for_ec(soap):
                    n_ec = soap.get("_step1_normalized")
                    soap = compile_assessment_ec(
                        soap,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=codici if isinstance(codici, list) else None,
                    )
                    risultato["analisi_soap"] = soap
            except Exception as _e_ass_cod_ev:
                logger.warning("Assessment da codici (evolutiva) non applicato: %s", _e_ass_cod_ev)

            try:
                from core.phs_seduta import aggiorna_phs_in_soap, carica_phs_seduta_precedente

                _db_phs = self.colloquio_model.db if self.colloquio_model else None
                _phs_prec_ev = carica_phs_seduta_precedente(
                    _db_phs,
                    str(paziente_id or ""),
                    colloquio_id_corrente,
                )
                _blob_phs_vas_ev = str(
                    testo_anonimizzato
                    or testo_gemini_soap
                    or testo_per_soap
                    or ""
                )
                soap = aggiorna_phs_in_soap(
                    soap if isinstance(soap, dict) else {},
                    testo_colloquio=_blob_phs_vas_ev,
                    step1_parsed=step1_parsed_ev,
                    risultato_gemini=risultato if isinstance(risultato, dict) else None,
                    phs_precedente=_phs_prec_ev,
                    evolutiva=True,
                )
                risultato["analisi_soap"] = soap
            except Exception as _e_phs_ev:
                logger.warning("Aggiornamento PHS seduta evolutiva non applicato: %s", _e_phs_ev)
            try:
                from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

                _blob_vas_ev = str(
                    testo_anonimizzato
                    or testo_gemini_soap
                    or testo_per_soap
                    or ""
                )
                soap = aggiorna_vas_in_soap(
                    soap if isinstance(soap, dict) else {},
                    testo_colloquio=_blob_vas_ev,
                    codici=codici if isinstance(codici, list) else None,
                )
                risultato["analisi_soap"] = soap
            except Exception as _e_vas_ev:
                logger.warning(
                    "Arricchimento VAS qualitativo (evolutiva) non applicato: %s",
                    _e_vas_ev,
                )
            
            # ✅ VALIDAZIONE E CORREZIONE SOAP EVOLUTIVA
            # Garantisce conformità alle regole: preservazione anamnesi, motivo consultazione primario, rimozione problemi risolti
            try:
                import copy as _copy_codici_pre_val
                from features.soap_validator import SOAPValidator

                # Sync codici ↔ SOAP PRIMA del validatore: il validatore (es. _rimuovi_problemi_risolti)
                # opera su soap['classificazione_icd']; allineando qui le due liste, le rimozioni si
                # propagano anche alla lista `codici` che salveremo in `codici_icd`.
                try:
                    if isinstance(soap, dict) and isinstance(codici, list):
                        soap['classificazione_icd'] = _copy_codici_pre_val.deepcopy(codici)
                except Exception:
                    pass

                validator = SOAPValidator(self.colloquio_model.db if self.colloquio_model else None)
                soap = validator.valida_e_corregge_soap_evolutiva(soap, paziente_id, storia_clinica)
                logger.info("✅ SOAP evolutiva validata e corretta automaticamente")

                # Sync codici ← SOAP DOPO il validatore: prendiamo la lista aggiornata (con eventuali
                # codici rimossi/normalizzati) e la rimuoviamo da soap per evitare doppia persistenza.
                try:
                    if isinstance(soap, dict):
                        codici_post = soap.pop('classificazione_icd', None)
                        if isinstance(codici_post, list):
                            codici = codici_post
                except Exception:
                    pass

                # Allinea codici ICD al merge di problemi attuali quasi duplicati (remap temporaneo sul SOAP)
                try:
                    ass = soap.get('assessment') if isinstance(soap, dict) else None
                    if isinstance(ass, dict):
                        rmap = ass.pop('_remap_codici_problema_n', None)
                        if isinstance(rmap, dict) and rmap and isinstance(codici, list):
                            for c in codici:
                                if not isinstance(c, dict):
                                    continue
                                pn = c.get('problema_n')
                                if pn is not None and pn in rmap:
                                    c['problema_n'] = rmap[pn]
                except Exception:
                    pass
            except Exception as e:
                logger.warning(f"⚠️ Errore durante validazione SOAP: {e}. Continuo con SOAP originale.")
                # Continua con SOAP originale se la validazione fallisce
                try:
                    from features.soap_validator import SOAPValidator
                    soap = SOAPValidator(self.colloquio_model.db if self.colloquio_model else None).ripara_struttura_assessment_minima(
                        soap if isinstance(soap, dict) else {}
                    )
                    # Anche nel fallback, evita doppia persistenza di classificazione_icd dentro soap
                    if isinstance(soap, dict) and 'classificazione_icd' in soap:
                        try:
                            soap.pop('classificazione_icd', None)
                        except Exception:
                            pass
                except Exception:
                    pass

            codici = self._dedup_max_una_riga_per_problema_fonte_famiglia(codici)
            try:
                from core.codici_cache_paziente import applica_cache_a_codici
                from core.config import Config as _CfgCodCacheE

                if (
                    getattr(_CfgCodCacheE, "CODICI_CACHE_PAZIENTE_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                ):
                    codici = applica_cache_a_codici(self.colloquio_model.db, paziente_id, codici)
            except Exception:
                pass
            try:
                from core.codici_dedup_merge import deduplica_codici_sessione_completa

                codici = deduplica_codici_sessione_completa(codici)
            except Exception:
                pass
            
            # Disfunzioni alla radice del JSON Gemini → objective (dopo validatore, che può ricostruire la SOAP)
            soap = self._merge_root_disfunzioni_into_soap(soap, risultato)
            soap = self._merge_root_trigger_points_into_soap(soap, risultato)
            try:
                from core.soap_light_narrativa_merge import ensure_objective_prose_from_disfunzioni

                soap = ensure_objective_prose_from_disfunzioni(soap)
                risultato["analisi_soap"] = soap
            except Exception as _e_ox_ds_ev:
                logger.debug("Fallback O da DS (evolutiva) non applicato: %s", _e_ox_ds_ev)
            try:
                # Sempre: OE→DS deterministico (anche in light) per completezza O/TART.
                from core.ds_da_note_esame import integra_ds_da_note_esame_in_soap

                soap = integra_ds_da_note_esame_in_soap(soap, master_df=self.master_anatomia_df)
                risultato["analisi_soap"] = soap
            except Exception as _e_ds_note_ev:
                logger.debug("Integrazione DS da note esame (evolutiva) skip: %s", _e_ds_note_ev)
            try:
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec
                from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
                from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

                if isinstance(soap, dict) and skip_legacy_postprocess_for_ec(soap):
                    n_ec = soap.get("_step1_normalized")
                    soap = compile_assessment_ec(
                        soap,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=codici if isinstance(codici, list) else None,
                    )
                    soap = sanitize_assessment_ec(soap)
                    risultato["analisi_soap"] = soap
            except Exception as _e_ass_post_ds_ev:
                logger.debug("Assessment EC post-DS (evolutiva) skip: %s", _e_ass_post_ds_ev)
            try:
                from core.soap_output_polish import consolidate_objective_sections
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled

                if not soap_post_gemini_light_enabled():
                    consolidate_objective_sections(soap)
                    risultato["analisi_soap"] = soap
            except Exception as _e_cons_o_ev:
                logger.debug("Consolidamento O (evolutiva) skip: %s", _e_cons_o_ev)
            self._postprocess_ds_risoluzione_progressiva_master(soap)
            self._postprocess_ds_politica_anamnesi_colloquio(soap)
            try:
                from core.soap_section_guards import normalize_soap_section_boundaries

                soap = normalize_soap_section_boundaries(soap)
            except Exception:
                pass
            try:
                from core.anamnesi_master_core import alimenta_master_da_testo_colloquio
                from core.config import Config as _CfgPreCoreI

                if (
                    getattr(_CfgPreCoreI, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and colloquio_id_corrente
                ):
                    alimenta_master_da_testo_colloquio(
                        self.colloquio_model.db, paziente_id, colloquio_id_corrente
                    )
            except Exception:
                pass
            try:
                from core.anamnesi_master_core import applica_core_anamnesi_a_subjective
                from core.config import Config as _CfgCoreE

                if (
                    getattr(_CfgCoreE, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                ):
                    soap = applica_core_anamnesi_a_subjective(self.colloquio_model.db, paziente_id, soap)
            except Exception:
                pass
            try:
                from core.memoria_anamnestica_paziente import (
                    aggiorna_memoria_da_soap,
                    applica_memoria_stabile_a_soap,
                )

                if (
                    self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                    and paziente_id
                ):
                    soap = applica_memoria_stabile_a_soap(
                        self.colloquio_model.db, paziente_id, soap
                    )
                    aggiorna_memoria_da_soap(self.colloquio_model.db, paziente_id, soap)
            except Exception:
                pass

            if isinstance(soap, dict) and red_flags_con_gravita:
                soap["red_flags"] = [
                    {
                        **{k: v for k, v in rf.items() if k != "note_semantiche"},
                        "stato_suggerimento": "in_attesa",
                    }
                    if isinstance(rf, dict)
                    else rf
                    for rf in red_flags_con_gravita
                ]

            if tart_model and soap and self._tart_save_inline_enabled():
                operatore_id = None
                try:
                    num_parti_salvate = self.salva_dati_anatomici_tart(
                        paziente_id=paziente_id,
                        soap_analysis=soap,
                        codici_icd=codici,
                        tart_model=tart_model,
                        operatore_id=operatore_id,
                        testo_originale=testo_anonimizzato,
                        tipo_rilevazione=tipo_rilevazione_anatomica,
                        api_key=api_key,
                        colloquio_id=colloquio_id_corrente
                    )
                    if num_parti_salvate > 0:
                        logger.info(
                            "%d parti anatomiche riconosciute e salvate automaticamente",
                            num_parti_salvate,
                        )
                except Exception as e:
                    logger.error(f"Errore salvataggio parti anatomiche: {e}")
            
            tipo_codici = "OSIICS" if modalita_classificazione == "sportiva" else "ICD"
            self._postprocess_soap_clinico_coerenza(soap, trascrizione=testo_proc or testo_anonimizzato or "")
            if isinstance(soap, dict):
                try:
                    from core.assessment_da_codici import scrub_objective_placeholders

                    soap = scrub_objective_placeholders(soap)
                except Exception:
                    pass
            self._notify_subjective_lint(soap, "analisi_evolutiva")
            self._notify_cross_section_warnings(soap, "analisi_evolutiva")
            _pulito_sessione_ev = self._persist_colloquio_testo_clinico_step1(
                colloquio_id_corrente,
                testo_per_soap,
                testo_proc,
                step1_applied=step1_applied_ev,
                step1_parsed=step1_parsed_ev,
                soap=soap,
            )
            if _pulito_sessione_ev and step1_applied_ev and st.session_state.get("user"):
                _emit_analisi_progress(
                    "Archivio: testo colloquio sostituito dall'estratto clinico.",
                    level="info",
                )
            _emit_analisi_progress(
                f"Analisi AI pronta ({len(codici)} codici {tipo_codici}) — salvataggio cartella…",
                level="info",
            )
            _clinical_source_json_ev = build_clinical_source_document(
                step1_applied=step1_applied_ev,
                step1_parsed=step1_parsed_ev,
                colloquio_id=colloquio_id_corrente,
                transcript=testo_colloquio or testo_anonimizzato or testo_proc or "",
            )
            try:
                from core.legacy_storia_baseline import integra_storia_baseline_legacy_direct

                _db_ev = getattr(getattr(self, "colloquio_model", None), "db", None)
                soap, _step1_legacy_ev, _cs_legacy_ev = integra_storia_baseline_legacy_direct(
                    soap,
                    testo_colloquio or testo_anonimizzato or testo_proc,
                    db=_db_ev,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                )
                if _cs_legacy_ev and not _clinical_source_json_ev:
                    _clinical_source_json_ev = _cs_legacy_ev
                if _step1_legacy_ev and not step1_parsed_ev:
                    step1_parsed_ev = _step1_legacy_ev
                try:
                    from core.soap_extract_quality import scrub_storia_clinica_apr_su_soap

                    _tr_apr_ev = testo_colloquio or testo_anonimizzato or testo_proc or ""
                    _s1_apr_ev = step1_parsed_ev if isinstance(step1_parsed_ev, dict) else (
                        _step1_legacy_ev if isinstance(_step1_legacy_ev, dict) else {"_testo_colloquio_grezzo": _tr_apr_ev[:200000]}
                    )
                    scrub_storia_clinica_apr_su_soap(
                        soap, transcript=_tr_apr_ev, step1_parsed=_s1_apr_ev
                    )
                except Exception:
                    pass
            except Exception:
                pass
            soap, codici = self._apply_soap_build_v2(
                soap,
                codici,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                transcript=testo_proc or testo_colloquio,
                step1_parsed=step1_parsed_ev,
                clinical_source_json=_clinical_source_json_ev,
                is_primo_colloquio=is_primo_colloquio,
            )
            try:
                from core.step1_soap_sync import applica_sync_soap_se_step1_disponibile

                soap = applica_sync_soap_se_step1_disponibile(
                    soap,
                    step1_parsed=step1_parsed_ev,
                    db=_db_ev,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                )
            except Exception:
                pass
            # Garanzia finale: anamnesi/comorbidità/farmaci dalla SOAP precedente
            # (anche con legacy direct / Step1 assente / lock spurio su baseline tronca).
            if not is_primo_colloquio:
                try:
                    from core.legacy_storia_baseline import garantisce_storia_da_soap_precedente

                    soap = garantisce_storia_da_soap_precedente(
                        soap,
                        db=_db_ev,
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id_corrente,
                        step1_parsed=step1_parsed_ev,
                    )
                    if isinstance(soap, dict):
                        risultato["analisi_soap"] = soap
                except Exception:
                    pass
            # Canone S = Pipeline B anche in evolutiva (EC può restare su O/A/P).
            # Su browser_grezzo: B writer solo se ANETOMY_SOAP_BROWSER_PIPELINE_B=on (default off).
            try:
                from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters
                from core.soap_pipeline_b import soap_pipeline_b_enabled
                from core.soap_browser_path import should_run_pipeline_b_on_browser

                _pipeline_ec_ev = bool(
                    isinstance(soap, dict)
                    and (
                        soap.get("_soap_pipeline_ec")
                        or soap.get("_soap_lock_ec")
                    )
                )
                _pipeline_b_ev = soap_pipeline_b_enabled()
                _force_b_ev = False
                try:
                    from core.soap_phased_pipeline import (
                        path_a_force_pipeline_b,
                        soap_is_path_a as _soap_is_path_a_fb_ev,
                    )

                    _force_b_ev = bool(
                        path_a_force_pipeline_b()
                        and isinstance(soap, dict)
                        and _soap_is_path_a_fb_ev(soap)
                    )
                    if _force_b_ev:
                        _pipeline_b_ev = True
                except Exception:
                    _force_b_ev = False
                # Path A ownership (evolutiva): B as Path-A-owned polish when thin.
                # FORCE_B: never skip for "rich".
                if _pipeline_b_ev and isinstance(soap, dict):
                    try:
                        from core.soap_phased_pipeline import (
                            path_a_s_needs_prosa_polish,
                            path_a_s_owned,
                            soap_is_path_a,
                        )

                        if path_a_s_owned(soap):
                            if _force_b_ev or path_a_s_needs_prosa_polish(soap):
                                logger.info(
                                    "Path A (evolutiva): S not rich "
                                    "(thin/slotty/mash/dump/quality%s) — "
                                    "Pipeline B as Path-A-owned polish"
                                    % ("; FORCE_B" if _force_b_ev else "")
                                )
                                soap["_path_a_owned_b_polish"] = True
                            else:
                                logger.info(
                                    "Path A (evolutiva): skip Pipeline B rewrite "
                                    "(S owned and rich; B not a rival path)"
                                )
                                _pipeline_b_ev = False
                        elif soap_is_path_a(soap):
                            logger.warning(
                                "Path A (evolutiva): S empty/mash after phased — "
                                "Pipeline B may run as Path A–owned polish only"
                            )
                            soap["_path_a_owned_b_polish"] = True
                    except Exception:
                        # Never treat raw length as richness (839 false-rich).
                        if soap.get("_soap_phased") or soap.get("_phased_meta"):
                            try:
                                from core.soap_phased_pipeline import (
                                    path_a_s_needs_prosa_polish,
                                )

                                if _force_b_ev or path_a_s_needs_prosa_polish(soap):
                                    soap["_path_a_owned_b_polish"] = True
                                elif not (
                                    soap.get("_soap_browser_s_mash")
                                    or soap.get("_soap_browser_s_empty")
                                    or soap.get("_soap_browser_s_not_persistable")
                                ):
                                    _pipeline_b_ev = False
                                else:
                                    soap["_path_a_owned_b_polish"] = True
                            except Exception:
                                soap["_path_a_owned_b_polish"] = True
                if (
                    _pipeline_b_ev
                    and isinstance(soap, dict)
                    and soap.get("_resoconto_clinico")
                    and not _force_b_ev
                ):
                    logger.info(
                        "SOAP resoconto_clinico (evolutiva): skip Pipeline B "
                        "(S owned da segmentazione deterministica)"
                    )
                    _pipeline_b_ev = False
                if _pipeline_b_ev and _browser_path_ev:
                    if not should_run_pipeline_b_on_browser(soap):
                        if _force_b_ev:
                            logger.info(
                                "SOAP browser_grezzo (evolutiva): Pipeline B writer "
                                "(FORCE_B overrides PIPELINE_B=off)"
                            )
                            soap["_path_a_owned_b_polish"] = True
                        else:
                            logger.info(
                                "SOAP browser_grezzo (evolutiva): skip Pipeline B "
                                "(ANETOMY_SOAP_BROWSER_PIPELINE_B=off)"
                            )
                            _pipeline_b_ev = False
                    else:
                        logger.info(
                            "SOAP browser_grezzo (evolutiva): Pipeline B writer "
                            "(prosa_da_grezzo)"
                        )
                _skip_s_rewriters_ev = skip_legacy_soap_rewriters(
                    soap if isinstance(soap, dict) else None
                )
            except Exception:
                _pipeline_ec_ev = False
                _pipeline_b_ev = False
                _skip_s_rewriters_ev = False
            if _pipeline_b_ev:
                try:
                    soap = self._apply_pipeline_b_subjective(
                        soap if isinstance(soap, dict) else {},
                        api_key=api_key,
                        modello_compatibile=modello_compatibile,
                        colloquio_id=colloquio_id_corrente,
                        testo_fallback=testo_anonimizzato or testo_proc or "",
                        grezzo_sessione=_grezzo_sessione,
                        evolutiva=True,
                    )
                    if isinstance(soap, dict):
                        risultato["analisi_soap"] = soap
                except Exception as e:
                    logger.debug("pipeline_b evolutiva skip: %s", e)
            # O+P dal grezzo anche senza B (browser path).
            # Path A hybrid: primary grezzo writers replace phase O/P.
            if _pipeline_b_ev or _browser_path_ev:
                _path_a_hybrid_op_ev = False
                try:
                    from core.soap_phased_pipeline import soap_is_path_a as _sipa_op_ev

                    _path_a_hybrid_op_ev = bool(
                        isinstance(soap, dict) and _sipa_op_ev(soap)
                    )
                except Exception:
                    _path_a_hybrid_op_ev = False
                if not _path_a_hybrid_op_ev:
                    try:
                        from core.o_p_da_grezzo import arricchisci_o_p_da_grezzo

                        _g_op = (
                            _grezzo_sessione
                            or testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or testo_per_soap
                            or ""
                        )
                        soap = arricchisci_o_p_da_grezzo(
                            soap if isinstance(soap, dict) else {},
                            grezzo=_g_op,
                            step1_parsed=step1_parsed_ev
                            if isinstance(step1_parsed_ev, dict)
                            else None,
                        )
                        if isinstance(soap, dict):
                            risultato["analisi_soap"] = soap
                    except Exception as e:
                        logger.debug("o_p_da_grezzo evolutiva skip: %s", e)
                try:
                    from core.soap_phased_pipeline import (
                        polish_phased_o_p_da_grezzo,
                        soap_is_path_a,
                    )

                    if isinstance(soap, dict) and soap_is_path_a(soap):
                        _g_late_ev = (
                            _grezzo_sessione
                            or testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or testo_per_soap
                            or ""
                        )
                        soap = polish_phased_o_p_da_grezzo(
                            soap,
                            grezzo=_g_late_ev,
                            step1_parsed=step1_parsed_ev
                            if isinstance(step1_parsed_ev, dict)
                            else None,
                            late=True,
                            primary=True,
                        )
                        if isinstance(soap, dict):
                            risultato["analisi_soap"] = soap
                except Exception as e_late_op_ev:
                    logger.debug(
                        "Path A late O/P primary evolutiva skip: %s", e_late_op_ev
                    )
                try:
                    from core.assessment_eta_sync import applica_eta_paziente_a_soap
                    from core.paziente_contesto_clinico import applica_antropometria_a_soap

                    _db_eta_b_ev = (
                        getattr(self.colloquio_model, "db", None)
                        if self.colloquio_model
                        else None
                    )
                    soap = applica_antropometria_a_soap(
                        soap if isinstance(soap, dict) else {},
                        db=_db_eta_b_ev,
                        paziente_id=paziente_id,
                    )
                    soap, codici = applica_eta_paziente_a_soap(
                        soap if isinstance(soap, dict) else {},
                        db=_db_eta_b_ev,
                        paziente_id=paziente_id,
                        codici=codici if isinstance(codici, list) else [],
                    )
                    if isinstance(soap, dict):
                        risultato["analisi_soap"] = soap
                except Exception as e:
                    logger.debug("eta sync post pipeline_b evolutiva skip: %s", e)
            try:
                from core.soap_post_gemini_light import soap_post_gemini_light_enabled

                if not soap_post_gemini_light_enabled():
                    from core.step1_soap_sync import allinea_soap_da_pulito_organizzato

                    _pulito_sync_ev = _pulito_sessione_ev or self._build_trascrizione_clinica_step1(
                        testo_per_soap,
                        step1_applied=step1_applied_ev,
                        step1_parsed=step1_parsed_ev,
                        soap=soap,
                        colloquio_id_corrente=colloquio_id_corrente,
                    )
                    if _pulito_sync_ev:
                        soap = allinea_soap_da_pulito_organizzato(soap, _pulito_sync_ev)
                        _pulito_finale_ev = self._build_trascrizione_clinica_step1(
                            testo_per_soap,
                            step1_applied=step1_applied_ev,
                            step1_parsed=step1_parsed_ev,
                            soap=soap,
                            colloquio_id_corrente=colloquio_id_corrente,
                        ) or _pulito_sync_ev
                        if _pulito_finale_ev and colloquio_id_corrente and self.colloquio_model:
                            try:
                                self.colloquio_model.aggiorna_testo_colloquio_pulito(
                                    colloquio_id_corrente,
                                    _pulito_finale_ev,
                                    origine="ai",
                                )
                                st.session_state[
                                    f"step1_bozza_{colloquio_id_corrente}"
                                ] = _pulito_finale_ev
                            except Exception:
                                pass
                        if isinstance(soap, dict):
                            risultato["analisi_soap"] = soap
            except Exception as e:
                logger.debug("allinea_soap_da_pulito evolutiva skip: %s", e)
            # Reconciler deterministico post-LLM (storia, filoni↔confronto; opener S no-op se B)
            try:
                from core.soap_evolutiva_reconciler import reconcile_soap_evolutiva

                soap, codici = reconcile_soap_evolutiva(
                    soap,
                    codici,
                    db=_db_ev,
                    paziente_id=paziente_id,
                    colloquio_id=colloquio_id_corrente,
                    step1_parsed=step1_parsed_ev,
                    grezzo=testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or "",
                    is_primo_colloquio=bool(is_primo_colloquio),
                )
                if isinstance(soap, dict):
                    risultato["analisi_soap"] = soap
            except Exception as e:
                logger.debug("reconcile_soap_evolutiva skip: %s", e)
            # P0 coverage gate (skip se Pipeline EC/B — S già chiusa)
            if not (_pipeline_b_ev or _pipeline_ec_ev or _skip_s_rewriters_ev):
                try:
                    soap = self._apply_soap_coverage_gate(
                        soap if isinstance(soap, dict) else {},
                        colloquio_id=colloquio_id_corrente,
                        testo_fallback=testo_anonimizzato or testo_proc or testo_per_soap or "",
                        pulito_sessione=locals().get("_pulito_sync_ev")
                        or locals().get("_pulito_sessione_ev"),
                    )
                    if isinstance(soap, dict) and isinstance(risultato, dict):
                        risultato["analisi_soap"] = soap
                except Exception as e:
                    logger.debug("soap_coverage_gate evolutiva skip: %s", e)
            # Box anamnesi: dopo sync/Pipeline B/reconcile
            try:
                from core.memoria_anamnestica_paziente import (
                    aggiorna_memoria_da_soap,
                    applica_memoria_stabile_a_soap,
                    assicura_box_anamnesi_in_soap,
                )

                if (
                    self.colloquio_model
                    and getattr(self.colloquio_model, "db", None)
                    and isinstance(soap, dict)
                    and paziente_id
                ):
                    soap = applica_memoria_stabile_a_soap(
                        self.colloquio_model.db, paziente_id, soap
                    )
                    aggiorna_memoria_da_soap(self.colloquio_model.db, paziente_id, soap)
                elif isinstance(soap, dict):
                    soap = assicura_box_anamnesi_in_soap(soap)
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
            except Exception as e:
                logger.debug("box anamnesi finale evolutiva skip: %s", e)
            # APR + fattori: ultimo passo (dopo sync/memoria)
            # Con Pipeline B attiva non riscrivere descrizione_sintomi (finalizza combatte S).
            if not _pipeline_b_ev:
                try:
                    from core.soap_extract_quality import finalizza_s_extract_quality_su_soap

                    _tr_fin_ev = (
                        testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or ""
                    )
                    _s1_fin_ev = step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None
                    finalizza_s_extract_quality_su_soap(
                        soap if isinstance(soap, dict) else {},
                        transcript=_tr_fin_ev,
                        step1_parsed=_s1_fin_ev,
                        paziente_id=paziente_id,
                        colloquio_id=colloquio_id_corrente,
                        db=getattr(self.colloquio_model, "db", None) if self.colloquio_model else None,
                        analisi_model=getattr(self, "analisi_model", None),
                    )
                    if isinstance(soap, dict) and isinstance(risultato, dict):
                        risultato["analisi_soap"] = soap
                except Exception as e:
                    logger.debug("finalizza_s_extract_quality evolutiva skip: %s", e)
            else:
                # Pipeline B: non riscrivere prosa S, ma segrega APR/filone precedente
                # su nuova_valutazione / riattivazione.
                try:
                    from core.s_riapertura_segregation import (
                        applica_segregazione_riapertura_su_soap,
                    )

                    _prev_soap_ev = None
                    try:
                        if analisi_anchor_precedente and isinstance(
                            analisi_anchor_precedente, dict
                        ):
                            _prev_soap_ev = analisi_anchor_precedente.get(
                                "analisi_soap"
                            ) or analisi_anchor_precedente.get("soap_analysis")
                            if isinstance(_prev_soap_ev, str):
                                import json as _json_prev

                                _prev_soap_ev = _json_prev.loads(_prev_soap_ev)
                    except Exception:
                        _prev_soap_ev = None
                    applica_segregazione_riapertura_su_soap(
                        soap if isinstance(soap, dict) else {},
                        transcript=(
                            testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or testo_per_soap
                            or ""
                        ),
                        step1_parsed=(
                            step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None
                        ),
                        previous_soap=_prev_soap_ev if isinstance(_prev_soap_ev, dict) else None,
                    )
                except Exception as e:
                    logger.debug("riapertura segregation pipeline_b evolutiva skip: %s", e)
                try:
                    from core.soap_s_agent import run_soap_s_agent

                    run_soap_s_agent(
                        soap if isinstance(soap, dict) else {},
                        transcript=(
                            testo_colloquio
                            or testo_anonimizzato
                            or testo_proc
                            or testo_per_soap
                            or ""
                        ),
                        step1_parsed=(
                            step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None
                        ),
                        apply=True,
                    )
                except Exception as e:
                    logger.debug("soap_s_agent pipeline_b evolutiva skip: %s", e)
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
            try:
                soap = self._finalizza_lateralita_incerta_soap(
                    soap if isinstance(soap, dict) else {},
                    trascrizione=testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or "",
                    step1_parsed=step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None,
                )
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
            except Exception as e:
                logger.debug("finalizza lateralita incerta evolutiva skip: %s", e)
            try:
                codici = self._finalizza_lateralita_incerta_codici(
                    codici or [],
                    trascrizione=testo_colloquio or testo_anonimizzato or testo_proc or testo_per_soap or "",
                    step1_parsed=step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None,
                )
            except Exception as e:
                logger.debug("finalizza lateralita incerta codici evolutiva skip: %s", e)
            # Post-polish: ICD←S / ICF←O+DS / hinge problemi_clinici (legacy-like, light).
            try:
                from core.codici_pipeline import riallinea_codici_da_soap_post_polish

                _db_post_ev = (
                    getattr(self.colloquio_model, "db", None)
                    if self.colloquio_model
                    else None
                )
                soap, codici = riallinea_codici_da_soap_post_polish(
                    soap if isinstance(soap, dict) else {},
                    codici if isinstance(codici, list) else [],
                    db=_db_post_ev,
                    paziente_id=paziente_id,
                )
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
                    risultato["classificazione_icd"] = list(codici or [])
                try:
                    from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

                    _blob_vas_pp_ev = str(
                        testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    if isinstance(soap, dict):
                        soap["_trascrizione_riferimento"] = (_blob_vas_pp_ev or "")[:200000]
                    soap = aggiorna_vas_in_soap(
                        soap if isinstance(soap, dict) else {},
                        testo_colloquio=_blob_vas_pp_ev,
                        codici=codici if isinstance(codici, list) else None,
                    )
                    if isinstance(soap, dict) and isinstance(risultato, dict):
                        risultato["analisi_soap"] = soap
                        if isinstance(codici, list):
                            risultato["classificazione_icd"] = list(codici)
                except Exception as _e_vas_pp_ev:
                    logger.debug("vas post-polish evolutiva skip: %s", _e_vas_pp_ev)
            except Exception as e:
                logger.debug("riallinea codici post-polish evolutiva skip: %s", e)
            try:
                from core.colloquio_readiness import applica_avvisi_readiness_su_soap
                from core.privacy_llm_output_scrub import scrub_soap_privacy_inplace

                soap = soap if isinstance(soap, dict) else {}
                try:
                    gm = getattr(self, "_last_step1_guard_meta", None)
                    if isinstance(gm, dict) and (gm.get("degraded") or gm.get("truncated")):
                        soap["_step1_fail_meta"] = dict(gm)
                except Exception:
                    pass
                try:
                    soap = scrub_soap_privacy_inplace(
                        soap,
                        codici=codici if isinstance(codici, list) else None,
                    ) or soap
                except Exception as e_priv:
                    logger.debug("scrub_soap_privacy evolutiva skip: %s", e_priv)
                try:
                    from core.relative_time_anchor import (
                        anchor_soap_subjective_relative_times,
                    )

                    _dc_anchor_ev = None
                    if colloquio_id_corrente and self.colloquio_model:
                        try:
                            _coll_ev = (
                                self.colloquio_model.get_colloquio_by_id(
                                    colloquio_id_corrente
                                )
                                or {}
                            )
                            _dc_anchor_ev = _coll_ev.get("data_colloquio")
                        except Exception:
                            _dc_anchor_ev = None
                    if _dc_anchor_ev:
                        soap = (
                            anchor_soap_subjective_relative_times(
                                soap, _dc_anchor_ev
                            )
                            or soap
                        )
                except Exception as e_anch_ev:
                    logger.debug("relative_time_anchor evolutiva skip: %s", e_anch_ev)
                try:
                    from core.soap_phased_pipeline import ensure_apr_grezzo_in_storia_soap

                    _tr_apr_merge_ev = (
                        testo_gemini_soap
                        or testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    soap = ensure_apr_grezzo_in_storia_soap(soap, _tr_apr_merge_ev)
                except Exception as e_apr_merge_ev:
                    logger.debug("APR grezzo late-merge evolutiva skip: %s", e_apr_merge_ev)
                soap = applica_avvisi_readiness_su_soap(
                    soap,
                    step1_applied=bool(step1_applied_ev),
                    skip_step1=bool(_skip_s1_ev),
                    step1_source=_s1_src_ev or "grezzo",
                    step1_parsed=(
                        step1_parsed_ev if isinstance(step1_parsed_ev, dict) else None
                    ),
                )
                if isinstance(soap, dict) and isinstance(risultato, dict):
                    risultato["analisi_soap"] = soap
            except Exception:
                pass
            try:
                from core.soap_phased_pipeline import (
                    polish_phased_o_p_da_grezzo,
                    soap_is_path_a,
                )

                if isinstance(soap, dict) and soap_is_path_a(soap):
                    _g_final_ev = (
                        _grezzo_sessione
                        or testo_colloquio
                        or testo_anonimizzato
                        or testo_proc
                        or testo_per_soap
                        or ""
                    )
                    soap = polish_phased_o_p_da_grezzo(
                        soap,
                        grezzo=_g_final_ev,
                        step1_parsed=step1_parsed_ev
                        if isinstance(step1_parsed_ev, dict)
                        else None,
                        late=True,
                        primary=True,
                    )
                    if isinstance(risultato, dict) and isinstance(soap, dict):
                        risultato["analisi_soap"] = soap
            except Exception as e_final_op_ev:
                logger.debug(
                    "Path A final O/P primary evolutiva skip: %s", e_final_op_ev
                )
            # Second-pass section prose polish (Motivo/O/P formalize-only).
            try:
                _g_polish_ev = (
                    (_grezzo_sessione if "_grezzo_sessione" in locals() else "")
                    or testo_colloquio
                    or testo_anonimizzato
                    or testo_proc
                    or testo_per_soap
                    or ""
                )
                soap = self._apply_section_prose_polish(
                    soap if isinstance(soap, dict) else {},
                    api_key=api_key,
                    modello_compatibile=modello_compatibile,
                    grezzo=_g_polish_ev,
                    paziente_id=paziente_id,
                )
                if isinstance(risultato, dict) and isinstance(soap, dict):
                    risultato["analisi_soap"] = soap
            except Exception as e_sec_pol_ev:
                logger.debug("section_polish evolutiva skip: %s", e_sec_pol_ev)
            try:
                _post_ms_ev = int((time.perf_counter() - _t_post0) * 1000)
                from ui.analysis_status import record_analysis_timing

                record_analysis_timing("post", _post_ms_ev / 1000.0)
                logger.info(
                    "PHASE_TIMING path=browser_grezzo fase=post duration_ms=%s",
                    _post_ms_ev,
                )
            except Exception:
                pass
            return soap, codici, analysis_time, _clinical_source_json_ev
            
        except json.JSONDecodeError as e:
            st.warning(f"Analisi fallita: JSON non decodificabile — nessun recupero automatico: {e}")
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            # 🔒 Audit log errore
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=False,
                    tempo_impiegato_ms=3000,
                    errori=[f"JSONDecodeError: {str(e)}"]
                )
            return self._ritorna_soap_step2_json_fail(
                None,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                analysis_time=3.0,
                transcript=testo_colloquio or "",
            )
        except Exception as e:
            import traceback
            error_traceback = traceback.format_exc()
            
            # ✅ Logging dettagliato per debug
            logger.error(f"❌ Errore durante analisi evolutiva: {str(e)}")
            logger.error(f"Traceback completo:\n{error_traceback}")
            
            # ✅ Mostra errore dettagliato all'utente
            st.error(f"❌ Errore durante analisi evolutiva: {str(e)}")
            
            # Mostra sempre i dettagli dell'errore
            with st.expander("🔍 Dettagli errore (debug)", expanded=True):
                st_code_safe(error_traceback)
                
                # Informazioni aggiuntive per debug
                st.markdown("### 📋 Informazioni contesto errore:")
                st.write(f"- **Paziente ID:** {paziente_id}")
                st.write(f"- **Modalità Classificazione:** {modalita_classificazione}")
                st.write(f"- **Modello:** {modello_compatibile}")
                st.write(f"- **Tipo Errore:** {type(e).__name__}")
                
                # Se è un NameError, mostra quale variabile manca
                if isinstance(e, NameError):
                    st.error(f"⚠️ **NameError:** Variabile '{e.name}' non definita")
                    st.info("💡 Questo errore indica che una variabile viene usata senza essere definita. Controlla il codice per variabili mancanti.")
            
            # Recupera user_id da session_state
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            # 🔒 Audit log errore
            if self.audit_logger:
                self.audit_logger.log_api_call(
                    paziente_id=paziente_id,
                    user_id=user_id,  # 🆕 Aggiungi user_id
                    tipo_api='gemini',
                    versione_api=modello_compatibile,
                    successo=False,
                    tempo_impiegato_ms=3000,
                    errori=[f"Exception: {str(e)}", f"Traceback: {error_traceback[:500]}"]
                )
            # Sempre stub fallimento — mai salvage/transcript dump in Plan.
            return self._ritorna_soap_step2_json_fail(
                None,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id_corrente,
                analysis_time=3.0,
                transcript=testo_colloquio or "",
            )

    
    def _scrub_nomi_propri_base(self, testo):
        """
        Fallback semplice per rimozione nomi propri (usato solo in caso di errore PrivacyAnonymizer)
        """
        if not testo:
            return testo
        import re
        # Pattern base per nomi propri
        pattern = r'\b[A-Z][a-z]+\s+[A-Z][a-z]+\b'
        return re.sub(pattern, '[Nome Rimosso]', testo)
    
    def _salva_metriche_estratte(self, metriche_vitali, paziente_id, colloquio_id=None):
        """
        Salva automaticamente le metriche vitali estratte dal colloquio
        
        Args:
            metriche_vitali: Lista di dizionari con metriche estratte
            paziente_id: ID del paziente
            colloquio_id: ID del colloquio (opzionale, per recuperare data)
        """
        if not metriche_vitali or not isinstance(metriche_vitali, list):
            return
        
        try:
            from models.followup import FollowupModel
            from core.database import DatabaseManager
            from datetime import datetime
            
            # Inizializza modello followup se non disponibile
            if not hasattr(self, 'followup_model') or self.followup_model is None:
                db_manager = DatabaseManager()
                self.followup_model = FollowupModel(db_manager)
            
            # Recupera data colloquio se disponibile
            data_rilevazione = datetime.now().date()
            if colloquio_id and self.colloquio_model:
                try:
                    colloquio = self.colloquio_model.get_colloquio(colloquio_id)
                    if colloquio and colloquio.get('data_colloquio'):
                        if isinstance(colloquio['data_colloquio'], str):
                            data_rilevazione = datetime.strptime(colloquio['data_colloquio'], '%Y-%m-%d').date()
                        else:
                            data_rilevazione = colloquio['data_colloquio']
                except:
                    pass  # Usa data corrente se errore
            
            # Recupera user_id per logging
            user_id = None
            if st.session_state.get('user'):
                user_id = _session_user_dict().get("user_id")
            
            metriche_salvate = 0
            metriche_errate = 0
            
            for metrica in metriche_vitali:
                if not isinstance(metrica, dict):
                    continue
                
                tipo_metrica = metrica.get('tipo_metrica', '').strip()
                valore = metrica.get('valore')
                unita_misura = metrica.get('unita_misura', '').strip()
                note = metrica.get('note', '').strip()
                fonte = metrica.get('fonte', 'riferita_paziente')
                
                # Valida che ci siano i campi obbligatori
                if not tipo_metrica or valore is None or not unita_misura:
                    metriche_errate += 1
                    continue
                
                # Aggiungi fonte alla note se disponibile
                if fonte and fonte != 'riferita_paziente':
                    if note:
                        note = f"[{fonte}] {note}"
                    else:
                        note = f"Estratta dal colloquio ({fonte})"
                elif not note:
                    note = "Estratta automaticamente dal colloquio"
                
                # Salva metrica usando il modello followup (con validazione)
                try:
                    result = self.followup_model.registra_metrica_monitoraggio(
                        paziente_id=paziente_id,
                        tipo_metrica=tipo_metrica,
                        valore=float(valore),
                        unita_misura=unita_misura,
                        note=note,
                        data_rilevazione=data_rilevazione,
                        operatore_id=user_id
                    )
                    
                    if result.is_success():
                        metriche_salvate += 1
                    else:
                        metriche_errate += 1
                except (ValueError, TypeError) as e:
                    # Valore non numerico o errore conversione
                    metriche_errate += 1
                    logger.warning(f"Errore salvataggio metrica {tipo_metrica}: {e}")
                except Exception as e:
                    metriche_errate += 1
                    logger.error(f"Errore salvataggio metrica {tipo_metrica}: {e}")
            
            # Mostra feedback all'utente
            if metriche_salvate > 0:
                logger.info(
                    "%d metrica/e vitale/i estratta/e e salvata/e dal colloquio",
                    metriche_salvate,
                )
            if metriche_errate > 0:
                logger.warning(
                    "%d metrica/e non salvata/e (dati incompleti o non validi)",
                    metriche_errate,
                )
                
        except Exception as e:
            logger.error(f"Errore durante salvataggio metriche estratte: {e}")
            # Non bloccare l'analisi se il salvataggio metriche fallisce
            return 0
            
        except Exception as e:
            st.error(f"❌ Errore nel salvataggio automatico disfunzioni somatiche: {e}")
            return 0

    def _determina_modulo_da_regione(self, regione):
        """
        🆕 Determina il modulo anatomico in base alla regione ICD-11
        """
        regione_lower = regione.lower()
        
        # Mappatura diretta per regioni ICD-11 (riconosce sia inglese che italiano)
        mappatura_icd11 = {
            # Versioni inglesi
            "head region": "Modulo Cranio-Facciale",
            "occipitocervical region": "Modulo Occipito-Cervico-Toracico",
            "cervical region": "Modulo Occipito-Cervico-Toracico",
            "cervicothoracic region": "Modulo Occipito-Cervico-Toracico",
            "thoracic region": "Modulo Toraco-Costale Medio",
            "thoracolumbar region": "Modulo Costo-Toraco-Lombare",
            "lumbar region": "Modulo Costo-Toraco-Lombare",
            "lumbosacral region": "Modulo Costo-Toraco-Lombare",
            "sacral region": "Modulo Costo-Toraco-Lombare",
            "sacroiliac region": "Modulo Costo-Toraco-Lombare",
            "saccrococcygeal region": "Modulo Costo-Toraco-Lombare",
            "pelvic region": "Modulo Addomino-Pelvi-Crurale",
            "pubic region": "Modulo Addomino-Pelvi-Crurale",
            "hip region": "Modulo Addomino-Pelvi-Crurale",
            "lower extremity": "Modulo Podalico-Crurale",
            "upper extremity": "Modulo Scapolo-Palmare",
            "sternoclavicular region": "Modulo Sterno-Pettorale",
            "acromioclavicular region": "Modulo Scapolo-Palmare",
            "rib cage": "Modulo Toraco-Costale Medio",
            "costochondral region": "Modulo Toraco-Costale Medio",
            "costovertebral region": "Modulo Toraco-Costale Medio",
            "sternochondral region": "Modulo Sterno-Pettorale",
            "abdomen": "Modulo Addomino-Pelvi-Crurale",
            # Versioni italiane
            "regione della testa": "Modulo Cranio-Facciale",
            "regione occipito-cervicale": "Modulo Occipito-Cervico-Toracico",
            "regione cervicale": "Modulo Occipito-Cervico-Toracico",
            "regione cervico-toracica": "Modulo Occipito-Cervico-Toracico",
            "regione toracica": "Modulo Toraco-Costale Medio",
            "regione toraco-lombare": "Modulo Costo-Toraco-Lombare",
            "regione lombare": "Modulo Costo-Toraco-Lombare",
            "regione lombo-sacrale": "Modulo Costo-Toraco-Lombare",
            "regione sacrale": "Modulo Costo-Toraco-Lombare",
            "regione sacro-iliaca": "Modulo Costo-Toraco-Lombare",
            "regione sacro-coccigea": "Modulo Costo-Toraco-Lombare",
            "regione pelvica": "Modulo Addomino-Pelvi-Crurale",
            "regione pubica": "Modulo Addomino-Pelvi-Crurale",
            "regione dell'anca": "Modulo Addomino-Pelvi-Crurale",
            "arto inferiore": "Modulo Podalico-Crurale",
            "arto superiore": "Modulo Scapolo-Palmare",
            "regione sternoclavicolare": "Modulo Sterno-Pettorale",
            "regione acromioclavicolare": "Modulo Scapolo-Palmare",
            "gabbia toracica": "Modulo Toraco-Costale Medio",
            "regione costocondrale": "Modulo Toraco-Costale Medio",
            "regione costovertebrale": "Modulo Toraco-Costale Medio",
            "regione sternocondrale": "Modulo Sterno-Pettorale",
            "addome": "Modulo Addomino-Pelvi-Crurale"
        }
        
        # Prova prima con mappatura diretta ICD-11
        if regione_lower in mappatura_icd11:
            return mappatura_icd11[regione_lower]
        
        # Fallback: mappatura per termini generici (compatibilità retroattiva)
        if any(term in regione_lower for term in ['cervicale', 'collo', 'nuca']):
            return "Modulo Occipito-Cervico-Toracico"
        elif any(term in regione_lower for term in ['dorsale', 'toracica', 'costale', 'torace']):
            return "Modulo Toraco-Costale Medio"
        elif any(term in regione_lower for term in ['lombare', 'lombosacrale', 'schiena']):
            return "Modulo Toraco-Lombare"
        elif any(term in regione_lower for term in ['sacro', 'sacroiliaca', 'bacino', 'pelvi']):
            return "Modulo Toraco-Lombare"
        elif any(term in regione_lower for term in ['spalla', 'braccio', 'gomito', 'mano']):
            return "Modulo Scapolo-Palmare"
        elif any(term in regione_lower for term in ['anca', 'ginocchio', 'gamba', 'piede']):
            return "Modulo Podalico-Crurale"
        elif any(term in regione_lower for term in ['cranio', 'facciale', 'mandibola', 'atm']):
            return "Modulo Cranio-Facciale"
        else:
            return "Disfunzione Somatica Generale"

    def _soap_precomp_usabile(self, soap_precomp) -> bool:
        if not isinstance(soap_precomp, dict):
            return False
        sub = soap_precomp.get("subjective") or {}
        return bool(
            str(sub.get("descrizione_sintomi") or "").strip()
            or str(sub.get("storia_clinica") or "").strip()
        )

    def _soap_salvage_da_transcript(self, transcript: str):
        """
        DEPRECATO (SOAP_500): non produrre più referto «recupero automatico» salvabile.

        Prima: SOAP minima dal grezzo (banner «Referto di recupero automatico»)
        con rischio dump ASR in S/P e APR orfani. Ora ritorna sempre None —
        il path fail usa ``_analisi_fallback_basica`` (HARD FAIL / soap_e_fallback_ai).
        """
        del transcript
        logger.warning(
            "SOAP salvage da transcript DISABILITATA "
            "(no recupero automatico / no Plan da colloquio) — HARD FAIL"
        )
        return None

    def _soap_analisi_fallita_stub(
        self,
        *,
        reason: str = "ai_absent_or_unparseable",
        dettaglio: str = "",
    ):
        """Stub esplicito fallimento: UI lo tratta come errore, non PDF clinico."""
        soap = self._analisi_fallback_basica()
        if not isinstance(soap, dict):
            return soap
        soap = dict(soap)
        reason_s = str(reason or "ai_absent_or_unparseable")[:120]
        # Token/truncation / JSON cut → calm operator copy on stub.
        try:
            from core.soap_token_fail_calm import (
                REASON_AI_ABSENT,
                REASON_BUDGET_EXHAUSTED,
                REASON_JSON_UNDECODEABLE,
                REASON_MAX_TOKENS_SO,
                is_token_fail_calm_case,
                tag_soap_token_fail,
            )

            _tokenish = reason_s in {
                REASON_MAX_TOKENS_SO,
                REASON_JSON_UNDECODEABLE,
                REASON_BUDGET_EXHAUSTED,
            } or is_token_fail_calm_case(reason_s) or is_token_fail_calm_case(dettaglio)
            if _tokenish:
                return tag_soap_token_fail(
                    soap,
                    reason=reason_s
                    if reason_s
                    in {
                        REASON_MAX_TOKENS_SO,
                        REASON_JSON_UNDECODEABLE,
                        REASON_BUDGET_EXHAUSTED,
                    }
                    else REASON_MAX_TOKENS_SO,
                    dettaglio=dettaglio or reason_s,
                )
        except Exception:
            pass
        soap["_soap_analisi_fallita"] = True
        soap["_soap_hard_fail_reason"] = reason_s
        ass = soap.get("assessment")
        if not isinstance(ass, dict):
            ass = {}
            soap["assessment"] = ass
        ass["osservazioni_chiave"] = (
            "Analisi fallita: risposta AI assente, troncata o non decodificabile. "
            "Rianalizzare il colloquio (nessun PDF di recupero)."
        )
        pla = soap.get("plan")
        if not isinstance(pla, dict):
            pla = {}
            soap["plan"] = pla
        pla["raccomandazioni_immediate"] = ["Rianalizzare il colloquio"]
        pla["monitoraggio"] = ""
        pla["suggerimenti_terapeutici"] = []
        return soap

    def _ritorna_soap_step2_json_fail(
        self,
        soap_precomp,
        *,
        paziente_id,
        colloquio_id,
        analysis_time,
        transcript: str = "",
        reason: str = "",
        dettaglio: str = "",
    ):
        """
        HARD FAIL: AI assente/non decodificabile / S+O incompleti dopo retry.

        Non salvare SOAP half-repaired, non inventare Plan dal transcript,
        non promuovere APR orfani ASR. Stub esplicito (soap_e_fallback_ai).
        Operator UI: calm stop (no scary HARD FAIL primary message).
        """
        del soap_precomp, transcript  # non usare precomp/salvage come PDF «OK»
        logger.error(
            "SOAP HARD FAIL (paziente=%s colloquio=%s): risposta AI assente/"
            "non decodificabile — stub fallimento, no recupero automatico "
            "reason=%s",
            paziente_id,
            colloquio_id,
            (reason or "ai_absent_or_unparseable")[:80],
        )
        try:
            from core.soap_token_fail_calm import (
                REASON_AI_ABSENT,
                REASON_JSON_UNDECODEABLE,
                REASON_MAX_TOKENS_SO,
                REASON_PATH_A_FAILED,
                classify_token_fail_reason,
                format_calm_progress,
            )

            _reason = (reason or "").strip() or classify_token_fail_reason(
                dettaglio
            ) or REASON_MAX_TOKENS_SO
            if _reason == REASON_AI_ABSENT and not dettaglio:
                _reason = REASON_JSON_UNDECODEABLE
            if (reason or "").strip() == "path_a_failed":
                _reason = REASON_PATH_A_FAILED
        except Exception:
            _reason = reason or "max_tokens_so_incomplete"
            format_calm_progress = None  # type: ignore
        try:
            if st.session_state.get("user"):
                _prog = (
                    format_calm_progress(_reason)
                    if callable(format_calm_progress)
                    else (
                        "Analisi interrotta: l'analisi automatica non è terminata "
                        "in modo completo. Il colloquio è salvato — puoi riprendere "
                        "l'analisi."
                    )
                )
                _emit_analisi_progress(_prog, level="info")
                # Do not st.error here: pages/feedback show calm CTA once.
        except Exception:
            pass
        return (
            self._soap_analisi_fallita_stub(
                reason=_reason,
                dettaglio=dettaglio or reason or "",
            ),
            [],
            analysis_time,
            None,
        )

    def _analisi_fallback_basica(self):
        """Analisi di fallback quando Gemini non è disponibile"""
        return {
            'subjective': {
                'descrizione_sintomi': 'Analisi non disponibile - verificare configurazione API',
                'storia_clinica': 'Dati insufficienti',
                'fattori_aggravanti': 'Da valutare clinicamente',
                'fattori_allevianti': 'Da valutare clinicamente',
                'medicazioni_attuali': 'Informazioni non disponibili'
            },
            'objective': {
                'limitazioni_funzionali': 'Valutazione clinica necessaria',
                'fattori_rischio': 'Da accertare',
                'segni_clinici': 'Valutazione specialistica richiesta'
            },
            'assessment': {
                'vah': 5,  # PHS (Perceived Health Score, salute percepita 0-10). NON confondere con VAS dolore.
                'vas_medio': 5,  # Media codici_icd[].vas_condizione (intensità/gravità condizione)
                'priorita_clinica': 'media',
                'ipotesi_diagnostiche': ['Valutazione approfondita necessaria'],
                'osservazioni_chiave': 'Analisi AI temporaneamente non disponibile'
            },
            'plan': {
                'raccomandazioni_immediate': ['Consulto specialistico', 'Valutazione clinica completa'],
                'esami_consigliati': ['Esami diagnostici appropriati'],
                'monitoraggio': 'Monitoraggio sintomi e rivalutazione',
                'suggerimenti_terapeutici': []
            }
        }

    def _genera_storia_clinica_paziente(self, paziente_id, colloquio_id_da_escludere=None):
        """Genera una sintesi della storia clinica del paziente per l'analisi evolutiva"""
        if not self.colloquio_model or not self.analisi_model:
            return {
                'primo_colloquio': True,
                'sintesi_evolutiva': "PRIMO COLLOQUIO - Nessuna storia precedente disponibile",
                'colloqui_precedenti': []
            }
        
        try:
            # ✅ Recupera tutti i colloqui analizzati del paziente ordinati per data
            # ✅ IMPORTANTE: Verifica che ci siano EFFETTIVAMENTE analisi nella tabella analisi
            # Non basta controllare data_analisi, perché potrebbe essere inconsistente
            with self.colloquio_model.db.get_connection() as conn:
                cursor = conn.cursor()

                data_corrente = None
                if colloquio_id_da_escludere:
                    cursor.execute(
                        "SELECT data_colloquio FROM colloqui WHERE id = ?",
                        (colloquio_id_da_escludere,),
                    )
                    rc = cursor.fetchone()
                    data_corrente = rc[0] if rc and rc[0] else None

                # SSOT = riga in ``analisi`` (JOIN). NON richiedere
                # ``colloqui.data_analisi``: è denormalizzato e spesso NULL
                # dopo restore/batch (es. P-DFE9C6 cid 212 → falso
                # ``primo_colloquio`` e blocco evolutiva su 252).
                if data_corrente:
                    cursor.execute(
                        '''
                        SELECT DISTINCT c.*
                        FROM colloqui c
                        INNER JOIN analisi a ON c.id = a.colloquio_id
                        WHERE c.paziente_id = ?
                        AND c.id != ?
                        AND c.data_colloquio < ?
                        ORDER BY c.data_colloquio DESC
                        LIMIT 10
                        ''',
                        (
                            paziente_id,
                            colloquio_id_da_escludere,
                            data_corrente,
                        ),
                    )
                else:
                    cursor.execute(
                        '''
                        SELECT DISTINCT c.*
                        FROM colloqui c
                        INNER JOIN analisi a ON c.id = a.colloquio_id
                        WHERE c.paziente_id = ?
                        AND (? IS NULL OR c.id != ?)
                        ORDER BY COALESCE(c.data_analisi, a.data_analisi) DESC
                        LIMIT 10
                        ''',
                        (paziente_id, colloquio_id_da_escludere, colloquio_id_da_escludere),
                    )
                
                rows = cursor.fetchall()
                
                if not rows or len(rows) == 0:
                    return {
                        'primo_colloquio': True,
                        'sintesi_evolutiva': "PRIMO COLLOQUIO - Nessuna storia precedente disponibile",
                        'colloqui_precedenti': []
                    }
                
                # Schema colloqui evolve (32+ col): usa description, non lista fissa.
                columns = [d[0] for d in (cursor.description or [])]
                colloqui_precedenti = [dict(zip(columns, row)) for row in rows]

                # Heal opportunistic: riallinea denormalizzato se manca.
                try:
                    sync_fn = getattr(
                        self.analisi_model, "sync_colloqui_data_analisi_da_analisi", None
                    )
                    if callable(sync_fn):
                        for _c in colloqui_precedenti:
                            _cid = _c.get("id")
                            if _cid and not (_c.get("data_analisi") or "").strip():
                                sync_fn(_cid)
                except Exception:
                    pass
            
            # ✅ Recupera le analisi per ogni colloquio (verifica doppia)
            storia_dettagliata = []
            for colloquio in colloqui_precedenti:
                colloquio_id = colloquio.get('id')
                
                # ✅ Escludi il colloquio corrente se specificato
                if colloquio_id_da_escludere and colloquio_id == colloquio_id_da_escludere:
                    continue
                
                try:
                    analisi = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id)
                except Exception as e:
                    # ✅ Log errore ma continua con gli altri colloqui
                    print(f"⚠️ Errore nel recupero analisi per colloquio {colloquio_id}: {str(e)}")
                    analisi = None
                
                # ✅ Verifica che ci sia effettivamente un'analisi
                if analisi:
                    # Se è una lista, prendi la prima
                    if isinstance(analisi, list) and len(analisi) > 0:
                        analisi = analisi[0]
                    
                    # Estrai dati SOAP se disponibili
                    soap_data = {}
                    if isinstance(analisi, dict):
                        soap_raw = analisi.get('analisi_soap') or analisi.get('soap_analysis')
                        if isinstance(soap_raw, str):
                            try:
                                import json
                                soap_data = json.loads(soap_raw)
                            except:
                                pass
                        elif isinstance(soap_raw, dict):
                            soap_data = soap_raw
                    
                    # Estrai codici ICD se disponibili
                    codici_icd = []
                    if isinstance(analisi, dict):
                        codici_raw = analisi.get('codici_icd')
                        if isinstance(codici_raw, str):
                            try:
                                import json
                                codici_icd = json.loads(codici_raw)
                            except:
                                pass
                        elif isinstance(codici_raw, list):
                            codici_icd = codici_raw
                    
                    _testo = (
                        colloquio.get('testo_colloquio')
                        or colloquio.get('testo_colloquio_pulito')
                        or colloquio.get('testo_colloquio_grezzo')
                        or ''
                    )
                    storia_dettagliata.append({
                        'id': colloquio_id,
                        'data': colloquio.get('data_colloquio', ''),
                        # 5000 char/colloquio × 10 ≈ 50k char: compatibile con contesti lunghi (es. Gemma 4 256K)
                        'testo_completo': (_testo or '')[:5000],
                        'soap': soap_data,
                        'codici_icd': codici_icd
                    })
            
            # Genera sintesi evolutiva DETTAGLIATA
            if len(storia_dettagliata) == 0:
                sintesi = "PRIMO COLLOQUIO - Nessuna storia precedente disponibile"
                primo_colloquio = True
            else:
                primo_colloquio = False
                sintesi = f"**STORIA CLINICA EVOLUTIVA - {len(storia_dettagliata)} colloqui precedenti analizzati:**\n\n"
                
                for idx, item in enumerate(storia_dettagliata, 1):
                    data = item.get('data', 'N/D')
                    testo = item.get('testo_completo', '')
                    soap = item.get('soap', {})
                    codici = item.get('codici_icd', [])
                    
                    sintesi += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    sintesi += f"**COLLOQUIO {idx} - Data: {data}**\n"
                    sintesi += f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    
                    # Testo completo del colloquio (più lungo)
                    if testo:
                        sintesi += f"**Testo colloquio completo:**\n{testo}\n\n"
                    
                    # Dettagli SOAP completi
                    if soap:
                        # Subjective
                        subjective = soap.get('subjective', {})
                        if subjective:
                            sintomi = subjective.get('descrizione_sintomi', '')
                            storia = subjective.get('storia_clinica', '')
                            if sintomi:
                                sintesi += f"**Sintomi riferiti:** {sintomi}\n"
                            if storia:
                                sintesi += f"**Storia clinica:** {storia[:400]}\n"
                        
                        # Assessment - CRITICO per confronto evolutivo
                        assessment = soap.get('assessment', {})
                        if assessment:
                            vah = assessment.get('vah') or assessment.get('vas_medio', 'N/D')  # PHS (salute percepita)
                            vas = vah  # Mantenuto per compatibilità
                            priorita = assessment.get('priorita_clinica', 'N/D')
                            ipotesi = assessment.get('ipotesi_diagnostiche', [])
                            trend = assessment.get('trend_evolutivo', '')
                            
                            # 🆕 Gestione osservazioni specifiche vs generiche
                            osservazioni_specifiche = assessment.get('osservazioni_specifiche', [])
                            osservazioni_generiche = assessment.get('osservazioni_generiche', [])
                            
                            # Fallback per compatibilità retroattiva (formato vecchio)
                            if not osservazioni_specifiche and not osservazioni_generiche:
                                osservazioni = assessment.get('osservazioni_chiave', '')
                                if osservazioni:
                                    if isinstance(osservazioni, str):
                                        osservazioni_specifiche = [osservazioni]
                                    elif isinstance(osservazioni, list):
                                        osservazioni_specifiche = osservazioni
                            
                            sintesi += f"**VAS medio:** {vas}/10\n"
                            sintesi += f"**Priorità clinica:** {priorita}\n"
                            if trend:
                                sintesi += f"**Trend evolutivo:** {trend}\n"
                            if ipotesi:
                                if isinstance(ipotesi, list):
                                    sintesi += f"**Ipotesi diagnostiche:** {', '.join(ipotesi[:3])}\n"
                                else:
                                    sintesi += f"**Ipotesi diagnostiche:** {ipotesi}\n"
                            
                            # 🆕 Mostra osservazioni specifiche (prioritarie)
                            if osservazioni_specifiche:
                                sintesi += f"\n**Osservazioni specifiche:**\n"
                                for obs in osservazioni_specifiche[:5]:  # Limita a 5
                                    if isinstance(obs, str) and obs.strip():
                                        sintesi += f"- {obs[:200]}\n"  # Limita lunghezza
                            
                            # 🆕 Mostra osservazioni generiche (secondarie, limitate)
                            if osservazioni_generiche:
                                sintesi += f"\n**Note generali:**\n"
                                for obs in osservazioni_generiche[:3]:  # Limita a 3 generiche
                                    if isinstance(obs, str) and obs.strip():
                                        sintesi += f"- {obs[:150]}\n"  # Limita lunghezza generiche
                        
                        # Objective
                        objective = soap.get('objective', {})
                        if objective:
                            limitazioni = objective.get('limitazioni_funzionali', '')
                            segni = objective.get('segni_clinici', '')
                            if limitazioni:
                                sintesi += f"**Limitazioni funzionali:** {limitazioni[:300]}\n"
                            if segni:
                                sintesi += f"**Segni clinici:** {segni[:300]}\n"
                        
                        # Plan
                        plan = soap.get('plan', {})
                        if plan:
                            raccomandazioni = plan.get('raccomandazioni_immediate', [])
                            if raccomandazioni:
                                if isinstance(raccomandazioni, list):
                                    sintesi += f"**Raccomandazioni:** {', '.join(raccomandazioni[:3])}\n"
                    
                    # Codici ICD - IMPORTANTE per confronto evolutivo
                    if codici and isinstance(codici, list):
                        codici_validi = []
                        for codice in codici:
                            if isinstance(codice, dict):
                                cod = codice.get('codice_icd11') or codice.get('codice', '')
                                cond = codice.get('condizione', '')
                                vas_cod = codice.get('vas_condizione', '')
                                if cod and cod != 'N/A':
                                    codici_validi.append(f"{cod} ({cond})" + (f" - VAS: {vas_cod}" if vas_cod else ""))
                        
                        if codici_validi:
                            sintesi += f"**Codici ICD/ICF:** {', '.join(codici_validi[:5])}\n"
                    
                    sintesi += "\n"
            
            return {
                'primo_colloquio': primo_colloquio,
                'sintesi_evolutiva': sintesi,
                'colloqui_precedenti': storia_dettagliata
            }
            
        except Exception as e:
            # ✅ Mostra errore all'utente invece di nasconderlo
            error_msg = f"⚠️ Errore nella generazione storia clinica: {str(e)}"
            print(error_msg)
            import traceback
            traceback.print_exc()
            # ✅ Mostra anche a Streamlit per debug
            st.error(f"❌ Errore nel recupero della storia clinica: {str(e)}")
            with st.expander("🔍 Dettagli errore (debug)"):
                st_code_safe(traceback.format_exc())
            return {
                'primo_colloquio': True,
                'sintesi_evolutiva': f"Errore nel recupero storia clinica: {str(e)}",
                'colloqui_precedenti': []
            }

    def genera_sintesi_evolutiva_paziente(self, paziente_id, api_key):
        """
        Genera una sintesi evolutiva della storia clinica del paziente
        combinando tutti i colloqui e analisi precedenti
        """
        if not self.GEMINI_AVAILABLE or not api_key:
            return None
        
        # Placeholder - implementazione completa richiederebbe accesso a tutti i modelli
        return {
            "timeline_sintomi": [],
            "problemi_attivi": ["Analisi evolutiva non disponibile"],
            "evoluzione_generale": "Implementazione in sviluppo"
        }

    def _salva_trigger_points_da_soap(self, paziente_id, soap_analysis, tart_model, operatore_id=None, colloquio_id=None, data_rilevazione=None):
        """
        Persiste objective.trigger_points in tart_rilevazioni con colloquio_id e data seduta
        (stesso colloquio e data usati per le disfunzioni somatiche).
        """
        if not soap_analysis or not tart_model:
            return 0
        if isinstance(soap_analysis, str):
            try:
                soap_analysis = json.loads(soap_analysis)
            except Exception:
                return 0
        objective = soap_analysis.get("objective", soap_analysis.get("obiettivo", {}))
        if isinstance(objective, str):
            try:
                objective = json.loads(objective)
            except Exception:
                objective = {}
        if not isinstance(objective, dict):
            return 0
        tps = objective.get("trigger_points") or []
        if isinstance(tps, str):
            try:
                tps = json.loads(tps)
            except Exception:
                tps = []
        if not isinstance(tps, list) or not tps:
            return 0
        n = 0
        for tp in tps:
            if not isinstance(tp, dict):
                continue
            nodo = (tp.get("nodo_specifico") or tp.get("nodo") or "").strip()
            if not nodo:
                continue
            modulo = (tp.get("modulo") or "").strip()
            if not modulo:
                regione = (tp.get("regione") or "").strip()
                if regione:
                    try:
                        modulo = self._determina_modulo_da_regione(regione)
                    except Exception:
                        modulo = ""
                if not modulo:
                    try:
                        modulo = self._determina_modulo_da_nodo(nodo)
                    except Exception:
                        modulo = ""
            if not modulo:
                continue
            try:
                intensita = tp.get("intensita_dolore")
                if intensita is None:
                    intensita = 5.0
                else:
                    intensita = float(intensita)
                intensita = max(0.0, min(10.0, intensita))
            except (TypeError, ValueError):
                intensita = 5.0
            avl = tp.get("attivo_vs_latente") or "Latente"
            if isinstance(avl, str):
                avl = avl.strip()
                if avl.lower() not in ("attivo", "latente"):
                    avl = "Latente"
                else:
                    avl = "Attivo" if avl.lower() == "attivo" else "Latente"
            else:
                avl = "Latente"
            twitch = tp.get("risposta_twitch")
            if twitch and isinstance(twitch, str):
                tl = twitch.strip().lower()
                if "presente" in tl:
                    twitch = "Presente"
                elif "assente" in tl:
                    twitch = "Assente"
                else:
                    twitch = None
            else:
                twitch = None
            note_extra = (tp.get("note") or "").strip()
            base = "Riconosciuto automaticamente dalla Sezione O (SOAP colloquio)"
            note_full = f"{base}. {note_extra}" if note_extra else base
            try:
                tart_model.salva_trigger_point(
                    paziente_id=paziente_id,
                    nodo=nodo,
                    modulo=modulo,
                    intensita_dolore=intensita,
                    dolore_riferito=(tp.get("dolore_riferito") or "").strip() or None,
                    pattern_riferimento=(tp.get("pattern_riferimento") or "").strip() or None,
                    attivo_vs_latente=avl,
                    risposta_twitch=twitch,
                    pressione_soglia=None,
                    note=note_full,
                    operatore_id=operatore_id,
                    dati_aggiuntivi=None,
                    colloquio_id=colloquio_id,
                    data_rilevazione=data_rilevazione,
                    stato_rilevazione="🤖 Automatica",
                )
                n += 1
            except Exception as e:
                logger.error(f"Errore salvataggio trigger point {nodo}: {e}")
        return n

    def salva_dati_anatomici_tart(self, paziente_id, soap_analysis, codici_icd, tart_model, operatore_id=None, testo_originale=None, tipo_rilevazione="PTF,Disfunzione_Somatica,Trigger_Point", api_key=None, colloquio_id=None):
        """
        Salva i dati anatomici riconosciuti da Gemini nella tabella TART (Disfunzione Somatica da Sezione O).
        Usa la data del colloquio (data_colloquio) come data_rilevazione per analisi predittiva su più sedute.
        """
        try:
            user_id = None
            try:
                user_id = st.session_state.get('user', {}).get('user_id')
            except Exception:
                pass
            # Data di rilevazione = data colloquio (seduta), per analisi predittiva su più sedute
            data_rilevazione = None
            if colloquio_id and self.colloquio_model:
                try:
                    colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                    if colloquio and colloquio.get('data_colloquio'):
                        dc = colloquio['data_colloquio']
                        if isinstance(dc, str):
                            dc = dc.strip()
                            if len(dc) >= 10:
                                data_rilevazione = dc[:10] + ' 00:00:00' if len(dc) <= 10 else dc[:19]
                            else:
                                data_rilevazione = None
                        elif hasattr(dc, 'strftime'):
                            data_rilevazione = dc.strftime('%Y-%m-%d %H:%M:%S')
                        else:
                            data_rilevazione = str(dc)[:19] if dc else None
                except Exception:
                    pass
            tipi_sel = [
                t.strip()
                for t in (tipo_rilevazione or "").replace(" ", "").split(",")
                if t.strip()
            ]
            if not tipi_sel:
                tipi_sel = ["PTF", "Disfunzione_Somatica", "Trigger_Point"]
            acquisisci_ds_ptf = "Disfunzione_Somatica" in tipi_sel or "PTF" in tipi_sel
            dati_da_soap_json = (
                self._dati_anatomici_da_objective_disfunzioni(soap_analysis)
                if acquisisci_ds_ptf and "Disfunzione_Somatica" in tipi_sel
                else []
            )
            prefer_soap_o = True
            skip_master_scan = True
            try:
                from core.config import Config

                prefer_soap_o = getattr(Config, "TART_PREFER_SOAP_OBJECTIVE", True)
                skip_master_scan = getattr(Config, "TART_SKIP_MASTER_TEXT_SCAN", True)
            except Exception:
                pass
            dati_da_testo: list = []
            if acquisisci_ds_ptf and not (prefer_soap_o and dati_da_soap_json) and not skip_master_scan:
                dati_da_testo = self._estrai_dati_anatomici_da_soap(
                    soap_analysis,
                    codici_icd,
                    testo_originale=testo_originale,
                    api_key=api_key,
                    tipo_rilevazione=tipo_rilevazione,
                    user_id=user_id,
                    tart_model=tart_model,
                )
            dati_anatomici = self._merge_estratti_anatomici(dati_da_testo, dati_da_soap_json)
            nodi_salvati = 0
            for nodo_dato in dati_anatomici:
                try:
                    if tart_model is None:
                        continue
                    valore_tart_globale = nodo_dato.get('valore_tart', 0)
                    if isinstance(valore_tart_globale, (int, float)):
                        valore_tart_globale = max(0, min(3, int(round(valore_tart_globale))))
                    else:
                        valore_tart_globale = 0
                    if valore_tart_globale == 0:
                        ta0 = str(nodo_dato.get("tipo_attivazione") or "")
                        # Griglia terapista esplicita (0–3) o DS già in SOAP JSON: non forzare default 2
                        if ta0 not in ("valori_scanditi", "soap_objective_ds"):
                            valore_tart_globale = 2
                    rilevazione_esistente = None
                    if colloquio_id:
                        with tart_model.db.get_connection() as conn:
                            cursor = conn.cursor()
                            cursor.execute('''
                                SELECT id, tipo_rilevazione, tipo_attivazione
                                FROM tart_rilevazioni
                                WHERE paziente_id = ? AND colloquio_id = ? AND nodo = ? AND modulo = ?
                                ORDER BY data_rilevazione DESC LIMIT 1
                            ''', (paziente_id, colloquio_id, nodo_dato['nodo'], nodo_dato['modulo']))
                            result = cursor.fetchone()
                            if result:
                                rilevazione_esistente = {'id': result[0], 'tipo_rilevazione': result[1], 'tipo_attivazione': result[2] if len(result) > 2 else None}
                    tart_model.salva_rilevazione_tart(
                        paziente_id=paziente_id, nodo=nodo_dato['nodo'], modulo=nodo_dato['modulo'],
                        tart_measurements=valore_tart_globale,
                        note=f"Riconosciuto automaticamente dalla Sezione O - {nodo_dato['motivazione']}",
                        operatore_id=operatore_id, tipo_rilevazione="Disfunzione_Somatica",
                        misurazione_numero=None, colloquio_id=colloquio_id,
                        data_rilevazione=data_rilevazione
                    )
                    nodi_salvati += 1
                except Exception as e:
                    logger.error(f"Errore salvataggio nodo {nodo_dato.get('nodo', '?')}: {e}")
            # Allinea `objective.disfunzioni_somatiche` alle voci estratte per TART (stesso estratto della metrica «DS — referto SOAP Obiettivo»)
            if dati_anatomici and isinstance(soap_analysis, dict):
                try:
                    obj = soap_analysis.get("objective") or soap_analysis.get("obiettivo")
                    if isinstance(obj, str):
                        try:
                            obj = json.loads(obj)
                        except (json.JSONDecodeError, TypeError):
                            obj = {}
                    if not isinstance(obj, dict):
                        obj = {}
                    soap_analysis["objective"] = obj
                    existing = obj.get("disfunzioni_somatiche")
                    if isinstance(existing, str):
                        try:
                            existing = json.loads(existing)
                        except (json.JSONDecodeError, TypeError):
                            existing = []
                    if not isinstance(existing, list):
                        existing = []
                    existing_ds = [x for x in existing if isinstance(x, dict)]
                    nuovi = []
                    for d in dati_anatomici:
                        if not isinstance(d, dict):
                            continue
                        row_ds = self._dato_anatomico_estratto_a_dict_disfunzione_soap(d)
                        if row_ds:
                            nuovi.append(row_ds)
                    merged = self._merge_disfunzioni_soap_senza_duplicati(
                        existing_ds, nuovi, self.master_anatomia_df
                    )
                    if len(merged) > len(existing_ds):
                        obj["disfunzioni_somatiche"] = merged
                except Exception as e:
                    logger.debug("Merge disfunzioni SOAP post-estrazione TART: %s", e)
            # Trigger points dalla SOAP (objective.trigger_points) con stesso colloquio_id / data seduta
            if "Trigger_Point" in tipi_sel and tart_model and soap_analysis:
                try:
                    tp_salvati = self._salva_trigger_points_da_soap(
                        paziente_id=paziente_id,
                        soap_analysis=soap_analysis,
                        tart_model=tart_model,
                        operatore_id=operatore_id,
                        colloquio_id=colloquio_id,
                        data_rilevazione=data_rilevazione,
                    )
                    nodi_salvati += tp_salvati
                except Exception as e:
                    logger.error(f"Errore salvataggio trigger points da SOAP: {e}")
            # Arricchimento automatico: termini nuovi in Sezione O → solo se in master si aggiunge al dizionario (nessuna revisione manuale)
            if tart_model and hasattr(tart_model, 'aggiungi_termine_dizionario'):
                try:
                    testo_sezione_o = self._estrai_testo_sezione_o(soap_analysis) or testo_originale or ""
                    if isinstance(testo_sezione_o, str) and testo_sezione_o.strip():
                        termini_nuovi = self._estrai_termini_nuovi_da_testo(testo_sezione_o.strip(), tart_model)
                        for item in termini_nuovi:
                            term = (item.get('termine') or '').strip()
                            if not term:
                                continue
                            nodo_trovato, bilaterale = self._trova_nodo_master_per_termine(term)
                            if nodo_trovato:
                                try:
                                    tart_model.aggiungi_termine_dizionario(term, nodo_trovato, bilaterale=bilaterale)
                                    logger.info(f"Dizionario arricchito in automatico: «{term}» → {nodo_trovato}")
                                except Exception as e:
                                    logger.debug(f"Aggiunta automatica «{term}»: {e}")
                except Exception as e:
                    logger.debug(f"Arricchimento automatico dizionario: {e}")
            return nodi_salvati
        except Exception as e:
            logger.error(f"Errore nel salvataggio dati TART: {e}")
            return 0

    @staticmethod
    def _fragments_testo_o_estrazione(objective: dict) -> list:
        """Blocchi di testo O usati per TART/DS (include `osservazioni_esame` se liste)."""
        if not isinstance(objective, dict):
            return []
        parts = []
        for key in (
            "segni_clinici",
            "limitazioni_funzionali",
            "esame_obiettivo",
            "osservazioni_obj",
        ):
            v = objective.get(key)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
        oxe = objective.get("osservazioni_esame")
        if isinstance(oxe, list):
            lines = [str(x).strip() for x in oxe if str(x).strip()]
            if lines:
                parts.append("\n".join(lines))
        elif isinstance(oxe, str) and oxe.strip():
            parts.append(oxe.strip())
        return parts

    def _estrai_testo_sezione_o(self, soap_analysis):
        """Estrae il testo della Sezione O (obiettivo) per matching anatomico e dizionario."""
        if not soap_analysis:
            return ""
        objective = soap_analysis.get("objective", soap_analysis.get("obiettivo", {}))
        if isinstance(objective, str):
            try:
                objective = json.loads(objective)
            except (json.JSONDecodeError, TypeError):
                objective = {}
        if not isinstance(objective, dict):
            return ""
        parts = list(self._fragments_testo_o_estrazione(objective))
        ds_list = objective.get("disfunzioni_somatiche")
        if isinstance(ds_list, list) and ds_list:
            for ds in ds_list[:30]:
                if not isinstance(ds, dict):
                    continue
                frag = (
                    ds.get("descrizione")
                    or ds.get("note")
                    or ds.get("nodo_specifico")
                    or ds.get("nodo")
                    or ds.get("regione")
                )
                if isinstance(frag, str) and frag.strip():
                    parts.append(frag.strip())
        return "\n".join(parts) if parts else ""

    def _dato_anatomico_estratto_a_dict_disfunzione_soap(self, nodo_dato: dict):
        """Converte un elemento di `_estrai_dati_anatomici_da_soap` in voce `objective.disfunzioni_somatiche` (metriche DS)."""
        nodo_raw = str(nodo_dato.get("nodo") or "").strip()
        dfm = getattr(self, "master_anatomia_df", None)
        if dfm is not None and not getattr(dfm, "empty", True):
            nodo = risolvi_nome_nodo_master_solo_voce_tabella(nodo_raw, dfm)
            if not nodo:
                return None
        else:
            nodo = nodo_raw or "N/A"
            if not nodo or nodo.upper() in ("N/A", "—", "-"):
                return None
        modulo = str(nodo_dato.get("modulo") or "").strip() or "—"
        try:
            vt = int(round(float(nodo_dato.get("valore_tart") or 0)))
        except (TypeError, ValueError):
            vt = 0
        vt = max(0, min(3, vt))
        tipo_act = str(nodo_dato.get("tipo_attivazione") or "").strip()
        mot = str(nodo_dato.get("motivazione") or "").strip()
        note = mot[:900] if mot else ""
        if not note:
            dist = modulo if modulo and modulo != "—" else nodo
            note = f"{dist}: TART {vt}"[:900] if vt else str(dist)[:900]
        # Gravità unica su **T** (0–3); A/R/Tenderness = 0 salvo dettatura analitica esplicita nel colloquio.
        # Evita la codifica errata T=A=R=Tenderness=g → somma 4×g (es. 4/12 con g=1).
        return {
            "nodo_specifico": nodo,
            "nodo": nodo,
            "regione": modulo,
            "modulo": modulo,
            "tessuto": "—",
            "tart": {"T": vt, "A": 0, "R": 0, "Tenderness": 0},
            "note": note,
            "stato_rilevazione": "🤖 Automatica",
        }

    def _merge_disfunzioni_soap_senza_duplicati(
        self, existing: list, nuove: list, master_df=None
    ) -> list:
        """
        Deduplica per **solo nome nodo** (nodo_specifico / nodo): la stessa DS non può comparire due volte
        solo perché `regione` vs `modulo` differiscono. Unifica etichetta (preferenza «Modulo …») e T massimo.

        Le voci **già in objective** (existing) non vengono filtrate sulla tabella master: etichette diverse/rumose
        restano visibili al clinico. Il filtro `_keep_master` si applica solo alle voci **nuove** dalla radice JSON
        (`disfunzioni_somatiche` root), per ridurre prosa estratta come DS.
        """
        dfm = master_df
        if dfm is None:
            dfm = getattr(self, "master_anatomia_df", None)

        def _keep_master(item: dict) -> bool:
            if not isinstance(item, dict):
                return False
            n = str(item.get("nodo_specifico") or item.get("nodo") or "").strip()
            return nodo_specifico_e_voce_master_tabella(n, dfm)

        existing = [x for x in (existing or []) if isinstance(x, dict)]
        nuove = [x for x in (nuove or []) if _keep_master(x)]

        def _nodo_key(x: dict) -> str:
            return str(x.get("nodo_specifico") or x.get("nodo") or "").strip().lower()

        def _label_mr(x: dict) -> str:
            return str(x.get("modulo_ptf") or x.get("modulo") or x.get("regione") or "").strip()

        by_nodo: dict = {}
        order: list = []
        orphans: list = []

        def _ingest(item: dict) -> None:
            if not isinstance(item, dict):
                return
            k = _nodo_key(item)
            if not k:
                orphans.append(dict(item))
                return
            if k not in by_nodo:
                row = dict(item)
                lm = _prefer_modulo_display_merge(_label_mr(row), "")
                if lm:
                    row["regione"] = lm
                    row["modulo"] = lm
                by_nodo[k] = row
                order.append(k)
                return
            cur = by_nodo[k]
            t_cur = _ds_entry_tart_t(cur)
            t_new = _ds_entry_tart_t(item)
            if t_new > t_cur and isinstance(item.get("tart"), dict):
                cur["tart"] = dict(item["tart"])
            elif t_new > t_cur:
                cur["tart"] = {"T": t_new, "A": 0, "R": 0, "Tenderness": 0}
            lm = _prefer_modulo_display_merge(_label_mr(cur), _label_mr(item))
            if lm:
                cur["regione"] = lm
                cur["modulo"] = lm
            n0 = str(cur.get("note") or "").strip()
            n1 = str(item.get("note") or "").strip()
            if n1 and n1 not in n0:
                cur["note"] = f"{n0} | {n1}".strip(" |")[:900] if n0 else n1[:900]

        for x in existing or []:
            _ingest(x)
        for x in nuove or []:
            _ingest(x)
        out = [by_nodo[k] for k in order]
        out.extend(orphans)
        return out

    def _estrai_termini_nuovi_da_testo(self, testo_sezione_o, tart_model):
        """
        Estrae parole e bigrammi dal testo della Sezione O che non sono nel dizionario (statico + custom).
        Restituisce lista di {'termine': str, 'occorrenze': int} per sottoporre a revisione e arricchire il dizionario.
        """
        import re
        if not testo_sezione_o or not isinstance(testo_sezione_o, str):
            return []
        custom_bilaterali = {}
        custom_unilaterali = {}
        if tart_model and hasattr(tart_model, 'get_termini_dizionario_custom'):
            try:
                custom = tart_model.get_termini_dizionario_custom()
                custom_bilaterali = custom.get('bilaterali') or {}
                custom_unilaterali = custom.get('unilaterali') or {}
            except Exception:
                pass
        termini_noti = (
            set(TERMINI_BILATERALI_PREDEF)
            | set(TERMINI_UNILATERALI_PREDEF)
            | set((custom_bilaterali or {}).keys())
            | set((custom_unilaterali or {}).keys())
        )
        stopwords = {'il', 'la', 'le', 'lo', 'i', 'gli', 'un', 'una', 'uno', 'di', 'da', 'in', 'su', 'per', 'con', 'tra', 'fra', 'del', 'della', 'dei', 'delle', 'dal', 'dai', 'dallo', 'nel', 'nella', 'sul', 'sulla', 'che', 'non', 'sono', 'come', 'anche', 'più', 'molto', 'quando', 'dove', 'quindi', 'questo', 'questa', 'questi', 'queste', 'quello', 'quella', 'che', 'alla', 'alle', 'sulla', 'sulle', 'dal', 'dai', 'e', 'ed', 'o', 'ma', 'se', 'né', 'sia', 'siano', 'essere', 'stato', 'stata', 'a', 'ad', 'al', 'all', 'alla', 'dall', 'dalla', 'nell', 'nella', 'sull', 'sulla', 'ci', 'si', 'ne', 'vi', 'mi', 'ti', 'ci', 'vi', 'lo', 'la', 'li', 'le', 'gli', 'ref', 'riferisce', 'paziente', 'riferisce', 'come', 'etc'}
        testo = (testo_sezione_o or '').lower()
        parole = re.findall(r"[a-zàèéìòùäöüß]+(?:'[a-z]+)?", testo)
        candidati = {}
        for p in parole:
            if len(p) < 2 or p in termini_noti or p in stopwords:
                continue
            candidati[p] = candidati.get(p, 0) + 1
        for i in range(len(parole) - 1):
            bigram = f"{parole[i]} {parole[i+1]}"
            if bigram in termini_noti or len(bigram) < 4:
                continue
            if parole[i] in stopwords or parole[i+1] in stopwords:
                continue
            candidati[bigram] = candidati.get(bigram, 0) + 1
        return [{'termine': t, 'occorrenze': c} for t, c in sorted(candidati.items(), key=lambda x: -x[1])[:30]]

    def _trova_nodo_master_per_termine(self, termine):
        """
        Cerca nella tabella master un nodo che corrisponda al termine (per arricchimento automatico).
        Restituisce (nodo_base, bilaterale) o (None, None) se nessun match sufficiente.
        """
        if not termine or not isinstance(termine, str) or len(termine.strip()) < 2:
            return None, None
        if self.master_anatomia_df is None or len(self.master_anatomia_df) == 0:
            return None, None
        if termine_singolo_troppo_generico_estrazione(termine):
            return None, None
        try:
            import pandas as pd
            t = termine.strip().lower()
            col_nome = 'Nome_Nodo'
            col_lat = 'Lateralita'
            if col_nome not in self.master_anatomia_df.columns:
                return None, None
            # Match per token interi nel Nome_Nodo (no sottostringa «capo»→«scapola», «tendine»→«tendineo»)
            def _ok_nome(val) -> bool:
                return termine_allineato_a_tokens_nome_master(termine, str(val))

            def _ok_reg(val) -> bool:
                return termine_allineato_a_tokens_nome_master(termine, str(val))

            col_nome_series = self.master_anatomia_df[col_nome].astype(str)
            mask = col_nome_series.map(_ok_nome)
            match = self.master_anatomia_df[mask]
            if match.empty:
                if 'Regione_Anatomica' in self.master_anatomia_df.columns:
                    reg_series = self.master_anatomia_df['Regione_Anatomica'].astype(str)
                    mask_reg = reg_series.map(_ok_reg)
                    match = self.master_anatomia_df[mask_reg]
                if match.empty:
                    return None, None
            # Token singolo con troppe righe master (es. «tendineo» → occhio, tricipite, …): non arricchire in automatico
            if len(match) > 6 and len(_tokenizza_label_anatomico(t)) == 1:
                return None, None
            # Preferisci nome identico al termine, poi il nome più corto (più specifico del primo match casuale)
            def _sort_tuple(row):
                nome_c = str(row.get(col_nome, '')).strip().lower()
                nome_b = re.sub(r"\s*(?:dx|sn)\s*$", "", nome_c, flags=re.IGNORECASE).strip()
                ex = 0 if nome_b == t else 1
                return (ex, len(nome_c))

            match = match.copy()
            tuples = [_sort_tuple(match.iloc[i]) for i in range(len(match))]
            order = sorted(range(len(tuples)), key=lambda i: tuples[i])
            row = match.iloc[order[0]]
            nome_completo = str(row.get(col_nome, '')).strip()
            lateralita = str(row.get(col_lat, '')).strip() if col_lat in row.index else ''
            # Nodo base senza DX/SN per il dizionario
            nodo_base = nome_completo
            for suf in [' DX', ' SN', 'DX', 'SN']:
                if nodo_base.upper().endswith(suf.upper()):
                    nodo_base = nodo_base[:-len(suf)].strip()
                    break
            bilaterale = lateralita not in ('', 'Centrale') and ('DX' in lateralita or 'SN' in lateralita or lateralita in ('DX', 'SN'))
            return nodo_base or nome_completo, bilaterale
        except Exception as e:
            logger.debug(f"Match master per termine '{termine}': {e}")
            return None, None

    def _estrai_con_gemini_e_master(self, testo_analisi, api_key, tipo_rilevazione=None):
        """Estrazione con Gemini + campione master (opzionale). Fallback: []."""
        return []

    def _estrai_con_fuzzy_matching(self, testo_analisi, tipo_rilevazione=None):
        """
        Confronto diretto Sezione O ↔ tabella master: ogni nodo della master
        citato nel testo O viene restituito con Nome_Nodo e Modulo ufficiali.
        Così i termini che Gemini ha messo in O vengono subito normalizzati con la master.
        """
        import re
        dati_anatomici = []
        if self.master_anatomia_df is None or len(self.master_anatomia_df) == 0:
            return dati_anatomici
        testo_lower = (testo_analisi or "").lower()
        testo_senza_lat = testo_lower
        for lat in [' dx', ' sn', ' destro', ' sinistro', ' destra', ' sinistra', 'dx', 'sn', 'bilaterale', 'bilateralmente']:
            testo_senza_lat = testo_senza_lat.replace(lat, ' ').strip()
        termini_generici_esclusi = {
            'fascia', 'aponeurosi', 'muscolo', 'tendine', 'legamento', 'capsula',
            'articolazione', 'osso', 'vertebra', 'costola', 'nervo', 'arteria', 'vena'
        }
        for idx, row in self.master_anatomia_df.iterrows():
            nome_nodo = str(row.get('Nome_Nodo', '')).strip()
            if not nome_nodo:
                continue
            nome_norm = str(row.get('Nome_Nodo_Normalizzato', nome_nodo)).lower().strip()
            nome_senza_lat = nome_norm
            for lat in [' dx', ' sn', 'dx', 'sn']:
                nome_senza_lat = nome_senza_lat.replace(lat, '').strip()
            parole_nome = set(nome_senza_lat.split())
            if len(parole_nome) == 1 and parole_nome.intersection(termini_generici_esclusi):
                if not re.search(r'\b' + re.escape(nome_senza_lat) + r'\b', testo_senza_lat, re.IGNORECASE):
                    continue
            else:
                pattern_esatto = r'\b' + re.escape(nome_senza_lat) + r'\b'
                match_esatto = re.search(pattern_esatto, testo_senza_lat, re.IGNORECASE)
                if not match_esatto:
                    if len(nome_senza_lat) > 10 and re.search(re.escape(nome_senza_lat), testo_senza_lat, re.IGNORECASE):
                        pass
                    else:
                        continue
            idx_match = testo_senza_lat.lower().find(nome_senza_lat)
            if idx_match >= 0:
                contesto = testo_senza_lat[max(0, idx_match - 30):min(len(testo_senza_lat), idx_match + len(nome_senza_lat) + 30)]
                esclusioni = ['non', 'nessun', 'assente', 'normale', 'libero', 'sciolto', 'non presente']
                idx_term = contesto.find(nome_senza_lat)
                if idx_term >= 0 and any(contesto.find(ex) >= 0 and abs(contesto.find(ex) - idx_term) < 20 for ex in esclusioni):
                    continue
            span_o = _span_match_in_testo_sezione_o(testo_analisi, nome_senza_lat)
            if span_o is None:
                span_o = _span_match_in_testo_sezione_o(testo_analisi, nome_norm)
            if span_o is None:
                span_o = _span_match_in_testo_sezione_o(testo_analisi, nome_nodo)
            if span_o is None:
                continue
            ok_d, _motiv_ds = contesto_indica_disfunzione_somatica(testo_analisi, span_o[0], span_o[1])
            ta = testo_analisi or ""
            a0, a1 = span_o[0], span_o[1]
            win_local = ta[max(0, a0 - 140): min(len(ta), a1 + 140)]
            # Elenco «Struttura: 1» senza parole tipo "dolore/rigidità": accetta se il grado TART è sulla stessa riga/finestra
            tart_esplicito = bool(
                re.search(r":\s*[0-3]\b|[\t ][0-3]\s*$", win_local, re.MULTILINE)
            )
            if not ok_d and not tart_esplicito:
                continue
            if not ok_d and tart_esplicito:
                _motiv_ds = "grado TART 1–3 esplicito accanto al nodo (elenco valutazione)"
            modulo = row.get('Modulo_Biomeccanico', row.get('Modulo', 'Modulo Generico'))
            # Gravità solo in finestra attorno al match in O (non tutto il colloquio / non sintomi altrove)
            valore_tart = self._calcola_valore_tart_da_sintomi(win_local, nome_senza_lat)
            try:
                valore_tart = max(0, min(3, float(valore_tart)))
            except (ValueError, TypeError):
                valore_tart = 1
            nodo_ha_lat = (' DX' in nome_nodo or ' SN' in nome_nodo or nome_nodo.endswith('DX') or nome_nodo.endswith('SN'))
            if nodo_ha_lat:
                nodo_final = nome_nodo
            else:
                idx_nodo = testo_lower.find(nome_senza_lat)
                if idx_nodo >= 0:
                    ctx = testo_lower[max(0, idx_nodo - 50):min(len(testo_lower), idx_nodo + len(nome_senza_lat) + 50)]
                    if any(x in ctx for x in [' dx', 'destro', 'destra']):
                        nodo_final = f"{nome_nodo} DX"
                    elif any(x in ctx for x in [' sn', 'sinistro', 'sinistra']):
                        nodo_final = f"{nome_nodo} SN"
                    else:
                        nodo_final = nome_nodo
                else:
                    nodo_final = nome_nodo
            # Non registrare varianti DX/SN (o altre) se non esistono in tabella master (es. solo «L3», mai «L3 SN»).
            dfm = self.master_anatomia_df
            resolved = (
                risolvi_nome_nodo_master_solo_voce_tabella(nodo_final, dfm)
                if dfm is not None
                else None
            )
            if resolved:
                nodo_final = resolved
            else:
                nodo_final = nome_nodo
            dati_anatomici.append({
                'nodo': nodo_final,
                'modulo': str(modulo or "").strip() or "Modulo Generico",
                'valore_tart': valore_tart,
                'motivazione': f"Confronto con tabella master: '{nome_nodo}' — {_motiv_ds}",
                'tipo_attivazione': 'fuzzy_matching'
            })
        by_n = {}
        for d in dati_anatomici:
            nk = str(d.get("nodo") or "").strip().lower()
            if not nk:
                continue
            try:
                v = int(float(d.get("valore_tart") or 0))
            except (TypeError, ValueError):
                v = 0
            if nk not in by_n:
                by_n[nk] = dict(d)
                continue
            cur = by_n[nk]
            try:
                v0 = int(float(cur.get("valore_tart") or 0))
            except (TypeError, ValueError):
                v0 = 0
            if v > v0:
                cur["valore_tart"] = v
            cur["modulo"] = _prefer_modulo_display_merge(str(cur.get("modulo") or ""), str(d.get("modulo") or ""))
        return list(by_n.values())
            
    def _estrai_da_tabella_ptf(self, testo_analisi, tart_model):
        """Estrazione da tabella PTF (55 nodi). Fallback: restituisce [] se tart_model mancante."""
        if not tart_model:
            return []
        try:
            nodi_ptf = getattr(tart_model, 'get_nodi_ptf_standardizzati', lambda: [])()
            if not nodi_ptf:
                return []
            dati = []
            for nodo in nodi_ptf:
                if isinstance(nodo, dict):
                    nome = nodo.get('nome') or nodo.get('nodo') or ''
                else:
                    nome = str(nodo)
                if not nome:
                    continue
                ptf_pat = _re_pattern_termine_dizionario(nome)
                if not ptf_pat or re.search(ptf_pat, testo_analisi, re.IGNORECASE) is None:
                    continue
                any_ok = False
                for m in re.finditer(ptf_pat, testo_analisi, re.IGNORECASE):
                    a0, a1 = m.start(), m.end()
                    ok_d = contesto_indica_disfunzione_somatica(testo_analisi, a0, a1)[0]
                    win_ptf = testo_analisi[max(0, a0 - 100): min(len(testo_analisi), a1 + 100)]
                    tart_e = bool(re.search(r":\s*[0-3]\b|[\t ][0-3]\s*$", win_ptf, re.MULTILINE))
                    if ok_d or tart_e:
                        any_ok = True
                        break
                if not any_ok:
                    continue
                modulo = getattr(self, '_determina_modulo_da_nodo', lambda n: 'Modulo Generico')(nome)
                valore = getattr(self, '_calcola_valore_tart_da_sintomi', lambda t, _: 1)(testo_analisi, nome)
                dati.append({'nodo': nome, 'modulo': modulo, 'valore_tart': valore, 'motivazione': f'Nodo PTF: {nome}', 'tipo_attivazione': 'nodo_specifico'})
            return dati
        except Exception:
            return []

    def _estrai_da_tabelle_premium(self, testo_analisi, user_id):
        """Stub: estrazione tabelle premium (solo se feature flag attivo)."""
        return []

    @staticmethod
    def _normalizza_sinonimi_vocabolario_sezione_o(testo: str) -> str:
        """Allinea termini ricorrenti nel testo O ai `Nome_Nodo` della tabella master / moduli PTF."""
        if not (testo or "").strip():
            return testo or ""
        t = testo
        subs = [
            (r"(?i)fascia\s+plantare", "Aponeurosi plantare"),
            (r"(?i)capsula\s+glenomerale", "Capsula articolare gleno-omerale"),
            (r"(?i)fascia\s+toracica", "Fascia endotoracica"),
        ]
        for pat, repl in subs:
            t = re.sub(pat, repl, t)
        return t

    @staticmethod
    def _priorita_fonte_estrazione(tipo):
        order = {
            "valori_scanditi": 1,
            "trascrizione_libera": 2,
            "fuzzy_matching": 3,
            "soap_objective_ds": 4,
            "nodo_specifico": 5,
        }
        return order.get(tipo or "", 50)

    @staticmethod
    def _valore_tart_intero_da_voce_ds_soap(ds: dict) -> int:
        """Gravità 0–3 da una voce `objective.disfunzioni_somatiche`.

        Preferenza: max tra componenti T/A/R/Tenderness (non solo T — altrimenti
        una DS con R=2/A=0 finisce a 0 e sparisce da PTF/Valutazione DS).
        """
        if not isinstance(ds, dict):
            return 0
        tart = ds.get("tart")
        if isinstance(tart, dict):
            vals: list[int] = []
            for key in ("T", "t", "A", "a", "R", "r", "Tenderness", "tenderness"):
                if key not in tart:
                    continue
                try:
                    vals.append(max(0, min(3, int(round(float(tart.get(key) or 0))))))
                except (TypeError, ValueError):
                    continue
            if vals:
                return max(vals)
        for key in ("sdss_score", "gravita", "gravita_tart", "intensita", "valore_tart"):
            if ds.get(key) is None:
                continue
            try:
                g = float(ds[key])
                if 0 <= g <= 3:
                    return max(0, min(3, int(round(g))))
                if 0 <= g <= 12:
                    return max(0, min(3, int(round(g / 4))))
                return max(0, min(3, int(round(g))))
            except (TypeError, ValueError):
                pass
        return 0

    def _dati_anatomici_da_objective_disfunzioni(self, soap_analysis):
        """
        Converte le DS già presenti in JSON (`objective.disfunzioni_somatiche`) in righe per `tart_rilevazioni`.

        L'estrazione da testo (`_estrai_dati_anatomici_da_soap`) richiede marcatori di disfunzione o gradi TART
        nel testo: se l'AI ha solo riempito l'elenco strutturato, senza questo passaggio il DB resta vuoto.
        """
        out: List[dict] = []
        if not soap_analysis or not isinstance(soap_analysis, dict):
            return out
        objective = soap_analysis.get("objective") or soap_analysis.get("obiettivo")
        if isinstance(objective, str):
            try:
                objective = json.loads(objective)
            except (json.JSONDecodeError, TypeError):
                objective = {}
        if not isinstance(objective, dict):
            return out
        ds_l = objective.get("disfunzioni_somatiche")
        if isinstance(ds_l, str):
            try:
                ds_l = json.loads(ds_l) if ds_l.strip() else []
            except (json.JSONDecodeError, TypeError):
                ds_l = []
        if not isinstance(ds_l, list):
            return out
        dfm = getattr(self, "master_anatomia_df", None)
        for ds in ds_l[:60]:
            if not isinstance(ds, dict):
                continue
            nodo_raw = str(ds.get("nodo_specifico") or ds.get("nodo") or "").strip()
            if not nodo_raw or nodo_raw.upper() in ("N/A", "—", "-"):
                continue
            nodo_off = nodo_raw
            if dfm is not None and not getattr(dfm, "empty", True):
                nodo_off = (risolvi_nome_nodo_master_progressivo(nodo_raw, dfm) or "").strip()
                if not nodo_off or not nodo_specifico_e_voce_master_tabella(nodo_off, dfm):
                    continue
            mod = str(
                ds.get("modulo_ptf") or ds.get("modulo_PTF") or ds.get("modulo") or ""
            ).strip()
            if not mod:
                try:
                    mod = self._determina_modulo_da_nodo(nodo_off)
                except Exception:
                    mod = "Modulo Generico"
            if not mod or mod == "—":
                mod = "Modulo Generico"
            vt = self._valore_tart_intero_da_voce_ds_soap(ds)
            note_hint = str(ds.get("note") or "").strip()[:220]
            mot = "Elenco disfunzioni SOAP (Obiettivo)"
            if note_hint:
                mot = f"{mot}: {note_hint}"
            out.append(
                {
                    "nodo": nodo_off,
                    "modulo": mod,
                    "valore_tart": vt,
                    "motivazione": mot[:900],
                    "tipo_attivazione": "soap_objective_ds",
                }
            )
        return out

    def _merge_estratti_anatomici(self, *liste):
        """
        Unisce batch da più estrattori; dedup per **nodo** (stesso nome anatomico = una riga).
        Modulo: preferenza label «Modulo …» vs regione generica; valore_tart = max in pareggio.
        """
        best = {}

        def _nkey(d: dict) -> str:
            return str(d.get("nodo") or "").strip().lower()

        def _mod(d: dict) -> str:
            return str(d.get("modulo") or "").strip() or "Modulo Generico"

        def _vt(d: dict) -> int:
            try:
                return int(d.get("valore_tart") or 0)
            except (TypeError, ValueError):
                return 0

        for batch in liste:
            if not batch:
                continue
            for d in batch:
                if not isinstance(d, dict) or "nodo" not in d:
                    continue
                nk = _nkey(d)
                if not nk:
                    continue
                d = dict(d)
                if not str(d.get("modulo") or "").strip():
                    d["modulo"] = "Modulo Generico"
                p = self._priorita_fonte_estrazione(d.get("tipo_attivazione", ""))
                if nk not in best:
                    best[nk] = (p, d)
                    continue
                p0, d0 = best[nk]
                p1 = p
                d1 = d
                if p1 < p0:
                    d1["modulo"] = _prefer_modulo_display_merge(_mod(d0), _mod(d1))
                    best[nk] = (p1, d1)
                elif p1 == p0:
                    v0, v1 = _vt(d0), _vt(d1)
                    if v1 > v0:
                        d1["modulo"] = _prefer_modulo_display_merge(_mod(d0), _mod(d1))
                        best[nk] = (p1, d1)
                    elif v1 == v0:
                        d0 = dict(d0)
                        d0["modulo"] = _prefer_modulo_display_merge(_mod(d0), _mod(d1))
                        best[nk] = (p0, d0)
        out = [t[1] for t in best.values()]
        out.sort(key=lambda x: (str(x.get("nodo", "")).lower(), str(x.get("modulo", ""))))
        return out

    def _risolvi_nome_scandito_con_fallback(self, nome_raw):
        """Risoluzione master + sinonimi O; se fallisce, fuzzy su una riga sintetica."""
        s = (nome_raw or "").strip()
        if not s:
            return None
        r = self._risolvi_nome_contro_master(s)
        if r:
            return r
        n2 = self._normalizza_sinonimi_vocabolario_sezione_o(s).strip()
        if n2 != s:
            r = self._risolvi_nome_contro_master(n2)
            if r:
                return r
        if self.master_anatomia_df is None or getattr(self.master_anatomia_df, "empty", True):
            return None
        try:
            fuzz = self._estrai_con_fuzzy_matching(f"{s}\n", tipo_rilevazione=None)
            if fuzz:
                return fuzz[0].get("nodo")
        except Exception:
            pass
        return None

    def _estrai_dati_anatomici_da_soap(self, soap_analysis, codici_icd, testo_originale=None, api_key=None, tipo_rilevazione=None, user_id=None, tart_model=None):
        """Riconoscimento anatomico da Sezione O (segni_clinici). Usa master/Gemini/fuzzy/PTF/dizionario."""
        dati_anatomici = []
        testo_analisi = ""
        if soap_analysis:
            if isinstance(soap_analysis, str):
                try:
                    soap_analysis = json.loads(soap_analysis)
                except (json.JSONDecodeError, TypeError):
                    soap_analysis = {}
            if isinstance(soap_analysis, dict):
                objective = soap_analysis.get('objective', soap_analysis.get('obiettivo', {}))
                if isinstance(objective, str):
                    try:
                        objective = json.loads(objective)
                    except (json.JSONDecodeError, TypeError):
                        objective = {}
                if isinstance(objective, dict):
                    o_parts = list(self._fragments_testo_o_estrazione(objective))
                    ds_l = objective.get("disfunzioni_somatiche")
                    if isinstance(ds_l, list):
                        for ds in ds_l[:40]:
                            if not isinstance(ds, dict):
                                continue
                            frag = (
                                ds.get("descrizione")
                                or ds.get("note")
                                or ds.get("nodo_specifico")
                                or ds.get("nodo")
                                or ds.get("regione")
                            )
                            if isinstance(frag, str) and frag.strip():
                                o_parts.append(frag.strip())
                    if o_parts:
                        testo_analisi = "\n".join(o_parts)
        if not testo_analisi and testo_originale and isinstance(testo_originale, str) and testo_originale.strip():
            testo_analisi = testo_originale
        if not testo_analisi:
            testo_analisi = self._estrai_testo_completo(soap_analysis) if soap_analysis else ""
        # Se la Sezione O è sintetica ma la trascrizione contiene dettatura TART/elenco, unisci per l'estrazione nodi
        testo_analisi = _merge_colloquio_se_o_povera(testo_analisi, testo_originale)
        testo_analisi = _append_blocco_note_operator_per_estrazione_nodi(testo_analisi, testo_originale)
        testo_analisi = self._normalizza_sinonimi_vocabolario_sezione_o(testo_analisi)
        if not testo_analisi or not testo_analisi.strip():
            return []
        accum = []
        # Elenco scandito dal terapista: «Nome nodo TAB/spazi 1|2|3» (una riga per nodo) → valore TART per riga
        try:
            coppie_scandite = estrai_coppie_nodo_valore_da_testo(testo_analisi)
            if usare_estrazione_valori_scanditi(testo_analisi, coppie_scandite):
                for nodo, val in coppie_scandite:
                    nodo_off = self._risolvi_nome_scandito_con_fallback(nodo)
                    if nodo_off is None:
                        logger.debug("Nome nodo non risolvibile dopo fallback (scandito), escluso: %r", nodo)
                        continue
                    modulo = self._determina_modulo_da_nodo(nodo_off)
                    accum.append({
                        'nodo': nodo_off,
                        'modulo': modulo,
                        'valore_tart': int(val),
                        'motivazione': f'Valore da elenco scandito (terapista): {val}/3',
                        'tipo_attivazione': 'valori_scanditi',
                    })
        except Exception as e:
            logger.debug(f"Estrazione valori scanditi fallita: {e}")
        # Trascrizione ASR libera: «… Capsula …. Destra 3. Sinistra 2.», «C73», «due a destra, uno a sinistra» (plantare)
        try:
            coppie_lib = estrai_coppie_da_trascrizione_libera(testo_analisi)
            if usare_trascrizione_libera(coppie_lib):
                for nodo, val in coppie_lib:
                    nodo_off = self._risolvi_nome_scandito_con_fallback(nodo)
                    if nodo_off is None:
                        logger.debug("Nome nodo non risolvibile dopo fallback (trascrizione libera), escluso: %r", nodo)
                        continue
                    modulo = self._determina_modulo_da_nodo(nodo_off)
                    accum.append({
                        'nodo': nodo_off,
                        'modulo': modulo,
                        'valore_tart': int(val),
                        'motivazione': f'Valore da trascrizione libera (ASR): {val}/3',
                        'tipo_attivazione': 'trascrizione_libera',
                    })
        except Exception as e:
            logger.debug(f"Estrazione trascrizione libera fallita: {e}")
        # Fuzzy / PTF / dizionario: solo con marcatori disfunzione OPPURE elenco con gradi 1–3 espliciti
        extra_markers = testo_sezione_ha_almeno_un_marcatore(testo_analisi) or testo_ha_gradi_tart_espliciti(testo_analisi)
        extra = []
        if extra_markers:
            if self.master_anatomia_df is not None:
                try:
                    fuzz = self._estrai_con_fuzzy_matching(testo_analisi, tipo_rilevazione=tipo_rilevazione)
                    if fuzz:
                        extra.extend(fuzz)
                except Exception as e:
                    logger.debug(f"Confronto con tabella master fallito: {e}")
            if self.master_anatomia_df is not None and api_key and self.GEMINI_AVAILABLE:
                try:
                    gem = self._estrai_con_gemini_e_master(testo_analisi, api_key, tipo_rilevazione=tipo_rilevazione)
                    if gem:
                        extra.extend(gem)
                except Exception as e:
                    logger.debug(f"Estrazione Gemini+master fallita: {e}")
            try:
                dati_ptf = self._estrai_da_tabella_ptf(testo_analisi, tart_model) or []
                extra.extend(dati_ptf)
            except Exception:
                pass
            if user_id:
                try:
                    from core.feature_flags import FeatureFlags
                    if FeatureFlags.has_premium_access(user_id):
                        dati_premium = self._estrai_da_tabelle_premium(testo_analisi, user_id)
                        extra.extend(list(dati_premium or []))
                except Exception:
                    pass
            # Merge con dizionario custom (arricchito da colloqui / manuale)
            custom_bilaterali = {}
            custom_unilaterali = {}
            if tart_model and hasattr(tart_model, 'get_termini_dizionario_custom'):
                try:
                    custom = tart_model.get_termini_dizionario_custom()
                    custom_bilaterali = custom.get('bilaterali') or {}
                    custom_unilaterali = custom.get('unilaterali') or {}
                except Exception as e:
                    logger.debug(f"Caricamento dizionario custom fallito: {e}")
            TERMINI_BILATERALI = {**TERMINI_BILATERALI_PREDEF, **custom_bilaterali}
            TERMINI_UNILATERALI = {**TERMINI_UNILATERALI_PREDEF, **custom_unilaterali}
            dati_dizionario = []
            for termine, nodo_base in TERMINI_BILATERALI.items():
                if not _testo_contiene_termine_dizionario(testo_analisi, termine):
                    continue
                if not _termine_ha_match_con_disfunzione(testo_analisi, termine):
                    continue
                valore_tart = self._calcola_valore_tart_da_sintomi(testo_analisi, termine)
                contesto_snippet = self._estrai_contesto_per_termine(testo_analisi, termine)
                motivazione = f"Termine: '{termine}'"
                if contesto_snippet:
                    motivazione += f" - Contesto: «{contesto_snippet}»"
                for nodo in self._determina_bilateralita(testo_analisi, nodo_base, termine):
                    modulo = self._determina_modulo_da_nodo(nodo)
                    dati_dizionario.append({'nodo': nodo, 'modulo': modulo, 'valore_tart': valore_tart, 'motivazione': motivazione, 'tipo_attivazione': 'nodo_specifico'})
            for termine, nodo in TERMINI_UNILATERALI.items():
                if not _testo_contiene_termine_dizionario(testo_analisi, termine):
                    continue
                if not _termine_ha_match_con_disfunzione(testo_analisi, termine):
                    continue
                valore_tart = self._calcola_valore_tart_da_sintomi(testo_analisi, termine)
                contesto_snippet = self._estrai_contesto_per_termine(testo_analisi, termine)
                motivazione = f"Termine: '{termine}'"
                if contesto_snippet:
                    motivazione += f" - Contesto: «{contesto_snippet}»"
                modulo = self._determina_modulo_da_nodo(nodo)
                dati_dizionario.append({'nodo': nodo, 'modulo': modulo, 'valore_tart': valore_tart, 'motivazione': motivazione, 'tipo_attivazione': 'nodo_specifico'})
            extra.extend(dati_dizionario)

        return self._merge_estratti_anatomici(accum, extra)

    def _estrai_contesto_per_termine(self, testo_analisi, termine):
        """Estrae dalla Sezione O un breve contesto (frase o finestra) dove compare il termine, per mostrarlo nello storico DS."""
        if not testo_analisi or not (termine or '').strip():
            return ""
        import re
        testo = (testo_analisi or "").strip()
        term = (termine or "").strip()
        if len(term) < 2:
            return ""
        pat = _re_pattern_termine_dizionario(term)
        if not pat:
            return ""
        match = re.search(pat, testo, re.IGNORECASE)
        if not match:
            return ""
        pos = match.start()
        # Finestra: ~120 caratteri prima e ~220 dopo (frase tipica), evitando tagli a metà parola
        prima = 120
        dopo = 220
        start = max(0, pos - prima)
        end = min(len(testo), pos + len(term) + dopo)
        snippet = testo[start:end]
        # Allinea inizio alla prima parola (evita "...corsa con le mani" → "sa con le mani")
        if start > 0 and snippet and not snippet[0].isspace() and snippet[0].isalnum():
            first_space = snippet.find(" ")
            if first_space > 0:
                snippet = snippet[first_space:].lstrip()
        if end < len(testo) and snippet and snippet[-1].isalnum():
            last_space = snippet.rfind(" ")
            if last_space > len(snippet) // 2:
                snippet = snippet[:last_space].rstrip()
        # Evita « » nel snippet per non rompere il formato nota "Contesto: «...»"
        if snippet:
            snippet = snippet.replace("«", " ").replace("»", " ").strip()
        return snippet.strip() if snippet else ""

    def _determina_bilateralita(self, testo_analisi, nodo_base, termine):
        """Determina se il nodo è DX, SN o entrambi dal contesto. Restituisce lista di nomi nodo."""
        import re
        nodi = []
        pat = _re_pattern_termine_dizionario(termine or "")
        if not pat:
            return nodi
        matches = list(re.finditer(pat, testo_analisi, re.IGNORECASE))
        if not matches:
            return nodi
        indicatori_dx = ['destro', 'dx', 'right', 'd.', 'destra', 'destri']
        indicatori_sn = ['sinistro', 'sn', 'left', 's.', 'sinistra', 'sinistri']
        indicatori_bilaterale = ['entrambi', 'ambo', 'bilaterale', 'bilateralmente', 'ambedue']
        ha_dx = ha_sn = ha_bilaterale = False
        for match in matches:
            start = max(0, match.start() - 100)
            end = min(len(testo_analisi), match.end() + 100)
            contesto = testo_analisi[start:end].lower()
            for b in indicatori_bilaterale:
                if b in contesto:
                    ha_bilaterale = True
                    break
            for x in indicatori_dx:
                if x in contesto:
                    ha_dx = True
                    break
            for x in indicatori_sn:
                if x in contesto:
                    ha_sn = True
                    break
        if ha_bilaterale or (ha_dx and ha_sn):
            nodi.extend([f"{nodo_base} DX", f"{nodo_base} SN"])
        elif ha_dx:
            nodi.append(f"{nodo_base} DX")
        elif ha_sn:
            nodi.append(f"{nodo_base} SN")
        else:
            # Nessuna lateralità esplicita: se in master è Centrale restituisci solo nodo_base, altrimenti bilaterale (DX+SN)
            if hasattr(self, 'master_anatomia_df') and self.master_anatomia_df is not None:
                try:
                    import pandas as pd
                    nodo_clean = nodo_base.replace(' DX', '').replace(' SN', '').strip()
                    match_master = self.master_anatomia_df[
                        (self.master_anatomia_df['Nome_Nodo'].str.contains(nodo_clean, case=False, na=False)) |
                        (self.master_anatomia_df.get('Nome_Nodo_Normalizzato', pd.Series(dtype=str)).str.contains(nodo_clean, case=False, na=False))
                    ]
                    if not match_master.empty:
                        lat = match_master['Lateralita'].dropna().unique()
                        if 'Centrale' in lat or len(lat) == 0:
                            return [nodo_base]
                except Exception:
                    pass
            # Termine bilaterale senza indicazione laterale → restituisci entrambi i lati (es. "spalle", "mani")
            nodi.extend([f"{nodo_base} DX", f"{nodo_base} SN"])
        return nodi

    def _determina_modulo_da_nodo(self, nodo):
        """Restituisce il modulo per il nodo: prima lookup in tabella master, poi mappatura PTF hardcoded."""
        # 1) Se abbiamo la tabella master, cerca il nodo per Nome_Nodo esatto
        if hasattr(self, 'master_anatomia_df') and self.master_anatomia_df is not None and not self.master_anatomia_df.empty:
            try:
                import pandas as pd
                col_nome = 'Nome_Nodo'
                if col_nome in self.master_anatomia_df.columns:
                    match = self.master_anatomia_df[
                        self.master_anatomia_df[col_nome].astype(str).str.strip() == str(nodo).strip()
                    ]
                    if not match.empty:
                        mod = match.iloc[0].get('Modulo_Biomeccanico') or match.iloc[0].get('Modulo')
                        if pd.notna(mod) and str(mod).strip():
                            return str(mod).strip()
            except Exception as e:
                logger.debug(f"Lookup modulo da master per '{nodo}': {e}")
        # 2) Fallback: mappatura PTF hardcoded (solo nodi non in master o master non caricata)
        moduli_nodi = {
            'Aponeurosi plantare DX': 'Modulo Podalico-Crurale DX', 'Aponeurosi plantare SN': 'Modulo Podalico-Crurale SN',
            'Aponeurosi palmare DX': 'Modulo Scapolo-Palmare DX', 'Aponeurosi palmare SN': 'Modulo Scapolo-Palmare SN',
            'Fascia crurale DX': 'Modulo Podalico-Crurale DX', 'Fascia crurale SN': 'Modulo Podalico-Crurale SN',
            'Capsula articolare del ginocchio DX': 'Modulo Podalico-Crurale DX', 'Capsula articolare del ginocchio SN': 'Modulo Podalico-Crurale SN',
            'Pube DX': 'Modulo Addomino-Pelvi-Crurale DX', 'Pube SN': 'Modulo Addomino-Pelvi-Crurale SN',
            'Capsula articolare coxo-femorale DX': 'Modulo Addomino-Pelvi-Crurale DX', 'Capsula articolare coxo-femorale SN': 'Modulo Addomino-Pelvi-Crurale SN',
            'Fascia iliaca DX': 'Modulo Addomino-Pelvi-Crurale DX', 'Fascia iliaca SN': 'Modulo Addomino-Pelvi-Crurale SN',
            'L3': 'Modulo Costo-Toraco-Lombare', 'L4': 'Modulo Costo-Toraco-Lombare', 'L5': 'Modulo Costo-Toraco-Lombare', 'Sacro': 'Modulo Costo-Toraco-Lombare',
            'C1': 'Modulo Occipito-Cervico-Toracico', 'C2': 'Modulo Occipito-Cervico-Toracico', 'C3': 'Modulo Occipito-Cervico-Toracico', 'C4': 'Modulo Occipito-Cervico-Toracico',
            'C5': 'Modulo Occipito-Cervico-Toracico', 'C6': 'Modulo Occipito-Cervico-Toracico', 'C7': 'Modulo Occipito-Cervico-Toracico', 'C8': 'Modulo Occipito-Cervico-Toracico',
            'Occipite': 'Modulo Occipito-Cervico-Toracico', 'Clavicola DX': 'Modulo Sterno-Pettorale', 'Clavicola SN': 'Modulo Sterno-Pettorale', 'Osso Sterno': 'Modulo Sterno-Pettorale',
            'Capsula articolare temporomandibolare DX': 'Modulo Cranio-Facciale', 'Capsula articolare temporomandibolare SN': 'Modulo Cranio-Facciale',
        }
        return moduli_nodi.get(nodo, 'Modulo Generico')

    def _risolvi_nome_contro_master(self, nome: str):
        """
        Restituisce un `Nome_Nodo` presente in tabella master.
        Con master caricata: None se non esiste alcuna corrispondenza (nodo escluso).
        Senza master: restituisce il nome originale (nessuna validazione possibile).
        """
        if not (nome or "").strip():
            return None
        if self.master_anatomia_df is None or getattr(self.master_anatomia_df, "empty", True):
            return nome.strip()
        return risolvi_nome_nodo_master_progressivo(nome, self.master_anatomia_df)

    def _estrai_range_vertebre(self, testo_lower):
        # Funzione rimossa - estrazione automatica disabilitata
        return []

    def _get_sinonimi_nodo(self, nodo):
        # Funzione rimossa - estrazione automatica disabilitata
        return []

    def _carica_termini_nodi_ptf_dinamici(self, tart_model):
        return {}, {}

    def _estrai_testo_completo(self, soap_analysis):
        """Estrae tutto il testo da subjective e objective dell'analisi SOAP."""
        testo_completo = ""
        if isinstance(soap_analysis, str):
            try:
                soap_analysis = json.loads(soap_analysis)
            except (json.JSONDecodeError, TypeError):
                return ""
        if isinstance(soap_analysis, dict):
            for key in ('subjective', 'objective'):
                section = soap_analysis.get(key, {})
                if isinstance(section, str):
                    try:
                        section = json.loads(section)
                    except (json.JSONDecodeError, TypeError):
                        section = {}
                if isinstance(section, dict):
                    for v in section.values():
                        if v:
                            testo_completo += f" {str(v)}"
        return testo_completo.lower()

    def _calcola_valore_tart_per_modulo(self, modulo, soap_analysis, testo_completo):
        # Non usato nel flusso attuale; valore default
        return 1

    def _calcola_valore_tart_da_gravita(self, soap_analysis):
        # Non usato nel flusso dizionario; valore default
        return 1

    def _finestra_testo_attorno_a_termine(self, testo_analisi, termine):
        """~±140 caratteri attorno al termine/nodo per non mescolare gravità di distretti diversi."""
        if not testo_analisi:
            return ""
        t = str(testo_analisi)
        if not (termine or "").strip():
            return t.lower()
        pat = _re_pattern_termine_dizionario(termine.strip())
        if pat:
            m = re.search(pat, t, re.IGNORECASE)
            if m:
                lo = max(0, m.start() - 140)
                hi = min(len(t), m.end() + 140)
                return t[lo:hi].lower()
        return t.lower()

    def _calcola_valore_tart_da_sintomi(self, testo_analisi, termine):
        """
        Euristica 0-3 quando **non** c'è grado 1-3 esplicito da dettatura palpatoria (scanditi/ASR strutturato).

        Il **TART** in senso clinico è esito di valutazione palpatoria / ispezione (texture, asimmetria,
        restrizione, tenore doloroso alla palpazione): **non coincide** con sintomi riferiti, VAS o intensità
        soggettiva. Questa funzione **non** replica il TART reale: usa solo una **finestra locale** attorno
        al nodo e lessico tipico dell'obiettivo; evita di alzare il punteggio con parole come «forte» o
        «lancinante» se compaiono nel contesto del solo racconto sintomatico.
        """
        t = self._finestra_testo_attorno_a_termine(testo_analisi, termine or "")
        if not t.strip():
            return 1
        # Grado numerico già nella finestra (allineato agli altri estrattori)
        if re.search(r"[\t ]+[123]\b", t) or re.search(r"\b(?:destra|sinistra|dx|sn)\s*[123]\b", t):
            mm = re.search(r"(?:[\t ]+|(?:destra|sinistra|dx|sn)\s*)([123])\b", t)
            if mm:
                return max(1, min(3, int(mm.group(1))))
        # Marcatori tipici del solo racconto sintomatico (non palpazione) nella finestra
        solo_sintomo = [
            "riferisce", "mi fa male", "dolore ", "vas", "bruciore", "notturno",
            "paziente dice", "sintomo", "male quando",
        ]
        palpazione = [
            "palpaz", "palpato", "alla palpazione", "dolorabilità", "dolorabile", "ttp",
            "rigidità", "rigido", "rigida", "rigidi", "texture", "restriz", "ipomobilit",
            "blocc", "asimmetr", "mobilità ridotta", "ev positiv", "test ",
        ]
        ha_solo_s = any(s in t for s in solo_sintomo)
        ha_palp = any(p in t for p in palpazione)
        if ha_solo_s and not ha_palp:
            return 1  # nodo citato in contesto sintomatico senza esame palpatorio esplicito

        severo_palp = [
            "bloccato", "bloccata", "blocco segmentale", "restrizione severa", "ipomobilità severa",
            "dolorabilità severa", "molto dolorabile", "marcata rigidità", "marcata restrizione",
            "dolorabilità marcata", "asimmetria marcata",
        ]
        moderato_palp = [
            "moderata", "moderato", "rigidità", "rigida", "rigido", "rigidi", "dolorabilità",
            "dolorabile", "restrizione", "ipomobilità", "limitazione", "asimmetria", "tensione aumentata",
            "texture alterata", "palpabile", "edema", "ispessimento",
        ]
        lieve_palp = ["lieve", "lievi", "leggera", "leggero", "discreta", "minima", "minimo", "sopportabile"]

        if any(w in t for w in severo_palp):
            return 3
        if any(w in t for w in moderato_palp):
            return 2
        if any(w in t for w in lieve_palp):
            return 1
        return 1

    def _valuta_intensita_area_specifica(self, testo_completo, modulo):
        # Funzione rimossa - estrazione automatica disabilitata
        return 0

    def _check_modulo_reference(self, testo_finestra, modulo):
        # Funzione rimossa - estrazione automatica disabilitata
        return False


def _inject_codici_distribuzione_in_prompt_regole() -> None:
    try:
        from core.codici_distribuzione_regole import prompt_testo_distribuzione_blocchi

        blocco = prompt_testo_distribuzione_blocchi()
    except Exception:
        blocco = ""
    GeminiService.PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE = (
        GeminiService.PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE.replace(
            "{{CODICI_DISTRIBUZIONE_BLOCCHI}}", blocco
        )
    )


_inject_codici_distribuzione_in_prompt_regole()
