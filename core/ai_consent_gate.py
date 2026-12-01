"""
Gate unificato: in Fase 2 le elaborazioni AI legate a un paziente richiedono
consenso valido (tabella consensi_pazienti + versione informativa).

Usato da flussi Streamlit oltre a services/gemini_service (es. Vision in dashboard).
"""

from __future__ import annotations

from typing import Any, Optional


def assert_gemini_consent_ui(db_manager: Any, paziente_id: Optional[str]) -> bool:
    """
    Se l'utente corrente è in **Fase 2**, richiede ``paziente_id`` e consenso AI valido.
    In **Fase 1** restituisce sempre True.

    Returns:
        True se si può procedere; False se bloccato (messaggi Streamlit già mostrati).

    Note:
        Da chiamare solo da contesto Streamlit (usa st.error / st.info).
    """
    import streamlit as st

    from core.auth import AuthManager
    from core.config import Config
    from core.privacy_anonymizer import ConsentManager

    user = st.session_state.get("user") or {}
    uid = user.get("user_id")
    user_fase = None
    if uid is not None:
        try:
            auth = AuthManager(db_manager)
            user_fase = auth.get_user_fase_progetto(uid)
        except Exception:
            user_fase = None

    if (user_fase or "").strip() != "Fase 2":
        return True

    pid = (paziente_id or "").strip()
    if not pid:
        st.error(
            "❌ In Fase 2 è obbligatorio associare un **partecipante** (paziente) "
            "prima dell'estrazione AI su referti o analisi del sangue."
        )
        st.info(
            "💡 Seleziona il partecipante e registra il **consenso informato**, poi riprova."
        )
        return False

    try:
        cm = ConsentManager(db_manager)
        ok = cm.verifica_consenso_ai(pid, Config.VERSIONE_INFORMATIVA_PRIVACY)
    except Exception:
        ok = False
    if not ok:
        st.error(
            "❌ Consenso GDPR non valido o non aggiornato. Impossibile procedere con l'elaborazione AI."
        )
        st.info(
            "💡 Registra il consenso nella scheda del partecipante o tramite App Anagrafica "
            "(versione informativa allineata a quella configurata nel sistema)."
        )
        return False
    return True
