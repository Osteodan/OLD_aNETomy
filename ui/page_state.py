import streamlit as st


PAGINA_DASHBOARD_PAZIENTE = "📊 Dashboard Paziente"
PAGINA_NUOVO_COLLOQUIO = "🎙️ Nuovo Colloquio"
PAGINA_HOME = "🏠 Home"
PAGINA_NUOVO_PAZIENTE = "👤 Nuovo Paziente"
PAGINA_CERCA_PAZIENTE = "🔍 Cerca Paziente"
# Unificato su Nuovo Colloquio (storico e azioni sono già lì)
PAGINA_GESTIONE_COLLOQUI = PAGINA_NUOVO_COLLOQUIO
PAGINA_GESTIONE_UTENTI = "👥 Gestione Utenti"
PAGINA_MIEI_PAZIENTI = "👥 I Miei Pazienti"

# Pagine operative cliniche: l'admin di piattaforma non le usa (hub = Gestione utenti).
PAGINE_CLINICHE_BLOCCATE_ADMIN = frozenset(
    {
        PAGINA_HOME,
        PAGINA_MIEI_PAZIENTI,
        PAGINA_CERCA_PAZIENTE,
        PAGINA_NUOVO_PAZIENTE,
        PAGINA_NUOVO_COLLOQUIO,
        PAGINA_DASHBOARD_PAZIENTE,
        "💬 Sessione Dialogo",
        "🎙️ Gestione Colloqui",
    }
)


def session_user_is_admin() -> bool:
    u = st.session_state.get("user") or {}
    return (u.get("ruolo") or "").strip().lower() == "admin"


def admin_hub_page() -> str:
    return PAGINA_GESTIONE_UTENTI


def sanitize_admin_session_state() -> None:
    """Toglie residui clinici (paziente in sessione) dall'account admin."""
    if not session_user_is_admin():
        return
    st.session_state.pop("paziente_corrente", None)
    for k in (
        "sidebar_paziente_id",
        "sidebar_rete_nodi",
        "sidebar_rete_ok",
        "colloquio_da_visualizzare_soap",
        "analisi_selezionata",
    ):
        st.session_state.pop(k, None)
    # Accesso app: admin = solo Clinica (hub), mai Anagrafica
    u = st.session_state.get("user")
    if isinstance(u, dict) and (u.get("app_access") or "").strip().lower() != "clinica":
        u = dict(u)
        u["app_access"] = "clinica"
        st.session_state.user = u


def enforce_admin_navigation() -> bool:
    """
    Se l'admin è su una pagina clinica/home operatori, reindirizza all'hub.
    Ritorna True se ha eseguito st.rerun (il caller non deve continuare).
    """
    if not session_user_is_admin():
        return False
    sanitize_admin_session_state()
    pagina = st.session_state.get("pagina_corrente") or PAGINA_HOME
    if pagina in PAGINE_CLINICHE_BLOCCATE_ADMIN:
        st.session_state.pagina_corrente = admin_hub_page()
        st.session_state.admin_inbox_tab_first = True
        st.rerun()
        return True
    return False


def go_admin_hub_or_home() -> None:
    """Home clinico per operatori; Gestione utenti per admin (una sola pagina, niente doppioni)."""
    prepare_session_for_clinica_home_navigation()
    if session_user_is_admin():
        st.session_state.pagina_corrente = admin_hub_page()
        st.session_state.admin_inbox_tab_first = True
    else:
        st.session_state.pagina_corrente = PAGINA_HOME
    st.rerun()


# Firma ultimo deep-link Anagrafica→Clinica consumato (app.py); evita di riaprire la dashboard a ogni rerun su Home.
SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG = "_anagrafica_paziente_deep_link_sig"


def clear_anagrafica_deep_link_query_params():
    """Rimuove ?paziente= / ?vista= dall'URL (non il token sessione)."""
    try:
        qp = getattr(st, "query_params", None)
        if qp is None:
            return
        for k in ("paziente", "vista"):
            try:
                del qp[k]
            except KeyError:
                pass
    except Exception:
        pass


def prepare_session_for_clinica_home_navigation():
    """Prima di andare alla Home: il bootstrap in app.py non deve risovrascrivere la pagina."""
    clear_anagrafica_deep_link_query_params()
    try:
        qp = getattr(st, "query_params", None)
        if qp is None:
            st.session_state.pop(SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG, None)
            return
        codice_url = qp.get("paziente")
        if isinstance(codice_url, list):
            codice_url = codice_url[0] if codice_url else None
        vista_url = qp.get("vista")
        if isinstance(vista_url, list):
            vista_url = vista_url[0] if vista_url else None
        if codice_url and str(codice_url).strip():
            vista_norm = str(vista_url or "").strip().lower()
            st.session_state[SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG] = (
                str(codice_url).strip(),
                vista_norm,
            )
        else:
            st.session_state.pop(SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG, None)
    except Exception:
        st.session_state.pop(SESSION_KEY_ANAGRAFICA_DEEP_LINK_SIG, None)


def vai_a_pagina(nome_pagina):
    """Navigazione semplice verso una pagina e rerun."""
    st.session_state.pagina_corrente = nome_pagina
    st.rerun()


def naviga_dashboard_paziente(paziente_id, *, preloaded_paziente=None, colloquio_soap_id=None, reset_callback=None):
    """Imposta lo stato minimo per aprire la dashboard paziente."""
    st.session_state.paziente_corrente = paziente_id
    if paziente_id:
        st.session_state["ultimo_paziente_clinica"] = paziente_id
    st.session_state.pagina_corrente = PAGINA_DASHBOARD_PAZIENTE
    if preloaded_paziente is not None:
        st.session_state.paziente_corrente_preloaded = preloaded_paziente
    if colloquio_soap_id is not None:
        # Stessa logica di «Apri colloquio» in timeline: evita selezione SOAP stale.
        from reingegnerizzazione_v2.ui.dashboard_navigation import vai_a_soap_da_colloquio
        from reingegnerizzazione_v2.ui.dashboard_state import (
            KEY_ANALISI_SELEZIONATA,
            KEY_COLLOQUIO_DA_VISUALIZZARE_SOAP,
        )

        vai_a_soap_da_colloquio(
            paziente_id=paziente_id,
            colloquio_id=colloquio_soap_id,
            key_colloquio_da_visualizzare_soap=KEY_COLLOQUIO_DA_VISUALIZZARE_SOAP,
            key_analisi_selezionata=KEY_ANALISI_SELEZIONATA,
        )
    if reset_callback:
        reset_callback()
    st.rerun()


def resolve_paziente_id_for_dashboard():
    """Paziente corrente, oppure ultimo aperto in Clinica (per il bottone Dashboard)."""
    pid = st.session_state.get("paziente_corrente")
    if pid:
        return pid
    last = st.session_state.get("ultimo_paziente_clinica")
    return last or None


def resolve_paziente_id_from_session():
    """Risoluzione paziente corrente con fallback da app anagrafica."""
    paziente_id = st.session_state.get('paziente_corrente')
    if paziente_id:
        return paziente_id
    paziente_id = st.session_state.get('dettaglio_codice_paziente')
    if paziente_id:
        st.session_state.paziente_corrente = paziente_id
    return paziente_id


def clear_session_keys(*keys):
    """Rimuove in sicurezza una o piu chiavi da session_state."""
    for key in keys:
        if key in st.session_state:
            del st.session_state[key]


def prepara_torna_a_storico_colloqui():
    """Solo state (per ``on_click``): niente ``st.rerun()`` mid-page."""
    clear_session_keys(
        'colloquio_da_caricare_analisi',
        'colloquio_da_visualizzare',
        'colloquio_da_modificare',
        'colloquio_da_analizzare',
    )
    st.session_state['mostra_storico_colloqui'] = True


def torna_a_storico_colloqui():
    """Pulisce flag di stato colloqui e apre lo storico."""
    prepara_torna_a_storico_colloqui()
    st.rerun()


def set_analisi_in_corso(value):
    """Aggiorna il flag analisi in corso in modo centralizzato."""
    st.session_state['_analisi_in_corso'] = bool(value)


def clear_nuovo_colloquio_form_state():
    """Rimuove le chiavi dinamiche del form nuovo colloquio (inclusi widget testo/note)."""
    prefixes = (
        "nuovo_colloquio_form_",
        "testo_nuovo_colloquio_form_",
        "note_nuovo_colloquio_form_",
        "data_nuovo_colloquio_form_",
        "ora_nuovo_colloquio_form_",
        "modalita_nuovo_colloquio_form_",
        "tipo_ptf_nuovo_colloquio_form_",
        "tipo_disfunzione_nuovo_colloquio_form_",
        "tipo_trigger_nuovo_colloquio_form_",
        "trascrizione_upload_nuovo_colloquio_form_",
        "_trascrizione_upload_applied_nuovo_colloquio_form_",
        "audio_upload_nuovo_colloquio_form_",
        "_audio_asr_applied_nuovo_colloquio_form_",
    )
    for key in list(st.session_state.keys()):
        if any(key.startswith(p) for p in prefixes):
            del st.session_state[key]
    reset_colloquio_form_seed()


def bump_nuovo_colloquio_form_rev() -> int:
    """Incrementa revisione form (nuovi widget Streamlit) e ritorna il valore."""
    rev = int(st.session_state.get("_nuovo_colloquio_form_rev", 0)) + 1
    st.session_state["_nuovo_colloquio_form_rev"] = rev
    return rev


def mark_colloquio_form_loaded(colloquio_id: int) -> None:
    """
    Nuovo colloquio caricato per analisi: nuova revisione widget (testo grezzo dal DB).
    """
    seed_id_key = "_colloquio_form_seeded_id"
    if st.session_state.get(seed_id_key) != colloquio_id:
        clear_nuovo_colloquio_form_state()
        bump_nuovo_colloquio_form_rev()
        st.session_state[seed_id_key] = colloquio_id


def reset_colloquio_form_seed() -> None:
    """Dopo salvataggio/analisi: il prossimo caricamento riallinea il form al DB."""
    if "_colloquio_form_seeded_id" in st.session_state:
        del st.session_state["_colloquio_form_seeded_id"]


def render_torna_storico_button(*, key=None, type="secondary", width="stretch"):
    """Renderizza bottone standard per tornare allo storico colloqui.

    Usa ``on_click`` così non resta a video il dettaglio sopra lo storico
    (FINISHED_EARLY mid-page).
    """
    w = width if width is not None else "stretch"
    st.button(
        "← Torna allo Storico",
        key=key,
        type=type,
        width=w,
        on_click=prepara_torna_a_storico_colloqui,
    )
    return False
