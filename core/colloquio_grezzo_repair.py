# -*- coding: utf-8 -*-
"""Ripara artefatti da re-anonimizzazione età e catene ASR nel grezzo colloquio."""

from __future__ import annotations

import re


def ha_artifacti_grezzo_corrotti(text: str) -> bool:
    t = text or ""
    if re.search(r"(?:oltre\s+){2,}", t):
        return True
    if re.search(r"circa\s+\d{1,3}-\s*circa\s+", t):
        return True
    if re.search(r"circa\s+\d{1,3}-\s*oltre\s+", t):
        return True
    if "NOTE AGGIUNTIVE DELL'OPERATORE:" in t:
        return True
    return False


def repair_grezzo_anonymization_artifacts(text: str) -> tuple[str, bool]:
    """
    Compatta catene «oltre oltre…» e range età annidati (circa 50-circa 60-…).
    Ritorna (testo_riparato, modificato).
    """
    t = (text or "").strip()
    if not t:
        return t, False
    orig = t

    t = re.sub(r"(?:oltre\s+){2,}", "oltre ", t)
    # circa X-circa Y-oltre Z anni → circa X-Z anni
    t = re.sub(
        r"circa\s+(\d{1,3})-\s*circa\s+\d{1,3}-\s*oltre\s+(\d{1,3})\s+anni",
        r"circa \1-\2 anni",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"circa\s+(\d{1,3})-\s*circa\s+\d{1,3}-(\d{1,3})\s+anni",
        r"circa \1-\2 anni",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?:circa\s+){2,}(\d{1,3}-\d{1,3}\s+anni)",
        r"circa \1",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"circa\s+(\d{1,3})-\s*circa\s+(\d{1,3})\s+anni",
        r"circa \1-\2 anni",
        t,
        flags=re.IGNORECASE,
    )
    # circa X-circa Y- (senza «anni» subito dopo) → circa X-Y
    t = re.sub(
        r"circa\s+(\d{1,3})-\s*circa\s+(\d{1,3})-",
        r"circa \1-\2-",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?:oltre\s+)+(\d{1,3}\s+anni)",
        r"oltre \1",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t, t != orig


def anonimizza_grezzo_una_volta(
    testo_grezzo: str,
    *,
    paziente_id: str | None,
    data_riferimento,
) -> tuple[str, int]:
    """Anonimizza il grezzo ASR una sola volta (dopo bonifica artefatti)."""
    from core.privacy_anonymizer import PrivacyAnonymizer

    cleaned, _ = repair_grezzo_anonymization_artifacts(testo_grezzo)
    anonymizer = PrivacyAnonymizer()
    out, subs = anonymizer.anonymize_text(
        cleaned,
        paziente_id,
        data_riferimento=data_riferimento,
    )
    return (out or "").strip(), len(subs) if subs else 0
