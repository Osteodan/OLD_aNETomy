# -*- coding: utf-8 -*-
"""Allinea il runtime di analisi Smart a Clinica (testo, profilo, sessione, modello)."""
from __future__ import annotations

import logging
import os
from typing import Any, Dict, Mapping, Optional, Tuple

logger = logging.getLogger(__name__)

# Allineato a Clinica / browser_grezzo: default economia (flash-lite).
# Override: SMART_GEMINI_MODEL, ANETOMY_SOAP_BROWSER_MODEL, scelta UI, o argomento.
_SMART_DEFAULT = "gemini-2.5-flash-lite"


def resolve_smart_modello(explicit: Optional[str] = None) -> str:
    """Modello SOAP per Smart: argomento → SMART_GEMINI_MODEL → browser/Config → lite."""
    from core.config import Config
    from core.gemini_model_prefs import (
        GEMINI_MODEL_IDS,
        resolve_browser_grezzo_modello,
        resolve_modello_preferito,
    )

    if explicit and str(explicit).strip() in GEMINI_MODEL_IDS:
        return str(explicit).strip()

    env_smart = (os.getenv("SMART_GEMINI_MODEL") or "").strip()
    if env_smart in GEMINI_MODEL_IDS:
        return env_smart

    # Stesso default di browser_grezzo (lite) salvo override Config/env.
    try:
        return resolve_browser_grezzo_modello(None)
    except Exception:
        pass

    cfg = (getattr(Config, "GEMINI_MODEL_DEFAULT", "") or "").strip()
    if cfg in GEMINI_MODEL_IDS:
        return cfg
    if _SMART_DEFAULT in GEMINI_MODEL_IDS:
        return _SMART_DEFAULT
    return resolve_modello_preferito(explicit)


def seed_analysis_runtime(
    user: Mapping[str, Any],
    *,
    modello: Optional[str] = None,
) -> None:
    """
    Popola st.session_state come fa Clinica, così Gemini legge user/fase/modello
    anche da FastAPI (senza ``streamlit run``).
    """
    try:
        import streamlit as st

        u = dict(user) if user else {}
        st.session_state["user"] = u
        if modello:
            from core.gemini_model_prefs import SESSION_KEY_MODELLO, gemini_model_ids_set

            if modello in gemini_model_ids_set():
                st.session_state[SESSION_KEY_MODELLO] = modello
    except Exception as e:
        logger.debug("seed_analysis_runtime non applicato: %s", e)


def resolve_note_cliniche_from_colloquio(colloquio: Mapping[str, Any]) -> str:
    """Note terapista persistite (`note_operatore`) → alias logico `note_cliniche`."""
    return str(
        (colloquio or {}).get("note_operatore")
        or (colloquio or {}).get("note_cliniche")
        or ""
    ).strip()


def compose_testo_analisi_from_colloquio(colloquio: Mapping[str, Any]) -> str:
    """Stesso testo di Clinica: grezzo_per_pipeline_ai + note operatore (blocco CLINICO)."""
    from core.colloquio_archivio_testi import grezzo_per_pipeline_ai
    from reingegnerizzazione_v2.application.colloquio_analysis_service import (
        ColloquioAnalysisServiceV2,
    )

    testo_db = grezzo_per_pipeline_ai(dict(colloquio)) or ""
    return ColloquioAnalysisServiceV2.compose_testo_per_analisi(
        testo_db,
        resolve_note_cliniche_from_colloquio(colloquio) or None,
    )


def attach_notes_to_soap(
    soap: Dict[str, Any],
    colloquio: Mapping[str, Any],
    *,
    testo_analisi: str = "",
) -> Dict[str, Any]:
    """Propaga note_operatore sul dict SOAP per facts shadow / enrich."""
    if not isinstance(soap, dict):
        return soap if isinstance(soap, dict) else {}
    notes = resolve_note_cliniche_from_colloquio(colloquio)
    if not notes and testo_analisi:
        try:
            from core.acquisizione_sessione import split_analisi_grezzo_e_note

            _d, notes = split_analisi_grezzo_e_note(testo_analisi)
        except Exception:
            notes = ""
    if notes:
        soap["note_operatore"] = notes
        soap["_note_operatore"] = notes
        soap["note_cliniche"] = notes
    return soap


def proponi_profilo_smart(
    colloquio_model: Any,
    colloquio: Mapping[str, Any],
    testo_per_analisi: str,
) -> Dict[str, Any]:
    """Proposta profilo come in Clinica (senza salvare)."""
    from ui.profilo_conferma_analisi import proponi_profilo_pre_analisi

    pid = colloquio.get("paziente_id")
    ha_prec = False
    try:
        n = len(colloquio_model.get_colloqui_paziente(pid) or [])
        ha_prec = n > 1
    except Exception:
        ha_prec = False
    return proponi_profilo_pre_analisi(
        testo_per_analisi or "",
        ha_sedute_precedenti=ha_prec,
        profilo_colloquio_json=colloquio.get("profilo_percorso_json"),
    )


def salva_profilo_scelta(
    colloquio_model: Any,
    colloquio: Mapping[str, Any],
    *,
    tipo: str,
    solo_valutazione: bool = False,
    sorgente_input: str = "auto",
    profilo_resoconto: str = "auto",
) -> Dict[str, Any]:
    """Conferma operatore: salva profilo sul colloquio (come Clinica)."""
    from ui.profilo_conferma_analisi import (
        applica_scelta_a_pending,
        proponi_profilo_pre_analisi,
    )

    cid = colloquio.get("id")
    pid = colloquio.get("paziente_id")
    ha_prec = False
    tipo_prec = None
    try:
        cols = colloquio_model.get_colloqui_paziente(pid) or []
        ha_prec = len(cols) > 1
        # Profilo della seduta precedente (per remap riattivazione→nuova_valutazione)
        try:
            from core.percorso_clinico_profilo import deserializza_profilo_colloquio

            others = [
                c
                for c in cols
                if isinstance(c, dict) and c.get("id") != cid
            ]
            others.sort(key=lambda c: str(c.get("data_colloquio") or ""), reverse=True)
            if others:
                payload = deserializza_profilo_colloquio(
                    others[0].get("profilo_percorso_json")
                )
                if isinstance(payload, dict) and payload.get("tipo"):
                    tipo_prec = payload.get("tipo")
        except Exception:
            tipo_prec = None
    except Exception:
        ha_prec = False
    from application.smart.analysis_runtime import compose_testo_analisi_from_colloquio

    testo = compose_testo_analisi_from_colloquio(colloquio)
    proposta = proponi_profilo_pre_analisi(
        testo,
        ha_sedute_precedenti=ha_prec,
        profilo_colloquio_json=colloquio.get("profilo_percorso_json"),
    )
    pending: Dict[str, Any] = {
        "proposta": proposta,
        "colloquio_id": cid,
        "paziente_id": pid,
        "_sorgente_input": str(sorgente_input or "auto"),
        "_profilo_resoconto": str(profilo_resoconto or "auto"),
    }
    pending = applica_scelta_a_pending(
        pending,
        str(tipo),
        solo_valutazione=bool(solo_valutazione),
        tipo_seduta_precedente=tipo_prec,
        sorgente_input=str(sorgente_input or "auto"),
        profilo_resoconto=str(profilo_resoconto or "auto"),
    )
    raw = pending.get("profilo_json")
    if not cid or not raw:
        raise ValueError("Profilo non valido.")
    ok = colloquio_model.set_profilo_percorso_colloquio(cid, raw)
    if not ok:
        raise ValueError("Salvataggio profilo fallito.")
    return pending.get("proposta") or proposta


def ensure_profilo_pre_analisi(
    colloquio_model: Any,
    colloquio: Mapping[str, Any],
    testo_per_analisi: str,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """
    Solo se il profilo è già sul colloquio: lo rilegge.
    Non auto-conferma più (Smart richiede conferma operatore come Clinica).
    """
    proposta = proponi_profilo_smart(colloquio_model, colloquio, testo_per_analisi)
    raw = colloquio.get("profilo_percorso_json")
    if raw and proposta.get("già_impostato"):
        return raw, proposta
    return None, proposta
