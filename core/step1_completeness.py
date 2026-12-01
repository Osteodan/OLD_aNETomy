# -*- coding: utf-8 -*-
"""
Step 1 — completezza veloce (modello aNETomy legacy + safety net offline).

1. **Modalità `full` (default):** una sola chiamata LLM produce `narrativa_clinica_estratta`
   strutturata + `facts` (come aNETomy originale).
2. **Merge offline (ms):** pattern safety-net su grezzo → fatti mancanti aggiunti a
   `facts` e blocchi parziali, poi narrativa ripristinata se necessario.

Nessuna seconda chiamata LLM per la copertura standard.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Dict, List, Optional, Set, Tuple

from core.clinical_pipeline_contracts import ClinicalFact, canonical_temporal_status
from core.clinical_extract_step1 import normalize_step1_fact_meta
from core.clinical_pipeline_step1 import merge_safety_net_facts
from core.step1_gate import _anchor_in_narrativa, salient_tokens


def _norm_key(text: str) -> str:
    from core.clinical_extract_step1 import _norm_fact_key

    return _norm_fact_key(text or "")


_CATEGORY_TO_STEP1 = {
    "sintomo": ("sintomo", "S"),
    "anamnesi_remota": ("anamnesi_remota", "S"),
    "trauma": ("anamnesi_remota", "S"),
    "intervento": ("anamnesi_remota", "S"),
    "farmaco": ("farmaco", "S"),
    "fattore_rischio": ("comorbidita", "S"),
    "esame": ("esame_o_referto", "O"),
    "funzione": ("reperto_obiettivo", "O"),
    "disfunzione_somatica": ("reperto_obiettivo", "O"),
    "piano": ("piano_esplicito", "P"),
    "altro": ("altro", ""),
}


def _blocco_key_for_tipo(tipo: str, sez: str, testo: str = "") -> Optional[str]:
    t = (tipo or "").strip().lower()
    s = (sez or "").strip().upper()
    tx = (testo or "").strip()
    if s == "O" or t in ("esame_o_referto", "reperto_obiettivo"):
        if re.search(r"(?i)\b(?:altezza|peso|bmi)\b", tx):
            return "valutazione_funzionale_blocco"
        return "palpatoria_blocco" if t == "reperto_obiettivo" else "palpatoria_blocco"
    if s == "P" or t == "piano_esplicito":
        return "plan_blocco"
    if s == "A":
        return "assessment_blocco"
    if t == "sintomo" or t == "storia_recente":
        return "sintomi_riferiti_blocco"
    return "anamnesi_blocco"


def _clinical_fact_to_step1_dict(f: ClinicalFact, *, seq: int) -> Dict[str, Any]:
    cat = (f.category or "altro").strip().lower()
    tipo, sez = _CATEGORY_TO_STEP1.get(cat, ("altro", "S"))
    temp = canonical_temporal_status(f.temporal_status)
    label = (f.label or "").strip()
    if cat == "sintomo":
        tipo, sez = "sintomo", "S"
    elif cat == "esame":
        tipo, sez = "esame_o_referto", "O"
    elif cat == "piano":
        tipo, sez = "piano_esplicito", "P"
    elif cat in ("trauma", "intervento", "anamnesi_remota"):
        tipo, sez = "anamnesi_remota", "S"
        if temp == "attuale":
            temp = "pregresso"
    elif temp == "attuale" and cat in ("funzione", "disfunzione_somatica"):
        tipo, sez = "sintomo", "S"
    quote = ""
    if f.evidence:
        quote = (f.evidence[0].quote or "")[:260]
    return {
        "fact_id": f.fact_id or f"safety_{seq:04d}",
        "testo": (f.label or "").strip(),
        "tipo": tipo,
        "fonte": "safety_net_grezzo",
        "temporalita": temp,
        "sezione_soap_probabile": sez,
        "evidenza_testuale": quote[:200] if quote else (f.label or "")[:200],
        "confidenza": "alta",
        "distretto": (f.anatomical_site or "").strip(),
        "lateralita": (f.laterality or "").strip(),
        "clinicamente_rilevante": True,
    }


def _corpus_from_parsed(parsed: Dict[str, Any]) -> str:
    parts: List[str] = []
    narr = parsed.get("narrativa_clinica_estratta")
    if isinstance(narr, str) and narr.strip():
        parts.append(narr)
    for key in (
        "anamnesi_blocco",
        "sintomi_riferiti_blocco",
        "sintomi_blocco",
        "palpatoria_blocco",
        "valutazione_funzionale_blocco",
        "assessment_blocco",
        "plan_blocco",
    ):
        v = parsed.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    facts = parsed.get("facts")
    if isinstance(facts, list):
        for it in facts:
            if isinstance(it, dict):
                parts.append(str(it.get("testo") or it.get("label") or ""))
    return "\n".join(parts)


def _fact_covered_in_output(f: ClinicalFact, corpus_norm: str, narr_words: List[str]) -> bool:
    """Copertura basata sul label (non sull'evidence grezzo ampia del safety-net)."""
    label_key = _norm_key(f.label or "")
    if label_key and label_key in _norm_key(corpus_norm):
        return True
    label_anchors = salient_tokens(f.label or "")
    if label_anchors and _anchor_in_narrativa(label_anchors, corpus_norm, narr_words):
        return True
    return False


def _append_bullet(blob: str, line: str) -> str:
    line = (line or "").strip()
    if not line:
        return blob or ""
    if not line.startswith("- "):
        line = f"- {line}"
    base = (blob or "").strip()
    if not base:
        return line
    if _norm_key(line.lstrip("- ").strip()) in _norm_key(base):
        return base
    return f"{base}\n{line}"


def _rebuild_narrativa_from_parsed(parsed: Dict[str, Any]) -> str:
    from core.clinical_extract_step1 import synthesize_narrativa_from_parsed_step1
    from core.colloquio_archivio_testi import prepara_trascrizione_da_step1

    syn = synthesize_narrativa_from_parsed_step1(parsed)
    if syn.strip():
        prep = prepara_trascrizione_da_step1(syn, parsed)
        return (prep or syn).strip()
    return ""


def enrich_step1_from_grezzo(
    grezzo: str,
    parsed: Optional[Dict[str, Any]],
    *,
    narrative_mode: str = "full",  # legacy param, ignorato
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    Arricchisce l'output Step 1 con fatti offline mancanti.

    Ritorna (parsed_enriched, stats).
    """
    stats: Dict[str, Any] = {
        "offline_candidates": 0,
        "merged_facts": 0,
        "narrativa_rebuilt": False,
    }
    if not isinstance(parsed, dict):
        return parsed, stats

    del narrative_mode
    out = deepcopy(parsed)
    grezzo = (grezzo or "").strip()
    if not grezzo:
        return out, stats

    try:
        from core.config import Config as _Cfg

        if not getattr(_Cfg, "STEP1_OFFLINE_ENRICH_ENABLED", True):
            return out, stats
    except Exception:
        pass

    offline = merge_safety_net_facts([], grezzo)
    stats["offline_candidates"] = len(offline)

    corpus = _corpus_from_parsed(out)
    from core.step1_gate import _strip_accents

    corpus_norm = _strip_accents(corpus).lower()
    narr_words = re.findall(r"[a-z0-9]+", corpus_norm)
    narr_words = [w for w in narr_words if len(w) >= 4]

    existing_keys: Set[str] = set()
    facts_out: List[Dict[str, Any]] = []
    raw_facts = out.get("facts")
    if isinstance(raw_facts, list):
        for it in raw_facts:
            if isinstance(it, dict):
                facts_out.append(dict(it))
                k = _norm_key(str(it.get("testo") or it.get("label") or ""))
                if k:
                    existing_keys.add(k)

    merged = 0
    seq = len(facts_out) + 1
    for cf in offline:
        if _fact_covered_in_output(cf, corpus_norm, narr_words):
            continue
        fd = _clinical_fact_to_step1_dict(cf, seq=seq)
        key = _norm_key(fd.get("testo") or "")
        if not key or key in existing_keys:
            continue
        existing_keys.add(key)
        facts_out.append(fd)
        merged += 1
        seq += 1
        tipo_n, sez_n, temp_n = normalize_step1_fact_meta(
            str(fd.get("testo") or ""),
            str(fd.get("tipo") or ""),
            str(fd.get("sezione_soap_probabile") or ""),
            str(fd.get("temporalita") or "incerto"),
        )
        fd["tipo"] = tipo_n
        fd["sezione_soap_probabile"] = sez_n
        fd["temporalita"] = temp_n
        bkey = _blocco_key_for_tipo(tipo_n, sez_n, str(fd.get("testo") or ""))
        if bkey:
            out[bkey] = _append_bullet(str(out.get(bkey) or ""), str(fd.get("testo") or ""))

    if merged:
        out["facts"] = facts_out
        stats["merged_facts"] = merged

    narr = str(out.get("narrativa_clinica_estratta") or "").strip()
    needs_narr = (
        not narr
        or merged > 0
        or bool(out.get("_narrativa_step1_sintetizzata"))
    )
    if needs_narr:
        try:
            from core.step1_gate import _is_placeholder_only

            if not narr or _is_placeholder_only(narr):
                rebuilt = _rebuild_narrativa_from_parsed(out)
                if rebuilt:
                    out["narrativa_clinica_estratta"] = rebuilt
                    stats["narrativa_rebuilt"] = True
        except Exception:
            rebuilt = _rebuild_narrativa_from_parsed(out)
            if rebuilt:
                out["narrativa_clinica_estratta"] = rebuilt
                stats["narrativa_rebuilt"] = True

    if merged > 0 and narr and not stats.get("narrativa_rebuilt"):
        rebuilt = _rebuild_narrativa_from_parsed(out)
        if rebuilt and len(rebuilt) > len(narr) + 80:
            out["narrativa_clinica_estratta"] = rebuilt
            stats["narrativa_rebuilt"] = True

    try:
        from core.step1_narrativa_repair import repair_step1_parsed

        out, repair_stats = repair_step1_parsed(out)
        if repair_stats:
            stats.update({f"repair_{k}": v for k, v in repair_stats.items()})
    except Exception:
        pass

    try:
        from core.step1_no_verbatim import sanitizza_step1_parsed

        out = sanitizza_step1_parsed(out) or out
    except Exception:
        pass

    try:
        from core.step1_soggettivo_split import split_anamnesi_sintomi_bullets
        from core.step1_soggettivo_split import is_step1_section_placeholder

        anam_blob = str(out.get("anamnesi_blocco") or "")
        if not anam_blob and isinstance(out.get("narrativa_clinica_estratta"), str):
            m = re.search(
                r"(?is)anamnesi\s*:\s*(.*?)(?=^\s*sintomi\s+riferiti\s*:|\Z)",
                out["narrativa_clinica_estratta"],
            )
            if m:
                anam_blob = m.group(1).strip()
        sint_blob = str(out.get("sintomi_riferiti_blocco") or "")
        if not sint_blob and isinstance(out.get("narrativa_clinica_estratta"), str):
            m2 = re.search(r"(?is)sintomi\s+riferiti\s*:\s*(.*)$", out["narrativa_clinica_estratta"])
            if m2:
                sint_blob = m2.group(1).strip()
        if anam_blob and is_step1_section_placeholder(sint_blob):
            storia, sint = split_anamnesi_sintomi_bullets(anam_blob)
            if sint:
                out["anamnesi_blocco"] = storia
                out["sintomi_riferiti_blocco"] = sint
                stats["soggettivo_split"] = True
    except Exception:
        pass

    return out, stats
