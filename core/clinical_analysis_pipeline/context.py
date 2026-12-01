# -*- coding: utf-8 -*-
"""Risoluzione contesto pipeline (modalità seduta, skip Step 1)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from core.clinical_analysis_pipeline.types import PipelineMode


@dataclass
class PipelineContext:
    """Input unificato per analisi colloquio (intelligente ed evolutivo)."""

    mode: PipelineMode
    colloquio_id: Optional[int]
    paziente_id: Optional[str]
    modalita_classificazione: str
    include_evolutivo: bool
    skip_step1: bool
    step1_source: str
    testo_per_soap: str
    step1_parsed: Optional[dict]
    seduta_frozen: bool
    has_prior_analisi: bool

    @property
    def is_standard_icd(self) -> bool:
        return (self.modalita_classificazione or "standard").strip().lower() != "sportiva"


def _has_prior_analisi(analisi_model, paziente_id: str, colloquio_id: Optional[int]) -> bool:
    if not analisi_model or not paziente_id:
        return False
    try:
        if colloquio_id and hasattr(analisi_model, "get_ultima_analisi_precedente"):
            prev = analisi_model.get_ultima_analisi_precedente(paziente_id, colloquio_id)
            return bool(prev)
        rows = analisi_model.get_analisi_paziente(paziente_id) if hasattr(
            analisi_model, "get_analisi_paziente"
        ) else []
        return len(rows or []) > 0
    except Exception:
        return False


def resolve_pipeline_context(
    *,
    paziente_id: Optional[str],
    colloquio_id: Optional[int],
    testo_anonimizzato: str,
    colloquio_model: Any = None,
    analisi_model: Any = None,
    modalita_classificazione: str = "standard",
    include_evolutivo: bool = False,
    step1_applied: bool = False,
    skip_step1: bool = False,
    step1_source: str = "grezzo_step1",
    testo_per_soap: str = "",
    step1_parsed: Optional[dict] = None,
) -> PipelineContext:
    """
    Unifica le decisioni oggi sparse in gemini_service (seduta_frozen, mode).
    """
    from core.config import Config as _Cfg

    has_prior = _has_prior_analisi(analisi_model, paziente_id or "", colloquio_id)
    if include_evolutivo or has_prior:
        mode = PipelineMode.FOLLOW_UP
    else:
        mode = PipelineMode.FIRST_VISIT

    seduta_frozen = bool(
        skip_step1
        and getattr(_Cfg, "SEDUTA_BUNDLE_FROZEN_ON_REANALISI", True)
        and not include_evolutivo
    )

    tpo = (testo_per_soap or testo_anonimizzato or "").strip()

    return PipelineContext(
        mode=mode,
        colloquio_id=colloquio_id,
        paziente_id=paziente_id,
        modalita_classificazione=modalita_classificazione or "standard",
        include_evolutivo=include_evolutivo,
        skip_step1=skip_step1,
        step1_source=step1_source,
        testo_per_soap=tpo,
        step1_parsed=step1_parsed,
        seduta_frozen=seduta_frozen,
        has_prior_analisi=has_prior,
    )


def resolve_step1_for_pipeline(
    *,
    colloquio_id: Optional[int],
    testo_anonimizzato: str,
    colloquio_model: Any = None,
    analisi_model: Any = None,
) -> tuple[str, Optional[dict], bool, str]:
    """
    Wrapper su colloquio_canonical_repository.resolve_canonical_for_pipeline.
    Returns (testo_per_soap, step1_parsed, skip_step1, source).
    """
    from core.colloquio_canonical_repository import resolve_canonical_for_pipeline

    coll = None
    if colloquio_id and colloquio_model:
        try:
            coll = colloquio_model.get_colloquio_by_id(colloquio_id)
        except Exception:
            coll = None
    ctx = resolve_canonical_for_pipeline(
        colloquio=coll,
        testo_anonimizzato_grezzo=testo_anonimizzato,
        analisi_model=analisi_model,
        colloquio_id=colloquio_id,
    )
    return (
        ctx.testo_per_soap,
        ctx.step1_parsed,
        ctx.skip_step1,
        ctx.source,
    )
