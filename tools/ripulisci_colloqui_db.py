#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pulisce referti colloquio invalidi (copia del grezzo) lasciando grezzo + pulito NULL.
Dopo: rieseguire analisi AI per ogni colloquio interessato.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.colloquio_archivio_testi import (
    referto_valido_per_archivio,
    testo_grezzo,
    testo_pulito,
)
from core.config import Config
from core.database import DatabaseManager


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paziente-id", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    db = DatabaseManager(Config.DB_PATH)
    q = """
        SELECT id, paziente_id, testo_colloquio, testo_colloquio_grezzo,
               testo_colloquio_pulito, testo_colloquio_pulito_verificato
        FROM colloqui
    """
    params: tuple = ()
    if args.paziente_id:
        q += " WHERE paziente_id = ?"
        params = (args.paziente_id,)

    n_reset = 0
    with db.get_connection() as conn:
        cur = conn.cursor()
        for row in cur.execute(q, params):
            cid, pid, testo, grezzo, pulito, ver = row
            if int(ver or 0):
                continue
            coll = {
                "testo_colloquio": testo,
                "testo_colloquio_grezzo": grezzo,
                "testo_colloquio_pulito": pulito,
            }
            g = testo_grezzo(coll) or (testo or "").strip()
            p = (pulito or "").strip()
            if not p:
                continue
            ok, msg = referto_valido_per_archivio(g, p)
            if ok:
                continue
            n_reset += 1
            print(f"colloquio {cid} ({pid}): reset pulito — {msg}")
            if not args.dry_run:
                cur.execute(
                    """
                    UPDATE colloqui
                    SET testo_colloquio = ?,
                        testo_colloquio_grezzo = COALESCE(NULLIF(TRIM(testo_colloquio_grezzo), ''), ?),
                        testo_colloquio_pulito = NULL,
                        testo_colloquio_pulito_verificato = 0
                    WHERE id = ?
                    """,
                    (g, g, cid),
                )
        if not args.dry_run:
            conn.commit()

    print(f"{'[dry-run] ' if args.dry_run else ''}Referti invalidi azzerati: {n_reset}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
