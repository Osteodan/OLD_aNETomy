# -*- coding: utf-8 -*-
"""Flag canone Extract→Compile e blocco rewriter legacy su S/A."""

from __future__ import annotations

from typing import Any, Optional


def should_route_session_to_monolith_step1(
    *,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[dict] = None,
    analisi_model: Any = None,
    db: Any = None,
    contesto_label: str = "",
) -> bool:
    """
    Follow-up / evolutiva → Step1 monolith + LTR-1 (non EC-only).

    True se seduta evolutiva, analisi precedente nel DB, o Step1 già marcato evolutiva.
    """
    try:
        from core.step1_longitudinale import (
            ha_analisi_precedente,
            is_seduta_evolutiva,
        )

        if is_seduta_evolutiva(step1_parsed):
            return True
        label = (contesto_label or "").strip().lower()
        if label in ("evolutiva", "follow_up", "follow-up"):
            return True
        if ha_analisi_precedente(
            db=db,
            analisi_model=analisi_model,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        ):
            return True
    except Exception:
        pass
    return False


def soap_pipeline_ec_use_for_session(
    *,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[dict] = None,
    analisi_model: Any = None,
    db: Any = None,
    contesto_label: str = "",
) -> bool:
    """True → Extract→Compile EC (prima visita). False → monolith Step1 + LTR-1."""
    if not soap_pipeline_ec_enabled():
        return False
    return not should_route_session_to_monolith_step1(
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        step1_parsed=step1_parsed,
        analisi_model=analisi_model,
        db=db,
        contesto_label=contesto_label,
    )


def soap_pipeline_ec_enabled() -> bool:
    """Canone Extract→Compile→Codifica→Smart. Default ON."""
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_PIPELINE_EC_ENABLED", True))
    except Exception:
        return True


def soap_has_ec_or_b_lock(soap: Optional[Any]) -> bool:
    """True se la SOAP è già compilata/lockata da EC o B."""
    if not isinstance(soap, dict):
        return False
    return bool(
        soap.get("_soap_pipeline_ec")
        or soap.get("_soap_lock_ec")
        or soap.get("_soap_pipeline_b")
        or soap.get("_soap_lock_operatore_sintomi")
    )


def skip_legacy_soap_rewriters(soap: Optional[Any] = None) -> bool:
    """
    True: non eseguire rewriter **distruttivi** su S (coverage append, reconcile opener,
    merge narrativa light, Contesto→S, sync anti-shrink multiplo).

    La prosa ``descrizione_sintomi`` è owned da Pipeline B; ``soap_s_compose`` non la scrive.

    - Se ``soap`` è passato: True se prosa S locked (B/EC/operatore) —
      un solo predicato, non uno zoo di flag indipendenti.
    - Se ``soap`` è None: True quando il canone EC (o B) è attivo a livello sistema
      (usato dai call-site che non hanno ancora la SOAP).
    """
    if soap is not None:
        try:
            from core.s_prosa_lock import s_prosa_locked

            if s_prosa_locked(soap):
                return True
        except Exception:
            pass
        return soap_has_ec_or_b_lock(soap)
    if soap_pipeline_ec_enabled():
        return True
    try:
        from core.config import Config

        if bool(getattr(Config, "SOAP_S_FROM_PIPELINE_B", True)) or bool(
            getattr(Config, "SOAP_PIPELINE_B_ENABLED", False)
        ):
            return True
    except Exception:
        pass
    return False


def skip_legacy_s_overwrite_rewriters(soap: Optional[Any] = None) -> bool:
    """Alias esplicito: passaggi che possono sostituire S già composta."""
    return skip_legacy_soap_rewriters(soap)


def should_run_stable_s_compose(soap: Optional[Any] = None) -> bool:
    """
    True → eseguire ``finalizza_s_ec_safe`` (scrub APR/fattori / fidelity).

    Non implica più scrittura di ``descrizione_sintomi`` (canone Pipeline B).
    """
    if isinstance(soap, dict) and (
        soap.get("_s_compose_hash")
        or soap.get("_s_prose_locked")
        or soap.get("_soap_pipeline_b")
    ):
        return True
    try:
        from core.soap_pipeline_b.guards import soap_pipeline_b_enabled

        if soap_pipeline_b_enabled():
            return True
    except Exception:
        pass
    if soap_pipeline_ec_enabled():
        return True
    return soap_has_ec_or_b_lock(soap)
