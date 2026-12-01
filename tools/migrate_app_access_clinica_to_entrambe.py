"""
Aggiorna utenti attivi da solo-Clinica ad accesso Clinica + Anagrafica (app_access = 'entrambe').

La vecchia installazione non aveva App Anagrafica: gli utenti restano con default 'clinica'
e il gate / login Anagrafica rifiutano l'accesso. Questo script allinea i permessi al pacchetto unificato.

Esegue backup in backups/ prima di modificare. Chiudi Streamlit prima di lanciare.

Uso (dalla root del progetto):
    python tools/migrate_app_access_clinica_to_entrambe.py
    python tools/migrate_app_access_clinica_to_entrambe.py --dry-run
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="Solo SELECT, nessun UPDATE")
    args = p.parse_args()

    root = Path(__file__).resolve().parent.parent
    db_path = root / "data" / "anetomy_database.db"
    if not db_path.is_file():
        print(f"[ERRORE] Database non trovato: {db_path}")
        return 1

    backup_dir = root / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = backup_dir / f"anetomy_database_before_app_access_{ts}.db"

    if not args.dry_run:
        shutil.copy2(db_path, backup_file)
        print(f"[BACKUP] {backup_file}")

    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, username, COALESCE(app_access, 'clinica')
            FROM utenti
            WHERE attivo = 1
              AND (app_access IS NULL OR app_access = 'clinica')
            ORDER BY id
            """
        )
        rows = cur.fetchall()
        print(f"Utenti attivi con solo accesso Clinica da aggiornare: {len(rows)}")
        for uid, uname, acc in rows:
            print(f"  id={uid} username={uname!r} app_access={acc!r} -> entrambe")

        if args.dry_run:
            print("[DRY-RUN] Nessuna modifica.")
            return 0

        cur.execute(
            """
            UPDATE utenti
            SET app_access = 'entrambe'
            WHERE attivo = 1
              AND (app_access IS NULL OR app_access = 'clinica')
            """
        )
        n = cur.rowcount
        conn.commit()
        print(f"[OK] Aggiornate {n} righe (app_access = 'entrambe').")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
