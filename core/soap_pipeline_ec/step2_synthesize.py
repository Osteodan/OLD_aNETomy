# -*- coding: utf-8 -*-
"""
Step 2 EC — sintesi clinica e compilazione SOAP da Step1 normalizzato.

Deterministico: organizza S/O/A/P con terminologia mappata, dedupe, isolamento domini.
Nessuna seconda lettura del grezzo.

``descrizione_sintomi`` resta vuota: la scrive solo Pipeline B a valle.
"""

from __future__ import annotations

from typing import Any, Dict

from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
from core.soap_pipeline_ec.adapters import normalized_to_extract
from core.soap_pipeline_ec.text_quality import seleziona_motivo_lead
from core.soap_pipeline_ec.compile_soap import (
    compile_narrativa_pulito,
    compile_soap_from_extract,
)
from core.soap_pipeline_ec.step1_normalize_schema import (
    normalize_step1_payload,
    normalized_has_content,
)


def _motivo_da_sintomi(normalized: Dict[str, Any]) -> str:
    """Lead breve dal dominio primario (score durata/intensità, non primo JSON)."""
    return seleziona_motivo_lead(normalized)


def synthesize_soap_from_normalized(normalized: Dict[str, Any]) -> Dict[str, Any]:
    """
    Step 2: da step1_normalized → SOAP completa (S/O/A/P) + lock anti-rewriter.

    Non scrive ``descrizione_sintomi`` (canone Pipeline B).
    """
    n = normalize_step1_payload(normalized) if isinstance(normalized, dict) else {}
    if not normalized_has_content(n):
        return {}

    n = dict(n)
    if not n.get("_motivo_lead"):
        n["_motivo_lead"] = _motivo_da_sintomi(n)

    extract = normalized_to_extract(n)
    soap = compile_soap_from_extract(extract)

    soap = compile_assessment_ec(soap, n, codici=None)

    soap["_step1_normalized"] = n
    soap["_soap_pipeline_ec_step"] = "synthesize"
    # S prose deferred to Pipeline B
    if isinstance(soap.get("subjective"), dict):
        soap["subjective"]["descrizione_sintomi"] = ""
    return soap


def synthesize_narrativa_pulito(normalized: Dict[str, Any]) -> str:
    n = normalize_step1_payload(normalized) if isinstance(normalized, dict) else {}
    if not normalized_has_content(n):
        return ""
    n = dict(n)
    if not n.get("_motivo_lead"):
        n["_motivo_lead"] = _motivo_da_sintomi(n)
    extract = normalized_to_extract(n)
    return compile_narrativa_pulito(extract)


def synthesize_descrizione_sintomi(normalized: Dict[str, Any]) -> str:
    """Stub: prosa S owned by Pipeline B."""
    return ""
