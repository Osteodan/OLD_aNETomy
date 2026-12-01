"""
Trasferisce a un utente i pazienti legati all'admin (referente e/o creatore in clinica; creato_da in anagrafica).

DB clinico (pazienti, non eliminati): righe dove
  terapista_referente_id = id sorgente (come testo)  OR  creato_da = id sorgente (intero).

Per ogni riga aggiornata:
  - se il referente era la sorgente -> terapista_referente_id = id destinazione (testo)
  - se creato_da era la sorgente -> creato_da = id destinazione
  (non si assegna Osteodan come referente se il referente era un altro utente e solo creato_da era admin.)

pazienti_operatori_autorizzati: eliminate righe con operatore_id = sorgente (evita UNIQUE; il referente ha già accesso).

pazienti_anagrafica: creato_da sorgente -> destinazione dove creato_da = sorgente.

Uso ( dalla root del progetto ):
  python scripts/trasferisci_pazienti_da_admin_a_utente.py
  python scripts/trasferisci_pazienti_da_admin_a_utente.py --apply
  python scripts/trasferisci_pazienti_da_admin_a_utente.py --da admin --a Osteodan --apply
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from core.config import Config  # noqa: E402


def _resolve_user_id(conn: sqlite3.Connection, username: str) -> int | None:
    cur = conn.cursor()
    cur.execute(
        "SELECT id FROM utenti WHERE LOWER(TRIM(username)) = LOWER(TRIM(?)) LIMIT 1",
        (username,),
    )
    row = cur.fetchone()
    return int(row[0]) if row else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Trasferisce pazienti da un utente sorgente a un referente.")
    parser.add_argument("--da", dest="da_username", default="admin", help="Username sorgente (default: admin)")
    parser.add_argument("--a", dest="a_username", default="Osteodan", help="Username destinazione (default: Osteodan)")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Esegue gli UPDATE/DELETE; senza questo flag è solo anteprima.",
    )
    args = parser.parse_args()

    clinica_path = Config.DB_PATH
    anag_path = Config.ANAGRAFICA_DB_PATH

    conn_c = sqlite3.connect(clinica_path)
    try:
        uid_da = _resolve_user_id(conn_c, args.da_username)
        uid_a = _resolve_user_id(conn_c, args.a_username)
    finally:
        conn_c.close()

    if uid_da is None:
        print(f"ERRORE: utente sorgente «{args.da_username}» non trovato in {clinica_path}")
        return 1
    if uid_a is None:
        print(f"ERRORE: utente destinazione «{args.a_username}» non trovato in {clinica_path}")
        return 1
    if uid_da == uid_a:
        print("ERRORE: sorgente e destinazione coincidono.")
        return 1

    s_da, s_a = str(uid_da), str(uid_a)

    where = """
        data_eliminazione IS NULL
        AND (
            TRIM(CAST(terapista_referente_id AS TEXT)) = TRIM(?)
            OR creato_da = ?
        )
    """

    conn = sqlite3.connect(clinica_path)
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT id, terapista_referente_id, creato_da FROM pazienti WHERE {where}", (s_da, uid_da))
        pazienti_rows = cur.fetchall()

        cur.execute(
            "SELECT COUNT(*) FROM pazienti_operatori_autorizzati WHERE operatore_id = ?",
            (uid_da,),
        )
        n_poa = cur.fetchone()[0]
    finally:
        conn.close()

    codici = [r[0] for r in pazienti_rows]
    print(f"DB clinica: {clinica_path}")
    print(f"DB anagrafica: {anag_path}")
    print(f"Sorgente: {args.da_username} (id={uid_da}) -> Destinazione: {args.a_username} (id={uid_a})")
    print(f"Pazienti coinvolti (clinica): {len(codici)}")
    for r in pazienti_rows[:50]:
        print(f"  - {r[0]}  referente={r[1]!r}  creato_da={r[2]!r}")
    if len(pazienti_rows) > 50:
        print(f"  ... e altri {len(pazienti_rows) - 50}")
    print(f"Righe pazienti_operatori_autorizzati con operatore_id={uid_da}: {n_poa}")

    if not args.apply:
        print("\nAnteprima sola. Per applicare: aggiungi --apply")
        return 0

    conn = sqlite3.connect(clinica_path)
    try:
        cur = conn.cursor()
        cur.execute(
            f"""
            UPDATE pazienti
            SET
                terapista_referente_id = CASE
                    WHEN TRIM(CAST(terapista_referente_id AS TEXT)) = TRIM(?) THEN ?
                    ELSE terapista_referente_id
                END,
                creato_da = CASE
                    WHEN creato_da = ? THEN ?
                    ELSE creato_da
                END
            WHERE {where}
            """,
            (s_da, s_a, uid_da, uid_a, s_da, uid_da),
        )
        upd_p = cur.rowcount
        cur.execute("DELETE FROM pazienti_operatori_autorizzati WHERE operatore_id = ?", (uid_da,))
        del_poa = cur.rowcount
        conn.commit()
        print(f"\nClinica: aggiornati {upd_p} pazienti; rimosse {del_poa} autorizzazioni operatore (sorgente).")
    finally:
        conn.close()

    if not Path(anag_path).exists():
        print(f"Anagrafica: file assente ({anag_path}), salto.")
        return 0

    conn_a = sqlite3.connect(anag_path)
    try:
        cur = conn_a.cursor()
        cur.execute(
            """
            UPDATE pazienti_anagrafica
            SET creato_da = ?, data_ultimo_aggiornamento = CURRENT_TIMESTAMP
            WHERE data_eliminazione IS NULL AND creato_da = ?
            """,
            (uid_a, uid_da),
        )
        upd_a = cur.rowcount
        conn_a.commit()
        print(f"Anagrafica: aggiornate {upd_a} righe (creato_da {uid_da} -> {uid_a}).")
    finally:
        conn_a.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
