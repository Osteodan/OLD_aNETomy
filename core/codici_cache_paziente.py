# -*- coding: utf-8 -*-
"""
Cache longitudinale codici ICD/ICF per paziente: stessa etichetta clinica → stesso codice usato in precedenza.

Tabella: `paziente_codici_preferiti` (paziente_id, chiave_norm, codice, famiglia).
La chiave deriva da `condizione` / `motivazione` normalizzata (non dall’embedding).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


def _norm_chiave_codice(row: Dict[str, Any]) -> str:
    blob = " ".join(
        str(row.get(k) or "")
        for k in ("condizione", "motivazione", "descrizione_codice")
    )
    s = re.sub(r"\s+", " ", (blob or "").lower().strip())
    # Noise che fa divergere la stessa entità clinica tra sedute (cache stabile)
    s = re.sub(
        r"\b(?:pregresso|attuale|cronico|cronica|baseline|acuto|acuta|"
        r"storia\s+di|quadro\s+di|sindrome\s+da|disturbo\s+di|"
        r"problema\s+di|rilievo\s+per|codice\s+per)\b",
        " ",
        s,
        flags=re.I,
    )
    s = re.sub(r"[^\w\sàèéìòù]", " ", s, flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:220] if s else ""


def _stem_codice(row: Dict[str, Any]) -> str:
    return str(
        row.get("codice_icd11")
        or row.get("codice_icf")
        or row.get("codice_osics")
        or row.get("codice")
        or ""
    ).strip()


def _famiglia(row: Dict[str, Any]) -> str:
    s = _stem_codice(row)
    if len(s) >= 2 and s[0].isalpha() and s[0].islower() and s[1].isdigit():
        return "ICF"
    return "ICD11"


def ensure_codici_cache_table(db) -> None:
    try:
        with db.get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS paziente_codici_preferiti (
                    paziente_id TEXT NOT NULL,
                    chiave_norm TEXT NOT NULL,
                    codice TEXT NOT NULL,
                    famiglia TEXT NOT NULL DEFAULT 'ICD11',
                    PRIMARY KEY (paziente_id, chiave_norm)
                )
                """
            )
            conn.commit()
    except Exception:
        pass


def aggiorna_cache_dopo_salvataggio(db, paziente_id: str, codici: Any) -> None:
    """UPSERT associazioni chiave → codice da analisi salvata."""
    try:
        from core.config import Config

        if not getattr(Config, "CODICI_CACHE_PAZIENTE_ENABLED", True):
            return
    except Exception:
        pass
    if not db or not paziente_id or not isinstance(codici, list):
        return
    ensure_codici_cache_table(db)
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        pid = norm_codice_paziente(paziente_id)
    except Exception:
        pid = str(paziente_id).strip()
    if not pid:
        return
    try:
        with db.get_connection() as conn:
            for row in codici:
                if not isinstance(row, dict):
                    continue
                ck = _norm_chiave_codice(row)
                if len(ck) < 12:
                    continue
                code = _stem_codice(row)
                if not code or len(code) < 2:
                    continue
                fam = _famiglia(row)
                conn.execute(
                    """
                    INSERT INTO paziente_codici_preferiti (paziente_id, chiave_norm, codice, famiglia)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(paziente_id, chiave_norm) DO NOTHING
                    """,
                    (pid, ck, code, fam),
                )
            conn.commit()
    except Exception:
        pass


def applica_cache_a_codici(db, paziente_id: str, codici: Any) -> Any:
    """Se la chiave è in cache e il codice proposto differisce, sostituisce con quello memorizzato."""
    try:
        from core.config import Config

        if not getattr(Config, "CODICI_CACHE_PAZIENTE_ENABLED", True):
            return codici
    except Exception:
        pass
    if not db or not paziente_id or not isinstance(codici, list):
        return codici
    ensure_codici_cache_table(db)
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        pid = norm_codice_paziente(paziente_id)
    except Exception:
        pid = str(paziente_id).strip()
    if not pid:
        return codici
    cache: Dict[str, Tuple[str, str]] = {}
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT chiave_norm, codice, famiglia FROM paziente_codici_preferiti WHERE paziente_id = ?",
                (pid,),
            )
            for k, c, f in cur.fetchall():
                if k and c:
                    cache[str(k)] = (str(c), str(f or "ICD11"))
    except Exception:
        return codici
    if not cache:
        return codici
    out: List[Dict[str, Any]] = []
    for row in codici:
        if not isinstance(row, dict):
            continue
        r = dict(row)
        ck = _norm_chiave_codice(r)
        if len(ck) < 12 or ck not in cache:
            out.append(r)
            continue
        pref, fam = cache[ck]
        curr = _stem_codice(r).upper().replace(" ", "")
        pref_n = pref.upper().replace(" ", "")
        if curr == pref_n:
            out.append(r)
            continue
        # Preferisci codice storico
        if fam == "ICF" or (pref_n and pref_n[0].isalpha() and pref_n[0].islower()):
            r["codice_icf"] = pref
            r["codice"] = pref
            if str(r.get("schema_codifica") or "").upper() != "ICD-11":
                r["schema_codifica"] = "ICF"
        else:
            r["codice_icd11"] = pref
            r["codice"] = pref
            if not str(r.get("schema_codifica") or "").strip():
                r["schema_codifica"] = "ICD-11"
        out.append(r)
    return out
