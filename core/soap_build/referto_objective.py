# -*- coding: utf-8
"""Estrazione esiti strumentali (RM, gait, carico) da colloquio-referto integrato → O."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.colloquio_referto_sintomi import split_preambolo_e_referti

_RX_RM_LEVEL = re.compile(
    r"(?i)(?:livello\s+)?(L\d(?:\s*[-–]\s*L?\d+)?|L\d\s*-\s*S\d)\s*[:.]?\s*([^.\n]{8,200})"
)
_RX_GAIT_METRIC = re.compile(
    r"(?i)^[\*\-\s]*(.{5,120}?):\s*(.+?)(?:\.|$)"
)
_RX_GAIT_KEY = re.compile(
    r"(?i)\b("
    r"velocit[aà]\s+del\s+cammino|cadenza|asimmetri\w*\s+(?:della\s+)?(?:lunghezza|velocit|passo)|"
    r"variabilit[aà]|zoppia|percentile|pci\b|indice\s+di\s+"
    r")\b"
)
_RX_LOAD_KEY = re.compile(
    r"(?i)\b("
    r"prova\s+di\s+carico|salita|discesa|tolleranza\s+al\s+carico|"
    r"fatica\s+neuromuscolare|instabilit[aà]\s+del\s+passo"
    r")\b"
)
_RX_INSTRUMENTAL_LINE = re.compile(
    r"(?i)\b("
    r"protrusione\s+discale|ernia\s+discale|emangioma|edema\s+radicol|"
    r"compressione\s+(?:diretta\s+)?sulla\s+radice|"
    r"asimmetri\w*|percentile|passi/min|stature/s|"
    r"controllo\s+motorio|fase\s+di\s+volo|swing"
    r")\b"
)


def _dedupe_lines(lines: List[str], *, max_n: int = 16) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in lines:
        s = re.sub(r"\s+", " ", str(raw or "").strip())
        if len(s) < 12:
            continue
        k = s.lower()[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(s if s.endswith(".") else s + ".")
        if len(out) >= max_n:
            break
    return out


def _righe_da_step1_estratto(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(step1_parsed, dict):
        return []
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return []
    out: List[str] = []
    for key in (
        "storia_recente_problema_attuale",
        "esami_referti_citati",
        "sintomi_attuali",
    ):
        for line in estr.get(key) or []:
            s = str(line or "").strip()
            if s and _RX_INSTRUMENTAL_LINE.search(s):
                out.append(s)
    return out


def _righe_da_corpo_referto(referto: str) -> Tuple[List[str], List[str], List[str]]:
    """Ritorna (rm_righe, gait_righe, carico_righe)."""
    rm: List[str] = []
    gait: List[str] = []
    carico: List[str] = []
    if not referto.strip():
        return rm, gait, carico

    for m in _RX_RM_LEVEL.finditer(referto):
        level = m.group(1).strip()
        desc = re.sub(r"\s+", " ", m.group(2).strip())
        if desc:
            rm.append(f"RM {level}: {desc}.")

    for line in referto.replace("\r\n", "\n").split("\n"):
        s = line.strip().lstrip("*-• ")
        if not s or len(s) < 15:
            continue
        if _RX_GAIT_KEY.search(s):
            gait.append(s.rstrip(".") + ".")
        if _RX_LOAD_KEY.search(s):
            carico.append(s.rstrip(".") + ".")
        gm = _RX_GAIT_METRIC.match(s)
        if gm and _RX_GAIT_KEY.search(gm.group(1)):
            gait.append(f"{gm.group(1).strip()}: {gm.group(2).strip()}.")

    return rm, gait, carico


def estrai_esiti_strumentali_referto(
    transcript: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[str]]:
    """
    Esiti oggettivi strumentali (non palpazione) da referto integrato.

    Ritorna dict con chiavi ``segni_clinici``, ``limitazioni_funzionali``, ``osservazioni_esame``.
    """
    _, referto = split_preambolo_e_referti(transcript or "")
    rm, gait, carico = _righe_da_corpo_referto(referto)
    step1_lines = _righe_da_step1_estratto(step1_parsed)

    for s in step1_lines:
        sl = s.lower()
        if "rm" in sl or "ernia" in sl or "protrusione" in sl or "l5" in sl or "l4" in sl:
            rm.append(s)
        elif _RX_GAIT_KEY.search(s) or "passo" in sl or "cammino" in sl:
            gait.append(s)
        elif _RX_LOAD_KEY.search(s):
            carico.append(s)

    rm = _dedupe_lines(rm, max_n=8)
    gait = _dedupe_lines(gait, max_n=10)
    carico = _dedupe_lines(carico, max_n=8)

    segni: List[str] = []
    if rm:
        segni.append("Referto RM lombo-sacrale: " + "; ".join(r[:100] for r in rm[:3]) + ".")
    if gait:
        segni.append(
            "Analisi del passo (esame strumentale): "
            + "; ".join(g[:90] for g in gait[:4])
            + "."
        )

    limitazioni = _dedupe_lines(gait + carico, max_n=12)

    osservazioni: List[str] = []
    for r in rm:
        osservazioni.append(f"RM: {r.lstrip('RM ')}")
    for g in gait[:8]:
        osservazioni.append(f"Esame del passo: {g}")
    for c in carico[:6]:
        osservazioni.append(f"Prova di carico: {c}")

    return {
        "segni_clinici": _dedupe_lines(segni, max_n=4),
        "limitazioni_funzionali": limitazioni,
        "osservazioni_esame": _dedupe_lines(osservazioni, max_n=16),
    }


def merge_esiti_strumentali_in_objective(
    objective: Dict[str, Any],
    esiti: Dict[str, List[str]],
    *,
    replace_junk: bool = True,
) -> Dict[str, Any]:
    """Merge esiti strumentali in ``objective`` (MODE-REF)."""
    obj = dict(objective or {})
    if replace_junk:
        obj["segni_clinici"] = ""
        obj["osservazioni_esame"] = []
        obj["limitazioni_funzionali"] = ""

    sc_parts = [str(obj.get("segni_clinici") or "").strip()]
    sc_parts.extend(esiti.get("segni_clinici") or [])
    obj["segni_clinici"] = " ".join(x for x in sc_parts if x).strip()

    def _merge_list(key: str, new_items: List[str]) -> None:
        cur = obj.get(key)
        merged: List[str] = []
        if isinstance(cur, str) and cur.strip():
            merged.append(cur.strip())
        elif isinstance(cur, list):
            merged.extend(str(x).strip() for x in cur if str(x).strip())
        seen: set[str] = set()
        for item in merged + list(new_items or []):
            k = item.lower()[:100]
            if k and k not in seen:
                seen.add(k)
                merged.append(item)
        obj[key] = merged[:20] if key != "limitazioni_funzionali" else merged[:16]

    lim = esiti.get("limitazioni_funzionali") or []
    if lim:
        if isinstance(obj.get("limitazioni_funzionali"), str):
            obj["limitazioni_funzionali"] = lim
        else:
            _merge_list("limitazioni_funzionali", lim)
            if isinstance(obj["limitazioni_funzionali"], list):
                obj["limitazioni_funzionali"] = "; ".join(obj["limitazioni_funzionali"][:8])

    _merge_list("osservazioni_esame", esiti.get("osservazioni_esame") or [])
    return obj
