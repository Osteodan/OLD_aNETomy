from __future__ import annotations
from reingegnerizzazione_v2.ui.analysis_messages import (
    MSG_ERR_API_KEY_NON_CONFIGURATA,
    MSG_ERR_SERVIZIO_ANALISI_NON_DISPONIBILE,
)


def esegui_analisi_colloquio(
    *,
    analysis_service,
    testo_colloquio: str,
    paziente_id: str,
    modalita: str,
    colloquio_id: int,
    modalita_classificazione: str = "standard",
    tipo_rilevazione_anatomica: str = "PTF,Disfunzione_Somatica,Trigger_Point",
    tipo_colloquio: str | None = None,
    solo_valutazione: bool = False,
):
    """
    Esegue l'analisi completa con controllo prerequisiti.

    Ritorna una tupla: (risultati, errore_ui)
    - risultati: dict | None
    - errore_ui: str | None (messaggio gia pronto per la UI)
    """
    if not analysis_service:
        return None, MSG_ERR_SERVIZIO_ANALISI_NON_DISPONIBILE

    from core.api_key_manager import APIKeyManager

    api_key = APIKeyManager.get_gemini_api_key()
    if not api_key:
        return None, MSG_ERR_API_KEY_NON_CONFIGURATA

    kwargs = {
        "testo_colloquio": testo_colloquio,
        "paziente_id": paziente_id,
        "api_key": api_key,
        "modalita": modalita,
        "colloquio_id": colloquio_id,
        "modalita_classificazione": modalita_classificazione,
        "tipo_rilevazione_anatomica": tipo_rilevazione_anatomica,
        "solo_valutazione": bool(solo_valutazione),
    }
    if tipo_colloquio is not None:
        kwargs["tipo_colloquio"] = tipo_colloquio

    # Propaga profilo seduta se già sul colloquio (router parallelo tipizzato).
    try:
        gemini = getattr(analysis_service, "gemini", None)
        cm = getattr(gemini, "colloquio_model", None) if gemini else None
        if cm is not None and hasattr(cm, "get_colloquio_by_id"):
            coll = cm.get_colloquio_by_id(colloquio_id)
            if isinstance(coll, dict) and coll.get("profilo_percorso_json"):
                kwargs["profilo_percorso_json"] = coll.get("profilo_percorso_json")
    except Exception:
        pass

    risultati = analysis_service.analizza_colloquio_completo(**kwargs)
    return risultati, None
