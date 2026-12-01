# -*- coding: utf-8 -*-
"""Step 1 Canonico — gate di qualità input-derived (Fase 3).

Le attese si **derivano dall'input**, non da soglie cablate. Il gate combina
segnali a precisione decrescente, separati per impatto:

CONTROLLI HARD (fanno fallire il gate → la pipeline può abortire/rigenerare):
  - strutturale: narrativa non vuota, non solo placeholder, sezioni S/O/A/P;
  - red-flag del catalogo safety-net (farmaci, traumi, interventi, fattori di
    rischio): se citati nel grezzo DEVONO sopravvivere nella narrativa. Alta
    precisione, ma copre solo i concetti del catalogo.

SEGNALI SOFT (solo warning + metriche, NON bloccano): valgono su QUALSIASI
colloquio e danno un recall reale anche fuori dal catalogo:
  - recall dei termini distintivi del grezzo (parole lunghe + acronimi);
  - preservazione dei valori numerici/misure (decimali e rapporti tipo 7/8).

Motivazione: un'euristica generica è utile come spia, ma troppo rumorosa per
abortire estrazioni buone; quindi informa senza bloccare. Usabile da test e tool
di verifica Step 1 prima di integrazione nel flusso colloquio.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional

_PLACEHOLDER_MARK = "nessun dato clinico esplicito"

# Parole comuni (len>=5) non distintive: escluse dai token salienti.
# Include funzioni grammaticali e verbi/avverbi tipici della narrazione clinica
# (assume, riferisce, presenta…) che altrimenti farebbero da falsa "ancora".
_STOPWORDS = {
    "paziente", "pazienti", "riferisce", "riferito", "riferita", "circa",
    "durante", "perche", "perché", "questo", "questa", "quello", "quella",
    "quando", "mentre", "anche", "della", "dello", "delle", "degli", "sono",
    "essere", "molto", "molti", "molte", "senza", "sopra", "sotto", "presente",
    "presenta", "presso", "stato", "stata", "adolescenza", "successivamente",
    "inoltre", "quindi", "assume", "assumere", "assunzione", "lamenta",
    "accusa", "mostra", "evidenzia", "evidenziato", "soffre", "viene",
    "essendo", "avere", "fatto", "fatti", "dovuto", "presumibilmente",
    "anamnesi", "soggettivo", "obiettivo", "valutazione", "ultimi", "alcuni",
    "diversi", "presentava", "presentano", "presentato", "comunque", "verso",
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")


def _strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def salient_tokens(text: str) -> set:
    """
    Token clinicamente distintivi: parole >=5 caratteri (no stopword) + acronimi
    maiuscoli (PSA, RX, TAC, VES, PCR…). Tutto normalizzato (minuscolo, no accenti).
    """
    if not text:
        return set()
    norm = _strip_accents(text).lower()
    out = {t for t in _TOKEN_RE.findall(norm) if len(t) >= 5 and t not in _STOPWORDS}
    for acr in _ACRONYM_RE.findall(text):
        out.add(_strip_accents(acr).lower())
    return out


def _is_atomic_rule_fact(fact: Any) -> bool:
    """Vero per i fatti delle regole atomiche (regex puntuali, overfit su un colloquio benchmark)."""
    meta = getattr(fact, "metadata", None) or {}
    if isinstance(meta, dict) and meta.get("atomic_rule"):
        return True
    tags = getattr(fact, "tags", None) or []
    return "atomic_rule_deterministica" in tags


def _expected_facts(grezzo: str) -> List[Any]:
    """
    Fatti clinici **generali** attesi dal grezzo, deduplicati per label.

    Usa i safety-net pattern (categorie cliniche generalizzabili: farmaci, traumi,
    interventi, fattori di rischio…) ed **esclude** le regole atomiche, che sono
    espressioni regolari cablate su un singolo colloquio benchmark e non
    generalizzano (penalizzerebbero a torto colloqui diversi).
    """
    from core.clinical_pipeline_step1 import extract_safety_net_facts

    facts: List[Any] = []
    try:
        # NB: extract_safety_net_facts include internamente anche gli atomici → li filtriamo.
        facts.extend(extract_safety_net_facts(grezzo))
    except Exception:
        pass

    seen: set = set()
    uniq: List[Any] = []
    for f in facts:
        if _is_atomic_rule_fact(f):
            continue
        key = _strip_accents((getattr(f, "label", "") or "")).lower().strip()
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(f)
    return uniq


def _fact_anchors(fact: Any) -> set:
    """
    Ancore distintive del fatto: **tutti** i token clinici salienti del testo
    grezzo citato (parole >=5 post-stopword + acronimi PSA/TAC/RX…). Il fatto è
    coperto se *almeno una* di queste ancore sopravvive nella narrativa: così un
    concetto portante che resta (es. `coxartrosi`, `protesi`, `PSA`) basta, anche
    se la parafrasi cambia le parole di contorno.
    """
    toks: set = set()
    for ev in getattr(fact, "evidence", None) or []:
        toks |= salient_tokens(getattr(ev, "quote", "") or "")
    return toks


def _common_prefix_len(a: str, b: str) -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def _narr_word_tokens(narr_norm: str) -> List[str]:
    """Token-parola della narrativa (già normalizzata) per il match per radice."""
    return [t for t in _TOKEN_RE.findall(narr_norm) if len(t) >= 4]


def _anchor_in_narrativa(anchors: set, narr_norm: str, narr_words: List[str]) -> bool:
    """
    Vero se almeno un'ancora compare nella narrativa normalizzata.

    - Token lunghi (>=5): match per **radice condivisa** con un token della
      narrativa (prefisso comune >=6, oppure uno prefisso dell'altro con radice
      >=5). Sopravvive alle varianti morfologiche anche con suffissi diversi
      (coronarografia ↔ coronariche, coxartrosi ↔ coxartrosica).
    - Acronimi/sigle corte (2-4): match per **parola intera** (niente falsi
      positivi dentro altre parole).
    """
    for a in anchors:
        if len(a) >= 5:
            # (a) radice come sottostringa: copre i prefissi aggiunti
            #     (colesterolo ↔ ipercolesterolemia).
            if len(a) >= 7 and a[:-2] in narr_norm:
                return True
            # (b) radice condivisa coi token: copre i suffissi divergenti
            #     (coronarografia ↔ coronariche).
            for w in narr_words:
                p = _common_prefix_len(a, w)
                if p >= 6 or (p >= 5 and (p == len(a) or p == len(w))):
                    return True
        elif re.search(r"\b" + re.escape(a) + r"\b", narr_norm):
            return True
    return False


_SECTION_TITLE_WORDS = {
    "anamnesi", "soggettivo", "obiettivo", "valutazione", "evolutiva",
    "evolutivadellostatoclinico", "assessment", "plan", "piano", "sintomi",
    "riferiti", "palpazione", "tart", "funzionale", "stato", "clinico", "dello",
    "della", "esame", "reperti", "sintesi", "clinica",
}

# Stopword italiane di fallback se spaCy non è disponibile (solo per i termini soft).
_FALLBACK_STOP = {
    "perche", "quindi", "pero", "quando", "mentre", "anche", "ancora", "sempre",
    "dopo", "prima", "perche", "questo", "quello", "questa", "quella", "questi",
    "quelle", "molto", "molti", "molte", "tanto", "poco", "tutto", "tutti",
    "niente", "nulla", "qualche", "alcuni", "diversi", "altro", "altri", "altra",
    "stesso", "stessa", "essere", "avere", "fare", "detto", "fatto", "andare",
    "venire", "potere", "dovere", "volere", "adesso", "allora", "comunque",
    "praticamente", "sostanzialmente", "diciamo", "ecco", "magari", "proprio",
    "insomma", "cioe", "perfetto", "esatto", "okay", "giorno", "giorni", "volta",
    "volte", "cosa", "cose", "modo", "parte", "punto", "periodo", "momento",
    "signore", "signora", "dottore", "dottoressa", "grazie", "buongiorno",
}

_DECIMAL_RE = re.compile(r"\b\d+[.,]\d+\b")
_RATIO_RE = re.compile(r"\b\d+\s*/\s*\d+\b")

_STOP_CACHE: Optional[set] = None


def _content_stopwords() -> set:
    """Stopword per i termini distintivi: spaCy IT se disponibile, altrimenti fallback."""
    global _STOP_CACHE
    if _STOP_CACHE is not None:
        return _STOP_CACHE
    base = set(_STOPWORDS) | _SECTION_TITLE_WORDS | _FALLBACK_STOP
    try:
        from spacy.lang.it.stop_words import STOP_WORDS  # leggero: solo un set

        base |= {_strip_accents(w).lower() for w in STOP_WORDS}
    except Exception:
        pass
    _STOP_CACHE = base
    return base


def distinctive_terms(grezzo: str, limit: int = 40) -> List[str]:
    """
    Termini distintivi del grezzo, **domain-agnostic**: parole di contenuto
    lunghe (>=6, non stopword) + acronimi (PSA/TAC/RX…). Ordinati per lunghezza
    decrescente (i termini lunghi tendono a essere clinici) e limitati.
    """
    if not grezzo:
        return []
    stop = _content_stopwords()
    norm = _strip_accents(grezzo).lower()
    terms: set = {t for t in _TOKEN_RE.findall(norm) if len(t) >= 6 and t.isalpha() and t not in stop}
    for acr in _ACRONYM_RE.findall(grezzo):
        terms.add(_strip_accents(acr).lower())
    return sorted(terms, key=lambda w: (-len(w), w))[:limit]


def _numeric_values(text: str) -> set:
    """Valori numerici distintivi: decimali (1,67 / 83,7) e rapporti (7/8 / 120/80)."""
    vals: set = set()
    for m in _DECIMAL_RE.findall(text or ""):
        vals.add(m.replace(",", "."))
    for m in _RATIO_RE.findall(text or ""):
        vals.add(re.sub(r"\s+", "", m))
    return vals


def _numeric_view(narr_norm: str) -> str:
    """Narrativa normalizzata per il match numerico (virgola→punto, rapporti compattati)."""
    v = narr_norm.replace(",", ".")
    return re.sub(r"\s*/\s*", "/", v)


def _soft_threshold(nome: str, default: float) -> float:
    try:
        from core.config import Config as _Cfg

        return float(getattr(_Cfg, nome, default) or default)
    except Exception:
        return default


def _is_placeholder_only(narr: str) -> bool:
    """Narrativa composta solo da placeholder/titoli (nessun contenuto clinico reale)."""
    content_words = 0
    for raw in narr.split("\n"):
        low = _strip_accents(raw).lower()
        if _PLACEHOLDER_MARK in low:
            continue  # riga placeholder: nessun contenuto
        for w in re.findall(r"[a-z]+", low):
            if w not in _SECTION_TITLE_WORDS:
                content_words += 1
    return content_words < 3


def validate_step1_gate(
    grezzo: str,
    narrativa: str,
    parsed: Optional[Dict[str, Any]] = None,
    *,
    min_coverage: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Valida l'output Step 1.

    Ritorna dict: {ok, errors, warnings, metrics}.
    - Strutturale: narrativa non vuota, non solo placeholder, struttura organizzata.
    - Input-derived: ogni fatto clinico deterministico del grezzo deve comparire
      nella narrativa (copertura >= min_coverage).
    """
    if min_coverage is None:
        try:
            from core.config import Config as _Cfg

            min_coverage = float(getattr(_Cfg, "STEP1_GATE_MIN_COVERAGE", 1.0) or 1.0)
        except Exception:
            min_coverage = 1.0

    errors: List[str] = []
    warnings: List[str] = []
    narr = (narrativa or "").strip()

    # --- Strutturale ---
    rep_stats: Dict[str, Any] = {"sentences": 0, "unique": 0, "duplicate_ratio": 0.0, "max_repeat": 0}
    frag_stats: Dict[str, Any] = {"fragments": 0, "unique": 0, "duplicate_ratio": 0.0, "max_repeat": 0}
    ngram_stats: Dict[str, Any] = {"ngrams": 0, "unique": 0, "repeat_ratio": 0.0, "max_repeat": 0}
    if not narr:
        errors.append("narrativa Step 1 vuota")
    else:
        if _is_placeholder_only(narr):
            errors.append("narrativa Step 1 composta solo da placeholder")
        try:
            from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

            if not sembra_trascrizione_clinica_organizzata(narr):
                errors.append("struttura clinica organizzata assente (sezioni S/O/A/P)")
        except Exception:
            pass
        # Degenerazione da loop di ripetizione dell'LLM (es. stessa frase x100).
        try:
            from core.step1_sanitize import (
                fragment_repetition_stats,
                is_degenerate,
                ngram_repetition_stats,
                repetition_stats,
            )

            rep_stats = repetition_stats(narr)
            frag_stats = fragment_repetition_stats(narr)
            ngram_stats = ngram_repetition_stats(narr)
            if is_degenerate(narr):
                errors.append(
                    "degenerazione da ripetizione dell'LLM "
                    f"(frase ripetuta fino a {rep_stats['max_repeat']}x, "
                    f"duplicati {rep_stats['duplicate_ratio']:.0%})"
                )
        except Exception:
            frag_stats = {"fragments": 0, "unique": 0, "duplicate_ratio": 0.0, "max_repeat": 0}
            ngram_stats = {"ngrams": 0, "unique": 0, "repeat_ratio": 0.0, "max_repeat": 0}
            pass

    # --- Input-derived coverage ---
    narr_norm = _strip_accents(narr).lower()
    narr_words = _narr_word_tokens(narr_norm)
    expected = _expected_facts(grezzo or "")
    total = 0
    covered = 0
    missing: List[str] = []
    for f in expected:
        anchors = _fact_anchors(f)
        if not anchors:
            continue
        total += 1
        if _anchor_in_narrativa(anchors, narr_norm, narr_words):
            covered += 1
        else:
            missing.append(getattr(f, "label", "") or "(fatto)")

    coverage_ratio = (covered / total) if total else 1.0
    if total and coverage_ratio < min_coverage:
        errors.append(
            f"copertura fatti clinici insufficiente ({covered}/{total}, "
            f"min {min_coverage:.0%}); mancano: {', '.join(missing[:6])}"
        )

    # --- Segnale SOFT 1: recall dei termini distintivi del grezzo (generale) ---
    terms = distinctive_terms(grezzo or "")
    terms_total = 0
    terms_covered = 0
    terms_missing: List[str] = []
    for t in terms:
        terms_total += 1
        if _anchor_in_narrativa({t}, narr_norm, narr_words):
            terms_covered += 1
        else:
            terms_missing.append(t)
    term_recall = (terms_covered / terms_total) if terms_total else 1.0
    if narr and terms_total >= 5 and term_recall < _soft_threshold("STEP1_GATE_MIN_TERM_RECALL", 0.5):
        warnings.append(
            f"recall termini distintivi basso ({terms_covered}/{terms_total}, "
            f"{term_recall:.0%}); possibili omissioni: {', '.join(terms_missing[:8])}"
        )

    # --- Segnale SOFT 2: preservazione valori numerici/misure (generale) ---
    measures = _numeric_values(grezzo or "")
    narr_num = _numeric_view(narr_norm)
    measures_missing = sorted(v for v in measures if v not in narr_num)
    measures_covered = len(measures) - len(measures_missing)
    if narr and measures_missing:
        warnings.append(
            f"valori numerici non riportati nella narrativa: {', '.join(measures_missing[:8])}"
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "metrics": {
            "expected_facts": total,
            "covered_facts": covered,
            "coverage_ratio": round(coverage_ratio, 3),
            "missing": missing[:12],
            "term_recall_ratio": round(term_recall, 3),
            "terms_total": terms_total,
            "terms_covered": terms_covered,
            "terms_missing": terms_missing[:12],
            "measures_total": len(measures),
            "measures_covered": measures_covered,
            "measures_missing": measures_missing[:12],
            "repetition": rep_stats,
            "fragment_repetition": frag_stats,
            "ngram_repetition": ngram_stats,
        },
    }
