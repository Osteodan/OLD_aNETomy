# -*- coding: utf-8__
"""Ripara DS da note d'esame su analisi salvata (supporta DB main e Copia)."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Config
from core.ds_da_note_esame import integra_ds_da_note_esame_in_soap


def _load_master_df():
    try:
        import pandas as pd

        p = ROOT / "tabella_master_nodi_DEFINITIVA_backup.csv"
        if p.is_file():
            return pd.read_csv(p)
    except Exception:
        pass
    return None


def _soap_column(cur) -> str:
    cur.execute("PRAGMA table_info(analisi)")
    cols = {r[1] for r in cur.fetchall()}
    if "analisi_soap" in cols:
        return "analisi_soap"
    if "soap" in cols:
        return "soap"
    raise SystemExit("Colonna SOAP non trovata in analisi")


def repair_analisi(analisi_id: int, *, dry_run: bool = False, db_path: str | None = None) -> dict:
    db = db_path or Config.DB_PATH
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    soap_col = _soap_column(cur)
    cur.execute(f"SELECT id, {soap_col} FROM analisi WHERE id=?", (analisi_id,))
    row = cur.fetchone()
    if not row:
        conn.close()
        raise SystemExit(f"Analisi {analisi_id} non trovata in {db}")
    soap_raw = row[soap_col]
    soap = json.loads(soap_raw) if isinstance(soap_raw, str) else soap_raw
    if not isinstance(soap, dict):
        conn.close()
        raise SystemExit("SOAP non valida")
    obj_before = soap.get("objective") or {}
    ds_before = len(obj_before.get("disfunzioni_somatiche") or [])
    oxe = obj_before.get("osservazioni_esame") or []
    soap2 = integra_ds_da_note_esame_in_soap(soap, master_df=_load_master_df())
    obj_after = soap2.get("objective") or {}
    ds_after = len(obj_after.get("disfunzioni_somatiche") or [])
    report = {
        "analisi_id": analisi_id,
        "db": db,
        "oxe_lines": len(oxe) if isinstance(oxe, list) else 0,
        "ds_before": ds_before,
        "ds_after": ds_after,
        "dry_run": dry_run,
    }
    if not dry_run and ds_after != ds_before:
        cur.execute(
            f"UPDATE analisi SET {soap_col}=? WHERE id=?",
            (json.dumps(soap2, ensure_ascii=False), analisi_id),
        )
        conn.commit()
        report["saved"] = True
    else:
        report["saved"] = False
    conn.close()
    return report


def main():
    p = argparse.ArgumentParser(description="Ripara DS da note d'esame su analisi salvata")
    p.add_argument("analisi_id", type=int, nargs="?", help="ID analisi (es. 331)")
    p.add_argument("--paziente", help="ID paziente (es. P-E97CE6)")
    p.add_argument("--db", help="Percorso database (default: Config.DB_PATH)")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    db = args.db or Config.DB_PATH
    aid = args.analisi_id
    if not aid and args.paziente:
        conn = sqlite3.connect(db)
        cur = conn.cursor()
        cur.execute(
            "SELECT id FROM analisi WHERE paziente_id=? ORDER BY id DESC LIMIT 1",
            (args.paziente,),
        )
        r = cur.fetchone()
        conn.close()
        if not r:
            raise SystemExit(f"Nessuna analisi per paziente {args.paziente} in {db}")
        aid = int(r[0])
    if not aid:
        p.error("Specificare analisi_id o --paziente")
    rep = repair_analisi(aid, dry_run=args.dry_run, db_path=db)
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
