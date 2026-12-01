# -*- coding: utf-8 -*-
"""Scansione corpus: modi di guasto dello Step 1 su TUTTI i colloqui/analisi del DB.

Obiettivo: non ragionare su un singolo colloquio. Misura la diffusione reale di
ciascun guasto (ripetizione degenerativa, leak JSON `{`, markdown `###`,
placeholder, struttura assente) per progettare difese generali.

Uso:
    python tools/scan_step1_corpus.py [--limit N] [--esempi K]
"""
from __future__ import annotations

import argparse
import re
import sys

sys.path.insert(0, ".")

from core.config import Config
from core.database import DatabaseManager
from core.step1_sanitize import repetition_stats, is_degenerate

try:
    from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata
except Exception:  # pragma: no cover
    sembra_trascrizione_clinica_organizzata = None


def _flags(testo: str) -> dict:
    t = testo or ""
    st = repetition_stats(t)
    organizzata = bool(sembra_trascrizione_clinica_organizzata(t)) if sembra_trascrizione_clinica_organizzata else None
    return {
        "len": len(t),
        "degenerato": is_degenerate(t),
        "max_repeat": st["max_repeat"],
        "dup_ratio": st["duplicate_ratio"],
        "leak_brace": ("{" in t or "}" in t),
        "leak_markdown": ("###" in t),
        "struttura_ok": organizzata,
    }


def _pct(n: int, tot: int) -> str:
    return f"{(100.0 * n / tot):.1f}%" if tot else "0%"


def scan_tabella(db, sql: str, label: str, limit: int, esempi: int):
    rows = []
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
    except Exception as e:
        print(f"[{label}] query fallita: {e}")
        return
    if limit:
        rows = rows[:limit]
    tot = 0
    agg = {"degenerato": 0, "leak_brace": 0, "leak_markdown": 0, "struttura_ko": 0, "vuoto": 0}
    peggiori = []
    for rid, pid, testo in rows:
        t = (testo or "").strip()
        if not t:
            continue
        tot += 1
        f = _flags(t)
        if f["degenerato"]:
            agg["degenerato"] += 1
        if f["leak_brace"]:
            agg["leak_brace"] += 1
        if f["leak_markdown"]:
            agg["leak_markdown"] += 1
        if f["struttura_ok"] is False:
            agg["struttura_ko"] += 1
        if f["len"] < 40:
            agg["vuoto"] += 1
        peggiori.append((f["max_repeat"], f["dup_ratio"], rid, pid, f))

    print(f"\n===== {label}: {tot} record con testo =====")
    if tot == 0:
        return
    print(f"  degenerazione ripetizione : {agg['degenerato']:4d}  ({_pct(agg['degenerato'], tot)})")
    print(f"  leak JSON {{ }}            : {agg['leak_brace']:4d}  ({_pct(agg['leak_brace'], tot)})")
    print(f"  leak markdown ###          : {agg['leak_markdown']:4d}  ({_pct(agg['leak_markdown'], tot)})")
    print(f"  struttura S/O/A/P assente  : {agg['struttura_ko']:4d}  ({_pct(agg['struttura_ko'], tot)})")
    print(f"  quasi-vuoto (<40 char)     : {agg['vuoto']:4d}  ({_pct(agg['vuoto'], tot)})")

    peggiori.sort(reverse=True)
    print(f"\n  Top {esempi} per ripetizione:")
    for mx, dr, rid, pid, f in peggiori[:esempi]:
        print(f"    id={rid} paz={pid} max_repeat={mx} dup={dr:.0%} "
              f"len={f['len']} brace={f['leak_brace']} md={f['leak_markdown']} struct_ok={f['struttura_ok']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--esempi", type=int, default=12)
    args = ap.parse_args()

    db = DatabaseManager(Config.DB_PATH)
    print(f"DB: {Config.DB_PATH}")

    # Step 1 narrativa archiviata sui colloqui
    scan_tabella(
        db,
        "SELECT id, paziente_id, testo_colloquio_pulito FROM colloqui",
        "COLLOQUI.testo_colloquio_pulito (Step 1)",
        args.limit,
        args.esempi,
    )
    # Anche il testo colloquio legacy/grezzo (per confronto: il guasto è nell'input?)
    scan_tabella(
        db,
        "SELECT id, paziente_id, testo_colloquio FROM colloqui",
        "COLLOQUI.testo_colloquio (legacy)",
        args.limit,
        args.esempi,
    )

    # SOAP storia_clinica (estratta dal JSON analisi, best-effort)
    scan_soap(db, args.limit, args.esempi)
    # Campione allargato: OGNI stringa di OGNI sezione SOAP di tutte le analisi
    scan_soap_tutti_i_campi(db, args.limit, args.esempi)
    return 0


def _walk_strings(obj, path=""):
    """Genera (path, stringa) per ogni stringa foglia in un JSON annidato."""
    import json as _json

    if isinstance(obj, str):
        s = obj.strip()
        # prova a espandere stringhe che sono a loro volta JSON
        if s[:1] in "{[":
            try:
                yield from _walk_strings(_json.loads(s), path)
                return
            except Exception:
                pass
        if s:
            yield path or "(root)", s
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk_strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_strings(v, f"{path}[{i}]")


def scan_soap_tutti_i_campi(db, limit: int, esempi: int):
    import json
    from collections import Counter

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(analisi)")
            cols = [r[1] for r in cur.fetchall()]
            soap_col = next((c for c in ("analisi_soap", "soap", "soap_json", "risultato_soap") if c in cols), None)
            if not soap_col:
                return
            cur.execute(f"SELECT id, paziente_id, {soap_col} FROM analisi")
            rows = cur.fetchall()
    except Exception as e:
        print(f"[ANALISI campi] query fallita: {e}")
        return
    if limit:
        rows = rows[:limit]

    n_analisi = 0
    n_stringhe = 0
    deg_per_campo = Counter()
    deg_esempi = []
    n_analisi_con_deg = 0
    for rid, pid, blob in rows:
        if not blob:
            continue
        try:
            soap = json.loads(blob) if isinstance(blob, str) else blob
        except Exception:
            continue
        n_analisi += 1
        trovato = False
        for path, s in _walk_strings(soap):
            n_stringhe += 1
            if is_degenerate(s):
                campo = re.sub(r"\[\d+\]", "[]", path)
                deg_per_campo[campo] += 1
                st = repetition_stats(s)
                deg_esempi.append((st["max_repeat"], rid, pid, campo, len(s)))
                trovato = True
        if trovato:
            n_analisi_con_deg += 1

    print(f"\n===== CAMPIONE ALLARGATO: tutte le stringhe SOAP =====")
    print(f"  analisi analizzate        : {n_analisi}")
    print(f"  stringhe totali ispezionate: {n_stringhe}")
    print(f"  analisi con >=1 degenerazione: {n_analisi_con_deg} ({_pct(n_analisi_con_deg, n_analisi)})")
    if deg_per_campo:
        print("  degenerazioni per campo:")
        for campo, n in deg_per_campo.most_common():
            print(f"    {campo}: {n}")
        deg_esempi.sort(reverse=True)
        print(f"\n  Top {esempi} esempi:")
        for mx, rid, pid, campo, ln in deg_esempi[:esempi]:
            print(f"    analisi_id={rid} paz={pid} campo={campo} max_repeat={mx} len={ln}")


def scan_soap(db, limit: int, esempi: int):
    import json

    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(analisi)")
            cols = [r[1] for r in cur.fetchall()]
    except Exception as e:
        print(f"[ANALISI] PRAGMA fallita: {e}")
        return
    soap_col = next((c for c in ("analisi_soap", "soap", "soap_json", "risultato_soap") if c in cols), None)
    pid_col = "paziente_id" if "paziente_id" in cols else None
    if not soap_col:
        print("\n[ANALISI] nessuna colonna SOAP riconosciuta:", cols)
        return
    sql = f"SELECT id, {pid_col or 'NULL'}, {soap_col} FROM analisi"
    rows = []
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
    except Exception as e:
        print(f"[ANALISI] query fallita: {e}")
        return
    if limit:
        rows = rows[:limit]

    extracted = []
    for rid, pid, blob in rows:
        sc = ""
        if blob:
            try:
                soap = json.loads(blob) if isinstance(blob, str) else blob
                sub = soap.get("subjective") if isinstance(soap, dict) else None
                if isinstance(sub, str):
                    sub = json.loads(sub)
                if isinstance(sub, dict):
                    sc = str(sub.get("storia_clinica") or "")
            except Exception:
                sc = ""
        extracted.append((rid, pid, sc))

    tot = 0
    deg = 0
    brace = 0
    peggiori = []
    for rid, pid, sc in extracted:
        t = (sc or "").strip()
        if not t:
            continue
        tot += 1
        st = repetition_stats(t)
        if is_degenerate(t):
            deg += 1
        if "{" in t or "}" in t:
            brace += 1
        peggiori.append((st["max_repeat"], st["duplicate_ratio"], rid, pid, len(t)))
    print(f"\n===== ANALISI.soap.subjective.storia_clinica: {tot} record con testo =====")
    if tot == 0:
        return
    print(f"  degenerazione ripetizione : {deg:4d}  ({_pct(deg, tot)})")
    print(f"  leak JSON {{ }}            : {brace:4d}  ({_pct(brace, tot)})")
    peggiori.sort(reverse=True)
    print(f"\n  Top {esempi} per ripetizione:")
    for mx, dr, rid, pid, ln in peggiori[:esempi]:
        print(f"    analisi_id={rid} paz={pid} max_repeat={mx} dup={dr:.0%} len={ln}")


if __name__ == "__main__":
    raise SystemExit(main())
