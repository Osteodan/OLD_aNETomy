# -*- coding: utf-8 -*-
"""Shadow mode: path nuovo in parallelo senza sostituire produzione.

Hook in ``applica_motori_soap_corpus``:
  - facts shadow: default ON (log + enrich O/A/P additivo da note); opt-out ``ANETOMY_SOAP_FACTS_SHADOW=0``
  - strangler: opt-in ``ANETOMY_SOAP_STRANGLER_SHADOW=1``
Cutover: hard-off + richiede ``ANETOMY_SOAP_STRANGLER_CUTOVER=1`` se hard-off abbassato.

Flag:
  ANETOMY_SOAP_FACTS_SHADOW       → default 1 (runtime); report ``data/soap_facts_shadow/``
  ANETOMY_SOAP_STRANGLER_SHADOW=1 → pipeline strangler + report
  ANETOMY_SOAP_STRANGLER_CUTOVER=1 → ignorato finché ``_CUTOVER_HARD_OFF``
  ANETOMY_SOAP_STRANGLER_SHADOW_DIR / ANETOMY_SOAP_FACTS_SHADOW_DIR → override cartelle
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

# Hard kill cutover: produzione non sovrascrive S/O finché non si abbassa
# esplicitamente (dopo gold clinico) E si setta CUTOVER=1.
_CUTOVER_HARD_OFF = True


def strangler_shadow_enabled() -> bool:
    """Solo path strangler (pesante). Opt-in: ANETOMY_SOAP_STRANGLER_SHADOW=1."""
    raw = os.getenv("ANETOMY_SOAP_STRANGLER_SHADOW", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def shadow_enabled() -> bool:
    """Compat: True se strangler shadow attivo (facts ha flag separato, default ON)."""
    return strangler_shadow_enabled()


def cutover_enabled() -> bool:
    if _CUTOVER_HARD_OFF:
        return False
    raw = os.getenv("ANETOMY_SOAP_STRANGLER_CUTOVER", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def cutover_hard_off() -> bool:
    return bool(_CUTOVER_HARD_OFF)


def shadow_report_dir() -> Path:
    override = os.getenv("ANETOMY_SOAP_STRANGLER_SHADOW_DIR", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "data" / "soap_strangler_shadow"


def maybe_run_shadow_after_motori(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    grezzo_ref: str = "",
) -> Optional[Dict[str, Any]]:
    """
    Hook unico post-motori legacy.

    - Se shadow off → None (no-op).
    - Se shadow on → esegue path nuovo, persiste report leggibile.
    - Se cutover on AND gate accepted → sostituisce solo S/O (A/P legacy).
    - Mai spezza produzione su eccezione.
    """
    if not isinstance(soap, dict):
        return None

    tr = (
        grezzo
        or str(soap.get("_trascrizione_riferimento") or "")
        or str(soap.get("_testo_colloquio_grezzo") or "")
    ).strip()

    t0 = time.perf_counter()
        # Facts consult (default ON, logging + enrich O/A/P additivo) — indipendente da strangler.
    facts_summary = None
    try:
        from core.soap_strangler.facts_pipeline import maybe_run_facts_shadow_after_motori

        facts_summary = maybe_run_facts_shadow_after_motori(
            soap,
            grezzo=tr,
            grezzo_ref=grezzo_ref or str(soap.get("_colloquio_id") or ""),
        )
    except Exception:
        facts_summary = None

    if not strangler_shadow_enabled():
        return facts_summary

    if not tr:
        return facts_summary or {"skipped": True, "reason": "no_grezzo"}

    try:
        from core.soap_strangler.pipeline import run_strangler_pipeline

        result = run_strangler_pipeline(
            tr,
            grezzo_ref=grezzo_ref or str(soap.get("_colloquio_id") or ""),
        )
    except Exception as exc:  # noqa: BLE001 — shadow non deve mai spezzare prod
        payload = {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            "human_summary": f"SHADOW ERROR: {type(exc).__name__}: {exc}",
        }
        _persist_shadow_report(payload, grezzo_ref=grezzo_ref)
        soap["_strangler_shadow"] = {"ok": False, "error": payload["error"]}
        return payload

    report = result.get("report")
    elapsed = int((time.perf_counter() - t0) * 1000)
    draft = result.get("soap_draft") or {}
    subj = draft.get("subjective") if isinstance(draft, dict) else {}
    obj = draft.get("objective") if isinstance(draft, dict) else {}
    issues = [i.to_dict() for i in (getattr(report, "issues", None) or [])]
    domains = list(getattr(result.get("factset"), "domain_refs", lambda: [])())
    metrics = getattr(report, "metrics", {}) if report else {}

    summary = {
        "ok": bool(result.get("accepted")),
        "elapsed_ms": elapsed,
        "grezzo_sha1": getattr(result.get("factset"), "grezzo_sha1", ""),
        "grezzo_ref": grezzo_ref or str(soap.get("_colloquio_id") or ""),
        "domains": domains,
        "gate_metrics": dict(metrics) if isinstance(metrics, dict) else {},
        "issues": issues,
        "cutover_applied": False,
        "cutover_hard_off": cutover_hard_off(),
        "s_draft_preview": str((subj or {}).get("descrizione_sintomi") or "")[:600],
        "s_storia_preview": str((subj or {}).get("storia_clinica") or "")[:400],
        "o_segni_preview": str((obj or {}).get("segni_clinici") or "")[:400],
        "n_ds": len((obj or {}).get("disfunzioni_somatiche") or []),
        "p1_p2_p3": _codes_preview(draft),
        "human_summary": _human_summary(
            accepted=bool(result.get("accepted")),
            domains=domains,
            issues=issues,
            metrics=metrics if isinstance(metrics, dict) else {},
            elapsed_ms=elapsed,
        ),
    }

    if cutover_enabled() and result.get("accepted") and isinstance(draft, dict):
        if isinstance(draft.get("subjective"), dict):
            soap["subjective"] = dict(draft["subjective"])
        if isinstance(draft.get("objective"), dict):
            soap["objective"] = dict(draft["objective"])
        summary["cutover_applied"] = True

    soap["_strangler_shadow"] = {
        "ok": summary["ok"],
        "elapsed_ms": elapsed,
        "cutover_applied": summary["cutover_applied"],
        "n_issues": len(summary["issues"]),
        "domains": summary["domains"],
        "human_summary": summary["human_summary"],
    }
    _persist_shadow_report(summary, grezzo_ref=grezzo_ref or summary.get("grezzo_sha1", ""))
    return summary


def _codes_preview(draft: Any) -> str:
    if not isinstance(draft, dict):
        return ""
    a = draft.get("assessment") or {}
    if not isinstance(a, dict):
        return ""
    meta = a.get("_strangler_codes") or {}
    rows = a.get("classificazione_icd") or []
    lines = [
        f"n_p1={meta.get('n_p1', 0)} n_p2={meta.get('n_p2', 0)} n_p3={meta.get('n_p3', 0)}"
    ]
    if isinstance(rows, list):
        for row in rows[:10]:
            if not isinstance(row, dict):
                continue
            amb = row.get("ambito") or row.get("tipo") or "?"
            cond = str(row.get("condizione") or "")[:120]
            lines.append(f"  [{amb}] {cond}")
    return "\n".join(lines)


def _human_summary(
    *,
    accepted: bool,
    domains: list,
    issues: list,
    metrics: Dict[str, Any],
    elapsed_ms: int,
) -> str:
    lines = [
        f"accepted={'YES' if accepted else 'NO'}  elapsed_ms={elapsed_ms}",
        f"domains={', '.join(domains) or '(none)'}",
        (
            f"domain_recall={metrics.get('domain_recall')} "
            f"expected={metrics.get('domain_expected')} "
            f"present={metrics.get('domain_present')}"
        ),
    ]
    if issues:
        lines.append("issues:")
        for it in issues[:12]:
            code = it.get("code") if isinstance(it, dict) else getattr(it, "code", "?")
            msg = it.get("message") if isinstance(it, dict) else getattr(it, "message", "")
            sev = it.get("severity") if isinstance(it, dict) else getattr(it, "severity", "")
            lines.append(f"  - [{sev}] {code}: {msg}")
        if len(issues) > 12:
            lines.append(f"  … +{len(issues) - 12} altri")
    else:
        lines.append("issues: (none)")
    return "\n".join(lines)


def _persist_shadow_report(payload: Dict[str, Any], *, grezzo_ref: str = "") -> None:
    try:
        d = shadow_report_dir()
        d.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%dT%H%M%S")
        ref = (grezzo_ref or payload.get("grezzo_sha1") or "anon")[:40]
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(ref))
        path = d / f"shadow_{ts}_{safe}.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        # Report leggibile per review clinico / debug
        txt = d / f"shadow_{ts}_{safe}.txt"
        txt.write_text(
            str(payload.get("human_summary") or "")
            + "\n\n--- S preview ---\n"
            + str(payload.get("s_draft_preview") or "")
            + "\n\n--- O segni preview ---\n"
            + str(payload.get("o_segni_preview") or "")
            + "\n\n--- P1/P2/P3 ---\n"
            + str(payload.get("p1_p2_p3") or "")
            + "\n",
            encoding="utf-8",
        )
        metrics = d / "metrics.jsonl"
        with metrics.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "ts": ts,
                        "ok": payload.get("ok"),
                        "elapsed_ms": payload.get("elapsed_ms"),
                        "cutover_applied": payload.get("cutover_applied"),
                        "n_issues": len(payload.get("issues") or []),
                        "domains": payload.get("domains"),
                        "error": payload.get("error"),
                        "file": path.name,
                    },
                    ensure_ascii=False,
                    default=str,
                )
                + "\n"
            )
    except Exception:
        pass
