from __future__ import annotations

import json

from reingegnerizzazione_v2.ui.date_formatting import ymd_or_default, ymd_to_ddmmyyyy
from reingegnerizzazione_v2.ui.assessment_extractors import (
    estrai_phs_legacy_fallback,
    estrai_priorita_clinica_display,
)


def build_righe_lista_analisi(analisi_list) -> list[dict]:
    """
    Prepara i dati per la UI legacy "Tutte le Analisi" (lista completa).

    Restituisce righe in ordine identico a `analisi_list` in input, con campi:
    - analisi_id
    - is_ultima (prima riga)
    - data_analisi (YYYY-MM-DD o 'N/D') — quando è stata eseguita/salvata l'analisi
    - data_colloquio (YYYY-MM-DD o 'N/D') — data della seduta
    - data_colloquio_display / data_analisi_display (DD/MM/YYYY)
    - phs_display (es. '7.5' o 'N/D')
    - priorita_display (es. 'Alta' o 'N/D')
    """

    out: list[dict] = []
    for i, analisi in enumerate(analisi_list or []):
        data_analisi_raw = analisi.get("data_analisi")
        data_colloquio_raw = analisi.get("data_colloquio")
        data_analisi = ymd_or_default(data_analisi_raw, default="N/D")
        data_colloquio = ymd_or_default(data_colloquio_raw, default="N/D")

        soap_data = analisi.get("analisi_soap", {})
        if isinstance(soap_data, str):
            try:
                soap = json.loads(soap_data)
            except Exception:
                soap = {}
        else:
            soap = soap_data if isinstance(soap_data, dict) else {}

        assessment = soap.get("assessment", {})
        if isinstance(assessment, str):
            try:
                assessment = json.loads(assessment)
            except (json.JSONDecodeError, TypeError):
                assessment = {}
        elif not isinstance(assessment, dict):
            assessment = {}

        phs = estrai_phs_legacy_fallback(assessment)
        priorita = estrai_priorita_clinica_display(assessment)

        out.append(
            {
                "analisi_id": analisi.get("id"),
                "colloquio_id": analisi.get("colloquio_id"),
                "is_ultima": i == 0,
                "data_analisi": data_analisi,
                "data_colloquio": data_colloquio,
                "data_analisi_display": ymd_to_ddmmyyyy(data_analisi_raw, default="N/D"),
                "data_colloquio_display": ymd_to_ddmmyyyy(data_colloquio_raw, default="N/D"),
                "phs_display": phs,
                "priorita_display": priorita,
            }
        )
    return out
