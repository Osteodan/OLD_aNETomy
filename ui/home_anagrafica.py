# -*- coding: utf-8 -*-
"""Home App Anagrafica — scorciatoie operative (identità e adempimenti)."""

from __future__ import annotations

import streamlit as st


def _vai(pagina: str) -> None:
    st.session_state.pagina_anagrafica = pagina
    st.rerun()


def _url_app_clinica() -> str:
    """URL Clinica (8501) con token sessione, per passaggio Anagrafica → Clinica."""
    from core.config import Config
    from core.session_transfer import append_session_query_param

    base = (getattr(Config, "CLINICA_APP_URL", None) or "").strip().rstrip("/") or "http://localhost:8501"
    try:
        from urllib.parse import urlparse

        p = urlparse(base)
        if (p.hostname or "").lower() in ("localhost", "127.0.0.1", ""):
            base = f"{p.scheme or 'http'}://{p.hostname or 'localhost'}:8501"
    except Exception:
        pass
    return append_session_query_param(base, st.session_state.get("session_token"))


def render_home_anagrafica(*, totale_pazienti: int = 0) -> None:
    """Home Anagrafica: passaggio a Clinica + scorciatoie + metrica."""
    from core.streamlit_compat import link_button_compat

    st.markdown(
        """
        <div style="background: rgba(30, 58, 95, 0.6); padding: 12px 16px; border-radius: 10px;
                    border-left: 4px solid #c9a227; margin-bottom: 10px;
                    border: 1px solid rgba(201, 162, 39, 0.3);">
            <h2 style="color: #ffffff; margin: 0 0 4px 0; font-size: 1.3rem;">
                Gestione amministrativa
            </h2>
            <p style="color: #e2e8f0; margin: 0; font-size: 0.85rem; line-height: 1.4;">
                Anagrafica, agenda segreteria, consensi, portale e (se piano Studio/Completa) fatturazione, TS e FSE.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # KPI totale pazienti (ex sidebar): stessa info, layout da home
    n = int(totale_pazienti or 0)
    st.markdown(
        f"""
        <div style="
            margin: 0.35rem 0 0.85rem 0;
            padding: 1rem 1.15rem 1.05rem 1.15rem;
            border-radius: 14px;
            background:
                linear-gradient(135deg, rgba(56,189,248,0.16) 0%, rgba(30,58,95,0.55) 48%, rgba(15,23,42,0.72) 100%);
            border: 1px solid rgba(56,189,248,0.35);
            border-top: 3px solid #38bdf8;
            box-shadow: 0 8px 24px rgba(2, 12, 27, 0.28);
        ">
            <div style="display:flex; align-items:flex-end; justify-content:space-between; gap:1rem; flex-wrap:wrap;">
                <div style="min-width: 10rem;">
                    <div style="
                        color:#7dd3fc; font-size:0.72rem; font-weight:700;
                        letter-spacing:0.08em; text-transform:uppercase; margin:0 0 0.35rem 0;
                    ">Pazienti in anagrafica</div>
                    <div style="
                        color:#f8fafc; font-size:2.35rem; font-weight:800; line-height:1;
                        letter-spacing:-0.02em; margin:0;
                    ">{n}</div>
                </div>
                <div style="
                    flex:1; min-width:12rem; max-width:28rem;
                    color:rgba(186,198,214,0.95); font-size:0.82rem; line-height:1.45;
                    padding-bottom:0.15rem;
                ">
                    Totale codici P- a cui hai accesso (stesso criterio dell&apos;elenco pazienti).
                    Accesso referente/autorizzato · Anagrafica = identità/adempimenti · Clinica = SOAP.
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Passaggio Anagrafica → Clinica (senza paziente selezionato): sempre in Home centrale
    st.markdown(
        '<p style="color:#20c997;font-weight:600;font-size:0.72rem;letter-spacing:0.06em;'
        'text-transform:uppercase;margin:0.35rem 0 0.35rem 0;">Area clinica</p>',
        unsafe_allow_html=True,
    )
    link_button_compat(
        "Passa all'area di ricerca clinica (dati anonimi)",
        url=_url_app_clinica(),
        type="teal",
        use_container_width=True,
        open_in_new_tab=False,
        help="Apre l’App Clinica (SOAP, dashboard, colloqui) con la stessa sessione. Non serve selezionare un paziente.",
    )
    st.caption("Vai in Clinica senza aprire una scheda paziente: elenco, ricerca e dashboard restano disponibili lì.")

    st.markdown(
        '<p style="color:#c9a227;font-weight:600;font-size:0.72rem;letter-spacing:0.06em;'
        'text-transform:uppercase;margin:0.85rem 0 0.3rem 0;">Scorciatoie</p>',
        unsafe_allow_html=True,
    )
    s1, s2, s3, s4, s5, s6 = st.columns(6)
    with s1:
        if st.button("Elenco", key="home_sc_elenco", width="stretch"):
            _vai("👥 Elenco pazienti")
    with s2:
        if st.button("Nuovo", key="home_sc_nuovo", type="primary", width="stretch"):
            _vai("➕ Nuovo paziente")
    with s3:
        if st.button("Agenda", key="home_sc_agenda", width="stretch"):
            _vai("📅 Agenda")
    try:
        from ui.entitlements_ui import session_can as _home_can
    except Exception:
        def _home_can(_k):  # noqa: ANN001
            return True
    with s4:
        if _home_can("app.anagrafica.billing"):
            if st.button("Fatturazione", key="home_sc_fatt", width="stretch"):
                _vai("💶 Fatturazione")
        else:
            st.caption("Fatturazione (Studio+)")
    with s5:
        if _home_can("app.anagrafica.ts"):
            if st.button("Sistema TS", key="home_sc_ts", width="stretch"):
                _vai("📡 Sistema TS")
        else:
            st.caption("Sistema TS (Studio+)")
    with s6:
        if _home_can("app.anagrafica.fse"):
            if st.button("Sistema FSE", key="home_sc_fse", width="stretch"):
                _vai("📤 Sistema FSE")
        else:
            st.caption("Sistema FSE (Studio+)")
