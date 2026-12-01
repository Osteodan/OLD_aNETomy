# -*- coding: utf-8 -*-
"""Orchestratore Pipeline B (S): grezzo → prosa LLM (modalità Step4 Smart).

Canone unico: una chiamata libera sul trascritto. Niente extract fatti → compile.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional, Tuple

from core.soap_pipeline_b.nuova_valutazione_lead import (
    align_smart_scheda_quadro,
    extract_evo_context_from_soap,
)
from core.soap_pipeline_b.prosa_da_grezzo import run_prosa_s_da_grezzo

logger = logging.getLogger(__name__)

LlmFn = Callable[[str, str], str]


def run_pipeline_b_subjective(
    grezzo: str,
    *,
    llm_fn: LlmFn,
    evolutiva: bool = False,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
    soap: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Esegue B su S. Ritorna (descrizione_sintomi, report)."""
    return run_prosa_s_da_grezzo(
        grezzo,
        llm_fn=llm_fn,
        evolutiva=evolutiva,
        profilo_percorso=profilo_percorso,
        evo_context=evo_context,
        soap=soap,
    )


def apply_pipeline_b_to_soap(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    llm_fn: LlmFn,
    evolutiva: bool = False,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Scrive ``subjective.descrizione_sintomi`` da prosa-da-grezzo e marca metadati."""
    if not isinstance(soap, dict):
        soap = {}
    ctx = evo_context if isinstance(evo_context, dict) else extract_evo_context_from_soap(soap)
    profilo = profilo_percorso or str(ctx.get("profilo_percorso") or "")
    prosa, report = run_pipeline_b_subjective(
        grezzo,
        llm_fn=llm_fn,
        evolutiva=evolutiva,
        profilo_percorso=profilo,
        evo_context=ctx,
        soap=soap,
    )
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    if not isinstance(sub, dict):
        sub = {}
    if prosa:
        try:
            from core.s_prosa_lock import set_descrizione_sintomi

            set_descrizione_sintomi(
                soap,
                prosa,
                writer="core.soap_pipeline_b",
                force=True,
            )
        except Exception:
            sub["descrizione_sintomi"] = prosa
            soap["subjective"] = sub
        soap["_soap_pipeline_b"] = True
        soap["_soap_pipeline_b_report"] = report
        soap["_soap_lock_operatore_sintomi"] = True
        soap["_s_prose_locked"] = True
        soap.pop("_s_compose_hash", None)
        # Motivo completeness vs grezzo inventory: Pipeline B often keeps only the
        # dominant district. Append missing grezzo-attested domains (append-only
        # when Motivo is already continuous Medical Scribe prosa) — must run
        # AFTER B write because mark_soap_browser_grezzo anti-shrink ran before.
        try:
            from core.soap_browser_path import apply_browser_s_anti_shrink

            as_stats = apply_browser_s_anti_shrink(soap, grezzo)
            report["actions"] = list(report.get("actions") or [])
            if as_stats.get("changed"):
                report["actions"].append("post_b_motivo_domain_append")
                report["post_b_anti_shrink"] = {
                    k: as_stats.get(k)
                    for k in (
                        "domains_added",
                        "rebuilt_from_inventory",
                        "changed",
                    )
                }
                soap["_soap_pipeline_b_motivo_domains_appended"] = True
        except Exception as e:
            logger.debug("post Pipeline B Motivo domain append skip: %s", e)
        try:
            align_smart_scheda_quadro(soap, grezzo=grezzo, evo_context=ctx)
        except Exception:
            pass
    else:
        try:
            from core.soap_pipeline_b.polish_prosa_s import (
                polish_descrizione_sintomi_b,
                strip_oap_dump_from_s,
            )

            cur = str(sub.get("descrizione_sintomi") or "")
            cleaned = polish_descrizione_sintomi_b(strip_oap_dump_from_s(cur))
            if cleaned and cleaned != cur:
                sub["descrizione_sintomi"] = cleaned
                soap["subjective"] = sub
                report["actions"] = list(report.get("actions") or []) + [
                    "strip_oap_dump_fallback"
                ]
        except Exception:
            pass
        soap["_soap_pipeline_b"] = True
        soap["_soap_pipeline_b_report"] = report
        soap["_coverage_need_review"] = True
    return soap
