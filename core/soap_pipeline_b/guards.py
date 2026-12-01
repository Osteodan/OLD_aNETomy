# -*- coding: utf-8 -*-
"""Flag e guardie anti-conflitto con i rewriter legacy di S."""

from __future__ import annotations

from typing import Any, Optional


def soap_pipeline_b_enabled() -> bool:
    try:
        from core.config import Config

        if bool(getattr(Config, "SOAP_S_FROM_PIPELINE_B", True)):
            return True
        return bool(getattr(Config, "SOAP_PIPELINE_B_ENABLED", False))
    except Exception:
        return False


def skip_s_postwriters(soap: Optional[Any] = None) -> bool:
    """
    True: non eseguire sync pulito / coverage append / reconcile opener /
    finalizza/organizza/ordine-grezzo / gate su ``descrizione_sintomi``.

    Attivo se Pipeline B è il canone di sistema, oppure se la SOAP è già
    marcata come prodotta/bloccata da B.
    """
    if soap_pipeline_b_enabled():
        return True
    if isinstance(soap, dict) and (
        soap.get("_soap_pipeline_b")
        or soap.get("_soap_lock_operatore_sintomi")
        or soap.get("_s_prose_locked")
        or soap.get("_soap_section_polish_motivo_locked")
    ):
        return True
    return False


def pipeline_b_max_retry() -> int:
    try:
        from core.config import Config

        return max(0, int(getattr(Config, "SOAP_PIPELINE_B_MAX_RETRY", 2)))
    except Exception:
        return 2
