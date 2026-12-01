import sqlite3
import json
from pathlib import Path

db = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

print("TABLES:")
for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
    print(" ", r[0])

# inspect analisi / colloquio schemas
for t in ["analisi", "analisi_soap", "colloqui", "colloquio", "sedute", "prestazioni"]:
    rows = list(cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (t,)))
    if rows:
        print(f"\nSCHEMA {t}:")
        for c in cur.execute(f"PRAGMA table_info({t})"):
            print(" ", dict(c))
