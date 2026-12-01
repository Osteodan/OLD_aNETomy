# -*- coding: utf-8 -*-
"""Snapshot e ripristino sezione O; configurazione generazione stabile post-Step 1."""

from __future__ import annotations

import copy
from typing import Any, Dict, Optional, Tuple


def snapshot_objective(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Copia profonda dei campi O strutturati da non sovrascrivere con fasi AI successive."""
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    if not obj:
        obj = soap.get("obiettivo") if isinstance(soap.get("obiettivo"), dict) else {}
    keys = (
        "disfunzioni_somatiche",
        "trigger_points",
        "limitazioni_funzionali",
        "osservazioni_esame",
    )
    snap: Dict[str, Any] = {}
    for k in keys:
        if k in obj:
            snap[k] = copy.deepcopy(obj[k])
    return snap


def restore_objective_after_ai(
    soap: Dict[str, Any], snapshot: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    """Ripristina O strutturato dopo merge narrativo / assessment AI."""
    if not isinstance(soap, dict) or not snapshot:
        return soap
    out = dict(soap)
    obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
    if not obj:
        obj = out.get("obiettivo") if isinstance(out.get("obiettivo"), dict) else {}
    obj = dict(obj or {})
    for k, v in snapshot.items():
        if v is not None:
            obj[k] = copy.deepcopy(v)
    out["objective"] = obj
    if "obiettivo" in out:
        out["obiettivo"] = obj
    return out


def omit_soap_history_for_reanalysis(db, colloquio_id: Optional[int]) -> bool:
    """Su rianalisi stesso colloquio: non iniettare SOAP delle run precedenti nel prompt."""
    from core.config import Config

    if not getattr(Config, "SOAP_REANALISI_NO_HISTORY", True):
        return False
    if not colloquio_id or db is None:
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM analisi WHERE colloquio_id = ?",
                (int(colloquio_id),),
            )
            row = cur.fetchone()
            n = int(row[0] if row else 0)
        return n > 0
    except Exception:
        return False


def stable_single_path_blocks_full_fallback(step1_applied: bool) -> bool:
    """Se Step 1 ok: vietato fallback silenzioso a generazione SOAP completa."""
    from core.config import Config
    from core.step1_runtime_policy import legacy_direct_runtime_enabled

    if legacy_direct_runtime_enabled():
        return False
    # Browser path: grezzo→Gemini full è il percorso voluto (non bloccare).
    try:
        from core.soap_browser_path import soap_browser_path_enabled

        if soap_browser_path_enabled():
            return False
    except Exception:
        pass

    if step1_applied and getattr(Config, "SOAP_STABLE_NO_FULL_FALLBACK", True):
        return True
    if not step1_applied and getattr(Config, "SOAP_BODY_FROM_STEP1_ENABLED", True):
        return True
    return False


def step1_failure_aborts_soap_pipeline(step1_applied: bool) -> bool:
    """Step 1 gate fail con percorso Step1 attivo → STOP pipeline."""
    from core.config import Config
    from core.step1_runtime_policy import legacy_direct_runtime_enabled

    if legacy_direct_runtime_enabled():
        return False
    try:
        from core.soap_browser_path import soap_browser_path_enabled

        if soap_browser_path_enabled():
            # Step1 inventory opzionale: fallimento non blocca grezzo→SOAP.
            return False
    except Exception:
        pass

    if step1_applied:
        return False
    return bool(getattr(Config, "SOAP_BODY_FROM_STEP1_ENABLED", True))


def stable_generation_config(base: Optional[Dict[str, Any]] = None, *, light: bool = True) -> Dict[str, Any]:
    """Temperatura bassa per Step 1 e fasi SOAP segmentate."""
    cfg = dict(base or {})
    cfg["temperature"] = 0.05 if light else 0.08
    cfg.setdefault("top_p", 0.8)
    cfg.setdefault("top_k", 20)
    if light:
        cfg["max_output_tokens"] = min(int(cfg.get("max_output_tokens") or 12288), 12288)
    return cfg


def soap_pipeline_generation_config(*, light: bool = True, max_output_tokens: int = 16384) -> Dict[str, Any]:
    """Config unificata per tutta la pipeline SOAP (Step 1 + phased)."""
    return stable_generation_config(
        {"max_output_tokens": max_output_tokens},
        light=light,
    )


def apply_stable_generation_config(generation_config: dict, *, light: bool = False) -> dict:
    """Temperature più basse su Step 2 quando stabilità attiva."""
    from core.config import Config

    if not getattr(Config, "SOAP_STABLE_LOW_TEMPERATURE", True):
        return generation_config
    out = dict(generation_config)
    out["temperature"] = 0.05 if light else 0.08
    out["top_p"] = 0.75
    out["top_k"] = 16
    return out
