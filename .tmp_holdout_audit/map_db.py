# -*- coding: utf-8 -*-
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "anetomy_database.db"
FORBIDDEN = {153, 194, 212, 188}
AIDS = (486, 488)

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
cur = con.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")]
print("TABLES:", tables)

for t in tables:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info([{t}])")]
    cl = [c.lower() for c in cols]
    if any(x in " ".join(cl) for x in ("colloquio", "analis", "soap")):
        print(f"SCHEMA {t}: {cols}")

for aid in AIDS:
    print(f"\n===== ANALISI {aid} =====")
    for t in tables:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info([{t}])")]
        id_cols = [c for c in cols if c.lower() in ("id", "analisi_id", "id_analisi")]
        if not id_cols:
            continue
        for id_col in id_cols:
            try:
                row = cur.execute(f"SELECT * FROM [{t}] WHERE [{id_col}]=?", (aid,)).fetchone()
            except Exception as e:
                continue
            if not row:
                continue
            d = dict(row)
            print(f"HIT {t}.{id_col}")
            for k, v in d.items():
                s = repr(v)
                if len(s) > 180:
                    s = s[:180] + "..."
                print(f"  {k}: {s}")
            cid = d.get("colloquio_id") or d.get("id_colloquio") or d.get("seduta_id")
            if cid is not None:
                try:
                    cid_i = int(cid)
                except Exception:
                    cid_i = cid
                print(f"COLLOQUIO_ID={cid_i} FORBIDDEN={cid_i in FORBIDDEN}")

# Also try codice P-11ABCA from PDF 486 if present
print("\n===== LOOKUP codice P-11ABCA =====")
for t in tables:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info([{t}])")]
    code_cols = [c for c in cols if "codic" in c.lower() or c.lower() in ("codice_paziente", "patient_code")]
    if not code_cols:
        continue
    for cc in code_cols:
        try:
            rows = cur.execute(f"SELECT * FROM [{t}] WHERE [{cc}]=?", ("P-11ABCA",)).fetchall()
        except Exception:
            continue
        for row in rows[:3]:
            print(f"HIT {t}.{cc}: {dict(row)}")
