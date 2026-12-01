# -*- coding: utf-8 -*-
"""Ripara gli Step 1 / SOAP degenerati applicando la regola generale anti-degenerazione.

Sicuro per default (dry-run): mostra cosa cambierebbe. Con `--apply` scrive sul DB.
Bonifica SOLO le stringhe degenerate/artefatte; le altre restano identiche (no-op),
quindi è validabile come regola generale che non danneggia gli output sani.

Uso:
    python tools/ripara_step1_degenerati.py            # dry-run (default)
    python tools/ripara_step1_degenerati.py --apply    # scrive sul DB
"""
from __future__ import annotations

import argparse
import json
import sys

sys.path.insert(0, ".")

from core.config import Config
from core.database import DatabaseManager
from core.step1_sanitize import is_degenerate, sanitize_step1_narrativa


def _walk_sanitize(obj):
    """Ritorna (nuovo_obj, n_modifiche): bonifica ogni stringa degenerata/artefatta nel JSON."""
    n = 0
    if isinstance(obj, str):
        new, changed = sanitize_step1_narrativa(obj)
        return new, (1 if changed else 0)
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            nv, c = _walk_sanitize(v)
            out[k] = nv
            n += c
        return out, n
    if isinstance(obj, list):
        out_l = []
        for v in obj:
            nv, c = _walk_sanitize(v)
            out_l.append(nv)
            n += c
        return out_l, n
    return obj, 0


def ripara(apply: bool) -> None:
    db = DatabaseManager(Config.DB_PATH)
    print(f"DB: {Config.DB_PATH}  |  modalita: {'APPLY' if apply else 'DRY-RUN'}")

    # 1) Colloqui: testo_colloquio_pulito (Step 1)
    n_coll = 0
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("SELECT id, testo_colloquio_pulito FROM colloqui WHERE testo_colloquio_pulito IS NOT NULL")
        rows = cur.fetchall()
    for cid, testo in rows:
        new, changed = sanitize_step1_narrativa(testo or "")
        if changed:
            n_coll += 1
            print(f"  [colloqui {cid}] pulito {len(testo)} -> {len(new)} char "
                  f"(degenerato={is_degenerate(testo)})")
            if apply:
                with db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute("UPDATE colloqui SET testo_colloquio_pulito = ? WHERE id = ?", (new, cid))
                    conn.commit()

    # 2) Analisi: bonifica ogni stringa degenerata nel JSON SOAP
    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(analisi)")
        cols = [r[1] for r in cur.fetchall()]
    soap_col = next((c for c in ("analisi_soap", "soap", "soap_json", "risultato_soap") if c in cols), None)
    n_an = 0
    if soap_col:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(f"SELECT id, {soap_col} FROM analisi WHERE {soap_col} IS NOT NULL")
            rows = cur.fetchall()
        for aid, blob in rows:
            try:
                soap = json.loads(blob) if isinstance(blob, str) else blob
            except Exception:
                continue
            new_soap, nmod = _walk_sanitize(soap)
            if nmod:
                n_an += 1
                print(f"  [analisi {aid}] {nmod} campo/i SOAP bonificati")
                if apply:
                    with db.get_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            f"UPDATE analisi SET {soap_col} = ? WHERE id = ?",
                            (json.dumps(new_soap, ensure_ascii=False), aid),
                        )
                        conn.commit()

    print(f"\nRisultato: colloqui da riparare={n_coll}, analisi da riparare={n_an}")
    if not apply and (n_coll or n_an):
        print("DRY-RUN: nessuna modifica scritta. Rilancia con --apply per applicare.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    ripara(args.apply)
