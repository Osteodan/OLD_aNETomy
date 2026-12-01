# -*- coding: utf-8 -*-
import json
import sqlite3
from pathlib import Path

from core.codici_distribuzione_regole import codice_e_riga_p3, inferisci_blocco_target
from core.codici_pdf_distretto import etichetta_tipo_pdf

DB = Path("data/anetomy_database.db")
con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row

for aid in (486, 488):
    row = con.execute("SELECT colloquio_id, codici_icd FROM analisi WHERE id=?", (aid,)).fetchone()
    codes = json.loads(row["codici_icd"] or "[]")
    print("=" * 70, f"analisi {aid} colloquio {row['colloquio_id']}")
    for i, c in enumerate(codes, 1):
        if not isinstance(c, dict):
            continue
        tipo = c.get("tipo")
        fc = c.get("fonte_codifica")
        orig = c.get("origine_codifica")
        amb = c.get("ambito_ui")
        cond = str(c.get("condizione") or "")[:90]
        try:
            is_p3 = codice_e_riga_p3(c)
        except Exception as e:
            is_p3 = f"err:{e}"
        try:
            blocco = inferisci_blocco_target(c)
        except Exception as e:
            blocco = f"err:{e}"
        try:
            et = etichetta_tipo_pdf(c)
        except Exception as e:
            et = f"err:{e}"
        print(
            f"{i}. tipo={tipo!r} ambito_ui={amb!r} fonte={fc!r} orig={orig!r} "
            f"is_p3={is_p3} blocco={blocco!r} etichetta_pdf={et!r}"
        )
        print(f"   {cond!r}")
