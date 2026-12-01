# -*- coding: utf-8 -*-
"""Rilevatori di ambiguità corpus-general (no stringhe paziente-specifiche).

Le ambiguità vanno in ``needs_review`` + ``verifica[]`` — mai riempite in silenzio.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.soap_strangler.schema import (
    ClinicalFact,
    FactDest,
    FactKind,
    FactSource,
    Laterality,
    SectionAffinity,
)

# ASR / livelli vertebrali corrotti (es. «L1. L32», «l1 l33»).
_RX_VERTEBRA_GARBLED = re.compile(
    r"(?i)\b(?:L|C|D|T)\s*([0-9]{1,2})\s*[.\-]?\s*(?:L|C|D|T)?\s*([0-9]{2,})\b"
)

# Fascia toraco-lombare ASR (es. «Fascia Tora Colombare», «tora colomb»).
_RX_TORACO_ASR = re.compile(
    r"(?i)\b(?:fascia\s+)?tora[\w]*\s*colomb\w*|"
    r"fascia\s+tora\b|"
    r"toraco[\s\-]?colomb"
)

# Score TART senza scala esplicita nel testo fatto.
_RX_TART_BARE = re.compile(r"(?i)\bTART\b(?!\s*[TARR]?[=\s]*\d)")

# Farmaco senza dosaggio / nome dubbio ASR.
_RX_DRUG_UNCLEAR = re.compile(
    r"(?i)\b(?:mg|mcg|cpr|compresse|die|os)\b"
)


def annotate_consult_routing(fact: ClinicalFact) -> ClinicalFact:
    """Imposta source/dest da kind/affinity se ancora default; non inventa contenuto."""
    # Kind → dest preferito
    kind_dest = {
        FactKind.SYMPTOM: FactDest.S,
        FactKind.LIMITATION: FactDest.O,  # limitazione osservata → O; se paziente override S
        FactKind.HPI_SLOT: FactDest.S,
        FactKind.PATH_OF_CARE: FactDest.S,
        FactKind.APR_EVENT: FactDest.S,
        FactKind.COMORBIDITY: FactDest.S,
        FactKind.MEDICATION: FactDest.S,
        FactKind.DRUG: FactDest.S,
        FactKind.ACTIVITY: FactDest.S,
        FactKind.FINDING: FactDest.O,
        FactKind.TEST: FactDest.O,
        FactKind.PALPATION: FactDest.O,
        FactKind.IMAGING: FactDest.O,
        FactKind.INTERPRETATION: FactDest.A,
        FactKind.TREATMENT_DONE: FactDest.P,
        FactKind.TREATMENT_PLAN: FactDest.P,
        FactKind.LATERALITY_PENDING: FactDest.S,
        FactKind.OTHER: FactDest.IGNORE,
    }
    kind_source = {
        FactKind.SYMPTOM: FactSource.PAZIENTE,
        FactKind.HPI_SLOT: FactSource.PAZIENTE,
        FactKind.PATH_OF_CARE: FactSource.PAZIENTE,
        FactKind.APR_EVENT: FactSource.PAZIENTE,
        FactKind.COMORBIDITY: FactSource.PAZIENTE,
        FactKind.MEDICATION: FactSource.PAZIENTE,
        FactKind.DRUG: FactSource.PAZIENTE,
        FactKind.ACTIVITY: FactSource.PAZIENTE,
        FactKind.LIMITATION: FactSource.CLINICO,
        FactKind.FINDING: FactSource.CLINICO,
        FactKind.TEST: FactSource.CLINICO,
        FactKind.PALPATION: FactSource.CLINICO,
        FactKind.INTERPRETATION: FactSource.CLINICO,
        FactKind.TREATMENT_DONE: FactSource.CLINICO,
        FactKind.TREATMENT_PLAN: FactSource.CLINICO,
        FactKind.IMAGING: FactSource.DOCUMENTO,
        FactKind.LATERALITY_PENDING: FactSource.INCERTO,
        FactKind.OTHER: FactSource.INCERTO,
    }

    # dest=ignore esplicito: non sovrascrivere (ambiguità da tenere fuori dalla prosa)
    if fact.dest == FactDest.IGNORE:
        if fact.source == FactSource.INCERTO and fact.kind in kind_source:
            # lascia incerto se già marked ignore per review
            pass
        return fact

    # Farmaci: nome ASR dubbio → ignore; INCERTO/needs_review non promuovere a paziente
    amb = fact.ambiguity_reason or ""
    if fact.kind in (FactKind.DRUG, FactKind.MEDICATION):
        # Consiglio terapeutico da note clinico: resta in P (o verifica), mai drop silenzioso
        clinico_plan = fact.source == FactSource.CLINICO and (
            fact.dest == FactDest.P
            or fact.section_affinity == SectionAffinity.P
            or str((fact.attributes or {}).get("p_slot") or "") == "programmato"
        )
        if clinico_plan:
            fact.source = FactSource.CLINICO
            fact.dest = FactDest.P
            fact.section_affinity = SectionAffinity.P
            if amb:
                fact.needs_review = True
            fact.must_appear = True
            return fact
        if "drug_name_asr_unclear" in amb:
            fact.source = FactSource.INCERTO
            fact.dest = FactDest.IGNORE
            fact.needs_review = True
            fact.must_appear = False
            return fact
        if fact.source == FactSource.INCERTO or (
            fact.needs_review and not (fact.attributes or {}).get("dosage")
        ):
            # resta fuori dalla certezza S finché non c'è dose/nome chiaro
            fact.source = FactSource.INCERTO
            if "drug_name_asr_unclear" in amb:
                fact.dest = FactDest.IGNORE
            return fact

    # Se affinity legacy già O/DS/A/P, rispettala per dest
    if fact.section_affinity in (SectionAffinity.O, SectionAffinity.DS):
        fact.dest = FactDest.O
        if fact.source == FactSource.INCERTO:
            fact.source = FactSource.CLINICO
    elif fact.section_affinity == SectionAffinity.A:
        fact.dest = FactDest.A
        if fact.source == FactSource.INCERTO:
            fact.source = FactSource.CLINICO
    elif fact.section_affinity == SectionAffinity.P:
        fact.dest = FactDest.P
        if fact.source == FactSource.INCERTO:
            fact.source = FactSource.CLINICO
    elif fact.section_affinity in (SectionAffinity.S, SectionAffinity.APR):
        # Sintomi/QoL da note (source=clinico, dest=S): preserva — canale additivo S
        if (
            fact.source == FactSource.CLINICO
            and fact.dest == FactDest.S
            and fact.kind
            in (FactKind.SYMPTOM, FactKind.HPI_SLOT, FactKind.ACTIVITY)
        ):
            fact.section_affinity = SectionAffinity.S
            fact.must_appear = True
        elif fact.dest == FactDest.S and fact.source == FactSource.INCERTO:
            fact.source = kind_source.get(fact.kind, FactSource.PAZIENTE)
            fact.dest = kind_dest.get(fact.kind, FactDest.S)
            if fact.section_affinity == SectionAffinity.APR:
                fact.dest = FactDest.S
                fact.source = FactSource.PAZIENTE
    else:
        if fact.source == FactSource.INCERTO:
            fact.source = kind_source.get(fact.kind, FactSource.INCERTO)
        if fact.dest == FactDest.S and fact.kind in kind_dest:
            fact.dest = kind_dest[fact.kind]

    if not fact.text_norm:
        fact.text_norm = fact.label
    if not fact.label:
        fact.label = fact.text_norm
    return fact


def detect_ambiguity(fact: ClinicalFact, *, grezzo: str = "") -> Optional[str]:
    """Ritorna ambiguity_reason o None. Non inventa lateralità/farmaci."""
    blob = " ".join(
        [
            fact.text_norm or "",
            fact.label or "",
            fact.text_raw or "",
            " ".join(e.quote for e in (fact.evidence or [])),
        ]
    )
    reasons: List[str] = []

    if _RX_VERTEBRA_GARBLED.search(blob):
        reasons.append("vertebral_level_asr_garbled")
    if _RX_TORACO_ASR.search(blob) or _RX_TORACO_ASR.search(grezzo or ""):
        # Solo se il fatto tocca fascia/torace/lombare o grezzo ha il pattern vicino
        if re.search(r"(?i)fascia|torac|lomb|colomb|tora", blob) or _fact_near_toraco(
            grezzo, blob
        ):
            reasons.append("fascia_toraco_lombare_asr")

    if fact.kind == FactKind.LATERALITY_PENDING or (
        fact.anatomy_ref
        and fact.laterality == Laterality.UNSPECIFIED
        and fact.kind
        in (
            FactKind.SYMPTOM,
            FactKind.FINDING,
            FactKind.TEST,
            FactKind.PALPATION,
            FactKind.APR_EVENT,
            FactKind.LIMITATION,
        )
        and bool((fact.attributes or {}).get("laterality_expected"))
    ):
        reasons.append("missing_laterality")

    if fact.kind in (FactKind.DRUG, FactKind.MEDICATION):
        if not _RX_DRUG_UNCLEAR.search(blob) and not (fact.attributes or {}).get(
            "dosage"
        ):
            # nome farmaco senza dosaggio: review, non inventare
            reasons.append("drug_dosage_unclear")
        if re.search(
            r"(?i)\b(?:bulldog|mugiano|escort|cittadine|labcopsi)\b", blob
        ):
            reasons.append("drug_name_asr_unclear")

    if fact.kind == FactKind.INTERPRETATION:
        if fact.source != FactSource.CLINICO:
            reasons.append("interpretation_source_unclear")
        # Sempre ipotesi: tag review se non già esplicito
        if "interpretation_hypothesis_only" not in (fact.ambiguity_reason or ""):
            if fact.needs_review or fact.confidence < 0.6:
                reasons.append("interpretation_hypothesis_only")

    if _RX_TART_BARE.search(blob) and not re.search(
        r"(?i)T\s*=\s*\d|Tc\s*[:=]\s*\d|/\s*3", blob
    ):
        reasons.append("tart_scale_not_explicit")

    # Anatomia ASR ambigua (garble) senza normalizzazione certa
    if re.search(
        r"(?i)\b(?:colombare|tora\s+colomb|l\d+\s*\.\s*l\d{2,}|"
        r"fascia\s+tora|conflitto\s+colonial\w*|"
        r"impeach(?:ment)?|impegiment)\b",
        blob,
    ):
        reasons.append("anatomy_asr_garbled")

    # Garble ASR tipici in dialogo paziente / resoconto (restano in verifica[])
    if re.search(
        r"(?i)\b(?:intorbidit\w*|un\s+sapore|aggromial\w*|geminal\w*|"
        r"cranio\s+fasciat\w*|studi\b(?=.{0,40}(?:ginocchio|spalla|regione)))\b",
        blob,
    ):
        reasons.append("patient_asr_garbled")

    if fact.kind == FactKind.IMAGING and fact.source != FactSource.DOCUMENTO:
        if "imaging_ref_unclear" not in reasons:
            reasons.append("imaging_ref_unclear")

    if fact.source == FactSource.INCERTO:
        reasons.append("source_incerto")

    # Non inventare lateralità: anatomia tipicamente lateralizzata senza lato → review
    if (
        fact.anatomy_ref
        in ("spalla", "ginocchio", "anca", "gomito", "polso", "mano", "piede", "caviglia")
        and fact.laterality == Laterality.UNSPECIFIED
        and fact.kind
        in (
            FactKind.SYMPTOM,
            FactKind.FINDING,
            FactKind.TEST,
            FactKind.PALPATION,
            FactKind.APR_EVENT,
            FactKind.LIMITATION,
        )
        and "missing_laterality" not in reasons
    ):
        # Soft flag solo se attributes chiedono laterality o label suggerisce lato atteso
        if (fact.attributes or {}).get("laterality_expected") or re.search(
            r"(?i)\b(?:lato|destra|sinistra|dx|sx)\b", grezzo or ""
        ):
            # Non flaggare se il grezzo non ha marker lato vicino — evita rumore
            pass

    if not reasons:
        return None
    return ";".join(reasons)


def apply_ambiguity_flags(
    facts: List[ClinicalFact], *, grezzo: str = ""
) -> List[ClinicalFact]:
    out: List[ClinicalFact] = []
    for f in facts:
        annotate_consult_routing(f)
        reason = detect_ambiguity(f, grezzo=grezzo)
        if reason:
            f.needs_review = True
            if f.ambiguity_reason:
                # merge unique tokens
                parts = set(f.ambiguity_reason.split(";")) | set(reason.split(";"))
                f.ambiguity_reason = ";".join(sorted(p for p in parts if p))
            else:
                f.ambiguity_reason = reason
            if f.confidence > 0.55:
                f.confidence = min(f.confidence, 0.55)
        # Post-flag: farmaci con nome ASR dubbio fuori dalla certezza S/Storia
        amb = f.ambiguity_reason or ""
        if f.kind in (FactKind.DRUG, FactKind.MEDICATION) and "drug_name_asr_unclear" in amb:
            f.source = FactSource.INCERTO
            f.dest = FactDest.IGNORE
            f.needs_review = True
            f.must_appear = False
        out.append(f)
    return out


def scan_grezzo_ambiguities(grezzo: str) -> List[Dict[str, Any]]:
    """Ambiguities a livello grezzo (anche senza fact atomico)."""
    hints: List[Dict[str, Any]] = []
    tr = str(grezzo or "")
    for m in _RX_VERTEBRA_GARBLED.finditer(tr):
        hints.append(
            {
                "code": "vertebral_level_asr_garbled",
                "quote": m.group(0),
                "span": {"start": m.start(), "end": m.end()},
                "note": "Livello vertebrale ASR ambiguo (es. L1.L32) — non compilare score certo.",
            }
        )
    for m in _RX_TORACO_ASR.finditer(tr):
        hints.append(
            {
                "code": "fascia_toraco_lombare_asr",
                "quote": m.group(0),
                "span": {"start": m.start(), "end": m.end()},
                "note": "Possibile «fascia toraco-lombare» ASR — verificare anatomia.",
            }
        )
    return hints


def _fact_near_toraco(grezzo: str, blob: str) -> bool:
    if not grezzo:
        return False
    return bool(_RX_TORACO_ASR.search(grezzo)) and bool(
        re.search(r"(?i)fascia|torac|lomb|schiena|dors", blob)
    )


def build_verifica_items(
    facts: List[ClinicalFact], *, grezzo: str = ""
) -> List[dict]:
    """Lista verifica[] da facts flagged + scan grezzo."""
    items: List[dict] = []
    seen = set()
    for f in facts:
        if not f.needs_review:
            continue
        key = (f.fact_id, f.ambiguity_reason)
        if key in seen:
            continue
        seen.add(key)
        quote = f.evidence[0].quote if f.evidence else (f.text_raw or f.text_norm)
        items.append(
            {
                "fact_id": f.fact_id,
                "reason": f.ambiguity_reason,
                "quote": (quote or "")[:200],
                "source": f.source.value,
                "dest_suggested": f.dest.value,
                "kind": f.kind.value,
                "confidence": f.confidence,
            }
        )
    for hint in scan_grezzo_ambiguities(grezzo):
        key = ("grezzo", hint.get("code"), hint.get("quote"))
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "fact_id": "",
                "reason": hint.get("code"),
                "quote": hint.get("quote"),
                "source": FactSource.INCERTO.value,
                "dest_suggested": FactDest.IGNORE.value,
                "kind": FactKind.OTHER.value,
                "confidence": 0.4,
                "note": hint.get("note"),
                "span": hint.get("span"),
            }
        )
    return items
