# -*- coding: utf-8 -*-
"""
Conferma consapevole prima di eliminare voci Codici & VAS.

L'eliminazione registra una blacklist persistente (``paziente_codici_esclusi``):
serve un secondo passo esplicito per evitare click accidentali.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def etichetta_voce_codice(codice: Any, *, fallback_idx: Optional[int] = None) -> str:
    """Etichetta breve per dialoghi di conferma."""
    if not isinstance(codice, dict):
        return f"Voce {fallback_idx + 1}" if fallback_idx is not None else "Voce"
    cond = str(codice.get("condizione") or codice.get("diagnosis") or "").strip()
    code = str(
        codice.get("codice_icd11")
        or codice.get("codice_icf")
        or codice.get("codice_osics")
        or codice.get("codice")
        or ""
    ).strip()
    parts: List[str] = []
    if cond:
        parts.append(cond[:100] + ("…" if len(cond) > 100 else ""))
    if code and code.upper() not in ("N/D", "N/A", "—", "-", ""):
        parts.append(f"cod. {code}")
    if parts:
        return " · ".join(parts)
    if fallback_idx is not None:
        return f"Voce {fallback_idx + 1}"
    return "Voce senza etichetta"


def etichetta_da_riga_griglia(riga: dict, codici_orig: List[dict]) -> str:
    """Etichetta da riga griglia (usa indice nascosto se presente)."""
    idx = riga.get("Elimina")  # not used
    raw_idx = riga.get("_idx") if "_idx" in riga else riga.get("Idx")
    if raw_idx is None:
        raw_idx = riga.get("Idx")
    try:
        i = int(raw_idx)
    except (TypeError, ValueError):
        i = -1
    if 0 <= i < len(codici_orig):
        return etichetta_voce_codice(codici_orig[i], fallback_idx=i)
    desc = str(riga.get("Descrizione") or riga.get("Codice") or "").strip()
    return desc or "Riga griglia"


def labels_eliminazione_griglia(
    righe_edit: List[dict],
    codici_orig: List[dict],
    *,
    col_elimina: str = "Elimina",
    col_idx: str = "_idx",
) -> List[str]:
    from core.codici_griglia_editor import _casella_spuntata

    out: List[str] = []
    for r in righe_edit or []:
        if not isinstance(r, dict) or not _casella_spuntata(r.get(col_elimina)):
            continue
        idx = r.get(col_idx)
        try:
            i = int(idx)
        except (TypeError, ValueError):
            i = -1
        if 0 <= i < len(codici_orig):
            out.append(etichetta_voce_codice(codici_orig[i], fallback_idx=i))
        else:
            d = str(r.get("Descrizione") or r.get("Codice") or "Riga").strip()
            out.append(d or "Riga")
    return out


def messaggio_eliminazione_codici(labels: List[str]) -> str:
    n = len(labels)
    if n == 0:
        return ""
    intro = (
        f"Stai per **eliminare {n} voce{'i' if n != 1 else ''}** dall'analisi. "
        "L'operazione **non è annullabile** da qui: la voce non tornerà con **Ricalcola da S** "
        "finché non la reinserisci in **S → Storia clinica** (o **Interventi chirurgici**) "
        "e ricalcoli."
    )
    return intro
