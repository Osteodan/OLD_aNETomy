# -*- coding: utf-8 -*-
"""Diagnose anti-shrink gap on colloquio 194 / analisi 481."""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.s_clinical_inventory import (
    inventario_domini_sintomatici,
    linee_sintomi_inventario_da_grezzo,
)
from core.soap_browser_path import apply_browser_s_anti_shrink, browser_ds_hard_cap_chars
from core.soap_s_agent import analyze_s_gaps

DB = ROOT / "data" / "anetomy_database.db"


def main() -> None:
    con = sqlite3.connect(str(DB))
    cur = con.cursor()
    empty = ""
    row = cur.execute(
        "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
        (empty, 194),
    ).fetchone()
    grezzo = row[0] if row else ""
    print("grezzo_len", len(grezzo))
    doms = sorted(inventario_domini_sintomatici(grezzo) or [])
    print("domini", doms)
    inv = linee_sintomi_inventario_da_grezzo(grezzo)
    print("sintomi_attuali n=", len(inv.get("sintomi_attuali") or []))
    for i, line in enumerate((inv.get("sintomi_attuali") or [])[:25]):
        print(f"  [{i}]", str(line)[:180].replace("\n", " "))

    keys = [
        "formicol",
        "sonno",
        "asfiss",
        "coccig",
        "addom",
        "orecch",
        "vibraz",
        "stanchezz",
        "gonfior",
        "parestes",
        "raschiara",
        "manipolazion",
        "affatic",
        "rigidi",
    ]
    low = grezzo.lower()
    for k in keys:
        m = re.search(k, low)
        if m:
            i = m.start()
            snip = grezzo[max(0, i - 50) : i + 90].replace("\n", " ")
            print(f"HIT {k}: ...{snip}...")
        else:
            print(f"MISS {k}")

    stub = (
        "La paziente si presenta per una persistente sensazione di instabilita, "
        "pressione alla testa e disagio cervicale, sintomi che si sono acutizzati "
        "dopo una recente manipolazione cervicale. Concomitantemente, riferisce "
        "dolore alla spalla destra insorto a seguito del sollevamento di un peso."
    )
    soap = {"subjective": {"descrizione_sintomi": stub, "storia_clinica": ""}}
    rep = analyze_s_gaps(grezzo, soap=soap)
    print(
        "gaps",
        [(g.kind, g.detail, (g.proposed_patch or "")[:100]) for g in rep.gaps],
    )
    stats = apply_browser_s_anti_shrink(soap, grezzo)
    ds = soap["subjective"]["descrizione_sintomi"]
    print("stats", stats)
    print("ds_len", len(ds), "cap", browser_ds_hard_cap_chars())
    print("ds", ds[:1200])
    # check which keywords landed in S
    dsl = ds.lower()
    for k in keys:
        print(f"in_S {k}:", bool(re.search(k, dsl)))

    # also check analisi 481 if present
    try:
        row481 = cur.execute(
            "SELECT id, colloquio_id FROM analisi_soap WHERE id=481"
        ).fetchone()
        print("analisi_481", row481)
        if row481:
            # try get soap json
            cols = [d[0] for d in cur.execute("PRAGMA table_info(analisi_soap)").fetchall()]
            print("analisi cols sample", [c for c in cols if "soap" in c.lower() or "json" in c.lower() or "sogg" in c.lower()][:20])
    except Exception as e:
        print("analisi skip", e)


if __name__ == "__main__":
    main()
