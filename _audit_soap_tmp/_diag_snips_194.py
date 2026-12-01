# -*- coding: utf-8 -*-
import re
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "anetomy_database.db"
con = sqlite3.connect(str(DB))
empty = ""
g = con.execute(
    "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
    (empty, 194),
).fetchone()[0]
keys = [
    r"addom",
    r"pancia",
    r"gonfi",
    r"stomaco",
    r"coccig",
    r"fianco",
    r"asfiss",
    r"formicol",
    r"orecch",
    r"vibraz",
    r"sonno",
    r"stanca",
    r"rigidi",
    r"svegli",
    r"anal[ei]",
    r"raschiara",
]
for k in keys:
    found = False
    for m in re.finditer(k, g, re.I):
        i = m.start()
        print(k, ":", g[max(0, i - 70) : i + 110].replace("\n", " "))
        found = True
        break
    if not found:
        print(k, ": MISS")
