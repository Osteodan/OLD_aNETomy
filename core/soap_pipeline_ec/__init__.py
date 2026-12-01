# -*- coding: utf-8 -*-
"""
Pipeline EC — Extract (LLM fatti S/O/A/P + SOCRATES) → Compile (SOAP deterministica).

Canone: Codifica ICD solo DOPO A compilata; Smart in sola lettura.
I rewriter legacy su S sono bypassati via ``skip_legacy_soap_rewriters``.
"""

from __future__ import annotations

from core.soap_pipeline_ec.compile_soap import (
    compile_descrizione_sintomi,
    compile_soap_from_extract,
)
from core.soap_pipeline_ec.guards import (
    should_route_session_to_monolith_step1,
    skip_legacy_soap_rewriters,
    soap_pipeline_ec_enabled,
    soap_pipeline_ec_use_for_session,
)
from core.soap_pipeline_ec.orchestrate import (
    apply_pipeline_ec_to_soap,
    run_pipeline_ec,
)
from core.soap_pipeline_ec.step2_synthesize import (
    synthesize_descrizione_sintomi,
    synthesize_narrativa_pulito,
    synthesize_soap_from_normalized,
)

__all__ = [
    "soap_pipeline_ec_enabled",
    "soap_pipeline_ec_use_for_session",
    "should_route_session_to_monolith_step1",
    "skip_legacy_soap_rewriters",
    "run_pipeline_ec",
    "apply_pipeline_ec_to_soap",
    "synthesize_soap_from_normalized",
    "synthesize_descrizione_sintomi",
    "synthesize_narrativa_pulito",
    "compile_soap_from_extract",
    "compile_descrizione_sintomi",
]
