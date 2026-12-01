from __future__ import annotations

import streamlit as st

from reingegnerizzazione_v2.ui.dashboard_messages import (
    MSG_ERR_SOLO_REFERENTE_ELIMINA_DATI,
    MSG_ERR_SOLO_REFERENTE_ELIMINA_PAZIENTE,
)


def verifica_autorizzazione_pulizia_dati(*, paziente_model, paziente_id, key_mostra_pulizia_dati) -> bool:
    """
    Guard permission: solo il terapista referente può avviare la pulizia dati paziente.
    Mantiene comportamento legacy (st.error + reset flag sessione).
    """

    user = st.session_state.get("user")
    if not user:
        st.error("❌ Non autenticato")
        return False

    user_id = user.get("user_id")
    paziente = paziente_model.get_paziente_by_id(paziente_id)
    if paziente:
        terapista_referente_id = paziente.get("terapista_referente_id")
        if not user_id or str(terapista_referente_id) != str(user_id):
            st.error(MSG_ERR_SOLO_REFERENTE_ELIMINA_DATI)
            st.session_state[key_mostra_pulizia_dati] = False
            return False

    return True


def verifica_autorizzazione_eliminazione_completa(
    *, paziente_model, paziente_id, key_mostra_eliminazione_completa
) -> bool:
    """
    Guard permission: solo il terapista referente può eliminare definitivamente il paziente.
    Mantiene comportamento legacy (st.error + reset flag sessione).
    """

    user = st.session_state.get("user")
    if not user:
        st.error("❌ Non autenticato")
        return False

    user_id = user.get("user_id")
    paziente = paziente_model.get_paziente_by_id(paziente_id)
    if paziente:
        terapista_referente_id = paziente.get("terapista_referente_id")
        if not user_id or str(terapista_referente_id) != str(user_id):
            st.error(MSG_ERR_SOLO_REFERENTE_ELIMINA_PAZIENTE)
            st.session_state[key_mostra_eliminazione_completa] = False
            return False

    return True

