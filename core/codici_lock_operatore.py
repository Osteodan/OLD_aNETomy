# -*- coding: utf-8 -*-
"""
Lock unificato per modifiche operatore in griglia Codici & VAS.

Regola generale
---------------
Se l'operatore ha modificato/confermato una voce in griglia (motivazione, termine WHO,
codice, …), la pipeline automatica e le chiavi di sessione WHO **non devono**
sovrascriverla. **Ricalcola da S** revoca lock ed esclusioni **solo sulle voci non
confermate** (auto / da verificare), così le conferme restano nella storia evolutiva.

Il flag persistito è ``lock_modifica_operatore`` (alias retrocompatibile:
``focus_griglia_operatore``).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def voce_lock_operatore(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    return bool(row.get("lock_modifica_operatore") or row.get("focus_griglia_operatore"))


def marca_lock_operatore(row: Dict[str, Any]) -> None:
    row["lock_modifica_operatore"] = True
    row["focus_griglia_operatore"] = True


def termine_who_salvato(row: Dict[str, Any]) -> str:
    """Termine WHO/EN coerente con motivazione (sorgente unica con griglia e ricerca)."""
    try:
        from core.classification_card_search import termine_ricerca_who_auto

        q = termine_ricerca_who_auto(row)
        if q:
            return q[:120]
    except Exception:
        pass
    for k in ("termine_who_operatore", "condizione", "descrizione_codice", "descrizione"):
        v = str(row.get(k) or "").strip()
        if v:
            return v[:120]
    return ""


def allinea_sessione_who_a_codici(
    session: Any,
    analisi_id: Any,
    codici: List[Dict[str, Any]],
) -> None:
    """
    Allinea le caselle ricerca WHO ai codici salvati (sorgente unica, no sessione stale).

    Usa sempre ``termine_ricerca_who_auto`` (motivazione IT vince su condizione errata).
    """
    if session is None:
        return
    try:
        from core.codici_griglia_editor import chiave_sessione_termine_who
        from core.classification_card_search import termine_ricerca_who_auto
    except Exception:
        return

    for gi, c in enumerate(codici or []):
        if not isinstance(c, dict):
            continue
        qk = chiave_sessione_termine_who(analisi_id, gi)
        last_k = f"icd_who_card_last_q_{analisi_id}_{gi}"
        q = termine_ricerca_who_auto(c)
        if not q:
            continue
        session[qk] = q[:120]
        session[last_k] = q[:120]


def aggiorna_sessione_who_dopo_salvataggio_griglia(
    session: Any,
    analisi_id: Any,
    codici: List[Dict[str, Any]],
) -> None:
    """Dopo Salva griglia: allinea sessione WHO ai codici appena persistiti (elimina stale)."""
    if session is None:
        return
    n = len(codici or [])
    for gi in range(max(n, 32)):
        for prefix in ("icd_who_card_q_", "icd_who_card_last_q_"):
            session.pop(f"{prefix}{analisi_id}_{gi}", None)
    try:
        from core.codici_griglia_editor import (
            codici_a_righe_griglia,
            pop_chiavi_edit_form_analisi,
            propaga_termine_who_griglia_a_ricerca,
        )

        # Remount form Codice/VAS/…: altrimenti key stale vuota resta mentre chip/griglia
        # mostrano il codice WHO appena acquisito.
        pop_chiavi_edit_form_analisi(session, analisi_id, n_righe=n)
        righe = codici_a_righe_griglia(codici or [])
        propaga_termine_who_griglia_a_ricerca(session, analisi_id, righe)
    except Exception:
        pass
