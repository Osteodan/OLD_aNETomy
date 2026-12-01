"""
App Anagrafica - Gestione dati identificativi pazienti
Collegamento unidirezionale con App Clinica: da qui si apre l'app clinica con ?paziente=P-XXX
Due login separati; l'app clinica non accede mai a questo DB per dati anagrafici.

Per usarla insieme alla Clinica (porta 8501), avviare su porta 8502:
  streamlit run app_anagrafica.py --server.port 8502
  oppure: .\tools\run_anagrafica.ps1
"""
import time
from urllib.parse import unquote

import streamlit as st
from core.config import Config
from core.anagrafica_access_codici import (
    get_codici_per_app_anagrafica,
    ha_accesso_app_anagrafica_per_codice,
    norm_codice_paziente,
    ruolo_puo_usare_app_anagrafica,
)
from core.database import DatabaseManager
from core.auth import AuthManager
from core.session_transfer import (
    ANETOMY_SESSION_QUERY_PARAM,
    append_session_query_param,
    query_param_first,
)
from models.anagrafica import AnagraficaModel
from models.pazienti import PazienteModel
from services.anagrafica_bridge import AnagraficaBridge

from ui.pages_anagrafica import (
    PaginaLoginAnagrafica,
    PaginaHomeAnagrafica,
    PaginaElencoPazientiAnagrafica,
    PaginaNuovoPazienteAnagrafica,
    PaginaDettaglioPazienteAnagrafica,
    PaginaCodaFSEAnagrafica,
    PaginaFatturazioneAnagrafica,
    PaginaSistemaTSAnagrafica,
    PaginaPortalePin,
    PaginaPortaleLauncher,
    PaginaPortalePaziente,
)
from ui.agenda_anagrafica import PaginaAgendaAnagrafica
from ui.components import UIComponents

from ui.login_gate_redirect import redirect_to_unified_access_page


def _anagrafica_clear_sidebar_search():
    """Chiamato da on_click: prima dei widget non si può assegnare a key già usata dal text_input."""
    st.session_state.pop("anagrafica_search_term", None)
    st.session_state.pop("anagrafica_lettera_selezionata", None)


def main():
    st.set_page_config(
        page_title="aNETomy Anagrafica",
        page_icon="📋",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    # Tema UX Anagrafica: Navy + Oro; area centrale con gradiente inverso alla sidebar, testi bianchi
    st.markdown("""
    <style>
    /* Barra in alto: non nascondere l'header (contiene il pulsante per riaprire la sidebar). Sfondo come gradiente così non stona */
    [data-testid="stHeader"], header[data-testid="stHeader"] {
        background: linear-gradient(90deg, #0f172a 0%, #1e3a5f 100%) !important;
        box-shadow: none !important;
    }
    /* Area centrale: stesso colore della sidebar ma gradiente invertito (scuro in alto, navy sotto) */
    [data-testid="stAppViewContainer"], [data-testid="stAppViewContainer"] > section { background: linear-gradient(180deg, #0f172a 0%, #1e3a5f 50%, #1e3a5f 100%) !important; }
    section.main, section.main .block-container { background: transparent !important; }
    /* Titoli area centrale: bianco con accento oro */
    section.main .stMarkdown h1, section.main .stMarkdown h2, section.main .stMarkdown h3,
    .stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
        border-left: 4px solid #c9a227 !important; padding-left: 10px !important;
        color: #ffffff !important;
    }
    /* Pulsanti primary: oro */
    div[data-testid="column"] button[kind="primary"],
    .stButton > button[kind="primary"] { background-color: #b8860b !important; border-color: #b8860b !important; color: #fff !important; }
    div[data-testid="column"] button[kind="primary"]:hover,
    .stButton > button[kind="primary"]:hover { background-color: #996f09 !important; border-color: #996f09 !important; }
    /* Sidebar: sfondo scuro navy (gradiente dall'alto verso il basso) */
    [data-testid="stSidebar"] { background: linear-gradient(180deg, #1e3a5f 0%, #0f172a 100%) !important; }
    [data-testid="stSidebar"] > div:first-child { background: transparent !important; }
    /* Sidebar: pulsanti e testi bianchi/chiari */
    [data-testid="stSidebar"] button[kind="primary"] { background-color: #b8860b !important; border-color: #b8860b !important; color: #fff !important; }
    [data-testid="stSidebar"] button[kind="primary"]:hover { background-color: #996f09 !important; border-color: #996f09 !important; }
    [data-testid="stSidebar"] button[kind="secondary"] { color: #e2e8f0 !important; background-color: rgba(30, 58, 95, 0.6) !important; border-color: #475569 !important; }
    [data-testid="stSidebar"] button[kind="secondary"]:hover { color: #fff !important; background-color: rgba(51, 65, 85, 0.9) !important; }
    [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3, [data-testid="stSidebar"] .cerca-paziente-title { color: #ffffff !important; }
    [data-testid="stSidebar"] .stCaptionContainer, [data-testid="stSidebar"] p { color: #e2e8f0 !important; }
    [data-testid="stSidebar"] label { color: #e2e8f0 !important; }
    [data-testid="stSidebar"] input { background-color: rgba(255,255,255,0.1) !important; color: #ffffff !important; border-color: #64748b !important; }
    [data-testid="stSidebar"] .stMarkdown { margin-bottom: 0.15rem !important; }
    [data-testid="stSidebar"] hr { margin: 0.4rem 0 !important; }
    /* Area centrale: tutti i testi bianchi per leggibilità su sfondo scuro */
    section.main label,
    section.main [data-testid="stVerticalBlock"] label,
    section.main [data-testid="stTextInput"] label,
    section.main [data-testid="stTextArea"] label,
    section.main div[data-testid="stVerticalBlock"] label,
    section[data-testid="stVerticalBlock"] label, div[data-testid="stTextInput"] label, div[data-testid="stTextArea"] label {
        color: #ffffff !important; font-weight: 600 !important;
    }
    section.main [data-testid="stTabs"] [role="tab"],
    section.main [data-testid="stTabs"] button,
    section.main [data-testid="stTabs"] label { color: #e2e8f0 !important; }
    section.main [data-testid="stTabs"] [role="tab"][aria-selected="true"],
    section.main [data-testid="stTabs"] [aria-selected="true"] { color: #ffffff !important; font-weight: 600 !important; }
    section.main input, section.main input[disabled], section.main input:disabled,
    section.main [data-testid="stTextInput"] input,
    section.main div[data-testid="stTextInput"] input,
    section[data-testid="stVerticalBlock"] input, div[data-testid="stTextInput"] input {
        color: #ffffff !important; -webkit-text-fill-color: #ffffff !important;
        opacity: 1 !important; background-color: rgba(0,0,0,0.25) !important; border-color: #475569 !important;
    }
    section.main textarea, section.main textarea[disabled], section.main textarea:disabled,
    section.main [data-testid="stTextArea"] textarea,
    div[data-testid="stTextArea"] textarea {
        color: #ffffff !important; -webkit-text-fill-color: #ffffff !important;
        opacity: 1 !important; background-color: rgba(0,0,0,0.25) !important; border-color: #475569 !important;
    }
    section.main [data-testid="stCaptionContainer"], section.main [data-testid="stCaptionContainer"] p { color: #e2e8f0 !important; }
    section.main .stMarkdown p, section.main p { color: #ffffff !important; }
    /* Elementi generici area principale */
    section.main span, section.main div[data-testid="stMarkdown"] { color: #ffffff !important; }
    section.main div[data-testid="stMarkdown"] p { color: #ffffff !important; }
    </style>
    """, unsafe_allow_html=True)

    # DB clinica: solo per auth e per verificare codici
    db_clinica = DatabaseManager(Config.DB_PATH)
    db_clinica.init_all_databases()
    auth = AuthManager(db_clinica)

    # DB anagrafica: dati identificativi
    db_anagrafica = DatabaseManager(Config.ANAGRAFICA_DB_PATH)
    anagrafica_model = AnagraficaModel(db_anagrafica)
    bridge = AnagraficaBridge(
        db_clinica_path=Config.DB_PATH,
        db_anagrafica_path=Config.ANAGRAFICA_DB_PATH,
    )
    # Deve esistere prima del controllo URL ?portale= : altrimenti la tabella portal_paziente_token
    # non è ancora stata creata (PazienteModel la crea in __init__) e valida_token_portale fallisce sempre.
    paziente_model_clinica = PazienteModel(db_clinica)

    # Session state
    if "logged_in" not in st.session_state:
        st.session_state.logged_in = False
    if "user" not in st.session_state:
        st.session_state.user = None
    if "pagina_anagrafica" not in st.session_state:
        st.session_state.pagina_anagrafica = "🏠 Home"
    if "dettaglio_codice_paziente" not in st.session_state:
        st.session_state.dettaglio_codice_paziente = None
    if "codice_from_url" not in st.session_state:
        st.session_state.codice_from_url = None
    if "portale_paziente" not in st.session_state:
        st.session_state.portale_paziente = False
    if "portale_codice_paziente" not in st.session_state:
        st.session_state.portale_codice_paziente = None
    if "portale_token" not in st.session_state:
        st.session_state.portale_token = None
    if "portale_vista" not in st.session_state:
        st.session_state.portale_vista = "menu"
    if "portale_pin_verificato" not in st.session_state:
        st.session_state.portale_pin_verificato = False

    qp = getattr(st, "query_params", None)
    # Workaround Streamlit: query_params può essere vuoti o parziali al primo run pur avendo l'URL completo.
    if (
        not st.session_state.get("logged_in")
        and not st.session_state.get("portale_paziente")
        and not st.session_state.get("_anagrafica_qp_bootstrap_done")
    ):
        try:
            _keys = list(qp.keys()) if qp is not None else []
            _pl = query_param_first(qp, "portale")
            _tk = query_param_first(qp, "token")
        except Exception:
            _keys, _pl, _tk = [], None, None
        _need_rerun = False
        if len(_keys) == 0:
            _need_rerun = True
        elif _pl and not _tk:
            # es. solo portale=1 arrivato prima del token
            _need_rerun = True
        elif _tk and not _pl:
            # token senza flag portale (raro ma possibile con ordine di parsing)
            _need_rerun = True
        if _need_rerun:
            st.session_state._anagrafica_qp_bootstrap_done = True
            st.rerun()

    # Portale paziente: accesso con token (?portale=1&token=...&vista=...&pin_ok=...)
    if qp is not None:
        portale_param = qp.get("portale")
        token_param = qp.get("token")
        vista_param = qp.get("vista")
        pin_ok_param = qp.get("pin_ok")
        assegnazione_id_param = qp.get("assegnazione_id")
        if isinstance(assegnazione_id_param, list):
            assegnazione_id_param = assegnazione_id_param[0] if assegnazione_id_param else None
        if isinstance(portale_param, list):
            portale_param = portale_param[0] if portale_param else None
        if isinstance(token_param, list):
            token_param = token_param[0] if token_param else None
        if isinstance(vista_param, list):
            vista_param = vista_param[0] if vista_param else None
        if isinstance(pin_ok_param, list):
            pin_ok_param = pin_ok_param[0] if pin_ok_param else None
        # Come Copia_Last: portale=1; Streamlit può dare int 1 o stringa
        _portale_ok = False
        if portale_param is not None:
            if portale_param == "1" or portale_param == 1:
                _portale_ok = True
            else:
                _portale_ok = str(portale_param).strip().lower() in ("1", "true")
        _token_clean = None
        if token_param and str(token_param).strip():
            _token_clean = unquote(str(token_param).strip())
        if _portale_ok and _token_clean:
            # Prima prova come Copia_Last (strip senza doppio unquote); valida_token prova varianti in bridge
            codice = bridge.valida_token_portale(_token_clean)
            if codice:
                # Vista launcher: pagina con icona che reindirizza al portale (link da WhatsApp)
                if vista_param == "launcher":
                    base_url = getattr(Config, "ANAGRAFICA_APP_URL", None) or ""
                    PaginaPortaleLauncher(_token_clean, base_url).mostra()
                    return
                st.session_state.portale_paziente = True
                st.session_state.portale_codice_paziente = codice
                st.session_state.portale_token = _token_clean
                _allowed = (
                    "anagrafica", "consensi", "firma_consensi", "cartella", "bacheca", "documenti",
                    "prenotazioni", "questionario_compila",
                )
                _vista_new = None
                if vista_param in _allowed:
                    _vista_new = vista_param
                    if _vista_new in ("firma_consensi", "documenti"):
                        _vista_new = "consensi"
                elif vista_param:
                    _vista_new = "menu"
                if _vista_new is not None:
                    st.session_state.portale_vista = _vista_new
                if vista_param == "questionario_compila" and assegnazione_id_param:
                    try:
                        st.session_state.portale_assegnazione_id = int(assegnazione_id_param)
                    except (TypeError, ValueError):
                        st.session_state.portale_assegnazione_id = None
                elif vista_param not in (None, "", "questionario_compila"):
                    st.session_state.pop("portale_assegnazione_id", None)
                # Se nell'URL c'è pin_ok valido, consideriamo il PIN già verificato (navigazione tra sezioni)
                if pin_ok_param and pin_ok_param.strip() and bridge.verifica_pin_ok_token(codice, pin_ok_param.strip()):
                    st.session_state.portale_pin_verificato = True
                    st.session_state.portale_pin_ok = pin_ok_param.strip()
                    st.session_state.portale_ultima_attivita = time.time()
            else:
                st.error("Link non valido o scaduto. Contatta la struttura per ricevere un nuovo link.")
                st.caption("Il link per il portale paziente ha una validità di 18 mesi.")
                return
    if st.session_state.get("portale_paziente") and st.session_state.get("portale_codice_paziente"):
        codice = st.session_state.portale_codice_paziente
        if st.session_state.get("portale_pin_verificato"):
            # Timeout inattività allineato alla validità del link (18 mesi ≈ 540 giorni).
            # Il PIN resta "verificato" finché il token portale è valido (richiesta: non disconnettere a fine sessione).
            portale_ultima = st.session_state.get("portale_ultima_attivita") or 0
            if time.time() - portale_ultima > (18 * 30 * 24 * 60 * 60):  # 18 mesi ≈ 540 giorni
                for k in list(st.session_state.keys()):
                    if k.startswith("portale_"):
                        del st.session_state[k]
                _qp = getattr(st, "query_params", None)
                if _qp is not None:
                    for _k in ("portale", "token", "vista", "pin_ok", "assegnazione_id"):
                        try:
                            del _qp[_k]
                        except Exception:
                            pass
                st.warning("Sessione scaduta. Riapri il link per accedere di nuovo.")
                st.caption("Potrebbe essere richiesto nuovamente il PIN.")
                if not st.session_state.get("logged_in"):
                    st.session_state.portale_exit_landing = True
                return
            st.session_state.portale_ultima_attivita = time.time()
            PaginaPortalePaziente(anagrafica_model, bridge, codice).mostra()
            return
        if bridge.has_pin_impostato(codice):
            PaginaPortalePin(bridge, codice, imposta=False).mostra()
            return
        PaginaPortalePin(bridge, codice, imposta=True).mostra()
        return

    # Uscita portale (paziente): schermata dedicata invece del login operatori come "home"
    if st.session_state.get("portale_exit_landing"):
        st.markdown("### Sessione portale chiusa")
        st.info("Puoi chiudere questa scheda del browser.")
        st.caption("Se sei un operatore e devi accedere all’App Anagrafica, usa il pulsante sotto.")
        if st.button("Accesso operatori — App Anagrafica", type="primary", key="portale_btn_login_operatore"):
            del st.session_state["portale_exit_landing"]
            st.rerun()
        return

    # Login obbligatorio
    if not st.session_state.get("logged_in"):
        # Gate FastAPI: stesso session_token DB usato da verify_session (allineato alla Clinica).
        # Evita del query param + st.rerun() (doppio run / passaggio lento tra porte).
        try:
            qp_gate = getattr(st, "query_params", None)
            tok_gate = query_param_first(qp_gate, ANETOMY_SESSION_QUERY_PARAM)
            if tok_gate:
                st.session_state.session_token = tok_gate
        except Exception:
            pass
        session_token = st.session_state.get("session_token")
        if session_token:
            user_data = auth.verify_session(session_token)
            if user_data:
                # Sessione condivisa con Clinica: anche profilo «solo Clinica» può entrare in Anagrafica
                # per completare l'anagrafica sui propri codici P- (stesso token).
                app_access = user_data.get("app_access", "clinica")
                st.session_state.logged_in = True
                st.session_state.user = {
                    "user_id": user_data["user_id"],
                    "username": user_data["username"],
                    "ruolo": user_data["ruolo"],
                    "tipo_supervisore": user_data.get("tipo_supervisore"),
                    "app_access": app_access,
                    "product_tier": user_data.get("product_tier"),
                    "piano_abbonamento": user_data.get("piano_abbonamento"),
                }
                st.session_state.session_token = session_token
            else:
                if "session_token" in st.session_state:
                    del st.session_state.session_token
        if not st.session_state.get("logged_in"):
            PaginaLoginAnagrafica(auth).mostra()
            return

    # Admin di piattaforma: nessun uso di App Anagrafica (identità pazienti)
    if st.session_state.get("logged_in") and not ruolo_puo_usare_app_anagrafica(
        (st.session_state.get("user") or {}).get("ruolo")
    ):
        st.warning(
            "**Account amministratore:** l’App Anagrafica non è disponibile. "
            "L’admin gestisce utenti, documenti e dati acquisiti dall’**App Clinica** "
            "(Gestione utenti / Casella), non le schede anagrafiche dei pazienti."
        )
        try:
            from core.streamlit_compat import link_button_compat

            clinica_url = append_session_query_param(
                Config.CLINICA_APP_URL, st.session_state.get("session_token")
            )
            link_button_compat(
                "Torna all’App Clinica (Gestione utenti)",
                url=clinica_url,
                type="primary",
                use_container_width=True,
                open_in_new_tab=False,
            )
        except Exception:
            st.caption(f"Apri l’App Clinica: {Config.CLINICA_APP_URL}")
        if st.button("Esci da questa sessione Anagrafica", key="admin_logout_anag_block"):
            st.session_state.logged_in = False
            st.session_state.user = None
            st.session_state.pop("session_token", None)
            st.rerun()
        return

    # Codici pazienti a cui l'utente ha accesso in Anagrafica (core.anagrafica_access_codici).
    _user_id = st.session_state.user.get("user_id")
    _ruolo = (st.session_state.user.get("ruolo") or "").strip().lower()
    _tipo_supervisore = st.session_state.user.get("tipo_supervisore")
    _tipo_supervisore_norm = (str(_tipo_supervisore).strip() if _tipo_supervisore is not None else None) or None

    st.session_state.codici_anagrafica_consentiti = get_codici_per_app_anagrafica(
        paziente_model_clinica, _user_id, _ruolo, _tipo_supervisore_norm
    )

    # Parametro ?codice= dall'App Clinica (link contestuale)
    # Gestisci il parametro codice solo se presente nell'URL
    # NON rimuovere dettaglio_codice_paziente se non c'è parametro URL (potrebbe essere stato impostato da pulsante "Apri scheda")
    try:
        qp = getattr(st, "query_params", None)
        codice_url = None
        if qp is not None:
            codice_url = qp.get("codice")
            if isinstance(codice_url, list):
                codice_url = codice_url[0] if codice_url else None
            if codice_url and codice_url.strip():
                codice_url = norm_codice_paziente(codice_url)
                if not ha_accesso_app_anagrafica_per_codice(
                    paziente_model_clinica, _user_id, _ruolo, _tipo_supervisore_norm, codice_url
                ):
                    st.session_state.anagrafica_accesso_negato_codice = codice_url
                    # Pulisci dettaglio se c'è accesso negato
                    if "dettaglio_codice_paziente" in st.session_state:
                        del st.session_state["dettaglio_codice_paziente"]
                elif anagrafica_model.get_paziente_by_codice(codice_url):
                    st.session_state.dettaglio_codice_paziente = codice_url
                else:
                    st.session_state.codice_from_url = codice_url
                    st.session_state.pagina_anagrafica = "➕ Nuovo paziente"
                    # Pulisci dettaglio se il paziente non esiste
                    if "dettaglio_codice_paziente" in st.session_state:
                        del st.session_state["dettaglio_codice_paziente"]
                # Consumato ?codice= : se resta nell'URL, ogni rerun reimposta dettaglio e blocca Home/elenco.
                try:
                    del qp["codice"]
                except Exception:
                    pass
        # NOTA: Non rimuoviamo dettaglio_codice_paziente se non c'è parametro URL
        # perché potrebbe essere stato impostato da un click su "Apri scheda" nell'elenco
    except Exception:
        # In caso di errore, non rimuoviamo il dettaglio (potrebbe essere stato impostato da pulsante)
        pass

    # Messaggio accesso negato (es. link con codice non accessibile)
    if st.session_state.get("anagrafica_accesso_negato_codice"):
        st.error(
            f"Accesso negato: per il codice **{st.session_state.anagrafica_accesso_negato_codice}** non risultano i "
            "permessi previsti (stesse regole dell'App Clinica: referente, autorizzato o ruolo con accesso a quel paziente)."
        )
        if st.button("OK"):
            del st.session_state.anagrafica_accesso_negato_codice
            st.rerun()

    # Sidebar: tema Navy/Oro, badge sicurezza, navigazione elegante, ritorno a Clinica in Teal
    # La sidebar viene sempre mostrata, anche nella vista dettaglio
    with st.sidebar:
        col1, col2, col3 = st.columns([0.5, 4, 0.5])
        with col2:
            logo_path = UIComponents._load_logo_anetomy()
            if logo_path:
                try:
                    st.image(logo_path, width=500)
                except Exception:
                    st.markdown("""
                    <div style="text-align: center; margin-bottom: 1rem;">
                        <h3 style="color: #1e3a5f; margin-bottom: 0.5rem;">aNETomy®</h3>
                        <p style="color: #5a6c7d; font-size: 0.9rem;">Anagrafica</p>
                    </div>
                    """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div style="text-align: center; margin-bottom: 1rem;">
                    <h3 style="color: #1e3a5f; margin-bottom: 0.5rem;">aNETomy®</h3>
                    <p style="color: #5a6c7d; font-size: 0.9rem;">Anagrafica</p>
                </div>
                """, unsafe_allow_html=True)
        col1, col2, col3 = st.columns([0.5, 4, 0.5])
        with col2:
            st.markdown("""
            <div style="text-align: center; margin-bottom: 0rem;">
                <p style="color: #5a6c7d; font-size: 0.8rem; font-style: italic; margin-bottom: 0.1rem;">in collaborazione con:</p>
            </div>
            """, unsafe_allow_html=True)
            logo_partner_path = UIComponents._load_logo_partner()
            if logo_partner_path:
                try:
                    st.image(logo_partner_path, width=400)
                except Exception:
                    try:
                        from PIL import Image
                        img = Image.open(logo_partner_path)
                        max_width = 400
                        ratio = max_width / img.width
                        new_height = int(img.height * ratio)
                        img_resized = img.resize((max_width, new_height), Image.Resampling.LANCZOS)
                        st.image(img_resized)
                    except Exception:
                        pass
            st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
        # Nome utente e ruolo (segreteria se operatore + solo anagrafica)
        if st.session_state.get("user"):
            u = st.session_state.user
            nome_display = u.get("username", "")
            if u.get("nome") or u.get("cognome"):
                nome_display = f"{u.get('nome', '')} {u.get('cognome', '')}".strip() or nome_display
            ruolo = (u.get("ruolo") or "operatore").strip().lower()
            app_access = (u.get("app_access") or "clinica").strip().lower()
            if ruolo == "segreteria" or (ruolo == "operatore" and app_access == "anagrafica"):
                ruolo_display = "segreteria"
            else:
                ruolo_display = ruolo  # admin, supervisore, operatore
            st.markdown(f"""
            <div style="margin: 0.75rem 0; padding: 0.5rem 0.6rem; background: rgba(201, 162, 39, 0.15); border-radius: 8px; border-left: 3px solid #c9a227;">
                <p style="color: #94a3b8; font-size: 0.7rem; margin: 0 0 0.2rem 0; text-transform: uppercase;">Accesso come</p>
                <p style="color: #f1f5f9; font-size: 0.9rem; font-weight: 600; margin: 0;">{nome_display or 'Utente'}</p>
                <p style="color: #cbd5e1; font-size: 0.75rem; margin: 0.25rem 0 0 0;">{ruolo_display}</p>
            </div>
            """, unsafe_allow_html=True)
        st.markdown("---")
        corrente = st.session_state.get("pagina_anagrafica", "🏠 Home")
        
        # Se siamo in vista dettaglio, evidenzia "Elenco pazienti" come pagina attiva
        if st.session_state.get("dettaglio_codice_paziente"):
            corrente = "👥 Elenco pazienti"
        
        pagine = [
            ("🏠 Home", "🏠 Home"),
            ("👤 Elenco pazienti", "👥 Elenco pazienti"),
            ("➕ Nuovo paziente", "➕ Nuovo paziente"),
            ("📅 Agenda", "📅 Agenda"),
            ("📤 Sistema FSE", "📤 Sistema FSE"),
            ("💶 Fatturazione", "💶 Fatturazione"),
            ("📡 Sistema TS", "📡 Sistema TS"),
        ]
        try:
            from ui.entitlements_ui import filter_anagrafica_menu, render_plan_badge
            render_plan_badge(compact=True)
            pagine = filter_anagrafica_menu(pagine)
        except Exception:
            pass
        for label, page_id in pagine:
            is_active = corrente == page_id
            btn_type = "primary" if is_active else "secondary"
            container = st.container()
            with container:
                if st.button(label, key=f"nav_anag_{page_id}", type=btn_type, width='stretch'):
                    had_det = bool(st.session_state.get("dettaglio_codice_paziente"))
                    if had_det:
                        del st.session_state.dettaglio_codice_paziente
                    if had_det or corrente != page_id:
                        st.session_state.pagina_anagrafica = page_id
                        st.rerun()
        
        # Campo di ricerca pazienti (solo quando si è nella pagina Elenco pazienti)
        if corrente == "👥 Elenco pazienti":
            st.markdown("---")
            st.markdown('<p class="cerca-paziente-title">🔍 Cerca paziente</p>', unsafe_allow_html=True)
            # Un solo key: altrimenti "Cancella ricerca" azzera anagrafica_search_term ma il widget
            # (anagrafica_search_input) conserva il testo e al rerun il sync lo rimette nella ricerca.
            search_term = st.text_input(
                "Cerca per nome, cognome, codice, telefono o email",
                key="anagrafica_search_term",
                placeholder="Es: Rossi, P-FD622F, 333...",
                help="Cerca pazienti per nome, cognome, codice paziente, telefono o email",
            )
            if search_term:
                st.caption(f"🔍 Ricerca: '{search_term}'")
                st.button(
                    "❌ Cancella ricerca",
                    key="clear_search_anag",
                    width="stretch",
                    type="secondary",
                    on_click=_anagrafica_clear_sidebar_search,
                )
        
        st.markdown("---")
        st.markdown("<div style='margin-top: 0.5rem;'></div>", unsafe_allow_html=True)
        if st.button("🚪 Logout", key="logout_anagrafica", width='stretch', type="secondary"):
            if st.session_state.get("session_token"):
                auth.logout_user(st.session_state.session_token)
            st.session_state.logged_in = False
            st.session_state.user = None
            if "session_token" in st.session_state:
                del st.session_state.session_token
            if redirect_to_unified_access_page(reason="Logout effettuato. Torno alla schermata di accesso unificata."):
                st.stop()
            st.rerun()
    
    # Indietro rapido nell'area principale (comodo su cellulare con sidebar chiusa)
    if st.session_state.get("dettaglio_codice_paziente"):
        st.divider()
        st.markdown(
            """
            <div style="
                background: linear-gradient(135deg, rgba(201,162,39,0.35) 0%, rgba(30,58,95,0.85) 100%);
                border: 2px solid #c9a227;
                border-radius: 12px;
                padding: 10px 14px;
                margin-bottom: 8px;
                box-shadow: 0 2px 10px rgba(0,0,0,0.25);
            ">
                <span style="font-size:0.75rem; font-weight:800; color:#fef9c3;
                    letter-spacing:0.04em; text-transform:uppercase;">
                    Navigazione rapida</span>
                <span style="font-size:0.72rem; color:#e2e8f0; margin-left:8px;">
                    (stesso comando della sidebar)</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "◀ Torna all'elenco pazienti",
            key="mbnav_anag_elenco",
            type="primary",
            width="stretch",
            help="Esci dalla scheda e torna alla lista (come «Elenco pazienti» nella sidebar)",
        ):
            del st.session_state["dettaglio_codice_paziente"]
            st.rerun()

    # Se siamo in vista dettaglio, mostra solo dettaglio (la sidebar è già stata renderizzata sopra)
    # Mostra il dettaglio se è stato impostato nello session_state (da pulsante "Apri scheda" o da URL)
    if st.session_state.get("dettaglio_codice_paziente"):
        codice_dettaglio = st.session_state.dettaglio_codice_paziente
        
        # Verifica che l'utente abbia ancora accesso a questo paziente
        if not ha_accesso_app_anagrafica_per_codice(
            paziente_model_clinica, _user_id, _ruolo, _tipo_supervisore_norm, codice_dettaglio
        ):
            st.error("Accesso negato: non hai più accesso a questo paziente.")
            del st.session_state["dettaglio_codice_paziente"]
            st.session_state.pagina_anagrafica = "👥 Elenco pazienti"
            st.rerun()
            return
        
        # Verifica che il paziente esista ancora
        if not anagrafica_model.get_paziente_by_codice(codice_dettaglio):
            st.warning("Paziente non trovato.")
            del st.session_state["dettaglio_codice_paziente"]
            st.session_state.pagina_anagrafica = "👥 Elenco pazienti"
            st.rerun()
            return
        
        PaginaDettaglioPazienteAnagrafica(
            anagrafica_model, bridge, codice_dettaglio,
            paziente_model_clinica=paziente_model_clinica,
        ).mostra()
        return
    
    pagina = st.session_state.get("pagina_anagrafica", "🏠 Home")
    # Retrocompatibilità nome menu (ex "Coda FSE")
    if pagina == "📤 Coda FSE":
        st.session_state.pagina_anagrafica = "📤 Sistema FSE"
        pagina = "📤 Sistema FSE"

    _admin_pages = {
        "📤 Sistema FSE": "app.anagrafica.fse",
        "💶 Fatturazione": "app.anagrafica.billing",
        "📡 Sistema TS": "app.anagrafica.ts",
    }
    if pagina in _admin_pages:
        try:
            from ui.entitlements_ui import render_upgrade_info, session_can
            if not session_can(_admin_pages[pagina]):
                render_upgrade_info(_admin_pages[pagina], feature_name=pagina)
                st.session_state.pagina_anagrafica = "🏠 Home"
                return
        except Exception:
            pass

    # Routing
    if pagina == "🏠 Home":
        PaginaHomeAnagrafica().mostra()
    elif pagina == "👥 Elenco pazienti":
        PaginaElencoPazientiAnagrafica(anagrafica_model).mostra()
    elif pagina == "➕ Nuovo paziente":
        PaginaNuovoPazienteAnagrafica(
            anagrafica_model, bridge, auth, paziente_model_clinica=paziente_model_clinica
        ).mostra()
    elif pagina == "📅 Agenda":
        PaginaAgendaAnagrafica(
            bridge,
            anagrafica_model,
            auth=auth,
            paziente_model_clinica=paziente_model_clinica,
        ).mostra()
    elif pagina == "📤 Sistema FSE":
        PaginaCodaFSEAnagrafica(anagrafica_model).mostra()
    elif pagina == "💶 Fatturazione":
        PaginaFatturazioneAnagrafica(anagrafica_model, auth).mostra()
    elif pagina == "📡 Sistema TS":
        PaginaSistemaTSAnagrafica(anagrafica_model, auth).mostra()


if __name__ == "__main__":
    main()
