# -*- coding: utf-8 -*-
"""Arricchisce Obiettivo dalla ricchezza Step 1 (facts, tart_gradi) senza LLM."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.clinical_extract_step1 import _fact_bucket_soap


def _dedupe_bullets(items: List[str], *, max_n: int = 32) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for x in items:
        s = str(x).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        if not s.startswith(("-", "•", "*")):
            s = f"- {s}"
        out.append(s)
        if len(out) >= max_n:
            break
    return out


def _lines_to_bullets(text: str) -> List[str]:
    out: List[str] = []
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        body = line.lstrip("-•* ").strip()
        if body and not re.match(r"(?i)^palpazione\s+tart\s*:\s*$", body):
            out.append(body)
    return out


def _facts_to_objective_bullets(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(step1_parsed, dict):
        return []
    bullets: List[str] = []
    facts = step1_parsed.get("facts")
    if not isinstance(facts, list):
        return bullets
    for item in facts:
        if not isinstance(item, dict):
            continue
        testo = str(item.get("testo") or "").strip()
        if not testo:
            continue
        tipo = str(item.get("tipo") or "")
        sec = str(item.get("sezione_soap_probabile") or "")
        bucket = _fact_bucket_soap(sec, tipo)
        if bucket != "O" and tipo not in ("reperto_obiettivo",):
            continue
        if tipo in ("sintomo", "anamnesi_remota", "farmaco", "comorbidita", "piano_esplicito"):
            continue
        bullets.append(testo)
    return bullets


def enrich_objective_from_step1(
    soap: Dict[str, Any],
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    narrativa: str = "",
) -> Dict[str, Any]:
    """
    Popola `osservazioni_esame` e affina limitazioni/segni da Step 1 prima delle fasi AI.
    Non modifica `disfunzioni_somatiche` (gestite da integra_ds_da_note_esame).
    """
    if not isinstance(soap, dict):
        return soap
    out = dict(soap)
    obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
    if not obj:
        obj = out.get("obiettivo") if isinstance(out.get("obiettivo"), dict) else {}
    obj = dict(obj or {})

    oxe: List[str] = []
    raw_oxe = obj.get("osservazioni_esame")
    if isinstance(raw_oxe, list):
        oxe = [str(x).strip() for x in raw_oxe if str(x).strip()]
    elif isinstance(raw_oxe, str) and raw_oxe.strip():
        oxe = _lines_to_bullets(raw_oxe)

    if isinstance(step1_parsed, dict):
        tg = step1_parsed.get("tart_gradi_espliciti")
        if isinstance(tg, list):
            for row in tg:
                s = str(row).strip()
                if s:
                    oxe.append(s)
        oxe.extend(_facts_to_objective_bullets(step1_parsed))

    segni = str(obj.get("segni_clinici") or "").strip()
    if segni:
        for line in _lines_to_bullets(segni):
            if line not in oxe and ":" in line:
                oxe.append(line)

    lim = str(obj.get("limitazioni_funzionali") or "").strip()
    if not lim and narrativa:
        m = re.search(
            r"(?is)valutazione\s+funzionale\s*:\s*(.*?)(?=\n\s*(?:VALUTAZIONE|PLAN|NOTE\s+OPERATORE)|\Z)",
            narrativa,
        )
        if m:
            body = m.group(1).strip()
            if body and not re.match(r"(?i)^\(nessun", body):
                lim = body

    obj["osservazioni_esame"] = _dedupe_bullets(oxe)
    if lim:
        obj["limitazioni_funzionali"] = lim
    out["objective"] = obj
    if "obiettivo" in out:
        out["obiettivo"] = obj
    return out
