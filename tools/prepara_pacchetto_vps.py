"""
Prepara una cartella **completa** (clone del progetto) da testare in locale e poi caricare sulla VPS.

Copia codice, requirements, api/gate, script, docs, dati in data/, loghi, contratti, backup, .streamlit
(esclusi venv, __pycache__, .git, cache di test).

Uso (dalla root del progetto):
    python tools/prepara_pacchetto_vps.py
    python tools/prepara_pacchetto_vps.py --out "D:\\percorso\\aNETomy_release"
    python tools/prepara_pacchetto_vps.py --dry-run
    python tools/prepara_pacchetto_vps.py --force   # sovrascrive la cartella --out se esiste

Dopo la copia:
  1. cd nella cartella generata
  2. python -m venv venv && venv\\Scripts\\activate  (Windows)
  3. pip install -r requirements.txt
  4. Verifica .streamlit/secrets.toml (o copia da questa macchina)
  5. Test: python tools/launcher_unified.py  → http://127.0.0.1:8000
  6. Zip della cartella e upload sulla VPS
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Directory / pattern da non copiare (ambiente di sviluppo)
_SKIP_DIR_NAMES = frozenset({
    ".git",
    ".cursor",
    ".vscode",
    ".idea",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "htmlcov",
    ".tox",
    "venv",
    "env",
    ".venv",
    "node_modules",
    "dist",
    "build",
    ".eggs",
    "eggs",
})


def _ignore(dirpath: str, names: list[str]) -> set[str]:
    """Callback per shutil.copytree."""
    skip: set[str] = set()
    base = Path(dirpath)
    for name in names:
        p = base / name
        if name in _SKIP_DIR_NAMES:
            skip.add(name)
            continue
        if name.startswith("venv"):
            skip.add(name)
            continue
        if name.endswith(".egg-info"):
            skip.add(name)
            continue
        if p.is_dir() and name == "site-packages":
            skip.add(name)
            continue
    return skip


def main() -> int:
    ap = argparse.ArgumentParser(description="Prepara pacchetto completo per VPS / test locale.")
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Cartella destinazione (default: parent/ aNETomy_Clinica_e_Anagrafica_VPS_<data>)",
    )
    ap.add_argument("--dry-run", action="store_true", help="Mostra solo destinazione e termina.")
    ap.add_argument(
        "--force",
        action="store_true",
        help="Se --out esiste già, eliminala prima di copiare.",
    )
    args = ap.parse_args()

    if args.out is None:
        parent = ROOT.parent
        stamp = datetime.now().strftime("%Y%m%d")
        dest = parent / f"aNETomy_Clinica_e_Anagrafica_VPS_{stamp}"
    else:
        dest = args.out.expanduser().resolve()

    print(f"Sorgente:  {ROOT}")
    print(f"Destinazione: {dest}")

    if args.dry_run:
        print("[DRY-RUN] Nessuna copia eseguita.")
        return 0

    if dest.exists():
        if not args.force:
            print(
                "[ERRORE] La cartella destinazione esiste già. Usa --force per sovrascrivere.",
                file=sys.stderr,
            )
            return 1
        shutil.rmtree(dest)

    dest.parent.mkdir(parents=True, exist_ok=True)

    shutil.copytree(ROOT, dest, ignore=_ignore, dirs_exist_ok=False)

    # Rimuovi eventuali __pycache__ residui se copytree ne ha saltati alcuni in nested (copytree ignora top-level names only per callback - actually the ignore is called for each dir - good)

    print("[OK] Copia completata.")
    print()
    print("--- Prossimi passi (test locale) ---")
    print(f"  cd /d \"{dest}\"")
    print("  python -m venv venv")
    print("  venv\\Scripts\\activate")
    print("  pip install -r requirements.txt")
    print("  :: Assicurati che .streamlit\\secrets.toml esista (copiato se era presente nel workspace).")
    print("  python tools\\launcher_unified.py")
    print("  :: Browser: http://127.0.0.1:8000")
    print()
    print("--- Deploy VPS ---")
    print("  Comprimi la cartella in uno zip (o rsync/scp) e carica sul server;")
    print("  sul server: venv, pip install, systemd o screen per Streamlit x2 + uvicorn gate.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
