# -*- coding: utf-8 -*-
"""Seed SOAP completo da Step 1 (prima della differenziazione per profilo).

Step 1 deve popolare S/O/A/P in modo denso e preciso; il profilo clinico
differenzia **dopo**, non al posto dell'estrazione.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Ispirato alla prosa referto della versione aNETomy monolitica (Gemini full SOAP).
STEP1_SOAP_SEED_PROMPT_BLOCK = """
16. **SEED SOAP (stile monolitico aNETomy — obbligatorio se c'è materiale O/P):**
   Step 1 è la **fonte completa** delle sezioni SOAP. Popola `estratto_strutturato` e `soap_seed`.
   La differenziazione per profilo avviene **a valle**.

   **Prosa referto:** italiano clinico; vietato dump ASR e meta-frasi («Contesto già in anamnesi…»).

   **Copertura:**
   - **S** — array sintomi/anamnesi/farmaci/esami/fattori completi (clausole cliniche).
   - **O** — `reperti_obiettivi_terapista` + seed objective (osservazioni_esame / segni_clinici / limitazioni).
   - **A** — CMR + categorizzazione_sintomi in seed se deducibile.
   - **P** — `piano_esplicito` + seed plan (solo esplicito).
"""


_RX_LIM_FUNZ = re.compile(
    r"(?i)\b(?:"
    r"rom|range\s+of\s+motion|mobilit[aà]|limitazione\s+funzionale|"
    r"test\s+(?:di\s+)?(?:las[eè]gue|thomas|faber|spurling|slump|ober)|"
    r"flessione|estensione|rotazione|inclinazione|abduzione|adduzione|"
    r"stabilit[aà]|propriocett|equilibrio|deambulazione|andatura|"
    r"forza\s+muscolare|deficit\s+di\s+forza"
    r")\b"
)
_RX_SEGNI = re.compile(
    r"(?i)\b(?:"
    r"postura|ispezione|atteggiamento|scoliosi|cifosi|iperlordosi|"
    r"asimmetr|compenso|pattern\s+respirator|respiro|"
    r"edema|eritema|cicatrice|trofismo"
    r")\b"
)
_RX_PALP = re.compile(
    r"(?i)\b(?:"
    r"palpaz|dolorabilit|tensione|trigger|tart|ipertono|ipotono|"
    r"contrattura|barrage|barr[eè]|rigidit[aà]\s+(?:del|della|dei|delle)|"
    r"punto\s+dolente|evocabil"
    r")\b"
)


def _as_lines(value: Any, *, max_items: int = 20) -> List[str]:
    if isinstance(value, str):
        items = [ln.strip(" \t-*•").strip() for ln in value.replace("\r\n", "\n").split("\n")]
        items = [x for x in items if x]
    elif isinstance(value, list):
        items = [str(x).strip() for x in value if str(x or "").strip()]
    else:
        return []
    out: List[str] = []
    seen: set[str] = set()
    for t in items:
        key = " ".join(t.lower().split())
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(t)
        if len(out) >= max_items:
            break
    return out


def classifica_reperti_per_objective(
    reperti: Any,
) -> Dict[str, Any]:
    """Smista reperti Step 1 in osservazioni / segni / limitazioni."""
    lines = _as_lines(reperti, max_items=24)
    oxe: List[str] = []
    lim: List[str] = []
    segni: List[str] = []
    for ln in lines:
        if _RX_SEGNI.search(ln) and not _RX_PALP.search(ln):
            segni.append(ln)
        elif _RX_LIM_FUNZ.search(ln) and not _RX_PALP.search(ln):
            lim.append(ln)
        else:
            oxe.append(ln)
    # Se tutto finisce in oxe ma ci sono ROM/test misti, recupera limitazioni
    if not lim:
        for ln in lines:
            if _RX_LIM_FUNZ.search(ln):
                lim.append(ln)
    return {
        "osservazioni_esame": oxe or lines,
        "limitazioni_funzionali": lim,
        "segni_clinici": "; ".join(segni) if segni else "",
    }


def _normalize_soap_seed(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, Any] = {}
    obj = raw.get("objective")
    if isinstance(obj, dict):
        o: Dict[str, Any] = {}
        if obj.get("segni_clinici") not in (None, ""):
            o["segni_clinici"] = str(obj.get("segni_clinici") or "").strip()
        lim = obj.get("limitazioni_funzionali")
        if lim not in (None, "", []):
            o["limitazioni_funzionali"] = (
                _as_lines(lim) if not isinstance(lim, str) else lim.strip()
            )
        oxe = obj.get("osservazioni_esame")
        if oxe not in (None, "", []):
            o["osservazioni_esame"] = _as_lines(oxe)
        if o:
            out["objective"] = o
    plan = raw.get("plan")
    if isinstance(plan, dict):
        p: Dict[str, Any] = {}
        for k in (
            "interventi_in_seduta",
            "esercizi_autocura",
            "esami_da_prescrivere",
            "raccomandazioni_immediate",
        ):
            if plan.get(k) not in (None, "", []):
                p[k] = _as_lines(plan.get(k), max_items=12)
        for k in ("monitoraggio_followup", "monitoraggio"):
            if isinstance(plan.get(k), str) and plan.get(k).strip():
                p[k] = plan.get(k).strip()
        if p:
            out["plan"] = p
    ass = raw.get("assessment")
    if isinstance(ass, dict):
        cat = ass.get("categorizzazione_sintomi")
        a: Dict[str, Any] = {}
        if isinstance(cat, dict):
            a["categorizzazione_sintomi"] = {
                "risolti": _as_lines(cat.get("risolti"), max_items=10),
                "persistenti": _as_lines(cat.get("persistenti"), max_items=10),
                "nuovi": _as_lines(cat.get("nuovi"), max_items=10),
            }
        if a:
            out["assessment"] = a
    return out


def extract_soap_seed_from_step1(step1_parsed: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Unisce `soap_seed` LLM + classificazione automatica dai reperti."""
    if not isinstance(step1_parsed, dict):
        return {}
    seed = _normalize_soap_seed(step1_parsed.get("soap_seed"))
    estr = step1_parsed.get("estratto_strutturato")
    reperti = None
    piano = None
    if isinstance(estr, dict):
        reperti = estr.get("reperti_obiettivi_terapista")
        piano = estr.get("piano_esplicito")

    classified = classifica_reperti_per_objective(reperti)
    obj = dict(seed.get("objective") or {})
    if not obj.get("osservazioni_esame"):
        obj["osservazioni_esame"] = classified["osservazioni_esame"]
    if not obj.get("limitazioni_funzionali"):
        obj["limitazioni_funzionali"] = classified["limitazioni_funzionali"]
    if not obj.get("segni_clinici"):
        obj["segni_clinici"] = classified["segni_clinici"]
    if obj:
        seed["objective"] = obj

    plan = dict(seed.get("plan") or {})
    if piano:
        lines = _as_lines(piano, max_items=12)
        interventi: List[str] = list(plan.get("interventi_in_seduta") or [])
        esercizi: List[str] = list(plan.get("esercizi_autocura") or [])
        follow: List[str] = []
        if isinstance(plan.get("monitoraggio_followup"), str) and plan.get("monitoraggio_followup").strip():
            follow = [plan["monitoraggio_followup"].strip()]
        esami: List[str] = list(plan.get("esami_da_prescrivere") or [])
        for ln in lines:
            low = ln.lower()
            if any(ln == x for x in interventi + esercizi + esami + follow):
                continue
            if re.search(r"(?i)\b(?:esercizio|stretch|autocura|domiciliar|homework)\b", ln):
                esercizi.append(ln)
            elif re.search(r"(?i)\b(?:rm|tac|rx|ecografia|esame|prescriv)\b", ln):
                esami.append(ln)
            elif re.search(r"(?i)\b(?:follow|controllo|sedut|ritorno|rivalut)\b", ln):
                follow.append(ln)
            elif not plan.get("interventi_in_seduta"):
                interventi.append(ln)
        if interventi and not plan.get("interventi_in_seduta"):
            plan["interventi_in_seduta"] = interventi
        if esercizi:
            plan["esercizi_autocura"] = esercizi
        if esami:
            plan["esami_da_prescrivere"] = esami
        if follow and not plan.get("monitoraggio_followup"):
            plan["monitoraggio_followup"] = "; ".join(follow)
        if lines and not plan.get("raccomandazioni_immediate"):
            plan["raccomandazioni_immediate"] = lines
    if plan:
        seed["plan"] = plan
    return seed


def applica_soap_seed_a_soap(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Arricchisce SOAP compilata con seed O/A/P da Step 1 (senza svuotare campi pieni)."""
    if not isinstance(soap, dict):
        return soap
    seed = extract_soap_seed_from_step1(step1_parsed)
    if not seed:
        return soap

    out = dict(soap)
    sobj = seed.get("objective") or {}
    if isinstance(sobj, dict):
        obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
        obj = dict(obj or {})
        oxe = sobj.get("osservazioni_esame")
        if oxe and not obj.get("osservazioni_esame"):
            obj["osservazioni_esame"] = oxe
        lim = sobj.get("limitazioni_funzionali")
        if lim and not obj.get("limitazioni_funzionali"):
            obj["limitazioni_funzionali"] = lim
        segni = sobj.get("segni_clinici")
        if segni and not str(obj.get("segni_clinici") or "").strip():
            obj["segni_clinici"] = segni
        out["objective"] = obj

    splan = seed.get("plan") or {}
    if isinstance(splan, dict):
        plan = out.get("plan") if isinstance(out.get("plan"), dict) else {}
        plan = dict(plan or {})
        for k, v in splan.items():
            if v in (None, "", []):
                continue
            cur = plan.get(k)
            if cur in (None, "", []):
                plan[k] = v
            elif k == "raccomandazioni_immediate" and isinstance(v, list):
                # merge non distruttivo
                existing = _as_lines(cur, max_items=20)
                merged = existing[:]
                for x in v:
                    if x not in merged:
                        merged.append(x)
                plan[k] = merged[:16]
        if plan.get("monitoraggio_followup") and not str(plan.get("monitoraggio") or "").strip():
            plan["monitoraggio"] = plan["monitoraggio_followup"]
        if plan.get("esami_da_prescrivere") and not plan.get("esami_consigliati"):
            plan["esami_consigliati"] = plan["esami_da_prescrivere"]
        # Fase A Plan P: non promuovere esercizi_autocura → terapie_prescritte.
        out["plan"] = plan

    sass = seed.get("assessment") or {}
    if isinstance(sass, dict):
        ass = out.get("assessment") if isinstance(out.get("assessment"), dict) else {}
        ass = dict(ass or {})
        cat = sass.get("categorizzazione_sintomi")
        cur_cat = ass.get("categorizzazione_sintomi")
        empty_cat = (
            not isinstance(cur_cat, dict)
            or not any(_as_lines(cur_cat.get(k)) for k in ("risolti", "persistenti", "nuovi"))
        )
        if isinstance(cat, dict) and empty_cat:
            ass["categorizzazione_sintomi"] = cat
        out["assessment"] = ass

    return out
