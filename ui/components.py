import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import os
import time

from core.dashboard_nav_return import (
    clear_return_stack,
    is_soap_drilldown,
    peek_return_label,
    pop_from_soap_drilldown,
)
from reingegnerizzazione_v2.ui.anagrafica_urls import anagrafica_app_base_url
from core.session_transfer import append_session_query_param
from core.streamlit_compat import link_button_compat
from ui.login_gate_redirect import redirect_to_unified_access_page
from ui.page_state import (
    prepare_session_for_clinica_home_navigation,
    go_admin_hub_or_home,
    session_user_is_admin,
)

class UIComponents:
    """Componenti UI riutilizzabili"""

    @staticmethod
    def ensure_dash_chrome_css() -> None:
        """CSS chrome dashboard: gerarchia nav → contesto → contenuto.

        Reinietta a ogni run (Streamlit toglie lo stile dal DOM al cambio pagina).
        """
        st.markdown(
            """
            <style>
            /* L0 — barra navigazione (dove sei / indietro) */
            .dash-chrome-bar {
              margin: 0 0 0.05rem 0;
              padding: 0.15rem 0 0.35rem 0;
              border-bottom: 1px solid rgba(148,163,184,0.22);
            }
            .dash-chrome-trail {
              display: flex; align-items: center; flex-wrap: wrap;
              gap: 0.28rem 0.2rem; padding: 0.15rem 0 0.05rem 0;
              line-height: 1.25;
            }
            .dash-chrome-parent {
              display: inline-flex; align-items: center; gap: 0.28rem;
              color: rgba(186,198,214,0.92);
              font-size: 0.78rem; font-weight: 550; letter-spacing: 0.01em;
              padding: 0.12rem 0.45rem;
              border-radius: 999px;
              background: rgba(148,163,184,0.12);
              border: 1px solid rgba(148,163,184,0.22);
            }
            .dash-chrome-sep {
              color: rgba(148,163,184,0.45);
              font-size: 0.78rem; margin: 0 0.12rem; font-weight: 500;
            }
            .dash-chrome-current {
              display: inline-flex; align-items: center; gap: 0.35rem;
              color: #f0f9ff;
              font-size: 0.92rem; font-weight: 700; letter-spacing: 0.01em;
              padding: 0.22rem 0.7rem;
              border-radius: 999px;
              border: 1px solid rgba(56,189,248,0.45);
              background: linear-gradient(135deg, rgba(46,134,171,0.42), rgba(32,201,151,0.32));
              box-shadow: 0 1px 8px rgba(14,165,233,0.18);
            }
            .dash-chrome-current.tone-generali {
              border-color: rgba(56,189,248,0.5);
              background: linear-gradient(135deg, rgba(46,134,171,0.5), rgba(14,165,233,0.28));
            }
            .dash-chrome-current.tone-strumentali {
              border-color: rgba(167,139,250,0.55);
              background: linear-gradient(135deg, rgba(111,66,193,0.48), rgba(167,139,250,0.28));
            }
            .dash-chrome-current.tone-clinici {
              border-color: rgba(45,212,191,0.55);
              background: linear-gradient(135deg, rgba(32,201,151,0.45), rgba(45,212,191,0.28));
            }
            .dash-chrome-current.tone-soap {
              border-color: rgba(244,114,182,0.5);
              background: linear-gradient(135deg, rgba(219,39,119,0.38), rgba(56,189,248,0.32));
            }
            .dash-chrome-ico { font-size: 1.05em; line-height: 1; }
            /* Badge codice paziente accanto al titolo: deve leggersi a colpo d'occhio */
            .dash-chrome-badge {
              display: inline-flex; align-items: center; gap: 0.3rem;
              font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
              font-size: 0.86rem; font-weight: 800; letter-spacing: 0.04em;
              color: #0b1220;
              padding: 0.22rem 0.62rem;
              border-radius: 999px;
              border: 1px solid rgba(251,191,36,0.85);
              background: linear-gradient(135deg, #fde68a 0%, #fbbf24 100%);
              box-shadow: 0 1px 8px rgba(251,191,36,0.28);
            }
            .dash-chrome-badge-ico { font-size: 0.9em; line-height: 1; }
            /* Azioni solo nella riga chrome (NON su tutta la pagina) */
            .dash-chrome-bar + div [data-testid="column"] button {
              min-height: 2rem !important;
              padding: 0.2rem 0.7rem !important;
              font-size: 0.78rem !important;
              font-weight: 550 !important;
              letter-spacing: 0.01em !important;
              border-radius: 999px !important;
              border: 1px solid rgba(148,163,184,0.38) !important;
              background: rgba(15,23,42,0.2) !important;
              color: rgba(226,232,240,0.94) !important;
              box-shadow: none !important;
            }
            .dash-chrome-bar + div [data-testid="column"] button:hover {
              background: rgba(148,163,184,0.12) !important;
              border-color: rgba(186,198,214,0.55) !important;
              color: #f8fafc !important;
            }
            /* Cerca hub: stesso verdino/teal dei link App (specificità > chrome outline) */
            .dash-chrome-bar + div [class*="st-key-dashhub_cerca"] button,
            div[class*="st-key-dashhub_cerca"] button {
              border: none !important;
              background: linear-gradient(135deg, #20c997 0%, #1aa179 100%) !important;
              color: #ffffff !important;
              font-weight: 650 !important;
              box-shadow: 0 2px 4px rgba(0,0,0,0.15) !important;
            }
            .dash-chrome-bar + div [class*="st-key-dashhub_cerca"] button:hover,
            div[class*="st-key-dashhub_cerca"] button:hover {
              background: linear-gradient(135deg, #2dd4a8 0%, #20c997 100%) !important;
              color: #ffffff !important;
              box-shadow: 0 2px 8px rgba(32,201,151,0.35) !important;
            }
            /* L1 — fascia contesto pagina (meta + azioni secondarie) */
            .dash-page-context {
              margin: 0.15rem 0 0.55rem 0;
              padding: 0.05rem 0 0.35rem 0;
            }
            .dash-page-meta {
              font-size: 0.76rem; line-height: 1.3;
              color: rgba(148,163,184,0.9);
              padding: 0.12rem 0 0.2rem 0;
            }
            .dash-page-meta b { color: rgba(226,232,240,0.92); font-weight: 600; }
            /* Nav seduta persistente sulle pagine dati (SCC, metriche, HRV, …) */
            [class*="st-key-page_seduta_nav_"] {
              margin: 0 0 0.45rem 0 !important;
            }
            [class*="st-key-page_seduta_nav_"] > [data-testid="stVerticalBlock"] {
              gap: 0.15rem !important;
            }
            div[data-testid="stHorizontalBlock"]:has(.page-seduta-nav-label):not(:has([data-testid="stHorizontalBlock"] .page-seduta-nav-label)) {
              align-items: center !important;
              gap: 0.35rem !important;
              margin: 0 !important;
            }
            .page-seduta-nav-label {
              text-align: center;
              font-size: 0.8rem;
              font-weight: 700;
              letter-spacing: 0.02em;
              color: #ecfeff;
              font-variant-numeric: tabular-nums;
              white-space: nowrap;
              overflow: hidden;
              text-overflow: ellipsis;
              line-height: 1.2;
              margin: 0;
            }
            .page-seduta-nav-hint {
              text-align: center;
              font-size: 0.68rem;
              color: rgba(148,163,184,0.88);
              margin: 0.05rem 0 0 0;
              line-height: 1.2;
            }
            [class*="st-key-pgseduta_prev_"] button,
            [class*="st-key-pgseduta_next_"] button {
              width: 100% !important;
              min-height: 2.2rem !important;
              height: 2.2rem !important;
              padding: 0.28rem 0.55rem !important;
              border-radius: 999px !important;
              background: rgba(45, 212, 191, 0.14) !important;
              border: 1px solid rgba(45, 212, 191, 0.42) !important;
              color: #ccfbf1 !important;
              box-shadow: none !important;
              font-weight: 700 !important;
              font-size: 0.8rem !important;
            }
            [class*="st-key-pgseduta_prev_"] button:hover:not(:disabled),
            [class*="st-key-pgseduta_next_"] button:hover:not(:disabled) {
              background: rgba(45, 212, 191, 0.28) !important;
              border-color: #2dd4bf !important;
              color: #f0fdfa !important;
            }
            [class*="st-key-pgseduta_prev_"] button:disabled,
            [class*="st-key-pgseduta_next_"] button:disabled {
              opacity: 0.32 !important;
            }
            [class*="st-key-pgseduta_prev_"] button :is(p, span, div),
            [class*="st-key-pgseduta_next_"] button :is(p, span, div) {
              margin: 0 !important;
              color: inherit !important;
              font-weight: 700 !important;
              font-size: 0.8rem !important;
            }
            .codici-seduta-banner {
              font-size: 0.78rem; line-height: 1.3;
              color: rgba(226,232,240,0.95);
              background: rgba(59,130,246,0.12);
              border: 1px solid rgba(96,165,250,0.32);
              border-radius: 6px;
              padding: 0.28rem 0.5rem;
              margin: 0.1rem 0 0.3rem 0;
            }
            .codici-seduta-banner b { color: #f8fafc; font-weight: 650; }
            .dash-quiet-actions ~ div [data-testid="column"] button,
            .dash-page-context ~ div [data-testid="column"] button {
              min-height: 1.55rem !important;
              padding: 0.1rem 0.45rem !important;
              font-size: 0.76rem !important;
              font-weight: 500 !important;
              border: none !important;
              background: transparent !important;
              box-shadow: none !important;
              color: rgba(148,163,184,0.85) !important;
            }
            .dash-quiet-actions ~ div [data-testid="column"] button:hover,
            .dash-page-context ~ div [data-testid="column"] button:hover {
              background: rgba(148,163,184,0.12) !important;
              color: rgba(248,250,252,0.95) !important;
            }
            /* Hub dashboard: KPI strip + tile aree */
            .dash-kpi-strip {
              display: grid;
              grid-template-columns: repeat(5, minmax(0, 1fr));
              gap: 0.55rem;
              margin: 0.15rem 0 0.85rem 0;
            }
            @media (max-width: 900px) {
              .dash-kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            }
            .dash-kpi {
              background: rgba(15,23,42,0.42);
              border: 1px solid rgba(148,163,184,0.22);
              border-radius: 12px;
              padding: 0.65rem 0.75rem 0.7rem;
              min-height: 4.1rem;
            }
            .dash-kpi .k-lbl {
              display: block;
              font-size: 0.72rem;
              letter-spacing: 0.02em;
              color: rgba(148,163,184,0.95);
              margin-bottom: 0.28rem;
              font-weight: 500;
            }
            .dash-kpi .k-val {
              display: block;
              font-size: 1.28rem;
              font-weight: 650;
              color: rgba(248,250,252,0.96);
              line-height: 1.15;
            }
            .dash-kpi .k-sub {
              display: block;
              margin-top: 0.22rem;
              font-size: 0.7rem;
              color: rgba(148,163,184,0.88);
            }
            .dash-kpi.tone-ok { border-top: 2px solid #34d399; }
            .dash-kpi.tone-warn { border-top: 2px solid #fbbf24; }
            .dash-kpi.tone-mid { border-top: 2px solid #fb923c; }
            .dash-kpi.tone-bad { border-top: 2px solid #f87171; }
            .dash-kpi.tone-neutral { border-top: 2px solid rgba(56,189,248,0.7); }
            .dashboard-hub-nav { margin: 0.15rem 0 0.35rem 0; }
            .dashboard-hub-nav ~ div [data-testid="column"] button {
              display: flex !important;
              flex-direction: column !important;
              align-items: flex-start !important;
              justify-content: center !important;
              gap: 0.2rem !important;
              padding: 0.9rem 1.05rem !important;
              min-height: 4.6rem !important;
              aspect-ratio: auto !important;
              border-radius: 14px !important;
              font-size: 0.92rem !important;
              font-weight: 600 !important;
              text-align: left !important;
              line-height: 1.3 !important;
              white-space: pre-line !important;
              background: rgba(15,23,42,0.38) !important;
              border: 1px solid rgba(148,163,184,0.22) !important;
              color: rgba(241,245,249,0.96) !important;
              box-shadow: none !important;
              transition: border-color 0.15s ease, background 0.15s ease, transform 0.15s ease !important;
            }
            .dashboard-hub-nav ~ div [data-testid="column"] button:hover {
              background: rgba(30,41,59,0.72) !important;
              border-color: rgba(186,198,214,0.45) !important;
              transform: translateY(-1px);
            }
            .dashboard-hub-nav ~ div [data-testid="column"]:nth-child(1) button {
              border-left: 3px solid #2E86AB !important;
            }
            .dashboard-hub-nav ~ div [data-testid="column"]:nth-child(2) button {
              border-left: 3px solid #6f42c1 !important;
            }
            .dashboard-hub-nav ~ div [data-testid="column"]:nth-child(3) button {
              border-left: 3px solid #20c997 !important;
            }
            .dashboard-hub-actions ~ div [data-testid="column"] button {
              min-height: 2.15rem !important;
              font-size: 0.82rem !important;
              border-radius: 10px !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.session_state["_dash_chrome_css_v3"] = True
        st.session_state["_dash_chrome_css_v2"] = True
        st.session_state["_dash_quiet_actions_css"] = True

    @staticmethod
    def inject_hubkpi_orphan_clear_css() -> None:
        """Nasconde / rimuove markup KPI hub orfano fuori dalla Dashboard.

        ``FINISHED_EARLY_FOR_RERUN`` lascia nodi + ``<style>`` hub con
        ``display:flex !important`` sulle colonne ``:has(.hubkpi-anchor)``.
        Un clear a selettore più debole perde la specificity war → DS·TP/PHS/Carico
        restano sotto Guida rapida / Dettaglio. Qui: (1) skip su Dashboard hub,
        (2) selettori ≥ hub chrome, (3) JS che rimuove i nodi orfani dal DOM.
        """
        if st.session_state.get("pagina_corrente") == "📊 Dashboard Paziente":
            return
        st.markdown(
            """
            <style id="anet-hubkpi-orphan-clear">
            /* AC-149b: beat orphan hub chrome (equal :not(:has) + html body prefix) */
            html body [class*="st-key-hub_kpi_row_"],
            html body [class*="st-key-hubkpi_phs_"],
            html body [class*="st-key-hub_soap_nav_"],
            html body [class*="st-key-tile_blocco_"],
            html body [class*="st-key-hub_nuovo_coll_"],
            html body [class*="st-key-hub_report_iter_"],
            html body [class*="st-key-hub_report_dett_"],
            html body [class*="st-key-hub_profilo_btn_"],
            html body [class*="st-key-hub_gestione_btn_"],
            html body .hubkpi-anchor,
            html body .hubkpi-label,
            html body .hubkpi-value,
            html body .hubkpi-sub,
            html body .hubkpi-phs-foot,
            html body .hubkpi-meter,
            html body .hubkpi-badge,
            html body .hubtile-bar,
            html body .dashboard-hub-actions,
            html body .hubsoap-nav-label {
              display: none !important;
              visibility: hidden !important;
              height: 0 !important;
              max-height: 0 !important;
              min-height: 0 !important;
              overflow: hidden !important;
              margin: 0 !important;
              padding: 0 !important;
              border: none !important;
              opacity: 0 !important;
              pointer-events: none !important;
            }
            html body div[data-testid="stHorizontalBlock"]:has(.hubkpi-anchor):not(:has([data-testid="stHorizontalBlock"] .hubkpi-anchor)),
            html body div[data-testid="stHorizontalBlock"]:has(.hubtile-bar):not(:has([data-testid="stHorizontalBlock"] .hubtile-bar)),
            html body :is([data-testid="stColumn"],[data-testid="column"]):has(.hubkpi-anchor):not(:has([data-testid="stHorizontalBlock"] .hubkpi-anchor)),
            html body :is([data-testid="stColumn"],[data-testid="column"]):has(.hubtile-bar):not(:has([data-testid="stHorizontalBlock"] .hubtile-bar)) {
              display: none !important;
              visibility: hidden !important;
              height: 0 !important;
              max-height: 0 !important;
              min-height: 0 !important;
              overflow: hidden !important;
              margin: 0 !important;
              padding: 0 !important;
              border: none !important;
              opacity: 0 !important;
              pointer-events: none !important;
              flex: 0 0 0 !important;
              width: 0 !important;
              box-shadow: none !important;
              background: transparent !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        # Script in iframe components.html (markdown often strips <script>).
        try:
            import streamlit.components.v1 as _stc

            _stc.html(
                """
                <script>
                (function () {
                  var doc;
                  try { doc = window.parent.document; } catch (e) { doc = document; }
                  if (!doc) return;
                  function nukeHubOrphans() {
                    var sel = [
                      ".hubkpi-anchor",
                      ".hubtile-bar",
                      ".dashboard-hub-actions",
                      ".hubsoap-nav-label",
                      '[class*="st-key-hub_kpi_row_"]',
                      '[class*="st-key-hubkpi_phs_"]',
                      '[class*="st-key-hub_soap_nav_"]',
                      '[class*="st-key-tile_blocco_"]',
                      '[class*="st-key-hub_nuovo_coll_"]',
                      '[class*="st-key-hub_report_iter_"]',
                      '[class*="st-key-hub_report_dett_"]',
                      '[class*="st-key-hub_profilo_btn_"]',
                      '[class*="st-key-hub_gestione_btn_"]'
                    ].join(",");
                    doc.querySelectorAll(sel).forEach(function (el) {
                      var box =
                        el.closest('[data-testid="stHorizontalBlock"]') ||
                        el.closest('[data-testid="stElementContainer"]') ||
                        el.closest('[data-testid="column"]') ||
                        el.closest('[data-testid="stColumn"]') ||
                        el;
                      try { box.remove(); } catch (err) {
                        try {
                          box.style.setProperty("display", "none", "important");
                          box.style.setProperty("visibility", "hidden", "important");
                          box.style.setProperty("height", "0", "important");
                        } catch (err2) {}
                      }
                    });
                  }
                  nukeHubOrphans();
                  setTimeout(nukeHubOrphans, 40);
                  setTimeout(nukeHubOrphans, 200);
                  setTimeout(nukeHubOrphans, 600);
                  try {
                    var root = doc.querySelector('[data-testid="stAppViewContainer"]') || doc.body;
                    if (root && window.parent.MutationObserver) {
                      var obs = new window.parent.MutationObserver(function () { nukeHubOrphans(); });
                      obs.observe(root, { childList: true, subtree: true });
                      setTimeout(function () { try { obs.disconnect(); } catch (e3) {} }, 2500);
                    }
                  } catch (e4) {}
                })();
                </script>
                """,
                height=0,
            )
        except Exception:
            pass

    @staticmethod
    def ensure_dash_quiet_actions_css() -> None:
        """Compat: alias → chrome CSS (azioni secondarie incluse)."""
        UIComponents.ensure_dash_chrome_css()

    @staticmethod
    def render_dash_page_intro(
        meta: str,
        *,
        escape_html: bool = False,
        quiet_actions_marker: bool = False,
    ) -> None:
        """
        Fascia L1 sotto il chrome (stile SOAP): una riga di contesto, senza H1/H3 né «Guida» aperta.
        ``meta`` può contenere HTML leggero (<b>, ·); con escape_html=True viene escapato.
        """
        import html as _html

        UIComponents.ensure_dash_chrome_css()
        text = _html.escape(meta) if escape_html else meta
        marker = "dash-quiet-actions" if quiet_actions_marker else "dash-page-context"
        st.markdown(f'<div class="{marker}"></div>', unsafe_allow_html=True)
        st.markdown(
            f"<div class='dash-page-meta'>{text}</div>",
            unsafe_allow_html=True,
        )

    @staticmethod
    def render_page_seduta_nav(
        paziente_id,
        analisi_list,
        *,
        key_prefix: str = "pgseduta",
        kind: str = "Seduta",
        key_analisi_selezionata: str | None = None,
        key_colloquio_da_visualizzare_soap: str | None = None,
        hint: str | None = "Dati sotto riferiti a questa seduta · resta su questa pagina",
    ) -> dict | None:
        """
        Prev/next seduta sulle pagine dati (SCC, metriche, HRV, SOAP, …).

        Resta sulla sottopagina corrente; aggiorna ``analisi_selezionata`` e allinea hub/Codici&VAS.
        Restituisce la riga nav corrente (o None se non ci sono sedute).
        """
        import html as _html

        from reingegnerizzazione_v2.ui.dashboard_navigation import imposta_soap_corrente_hub
        from reingegnerizzazione_v2.ui.dashboard_soap_nav_logic import (
            hub_soap_session_key,
            page_seduta_nav_state,
        )
        from reingegnerizzazione_v2.ui.dashboard_state import (
            KEY_ANALISI_SELEZIONATA as _KEY_AID,
            KEY_COLLOQUIO_DA_VISUALIZZARE_SOAP as _KEY_CID,
        )

        UIComponents.ensure_dash_chrome_css()
        key_aid = key_analisi_selezionata or _KEY_AID
        key_cid = (
            key_colloquio_da_visualizzare_soap
            if key_colloquio_da_visualizzare_soap is not None
            else _KEY_CID
        )
        hub_key = hub_soap_session_key(paziente_id)
        prefer = st.session_state.get(key_aid) or st.session_state.get(hub_key)
        state = page_seduta_nav_state(analisi_list, prefer, kind=kind)
        row = state.get("row")
        if not row:
            return None

        aid_cur = row.get("analisi_id")
        if aid_cur is not None and st.session_state.get(key_aid) != aid_cur:
            st.session_state[key_aid] = aid_cur
            st.session_state[hub_key] = aid_cur

        def _goto(analisi_id_dest):
            if analisi_id_dest is None:
                return
            imposta_soap_corrente_hub(
                paziente_id=paziente_id,
                analisi_id=analisi_id_dest,
                key_analisi_selezionata=key_aid,
                key_colloquio_da_visualizzare_soap=key_cid,
            )

        with st.container(key=f"page_seduta_nav_{paziente_id}_{key_prefix}"):
            c_prev, c_lab, c_next = st.columns([1.1, 2.6, 1.1], gap="small")
            with c_prev:
                st.button(
                    f"◀ {kind} prec.",
                    key=f"{key_prefix}_prev_{paziente_id}",
                    help=f"{kind} precedente (più vecchia) — resta su questa pagina",
                    disabled=state.get("prev_id") is None,
                    on_click=_goto,
                    args=(state.get("prev_id"),),
                )
            with c_lab:
                st.markdown(
                    f'<p class="page-seduta-nav-label" title="'
                    f'{_html.escape(state.get("label") or "")}">'
                    f'{_html.escape(state.get("label") or "")}</p>',
                    unsafe_allow_html=True,
                )
                if hint:
                    st.markdown(
                        f'<p class="page-seduta-nav-hint">{_html.escape(hint)}</p>',
                        unsafe_allow_html=True,
                    )
            with c_next:
                st.button(
                    f"{kind} succ. ▶",
                    key=f"{key_prefix}_next_{paziente_id}",
                    help=f"{kind} successiva (più recente) — resta su questa pagina",
                    disabled=state.get("next_id") is None,
                    on_click=_goto,
                    args=(state.get("next_id"),),
                )
        return row

    @staticmethod
    def render_app_page_chrome(
        title: str,
        *,
        icon: str = "",
        badge: str | None = None,
        badge_icon: str = "",
        meta: str | None = None,
        guide_title: str | None = None,
        guide_body: str | None = None,
        show_back_home: bool = True,
        show_back_dashboard: bool = False,
        show_cerca_pazienti: bool = False,
        tone: str = "tone-generali",
        key_prefix: str = "appchrome",
    ) -> None:
        """
        Chrome L0 per pagine sidebar (stesso linguaggio di SOAP/dashboard):
        chip titolo a sinistra, azioni a destra (Cerca / Indietro); opzionale meta + guida chiusa.
        """
        import html as _html

        from ui.page_state import vai_a_pagina as _vai_pagina_chrome

        UIComponents.ensure_dash_chrome_css()
        # Rete anti-ghost: nodi hub KPI orfani (FINISHED_EARLY) non devono restare
        # sotto Guida rapida / Template quando si lascia la Dashboard.
        UIComponents.inject_hubkpi_orphan_clear_css()
        label = (title or "").strip()
        ico = (icon or "").strip()
        # Se il titolo inizia già con emoji, non duplicare
        if ico and label.startswith(ico):
            ico = ""
        trail = (
            f"<span class='dash-chrome-current {tone}'>"
            f"<span class='dash-chrome-ico'>{_html.escape(ico)}</span>"
            f"{_html.escape(label)}</span>"
            if ico
            else f"<span class='dash-chrome-current {tone}'>{_html.escape(label)}</span>"
        )
        _badge = (badge or "").strip()
        if _badge:
            _b_ico = (badge_icon or "").strip()
            _b_ico_html = (
                f"<span class='dash-chrome-badge-ico'>{_html.escape(_b_ico)}</span>"
                if _b_ico
                else ""
            )
            trail += (
                f"<span class='dash-chrome-badge'>{_b_ico_html}"
                f"{_html.escape(_badge)}</span>"
            )
        st.markdown('<div class="dash-chrome-bar"></div>', unsafe_allow_html=True)
        _need_actions = show_back_home or show_back_dashboard or show_cerca_pazienti
        if _need_actions:
            _right_w = 2.75 if show_cerca_pazienti and (show_back_home or show_back_dashboard) else 1.05
            _c_bc, _c_bk = st.columns([3.3, _right_w], gap="small")
        else:
            _c_bc = st.container()
            _c_bk = None
        with _c_bc:
            st.markdown(
                f"<div class='dash-chrome-trail'>{trail}</div>",
                unsafe_allow_html=True,
            )
        if _c_bk is not None:
            with _c_bk:
                if show_cerca_pazienti and (show_back_home or show_back_dashboard):
                    _a_cerca, _a_back = st.columns([1.7, 1.0], gap="small")
                    with _a_cerca:
                        if st.button(
                            "🔍 Cerca paziente",
                            key=f"{key_prefix}_cerca",
                            type="secondary",
                            width="stretch",
                            help="Apri I Miei Pazienti",
                        ):
                            _vai_pagina_chrome("👥 I Miei Pazienti")
                    with _a_back:
                        if show_back_home:
                            if st.button(
                                "◀ Home",
                                key=f"{key_prefix}_home",
                                type="secondary",
                                width="stretch",
                                help="Torna alla Home" if not session_user_is_admin() else "Gestione utenti",
                            ):
                                go_admin_hub_or_home()
                        elif show_back_dashboard:
                            if st.button(
                                "◀ Dashboard",
                                key=f"{key_prefix}_dash",
                                type="secondary",
                                width="stretch",
                                help="Dashboard paziente",
                            ):
                                _pid = st.session_state.get("paziente_corrente")
                                if _pid:
                                    UIComponents._reset_vista_dashboard_paziente(_pid)
                                    st.rerun()
                elif show_back_home and show_back_dashboard:
                    b1, b2 = st.columns(2, gap="small")
                    with b1:
                        if st.button(
                            "◀ Home",
                            key=f"{key_prefix}_home",
                            type="secondary",
                            width="stretch",
                            help="Torna alla Home",
                        ):
                            go_admin_hub_or_home()
                    with b2:
                        if st.button(
                            "◀ Dash",
                            key=f"{key_prefix}_dash",
                            type="secondary",
                            width="stretch",
                            help="Dashboard paziente",
                        ):
                            _pid = st.session_state.get("paziente_corrente")
                            if _pid:
                                UIComponents._reset_vista_dashboard_paziente(_pid)
                                st.rerun()
                elif show_cerca_pazienti:
                    if st.button(
                        "🔍 Cerca paziente",
                        key=f"{key_prefix}_cerca",
                        type="secondary",
                        width="stretch",
                        help="Apri I Miei Pazienti",
                    ):
                        _vai_pagina_chrome("👥 I Miei Pazienti")
                elif show_back_home:
                    if st.button(
                        "◀ Home",
                        key=f"{key_prefix}_home",
                        type="secondary",
                        width="stretch",
                        help="Torna alla Home" if not session_user_is_admin() else "Gestione utenti",
                    ):
                        go_admin_hub_or_home()
                elif show_back_dashboard:
                    if st.button(
                        "◀ Dashboard",
                        key=f"{key_prefix}_dash",
                        type="secondary",
                        width="stretch",
                        help="Dashboard paziente",
                    ):
                        _pid = st.session_state.get("paziente_corrente")
                        if _pid:
                            UIComponents._reset_vista_dashboard_paziente(_pid)
                            st.rerun()
        if meta:
            UIComponents.render_dash_page_intro(meta)
        if guide_title and guide_body:
            with st.expander(guide_title, expanded=False):
                st.markdown(guide_body)

    @staticmethod
    def _chrome_for_sidebar_page(pagina_corrente: str) -> dict | None:
        """Spec chrome per pagine sidebar (esclusi Home e Dashboard)."""
        user = st.session_state.get("user") or {}
        ruolo = user.get("ruolo")
        has_paz = bool(st.session_state.get("paziente_corrente"))
        if pagina_corrente == "👥 Gestione Utenti":
            if ruolo in ("operatore", "supervisore"):
                return {
                    "title": "Il Mio Profilo",
                    "icon": "👤",
                    "meta": "Dati account · API key · documenti e firma",
                    "guide_title": None,
                    "guide_body": None,
                    "tone": "tone-generali",
                    "show_back_dashboard": has_paz,
                }
            return {
                "title": "Gestione utenti",
                "icon": "👥",
                "meta": "Casella · account · documenti — non i pazienti clinici",
                "guide_title": "Guida",
                "guide_key": "gestione_utenti",
                "tone": "tone-generali",
                "show_back_dashboard": False,
                "show_back_home": ruolo != "admin",
            }
        specs = {
            "👥 I Miei Pazienti": {
                "title": "I Miei Pazienti",
                "icon": "👥",
                "meta": "Elenco pazienti assegnati · apri la cartella clinica",
                "guide_title": None,
                "tone": "tone-generali",
            },
            "🔍 Cerca Paziente": {
                "title": "Cerca Paziente",
                "icon": "🔍",
                "meta": "Trova un codice P- e apri la dashboard",
                "guide_title": "Guida",
                "guide_key": "cerca_paziente",
                "tone": "tone-generali",
            },
            "👤 Nuovo Paziente": {
                "title": "Nuovo Paziente",
                "icon": "👤",
                "meta": "Registrazione codice anonimo e dati clinici iniziali",
                "guide_title": None,
                "guide_key": None,
                "tone": "tone-generali",
            },
            "🎙️ Nuovo Colloquio": {
                "title": "Nuovo Colloquio",
                "icon": "🎙️",
                "meta": "Seduta clinica · ETL cognitivo · storico",
                "guide_title": "Guida rapida",
                "guide_key": "nuovo_colloquio",
                "tone": "tone-soap",
                "show_back_dashboard": True,
            },
            "💾 Backup": {
                "title": "Backup",
                "icon": "💾",
                "meta": "Copia di sicurezza · ripristino · pulizia",
                "guide_title": "Guida",
                "guide_key": "backup",
                "tone": "tone-strumentali",
            },
            "📚 Gestione Apprendimenti": {
                "title": "Apprendimenti AI",
                "icon": "📚",
                "meta": "Correzioni dei professionisti all’AI (non le validazioni SOAP)",
                "guide_title": "Guida",
                "guide_key": "apprendimenti",
                "tone": "tone-clinici",
            },
            "🛡️ Dashboard Compliance": {
                "title": "Compliance GDPR",
                "icon": "🛡️",
                "meta": "Scenario B · APS titolare · stato utenti e documenti",
                "guide_title": None,
                "guide_key": None,
                "tone": "tone-clinici",
            },
            "🔬 Gestione Fasi": {
                "title": "Gestione Fasi",
                "icon": "🔬",
                "meta": "Fase 1 sandbox · Fase 2 validazione clinica",
                "guide_title": None,
                "guide_key": None,
                "tone": "tone-strumentali",
            },
            "Statistiche": {
                "title": "Statistiche",
                "icon": "📊",
                "meta": "Acquisizione · costi API · pipeline AI · enrollment",
                "guide_title": None,
                "guide_key": None,
                "tone": "tone-clinici",
            },
            "💬 Sessione Dialogo": {
                "title": "Sessione Dialogo",
                "icon": "💬",
                "meta": "Dialogo clinico in tempo reale con il paziente selezionato",
                "guide_title": None,
                "guide_key": None,
                "tone": "tone-soap",
            },
        }
        out = specs.get(pagina_corrente)
        if out and pagina_corrente == "👤 Nuovo Paziente":
            fase = (user.get("fase_progetto") or "").strip()
            if not fase:
                fase = (st.session_state.get("user_fase_progetto") or "").strip()
            if fase == "Fase 1":
                out = {
                    **out,
                    "title": "Crea Paziente Demo",
                    "icon": "🎮",
                    "meta": "Fase 1 sandbox · dati inventati · zero rischio GDPR",
                }
        return out

    @staticmethod
    def _resolve_guide_body(guide_key: str | None) -> str | None:
        if not guide_key:
            return None
        _map = {
            "miei_pazienti": UIComponents.get_readme_miei_pazienti,
            "cerca_paziente": UIComponents.get_readme_cerca_paziente,
            "nuovo_colloquio": UIComponents.get_readme_nuovo_colloquio,
            "gestione_utenti": UIComponents.get_readme_gestione_utenti,
            "backup": UIComponents.get_readme_backup,
            "apprendimenti": UIComponents.get_readme_gestione_apprendimenti,
        }
        fn = _map.get(guide_key)
        if not fn:
            return None
        try:
            return fn()
        except Exception:
            return None

    @staticmethod
    def render_sidebar_page_chrome_if_needed() -> bool:
        """
        Se la pagina corrente è una voce sidebar (non Home/Dashboard),
        disegna il chrome moderno. Ritorna True se ha gestito la barra.
        """
        pagina = st.session_state.get("pagina_corrente", "🏠 Home")
        if pagina in ("🏠 Home", "📊 Dashboard Paziente"):
            return False
        spec = UIComponents._chrome_for_sidebar_page(pagina)
        if not spec:
            return False
        has_paz = bool(st.session_state.get("paziente_corrente"))
        # Con paziente in sessione: Home + Dash (come la vecchia barra mobile), salvo override nella spec
        show_dash = spec.get("show_back_dashboard", has_paz)
        if show_dash is None:
            show_dash = has_paz
        show_home = spec.get("show_back_home", True)
        if show_home is None:
            show_home = True
        _safe_key = "".join(c if c.isalnum() else "_" for c in pagina)[:48]
        UIComponents.render_app_page_chrome(
            spec["title"],
            icon=spec.get("icon") or "",
            meta=spec.get("meta"),
            guide_title=spec.get("guide_title"),
            guide_body=UIComponents._resolve_guide_body(spec.get("guide_key")),
            show_back_home=bool(show_home),
            show_back_dashboard=bool(show_dash),
            tone=spec.get("tone") or "tone-generali",
            key_prefix=f"appchrome_{_safe_key}",
        )
        return True

    @staticmethod
    def _dashboard_sub_meta() -> dict:
        """label + icona per ogni sottopagina dashboard."""
        return {
            "generali": {
                "timeline": ("Timeline Clinica", "📅"),
                "tutte_analisi": ("Tutte le Analisi", "📋"),
                "antropometrici": ("Antropometrici", "📏"),
                "codici_vas": ("Codici & VAS", "🏷️"),
                "soap": ("Analisi SOAP", "🧠"),
                "condividi": ("Condividi", "👥"),
            },
            "strumentali": {
                "hrv": ("HRV Neuro", "❤️"),
                "posturale": ("Posturale", "🚶"),
                "nodi": ("Acquisizione Nodi", "🔬"),
                "ptf": ("Analisi rete (PTF)", "📈"),
                "myoton": ("MYOTON Analysis", "💪"),
            },
            "clinici": {
                "metriche": ("Metriche Vitali", "📊"),
                "ematochimici": ("Dati Ematochimici", "🩸"),
                "scale": ("Scale di Valutazione", "📋"),
                "referti": ("Analisi e Referti", "🔬"),
                "score": ("Score Complessità", "🎯"),
            },
        }

    @staticmethod
    def _dashboard_sub_labels() -> dict:
        return {
            blocco: {k: v[0] for k, v in pages.items()}
            for blocco, pages in UIComponents._dashboard_sub_meta().items()
        }

    @staticmethod
    def _soap_tile_path_meta() -> tuple[str, str] | None:
        """Se si è dentro una mattonella SOAP, ritorna (label, icona) del livello corrente."""
        _tile = None
        _aid = st.session_state.get("analisi_selezionata")
        if _aid:
            _tile = st.session_state.get(f"soap_tile_sezione_{_aid}")
        if _tile in (None, "menu"):
            for _k, _v in list(st.session_state.items()):
                if str(_k).startswith("soap_tile_sezione_") and _v in (
                    "s",
                    "o",
                    "a",
                    "p",
                    "prescrizione",
                    "tutto",
                ):
                    _tile = _v
                    break
        _map = {
            "s": ("S · Soggettivo", "🗣️"),
            "o": ("O · Obiettivo", "🔍"),
            "a": ("A · Assessment", "🧩"),
            "p": ("P · Plan", "📝"),
            "prescrizione": ("Prescrizione", "💊"),
            "tutto": ("Vista completa", "📑"),
        }
        if _tile in _map:
            return _map[_tile]
        return None

    @staticmethod
    def render_dashboard_chrome(
        paziente_id: str,
        blocco: str,
        subpage: str | None,
        *,
        key_prefix_root: str = "mbnav_back",
    ) -> None:
        """
        Barra L0: percorso gerarchico (icone + chip colorato) a sinistra, Indietro a destra.
        """
        import html as _html

        UIComponents.ensure_dash_chrome_css()
        try:
            from core.hub_tile_labels import (
                DEFAULT_HUB_TILE_LABELS as _lab_hub,
                ICONE_HUB_TILE as _icone_hub,
            )
        except Exception:
            _lab_hub = {
                "generali": "Dati generali",
                "strumentali": "Dati strumentali",
                "clinici": "Dati clinici",
            }
            _icone_hub = {"generali": "👤", "strumentali": "🔬", "clinici": "📊"}
        _blocco_meta = {
            "generali": (_lab_hub.get("generali", "Dati generali"), _icone_hub.get("generali", "👤"), "tone-generali"),
            "strumentali": (
                _lab_hub.get("strumentali", "Dati strumentali"),
                _icone_hub.get("strumentali", "🔬"),
                "tone-strumentali",
            ),
            "clinici": (_lab_hub.get("clinici", "Dati clinici"), _icone_hub.get("clinici", "📊"), "tone-clinici"),
        }
        _blocco_label, _blocco_ico, _blocco_tone = _blocco_meta.get(
            blocco, (blocco, "📍", "tone-generali")
        )
        parts: list[str] = []
        if subpage:
            _sub = UIComponents._dashboard_sub_meta().get(blocco, {}).get(subpage)
            if _sub:
                sub_label, sub_ico = _sub
            else:
                sub_label, sub_ico = str(subpage), "📍"
            tone = "tone-soap" if subpage == "soap" else _blocco_tone
            soap_deep = (
                UIComponents._soap_tile_path_meta() if subpage == "soap" else None
            )
            parts.append(
                f"<span class='dash-chrome-parent'>"
                f"<span class='dash-chrome-ico'>{_blocco_ico}</span>"
                f"{_html.escape(_blocco_label)}</span>"
            )
            parts.append("<span class='dash-chrome-sep'>›</span>")
            if soap_deep:
                deep_label, deep_ico = soap_deep
                parts.append(
                    f"<span class='dash-chrome-parent'>"
                    f"<span class='dash-chrome-ico'>{sub_ico}</span>"
                    f"{_html.escape(sub_label)}</span>"
                )
                parts.append("<span class='dash-chrome-sep'>›</span>")
                parts.append(
                    f"<span class='dash-chrome-current {tone}'>"
                    f"<span class='dash-chrome-ico'>{deep_ico}</span>"
                    f"{_html.escape(deep_label)}</span>"
                )
            else:
                parts.append(
                    f"<span class='dash-chrome-current {tone}'>"
                    f"<span class='dash-chrome-ico'>{sub_ico}</span>"
                    f"{_html.escape(sub_label)}</span>"
                )
        else:
            parts.append(
                f"<span class='dash-chrome-current {_blocco_tone}'>"
                f"<span class='dash-chrome-ico'>{_blocco_ico}</span>"
                f"{_html.escape(_blocco_label)}</span>"
            )
        trail_html = "".join(parts)
        st.markdown('<div class="dash-chrome-bar"></div>', unsafe_allow_html=True)
        _c_bc, _c_bk = st.columns([3.8, 1.05], gap="small")
        with _c_bc:
            st.markdown(
                f"<div class='dash-chrome-trail'>{trail_html}</div>",
                unsafe_allow_html=True,
            )
        with _c_bk:
            UIComponents._render_dashboard_back_buttons(
                paziente_id, blocco, subpage, key_prefix_root=key_prefix_root
            )

    @staticmethod
    def _reset_vista_dashboard_paziente(paziente_id: str) -> None:
        """Stessa logica del pulsante «Dashboard Paziente» in sidebar: vista riepilogo tre aree."""
        st.session_state.paziente_corrente = paziente_id
        if paziente_id:
            st.session_state["ultimo_paziente_clinica"] = paziente_id
        st.session_state.pagina_corrente = "📊 Dashboard Paziente"
        blocco_key = f"analisi_clinica_blocco_{paziente_id}"
        for k in [
            blocco_key,
            f"dashboard_subpage_generali_{paziente_id}",
            f"dashboard_subpage_strumentali_{paziente_id}",
            f"dashboard_subpage_clinici_{paziente_id}",
            f"codici_vas_metric_scope_{paziente_id}",
        ]:
            if k in st.session_state:
                del st.session_state[k]
        if "colloquio_da_visualizzare_soap" in st.session_state:
            del st.session_state["colloquio_da_visualizzare_soap"]
        if st.session_state.get("mostra_lista_analisi"):
            st.session_state.mostra_lista_analisi = False
        if "analisi_selezionata" in st.session_state:
            del st.session_state["analisi_selezionata"]
        if "lista_analisi_from_timeline" in st.session_state:
            del st.session_state["lista_analisi_from_timeline"]
        clear_return_stack(paziente_id)

    @staticmethod
    def _render_dashboard_back_buttons(
        paziente_id: str,
        blocco: str,
        subpage: str | None,
        *,
        key_prefix_root: str,
    ) -> None:
        """
        Pulsanti indietro dashboard (SOAP stack / torna al blocco / torna alle sezioni).
        key_prefix_root: es. ``sidebar_back`` o ``mbnav_back`` (chiavi Streamlit distinte).
        """
        blocco_key = f"analisi_clinica_blocco_{paziente_id}"
        _subpage_key = f"dashboard_subpage_{blocco}_{paziente_id}"
        try:
            from core.hub_tile_labels import DEFAULT_HUB_TILE_LABELS as _hub_defaults

            _blocco_label = _hub_defaults.get(blocco, blocco)
        except Exception:
            _blocco_label = {
                "generali": "Dati generali",
                "strumentali": "Dati strumentali",
                "clinici": "Dati clinici",
            }.get(blocco, blocco)

        if subpage:
            if (
                blocco == "generali"
                and subpage == "soap"
                and is_soap_drilldown(paziente_id, subpage)
            ):
                _ret_lbl = peek_return_label(paziente_id)
                if _ret_lbl:
                    _btn_lbl = (
                        f"◀ {_ret_lbl}"
                        if len(_ret_lbl) <= 34
                        else f"◀ {_ret_lbl[:31]}…"
                    )
                    if st.button(
                        "◀ Indietro",
                        key=f"{key_prefix_root}_soap_stack_{paziente_id}",
                        type="secondary",
                        width="stretch",
                        help=f"Ripristina la vista: {_ret_lbl}",
                    ):
                        pop_from_soap_drilldown(paziente_id)
                        st.rerun()
                else:
                    if st.button(
                        "◀ Indietro",
                        key=f"{key_prefix_root}_{paziente_id}_{blocco}_soap_drill",
                        type="secondary",
                        width="stretch",
                        help=f"Torna a {_blocco_label}",
                    ):
                        clear_return_stack(paziente_id)
                        if _subpage_key in st.session_state:
                            st.session_state[_subpage_key] = None
                        st.session_state.pop("colloquio_da_visualizzare_soap", None)
                        st.session_state.pop("analisi_selezionata", None)
                        st.rerun()
            else:
                if st.button(
                    "◀ Indietro",
                    key=f"{key_prefix_root}_{paziente_id}_{blocco}",
                    type="secondary",
                    width="stretch",
                    help=f"Torna a {_blocco_label}",
                ):
                    clear_return_stack(paziente_id)
                    if _subpage_key in st.session_state:
                        st.session_state[_subpage_key] = None
                    st.rerun()
        else:
            if st.button(
                "◀ Indietro",
                key=f"{key_prefix_root}_sezioni_{paziente_id}",
                type="secondary",
                width="stretch",
                help="Torna alle sezioni dashboard",
            ):
                clear_return_stack(paziente_id)
                st.session_state[blocco_key] = None
                for k in [
                    f"dashboard_subpage_generali_{paziente_id}",
                    f"dashboard_subpage_strumentali_{paziente_id}",
                    f"dashboard_subpage_clinici_{paziente_id}",
                ]:
                    if k in st.session_state:
                        st.session_state[k] = None
                st.rerun()

    @staticmethod
    def mostra_barra_nav_mobile_area_principale():
        """
        Barra in alto nell'area principale: stessi comandi «indietro» della sidebar quando servono,
        più scorciatoie Home / Dashboard. Utile su cellulare con menu laterale chiuso.
        """
        if not st.session_state.get("logged_in"):
            return

        pagina_corrente = st.session_state.get("pagina_corrente", "🏠 Home")
        paziente_id = st.session_state.get("paziente_corrente")

        # --- Dashboard paziente (con paziente selezionato) ---
        if pagina_corrente == "📊 Dashboard Paziente":
            if not paziente_id:
                return
            blocco_key = f"analisi_clinica_blocco_{paziente_id}"
            blocco = st.session_state.get(blocco_key)
            if blocco:
                subpage = None
                if blocco == "generali":
                    subpage = st.session_state.get(f"dashboard_subpage_generali_{paziente_id}")
                elif blocco == "strumentali":
                    subpage = st.session_state.get(f"dashboard_subpage_strumentali_{paziente_id}")
                elif blocco == "clinici":
                    subpage = st.session_state.get(f"dashboard_subpage_clinici_{paziente_id}")

                UIComponents.render_dashboard_chrome(
                    paziente_id, blocco, subpage, key_prefix_root="mbnav_back"
                )
                return

            # Vista riepilogo (hub tre aree): titolo + codice paziente in evidenza
            # accanto a «Dashboard», Cerca affiancato a Home. Niente meta sotto:
            # le KPI partono subito sotto la barra chrome.
            UIComponents.render_app_page_chrome(
                "Dashboard",
                icon="📊",
                badge=str(paziente_id or "—"),
                badge_icon="🆔",
                meta=None,
                show_back_home=True,
                show_back_dashboard=False,
                show_cerca_pazienti=True,
                tone="tone-generali",
                key_prefix="dashhub",
            )
            return

        # --- Pagine sidebar: chrome moderno (titolo + Indietro + meta/guida) ---
        if UIComponents.render_sidebar_page_chrome_if_needed():
            return

        # --- Fallback (pagine non mappate): Home e/o Dashboard ---
        _adm = session_user_is_admin()
        _home_target = "👥 Gestione Utenti" if _adm else "🏠 Home"
        need_home = pagina_corrente != _home_target and pagina_corrente != "🏠 Home"
        if _adm:
            need_home = pagina_corrente != "👥 Gestione Utenti"
            need_dash = False
        else:
            need_dash = bool(paziente_id) and pagina_corrente != "📊 Dashboard Paziente"

        if not need_home and not need_dash:
            return

        st.divider()

        if need_home and need_dash:
            c1, c2 = st.columns(2)
            with c1:
                if st.button(
                    "◀ Home",
                    key="mbnav_tohome_split",
                    type="secondary",
                    width="stretch",
                    help="Torna alla Home",
                ):
                    go_admin_hub_or_home()
            with c2:
                if st.button(
                    "◀ Dashboard",
                    key="mbnav_todash_split",
                    type="secondary",
                    width="stretch",
                    help="Dashboard paziente (vista riepilogo)",
                ):
                    _pid = st.session_state.get("paziente_corrente")
                    if _pid:
                        UIComponents._reset_vista_dashboard_paziente(_pid)
                        st.rerun()
        elif need_home:
            if st.button(
                "◀ Gestione utenti" if _adm else "◀ Torna alla Home",
                key="mbnav_tohome_only",
                type="secondary",
                width="stretch",
                help="Gestione utenti" if _adm else "Come «Torna alla Home» nella sidebar",
            ):
                go_admin_hub_or_home()
        else:
            if st.button(
                "◀ Torna alla Dashboard paziente",
                key="mbnav_todash_home",
                type="secondary",
                width="stretch",
                help="Come «Dashboard Paziente» nella sidebar",
            ):
                UIComponents._reset_vista_dashboard_paziente(paziente_id)
                st.rerun()
    
    @staticmethod
    def _resolve_asset(*names: str):
        """Trova un asset immagine dalla cwd o dalla root progetto (aNETomy/)."""
        from pathlib import Path
        try:
            from core.config import Config
            roots = [Path.cwd(), Path(Config._PROJECT_ROOT)]
        except Exception:
            roots = [Path.cwd(), Path(__file__).resolve().parent.parent]
        for name in names:
            for root in roots:
                cand = root / name
                if cand.is_file():
                    return str(cand.resolve())
            if Path(name).is_file():
                return str(Path(name).resolve())
        return None

    @staticmethod
    def _load_logo_anetomy():
        """Percorso logo aNETomy (senza cache: così i file aggiornati compaiono subito)."""
        return UIComponents._resolve_asset("logo_anetomy_W.png")

    @staticmethod
    def _load_logo_partner():
        """Percorso loghi partner (`Loghi_partner.png` in root aNETomy/)."""
        return UIComponents._resolve_asset("Loghi_partner.png")
    
    @staticmethod
    def mostra_header_app():
        """Mostra SOLO il logo dell'applicazione - RIMOSSO dalla home"""
        # Non mostra più nulla, il logo è ora nella sidebar
        pass

    @staticmethod
    def _render_sidebar_api_key_gestione(auth_manager) -> None:
        """Stato API Key + link all'area utente (modifica chiave nel profilo)."""
        from core.api_key_manager import APIKeyManager

        user = st.session_state.get("user") or {}
        if not user:
            st.caption("Accedi per vedere lo stato API Key.")
            return

        attiva = APIKeyManager.is_api_key_configured()
        st.session_state.api_key_configured_cache = attiva

        if attiva:
            chip_bg, chip_bd, chip_fg, chip_dot = (
                "rgba(16,185,129,0.14)",
                "rgba(52,211,153,0.45)",
                "#a7f3d0",
                "#34d399",
            )
            stato = "Attiva"
        else:
            chip_bg, chip_bd, chip_fg, chip_dot = (
                "rgba(245,158,11,0.14)",
                "rgba(251,191,36,0.45)",
                "#fde68a",
                "#fbbf24",
            )
            stato = "Non attiva"

        st.markdown(
            f"""
            <div style="
                display:flex;align-items:center;gap:0.45rem;
                margin:0.15rem 0 0.5rem 0;padding:0.4rem 0.55rem;border-radius:10px;
                background:{chip_bg};border:1px solid {chip_bd};
            ">
              <span style="width:7px;height:7px;border-radius:50%;background:{chip_dot};flex-shrink:0;"></span>
              <span style="color:{chip_fg};font-size:0.8rem;font-weight:650;">
                API Key Gemini · {stato}
              </span>
            </div>
            """,
            unsafe_allow_html=True,
        )

        user_role = user.get("ruolo", "")
        btn_label = "Gestisci nel profilo" if user_role != "admin" else "Gestisci in Gestione Utenti"
        if st.button(btn_label, key="sidebar_api_key_goto_profilo", width="stretch"):
            _pid = st.session_state.get("paziente_corrente")
            if _pid:
                clear_return_stack(_pid)
            # Stessa pagina per tutti: profilo personale / gestione utenti
            st.session_state.pagina_corrente = "👥 Gestione Utenti"
            st.rerun()

    @staticmethod
    def mostra_sidebar_navigazione(auth_manager):
        """Mostra la sidebar di navigazione con logo e logout"""
        with st.sidebar:
            # Sidebar compatta: meno spazio tra le sezioni
            st.markdown("""
            <style>
            [data-testid="stSidebar"] .stMarkdown { margin-bottom: 0.15rem !important; }
            [data-testid="stSidebar"] .stMarkdown h2 { margin-top: 0.4rem !important; margin-bottom: 0.35rem !important; font-size: 1rem !important; }
            [data-testid="stSidebar"] hr { margin-top: 0.35rem !important; margin-bottom: 0.35rem !important; }
            [data-testid="stSidebar"] [data-testid="stVerticalBlock"] > div { gap: 0.25rem !important; }
            </style>
            """, unsafe_allow_html=True)
            # LOGO nella sidebar - Centrato e più grande (con cache)
            col1, col2, col3 = st.columns([0.5, 4, 0.5])
            with col2:
                logo_path = UIComponents._load_logo_anetomy()
                if logo_path:
                    try:
                        st.image(logo_path, width=500)
                    except:
                        # Fallback: mostra testo
                        st.markdown("""
                        <div style="text-align: center; margin-bottom: 1rem;">
                            <h3 style="color: #2E86AB; margin-bottom: 0.5rem;">aNETomy®</h3>
                            <p style="color: #666; font-size: 0.9rem;">Clinic AI System</p>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    # Fallback: mostra testo
                    st.markdown("""
                    <div style="text-align: center; margin-bottom: 1rem;">
                        <h3 style="color: #2E86AB; margin-bottom: 0.5rem;">aNETomy®</h3>
                        <p style="color: #666; font-size: 0.9rem;">Clinic AI System</p>
                    </div>
                    """, unsafe_allow_html=True)
            
            # LOGO PARTNER sotto il logo anetomy - Centrato e più grande
            col1, col2, col3 = st.columns([0.5, 4, 0.5])
            with col2:
                st.markdown("""
                <div style="text-align: center; margin-bottom: 0rem;">
                    <p style="color: #666; font-size: 0.8rem; font-style: italic; margin-bottom: 0.1rem; max-width: 420px; margin-left: auto; margin-right: auto;">in collaborazione con:</p>
                </div>
                """, unsafe_allow_html=True)
                
                # Verifica se il file esiste prima di caricarlo (con cache)
                logo_partner_path = UIComponents._load_logo_partner()
                if logo_partner_path:
                    try:
                        # L'immagine è molto grande (6396x1859), riduciamo la larghezza per adattarla alla sidebar
                        st.image(logo_partner_path, width=400)
                    except Exception as e:
                        st.error(f"Errore caricamento logo partner: {e}")
                        # Fallback: prova a caricare con PIL e ridimensionare
                        try:
                            from PIL import Image
                            img = Image.open(logo_partner_path)
                            # Ridimensiona mantenendo le proporzioni
                            max_width = 400
                            ratio = max_width / img.width
                            new_height = int(img.height * ratio)
                            img_resized = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
                            st.image(img_resized)
                        except Exception as e2:
                            st.error(f"Errore anche nel fallback: {e2}")
                else:
                    st.warning("⚠️ Logo partner non trovato (Loghi_partner.png)")
                
                st.markdown("<div style='margin-top: 0.25rem;'></div>", unsafe_allow_html=True)
            
            # Home / Hub in alto, subito sotto i loghi
            pagina_corrente = st.session_state.get('pagina_corrente', '🏠 Home')
            _is_admin = session_user_is_admin()
            if _is_admin:
                _hub = "👥 Gestione Utenti"
                btn_home_type = "primary" if pagina_corrente == _hub else "secondary"
                if st.button(
                    "👥 Gestione utenti",
                    key="home_button_nav",
                    help="Casella, account, documenti e log — area principale admin",
                    width="stretch",
                    type=btn_home_type,
                ):
                    go_admin_hub_or_home()
            else:
                btn_home_type = "primary" if pagina_corrente == "🏠 Home" else "secondary"
                if st.button("🏠 Torna alla Home", key="home_button_nav", help="Torna alla Home", width='stretch', type=btn_home_type):
                    if pagina_corrente != "🏠 Home":
                        prepare_session_for_clinica_home_navigation()
                        _pid_home = st.session_state.get("paziente_corrente")
                        if _pid_home:
                            clear_return_stack(_pid_home)
                        st.session_state.pagina_corrente = "🏠 Home"
                        st.rerun()
            st.markdown("<div style='margin-bottom: 0.2rem;'></div>", unsafe_allow_html=True)

            # Contesto paziente / colloquio: non per admin piattaforma
            paziente_id_sidebar = (
                None
                if _is_admin
                else st.session_state.get("paziente_corrente")
            )
            if not paziente_id_sidebar:
                for k in ('sidebar_paziente_id', 'sidebar_rete_nodi', 'sidebar_rete_ok'):
                    if k in st.session_state:
                        del st.session_state[k]
            if paziente_id_sidebar:
                rete_nodi = st.session_state.get('sidebar_rete_nodi')
                rete_ok = st.session_state.get('sidebar_rete_ok', False)
                rete_text = f"Rete: {rete_nodi} nodi ✅" if (rete_nodi is not None and rete_ok) else "Rete: —"
                st.markdown(f"""
                <div style="background: rgba(38,39,48,0.9); padding: 8px 12px; border-radius: 8px; border-left: 4px solid #FF4B4B; margin-bottom: 8px;">
                    <div style="color: #FF4B4B; font-weight: 600; font-size: 0.95rem;">🆔 {paziente_id_sidebar}</div>
                    <div style="color: #aaa; font-size: 0.8rem;">{rete_text}</div>
                </div>
                """, unsafe_allow_html=True)
                # Call to Action primaria: Nuovo Colloquio sempre rosso (non cambia colore)
                st.markdown('<div class="sidebar-nuovo-colloquio-marker" style="display:none;"></div>', unsafe_allow_html=True)
                with st.container(key="sidebar_nuovo_colloquio_rosso"):
                    def _nav_nuovo_colloquio_sidebar(_pid=paziente_id_sidebar) -> None:
                        """on_click: niente mid-run ``st.rerun()`` (ghost hub KPI su Nuovo Colloquio)."""
                        if _pid:
                            clear_return_stack(_pid)
                        st.session_state.pagina_corrente = "🎙️ Nuovo Colloquio"

                    st.button(
                        "🎙️ Nuovo Colloquio",
                        key="nav_nuovo_colloquio_top",
                        width="stretch",
                        type="secondary",
                        on_click=_nav_nuovo_colloquio_sidebar,
                    )
                st.markdown("<hr style='margin: 0.35rem 0;'>", unsafe_allow_html=True)
            
            # Controlli dashboard paziente (senza titolo «Analisi Dati»)
            if (not _is_admin) and st.session_state.get('paziente_corrente'):
                paziente_id = st.session_state.get('paziente_corrente')
                # Scorciatoia hub (anche se sei in un’area / sottopagina)
                btn_dash_type = "primary" if pagina_corrente == "📊 Dashboard Paziente" else "secondary"
                if st.button(
                    "📊 Dashboard Paziente",
                    key="nav_dashboard_paziente",
                    width="stretch",
                    type=btn_dash_type,
                    help="Torna alla dashboard principale (vista riepilogo)",
                ):
                    UIComponents._reset_vista_dashboard_paziente(paziente_id)
                    st.rerun()
                
                # Contesto "Sei in" e link rapidi quando si è in Dashboard
                if pagina_corrente == "📊 Dashboard Paziente" and paziente_id:
                    blocco_key = f"analisi_clinica_blocco_{paziente_id}"
                    blocco = st.session_state.get(blocco_key)
                    subpage = None
                    if blocco == "generali":
                        subpage = st.session_state.get(f"dashboard_subpage_generali_{paziente_id}")
                    elif blocco == "strumentali":
                        subpage = st.session_state.get(f"dashboard_subpage_strumentali_{paziente_id}")
                    elif blocco == "clinici":
                        subpage = st.session_state.get(f"dashboard_subpage_clinici_{paziente_id}")
                    if blocco:
                        try:
                            from core.hub_tile_labels import DEFAULT_HUB_TILE_LABELS as _hub_defaults

                            _blocco_label = _hub_defaults.get(blocco, blocco)
                        except Exception:
                            _blocco_label = {"generali": "Dati generali", "strumentali": "Dati strumentali", "clinici": "Dati clinici"}.get(blocco, blocco)
                        if subpage:
                            sub_label = UIComponents._dashboard_sub_labels().get(blocco, {}).get(
                                subpage, subpage
                            )
                            st.caption(f"**Sei in:** {_blocco_label} › {sub_label}")
                        else:
                            st.caption(f"**Sei in:** {_blocco_label}")
                        # Ambito conteggio Codici & VAS (stesso session_state della pagina principale)
                        if blocco == "generali" and subpage == "codici_vas":
                            _cv_scope_k = f"codici_vas_metric_scope_{paziente_id}"
                            _cur_cv = st.session_state.get(_cv_scope_k, "all")
                            _mod_cv = st.session_state.get(f"codici_vas_modalita_{paziente_id}", "")
                            _show_reg = "OSIICS" in str(_mod_cv)
                            if not _show_reg and _cur_cv in (
                                "permanenti",
                                "sintomi",
                                "regioni",
                            ):
                                _cur_cv = "all"
                                st.session_state[_cv_scope_k] = "all"
                            elif _show_reg and _cur_cv in ("permanenti", "baseline_cronica"):
                                _cur_cv = "all"
                                st.session_state[_cv_scope_k] = "all"
                            st.caption("**Ambito riepilogo codici** (metriche in alto)")
                            _cols_cv = st.columns(3 if _show_reg else 2)

                            def _cv_set(v):
                                st.session_state[_cv_scope_k] = v

                            with _cols_cv[0]:
                                if st.button(
                                    "Tutte",
                                    key=f"sb_cvscope_{paziente_id}_all",
                                    type="primary" if _cur_cv == "all" else "secondary",
                                    width="stretch",
                                ):
                                    _cv_set("all")
                                    st.rerun()
                            with _cols_cv[1]:
                                if _show_reg:
                                    if st.button(
                                        "Seduta",
                                        key=f"sb_cvscope_{paziente_id}_sintomi",
                                        type="primary" if _cur_cv == "sintomi" else "secondary",
                                        width="stretch",
                                        help="OSIICS: classificazione seduta (senza body part)",
                                    ):
                                        _cv_set("sintomi")
                                        st.rerun()
                                else:
                                    # Standard ICD/ICF: filtro voci P1 attuali / P2 baseline.
                                    _cols_std = st.columns(2)
                                    with _cols_std[0]:
                                        if st.button(
                                            "P1 Attuali",
                                            key=f"sb_cvscope_{paziente_id}_motivo",
                                            type="primary" if _cur_cv == "motivo_seduta" else "secondary",
                                            width="stretch",
                                            help="Solo condizioni attuali (motivo consulto, VAS medio)",
                                        ):
                                            _cv_set("motivo_seduta")
                                            st.rerun()
                                    with _cols_std[1]:
                                        if st.button(
                                            "P2 Baseline",
                                            key=f"sb_cvscope_{paziente_id}_baseline",
                                            type="primary" if _cur_cv == "baseline_cronica" else "secondary",
                                            width="stretch",
                                            help="Solo baseline cronica / pregressi (SCC)",
                                        ):
                                            _cv_set("baseline_cronica")
                                            st.rerun()
                            if _show_reg:
                                with _cols_cv[2]:
                                    if st.button(
                                        "Regioni",
                                        key=f"sb_cvscope_{paziente_id}_regioni",
                                        type="primary" if _cur_cv == "regioni" else "secondary",
                                        width="stretch",
                                        help="OSIICS: voci con body part",
                                    ):
                                        _cv_set("regioni")
                                        st.rerun()
                        UIComponents._render_dashboard_back_buttons(
                            paziente_id,
                            blocco,
                            subpage,
                            key_prefix_root="sidebar_back",
                        )
                        # Link rapidi alle tre macro-aree (solo quando una sezione è già aperta)
                        st.markdown('<div class="sidebar-mondi-diagnostici"></div>', unsafe_allow_html=True)
                        col_g, col_s, col_c = st.columns(3)
                        with col_g:
                            st.markdown('<div style="height:3px; background:#2E86AB; border-radius:2px; margin-bottom:2px;"></div>', unsafe_allow_html=True)
                            if st.button("👤", key=f"sidebar_go_g_{paziente_id}", help="Dati generali", type="secondary"):
                                clear_return_stack(paziente_id)
                                st.session_state.pop("colloquio_da_visualizzare_soap", None)
                                st.session_state.pop("analisi_selezionata", None)
                                st.session_state[blocco_key] = "generali"
                                for k in [f"dashboard_subpage_generali_{paziente_id}", f"dashboard_subpage_strumentali_{paziente_id}", f"dashboard_subpage_clinici_{paziente_id}"]:
                                    if k in st.session_state:
                                        st.session_state[k] = None
                                st.rerun()
                        with col_s:
                            st.markdown('<div style="height:3px; background:#6f42c1; border-radius:2px; margin-bottom:2px;"></div>', unsafe_allow_html=True)
                            if st.button("🔬", key=f"sidebar_go_s_{paziente_id}", help="Dati strumentali", type="secondary"):
                                clear_return_stack(paziente_id)
                                st.session_state.pop("colloquio_da_visualizzare_soap", None)
                                st.session_state.pop("analisi_selezionata", None)
                                st.session_state[blocco_key] = "strumentali"
                                for k in [f"dashboard_subpage_generali_{paziente_id}", f"dashboard_subpage_strumentali_{paziente_id}", f"dashboard_subpage_clinici_{paziente_id}"]:
                                    if k in st.session_state:
                                        st.session_state[k] = None
                                st.rerun()
                        with col_c:
                            st.markdown('<div style="height:3px; background:#20c997; border-radius:2px; margin-bottom:2px;"></div>', unsafe_allow_html=True)
                            if st.button("📊", key=f"sidebar_go_c_{paziente_id}", help="Dati clinici", type="secondary"):
                                clear_return_stack(paziente_id)
                                st.session_state.pop("colloquio_da_visualizzare_soap", None)
                                st.session_state.pop("analisi_selezionata", None)
                                st.session_state[blocco_key] = "clinici"
                                for k in [f"dashboard_subpage_generali_{paziente_id}", f"dashboard_subpage_strumentali_{paziente_id}", f"dashboard_subpage_clinici_{paziente_id}"]:
                                    if k in st.session_state:
                                        st.session_state[k] = None
                                st.rerun()
            
            # Navigazione (operatori/supervisori). Admin: un solo ingresso in alto «Gestione utenti».
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None

            if user_role != "admin":
                st.markdown("## 🧭 Navigazione")
                link_button_compat(
                    "App Anagrafica",
                    url=append_session_query_param(
                        anagrafica_app_base_url(), st.session_state.get("session_token")
                    ),
                    type="teal",
                    use_container_width=True,
                    open_in_new_tab=False,
                )

                btn_miei_type = "primary" if pagina_corrente == "👥 I Miei Pazienti" else "secondary"
                if st.button("👥 I Miei Pazienti", key="nav_miei_pazienti", width="stretch", type=btn_miei_type):
                    if pagina_corrente != "👥 I Miei Pazienti":
                        _pid_nav = st.session_state.get("paziente_corrente")
                        if _pid_nav:
                            clear_return_stack(_pid_nav)
                        st.session_state.pagina_corrente = "👥 I Miei Pazienti"
                        st.rerun()

            # Profilo account (operatore/supervisore); admin usa Gestione Utenti in Navigazione
            if user_role in ('operatore', 'supervisore'):
                try:
                    from ui.entitlements_ui import session_can as _nav_ent_can
                except Exception:
                    def _nav_ent_can(_k):  # noqa: ANN001
                        return True
                if _nav_ent_can("app.clinica.admin.users"):
                    btn_profilo_type = (
                        "primary" if pagina_corrente == "👥 Gestione Utenti" else "secondary"
                    )
                    if st.button(
                        "👤 Il Mio Profilo",
                        key="nav_mio_profilo",
                        width="stretch",
                        type=btn_profilo_type,
                    ):
                        if pagina_corrente != "👥 Gestione Utenti":
                            _pid_pr = st.session_state.get("paziente_corrente")
                            if _pid_pr:
                                clear_return_stack(_pid_pr)
                            st.session_state.pagina_corrente = "👥 Gestione Utenti"
                            st.rerun()
                # Messaggi admin non letti (operatore / supervisore)
                try:
                    _uid_fb = (st.session_state.get("user") or {}).get("user_id")
                    _n_fb = 0
                    if _uid_fb and auth_manager:
                        _ck_fb = f"feedback_admin_unread_{_uid_fb}"
                        _ct_fb = f"{_ck_fb}_time"
                        _now = time.time()
                        if _ck_fb not in st.session_state or (_now - st.session_state.get(_ct_fb, 0)) > 10:
                            _n_fb = int(
                                auth_manager.conta_messaggi_feedback_admin_non_letti(_uid_fb) or 0
                            )
                            st.session_state[_ck_fb] = _n_fb
                            st.session_state[_ct_fb] = _now
                        else:
                            _n_fb = int(st.session_state.get(_ck_fb, 0) or 0)
                    if _n_fb > 0:
                        st.markdown("---")
                        st.markdown("### 🔔 Messaggi")
                        st.warning(
                            f"**{_n_fb} messaggio/i** dall’amministratore da leggere."
                        )
                        if st.button(
                            "Apri messaggi nel profilo",
                            key="nav_apri_messaggi_admin",
                            type="primary",
                            width="stretch",
                        ):
                            try:
                                from ui import layout_kit as _lk_fb

                                _lk_fb.request_profilo_nav("Dati personali")
                            except Exception:
                                pass
                            _pid_pr = st.session_state.get("paziente_corrente")
                            if _pid_pr:
                                clear_return_stack(_pid_pr)
                            st.session_state.pagina_corrente = "👥 Gestione Utenti"
                            st.rerun()
                except Exception:
                    pass
            
            # Notifiche: contratti + casella (solo admin)
            if user_role == 'admin' and auth_manager:
                try:
                    # ✅ Cache per evitare query ripetute ad ogni rerun (cache di 10 secondi)
                    cache_key_contratti = 'contratti_pending_count'
                    cache_time_key = f'{cache_key_contratti}_time'
                    cache_key_inbox = 'admin_inbox_unread_count'
                    cache_time_inbox = f'{cache_key_inbox}_time'
                    cache_key_piano = 'admin_piano_pending_count'
                    cache_time_piano = f'{cache_key_piano}_time'
                    current_time = time.time()
                    cache_time = st.session_state.get(cache_time_key, 0)
                    
                    if cache_key_contratti not in st.session_state or (current_time - cache_time) > 10:
                        contratti_pending = auth_manager.get_contratti_pending()
                        contratti_in_attesa = len(contratti_pending) if contratti_pending else 0
                        st.session_state[cache_key_contratti] = contratti_in_attesa
                        st.session_state[cache_time_key] = current_time
                        st.session_state["contratti_pending_items"] = contratti_pending or []
                    else:
                        contratti_in_attesa = st.session_state[cache_key_contratti]
                        contratti_pending = st.session_state.get("contratti_pending_items") or []

                    cache_time_i = st.session_state.get(cache_time_inbox, 0)
                    if cache_key_inbox not in st.session_state or (current_time - cache_time_i) > 10:
                        try:
                            inbox_unread = auth_manager.conta_messaggi_inbox_admin_non_letti()
                            piano_pending = auth_manager.conta_richieste_piano_in_attesa()
                        except Exception:
                            inbox_unread, piano_pending = 0, 0
                        st.session_state[cache_key_inbox] = inbox_unread
                        st.session_state[cache_time_inbox] = current_time
                        st.session_state[cache_key_piano] = piano_pending
                        st.session_state[cache_time_piano] = current_time
                    else:
                        inbox_unread = st.session_state.get(cache_key_inbox, 0) or 0
                        piano_pending = st.session_state.get(cache_key_piano, 0) or 0
                    
                    if contratti_in_attesa > 0 or inbox_unread > 0 or piano_pending > 0:
                        st.markdown("---")
                        st.markdown("### 🔔 Notifiche")
                        if piano_pending > 0 or inbox_unread > 0:
                            st.warning(
                                f"**Casella:** {piano_pending} richiesta/e piano"
                                + (f" · {inbox_unread} messaggio/i non letti" if inbox_unread else "")
                            )
                            if st.button(
                                "Apri Casella utenti",
                                key="goto_inbox_admin_notifica",
                                width="stretch",
                            ):
                                _pid_i = st.session_state.get("paziente_corrente")
                                if _pid_i:
                                    clear_return_stack(_pid_i)
                                st.session_state.pagina_corrente = "👥 Gestione Utenti"
                                st.session_state.admin_inbox_tab_first = True
                                for k in (
                                    cache_key_inbox,
                                    cache_time_inbox,
                                    cache_key_piano,
                                    cache_time_piano,
                                ):
                                    st.session_state.pop(k, None)
                                st.rerun()
                        if contratti_in_attesa > 0:
                            st.warning(f"⚠️ **{contratti_in_attesa} documento/i in attesa di approvazione**")
                            st.caption(
                                "Dettaglio (versione corrente per tipo). In **Gestione utenti → Documenti** trovi i pulsanti "
                                "per Contratto, NDA, **Nomina** e **Integrazione**."
                            )
                            for row in contratti_pending:
                                tipo = row.get("tipo_documento") or ""
                                lbl = auth_manager.label_tipo_documento_approvazione(tipo)
                                nm = f"{(row.get('nome') or '').strip()} {(row.get('cognome') or '').strip()}".strip()
                                who = nm or row.get("username") or "?"
                                em = row.get("email") or ""
                                st.markdown(f"• **{who}** (`@{row.get('username', '')}`) — **{lbl}**")
                                if em:
                                    st.caption(em)
                            if st.button("📄 Vai a Contratto e GDPR", key="goto_contratti_notifica", width='stretch'):
                                _pid_c = st.session_state.get("paziente_corrente")
                                if _pid_c:
                                    clear_return_stack(_pid_c)
                                # Resta attivo su ogni rerun finché non esci da Gestione Utenti (vedi app.py)
                                st.session_state.pagina_corrente = "👥 Gestione Utenti"
                                st.session_state.admin_gdpr_tab_first = True
                                # Invalida conteggio notifica così si aggiorna dopo l'approvazione
                                for k in (
                                    "contratti_pending_count",
                                    "contratti_pending_count_time",
                                    "contratti_pending_items",
                                ):
                                    if k in st.session_state:
                                        del st.session_state[k]
                                st.rerun()
                except Exception as e:
                    # Ignora errori nelle notifiche per non bloccare la navigazione
                    pass
            
            # Sezione strumenti - DEVE essere prima di Configurazione (evidenziazione pagina corrente)
            if user_role in ['admin', 'supervisore', 'operatore']:
                st.markdown("---")
                st.markdown("## 🔧 Strumenti")

                try:
                    from ui.entitlements_ui import session_can as _ent_can
                except Exception:
                    def _ent_can(_k):  # noqa: ANN001
                        return True

                # Cache accesso apprendimenti (usata anche per mostrare Statistiche al supervisore Consulente Clinico)
                current_user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
                cache_key = f'can_access_apprendimenti_{current_user_id}'
                if cache_key not in st.session_state:
                    can_access_apprendimenti = False
                    if user_role == 'admin':
                        can_access_apprendimenti = True
                    elif user_role == 'supervisore':
                        if current_user_id and auth_manager:
                            try:
                                with auth_manager.db.get_connection() as conn:
                                    cursor = conn.cursor()
                                    cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (current_user_id,))
                                    result = cursor.fetchone()
                                    if result:
                                        tipo_supervisore = result[0]
                                        sottoruolo = result[1]
                                        if tipo_supervisore == 'Consulente Clinico':
                                            can_access_apprendimenti = True
                                        elif sottoruolo == 'Consulente Clinico':
                                            can_access_apprendimenti = True
                            except Exception as e:
                                print(f"⚠️ Errore verifica accesso apprendimenti: {e}")
                    st.session_state[cache_key] = can_access_apprendimenti
                else:
                    can_access_apprendimenti = st.session_state[cache_key]
                
                if user_role == 'admin':
                    for label, key, page, ent_key in [
                        # Gestione utenti è in Navigazione (hub Casella / account)
                        ("🛡️ Dashboard Compliance", "nav_dashboard_compliance", "🛡️ Dashboard Compliance", "app.clinica.admin.compliance"),
                        ("🔬 Gestione Fasi", "nav_gestione_fasi", "🔬 Gestione Fasi", "app.clinica.admin.phases"),
                        ("Statistiche", "nav_statistiche_analisi", "Statistiche", "app.clinica.admin.statistics"),
                    ]:
                        if not _ent_can(ent_key):
                            continue
                        btn_type = "primary" if pagina_corrente == page else "secondary"
                        if st.button(label, key=key, width='stretch', type=btn_type):
                            if pagina_corrente != page:
                                _pid_adm = st.session_state.get("paziente_corrente")
                                if _pid_adm and page != "📊 Dashboard Paziente":
                                    clear_return_stack(_pid_adm)
                                st.session_state.pagina_corrente = page
                                st.rerun()
                elif user_role in ['supervisore', 'operatore']:
                    if user_role == 'supervisore' and can_access_apprendimenti and _ent_can("app.clinica.admin.statistics"):
                        btn_stat_type = "primary" if pagina_corrente == "Statistiche" else "secondary"
                        if st.button("Statistiche", key="nav_statistiche_analisi_sup", width='stretch', type=btn_stat_type):
                            if pagina_corrente != "Statistiche":
                                _pid_st = st.session_state.get("paziente_corrente")
                                if _pid_st:
                                    clear_return_stack(_pid_st)
                                st.session_state.pagina_corrente = "Statistiche"
                                st.rerun()
                
                if _ent_can("app.clinica.admin.backup"):
                    btn_backup_type = "primary" if pagina_corrente == "💾 Backup" else "secondary"
                    if st.button("💾 Backup", key="nav_backup", width='stretch', type=btn_backup_type):
                        if pagina_corrente != "💾 Backup":
                            _pid_bk = st.session_state.get("paziente_corrente")
                            if _pid_bk:
                                clear_return_stack(_pid_bk)
                            st.session_state.pagina_corrente = "💾 Backup"
                            st.rerun()
                
                if can_access_apprendimenti and _ent_can("app.clinica.admin.learning"):
                    btn_appr_type = "primary" if pagina_corrente == "📚 Gestione Apprendimenti" else "secondary"
                    if st.button("📚 Gestione Apprendimenti", key="nav_gestione_apprendimenti", width='stretch', type=btn_appr_type):
                        if pagina_corrente != "📚 Gestione Apprendimenti":
                            _pid_ap = st.session_state.get("paziente_corrente")
                            if _pid_ap:
                                clear_return_stack(_pid_ap)
                            st.session_state.pagina_corrente = "📚 Gestione Apprendimenti"
                            st.rerun()
            
            # Configurazione API - DEVE essere DOPO Strumenti
            st.markdown("---")
            st.markdown("## ⚙️ Configurazione AI")
            UIComponents._render_sidebar_api_key_gestione(auth_manager)
            
            # Informazioni utente corrente (spostate qui, al posto della configurazione)
            st.markdown("---")
            if st.session_state.get('user'):
                user = st.session_state.user
                st.markdown(f"### 👤 {user['username']}")
                st.markdown(f"**Ruolo:** {user['ruolo']}")
                if (user.get("ruolo") or "").strip().lower() != "admin":
                    try:
                        from ui.entitlements_ui import render_plan_badge
                        render_plan_badge(compact=True)
                    except Exception:
                        pass
            
            # Bottone Logout
            st.markdown("---")
            if st.button("🚪 Logout", key="btn_logout", type="secondary", width='stretch'):
                if st.session_state.get('session_token'):
                    auth_manager.logout_user(st.session_state.session_token)
                
                # Reset session state - IMPORTANTE: rimuovi anche l'API key e stati di modifica
                st.session_state.logged_in = False
                st.session_state.user = None
                st.session_state.session_token = None
                st.session_state.api_key = ""  # Pulisci API key al logout
                st.session_state.pagina_corrente = "👥 I Miei Pazienti"
                st.session_state.paziente_corrente = None
                
                # Pulisci stati di modifica utente
                if 'modifica_user_id' in st.session_state:
                    del st.session_state.modifica_user_id
                if 'modifica_user_data' in st.session_state:
                    del st.session_state.modifica_user_data
                if 'modifica_password_user' in st.session_state:
                    del st.session_state.modifica_password_user
                if 'modifica_password_username' in st.session_state:
                    del st.session_state.modifica_password_username
                if 'admin_gdpr_tab_first' in st.session_state:
                    del st.session_state.admin_gdpr_tab_first
                
                if redirect_to_unified_access_page(reason="Logout effettuato. Torno alla schermata di accesso unificata."):
                    st.stop()
                st.success("Logout effettuato con successo!")
                st.rerun()
    
    @staticmethod
    def mostra_info_paziente(paziente):
        """Mostra le informazioni del paziente in formato compatto"""
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric("Codice", paziente['id'])
        with col2:
            st.metric("Età", paziente['eta'] or "N/D")
        with col3:
            st.metric("Sesso", paziente['sesso'] or "N/D")
        with col4:
            st.metric("Data Visita", paziente['data_visita'] or "N/D")
    
    @staticmethod
    def mostra_analisi_soap(soap_analisi):
        """Mostra l'analisi SOAP in formato organizzato - CORRETTO"""
        if not soap_analisi:
            st.info("Nessuna analisi SOAP disponibile")
            return
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("### 🧠 Soggettivo")
            if 'subjective' in soap_analisi:
                soggettivo = soap_analisi['subjective']
                for key, value in soggettivo.items():
                    if value:
                        # Usa container invece di expander annidati
                        with st.container():
                            st.markdown(f"**{key.replace('_', ' ').title()}**")
                            st.write(value)
                            st.markdown("---")
            
            st.markdown("### 🎯 Assessment")
            if 'assessment' in soap_analisi:
                assessment = soap_analisi['assessment']
                if assessment.get('vas_medio'):
                    st.metric("VAS Medio", f"{assessment['vas_medio']}/10")
                if assessment.get('priorita_clinica'):
                    st.metric("Priorità Clinica", assessment['priorita_clinica'])
                if assessment.get('ipotesi_diagnostiche'):
                    st.write("**Ipotesi Diagnostiche:**")
                    for ipotesi in assessment['ipotesi_diagnostiche']:
                        st.write(f"• {ipotesi}")
        
        with col2:
            st.markdown("### 📊 Obiettivo")
            if 'objective' in soap_analisi:
                obiettivo = soap_analisi['objective']
                for key, value in obiettivo.items():
                    if value:
                        # Usa container invece di expander annidati
                        with st.container():
                            st.markdown(f"**{key.replace('_', ' ').title()}**")
                            st.write(value)
                            st.markdown("---")
            
            st.markdown("### 📝 Piano")
            if 'plan' in soap_analisi:
                plan = soap_analisi['plan']
                for key, value in plan.items():
                    if value:
                        st.write(f"**{key.replace('_', ' ').title()}:**")
                        if isinstance(value, list):
                            for item in value:
                                st.success(f"• {item}")
                        else:
                            st.success(value)
    
    @staticmethod
    def mostra_grafico_evolutivo(dati_evolutivi, tipo_dato="VAS"):
        """Mostra un grafico evolutivo dei dati"""
        if not dati_evolutivi or len(dati_evolutivi) < 2:
            st.info("Dati insufficienti per grafico evolutivo")
            return
        
        df = pd.DataFrame(dati_evolutivi)
        fig = px.line(df, x='data', y='valore', markers=True, 
                     title=f"Evoluzione {tipo_dato} nel Tempo",
                     height=300)
        st.plotly_chart(fig, width='stretch')
    
    @staticmethod
    def mostra_sezione_soap_alternativa(soap_analisi):
        """Alternativa per mostrare SOAP con tabs invece di expander"""
        if not soap_analisi:
            st.info("Nessuna analisi SOAP disponibile")
            return
        
        # Usa tabs invece di expander annidati
        tab1, tab2, tab3, tab4 = st.tabs(["🧠 Soggettivo", "📊 Obiettivo", "🎯 Assessment", "📝 Piano"])
        
        with tab1:
            if 'subjective' in soap_analisi:
                soggettivo = soap_analisi['subjective']
                for key, value in soggettivo.items():
                    if value:
                        st.markdown(f"**{key.replace('_', ' ').title()}**")
                        st.write(value)
                        st.markdown("---")
        
        with tab2:
            if 'objective' in soap_analisi:
                obiettivo = soap_analisi['objective']
                for key, value in obiettivo.items():
                    if value:
                        st.markdown(f"**{key.replace('_', ' ').title()}**")
                        st.write(value)
                        st.markdown("---")
        
        with tab3:
            if 'assessment' in soap_analisi:
                assessment = soap_analisi['assessment']
                for key, value in assessment.items():
                    if value:
                        st.markdown(f"**{key.replace('_', ' ').title()}**")
                        if isinstance(value, list):
                            for item in value:
                                st.write(f"• {item}")
                        else:
                            st.write(value)
                        st.markdown("---")
        
        with tab4:
            if 'plan' in soap_analisi:
                plan = soap_analisi['plan']
                for key, value in plan.items():
                    if value:
                        st.markdown(f"**{key.replace('_', ' ').title()}**")
                        if isinstance(value, list):
                            for item in value:
                                st.success(f"• {item}")
                        else:
                            st.success(value)
                        st.markdown("---")
    
    @staticmethod
    def mostra_header_utente():
        """Mostra informazioni utente nell'header"""
        if st.session_state.get('user'):
            user = st.session_state.user
            col1, col2, col3 = st.columns([3, 1, 1])
            
            with col1:
                st.write(f"**Utente:** {user['username']} | **Ruolo:** {user['ruolo']}")
            
            with col3:
                if st.button("🚪 Logout", key="btn_logout_alt", type="secondary", width='stretch'):
                    return True  # Indica che il logout è stato richiesto
            
            st.markdown("---")
        
        return False
    
    @staticmethod
    def mostra_readme_aiuto(titolo, contenuto, expanded=False, icona="📖"):
        """Mostra un README di aiuto in un expander"""
        with st.expander(f"{icona} {titolo}", expanded=expanded):
            st.markdown(contenuto)
    
    @staticmethod
    def get_readme_home():
        """Carica il README della Home"""
        readme_path = "docs/README_HOME.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_miei_pazienti():
        """Carica il README di I Miei Pazienti"""
        readme_path = "docs/README_MIEI_PAZIENTI.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_nuovo_paziente():
        """Carica il README di Nuovo Paziente"""
        readme_path = "docs/README_NUOVO_PAZIENTE.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_cerca_paziente():
        """Carica il README di Cerca Paziente"""
        readme_path = "docs/README_CERCA_PAZIENTE.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_dashboard():
        """Carica il README della Dashboard Paziente"""
        readme_path = "docs/README_DASHBOARD_PAZIENTE.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_nuovo_colloquio():
        """Carica il README di Nuovo Colloquio"""
        readme_path = "docs/README_NUOVO_COLLOQUIO.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_gestione_utenti():
        """Carica il README di Gestione Utenti"""
        readme_path = "docs/README_GESTIONE_UTENTI.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_backup():
        """Carica il README di Backup"""
        readme_path = "docs/README_BACKUP.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."
    
    @staticmethod
    def get_readme_gestione_apprendimenti():
        """Carica il README di Gestione Apprendimenti"""
        readme_path = "docs/README_GESTIONE_APPRENDIMENTI.md"
        if os.path.exists(readme_path):
            with open(readme_path, 'r', encoding='utf-8') as f:
                return f.read()
        return "📖 Guida non disponibile. Contatta l'amministratore."

    @staticmethod
    def _flowable_firma_png(png_bytes, max_w_cm=7.5, max_h_cm=2.5):
        """Flowable ReportLab con immagine firma, per inserirla negli spazi firma dei PDF contratto/NDA."""
        if not png_bytes:
            return None
        try:
            import io
            from reportlab.lib.units import cm
            from reportlab.lib.utils import ImageReader
            from reportlab.platypus import Image as RLImage

            buf = io.BytesIO(png_bytes)
            ir = ImageReader(buf)
            w0, h0 = ir.getSize()
            if not w0 or not h0:
                return None
            max_w = max_w_cm * cm
            max_h = max_h_cm * cm
            scale = min(max_w / w0, max_h / h0)
            buf.seek(0)
            return RLImage(buf, width=w0 * scale, height=h0 * scale)
        except Exception:
            return None

    @staticmethod
    def _firma_testuale_paragraph(ft: str, style):
        """Riga «Firmatario» per PDF (escape XML per ReportLab Paragraph)."""
        from xml.sax.saxutils import escape
        from ui.pdf_flowables import rl_paragraph

        t = (ft or "").strip()
        if not t:
            return None
        return rl_paragraph(
            f"<b>Firmatario (nome e cognome, leggibile):</b> {escape(t)}",
            style,
        )

    @staticmethod
    def _genera_nda_pdf(user_data=None, firma_ricevente_png=None, firma_testuale=None):
        """Genera il PDF dell'Accordo di Riservatezza e Tutela della Proprietà Intellettuale (NDA)

        firma_ricevente_png: bytes PNG opzionali — inseriti negli spazi «(Firma)» della Parte ricevente.
        firma_testuale: nome e cognome in chiaro sopra la firma grafica.
        """
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
            import io
            import os
            
            buffer = io.BytesIO()
            from core.pdf_standard_canvas import (
                make_standard_pdf_canvas_callback,
                suggested_top_margin_cm,
                suggested_bottom_margin_cm,
            )
            from core.pdf_branding import aps_contratto_nda_canvas_branding

            ud = user_data or {}
            canvas_ud = aps_contratto_nda_canvas_branding()
            logo_p = (canvas_ud.get("logo_personalizzato") or "").strip()
            has_logo = bool(logo_p and os.path.exists(logo_p))
            doc = SimpleDocTemplate(
                buffer, pagesize=A4,
                leftMargin=2 * cm, rightMargin=2 * cm,
                topMargin=suggested_top_margin_cm(has_logo) * cm,
                bottomMargin=suggested_bottom_margin_cm() * cm,
            )
            _cb = make_standard_pdf_canvas_callback(
                left_margin_cm=2, right_margin_cm=2, branding_user_data=canvas_ud if canvas_ud else None,
            )
            doc.onFirstPage = _cb
            doc.onLaterPages = _cb
            
            styles = getSampleStyleSheet()
            story = []
            
            # Stile per testo normale giustificato
            normal_justified_style = ParagraphStyle(
                'NormalJustified',
                parent=styles['Normal'],
                alignment=TA_JUSTIFY,
                fontSize=10,
                leading=12,  # Interlinea per migliorare la giustificazione
                spaceBefore=0,
                spaceAfter=6,
                leftIndent=0,
                rightIndent=0,
                firstLineIndent=0
            )
            
            # Titolo principale
            title_style = ParagraphStyle(
                'CustomTitle',
                parent=styles['Heading1'],
                fontSize=14,
                textColor=colors.HexColor('#1f2937'),
                spaceAfter=20,
                alignment=TA_CENTER,
                fontName='Helvetica-Bold'
            )
            story.append(Paragraph("ACCORDO DI RISERVATEZZA E DI TUTELA", title_style))
            story.append(Paragraph("DELLA PROPRIETÀ INTELLETTUALE", title_style))
            story.append(Paragraph("(NON-DISCLOSURE AGREEMENT)", title_style))
            story.append(Paragraph("Progetto \"aNETomy Clinic AI\" – FASE 1 (Demo e Test Tecnico)", ParagraphStyle('Subtitle', parent=styles['Normal'], fontSize=10, alignment=TA_CENTER)))
            story.append(Spacer(1, 15))
            
            story.append(Paragraph("Il presente Accordo di Riservatezza (di seguito, \"Accordo\") è stipulato", normal_justified_style))
            story.append(Spacer(1, 12))
            
            # Parti contraenti
            story.append(Paragraph("<b>TRA</b>", normal_justified_style))
            story.append(Spacer(1, 8))
            
            story.append(Paragraph(
                "Il Dott. Daniele Della Posta, nato a Roma (RM) il 16.05.1965 e residente a Roma (RM) in Via Fermo n. 2C, "
                "C.F. DLLDNL65E16H501R, in proprio quale ideatore, proprietario e titolare esclusivo del software, del know-how e di tutti i "
                "diritti di proprietà intellettuale e industriale relativi alla piattaforma \"aNETomy Clinic AI\", di seguito denominato \"Parte Divulgante\"",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            story.append(Paragraph("<b>E</b>", normal_justified_style))
            story.append(Spacer(1, 8))
            
            # Parte Ricevente - SEMPRE usa dati da user_data (anagrafica)
            if user_data:
                # Nome e Cognome - con fallback a username
                nome_completo = f"{user_data.get('nome', '') or ''} {user_data.get('cognome', '') or ''}".strip()
                if not nome_completo:
                    nome_completo = user_data.get('username', '') or ''
                
                # Tutti i dati anagrafici da user_data - normalizza None a stringa vuota
                codice_fiscale = (user_data.get('codice_fiscale') or '').strip()
                indirizzo_completo = (user_data.get('indirizzo_completo') or '').strip()
                email = (user_data.get('email') or '').strip()
                pec = (user_data.get('pec') or '').strip()
                luogo_nascita = (user_data.get('luogo_nascita') or '').strip()
                data_nascita = user_data.get('data_nascita') or ''
                citta_residenza = (user_data.get('citta_residenza') or '').strip()
                
                # Nome
                if nome_completo:
                    parte_ricevente = f"Dott. {nome_completo},<br/>"
                else:
                    parte_ricevente = "Dott. _______________________________,<br/>"
                
                # Nato/a a [luogo], il [data]
                if luogo_nascita:
                    if data_nascita:
                        # Converti data_nascita in formato DD/MM/YYYY
                        try:
                            from datetime import datetime
                            data_obj = datetime.strptime(data_nascita, '%Y-%m-%d')
                            data_formattata = data_obj.strftime('%d/%m/%Y')
                            parte_ricevente += f"nato/a a {luogo_nascita}, il {data_formattata},<br/>"
                        except:
                            parte_ricevente += f"nato/a a {luogo_nascita}, il {data_nascita},<br/>"
                    else:
                        parte_ricevente += f"nato/a a {luogo_nascita}, il __/__/____,<br/>"
                else:
                    parte_ricevente += "nato/a a ___________________________, il __/__/____,<br/>"
                
                # C.F.
                if codice_fiscale:
                    parte_ricevente += f"C.F. {codice_fiscale},<br/>"
                else:
                    parte_ricevente += "C.F. _______________________________,<br/>"
                
                # Residente in [città]
                if citta_residenza:
                    parte_ricevente += f"residente in {citta_residenza},<br/>"
                else:
                    parte_ricevente += "residente in _______________________________,<br/>"
                
                # Via [indirizzo] - rimuovi "Via" duplicato se presente
                if indirizzo_completo:
                    indirizzo_pulito = indirizzo_completo.strip()
                    
                    # Verifica che indirizzo_completo non sia uguale a struttura o contenga "The Anatomical Network"
                    struttura = (user_data.get('struttura') or '').strip()
                    if indirizzo_pulito and (indirizzo_pulito == struttura or 'The Anatomical Network' in indirizzo_pulito):
                        # Se indirizzo_completo contiene la struttura invece dell'indirizzo, non usarlo
                        indirizzo_pulito = None
                    
                    if indirizzo_pulito:
                        if indirizzo_pulito.lower().startswith('via '):
                            indirizzo_pulito = indirizzo_pulito[4:].strip()
                        parte_ricevente += f"Via {indirizzo_pulito},<br/>"
                    else:
                        parte_ricevente += "Via _______________________________, n. ____,<br/>"
                else:
                    parte_ricevente += "Via _______________________________, n. ____,<br/>"
                
                # email
                parte_ricevente += "email "
                if email:
                    parte_ricevente += f"{email}"
                else:
                    parte_ricevente += "_______________________________"
                parte_ricevente += ",<br/>"
                
                # PEC (sotto email)
                parte_ricevente += "PEC: "
                if pec:
                    parte_ricevente += f"{pec}"
                else:
                    parte_ricevente += "_______________________________"
                
                parte_ricevente += "<br/>(di seguito denominato/a \"Parte Ricevente\")."
            else:
                parte_ricevente = (
                    "Dott. _______________________________, nato/a a _______________________________,<br/>"
                    "il __/__/____, C.F. _______________________________, residente in _______________________________,<br/>"
                    "Via _______________________________, n. ____, email _______________________________,<br/>"
                    "PEC: _______________________________, di seguito denominato/a \"Parte Ricevente\"."
                )
            
            story.append(Paragraph(parte_ricevente, normal_justified_style))
            story.append(Spacer(1, 12))
            
            story.append(Paragraph(
                "La Parte Divulgante e la Parte Ricevente di seguito congiuntamente denominate le \"Parti\" e singolarmente la \"Parte\".",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            
            # PREMESSO CHE
            story.append(Paragraph("<b>PREMESSO CHE</b>", styles['Heading3']))
            story.append(Paragraph(
                "<b>A)</b> La Parte Divulgante è ideatrice, proprietaria e sviluppatrice di una piattaforma software denominata \"aNETomy Clinic AI\" "
                "(di seguito, il \"Progetto\" o la \"Piattaforma\"), un'applicazione innovativa destinata all'analisi clinica.<br/><br/>"
                "<b>B)</b> La Piattaforma incorpora algoritmi, architetture software, metodologie cliniche e modelli di dati proprietari, che costituiscono "
                "un patrimonio di know-how di rilevante valore tecnico, scientifico e commerciale, suscettibile di tutela quale segreto industriale "
                "e/o brevetto per invenzione industriale.<br/><br/>"
                "<b>C)</b> La Parte Divulgante intende coinvolgere la Parte Ricevente in una fase preliminare, esclusivamente dimostrativa e di test tecnico "
                "(di seguito \"Fase 1\") della Piattaforma. Questa fase ha il solo scopo di permettere alla Parte Ricevente di prendere confidenza con "
                "l'interfaccia e le funzionalità, e di fornire un feedback tecnico. La Fase 1 non costituisce in alcun modo l'inizio della ricerca "
                "clinica e non prevede il trattamento di dati personali reali.<br/><br/>"
                "<b>D)</b> Per l'esecuzione di tali attività, la Parte Divulgante necessita di condividere con la Parte Ricevente informazioni di natura "
                "strettamente confidenziale e proprietaria (di seguito, le \"Informazioni Riservate\").<br/><br/>"
                "<b>E)</b> Le Parti intendono, pertanto, disciplinare i termini e le condizioni di utilizzo e di tutela delle Informazioni Riservate per la "
                "sola Fase 1, al fine di preservarne il carattere confidenziale e proteggere i diritti di proprietà intellettuale e industriale della "
                "Parte Divulgante, sospendendo espressamente ogni applicazione della normativa in materia di protezione dei dati personali.<br/><br/>"
                "<b>F)</b> Il presente Accordo costituisce manifestazione integrale delle volontà delle Parti e annulla e sostituisce ogni precedente intesa, "
                "verbale o scritta, intercorsa tra le stesse in relazione all'oggetto del presente Accordo.<br/><br/>"
                "Tutto ciò premesso, le parti convengono e stipulano quanto segue:",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 1 – Oggetto dell'Accordo
            story.append(Paragraph("<b>Art. 1 – Oggetto dell'Accordo</b>", styles['Heading3']))
            story.append(Paragraph(
                "1.1. Le premesse e gli allegati costituiscono parte integrale e sostanziale del presente Accordo.<br/><br/>"
                "1.2. Oggetto del presente Accordo è la regolamentazione degli obblighi di riservatezza e non utilizzo in capo alla Parte Ricevente "
                "in relazione a tutte le Informazioni Riservate comunicate dalla Parte Divulgante, in qualsiasi forma (scritta, orale, elettronica o altra), "
                "per le finalità esclusive di test tecnico, familiarizzazione e feedback nella Fase 1 dimostrativa, da svolgersi esclusivamente con Dati Demo "
                "come definiti all'art. 5.3.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 2 – Definizione di Informazioni Riservate
            story.append(Paragraph("<b>Art. 2 – Definizione di Informazioni Riservate</b>", styles['Heading3']))
            story.append(Paragraph(
                "2.1. Ai fini del presente Accordo, per \"Informazioni Riservate\" si intende, a titolo esemplificativo e non esaustivo, qualsiasi informazione "
                "di natura tecnica, scientifica, industriale, commerciale o clinica, brevettabile o meno, comunicata o resa accessibile alla Parte Ricevente, "
                "inerente al Progetto, ivi inclusi:<br/><br/>"
                "• <b>Architettura Software:</b> la logica di funzionamento della Virtual Private Server (VPS), l'integrazione delle API Gemini, la struttura "
                "del database e ogni altro elemento architetturale;<br/>"
                "• <b>Algoritmi di Anonimizzazione:</b> la metodologia specifica di \"de-identificazione locale\" dei dati sanitari prima del loro invio ai "
                "sistemi di intelligenza artificiale;<br/>"
                "• <b>Prompt Engineering:</b> le istruzioni di sistema (system instructions) e le metodologie di interrogazione fornite all'intelligenza artificiale "
                "per l'analisi SOAP, la codifica ICD-11 e altre funzionalità;<br/>"
                "• <b>Metodologia Clinica Proprietaria:</b> il flusso di lavoro (workflow) per l'analisi delle disfunzioni somatiche, l'identificazione di \"red flags\" "
                "e ogni altra logica clinica integrata;<br/>"
                "• <b>Complexity Score Algorithm:</b> il sistema di pesatura multi-parametrico per la valutazione della complessità clinica;<br/>"
                "• <b>Anatomical Network Model:</b> la modellazione basata su grafi delle interconnessioni anatomo-funzionali;<br/>"
                "• <b>Apprendimenti e Feedback Loop:</b> i sistemi di apprendimento adattivo dell'intelligenza artificiale e i relativi dati di addestramento e validazione;<br/>"
                "• <b>Dati Anonimizzati:</b> qualsiasi dato clinico, anche se de-identificato, processato, generato o archiviato dalla Piattaforma;<br/>"
                "• <b>Credenziali di Accesso:</b> username, password, chiavi API (API Key) e qualsiasi altro strumento o codice di autenticazione fornito per l'accesso alla Piattaforma;<br/>"
                "• <b>Documentazione:</b> qualsiasi documento tecnico, manuale utente, specifica, codice sorgente (anche parziale), log di sistema, output di API, "
                "screenshot o videoregistrazione della Piattaforma.<br/><br/>"
                "2.2. Sono altresì considerate Informazioni Riservate tutte le informazioni che, sebbene non espressamente elencate, siano qualificate come tali dalla "
                "Parte Divulgante al momento della loro comunicazione o che, per loro natura e circostanze di rivelazione, debbano ragionevolmente considerarsi riservate.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 3 – Obblighi di Riservatezza e Non Uso
            story.append(Paragraph("<b>Art. 3 – Obblighi di Riservatezza e Non Uso</b>", styles['Heading3']))
            story.append(Paragraph(
                "3.1. La Parte Ricevente si impegna a:<br/><br/>"
                "a. utilizzare le Informazioni Riservate esclusivamente per le finalità di cui all'art. 1.2 del presente Accordo e a non farne uso, diretto o indiretto, "
                "per scopi diversi, personali o per conto di terzi;<br/>"
                "b. mantenere la più stretta riservatezza sulle Informazioni Riservate, adottando ogni misura di sicurezza idonea a proteggerle da accessi, usi o divulgazioni non autorizzati;<br/>"
                "c. non divulgare, comunicare, diffondere o rendere accessibili le Informazioni Riservate a terzi, a qualsiasi titolo, senza il preventivo consenso scritto della Parte Divulgante;<br/>"
                "d. non copiare, riprodurre, duplicare, memorizzare localmente, effettuare operazioni di reverse engineering, decompilare o disassemblare il software, "
                "gli algoritmi o le logiche di funzionamento della Piattaforma;<br/>"
                "e. non utilizzare sistemi di intelligenza artificiale esterni (es. ChatGPT, Copilot, Claude) per analizzare o processare il codice sorgente, gli algoritmi, "
                "i dati anonimizzati, le istruzioni di sistema o qualsiasi altra Informazione Riservata;<br/>"
                "f. segnalare immediatamente alla Parte Divulgante qualsiasi violazione o tentativo di violazione degli obblighi di riservatezza di cui al presente Accordo.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 4 – Tutela della Proprietà Intellettuale e Industriale e cessione dei Contributi
            story.append(Paragraph("<b>Art. 4 – Tutela della Proprietà Intellettuale e Industriale e cessione dei Contributi</b>", styles['Heading3']))
            story.append(Paragraph(
                "4.1. La Parte Ricevente riconosce che tutte le Informazioni Riservate, inclusi algoritmi, architetture software, metodologie cliniche e modelli di dati, "
                "sono e rimangono di esclusiva proprietà della Parte Divulgante, che si riserva il diritto di tutelarle mediante domanda di brevetto per invenzione "
                "industriale e/o segreto industriale.<br/><br/>"
                "4.2. La Parte Ricevente si impegna a non compiere alcun atto che possa pregiudicare la \"novità\" dell'invenzione o la tutela come segreto industriale, "
                "inclusi, a titolo esemplificativo: pubblicazioni scientifiche, articoli, post su social media o forum, presentazioni a convegni o comunicazioni a terzi "
                "non vincolati da un analogo accordo di riservatezza.<br/><br/>"
                "4.3. Qualsiasi miglioramento, modifica, suggerimento, idea, feedback o contributo (di seguito, i \"Contributi\") fornito dalla Parte Ricevente in relazione "
                "alla Piattaforma o alle Informazioni Riservate, si intenderà, al momento stesso della sua comunicazione, ceduto in via esclusiva, definitiva e a titolo "
                "gratuito alla Parte Divulgante. Tale cessione comprende ogni e qualsiasi diritto di sfruttamento economico, senza limiti di tempo, spazio o modalità, e senza "
                "che la Parte Ricevente possa pretendere alcun compenso, royalty, riconoscimento o attribuzione.<br/><br/>"
                "4.4. La Parte Divulgante avrà il diritto insindacabile di utilizzare i Contributi per qualsiasi scopo, incluso, a titolo esemplificativo, il miglioramento della "
                "Piattaforma, l'estensione di domande di brevetto, lo sviluppo di prodotti derivati e qualsiasi altro uso commerciale o di ricerca.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 5 – DIVIETO ASSOLUTO DI TRATTAMENTO DATI PERSONALI NELLA FASE 1
            story.append(Paragraph("<b>Art. 5 – DIVIETO ASSOLUTO DI TRATTAMENTO DATI PERSONALI NELLA FASE 1</b>", styles['Heading3']))
            story.append(Paragraph(
                "5.1. <b>Natura esclusivamente dimostrativa.</b> La Parte Ricevente prende atto e accetta che la Fase 1 disciplinata dal presente Accordo ha carattere "
                "esclusivamente dimostrativo e di test tecnico. La Piattaforma è fornita in un ambiente di sviluppo (sandbox) appositamente configurato e non destinato alla "
                "ricerca clinica.<br/><br/>"
                "5.2. <b>Divieto assoluto.</b> È fatto divieto assoluto, tassativo e inderogabile alla Parte Ricevente di inserire, caricare, processare o comunque trattare "
                "all'interno della Piattaforma, in qualsiasi forma, dati personali relativi a persone fisiche reali e identificabili, ivi inclusi, a titolo esemplificativo, "
                "nomi, cognomi, date di nascita, codici fiscali, referti clinici, immagini, anamnesi o qualsiasi altra informazione riconducibile a un paziente o a una persona reale.<br/><br/>"
                "5.3. <b>Utilizzo esclusivo di dati sintetici/demo.</b> Per le finalità di test di cui al presente Accordo, la Parte Ricevente è autorizzata a utilizzare "
                "esclusivamente i dati sintetici, fittizi o anonimizzati (di seguito \"Dati Demo\") messi a disposizione dalla Parte Divulgante all'interno dell'ambiente sandbox, "
                "o a crearne di nuovi purché puramente inventati e in nessun modo riconducibili a casi reali.<br/><br/>"
                "5.4. <b>Non applicabilità degli obblighi GDPR nella Fase 1.</b> Le Parti convengono espressamente che, in considerazione della natura esclusivamente dimostrativa della Fase 1 e del "
                "divieto assoluto di cui all'art. 5.2, le attività svolte nella presente Fase 1 non comportano il trattamento di dati personali ai sensi dell'art. 4, comma 1, del Regolamento UE 2016/679 (GDPR), "
                "in quanto è fatto divieto assoluto di inserire dati personali reali e identificabili nella Piattaforma. Pertanto, gli obblighi specifici previsti dal GDPR (quali, a titolo esemplificativo, la nomina a responsabile del "
                "trattamento ai sensi dell'art. 28 GDPR, la valutazione d'impatto ai sensi dell'art. 35 GDPR, e gli altri obblighi connessi al trattamento di dati sanitari) non si attivano nella Fase 1, non essendovi trattamento di "
                "dati personali. Gli obblighi in materia di protezione dei dati personali tra le Parti saranno oggetto di un accordo separato e successivo, da stipularsi all'avvio della \"Fase 2\" (Ricerca Clinica), che definirà i "
                "rispettivi ruoli (Titolare/Responsabile/Incaricato).<br/><br/>"
                "5.5. <b>Gravità della violazione.</b> La violazione anche minima del divieto di cui all'art. 5.2 costituirà grave inadempimento contrattuale, darà immediato "
                "diritto alla Parte Divulgante di risolvere il contratto ai sensi dell'art. 8 e di richiedere il pagamento della penale di cui all'art. 7, oltre al risarcimento "
                "di tutti i danni.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 6 – Durata dell'obbligo di riservatezza
            story.append(Paragraph("<b>Art. 6 – Durata dell'obbligo di riservatezza</b>", styles['Heading3']))
            story.append(Paragraph(
                "6.1. Gli obblighi di riservatezza e non uso di cui al presente Accordo avranno efficacia a decorrere dalla data di sottoscrizione e rimarranno validi e vincolanti "
                "per un periodo di 10 (dieci) anni a partire da tale data. Qualora la Parte Divulgante depositi una o più domande di brevetto relative alle Informazioni Riservate, "
                "e la pubblicazione di tali domande avvenga successivamente alla scadenza del predetto termine decennale, l'obbligo di riservatezza si estenderà fino alla data di "
                "pubblicazione della domanda di brevetto.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 7 – Clausola Penale
            story.append(Paragraph("<b>Art. 7 – Clausola Penale</b>", styles['Heading3']))
            story.append(Paragraph(
                "7.1. In caso di inadempimento da parte della Parte Ricevente anche di uno solo degli obblighi previsti agli artt. 3 (Obblighi di Riservatezza e Non Uso), "
                "4 (Tutela della Proprietà Intellettuale) e 5 (Divieto Assoluto di Trattamento Dati Personali nella Fase 1), la Parte Ricevente sarà tenuta al pagamento in favore "
                "della Parte Divulgante di una penale pari a Euro 10.000,00 (diecimila/00) per ogni singola violazione accertata.<br/><br/>"
                "7.2. Il pagamento della penale non pregiudica il diritto della Parte Divulgante di agire per il risarcimento dell'eventuale maggior danno, patrimoniale e non "
                "patrimoniale, subito a causa dell'inadempimento.<br/><br/>"
                "7.3. La Parte Ricevente sarà altresì tenuta a rimborsare alla Parte Divulgante tutte le spese legali e peritali sostenute per l'accertamento della violazione e "
                "per la tutela dei propri diritti.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 8 – Clausola Risolutiva Espressa
            story.append(Paragraph("<b>Art. 8 – Clausola Risolutiva Espressa</b>", styles['Heading3']))
            story.append(Paragraph(
                "8.1. Il presente Accordo si intenderà risolto di diritto, ai sensi e per gli effetti dell'art. 1456 c.c., qualora la Parte Ricevente violi gli obblighi di cui agli "
                "artt. 3, 4 e 5. La risoluzione opererà mediante semplice comunicazione scritta (a mezzo PEC o raccomandata A/R) con cui la Parte Divulgante dichiari di volersi "
                "avvalere della presente clausola.<br/><br/>"
                "8.2. La risoluzione dell'Accordo non pregiudica l'applicabilità della clausola penale e il diritto al risarcimento del maggior danno.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 9 – Disposizioni Finali
            story.append(Paragraph("<b>Art. 9 – Disposizioni Finali</b>", styles['Heading3']))
            story.append(Paragraph(
                "9.1. <b>Legge Applicabile e Foro Competente:</b> Il presente Accordo è regolato dalla legge italiana. Per qualsiasi controversia relativa all'interpretazione, "
                "esecuzione o risoluzione del presente Accordo, sarà esclusivamente competente il Foro di Roma.<br/><br/>"
                "9.2. <b>Comunicazioni:</b> Tutte le comunicazioni tra le Parti ai fini del presente Accordo dovranno essere effettuate in forma scritta e si intenderanno "
                "validamente eseguite se trasmesse a mezzo Posta Elettronica Certificata (PEC) o email agli indirizzi indicati in epigrafe.<br/><br/>"
                "9.3. <b>Allegati:</b> Non sono previsti allegati al presente Accordo.<br/><br/>"
                "9.4. <b>Modifiche e Integrazioni:</b> Qualsiasi modifica o integrazione al presente Accordo non sarà valida se non effettuata per iscritto e sottoscritta da entrambe le Parti.<br/><br/>"
                "9.5. <b>Tolleranza:</b> L'eventuale tolleranza di una delle Parti verso comportamenti dell'altra posti in essere in violazione delle disposizioni del presente Accordo "
                "non costituisce rinuncia ai diritti derivanti dalle disposizioni violate, né al diritto di esigere il corretto adempimento di tutti gli obblighi qui previsti.",
                normal_justified_style
            ))
            story.append(Spacer(1, 20))
            
            # FIRME
            story.append(Paragraph("<b>Letto, approvato e sottoscritto.</b>", styles['Heading3']))
            story.append(Spacer(1, 12))
            story.append(Paragraph(
                "<b>LA PARTE DIVULGANTE</b><br/><br/>"
                "Dott. Daniele Della Posta<br/>"
                "(in proprio e quale legale rappresentante di The Anatomical Network APS)<br/><br/>"
                "_________________________<br/>"
                "(Firma)<br/><br/>"
                "Data: ___/___/___",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            # Recupera il nome completo della parte ricevente
            nome_parte_ricevente = ""
            if user_data:
                nome_parte_ricevente = f"{user_data.get('nome', '') or ''} {user_data.get('cognome', '') or ''}".strip()
                if not nome_parte_ricevente:
                    nome_parte_ricevente = user_data.get('username', '') or ''
            
            firma_ricevente_head = "<b>LA PARTE RICEVENTE</b><br/><br/>"
            if nome_parte_ricevente:
                firma_ricevente_head += f"Dott. {nome_parte_ricevente}<br/>"
            else:
                firma_ricevente_head += "Dott. _______________________________<br/>"
            story.append(Paragraph(firma_ricevente_head, normal_justified_style))
            _ft = (firma_testuale or "").strip()
            _img_r = UIComponents._flowable_firma_png(firma_ricevente_png)
            if _img_r:
                _pft = UIComponents._firma_testuale_paragraph(_ft, normal_justified_style)
                if _pft:
                    story.append(Spacer(1, 2))
                    story.append(_pft)
                story.append(Spacer(1, 4))
                story.append(_img_r)
                story.append(Spacer(1, 2))
                story.append(
                    Paragraph("(Firma)<br/><br/>Data: ___/___/___", normal_justified_style)
                )
            else:
                story.append(
                    Paragraph(
                        "_________________________<br/>(Firma)<br/><br/>Data: ___/___/___",
                        normal_justified_style,
                    )
                )
            story.append(Spacer(1, 20))
            story.append(Paragraph(
                "Ai sensi e per gli effetti degli artt. 1341 e 1342 del Codice Civile, la Parte Ricevente dichiara di aver letto attentamente, compreso e di approvare "
                "specificamente le seguenti clausole: Art. 3 (Obblighi di Riservatezza e Non Uso); Art. 4 (Tutela della Proprietà Intellettuale e Industriale e cessione dei "
                "Contributi); Art. 5 (Divieto Assoluto di Trattamento Dati Personali nella Fase 1); Art. 6 (Durata dell'obbligo di riservatezza); Art. 7 (Clausola Penale); "
                "Art. 8 (Clausola Risolutiva Espressa); Art. 9.1 (Legge Applicabile e Foro Competente).",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            # Usa lo stesso nome completo della parte ricevente
            appr_head = "<b>LA PARTE RICEVENTE</b><br/><br/>"
            if nome_parte_ricevente:
                appr_head += f"Dott. {nome_parte_ricevente}<br/>"
            else:
                appr_head += "Dott. _______________________________<br/>"
            story.append(Paragraph(appr_head, normal_justified_style))
            _img_r2 = UIComponents._flowable_firma_png(firma_ricevente_png)
            if _img_r2:
                _pft2 = UIComponents._firma_testuale_paragraph(_ft, normal_justified_style)
                if _pft2:
                    story.append(Spacer(1, 2))
                    story.append(_pft2)
                story.append(Spacer(1, 4))
                story.append(_img_r2)
                story.append(Spacer(1, 2))
                story.append(
                    Paragraph(
                        "(Firma per approvazione specifica)<br/><br/>Data: ___/___/____",
                        normal_justified_style,
                    )
                )
            else:
                story.append(
                    Paragraph(
                        "_________________________<br/>(Firma per approvazione specifica)<br/><br/>Data: ___/___/____",
                        normal_justified_style,
                    )
                )
            
            doc.build(story)
            buffer.seek(0)
            return buffer.getvalue()
            
        except Exception as e:
            import traceback
            print(f"Errore nella generazione NDA PDF: {str(e)}")
            print(traceback.format_exc())
            return None
    
    @staticmethod
    def _genera_contratto_pdf(
        user_data=None, dati_compilati=None, firma_partecipante_png=None, firma_testuale=None
    ):
        """Genera il PDF del contratto Co-Sviluppo aNETomy

        Args:
            user_data: Dati utente dal database
            dati_compilati: Dizionario con i dati compilati dall'utente (nome_co_sviluppatore, studio_indirizzo, piva_cf, email_contratto, ecc.)
            firma_partecipante_png: bytes PNG opzionali — inseriti negli spazi «(Firma)» del Partecipante.
            firma_testuale: nome e cognome in chiaro sopra la firma grafica (override su dati_compilati['firma_testuale']).
        """
        try:
            import io
            import os
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.platypus import SimpleDocTemplate, Spacer
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
            from ui.pdf_flowables import rl_paragraph
            from core.pdf_standard_canvas import (
                make_standard_pdf_canvas_callback,
                suggested_top_margin_cm,
                suggested_bottom_margin_cm,
            )
            from core.pdf_branding import aps_contratto_nda_canvas_branding
            
            buffer = io.BytesIO()
            ud = user_data or {}
            canvas_ud = aps_contratto_nda_canvas_branding()
            logo_p = (canvas_ud.get("logo_personalizzato") or "").strip()
            has_logo = bool(logo_p and os.path.exists(logo_p))
            doc = SimpleDocTemplate(
                buffer, pagesize=A4,
                leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                topMargin=suggested_top_margin_cm(has_logo) * cm,
                bottomMargin=suggested_bottom_margin_cm() * cm,
            )
            _cb = make_standard_pdf_canvas_callback(
                left_margin_cm=1.5, right_margin_cm=1.5, branding_user_data=canvas_ud if canvas_ud else None,
            )
            doc.onFirstPage = _cb
            doc.onLaterPages = _cb
            
            styles = getSampleStyleSheet()
            story = []
            
            # Stile per testo normale giustificato
            normal_justified_style = ParagraphStyle(
                'NormalJustified',
                parent=styles['Normal'],
                alignment=TA_JUSTIFY,
                fontSize=9,
                leading=11,  # Interlinea per migliorare la giustificazione
                spaceBefore=0,
                spaceAfter=6,
                leftIndent=0,
                rightIndent=0,
                firstLineIndent=0
            )
            
            # Titolo principale - dimensione ridotta
            title_style = ParagraphStyle(
                'CustomTitle',
                parent=styles['Heading1'],
                fontSize=14,
                textColor=colors.HexColor('#dc2626'),
                spaceAfter=8,
                alignment=TA_CENTER,
                fontName='Helvetica-Bold'
            )
            story.append(rl_paragraph(
                "ACCORDO DI PARTECIPAZIONE AL PROGETTO — Fase 1 (Demo e Test Tecnico) "
                "e accettazione anticipata della Fase 2 (Ricerca continuativa)",
                title_style,
            ))
            story.append(rl_paragraph("Progetto \"aNETomy Clinic AI\"", ParagraphStyle('Subtitle', parent=styles['Normal'], fontSize=10, alignment=TA_CENTER)))
            story.append(rl_paragraph(
                "(Il Partecipante sottoscrive le regole della Fase 1 e manifesta fin d'ora l'adesione alla Fase 2, "
                "che potrà attivarsi in modo successivo e automatizzato sul profilo utente, nei limiti di cui agli artt. 2.2 e 4.1)",
                ParagraphStyle('Subtitle2', parent=styles['Normal'], fontSize=8.5, alignment=TA_CENTER, textColor=colors.HexColor('#4b5563')),
            ))
            story.append(Spacer(1, 12))
            
            # Parti contraenti
            story.append(rl_paragraph("<b>TRA</b>", normal_justified_style))
            story.append(rl_paragraph(
                "The Anatomical Network APS, Associazione di Promozione Sociale con sede in Via Fermo 2C, 00182 Roma, "
                "C.F. 97944890587, in persona del suo legale rappresentante pro tempore, Dott. Daniele Delle Posta, "
                "nato a Roma (RM) il 16.05.1965 e residente a Roma(RM) in Via Fermo n. 2C, C.F. DLLDNL65E16H501R, "
                "indirizzo PEC: theanatomicalnetwork@pec.aruba.it (di seguito, per brevità, \"APS\");",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            story.append(rl_paragraph("<b>E</b>", normal_justified_style))
            
            # Parte Partecipante - usa dati_compilati per nome/indirizzo/email se disponibili, 
            # ma SEMPRE i dati anagrafici da user_data (anagrafica)
            nome_co_sviluppatore = None
            indirizzo_completo = None
            email_contratto = None
            
            # SEMPRE usa dati anagrafici da user_data (anagrafica) - normalizza None a stringa vuota
            if user_data:
                codice_fiscale_contratto = (user_data.get('codice_fiscale') or '').strip()
                pec_contratto = (user_data.get('pec') or '').strip()
                luogo_nascita = (user_data.get('luogo_nascita') or '').strip()
                data_nascita = user_data.get('data_nascita') or ''
                citta_residenza = (user_data.get('citta_residenza') or '').strip()
            else:
                codice_fiscale_contratto = ''
                pec_contratto = ''
                luogo_nascita = ''
                data_nascita = ''
                citta_residenza = ''
            
            # SEMPRE usa dati da user_data (anagrafica) - come nell'NDA
            if user_data:
                nome_co_sviluppatore = f"{user_data.get('nome', '') or ''} {user_data.get('cognome', '') or ''}".strip()
                if not nome_co_sviluppatore:
                    nome_co_sviluppatore = (user_data.get('username') or '').strip()
                indirizzo_completo = (user_data.get('indirizzo_completo') or '').strip()
                email_contratto = (user_data.get('email') or '').strip()
            else:
                nome_co_sviluppatore = ''
                indirizzo_completo = ''
                email_contratto = ''
            
            # Costruisci la parte partecipante con i dati disponibili (sequenza uniforme)
            if nome_co_sviluppatore:
                parte_socio = f"Dott. {nome_co_sviluppatore},<br/>"
            else:
                parte_socio = "Dott. _______________________________,<br/>"
            
            # Nato/a a [luogo], il [data]
            if luogo_nascita:
                if data_nascita:
                    # Converti data_nascita in formato DD/MM/YYYY
                    try:
                        from datetime import datetime
                        data_obj = datetime.strptime(data_nascita, '%Y-%m-%d')
                        data_formattata = data_obj.strftime('%d/%m/%Y')
                        parte_socio += f"nato/a a {luogo_nascita}, il {data_formattata},<br/>"
                    except:
                        parte_socio += f"nato/a a {luogo_nascita}, il {data_nascita},<br/>"
                else:
                    parte_socio += f"nato/a a {luogo_nascita}, il __/__/____,<br/>"
            else:
                parte_socio += "nato/a a ___________________________, il __/__/____,<br/>"
            
            # C.F.
            if codice_fiscale_contratto:
                parte_socio += f"C.F. {codice_fiscale_contratto},<br/>"
            else:
                parte_socio += "C.F. _______________________________,<br/>"
            
            # Resident in [città]
            if citta_residenza:
                parte_socio += f"residente in {citta_residenza},<br/>"
            else:
                parte_socio += "residente in _______________________________,<br/>"
            
            # Via [indirizzo] - rimuovi "Via" duplicato se presente
            if indirizzo_completo:
                indirizzo_pulito = indirizzo_completo.strip()
                
                # Verifica che indirizzo_completo non sia uguale a struttura o contenga "The Anatomical Network"
                struttura = (user_data.get('struttura') or '').strip()
                if indirizzo_pulito and (indirizzo_pulito == struttura or 'The Anatomical Network' in indirizzo_pulito):
                    # Se indirizzo_completo contiene la struttura invece dell'indirizzo, non usarlo
                    indirizzo_pulito = None
                
                if indirizzo_pulito:
                    if indirizzo_pulito.lower().startswith('via '):
                        indirizzo_pulito = indirizzo_pulito[4:].strip()
                    parte_socio += f"Via {indirizzo_pulito},<br/>"
                else:
                    parte_socio += "Via _______________________________, n. ____,<br/>"
            else:
                parte_socio += "Via _______________________________, n. ____,<br/>"
            
            # email
            parte_socio += "email "
            if email_contratto:
                parte_socio += f"{email_contratto}"
            else:
                parte_socio += "_______________________________"
            parte_socio += ",<br/>"
            
            # PEC (sotto email)
            parte_socio += "PEC: "
            if pec_contratto:
                parte_socio += f"{pec_contratto}"
            else:
                parte_socio += "_______________________________"
            
            parte_socio += "<br/>(di seguito, per brevità, \"il Partecipante\")."
            
            story.append(rl_paragraph(parte_socio, normal_justified_style))
            story.append(Spacer(1, 12))
            story.append(rl_paragraph(
                "The Anatomical Network APS e Partecipante congiuntamente definiti come le \"Parti\" e singolarmente come la \"Parte\".",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            
            # PREMESSO CHE
            story.append(rl_paragraph("<b>PREMESSO CHE</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "<b>A)</b> The Anatomical Network APS è un'associazione di promozione sociale, ai sensi del D. Lgs. 3 luglio 2017, n. 117, "
                "che persegue finalità civiche, solidaristiche e di utilità sociale, tra cui la promozione e lo svolgimento di attività di ricerca "
                "scientifica di particolare interesse sociale, come da Statuto (Allegato B);<br/><br/>"
                "<b>B)</b> Nell'ambito delle proprie finalità istituzionali, l'APS promuove il progetto di ricerca denominato \"aNETomy Clinic AI\", "
                "finalizzato allo sviluppo e all'implementazione di una piattaforma software innovativa per professionisti del settore sanitario "
                "(di seguito, la \"Piattaforma\");<br/><br/>"
                "<b>C)</b> La titolarità di tutti i diritti di proprietà intellettuale e industriale relativi alla Piattaforma, preesistenti e futuri, "
                "inclusi codici sorgente, algoritmi e documentazione, appartiene in via esclusiva al Sig. Daniele Della Posta, il quale ne ha concesso "
                "licenza d'uso all'APS per il perseguimento delle finalità del suddetto progetto di ricerca;<br/><br/>"
                "<b>D)</b> Il progetto prevede una fase iniziale di \"co-sviluppo\" (di seguito \"Fase 1\" o \"Fase di Co-Sviluppo\"), esclusivamente dimostrativa e di test tecnico, "
                "durante la quale i partecipanti possono utilizzare una versione non definitiva (beta) della Piattaforma in un ambiente di sviluppo (sandbox) appositamente configurato, "
                "fornendo commenti, segnalazioni e suggerimenti (di seguito, \"Feedback\") volti al suo miglioramento e alla sua ottimizzazione. La Fase 1 non costituisce in alcun modo "
                "l'inizio della ricerca clinica e non prevede il trattamento di dati personali reali;<br/><br/>"
                "<b>E)</b> Il Partecipante, letti e approvati lo Statuto e l'Informativa Privacy dell'APS, ha manifestato il proprio interesse a partecipare in "
                "qualità di partecipante al progetto \"aNETomy Clinic AI\", contribuendo alle finalità di ricerca dell'ente e partecipando attivamente "
                "alla fase di co-sviluppo;<br/><br/>"
                "<b>F)</b> Con il presente accordo (di seguito, \"Accordo\"), le Parti intendono disciplinare i termini e le condizioni della partecipazione "
                "del Partecipante al progetto, i diritti e gli obblighi reciproci, nonché gli aspetti relativi alla proprietà intellettuale e alla riservatezza;<br/><br/>"
                "<b>G)</b> Il progetto prevede, dopo la Fase 1, una fase di ricerca continuativa e validazione (Fase 2), con regole economiche e operative di cui all'art. 4. "
                "Le Parti convengono che, una volta soddisfatti i presupposti documentali e di conformità stabiliti dall'APS, la Fase 2 potrà essere resa operativa sul profilo "
                "del Partecipante anche mediante aggiornamento automatizzato dello stato dell'account (es. campo «Fase progetto») e abilitazione delle funzionalità in piattaforma, "
                "senza necessità di una nuova sottoscrizione del presente Accordo, ove il Partecipante abbia prestato l'accettazione anticipata di cui all'art. 2.2; resta salvo il diritto di recesso di cui all'art. 5 "
                "e l'eventuale richiesta dell'APS di modulistica integrativa per legge, etica o Comitato Etico.<br/><br/>"
                "Tutto ciò premesso, si conviene e stipula quanto segue:",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            
            # Art. 1 - Premesse e Allegati
            story.append(rl_paragraph("<b>Art. 1 - Premesse e Allegati</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "Le premesse e gli allegati costituiscono parte integrante e sostanziale del presente Accordo e ne rappresentano il presupposto fondamentale.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 2 - Oggetto dell'Accordo e Natura Giuridica
            story.append(rl_paragraph("<b>Art. 2 - Oggetto dell'Accordo e Natura Giuridica</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "2.1. Il presente Accordo disciplina la partecipazione del Partecipante, in qualità di partecipante, al progetto di ricerca \"aNETomy Clinic AI\" promosso dall'APS "
                "avente a oggetto lo Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata della valutazione medico / fisioterapica basata "
                "sul metodo SOAP e sulla codifica ICD-11, con anonimizzazione local-first dei dati sensibili.<br/><br/>"
                "2.2. <b>Fase 1 e accettazione anticipata della Fase 2.</b> La partecipazione ha inizio nella \"Fase di Co-Sviluppo\" (Fase 1) disciplinata dagli artt. 3 e seguenti. "
                "Il Partecipante dichiara di aver preso visione e di accettare fin da ora, in via anticipata e con effetto differito fino all'effettiva abilitazione da parte dell'APS, "
                "anche i termini della \"Fase di Ricerca Continuativa\" (Fase 2) di cui all'art. 4 (contributo mensile, finalità di ricerca, obblighi connessi). "
                "Tale accettazione si perfeziona e produce effetti pieni nei confronti del Partecipante dal momento in cui l'APS attiva la Fase 2 sul suo profilo utente "
                "(comunicazione anche tramite portale e/o e-mail), salvo che il Partecipante abbia esercitato tempestivamente il recesso ai sensi dell'art. 5. "
                "Non è richiesto un ulteriore atto di sottoscrizione del presente Accordo per l'attivazione della Fase 2, salvo diversa espressa richiesta documentale dell'APS.<br/><br/>"
                "2.3. <b>Natura giuridica del rapporto.</b> La partecipazione del Partecipante si inquadra nell'ambito delle attività associative dell'APS e non configura un rapporto di lavoro subordinato, parasubordinato o di altra natura commerciale. I versamenti effettuati dal Partecipante (contributo iniziale e, eventualmente, canone mensile) sono qualificati come \"contributi\" associativi finalizzati al sostegno delle attività di ricerca scientifica istituzionali dell'APS e sono esclusi dal campo di applicazione dell'IVA ai sensi dell'art. 4, comma 4, del D.P.R. 26 ottobre 1972, n. 633.<br/><br/>"
                "2.4. <b>Struttura del rapporto e licenza d'uso.</b> Ferma restando la qualificazione associativa di cui al precedente comma 2.3, la struttura operativa del rapporto prevede: (a) un contributo iniziale una tantum per l'accesso alla Fase di Co-Sviluppo; (b) un canone mensile per il mantenimento dell'accesso alla piattaforma software nella Fase di Ricerca Continuativa, operativo dall'attivazione della Fase 2. Tale struttura, pur mantenendo la natura associativa e non commerciale dei versamenti, configura di fatto una licenza d'uso della piattaforma software \"aNETomy Clinic AI\" a tempo determinato, limitata alle finalità di ricerca scientifica e subordinata al rispetto delle condizioni del presente Accordo.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 3 - Fase di Co-Sviluppo
            story.append(rl_paragraph("<b>Art. 3 - Fase di Co-Sviluppo</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "3.1. A fronte della sottoscrizione del presente Accordo, il Partecipante si impegna a versare un contributo associativo straordinario una tantum di Euro 30,00 (trenta/00). "
                "Tale contributo è destinato a sostenere i costi della Fase di Co-Sviluppo.<br/><br/>"
                "3.2. Ai sensi dell'art. 4, comma 4, del D.P.R. 26 ottobre 1972, n. 633, il suddetto contributo è escluso dal campo di applicazione dell'IVA, in quanto versamento "
                "non commerciale effettuato in conformità alle finalità istituzionali dell'ente. L'APS rilascerà apposita ricevuta non fiscale.<br/><br/>"
                "3.3. La Fase di Co-Sviluppo ha una durata di 3 (tre) mesi, con decorrenza dalla data di attivazione dell'account di accesso alla Piattaforma, che avverrà a seguito "
                "della verifica del versamento del contributo.<br/><br/>"
                "3.4. Durante la Fase di Co-Sviluppo (Fase 1), il Partecipante ha diritto a:<br/>"
                "a) accedere in modo completo alla Piattaforma in versione beta nell'ambiente sandbox;<br/>"
                "b) partecipare attivamente alle attività di testing e fornire Feedback;<br/>"
                "c) essere parte della comunità riservata ai co-sviluppatori;<br/>"
                "d) usufruire del supporto tecnico dedicato.<br/><br/>"
                "3.5. <b>Divieto assoluto di trattamento dati personali nella Fase 1.</b> È fatto divieto assoluto, tassativo e inderogabile al Partecipante di inserire, caricare, processare o comunque "
                "trattare all'interno della Piattaforma, in qualsiasi forma, dati personali relativi a persone fisiche reali e identificabili, ivi inclusi, a titolo esemplificativo, nomi, cognomi, "
                "date di nascita, codici fiscali, referti clinici, immagini, anamnesi o qualsiasi altra informazione riconducibile a un paziente o a una persona reale. Per le finalità di test della "
                "Fase 1, il Partecipante è autorizzato a utilizzare esclusivamente i dati sintetici, fittizi o anonimizzati (di seguito \"Dati Demo\") messi a disposizione dall'APS all'interno dell'ambiente "
                "sandbox, o a crearne di nuovi purché puramente inventati e in nessun modo riconducibili a casi reali.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 4 - Fase di Ricerca Continuativa
            story.append(rl_paragraph("<b>Art. 4 - Fase di Ricerca Continuativa</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "4.1. <b>Attivazione della Fase 2.</b> Fino all'attivazione della Fase 2 da parte dell'APS sul profilo del Partecipante restano efficaci esclusivamente le disposizioni relative alla Fase 1. "
                "L'APS, verificati i presupposti documentali, legali e di progetto, potrà abilitare la Fase 2 anche in modo automatizzato (aggiornamento del profilo e delle funzionalità in piattaforma), "
                "dando atto che per il Partecipante operano fin da subito, per effetto dell'art. 2.2, gli obblighi economici e operativi della Fase 2 decorrenti da tale attivazione. "
                "Decorso il termine di cui all'art. 3.3 senza che sia stata attivata la Fase 2 e in assenza di proroghe o intese scritte, la partecipazione limitata alla Fase 1 si intende conclusa ai sensi degli artt. 3 e 5.<br/><br/>"
                "4.2. Per mantenere l'accesso alla Piattaforma e continuare a partecipare al progetto, il Partecipante sarà tenuto a versare un contributo associativo mensile di Euro 10,00 (dieci/00).<br/><br/>"
                "4.3. Tale contributo mensile resterà fisso e invariabile per tutta la durata del rapporto associativo, a condizione che il Partecipante:<br/>"
                "a) abbia regolarmente partecipato alla Fase di Co-Sviluppo;<br/>"
                "b) mantenga la regolarità dei versamenti mensili senza interruzioni;<br/>"
                "c) osservi le disposizioni dello Statuto associativo e del presente Accordo.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 5 - Recesso
            story.append(rl_paragraph("<b>Art. 5 - Recesso</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "Il Partecipante ha facoltà di recedere in qualsiasi momento dal presente Accordo e, conseguentemente, dalla qualità di partecipante al progetto, mediante comunicazione scritta "
                "da inviarsi con un preavviso di almeno 30 (trenta) giorni a mezzo Posta Elettronica Certificata (PEC) all'indirizzo theanatomicalnetwork@pec.aruba.it. Il recesso non dà "
                "diritto alla restituzione, neanche parziale, dei contributi già versati.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 6 - Proprietà Intellettuale
            story.append(rl_paragraph("<b>Art. 6 - Proprietà Intellettuale</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "6.1. Il Partecipante riconosce e accetta che la Piattaforma, comprensiva di codice sorgente, algoritmi, banche dati, grafica, documentazione e ogni altro materiale correlato, "
                "è e rimane di proprietà esclusiva del Sig. Daniele Della Posta.<br/><br/>"
                "6.2. Con la sottoscrizione del presente Accordo, il Partecipante cede e trasferisce in via definitiva, esclusiva e illimitata ogni e qualsiasi diritto di proprietà intellettuale "
                "e/o industriale relativo ai Feedback forniti (quali, a titolo esemplificativo e non esaustivo, suggerimenti, idee, miglioramenti, segnalazioni di bug).<br/><br/>"
                "6.3. La cessione di cui al punto precedente si intende effettuata a titolo gratuito, quale parte della partecipazione del Partecipante alle finalità del progetto. Il Partecipante riconosce "
                "e accetta che, per effetto del presente Accordo e ai sensi dell'art. 1411 del Codice Civile, i diritti sui Feedback sono acquisiti direttamente in capo al Sig. Daniele Della Posta, "
                "quale terzo beneficiario della presente stipulazione, senza che il Partecipante possa pretendere alcun compenso, royalty o altra utilità.<br/><br/>"
                "6.4. Il Partecipante si impegna a sottoscrivere ogni ulteriore documento che si rendesse necessario per dare piena attuazione alla cessione dei diritti di cui al presente articolo.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 7 - Obblighi di Riservatezza
            story.append(rl_paragraph("<b>Art. 7 - Obblighi di Riservatezza</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "7.1. Il Partecipante si impegna a considerare come \"Informazione Riservata\" qualsiasi informazione tecnica, commerciale, finanziaria o di altra natura relativa alla Piattaforma, "
                "al progetto \"aNETomy Clinic AI\" e all'attività dell'APS di cui venga a conoscenza in esecuzione del presente Accordo.<br/><br/>"
                "7.2. Il Partecipante si obbliga, per tutta la durata dell'Accordo e successivamente, a:<br/>"
                "a) non divulgare, comunicare o rendere note a terzi le Informazioni Riservate;<br/>"
                "b) utilizzare le Informazioni Riservate esclusivamente per le finalità di cui al presente Accordo;<br/>"
                "c) custodire con la massima diligenza le credenziali di accesso alla Piattaforma, che sono strettamente personali e non cedibili;<br/>"
                "d) segnalare tempestivamente all'APS qualsiasi violazione, anche potenziale, degli obblighi di sicurezza e riservatezza.<br/><br/>"
                "7.3. <b>Durata dell'obbligo di riservatezza.</b> Gli obblighi di riservatezza e non uso di cui al presente Accordo avranno efficacia a decorrere dalla data di sottoscrizione e rimarranno validi e vincolanti "
                "per un periodo di 10 (dieci) anni a partire da tale data. Qualora l'APS depositi una o più domande di brevetto relative alle Informazioni Riservate, "
                "e la pubblicazione di tali domande avvenga successivamente alla scadenza del predetto termine decennale, l'obbligo di riservatezza si estenderà fino alla data di "
                "pubblicazione della domanda di brevetto.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 8 - Garanzie e Limitazione di Responsabilità
            story.append(rl_paragraph("<b>Art. 8 - Garanzie e Limitazione di Responsabilità</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "8.1. Il Partecipante prende atto e accetta che la Piattaforma viene fornita nello stato in cui si trova, in versione non definitiva (beta), e pertanto l'APS non fornisce alcuna garanzia "
                "circa la sua continuità operativa, l'assenza di errori (bug) o la sua idoneità a scopi specifici.<br/><br/>"
                "8.2. Il Partecipante si impegna a utilizzare la Piattaforma in conformità alla sua destinazione d'uso professionale e di ricerca, astenendosi da qualsiasi utilizzo per finalità commerciali "
                "non preventivamente autorizzate per iscritto dall'APS.<br/><br/>"
                "8.3. Il Partecipante manleva e tiene indenne l'APS da qualsiasi responsabilità, pretesa, danno o costo derivante da un uso improprio o illecito della Piattaforma da parte del Partecipante stesso.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 9 - Clausola Risolutiva Espressa
            story.append(rl_paragraph("<b>Art. 9 - Clausola Risolutiva Espressa</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "Il presente Accordo si intenderà risolto di diritto, ai sensi dell'art. 1456 del Codice Civile, qualora il Partecipante si renda inadempiente anche a una sola delle obbligazioni previste "
                "agli articoli 6 (Proprietà Intellettuale), 7 (Obblighi di Riservatezza) e 10 (Trattamento dei Dati, con particolare riferimento al divieto assoluto di trattamento dati personali nella Fase 1). "
                "La risoluzione opererà mediante semplice comunicazione scritta che l'APS invierà al Partecipante, dichiarando di volersi avvalere della presente clausola.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 10 - Trattamento dei Dati Personali
            story.append(rl_paragraph("<b>Art. 10 - Trattamento dei Dati Personali</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "10.1. I dati personali del Partecipante saranno trattati dall'APS, in qualità di Titolare del trattamento, per le finalità connesse all'esecuzione del presente Accordo e alla gestione "
                "del rapporto associativo, nel rispetto del Regolamento (UE) 2016/679 (GDPR) e del D. Lgs. 196/2003, secondo le modalità descritte nell'Informativa Privacy (Allegato A).<br/><br/>"
                "10.2. <b>Divieto assoluto di trattamento dati personali nella Fase 1 (Fase di Co-Sviluppo).</b> Il Partecipante prende atto e accetta che la Fase di Co-Sviluppo disciplinata dal presente Accordo ha carattere "
                "esclusivamente dimostrativo e di test tecnico. La Piattaforma è fornita in un ambiente di sviluppo (sandbox) appositamente configurato e non destinato alla ricerca clinica. È fatto divieto assoluto, "
                "tassativo e inderogabile al Partecipante di inserire, caricare, processare o comunque trattare all'interno della Piattaforma, in qualsiasi forma, dati personali relativi a persone fisiche reali e identificabili, "
                "ivi inclusi, a titolo esemplificativo, nomi, cognomi, date di nascita, codici fiscali, referti clinici, immagini, anamnesi o qualsiasi altra informazione riconducibile a un paziente o a una persona reale.<br/><br/>"
                "10.3. <b>Utilizzo esclusivo di dati sintetici/demo nella Fase 1.</b> Per le finalità di test della Fase di Co-Sviluppo, il Partecipante è autorizzato a utilizzare esclusivamente i dati sintetici, fittizi o anonimizzati "
                "(di seguito \"Dati Demo\") messi a disposizione dall'APS all'interno dell'ambiente sandbox, o a crearne di nuovi purché puramente inventati e in nessun modo riconducibili a casi reali.<br/><br/>"
                "10.4. <b>Non applicabilità degli obblighi GDPR nella Fase 1.</b> Le Parti convengono espressamente che, in considerazione della natura esclusivamente dimostrativa della Fase di Co-Sviluppo e del divieto assoluto di cui "
                "all'art. 10.2, le attività svolte nella presente Fase 1 non comportano il trattamento di dati personali ai sensi dell'art. 4, comma 1, del Regolamento UE 2016/679 (GDPR), in quanto è fatto divieto assoluto di inserire "
                "dati personali reali e identificabili nella Piattaforma. Pertanto, gli obblighi specifici previsti dal GDPR (quali, a titolo esemplificativo, la nomina a responsabile del trattamento ai sensi dell'art. 28 GDPR, la valutazione "
                "d'impatto ai sensi dell'art. 35 GDPR, e gli altri obblighi connessi al trattamento di dati sanitari) non si attivano nella Fase 1, non essendovi trattamento di dati personali. Gli obblighi in materia di protezione dei dati "
                "personali relativi al trattamento di dati sanitari nella Fase 2 troveranno applicazione con l'attivazione della Fase 2 e saranno disciplinati dagli strumenti del progetto "
                "(inclusi NDA, informativa, nomina a incaricato e altri documenti resi disponibili dall'APS), eventualmente integrati ove richiesto da legge, protocollo o Comitato Etico, "
                "senza che ciò comporti di per sé una nuova sottoscrizione del presente Accordo, salvo espressa richiesta dell'APS.<br/><br/>"
                "10.5. <b>Gravità della violazione.</b> La violazione anche minima del divieto di cui all'art. 10.2 costituirà grave inadempimento contrattuale, darà immediato diritto all'APS di risolvere il contratto ai sensi dell'art. 9 "
                "e di richiedere il risarcimento di tutti i danni.<br/><br/>"
                "10.6. <b>Fase 2 e trattamento dati.</b> Con l'attivazione della Fase 2, il Partecipante dovrà attenersi al protocollo di ricerca, alle informative e agli accordi del progetto vigenti in quella fase "
                "(inclusi eventuali aggiornamenti resi noti sul portale), che integrano il presente Accordo per quanto concerne ruoli e responsabilità GDPR e uso di dati reali, nel rispetto dell'art. 2.2.",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            
            # Art. 11 - Disposizioni Finali
            story.append(rl_paragraph("<b>Art. 11 - Disposizioni Finali</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "11.1. Il presente Accordo è regolato dalla legge italiana.<br/><br/>"
                "11.2. Per qualsiasi controversia dovesse insorgere in merito all'interpretazione, esecuzione o risoluzione del presente Accordo, sarà competente in via esclusiva il Foro di Roma.<br/><br/>"
                "11.3. Qualsiasi comunicazione tra le Parti relativa al presente Accordo dovrà essere effettuata in forma scritta ai recapiti indicati in epigrafe. Le comunicazioni inviate a mezzo PEC "
                "avranno pieno valore legale.<br/><br/>"
                "11.4. Il presente Accordo, comprensivo di premesse e allegati, costituisce l'unica e completa manifestazione di volontà delle Parti e sostituisce ogni precedente intesa, verbale o scritta, "
                "intervenuta tra le stesse.",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            
            # Documenti offerti in comunicazione
            story.append(rl_paragraph("<b>Documenti offerti in comunicazione</b>", styles['Heading3']))
            story.append(rl_paragraph(
                "Si offrono in comunicazione mediante produzione i seguenti documenti, che costituiscono parte integrante e sostanziale del presente accordo:<br/><br/>"
                "1. Allegato A – Informativa Privacy ai sensi del Reg. (UE) 2016/679;<br/>"
                "2. Allegato B – Statuto Associativo di The Anatomical Network APS;<br/>"
                "3. Allegato C – Manuale Utente della Piattaforma in versione beta.",
                normal_justified_style
            ))
            story.append(Spacer(1, 15))
            
            # FIRME
            story.append(rl_paragraph("<b>Letto, approvato e sottoscritto.</b>", styles['Heading3']))
            story.append(Spacer(1, 12))
            # Recupera il nome completo del partecipante
            nome_partecipante_firma = ""
            if user_data:
                nome_partecipante_firma = f"{user_data.get('nome', '') or ''} {user_data.get('cognome', '') or ''}".strip()
                if not nome_partecipante_firma:
                    nome_partecipante_firma = user_data.get('username', '') or ''
            _ft_contr = (firma_testuale or "").strip()
            if not _ft_contr:
                _ft_contr = ((dati_compilati or {}).get("firma_testuale") or "").strip()
            
            firma_aps = "Luogo e data, _______________________________<br/><br/>"
            firma_aps += "<b>Per The Anatomical Network APS</b><br/>"
            firma_aps += "Il rappresentante Dott. Daniele Delle Posta<br/><br/>"
            firma_aps += "_______________________________<br/>"
            firma_aps += "(Firma)<br/><br/>"
            story.append(rl_paragraph(firma_aps, normal_justified_style))
            part_head = "<b>IL PARTECIPANTE</b><br/>"
            if nome_partecipante_firma:
                part_head += f"Dott. {nome_partecipante_firma}<br/>"
            else:
                part_head += "Dott. _______________________________<br/>"
            story.append(rl_paragraph(part_head, normal_justified_style))
            _img_p = UIComponents._flowable_firma_png(firma_partecipante_png)
            if _img_p:
                _pft_c = UIComponents._firma_testuale_paragraph(_ft_contr, normal_justified_style)
                if _pft_c:
                    story.append(Spacer(1, 2))
                    story.append(_pft_c)
                story.append(Spacer(1, 4))
                story.append(_img_p)
                story.append(Spacer(1, 2))
                story.append(rl_paragraph("(Firma)", normal_justified_style))
            else:
                story.append(
                    rl_paragraph(
                        "_______________________________<br/>(Firma)",
                        normal_justified_style,
                    )
                )
            story.append(Spacer(1, 15))
            story.append(rl_paragraph(
                "Ai sensi e per gli effetti degli artt. 1341 e 1342 del Codice Civile, il Partecipante dichiara di aver letto con attenzione e di approvare specificamente le seguenti clausole: Art. 2.2 "
                "(accettazione anticipata e attivazione della Fase 2); Art. 3.5 "
                "(Divieto assoluto di trattamento dati personali nella Fase 1); Art. 4 (Fase di Ricerca Continuativa, contributo mensile e attivazione); Art. 5 (Recesso); Art. 6 (Cessione della Proprietà Intellettuale); "
                "Art. 8 (Garanzie e Limitazione di Responsabilità); Art. 9 (Clausola Risolutiva Espressa); Art. 10.2, 10.3, 10.4, 10.5 (Divieto assoluto, utilizzo dati sintetici, sospensione GDPR Fase 1, "
                "gravità violazione); Art. 11.2 (Foro Competente Esclusivo).",
                normal_justified_style
            ))
            story.append(Spacer(1, 12))
            # Seconda sezione firma per approvazione specifica
            appr_c = "Luogo e data, _______________________________<br/><br/>"
            appr_c += "<b>IL PARTECIPANTE</b><br/>"
            if nome_partecipante_firma:
                appr_c += f"Dott. {nome_partecipante_firma}<br/>"
            else:
                appr_c += "Dott. _______________________________<br/>"
            story.append(rl_paragraph(appr_c, normal_justified_style))
            _img_p2 = UIComponents._flowable_firma_png(firma_partecipante_png)
            if _img_p2:
                _pft_c2 = UIComponents._firma_testuale_paragraph(_ft_contr, normal_justified_style)
                if _pft_c2:
                    story.append(Spacer(1, 2))
                    story.append(_pft_c2)
                story.append(Spacer(1, 4))
                story.append(_img_p2)
                story.append(Spacer(1, 2))
                story.append(
                    rl_paragraph(
                        "(Firma per approvazione specifica)",
                        normal_justified_style,
                    )
                )
            else:
                story.append(
                    rl_paragraph(
                        "_______________________________<br/>(Firma per approvazione specifica)",
                        normal_justified_style,
                    )
                )
            
            # Build PDF
            doc.build(story)
            buffer.seek(0)
            return buffer.getvalue()
            
        except ImportError:
            st.warning("⚠️ Generazione PDF non disponibile (componente mancante). Contatta l'amministratore.")
            return None
        except Exception as e:
            st.error("❌ Errore nella generazione del contratto PDF.")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(e, context="contratto_pdf")
            return None
