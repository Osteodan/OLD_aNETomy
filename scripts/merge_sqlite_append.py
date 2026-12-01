"""
Unisce dati di un secondo SQLite nel database target (stesse tabelle / schema compatibile).

Strategia: INSERT OR IGNORE — per ogni tabella comune, inserisce dal sorgente solo le righe
che non violano PRIMARY KEY o vincoli UNIQUE già presenti nel target.

- Se i due DB hanno gli stessi id (stesso paziente/utente con stesso PK), **vince il target**:
  la riga del sorgente viene ignorata.
- Se gli id sono **disgiunti** (es. due installazioni separate), in pratica sommi tutto.

Uso (dalla root del progetto):
    python scripts/merge_sqlite_append.py data/anetomy_database.db "D:\\percorso\\altro.db"
    python scripts/merge_sqlite_append.py data/anetomy_database.db altro.db --dry-run
    python scripts/merge_sqlite_append.py data/anetomy_database.db altro.db --yes

Prima copia il target in backups/ (nome con timestamp). Chiudi Streamlit prima di eseguire.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# Ordine preferito (tabelle referenziate prima); il resto segue l'ordine alfabetico.
_PRIORITY = (
    "utenti",
    "pazienti",
    "sessioni_utenti",
    "colloqui",
    "analisi",
)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _sql_string_literal(path: str) -> str:
    return "'" + path.replace("'", "''") + "'"


def _list_user_tables(cursor: sqlite3.Cursor) -> list[str]:
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    return [row[0] for row in cursor.fetchall()]


def _table_columns(cursor: sqlite3.Cursor, table: str) -> dict[str, tuple]:
    cursor.execute(f"PRAGMA table_info({_quote_ident(table)})")
    return {col[1]: col for col in cursor.fetchall()}


def _sort_tables(names: list[str]) -> list[str]:
    prio_set = set(_PRIORITY)
    first = [t for t in _PRIORITY if t in names]
    rest = sorted(t for t in names if t not in prio_set)
    return first + rest


def backup_target(target: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = backup_dir / f"anetomy_pre_merge_{ts}.db"
    shutil.copy2(target, out)
    return out


def merge_append(
    target_path: str,
    source_path: str,
    *,
    dry_run: bool = False,
    backup_dir: str = "backups",
) -> tuple[int, list[str]]:
    target = Path(target_path).resolve()
    source = Path(source_path).resolve()

    if not target.is_file():
        raise FileNotFoundError(f"Target non trovato: {target}")
    if not source.is_file():
        raise FileNotFoundError(f"Sorgente non trovato: {source}")
    if target.resolve() == source.resolve():
        raise ValueError("Target e sorgente devono essere file diversi.")

    messages: list[str] = []
    total_insert_attempts = 0
    cur: sqlite3.Cursor | None = None

    if dry_run:
        ro_uri = target.as_uri() + "?mode=ro"
        conn = sqlite3.connect(ro_uri, uri=True)
    else:
        backup_path = backup_target(target, Path(backup_dir))
        messages.append(f"[BACKUP] Target copiato in: {backup_path}")
        conn = sqlite3.connect(str(target))

    try:
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=OFF")

        src_path = source.resolve().as_posix()
        cur.execute(f"ATTACH DATABASE {_sql_string_literal(src_path)} AS src")

        target_tables = set(_list_user_tables(cur))
        cur.execute(
            "SELECT name FROM src.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        source_tables = {row[0] for row in cur.fetchall()}
        common = target_tables & source_tables
        missing_in_source = sorted(target_tables - source_tables)
        missing_in_target = sorted(source_tables - target_tables)

        if missing_in_source:
            messages.append(
                f"[INFO] Tabelle solo nel target (saltate): {', '.join(missing_in_source[:20])}"
                + (" ..." if len(missing_in_source) > 20 else "")
            )
        if missing_in_target:
            messages.append(
                f"[INFO] Tabelle solo nel sorgente (saltate): {', '.join(missing_in_target[:20])}"
                + (" ..." if len(missing_in_target) > 20 else "")
            )

        ordered = _sort_tables(sorted(common))

        for table in ordered:
            tcols = _table_columns(cur, table)
            cur.execute(f"PRAGMA src.table_info({_quote_ident(table)})")
            scols = {col[1]: col for col in cur.fetchall()}
            common_cols = sorted(set(tcols) & set(scols))
            if not common_cols:
                messages.append(f"[SKIP] {table}: nessuna colonna comune")
                continue

            cols_sql = ", ".join(_quote_ident(c) for c in common_cols)
            q = (
                f"INSERT OR IGNORE INTO main.{_quote_ident(table)} ({cols_sql}) "
                f"SELECT {cols_sql} FROM src.{_quote_ident(table)}"
            )

            if dry_run:
                cur.execute(f"SELECT COUNT(*) FROM src.{_quote_ident(table)}")
                n = cur.fetchone()[0]
                total_insert_attempts += n
                messages.append(f"[DRY-RUN] {table}: fino a {n} righe dal sorgente (INSERT OR IGNORE)")
            else:
                cur.execute(q)
                total_insert_attempts += cur.rowcount if cur.rowcount >= 0 else 0
                messages.append(f"[OK] {table}: statement eseguito (rowcount={cur.rowcount})")

        if not dry_run:
            conn.commit()
        cur.execute("PRAGMA foreign_keys=ON")
    finally:
        if cur is not None:
            try:
                cur.execute("DETACH DATABASE src")
            except sqlite3.Error:
                pass
        conn.close()

    return total_insert_attempts, messages


def main() -> int:
    p = argparse.ArgumentParser(description="Append dati da un DB SQLite a un altro (INSERT OR IGNORE).")
    p.add_argument("target", help="Database da arricchire (es. data/anetomy_database.db)")
    p.add_argument("source", help="Database da cui leggere le righe aggiuntive")
    p.add_argument("--dry-run", action="store_true", help="Solo lettura: nessuna modifica al target")
    p.add_argument("--yes", "-y", action="store_true", help="Salta conferma interattiva")
    p.add_argument("--backup-dir", default="backups", help="Cartella backup del target (default: backups)")
    args = p.parse_args()

    for line in [
        "=" * 70,
        "MERGE SQLite — INSERT OR IGNORE (stesso schema tabelle consigliato)",
        "=" * 70,
        f"Target:  {os.path.abspath(args.target)}",
        f"Sorgente: {os.path.abspath(args.source)}",
        f"Dry-run: {args.dry_run}",
        "",
        "Se gli stessi id esistono in entrambi, restano le righe del TARGET.",
        "=" * 70,
    ]:
        print(line)

    if not args.dry_run and not args.yes:
        try:
            r = input("\nProcedere? (s/n): ").strip().lower()
            if r != "s":
                print("[ANNULLATO]")
                return 1
        except (EOFError, KeyboardInterrupt):
            print("\n[ANNULLATO]")
            return 1

    try:
        _, msgs = merge_append(
            args.target,
            args.source,
            dry_run=args.dry_run,
            backup_dir=args.backup_dir,
        )
    except Exception as e:
        print(f"\n[ERRORE] {e}")
        return 1

    for m in msgs:
        print(m)
    print("\n[FATTO]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
