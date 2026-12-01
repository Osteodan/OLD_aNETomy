# -*- coding: utf-8 -*-
"""Filtri e pulizia voci per Evoluzione (follow-up) in sezione A."""

from __future__ import annotations

import re
from typing import Callable, List, Optional

_RX_SUFFIX_O = re.compile(r"\s*\|\s*O\s*:", re.I)
_RX_LIMITAZIONE_FUNZIONALE = re.compile(
    r"(?i)^limitazione\s+funzionale\s+in\s+seduta(?:\s*[—–-]\s*)?"
)
_RX_PAZIENTE_RIFERISCE = re.compile(r"(?i)^(?:il\s+)?paziente\s+riferisce\s+")
_RX_REPERTO_SOLO_O = re.compile(
    r"(?i)(?:"
    r"^limitazione\s+funzionale\s+in\s+seduta|"
    r"postura\s+globale|"
    r"tono\s+muscolare|"
    r"^cervicale:\s*postura|"
    r"\bB\d{3}(?:\.\d+)?\s*[—–-]\s*|"
    r"osservazione\s+obiettiva|"
    r"all['\u2019]?esame\b|"
    r"rilevazione\s+palpator"
    r")"
)
_RX_VOCE_COMPOSTA_PAZIENTE = re.compile(
    r"(?i);\s*(?=paziente\s+riferisce\b|il\s+paziente\s+riferisce\b)"
)

_TREND_NON_INFORMATIVI = frozenset(
    {
        "",
        "in valutazione evolutiva",
        "in valutazione",
        "prima visita — percorso clinico da avviare",
        "non valutabile",
    }
)


def _s(v: object) -> str:
    return str(v or "").strip()


def trend_evoluzione_informativo(trend: str) -> str:
    t = _s(trend)
    if t.lower() in _TREND_NON_INFORMATIVI:
        return ""
    return t


def pulisci_voce_evoluzione_display(voce: str) -> str:
    """Testo leggibile per Evoluzione: niente coda | O:, prefissi meta, label O."""
    t = _RX_SUFFIX_O.split(_s(voce), maxsplit=1)[0].strip()
    if not t:
        return ""
    t = _RX_LIMITAZIONE_FUNZIONALE.sub("", t).strip()
    t = _RX_PAZIENTE_RIFERISCE.sub("", t).strip()
    # «Cervicale: Postura…» → togli etichetta distretto ridondante se resta O
    t = re.sub(r"(?i)^cervicale:\s*", "", t).strip()
    try:
        from core.soap_prosa_referto import pulisci_prosa_referto

        t = pulisci_prosa_referto(t)
    except Exception:
        pass
    t = re.sub(r"(?i)\bnell([A-Z])", r"nell'\1", t)
    t = re.sub(r"(?i)\bdell([A-Z])", r"dell'\1", t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def voce_adatta_evoluzione_sintomi(voce: str) -> bool:
    """
    True se la voce descrive un sintomo/filone in evoluzione (S/A),
    non un reperto O o un fallback da codici ICF.
    """
    raw = _s(voce)
    if len(raw) < 6:
        return False
    if _RX_REPERTO_SOLO_O.search(raw):
        return False
    testo = pulisci_voce_evoluzione_display(raw)
    if len(testo) < 6:
        return False
    if _RX_REPERTO_SOLO_O.search(testo):
        return False
    try:
        from core.assessment_filoni import problema_e_clinicamente_valido

        if not problema_e_clinicamente_valido(raw):
            return False
    except Exception:
        pass
    return True


def espandi_voci_evoluzione_composte(items: List[str]) -> List[str]:
    """Spezza bullet con più «Paziente riferisce …; Paziente riferisce …»."""
    out: List[str] = []
    for x in items or []:
        s = _s(x)
        if not s:
            continue
        parts = _RX_VOCE_COMPOSTA_PAZIENTE.split(s)
        if len(parts) > 1:
            out.extend(p.strip() for p in parts if p.strip())
        else:
            out.append(s)
    return out


def filtra_e_pulisci_voci_evoluzione(
    items: object,
    *,
    valido: Optional[Callable[[str], bool]] = None,
    dedup: Optional[Callable[[List[str]], List[str]]] = None,
) -> List[str]:
    espansi = espandi_voci_evoluzione_composte(
        [str(x) for x in (items or []) if _s(x)]
    )
    out: List[str] = []
    for raw in espansi:
        pulita = pulisci_voce_evoluzione_display(raw)
        if not pulita:
            continue
        if valido is not None and not valido(pulita):
            continue
        if not voce_adatta_evoluzione_sintomi(pulita):
            continue
        out.append(pulita)
    if dedup is not None:
        return dedup(out)
    return out
