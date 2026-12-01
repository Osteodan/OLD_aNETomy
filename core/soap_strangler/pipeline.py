# -*- coding: utf-8 -*-
"""Orchestrazione strangler: extract → validate → compile S/O/P1–P3 → gate."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.soap_strangler.compile_codes import compile_codes, compile_plan
from core.soap_strangler.compile_o import compile_objective
from core.soap_strangler.compile_s import compile_subjective
from core.soap_strangler.extract import extract_factset
from core.soap_strangler.gate import gate_soap_document
from core.soap_strangler.schema import FactSet, SoapDocument, ValidationReport
from core.soap_strangler.validate import validate_factset


def run_strangler_pipeline(
    grezzo: str,
    *,
    grezzo_ref: str = "",
    ai_facts: Optional[List[Dict[str, Any]]] = None,
    prefer_ai: bool = False,
    min_domain_recall: float = 0.8,
) -> Dict[str, Any]:
    """
    Esegue il path nuovo completo.

    Default detector-first. Se ``ANETOMY_SOAP_STRANGLER_AI=1`` e ``ai_facts``
    non è passato, tenta adapter Gemini (fallimento → solo detector).
    """
    prefer = prefer_ai
    facts_in = ai_facts
    if facts_in is None:
        try:
            from core.soap_strangler.ai_adapter import (
                ai_prefer_enabled,
                try_extract_ai_facts,
            )

            facts_in = try_extract_ai_facts(grezzo)
            if facts_in and ai_prefer_enabled():
                prefer = True
        except Exception:
            facts_in = None

    factset = extract_factset(
        grezzo,
        grezzo_ref=grezzo_ref,
        ai_facts=facts_in,
        prefer_ai=prefer,
    )
    vrep = validate_factset(factset, grezzo=grezzo)
    assessment = compile_codes(factset)
    plan = compile_plan(factset, assessment)
    doc = SoapDocument(
        subjective=compile_subjective(factset),
        objective=compile_objective(factset),
        assessment=assessment,
        plan=plan,
        compiled_from_sha1=factset.grezzo_sha1,
        meta={"extractor_mode": factset.extractor_mode},
    )
    grep = gate_soap_document(
        doc,
        grezzo=grezzo,
        factset=factset,
        min_domain_recall=min_domain_recall,
    )
    # Merge validation issues into gate report for single fail-closed signal
    merged = ValidationReport(
        ok=vrep.ok and grep.ok,
        issues=list(vrep.issues) + list(grep.issues),
        metrics={**dict(vrep.metrics), **dict(grep.metrics)},
    )
    soap = doc.to_soap_dict()
    return {
        "accepted": bool(merged.ok),
        "factset": factset,
        "document": doc,
        "validation": vrep,
        "gate": grep,
        "report": merged,
        "soap": soap if merged.ok else None,
        "soap_draft": soap,  # sempre disponibile per shadow metrics
    }


def factset_to_summary(factset: FactSet) -> Dict[str, Any]:
    return {
        "grezzo_sha1": factset.grezzo_sha1,
        "n_facts": len(factset.facts),
        "domains": factset.domain_refs(),
        "mode": factset.extractor_mode,
    }
