# -*- coding: utf-8 -*-
"""
Coerenza tra linguaggio SOAP e Score Complessità Clinica (SCC).

Le **note generali in A** sono la sintesi clinica del terapista: non vanno sostituite
per «allineare» un SCC sottostimato. Lo SCC va ricalcolato sul carico reale (codici, O, A).

Qui si pulisce solo O da frasi anamnestiche/genericamente «complesse» finite per errore in segni_clinici.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

# Solo sotto questa soglia si ripulisce la prosa in O (non le note generali in A).
_SCC_SOGLIA_PULIZIA_OBJECTIVE = 25

_RX_COMPLEXITY_LANGUAGE = re.compile(
    r"\b(?:quadro\s+clinico\s+compless[oa]|alta\s+complessit[aà]|"
    r"complessit[aà]\s+clinica\s+(?:elevata|alta|importante|molto\s+alta)|"
    r"storia\s+clinica\s+complessa|molto\s+complessa)\b",
    re.I,
)

_RX_GLOBAL_SUMMARY = re.compile(
    r"\b(?:paziente\s+con\s+quadro|anamnesi\s+complessa|presenza\s+di\s+comorbidit[aà]|"
    r"caratterizzato\s+da\s+sintomatologia)\b",
    re.I,
)

_RX_OBJECTIVE_ANCHOR = re.compile(
    r"\b(?:all['’]?\s*esame|alla\s+palpazione|si\s+rileva|si\s+osserva|rom|"
    r"test|mobilit[aà]|limitazione|restrizione|tart|trigger|disfunzione\s+somatica|"
    r"dolorabilit[aà]\s+alla\s+palpazione)\b",
    re.I,
)


def extract_scc_score_value(score_complessita: Any, soap: dict | None = None) -> float | None:
    if isinstance(score_complessita, dict):
        for key in ("score_totale", "score", "valore"):
            value = _float_or_none(score_complessita.get(key))
            if value is not None:
                return value
    value = _float_or_none(score_complessita)
    if value is not None:
        return value
    if isinstance(soap, dict):
        assessment = soap.get("assessment")
        if isinstance(assessment, dict):
            return extract_scc_score_value(assessment.get("score_complessita"))
    return None


def interpretazione_breve_scc(score: float) -> str:
    if score < 30:
        return "bassa complessità clinica (gestione standard)"
    if score < 60:
        return "complessità clinica moderata"
    if score < 80:
        return "alta complessità clinica"
    return "complessità clinica molto elevata"


def normalize_soap_language_by_scc(
    soap: dict,
    score_complessita: Any = None,
) -> dict:
    """
    Pulisce solo Objective da testo anamnestico/generico finito in O per errore.
    **Non modifica** `assessment.osservazioni_generiche` (note generali).
    """

    if not isinstance(soap, dict):
        return soap
    score = extract_scc_score_value(score_complessita, soap)
    if score is None or score >= _SCC_SOGLIA_PULIZIA_OBJECTIVE:
        return soap

    out = deepcopy(soap)
    objective = out.get("objective")
    if isinstance(objective, dict):
        for key in ("segni_clinici", "fattori_rischio", "osservazioni_esame"):
            if key in objective:
                objective[key] = _clean_objective_value(objective.get(key))
    return out


def objective_observation_from_assessment_allowed(text: str) -> bool:
    s = str(text or "").strip()
    if not s:
        return False
    if _RX_COMPLEXITY_LANGUAGE.search(s) or _RX_GLOBAL_SUMMARY.search(s):
        return False
    return bool(_RX_OBJECTIVE_ANCHOR.search(s))


def _clean_objective_value(value: Any) -> Any:
    if isinstance(value, list):
        return [
            cleaned
            for item in value
            for cleaned in [_clean_objective_text(str(item))]
            if cleaned
        ]
    if isinstance(value, str):
        return _clean_objective_text(value)
    return value


def _clean_objective_text(text: str) -> str:
    parts = _split_notes(text)
    kept = []
    for part in parts:
        if _RX_COMPLEXITY_LANGUAGE.search(part) or _RX_GLOBAL_SUMMARY.search(part):
            continue
        kept.append(part)
    return "\n".join(kept).strip()


def _split_notes(text: str) -> list[str]:
    s = str(text or "").replace("\r\n", "\n").strip()
    if not s:
        return []
    lines = [re.sub(r"^[\s•\-\*]+", "", x).strip() for x in s.split("\n")]
    if len([x for x in lines if x]) > 1:
        return [x for x in lines if x]
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+", s) if x.strip()]


def _float_or_none(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None
