# -*- coding: utf-8 -*-
"""
Associazione automatica **terapia farmacologica P2** ↔ **condizione clinica** (morbidità).

Regole:
  - Se esiste già una riga morbidità candidata (es. ipertensione + cardioaspirina), le voci
    vengono collegate: la terapia non richiede ICD autonomo; l'indicazione resta sulla morbidità.
  - Se l'indicazione è nel testo S ma manca la riga morbidità, si annota ``indicazione_proposta_*``
    sulla terapia (promemoria per l'operatore / Ricalcola da S).
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from core.codici_baseline_tipologia import (
    TIPO_FARMACOLOGICO,
    TIPO_MORBIDITA,
    classifica_tipologia_baseline,
)

# terapia (baseline_rule_name) → regole morbidità candidate, in ordine di priorità clinica
_TERAPIA_A_REGOLE_INDICAZIONE: Dict[str, Tuple[str, ...]] = {
    "terapia_cardioaspirina": (
        "aritmia",
        "calcificazioni_coronarie",
        "ipertensione",
    ),
    "terapia_dimagrante": (
        "diabete",
        "ipercolesterolemia",
    ),
}

# Fallback: regex sul testo condiviso (S / motivazione) → regola morbidità
_TERAPIA_RX_INDICAZIONE: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "terapia_cardioaspirina": (
        (r"fibrillaz|aritmia|flutter|aritmi", "aritmia"),
        (r"infarto|ischemi|cardiopatia|stent|coronar|angina", "calcificazioni_coronarie"),
        (r"ipertension|pressione\s+alta|hypertension", "ipertensione"),
    ),
    "terapia_dimagrante": (
        (r"\bdiabete\b|metformin|ozempic|mugiaro|semaglutide|liraglutide", "diabete"),
        (r"ipercolesterolem|colesterolo\s+alto|obes|sovrappeso|dimagr", "ipercolesterolemia"),
    ),
}

_REGOLE_TERAPIA = frozenset(_TERAPIA_A_REGOLE_INDICAZIONE.keys())


def _regola_baseline_riga(codice: dict) -> str:
    if not isinstance(codice, dict):
        return ""
    brn = str(codice.get("baseline_rule_name") or "").strip()
    if brn:
        return brn
    try:
        from core.codici_anamnesi_baseline import _regola_per_codice_baseline

        rule = _regola_per_codice_baseline(codice)
        if rule:
            return str(rule.get("name") or "").strip()
    except Exception:
        pass
    return ""


def _meta_regola_morbidita(regola: str) -> Optional[Dict[str, str]]:
    try:
        from core.codici_anamnesi_baseline import _BASELINE_RULES

        for r in _BASELINE_RULES:
            if str(r.get("name") or "") == regola:
                return {
                    "condition": str(r.get("condition") or ""),
                    "description": str(r.get("description") or ""),
                }
    except Exception:
        pass
    return None


def _blob_testo_condiviso(codice: dict, soap: Any) -> str:
    parts: List[str] = []
    if isinstance(codice, dict):
        for k in (
            "motivazione",
            "condizione",
            "descrizione_codice",
            "citazione_colloquio",
            "evidenza_testuale",
        ):
            v = codice.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
    if isinstance(soap, dict):
        sub = soap.get("subjective") or {}
        if isinstance(sub, dict):
            for k in (
                "storia_clinica",
                "descrizione_sintomi",
                "farmaci",
                "comorbidita",
            ):
                v = sub.get(k)
                if isinstance(v, str) and v.strip():
                    parts.append(v.strip())
    return " ".join(parts)


def _infer_regola_indicazione_da_testo(terapia_regola: str, blob: str) -> Optional[str]:
    if not blob.strip():
        return None
    for rx, regola in _TERAPIA_RX_INDICAZIONE.get(terapia_regola, ()):
        if re.search(rx, blob, flags=re.IGNORECASE):
            return regola
    return None


def _indice_riga_per_regola(codici: List[dict], regola: str) -> Optional[int]:
    if not regola:
        return None
    for i, c in enumerate(codici):
        if not isinstance(c, dict):
            continue
        if _regola_baseline_riga(c) == regola:
            return i
        if classifica_tipologia_baseline(c) != TIPO_MORBIDITA:
            continue
        meta = _meta_regola_morbidita(regola)
        if not meta:
            continue
        cond = str(c.get("condizione") or "").strip().lower()
        if cond and cond == meta["condition"].lower():
            return i
    return None


def _append_terapia_a_motivazione(morbidita: dict, terapia: dict) -> None:
    label = str(
        terapia.get("condizione")
        or terapia.get("descrizione_codice")
        or "Terapia cronica"
    ).strip()
    if not label:
        return
    tag = f"[Terapia cronica associata: {label}]"
    mot = str(morbidita.get("motivazione") or "").strip()
    if tag.lower() in mot.lower():
        return
    morbidita["motivazione"] = f"{mot}\n{tag}".strip() if mot else tag


def _append_a_lista_terapie(morbidita: dict, terapia: dict, terapia_regola: str) -> None:
    lst = morbidita.get("terapie_associate")
    if not isinstance(lst, list):
        lst = []
    entry = {
        "regola_terapia": terapia_regola,
        "condizione": str(terapia.get("condizione") or "").strip(),
        "descrizione": str(terapia.get("descrizione_codice") or "").strip(),
    }
    if any(
        isinstance(x, dict)
        and x.get("regola_terapia") == entry["regola_terapia"]
        and x.get("condizione") == entry["condizione"]
        for x in lst
    ):
        morbidita["terapie_associate"] = lst
        return
    lst.append(entry)
    morbidita["terapie_associate"] = lst


def terapia_richiede_icd_autonomo(codice: dict) -> bool:
    """False se la terapia è già collegata a un'indicazione morbida (non forzare WHO sulla terapia)."""
    if not isinstance(codice, dict):
        return True
    if classifica_tipologia_baseline(codice) != TIPO_FARMACOLOGICO:
        return True
    if codice.get("terapia_senza_icd_autonomo") is True:
        return False
    if str(codice.get("indicazione_associata_regola") or "").strip():
        return False
    return True


def associa_terapie_farmacologiche_a_condizioni(
    codici: List[Any],
    soap: Any = None,
) -> List[Any]:
    """
    Collega righe P2 farmacologiche alle morbidità correlate nella stessa seduta.

    Modifica in place le righe (su copie) e ritorna la lista aggiornata.
    """
    if not isinstance(codici, list) or not codici:
        return codici

    out = [copy.deepcopy(c) if isinstance(c, dict) else c for c in codici]

    for i, row in enumerate(out):
        if not isinstance(row, dict):
            continue
        if classifica_tipologia_baseline(row) != TIPO_FARMACOLOGICO:
            continue
        terapia_regola = _regola_baseline_riga(row)
        if terapia_regola not in _REGOLE_TERAPIA:
            blob0 = _blob_testo_condiviso(row, soap)
            if re.search(
                r"aspirin|cardioaspirina|antiaggregant|antiplatelet",
                blob0,
                re.I,
            ):
                terapia_regola = "terapia_cardioaspirina"
            elif re.search(
                r"mugiaro|ozempic|semaglutide|liraglutide|terapia\s+dimagri",
                blob0,
                re.I,
            ):
                terapia_regola = "terapia_dimagrante"
            else:
                continue

        blob = _blob_testo_condiviso(row, soap)
        regola_indicazione: Optional[str] = None

        for candidato in _TERAPIA_A_REGOLE_INDICAZIONE.get(terapia_regola, ()):
            if _indice_riga_per_regola(out, candidato) is not None:
                regola_indicazione = candidato
                break

        if not regola_indicazione:
            regola_indicazione = _infer_regola_indicazione_da_testo(terapia_regola, blob)
            if regola_indicazione and _indice_riga_per_regola(out, regola_indicazione) is None:
                meta = _meta_regola_morbidita(regola_indicazione)
                if meta:
                    row["indicazione_proposta_regola"] = regola_indicazione
                    row["indicazione_proposta_condizione"] = meta["condition"]
                    row["terapia_senza_icd_autonomo"] = True
                continue

        if not regola_indicazione:
            continue

        idx_m = _indice_riga_per_regola(out, regola_indicazione)
        if idx_m is None:
            continue

        morbidita = out[idx_m]
        meta = _meta_regola_morbidita(regola_indicazione) or {}
        cond_assoc = str(
            morbidita.get("condizione") or meta.get("condition") or ""
        ).strip()

        row["indicazione_associata_regola"] = regola_indicazione
        row["indicazione_associata_condizione"] = cond_assoc
        row["indicazione_associata_descrizione"] = str(
            morbidita.get("descrizione_codice") or meta.get("description") or ""
        ).strip()
        row["terapia_senza_icd_autonomo"] = True
        row["stato_pipeline"] = row.get("stato_pipeline") or "documentazione_terapia"

        _append_terapia_a_motivazione(morbidita, row)
        _append_a_lista_terapie(morbidita, row, terapia_regola)

        if str(morbidita.get("problema_n") or "").strip() and not row.get("problema_n"):
            row["problema_n"] = morbidita.get("problema_n")

        out[i] = row
        out[idx_m] = morbidita

    return out
