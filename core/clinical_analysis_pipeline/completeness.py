# -*- coding: utf-8 -*-
"""Valutazione completezza pipeline (gate salvataggio)."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from core.clinical_analysis_pipeline.types import (
    PipelineRunReport,
    PipelineStepId,
    StepOutcome,
)


def _config_flag(name: str, default: str = "1") -> bool:
    v = os.getenv(name, default).strip().lower()
    return v not in ("0", "false", "no", "off")


def evaluate_pipeline_completeness(report: PipelineRunReport) -> PipelineRunReport:
    """
    Imposta ``complete`` e ``committable`` in base agli step obbligatori.

    Obbligatori (standard phased): step1 ok|skipped, objective ok|skipped, plan ok|skipped,
    step3 ok|skipped, assessment ok|skipped.
    """
    required = [
        PipelineStepId.STEP1_EXTRACT.value,
        PipelineStepId.PHASE_OBJECTIVE.value,
        PipelineStepId.PHASE_PLAN.value,
        PipelineStepId.STEP3_CLASSIFICATION.value,
        PipelineStepId.PHASE_ASSESSMENT.value,
    ]
    by_step = {s.step: s.outcome for s in report.steps}
    warnings = list(report.warnings)
    missing = []
    failed = []

    for step_id in required:
        outcome = by_step.get(step_id)
        if outcome in (StepOutcome.OK.value, StepOutcome.SKIPPED.value):
            continue
        if outcome == StepOutcome.FAILED.value:
            failed.append(step_id)
        else:
            missing.append(step_id)

    if failed:
        warnings.append(f"Step falliti: {', '.join(failed)}")
    if missing:
        warnings.append(f"Step mancanti o non eseguiti: {', '.join(missing)}")

    complete = not missing and not failed and report.light_ok
    strict = _config_flag("ANETOMY_PIPELINE_STRICT_COMMIT", "0")
    committable = complete if strict else bool(report.light_ok or by_step.get(
        PipelineStepId.STEP1_EXTRACT.value
    ) in (StepOutcome.OK.value, StepOutcome.SKIPPED.value))

    report.complete = complete
    report.committable = committable
    report.warnings = warnings
    return report


def is_analysis_committable(pipeline_status: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(pipeline_status, dict):
        return True
    if "committable" in pipeline_status:
        return bool(pipeline_status.get("committable"))
    return bool(pipeline_status.get("light_ok", True))
