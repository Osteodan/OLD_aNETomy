# -*- coding: utf-8 -*-
"""
Gerarchia di urgenza nel Piano (P): esami stratificati per rischio clinico.
Mantiene compatibilità con `esami_consigliati` (lista piatta) per record legacy.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

LIVELLO_RED_FLAG = 1
LIVELLO_DIAGNOSTICA = 2
LIVELLO_MONITORAGGIO = 3

LIVELLI_URGENZA_LABELS: Dict[int, str] = {
    LIVELLO_RED_FLAG: "Livello 1 — Red flag / urgenza (es. imaging vascolare/coronarico, rischio vitale)",
    LIVELLO_DIAGNOSTICA: "Livello 2 — Diagnostica differenziale / percorso terapeutico strutturato (es. TC, RM)",
    LIVELLO_MONITORAGGIO: "Livello 3 — Monitoraggio / esami di routine o specialistici non urgenti",
}


def _parse_livello(raw: Any) -> Optional[int]:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    if n in (LIVELLO_RED_FLAG, LIVELLO_DIAGNOSTICA, LIVELLO_MONITORAGGIO):
        return n
    return None


def _voce_item(item: Any) -> Optional[str]:
    if isinstance(item, str) and item.strip():
        return item.strip()
    if isinstance(item, dict):
        v = item.get("voce") or item.get("testo") or item.get("esame")
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def esami_stratificati_da_plan(plan: Any) -> List[Dict[str, Any]]:
    """Restituisce lista canonica `{livello, voce}` dal campo plan."""
    if not isinstance(plan, dict):
        return []
    raw = plan.get("esami_stratificati")
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for row in raw:
        if isinstance(row, dict):
            lv = _parse_livello(row.get("livello"))
            voce = _voce_item(row)
            if lv is not None and voce:
                out.append({"livello": lv, "voce": voce})
        elif isinstance(row, str) and row.strip():
            out.append({"livello": LIVELLO_MONITORAGGIO, "voce": row.strip()})
    return out


def normalizza_plan_esami(plan: Dict[str, Any]) -> Dict[str, Any]:
    """
    - Se esiste solo `esami_consigliati` (legacy), propaga in `esami_stratificati` come Livello 3
      (conservativo: meglio sotto-stimare urgenza che inventarla).
    - Se esiste `esami_stratificati`, rigenera `esami_consigliati` nell'ordine L1 → L2 → L3.
    """
    if not isinstance(plan, dict):
        return {}
    strat = esami_stratificati_da_plan(plan)
    flat_in = plan.get("esami_consigliati")
    flat_list: List[str] = []
    if isinstance(flat_in, list):
        flat_list = [str(x).strip() for x in flat_in if str(x).strip()]
    elif isinstance(flat_in, str) and flat_in.strip():
        flat_list = [flat_in.strip()]

    if not strat and flat_list:
        strat = [
            {"livello": LIVELLO_MONITORAGGIO, "voce": v}
            for v in flat_list
        ]
        plan["esami_stratificati"] = strat
    elif strat:
        plan["esami_stratificati"] = strat
        ordered: List[str] = []
        seen: set[str] = set()
        for lv in (LIVELLO_RED_FLAG, LIVELLO_DIAGNOSTICA, LIVELLO_MONITORAGGIO):
            for row in strat:
                if row.get("livello") == lv:
                    v = str(row.get("voce") or "").strip()
                    if v and v.lower() not in seen:
                        seen.add(v.lower())
                        ordered.append(v)
        plan["esami_consigliati"] = ordered
    return plan


def parti_esami_stratificati_per_ui(plan: Dict[str, Any]) -> Tuple[str, str, str]:
    """Tre blocchi di testo per form UI (dopo normalizzazione)."""
    normalizza_plan_esami(plan)
    strat = esami_stratificati_da_plan(plan)
    l1: List[str] = []
    l2: List[str] = []
    l3: List[str] = []
    for row in strat:
        lv = row.get("livello")
        v = str(row.get("voce") or "").strip()
        if not v:
            continue
        if lv == LIVELLO_RED_FLAG:
            l1.append(v)
        elif lv == LIVELLO_DIAGNOSTICA:
            l2.append(v)
        else:
            l3.append(v)
    return ("\n".join(l1), "\n".join(l2), "\n".join(l3))


def aggiorna_plan_da_tre_colonne_testo(
    plan: Dict[str, Any], testo_l1: str, testo_l2: str, testo_l3: str
) -> Dict[str, Any]:
    """Ricostruisce `esami_stratificati` e `esami_consigliati` dai tre textarea."""
    if not isinstance(plan, dict):
        plan = {}
    strat: List[Dict[str, Any]] = []
    for line in (testo_l1 or "").splitlines():
        s = line.strip()
        if s:
            strat.append({"livello": LIVELLO_RED_FLAG, "voce": s})
    for line in (testo_l2 or "").splitlines():
        s = line.strip()
        if s:
            strat.append({"livello": LIVELLO_DIAGNOSTICA, "voce": s})
    for line in (testo_l3 or "").splitlines():
        s = line.strip()
        if s:
            strat.append({"livello": LIVELLO_MONITORAGGIO, "voce": s})
    plan["esami_stratificati"] = strat
    normalizza_plan_esami(plan)
    return plan


def testo_completo_soap_per_flags(soap: Any) -> str:
    """Concatena S (sintomi + storia) per euristiche anamnestiche."""
    if not isinstance(soap, dict):
        return ""
    parts: List[str] = []
    sub = soap.get("subjective")
    if isinstance(sub, str):
        parts.append(sub)
    elif isinstance(sub, dict):
        for key in ("descrizione_sintomi", "storia_clinica"):
            v = sub.get(key)
            if isinstance(v, str) and v.strip():
                parts.append(v)
    return " \n ".join(parts)
