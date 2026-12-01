# -*- coding: utf-8 -*-
"""
Blocchi UI per Codici & VAS (standard ICD/ICF).

Separa le voci in tre aree cliniche (regole: ``core.codici_distribuzione_regole``),
allineate agli **strati ospedalieri** (``core.strati_clinici``):
  P1 HPI/SOCRATES · P2 anamnesi · P3 esame O.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.codici_ambito_clinico import (
    AMBITO_COSTANTE,
    AMBITO_DINAMICO,
    AMBITO_VALUTAZIONE_O,
    classifica_ambito_codice_soap,
    partiziona_codici_soap,
)

PairIdx = Tuple[int, dict]


def _blocchi_meta() -> Tuple[Dict[str, str], ...]:
    try:
        from core.strati_clinici import meta_blocco_codici_ui

        return meta_blocco_codici_ui()
    except Exception:
        return (
            {
                "ambito": AMBITO_DINAMICO,
                "scope_key": "motivo_seduta",
                "titolo": "P1 — Motivo e sintomi attuali (HPI / SOCRATES)",
                "caption": (
                    "Sintomi odierni riferiti dal paziente (sede + carattere). "
                    "VAS/check-in usano solo queste voci."
                ),
            },
            {
                "ambito": AMBITO_COSTANTE,
                "scope_key": "baseline_cronica",
                "titolo": "P2 — Anamnesi (traumi · chirurgia · croniche · farmaci)",
                "caption": (
                    "Pregresso stabile da Storia clinica. Contribuisce al SCC, non al VAS medio."
                ),
            },
            {
                "ambito": AMBITO_VALUTAZIONE_O,
                "scope_key": "valutazione_o",
                "titolo": "P3 — Esame (reperti terapista)",
                "caption": (
                    "ICF da esame/DS: non attribuire al paziente come «riferisce»."
                ),
            },
        )


BLOCCHI_CODICI_UI_STANDARD: Tuple[Dict[str, str], ...] = _blocchi_meta()

_SCOPE_TO_AMBITO: Dict[str, str] = {
    b["scope_key"]: b["ambito"] for b in BLOCCHI_CODICI_UI_STANDARD
}


def problemi_by_n(problemi_clinici: List[Any]) -> Dict[Any, dict]:
    return {
        p.get("problema_n"): p
        for p in (problemi_clinici or [])
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def pairs_per_ambito(
    pairs: List[PairIdx],
    problemi_clinici: List[Any],
) -> Dict[str, List[PairIdx]]:
    """Raggruppa `(global_idx, codice)` per ambito clinico."""
    pb = problemi_by_n(problemi_clinici)
    out: Dict[str, List[PairIdx]] = {
        AMBITO_DINAMICO: [],
        AMBITO_COSTANTE: [],
        AMBITO_VALUTAZIONE_O: [],
    }
    for gi, codice in pairs:
        if not isinstance(codice, dict):
            continue
        amb = classifica_ambito_codice_soap(codice, pb)
        out.setdefault(amb, []).append((gi, codice))
    return out


def blocchi_da_renderizzare(
    pairs: List[PairIdx],
    problemi_clinici: List[Any],
    *,
    scope: str = "all",
) -> List[Tuple[Dict[str, str], List[PairIdx]]]:
    """
    Restituisce [(meta_blocco, pairs), …] nell'ordine P1 → P2 → P3.
    Con scope diverso da ``all`` mostra un solo blocco coerente col filtro sidebar.
    """
    # Ricarica meta (testi strati) a ogni render: evita cache stale su hot-reload.
    meta_list = _blocchi_meta()
    by_amb = pairs_per_ambito(pairs, problemi_clinici)
    if scope and scope != "all":
        ambito = {b["scope_key"]: b["ambito"] for b in meta_list}.get(scope)
        if ambito:
            meta = next(m for m in meta_list if m["ambito"] == ambito)
            return [(meta, by_amb.get(ambito, []))]
    return [
        (meta, by_amb.get(meta["ambito"], []))
        for meta in meta_list
    ]


def conta_voci_per_blocco(
    codici: List[dict],
    problemi_clinici: List[Any],
) -> Dict[str, int]:
    part = partiziona_codici_soap(
        [c for c in codici if isinstance(c, dict)],
        problemi_clinici or [],
    )
    return {k: len(v) for k, v in part.items()}


def format_label_seduta_analisi(
    *,
    analisi_id: Any,
    colloquio_id: Any = None,
    data_colloquio_display: str = "—",
) -> str:
    """
    Etichetta leggibile per selettore seduta (Codici & VAS).
    Colloquio #ID in testa — evita ambiguità con la sola data.
    """
    parts: List[str] = []
    if colloquio_id is not None:
        parts.append(f"Colloquio #{colloquio_id}")
    if data_colloquio_display and data_colloquio_display != "—":
        parts.append(str(data_colloquio_display))
    if analisi_id is not None:
        parts.append(f"Analisi #{analisi_id}")
    return " · ".join(parts) if parts else str(analisi_id or "—")
