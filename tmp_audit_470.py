# -*- coding: utf-8 -*-
import json
import os
import re
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8")

db = r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db"
print("db exists", os.path.exists(db))
con = sqlite3.connect(db)
cur = con.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print("tables", tables)
cols = [r[1] for r in cur.execute("PRAGMA table_info(analisi)").fetchall()]
print("analisi cols", cols)

# colloqui cols if present
if "colloqui" in tables:
    ccols = [r[1] for r in cur.execute("PRAGMA table_info(colloqui)").fetchall()]
    print("colloqui cols", ccols)

for tid in (470, 469, 249):
    row = cur.execute("SELECT * FROM analisi WHERE id=?", (tid,)).fetchone()
    if not row:
        print("analisi", tid, "MISSING")
        continue
    d = dict(zip(cols, row))
    meta = {k: d.get(k) for k in cols if k not in ("analisi_soap",) and "blob" not in k.lower()}
    # shorten long text fields
    for k, v in list(meta.items()):
        if isinstance(v, str) and len(v) > 120:
            meta[k] = v[:100] + f"...({len(v)})"
    print("\n=== ANALISI", tid, "===")
    for k, v in meta.items():
        if k == "analisi_soap":
            continue
        print(f"  {k}: {v}")

    soap_raw = d.get("analisi_soap")
    if not soap_raw:
        print("  (no analisi_soap)")
        continue
    soap = json.loads(soap_raw) if isinstance(soap_raw, str) else soap_raw
    inner = soap.get("analisi_soap") if isinstance(soap.get("analisi_soap"), dict) else soap
    sub = inner.get("subjective") or soap.get("subjective") or {}
    ds = sub.get("descrizione_sintomi") or ""
    sc = sub.get("storia_clinica") or ""
    print("\n--- DESCRIZIONE_SINTOMI ---")
    print(ds)
    print("\n--- STORIA_CLINICA ---")
    print(sc)
    blob = (ds + "\n" + sc).lower()
    print("\n--- FLAGS S ---")
    print("spalla bilaterale:", "spalla bilaterale" in blob)
    print("braccio bilaterale:", "braccio bilaterale" in blob)
    print("ginocchio bilaterale:", "ginocchio bilaterale" in blob)
    print("spalla sinistra:", "spalla sinistra" in blob)
    print("valgismo:", "valgismo" in blob)
    print("piu alta / più alta:", "più alta" in blob or "piu alta" in blob)
    print("palpazione in APR:", "palpaz" in (sc or "").lower())
    print("yoga:", "yoga" in blob)
    print("bite:", "bite" in blob)
    print("come motivo:", "come motivo" in blob)
    print("sbraga:", "sbraga" in blob)

rows = cur.execute(
    "SELECT id, colloquio_id FROM analisi ORDER BY id DESC LIMIT 12"
).fetchall()
print("\nlatest", rows)

# colloquio 212 grezzo spot-check
if "colloqui" in tables:
    # find colloquio linked to 470
    for tid in (470, 469):
        row = cur.execute("SELECT * FROM analisi WHERE id=?", (tid,)).fetchone()
        if not row:
            continue
        d = dict(zip(cols, row))
        cid = d.get("colloquio_id")
        print("\nanalisi", tid, "colloquio_id", cid)
        if cid:
            grow = cur.execute("SELECT * FROM colloqui WHERE id=?", (cid,)).fetchone()
            if grow:
                gd = dict(zip([r[1] for r in cur.execute("PRAGMA table_info(colloqui)").fetchall()], grow))
                g = gd.get("testo_colloquio_grezzo") or gd.get("testo_colloquio") or ""
                print("grezzo len", len(g))
                for pat in [
                    r"(?i)spalla.{0,40}sinistr",
                    r"(?i)bilater",
                    r"(?i)yoga",
                    r"(?i)\bbite\b",
                    r"(?i)valgism",
                    r"(?i)pi[uù]\s+alt",
                    r"(?i)braccio",
                    r"(?i)2\s*ann",
                    r"(?i)trauma",
                ]:
                    ms = list(re.finditer(pat, g))
                    print(f"  {pat}: {len(ms)}")
                    if ms and "spalla" in pat or "bilater" in pat or "valg" in pat:
                        for m in ms[:3]:
                            win = re.sub(r"\s+", " ", g[max(0, m.start() - 60) : m.end() + 60])
                            print("   ", win[:180])
