# -*- coding: utf-8 -*-
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.s_clinical_inventory import inventario_concomitanti_da_grezzo

DB = ROOT / "data" / "anetomy_database.db"
empty = ""
g = sqlite3.connect(str(DB)).execute(
    "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
    (empty, 194),
).fetchone()[0]
conc = inventario_concomitanti_da_grezzo(g)
for k, v in conc.items():
    print(k, "=>", v)
# show raw bytes around asfissia
i = g.lower().find("asfiss")
print("snip repr:", repr(g[i : i + 80]))
