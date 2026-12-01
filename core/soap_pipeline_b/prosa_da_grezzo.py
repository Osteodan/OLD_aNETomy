# -*- coding: utf-8 -*-
"""
S da grezzo — stessa modalità dello Step 4 Smart: un LLM libero, schema minimo.

Niente catena fatti atomici → compile. Una sola chiamata sul trascritto.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Callable, Dict, Optional, Tuple

from core.soap_pipeline_b.nuova_valutazione_lead import (
    apply_nuova_valutazione_lead_gate,
    apply_nuova_valutazione_s_enrichment,
    format_evo_context_prompt_block,
)

logger = logging.getLogger(__name__)

LlmFn = Callable[[str, str], str]

SYSTEM = (
    "Sei un clinico osteopata/fisioterapista senior. "
    "Scrivi prosa clinica italiana chiara. Non inventi. "
    "Non citi dialogo grezzo né tag speaker."
)


def _inventory_domains_prompt_block(grezzo: str) -> str:
    """Deterministic grezzo domain checklist for Pipeline B Motivo (no colloquio hacks)."""
    try:
        from core.s_clinical_inventory import (
            inventario_domini_sintomatici,
            lato_dominio_unilaterale_da_grezzo,
        )

        doms = sorted(
            d
            for d in (inventario_domini_sintomatici(grezzo) or [])
            if d and d != "attivita"
        )
    except Exception:
        return ""
    if not doms:
        return ""
    labels = []
    for d in doms[:12]:
        lab = str(d)
        try:
            lato = lato_dominio_unilaterale_da_grezzo(grezzo, d, window=80) or ""
            if lato:
                lab = f"{d} {lato}"
        except Exception:
            pass
        labels.append(lab)
    joined = ", ".join(labels)
    return (
        "\nChecklist distretti sintomatici attestati nel trascritto "
        "(coprili tutti in prosa fluida se rilevanti per OGGI; non omettere; "
        f"non inventare oltre al transcript): {joined}.\n"
    )


def build_prosa_s_prompt(
    grezzo: str,
    *,
    evolutiva: bool = False,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
) -> str:
    body = str(grezzo or "").strip()
    if len(body) > 28000:
        body = body[:28000] + "\n[…troncato…]"
    evo = ""
    if evolutiva:
        evo = (
            "\nContesto: seduta evolutiva (paziente già in cura). Nella prosa includi "
            "miglioramento / peggioramento / invariato / novità solo se detto o "
            "chiaramente ricavabile dal trascritto di questa seduta. Non inventare VAS assenti.\n"
        )
        evo += format_evo_context_prompt_block(
            profilo_percorso=profilo_percorso,
            evo_context=evo_context,
        )
    inventory = _inventory_domains_prompt_block(grezzo)
    return f"""Dal trascritto del colloquio (ASR) scrivi il campo SOAP «descrizione_sintomi»:
sintomi e motivo di consulto riferiti dal PAZIENTE, in prosa fluida (2–6 frasi collegate).

Istruzioni (poche):
1) Completo: includi i sintomi/distretti rilevanti di OGGI (non solo il primo / dominante).
2) Apri sul problema attuale. Traumi/incidenti/interventi solo storici non vanno nel lead
   (restano in anamnesi) salvo il paziente li colleghi esplicitamente al motivo di oggi.
3) Niente etichette tipo «Cervicale:» / «Ginocchio:». Niente dump OBIETTIVO/ASSESSMENT/PLAN.
4) Niente inventare sedi, durate, VAS o diagnosi non dette.
5) Frasi complete, italiano clinico naturale (come un riassunto Smart / referto).
{inventory}{evo}
Output SOLO JSON valido:
{{ "descrizione_sintomi": "..." }}

TRASCRITTO:
\"\"\"
{body}
\"\"\"
"""


def parse_prosa_s_response(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    if not text.startswith("{") and not text.startswith("["):
        m = re.search(r"(\{[\s\S]*\})", text)
        if m:
            text = m.group(1)
    try:
        data = json.loads(text)
    except Exception:
        try:
            from json_repair import repair_json

            data = json.loads(repair_json(text))
        except Exception:
            data = None
    if isinstance(data, dict):
        s = data.get("descrizione_sintomi") or data.get("prosa") or data.get("quadro_clinico") or ""
        return str(s).strip()
    if len(text) > 60 and not text.startswith("{"):
        return text.strip()
    return ""


def run_prosa_s_da_grezzo(
    grezzo: str,
    *,
    llm_fn: LlmFn,
    evolutiva: bool = False,
    profilo_percorso: str = "",
    evo_context: Optional[Dict[str, Any]] = None,
    soap: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Dict[str, Any]]:
    """Una chiamata LLM stile Step4. Ritorna (prosa, report)."""
    report: Dict[str, Any] = {
        "ok": False,
        "pipeline": "B",
        "mode": "prosa_da_grezzo",
        "actions": [],
    }
    g = str(grezzo or "").strip()
    if len(g) < 60:
        report["error"] = "grezzo_troppo_corto"
        return "", report
    try:
        from core.soap_pipeline_b.grezzo_source import is_step1_scaffolding

        if is_step1_scaffolding(g):
            report["error"] = "grezzo_scaffolding_only"
            return "", report
    except Exception:
        pass

    try:
        raw = llm_fn(
            SYSTEM,
            build_prosa_s_prompt(
                g,
                evolutiva=evolutiva,
                profilo_percorso=profilo_percorso,
                evo_context=evo_context,
            ),
        )
    except Exception as e:
        logger.warning("prosa_da_grezzo llm fail: %s", e)
        report["error"] = f"llm_fail:{e}"
        return "", report

    report["actions"].append("llm_ok")
    report["raw_len"] = len(raw or "")
    prosa = parse_prosa_s_response(raw)
    try:
        from core.soap_pipeline_b.polish_prosa_s import polish_descrizione_sintomi_b

        prosa = polish_descrizione_sintomi_b(prosa)
    except Exception:
        pass

    if len(prosa) < 40:
        report["error"] = "prosa_troppo_corta"
        report["raw_head"] = (raw or "")[:200]
        return "", report

    try:
        prosa, gate_rep = apply_nuova_valutazione_lead_gate(
            prosa,
            soap=soap,
            profilo_percorso=profilo_percorso,
            evo_context=evo_context,
            grezzo=g,
        )
        if gate_rep.get("applied"):
            report["actions"].append(str(gate_rep.get("action") or "nuova_valutazione_lead"))
            report["nuova_valutazione_lead_gate"] = gate_rep
    except Exception as e:
        logger.debug("nuova_valutazione_lead_gate skip: %s", e)

    try:
        prosa, enrich_rep = apply_nuova_valutazione_s_enrichment(
            prosa,
            soap=soap,
            profilo_percorso=profilo_percorso,
            evo_context=evo_context,
            grezzo=g,
        )
        if enrich_rep.get("applied"):
            report["actions"].append(str(enrich_rep.get("action") or "nuova_valutazione_s_enrich"))
            report["nuova_valutazione_s_enrich"] = enrich_rep
    except Exception as e:
        logger.debug("nuova_valutazione_s_enrich skip: %s", e)

    # Gate minimo (dump/troncatura), niente stile
    try:
        from core.soap_pipeline_b.lint import lint_descrizione_sintomi

        ok, errs = lint_descrizione_sintomi(prosa)
        if not ok:
            report["lint_errors"] = errs
            # Soft: accetta comunque se non è dump ASR
            if "dump_asr_o_dialogo" in errs or "is_dump_asr" in errs:
                report["error"] = "lint_dump"
                return "", report
            report["actions"].append("lint_soft_pass")
    except Exception:
        pass

    report["ok"] = True
    report["actions"].append("prosa_ok")
    report["fatti_n"] = 0  # compat log legacy
    return prosa, report
