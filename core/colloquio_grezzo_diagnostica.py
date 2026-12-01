# -*- coding: utf-8 -*-
"""Diagnostica presenza trascrizione ASR grezza vs bozza Step1 (scaffolding)."""

from __future__ import annotations

from typing import Any, Dict, Optional

# Sotto questa soglia segnaliamo "grezzo corto" (warning, analisi consentita).
_GREZZO_CORTO_CHARS = 2000


def diagnostica_grezzo_colloquio(colloquio: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Valuta se la seduta ha un ASR grezzo utilizzabile per Pipeline B / analisi.

    Ritorna dict con chiavi: stato, ha_grezzo_asr, lunghezza_grezzo, lunghezza_bozza,
    titolo, messaggio, azione, blocca_analisi.
    """
    empty = {
        "stato": "mancante",
        "ha_grezzo_asr": False,
        "lunghezza_grezzo": 0,
        "lunghezza_bozza": 0,
        "titolo": "Trascrizione ASR assente",
        "messaggio": (
            "Non c'è testo colloquio da analizzare. Carica o incolla la trascrizione "
            "grezza (dialogo ASR) prima di avviare l'analisi."
        ),
        "azione": "Carica un file .txt/.srt o incolla il dialogo grezzo della seduta.",
        "blocca_analisi": True,
    }
    if not colloquio or not isinstance(colloquio, dict):
        return dict(empty)

    from core.colloquio_archivio_testi import (
        arricchisci_colloquio,
        grezzo_per_pipeline_ai,
        testo_organizzato_bozza,
    )
    from core.soap_pipeline_b.grezzo_source import is_step1_scaffolding

    c = dict(colloquio)
    arricchisci_colloquio(c)

    grezzo = str(grezzo_per_pipeline_ai(c) or "").strip()
    bozza = str(testo_organizzato_bozza(c) or "").strip()
    legacy = str(c.get("testo_colloquio") or "").strip()
    grezzo_col = str(c.get("testo_colloquio_grezzo") or "").strip()

    # Solo scaffolding in archivio (caso regressione seduta 154)
    if not grezzo:
        if legacy and is_step1_scaffolding(legacy):
            return {
                "stato": "solo_scaffolding",
                "ha_grezzo_asr": False,
                "lunghezza_grezzo": 0,
                "lunghezza_bozza": len(bozza or legacy),
                "titolo": "Manca la trascrizione ASR grezza",
                "messaggio": (
                    "In archivio c'è solo la bozza Step1 (ANAMNESI / Sintomi riferiti), "
                    "non il dialogo grezzo della seduta. L'analisi SOAP produrrebbe una "
                    "descrizione sintomi incompleta o a etichette."
                ),
                "azione": (
                    "Reimporta la trascrizione ASR grezza (.txt, .srt o dialogo incollato) "
                    "su questa seduta, poi rianalizza."
                ),
                "blocca_analisi": True,
            }
        if bozza and is_step1_scaffolding(bozza) and not legacy:
            return {
                "stato": "solo_scaffolding",
                "ha_grezzo_asr": False,
                "lunghezza_grezzo": 0,
                "lunghezza_bozza": len(bozza),
                "titolo": "Manca la trascrizione ASR grezza",
                "messaggio": (
                    "È presente solo la bozza Step1 organizzata, senza trascritto ASR sorgente."
                ),
                "azione": (
                    "Reimporta la trascrizione ASR grezza su questa seduta, poi rianalizza."
                ),
                "blocca_analisi": True,
            }
        return dict(empty)

    if is_step1_scaffolding(grezzo):
        return {
            "stato": "solo_scaffolding",
            "ha_grezzo_asr": False,
            "lunghezza_grezzo": len(grezzo),
            "lunghezza_bozza": len(bozza),
            "titolo": "Testo non valido per l'analisi",
            "messaggio": (
                "Il testo salvato sembra una bozza Step1, non il dialogo ASR della seduta."
            ),
            "azione": "Reimporta la trascrizione grezza e rianalizza.",
            "blocca_analisi": True,
        }

    if len(grezzo) < _GREZZO_CORTO_CHARS and not grezzo_col:
        return {
            "stato": "corto",
            "ha_grezzo_asr": True,
            "lunghezza_grezzo": len(grezzo),
            "lunghezza_bozza": len(bozza),
            "titolo": "Trascrizione molto breve",
            "messaggio": (
                f"Il testo grezzo ha solo {len(grezzo)} caratteri: potrebbe essere incompleto "
                "rispetto al colloquio reale."
            ),
            "azione": "Verifica di aver caricato l'intera trascrizione ASR.",
            "blocca_analisi": False,
        }

    return {
        "stato": "ok",
        "ha_grezzo_asr": True,
        "lunghezza_grezzo": len(grezzo),
        "lunghezza_bozza": len(bozza),
        "titolo": "",
        "messaggio": "",
        "azione": "",
        "blocca_analisi": False,
    }


def messaggio_errore_analisi_grezzo(diag: Dict[str, Any]) -> str:
    """Messaggio unico per SmartError / UI quando blocca_analisi."""
    d = diag if isinstance(diag, dict) else {}
    titolo = str(d.get("titolo") or "Trascrizione non utilizzabile").strip()
    msg = str(d.get("messaggio") or "").strip()
    azione = str(d.get("azione") or "").strip()
    parts = [titolo]
    if msg:
        parts.append(msg)
    if azione:
        parts.append(azione)
    return " ".join(parts)


def avviso_da_report_pipeline_b(report: Optional[Dict[str, Any]], *, grezzo_len: int = 0) -> Optional[Dict[str, Any]]:
    """Costruisce `_grezzo_avviso` per la SOAP se Pipeline B non ha scritto S per mancanza grezzo.

    Soft warn grezzo<2000: solo log (gemini_service), mai UI — dettature/note
    brevi legittime non sono troncamento ASR.
    """
    if not isinstance(report, dict):
        return None
    err = str(report.get("error") or "").strip()
    if report.get("ok"):
        # Soft grezzo_corto (grezzo_len < _GREZZO_CORTO_CHARS): log-only in
        # gemini_service — non attaccare `_grezzo_avviso` (UI Smart/Clinica).
        return None
    if err in ("grezzo_scaffolding_only", "grezzo_troppo_corto"):
        return {
            "codice": "solo_scaffolding",
            "titolo": "Sintomi SOAP non riscritti da ASR",
            "messaggio": (
                "La sezione Subjective non è stata rigenerata dal dialogo grezzo "
                "(mancava trascritto ASR o era solo bozza Step1). "
                "Controlla descrizione_sintomi e reimporta l'ASR se necessario."
            ),
        }
    if err:
        return {
            "codice": "pipeline_b_non_scritta",
            "titolo": "Sintomi SOAP da verificare",
            "messaggio": (
                f"Pipeline B non ha scritto la prosa S ({err}). "
                "La descrizione sintomi può provenire dal modello generico."
            ),
        }
    return None
