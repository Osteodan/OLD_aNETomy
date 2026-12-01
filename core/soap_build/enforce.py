# -*- coding: utf-8 -*-
"""Applicazione deterministica dei contratti sezione (sanificazione semantica)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.soap_build.classify import ColloquioBuildMode
from core.soap_build.contract import SoapSection

# Testo piano/evoluzione che non deve comparire in O (MODE-REF-02, O-01)
_RX_O_JUNK_PLAN = re.compile(
    r"(?i)\b("
    r"stabilizzazione\s+del\s+core|programma\s+riabilitativo|"
    r"aveva\s+inizialmente\s+portato\s+beneficio|"
    r"follow[\-\s]?up|terapia\s+farmacologica\s+mirata|"
    r"recupero\s+della\s+simmetria\s+del\s+passo|"
    r"cinematica\s+articolare\s+sotto\s+carico|"
    r"valutazione\s+specialistica\s*\(|"
    r"monitorare\s+oggettivamente\s+il\s+recupero"
    r")\b"
)

_RX_O_JUNK_FRAGMENT = re.compile(
    r"(?i)^(?:sacro|lombare|dorso|cervicale)\s*:\s*(?:tuttavia\.?|programma\s|sulla\s+stabili)\s*$"
)

_RX_O_TREND_LEAK = re.compile(
    r"(?i)^andamento\s+obiettivo[\-\s]sintomatologico\s*:"
)


def _linea_o_junk(line: str) -> bool:
    s = str(line or "").strip()
    if not s or len(s) < 8:
        return True
    if _RX_O_JUNK_FRAGMENT.match(s):
        return True
    if _RX_O_JUNK_PLAN.search(s):
        return True
    if _RX_O_TREND_LEAK.match(s) and _RX_O_JUNK_PLAN.search(s):
        return True
    # Frammento ASR puro
    if s.lower() in ("tuttavia.", "tuttavia", "programma riabilitativo individualizzato"):
        return True
    return False


def _objective_ha_reperti_real(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return False
    rep = estr.get("reperti_obiettivi_terapista") or []
    return bool(any(str(x).strip() for x in rep))


def enforce_objective_contract(
    soap: Dict[str, Any],
    *,
    mode: ColloquioBuildMode,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Sanifica O secondo MODE-* / O-01.

    Ritorna (soap, elenco regole applicate).
    """
    if not isinstance(soap, dict):
        return soap, []
    out = dict(soap)
    obj = out.get("objective")
    if not isinstance(obj, dict):
        obj = out.get("obiettivo")
    if not isinstance(obj, dict):
        return out, []
    obj = dict(obj)
    applied: List[str] = []

    ha_reperti = _objective_ha_reperti_real(step1_parsed)
    referto_o_evo_senza_reperti = mode in (
        ColloquioBuildMode.REFERTO_INTEGRATO,
        ColloquioBuildMode.RESOCONTO_CLINICO,
        ColloquioBuildMode.SEDUTA_EVOLUTIVA,
    ) and not ha_reperti

    if referto_o_evo_senza_reperti or mode in (
        ColloquioBuildMode.REFERTO_INTEGRATO,
        ColloquioBuildMode.RESOCONTO_CLINICO,
    ):
        sc = str(obj.get("segni_clinici") or "").strip()
        if sc and (_RX_O_JUNK_PLAN.search(sc) or _RX_O_TREND_LEAK.match(sc)):
            obj["segni_clinici"] = ""
            applied.append("MODE-REF-02/O-01: segni_clinici depurati (piano/evoluzione)")

        oxe = obj.get("osservazioni_esame")
        if isinstance(oxe, list):
            kept = [ln for ln in oxe if not _linea_o_junk(str(ln))]
            if len(kept) != len(oxe):
                obj["osservazioni_esame"] = kept
                applied.append("MODE-REF-02: osservazioni_esame depurate")

        # Loop ripetitivo in segni_clinici
        sc2 = str(obj.get("segni_clinici") or "")
        if sc2:
            parts = re.split(r"[.;]\s+", sc2)
            seen: set[str] = set()
            deduped: List[str] = []
            for p in parts:
                k = re.sub(r"\s+", " ", p.strip().lower())[:100]
                if k and k not in seen and not _linea_o_junk(p):
                    seen.add(k)
                    deduped.append(p.strip())
            new_sc = ". ".join(deduped).strip()
            if new_sc != sc2.strip():
                obj["segni_clinici"] = new_sc
                applied.append("BUILD-06: loop segni_clinici rimosso")

    # O completamente vuota se nessun contenuto clinico residuo
    sc_f = str(obj.get("segni_clinici") or "").strip()
    lim_f = str(obj.get("limitazioni_funzionali") or "").strip()
    oxe_f = obj.get("osservazioni_esame")
    oxe_ok = isinstance(oxe_f, list) and any(str(x).strip() for x in oxe_f)
    ds = obj.get("disfunzioni_somatiche") or []
    ds_ok = isinstance(ds, list) and bool(ds)

    if (
        referto_o_evo_senza_reperti
        and not sc_f
        and not lim_f
        and not oxe_ok
        and not ds_ok
    ):
        applied.append("BUILD-06/O-01: O lasciata vuota (nessun reperto seduta)")

    out["objective"] = obj
    return out, applied


def enforce_cross_section_coherence(
    soap: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[str]]:
    """BUILD-05: trend evolutivo vs S non opposti in O."""
    if not isinstance(soap, dict):
        return soap, []
    applied: List[str] = []
    ae = soap.get("analisi_evolutiva")
    if not isinstance(ae, dict):
        return soap, applied
    trend = str(ae.get("trend_evolutivo") or "").strip().lower()
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return soap, applied
    sc = str(obj.get("segni_clinici") or "").lower()
    if trend == "peggioramento" and "miglioramento" in sc and "peggior" not in sc:
        obj = dict(obj)
        obj["segni_clinici"] = re.sub(
            r"(?i)andamento\s+obiettivo[\-\s]sintomatologico\s*:\s*miglioramento[^.]*\.?\s*",
            "",
            str(obj.get("segni_clinici") or ""),
        ).strip()
        soap = dict(soap)
        soap["objective"] = obj
        applied.append("BUILD-05: rimosso miglioramento O con trend peggioramento")
    return soap, applied


def enforce_section_contracts(
    soap: Dict[str, Any],
    *,
    mode: ColloquioBuildMode,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Applica tutte le enforcement semantiche."""
    applied: List[str] = []
    soap, a1 = enforce_objective_contract(soap, mode=mode, step1_parsed=step1_parsed)
    applied.extend(a1)
    soap, a2 = enforce_cross_section_coherence(soap)
    applied.extend(a2)
    return soap, applied
