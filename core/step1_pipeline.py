# -*- coding: utf-8 -*-
"""
Pipeline canonica di sanitizzazione Step 1.

Questo modulo appartiene al runtime Step 1-first ed e responsabile di:
- normalizzazione degli slot estratti;
- filtri anti-rumore e anti-loop;
- recovery deterministico dal grezzo;
- ricostruzione di `clinical_facts`;
- validazione finale dell'artefatto Step 1.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

PIPELINE_VERSION = "step1_pipeline.v9.13"

MAX_SINTOMI_ATTUALI_PRIMO = 16
MAX_SINTOMI_ATTUALI_EVOLUTIVA = 10

MAX_ITEMS_PER_ARRAY = 40
MAX_REPERTI_PER_CATEGORIA = 28

# Cap allineati al prompt (F4 — attivi con STEP1_CAP_V2_ENABLED)
CAP_V2_DEFAULTS: Dict[str, int] = {
    "anamnesi_patologica_remota": 24,
    "sintomi_attuali": 16,
    "sintomi_invariati_rispetto_baseline": 12,
    "storia_recente_problema_attuale": 14,
    "evoluzione_rispetto_seduta_precedente": 8,
    "reperti_obiettivi_terapista": 15,
    "piano_esplicito": 6,
    "farmaci_comorbidita_fattori_rischio": 35,
    "esami_referti_citati": 35,
    "fattori_aggravanti": 6,
    "fattori_allevianti": 6,
}


def cap_v2_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "STEP1_CAP_V2_ENABLED", False))
    except Exception:
        return False


def cap_for_estratto_array(key: str, structured: Dict[str, Any]) -> int:
    """Limite elementi per chiave estratto_strutturato (legacy o CAP V2)."""
    if not cap_v2_enabled():
        if key == "reperti_obiettivi_terapista":
            return MAX_REPERTI_PER_CATEGORIA
        if key == "sintomi_attuali":
            evo = structured.get("evoluzione_rispetto_seduta_precedente")
            return (
                MAX_SINTOMI_ATTUALI_EVOLUTIVA
                if isinstance(evo, list) and evo
                else MAX_SINTOMI_ATTUALI_PRIMO
            )
        return MAX_ITEMS_PER_ARRAY

    evo = structured.get("evoluzione_rispetto_seduta_precedente")
    is_evo = isinstance(evo, list) and bool(evo)
    if key == "sintomi_attuali":
        return 10 if is_evo else CAP_V2_DEFAULTS["sintomi_attuali"]
    if key == "storia_recente_problema_attuale":
        return 6 if is_evo else CAP_V2_DEFAULTS["storia_recente_problema_attuale"]
    return CAP_V2_DEFAULTS.get(key, MAX_ITEMS_PER_ARRAY)
MAX_LIST_OVERFLOW = 50
MAX_CLINICAL_FACTS = 200
MAX_AVG_PHRASE_CHARS = 140
MAX_DUPLICATE_RATE = 0.10

_ESTRATTO_ARRAY_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "storia_recente_problema_attuale",
    "evoluzione_rispetto_seduta_precedente",
    "anamnesi_patologica_remota",
    "farmaci_comorbidita_fattori_rischio",
    "esami_referti_citati",
    "reperti_obiettivi_terapista",
    "piano_esplicito",
    "fattori_aggravanti",
    "fattori_allevianti",
)

# Reperti: NO atomizzazione (evita split virgole + loop "rigidità X")
_ATOMIZE_KEYS = frozenset(
    {
        "sintomi_attuali",
        "storia_recente_problema_attuale",
        "evoluzione_rispetto_seduta_precedente",
        "anamnesi_patologica_remota",
    }
)

# Termini anatomici generici da NON espandere se non citati altrove
_ANATOMY_SPAM_TERMS = frozenset(
    {
        "femore",
        "tibia",
        "perone",
        "scapole",
        "scapola",
        "clavicole",
        "clavicola",
        "coste",
        "costa",
        "bacino",
        "caviglie",
        "caviglia",
        "ginocchia",
        "ginocchio",
        "anche",
        "anca",
        "gomiti",
        "gomito",
        "polsi",
        "polso",
        "mani",
        "mano",
        "piedi",
        "piede",
        "arti superiori",
        "arti inferiori",
        "colonna vertebrale",
        "rachide",
        "columna",
    }
)

_BARE_RIGIDITA_RE = re.compile(
    r"^rigidit[aà]\s+(.+?)\s*\.?\s*$",
    re.IGNORECASE,
)

_ALLOWED_STATO = frozenset({"attivo", "risolto"})
_ALLOWED_TEMPORALITA = frozenset({"acuto", "cronico"})

# TASK 3 — vocabolario distretti (chiave = testo normalizzato minuscolo)
DISTRETTI_MAP: Dict[str, str] = {
    "collo": "cervicale",
    "cervicale": "cervicale",
    "cervicalgia": "cervicale",
    "testa": "cervicale",
    "capo": "cervicale",
    "movimento testa": "cervicale",
    "lombare": "rachide_lombare",
    "schiena bassa": "rachide_lombare",
    "schiena lombare": "rachide_lombare",
    "rachide lombare": "rachide_lombare",
    "lombosacrale": "rachide_lombare",
    "dorsale": "rachide_dorsale",
    "schiena": "rachide_dorsale",
    "ginocchio sinistro": "ginocchio_sinistro",
    "ginocchio destro": "ginocchio_destro",
    "ginocchio": "ginocchio",
    "ginocchio_sinistro": "ginocchio_sinistro",
    "ginocchio_destro": "ginocchio_destro",
    "spalla sinistra": "spalla_sinistra",
    "spalla destra": "spalla_destra",
    "spalla": "spalla",
    "spalla_sinistra": "spalla_sinistra",
    "spalla_destra": "spalla_destra",
    "gomito sinistro": "gomito_sinistro",
    "gomito destro": "gomito_destro",
    "gomito": "gomito",
    "polso": "polso",
    "anca sinistra": "anca_sinistra",
    "anca destra": "anca_destra",
    "anca": "anca",
    "tallone": "tallone",
    "tallone destro": "tallone_destro",
    "tallone sinistro": "tallone_sinistro",
    "atm": "atm",
    "mandibola": "atm",
    "bacino": "bacino",
    "sacro": "bacino",
    "sacrale": "bacino",
    "trigemino": "trigemino",
    "sciatico": "rachide_lombare",
    "generale": "generale",
}

_ARRAY_CATEGORIA: Dict[str, str] = {
    "sintomi_attuali": "sintomo",
    "storia_recente_problema_attuale": "storia_recente",
    "anamnesi_patologica_remota": "anamnesi_remota",
    "farmaci_comorbidita_fattori_rischio": "farmaco_comorbidita",
    "esami_referti_citati": "esame",
    "reperti_obiettivi_terapista": "reperto",
    "piano_esplicito": "piano",
    "fattori_aggravanti": "fattore_aggravante",
    "fattori_allevianti": "fattore_alleviante",
}

_CANONICAL_DISTRETTI = frozenset(DISTRETTI_MAP.values())

_DISTRETTO_WITH_SIDE = frozenset(
    {
        "ginocchio_sinistro",
        "ginocchio_destro",
        "spalla_sinistra",
        "spalla_destra",
        "gomito_sinistro",
        "gomito_destro",
        "anca_sinistra",
        "anca_destra",
        "tallone_destro",
        "tallone_sinistro",
    }
)


def scrub_piano_esplicito_none(structured: Dict[str, Any]) -> int:
    """Rimuove artefatti «None» dalle voci piano Step 1."""
    if not isinstance(structured, dict):
        return 0
    piano = structured.get("piano_esplicito")
    if not isinstance(piano, list):
        return 0
    out: List[str] = []
    n = 0
    for raw in piano:
        ln = str(raw or "").strip()
        if not ln:
            continue
        cleaned = re.sub(r"(?i)\s*\bnone\b\s*$", "", ln).strip()
        cleaned = re.sub(r"(?i)\s+\bnone\b\s+", " ", cleaned).strip()
        if cleaned != ln:
            n += 1
        if cleaned and cleaned.lower() != "none":
            out.append(cleaned)
    structured["piano_esplicito"] = out
    return n


# --- TASK 5: deduplica ---


def normalize(text: str) -> str:
    return str(text or "").lower().strip()


def normalize_for_dedup(text: str) -> str:
    """Alias per compatibilità."""
    t = normalize(text)
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def dedup(items: Any, max_items: int = MAX_ITEMS_PER_ARRAY) -> List[str]:
    if items is None:
        return []
    raw = [items] if isinstance(items, str) else (items if isinstance(items, list) else [])
    seen: set[str] = set()
    out: List[str] = []
    for x in raw:
        txt = str(x or "").strip()
        if not txt:
            continue
        key = hashlib.md5(normalize(txt).encode()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        out.append(txt)
        if len(out) >= max_items:
            break
    return out


def dedup_list(items: Any, max_items: int = MAX_ITEMS_PER_ARRAY) -> List[str]:
    return dedup(items, max_items=max_items)


def final_dedup(lista: Any) -> List[str]:
    """
    Deduplica finale (dopo tutta la generazione). Ordine preservato, chiave case-insensitive.
    """
    if lista is None:
        return []
    raw = [lista] if isinstance(lista, str) else (lista if isinstance(lista, list) else [])
    seen: Dict[str, str] = {}
    for x in raw:
        txt = str(x or "").strip()
        if not txt:
            continue
        key = txt.lower()
        if key not in seen:
            seen[key] = txt
    return list(seen.values())


# --- TASK 2: atomizzazione ---


def _comma_split_unsafe(text: str) -> bool:
    """Evita split su virgole dentro parentesi o frammenti ASR (es. «carico (spesa, zaino)»)."""
    t = text or ""
    if t.count("(") != t.count(")"):
        return True
    depth = 0
    for ch in t:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth > 0:
            return True
    parts = [p.strip() for p in t.split(",") if p.strip()]
    if len(parts) < 2:
        return True
    if any(len(p) < 12 for p in parts):
        return True
    return False


_RX_PERCORSO_TIROIDE = re.compile(
    r"(?i)\b(?:tiroidectom|iodio\s+radioattiv|carcinom\w*\s+tiroideo)\b"
)
_RX_TRATTAMENTO_CON = re.compile(
    r"(?i)\b(?:trattament\w*|terapia(?:\s+sostitutiva|\s+cronica)?|follow[\-\s]?up)\s+con\s+"
)


def _may_split_on_con(text: str) -> bool:
    """Evita di spezzare «Trattamento con iodio…» o interi percorsi tiroidei."""
    t = str(text or "").strip()
    if not t or " con " not in t.lower():
        return False
    if _RX_TRATTAMENTO_CON.search(t):
        return False
    if _RX_PERCORSO_TIROIDE.search(t):
        return False
    return True


def split_fact(text: str) -> List[str]:
    """1 fact = 1 concetto. Split rule-based MVP."""
    t = str(text or "").strip()
    if not t:
        return []
    if _RX_PERCORSO_TIROIDE.search(t):
        return [re.sub(r"\s+", " ", t)]
    for sep in (" con ", " associato a "):
        if sep in t:
            if sep == " con " and not _may_split_on_con(t):
                continue
            parts = [p.strip() for p in t.split(sep) if p.strip()]
            if len(parts) > 1:
                return _inherit_distretto_on_chunks(parts)
    if "," in t and not _comma_split_unsafe(t):
        parts = [p.strip() for p in t.split(",") if p.strip()]
        if len(parts) > 1 and not _RX_PERCORSO_TIROIDE.search(t):
            return _inherit_distretto_on_chunks(parts)
    return [t]


def _inherit_distretto_on_chunks(chunks: List[str]) -> List[str]:
    """Secondo chunk eredita distretto dal primo (es. limitazione movimento → cervicale)."""
    if len(chunks) < 2:
        return chunks
    d0 = normalize_distretto(chunks[0])
    if d0 not in _CANONICAL_DISTRETTI or d0 == "generale":
        return chunks
    label = d0.replace("_", " ")
    out = [chunks[0]]
    for c in chunks[1:]:
        d1 = normalize_distretto(c)
        known = d1 in _CANONICAL_DISTRETTI and d1 != "generale"
        if not known and label not in c.lower():
            c = f"{c} {label}"
        out.append(c)
    return out


def atomize_string_list(items: List[str], max_items: int = MAX_ITEMS_PER_ARRAY) -> List[str]:
    """Solo split; dedup solo in final_dedup a fine pipeline."""
    expanded: List[str] = []
    for item in items:
        txt = str(item or "").strip()
        if not txt:
            continue
        # Sintesi anti-catalogo: non spezzare su virgole
        if re.search(r"(?i)^miglioramenti di mobilit", txt):
            expanded.append(txt)
        else:
            expanded.extend(split_fact(txt))
        if len(expanded) >= max_items:
            break
    return expanded[:max_items]


def collect_cited_distretti(structured: Dict[str, Any]) -> set[str]:
    """Distretti citati in S/anamnesi/storia/esami/piano (non da reperti)."""
    allowed: set[str] = set()
    for key in _ESTRATTO_ARRAY_KEYS:
        if key == "reperti_obiettivi_terapista":
            continue
        raw = structured.get(key)
        if not isinstance(raw, list):
            continue
        for phrase in raw:
            d = normalize_distretto(str(phrase))
            if d and d != "generale":
                allowed.add(d)
    return allowed


def _is_bare_rigidita_line(text: str) -> bool:
    return bool(_BARE_RIGIDITA_RE.match(str(text or "").strip()))


def filter_reperti_clinici(
    reperti: List[str],
    allowed_distretti: set[str],
    *,
    max_items: int = MAX_REPERTI_PER_CATEGORIA,
) -> List[str]:
    """
    FIX 3–4: niente espansione anatomica generica; solo distretti citati o reperti non-template.
    """
    lines_in = [str(x).strip() for x in reperti if str(x).strip()]
    try:
        from core.step1_reperti_filter import count_reperti_near_duplicate_spam

        if len(lines_in) > 8 or count_reperti_near_duplicate_spam(lines_in) >= 2:
            lines_in = collapse_reperti_obiettivi_spam(
                lines_in, max_items=max(max_items * 2, 24)
            )
    except Exception:
        pass

    out: List[str] = []
    rigidita_dist_seen: set[str] = set()
    norm_seen: set[str] = set()

    for line in lines_in:
        txt = str(line or "").strip()
        if not txt:
            continue

        m = _BARE_RIGIDITA_RE.match(txt)
        if m:
            fragment = m.group(1).strip().lower()
            dist = normalize_distretto(fragment)
            # Blocco loop: "Rigidità tibia/perone/..." non citati
            if fragment in _ANATOMY_SPAM_TERMS and dist not in allowed_distretti:
                continue
            if dist == "generale" and fragment in _ANATOMY_SPAM_TERMS:
                continue
            if dist != "generale" and dist not in allowed_distretti:
                continue
            rk = dist if dist != "generale" else fragment
            if rk in rigidita_dist_seen:
                continue
            rigidita_dist_seen.add(rk)
            out.append(txt)
        else:
            nk = re.sub(r"\s+", " ", txt.lower().strip())[:140]
            if nk in norm_seen:
                continue
            norm_seen.add(nk)
            out.append(txt)

        if len(out) >= max_items * 2:
            break

    return collapse_reperti_obiettivi_spam(out, max_items=max_items)


# --- TASK 3: distretti ---


def collapse_reperti_obiettivi_spam(
    reperti: List[str],
    *,
    max_items: int = MAX_REPERTI_PER_CATEGORIA,
) -> List[str]:
    try:
        from core.step1_reperti_filter import collapse_reperti_obiettivi_spam as _collapse

        return _collapse(reperti, max_items=max_items)
    except Exception:
        return final_dedup(reperti)[:max_items]



def normalize_distretto(text: str) -> str:
    """Mappa testo → distretto canonico (vocabolario chiuso)."""
    t = normalize(text)
    for key in sorted(DISTRETTI_MAP.keys(), key=len, reverse=True):
        if key in t:
            return DISTRETTI_MAP[key]
    slug = re.sub(r"\s+", "_", t)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return DISTRETTI_MAP.get(slug, slug if slug else "generale")


def extract_lato(distretto: str, text: str) -> Optional[str]:
    """Lato solo se non già nel distretto canonico."""
    if distretto in _DISTRETTO_WITH_SIDE:
        return None
    t = normalize(text)
    if "sinistr" in t or re.search(r"\bsx\b", t):
        return "sinistro"
    if "destr" in t or re.search(r"\bdx\b", t):
        return "destro"
    return None


# --- TASK 1: fact_id ---


def generate_fact_id(
    categoria: str,
    sottocategoria: str,
    distretto: str,
    lato: Optional[str] = None,
) -> str:
    parts = [categoria, sottocategoria, distretto]
    if lato:
        parts.append(lato)
    fid = "_".join(p.strip().lower() for p in parts if p and str(p).strip())
    fid = re.sub(r"\s+", "_", fid)
    fid = re.sub(r"_+", "_", fid)
    return fid


def compute_stable_fact_id(
    categoria: str,
    sottocategoria: str,
    distretto: str,
    lato: Optional[str] = None,
) -> str:
    """Alias retrocompatibile."""
    return generate_fact_id(categoria, sottocategoria, distretto, lato)


# --- Inferenza sottocategoria / stato / temporalità ---


def infer_sottocategoria(text: str) -> str:
    t = normalize(text)
    if "limitaz" in t or ("moviment" in t and ("limitat" in t or "testa" in t)):
        return "limitazione"
    if "dolore" in t or "male" in t:
        return "dolore"
    if "rigid" in t:
        return "rigidita"
    if "frattur" in t:
        return "frattura"
    if "trauma" in t or "commoz" in t:
        return "trauma"
    if "protes" in t:
        return "protesi"
    if "intervent" in t:
        return "intervento"
    if "infiamm" in t:
        return "infiammazione"
    if "mastic" in t:
        return "masticazione"
    if "farmaco" in t or "terapia" in t or "ipertens" in t:
        return "farmaco"
    return "generale"


def infer_stato(categoria: str) -> str:
    if categoria == "anamnesi_remota":
        return "risolto"
    return "attivo"


def infer_temporalita(categoria: str, text: str) -> str:
    if categoria in ("anamnesi_remota", "farmaco_comorbidita"):
        return "cronico"
    t = normalize(text)
    if re.search(r"\b(?:anno|anni|mesi|cronico|da\s+\d)", t):
        return "cronico"
    return "acuto"


def infer_distretto(text: str) -> str:
    return normalize_distretto(text)


# --- Costruzione facts ---


def _build_fact_from_chunk(chunk: str, array_key: str) -> Dict[str, Any]:
    categoria = _ARRAY_CATEGORIA.get(array_key, "altro")
    distretto = normalize_distretto(chunk)
    lato = extract_lato(distretto, chunk)
    sottocategoria = infer_sottocategoria(chunk)
    fact_id = generate_fact_id(categoria, sottocategoria, distretto, lato)
    return {
        "fact_id": fact_id,
        "categoria": categoria,
        "sottocategoria": sottocategoria,
        "distretto": distretto,
        "lato": lato,
        "stato": infer_stato(categoria),
        "temporalita": infer_temporalita(categoria, chunk),
        "_array_key": array_key,
        "testo_grezzo": (chunk or "").strip()[:500],
    }


def dedup_facts_by_id(facts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for f in facts:
        fid = str(f.get("fact_id") or "").strip()
        if not fid or fid in seen:
            continue
        seen.add(fid)
        out.append(f)
    return out


def build_clinical_facts_from_estratto(
    structured: Dict[str, Any],
    *,
    max_facts: int = MAX_CLINICAL_FACTS,
) -> List[Dict[str, Any]]:
    if not isinstance(structured, dict):
        return []
    facts: List[Dict[str, Any]] = []
    for key in _ESTRATTO_ARRAY_KEYS:
        for phrase in dedup(structured.get(key)):
            for chunk in split_fact(phrase):
                facts.append(_build_fact_from_chunk(chunk, key))
                if len(facts) >= max_facts * 2:
                    break
            if len(facts) >= max_facts * 2:
                break
        if len(facts) >= max_facts * 2:
            break
    return dedup_facts_by_id(facts)[:max_facts]


# --- TASK 6: validazione ---


def validate_facts(facts: List[Dict[str, Any]]) -> List[str]:
    """Ritorna lista errori (vuota = OK)."""
    errors: List[str] = []
    if not isinstance(facts, list):
        return ["clinical_facts non è una lista."]
    for i, f in enumerate(facts):
        if not isinstance(f, dict):
            errors.append(f"Fact #{i}: non è un oggetto.")
            continue
        fid = str(f.get("fact_id") or "").strip()
        if not fid:
            errors.append(f"Fact #{i}: fact_id vuoto.")
        elif " " in fid:
            errors.append(f"Fact #{i}: fact_id contiene spazi ({fid!r}).")
        cat = f.get("categoria")
        if cat is None or str(cat).strip() == "":
            errors.append(f"Fact #{i}: categoria mancante.")
        if "valore" in f:
            errors.append(f"Fact #{i}: campo 'valore' non ammesso.")
        if "descrizione" in f:
            errors.append(f"Fact #{i}: campo 'descrizione' non ammesso.")
        stato = str(f.get("stato") or "").strip().lower()
        if stato and stato not in _ALLOWED_STATO:
            errors.append(f"Fact #{i}: stato non valido ({stato!r}).")
        temp = f.get("temporalita")
        if temp is not None and str(temp).strip().lower() not in _ALLOWED_TEMPORALITA:
            errors.append(f"Fact #{i}: temporalita non valida ({temp!r}).")
    return errors


@dataclass
class Step1ValidationResult:
    ok: bool = True
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)


def validate_step1_parsed(data: Dict[str, Any]) -> Step1ValidationResult:
    res = Step1ValidationResult()
    if not isinstance(data, dict):
        res.ok = False
        res.errors.append("Step 1: payload non è un oggetto JSON.")
        return res

    estr = data.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}

    fact_errors = validate_facts(data.get("clinical_facts") or [])
    res.errors.extend(fact_errors)
    if fact_errors:
        res.ok = False

    facts = data.get("clinical_facts")
    n_facts = len(facts) if isinstance(facts, list) else 0
    if n_facts > MAX_CLINICAL_FACTS:
        res.ok = False
        res.errors.append(f"Troppi clinical_facts ({n_facts} > {MAX_CLINICAL_FACTS}).")

    for key in _ESTRATTO_ARRAY_KEYS:
        items = estr.get(key) if isinstance(estr.get(key), list) else []
        n = len([x for x in items if str(x).strip()])
        res.stats[f"count_{key}"] = n
        if n > MAX_LIST_OVERFLOW:
            res.ok = False
            res.errors.append(
                f"Output non valido: overflow in {key} ({n} > {MAX_LIST_OVERFLOW} elementi)."
            )

    res.stats["clinical_facts_count"] = n_facts
    return res


def needs_step1_resanitize(data: Dict[str, Any]) -> bool:
    """True se il JSON non è passato dalla pipeline corrente (es. export DB grezzo LLM)."""
    if not isinstance(data, dict):
        return True
    meta = data.get("_step1_pipeline")
    if not isinstance(meta, dict) or meta.get("version") != PIPELINE_VERSION:
        return True
    estr = data.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return True
    rep = estr.get("reperti_obiettivi_terapista")
    if isinstance(rep, list):
        if len(rep) > MAX_REPERTI_PER_CATEGORIA:
            return True
        try:
            from core.step1_reperti_filter import count_reperti_near_duplicate_spam

            if count_reperti_near_duplicate_spam(rep) >= 3:
                return True
            if len(rep) > 12:
                return True
        except Exception:
            pass
    for key in _ESTRATTO_ARRAY_KEYS:
        items = estr.get(key)
        if isinstance(items, list) and len(items) > MAX_ITEMS_PER_ARRAY:
            return True
    try:
        from core.step1_storia_filter import (
            count_beneficio_esercizio_spam,
            count_mobility_catalog_spam,
            count_storia_catalog_spam,
            count_trattamento_template_spam,
        )

        storia = estr.get("storia_recente_problema_attuale")
        if isinstance(storia, list):
            from core.step1_storia_filter import count_storia_near_duplicate_spam

            if count_storia_catalog_spam(storia) >= 2:
                return True
            if count_beneficio_esercizio_spam(storia) >= 1:
                return True
            if count_mobility_catalog_spam(storia) >= 2:
                return True
            if count_trattamento_template_spam(storia) >= 2:
                return True
            if count_storia_near_duplicate_spam(storia) >= 2:
                return True
            if len(storia) > 14:
                return True
        sint = estr.get("sintomi_attuali")
        if isinstance(sint, list):
            if len(sint) > MAX_SINTOMI_ATTUALI_PRIMO:
                return True
            try:
                from core.step1_estratto_reorganize import _is_dolore_bare_catalog

                if sum(1 for x in sint if _is_dolore_bare_catalog(str(x))) >= 3:
                    return True
            except Exception:
                pass
        from core.step1_storia_filter import is_generic_mobility_benefit_line

        evo = estr.get("evoluzione_rispetto_seduta_precedente")
        if isinstance(evo, list) and sum(
            1 for x in evo if is_generic_mobility_benefit_line(str(x))
        ) >= 3:
            return True
        anam = estr.get("anamnesi_patologica_remota")
        if isinstance(anam, list):
            try:
                from core.step1_estratto_reorganize import count_anamnesi_frattura_catalog_spam

                if count_anamnesi_frattura_catalog_spam(anam) >= 3:
                    return True
                if len(anam) > 20:
                    return True
            except Exception:
                pass
    except Exception:
        pass
    facts = data.get("clinical_facts")
    if isinstance(facts, list):
        for f in facts:
            if isinstance(f, dict) and not str(f.get("fact_id") or "").strip():
                return True
    return False


def _storia_flood_collapse_inplace(structured: Dict[str, Any]) -> List[str]:
    """Primo intervento su storia: flood identici + cataloghi seduta."""
    warnings: List[str] = []
    storia = structured.get("storia_recente_problema_attuale")
    if not isinstance(storia, list) or len(storia) < 6:
        return warnings
    try:
        from core.step1_estratto_reorganize import collapse_identical_flood
        from core.step1_storia_filter import (
            collapse_storia_seduta_catalog_spam,
            count_storia_catalog_spam,
            count_storia_near_duplicate_spam,
        )

        n0 = len(storia)
        if n0 <= 14 and count_storia_near_duplicate_spam(storia) < 2 and count_storia_catalog_spam(storia) < 2:
            return warnings
        lines = collapse_identical_flood(
            [str(x).strip() for x in storia if str(x).strip()]
        )
        structured["storia_recente_problema_attuale"] = collapse_storia_seduta_catalog_spam(
            lines
        )
        if len(structured["storia_recente_problema_attuale"]) < n0:
            warnings.append(
                f"storia_recente: flood+catalogo ({n0}→"
                f"{len(structured['storia_recente_problema_attuale'])})."
            )
    except Exception:
        pass
    return warnings


def _emergency_storia_trattamento_inplace(structured: Dict[str, Any]) -> List[str]:
    """Comprime cataloghi seduta (trattamento, beneficio esercizi, mobilità) in storia_recente."""
    warnings: List[str] = []
    storia = structured.get("storia_recente_problema_attuale")
    if not isinstance(storia, list) or len(storia) < 6:
        return warnings
    try:
        from core.step1_storia_filter import (
            collapse_storia_seduta_catalog_spam,
            count_storia_catalog_spam,
            count_trattamento_template_spam,
        )

        n_spam = count_storia_catalog_spam(storia)
        n_tratt = count_trattamento_template_spam(storia)
        if len(storia) < 12 and n_spam < 2 and n_tratt < 1:
            return warnings
        n0 = len(storia)
        from core.step1_storia_filter import is_piano_hint_line

        lines_in = [str(x).strip() for x in storia if str(x).strip()]
        piano_pull: List[str] = []
        lines_body: List[str] = []
        for ln in lines_in:
            if is_piano_hint_line(ln):
                piano_pull.append(ln)
            else:
                lines_body.append(ln)
        structured["storia_recente_problema_attuale"] = collapse_storia_seduta_catalog_spam(
            lines_body
        )
        if piano_pull:
            piano = structured.get("piano_esplicito")
            if not isinstance(piano, list):
                piano = []
            structured["piano_esplicito"] = final_dedup(
                [str(x).strip() for x in piano if str(x).strip()] + piano_pull
            )
        if len(structured["storia_recente_problema_attuale"]) < n0:
            warnings.append(
                f"storia_recente: anti-catalogo seduta ({n0}→"
                f"{len(structured['storia_recente_problema_attuale'])})."
            )
    except Exception:
        pass
    return warnings


def _emergency_sintomi_catalog_inplace(structured: Dict[str, Any]) -> List[str]:
    """Solo anti-overflow catalogo dolore/trattamento (non riorganizzazione semantica)."""
    warnings: List[str] = []
    sint = structured.get("sintomi_attuali")
    if not isinstance(sint, list) or len(sint) < 3:
        return warnings
    try:
        from core.step1_estratto_reorganize import (
            _is_dolore_bare_catalog,
            collapse_sintomi_attuali_catalog,
        )

        n_catalog = sum(1 for x in sint if _is_dolore_bare_catalog(str(x)))
        if len(sint) <= MAX_SINTOMI_ATTUALI_PRIMO and n_catalog < 3:
            return warnings
        n0 = len(sint)
        sintomi_out, rep_add = collapse_sintomi_attuali_catalog(
            [str(x).strip() for x in sint if str(x).strip()]
        )
        structured["sintomi_attuali"] = sintomi_out
        if rep_add:
            rep = structured.get("reperti_obiettivi_terapista")
            if not isinstance(rep, list):
                rep = []
            structured["reperti_obiettivi_terapista"] = final_dedup(
                [str(x).strip() for x in rep if str(x).strip()] + rep_add
            )
        warnings.append(f"sintomi_attuali: anti-catalogo emergenza ({n0}→{len(sintomi_out)}).")
    except Exception:
        pass
    return warnings


def _emergency_reperti_collapse_inplace(structured: Dict[str, Any]) -> List[str]:
    """Comprime loop rigidità/tensione trigemino prima della riorganizzazione."""
    warnings: List[str] = []
    rep = structured.get("reperti_obiettivi_terapista")
    if not isinstance(rep, list) or len(rep) < 6:
        return warnings
    try:
        from core.step1_reperti_filter import (
            collapse_reperti_obiettivi_spam,
            count_reperti_near_duplicate_spam,
        )

        n_dup = count_reperti_near_duplicate_spam(rep)
        if len(rep) < 10 and n_dup < 2:
            return warnings
        n0 = len(rep)
        structured["reperti_obiettivi_terapista"] = collapse_reperti_obiettivi_spam(
            [str(x).strip() for x in rep if str(x).strip()]
        )
        if len(structured["reperti_obiettivi_terapista"]) < n0:
            warnings.append(
                f"reperti_obiettivi: anti-loop ({n0}→"
                f"{len(structured['reperti_obiettivi_terapista'])})."
            )
    except Exception:
        pass
    return warnings


def _depura_leak_evolutivo_step1_inplace(data: Dict[str, Any]) -> List[str]:
    """Primo colloquio: rimuove delta seduta inline da anamnesi/timeline/sintomi."""
    warnings: List[str] = []
    if data.get("_step1_modalita") == "evolutiva" and data.get("_step1_baseline_present"):
        return warnings
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return warnings
    try:
        from core.soap_subjective_separation import depura_delta_seduta_da_lista_step1

        keys = (
            "anamnesi_patologica_remota",
            "sintomi_attuali",
            "storia_recente_problema_attuale",
            "sintomi_invariati_rispetto_baseline",
        )
        for key in keys:
            raw = structured.get(key)
            if not isinstance(raw, list) or not raw:
                continue
            cleaned = depura_delta_seduta_da_lista_step1(raw, evolutiva=False)
            if len(cleaned) != len(raw):
                warnings.append(
                    f"{key}: rimosso leak evolutivo inline ({len(raw)}→{len(cleaned)})."
                )
            structured[key] = cleaned

        cmr = data.get("clinical_medical_reasoning")
        if isinstance(cmr, dict):
            tl = cmr.get("timeline_clinica")
            if isinstance(tl, list) and tl:
                tl_clean = depura_delta_seduta_da_lista_step1(tl, evolutiva=False)
                if len(tl_clean) != len(tl):
                    warnings.append(
                        f"timeline_clinica: rimosso leak evolutivo ({len(tl)}→{len(tl_clean)})."
                    )
                cmr["timeline_clinica"] = tl_clean

        anam = [
            str(x).strip()
            for x in (structured.get("anamnesi_patologica_remota") or [])
            if str(x).strip()
        ]
        if anam:
            if not isinstance(cmr, dict):
                cmr = {}
                data["clinical_medical_reasoning"] = cmr
            cmr["timeline_clinica"] = anam[:10]
    except Exception:
        pass
    return warnings


def _reconcile_evoluzione_primo_colloquio_inplace(data: Dict[str, Any]) -> List[str]:
    """Primo colloquio: evoluzione va svuotata (eventuali righe utili → storia)."""
    warnings: List[str] = []
    if data.get("_step1_modalita") == "evolutiva" and data.get("_step1_baseline_present"):
        return warnings
    if data.get("_step1_modalita") == "evolutiva" and not data.get("_step1_baseline_present"):
        data["_step1_modalita"] = "primo"
        warnings.append(
            "evoluzione: tag evolutiva senza baseline precedente → modalità corretta a primo."
        )
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return warnings
    evo = structured.get("evoluzione_rispetto_seduta_precedente")
    if not isinstance(evo, list) or not evo:
        return warnings
    try:
        from core.soap_fedele_colloquio import is_storia_ipotesi_terapista_line
        from core.step1_storia_filter import is_generic_mobility_benefit_line

        storia = structured.get("storia_recente_problema_attuale")
        if not isinstance(storia, list):
            storia = []
        st_set = {re.sub(r"\s+", " ", str(x).lower().strip())[:120] for x in storia}
        moved = 0
        for raw in evo:
            line = str(raw or "").strip()
            if not line or is_generic_mobility_benefit_line(line):
                continue
            if is_storia_ipotesi_terapista_line(line):
                continue
            k = re.sub(r"\s+", " ", line.lower().strip())[:120]
            if k in st_set:
                continue
            st_set.add(k)
            storia.append(line)
            moved += 1
        structured["storia_recente_problema_attuale"] = storia
        n0 = len(evo)
        structured["evoluzione_rispetto_seduta_precedente"] = []
        warnings.append(
            f"evoluzione_rispetto_seduta_precedente: svuotata primo colloquio "
            f"({n0} righe, {moved} in storia)."
        )
    except Exception:
        structured["evoluzione_rispetto_seduta_precedente"] = []
    return warnings


def sanitize_step1_parsed_inplace(
    data: Dict[str, Any],
    *,
    transcript: str = "",
) -> Step1ValidationResult:
    if not isinstance(data, dict):
        return Step1ValidationResult(ok=False, errors=["Payload Step 1 non valido."])

    if not str(transcript or "").strip():
        try:
            from core.anamnesi_remota_estrazione import risolvi_transcript_grezzo_step1

            transcript = risolvi_transcript_grezzo_step1(data)
        except Exception:
            transcript = str(
                data.get("_testo_colloquio_grezzo")
                or data.get("testo_colloquio_grezzo")
                or data.get("_testo_colloquio")
                or data.get("_testo_colloquio_per_tipo")
                or data.get("testo_sorgente")
                or ""
            ).strip()

    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        structured = {}
        data["estratto_strutturato"] = structured

    stats_before = {
        key: len(structured.get(key) or [])
        if isinstance(structured.get(key), list)
        else 0
        for key in _ESTRATTO_ARRAY_KEYS
    }
    storia_warnings: List[str] = []

    if (transcript or "").strip():
        try:
            from core.step1_bridge_copia import reconcile_estratto_da_copia_transcript_inplace

            storia_warnings.extend(
                reconcile_estratto_da_copia_transcript_inplace(data, transcript)
            )
        except Exception:
            pass

    try:
        from core.step1_estratto_reorganize import (
            collapse_identical_flood,
            reorganize_estratto_strutturato_inplace,
        )

        for key in _ESTRATTO_ARRAY_KEYS:
            raw = structured.get(key)
            if isinstance(raw, list) and len(raw) > 20:
                structured[key] = collapse_identical_flood(
                    [str(x).strip() for x in raw if str(x).strip()]
                )
        storia_warnings.extend(_storia_flood_collapse_inplace(structured))
        storia_warnings.extend(_emergency_reperti_collapse_inplace(structured))
        storia_warnings.extend(_emergency_storia_trattamento_inplace(structured))
        storia_warnings.extend(_emergency_sintomi_catalog_inplace(structured))
        storia_warnings.extend(reorganize_estratto_strutturato_inplace(structured))
        try:
            from core.fattori_modulanti_estrazione import hygiene_fattori_estratto_inplace

            storia_warnings.extend(hygiene_fattori_estratto_inplace(structured))
        except Exception:
            pass
        storia_warnings.extend(_reconcile_evoluzione_primo_colloquio_inplace(data))
        storia_warnings.extend(_depura_leak_evolutivo_step1_inplace(data))
    except Exception:
        pass

    # Pre-pass emergenza: catalogo mobilità / template trattamento in storia recente (loop LLM)
    storia_emergency = structured.get("storia_recente_problema_attuale")
    if isinstance(storia_emergency, list) and len(storia_emergency) > 0:
        try:
            from core.step1_storia_filter import (
                count_beneficio_esercizio_spam,
                count_storia_catalog_spam,
                count_storia_near_duplicate_spam,
                count_trattamento_template_spam,
                filter_storia_recente_antiloop,
            )

            if (
                len(storia_emergency) > 10
                or count_storia_catalog_spam(storia_emergency) >= 2
                or count_beneficio_esercizio_spam(storia_emergency) >= 1
                or count_storia_near_duplicate_spam(storia_emergency) >= 2
                or count_trattamento_template_spam(storia_emergency) >= 1
            ):
                filtered, piano_mv, anam_mv = filter_storia_recente_antiloop(storia_emergency)
                structured["storia_recente_problema_attuale"] = filtered
                storia_warnings.append(
                    f"storia_recente: anti-catalogo mobilità "
                    f"({len(storia_emergency)}→{len(filtered)} righe)."
                )
                if piano_mv:
                    piano = structured.get("piano_esplicito")
                    if not isinstance(piano, list):
                        piano = []
                    structured["piano_esplicito"] = final_dedup(
                        [str(x).strip() for x in piano if str(x).strip()] + piano_mv
                    )
                if anam_mv:
                    anam = structured.get("anamnesi_patologica_remota")
                    if not isinstance(anam, list):
                        anam = []
                    structured["anamnesi_patologica_remota"] = final_dedup(
                        [str(x).strip() for x in anam if str(x).strip()] + anam_mv
                    )
        except Exception:
            pass

    # Pre-pass emergenza: loop LLM reperti (rigidità/tensione ripetute)
    rep_emergency = structured.get("reperti_obiettivi_terapista")
    _rep_needs_emergency = False
    if isinstance(rep_emergency, list):
        if len(rep_emergency) > MAX_REPERTI_PER_CATEGORIA:
            _rep_needs_emergency = True
        else:
            try:
                from core.step1_reperti_filter import count_reperti_near_duplicate_spam

                if count_reperti_near_duplicate_spam(rep_emergency) >= 2:
                    _rep_needs_emergency = True
            except Exception:
                pass
    if isinstance(rep_emergency, list) and _rep_needs_emergency:
        allowed_pre = collect_cited_distretti(structured)
        for phrase in rep_emergency:
            txt = str(phrase).strip()
            if txt and not _is_bare_rigidita_line(txt):
                d = normalize_distretto(txt)
                if d != "generale":
                    allowed_pre.add(d)
        structured["reperti_obiettivi_terapista"] = final_dedup(
            filter_reperti_clinici(
                [str(x) for x in rep_emergency if str(x).strip()],
                allowed_pre,
                max_items=MAX_REPERTI_PER_CATEGORIA,
            )
        )

    allowed_distretti = collect_cited_distretti(structured)
    reperti_raw = structured.get("reperti_obiettivi_terapista")
    if isinstance(reperti_raw, list):
        for phrase in reperti_raw:
            txt = str(phrase).strip()
            if txt and not _is_bare_rigidita_line(txt):
                d = normalize_distretto(txt)
                if d != "generale":
                    allowed_distretti.add(d)

    evo_warnings: List[str] = []
    try:
        from core.step1_iter_evolutivo import enrich_storia_recente_evolutivo_inplace

        evo_warnings = enrich_storia_recente_evolutivo_inplace(data)
    except Exception:
        evo_warnings = []
    storia_warnings.extend(_reconcile_evoluzione_primo_colloquio_inplace(data))
    storia_warnings.extend(_depura_leak_evolutivo_step1_inplace(data))

    for key in _ESTRATTO_ARRAY_KEYS:
        raw = [str(x).strip() for x in (structured.get(key) or []) if str(x).strip()]
        cap = cap_for_estratto_array(key, structured)

        if key in _ATOMIZE_KEYS:
            raw = atomize_string_list(raw, max_items=MAX_ITEMS_PER_ARRAY)
        elif key == "reperti_obiettivi_terapista":
            raw = filter_reperti_clinici(
                raw, allowed_distretti, max_items=max(cap, MAX_REPERTI_PER_CATEGORIA)
            )

        if key == "sintomi_attuali" and len(raw) > cap:
            raw = raw[: cap * 3]
        raw = raw[:cap]
        deduped = final_dedup(raw)
        if key == "storia_recente_problema_attuale" and deduped:
            try:
                from core.step1_storia_filter import (
                    count_mobility_catalog_spam,
                    count_trattamento_template_spam,
                    filter_storia_recente_antiloop,
                    strip_storia_ipotesi_terapista,
                )

                deduped, piano_ip = strip_storia_ipotesi_terapista(deduped)
                if piano_ip:
                    piano = structured.get("piano_esplicito")
                    if not isinstance(piano, list):
                        piano = []
                    structured["piano_esplicito"] = final_dedup(
                        [str(x).strip() for x in piano if str(x).strip()] + piano_ip
                    )[:MAX_ITEMS_PER_ARRAY]

                if (
                    count_mobility_catalog_spam(deduped) >= 2
                    or count_trattamento_template_spam(deduped) >= 1
                    or len(deduped) > 14
                ):
                    deduped, piano_mv, anam_mv = filter_storia_recente_antiloop(deduped)
                    if piano_mv:
                        piano = structured.get("piano_esplicito")
                        if not isinstance(piano, list):
                            piano = []
                        structured["piano_esplicito"] = final_dedup(
                            [str(x).strip() for x in piano if str(x).strip()] + piano_mv
                        )[:MAX_ITEMS_PER_ARRAY]
                    if anam_mv:
                        anam = structured.get("anamnesi_patologica_remota")
                        if not isinstance(anam, list):
                            anam = []
                        structured["anamnesi_patologica_remota"] = final_dedup(
                            [str(x).strip() for x in anam if str(x).strip()] + anam_mv
                        )[:MAX_ITEMS_PER_ARRAY]
            except Exception:
                pass
        structured[key] = deduped[:cap]

    try:
        from core.step1_estratto_reorganize import reorganize_estratto_strutturato_inplace

        storia_warnings.extend(reorganize_estratto_strutturato_inplace(structured))
    except Exception:
        pass
    storia_warnings.extend(_reconcile_evoluzione_primo_colloquio_inplace(data))
    storia_warnings.extend(_depura_leak_evolutivo_step1_inplace(data))

    llm_discarded = len(data.get("clinical_facts") or []) if isinstance(
        data.get("clinical_facts"), list
    ) else 0
    data["clinical_facts"] = build_clinical_facts_from_estratto(structured)

    try:
        from core.clinical_text_orthography import apply_orthography_to_step1_parsed_inplace

        apply_orthography_to_step1_parsed_inplace(data)
    except Exception:
        pass

    try:
        from core.soap_step1_invariants import strip_soap_section_prefix_leak

        narr = data.get("narrativa_clinica_estratta")
        if isinstance(narr, str) and narr.strip():
            data["narrativa_clinica_estratta"] = strip_soap_section_prefix_leak(narr)
        for key in _ESTRATTO_ARRAY_KEYS:
            raw = structured.get(key)
            if isinstance(raw, list):
                structured[key] = [
                    strip_soap_section_prefix_leak(str(x).strip())
                    for x in raw
                    if strip_soap_section_prefix_leak(str(x).strip())
                ]
        scrub_piano_esplicito_none(structured)
    except Exception:
        pass

    if (transcript or "").strip():
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                _LATERALITA_POSTPROCESS_FLAG,
                applica_postprocess_lateralita_step1,
            )

            if not str(data.get("_testo_colloquio_grezzo") or "").strip():
                data["_testo_colloquio_grezzo"] = transcript.strip()
            if not data.get(_LATERALITA_POSTPROCESS_FLAG):
                applica_postprocess_lateralita_step1(data, transcript=transcript)
        except Exception as _lat_err:
            storia_warnings.append(f"lateralita_chiarimenti: skip ({_lat_err})")
        try:
            from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

            enrich_step1_da_grezzo_inplace(data)
        except Exception as _mot_err:
            storia_warnings.append(f"motivo_grezzo_enrich: skip ({_mot_err})")
        try:
            from core.anamnesi_remota_estrazione import (
                arricchisci_estratto_da_transcript_grezzo_inplace,
            )

            arricchisci_estratto_da_transcript_grezzo_inplace(data, transcript)
            storia_warnings.extend(_depura_leak_evolutivo_step1_inplace(data))
        except Exception as _anam_err:
            storia_warnings.append(f"anamnesi_grezzo_enrich: skip ({_anam_err})")

    validation = validate_step1_parsed(data)
    try:
        from core.prima_visita_pipeline import apply_prima_visita_pipeline_inplace

        validation.warnings.extend(apply_prima_visita_pipeline_inplace(data))
    except Exception as _pv_err:
        validation.warnings.append(f"prima_visita_pipeline: skip ({_pv_err})")
    for key, n_before in stats_before.items():
        if n_before > MAX_LIST_OVERFLOW:
            validation.ok = False
            validation.errors.append(
                f"Output non valido: overflow in {key} ({n_before} > {MAX_LIST_OVERFLOW} "
                "elementi prima della sanitizzazione)."
            )
    validation.stats["counts_before_sanitize"] = stats_before
    validation.stats["counts_after_sanitize"] = {
        key: len(structured.get(key) or [])
        if isinstance(structured.get(key), list)
        else 0
        for key in _ESTRATTO_ARRAY_KEYS
    }
    validation.stats["cited_distretti"] = sorted(allowed_distretti)
    if stats_before.get("reperti_obiettivi_terapista", 0) > MAX_REPERTI_PER_CATEGORIA:
        validation.warnings.append(
            f"reperti_obiettivi_terapista: ridotti da {stats_before['reperti_obiettivi_terapista']} "
            f"a ≤{MAX_REPERTI_PER_CATEGORIA} (filtro anti-loop rigidità)."
        )
    validation.warnings.extend(evo_warnings)
    validation.warnings.extend(storia_warnings)

    data["_step1_pipeline"] = {
        "version": PIPELINE_VERSION,
        "ok": validation.ok,
        "errors": list(validation.errors),
        "warnings": list(validation.warnings),
        "stats": dict(validation.stats),
        "llm_clinical_facts_discarded": llm_discarded,
        "clinical_facts_built": len(data.get("clinical_facts") or []),
    }
    return validation


def is_transcript_dump_narrativa(narr: str, grezzo_len: Optional[int] = None) -> bool:
    """True se la narrativa sembra un dump del transcript grezzo (F5)."""
    n = len((narr or "").strip())
    if n < 8000:
        if grezzo_len and grezzo_len > 0:
            return n >= int(grezzo_len * 0.72)
        return False
    if grezzo_len and grezzo_len > 0:
        return n >= int(grezzo_len * 0.72)
    return n >= 12000


def finalize_step1_output_inplace(
    data: Dict[str, Any],
    *,
    grezzo_len: Optional[int] = None,
    source_narrativa: Optional[str] = None,
) -> Dict[str, Any]:
    """
    F5: sanitize + ricostruisce narrativa da estratto_strutturato se sembra dump transcript.
    Ritorna stats minime (incluse in _step1_pipeline.finalize).
    """
    stats: Dict[str, Any] = {"narrativa_rebuilt_from_estratto": False}
    if not isinstance(data, dict):
        return stats

    sanitize_step1_parsed_inplace(data)

    narr = str(data.get("narrativa_clinica_estratta") or source_narrativa or "").strip()
    stats["narr_len_before"] = len(narr)
    if not is_transcript_dump_narrativa(narr, grezzo_len):
        stats["narr_len_after"] = len(narr)
        pipe = data.setdefault("_step1_pipeline", {})
        if isinstance(pipe, dict):
            pipe["finalize"] = stats
        return stats

    try:
        from core.clinical_extract_step1 import (
            _clinical_medical_reasoning_to_text,
            _estratto_strutturato_has_content,
            _narrativa_da_estratto_strutturato,
        )

        if not _estratto_strutturato_has_content(data):
            stats["narr_len_after"] = len(narr)
            pipe = data.setdefault("_step1_pipeline", {})
            if isinstance(pipe, dict):
                pipe["finalize"] = stats
            return stats

        sn = (_narrativa_da_estratto_strutturato(data) or "").strip()
        if not sn:
            stats["narr_len_after"] = len(narr)
            pipe = data.setdefault("_step1_pipeline", {})
            if isinstance(pipe, dict):
                pipe["finalize"] = stats
            return stats

        cmr = _clinical_medical_reasoning_to_text(data)
        if cmr and "### Clinical Medical Reasoning" not in sn:
            sn = f"{sn}\n\n{cmr}"
        data["narrativa_clinica_estratta"] = sn
        stats["narrativa_rebuilt_from_estratto"] = True
        stats["narr_len_after"] = len(sn)
    except Exception as exc:
        stats["finalize_error"] = str(exc)
        stats["narr_len_after"] = len(narr)

    pipe = data.setdefault("_step1_pipeline", {})
    if isinstance(pipe, dict):
        pipe["finalize"] = stats
    return stats
