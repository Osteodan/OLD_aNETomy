# -*- coding: utf-8 -*-
import sys
import sqlite3
import json
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
db = Path(r"c:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()
tabs = [
    r[0]
    for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
]
print("tables:", tabs)
for t in tabs:
    low = t.lower()
    if any(x in low for x in ["analis", "soap", "gemini", "classif", "colloq"]):
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
        print(t, cols)
