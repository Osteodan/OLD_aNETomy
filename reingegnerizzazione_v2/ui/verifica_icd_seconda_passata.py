"""UI Streamlit per la 2ª passata Gemini (sintomi / codici lato S vs problemi clinici)."""
from __future__ import annotations

import json
from typing import Any

import streamlit as st

from core.gemini_model_prefs import resolve_modello_preferito
from reingegnerizzazione_v2.application.colloquio_analysis_service import ColloquioAnalysisServiceV2
from services.verifica_sintomi_icd_seconda_passata_service import VerificaSintomiIcdSecondaPassataService


def esegui_verifica_sintomi_icd_seconda_passata(
    *,
    colloquio_id: int,
    paziente_id: str,
    colloquio_model: Any,
    analisi_model: Any,
    analysis_service: Any,
    session_key_modello: str,
    focus_problema_n: int | None = None,
) -> bool:
    """
    Usa `VerificaSintomiIcdSecondaPassataService` → `AnalysisService.verifica_sintomi_icd_seconda_passata`
    e salva l'analisi. Ritorna True se completato con successo (il chiamante può fare st.rerun()).
    """
    api_key = (st.session_state.get("api_key") or "").strip()
    if not api_key:
        try:
            from core.api_key_manager import APIKeyManager

            api_key = (APIKeyManager.get_gemini_api_key() or "").strip()
        except Exception:
            api_key = ""
    if not api_key:
        st.error("❌ Inserisci una API Key di Google Gemini per l'analisi AI (sidebar).")
        return False

    if not analisi_model:
        st.error("❌ Modello analisi non disponibile.")
        return False

    colloquio = colloquio_model.get_colloquio_by_id(colloquio_id)
    if not colloquio or not (colloquio.get("testo_colloquio") or "").strip():
        st.error("❌ Colloquio o testo mancante.")
        return False

    rows = analisi_model.get_analisi_by_colloquio_id(colloquio_id)
    analisi_esistente = rows[0] if rows else None
    if not analisi_esistente:
        st.error("❌ Nessuna analisi salvata per questo colloquio.")
        return False

    _soap_b = analisi_esistente.get("analisi_soap") or analisi_esistente.get("soap_analysis")
    _cod_b = analisi_esistente.get("codici_icd")
    if isinstance(_soap_b, str):
        try:
            _soap_b = json.loads(_soap_b) if _soap_b.strip() else {}
        except Exception:
            _soap_b = {}
    if not isinstance(_soap_b, dict):
        _soap_b = {}
    if isinstance(_cod_b, str):
        try:
            _cod_b = json.loads(_cod_b) if _cod_b.strip() else []
        except Exception:
            _cod_b = []
    if not isinstance(_cod_b, list):
        _cod_b = []

    testo_per_vp = ColloquioAnalysisServiceV2.compose_testo_per_analisi(
        colloquio.get("testo_colloquio") or "",
        colloquio.get("note_operatore"),
    )
    mc_vp = colloquio.get("modalita_classificazione") or "standard"
    modalita_vp = (
        mc_vp.strip().lower()
        if isinstance(mc_vp, str) and mc_vp.strip()
        else "standard"
    )
    if modalita_vp not in ("standard", "sportiva"):
        modalita_vp = "standard"

    tipo_vp = (
        colloquio.get("tipo_rilevazione_anatomica")
        or "PTF,Disfunzione_Somatica,Trigger_Point"
    )
    mod_vp = resolve_modello_preferito(st.session_state.get(session_key_modello))
    _svc = VerificaSintomiIcdSecondaPassataService(analysis_service)
    _spin = (
        f"Verifica Gemini (problema #{focus_problema_n})…"
        if focus_problema_n is not None
        else "Verifica approfondita Gemini (2ª passata) in corso…"
    )

    with st.spinner(_spin):
        ris_vp = _svc.esegui(
            testo_per_analisi=testo_per_vp,
            paziente_id=paziente_id,
            api_key=api_key,
            colloquio_id=colloquio_id,
            modalita_classificazione=modalita_vp,
            tipo_rilevazione_anatomica=tipo_vp,
            modello_gemini=mod_vp,
            bozza_soap=_soap_b,
            bozza_codici=_cod_b,
            focus_problema_n=focus_problema_n,
        )

    if ris_vp.get("successo"):
        from core.verifica_sintomi_seconda_passata import (
            merge_codici_verifica_seconda_passata,
            soap_dopo_verifica_seconda_passata,
        )

        _soap_fin = soap_dopo_verifica_seconda_passata(_soap_b, ris_vp.get("analisi_soap"))
        _cod_fin = merge_codici_verifica_seconda_passata(
            _cod_b,
            ris_vp.get("codici_icd") or [],
            focus_problema_n=focus_problema_n,
        )
        _n_add = max(0, len(_cod_fin) - len(_cod_b))
        aid_vp = analisi_model.salva_analisi_colloquio(
            colloquio_id,
            paziente_id,
            _soap_fin,
            _cod_fin,
            ris_vp.get("tempo_impiegato", 0),
            ris_vp.get("score_complessita"),
        )
        colloquio_model.aggiorna_data_analisi(colloquio_id)
        if paziente_id:
            colloquio_model.invalidate_colloqui_list_cache(paziente_id)
            try:
                analisi_model.invalidate_cache_paziente(paziente_id)
            except Exception:
                pass
        _scope = (
            f" (focus problema #{focus_problema_n})"
            if focus_problema_n is not None
            else ""
        )
        st.success(
            f"✅ Verifica completata{_scope} (analisi aggiornata, ID: {aid_vp}). "
            f"Step 1 e SOAP invariati; "
            f"{'nessun codice nuovo' if _n_add == 0 else f'{_n_add} codice/i aggiunto/i'} "
            "(le righe già presenti non sono state sostituite). "
            "Ricarica la pagina se i codici non si aggiornano subito."
        )
        return True

    st.error("❌ Verifica non riuscita (controlla messaggi sopra o API).")
    return False
