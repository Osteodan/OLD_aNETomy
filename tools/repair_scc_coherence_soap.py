# -*- coding: utf-8 -*-
"""Ripristina note generali A e ricalcola SCC coerente con il referto clinico."""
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
from features.complexity_score import ComplexityScoreCalculator

NOTE_GENERALI_ORIGINALI = [
    "Il paziente presenta una storia clinica complessa che richiede un approccio integrato.",
    "La qualità della vita è compromessa dai sintomi attuali.",
]


def repair(
    analisi_id: int,
    *,
    db_path: str | None = None,
    dry_run: bool = False,
) -> dict:
    db = db_path or Config.DB_PATH
    conn = sqlite3.connect(db)
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(analisi)")
    cols = {r[1] for r in cur.fetchall()}
    soap_col = "analisi_soap" if "analisi_soap" in cols else "soap"
    cur.execute(
        f"SELECT {soap_col}, codici_icd, score_complessita FROM analisi WHERE id=?",
        (analisi_id,),
    )
    row = cur.fetchone()
    if not row:
        conn.close()
        raise SystemExit(f"Analisi {analisi_id} non trovata")
    soap = json.loads(row[0]) if row[0] else {}
    codici = json.loads(row[1] or "[]") if row[1] else []
    scc_old = row[2]
    ass = soap.setdefault("assessment", {})
    ass["osservazioni_generiche"] = list(NOTE_GENERALI_ORIGINALI)
    calc = ComplexityScoreCalculator()
    scc_new = calc.calcola_score_complessita_clinica(codici, soap, {}, None, None, None)
    scc_val = scc_new.get("score_totale") if isinstance(scc_new, dict) else scc_old
    report = {
        "analisi_id": analisi_id,
        "scc_before": scc_old,
        "scc_after": scc_val,
        "osservazioni_generiche": ass.get("osservazioni_generiche"),
        "componenti": scc_new.get("componenti") if isinstance(scc_new, dict) else {},
        "interpretazione": scc_new.get("interpretazione") if isinstance(scc_new, dict) else "",
        "dry_run": dry_run,
    }
    if not dry_run:
        cur.execute(
            f"UPDATE analisi SET {soap_col}=?, score_complessita=? WHERE id=?",
            (json.dumps(soap, ensure_ascii=False), scc_val, analisi_id),
        )
        conn.commit()
        report["saved"] = True
    else:
        report["saved"] = False
    conn.close()
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("analisi_id", type=int, nargs="?")
    p.add_argument("--paziente")
    p.add_argument("--db")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    db = args.db or Config.DB_PATH
    aid = args.analisi_id
    if not aid and args.paziente:
        c = sqlite3.connect(db)
        r = c.execute(
            "SELECT id FROM analisi WHERE paziente_id=? ORDER BY id DESC LIMIT 1",
            (args.paziente,),
        ).fetchone()
        c.close()
        if not r:
            raise SystemExit("Nessuna analisi")
        aid = int(r[0])
    if not aid:
        p.error("Serve analisi_id o --paziente")
    print(json.dumps(repair(aid, db_path=db, dry_run=args.dry_run), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
