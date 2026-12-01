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
m = re.search(r"(?i)\basfiss\w*", tr)
print("m", m.group() if m else None)
win = tr[max(0, m.start() - 60) : m.end() + 160]
print("WIN", repr(win))
print("resolved", _sintomo_risolto_in_finestra(win))
pats = [
    r"non\s+c['\u2019\u2018`]?ho\s+pi.?\s+avut",
    r"da\s+l[iì\ufffd].?\s+non\s+c['\u2019\u2018`]?ho",
    r"non\s+c'ho",
    r"pi. avuto",
]
for pat in pats:
    print(pat, "->", bool(re.search(pat, win, re.I)))
# show codepoints around pi
idx = win.lower().find("c'ho")
if idx < 0:
    idx = win.lower().find("c")
print("around cho", [hex(ord(c)) for c in win[idx : idx + 20]])
