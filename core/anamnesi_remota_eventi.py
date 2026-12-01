# -*- coding: utf-8 -*-
"""Marcatori condivisi per trauma, intervento e patologia in anamnesi remota."""

from __future__ import annotations

import re

_RX_EVENTO_ANAMNESI_REMOTA = re.compile(
    r"(?i)\b("
    r"frattur\w*|incidente|commozion\w*|contusion\w*|ematoma|lussazion\w*|distors\w*|lesion\w*|trauma|"
    r"protes\w*|artroplast\w*|artroscop\w*|meniscectom\w*|laminectom\w*|discectom\w*|vertebroplast\w*|"
    r"osteosintesi|reduzione\s+frattura|"
    r"intervent\w*|operazion\w*|chirurgic\w*|appendicectom\w*|colectom\w*|isterectom\w*|"
    r"colecistectom\w*|ernia\s+discale|patologia\s+discale|ernia\s+inguinale|"
    r"distacco\s+(?:tendin|epifis)|rottura\s+(?:tendin|legament|menisc)|"
    r"plastica|ricostruz\w*|"
    r"coxartros\w*|epicondilit\w*|sperone|scafoide|"
    r"tiroidectom\w*|tiroide|carcinom\w*|neoplas\w*|tumor\w*|linfom\w*|"
    r"sinusite\s+cronica|osgood|osteocondrit\w*|condrite\s+giovanile|"
    r"pregress\w*|diagnosticat\w*|minorenne|"
    r"\d{1,2}\s+anni\s+fa|anni\s+fa|a\s+\d{1,2}\s+anni"
    r")\b"
)

_RX_EVENTO_CHIRURGICO_TRAUMA = re.compile(
    r"(?i)\b("
    r"frattur\w*|incidente|commozion\w*|contusion\w*|ematoma|lussazion\w*|distors\w*|lesion\w*|trauma|"
    r"protes\w*|artroplast\w*|artroscop\w*|meniscectom\w*|laminectom\w*|discectom\w*|"
    r"intervent\w*|operazion\w*|chirurgic\w*|osteosintesi|"
    r"distacco\s+(?:tendin|epifis)|rottura\s+(?:tendin|legament|menisc)"
    r")\b"
)


def is_evento_anamnesi_remota(line: str) -> bool:
    """True se la riga descrive un evento traumatico, chirurgico o patologico remoto."""
    s = str(line or "").strip()
    return bool(s and _RX_EVENTO_ANAMNESI_REMOTA.search(s))


def is_evento_chirurgico_o_trauma(line: str) -> bool:
    """Sottoinsieme: solo trauma/intervento (per carve-out su filtri sintomo/dolore)."""
    s = str(line or "").strip()
    return bool(s and _RX_EVENTO_CHIRURGICO_TRAUMA.search(s))
