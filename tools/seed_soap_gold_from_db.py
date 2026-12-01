# -*- coding: utf-8 -*-
"""Seed testdata/soap_gold da data/anetomy_database.db (no-op se assente).

Preferisce colloqui 465 (paz 188) e 466 (paz 194) + altri grezzo≥500.
Non sovrascrive status gold_ready. Bozze marcate draft_needs_clinician.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "anetomy_database.db"
OUT = ROOT / "testdata" / "soap_gold"

# Preferenza leggera: 188/194 se presenti, ma NON forzare solo quelli —
# il seed completa con altri colloqui grezzo≥500 (pattern clinici diversi).
PREFERRED_COLLOQUIO_IDS = (188, 194)
MAX_SEED = 8


def _find_grezzo_columns(conn: sqlite3.Connection):
    tables = [
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
    ]
    return tables


def _fetch_candidates(conn: sqlite3.Connection):
    """Best-effort: cerca tabelle colloqui con testo grezzo."""
    tables = _find_grezzo_columns(conn)
    rows = []
    # Heuristic common schema
    for table in tables:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        colset = {c.lower() for c in cols}
        text_col = None
        for cand in (
            "testo_colloquio_grezzo",
            "trascrizione_grezza",
            "testo_colloquio",
            "trascrizione",
            "grezzo",
        ):
            if cand in colset:
                text_col = next(c for c in cols if c.lower() == cand)
                break
        if not text_col:
            continue
        id_col = None
        for cand in ("id", "colloquio_id", "seduta_id"):
            if cand in colset:
                id_col = next(c for c in cols if c.lower() == cand)
                break
        paz_col = None
        for cand in ("paziente_id", "id_paziente"):
            if cand in colset:
                paz_col = next(c for c in cols if c.lower() == cand)
                break
        if not id_col:
            continue
        q = f"SELECT {id_col}"
        if paz_col:
            q += f", {paz_col}"
        else:
            q += ", NULL"
        q += f", {text_col} FROM {table}"
        try:
            for r in conn.execute(q):
                cid, pid, text = r[0], r[1], r[2]
                if text and len(str(text)) >= 500:
                    rows.append(
                        {
                            "table": table,
                            "colloquio_id": cid,
                            "paziente_id": pid,
                            "grezzo": str(text),
                        }
                    )
        except sqlite3.Error:
            continue
    return rows


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    if not DB.is_file():
        print(f"DB assente: {DB} — seed saltato (restano bozze sintetiche).")
        return 0

    conn = sqlite3.connect(str(DB))
    try:
        rows = _fetch_candidates(conn)
    finally:
        conn.close()

    if not rows:
        print("Nessun grezzo≥500 trovato nello schema — seed saltato.")
        return 0

    def _norm_id(v):
        if v is None:
            return None
        s = str(v).strip()
        if s.isdigit():
            return int(s)
        return s

    # Preferisci righe dalla tabella colloqui
    colloqui_rows = [r for r in rows if r.get("table") == "colloqui"]
    pool = colloqui_rows or rows
    by_colloquio = {_norm_id(r["colloquio_id"]): r for r in pool if r.get("colloquio_id") is not None}

    selected = []
    for cid in PREFERRED_COLLOQUIO_IDS:
        hit = by_colloquio.get(_norm_id(cid))
        if hit and hit not in selected:
            selected.append(hit)

    # + altri grezzo≥500 (diversità: salta stessi paziente_id se già coperto)
    seen_paz = {str(r.get("paziente_id") or "") for r in selected}
    for r in pool:
        if len(selected) >= MAX_SEED:
            break
        if r in selected:
            continue
        pid = str(r.get("paziente_id") or "")
        if pid and pid in seen_paz and len(selected) >= 3:
            # preferisci pazienti nuovi dopo i first preferred
            continue
        selected.append(r)
        if pid:
            seen_paz.add(pid)
    # fill residuo se ancora sotto MAX_SEED
    for r in pool:
        if len(selected) >= MAX_SEED:
            break
        if r not in selected:
            selected.append(r)

    # analisi_id opzionale (es. 465 per colloquio 188)
    analisi_by_colloquio = {}
    try:
        conn2 = sqlite3.connect(str(DB))
        for aid, cid in conn2.execute(
            "SELECT id, colloquio_id FROM analisi WHERE colloquio_id IS NOT NULL"
        ):
            analisi_by_colloquio[_norm_id(cid)] = aid
        conn2.close()
    except sqlite3.Error:
        pass

    for r in selected[:MAX_SEED]:
        cid = r["colloquio_id"]
        pid = r["paziente_id"]
        analisi_id = analisi_by_colloquio.get(_norm_id(cid))
        path = OUT / f"db_{pid}_{cid}.json"
        if path.is_file():
            existing = json.loads(path.read_text(encoding="utf-8"))
            if existing.get("status") == "gold_ready":
                print(f"skip gold_ready {path.name}")
                continue
        payload = {
            "id": f"db_{pid}_{cid}",
            "status": "draft_needs_clinician",
            "refs": {
                "paziente_id": pid,
                "colloquio_id": cid,
                "analisi_id": analisi_id,
            },
            "grezzo": r["grezzo"][:50000],
            "expected_domains": [],
            "gold_s": {
                "descrizione_sintomi": "",
                "storia_clinica": "",
            },
            "notes": (
                "Seed automatico da DB — bozza draft_needs_clinician "
                "(NON gold firmato). Richiede review clinico + expected_domains."
            ),
        }
        # fill expected_domains from inventory
        try:
            sys.path.insert(0, str(ROOT))
            from core.s_clinical_inventory import inventario_domini_sintomatici
            from core.soap_strangler.anatomy import anatomy_refs_from_inventory_domains

            doms = inventario_domini_sintomatici(r["grezzo"]) or set()
            payload["expected_domains"] = anatomy_refs_from_inventory_domains(doms)
            from core.soap_strangler.pipeline import run_strangler_pipeline

            out = run_strangler_pipeline(r["grezzo"], grezzo_ref=payload["id"])
            draft = (out.get("soap_draft") or {}).get("subjective") or {}
            payload["gold_s"]["descrizione_sintomi"] = str(
                draft.get("descrizione_sintomi") or ""
            )
            payload["gold_s"]["storia_clinica"] = str(draft.get("storia_clinica") or "")
        except Exception as exc:  # noqa: BLE001
            payload["notes"] += f" | extract err: {exc}"

        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"wrote {path.name} analisi={analisi_id} domains={payload['expected_domains']}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
