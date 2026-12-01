# -*- coding: utf-8 -*-
"""SOAP Strangler — fatti clinici → compilatore deterministico → gate fail-closed.

Produzione = legacy (default). Lavoro qualità SOAP = questo pacchetto
(non pezze su ``soap_extract_quality``). Shadow opzionale via
``ANETOMY_SOAP_STRANGLER_SHADOW=1`` o ``ANETOMY_SOAP_FACTS_SHADOW=1``
(hook in ``applica_motori_soap_corpus``).
Cutover facts: ``ANETOMY_SOAP_FACTS_CUTOVER=1`` (default OFF).
Doc: ``docs/SOAP_STRANGLER.md``, ``docs/SOAP_FACTS_PIPELINE.md``.
"""

from __future__ import annotations

from core.soap_strangler.facts_pipeline import (
    facts_cutover_enabled,
    facts_shadow_enabled,
    run_facts_pipeline,
)
from core.soap_strangler.pipeline import run_strangler_pipeline
from core.soap_strangler.schema import (
    SCHEMA_VERSION,
    ClinicalFact,
    FactDest,
    FactSet,
    FactSource,
    SoapDocument,
    ValidationReport,
)
from core.soap_strangler.shadow import (
    cutover_enabled,
    cutover_hard_off,
    maybe_run_shadow_after_motori,
    shadow_enabled,
)

__all__ = [
    "SCHEMA_VERSION",
    "ClinicalFact",
    "FactDest",
    "FactSet",
    "FactSource",
    "SoapDocument",
    "ValidationReport",
    "run_strangler_pipeline",
    "run_facts_pipeline",
    "maybe_run_shadow_after_motori",
    "shadow_enabled",
    "facts_shadow_enabled",
    "facts_cutover_enabled",
    "cutover_enabled",
    "cutover_hard_off",
]
