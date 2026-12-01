# -*- coding: utf-8 -*-
"""
Stem normalizzato per codici clinici: unica definizione usata da
deduplicazione salvataggio e da timeline longitudinali (evita drift).
"""
from __future__ import annotations

import re
from typing import Any, Optional


def estrai_stem_icf_da_blob_testo(blob: str) -> Optional[str]:
    """ICF nel testo (es. «(d710)») senza campo `codice_icf`."""
    if not blob or not isinstance(blob, str):
        return None
    m = re.search(r"\(\s*([a-z])(\d{2,4}(?:\.\d+)?)\s*\)", blob, re.I)
    if m:
        return (m.group(1) + m.group(2)).upper()
    m2 = re.search(r"\b([a-z])(\d{2,4}(?:\.\d+)?)\b", blob, re.I)
    if not m2:
        return None
    stem = (m2.group(1) + m2.group(2)).upper()
    if len(re.sub(r"[^0-9]", "", stem)) < 2:
        return None
    return stem


def normalizza_stem_codice_clinico(codice: Any) -> Optional[str]:
    """Stem per confronti temporali / dedup (ICD-11, ICF, OSIICS, fallback testo)."""
    if not isinstance(codice, dict):
        return None
    raw = (
        codice.get("codice_icd11")
        or codice.get("codice_icf")
        or codice.get("codice_osics")
        or codice.get("codice")
        or ""
    )
    raw = str(raw).strip().upper().replace(" ", "")
    if raw and raw not in ("N/A", "N/D", "—", "-"):
        return raw

    blob_icf = " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "diagnosis",
            "descrizione_codice",
            "descrizione",
            "motivazione",
        )
    )
    # ICD-11 in parentesi / tag WHO nel testo (meta Ripopola)
    m_icd = re.search(
        r"\(\s*([A-Z][A-Z0-9]{0,3}\d{0,4}(?:\.[A-Z0-9]+)?(?:&[A-Z0-9]+)?)\s*\)",
        blob_icf,
        re.I,
    )
    if not m_icd:
        m_icd = re.search(
            r"\[WHO:\s*[^\]]*?·\s*([A-Z][A-Z0-9.&]+)\s*\]",
            blob_icf,
            re.I,
        )
    if m_icd:
        stem_icd = str(m_icd.group(1) or "").strip().upper().replace(" ", "")
        if stem_icd and stem_icd not in ("N/A", "N/D"):
            return stem_icd

    icf_txt = estrai_stem_icf_da_blob_testo(blob_icf)
    if icf_txt:
        return icf_txt

    def _norm_txt(v: object) -> str:
        s = str(v or "").strip().lower()
        if not s:
            return ""
        s = re.sub(r"\s+", " ", s)
        s = re.sub(r"[^\w\s\-àèéìòù]", "", s, flags=re.UNICODE)
        s = s.replace(" ", "")
        return s

    txt = (
        codice.get("condizione")
        or codice.get("diagnosis")
        or codice.get("descrizione_codice")
        or codice.get("descrizione")
        or ""
    )
    t = _norm_txt(txt)
    return f"TXT:{t[:80]}" if t else None
