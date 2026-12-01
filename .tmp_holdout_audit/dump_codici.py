# -*- coding: utf-8 -*-
import json
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "data" / "anetomy_database.db"
FORBIDDEN = {153, 194, 212, 188}

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

for aid in (486, 488):
    row = con.execute(
        "SELECT id, paziente_id, colloquio_id, data_analisi, codici_icd, analisi_soap FROM analisi WHERE id=?",
        (aid,),
    ).fetchone()
    print("=" * 80)
    print(f"analisi={row['id']} paziente={row['paziente_id']} colloquio={row['colloquio_id']} "
          f"FORBIDDEN={int(row['colloquio_id']) in FORBIDDEN} data={row['data_analisi']}")
    codes = json.loads(row["codici_icd"] or "[]")
    print(f"N_CODICI={len(codes)}")
    for i, c in enumerate(codes, 1):
        if not isinstance(c, dict):
            print(f"  {i}. RAW {c!r}")
            continue
        cond = str(c.get("condizione") or c.get("descrizione") or "")[:120]
        tipo = c.get("tipo") or c.get("tipo_codice") or "?"
        sede = c.get("sede") or c.get("distretto") or c.get("regione") or ""
        icd = c.get("codice_icd") or c.get("codice") or ""
        icf = c.get("codice_icf") or ""
        print(f"  {i}. tipo={tipo!r} sede={sede!r} icd={icd!r} icf={icf!r}")
        print(f"     cond={cond!r}")
        # flag O-like leakage into attuale
        blob = " ".join(str(c.get(k) or "") for k in c).lower()
        o_markers = [m for m in ("palpaz", "tart", "scalen", "tensione tissutale", "tissue texture",
                                  "asimm", "b710", "b735", "tc max", "disfunzione somatica",
                                  "nodo", "modulo ") if m in blob]
        if str(tipo).lower() in ("attuale", "p1", "sintomo") and o_markers:
            print(f"     !! P1_O_LEAK markers={o_markers}")
        if str(tipo).lower() in ("esame", "esame (o)", "o", "p3", "obiettivo") and o_markers:
            print(f"     OK_O_BUCKET markers={o_markers}")

    soap = json.loads(row["analisi_soap"] or "{}")
    subj = soap.get("subjective") or {}
    plan = soap.get("plan") or soap.get("piano") or {}
    obj = soap.get("objective") or soap.get("obiettivo") or {}
    print("\n-- S keys --", list(subj.keys())[:20])
    ds = str(subj.get("descrizione_sintomi") or "")[:400]
    print("descrizione_sintomi:", ds.replace("\n", " | "))
    sc = str(subj.get("storia_clinica") or "")[:300]
    print("storia_clinica:", sc.replace("\n", " | "))
    print("\n-- O keys --", list(obj.keys())[:30] if isinstance(obj, dict) else type(obj))
    if isinstance(obj, dict):
        for k in ("segni_clinici", "rilievi", "palpazione", "note_esame", "disfunzioni_somatiche",
                  "limitazioni_funzionali", "testo"):
            if k in obj:
                v = str(obj[k])[:250]
                print(f"O.{k}:", v.replace("\n", " | "))
    print("\n-- P keys --", list(plan.keys())[:30] if isinstance(plan, dict) else type(plan))
    if isinstance(plan, dict):
        for k, v in plan.items():
            vs = str(v)[:200]
            print(f"P.{k}:", vs.replace("\n", " | "))
