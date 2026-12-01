# -*- coding: utf-8
"""
Builder sezione-per-sezione SOAP (SOAP-BUILD v2).

Applica fonti ammesse per ``ColloquioBuildMode`` prima di enforce/validate.
Non sostituisce ancora ``compila_soap_da_step1`` / Gemini — arricchisce e corregge.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from core.soap_build.classify import ColloquioBuildMode
from core.soap_build.context import SoapBuildContext

logger = logging.getLogger(__name__)


def _ensure_subjective_dict(soap: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(soap)
    sub = out.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
    out["subjective"] = dict(sub)
    return out


def _ensure_objective_dict(soap: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(soap)
    obj = out.get("objective")
    if not isinstance(obj, dict):
        obj = out.get("obiettivo")
    if not isinstance(obj, dict):
        obj = {}
    out["objective"] = dict(obj)
    return out


def build_subjective_referto(
    soap: Dict[str, Any],
    *,
    transcript: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """S da preambolo referto se ``descrizione_sintomi`` vuota o junk (S-REFERTO-01)."""
    out = _ensure_subjective_dict(soap)
    sub = out["subjective"]
    if sub.get("sintomi_riferiti_operatore"):
        return out
    att = str(sub.get("descrizione_sintomi") or "").strip()
    try:
        from core.colloquio_referto_sintomi import (
            arricchisci_motivo_da_referto_operatore,
            estrai_sintomi_attuali_da_referto_operatore,
        )

        lines = estrai_sintomi_attuali_da_referto_operatore(transcript)
        if not att and lines:
            sub["descrizione_sintomi"] = " ".join(lines[:3])
            out["subjective"] = sub
            return out
        if lines or transcript:
            enriched = arricchisci_motivo_da_referto_operatore(
                transcript,
                att,
                step1_parsed=step1_parsed,
            )
            if enriched.strip() and enriched.strip() != att:
                sub["descrizione_sintomi"] = enriched.strip()
                out["subjective"] = sub
    except Exception:
        logger.debug("build_subjective_referto skip", exc_info=True)
    return out


def build_objective_referto(
    soap: Dict[str, Any],
    *,
    transcript: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """O da esiti strumentali RM/gait/carico (MODE-REF-01), non palpazione inventata."""
    from core.soap_build.referto_objective import (
        estrai_esiti_strumentali_referto,
        merge_esiti_strumentali_in_objective,
    )

    out = _ensure_objective_dict(soap)
    esiti = estrai_esiti_strumentali_referto(transcript, step1_parsed)
    if not any(esiti.get(k) for k in ("segni_clinici", "limitazioni_funzionali", "osservazioni_esame")):
        return out
    obj = merge_esiti_strumentali_in_objective(
        out["objective"],
        esiti,
        replace_junk=True,
    )
    out["objective"] = obj
    return out


def build_objective_live(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """O da ``reperti_obiettivi_terapista`` Step 1 (MODE-LIVE-01)."""
    if not isinstance(step1_parsed, dict):
        return soap
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return soap
    rep = [str(x).strip() for x in (estr.get("reperti_obiettivi_terapista") or []) if str(x).strip()]
    if not rep:
        return soap
    try:
        from core.soap_compila_da_step1 import _reperti_to_osservazioni_list, _bullet_list_to_text

        out = _ensure_objective_dict(soap)
        oxe = _reperti_to_osservazioni_list(_bullet_list_to_text(rep))
        if oxe:
            cur = out["objective"].get("osservazioni_esame")
            if not isinstance(cur, list) or not cur:
                out["objective"]["osservazioni_esame"] = oxe[:24]
        return out
    except Exception:
        return soap


def build_plan_from_step1(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """P da ``piano_esplicito`` se plan vuoto (P-01)."""
    if not isinstance(step1_parsed, dict):
        return soap
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return soap
    piano = [str(x).strip() for x in (estr.get("piano_esplicito") or []) if str(x).strip()]
    if not piano:
        return soap
    out = dict(soap)
    plan = out.get("plan")
    if not isinstance(plan, dict):
        plan = {}
    plan = dict(plan)
    rac = plan.get("raccomandazioni_immediate")
    if isinstance(rac, list) and rac:
        return out
    if isinstance(rac, str) and rac.strip():
        return out
    try:
        from core.soap_compila_da_step1 import _piano_righe

        rows = _piano_righe("\n".join(piano))
        if rows:
            plan["raccomandazioni_immediate"] = rows[:12]
            out["plan"] = plan
    except Exception:
        pass
    return out


def bootstrap_step1_referto_if_needed(
    step1_parsed: Optional[Dict[str, Any]],
    transcript: str,
) -> Optional[Dict[str, Any]]:
    """Arricchisce step1 con bootstrap referto quando manca estratto."""
    if not (transcript or "").strip():
        return step1_parsed
    try:
        from core.colloquio_referto_sintomi import (
            bootstrap_estratto_da_referto_operatore,
            sembra_colloquio_referto_integrato,
        )

        if not sembra_colloquio_referto_integrato(transcript):
            return step1_parsed
        base = step1_parsed if isinstance(step1_parsed, dict) else {}
        estr = (base.get("estratto_strutturato") or {}) if isinstance(base.get("estratto_strutturato"), dict) else {}
        if estr.get("_referto_operatore_sintomi") and estr.get("sintomi_attuali"):
            return base
        return bootstrap_estratto_da_referto_operatore(transcript, base or None)
    except Exception:
        return step1_parsed


def apply_section_builders(
    soap: Dict[str, Any],
    *,
    mode: ColloquioBuildMode,
    ctx: SoapBuildContext,
) -> tuple[Dict[str, Any], List[str]]:
    """
    Costruisce/affina sezioni secondo modalità colloquio.

    Ritorna (soap, log regole applicate).
    """
    if not isinstance(soap, dict):
        return soap, []
    applied: List[str] = []
    modalita = "evolutiva" if mode == ColloquioBuildMode.SEDUTA_EVOLUTIVA else "primo"

    if mode == ColloquioBuildMode.COPIA_OPERATORE:
        from core.soap_build.copia_operatore import (
            bootstrap_step1_copia_operatore,
            build_subjective_copia_operatore,
        )

        step1 = bootstrap_step1_copia_operatore(
            ctx.step1_parsed,
            ctx.transcript,
            modalita=modalita,
        )
        ctx.step1_parsed = step1
        applied.append("MODE-COP-01: bootstrap step1 da Copia operatore")
    elif mode == ColloquioBuildMode.RESOCONTO_CLINICO:
        from core.resoconto_clinico import bootstrap_estratto_da_resoconto_clinico

        step1 = bootstrap_estratto_da_resoconto_clinico(
            ctx.transcript,
            ctx.step1_parsed if isinstance(ctx.step1_parsed, dict) else None,
        )
        ctx.step1_parsed = step1
        applied.append("MODE-RC-01: bootstrap step1 da resoconto clinico")
    else:
        step1 = bootstrap_step1_referto_if_needed(ctx.step1_parsed, ctx.transcript)
        if step1 is not ctx.step1_parsed and isinstance(step1, dict):
            ctx.step1_parsed = step1
            applied.append("BUILD-02: bootstrap step1 referto")

    out = dict(soap)
    step1 = ctx.step1_parsed

    if mode == ColloquioBuildMode.COPIA_OPERATORE:
        out = build_subjective_copia_operatore(out, transcript=ctx.transcript)
        applied.append("S-COP-01: subjective da parse Copia (lock operatore)")
        out = build_objective_live(out, step1_parsed=step1)
        if (out.get("objective") or {}).get("osservazioni_esame"):
            applied.append("MODE-COP-02: objective da reperti Copia/Step1")
        out = build_plan_from_step1(out, step1_parsed=step1)
        if (out.get("plan") or {}).get("raccomandazioni_immediate"):
            applied.append("P-COP-01: plan da piano_esplicito Copia")

    elif mode == ColloquioBuildMode.RESOCONTO_CLINICO:
        from core.resoconto_clinico import (
            build_objective_resoconto_clinico,
            build_plan_resoconto_clinico,
            build_subjective_resoconto_clinico,
        )

        override = None
        if isinstance(step1, dict):
            override = step1.get("_profilo_resoconto_clinico")
        out = build_subjective_resoconto_clinico(
            out, transcript=ctx.transcript, profilo_override=override
        )
        applied.append("S-RC-01: subjective da resoconto clinico")
        out = build_objective_resoconto_clinico(out, transcript=ctx.transcript)
        applied.append("MODE-RC-02: objective da resoconto clinico")
        out = build_plan_resoconto_clinico(out, transcript=ctx.transcript)
        out = build_plan_from_step1(out, step1_parsed=step1)
        if out.get("plan"):
            applied.append("P-RC-01: plan da resoconto / piano_esplicito")

    elif mode == ColloquioBuildMode.REFERTO_INTEGRATO:
        out = build_subjective_referto(
            out, transcript=ctx.transcript, step1_parsed=step1
        )
        applied.append("S-REFERTO-01: subjective referto")
        out = build_objective_referto(
            out, transcript=ctx.transcript, step1_parsed=step1
        )
        applied.append("MODE-REF-01: objective esiti strumentali")
        out = build_plan_from_step1(out, step1_parsed=step1)
        if out.get("plan"):
            applied.append("P-01: plan da piano_esplicito step1")

    elif mode in (ColloquioBuildMode.SEDUTA_LIVE, ColloquioBuildMode.SEDUTA_EVOLUTIVA):
        out = build_objective_live(out, step1_parsed=step1)
        if (out.get("objective") or {}).get("osservazioni_esame"):
            applied.append("MODE-LIVE-01: objective da reperti step1")

    elif mode == ColloquioBuildMode.PRIMO_COLLOQUIO:
        out = build_objective_live(out, step1_parsed=step1)

    return out, applied
