# -*- coding: utf-8 -*-
"""Feedback esplicito per aggiunta manuale codici (gate S/O, dedup stem/distretto)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple


def diagnostica_aggiunta_codice(
    analisi_model,
    codici_esistenti,
    nuovo: dict,
    *,
    paziente_id=None,
    colloquio_id=None,
    soap=None,
) -> Dict[str, Any]:
    """Wrapper testabile attorno a ``AnalisiModel.diagnostica_aggiunta_codice``."""
    if analisi_model is None or not hasattr(analisi_model, "diagnostica_aggiunta_codice"):
        return {"ok": True, "motivo": "", "codice_motivo": "ok", "n_prima": 0, "n_dopo": 0}
    return analisi_model.diagnostica_aggiunta_codice(
        codici_esistenti,
        nuovo,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        soap=soap,
    )


def titolo_feedback_aggiunta(esito: dict) -> str:
    """Titolo breve per banner UI."""
    code = str(esito.get("codice_motivo") or "").strip()
    return {
        "gate_so": "Aggiunta bloccata — manca evidenza in S/O",
        "dedup_stem": "Codice già presente",
        "dedup_distretto": "Distretto già coperto da un'altra voce",
        "invalido": "Voce non valida",
    }.get(code, "Aggiunta non consentita")


def messaggio_feedback_aggiunta(esito: dict) -> str:
    return str(esito.get("motivo") or titolo_feedback_aggiunta(esito)).strip()


def aggiunta_consentita(
    analisi_model,
    codici_esistenti,
    nuovo: dict,
    *,
    paziente_id=None,
    colloquio_id=None,
    soap=None,
) -> Tuple[bool, str, Optional[dict]]:
    """(ok, messaggio_it, esito_completo)."""
    esito = diagnostica_aggiunta_codice(
        analisi_model,
        codici_esistenti,
        nuovo,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        soap=soap,
    )
    if esito.get("ok"):
        return True, "", esito
    return False, messaggio_feedback_aggiunta(esito), esito
