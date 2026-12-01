"""
Prepara una cartella **solo codice** da caricare sulla VPS (senza dati paziente,
DB, secrets, backup, test, clutter di sviluppo).

Uso (dalla root del progetto):
    python tools/prepara_upload_codice_vps.py
    python tools/prepara_upload_codice_vps.py --out "D:\\percorso\\aNETomy_VPS_upload"
    python tools/prepara_upload_codice_vps.py --dry-run
    python tools/prepara_upload_codice_vps.py --force

Destinazione default (sibling sul Desktop):
    ../aNETomy_VPS_upload_YYYYMMDD
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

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
    "tests",
    "backups",
    "logos_personalizzati",  # upload utente / tenant
})

# Prefissi cartelle clutter in root (e sotto-path omonimi di audit)
_SKIP_DIR_PREFIXES = (
    "_audit",
    "_audit_tmp",
    "_audit_s_tmp",
    "_tmp",
    "_cmp",
    "_scan",
    "_rollback",
)

# File root / ovunque da non includere
_SKIP_FILE_EXACT = frozenset({
    "secrets.toml",
    "_assist_key.txt",
    "_w.py",
    "pytest_out.txt",
    "poster finale.jpg",
    "poster finale.png",
})

_SKIP_FILE_PREFIXES = (
    "_audit",
    "_tmp",
    "_cmp",
    "_scan",
    "_u",
    "_t",
    "_out_",
    "_subs",
    "_compare",
    "tmp_",
)

_SKIP_FILE_GLOBS = (
    "tmp_*.json",
    "_tmp_*.json",
    "_tmp_*.py",
    "_audit*",
    "_cmp*",
    "_scan*",
    "_u*.txt",
    "_t*.txt",
    "_out_*.txt",
)

# Dir top-level da includere sempre (whitelist + filtri interni)
_INCLUDE_TOP_DIRS = frozenset({
    "api",
    "application",
    "core",
    "ui",
    "services",
    "models",
    "features",
    "clinical_dialogue_core",
    "reingegnerizzazione_v2",
    "templates",
    "scripts",
    "tools",
    "static",
    "logos_brand",
    "deploy",
    "docs",
    "launchers",
    ".streamlit",
    "data",
    "consensi_firmati",
    "contratti_firmati",
    "logs",
})

# File top-level da includere (whitelist + pattern utili)
_INCLUDE_TOP_FILES = frozenset({
    "app.py",
    "app_anagrafica.py",
    "requirements.txt",
    "README_DEPLOY.md",
    "README_VPS_CARICAMENTO.md",
    "ISTRUZIONI_DEPLOY.txt",
    "NON_SINCRONIZZARE.txt",
    "FILES_DA_AGGIORNARE_VPS.md",
    ".gitignore",
    ".gitattributes",
    "mappature_nodi_specifici.json",
    "CORPO_UMANO.jpg",  # asset body-map usato in produzione
})

_INCLUDE_TOP_FILE_GLOBS = (
    "README*.md",
    "GUIDA*.md",
    "MANUALE*.md",
    "QUICK_REFERENCE*.md",
    "GERARCHIA*.md",
    "PRESENTAZIONE*.md",
)

# data/: solo struttura + classifications (+ eventuali config non-paziente)
_DATA_KEEP_EXACT = frozenset({
    ".gitkeep",
    "README.md",
    "gemini_pricing.json",
})
_DATA_KEEP_DIRS = frozenset({
    "classifications",
    "ts_specs",
})
_DATA_SKIP_FILES = frozenset({
    "anetomy_database.db",
    "anetomy_anagrafica.db",
})


def _match_any_glob(name: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)


def _is_skip_dir_name(name: str) -> bool:
    if name in _SKIP_DIR_NAMES:
        return True
    if name.startswith("venv"):
        return True
    if name.endswith(".egg-info"):
        return True
    if name.startswith(_SKIP_DIR_PREFIXES):
        return True
    return False


def _is_skip_file_name(name: str) -> bool:
    if name in _SKIP_FILE_EXACT:
        return True
    if name.endswith(".pyc") or name.endswith(".pyo"):
        return True
    if name.endswith(".db") or name.endswith(".sqlite") or name.endswith(".sqlite3"):
        # classifications/*.sqlite (ICD) è gestito sotto data/classifications
        # — qui è un default; override in _ignore_for_data
        pass
    if name.startswith(_SKIP_FILE_PREFIXES) and name not in _INCLUDE_TOP_FILES:
        # evita di tagliare tools/ che non matchano questi prefissi tipici root
        if name.startswith(("_audit", "_tmp", "_cmp", "_scan", "tmp_")):
            return True
        if _match_any_glob(name, ("_u*.txt", "_t*.txt", "_out_*.txt")):
            return True
    if _match_any_glob(name, _SKIP_FILE_GLOBS):
        return True
    if name.lower().startswith("poster finale"):
        return True
    return False


def _rel_parts(dirpath: Path) -> tuple[str, ...]:
    try:
        return dirpath.resolve().relative_to(ROOT.resolve()).parts
    except ValueError:
        return ()


def _ignore(dirpath: str, names: list[str]) -> set[str]:
    """Callback shutil.copytree: esclusioni solide per pacchetto code-only."""
    skip: set[str] = set()
    base = Path(dirpath)
    parts = _rel_parts(base)
    depth = len(parts)

    # Root: whitelist
    if depth == 0:
        for name in names:
            p = base / name
            if p.is_dir():
                if name not in _INCLUDE_TOP_DIRS or _is_skip_dir_name(name):
                    skip.add(name)
                continue
            # file
            if name in _INCLUDE_TOP_FILES:
                continue
            if _match_any_glob(name, _INCLUDE_TOP_FILE_GLOBS) and not _is_skip_file_name(name):
                continue
            # loghi brand / partner in root (non poster)
            low = name.lower()
            if low.endswith((".png", ".jpg", ".jpeg", ".pdf", ".svg", ".webp")) and (
                low.startswith("logo") or low.startswith("loghi")
            ):
                if "poster" not in low:
                    continue
            skip.add(name)
        return skip

    top = parts[0] if parts else ""

    # .streamlit: no secrets.toml
    if top == ".streamlit":
        for name in names:
            if name == "secrets.toml" or _is_skip_dir_name(name) or _is_skip_file_name(name):
                skip.add(name)
        return skip

    # data/: classifications + struttura minima
    if top == "data":
        return _ignore_data(base, parts, names)

    # consensi / contratti: solo README / .gitkeep
    if top in ("consensi_firmati", "contratti_firmati"):
        for name in names:
            p = base / name
            if p.is_dir():
                skip.add(name)
                continue
            if name not in (".gitkeep", "README.md"):
                skip.add(name)
        return skip

    # logs: solo .gitkeep
    if top == "logs":
        for name in names:
            if name != ".gitkeep":
                skip.add(name)
        return skip

    # resto: skip cache / clutter / db paziente accidentali
    for name in names:
        p = base / name
        if p.is_dir():
            if _is_skip_dir_name(name) or name == "site-packages":
                skip.add(name)
            continue
        if name in _DATA_SKIP_FILES:
            skip.add(name)
            continue
        if _is_skip_file_name(name):
            # eccezione: sqlite ICD sotto classifications
            if top == "data" and "classifications" in parts and name.endswith(
                (".sqlite", ".sqlite3", ".csv")
            ):
                continue
            skip.add(name)
    return skip


def _ignore_data(base: Path, parts: tuple[str, ...], names: list[str]) -> set[str]:
    skip: set[str] = set()
    # data/ (depth 1 sotto root → parts=('data',))
    if parts == ("data",):
        for name in names:
            p = base / name
            if p.is_dir():
                if name not in _DATA_KEEP_DIRS or _is_skip_dir_name(name):
                    skip.add(name)
                continue
            if name in _DATA_KEEP_EXACT:
                continue
            if name in _DATA_SKIP_FILES or name.endswith((".db",)):
                skip.add(name)
                continue
            if name.startswith("SOAP_") or name.startswith("_audit"):
                skip.add(name)
                continue
            if _is_skip_file_name(name):
                skip.add(name)
                continue
            # altri json/status/fatture: fuori
            skip.add(name)
        return skip

    # data/classifications/** o data/ts_specs/**
    for name in names:
        p = base / name
        if p.is_dir():
            if _is_skip_dir_name(name):
                skip.add(name)
            continue
        if name in _DATA_SKIP_FILES or name.endswith(".db"):
            # ICD sqlite sotto classifications è OK
            if "classifications" in parts and name.endswith((".sqlite", ".sqlite3")):
                continue
            skip.add(name)
            continue
        if _is_skip_file_name(name):
            if "classifications" in parts and name.endswith(
                (".sqlite", ".sqlite3", ".csv", ".md")
            ):
                continue
            skip.add(name)
    return skip


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} GB"


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Prepara pacchetto SOLO CODICE per upload VPS (no DB/secrets/dati)."
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Cartella destinazione (default: sibling aNETomy_VPS_upload_YYYYMMDD)",
    )
    ap.add_argument("--dry-run", action="store_true", help="Mostra destinazione e termina.")
    ap.add_argument(
        "--force",
        action="store_true",
        help="Se --out esiste già, eliminala prima di copiare.",
    )
    args = ap.parse_args()

    if args.out is None:
        stamp = datetime.now().strftime("%Y%m%d")
        dest = ROOT.parent / f"aNETomy_VPS_upload_{stamp}"
    else:
        dest = args.out.expanduser().resolve()

    print(f"Sorgente:     {ROOT}")
    print(f"Destinazione: {dest}")
    print("Modalità:     code-only (no DB, no secrets.toml, no backup, no test)")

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

    # Sicurezza post-copia: rimuovi secrets se per qualche motivo fossero passati
    leaked = dest / ".streamlit" / "secrets.toml"
    if leaked.exists():
        leaked.unlink()
        print("[WARN] Rimosso secrets.toml accidentalmente copiato.")

    for db_name in ("anetomy_database.db", "anetomy_anagrafica.db"):
        dbp = dest / "data" / db_name
        if dbp.exists():
            dbp.unlink()
            print(f"[WARN] Rimosso {db_name} accidentalmente copiato.")

    size = _dir_size_bytes(dest)
    n_files = sum(1 for p in dest.rglob("*") if p.is_file())

    print()
    print("[OK] Pacchetto code-only pronto.")
    print(f"  Path:   {dest}")
    print(f"  Size:   {_fmt_size(size)} ({n_files} file)")
    print()
    print("--- Checklist upload VPS ---")
    print("  1. Carica il contenuto di questa cartella su /home/ubuntu/MiniApp/aNETomy")
    print("  2. NON sovrascrivere: data/ (DB/pazienti), .streamlit/secrets.toml,")
    print("     backups/, consensi_firmati/, contratti_firmati/")
    print("  3. Sul server: source venv && pip install -r requirements.txt")
    print("  4. Riavvia servizi (Streamlit clinica/anagrafica + API gate)")
    print("  5. Verifica che secrets.toml e i DB restino quelli di produzione")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
