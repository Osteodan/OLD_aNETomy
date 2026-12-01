# -*- coding: utf-8 -*-
"""Gate qualità narrativa Step 1 (pre-persistenza), allineato a aNETomy Copia."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RE_STEP1_PROBLEMA_N_LEAK = re.compile(
    r"(?i)(?:\{\s*\"?problema_n|problema_n\.?\s*:|\"problema_n\"|\{problema_n)"
)

_RX_ASR_GARBAGE_COMBATTE = re.compile(r"(?i)\bpaziente\s+combatte\b")

_RX_SPECIALISTA_SPAM = re.compile(r"(?i)\bspecialist\w*\b")


def _narrativa_sembrerebbe_json_leak(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if t.startswith("{") or t.startswith("```"):
        return True
    low = t.lower()
    markers = (
        '"facts"',
        '"narrativa_clinica_estratta"',
        "narrativa_clinica_estratta.:",
        '"estratto_strutturato"',
        '"pre_soap"',
        '"uncertain_items"',
    )
    return any(m in low for m in markers)


def _estratto_has_clinical_content(parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(parsed, dict):
        return False
    es = parsed.get("estratto_strutturato")
    if not isinstance(es, dict):
        return False
    for key, val in es.items():
        if isinstance(val, list) and any(str(x).strip() for x in val):
            return True
        if isinstance(val, str) and val.strip():
            return True
    return False


def _step1_has_problema_n_leak(narr: str) -> bool:
    t = (narr or "").strip()
    if not t:
        return False
    if _RE_STEP1_PROBLEMA_N_LEAK.search(t):
        return True
    if "problema_n" in t.lower() and ("{" in t or "descrizione" in t.lower()):
        return True
    return False


def _narrativa_ha_loop_ripetitivo(text: str) -> bool:
    from collections import Counter

    def _norm(ln: str) -> str:
        s = re.sub(r"^[-*•\s]+", "", (ln or "").strip().lower())
        return re.sub(r"\s+", " ", s)[:160]

    lines = [
        _norm(ln)
        for ln in (text or "").replace("\r\n", "\n").split("\n")
        if ln.strip().startswith("-")
    ]
    if len(lines) < 6:
        return False
    common, n = Counter(lines).most_common(1)[0]
    return bool(common) and n >= 4


def validate_step1_output_gate(
    narr: str,
    parsed: Optional[Dict[str, Any]],
    *,
    finish_reason: Optional[str] = None,
    parse_ok: Optional[bool] = None,
    min_narr_chars: Optional[int] = None,
    max_narr_chars: Optional[int] = None,
    max_specialista_mentions: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Gate pre-persistenza Step 1: parse, sezioni S/O/A/P, assenza leak, qualità narrativa.
    Ritorna {ok: bool, errors: [...], warnings: [...]}.
    """
    errors: List[str] = []
    warnings: List[str] = []

    try:
        from core.config import Config as _Cfg

        if min_narr_chars is None:
            min_narr_chars = int(getattr(_Cfg, "STEP1_MIN_NARRATIVA_CHARS", 500) or 500)
        if max_narr_chars is None:
            max_narr_chars = int(getattr(_Cfg, "STEP1_MAX_NARRATIVA_CHARS", 6000) or 6000)
        if max_specialista_mentions is None:
            max_specialista_mentions = int(
                getattr(_Cfg, "STEP1_MAX_SPECIALISTA_MENTIONS", 4) or 4
            )
    except Exception:
        min_narr_chars = min_narr_chars if min_narr_chars is not None else 500
        max_narr_chars = max_narr_chars if max_narr_chars is not None else 6000
        max_specialista_mentions = (
            max_specialista_mentions if max_specialista_mentions is not None else 4
        )

    narr_clean = (narr or "").strip()
    parsed_ok = isinstance(parsed, dict)
    if parse_ok is False or (parse_ok is None and not parsed_ok and not narr_clean):
        if not narr_clean:
            errors.append("JSON non parsato o struttura invalida")
    if not narr_clean:
        errors.append("narrativa_clinica_estratta vuota")
    elif len(narr_clean) < max(1, int(min_narr_chars or 500)):
        errors.append(
            f"narrativa troppo corta ({len(narr_clean)} caratteri, minimo {min_narr_chars})"
        )
    elif len(narr_clean) > max(1, int(max_narr_chars or 6000)):
        errors.append(
            f"narrativa oltre il limite ({len(narr_clean)} caratteri, massimo {max_narr_chars})"
        )

    u = narr_clean.upper()
    facts_n = 0
    if isinstance(parsed, dict) and isinstance(parsed.get("facts"), list):
        facts_n = sum(
            1
            for f in parsed["facts"]
            if isinstance(f, dict) and str(f.get("testo") or f.get("label") or "").strip()
        )
    estratto_ok = _estratto_has_clinical_content(parsed)
    section_checks = (
        ("S (ANAMNESI/Soggettivo)", "ANAMNESI" in u or "SOGGETTIVO" in u),
        ("O (OBIETTIVO)", "OBIETTIVO" in u),
        ("A (VALUTAZIONE/Assessment)", "VALUTAZIONE" in u or "ASSESSMENT" in u),
        ("P (PLAN)", "PLAN" in u),
    )
    missing_sections = [label for label, present in section_checks if narr_clean and not present]
    if missing_sections:
        if facts_n > 0 and ("ANAMNESI" in u or "SOGGETTIVO" in u):
            warnings.append(
                "sezioni narrativa incomplete — facts presenti: "
                + ", ".join(missing_sections[:3])
            )
        elif estratto_ok:
            warnings.append(
                "sezioni narrativa incomplete — estratto strutturato presente: "
                + ", ".join(missing_sections[:3])
            )
        else:
            for label in missing_sections:
                errors.append(f"sezione mancante: {label}")

    if narr_clean and _step1_has_problema_n_leak(narr_clean):
        errors.append("leak Step 2: pattern problema_n nella narrativa")
    if narr_clean and _narrativa_sembrerebbe_json_leak(narr_clean):
        errors.append("narrativa sembra leak JSON Step 2")

    fr = (finish_reason or "").strip().upper()
    if fr == "MAX_TOKENS":
        if facts_n > 0 or len(narr_clean) >= max(1, int(min_narr_chars or 500)):
            warnings.append(
                "risposta troncata (MAX_TOKENS) — contenuto parzialmente recuperato"
            )
        else:
            errors.append("risposta troncata (finish_reason=MAX_TOKENS)")

    if narr_clean:
        try:
            from core.step1_sanitize import is_degenerate

            if is_degenerate(narr_clean):
                errors.append("narrativa degenerata (loop ripetitivo)")
        except Exception:
            if _narrativa_ha_loop_ripetitivo(narr_clean):
                errors.append("narrativa degenerata (bullet ripetuti)")

        if _RX_ASR_GARBAGE_COMBATTE.search(narr_clean):
            errors.append("frammento ASR non clinico (paziente combatte)")

        n_spec = len(_RX_SPECIALISTA_SPAM.findall(narr_clean))
        if n_spec > max(1, int(max_specialista_mentions or 4)):
            errors.append(
                f"ripetizione eccessiva «specialista» ({n_spec} occorrenze, max {max_specialista_mentions})"
            )

    result = {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}
    try:
        from core.soap_step1_invariants import merge_invariant_gate_result

        result = merge_invariant_gate_result(result, narr_clean)
    except Exception:
        pass
    return result
