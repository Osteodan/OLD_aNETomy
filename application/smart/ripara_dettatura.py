# -*- coding: utf-8 -*-
"""Autocorrezione leggera della prosa clinica dopo dettatura (punteggiatura / refusi ASR)."""
from __future__ import annotations

import re
from typing import Tuple


def ripara_prosa_dettatura(testo: str) -> str:
    """
    Ripara refusi e punteggiatura tipici della dettatura vocale in italiano clinico.
    Deterministica (niente LLM): non inventa contenuti, solo forma.
    """
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    t = testo.replace("\r\n", "\n").strip()
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)

    # --- Refusi / morfologia tipici ASR ---
    t = re.sub(
        r"(?i)\ba questa seguito\b",
        "A questa è seguito",
        t,
    )
    t = re.sub(
        r"(?i)\ba questa è seguito\s+(un['\u2019]?a\s+infiammazione|una\s+infiammazione)\b",
        "A questa è seguita un'infiammazione",
        t,
    )
    t = re.sub(r"(?i)\buna\s+infiammazione\b", "un'infiammazione", t)
    t = re.sub(
        r"(?i)\bnonostante\s+numerosit[aà]\s+(?:di\s+)?trattamenti\b",
        "nonostante numerosi trattamenti",
        t,
    )
    t = re.sub(
        r"(?i)\b(?:un['\u2019]?estensione|estensione)\s+anche\s+il\s+problema\b",
        "un'estensione anche del problema",
        t,
    )
    t = re.sub(
        r"(?i)\bha\s+determinato\s+un['\u2019]?estensione\s+anche\s+del\s+problema\b",
        "ha determinato un'estensione anche del problema",
        t,
    )
    # Accordo: disturbo … iniziata → iniziato
    t = re.sub(
        r"(?i)\b(disturbo\b[^.!?\n]{0,100}?)\biniziata\b",
        lambda m: m.group(1) + "iniziato",
        t,
    )
    t = re.sub(r"(?i)\biniziata\s+(ad\s+aprile|a\s+aprile|nel\s+\d)", r"iniziato \1", t)

    # --- Spezzature run-on tipiche della dettatura continua ---
    t = re.sub(
        r"(?i)\b(destra|sinistra)\s+nonostante\b",
        r"\1. Nonostante",
        t,
    )
    t = re.sub(
        r"(?i)\bnonostante\s+numerosi\s+trattamenti\s+il\s+problema\b",
        "nonostante numerosi trattamenti, il problema",
        t,
    )
    t = re.sub(
        r"(?i)\bpersiste\s+la\s+diagnosi\b",
        "persiste. La diagnosi",
        t,
    )
    t = re.sub(
        r"(?i)\bfascite\s+plantare\s+anche\s+se\b",
        "fascite plantare, anche se",
        t,
    )
    t = re.sub(
        r"(?i)\ba\s+riguardo\s+l['\u2019]unico\b",
        "a riguardo. L'unico",
        t,
    )
    t = re.sub(
        r"(?i)\ba\s+riguardo\s+l['\u2019]unica\b",
        "a riguardo. L'unica",
        t,
    )

    # Spazio dopo punteggiatura mancante: "scomode.A" / "persiste.La"
    t = re.sub(r"([.!?])([A-ZÀÈÉÌÒÙ])", r"\1 \2", t)
    t = re.sub(r"([,;:])([^\s\d])", r"\1 \2", t)

    # Doppia punteggiatura / spazi
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?]){2,}", r"\1", t)

    # Capitalizza dopo .!? 
    def _cap_after(m: re.Match) -> str:
        return m.group(1) + m.group(2).upper()

    t = re.sub(r"([.!?]\s+)([a-zàèéìòù])", _cap_after, t)

    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        t = ripara_sintassi_prosa_clinica(t) or t
    except Exception:
        pass

    t = t.strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    # Chiudi con punto se prosa lunga senza chiusura
    if len(t) > 40 and t[-1] not in ".!?…":
        t = t + "."
    return t


def ripara_prosa_dettatura_con_diff(testo: str) -> Tuple[str, bool]:
    """Restituisce (testo_riparato, changed)."""
    out = ripara_prosa_dettatura(testo)
    before = re.sub(r"\s+", " ", (testo or "").strip())
    after = re.sub(r"\s+", " ", (out or "").strip())
    return out, before != after
