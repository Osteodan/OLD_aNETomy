# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from pypdf import PdfReader

OUT = Path(__file__).resolve().parent
DB = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
SHADOW = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\soap_strangler_shadow")
PDFS = {
    491: Path(r"c:\Users\sfeno\Downloads\SOAP_491_20261007_220440.pdf"),
    492: Path(r"c:\Users\sfeno\Downloads\SOAP_492_20261007_220822.pdf"),
    493: Path(r"c:\Users\sfeno\Downloads\SOAP_493_20261007_221219.pdf"),
}
# Bruciati noti (colloquio e/o paziente a seconda del contesto audit)
FORBIDDEN_COLLOQUIO = {153, 194, 188, 212, 159}
FORBIDDEN_PAZIENTE = {153, 194, 188, 212, 159}

lines: list[str] = []


def out(s: str = "") -> None:
    lines.append(s)
    print(s)


def extract_pdfs() -> None:
    for aid, p in PDFS.items():
        r = PdfReader(str(p))
        texts = []
        for i, page in enumerate(r.pages):
            texts.append(f"===== PAGE {i+1} =====\n" + (page.extract_text() or ""))
        fp = OUT / f"SOAP_{aid}.txt"
        body = "\n".join(texts)
        fp.write_text(body, encoding="utf-8")
        out(f"PDF {aid}: pages={len(r.pages)} chars={len(body)} -> {fp.name}")


def map_db() -> None:
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    for aid in PDFS:
        out(f"\n===== ANALISI {aid} =====")
        # Prefer analisi table
        row = None
        for t, id_col in (
            ("analisi", "id"),
            ("analisi_soap", "id"),
            ("soap_analisi", "id"),
        ):
            try:
                row = cur.execute(f"SELECT * FROM [{t}] WHERE [{id_col}]=?", (aid,)).fetchone()
            except Exception:
                continue
            if row:
                out(f"HIT {t}")
                break
        if not row:
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            for t in tables:
                cols = [r[1] for r in cur.execute(f"PRAGMA table_info([{t}])")]
                id_cols = [c for c in cols if c.lower() in ("id", "analisi_id", "id_analisi")]
                for id_col in id_cols:
                    try:
                        row = cur.execute(f"SELECT * FROM [{t}] WHERE [{id_col}]=?", (aid,)).fetchone()
                    except Exception:
                        continue
                    if row:
                        out(f"HIT {t}.{id_col}")
                        break
                if row:
                    break
        if not row:
            out("  NOT FOUND")
            continue
        d = dict(row)
        keep = [
            "id",
            "colloquio_id",
            "id_colloquio",
            "paziente_id",
            "id_paziente",
            "codice",
            "codice_paziente",
            "created_at",
            "data_creazione",
            "updated_at",
            "stato",
            "fonte",
            "pipeline",
            "strategia",
        ]
        for k in keep:
            if k in d and d[k] is not None:
                out(f"  {k}: {d[k]!r}")
        # Also dump short keys with short values
        for k, v in d.items():
            if k in keep:
                continue
            if v is None:
                continue
            s = str(v)
            if len(s) > 120:
                continue
            if any(x in k.lower() for x in ("soap", "soggett", "oggett", "plan", "assess", "step", "grezzo", "pulito")):
                out(f"  {k}: {s[:120]}")

        cid = d.get("colloquio_id") or d.get("id_colloquio")
        pid = d.get("paziente_id") or d.get("id_paziente")
        try:
            cid_i = int(cid) if cid is not None else None
        except Exception:
            cid_i = None
        try:
            pid_i = int(pid) if pid is not None else None
        except Exception:
            pid_i = None

        burned_c = cid_i in FORBIDDEN_COLLOQUIO if cid_i is not None else False
        burned_p = pid_i in FORBIDDEN_PAZIENTE if pid_i is not None else False
        out(f"  COLLOQUIO={cid_i} burned_colloquio={burned_c}")
        out(f"  PAZIENTE={pid_i} burned_paziente={burned_p}")
        out(f"  HOLDOUT_FRESCO={not (burned_c or burned_p)}")

        # Fetch colloquio grezzo length + paziente codice
        if cid_i is not None:
            for t in ("colloqui", "colloquio", "sedute"):
                try:
                    crow = cur.execute(f"SELECT * FROM [{t}] WHERE id=?", (cid_i,)).fetchone()
                except Exception:
                    continue
                if crow:
                    cd = dict(crow)
                    out(f"  colloquio_table={t}")
                    for k in ("paziente_id", "id_paziente", "data", "created_at", "tipo"):
                        if k in cd and cd[k] is not None:
                            out(f"    {k}={cd[k]!r}")
                    for k, v in cd.items():
                        if v and any(x in k.lower() for x in ("grezzo", "pulito", "testo", "trascr")):
                            out(f"    {k}_len={len(str(v))}")
                    if pid_i is None:
                        pid_i = cd.get("paziente_id") or cd.get("id_paziente")
                        try:
                            pid_i = int(pid_i) if pid_i is not None else None
                        except Exception:
                            pass
                        burned_p = pid_i in FORBIDDEN_PAZIENTE if pid_i is not None else False
                        out(f"  PAZIENTE(from colloquio)={pid_i} burned_paziente={burned_p}")
                        out(f"  HOLDOUT_FRESCO={not (burned_c or burned_p)}")
                    break

        if pid_i is not None:
            for t in ("pazienti", "paziente", "anagrafica"):
                try:
                    prow = cur.execute(f"SELECT * FROM [{t}] WHERE id=?", (pid_i,)).fetchone()
                except Exception:
                    continue
                if prow:
                    pd = dict(prow)
                    for k in ("codice", "codice_paziente", "nome", "cognome", "iniziali"):
                        if k in pd and pd[k] is not None:
                            out(f"  paziente.{k}={pd[k]!r}")
                    break

        # SOAP fields lengths if present as JSON blobs
        for k, v in d.items():
            if not v:
                continue
            kl = k.lower()
            if "soap" in kl or kl in ("s", "o", "a", "p", "subjective", "objective", "assessment", "plan"):
                s = str(v)
                out(f"  field {k} len={len(s)}")


def check_shadow() -> None:
    out("\n===== SHADOW REPORTS =====")
    metrics = SHADOW / "metrics.jsonl"
    if metrics.exists():
        out(f"metrics.jsonl: {metrics.read_text(encoding='utf-8')[:500]}")
    for p in sorted(SHADOW.glob("shadow_*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            out(f"{p.name}: parse err {e}")
            continue
        refs = {k: data.get(k) for k in ("analisi_id", "colloquio_id", "paziente_id", "grezzo_ref", "ref")}
        out(f"{p.name}: keys={list(data.keys())[:20]} refs={refs}")
        # search nested
        blob = json.dumps(data, ensure_ascii=False)
        for aid in PDFS:
            if str(aid) in blob:
                out(f"  mentions analisi {aid}")


if __name__ == "__main__":
    extract_pdfs()
    map_db()
    check_shadow()
    (OUT / "audit_491_493_map.txt").write_text("\n".join(lines), encoding="utf-8")
