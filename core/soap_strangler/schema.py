# -*- coding: utf-8 -*-
"""Schema versionato L1 (ClinicalFact / FactSet) e L2 (SoapDocument).

L0 (grezzo) resta immutabile fuori da questo modulo: solo referenziato.

Consult SSOT (source/dest/needs_review): vedi ``facts_schema.py`` e
``docs/SOAP_FACTS_PIPELINE.md``. Campi legacy (``section_affinity``, ``label``)
restano validi; i nuovi campi hanno default sicuri.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


SCHEMA_VERSION = "soap-strangler.v1"
FACTS_SCHEMA_VERSION = "soap-facts.v1"


class FactKind(str, Enum):
    SYMPTOM = "symptom"
    LIMITATION = "limitation"
    HPI_SLOT = "hpi_slot"
    PATH_OF_CARE = "path_of_care"
    APR_EVENT = "apr_event"
    COMORBIDITY = "comorbidity"
    MEDICATION = "medication"  # legacy alias
    DRUG = "drug"
    FINDING = "finding"  # objective / therapist structural
    TEST = "test"
    PALPATION = "palpation"
    IMAGING = "imaging"
    INTERPRETATION = "interpretation"
    TREATMENT_DONE = "treatment_done"
    TREATMENT_PLAN = "treatment_plan"
    LATERALITY_PENDING = "laterality_pending"
    ACTIVITY = "activity"
    OTHER = "other"


class SectionAffinity(str, Enum):
    S = "S"
    O = "O"
    DS = "DS"
    A = "A"
    P = "P"
    APR = "APR"  # within S storia_clinica


class FactSource(str, Enum):
    PAZIENTE = "paziente"
    CLINICO = "clinico"
    DOCUMENTO = "documento"
    INCERTO = "incerto"


class FactDest(str, Enum):
    S = "S"
    O = "O"
    A = "A"
    P = "P"
    IGNORE = "ignore"


class Laterality(str, Enum):
    RIGHT = "right"
    LEFT = "left"
    BILATERAL = "bilateral"
    UNSPECIFIED = "unspecified"


@dataclass
class EvidenceSpan:
    """Span/evidenza sul grezzo L0 (immutabile)."""

    quote: str = ""
    start: Optional[int] = None
    end: Optional[int] = None
    source: str = "grezzo"
    confidence: float = 0.7

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EvidenceSpan":
        return cls(
            quote=str(data.get("quote") or ""),
            start=_int_or_none(data.get("start")),
            end=_int_or_none(data.get("end")),
            source=str(data.get("source") or "grezzo"),
            confidence=float(data.get("confidence") or 0.7),
        )


@dataclass
class ClinicalFact:
    """Atomo clinico L1 — nessuna prosa SOAP; fatti tipizzati + evidenza + routing.

    Campi consult (frozen): id(=fact_id), text_norm(=label), text_raw, source,
    dest, kind, span/quote, confidence, needs_review, ambiguity_reason.
    """

    fact_id: str
    kind: FactKind
    section_affinity: SectionAffinity
    label: str
    anatomy_ref: str = ""  # canonical anatomy id (see anatomy.py)
    laterality: Laterality = Laterality.UNSPECIFIED
    evidence: List[EvidenceSpan] = field(default_factory=list)
    attributes: Dict[str, Any] = field(default_factory=dict)
    extractor: str = "detector"  # detector | ai_json | merge | gold
    must_appear: bool = True
    # --- consult SSOT ---
    source: FactSource = FactSource.INCERTO
    dest: FactDest = FactDest.S
    text_raw: str = ""
    text_norm: str = ""
    confidence: float = 0.7
    needs_review: bool = False
    ambiguity_reason: str = ""
    timestamp: str = ""

    def __post_init__(self) -> None:
        # str Enum: isinstance(member, str) is True — do not re-parse Enum members
        # (str(FactKind.SYMPTOM) can be "FactKind.SYMPTOM", not "symptom").
        if not isinstance(self.kind, FactKind):
            self.kind = _parse_kind(self.kind)
        if not isinstance(self.section_affinity, SectionAffinity):
            self.section_affinity = SectionAffinity(str(self.section_affinity))
        if not isinstance(self.laterality, Laterality):
            try:
                self.laterality = Laterality(str(self.laterality))
            except ValueError:
                self.laterality = Laterality.UNSPECIFIED
        if not isinstance(self.source, FactSource):
            try:
                self.source = FactSource(str(self.source))
            except ValueError:
                self.source = FactSource.INCERTO
        if not isinstance(self.dest, FactDest):
            try:
                self.dest = FactDest(str(self.dest))
            except ValueError:
                self.dest = FactDest.S
        self.label = str(self.label or self.text_norm or "").strip()
        self.text_norm = str(self.text_norm or self.label or "").strip()
        self.text_raw = str(self.text_raw or "").strip()
        self.anatomy_ref = str(self.anatomy_ref or "").strip()
        self.ambiguity_reason = str(self.ambiguity_reason or "").strip()
        self.timestamp = str(self.timestamp or "").strip()
        try:
            self.confidence = float(self.confidence)
        except (TypeError, ValueError):
            self.confidence = 0.7
        self.needs_review = bool(self.needs_review)
        if not self.fact_id:
            self.fact_id = _stable_fact_id(
                self.kind.value, self.label or self.text_norm, self.anatomy_ref
            )

    def to_dict(self) -> Dict[str, Any]:
        quote = self.evidence[0].quote if self.evidence else ""
        span = None
        if self.evidence and (
            self.evidence[0].start is not None or self.evidence[0].end is not None
        ):
            span = {"start": self.evidence[0].start, "end": self.evidence[0].end}
        return {
            "fact_id": self.fact_id,
            "id": self.fact_id,
            "kind": self.kind.value,
            "section_affinity": self.section_affinity.value,
            "label": self.label,
            "text_norm": self.text_norm or self.label,
            "text_raw": self.text_raw,
            "anatomy_ref": self.anatomy_ref,
            "laterality": self.laterality.value,
            "evidence": [e.to_dict() for e in self.evidence],
            "attributes": dict(self.attributes),
            "extractor": self.extractor,
            "must_appear": self.must_appear,
            "source": self.source.value,
            "dest": self.dest.value,
            "confidence": self.confidence,
            "needs_review": self.needs_review,
            "ambiguity_reason": self.ambiguity_reason,
            "timestamp": self.timestamp,
            "quote": quote,
            "span": span,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClinicalFact":
        ev_raw = data.get("evidence") or []
        evidence: List[EvidenceSpan] = []
        for x in ev_raw:
            if isinstance(x, EvidenceSpan):
                evidence.append(x)
            elif isinstance(x, dict):
                evidence.append(EvidenceSpan.from_dict(x))
        # span / quote top-level → evidence se manca
        if not evidence:
            quote = str(data.get("quote") or "")
            span = data.get("span") if isinstance(data.get("span"), dict) else {}
            if quote or span:
                evidence.append(
                    EvidenceSpan(
                        quote=quote,
                        start=_int_or_none((span or {}).get("start")),
                        end=_int_or_none((span or {}).get("end")),
                        confidence=float(data.get("confidence") or 0.7),
                    )
                )
        label = str(data.get("label") or data.get("text_norm") or "").strip()
        text_norm = str(data.get("text_norm") or label).strip()
        affinity = str(
            data.get("section_affinity")
            or _affinity_from_dest(data.get("dest"))
            or SectionAffinity.S.value
        )
        source = str(data.get("source") or FactSource.INCERTO.value)
        dest = str(data.get("dest") or _dest_from_affinity(affinity))
        return cls(
            fact_id=str(data.get("fact_id") or data.get("id") or ""),
            kind=_parse_kind(str(data.get("kind") or FactKind.OTHER.value)),
            section_affinity=SectionAffinity(affinity),
            label=label,
            anatomy_ref=str(data.get("anatomy_ref") or ""),
            laterality=Laterality(
                str(data.get("laterality") or Laterality.UNSPECIFIED.value)
            ),
            evidence=evidence,
            attributes=dict(data.get("attributes") or {}),
            extractor=str(data.get("extractor") or "detector"),
            must_appear=bool(data.get("must_appear", True)),
            source=FactSource(source) if source in FactSource._value2member_map_ else FactSource.INCERTO,
            dest=FactDest(dest) if dest in FactDest._value2member_map_ else FactDest.S,
            text_raw=str(data.get("text_raw") or ""),
            text_norm=text_norm,
            confidence=float(data.get("confidence") if data.get("confidence") is not None else 0.7),
            needs_review=bool(data.get("needs_review", False)),
            ambiguity_reason=str(data.get("ambiguity_reason") or ""),
            timestamp=str(data.get("timestamp") or ""),
        )


@dataclass
class FactSet:
    """Insieme L1 legato a un grezzo L0 (hash/ref, non copia mutate)."""

    grezzo_ref: str
    grezzo_sha1: str
    facts: List[ClinicalFact] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    facts_schema_version: str = FACTS_SCHEMA_VERSION
    extracted_at: str = ""
    extractor_mode: str = "detector_first"
    meta: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.extracted_at:
            self.extracted_at = _utc_now_iso()

    def domain_refs(self) -> List[str]:
        """Anatomy refs of symptomatic / HPI facts for coverage gates."""
        out: List[str] = []
        seen = set()
        for f in self.facts:
            if not f.must_appear or f.dest == FactDest.IGNORE:
                continue
            if f.kind not in (
                FactKind.SYMPTOM,
                FactKind.HPI_SLOT,
                FactKind.ACTIVITY,
                FactKind.LIMITATION,
            ):
                continue
            ref = f.anatomy_ref or ""
            if not ref or ref in seen:
                continue
            seen.add(ref)
            out.append(ref)
        return out

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "facts_schema_version": self.facts_schema_version,
            "grezzo_ref": self.grezzo_ref,
            "grezzo_sha1": self.grezzo_sha1,
            "extracted_at": self.extracted_at,
            "extractor_mode": self.extractor_mode,
            "meta": dict(self.meta),
            "facts": [f.to_dict() for f in self.facts],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FactSet":
        facts = [
            ClinicalFact.from_dict(x)
            for x in (data.get("facts") or [])
            if isinstance(x, dict)
        ]
        return cls(
            grezzo_ref=str(data.get("grezzo_ref") or ""),
            grezzo_sha1=str(data.get("grezzo_sha1") or ""),
            facts=facts,
            schema_version=str(data.get("schema_version") or SCHEMA_VERSION),
            facts_schema_version=str(
                data.get("facts_schema_version") or FACTS_SCHEMA_VERSION
            ),
            extracted_at=str(data.get("extracted_at") or ""),
            extractor_mode=str(data.get("extractor_mode") or "detector_first"),
            meta=dict(data.get("meta") or {}),
        )


@dataclass
class GateIssue:
    code: str
    message: str
    severity: str = "error"  # error | warn
    path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationReport:
    """Esito validazione FactSet + gate SoapDocument (fail-closed se errors)."""

    ok: bool
    issues: List[GateIssue] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    @property
    def errors(self) -> List[GateIssue]:
        return [i for i in self.issues if i.severity == "error"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ok": self.ok,
            "issues": [i.to_dict() for i in self.issues],
            "metrics": dict(self.metrics),
        }


@dataclass
class SoapDocument:
    """L2 — SOAP compilata deterministicamente da FactSet (rigenerabile)."""

    subjective: Dict[str, Any] = field(default_factory=dict)
    objective: Dict[str, Any] = field(default_factory=dict)
    assessment: Dict[str, Any] = field(default_factory=dict)
    plan: Dict[str, Any] = field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION
    compiled_from_sha1: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)
    verifica: List[Dict[str, Any]] = field(default_factory=list)

    def to_soap_dict(self) -> Dict[str, Any]:
        """Formato compatibile col dict SOAP legacy (sottosezioni)."""
        return {
            "subjective": dict(self.subjective),
            "objective": dict(self.objective),
            "assessment": dict(self.assessment),
            "plan": dict(self.plan),
            "verifica": list(self.verifica),
            "_strangler": {
                "schema_version": self.schema_version,
                "compiled_from_sha1": self.compiled_from_sha1,
                "meta": dict(self.meta),
            },
        }

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "compiled_from_sha1": self.compiled_from_sha1,
            "subjective": dict(self.subjective),
            "objective": dict(self.objective),
            "assessment": dict(self.assessment),
            "plan": dict(self.plan),
            "verifica": list(self.verifica),
            "meta": dict(self.meta),
        }


def fact_text_norm(fact: ClinicalFact) -> str:
    return str(fact.text_norm or fact.label or "").strip()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _int_or_none(v: Any) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _stable_fact_id(kind: str, label: str, anatomy: str) -> str:
    import hashlib

    raw = f"{kind}|{anatomy}|{label}".encode("utf-8", errors="ignore")
    return "cf_" + hashlib.sha1(raw).hexdigest()[:12]


def _parse_kind(raw: Any) -> FactKind:
    if isinstance(raw, FactKind):
        return raw
    if isinstance(raw, Enum) and hasattr(raw, "value"):
        raw = raw.value
    s = str(raw or "").strip().lower()
    if s.startswith("factkind."):
        s = s.split(".", 1)[-1]
    aliases = {
        "med": FactKind.DRUG,
        "medication": FactKind.MEDICATION,
        "drug": FactKind.DRUG,
        "tx_done": FactKind.TREATMENT_DONE,
        "tx_plan": FactKind.TREATMENT_PLAN,
        "plan": FactKind.TREATMENT_PLAN,
        "done": FactKind.TREATMENT_DONE,
        "interp": FactKind.INTERPRETATION,
        "hyp": FactKind.INTERPRETATION,
    }
    if s in aliases:
        return aliases[s]
    try:
        return FactKind(s)
    except ValueError:
        return FactKind.OTHER


def _dest_from_affinity(affinity: Any) -> str:
    a = str(affinity or "").upper()
    if a in ("S", "APR"):
        return FactDest.S.value
    if a in ("O", "DS"):
        return FactDest.O.value
    if a == "A":
        return FactDest.A.value
    if a == "P":
        return FactDest.P.value
    return FactDest.S.value


def _affinity_from_dest(dest: Any) -> str:
    d = str(dest or "").upper()
    if d == "S":
        return SectionAffinity.S.value
    if d == "O":
        return SectionAffinity.O.value
    if d == "A":
        return SectionAffinity.A.value
    if d == "P":
        return SectionAffinity.P.value
    return SectionAffinity.S.value
