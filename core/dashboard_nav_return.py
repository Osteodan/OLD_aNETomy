# -*- coding: utf-8 -*-
"""
Stack di navigazione per dashboard paziente: snapshot prima di drill-down verso SOAP.
Usato da ui/dashboard.py (push) e ui/components.py (sidebar «indietro» dinamico).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import streamlit as st


def stack_key(paziente_id) -> str:
    return f"nav_return_stack_{paziente_id}"


def clear_return_stack(paziente_id) -> None:
    """Azzera lo stack LIFO (es. dopo reset dashboard o uscita dalla pagina Paziente)."""
    if paziente_id is None:
        return
    st.session_state.pop(stack_key(paziente_id), None)


def capture_snapshot(paziente_id) -> dict:
    bk = f"analisi_clinica_blocco_{paziente_id}"
    return {
        "blocco": st.session_state.get(bk),
        "subpage_generali": st.session_state.get(f"dashboard_subpage_generali_{paziente_id}"),
        "subpage_strumentali": st.session_state.get(f"dashboard_subpage_strumentali_{paziente_id}"),
        "subpage_clinici": st.session_state.get(f"dashboard_subpage_clinici_{paziente_id}"),
        "mostra_lista_analisi": st.session_state.get("mostra_lista_analisi"),
        "lista_analisi_from_timeline": st.session_state.get("lista_analisi_from_timeline"),
        "analisi_selezionata": st.session_state.get("analisi_selezionata"),
    }


def apply_snapshot(paziente_id, snap: Optional[dict]) -> None:
    if not snap:
        return
    bk = f"analisi_clinica_blocco_{paziente_id}"
    if snap.get("blocco") is not None:
        st.session_state[bk] = snap["blocco"]
    skg = f"dashboard_subpage_generali_{paziente_id}"
    if "subpage_generali" in snap:
        v = snap["subpage_generali"]
        if v is not None:
            st.session_state[skg] = v
        else:
            st.session_state.pop(skg, None)
    sks = f"dashboard_subpage_strumentali_{paziente_id}"
    if "subpage_strumentali" in snap:
        v = snap["subpage_strumentali"]
        if v is not None:
            st.session_state[sks] = v
        else:
            st.session_state.pop(sks, None)
    skc = f"dashboard_subpage_clinici_{paziente_id}"
    if "subpage_clinici" in snap:
        v = snap["subpage_clinici"]
        if v is not None:
            st.session_state[skc] = v
        else:
            st.session_state.pop(skc, None)
    if "mostra_lista_analisi" in snap:
        st.session_state["mostra_lista_analisi"] = bool(snap["mostra_lista_analisi"])
    if "lista_analisi_from_timeline" in snap:
        st.session_state["lista_analisi_from_timeline"] = bool(snap["lista_analisi_from_timeline"])
    if "analisi_selezionata" in snap:
        v = snap["analisi_selezionata"]
        if v is None:
            st.session_state.pop("analisi_selezionata", None)
        else:
            st.session_state["analisi_selezionata"] = v
    for ek, ev in (snap.get("extra_session") or {}).items():
        st.session_state[ek] = ev


def push_return(paziente_id, label: str, extra_session: Optional[Dict[str, Any]] = None) -> None:
    snap = capture_snapshot(paziente_id)
    snap["label"] = label
    if extra_session:
        snap["extra_session"] = dict(extra_session)
    key = stack_key(paziente_id)
    st.session_state.setdefault(key, [])
    st.session_state[key].append(snap)


def peek_return_label(paziente_id) -> Optional[str]:
    stack: List[dict] = st.session_state.get(stack_key(paziente_id)) or []
    if not stack:
        return None
    return stack[-1].get("label")


def pop_and_apply_return(paziente_id) -> bool:
    key = stack_key(paziente_id)
    stack: List[dict] = st.session_state.get(key) or []
    if not stack:
        return False
    snap = stack.pop()
    if not stack:
        st.session_state.pop(key, None)
    apply_snapshot(paziente_id, snap)
    return True


def pop_from_soap_drilldown(paziente_id) -> bool:
    """Rimuove focus SOAP (colloquio / analisi selezionata) e applica l’ultimo snapshot."""
    st.session_state.pop("colloquio_da_visualizzare_soap", None)
    st.session_state.pop("analisi_selezionata", None)
    return pop_and_apply_return(paziente_id)


def is_soap_drilldown(paziente_id, subpage_generali: Optional[str]) -> bool:
    """True se la UI SOAP mostra un colloquio o analisi specifici (non solo l’ultima analisi)."""
    if st.session_state.get("colloquio_da_visualizzare_soap"):
        return True
    if subpage_generali == "soap" and st.session_state.get("analisi_selezionata"):
        return True
    return False
