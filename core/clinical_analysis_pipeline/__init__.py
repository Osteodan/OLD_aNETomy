# -*- coding: utf-8 -*-
"""
Orchestrazione analisi colloquio: contesto unificato, stato step, completezza.

Punto di convergenza per gemini_service e persistenza analisi.
"""

from core.clinical_analysis_pipeline.completeness import (
    evaluate_pipeline_completeness,
    is_analysis_committable,
)
from core.clinical_analysis_pipeline.context import (
    PipelineContext,
    resolve_pipeline_context,
    resolve_step1_for_pipeline,
)
from core.clinical_analysis_pipeline.runner import (
    build_soap_precomp_from_step1,
    resolve_analysis_mode,
)
from core.clinical_analysis_pipeline.db import (
    embed_pipeline_status_in_soap,
    extract_pipeline_status_from_soap,
    ensure_pipeline_status_column,
)
from core.clinical_analysis_pipeline.persistence import (
    PIPELINE_STATUS_SCHEMA_VERSION,
    attach_pipeline_status_to_risultato,
    pipeline_status_from_phased_result,
    serialize_pipeline_status,
)
from core.clinical_analysis_pipeline.types import (
    PipelineMode,
    PipelineStepId,
    StepOutcome,
)

__all__ = [
    "PIPELINE_STATUS_SCHEMA_VERSION",
    "PipelineContext",
    "PipelineMode",
    "PipelineStepId",
    "StepOutcome",
    "attach_pipeline_status_to_risultato",
    "build_soap_precomp_from_step1",
    "embed_pipeline_status_in_soap",
    "ensure_pipeline_status_column",
    "evaluate_pipeline_completeness",
    "extract_pipeline_status_from_soap",
    "is_analysis_committable",
    "pipeline_status_from_phased_result",
    "resolve_pipeline_context",
    "resolve_step1_for_pipeline",
    "resolve_analysis_mode",
    "serialize_pipeline_status",
]
