# -*- coding: utf-8 -*-
import json
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "anetomy_database.db"
con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
cur = con.cursor()

print("DB", DB, "exists", DB.exists())
cols = [r[1] for r in cur.execute("PRAGMA table_info(analisi)").fetchall()]
print("analisi cols:", cols)

for aid in (476, 479, 471, 475):
    row = cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone()
    if not row:
        print(f"analisi {aid}: MISSING")
        continue
    d = dict(row)
    keep = {
        k: (str(v)[:100] + "..." if isinstance(v, str) and len(str(v)) > 100 else v)
        for k, v in d.items()
        if any(
            x in k.lower()
            for x in ("id", "paziente", "colloquio", "codice", "data", "created", "stato", "tipo")
        )
    }
    print(f"\n=== analisi {aid} ===")
    print(keep)
    cid = d.get("colloquio_id")
    if cid:
        ccols = [r[1] for r in cur.execute("PRAGMA table_info(colloqui)").fetchall()]
        crow = cur.execute("SELECT * FROM colloqui WHERE id=?", (cid,)).fetchone()
        if crow:
            cd = dict(crow)
            print(
                "colloquio:",
                {
                    k: (str(v)[:80] + "..." if isinstance(v, str) and len(str(v)) > 80 else v)
                    for k, v in cd.items()
                    if any(
                        x in k.lower()
                        for x in ("id", "paziente", "codice", "data", "created", "titolo", "nome")
                    )
                },
            )
            # patient code via paziente_id
            pid = cd.get("paziente_id") or d.get("paziente_id")
            if pid:
                try:
                    prow = cur.execute("SELECT * FROM pazienti WHERE id=?", (pid,)).fetchone()
                    if prow:
                        pd = dict(prow)
                        print(
                            "paziente:",
                            {
                                k: pd[k]
                                for k in pd
                                if any(x in k.lower() for x in ("id", "codice", "nome", "cognome"))
                            },
                        )
                except Exception as e:
                    print("paziente lookup fail", e)

# marker scan on extracted texts
MARKERS = [
    "io vedo",
    "c'hai le dolor",
    "ubriacaallucinante",
    "00:26",
    "00:41",
    "01:18",
    "03:01",
    "mi spiega adesso",
    "partiamo partiamo",
    "frattura del cazzo",
    "oggi ho visitato",
    "altezza 1,67",
    "andanosi",
    "sbarello",
]

base = Path(__file__).resolve().parent
for name, label in (
    ("SOAP_479_20261006_221536.txt", "479"),
    ("SOAP_476_20261006_212759.txt", "476"),
    ("SOAP_475_20261006_210925.txt", "475_old"),
    ("SOAP_471_20261006_205608.txt", "471_old"),
):
    p = base / name
    if not p.exists():
        print(label, "missing file")
        continue
    t = p.read_text(encoding="utf-8", errors="replace")
    # focus on S section roughly
    low = t.lower()
    hits = [m for m in MARKERS if m in low]
    # find S block
    s_start = low.find("s — soggettivo")
    if s_start < 0:
        s_start = low.find("s - soggettivo")
    o_start = low.find("o — obiettivo")
    if o_start < 0:
        o_start = low.find("o - obiettivo")
    s_block = t[s_start:o_start] if s_start >= 0 and o_start > s_start else t[:3000]
    s_low = s_block.lower()
    s_hits = [m for m in MARKERS if m in s_low]
    print(f"\n--- markers {label} full={hits} in_S={s_hits} ---")
    print("S len", len(s_block))
