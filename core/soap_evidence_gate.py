# -*- coding: utf-8 -*-
"""
Evidence gate anti-allucinazione SOAP — layer sistemico (evolutiva + enricher).

Principio: ogni fatto in S/O deve ancorarsi al grezzo (voce paziente) oppure
essere esplicitamente baseline/APR. Diagnosi nominate mai inventate.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# --- Tag provenienza fatto ---
TAG_CURRENT_VISIT = "current_visit"
TAG_BASELINE_CARRYFORWARD = "baseline_carryforward"
TAG_INFERRED_DIAGNOSIS = "inferred_diagnosis"

_RX_TERAPISTA_ZONE = re.compile(
    r"(?i)(?:"
    r"\[\s*terapista\s*\]|\[\s*operatore\s*\]|"
    r"^\s*(?:ti\s+spiego|allora\s+ti|facciamo\s+(?:un|una)|"
    r"ti\s+mando|mettiamo|misuro|palpo|valutiamo|"
    r"all['\u2019]?\s*esame|reperti\s+obiettivi|palpazion)"
    r")"
)

# Diagnosi/sintomi nominali: ammessi in S solo se letterali in voce paziente
_NAMED_DIAGNOSIS_CHECKS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bsciatic\w*"), r"(?i)\bsciatic"),
    (re.compile(r"(?i)\bsindrom\w*\s+del\s+piriform"), r"(?i)\bpiriform"),
    (re.compile(r"(?i)\bpiriform\w*"), r"(?i)\bpiriform"),
    (re.compile(r"(?i)\bscossa\s+elettric\w*"), r"(?i)scossa\s+elettric"),
    (re.compile(r"(?i)\bradicolopat\w*"), r"(?i)\bradicolopat"),
    (re.compile(r"(?i)\bhern\w*\s+disc\w*"), r"(?i)\bhern\w*\s+disc"),
    (re.compile(r"(?i)\bcervicalg\w*"), r"(?i)\bcervicalg|\bcervical\w*\b.*\bdolor"),
    (re.compile(r"(?i)\blombalg\w*"), r"(?i)\blombalg|\blombare\b.*\bdolor"),
)

_RX_CLINICAL_TOKEN = re.compile(
    r"(?i)\b(?:"
    r"dolor\w*|fastidio|lombare|lombalg\w*|cervical\w*|ginocchi\w*|spalla|"
    r"gomito|polso|mano|piede|plantare|fascit\w*|alluce|caviglia|anca|"
    r"coscia|gamba|sciatic\w*|piriform\w*|clavicol\w*|coccig\w*|"
    r"scossa|formicol\w*|parestes\w*|masticaz\w*|brux|mascella|"
    r"intestin\w*|diaframm\w*|yoga|tiragg\w*|rigid\w*|limitat\w*"
    r")\b"
)

_RX_GENERIC_DOMAIN = re.compile(
    r"(?i)\b(?:"
    r"lombare|lombalg|cervical\w*|ginocchi\w*|spalla|piede|plantare|"
    r"coscia|gamba|clavicol\w*|coccig\w*|intestin\w*|diaframm\w*|yoga"
    r")\b"
)

_DOMAIN_LABELS: Tuple[Tuple[str, str], ...] = (
    ("lombare", "Lombare"),
    ("lombalg", "Lombare"),
    ("cervical", "Cervicale"),
    ("ginocchi", "Ginocchio"),
    ("spalla", "Spalla"),
    ("piede", "Piede"),
    ("plantare", "Plantare"),
    ("coscia", "Coscia"),
    ("gamba", "Gamba"),
    ("clavicol", "Clavicola"),
    ("coccig", "Coccige"),
    ("intestin", "Intestino"),
    ("diaframm", "Diaframma"),
    ("yoga", "Yoga"),
)


def extract_patient_voice_text(grezzo: str) -> str:
    """Testo attribuibile al paziente (tag [Paziente] o euristiche dialogo)."""
    try:
        from core.soap_coverage_gate import testo_voce_paziente_approssimata

        return testo_voce_paziente_approssimata(grezzo)
    except Exception:
        raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(grezzo or ""))
        return re.sub(r"\s+", " ", raw).strip()


def evidence_in_patient_voice(grezzo: str, pattern: str, *, flags: int = re.I) -> bool:
    """True se ``pattern`` compare nella voce paziente (non zone terapista)."""
    pv = extract_patient_voice_text(grezzo)
    if not pv:
        return False
    return bool(re.search(pattern, pv, flags=flags))


def evidence_literal_in_grezzo(grezzo: str, pattern: str, *, flags: int = re.I) -> bool:
    """True se letterale in tutto il grezzo (per baseline/APR espliciti)."""
    return bool(re.search(pattern, str(grezzo or ""), flags=flags))


def is_therapist_only_zone(text: str) -> bool:
    return bool(_RX_TERAPISTA_ZONE.search(str(text or "")))


def line_contains_invented_diagnosis(line: str, grezzo: str) -> bool:
    """Diagnosi nominata in ``line`` non attestata in voce paziente."""
    s = str(line or "").strip()
    if not s:
        return False
    for line_rx, grezzo_pat in _NAMED_DIAGNOSIS_CHECKS:
        if line_rx.search(s) and not evidence_in_patient_voice(grezzo, grezzo_pat):
            return True
    return False


def _anchor_tokens(text: str) -> Set[str]:
    return {m.group(0).lower() for m in _RX_CLINICAL_TOKEN.finditer(str(text or ""))}


def line_has_grezzo_anchor(
    line: str,
    grezzo: str,
    *,
    patient_voice_only: bool = True,
    min_tokens: int = 1,
) -> bool:
    """
    Almeno ``min_tokens`` token clinici della riga compaiono nel corpus di ancoraggio.
    """
    s = str(line or "").strip()
    if not s or len(s) < 12:
        return True
    tokens = _anchor_tokens(s)
    if not tokens:
        return True
    corpus = (
        extract_patient_voice_text(grezzo)
        if patient_voice_only
        else str(grezzo or "")
    )
    if not corpus:
        return False
    corpus_l = corpus.lower()
    hits = sum(1 for t in tokens if t in corpus_l)
    if hits >= min_tokens:
        return True
    # Finestra: token vicino ad anatomia nel grezzo
    for t in tokens:
        if len(t) >= 5 and re.search(re.escape(t), corpus_l):
            return True
    return False


def generic_domain_placeholder(domain_key: str) -> str:
    """Segnaposto non clinico per dominio mancante (no invenzione)."""
    label = domain_key
    for pat, name in _DOMAIN_LABELS:
        if pat in domain_key.lower():
            label = name
            break
    return f"{label} — da integrare"


def scrub_invented_diagnoses_from_text(
    text: str,
    grezzo: str,
) -> Tuple[str, List[str]]:
    """Rimuove frasi con diagnosi nominate non attestate."""
    s = str(text or "").strip()
    if not s:
        return s, []
    removed: List[str] = []
    parts = re.split(r"(?<=[.!?])\s+", s)
    kept: List[str] = []
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if line_contains_invented_diagnosis(p, grezzo):
            removed.append(p[:200])
            continue
        kept.append(p)
    return " ".join(kept).strip(), removed


def scrub_unanchored_lines(
    text: str,
    grezzo: str,
    *,
    strictness: str = "evolutiva",
    patient_voice_only: bool = True,
) -> Tuple[str, List[str]]:
    """
    Rimuove righe/frasi senza ancoraggio grezzo.
    ``strictness='evolutiva'`` → gate rigido su voce paziente seduta corrente.
    """
    s = str(text or "").strip()
    if not s or not str(grezzo or "").strip():
        return s, []
    strict = (strictness or "").lower() in ("evolutiva", "strict", "evolutive")
    removed: List[str] = []

    # Bullet per dominio
    if re.search(r"(?m)^\s*-\s+\w", s):
        lines_out: List[str] = []
        for ln in s.splitlines():
            raw = ln.strip()
            if not raw:
                continue
            body = re.sub(r"^-\s*", "", raw).strip()
            if not body:
                continue
            if strict and not line_has_grezzo_anchor(
                body, grezzo, patient_voice_only=patient_voice_only
            ):
                removed.append(body[:200])
                continue
            if line_contains_invented_diagnosis(body, grezzo):
                removed.append(body[:200])
                continue
            lines_out.append(ln)
        return "\n".join(lines_out).strip(), removed

    parts = re.split(r"(?<=[.!?])\s+", s)
    kept: List[str] = []
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if strict and not line_has_grezzo_anchor(
            p, grezzo, patient_voice_only=patient_voice_only
        ):
            removed.append(p[:200])
            continue
        if line_contains_invented_diagnosis(p, grezzo):
            removed.append(p[:200])
            continue
        kept.append(p)
    return " ".join(kept).strip(), removed


def _baseline_blob(step1_parsed: Optional[Dict[str, Any]]) -> str:
    parts: List[str] = []
    if isinstance(step1_parsed, dict):
        for raw in step1_parsed.get("_motivo_baseline_percorso") or []:
            if str(raw).strip():
                parts.append(str(raw))
        estr = step1_parsed.get("estratto_strutturato") or {}
        if isinstance(estr, dict):
            for key in ("anamnesi_patologica_remota",):
                for raw in estr.get(key) or []:
                    if str(raw).strip():
                        parts.append(str(raw))
    return " ".join(parts).lower()


def strip_baseline_bleed_from_acute_s(
    descrizione: str,
    grezzo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    baseline_storia: str = "",
) -> Tuple[str, List[str]]:
    """
    Evolutiva: non promuovere temi baseline in ``descrizione_sintomi`` se assenti
    nel grezzo della seduta corrente (voce paziente).
    """
    s = str(descrizione or "").strip()
    if not s:
        return s, []
    baseline = _baseline_blob(step1_parsed)
    if baseline_storia:
        baseline = f"{baseline} {baseline_storia}".lower()
    if not baseline.strip():
        return s, []

    pv = extract_patient_voice_text(grezzo).lower()
    removed: List[str] = []
    parts = re.split(r"(?<=[.!?])\s+", s)
    kept: List[str] = []
    for part in parts:
        p = part.strip()
        if not p:
            continue
        tokens = _anchor_tokens(p)
        # Tema presente in baseline ma non nella seduta corrente → bleed
        in_baseline = any(t in baseline for t in tokens if len(t) >= 5)
        in_current = any(t in pv for t in tokens if len(t) >= 5) if pv else False
        if in_baseline and not in_current and tokens:
            # Eccezione: delta evolutivo esplicito
            if re.search(
                r"(?i)\b(?:peggior|miglior|nuov|emers|oggi|questa\s+seduta|"
                r"dopo\s+(?:la\s+)?manipolaz|post[\-\s]?trattament)\b",
                p,
            ):
                kept.append(p)
                continue
            removed.append(p[:200])
            continue
        kept.append(p)
    return " ".join(kept).strip(), removed


def scrub_objective_unanchored(soap: Dict[str, Any], grezzo: str) -> int:
    """Rimuove righe O senza ancoraggio (dump ASR / inferenze)."""
    if not isinstance(soap, dict):
        return 0
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return 0
    removed = 0
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali", "note"):
        v = obj.get(key)
        if isinstance(v, str) and v.strip():
            cleaned, rm = scrub_unanchored_lines(
                v, grezzo, strictness="evolutiva", patient_voice_only=False
            )
            if rm:
                obj[key] = cleaned
                removed += len(rm)
        elif isinstance(v, list):
            kept: List[Any] = []
            for item in v:
                s = str(item or "").strip()
                if not s:
                    continue
                if is_therapist_only_zone(s):
                    kept.append(item)
                    continue
                if line_has_grezzo_anchor(s, grezzo, patient_voice_only=False):
                    kept.append(item)
                else:
                    removed += 1
            if removed:
                obj[key] = kept
    soap["objective"] = obj
    return removed


def apply_evolutiva_s_contract(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    ``descrizione_sintomi`` = seduta N (grezzo corrente); baseline resta in storia_clinica.
    """
    if not isinstance(soap, dict):
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return sub or soap
    raw = sub.get("descrizione_sintomi")
    if raw is None:
        return soap
    if isinstance(raw, list):
        text = " ".join(str(x).strip() for x in raw if str(x).strip())
    else:
        text = str(raw)

    storia = str(sub.get("storia_clinica") or "")
    text, bleed_rm = strip_baseline_bleed_from_acute_s(
        text, grezzo, step1_parsed=step1_parsed, baseline_storia=storia
    )
    try:
        from core.motivo_consulto_estrazione import scrub_descrizione_sintomi_da_grezzo

        text = scrub_descrizione_sintomi_da_grezzo(text, grezzo)
    except Exception:
        pass
    before_inv = text
    text, inv_rm = scrub_invented_diagnoses_from_text(text, grezzo)
    if before_inv != text and not inv_rm:
        inv_rm = [x for x in before_inv.split(". ") if x not in text.split(". ")]
    text, unanch_rm = scrub_unanchored_lines(
        text, grezzo, strictness="evolutiva", patient_voice_only=True
    )

    meta = soap.setdefault("_hallucination_scrub", {})
    if isinstance(meta, dict):
        if bleed_rm:
            meta["baseline_bleed_removed"] = bleed_rm
        if inv_rm:
            meta["invented_diagnosis_removed"] = inv_rm
        if unanch_rm:
            meta["unanchored_s_removed"] = unanch_rm

    if text.strip():
        sub["descrizione_sintomi"] = text.strip()
    elif bleed_rm or inv_rm or unanch_rm:
        sub["descrizione_sintomi"] = "Sintomi odierni — da integrare dal colloquio."
        meta["s_stub_after_scrub"] = True
    soap["subjective"] = sub
    return soap


def soap_evolutiva_fidelity_gate(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    strictness: str = "evolutiva",
) -> Dict[str, Any]:
    """
    Gate di accettazione evolutiva: scrub S/O, metadata ``_hallucination_scrub``.
    """
    if not isinstance(soap, dict) or not str(grezzo or "").strip():
        return soap

    soap = apply_evolutiva_s_contract(soap, grezzo, step1_parsed=step1_parsed)

    o_rm = scrub_objective_unanchored(soap, grezzo)
    meta = soap.setdefault("_hallucination_scrub", {})
    if isinstance(meta, dict):
        meta["strictness"] = strictness
        if o_rm:
            meta["objective_lines_removed"] = o_rm
        try:
            from core.s_clinical_inventory import inventario_domini_sintomatici

            domains_grezzo = inventario_domini_sintomatici(grezzo)
            s_text = str(
                (soap.get("subjective") or {}).get("descrizione_sintomi") or ""
            ).lower()
            missing = [d for d in domains_grezzo if d and d.lower() not in s_text]
            if missing:
                meta["domains_missing_after_gate"] = sorted(missing)
                meta["needs_review"] = True
        except Exception:
            pass

    soap["_evidence_gate_applied"] = True
    return soap


def scrub_false_hpi_from_text(text: str, grezzo: str) -> Tuple[str, List[str]]:
    """
    Rimuove HPI inventati da regex/template (es. «due anni fa» PSA, «massima mobilità»).
    """
    s = str(text or "").strip()
    if not s or not str(grezzo or "").strip():
        return s, []
    removed: List[str] = []
    try:
        from core.soap_pipeline_ec.polish_narrativa_s import (
            _frase_cronologia_incidente,
            _intensita_dolore_massima_attestata,
        )
    except Exception:
        return s, removed

    if _frase_cronologia_incidente(grezzo) is None:
        pat_inc = re.compile(
            r"(?i)\b(?:dopo\s+)?un\s+incidente\s+automobilistico\s+"
            r"(?:di\s+circa\s+)?due\s+anni\s+fa\b"
        )
        if pat_inc.search(s):
            removed.append("incidente_automobilistico_due_anni_falso")
            s = pat_inc.sub("", s)
            s = re.sub(r"\s{2,}", " ", s).strip(" .,;")

    if not _intensita_dolore_massima_attestata(s, grezzo):
        pat_int = re.compile(
            r"(?i)(?:,\s*)?con\s+intensit[aà]\s+riferita\s+massima\b"
        )
        pat_int2 = re.compile(r"(?i)\bintensit[aà]\s+riferita\s+massima\b")
        if pat_int.search(s) or pat_int2.search(s):
            removed.append("intensita_massima_da_mobilita_asr")
            s = pat_int.sub("", s)
            s = pat_int2.sub("", s)
            s = re.sub(r"\s{2,}", " ", s).strip(" .,;")
            s = re.sub(r"\.\s*\.", ".", s)

    return s.strip(), removed


def scrub_llm_normalized_symptoms(
    llm_normalized: Dict[str, Any],
    grezzo: str,
) -> Dict[str, Any]:
    """Depura domini/voci LLM non ancorati al grezzo prima del merge EC."""
    if not isinstance(llm_normalized, dict):
        return llm_normalized or {}
    out = dict(llm_normalized)
    kept: List[Any] = []
    removed: List[str] = []
    for sym in out.get("sintomi_attuali") or []:
        if not isinstance(sym, dict):
            continue
        voce = " ".join(
            str(sym.get(k) or "")
            for k in ("voce_paziente", "terminologia_clinica", "dominio")
        ).strip()
        if not voce:
            continue
        if line_contains_invented_diagnosis(voce, grezzo):
            removed.append(voce[:80])
            continue
        if len(voce) >= 20 and not line_has_grezzo_anchor(
            voce, grezzo, patient_voice_only=True
        ):
            removed.append(voce[:80])
            continue
        if re.search(r"(?i)intensit[aà]\s+riferita\s+massima", voce):
            try:
                from core.soap_pipeline_ec.polish_narrativa_s import (
                    _intensita_dolore_massima_attestata,
                )

                if not _intensita_dolore_massima_attestata("", grezzo):
                    removed.append(voce[:80])
                    continue
            except Exception:
                pass
        kept.append(sym)
    out["sintomi_attuali"] = kept
    if removed:
        out["_llm_scrub_removed"] = removed
    timeline_kept: List[Any] = []
    for item in out.get("timeline_anamnesi") or []:
        if not isinstance(item, dict):
            continue
        blob = " ".join(
            str(item.get(k) or "")
            for k in ("evento", "terminologia_clinica", "voce_paziente")
        ).strip()
        if re.search(r"(?i)^patologia\s+ginocchio\b", blob):
            if not _ginocchio_patologia_attestata(grezzo):
                removed.append(blob[:80])
                continue
        if re.match(r"(?i)^trauma\s+cranico\.?$", blob):
            removed.append(blob[:80])
            continue
        timeline_kept.append(item)
    out["timeline_anamnesi"] = timeline_kept
    return out


def _ginocchio_patologia_attestata(grezzo: str) -> bool:
    """False se il grezzo nega problemi ginocchio o cita solo test ROM."""
    g = str(grezzo or "")
    if re.search(
        r"(?i)ginocchi\w*.{0,100}(?:non\s+danno\s+problem|neanche|non\s+da\s+problem)",
        g,
    ):
        return False
    if re.search(
        r"(?i)(?:non\s+danno\s+problem|non\s+da\s+problem).{0,100}ginocch",
        g,
    ):
        return False
    if re.search(
        r"(?i)(?:dol|fastid|infiamm|problem|male|dolor).{0,160}ginocch",
        g,
    ):
        return True
    if re.search(
        r"(?i)ginocch.{0,80}(?:dol|fastid|infiamm|problem|male|dolor)",
        g,
    ):
        return True
    return False


def soap_prima_visita_fidelity_gate(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Gate anti-allucinazione prima visita (post compose stabile).
    Scrub S da template/LLM non ancorati; non sostituisce l'inventario grezzo.
    """
    if not isinstance(soap, dict) or not str(grezzo or "").strip():
        return soap

    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    raw = sub.get("descrizione_sintomi")
    if raw is None:
        return soap
    text = (
        " ".join(str(x).strip() for x in raw if str(x).strip())
        if isinstance(raw, list)
        else str(raw)
    )

    text, false_rm = scrub_false_hpi_from_text(text, grezzo)
    text, inv_rm = scrub_invented_diagnoses_from_text(text, grezzo)
    text, unanch_rm = scrub_unanchored_lines(
        text, grezzo, strictness="evolutiva", patient_voice_only=True
    )
    text = re.sub(
        r"(?i)^riferisce\s+viene\s+per\s+",
        "Viene per ",
        text,
    ).strip()
    text = re.sub(
        r"(?i)(?<=[.!?])\s+riferisce\s+viene\s+per\s+",
        " Viene per ",
        text,
    ).strip()

    meta = soap.setdefault("_hallucination_scrub", {})
    if isinstance(meta, dict):
        if false_rm:
            meta["false_hpi_removed"] = false_rm
        if inv_rm:
            meta["invented_diagnosis_removed"] = inv_rm
        if unanch_rm:
            meta["unanchored_s_removed"] = unanch_rm

    if text.strip():
        sub["descrizione_sintomi"] = text.strip()
    soap["subjective"] = sub

    try:
        from core.soap_extract_quality import scrub_storia_clinica_apr_su_soap

        scrub_storia_clinica_apr_su_soap(
            soap, transcript=grezzo, step1_parsed=step1_parsed
        )
    except Exception:
        pass

    soap["_evidence_gate_applied"] = True
    return soap


def safe_coverage_line_for_marker(
    marker_key: str,
    grezzo: str,
    *,
    extracted_lines: Optional[Sequence[str]] = None,
) -> Optional[str]:
    """
    Policy coverage gate: mai diagnosi nominata inventata; placeholder generico se gap.
    """
    lines = list(extracted_lines or [])
    for line in lines:
        s = str(line or "").strip()
        if not s or line_contains_invented_diagnosis(s, grezzo):
            continue
        if line_has_grezzo_anchor(s, grezzo, patient_voice_only=True):
            return s

    pv = extract_patient_voice_text(grezzo).lower()
    key = (marker_key or "").lower()

    # Solo descrizioni generiche evidence-gated (no nosologia se non letterale)
    templates: Dict[str, Tuple[str, str]] = {
        "gamba": (
            r"(?i)\b(?:gamba|coscia)\b",
            "Fastidio/dolore riferito a gamba/coscia",
        ),
        "piede": (
            r"(?i)\b(?:piede|dito|alluce|plantare)\b",
            "Fastidio/dolore riferito al piede",
        ),
        "clavicola": (r"(?i)clavicol", "Fastidio/tensione riferita in sede clavicola"),
        "coccige": (r"(?i)coccig", "Fastidio/dolore riferito al coccige"),
        "iliaca": (r"(?i)iliac", "Fastidio/sensazione riferita in sede iliaca"),
        "spalla": (r"(?i)\bspalla\b", "Fastidio/tensione riferita alla spalla"),
        "intestino": (r"(?i)intestin|disbios", "Fastidio intestinale riferito"),
        "diaframma": (r"(?i)diaframm", "Sensazione di blocco diaframmatico riferita"),
        "yoga": (r"(?i)\byoga\b", "Sintomi riferiti in relazione alla pratica yoga"),
        "scossa": (
            r"(?i)scossa\s+elettric|ipersensibilit",
            "Sensazione di scossa/ipersensibilità riferita in deambulazione",
        ),
    }
    spec = templates.get(key)
    if spec and re.search(spec[0], pv):
        line = spec[1]
        if evidence_in_patient_voice(grezzo, spec[0]):
            return line
    return generic_domain_placeholder(key) if key else None
