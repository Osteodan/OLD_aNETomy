# -*- coding: utf-8 -*-
"""
Repository canonico sul record `colloqui`.

- **Pulito (Step 1):** dopo il primo salvataggio, rianalisi saltano Step 1 Gemini.
- **Assessment:** dopo il primo salvataggio con `problemi_clinici`, rianalisi saltano la fase A Gemini.
"""

from __future__ import annotations

import json
import logging
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class CanonicalColloquioContext:
    """Input canonico per pipeline SOAP phased / Step 2."""

    testo_per_soap: str
    step1_parsed: Optional[Dict[str, Any]]
    skip_step1: bool
    source: str  # grezzo_step1 | pulito_verificato | pulito_repository | grezzo_fallback


def _config_flag(name: str, default: str = "1") -> bool:
    import os

    v = os.getenv(name, default).strip().lower()
    return v not in ("0", "false", "no", "off")


def ha_pulito_canonico(colloquio: Optional[Dict[str, Any]]) -> bool:
    """True se il pulito in DB è utilizzabile come sorgente vincolante."""
    if not colloquio or not isinstance(colloquio, dict):
        return False
    from core.colloquio_archivio_testi import (
        ha_trascrizione_organizzata,
        pulizia_verificata,
        testo_organizzato_bozza,
    )

    pulito = testo_organizzato_bozza(colloquio)
    if not pulito:
        return False
    if not ha_trascrizione_organizzata(colloquio):
        return False
    if pulizia_verificata(colloquio):
        return True
    if _config_flag("ANETOMY_PULITO_CANONICAL_AFTER_SAVE", "1"):
        return bool(int(colloquio.get("pulito_canonical_locked") or 0))
    return False


def hash_step1_input(testo: str) -> str:
    """Hash del testo inviato a Step 1 (allineato a ``GeminiService._hash_step1_input``)."""
    import hashlib

    norm = (testo or "").strip().replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(
        ("step1-clinical-extract-v12-reperti-anti-loop\n" + norm).encode("utf-8")
    ).hexdigest()


def carica_step1_clinical_extract_da_colloquio(
    colloquio: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Carica ``step1_clinical_extract_json`` dal record colloquio."""
    if not colloquio or not isinstance(colloquio, dict):
        return None
    raw = colloquio.get("step1_clinical_extract_json")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def step1_estratto_riusabile(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    """True se l'estratto Step 1 in DB è sufficiente per SOAP senza richiamare l'LLM."""
    if not isinstance(step1_parsed, dict):
        return False
    try:
        from core.step1_soap_sync import _estratto_ha_contenuto

        if _estratto_ha_contenuto(step1_parsed):
            return True
    except Exception:
        pass
    narr = str(step1_parsed.get("narrativa_clinica_estratta") or "").strip()
    return len(narr) >= 80


def step1_db_ancora_valido_per_input(
    colloquio: Dict[str, Any],
    testo_anonimizzato_grezzo: str,
) -> bool:
    """False se il grezzo è cambiato rispetto all'ultimo Step 1 persistito."""
    stored = str(colloquio.get("step1_clinical_extract_hash") or "").strip()
    if not stored:
        return True
    return stored == hash_step1_input(testo_anonimizzato_grezzo)


def carica_clinical_source_da_colloquio(colloquio: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    raw = colloquio.get("clinical_source_json")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def carica_clinical_source_da_ultima_analisi(analisi_model, colloquio_id: int) -> Optional[Dict[str, Any]]:
    if not analisi_model or not colloquio_id:
        return None
    try:
        rows = analisi_model.get_analisi_by_colloquio_id(colloquio_id)
        if not rows:
            return None
        last = rows[-1] if isinstance(rows, list) else rows
        if isinstance(last, dict):
            cs = last.get("clinical_source_json")
            if isinstance(cs, dict):
                return cs
            if isinstance(cs, str) and cs.strip():
                return json.loads(cs)
    except Exception as e:
        logger.debug("clinical_source da analisi skip: %s", e)
    return None


def resolve_canonical_for_pipeline(
    *,
    colloquio: Optional[Dict[str, Any]],
    testo_anonimizzato_grezzo: str,
    analisi_model=None,
    colloquio_id: Optional[int] = None,
) -> CanonicalColloquioContext:
    """
    Decide se saltare Step 1 e quale testo usare per Step 2.
    """
    from core.colloquio_archivio_testi import testo_organizzato_bozza

    grezzo = (testo_anonimizzato_grezzo or "").strip()
    if colloquio and ha_pulito_canonico(colloquio):
        pulito = testo_organizzato_bozza(colloquio).strip()
        parsed = carica_clinical_source_da_colloquio(colloquio)
        if not parsed and analisi_model and colloquio_id:
            parsed = carica_clinical_source_da_ultima_analisi(analisi_model, colloquio_id)
        src = "pulito_verificato"
        try:
            from core.colloquio_archivio_testi import pulizia_verificata

            if not pulizia_verificata(colloquio):
                src = "pulito_repository"
        except Exception:
            src = "pulito_repository"
        logger.info(
            "Repository pulito colloquio %s: skip Step 1 (%s, %d char)",
            colloquio_id,
            src,
            len(pulito),
        )
        return CanonicalColloquioContext(
            testo_per_soap=pulito,
            step1_parsed=parsed,
            skip_step1=True,
            source=src,
        )

    if colloquio:
        parsed_db = carica_step1_clinical_extract_da_colloquio(colloquio)
        if (
            parsed_db
            and step1_estratto_riusabile(parsed_db)
            and step1_db_ancora_valido_per_input(colloquio, grezzo)
        ):
            pulito = testo_organizzato_bozza(colloquio).strip()
            narr_db = str(parsed_db.get("narrativa_clinica_estratta") or "").strip()
            testo = pulito or narr_db or grezzo
            if testo:
                logger.info(
                    "Colloquio %s: Step 1 da DB (estratto esistente), skip LLM (%d char)",
                    colloquio_id,
                    len(testo),
                )
                return CanonicalColloquioContext(
                    testo_per_soap=testo,
                    step1_parsed=parsed_db,
                    skip_step1=True,
                    source="step1_db_estratto",
                )

    return CanonicalColloquioContext(
        testo_per_soap=grezzo,
        step1_parsed=None,
        skip_step1=False,
        source="grezzo_step1",
    )


def build_clinical_source_from_step1(
    *,
    step1_applied: bool,
    step1_parsed: Optional[Dict[str, Any]],
    colloquio_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Costruisce il documento `clinical_source` dai fatti Step 1."""
    if not step1_applied or not isinstance(step1_parsed, dict):
        return None
    try:
        from core.clinical_extract_step1 import build_clinical_source_document

        cs = build_clinical_source_document(
            step1_applied=True,
            step1_parsed=step1_parsed,
            colloquio_id=colloquio_id,
        )
        return cs if isinstance(cs, dict) and cs else None
    except Exception as e:
        logger.warning("build_clinical_source_from_step1: %s", e)
        return None


def persist_clinical_source_after_step1(
    colloquio_model,
    colloquio_id: Optional[int],
    *,
    step1_applied: bool,
    step1_parsed: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Salva subito `clinical_source_json` sul colloquio (prima di O/P/codici).
    Il bundle seduta e le rianalisi usano questi fatti, non una ricostruzione tardiva.
    """
    if not colloquio_model or not colloquio_id:
        return None
    cs = build_clinical_source_from_step1(
        step1_applied=step1_applied,
        step1_parsed=step1_parsed,
        colloquio_id=colloquio_id,
    )
    if not cs:
        return None
    try:
        if hasattr(colloquio_model, "salva_clinical_source_json"):
            colloquio_model.salva_clinical_source_json(colloquio_id, cs)
            logger.info(
                "clinical_source persistito su colloquio %s (%d facts)",
                colloquio_id,
                len(cs.get("facts") or []),
            )
    except Exception as e:
        logger.warning("persist clinical_source colloquio %s: %s", colloquio_id, e)
    return cs


def serializza_clinical_source(clinical_source: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(clinical_source, dict) or not clinical_source:
        return None
    return json.dumps(clinical_source, ensure_ascii=False)


# --- Assessment canonico (problemi_clinici + campi A stabili) ---

_ASSESSMENT_CANON_KEYS = (
    "problemi_clinici",
    "categorizzazione_sintomi",
    "ipotesi_diagnostiche",
    "priorita_clinica",
    "storia_clinica",
    "osservazioni_generiche",
    "osservazioni_specifiche",
    "vah",
    "score_complessita",
    "trend_evolutivo",
)


@dataclass
class CanonicalAssessmentContext:
    assessment: Optional[Dict[str, Any]]
    skip_phase_assessment: bool
    source: str  # none | assessment_repository | assessment_analisi


def _assessment_dict_from_soap(soap: Any) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return {}
    ass = soap.get("assessment")
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except json.JSONDecodeError:
            return {}
    return ass if isinstance(ass, dict) else {}


def estrai_assessment_per_repository(soap: Any) -> Optional[Dict[str, Any]]:
    """Sottoinsieme Assessment da persistere come repository (richiede ≥1 problema_n)."""
    from core.codici_anchor_assessment import problemi_clinici_da_soap

    ass = _assessment_dict_from_soap(soap)
    if not problemi_clinici_da_soap({"assessment": ass}):
        return None
    out: Dict[str, Any] = {}
    for key in _ASSESSMENT_CANON_KEYS:
        if key not in ass:
            continue
        val = ass[key]
        if val is None:
            continue
        if isinstance(val, (list, dict)) and not val:
            continue
        if isinstance(val, str) and not val.strip():
            continue
        out[key] = deepcopy(val)
    if "problemi_clinici" not in out:
        return None
    return out


def serializza_assessment_canonico(assessment: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(assessment, dict) or not assessment.get("problemi_clinici"):
        return None
    return json.dumps(assessment, ensure_ascii=False)


def carica_assessment_canonico_da_colloquio(
    colloquio: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if not colloquio or not isinstance(colloquio, dict):
        return None
    raw = colloquio.get("assessment_canonical_json")
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return None
    else:
        return None
    if not isinstance(data, dict):
        return None
    from core.codici_anchor_assessment import problemi_clinici_da_soap

    if not problemi_clinici_da_soap({"assessment": data}):
        return None
    return data


def ha_assessment_canonico(colloquio: Optional[Dict[str, Any]]) -> bool:
    """True se Assessment in DB è utilizzabile (skip fase A su rianalisi)."""
    if not colloquio or not isinstance(colloquio, dict):
        return False
    if not _config_flag("ANETOMY_ASSESSMENT_CANONICAL_AFTER_SAVE", "1"):
        return False
    if not int(colloquio.get("assessment_canonical_locked") or 0):
        return False
    return carica_assessment_canonico_da_colloquio(colloquio) is not None


def carica_assessment_da_ultima_analisi(
    analisi_model, colloquio_id: int
) -> Optional[Dict[str, Any]]:
    if not analisi_model or not colloquio_id:
        return None
    try:
        rows = analisi_model.get_analisi_by_colloquio_id(colloquio_id)
        if not rows:
            return None
        last = rows[-1] if isinstance(rows, list) else rows
        if not isinstance(last, dict):
            return None
        soap = last.get("analisi_soap") or last.get("soap_analysis")
        if isinstance(soap, str) and soap.strip():
            soap = json.loads(soap)
        return estrai_assessment_per_repository(soap if isinstance(soap, dict) else {})
    except Exception as e:
        logger.debug("assessment da analisi skip: %s", e)
    return None


def resolve_assessment_canonical_for_pipeline(
    *,
    colloquio: Optional[Dict[str, Any]],
    analisi_model=None,
    colloquio_id: Optional[int] = None,
) -> CanonicalAssessmentContext:
    """
    Se repository A locked: skip fase Assessment Gemini e riusa JSON salvato.
    """
    if colloquio and ha_assessment_canonico(colloquio):
        ass = carica_assessment_canonico_da_colloquio(colloquio)
        if ass:
            logger.info(
                "Repository Assessment colloquio %s: skip fase A (%d problemi)",
                colloquio_id,
                len(ass.get("problemi_clinici") or []),
            )
            return CanonicalAssessmentContext(
                assessment=ass,
                skip_phase_assessment=True,
                source="assessment_repository",
            )

    if analisi_model and colloquio_id and colloquio:
        if not int(colloquio.get("assessment_canonical_locked") or 0):
            ass_fb = carica_assessment_da_ultima_analisi(analisi_model, colloquio_id)
            if ass_fb and _config_flag("ANETOMY_ASSESSMENT_CANONICAL_AFTER_SAVE", "1"):
                logger.info(
                    "Repository Assessment colloquio %s: fallback ultima analisi (%d problemi)",
                    colloquio_id,
                    len(ass_fb.get("problemi_clinici") or []),
                )
                return CanonicalAssessmentContext(
                    assessment=ass_fb,
                    skip_phase_assessment=True,
                    source="assessment_analisi",
                )

    return CanonicalAssessmentContext(
        assessment=None,
        skip_phase_assessment=False,
        source="none",
    )


def applica_assessment_canonico_a_soap(
    soap: Dict[str, Any],
    assessment_canonico: Dict[str, Any],
) -> Dict[str, Any]:
    """Sostituisce la sezione Assessment con il repository (mantiene S/O/P)."""
    if not isinstance(soap, dict) or not isinstance(assessment_canonico, dict):
        return soap
    out = dict(soap)
    merged = dict(out.get("assessment") or {}) if isinstance(out.get("assessment"), dict) else {}
    merged.update(deepcopy(assessment_canonico))
    out["assessment"] = merged
    return out
