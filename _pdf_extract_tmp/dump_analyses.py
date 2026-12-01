# -*- coding: utf-8 -*-
import sys
import sqlite3
import json
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
db = Path(r"c:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
con = sqlite3.connect(db)
con.row_factory = sqlite3.Row
cur = con.cursor()
out = Path(r"c:\Users\sfeno\Desktop\aNETomy - Copia\_pdf_extract_tmp")

for aid in (499, 501, 502):
    row = cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone()
    if not row:
        print(f"ID {aid}: MISSING")
        continue
    soap = json.loads(row["analisi_soap"] or "{}")
    codici = json.loads(row["codici_icd"] or "[]")
    print(
        f"ID {aid}: colloquio={row['colloquio_id']} paziente={row['paziente_id']} "
        f"modello={row['modello_utilizzato']} scc={row['score_complessita']} "
        f"n_icd={len(codici) if isinstance(codici, list) else type(codici)}"
    )
    # keys in soap
    print("  soap keys:", sorted(soap.keys())[:40])
    subj = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    ass = soap.get("assessment") or {}
    plan = soap.get("plan") or {}
    ds = str(subj.get("descrizione_sintomi") or "")
    st = str(subj.get("storia_clinica") or "")
    print(f"  S desc len={len(ds)} storia len={len(st)}")
    print(f"  O keys={list(obj.keys())[:20]}")
    ass_blob = json.dumps(ass, ensure_ascii=False)[:500]
    plan_blob = json.dumps(plan, ensure_ascii=False)[:500]
    print(f"  A sample: {ass_blob[:300]}")
    print(f"  P sample: {plan_blob[:300]}")
    flags = {
        k: soap.get(k)
        for k in soap
        if k.startswith("_") or "fail" in k.lower() or "fallback" in k.lower() or "lean" in k.lower()
    }
    print(f"  flags: {flags}")
    # ICD sample
    if isinstance(codici, list):
        print(f"  ICD count={len(codici)}")
        for i, c in enumerate(codici[:8]):
            if isinstance(c, dict):
                print(
                    f"    [{i}] code={c.get('codice') or c.get('code')} "
                    f"desc={(c.get('descrizione') or c.get('label') or c.get('nome') or '')[:80]!r} "
                    f"tipo={c.get('tipo') or c.get('type')}"
                )
            else:
                print(f"    [{i}] {str(c)[:120]!r}")
        if len(codici) > 8:
            print(f"    ... +{len(codici)-8} more")
            # show last few and any weird ones
            for i, c in enumerate(codici[-3:], start=len(codici) - 3):
                print(f"    [{i}] {json.dumps(c, ensure_ascii=False)[:160]}")
    # dump full for later
    (out / f"analisi_{aid}.json").write_text(
        json.dumps(
            {
                "meta": {
                    "id": aid,
                    "colloquio_id": row["colloquio_id"],
                    "paziente_id": row["paziente_id"],
                    "modello": row["modello_utilizzato"],
                    "scc": row["score_complessita"],
                    "data": row["data_analisi"],
                },
                "n_icd": len(codici) if isinstance(codici, list) else None,
                "codici_icd": codici,
                "analisi_soap": soap,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"  dumped analisi_{aid}.json")
