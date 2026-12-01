# -*- coding: utf-8 -*-
"""Checklist breve dopo Salva e Analizza (landing sulla SOAP della seduta)."""

from __future__ import annotations

from typing import Any, Dict, Optional

import streamlit as st

KEY_POST_ANALISI_CHECKLIST = "post_analisi_checklist"


def attiva_checklist_post_analisi(paziente_id: Any, colloquio_id: Any) -> None:
    """Segna che l'utente arriva sulla seduta appena analizzata."""
    if not paziente_id or colloquio_id is None:
        return
    st.session_state[KEY_POST_ANALISI_CHECKLIST] = {
        "paziente_id": str(paziente_id).strip(),
        "colloquio_id": colloquio_id,
    }


def checklist_post_analisi_attiva(paziente_id: Any) -> Optional[Dict[str, Any]]:
    data = st.session_state.get(KEY_POST_ANALISI_CHECKLIST)
    if not isinstance(data, dict):
        return None
    if str(data.get("paziente_id") or "").strip() != str(paziente_id or "").strip():
        return None
    return data


def consuma_checklist_post_analisi() -> None:
    st.session_state.pop(KEY_POST_ANALISI_CHECKLIST, None)


def render_checklist_post_analisi(paziente_id: Any) -> None:
    """Banner checklist dopo Salva e Analizza (una sola volta, dismissibile)."""
    data = checklist_post_analisi_attiva(paziente_id)
    if not data:
        return
    cid = data.get("colloquio_id")
    st.success(
        f"Analisi completata (colloquio {cid}). Completa questi passi sulla seduta:"
    )
    st.markdown(
        """
1. **Rivedi la SOAP** (S → O → A → P)
2. **Conferma i codici** in Codici & VAS
3. **Valida la cartella** (SOP-003) quando sei soddisfatto
"""
    )
    if st.button(
        "Nascondi guida",
        key=f"dismiss_post_analisi_checklist_{paziente_id}",
        type="secondary",
    ):
        consuma_checklist_post_analisi()
        st.rerun()
