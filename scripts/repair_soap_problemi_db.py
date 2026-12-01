# -*- coding: utf-8 -*-
"""
Applica riparazione minima su analisi_soap già salvate (problemi_clinici null/vuoti, dedup problema_n).
Uso: python scripts/repair_soap_problemi_db.py P-2E7E7C
Non esegue la validazione evolutiva completa (dipenderebbe dall'ordine delle analisi nel DB).
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.config import Config  # noqa: E402
from features.soap_validator import SOAPValidator  # noqa: E402


def main():
    pid = sys.argv[1] if len(sys.argv) > 1 else None
    db_path = Path(Config.DB_PATH)
    if not db_path.is_file():
        print(f"DB non trovato: {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    if pid:
        cur.execute(
            "SELECT id, paziente_id FROM analisi WHERE paziente_id = ? ORDER BY data_analisi ASC, id ASC",
            (pid,),
        )
    else:
        cur.execute("SELECT id, paziente_id FROM analisi ORDER BY data_analisi ASC, id ASC")
    rows = cur.fetchall()
    v = SOAPValidator(None)
    updated = 0
    for row in rows:
        aid = row["id"]
        cur.execute("SELECT analisi_soap FROM analisi WHERE id = ?", (aid,))
        raw = cur.fetchone()[0]
        if not raw:
            continue
        try:
            soap = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            continue
        if not isinstance(soap, dict):
            continue
        before = json.dumps(soap, sort_keys=True, ensure_ascii=False)
        fixed = v.ripara_struttura_assessment_minima(soap)
        after = json.dumps(fixed, sort_keys=True, ensure_ascii=False)
        if before != after:
            cur.execute(
                "UPDATE analisi SET analisi_soap = ?, data_analisi = data_analisi, versione_analisi = COALESCE(versione_analisi, 0) + 1 WHERE id = ?",
                (json.dumps(fixed, ensure_ascii=False), aid),
            )
            updated += 1
            print(f"aggiornato analisi_id={aid} paziente {row['paziente_id']}")
    conn.commit()
    conn.close()
    print(f"Fatto. Righe aggiornate: {updated} (db: {db_path})")


if __name__ == "__main__":
    main()
