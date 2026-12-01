#!/usr/bin/env python3
"""
Estrae codici ICD-11 MMS e titoli (inglese) dal PDF ufficiale «print» WHO
e crea un database SQLite per lookup locale (senza chiamate API).

Uso:
  python scripts/build_icd11_mms_index.py --pdf "C:/path/ICD-11-MMS-en.pdf"
  python scripts/build_icd11_mms_index.py   # usa ANETOMY_ICD11_MMS_PDF o default Windows Downloads

Output: data/classifications/icd11_mms_en.sqlite (o --out)

Requisito: pip install pymupdf
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from pathlib import Path

# root progetto
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def looks_like_mms_code(s: str) -> bool:
    if not s or " " in s or len(s) > 18 or len(s) < 2:
        return False
    if s.isdigit():
        return False
    if not re.match(r"^[0-9A-Z][0-9A-Z.]{1,16}$", s):
        return False
    if not any(ch.isdigit() for ch in s):
        return False
    return True


def extract_page_entries(text: str) -> list[tuple[str, str]]:
    lines = text.splitlines()
    entries: list[tuple[str, str]] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if looks_like_mms_code(s):
            code = s
            i += 1
            parts: list[str] = []
            while i < len(lines):
                t = lines[i].strip()
                if not t:
                    i += 1
                    continue
                if looks_like_mms_code(t):
                    break
                if t == "ICD-11 MMS":
                    i += 1
                    continue
                if t.isdigit() and len(t) <= 4:
                    i += 1
                    continue
                parts.append(t)
                i += 1
            if parts:
                blob = " ".join(parts)
                if len(blob) > 4000:
                    blob = blob[:4000] + "…"
                entries.append((code, blob))
        else:
            i += 1
    return entries


def main() -> int:
    default_pdf = os.getenv(
        "ANETOMY_ICD11_MMS_PDF",
        str(Path.home() / "Downloads" / "print-ICD-11-MMS-en" / "ICD-11-MMS-en.pdf"),
    )
    out_default = ROOT / "data" / "classifications" / "icd11_mms_en.sqlite"

    ap = argparse.ArgumentParser(description="Indicizza ICD-11 MMS (EN) da PDF WHO print")
    ap.add_argument("--pdf", default=default_pdf, help="Percorso ICD-11-MMS-en.pdf")
    ap.add_argument("--out", default=str(out_default), help="SQLite di output")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        print(f"❌ PDF non trovato: {pdf_path}")
        return 1

    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("❌ Installa PyMuPDF: pip install pymupdf")
        return 1

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    conn = sqlite3.connect(str(out_path))
    conn.execute(
        """
        CREATE TABLE icd11_mms_en (
            code TEXT PRIMARY KEY,
            title TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX idx_icd11_mms_title ON icd11_mms_en(title COLLATE NOCASE)"
    )

    doc = fitz.open(str(pdf_path))
    total_rows = 0
    try:
        n = doc.page_count
        print(f"📄 Pagine: {n} — estrazione in corso…")
        for pno in range(n):
            if pno % 200 == 0:
                print(f"   … pagina {pno + 1}/{n}")
            text = doc[pno].get_text()
            for code, title in extract_page_entries(text):
                cur = conn.execute(
                    "SELECT length(title) FROM icd11_mms_en WHERE code = ?", (code,)
                )
                row = cur.fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO icd11_mms_en (code, title) VALUES (?, ?)",
                        (code, title),
                    )
                    total_rows += 1
                elif len(title) > row[0]:
                    conn.execute(
                        "UPDATE icd11_mms_en SET title = ? WHERE code = ?",
                        (title, code),
                    )
        conn.commit()
    finally:
        doc.close()
        conn.close()

    print(f"✅ SQLite creato: {out_path}")
    print(f"   Righe indicizzate (inserimenti): {total_rows}")
    print(
        "   Verifica: python -c \"from core.icd11_mms_local_index import get_icd11_mms_local_index; "
        'print(get_icd11_mms_local_index().search(\'brux\', 5))\"'
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
