# -*- coding: utf-8 -*-
from __future__ import annotations

import sqlite3
from pathlib import Path

from pypdf import PdfReader

OUT = Path(__file__).resolve().parent
DB = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
PDFS = {
    486: Path(r"c:\Users\sfeno\Downloads\SOAP_486_20261007_203651.pdf"),
    488: Path(r"c:\Users\sfeno\Downloads\SOAP_488_20261007_210615.pdf"),
}
FORBIDDEN = {153, 194, 212, 188}


def extract_pdfs() -> None:
    for aid, p in PDFS.items():
        r = PdfReader(str(p))
        texts = []
        for i, page in enumerate(r.pages):
            texts.append(f"===== PAGE {i+1} =====\n" + (page.extract_text() or ""))
        fp = OUT / f"SOAP_{aid}.txt"
        fp.write_text("\n".join(texts), encoding="utf-8")
        print(f"PDF {aid}: pages={len(r.pages)} chars={sum(len(t) for t in texts)} -> {fp}")


def map_db() -> None:
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    print("TABLES:", ", ".join(tables))

    # Find analysis-related tables/columns
    for t in tables:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
        col_l = [c.lower() for c in cols]
        if any(x in col_l for x in ("analisi_id", "id_analisi", "analysis_id")) or t.lower() in (
            "analisi",
            "analisi_soap",
            "soap_analisi",
            "analisi_colloqui",
        ):
            print(f"\n== {t} cols: {cols}")

    # Heuristic: common schema
    candidates = []
    for t in tables:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
        cl = {c.lower(): c for c in cols}
        if "id" in cl and any(k in cl for k in ("colloquio_id", "id_colloquio", "seduta_id")):
            candidates.append((t, cols))
    print("\nCANDIDATE TABLES:")
    for t, cols in candidates:
        print(f"  {t}: {cols}")

    for aid in PDFS:
        print(f"\n===== LOOKUP analisi {aid} =====")
        found = False
        for t in tables:
            cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
            cl = {c.lower(): c for c in cols}
            id_col = cl.get("id") or cl.get("analisi_id") or cl.get("id_analisi")
            if not id_col:
                continue
            # only try tables that look like analyses
            name_l = t.lower()
            if not any(x in name_l for x in ("analis", "soap", "estraz", "referto")) and "colloquio_id" not in cl and "id_colloquio" not in cl:
                continue
            try:
                row = cur.execute(f"SELECT * FROM {t} WHERE {id_col}=?", (aid,)).fetchone()
            except Exception as e:
                print(f"  skip {t}: {e}")
                continue
            if row:
                found = True
                d = dict(row)
                print(f"  HIT table={t}")
                for k, v in d.items():
                    vs = str(v)
                    if len(vs) > 200:
                        vs = vs[:200] + "..."
                    print(f"    {k}: {vs}")
                cid = d.get("colloquio_id") or d.get("id_colloquio") or d.get("seduta_id")
                if cid is not None:
                    print(f"  -> colloquio_id={cid} FORBIDDEN={int(cid) in FORBIDDEN}")
        if not found:
            # brute: any table with id matching
            for t in tables:
                cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})")]
                if "id" not in [c.lower() for c in cols]:
                    continue
                id_col = [c for c in cols if c.lower() == "id"][0]
                try:
                    n = cur.execute(f"SELECT COUNT(*) FROM {t} WHERE {id_col}=?", (aid,)).fetchone()[0]
                except Exception:
                    continue
                if n:
                    row = cur.execute(f"SELECT * FROM {t} WHERE {id_col}=?", (aid,)).fetchone()
                    print(f"  BRUTE HIT {t}: keys={list(dict(row).keys())}")
                    d = dict(row)
                    for k in ("colloquio_id", "id_colloquio", "paziente_id", "codice", "created_at", "data"):
                        if k in d:
                            print(f"    {k}={d[k]}")
                    cid = d.get("colloquio_id") or d.get("id_colloquio")
                    if cid is not None:
                        print(f"  -> colloquio_id={cid} FORBIDDEN={int(cid) in FORBIDDEN}")


if __name__ == "__main__":
    extract_pdfs()
    map_db()
