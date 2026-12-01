# -*- coding: utf-8 -*-
"""
Pipeline B — prosa S da grezzo (modalità Step4 Smart: un LLM libero).

``descrizione_sintomi`` scritta una sola volta; postwriter legacy bypassati se B ON.
Disattiva: ``ANETOMY_SOAP_PIPELINE_B=0``.
"""

from __future__ import annotations

from core.soap_pipeline_b.guards import soap_pipeline_b_enabled, skip_s_postwriters
from core.soap_pipeline_b.orchestrate import apply_pipeline_b_to_soap, run_pipeline_b_subjective
from core.soap_pipeline_b.polish_referto import polish_soap_after_pipeline_b

__all__ = [
    "soap_pipeline_b_enabled",
    "skip_s_postwriters",
    "run_pipeline_b_subjective",
    "apply_pipeline_b_to_soap",
    "polish_soap_after_pipeline_b",
]
