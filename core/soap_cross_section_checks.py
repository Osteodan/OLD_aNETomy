# -*- coding: utf-8 -*-
"""
Cross-referencing leggero tra S (soggettivo) e O/P: termini del racconto paziente
che richiedono eco tecnica in obiettivo o piano.
"""
from __future__ import annotations

import json
import re
from typing import Any, List, Tuple

# (regex su testo S normalizzato, messaggio se manca eco in O+P)
_TRIGGERS: List[Tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"\bspinta\s+(?:sul\s+)?tallone\b", re.IGNORECASE),
        "Nel **Soggettivo** compare «spinta sul tallone»: verifica di avere in **Obiettivo** "
        "l’esito della manovra / test corrispondente (carico tallone, thrust, baricentro).",
    ),
    (
        re.compile(r"\bzaino\b|\bcarico\b.*\bzaino\b|\bzaino\b.*\bcarico\b", re.IGNORECASE),
        "Nel **Soggettivo** è citato **carico zaino** / zaino: in **Obiettivo** o **Piano** "
        "specifica la **manovra di carico** (volume, durata, istruzione data in seduta) se applicabile.",
    ),
    (
        re.compile(r"\bcorsa\b|\bcorrere\b|\bstacco\b", re.IGNORECASE),
        "È citata **attività dinamica** (corsa/stacco): verifica ROM o test funzionali coerenti in **Obiettivo**.",
    ),
    (
        re.compile(r"\bvasto\b|\blocale\b|\bginnasio\b|\bpalestra\b", re.IGNORECASE),
        "Contesto **sportivo/locale**: assicurati che **Obiettivo** rifletta test per quel contesto se rilevante.",
    ),
]


def _subjective_blob(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective")
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except (json.JSONDecodeError, TypeError):
            return sub if sub else ""
    if not isinstance(sub, dict):
        return ""
    chunks = []
    for k in ("descrizione_sintomi", "storia_clinica", "fattori_aggravanti"):
        v = sub.get(k)
        if isinstance(v, str) and v.strip():
            chunks.append(v)
        elif isinstance(v, list):
            chunks.extend(str(x) for x in v if str(x).strip())
    return " \n ".join(chunks)


def _objective_plan_blob(soap: Any) -> str:
    if not isinstance(soap, dict):
        return ""
    chunks: List[str] = []
    obj = soap.get("objective")
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except (json.JSONDecodeError, TypeError):
            chunks.append(obj or "")
            obj = None
    if isinstance(obj, dict):
        for k in ("segni_clinici", "limitazioni_funzionali"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                chunks.append(v)
        oe = obj.get("osservazioni_esame")
        if isinstance(oe, list):
            chunks.extend(str(x) for x in oe if str(x).strip())
    plan = soap.get("plan")
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except (json.JSONDecodeError, TypeError):
            chunks.append(plan or "")
            plan = None
    if isinstance(plan, dict):
        for k in ("raccomandazioni_immediate", "esami_consigliati", "monitoraggio"):
            v = plan.get(k)
            if isinstance(v, list):
                chunks.extend(str(x) for x in v if str(x).strip())
            elif isinstance(v, str) and v.strip():
                chunks.append(v)
        strat = plan.get("esami_stratificati")
        if isinstance(strat, list):
            for row in strat:
                if isinstance(row, dict) and row.get("voce"):
                    chunks.append(str(row["voce"]))
    return " \n ".join(chunks).lower()


def collect_so_cross_reference_warnings(soap: Any) -> List[str]:
    """
    Avvisi qualitativi se termini chiave compaiono in S senza eco ragionevole in O/P.
    Euristica: sotto-stringhe corrispondenti (es. «tallone» dopo trigger tallone).
    """
    s_text = _subjective_blob(soap)
    if not s_text.strip():
        return []
    op_low = _objective_plan_blob(soap)
    out: List[str] = []
    seen: set[str] = set()
    for pat, msg in _TRIGGERS:
        if not pat.search(s_text):
            continue
        # Eco minima: keyword correlate in O+P
        m = pat.search(s_text)
        fragment = (m.group(0) if m else "").lower()
        keywords = []
        if "tallone" in fragment:
            keywords.extend(["tallone", "calcagno", "carico"])
        if "zaino" in s_text.lower() or "carico" in s_text.lower():
            keywords.extend(["zaino", "carico", "peso", "kg"])
        if not keywords:
            keywords = [fragment.split()[0]] if fragment else []
        if keywords and any(k in op_low for k in keywords if len(k) > 2):
            continue
        if msg not in seen:
            seen.add(msg)
            out.append(msg)
    return out
