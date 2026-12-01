# -*- coding: utf-8 -*-
"""
Soft deterministic grammar micro-pass for SOAP Subjective (S).

Runs after Pipeline B / browser_grezzo S is accepted. Banal polish only:
mid-caps after comma, space after punctuation, small glued-stem allowlist,
paren noise like «(altro centro)».

Never HARD FAIL / not-persistable. Never invents clinical content.
Never requires domain coverage or length Jaccard.
Prefer leave text unchanged if unsure (unknown mash stays).
"""
from __future__ import annotations

import logging
import re
from typing import Any, List, Tuple

logger = logging.getLogger(__name__)

# Privacy / clinic paren noise (minimal; fuller scrub via existing helper).
_RX_ALTRO_CENTRO_PAREN = re.compile(
    r"(?i)\(\s*altro\s+centro\s*\)"
)

# Small allowlist: known clinical stem + adjective/participle glued by ASR.
# Split only — never drop, never invent.
_RX_GLUED_ALLOWLIST = re.compile(
    r"(?i)\b(?P<a>"
    r"mare|collo|capo|dolore|fastidio|ginocchio|spalla|piede|mano|"
    r"lombare|cervicale|anca|schiena|vertigine|vertigini"
    r")(?P<b>"
    r"bloccato|bloccata|bloccati|limitato|limitata|ridotto|ridotta|"
    r"doloroso|dolorosa|infiammato|infiammata|gonfio|gonfia|"
    r"sinistro|sinistra|destro|destra"
    r")\b"
)

_RX_SPACE_AFTER_PUNCT = re.compile(r"([.!?:,;])(?=[A-Za-zÀ-ÖØ-öø-ÿ])")
_RX_MULTI_SPACE = re.compile(r"[ \t]{2,}")

# Soft mid-caps after comma/semicolon: closed-class + common participles only.
# Leave other Title-case alone (possible proper nouns / drugs) — prefer unchanged.
_RX_SOFT_MIDCAP_AFTER_COMMA = re.compile(
    r"([,;])\s+(?P<w>"
    r"(?:Un|Una|Uno|Anche|Poi|Quindi|Inoltre|Però|Pero|Mentre|"
    r"Quando|Dove|Come|Se|Ma|Perché|Perche|Così|Cosi|Cosicché|"
    r"Peggiorat\w*|Migliorat\w*|Associat\w*|Present\w*|Compars\w*|"
    r"Insor\w*|Localizzat\w*|Aumentat\w*|Ridott\w*|Riferit\w*|"
    r"Descritt\w*|Segnalat\w*|Lamentat\w*|Risolt\w*|Persist\w*|Contin\w*|"
    r"Dal|Dalla|Dallo|Dai|Dalle|Dopo|Prima|Durante|Secondo|Circa|"
    r"Con|Per|Su|Tra|Fra|Da|In|A|Ad|"
    r"La|Il|Lo|Le|I|Gli|Di|Del|Della|Dello|Dei|Degli|Delle|"
    r"Sente|Sentiva|Ha|Aveva|"
    r"Gennaio|Febbraio|Marzo|Aprile|Maggio|Giugno|Luglio|Agosto|"
    r"Settembre|Ottobre|Novembre|Dicembre"
    r"))\b"
)


def light_grammar_s(text: str) -> Tuple[str, bool]:
    """
    Soft grammar pass on one S string.

    Returns (text, changed). Idempotent on good prose. Never raises for mash.
    """
    s0 = str(text or "")
    if not s0.strip():
        return s0, False

    s = s0

    # 1) Paren noise «(altro centro)» — prefer shared helper, then minimal regex.
    try:
        from core.sintomi_riferiti_narrativa import depura_artefatti_privacy_altro_centro

        s2 = depura_artefatti_privacy_altro_centro(s)
        if s2 is not None:
            s = s2
    except Exception:
        pass
    s = _RX_ALTRO_CENTRO_PAREN.sub(" ", s)

    # 2) Mid-caps after comma (existing helper + soft expanded allowlist).
    try:
        from core.soap_extract_quality import _minuscola_dopo_virgola

        s = _minuscola_dopo_virgola(s)
    except Exception:
        pass
    s = _soft_midcaps_after_comma(s)

    # 3) Known glued ASR stems → split with space (allowlist only).
    s = _RX_GLUED_ALLOWLIST.sub(r"\g<a> \g<b>", s)

    # 4) Space after punctuation when missing.
    s = _RX_SPACE_AFTER_PUNCT.sub(r"\1 ", s)
    s = _RX_MULTI_SPACE.sub(" ", s)
    s = re.sub(r"\s+([,.!?;:])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()

    # 5) Restore sentence capitals after .!?
    s = _restore_sentence_caps(s)

    changed = s != s0.strip()
    return s, changed


def _soft_midcaps_after_comma(text: str) -> str:
    """Lowercase known mid-sentence Capitals after ,/; — leave unknowns."""

    def _repl(m: re.Match) -> str:
        w = m.group("w")
        return f"{m.group(1)} {w[0].lower()}{w[1:]}"

    return _RX_SOFT_MIDCAP_AFTER_COMMA.sub(_repl, str(text or ""))


def _restore_sentence_caps(text: str) -> str:
    parts = re.split(r"(?<=[.!?])\s+", str(text or ""))
    fixed: List[str] = []
    for i, p in enumerate(parts):
        p = p.strip()
        if not p:
            continue
        if i == 0 or (fixed and fixed[-1][-1:] in ".!?"):
            if p[0].islower():
                p = p[0].upper() + p[1:]
        fixed.append(p)
    return " ".join(fixed).strip()


def apply_s_light_grammar_on_soap(soap: Any) -> bool:
    """
    Apply soft grammar to subjective fields already accepted.

    Mutates soap in place. Returns True if any field changed.
    Never sets mash / not-persistable / coverage incomplete flags.
    """
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return False

    changed_any = False
    details: List[str] = []

    for key in ("descrizione_sintomi", "storia_clinica"):
        raw = sub.get(key)
        if not isinstance(raw, str) or not raw.strip():
            continue
        out, hit = light_grammar_s(raw)
        if hit and out:
            sub[key] = out
            changed_any = True
            details.append(key)

    if changed_any:
        soap["subjective"] = sub
        soap["_soap_s_light_grammar_applied"] = True
        soap["_soap_s_light_grammar_fields"] = details
        # Explicitly do NOT touch persistability / mash / coverage flags.
        logger.debug(
            "S light grammar applied on %s (soft only, no hard-fail)",
            details,
        )
    return changed_any
