from __future__ import annotations

import streamlit as st

KEY_PAZIENTE_CORRENTE_ULTIMO = "paziente_corrente_ultimo"
KEY_MOSTRA_PULIZIA_DATI = "mostra_pulizia_dati"
KEY_MOSTRA_ELIMINAZIONE_COMPLETA = "mostra_eliminazione_completa"
KEY_MODIFICA_PAZIENTE = "modifica_paziente"
KEY_ANALISI_SELEZIONATA = "analisi_selezionata"
KEY_COLLOQUIO_DA_VISUALIZZARE_SOAP = "colloquio_da_visualizzare_soap"
KEY_MOSTRA_LISTA_ANALISI = "mostra_lista_analisi"
KEY_LISTA_ANALISI_FROM_TIMELINE = "lista_analisi_from_timeline"
KEY_CONFIRM_ELIMINA_CORRENTE_ID = "confirm_elimina_corrente_id"
KEY_VALIDAZIONE_REDIRECT_MSG = "validazione_redirect_msg"
KEY_ANALISI_DA_VISUALIZZARE = "analisi_da_visualizzare"
KEY_COLLOQUIO_RIFERIMENTO = "colloquio_riferimento"
KEY_MODALITA_SPORTIVA_ATTIVA = "modalita_sportiva_attiva"
KEY_SIDEBAR_RETE_NODI = "sidebar_rete_nodi"
KEY_SIDEBAR_RETE_OK = "sidebar_rete_ok"
KEY_SIDEBAR_PAZIENTE_ID = "sidebar_paziente_id"


def reset_dashboard_gestione_flags() -> None:
    """Reset flag UI gestione paziente in dashboard."""
    st.session_state[KEY_MOSTRA_PULIZIA_DATI] = False
    st.session_state[KEY_MOSTRA_ELIMINAZIONE_COMPLETA] = False


def reset_soap_selection_state() -> None:
    """Reset stato selezione/lista analisi SOAP."""
    st.session_state[KEY_ANALISI_SELEZIONATA] = None
    st.session_state[KEY_MOSTRA_LISTA_ANALISI] = False
