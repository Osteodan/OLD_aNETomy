# -*- coding: utf-8 -*-
"""Serializzazione stato pipeline e costruzione report da esecuzione phased."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from core.clinical_analysis_pipeline.completeness import evaluate_pipeline_completeness
from core.clinical_analysis_pipeline.types import (
    PipelineMode,
    PipelineRunReport,
    PipelineStepId,
    StepOutcome,
    StepRecord,
)

PIPELINE_STATUS_SCHEMA_VERSION = "clinical_pipeline.v1"


def _step(
    step: PipelineStepId,
    outcome: StepOutcome,
    *,
    reason: str = "",
    detail: Optional[dict] = None,
) -> StepRecord:
    return StepRecord(
        step=step.value,
        outcome=outcome.value,
        reason=reason,
        detail=detail,
    )


def pipeline_status_from_phased_result(
    *,
    ctx_mode: PipelineMode,
    pipeline_mode: str,
    light_ok: bool,
    phases_ok: Dict[str, bool],
    skip_step1: bool = False,
    step1_source: str = "",
    seduta_frozen: bool = False,
    skip_step3: bool = False,
    skip_assessment: bool = False,
    step3_source: str = "",
    assessment_source: str = "",
    include_evolutivo: bool = False,
    extra_warnings: Optional[list] = None,
) -> PipelineRunReport:
    """Costruisce report da output ``_execute_phased_step2_pipeline``."""
    steps: list[StepRecord] = []

    if skip_step1:
        steps.append(
            _step(
                PipelineStepId.STEP1_EXTRACT,
                StepOutcome.SKIPPED,
                reason=step1_source or "pulito_canonical_locked",
            )
        )
    else:
        steps.append(
            _step(PipelineStepId.STEP1_EXTRACT, StepOutcome.OK, reason=step1_source or "gemini")
        )

    steps.append(
        _step(PipelineStepId.SOAP_CANONICAL, StepOutcome.OK, reason="build_canonical_soap_from_step1")
    )

    def _append_phase(phase_key: str, step_id: PipelineStepId, *, force_skip: str = "") -> None:
        if phase_key not in phases_ok and not force_skip:
            return
        if force_skip:
            steps.append(_step(step_id, StepOutcome.SKIPPED, reason=force_skip))
            return
        ok = bool(phases_ok.get(phase_key))
        steps.append(
            _step(
                step_id,
                StepOutcome.OK if ok else StepOutcome.FAILED,
                reason="" if ok else f"phase_{phase_key}_failed",
            )
        )

    if seduta_frozen:
        _append_phase("objective", PipelineStepId.PHASE_OBJECTIVE, force_skip="seduta_bundle_frozen")
        _append_phase("plan", PipelineStepId.PHASE_PLAN, force_skip="seduta_bundle_frozen")
    else:
        _append_phase("objective", PipelineStepId.PHASE_OBJECTIVE)
        _append_phase("plan", PipelineStepId.PHASE_PLAN)

    if phases_ok.get("evolutivo") is not None or include_evolutivo:
        _append_phase("evolutivo", PipelineStepId.PHASE_EVOLUTIVE)

    if skip_step3:
        steps.append(
            _step(
                PipelineStepId.STEP3_CLASSIFICATION,
                StepOutcome.SKIPPED,
                reason=step3_source or "codici_canonical_locked",
            )
        )
    else:
        ok3 = bool(phases_ok.get("classificazione") or phases_ok.get("icd"))
        steps.append(
            _step(
                PipelineStepId.STEP3_CLASSIFICATION,
                StepOutcome.OK if ok3 else StepOutcome.FAILED,
                reason="" if ok3 else "step3_classificazione_failed",
            )
        )

    if skip_assessment:
        steps.append(
            _step(
                PipelineStepId.PHASE_ASSESSMENT,
                StepOutcome.SKIPPED,
                reason=assessment_source or "assessment_canonical_locked",
            )
        )
    else:
        _append_phase("assessment", PipelineStepId.PHASE_ASSESSMENT)

    report = PipelineRunReport(
        schema_version=PIPELINE_STATUS_SCHEMA_VERSION,
        mode=ctx_mode.value,
        pipeline_mode=pipeline_mode or "",
        light_ok=light_ok,
        steps=steps,
        warnings=list(extra_warnings or []),
    )
    if include_evolutivo:
        report.warnings.append("modalita_follow_up_evolutiva")
    return evaluate_pipeline_completeness(report)


def serialize_pipeline_status(report: PipelineRunReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False)


def attach_pipeline_status_to_risultato(
    risultato: dict,
    report: PipelineRunReport,
) -> dict:
    if not isinstance(risultato, dict):
        return risultato
    risultato["pipeline_status"] = report.to_dict()
    risultato["pipeline_mode"] = report.pipeline_mode or risultato.get("pipeline_mode")
    risultato["pipeline_complete"] = report.complete
    risultato["pipeline_committable"] = report.committable
    return risultato


def parse_pipeline_status(blob: Any) -> Optional[PipelineRunReport]:
    if isinstance(blob, dict):
        return PipelineRunReport.from_dict(blob)
    if isinstance(blob, str) and blob.strip():
        try:
            return PipelineRunReport.from_dict(json.loads(blob))
        except json.JSONDecodeError:
            return None
    return None
