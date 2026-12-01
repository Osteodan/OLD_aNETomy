# -*- coding: utf-8 -*-
"""
Light readability normalize for ``descrizione_sintomi`` / Sintomi riferiti.

Runs only when the text is *clearly* broken (telegraphic fragments, ASR mash,
region-label dumps). Deterministic — no LLM, no invented facts, no intentional
shortening of clinical content. Prefer prompt constraints; this is a safety net.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_RX_WORD = re.compile(r"[A-Za-zÀ-ÿ]{2,}")
_RX_BULLET_LINE = re.compile(r"(?m)^\s*[-*•]\s+\S")
_RX_REGION_LABEL = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s)|(?<=\n))(?:[-*•]\s*)?"
    r"(?:Cervicale|Lombare|Dorsale|Dorso-?lombare|Schiena|Sacrale|"
    r"Ginocchio|Anca|Coscia|Spalla|Mano|Piede|Caviglia|Mandibola|"
    r"Masticazione|ATM|Coccige|Collo|Torace|Addome|"
    r"Arto\s+(?:superiore|inferiore)|Quadro\s+generale)"
    r"(?:\s+(?:sinistr\w*|destr\w*|bilateral\w*))?\s*:\s*"
)
_RX_SLASH_PAIR = re.compile(
    r"(?i)\b[\wàèéìòù]{3,}(?:-[\wàèéìòù]{2,})?\s*/\s*[\wàèéìòù]{3,}(?:-[\wàèéìòù]{2,})?\b"
)
_RX_ASR_TIMESTAMP = re.compile(
    r"(?i)\b\d{1,2}:\d{2}(?::\d{2})?\b|\b(?:operatore|paziente)\s*:"
)
_RX_DEIXIS = re.compile(
    r"(?i)\b(?:io\s+(?:vedo|sto|che|ho|sono|faccio)|mi\s+(?:fa|sono|sento)|"
    r"quindi\s+sto|cio[eè]\s+io)\b"
)
_RX_TELEGRAPHIC_LEAD = re.compile(
    r"(?is)^\s*(?:Riferisce\s+)?Con\s+\w[\wàèéìòù\s,]{0,40},\s*quindi\b"
)
# Colloquio 248 / analisi 832: «Cervicale: A livello cervicale, a livello…»
_RX_LABEL_A_LIVELLO = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s)|(?<=\n))(?:[-*•]\s*)?"
    r"(?:Cervicale|Lombare|Dorsale|Dorso-?lombare|Schiena|Sacrale|"
    r"Ginocchio|Anca|Coscia|Spalla|Mano|Piede|Caviglia|Mandibola|"
    r"Masticazione|ATM|Coccige|Collo|Torace|"
    r"Arto\s+(?:superiore|inferiore)|Quadro\s+generale|"
    r"Mano\s+bilateral\w*|Piede\s+(?:sinistr\w*|destr\w*))"
    r"(?:\s+(?:sinistr\w*|destr\w*|bilateral\w*))?\s*:\s*"
    r"(?:A\s+livello\b|All[aeo]?\s+|Al\s+)"
)
_RX_DUP_A_LIVELLO = re.compile(
    r"(?i)\b(a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_DUP_ALLA_SEDE = re.compile(
    r"(?i)\b((?:al|alla|allo|ai|alle|nel|nella|nello|nei|nelle)\s+"
    r"[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)


def _token_count(text: str) -> int:
    return len(_RX_WORD.findall(text or ""))


def sintomi_prose_is_distretto_a_livello_mash(text: str) -> bool:
    """
    True for Distretto/A-livello mash the user rejects.

    Patterns: «Cervicale: A livello cervicale…», repeated «a livello X, a livello X»,
    or «Alla spalla, alla spalla» under region labels.
    """
    t = str(text or "").strip()
    if not t:
        return False
    if len(_RX_LABEL_A_LIVELLO.findall(t)) >= 1 and (
        len(_RX_REGION_LABEL.findall(t)) >= 2
        or len(_RX_DUP_A_LIVELLO.findall(t)) >= 1
        or len(_RX_DUP_ALLA_SEDE.findall(t)) >= 1
    ):
        return True
    # Triple (or more) echo even without Distretto: prefix
    if len(_RX_DUP_A_LIVELLO.findall(t)) >= 2:
        return True
    if len(_RX_DUP_ALLA_SEDE.findall(t)) >= 2 and len(_RX_REGION_LABEL.findall(t)) >= 1:
        return True
    return False


def collapse_a_livello_echoes(text: str) -> str:
    """Collapse «A livello X, a livello X» / «Alla spalla, alla spalla» echoes."""
    t = str(text or "")
    if not t.strip():
        return t
    prev = None
    for _ in range(6):
        if t == prev:
            break
        prev = t
        t = _RX_DUP_A_LIVELLO.sub(r"\1", t)
        t = _RX_DUP_ALLA_SEDE.sub(r"\1", t)
        t = re.sub(r"\s*,\s*,+", ", ", t)
        t = re.sub(r"[ \t]{2,}", " ", t)
        t = re.sub(r"\s+([.,;:])", r"\1", t)
    return t.strip()


def _looks_already_clinical_prose(text: str) -> bool:
    """
    True when S already reads as clinical prose (phased / Pipeline B).

    Region labels alone must not trigger a Distretto→A-livello rewrite.
    """
    t = str(text or "").strip()
    if len(t) < 120:
        return False
    n_period = t.count(".") + t.count("!") + t.count("?")
    if n_period < 2:
        return False
    n_tok = _token_count(t)
    if n_tok < 40:
        return False
    # Mean clause length after sentence split — prose has longer clauses
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    if not parts:
        return False
    avg = sum(len(p) for p in parts) / max(1, len(parts))
    return avg >= 55 or (n_period >= 3 and len(t) >= 400)


def sintomi_prose_looks_broken(text: str) -> bool:
    """
    True when ``descrizione_sintomi`` looks telegraphic / ASR-mashed / illegible.

    Conservative: good clinical prose must return False.
    """
    t = str(text or "").strip()
    if len(t) < 40:
        return False

    codes = sintomi_prose_break_codes(t)
    return bool(codes)


def sintomi_prose_break_codes(text: str) -> List[str]:
    """Structural break codes (empty = looks fine)."""
    t = str(text or "").strip()
    codes: List[str] = []
    if not t:
        return ["empty"]

    n_tok = max(1, _token_count(t))
    n_bullet = len(_RX_BULLET_LINE.findall(t))
    if n_bullet >= 3:
        codes.append("bullet_dump")

    n_lab = len(_RX_REGION_LABEL.findall(t))
    if n_lab >= 2:
        # Do not treat already-prose Distretto sections as "broken dump"
        # — region_labels rewrite via ripara produced «A livello» mash (832).
        if not _looks_already_clinical_prose(t):
            codes.append("region_labels")

    n_slash = len(_RX_SLASH_PAIR.findall(t))
    if n_slash >= 3 or (n_slash >= 2 and (n_slash / n_tok) >= 0.04):
        codes.append("slash_density")

    if _RX_ASR_TIMESTAMP.search(t):
        codes.append("asr_markers")

    if _RX_TELEGRAPHIC_LEAD.search(t):
        codes.append("telegraphic_lead")

    # Many short newline fragments without sentence punctuation.
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if len(lines) >= 5:
        short = sum(1 for ln in lines if len(ln) < 55 and not ln.endswith((".", "!", "?")))
        if short >= 4 and short / len(lines) >= 0.55:
            codes.append("fragment_lines")

    # Comma-chained telegraphic blob: few periods, many commas, deixis.
    n_period = t.count(".") + t.count("!") + t.count("?")
    n_comma = t.count(",")
    if (
        len(t) >= 180
        and n_period <= 1
        and n_comma >= 8
        and _RX_DEIXIS.search(t)
    ):
        codes.append("comma_telegraph")

    return codes


def _strip_region_label_prefix(chunk: str) -> str:
    s = str(chunk or "").strip()
    s = re.sub(r"^[-*•]\s*", "", s)
    s = _RX_REGION_LABEL.sub("", s, count=1).strip()
    return s


def _chunks_from_broken(text: str) -> List[str]:
    raw = str(text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    # Prefer line/bullet splits when present; else slash-ish / period splits.
    if "\n" in raw or _RX_BULLET_LINE.search(raw):
        parts = re.split(r"\n+|^\s*[-*•]\s+", raw, flags=re.M)
    else:
        parts = re.split(r"(?<=[.!?])\s+|(?<=;)\s+", raw)
    out: List[str] = []
    for p in parts:
        c = _strip_region_label_prefix(p)
        c = re.sub(r"\s+", " ", c).strip(" ;,")
        if not c:
            continue
        # Drop pure ASR speaker markers / timestamps alone.
        if _RX_ASR_TIMESTAMP.fullmatch(c) or len(c) < 3:
            continue
        out.append(c)
    return out


def _as_sentence(chunk: str) -> str:
    s = re.sub(r"\s+", " ", str(chunk or "")).strip(" ;,")
    if not s:
        return ""
    # Soften slash pairs into "e" for readability (no content drop).
    s = _RX_SLASH_PAIR.sub(
        lambda m: m.group(0).replace("/", " e ").replace("  ", " "),
        s,
    )
    s = re.sub(r"\s{2,}", " ", s).strip()
    if s[0].islower():
        s = s[0].upper() + s[1:]
    if s[-1] not in ".!?…":
        s = s + "."
    return s


def normalize_sintomi_prose_readable(
    text: str,
    *,
    force: bool = False,
    allow_region_labels_rewrite: bool = True,
) -> Tuple[str, List[str]]:
    """
    Rewrite clearly broken sintomi text into readable clinical prose sentences.

    Returns ``(text, codes)``. If not broken (and not ``force``), returns input
    unchanged with empty codes. Does not invent clinical facts; keeps chunk
    content, only joins/repunctuates and strips label/ASR wrappers.

    Never applies the region_labels→A-livello rewrite on already-prose S
    (``allow_region_labels_rewrite=False`` or prose heuristic). Always collapses
    a_livello echoes when present.
    """
    original = str(text or "")
    t = original.strip()
    codes = sintomi_prose_break_codes(t) if t else ["empty"]
    if not t:
        return original, codes

    # Light echo collapse is always safe (no invent, no Distretto rewrite).
    collapsed = collapse_a_livello_echoes(t)
    echo_only = collapsed != t

    if not force and not codes:
        if echo_only:
            return collapsed, ["a_livello_echo"]
        return original, []

    # Phased / already-prose: never run region_labels rewrite through raffina/
    # ripara (_de_mash_dominio_colon → «A livello…» mash, analisi 832).
    skip_region = (
        not allow_region_labels_rewrite
        or _looks_already_clinical_prose(t)
        or sintomi_prose_is_distretto_a_livello_mash(t)
    )
    effective_codes = list(codes)
    if skip_region and "region_labels" in effective_codes:
        effective_codes = [c for c in effective_codes if c != "region_labels"]
        if not effective_codes and not force:
            if echo_only:
                return collapsed, ["a_livello_echo", "region_labels_skipped"]
            return original, []

    if not force and not effective_codes:
        if echo_only:
            return collapsed, ["a_livello_echo"]
        return original, []

    work = collapsed if echo_only else t
    chunks = _chunks_from_broken(work)
    if not chunks:
        return (collapsed, ["a_livello_echo"]) if echo_only else (original, codes)

    sentences = [_as_sentence(c) for c in chunks]
    sentences = [s for s in sentences if s]
    if not sentences:
        return (collapsed, ["a_livello_echo"]) if echo_only else (original, codes)

    # One paragraph of continuous prose (readable; no telegram newlines).
    out = " ".join(sentences)
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    out = re.sub(r"([.!?]){2,}", r"\1", out)

    try:
        from core.soap_s_organizzazione import raffina_prosa_sintomi_referto

        out = raffina_prosa_sintomi_referto(out) or out
    except Exception:
        pass
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        out = ripara_sintassi_prosa_clinica(out) or out
    except Exception:
        pass

    out = collapse_a_livello_echoes(out.strip())
    # Guard: never return Distretto/A-livello mash or empty / near-empty.
    if sintomi_prose_is_distretto_a_livello_mash(out):
        return (collapsed, list(codes) + ["mash_refused"]) if echo_only else (
            original,
            list(codes) + ["mash_refused"],
        )
    if _token_count(out) < 4:
        return original, codes
    if _token_count(out) < int(_token_count(t) * 0.25) and _token_count(t) >= 20:
        return original, codes
    return out, effective_codes or codes


def apply_sintomi_prose_normalize_on_soap(
    soap: Dict[str, Any],
    *,
    force: bool = False,
) -> int:
    """
    Normalize ``subjective.descrizione_sintomi`` when clearly broken.

    Skips operator-locked S. On ``_soap_phased`` / already-prose S: only collapse
    a_livello echoes — never Distretto→A-livello rewrite. Returns 1 if changed.
    """
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    if sub.get("sintomi_riferiti_operatore") or sub.get("descrizione_sintomi_operatore"):
        return 0
    ds = str(sub.get("descrizione_sintomi") or "")
    if not ds.strip():
        return 0
    phased = bool(soap.get("_soap_phased"))
    # Never launder inventory/ASR telegraphic mash into a "readable success".
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_browser_grezzo_mash

        # Distretto/A-livello mash: demash via polish/de_mash (no invent);
        # never the old region_labels→raffina path that amplified echoes.
        if sintomi_prose_is_distretto_a_livello_mash(ds):
            fixed = collapse_a_livello_echoes(ds)
            try:
                from core.soap_pipeline_b.polish_prosa_s import (
                    polish_descrizione_sintomi_b,
                )

                fixed2 = polish_descrizione_sintomi_b(fixed) or fixed
                if fixed2.strip():
                    fixed = fixed2.strip()
            except Exception:
                pass
            fixed = collapse_a_livello_echoes(fixed)
            still_mash = sintomi_prose_is_distretto_a_livello_mash(fixed)
            try:
                from core.soap_extract_quality import (
                    descrizione_sintomi_e_a_livello_echo_mash,
                )

                still_mash = still_mash or descrizione_sintomi_e_a_livello_echo_mash(
                    fixed
                )
            except Exception:
                pass
            if fixed.strip() and fixed.strip() != ds.strip() and not still_mash:
                sub["descrizione_sintomi"] = fixed
                logger.info(
                    "sintomi_prose_normalize codes=distretto_a_livello_demash "
                    "chars=%s→%s",
                    len(ds),
                    len(fixed),
                )
                return 1
            soap["_soap_s_mash_normalize_refused"] = True
            soap["_soap_s_distretto_a_livello_mash"] = True
            if fixed.strip() and fixed.strip() != ds.strip():
                # Keep partial echo collapse even if mash remains (gate refuses).
                sub["descrizione_sintomi"] = fixed
                logger.warning(
                    "sintomi_prose_normalize partial demash still mash (chars=%s→%s)",
                    len(ds),
                    len(fixed),
                )
                return 1
            logger.warning(
                "sintomi_prose_normalize refuse Distretto/A-livello mash (chars=%s)",
                len(ds),
            )
            return 0
        if descrizione_sintomi_e_browser_grezzo_mash(ds):
            soap["_soap_s_mash_normalize_refused"] = True
            logger.warning(
                "sintomi_prose_normalize refuse mash laundry (chars=%s)",
                len(ds),
            )
            return 0
    except Exception:
        pass
    new_ds, codes = normalize_sintomi_prose_readable(
        ds,
        force=force,
        allow_region_labels_rewrite=not phased,
    )
    if not codes and not force:
        return 0
    if new_ds.strip() == ds.strip():
        return 0
    try:
        from core.soap_extract_quality import descrizione_sintomi_e_browser_grezzo_mash

        if sintomi_prose_is_distretto_a_livello_mash(new_ds) or (
            descrizione_sintomi_e_browser_grezzo_mash(new_ds)
        ):
            soap["_soap_s_mash_normalize_refused"] = True
            if sintomi_prose_is_distretto_a_livello_mash(new_ds):
                soap["_soap_s_distretto_a_livello_mash"] = True
            logger.warning(
                "sintomi_prose_normalize refuse post-normalize mash (chars=%s)",
                len(new_ds),
            )
            return 0
    except Exception:
        pass
    sub["descrizione_sintomi"] = new_ds
    logger.info(
        "sintomi_prose_normalize codes=%s chars=%s→%s",
        ",".join(codes) or "force",
        len(ds),
        len(new_ds),
    )
    return 1
