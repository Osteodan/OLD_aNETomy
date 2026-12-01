# -*- coding: utf-8 -*-
"""Pulizia campi legacy nella sezione S (es. ``quadro_soggettivo`` rimosso)."""

from __future__ import annotations

from typing import Any, Dict


def strip_subjective_quadro_legacy(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Rimuove ``quadro_soggettivo`` e flag compose da analisi già salvate."""
    out = dict(soap or {})
    sub = out.get("subjective")
    if isinstance(sub, dict):
        sub = dict(sub)
        sub.pop("quadro_soggettivo", None)
        out["subjective"] = sub
    out.pop("_subjective_referto_compose", None)
    return out
