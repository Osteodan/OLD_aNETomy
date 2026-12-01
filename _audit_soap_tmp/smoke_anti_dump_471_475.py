# -*- coding: utf-8 -*-
"""Smoke anti-dump su analisi 471/475 (colloqui 194/153)."""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.soap_corpus_gate import applica_motori_soap_corpus
from core.soap_extract_quality import scrub_dialogo_asr_da_s_su_soap

DB = ROOT / "data" / "anetomy_database.db"

DUMP_MARKERS = (
    "io vedo",
    "c'hai le dolor",
    "ubriacaallucinante",
    "00:26",
    "mi spiega adesso",
    "partiamo partiamo",
    "frattura del cazzo",
    "oggi ho visitato",
)

DOMAIN_HINTS_471 = ("spall", "cervical", "mano", "instabil", "lombare", "schiena")
DOMAIN_HINTS_475 = ("cervical", "spall", "ginocchi", "mastic", "mano", "lombare")


def _find_soap_and_grezzo(con: sqlite3.Connection, analisi_id: int):
    cur = con.cursor()
    cols = [r[1] for r in cur.execute("PRAGMA table_info(analisi)").fetchall()]
    row = cur.execute("SELECT * FROM analisi WHERE id=?", (analisi_id,)).fetchone()
    if not row:
        raise SystemExit(f"analisi {analisi_id} non trovata")
    data = dict(zip(cols, row))
    colloquio_id = data.get("colloquio_id")
    soap = None
    for k, v in data.items():
        if not isinstance(v, str) or len(v) < 50:
            continue
        if "subjective" in v and v.strip().startswith("{"):
            try:
                soap = json.loads(v)
                break
            except Exception:
                pass
    if soap is None:
        raise SystemExit(f"SOAP non trovata in analisi {analisi_id}; cols={cols}")

    if isinstance(soap.get("analisi_soap"), dict):
        soap = soap["analisi_soap"]
    elif isinstance(soap.get("soap"), dict):
        soap = soap["soap"]

    grezzo = ""
    if colloquio_id:
        ccols = [r[1] for r in cur.execute("PRAGMA table_info(colloqui)").fetchall()]
        crow = cur.execute("SELECT * FROM colloqui WHERE id=?", (colloquio_id,)).fetchone()
        if crow:
            cdata = dict(zip(ccols, crow))
            for k in (
                "testo_colloquio_grezzo",
                "testo_colloquio",
                "trascrizione",
                "testo",
                "contenuto",
            ):
                if cdata.get(k):
                    grezzo = str(cdata[k])
                    break
    return soap, grezzo, colloquio_id


def _ds_sc(soap: dict):
    sub = soap.get("subjective") or {}
    return str(sub.get("descrizione_sintomi") or ""), str(sub.get("storia_clinica") or "")


def main():
    print("DB", DB, "exists", DB.exists(), flush=True)
    con = sqlite3.connect(str(DB))

    for aid, domains in ((471, DOMAIN_HINTS_471), (475, DOMAIN_HINTS_475)):
        soap0, grezzo, cid = _find_soap_and_grezzo(con, aid)
        ds0, sc0 = _ds_sc(soap0)
        print(f"\n=== analisi {aid} colloquio={cid} grezzo_len={len(grezzo)} ===", flush=True)
        print(
            "before dump hits:",
            [m for m in DUMP_MARKERS if m in (ds0 + "\n" + sc0).lower()],
            flush=True,
        )

        soap = json.loads(json.dumps(soap0))
        # Solo strip + motori heal (no export full: evita blocco conformità)
        scrub_dialogo_asr_da_s_su_soap(soap)
        applica_motori_soap_corpus(soap, grezzo=grezzo, o_mode="heal")
        scrub_dialogo_asr_da_s_su_soap(soap)
        ds, sc = _ds_sc(soap)
        blob = (ds + "\n" + sc).lower()
        hits = [m for m in DUMP_MARKERS if m in blob]
        kept = [d for d in domains if d in ds.lower()]
        print("after dump hits:", hits, flush=True)
        print("domains kept in DS:", kept, "ds_len", len(ds), flush=True)
        if hits:
            print("FAIL dump residual", flush=True)
            for m in hits:
                i = blob.find(m)
                print("  ...", blob[max(0, i - 40) : i + 60].replace("\n", " "), flush=True)
        else:
            print("OK no dump markers", flush=True)
        if len(kept) < 2:
            print("WARN few domains kept — possible over-strip", flush=True)
            print("DS sample:", ds[:500], flush=True)


if __name__ == "__main__":
    main()
