#!/usr/bin/env python3
"""
Estrae da ICD-11-MMS-en.pdf (pacchetto print WHO) coppie codice → titolo (inglese)
e genera CSV per lookup locale in app.

Uso:
  python tools/build_icd11_mms_en_index.py --pdf "path/to/ICD-11-MMS-en.pdf"
  python tools/build_icd11_mms_en_index.py --pdf "%USERPROFILE%/Downloads/print-ICD-11-MMS-en/ICD-11-MMS-en.pdf"
  python tools/build_icd11_mms_en_index.py   # default: data/classifications/ICD-11-MMS-en.pdf (se copiato lì)

Output default: data/classifications/icd11_mms_en.csv
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

try:
    from pypdf import PdfReader
except ImportError:
    print("Installa: pip install pypdf", file=sys.stderr)
    sys.exit(1)


SKIP_LINE_STARTS = (
    "This ",
    "An ",
    "The ",
    "These ",
    "Those ",
    "It ",
    "They ",
    "There ",
    "When ",
    "If ",
    "On ",
    "At ",
    "Most ",
    "Some ",
    "All ",
    "Coded Elsewhere",
    "Exclusions:",
    "Inclusions:",
    "Coding Note",
    "ICD-11 MMS",
    "Includes:",
    "Synonym",
    "Narrower term",
    "Broad term",
    "General",
    "Note:",
    "A ",
    "Patients ",
    "Malignant ",
    "Benign ",
    "Rare ",
    "Common ",
)

# Riga tabellare: codice MMS + spazi + titolo (prima riga della voce)
CODE_LINE = re.compile(r"^([0-9A-Z][0-9A-Z.]{1,21})\s+(\S.{2,})$")


def _valid_mms_code(code: str) -> bool:
    if len(code) < 3 or len(code) > 24:
        return False
    if not re.match(r"^[0-9A-Z][0-9A-Z.]*$", code):
        return False
    if not any(c.isdigit() for c in code):
        return False
    if not any(c.isalpha() for c in code):
        return False
    if code.isdigit():
        return False
    # Esclude numeri di versione tipo 3.0 dal frontespizio PDF
    if re.fullmatch(r"\d+(\.\d+)?", code):
        return False
    return True


def _skip_line(s: str) -> bool:
    t = s.strip()
    if not t or len(t) < 4:
        return True
    return any(t.startswith(p) for p in SKIP_LINE_STARTS)


def extract_from_page(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if not text:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if _skip_line(line):
            continue
        m = CODE_LINE.match(line)
        if not m:
            continue
        code, title = m.group(1), m.group(2).strip()
        if not _valid_mms_code(code):
            continue
        # Escludi falsi positivi tipo numeri di pagina attaccati
        if title.startswith("MMS ") and title[4:].strip().isdigit():
            continue
        tl = title.lower()
        if "creativecommons" in tl or "igo license" in tl:
            continue
        if title.lstrip().startswith("("):
            continue
        out.append((code, title))
    return out


def build_index(pdf_path: Path, out_csv: Path, every: int = 1) -> int:
    """every: elabora 1 ogni N pagine (debug veloce con --sample-every 50)."""
    reader = PdfReader(str(pdf_path))
    n = len(reader.pages)
    merged: OrderedDict[str, str] = OrderedDict()
    for i in range(0, n, every):
        try:
            page = reader.pages[i]
            text = page.extract_text() or ""
        except Exception:
            continue
        for code, title in extract_from_page(text):
            prev = merged.get(code)
            if prev is None or len(title) > len(prev):
                merged[code] = title
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    lines = ["codice,descrizione"]
    for code, title in merged.items():
        safe = title.replace('"', '""')
        if "," in safe or '"' in safe or "\n" in safe:
            safe = f'"{safe}"'
        lines.append(f"{code},{safe}")
    out_csv.write_text("\n".join(lines), encoding="utf-8")
    return len(merged)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--pdf",
        type=Path,
        default=ROOT / "data" / "classifications" / "ICD-11-MMS-en.pdf",
        help="Percorso ICD-11-MMS-en.pdf",
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT / "data" / "classifications" / "icd11_mms_en.csv",
        help="CSV di output",
    )
    ap.add_argument(
        "--sample-every",
        type=int,
        default=1,
        help="Solo per test: elabora 1 pagina ogni N (es. 100)",
    )
    args = ap.parse_args()
    if not args.pdf.is_file():
        print(f"PDF non trovato: {args.pdf}", file=sys.stderr)
        sys.exit(1)
    print(f"Lettura {args.pdf} …")
    count = build_index(args.pdf, args.out, every=max(1, args.sample_every))
    print(f"OK: {count} codici unici -> {args.out}")


if __name__ == "__main__":
    main()
