# -*- coding: utf-8 -*-
"""
Pool longitudinale del percorso clinico del paziente (S + allineamento con A).

Unisce ``descrizione_sintomi``, problemi clinici / categorizzazione e Step 1
di tutte le sedute precedenti, non solo N-1. Usato per distinguere persistenza
vs novità in ``descrizione_sintomi`` evolutiva.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

_STEP1_SINTOMI_KEYS = (
    "sintomi_attuali",
    "sintomi_invariati_rispetto_baseline",
    "evoluzione_rispetto_seduta_precedente",
    "storia_recente_problema_attuale",
)


def _split_motivo_lines(blob: str) -> List[str]:
    out: List[str] = []
    text = re.sub(r"\s+", " ", str(blob or "").strip())
    if not text:
        return out
    for chunk in re.split(r"(?<=[.!?])\s+|\n+", text):
        s = chunk.strip().lstrip("-•* ").strip()
        if len(s) >= 8:
            out.append(s)
    if not out and len(text) >= 8:
        out.append(text)
    return out


def _dedupe_righe(lines: List[str], *, max_items: int = 80) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" ,;.")
        if len(s) < 8:
            continue
        k = s.lower()[:140]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= max_items:
            break
    return out


def motivo_da_soap(soap: Optional[Dict[str, Any]]) -> str:
    if not isinstance(soap, dict):
        return ""
    sub = soap.get("subjective") or {}
    if isinstance(sub, dict):
        return str(sub.get("descrizione_sintomi") or "").strip()
    return ""


def righe_problemi_da_soap(soap: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(soap, dict):
        return []
    out: List[str] = []
    ass = soap.get("assessment") or {}
    if not isinstance(ass, dict):
        return out
    for p in ass.get("problemi_clinici") or []:
        if not isinstance(p, dict):
            continue
        if str(p.get("tipo") or "attuale").strip().lower() == "pregresso":
            continue
        d = str(p.get("descrizione") or "").strip()
        if d:
            out.append(d)
    cat = ass.get("categorizzazione_sintomi") or {}
    if isinstance(cat, dict):
        for key in ("persistenti", "nuovi", "risolti"):
            for line in cat.get(key) or []:
                s = str(line or "").strip()
                if s:
                    out.append(s)
    return out


def righe_sintomi_da_step1(step1: Optional[Dict[str, Any]]) -> List[str]:
    if not isinstance(step1, dict):
        return []
    estr = step1.get("estratto_strutturato") or {}
    if not isinstance(estr, dict):
        return []
    out: List[str] = []
    for key in _STEP1_SINTOMI_KEYS:
        for raw in estr.get(key) or []:
            s = str(raw or "").strip()
            if s:
                out.append(s)
    for raw in step1.get("_motivo_baseline_percorso") or []:
        s = str(raw or "").strip()
        if s:
            out.append(s)
    sr = str(step1.get("_soap_sintomi_riferiti") or "").strip()
    if sr:
        out.extend(_split_motivo_lines(sr))
    return out


def accumula_righe_percorso_storico(
    *,
    motivo_immediato: str = "",
    soap_list: Optional[List[Dict[str, Any]]] = None,
    step1_list: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """Righe distinte del percorso (priorità al testo N-1, poi sedute anteriori)."""
    raw: List[str] = []
    if motivo_immediato.strip():
        raw.extend(_split_motivo_lines(motivo_immediato))
    for soap in soap_list or []:
        if not isinstance(soap, dict):
            continue
        m = motivo_da_soap(soap)
        if m:
            raw.extend(_split_motivo_lines(m))
        raw.extend(righe_problemi_da_soap(soap))
    for step1 in step1_list or []:
        raw.extend(righe_sintomi_da_step1(step1))
    return _dedupe_righe(raw)


def blob_percorso_da_righe(righe: List[str], *, max_chars: int = 14000) -> str:
    if not righe:
        return ""
    return " ".join(righe)[:max_chars]


def _with_conn(db: Any):
    if hasattr(db, "get_connection"):
        return db.get_connection()
    return db


def _fetch_storico_colloqui_conn(
    conn: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
    *,
    limit: int = 25,
) -> List[tuple]:
    excl = colloquio_id_escluso if colloquio_id_escluso is not None else -1
    return conn.execute(
        """
        SELECT a.analisi_soap, c.step1_clinical_extract_json
        FROM colloqui c
        LEFT JOIN analisi a ON a.colloquio_id = c.id
        WHERE c.paziente_id = ? AND c.id != ?
        ORDER BY c.data_colloquio DESC, c.id DESC, a.id DESC
        LIMIT ?
        """,
        (str(paziente_id), excl, limit * 3),
    ).fetchall()


def _parse_storico_rows(
    rows: List[tuple], *, limit: int = 25
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    soap_list: List[Dict[str, Any]] = []
    step1_list: List[Dict[str, Any]] = []
    seen_soap: set[str] = set()
    seen_step1: set[str] = set()
    for raw_soap, raw_step1 in rows or []:
        if len(soap_list) >= limit and len(step1_list) >= limit:
            break
        step1: Optional[Dict[str, Any]] = None
        if raw_step1:
            try:
                step1 = json.loads(raw_step1) if isinstance(raw_step1, str) else raw_step1
            except Exception:
                step1 = None
        soap: Optional[Dict[str, Any]] = None
        if raw_soap:
            try:
                soap = json.loads(raw_soap) if isinstance(raw_soap, str) else raw_soap
            except Exception:
                soap = None
        if isinstance(soap, dict):
            sig = motivo_da_soap(soap)[:100].lower()
            if sig and sig in seen_soap:
                soap = None
            elif sig:
                seen_soap.add(sig)
                soap_list.append(soap)
        if isinstance(step1, dict):
            sig = str(step1.get("narrativa_clinica_estratta") or "")[:100].lower()
            if sig and sig in seen_step1:
                step1 = None
            elif sig:
                seen_step1.add(sig)
                step1_list.append(step1)
            elif not sig:
                step1_list.append(step1)
    return soap_list[:limit], step1_list[:limit]


def load_percorso_storico_s(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any = None,
    *,
    analisi_model: Any = None,
    limit: int = 25,
) -> Dict[str, Any]:
    """
    Carica il percorso clinico sintetico per S.

    Ritorna ``motivo_immediato`` (N-1), ``motivo_percorso`` (blob storico),
    ``righe_percorso`` (lista per matching fine-grained).
    """
    from core.storia_clinica_baseline import load_previous_soap_context

    prev_ctx = load_previous_soap_context(db, paziente_id, colloquio_id_escluso)
    motivo_immediato = str(prev_ctx.get("motivo") or "").strip()

    soap_list: List[Dict[str, Any]] = []
    step1_list: List[Dict[str, Any]] = []

    if analisi_model is not None and hasattr(analisi_model, "_fetch_analisi_recenti_soap_codici"):
        rows = analisi_model._fetch_analisi_recenti_soap_codici(
            paziente_id, colloquio_id_escluso, limit=limit
        )
        for row in rows or []:
            raw_soap = row.get("analisi_soap")
            if raw_soap:
                try:
                    soap = json.loads(raw_soap) if isinstance(raw_soap, str) else raw_soap
                except Exception:
                    soap = None
                if isinstance(soap, dict):
                    soap_list.append(soap)

    if db is not None and paziente_id:
        try:
            conn_cm = _with_conn(db)
            if hasattr(conn_cm, "__enter__"):
                with conn_cm as conn:
                    db_rows = _fetch_storico_colloqui_conn(
                        conn, paziente_id, colloquio_id_escluso, limit=limit
                    )
            else:
                db_rows = _fetch_storico_colloqui_conn(
                    conn_cm, paziente_id, colloquio_id_escluso, limit=limit
                )
            s_extra, t_extra = _parse_storico_rows(db_rows, limit=limit)
            if not soap_list:
                soap_list = s_extra
            else:
                seen = {blob_percorso_da_righe([motivo_da_soap(s)])[:80] for s in soap_list}
                for s in s_extra:
                    sig = blob_percorso_da_righe([motivo_da_soap(s)])[:80]
                    if sig and sig not in seen:
                        soap_list.append(s)
                        seen.add(sig)
            step1_list = t_extra
        except Exception:
            pass

    righe = accumula_righe_percorso_storico(
        motivo_immediato=motivo_immediato,
        soap_list=soap_list,
        step1_list=step1_list,
    )
    return {
        "motivo_immediato": motivo_immediato,
        "motivo_percorso": blob_percorso_da_righe(righe),
        "righe_percorso": righe,
        "periodo": str(prev_ctx.get("periodo") or "").strip(),
        "storia": str(prev_ctx.get("storia") or "").strip(),
    }


def annota_step1_percorso_storico(
    step1_parsed: Optional[Dict[str, Any]],
    percorso: Optional[Dict[str, Any]],
) -> None:
    """Annota metadati longitudinali su Step 1 / work dict (in-place)."""
    if not isinstance(step1_parsed, dict) or not isinstance(percorso, dict):
        return
    imm = str(percorso.get("motivo_immediato") or "").strip()
    if imm:
        step1_parsed.setdefault("_motivo_seduta_precedente_archivio", imm)
    blob = str(percorso.get("motivo_percorso") or "").strip()
    if blob:
        step1_parsed["_motivo_percorso_storico"] = blob
    righe = percorso.get("righe_percorso")
    if isinstance(righe, list) and righe:
        step1_parsed["_righe_percorso_storico"] = righe[:80]
    periodo = str(percorso.get("periodo") or "").strip()
    if periodo:
        step1_parsed.setdefault("_periodo_seduta_precedente", periodo)


def ensure_percorso_storico_su_step1(
    step1_parsed: Optional[Dict[str, Any]],
    db: Any,
    paziente_id: Any,
    colloquio_id_escluso: Any = None,
    *,
    analisi_model: Any = None,
    force: bool = False,
) -> None:
    """Carica e annota il pool longitudinale S se mancante (sedute evolutive)."""
    if not isinstance(step1_parsed, dict) or db is None or not paziente_id:
        return
    if not force and step1_parsed.get("_motivo_percorso_storico"):
        return
    try:
        from core.step1_longitudinale import is_seduta_evolutiva
    except Exception:
        is_seduta_evolutiva = lambda sp: False  # type: ignore
    if not is_seduta_evolutiva(step1_parsed):
        return
    percorso = load_percorso_storico_s(
        db,
        str(paziente_id),
        colloquio_id_escluso,
        analisi_model=analisi_model,
    )
    annota_step1_percorso_storico(step1_parsed, percorso)


def motivo_percorso_da_step1(step1_parsed: Optional[Dict[str, Any]], motivo_n1: str = "") -> str:
    """Blob effettivo per matching persistenza (storico completo, fallback N-1)."""
    if isinstance(step1_parsed, dict):
        storico = str(step1_parsed.get("_motivo_percorso_storico") or "").strip()
        if storico:
            return storico
    return str(motivo_n1 or "").strip()


def filone_coperto_da_percorso(
    line: str,
    motivo_blob: str,
    *,
    righe_percorso: Optional[List[str]] = None,
) -> bool:
    """True se il sintomo compare già nel percorso clinico (non solo N-1)."""
    s = str(line or "").strip()
    blob = str(motivo_blob or "").strip()
    if not s or not blob:
        return False

    if _testo_copre_sintomo(s, blob):
        return True

    targets = list(righe_percorso or []) or _split_motivo_lines(blob)
    for target in targets:
        if _testo_copre_sintomo(s, target):
            return True

    try:
        from core.problemi_clinici_longitudinale import (
            _estrai_regione,
            _sim_jaccard,
            _stems_anatomici,
            _tokenize,
        )

        reg = _estrai_regione(s)
        tok = _tokenize(s)
        if reg and reg in blob.lower():
            return True
        for target in targets:
            reg_t = _estrai_regione(target)
            if reg and reg_t and reg == reg_t:
                return True
            if _sim_jaccard(tok, _tokenize(target)) >= 0.28:
                return True
            stems_c = _stems_anatomici(s)
            stems_t = _stems_anatomici(target)
            if stems_c and stems_t and (stems_c & stems_t):
                return True
    except Exception:
        pass
    return False


def _token_significativi_locali(text: str) -> List[str]:
    low = str(text or "").lower()
    return [t for t in re.findall(r"[a-zàèéìòù]{4,}", low) if len(t) >= 4]


def _near_dup_locali(a: str, b: str) -> bool:
    ka = re.sub(r"\s+", " ", str(a or "").strip().lower())
    kb = re.sub(r"\s+", " ", str(b or "").strip().lower())
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    if len(ka) > 14 and (ka in kb or kb in ka):
        return True
    return False


def _testo_copre_sintomo(line: str, target: str) -> bool:
    """Overlap testuale line ↔ target (stessa logica di S-EVOL-12)."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).lower()
    prev = re.sub(r"\s+", " ", str(target or "").strip()).lower()
    if not s or not prev:
        return False
    if s == prev or s in prev or prev in s:
        return True
    if _near_dup_locali(s, prev):
        return True
    for frase in _split_motivo_lines(target):
        if _near_dup_locali(s, frase):
            return True
    toks = _token_significativi_locali(s)
    if toks:
        prev_toks = set(_token_significativi_locali(prev))
        hit = sum(1 for t in toks if t in prev_toks)
        if hit >= max(2, int(len(toks) * 0.55)):
            return True
    if re.search(r"(?i)\b(mastic|cibi duri|atm|mandibol|articolazione temporo)\b", s):
        if re.search(r"(?i)\b(mastic|cibi duri|atm|mandibol|articolazione temporo)\b", prev):
            return True
    return False
