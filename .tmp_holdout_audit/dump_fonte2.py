# -*- coding: utf-8 -*-
import json
import sqlite3
from pathlib import Path

from core.codici_distribuzione_regole import codice_e_riga_p3, inferisci_blocco_target

DB = Path("data/anetomy_database.db")
con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
out = []

for aid in (486, 488):
    row = con.execute("SELECT colloquio_id, codici_icd FROM analisi WHERE id=?", (aid,)).fetchone()
    codes = json.loads(row["codici_icd"] or "[]")
    out.append("=" * 70 + f" analisi {aid} colloquio {row['colloquio_id']}")
    for i, c in enumerate(codes, 1):
        if not isinstance(c, dict):
            continue
        tipo = c.get("tipo")
        fc = c.get("fonte_codifica")
        orig = c.get("origine_codifica")
        amb = c.get("ambito_ui")
        cond = str(c.get("condizione") or "")[:100]
        is_p3 = codice_e_riga_p3(c)
        try:
            blocco = inferisci_blocco_target(c)
        except TypeError:
            blocco = inferisci_blocco_target(c, None)
        # mirror PDF display logic (codici_pdf_distretto._riga_codice_html)
        fc_l = str(fc or "").strip().lower()
        amb_l = str(amb or "").strip().lower()
        orig_l = str(orig or "").strip().lower()
        if (
            fc_l in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo")
            or amb_l in ("p3_valutazione_o", "valutazione_o")
            or orig_l
            in (
                "accorpato_nodo_regione",
                "disfunzione_somatica",
                "ds_strutturata",
                "esame_obiettivo_componente",
                "componente_o",
            )
        ):
            tipo_disp = "Esame (O)"
        elif str(tipo or "").strip().lower() == "pregresso":
            tipo_disp = "Pregresso"
        elif str(tipo or "").strip().lower() == "valutazione_o":
            tipo_disp = "Esame (O)"
        else:
            tipo_disp = str(tipo).capitalize() if tipo is not None else ""
        out.append(
            f"{i}. tipo_db={tipo!r} pdf={tipo_disp!r} is_p3={is_p3} blocco={blocco!r} "
            f"fonte={fc!r} orig={orig!r} ambito={amb!r}"
        )
        out.append(f"   {cond!r}")

Path(".tmp_holdout_audit/dump_fonte2.txt").write_text("\n".join(out), encoding="utf-8")
print("ok", len(out))
