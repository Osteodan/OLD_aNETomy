# -*- coding: utf-8 -*-
"""
Grezzo → Subjective (S) clinical coverage gate.

Priority (Daniele): same clinical facts and all of them vs grezzo.
Length / lead Jaccard do NOT matter. Fail-loud > mush (#38 style).

Flow (deterministic, evidence-gated, no invent):
1. Inventory high-signal domains (+ evolutivo cues) from grezzo.
2. After Gemini / Pipeline B / anti-shrink: check S coverage.
3. One narrative repair pass for missing facts.
4. Ban/rewrite formula openers; ASR glue / mid-caps / paren cleanup.
5. If high-signal domains still missing → mark not-persistable.

Does not touch O/A laterality scrubbers (#33). Does not promote into terapie/P.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Domini anatomici hard-gate (must appear in S if attested in grezzo).
HIGH_SIGNAL_DOMAINS: Tuple[str, ...] = (
    "cervicale",
    "lombare",
    "ginocchio",
    "spalla",
    "anca",
    "mano",
    "piede",
    "masticazione",
    "vestibolare",
)

# Cue evolutivi: soft repair when grezzo attests; not alone cause of hard-fail.
EVOLUTIVO_CUES: Tuple[str, ...] = (
    "palestra",
    "lavoro",
    "peggioramento",
    "miglioramento",
)

_ALIAS = {
    "mandibolare": "masticazione",
    "atm": "masticazione",
    "vertigini": "vestibolare",
}

# --- Grezzo attestation -------------------------------------------------------

_RX_VESTIB_TOKEN = re.compile(
    r"(?i)\b(?:"
    r"vestibolar\w*|vertigin\w*|capogir\w*|girament\w*|"
    r"barcoll\w*|sballo|ubriac\w*|instabilit\w*\s+(?:generale|postural)|"
    r"equilibrio|acufen\w*|mal\s+di\s+mare"
    r")\b"
)
_RX_VESTIB_SYMPTOM = re.compile(
    r"(?i)\b(?:"
    r"sent\w*|rifer\w*|avvert\w*|dolor\w*|fastid\w*|problem\w*|"
    r"peggior|miglior|ancora|quando|dopo|da\s+quando"
    r")\b"
)

_RX_CUE_ATTEST: Dict[str, re.Pattern[str]] = {
    "palestra": re.compile(
        r"(?i)\b(?:palestra|allenament\w*|attivit[aà]\s+sportiv\w*)\b"
    ),
    "lavoro": re.compile(
        r"(?i)\b(?:lavor\w*|postazione\s+di\s+lavoro|scrivania|ufficio|"
        r"professione|mestiere)\b"
    ),
    "peggioramento": re.compile(
        r"(?i)\b(?:peggior\w*|si\s+[eè]\s+aggravat\w*|ripres[oa]\s+(?:il\s+)?"
        r"(?:dolor|fastid)|tornat\w*\s+(?:il\s+)?(?:dolor|fastid))\b"
    ),
    "miglioramento": re.compile(
        r"(?i)\b(?:miglior\w*|sta\s+meglio|sent\w*\s+meglio|"
        r"beneficio|migliorat\w*)\b"
    ),
}

_RX_CUE_IN_S: Dict[str, re.Pattern[str]] = {
    "palestra": re.compile(
        r"(?i)\b(?:palestra|allenament\w*|attivit[aà]\s+sportiv\w*)\b"
    ),
    "lavoro": re.compile(
        r"(?i)\b(?:lavor\w*|postazione|scrivania|ufficio|professione)\b"
    ),
    "peggioramento": re.compile(r"(?i)\b(?:peggior\w*|aggravat\w*)\b"),
    "miglioramento": re.compile(r"(?i)\b(?:miglior\w*|beneficio|meglio)\b"),
}

_CUE_PATCH: Dict[str, str] = {
    "palestra": (
        "Riferisce anche ripresa/sollecitazione in palestra o allenamento, "
        "come documentato nel colloquio."
    ),
    "lavoro": (
        "Riferisce inoltre il ruolo del carico lavorativo / postura di lavoro "
        "sulla sintomatologia, come descritto nel colloquio."
    ),
    "peggioramento": (
        "Riferisce fasi di peggioramento rispetto al periodo precedente, "
        "come descritto nel colloquio."
    ),
    "miglioramento": (
        "Riferisce anche fasi di miglioramento rispetto al periodo precedente, "
        "come descritto nel colloquio."
    ),
}

# Formule opener da bandire / riscrivere (212/213).
_RX_FORMULA_MOTIVO = re.compile(
    r"(?i)^(?P<sub>(?:Il|La)\s+paziente\s+)?"
    r"(?:riferisce\s+)?"
    r"(?:"
    r"come\s+motivo\s+principale\s+di\s+consulto|"
    r"come\s+motivo\s+di\s+consulto\s+principale|"
    r"come\s+motivo\s+di\s+consulto|"
    r"come\s+motivo\s+principale|"
    r"il\s+motivo\s+attuale\s+del\s+consulto\s+riguarda|"
    r"il\s+motivo\s+attuale\s+del\s+consulto\s+[eè]|"
    r"il\s+motivo\s+di\s+consulto\s+(?:principale\s+)?(?:[eè]|riguarda)"
    r")\s+"
)

_RX_MOTIVO_ATTUALE_BARE = re.compile(
    r"(?i)^Il\s+motivo\s+attuale\s+del\s+consulto\s+"
    r"(?:riguarda|è|e)\s+"
)

# Glue / mid-caps / paren noise
_RX_ALTRO_CENTRO_PAREN = re.compile(
    r"(?i)\(\s*altro\s+centro\s*\)|"
    r"\bmigliorat\w*\s+rispetto\s+(?:alla\s+gestione\s+)?(?:in\s+)?altro\s+centro\b|"
    r"\bvisita\s+in\s+altro\s+centro\b"
)
_RX_GLUED_CLINICAL = re.compile(
    r"(?i)\b(?P<a>"
    r"mare|collo|capo|dolore|fastidio|ginocchio|spalla|piede|mano|"
    r"lombare|cervicale|anca|schiena|vertigine|vertigini"
    r")(?P<b>"
    r"bloccato|bloccata|bloccati|limitato|limitata|ridotto|ridotta|"
    r"doloroso|dolorosa|infiammato|infiammata|gonfio|gonfia|"
    r"sinistro|sinistra|destro|destra"
    r")\b"
)
_RX_SPACE_AFTER_PUNCT = re.compile(r"([.!?:,;])(?=[A-Za-zÀ-ÖØ-öø-ÿ])")
_RX_MULTI_SPACE = re.compile(r"[ \t]{2,}")


@dataclass
class CoverageReport:
    grezzo_domains: Set[str] = field(default_factory=set)
    s_domains: Set[str] = field(default_factory=set)
    missing_domains: Set[str] = field(default_factory=set)
    grezzo_cues: Set[str] = field(default_factory=set)
    missing_cues: Set[str] = field(default_factory=set)
    repaired_domains: List[str] = field(default_factory=list)
    repaired_cues: List[str] = field(default_factory=list)
    formula_rewritten: bool = False
    glue_cleaned: bool = False
    complete: bool = True
    fail_loud: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "grezzo_domains": sorted(self.grezzo_domains),
            "s_domains": sorted(self.s_domains),
            "missing_domains": sorted(self.missing_domains),
            "grezzo_cues": sorted(self.grezzo_cues),
            "missing_cues": sorted(self.missing_cues),
            "repaired_domains": list(self.repaired_domains),
            "repaired_cues": list(self.repaired_cues),
            "formula_rewritten": self.formula_rewritten,
            "glue_cleaned": self.glue_cleaned,
            "complete": self.complete,
            "fail_loud": self.fail_loud,
        }


def s_clinical_coverage_enabled() -> bool:
    raw = os.getenv("ANETOMY_S_CLINICAL_COVERAGE", "1").strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    try:
        from core.config import Config

        return bool(getattr(Config, "S_CLINICAL_COVERAGE_ENABLED", True))
    except Exception:
        return True


def _norm_domain(d: str) -> str:
    key = str(d or "").strip().lower()
    return _ALIAS.get(key, key)


def _evidenza_vestibolare_grezzo(transcript: str) -> bool:
    tr = str(transcript or "")
    if len(tr) < 40:
        return False
    for m in _RX_VESTIB_TOKEN.finditer(tr):
        win = tr[max(0, m.start() - 70) : min(len(tr), m.end() + 70)]
        if re.search(
            r"(?i)\b(?:non\s+(?:ha|ha\s+pi[uù]|pi[uù])\s+(?:vertigin|sballo)|"
            r"senza\s+vertigin|risolt\w*\s+vertigin)",
            win,
        ):
            continue
        if _RX_VESTIB_SYMPTOM.search(win) or m.group(0).lower().startswith(
            ("vertigin", "barcoll", "sballo", "ubriac", "vestib")
        ):
            return True
    return False


def _frase_vestibolare_da_grezzo(transcript: str) -> str:
    tr = str(transcript or "")
    if not _evidenza_vestibolare_grezzo(tr):
        return ""
    bits: List[str] = []
    if re.search(r"(?i)\b(?:barcoll|ubriac|sballo)\b", tr):
        bits.append(
            "sensazione di instabilità / barcollamento "
            "(descritta anche come sentirsi ubriaca/ubriaco)"
        )
    elif re.search(r"(?i)\bvertigin", tr):
        bits.append("vertigini / giramenti di capo")
    else:
        bits.append("sintomi vestibolari / di equilibrio")
    if re.search(r"(?i)audio[\s\-]?vestibolare|esame\s+vestibolare", tr):
        bits.append("con riferimento a esame audio-vestibolare nel percorso")
    body = ", ".join(bits)
    return f"Riferisce inoltre {body}, come documentato nel colloquio."


def inventory_high_signal_domains(transcript: str) -> Set[str]:
    """Domini high-signal attestati nel grezzo (evidence-gated)."""
    tr = str(transcript or "")
    out: Set[str] = set()
    if len(tr) < 40:
        return out
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        for d in inventario_domini_sintomatici(tr) or []:
            nd = _norm_domain(d)
            if nd in HIGH_SIGNAL_DOMAINS:
                out.add(nd)
    except Exception:
        pass
    if not out:
        try:
            from core.soap_extract_quality import _inventario_domini_da_grezzo

            for d in _inventario_domini_da_grezzo(tr) or []:
                nd = _norm_domain(d)
                if nd in HIGH_SIGNAL_DOMAINS:
                    out.add(nd)
        except Exception:
            pass
    if _evidenza_vestibolare_grezzo(tr):
        out.add("vestibolare")
    return out


def inventory_evolutivo_cues(transcript: str) -> Set[str]:
    tr = str(transcript or "")
    if len(tr) < 40:
        return set()
    return {k for k, rx in _RX_CUE_ATTEST.items() if rx.search(tr)}


def domains_in_s_text(text: str) -> Set[str]:
    """Domini high-signal presenti nella prosa S (incluso vestibolare)."""
    s = str(text or "")
    out: Set[str] = set()
    try:
        from core.soap_s_agent import _domains_in_text, _norm_domain_set

        for d in _norm_domain_set(_domains_in_text(s) or set()):
            nd = _norm_domain(d)
            if nd in HIGH_SIGNAL_DOMAINS:
                out.add(nd)
    except Exception:
        pass
    # Fallback / vestibolare (non in soap_s_agent checks)
    checks = (
        ("cervicale", r"(?i)cervical|\bcoll[oi]\b|(?:mal\s+di\s+)?capo\b"),
        ("lombare", r"(?i)lomb|dorso[\s\-]?lomb|mal\s+di\s+schiena|\bschiena\b"),
        ("ginocchio", r"(?i)ginocch"),
        ("spalla", r"(?i)spall"),
        ("mano", r"(?i)\b(?:mano|mani)\b"),
        ("piede", r"(?i)\b(?:piede|piedi|alluce|plantare|capsulit)"),
        ("masticazione", r"(?i)mastic|mandibol|mascell|\batm\b|brux"),
        ("anca", r"(?i)\banca\b"),
        (
            "vestibolare",
            r"(?i)vestibolar|vertigin|capogir|girament|barcoll|sballo|"
            r"ubriac|instabilit|equilibrio|acufen|mal\s+di\s+mare",
        ),
    )
    for name, rx in checks:
        if re.search(rx, s):
            out.add(name)
    return out


def cues_in_s_text(text: str) -> Set[str]:
    s = str(text or "")
    return {k for k, rx in _RX_CUE_IN_S.items() if rx.search(s)}


def missing_high_signal_domains(grezzo: str, s_text: str) -> Set[str]:
    needed = inventory_high_signal_domains(grezzo)
    present = domains_in_s_text(s_text)
    return {d for d in needed if d not in present}


def missing_evolutivo_cues(grezzo: str, s_text: str) -> Set[str]:
    needed = inventory_evolutivo_cues(grezzo)
    present = cues_in_s_text(s_text)
    return {c for c in needed if c not in present}


def _builder_for_domain(dom: str):
    if dom == "vestibolare":
        return _frase_vestibolare_da_grezzo
    try:
        from core.soap_extract_quality import (
            _frase_anca_da_grezzo,
            _frase_brux_o_masticazione_da_grezzo,
            _frase_cervicale_da_grezzo,
            _frase_ginocchio_da_grezzo,
            _frase_lombare_da_grezzo,
            _frase_mano_da_grezzo,
            _frase_piede_da_grezzo,
            _frase_spalla_da_grezzo,
        )
    except Exception:
        return None
    mapping = {
        "cervicale": _frase_cervicale_da_grezzo,
        "lombare": _frase_lombare_da_grezzo,
        "ginocchio": _frase_ginocchio_da_grezzo,
        "spalla": _frase_spalla_da_grezzo,
        "mano": _frase_mano_da_grezzo,
        "piede": _frase_piede_da_grezzo,
        "anca": _frase_anca_da_grezzo,
        "masticazione": _frase_brux_o_masticazione_da_grezzo,
    }
    return mapping.get(dom)


def repair_missing_clinical_facts(
    s_text: str,
    grezzo: str,
    *,
    missing_domains: Optional[Set[str]] = None,
    missing_cues: Optional[Set[str]] = None,
) -> Tuple[str, List[str], List[str]]:
    """
    One pass: append evidence-gated narrative sentences for missing facts.
    Returns (new_text, repaired_domains, repaired_cues).
    """
    s = str(s_text or "").strip()
    tr = str(grezzo or "").strip()
    if not s or not tr:
        return s, [], []
    miss_d = set(missing_domains or missing_high_signal_domains(tr, s))
    miss_c = set(missing_cues or missing_evolutivo_cues(tr, s))
    extras: List[str] = []
    repaired_d: List[str] = []
    repaired_c: List[str] = []
    low = s.lower()
    for dom in HIGH_SIGNAL_DOMAINS:
        if dom not in miss_d:
            continue
        builder = _builder_for_domain(dom)
        if not builder:
            continue
        try:
            fr = str(builder(tr) or "").strip()
        except Exception:
            fr = ""
        if not fr or len(fr) < 12:
            continue
        # Avoid inventing duplicate near-identical clauses
        if fr.lower()[:40] in low:
            continue
        extras.append(fr if fr.endswith((".", "!", "?")) else fr + ".")
        repaired_d.append(dom)
        low = (low + " " + fr.lower()).strip()
    for cue in EVOLUTIVO_CUES:
        if cue not in miss_c:
            continue
        # Only append if grezzo still attests (no invent)
        if cue not in inventory_evolutivo_cues(tr):
            continue
        patch = _CUE_PATCH.get(cue) or ""
        if not patch or patch.lower()[:36] in low:
            continue
        extras.append(patch if patch.endswith(".") else patch + ".")
        repaired_c.append(cue)
        low = (low + " " + patch.lower()).strip()
    if not extras:
        return s, [], []
    body = s.rstrip()
    if not body.endswith((".", "!", "?", "…")):
        body += "."
    # Narrative join — not telegraphic atom dump
    out = (body + " " + " ".join(extras)).strip()
    return out, repaired_d, repaired_c


def rewrite_formula_opener(text: str) -> Tuple[str, bool]:
    """
    Ban «motivo principale di consulto» / similar → natural clinical opener.
    Does not invent clinical facts; only rewrites the formula frame.
    """
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return s, False
    # Fast reject: no formula substring
    if not re.search(
        r"(?i)motivo\s+(?:principale\s+di\s+consulto|di\s+consulto\s+principale|"
        r"di\s+consulto|attuale\s+del\s+consulto|principale)\b",
        s,
    ):
        return s, False

    m = _RX_FORMULA_MOTIVO.match(s)
    if not m:
        return s, False

    sub = re.sub(r"\s+", " ", (m.group("sub") or "").strip())
    body = s[m.end() :].strip()
    if not body:
        return s, False

    # Lowercase body after opener verb when it starts mid-clause
    if body[0].isupper() and re.match(
        r"(?i)^(?:un|una|il|la|lo|i|le|due|alcun|problemi|problematiche|"
        r"dolor|fastid|parestes)\w*\b",
        body,
    ):
        body = body[0].lower() + body[1:]

    if sub:
        # «Il/La paziente» → «Il/La paziente riferisce …»
        out = f"{sub} riferisce {body}".strip()
    else:
        out = f"Riferisce {body}".strip()
    out = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out, out != s


def clean_asr_glue_and_midcaps(text: str) -> Tuple[str, bool]:
    """
    Mid-caps after comma, (altro centro)/paren noise, glued clinical stems.
    Preserves narrative prose — no telegraphic collapse.
    """
    s0 = str(text or "")
    if not s0.strip():
        return s0, False
    s = s0
    # Privacy / clinic paren noise
    try:
        from core.sintomi_riferiti_narrativa import depura_artefatti_privacy_altro_centro

        s2 = depura_artefatti_privacy_altro_centro(s)
        if s2:
            s = s2
    except Exception:
        pass
    s = _RX_ALTRO_CENTRO_PAREN.sub(" ", s)
    # Mid-caps after comma
    try:
        from core.soap_extract_quality import _minuscola_dopo_virgola

        s = _minuscola_dopo_virgola(s)
    except Exception:
        pass
    # Unglue clinical stems (marebloccato → mare bloccato)
    s = _RX_GLUED_CLINICAL.sub(r"\g<a> \g<b>", s)
    # Light ASR glue token strip (keeps prose)
    try:
        from core.soap_extract_quality import _strip_asr_glue_tokens

        s = _strip_asr_glue_tokens(s)
    except Exception:
        pass
    s = _RX_SPACE_AFTER_PUNCT.sub(r"\1 ", s)
    s = _RX_MULTI_SPACE.sub(" ", s)
    s = re.sub(r"\s+([,.!?;:])", r"\1", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    # Restore sentence capitals after .!?
    parts = re.split(r"(?<=[.!?])\s+", s)
    fixed: List[str] = []
    for i, p in enumerate(parts):
        p = p.strip()
        if not p:
            continue
        if i == 0 or (fixed and fixed[-1][-1:] in ".!?"):
            if p[0].islower():
                p = p[0].upper() + p[1:]
        fixed.append(p)
    s = " ".join(fixed).strip()
    return s, s != s0.strip()


def apply_s_clinical_coverage(
    soap: Any,
    transcript: str = "",
) -> CoverageReport:
    """
    Run coverage inventory → repair → formula/glue → fail-loud if still incomplete.
    Mutates soap in place. Safe no-op when disabled / missing S.
    """
    rep = CoverageReport()
    if not s_clinical_coverage_enabled():
        return rep
    if not isinstance(soap, dict):
        return rep
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return rep
    tr = str(
        transcript or soap.get("_trascrizione_riferimento") or ""
    ).strip()
    ds0 = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds0 or len(tr) < 60:
        return rep

    rep.grezzo_domains = inventory_high_signal_domains(tr)
    rep.grezzo_cues = inventory_evolutivo_cues(tr)
    rep.s_domains = domains_in_s_text(ds0)
    rep.missing_domains = {
        d for d in rep.grezzo_domains if d not in rep.s_domains
    }
    rep.missing_cues = {
        c for c in rep.grezzo_cues if c not in cues_in_s_text(ds0)
    }

    ds = ds0
    # 1) Formula ban / rewrite opener
    ds, formula_hit = rewrite_formula_opener(ds)
    rep.formula_rewritten = formula_hit

    # 2) One repair pass for missing clinical facts
    if rep.missing_domains or rep.missing_cues:
        ds2, rd, rc = repair_missing_clinical_facts(
            ds,
            tr,
            missing_domains=set(rep.missing_domains),
            missing_cues=set(rep.missing_cues),
        )
        if rd or rc or ds2 != ds:
            ds = ds2
            rep.repaired_domains = rd
            rep.repaired_cues = rc

    # 3) Glue / mid-caps / paren cleanup (after repair so new sentences get cleaned)
    ds, glue_hit = clean_asr_glue_and_midcaps(ds)
    rep.glue_cleaned = glue_hit or formula_hit

    if ds != ds0:
        sub["descrizione_sintomi"] = ds
        soap["_soap_s_clinical_coverage_applied"] = True

    # Re-check coverage after repair
    rep.s_domains = domains_in_s_text(ds)
    still_missing = {
        d for d in rep.grezzo_domains if d not in rep.s_domains
    }
    rep.missing_domains = still_missing
    rep.missing_cues = {
        c for c in rep.grezzo_cues if c not in cues_in_s_text(ds)
    }
    # Hard-fail only on anatomical high-signal gaps (not cues alone)
    if still_missing:
        rep.complete = False
        rep.fail_loud = True
        soap["_soap_s_clinical_coverage_incomplete"] = True
        soap["_soap_s_clinical_coverage_missing"] = sorted(still_missing)
        soap["_soap_browser_s_not_persistable"] = True
        logger.error(
            "S clinical coverage HARD FAIL: missing domains %s "
            "(grezzo=%s covered=%s)",
            sorted(still_missing),
            sorted(rep.grezzo_domains),
            sorted(rep.s_domains),
        )
    else:
        rep.complete = True
        soap["_soap_s_clinical_coverage_complete"] = True
        if rep.repaired_domains or rep.repaired_cues:
            soap["_soap_s_clinical_coverage_repaired"] = {
                "domains": list(rep.repaired_domains),
                "cues": list(rep.repaired_cues),
            }

    soap["_soap_s_clinical_coverage_report"] = rep.as_dict()
    return rep
