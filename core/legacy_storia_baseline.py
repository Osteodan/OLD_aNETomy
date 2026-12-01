# -*- coding: utf-8 -*-
"""
Supporto baseline per il percorso legacy direct SOAP.

Questo modulo e di COMPATIBILITA e non fa parte del backbone canonico di estrazione.

Serve solo quando:
- `ANETOMY_LEGACY_DIRECT_SOAP=1`;
- lo Step 1 canonico non viene eseguito;
- la `storia_clinica` della SOAP legacy va ricostruita dalla trascrizione completa.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple


def _step1_vuoto(transcript: str) -> Dict[str, Any]:
    return {
        "estratto_strutturato": {
            "anamnesi_patologica_remota": [],
            "sintomi_attuali": [],
            "storia_recente_problema_attuale": [],
            "farmaci_comorbidita_fattori_rischio": [],
            "esami_referti_citati": [],
        },
        "_testo_colloquio_grezzo": str(transcript or "").strip(),
        "_legacy_synthetic_step1": True,
    }


def step1_sintetico_da_trascrizione(transcript: str) -> Optional[Dict[str, Any]]:
    """Step 1 minimo da trascrizione ASR intera (anamnesi + comorbidità + esami)."""
    t = str(transcript or "").strip()
    if not t:
        return None
    step1 = _step1_vuoto(t)
    try:
        from core.anamnesi_remota_estrazione import (
            arricchisci_estratto_da_transcript_grezzo_inplace,
        )

        arricchisci_estratto_da_transcript_grezzo_inplace(step1, t)
    except Exception:
        return None
    estr = step1.get("estratto_strutturato") or {}
    if not isinstance(estr, dict):
        return None
    has = any(
        str(x).strip()
        for key in (
            "anamnesi_patologica_remota",
            "farmaci_comorbidita_fattori_rischio",
            "esami_referti_citati",
        )
        for x in (estr.get(key) or [])
    )
    return step1 if has else None


def _storia_lock_operatore(soap: Any) -> bool:
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return False
    try:
        from core.soap_step1_invariants import subjective_storia_editato_operatore

        return subjective_storia_editato_operatore(sub)
    except Exception:
        return bool(sub.get("storia_clinica_operatore"))


def _carica_trascrizione_colloquio(db: Any, colloquio_id: Any) -> str:
    if not db or colloquio_id is None:
        return ""
    try:
        from core.anamnesi_remota_estrazione import carica_transcript_grezzo_da_db

        return carica_transcript_grezzo_da_db(db, colloquio_id)
    except Exception:
        pass
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT testo_colloquio FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])
    except Exception:
        pass
    return ""


def arricchisci_soap_storia_per_codici(
    soap: Any,
    *,
    clinical_source_json: Any = None,
    db: Any = None,
    colloquio_id: Any = None,
    paziente_id: Optional[str] = None,
    transcript: str = "",
) -> Any:
    """
    SOAP arricchito per pipeline Codici: Step 1 salvato, oppure sintesi legacy da trascrizione.
    """
    from core.codici_anamnesi_baseline import soap_arricchito_per_codici

    out = soap_arricchito_per_codici(
        soap,
        clinical_source_json=clinical_source_json,
        db=db,
        colloquio_id=colloquio_id,
        paziente_id=paziente_id,
    )
    if _storia_lock_operatore(out):
        return out
    tr = str(transcript or "").strip()
    if not tr and db and colloquio_id is not None:
        tr = _carica_trascrizione_colloquio(db, colloquio_id)
    if not tr:
        return out
    out, _, _ = integra_storia_baseline_legacy_direct(
        out,
        tr,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    return out


def _prev_storia_soap(
    db: Any,
    paziente_id: Optional[str],
    colloquio_id: Any,
) -> str:
    """Storia clinica della SOAP precedente (fonte autoritativa della baseline)."""
    if not db or not paziente_id:
        return ""
    try:
        from core.storia_clinica_baseline import load_previous_soap_context

        return str(
            load_previous_soap_context(
                db, str(paziente_id), colloquio_id_escluso=colloquio_id
            ).get("storia")
            or ""
        ).strip()
    except Exception:
        return ""


def _baseline_piu_povera_di(cur_storia: str, prev_storia: str) -> bool:
    """True se la storia corrente perde anamnesi/comorbidità rispetto alla precedente."""
    try:
        from core.storia_clinica_baseline import _parse_sezioni_storia

        cur = _parse_sezioni_storia(cur_storia or "")
        prev = _parse_sezioni_storia(prev_storia or "")
        n_cur = len(cur.get("anamnesi_remota") or []) + len(cur.get("comorbidita") or [])
        n_prev = len(prev.get("anamnesi_remota") or []) + len(prev.get("comorbidita") or [])
        if n_prev <= 0:
            return False
        if n_cur <= 0:
            return True
        # Perdita significativa (es. 13+3 → 2+0): non è un edit operatore fedele.
        return n_cur < max(3, int(n_prev * 0.5))
    except Exception:
        return not str(cur_storia or "").strip() and bool(str(prev_storia or "").strip())


def _applica_carry_storia_precedente(
    soap: Dict[str, Any],
    *,
    prev_storia: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Unisce sempre la baseline della SOAP precedente in ``storia_clinica``."""
    prev = str(prev_storia or "").strip()
    if not prev:
        return soap
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    sub = dict(sub or {})
    cur = str(sub.get("storia_clinica") or "").strip()
    locked = False
    try:
        from core.soap_step1_invariants import subjective_storia_editato_operatore

        locked = subjective_storia_editato_operatore(sub)
    except Exception:
        locked = bool(sub.get("storia_clinica_operatore"))
    # Lock operatore: rispettalo solo se la baseline corrente non è chiaramente tronca.
    if locked and not force and not _baseline_piu_povera_di(cur, prev):
        return soap
    try:
        from core.storia_clinica_baseline import arricchisci_storia_baseline_longitudinale

        merged = arricchisci_storia_baseline_longitudinale(
            cur,
            prev_storia=prev,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            db=db,
            paziente_id=paziente_id,
        ).strip()
        if merged:
            sub["storia_clinica"] = merged
            # Se abbiamo ripristinato una baseline incompleta, togli lock spurio da pipeline.
            if locked and _baseline_piu_povera_di(cur, prev):
                sub["storia_clinica_operatore"] = False
            soap = dict(soap)
            soap["subjective"] = sub
            soap["_storia_longitudinale_integrata"] = True
    except Exception:
        if not cur or _baseline_piu_povera_di(cur, prev):
            sub["storia_clinica"] = prev
            if locked:
                sub["storia_clinica_operatore"] = False
            soap = dict(soap)
            soap["subjective"] = sub
            soap["_storia_longitudinale_integrata"] = True
    return soap


def garantisce_storia_da_soap_precedente(
    soap: Any,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    force: bool = False,
) -> Any:
    """API pubblica: carry-forward anamnesi/comorbidità/esami dalla SOAP precedente."""
    if not isinstance(soap, dict):
        return soap
    prev = _prev_storia_soap(db, paziente_id, colloquio_id)
    if not prev:
        return soap
    return _applica_carry_storia_precedente(
        soap,
        prev_storia=prev,
        step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        db=db,
        paziente_id=paziente_id,
        force=force,
    )


def integra_storia_baseline_legacy_direct(
    soap: Any,
    transcript: str,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
) -> Tuple[Any, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """
    Arricchisce ``storia_clinica`` da trascrizione **e** dalla SOAP precedente.

    Con legacy direct Step 1 è assente: Gemini lascia spesso una baseline corta.
    Obbligatorio riportare anamnesi/comorbidità/farmaci dalla seduta precedente.
    """
    if not isinstance(soap, dict):
        return soap, None, None
    try:
        from core.step1_runtime_policy import legacy_direct_runtime_enabled
    except Exception:
        return soap, None, None
    if not legacy_direct_runtime_enabled():
        return soap, None, None

    prev_storia = _prev_storia_soap(db, paziente_id, colloquio_id)
    cur_sc = ""
    try:
        cur_sc = str((soap.get("subjective") or {}).get("storia_clinica") or "")
    except Exception:
        cur_sc = ""
    # Lock operatore: non bloccare se la baseline corrente è tronca rispetto alla precedente.
    if _storia_lock_operatore(soap) and not _baseline_piu_povera_di(cur_sc, prev_storia):
        return soap, None, None

    tr = str(transcript or "").strip()
    if not tr and db and colloquio_id is not None:
        tr = _carica_trascrizione_colloquio(db, colloquio_id)

    step1 = step1_sintetico_da_trascrizione(tr) if tr else None
    if step1 is None and prev_storia:
        # Seduta evolutiva senza fatti nuovi in transcript: usa almeno la baseline precedente.
        step1 = _step1_vuoto(tr)
        step1["_step1_modalita"] = "evolutiva"
        step1["_step1_baseline_present"] = True
    if not step1 and not prev_storia:
        return soap, None, None

    if isinstance(step1, dict) and prev_storia:
        step1["_step1_modalita"] = "evolutiva"
        step1["_step1_baseline_present"] = True

    if isinstance(step1, dict) and tr:
        try:
            from core.lateralita_chiarimenti_anamnesi import applica_postprocess_lateralita_step1

            baseline_prev = None
            master = None
            if db and paziente_id:
                try:
                    from core.step1_evolutivo import load_previous_step1_parsed

                    baseline_prev = load_previous_step1_parsed(db, str(paziente_id), colloquio_id)
                except Exception:
                    pass
                try:
                    from core.lateralita_chiarimenti_anamnesi import _carica_master_esteso

                    master = _carica_master_esteso(db, str(paziente_id))
                except Exception:
                    pass
            applica_postprocess_lateralita_step1(
                step1,
                transcript=tr,
                master=master,
                baseline_prev=baseline_prev,
            )
        except Exception:
            pass

        try:
            from core.interventi_motivazioni_chiarimenti import (
                arricchisci_step1_con_chiarimenti_motivazione_intervento,
            )

            arricchisci_step1_con_chiarimenti_motivazione_intervento(step1, transcript=tr)
        except Exception:
            pass

        try:
            from core.step1_soap_sync import sync_soap_da_step1

            soap = sync_soap_da_step1(
                soap,
                step1,
                db=db,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
            )
        except Exception:
            pass

    # Garanzia: carry-forward completo dalla SOAP precedente (anamnesi + comorbidità + esami).
    soap = _applica_carry_storia_precedente(
        soap,
        prev_storia=prev_storia,
        step1_parsed=step1 if isinstance(step1, dict) else None,
        db=db,
        paziente_id=paziente_id,
    )

    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    if not str((sub or {}).get("storia_clinica") or "").strip() and isinstance(step1, dict):
        try:
            from core.storia_clinica_format import compila_testo_anamnesi_baseline

            estr = step1.get("estratto_strutturato") or {}
            anam = estr.get("anamnesi_patologica_remota") or []
            blob = compila_testo_anamnesi_baseline(anam)
            if blob.strip():
                sub = soap.setdefault("subjective", {})
                if isinstance(sub, dict):
                    sub["storia_clinica"] = blob
        except Exception:
            pass

    clinical_source = None
    if str((soap.get("subjective") or {}).get("storia_clinica") or "").strip():
        if isinstance(step1, dict):
            try:
                from core.clinical_extract_step1 import build_clinical_source_document

                clinical_source = build_clinical_source_document(
                    step1_applied=True,
                    step1_parsed=step1,
                    colloquio_id=colloquio_id,
                )
            except Exception:
                clinical_source = step1
        soap["_legacy_storia_baseline_integrata"] = True

    return soap, step1 if isinstance(step1, dict) else None, clinical_source
