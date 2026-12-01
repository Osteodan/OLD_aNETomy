# -*- coding: utf-8 -*-
"""
Step 1: solo reinterpretazione clinica — mai dialogo verbatim.

Pulizia deterministica post-JSON + testo prompt rafforzato in clinical_extract_step1.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Dict, List, Optional

from core.colloquio_referto_clinico import (
    normalizza_narrativa_clinica_per_db,
    pulisci_trascrizione_per_archivio,
)
from core.soap_prosa_referto import pulisci_prosa_referto, pulisci_voce_piano

STEP1_NO_VERBATIM_RULES = """
**REGOLA ASSOLUTA — NO DIALOGO VERBATIM (prioritaria su tutto il JSON):**
- **Vietato** riportare frasi, battute o turni di parola **identici** o quasi identici al paziente o al terapista.
- **Vietato** prefissi di trascrizione (`Paziente:`, `Terapista:`, `Medico:`, timestamp + speaker).
- **Vietato** catene di citazioni tra virgolette/apici che riproducono il colloquio ASR.
- **Vietato** domande retoriche del colloquio, filler (`eh`, `cioè`, `ok`), comandi di esercizio (*«spingi…»*, *«lascia andare»*).
- **Obbligatorio:** ogni voce è **reinterpretazione clinica** in stile referto (prosa o bullet denso), in **terza persona** o enunciativo impersonale.
- `evidenza_testuale` e `citazione_evidenza`: **sintesi clinica breve**, non citazione letterale.
- Se una frase non si presta a parafrasi sicura senza inventare, riassumila in un **fatto clinico** generico (es. «riferisce dolore notturno al collo») **senza** virgolette.
""".strip()

_RE_SPEAKER_INLINE = re.compile(
    r"(?i)^\s*(?:\d{1,2}:\d{2}(?::\d{2})?\s*)?"
    r"(?:\[?\d{1,2}:\d{2}\]?\s*)?"
    r"(?:paziente|terapista|operatore|medico|dott\.?|fisioterapista)\s*[:>\-–—]\s*"
)
_RE_DIALOGUE_QUOTE_RUN = re.compile(r"(?:«[^»]{8,}»|\"[^\"]{8,}\"|'[^']{8,}')")


def _pulisci_testo_clinico(testo: str) -> str:
    if not isinstance(testo, str) or not testo.strip():
        return ""
    t = testo.strip()
    if _RE_SPEAKER_INLINE.match(t):
        t = _RE_SPEAKER_INLINE.sub("", t).strip()
    t = pulisci_prosa_referto(t)
    t = pulisci_voce_piano(t)
    t = _RE_DIALOGUE_QUOTE_RUN.sub(_parafrasa_virgolette_inline, t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    return t


def _parafrasa_virgolette_inline(m: re.Match) -> str:
    inner = m.group(0)
    for q in ("«", "»", '"', "'"):
        inner = inner.replace(q, "")
    inner = inner.strip()
    if not inner:
        return ""
    if inner[0].islower():
        inner = inner[0].upper() + inner[1:]
    if not inner.endswith((".", "!", "?")):
        inner += "."
    return inner


def _pulisci_string_field(val: Any) -> str:
    return _pulisci_testo_clinico(str(val)) if val is not None else ""


def _pulisci_string_list(val: Any) -> List[str]:
    if not isinstance(val, list):
        raw = _pulisci_string_field(val)
        return [raw] if raw else []
    out: List[str] = []
    for x in val:
        s = _pulisci_string_field(x)
        if s:
            out.append(s)
    return out


def sanitizza_step1_parsed(data: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Ripulisce narrativa, facts e blocchi Step 1 da tracce dialogiche residue."""
    if not isinstance(data, dict):
        return data
    out = deepcopy(data)

    for key in (
        "anamnesi_blocco",
        "sintomi_riferiti_blocco",
        "sintomi_blocco",
        "palpatoria_blocco",
        "valutazione_funzionale_blocco",
        "assessment_blocco",
        "plan_blocco",
    ):
        if key in out:
            cleaned = _pulisci_string_field(out.get(key))
            if cleaned:
                out[key] = cleaned
            else:
                out.pop(key, None)

    narr = out.get("narrativa_clinica_estratta")
    if isinstance(narr, str) and narr.strip():
        n = narr.strip()
        if "###" in n or "ANAMNESI" in n.upper():
            out["narrativa_clinica_estratta"] = normalizza_narrativa_clinica_per_db(n)
        else:
            out["narrativa_clinica_estratta"] = pulisci_trascrizione_per_archivio(n)

    facts = out.get("facts")
    if isinstance(facts, list):
        cleaned_facts: List[Dict[str, Any]] = []
        for item in facts:
            if not isinstance(item, dict):
                continue
            f = dict(item)
            for fk in ("testo", "evidenza_testuale", "citazione_evidenza"):
                if fk in f:
                    f[fk] = _pulisci_string_field(f.get(fk))
            if not (f.get("testo") or "").strip():
                continue
            cleaned_facts.append(f)
        out["facts"] = cleaned_facts

    if "pre_soap" in out:
        out["pre_soap"] = _pulisci_string_list(out.get("pre_soap"))

    if "tart_gradi_espliciti" in out:
        out["tart_gradi_espliciti"] = _pulisci_string_list(out.get("tart_gradi_espliciti"))

    ui = out.get("uncertain_items")
    if isinstance(ui, list):
        new_ui = []
        for item in ui:
            if isinstance(item, dict):
                d = dict(item)
                d["testo"] = _pulisci_string_field(d.get("testo"))
                d["motivo"] = _pulisci_string_field(d.get("motivo"))
                if d.get("testo"):
                    new_ui.append(d)
        out["uncertain_items"] = new_ui

    rfa = out.get("red_flags_analysis")
    if isinstance(rfa, list):
        new_rfa = []
        for item in rfa:
            if not isinstance(item, dict):
                continue
            d = dict(item)
            for rk in ("motivo_breve", "citazione_evidenza", "keyword_canonica"):
                if rk in d:
                    d[rk] = _pulisci_string_field(d.get(rk))
            if d.get("motivo_breve") or d.get("keyword_canonica"):
                new_rfa.append(d)
        out["red_flags_analysis"] = new_rfa

    return out


def narrativa_dopo_sanitizzazione(data: Dict[str, Any]) -> str:
    narr = data.get("narrativa_clinica_estratta")
    if isinstance(narr, str) and narr.strip():
        return narr.strip()
    return ""
