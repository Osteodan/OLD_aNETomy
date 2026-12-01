# -*- coding: utf-8 -*-
"""Compilatore P1/P2/P3 da FactSet (template, no rewrite a catena).

Contratto (BUILD-09 / COD):
  P1 — fatti sintomo / HPI attuali (voce paziente). Mai da finding O.
  P2 — APR / comorbidità / farmaci (baseline / pregresso).
  P3 — attività di vita / partecipazione (ADL). Non TART/test/ROM d'esame.

Non inventa codici WHO: lascia ``codice`` vuoto; la riga è un candidato
clinico allineato ai fatti (lookup ICD/ICF resta fuori da questo modulo).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from core.soap_strangler.anatomy import label_it
from core.soap_strangler.schema import (
    FactKind,
    FactSet,
    Laterality,
    SectionAffinity,
)

# Jargon O tipico: se compare in un "sintomo" AI, non va in P1.
_RX_O_JARGON = re.compile(
    r"(?i)\b(?:"
    r"tart|sticky|palpaz\w*|ipertono|trigger\s*point|tono\s+muscolare|"
    r"test\s+(?:di\s+)?(?:jobe|empty\s+can|pollice)|rom\s+passiv|"
    r"disfunzione\s+somatica|\bds\b"
    r")\b"
)


def compile_codes(factset: FactSet) -> Dict[str, Any]:
    """Ritorna assessment con classificazione_icd a bucket P1/P2/P3."""
    p1: List[Dict[str, Any]] = []
    p2: List[Dict[str, Any]] = []
    p3: List[Dict[str, Any]] = []
    seen_p1: set = set()
    seen_p2: set = set()
    seen_p3: set = set()

    for f in factset.facts:
        if not f.must_appear:
            continue
        if f.kind == FactKind.SYMPTOM and f.section_affinity == SectionAffinity.S:
            if _looks_like_o_finding(f.label):
                # Jargon O in etichetta «sintomo» → fuori da P1 e da P3 (resta in O)
                continue
            row = _row_p1(f, problema_n=len(p1) + 1)
            key = _key(row)
            if key not in seen_p1:
                seen_p1.add(key)
                p1.append(row)
            # Attività di vita attestata → anche candidato P3 (d*), oltre a P1 ICD
            lab = str(f.label or "")
            try:
                from core.codici_p3_da_objective import is_attivita_vita_p3

                if is_attivita_vita_p3(lab):
                    row_p3 = _row_p3(f, problema_n=len(p3) + 1, structural=False)
                    row_p3["motivazione"] = "P3 da attività riferita (S)"
                    key3 = _key(row_p3)
                    if key3 not in seen_p3:
                        seen_p3.add(key3)
                        p3.append(row_p3)
            except Exception:
                pass
            continue

        if f.kind in (
            FactKind.APR_EVENT,
            FactKind.COMORBIDITY,
            FactKind.MEDICATION,
        ) or f.section_affinity == SectionAffinity.APR:
            row = _row_p2(f, problema_n=len(p2) + 1)
            key = _key(row)
            if key not in seen_p2:
                seen_p2.add(key)
                p2.append(row)
            continue

        if f.kind == FactKind.FINDING and f.section_affinity in (
            SectionAffinity.O,
            SectionAffinity.DS,
        ):
            structural = bool((f.attributes or {}).get("structural")) or (
                f.section_affinity == SectionAffinity.DS
            )
            # TART / DS strutturali / note esame → restano in O, non P3
            if structural or f.section_affinity == SectionAffinity.DS:
                continue
            slot = str((f.attributes or {}).get("o_slot") or "").strip().lower()
            if slot in ("note", "nota", "segni", "osservazioni"):
                continue
            lab = str(f.label or "")
            try:
                from core.codici_p3_da_objective import (
                    is_attivita_vita_p3,
                    is_reperto_esame_non_p3,
                )

                if is_reperto_esame_non_p3(lab) or not is_attivita_vita_p3(lab):
                    continue
            except Exception:
                if _RX_O_JARGON.search(lab):
                    continue
            row = _row_p3(f, problema_n=len(p3) + 1, structural=False)
            key = _key(row)
            if key not in seen_p3:
                seen_p3.add(key)
                p3.append(row)

    return {
        "problemi": _problemi_summary(p1, p2),
        "classificazione_icd": p1 + p2 + p3,
        "_strangler_codes": {
            "n_p1": len(p1),
            "n_p2": len(p2),
            "n_p3": len(p3),
            "p1_anatomy": [r.get("anatomy_ref") for r in p1 if r.get("anatomy_ref")],
            "p3_anatomy": [r.get("anatomy_ref") for r in p3 if r.get("anatomy_ref")],
        },
    }


def compile_plan(factset: FactSet, codes: Dict[str, Any]) -> Dict[str, Any]:
    """Plan minimo template da P1 (follow-up / focus seduta), no rewrite LLM."""
    meta = (codes or {}).get("_strangler_codes") or {}
    p1_anat = list(meta.get("p1_anatomy") or [])
    focus = []
    for ref in p1_anat[:4]:
        lab = label_it(ref) or ref
        if lab:
            focus.append(lab)
    if not focus:
        return {
            "piano_terapeutico": "",
            "follow_up": "",
            "_strangler_plan": {"n_focus": 0},
        }
    focus_txt = ", ".join(focus)
    return {
        "piano_terapeutico": (
            f"Focus seduta sui distretti sintomatici attuali: {focus_txt}."
        ),
        "follow_up": "Rivalutare risposta ai distretti P1 alla prossima seduta.",
        "_strangler_plan": {"n_focus": len(focus), "focus": focus},
    }


def _row_p1(f, *, problema_n: int) -> Dict[str, Any]:
    return {
        "tipo": "attuale",
        "sezione_ui": "codici_soap",
        "fonte_codifica": "sintomi_anamnesi",
        "ambito": "p1_attuali",
        "problema_n": problema_n,
        "condizione": _condizione(f),
        "anatomy_ref": f.anatomy_ref or "",
        "laterality": f.laterality.value if f.laterality else "unspecified",
        "regione_anatomica": label_it(f.anatomy_ref) if f.anatomy_ref else "",
        "codice": "",
        "source_fact_id": f.fact_id,
        "motivazione": "P1 da fatto sintomo (strangler)",
    }


def _row_p2(f, *, problema_n: int) -> Dict[str, Any]:
    return {
        "tipo": "pregresso",
        "sezione_ui": "codici_soap",
        "fonte_codifica": "baseline_master",
        "ambito": "p2_baseline",
        "problema_n": problema_n,
        "condizione": _condizione(f),
        "anatomy_ref": f.anatomy_ref or "",
        "laterality": f.laterality.value if f.laterality else "unspecified",
        "regione_anatomica": label_it(f.anatomy_ref) if f.anatomy_ref else "",
        "codice": "",
        "source_fact_id": f.fact_id,
        "motivazione": "P2 da APR/baseline (strangler)",
    }


def _row_p3(f, *, problema_n: int, structural: bool = False) -> Dict[str, Any]:
    fonte = "esame_obiettivo"
    if structural or f.section_affinity == SectionAffinity.DS:
        fonte = "icf_terapista"
    return {
        "tipo": "obiettivo",
        "sezione_ui": "codici_soap",
        "fonte_codifica": fonte,
        "ambito": "p3_valutazione_o",
        "problema_n": problema_n,
        "condizione": _condizione(f),
        "anatomy_ref": f.anatomy_ref or "",
        "laterality": f.laterality.value if f.laterality else "unspecified",
        "regione_anatomica": label_it(f.anatomy_ref) if f.anatomy_ref else "",
        "codice": "",
        "source_fact_id": f.fact_id,
        "structural": structural or f.section_affinity == SectionAffinity.DS,
        "motivazione": "P3 da finding O/DS (strangler)",
    }


def _condizione(f) -> str:
    lab = re.sub(r"\s+", " ", str(f.label or "")).strip()
    if not lab:
        anat = label_it(f.anatomy_ref) if f.anatomy_ref else "Condizione"
        lab = anat
    lat = _lat_it(f.laterality)
    if lat and f.anatomy_ref and lat not in lab.lower():
        anat = label_it(f.anatomy_ref)
        if anat and anat.lower() in lab.lower():
            lab = re.sub(re.escape(anat), f"{anat} {lat}", lab, count=1, flags=re.I)
        elif anat:
            lab = f"{lab} ({anat} {lat})"
    if len(lab) > 220:
        lab = lab[:217] + "…"
    return lab


def _lat_it(lat: Laterality) -> str:
    if lat == Laterality.RIGHT:
        return "a destra"
    if lat == Laterality.LEFT:
        return "a sinistra"
    if lat == Laterality.BILATERAL:
        return "bilaterale"
    return ""


def _looks_like_o_finding(label: str) -> bool:
    return bool(_RX_O_JARGON.search(str(label or "")))


def _key(row: Dict[str, Any]) -> tuple:
    return (
        str(row.get("ambito") or ""),
        str(row.get("anatomy_ref") or ""),
        str(row.get("condizione") or "")[:80].lower(),
    )


def _problemi_summary(p1: List[Dict], p2: List[Dict]) -> str:
    bits = []
    for r in p1[:6]:
        c = str(r.get("condizione") or "").strip()
        if c:
            bits.append(f"Attuale: {c}")
    for r in p2[:4]:
        c = str(r.get("condizione") or "").strip()
        if c:
            bits.append(f"Pregresso: {c}")
    return "\n".join(f"- {b}" for b in bits)
