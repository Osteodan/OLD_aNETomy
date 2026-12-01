# -*- coding: utf-8 -*-
import json
import re
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
con = sqlite3.connect("data/anetomy_database.db")
con.row_factory = sqlite3.Row

for aid in (482, 483):
    row = dict(
        con.execute(
            "SELECT analisi_soap,codici_icd,colloquio_id FROM analisi WHERE id=?",
            (aid,),
        ).fetchone()
    )
    soap = json.loads(row["analisi_soap"])
    codes = json.loads(row["codici_icd"] or "[]")
    col = dict(
        con.execute(
            "SELECT testo_colloquio_grezzo,testo_colloquio FROM colloqui WHERE id=?",
            (row["colloquio_id"],),
        ).fetchone()
    )
    g = col.get("testo_colloquio_grezzo") or col.get("testo_colloquio") or ""
    sub = soap.get("subjective") or {}
    s = str(sub.get("descrizione_sintomi") or "")
    st = str(sub.get("storia_clinica") or "")
    print("=" * 60, aid, "col", row["colloquio_id"])
    for label, pat in [
        ("FANS", r"FANS|antinfiamm|ibuprof|okiro|moment|tachidol"),
        ("passeggero", r"passegger"),
        ("path", r"fisioterap|osteopat|ortopedic|infiltraz|risonanz|\bRM\b|percorso"),
        ("durata", r"anno e mezzo|da circa|mesi fa|settiman"),
        ("sballo", r"sballo|instabil"),
        ("onset_trauma", r"incidente|caduta|dopo l"),
    ]:
        mg = re.findall(pat + r".{0,50}", g, re.I)
        ms = re.findall(pat + r".{0,50}", s + "\n" + st, re.I)
        print(f"  {label}: grezzo={bool(mg)} S={bool(ms)}")
        if mg[:1]:
            print("    g:", mg[0][:100])
        if ms[:1]:
            print("    s:", ms[0][:100])

    print("  --- code detail ---")
    for i, c in enumerate(codes):
        if not isinstance(c, dict):
            continue
        interesting = any(
            [
                c.get("codice") or c.get("codice_icd") or c.get("codice_icf"),
                not str(c.get("condizione") or "").strip(),
                re.search(
                    r"cervical|lombare|anca|gonalg|pain",
                    str(c.get("condizione") or "")
                    + str(c.get("descrizione_codice") or "")
                    + str(c.get("diagnosis") or ""),
                    re.I,
                ),
            ]
        )
        if not interesting and c.get("tipo") == "pregresso":
            continue
        print(
            f"  [{i}] tipo={c.get('tipo')} fonte={c.get('fonte_codifica')} "
            f"ambito_ui={c.get('ambito_ui')} reg={c.get('regione_anatomica')} "
            f"code={c.get('codice') or c.get('codice_icd')} icf={c.get('codice_icf')}"
        )
        for k in (
            "condizione",
            "descrizione_codice",
            "diagnosis",
            "descrizione",
            "motivazione",
            "etichetta",
            "localizzazione_distretto",
        ):
            if c.get(k):
                print(f"      {k}={str(c.get(k))[:160]}")
