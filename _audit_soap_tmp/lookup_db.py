import sqlite3
from pathlib import Path

db = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
print("exists", db.exists(), "size", db.stat().st_size if db.exists() else 0)
con = sqlite3.connect(str(db))
con.row_factory = sqlite3.Row
cur = con.cursor()
tabs = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
print("tables:", tabs)

for t in tabs:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    interesting = any(
        x in c.lower()
        for c in cols
        for x in ("analisi", "colloquio", "paziente", "codice")
    )
    if interesting or "analisi" in t.lower() or "colloquio" in t.lower():
        print(f"\n=== {t} ===")
        print("cols:", cols)

# Try common lookups for ids 470-475
for t in tabs:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    id_cols = [c for c in cols if c.lower() in ("id", "analisi_id")]
    if not id_cols:
        continue
    idc = id_cols[0]
    try:
        rows = cur.execute(
            f"SELECT * FROM {t} WHERE {idc} BETWEEN 470 AND 475"
        ).fetchall()
    except Exception as e:
        print(t, "query fail", e)
        continue
    if rows:
        print(f"\n*** HITS in {t} ({len(rows)}) ***")
        for r in rows:
            d = dict(r)
            keep = {
                k: d[k]
                for k in d
                if any(
                    x in k.lower()
                    for x in (
                        "id",
                        "paziente",
                        "colloquio",
                        "codice",
                        "data",
                        "nome",
                        "cognome",
                        "created",
                        "stato",
                    )
                )
            }
            print(keep)

# Also match patient codes from PDFs
codes = ["P-DFE9C6", "P-DB11B9", "P-A4E76C"]
for t in tabs:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    code_cols = [c for c in cols if "codice" in c.lower() or c.lower() in ("code", "patient_code")]
    if not code_cols:
        continue
    for cc in code_cols:
        for code in codes:
            try:
                rows = cur.execute(f"SELECT * FROM {t} WHERE {cc}=?", (code,)).fetchall()
            except Exception:
                continue
            if rows:
                print(f"\ncode {code} in {t}.{cc}:")
                for r in rows[:3]:
                    print(dict(r))
