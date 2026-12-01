# -*- coding: utf-8 -*-
"""Blocchi di contesto per prompt analisi (anamnesi persistente, anchor Objective seduta precedente)."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional


def formatta_blocco_core_anamnesi_master(master: Optional[Dict[str, Any]]) -> str:
    """Blocco prompt: repository paziente — integra `storia_clinica` (anamnesi remota), non la sostituisce."""
    if not master or not isinstance(master.get("voci"), list):
        return ""
    try:
        from core.anamnesi_master_core import _sembra_trascrizione_asr_o_dialogo
    except Exception:
        def _sembra_trascrizione_asr_o_dialogo(_x: str) -> bool:  # type: ignore
            return False

    lines = []
    for v in master["voci"][:140]:
        if isinstance(v, dict):
            t = str(v.get("t") or "").strip()
            if len(t) >= 8 and not _sembra_trascrizione_asr_o_dialogo(t):
                lines.append(f"- {t}")
    try:
        from core.lateralita_chiarimenti_anamnesi import conferme_lateralita_per_prompt

        for t in conferme_lateralita_per_prompt(master):
            if t and t not in {x.lstrip("- ").strip() for x in lines}:
                lines.append(f"- {t} [lateralità confermata operatore]")
    except Exception:
        pass
    if not lines:
        return ""
    body = "\n".join(lines)
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**CORE ANAMNESI — repository paziente (riferimento strutturato)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Le righe seguenti sono **fatti anamnestici longitudinali** già registrati. "
        "**`subjective.storia_clinica`** è l’**anamnesi patologica remota** in prosa clinica: **preserva** il pregresso "
        "(patologie, traumi, interventi, comorbidità, terapie croniche) — da lì il sistema ricava i **codici ICD di baseline**. "
        "Su interventi e patologie di sede **mantieni/riporta la lateralità** se nota o sicuramente inferibile. "
        "Il repository **integra** in coda / come riferimento; **non** usarlo come scusa per svuotare `storia_clinica` "
        "né ridurla a «commento breve». **Vietato** sintomi odierni / motivo di consulto di oggi (→ `descrizione_sintomi`). "
        "Allinea **`assessment.problemi_clinici`** / codici al pregresso come da regole SOAP.\n\n"
        f"{body}\n\n"
        "**Fine CORE ANAMNESI.**\n\n"
    )


def formatta_blocco_anamnesi_persistente(testo: Optional[str]) -> str:
    """Testo operatore per Subjective.storia — istruzioni esplicite nel prompt."""
    t = (testo or "").strip()
    if not t:
        return ""
    if len(t) > 12000:
        t = t[:12000] + "\n…[troncato per limite prompt]…"
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**QUADRO ANAGRAFICO PERSISTENTE (approvato dall'operatore — NON ignorare)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Questo testo è **già** parte del corredo anamnestico curato. "
        "In **`storia_clinica`** mantieni l’**anamnesi patologica remota** (pregresso stabile) in prosa clinica: "
        "**preserva** i fatti noti, **aggiungi** solo novità/correzioni emerse oggi, **evita** duplicati verbosi con il repository. "
        "**Non contraddire** salvo correzione esplicita oggi. **Vietato** spostare qui i sintomi odierni (→ `descrizione_sintomi`).\n\n"
        f"{t}\n\n"
        "**Fine quadro persistente.**\n\n"
    )


def serializza_objective_anchor_da_analisi(analisi_prev: Optional[Dict[str, Any]]) -> str:
    """
    Estrae da ultima analisi precedente un promemoria compatto dell'Obiettivo (non è prescrizione:
    serve continuità terminologica / confronto).
    """
    if not analisi_prev or not isinstance(analisi_prev, dict):
        return ""
    soap = analisi_prev.get("analisi_soap") or analisi_prev.get("soap_analysis")
    if isinstance(soap, str):
        try:
            soap = json.loads(soap)
        except (json.JSONDecodeError, TypeError):
            soap = {}
    if not isinstance(soap, dict):
        return ""
    obj = soap.get("objective") or soap.get("obiettivo")
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except (json.JSONDecodeError, TypeError):
            obj = {}
    if not isinstance(obj, dict):
        return ""
    pezzi = []
    lf = (obj.get("limitazioni_funzionali") or "").strip()
    if lf:
        pezzi.append(lf[:400])
    sc = (obj.get("segni_clinici") or "").strip()
    if sc:
        pezzi.append(sc[:650])
    oe = obj.get("osservazioni_esame") or []
    if isinstance(oe, list):
        for x in oe[:5]:
            if isinstance(x, str) and x.strip():
                pezzi.append("- " + x.strip()[:220])
    if not pezzi:
        return ""
    body = "\n".join(pezzi)
    if len(body) > 2500:
        body = body[:2500] + "\n…"
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**RIFERIMENTO OBJECTIVE — ULTIMA ANALISI SALVATA (seduta precedente, sintesi)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Usa questo blocco solo per **continuità** e confronto con il **nuovo esame** odierno. "
        "**Non** copiare nella nuova SOAP se il transcript non supporta reperti analoghi; "
        "**aggiorna** in base a ciò che è detto **oggi** in seduta.\n\n"
        f"{body}\n\n"
        "**Fine riferimento Objective precedente.**\n\n"
    )
