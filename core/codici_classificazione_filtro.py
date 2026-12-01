# -*- coding: utf-8 -*-
"""
Filtri su elenchi ``classificazione_icd`` / ``codici_icd``: voci deprecate
(etichette «mappa rete») non più supportate dall'app.
"""
from __future__ import annotations

import re
from typing import Any, List

_r = "rete"
SEZIONE_UI_MAPPA_LEGACY = "contesto_" + _r
FONTE_MAPPA_LEGACY = "contesto_anatom" + "ico_" + _r
STATO_PIPELINE_MAPPA_LEGACY = "contesto_" + _r + "_etichetta"
VERIFICATO_MAPPA_LEGACY_KEY = "verificato_" + "contesto_" + _r

_CODICE_VUOTO = frozenset({"", "n/d", "nd", "n/a", "na", "—", "-", "none", "null"})
_RX_HEADER_ANAMNESI_SPAZZATURA = re.compile(
    r"(?i)^(?:#{1,3}\s*)?(?:"
    r"anamnesi(?:\s+patologica)?(?:\s+remota)?(?:\s*\([^)]*\))?|"
    r"comorbidit[aà](?:\s+e\s+terapia\s+cronica)?|"
    r"storia\s+clinica|"
    r"nessun\s+dato(?:\s+clinico)?(?:\s+esplicito)?"
    r")\s*:?\s*$"
)
_RX_CLINICAL_HISTORY_HEADER_MASH = re.compile(
    r"(?i)^(?:clinical\s+history\s*:\s*)?(?:"
    r"anamnesi(?:\s+patologica)?(?:\s+e\s+comorbidit[aà])?(?:\s+remota)?|"
    r"comorbidit[aà]"
    r")\s*:?\s*\.?$"
)
_RX_VOCE_ANAMNESI_SPAZZATURA = re.compile(
    r"(?i)^(?:clinical\s+history\s*:\s*)?(?:"
    r"diagnosticat\w*\s+in\s+precedenza|"
    r"non\s+specificat\w*|"
    r"\.+"
    r")\.?$"
)
# Righe P2 aperte da anamnesi senza condizione classabile / codice reale
_RX_DESC_ANAMNESI_GENERICA = re.compile(
    r"(?i)^(?:pathological\s+history(?:\s*\([^)]*\))?|"
    r"surgical\s+history\s*\(documented\))"
    r"\.?$"
)
_RX_COND_CLINICAL_HISTORY_PREFIX = re.compile(r"(?i)^clinical\s+history\s*:")
_RX_COND_HISTORY_OF_SURGERY_PREFIX = re.compile(r"(?i)^history\s+of\s+surgery\s*:")
_RX_MOTIV_ANAMNESI_HEADER_ONLY = re.compile(
    r"(?i)^da\s+(?:anamnesi\s+patologica|storia\s+clinica)(?:\s*\([^)]*\))?\s*:?\s*$"
)
_RX_COND_META_INSERITO_OPERATORE = re.compile(
    r"(?i)^(?:\s*\(\s*[A-Z][A-Z0-9.&]*\s*\)\s*)+"
    r"(?:—|-)?\s*inserito\s+da\s+(?:operatore|ricerca\s+who)\s*\.?$"
)
_RX_COND_INSERITO_DA_ONLY = re.compile(
    r"(?i)^inserito\s+da\s+(?:operatore|ricerca\s+who)\b"
)


def is_legacy_mappa_rete_row(codice: Any) -> bool:
    if not isinstance(codice, dict):
        return False
    su = str(codice.get("sezione_ui") or "").strip().lower()
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    return su == SEZIONE_UI_MAPPA_LEGACY or fc == FONTE_MAPPA_LEGACY


def drop_legacy_mappa_rete_rows(codici: Any) -> Any:
    if not isinstance(codici, list):
        return codici
    out: List[Any] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        if is_legacy_mappa_rete_row(c):
            continue
        out.append(c)
    return out


def _codice_val_norm(codice: dict) -> str:
    raw = (
        codice.get("codice_icd11")
        or codice.get("codice")
        or codice.get("codice_icf")
        or ""
    )
    return str(raw).strip().lower()


def is_codice_riga_spazzatura(codice: Any) -> bool:
    """True se riga vuota o solo header anamnesi / N/D senza contenuto clinico."""
    if not isinstance(codice, dict):
        return True
    cond = str(
        codice.get("condizione") or codice.get("diagnosis") or codice.get("descrizione") or ""
    ).strip()
    desc = str(
        codice.get("descrizione_codice") or codice.get("description") or ""
    ).strip()
    code = _codice_val_norm(codice)
    code_empty = code in _CODICE_VUOTO
    if not cond and code_empty:
        return True
    # Invento meta Ripopola → Codici: «(5C80.0Z) inserito da operatore»
    if _RX_COND_META_INSERITO_OPERATORE.match(cond) or _RX_COND_INSERITO_DA_ONLY.match(
        cond
    ):
        return True
    if _RX_COND_META_INSERITO_OPERATORE.match(desc) or _RX_COND_INSERITO_DA_ONLY.match(
        desc
    ):
        return True
    mot_full = str(codice.get("motivazione") or "").strip()
    if code_empty and (
        _RX_COND_META_INSERITO_OPERATORE.search(mot_full)
        or re.search(
            r"(?i)da\s+anamnesi\s+patologica\s*\(SOAP\s*S\)\s*:\s*"
            r"(?:\([^)]*\)\s*)*inserito\s+da\s+(?:operatore|ricerca\s+who)",
            mot_full,
        )
    ):
        return True
    if _RX_HEADER_ANAMNESI_SPAZZATURA.match(cond) and code_empty:
        return True
    if _RX_CLINICAL_HISTORY_HEADER_MASH.match(cond):
        return True
    if _RX_VOCE_ANAMNESI_SPAZZATURA.match(cond):
        return True
    if cond.upper() in _CODICE_VUOTO and code_empty:
        return True
    if cond in (".", "…", "...") or re.match(r"^\.+$", cond):
        return True
    # P2 open-rule: «Clinical history: …» / pathological history / N/D senza mapping ICD
    if code_empty:
        if _RX_DESC_ANAMNESI_GENERICA.match(desc):
            return True
        if _RX_COND_CLINICAL_HISTORY_PREFIX.match(cond):
            return True
        if _RX_COND_HISTORY_OF_SURGERY_PREFIX.match(cond):
            return True
        rname = str(codice.get("baseline_rule_name") or "").strip()
        if rname.startswith("anamnesi_patologica:") or rname.startswith("intervento_libero:"):
            return True
        mot = str(codice.get("motivazione") or "").strip()
        if _RX_MOTIV_ANAMNESI_HEADER_ONLY.match(mot):
            return True
        if not cond and _RX_DESC_ANAMNESI_GENERICA.match(desc):
            return True
    # Condizione tagliata a metà parola (es. «… ha svil») senza codice vero
    try:
        from core.clinical_text_truncation import coda_sembra_troncata

        if code_empty and coda_sembra_troncata(cond):
            # P1 reintegrati da S: motivazione piena + titolo ellittico non è spazzatura
            orig = str(codice.get("origine_codifica") or "").strip().lower()
            tipo = str(codice.get("tipo") or "").strip().lower()
            mot = str(codice.get("motivazione") or "").strip()
            if (
                orig in ("integrato_da_subjective", "integrato_da_s", "reintegrato_da_s")
                and tipo in ("", "attuale", "corrente")
                and (mot or len(cond) >= 12)
            ):
                return False
            # P2 catalogo / apr_atom: condizione EN corta non è stub se regola nota o citazione
            rname = str(codice.get("baseline_rule_name") or "").strip()
            if rname and not rname.startswith("anamnesi_patologica:"):
                if tipo in ("pregresso", "baseline", "anamnesi", "p2") or codice.get(
                    "citazione_anamnesi"
                ):
                    return False
            return True
    except Exception:
        pass
    return False


def drop_codici_righe_spazzatura(codici: Any) -> Any:
    """Rimuove righe vuote / header anamnesi come condizione con codice N/D."""
    if not isinstance(codici, list):
        return codici
    return [c for c in codici if isinstance(c, dict) and not is_codice_riga_spazzatura(c)]


def drop_codici_mapping_anatomia_assurdo(codici: Any, soap: Any = None) -> Any:
    """Proxy: drop mapping anatomia↔codice clinicamente incoerenti (GI/gyn su MSK).

    Se ``soap`` è passato, applica anche riparazione/drop P1 tossici (EMPTY/stub/mismatch sede).
    """
    try:
        from core.codici_mapping_anatomia import (
            drop_codici_mapping_anatomia_assurdo as _drop,
            ripara_o_drop_p1_tossici,
        )

        out = _drop(codici)
        if soap is not None:
            out = ripara_o_drop_p1_tossici(out, soap)
        return out
    except Exception:
        return codici
