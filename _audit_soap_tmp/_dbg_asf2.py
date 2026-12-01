# -*- coding: utf-8 -*-
import importlib
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core.s_clinical_inventory as inv

importlib.reload(inv)

empty = ""
g = sqlite3.connect(str(ROOT / "data" / "anetomy_database.db")).execute(
    "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
    (empty, 194),
).fetchone()[0]
tr = inv._clean_transcript(g)
m_a = re.search(r"(?i)\b(?:asfiss\w*|attacco\s+di\s+panico)\b", tr)
win = tr[max(0, m_a.start() - 60) : min(len(tr), m_a.end() + 160)]
print("resolved", inv._sintomo_risolto_in_finestra(win))
print("func", inv._sintomo_risolto_in_finestra)
print("out", inv.inventario_concomitanti_da_grezzo(g).get("asfissia"))
# Show source lines of the function
import inspect
print(inspect.getsource(inv._sintomo_risolto_in_finestra))
