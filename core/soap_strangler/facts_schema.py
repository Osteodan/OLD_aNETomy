# -*- coding: utf-8 -*-
"""SSOT consult: ClinicalFact con source / dest / needs_review.

Estende lo strangler L1 senza spezzare i campi legacy (``section_affinity``,
``label``). Schema JSON frozen: ``soap-facts.v1``.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

# Re-export / extend from schema.py — unica classe ClinicalFact vive lì.
from core.soap_strangler.schema import (  # noqa: F401
    SCHEMA_VERSION,
    ClinicalFact,
    EvidenceSpan,
    FactDest,
    FactKind,
    FactSet,
    FactSource,
    Laterality,
    SectionAffinity,
    SoapDocument,
    ValidationReport,
    fact_text_norm,
)

FACTS_SCHEMA_VERSION = "soap-facts.v1"

# Contratto prompt / JSON export (documentazione + validazione).
CLINICAL_FACT_JSON_KEYS = (
    "id",
    "text_norm",
    "text_raw",
    "source",
    "dest",
    "kind",
    "span",
    "timestamp",
    "quote",
    "confidence",
    "needs_review",
    "ambiguity_reason",
    "anatomy_ref",
    "laterality",
)

ALLOWED_SOURCES = {s.value for s in FactSource}
ALLOWED_DESTS = {d.value for d in FactDest}
ALLOWED_KINDS = {k.value for k in FactKind}


def validate_fact_dict(data: Dict[str, Any]) -> List[str]:
    """Validazione leggera SSOT — ritorna lista errori (vuota = ok)."""
    errs: List[str] = []
    if not isinstance(data, dict):
        return ["not_a_dict"]
    fid = str(data.get("id") or data.get("fact_id") or "").strip()
    if not fid:
        errs.append("missing_id")
    text = str(data.get("text_norm") or data.get("label") or "").strip()
    if not text:
        errs.append("missing_text_norm")
    src = str(data.get("source") or "").strip()
    if src and src not in ALLOWED_SOURCES:
        errs.append(f"bad_source:{src}")
    dest = str(data.get("dest") or "").strip()
    if dest and dest not in ALLOWED_DESTS:
        errs.append(f"bad_dest:{dest}")
    kind = str(data.get("kind") or "").strip()
    if kind and kind not in ALLOWED_KINDS:
        errs.append(f"bad_kind:{kind}")
    if "needs_review" in data and not isinstance(data.get("needs_review"), bool):
        errs.append("needs_review_not_bool")
    conf = data.get("confidence")
    if conf is not None:
        try:
            c = float(conf)
            if c < 0.0 or c > 1.0:
                errs.append("confidence_out_of_range")
        except (TypeError, ValueError):
            errs.append("confidence_not_number")
    return errs


def fact_to_consult_dict(fact: ClinicalFact) -> Dict[str, Any]:
    """Serializzazione canone consult (id / text_norm / source / dest)."""
    quote = ""
    span: Optional[Dict[str, Any]] = None
    if fact.evidence:
        ev0 = fact.evidence[0]
        quote = ev0.quote or ""
        if ev0.start is not None or ev0.end is not None:
            span = {"start": ev0.start, "end": ev0.end}
    return {
        "id": fact.fact_id,
        "text_norm": fact_text_norm(fact),
        "text_raw": fact.text_raw or "",
        "source": fact.source.value if isinstance(fact.source, Enum) else str(fact.source),
        "dest": fact.dest.value if isinstance(fact.dest, Enum) else str(fact.dest),
        "kind": fact.kind.value if isinstance(fact.kind, Enum) else str(fact.kind),
        "span": span,
        "timestamp": fact.timestamp or "",
        "quote": quote,
        "confidence": float(fact.confidence),
        "needs_review": bool(fact.needs_review),
        "ambiguity_reason": fact.ambiguity_reason or "",
        "anatomy_ref": fact.anatomy_ref or "",
        "laterality": (
            fact.laterality.value
            if isinstance(fact.laterality, Enum)
            else str(fact.laterality or "")
        ),
        # legacy mirrors (compat strangler / gold vecchi)
        "fact_id": fact.fact_id,
        "label": fact_text_norm(fact),
        "section_affinity": (
            fact.section_affinity.value
            if isinstance(fact.section_affinity, Enum)
            else str(fact.section_affinity)
        ),
        "attributes": dict(fact.attributes or {}),
        "extractor": fact.extractor,
        "must_appear": bool(fact.must_appear),
    }


NORMALIZATION_RULES = """
Normalizza lingua SENZA inventare:
- Dizionario anatomico OK (sinonimi → anatomy_ref canonico).
- MAI inventare lateralità, farmaci, chirurgia, score d'esame.
- TART / Tc solo se scala esplicita nel grezzo o in score strutturato.
- ASR dubbio → text_norm conservativo + needs_review=true + ambiguity_reason.
- source=incerto se speaker non chiaro; dest=ignore se non clinico.
""".strip()
