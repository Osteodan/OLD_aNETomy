# -*- coding: utf-8 -*-
"""
SOAP S completeness agent (MVP) — grezzo ↔ Subjective gap detect + patch.

Deterministic, evidence-gated. No invented facts. Does not rewrite O/A/P.
Respects SOAP_V1_LOCK / s_prosa_lock: when S prosa is owned, report-only
(+ optional Step1 inventory enrich); when unlocked, apply scrub/gap-fill.

Enable: ANETOMY_SOAP_S_AGENT=1 (default ON on this experimental copy).
Disable: ANETOMY_SOAP_S_AGENT=0
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set

_RX_TS = re.compile(r"\d{1,2}:\d{2}\s*")
_RX_PATH_IN_S = re.compile(
    r"(?i)\b(?:ortoped|infiltraz|fisioterap|osteopat|risonanza|\brm\b|"
    r"percorso\s+(?:di\s+)?cure|iter\s+(?:diagnost|terapeut))\b"
)
_RX_FANS_IN_S = re.compile(r"(?i)(?:antinfiammator|\bfans\b)")
_RX_APR_MASH = re.compile(
    r"(?i)(?:per\s+cui|provando\s+due\s+bite|"
    r"intervento.{0,80}bite|bite.{0,80}tiroid|"
    r"tiroid.{0,60}euthyrox.{0,40}frattur)"
)
_RX_LAT_TOKEN = re.compile(
    r"(?i)\b(?:sinistr\w*|destr\w*|\bsx\b|\bdx\b)\b"
)

# Domini che in S devono avere lato se grezzo lo attesta in finestra
_LATERALITY_DOMAIN_RX: Dict[str, str] = {
    "ginocchio": r"(?i)\bginocch\w*",
    "spalla": r"(?i)\bspall\w*",
    "mano": r"(?i)\b(?:mano|mani)\b",
    "anca": r"(?i)\banca\b",
}


def soap_s_agent_enabled() -> bool:
    """Default ON (copia sperimentale). Disattiva: ANETOMY_SOAP_S_AGENT=0."""
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_S_AGENT_ENABLED", True))
    except Exception:
        raw = os.getenv("ANETOMY_SOAP_S_AGENT", "1").strip().lower()
        return raw not in ("0", "false", "no", "off")


def _clean(tr: str) -> str:
    t = _RX_TS.sub(" ", str(tr or ""))
    return re.sub(r"\s+", " ", t).strip()


def _s_bundle(soap: Optional[Dict[str, Any]], *, descrizione: str = "", storia: str = "") -> str:
    parts: List[str] = []
    if descrizione:
        parts.append(descrizione)
    if storia:
        parts.append(storia)
    if isinstance(soap, dict):
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        if not descrizione:
            raw = sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or ""
            if isinstance(raw, list):
                parts.append(" ".join(str(x) for x in raw if str(x).strip()))
            else:
                parts.append(str(raw or ""))
        if not storia:
            parts.append(str(sub.get("storia_clinica") or ""))
        for k in ("fattori_aggravanti", "fattori_allevianti"):
            v = sub.get(k)
            if isinstance(v, list):
                parts.append(" ".join(str(x) for x in v if str(x).strip()))
            elif v:
                parts.append(str(v))
    return " ".join(p for p in parts if p)


def _domains_in_text(text: str) -> Set[str]:
    low = str(text or "").lower()
    out: Set[str] = set()
    checks = (
        ("cervicale", r"cervical|\bcoll[oi]\b|(?:mal\s+di\s+)?capo\b"),
        ("lombare", r"lomb|dorso[\s\-]?lomb|mal\s+di\s+schiena|\bschiena\b"),
        ("ginocchio", r"ginocch"),
        ("spalla", r"spall"),
        ("mano", r"\b(?:mano|mani)\b"),
        ("piede", r"\b(?:piede|piedi|alluce|plantare|capsulit)"),
        ("masticazione", r"mastic|mandibol|mascell|\batm\b|brux|digrign|grign|serrament|bite"),
        ("mandibolare", r"mastic|mandibol|mascell|\batm\b|brux|digrign|grign|serrament"),
        ("voce", r"\bvoce\b|lingua|fonaz|doppiator"),
        ("anca", r"\banca\b"),
    )
    for name, rx in checks:
        if re.search(rx, low, flags=re.I):
            out.add(name)
    return out


def _norm_domain_set(domains: Set[str]) -> Set[str]:
    """Collapse masticazione/mandibolare alias for gap compare."""
    out = set(domains)
    if "masticazione" in out or "mandibolare" in out:
        out.add("masticazione")
        out.add("mandibolare")
    return out


@dataclass
class SGap:
    kind: str
    detail: str
    evidence: str = ""
    proposed_patch: str = ""

    def as_dict(self) -> Dict[str, str]:
        return asdict(self)


@dataclass
class SAgentReport:
    grezzo_domains: List[str] = field(default_factory=list)
    s_domains: List[str] = field(default_factory=list)
    gaps: List[SGap] = field(default_factory=list)
    applied: bool = False
    patches_applied: List[str] = field(default_factory=list)
    skipped_reason: str = ""
    step1_enriched: bool = False

    @property
    def ok(self) -> bool:
        return not self.gaps

    def as_dict(self) -> Dict[str, Any]:
        return {
            "grezzo_domains": list(self.grezzo_domains),
            "s_domains": list(self.s_domains),
            "gaps": [g.as_dict() for g in self.gaps],
            "applied": self.applied,
            "patches_applied": list(self.patches_applied),
            "skipped_reason": self.skipped_reason,
            "step1_enriched": self.step1_enriched,
            "ok": self.ok,
            "n_gaps": len(self.gaps),
        }


def _lato_vicino(text: str, token_rx: str, *, window: int = 55) -> str:
    tr = str(text or "")
    sides: Set[str] = set()
    for m in re.finditer(token_rx, tr, flags=re.I):
        win = tr[max(0, m.start() - window) : min(len(tr), m.end() + window)]
        if re.search(r"(?i)\b(?:destr[oaie]|\bdx\b)\b", win):
            sides.add("destra")
        if re.search(r"(?i)\b(?:sinistr[oaie]|\bsx\b)\b", win):
            sides.add("sinistra")
    if len(sides) == 1:
        return next(iter(sides))
    return ""


def analyze_s_gaps(
    grezzo: str,
    *,
    soap: Optional[Dict[str, Any]] = None,
    descrizione: str = "",
    storia: str = "",
) -> SAgentReport:
    """
    Confronta inventario grezzo vs Subjective S.
    Solo detection — nessun mutate.
    """
    tr = _clean(grezzo)
    report = SAgentReport()
    if len(tr) < 60:
        report.skipped_reason = "grezzo_too_short"
        return report

    from core.s_clinical_inventory import (
        inventario_domini_sintomatici,
        path_cura_lines,
        _fans_senza_recupero_da_grezzo,
        linee_sintomi_inventario_da_grezzo,
        voce_sintomo_e_stub,
    )

    grezzo_dom = _norm_domain_set(inventario_domini_sintomatici(tr))
    # Anca da sola (protesi APR) non è dominio sintomatico S salvo dolore/fastidio attestato
    if "anca" in grezzo_dom and not re.search(
        r"(?i)(?:dolor|fastid|limit|problem).{0,60}\banca\b|"
        r"\banca\b.{0,60}(?:dolor|fastid|limit|problem|guidare)",
        tr,
    ):
        grezzo_dom.discard("anca")
    # Domini sintomatici: solo descrizione (non APR/storia — evita falsi positivi)
    ds = descrizione or ""
    if not ds and isinstance(soap, dict):
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        raw = sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or ""
        if isinstance(raw, list):
            ds = " ".join(str(x) for x in raw if str(x).strip())
        else:
            ds = str(raw or "")
    fattori_blob = ""
    if isinstance(soap, dict):
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        for k in ("fattori_aggravanti", "fattori_allevianti"):
            v = sub.get(k)
            if isinstance(v, list):
                fattori_blob += " " + " ".join(str(x) for x in v if str(x).strip())
            elif v:
                fattori_blob += " " + str(v)
    s_symptom_text = f"{ds} {fattori_blob}".strip()
    s_dom = _norm_domain_set(_domains_in_text(s_symptom_text))
    report.grezzo_domains = sorted(grezzo_dom)
    report.s_domains = sorted(s_dom)
    # Bundle pieno solo per path/FANS (possono vivere anche in storia se già migrati)
    bundle = _s_bundle(soap, descrizione=ds or descrizione, storia=storia)

    # Missing domains
    for dom in sorted(grezzo_dom):
        if dom == "mandibolare" and "masticazione" in s_dom:
            continue
        if dom == "masticazione" and "mandibolare" in s_dom:
            continue
        if dom not in s_dom:
            inv = linee_sintomi_inventario_da_grezzo(tr)
            patch = ""
            for line in inv.get("sintomi_attuali") or []:
                if dom in _domains_in_text(line) or (
                    dom in ("masticazione", "mandibolare")
                    and _domains_in_text(line) & {"masticazione", "mandibolare"}
                ):
                    patch = line
                    break
            report.gaps.append(
                SGap(
                    kind="domain",
                    detail=f"missing_domain:{dom}",
                    evidence=dom,
                    proposed_patch=patch,
                )
            )

    # Path of care
    path_lines = path_cura_lines(tr)
    if path_lines and not _RX_PATH_IN_S.search(bundle):
        report.gaps.append(
            SGap(
                kind="path_cura",
                detail="missing_path_of_care",
                evidence=path_lines[0][:160],
                proposed_patch=path_lines[0],
            )
        )

    # FANS without recovery
    if _fans_senza_recupero_da_grezzo(tr) and not _RX_FANS_IN_S.search(bundle):
        report.gaps.append(
            SGap(
                kind="hpi_slot",
                detail="missing_fans_senza_recupero",
                evidence="fans",
                proposed_patch=(
                    "Assunzione di antinfiammatori/FANS senza recupero utile "
                    "della mobilità/sintomi."
                ),
            )
        )

    # Laterality: domain present in S but missing side when grezzo attests it
    # (ds already resolved above)
    for dom, tok in _LATERALITY_DOMAIN_RX.items():
        if dom not in grezzo_dom and dom not in s_dom:
            continue
        lato = _lato_vicino(tr, tok)
        if not lato:
            continue
        # Segment covering this domain in S
        if not re.search(tok, ds, flags=re.I) and dom not in s_dom:
            continue
        # Find domain mention in S and check nearby side
        ok_lat = False
        for m in re.finditer(tok, ds, flags=re.I):
            win = ds[max(0, m.start() - 40) : min(len(ds), m.end() + 40)]
            if _RX_LAT_TOKEN.search(win):
                ok_lat = True
                break
        if not ok_lat and re.search(tok, ds, flags=re.I):
            report.gaps.append(
                SGap(
                    kind="laterality",
                    detail=f"missing_laterality:{dom}:{lato}",
                    evidence=lato,
                    proposed_patch=f"{dom} {lato}",
                )
            )

    # Anti-stub on descrizione
    if ds and voce_sintomo_e_stub(ds) and len(grezzo_dom) >= 2:
        report.gaps.append(
            SGap(
                kind="stub",
                detail="descrizione_sintomi_stub_vs_multi_domain_grezzo",
                evidence=",".join(sorted(grezzo_dom)[:6]),
            )
        )

    # APR mashup in storia
    sc = storia or ""
    if not sc and isinstance(soap, dict):
        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        sc = str(sub.get("storia_clinica") or "")
    if sc and _RX_APR_MASH.search(sc):
        report.gaps.append(
            SGap(
                kind="apr_atom",
                detail="apr_mashup_detected",
                evidence="mashup",
                proposed_patch="scrub_storia_clinica_apr",
            )
        )

    return report


def can_apply_s_prosa_patches(soap: Optional[Dict[str, Any]]) -> tuple[bool, str]:
    """
    False when this SOAP document owns S prosa (V1 / B / operatore / EC lock).

    Do NOT gate on the global Pipeline B flag alone — that would disable the
    agent for every unlocked local SOAP while B is the system canone.
    """
    if not isinstance(soap, dict):
        return True, ""
    try:
        from core.s_prosa_lock import soap_v1_locked, s_prosa_locked

        if soap_v1_locked(soap):
            return False, "soap_v1_locked"
        if s_prosa_locked(soap):
            return False, "s_prosa_locked"
    except Exception:
        pass
    # Document-level B/browser ownership (not global flag)
    if soap.get("_soap_browser_grezzo"):
        return False, "browser_grezzo"
    if soap.get("_soap_pipeline_b") or soap.get("_s_da_compose_stabile"):
        return False, "pipeline_b_owned"
    if soap.get("_soap_lock_operatore_sintomi") or soap.get("_operator_lock_sintomi"):
        return False, "operator_lock"
    try:
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters

        if skip_legacy_soap_rewriters(soap):
            return False, "skip_legacy_rewriters"
    except Exception:
        pass
    return True, ""


def _seed_descrizione_from_inventory(grezzo: str) -> str:
    """Build a thin seed from inventory lines (evidence-gated only)."""
    from core.s_clinical_inventory import (
        linee_sintomi_inventario_da_grezzo,
        path_cura_lines,
    )

    inv = linee_sintomi_inventario_da_grezzo(grezzo)
    lines: List[str] = []
    for ln in inv.get("sintomi_attuali") or []:
        s = str(ln or "").strip()
        if s:
            lines.append(s)
    for ln in inv.get("storia_recente") or []:
        s = str(ln or "").strip()
        if s and s not in lines:
            lines.append(s)
    for ln in path_cura_lines(grezzo):
        s = str(ln or "").strip()
        if s and s not in lines:
            lines.append(s)
    if not lines:
        return ""
    # Narrative-ish seed; scrub will format to canone elenco when unlocked
    return " ".join(lines)


def apply_s_agent_patches(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    report: Optional[SAgentReport] = None,
) -> SAgentReport:
    """
    Apply deterministic gap-fills. Mutates soap in place when allowed.
    Never invents facts; fail-closed on errors.
    """
    tr = _clean(grezzo)
    rep = report or analyze_s_gaps(grezzo, soap=soap)
    if not isinstance(soap, dict):
        rep.skipped_reason = "no_soap"
        return rep

    # Step1 inventory enrich (always safe — upstream of prosa S)
    if isinstance(step1_parsed, dict) and tr:
        try:
            estr = step1_parsed.get("estratto_strutturato")
            if isinstance(estr, dict):
                from core.s_clinical_inventory import merge_inventario_in_estratto_inplace

                stats = merge_inventario_in_estratto_inplace(estr, tr)
                if (stats.get("sintomi_added") or 0) + (stats.get("storia_added") or 0):
                    rep.step1_enriched = True
                    rep.patches_applied.append("step1_inventory_merge")
        except Exception:
            pass

    if not soap.get("_trascrizione_riferimento") and tr:
        soap["_trascrizione_riferimento"] = tr[:200000]

    allow, reason = can_apply_s_prosa_patches(soap)
    if not allow:
        # APR/fattori still ok unless V1 lock freezes storia
        try:
            from core.s_prosa_lock import soap_v1_locked

            v1 = soap_v1_locked(soap)
        except Exception:
            v1 = False
        if not v1 and rep.gaps:
            try:
                from core.soap_extract_quality import (
                    scrub_storia_clinica_apr_su_soap,
                    scrub_fattori_modulanti_su_soap,
                )

                if scrub_storia_clinica_apr_su_soap(
                    soap, transcript=tr, step1_parsed=step1_parsed
                ):
                    rep.patches_applied.append("apr_scrub")
                    rep.applied = True
                if scrub_fattori_modulanti_su_soap(soap):
                    rep.patches_applied.append("fattori_scrub")
                    rep.applied = True
            except Exception:
                pass
        rep.skipped_reason = reason or "locked"
        # Re-analyze after APR-only patches
        if rep.applied:
            refreshed = analyze_s_gaps(grezzo, soap=soap)
            refreshed.applied = True
            refreshed.patches_applied = list(rep.patches_applied)
            refreshed.skipped_reason = rep.skipped_reason
            refreshed.step1_enriched = rep.step1_enriched
            return refreshed
        return rep

    if not tr:
        rep.skipped_reason = "no_transcript"
        return rep

    from core.soap_extract_quality import (
        scrub_descrizione_sintomi_motivo,
        scrub_storia_clinica_apr_su_soap,
        scrub_fattori_modulanti_su_soap,
    )
    from core.s_clinical_inventory import voce_sintomo_e_stub

    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub

    ds = str(sub.get("descrizione_sintomi") or "").strip()
    need_seed = (not ds) or (
        any(g.kind in ("domain", "stub") for g in rep.gaps) and voce_sintomo_e_stub(ds)
    )
    # Also seed if domains missing even if prose is long but incomplete
    missing_dom = [g for g in rep.gaps if g.kind == "domain"]
    if missing_dom and not need_seed:
        # Append proposed patches then scrub
        extras = [g.proposed_patch for g in missing_dom if g.proposed_patch]
        if extras:
            body = ds.rstrip()
            if body and not body.endswith((".", "!", "?")):
                body += "."
            ds = (body + " " + " ".join(extras)).strip() if body else " ".join(extras)
            need_seed = False
            # mark for write below
            sub["_s_agent_pending_ds"] = ds

    if need_seed:
        seed = _seed_descrizione_from_inventory(tr)
        if seed:
            ds = seed
            sub["_s_agent_pending_ds"] = ds

    pending = str(sub.pop("_s_agent_pending_ds", "") or ds)
    if pending:
        try:
            # Pass soap=None so global Pipeline B flag does not no-op the scrub;
            # ownership was already gated by can_apply_s_prosa_patches.
            cleaned = scrub_descrizione_sintomi_motivo(
                pending,
                transcript=tr,
                step1_parsed=step1_parsed,
                soap=None,
            )
            if cleaned and cleaned != str(sub.get("descrizione_sintomi") or ""):
                _write_descrizione_sintomi_agent(soap, cleaned)
                rep.patches_applied.append("descrizione_sintomi_gapfill")
                rep.applied = True
        except Exception:
            pass

    try:
        if scrub_storia_clinica_apr_su_soap(
            soap, transcript=tr, step1_parsed=step1_parsed
        ):
            rep.patches_applied.append("apr_scrub")
            rep.applied = True
    except Exception:
        pass
    try:
        if scrub_fattori_modulanti_su_soap(soap):
            rep.patches_applied.append("fattori_scrub")
            rep.applied = True
    except Exception:
        pass

    # Path / FANS may still be missing after scrub if seed was empty — append once
    try:
        refreshed_pre = analyze_s_gaps(grezzo, soap=soap)
        ds2 = str(
            (soap.get("subjective") or {}).get("descrizione_sintomi") or ""
        ).strip()
        extras2: List[str] = []
        for g in refreshed_pre.gaps:
            if g.kind in ("path_cura", "hpi_slot") and g.proposed_patch:
                if g.proposed_patch.lower() not in ds2.lower():
                    extras2.append(g.proposed_patch)
        if extras2 and can_apply_s_prosa_patches(soap)[0]:
            body = ds2.rstrip()
            if body and not body.endswith((".", "!", "?")):
                body += "."
            merged = (body + " " + " ".join(extras2)).strip() if body else " ".join(extras2)
            cleaned2 = scrub_descrizione_sintomi_motivo(
                merged, transcript=tr, step1_parsed=step1_parsed, soap=None
            )
            if cleaned2:
                _write_descrizione_sintomi_agent(soap, cleaned2)
                rep.patches_applied.append("path_fans_append")
                rep.applied = True
    except Exception:
        pass

    refreshed = analyze_s_gaps(grezzo, soap=soap)
    refreshed.applied = rep.applied
    refreshed.patches_applied = list(rep.patches_applied)
    refreshed.skipped_reason = ""
    refreshed.step1_enriched = rep.step1_enriched
    return refreshed


def _write_descrizione_sintomi_agent(soap: Dict[str, Any], text: str) -> bool:
    """
    Write descrizione when unlocked. Prefer controlled setter with force only
    if unlocked; never break V1/B ownership (caller already gated).
    """
    allow, _ = can_apply_s_prosa_patches(soap)
    if not allow:
        return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    # Direct assign — file listed in prosa writer known-set (orchestrated scrub path).
    sub["descrizione_sintomi"] = str(text or "").strip()
    return True


def run_soap_s_agent(
    soap: Dict[str, Any],
    *,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    apply: bool = True,
) -> Dict[str, Any]:
    """
    Entry point for finalize/scrub hooks.

    Returns report dict; attaches ``soap['_soap_s_agent_report']``.
    No-op if flag disabled. Fail-closed on errors.
    """
    empty = SAgentReport(skipped_reason="disabled").as_dict()
    if not soap_s_agent_enabled():
        if isinstance(soap, dict):
            soap["_soap_s_agent_report"] = empty
        return empty
    if not isinstance(soap, dict):
        return SAgentReport(skipped_reason="no_soap").as_dict()

    tr = (
        transcript
        or str(soap.get("_trascrizione_riferimento") or "")
        or ""
    )
    if not tr and isinstance(step1_parsed, dict):
        tr = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("_testo_colloquio_per_tipo")
            or step1_parsed.get("testo_sorgente")
            or ""
        )
    try:
        if apply:
            rep = apply_s_agent_patches(
                soap, tr, step1_parsed=step1_parsed
            )
        else:
            rep = analyze_s_gaps(grezzo=tr, soap=soap)
        out = rep.as_dict()
        soap["_soap_s_agent_report"] = out
        return out
    except Exception as e:
        fail = SAgentReport(skipped_reason=f"error:{type(e).__name__}").as_dict()
        soap["_soap_s_agent_report"] = fail
        return fail


def patch_descrizione_text(
    descrizione: str,
    grezzo: str,
    *,
    storia: str = "",
) -> tuple[str, SAgentReport]:
    """
    Stateless helper for tests / CLI: analyze + scrub a free-text S.
    """
    soap: Dict[str, Any] = {
        "subjective": {
            "descrizione_sintomi": str(descrizione or ""),
            "storia_clinica": str(storia or ""),
        }
    }
    rep = apply_s_agent_patches(soap, grezzo)
    ds = str((soap.get("subjective") or {}).get("descrizione_sintomi") or "")
    return ds, rep
