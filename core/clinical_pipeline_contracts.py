# -*- coding: utf-8 -*-
"""Contratti dati per la pipeline clinica multi-step.

Obiettivo Fase 1: rendere tracciabile il passaggio
Estrai -> Confronta -> Codifica -> Formatta, impedendo al composer SOAP di
dipendere direttamente dal transcript originale.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


CONTRACT_VERSION = "clinical-pipeline.v1.soap289"

FACT_SOURCE_TRANSCRIPT = "transcript"
FACT_SOURCE_MASTER = "master_paziente"
FACT_SOURCE_RECONCILED = "reconciled"

TEMPORALE_ATTUALE = "attuale"
TEMPORALE_PREGRESSO = "pregresso"
TEMPORALE_BASELINE = "baseline"
TEMPORALE_INCERTO = "incerto"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def stable_hash(value: Any, length: int = 12) -> str:
    raw = value if isinstance(value, str) else repr(value)
    return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:length]


def normalize_text_key(value: str) -> str:
    s = re.sub(r"\s+", " ", (value or "").strip().lower())
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def canonical_temporal_status(value: Optional[str], *, default: str = TEMPORALE_INCERTO) -> str:
    raw = normalize_text_key(value or "")
    if raw in {"attuale", "corrente", "oggi", "in corso", "motivo attuale"}:
        return TEMPORALE_ATTUALE
    if raw in {"pregresso", "remoto", "storia", "anamnesi remota", "storico"}:
        return TEMPORALE_PREGRESSO
    if raw in {"baseline", "cronico baseline", "cronica", "cronico", "repository"}:
        return TEMPORALE_BASELINE
    return default


def tipo_codice_da_temporal_status(value: Optional[str]) -> str:
    status = canonical_temporal_status(value)
    if status == TEMPORALE_ATTUALE:
        return "attuale"
    return "pregresso"


@dataclass
class FactEvidence:
    """Evidenza minima che giustifica un fatto clinico."""

    source: str
    quote: str
    speaker: str = ""
    location_hint: str = ""
    confidence: str = "media"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FactEvidence":
        return cls(
            source=str(data.get("source") or ""),
            quote=str(data.get("quote") or ""),
            speaker=str(data.get("speaker") or ""),
            location_hint=str(data.get("location_hint") or ""),
            confidence=str(data.get("confidence") or "media"),
        )


@dataclass
class ClinicalFact:
    """Atomo informativo clinico estratto o recuperato dal Master Paziente."""

    fact_id: str
    label: str
    category: str
    temporal_status: str = TEMPORALE_INCERTO
    source: str = FACT_SOURCE_TRANSCRIPT
    polarity: str = "presente"
    anatomical_site: str = ""
    laterality: str = ""
    severity: str = ""
    onset: str = ""
    vas: Optional[float] = None
    evidence: List[FactEvidence] = field(default_factory=list)
    must_appear_in_soap: bool = True
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.label = str(self.label or "").strip()
        self.category = str(self.category or "altro").strip() or "altro"
        self.temporal_status = canonical_temporal_status(self.temporal_status)
        if not self.fact_id:
            self.fact_id = make_fact_id(self.label, self.category, self.source)
        if self.polarity.lower().strip() in {"negato", "assente", "nega"}:
            self.must_appear_in_soap = False

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["contract_version"] = CONTRACT_VERSION
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClinicalFact":
        evidence_raw = data.get("evidence") or []
        evidence = []
        for x in evidence_raw:
            if isinstance(x, FactEvidence):
                evidence.append(x)
            elif isinstance(x, dict):
                evidence.append(FactEvidence.from_dict(x))
        return cls(
            fact_id=str(data.get("fact_id") or ""),
            label=str(data.get("label") or data.get("t") or ""),
            category=str(data.get("category") or data.get("categoria") or "altro"),
            temporal_status=str(data.get("temporal_status") or data.get("tipo") or ""),
            source=str(data.get("source") or FACT_SOURCE_TRANSCRIPT),
            polarity=str(data.get("polarity") or "presente"),
            anatomical_site=str(data.get("anatomical_site") or ""),
            laterality=str(data.get("laterality") or ""),
            severity=str(data.get("severity") or ""),
            onset=str(data.get("onset") or ""),
            vas=_float_or_none(data.get("vas")),
            evidence=evidence,
            must_appear_in_soap=bool(data.get("must_appear_in_soap", True)),
            tags=[str(x) for x in (data.get("tags") or [])],
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class PatientMasterSnapshot:
    """Snapshot normalizzato del repository paziente usato nello Step 2."""

    paziente_id: str
    facts: List[ClinicalFact] = field(default_factory=list)
    source_version: str = "core_anamnesi_json"
    loaded_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "paziente_id": self.paziente_id,
            "source_version": self.source_version,
            "loaded_at": self.loaded_at,
            "facts": [f.to_dict() for f in self.facts],
        }


@dataclass
class ReconciledFactLedger:
    """Ledger validato dopo incrocio tra transcript e Master Paziente."""

    facts: List[ClinicalFact] = field(default_factory=list)
    added_from_master: List[str] = field(default_factory=list)
    merged_duplicates: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "facts": [f.to_dict() for f in self.facts],
            "added_from_master": list(self.added_from_master),
            "merged_duplicates": list(self.merged_duplicates),
            "warnings": list(self.warnings),
        }


@dataclass
class ClinicalCode:
    """Proposta ICD-11/ICF vincolata ai fact_id riconciliati."""

    condition: str
    code: str = ""
    code_system: str = "ICD-11"
    description: str = ""
    tipo: str = "attuale"
    problema_n: int = 0
    fonte_codifica: str = "sintomi_anamnesi"
    source_fact_ids: List[str] = field(default_factory=list)
    confidence: str = "media"
    motivation: str = ""
    vas_condizione: Optional[float] = None
    sezione_ui: str = "codici_soap"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_legacy_dict(self) -> Dict[str, Any]:
        key = "codice_icf" if self.code_system.upper() == "ICF" else "codice_icd11"
        return {
            "problema_n": self.problema_n,
            "sezione_ui": self.sezione_ui,
            "condizione": self.condition,
            key: self.code,
            "descrizione_codice": self.description,
            "tipo": self.tipo,
            "fonte_codifica": self.fonte_codifica,
            "confidenza": self.confidence,
            "motivazione": self.motivation,
            "vas_condizione": self.vas_condizione,
            "source_fact_ids": list(self.source_fact_ids),
            "origine_codifica": "clinical_pipeline_v1",
        }

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["contract_version"] = CONTRACT_VERSION
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClinicalCode":
        code_system = str(data.get("code_system") or "").strip()
        code = str(data.get("code") or "").strip()
        if not code:
            code = str(
                data.get("codice_icd11")
                or data.get("codice_icf")
                or data.get("codice")
                or ""
            ).strip()
        if not code_system:
            code_system = "ICF" if data.get("codice_icf") else "ICD-11"
        return cls(
            condition=str(data.get("condition") or data.get("condizione") or ""),
            code=code,
            code_system=code_system,
            description=str(data.get("description") or data.get("descrizione_codice") or ""),
            tipo=str(data.get("tipo") or "attuale").strip().lower() or "attuale",
            problema_n=_int_or_zero(data.get("problema_n")),
            fonte_codifica=str(data.get("fonte_codifica") or "sintomi_anamnesi"),
            source_fact_ids=[str(x) for x in (data.get("source_fact_ids") or [])],
            confidence=str(data.get("confidence") or data.get("confidenza") or "media"),
            motivation=str(data.get("motivation") or data.get("motivazione") or ""),
            vas_condizione=_float_or_none(data.get("vas_condizione")),
            sezione_ui=str(data.get("sezione_ui") or "codici_soap"),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class ClinicalComplexityScore:
    """SCC deterministico calcolato su feature strutturate della seduta."""

    score_totale: float
    componenti: Dict[str, float] = field(default_factory=dict)
    interpretazione: str = ""
    input_features: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    formula_version: str = "scc.pipeline.v1"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "score_totale": self.score_totale,
            "componenti": dict(self.componenti),
            "interpretazione": self.interpretazione,
            "input_features": dict(self.input_features),
            "warnings": list(self.warnings),
            "formula_version": self.formula_version,
        }


@dataclass
class Soap289Draft:
    """Output SOAP nello shape legacy, piu copertura fact_id."""

    analisi_soap: Dict[str, Any]
    codici_icd: List[Dict[str, Any]] = field(default_factory=list)
    fact_coverage: Dict[str, str] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "analisi_soap": self.analisi_soap,
            "codici_icd": self.codici_icd,
            "fact_coverage": dict(self.fact_coverage),
            "warnings": list(self.warnings),
        }


@dataclass
class PipelineTraceEvent:
    step: int
    name: str
    status: str
    started_at: str
    elapsed_ms: int = 0
    input_hash: str = ""
    output_hash: str = ""
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ClinicalPipelineInput:
    paziente_id: str
    transcript: str
    colloquio_id: Optional[Any] = None
    patient_master: Optional[PatientMasterSnapshot] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "paziente_id": self.paziente_id,
            "colloquio_id": self.colloquio_id,
            "transcript_hash": stable_hash(self.transcript),
            "patient_master": self.patient_master.to_dict() if self.patient_master else None,
            "metadata": dict(self.metadata),
        }


@dataclass
class ClinicalPipelineOutput:
    success: bool
    extracted_facts: List[ClinicalFact] = field(default_factory=list)
    reconciled_ledger: Optional[ReconciledFactLedger] = None
    coded_facts: List[ClinicalCode] = field(default_factory=list)
    scc_score: Optional[ClinicalComplexityScore] = None
    soap_draft: Optional[Soap289Draft] = None
    trace: List[PipelineTraceEvent] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "contract_version": CONTRACT_VERSION,
            "success": self.success,
            "extracted_facts": [f.to_dict() for f in self.extracted_facts],
            "reconciled_ledger": self.reconciled_ledger.to_dict()
            if self.reconciled_ledger
            else None,
            "coded_facts": [c.to_dict() for c in self.coded_facts],
            "scc_score": self.scc_score.to_dict() if self.scc_score else None,
            "soap_draft": self.soap_draft.to_dict() if self.soap_draft else None,
            "trace": [t.to_dict() for t in self.trace],
            "errors": list(self.errors),
        }


def make_fact_id(label: str, category: str = "", source: str = "") -> str:
    seed = "|".join(
        [
            normalize_text_key(label),
            normalize_text_key(category),
            normalize_text_key(source),
        ]
    )
    return f"fact_{stable_hash(seed, 14)}"


def facts_from_master_dict(paziente_id: str, master: Dict[str, Any]) -> PatientMasterSnapshot:
    facts: List[ClinicalFact] = []
    for idx, voce in enumerate((master or {}).get("voci") or []):
        if not isinstance(voce, dict):
            continue
        label = str(voce.get("t") or "").strip()
        if not label:
            continue
        facts.append(
            ClinicalFact(
                fact_id=str(voce.get("fact_id") or make_fact_id(label, "anamnesi", FACT_SOURCE_MASTER)),
                label=label,
                category=str(voce.get("category") or "anamnesi_remota"),
                temporal_status=TEMPORALE_BASELINE,
                source=FACT_SOURCE_MASTER,
                evidence=[
                    FactEvidence(
                        source=FACT_SOURCE_MASTER,
                        quote=label,
                        location_hint=f"core_anamnesi_json.voci[{idx}]",
                        confidence="alta",
                    )
                ],
                tags=["repository_paziente", "baseline"],
                metadata={k: v for k, v in voce.items() if k not in {"t", "fact_id"}},
            )
        )
    return PatientMasterSnapshot(paziente_id=str(paziente_id), facts=facts)


def reconcile_facts(
    extracted: List[ClinicalFact],
    master: Optional[PatientMasterSnapshot],
) -> ReconciledFactLedger:
    ledger = ReconciledFactLedger()
    by_key: Dict[str, ClinicalFact] = {}

    def _key(fact: ClinicalFact) -> str:
        base = normalize_text_key(fact.label)
        site = normalize_text_key(f"{fact.anatomical_site} {fact.laterality}")
        return f"{base}|{site}"

    for fact in extracted or []:
        f = fact if isinstance(fact, ClinicalFact) else ClinicalFact.from_dict(fact)
        if not f.label:
            continue
        by_key[_key(f)] = f

    for fact in (master.facts if master else []):
        f = fact if isinstance(fact, ClinicalFact) else ClinicalFact.from_dict(fact)
        if not f.label:
            continue
        key = _key(f)
        if key not in by_key:
            by_key[key] = f
            ledger.added_from_master.append(f.fact_id)
            continue
        existing = by_key[key]
        existing.source = (
            FACT_SOURCE_RECONCILED
            if existing.source != f.source
            else existing.source
        )
        if existing.temporal_status == TEMPORALE_INCERTO:
            existing.temporal_status = f.temporal_status
        existing.evidence.extend(f.evidence)
        existing.tags = sorted(set(existing.tags + f.tags + ["riconciliato_master"]))
        ledger.merged_duplicates.append(f.fact_id)

    ledger.facts = list(by_key.values())
    return ledger


def filter_codes_bound_to_facts(
    codes: List[ClinicalCode],
    fact_ids: List[str],
) -> List[ClinicalCode]:
    allowed = set(str(x) for x in fact_ids)
    out: List[ClinicalCode] = []
    for code in codes or []:
        c = code if isinstance(code, ClinicalCode) else ClinicalCode.from_dict(code)
        if not c.source_fact_ids:
            continue
        if all(fid in allowed for fid in c.source_fact_ids):
            out.append(c)
    return out


def _float_or_none(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _int_or_zero(value: Any) -> int:
    try:
        if value is None or value == "":
            return 0
        return int(value)
    except (TypeError, ValueError):
        return 0
