# -*- coding: utf-8 -*-
"""Validatori pre-persist SOAP (contratto BUILD-*)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.soap_build.classify import ColloquioBuildMode
from core.soap_build.contract import SoapBuildReport, SoapSection, ValidationIssue

_RX_FORBIDDEN_IN_S = re.compile(
    r"(?i)\b(?:palpazion|all['\u2019]?esame|in\s+seduta\s+il\s+terapista|"
    r"tart\s*[0-3]|reperto\s+obiettivo)\b"
)

_RX_PLAN_IN_O = re.compile(
    r"(?i)\b(?:programma\s+riabilitativo|stabilizzazione\s+del\s+core|"
    r"terapia\s+farmacologica\s+mirata)\b"
)


def _subjective_text(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") or {}
    if not isinstance(sub, dict):
        return ""
    parts = [
        str(sub.get("descrizione_sintomi") or ""),
        str(sub.get("storia_clinica") or ""),
    ]
    return " ".join(parts)


def _objective_text(soap: Dict[str, Any]) -> str:
    obj = soap.get("objective") or {}
    if not isinstance(obj, dict):
        return ""
    parts = [str(obj.get("segni_clinici") or ""), str(obj.get("limitazioni_funzionali") or "")]
    oxe = obj.get("osservazioni_esame")
    if isinstance(oxe, list):
        parts.extend(str(x) for x in oxe)
    return " ".join(parts)


def validate_soap_build(
    soap: Dict[str, Any],
    *,
    mode: ColloquioBuildMode,
    step1_parsed: Optional[Dict[str, Any]] = None,
    report: Optional[SoapBuildReport] = None,
) -> SoapBuildReport:
    """
    Valida la SOAP rispetto al contratto. Non modifica il payload.
    """
    rep = report or SoapBuildReport(mode=mode.value)
    if not isinstance(soap, dict):
        rep.issues.append(
            ValidationIssue("BUILD-01", None, "SOAP non è un oggetto", "error")
        )
        return rep

    # S: no leak O
    s_blob = _subjective_text(soap)
    if _RX_FORBIDDEN_IN_S.search(s_blob):
        rep.issues.append(
            ValidationIssue(
                "ATTR-01",
                SoapSection.SUBJECTIVE,
                "S contiene linguaggio da Obiettivo (palpazione/esame seduta)",
                "warning",
            )
        )

    # O: piano in O (critico su referto)
    o_blob = _objective_text(soap)
    if o_blob.strip() and _RX_PLAN_IN_O.search(o_blob):
        sev = "error" if mode == ColloquioBuildMode.REFERTO_INTEGRATO else "warning"
        rep.issues.append(
            ValidationIssue(
                "MODE-REF-02",
                SoapSection.OBJECTIVE,
                "O contiene testo da piano terapeutico referto, non reperto",
                sev,
            )
        )

    # O: frammenti junk
    obj = soap.get("objective") or {}
    if isinstance(obj, dict):
        for ln in obj.get("osservazioni_esame") or []:
            s = str(ln).strip().lower()
            if s in ("tuttavia.", "tuttavia") or re.match(r"^(?:sacro|lombare)\s*:\s*tuttavia\.?$", s):
                rep.issues.append(
                    ValidationIssue(
                        "BUILD-06",
                        SoapSection.OBJECTIVE,
                        f"O osservazioni_esame frammento non clinico: {ln!r}",
                        "error",
                    )
                )

    # BUILD-05 cross
    ae = soap.get("analisi_evolutiva") or {}
    trend = str(ae.get("trend_evolutivo") or "").lower() if isinstance(ae, dict) else ""
    sc = str((obj or {}).get("segni_clinici") or "").lower()
    if trend == "peggioramento" and "miglioramento" in sc and "peggior" not in sc:
        rep.issues.append(
            ValidationIssue(
                "BUILD-05",
                SoapSection.OBJECTIVE,
                "Trend peggioramento ma O cita miglioramento",
                "warning",
            )
        )

    # Step1: evoluzione in estratto su referto
    if mode == ColloquioBuildMode.REFERTO_INTEGRATO and isinstance(step1_parsed, dict):
        estr = step1_parsed.get("estratto_strutturato") or {}
        evo = estr.get("evoluzione_rispetto_seduta_precedente") or []
        for line in evo:
            if _RX_PLAN_IN_O.search(str(line)):
                rep.issues.append(
                    ValidationIssue(
                        "MODE-REF-01",
                        None,
                        "Step1 evoluzione contiene testo piano referto (smistamento errato)",
                        "warning",
                    )
                )
                break

    return rep
