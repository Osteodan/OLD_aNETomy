# -*- coding: utf-8 -*-
"""Post-process deterministico sulla prosa S di Pipeline B (non riscrive il senso)."""

from __future__ import annotations

import re

# «A livello lombare, a livello lombare,» / «Alla spalla, alla spalla,»
_RX_DUP_A_LIVELLO = re.compile(
    r"(?i)\b(a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_DUP_ALLA_SEDE = re.compile(
    r"(?i)\b((?:al|alla|allo|ai|alle|nel|nella|nello|nei|nelle)\s+"
    r"[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
# «Ginocchio sinistro: Ginocchio sinistro:»
_RX_DUP_LABEL_COLON = re.compile(
    r"(?i)\b([A-ZÀÈÉÌÒÙ][\wàèéìòù\-]*(?:\s+[a-zàèéìòù][\wàèéìòù\-]*){0,3})\s*:\s*\1\s*:"
)
_RX_SPACE = re.compile(r"[ \t]{2,}")
_RX_COMMA_SPACE = re.compile(r"\s*,\s*,+")
# Leak dump SOAP / Step1 narrativa dentro descrizione_sintomi (caso 294)
_RX_OAP_DUMP = re.compile(
    r"(?is)\s*(?:"
    r"OBIETTIVO\s*\([^)]*\)\s*:|"
    r"OBIETTIVO\s*(?:se\s+eseguito)?\s*:|"
    r"Palpazione\s+TART\s*:|"
    r"VALUTAZIONE\s+EVOLUTIVA|"
    r"\bASSESSMENT\s*:|"
    r"\bPLAN\s*:"
    r").*$"
)


def strip_oap_dump_from_s(text: str) -> str:
    """Taglia coda O/A/P / TART se finita per errore nella prosa S."""
    t = str(text or "").strip()
    if not t:
        return ""
    m = _RX_OAP_DUMP.search(t)
    if m and m.start() > 40:
        t = t[: m.start()].strip()
    return t


def polish_descrizione_sintomi_b(text: str) -> str:
    """
    Collassa locuzioni anatomiche duplicate consecutive tipiche del compile LLM.
    Idempotente; non inventa contenuto clinico.
    """
    t = strip_oap_dump_from_s(text)
    if not t:
        return ""
    # Exam-cmd / Manovra / paren-loop leak from O mash → omit (never invent).
    try:
        from core.soap_o_loop_clean import strip_exam_noise_from_descrizione_sintomi

        t = strip_exam_noise_from_descrizione_sintomi(t)
    except Exception:
        pass
    if not t:
        return ""
    try:
        from core.soap_prosa_referto import ripara_congiunzioni_dangling

        t = ripara_congiunzioni_dangling(t)
    except Exception:
        pass
    prev = None
    for _ in range(4):
        if t == prev:
            break
        prev = t
        t = _RX_DUP_A_LIVELLO.sub(r"\1", t)
        t = _RX_DUP_ALLA_SEDE.sub(r"\1", t)
        t = _RX_DUP_LABEL_COLON.sub(r"\1:", t)
        t = _RX_COMMA_SPACE.sub(", ", t)
        t = _RX_SPACE.sub(" ", t)
        t = re.sub(r"\s+([.,;:])", r"\1", t)
    try:
        from core.soap_prosa_referto import ripara_congiunzioni_dangling

        t = ripara_congiunzioni_dangling(t)
    except Exception:
        pass
    return t.strip()
