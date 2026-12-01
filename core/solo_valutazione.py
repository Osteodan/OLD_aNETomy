# -*- coding: utf-8 -*-
"""
Modalità operativa «Solo Valutazione» (scheda Prescrizione).

Ortogonale a ``TipoSedutaPercorso``: il profilo dice *dove sei nel percorso*
(es. Inquadramento); questo flag dice *cosa produrre oggi* — assemblaggio
scheda prescrittiva da Step 1 + catalogo terapie, senza Step 2 ICD/DS completo.

Il paziente resta in memoria per follow-up e analisi evolutive successive.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

FLAG_SOLO_VALUTAZIONE = "_flag_solo_valutazione"
KEY_JSON_SOLO_VALUTAZIONE = "solo_valutazione"


def is_solo_valutazione(*sources: Any) -> bool:
    """True se almeno una fonte (SOAP, pending, profilo JSON, kwargs) ha il flag."""
    for src in sources:
        if src is True:
            return True
        if isinstance(src, dict):
            if src.get(FLAG_SOLO_VALUTAZIONE) is True:
                return True
            if src.get(KEY_JSON_SOLO_VALUTAZIONE) is True:
                return True
            if str(src.get(KEY_JSON_SOLO_VALUTAZIONE) or "").strip().lower() in (
                "1",
                "true",
                "yes",
                "si",
                "sì",
            ):
                return True
        elif isinstance(src, str) and src.strip():
            try:
                import json

                o = json.loads(src)
                if isinstance(o, dict) and is_solo_valutazione(o):
                    return True
            except Exception:
                pass
    return False


def set_flag_solo_valutazione(soap: Optional[Dict[str, Any]], enabled: bool) -> Dict[str, Any]:
    soap = dict(soap) if isinstance(soap, dict) else {}
    if enabled:
        soap[FLAG_SOLO_VALUTAZIONE] = True
    else:
        soap.pop(FLAG_SOLO_VALUTAZIONE, None)
    return soap


def assembla_soap_solo_valutazione(
    soap: Optional[Dict[str, Any]],
    trascrizione: str = "",
) -> Dict[str, Any]:
    """
    Step 2 dedicato: SOAP da Step 1 + Prescrizione forzata + indicazioni da P.

    Non inventa terapie: mappa solo indicazioni esplicite (catalogo / alias).
    """
    soap = dict(soap) if isinstance(soap, dict) else {}
    soap = set_flag_solo_valutazione(soap, True)
    plan = soap.get("plan")
    if not isinstance(plan, dict):
        plan = {}
        soap["plan"] = plan
    plan[FLAG_SOLO_VALUTAZIONE] = True

    tx = (trascrizione or "").strip()
    if tx:
        soap["_trascrizione_riferimento"] = tx
        plan["_trascrizione_riferimento"] = tx

    try:
        from core.prescrizione_fisioterapica import (
            applica_prescrizione_a_plan,
            compone_indicazioni_per_terapista,
            note_libere_indicazioni,
        )

        applica_prescrizione_a_plan(plan, trascrizione=tx, solo_se_vuoto=False)
        # Non sovrascrivere note libere già scritte: solo assicurarsi che il
        # compose in PDF/UI le unisca agli interventi P.
        if not note_libere_indicazioni(plan):
            # Seed vuoto esplicito: le indicazioni restano da P in compose
            plan.setdefault("indicazioni_terapista", None)
        # Meta per UI / debug
        plan["_solo_valutazione_assemblata"] = True
        # Preview UI: priorità CF se presenti; PDF collega le omette di default
        _preview = compone_indicazioni_per_terapista(plan, include_priorita_ai=True)
        if _preview:
            plan["_indicazioni_preview"] = _preview
    except Exception:
        pass

    soap["plan"] = plan
    soap["_modalita_analisi"] = "solo_valutazione"
    return soap
