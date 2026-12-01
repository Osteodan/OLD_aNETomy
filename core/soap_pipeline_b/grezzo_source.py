# -*- coding: utf-8 -*-
"""Scelta testo grezzo per Pipeline B (prosa S)."""

from __future__ import annotations

import json
import re
from typing import Any, Optional


def is_step1_scaffolding(text: str) -> bool:
    """
    True se il testo è bozza Step1 / sezioni ANAMNESI-OBIETTIVO, non dialogo ASR.

    Pipeline B deve lavorare sul trascritto grezzo; lo scaffolding produce S a etichette.
    """
    t = str(text or "").strip()
    if len(t) < 80:
        return False
    try:
        from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

        if sembra_trascrizione_clinica_organizzata(t):
            return True
    except Exception:
        pass
    low = t.lower()
    if "obiettivo (se eseguito)" in low or "palpazione tart" in low:
        return True
    if len(t) < 5000 and re.search(
        r"(?im)^(?:sintomi riferiti|anamnesi\s*\(|percorso di cure)\s*:",
        t,
    ):
        return True
    if len(t) < 4000 and low.count(": ") >= 3:
        if any(
            m in low
            for m in (
                "cervicale:",
                "spalla",
                "masticazione:",
                "piede sinistro:",
                "distretto:",
            )
        ):
            return True
    return False


def grezzo_from_step1_cache(colloquio: dict[str, Any]) -> str:
    """Grezzo archiviato in step1_clinical_extract_json, se non è scaffolding."""
    if not isinstance(colloquio, dict):
        return ""
    raw = colloquio.get("step1_clinical_extract_json")
    if not raw:
        return ""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return ""
    if not isinstance(data, dict):
        return ""
    g = str(data.get("_testo_colloquio_grezzo") or "").strip()
    if g and len(g) >= 2000 and not is_step1_scaffolding(g):
        return g
    return ""


def choose_grezzo_for_pipeline_b(
    *,
    grezzo_db: str = "",
    fallback: str = "",
    pulito_db: str = "",
    grezzo_sessione: str = "",
    cache_grezzo: str = "",
) -> tuple[str, str]:
    """
    Ritorna (testo, source_name).

    Preferisce il corpus ASR più lungo; esclude scaffolding Step1 salvo unica opzione
    (in quel caso ritorna vuoto → Pipeline B non scrive S a etichette).
    """
    grezzo_db = str(grezzo_db or "").strip()
    fallback = str(fallback or "").strip()
    pulito_db = str(pulito_db or "").strip()
    grezzo_sessione = str(grezzo_sessione or "").strip()
    cache_grezzo = str(cache_grezzo or "").strip()

    candidates: list[tuple[str, str]] = []
    for name, text in (
        ("grezzo_sessione", grezzo_sessione),
        ("grezzo_db", grezzo_db),
        ("cache_grezzo", cache_grezzo),
        ("fallback", fallback),
        ("pulito_db", pulito_db),
    ):
        if len(text) >= 60:
            candidates.append((name, text))

    if not candidates:
        return "", "none"

    def _score(name: str, text: str) -> tuple:
        if is_step1_scaffolding(text):
            return (-100_000, len(text), name)
        low = text.lower()
        penalty = 0
        if "obiettivo (se eseguito)" in low or "palpazione tart" in low:
            penalty += 50_000
        if low.count(": ") >= 4 and ("cervicale" in low or "spalla" in low):
            penalty += 10_000
        # Preferisci corpus dialogo lungo
        bonus = 0
        if name in ("grezzo_sessione", "grezzo_db", "cache_grezzo"):
            bonus += 500
        return (len(text) - penalty + bonus, len(text), name)

    best = max(candidates, key=lambda c: _score(c[0], c[1]))
    if is_step1_scaffolding(best[1]):
        return "", "scaffolding_only"
    return best[1], best[0]
