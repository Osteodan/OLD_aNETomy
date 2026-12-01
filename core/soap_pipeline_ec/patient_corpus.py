# -*- coding: utf-8 -*-
"""Corpus paziente-only per red flag e controlli keyword (no terapista/grezzo intero)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_TERAPISTA = re.compile(
    r"(?i)\b("
    r"terapist\w*|fisioterap\w*|osteopat\w*|dottor\w*|"
    r"proviamo|devi\s+|obiettivo\s*:|in\s+seduta\s+(?:le|ti)|"
    r"manovr\w+|palp\w+\s+(?:qui|lì)|come\s+vede|noi\s+dobbiamo"
    r")\b"
)
_RX_PAZIENTE = re.compile(
    r"(?i)\b("
    r"paziente|riferisce|lamenta|segnala|mi\s+fa\s+male|"
    r"ho\s+(?:mal|dolore|fastidio)|non\s+riesco"
    r")\b"
)


def _lines_from_grezzo(grezzo: str) -> List[str]:
    raw = str(grezzo or "").replace("\r\n", "\n")
    parts = re.split(r"\n+|(?<=[.!?;])\s+", raw)
    return [p.strip() for p in parts if p and len(p.strip()) >= 8]


_RX_APR = re.compile(
    r"(?i)\b("
    r"anamnesi\s+patolog|antecedent|storia\s+clinica|in\s+adolescenz|"
    r"età\s+minorenne|a\s+17\s+anni|a\s+circa\s+60|pregress[oa]|"
    r"commozione\s+cerebr|frattura/spaccatura|distacco\s+epifis|"
    r"intervento/protesi|lesione\s+polso|scafoide|incidente\s+(?:in\s+moto|automobil)|"
    r"trauma\s+cranio|coxartros|cardioaspirina|terapia\s+farmacologica\s+per\s+pressione"
    r")\b"
)


def _is_apr_context(window: str) -> bool:
    return bool(_RX_APR.search(str(window or "")))


def _grezzo_paziente_heuristic(grezzo: str) -> str:
    """Fallback: righe senza marker terapista o con marker paziente; esclude APR."""
    kept: List[str] = []
    for ln in _lines_from_grezzo(grezzo):
        if _RX_TERAPISTA.search(ln) and not _RX_PAZIENTE.search(ln):
            continue
        if _is_apr_context(ln):
            continue
        kept.append(ln)
    return "\n".join(kept)


def build_patient_corpus_for_red_flags(
    grezzo: str = "",
    *,
    normalized: Optional[Dict[str, Any]] = None,
    include_timeline: bool = False,
) -> str:
    """
    Testo su cui eseguire match red flag: solo voce paziente sintomi attuali
    (no anamnesi remota/timeline salvo esplicito include_timeline).
    """
    parts: List[str] = []
    if isinstance(normalized, dict):
        for sym in normalized.get("sintomi_attuali") or []:
            if not isinstance(sym, dict):
                continue
            if str(sym.get("speaker") or "paziente").lower() == "terapista":
                continue
            for k in ("voce_paziente", "terminologia_clinica"):
                t = str(sym.get(k) or "").strip()
                if t:
                    parts.append(t)
        if include_timeline:
            for it in normalized.get("timeline_anamnesi") or []:
                if not isinstance(it, dict):
                    continue
                if str(it.get("speaker") or "paziente").lower() == "terapista":
                    continue
                for k in ("voce_paziente", "evento", "terminologia_clinica"):
                    t = str(it.get(k) or "").strip()
                    if t:
                        parts.append(t)
        for x in normalized.get("fattori_aggravanti") or []:
            t = str(x or "").strip()
            if t:
                parts.append(t)
        for x in normalized.get("fattori_allevianti") or []:
            t = str(x or "").strip()
            if t:
                parts.append(t)
        farm = (normalized.get("profilo_sistemico") or {}).get("farmaci") or []
        for f in farm:
            t = str(f or "").strip()
            if t:
                parts.append(t)

    if parts:
        seen: set[str] = set()
        uniq: List[str] = []
        for p in parts:
            k = re.sub(r"\s+", " ", p.lower())[:120]
            if k in seen:
                continue
            seen.add(k)
            uniq.append(p)
        return "\n".join(uniq)

    g = str(grezzo or "").strip()
    if not g:
        return ""
    return _grezzo_paziente_heuristic(g)
