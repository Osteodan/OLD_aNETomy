# -*- coding: utf-8 -*-
"""
Bundle clinico **vincolante per seduta** (stesso colloquio, rianalisi).

Gerarchia concordata con il flusso clinico:

1. **Fatti seduta** (immutabili in rianalisi sulla stessa seduta)
   - Anamnesi / baseline (fatti pregressi rilevanti)
   - Sintomi e motivo di consulto (fatti ``attuale``)
   - Reperti oggettivi emersi in seduta (palpazione, esame, limitazioni)
   - Piano esplicito indicato dal terapista nel colloquio
   Fonte: ``clinical_source_json`` (Step 1) — non la prosa riscritta da Gemini in O/P.

2. **Codici** ICD/ICF/OSIICS — derivati dai fatti S+O (+ indice ``problemi_clinici``)

3. **Assessment** — ipotesi diagnostiche e SCC **costruiti sui codici** (non il contrario)

4. **Prosa SOAP** — il LLM può riformulare testo; i **fatti** restano quelli del bundle.

La prosa variabile non deve alterare i payload strutturati usati per Step 3.
"""

from __future__ import annotations

import json
import logging
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import _fact_bucket_soap

logger = logging.getLogger(__name__)

# Campi S/O/P ripristinati dopo eventuale prosa LLM (allineati al referto PDF).
SEDUTA_SUBJECTIVE_KEYS = (
    "storia_clinica",
    "descrizione_sintomi",
    "medicazioni_attuali",
    "fattori_aggravanti",
    "fattori_allevianti",
)
SEDUTA_OBJECTIVE_KEYS = (
    "osservazioni_esame",
    "limitazioni_funzionali",
    "segni_clinici",
    "fattori_rischio",
)
SEDUTA_PLAN_KEYS = (
    "raccomandazioni_immediate",
    "esami_consigliati",
    "monitoraggio",
    "terapie_prescritte",
    "suggerimenti_terapeutici",
    "numero_sedute",
)

_TEMP_ATTUALE = frozenset({"attuale", "corrente", "oggi", "in corso", "motivo attuale"})
_TEMP_PREGRESSO = frozenset(
    {"pregresso", "remoto", "storia", "anamnesi remota", "baseline", "cronico", "cronica"}
)
_TIPO_SINTOMO = frozenset({"sintomo", "sintomatologia", "motivo_consulto"})
_TIPO_ANAMNESI = frozenset(
    {"anamnesi_remota", "storia_recente", "comorbidita", "farmaco", "fattore_rischio", "intervento"}
)
_TIPO_O = frozenset({"reperto_obiettivo", "esame_o_referto"})
_TIPO_PIANO = frozenset({"piano_esplicito", "piano", "trattamento"})


def _norm_temporal(raw: str) -> str:
    t = (raw or "").strip().lower()
    if t in _TEMP_ATTUALE:
        return "attuale"
    if t in _TEMP_PREGRESSO:
        return "pregresso"
    return "incerto"


@dataclass
class SedutaClinicalBundle:
    """Fatti clinici strutturati della seduta (non prosa LLM)."""

    fact_ids: List[str] = field(default_factory=list)
    anamnesi_bullets: List[str] = field(default_factory=list)
    sintomi_bullets: List[str] = field(default_factory=list)
    obiettivo_bullets: List[str] = field(default_factory=list)
    piano_bullets: List[str] = field(default_factory=list)
    limitazioni_funzionali: str = ""
    tart_gradi: List[str] = field(default_factory=list)
    source: str = "none"  # clinical_source | step1_parsed

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fact_ids": list(self.fact_ids),
            "anamnesi_bullets": list(self.anamnesi_bullets),
            "sintomi_bullets": list(self.sintomi_bullets),
            "obiettivo_bullets": list(self.obiettivo_bullets),
            "piano_bullets": list(self.piano_bullets),
            "limitazioni_funzionali": self.limitazioni_funzionali,
            "tart_gradi": list(self.tart_gradi),
            "source": self.source,
        }


def _bullet(text: str) -> str:
    s = (text or "").strip()
    if not s:
        return ""
    if s.startswith(("-", "•", "*")):
        return s
    return f"- {s}"


def _dedupe_lines(lines: List[str], *, max_n: int = 40) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in lines:
        b = _bullet(raw)
        if not b:
            continue
        key = b.lower()[:240]
        if key in seen:
            continue
        seen.add(key)
        out.append(b)
        if len(out) >= max_n:
            break
    return out


def bundle_from_clinical_source(clinical_source: Optional[Dict[str, Any]]) -> Optional[SedutaClinicalBundle]:
    if not isinstance(clinical_source, dict):
        return None
    facts = clinical_source.get("facts")
    if not isinstance(facts, list) or not facts:
        return None

    anam: List[str] = []
    sint: List[str] = []
    obj: List[str] = []
    piano: List[str] = []
    fids: List[str] = []
    lim = ""

    for item in facts:
        if not isinstance(item, dict):
            continue
        if item.get("clinicamente_rilevante") is False:
            continue
        testo = str(item.get("testo") or "").strip()
        if not testo:
            continue
        fid = str(item.get("fact_id") or "").strip()
        if fid:
            fids.append(fid)
        tipo = str(item.get("tipo") or "").strip().lower()
        temp = _norm_temporal(str(item.get("temporalita") or ""))
        sec = str(item.get("sezione_soap_probabile") or "")
        bucket = _fact_bucket_soap(sec, tipo)

        if tipo in _TIPO_PIANO or bucket == "P":
            piano.append(testo)
            continue
        if tipo in _TIPO_O or bucket == "O":
            obj.append(testo)
            if "limitaz" in testo.lower() and not lim:
                lim = testo
            continue
        if tipo in _TIPO_SINTOMO or (bucket == "S" and temp == "attuale"):
            sint.append(testo)
            continue
        if tipo in _TIPO_ANAMNESI or temp == "pregresso" or bucket == "S":
            anam.append(testo)
            continue
        if bucket == "S":
            sint.append(testo)
        elif bucket == "O":
            obj.append(testo)

    tg = clinical_source.get("tart_gradi_espliciti")
    tart = [str(x).strip() for x in tg if str(x).strip()] if isinstance(tg, list) else []

    if not (anam or sint or obj or piano):
        return None

    return SedutaClinicalBundle(
        fact_ids=fids,
        anamnesi_bullets=_dedupe_lines(anam),
        sintomi_bullets=_dedupe_lines(sint),
        obiettivo_bullets=_dedupe_lines(obj + tart),
        piano_bullets=_dedupe_lines(piano),
        limitazioni_funzionali=lim,
        tart_gradi=tart,
        source="clinical_source",
    )


def bundle_from_step1_parsed(step1_parsed: Optional[Dict[str, Any]]) -> Optional[SedutaClinicalBundle]:
    """Alias: stessi fatti del JSON Step 1 grezzo."""
    if not isinstance(step1_parsed, dict):
        return None
    from core.clinical_extract_step1 import build_clinical_source_document

    cs = build_clinical_source_document(
        step1_applied=True, step1_parsed=step1_parsed, colloquio_id=None
    )
    b = bundle_from_clinical_source(cs)
    if b:
        b.source = "step1_parsed"
    return b


def subjective_objective_plan_structured(bundle: SedutaClinicalBundle) -> Dict[str, Any]:
    """Campi SOAP strutturati usati da Step 3 (indipendenti dalla prosa LLM)."""
    storia = "\n".join(bundle.anamnesi_bullets)
    sintomi = "\n".join(bundle.sintomi_bullets)
    oxe = list(bundle.obiettivo_bullets)
    plan = {
        "raccomandazioni_immediate": list(bundle.piano_bullets),
        "esami_consigliati": [],
    }
    return {
        "subjective": {
            "storia_clinica": storia,
            "descrizione_sintomi": sintomi,
            "medicazioni_attuali": [],
        },
        "objective": {
            "segni_clinici": "",
            "osservazioni_esame": oxe,
            "limitazioni_funzionali": bundle.limitazioni_funzionali or "",
            "fattori_rischio": [],
        },
        "plan": plan,
    }


def apply_bundle_structured_to_soap(
    soap: Dict[str, Any],
    bundle: SedutaClinicalBundle,
    *,
    overwrite: bool = True,
) -> Dict[str, Any]:
    """
    Imposta S/O/P strutturati dal bundle. Non tocca assessment né codici.
    Con ``overwrite=True`` (default in rianalisi) sostituisce i campi fattuali.
    """
    if not isinstance(soap, dict) or not bundle:
        return soap
    out = dict(soap)
    struct = subjective_objective_plan_structured(bundle)

    for section in ("subjective", "objective", "plan"):
        src = struct.get(section) or {}
        if not isinstance(src, dict):
            continue
        dst = dict(out.get(section) or {}) if isinstance(out.get(section), dict) else {}
        for k, v in src.items():
            if overwrite or not dst.get(k):
                dst[k] = deepcopy(v)
        out[section] = dst

    return out


def _snapshot_section(section: Dict[str, Any], keys: tuple) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in keys:
        if k not in section:
            continue
        v = section.get(k)
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        if isinstance(v, list) and not v:
            continue
        out[k] = deepcopy(v)
    return out


def snapshot_seduta_structured(
    soap: Dict[str, Any],
    *,
    soap_precomp: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Snapshot S/O/P strutturati da ripristinare dopo eventuale prosa LLM."""
    snap = {
        "subjective": {},
        "objective": {},
        "plan": {},
    }
    for src in (soap_precomp, soap):
        if not isinstance(src, dict):
            continue
        sub = src.get("subjective") if isinstance(src.get("subjective"), dict) else {}
        obj = src.get("objective") if isinstance(src.get("objective"), dict) else {}
        plan = src.get("plan") if isinstance(src.get("plan"), dict) else {}
        for k, v in _snapshot_section(sub, SEDUTA_SUBJECTIVE_KEYS).items():
            snap["subjective"][k] = v
        for k, v in _snapshot_section(obj, SEDUTA_OBJECTIVE_KEYS).items():
            snap["objective"][k] = v
        for k, v in _snapshot_section(plan, SEDUTA_PLAN_KEYS).items():
            snap["plan"][k] = v
    return snap


def restore_seduta_structured(soap: Dict[str, Any], snapshot: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not isinstance(soap, dict) or not snapshot:
        return soap
    out = dict(soap)
    for section in ("subjective", "objective", "plan"):
        snap_sec = snapshot.get(section)
        if not isinstance(snap_sec, dict):
            continue
        base = dict(out.get(section) or {}) if isinstance(out.get(section), dict) else {}
        for k, v in snap_sec.items():
            if v is not None:
                base[k] = deepcopy(v)
        out[section] = base
    return out


def ha_bundle_seduta(clinical_source: Optional[Dict[str, Any]]) -> bool:
    return bundle_from_clinical_source(clinical_source) is not None


def serializza_bundle(bundle: Optional[SedutaClinicalBundle]) -> Optional[str]:
    if not bundle:
        return None
    return json.dumps(bundle.to_dict(), ensure_ascii=False)


def carica_bundle_da_json(raw: Any) -> Optional[SedutaClinicalBundle]:
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
    else:
        return None
    if not isinstance(data, dict):
        return None
    return SedutaClinicalBundle(
        fact_ids=list(data.get("fact_ids") or []),
        anamnesi_bullets=list(data.get("anamnesi_bullets") or []),
        sintomi_bullets=list(data.get("sintomi_bullets") or []),
        obiettivo_bullets=list(data.get("obiettivo_bullets") or []),
        piano_bullets=list(data.get("piano_bullets") or []),
        limitazioni_funzionali=str(data.get("limitazioni_funzionali") or ""),
        tart_gradi=list(data.get("tart_gradi") or []),
        source=str(data.get("source") or "json"),
    )
