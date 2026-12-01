# -*- coding: utf-8 -*-
"""Preparazione seduta: anonimizzazione, Step 1, red flag."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional, Tuple

from core.clinical_analysis_pipeline.context import resolve_step1_for_pipeline

logger = logging.getLogger(__name__)


@dataclass
class PreparedColloquioSession:
    testo_anonimizzato: str
    testo_proc: str
    testo_per_soap: str
    step1_parsed: Optional[dict]
    step1_applied: bool
    skip_step1: bool
    step1_source: str
    red_flags: list
    anonymization_substitutions: int = 0


def parse_data_colloquio(data_str: Any) -> Optional[datetime]:
    if not data_str:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(str(data_str), fmt)
        except ValueError:
            continue
    return None


def prepare_anonymized_text(
    gemini_svc: Any,
    *,
    testo_colloquio: str,
    paziente_id: str,
    colloquio_id: Optional[int],
) -> Tuple[str, int]:
    data_ref = None
    if gemini_svc.colloquio_model and colloquio_id:
        try:
            coll = gemini_svc.colloquio_model.get_colloquio_by_id(colloquio_id)
            data_ref = parse_data_colloquio(coll.get("data_colloquio") if coll else None)
        except Exception as e:
            logger.warning("Data colloquio per anonimizzazione: %s", e)
    testo_anon, subs = gemini_svc.anonymizer.anonymize_text(
        testo_colloquio, paziente_id, data_riferimento=data_ref
    )
    return testo_anon or "", len(subs) if subs else 0


def truncate_for_ai(testo_anonimizzato: str) -> str:
    limite = 120_000
    try:
        from core.config import Config as _CfgLim

        limite = int(getattr(_CfgLim, "CLINICAL_TEXT_AI_CHAR_LIMIT", 120_000) or 120_000)
    except Exception:
        pass
    from core.clinical_text_truncation import trunca_testo_preservando_note_operatore

    return trunca_testo_preservando_note_operatore(testo_anonimizzato, limite)


def resolve_or_run_step1(
    gemini_svc: Any,
    *,
    testo_proc: str,
    paziente_id: str,
    colloquio_id: Optional[int],
    api_key: str,
    modello_compatibile: str,
    contesto_label: str = "analisi",
    ui_caption=None,
) -> Tuple[str, Optional[dict], bool, bool, str]:
    """
    Returns (testo_per_soap, step1_parsed, step1_applied, skip_step1, source).
    """
    from core.legacy_direct_soap import text_for_gemini_direct
    from core.step1_runtime_policy import legacy_direct_skips_step1

    if legacy_direct_skips_step1(testo_proc=testo_proc):
        if ui_caption:
            ui_caption("Analisi diretta (trascrizione → SOAP)…")
        return (
            text_for_gemini_direct(testo_proc),
            None,
            False,
            True,
            "legacy_direct",
        )

    db = getattr(getattr(gemini_svc, "colloquio_model", None), "db", None)
    analisi_model = getattr(gemini_svc, "analisi_model", None)

    # Browser path: grezzo→SOAP è il costo principale. Non bruciare 30–40s di
    # Step1 LLM/deterministico prima (inventario opzionale / deferibile).
    try:
        from core.soap_browser_path import (
            browser_skip_step1_before_soap,
            soap_browser_path_enabled,
        )

        _browser = soap_browser_path_enabled()
        _skip_s1_browser = browser_skip_step1_before_soap()
    except Exception:
        _browser = False
        _skip_s1_browser = False
    if _skip_s1_browser:
        if ui_caption:
            ui_caption("Path browser: grezzo → SOAP…")
        logger.info(
            "SOAP browser_grezzo: skip Step1-before-SOAP (source=browser_defer_step1, "
            "colloquio=%s)",
            colloquio_id,
        )
        return (
            (testo_proc or "").strip(),
            None,
            False,
            True,
            "browser_defer_step1",
        )

    # Canone EC solo prima visita; evolutiva / analisi precedente → monolith Step1 + LTR-1.
    try:
        from core.soap_pipeline_ec import soap_pipeline_ec_use_for_session

        if (not _browser) and soap_pipeline_ec_use_for_session(
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            analisi_model=analisi_model,
            db=db,
            contesto_label=contesto_label,
        ):
            if ui_caption:
                ui_caption("Pipeline EC: grezzo → Extract (Step1 monolith saltato)…")
            return (
                (testo_proc or "").strip(),
                None,
                False,
                True,
                "ec_grezzo",
            )
    except Exception:
        pass

    testo_per_soap, step1_parsed, skip_step1, source = resolve_step1_for_pipeline(
        colloquio_id=colloquio_id,
        testo_anonimizzato=testo_proc,
        colloquio_model=gemini_svc.colloquio_model,
        analisi_model=analisi_model,
    )
    step1_applied = bool(skip_step1 and (testo_per_soap or "").strip())
    if skip_step1 and testo_per_soap.strip():
        if ui_caption:
            ui_caption(f"Repository pulito: Step 1 saltato ({source}).")
        return testo_per_soap.strip(), step1_parsed, True, True, source

    t0 = time.time()
    testo_per_soap, step1_applied, step1_parsed = gemini_svc._prepara_testo_step1_clinico(
        testo_proc,
        api_key,
        modello_compatibile,
        contesto_label=contesto_label,
        colloquio_id=colloquio_id,
        paziente_id=paziente_id or None,
    )
    s1time = time.time() - t0
    if step1_applied and (testo_per_soap or "").strip():
        try:
            from ui.analysis_status import record_analysis_timing

            record_analysis_timing("step1", s1time)
        except Exception:
            pass
        try:
            from core.colloquio_canonical_repository import persist_clinical_source_after_step1

            if colloquio_id and gemini_svc.colloquio_model:
                persist_clinical_source_after_step1(
                    gemini_svc.colloquio_model,
                    colloquio_id,
                    step1_applied=True,
                    step1_parsed=step1_parsed,
                )
        except Exception as e:
            logger.warning("persist clinical_source: %s", e)
        if ui_caption:
            ui_caption("Step 1 completato — codifica e SOAP…")
        return testo_per_soap.strip(), step1_parsed, True, False, source or "grezzo_step1"

    return testo_proc, step1_parsed, False, False, source or "grezzo_step1"


def prepare_colloquio_session(
    gemini_svc: Any,
    *,
    testo_colloquio: str,
    paziente_id: str,
    colloquio_id: Optional[int],
    api_key: str,
    modello_compatibile: str,
    contesto_label: str = "analisi",
    ui_caption=None,
) -> PreparedColloquioSession:
    testo_anon, n_subs = prepare_anonymized_text(
        gemini_svc,
        testo_colloquio=testo_colloquio,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    if n_subs:
        logger.info(
            "Anonimizzazione: %s sostituzioni (paziente %s)",
            n_subs,
            paziente_id,
        )
    testo_proc = truncate_for_ai(testo_anon)
    testo_per_soap, step1_parsed, step1_applied, skip_step1, source = resolve_or_run_step1(
        gemini_svc,
        testo_proc=testo_proc,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        api_key=api_key,
        modello_compatibile=modello_compatibile,
        contesto_label=contesto_label,
        ui_caption=ui_caption,
    )
    red_flags: list = []
    try:
        red_flags = gemini_svc._compute_red_flags_pipeline(
            testo_anon,
            step1_parsed,
            soap=None,
        )
    except Exception as e:
        logger.warning("Red flag pipeline: %s", e)
    return PreparedColloquioSession(
        testo_anonimizzato=testo_anon,
        testo_proc=testo_proc,
        testo_per_soap=testo_per_soap,
        step1_parsed=step1_parsed,
        step1_applied=step1_applied,
        skip_step1=skip_step1,
        step1_source=source,
        red_flags=red_flags,
        anonymization_substitutions=n_subs,
    )
