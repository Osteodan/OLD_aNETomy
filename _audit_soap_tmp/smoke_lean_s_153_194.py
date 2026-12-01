# -*- coding: utf-8 -*-
"""Smoke offline: hard-cap + anti-dump + anti-shrink su grezzi 153/194 (no LLM)."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.s_clinical_inventory import (
    inventario_concomitanti_da_grezzo,
    inventario_domini_sintomatici,
)
from core.soap_browser_path import (
    apply_browser_s_anti_shrink,
    browser_ds_hard_cap_chars,
    build_browser_inventory_hint,
)

DB = ROOT / "data" / "anetomy_database.db"


def main() -> None:
    con = sqlite3.connect(str(DB))
    cur = con.cursor()
    cap = browser_ds_hard_cap_chars()
    print("hard_cap", cap)
    empty = ""
    for cid in (153, 194):
        row = cur.execute(
            "SELECT coalesce(testo_colloquio_grezzo, testo_colloquio, ?) FROM colloqui WHERE id=?",
            (empty, cid),
        ).fetchone()
        grezzo = row[0] if row else ""
        print("---", cid, "grezzo", len(grezzo))
        doms = sorted(inventario_domini_sintomatici(grezzo) or [])
        conc = inventario_concomitanti_da_grezzo(grezzo) or {}
        print("domini inventario", doms[:12], "n=", len(doms))
        print("concomitanti", sorted(conc.keys()))
        hint = build_browser_inventory_hint(grezzo)
        print("hint chars", len(hint), "has DOMINI", "DOMINI OBBLIGATORI" in hint)
        if cid == 194:
            # Stub lean tipo analisi 481 (no dump 70k)
            stub = (
                "La paziente si presenta per instabilita, pressione alla testa e "
                "disagio cervicale dopo manipolazione. Dolore alla spalla destra "
                "dopo sollevamento di un peso."
            )
            soap = {"subjective": {"descrizione_sintomi": stub, "storia_clinica": ""}}
        else:
            # 153: S gia ricca-ish — non deve esplodere a monologo
            dump = (
                "Viene per dolori cervicali notturni da un anno e mezzo. "
                "Riferisce inoltre dolore dorso-lombare, fastidio alla spalla, "
                "parestesia della mano e difficolta nella masticazione. "
                "Ha gia intrapreso un percorso di cure con ortopedico e fisioterapia."
            )
            soap = {"subjective": {"descrizione_sintomi": dump, "storia_clinica": ""}}
        apply_browser_s_anti_shrink(soap, grezzo)
        ds = soap["subjective"]["descrizione_sintomi"]
        low = ds.lower()
        print(
            "ds_len",
            len(ds),
            "capped",
            soap.get("_soap_ds_hard_capped"),
            "anti_shrink",
            soap.get("_soap_browser_s_anti_shrink"),
            "conc_added",
            soap.get("_soap_browser_s_anti_shrink_concomitanti"),
        )
        print(
            "no_io_vedo",
            "io vedo" not in low,
            "under_cap",
            len(ds) <= cap,
            "no_monologo",
            len(ds) < 5000,
        )
        if cid == 194:
            print(
                "has_formicol",
                "formicol" in low,
                "has_sonno",
                "sonno" in low or "stanchezz" in low,
                "has_orecch",
                "orecch" in low or "vibraz" in low,
            )
        print("ds_head", ds[:280].replace("\n", " "))


if __name__ == "__main__":
    main()
