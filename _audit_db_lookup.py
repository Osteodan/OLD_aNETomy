import sqlite3
import json

db = r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db"
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

tabs = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
print("TABLES:", tabs)
for t in tabs:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    print(f"\n{t}: {cols}")

# try find analisi by id
for t in tabs:
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    id_cols = [c for c in cols if c.lower() in ("id", "analisi_id", "analysis_id")]
    if not id_cols:
        continue
    idc = id_cols[0]
    for aid in (249, 469):
        try:
            rows = cur.execute(f"SELECT * FROM {t} WHERE {idc}=?", (aid,)).fetchall()
        except Exception as e:
            print("err", t, e)
            continue
        if rows:
            print(f"\n=== HIT {t}.{idc}={aid} rows={len(rows)} ===")
            for row in rows[:1]:
                d = dict(row)
                for k, v in d.items():
                    if v is None:
                        continue
                    s = str(v)
                    if len(s) > 300:
                        s = s[:300] + f"...<{len(str(v))} chars>"
                    print(f"  {k}: {s}")

# also search codice paziente
for code in ("P-3D8D7E", "P-DFE9C6", "3D8D7E", "DFE9C6"):
    for t in tabs:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        text_cols = [c for c in cols if any(x in c.lower() for x in ("codice", "code", "paziente", "patient"))]
        for c in text_cols:
            try:
                rows = cur.execute(f"SELECT * FROM {t} WHERE CAST({c} AS TEXT) LIKE ?", (f"%{code}%",)).fetchall()
            except Exception:
                continue
            if rows:
                print(f"\n=== CODE HIT {t}.{c}~{code} n={len(rows)} ===")
                for row in rows[:2]:
                    d = dict(row)
                    keys = list(d.keys())[:12]
                    for k in keys:
                        s = str(d[k])
                        if len(s) > 200:
                            s = s[:200] + "..."
                        print(f"  {k}: {s}")
