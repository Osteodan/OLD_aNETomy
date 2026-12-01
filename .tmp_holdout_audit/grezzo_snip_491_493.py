# -*- coding: utf-8 -*-
"""Snippet grezzo per audit domini vs S PDF."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

DB = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia\data\anetomy_database.db")
OUT = Path(__file__).resolve().parent
AIDS = (491, 492, 493)

MARKERS = [
    r"cervic",
    r"lomb",
    r"dorsal",
    r"spalla",
    r"ginocchio",
    r"mastic",
    r"mandib",
    r"mascell",
    r"anca",
    r"tallone",
    r"calcane",
    r"piede",
    r"neuroma",
    r"parestes",
    r"volto|faccial|faccia",
    r"stom[iì]a",
    r"digest|gonfiore|stitich",
    r"tumore|chemio|isterect",
    r"scafoide",
    r"ernia|osteofit",
    r"FANS|antinfiammator",
    r"ortopedic|fisioterap|risonanz|infiltraz|osteopat",
]

con = sqlite3.connect(str(DB))
con.row_factory = sqlite3.Row
lines: list[str] = []

for aid in AIDS:
    a = con.execute("SELECT id, colloquio_id, paziente_id FROM analisi WHERE id=?", (aid,)).fetchone()
    cid = a["colloquio_id"]
    c = con.execute(
        "SELECT testo_colloquio_grezzo, testo_colloquio_pulito FROM colloqui WHERE id=?",
        (cid,),
    ).fetchone()
    grezzo = c["testo_colloquio_grezzo"] or ""
    pulito = c["testo_colloquio_pulito"] or ""
    lines.append(f"\n===== A{aid} C{cid} grezzo_len={len(grezzo)} pulito_len={len(pulito)} =====")
    low = grezzo.lower()
    for m in MARKERS:
        hits = len(re.findall(m, low, flags=re.I))
        if hits:
            lines.append(f"  marker {m!r}: {hits}")
    # Show first 2000 of pulito (organized) for clinical inventory
    lines.append("--- PULITO HEAD ---")
    lines.append(pulito[:2500])
    lines.append("--- PULITO TAIL ---")
    lines.append(pulito[-1500:] if len(pulito) > 1500 else "")

# Also dump analisi_soap S fields briefly
for aid in AIDS:
    row = con.execute("SELECT analisi_soap FROM analisi WHERE id=?", (aid,)).fetchone()
    import json

    blob = row["analisi_soap"]
    try:
        soap = json.loads(blob) if isinstance(blob, str) else blob
    except Exception:
        soap = None
    lines.append(f"\n===== SOAP JSON keys A{aid} =====")
    if isinstance(soap, dict):
        lines.append(f"top_keys={list(soap.keys())[:40]}")
        # dive for subjective
        def find_s(obj, path=""):
            found = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    kl = str(k).lower()
                    if any(x in kl for x in ("descrizione_sintomi", "storia_clinica", "soggett", "subjective")):
                        found.append((f"{path}.{k}", v if not isinstance(v, (dict, list)) else type(v).__name__))
                    found.extend(find_s(v, f"{path}.{k}"))
            elif isinstance(obj, list) and len(obj) < 50:
                for i, it in enumerate(obj[:20]):
                    found.extend(find_s(it, f"{path}[{i}]"))
            return found

        hits = find_s(soap)
        for p, v in hits[:30]:
            vs = str(v)
            lines.append(f"  {p}: {vs[:300]}")
    else:
        lines.append(f"type={type(blob)} len={len(str(blob))}")

text = "\n".join(lines)
(OUT / "grezzo_snip_491_493.txt").write_text(text, encoding="utf-8")
print(text[:8000])
print("\n... written", OUT / "grezzo_snip_491_493.txt")
