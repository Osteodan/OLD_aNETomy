# -*- coding: utf-8 -*-
"""Arricchisce O con reperti seduta (estratto Step 1, narrativa, note DS) e ripulisce placeholder."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Set

_RX_PLACEHOLDER = re.compile(r"(?i)nessun\s+dato\s+clinico\s+esplicito")
_RX_REPERTO_VUOTO = re.compile(r"(?i)^reperto\s+clinico\s*:\s*$")
_RX_ROM_LINE = re.compile(
    r"(?i)(?:palpazione|rom\s+|mobilit[aà]|limitat|torsione|mastic|atm|apertura\s+bocca|"
    r"scalen|apofisi|pavimento\s+della\s+bocca|ginocchio|spalle|gomit|cervic|anca|"
    r"gonfior|edem|solido|tono|trigger|tender|bello\s+duro|palpabil|"
    r"clavicol|glute|coccig|piede|coscia|trocantere|piriform|adduttor)"
)


def _dedupe_obs(lines: List[str], *, max_n: int = 24) -> List[str]:
    try:
        from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

        lines = scrub_righe_esame_dialogo(lines)
    except Exception:
        pass
    out: List[str] = []
    seen: Set[str] = set()
    for raw in lines:
        s = str(raw or "").strip()
        if not s or _RX_PLACEHOLDER.search(s) or _RX_REPERTO_VUOTO.match(s):
            continue
        k = re.sub(r"\s+", " ", s.lower())[:100]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= max_n:
            break
    return out


def _osservazioni_da_narrativa(narr: str) -> List[str]:
    if not (narr or "").strip():
        return []
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione
        from core.soap_compila_da_step1 import _reperti_to_osservazioni_list

        obj = (split_sezioni_trascrizione(narr).get("OBIETTIVO") or "").strip()
        if not obj:
            return []
        return _reperti_to_osservazioni_list(obj)
    except Exception:
        return []


def _osservazioni_da_estratto(step1_parsed: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(step1_parsed, dict):
        return []
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return []
    out: List[str] = []
    for r in estr.get("reperti_obiettivi_terapista") or []:
        s = str(r or "").strip()
        if s and _RX_ROM_LINE.search(s):
            out.append(s)
    return out


def _osservazioni_da_disfunzioni(obj: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for d in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(d, dict):
            continue
        note = str(d.get("note") or d.get("riga_origine") or "").strip()
        nodo = str(d.get("nodo_specifico") or d.get("distretto_osservazione") or "").strip()
        if not note and not nodo:
            continue
        low = (note + " " + nodo).lower()
        if "scaleno" in low or "palpaz" in low:
            out.append(f"Palpazione: {note or nodo}")
        elif note and _RX_ROM_LINE.search(note):
            if ":" in note[:40]:
                out.append(note)
            else:
                dist = nodo or "Reperto"
                out.append(f"{dist}: {note}")
    return out


def _limitazioni_da_osservazioni(obs: List[str]) -> str:
    lim: List[str] = []
    for o in obs:
        s = str(o or "").strip()
        if not s:
            continue
        m = re.match(r"(?i)^ROM\s+(\w+)\s*:\s*(.+)$", s)
        if m:
            lim.append(f"{m.group(2).strip().rstrip('.')}.")
            continue
        if re.search(r"(?i)\blimitat", s) and len(s) < 120:
            core = re.sub(r"^[-*•]\s*", "", s).strip()
            if core and core.lower() not in ("rigidità in seduta.", "rigidità in seduta"):
                lim.append(core if core.endswith(".") else core + ".")
    return "\n".join(f"- {x.lstrip('-').strip()}" for x in lim[:8])


def enrich_objective_clinico(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Unifica reperti O, rimuove placeholder, popola limitazioni da ROM."""
    if not isinstance(soap, dict):
        return soap or {}
    out = copy.deepcopy(soap)
    obj = out.get("objective")
    if not isinstance(obj, dict):
        obj = {}
        out["objective"] = obj

    obs = list(obj.get("osservazioni_esame") or [])
    if isinstance(obs, str):
        obs = [obs] if obs.strip() else []

    extra: List[str] = []
    if isinstance(step1_parsed, dict):
        extra.extend(_osservazioni_da_estratto(step1_parsed))
        narr = str(step1_parsed.get("narrativa_clinica_estratta") or "")
        extra.extend(_osservazioni_da_narrativa(narr))
    extra.extend(_osservazioni_da_disfunzioni(obj))

    merged = _dedupe_obs(obs + extra)
    obj["osservazioni_esame"] = merged

    lim_txt = str(obj.get("limitazioni_funzionali") or "").strip()
    lim_from_obs = _limitazioni_da_osservazioni(merged)
    if lim_from_obs:
        if not lim_txt or re.search(r"(?i)^-\s*rigidit[aà]\s+in\s+seduta", lim_txt):
            obj["limitazioni_funzionali"] = lim_from_obs
        elif lim_from_obs.lower() not in lim_txt.lower():
            obj["limitazioni_funzionali"] = (lim_txt + "\n" + lim_from_obs).strip()

    sc = str(obj.get("segni_clinici") or "").strip()
    if sc and _RX_PLACEHOLDER.search(sc):
        obj["segni_clinici"] = ""

    try:
        from core.soap_output_polish import consolidate_objective_sections

        consolidate_objective_sections(out)
    except Exception:
        pass

    out["objective"] = obj
    return out
