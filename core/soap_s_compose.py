# -*- coding: utf-8 -*-
"""
Helper inventario/hash per EC + scrub APR/fattori post-B.

``descrizione_sintomi`` non si scrive più qui: canone = Pipeline B
(``core.soap_pipeline_b``). Restano merge domini EC e ``finalizza_s_ec_safe``
(solo scrub APR/fattori / fidelity gate quando B già owns S).
"""

from __future__ import annotations

import copy
import hashlib
from typing import Any, Dict, Optional


S_COMPOSE_SCHEMA_VERSION = "s_compose.v3"


def compute_grezzo_hash(grezzo: str) -> str:
    g = str(grezzo or "").strip()
    if not g:
        return ""
    return hashlib.sha256(g.encode("utf-8")).hexdigest()[:16]


def merge_ec_domains_into_normalized(
    normalized: Dict[str, Any],
    llm_normalized: Dict[str, Any],
    *,
    grezzo: str = "",
) -> Dict[str, Any]:
    """
    Merge EC extract → inventario: solo domini/label mancanti, mai sostituire
    terminologia ricca con voce_paziente sottile dell'LLM.
    """
    out = copy.deepcopy(normalized) if isinstance(normalized, dict) else {}
    llm = llm_normalized if isinstance(llm_normalized, dict) else {}
    if grezzo := str(
        grezzo
        or (normalized or {}).get("_testo_colloquio_grezzo")
        or (llm or {}).get("_testo_colloquio_grezzo")
        or ""
    ).strip():
        try:
            from core.soap_evidence_gate import scrub_llm_normalized_symptoms

            llm = scrub_llm_normalized_symptoms(llm, grezzo)
        except Exception:
            pass
    existing = {
        str(s.get("dominio") or "").strip().lower()
        for s in (out.get("sintomi_attuali") or [])
        if isinstance(s, dict) and str(s.get("dominio") or "").strip()
    }
    merged = list(out.get("sintomi_attuali") or [])
    for sym in llm.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        dom = str(sym.get("dominio") or "").strip()
        if not dom:
            continue
        key = dom.lower()
        if key in existing:
            continue
        merged.append(copy.deepcopy(sym))
        existing.add(key)
    out["sintomi_attuali"] = merged
    if not out.get("percorso_cure") and llm.get("percorso_cure"):
        out["percorso_cure"] = list(llm.get("percorso_cure") or [])
    if not out.get("_motivo_lead") and llm.get("_motivo_lead"):
        out["_motivo_lead"] = llm.get("_motivo_lead")
    return out


def refine_normalized_for_compose(
    normalized: Dict[str, Any],
    grezzo: str,
) -> Dict[str, Any]:
    """Refine deterministico da grezzo (inventario + lateralità + polish)."""
    if not isinstance(normalized, dict):
        normalized = {}
    try:
        from core.soap_pipeline_ec.step1_refine import refine_step1_normalized_from_grezzo

        return refine_step1_normalized_from_grezzo(normalized, grezzo)
    except Exception:
        out = copy.deepcopy(normalized)
        out["_testo_colloquio_grezzo"] = grezzo
        return out


def _pipeline_b_owns_s(soap: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(soap, dict):
        return False
    if soap.get("_soap_pipeline_b") or soap.get("_s_prose_locked"):
        return True
    try:
        from core.soap_pipeline_b.guards import soap_pipeline_b_enabled

        if soap_pipeline_b_enabled():
            return True
    except Exception:
        pass
    try:
        from core.config import Config

        if bool(getattr(Config, "SOAP_S_FROM_PIPELINE_B", True)):
            return True
    except Exception:
        pass
    return False


def finalizza_s_ec_safe(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    previous_soap: Optional[Dict[str, Any]] = None,
    previous_baseline: Optional[Dict[str, Any]] = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    db: Any = None,
    analisi_model: Any = None,
) -> Dict[str, Any]:
    """
    Passi S ammessi con lock EC/B: scrub APR/fattori + fidelity gate.
    Non riscrive ``descrizione_sintomi`` quando Pipeline B owns S.
    """
    out = soap if isinstance(soap, dict) else {}
    # previous_* / paziente / db reserved for call-site compatibility
    _ = (previous_soap, previous_baseline, paziente_id, colloquio_id, db, analisi_model)

    tr = grezzo or str(out.get("_trascrizione_riferimento") or "")
    try:
        from core.soap_extract_quality import (
            scrub_fattori_modulanti_su_soap,
            scrub_storia_clinica_apr_su_soap,
        )

        scrub_storia_clinica_apr_su_soap(
            out, transcript=tr, step1_parsed=step1_parsed
        )
        scrub_fattori_modulanti_su_soap(out)
    except Exception:
        pass

    # Se B owns S, non toccare descrizione_sintomi oltre scrub già fatto
    # (fidelity gate può ancora ripulire allucinazioni residue in S).
    tr_gate = grezzo or str(out.get("_trascrizione_riferimento") or "")
    if tr_gate:
        try:
            from core.step1_longitudinale import is_seduta_evolutiva
            from core.soap_evidence_gate import (
                soap_evolutiva_fidelity_gate,
                soap_prima_visita_fidelity_gate,
            )

            is_evo = (
                is_seduta_evolutiva(step1_parsed)
                or out.get("_s_compose_mode") == "evolutiva"
            )
            if is_evo:
                soap_evolutiva_fidelity_gate(
                    out, tr_gate, step1_parsed=step1_parsed
                )
            else:
                soap_prima_visita_fidelity_gate(
                    out, tr_gate, step1_parsed=step1_parsed
                )
        except Exception:
            pass

    if _pipeline_b_owns_s(out):
        # Assicura che non restino flag di compose template come "autore" S
        out.pop("_s_da_compose_stabile", None)
        # Anche con B lock: lateralità evidence-gated (anti-shrink vs Step1/grezzo)
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                depura_lateralita_in_prosa_s,
                finalizza_lateralita_incerta_soap,
            )

            sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else {}
            if isinstance(sub, dict):
                ds = str(sub.get("descrizione_sintomi") or "").strip()
                if ds and ("(lato?)" in ds.lower() or "lato?" in ds.lower()):
                    fixed = depura_lateralita_in_prosa_s(
                        ds, step1_parsed if isinstance(step1_parsed, dict) else None, transcript=tr
                    )
                    if fixed and fixed.strip():
                        sub["descrizione_sintomi"] = fixed
                        out["subjective"] = sub
            out = finalizza_lateralita_incerta_soap(
                out,
                transcript=tr,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
        except Exception:
            pass
    return out
