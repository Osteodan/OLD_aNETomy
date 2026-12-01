# -*- coding: utf-8 -*-
"""Read-only dump P1/P2/P3 for analisi 491/492/493."""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "anetomy_database.db"
OUT = Path(__file__).resolve().parent / "p123_491_493_report.json"
PDF_TXT = {
    491: Path(__file__).resolve().parent / "SOAP_491.txt",
    492: Path(__file__).resolve().parent / "SOAP_492.txt",
    493: Path(__file__).resolve().parent / "SOAP_493.txt",
}


def clip(s, n=160):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def bucket(c: dict) -> str:
    """Priorità: ambito_ui (canone UI) > oms_categoria > tipo PDF."""
    amb = str(c.get("ambito_ui") or "").lower().strip()
    if amb == "p1_attuali":
        return "P1"
    if amb == "p2_baseline":
        return "P2"
    if amb == "p3_valutazione_o":
        return "P3"
    oms = str(c.get("oms_categoria") or "").lower().strip()
    if oms == "p1":
        return "P1"
    if oms == "p2":
        return "P2"
    if oms == "p3":
        return "P3"
    tipo = str(c.get("tipo") or "").lower().strip()
    if tipo in ("attuale", "sintomo", "current", "p1"):
        return "P1"
    if tipo in (
        "pregresso",
        "anamnesi",
        "baseline",
        "storico",
        "remoto",
        "p2",
        "pregressa",
        "passato",
    ):
        return "P2"
    if tipo in (
        "obiettivo",
        "esame",
        "esame (o)",
        "ds",
        "icf",
        "reperto",
        "funzionale",
        "p3",
        "obiettiva",
    ):
        return "P3"
    return "UNK"


def pdf_tipo(c: dict, b: str) -> str:
    """Map to PDF-facing labels: Attuale / Anamnesi remota / Esame O."""
    tipo = str(c.get("tipo") or "").lower()
    if b == "P1" or tipo == "attuale":
        return "Attuale"
    if b == "P2" or tipo in ("pregresso", "anamnesi", "baseline"):
        return "Anamnesi remota"
    if b == "P3" or tipo in ("obiettivo", "esame", "esame (o)", "icf", "ds"):
        return "Esame O"
    return tipo or "?"


def summarize(c: dict, b: str) -> dict:
    return {
        "bucket": b,
        "tipo_pdf": pdf_tipo(c, b),
        "ambito_ui": c.get("ambito_ui"),
        "tipo": c.get("tipo"),
        "oms_categoria": c.get("oms_categoria"),
        "oms_sottotipo": c.get("oms_sottotipo"),
        "condizione": clip(c.get("condizione") or c.get("descrizione") or "", 140),
        "descrizione": clip(c.get("descrizione") or "", 140),
        "distretto": c.get("regione_anatomica")
        or c.get("localizzazione_distretto")
        or c.get("distretto"),
        "lateralita": c.get("lateralita") or c.get("lato"),
        "codice": c.get("codice") or c.get("codice_icd11") or c.get("codice_icd"),
        "codice_icf": c.get("codice_icf"),
        "fonte_codifica": c.get("fonte_codifica"),
        "origine_codifica": c.get("origine_codifica"),
        "fonte_evidenza_oms": c.get("fonte_evidenza_oms"),
        "motivazione": clip(c.get("motivazione") or "", 120),
    }


def audit(cur, aid: int) -> dict:
    row = dict(cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone())
    codes = json.loads(row["codici_icd"] or "[]")
    soap = json.loads(row["analisi_soap"] or "{}")
    col = dict(cur.execute("SELECT * FROM colloqui WHERE id=?", (row["colloquio_id"],)).fetchone())
    grezzo = col.get("testo_colloquio_grezzo") or col.get("testo_colloquio") or ""
    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or soap.get("obiettivo") or {}
    s_desc = str(sub.get("descrizione_sintomi") or "")
    s_storia = str(sub.get("storia_clinica") or "")
    o_blob = json.dumps(obj, ensure_ascii=False) if isinstance(obj, (dict, list)) else str(obj)

    buckets = {"P1": [], "P2": [], "P3": [], "UNK": []}
    for c in codes:
        if not isinstance(c, dict):
            buckets["UNK"].append({"raw": clip(c)})
            continue
        b = bucket(c)
        buckets[b].append(summarize(c, b))

    counts = {k: len(v) for k, v in buckets.items()}
    metrics = (soap.get("assessment") or {}).get("metriche_codici") or {}

    # precision notes vs S/O
    notes = []
    o_markers = ("palpaz", "tart", "tensione", "asimm", "disfunzione somatica", "rom ", "range")
    o_low = o_blob.lower()
    s_low = (s_desc + "\n" + s_storia).lower()
    for it in buckets["P1"]:
        blob = f"{it['condizione']} {it['descrizione']} {it['motivazione']}".lower()
        if any(m in blob for m in o_markers):
            notes.append(f"P1_possibile_leak_O: {it['condizione']}")
        # remoto in P1?
        if any(
            m in blob
            for m in (
                "anni fa",
                "in passato",
                "pregress",
                "intervento",
                "protesi",
                "frattura",
                "operaz",
            )
        ) and not any(m in blob for m in ("dolore", "fastidio", "limit", "blocco", "ripresa")):
            notes.append(f"P1_possibile_remoto: {it['condizione']}")
    for it in buckets["P3"]:
        blob = f"{it['condizione']} {it['descrizione']}".lower()
        if any(m in blob for m in ("riferisce", "dolore", "sintomo")) and not any(
            m in blob for m in ("palpaz", "tart", "reperto", "disfunzione", "limitazione")
        ):
            notes.append(f"P3_possibile_sintomo: {it['condizione']}")
    if counts["P3"] == 0 and len(re.sub(r"\s+", "", o_blob)) > 100:
        notes.append("O_presente_ma_P3=0")
    if counts["P2"] == 0 and re.search(
        r"intervent|protesi|frattur|trauma|farmac|tiroid|bite|artroscop", s_storia, re.I
    ):
        notes.append("APR_in_S_ma_P2=0")

    # PDF section scan
    pdf_info = {}
    ptxt = PDF_TXT.get(aid)
    if ptxt and ptxt.exists():
        t = ptxt.read_text(encoding="utf-8", errors="replace")
        pdf_info = {
            "chars": len(t),
            "has_P1": bool(re.search(r"\bP1\b|sintomi\s+attuali|Attuali", t, re.I)),
            "has_P2": bool(re.search(r"\bP2\b|anamnes|Baseline|Pregress", t, re.I)),
            "has_P3": bool(re.search(r"\bP3\b|\bICF\b|Esame|Obiettiv|Disfunzion", t, re.I)),
            "code_hits": re.findall(
                r"\b([A-Z][A-Z0-9]{1,6}(?:\.\d+)?|[bds]\d{3}(?:\.\d+)?)\b", t
            )[:40],
        }

    return {
        "analisi_id": aid,
        "colloquio_id": row["colloquio_id"],
        "paziente_id": row["paziente_id"],
        "data_analisi": row.get("data_analisi"),
        "counts": counts,
        "metriche_assessment": metrics,
        "tipo_counter": dict(Counter(str(c.get("tipo")) for c in codes if isinstance(c, dict))),
        "ambito_counter": dict(
            Counter(str(c.get("ambito_ui")) for c in codes if isinstance(c, dict))
        ),
        "s_preview": clip(s_desc, 500),
        "storia_preview": clip(s_storia, 400),
        "o_len": len(o_blob),
        "o_keys": list(obj.keys()) if isinstance(obj, dict) else [],
        "grezzo_len": len(grezzo),
        "notes": notes,
        "items": buckets,
        "pdf": pdf_info,
    }


def main():
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    report = {aid: audit(cur, aid) for aid in (491, 492, 493)}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # human print
    for aid, r in report.items():
        print("=" * 80)
        print(
            f"ANALISI {aid} colloquio={r['colloquio_id']} paziente={r['paziente_id']} "
            f"counts={r['counts']} ambito={r['ambito_counter']}"
        )
        print(f"  notes={r['notes']}")
        print(f"  S: {r['s_preview'][:300]}")
        print(f"  Storia: {r['storia_preview'][:200]}")
        print(f"  O_len={r['o_len']} keys={r['o_keys'][:12]}")
        for b in ("P1", "P2", "P3", "UNK"):
            items = r["items"][b]
            print(f"\n  -- {b} ({len(items)}) --")
            for i, it in enumerate(items, 1):
                print(
                    f"  {i}. [{it.get('tipo_pdf')}] {it.get('condizione')} | "
                    f"dist={it.get('distretto')} lat={it.get('lateralita')} | "
                    f"ICD={it.get('codice')} ICF={it.get('codice_icf')} | "
                    f"fonte={it.get('fonte_codifica')}"
                )
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
