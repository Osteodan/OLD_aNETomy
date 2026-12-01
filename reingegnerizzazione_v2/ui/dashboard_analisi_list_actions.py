from __future__ import annotations


def build_session_updates_for_vedi_analisi(*, paziente_id, analisi_id) -> dict:
    """
    Restituisce le mutazioni di session_state per aprire la vista SOAP da 'Tutte le Analisi'.
    Comportamento legacy: seleziona analisi, chiude lista, apre tab SOAP.
    """

    return {
        "KEY_ANALISI_SELEZIONATA": analisi_id,
        "KEY_MOSTRA_LISTA_ANALISI": False,
        f"analisi_clinica_blocco_{paziente_id}": "generali",
        f"dashboard_subpage_generali_{paziente_id}": "soap",
    }


def should_request_confirm_elimina_corrente(*, is_ultima: bool) -> bool:
    """True se la cancellazione richiede conferma (analisi corrente/ultima)."""

    return bool(is_ultima)


def clear_confirm_elimina_corrente_id(*, session_state: dict, key_confirm_elimina_corrente_id: str) -> None:
    """Rimuove la chiave di conferma eliminazione corrente se presente (behavior-invariant)."""

    if session_state.get(key_confirm_elimina_corrente_id):
        try:
            del session_state[key_confirm_elimina_corrente_id]
        except Exception:
            session_state[key_confirm_elimina_corrente_id] = None


def build_session_updates_for_apri_lista_da_soap() -> dict:
    """
    Mutazioni session_state per aprire 'Tutte le Analisi' dalla vista SOAP (ultima analisi).

    Importante: forza `lista_analisi_from_timeline=False` per evitare che compaia
    il bottone '← Torna alla Timeline' quando la lista è stata aperta dalla SOAP.
    """

    return {
        "KEY_MOSTRA_LISTA_ANALISI": True,
        "KEY_LISTA_ANALISI_FROM_TIMELINE": False,
    }

