# -*- coding: utf-8 -*-
"""
Rete di sicurezza O+P dal grezzo (evolutiva / Pipeline B).

Pipeline B owns solo S: qui si riempiono Obiettivo e Piano evidence-gated
senza toccare ``descrizione_sintomi``.

Classic browser_grezzo + Pipeline B: laterality anchor → O loop/dialog/mash
scrub → polish → re-scrub (writers can reinject) → light Plan S-leak drop.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Plan voci that are S-narrative / anamnesi dump, not in-session interventions.
_RX_PLAN_S_LEAK = re.compile(
    r"(?i)\b(?:"
    r"(?:sempre\s+in\s+)?anamnesi\s+riferisce|"
    r"riferisce\s+anche\s+(?:un\s+)?(?:dolore|fastidio|intorpid)|"
    r"il\s+paziente\s+riferisce|"
    r"come\s+motivo\s+di\s+consulto"
    r")\b"
)


def _scrub_o_exam_inplace(out: Dict[str, Any]) -> bool:
    """Surgical O demash / exam / dialog / S→O leak. Returns True if changed."""
    try:
        from core.soap_o_loop_clean import clean_objective_loop_leak

        obj = (
            dict(out.get("objective") or {})
            if isinstance(out.get("objective"), dict)
            else {}
        )
        if obj and clean_objective_loop_leak(obj):
            out["objective"] = obj
            out["_o_exam_scrubbed"] = True
            return True
    except Exception as e:
        logger.debug("o_p_da_grezzo O exam scrub skip: %s", e)
    return False


def _anchor_laterality_o(out: Dict[str, Any], grezzo: str) -> None:
    """
    Anchor DX/SX on O district atoms from grezzo (and S context) before demash.
    Never invents side; resolves ``(lato?)`` only when grezzo attests.
    """
    g = str(grezzo or "").strip()
    if len(g) < 40:
        return
    try:
        from core.lateralita_chiarimenti_anamnesi import eredita_lateralita_in_objective

        obj = (
            dict(out.get("objective") or {})
            if isinstance(out.get("objective"), dict)
            else {}
        )
        if not obj:
            return
        obj2 = eredita_lateralita_in_objective(
            obj,
            soap=out,
            transcript=g,
        )
        if isinstance(obj2, dict) and obj2 is not obj:
            out["objective"] = obj2
            out["_o_laterality_anchored"] = True
        elif isinstance(obj2, dict):
            out["objective"] = obj2
    except Exception as e:
        logger.debug("o_p_da_grezzo laterality anchor skip: %s", e)


def _scrub_plan_s_leak_inplace(out: Dict[str, Any]) -> None:
    """Drop Plan list items that are S/anamnesi narrative leak (not therapies)."""
    plan = out.get("plan")
    if not isinstance(plan, dict):
        return
    plan2 = dict(plan)
    changed = False
    for key in (
        "interventi_in_seduta",
        "raccomandazioni_immediate",
        "monitoraggio_followup",
        "esercizi_autocura",
        "esami_da_prescrivere",
        "suggerimenti_sistema",
    ):
        cur = plan2.get(key)
        if not isinstance(cur, list) or not cur:
            continue
        kept: List[Any] = []
        for x in cur:
            s = str(x or "").strip()
            if not s:
                continue
            if _RX_PLAN_S_LEAK.search(s):
                changed = True
                continue
            # Orphan mid-contraction laterality artifact («all (lato?)'ultimo»)
            if re.search(r"(?i)\b\w+\s*\(lato\?\)['\u2019]", s):
                s2 = re.sub(r"(?i)\s*\(lato\?\)", "", s)
                s2 = re.sub(r"\s{2,}", " ", s2).strip()
                if s2 != s:
                    changed = True
                    s = s2
            kept.append(s if isinstance(x, str) else x)
        if kept != list(cur):
            plan2[key] = kept
            changed = True
    if changed:
        out["plan"] = plan2
        out["_plan_s_leak_scrubbed"] = True


def arricchisci_o_p_da_grezzo(
    soap: Optional[Dict[str, Any]],
    *,
    grezzo: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    primary: bool = False,
) -> Dict[str, Any]:
    """
    Arricchisce O e P dal grezzo (e Step1 se utile). Non riscrive S.

    Pensato per:
    - evolutiva con JSON LLM magro / riparato
    - sync saltato perché Pipeline B locka S
    - classic browser_grezzo + B (PHASED=0): O clean + laterality on path

    ``primary`` is accepted for Path A hybrid call-site compat (dormant when
    PHASED=0). CC enrich behavior is always used; primary only skips Step1
    O/P sync so mashed phase echo is not re-injected.
    """
    out = soap if isinstance(soap, dict) else {}
    g = str(
        grezzo
        or out.get("_trascrizione_riferimento")
        or (step1_parsed or {}).get("_testo_colloquio_grezzo")
        or (step1_parsed or {}).get("testo_colloquio_grezzo")
        or ""
    ).strip()
    if len(g) < 80:
        return out

    # 1) Step1: recovery slot O/P se disponibili (reperti → sync)
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if s1 is not None and not primary:
        try:
            if not str(s1.get("_testo_colloquio_grezzo") or "").strip():
                s1["_testo_colloquio_grezzo"] = g
            from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

            ensure_step1_slot_completeness_inplace(s1, transcript=g)
        except Exception as e:
            logger.debug("o_p_da_grezzo step1 slot skip: %s", e)
        try:
            from core.step1_soap_sync import _sync_objective_da_step1, _sync_plan_da_step1

            obj = (
                dict(out.get("objective") or {})
                if isinstance(out.get("objective"), dict)
                else {}
            )
            _sync_objective_da_step1(obj, s1)
            out["objective"] = obj
            plan = (
                dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
            )
            _sync_plan_da_step1(plan, s1)
            out["plan"] = plan
        except Exception as e:
            logger.debug("o_p_da_grezzo sync step1 skip: %s", e)

    # 2) O diretto dal grezzo se ancora vuota/thin (dopo scrub placeholder LLM)
    try:
        from core.assessment_da_codici import scrub_objective_placeholders
        from core.objective_da_grezzo import arricchisci_objective_da_grezzo

        scrubbed = scrub_objective_placeholders({"objective": out.get("objective") or {}})
        obj = (
            dict(scrubbed.get("objective") or {})
            if isinstance(scrubbed.get("objective"), dict)
            else {}
        )
        # Classic (primary=False): merge additive if thin. Path-A primary: replace.
        arricchisci_objective_da_grezzo(
            obj,
            grezzo=g,
            merge=not primary,
            solo_se_vuoto=not primary,
        )
        out["objective"] = obj
    except Exception as e:
        logger.debug("o_p_da_grezzo objective skip: %s", e)

    # 2a) Laterality before demash — keep DX/SX atoms anchored
    _anchor_laterality_o(out, g)
    # 2a2) Grezzo DX/SX/bilaterale checklist gap-fill (Motivo #76 analogue for O)
    try:
        from core.o_laterality_checklist import gap_fill_o_laterality_da_grezzo

        gap_fill_o_laterality_da_grezzo(out, g)
    except Exception as e:
        logger.debug("o_p_da_grezzo laterality checklist gap-fill skip: %s", e)

    # 2b) O scrub before polish (mash / exam / dialog / S→O)
    _scrub_o_exam_inplace(out)

    # 2c) Dedup / scrub dialogo O (repair, mai reject)
    # Under primary Path A: consolidate can re-seed Manovra/stendi — skip when
    # primary; classic path always consolidates then re-scrubs.
    if not primary:
        try:
            from core.soap_output_polish import consolidate_objective_sections

            consolidate_objective_sections(out)
        except Exception as e:
            logger.debug("o_p_da_grezzo polish O skip: %s", e)
        # Re-scrub after polish (writers can reinject foreign mash)
        _scrub_o_exam_inplace(out)
        _anchor_laterality_o(out, g)
        try:
            from core.o_laterality_checklist import gap_fill_o_laterality_da_grezzo

            gap_fill_o_laterality_da_grezzo(out, g)
        except Exception as e:
            logger.debug("o_p_da_grezzo post-polish laterality gap-fill skip: %s", e)
    else:
        # Primary: surgical scrub only (already done); one more after enrich
        _scrub_o_exam_inplace(out)
        _anchor_laterality_o(out, g)
        try:
            from core.o_laterality_checklist import gap_fill_o_laterality_da_grezzo

            gap_fill_o_laterality_da_grezzo(out, g)
        except Exception as e:
            logger.debug("o_p_da_grezzo primary laterality gap-fill skip: %s", e)

    # 3) P da grezzo.
    # Primary: plan_da_grezzo only — skip normalizza_plan_trattamento, which
    # re-injects inventiva via migliora_interventi_in_seduta (851 stretching).
    try:
        from core.plan_da_grezzo import arricchisci_plan_da_grezzo

        plan = dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
        arricchisci_plan_da_grezzo(plan, grezzo=g, merge=not primary)
        out["plan"] = plan
    except Exception as e:
        logger.debug("o_p_da_grezzo plan_da_grezzo skip: %s", e)

    if not primary:
        try:
            from core.plan_trattamento import normalizza_plan_trattamento

            plan = (
                dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
            )
            out["plan"] = normalizza_plan_trattamento(plan, trascrizione=g)
        except Exception as e:
            logger.debug("o_p_da_grezzo plan normalize skip: %s", e)
    else:
        # Light documented-only filter; no inventiva inject.
        try:
            from core.plan_interventi_richness import filtra_interventi_ammissibili

            plan = (
                dict(out.get("plan") or {}) if isinstance(out.get("plan"), dict) else {}
            )
            for key in ("interventi_in_seduta", "raccomandazioni_immediate"):
                cur = plan.get(key)
                if isinstance(cur, list) and cur:
                    plan[key] = filtra_interventi_ammissibili(cur, trascrizione=g)
            _rx_ind = re.compile(
                r"(?i)^\s*(?:stretching|mobilizzazione|manipolazione|eserciz\w*)"
                r"\s+indicato\s+in\s+seduta\.?\s*$"
            )
            g_low = g.lower()
            grezzo_nega_stretch = bool(
                re.search(
                    r"(?i)(?:neppure|niente|non|evitare|non\s+[eè]\s+il\s+momento)"
                    r".{0,40}stretching",
                    g_low,
                )
            )
            for key in (
                "interventi_in_seduta",
                "raccomandazioni_immediate",
                "esercizi_autocura",
            ):
                cur = plan.get(key)
                if isinstance(cur, list) and cur:
                    kept = []
                    for x in cur:
                        xs = str(x or "").strip()
                        if _rx_ind.match(xs) and (
                            grezzo_nega_stretch or "stretching" in xs.lower()
                        ):
                            continue
                        kept.append(x)
                    plan[key] = kept
            # Primary rewrite: drop phase-mash system inventiva not grezzo-owned.
            plan["suggerimenti_sistema"] = []
            out["plan"] = plan
        except Exception as e:
            logger.debug("o_p_da_grezzo primary plan filter skip: %s", e)

    # 3b) Cheap Plan S-leak drop (anamnesi riferisce… in interventi)
    _scrub_plan_s_leak_inplace(out)

    out["_o_p_arricchito_grezzo"] = True
    if primary:
        out["_o_p_primary_da_grezzo"] = True
    out["_trascrizione_riferimento"] = g[:200000]
    return out
