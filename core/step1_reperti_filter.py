# -*- coding: utf-8 -*-
"""Anti-loop cataloghi in `reperti_obiettivi_terapista` (dedupe, senza sintesi generiche)."""

from __future__ import annotations

import re
from typing import List, Sequence

MAX_REPERTI_AFTER_COLLAPSE = 28


def _norm_key(s: str) -> str:
    t = re.sub(r"\s+", " ", (s or "").lower().strip())
    t = re.sub(r"[.,;]+$", "", t)
    return t[:140]


def count_reperti_near_duplicate_spam(lines: Sequence[str]) -> int:
    seen: set[str] = set()
    dup = 0
    for raw in lines:
        k = _norm_key(str(raw))
        if not k:
            continue
        if k in seen:
            dup += 1
        else:
            seen.add(k)
    return dup


def collapse_reperti_obiettivi_spam(
    lines: Sequence[str],
    *,
    max_items: int = MAX_REPERTI_AFTER_COLLAPSE,
) -> List[str]:
    """
    Deduplica righe quasi identiche.

    Non collassa più famiglie semantiche in sintesi generiche («Rigidità diffusa…»):
    quello assottigliava O rispetto al grezzo (stile ACTIVE = una riga per struttura).
    """
    exact_seen: set[str] = set()
    out: List[str] = []

    for raw in lines:
        line = str(raw or "").strip()
        if not line:
            continue
        ek = _norm_key(line)
        if ek in exact_seen:
            continue
        exact_seen.add(ek)
        out.append(line)

    if len(out) > max_items:
        out = out[:max_items]
    return out
