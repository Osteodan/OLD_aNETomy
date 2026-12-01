# -*- coding: utf-8 -*-
"""
Metriche **offline** per valutare se un elenco `codici_icd` copre i sintomi lato **S**
rispetto ai `problemi_clinici` **attuali** (tipo problema `attuale`).

Usate da test e dallo script `tools/eval_verifica_sintomi_ab.py` (confronto prima/dopo 2ª passata).
"""
from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple

_FONTI_S = frozenset({"sintomi_anamnesi", "icf_paziente"})


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def _problemi_attuali_pn(soap: Dict[str, Any]) -> Tuple[Set[Any], int]:
    """(`problema_n` con tipo attuale`, conteggio totale problemi con n)."""
    attuali: Set[Any] = set()
    tot = 0
    ass = soap.get("assessment")
    if isinstance(ass, str):
        import json

        try:
            ass = json.loads(ass)
        except Exception:
            ass = {}
    if not isinstance(ass, dict):
        return attuali, 0
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return attuali, 0
    for p in pc:
        if not isinstance(p, dict):
            continue
        n = p.get("problema_n")
        if n is None:
            continue
        tot += 1
        if _norm(p.get("tipo")) == "attuale":
            attuali.add(n)
    return attuali, tot


def coverage_sintomi_motivo_seduta(soap: Dict[str, Any], codici: List[Any]) -> Dict[str, Any]:
    """
    Ritorna statistiche riproducibili:

    - ``n_problemi_motivo_seduta``: problemi con tipo ``attuale``
    - ``n_motivo_con_almeno_un_codice_S``: tra quelli, quanti hanno ≥1 riga codice con stesso ``problema_n``
      e ``fonte_codifica`` ∈ {sintomi_anamnesi, icf_paziente}
    - ``ratio_copertura_motivo_S``: rapporto 0..1
    - ``n_righe_codici_S_motivo``: righe codice S legate a un problema attuale
    """
    attuali, _tot_pn = _problemi_attuali_pn(soap if isinstance(soap, dict) else {})
    if not isinstance(codici, list):
        codici = []
    righe_s_motivo = 0
    pn_ha_s: Set[Any] = set()
    for c in codici:
        if not isinstance(c, dict):
            continue
        fc = _norm(c.get("fonte_codifica"))
        if fc not in _FONTI_S:
            continue
        pn = c.get("problema_n")
        if pn not in attuali:
            continue
        righe_s_motivo += 1
        pn_ha_s.add(pn)
    n_motivo = len(attuali)
    covered = len(pn_ha_s & attuali)
    ratio = (covered / n_motivo) if n_motivo else 1.0
    return {
        "n_problemi_motivo_seduta": n_motivo,
        "n_motivo_con_almeno_un_codice_S": covered,
        "ratio_copertura_motivo_S": round(ratio, 4),
        "n_righe_codici_S_motivo": righe_s_motivo,
    }


def confronta_coverage(prima: Dict[str, Any], dopo: Dict[str, Any]) -> Dict[str, Any]:
    """Delta tra due report ``coverage_sintomi_motivo_seduta``."""
    r0 = float(prima.get("ratio_copertura_motivo_S") or 0)
    r1 = float(dopo.get("ratio_copertura_motivo_S") or 0)
    n0 = int(prima.get("n_righe_codici_S_motivo") or 0)
    n1 = int(dopo.get("n_righe_codici_S_motivo") or 0)
    return {
        "delta_ratio": round(r1 - r0, 4),
        "delta_righe_S": n1 - n0,
        "migliora_copertura": (r1 > r0) or (r1 == r0 and n1 > n0),
    }
