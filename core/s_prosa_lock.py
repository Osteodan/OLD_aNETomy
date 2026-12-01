# -*- coding: utf-8 -*-
"""
Write-lock su ``subjective.descrizione_sintomi``.

Unico produttore automatico ammesso della prosa S: Pipeline B
(``core.soap_pipeline_b`` via ``set_descrizione_sintomi``).
Edit esplicito operatore ammesso. Tutti gli altri rewriter devono:

- correggere l'inventario a monte, oppure
- essere no-op se ``s_prosa_locked(soap)``.
"""

from __future__ import annotations

from typing import Any, Optional

# Moduli autorizzati ad assegnare descrizione_sintomi (whitelist architetturale).
# Aggiornare il test ``tests/test_s_prosa_writer_whitelist.py`` in parallelo.
S_PROSA_WRITER_WHITELIST = frozenset(
    {
        "core.soap_pipeline_b",
        # Edit esplicito operatore (UI) — non rewriter automatici
        "core.soap_build.copia_operatore",
        # Dettatura terapista → cartella (resoconto_clinico)
        "core.resoconto_clinico",
    }
)

S_PROSA_WRITER_PRIMARY = "core.soap_pipeline_b"
# Alias storico (test / call-site che ancora nominano COMPOSE)
S_PROSA_WRITER_COMPOSE = S_PROSA_WRITER_PRIMARY


def soap_v1_lock_enabled() -> bool:
    """True se Approccio A (SOAP v1 locked) è attivo via config/env."""
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_V1_LOCK_ENABLED", False))
    except Exception:
        import os

        raw = os.getenv("ANETOMY_SOAP_V1_LOCK", "1").strip().lower()
        return raw not in ("0", "false", "no", "off")


def soap_v1_locked(soap: Optional[Any] = None) -> bool:
    """
    Approccio A: SOAP Gemini browser = documento v1.

    True → non riscrivere ``descrizione_sintomi`` né ``storia_clinica``
    (né depura export / sync Step1→S). Solo se browser_grezzo + flag V1.
    """
    if not isinstance(soap, dict):
        return False
    if not soap.get("_soap_browser_grezzo"):
        return False
    return soap_v1_lock_enabled()


def s_prosa_locked(soap: Optional[Any] = None) -> bool:
    """
    True → non riscrivere ``descrizione_sintomi`` (prosa già owned).

    Locked se: Pipeline B / compose hash, lock EC/B, flag esplicito, o lock operatore.
    """
    if not isinstance(soap, dict):
        return False
    if soap.get("_s_compose_force"):
        return False
    if soap.get("_s_prose_locked"):
        return True
    # browser_grezzo: prosa S owned dal COMPITO LLM — no rewriter elenco-domini/PDF
    if soap.get("_soap_browser_grezzo"):
        return True
    if soap.get("_s_compose_hash") or soap.get("_s_da_compose_stabile"):
        return True
    if soap.get("_soap_lock_operatore_sintomi") or soap.get("_operator_lock_sintomi"):
        return True
    try:
        from core.soap_pipeline_ec.guards import soap_has_ec_or_b_lock

        if soap_has_ec_or_b_lock(soap):
            return True
    except Exception:
        pass
    return False


def lock_s_prosa(soap: dict) -> None:
    """Marca la prosa S come owned da Pipeline B."""
    if isinstance(soap, dict):
        soap["_s_prose_locked"] = True


def unlock_s_prosa_for_recompose(soap: dict) -> None:
    """Solo per rigenerazione forzata del writer autorizzato (Pipeline B)."""
    if isinstance(soap, dict):
        soap.pop("_s_prose_locked", None)
        soap["_s_compose_force"] = True


def set_descrizione_sintomi(
    soap: dict,
    text: str,
    *,
    writer: str,
    force: bool = False,
) -> bool:
    """
    Unico setter controllato di ``subjective.descrizione_sintomi``.

    Ritorna True se ha scritto. No-op se locked e writer non in whitelist,
    salvo ``force`` (Pipeline B / operatore).
    """
    if not isinstance(soap, dict):
        return False
    w = str(writer or "").strip()
    if w not in S_PROSA_WRITER_WHITELIST and not force:
        return False
    if s_prosa_locked(soap) and w != S_PROSA_WRITER_PRIMARY and not force:
        if w != "core.soap_build.copia_operatore" and w != "core.resoconto_clinico":
            return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    sub["descrizione_sintomi"] = str(text or "").strip()
    if w == S_PROSA_WRITER_PRIMARY:
        lock_s_prosa(soap)
        soap.pop("_s_compose_force", None)
    return True
