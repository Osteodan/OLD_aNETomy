from __future__ import annotations

import streamlit as st


def mostra_errore_analisi_con_traceback(
    analisi_error: Exception,
    *,
    info_message: str | None = None,
    reset_analisi_flag: bool = False,
    set_analisi_in_corso=None,
    on_token_fail_riprendi=None,
    token_fail_cta_key: str | None = None,
) -> None:
    """Fallback errore analisi AI: calm token-fail UX when applicable; else generic."""
    try:
        from core.soap_token_fail_calm import (
            classify_token_fail_reason,
            is_token_fail_calm_case,
        )
        from ui.soap_token_fail_calm import render_calm_token_fail_with_retry

        err_s = str(analisi_error)
        if is_token_fail_calm_case(err_s):
            reason = classify_token_fail_reason(err_s)
            render_calm_token_fail_with_retry(
                reason=reason,
                dettaglio_tecnico=err_s,
                cta_key=token_fail_cta_key or "soap_token_fail_riprendi_exc",
                on_riprendi=on_token_fail_riprendi,
            )
            if info_message:
                st.caption(info_message)
            if reset_analisi_flag and set_analisi_in_corso:
                set_analisi_in_corso(False)
            return
    except Exception:
        pass

    st.error(f"❌ Errore durante l'analisi AI: {str(analisi_error)}")
    try:
        from ui.debug_ui import log_and_maybe_show_traceback

        log_and_maybe_show_traceback(analisi_error, context="analisi_ai")
    except Exception:
        pass

    if info_message:
        st.info(info_message)

    if reset_analisi_flag and set_analisi_in_corso:
        set_analisi_in_corso(False)
