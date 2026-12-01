# -*- coding: utf-8 -*-
"""Post-Gemini light: tieni il corpo SOAP come ACTIVE (meno rewrite dopo Gemini)."""

from __future__ import annotations

from typing import Any, Dict


def soap_post_gemini_light_enabled() -> bool:
    """
    Default ON: stile ACTIVE — grezzo→Gemini, ritocchi post minimi.

    Disattiva (pipeline 2.1 pesante): ANETOMY_SOAP_POST_GEMINI_LIGHT=0
    """
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_POST_GEMINI_LIGHT", True))
    except Exception:
        return True


def gemini_s_piu_ricca_del_pulito(soap: Dict[str, Any], pulito_sintomi: str) -> bool:
    """True se descrizione_sintomi Gemini è già più densa del blocco Sintomi dal pulito."""
    sub = soap.get("subjective") if isinstance(soap, dict) else None
    if not isinstance(sub, dict):
        return False
    gem = str(sub.get("descrizione_sintomi") or "").strip()
    pul = str(pulito_sintomi or "").strip()
    if not gem:
        return False
    if not pul:
        return True
    # Margine: non sostituire se Gemini ha almeno ~80% della lunghezza del pulito
    # o è già prosa lunga (ACTIVE ~800+).
    if len(gem) >= 280 and len(gem) >= int(0.75 * len(pul)):
        return True
    if len(gem) > len(pul):
        return True
    return False
