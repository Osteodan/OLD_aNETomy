# -*- coding: utf-8 -*-
"""Parsing JSON da risposte LLM (output spesso malformato: virgolette, virgole)."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional, Tuple


def clean_json_str(s: str) -> str:
    s = re.sub(r",\s*}", "}", s)
    s = re.sub(r",\s*]", "]", s)
    s = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", s)
    return s


def parse_json_llm_response(json_str: str) -> Tuple[Dict[str, Any], bool]:
    """
    Decodifica JSON prodotto da un LLM. Ritorna (dict, recovered).
    recovered=True se è stato necessario json-repair o altre correzioni.
    """
    cleaned = clean_json_str(json_str)
    first_err: Optional[json.JSONDecodeError] = None
    try:
        r = json.loads(cleaned)
        if isinstance(r, dict):
            return r, False
    except json.JSONDecodeError as e:
        first_err = e

    try:
        from json_repair import repair_json

        fixed = repair_json(cleaned)
        r = json.loads(fixed)
        if isinstance(r, dict):
            return r, True
    except Exception:
        pass

    try:
        fixed = re.sub(r",\s*,+", ",", cleaned)
        r = json.loads(fixed)
        if isinstance(r, dict):
            return r, True
    except json.JSONDecodeError:
        pass

    try:
        fixed = (
            cleaned.replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\u2018", "'")
            .replace("\u2019", "'")
        )
        r = json.loads(fixed)
        if isinstance(r, dict):
            return r, True
    except json.JSONDecodeError:
        pass

    s = cleaned
    last_err: Optional[json.JSONDecodeError] = first_err
    for _ in range(min(12, max(0, len(s) - 1))):
        try:
            r = json.loads(s)
            if isinstance(r, dict):
                return r, True
        except json.JSONDecodeError as e:
            last_err = e
            pos = getattr(e, "pos", None)
            if pos is None or pos < 0 or pos >= len(s):
                break
            s = s[:pos] + s[pos + 1 :]
    if last_err is not None:
        raise last_err
    raise json.JSONDecodeError("parse_json_llm_response: fallito", cleaned, 0)
