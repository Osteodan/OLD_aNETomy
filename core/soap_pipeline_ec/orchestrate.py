# -*- coding: utf-8 -*-
"""Orchestratore EC: Extract (LLM) → Compile (deterministico)."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional, Tuple

import re

from core.soap_pipeline_ec.compile_soap import merge_extract_into_soap
from core.soap_pipeline_ec.extract import (
    EXTRACT_SYSTEM,
    build_extract_user_prompt,
    extract_from_llm_raw,
)
from core.soap_pipeline_ec.guards import soap_pipeline_ec_enabled
from core.soap_pipeline_ec.step1_normalize_schema import (
    normalize_step1_payload,
    normalized_has_content,
)
from core.soap_pipeline_ec.step1_refine import refine_step1_normalized_from_grezzo
from core.soap_pipeline_ec.step2_synthesize import (
    synthesize_narrativa_pulito,
    synthesize_soap_from_normalized,
)

logger = logging.getLogger(__name__)

LlmFn = Callable[[str, str], str]


def run_pipeline_ec(
    grezzo: str,
    *,
    llm_fn: LlmFn,
    evolutiva: bool = False,
    existing_soap: Optional[Dict[str, Any]] = None,
    forza_rigenerazione: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """
    Ritorna (soap, extract, report).
    ``soap`` ha S/O/A/P compilati e lock anti-rewriter.
    """
    report: Dict[str, Any] = {
        "ok": False,
        "pipeline": "EC",
        "actions": [],
    }
    g = str(grezzo or "").strip()
    if len(g) < 60:
        report["error"] = "grezzo_troppo_corto"
        return {}, {}, report

    extract: Dict[str, Any] = {}
    llm_normalized: Optional[Dict[str, Any]] = None
    skip_llm = False
    if not forza_rigenerazione and isinstance(existing_soap, dict):
        try:
            from core.soap_s_compose import compute_grezzo_hash

            prev_g = str(existing_soap.get("_grezzo_hash") or "")
            if prev_g and prev_g == compute_grezzo_hash(g):
                cached = existing_soap.get("_step1_normalized")
                if isinstance(cached, dict) and (
                    cached.get("sintomi_attuali") or cached.get("timeline_anamnesi")
                ):
                    skip_llm = True
                    report["actions"].append("reuse_step1_normalized_cache")
        except Exception:
            pass

    if skip_llm:
        cached_n = existing_soap.get("_step1_normalized")  # type: ignore[union-attr]
        normalized = refine_step1_normalized_from_grezzo(
            dict(cached_n) if isinstance(cached_n, dict) else {},
            g,
        )
        extract = {"_step1_normalized": normalized, "_from_cache": True}
        report["actions"].append("step1_refine_grezzo")
        report["reperti_n"] = len(normalized.get("reperti_esame_seduta") or [])
    else:
        try:
            raw = llm_fn(
                EXTRACT_SYSTEM, build_extract_user_prompt(g, evolutiva=evolutiva)
            )
            extract = extract_from_llm_raw(raw)
            llm_normalized = normalize_step1_payload(
                extract.get("_step1_normalized") or extract
            )
            seed = llm_normalized
            if isinstance(existing_soap, dict):
                prev = existing_soap.get("_step1_normalized")
                if isinstance(prev, dict) and (
                    prev.get("sintomi_attuali") or prev.get("timeline_anamnesi")
                ):
                    try:
                        from core.soap_s_compose import merge_ec_domains_into_normalized

                        seed = merge_ec_domains_into_normalized(
                            prev, llm_normalized, grezzo=g
                        )
                        report["actions"].append("merge_ec_domains_only")
                    except Exception:
                        seed = llm_normalized
            normalized = refine_step1_normalized_from_grezzo(seed, g)
            if normalized.get("_enrich_sintomi_grezzo"):
                report["actions"].append("enrich_sintomi_grezzo")
            if normalized.get("_enrich_reperti_grezzo"):
                report["actions"].append("enrich_reperti_grezzo")
            report["actions"].append("step1_refine_grezzo")
            report["reperti_n"] = len(normalized.get("reperti_esame_seduta") or [])
        except Exception as e:
            logger.warning("pipeline_ec extract fail: %s", e)
            report["error"] = f"extract_fail:{e}"
            return {}, {}, report

    report["actions"].append("step1_normalize_ok")
    report["domini_n"] = len((normalized.get("sintomi_attuali") or []))
    report["timeline_n"] = len((normalized.get("timeline_anamnesi") or []))
    report["apr_n"] = report["timeline_n"]
    if not normalized_has_content(normalized):
        report["error"] = "extract_vuoto"
        return {}, extract, report

    soap = synthesize_soap_from_normalized(normalized)
    if not soap:
        report["error"] = "synthesize_vuoto"
        return {}, extract, report

    try:
        from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

        soap = sanitize_assessment_ec(soap)
    except Exception:
        pass

    try:
        from core.ds_da_note_esame import (
            integra_ds_da_note_esame_in_soap,
            load_master_df_default,
        )
        from core.soap_output_polish import consolidate_objective_sections

        soap = integra_ds_da_note_esame_in_soap(
            soap, master_df=load_master_df_default()
        )
        consolidate_objective_sections(soap)
        report["actions"].append("objective_ds_sync")
    except Exception as e_obj:
        logger.debug("EC objective DS sync skip: %s", e_obj)

    try:
        from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec

        n = soap.get("_step1_normalized") if isinstance(soap.get("_step1_normalized"), dict) else normalized
        soap = compile_assessment_ec(soap, n, codici=None)
        report["actions"].append("assessment_ec_compile")
    except Exception as e_ass:
        logger.debug("EC assessment compile skip: %s", e_ass)

    soap["_trascrizione_riferimento"] = g[:200000]
    try:
        from core.plan_trattamento import normalizza_plan_trattamento

        plan = soap.get("plan")
        if isinstance(plan, dict):
            normalizza_plan_trattamento(plan, trascrizione=g)
    except Exception as e_plan:
        logger.debug("EC plan normalizza skip: %s", e_plan)
    # Prosa S: canone Pipeline B (LLM) a valle in GeminiService — EC non la scrive più.
    if isinstance(soap.get("subjective"), dict):
        soap["subjective"]["descrizione_sintomi"] = ""
    report["actions"].append("s_deferred_to_pipeline_b")

    soap["_soap_pipeline_ec_report"] = report
    report["ok"] = True
    report["actions"].append("step2_synthesize_ok")
    report["narrativa_pulito"] = synthesize_narrativa_pulito(normalized)
    return soap, extract, report


def apply_pipeline_ec_to_soap(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    llm_fn: LlmFn,
    evolutiva: bool = False,
    forza_rigenerazione: bool = False,
) -> Dict[str, Any]:
    """Compila SOAP da EC e marca lock; no-op se flag OFF."""
    if not soap_pipeline_ec_enabled():
        return soap if isinstance(soap, dict) else {}
    compiled, extract, report = run_pipeline_ec(
        grezzo,
        llm_fn=llm_fn,
        evolutiva=evolutiva,
        existing_soap=soap if isinstance(soap, dict) else None,
        forza_rigenerazione=forza_rigenerazione,
    )
    if not report.get("ok") or not compiled:
        out = dict(soap) if isinstance(soap, dict) else {}
        out["_soap_pipeline_ec"] = True
        out["_soap_pipeline_ec_report"] = report
        out["_coverage_need_review"] = True
        return out
    out = dict(soap) if isinstance(soap, dict) else {}
    prev_obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
    for key in ("subjective", "assessment", "plan"):
        if key in compiled:
            out[key] = compiled[key]
    new_obj = compiled.get("objective") if isinstance(compiled.get("objective"), dict) else {}
    obj = dict(new_obj or {})
    if isinstance(prev_obj, dict):
        prev_ds = prev_obj.get("disfunzioni_somatiche")
        if isinstance(prev_ds, list) and prev_ds:
            cur_ds = obj.get("disfunzioni_somatiche") or []
            if len(prev_ds) > len(cur_ds if isinstance(cur_ds, list) else []):
                obj["disfunzioni_somatiche"] = prev_ds
        prev_oxe = prev_obj.get("osservazioni_esame")
        cur_oxe = obj.get("osservazioni_esame")
        merged: list = []
        seen: set = set()
        for src in (cur_oxe, prev_oxe):
            items = src if isinstance(src, list) else ([src] if isinstance(src, str) and src.strip() else [])
            for x in items:
                t = str(x or "").strip()
                if not t:
                    continue
                k = re.sub(r"\s+", " ", t.lower())[:120]
                if k in seen:
                    continue
                seen.add(k)
                merged.append(t)
        if merged:
            obj["osservazioni_esame"] = merged
    out["objective"] = obj
    for meta_key in (
        "_soap_pipeline_ec",
        "_soap_lock_ec",
        "_soap_lock_operatore_sintomi",
        "_step1_normalized",
        "_soap_pipeline_ec_step",
        "_trascrizione_riferimento",
    ):
        if meta_key in compiled:
            out[meta_key] = compiled[meta_key]
    out["_soap_pipeline_ec_report"] = report
    if report.get("narrativa_pulito"):
        out["_testo_colloquio_pulito_ec"] = report["narrativa_pulito"]
    return out
