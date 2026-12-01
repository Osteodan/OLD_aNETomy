#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Normalizza un export OSIICS (CSV o primo foglio Excel) in CSV per lookup locale in app.

Il file di output usa sempre le colonne **codice** e **descrizione** (come l'indice ICD MMS).

Esempi:
  python tools/build_osiics_index.py --input "C:/Download/OSIICS16.xlsx"
  python tools/build_osiics_index.py --input "osiics.csv" --code-col "Code" --desc-col "Injury"

Output default: data/classifications/osiics_codes.csv
Override: --output path.csv
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "classifications" / "osiics_codes.csv"

try:
    import pandas as pd
except ImportError:
    print("Installa: pip install pandas openpyxl", file=sys.stderr)
    sys.exit(1)


def _norm_col(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _guess_code_desc_columns(df: pd.DataFrame) -> tuple[str, str]:
    """Individua colonne codice / descrizione da nomi o da contenuto."""
    cols = list(df.columns)
    norm_map = {_norm_col(c): c for c in cols}

    for k, v in (
        ("codice", "codice"),
        ("code", "code"),
        ("osiics", "osiics"),
        ("osiics code", "osiics code"),
        ("injury code", "injury code"),
    ):
        if k in norm_map:
            code_c = norm_map[k]
            break
    else:
        code_c = None

    for k, v in (
        ("descrizione", "descrizione"),
        ("description", "description"),
        ("title", "title"),
        ("injury", "injury"),
        ("injury type", "injury type"),
        ("label", "label"),
        ("diagnosis", "diagnosis"),
    ):
        if k in norm_map:
            desc_c = norm_map[k]
            break
    else:
        desc_c = None

    if code_c and desc_c and code_c != desc_c:
        return code_c, desc_c

    # Euristica sul contenuto
    best_code, best_score = None, -1.0
    for c in cols:
        s = df[c].astype(str).str.strip()
        sample = s.head(80)
        if sample.empty:
            continue
        pat = sample.str.match(r"^[A-Za-z][A-Za-z0-9]{1,12}$", na=False)
        score = float(pat.mean()) if len(sample) else 0.0
        if score > best_score and score >= 0.35:
            best_score = score
            best_code = c

    best_desc, best_len = None, -1.0
    for c in cols:
        if c == best_code:
            continue
        m = df[c].astype(str).str.strip().str.len().mean()
        if m > best_len and m >= 4:
            best_len = m
            best_desc = c

    if best_code and best_desc:
        return best_code, best_desc

    if len(cols) >= 2:
        return str(cols[0]), str(cols[1])
    raise SystemExit("Impossibile dedurre colonne: usa --code-col e --desc-col.")


def _parse_sheet_arg(s: str):
    """Indice numerico (0, 1, …) oppure nome foglio Excel."""
    t = str(s).strip()
    if not t:
        return 0
    if t.isdigit() or (t.startswith("-") and t[1:].isdigit()):
        return int(t)
    return t


def main() -> None:
    ap = argparse.ArgumentParser(description="Genera CSV lookup OSIICS per aNETomy")
    ap.add_argument("--input", "-i", required=True, help="File .csv, .xlsx o .xls")
    ap.add_argument(
        "--sheet",
        default="0",
        help='Foglio Excel: indice (es. 0) oppure nome (es. "OSIICS 16.0 codes by IOC cats")',
    )
    ap.add_argument("--output", "-o", type=Path, default=DEFAULT_OUT, help="CSV di output")
    ap.add_argument("--code-col", default=None, help="Nome colonna codice OSIICS")
    ap.add_argument("--desc-col", default=None, help="Nome colonna descrizione")
    args = ap.parse_args()

    inp = Path(args.input)
    if not inp.is_file():
        print(f"File non trovato: {inp}", file=sys.stderr)
        sys.exit(1)

    sheet = _parse_sheet_arg(args.sheet)

    suf = inp.suffix.lower()
    if suf in (".xlsx", ".xls"):
        df = pd.read_excel(inp, sheet_name=sheet, dtype=str)
    elif suf == ".csv":
        df = pd.read_csv(inp, dtype=str, encoding="utf-8", on_bad_lines="skip")
    else:
        print("Formato supportato: .csv .xlsx .xls", file=sys.stderr)
        sys.exit(1)

    if args.code_col and args.desc_col:
        code_c, desc_c = args.code_col, args.desc_col
        if code_c not in df.columns or desc_c not in df.columns:
            print("Colonne --code-col / --desc-col non presenti nel file.", file=sys.stderr)
            sys.exit(1)
    else:
        code_c, desc_c = _guess_code_desc_columns(df)

    out = pd.DataFrame(
        {
            "codice": df[code_c].astype(str).str.strip(),
            "descrizione": df[desc_c].astype(str).str.strip(),
        }
    )
    out = out[out["codice"].str.len() > 0]
    out = out.drop_duplicates(subset=["codice"], keep="first")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.output, index=False, encoding="utf-8")
    print(f"OK: {len(out)} righe -> {args.output}")
    print(f"   colonne sorgente: codice={code_c!r}, descrizione={desc_c!r}")


if __name__ == "__main__":
    main()
