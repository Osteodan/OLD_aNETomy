# -*- coding: utf-8 -*-
"""
Assessment-only evidence scrub for problemi / ipotesi.

Targets (Daniele residuals, no #33 O/A laterality scrubbers):
- Drop or demote invented «tunnel carpale» / CTS when S+grezzo lack evidence.
- Resolve or strip unresolved nested ``(lato?)`` in Assessment problemi when
  S has clear laterality (or strip when no district laterality needed).

Does **not** rewrite Subjective. Does **not** auto-promote into terapie/P.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_CTS = re.compile(
    r"(?i)\b(?:sindrome\s+del\s+)?tunnel\s+carpale|\bCTS\b|"
    r"sindrome\s+del\s+canale\s+carpale"
)
_RX_CTS_EVIDENCE = re.compile(
    r"(?i)\b(?:tunnel\s+carpale|CTS|canale\s+carpale|neurograf|elettromiograf|"
    r"neuropatia\s+(?:del\s+)?mediano)\b"
)
_RX_LATERALITA_INCERTA = re.compile(r"\(\s*lato\s*\?\s*\)", re.I)
_RX_LAT_SIN = re.compile(r"(?i)\b(?:sinistr\w*|\bsx\b)\b")
_RX_LAT_DES = re.compile(r"(?i)\b(?:destr\w*|\bdx\b)\b")
_RX_MANO = re.compile(r"(?i)\b(?:mano|mani|polso)\b")


def _blob_s(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    parts: List[str] = []
    for k in (
        "descrizione_sintomi",
        "storia_clinica",
        "fattori_aggravanti",
        "fattori_allevianti",
    ):
        v = (sub or {}).get(k)
        if isinstance(v, list):
            parts.extend(str(x) for x in v if str(x).strip())
        elif v:
            parts.append(str(v))
    return " ".join(parts)


def _evidence_blob(soap: Dict[str, Any], transcript: str = "") -> str:
    return " ".join(
        p
        for p in (_blob_s(soap), str(transcript or ""), str(soap.get("_trascrizione_riferimento") or ""))
        if p
    )


def cts_supported_by_evidence(evidence: str) -> bool:
    """True only if grezzo/S explicitly attests tunnel/CTS (not bare parestesia mano)."""
    return bool(_RX_CTS_EVIDENCE.search(str(evidence or "")))


def _resolve_or_strip_lato_incerto(text: str, evidence: str) -> str:
    """
    Nested ``(mano addormentata (lato?))`` / trailing ``(lato?)``:
    fill from evidence laterality when clear; else strip marker (Assessment only).
    """
    s = str(text or "")
    if not s or not _RX_LATERALITA_INCERTA.search(s):
        return s

    def _side_near_mano(blob: str) -> str:
        # Prefer side near mano/polso
        for m in _RX_MANO.finditer(blob):
            win = blob[max(0, m.start() - 40) : min(len(blob), m.end() + 40)]
            if _RX_LAT_SIN.search(win) and not _RX_LAT_DES.search(win):
                return "sinistra"
            if _RX_LAT_DES.search(win) and not _RX_LAT_SIN.search(win):
                return "destra"
        # Global unambiguous side
        has_s = bool(_RX_LAT_SIN.search(blob))
        has_d = bool(_RX_LAT_DES.search(blob))
        if has_s and not has_d:
            return "sinistra"
        if has_d and not has_s:
            return "destra"
        return ""

    side = _side_near_mano(evidence)
    if side:
        # Replace innermost (lato?) with attested side word when about mano
        s2 = _RX_LATERALITA_INCERTA.sub(side, s, count=1)
        # Tidy «(mano addormentata sinistra)» vs double paren noise
        s2 = re.sub(r"\(\s*([^()]{2,60}?)\s+" + re.escape(side) + r"\s*\)", rf"(\1 {side})", s2)
        return s2
    # No clear laterality in S/grezzo → drop unresolved marker (don't invent side)
    s2 = _RX_LATERALITA_INCERTA.sub("", s)
    s2 = re.sub(r"\(\s*\)", "", s2)
    s2 = re.sub(r"\s{2,}", " ", s2)
    s2 = re.sub(r"\s+([,.;)])", r"\1", s2)
    return s2.strip(" ,;")


def _item_text(item: Any) -> str:
    if isinstance(item, dict):
        return str(
            item.get("descrizione")
            or item.get("testo")
            or item.get("ipotesi")
            or item.get("label")
            or ""
        ).strip()
    return str(item or "").strip()


def scrub_assessment_problemi_evidence(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
) -> Dict[str, int]:
    """
    Assessment-only: demote unsupported CTS; resolve/strip ``(lato?)``.

    Returns stats counters.
    """
    stats = {
        "cts_dropped_problemi": 0,
        "cts_demoted_ipotesi": 0,
        "lato_resolved_or_stripped": 0,
        "changed": 0,
    }
    if not isinstance(soap, dict):
        return stats
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return stats
    evidence = _evidence_blob(soap, transcript)
    cts_ok = cts_supported_by_evidence(evidence)

    # --- problemi_clinici ---
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list) and pc:
        kept: List[Any] = []
        for item in pc:
            if not isinstance(item, dict):
                kept.append(item)
                continue
            desc = _item_text(item)
            if not desc:
                continue
            if _RX_CTS.search(desc) and not cts_ok:
                stats["cts_dropped_problemi"] += 1
                stats["changed"] = 1
                continue
            new_desc = _resolve_or_strip_lato_incerto(desc, evidence)
            if new_desc != desc:
                item = dict(item)
                item["descrizione"] = new_desc
                stats["lato_resolved_or_stripped"] += 1
                stats["changed"] = 1
            if new_desc.strip():
                kept.append(item)
        ass["problemi_clinici"] = kept

    # --- ipotesi_diagnostiche: keep as hypo only if CTS unsupported (don't invent in problemi) ---
    ip = ass.get("ipotesi_diagnostiche")
    if isinstance(ip, list) and ip:
        cleaned_ip: List[Any] = []
        for item in ip:
            text = _item_text(item)
            if not text:
                continue
            if _RX_CTS.search(text) and not cts_ok:
                # Demote: drop invent from ipotesi too when zero evidence
                # (keeps A honest; operator can add CTS manually if confirmed)
                stats["cts_demoted_ipotesi"] += 1
                stats["changed"] = 1
                continue
            new_t = _resolve_or_strip_lato_incerto(text, evidence)
            if new_t != text:
                stats["lato_resolved_or_stripped"] += 1
                stats["changed"] = 1
            if isinstance(item, dict):
                row = dict(item)
                for k in ("descrizione", "testo", "ipotesi", "label"):
                    if k in row and row.get(k):
                        row[k] = new_t
                        break
                else:
                    row["descrizione"] = new_t
                if new_t.strip():
                    cleaned_ip.append(row)
            else:
                if new_t.strip():
                    cleaned_ip.append(new_t)
        ass["ipotesi_diagnostiche"] = cleaned_ip

    if stats["changed"]:
        soap["assessment"] = ass
        soap["_soap_assessment_problemi_evidence_scrub"] = True
    return stats


def gate_promote_ipotesi_to_problema(
    hypo_text: str,
    *,
    evidence: str,
) -> Tuple[bool, str]:
    """
    Return (allow_promote, cleaned_text) for ``_compila_problemi_da_ipotesi_se_vuoto``.
    Blocks unsupported CTS invent.
    """
    t = str(hypo_text or "").strip()
    if not t:
        return False, ""
    if _RX_CTS.search(t) and not cts_supported_by_evidence(evidence):
        return False, t
    t2 = _resolve_or_strip_lato_incerto(t, evidence)
    return bool(t2.strip()), t2
