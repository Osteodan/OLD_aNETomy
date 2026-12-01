# -*- coding: utf-8 -*-
"""
Validazione longitudinale P-E97CE6: DB Copia vs estrazione Step1 offline (Copia)
e confronto codici salvati tra sedute.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DB = ROOT / "data" / "anetomy_database.db"
PAZ = "P-E97CE6"
REF_ROOT = Path(r"C:\Users\sfeno\Desktop\aNETomy - Copia_REF\aNETomy")


def _parse_json(raw):
    if not raw:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except Exception:
        return None


def _stem(c: dict) -> str:
    x = (
        c.get("codice_icd11")
        or c.get("codice_icf")
        or c.get("codice_osics")
        or c.get("codice")
        or ""
    )
    return str(x).strip().upper().replace(" ", "")


def load_sessions():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(
        """
        SELECT c.id AS cid, c.data_colloquio, c.testo_colloquio,
               a.id AS aid, a.codici_icd, a.analisi_soap
        FROM colloqui c
        LEFT JOIN analisi a ON a.colloquio_id = c.id
        WHERE c.paziente_id = ?
        ORDER BY c.data_colloquio ASC, c.id ASC
        """,
        (PAZ,),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    for r in rows:
        r["codici"] = _parse_json(r.get("codici_icd")) or []
        r["soap"] = _parse_json(r.get("analisi_soap")) or {}
        ass = r["soap"].get("assessment") if isinstance(r["soap"], dict) else {}
        if isinstance(ass, str):
            ass = _parse_json(ass) or {}
        r["problemi"] = ass.get("problemi_clinici") if isinstance(ass, dict) else []
    return rows


def offline_facts_copia(testo: str):
    from core.clinical_pipeline_step1 import (
        extract_offline_candidate_facts,
        extract_safety_net_facts,
    )

    sn = extract_safety_net_facts(testo or "")
    off = extract_offline_candidate_facts(testo or "")
    labels = []
    for f in list(sn) + list(off):
        labels.append(getattr(f, "label", str(f)))
    return labels


def offline_facts_ref(testo: str):
    if not (REF_ROOT / "core" / "step1_pipeline.py").exists():
        return None
    sys.path.insert(0, str(REF_ROOT))
    try:
        from core.step1_pipeline import build_clinical_facts_from_estratto  # may not exist
        return ["(REF step1 richiede output Gemini Step1 — skip offline)"]
    except Exception:
        return None


def check_keywords(labels, testo, keywords):
    blob = " ".join(labels).lower() + " " + (testo or "").lower()
    return {k: k.lower() in blob for k in keywords}


def main():
    if not DB.exists():
        print("DB non trovato:", DB)
        return 1

    sessions = load_sessions()
    print(f"=== Validazione {PAZ} — {len(sessions)} sedute ===\n")
    if not sessions:
        print("Nessun colloquio.")
        return 1

    keywords = [
        "anca",
        "coxartros",
        "gomito",
        "post-chirurg",
        "post chirurg",
        "intervento",
        "cervical",
        "lomb",
        "sacroiliac",
    ]

    all_stems_by_session = []
    for i, s in enumerate(sessions, 1):
        testo = s.get("testo_colloquio") or ""
        codici = s["codici"] if isinstance(s["codici"], list) else []
        stems = {_stem(c) for c in codici if isinstance(c, dict) and _stem(c)}
        all_stems_by_session.append(stems)

        print(f"--- Seduta {i} | colloquio {s['cid']} | {s['data_colloquio']} ---")
        print(f"  Testo: {len(testo)} caratteri")
        print(f"  Problemi clinici: {len(s['problemi'] or [])}")
        for p in s["problemi"] or []:
            if isinstance(p, dict):
                print(
                    f"    n={p.get('problema_n')} tipo={p.get('tipo')} | "
                    f"{(p.get('descrizione') or '')[:80]}"
                )
        print(f"  Codici salvati: {len(codici)} (stem distinti: {len(stems)})")
        for c in codici:
            if not isinstance(c, dict):
                continue
            print(
                f"    {_stem(c) or '—':14} pn={c.get('problema_n')} tipo={c.get('tipo')} "
                f"| {(c.get('condizione') or '')[:55]}"
            )

        try:
            labels = offline_facts_copia(testo)
            print(f"  Estrazione offline Copia (safety+rules): {len(labels)} etichette")
            hits = check_keywords(labels, testo, keywords)
            for k, ok in hits.items():
                if ok:
                    print(f"    [ok] '{k}' in estrazione/testo")
        except Exception as e:
            print(f"  Estrazione offline Copia: ERRORE {e}")

        print()

    # Longitudinale: cosa sparisce
    print("=== Continuità stem tra sedute (codici salvati) ===")
    if len(all_stems_by_session) >= 2:
        for j in range(1, len(all_stems_by_session)):
            prev = all_stems_by_session[j - 1]
            cur = all_stems_by_session[j]
            lost = prev - cur
            gained = cur - prev
            print(f"Seduta {j} -> {j+1}: persi {len(lost)} stem, nuovi {len(gained)} stem")
            if lost:
                print("  Persi:", ", ".join(sorted(lost)[:15]))
            if gained:
                print("  Nuovi:", ", ".join(sorted(gained)[:15]))

    # Anchor merge simulato seduta 4
    print("\n=== Simulazione merge anchor (Copia) seduta 4 ===")
    if len(sessions) >= 4:
        from core.codici_anchor_evolutivi import merge_codici_con_anchor_precedente

        s3 = sessions[2]
        s4 = sessions[3]
        anchor = {
            "analisi_soap": s3["soap"],
            "codici_icd": s3["codici"],
        }
        ai_only = s4["codici"]
        merged = merge_codici_con_anchor_precedente(
            anchor,
            ai_only,
            s4["soap"],
            testo_colloquio=s4.get("testo_colloquio") or "",
        )
        print(f"  Codici seduta 3: {len(s3['codici'])}")
        print(f"  Codici seduta 4 (salvati): {len(s4['codici'])}")
        print(f"  Dopo merge anchor da seduta 3: {len(merged)}")
        ripresi = [c for c in merged if c.get("ripreso_da_seduta_precedente")]
        print(f"  Righe ripristinate baseline: {len(ripresi)}")
        for c in ripresi:
            print(f"    + {_stem(c)} | {(c.get('condizione') or '')[:50]}")

    print("\n=== Criteri checklist (sintesi) ===")
    print("1. Baseline (coxartrosi/intervento) nel transcript seduta 1:")
    t1 = sessions[0].get("testo_colloquio") or ""
    for phrase in ["anca", "coxartros", "gomito", "intervento"]:
        print(f"   '{phrase}' in testo1:", phrase.lower() in t1.lower())
    print("2. Post-chirurgico gomito in codici seduta 1-2:")
    for i, s in enumerate(sessions[:2], 1):
        has_qb = any(
            "QB6" in _stem(c) or "gomito" in str(c.get("condizione", "")).lower()
            for c in (s["codici"] if isinstance(s["codici"], list) else [])
            if isinstance(c, dict)
        )
        print(f"   Seduta {i}: gomito/post-chir:", has_qb)
    print("3. Stesso in seduta 3-4:")
    for i, s in enumerate(sessions[2:4], 3):
        has_qb = any(
            "QB6" in _stem(c) or "gomito" in str(c.get("condizione", "")).lower()
            for c in (s["codici"] if isinstance(s["codici"], list) else [])
            if isinstance(c, dict)
        )
        print(f"   Seduta {i}: gomito/post-chir:", has_qb)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
