# -*- coding: utf-8 -*-
import sqlite3
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")

db = r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db"
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()

# analisi 469 + colloquio
a = cur.execute("SELECT id, paziente_id, colloquio_id, data_analisi, modello_utilizzato, versione_analisi, score_complessita FROM analisi WHERE id=469").fetchone()
print("ANALISI 469:", dict(a) if a else None)

# any analisi 249?
a249 = cur.execute("SELECT id, paziente_id, colloquio_id, data_analisi FROM analisi WHERE id=249").fetchone()
print("ANALISI 249:", dict(a249) if a249 else "ASSENTE nel DB locale")

# all analisi for P-DFE9C6 and P-3D8D7E
for pid in ("P-DFE9C6", "P-3D8D7E"):
    rows = cur.execute(
        "SELECT id, paziente_id, colloquio_id, data_analisi FROM analisi WHERE paziente_id=? ORDER BY id",
        (pid,),
    ).fetchall()
    print(f"analisi for {pid}:", [dict(r) for r in rows])
    p = cur.execute("SELECT id, sesso, eta, data_visita, note FROM pazienti WHERE id=?", (pid,)).fetchone()
    print(f"paziente {pid}:", dict(p) if p else None)

# colloquio 212
c = cur.execute(
    "SELECT id, paziente_id, data_colloquio, durata_minuti, length(testo_colloquio_grezzo) as grezzo_len, length(testo_colloquio_pulito) as pulito_len, length(testo_colloquio) as testo_len FROM colloqui WHERE id=212"
).fetchone()
print("COLLOQUIO 212 meta:", dict(c) if c else None)

# other colloqui same patient
if a:
    rows = cur.execute(
        "SELECT id, paziente_id, data_colloquio, length(coalesce(testo_colloquio_grezzo,'')) as g, length(coalesce(testo_colloquio_pulito,'')) as p FROM colloqui WHERE paziente_id=? ORDER BY id",
        (a["paziente_id"],),
    ).fetchall()
    print("colloqui stesso paziente:", [dict(r) for r in rows])

# grezzo snippet
row = cur.execute(
    "SELECT testo_colloquio_grezzo, testo_colloquio_pulito, testo_colloquio FROM colloqui WHERE id=212"
).fetchone()
if row:
    grezzo = row["testo_colloquio_grezzo"] or ""
    pulito = row["testo_colloquio_pulito"] or ""
    testo = row["testo_colloquio"] or ""
    print(f"\nGREZZO len={len(grezzo)} PULITO len={len(pulito)} TESTO len={len(testo)}")
    src = grezzo or testo or pulito
    # save for review
    out = r"C:\Users\sfeno\Desktop\aNETomy - Copia\_audit_colloquio_212_grezzo.txt"
    with open(out, "w", encoding="utf-8") as f:
        f.write(src)
    print("wrote", out)
    print("--- GREZZO HEAD ---")
    print(src[:4000])
    print("--- GREZZO TAIL ---")
    print(src[-2000:])

# keywords check in grezzo
if row:
    src_l = (grezzo or testo or "").lower()
    keys = [
        "spalla", "ginocchio", "acufen", "vertigin", "bite", "yoga",
        "colpo di frusta", "trauma", "miomi", "ernia", "c4", "hawkins",
        "neer", "valgismo", "parestes", "bruciore", "piatti", "diaframma",
        "antipertens", "betablocc", "sinistro", "sinistra", "destro", "destra",
        "bilaterale", "mandibola", "trigemino", "impignement", "impingement",
        "fisioterapia", "cortisone", "discopatia", "scafoide", "notturn",
    ]
    print("\n=== KEYWORD HITS IN GREZZO ===")
    for k in keys:
        print(f"  {k}: {src_l.count(k)}")
