from __future__ import annotations

import streamlit as st


def finalizza_successo_analisi(
    *,
    messaggio: str,
    paziente_id=None,
    colloquio_id=None,
    reset_analisi_flag: bool = False,
    clear_form_state: bool = False,
    clear_colloquio_caricato: bool = False,
    vai_dashboard: bool = False,
    torna_storico: bool = False,
    balloons: bool = False,
    set_analisi_in_corso,
    clear_nuovo_colloquio_form_state,
    clear_session_keys,
    naviga_dashboard_paziente,
    torna_a_storico_colloqui,
) -> None:
    """Gestione uniforme del post-successo analisi."""
    st.success(messaggio)
    if balloons:
        st.balloons()
    if reset_analisi_flag:
        set_analisi_in_corso(False)
    if clear_form_state:
        clear_nuovo_colloquio_form_state()
    if clear_colloquio_caricato:
        clear_session_keys("colloquio_da_caricare_analisi")
    if vai_dashboard and paziente_id and colloquio_id:
        try:
            from ui.post_analisi_checklist import attiva_checklist_post_analisi

            attiva_checklist_post_analisi(paziente_id, colloquio_id)
        except Exception:
            pass
        naviga_dashboard_paziente(paziente_id, colloquio_soap_id=colloquio_id)
    if torna_storico:
        torna_a_storico_colloqui()


def mostra_errore_analisi(
    risultati: dict,
    *,
    warning_text: str | None = None,
    reset_analisi_flag: bool = False,
    set_analisi_in_corso,
    on_token_fail_riprendi=None,
    token_fail_cta_key: str | None = None,
) -> None:
    """Messaggio errore analisi; token/truncation → calm stop + optional Riprendi."""
    try:
        from core.soap_token_fail_calm import is_token_fail_calm_case
        from ui.soap_token_fail_calm import maybe_render_from_risultati

        soap = (risultati or {}).get("analisi_soap") if isinstance(risultati, dict) else None
        errori = (risultati or {}).get("errori") if isinstance(risultati, dict) else None
        if is_token_fail_calm_case(soap=soap, errori=errori):
            maybe_render_from_risultati(
                risultati if isinstance(risultati, dict) else {},
                cta_key=token_fail_cta_key or "soap_token_fail_riprendi_feedback",
                on_riprendi=on_token_fail_riprendi,
                fallback_warning=warning_text,
            )
            if reset_analisi_flag:
                set_analisi_in_corso(False)
            return
    except Exception:
        pass

    error_msg = "❌ Errore durante l'analisi del colloquio"
    if risultati and risultati.get("errori"):
        error_msg += f"\n\nErrori: {', '.join(risultati['errori'])}"
    st.error(error_msg)
    if warning_text:
        st.warning(warning_text)
    if reset_analisi_flag:
        set_analisi_in_corso(False)
