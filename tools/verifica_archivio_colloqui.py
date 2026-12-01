#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Verifica archivio colloqui grezzo vs referto AI (Step 1)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.colloquio_archivio_testi import (
    arricchisci_colloquio,
    ha_referto_ai,
    pulizia_verificata,
    referto_ha_struttura_cartella,
    referto_per_ui,
    referto_simile_a_grezzo,
    referto_valido_per_archivio,
    testo_grezzo,
    testo_pulito,
)
from core.config import Config
from core.database import DatabaseManager


def main(paziente_id: str = "P-E97CE6") -> int:
    db = DatabaseManager(Config.DB_PATH)
    print(f"DB: {Config.DB_PATH}\n")
    print(f"=== Verifica colloqui paziente {paziente_id} ===\n")

    with db.get_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, data_colloquio, data_analisi,
                   LENGTH(COALESCE(testo_colloquio_grezzo, testo_colloquio, '')) AS len_g,
                   LENGTH(COALESCE(testo_colloquio_pulito, '')) AS len_p,
                   testo_colloquio_pulito_verificato,
                   testo_colloquio_grezzo, testo_colloquio_pulito, testo_colloquio
            FROM colloqui
            WHERE paziente_id = ?
            ORDER BY data_colloquio
            """,
            (paziente_id,),
        )
        rows = cur.fetchall()

    if not rows:
        print("Nessun colloquio trovato per questo paziente.")
        return 1

    problemi = 0
    ok_referti = 0
    da_rianalizzare = []

    for row in rows:
        cid, data_c, data_a, len_g, len_p, ver, grezzo_raw, pulito_raw, legacy = row
        coll = arricchisci_colloquio(
            {
                "id": cid,
                "testo_colloquio_grezzo": grezzo_raw,
                "testo_colloquio_pulito": pulito_raw,
                "testo_colloquio": legacy,
                "testo_colloquio_pulito_verificato": ver or 0,
            }
        )
        g = testo_grezzo(coll)
        p = testo_pulito(coll)
        verificato = pulizia_verificata(coll)
        analizzato = bool(data_a and str(data_a).strip() and str(data_a) != "None")

        print(f"--- Colloquio #{cid} | data {str(data_c)[:10]} | analizzato={analizzato} | verificato={verificato}")
        print(f"    grezzo: {len(g)} char | pulito: {len(p)} char")

        if verificato:
            if p and referto_ha_struttura_cartella(p):
                print("    OK: referto verificato e strutturato")
                ok_referti += 1
            else:
                print("    ATTENZIONE: verificato ma referto senza struttura ###")
                problemi += 1
            continue

        if not p:
            print("    STATO: referto AI assente (corretto se non ancora analizzato, o da rianalizzare)")
            if analizzato:
                da_rianalizzare.append(cid)
                problemi += 1
            continue

        simile = referto_simile_a_grezzo(g, p)
        strutt = referto_ha_struttura_cartella(p)
        ok, msg = referto_valido_per_archivio(g, p)

        print(f"    simile_a_grezzo={simile} | struttura_step1={strutt} | ha_referto_ai={ha_referto_ai(coll)}")
        if ok:
            print("    OK: referto Step 1 valido, in attesa verifica terapista")
            ok_referti += 1
            # anteprima referto
            for line in (p or "").splitlines()[:6]:
                print(f"      | {line[:100]}")
        else:
            print(f"    PROBLEMA: {msg}")
            problemi += 1
            da_rianalizzare.append(cid)
            if simile and len(g) > 0 and len(p) > 0:
                ratio = len(p) / max(len(g), 1)
                print(f"    (pulito sembra copia grezzo, ratio lunghezza ~{ratio:.2f})")

        ui = referto_per_ui(coll)
        if ui and not ok:
            print("    BUG UI: referto_per_ui mostrerebbe testo non valido")
        if not ui and ok:
            print("    BUG UI: referto valido ma referto_per_ui vuoto")

    print(f"\n=== Riepilogo ===")
    print(f"Colloqui totali: {len(rows)}")
    print(f"Referti OK: {ok_referti}")
    print(f"Problemi: {problemi}")
    if da_rianalizzare:
        print(f"Da rianalizzare (ID): {da_rianalizzare}")

    # pytest rapido
    import subprocess

    r = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_colloquio_archivio_testi.py", "-q"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    print(f"\n=== Test automatici ===\n{r.stdout}{r.stderr}")
    if r.returncode != 0:
        problemi += 1

    return 0 if problemi == 0 else 2


if __name__ == "__main__":
    pid = sys.argv[1] if len(sys.argv) > 1 else "P-E97CE6"
    raise SystemExit(main(pid))
