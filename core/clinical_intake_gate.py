"""Rileva se manca la scheda clinica iniziale (oltre al solo codice da Anagrafica)."""

from __future__ import annotations

from typing import Any, Mapping, Optional


def _consenso_ok(val: Any) -> bool:
    return val in (1, "1", True)


def _sintetico_ok(val: Any) -> bool:
    return val in (1, "1", True)


def paziente_dati_sintetici(paziente: Optional[Mapping[str, Any]]) -> bool:
    """True se il record è marcato come dati inventati / esercitazione."""
    if not paziente:
        return False
    return _sintetico_ok(paziente.get("dati_sintetici"))


def puo_operare_su_paziente_senza_docs_completi(
    *,
    user_fase_progetto: str,
    user_status_legale: Optional[str],
    paziente: Optional[Mapping[str, Any]],
) -> bool:
    """
    True se si può usare Clinica/AI sul paziente anche senza docs F2 Approved.
    Caso previsto: account Fase 2 + paziente dati inventati (esercitazione).
    """
    fase = (user_fase_progetto or "").strip()
    if fase != "Fase 2":
        return False
    if (user_status_legale or "").strip() == "Approved":
        return True
    return paziente_dati_sintetici(paziente)


def dati_clinici_iniziali_incompleti(
    paziente: Optional[Mapping[str, Any]],
    *,
    user_fase_progetto: str,
) -> bool:
    """
    True se il record è ancora uno stub clinico (nessun parametro né nota) o,
    in Fase 2 su partecipante reale, manca il consenso informato.
    I casi con ``dati_sintetici`` (esercitazione) non richiedono consenso.
    """
    if not paziente:
        return False

    if (
        user_fase_progetto == "Fase 2"
        and not _sintetico_ok(paziente.get("dati_sintetici"))
        and not _consenso_ok(paziente.get("consenso_informato"))
    ):
        return True

    eta = paziente.get("eta")
    sesso = paziente.get("sesso")
    peso = paziente.get("peso")
    altezza = paziente.get("altezza")
    note = (paziente.get("note") or "").strip()

    if eta is None and not sesso and peso is None and altezza is None and not note:
        return True

    return False
