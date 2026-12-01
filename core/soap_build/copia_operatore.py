# -*- coding: utf-8 -*-
"""
Builder SOAP per colloquio **Copia operatore** (ANAMNESI / OBIETTIVO / PLAN incollati).

Fonte autorevole = testo strutturato del terapista nel transcript, non riscrittura LLM
di ``storia_clinica`` o ``descrizione_sintomi``.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

COPIA_OPERATORE_VERSION = "copia_v1"


def sembra_copia_operatore(testo: str) -> bool:
    """True se testo organizzato Copia e **non** referto RM/gait integrato."""
    if not (testo or "").strip():
        return False
    try:
        from core.colloquio_referto_sintomi import sembra_colloquio_referto_integrato
        from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

        if sembra_colloquio_referto_integrato(testo):
            return False
        return sembra_trascrizione_clinica_organizzata(testo)
    except Exception:
        return False


def parse_anamnesi_copia_da_transcript(transcript: str) -> Dict[str, Any]:
    """Parse blocco ANAMNESI (remota, comorbidità, esami, sintomi riferiti)."""
    from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
    from core.copia_anamnesi_normalize import parse_copia_anamnesi_section

    anam_sec = (split_sezioni_trascrizione(transcript).get("ANAMNESI") or "").strip()
    if not anam_sec:
        return {
            "anamnesi_remota": [],
            "comorbidita": [],
            "esami": [],
            "sintomi_riferiti": "",
        }
    return parse_copia_anamnesi_section(anam_sec)


def compila_storia_clinica_da_copia(parsed: Dict[str, Any]) -> str:
    """``subjective.storia_clinica`` deterministica (3 blocchi baseline)."""
    from core.copia_anamnesi_normalize import rebuild_storia_clinica_soap

    return rebuild_storia_clinica_soap(parsed, preserve_blocchi_order=True)


def compila_descrizione_sintomi_da_copia(parsed: Dict[str, Any]) -> str:
    """Prosa motivo/sintomi dal blocco «Sintomi riferiti» (senza LLM)."""
    from core.copia_anamnesi_normalize import strip_distretti_attivi_meta
    from core.soap_narrativa_finale import pulisci_testo_narrativo

    raw = strip_distretti_attivi_meta(str(parsed.get("sintomi_riferiti") or "").strip())
    if not raw:
        return ""
    return pulisci_testo_narrativo(raw, modalita="prosa")


def bootstrap_step1_copia_operatore(
    step1_parsed: Optional[Dict[str, Any]],
    transcript: str,
    *,
    modalita: str = "primo",
) -> Dict[str, Any]:
    """
    Step 1 strutturato dal transcript Copia (bridge + reconcile + sanitize).
    Conserva CMR/note LLM se già presenti nel payload base.
    """
    if not sembra_copia_operatore(transcript):
        return step1_parsed if isinstance(step1_parsed, dict) else {}

    from core.step1_bridge_copia import (
        bridge_copia_narrativa_to_step1_parsed,
        reconcile_estratto_da_copia_transcript_inplace,
    )

    base = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
    bridged = bridge_copia_narrativa_to_step1_parsed(
        transcript,
        modalita=modalita if modalita in ("primo", "evolutiva") else "primo",
        run_sanitize=False,
    )
    merged: Dict[str, Any] = dict(base)
    estr = bridged.get("estratto_strutturato")
    if isinstance(estr, dict):
        estr = dict(estr)
        estr["_copia_operatore"] = True
        merged["estratto_strutturato"] = estr
    for key in ("note_operatore_integrale", "_bridge_version", "_step1_modalita"):
        if bridged.get(key) and not merged.get(key):
            merged[key] = bridged[key]
    if not merged.get("narrativa_clinica_estratta"):
        merged["narrativa_clinica_estratta"] = str(bridged.get("narrativa_clinica_estratta") or transcript)
    cmr = base.get("clinical_medical_reasoning")
    if isinstance(cmr, dict) and cmr:
        merged["clinical_medical_reasoning"] = cmr

    reconcile_estratto_da_copia_transcript_inplace(merged, transcript)
    try:
        from core.step1_pipeline import sanitize_step1_parsed_inplace

        sanitize_step1_parsed_inplace(merged, transcript=transcript)
    except Exception:
        pass
    merged["_copia_operatore_bootstrap"] = COPIA_OPERATORE_VERSION
    return merged


def build_subjective_copia_operatore(
    soap: Dict[str, Any],
    *,
    transcript: str,
) -> Dict[str, Any]:
    """S deterministica da parse Copia; lock operatore sui sintomi."""
    if not isinstance(soap, dict):
        return soap or {}
    parsed = parse_anamnesi_copia_da_transcript(transcript)
    storia = compila_storia_clinica_da_copia(parsed)
    sint = compila_descrizione_sintomi_da_copia(parsed)

    out = dict(soap)
    sub = out.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
    sub = dict(sub)
    if storia.strip():
        sub["storia_clinica"] = storia
    if sint.strip():
        sub["descrizione_sintomi"] = sint
    sub["sintomi_riferiti_operatore"] = True
    out["subjective"] = sub
    out["_copia_operatore_s"] = COPIA_OPERATORE_VERSION
    return out
