# -*- coding: utf-8 -*-
"""Validazione FactSet (pre-compilazione)."""

from __future__ import annotations

from typing import List

from core.soap_strangler.schema import FactSet, GateIssue, ValidationReport


def validate_factset(factset: FactSet, *, grezzo: str = "") -> ValidationReport:
    issues: List[GateIssue] = []
    metrics = {
        "n_facts": len(factset.facts),
        "n_domains": len(factset.domain_refs()),
        "domains": list(factset.domain_refs()),
    }

    if not str(grezzo or "").strip() and not factset.grezzo_sha1:
        issues.append(
            GateIssue(
                code="L0_MISSING",
                message="Grezzo L0 assente e nessun grezzo_sha1 sul FactSet",
                severity="error",
            )
        )

    for f in factset.facts:
        if f.must_appear and not (f.label or "").strip():
            issues.append(
                GateIssue(
                    code="FACT_EMPTY_LABEL",
                    message=f"Fact {f.fact_id} senza label",
                    severity="error",
                    path=f.fact_id,
                )
            )
        if f.kind.value == "symptom" and not f.anatomy_ref:
            issues.append(
                GateIssue(
                    code="SYMPTOM_NO_ANATOMY",
                    message=f"Sintomo senza anatomy_ref: {f.label[:60]}",
                    severity="warn",
                    path=f.fact_id,
                )
            )
        if f.must_appear and not f.evidence:
            issues.append(
                GateIssue(
                    code="FACT_NO_EVIDENCE",
                    message=f"Fact senza evidenza: {f.fact_id}",
                    severity="warn",
                    path=f.fact_id,
                )
            )

    ok = not any(i.severity == "error" for i in issues)
    return ValidationReport(ok=ok, issues=issues, metrics=metrics)
