from __future__ import annotations

import json

from reingegnerizzazione_v2.ui.soap_normalization import normalizza_soap_data


def normalize_analisi_soap_field(*, analisi: dict) -> dict:
    """
    Normalizza `analisi['analisi_soap']` (o fallback `soap_analysis`) a dict coerente.

    - Se il campo è JSON string → parse
    - Se è assente/non valido → {}
    - Normalizza `subjective/objective/assessment/plan` a dict (tollerante)
    """

    out = dict(analisi or {})
    soap_data = out.get("analisi_soap") or out.get("soap_analysis", {})
    if isinstance(soap_data, str):
        try:
            soap_data = json.loads(soap_data)
        except Exception:
            soap_data = {}
    if not isinstance(soap_data, dict):
        soap_data = {}
    out["analisi_soap"] = normalizza_soap_data(soap_data)
    return out

