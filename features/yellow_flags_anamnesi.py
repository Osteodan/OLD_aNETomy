# -*- coding: utf-8 -*-
"""
Yellow flags anamnestiche: complessità bio-psico-sociale (percorso lungo tra specialisti,
frustrazione, «già visto ovunque»). Output deterministico da testo — non sostituisce il giudizio clinico.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List


def _count_specialisti_hint(text: str) -> int:
    t = text.lower()
    score = 0
    # Strutture / ruoli
    if re.search(r"\b(?:policlinico|ospedale|pronto\s*soccorso|ps\b|rea\b)\b", t):
        score += 1
    if re.search(
        r"\b(?:ortoped|reumatolog|neurolog|fisiatr|cardiolog|internist|chirurg)\w*\b",
        t,
    ):
        score += 1
    # Numerosità esplicita
    m = re.search(
        r"\b(\d+|dieci|undici|dodici|quindici|venti)\s+(?:medici|dottori|specialisti|visite|consulti)\b",
        t,
    )
    if m:
        score += 2
    if re.search(r"\b(?:tanti|molti|numerosi|decine|un\s+sacco)\s+(?:medici|specialisti|visite)\b", t):
        score += 2
    if len(re.findall(r"\b(?:prof\.|dott\.|dottoressa)\b", t)) >= 3:
        score += 1
    return score


def _frustrazione_hint(text: str) -> bool:
    t = text.lower()
    return bool(
        re.search(
            r"\b(?:nessuno\s+cap|nessuno\s+mi\s+ha|sono\s+stanco|non\s+reggo|disperat|"
            r"sconsolat|sfinit|ridotti\s+male|non\s+mi\s+credono)\w*\b",
            t,
        )
    )


def analyze_yellow_flags_anamnestici(testo_anamnestico: str) -> Dict[str, Any]:
    """
    Restituisce un dizionario persistibile in SOAP, es. `soap['yellow_flags_anamnestici']`.
    """
    raw = (testo_anamnestico or "").strip()
    if not raw:
        return {
            "attivo": False,
            "livello": "nessuno",
            "motivi": [],
            "nota": "",
        }
    motivi: List[str] = []
    spec = _count_specialisti_hint(raw)
    if spec >= 2:
        motivi.append(
            "Percorso frammentato tra più figure/strumenti (multi-specialità o molte visite)."
        )
    if _frustrazione_hint(raw):
        motivi.append(
            "Segnali linguistici di affaticamento o sfiducia nel percorso (va esplorato in seduta)."
        )
    if re.search(
        r"\b(?:gemelli|campus\s+biomed|policlinico\s+gemelli)\b",
        raw,
        re.IGNORECASE,
    ):
        motivi.append("Riferimento esplicito a hub ospedalieri / percorsi di secondo livello.")

    attivo = len(motivi) >= 1
    livello = "elevato" if len(motivi) >= 2 else ("moderato" if attivo else "nessuno")
    nota = (
        "Yellow flag anamnestico: possibile complessità bio-psico-sociale; "
        "prevedere più tempo per accordo terapeutico e gestione delle aspettative."
        if attivo
        else ""
    )
    return {
        "attivo": attivo,
        "livello": livello,
        "motivi": motivi,
        "nota": nota,
    }


def merge_yellow_into_soap(soap: Any) -> Any:
    """Aggiorna `soap` con analisi da testo soggettivo + storia."""
    if not isinstance(soap, dict):
        return soap
    from core.plan_esami_stratificati import testo_completo_soap_per_flags

    blob = testo_completo_soap_per_flags(soap)
    soap["yellow_flags_anamnestici"] = analyze_yellow_flags_anamnestici(blob)
    return soap
