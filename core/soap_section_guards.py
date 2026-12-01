# -*- coding: utf-8 -*-
"""Guardrail deterministici per separare S, O e A nella SOAP."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List


_RX_OBJECTIVE_EVIDENCE = re.compile(
    r"\b(?:esame\s+obiettivo|alla\s+visita|in\s+seduta|palpazion|palpatori[oaie]?|"
    r"tart|rom|range\s+of\s+motion|test\s+\w+|restrizion|rigidit[aà]|ipomobil|"
    r"ridott[oaie]?|limitat[oaie]?|mobilit|moviment|postur|ispezion|stazion|"
    r"repert[oi]|lettino|obiettiv|seduta\s+di|valutazion[ei]\s+(?:globali?|posturali?)|"
    r"asimmetri|dolorabilit[aà]|tensione\s+(?:palpatoria|locale)|grado\s*[0-3]|"
    r"\b(?:dx|sn|destra|sinistra)\s*[:\-]?\s*[0-3]\b)\b",
    re.IGNORECASE,
)

# Prosa O del composer spesso non contiene le parole chiave «palpazione/TART»:
# se c’è abbastanza testo nelle voci O, non azzerare le DS strutturate.
_MIN_OBJECTIVE_PROSE_CHARS = 28

_RX_GENERIC_ASSESSMENT_NOISE = re.compile(
    r"\b(?:quadro\s+clinico\s+complesso|storia\s+complessa|storia\s+anamnestica\s+significativa|"
    r"traumi\s+multipli|interventi\s+chirurgici\s+multipli|patologie\s+degenerative\s+articolari|"
    r"pregressi\s+traumi\s+e/o\s+processi\s+degenerativi)\b",
    re.IGNORECASE,
)


def normalize_soap_section_boundaries(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Applica regole conservative: S non genera DS, A non riassume genericamente il remoto."""

    if not isinstance(soap, dict):
        return soap
    out = dict(soap)
    out = remove_objective_ds_without_objective_evidence(out)
    out = clean_assessment_generic_history_noise(out)
    return out


def remove_objective_ds_without_objective_evidence(soap: Dict[str, Any]) -> Dict[str, Any]:
    objective = _dict_or_empty(soap.get("objective") or soap.get("obiettivo"))
    if not objective:
        return soap

    evidence_text = _objective_evidence_text(objective)
    if _RX_OBJECTIVE_EVIDENCE.search(evidence_text or ""):
        return soap
    flat = (evidence_text or "").replace("\n", " ").strip()
    if len(flat) >= _MIN_OBJECTIVE_PROSE_CHARS:
        return soap

    changed = False
    for key in ("disfunzioni_somatiche", "trigger_points"):
        raw = objective.get(key)
        if not isinstance(raw, list) or not raw:
            continue
        kept = [item for item in raw if _is_validated_or_manual(item)]
        if len(kept) != len(raw):
            objective[key] = kept
            changed = True
    if changed:
        soap["objective"] = objective
    return soap


def clean_assessment_generic_history_noise(soap: Dict[str, Any]) -> Dict[str, Any]:
    assessment = _dict_or_empty(soap.get("assessment") or soap.get("valutazione"))
    if not assessment:
        return soap

    for key in ("osservazioni_generiche", "osservazioni_specifiche"):
        raw = assessment.get(key)
        if isinstance(raw, list):
            assessment[key] = [
                item for item in raw if not _is_generic_history_noise(str(item or ""))
            ]
        elif isinstance(raw, str) and _is_generic_history_noise(raw):
            assessment[key] = ""

    problems = assessment.get("problemi_clinici")
    if isinstance(problems, list):
        cleaned: List[Any] = []
        for item in problems:
            text = _flatten_text(item)
            if _is_generic_history_noise(text):
                continue
            cleaned.append(item)
        assessment["problemi_clinici"] = cleaned

    soap["assessment"] = assessment
    return soap


def _objective_evidence_text(objective: Dict[str, Any]) -> str:
    parts: List[str] = []
    for key in ("segni_clinici", "limitazioni_funzionali", "osservazioni_esame"):
        parts.append(_flatten_text(objective.get(key)))
    # Le DS/TP strutturate (merge da codifica Gemini / Step 1 leggero) sono a loro volta
    # evidenza di contenuto obiettivo: senza questo contributo, `_RX_OBJECTIVE_EVIDENCE`
    # non matcha e tutte le righe «Automatica» venivano azzerate lasciando O vuota.
    for key in ("disfunzioni_somatiche", "trigger_points"):
        raw = objective.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw:
            if not isinstance(item, dict):
                continue
            label = " ".join(
                str(item.get(k) or "")
                for k in (
                    "nodo_specifico",
                    "nodo",
                    "regione",
                    "regione_anatomica",
                    "note",
                )
            ).strip()
            if label:
                parts.append(label)
    return "\n".join(p for p in parts if p.strip())


def _is_validated_or_manual(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    stato = str(item.get("stato_rilevazione") or item.get("stato") or "").lower()
    origine = str(item.get("origine") or item.get("origine_codifica") or "").lower()
    if any(x in stato for x in ("validata", "palpatoria", "manuale")) or "manual" in origine:
        return True
    # Output pipeline / robot (codifica da colloquio o estratto Step 1): va conservato in O
    # fino a revisione in dashboard; non equipararlo a «solo anamnesi» senza esame.
    if any(x in stato for x in ("automatica", "sospetta", "anamnestica", "modificata")):
        return True
    return False


def _is_generic_history_noise(text: str) -> bool:
    return bool(_RX_GENERIC_ASSESSMENT_NOISE.search(text or ""))


def _dict_or_empty(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _flatten_text(value: Any) -> str:
    if isinstance(value, dict):
        return " ".join(_flatten_text(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(_flatten_text(v) for v in value)
    return "" if value is None else str(value)
