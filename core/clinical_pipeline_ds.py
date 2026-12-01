# -*- coding: utf-8 -*-
"""Estrazione deterministica iniziale di disfunzioni somatiche (DS).

Scopo: evitare che reperti obiettivi localizzabili restino solo prosa quando la
pipeline gira in modalita' offline/shadow. Le regole sono conservative: servono
un distretto anatomico e un indicatore di alterazione (rigidita', limitazione,
tensione, blocco, fine corsa, ecc.).
"""

from __future__ import annotations

import re
from typing import Dict, Iterable, List

from core.clinical_pipeline_contracts import (
    FACT_SOURCE_TRANSCRIPT,
    TEMPORALE_ATTUALE,
    ClinicalFact,
    FactEvidence,
    normalize_text_key,
)


_DS_RULES: tuple[Dict[str, object], ...] = (
    {
        "name": "cervicale_limitata",
        "rx": r"(?:mobilit[aà]|movimento|rotazion[ei]|rigidit[aà]|tensione).{0,80}cervical|cervical.{0,80}(?:limitata|ridotta|rigida|tesa|bloccata|scaleni|fascia)",
        "node": "C1",
        "region": "Modulo Occipito-Cervico-Toracico",
        "severity": "marcata",
    },
    {
        "name": "fascia_cervicale_scaleni",
        "rx": r"(?:scaleni|fascia\s+cervicale|cervicale\s+profonda).{0,80}(?:tes[ai]|tensione|rigid|stirat|dolor)",
        "node": "Fascia cervicale profonda",
        "region": "Modulo Occipito-Cervico-Toracico",
        "severity": "moderata",
    },
    {
        "name": "anca_rigida",
        "rx": r"(?:anch[ae]|coxo).{0,80}(?:rigid|limit|apertura|chiusura|blocc)|(?:rigid|limit|apertura).{0,80}anch[ae]",
        "node": "Capsula articolare coxo-femorale",
        "region": "Modulo Addomino-Pelvi-Crurale",
        "severity": "moderata",
    },
    {
        "name": "adduttori_tesi",
        "rx": r"adduttor[ei].{0,80}(?:tes[io]|tensione|rigid|lavorano|dolor)",
        "node": "Muscoli adduttori",
        "region": "Modulo Addomino-Pelvi-Crurale",
        "severity": "moderata",
    },
    {
        "name": "sacro_rigido",
        "rx": r"(?:sacro|sacral[ei]).{0,80}(?:rigid|blocc|torsione|barra)|(?:rigidit[aà?]|rigid[oaie]).{0,80}(?:sacro|sacral[ei])",
        "node": "Sacro",
        "region": "Modulo Addomino-Pelvi-Crurale",
        "severity": "moderata",
    },
    {
        "name": "lombare_limitata",
        "rx": r"(?:zona\s+lombare|rachide\s+lombare|colonna\s+lombare|lombosacral[ei]|lombar[ei]).{0,80}(?:rigid|limit|blocc|tes[ai]|contrattur|dolor|sensibil|ipomobil|ridott)|(?:rigid|limit|blocc|contrattur|dolor|sensibil).{0,80}(?:zona\s+lombare|rachide\s+lombare|colonna\s+lombare|lombosacral[ei]|lombar[ei])",
        "node": "L3",
        "region": "Modulo Costo-Toraco-Lombare",
        "severity": "moderata",
    },
    {
        "name": "spalle_cingoli_limitati",
        "rx": r"(?:spall[ae]|cingoli).{0,80}(?:limit|rigid|si muov|mobilit[aà])",
        "node": "Capsula articolare gleno-omerale",
        "region": "Modulo Scapolo-Palmare",
        "severity": "lieve",
    },
    {
        "name": "ginocchio_fine_corsa",
        "rx": r"ginocchi[oa].{0,100}(?:fine\s+corsa|manca|blocc|stendere|torsione)",
        "node": "Capsula articolare del ginocchio",
        "region": "Modulo Addomino-Pelvi-Crurale",
        "severity": "lieve",
    },
    {
        "name": "gomito_limitato",
        "rx": r"gomit[oi].{0,80}(?:limit|bloc|distende|stendere|si muove)",
        "node": "Capsula articolare del gomito",
        "region": "Modulo Scapolo-Palmare",
        "severity": "lieve",
    },
    {
        "name": "atm_masticazione",
        "rx": r"(?:masticazion[ei]|bocca|mandibol|pavimento\s+della\s+bocca).{0,100}(?:fastidio|spalanc|tensione|rigid|dolor|muscoli)",
        "node": "Capsula articolare temporomandibolare",
        "region": "Modulo Cranio-Cervico-Mandibolare",
        "severity": "moderata",
    },
)


_TP_RULES: tuple[Dict[str, object], ...] = (
    {
        "name": "trigger_scaleni",
        "rx": r"(?:trigger\s*point|punto\s+trigger|dolorabilit[aà]|dolore\s+evocato).{0,100}(?:scaleni|cervical[ei])|(?:scaleni).{0,100}(?:trigger|dolorabilit[aà]|dolore\s+evocato)",
        "muscle": "Muscoli scaleni",
        "region": "Cervicale",
        "severity": "moderata",
    },
    {
        "name": "trigger_adduttori",
        "rx": r"(?:trigger\s*point|punto\s+trigger|dolorabilit[aà]|dolore\s+evocato).{0,100}adduttor[ei]|adduttor[ei].{0,100}(?:trigger|dolorabilit[aà]|dolore\s+evocato)",
        "muscle": "Muscoli adduttori",
        "region": "Anca/Coscia",
        "severity": "moderata",
    },
    {
        "name": "trigger_pavimento_bocca",
        "rx": r"(?:pavimento\s+della\s+bocca|muscoli\s+della\s+bocca).{0,100}(?:dolor|tensione|trigger|stirare)|(?:tensione|dolorabilit[aà?]).{0,100}(?:pavimento\s+della\s+bocca|muscoli\s+della\s+bocca)",
        "muscle": "Muscoli del pavimento della bocca",
        "region": "Cranio-mandibolare",
        "severity": "moderata",
    },
    {
        "name": "trigger_trigeminale",
        "rx": r"(?:trigemino|trigeminale).{0,100}(?:irritazione|allerta|dolor|tensione|reattivit)|(?:irritazione|allerta|reattivit).{0,100}(?:trigemino|trigeminale)",
        "muscle": "Area trigeminale",
        "region": "Cranio-facciale",
        "severity": "moderata",
    },
)


def extract_ds_facts_from_text(text: str) -> List[ClinicalFact]:
    """Estrae DS da finestre testuali localizzabili."""

    windows = _windows(text or "")
    facts: List[ClinicalFact] = []
    for rule in _DS_RULES:
        rx = re.compile(str(rule["rx"]), re.IGNORECASE)
        for idx, window in enumerate(windows):
            if not rx.search(window):
                continue
            facts.append(_fact_from_rule(rule, window, idx))
            break
    return deduplicate_ds_facts(facts)


def extract_trigger_point_facts_from_text(text: str) -> List[ClinicalFact]:
    """Estrae Trigger Point solo quando espliciti o localizzati con dolorabilita'."""

    windows = _windows(text or "")
    facts: List[ClinicalFact] = []
    for rule in _TP_RULES:
        rx = re.compile(str(rule["rx"]), re.IGNORECASE)
        for idx, window in enumerate(windows):
            if not rx.search(window):
                continue
            facts.append(_tp_fact_from_rule(rule, window, idx))
            break
    return deduplicate_ds_facts(facts)


def deduplicate_ds_facts(facts: Iterable[ClinicalFact]) -> List[ClinicalFact]:
    by_key: Dict[str, ClinicalFact] = {}
    order: List[str] = []
    for fact in facts or []:
        key = normalize_text_key(fact.anatomical_site or fact.label)
        if not key:
            continue
        if key not in by_key:
            by_key[key] = fact
            order.append(key)
            continue
        existing = by_key[key]
        existing.evidence.extend(fact.evidence)
        existing.tags = sorted(set(existing.tags + fact.tags))
    return [by_key[k] for k in order]


def _fact_from_rule(rule: Dict[str, object], window: str, idx: int) -> ClinicalFact:
    node = str(rule["node"])
    region = str(rule["region"])
    severity = str(rule.get("severity") or "")
    label = f"Disfunzione somatica: {node} ({severity})"
    return ClinicalFact(
        fact_id="",
        label=label,
        category="disfunzione_somatica",
        temporal_status=TEMPORALE_ATTUALE,
        source=FACT_SOURCE_TRANSCRIPT,
        anatomical_site=node,
        severity=severity,
        evidence=[
            FactEvidence(
                source=FACT_SOURCE_TRANSCRIPT,
                quote=window[:260],
                location_hint=f"ds_rule:{rule['name']}:{idx}",
                confidence="media",
            )
        ],
        tags=["ds_deterministica", str(rule["name"])],
        metadata={
            "modulo_biomeccanico": region,
            "rule": rule["name"],
            "stato_rilevazione": "Automatica",
        },
    )


def _tp_fact_from_rule(rule: Dict[str, object], window: str, idx: int) -> ClinicalFact:
    muscle = str(rule["muscle"])
    region = str(rule["region"])
    severity = str(rule.get("severity") or "")
    label = f"Trigger point: {muscle} ({severity})"
    return ClinicalFact(
        fact_id="",
        label=label,
        category="trigger_point",
        temporal_status=TEMPORALE_ATTUALE,
        source=FACT_SOURCE_TRANSCRIPT,
        anatomical_site=muscle,
        severity=severity,
        evidence=[
            FactEvidence(
                source=FACT_SOURCE_TRANSCRIPT,
                quote=window[:260],
                location_hint=f"tp_rule:{rule['name']}:{idx}",
                confidence="media",
            )
        ],
        tags=["tp_deterministico", str(rule["name"])],
        metadata={
            "regione": region,
            "rule": rule["name"],
            "stato_rilevazione": "Automatica",
        },
    )


def _windows(text: str) -> List[str]:
    normalized = _normalize_common_asr_encoding_noise((text or "").replace("\r\n", "\n"))
    chunks = re.split(r"(?:\n+|(?<=[.!?;])\s+)", normalized)
    out: List[str] = []
    for chunk in chunks:
        c = re.sub(r"\s+", " ", chunk.strip(" \t-*•"))
        if 8 <= len(c) <= 700:
            out.append(c)
    return out


def _normalize_common_asr_encoding_noise(text: str) -> str:
    """Normalizza casi frequenti in cui accenti arrivano come '?' dal transcript/console."""

    replacements = {
        "rigidit?": "rigidita",
        "mobilit?": "mobilita",
        "difficolt?": "difficolta",
        "attivit?": "attivita",
    }
    out = text or ""
    for src, dst in replacements.items():
        out = re.sub(re.escape(src), dst, out, flags=re.IGNORECASE)
    return out
