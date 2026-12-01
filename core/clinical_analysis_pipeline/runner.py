# -*- coding: utf-8 -*-
"""Runner analisi colloquio — precomp SOAP da Step 1 e risoluzione modalità."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Tuple

from core.clinical_analysis_pipeline.types import PipelineMode

logger = logging.getLogger(__name__)


def build_soap_precomp_from_step1(
    gemini_svc: Any,
    *,
    testo_per_soap: str,
    paziente_id: str,
    step1_applied: bool,
    step1_parsed: Optional[dict] = None,
    modalita_classificazione: str = "standard",
    compila_mode: str = "default",
    colloquio_id_escluso: Any = None,
) -> Tuple[Optional[dict], bool, Dict[str, Any]]:
    """
    Returns (soap_precomp, use_step1_soap, objective_snapshot).
    """
    from core.config import Config as _Cfg

    objective_snapshot: Dict[str, Any] = {}
    soap_from_s1 = bool(getattr(_Cfg, "SOAP_BODY_FROM_STEP1_ENABLED", False))
    use_step1 = bool(step1_applied and soap_from_s1)
    soap_precomp = None
    if not step1_applied:
        return None, False, objective_snapshot

    db = getattr(getattr(gemini_svc, "colloquio_model", None), "db", None)
    analisi_model = getattr(gemini_svc, "analisi_model", None)
    parsed = step1_parsed if isinstance(step1_parsed, dict) else None

    if (
        (compila_mode or "").strip().lower() == "evolutiva"
        and db
        and paziente_id
        and colloquio_id_escluso is not None
        and parsed
    ):
        if parsed:
            try:
                from core.step1_evolutivo import load_previous_soap_full
                from core.step1_soap_bozza_evolutiva import (
                    _prepare_step1_work,
                    compila_soap_evolutiva_unificata,
                    step1_ha_contenuto_subjective_evolutiva,
                )

                prev = load_previous_soap_full(
                    db,
                    str(paziente_id),
                    colloquio_id_escluso,
                    analisi_model=analisi_model,
                )
                if prev:
                    work, baseline_prev = _prepare_step1_work(
                        parsed,
                        db=db,
                        paziente_id=paziente_id,
                        colloquio_id_escluso=colloquio_id_escluso,
                        analisi_model=analisi_model,
                    )
                    if step1_ha_contenuto_subjective_evolutiva(work):
                        soap_precomp = compila_soap_evolutiva_unificata(
                            prev,
                            work,
                            baseline_prev=baseline_prev,
                            db=db,
                            paziente_id=paziente_id,
                            colloquio_id_escluso=colloquio_id_escluso,
                        )
            except Exception:
                logger.warning(
                    "Bozza SOAP evolutiva unificata non applicata (colloquio %s)",
                    colloquio_id_escluso,
                    exc_info=True,
                )
                soap_precomp = None

    if soap_precomp is None and isinstance(parsed, dict) and parsed.get("_soap_unified_extract"):
        ext_raw = parsed.get("_estrazione_clinica_soap")
        if isinstance(ext_raw, dict):
            try:
                from core.soap_unified_extract import project_unified_extract_to_analisi_soap

                mode = "evolutiva" if (compila_mode or "").strip().lower() == "evolutiva" else "default"
                soap_precomp = project_unified_extract_to_analisi_soap(
                    {"estrazione_clinica_soap": ext_raw},
                    compose_mode=mode,
                )
            except Exception:
                logger.warning("Proiezione SOAP unificata fallita", exc_info=True)
                soap_precomp = None

    if soap_precomp is None:
        from core.soap_compila_da_step1 import compila_soap_da_narrativa_step1

        soap_precomp = compila_soap_da_narrativa_step1(
            testo_per_soap,
            db=db,
            paziente_id=paziente_id or None,
            step1_parsed=parsed,
            compila_mode=compila_mode,
            colloquio_id_escluso=colloquio_id_escluso,
        )
    sub = (soap_precomp or {}).get("subjective") or {}
    if not (
        str(sub.get("storia_clinica") or "").strip()
        or str(sub.get("descrizione_sintomi") or "").strip()
    ):
        return None, False, objective_snapshot

    return soap_precomp, use_step1, objective_snapshot


def resolve_analysis_mode(
    *,
    modalita: str,
    paziente_id: str,
    colloquio_id: Optional[int],
    analisi_model: Any,
) -> PipelineMode:
    m = (modalita or "auto").strip().lower()
    if m in ("evolutiva", "follow_up", "follow-up"):
        return PipelineMode.FOLLOW_UP
    if m in ("intelligente", "first_visit", "first"):
        return PipelineMode.FIRST_VISIT
    has_prior = False
    if analisi_model and paziente_id:
        try:
            if colloquio_id and hasattr(analisi_model, "get_ultima_analisi_precedente"):
                has_prior = bool(
                    analisi_model.get_ultima_analisi_precedente(paziente_id, colloquio_id)
                )
            else:
                rows = analisi_model.get_analisi_paziente(paziente_id)
                has_prior = len(rows or []) > 0
        except Exception:
            pass
    return PipelineMode.FOLLOW_UP if has_prior else PipelineMode.FIRST_VISIT
