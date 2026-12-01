import streamlit as st
import time
import hashlib
import html
import re
import copy
import json
from datetime import date, datetime
from datetime import time as dt_time
from ui.page_state import (
    PAGINA_CERCA_PAZIENTE,
    PAGINA_DASHBOARD_PAZIENTE,
    PAGINA_HOME,
    PAGINA_NUOVO_COLLOQUIO,
    PAGINA_NUOVO_PAZIENTE,
    clear_nuovo_colloquio_form_state as _clear_nuovo_colloquio_form_state,
    clear_session_keys as _clear_session_keys,
    naviga_dashboard_paziente as _naviga_dashboard_paziente,
    render_torna_storico_button as _render_torna_storico_button,
    resolve_paziente_id_from_session as _resolve_paziente_id_from_session,
    set_analisi_in_corso as _set_analisi_in_corso,
    torna_a_storico_colloqui as _torna_a_storico_colloqui,
    vai_a_pagina as _vai_a_pagina,
)
from core.session_transfer import append_session_query_param
from core.streamlit_compat import link_button_compat
from reingegnerizzazione_v2.ui.anagrafica_urls import anagrafica_app_base_url
from reingegnerizzazione_v2.ui.colloquio_analysis_adapter import (
    build_colloquio_analysis_service as _build_colloquio_analysis_service_v2,
)
from reingegnerizzazione_v2.ui.analysis_feedback import (
    finalizza_successo_analisi as _finalizza_successo_analisi_v2,
    mostra_errore_analisi as _mostra_errore_analisi_v2,
)
from reingegnerizzazione_v2.ui.analysis_orchestrator import (
    esegui_analisi_colloquio as _esegui_analisi_colloquio_v2,
)
from core.gemini_model_prefs import render_gemini_model_selectbox as _render_gemini_model_selectbox_v2
from reingegnerizzazione_v2.ui.analysis_params import (
    decidi_modalita_analisi_da_num_colloqui as _decidi_modalita_analisi_da_num_colloqui_v2,
    decidi_modalita_analisi_per_paziente as _decidi_modalita_analisi_per_paziente_v2,
    normalizza_tipo_rilevazione_anatomica as _normalizza_tipo_rilevazione_anatomica_v2,
)
from reingegnerizzazione_v2.ui.analysis_error_fallbacks import (
    mostra_errore_analisi_con_traceback as _mostra_errore_analisi_con_traceback_v2,
)
from reingegnerizzazione_v2.ui.analysis_messages import (
    MSG_ANALISI_OK_DASHBOARD,
    MSG_ANALISI_OK_GENERIC,
    MSG_ERR_ANALISI_COLLOQUIO,
    MSG_INFO_AGGIORNATO_SENZA_ANALISI,
    MSG_INFO_AGGIORNATO_SENZA_ANALISI_STORICO,
    MSG_INFO_SALVATO_SENZA_ANALISI,
    MSG_INFO_SALVATO_SENZA_ANALISI_STORICO,
    MSG_WARN_AGGIORNATO_ANALISI_NON_COMPLETATA,
    MSG_WARN_SALVATO_ANALISI_NON_COMPLETATA,
    MSG_WARN_VERIFICA_TESTO_E_API,
)
from reingegnerizzazione_v2.ui.session_keys import (
    KEY_ANALISI_ESTRAZIONE_DA_VALIDARE,
    KEY_ANALISI_IN_CORSO,
    KEY_COLLOQUIO_DA_CARICARE_ANALISI,
    KEY_COLLOQUIO_DA_VISUALIZZARE,
    KEY_MOSTRA_STORICO_COLLOQUI,
    KEY_TEMPLATE_USED_FOR_COLLOQUIO,
)
from reingegnerizzazione_v2.ui.analysis_prechecks import (
    check_precondizioni_salva_e_analizza as _check_precondizioni_salva_e_analizza_v2,
)
from reingegnerizzazione_v2.ui.recent_colloquio_guard import (
    trova_colloquio_recente_duplicato as _trova_colloquio_recente_duplicato_v2,
)
from reingegnerizzazione_v2.ui.kpi_helpers import (
    _estrai_phs_da_soap,
    _estrai_priorita_da_soap,
    _render_phs_sparkline,
)

# Template suggerito per colloquio (usato in Nuovo Colloquio)
TEMPLATE_COLLOQUIO = """ANAMNESI:
Paziente riferisce [sintomi, storia clinica, fattori aggravanti/allevianti]

VALUTAZIONE PALPATORIA (se eseguita):
Palpazione TART: [rilevazioni obiettive, disfunzioni somatiche, trigger points]

NOTE:
[Eventuali note aggiuntive]"""


def _plain_trascrizione_da_upload(nome_file: str, raw: bytes) -> str:
    """Delegato a Smart: stesse estensioni/MIME/limite 2 MB → grezzo senza ASR."""
    from application.smart.trascrizione_upload import plain_trascrizione_da_upload

    return plain_trascrizione_da_upload(nome_file, raw)

class PaginaLogin:
    """Pagina di login"""
    
    def __init__(self, auth_manager):
        self.auth = auth_manager
    
    def mostra(self):
        from ui.login_gate_redirect import maybe_redirect_to_single_login_page

        if maybe_redirect_to_single_login_page():
            return
        # Marcatore per CSS: pulsante Accedi rosso solo in login
        st.markdown('<div class="login-page-active" style="display:none" aria-hidden="true"></div>', unsafe_allow_html=True)
        # Forza pulsante Accedi rosso come il logo (solo in questa pagina c'è un solo form)
        st.markdown("""
        <style>
        [data-testid="stForm"] [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="baseButton-primary"] button,
        [data-testid="stForm"] button[kind="primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type button,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button[type="submit"],
        div[class*="login_accedi_btn"],
        div[class*="login_accedi_btn"] button {
            background-color: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stForm"] [data-testid="baseButton-primary"]:hover,
        [data-testid="stForm"] button[kind="primary"]:hover,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button:hover {
            background-color: #a01830 !important;
            border-color: #a01830 !important;
            color: #ffffff !important;
        }
        </style>
        """, unsafe_allow_html=True)
        # Logo + Header tutto insieme come nella home page - IDENTICO
        _, col, _ = st.columns([1, 2, 1])
        with col:
            # Usa cache per velocizzare il caricamento
            from ui.components import UIComponents
            logo_path = UIComponents._load_logo_anetomy()
            if logo_path:
                st.image(logo_path, width=550)
            else:
                st.error("Logo non trovato")

        with st.form("login_form"):
            st.subheader("🔐 Accesso al Sistema")
            
            # Fix autocomplete + campi login con tono leggermente più chiaro dello sfondo
            st.markdown("""
            <style>
            input[type="text"][data-testid*="textInput"]:first-of-type {
                autocomplete: username !important;
            }
            input[type="password"] {
                autocomplete: current-password !important;
            }
            [data-testid="stForm"] [data-testid="stTextInput"] input,
            [data-testid="stForm"] input[type="text"],
            [data-testid="stForm"] input[type="password"] {
                background-color: rgba(255, 255, 255, 0.1) !important;
                color: #f1f5f9 !important;
                -webkit-text-fill-color: #f1f5f9 !important;
                border: 1px solid rgba(248, 250, 252, 0.25) !important;
                border-radius: 6px !important;
                padding: 0.5rem 0.75rem !important;
                font-size: 1rem !important;
            }
            </style>
            """, unsafe_allow_html=True)
            
            username = st.text_input("Username", placeholder="Inserisci il tuo username", key="login_username")
            password = st.text_input("Password", type="password", placeholder="Inserisci la tua password", key="login_password")
            
            col1, col2 = st.columns([1, 1])
            with col1:
                login_button = st.form_submit_button("🚪 Accedi", type="primary", width='stretch', key="login_accedi_btn")
            with col2:
                reset_button = st.form_submit_button("🔄 Reset", type="secondary", width='stretch')
            
            if login_button:
                if username and password:
                    with st.spinner("Verifica credenziali..."):
                        user_data = self.auth.login_user(username, password, app_type="clinica")
                        
                        if user_data:
                            # Verifica che l'utente abbia accesso all'app clinica
                            app_access = user_data.get("app_access", "clinica")
                            if app_access not in ["clinica", "entrambe"]:
                                st.error("Accesso negato: questo utente non ha permessi per l'App Clinica. Contatta l'amministratore.")
                                try:
                                    tok = user_data.get("session_token")
                                except Exception:
                                    tok = None
                                if tok:
                                    url_anagrafica = append_session_query_param(anagrafica_app_base_url(), tok)
                                    link_button_compat(
                                        "↩️ Torna all'App Anagrafica",
                                        url=url_anagrafica,
                                        type="primary",
                                        open_in_new_tab=False,
                                    )
                            else:
                                st.session_state.user = user_data
                                st.session_state.logged_in = True
                                st.session_state.session_token = user_data['session_token']
                                st.session_state.pagina_corrente = PAGINA_HOME  # Imposta Home dopo login
                                
                                # IMPORTANTE: Carica SOLO l'API key dell'utente corrente, altrimenti resetta
                                if user_data.get('api_key_saved'):
                                    st.session_state.api_key = user_data['api_key_saved']
                                else:
                                    # Se l'utente non ha API key salvata, resetta quella nel session_state
                                    st.session_state.api_key = ""
                                
                                st.success(f"Benvenuto, {user_data['username']}!")
                                # Rimuovo sleep per velocizzare il login - rerun immediato
                                st.rerun()
                        else:
                            st.error("Credenziali non valide, utente disattivato o accesso negato all'App Clinica")
                else:
                    st.error("Inserisci username e password")
            
            if reset_button:
                st.info("Contatta l'amministratore per il reset della password")

        # Nota legale ridotta + Created by (centrata)
        st.markdown("""
        <div style="
            margin-top: 1rem;
            padding: 0.5rem 0.75rem;
            font-size: 0.75rem;
            color: #6D6E71;
            line-height: 1.4;
            border-top: 1px solid rgba(109,110,113,0.3);
            text-align: center;
        ">
            Strumento di supporto alla ricerca, uso esclusivo soci The Anatomical Network APS.<br/>
            <span style="opacity: 0.9;">Created by <strong>aNETomy</strong> | 2026</span>
        </div>
        """, unsafe_allow_html=True)

        # Stile pulsante Accedi rosso iniettato alla fine per massima priorità sul tema
        st.markdown("""
        <style>
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"],
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"] *,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button {
            background-color: #c41e3a !important;
            background: #c41e3a !important;
            border-color: #c41e3a !important;
            color: #ffffff !important;
        }
        [data-testid="stForm"] [data-testid="column"]:first-of-type [data-testid="baseButton-primary"]:hover,
        [data-testid="stForm"] [data-testid="column"]:first-of-type button:hover {
            background-color: #a01830 !important;
            background: #a01830 !important;
            border-color: #a01830 !important;
        }
        </style>
        """, unsafe_allow_html=True)

class PaginaHome:
    def mostra(self):
        from core.config import Config
        from core.auth import AuthManager
        from core.database import DatabaseManager

        _db_home = DatabaseManager(Config.DB_PATH)
        _auth_home = AuthManager(_db_home)
        _user_sess = st.session_state.get("user")
        _user_fase_home = None
        if _user_sess and _user_sess.get("user_id"):
            _user_fase_home = _auth_home.get_user_fase_progetto(_user_sess["user_id"]) or "Fase 1"

        # Carica il font Opificio in base64 - TEMPORANEAMENTE DISABILITATO PER DEBUG
        font_base64 = ""
        font_face_css = ""
        
        # Font Awesome e Google Fonts - caricati separatamente
        st.markdown("""
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700;900&display=swap">
        """, unsafe_allow_html=True)
        
        # CSS Custom - Versione Ultra Compatta
        st.markdown("""
        <style>
            .stApp {
                background: linear-gradient(135deg, #0a0a0a 0%, #1a1a2e 50%, #16213e 100%) !important;
            }
            .main .block-container {
                padding-top: 0.5rem;
                padding-bottom: 0.5rem;
                max-width: 1200px;
                margin: 0 auto;
            }
            .home-title {
                font-family: 'Opificio', 'Opificio';
                font-size: 1.8rem;
                font-weight: 700;
                text-align: center;
                margin-bottom: 3px;
                letter-spacing: 0.5px;
            }
            .home-title .logo-red {
                color: #ff3b4a;
            }
            .home-title .logo-grey {
                color: #94a3b8;
            }
            .home-title .logo-icon {
                color: #ff3b4a;
                margin-right: 8px;
            }
            .home-subtitle {
                font-family: 'Inter', sans-serif;
                font-size: 0.9rem;
                color: #e0e0e0;
                opacity: 0.9;
                text-align: center;
                margin-bottom: 5px;
            }
            .home-version {
                opacity: 0.7;
                font-size: 0.75rem;
                text-align: center;
                margin-bottom: 12px;
            }
            .feature-card {
                background: rgba(255,255,255,0.05);
                backdrop-filter: blur(20px);
                border-radius: 12px;
                padding: 12px;
                text-align: center;
                border: 1px solid rgba(255,255,255,0.1);
                transition: all 0.3s ease;
                height: 150px;
                min-height: 150px;
                max-height: 150px;
                width: 100%;
                margin-bottom: 8px;
                display: flex;
                flex-direction: column;
                justify-content: center;
                align-items: center;
                box-sizing: border-box;
                cursor: pointer;
                position: relative;
            }
            .feature-card.active {
                border-color: #dc2626;
                box-shadow: 0 10px 20px rgba(220,38,38,0.3);
            }
            .tutorial-section {
                background: rgba(255,255,255,0.08);
                backdrop-filter: blur(10px);
                border-radius: 12px;
                padding: 0;
                margin-top: 20px;
                margin-bottom: 20px;
                border: 1px solid rgba(220,38,38,0.4);
                overflow: hidden;
            }
            .tutorial-section-header {
                background: transparent;
                padding: 15px 25px;
                border-bottom: 2px solid rgba(220,38,38,0.6);
            }
            .tutorial-section-header h4 {
                color: #ffffff;
                font-size: 1.3rem;
                font-weight: 700;
                margin: 0;
                line-height: 1.4;
            }
            .tutorial-section-content {
                padding: 25px;
            }
            .tutorial-section h4 {
                color: #ff4444;
                font-size: 1.3rem;
                font-weight: 700;
                margin-bottom: 20px;
                line-height: 1.4;
            }
            .tutorial-section-content p {
                color: #f5f5f5;
                font-size: 1rem;
                line-height: 1.8;
                margin-bottom: 15px;
            }
            .tutorial-section-content p strong {
                color: #ffffff;
                font-weight: 700;
                font-size: 1.05rem;
            }
            .tutorial-section-content ul {
                color: #f5f5f5;
                font-size: 1rem;
                margin-left: 25px;
                margin-bottom: 15px;
                line-height: 1.8;
            }
            .tutorial-section-content li {
                margin-bottom: 12px;
                color: #f5f5f5;
            }
            .tutorial-section-content li strong {
                color: #ffffff;
                font-weight: 700;
            }
            .feature-card:hover {
                transform: translateY(-3px);
                box-shadow: 0 10px 20px rgba(255,68,68,0.2);
                border-color: #ff4444;
            }
            .feature-icon {
                font-size: 1.1rem;
                color: #dc2626;
                margin-bottom: 8px;
                flex-shrink: 0;
                height: 24px;
            }
            .feature-card h3 {
                color: #ffffff;
                font-size: 0.85rem;
                font-weight: 600;
                margin: 0 0 6px 0;
                line-height: 1.2;
                flex-shrink: 0;
                height: 32px;
                display: flex;
                align-items: center;
                justify-content: center;
            }
            .feature-card p {
                color: #e0e0e0;
                font-size: 0.7rem;
                opacity: 0.8;
                line-height: 1.3;
                margin: 0;
                flex-shrink: 0;
                height: 32px;
                display: flex;
                align-items: center;
                justify-content: center;
                text-align: center;
            }
            .feature-card-button-wrapper {
                position: absolute;
                bottom: 8px;
                right: 8px;
                z-index: 10;
            }
            .feature-card-small-button {
                min-width: 18px !important;
                width: 18px !important;
                height: 18px !important;
                padding: 0 !important;
                border-radius: 6px !important;
                background: rgba(255,255,255,0.1) !important;
                border: 1px solid rgba(220,38,38,0.3) !important;
                display: flex !important;
                align-items: center !important;
                justify-content: center !important;
            }
            .feature-card-small-button:hover {
                background: rgba(220,38,38,0.2) !important;
                border-color: #dc2626 !important;
            }
            .feature-card-small-button span {
                color: #dc2626 !important;
                font-size: 0.9rem !important;
            }
        </style>
        """, unsafe_allow_html=True)

        # Header Ultra Compatto - con colorazione logo (a e omy rosso, NET grigio)
        st.markdown(f"<div class='home-title'><i class='fas fa-brain logo-icon'></i> <span class='logo-grey'>a</span><span class='logo-red'>NET</span><span class='logo-grey'>omy</span><span class='logo-grey'><sup>®</sup></span> <span class='logo-grey'>Clinic AI</span></div>", unsafe_allow_html=True)
        st.markdown("<p class='home-subtitle'>Progetto di Ricerca Scientifica - Validazione Sistema AI per Analisi Clinica</p>", unsafe_allow_html=True)
        
        if _user_fase_home is None:
            fase_info = "Progetto in Fase 2 — accedi per la tua area clinica"
        elif _user_fase_home == "Fase 2":
            fase_info = "Progetto e account in Fase 2 (validazione clinica; consensi e GDPR)"
        else:
            fase_info = (
                "Progetto in Fase 2 — il tuo account è ancora in Fase 1 (sandbox) fino al passaggio ufficiale"
            )

        st.markdown(f"<p class='home-version'>Versione {Config.APP_VERSION} | GDPR Compliant | {fase_info}</p>", unsafe_allow_html=True)

        # Documentazione onboarding: Fase 1 (NDA+Contratto+Dichiarazione) vs Fase 2 (quattro tipi → Approved)
        user = st.session_state.get("user")
        if user and user.get("ruolo") != "admin":
            user_id = user.get("user_id")
            if user_id:
                if _user_fase_home == "Fase 1":
                    cache_key_doc = f"documenti_fase1_{user_id}"
                    if cache_key_doc not in st.session_state or time.time() - st.session_state.get(
                        f"{cache_key_doc}_time", 0
                    ) > 60:
                        documenti_ok, documenti_mancanti = _auth_home.verifica_documenti_fase1(user_id)
                        st.session_state[cache_key_doc] = (documenti_ok, documenti_mancanti)
                        st.session_state[f"{cache_key_doc}_time"] = time.time()
                    else:
                        documenti_ok, documenti_mancanti = st.session_state[cache_key_doc]

                    if not documenti_ok:
                        nome_pagina = (
                            "👤 Il Mio Profilo"
                            if user.get("ruolo") in ["operatore", "supervisore"]
                            else "👥 Gestione Utenti"
                        )
                        st.error("🔒 **ACCESSO LIMITATO - Documentazione Fase 1 incompleta**")
                        st.warning(
                            f"""
                    ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**

                    {chr(10).join([f"❌ {doc}" for doc in documenti_mancanti])}

                    **Cosa fare:**
                    1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                    2. Compila e firma i documenti mancanti
                    3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                    4. Attendi l'approvazione dell'amministratore

                    Una volta approvati tutti i documenti, avrai accesso completo alla piattaforma.
                    """
                        )
                        st.info(
                            f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione."
                        )
                        st.stop()
                else:
                    cache_key_f2 = f"documenti_fase2_gate_{user_id}"
                    if cache_key_f2 not in st.session_state or time.time() - st.session_state.get(
                        f"{cache_key_f2}_time", 0
                    ) > 60:
                        st_ok = _auth_home.get_user_status_legale(user_id) == "Approved"
                        st.session_state[cache_key_f2] = st_ok
                        st.session_state[f"{cache_key_f2}_time"] = time.time()
                    else:
                        st_ok = st.session_state[cache_key_f2]
                    if not st_ok:
                        nome_pagina = (
                            "👤 Il Mio Profilo"
                            if user.get("ruolo") in ["operatore", "supervisore"]
                            else "👥 Gestione Utenti"
                        )
                        st.error("🔒 **ACCESSO LIMITATO - Documentazione Fase 2 incompleta**")
                        st.warning(
                            """
                    ⚠️ **Per la Fase 2 (validazione clinica) completa e fai approvare:**

                    1. Contratto di co-sviluppo  
                    2. NDA  
                    3. Nomina a Responsabile del Trattamento  
                    4. Integrazione al registro dei trattamenti (Art. 30)

                    La dichiarazione collaboratore (sandbox / Fase 1) **non** sostituisce questi requisiti.
                    """
                        )
                        st.info(
                            f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione."
                        )
                        st.stop()

        # Riquadro principale: fase del *progetto* (Fase 2) — indipendente da come è impostato il singolo utente nel DB.
        _banner_fase_main = """
            <div style="background: rgba(59, 130, 246, 0.25); border-left: 4px solid #3b82f6; padding: 12px; margin-top: 12px; border-radius: 6px;">
                <p style="color: #dbeafe; margin: 0; font-size: 0.9rem; line-height: 1.5;">
                    <strong style="color: #93c5fd;">📋 FASE 2 — Validazione clinica (progetto):</strong> fase corrente dello studio con
                    <strong style="color: #ffffff;">consensi informati</strong>, trattamento dati reali e documentazione GDPR
                    (nomina / registro) secondo protocollo.
                </p>
            </div>
            """
        if _user_fase_home is None:
            _banner_fase_account = """
            <div style="background: rgba(148, 163, 184, 0.2); border-left: 4px solid #94a3b8; padding: 10px 12px; margin-top: 10px; border-radius: 6px;">
                <p style="color: #e2e8f0; margin: 0; font-size: 0.82rem; line-height: 1.45;">
                    <strong style="color: #f1f5f9;">Account</strong> — Accedi per vedere la
                    <strong style="color: #ffffff;">tua</strong> fase operativa (Fase 1 o Fase 2), assegnata dall&apos;amministratore.
                </p>
            </div>
            """
        elif _user_fase_home == "Fase 2":
            _banner_fase_account = """
            <div style="background: rgba(30, 58, 95, 0.45); border-left: 4px solid #60a5fa; padding: 10px 12px; margin-top: 10px; border-radius: 6px;">
                <p style="color: #cbd5e1; margin: 0; font-size: 0.82rem; line-height: 1.45;">
                    <strong style="color: #e0f2fe;">Il tuo profilo:</strong> <strong style="color: #ffffff;">Fase 2</strong>
                    (validazione clinica — stessi requisiti di consenso e GDPR del progetto).
                </p>
            </div>
            """
        else:
            _banner_fase_account = """
            <div style="background: rgba(16, 185, 129, 0.18); border-left: 4px solid #10b981; padding: 10px 12px; margin-top: 10px; border-radius: 6px;">
                <p style="color: #d1fae5; margin: 0; font-size: 0.82rem; line-height: 1.45;">
                    <strong style="color: #10b981;">Il tuo profilo:</strong> <strong style="color: #ffffff;">Fase 1 (sandbox)</strong>
                    — demo e dati sintetici; per l&apos;AI in sandbox non è richiesto il consenso informato come in Fase 2.
                    Il passaggio a <strong style="color: #ffffff;">Fase 2</strong> è deciso dall&apos;amministratore sul tuo utente.
                </p>
            </div>
            """
        _banner_fase = _banner_fase_main + _banner_fase_account
        # Streamlit interpreta righe con ≥4 spazi iniziali come blocco codice Markdown: l'HTML
        # indentato (come _banner_fase_*) verrebbe mostrato come testo. Allinea tutte le righe a sinistra.
        _home_banner_html = f"""
        <div style="background: linear-gradient(135deg, #1e3a8a 0%, #3b82f6 100%);
                    border-radius: 12px;
                    padding: 20px;
                    margin: 20px 0;
                    border: 2px solid #60a5fa;
                    box-shadow: 0 4px 6px rgba(0,0,0,0.3);">
            <h3 style="color: #ffffff; margin: 0 0 15px 0; font-size: 1.3rem; text-align: center;">
                🔬 PROGETTO DI RICERCA SCIENTIFICA
            </h3>
            <p style="color: #e0e7ff; margin: 0; text-align: center; font-size: 0.95rem; line-height: 1.6;">
                <strong style="color: #ffffff;">"Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata della valutazione medico/fisioterapica basata sul metodo SOAP e sulla codifica ICD-11, con anonimizzazione local-first dei dati sensibili"</strong>
            </p>
            {_banner_fase}
            <div style="margin-top: 15px; padding-top: 15px; border-top: 1px solid rgba(255,255,255,0.2);">
                <p style="color: #c7d2fe; margin: 5px 0; text-align: center; font-size: 0.85rem;">
                    <strong style="color: #ffffff;">⚠️ IMPORTANTE:</strong> Questo è un progetto di ricerca scientifica pura.
                    <strong style="color: #ffffff;">NON è un prodotto commerciale</strong> pronto per l'immissione sul mercato.
                </p>
                <p style="color: #c7d2fe; margin: 5px 0; text-align: center; font-size: 0.85rem;">
                    I dati sono trattati <strong style="color: #ffffff;">ESCLUSIVAMENTE per finalità di ricerca</strong> nel rispetto del protocollo di ricerca.
                </p>
            </div>
        </div>
        """
        _home_banner_html = "\n".join(line.lstrip() for line in _home_banner_html.splitlines())
        st.markdown(_home_banner_html, unsafe_allow_html=True)
        
        # Linea spaziatrice tra sottotitolo e box
        st.markdown("---")
        
        # Inizializza session_state per le card interattive
        if 'selected_feature' not in st.session_state:
            st.session_state.selected_feature = None

        # Definizione delle features con supporto video
        all_features = {
            "analizzare_colloqui": {
                "title": "Analizzare valutazioni SOAP",
                "icon": "microphone",
                "short_desc": "Raccogli e analizza valutazioni SOAP per ricerca scientifica.",
                "video_path": None,  # Aggiungi qui il percorso del video se disponibile (es: "tutorials/analizzare_colloqui.mp4")
                "tutorial": """
                <h4>🎙️ Come analizzare le valutazioni SOAP per la ricerca</h4>
                <p><strong>Funzionalità:</strong> Raccogli e analizza automaticamente valutazioni SOAP (Soggettivo, Oggettivo, Analisi, Piano) di partecipanti alla ricerca utilizzando l'intelligenza artificiale.</p>
                
                <p><strong>⚠️ IMPORTANTE - Progetto di Ricerca:</strong> Questa funzionalità è utilizzata ESCLUSIVAMENTE per finalità di ricerca scientifica. I dati sono trattati nel rispetto del protocollo di ricerca.</p>
                
                <p><strong>Come funziona:</strong></p>
                <ul>
                    <li><strong>Raccolta Dati:</strong> Vai alla sezione "Nuovo Colloquio" e inserisci il testo della valutazione SOAP del partecipante alla ricerca</li>
                    <li><strong>Anonimizzazione:</strong> I dati vengono anonimizzati automaticamente (local-first) prima dell'elaborazione AI</li>
                    <li><strong>ETL cognitivo (Gemini):</strong> il modello <strong>non</strong> è un decisore clinico; legge il linguaggio naturale de-identificato e lo <strong>struttura</strong> (parsing) in dati tabellari / serializzabili (SOAP, codici ICD-11, JSON di supporto)</li>
                    <li><strong>Statistica interna:</strong> eventuali calcoli quantitativi e ipotesi probabilistiche (es. propagazione su grafo) sono eseguiti da <strong>algoritmi deterministici</strong> del software su dati già validati — non da Gemini</li>
                    <li><strong>Validazione cartella (SOP-003):</strong> dopo l'estrazione i dati SOAP/codici sono <strong>scritti subito</strong> in <code>analisi</code>; dalla <strong>dashboard paziente</strong> rivedi referto e codici (SOAP/ICD) e completa la <strong>validazione cartella</strong> prima dell'uso definitivo in score e statistiche interne</li>
                    <li><strong>Raccolta Metriche:</strong> I dati convalidati supportano gli obiettivi del progetto (O1-O5)</li>
                </ul>
                
                <p><strong>Suggerimenti per Ricerca:</strong></p>
                <ul>
                    <li>Sii dettagliato nella valutazione SOAP: includi sintomi soggettivi e osservazioni oggettive</li>
                    <li>Verifica sempre il consenso informato del partecipante prima della raccolta dati</li>
                    <li>Fornisci feedback per migliorare le analisi AI (metrica O3 - usabilità)</li>
                    <li>Rispetta rigorosamente il protocollo di studio</li>
                </ul>
                """
            },
            "identificare_codici": {
                "title": "Identificare codici ICD-11",
                "icon": "qrcode",
                "short_desc": "Riconoscimento automatico codici ICD-11 per validazione ricerca.",
                "video_path": None,
                "tutorial": """
                <h4>🏷️ Identificazione automatica codici ICD-11 per ricerca</h4>
                <p><strong>Funzionalità:</strong> L'AI identifica automaticamente i codici ICD-11 per disfunzioni somatiche dall'analisi della valutazione SOAP. Questa funzionalità è utilizzata per validare l'obiettivo O2 del progetto di ricerca (accuratezza ≥ 85%).</p>
                
                <p><strong>⚠️ IMPORTANTE - Progetto di Ricerca:</strong> I codici identificati vengono utilizzati ESCLUSIVAMENTE per finalità di ricerca scientifica e validazione del sistema AI.</p>
                
                <p><strong>Come funziona:</strong></p>
                <ul>
                    <li><strong>Analisi automatica:</strong> Durante l'analisi della valutazione SOAP, l'AI identifica i codici ICD-11 rilevanti</li>
                    <li><strong>Validazione WHO:</strong> I codici vengono verificati tramite l'API WHO per garantire correttezza</li>
                    <li><strong>Validazione Ricercatore:</strong> in <strong>Codici &amp; VAS</strong> (dashboard) verifica e conferma i codici suggeriti; completa la <strong>validazione cartella (SOP-003)</strong> per l’uso definitivo nei flussi che la richiedono</li>
                    <li><strong>Raccolta Metriche:</strong> I codici vengono confrontati con panel di esperti per validazione O2</li>
                    <li><strong>Modifica manuale:</strong> Puoi sempre aggiungere, modificare o rimuovere codici manualmente</li>
                </ul>
                
                <p><strong>Obiettivo Ricerca (O2):</strong></p>
                <ul>
                    <li>Validazione accuratezza raccomandazioni ICD-11 (concordanza ≥ 85% con panel esperti FIFS)</li>
                    <li>Analisi statistica coordinata dall'Università di Firenze</li>
                    <li>Dati utilizzati per pubblicazione scientifica (anonimizzati)</li>
                </ul>
                """
            },
            "creare_report": {
                "title": "Creare report ricerca",
                "icon": "file-pdf",
                "short_desc": "Genera report PDF per documentazione ricerca.",
                "video_path": None,
                "tutorial": """
                <h4>📄 Generazione report per ricerca scientifica</h4>
                <p><strong>Funzionalità:</strong> Genera report PDF per documentazione del progetto di ricerca. I report vengono utilizzati ESCLUSIVAMENTE per finalità di ricerca scientifica.</p>
                
                <p><strong>⚠️ IMPORTANTE - Progetto di Ricerca:</strong> I report vengono generati ESCLUSIVAMENTE per documentazione del progetto di ricerca. NON sono utilizzati per assistenza sanitaria clinica o finalità commerciali.</p>
                
                <p><strong>Tipi di report disponibili:</strong></p>
                <ul>
                    <li><strong>Report Completo:</strong> Panoramica generale del partecipante alla ricerca con tutti i dati principali (anonimizzati)</li>
                    <li><strong>Report Iter Terapeutico:</strong> Analisi evolutiva con confronto tra visite (per validazione O4)</li>
                    <li><strong>Report Dettagliato:</strong> Report completo con tutti i dettagli clinici (anonimizzati)</li>
                    <li><strong>Report SOAP:</strong> Analisi SOAP singola o multipla in formato PDF (per validazione O1-O5)</li>
                </ul>
                
                <p><strong>Caratteristiche:</strong></p>
                <ul>
                    <li>Layout professionale con logo personalizzato</li>
                    <li>Grafici e metriche incluse (per analisi statistica)</li>
                    <li>Dati anonimizzati per conformità GDPR ricerca</li>
                    <li>Conforme alle normative sulla privacy e protocollo di ricerca</li>
                    <li>Utilizzati per pubblicazione scientifica (dati anonimizzati)</li>
                </ul>
                """
            },
            "generare_soap": {
                "title": "Generare analisi SOAP",
                "icon": "notes-medical",
                "short_desc": "Analisi SOAP complete e strutturate per ricerca scientifica.",
                "video_path": None,
                "tutorial": """
                <h4>📊 Analisi SOAP completa e strutturata per ricerca</h4>
                <p><strong>Funzionalità:</strong> Genera automaticamente analisi SOAP (Soggettivo, Oggettivo, Analisi, Piano) complete e strutturate dalla valutazione del partecipante alla ricerca. Questa funzionalità è utilizzata per validare gli obiettivi O1-O5 del progetto di ricerca.</p>
                
                <p><strong>⚠️ IMPORTANTE - Progetto di Ricerca:</strong> Le analisi SOAP vengono utilizzate ESCLUSIVAMENTE per finalità di ricerca scientifica e validazione del sistema AI.</p>
                
                <p><strong>Componenti SOAP:</strong></p>
                <ul>
                    <li><strong>S (Soggettivo):</strong> Sintomi e percezioni riferite dal partecipante alla ricerca</li>
                    <li><strong>O (Obiettivo):</strong> Osservazioni cliniche oggettive e misurazioni</li>
                    <li><strong>A (Analisi):</strong> Interpretazione, identificazione disfunzioni somatiche, codici ICD-11</li>
                    <li><strong>P (Piano):</strong> Piano terapeutico, obiettivi e follow-up</li>
                </ul>
                
                <p><strong>Come usare per Ricerca:</strong></p>
                <ul>
                    <li>Raccogli valutazione SOAP nella sezione "Nuovo Colloquio" (solo dopo consenso informato)</li>
                    <li>Clicca su "Analizza con AI" per generare l'analisi SOAP (dati anonimizzati automaticamente)</li>
                    <li><strong>VALIDAZIONE OBBLIGATORIA:</strong> dopo l’analisi AI apri la <strong>dashboard paziente</strong>, rivedi SOAP/codici e completa <strong>SOP-003</strong> (validazione cartella) prima dell’uso definitivo</li>
                    <li>Visualizza l'analisi nella dashboard del partecipante</li>
                    <li>Fornisci feedback per migliorare l'AI (metrica O3 - usabilità)</li>
                </ul>
                
                <p><strong>Obiettivi Ricerca:</strong></p>
                <ul>
                    <li>Validazione accuratezza analisi SOAP (O2, O3)</li>
                    <li>Creazione dataset anonimizzato (O5 - ≥ 500 valutazioni SOAP)</li>
                    <li>Validazione complexity score (O4)</li>
                    <li>Dati utilizzati per pubblicazione scientifica (anonimizzati)</li>
                </ul>
                """
            },
            "monitorare_followup": {
                "title": "Monitorare il follow-up",
                "icon": "chart-line",
                "short_desc": "Dashboard per tracking evolutivo partecipanti ricerca.",
                "video_path": None,
                "tutorial": """
                <h4>📈 Monitoraggio follow-up e tracking evolutivo per ricerca</h4>
                <p><strong>Funzionalità:</strong> Dashboard completa per monitorare l'evoluzione del partecipante alla ricerca nel tempo. Utilizzata per raccogliere dati per validazione obiettivi O1-O5 del progetto di ricerca.</p>
                <p><strong>⚠️ IMPORTANTE - Progetto di Ricerca:</strong> I dati di follow-up vengono utilizzati ESCLUSIVAMENTE per finalità di ricerca scientifica nel rispetto del protocollo di ricerca.</p>
                
                <p><strong>Caratteristiche:</strong></p>
                <ul>
                    <li><strong>Dashboard partecipante:</strong> Visualizzazione completa di tutti i dati del partecipante alla ricerca</li>
                    <li><strong>QR Code:</strong> Genera QR code univoco per accesso rapido alle informazioni</li>
                    <li><strong>Tracking evolutivo:</strong> Grafici e metriche per visualizzare l'evoluzione nel tempo (per validazione O4 - complexity score)</li>
                    <li><strong>Follow-up programmati:</strong> Gestione appuntamenti e controlli futuri per raccolta dati ricerca</li>
                </ul>
                
                <p><strong>Come usare per Ricerca:</strong></p>
                <ul>
                    <li>Accedi alla dashboard del partecipante dalla lista "I Miei Pazienti"</li>
                    <li>Visualizza le metriche evolutive e i grafici di progressione (dati anonimizzati per analisi statistica)</li>
                    <li>Scansiona il QR code per accesso rapido in futuro</li>
                    <li>Programma follow-up dalla sezione dedicata (solo per finalità di ricerca)</li>
                    <li>I dati vengono utilizzati per validazione obiettivi O1-O5 del progetto</li>
                </ul>
                """
            },
            "privacy_codice": {
                "title": "Privacy e anonimizzazione",
                "icon": "shield-alt",
                "short_desc": "Anonimizzazione local-first e codici per privacy ricerca.",
                "video_path": None,
                "tutorial": """
                <h4>🆔 Privacy, anonimizzazione e sicurezza per ricerca</h4>
                <p><strong>Funzionalità:</strong> Sistema di privacy e sicurezza basato su anonimizzazione local-first, codici alfanumerici automatici e riconoscimento tramite QR code. Asset tecnologico fondamentale per il brevetto.</p>
                
                <p><strong>⚠️ IMPORTANTE - Anonimizzazione Local-First:</strong> I dati vengono anonimizzati AUTOMATICAMENTE sulla VPS OVH (Roubaix, Francia - UE) prima di qualsiasi elaborazione AI esterna. Questo è un asset tecnologico fondamentale per il brevetto.</p>
                
                <p><strong>Come funziona:</strong></p>
                <ul>
                    <li><strong>Codice automatico:</strong> Ogni partecipante alla ricerca riceve un codice univoco alfanumerico (es. P-123456)</li>
                    <li><strong>Anonimizzazione Local-First:</strong> I dati vengono anonimizzati automaticamente sulla VPS prima dell'invio all'AI esterna</li>
                    <li><strong>QR Code:</strong> Generazione automatica di QR code per accesso rapido e sicuro</li>
                    <li><strong>Riconoscimento:</strong> Scannerizza il QR code per identificare rapidamente un partecipante</li>
                    <li><strong>Privacy GDPR:</strong> I dati sono protetti e accessibili solo ai ricercatori autorizzati nel progetto</li>
                    <li><strong>Nessun dato identificativo condiviso:</strong> Solo dati anonimizzati vengono elaborati dall'AI esterna</li>
                </ul>
                
                <p><strong>Metodi di accesso:</strong></p>
                <ul>
                    <li><strong>Ricerca manuale:</strong> Inserisci il codice partecipante nella ricerca</li>
                    <li><strong>QR Code webcam:</strong> Scannerizza con la webcam dalla sezione "Cerca Paziente"</li>
                    <li><strong>QR Code upload:</strong> Carica un'immagine del QR code</li>
                </ul>
                
                <p><strong>Conformità GDPR Ricerca:</strong></p>
                <ul>
                    <li>Anonimizzazione conforme Art. 9(2)(i) GDPR (ricerca scientifica)</li>
                    <li>Dati identificativi conservati solo per durata progetto + 5 anni (max)</li>
                    <li>Dati anonimizzati possono essere conservati indefinitamente per ricerca futura</li>
                </ul>
                
                <p><strong>Sicurezza:</strong></p>
                <ul>
                    <li>Codici univoci garantiscono l'identificazione corretta</li>
                    <li>Accesso controllato tramite sistema di autorizzazioni</li>
                    <li>Conformità GDPR per la protezione dei dati</li>
                </ul>
                """
            }
        }
        
        # CSS per button completamente invisibili che coprono le card
        st.markdown("""
        <style>
            .card-click-area {
                position: relative;
                margin-bottom: 8px;
            }
            .card-click-area .feature-card {
                position: relative;
                z-index: 1;
            }
            .card-click-button-wrapper {
                position: absolute;
                bottom: 8px;
                right: 8px;
                z-index: 10;
            }
            button[data-testid*='btn_'] {
                min-width: 32px !important;
                width: 32px !important;
                height: 32px !important;
                padding: 4px !important;
                border-radius: 6px !important;
                background: rgba(255,255,255,0.1) !important;
                border: 1px solid rgba(220,38,38,0.3) !important;
            }
            button[data-testid*='btn_']:hover {
                background: rgba(220,38,38,0.2) !important;
                border-color: #dc2626 !important;
            }
        </style>
        """, unsafe_allow_html=True)
        
        # Features Grid - Prima riga (card cliccabili direttamente)
        cols = st.columns(3, gap="small")
        feature_keys_row1 = ["analizzare_colloqui", "identificare_codici", "creare_report"]
        
        for i, key in enumerate(feature_keys_row1):
            feature = all_features[key]
            with cols[i]:
                is_active = st.session_state.selected_feature == key
                card_class = "feature-card active" if is_active else "feature-card"
                
                # Card HTML
                st.markdown(f"""
                <div class='card-click-area'>
                    <div class='{card_class}'>
                        <div class='feature-icon'><i class='fas fa-{feature['icon']}'></i></div>
                        <h3>{feature['title']}</h3>
                        <p>{feature['short_desc']}</p>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
                # Button Streamlit funzionante con testo "Leggi di più"
                button_clicked = st.button("Leggi di più", key=f"btn_{key}", width='stretch', type="secondary", help="")
                
                # Stile per il bottone con colori rossi
                st.markdown(f"""
                <style>
                    .stButton > button[data-testid*="btn_{key}"],
                    button[data-testid*="btn_{key}"] {{
                        width: 100% !important;
                        height: 20px !important;
                        max-height: 20px !important;
                        padding: 0 !important;
                        margin: 0 !important;
                        margin-top: 8px !important;
                        border-radius: 6px !important;
                        background: rgba(220,38,38,0.2) !important;
                        border: 1px solid rgba(220,38,38,0.4) !important;
                        position: relative !important;
                        box-sizing: border-box !important;
                        font-size: 0.7rem !important;
                        line-height: 20px !important;
                        color: #ffffff !important;
                        transition: all 0.3s ease !important;
                    }}
                    .stButton > button[data-testid*="btn_{key}"]:hover,
                    button[data-testid*="btn_{key}"]:hover {{
                        background: rgba(220,38,38,0.35) !important;
                        border-color: #dc2626 !important;
                        color: #ffffff !important;
                        transform: translateY(-1px) !important;
                        box-shadow: 0 4px 8px rgba(220,38,38,0.3) !important;
                    }}
                </style>
                """, unsafe_allow_html=True)
                
                # Gestisci il click del button
                if button_clicked:
                    if st.session_state.selected_feature == key:
                        st.session_state.selected_feature = None
                    else:
                        st.session_state.selected_feature = key
                    st.rerun()

        # Features Grid - Seconda riga (card cliccabili direttamente)
        cols2 = st.columns(3, gap="small")
        feature_keys_row2 = ["generare_soap", "monitorare_followup", "privacy_codice"]
        
        for i, key in enumerate(feature_keys_row2):
            feature = all_features[key]
            with cols2[i]:
                is_active = st.session_state.selected_feature == key
                card_class = "feature-card active" if is_active else "feature-card"
                
                # Card HTML
                st.markdown(f"""
                <div class='card-click-area'>
                    <div class='{card_class}'>
                        <div class='feature-icon'><i class='fas fa-{feature['icon']}'></i></div>
                        <h3>{feature['title']}</h3>
                        <p>{feature['short_desc']}</p>
                    </div>
                </div>
                """, unsafe_allow_html=True)
                
                # Button Streamlit funzionante con testo "Leggi di più"
                button_clicked = st.button("Leggi di più", key=f"btn_{key}", width='stretch', type="secondary", help="")
                
                # Stile per il bottone con colori rossi
                st.markdown(f"""
                <style>
                    .stButton > button[data-testid*="btn_{key}"],
                    button[data-testid*="btn_{key}"] {{
                        width: 100% !important;
                        height: 20px !important;
                        max-height: 20px !important;
                        padding: 0 !important;
                        margin: 0 !important;
                        margin-top: 8px !important;
                        border-radius: 6px !important;
                        background: rgba(220,38,38,0.2) !important;
                        border: 1px solid rgba(220,38,38,0.4) !important;
                        position: relative !important;
                        box-sizing: border-box !important;
                        font-size: 0.7rem !important;
                        line-height: 20px !important;
                        color: #ffffff !important;
                        transition: all 0.3s ease !important;
                    }}
                    .stButton > button[data-testid*="btn_{key}"]:hover,
                    button[data-testid*="btn_{key}"]:hover {{
                        background: rgba(220,38,38,0.35) !important;
                        border-color: #dc2626 !important;
                        color: #ffffff !important;
                        transform: translateY(-1px) !important;
                        box-shadow: 0 4px 8px rgba(220,38,38,0.3) !important;
                    }}
                </style>
                """, unsafe_allow_html=True)
                
                # Gestisci il click del button
                if button_clicked:
                    if st.session_state.selected_feature == key:
                        st.session_state.selected_feature = None
                    else:
                        st.session_state.selected_feature = key
                    st.rerun()
        
        # Mostra tutorial se una card è selezionata
        if st.session_state.selected_feature:
            selected = all_features[st.session_state.selected_feature]
            
            # Sezione tutorial - usa componenti Streamlit nativi invece di HTML
            st.markdown('<div class="tutorial-section">', unsafe_allow_html=True)
            
            # Estrai e renderizza il contenuto usando componenti Streamlit
            tutorial_content = selected['tutorial'].strip()
            
            # Parsa l'HTML e convertilo in componenti Streamlit
            import re
            
            # Estrai il titolo h4 e mettilo nella barra rossa in alto
            h4_match = re.search(r'<h4>(.*?)</h4>', tutorial_content, re.DOTALL)
            if h4_match:
                st.markdown(f'<div class="tutorial-section-header"><h4>{h4_match.group(1).strip()}</h4></div>', unsafe_allow_html=True)
            
            # Contenuto principale
            st.markdown('<div class="tutorial-section-content">', unsafe_allow_html=True)
            
            # Estrai tutti i paragrafi
            paragraphs = re.findall(r'<p>(.*?)</p>', tutorial_content, re.DOTALL)
            for p in paragraphs:
                # Rimuovi tag strong e convertili in markdown
                p_text = re.sub(r'<strong>(.*?)</strong>', r'**\1**', p)
                st.markdown(p_text.strip())
            
            # Estrai tutte le liste
            lists = re.findall(r'<ul>(.*?)</ul>', tutorial_content, re.DOTALL)
            for ul in lists:
                # Estrai gli elementi li
                items = re.findall(r'<li>(.*?)</li>', ul, re.DOTALL)
                for item in items:
                    # Rimuovi tag strong e convertili in markdown
                    item_text = re.sub(r'<strong>(.*?)</strong>', r'**\1**', item)
                    st.markdown(f"- {item_text.strip()}")
            
            st.markdown('</div>', unsafe_allow_html=True)
            st.markdown('</div>', unsafe_allow_html=True)
            
            # Mostra video se disponibile
            if selected.get('video_path'):
                import os
                video_path = selected['video_path']
                if os.path.exists(video_path):
                    st.video(video_path)
                elif video_path.startswith('http'):
                    # Supporto per video da URL
                    st.video(video_path)
            
            # Bottone per chiudere
            col1, col2, col3 = st.columns([1, 1, 1])
            with col2:
                if st.button("❌ Chiudi tutorial", key="close_tutorial", width='stretch'):
                    st.session_state.selected_feature = None
                    st.rerun()


class PaginaNuovoPaziente:
    """Pagina per la registrazione di nuovi partecipanti alla ricerca - VERSIONE FUNZIONANTE"""
    
    def __init__(self, paziente_model):
        self.paziente_model = paziente_model
    
    def mostra(self):
        user_role = st.session_state.user.get('ruolo')
        user_id = st.session_state.user.get('user_id')

        from core.auth import AuthManager

        auth_manager = AuthManager(self.paziente_model.db)
        user_fase = auth_manager.get_user_fase_progetto(user_id)
        fase_2_globale = auth_manager.get_fase_2_globale()

        # Onboarding documenti: in Fase 1 servono NDA+Contratto+Dichiarazione; in Fase 2 no (si usa stato legale sotto)
        if user_role != "admin":
            if user_fase == "Fase 1":
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                if not documenti_ok:
                    nome_pagina = (
                        "👤 Il Mio Profilo" if user_role in ["operatore", "supervisore"] else "👥 Gestione Utenti"
                    )
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 incompleta**")
                    st.warning(
                        f"""
                ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**

                {chr(10).join([f"❌ {doc}" for doc in documenti_mancanti])}

                **Cosa fare:**
                1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                2. Compila e firma i documenti mancanti
                3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                4. Attendi l'approvazione dell'amministratore

                Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                """
                    )
                    st.info(
                        f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione."
                    )
                    return

        # Blocco creazione pazienti reali se Fase 2 non abilitata (tranne admin)
        if user_fase == 'Fase 2' and not fase_2_globale and user_role != 'admin':
            st.error("❌ **Fase 2 non ancora abilitata**")
            st.warning("""
            ⚠️ **Fase 2 (Studio di Validazione Clinica) non è ancora stata abilitata dall'amministratore**
            
            Attualmente puoi utilizzare solo la **Fase 1 (Ambiente Sandbox)** con dati sintetici.
            
            L'amministratore abiliterà la Fase 2 dopo il completamento della documentazione prevista.
            """)
            return
        
        # Verifica stato legale (solo per Fase 2, non per admin)
        if user_fase == 'Fase 2' and user_role != 'admin':
            user_status_legale = auth_manager.get_user_status_legale(user_id)
            if user_status_legale != 'Approved':
                st.error("❌ **Documentazione legale incompleta**")
                st.warning("""
                ⚠️ Per registrare partecipanti alla ricerca (Fase 2), è necessario completare e far approvare:
                1. Contratto Co-Sviluppo
                2. NDA (Accordo di Riservatezza)
                3. Nomina a Responsabile del Trattamento (sezione GDPR e Privacy)
                4. Integrazione al Registro dei Trattamenti (Art. 30 — stessa sezione)

                La dichiarazione collaboratore (Fase 1 / sandbox) non è requisito per la Fase 2.
                """)
                return

        _pref_cod = st.session_state.pop("nuovo_paziente_prefill_codice", None)
        if _pref_cod:
            st.session_state["nuovo_paz_codice_input"] = str(_pref_cod).strip().upper()
        
        # Mostra header appropriato
        if user_fase == 'Fase 1':
            st.header("🎮 Fase 1 - Crea Paziente Demo")
            # Marcatore per CSS: pulsante "Apri App Anagrafica" rosso come login
            st.markdown('<div class="fase1-crea-demo-page" style="display:none" aria-hidden="true"></div>', unsafe_allow_html=True)
            with st.expander("🔒 Ambiente Demo (Fase 1) - Esercitazione per Fase 2", expanded=False):
                st.markdown("""
                **Obiettivo:** Familiarizzare con la procedura di creazione pazienti e colloqui prima di iniziare la Fase 2 (ricerca clinica reale).

                **Come procedere:**

                1. **Crea pazienti demo usando dati inventati:**
                   - Inventa nomi, date, età e condizioni cliniche fittizie
                   - Esempio: "Mario Rossi, 45 anni, dolore lombare da 2 settimane..."
                   - **Non usare MAI dati di pazienti reali!**

                2. **Crea colloqui per esercitarti:**
                   - Dopo aver creato il paziente, puoi creare colloqui normalmente
                   - Inserisci testi di colloqui inventati per testare l'analisi AI
                   - Questo ti permetterà di familiarizzare con tutto il flusso di lavoro

                3. **Preparati per la Fase 2:**
                   - Usa questa fase per capire come funziona la piattaforma
                   - Testa tutte le funzionalità con dati demo
                   - Quando passerai alla Fase 2, saprai esattamente come procedere

                **Identità centralizzata:** il codice (P-XXXXXX) si crea nell'**App Anagrafica** → Nuovo paziente → Genera nuovo codice. Poi cerca qui il paziente con quel codice.

                **Vantaggi della Fase 1:**
                - Zero rischio GDPR (solo dati inventati)
                - Nessun consenso informato richiesto
                - Familiarizzazione completa con l'interfaccia
                - Preparazione alla procedura della Fase 2
                - Test di tutte le funzionalità in sicurezza
                """)
        else:
            st.header("👤 Registrazione Nuovo Partecipante alla Ricerca")
            st.info("⚠️ **IMPORTANTE - Progetto di Ricerca:** Assicurati di aver ottenuto il consenso informato del partecipante prima della registrazione, conforme al protocollo di ricerca.")
            st.warning("""
            **🔒 Tutela APS (Fase 2):** Per un **partecipante reale** sei responsabile del consenso informato.
            Puoi anche registrare **dati inventati** (esercitazione): in quel caso il consenso non è richiesto
            e il caso non conta come partecipante allo studio.
            """)
            if _pref_cod:
                _cod_allinea = str(_pref_cod).strip().upper()
                st.success(
                    f"**Allineamento scheda clinica:** stai completando dati iniziali o consenso Fase 2 per **`{_cod_allinea}`**. "
                    "Colloqui e dati già salvati in Clinica **restano su questo codice**: non creare un **secondo** P- per la stessa persona."
                )
                st.info(
                    "Se in **App Anagrafica** la scheda con **questo stesso codice** non esiste ancora, va creata lì (coordinamento con segreteria / protocollo) **senza** generare un P- sostitutivo. "
                    "Se la scheda esiste già, aggiorna solo ciò che manca (consensi, contatti, ecc.) e torna qui con lo **stesso** codice nel modulo sotto."
                )
            st.markdown("""
            **📋 Identità centralizzata (Privacy by Design)** — due casi:

            1. **Partecipante già presente in Clinica** (hai un **P-XXXXXX** già usato, es. arrivi dalla dashboard o dall’etichetta): **non** serve «Genera nuovo codice» per lui. Completa qui sotto parametri clinici e consenso informato sul **codice esistente**. In Anagrafica verifica o crea la scheda **con quel P-** (mai un secondo codice per la stessa persona).

            2. **Partecipante mai registrato** (nessun P-): in **App Anagrafica** → **Nuovo paziente** → **Genera nuovo codice**, salva, poi incolla qui il nuovo **P-**.
            """)
        
        st.info(
            "Questa pagina **non è nel menu laterale**: si apre **automaticamente dalla dashboard** se mancano i dati clinici iniziali "
            "(o il consenso in Fase 2). Puoi arrivarci anche da **I Miei Pazienti** con *Registra nuovo paziente* se serve."
        )

        from urllib.parse import quote as _quote_anag_url

        _base_anag_url = (anagrafica_app_base_url() or "").strip().rstrip("/")
        _cod_in_modulo = (st.session_state.get("nuovo_paz_codice_input") or "").strip().upper()
        _anag_con_codice = bool(
            _cod_in_modulo.startswith("P-") and len(_cod_in_modulo) >= 4
        )
        if _anag_con_codice:
            url_anagrafica = f"{_base_anag_url}?codice={_quote_anag_url(_cod_in_modulo)}"
        else:
            url_anagrafica = _base_anag_url
        url_anagrafica = append_session_query_param(
            url_anagrafica, st.session_state.get("session_token")
        )
        st.markdown("---")
        st.subheader("🆔 App Anagrafica — identità (stesso codice o nuovo)")
        if _anag_con_codice:
            st.success(
                f"**Codice già in Clinica:** `{_cod_in_modulo}`. "
                "Usa il **pulsante rosso** qui sotto: si apre l’App Anagrafica sulla pagina **«Nuovo paziente»** "
                "con **questo stesso P-** già nel campo codice. Compila nome, cognome, contatti e premi **Salva** in Anagrafica. "
                "Poi torna qui e completa il modulo clinico sotto (stesso codice)."
            )
        if user_fase == "Fase 2":
            if _anag_con_codice:
                st.info(
                    "Se la scheda anagrafica esiste già, si aprirà il **dettaglio**; se manca, resterai su **Nuovo paziente** con il codice precompilato. "
                    "Non generare un altro P- per la stessa persona."
                )
            else:
                st.info("""
                - **Codice già noto (P-…):** inseriscilo nel campo sotto, poi usa il pulsante rosso: l’Anagrafica si apre **già con quel codice**.
                - **Serve un codice nuovo:** Anagrafica → **Nuovo paziente** → **Genera nuovo codice** → salva → torna qui e inserisci il P- nel modulo sotto (oppure **Cerca Paziente** in Clinica).
                """)
        else:
            if _anag_con_codice:
                st.info(
                    "Non serve **Genera nuovo codice** per questo partecipante: il P- è già quello di Clinica. "
                    "Solo il pulsante rosso → salva in Anagrafica → torna qui."
                )
            else:
                st.info("""
                1. Clicca il pulsante rosso per aprire l'**App Anagrafica**.  
                2. Vai in **Nuovo paziente** → **Genera nuovo codice** → compila nome, cognome, contatti e salva.  
                3. Torna qui in **App Clinica** → **Cerca Paziente** e inserisci il codice (o scansiona il QR stampato dall'Anagrafica).
                """)
        # Link stilizzato rosso (#c41e3a), testo bianco (classe per override CSS Streamlit)
        url_escaped = html.escape(url_anagrafica, quote=True)
        if _anag_con_codice:
            _btn_anag = f"📋 Apri Anagrafica — scheda per {_cod_in_modulo}"
        else:
            _btn_anag = (
                "📋 Apri App Anagrafica"
                if user_fase == "Fase 2"
                else "📋 Apri App Anagrafica (Nuovo paziente)"
            )
        st.markdown(
            f'<a href="{url_escaped}" target="_self" rel="noopener noreferrer" class="fase1-apri-anagrafica-link" '
            'style="display:inline-block;padding:0.5rem 1.25rem;background-color:#c41e3a;color:#ffffff;'
            'border:1px solid #c41e3a;border-radius:0.5rem;text-decoration:none;font-weight:500;'
            'margin-top:0.5rem;margin-bottom:0.5rem;box-shadow:0 1px 3px rgba(0,0,0,0.2);" '
            'onmouseover="this.style.backgroundColor=\'#a01830\';this.style.borderColor=\'#a01830\';" '
            'onmouseout="this.style.backgroundColor=\'#c41e3a\';this.style.borderColor=\'#c41e3a\';" '
            f'>{html.escape(_btn_anag)}</a>',
            unsafe_allow_html=True,
        )
        st.caption("L'identità e il QR identificativo si gestiscono solo in Anagrafica; la Clinica lavora solo con il codice (nessun nome/cognome).")

        st.markdown("---")
        st.subheader("🩺 Dati clinici (solo codice anonimo)")
        if user_fase == "Fase 2":
            st.markdown(
                "Inserisci il **codice P-** (quello già in uso se stai allineando la scheda, oppure quello appena creato in Anagrafica) e i **parametri clinici** "
                "(età, sesso, peso, altezza, note). **Nessun nome o dato identificativo** in questo modulo: restano in Anagrafica."
            )
        else:
            st.markdown(
                "Dopo aver creato l'identità in **App Anagrafica**, inserisci qui il **codice P-** e i **parametri clinici** "
                "(età, sesso, peso, altezza, note). **Nessun nome o dato identificativo**: restano solo in Anagrafica."
            )

        tipo_supervisore = st.session_state.user.get("tipo_supervisore")
        with st.form("form_dati_clinici_nuovo_paziente", clear_on_submit=False):
            st.text_input(
                "Codice paziente *",
                placeholder="P-XXXXXX",
                help="Stesso codice generato e salvato in App Anagrafica.",
                key="nuovo_paz_codice_input",
            )
            data_visita = st.date_input(
                "Data visita / primo contatto clinico *",
                value=date.today(),
            )
            c1, c2 = st.columns(2)
            with c1:
                eta_in = st.number_input(
                    "Età (anni)",
                    min_value=0,
                    max_value=150,
                    value=0,
                    step=1,
                    help="Lascia 0 se non nota.",
                )
            with c2:
                sesso_in = st.selectbox(
                    "Sesso",
                    options=["", "M", "F"],
                    format_func=lambda x: "—" if x == "" else x,
                )
            c3, c4 = st.columns(2)
            with c3:
                peso_in = st.number_input(
                    "Peso (kg)",
                    min_value=0.0,
                    max_value=500.0,
                    value=0.0,
                    step=0.1,
                    help="Lascia 0 se non noto.",
                )
            with c4:
                altezza_in = st.number_input(
                    "Altezza (cm)",
                    min_value=0.0,
                    max_value=300.0,
                    value=0.0,
                    step=0.5,
                    help="Lascia 0 se non nota.",
                )
            note_in = st.text_area("Note cliniche (opzionale)", height=100, placeholder="Sintesi clinica anonima, es. quadro funzionale…")

            consenso_checkbox = False
            dati_sintetici_save = True
            if user_fase == "Fase 2":
                tipo_dato = st.radio(
                    "Tipo di scheda",
                    [
                        "Partecipante reale (studio — richiede consenso)",
                        "Dati inventati (esercitazione — senza consenso)",
                    ],
                    key="nuovo_paz_tipo_dato_f2",
                )
                is_reale = tipo_dato.startswith("Partecipante reale")
                dati_sintetici_save = not is_reale
                if is_reale:
                    consenso_checkbox = st.checkbox(
                        "Confermo di aver ottenuto il consenso informato del partecipante, conforme al protocollo di ricerca.",
                        value=False,
                    )
                else:
                    st.caption(
                        "Caso di esercitazione: verrà marcato come dati sintetici e non entrerà "
                        "nelle statistiche dei partecipanti reali."
                    )
            else:
                dati_sintetici_save = True

            submitted = st.form_submit_button("💾 Salva dati clinici", type="primary")

            if submitted:
                codice_clean = (st.session_state.get("nuovo_paz_codice_input") or "").strip().upper()
                if not codice_clean:
                    st.error("Inserisci il codice paziente (P-…).")
                else:
                    eta_val = None if eta_in == 0 else int(eta_in)
                    peso_val = None if peso_in == 0.0 else float(peso_in)
                    altezza_val = None if altezza_in == 0.0 else float(altezza_in)
                    note_val = (note_in or "").strip() or None
                    if user_fase == "Fase 2" and not dati_sintetici_save:
                        consenso_save = bool(consenso_checkbox)
                    else:
                        consenso_save = False

                    if (
                        eta_val is None
                        and not (sesso_in or "").strip()
                        and peso_val is None
                        and altezza_val is None
                        and not note_val
                    ):
                        st.error(
                            "Compila almeno un dato clinico (età, sesso, peso, altezza o note) "
                            "prima di salvare: altrimenti la scheda resta incompleta."
                        )
                    else:
                        ok, msg = self.paziente_model.aggiorna_dati_clinici_per_codice(
                            codice_clean,
                            data_visita,
                            eta=eta_val,
                            sesso=sesso_in or None,
                            peso=peso_val,
                            altezza=altezza_val,
                            note=note_val,
                            user_id=user_id,
                            user_role=user_role,
                            tipo_supervisore=tipo_supervisore,
                            user_fase_progetto=user_fase,
                            consenso_informato=consenso_save,
                            dati_sintetici=dati_sintetici_save,
                        )
                        if ok:
                            # Nota: evitare redirect/rerun "immediati" dentro al form.
                            # Usiamo un flag e completiamo la navigazione appena fuori dal blocco del form.
                            st.session_state["_post_save_redirect_dashboard"] = True
                            st.session_state["_post_save_redirect_paziente_id"] = msg
                            st.session_state["_bypass_intake_gate_once"] = msg
                            st.session_state.scheda_clinica_salvata_msg = (
                                f"Dati clinici salvati per **{msg}**. Dashboard aggiornata."
                            )
                        else:
                            st.error(msg)

        # Redirect post-submit (fuori dal form) verso la dashboard del paziente.
        if st.session_state.get("_post_save_redirect_dashboard"):
            pid = st.session_state.pop("_post_save_redirect_paziente_id", None)
            st.session_state.pop("_post_save_redirect_dashboard", None)
            if pid:
                st.session_state.paziente_corrente = pid
                st.session_state.pagina_corrente = PAGINA_DASHBOARD_PAZIENTE
                st.rerun()
                # Safety: in alcune versioni/condizioni Streamlit il codice può continuare a renderizzare
                # nello stesso run; blocchiamo l'esecuzione per evitare UI "ferma" dopo il salvataggio.
                st.stop()

class PaginaRicercaPaziente:
    """Pagina per la ricerca di partecipanti alla ricerca esistenti - VERSIONE COMPLETA"""
    
    def __init__(self, paziente_model):
        self.paziente_model = paziente_model
    
    def mostra(self):
        st.header("🔍 Ricerca Partecipante alla Ricerca")
        
        # 🔒 BLOCCO FASE 1: Verifica documenti necessari (solo per utenti non admin)
        user = st.session_state.get('user')
        if user and user.get('ruolo') != 'admin':
            user_id = user.get('user_id')
            if user_id:
                from core.auth import AuthManager
                auth_manager = AuthManager(self.paziente_model.db)
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                
                if not documenti_ok:
                    # Determina il nome corretto della pagina in base al ruolo
                    user_role_local = user.get('ruolo')
                    nome_pagina = "👤 Il Mio Profilo" if user_role_local in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**")
                    st.warning(f"""
                    ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                    
                    {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                    
                    **Cosa fare:**
                    1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                    2. Compila e firma i documenti mancanti
                    3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                    4. Attendi l'approvazione dell'amministratore
                    
                    Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                    """)
                    st.info(f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
        
        # README di aiuto
        from ui.components import UIComponents
        UIComponents.mostra_readme_aiuto(
            "Guida: Ricerca Paziente",
            UIComponents.get_readme_cerca_paziente(),
            expanded=False,
            icona="📖"
        )
        st.markdown("---")

        # Riepilogo conteggi (cache 45s): stessi criteri di «I Miei Pazienti» (accessi + tipo_accesso)
        user_stats = st.session_state.get("user")
        if user_stats and user_stats.get("user_id"):
            _uid = user_stats["user_id"]
            # Come «I Miei Pazienti»: ruolo in minuscolo (coerenza con _get_pazienti_accessibili_ids)
            _role = ((user_stats.get("ruolo") or "").strip().lower() or None)
            _tipo_sup = user_stats.get("tipo_supervisore")
            if _tipo_sup is not None:
                _tipo_sup = str(_tipo_sup).strip() or None
            # Invalida cache Streamlit da versioni precedenti (solo chiave per user_id)
            st.session_state.pop(f"cache_stat_cerca_paziente_{_uid}", None)
            st.session_state.pop(f"cache_stat_cerca_paziente_{_uid}_time", None)
            _ck = f"cache_stat_cerca_paziente_{_uid}_{_role or ''}_{_tipo_sup or ''}"
            _ct = f"{_ck}_time"
            if _ck not in st.session_state or time.time() - st.session_state.get(_ct, 0) > 45:
                _stats = self.paziente_model.get_statistiche_ricerca_paziente(
                    _uid, user_role=_role or None, tipo_supervisore=_tipo_sup
                )
                st.session_state[_ck] = _stats
                st.session_state[_ct] = time.time()
            else:
                _stats = st.session_state[_ck]
            m1, m2, m3, m4, m5 = st.columns(5)
            with m1:
                st.metric(
                    "Totale sistema",
                    _stats.get("totale_db", 0),
                    help="Partecipanti non eliminati nel database (tutti gli utenti)",
                )
            with m2:
                st.metric(
                    "Miei pazienti",
                    _stats.get("miei_accessibili", 0),
                    help="Partecipanti a cui hai accesso (come nella lista «I Miei Pazienti»)",
                )
            with m3:
                st.metric(
                    "Come referente",
                    _stats.get("come_referente", 0),
                    help="Come colonna «Come Referente» in I Miei Pazienti (esclusi solo-sandbox Fase 1)",
                )
            with m4:
                st.metric(
                    "Come autorizzato",
                    _stats.get("come_autorizzato", 0),
                    help="Come colonna «Come Autorizzato» in I Miei Pazienti",
                )
            with m5:
                st.metric(
                    "Sandbox (Fase 1)",
                    _stats.get("sandbox", 0),
                    help="Tra i tuoi accessi: dati sintetici Fase 1 (stesso tipo_accesso «sandbox»)",
                )
            st.caption(
                f"Pazienti attivi (nei tuoi accessi): **{_stats.get('pazienti_attivi', 0)}** — "
                "stesso criterio `stato_trattamento = attivo` della metrica «Pazienti Attivi» in I Miei Pazienti."
            )
            st.markdown("---")
        
        # Reset automatico quando si entra nella pagina
        if "risultati_ricerca" not in st.session_state:
            self._reset_ricerca()
        
        # Redirect a dashboard gestito in app.py (nessun render intermedio)
        
        # 1.5. SEZIONE SCAN QR CODE
        with st.expander("📱 Scan QR Code", expanded=False):
            # Funzione helper per decodificare QR code da immagine
            def decodifica_qr_da_immagine(immagine):
                """Decodifica QR code da un'immagine usando OpenCV (supporto nativo)"""
                try:
                    import cv2
                    import numpy as np
                    from PIL import Image
                    import io
                    
                    # Gestisci diversi tipi di input
                    if hasattr(immagine, 'read'):  # UploadedFile da Streamlit
                        immagine.seek(0)
                        img_pil = Image.open(io.BytesIO(immagine.read()))
                        img_array = np.array(img_pil)
                    elif isinstance(immagine, Image.Image):  # PIL Image
                        img_array = np.array(immagine)
                    elif isinstance(immagine, np.ndarray):  # NumPy array
                        img_array = immagine
                    else:
                        # Prova a convertire in array
                        img_array = np.array(immagine)
                    
                    # Assicurati che sia un array NumPy valido
                    if not isinstance(img_array, np.ndarray):
                        return None
                    
                    # Converti in formato BGR se necessario (OpenCV usa BGR)
                    if len(img_array.shape) == 3:
                        if img_array.shape[2] == 3:  # RGB
                            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGB2BGR)
                        elif img_array.shape[2] == 4:  # RGBA
                            img_bgr = cv2.cvtColor(img_array, cv2.COLOR_RGBA2BGR)
                        else:
                            img_bgr = img_array
                    else:
                        # Immagine in scala di grigi
                        img_bgr = img_array
                    
                    # Assicurati che sia uint8
                    if img_bgr.dtype != np.uint8:
                        img_bgr = img_bgr.astype(np.uint8)
                    
                    # OpenCV QRCodeDetector (supporto nativo dalla v4.x)
                    qr_detector = cv2.QRCodeDetector()
                    
                    # Decodifica QR code (usa detectAndDecode per singolo QR)
                    retval, decoded_info, points, straight_qrcode = qr_detector.detectAndDecodeMulti(img_bgr)
                    
                    if retval and decoded_info:
                        # Prendi il primo QR code trovato
                        if isinstance(decoded_info, (list, tuple)) and len(decoded_info) > 0:
                            qr_data = decoded_info[0]
                        else:
                            qr_data = decoded_info
                        if qr_data and qr_data.strip():
                            return qr_data.strip()
                    
                    # Prova anche con detectAndDecode (singolo QR, più veloce)
                    retval, decoded_info, points, straight_qrcode = qr_detector.detectAndDecode(img_bgr)
                    if retval and decoded_info and decoded_info.strip():
                        return decoded_info.strip()
                    
                    return None
                except ImportError:
                    st.warning("⚠️ Funzione scansione non disponibile. Contatta l'amministratore.")
                    return None
                except Exception as e:
                    # Non mostrare errore per ogni frame, solo log
                    return None
            
            # Funzione helper per processare QR code trovato
            def processa_qr_trovato(qr_data):
                """Processa un QR code trovato e reindirizza se necessario"""
                if not qr_data:
                    return
                
                st.success(f"✅ QR Code scannerizzato: `{qr_data}`")
                
                # Identifica il paziente (con verifica accesso)
                user = st.session_state.get('user', {})
                user_id = user.get('user_id')
                user_role = user.get('ruolo')
                tipo_supervisore = user.get('tipo_supervisore')
                risultato = self.paziente_model.identifica_paziente_da_qr(qr_data, user_id=user_id, user_role=user_role, tipo_supervisore=tipo_supervisore)
                
                if risultato.get('trovato'):
                    paziente_id = risultato['paziente']['id']
                    st.success(f"✅ **Partecipante alla ricerca trovato:** `{paziente_id}`")
                    
                    if st.button("👀 Vai alla Dashboard", key="vai_dashboard_qr", type="primary"):
                        _naviga_dashboard_paziente(paziente_id, reset_callback=self._reset_ricerca)
                else:
                    st.error(f"❌ {risultato.get('errore', 'Partecipante alla ricerca non trovato')}")
            
            # Tab per diversi metodi di input
            tab_webcam, tab_upload, tab_manuale = st.tabs(["📷 Webcam", "📁 Carica Immagine", "⌨️ Input Manuale"])
            
            with tab_webcam:
                camera_image = st.camera_input(
                    "📷 Scansiona QR Code",
                    key="qr_scanner"
                )
                
                if camera_image:
                    # Mostra anteprima
                    st.image(camera_image, caption="📷 Immagine acquisita - Scansione in corso...", width=300)
                    
                    # Tenta decodifica automatica
                    with st.spinner("🔍 Scansione QR code..."):
                        qr_data = decodifica_qr_da_immagine(camera_image)
                    
                    if qr_data:
                        st.success(f"✅ QR Code rilevato: `{qr_data}`")
                        processa_qr_trovato(qr_data)
                    else:
                        st.warning("⚠️ Nessun QR code rilevato.")
            
            with tab_upload:
                uploaded_file = st.file_uploader(
                    "Carica immagine QR Code",
                    type=['png', 'jpg', 'jpeg'],
                    key="upload_qr_image"
                )
                
                if uploaded_file:
                    from PIL import Image
                    immagine = Image.open(uploaded_file)
                    st.image(immagine, caption="Immagine caricata", width=300)
                    
                    if st.button("🔍 Decodifica QR Code", key="decodifica_upload", type="primary"):
                        qr_data = decodifica_qr_da_immagine(immagine)
                        if qr_data:
                            processa_qr_trovato(qr_data)
                        else:
                            st.warning("⚠️ Nessun QR code rilevato nell'immagine. Assicurati che l'immagine contenga un QR code valido.")
            
            with tab_manuale:
                col_manual1, col_manual2 = st.columns([3, 1])
                
                with col_manual1:
                    codice_manuale = st.text_input(
                        "Codice Partecipante (dal QR Code)",
                        placeholder="es: P-AE71AC",
                        key="codice_manuale_qr"
                    )
                
                with col_manual2:
                    if st.button("🔍 Cerca", key="cerca_codice_manuale", type="primary", width='stretch'):
                        if codice_manuale:
                            user = st.session_state.get('user', {})
                            user_id = user.get('user_id')
                            user_role = user.get('ruolo')
                            tipo_supervisore = user.get('tipo_supervisore')
                            risultato = self.paziente_model.identifica_paziente_da_qr(codice_manuale.strip(), user_id=user_id, user_role=user_role, tipo_supervisore=tipo_supervisore)
                            
                            if risultato.get('trovato'):
                                paziente_id = risultato['paziente']['id']
                                st.success(f"✅ **Partecipante alla ricerca trovato:** `{paziente_id}`")
                                _naviga_dashboard_paziente(paziente_id, reset_callback=self._reset_ricerca)
                            else:
                                st.error(f"❌ {risultato.get('errore', 'Partecipante alla ricerca non trovato')}")
                        else:
                            st.error("❌ Inserisci un codice paziente")
        
        st.markdown("---")
        
        # 2. RICERCA AGGIORNATA con widget normali (non form) per permettere aggiornamento immediato
        col1, col2 = st.columns([2, 1])
        
        with col1:
            criterio_ricerca = st.selectbox(
                "Cerca per:", 
                ["codice", "data_registrazione", "data_incontri", "eta", "sesso", "stato"],
                format_func=lambda x: {
                    "codice": "Codice Paziente",
                    "data_registrazione": "Data Prima Registrazione", 
                    "data_incontri": "Data Incontri/Visite",
                    "eta": "Età",
                    "sesso": "Sesso", 
                    "stato": "Stato Trattamento"
                }[x],
                key="criterio_ricerca_select"
            )
        
        with col2:
            termine_ricerca = ""
            
            # Usa una key che include direttamente il criterio - quando cambia il criterio, la key cambia
            # e Streamlit crea automaticamente un nuovo widget
            widget_key = f"termine_ricerca_{criterio_ricerca}"
            
            if criterio_ricerca == "sesso":
                # Mostra selectbox con opzioni F, M, @
                termine_ricerca = st.selectbox(
                    "Sesso",
                    ["", "M", "F", "@"],
                    index=0,
                    key=widget_key,
                    help="Seleziona il sesso del paziente"
                )
            elif criterio_ricerca in ["data_registrazione", "data_incontri"]:
                st.info("Formati: YYYY, YYYY-MM, YYYY-MM-DD")
                termine_ricerca = st.text_input(
                    "Data", 
                    placeholder="es: 2024, 2024-03, 2024-03-15",
                    key=widget_key
                )
            else:
                termine_ricerca = st.text_input(
                    "Termine di ricerca", 
                    placeholder="Inserisci il termine...",
                    key=widget_key
                )
        
        col_btn1, col_btn2 = st.columns([1, 1])
        with col_btn1:
            cerca_button = st.button("🔍 Cerca", type="primary", width='stretch', key="btn_cerca_paziente")
        with col_btn2:
            reset_button = st.button("🔄 Reset Ricerca", type="secondary", width='stretch', key="btn_reset_ricerca")
        
        if reset_button:
            self._reset_ricerca()
            st.rerun()
        
        if cerca_button:
            if not termine_ricerca:
                st.error("❌ Inserisci un termine di ricerca")
            else:
                with st.spinner("Ricerca in corso..."):
                    # Ottieni informazioni utente per filtrare i risultati
                    user = st.session_state.get('user', {})
                    user_id = user.get('user_id')
                    user_role = user.get('ruolo')
                    tipo_supervisore = user.get("tipo_supervisore")
                    if tipo_supervisore is not None:
                        tipo_supervisore = str(tipo_supervisore).strip() or None

                    risultati = self.paziente_model.cerca_pazienti(
                        criterio_ricerca,
                        termine_ricerca,
                        user_id=user_id,
                        user_role=user_role,
                        tipo_supervisore=tipo_supervisore,
                    )
                    st.session_state.risultati_ricerca = risultati
                    st.session_state.criterio_ricerca = criterio_ricerca
                    st.session_state.termine_ricerca = termine_ricerca
                    st.rerun()
        
        # 3. MOSTRA RISULTATI CON INFO AGGIUNTIVE
        if "risultati_ricerca" in st.session_state:
            risultati = st.session_state.risultati_ricerca
            
            if risultati:
                st.success(f"✅ Trovati {len(risultati)} pazienti")
                
                # Info sul tipo di ricerca
                criterio = st.session_state.get('criterio_ricerca')
                termine = st.session_state.get('termine_ricerca')
                tipo_ricerca = {
                    'data_registrazione': '📅 Pazienti registrati in questa data',
                    'data_incontri': '🎙️ Pazienti con colloqui in questa data'
                }.get(criterio, f'Criterio: {criterio}')
                
                st.info(f"**{tipo_ricerca}**: '{termine}'")
                
                for i, paziente in enumerate(risultati):
                    col1, col2, col3 = st.columns([2, 2, 1])
                    
                    with col1:
                        st.write(f"**Codice:** `{paziente['id']}`")
                        st.caption(f"📅 Data registrazione: {paziente['data_registrazione'] or 'N/D'}")
                        if paziente['data_visita']:
                            st.caption(f"🩺 Data ultima visita: {paziente['data_visita']}")
                    
                    with col2:
                        st.write(f"**Sesso:** {paziente['sesso'] or 'N/D'}")
                        if paziente['eta']:
                            st.caption(f"🎂 Età: {paziente['eta']}")
                        st.caption(f"📊 Stato: {paziente.get('stato_trattamento', 'attivo')}")
                        # Mostra colloqui analizzati invece di incontri
                        # Calcola dinamicamente se non presente nel dizionario
                        if 'colloqui_analizzati' in paziente:
                            colloqui_analizzati = paziente.get('colloqui_analizzati', 0) or 0
                        else:
                            # Fallback: calcola dinamicamente
                            try:
                                from models.colloqui import ColloquioModel
                                from core.database import DatabaseManager
                                from core.config import Config
                                db = DatabaseManager(Config.DB_PATH)
                                cm = ColloquioModel(db)
                                colloqui_analizzati = len(cm.get_colloqui_analizzati(paziente['id']))
                            except Exception:
                                colloqui_analizzati = 0
                        st.caption(f"📊 Colloqui Analizzati: {colloqui_analizzati}")
                    
                    with col3:
                        if st.button("👀 Seleziona", key=f"sel_{i}", width='stretch', type="primary"):
                            st.session_state.paziente_selezionato = paziente['id']
                            _naviga_dashboard_paziente(
                                paziente['id'],
                                preloaded_paziente=paziente,
                                reset_callback=self._reset_ricerca,
                            )
                            return
                    
                    st.markdown("---")
                
                # Pulsante per reset risultati
                if st.button("🗑️ Cancella Risultati Ricerca", type="secondary"):
                    self._reset_ricerca()
                    st.rerun()
                    
            else:
                st.info("🔍 Nessun paziente trovato")
                if st.session_state.get('termine_ricerca'):
    def _reset_ricerca(self):
        """Resetta completamente lo stato della ricerca"""
        keys_to_reset = [
            'risultati_ricerca',
            'criterio_ricerca', 
            'termine_ricerca',
            'paziente_selezionato'
        ]
        
        for key in keys_to_reset:
            if key in st.session_state:
                del st.session_state[key]


class PaginaMieiPazienti:
    """Cockpit di Triage: lista privacy-first (solo ID), KPI evolutivo (PHS, Δ%, SCC, HRV, sparkline), vista card/tabella."""
    
    def __init__(self, paziente_model, analisi_model=None, hrv_model=None):
        self.paziente_model = paziente_model
        self.hrv_model = hrv_model
        self.analisi_model = analisi_model
    
    def _get_kpi_paziente(self, paziente_id):
        """Ritorna dict con phs_attuale, delta_phs_pct (vs ultimo controllo), scc, hrv_rmssd, phs_ultimi_5 (per sparkline)."""
        out = {'phs_attuale': None, 'delta_phs_pct': None, 'scc': None, 'hrv_rmssd': None, 'phs_ultimi_5': [], 'priorita': 5}
        if not self.analisi_model or not paziente_id:
            return out
        try:
            analisi_list = self.analisi_model.get_analisi_paziente(paziente_id)
            if not analisi_list or not isinstance(analisi_list, list):
                return out
            # Ultime 5 per sparkline (ordine cronologico: vecchio → nuovo)
            rev = list(reversed(analisi_list[:5]))
            for a in rev:
                soap = a.get('analisi_soap') or a.get('soap_analysis')
                phs = _estrai_phs_da_soap(soap) if soap else None
                if phs is not None:
                    out['phs_ultimi_5'].append(float(phs))
            # PHS attuale (ultima analisi)
            prima = analisi_list[0]
            soap = prima.get('analisi_soap') or prima.get('soap_analysis')
            out['phs_attuale'] = _estrai_phs_da_soap(soap) if soap else None
            out['priorita'] = _estrai_priorita_da_soap(soap) if soap else 5
            # SCC
            scc = prima.get('score_complessita')
            if scc is not None:
                try:
                    out['scc'] = float(scc)
                except (TypeError, ValueError):
                    pass
            # Δ PHS % vs precedente (ultimo controllo)
            if len(analisi_list) >= 2:
                prev_soap = analisi_list[1].get('analisi_soap') or analisi_list[1].get('soap_analysis')
                phs_prev = _estrai_phs_da_soap(prev_soap) if prev_soap else None
                if out['phs_attuale'] is not None and phs_prev is not None and float(phs_prev) != 0:
                    out['delta_phs_pct'] = round(((float(out['phs_attuale']) - float(phs_prev)) / float(phs_prev)) * 100, 1)
        except Exception:
            pass
        
        # Recupera HRV (RMSSD) se disponibile
        if self.hrv_model and paziente_id:
            try:
                dati_hrv = self.hrv_model.get_hrv_paziente(paziente_id, limit=1)
                if dati_hrv and len(dati_hrv) > 0:
                    ultima_hrv = dati_hrv[0]
                    rmssd = ultima_hrv.get('rmssd')
                    if rmssd is not None:
                        try:
                            out['hrv_rmssd'] = float(rmssd)
                        except (TypeError, ValueError):
                            pass
            except Exception:
                pass
        
        return out
    
    def mostra(self):
        st.header("👥 I Miei Pazienti")
        
        # Pulisci eventuali residui dell'app anagrafica che potrebbero interferire
        _clear_session_keys('dettaglio_codice_paziente', 'anagrafica_search_term')
        
        # 🔒 BLOCCO FASE 1: Verifica documenti necessari (solo per utenti non admin) - con cache 60s
        user = st.session_state.get('user')
        if user and user.get('ruolo') != 'admin':
            user_id = user.get('user_id')
            if user_id:
                cache_key_doc = f'documenti_fase1_miei_{user_id}'
                if cache_key_doc not in st.session_state or time.time() - st.session_state.get(f'{cache_key_doc}_time', 0) > 60:
                    from core.auth import AuthManager
                    auth_manager = AuthManager(self.paziente_model.db)
                    documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                    st.session_state[cache_key_doc] = (documenti_ok, documenti_mancanti)
                    st.session_state[f'{cache_key_doc}_time'] = time.time()
                else:
                    documenti_ok, documenti_mancanti = st.session_state[cache_key_doc]
                if not documenti_ok:
                    # Determina il nome corretto della pagina in base al ruolo
                    user_role_local = user.get('ruolo')
                    nome_pagina = "👤 Il Mio Profilo" if user_role_local in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    
                    st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**")
                    st.warning(f"""
                    ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                    
                    {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                    
                    **Cosa fare:**
                    1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                    2. Compila e firma i documenti mancanti
                    3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                    4. Attendi l'approvazione dell'amministratore
                    
                    Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                    """)
                    st.info(f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
        
        # README di aiuto
        from ui.components import UIComponents
        UIComponents.mostra_readme_aiuto(
            "Guida: I Miei Pazienti",
            UIComponents.get_readme_miei_pazienti(),
            expanded=False,
            icona="📖"
        )
        # Informazioni sui tipi di accesso subito sotto la guida (in alto)
        with st.expander("ℹ️ Informazioni sui tipi di accesso", expanded=False):
            st.markdown("""
            **👑 Referente (Ricercatore Referente):**
            - Sei il **ricercatore principale** responsabile del partecipante alla ricerca
            - Hai **accesso completo** a tutti i dati del partecipante (per finalità di ricerca)
            - Puoi **condividere l'accesso** con altri ricercatori autorizzati
            - Puoi **modificare e eliminare** i dati del partecipante (nel rispetto del protocollo)
            - Il partecipante è stato registrato da te o ti è stato assegnato come referente
            
            **✅ Autorizzato:**
            - Hai ricevuto **accesso condiviso** dal ricercatore referente
            - I tuoi **permessi** dipendono da quelli concessi dal referente
            - Puoi visualizzare e modificare solo le sezioni autorizzate
            - **Non puoi eliminare** il partecipante (solo il referente può)
            """)
        st.markdown("---")
        
        user = st.session_state.get('user')
        if not user:
            st.error("❌ **ERRORE:** Non sei autenticato. Effettua il login.")
            return
        
        user_id = user.get('user_id')
        user_role = user.get('ruolo', '').lower() if user.get('ruolo') else None
        tipo_supervisore = user.get('tipo_supervisore')
        if not user_id:
            st.error("❌ **ERRORE:** Informazioni utente incomplete.")
            return
        
        # Cache lista pazienti 45s per transizioni veloci
        cache_key_lista = f'cache_pazienti_miei_{user_id}'
        cache_time_key = f'{cache_key_lista}_time'
        if cache_key_lista not in st.session_state or time.time() - st.session_state.get(cache_time_key, 0) > 45:
            with st.spinner("Caricamento partecipanti alla ricerca..."):
                pazienti = self.paziente_model.get_pazienti_operatore(user_id, user_role, tipo_supervisore)
            st.session_state[cache_key_lista] = pazienti
            st.session_state[cache_time_key] = time.time()
        else:
            pazienti = st.session_state[cache_key_lista]
        
        if not pazienti:
            # Invalida cache quando lista vuota (nuovo utente o nessun paziente)
            if cache_key_lista in st.session_state:
                _clear_session_keys(cache_key_lista, cache_time_key)
            st.info("📭 **Nessun paziente trovato**")
            st.markdown("""
            Non hai ancora pazienti assegnati come terapista referente o autorizzato.
            
            Puoi:
            - **Registrare un nuovo paziente** (sarai automaticamente il terapista referente)
            - **Cercare un paziente esistente** e richiedere l'accesso al terapista referente
            """)
            
            col1, col2 = st.columns(2)
            with col1:
                if st.button("👤 Registra Nuovo Paziente", type="primary", width='stretch'):
                    _vai_a_pagina(PAGINA_NUOVO_PAZIENTE)
            with col2:
                if st.button("🔍 Cerca Paziente", type="secondary", width='stretch'):
                    _vai_a_pagina(PAGINA_CERCA_PAZIENTE)
            return
        
        # Statistiche
        pazienti_referente = [p for p in pazienti if p.get('tipo_accesso') == 'referente']
        pazienti_autorizzati = [p for p in pazienti if p.get('tipo_accesso') == 'autorizzato']
        pazienti_attivi = [p for p in pazienti if p.get('stato_trattamento') == 'attivo']
        
        # Totale sistema: cache breve (stesso TTL della lista)
        count_cache_key = f'cache_totale_sistema_{user_id}'
        count_time_key = f'{count_cache_key}_time'
        if count_cache_key not in st.session_state or time.time() - st.session_state.get(count_time_key, 0) > 45:
            with self.paziente_model.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM pazienti WHERE data_eliminazione IS NULL')
                totale_pazienti_sistema = cursor.fetchone()[0]
            st.session_state[count_cache_key] = totale_pazienti_sistema
            st.session_state[count_time_key] = time.time()
        else:
            totale_pazienti_sistema = st.session_state[count_cache_key]
        
        col1, col2, col3, col4, col5 = st.columns(5)
        with col1:
            st.metric("Totale Sistema", totale_pazienti_sistema, help="Totale pazienti inseriti da tutti gli utenti")
        with col2:
            st.metric("Miei Pazienti", len(pazienti), help="Pazienti a cui hai accesso")
        with col3:
            st.metric("Come Referente", len(pazienti_referente))
        with col4:
            st.metric("Come Autorizzato", len(pazienti_autorizzati))
        with col5:
            st.metric("Pazienti Attivi", len(pazienti_attivi))
        
        st.markdown("---")
        
        # Ricerca per ID (privacy-first: salta a un codice senza mostrare nomi)
        ricerca_id = st.text_input(
            "🔍 Cerca per codice paziente (P-XXXXXX)",
            placeholder="Es. P-FD622F",
            key="ricerca_id_miei_pazienti"
        ).strip().upper()
        
        # Filtri + Ordinamento + Vista
        col_f1, col_f2, col_f3, col_f4 = st.columns(4)
        with col_f1:
            filtro_tipo = st.selectbox(
                "Filtra per tipo accesso",
                ["Tutti", "Come Referente", "Come Autorizzato"],
                key="filtro_tipo_pazienti"
            )
        with col_f2:
            filtro_stato = st.selectbox(
                "Filtra per stato",
                ["Tutti", "Attivi", "Non attivi"],
                key="filtro_stato_pazienti"
            )
        with col_f3:
            ordina_per = st.selectbox(
                "Ordina per",
                [
                    "Ultimo incontro (default)",
                    "Codice paziente (A-Z)",
                    "Priorità AI (Urgente → Bassa)",
                    "Complessità SCC (alta → bassa)",
                    "Alert PHS (peggioramento %)",
                ],
                key="ordina_pazienti"
            )
        with col_f4:
            vista_modo = st.radio("Vista", ["Vista Card", "Vista Tabellare Compatta"], key="vista_miei_pazienti", horizontal=True)
        
        # Applica filtri
        pazienti_filtrati = pazienti.copy()
        if filtro_tipo == "Come Referente":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get('tipo_accesso') == 'referente']
        elif filtro_tipo == "Come Autorizzato":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get('tipo_accesso') == 'autorizzato']
        if filtro_stato == "Attivi":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get('stato_trattamento') == 'attivo']
        elif filtro_stato == "Non attivi":
            pazienti_filtrati = [p for p in pazienti_filtrati if p.get('stato_trattamento') != 'attivo']
        
        # Filtro ricerca ID (substring sul codice)
        if ricerca_id:
            pazienti_filtrati = [p for p in pazienti_filtrati if (p.get('id') or '').upper().find(ricerca_id) >= 0]
        
        # Arricchisci con KPI per ordinamento e visualizzazione (PHS, Δ%, SCC, sparkline)
        for p in pazienti_filtrati:
            p['_kpi'] = self._get_kpi_paziente(p.get('id')) if self.analisi_model else {}
        
        # Ordina
        if ordina_per == "Ultimo incontro (default)":
            pazienti_filtrati.sort(key=lambda x: x.get('data_ultimo_incontro') or '', reverse=True)
        elif ordina_per == "Codice paziente (A-Z)":
            pazienti_filtrati.sort(key=lambda x: x.get('id', ''))
        elif ordina_per == "Priorità AI (Urgente → Bassa)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('priorita', 5))
        elif ordina_per == "Complessità SCC (alta → bassa)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('scc') or 0, reverse=True)
        elif ordina_per == "Alert PHS (peggioramento %)":
            pazienti_filtrati.sort(key=lambda x: (x.get('_kpi') or {}).get('delta_phs_pct') or 0)  # più negativo = peggioramento
        
        st.markdown(f"**Risultati:** {len(pazienti_filtrati)} pazienti (solo ID, nessun dato identificativo)")
        st.markdown("---")
        
        # Mostra lista: Privacy-First (solo ID), KPI, sparkline, vista card o tabellare
        if pazienti_filtrati:
            vista_card = vista_modo == "Vista Card"
            if not vista_card:
                # Intestazione vista tabellare compatta
                h1, h2, h3, h4, h5, h6, h7, h8 = st.columns([1.2, 0.6, 0.5, 0.5, 0.5, 0.5, 1, 0.6])
                with h1:
                    st.markdown("**ID Paziente**")
                with h2:
                    st.markdown("**PHS**")
                with h3:
                    st.markdown("**Δ%**")
                with h4:
                    st.markdown("**SCC**")
                with h5:
                    st.markdown("**Colloqui**")
                with h6:
                    st.markdown("**HRV**")
                with h7:
                    st.markdown("**Trend**")
                with h8:
                    st.markdown("**Azione**")
                st.markdown("---")
            for paziente in pazienti_filtrati:
                pid = paziente.get('id', '')
                kpi = paziente.get('_kpi') or {}
                phs = kpi.get('phs_attuale')
                delta = kpi.get('delta_phs_pct')
                scc = kpi.get('scc')
                hrv_rmssd = kpi.get('hrv_rmssd')
                phs_5 = kpi.get('phs_ultimi_5') or []
                n_colloqui = paziente.get('colloqui_analizzati')
                if n_colloqui is None:
                    n_colloqui = 0
                try:
                    n_colloqui = int(n_colloqui)
                except (TypeError, ValueError):
                    n_colloqui = 0
                
                # Indicatore cromatico PHS (Verde / Arancio / Rosso)
                if phs is not None:
                    if phs >= 7:
                        phs_color, phs_label = "#22c55e", "🟢"
                    elif phs >= 4:
                        phs_color, phs_label = "#f97316", "🟠"
                    else:
                        phs_color, phs_label = "#ef4444", "🔴"
                    phs_display = f"{phs_label} {phs}/10"
                else:
                    phs_display = "N/D"
                
                tipo_accesso = paziente.get('tipo_accesso', '')
                if tipo_accesso == 'referente':
                    tipo_badge, tipo_colore = "👑 Referente", "#2E86AB"
                elif tipo_accesso == 'autorizzato':
                    tipo_badge, tipo_colore = "✅ Autorizzato", "#f59e0b"
                else:
                    tipo_badge, tipo_colore = "—", "#6b7280"
                
                if vista_card:
                    with st.container():
                        c1, c2, c3, c4, c5, c6, c7, c8 = st.columns([1.2, 0.8, 0.8, 0.9, 0.6, 0.7, 1.2, 0.8])
                        with c1:
                            st.markdown(f"**`{pid}`**")
                            st.markdown(f"""<span style="background:{tipo_colore};color:white;padding:2px 6px;border-radius:3px;font-size:0.7rem;">{tipo_badge}</span>""", unsafe_allow_html=True)
                            if paziente.get('data_ultimo_incontro'):
                                st.caption(f"🩺 {paziente['data_ultimo_incontro'][:10]}")
                        with c2:
                            st.metric("PHS", phs_display, help="Salute percepita 0-10")
                        with c3:
                            delta_str = f"{delta:+.1f}%" if delta is not None else "N/D"
                            st.metric("Δ PHS %", delta_str, help="Vs ultimo controllo")
                        with c4:
                            scc_str = f"{scc:.0f}" if scc is not None else "N/D"
                            st.metric("SCC", scc_str, help="Complessità 0-100")
                        with c5:
                            st.metric("Colloqui", n_colloqui, help="Numero colloqui analizzati")
                        with c6:
                            hrv_str = f"{hrv_rmssd:.1f}" if hrv_rmssd is not None else "N/D"
                            st.metric("HRV", hrv_str, help="RMSSD (ms) - Variabilità frequenza cardiaca")
                        with c7:
                            _render_phs_sparkline(phs_5, height=36, width=100)
                        with c8:
                            if st.button("👀 Apri", key=f"apri_{pid}", type="primary", width='stretch'):
                                _naviga_dashboard_paziente(pid, preloaded_paziente=paziente)
                        st.markdown("---")
                else:
                    # Vista tabellare compatta: una riga per paziente
                    r1, r2, r3, r4, r5, r6, r7, r8 = st.columns([1.2, 0.6, 0.5, 0.5, 0.5, 0.5, 1, 0.6])
                    with r1:
                        st.markdown(f"`{pid}`")
                    with r2:
                        st.caption(phs_display)
                    with r3:
                        st.caption(f"{delta:+.1f}%" if delta is not None else "—")
                    with r4:
                        st.caption(f"{scc:.0f}" if scc is not None else "—")
                    with r5:
                        st.caption(str(n_colloqui))
                    with r6:
                        st.caption(f"{hrv_rmssd:.1f}" if hrv_rmssd is not None else "—")
                    with r7:
                        _render_phs_sparkline(phs_5, height=28, width=80)
                    with r8:
                        if st.button("Apri", key=f"apri_t_{pid}", type="primary", width='stretch'):
                            _naviga_dashboard_paziente(pid, preloaded_paziente=paziente)
        else:
            st.info("🔍 Nessun paziente corrisponde ai filtri o alla ricerca.")

class PaginaNuovoColloquioUnificato:
    """Pagina per il colloquio unificato - VERSIONE DEFINITIVA CON ANALYSIS SERVICE"""
    
    def __init__(self, colloquio_model, analysis_service, analisi_model=None):
        self.colloquio_model = colloquio_model
        self.analysis_service = analysis_service  # Questo è l'AnalysisService
        self.analisi_model = analisi_model
        self._colloquio_analysis_v2 = _build_colloquio_analysis_service_v2(
            colloquio_model=colloquio_model,
            analisi_model=analisi_model,
        )

    def _salva_analisi_colloquio(self, colloquio_id, paziente_id, risultati):
        """Salva analisi SOAP e metadati se il model analisi è disponibile."""
        self._colloquio_analysis_v2.salva_analisi_colloquio(
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            risultati=risultati,
        )

    def _marca_data_analisi_colloquio(self, colloquio_id):
        """Aggiorna la data di analisi sul colloquio."""
        self._colloquio_analysis_v2.marca_data_analisi_colloquio(colloquio_id)

    def _aggiorna_note_operatore(self, colloquio_id, note_aggiuntive):
        """Aggiorna note operatore se presenti."""
        self._colloquio_analysis_v2.aggiorna_note_operatore(
            colloquio_id=colloquio_id,
            note_aggiuntive=note_aggiuntive,
        )

    def _anonimizza_testo_colloquio(self, testo, paziente_id, data_riferimento, *, log_context="salvataggio"):
        """Anonimizza testo colloquio con fallback safe al testo originale."""
        return self._colloquio_analysis_v2.anonimizza_testo_colloquio(
            testo=testo,
            paziente_id=paziente_id,
            data_riferimento=data_riferimento,
            log_context=log_context,
        )

    def _compose_testo_per_analisi(self, testo_colloquio, note_aggiuntive):
        """Compone il testo da inviare all'analisi includendo eventuali note operatore."""
        return self._colloquio_analysis_v2.compose_testo_per_analisi(
            testo_colloquio,
            note_aggiuntive,
        )

    def _get_paziente_id_da_colloquio(self, colloquio_id):
        """Recupera il paziente_id dato un colloquio, o None se non trovato."""
        return self._colloquio_analysis_v2.get_paziente_id_da_colloquio(colloquio_id)

    def _finalizza_successo_analisi(
        self,
        *,
        messaggio,
        paziente_id=None,
        colloquio_id=None,
        reset_analisi_flag=False,
        clear_form_state=False,
        clear_colloquio_caricato=False,
        vai_dashboard=False,
        torna_storico=False,
        balloons=False,
    ):
        """Gestione uniforme del post-successo analisi."""
        _finalizza_successo_analisi_v2(
            messaggio=messaggio,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            reset_analisi_flag=reset_analisi_flag,
            clear_form_state=clear_form_state,
            clear_colloquio_caricato=clear_colloquio_caricato,
            vai_dashboard=vai_dashboard,
            torna_storico=torna_storico,
            balloons=balloons,
            set_analisi_in_corso=_set_analisi_in_corso,
            clear_nuovo_colloquio_form_state=_clear_nuovo_colloquio_form_state,
            clear_session_keys=_clear_session_keys,
            naviga_dashboard_paziente=_naviga_dashboard_paziente,
            torna_a_storico_colloqui=_torna_a_storico_colloqui,
        )

    def _mostra_errore_analisi(self, risultati, *, warning_text=None, reset_analisi_flag=False):
        """Messaggio errore analisi con dettagli standardizzati."""
        _mostra_errore_analisi_v2(
            risultati,
            warning_text=warning_text,
            reset_analisi_flag=reset_analisi_flag,
            set_analisi_in_corso=_set_analisi_in_corso,
        )

    def _persisti_analisi_post_ai_e_finalizza(
        self,
        *,
        colloquio_id,
        paziente_id,
        risultati,
        finalizza_kwargs,
        extra_clear_keys=(),
    ):
        """
        Persistenza immediata dell'analisi SOAP/codici dopo l'ETL (opzione A).
        La revisione clinica e SOP-003 avvengono dalla dashboard (SOAP / ICD / validazione cartella).
        """
        self._salva_analisi_colloquio(colloquio_id, paziente_id, risultati)
        self._marca_data_analisi_colloquio(colloquio_id)
        chk = f"validazione_ai_{colloquio_id}"
        _clear_session_keys(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE, chk, *tuple(extra_clear_keys))
        _set_analisi_in_corso(False)
        self._finalizza_successo_analisi(**dict(finalizza_kwargs))
    
    def mostra(self, paziente_id=None):
        # 🔒 BLOCCO FASE 1: Verifica documenti necessari (solo per utenti non admin)
        user = st.session_state.get('user')
        if user and user.get('ruolo') != 'admin':
            try:
                user_id = user.get('user_id')
                if user_id:
                    from core.auth import AuthManager
                    auth_manager = AuthManager(self.colloquio_model.db)
                    documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                    
                    if not documenti_ok:
                        # Determina il nome corretto della pagina in base al ruolo
                        user_role_local = user.get('ruolo')
                        nome_pagina = "👤 Il Mio Profilo" if user_role_local in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                        
                        st.error("🔒 **ACCESSO BLOCCATO - Documentazione Fase 1 Incompleta**")
                        st.warning(f"""
                        ⚠️ **Per utilizzare la piattaforma in Fase 1, è necessario completare e far approvare i seguenti documenti:**
                        
                        {chr(10).join([f'❌ {doc}' for doc in documenti_mancanti])}
                        
                        **Cosa fare:**
                        1. Vai alla sezione **"{nome_pagina}"** nella sidebar
                        2. Compila e firma i documenti mancanti
                        3. Salva accettazione con firma su schermo e scarica dal portale la **copia PDF firmata** se ti serve per archivio
                        4. Attendi l'approvazione dell'amministratore
                        
                        Una volta approvati tutti i documenti, potrai utilizzare la piattaforma.
                        """)
                        st.info(f"📍 **Vai a:** {nome_pagina} → Tab **Contratto e GDPR** per completare la documentazione.")
                        return
            except Exception as e:
                import logging
                logging.getLogger(__name__).exception("Errore controllo documenti: %s", e)
                st.error("❌ Errore nel controllo documenti. Riprova tra poco.")
                return
        
        # ✅ SEMPLIFICATO: Solo visualizzazione, no modifica
        # Controlla se siamo in modalità visualizzazione
        if KEY_COLLOQUIO_DA_VISUALIZZARE in st.session_state:
            st.markdown("### 🎙️ Nuovo Colloquio")
            colloquio_id = st.session_state[KEY_COLLOQUIO_DA_VISUALIZZARE]
            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            
            if colloquio:
                self._mostra_dettaglio_colloquio(colloquio)
                return
            else:
                st.error("❌ Colloquio non trovato")
                _clear_session_keys(KEY_COLLOQUIO_DA_VISUALIZZARE)
        
        # Modalità normale: nuovo colloquio o storico
        if not paziente_id:
            paziente_id = _resolve_paziente_id_from_session()

        if st.session_state.get(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE):
            _clear_session_keys(KEY_ANALISI_ESTRAZIONE_DA_VALIDARE)

        if not paziente_id:
            st.markdown("### 🎙️ Nuovo Colloquio")
            st.warning("Nessun paziente selezionato. Scegli un paziente da **I Miei Pazienti** o **Cerca Paziente**.")
            if st.button("🔍 Cerca Paziente", key="cerca_paziente_da_colloquio"):
                _vai_a_pagina(PAGINA_CERCA_PAZIENTE)
            return
        
        # Header principale — pulito e chiaro
        from ui.components import UIComponents
        st.markdown("### 🎙️ Nuovo Colloquio")
        st.caption("Inserisci la seduta clinica: l'AI riconoscerà il contesto e applicherà l'analisi appropriata.")
        st.caption(
            "💡 **Best practice (dettatura):** se registri la seduta, di’ chiaramente **parte anatomica + gravità** "
            "(*lieve / moderato / forte* o *1–3*). Quel testo sul **trovato in seduta** sarà quello usato "
            "per l’analisi di **come la disfunzione si diffonde nella rete anatomica**. Dettagli in **Guida rapida** ↓"
        )
        with st.expander("📖 Guida rapida", expanded=False):
            st.markdown(UIComponents.get_readme_nuovo_colloquio())
        if paziente_id:
            with st.expander("📋 Template e privacy", expanded=False):
                st.caption("🔒 Evita nomi o dati identificativi; il sistema anonimizza i riferimenti residui.")
                st.code(TEMPLATE_COLLOQUIO, language=None)
                if st.button("Usa template", key="template_btn_top"):
                    st.session_state[KEY_TEMPLATE_USED_FOR_COLLOQUIO] = True
                    st.rerun()
        st.markdown("---")
        
        # ✅ Se c'è un colloquio da caricare, mostra direttamente il form (senza tab)
        if KEY_COLLOQUIO_DA_CARICARE_ANALISI in st.session_state:
            # Pulsante per tornare indietro
            col_back, col_info = st.columns([1, 4])
            with col_back:
                _render_torna_storico_button(key=f"torna_storico_carica_{paziente_id}", width='stretch')
            with col_info:
                st.caption("Modifica i dati se necessario, poi **Salva e Analizza con AI**.")
            
            # Mostra direttamente il form senza tab per evitare problemi di navigazione
            self._mostra_form_nuovo_colloquio(paziente_id)
        else:
            # ✅ CORREZIONE: Se c'è un flag per mostrare lo storico, mostra direttamente quello
            mostra_storico = st.session_state.get(KEY_MOSTRA_STORICO_COLLOQUI, False)
            
            if mostra_storico:
                # Mostra direttamente lo storico senza tab
                if st.button("← Torna al Nuovo Colloquio", type="secondary"):
                    _clear_session_keys(KEY_MOSTRA_STORICO_COLLOQUI)
                    st.rerun()
                self._mostra_storico_semplificato(paziente_id)
            else:
                tab1, tab2 = st.tabs(["➕ Nuovo Colloquio", "📋 Storico"])
                
                with tab1:
                    self._mostra_form_nuovo_colloquio(paziente_id)
                
                with tab2:
                    self._mostra_storico_semplificato(paziente_id)
    
    def _mostra_form_nuovo_colloquio(self, paziente_id):
        """Form per nuovo colloquio o caricamento colloquio esistente per analisi"""
        # Flash message post-save (evita che `st.rerun()` nasconda il successo)
        flash = st.session_state.get("_nuovo_colloquio_flash")
        if isinstance(flash, dict) and flash.get("type") and flash.get("text"):
            msg_type = flash.get("type")
            text = flash.get("text")
            if msg_type == "success":
                st.success(text)
            elif msg_type == "warning":
                st.warning(text)
            else:
                st.info(text)
            _clear_session_keys("_nuovo_colloquio_flash")

        # Controllo analisi bloccata — compatto
        if st.session_state.get(KEY_ANALISI_IN_CORSO, False):
            c1, c2 = st.columns([4, 1])
            with c1:
                st.caption("⚠️ Risulta un'analisi in corso. Se non è in corso, resetta.")
            with c2:
                if st.button("🔄 Reset", key="reset_analisi_form", type="secondary"):
                    _set_analisi_in_corso(False)
                    st.rerun()
            st.markdown("---")
        
        colloquio_da_caricare = None
        if KEY_COLLOQUIO_DA_CARICARE_ANALISI in st.session_state:
            colloquio_id = st.session_state[KEY_COLLOQUIO_DA_CARICARE_ANALISI]
            colloquio_da_caricare = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            if colloquio_da_caricare:
                if self._is_colloquio_analizzato(colloquio_da_caricare):
                    st.warning("Questo colloquio è già stato analizzato.")
                    _clear_session_keys(KEY_COLLOQUIO_DA_CARICARE_ANALISI)
                    colloquio_da_caricare = None
                else:
                    st.caption("📋 Colloquio caricato. Modifica se serve e usa **Salva e Analizza con AI**.")
        
        # ✅ Usa una chiave stabile per il form (non cambia ad ogni render)
        # Se c'è un colloquio da caricare, usa il suo ID nella chiave per mantenere i valori
        if colloquio_da_caricare:
            form_key = f"nuovo_colloquio_form_{paziente_id}_carica_{colloquio_da_caricare['id']}"
        else:
            form_key = f"nuovo_colloquio_form_{paziente_id}_nuovo"

        # Cache form_key per eventuale pulizia widget post-save
        st.session_state["_nuovo_colloquio_form_key"] = form_key
        testo_key = f"testo_{form_key}"

        # Upload trascrizione TESTO fuori dal form — stessa impostazione di Smart Colloquio
        from application.smart.trascrizione_upload import (
            FILE_TRASCRIZIONE_HELP_IT,
            FILE_TRASCRIZIONE_LABEL_IT,
            streamlit_text_upload_types,
        )

        uploaded_tr = st.file_uploader(
            FILE_TRASCRIZIONE_LABEL_IT,
            type=streamlit_text_upload_types(),
            key=f"trascrizione_upload_{form_key}",
            help=(
                f"{FILE_TRASCRIZIONE_HELP_IT} "
                "Solo il testo va nel campo sotto (es. Google Recorder .txt)."
            ),
        )
        if uploaded_tr is not None:
            sig = f"{uploaded_tr.name}_{uploaded_tr.size}"
            applied_key = f"_trascrizione_upload_applied_{form_key}"
            if st.session_state.get(applied_key) != sig:
                try:
                    plain = _plain_trascrizione_da_upload(
                        uploaded_tr.name or "",
                        uploaded_tr.getvalue(),
                    )
                    st.session_state[testo_key] = plain
                    st.session_state[applied_key] = sig
                    st.success(f"✅ Testo importato da **{uploaded_tr.name}** ({len(plain)} caratteri).")
                except Exception as exc:
                    st.error(f"Impossibile leggere il file: {exc}")

        # ✅ Prepara i valori di default PRIMA di creare il form
        # Prefill «adesso» sempre Europe/Rome (anche se il server è UTC).
        from core.date_utils import DateUtils
        _now_rome = DateUtils.now_rome()
        if colloquio_da_caricare:
            # Estrai data e ora dal colloquio esistente (wall-clock salvato: non convertire)
            data_colloquio_db = colloquio_da_caricare.get('data_colloquio')
            if data_colloquio_db:
                if isinstance(data_colloquio_db, str):
                    data_colloquio_obj = DateUtils.parse_date(data_colloquio_db)
                    if not data_colloquio_obj:
                        data_colloquio_obj = _now_rome
                elif isinstance(data_colloquio_db, datetime):
                    data_colloquio_obj = data_colloquio_db
                else:
                    data_colloquio_obj = _now_rome
            else:
                data_colloquio_obj = _now_rome
            
            testo_default = colloquio_da_caricare.get('testo_colloquio', '')
            note_default = colloquio_da_caricare.get('note_operatore', '')
            modalita_default = colloquio_da_caricare.get('modalita_classificazione', 'standard')
            
            # ✅ CORREZIONE: Non impostare session_state prima del form per evitare warning
            # I valori verranno gestiti direttamente nei widget con value=
            data_key = f"data_{form_key}"
            ora_key = f"ora_{form_key}"
            note_key = f"note_{form_key}"
        else:
            data_colloquio_obj = _now_rome
            testo_default = ''
            note_default = ''
            modalita_default = 'standard'
        if st.session_state.get(KEY_TEMPLATE_USED_FOR_COLLOQUIO):
            testo_default = TEMPLATE_COLLOQUIO
            _clear_session_keys(KEY_TEMPLATE_USED_FOR_COLLOQUIO)
        
        with st.form(form_key):
            col1, col2 = st.columns(2)
            with col1:
                data_colloquio = st.date_input(
                    "📅 Data",
                    value=data_colloquio_obj.date() if isinstance(data_colloquio_obj, datetime) else _now_rome.date(),
                    key=f"data_{form_key}"
                )
            with col2:
                ora_colloquio = st.time_input(
                    "⏰ Ora",
                    value=data_colloquio_obj.time() if isinstance(data_colloquio_obj, datetime) else dt_time(9, 0),
                    step=900,
                    key=f"ora_{form_key}"
                )
            data_ora_colloquio = datetime.combine(data_colloquio, ora_colloquio)
            
            # Classificazione e rilevazioni: al posto del vecchio template, chiuso per lasciare area colloquio pulita
            with st.expander("⚙️ Classificazione e rilevazioni", expanded=False):
                if colloquio_da_caricare:
                    modalita_salvata = colloquio_da_caricare.get('modalita_classificazione', 'standard')
                    index_iniziale = 1 if modalita_salvata == "sportiva" else 0
                else:
                    index_iniziale = 0
                modalita_classificazione = st.radio(
                    "Modalità",
                    ["🏥 Standard (ICD-11)", "🏃 Sportiva (OSIICS)"],
                    index=index_iniziale,
                    key=f"modalita_{form_key}",
                    help="Standard: ICD-11. Sportiva: OSIICS per infortuni sportivi.",
                    horizontal=True
                )
                modalita_value = "sportiva" if "Sportiva" in modalita_classificazione else "standard"
                
                if colloquio_da_caricare:
                    _def_tipi = "PTF,Disfunzione_Somatica,Trigger_Point"
                    tipo_rilevazione_salvato = colloquio_da_caricare.get('tipo_rilevazione_anatomica') or _def_tipi
                    if isinstance(tipo_rilevazione_salvato, str):
                        tipo_rilevazione_salvato = tipo_rilevazione_salvato.strip() or _def_tipi
                        tipi_salvati = [t.strip() for t in tipo_rilevazione_salvato.split(',') if t.strip()] if ',' in tipo_rilevazione_salvato else [tipo_rilevazione_salvato]
                        if not tipi_salvati:
                            tipi_salvati = _def_tipi.split(',')
                    else:
                        tipi_salvati = (
                            tipo_rilevazione_salvato
                            if isinstance(tipo_rilevazione_salvato, list) and tipo_rilevazione_salvato
                            else _def_tipi.split(',')
                        )
                    ptf_selected, disfunzione_selected, trigger_selected = 'PTF' in tipi_salvati, 'Disfunzione_Somatica' in tipi_salvati, 'Trigger_Point' in tipi_salvati
                else:
                    ptf_selected = disfunzione_selected = trigger_selected = True
                
                st.caption("Tipi di rilevazione da salvare (almeno uno). **Predefinito: PTF, Disfunzione somatica e Trigger point tutti attivi.**")
                col_t1, col_t2, col_t3 = st.columns(3)
                with col_t1:
                    ptf_checkbox = st.checkbox("📊 PTF", value=ptf_selected, key=f"tipo_ptf_{form_key}", help="Tensioni progressive")
                with col_t2:
                    disfunzione_checkbox = st.checkbox("🔬 Disfunzione Somatica", value=disfunzione_selected, key=f"tipo_disfunzione_{form_key}", help="Alterazioni tissutali")
                with col_t3:
                    trigger_checkbox = st.checkbox("📍 Trigger Point", value=trigger_selected, key=f"tipo_trigger_{form_key}", help="Punti trigger")
                
                tipi_selezionati = []
                if ptf_checkbox:
                    tipi_selezionati.append("PTF")
                if disfunzione_checkbox:
                    tipi_selezionati.append("Disfunzione_Somatica")
                if trigger_checkbox:
                    tipi_selezionati.append("Trigger_Point")
                tipo_rilevazione_value = ",".join(tipi_selezionati) if tipi_selezionati else "PTF,Disfunzione_Somatica,Trigger_Point"
                if not tipi_selezionati:
                    st.caption("⚠️ Seleziona almeno un tipo (default: tutte e tre attive).")
            
            st.markdown("---")
            
            # 🆕 Tipo colloquio sempre "Colloquio Clinico Completo" (unificato)
            tipo_colloquio = "Colloquio Clinico Completo"
            
            # testo_key definito sopra (upload + text_area condividono la stessa chiave)
            testo_colloquio = st.text_area(
                "📝 Trascrizione della seduta *",
                value=testo_default,
                placeholder="ANAMNESI: [sintomi, storia...]\n\nVALUTAZIONE PALPATORIA: [TART, disfunzioni...]\n\nNOTE: [opzionale]",
                height=380,
                key=testo_key,
                help="Usa sezioni ANAMNESI e VALUTAZIONE PALPATORIA; il sistema le riconosce automaticamente."
            )
            st.caption(
                "Privacy: al salvataggio il testo viene de-identificato. "
                "Dopo un'analisi AI completata con successo, in archivio resta l'estratto clinico denso "
                "al posto della trascrizione anonima lunga; se l'estrazione non è disponibile, resta la versione anonimizzata integra."
            )
            note_key = f"note_{form_key}"
            note_aggiuntive = st.text_area(
                "📋 Note aggiuntive (opzionale)",
                value=note_default,
                placeholder="Es. compliance, lavoro/sport, richiami… (incluse nell'analisi AI)",
                height=80,
                key=note_key,
                help="Osservazioni dell'operatore o contesto non clinico. I sintomi vanno nel colloquio sopra."
            )
            
            # Dopo l'estrazione: persistenza analisi; validazione SOP-003 sulla dashboard (SOAP / ICD / cartella)
            testo_word_count = len((testo_colloquio or "").strip().split())
            testo_valido_minimo = testo_word_count >= 5
            if testo_colloquio and not testo_valido_minimo:
                st.caption(f"Parole rilevate nel colloquio: {testo_word_count}/5")
                st.warning("Per salvare, inserisci almeno 5 parole nel testo del colloquio.")

            with st.expander("🤖 Modello AI (Gemini / Gemma)", expanded=False):
                _render_gemini_model_selectbox_v2()

            col_salva1, col_salva2 = st.columns(2)
            
            with col_salva1:
                salva_senza_analisi = st.form_submit_button(
                    "💾 Salva Senza Analisi", 
                    type="secondary", 
                    width='stretch'
                )
            
            with col_salva2:
                salva_con_analisi = st.form_submit_button(
                    "🤖 Salva e Analizza con AI", 
                    type="primary", 
                    width='stretch'
                )
            
            # ✅ CORREZIONE: Non verificare colloqui recenti qui - la logica è gestita in _salva_e_analizza
            # Questo evita conflitti e duplicati
            if (salva_senza_analisi or salva_con_analisi) and not testo_valido_minimo:
                st.error("❌ Il testo del colloquio deve contenere almeno 5 parole.")
                st.info(f"Parole rilevate: {testo_word_count}/5")
                return
            
            if salva_senza_analisi and testo_colloquio.strip():
                # Se c'è un colloquio da caricare, aggiorna quello esistente
                if colloquio_da_caricare:
                    colloquio_id = colloquio_da_caricare['id']
                    self._aggiorna_colloquio_senza_analisi(colloquio_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
                    _clear_session_keys(KEY_COLLOQUIO_DA_CARICARE_ANALISI)
                else:
                    self._salva_senza_analisi(paziente_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
            
            if salva_con_analisi and testo_colloquio.strip():
                # Salva testo e avvia ETL; persistenza analisi a fine ETL; SOP-003 e revisione in dashboard
                if colloquio_da_caricare:
                    colloquio_id = colloquio_da_caricare['id']
                    self._aggiorna_e_analizza_colloquio(colloquio_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value)
                    _clear_session_keys(KEY_COLLOQUIO_DA_CARICARE_ANALISI)
                else:
                    tipi_selezionati = []
                    if st.session_state.get(f"tipo_ptf_{form_key}", False):
                        tipi_selezionati.append("PTF")
                    if st.session_state.get(f"tipo_disfunzione_{form_key}", False):
                        tipi_selezionati.append("Disfunzione_Somatica")
                    if st.session_state.get(f"tipo_trigger_{form_key}", False):
                        tipi_selezionati.append("Trigger_Point")
                    if not tipi_selezionati:
                        tipi_selezionati = ["PTF", "Disfunzione_Somatica", "Trigger_Point"]
                    tipo_rilevazione_value = ",".join(tipi_selezionati)
                    self._salva_e_analizza(paziente_id, testo_colloquio, data_ora_colloquio, note_aggiuntive, tipo_colloquio, modalita_value, tipo_rilevazione_value)
            
            if (salva_senza_analisi or salva_con_analisi) and not testo_colloquio.strip():
                st.error("❌ Il testo del colloquio è obbligatorio")
    
    def _mostra_storico_semplificato(self, paziente_id):
        """Storico semplificato solo per navigazione"""
        st.subheader("📋 Storico Colloqui")
        
        # ✅ Forza sincronizzazione: resetta data_analisi per colloqui senza analisi (solo se necessario)
        # Esegui solo se non è stato fatto di recente (cache di 60 secondi)
        sync_key = f'sync_colloqui_{paziente_id}'
        if sync_key not in st.session_state or time.time() - st.session_state.get(f'{sync_key}_time', 0) > 60:
            try:
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    # Trova colloqui con data_analisi ma senza analisi effettive
                    cursor.execute('''
                        UPDATE colloqui 
                        SET data_analisi = NULL 
                        WHERE paziente_id = ? 
                        AND data_analisi IS NOT NULL 
                        AND id NOT IN (
                            SELECT DISTINCT colloquio_id 
                            FROM analisi 
                            WHERE colloquio_id IS NOT NULL
                        )
                    ''', (paziente_id,))
                    rows_sync = cursor.rowcount
                    if rows_sync > 0:
                        conn.commit()
                        print(f"🔄 Sincronizzato data_analisi per {rows_sync} colloqui (rimossi riferimenti a analisi inesistenti)")
                st.session_state[sync_key] = True
                st.session_state[f'{sync_key}_time'] = time.time()
            except Exception as e:
                print(f"⚠️ Errore sincronizzazione data_analisi: {e}")
        
        # Cache per i colloqui (30 secondi) per evitare query ripetute
        cache_key = f'colloqui_{paziente_id}'
        if cache_key not in st.session_state or time.time() - st.session_state.get(f'{cache_key}_time', 0) > 30:
            with st.spinner("Caricamento colloqui..."):
                colloqui = self.colloquio_model.get_colloqui_paziente(paziente_id)
                st.session_state[cache_key] = colloqui
                st.session_state[f'{cache_key}_time'] = time.time()
        else:
            colloqui = st.session_state[cache_key]
        
        if not colloqui:
            st.info("📭 Nessun colloquio registrato")
            return
        
        st.success(f"✅ Trovati {len(colloqui)} colloqui")
        
        # Filtro semplice
        filtro = st.radio(
            "Mostra:", 
            ["Tutti", "Solo non analizzati", "Solo analizzati"],
            horizontal=True,
            key=f"filtro_storico_{paziente_id}"
        )
        
        for i, colloquio in enumerate(colloqui):
            colloquio_id = colloquio.get('id', 'N/A')
            is_analizzato = self._is_colloquio_analizzato(colloquio)
            
            # Applica filtro
            if filtro == "Solo non analizzati" and is_analizzato:
                continue
            if filtro == "Solo analizzati" and not is_analizzato:
                continue
            
            with st.container():
                col1, col2 = st.columns([3, 1])
                
                with col1:
                    stato_icona = "✅" if is_analizzato else "⏳"
                    data_display = self._get_data_display(colloquio)
                    st.write(f"**{stato_icona} {data_display}** - {colloquio.get('tipo_colloquio', 'Generico')}")
                    try:
                        from core.percorso_clinico_profilo import (
                            snapshot_da_payload_colloquio,
                            deserializza_profilo_colloquio,
                            snapshot_profilo_da_analisi_row,
                        )

                        _snap_p = snapshot_da_payload_colloquio(
                            deserializza_profilo_colloquio(
                                colloquio.get("profilo_percorso_json")
                            )
                        )
                        if not _snap_p and is_analizzato and self.analisi_model:
                            _an_map = st.session_state.get(
                                f"_profilo_analisi_by_cid_{paziente_id}"
                            )
                            if not isinstance(_an_map, dict):
                                _an_map = {}
                                for _a in self.analisi_model.get_analisi_paziente(paziente_id) or []:
                                    if isinstance(_a, dict) and _a.get("colloquio_id") is not None:
                                        _an_map.setdefault(_a.get("colloquio_id"), _a)
                                st.session_state[f"_profilo_analisi_by_cid_{paziente_id}"] = _an_map
                            _snap_p = snapshot_profilo_da_analisi_row(
                                _an_map.get(colloquio_id),
                                profilo_colloquio_json=colloquio.get("profilo_percorso_json"),
                            )
                        if _snap_p and _snap_p.get("etichetta_corta"):
                            st.caption(f"Profilo: **{_snap_p['etichetta_corta']}**")
                        else:
                            st.caption("Profilo: — (da definire)")
                    except Exception:
                        pass
                    
                    # Anteprima testo
                    testo = colloquio.get('testo_colloquio', '')
                    if testo:
                        anteprima = testo[:100] + "..." if len(testo) > 100 else testo
                        st.caption(f"*{anteprima}*")
                
                with col2:
                    stato_text = "✅ Analizzato" if is_analizzato else "⏳ Da analizzare"
                    st.write(f"**Stato:** {stato_text}")
                    
                    # Pulsanti: Visualizza sempre disponibile, Carica per analisi solo se non analizzato
                    if not is_analizzato:
                        # Due colonne: Visualizza e Carica per Analisi
                        col_btn1, col_btn2 = st.columns([1, 1])
                        
                        with col_btn1:
                            if st.button(
                                "👁️ Visualizza", 
                                key=f"visualizza_{paziente_id}_{colloquio_id}_{i}",
                                width='stretch',
                                help="Visualizza i dettagli completi del colloquio"
                            ):
                                st.session_state[KEY_COLLOQUIO_DA_VISUALIZZARE] = colloquio_id
                                st.rerun()
                        
                        with col_btn2:
                            if st.button(
                                "📝 Carica per Analisi", 
                                key=f"carica_analisi_{paziente_id}_{colloquio_id}_{i}",
                                width='stretch',
                                type="primary",
                                help="Carica questo colloquio nella sezione Nuovo Colloquio per analizzarlo"
                            ):
                                try:
                                    # Imposta il colloquio da caricare
                                    st.session_state[KEY_COLLOQUIO_DA_CARICARE_ANALISI] = colloquio_id
                                    # Naviga alla pagina "Nuovo Colloquio"
                                    _vai_a_pagina(PAGINA_NUOVO_COLLOQUIO)
                                except Exception as e:
                                    st.error(f"❌ Errore durante il caricamento: {str(e)}")
                                    import traceback
                                    st.exception(e)
                    else:
                        col_btn1, col_btn2 = st.columns([1, 1])
                        with col_btn1:
                            if st.button(
                                "👁️ Visualizza",
                                key=f"visualizza_{paziente_id}_{colloquio_id}_{i}",
                                width='stretch',
                                help="Visualizza i dettagli completi del colloquio",
                            ):
                                st.session_state[KEY_COLLOQUIO_DA_VISUALIZZARE] = colloquio_id
                                st.rerun()
                        with col_btn2:
                            if st.button(
                                "🔬 SOAP",
                                key=f"soap_stor_{paziente_id}_{colloquio_id}_{i}",
                                width='stretch',
                                type="primary",
                                help="Apri l'analisi SOAP di questa seduta in dashboard",
                            ):
                                _naviga_dashboard_paziente(
                                    paziente_id,
                                    colloquio_soap_id=colloquio_id,
                                )
                
                if st.session_state.get("colloquio_da_eliminare") == colloquio_id:
                    st.warning("⚠️ Eliminare definitivamente questo colloquio e le analisi collegate?")
                    es1, es2 = st.columns(2)
                    with es1:
                        if st.button(
                            "✅ Conferma",
                            key=f"conf_del_stor_{paziente_id}_{colloquio_id}_{i}",
                            width="stretch",
                            type="primary",
                        ):
                            self._elimina_colloquio(colloquio_id, paziente_id)
                    with es2:
                        if st.button(
                            "❌ Annulla",
                            key=f"ann_del_stor_{paziente_id}_{colloquio_id}_{i}",
                            width="stretch",
                        ):
                            _clear_session_keys("colloquio_da_eliminare")
                            st.rerun()
                else:
                    if st.button(
                        "🗑️ Elimina colloquio",
                        key=f"del_stor_{paziente_id}_{colloquio_id}_{i}",
                        width="stretch",
                        help="Rimuove il colloquio e tutte le analisi SOAP associate",
                    ):
                        st.session_state.colloquio_da_eliminare = colloquio_id
                        st.rerun()
                
                st.markdown("---")
    
    def _mostra_box_colloquio_compatto(self, colloquio, paziente_id, index):
        """Mostra un box compatto per ogni colloquio nello storico - VERSIONE ULTIMA CORRETTA"""
        
        # Usa i dati gia forniti dalla lista colloqui (evita query DB N+1 per ogni riga).
        colloquio_completo = colloquio
        if not colloquio_completo:
            st.error(f"❌ Colloquio {colloquio['id']} non trovato")
            return
        
        # Formattazione data
        data_formattata = "Data N/D"
        ora_formattata = ""
        
        try:
            data_colloquio = colloquio_completo.get('data_colloquio')
            if data_colloquio and isinstance(data_colloquio, str) and data_colloquio.strip():
                try:
                    data_obj = datetime.strptime(data_colloquio, '%Y-%m-%d %H:%M:%S')
                    data_formattata = data_obj.strftime('%d/%m/%Y')
                    ora_formattata = data_obj.strftime('%H:%M')
                except ValueError:
                    try:
                        data_obj = datetime.strptime(data_colloquio, '%Y-%m-%d')
                        data_formattata = data_obj.strftime('%d/%m/%Y')
                    except ValueError:
                        data_formattata = data_colloquio[:10]
        except Exception:
            pass
        
        # Stato analisi; data mostrata = sempre data colloquio (data incontro) per cronologia corretta
        is_analizzato = False
        data_analisi_info = ""
        data_colloquio_display = (colloquio_completo.get('data_colloquio') or '')[:10] if colloquio_completo.get('data_colloquio') else ''
        
        data_analisi = colloquio_completo.get('data_analisi')
        if data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None':
            is_analizzato = True
            data_analisi_info = data_colloquio_display or data_analisi[:10]
        
        # Testo colloquio
        testo_originale = colloquio_completo.get('testo_colloquio', '')
        anteprima_testo = "📝 [Testo colloquio]"
        
        if testo_originale and isinstance(testo_originale, str) and len(testo_originale.strip()) > 30:
            testo_pulito = testo_originale.strip()
            if len(testo_pulito) > 100:
                anteprima_testo = testo_pulito[:97] + "..."
            else:
                anteprima_testo = testo_pulito
        
        # Visualizzazione
        with st.container():
            st.markdown("---")
            
            # Header
            col1, col2, col3 = st.columns([3, 2, 1])
            
            with col1:
                st.markdown(f"**📅 {data_formattata}**")
                if ora_formattata:
                    st.caption(f"⏰ {ora_formattata}")
            
            with col2:
                if is_analizzato:
                    st.success(f"✅ Analizzato")
                    if data_analisi_info:
                        st.caption(f"{data_analisi_info}")
                else:
                    st.warning("⏳ Da analizzare")
            
            with col3:
                st.markdown(f"`{colloquio_completo['id']}`")
            
            # Anteprima
            st.markdown("**Anteprima:**")
            st.info(anteprima_testo)
            
            # 🆕 CORREZIONE CRITICA: text_area con chiave UNICA
            with st.expander("🔍 Mostra testo completo", expanded=False):
                # Chiave UNICA per ogni text_area
                text_area_key = f"testo_completo_{colloquio_completo['id']}_{index}"
                st.text_area("Testo completo", 
                            value=testo_originale if testo_originale else "Nessun testo", 
                            height=150, 
                            disabled=True,
                            key=text_area_key)  # 🆕 CHIAVE UNICA AGGIUNTA
            
            # Pulsanti azione con chiavi UNICHE
            col_btn1, col_btn2, col_btn3, col_btn4 = st.columns(4)
            
            with col_btn1:
                btn_key = f"analizza_{colloquio_completo['id']}_{index}"
                if not is_analizzato:
                    if st.button("🤖 Analizza", 
                            key=btn_key,
                            help="Analizza con AI", 
                            width='stretch',
                            type="primary"):
                        self._analizza_colloquio_esistente(colloquio_completo['id'], colloquio_completo)
                else:
                    if st.button("🔄 Rianalizza", 
                            key=f"rian_{btn_key}",
                            help="Rianalizza con AI", 
                            width='stretch',
                            type="secondary"):
                        self._rianalizza_colloquio(colloquio_completo['id'], paziente_id)
            
            with col_btn2:
                if st.button("📋 Dettagli", 
                        key=f"dettagli_{colloquio_completo['id']}_{index}",
                        help="Vedi dettagli completi", 
                        width='stretch'):
                    self._mostra_dettagli_colloquio_completi(colloquio_completo, paziente_id)
            
            with col_btn3:
                if st.button("✏️ Modifica", 
                        key=f"modifica_{colloquio_completo['id']}_{index}",
                        help="Modifica colloquio", 
                        width='stretch'):
                    st.session_state.colloquio_da_modificare = colloquio_completo['id']
                    st.rerun()
            
            with col_btn4:
                if st.button("🗑️ Elimina", 
                        key=f"elimina_{colloquio_completo['id']}_{index}",
                        help="Elimina colloquio", 
                        width='stretch',
                        type="secondary"):
                    st.session_state.colloquio_da_eliminare = colloquio_completo['id']
                    st.rerun()
            
            # Gestione eliminazione
            if st.session_state.get('colloquio_da_eliminare') == colloquio_completo['id']:
                st.warning(f"⚠️ Eliminare il colloquio del {data_formattata}?")
                col_conf1, col_conf2 = st.columns(2)
                with col_conf1:
                    if st.button("✅ Conferma", 
                            key=f"conferma_{colloquio_completo['id']}_{index}",
                            width='stretch',
                            type="primary"):
                        self._elimina_colloquio(colloquio_completo['id'], paziente_id)
                with col_conf2:
                    if st.button("❌ Annulla", 
                            key=f"annulla_{colloquio_completo['id']}_{index}",
                            width='stretch'):
                        _clear_session_keys('colloquio_da_eliminare')
                        st.rerun()
    
    def _mostra_dettagli_colloquio_completi(self, colloquio, paziente_id):
        """Mostra i dettagli completi del colloquio"""
        st.markdown("---")
        st.subheader("📋 Dettagli Completi Colloquio")
        
        # Pulsante torna
        _render_torna_storico_button(width='stretch', type="secondary", key=f"torna_{colloquio['id']}")
        
        # Info
        col_info1, col_info2 = st.columns(2)
        
        with col_info1:
            st.write(f"**ID:** `{colloquio.get('id', 'N/D')}`")
            st.write(f"**Data:** {colloquio.get('data_colloquio', 'N/D')}")
            if colloquio.get('durata_minuti'):
                st.write(f"**Durata:** {colloquio['durata_minuti']} minuti")
        
        with col_info2:
            data_analisi = colloquio.get('data_analisi')
            if data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None':
                # Data mostrata = data colloquio (data incontro) per cronologia corretta
                data_mostrata = (colloquio.get('data_colloquio') or '')[:10] if colloquio.get('data_colloquio') else data_analisi[:10]
                st.success(f"**✅ Analisi completata:** {data_mostrata}")
            else:
                st.warning("**⏳ Stato:** In attesa di analisi")
            
            if colloquio.get('note_operatore'):
                st.write(f"**Note:** {colloquio['note_operatore']}")
        
        # Testo completo con chiave UNICA
        st.write("**Testo completo del colloquio:**")
        testo_key = f"dettagli_testo_{colloquio['id']}"
        st.text_area("Testo colloquio",
                    value=colloquio.get('testo_colloquio', 'Nessun testo disponibile'), 
                    height=250, 
                    disabled=True,
                    label_visibility="collapsed",
                    key=testo_key)  # 🆕 CHIAVE UNICA
        
        # Pulsanti
        st.markdown("### Azioni")
        col_azione1, col_azione2, col_azione3 = st.columns(3)
        
        with col_azione1:
            data_analisi = colloquio.get('data_analisi')
            is_analizzato = data_analisi and isinstance(data_analisi, str) and data_analisi.strip() and data_analisi != 'None'
            
            if not is_analizzato:
                if st.button("🚀 Analizza Ora", 
                        key=f"analizza_dett_{colloquio['id']}",
                        width='stretch', 
                        type="primary"):
                    self._analizza_colloquio_esistente(colloquio['id'], colloquio)
            else:
                if st.button("🔄 Rianalizza", 
                        key=f"rianalizza_dett_{colloquio['id']}",
                        width='stretch', 
                        type="secondary"):
                    self._rianalizza_colloquio(colloquio['id'], paziente_id)
        
        with col_azione2:
            if st.button("✏️ Modifica", 
                    key=f"modifica_dett_{colloquio['id']}",
                    width='stretch', 
                    type="secondary"):
                st.session_state.colloquio_da_modificare = colloquio['id']
                st.rerun()
        
        with col_azione3:
            if st.button("← Torna", 
                    key=f"torna_fine_{colloquio['id']}",
                    width='stretch'):
                st.rerun()
    
    def _mostra_form_modifica_colloquio(self, colloquio):
        """Mostra il form per modificare un colloquio esistente"""
        st.subheader("✏️ Modifica Colloquio")
        
        if st.button("← Torna allo Storico", type="secondary", width='stretch', key="torna_storico_modifica"):
            _clear_session_keys('colloquio_da_modificare')
            _torna_a_storico_colloqui()
        
        with st.form(f"modifica_colloquio_{colloquio['id']}"):
            # Data colloquio
            data_esistente = datetime.now()
            try:
                data_colloquio = colloquio.get('data_colloquio')
                if data_colloquio and isinstance(data_colloquio, str) and data_colloquio.strip():
                    try:
                        data_esistente = datetime.strptime(data_colloquio, '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        try:
                            data_esistente = datetime.strptime(data_colloquio, '%Y-%m-%d')
                        except ValueError:
                            pass
            except Exception:
                pass
            
            nuova_data = st.date_input("📅 Data colloquio", value=data_esistente)
            nuova_ora = st.time_input("⏰ Ora colloquio", value=data_esistente.time())
            nuova_data_ora = datetime.combine(nuova_data, nuova_ora)
            
            # Testo
            testo_default = colloquio.get('testo_colloquio', '')
            nuovo_testo = st.text_area(
                "📝 Testo colloquio *",
                value=testo_default,
                height=300,
                key=f"modifica_testo_{colloquio['id']}"
            )
            
            # Note
            note_default = colloquio.get('note_operatore', '')
            nuove_note = st.text_area(
                "📋 Note aggiuntive",
                value=note_default,
                placeholder="""Esempi: osservazioni operatore, contesto non clinico, note organizzative, feedback trattamenti precedenti...

💡 Le note verranno incluse nell'analisi AI se ri-analizzi il colloquio.""",
                height=120,
                key=f"modifica_note_{colloquio['id']}",
                help="💡 Note dell'operatore: osservazioni, contesto, note organizzative. NON sintomi o rilevazioni TART (vanno nel colloquio principale)."
            )
            
            col_salva, col_annulla, col_dashboard = st.columns(3)
            with col_salva:
                if st.form_submit_button("💾 Salva Modifiche", type="primary", width='stretch'):
                    if nuovo_testo.strip():
                        self._salva_modifiche_colloquio(colloquio['id'], nuovo_testo, nuove_note, nuova_data_ora)
                    else:
                        st.error("❌ Il testo del colloquio è obbligatorio")
            
            with col_annulla:
                if st.form_submit_button("❌ Annulla Modifiche", type="secondary", width='stretch'):
                    _clear_session_keys('colloquio_da_modificare')
                    st.rerun()
            
            with col_dashboard:
                if st.form_submit_button("🏠 Torna alla Dashboard", type="secondary", width='stretch'):
                    _clear_session_keys('colloquio_da_modificare')
                    _vai_a_pagina(PAGINA_DASHBOARD_PAZIENTE)
    
    def _salva_modifiche_colloquio(self, colloquio_id, nuovo_testo, nuove_note, nuova_data):
        """Salva le modifiche a un colloquio esistente"""
        try:
            # Recupera il colloquio per ottenere paziente_id
            colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id)
            if not colloquio:
                st.error("❌ Colloquio non trovato")
                return
            
            testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                nuovo_testo,
                colloquio['paziente_id'],
                nuova_data,
                log_context="modifica",
            )
            
            with self.colloquio_model.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    UPDATE colloqui 
                    SET testo_colloquio = ?, note_operatore = ?, data_colloquio = ?
                    WHERE id = ?
                ''', (testo_da_salvare, nuove_note.strip() if nuove_note else None, 
                     nuova_data.strftime('%Y-%m-%d %H:%M:%S'), colloquio_id))
                conn.commit()
            
            st.success("✅ Colloquio modificato con successo!")
            _clear_session_keys('colloquio_da_modificare')
            st.rerun()
            
        except Exception as e:
            st.error(f"❌ Errore durante la modifica: {str(e)}")
    
    def _elimina_colloquio(self, colloquio_id, paziente_id):
        """Elimina un colloquio, analisi collegate e record correlati."""
        try:
            ok, err = self.colloquio_model.elimina_colloquio_e_contenuti(colloquio_id, paziente_id=paziente_id)
            if not ok:
                st.error(f"❌ {err or 'Eliminazione non riuscita'}")
                return
            if self.analisi_model:
                self.analisi_model.invalidate_cache_paziente(paziente_id)
            ck = f"colloqui_{paziente_id}"
            if ck in st.session_state:
                del st.session_state[ck]
            if f"{ck}_time" in st.session_state:
                del st.session_state[f"{ck}_time"]
            _clear_session_keys(
                "colloquio_da_eliminare",
                KEY_COLLOQUIO_DA_VISUALIZZARE,
                KEY_COLLOQUIO_DA_CARICARE_ANALISI,
            )
            st.session_state[KEY_MOSTRA_STORICO_COLLOQUI] = True
            st.success("✅ Colloquio e analisi collegate eliminati.")
            st.rerun()
        except Exception as e:
            st.error(f"❌ Errore durante l'eliminazione: {str(e)}")
    
    def _salva_senza_analisi(self, paziente_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard"):
        """Salva il colloquio senza analisi immediata"""
        with st.spinner("Salvataggio colloquio in corso..."):
            try:
                from core.validators import InputValidator
                errori_validazione = InputValidator.validate_colloquio_data(
                    paziente_id,
                    testo_colloquio,
                    data_colloquio,
                )
                if errori_validazione:
                    st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                    st.info("Dettagli: " + "; ".join(errori_validazione))
                    return

                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                colloquio_id, _ = self.colloquio_model.salva_colloquio_semplificato(
                    paziente_id, 
                    testo_colloquio,
                    data_colloquio_str,
                    tipo_colloquio=tipo_colloquio,
                    modalita_classificazione=modalita_classificazione
                )
                
                if colloquio_id:
                    self._aggiorna_note_operatore(colloquio_id, note_aggiuntive)
                    
                    st.session_state["_nuovo_colloquio_flash"] = {
                        "type": "success",
                        "text": "✅ Colloquio salvato con successo!",
                    }
                    # Pulisci alcuni widget del form (se disponibili) per rendere evidente il salvataggio.
                    form_key = st.session_state.get("_nuovo_colloquio_form_key")
                    if isinstance(form_key, str) and form_key:
                        _clear_session_keys(
                            f"data_{form_key}",
                            f"ora_{form_key}",
                            f"testo_{form_key}",
                            f"note_{form_key}",
                            f"modalita_{form_key}",
                            f"tipo_ptf_{form_key}",
                            f"tipo_disfunzione_{form_key}",
                            f"tipo_trigger_{form_key}",
                            f"trascrizione_upload_{form_key}",
                            f"_trascrizione_upload_applied_{form_key}",
                        )
                    st.rerun()
                else:
                    # Fallback esplicativo: il model può rifiutare il salvataggio restituendo None.
                    dettagli = InputValidator.validate_colloquio_data(paziente_id, testo_colloquio, data_colloquio)
                    if dettagli:
                        st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                        st.info("Dettagli: " + "; ".join(dettagli))
                    else:
                        st.error("❌ Errore nel salvataggio del colloquio")
                        st.info("Verifica che il testo contenga almeno 5 parole e riprova.")
                
            except Exception as e:
                st.error(f"❌ Errore nel salvataggio: {str(e)}")
    
    def _salva_e_analizza(self, paziente_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point"):
        """
        Salva/aggiorna colloquio e analizza
        ✅ CORREZIONE: Evita salvataggi duplicati e assicura che l'analisi venga eseguita subito
        
        Args:
            tipo_colloquio: "Colloquio Clinico Completo" (unificato - gestisce anamnesi + valutazione palpatoria)
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
            tipo_rilevazione_anatomica: "PTF", "Disfunzione_Somatica", o "Trigger_Point"
        """
        
        # 🔒 BLOCCO ACCESSO AI: Verifica stato legale (eccezione per admin)
        user_id = st.session_state.user.get('user_id')
        user_role = st.session_state.user.get('ruolo')
        
        # Gli admin bypassano il controllo documentazione legale
        if user_role == 'admin':
            # Admin può sempre usare l'AI senza restrizioni
            pass
        elif user_id:
            from core.auth import AuthManager
            auth_manager = AuthManager(self.colloquio_model.db)
            auth_manager.allinea_stato_legale_se_segretaria(user_id)
            
            # 🔒 Verifica Fase 2 abilitata globalmente
            fase_2_globale = auth_manager.get_fase_2_globale()
            user_fase = auth_manager.get_user_fase_progetto(user_id)
            
            # Se utente è in Fase 2 ma Fase 2 non è abilitata globalmente
            if user_fase == 'Fase 2' and not fase_2_globale:
                st.error("❌ **Fase 2 non ancora abilitata**")
                st.warning("""
                ⚠️ **Fase 2 (Studio di Validazione Clinica) non è ancora stata abilitata dall'amministratore**
                
                Attualmente puoi utilizzare solo la **Fase 1 (Ambiente Sandbox)** con dati sintetici.
                
                L'amministratore abiliterà la Fase 2 dopo il completamento della documentazione prevista e il completamento della documentazione necessaria.
                """)
                return
            
            # ✅ FASE 1 vs FASE 2: Logica diversa per documentazione
            # Fase 1: NDA + Contratto + dichiarazione collaborazione (dati sintetici, no GDPR)
            # Fase 2: NDA + Contratto + Nomina + Integrazione registro (dati reali, serve GDPR)
            
            if user_fase == 'Fase 1':
                # ✅ FASE 1: NDA + Contratto + dichiarazione collaborazione (firma)
                documenti_ok, documenti_mancanti = auth_manager.verifica_documenti_fase1(user_id)
                
                if not documenti_ok:
                    st.error("❌ **Accesso all'AI bloccato**")
                    st.warning(f"""
                    ⚠️ **Documentazione Fase 1 incompleta**
                    
                    Per utilizzare le funzionalità di analisi AI in **Fase 1 (Sandbox)** con dati sintetici, è necessario completare e far approvare:
                    1. **Contratto Co-Sviluppo** (sezione "Contratto e GDPR")
                    2. **NDA** (Accordo di Riservatezza)
                    3. **Dichiarazione di collaborazione al progetto** (checkbox + firma nome e cognome, stessa sezione)
                    
                    **Documenti mancanti:**
                    - {chr(10).join([f"• {doc}" for doc in documenti_mancanti])}
                    
                    Una volta caricati e approvati dall'amministratore, l'accesso all'AI sarà automaticamente abilitato.
                    
                    **Nota:** In Fase 1 non è richiesta la Nomina a Responsabile del Trattamento (serve solo per Fase 2 con dati reali).
                    """)
                    # Determina il nome corretto della pagina in base al ruolo
                    nome_pagina = "👤 Il Mio Profilo" if user_role in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    st.info(f"📍 Vai alla sezione **{nome_pagina}** → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
                else:
                    # ✅ FASE 1: Documenti approvati - aggiorna automaticamente user_status_legale se non è già Approved
                    user_status_legale = auth_manager.get_user_status_legale(user_id)
                    if user_status_legale != 'Approved':
                        # Aggiorna automaticamente lo stato legale per Fase 1
                        auth_manager._aggiorna_user_status_legale_fase1(user_id)
                        # Rileggi lo stato dopo l'aggiornamento
                        user_status_legale = auth_manager.get_user_status_legale(user_id)
                    
                    # ✅ FASE 1: Ricarica API key nel session_state se è configurata nel database
                    # Questo assicura che l'API key sia disponibile immediatamente dopo l'approvazione documenti
                    if st.session_state.get('user'):
                        api_key_salvata = auth_manager.get_api_key_utente(user_id)
                        if api_key_salvata:
                            st.session_state.api_key = api_key_salvata
                            st.session_state.user['api_key_saved'] = api_key_salvata
                            # ✅ Invalida cache API key nella sidebar per forzare refresh
                            _clear_session_keys('api_key_configured_cache')
            
            elif user_fase == 'Fase 2':
                # ✅ FASE 2: Contratto + NDA + Nomina + Integrazione al registro (tutti Approvati)
                user_status_legale = auth_manager.get_user_status_legale(user_id)
                
                if user_status_legale != 'Approved':
                    st.error("❌ **Accesso all'AI bloccato**")
                    st.warning("""
                    ⚠️ **Documentazione Fase 2 incompleta**
                    
                    Per utilizzare le funzionalità di analisi AI in **Fase 2 (Studio di Validazione Clinica)** con dati reali, è necessario completare e far approvare:
                    1. **Contratto Co-Sviluppo** (firma su schermo e approvazione nella sezione "Contratto e GDPR")
                    2. **NDA** (Accordo di Riservatezza)
                    3. **Nomina a Responsabile del Trattamento** (sezione "GDPR e Privacy")
                    4. **Integrazione al Registro dei Trattamenti** (Art. 30 — stessa sezione)
                    
                    Con documenti firmati in piattaforma e approvati dall'amministratore, l'accesso all'AI si abilita automaticamente (nessun obbligo di invio PEC per lo sblocco).
                    """)
                    nome_pagina = "👤 Il Mio Profilo" if user_role in ['operatore', 'supervisore'] else "👥 Gestione Utenti"
                    st.info(f"📍 Vai alla sezione **{nome_pagina}** → Tab **Contratto e GDPR** per completare la documentazione.")
                    return
            
            if not _check_precondizioni_salva_e_analizza_v2(
                user_role=user_role,
                user_fase=user_fase,
                paziente_id=paziente_id,
                db=self.colloquio_model.db,
            ):
                return
        """
        Salva/aggiorna colloquio e analizza
        ✅ CORREZIONE: Evita salvataggi duplicati e assicura che l'analisi venga eseguita subito
        """
        from core.validators import InputValidator
        errori_validazione = InputValidator.validate_colloquio_data(
            paziente_id,
            testo_colloquio,
            data_colloquio,
        )
        if errori_validazione:
            st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
            st.info("Dettagli: " + "; ".join(errori_validazione))
            return

        # ✅ Imposta flag per evitare esecuzioni duplicate
        _set_analisi_in_corso(True)
        
        try:
            with st.spinner("Salvataggio e analisi in corso..."):
                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                # ✅ Verifica se esiste già un colloquio recente con lo stesso testo per evitare duplicati
                colloqui_recenti = self.colloquio_model.get_colloqui_paziente(paziente_id)
                colloquio_esistente_recente = _trova_colloquio_recente_duplicato_v2(
                    colloqui_recenti=colloqui_recenti,
                    testo_colloquio=testo_colloquio,
                )
                
                # ✅ Se esiste già un colloquio recente, usa quello invece di crearne uno nuovo
                if colloquio_esistente_recente:
                    colloquio_id_attuale = colloquio_esistente_recente['id']
                    # Usa la data del colloquio come riferimento
                    try:
                        data_riferimento = datetime.strptime(data_colloquio_str, '%Y-%m-%d %H:%M:%S')
                    except Exception:
                        data_riferimento = datetime.now()
                    testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                        testo_colloquio,
                        paziente_id,
                        data_riferimento,
                        log_context="aggiornamento",
                    )
                    
                    # Aggiorna il colloquio esistente con testo anonimizzato
                    with self.colloquio_model.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute('''
                            UPDATE colloqui 
                            SET testo_colloquio = ?, data_colloquio = ?, note_operatore = ?, tipo_colloquio = ?, modalita_classificazione = ?, tipo_rilevazione_anatomica = ?
                            WHERE id = ?
                        ''', (testo_da_salvare, data_colloquio_str, note_aggiuntive.strip() if note_aggiuntive else None, tipo_colloquio, modalita_classificazione, tipo_rilevazione_anatomica, colloquio_id_attuale))
                        conn.commit()
                    self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)
                    st.info("📝 Colloquio esistente aggiornato")
                    
                    # Recupera modalità dal colloquio esistente (potrebbe essere diversa)
                    colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id_attuale)
                    modalita_classificazione = colloquio_aggiornato.get('modalita_classificazione', 'standard') if colloquio_aggiornato else modalita_classificazione
                else:
                    # Crea un nuovo colloquio
                    colloquio_id_attuale, _ = self.colloquio_model.salva_colloquio_semplificato(
                        paziente_id, 
                        testo_colloquio,
                        data_colloquio_str,
                        tipo_colloquio=tipo_colloquio,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica  # 🆕 Salva tipo rilevazione anatomica
                    )
                    
                    if not colloquio_id_attuale:
                        dettagli = InputValidator.validate_colloquio_data(paziente_id, testo_colloquio, data_colloquio)
                        if dettagli:
                            st.error("❌ Impossibile salvare il colloquio: correggi i dati inseriti.")
                            st.info("Dettagli: " + "; ".join(dettagli))
                        else:
                            st.error("❌ Errore nel salvataggio del colloquio")
                            st.info("Verifica che il testo contenga almeno 5 parole e riprova.")
                        _set_analisi_in_corso(False)
                        return

                    self._aggiorna_note_operatore(colloquio_id_attuale, note_aggiuntive)
                    
                    st.success("✅ Colloquio salvato!")
                
                # ✅ Ora esegui l'analisi IMMEDIATAMENTE
                st.info("🤖 Avvio analisi AI...")
                
                try:
                    # ✅ Determina la modalità: "intelligente" per primo colloquio, "evolutiva" per successivi
                    # Riusa la lista già caricata sopra, evitando una query ridondante.
                    num_colloqui = len(colloqui_recenti)
                    # Se abbiamo appena creato un nuovo colloquio, adegua il conteggio.
                    if not colloquio_esistente_recente:
                        num_colloqui += 1
                    modalita = _decidi_modalita_analisi_da_num_colloqui_v2(num_colloqui)
                    
                    # 🔒 Stesso testo persistito (anonimizzato) verso Gemini — non il testo grezzo del form
                    colloquio_per_analisi = self.colloquio_model.get_colloquio_by_id(colloquio_id_attuale)
                    if not colloquio_per_analisi:
                        st.error("❌ Impossibile recuperare il colloquio per l'analisi AI.")
                        _set_analisi_in_corso(False)
                        return
                    testo_db = (colloquio_per_analisi.get("testo_colloquio") or "").strip()
                    if not testo_db:
                        st.error("❌ Il colloquio non contiene testo da analizzare.")
                        _set_analisi_in_corso(False)
                        return
                    testo_per_analisi = self._compose_testo_per_analisi(testo_db, note_aggiuntive)
                    
                    risultati, errore_ui = _esegui_analisi_colloquio_v2(
                        analysis_service=self.analysis_service,
                        testo_colloquio=testo_per_analisi,
                        paziente_id=paziente_id,
                        modalita=modalita,
                        colloquio_id=colloquio_id_attuale,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    )
                    if errore_ui:
                        st.error(errore_ui)
                        st.info(MSG_INFO_SALVATO_SENZA_ANALISI)
                        _set_analisi_in_corso(False)
                        return
                    
                    # ETL → persistenza immediata analisi; revisione e SOP-003 in dashboard (SOAP / ICD / cartella)
                    if risultati.get('successo') and risultati.get('analisi_soap'):
                        self._persisti_analisi_post_ai_e_finalizza(
                            colloquio_id=colloquio_id_attuale,
                            paziente_id=paziente_id,
                            risultati=risultati,
                            finalizza_kwargs={
                                "messaggio": MSG_ANALISI_OK_DASHBOARD,
                                "paziente_id": paziente_id,
                                "colloquio_id": colloquio_id_attuale,
                                "reset_analisi_flag": True,
                                "clear_form_state": True,
                                "vai_dashboard": True,
                            },
                        )
                    else:
                        self._mostra_errore_analisi(
                            risultati,
                            warning_text=MSG_WARN_SALVATO_ANALISI_NON_COMPLETATA,
                            reset_analisi_flag=True,
                        )
                        
                except Exception as analisi_error:
                    _mostra_errore_analisi_con_traceback_v2(
                        analisi_error,
                        info_message=MSG_INFO_SALVATO_SENZA_ANALISI_STORICO,
                        reset_analisi_flag=True,
                        set_analisi_in_corso=_set_analisi_in_corso,
                    )
                
        except Exception as e:
            st.error(f"❌ Errore nel salvataggio: {str(e)}")
            _set_analisi_in_corso(False)
    
    def _mostra_risultati_immediati(self, risultati):
        """Mostra risultati immediati dell'analisi"""
        if risultati['red_flags']:
            st.warning(f"🚨 Trovate {len(risultati['red_flags'])} red flags")
        
        if risultati['codici_icd']:
            st.info(f"🏷️ Identificati {len(risultati['codici_icd'])} codici ICD/ICF")
        
        if risultati['score_complessita']:
            score = risultati['score_complessita'].get('score_totale', 0)
            st.metric("📊 Score Complessità Clinica", f"{score}/100")
    
    def _analizza_colloquio_esistente(self, colloquio_id, colloquio):
        """
        Analizza un colloquio già esistente (non ancora analizzato)
        """
        paziente_id = colloquio['paziente_id']
        testo_colloquio = colloquio.get('testo_colloquio', '')
        
        if not testo_colloquio or not testo_colloquio.strip():
            st.error("❌ Il colloquio non ha testo da analizzare")
            _clear_session_keys('colloquio_da_analizzare')
            st.rerun()
            return
        
        st.header("🤖 Analisi Colloquio")
        st.info(f"**Paziente ID:** {paziente_id} | **Data colloquio:** {self._get_data_display(colloquio)}")
        _render_gemini_model_selectbox_v2()

        with st.spinner("Analisi AI in corso... Questo potrebbe richiedere alcuni secondi..."):
            try:
                # Recupera modalità classificazione e tipo rilevazione dal colloquio (per modalità Sportiva OSIICS)
                modalita_classificazione = colloquio.get('modalita_classificazione', 'standard')
                tipo_colloquio = colloquio.get('tipo_colloquio', 'Colloquio Clinico Completo')
                tipo_rilevazione_anatomica = _normalizza_tipo_rilevazione_anatomica_v2(
                    colloquio.get('tipo_rilevazione_anatomica')
                )
                testo_per_analisi = self._compose_testo_per_analisi(
                    testo_colloquio,
                    colloquio.get("note_operatore"),
                )

                modalita = _decidi_modalita_analisi_per_paziente_v2(
                    self.colloquio_model.db if self.colloquio_model else None,
                    paziente_id,
                    colloquio_id,
                )

                risultati, errore_ui = _esegui_analisi_colloquio_v2(
                    analysis_service=self.analysis_service,
                    testo_colloquio=testo_per_analisi,
                    paziente_id=paziente_id,
                    modalita=modalita,
                    colloquio_id=colloquio_id,
                    modalita_classificazione=modalita_classificazione,
                    tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    tipo_colloquio=tipo_colloquio,
                )
                if errore_ui:
                    st.error(errore_ui)
                    _render_torna_storico_button(key=f"torna_storico_no_api_{colloquio_id}")
                    return
                
                if risultati['successo'] and risultati.get('analisi_soap'):
                    self._persisti_analisi_post_ai_e_finalizza(
                        colloquio_id=colloquio_id,
                        paziente_id=paziente_id,
                        risultati=risultati,
                        finalizza_kwargs={
                            "messaggio": MSG_ANALISI_OK_DASHBOARD,
                            "paziente_id": paziente_id,
                            "colloquio_id": colloquio_id,
                            "reset_analisi_flag": True,
                            "vai_dashboard": True,
                        },
                    )
                else:
                    st.error(MSG_ERR_ANALISI_COLLOQUIO)
                    st.info(MSG_WARN_VERIFICA_TESTO_E_API)
                    _render_torna_storico_button(key=f"torna_storico_errore_{colloquio_id}")
                    
            except Exception as analisi_error:
                _mostra_errore_analisi_con_traceback_v2(analisi_error)
                _render_torna_storico_button(key=f"torna_storico_eccezione_{colloquio_id}")
    
    def _rianalizza_colloquio(self, colloquio_id, paziente_id):
        """Rianalizza un colloquio già analizzato (ricarica dati e rilancia analisi con modalità corretta)."""
        colloquio = self.colloquio_model.get_colloquio_by_id(colloquio_id) if self.colloquio_model else None
        if not colloquio:
            st.error("❌ Colloquio non trovato")
            return
        self._analizza_colloquio_esistente(colloquio_id, colloquio)
    
    def _aggiorna_colloquio_senza_analisi(self, colloquio_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica=None):
        """Aggiorna un colloquio esistente senza analisi"""
        with st.spinner("Aggiornamento colloquio in corso..."):
            try:
                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                    testo_colloquio,
                    paziente_id,
                    data_colloquio,
                    log_context="aggiornamento",
                )
                
                # Recupera tipo_rilevazione_anatomica dal colloquio esistente o usa quello passato
                colloquio_esistente = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                tipo_rilevazione_anatomica_finale = tipo_rilevazione_anatomica if tipo_rilevazione_anatomica else (colloquio_esistente.get('tipo_rilevazione_anatomica', 'PTF,Disfunzione_Somatica,Trigger_Point') if colloquio_esistente else 'PTF,Disfunzione_Somatica,Trigger_Point')
                
                # Aggiorna il colloquio esistente con testo anonimizzato
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        UPDATE colloqui 
                        SET testo_colloquio = ?, data_colloquio = ?, note_operatore = ?, modalita_classificazione = ?, tipo_rilevazione_anatomica = ?
                        WHERE id = ?
                    ''', (testo_da_salvare, data_colloquio_str, note_aggiuntive.strip() if note_aggiuntive else None, modalita_classificazione, tipo_rilevazione_anatomica_finale, colloquio_id))
                    conn.commit()
                
                st.success("✅ Colloquio aggiornato!")
                # ✅ Rimuovo sleep per velocizzare - rerun immediato
                st.rerun()
                
            except Exception as e:
                st.error(f"❌ Errore nell'aggiornamento: {str(e)}")
    
    def _aggiorna_e_analizza_colloquio(self, colloquio_id, testo_colloquio, data_colloquio, note_aggiuntive=None, tipo_colloquio="Colloquio Clinico Completo", modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point"):
        """Aggiorna un colloquio esistente e lo analizza"""
        with st.spinner("Aggiornamento e analisi in corso..."):
            try:
                data_colloquio_str = data_colloquio.strftime('%Y-%m-%d %H:%M:%S')
                
                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                testo_da_salvare, _ = self._anonimizza_testo_colloquio(
                    testo_colloquio,
                    paziente_id,
                    data_colloquio,
                    log_context="aggiornamento",
                )
                
                # Aggiorna il colloquio esistente con testo anonimizzato
                with self.colloquio_model.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('''
                        UPDATE colloqui 
                        SET testo_colloquio = ?, data_colloquio = ?, note_operatore = ?, modalita_classificazione = ?
                        WHERE id = ?
                    ''', (testo_da_salvare, data_colloquio_str, note_aggiuntive.strip() if note_aggiuntive else None, modalita_classificazione, colloquio_id))
                    conn.commit()

                if paziente_id:
                    self.colloquio_model.invalidate_colloqui_list_cache(paziente_id)
                
                st.success("✅ Colloquio aggiornato!")
                
                # Recupera paziente_id dal colloquio
                paziente_id = self._get_paziente_id_da_colloquio(colloquio_id)
                if not paziente_id:
                    st.error("❌ Impossibile recuperare il paziente associato al colloquio.")
                    return
                
                # Ora esegui l'analisi (stesso algoritmo del nuovo colloquio)
                # ✅ Rimuovo sleep - messaggio immediato
                st.info("🤖 Avvio analisi AI...")
                
                try:
                    # 🔒 Stesso testo appena salvato (anonimizzato) verso Gemini — non il testo grezzo del form
                    testo_per_analisi = self._compose_testo_per_analisi(testo_da_salvare, note_aggiuntive)
                    
                    # Recupera modalità classificazione e tipo rilevazione anatomica dal colloquio
                    colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                    modalita_classificazione = colloquio_aggiornato.get('modalita_classificazione', 'standard') if colloquio_aggiornato else 'standard'
                    tipo_rilevazione_anatomica = _normalizza_tipo_rilevazione_anatomica_v2(
                        colloquio_aggiornato.get('tipo_rilevazione_anatomica') if colloquio_aggiornato else None
                    )

                    modalita = _decidi_modalita_analisi_per_paziente_v2(
                        self.colloquio_model.db if self.colloquio_model else None,
                        paziente_id,
                        colloquio_id,
                    )
                    
                    risultati, errore_ui = _esegui_analisi_colloquio_v2(
                        analysis_service=self.analysis_service,
                        testo_colloquio=testo_per_analisi,
                        paziente_id=paziente_id,
                        modalita=modalita,
                        colloquio_id=colloquio_id,
                        modalita_classificazione=modalita_classificazione,
                        tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    )
                    if errore_ui:
                        st.error(errore_ui)
                        st.info(MSG_INFO_AGGIORNATO_SENZA_ANALISI)
                        return
                    
                    # ✅ CORREZIONE: Controlla solo successo e analisi_soap, non richiedere codici_icd (possono essere vuoti)
                    if risultati['successo'] and risultati.get('analisi_soap'):
                        self._persisti_analisi_post_ai_e_finalizza(
                            colloquio_id=colloquio_id,
                            paziente_id=paziente_id,
                            risultati=risultati,
                            finalizza_kwargs={
                                "messaggio": MSG_ANALISI_OK_GENERIC,
                                "paziente_id": paziente_id,
                                "colloquio_id": colloquio_id,
                                "reset_analisi_flag": True,
                                "clear_form_state": True,
                                "clear_colloquio_caricato": True,
                                "vai_dashboard": True,
                                "balloons": True,
                            },
                            extra_clear_keys=(KEY_COLLOQUIO_DA_CARICARE_ANALISI,),
                        )
                    else:
                        self._mostra_errore_analisi(
                            risultati,
                            warning_text=MSG_WARN_AGGIORNATO_ANALISI_NON_COMPLETATA,
                        )
                        
                except Exception as analisi_error:
                    _mostra_errore_analisi_con_traceback_v2(
                        analisi_error,
                        info_message=MSG_INFO_AGGIORNATO_SENZA_ANALISI_STORICO,
                    )
                    # ✅ Non fare rerun qui, lascia che l'utente veda l'errore
                    
            except Exception as e:
                st.error(f"❌ Errore nell'aggiornamento: {str(e)}")
    
    def _mostra_dettaglio_colloquio(self, colloquio):
        """Visualizza i dettagli completi di un colloquio (sola lettura)"""
        colloquio_id = colloquio['id']
        paziente_id = colloquio['paziente_id']
        
        st.header("👁️ Dettaglio Colloquio")
        
        # Pulsante per tornare indietro
        _render_torna_storico_button(key=f"torna_{colloquio_id}")
        
        st.markdown("---")
        
        # Informazioni sul colloquio
        col_info1, col_info2, col_info3 = st.columns(3)
        
        with col_info1:
            st.info(f"**Paziente:** {paziente_id}")
            st.info(f"**Tipo colloquio:** {colloquio.get('tipo_colloquio', 'Generico')}")
        
        with col_info2:
            is_analizzato = self._is_colloquio_analizzato(colloquio)
            stato_text = "✅ **Analizzato**" if is_analizzato else "⏳ **Da analizzare**"
            st.info(stato_text)
            
            # Data colloquio
            data_display = self._get_data_display(colloquio)
            st.info(f"**Data:** {data_display}")
        
        with col_info3:
            if is_analizzato and colloquio.get('data_analisi'):
                try:
                    data_analisi = self.colloquio_model.formatta_data_per_visualizzazione(colloquio['data_analisi'])
                    st.info(f"**Analizzato il:** {data_analisi}")
                except Exception:
                    st.info(f"**Analizzato il:** {colloquio.get('data_analisi', 'N/A')}")
        
        st.markdown("---")
        
        # Testo completo del colloquio
        st.subheader("📝 Testo del Colloquio")
        testo_colloquio = colloquio.get('testo_colloquio', '')
        if testo_colloquio:
            st.text_area(
                "Testo completo:",
                value=testo_colloquio,
                height=300,
                disabled=True,
                key=f"testo_readonly_{colloquio_id}",
                label_visibility="collapsed"
            )
        else:
            st.info("Nessun testo disponibile")
        
        # Note aggiuntive
        note = colloquio.get('note_operatore', '')
        if note:
            st.subheader("📋 Note Aggiuntive")
            st.text_area(
                "Note:",
                value=note,
                height=100,
                disabled=True,
                key=f"note_readonly_{colloquio_id}",
                label_visibility="collapsed"
            )
        
        # ✅ SEMPLIFICATO: Pulsante per vedere analisi SOAP nella dashboard
        if is_analizzato:
            st.markdown("---")
            if st.button(
                "🔬 Vedi Analisi SOAP nella Dashboard",
                type="primary",
                width='stretch',
                key=f"vedi_soap_{colloquio_id}",
                help="Apri la dashboard del paziente per vedere l'analisi SOAP completa di questo colloquio"
            ):
                # ✅ CORREZIONE: Imposta il paziente corrente e salva il colloquio_id specifico
                _naviga_dashboard_paziente(
                    paziente_id,
                    colloquio_soap_id=colloquio_id,
                )
        
        st.markdown("---")
        st.subheader("🗑️ Elimina colloquio")
        st.caption(
            "Rimuove definitivamente questo colloquio e tutte le analisi SOAP collegate. Operazione irreversibile."
        )
        if st.session_state.get("colloquio_da_eliminare") == colloquio_id:
            st.error("⚠️ Confermare eliminazione definitiva di questo colloquio e delle analisi associate?")
            ed1, ed2 = st.columns(2)
            with ed1:
                if st.button(
                    "✅ Conferma eliminazione",
                    type="primary",
                    key=f"conf_del_det_{colloquio_id}",
                    width="stretch",
                ):
                    self._elimina_colloquio(colloquio_id, paziente_id)
            with ed2:
                if st.button(
                    "❌ Annulla",
                    key=f"ann_del_det_{colloquio_id}",
                    width="stretch",
                ):
                    _clear_session_keys("colloquio_da_eliminare")
                    st.rerun()
        else:
            if st.button(
                "🗑️ Elimina questo colloquio",
                type="secondary",
                key=f"btn_del_det_{colloquio_id}",
                width="stretch",
            ):
                st.session_state.colloquio_da_eliminare = colloquio_id
                st.rerun()
    
    def _is_colloquio_analizzato(self, colloquio):
        """Determina se un colloquio è stato analizzato"""
        colloquio_id = colloquio.get('id')
        
        # ✅ CONTROLLO PRINCIPALE: data_analisi (più affidabile)
        data_analisi = colloquio.get('data_analisi')
        if data_analisi is not None:
            if isinstance(data_analisi, str):
                trimmed = data_analisi.strip()
                # Se è una stringa vuota, NULL, o 'null', consideralo non analizzato
                if trimmed and trimmed.lower() not in ['null', 'none', '']:
                    return True
            elif data_analisi:  # Se è un valore non-None e non-stringa (es. datetime)
                return True
        
        # ✅ CONTROLLO SECONDARIO: tabella analisi (solo se data_analisi è NULL/vuoto)
        # Questo serve come fallback per colloqui vecchi che potrebbero non avere data_analisi
        # MA: se data_analisi è NULL, significa che l'analisi è stata cancellata, quindi non è analizzato
        if colloquio_id and self.analisi_model:
            try:
                # ✅ Ricarica il colloquio dal DB per avere dati aggiornati
                colloquio_aggiornato = self.colloquio_model.get_colloquio_by_id(colloquio_id)
                if colloquio_aggiornato:
                    data_analisi_aggiornata = colloquio_aggiornato.get('data_analisi')
                    if data_analisi_aggiornata is not None:
                        if isinstance(data_analisi_aggiornata, str):
                            trimmed = data_analisi_aggiornata.strip()
                            if trimmed and trimmed.lower() not in ['null', 'none', '']:
                                return True
                        elif data_analisi_aggiornata:
                            return True
                
                # Se data_analisi è NULL anche nel DB, controlla se ci sono analisi (per compatibilità con dati vecchi)
                analisi_esistente = self.analisi_model.get_analisi_by_colloquio_id(colloquio_id)
                # ✅ Se restituisce una lista, controlla se è vuota
                if isinstance(analisi_esistente, list):
                    if len(analisi_esistente) > 0:
                        # ⚠️ Se ci sono analisi ma data_analisi è NULL, c'è un'inconsistenza
                        # In questo caso, resettiamo data_analisi per sincronizzare
                        print(f"⚠️ Inconsistenza rilevata: colloquio {colloquio_id} ha analisi ma data_analisi è NULL")
                        return True
                elif analisi_esistente:  # Se è un dict o altro valore truthy
                    print(f"⚠️ Inconsistenza rilevata: colloquio {colloquio_id} ha analisi ma data_analisi è NULL")
                    return True
            except Exception as e:
                print(f"⚠️ Errore nel controllo analisi per colloquio {colloquio_id}: {e}")
                pass
        
        return False
    
    def _get_data_display(self, colloquio):
        """Ottiene la data da visualizzare per un colloquio"""
        try:
            data_colloquio = colloquio.get('data_colloquio')
            if data_colloquio:
                if isinstance(data_colloquio, str) and len(data_colloquio) == 10:
                    data_colloquio = f"{data_colloquio} 00:00:00"
                return self.colloquio_model.formatta_data_per_visualizzazione(data_colloquio)
            
            data_creazione = colloquio.get('data_creazione')
            if data_creazione:
                return f"📅 {self.colloquio_model.formatta_data_per_visualizzazione(data_creazione)}"
            
            return "Data non disponibile"
            
        except Exception as e:
            print(f"⚠️ Errore formattazione data: {e}")
            return "Data N/D"

# AGGIUNGI QUESTA CLASSE PER COMPATIBILITÀ
class PaginaColloquiVecchia:
    """Vecchia pagina colloqui - mantenuta per compatibilità"""
    
    def __init__(self, colloquio_model):
        self.colloquio_model = colloquio_model
    
    def mostra(self, paziente_id):
        """Reindirizza al flusso unificato (storico in Nuovo Colloquio)."""
        st.info("🔄 I colloqui si gestiscono da **🎙️ Nuovo Colloquio** (storico e modifiche). Reindirizzamento…")
        _vai_a_pagina(PAGINA_NUOVO_COLLOQUIO)