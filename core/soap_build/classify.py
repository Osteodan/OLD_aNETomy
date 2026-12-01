# -*- coding: utf-8 -*-
"""Classificazione archetype colloquio per routing costruzione SOAP."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, Optional


class ColloquioBuildMode(str, Enum):
    """Modalità di costruzione — determina fonti ammesse per sezione."""

    PRIMO_COLLOQUIO = "primo_colloquio"
    SEDUTA_LIVE = "seduta_live"
    SEDUTA_EVOLUTIVA = "seduta_evolutiva"
    REFERTO_INTEGRATO = "referto_integrato"
    COPIA_OPERATORE = "copia_operatore"
    RESOCONTO_CLINICO = "resoconto_clinico"


def _estratto_ha_reperti_seduta(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return False
    rep = estr.get("reperti_obiettivi_terapista") or []
    return bool([x for x in rep if str(x).strip()])


def _estratto_referto_flag(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict) and estr.get("_referto_operatore_sintomi"):
        return True
    return bool(step1_parsed.get("_bootstrap_referto_operatore"))


def classify_colloquio_build(
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    has_previous_analisi: bool = False,
    is_primo_colloquio: bool = False,
) -> ColloquioBuildMode:
    """
    Classifica il colloquio prima della compilazione SOAP.

    Priorità: referto integrato > copia operatore > resoconto clinico >
    primo > evolutiva > live.
    """
    text = (transcript or "").strip()
    if text:
        try:
            from core.colloquio_referto_sintomi import sembra_colloquio_referto_integrato

            if sembra_colloquio_referto_integrato(text):
                return ColloquioBuildMode.REFERTO_INTEGRATO
        except Exception:
            pass
        try:
            from core.soap_build.copia_operatore import sembra_copia_operatore

            if sembra_copia_operatore(text):
                return ColloquioBuildMode.COPIA_OPERATORE
        except Exception:
            pass
        try:
            from core.resoconto_clinico import deve_usare_resoconto_clinico

            if deve_usare_resoconto_clinico(text, step1_parsed=step1_parsed):
                return ColloquioBuildMode.RESOCONTO_CLINICO
        except Exception:
            pass

    if _estratto_referto_flag(step1_parsed):
        return ColloquioBuildMode.REFERTO_INTEGRATO

    if isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict) and estr.get("_copia_operatore"):
            return ColloquioBuildMode.COPIA_OPERATORE
        if step1_parsed.get("_copia_operatore_bootstrap"):
            return ColloquioBuildMode.COPIA_OPERATORE
        if step1_parsed.get("_forza_non_resoconto"):
            pass
        elif step1_parsed.get("_forza_resoconto_clinico"):
            return ColloquioBuildMode.RESOCONTO_CLINICO
        elif estr.get("_resoconto_clinico") if isinstance(estr, dict) else False:
            return ColloquioBuildMode.RESOCONTO_CLINICO
        elif step1_parsed.get("_bootstrap_resoconto_clinico"):
            return ColloquioBuildMode.RESOCONTO_CLINICO

    if is_primo_colloquio or not has_previous_analisi:
        return ColloquioBuildMode.PRIMO_COLLOQUIO

    if has_previous_analisi:
        if _estratto_ha_reperti_seduta(step1_parsed):
            return ColloquioBuildMode.SEDUTA_EVOLUTIVA
        # Evolutiva follow-up senza reperti in seduta (es. solo referto già gestito sopra)
        return ColloquioBuildMode.SEDUTA_EVOLUTIVA

    return ColloquioBuildMode.SEDUTA_LIVE
