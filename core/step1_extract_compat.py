# -*- coding: utf-8 -*-
"""API legacy facts/v1 per enrich, test e moduli satellite (Step 1 REF = estratto_strutturato)."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

_PLACEHOLDER_TRASCRIZIONE = "(Nessun dato clinico esplicito in seduta per questa sezione.)"

_RX_LABS = re.compile(
    r"\b(psa|pcr|ves|emocromo|uricemia|creatinin[ae]|glicemi[ae]|hba1c|colesterolo|hdl|ldl)\b",
    re.I,
)
_RX_IMAGING = re.compile(
    r"\b(tac|tc\b|risonanza|rm\b|rx\b|radiografi[ae]|ecodoppler|doppler)\b",
    re.I,
)
_RX_PLAN = re.compile(
    r"\b(proposta|consigli|eserciz|stretching|mobilizz|rivalutaz|visita\s+\w+)\b",
    re.I,
)
_RX_HEDGE = re.compile(
    r"\b(possibile|probabile|potrebbe|ipotesi|impressione|sembra|focus\s+sulla)\b",
    re.I,
)
_RX_VITALS = re.compile(
    r"\b(altezza|peso|bmi|pressione\b|battit[oi]|frequenza\s+cardiaca)\b",
    re.I,
)


def _norm_fact_key(text: str) -> str:
    s = str(text or "").strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()


def _fact_bucket_soap(sezione_soap_probabile: str, tipo: str) -> str:
    s = (sezione_soap_probabile or "").strip().upper()
    if s in ("S", "O", "P", "A"):
        return s
    t = (tipo or "").strip().lower()
    if t in ("reperto_obiettivo", "esame_o_referto", "valutazione_funzionale"):
        return "O"
    if t in ("piano_esplicito", "piano"):
        return "P"
    if t in ("assessment", "ipotesi"):
        return "A"
    return "S"


def normalize_step1_fact_meta(
    testo: str,
    tipo: str = "",
    sezione: str = "",
    temporalita: str = "incerto",
) -> Tuple[str, str, str]:
    t = (testo or "").strip()
    tipo_l = (tipo or "altro").strip().lower() or "altro"
    sez = (sezione or "").strip().upper()
    temp = (temporalita or "incerto").strip().lower() or "incerto"
    if _RX_HEDGE.search(t):
        return tipo_l, sez, temp
    if _RX_LABS.search(t) or _RX_IMAGING.search(t):
        return "esame_o_referto", "O", temp
    if _RX_PLAN.search(t):
        return "piano_esplicito", "P", temp
    if not sez:
        sez = _fact_bucket_soap("", tipo_l)
    return tipo_l, sez, temp


def dedup_and_cap_facts(facts, *, cap: int = 60) -> list:
    if not isinstance(facts, list):
        return []
    out: List[Dict[str, Any]] = []
    seen: set = set()
    max_cap = max(1, int(cap or 1))
    for item in facts:
        if not isinstance(item, dict):
            continue
        testo = str(item.get("testo") or item.get("label") or item.get("text") or "").strip()
        if not testo:
            continue
        key = _norm_fact_key(testo)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
        if len(out) >= max_cap:
            break
    return out


def synthesize_narrativa_from_parsed_step1(parsed: Optional[Dict[str, Any]]) -> str:
    if not isinstance(parsed, dict):
        return ""
    try:
        from core.clinical_extract_step1 import (
            _clinical_medical_reasoning_to_text,
            _estratto_strutturato_has_content,
            _narrativa_da_estratto_strutturato,
        )

        if _estratto_strutturato_has_content(parsed):
            sn = (_narrativa_da_estratto_strutturato(parsed) or "").strip()
            if sn:
                cmr = (_clinical_medical_reasoning_to_text(parsed) or "").strip()
                if cmr and "### Clinical Medical Reasoning" not in sn:
                    return f"{sn}\n\n{cmr}"
                return sn
    except Exception:
        pass
    lines: List[str] = []
    facts = parsed.get("facts") or []
    if isinstance(facts, list):
        sint, obj = [], []
        for it in facts:
            if not isinstance(it, dict):
                continue
            tx = str(it.get("testo") or "").strip()
            if not tx:
                continue
            bucket = _fact_bucket_soap(str(it.get("sezione_soap_probabile") or ""), str(it.get("tipo") or ""))
            (obj if bucket == "O" else sint).append(tx)
        if sint:
            lines.append("ANAMNESI (Soggettivo):")
            lines.append("Sintomi riferiti: " + "; ".join(sint[:12]))
        if obj:
            lines.append("\nOBIETTIVO (se eseguito):")
            lines.append("Palpazione TART: " + "; ".join(obj[:12]))
    return "\n".join(lines).strip()


def looks_truncated_json(txt: str) -> bool:
    t = (txt or "").strip()
    if not t or "{" not in t:
        return False
    try:
        json.loads(t)
        return False
    except json.JSONDecodeError:
        return True


def recover_truncated_step1_json(raw: str) -> Optional[Dict[str, Any]]:
    t = (raw or "").strip()
    if not t:
        return None
    suffixes = (
        "",
        "]",
        "}]",
        "]}",
        "}",
        "[]}",
        '[], "excluded_noise": []}',
        '[], "excluded_noise": [], "clinical_facts": []}',
        '[]}, "clinical_facts": []}',
    )
    candidates = [t]
    trimmed = re.sub(r',\s*"[^"]*"\s*:\s*$', "", t)
    trimmed = re.sub(r",\s*$", "", trimmed)
    if trimmed and trimmed != t:
        candidates.append(trimmed)
    for base in candidates:
        for suffix in suffixes:
            try:
                data = json.loads(base + suffix)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                continue
    try:
        from core.clinical_extract_step1 import extract_step1_json_slice

        js, start, end = extract_step1_json_slice(raw)
        if start >= 0 and js:
            data = json.loads(js)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return None
