# -*- coding: utf-8 -*-
"""
Costruzione SOAP unificata (SOAP-BUILD v2).

Punto di ingresso canonico per criteri, classificazione colloquio, validazione
e pipeline di finalizzazione pre-persistenza.

Vedi ``core.soap_build.contract`` per i criteri generali (BUILD-*).
"""

from core.soap_build.classify import ColloquioBuildMode, classify_colloquio_build
from core.soap_build.contract import (
    BUILD_GENERAL_CRITERIA,
    BUILD_PIPELINE_PHASES,
    SOAP_BUILD_RULES,
    section_contract,
)
from core.soap_build.context import SoapBuildContext, SoapBuildResult
from core.soap_build.orchestrator import (
    apply_soap_build_after_analysis,
    finalize_soap_for_persist,
)
from core.soap_build.validate import validate_soap_build

__all__ = [
    "BUILD_GENERAL_CRITERIA",
    "BUILD_PIPELINE_PHASES",
    "ColloquioBuildMode",
    "SOAP_BUILD_RULES",
    "SoapBuildContext",
    "SoapBuildResult",
    "apply_soap_build_after_analysis",
    "classify_colloquio_build",
    "finalize_soap_for_persist",
    "section_contract",
    "validate_soap_build",
]
