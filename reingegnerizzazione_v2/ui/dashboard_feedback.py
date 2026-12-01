from __future__ import annotations

import streamlit as st


def mostra_e_consuma_redirect_msg(*, key_validazione_redirect_msg: str, clear_session_keys) -> None:
    """Mostra messaggio redirect e lo consuma subito."""
    msg = st.session_state.get(key_validazione_redirect_msg)
    if msg:
        st.info(msg)
        clear_session_keys(key_validazione_redirect_msg)
