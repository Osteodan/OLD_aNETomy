# -*- coding: utf-8 -*-
"""
Blocco di contesto «storico» per i prompt Gemini: riassume SOAP precedenti del paziente
senza reinviare tutti i transcript (troppo lunghi), così il modello non tratta ogni seduta come isolata.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple


def _estratti_soap_compatti(soap: Any) -> Tuple[str, str]:
    """Ritorna (snippet_storia, elenco_problemi_breve)."""
    if isinstance(soap, str):
        try:
            soap = json.loads(soap)
        except (json.JSONDecodeError, TypeError):
            return "", ""
    if not isinstance(soap, dict):
        return "", ""
    sub = soap.get("subjective") or {}
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except (json.JSONDecodeError, TypeError):
            sub = {}
    st = ""
    if isinstance(sub, dict):
        sc = sub.get("storia_clinica")
        if isinstance(sc, str) and sc.strip():
            st = sc.strip()
        elif isinstance(sc, list):
            st = "\n".join(str(x) for x in sc if x)[:2000]
    st = re.sub(r"\s+", " ", st)[:900]
    ass = soap.get("assessment") or {}
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except (json.JSONDecodeError, TypeError):
            ass = {}
    probs = ""
    if isinstance(ass, dict):
        pc = ass.get("problemi_clinici")
        if isinstance(pc, list):
            pezzi: List[str] = []
            for p in pc[:8]:
                if isinstance(p, dict):
                    d = str(p.get("descrizione") or "").strip()
                    tp = str(p.get("tipo") or "").strip()
                    if d:
                        pezzi.append(f"{d}" + (f" ({tp})" if tp else ""))
            probs = "; ".join(pezzi)[:600]
    return st, probs


def formatta_blocco_cronologia_soap_pregresso(
    db,
    paziente_id: str,
    colloquio_id_corrente: Optional[Any] = None,
    limit: int = 5,
    max_total_chars: int = 11000,
) -> str:
    """
    Ultime `limit` analisi SOAP **di colloqui diversi da quello corrente** (se noto).
    Sintesi per il prompt — non sostituisce CORE ANAMNESI / anamnesi_persistente.
    """
    if not db or not paziente_id:
        return ""
    pid = str(paziente_id).strip()
    if not pid:
        return ""

    rows: List[tuple] = []
    data_corrente = None
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            if colloquio_id_corrente is not None and str(colloquio_id_corrente).strip() != "":
                cur.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id_corrente,),
                )
                rc = cur.fetchone()
                data_corrente = rc[0] if rc and rc[0] else None
            if colloquio_id_corrente is not None and str(colloquio_id_corrente).strip() != "":
                if data_corrente:
                    cur.execute(
                        """
                        SELECT a.data_analisi, a.analisi_soap
                        FROM analisi a
                        JOIN colloqui c ON c.id = a.colloquio_id
                        WHERE a.paziente_id = ? AND a.colloquio_id != ?
                          AND c.data_colloquio < ?
                        ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                        LIMIT ?
                        """,
                        (pid, colloquio_id_corrente, data_corrente, int(limit)),
                    )
                else:
                    cur.execute(
                        """
                        SELECT data_analisi, analisi_soap
                        FROM analisi
                        WHERE paziente_id = ? AND colloquio_id != ?
                        ORDER BY data_analisi DESC, id DESC
                        LIMIT ?
                        """,
                        (pid, colloquio_id_corrente, int(limit)),
                    )
            else:
                cur.execute(
                    """
                    SELECT data_analisi, analisi_soap
                    FROM analisi
                    WHERE paziente_id = ?
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT ?
                    """,
                    (pid, int(limit)),
                )
            rows = cur.fetchall()
    except Exception:
        return ""

    if not rows:
        return ""

    chunks: List[str] = []
    total = 0
    for data_an, blob in rows:
        soap_raw = blob
        if isinstance(soap_raw, str):
            try:
                soap = json.loads(soap_raw)
            except (json.JSONDecodeError, TypeError):
                soap = {}
        else:
            soap = soap_raw if isinstance(soap_raw, dict) else {}
        storia, probs = _estratti_soap_compatti(soap)
        data_s = str(data_an or "")[:16]
        piece = []
        if data_s:
            piece.append(f"**Data analisi:** {data_s}")
        if storia:
            piece.append(f"**Storia (estratto):** {storia}")
        if probs:
            piece.append(f"**Problemi (assessment):** {probs}")
        block = "\n".join(piece)
        if len(block) < 30:
            continue
        chunks.append(block)
        total += len(block)
        if total >= max_total_chars:
            break

    if not chunks:
        return ""

    body = "\n\n---\n\n".join(chunks)
    return (
        "**═══════════════════════════════════════════════════════════════════════════════════**\n"
        "**CRONOLOGIA SOAP PRECEDENTI (database — sintesi per continuità)**\n"
        "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        "Le sezioni seguenti sono **estratti** delle analisi SOAP già salvate per questo paziente "
        "(sedute precedenti). Servono a **non perdere** contesto nosografico e problemi già noti. "
        "Per **nuovo motivo / rientro / riattivazione**: usa la storia come **APR stabile** e "
        "archivia il filone precedente in storia_clinica (Motivazioni percorso); "
        "**non** riversare i sintomi attuali della seduta N-1 nel lead S di oggi. "
        "Integra con quanto emerge dal **colloquio odierno**. Non contraddire dati qui riportati "
        "salvo correzione esplicita nel nuovo colloquio.\n\n"
        f"{body}\n\n"
        "**Fine cronologia SOAP.**\n\n"
    )
