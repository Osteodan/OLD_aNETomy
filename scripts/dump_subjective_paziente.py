import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "anetomy_database.db"


def main():
    pid = sys.argv[1] if len(sys.argv) > 1 else "P-2E7E7C"
    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    rows = cur.execute(
        """
        SELECT id, colloquio_id, data_analisi FROM analisi
        WHERE paziente_id = ? ORDER BY data_analisi ASC, id ASC
        """,
        (pid,),
    ).fetchall()
    for r in rows:
        raw = cur.execute(
            "SELECT analisi_soap FROM analisi WHERE id = ?", (r["id"],)
        ).fetchone()[0]
        d = json.loads(raw) if isinstance(raw, str) else raw
        sub = d.get("subjective") or {}
        evo = d.get("analisi_evolutiva") or {}
        print("=== analisi", r["id"], "colloquio", r["colloquio_id"], "===", r["data_analisi"])
        print("--- descrizione_sintomi (primi 800 char) ---")
        print((sub.get("descrizione_sintomi") or "")[:800])
        print()
        print("--- storia_clinica (primi 600 char) ---")
        print((sub.get("storia_clinica") or "")[:600])
        print()
        print("nuovi_emersi:", evo.get("nuovi_emersi"))
        print()
    conn.close()


if __name__ == "__main__":
    main()
