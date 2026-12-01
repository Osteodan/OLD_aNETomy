from __future__ import annotations

import streamlit as st


def should_apply_soap_deeplink(*, current_blocco, current_subpage) -> bool:
    """
    True se il deep-link colloquio→SOAP deve forzare generali/soap.
    False se l'utente ha già scelto un'altra area (hub generali, strumentali, clinici).
    """
    if current_blocco is None:
        return True
    return current_blocco == "generali" and current_subpage == "soap"


def vai_a_soap_da_colloquio(
    *,
    paziente_id,
    colloquio_id,
    key_colloquio_da_visualizzare_soap: str,
    key_analisi_selezionata: str,
) -> None:
    """Imposta stato sessione per aprire SOAP da colloquio specifico."""
    st.session_state[key_colloquio_da_visualizzare_soap] = colloquio_id
    blocco_key = f"analisi_clinica_blocco_{paziente_id}"
    subpage_key = f"dashboard_subpage_generali_{paziente_id}"
    st.session_state[blocco_key] = "generali"
    st.session_state[subpage_key] = "soap"
    if st.session_state.get("mostra_lista_analisi"):
        st.session_state["mostra_lista_analisi"] = False
    if key_analisi_selezionata in st.session_state:
        del st.session_state[key_analisi_selezionata]


def soap_deeplink_deve_aprire(*, current_blocco, current_subpage) -> bool:
    """True solo se siamo già sulla vista Analisi SOAP (mantenere il deep-link).

    L'apertura SOAP non avviene dal bootstrap dashboard: la fa
    ``vai_a_soap_da_colloquio`` / pulsante «🔬 SOAP».
    «Dati generali» resta l'hub (subpage=None), non SOAP.
    """
    return current_blocco == "generali" and current_subpage == "soap"


def soap_deeplink_va_rilasciato(*, current_blocco, current_subpage) -> bool:
    """True se l'utente ha lasciato la vista SOAP e il deep-link va rimosso."""
    if current_blocco is None:
        # Home dashboard: libera il deep-link così «Dati generali» apre l'hub.
        return True
    return not soap_deeplink_deve_aprire(
        current_blocco=current_blocco,
        current_subpage=current_subpage,
    )


def vai_a_soap_da_analisi(
    *,
    paziente_id,
    analisi_id,
    key_analisi_selezionata: str,
) -> None:
    """Imposta stato sessione per aprire SOAP da analisi specifica."""
    st.session_state[key_analisi_selezionata] = analisi_id
    st.session_state.mostra_lista_analisi = False
    blocco_key = f"analisi_clinica_blocco_{paziente_id}"
    subpage_key = f"dashboard_subpage_generali_{paziente_id}"
    st.session_state[blocco_key] = "generali"
    st.session_state[subpage_key] = "soap"


def imposta_soap_corrente_hub(
    *,
    paziente_id,
    analisi_id,
    key_analisi_selezionata: str,
    key_colloquio_da_visualizzare_soap: str | None = None,
) -> None:
    """Cambia la SOAP corrente sulla hub dashboard (senza aprire il dettaglio).

    Aggiorna DS/TP / PHS / carico allostatico via ``analisi_selezionata``.
    Resta su blocco hub (``analisi_clinica_blocco_*`` assente/None).
    """
    from reingegnerizzazione_v2.ui.dashboard_soap_nav_logic import hub_soap_session_key

    st.session_state[key_analisi_selezionata] = analisi_id
    st.session_state[hub_soap_session_key(paziente_id)] = analisi_id
    # Allinea selettori seduta delle pagine dati (Codici & VAS, …)
    for suffix in ("std", "osiics"):
        st.session_state[f"codici_vas_seduta_{paziente_id}_{suffix}"] = analisi_id
    if key_colloquio_da_visualizzare_soap:
        st.session_state.pop(key_colloquio_da_visualizzare_soap, None)
    # Hub: niente deep-link SOAP / lista analisi
    if st.session_state.get("mostra_lista_analisi"):
        st.session_state["mostra_lista_analisi"] = False
    # Non forzare blocco: lascia None (home dashboard) se già hub.
    # Non tocca dashboard_subpage_*: resta sulla pagina corrente (SCC, HRV, …).


def vai_a_codici_vas(
    *,
    paziente_id,
    analisi_id=None,
    key_analisi_selezionata: str | None = None,
) -> None:
    """Apre la pagina Codici & VAS (Dati generali), opzionalmente sulla seduta data."""
    blocco_key = f"analisi_clinica_blocco_{paziente_id}"
    subpage_key = f"dashboard_subpage_generali_{paziente_id}"
    st.session_state[blocco_key] = "generali"
    st.session_state[subpage_key] = "codici_vas"
    if analisi_id is not None:
        if key_analisi_selezionata:
            st.session_state[key_analisi_selezionata] = analisi_id
        # Allinea il selettore seduta (std / osiics): solo la chiave coerente con la
        # modalità attiva verrà usata; l'altra resta inoffensiva se l'id non è in lista.
        for suffix in ("std", "osiics"):
            st.session_state[f"codici_vas_seduta_{paziente_id}_{suffix}"] = analisi_id


def vai_a_soap_sezione_a(
    *,
    paziente_id,
    analisi_id,
    key_analisi_selezionata: str,
) -> None:
    """Apre SOAP sulla mattonella Valutazione (A) per l'analisi indicata."""
    vai_a_soap_da_analisi(
        paziente_id=paziente_id,
        analisi_id=analisi_id,
        key_analisi_selezionata=key_analisi_selezionata,
    )
    st.session_state[f"soap_tile_sezione_{analisi_id}"] = "a"
    # Preferisci la vista (non l'edit) all'arrivo da Codici & VAS.
    st.session_state[f"soap_edit_tile_a_{analisi_id}"] = False


def apri_lista_analisi_da_timeline(
    *,
    key_mostra_lista_analisi: str,
    key_lista_analisi_from_timeline: str,
    key_analisi_selezionata: str,
) -> None:
    """Apre la lista analisi dalla timeline azzerando la selezione corrente."""
    st.session_state[key_mostra_lista_analisi] = True
    st.session_state[key_lista_analisi_from_timeline] = True
    st.session_state[key_analisi_selezionata] = None


def torna_a_timeline_da_lista(
    *,
    paziente_id,
    key_lista_analisi_from_timeline: str,
    clear_session_keys,
    key_confirm_elimina_corrente_id: str,
    reset_soap_selection_state,
) -> None:
    """Ritorna alla timeline dalla lista analisi mantenendo stato coerente."""
    reset_soap_selection_state()
    st.session_state[key_lista_analisi_from_timeline] = False
    st.session_state[f"analisi_clinica_blocco_{paziente_id}"] = "generali"
    st.session_state[f"dashboard_subpage_generali_{paziente_id}"] = "timeline"
    clear_session_keys(key_confirm_elimina_corrente_id)


def torna_ad_analisi_corrente(
    *,
    reset_soap_selection_state,
    clear_session_keys,
    key_confirm_elimina_corrente_id: str,
) -> None:
    """Ritorna alla vista analisi corrente dalla lista analisi."""
    reset_soap_selection_state()
    clear_session_keys(key_confirm_elimina_corrente_id)


def vai_a_timeline_da_soap(
    *,
    paziente_id,
    clear_session_keys,
    key_colloquio_da_visualizzare_soap: str,
    key_analisi_selezionata: str | None = None,
) -> None:
    """Passa dalla vista SOAP alla Timeline clinica (senza trascinare payload SOAP pesanti)."""
    st.session_state[f"analisi_clinica_blocco_{paziente_id}"] = "generali"
    st.session_state[f"dashboard_subpage_generali_{paziente_id}"] = "timeline"
    # Alleggerisci session_state: lista colloqui full (grezzo/step1) gonfia ogni rerun
    st.session_state.pop(f"_colloqui_paziente_sess_{paziente_id}", None)
    for k in (
        f"colloqui_{paziente_id}",
        f"colloqui_{paziente_id}_time",
    ):
        st.session_state.pop(k, None)
    if not key_analisi_selezionata:
        try:
            from reingegnerizzazione_v2.ui.dashboard_state import KEY_ANALISI_SELEZIONATA

            key_analisi_selezionata = KEY_ANALISI_SELEZIONATA
        except Exception:
            key_analisi_selezionata = "analisi_selezionata"
    aid = st.session_state.get(key_analisi_selezionata)
    if aid is not None:
        st.session_state.pop(f"soap_tile_sezione_{aid}", None)
    clear_session_keys(key_colloquio_da_visualizzare_soap, key_analisi_selezionata)


def set_analisi_visualizzazione_contesto(
    *,
    analisi_id,
    contesto: dict,
    key_analisi_da_visualizzare: str,
    key_colloquio_riferimento: str,
) -> None:
    """Imposta analisi da visualizzare e contesto colloquio correlato."""
    st.session_state[key_analisi_da_visualizzare] = analisi_id
    st.session_state[key_colloquio_riferimento] = contesto
