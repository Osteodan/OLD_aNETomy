# -*- coding: utf-8 -*-
"""Tipi condivisi per la pipeline analisi colloquio."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class PipelineMode(str, Enum):
    """Prima seduta vs follow-up (contesto longitudinale)."""

    FIRST_VISIT = "first_visit"
    FOLLOW_UP = "follow_up"


class PipelineStepId(str, Enum):
    """Step logici (Step 1, Step 2 fasi, Step 3, post-save)."""

    ANONYMIZE = "anonymize"
    STEP1_EXTRACT = "step1_extract"
    SOAP_CANONICAL = "soap_canonical"
    PHASE_OBJECTIVE = "phase_objective"
    PHASE_PLAN = "phase_plan"
    PHASE_EVOLUTIVE = "phase_evolutive"
    DS_INTEGRATION = "ds_integration"
    STEP3_CLASSIFICATION = "step3_classification"
    PHASE_ASSESSMENT = "phase_assessment"
    POST_SCC = "post_scc"
    SAVE_PERSIST = "save_persist"
    LONGITUDINAL_CARRY = "longitudinal_carry"


class StepOutcome(str, Enum):
    """Esito di uno step (esplicito per UI e reingegnerizzazione)."""

    PENDING = "pending"
    OK = "ok"
    SKIPPED = "skipped"
    FAILED = "failed"
    PARTIAL = "partial"


@dataclass
class StepRecord:
    step: str
    outcome: str
    reason: str = ""
    detail: Optional[Dict[str, Any]] = None


@dataclass
class PipelineRunReport:
    """Stato esecuzione pipeline (serializzabile in analisi.pipeline_status_json)."""

    schema_version: str = "clinical_pipeline.v1"
    mode: str = PipelineMode.FIRST_VISIT.value
    pipeline_mode: str = ""
    light_ok: bool = False
    complete: bool = False
    committable: bool = False
    warnings: List[str] = field(default_factory=list)
    steps: List[StepRecord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "mode": self.mode,
            "pipeline_mode": self.pipeline_mode,
            "light_ok": self.light_ok,
            "complete": self.complete,
            "committable": self.committable,
            "warnings": list(self.warnings),
            "steps": [
                {
                    "step": s.step,
                    "outcome": s.outcome,
                    "reason": s.reason,
                    **({"detail": s.detail} if s.detail else {}),
                }
                for s in self.steps
            ],
        }

    @classmethod
    def from_dict(cls, data: Any) -> Optional["PipelineRunReport"]:
        if not isinstance(data, dict):
            return None
        steps = []
        for raw in data.get("steps") or []:
            if not isinstance(raw, dict):
                continue
            steps.append(
                StepRecord(
                    step=str(raw.get("step") or ""),
                    outcome=str(raw.get("outcome") or StepOutcome.PENDING.value),
                    reason=str(raw.get("reason") or ""),
                    detail=raw.get("detail") if isinstance(raw.get("detail"), dict) else None,
                )
            )
        return cls(
            schema_version=str(data.get("schema_version") or "clinical_pipeline.v1"),
            mode=str(data.get("mode") or PipelineMode.FIRST_VISIT.value),
            pipeline_mode=str(data.get("pipeline_mode") or ""),
            light_ok=bool(data.get("light_ok")),
            complete=bool(data.get("complete")),
            committable=bool(data.get("committable")),
            warnings=[str(w) for w in (data.get("warnings") or []) if w],
            steps=steps,
        )
