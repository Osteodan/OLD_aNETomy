# -*- coding: utf-8 -*-
"""
Gate deterministico incipit S per profilo ``nuova_valutazione`` (Pipeline B).

Se ``analisi_evolutiva`` ha ``nuovi_emersi`` ma ``peggiorati`` vuoto e il grezzo
non attesta peggioramento globale, vieta l'incipit «peggioramento rispetto alla
visità/seduta precedente» e riscrive solo il lead su novità evidence-gated.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_GLOBAL_PEGGIORAMENTO_LEAD = re.compile(
    r"(?i)\b(?:un\s+)?peggioramento\s+(?:dei\s+sintomi\s+)?rispetto\s+(?:alla\s+)?"
    r"(?:precedente\s+)?(?:visit[aeà]|sedut[ae])"
)
_RX_GREZZO_PEGGIORAMENTO_GLOBALE = re.compile(
    r"(?i)\b(?:peggior(?:amento|ato)\s+(?:generale|complessivo|dei\s+sintomi|globale)|"
    r"tutto\s+(?:peggior|è\s+peggio)|"
    r"peggioramento\s+(?:generale|complessivo)\s+rispetto)\b"
)
_RX_REDUNDANT_NOVITA = re.compile(
    r"(?i)^(?:,\s*)?(?:con\s+l['']?(?:insorgenza|comparsa)\s+di\s+"
    r"(?:un\s+)?(?:nuov[oa]\s+)?(?:dolore|fastidio|bruciore|parestesia)[^.]*\.?\s*)"
)
_RX_FIRST_SENTENCE = re.compile(r"^([^.!?]+[.!?])\s*(.*)", re.S)


def extract_evo_context_from_soap(soap: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Estrae profilo percorso e bucket ``analisi_evolutiva.confronto_sintomi``."""
    out: Dict[str, Any] = {
        "profilo_percorso": "",
        "nuovi_emersi": [],
        "peggiorati": [],
        "invariati": [],
        "migliorati": [],
    }
    if not isinstance(soap, dict):
        return out
    profilo = str(
        soap.get("_profilo_percorso_operatore")
        or soap.get("_tipo_seduta_percorso")
        or ""
    ).strip().lower()
    if not profilo:
        try:
            from core.sintassi_clinica_italiana import risolvi_contesto_seduta

            step1 = soap.get("_step1_parsed")
            if not isinstance(step1, dict):
                step1 = None
            profilo = risolvi_contesto_seduta(step1, soap=soap)
        except Exception:
            profilo = ""
    out["profilo_percorso"] = profilo or ""

    ae = soap.get("analisi_evolutiva")
    cs = ae.get("confronto_sintomi") if isinstance(ae, dict) else None
    if not isinstance(cs, dict):
        cs = {}
    for key in ("nuovi_emersi", "peggiorati", "invariati", "migliorati"):
        raw = cs.get(key) or []
        if isinstance(raw, list):
            out[key] = [str(x).strip() for x in raw if str(x).strip()]
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _grezzo_attesta_peggioramento_globale(grezzo: str) -> bool:
    g = str(grezzo or "")
    if not g.strip():
        return False
    return bool(_RX_GREZZO_PEGGIORAMENTO_GLOBALE.search(g))


def _novita_evidence_in_grezzo(nuovo: str, grezzo: str) -> bool:
    """True se la novità è plausibile nel grezzo (distretto o substring)."""
    n = str(nuovo or "").strip()
    g = str(grezzo or "")
    if not n:
        return False
    if not g.strip():
        return True
    if _norm(n[:40]) in _norm(g):
        return True
    try:
        from core.s_delta_evolutiva import _distretti_in_text

        doms_n = _distretti_in_text(n)
        doms_g = _distretti_in_text(g)
        if doms_n and doms_n & doms_g:
            return True
    except Exception:
        pass
    # Token distretto nel testo nuovo (es. «coscia»)
    for tok in ("coscia", "lombare", "cervicale", "ginocchio", "spalla", "masticazione"):
        if tok in _norm(n) and tok in _norm(g):
            return True
    return False


def _build_novita_lead(nuovo: str) -> str:
    n = str(nuovo or "").strip().rstrip(".")
    if not n:
        return ""
    if re.match(r"(?i)^riferisce\b", n):
        lead = n[0].upper() + n[1:]
        return lead if lead.endswith(".") else f"{lead}."
    if re.match(r"(?i)^(comparsa|insorgenza|emers)", n):
        return f"Riferisce {n[0].lower()}{n[1:]}."
    return f"Riferisce {n[0].lower()}{n[1:]}."


def _rewrite_prosa_lead(prosa: str, novita_lead: str) -> str:
    t = str(prosa or "").strip()
    lead = str(novita_lead or "").strip()
    if not t or not lead:
        return t
    m = _RX_FIRST_SENTENCE.match(t)
    if not m:
        return lead
    rest = _RX_REDUNDANT_NOVITA.sub("", (m.group(2) or "").strip())
    if rest:
        return f"{lead.rstrip('.')}. {rest}"
    return lead


def is_global_peggioramento_lead(text: str) -> bool:
    return bool(_RX_GLOBAL_PEGGIORAMENTO_LEAD.search(str(text or "")))


def fix_nuova_valutazione_lead(
    prosa: str,
    *,
    profilo_percorso: str = "",
    evo_buckets: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Tuple[str, bool]:
    """
    Riscrive solo l'incipit se profilo ``nuova_valutazione``, ``peggiorati`` vuoto,
    novità attestate e lead con peggioramento globale non supportato dal grezzo.
    """
    profilo = str(profilo_percorso or "").strip().lower()
    if profilo != "nuova_valutazione":
        return str(prosa or ""), False

    buckets = evo_buckets if isinstance(evo_buckets, dict) else {}
    peggiorati: List[str] = list(buckets.get("peggiorati") or [])
    nuovi: List[str] = list(buckets.get("nuovi_emersi") or [])

    if peggiorati or not nuovi:
        return str(prosa or ""), False

    text = str(prosa or "").strip()
    if not is_global_peggioramento_lead(text):
        return text, False

    if _grezzo_attesta_peggioramento_globale(grezzo):
        return text, False

    novita = next((n for n in nuovi if _novita_evidence_in_grezzo(n, grezzo)), "")
    if not novita and grezzo.strip():
        return text, False
    if not novita:
        novita = nuovi[0]

    lead = _build_novita_lead(novita)
    if not lead:
        return text, False

    return _rewrite_prosa_lead(text, lead), True


def apply_nuova_valutazione_lead_gate(
    prosa: str,
    *,
    soap: Optional[Dict[str, Any]] = None,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """Applica il gate e ritorna (prosa, report)."""
    report: Dict[str, Any] = {"applied": False}
    ctx = evo_context if isinstance(evo_context, dict) else {}
    if not ctx and isinstance(soap, dict):
        ctx = extract_evo_context_from_soap(soap)
    profilo = profilo_percorso or str(ctx.get("profilo_percorso") or "")

    fixed, changed = fix_nuova_valutazione_lead(
        prosa,
        profilo_percorso=profilo,
        evo_buckets=ctx,
        grezzo=grezzo,
    )
    if changed:
        report["applied"] = True
        report["action"] = "nuova_valutazione_lead_rewrite"
    return fixed, report


def align_smart_scheda_quadro(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
) -> None:
    """Allinea ``_smart_scheda.quadro_clinico`` se stesso pattern dell'incipit S."""
    if not isinstance(soap, dict):
        return
    scheda = soap.get("_smart_scheda")
    if not isinstance(scheda, dict):
        return
    qc = str(scheda.get("quadro_clinico") or "").strip()
    if not qc or not is_global_peggioramento_lead(qc):
        return
    ctx = evo_context if isinstance(evo_context, dict) else extract_evo_context_from_soap(soap)
    fixed, changed = fix_nuova_valutazione_lead(
        qc,
        profilo_percorso=str(ctx.get("profilo_percorso") or ""),
        evo_buckets=ctx,
        grezzo=grezzo,
    )
    if changed:
        scheda = dict(scheda)
        scheda["quadro_clinico"] = fixed
        soap["_smart_scheda"] = scheda


def format_evo_context_prompt_block(
    *,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
) -> str:
    """Blocco prompt strutturato per Pipeline B evolutiva."""
    profilo = str(profilo_percorso or "").strip().lower()
    ctx = evo_context if isinstance(evo_context, dict) else {}
    if not profilo and not any(ctx.get(k) for k in ("nuovi_emersi", "peggiorati", "invariati", "migliorati")):
        return ""

    def _fmt(key: str) -> str:
        items = ctx.get(key) or []
        if not items:
            return "(nessuno)"
        return "; ".join(str(x).strip().rstrip(".") for x in items[:6] if str(x).strip())

    lines = [
        "\nContesto evolutivo strutturato (solo guida; non inventare oltre il trascritto):",
    ]
    if profilo:
        lines.append(f"- Profilo seduta: {profilo}")
    lines.extend(
        [
            f"- Nuovi emersi oggi: {_fmt('nuovi_emersi')}",
            f"- Peggiorati: {_fmt('peggiorati')}",
            f"- Invariati (solo contesto, non aprire su di essi): {_fmt('invariati')}",
            f"- Migliorati: {_fmt('migliorati')}",
        ]
    )
    if profilo == "nuova_valutazione":
        lines.append(
            "- NUOVA VALUTAZIONE: apri sul motivo/sintomo NUOVO emerso oggi. "
            "I filoni precedenti invariati sono solo contesto in coda, non il lead."
        )
        lines.append(
            "- Includi lateralità, pattern temporale (risveglio/mattina/durata) e "
            "modificatori funzionali se attestati nel trascritto."
        )
        lines.append(
            "- Chiudi con una frase breve su filoni invariati se detti nel trascritto "
            "(es. ginocchio operato stabile), max 1 frase."
        )
        lines.append(
            "- VIETATO incipit globale «peggioramento rispetto alla visita/seduta precedente» "
            "se non ci sono filoni peggiorati attestati nel trascritto di questa seduta."
        )
        lines.append(
            "- Memoria di percorso: APR stabile + filone precedente in storia_clinica "
            "(Motivazioni percorso / archivio), non nel lead S."
        )
    elif profilo == "riattivazione_da_manutenzione":
        lines.append(
            "- RIATTIVAZIONE: apri S sul motivo di oggi (riapertura piano). "
            "Baseline e percorso già svolto restano in storia_clinica; non dump dei "
            "sintomi attuali della seduta precedente nel lead."
        )
        lines.append(
            "- «Invariati» solo se il paziente li cita oggi; vietato copiare la S N-1."
        )
    elif profilo in ("follow_up_stesso_motivo", "manutenzione_preventiva"):
        lines.append(
            "- FOLLOW-UP: puoi citare miglioramento/peggioramento/invariato solo per filoni "
            "con evidenza nel trascritto di oggi."
        )
    return "\n".join(lines) + "\n"


_RX_LATERALITA_GREZZO = re.compile(
    r"(?i)\b(?:coscia|ginocchio|spalla|lombare|cervicale|piede|anca)\s+"
    r"(destr[oa]|sinistr[oa]|dx|sx)\b"
)
_RX_RISVEGLIO_GREZZO = re.compile(
    r"(?i)\b(?:al\s+risveglio|alla\s+mattina|mattina\s+presto|quando\s+si\s+alza\s+"
    r"(?:dal\s+letto)?)\b"
)


def _laterality_from_grezzo(grezzo: str, distretto: str) -> str:
    g = str(grezzo or "")
    d = str(distretto or "").strip().lower()
    if not g or not d:
        return ""
    pat = re.compile(
        rf"(?i)\b{re.escape(d)}\s+(destr[oa]|sinistr[oa]|dx|sx)\b"
    )
    m = pat.search(g)
    if not m:
        return ""
    side = m.group(1).lower()
    if side in ("destra", "destro", "dx"):
        return "destra"
    if side in ("sinistra", "sinistro", "sx"):
        return "sinistra"
    return ""


def _sentence_missing_in_prosa(prosa: str, fragment: str) -> bool:
    return _norm(fragment[:30]) not in _norm(prosa)


def enrich_nuova_valutazione_s_context(
    prosa: str,
    *,
    profilo_percorso: str = "",
    evo_buckets: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Tuple[str, bool]:
    """
    Arricchisce S per nuova_valutazione: lateralità da grezzo, HPI risveglio, invariati in coda.
    Evidence-gated; non inventa oltre grezzo / bucket evolutivi.
    """
    profilo = str(profilo_percorso or "").strip().lower()
    if profilo != "nuova_valutazione":
        return str(prosa or ""), False

    text = str(prosa or "").strip()
    g = str(grezzo or "")
    buckets = evo_buckets if isinstance(evo_buckets, dict) else {}
    changed = False

    # Lateralità: sostituisci (lato?) se il grezzo la attesta
    if "(lato?)" in text.lower() or "lato?" in text.lower():
        for dist in ("coscia", "ginocchio", "spalla", "lombare", "piede"):
            if dist in _norm(text):
                lat = _laterality_from_grezzo(g, dist)
                if lat:
                    text = re.sub(
                        rf"(?i)(\b{dist}\b)\s*\(\s*lato\s*\?\s*\)",
                        rf"\1 {lat}",
                        text,
                        count=1,
                    )
                    text = re.sub(
                        rf"(?i)(\b{dist}\b)\s*\(\s*lato\s*\?\s*\)",
                        rf"\1 {lat}",
                        text,
                    )
                    changed = True
                    break

    # HPI risveglio/mattina per distretto novità (es. coscia)
    nuovi = list(buckets.get("nuovi_emersi") or [])
    nov_dist = ""
    for n in nuovi:
        n_low = _norm(n)
        if "coscia" in n_low:
            nov_dist = "coscia"
            break
    if not nov_dist and "coscia" in _norm(text):
        nov_dist = "coscia"
    if nov_dist and _RX_RISVEGLIO_GREZZO.search(g):
        if _RX_RISVEGLIO_GREZZO.search(g) and not _RX_RISVEGLIO_GREZZO.search(text):
            lat = _laterality_from_grezzo(g, nov_dist)
            site = f"{nov_dist} {lat}".strip() if lat else nov_dist
            hint = f"soprattutto al risveglio"
            if _sentence_missing_in_prosa(text, hint):
                if text.endswith("."):
                    text = f"{text[:-1]}, {hint}."
                else:
                    text = f"{text}. {hint.capitalize()}."
                changed = True

    # Coda: filoni invariati attestati (max 1 frase)
    invariati = list(buckets.get("invariati") or [])
    tail_bits: List[str] = []
    for inv in invariati[:2]:
        inv_s = str(inv or "").strip().rstrip(".")
        if not inv_s:
            continue
        low_inv = _norm(inv_s)
        if "ginocchio" in low_inv and "ginocchio" not in _norm(text):
            if "operat" in low_inv or "operat" in _norm(g):
                tail_bits.append("Il ginocchio operato resta stabile come riferito.")
            elif _norm(inv_s[:40]) in _norm(g):
                tail_bits.append(f"Riferisce {inv_s[0].lower()}{inv_s[1:]}." if not inv_s.lower().startswith("rifer") else f"{inv_s[0].upper()}{inv_s[1:]}.")
        elif _norm(inv_s[:35]) in _norm(g) and _norm(inv_s[:25]) not in _norm(text):
            if inv_s.lower().startswith("rifer"):
                tail_bits.append(f"{inv_s[0].upper()}{inv_s[1:]}.")
            else:
                tail_bits.append(f"Riferisce {inv_s[0].lower()}{inv_s[1:]}.")
        if tail_bits:
            break
    if tail_bits and _sentence_missing_in_prosa(text, tail_bits[0][:40]):
        text = f"{text.rstrip('.')}. {tail_bits[0]}"
        changed = True

    return text.strip(), changed


def apply_nuova_valutazione_s_enrichment(
    prosa: str,
    *,
    soap: Optional[Dict[str, Any]] = None,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
    grezzo: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """Applica arricchimento S e ritorna (prosa, report)."""
    report: Dict[str, Any] = {"applied": False}
    ctx = evo_context if isinstance(evo_context, dict) else {}
    if not ctx and isinstance(soap, dict):
        ctx = extract_evo_context_from_soap(soap)
    profilo = profilo_percorso or str(ctx.get("profilo_percorso") or "")
    fixed, changed = enrich_nuova_valutazione_s_context(
        prosa,
        profilo_percorso=profilo,
        evo_buckets=ctx,
        grezzo=grezzo,
    )
    if changed:
        report["applied"] = True
        report["action"] = "nuova_valutazione_s_enrich"
    return fixed, report
