# -*- coding: utf-8 -*-
"""
SOAP path browser-like: grezzo anonimizzato → una chiamata Gemini → scrub leggero.

Default ON (`ANETOMY_SOAP_BROWSER_PATH=1`). Disattiva (=0) per ricadere sul
vecchio percorso Step1-codifica (`principale_step1_codifica`).

API browser_grezzo:
- system_instruction = **solo COMPITO** (+ §6 se stesso motivo)
- user = sola trascrizione (+ STORICO se evolutiva)
- temp 0.15; mime json; **response_schema tipizzato già alla prima chiamata** (non nel prompt)
- retry se JSON invalido; no REGOLE 1–5; no schema essay `""`
- max_output_tokens capped (default 8192)
- fail-fast MAX_TOKENS: max 2 LLM call (no bump/mime chain); DS hard-cap (default 3500) anti dump monolitico
- retry MAX_TOKENS: se S usabile + O/map incompleto → **continue_partial** O-only
  (S locked, no subjective re-emit; schema objective-required; +1 o_fill se O resta vuota);
  grezzo lungo hard-cap ≥24576 (clamp ≤32768);
  se S+O già ok → skip 2ª call (ICD/P1 in post); mash → nonlite; niente lean gutting su grezzo lungo
- modello default flash-lite (`ANETOMY_SOAP_BROWSER_MODEL` / Config.GEMINI_MODEL_BROWSER);
  su 404/unavailable («no longer available to new users») → `gemini-2.5-flash`
  (`ANETOMY_GEMINI_UNAVAILABLE_FALLBACK` / Config.GEMINI_MODEL_UNAVAILABLE_FALLBACK)
- hint inventario deterministico pre-AI (default ON: `ANETOMY_BROWSER_INVENTORY_HINT=1`;
  off con =0) iniettato in system via ``browser_prompt_extras_for_system``
  (hint clinico domini/path — non tetto sulla prosa)
- post-Gemini Pipeline B writer (default OFF: `ANETOMY_SOAP_BROWSER_PIPELINE_B=off`;
  abilita con =on): ``prosa_da_grezzo`` riscrive S ricca; non è un gate/floor
- post-Gemini anti-shrink S: ``apply_browser_s_anti_shrink`` (anche sotto V1 lock)
  colma solo domini/path omessi rispetto all'inventario grezzo (rete di sicurezza)
Latenza (default):
- Step1 saltato (`SKIP_STEP1=1`); Pipeline B writer OFF; ICD supplement OFF (`ICD_SUPPLEMENT=0`);
  modello flash-lite
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from core.soap_browser_compito import (
    BROWSER_COMPITO as _COMPITO_CANON,
    BROWSER_COMPITO_RETRY as _COMPITO_RETRY_CANON,
    BROWSER_JSON_SCHEMA_HINT as _SCHEMA_HINT_CANON,
    BROWSER_RESPONSE_SCHEMA as _RESPONSE_SCHEMA_CANON,
    BROWSER_SYSTEM_PROMPT_MAX_CHARS as _MAX_CHARS_CANON,
    build_browser_system_instruction as _build_sys_instr_canon,
)

logger = logging.getLogger(__name__)

_RX_BROWSER_SPECIAL = re.compile(r"[~$]")

# Chunk distintivo del vecchio bundle «intelligente full» (assert nei test).
OLD_REGOLE_DISTINCTIVE_CHUNK = "REGOLE CORE — SOAP, CLASSIFICAZIONE"

# Align monolite Medical Scribe with Copia-Copia soap_browser_path (PHASED off).
# Path A shared canone / S_PROSA_RICH stay in soap_scribe_s_shared for opt-in phased.
BROWSER_SYSTEM_PROMPT_MAX_CHARS = 1600

# Exact CC browser_path Medical Scribe (quality anchor analisi 454), not Path-A
# SHARED_CANONE / "A/P minimi" monolite that starved P and bloated O.
BROWSER_COMPITO = """Sei un Medical Scribe in osteopatia e fisioterapia.
Estrai un referto SOAP completo e accurato dalla trascrizione. Non inventare. Non omettere. Niente simbolo $.
S = voce paziente. descrizione_sintomi: prosa clinica continua completa (tipicamente 2-4 paragrafi, mai una sola riga-riassunto). Includi tutti i sintomi/distretti attestati: motivo visita, onset/trigger, decorso, concomitanti, impatto funzionale/neurovegetativo. Parole separate da spazi (mai concatenare termini). Vietati bullet/etichette a distretto (- Cervicale:, Cervicale:, - Spalla:) e loop/ripetizioni. Sintomi attuali vs anamnesi remota: APR/traumi remoti solo in storia_clinica (bullet atomici; lateralità se attestata).
O = solo esame in seduta; scrivi per esteso, evita abbreviazioni non espanse (ROM, ATM, TART, DS, HRV).
A e ICD = solo problemi attivi di seduta (evidence-gated). vah/PHS e vas_condizione solo se numerici nel grezzo (non inventare 0). Traumi/cure remote in anamnesi remota, non in A/ICD attivi. Nessun mapping distretto sbagliato.
Codici: ICD da S/anamnesi; ICF da O/DS; allinea a problemi_clinici.
P = indicazioni terapista; mobilizzazione assistita se paziente collabora/segue, passiva solo se arto inerte.
Ogni frase nei campi JSON deve essere sintatticamente completa: non troncare a meta parola o frase.
Rispondi SOLO JSON con chiavi root analisi_soap e classificazione_icd (campi usuali dell'app)."""

BROWSER_ROLE_PREAMBLE = BROWSER_COMPITO
BROWSER_CLINICAL_RULES = ""

BROWSER_COMPITO_RETRY = """Sei un Medical Scribe in osteopatia e fisioterapia.
La risposta precedente era incompleta, troppo sintetica o non JSON valido.
Estrai di nuovo un referto SOAP completo: non inventare, non omettere sintomi attestati, niente simbolo $.
S OBBLIGATORIA RICCA: almeno 2-4 paragrafi di prosa continua con TUTTI i fatti paziente-reported del colloquio (motivo oggi, onset/trigger, decorso, concomitanti, neurovegetativo, sonno, distretti multipli se detti). Parole SEMPRE separate da spazi (mai "barcollarebottiglia" o simili). Vietati bullet/etichette a distretto (- Cervicale:). APR solo in storia_clinica.
O = esame in seduta per esteso (no abbreviazioni non espanse); A/ICD = solo problemi attivi (traumi remoti fuori da A/ICD); vah/vas solo se attestati; P = indicazioni terapista (assistita se collabora, passiva solo arto inerte).
Frasi JSON complete (niente troncamenti a meta parola/frase).
Rispondi SOLO JSON con chiavi root analisi_soap e classificazione_icd."""

# Retry snello post-MAX_TOKENS quando la 1ª call ha già S usabile: solo S+O, ICD=[] (P1 in post).
BROWSER_COMPITO_LEAN_SO_RETRY = """Sei un Medical Scribe in osteopatia e fisioterapia.
La risposta precedente era troncata (MAX_TOKENS). NON ripetere un JSON monolitico con dump ICD.
Compila SOLO S e O essenziali, COMPATTI. classificazione_icd = [] (i P1 si riempiono in post).
S: prosa breve leggibile (≤2500 char); esordio→andamento→sede/qualità→fattori; no telegrafico/ASR dump; tutti i distretti; spazi; no bullet a distretto; APR in storia_clinica.
O OBBLIGATORIO (anche breve): esame per esteso; non lasciare objective vuoto.
assessment/plan: minimi o vuoti. Niente simbolo $. Frasi JSON complete.
SOLO JSON: analisi_soap + classificazione_icd:[]."""

# Continue+merge post-MAX_TOKENS: keep rich partial S in memory; fill O only (no S re-emit).
BROWSER_COMPITO_CONTINUE_PARTIAL = """Sei un Medical Scribe in osteopatia e fisioterapia.
La risposta precedente è un JSON SOAP PARZIALE (troncato MAX_TOKENS) già in memoria.
CONTINUA O-ONLY: emetti SOLO Objective (obbligatorio) e, se utili, Assessment/Plan minimi.
NON includere subjective / descrizione_sintomi / storia_clinica (già locked in memoria — non ri-emetterli).
Non inventare fatti assenti dal grezzo. Niente mash telegrafico / dump ASR.
O OBBLIGATORIO: segni clinici, limitazioni funzionali, osservazioni esame per esteso; non lasciare objective vuoto.
classificazione_icd = [] (P1 in post). Niente simbolo $. Frasi JSON complete.
SOLO JSON: analisi_soap.objective (+ assessment/plan opzionali) + classificazione_icd:[]."""
BROWSER_RULE_6_FOLLOWUP = """FOLLOW-UP (stesso motivo / stesso episodio clinico):
Confronta con STORICO PAZIENTE.
In S indica andamento (migliorato/invariato/peggiorato) e nuovi sintomi.
In O/A/P aggiorna solo differenze e indicazioni rispetto alla seduta precedente."""

_FOLLOWUP_SAME_MOTIVO_TIPI = frozenset(
    {
        "follow_up_stesso_motivo",
        "continuita_trattamento",
    }
)
_FOLLOWUP_NOT_SAME_MOTIVO_TIPI = frozenset(
    {
        "inquadramento",
        "nuova_valutazione",
        "manutenzione_preventiva",
        "riattivazione_da_manutenzione",
        "episodio_isolato",
        "nuovo_sintomo",
        "mista",
    }
)

BROWSER_MEDICAL_SCRIBE_PROMPT = (
    f"{BROWSER_COMPITO.strip()}\n\n"
    "TRASCRIZIONE COLLOQUIO:\n"
)

BROWSER_SYSTEM_INSTRUCTIONS = BROWSER_COMPITO

BROWSER_JSON_SCHEMA_HINT = "Chiavi root JSON: analisi_soap, classificazione_icd."

_BROWSER_SUBJECTIVE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "descrizione_sintomi": {"type": "STRING"},
        "storia_clinica": {"type": "STRING"},
        "fattori_aggravanti": {"type": "STRING"},
        "fattori_allevianti": {"type": "STRING"},
        "medicazioni_attuali": {"type": "STRING"},
    },
    "required": ["descrizione_sintomi", "storia_clinica"],
}
_BROWSER_OBJECTIVE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "limitazioni_funzionali": {"type": "STRING"},
        "fattori_rischio": {"type": "STRING"},
        "segni_clinici": {"type": "STRING"},
        "osservazioni_esame": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
}
_BROWSER_ASSESSMENT_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "vah": {"type": "NUMBER"},
        "vas_medio": {"type": "NUMBER"},
        "priorita_clinica": {"type": "STRING"},
        "problemi_clinici": {"type": "ARRAY", "items": {"type": "OBJECT"}},
        "valutazione_interpretativa": {"type": "OBJECT"},
        "ipotesi_diagnostiche": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
}
_BROWSER_PLAN_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "interventi_in_seduta": {"type": "ARRAY", "items": {"type": "STRING"}},
        "esercizi_autocura": {"type": "ARRAY", "items": {"type": "STRING"}},
        "esami_da_prescrivere": {"type": "ARRAY", "items": {"type": "STRING"}},
        "monitoraggio_followup": {"type": "ARRAY", "items": {"type": "STRING"}},
        "monitoraggio": {"type": "STRING"},
        "numero_sedute": {"type": "NUMBER"},
    },
}

BROWSER_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "analisi_soap": {
            "type": "OBJECT",
            "properties": {
                "subjective": _BROWSER_SUBJECTIVE_SCHEMA,
                "objective": _BROWSER_OBJECTIVE_SCHEMA,
                "assessment": _BROWSER_ASSESSMENT_SCHEMA,
                "plan": _BROWSER_PLAN_SCHEMA,
            },
            # Prima call lean: S+O obbligatori; A/P opzionali (anti MAX_TOKENS su prosa A/P).
            "required": ["subjective", "objective"],
        },
        "classificazione_icd": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ambito": {"type": "STRING"},
                    "condizione": {"type": "STRING"},
                    "distretto": {"type": "STRING"},
                    "laterality": {"type": "STRING"},
                    "evidenza": {"type": "STRING"},
                    "codice": {"type": "STRING"},
                    "descrizione": {"type": "STRING"},
                    "tipo": {"type": "STRING"},
                    "vas_condizione": {"type": "NUMBER"},
                },
                "required": ["ambito", "condizione"],
            },
        },
    },
    # ICD non required: preferisci [] e fill P1 in post (integra_motivi_p1).
    "required": ["analisi_soap"],
}

# Schema lean retry: S+O obbligatori; ICD array (tipicamente vuoto); A/P opzionali.
BROWSER_RESPONSE_SCHEMA_LEAN_SO: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "analisi_soap": {
            "type": "OBJECT",
            "properties": {
                "subjective": _BROWSER_SUBJECTIVE_SCHEMA,
                "objective": _BROWSER_OBJECTIVE_SCHEMA,
                "assessment": _BROWSER_ASSESSMENT_SCHEMA,
                "plan": _BROWSER_PLAN_SCHEMA,
            },
            "required": ["subjective", "objective"],
        },
        "classificazione_icd": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ambito": {"type": "STRING"},
                    "condizione": {"type": "STRING"},
                },
            },
        },
    },
    "required": ["analisi_soap"],
}

# Continue/o_fill: Objective required; NO subjective (S locked — avoid re-emit burning tokens).
BROWSER_RESPONSE_SCHEMA_O_FILL: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "analisi_soap": {
            "type": "OBJECT",
            "properties": {
                "objective": _BROWSER_OBJECTIVE_SCHEMA,
                "assessment": _BROWSER_ASSESSMENT_SCHEMA,
                "plan": _BROWSER_PLAN_SCHEMA,
            },
            "required": ["objective"],
        },
        "classificazione_icd": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ambito": {"type": "STRING"},
                    "condizione": {"type": "STRING"},
                },
            },
        },
    },
    "required": ["analisi_soap"],
}

BROWSER_JSON_SCHEMA_MINIMAL = BROWSER_JSON_SCHEMA_HINT
BROWSER_PROMPT_SUFFIX_TAIL = BROWSER_JSON_SCHEMA_HINT


def soap_browser_path_enabled() -> bool:
    """True se il path grezzo→SOAP (stile browser) è attivo (default ON)."""
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_BROWSER_PATH_ENABLED", True))
    except Exception:
        return True


def browser_skip_step1_before_soap() -> bool:
    """True: non eseguire Step1 LLM/deterministico prima della SOAP browser."""
    if not soap_browser_path_enabled():
        return False
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_BROWSER_SKIP_STEP1", True))
    except Exception:
        return True


def browser_inventory_hint_enabled() -> bool:
    """
    Hint inventario grezzo deterministico pre-AI su path browser_grezzo.

    Default ON (`ANETOMY_BROWSER_INVENTORY_HINT=1`). Disattiva con ``=0`` /
    ``false`` / ``off``. Nessuna chiamata LLM: riusa ``s_clinical_inventory`` /
    APR atomici / path-of-care. Hint clinico pre-AI (non tetto sulla prosa).
    """
    raw = os.getenv("ANETOMY_BROWSER_INVENTORY_HINT", "").strip()
    if not raw:
        try:
            from core.config import Config

            return bool(getattr(Config, "SOAP_BROWSER_INVENTORY_HINT", True))
        except Exception:
            return True
    return raw.lower() not in ("0", "false", "no", "off")


# Etichette corte per hint system (sede; lateralità aggiunta evidence-gated).
_BROWSER_HINT_DOMAIN_LABELS: Dict[str, str] = {
    "cervicale": "Cervicale",
    "lombare": "Lombare",
    "spalla": "Spalla",
    "ginocchio": "Ginocchio",
    "piede": "Piede",
    "mano": "Mano",
    "anca": "Anca",
    "masticazione": "Masticazione",
    "mandibolare": "Mandibolare/brux",
    "voce": "Voce/lingua",
}


def build_browser_inventory_hint(
    transcript: str,
    *,
    max_chars: int = 1800,
) -> str:
    """
    Inventario grezzo corto (no LLM) da iniettare nel system prompt browser.

    Sezioni: domini sintomatici, APR atomi, percorso cure.
    Ritorna ``\"\"`` se flag OFF, transcript troppo corto o niente da elencare.
    """
    if not browser_inventory_hint_enabled():
        return ""
    tr = str(transcript or "").strip()
    if len(tr) < 60:
        return ""

    dom_lines: List[str] = []
    apr_lines: List[str] = []
    path_lines: List[str] = []

    try:
        from core.s_clinical_inventory import (
            inventario_domini_sintomatici,
            inventario_concomitanti_da_grezzo,
            lato_dominio_unilaterale_da_grezzo,
            path_cura_lines,
        )

        doms = sorted(inventario_domini_sintomatici(tr) or [])
        raw_dom: List[str] = []
        for d in doms:
            if not d or d == "attivita":
                continue
            lab = _BROWSER_HINT_DOMAIN_LABELS.get(d, d.capitalize())
            lato = lato_dominio_unilaterale_da_grezzo(tr, d, window=80)
            if lato:
                lab = f"{lab} {lato}"
            raw_dom.append(lab)
        try:
            conc = inventario_concomitanti_da_grezzo(tr) or {}
            for ck in (
                "formicolio",
                "sonno_stanchezza",
                "orecchio",
                "addome",
                "coccige_fianco",
                "asfissia",
            ):
                if ck in conc:
                    raw_dom.append(str(conc[ck]).rstrip("."))
        except Exception:
            pass
        if raw_dom:
            # Lato già evidence-gated (unilaterale); non rilanciare assicura
            # che può attaccare il lato più vicino su un distretto davvero bilaterale.
            dom_lines = raw_dom
        for pl in path_cura_lines(tr) or []:
            s = str(pl or "").strip()
            if s:
                path_lines.append(s)
    except Exception as e:
        logger.debug("browser inventory hint domini/path skip: %s", e)

    try:
        from core.anamnesi_remota_estrazione import (
            estrai_eventi_anamnesi_remota_da_transcript,
        )
        from core.s_clinical_inventory import assicura_lateralita_righe_da_grezzo

        apr_raw = [
            str(x).strip()
            for x in (estrai_eventi_anamnesi_remota_da_transcript(tr) or [])
            if str(x).strip()
        ][:10]
        if apr_raw:
            apr_lines = assicura_lateralita_righe_da_grezzo(apr_raw, tr, window=80)
    except Exception as e:
        logger.debug("browser inventory hint APR skip: %s", e)

    if not dom_lines and not apr_lines and not path_lines:
        return ""

    parts: List[str] = [
        "HINT INVENTARIO GREZZO (deterministico, evidence-gated — non inventare; "
        "usa solo fatti attestati nel transcript; l'inventario è un aiuto clinico, "
        "non un tetto né un elenco da copiare):",
        "Istruzioni: espandi i fatti sotto in descrizione_sintomi come "
        "paragrafi di prosa clinica italiana leggibile (ordine esordio→"
        "andamento→sede/qualità→fattori/impatto per OGNI dominio; tip. "
        "1500–3500 char; non stub/etichette; non stile telegrafico né "
        "dump/parafrasi ASR). APR/traumi remoti -> "
        "storia_clinica (un evento = un bullet); vietato «(lato?)» se il lato "
        "è già nel fatto o assente dal grezzo; laterality solo se univoca in "
        "finestra (non inferire bilaterale da braccio/spalla senza dx+sx o "
        "bilaterale/entrambi); APR ≠ reperti O (valgismo, spalla più alta/bassa, "
        "palpazione, TART).",
        "Apri descrizione_sintomi col motivo dominante della visita "
        "(evidence-gated: dominio con HPI/onset/durata — non attività/"
        "sport/lavoro concomitanti). Copri tutti i distretti in prosa fluida; "
        "non gonfiare a monologo ASR. Percorso di cure: NON obbligatorio in Motivo.",
    ]
    if dom_lines:
        parts.append(
            "Domini clinici da coprire in descrizione_sintomi "
            "(hint — espandi in prosa, non omettere se attestati; "
            "lead = dominio dominante, non primo item elenco):"
        )
        for ln in dom_lines[:12]:
            parts.append(f"- {ln}")
    if apr_lines:
        parts.append("APR (-> storia_clinica):")
        for ln in apr_lines[:8]:
            parts.append(f"- {ln}")
    if path_lines:
        # Prefs: path-of-care optional for Motivo — hint only, do not require in S.
        parts.append(
            "Percorso di cure (opzionale — preferisci omettere da Motivo/"
            "descrizione_sintomi; fatti di cura possono restare fuori dalla box sintomi):"
        )
        for ln in path_lines[:4]:
            parts.append(f"- {ln}")

    # O laterality checklist (DX/SX/bilaterale) — Motivo #76 analogue for Objective.
    try:
        from core.o_laterality_checklist import (
            build_o_laterality_checklist_prompt_block,
            inventario_laterality_o_da_grezzo,
        )

        o_lat_items = inventario_laterality_o_da_grezzo(tr, exam_only=True)
        if o_lat_items:
            parts.append(
                "Lateralità O (DX/SX/bilaterale) da grezzo — preserva sui reperti "
                "d'esame corrispondenti in objective.*; non inventare; non convertire "
                "bilaterale→unilaterale:"
            )
            for it in o_lat_items[:10]:
                lab = it.get("label") or it.get("domain") or ""
                lato = it.get("lato") or ""
                if lato == "bilaterale":
                    parts.append(f"- {lab} bilaterale")
                elif lato:
                    parts.append(f"- {lab} {lato}")
            # Compact block also usable if hint is truncated mid-list.
            block = build_o_laterality_checklist_prompt_block(tr).strip()
            if block and block not in "\n".join(parts):
                parts.append(block)
    except Exception as e:
        logger.debug("browser inventory hint O laterality skip: %s", e)

    out = "\n".join(parts).strip()
    cap = max(400, min(int(max_chars or 1800), 2200))
    if len(out) > cap:
        out = out[: cap - 1].rstrip() + "…"
    return out


def browser_pipeline_b_mode() -> str:
    """
    Modalità Pipeline B writer sul path browser (default ``off``).

    - ``off``: S resta del COMPITO browser (default)
    - ``on``: dopo Gemini, ``prosa_da_grezzo`` riscrive S (writer, non gate)
    - ``stub``: legacy — solo se ``browser_subjective_is_stub`` (oggi no-op)

    Override: ``ANETOMY_SOAP_BROWSER_PIPELINE_B=off|on|stub``.
    """
    try:
        from core.config import Config

        raw = str(getattr(Config, "SOAP_BROWSER_PIPELINE_B_MODE", "off") or "off")
    except Exception:
        raw = "off"
    m = raw.strip().lower()
    if m in ("0", "false", "no", "off"):
        return "off"
    if m in ("1", "true", "yes", "on"):
        return "on"
    if m in ("stub", "auto"):
        return "stub"
    return "off"


def browser_icd_supplement_enabled() -> bool:
    """True se è ammesso un Gemini ICD supplement separato sul path browser."""
    if not soap_browser_path_enabled():
        return True  # fuori browser: policy legacy
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_BROWSER_ICD_SUPPLEMENT", False))
    except Exception:
        return False


def soap_browser_char_limit() -> int:
    """Limite caratteri grezzo nel prompt SOAP (default alto: preferisci grezzo pieno)."""
    try:
        from core.config import Config

        return int(getattr(Config, "SOAP_BROWSER_CHAR_LIMIT", 80000) or 80000)
    except Exception:
        return 80000


def browser_temperature() -> float:
    """Temperatura browser_grezzo: default 0.15 (range consigliato 0.1-0.2)."""
    raw = os.getenv("ANETOMY_SOAP_BROWSER_TEMPERATURE", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(getattr(Config, "SOAP_BROWSER_TEMPERATURE", "0.15") or "0.15")
        except Exception:
            raw = "0.15"
    try:
        t = float(raw)
    except Exception:
        t = 0.15
    return max(0.1, min(0.2, t))


def browser_long_input_char_threshold() -> int:
    """Grezzo oltre questa soglia parte già con budget alto (anti 188: 34k char → MAX_TOKENS)."""
    raw = os.getenv("ANETOMY_SOAP_BROWSER_LONG_INPUT_CHARS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(
                getattr(Config, "SOAP_BROWSER_LONG_INPUT_CHAR_THRESHOLD", "20000")
                or "20000"
            )
        except Exception:
            raw = "20000"
    try:
        n = int(raw)
    except Exception:
        n = 20000
    return max(8000, min(80000, n))


def browser_hard_cap_output_tokens(*, body_chars: int = 0) -> int:
    """
    Ceiling assoluto output browser.

    Default 12288; grezzo lungo (≥ long-input soglia) → almeno 24576, clamp ≤32768
    (flash-lite lo supporta). Env ``ANETOMY_SOAP_BROWSER_HARD_CAP_TOKENS`` alone
    was useless while code clamped at 16384 — that floor/ceiling is raised here.
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_HARD_CAP_TOKENS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(
                getattr(Config, "SOAP_BROWSER_HARD_CAP_OUTPUT_TOKENS", "12288") or "12288"
            )
        except Exception:
            raw = "12288"
    try:
        n = int(raw)
    except Exception:
        n = 12288
    n = max(8192, min(32768, n))
    if int(body_chars or 0) >= browser_long_input_char_threshold():
        return max(n, 24576)
    return n


def browser_max_output_tokens() -> int:
    """Cap output Gemini browser_grezzo (default 8192; floor 4096; evita dump ~50k char)."""
    raw = os.getenv("ANETOMY_SOAP_BROWSER_MAX_OUTPUT_TOKENS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(getattr(Config, "SOAP_BROWSER_MAX_OUTPUT_TOKENS", "8192") or "8192")
        except Exception:
            raw = "8192"
    try:
        n = int(raw)
    except Exception:
        n = 8192
    return max(4096, min(32768, n))


def browser_max_output_tokens_for_body_chars(body_chars: int) -> int:
    """
    Budget iniziale adattivo: grezzo lungo (es. seduta 188 ~34k) parte a hard_cap
    così il primo pass non muore a poche centinaia di token OUT.
    """
    base = browser_max_output_tokens()
    hard = browser_hard_cap_output_tokens(body_chars=int(body_chars or 0))
    if int(body_chars or 0) >= browser_long_input_char_threshold():
        return hard
    return min(base, hard)


def browser_retry_max_output_tokens(
    current: Optional[int] = None, *, body_chars: int = 0
) -> int:
    """Cap più alto per retry su MAX_TOKENS / JSON troncato."""
    hard = browser_hard_cap_output_tokens(body_chars=int(body_chars or 0))
    base = int(current) if current else browser_max_output_tokens()
    # Long grezzo: jump straight to hard (doubling 8k→16k left headroom unused).
    if int(body_chars or 0) >= browser_long_input_char_threshold():
        return hard
    return max(base, min(hard, max(8192, base * 2 if base < hard else hard)))


def browser_lean_retry_max_output_tokens(*, body_chars: int = 0) -> int:
    """
    Cap ridotto per retry lean S+O / continue O-only (anti secondo monolith).

    Default 6144; override ``ANETOMY_SOAP_BROWSER_LEAN_RETRY_TOKENS``.
    Non sale al hard_cap long-grezzo.
    """
    del body_chars  # reserved for future adaptive lean budgets
    raw = os.getenv("ANETOMY_SOAP_BROWSER_LEAN_RETRY_TOKENS", "").strip()
    if not raw:
        raw = "6144"
    try:
        n = int(raw)
    except Exception:
        n = 6144
    return max(4096, min(8192, n))


def browser_continue_partial_max_llm_calls(default_max: int = 2) -> int:
    """
    Su ``continue_partial`` consentì 1 call extra dedicata O-fill (default 3).

    Non alza il ceiling globale fail-fast per clearer/nonlite: solo quando il
    path è continue/o_fill e la 2ª call non ha ancora portato Objective.
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_CONTINUE_MAX_LLM_CALLS", "").strip()
    if not raw:
        n = max(int(default_max or 2), 3)
    else:
        try:
            n = int(raw)
        except Exception:
            n = max(int(default_max or 2), 3)
    return max(1, min(4, n))


def browser_lean_max_tokens_retry_enabled() -> bool:
    """Default ON: skip/lean path su MAX_TOKENS se S usabile. Off: ``=0``."""
    raw = os.getenv("ANETOMY_SOAP_BROWSER_LEAN_MAX_TOKENS_RETRY", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")




def browser_long_grezzo_chars() -> int:
    """
    Soglia grezzo «lungo» (lezione colloquio 153 ≈44k).

    Su MAX_TOKENS + grezzo ≥ soglia: mai ``skip_s_usable`` — retry non-lite
    poi HARD FAIL se S resta mash/troncata.
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_LONG_GREZZO_CHARS", "").strip()
    if not raw:
        raw = "12000"
    try:
        n = int(raw)
    except Exception:
        n = 12000
    return max(4000, min(80000, n))


def browser_nonlite_upgrade_model(model_name: str) -> str:
    """flash-lite → flash (un retry qualità). Altri modelli restano invariati."""
    m = str(model_name or "").strip()
    low = m.lower()
    if "lite" not in low:
        return m or "gemini-2.5-flash"
    upgraded = re.sub(r"(?i)-?lite\b", "", m).replace("flashflash", "flash")
    upgraded = re.sub(r"-{2,}", "-", upgraded).strip("-")
    if not upgraded:
        return "gemini-2.5-flash"
    if "flash" not in upgraded.lower():
        return "gemini-2.5-flash"
    return upgraded


def browser_s_is_telegraphic_mash(risultato_or_text: Any) -> bool:
    """True se descrizione_sintomi è mash ASR/inventario (non SOAP success)."""
    if isinstance(risultato_or_text, str):
        ds = risultato_or_text
    else:
        ds = _browser_descrizione_sintomi_text(risultato_or_text)
    if not ds:
        return False
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_browser_grezzo_mash

        return bool(descrizione_sintomi_e_browser_grezzo_mash(ds))
    except Exception:
        return False

def browser_max_llm_calls() -> int:
    """
    Ceiling chiamate LLM in ``_generate_browser_grezzo_soap``.

    Default 2 = prima + 1 retry. Evita catena bump/mime (4+) su grezzi lunghi
    che restano MAX_TOKENS (lezione colloquio 153 / analisi 477).
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_MAX_LLM_CALLS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(getattr(Config, "SOAP_BROWSER_MAX_LLM_CALLS", "2") or "2")
        except Exception:
            raw = "2"
    try:
        n = int(raw)
    except Exception:
        n = 2
    return max(1, min(4, n))


def browser_ds_hard_cap_chars() -> int:
    """
    Ceiling ``descrizione_sintomi`` post-map (anti S monolitica ~60–80k).

    Default 3500: S leggibile in ~1 schermata. Approccio A intatto sotto soglia;
    solo clamp dump / refuse salvage monolitico.
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_DS_HARD_CAP_CHARS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(
                getattr(Config, "SOAP_BROWSER_DS_HARD_CAP_CHARS", "3500") or "3500"
            )
        except Exception:
            raw = "3500"
    try:
        n = int(raw)
    except Exception:
        n = 3500
    return max(1500, min(20000, n))


def browser_ds_soft_target_chars() -> int:
    """Budget tipico S ricca (≤ soft); hard-cap resta il ceiling anti-dump."""
    try:
        soft = int(os.getenv("ANETOMY_SOAP_BROWSER_DS_SOFT_CHARS", "") or "0")
    except Exception:
        soft = 0
    if soft <= 0:
        soft = 3000
    cap = browser_ds_hard_cap_chars()
    return max(1500, min(soft, cap))


def browser_map_so_incomplete(risultato: Any) -> bool:
    """True se S ha testo ma O è vuota (map incompleto / MAX_TOKENS mid-JSON)."""
    if not isinstance(risultato, dict):
        return True
    if not soap_risultato_has_nonempty_s(risultato):
        return False
    return not soap_risultato_has_s_and_o(risultato)


def clamp_browser_descrizione_sintomi_text(
    text: str, *, max_chars: int | None = None
) -> str:
    """Taglia DS a fine frase prima di ``max_chars`` (dump monolitico)."""
    s = str(text or "").strip()
    if not s:
        return s
    cap = int(max_chars) if max_chars is not None else browser_ds_hard_cap_chars()
    if len(s) <= cap:
        return s
    cut = s[:cap]
    # Preferisci ultima fine frase
    best = -1
    for sep in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
        i = cut.rfind(sep)
        if i > int(cap * 0.55):
            best = max(best, i + 1)
    if best > 0:
        out = cut[:best].strip()
    else:
        # fallback: ultimo spazio
        sp = cut.rfind(" ")
        out = (cut[:sp] if sp > int(cap * 0.5) else cut).strip()
    if out and out[-1] not in ".!?…":
        out = out.rstrip(" ,;") + "."
    return out


def apply_browser_ds_hard_cap(soap_or_risultato: Any) -> bool:
    """
    Applica hard-cap a ``descrizione_sintomi`` su SOAP o wrap risultato.
    Ritorna True se ha modificato.
    """
    if not isinstance(soap_or_risultato, dict):
        return False
    cap = browser_ds_hard_cap_chars()
    changed = False

    def _clamp_sub(sub: Any) -> bool:
        if not isinstance(sub, dict):
            return False
        ds = str(sub.get("descrizione_sintomi") or "")
        if len(ds) <= cap:
            return False
        new_ds = clamp_browser_descrizione_sintomi_text(ds, max_chars=cap)
        if new_ds != ds:
            sub["descrizione_sintomi"] = new_ds
            return True
        return False

    soap = soap_or_risultato.get("analisi_soap")
    if isinstance(soap, dict):
        sub = soap.get("subjective")
        if _clamp_sub(sub):
            changed = True
            soap_or_risultato["_soap_ds_hard_capped"] = True
    if isinstance(soap_or_risultato.get("subjective"), dict):
        if _clamp_sub(soap_or_risultato.get("subjective")):
            changed = True
            soap_or_risultato["_soap_ds_hard_capped"] = True
    return changed


def should_include_browser_followup_rules(
    *,
    is_primo_colloquio: bool = True,
    has_storico_paziente: bool = False,
    tipo_seduta_percorso: str = "",
    profilo_percorso: str = "",
    natura_seduta: str = "",
) -> bool:
    """
    Attiva §6 solo per follow-up sullo **stesso motivo/episodio**.

    - Prima visita / inquadramento → False
    - Evolutiva senza storico → False
    - Nuova valutazione / manutenzione / motivo diverso → False
    - ``follow_up_stesso_motivo`` (o natura ``continuita_trattamento``) + storico → True
    """
    if is_primo_colloquio:
        return False
    if not has_storico_paziente:
        return False
    tipo = (tipo_seduta_percorso or profilo_percorso or "").strip().lower()
    natura = (natura_seduta or "").strip().lower()
    # Tipo di riapertura / nuovo motivo vince sulla natura (anche se UI ha lasciato
    # ``continuita_trattamento`` per errore): mai §6 stesso-motivo.
    if tipo in _FOLLOWUP_NOT_SAME_MOTIVO_TIPI:
        return False
    if natura in _FOLLOWUP_NOT_SAME_MOTIVO_TIPI and tipo not in _FOLLOWUP_SAME_MOTIVO_TIPI:
        return False
    if tipo in _FOLLOWUP_SAME_MOTIVO_TIPI or natura in _FOLLOWUP_SAME_MOTIVO_TIPI:
        return True
    # Tipo non rilevabile: non attivare §6 «alla cieca» su ogni seconda visita.
    return False


def resolve_browser_followup_tipo(
    *,
    step1_parsed: Any = None,
    profilo_percorso_json: Any = None,
) -> Tuple[str, str]:
    """Estrae (tipo_seduta, natura) da Step1 e/o profilo operatore sul colloquio."""
    tipo = ""
    natura = ""
    if isinstance(step1_parsed, dict):
        # Solo tipo della seduta **corrente** — mai ``_tipo_seduta_precedente``.
        for key in (
            "_tipo_seduta_percorso",
            "_profilo_percorso_operatore",
            "_tipo_seduta_percorso_operatore",
        ):
            raw = step1_parsed.get(key)
            if raw:
                tipo = str(raw).strip().lower()
                break
        for key in ("_natura_presentazione", "_natura_ui", "natura"):
            raw = step1_parsed.get(key)
            if raw:
                natura = str(raw).strip().lower()
                break
    payload = profilo_percorso_json
    if isinstance(payload, str) and payload.strip():
        try:
            import json

            payload = json.loads(payload)
        except Exception:
            payload = None
    if isinstance(payload, dict):
        t2 = (
            payload.get("tipo")
            or payload.get("_profilo_percorso_operatore")
            or payload.get("_tipo_seduta_percorso")
        )
        if t2:
            tipo = str(t2).strip().lower() or tipo
        n2 = payload.get("natura") or payload.get("_natura_ui")
        if n2:
            natura = str(n2).strip().lower() or natura
    return tipo, natura


def browser_system_instruction(
    *,
    extra_context: str = "",
    include_followup_rules: bool = False,
    clearer_compito: bool = False,
    lean_so: bool = False,
    continue_partial: bool = False,
    o_fill: bool = False,
) -> str:
    """System Instruction: SOLO COMPITO (+ §6 se stesso motivo)."""
    if continue_partial or o_fill:
        compito = BROWSER_COMPITO_CONTINUE_PARTIAL
    elif lean_so:
        compito = BROWSER_COMPITO_LEAN_SO_RETRY
    elif clearer_compito:
        compito = BROWSER_COMPITO_RETRY
    else:
        compito = BROWSER_COMPITO
    parts = [compito.strip()]
    if include_followup_rules:
        parts.extend(["", BROWSER_RULE_6_FOLLOWUP.strip()])
    ctx = (extra_context or "").strip()
    if ctx:
        parts.extend(
            [
                "",
                "CONTESTO CARTELLA (opzionale, non inventare oltre il transcript):",
                ctx,
            ]
        )
    return "\n".join(parts)


def merge_browser_o_fill_into_base(
    base_risultato: Any,
    o_fill_risultato: Any,
) -> Any:
    """Two-pass S-then-O / continue-partial: S locked; fill richer O/A/P."""
    from core.continue_partial_structured import merge_browser_o_fill_into_base as _merge

    return _merge(base_risultato, o_fill_risultato)


def format_browser_user_message(
    testo: str,
    *,
    contiene_note_operatore: bool = False,
    storico_paziente: str = "",
) -> str:
    """User: solo trascrizione (+ STORICO se evolutiva)."""
    blocks: List[str] = []
    storico = (storico_paziente or "").strip()
    if storico:
        blocks.append(
            "STORICO PAZIENTE (memoria di percorso — APR stabile e filoni "
            "precedenti da archiviare in storia_clinica / Motivazioni percorso; "
            "NON mischiare i sintomi della seduta precedente nel motivo/lead S "
            "di oggi se il profilo è nuovo motivo o riattivazione):\n"
            f"{storico}"
        )
    t = (testo or "").strip()
    blocks.append(f"TRASCRIZIONE COLLOQUIO:\n{t}")
    out = "\n\n".join(blocks)
    if contiene_note_operatore:
        out += (
            "\n\nNOTE OPERATORE presenti: usale per O/P se cliniche; "
            "distingui da quanto dice il paziente."
        )
    return out



def browser_generation_config(
    *,
    max_output_tokens: Optional[int] = None,
    include_response_schema: bool = True,
    body_chars: int = 0,
    lean_so: bool = False,
    continue_partial: bool = False,
    o_fill: bool = False,
) -> Dict[str, Any]:
    """
    generation_config per browser_grezzo.

    Default: mime JSON **+** response_schema tipizzato (prima chiamata).
    System resta COMPITO-only; lo schema è solo lato API.
    ``lean_so=True``: schema S+O snello (retry MAX_TOKENS).
    ``continue_partial`` / ``o_fill``: schema O-only (no subjective) — S locked.
    """
    hard = browser_hard_cap_output_tokens(body_chars=int(body_chars or 0))
    cap = int(max_output_tokens) if max_output_tokens else browser_max_output_tokens()
    o_only = bool(continue_partial or o_fill)
    if lean_so or o_only:
        # Non espandere al hard_cap lungo: obiettivo latenza, non dump.
        hard = min(hard, browser_lean_retry_max_output_tokens(body_chars=body_chars))
    cfg: Dict[str, Any] = {
        "temperature": browser_temperature(),
        "top_p": 0.8,
        "top_k": 20,
        "max_output_tokens": max(4096, min(hard, cap)),
        "response_mime_type": "application/json",
    }
    if include_response_schema:
        if o_only:
            cfg["response_schema"] = BROWSER_RESPONSE_SCHEMA_O_FILL
        elif lean_so:
            cfg["response_schema"] = BROWSER_RESPONSE_SCHEMA_LEAN_SO
        else:
            cfg["response_schema"] = BROWSER_RESPONSE_SCHEMA
    return cfg


def choose_browser_max_tokens_retry_path(
    *,
    truncated: bool,
    incomplete_so: bool,
    s_ok: bool,
    has_s_and_o: bool,
    body_chars: int = 0,
    s_mash: bool = False,
) -> str:
    """
    Path retry post-prima-call.

    Ritorna: ``continue_partial`` | ``skip_s_usable`` | ``lean_so_retry`` |
    ``clearer_retry`` | ``nonlite_retry`` | ``none``.

    Primary su S usabile + O/map incompleto: **continue_partial** (keep S,
    fill missing sections) — meglio di nonlite full retry / lean gutting /
    skip su O vuota. Mash → nonlite; S+O già ok → skip_s_usable.
    """
    from core.continue_partial_structured import choose_continue_partial_path

    return choose_continue_partial_path(
        truncated=bool(truncated),
        incomplete_so=bool(incomplete_so),
        s_ok=bool(s_ok),
        has_s_and_o=bool(has_s_and_o),
        body_chars=int(body_chars or 0),
        s_mash=bool(s_mash),
        long_grezzo_chars=browser_long_grezzo_chars(),
        lean_enabled=browser_lean_max_tokens_retry_enabled(),
    )


def strip_browser_special_symbols(text: str) -> str:
    """Pulizia immediata post-chiamata: rimuove residui `$` e `~`."""
    if not text:
        return ""
    return _RX_BROWSER_SPECIAL.sub("", str(text))


def _balanced_json_object_slice(body: str, start: int) -> str:
    """
    Estrae l'oggetto ``{...}`` bilanciando graffe (rispetta stringhe/escape).
    Se troncato (depth>0 a fine testo) restituisce comunque il prefisso:
    ``json_repair`` può chiudere i campi.
    """
    if start < 0 or start >= len(body) or body[start] != "{":
        return ""
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(body)):
        ch = body[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return body[start : i + 1]
    # Troncato: meglio il prefisso che uno slice con rfind('}') sbagliato.
    return body[start:] if depth > 0 else ""


def extract_browser_json_slice(txt: str) -> str:
    """
    Estrae il blocco JSON più utile dalla risposta Gemini.
    Preferisce il segmento che contiene ``analisi_soap`` (evita prose+mini-JSON).
    Usa bilanciamento graffe (non ``rfind('}')``) per non tagliare male JSON lunghi.
    """
    body = (txt or "").strip()
    if not body:
        return ""
    body = re.sub(r"```json\s*", "", body)
    body = re.sub(r"```\s*", "", body)
    marker = '"analisi_soap"'
    if marker in body:
        mid = body.find(marker)
        start = body.rfind("{", 0, mid)
        if start >= 0:
            sliced = _balanced_json_object_slice(body, start)
            if sliced:
                return sliced
    start = body.find("{")
    if start >= 0:
        sliced = _balanced_json_object_slice(body, start)
        if sliced:
            return sliced
    return ""


def _strip_specials_inplace(obj: Any) -> Any:
    if isinstance(obj, str):
        return strip_browser_special_symbols(obj)
    if isinstance(obj, list):
        return [_strip_specials_inplace(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _strip_specials_inplace(v) for k, v in obj.items()}
    return obj


def _as_dict(v: Any) -> Dict[str, Any]:
    return dict(v) if isinstance(v, dict) else {}


def _coerce_section(v: Any, *, string_field: str) -> Dict[str, Any]:
    """Sezione SOAP: dict as-is; stringa → {string_field: testo} (anti-catastrophe)."""
    if isinstance(v, dict):
        return dict(v)
    if isinstance(v, str) and v.strip():
        return {string_field: v.strip()}
    if isinstance(v, list):
        joined = _bullet_join(v)
        if joined:
            return {string_field: joined}
    return {}


def _bullet_join(items: Any) -> str:
    if not isinstance(items, list):
        return ""
    lines = []
    for x in items:
        if isinstance(x, dict):
            # es. {"testo": "..."} / {"descrizione": "..."}
            for dk in ("testo", "descrizione", "testo_clinico", "value", "contenuto"):
                s = str(x.get(dk) or "").strip()
                if s:
                    break
            else:
                s = " ".join(str(v).strip() for v in x.values() if str(v or "").strip())
        else:
            s = str(x or "").strip()
        if not s:
            continue
        if not s.startswith("-"):
            s = f"- {s}"
        lines.append(s)
    return "\n".join(lines)


def _first_nonempty_text(*values: Any) -> str:
    for v in values:
        if isinstance(v, str) and v.strip():
            return v.strip()
        joined = _bullet_join(v)
        if joined:
            return joined
        if isinstance(v, dict):
            for dk in ("testo", "descrizione", "contenuto", "value", "summary"):
                s = str(v.get(dk) or "").strip()
                if s:
                    return s
    return ""


def _pick_aliased_text(section: Dict[str, Any], *keys: str) -> str:
    if not isinstance(section, dict):
        return ""
    return _first_nonempty_text(*(section.get(k) for k in keys))


def _ensure_storia_clinica_in_subjective(sub: Dict[str, Any]) -> Dict[str, Any]:
    """
    Non perdere APR se il modello usa alias (anamnesi_*) invece di storia_clinica.

    Nota: ``anamnesi_prossima`` è HPI/attuale → descrizione_sintomi, non qui.
    """
    if not isinstance(sub, dict):
        return {}
    out = dict(sub)
    cur = _first_nonempty_text(out.get("storia_clinica"))
    if cur:
        out["storia_clinica"] = cur
        return out
    alt = _pick_aliased_text(
        out,
        "anamnesi_patologica_remota",
        "anamnesi_remota",
        "anamnesi_remota_patologica",
        "anamnesi",
        "apr",
        "remote_history",
        "past_history",
        "storia",
        "history",
    )
    if alt:
        out["storia_clinica"] = alt
    return out


def _compose_descrizione_sintomi_from_aliases(sub: Dict[str, Any]) -> str:
    """
    Gemini alternate S schema → descrizione_sintomi (anti map-loss 248).

    Phased/flash-lite sometimes emits ``motivo_attuale`` / ``anamnesi_prossima``
    instead of ``descrizione_sintomi`` — without this, map yields empty S and
    mash_abort / skip-B on a wiped Subjective.
    """
    if not isinstance(sub, dict):
        return ""
    primary = _pick_aliased_text(
        sub,
        "descrizione_sintomi",
        "motivo_attuale",
        "motivo_principale",
        "motivo_consulto",
        "motivo_visita",
        "motivo",
        "sintomi_riferiti",
        "sintomi_attuali",
        "sintomi_attuale",
        "sintomi",
        "sintomatologia",
        "quadro_sintomatologico",
        "narrativa",
        "narrativa_clinica",
        "prosa",
        "anamnesi_attuale",
        "hpi",
        "chief_complaint",
        "subjective_text",
        "testo",
        "S",
        "s",
    )
    prox = _pick_aliased_text(
        sub,
        "anamnesi_prossima",
        "anamnesi_prossima_patologica",
        "anamnesi_prossima_patol",
    )
    if primary and prox:
        p_l = primary.lower()
        if prox.lower() not in p_l and not any(
            tok and tok in p_l
            for tok in (prox[:48].lower(), prox.split(".")[0].lower()[:40])
            if len(tok) >= 12
        ):
            return f"{primary.rstrip('.').strip()}. {prox.strip()}".strip()
        return primary
    return primary or prox


def _ensure_descrizione_sintomi_in_subjective(sub: Dict[str, Any]) -> Dict[str, Any]:
    """Alias comuni Gemini → descrizione_sintomi (anti map-loss)."""
    if not isinstance(sub, dict):
        return {}
    out = dict(sub)
    cur = _first_nonempty_text(out.get("descrizione_sintomi"))
    if cur:
        out["descrizione_sintomi"] = cur
        return out
    alt = _compose_descrizione_sintomi_from_aliases(out)
    if alt:
        out["descrizione_sintomi"] = alt
    return out


def _lift_flat_alternate_soap_keys(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Flat alternate schema at ``analisi_soap`` root → subjective/objective.

    Observed phased P/S drift: ``motivo_attuale``, ``anamnesi_prossima``,
    ``esame_obiettivo`` sitting beside (or instead of) EN section keys →
    ``subjective_keys=[]`` / map_loss / ds wiped.
    """
    if not isinstance(soap, dict):
        return {}
    out = dict(soap)
    flat_s_keys = (
        "motivo_attuale",
        "anamnesi_prossima",
        "anamnesi_prossima_patologica",
        "motivo_principale",
        "motivo_consulto",
        "motivo_visita",
        "sintomi_riferiti",
        "sintomi_attuali",
        "sintomi_attuale",
        "sintomatologia",
        "quadro_sintomatologico",
        "narrativa",
        "narrativa_clinica",
        "anamnesi_attuale",
        "hpi",
        "chief_complaint",
    )
    flat_o_keys = (
        "esame_obiettivo",
        "esame",
        "reperti",
        "segni",
        "objective_text",
        "note_esame",
    )
    flat_s = {
        k: out[k]
        for k in flat_s_keys
        if k in out and out[k] not in (None, "", [], {})
    }
    flat_o = {
        k: out[k]
        for k in flat_o_keys
        if k in out and out[k] not in (None, "", [], {})
    }
    if flat_s:
        out["subjective"] = _merge_section_prefer_filled(
            out.get("subjective"),
            flat_s,
            string_field="descrizione_sintomi",
        )
        for k in flat_s:
            out.pop(k, None)
    if flat_o:
        out["objective"] = _merge_section_prefer_filled(
            out.get("objective"),
            flat_o,
            string_field="segni_clinici",
        )
        for k in flat_o:
            out.pop(k, None)
    return out


# Peer district headers mashed into one O prose line (153/248 segni class).
# Map-time split only — not soap_o_loop_clean demash pattern expansion.
_RX_O_PEER_DISTRICT_MID = re.compile(
    r"(?ix)"
    r"(?<=[\s.;,])"  # mid-prose (not field start)
    r"(?:[-•*]\s*)?"
    r"(?P<header>"
    r"(?:ginocchi\w*|anca|coxofemoral\w*|spalla|scapola|cervical\w*|collo|nuca|"
    r"lombare|lomb\w*|dorsal\w*|toracic\w*|sacro|sacrale|bacino|gomito|"
    r"polso(?:\s+mano)?|mano|cavigli\w*|piede|alluce|tallone|atm|"
    r"mandibol\w*|mascell\w*|trigemin\w*|cranio|capo|testa|rachide|gamba|"
    r"gluteo|natic\w*|arto\s+superiore|arto\s+inferiore|generale)"
    r"(?:\s+(?:destro|sinistro|destra|sinistra|dx|sx|bilateral\w*))?"
    r")\s*:\s*"
)


def _split_o_peer_district_prose(text: str) -> str:
    """
    Grezzo/map hygiene: peer ``Distretto:`` labels on one line → newline bullets.

    Stops 153/248-class mash (``Cervicale: … Ginocchio: …``) at extraction —
    not a post-phase demash scrub extension.
    """
    s = str(text or "")
    if not s.strip() or ":" not in s:
        return s
    lines = s.replace("\r\n", "\n").split("\n")
    out_lines: List[str] = []
    for ln in lines:
        if not ln.strip():
            out_lines.append(ln)
            continue
        matches = list(_RX_O_PEER_DISTRICT_MID.finditer(ln))
        if not matches:
            out_lines.append(ln)
            continue
        parts: List[str] = []
        lead = ln[: matches[0].start()].rstrip()
        if lead:
            # Bulletize leading Distretto: body when present.
            m0 = re.match(
                r"(?i)^(?P<bullet>[-•*]\s*)?(?P<h>[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?)"
                r"\s*:\s*(?P<body>.*)$",
                lead.strip(),
            )
            if m0:
                body0 = (m0.group("body") or "").strip(" .;")
                parts.append(f"- {m0.group('h').strip()}: {body0}".rstrip())
            else:
                parts.append(lead.strip())
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(ln)
            body = ln[m.end() : end].strip(" .;")
            parts.append(f"- {m.group('header').strip()}: {body}".rstrip())
        out_lines.extend(p for p in parts if str(p).strip())
    joined = "\n".join(out_lines)
    joined = re.sub(r"[ \t]{2,}", " ", joined)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def _coerce_o_prose_field(val: Any) -> str:
    """
    Extraction hygiene for Objective text fields.

    Gemini sometimes emits JSON arrays or Python list-repr into string fields
    (843-class: ``Cervicale: ['Limitazione…``). Prefer clinical prose string.
    Also splits peer Distretto: mash on one line (153/248) at map time.
    Not a post-phase demash pattern scrub — map-time coerce only.
    """
    if isinstance(val, list):
        joined = _bullet_join(val)
        if joined:
            return _split_o_peer_district_prose(joined)
        return _split_o_peer_district_prose(
            "\n".join(str(x).strip() for x in val if str(x).strip())
        )
    s = str(val or "").strip()
    if not s:
        return ""
    # Distretto: ['frase']  /  Distretto: ["frase"]
    s2 = re.sub(
        r"""(?ix)(:\s*)\[\s*['\"]([^'\"\]]+)['\"]\s*\]""",
        r"\1\2",
        s,
    )
    # Whole-field list repr
    s2 = re.sub(
        r"""(?ix)^\s*\[\s*['\"]([^'\"\]]+)['\"]\s*\]\s*$""",
        r"\1",
        s2,
    )
    # Truncated open list after colon: Cervicale: ['Limitazione…
    s2 = re.sub(r"""(?ix)(:\s*)\[\s*['\"]""", r"\1", s2)
    s2 = re.sub(r"""['\"]\s*\]\s*$""", "", s2)
    return _split_o_peer_district_prose(s2.strip())


def _ensure_objective_text_fields(obj: Dict[str, Any]) -> Dict[str, Any]:
    """Alias comuni Gemini → campi O app."""
    if not isinstance(obj, dict):
        return {}
    out = dict(obj)
    if not _first_nonempty_text(out.get("segni_clinici")):
        alt = _pick_aliased_text(
            out,
            "segni",
            "findings",
            "esame_obiettivo",
            "esame",
            "reperti",
            "objective_text",
            "note_esame",
            "O",
            "o",
        )
        if alt:
            out["segni_clinici"] = alt
    if not _first_nonempty_text(out.get("limitazioni_funzionali")):
        alt = _pick_aliased_text(
            out,
            "limitazioni",
            "functional_limitations",
            "limitazione_funzionale",
            "funzionale",
        )
        if alt:
            out["limitazioni_funzionali"] = alt
    # Coerce list / list-repr → clinical prose (extraction, not demash scrub).
    for _ok in ("segni_clinici", "limitazioni_funzionali", "note_esame"):
        if _ok in out and out.get(_ok) not in (None, "", [], {}):
            coerced = _coerce_o_prose_field(out.get(_ok))
            if coerced:
                out[_ok] = coerced
    oe = out.get("osservazioni_esame")
    if isinstance(oe, str) and oe.strip():
        out["osservazioni_esame"] = [_coerce_o_prose_field(oe.strip())]
    elif isinstance(oe, list) and any(str(x).strip() for x in oe):
        out["osservazioni_esame"] = [
            _coerce_o_prose_field(x) for x in oe if str(x).strip()
        ]
        out["osservazioni_esame"] = [x for x in out["osservazioni_esame"] if x]
    elif not (isinstance(oe, list) and any(str(x).strip() for x in oe)):
        alt_list = out.get("osservazioni") or out.get("notes") or out.get("reperti_esame")
        if isinstance(alt_list, list) and any(str(x).strip() for x in alt_list):
            out["osservazioni_esame"] = [
                _coerce_o_prose_field(x) for x in alt_list if str(x).strip()
            ]
            out["osservazioni_esame"] = [x for x in out["osservazioni_esame"] if x]
        else:
            alt = _first_nonempty_text(alt_list)
            if alt:
                out["osservazioni_esame"] = [_coerce_o_prose_field(alt)]
    return out


def _normalize_tipo_list(items: Any) -> None:
    if not isinstance(items, list):
        return
    for it in items:
        if not isinstance(it, dict) or "tipo" not in it:
            continue
        t = str(it.get("tipo") or "").strip().lower()
        if t.startswith("att"):
            it["tipo"] = "attuale"
        elif t.startswith("preg"):
            it["tipo"] = "pregresso"


def _section_has_text(section: Any, *keys: str) -> bool:
    if not isinstance(section, dict):
        return False
    for k in keys:
        v = section.get(k)
        if isinstance(v, str) and v.strip():
            return True
        if isinstance(v, list) and any(str(x).strip() for x in v):
            return True
    return False


def soap_risultato_has_s_and_o(risultato: Any) -> bool:
    """True se S e O hanno contenuto testuale (anti empty-catastrophe post-map)."""
    if not isinstance(risultato, dict):
        return False
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    s_ok = _section_has_text(
        sub, "descrizione_sintomi", "storia_clinica", "sintomi_riferiti"
    )
    o_ok = _section_has_text(
        obj,
        "segni_clinici",
        "limitazioni_funzionali",
        "osservazioni_esame",
    )
    return bool(s_ok and o_ok)


def _objective_has_mid_truncation(obj: Any) -> bool:
    """True se O contiene stub Texture/parentesi aperte tipici di MAX_TOKENS."""
    if not isinstance(obj, dict):
        return False
    blobs: List[str] = []
    for k in ("segni_clinici", "limitazioni_funzionali", "note_esame"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            blobs.append(v)
    oe = obj.get("osservazioni_esame")
    if isinstance(oe, list):
        blobs.extend(str(x) for x in oe if x)
    elif isinstance(oe, str) and oe.strip():
        blobs.append(oe)
    for b in blobs:
        if text_looks_mid_truncated(b):
            return True
        t = str(b).strip()
        if not t:
            continue
        if re.search(
            r"(?i)\btexture\s+changes?\s*\([^)]{0,40}$",
            t,
        ):
            return True
        if re.search(
            r"(?i)^(?:[-•*]?\s*)?(?:texture\s+changes?|tenderness|asymmetry)\s*"
            r"(?:\([^)]*)?\.?\s*$",
            t,
        ):
            return True
    return False


_RX_MID_TRUNC_TRAILING_FUNC = re.compile(
    r"(?i)\b(di|da|con|per|a|in|su|tra|del|della|delle|dei|degli|dello|"
    r"la|il|lo|le|gli|un|una|uno|e|ed|o|oppure|che|come|dopo|prima|"
    r"senza|verso|durante|mentre|quando|dove|anche|più|meno)\s*$"
)
_RX_MID_TRUNC_ENDS_ALPHA = re.compile(r"[a-zàèéìòùA-ZÀÈÉÌÒÙ]{3,}$")


def text_looks_mid_truncated(text: Any) -> bool:
    """
    True se il testo sembra tagliato a metà (MAX_TOKENS / json-repair garbage).

    Heuristic corpus-general: parentesi sbilanciate, coda su congiunzione/prep,
    fine senza punteggiatura su prosa lunga.
    """
    t = str(text or "").strip()
    if not t:
        return False
    if t.count("(") > t.count(")"):
        return True
    if t.count("[") > t.count("]"):
        return True
    if t.count("{") > t.count("}"):
        return True
    if t.endswith(("-", ",", ";", "/", "\\", "…")):
        return True
    # Coda su prep/congiunzione tipica di MAX_TOKENS (anche frammenti corti).
    if not re.search(r"[.!?…:]\s*$", t) and _RX_MID_TRUNC_TRAILING_FUNC.search(t):
        # Evita falsi positivi su etichette monoverbo («con», «media»).
        if len(t.split()) >= 3 or len(t) >= 20:
            return True
    # Ultima riga bullet: solo se coda funzionale (non flaggare APR completi senza punto).
    if "\n" in t or t.lstrip().startswith(("-", "•", "*")):
        last_ln = t.replace("\r\n", "\n").split("\n")[-1].strip()
        if last_ln.startswith(("-", "•", "*")) and len(last_ln) >= 16:
            body = re.sub(r"^[-•*]\s*", "", last_ln)
            if (
                body
                and not re.search(r"[.!?…:]\s*$", body)
                and _RX_MID_TRUNC_TRAILING_FUNC.search(body)
                and (len(body.split()) >= 3 or len(body) >= 16)
            ):
                return True
    return False


def _iter_section_text_blobs(section: Any, *keys: str) -> List[str]:
    if not isinstance(section, dict):
        return []
    blobs: List[str] = []
    for k in keys:
        v = section.get(k)
        if isinstance(v, str) and v.strip():
            blobs.append(v)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str) and x.strip():
                    blobs.append(x)
                elif isinstance(x, dict):
                    for dk in ("descrizione", "testo", "sintesi_interpretativa", "problema"):
                        s = str(x.get(dk) or "").strip()
                        if s:
                            blobs.append(s)
                            break
    return blobs


def critical_fields_mid_truncated(risultato: Any) -> bool:
    """
    True se campi critici (S/O/A/P o APR) hanno tagli mid-sentence.

    Usato per rifiutare json-repair che «chiude» JSON ma lascia garbage clinico.
    """
    if not isinstance(risultato, dict):
        return False
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        soap = risultato if isinstance(risultato.get("subjective"), dict) else {}
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    pla = soap.get("plan") if isinstance(soap.get("plan"), dict) else {}
    if _objective_has_mid_truncation(obj):
        return True
    for blob in _iter_section_text_blobs(
        sub,
        "descrizione_sintomi",
        "storia_clinica",
        "fattori_aggravanti",
        "fattori_allevianti",
        "medicazioni_attuali",
    ):
        if text_looks_mid_truncated(blob):
            return True
    for blob in _iter_section_text_blobs(
        ass,
        "priorita_clinica",
        "problemi_clinici",
        "ipotesi_diagnostiche",
        "osservazioni_chiave",
        "valutazione_interpretativa",
    ):
        if text_looks_mid_truncated(blob):
            return True
    for blob in _iter_section_text_blobs(
        pla,
        "monitoraggio",
        "interventi_in_seduta",
        "esercizi_autocura",
        "esami_da_prescrivere",
        "monitoraggio_followup",
        "raccomandazioni_immediate",
        "suggerimenti_terapeutici",
    ):
        if text_looks_mid_truncated(blob):
            return True
    return False


def strip_truncated_ap_icd_fragments(
    risultato: Any,
    *,
    clear_icd: bool = True,
) -> bool:
    """
    Su accept MAX_TOKENS con S+O usabili: azzera solo A/P **mid-cut** e ICD
    frammentati. Non svuotare Plan/Assessment usabili solo perché ``clear_icd``
    (Copia-Copia OAP: monolite P deve restare se non troncato).
    """
    if not isinstance(risultato, dict):
        return False
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        if isinstance(risultato.get("subjective"), dict):
            soap = risultato
        else:
            return False
    changed = False
    ass = soap.get("assessment")
    if isinstance(ass, dict) and ass:
        blobs = _iter_section_text_blobs(
            ass,
            "priorita_clinica",
            "problemi_clinici",
            "ipotesi_diagnostiche",
            "osservazioni_chiave",
            "valutazione_interpretativa",
        )
        # Solo mid-cut: keep usable A (CC monolite). ICD still cleared below.
        if blobs and any(text_looks_mid_truncated(b) for b in blobs):
            keep_num = {}
            for nk in ("vah", "vas_medio", "phs", "scc", "score_complessita"):
                if nk in ass and ass.get(nk) is not None:
                    keep_num[nk] = ass.get(nk)
            soap["assessment"] = keep_num
            changed = True
    pla = soap.get("plan")
    if isinstance(pla, dict) and pla:
        blobs = _iter_section_text_blobs(
            pla,
            "monitoraggio",
            "interventi_in_seduta",
            "esercizi_autocura",
            "esami_da_prescrivere",
            "monitoraggio_followup",
            "raccomandazioni_immediate",
            "suggerimenti_terapeutici",
        )
        # Keep usable monolite P; wipe only when mid-truncated.
        if blobs and any(text_looks_mid_truncated(b) for b in blobs):
            soap["plan"] = {}
            changed = True
    # S: strip solo campi mid-cut (non svuotare descrizione_sintomi).
    sub = soap.get("subjective")
    if isinstance(sub, dict):
        for k in (
            "fattori_aggravanti",
            "fattori_allevianti",
            "medicazioni_attuali",
            "storia_clinica",
        ):
            v = sub.get(k)
            if not isinstance(v, str) or not v.strip():
                continue
            if "\n" in v or re.search(r"^\s*[-•*]\s*", v, re.M):
                # APR multi-bullet: drop solo righe mid-cut, non azzerare il campo intero.
                lines = v.replace("\r\n", "\n").split("\n")
                nonempty = [ln for ln in lines if ln.strip()]
                kept = [ln for ln in nonempty if not text_looks_mid_truncated(ln)]
                if len(kept) < len(nonempty):
                    sub[k] = "\n".join(kept).strip()
                    changed = True
            elif text_looks_mid_truncated(v):
                sub[k] = ""
                changed = True
    if clear_icd:
        for ik in ("classificazione_icd", "codici_icd", "codici"):
            raw = risultato.get(ik)
            if isinstance(raw, list) and raw:
                # Scarta voci incomplete/garbage; se tutte sospette → []
                cleaned = []
                for c in raw:
                    if not isinstance(c, dict):
                        continue
                    cond = str(c.get("condizione") or c.get("descrizione") or "").strip()
                    codice = str(c.get("codice") or "").strip()
                    if text_looks_mid_truncated(cond) or text_looks_mid_truncated(codice):
                        changed = True
                        continue
                    if not cond and not codice:
                        changed = True
                        continue
                    cleaned.append(c)
                if len(cleaned) != len(raw):
                    risultato[ik] = cleaned
                    changed = True
                # Su skip trunc preferisci ICD in post anche se frammenti «ok»
                if clear_icd and risultato.get(ik):
                    risultato[ik] = []
                    changed = True
    if changed:
        risultato["_soap_stripped_trunc_ap_icd"] = True
        if isinstance(risultato.get("analisi_soap"), dict):
            risultato["analisi_soap"]["_soap_stripped_trunc_ap_icd"] = True
        elif soap is risultato:
            risultato["_soap_stripped_trunc_ap_icd"] = True
    return changed


def soap_salvage_structure_ok(soap_or_risultato: Any) -> bool:
    """
    True se dopo repair/polish la SOAP ha struttura usabile (S+O, niente stub O troncati).

    Usato per demote banner: MAX_TOKENS salvaged ≠ nota inutilizzabile.
    Non marca «strutturalmente completa» se A/P/S hanno tagli mid-sentence.
    """
    if not isinstance(soap_or_risultato, dict):
        return False
    soap = soap_or_risultato
    if isinstance(soap_or_risultato.get("analisi_soap"), dict):
        soap = soap_or_risultato["analisi_soap"]
    if not isinstance(soap, dict):
        return False
    wrap = {"analisi_soap": soap}
    if not soap_risultato_has_s_and_o(wrap):
        return False
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    if _objective_has_mid_truncation(obj):
        return False
    if critical_fields_mid_truncated(wrap):
        return False
    return True


def soap_risultato_has_nonempty_s(risultato: Any) -> bool:
    """True se Subjective ha almeno descrizione_sintomi / storia non vuote."""
    if not isinstance(risultato, dict):
        return False
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return _section_has_text(
        sub, "descrizione_sintomi", "storia_clinica", "sintomi_riferiti"
    )


# Token alfabetici lunghi con giuntura tipica (anti "barcollareritardo").
# Non flagga termini clinici lunghi monolitici (es. temporomandibolare).
_RX_S_LONG_ALPHA = re.compile(r"[A-Za-zÀ-ÿ]{14,}")
_S_GLUE_STEMS = (
    "ritardo",
    "vibrazion",
    "barcoll",
    "bottigl",
    "trabocc",
    "sensazion",
    "formicol",
    "orecchio",
    "cervical",
    "spalla",
    "ginocchi",
    "instabil",
    "ubriac",
    "sbarell",
)


def _browser_descrizione_sintomi_text(risultato: Any) -> str:
    if not isinstance(risultato, dict):
        return ""
    soap = risultato.get("analisi_soap")
    if not isinstance(soap, dict):
        soap = risultato if isinstance(risultato.get("subjective"), dict) else {}
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((sub or {}).get("descrizione_sintomi") or "").strip()


def _browser_s_has_glued_tokens(ds: str) -> bool:
    """True se compaiono token concatenati (due stem clinici senza spazio)."""
    if not ds:
        return False
    for m in _RX_S_LONG_ALPHA.finditer(ds):
        tok = m.group(0)
        if "-" in tok:
            continue
        low = tok.lower()
        hits = [s for s in _S_GLUE_STEMS if s in low]
        if len(hits) >= 2:
            return True
        for s in hits:
            if low.find(s) >= 4:
                return True
    return False


def browser_s_under_extracted(
    risultato: Any,
    *,
    grezzo_chars: int = 0,
) -> bool:
    """
    True se descrizione_sintomi è stub/collassata rispetto al grezzo.

    Usato dal gate Accept/Retry Approccio A: non riscrivere S a valle,
    ma rifiutare una prima generazione troppo magra e ritentare 1x.
    """
    ds = _browser_descrizione_sintomi_text(risultato)
    if not ds:
        return True
    if _browser_s_has_glued_tokens(ds):
        return True
    if browser_s_is_telegraphic_mash(ds):
        return True
    n = len(ds)
    g = int(grezzo_chars or 0)
    if g >= 12000 and n < 280:
        return True
    if g >= 6000 and n < 220:
        return True
    if g >= 2500 and n < 160:
        return True
    # Senza grezzo: solo glue/vuoto (già gestiti sopra) — no soglia assoluta
    return False


def _browser_storia_clinica_text(risultato: Any) -> str:
    if not isinstance(risultato, dict):
        return ""
    soap = risultato.get("analisi_soap") if isinstance(risultato.get("analisi_soap"), dict) else None
    if not isinstance(soap, dict):
        soap = risultato if isinstance(risultato.get("subjective"), dict) else {}
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((sub or {}).get("storia_clinica") or "").strip()


def browser_storia_has_stub_frammenti(risultato: Any) -> bool:
    """
    Soft gate Approccio A: True se ``storia_clinica`` ha troppi bullet monchi/meta.

    Esempi: «Cinque anni», «Ha effettuato», «Nessuna specificata», «Non ricostruita»,
    leak «conosciuto il terapista». Non riscrive: rifiuta → retry 1x.
    """
    sc = _browser_storia_clinica_text(risultato)
    if not sc:
        return False
    try:
        from core.soap_extract_quality import _e_frammento_apr_da_scartare
    except Exception:
        return False
    bullets: list[str] = []
    for ln in sc.replace("\r\n", "\n").split("\n"):
        m = re.match(r"^\s*[-•*]\s*(.+)$", ln.strip())
        if m:
            bullets.append(m.group(1).strip())
    if not bullets:
        # Prosa monolinea: valuta pezzi spezzati da « - » / «; »
        parts = [p.strip() for p in re.split(r"\s+-\s+|;\s*", sc) if p.strip()]
        bullets = parts if len(parts) >= 2 else [sc]
    if len(bullets) < 2:
        return bool(bullets) and _e_frammento_apr_da_scartare(bullets[0])
    bad = sum(1 for b in bullets if _e_frammento_apr_da_scartare(b))
    # ≥2 stub, oppure ≥40% dei bullet monchi (min 2 bullet)
    if bad >= 2:
        return True
    if len(bullets) >= 4 and bad / len(bullets) >= 0.4:
        return True
    return False


def browser_response_usable_for_accept(
    risultato: Any,
    *,
    grezzo_chars: int = 0,
) -> bool:
    """
    Gate accettazione risposta browser (prima chiamata / best-of).

    Richiede S non vuota e non sotto-estratta. **Non** richiede O: sul grezzo
    O può essere magra e un retry forzato (come 367) rischia salvage.
    Rifiuta anche ``storia_clinica`` con frammenti/placeholder evidenti.
    Rifiuta S mash ASR/inventario/soft-telegraphic (mai usable=True su mush).
    """
    if not soap_risultato_has_nonempty_s(risultato):
        return False
    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return False
    if browser_storia_has_stub_frammenti(risultato):
        return False
    if browser_s_is_telegraphic_mash(risultato):
        return False
    return True


def count_browser_icd(risultato: Any) -> int:
    """Conteggio voci non vuote in ``classificazione_icd`` / ``codici_icd``."""
    if not isinstance(risultato, dict):
        return 0
    raw = (
        risultato.get("classificazione_icd")
        or risultato.get("codici_icd")
        or risultato.get("codici")
        or []
    )
    if not isinstance(raw, list):
        return 0
    n = 0
    for c in raw:
        if not isinstance(c, dict):
            continue
        label = (
            c.get("codice")
            or c.get("codice_icd11")
            or c.get("codice_icf")
            or c.get("descrizione")
            or c.get("condizione")
            or ""
        )
        if str(label).strip():
            n += 1
    return n


def browser_salvage_s_from_candidates(
    winner: Any,
    donors: List[Any],
    *,
    grezzo_chars: int = 0,
) -> Tuple[Any, bool]:
    """
    Se il winner ha S sotto-estratta/glued, copia prosa S più ricca da un donor
    (tipico: prima risposta MAX_TOKENS con S buona + retry completo ma stub).

    Non tocca O/A/P/ICD del winner — solo campi subjective testuali più lunghi.
    """
    if not isinstance(winner, dict):
        return winner, False
    w_ds = _browser_descrizione_sintomi_text(winner)
    need = browser_s_under_extracted(winner, grezzo_chars=grezzo_chars)
    best_donor = None
    best_len = len(w_ds)
    for d in donors or []:
        if not isinstance(d, dict) or d is winner:
            continue
        ds = _browser_descrizione_sintomi_text(d)
        if _browser_s_has_glued_tokens(ds):
            continue
        if len(ds) < best_len + 80:
            continue
        # Donor deve essere prosa davvero ricca su grezzo lungo
        g = int(grezzo_chars or 0)
        if g >= 6000 and len(ds) < 220:
            continue
        if g >= 12000 and len(ds) < 280:
            continue
        # Non salvare S monolitica (dump grezzo) sul winner.
        try:
            if len(ds) > browser_ds_hard_cap_chars():
                continue
        except Exception:
            if len(ds) > 3500:
                continue
        # Soft target = budget tipico, non preferenza lean-over-rich.
        # Tra due donor sotto hard-cap, preferisci coverage/lunghezza clinica.
        best_donor = d
        best_len = len(ds)
    if best_donor is None:
        return winner, False
    if not need and len(w_ds) >= int(best_len * 0.7):
        return winner, False
    try:
        import copy

        out = copy.deepcopy(winner)
    except Exception:
        out = dict(winner)
    w_soap = out.get("analisi_soap")
    if not isinstance(w_soap, dict):
        w_soap = {}
        out["analisi_soap"] = w_soap
    w_sub = w_soap.get("subjective")
    if not isinstance(w_sub, dict):
        w_sub = {}
        w_soap["subjective"] = w_sub
    d_soap = best_donor.get("analisi_soap")
    d_sub = d_soap.get("subjective") if isinstance(d_soap, dict) else {}
    if not isinstance(d_sub, dict):
        return winner, False
    changed = False
    for k in (
        "descrizione_sintomi",
        "storia_clinica",
        "fattori_aggravanti",
        "fattori_allevianti",
        "medicazioni_attuali",
    ):
        dv = str(d_sub.get(k) or "").strip()
        wv = str(w_sub.get(k) or "").strip()
        if len(dv) > len(wv) + 40:
            w_sub[k] = dv
            changed = True
    if not changed:
        return winner, False
    out["_soap_s_salvaged_from_candidate"] = True
    return out, True


def score_browser_risultato(
    risultato: Any,
    *,
    truncated: bool = False,
    grezzo_chars: int = 0,
) -> int:
    """Punteggio grezzo per scegliere il migliore tra prima risposta e retry."""
    if not isinstance(risultato, dict):
        return 0
    score = 0
    if soap_risultato_has_nonempty_s(risultato):
        score += 10
    if soap_risultato_has_s_and_o(risultato):
        score += 5
    try:
        soap = risultato.get("analisi_soap") or {}
        if isinstance(soap, dict):
            sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
            ds = str((sub or {}).get("descrizione_sintomi") or "")
            # Premia densità clinica fino al hard-cap; soft target non penalizza
            # S ricca vs lean. Solo dump oltre hard-cap è scoraggiato.
            try:
                _ds_cap = browser_ds_hard_cap_chars()
            except Exception:
                _ds_cap = 3500
            if 0 < len(ds) <= _ds_cap:
                score += min(30, max(0, len(ds) // 50))
            elif len(ds) > _ds_cap:
                # Penalizza S monolitica (dump grezzo): non deve battere un S+O completo.
                score -= 35
            # Bonus copertura multi-dominio (completa multi-sede > stub dominante).
            _dom_hits = 0
            _low_ds = ds.lower()
            for _tok in (
                "cervic",
                "lomb",
                "spall",
                "ginocch",
                "pied",
                "mastic",
                "mandib",
                "mano",
                "anca",
            ):
                if _tok in _low_ds:
                    _dom_hits += 1
            if _dom_hits >= 2:
                score += min(15, _dom_hits * 4)
            # Incomplete S+O: penalizza solo se anche truncated (MAX_TOKENS mid-map).
            if truncated and browser_map_so_incomplete(risultato):
                score -= 20
            # Premia struttura A/P presente (anti winner con solo S parziale).
            ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
            pla = soap.get("plan") if isinstance(soap.get("plan"), dict) else {}
            if _section_has_text(ass, "priorita_clinica", "problemi_clinici", "diagnosi"):
                score += 8
            if _section_has_text(pla, "monitoraggio", "terapie", "interventi", "piano"):
                score += 5
            obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
            if _objective_has_mid_truncation(obj):
                score -= 25
            if critical_fields_mid_truncated(risultato):
                # Mid-cut A/P/S: non coronare come «completo» anche se score S alto.
                score -= 40
            if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
                score -= 45
    except Exception:
        pass
    n_icd = count_browser_icd(risultato)
    if n_icd > 0:
        # Preferisci sempre un JSON con sezione ICD/ICF (anti-regressione 373).
        score += 25 + min(20, n_icd * 3)
    if truncated:
        # Penalità forte: un candidato MAX_TOKENS non deve battere un completo
        # anche se la prosa S è leggermente più lunga.
        score -= 60
    return score


def browser_candidate_rank_key(
    *,
    usable: bool,
    truncated: bool,
    score: int,
    n_icd: int = 0,
) -> Tuple[int, int, int, int, int]:
    """
    Chiave di ordinamento best-of browser_grezzo.

    Ordine: usable → non-troncato → ha ICD → score → n_icd.
    """
    return (
        1 if usable else 0,
        0 if truncated else 1,
        1 if n_icd > 0 else 0,
        int(score or 0),
        int(n_icd or 0),
    )


def select_best_browser_candidate(
    candidates: List[Tuple[Any, ...]],
) -> Optional[Tuple[Any, ...]]:
    """
    Sceglie il miglior candidato ``(score, resp, usable[, truncated[, n_icd]])``.

    Mai preferire un MAX_TOKENS su un completo; preferire ICD non vuoto a parità.
    """
    if not candidates:
        return None
    normalized: List[Tuple[Any, ...]] = []
    for t in candidates:
        if not t:
            continue
        score = int(t[0] or 0) if len(t) > 0 else 0
        resp = t[1] if len(t) > 1 else None
        usable = bool(t[2]) if len(t) > 2 else False
        truncated = bool(t[3]) if len(t) > 3 else False
        n_icd = int(t[4]) if len(t) > 4 else 0
        normalized.append((score, resp, usable, truncated, n_icd))
    if not normalized:
        return None
    normalized.sort(
        key=lambda t: browser_candidate_rank_key(
            usable=t[2], truncated=t[3], score=t[0], n_icd=t[4]
        ),
        reverse=True,
    )
    return normalized[0]


def browser_response_needs_retry(
    *,
    txt: str = "",
    json_str: str = "",
    risultato: Any = None,
    parse_ok: bool = False,
    grezzo_chars: int = 0,
) -> bool:
    """True se la prima risposta browser va ritentata (vuota / JSON invalido / S magra)."""
    if not (txt or "").strip():
        return True
    if not (json_str or "").strip():
        return True
    if not parse_ok:
        return True
    if not soap_risultato_has_nonempty_s(risultato):
        return True
    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return True
    return False


def _browser_anti_shrink_normalize_extra(text: str) -> str:
    """Normalizza patch inventario a frase prosa (no bullet Distretto:)."""
    s = str(text or "").strip()
    if not s:
        return ""
    s = re.sub(r"^\s*[-•*]\s*", "", s).strip()
    # «Cervicale: dolore…» → body (inventario già evidence-gated)
    m = re.match(
        r"(?i)^(cervicale|lombare|dorso[\s\-]?lombare|spalla|ginocchio|piede|"
        r"mano|masticazione|mandibolare|voce|anca)"
        r"(?:\s+(?:sinistr\w*|destr\w*))?\s*:\s*(.+)$",
        s,
    )
    if m:
        body = (m.group(2) or "").strip()
        if body:
            s = body
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    if s and not s.endswith((".", "!", "?")):
        s += "."
    return s


def _browser_s_thin_vs_inventory(
    ds: str,
    *,
    grezzo_domains: set,
    covered: set,
) -> bool:
    """
    True se la S è troppo scheletrica rispetto all'inventario grezzo.

    Lean inventario LLM ≠ S scheletrica: su grezzo multi-dominio una DS corta
    o a bassa coverage va ricostruita da inventario (evidence-gated).
    """
    n_g = len(grezzo_domains or ())
    if n_g < 2:
        return False
    cov_set = set(covered or ()) & set(grezzo_domains or ())
    cov = len(cov_set) / float(n_g)
    n_ds = len(str(ds or "").strip())
    missing = n_g - len(cov_set)
    if n_g >= 3 and cov < 0.55:
        return True
    if n_g >= 3 and n_ds < 900 and cov < 0.9:
        return True
    if n_g >= 2 and n_ds < 500 and missing >= 1:
        return True
    return False


def _browser_rebuild_ds_from_inventory(transcript: str, lead: str = "") -> str:
    """
    Seed inventario (+ lead Gemini pulito se clinico) — solo fatti attestati.

    Preferisce prosa canone da ``build_prosa_s_da_inventario``; se l'output è
    ancora mash telegrafico di atomi HPI («dopo incidente. dolore notturno.»),
    rifiuta il rebuild (stringa vuota) invece di emettere il mash.
    """
    seed = ""
    try:
        from core.s_completezza_motor import build_prosa_s_da_inventario

        seed = str(build_prosa_s_da_inventario(transcript, lead="") or "").strip()
    except Exception:
        seed = ""
    if not seed:
        try:
            from core.soap_s_agent import _seed_descrizione_from_inventory
        except Exception:
            return ""
        seed = str(_seed_descrizione_from_inventory(transcript) or "").strip()
    if not seed:
        return ""
    lead_s = str(lead or "").strip()
    if lead_s:
        try:
            from core.soap_extract_quality import (
                lead_s_e_telegraphic_asr_mash,
                strip_dialogo_asr_da_s_text,
                testo_e_dump_dialogo_asr_s,
            )

            lead_s = strip_dialogo_asr_da_s_text(lead_s) or ""
            if lead_s and (
                testo_e_dump_dialogo_asr_s(lead_s)
                or lead_s_e_telegraphic_asr_mash(lead_s)
            ):
                # Non glueare ASR telegrafico davanti all'inventario (mash ripetuto).
                lead_s = ""
        except Exception:
            pass
        # Solo 1–2 frasi di testa (motivo), non mash
        if lead_s:
            parts = re.split(r"(?<=[.!?])\s+", lead_s)
            lead_s = " ".join(parts[:2]).strip()
            if len(lead_s) > 420:
                lead_s = clamp_browser_descrizione_sintomi_text(lead_s, max_chars=420)
            # Dopo il taglio frasi: ri-check telegrafico (es. 1 frase lunga ASR)
            try:
                from core.soap_extract_quality import lead_s_e_telegraphic_asr_mash

                if lead_s_e_telegraphic_asr_mash(lead_s):
                    lead_s = ""
            except Exception:
                pass
    if lead_s and lead_s.lower() not in seed.lower()[:120]:
        out = (lead_s.rstrip(".") + ". " + seed).strip()
    else:
        out = seed
    try:
        from core.soap_extract_quality import (
            descrizione_sintomi_e_browser_grezzo_mash,
            strip_dialogo_asr_da_s_text,
        )

        out = strip_dialogo_asr_da_s_text(out) or out
        # Rifiuta mash inventario/ASR telegrafico (meglio thin S che dump atomi)
        if descrizione_sintomi_e_browser_grezzo_mash(out):
            logger.warning(
                "browser_grezzo rebuild inventory: refuse telegraphic mash "
                "(chars=%s)",
                len(out),
            )
            return ""
    except Exception:
        pass
    return out.strip()


_RX_BROWSER_DS_NOISE_CLAUSE = re.compile(
    r"(?i)(?:^|[.!?]\s+)("
    r"(?:per[oò]\s+)?non\s+si\s+sta\s+ripristinando\b[^.!?]*|"
    r"quindi\s+io\s+vedo\b[^.!?]*|"
    r"quindi\s+sto\b[^.!?]*|"
    r"ma\s+veramente\s+io\b[^.!?]*|"
    r"io\s+che\s+(?:facevo|faccio)\b[^.!?]*|"
    r"io\s+vedo\s+che\b[^.!?]*|"
    r"altezza\s+\d[^.!?]*|"
    r"quadro\s+di\s+accesso\b[^.!?]*|"
    r"questa\s+[eè]\s+la\s+massima\s+mobilit[^.!?]*"
    r")(?=[.!?]|$)"
)


def _browser_trim_ds_noise_for_room(text: str, *, need_chars: int) -> str:
    """
    Se serve spazio per extras clinici, toglie prima code/rumore non clinico
    (io vedo, intake) invece di droppare domini/concomitanti.
    """
    s = str(text or "").strip()
    if not s or need_chars <= 0:
        return s
    if len(s) <= need_chars:
        return s
    cleaned = _RX_BROWSER_DS_NOISE_CLAUSE.sub(".", s)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    cleaned = re.sub(r"\s+([.!?])", r"\1", cleaned).strip(" .")
    if cleaned and cleaned[-1] not in ".!?":
        cleaned += "."
    if len(cleaned) <= need_chars:
        return cleaned
    # Taglia coda a fine frase privilegiando la testa (motivo)
    return clamp_browser_descrizione_sintomi_text(cleaned, max_chars=need_chars)


def apply_browser_s_anti_shrink(
    soap: Any,
    transcript: str = "",
) -> Dict[str, int]:
    """
    Rete di sicurezza post-Gemini su browser_grezzo.

    Se ``descrizione_sintomi`` omette ≥1 dominio, concomitante o path-of-care
    attestato nel grezzo/inventario, appende frasi evidence-gated minime —
    non riscrive tutta la S. Opera anche sotto V1 lock (Approccio A). Non inventa.

    Riusa ``soap_s_agent.analyze_s_gaps`` + linee inventario. Flag hint OFF
    non disattiva questa rete (è indipendente dall'iniezione prompt).
    """
    stats = {
        "domains_added": 0,
        "concomitanti_added": 0,
        "path_added": 0,
        "hpi_added": 0,
        "anca_passeggero_fixed": 0,
        "rebuilt_from_inventory": 0,
        "changed": 0,
        "skipped": 0,
        "path_a_skip": 0,
    }
    if not isinstance(soap, dict):
        stats["skipped"] = 1
        return stats
    # Section-polish Motivo lock: formalized Motivo must not be rebuilt/appended
    # by inventory anti-shrink on persist (254 cervicale drop class).
    if soap.get("_soap_section_polish_motivo_locked"):
        stats["skipped"] = 1
        stats["motivo_polish_lock_skip"] = 1
        logger.info(
            "section_polish Motivo locked: hard-skip anti-shrink / inventory rebuild"
        )
        return stats
    # Path A hermetic: usable phased S must not be rewritten by anti-shrink /
    # inventory rebuild (rival writer vs phase-S prosa).
    try:
        from core.soap_phased_pipeline import path_a_s_owned

        if path_a_s_owned(soap):
            stats["skipped"] = 1
            stats["path_a_skip"] = 1
            logger.info(
                "Path A: hard-skip anti-shrink / inventory rebuild "
                "(S owned by phased phase-S)"
            )
            return stats
    except Exception:
        pass
    tr = str(
        transcript or soap.get("_trascrizione_riferimento") or ""
    ).strip()
    if len(tr) < 60:
        stats["skipped"] = 1
        return stats
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        stats["skipped"] = 1
        return stats
    ds0 = str(sub.get("descrizione_sintomi") or "").strip()
    # Strip dump dialogo/ASR già presente (anche sotto V1) prima del gap-fill
    try:
        from core.soap_extract_quality import strip_dialogo_asr_da_s_text

        cleaned_ds0 = strip_dialogo_asr_da_s_text(ds0)
        if cleaned_ds0 != ds0:
            sub["descrizione_sintomi"] = cleaned_ds0
            ds0 = cleaned_ds0
            stats["changed"] = 1
    except Exception:
        pass
    # Clamp monologo PRIMA di appendere domini (anti 70k salvage → fill).
    try:
        cap = browser_ds_hard_cap_chars()
        if len(ds0) > cap:
            clamped = clamp_browser_descrizione_sintomi_text(ds0, max_chars=cap)
            if clamped and clamped != ds0:
                sub["descrizione_sintomi"] = clamped
                ds0 = clamped
                stats["changed"] = 1
                soap["_soap_ds_hard_capped"] = True
    except Exception:
        pass
    # Seed da inventario se S vuota o stub API (rete di sicurezza corpus-gate)
    if not ds0 or re.search(
        r"(?i)analisi\s+non\s+disponibile|verificare\s+configurazione\s+api",
        ds0,
    ):
        try:
            from core.soap_s_agent import _seed_descrizione_from_inventory

            seed = _seed_descrizione_from_inventory(tr)
            if seed:
                sub["descrizione_sintomi"] = seed
                ds0 = seed
                stats["changed"] = 1
                soap["_soap_browser_s_anti_shrink"] = True
        except Exception:
            pass
    if not ds0:
        stats["skipped"] = 1
        return stats

    try:
        from core.s_clinical_inventory import applica_laterality_apr_s_guard

        if applica_laterality_apr_s_guard(soap, tr):
            stats["changed"] = 1
            ds0 = str(sub.get("descrizione_sintomi") or "").strip()
    except Exception:
        pass

    try:
        from core.soap_s_agent import analyze_s_gaps, _domains_in_text, _norm_domain_set
        from core.s_clinical_inventory import inventario_domini_sintomatici
    except Exception as e:
        logger.debug("browser anti-shrink import skip: %s", e)
        stats["skipped"] = 1
        return stats

    try:
        rep = analyze_s_gaps(tr, soap=soap)
    except Exception as e:
        logger.debug("browser anti-shrink analyze skip: %s", e)
        stats["skipped"] = 1
        return stats

    extras: List[str] = []
    covered = _norm_domain_set(_domains_in_text(ds0))
    try:
        grezzo_doms = _norm_domain_set(inventario_domini_sintomatici(tr) or set())
    except Exception:
        grezzo_doms = set()
    # Continuous Medical Scribe Motivo (Pipeline B / Gemini): prefer append-only
    # gap-fill. Full inventory rebuild drops already-present domains and can
    # inject ASR stubs (245/251 Motivo-before class).
    prefer_append_only = False
    try:
        from core.s_completezza_motor import _ds_is_medical_scribe_prosa

        prefer_append_only = bool(_ds_is_medical_scribe_prosa(ds0))
    except Exception:
        prefer_append_only = False
    # S scheletrica / sporca su grezzo multi-dominio → rebuild inventario
    if (
        grezzo_doms
        and not prefer_append_only
        and _browser_s_thin_vs_inventory(
            ds0, grezzo_domains=grezzo_doms, covered=covered
        )
    ):
        rebuilt = _browser_rebuild_ds_from_inventory(tr, lead=ds0)
        rebuilt_cov = _norm_domain_set(_domains_in_text(rebuilt)) if rebuilt else set()
        better_cov = len(rebuilt_cov & grezzo_doms) > len(covered & grezzo_doms)
        longer_ok = bool(rebuilt) and len(rebuilt) >= max(220, int(len(ds0) * 0.9))
        mash_rebuilt = False
        if rebuilt:
            try:
                from core.soap_extract_quality import (
                    descrizione_sintomi_e_browser_grezzo_mash,
                )

                mash_rebuilt = bool(descrizione_sintomi_e_browser_grezzo_mash(rebuilt))
            except Exception:
                mash_rebuilt = False
        if mash_rebuilt:
            soap["_soap_browser_s_inventory_mash_refused"] = True
            stats["inventory_mash_refused"] = 1
            logger.warning(
                "browser_grezzo anti-shrink: refuse inventory mash rebuild "
                "(chars=%s)",
                len(rebuilt or ""),
            )
        elif rebuilt and (better_cov or longer_ok):
            sub["descrizione_sintomi"] = rebuilt
            ds0 = rebuilt
            covered = _norm_domain_set(_domains_in_text(ds0))
            stats["changed"] = 1
            stats["rebuilt_from_inventory"] = 1
            soap["_soap_browser_s_rebuilt_inventory"] = True
            soap["_soap_browser_s_anti_shrink"] = True
    elif prefer_append_only and grezzo_doms and (
        set(grezzo_doms) - set(covered)
    ):
        soap["_soap_browser_s_append_only"] = True
    seen_extra_low: set = set()
    covered_conc: set = set()
    try:
        from core.s_clinical_inventory import concomitante_coperto_in_testo
    except Exception:
        concomitante_coperto_in_testo = None  # type: ignore

    def _clean_patch(raw: str) -> str:
        p = str(raw or "").strip()
        if not p:
            return ""
        try:
            from core.soap_extract_quality import (
                strip_dialogo_asr_da_s_text,
                testo_e_dump_dialogo_asr_s,
            )
            from core.s_clinical_inventory import snippet_e_asr_chatter

            cleaned_p = strip_dialogo_asr_da_s_text(p) or ""
            if (
                cleaned_p
                and not testo_e_dump_dialogo_asr_s(cleaned_p)
                and not snippet_e_asr_chatter(cleaned_p)
            ):
                return cleaned_p
            if testo_e_dump_dialogo_asr_s(p) or snippet_e_asr_chatter(p):
                # Keep clinical head before first ASR-ish clause when possible.
                head = re.split(r"[,;]", p, maxsplit=1)[0].strip()
                if (
                    head
                    and len(head) >= 18
                    and not snippet_e_asr_chatter(head)
                    and not testo_e_dump_dialogo_asr_s(head)
                ):
                    return head if head.endswith((".", "!", "?")) else head + "."
                return ""
        except Exception:
            pass
        return p

    def _domain_patch_or_minima(dom: str, raw_patch: str) -> str:
        patch = _clean_patch(raw_patch) if raw_patch else ""
        if patch:
            try:
                from core.s_clinical_inventory import snippet_e_asr_chatter

                if snippet_e_asr_chatter(patch):
                    patch = ""
            except Exception:
                pass
        if not patch:
            try:
                from core.s_clinical_inventory import (
                    frase_motivo_dominio_minima,
                    linee_sintomi_inventario_da_grezzo,
                    snippet_e_asr_chatter,
                )
                from core.soap_extract_quality import (
                    strip_dialogo_asr_da_s_text,
                    testo_e_dump_dialogo_asr_s,
                )

                inv = linee_sintomi_inventario_da_grezzo(tr)
                for line in inv.get("sintomi_attuali") or []:
                    line_s = str(line or "").strip()
                    if not line_s:
                        continue
                    cleaned = strip_dialogo_asr_da_s_text(line_s) or ""
                    if (
                        not cleaned
                        or testo_e_dump_dialogo_asr_s(cleaned)
                        or snippet_e_asr_chatter(cleaned)
                    ):
                        continue
                    line_doms = _norm_domain_set(_domains_in_text(cleaned))
                    if dom in line_doms or (
                        dom in ("masticazione", "mandibolare")
                        and line_doms & {"masticazione", "mandibolare"}
                    ):
                        patch = cleaned
                        break
                if not patch:
                    patch = frase_motivo_dominio_minima(tr, dom) or ""
            except Exception:
                patch = ""
        return patch

    for g in rep.gaps or []:
        kind = getattr(g, "kind", "") or ""
        patch = str(getattr(g, "proposed_patch", "") or "").strip()
        if kind == "domain":
            dom = str(getattr(g, "evidence", "") or "").strip().lower()
            if not dom:
                continue
            # Alias già coperto
            if dom in covered:
                continue
            if dom == "mandibolare" and "masticazione" in covered:
                continue
            if dom == "masticazione" and "mandibolare" in covered:
                continue
            patch = _domain_patch_or_minima(dom, patch)
            if not patch:
                continue
            # Frase HPI evidence-gated (anti monologo, ma non stub da 1 riga)
            if len(patch) > 320:
                cut = patch[:320]
                sp = cut.rfind(". ")
                patch = (cut[: sp + 1] if sp > 80 else cut.rsplit(" ", 1)[0]).strip()
            norm = _browser_anti_shrink_normalize_extra(patch)
            if not norm:
                continue
            try:
                from core.soap_extract_quality import testo_e_dump_dialogo_asr_s

                if testo_e_dump_dialogo_asr_s(norm):
                    continue
            except Exception:
                pass
            low = norm.lower()
            if low in seen_extra_low or low in ds0.lower():
                covered = _norm_domain_set(covered | {dom})
                continue
            # Evita doppio masticazione/mandibolare
            if (
                dom in ("masticazione", "mandibolare")
                and _norm_domain_set(_domains_in_text(" ".join(extras)))
                & {"masticazione", "mandibolare"}
            ):
                covered = _norm_domain_set(covered | {dom, "masticazione", "mandibolare"})
                continue
            extras.append(norm)
            seen_extra_low.add(low)
            covered = _norm_domain_set(covered | {dom})
            stats["domains_added"] += 1
        elif kind == "concomitante":
            key = str(getattr(g, "evidence", "") or "").strip().lower()
            if not key or key in covered_conc:
                continue
            if concomitante_coperto_in_testo is not None and concomitante_coperto_in_testo(
                key, ds0 + " " + " ".join(extras)
            ):
                covered_conc.add(key)
                continue
            patch = _clean_patch(patch)
            if not patch:
                continue
            if len(patch) > 160:
                cut = patch[:160]
                sp = cut.rfind(". ")
                patch = (cut[: sp + 1] if sp > 40 else cut.rsplit(" ", 1)[0]).strip()
            norm = _browser_anti_shrink_normalize_extra(patch)
            if not norm:
                continue
            low = norm.lower()
            if low in seen_extra_low or low in ds0.lower():
                covered_conc.add(key)
                continue
            extras.append(norm)
            seen_extra_low.add(low)
            covered_conc.add(key)
            stats["concomitanti_added"] += 1
        elif kind == "path_cura":
            # Prefs: percorso di cure not required in Motivo — skip Motivo glue.
            continue
        elif kind == "hpi_slot":
            if not patch:
                continue
            blob_chk = ds0 + " " + " ".join(extras)
            detail = str(getattr(g, "detail", "") or "")
            if "fans" in detail and re.search(
                r"(?i)(?:antinfiammator|\bfans\b)", blob_chk
            ):
                continue
            if "manipol" in detail and re.search(
                r"(?i)(?:dopo|post)[- ]?manipolaz", blob_chk
            ):
                continue
            patch = _clean_patch(patch) or patch
            if len(patch) > 160:
                cut = patch[:160]
                sp = cut.rfind(". ")
                patch = (cut[: sp + 1] if sp > 40 else cut.rsplit(" ", 1)[0]).strip()
            norm = _browser_anti_shrink_normalize_extra(patch)
            if not norm or norm.lower() in seen_extra_low or norm.lower() in ds0.lower():
                continue
            extras.append(norm)
            seen_extra_low.add(norm.lower())
            stats["hpi_added"] += 1
        elif kind == "anca_passeggero":
            if not patch:
                continue
            if re.search(r"(?i)passegger|compenso", ds0 + " " + " ".join(extras)):
                # Già presentata come passeggero: solo strip flip operata se presente
                continue
            patch = _clean_patch(patch) or patch
            norm = _browser_anti_shrink_normalize_extra(patch)
            if not norm or norm.lower() in seen_extra_low:
                continue
            extras.append(norm)
            seen_extra_low.add(norm.lower())
            stats["anca_passeggero_fixed"] += 1

    # Strip flip «passeggero → anca operata» già in DS (anche senza gap extras)
    try:
        from core.s_clinical_inventory import anca_passeggero_compenso_da_grezzo

        if anca_passeggero_compenso_da_grezzo(tr) and re.search(
            r"(?i)\banca\b.{0,80}(?:operat|protesi)|(?:operat|protesi).{0,80}\banca\b",
            ds0,
        ):
            cleaned_flip = re.sub(
                r"(?i)(?:l['\u2019]?)?anca\s+(?:sinistr\w*|destr\w*)?\s*"
                r"(?:è\s+)?(?:stata\s+)?(?:operat\w*|protesizzata\w*)[^.!]*[.!]?",
                "",
                ds0,
            )
            cleaned_flip = re.sub(r"\s{2,}", " ", cleaned_flip).strip()
            if cleaned_flip and cleaned_flip != ds0:
                ds0 = cleaned_flip
                sub["descrizione_sintomi"] = ds0
                stats["anca_passeggero_fixed"] += 1
                stats["changed"] = 1
    except Exception:
        pass

    if not extras:
        # Anche senza gap: strip mash ASR residuo già in DS
        try:
            from core.soap_extract_quality import strip_dialogo_asr_da_s_text

            cleaned_only = strip_dialogo_asr_da_s_text(ds0) or ds0
            if cleaned_only != ds0:
                sub["descrizione_sintomi"] = cleaned_only
                stats["changed"] = 1
        except Exception:
            pass
        return stats

    body = ds0.rstrip()
    if not body.endswith((".", "!", "?")):
        body += "."
    # Prefisso soft per concomitanti (prosa continua browser, no riscrittura full)
    joined: List[str] = []
    for i, fr in enumerate(extras):
        fr_s = fr.strip()
        if i == 0 and not re.match(
            r"(?i)^(?:riferisce|ha\s+già|percorso)", fr_s
        ):
            fr_s = "Riferisce inoltre " + fr_s[0].lower() + fr_s[1:]
            if not fr_s.endswith((".", "!", "?")):
                fr_s += "."
        joined.append(fr_s)
    new_ds = (body + " " + " ".join(joined)).strip()
    try:
        from core.soap_extract_quality import strip_dialogo_asr_da_s_text

        new_ds = strip_dialogo_asr_da_s_text(new_ds) or new_ds
    except Exception:
        pass
    # Se oltre hard-cap: togli rumore non clinico, poi ritaglia body; conserva extras.
    try:
        cap = browser_ds_hard_cap_chars()
        if len(new_ds) > cap:
            extras_joined = " ".join(joined).strip()
            room = max(400, cap - len(extras_joined) - 1)
            body2 = _browser_trim_ds_noise_for_room(body, need_chars=room)
            new_ds = (body2.rstrip() + " " + extras_joined).strip()
            if len(new_ds) > cap:
                # Ultimo resort: ancora room per extras clinici
                room2 = max(280, cap - len(extras_joined) - 1)
                body3 = clamp_browser_descrizione_sintomi_text(body2, max_chars=room2)
                new_ds = (body3.rstrip() + " " + extras_joined).strip()
            if len(new_ds) > cap:
                new_ds = clamp_browser_descrizione_sintomi_text(new_ds, max_chars=cap)
            soap["_soap_ds_hard_capped"] = True
    except Exception:
        pass
    try:
        from core.soap_extract_quality import _collapse_frasi_ripetute_in_body

        collapsed = _collapse_frasi_ripetute_in_body(new_ds)
        if collapsed:
            new_ds = collapsed
    except Exception:
        pass
    try:
        from core.s_completezza_motor import scrub_motivo_meta_e_percorso

        scrubbed = scrub_motivo_meta_e_percorso(new_ds)
        if scrubbed:
            new_ds = scrubbed
    except Exception:
        pass
    if new_ds == ds0:
        return stats
    sub["descrizione_sintomi"] = new_ds
    soap["_soap_browser_s_anti_shrink"] = True
    soap["_soap_browser_s_anti_shrink_domains"] = int(stats["domains_added"])
    soap["_soap_browser_s_anti_shrink_concomitanti"] = int(stats["concomitanti_added"])
    if not str(soap.get("_trascrizione_riferimento") or "").strip():
        soap["_trascrizione_riferimento"] = tr[:200000]
    stats["changed"] = 1
    try:
        from core.s_clinical_inventory import applica_laterality_apr_s_guard

        applica_laterality_apr_s_guard(soap, tr)
    except Exception:
        pass
    logger.info(
        "browser_grezzo anti-shrink S: domains_added=%s concomitanti_added=%s "
        "path_added=%s ds %s→%s",
        stats["domains_added"],
        stats["concomitanti_added"],
        stats["path_added"],
        len(ds0),
        len(new_ds),
    )
    return stats

def mark_soap_browser_grezzo(soap: Any, transcript: str = "") -> Any:
    """
    Marca SOAP da path browser: post-process non deve riscrivere prosa S a bullet.

    Se ``transcript`` è valorizzato, applica subito il motore S-completezza
    (rebuild thin S da inventario + anti-shrink) prima che V1 lock congeli uno stub.

    Path A (``_soap_phased`` + usable S): hard-skip completezza/anti-shrink
    inventory rebuild — phase-S owns prosa.
    """
    if isinstance(soap, dict):
        soap["_soap_browser_grezzo"] = True
        # Snapshot rich S before post — if a rewriter wipes ds, restore (248).
        ds_before = ""
        try:
            sub0 = soap.get("subjective")
            if isinstance(sub0, dict):
                ds_before = str(sub0.get("descrizione_sintomi") or "").strip()
        except Exception:
            ds_before = ""
        tr = str(transcript or soap.get("_trascrizione_riferimento") or "").strip()
        _path_a_owned = False
        try:
            from core.soap_phased_pipeline import path_a_s_owned

            _path_a_owned = bool(path_a_s_owned(soap))
        except Exception:
            _path_a_owned = False
        if tr and not _path_a_owned:
            try:
                from core.s_completezza_motor import run_s_completezza_motor

                run_s_completezza_motor(soap, grezzo=tr)
            except Exception as e:
                logger.debug("browser S-completezza on mark skip: %s", e)
                try:
                    apply_browser_s_anti_shrink(soap, tr)
                except Exception as e2:
                    logger.debug("browser anti-shrink on mark skip: %s", e2)
        elif _path_a_owned:
            logger.info(
                "Path A: mark_soap_browser_grezzo skips completezza/anti-shrink/"
                "coverage rewrite (S owned by phased)"
            )
        # Light readability net: only when descrizione_sintomi is clearly broken.
        # Must NOT launder inventory/ASR mash into a fake success.
        # On Path A: normalize is demash-only (see sintomi_prose_normalize).
        try:
            from core.sintomi_prose_normalize import apply_sintomi_prose_normalize_on_soap

            apply_sintomi_prose_normalize_on_soap(soap)
        except Exception as e3:
            logger.debug("browser sintomi prose normalize skip: %s", e3)
        # Grezzo→S clinical coverage: same facts (all of them); formula ban; ASR glue.
        # Fail-loud if high-signal domains still missing after one repair (#38 style).
        # Path A: skip — coverage repair is inventory-style rewrite of owned S.
        if not _path_a_owned:
            try:
                from core.s_clinical_coverage import apply_s_clinical_coverage

                apply_s_clinical_coverage(soap, tr)
            except Exception as e_cov:
                logger.debug("browser S clinical coverage skip: %s", e_cov)
            # Soft banal grammar on accepted S (mid-caps / punct / known stems).
            # Never HARD FAIL / not-persistable solely for grammar (#41/#42 style avoided).
            try:
                from core.s_light_grammar import apply_s_light_grammar_on_soap

                apply_s_light_grammar_on_soap(soap)
            except Exception as e_gr:
                logger.debug("browser S light grammar skip: %s", e_gr)
        try:
            ds_final = ""
            sub_f = soap.get("subjective")
            if isinstance(sub_f, dict):
                ds_final = str(sub_f.get("descrizione_sintomi") or "").strip()
                # Classic Motivo safety: collapse exact/near-dup sentences (852).
                if ds_final and not _path_a_owned:
                    try:
                        from core.soap_extract_quality import (
                            _collapse_frasi_ripetute_in_body,
                        )

                        collapsed = _collapse_frasi_ripetute_in_body(ds_final)
                        if collapsed and collapsed != ds_final:
                            sub_f["descrizione_sintomi"] = collapsed
                            ds_final = collapsed
                            soap["_soap_s_motivo_deduped"] = True
                    except Exception:
                        pass
            # Post wiped a previously-rich S → restore (do not abort as empty mash).
            if ds_before and len(ds_before) >= 80 and not ds_final:
                if not isinstance(sub_f, dict):
                    soap["subjective"] = {}
                    sub_f = soap["subjective"]
                sub_f["descrizione_sintomi"] = ds_before
                ds_final = ds_before
                soap["_soap_s_restored_after_post_wipe"] = True
                logger.error(
                    "browser_grezzo mark restored descrizione_sintomi wiped by post "
                    "(chars=%s) — refuse silent empty S",
                    len(ds_before),
                )
            if browser_s_is_telegraphic_mash(ds_final):
                soap["_soap_browser_s_mash"] = True
                soap["_soap_browser_s_not_persistable"] = True
                logger.error(
                    "browser_grezzo hard gate: descrizione_sintomi telegraphic/"
                    "inventory-mash (chars=%s) — not persistable as success",
                    len(ds_final),
                )
            elif not ds_final and soap.get("_soap_phased"):
                # Empty S after phased+map: abort with clear empty reason (not mash).
                soap["_soap_browser_s_empty"] = True
                soap["_soap_browser_s_not_persistable"] = True
                logger.error(
                    "browser_grezzo hard gate: descrizione_sintomi empty after "
                    "phased/map — not persistable as success"
                )
        except Exception as e4:
            logger.debug("browser mash hard-gate flag skip: %s", e4)
    return soap


def _soap_browser_s_abort_flags(soap: Any) -> Dict[str, bool]:
    """Predicate flags set by mark / coverage — sole abort authority at persist."""
    if not isinstance(soap, dict):
        return {
            "mash": False,
            "empty": False,
            "coverage": False,
            "not_persistable": False,
        }
    return {
        "mash": bool(soap.get("_soap_browser_s_mash")),
        "empty": bool(soap.get("_soap_browser_s_empty")),
        "coverage": bool(soap.get("_soap_s_clinical_coverage_incomplete")),
        "not_persistable": bool(soap.get("_soap_browser_s_not_persistable")),
    }


def _log_orphan_live_mash_if_any(soap: Any) -> None:
    """
    Diagnostic only: live mash detector hit while mark left all abort flags clear.

    248 @14:22: reason=mash mash=False empty=False coverage=False
    not_persistable=False mash_abort=True — orphan live re-eval after soft-mash
    correctly cleared flags on rich demashed S. Must NOT abort; log for forensics.
    """
    if not isinstance(soap, dict):
        return
    flags = _soap_browser_s_abort_flags(soap)
    if any(flags.values()):
        return
    try:
        sub = soap.get("subjective")
        ds = ""
        if isinstance(sub, dict):
            ds = str(sub.get("descrizione_sintomi") or "").strip()
        if not ds or not browser_s_is_telegraphic_mash(ds):
            return
        soap["_soap_browser_s_orphan_mash_live"] = True
        logger.error(
            "SOAP S orphan mash live-hit ignored (all abort flags False) "
            "ds_len=%s — persist allowed; mark is sole abort authority",
            len(ds),
        )
    except Exception:
        pass


def soap_browser_s_abort_reason(soap: Any) -> str:
    """
    Stable abort code for UI/logs (empty ≠ mash ≠ coverage).

    Returns one of: ``''`` | ``mash`` | ``empty`` | ``coverage`` | ``not_persistable``.

    Authority = mark/coverage flags (plus empty-ds on browser/phased). Do **not**
    default to ``mash`` when flags are clear (248 smoking-gun: live re-eval
    returned mash with all predicates False → OLD inventory-mash banner).
    """
    if not isinstance(soap, dict):
        return ""
    if soap.get("_soap_browser_s_mash"):
        return "mash"
    if soap.get("_soap_browser_s_empty"):
        return "empty"
    if soap.get("_soap_s_clinical_coverage_incomplete"):
        return "coverage"
    if soap.get("_soap_browser_s_not_persistable"):
        # Flag without mash/empty/coverage: keep distinct reason (no mash default).
        return "not_persistable"
    try:
        sub = soap.get("subjective")
        ds = ""
        if isinstance(sub, dict):
            ds = str(sub.get("descrizione_sintomi") or "").strip()
        # Empty S on browser/phased still → empty (never mash).
        if not ds and (
            soap.get("_soap_browser_grezzo") or soap.get("_soap_phased")
        ):
            return "empty"
    except Exception:
        pass
    # No abort flags + non-empty S → never invent mash from live detector.
    _log_orphan_live_mash_if_any(soap)
    return ""


def soap_browser_s_must_abort_persist(soap: Any) -> bool:
    """
    True se mark/coverage ha flaggato S mash/empty/incomplete — non salvare.

    Flag-only for mash: do **not** re-run telegraphic mash on live
    ``descrizione_sintomi``. Soft-mash / post-mark text drift can disagree with
    mark (248: mash=False flags + live mash → false mash_abort). Prefer persist
    over orphan abort. Empty ds on browser/phased still aborts as empty.
    """
    if not isinstance(soap, dict):
        return False
    flags = _soap_browser_s_abort_flags(soap)
    if flags["not_persistable"] or flags["mash"] or flags["empty"] or flags["coverage"]:
        return True
    try:
        sub = soap.get("subjective")
        ds = ""
        if isinstance(sub, dict):
            ds = str(sub.get("descrizione_sintomi") or "").strip()
        if not ds and (
            soap.get("_soap_browser_grezzo") or soap.get("_soap_phased")
        ):
            return True
    except Exception:
        pass
    _log_orphan_live_mash_if_any(soap)
    return False


def soap_browser_s_abort_ui_message(soap: Any) -> str:
    """Operator-facing abort copy (distinguish mash vs empty vs coverage)."""
    reason = soap_browser_s_abort_reason(soap) if isinstance(soap, dict) else ""
    if reason == "empty":
        return (
            "Analisi AI non salvata: Subjective vuota dopo mappa/post-process "
            "(quality gate). Schema Gemini non allineato o S persa in merge — "
            "riprova; se persiste, Pipeline B ON."
        )
    if reason == "coverage":
        missing = []
        if isinstance(soap, dict):
            missing = soap.get("_soap_s_clinical_coverage_missing") or []
        miss_txt = (
            f" Domini mancanti: {', '.join(str(x) for x in missing)}."
            if missing
            else ""
        )
        return (
            "Analisi AI non salvata: Subjective incompleta rispetto al grezzo "
            f"(coverage gate).{miss_txt} Riprova con modello più forte / Pipeline B ON."
        )
    if reason == "not_persistable":
        return (
            "Analisi AI non salvata: Subjective non persistibile "
            "(quality gate). Riprova con modello più forte / Pipeline B ON."
        )
    if reason == "mash":
        return (
            "Analisi AI non salvata: Subjective telegraphic/inventory-mash "
            "(quality gate). Riprova con modello più forte / Pipeline B ON — "
            "nessun mush SOAP persistito."
        )
    # Empty / unknown reason: never default to mash banner.
    return (
        "Analisi AI non salvata: Subjective non accettata "
        "(quality gate). Riprova con modello più forte / Pipeline B ON."
    )


def _merge_section_prefer_filled(
    primary: Any, fallback: Any, *, string_field: str
) -> Dict[str, Any]:
    """Unisci due sezioni: tieni primary, riempi buchi da fallback."""
    a = _coerce_section(primary, string_field=string_field)
    b = _coerce_section(fallback, string_field=string_field)
    if not a:
        return b
    if not b:
        return a
    out = dict(b)
    out.update({k: v for k, v in a.items() if v not in (None, "", [], {})})
    # Se primary ha chiavi vuote ma fallback ha testo utile, preferisci fallback sul campo
    for k, v in b.items():
        cur = out.get(k)
        empty_cur = cur in (None, "", [], {}) or (
            isinstance(cur, str) and not cur.strip()
        )
        if empty_cur and v not in (None, "", [], {}):
            out[k] = v
    return out


def _normalize_soap_block(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Allinea chiavi IT/EN / alias / lettere S-O-A-P dentro analisi_soap allo schema app."""
    out = dict(soap) if isinstance(soap, dict) else {}
    # Flat alternate schema first (motivo_attuale / esame_obiettivo at soap root).
    out = _lift_flat_alternate_soap_keys(out)

    # Letter keys S/O/A/P (string or dict) → EN sections if missing/empty
    letter_map = (
        ("S", "s", "subjective", "descrizione_sintomi"),
        ("O", "o", "objective", "segni_clinici"),
        ("A", "a", "assessment", "priorita_clinica"),
        ("P", "p", "plan", "monitoraggio"),
    )
    for up, low, en, sf in letter_map:
        letter_val = out.get(up, out.get(low))
        if letter_val is None:
            continue
        if en not in out or not _section_has_text(
            _coerce_section(out.get(en), string_field=sf),
            "descrizione_sintomi",
            "storia_clinica",
            "sintomi_riferiti",
            "segni_clinici",
            "limitazioni_funzionali",
            "osservazioni_esame",
            "priorita_clinica",
            "monitoraggio",
        ):
            out[en] = _merge_section_prefer_filled(
                out.get(en), letter_val, string_field=sf
            )

    if "subjective" not in out and "soggettivo" in out:
        out["subjective"] = _coerce_section(
            out.pop("soggettivo"), string_field="descrizione_sintomi"
        )
    elif "soggettivo" in out and "subjective" in out:
        out["subjective"] = _merge_section_prefer_filled(
            out.get("subjective"),
            out.pop("soggettivo"),
            string_field="descrizione_sintomi",
        )
    if "objective" not in out and "obiettivo" in out:
        out["objective"] = _coerce_section(
            out.pop("obiettivo"), string_field="segni_clinici"
        )
    elif "obiettivo" in out:
        out["objective"] = _merge_section_prefer_filled(
            out.get("objective"),
            out.pop("obiettivo"),
            string_field="segni_clinici",
        )
    if "assessment" not in out and "valutazione" in out:
        out["assessment"] = _coerce_section(
            out.pop("valutazione"), string_field="priorita_clinica"
        )
    elif "valutazione" in out:
        out["assessment"] = _merge_section_prefer_filled(
            out.get("assessment"),
            out.pop("valutazione"),
            string_field="priorita_clinica",
        )
    if "plan" not in out and "piano" in out:
        out["plan"] = _coerce_section(out.pop("piano"), string_field="monitoraggio")
    elif "piano" in out:
        out["plan"] = _merge_section_prefer_filled(
            out.get("plan"), out.pop("piano"), string_field="monitoraggio"
        )

    if "subjective" in out:
        out["subjective"] = _ensure_descrizione_sintomi_in_subjective(
            _ensure_storia_clinica_in_subjective(
                _coerce_section(out["subjective"], string_field="descrizione_sintomi")
            )
        )
    if "objective" in out:
        out["objective"] = _ensure_objective_text_fields(
            _coerce_section(out["objective"], string_field="segni_clinici")
        )
    if "assessment" in out:
        out["assessment"] = _coerce_section(
            out["assessment"], string_field="priorita_clinica"
        )
        _normalize_tipo_list(
            (out["assessment"] or {}).get("problemi_clinici")
            if isinstance(out["assessment"], dict)
            else None
        )
    if "plan" in out:
        out["plan"] = _coerce_section(out["plan"], string_field="monitoraggio")
    return out


def coerce_classificazione_icd_list(raw: Any) -> List[Dict[str, Any]]:
    """
    Normalize Gemini ICD payload to a list of code objects.

    Phased ICD sometimes returns a single object ``{ambito, condizione, …}``
    instead of ``classificazione_icd: […]`` — previously discarded → n_icd=0.
    """
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    if isinstance(raw, dict):
        nested = (
            raw.get("classificazione_icd")
            or raw.get("codici_icd")
            or raw.get("codici")
            or raw.get("items")
        )
        if isinstance(nested, list):
            return [x for x in nested if isinstance(x, dict)]
        if isinstance(nested, dict):
            return [nested]
        keys = {str(k).lower() for k in raw.keys()}
        if keys & {
            "ambito",
            "condizione",
            "codice",
            "distretto",
            "laterality",
            "evidenza",
            "fonte_codifica",
            "sezione_ui",
            "motivazione",
        }:
            return [raw]
    return []


def _finalize_mapped_risultato(
    soap: Dict[str, Any], raw: Dict[str, Any], *, keep_raw_extras: bool = False
) -> Dict[str, Any]:
    soap = _normalize_soap_block(soap if isinstance(soap, dict) else {})
    codici = coerce_classificazione_icd_list(
        raw.get("classificazione_icd")
        if raw.get("classificazione_icd") is not None
        else raw.get("codici_icd")
        if raw.get("codici_icd") is not None
        else raw.get("codici")
    )
    _normalize_tipo_list(codici)
    for c in codici:
        if isinstance(c, dict) and not c.get("sezione_ui"):
            c["sezione_ui"] = "codici_soap"
    if keep_raw_extras:
        out = {
            k: v
            for k, v in raw.items()
            if k
            not in (
                "analisi_soap",
                "soggettivo",
                "obiettivo",
                "valutazione",
                "piano",
                "subjective",
                "objective",
                "assessment",
                "plan",
                "S",
                "O",
                "A",
                "P",
                "s",
                "o",
                "a",
                "p",
                "codici",
            )
        }
    else:
        out = {}
    out["analisi_soap"] = soap
    out["classificazione_icd"] = codici
    out["codici_icd"] = codici
    if "disfunzioni_somatiche" not in out:
        out["disfunzioni_somatiche"] = raw.get("disfunzioni_somatiche") or []
    return out


def dump_browser_map_loss_diagnostics(parsed: Any, *, mapped: Any = None) -> str:
    """
    Log-friendly summary of Gemini JSON keys when map yields empty S/O.

    Solo stringa per i log: niente dump su disco (path ``_audit_s_tmp`` ritirato).
    Include mapped subjective keys so alternate-schema salvage is visible (248).
    """
    raw = parsed if isinstance(parsed, dict) else {}
    soap = raw.get("analisi_soap") if isinstance(raw.get("analisi_soap"), dict) else {}
    root_keys = sorted(str(k) for k in raw.keys())
    soap_keys = sorted(str(k) for k in soap.keys()) if isinstance(soap, dict) else []
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    sub_keys = sorted(str(k) for k in sub.keys()) if isinstance(sub, dict) else []
    obj_keys = sorted(str(k) for k in obj.keys()) if isinstance(obj, dict) else []
    mapped_ok = soap_risultato_has_s_and_o(mapped) if mapped is not None else False
    mapped_sub_keys: List[str] = []
    mapped_ds_len = 0
    if isinstance(mapped, dict):
        m_soap = mapped.get("analisi_soap")
        if isinstance(m_soap, dict):
            m_sub = m_soap.get("subjective") if isinstance(m_soap.get("subjective"), dict) else {}
            mapped_sub_keys = sorted(str(k) for k in m_sub.keys()) if m_sub else []
            mapped_ds_len = len(str(m_sub.get("descrizione_sintomi") or "").strip())
    return (
        f"map_loss root_keys={root_keys} soap_keys={soap_keys} "
        f"subjective_keys={sub_keys} objective_keys={obj_keys} "
        f"mapped_s_and_o={mapped_ok} mapped_subjective_keys={mapped_sub_keys} "
        f"mapped_ds_len={mapped_ds_len}"
    )


def map_browser_json_to_app_risultato(parsed: Any) -> Dict[str, Any]:
    """
    Normalizza JSON Gemini → struttura app (`analisi_soap` + `classificazione_icd`).

    Preferisce `analisi_soap` nativo **se dopo normalize ha S/O**; altrimenti
    fallback a legacy IT/EN in radice, letter keys, o merge shell vuota + contenuto.
    """
    raw = parsed if isinstance(parsed, dict) else {}
    raw = _strip_specials_inplace(raw)

    soap_native = raw.get("analisi_soap")
    has_legacy_it = any(
        k in raw for k in ("soggettivo", "obiettivo", "valutazione", "piano")
    )
    has_legacy_en_root = any(
        k in raw for k in ("subjective", "objective", "assessment", "plan")
    )
    has_letter_root = any(k in raw for k in ("S", "O", "A", "P", "s", "o", "a", "p"))

    candidates: List[Dict[str, Any]] = []

    if isinstance(soap_native, dict):
        candidates.append(_normalize_soap_block(soap_native))

    if has_legacy_en_root or has_letter_root:
        candidates.append(
            _normalize_soap_block(
                {
                    "subjective": raw.get("subjective") or raw.get("S") or raw.get("s"),
                    "objective": raw.get("objective") or raw.get("O") or raw.get("o"),
                    "assessment": raw.get("assessment") or raw.get("A") or raw.get("a"),
                    "plan": raw.get("plan") or raw.get("P") or raw.get("p"),
                }
            )
        )

    if has_legacy_it or not candidates:
        sog = _ensure_descrizione_sintomi_in_subjective(
            _ensure_storia_clinica_in_subjective(
                _coerce_section(
                    raw.get("soggettivo") or raw.get("subjective") or raw.get("S"),
                    string_field="descrizione_sintomi",
                )
            )
        )
        obj = _ensure_objective_text_fields(
            _coerce_section(
                raw.get("obiettivo") or raw.get("objective") or raw.get("O"),
                string_field="segni_clinici",
            )
        )
        val = _coerce_section(
            raw.get("valutazione") or raw.get("assessment") or raw.get("A"),
            string_field="priorita_clinica",
        )
        pia = _coerce_section(
            raw.get("piano") or raw.get("plan") or raw.get("P"),
            string_field="monitoraggio",
        )
        candidates.append(
            {
                "subjective": sog,
                "objective": obj,
                "assessment": val,
                "plan": pia,
            }
        )

    # Se shell nativa vuota ma root ha IT/EN, merge
    if isinstance(soap_native, dict) and (has_legacy_it or has_legacy_en_root):
        merged = _normalize_soap_block(dict(soap_native))
        merged["subjective"] = _merge_section_prefer_filled(
            merged.get("subjective"),
            raw.get("soggettivo") or raw.get("subjective"),
            string_field="descrizione_sintomi",
        )
        merged["objective"] = _merge_section_prefer_filled(
            merged.get("objective"),
            raw.get("obiettivo") or raw.get("objective"),
            string_field="segni_clinici",
        )
        merged["assessment"] = _merge_section_prefer_filled(
            merged.get("assessment"),
            raw.get("valutazione") or raw.get("assessment"),
            string_field="priorita_clinica",
        )
        merged["plan"] = _merge_section_prefer_filled(
            merged.get("plan"),
            raw.get("piano") or raw.get("plan"),
            string_field="monitoraggio",
        )
        merged = _normalize_soap_block(merged)
        candidates.append(merged)

    best: Dict[str, Any] = candidates[0] if candidates else {
        "subjective": {},
        "objective": {},
        "assessment": {},
        "plan": {},
    }
    for cand in candidates:
        if soap_risultato_has_s_and_o({"analisi_soap": cand}):
            best = cand
            break
        if soap_risultato_has_nonempty_s({"analisi_soap": cand}) and not soap_risultato_has_nonempty_s(
            {"analisi_soap": best}
        ):
            best = cand

    out = _finalize_mapped_risultato(best, raw, keep_raw_extras=True)
    if not soap_risultato_has_s_and_o(out):
        try:
            logger.warning(
                "browser_map incomplete S/O — %s",
                dump_browser_map_loss_diagnostics(raw, mapped=out),
            )
        except Exception:
            pass
    _map_out = out
    try:
        apply_browser_ds_hard_cap(_map_out)
    except Exception:
        pass
    return _map_out


def browser_subjective_is_stub(soap: Any = None) -> bool:
    """
    Legacy no-op: le heuristic stub/didattiche non riabilitano più Pipeline B.

    Sempre False (mantenuta per import/test retrocompatibili).
    """
    del soap
    return False


def should_run_pipeline_b_on_browser(soap: Any = None) -> bool:
    """
    Pipeline B writer sul path browser.

    Fuori dal browser path → True (policy globale ``soap_pipeline_b_enabled``).
    Su browser: rispetta ``ANETOMY_SOAP_BROWSER_PIPELINE_B`` (default ``off``).
    """
    if not soap_browser_path_enabled():
        return True
    mode = browser_pipeline_b_mode()
    if mode == "on":
        return True
    if mode == "stub":
        return bool(browser_subjective_is_stub(soap))
    return False


def should_run_icd_supplement_on_browser(
    codici: Any = None,
    *,
    force_after_truncation: bool = False,
) -> bool:
    """
    Supplemento ICD Gemini separato sul path browser.

    - Se ci sono già codici → mai (non bloccante).
    - Se flag OFF (default) → no, **salvo** ``force_after_truncation``
      (HARD FAIL ICD vuota dopo MAX_TOKENS: second-pass ICD-only).
    - Se flag ON e codici vuoti → sì.
    """
    if isinstance(codici, list) and len(codici) > 0:
        return False
    if not soap_browser_path_enabled():
        return True
    if force_after_truncation:
        return True
    return browser_icd_supplement_enabled()


def text_for_browser_soap(testo_proc: str) -> str:
    """Tronca in modo smart (head+tail + note operatore) il grezzo anonimizzato."""
    body = (testo_proc or "").strip()
    if not body:
        return ""
    from core.clinical_text_truncation import trunca_testo_preservando_note_operatore

    return trunca_testo_preservando_note_operatore(body, soap_browser_char_limit())


def resolve_gemini_soap_body(
    *,
    testo_proc: str,
    testo_anonimizzato: str = "",
    testo_per_soap: str = "",
    step1_applied: bool = False,
) -> str:
    """
    Corpo testo per il prompt Gemini SOAP.

    Con browser path ON → grezzo (proc/anon), non l'estratto Step1 compresso.
    Con browser path OFF → testo_per_soap (Step1) se applicato, altrimenti grezzo.
    """
    grezzo = (testo_proc or testo_anonimizzato or "").strip()
    if soap_browser_path_enabled():
        out = text_for_browser_soap(grezzo)
        if out:
            return out
        # Fallback: se grezzo vuoto, usa comunque Step1 se c'è
        return (testo_per_soap or "").strip()
    if step1_applied and (testo_per_soap or "").strip():
        return (testo_per_soap or "").strip()
    return text_for_browser_soap(grezzo) or (testo_per_soap or "").strip()


def format_browser_medical_scribe_prompt(
    testo: str,
    *,
    contiene_note_operatore: bool = False,
) -> str:
    """Prompt monolite (test/fallback): COMPITO + grezzo."""
    t = (testo or "").strip()
    note_blk = ""
    if contiene_note_operatore:
        note_blk = (
            "\nNOTE OPERATORE presenti: usale per O/P se cliniche; "
            "distingui da quanto dice il paziente.\n"
        )
    return f"{BROWSER_MEDICAL_SCRIBE_PROMPT}{t}\n{note_blk}"


def format_browser_colloquio_intro(
    testo: str,
    *,
    contiene_note_operatore: bool = False,
) -> str:
    """Intro prompt browser (user-only trascrizione, per path legacy concatenato)."""
    return format_browser_user_message(
        testo, contiene_note_operatore=contiene_note_operatore
    )


def build_browser_intelligente_prompt_parts(
    *,
    testo_per_soap: str,
    contiene_note_operatore: bool,
    classificazione_section: str = "",
    ctx_supplementare: str = "",
    verifica_append: str = "",
) -> Tuple[str, str, str]:
    """
    Parti per path browser quando si usa ancora il concatenatore classico.

    Con generate dedicato: prefix = user trascrizione; cache/suffix vuoti
    (regole in system_instruction).
    """
    del classificazione_section  # schema in system
    user = format_browser_user_message(
        testo_per_soap, contiene_note_operatore=contiene_note_operatore
    )
    # Contesto/verifica restano in system via extra_context, non nel user.
    extras = []
    if (ctx_supplementare or "").strip():
        extras.append((ctx_supplementare or "").strip())
    if (verifica_append or "").strip():
        extras.append((verifica_append or "").strip())
    # prefix = SOLO trascrizione (API param 1). Extras vanno in system.
    return user, "", ""


def browser_prompt_extras_for_system(
    *,
    ctx_supplementare: str = "",
    verifica_append: str = "",
    inventory_hint: str = "",
    transcript: str = "",
) -> str:
    """
    Extra da appendere al system browser (cartella + verifica + hint inventario).

    Se ``inventory_hint`` è vuoto e ``transcript`` è valorizzato, costruisce lo
    hint deterministico (rispettando ``ANETOMY_BROWSER_INVENTORY_HINT``).
    """
    parts: List[str] = []
    hint = (inventory_hint or "").strip()
    if not hint and (transcript or "").strip():
        try:
            hint = build_browser_inventory_hint(transcript)
        except Exception as e:
            logger.debug("browser inventory hint build skip: %s", e)
            hint = ""
    if hint:
        parts.append(hint)
    if (ctx_supplementare or "").strip():
        parts.append((ctx_supplementare or "").strip())
    if (verifica_append or "").strip():
        parts.append((verifica_append or "").strip())
    return "\n\n".join(parts)


def build_browser_evolutiva_prompt_body(
    *,
    testo_grezzo: str,
    classificazione_section: str = "",
    contiene_note_operatore: bool = False,
    ctx_blocco: str = "",
    is_primo_colloquio: bool = True,
    storico_paziente: str = "",
) -> str:
    """
    User-prompt evolutiva browser: STORICO PAZIENTE (se presente) + trascrizione.
    Contesto cartella non-SOAP → system via extra_context; regole §6 in system.
    """
    del classificazione_section, ctx_blocco, is_primo_colloquio
    return format_browser_user_message(
        testo_grezzo,
        contiene_note_operatore=contiene_note_operatore,
        storico_paziente=storico_paziente or "",
    )


def format_browser_evolutivo_header(*, primo_colloquio: bool) -> tuple[str, str]:
    if primo_colloquio:
        title = "**COLLOQUIO DA ANALIZZARE (PRIMO COLLOQUIO - trascrizione):**"
    else:
        title = "**NUOVO COLLOQUIO DA ANALIZZARE (trascrizione):**"
    privacy = (
        "**NOTA PRIVACY:** Testo de-identificato. Analizza SOLO le informazioni cliniche."
    )
    return title, privacy


def should_skip_step1_soap_overwrite() -> bool:
    """Con browser path, Gemini (poi scrub/B) è autorità: non riscrivere S da Step1 precomp."""
    return soap_browser_path_enabled()


def log_soap_path(
    *,
    step1_inventory: bool,
    step1_source: str = "",
    body_chars: int = 0,
    body_kind: str = "",
    passaggio_leggero: bool = False,
    paziente_id: str = "",
    colloquio_id: Any = None,
) -> None:
    """Log chiaro per distinguere browser_grezzo vs step1_codifica."""
    if soap_browser_path_enabled():
        path = "browser_grezzo"
    else:
        path = "step1_codifica" if passaggio_leggero else "step1_full_or_legacy"
    logger.info(
        "SOAP path=%s step1_inventory=%s step1_source=%s body=%s chars=%s "
        "passaggio_leggero=%s paziente=%s colloquio=%s",
        path,
        bool(step1_inventory),
        (step1_source or "")[:40] or "-",
        body_kind or ("grezzo" if path == "browser_grezzo" else "step1"),
        int(body_chars or 0),
        bool(passaggio_leggero),
        paziente_id or "-",
        colloquio_id if colloquio_id is not None else "-",
    )
