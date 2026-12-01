# -*- coding: utf-8 -*-
"""
Allineamento Step 1 ← SOAP salvata dal terapista (lock operatore).

Le correzioni manuali in S devono diventare baseline autorevole per le analisi
evolutive successive (prompt Step 1, merge baseline, compila storia).
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

SOAP_OPERATORE_SYNC_VERSION = "soap_op_v1"


def _subjective_dict(soap: Any) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return {}
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except (json.JSONDecodeError, TypeError):
            sub = {}
    return sub if isinstance(sub, dict) else {}


def soap_ha_lock_operatore(soap: Any) -> bool:
    return bool(_subjective_dict(soap).get("sintomi_riferiti_operatore"))


def estratto_operatore_da_soap(soap: Any) -> Dict[str, Any]:
    """
    Mappa ``subjective`` (editor S) → slice ``estratto_strutturato`` canonico.
    """
    sub = _subjective_dict(soap)
    if not sub.get("sintomi_riferiti_operatore"):
        return {}

    from core.storia_clinica_ui import split_storia_clinica_per_ui, _edit_text_to_lines

    storia = str(sub.get("storia_clinica") or "").strip()
    blocks = split_storia_clinica_per_ui(storia, subjective=sub)

    anam = _edit_text_to_lines(blocks.get("anamnesi_remota") or "")
    comorb = _edit_text_to_lines(blocks.get("comorbidita") or "")
    esami = _edit_text_to_lines(blocks.get("esami") or "")
    iter_lines = _edit_text_to_lines(blocks.get("iter") or "")
    evo_lines = _edit_text_to_lines(blocks.get("evoluzione") or "")

    desc = str(sub.get("descrizione_sintomi") or "").strip()
    sintomi: List[str] = []
    if desc:
        try:
            from core.step1_evolutivo import _parse_soap_descrizione_sintomi

            sintomi = _parse_soap_descrizione_sintomi(desc)[:24]
        except Exception:
            sintomi = [desc[:2000]] if desc else []

    estr: Dict[str, Any] = {}
    if anam:
        estr["anamnesi_patologica_remota"] = anam[:32]
    if comorb:
        estr["farmaci_comorbidita_fattori_rischio"] = comorb[:24]
    if esami:
        estr["esami_referti_citati"] = esami[:20]
    if iter_lines:
        estr["storia_recente_problema_attuale"] = iter_lines[:20]
    if evo_lines:
        estr["evoluzione_rispetto_seduta_precedente"] = evo_lines[:16]
    if sintomi:
        estr["sintomi_attuali"] = sintomi
    for fat_key in ("fattori_aggravanti", "fattori_allevianti"):
        raw = sub.get(fat_key)
        if isinstance(raw, str):
            fat_lines = _edit_text_to_lines(raw)
        elif isinstance(raw, list):
            fat_lines = [str(x).strip() for x in raw if str(x).strip()]
        else:
            fat_lines = []
        if fat_lines:
            estr[fat_key] = fat_lines[:6]

    if not estr:
        return {}

    out: Dict[str, Any] = {
        "estratto_strutturato": estr,
        "_soap_operatore_baseline": True,
        "_soap_operatore_sync": SOAP_OPERATORE_SYNC_VERSION,
    }
    if desc:
        out["_soap_sintomi_riferiti"] = desc[:8000]
        out["narrativa_clinica_estratta"] = desc[:8000]
    return out


def sync_step1_da_soap_operatore_inplace(
    step1_parsed: Optional[Dict[str, Any]],
    soap: Any,
) -> bool:
    """
    Sovrascrive in Step 1 i campi anamnestici/sintomi con la SOAP operatore.
    Ritorna True se applicato.
    """
    if not isinstance(step1_parsed, dict) or not soap_ha_lock_operatore(soap):
        return False

    op = estratto_operatore_da_soap(soap)
    estr_op = op.get("estratto_strutturato")
    if not isinstance(estr_op, dict) or not estr_op:
        return False

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    replace_keys = (
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
        "storia_recente_problema_attuale",
        "evoluzione_rispetto_seduta_precedente",
        "sintomi_attuali",
        "fattori_aggravanti",
        "fattori_allevianti",
    )
    for key in replace_keys:
        val = estr_op.get(key)
        if isinstance(val, list) and val:
            estr[key] = list(val)

    soap_desc = str(op.get("_soap_sintomi_riferiti") or "").strip()
    if soap_desc:
        step1_parsed["_soap_sintomi_riferiti"] = soap_desc
        narr = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
        if not narr or narr != soap_desc:
            step1_parsed["narrativa_clinica_estratta"] = soap_desc

    estr["_soap_operatore"] = True
    step1_parsed["_soap_operatore_sync"] = SOAP_OPERATORE_SYNC_VERSION
    step1_parsed["_soap_operatore_baseline"] = True

    try:
        from core.step1_pipeline import sanitize_step1_parsed_inplace

        sanitize_step1_parsed_inplace(step1_parsed)
    except Exception:
        pass
    return True


def persist_step1_sync_da_soap_operatore(
    db: Any,
    colloquio_id: Any,
    soap: Any,
) -> bool:
    """Persiste su ``colloqui.step1_clinical_extract_json`` dopo salvataggio SOAP operatore."""
    if db is None or colloquio_id is None or not soap_ha_lock_operatore(soap):
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (int(colloquio_id),),
            )
            row = cur.fetchone()
        base: Dict[str, Any] = {}
        if row and row[0]:
            try:
                data = json.loads(row[0])
                if isinstance(data, dict):
                    base = data
            except (json.JSONDecodeError, TypeError):
                base = {}
        if not sync_step1_da_soap_operatore_inplace(base, soap):
            return False
        blob = json.dumps(base, ensure_ascii=False)
        with db.get_connection() as conn:
            conn.execute(
                """
                UPDATE colloqui
                SET step1_clinical_extract_json = ?,
                    step1_clinical_extract_updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (blob, int(colloquio_id)),
            )
            conn.commit()
        return True
    except Exception:
        return False
