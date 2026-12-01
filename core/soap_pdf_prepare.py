# -*- coding: utf-8 -*-
"""
Allineamento SOAP dashboard ↔ PDF export.

Il PDF non deve applicare pipeline diverse dalla vista mattonelle:
ricarica DB, sanitize EC, compatta CMR, prepara S come in UI.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, Optional, Tuple


def _parse_json_field(val: Any) -> Any:
    if isinstance(val, str):
        try:
            return json.loads(val)
        except (json.JSONDecodeError, TypeError):
            return val
    return val


def _reload_soap_from_db(analisi_model: Any, analisi_id: Any) -> Optional[Dict[str, Any]]:
    if not analisi_model or not analisi_id:
        return None
    try:
        row = analisi_model.get_analisi_by_id(analisi_id) or {}
        raw = row.get("analisi_soap") or row.get("soap_analysis")
        soap = _parse_json_field(raw)
        return soap if isinstance(soap, dict) else None
    except Exception:
        return None


def _prepare_subjective_like_dashboard(soap: Dict[str, Any]) -> None:
    sub = soap.get("subjective")
    if isinstance(sub, str):
        sub = _parse_json_field(sub)
    if not isinstance(sub, dict):
        sub = {}
    try:
        from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec

        if skip_legacy_postprocess_for_ec(soap):
            ds = str(sub.get("descrizione_sintomi") or "")
            # Se S è stata flattenata (no bullet `- Dominio:`), ricostruisci da Step1 EC
            has_bullets = bool(re.search(r"(?m)^-\s+\S", ds))
            n = soap.get("_step1_normalized")
            if (not has_bullets) and isinstance(n, dict) and n.get("sintomi_attuali"):
                try:
                    from core.soap_pipeline_ec.step2_synthesize import (
                        synthesize_descrizione_sintomi,
                    )

                    rebuilt = synthesize_descrizione_sintomi(n)
                    if rebuilt and re.search(r"(?m)^-\s+\S", rebuilt):
                        sub["descrizione_sintomi"] = rebuilt
                except Exception:
                    pass
        else:
            from core.sintomi_s_elenco import applica_split_sintomi_a_subjective

            sub = applica_split_sintomi_a_subjective(sub, evolutiva=False, force=False)
    except Exception:
        pass
    soap["subjective"] = sub


def _prepare_assessment_like_dashboard(soap: Dict[str, Any]) -> None:
    ass = soap.get("assessment")
    if isinstance(ass, str):
        ass = _parse_json_field(ass)
    if not isinstance(ass, dict):
        ass = {}
    try:
        from core.soap_ap_tile_edit import normalizza_assessment

        ass = normalizza_assessment(ass)
    except Exception:
        pass
    try:
        from core.cmr_supervisione import compacta_voci_assessment_da_cmr

        compacta_voci_assessment_da_cmr(ass, None)
    except Exception:
        pass

    # EC: risintetizza A (mai dump di S) — indipendente da passaggio_leggero / ICD
    try:
        from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec
        from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
        from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

        if skip_legacy_postprocess_for_ec(soap):
            soap_work = dict(soap)
            soap_work["assessment"] = ass
            n_ec = soap_work.get("_step1_normalized")
            # Preferisci i codici già in SOAP (conteggio/metadati) se presenti
            codici_pdf = None
            for k in ("classificazione_icd", "codici_icd", "codici"):
                raw = soap_work.get(k)
                if isinstance(raw, list) and raw:
                    codici_pdf = raw
                    break
            soap_work = compile_assessment_ec(
                soap_work,
                n_ec if isinstance(n_ec, dict) else {},
                codici=codici_pdf,
            )
            soap_work = sanitize_assessment_ec(soap_work)
            ass = soap_work.get("assessment") or ass
            soap["assessment"] = ass
            return
    except Exception:
        pass

    try:
        from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

        soap_work = dict(soap)
        soap_work.setdefault("_soap_pipeline_ec", True)
        soap_work.setdefault("_soap_lock_ec", True)
        soap_work["assessment"] = ass
        soap_work = sanitize_assessment_ec(soap_work)
        ass = soap_work.get("assessment") or ass
    except Exception:
        ass["osservazioni_generiche"] = []

    # Filo rosso PDF: non duplicare l'intera S in sintesi_interpretativa
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        sintesi = str(vi.get("sintesi_interpretativa") or "").strip()
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        ds = str((sub or {}).get("descrizione_sintomi") or "").strip()
        try:
            from core.soap_pipeline_ec.post_sanitize import _is_s_dump

            if sintesi and _is_s_dump(sintesi, ds):
                vi["sintesi_interpretativa"] = _sintesi_interpretativa_compatta(
                    soap, ass, ds
                )
                ass["valutazione_interpretativa"] = vi
        except Exception:
            pass

    soap["assessment"] = ass


def _sintesi_interpretativa_compatta(
    soap: Dict[str, Any], assessment: Dict[str, Any], desc_s: str
) -> str:
    """Sintesi breve per PDF quando la VI contiene dump di S."""
    try:
        from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
        from core.soap_pipeline_ec.post_sanitize import _is_s_dump

        n_ec = soap.get("_step1_normalized") if isinstance(soap, dict) else {}
        tmp = compile_assessment_ec(
            soap if isinstance(soap, dict) else {},
            n_ec if isinstance(n_ec, dict) else {},
            codici=None,
        )
        vi = (tmp.get("assessment") or {}).get("valutazione_interpretativa") or {}
        sint = str(vi.get("sintesi_interpretativa") or "").strip()
        if sint and not _is_s_dump(sint, desc_s):
            return sint
    except Exception:
        pass
    # Fallback: prima frase del lead S
    m = re.search(
        r"(?is)come\s+motivo\s+di\s+consulto\s+riferisce\s+(.+?)(?:\.\s*(?:\n|-|\Z))",
        desc_s,
    )
    if m:
        lead = m.group(1).strip().rstrip(".")
        if len(lead) > 20:
            return f"Quadro di accesso: {lead[:280]}."
    first = desc_s.split("\n")[0].strip() if desc_s else ""
    if first and not first.startswith("-"):
        # Evita ripubblicare il lead S grezzo come Filo rosso
        m2 = re.search(
            r"(?is)come\s+motivo\s+di\s+consulto\s+riferisce\s+(.+)$",
            first,
        )
        if m2:
            lead2 = m2.group(1).strip().rstrip(".")
            return f"Quadro di accesso: {lead2[:280]}."
        return first[:280]
    return "Inquadramento clinico da confermare al follow-up."


def _recompute_red_flags_paziente(soap: Dict[str, Any]) -> None:
    """Red flag solo su corpus paziente (sintomi attuali), non anamnesi remota."""
    try:
        from core.soap_pipeline_ec.patient_corpus import build_patient_corpus_for_red_flags
        from features.red_flags import RedFlagDetector

        grezzo = str(soap.get("_trascrizione_riferimento") or "").strip()
        normalized = soap.get("_step1_normalized")
        corpus = build_patient_corpus_for_red_flags(
            grezzo,
            normalized=normalized if isinstance(normalized, dict) else None,
            include_timeline=False,
        )
        if not corpus or len(corpus.strip()) < 30:
            return
        det = RedFlagDetector()
        rf = det.valuta_gravita_red_flags(det.check_red_flags_automatico(corpus))
        soap["red_flags"] = rf if rf is not None else []
    except Exception:
        pass


def prepare_soap_for_pdf_export(
    soap: Dict[str, Any],
    *,
    analisi_id: Any = None,
    analisi_model: Any = None,
    fse_metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], str]:
    """
    Ritorna (soap_preparato, nota_allineamento).
    Preferisce sempre il JSON salvato in DB rispetto alla cache UI.
    """
    base = _reload_soap_from_db(analisi_model, analisi_id)
    if isinstance(base, dict):
        out = copy.deepcopy(base)
        note = "db"
    else:
        out = copy.deepcopy(soap) if isinstance(soap, dict) else {}
        note = "memoria_ui"

    if isinstance(fse_metadata, dict) and fse_metadata:
        out["fse_metadata"] = dict(fse_metadata)

    _prepare_subjective_like_dashboard(out)
    _prepare_assessment_like_dashboard(out)
    _recompute_red_flags_paziente(out)

    try:
        from core.soap_export_sanitize import (
            persist_scrubbed_objective_from_export,
            sanitize_soap_for_export,
        )

        out, _ = sanitize_soap_for_export(out)
        # Scrub O era solo in memoria → UI/restart rileggevano DB sporco.
        # Persisti objective scrubbata (senza toccare S/A/P del JSON DB).
        persist_scrubbed_objective_from_export(
            out,
            soap_db_baseline=base if isinstance(base, dict) else None,
            analisi_model=analisi_model,
            analisi_id=analisi_id,
        )
    except Exception:
        pass

    try:
        from core.lateralita_chiarimenti_anamnesi import finalizza_lateralita_incerta_soap

        tr = str(out.get("_trascrizione_riferimento") or "").strip()
        step1 = out.get("_step1_parsed")
        if not tr and analisi_model and analisi_id:
            row = analisi_model.get_analisi_by_id(analisi_id) or {}
            cid = row.get("colloquio_id")
            db = getattr(analisi_model, "db", None)
            if db and cid:
                try:
                    with db.get_connection() as conn:
                        gr = conn.execute(
                            "SELECT testo_colloquio_grezzo FROM colloqui WHERE id=?",
                            (cid,),
                        ).fetchone()
                    if gr and gr[0]:
                        tr = str(gr[0])
                except Exception:
                    pass
        if tr or step1:
            out = finalizza_lateralita_incerta_soap(
                out,
                transcript=tr,
                step1_parsed=step1 if isinstance(step1, dict) else None,
            )
    except Exception:
        pass

    return out, note
