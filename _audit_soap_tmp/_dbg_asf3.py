# -*- coding: utf-8 -*-
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.s_clinical_inventory import _clean_transcript, _sintomo_risolto_in_finestra

empty = ""
g = sqlite3.connect(str(ROOT / "data" / "anetomy_database.db")).execute(
    "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
    (empty, 194),
).fetchone()[0]
tr = _clean_transcript(g)
for m in re.finditer(r"(?i)\b(?:asfiss\w*|attacco\s+di\s+panico)\b", tr):
    win = tr[max(0, m.start() - 60) : min(len(tr), m.end() + 160)]
    print("---", m.group(), "at", m.start(), "resolved", _sintomo_risolto_in_finestra(win))
    print(repr(win[:120]))
