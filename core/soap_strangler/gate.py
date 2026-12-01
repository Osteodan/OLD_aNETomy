# -*- coding: utf-8 -*-
"""Gate fail-closed su SoapDocument vs grezzo / FactSet."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Set

from core.soap_strangler.anatomy import anatomy_refs_from_inventory_domains, label_it
from core.soap_strangler.schema import (
    FactSet,
    GateIssue,
    SoapDocument,
    ValidationReport,
)

_RX_ASR_MARKERS = re.compile(
    r"(?i)(?:"
    r"(?:^|\n)\s*\d{1,2}:\d{2}\s+|"
    r"\bSUBJECTIVE\b|\bOBIETTIVO\b|\bASSESSMENT\b|\b\bPLAN\b|"
    r"\btart\b|\bsticky\b|"
    r"allora\s+allora|quindi\s+quindi|"
    r"mi\s+dica\s+un\s+po['\u2019]|"
    r"ok\s+ok\s+ok"
    r")"
)

_RX_MID_TRUNC = re.compile(
    r"(?i)(?:"
    r"\s+[a-zàèéìòù]{1,2}$|"  # ends mid-word-ish lowercase stub
    r"\.\.\.\s*$|"
    r"\b(?:il|la|lo|di|da|che|per|con|una?)\s*$"
    r")"
)

_RX_DISTRETTO_STUB = re.compile(
    r"(?i)(?:^|\n)\s*(?:-\s*)?(?:Distretto|A livello)\s*:\s*(?:dolore|fastidio)\s*\.?$"
)

_RX_TRUNC_STUB = re.compile(
    r"(?i)\b[A-ZÀÈÉÌÒÙ][a-zàèéìòù]{2,6}\.(?:\s|$)"  # es. Granc.
)

_RX_SHOULDER_TEST = re.compile(
    r"(?i)\b(?:sopraspinos\w*|sovraspinos\w*|pollice\s+in\s+basso|empty\s+can|jobe)\b"
)

_RX_O_IN_P1 = re.compile(
    r"(?i)\b(?:"
    r"tart|sticky|palpaz\w*|ipertono|trigger\s*point|"
    r"disfunzione\s+somatica|\bds\b|tono\s+muscolare"
    r")\b"
)


def gate_soap_document(
    doc: SoapDocument,
    *,
    grezzo: str,
    factset: FactSet,
    min_domain_recall: float = 0.8,
) -> ValidationReport:
    """
    Fail-closed: ok=False se errori (coverage, ASR dump, trunc, O rules).
    """
    issues: List[GateIssue] = []
    s = doc.subjective or {}
    o = doc.objective or {}
    descr = str(s.get("descrizione_sintomi") or "")
    storia = str(s.get("storia_clinica") or "")

    # --- Domain coverage vs grezzo inventory ---
    expected = _expected_domains_from_grezzo(grezzo)
    present = set(s.get("_strangler_domains") or []) | _domains_mentioned_in_text(
        descr + " " + storia
    )
    # Also accept factset domains as compiled intent
    present |= set(factset.domain_refs())
    if expected:
        hit = expected & present
        recall = len(hit) / max(1, len(expected))
        if recall < min_domain_recall:
            missing = sorted(expected - present)
            issues.append(
                GateIssue(
                    code="S_DOMAIN_COVERAGE",
                    message=(
                        f"Recall domini {recall:.2f} < {min_domain_recall:.2f}; "
                        f"mancanti={missing}"
                    ),
                    severity="error",
                    path="subjective.descrizione_sintomi",
                )
            )
    else:
        recall = 1.0

    # --- No ASR dump in S ---
    if _looks_like_asr_dump(descr):
        issues.append(
            GateIssue(
                code="S_ASR_DUMP",
                message="descrizione_sintomi contiene marker dump ASR/dialogo",
                severity="error",
                path="subjective.descrizione_sintomi",
            )
        )

    if _RX_DISTRETTO_STUB.search(descr.strip()):
        issues.append(
            GateIssue(
                code="S_STUB_DISTRETTO",
                message="S ridotta a stub Distretto: dolore/fastidio",
                severity="error",
                path="subjective.descrizione_sintomi",
            )
        )

    # --- Mid-truncation ---
    for path, text in (
        ("subjective.descrizione_sintomi", descr),
        ("objective.segni_clinici", str(o.get("segni_clinici") or "")),
        ("objective.limitazioni", str(o.get("limitazioni") or "")),
        ("objective.note", str(o.get("note") or "")),
    ):
        t = text.strip()
        if len(t) >= 40 and _RX_MID_TRUNC.search(t):
            issues.append(
                GateIssue(
                    code="MID_TRUNCATION",
                    message=f"Possibile troncamento a metà frase in {path}",
                    severity="error",
                    path=path,
                )
            )

    # --- O slot rules + note→DS solo strutturali ---
    ds = o.get("disfunzioni_somatiche") or []
    if isinstance(ds, list):
        for i, item in enumerate(ds):
            if not isinstance(item, dict):
                issues.append(
                    GateIssue(
                        code="O_DS_NOT_TYPED",
                        message=f"DS[{i}] non tipizzata",
                        severity="error",
                        path=f"objective.disfunzioni_somatiche[{i}]",
                    )
                )
                continue
            if not item.get("structural"):
                issues.append(
                    GateIssue(
                        code="O_DS_FROM_NOTE",
                        message="DS senza flag structural (vietato da note libere)",
                        severity="error",
                        path=f"objective.disfunzioni_somatiche[{i}]",
                    )
                )

    # Anatomy sanity: sopraspinoso / empty-can → spalla, mai polso/mano
    o_blob = (
        str(o.get("segni_clinici") or "")
        + "\n"
        + str(o.get("limitazioni") or "")
        + "\n"
        + str(o.get("note") or "")
    )
    blob = (descr + " " + o_blob).lower()
    grezzo_low = (grezzo or "").lower()
    if (
        "sopraspinoso" in grezzo_low
        or "sovraspinoso" in grezzo_low
        or "sovraspinato" in grezzo_low
        or _RX_SHOULDER_TEST.search(o_blob)
    ):
        if re.search(
            r"(?i)(?:polso|mano)\s*[:/].{0,80}(?:sopraspinos|sovraspinos|pollice\s+in\s+basso)",
            o_blob,
        ) or re.search(
            r"(?i)(?:sopraspinos|sovraspinos).{0,40}(?:polso|mano)|(?:polso|mano).{0,40}(?:sopraspinos|sovraspinos)",
            blob,
        ):
            issues.append(
                GateIssue(
                    code="ANATOMY_MISMAP",
                    message=(
                        "Test/reperto sopraspinoso (o pollice-in-basso) sotto polso/mano; "
                        "atteso slot spalla"
                    ),
                    severity="error",
                    path="objective",
                )
            )

    # Drop/fail su tronchi ASR in O (es. «Granc.»)
    for path, text in (
        ("objective.segni_clinici", str(o.get("segni_clinici") or "")),
        ("objective.limitazioni", str(o.get("limitazioni") or "")),
        ("objective.note", str(o.get("note") or "")),
    ):
        if _RX_TRUNC_STUB.search(text) and not re.search(
            r"(?i)\b(?:dx|sx|rom|vas|rm|rx|ecg|emg|mtp|atm)\.", text
        ):
            issues.append(
                GateIssue(
                    code="O_TRUNC_STUB",
                    message=f"Possibile stub ASR troncato (es. Granc.) in {path}",
                    severity="error",
                    path=path,
                )
            )

    # --- P1 da sintomi, non da O (fail-closed su leak jargon esame) ---
    a = doc.assessment or {}
    codes = a.get("classificazione_icd") if isinstance(a, dict) else None
    n_p1 = n_p2 = n_p3 = 0
    if isinstance(codes, list):
        for i, row in enumerate(codes):
            if not isinstance(row, dict):
                continue
            ambito = str(row.get("ambito") or "").lower()
            tipo = str(row.get("tipo") or "").lower()
            fonte = str(row.get("fonte_codifica") or "").lower()
            cond = str(row.get("condizione") or "")
            is_p1 = (
                ambito == "p1_attuali"
                or tipo in ("attuale", "sintomo", "current", "p1")
                or fonte in ("sintomi_anamnesi", "motivo_consulto", "icf_paziente")
            )
            is_p2 = ambito == "p2_baseline" or tipo in (
                "pregresso",
                "anamnesi",
                "baseline",
                "p2",
            )
            is_p3 = ambito == "p3_valutazione_o" or tipo in (
                "obiettivo",
                "ds",
                "icf",
                "p3",
            )
            if is_p1:
                n_p1 += 1
                if _RX_O_IN_P1.search(cond) or fonte in (
                    "esame_obiettivo",
                    "icf_terapista",
                    "funzionamento_o_a",
                ):
                    issues.append(
                        GateIssue(
                            code="P1_FROM_O",
                            message=(
                                f"P1[{i}] da reperto O / jargon esame "
                                f"(condizione o fonte non-sintomo)"
                            ),
                            severity="error",
                            path=f"assessment.classificazione_icd[{i}]",
                        )
                    )
            elif is_p2:
                n_p2 += 1
            elif is_p3:
                n_p3 += 1

    metrics: Dict[str, Any] = {
        "domain_expected": sorted(expected),
        "domain_present": sorted(present),
        "domain_recall": round(recall, 3) if expected else 1.0,
        "s_len": len(descr),
        "n_ds": len(ds) if isinstance(ds, list) else 0,
        "n_p1": n_p1,
        "n_p2": n_p2,
        "n_p3": n_p3,
        "n_issues_error": sum(1 for i in issues if i.severity == "error"),
        "issue_codes": sorted({i.code for i in issues}),
    }
    ok = not any(i.severity == "error" for i in issues)
    return ValidationReport(ok=ok, issues=issues, metrics=metrics)


def _expected_domains_from_grezzo(grezzo: str) -> Set[str]:
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        raw = inventario_domini_sintomatici(grezzo) or set()
    except Exception:
        raw = set()
    return set(anatomy_refs_from_inventory_domains(raw))


def _domains_mentioned_in_text(text: str) -> Set[str]:
    from core.soap_strangler.anatomy import CANONICAL_ANATOMY, resolve_anatomy_ref

    low = str(text or "").lower()
    out: Set[str] = set()
    for aid, meta in CANONICAL_ANATOMY.items():
        for syn in meta.get("synonyms") or ():
            if str(syn).lower() in low:
                out.add(aid)
                break
        lab = label_it(aid).lower()
        if lab and lab in low:
            out.add(aid)
    # also resolve whole tokens
    for tok in re.findall(r"[a-zàèéìòù]{4,}", low):
        ref = resolve_anatomy_ref(tok)
        if ref:
            out.add(ref)
    return out


def _looks_like_asr_dump(text: str) -> bool:
    s = str(text or "")
    if not s or len(s) < 80:
        return False
    if _RX_ASR_MARKERS.search(s):
        return True
    # densità di filler dialogo
    fillers = len(re.findall(r"(?i)\b(?:allora|quindi|ecco|capito|va beh|mmm)\b", s))
    if fillers >= 6 and len(s) > 400:
        return True
    # troppi timestamp
    if len(re.findall(r"\b\d{1,2}:\d{2}\b", s)) >= 3:
        return True
    return False
