# -*- coding: utf-8 -*-
"""Lint forma su prosa S della Pipeline B (fail → retry).

Minimo come v7.5.3: solo difetti gravi (troncatura / dump ASR).
Niente regole stilistiche che strozzano la prosa.
"""

from __future__ import annotations

import re
from typing import List, Tuple

_RX_SPLICE = re.compile(
    r"(?i)("
    r"\bdi\.\s+[A-ZÀÈÉÌÒÙ]"
    r"|\bd\.\s*[Oo]re\b"
    r"|\bun[oa]?\.\s+[A-ZÀÈÉÌÒÙ]"
    r"|\bdel\.\s+"
    r"|\bdell\.\s+"
    r"|\bcome se fosse\.\s*"
    r"|\bRiferisce che un\b"
    r"|\bdescritta come un\.\s*"
    r"|\b(?:e|ed|o|od|di|da|con|per)\s*\.\s+[A-ZÀÈÉÌÒÙ]"
    r"|\b(?:e|ed|o|od|di|da|con|per)\s*\.\s*$"
    r")"
)
_RX_TAG = re.compile(r"(?i)\[\s*(?:paziente|terapista)\s*\]")
_RX_DIALOG = re.compile(
    r"(?i)\b(buttami|fai conto|ti spiego|come si chiama l['']?accettamento)\b"
)


def lint_descrizione_sintomi(text: str) -> Tuple[bool, List[str]]:
    """Ritorna (ok, errori). Solo gate grossolani."""
    t = str(text or "").strip()
    errs: List[str] = []
    if len(t) < 40:
        errs.append("troppo_corta")
    if len(t) > 4500:
        errs.append("troppo_lunga")
    if _RX_TAG.search(t) or _RX_DIALOG.search(t):
        errs.append("dump_asr_o_dialogo")
    if _RX_SPLICE.search(t):
        errs.append("troncatura_o_splicing")
    if t.count("?") >= 3:
        errs.append("troppe_domande")
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(t):
            errs.append("is_dump_asr")
    except Exception:
        pass
    return (len(errs) == 0, errs)
