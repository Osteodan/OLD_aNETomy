# -*- coding: utf-8 -*-
"""Helper corpus-general per prosa SOAP (laterality, stub, ASR) — no case patches."""

from __future__ import annotations

import re
from typing import Optional

from core.soap_strangler.schema import Laterality

# Marker lateralità già presenti nel testo (italiano + abbreviazioni).
_RX_LAT_ANY = re.compile(
    r"(?i)\b(?:"
    r"a\s+destra|a\s+sinistra|destra|sinistra|destr[oaie]|sinistr[oaie]|"
    r"\bdx\b|\bsx\b|bilateral[ei]?"
    r")\b"
)

# Doppie / ridondanti: «a destra destro», «sinistra sinistra», «DX destra».
_RX_DOUBLE_LAT = re.compile(
    r"(?i)\b(?:"
    r"(?:a\s+)?destr[oaie]\s+destr[oaie]|"
    r"(?:a\s+)?sinistr[oaie]\s+sinistr[oaie]|"
    r"a\s+destra\s+destr[oaie]|a\s+sinistra\s+sinistr[oaie]|"
    r"destr[oaie]\s+a\s+destra|sinistr[oaie]\s+a\s+sinistra|"
    r"(?:a\s+)?destra\s+sinistr[oaie]|(?:a\s+)?sinistra\s+destr[oaie]|"
    r"\bdx\s+(?:a\s+)?destr|\bsx\s+(?:a\s+)?sinistr"
    r")\b"
)

_RX_INVENTORY_STUB = re.compile(
    r"(?i)(?:sintomo\s+riferito|evidenza\s+inventario|distretto\s*:\s*$|"
    r":\s*sintomo\s+riferito|"
    r"^(?:[A-Za-zÀ-ÿ]+\s*:\s*)?(?:fastidio/?\s*dolore|dolore/?\s*fastidio)\s*\.?$|"
    r"^(?:[A-Za-zÀ-ÿ]+\s*:\s*)?sintomo\s+riferito)"
)

_RX_LAT_RIGHT = re.compile(r"(?i)\b(?:a\s+destra|destr[oaie]|\bdx\b)\b")
_RX_LAT_LEFT = re.compile(r"(?i)\b(?:a\s+sinistra|sinistr[oaie]|\bsx\b)\b")


def laterality_already_in_text(text: str) -> bool:
    return bool(_RX_LAT_ANY.search(str(text or "")))


def laterality_side_in_text(text: str) -> Optional[str]:
    """Ritorna 'right'|'left'|'conflict'|None senza inventare."""
    t = str(text or "")
    has_r = bool(_RX_LAT_RIGHT.search(t))
    has_l = bool(_RX_LAT_LEFT.search(t))
    if has_r and has_l:
        return "conflict"
    if has_r:
        return "right"
    if has_l:
        return "left"
    return None


def lat_phrase(lat: Laterality) -> str:
    if lat == Laterality.RIGHT:
        return "a destra"
    if lat == Laterality.LEFT:
        return "a sinistra"
    if lat == Laterality.BILATERAL:
        return "bilaterale"
    return ""


def attach_laterality_once(body: str, lat: Laterality, *, anatomy_label: str = "") -> str:
    """Attacca lateralità solo se assente; dedupe doppie; mai inventare conflitto."""
    t = str(body or "").strip()
    phrase = lat_phrase(lat)
    if not t or not phrase:
        return t
    side = laterality_side_in_text(t)
    if side == "conflict":
        # lascia testo così com'è; compiler non forza un lato
        return collapse_double_laterality(t)
    if side is not None:
        # già attestata nel testo: non duplicare
        return collapse_double_laterality(t)
    # Attacca vicino all'anatomia se presente, altrimenti in coda breve
    if anatomy_label and anatomy_label.lower() in t.lower():
        t2 = re.sub(
            re.escape(anatomy_label),
            f"{anatomy_label} {phrase}",
            t,
            count=1,
            flags=re.I,
        )
        return collapse_double_laterality(t2)
    if not t.endswith((".", "!", "?")):
        return collapse_double_laterality(f"{t} {phrase}")
    return collapse_double_laterality(t[:-1] + f" {phrase}" + t[-1])


def collapse_double_laterality(text: str) -> str:
    """Rimuove ridondanze tipo «a destra destro» / conflitti grezzi «destra sinistra»."""
    t = str(text or "")
    if not t:
        return t
    # Preferisci forma «a destra» / «a sinistra» se doppia stessa-side
    t = re.sub(
        r"(?i)\b(?:a\s+)?destr[oaie]\s+(?:a\s+)?destr[oaie]\b",
        "a destra",
        t,
    )
    t = re.sub(
        r"(?i)\b(?:a\s+)?sinistr[oaie]\s+(?:a\s+)?sinistr[oaie]\b",
        "a sinistra",
        t,
    )
    t = re.sub(r"(?i)\ba\s+destra\s+destr[oaie]\b", "a destra", t)
    t = re.sub(r"(?i)\ba\s+sinistra\s+sinistr[oaie]\b", "a sinistra", t)
    t = re.sub(r"(?i)\bdestr[oaie]\s+a\s+destra\b", "a destra", t)
    t = re.sub(r"(?i)\bsinistr[oaie]\s+a\s+sinistra\b", "a sinistra", t)
    # Conflitto esplicito nel chunk: togli il secondo marker (non inventare il lato)
    t = re.sub(
        r"(?i)\b((?:a\s+)?destr[oaie])\s+(?:a\s+)?sinistr[oaie]\b",
        r"\1",
        t,
    )
    t = re.sub(
        r"(?i)\b((?:a\s+)?sinistr[oaie])\s+(?:a\s+)?destr[oaie]\b",
        r"\1",
        t,
    )
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t


def is_inventory_stub(text: str) -> bool:
    return bool(_RX_INVENTORY_STUB.search(str(text or "")))


def strip_inventory_stub(text: str) -> str:
    t = str(text or "")
    t = re.sub(
        r"(?i)\s*[:\-–]?\s*sintomo\s+riferito\s*(?:\(evidenza\s+inventario\))?\s*\.?",
        "",
        t,
    )
    t = re.sub(r"(?i)\(evidenza\s+inventario\)", "", t)
    # Stub nudo «Fastidio/dolore» senza modificatori HPI
    t = re.sub(
        r"(?i)\b(?:fastidio/?\s*dolore|dolore/?\s*fastidio)\s*(?=\s*[.;,]|$)",
        "",
        t,
    )
    return re.sub(r"\s{2,}", " ", t).strip(" :.-")
