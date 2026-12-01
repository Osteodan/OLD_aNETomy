# -*- coding: utf-8 -*-
"""
Repository canonico codici ICD/ICF/OSIICS per colloquio (stessa seduta).

Dopo il primo salvataggio, la rianalisi riusa la lista codici senza rilanciare Step 3 Gemini.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class CanonicalCodiciContext:
    codici_blob: Optional[Dict[str, Any]]
    skip_step3_classificazione: bool
    source: str  # none | codici_repository | codici_analisi


def _config_flag(name: str, default: str = "1") -> bool:
    import os

    v = os.getenv(name, default).strip().lower()
    return v not in ("0", "false", "no", "off")


def _chiave_classificazione(modalita_classificazione: str) -> str:
    if (modalita_classificazione or "standard").strip().lower() == "sportiva":
        return "classificazione_osics"
    return "classificazione_icd"


def _lista_codici_da_risultato(
    risultato: Any,
    modalita_classificazione: str,
) -> List[dict]:
    if not isinstance(risultato, dict):
        return []
    chiave = _chiave_classificazione(modalita_classificazione)
    raw = risultato.get(chiave)
    if not isinstance(raw, list):
        alt = "classificazione_icd" if chiave == "classificazione_osics" else "classificazione_osics"
        raw = risultato.get(alt) or risultato.get("codici_icd")
    return [dict(c) for c in raw if isinstance(c, dict)]


def pack_codici_per_repository(
    codici: List[dict],
    modalita_classificazione: str,
) -> Optional[Dict[str, Any]]:
    if not codici:
        return None
    modalita = (modalita_classificazione or "standard").strip().lower()
    chiave = _chiave_classificazione(modalita)
    blob: Dict[str, Any] = {
        "modalita_classificazione": modalita,
        chiave: codici,
    }
    alt = "classificazione_osics" if chiave == "classificazione_icd" else "classificazione_icd"
    blob[alt] = []
    return blob


def serializza_codici_canonici(blob: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(blob, dict) or not blob:
        return None
    chiave = _chiave_classificazione(str(blob.get("modalita_classificazione") or "standard"))
    if not blob.get(chiave):
        return None
    return json.dumps(blob, ensure_ascii=False)


def carica_codici_canonici_da_colloquio(
    colloquio: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if not colloquio or not isinstance(colloquio, dict):
        return None
    raw = colloquio.get("codici_canonical_json")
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
    chiave = _chiave_classificazione(str(data.get("modalita_classificazione") or "standard"))
    if isinstance(data.get(chiave), list) and data.get(chiave):
        return data
    return None


def ha_codici_canonici(colloquio: Optional[Dict[str, Any]]) -> bool:
    if not _config_flag("ANETOMY_CODICI_CANONICAL_AFTER_SAVE", "1"):
        return False
    if not colloquio or not int(colloquio.get("codici_canonical_locked") or 0):
        return False
    return carica_codici_canonici_da_colloquio(colloquio) is not None


def carica_codici_da_ultima_analisi(
    analisi_model,
    colloquio_id: int,
    modalita_classificazione: str,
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
        raw = last.get("codici_icd")
        if isinstance(raw, str) and raw.strip():
            raw = json.loads(raw)
        if not isinstance(raw, list) or not raw:
            return None
        return pack_codici_per_repository(
            [dict(c) for c in raw if isinstance(c, dict)],
            modalita_classificazione,
        )
    except Exception as e:
        logger.debug("codici da analisi skip: %s", e)
    return None


def resolve_codici_canonical_for_pipeline(
    *,
    colloquio: Optional[Dict[str, Any]],
    analisi_model=None,
    colloquio_id: Optional[int] = None,
    modalita_classificazione: str = "standard",
    reanalysis_same_colloquio: bool = False,
) -> CanonicalCodiciContext:
    """
    Skip Step 3 Gemini se repository codici locked e rianalisi stessa seduta.
    """
    if not reanalysis_same_colloquio:
        return CanonicalCodiciContext(None, False, "none")

    if colloquio and ha_codici_canonici(colloquio):
        blob = carica_codici_canonici_da_colloquio(colloquio)
        if blob:
            n = len(_lista_codici_da_blob(blob, modalita_classificazione))
            logger.info(
                "Repository codici colloquio %s: skip Step 3 (%d codici)",
                colloquio_id,
                n,
            )
            return CanonicalCodiciContext(blob, True, "codici_repository")

    if analisi_model and colloquio_id and colloquio:
        if not int(colloquio.get("codici_canonical_locked") or 0):
            blob = carica_codici_da_ultima_analisi(
                analisi_model, colloquio_id, modalita_classificazione
            )
            if blob:
                n = len(_lista_codici_da_blob(blob, modalita_classificazione))
                logger.info(
                    "Repository codici colloquio %s: fallback ultima analisi (%d codici)",
                    colloquio_id,
                    n,
                )
                return CanonicalCodiciContext(blob, True, "codici_analisi")

    return CanonicalCodiciContext(None, False, "none")


def _lista_codici_da_blob(blob: Dict[str, Any], modalita_classificazione: str) -> List[dict]:
    chiave = _chiave_classificazione(
        str(blob.get("modalita_classificazione") or modalita_classificazione)
    )
    raw = blob.get(chiave)
    return [dict(c) for c in raw if isinstance(c, dict)] if isinstance(raw, list) else []


def applica_codici_canonici_a_risultato(
    risultato: Dict[str, Any],
    blob: Dict[str, Any],
    modalita_classificazione: str,
) -> Dict[str, Any]:
    out = dict(risultato or {})
    modalita = str(blob.get("modalita_classificazione") or modalita_classificazione)
    chiave = _chiave_classificazione(modalita)
    codici = _lista_codici_da_blob(blob, modalita)
    out[chiave] = codici
    alt = "classificazione_osics" if chiave == "classificazione_icd" else "classificazione_icd"
    out[alt] = []
    out["codici_icd"] = codici
    return out
