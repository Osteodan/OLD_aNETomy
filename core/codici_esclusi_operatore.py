# -*- coding: utf-8 -*-
"""
Esclusioni codici decise dall'operatore (eliminazione manuale in pagina Codici).

Evita che pipeline automatiche (Core Anamnesi, carry-forward, re-analisi) reintroducano
voci che l'operatore ha rimosso esplicitamente.

Se la condizione è di nuovo documentata in **S/O** e si usa **Ricalcola da S**, l'esclusione
viene revocata automaticamente (caso eliminazione accidentale).
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, List, Optional, Set

try:
    from core.codici_baseline_carry import stems_presenti_in_lista
except Exception:
    stems_presenti_in_lista = None  # type: ignore


def ensure_esclusioni_table(db) -> None:
    try:
        with db.get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS paziente_codici_esclusi (
                    paziente_id TEXT NOT NULL,
                    stem TEXT NOT NULL,
                    condizione TEXT,
                    codice TEXT,
                    PRIMARY KEY (paziente_id, stem)
                )
                """
            )
            conn.commit()
    except Exception:
        pass


def _stem_legacy_blob(row: Dict[str, Any]) -> Optional[str]:
    cond = str(row.get("condizione") or row.get("condition") or "").lower().strip()
    code = str(
        row.get("codice_icd11") or row.get("codice_icf") or row.get("codice") or ""
    ).strip()
    blob = re.sub(r"[^a-z0-9]+", " ", cond).strip()
    return blob or code or None


def _stem_codice_row(row: Dict[str, Any]) -> Optional[str]:
    """Stem canonico per blacklist (allineato a timeline/dedup quando possibile)."""
    try:
        from core.codici_stem import normalizza_stem_codice_clinico

        st = normalizza_stem_codice_clinico(row)
        if st:
            return st
    except Exception:
        pass
    return _stem_legacy_blob(row)


def _stem_regola_baseline(rule_name: str) -> Optional[str]:
    r = str(rule_name or "").strip()
    return f"rule:{r}" if r else None


def _rule_name_da_row(row: Dict[str, Any]) -> Optional[str]:
    if not isinstance(row, dict):
        return None
    rname = str(row.get("baseline_rule_name") or "").strip()
    if rname:
        return rname
    try:
        from core.codici_anamnesi_baseline import _regola_per_codice_baseline

        rule = _regola_per_codice_baseline(row)
        if rule:
            rn = str(rule.get("name") or "").strip()
            return rn or None
    except Exception:
        pass
    return None


def _stems_row_per_match(row: Dict[str, Any]) -> Set[str]:
    """Tutti gli stem equivalenti (legacy DB + normalizzato + regola baseline) per match robusto."""
    out: Set[str] = set()
    leg = _stem_legacy_blob(row)
    if leg:
        out.add(leg)
    canon = _stem_codice_row(row)
    if canon:
        out.add(canon)
    rname = _rule_name_da_row(row)
    if rname:
        st_rule = _stem_regola_baseline(rname)
        if st_rule:
            out.add(st_rule)
    return out


def _norm_paziente_id(paziente_id: str) -> str:
    try:
        from core.anagrafica_access_codici import norm_codice_paziente

        return norm_codice_paziente(paziente_id)
    except Exception:
        return str(paziente_id or "").strip()


def stems_esclusi_operatore(db, paziente_id: str) -> Set[str]:
    if not db or not (paziente_id or "").strip():
        return set()
    ensure_esclusioni_table(db)
    pid = _norm_paziente_id(paziente_id)
    out: Set[str] = set()
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT stem FROM paziente_codici_esclusi WHERE paziente_id = ?",
                (pid,),
            )
            for (st,) in cur.fetchall():
                if st:
                    out.add(str(st))
    except Exception:
        pass
    return out


def row_e_escluso(row: Dict[str, Any], esclusi: Set[str]) -> bool:
    if not esclusi or not isinstance(row, dict):
        return False
    return bool(_stems_row_per_match(row) & esclusi)


def filtra_codici_esclusi_operatore(
    db, paziente_id: str, codici: Optional[List[Dict[str, Any]]]
) -> List[Dict[str, Any]]:
    if not isinstance(codici, list):
        return codici if isinstance(codici, list) else []
    esclusi = stems_esclusi_operatore(db, paziente_id)
    if not esclusi:
        return codici
    out: List[Dict[str, Any]] = []
    for c in codici:
        if not isinstance(c, dict):
            continue
        if not row_e_escluso(c, esclusi):
            out.append(c)
            continue
        # Non cancellare voci confermate / riportate da seduta N-1 (blacklist anti-reintro
        # di *nuove* proposte; non deve spezzare la memoria dei motivi già confermati).
        if c.get("confermato_umano") or str(c.get("stato_pipeline") or "").strip().lower() == (
            "confermato_umano"
        ):
            out.append(c)
            continue
        if c.get("ripreso_da_seduta_precedente") or c.get(
            "ripreso_da_rianalisi_stesso_colloquio"
        ):
            out.append(c)
            continue
        if str(c.get("origine_continuita") or "").strip().lower() in (
            "seduta_precedente",
            "baseline_storico",
            "rianalisi",
        ):
            out.append(c)
            continue
        # skip escluso
    return out


def _revoca_stems(db, paziente_id: str, stems: Set[str]) -> int:
    if not db or not stems:
        return 0
    ensure_esclusioni_table(db)
    pid = _norm_paziente_id(paziente_id)
    if not pid:
        return 0
    revoked = 0
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            for st in stems:
                if not st:
                    continue
                cur.execute(
                    "DELETE FROM paziente_codici_esclusi WHERE paziente_id = ? AND stem = ?",
                    (pid, st),
                )
                revoked += cur.rowcount
            conn.commit()
    except Exception:
        return 0
    return revoked


def revoca_esclusioni_con_evidenza_soap(
    db,
    paziente_id: str,
    soap: Any,
    codici: Optional[List[Dict[str, Any]]],
) -> int:
    """
    Rimuove blacklist per voci di nuovo documentate in S/O (tipico: eliminazione accidentale).

    Chiamare **prima** di ``filtra_codici_esclusi_operatore`` durante Ricalcola da S / pipeline.
    """
    if not db or not (paziente_id or "").strip() or not isinstance(soap, dict):
        return 0
    esclusi = stems_esclusi_operatore(db, paziente_id)
    if not esclusi:
        return 0

    try:
        from core.codici_sync_soap_s_o import voce_ha_evidenza_in_soap_s_o
    except Exception:
        return 0

    to_revoke: Set[str] = set()

    for row in codici or []:
        if not isinstance(row, dict):
            continue
        if not voce_ha_evidenza_in_soap_s_o(soap, row):
            continue
        to_revoke |= _stems_row_per_match(row) & esclusi

    try:
        pid = _norm_paziente_id(paziente_id)
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT stem, condizione, codice FROM paziente_codici_esclusi WHERE paziente_id = ?",
                (pid,),
            )
            rows_db = cur.fetchall()
    except Exception:
        rows_db = []

    for st, cond, code in rows_db:
        if not st or st in to_revoke:
            continue
        mock = {
            "condizione": cond or "",
            "codice_icd11": code or "",
            "descrizione_codice": cond or "",
            "fonte_codifica": "baseline_master",
        }
        if voce_ha_evidenza_in_soap_s_o(soap, mock):
            to_revoke.add(str(st))

    try:
        from core.codici_anamnesi_baseline import (
            _row_from_rule,
            _regole_che_matchano_storia,
            anamnesi_baseline_testo_da_soap,
        )

        storia = anamnesi_baseline_testo_da_soap(soap)
        if storia.strip():
            for rule, frase in _regole_che_matchano_storia(storia):
                row = _row_from_rule(rule, frase, primo_contatto=False)
                to_revoke |= _stems_row_per_match(row) & esclusi
                rname = str(rule.get("name") or "").strip()
                st_rule = _stem_regola_baseline(rname)
                if st_rule and st_rule in esclusi:
                    to_revoke.add(st_rule)
    except Exception:
        pass

    return _revoca_stems(db, paziente_id, to_revoke)


def registra_codici_rimossi_da_operatore(
    db,
    paziente_id: str,
    codici_prima: Optional[List[Dict[str, Any]]],
    codici_dopo: Optional[List[Dict[str, Any]]],
) -> None:
    """Registra gli stem presenti in ``codici_prima`` ma assenti in ``codici_dopo``."""
    if not db or not (paziente_id or "").strip():
        return
    if not isinstance(codici_prima, list):
        return
    if not isinstance(codici_dopo, list):
        codici_dopo = []
    ensure_esclusioni_table(db)
    pid = _norm_paziente_id(paziente_id)
    if not pid:
        return

    if stems_presenti_in_lista:
        stems_dopo = stems_presenti_in_lista(codici_dopo, _stem_codice_row)
    else:
        stems_dopo: Set[str] = set()
    for c in codici_dopo:
        if isinstance(c, dict):
            stems_dopo |= _stems_row_per_match(c)

    try:
        with db.get_connection() as conn:
            for row in codici_prima:
                if not isinstance(row, dict):
                    continue
                stems = _stems_row_per_match(row)
                if not stems or stems & stems_dopo:
                    continue
                cond = str(row.get("condizione") or row.get("condition") or "")[:240]
                code = str(
                    row.get("codice_icd11")
                    or row.get("codice_icf")
                    or row.get("codice")
                    or ""
                )[:64]
                for st in stems:
                    if not st:
                        continue
                    conn.execute(
                        """
                        INSERT INTO paziente_codici_esclusi
                            (paziente_id, stem, condizione, codice)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(paziente_id, stem) DO UPDATE SET
                            condizione = excluded.condizione,
                            codice = excluded.codice
                        """,
                        (pid, st, cond, code),
                    )
            conn.commit()
    except Exception:
        pass
