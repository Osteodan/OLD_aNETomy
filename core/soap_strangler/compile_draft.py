# -*- coding: utf-8 -*-
"""Compiler consult: facts → bozza SOAP + verifica[] (niente certezze inventate).

Regole routing:
  S ← source=paziente (dest S) + sintomi/QoL da note (source=clinico, dest S) come additivi
  O ← clinico observations/tests + documento (con ref); no linguaggio trattamento; no sintomi S
  A ← interpretazioni clinico come ipotesi (non certezza)
  P ← split eseguito_oggi vs programmato
  Ambiguità → verifica[], mai silent fill
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from core.soap_strangler.ambiguity import build_verifica_items
from core.soap_strangler.anatomy import label_it
from core.soap_strangler.compile_o import compile_objective
from core.soap_strangler.compile_s import compile_subjective
from core.soap_strangler.schema import (
    ClinicalFact,
    FactDest,
    FactKind,
    FactSet,
    FactSource,
    Laterality,
    SectionAffinity,
    SoapDocument,
    fact_text_norm,
)


def compile_soap_draft(
    factset: FactSet,
    *,
    grezzo: str = "",
) -> Dict[str, Any]:
    """Compila bozza S/O/A/P + verifica da FactSet annotato consult."""
    facts = [f for f in factset.facts if f.dest != FactDest.IGNORE and f.must_appear]

    s_facts = [
        f
        for f in facts
        if f.dest == FactDest.S and f.source == FactSource.PAZIENTE and not _blocked_for_s(f)
    ]
    # Sintomi/QoL da note (secondo canale): non riscrivono la S paziente; vanno in
    # note_sintomi_additivi per enrich produzione additivo.
    note_s_facts = [
        f
        for f in facts
        if f.dest == FactDest.S
        and f.source == FactSource.CLINICO
        and f.kind in (FactKind.SYMPTOM, FactKind.HPI_SLOT, FactKind.ACTIVITY)
        and not _blocked_for_s(f)
    ]
    # Safety: needs_review su S resta in prosa solo se source paziente e kind sintomo/APR
    # ma le ambiguità restano anche in verifica
    o_facts = [
        f
        for f in facts
        if f.dest == FactDest.O
        and f.source in (FactSource.CLINICO, FactSource.DOCUMENTO)
        and f.kind
        in (
            FactKind.FINDING,
            FactKind.TEST,
            FactKind.PALPATION,
            FactKind.LIMITATION,
            FactKind.IMAGING,
        )
        and not f.needs_review  # ambiguità → solo verifica[], non O "certo"
        and not _looks_like_treatment(fact_text_norm(f))
        and not _looks_like_symptom_only(f)
    ]
    a_facts = [
        f
        for f in facts
        if f.dest == FactDest.A
        and f.kind == FactKind.INTERPRETATION
        and f.source == FactSource.CLINICO
    ]
    p_done = [
        f
        for f in facts
        if f.dest == FactDest.P and f.kind == FactKind.TREATMENT_DONE
    ]
    p_plan = [
        f
        for f in facts
        if f.dest == FactDest.P
        and f.kind
        in (FactKind.TREATMENT_PLAN, FactKind.DRUG, FactKind.MEDICATION)
    ]

    # Riusa compiler S/O legacy su subset filtrati (prosa ricca S, O tipizzato)
    s_set = FactSet(
        grezzo_ref=factset.grezzo_ref,
        grezzo_sha1=factset.grezzo_sha1,
        facts=_as_legacy_s(s_facts),
        extractor_mode=factset.extractor_mode,
        meta=dict(factset.meta),
    )
    o_set = FactSet(
        grezzo_ref=factset.grezzo_ref,
        grezzo_sha1=factset.grezzo_sha1,
        facts=_as_legacy_o(o_facts),
        extractor_mode=factset.extractor_mode,
    )

    subjective = compile_subjective(s_set)
    note_additive: List[str] = []
    seen_note_s: set = set()
    for nf in note_s_facts:
        lab = re.sub(r"\s+", " ", fact_text_norm(nf) or str(nf.label or "")).strip()
        if not lab:
            continue
        key = lab.lower()
        if key in seen_note_s:
            continue
        seen_note_s.add(key)
        note_additive.append(lab)
    if note_additive:
        subjective["note_sintomi_additivi"] = note_additive
        # Preview bozza: S vuota → prosa canone (non dump bullet)
        if not str(subjective.get("descrizione_sintomi") or "").strip():
            try:
                from core.soap_strangler.compile_s import format_additive_s_prose

                subjective["descrizione_sintomi"] = format_additive_s_prose(
                    note_additive
                )
            except Exception:
                subjective["descrizione_sintomi"] = " ".join(
                    x if x.endswith((".", "!", "?")) else f"{x}." for x in note_additive
                )
    # Rete di sicurezza layout S (corpus-general): no doppia lateralità / stub inventario
    try:
        from core.soap_strangler.layout_text import (
            collapse_double_laterality,
            is_inventory_stub,
            strip_inventory_stub,
        )

        desc = str(subjective.get("descrizione_sintomi") or "")
        desc = strip_inventory_stub(collapse_double_laterality(desc))
        if is_inventory_stub(desc):
            desc = strip_inventory_stub(desc)
        subjective["descrizione_sintomi"] = desc
        storia = str(subjective.get("storia_clinica") or "")
        if storia:
            lines = []
            for ln in storia.splitlines():
                cleaned = collapse_double_laterality(ln.strip())
                if not cleaned or is_inventory_stub(cleaned):
                    continue
                # Rete: farmaco ASR dubbio mai in Storia certa
                if re.search(
                    r"(?i)terapia\s+farmacologica:\s*(?:bulldog|mugiano|escort|"
                    r"cittadine|labcopsi)\b",
                    cleaned,
                ):
                    continue
                if re.search(r"(?i)farmaco\s+dubbio\s+asr|nome\s+non\s+chiaro", cleaned):
                    continue
                lines.append(cleaned)
            subjective["storia_clinica"] = "\n".join(lines)
    except Exception:
        pass
    objective = compile_objective(o_set)
    # Hard strip S-leak / dump dialogo residui da O compilato
    for slot in ("segni_clinici", "limitazioni", "note"):
        blob = str(objective.get(slot) or "")
        if not blob:
            continue
        kept = []
        for ln in blob.splitlines():
            core = ln.lstrip("- ").strip()
            if not core or core.lower() == "(vuoto)":
                continue
            if re.search(
                r"(?i)\b(?:da\s+quanto\s+tempo|ci\s+combatto|con\s+dolori\s+alla\s+notte|"
                r"mi\s+spiega|riferisce)\b",
                core,
            ):
                continue
            if len(core.split()) >= 22:
                continue
            kept.append(ln if ln.startswith("-") else f"- {core}")
        objective[slot] = "\n".join(kept)

    # Documento imaging: aggiungi ref in note O senza mescolare sintomi / senza duplicare
    existing_note = str(objective.get("note") or "").lower()
    doc_lines = []
    for f in o_facts:
        if f.source != FactSource.DOCUMENTO and f.kind != FactKind.IMAGING:
            continue
        line = _doc_line(f)
        if not line:
            continue
        # Evita doppio bullet se compile_objective ha già messo lo stesso testo in note
        core = fact_text_norm(f).lower()[:60]
        if core and core in existing_note:
            # Arricchisci con ref se manca
            if "ref:" not in existing_note and (f.attributes or {}).get("doc_ref"):
                objective["note"] = (objective.get("note") or "").rstrip() + f" (ref: {f.attributes.get('doc_ref')})"
            continue
        doc_lines.append(line)
    if doc_lines:
        note = str(objective.get("note") or "").strip()
        extra = "\n".join(f"- {x}" for x in doc_lines)
        objective["note"] = (note + "\n" + extra).strip() if note else extra

    assessment = {
        "ipotesi": [_hypothesis_line(f) for f in a_facts if fact_text_norm(f)],
        "note": (
            "Ipotesi cliniche — non certezza diagnostica; confermare in verifica."
            if a_facts
            else ""
        ),
        "_facts_compiler": {"n_interpretazioni": len(a_facts)},
    }
    plan = {
        "eseguito_oggi": [_plan_line(f) for f in p_done if fact_text_norm(f)],
        "programmato": [_plan_line(f) for f in p_plan if fact_text_norm(f)],
        "_facts_compiler": {
            "n_eseguito": len(p_done),
            "n_programmato": len(p_plan),
        },
    }

    verifica = build_verifica_items(factset.facts, grezzo=grezzo)
    # Non promuovere needs_review a certezza in A
    for f in a_facts:
        if f.needs_review:
            # già in verifica; assicurati che l'ipotesi resti marcata
            for row in assessment["ipotesi"]:
                if fact_text_norm(f)[:40] in row and "da verificare" not in row.lower():
                    pass

    doc = SoapDocument(
        subjective=subjective,
        objective=objective,
        assessment=assessment,
        plan=plan,
        compiled_from_sha1=factset.grezzo_sha1,
        meta={
            "compiler": "facts_consult_v1",
            "extractor_mode": factset.extractor_mode,
            "n_s": len(s_facts),
            "n_o": len(o_facts),
            "n_a": len(a_facts),
            "n_p": len(p_done) + len(p_plan),
            "n_verifica": len(verifica),
        },
        verifica=verifica,
    )
    draft = doc.to_soap_dict()
    draft["_facts_meta"] = dict(doc.meta)
    return draft


def render_draft_text(draft: Dict[str, Any]) -> str:
    """Testo leggibile per ispezione pilot."""
    sub = draft.get("subjective") or {}
    obj = draft.get("objective") or {}
    ass = draft.get("assessment") or {}
    plan = draft.get("plan") or {}
    ver = draft.get("verifica") or []
    lines = [
        "=== S — SUBJECTIVE ===",
        str(sub.get("descrizione_sintomi") or ""),
        "",
        "--- Storia clinica ---",
        str(sub.get("storia_clinica") or ""),
        "",
        "=== O — OBJECTIVE ===",
        "Segni:",
        str(obj.get("segni_clinici") or "(vuoto)"),
        "Limitazioni:",
        str(obj.get("limitazioni") or "(vuoto)"),
        "Note:",
        str(obj.get("note") or "(vuoto)"),
        "",
        "=== A — ASSESSMENT (ipotesi) ===",
    ]
    ip = ass.get("ipotesi") or []
    if ip:
        lines.extend(f"- {x}" for x in ip)
    else:
        lines.append("(nessuna interpretazione tipizzata)")
    lines.extend(
        [
            "",
            "=== P — PLAN ===",
            "Eseguito oggi:",
        ]
    )
    done = plan.get("eseguito_oggi") or []
    if done:
        lines.extend(f"- {x}" for x in done)
    else:
        lines.append("(vuoto)")
    lines.append("Programmato:")
    prog = plan.get("programmato") or []
    if prog:
        lines.extend(f"- {x}" for x in prog)
    else:
        lines.append("(vuoto)")
    lines.extend(["", f"=== VERIFICA ({len(ver)}) ==="])
    for v in ver:
        lines.append(
            f"- [{v.get('reason')}] {v.get('quote') or v.get('fact_id') or ''}"
            + (f" — {v.get('note')}" if v.get("note") else "")
        )
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

_RX_TREATMENT = re.compile(
    r"(?i)\b(?:"
    r"trattament\w*|manipolaz\w*|tecniche?\s+di|prossima\s+seduta|"
    r"esercizi?\s+da\s+fare|follow[\s\-]?up|rivalutaz"
    r")\b"
)
_RX_SYMPTOM_VOICE = re.compile(
    r"(?i)\b(?:"
    r"riferisce|dolore|fastidio|parestes|addorment|acufen|vertigin"
    r")\b"
)


def _blocked_for_s(f: ClinicalFact) -> bool:
    if f.kind in (
        FactKind.FINDING,
        FactKind.TEST,
        FactKind.PALPATION,
        FactKind.INTERPRETATION,
        FactKind.TREATMENT_DONE,
        FactKind.TREATMENT_PLAN,
    ):
        return True
    # Farmaci ambigui / ASR → solo verifica
    if f.kind in (FactKind.DRUG, FactKind.MEDICATION):
        amb = f.ambiguity_reason or ""
        if (
            f.needs_review
            or f.source == FactSource.INCERTO
            or "drug_name_asr_unclear" in amb
        ):
            # noto con dose esplicita può restare in Storia
            if (f.attributes or {}).get("dosage") and "drug_name_asr_unclear" not in amb:
                return False
            return True
    return False


def _looks_like_treatment(text: str) -> bool:
    return bool(_RX_TREATMENT.search(text or ""))


def _looks_like_symptom_only(f: ClinicalFact) -> bool:
    if f.source == FactSource.PAZIENTE:
        return True
    t = fact_text_norm(f)
    if f.kind == FactKind.SYMPTOM and _RX_SYMPTOM_VOICE.search(t):
        return True
    # Dialogo anamnestico / S-leak mai in O anche se kind=limitation/finding
    if re.search(
        r"(?i)\b(?:da\s+quanto\s+tempo|ci\s+combatto|con\s+dolori\s+alla\s+notte|"
        r"mi\s+spiega|riferisce)\b",
        t,
    ):
        return True
    # Atomi tipizzati corti (test/ROM/palp) OK anche se span grezzo era lungo
    if f.kind in (FactKind.TEST, FactKind.LIMITATION, FactKind.PALPATION) and len(
        t.split()
    ) <= 16:
        if re.search(
            r"(?i)\b(?:test|rom|palp|limitaz|positiv|negativ|osserv|manovra|"
            r"deambul|zoppic|andatura)\b",
            t,
        ):
            return False
    if len(t.split()) >= 22:
        return True
    return False


def _clone_fact(f: ClinicalFact, **overrides: Any) -> ClinicalFact:
    d = f.to_dict()
    d.update(overrides)
    return ClinicalFact.from_dict(d)


def _as_legacy_s(facts: List[ClinicalFact]) -> List[ClinicalFact]:
    out: List[ClinicalFact] = []
    for f in facts:
        if f.kind == FactKind.DRUG:
            out.append(
                _clone_fact(
                    f,
                    kind=FactKind.MEDICATION.value,
                    section_affinity=SectionAffinity.APR.value,
                )
            )
            continue
        aff = (
            SectionAffinity.APR.value
            if f.kind == FactKind.APR_EVENT
            else SectionAffinity.S.value
        )
        out.append(_clone_fact(f, section_affinity=aff))
    return out


def _as_legacy_o(facts: List[ClinicalFact]) -> List[ClinicalFact]:
    out: List[ClinicalFact] = []
    for f in facts:
        attrs = dict(f.attributes or {})
        kind = f.kind
        if f.kind in (
            FactKind.TEST,
            FactKind.PALPATION,
            FactKind.LIMITATION,
            FactKind.IMAGING,
        ):
            if f.kind == FactKind.LIMITATION:
                attrs.setdefault("o_slot", "limitazioni")
            elif f.kind == FactKind.IMAGING:
                attrs.setdefault("o_slot", "note")
            else:
                attrs.setdefault("o_slot", "segni")
            kind = FactKind.FINDING
        out.append(
            _clone_fact(
                f,
                kind=kind.value if hasattr(kind, "value") else kind,
                section_affinity=SectionAffinity.O.value,
                attributes=attrs,
            )
        )
    return out


def _hypothesis_line(f: ClinicalFact) -> str:
    t = fact_text_norm(f)
    if not t:
        return ""
    prefix = "Ipotesi: "
    if t.lower().startswith("ipotesi"):
        prefix = ""
    lat = _lat_suffix(f)
    anat = label_it(f.anatomy_ref) if f.anatomy_ref else ""
    mid = f"{anat}{lat}: " if anat else ""
    line = f"{prefix}{mid}{t}"
    if f.needs_review and "verificare" not in line.lower():
        line += " [da verificare]"
    return line


def _plan_line(f: ClinicalFact) -> str:
    return fact_text_norm(f)


def _doc_line(f: ClinicalFact) -> str:
    t = fact_text_norm(f)
    ref = str((f.attributes or {}).get("doc_ref") or "").strip()
    if ref:
        return f"{t} (ref: {ref})"
    return t


def _lat_suffix(f: ClinicalFact) -> str:
    if f.laterality == Laterality.RIGHT:
        return " destra"
    if f.laterality == Laterality.LEFT:
        return " sinistra"
    if f.laterality == Laterality.BILATERAL:
        return " bilaterale"
    return ""
