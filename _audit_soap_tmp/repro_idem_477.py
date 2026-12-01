# -*- coding: utf-8 -*-
from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.soap_corpus_gate import applica_motori_soap_corpus, snapshot_soap_so

con = sqlite3.connect(str(ROOT / "data" / "anetomy_database.db"))
cur = con.cursor()
row = cur.execute("SELECT analisi_soap FROM analisi WHERE id=477").fetchone()
soap0 = json.loads(row[0])
if isinstance(soap0.get("analisi_soap"), dict):
    soap0 = soap0["analisi_soap"]
grezzo = cur.execute(
    "SELECT testo_colloquio_grezzo FROM colloqui WHERE id=153"
).fetchone()[0]
sub = soap0.get("subjective") or {}
ds0 = str(sub.get("descrizione_sintomi") or "")
sc0 = str(sub.get("storia_clinica") or "")
print("grezzo_len", len(grezzo), "ds0", len(ds0), "sc0", len(sc0))
print("ds0_head", ds0[:180].replace("\n", " | "))
markers = [
    "00:26",
    "mi spiega adesso",
    "partiamo partiamo",
    "frattura del cazzo",
    "ho visto che",
]
blob0 = (ds0 + "\n" + sc0).lower()
print("dump_hits_before", [m for m in markers if m in blob0])


def so_hash(soap):
    snap = snapshot_soap_so(soap)
    return hashlib.sha1(snap.encode("utf-8", "replace")).hexdigest()[:12], len(snap)


soap = copy.deepcopy(soap0)
hashes = []
lens = []
for i in range(1, 4):
    t0 = time.time()
    applica_motori_soap_corpus(soap, grezzo=grezzo, o_mode="heal")
    h, L = so_hash(soap)
    ds = str((soap.get("subjective") or {}).get("descrizione_sintomi") or "")
    sc = str((soap.get("subjective") or {}).get("storia_clinica") or "")
    blob = (ds + "\n" + sc).lower()
    hits = [m for m in markers if m in blob]
    dt = time.time() - t0
    hashes.append(h)
    lens.append((len(ds), len(sc), L))
    print(
        f"pass{i} hash={h} ds={len(ds)} sc={len(sc)} snap={L} hits={hits} dt={dt:.2f}s"
    )

print("IDEM", hashes[0] == hashes[1] == hashes[2], "lens", lens)
print("ds_head_after", ds[:220].replace("\n", " | "))
print("sc_sample_after", sc[:300].replace("\n", " | "))
