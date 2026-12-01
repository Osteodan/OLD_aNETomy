# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "anetomy_database.db"

con = sqlite3.connect(str(DB))
cur = con.cursor()
print("DB", DB, "exists", DB.exists(), "size", DB.stat().st_size if DB.exists() else 0)
print("max analisi id", cur.execute("SELECT MAX(id) FROM analisi").fetchone())
print("count analisi", cur.execute("SELECT COUNT(*) FROM analisi").fetchone())
print("colloquio 153", cur.execute("SELECT id FROM colloqui WHERE id=153").fetchone())
rows = cur.execute(
    "SELECT id, colloquio_id, data_analisi, modello_utilizzato, length(analisi_soap) "
    "FROM analisi WHERE colloquio_id=153 ORDER BY id DESC"
).fetchall()
print("analisi for colloquio 153:", rows[:20])
for aid in range(470, 480):
    r = cur.execute(
        "SELECT id, colloquio_id, length(analisi_soap), data_analisi FROM analisi WHERE id=?",
        (aid,),
    ).fetchone()
    print("aid", r)

# patient code search in clinical_source / note
hits = cur.execute(
    "SELECT id, colloquio_id, substr(note_operatore,1,80) FROM analisi "
    "WHERE note_operatore LIKE ? LIMIT 10",
    ("%E4AB14%",),
).fetchall()
print("note E4AB14", hits)

# try clinical_source_json
hits2 = cur.execute(
    "SELECT id, colloquio_id FROM analisi WHERE clinical_source_json LIKE ? LIMIT 10",
    ("%E4AB14%",),
).fetchall()
print("clinical E4AB14", hits2)

# colloquio codice paziente
ccols = [r[1] for r in cur.execute("PRAGMA table_info(colloqui)").fetchall()]
print("colloqui cols", ccols)
if cur.execute("SELECT id FROM colloqui WHERE id=153").fetchone():
    crow = cur.execute("SELECT * FROM colloqui WHERE id=153").fetchone()
    cdata = dict(zip(ccols, crow))
    for k, v in cdata.items():
        if v is None:
            continue
        if isinstance(v, (bytes, bytearray)):
            print(k, "bytes", len(v))
        elif isinstance(v, str) and len(v) > 120:
            print(k, "len", len(v))
        else:
            print(k, "=", repr(v)[:160])
