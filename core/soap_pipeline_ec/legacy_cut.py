# -*- coding: utf-8 -*-
"""
Hard cut legacy post-EC: unica autorità su S/O/A/P quando `_soap_lock_ec`.

I merge/sovrascritture legacy (Step1 monolith, split, bonifica, assessment rewrite)
non devono toccare le sezioni già compilate da EC.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from core.soap_pipeline_ec.guards import soap_has_ec_or_b_lock

_EC_SECTION_KEYS = ("subjective", "objective", "assessment", "plan")
_EC_META_KEYS = (
    "_soap_pipeline_ec",
    "_soap_lock_ec",
    "_soap_lock_operatore_sintomi",
    "_step1_normalized",
    "_soap_pipeline_ec_step",
    "_soap_pipeline_ec_report",
    "_assessment_ec_sanitized",
    "_s_compose_hash",
    "_s_schema_version",
    "_grezzo_hash",
    "_s_compose_mode",
    "_s_da_compose_stabile",
)


def skip_legacy_postprocess_for_ec(soap: Optional[Any]) -> bool:
    """True → saltare rewriter/merge legacy sul body SOAP."""
    return soap_has_ec_or_b_lock(soap)


def restore_ec_sections_from_authority(
    soap: Dict[str, Any],
    authority: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Ripristina S/O/A/P (e meta EC) dalla SOAP authority (compile EC)
    dopo un passaggio Gemini/codifica che ha rischiato di sovrascriverle.
    """
    if not skip_legacy_postprocess_for_ec(authority):
        return soap if isinstance(soap, dict) else {}
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    auth = authority if isinstance(authority, dict) else {}
    for key in _EC_SECTION_KEYS:
        if isinstance(auth.get(key), dict):
            out[key] = copy.deepcopy(auth[key])
    for meta in _EC_META_KEYS:
        if meta in auth:
            out[meta] = auth[meta]
    return out


def merge_objective_ds_only(
    target: Dict[str, Any],
    incoming: Dict[str, Any],
) -> None:
    """Merge non distruttivo: solo DS/trigger/note esame aggiuntive da incoming."""
    if not isinstance(target, dict) or not isinstance(incoming, dict):
        return
    tobj = target.get("objective")
    iobj = incoming.get("objective")
    if not isinstance(tobj, dict) or not isinstance(iobj, dict):
        return
    ids = iobj.get("disfunzioni_somatiche")
    if isinstance(ids, list) and ids:
        existing = tobj.get("disfunzioni_somatiche") or []
        if not isinstance(existing, list):
            existing = []
        if len(ids) > len(existing):
            tobj["disfunzioni_somatiche"] = copy.deepcopy(ids)
    oxe_in = iobj.get("osservazioni_esame")
    oxe_cur = tobj.get("osservazioni_esame")
    if oxe_in and not oxe_cur:
        tobj["osservazioni_esame"] = copy.deepcopy(oxe_in)


def merge_codici_metadata_only(
    soap: Dict[str, Any],
    risultato: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Incorpora codici/classificazione dal JSON codifica senza riscrivere Assessment EC.
    """
    out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    res = risultato if isinstance(risultato, dict) else {}
    for key in (
        "classificazione_icd",
        "codici_icd",
        "classificazione_osics",
        "codici",
    ):
        if key in res and res.get(key):
            out[key] = res[key]
    return out
