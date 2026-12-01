# -*- coding: utf-8 -*-
"""Helper per salvataggio Modifica operatore (ordine voci, normalizzazione P1/P2/P3)."""
from __future__ import annotations

from typing import Any, Dict, List


def codici_da_modifiche_per_indice(
    codici_orig: List[dict],
    modifiche_by_idx: Dict[int, dict],
) -> List[dict]:
    """
    Ricostruisce la lista codici nell'ordine originale del DB.

    Il form Modifica itera per blocchi P1/P2/P3: senza questo passaggio le voci
    finirebbero riordinate e i blocchi «focus» in Visualizza risultano scombinati.
    """
    out: List[dict] = []
    for i, _ in enumerate(codici_orig or []):
        if i in modifiche_by_idx:
            out.append(dict(modifiche_by_idx[i]))
    return out


def prepara_codici_dopo_modifica_operatore(
    soap: Any,
    codici: Any,
    *,
    db: Any = None,
    paziente_id: str | None = None,
) -> tuple[Any, List[dict]]:
    """Normalizza metadati P1/P2/P3 (fonte, problema_n, tipo) senza aggiungere righe."""
    from core.codici_pipeline import MODE_PERSIST, normalizza_codici_soap_sessione

    return normalizza_codici_soap_sessione(
        soap,
        codici,
        db=db,
        paziente_id=paziente_id,
        mode=MODE_PERSIST,
        integra_mancanti=False,
    )
