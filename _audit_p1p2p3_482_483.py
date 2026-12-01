# -*- coding: utf-8 -*-
"""Audit P1/P2/P3 for SOAP analyses 482 (col 194) and 483 (col 153)."""
from __future__ import annotations

import json
import re
import sys
import sqlite3
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "anetomy_database.db"
OUT = ROOT / "_audit_p1p2p3_report.json"
PDFS = {
    482: Path(r"c:\Users\sfeno\Downloads\SOAP_482_20261006_230020.pdf"),
    483: Path(r"c:\Users\sfeno\Downloads\SOAP_483_20261006_230358.pdf"),
}

DOMAIN_PATS = {
    "cervicale": r"cervical|collo|nuca",
    "lombare": r"lombar|\bschiena\b",
    "dorsale": r"dorsal|toracic",
    "ginocchio": r"ginocchi",
    "anca": r"\banca\b|coxofemor|passegger",
    "spalla": r"spalla",
    "mascella": r"mascell|\batm\b|mastic|brux|serrat",
    "piede": r"piede|alluce|caviglia|capsulit",
    "vestibolare": r"sballo|instabilit|vertigin|ubriac|equilibrio|formicol",
    "polso": r"polso|scafoide",
    "omero": r"omero",
    "testa": r"pressione alla testa|cefalea|mal di testa",
}


def domains(text: str) -> list[str]:
    t = text or ""
    return [k for k, p in DOMAIN_PATS.items() if re.search(p, t, re.I)]


def clip(s, n=200):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n] + "…"


def classify_code(c: dict) -> str:
    tipo = str(c.get("tipo") or "").lower().strip()
    sez = str(c.get("sezione_ui") or "").lower()
    if tipo in ("attuale", "sintomo", "current", "p1"):
        return "P1"
    if tipo in (
        "anamnesi",
        "baseline",
        "pregresso",
        "storico",
        "passato",
        "p2",
        "pregressa",
        "remoto",
    ):
        return "P2"
    if tipo in (
        "obiettivo",
        "ds",
        "icf",
        "reperto",
        "funzionale",
        "p3",
        "esame",
        "obiettiva",
    ):
        return "P3"
    if "p1" in sez or "attual" in sez or "sintom" in sez:
        return "P1"
    if "p2" in sez or "anamnes" in sez or "baseline" in sez:
        return "P2"
    if "p3" in sez or "icf" in sez or "obiett" in sez:
        return "P3"
    return "UNK"


def get_lato(c: dict):
    for k, v in c.items():
        if "lato" in str(k).lower() and v not in (None, "", []):
            return v
    return None


def summarize_item(c: dict) -> dict:
    return {
        "tipo": c.get("tipo"),
        "sezione_ui": c.get("sezione_ui"),
        "condizione": clip(c.get("condizione") or c.get("label") or "", 240),
        "codice": c.get("codice") or c.get("codice_icd"),
        "codice_icf": c.get("codice_icf"),
        "regione": c.get("regione_anatomica") or c.get("distretto_icf") or c.get("distretto"),
        "lato": get_lato(c),
        "fonte": c.get("fonte_codifica"),
        "origine": c.get("origine_codifica"),
        "keys": sorted(c.keys()),
    }


def code_domains(items: list[dict]) -> list[str]:
    blob = " ".join(f"{i.get('condizione','')} {i.get('regione','')}" for i in items)
    return domains(blob)


def pdf_extract(path: Path) -> str:
    if not path.exists():
        return f"[MISSING] {path}"
    try:
        from pypdf import PdfReader

        r = PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in r.pages)
    except Exception as e1:
        try:
            from PyPDF2 import PdfReader

            r = PdfReader(str(path))
            return "\n".join((p.extract_text() or "") for p in r.pages)
        except Exception as e2:
            return f"[PDF_FAIL] {e1} | {e2}"


def pdf_p_hits(text: str) -> dict:
    out = {}
    for label, pats in {
        "P1": [r"\bP1\b", r"sintomi\s+attuali", r"Codici\s+P1"],
        "P2": [r"\bP2\b", r"anamnes[ie]", r"Codici\s+P2", r"baseline"],
        "P3": [r"\bP3\b", r"\bICF\b", r"Codici\s+P3", r"Disfunzion"],
    }.items():
        snippets = []
        for p in pats:
            for m in re.finditer(p, text or "", re.I):
                a, b = max(0, m.start() - 50), min(len(text), m.end() + 100)
                snippets.append(clip(text[a:b], 160))
                if len(snippets) >= 6:
                    break
            if len(snippets) >= 6:
                break
        out[label] = snippets
    out["code_like"] = re.findall(r"\b([A-Z]\d{2}(?:\.\d+)?|[bds]\d{3}(?:\.\d+)?)\b", text or "")[:50]
    out["len"] = len(text or "")
    return out


def soap_code_keys(soap: dict) -> list[str]:
    found = []

    def walk(o, path=""):
        if isinstance(o, dict):
            for k, v in o.items():
                p = f"{path}.{k}" if path else str(k)
                kl = str(k).lower()
                if any(x in kl for x in ("p1", "p2", "p3", "codici", "icd", "icf")):
                    found.append(p)
                walk(v, p)
        elif isinstance(o, list) and path.count("[") < 3:
            for i, v in enumerate(o[:30]):
                walk(v, f"{path}[{i}]")

    walk(soap)
    return found


def audit_analisi(cur, aid: int) -> dict:
    row = dict(cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone())
    soap = json.loads(row["analisi_soap"] or "{}")
    codes_raw = json.loads(row["codici_icd"] or "[]")
    if not isinstance(codes_raw, list):
        codes_raw = []

    col = dict(cur.execute("SELECT * FROM colloqui WHERE id=?", (row["colloquio_id"],)).fetchone())
    grezzo = col.get("testo_colloquio_grezzo") or col.get("testo_colloquio") or ""
    pulito = col.get("testo_colloquio_pulito") or ""

    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or soap.get("obiettivo") or {}
    s_desc = str(sub.get("descrizione_sintomi") or "")
    s_storia = str(sub.get("storia_clinica") or "")
    s_agg = str(sub.get("fattori_aggravanti") or "")
    s_all = str(sub.get("fattori_allevianti") or "")
    o_blob = json.dumps(obj, ensure_ascii=False) if isinstance(obj, (dict, list)) else str(obj)

    buckets = {"P1": [], "P2": [], "P3": [], "UNK": []}
    tipo_c = Counter()
    sez_c = Counter()
    for c in codes_raw:
        if not isinstance(c, dict):
            buckets["UNK"].append({"raw": clip(c, 120)})
            continue
        tipo_c[str(c.get("tipo"))] += 1
        sez_c[str(c.get("sezione_ui"))] += 1
        buckets[classify_code(c)].append(summarize_item(c))

    counts = {k: len(v) for k, v in buckets.items()}
    s_dom = domains(s_desc)
    g_dom = domains(grezzo)
    o_dom = domains(o_blob)
    storia_dom = domains(s_storia)
    p1_dom = code_domains(buckets["P1"])
    p2_dom = code_domains(buckets["P2"])
    p3_dom = code_domains(buckets["P3"])

    errors = []
    if not codes_raw:
        errors.append("NO_CODES")
    if counts.get("UNK"):
        errors.append(f"UNK_BUCKET={counts['UNK']}")

    # sede mismatch
    for bname, items in buckets.items():
        for it in items:
            cond = it.get("condizione") or ""
            reg = str(it.get("regione") or "").lower()
            if re.search(r"cervical", cond, re.I) and "anca" in reg:
                errors.append(f"SEDE_MISMATCH cervical→anca [{bname}] {clip(cond,100)}")
            if re.search(r"\banca\b", cond, re.I) and "cervic" in reg:
                errors.append(f"SEDE_MISMATCH anca→cervicale [{bname}] {clip(cond,100)}")
            if re.search(r"^(Distretto|Sede)\s*:\s*(Dolore|Fastidio)\s*$", cond, re.I):
                errors.append(f"STUB [{bname}] {cond}")
            if cond and len(cond.strip()) < 10:
                errors.append(f"SHORT [{bname}] {cond}")

    # duplicates
    seen = Counter()
    for bname, items in buckets.items():
        for it in items:
            key = (bname, it.get("codice") or it.get("codice_icf"), it.get("regione"), str(it.get("lato")))
            seen[key] += 1
    dups = [f"{k}×{n}" for k, n in seen.items() if n > 1 and k[1]]
    if dups:
        errors.append(f"DUPLICATES {dups[:10]}")

    # lat flip heuristic: S says sinistra for region, code says destra (or vice versa)
    for bname in ("P1", "P2", "P3"):
        for it in buckets[bname]:
            lat = str(it.get("lato") or "").lower()
            reg = str(it.get("regione") or "").lower()
            cond = it.get("condizione") or ""
            if not lat or not reg:
                # also parse from condizione
                m = re.search(r"(destra|sinistra|destro|sinistro)", cond, re.I)
                if m:
                    lat = m.group(1).lower()
            if not lat:
                continue
            # look near region in S
            if "cervic" in reg or re.search(r"cervical", cond, re.I):
                s_lat = re.findall(
                    r"cervical[^\n]{0,60}(destra|sinistra|destro|sinistro)|(destra|sinistra|destro|sinistro)[^\n]{0,60}cervical",
                    s_desc,
                    re.I,
                )
                flats = []
                for tup in s_lat:
                    flats.extend([x for x in tup if x])
                if flats:
                    s_side = flats[0].lower()
                    code_left = "sinistr" in lat
                    s_left = "sinistr" in s_side
                    if code_left != s_left:
                        errors.append(
                            f"LAT_FLIP? [{bname}] code={lat} S={s_side} | {clip(cond,90)}"
                        )

    # coverage gaps
    gap_p1 = sorted(set(s_dom) - set(p1_dom) - {"testa"})  # testa often under vestibolare
    apr_in_s = bool(
        re.search(
            r"intervent|protesi|frattur|trauma|farmac|tiroid|bite|operaz|artroscop|psa|lesione|distacco|euthyr",
            s_storia + "\n" + s_desc,
            re.I,
        )
    )
    gap_p2 = []
    if apr_in_s and counts["P2"] == 0:
        gap_p2.append("APR_IN_S_BUT_NO_P2")
    # storia domains not in P2
    gap_p2 += [f"storia_dom_missing_in_P2:{d}" for d in sorted(set(storia_dom) - set(p2_dom))]

    o_rich = len(re.sub(r"\s+", "", o_blob)) > 80 and o_blob not in ("{}", "null", "[]")
    gap_p3 = []
    if o_rich and counts["P3"] == 0:
        gap_p3.append("O_PRESENT_BUT_NO_P3")
    elif (not o_rich) and counts["P3"] == 0:
        gap_p3.append("O_WEAK_AND_NO_P3")
    gap_p3 += [f"o_dom_missing_in_P3:{d}" for d in sorted(set(o_dom) - set(p3_dom))]

    # pass/fail conservative
    fail_reasons = []
    if counts["P1"] == 0:
        fail_reasons.append("NO_P1")
    if gap_p1:
        fail_reasons.append(f"P1_DOMAIN_GAP={gap_p1}")
    if gap_p2 and "APR_IN_S_BUT_NO_P2" in gap_p2:
        fail_reasons.append("NO_P2_DESPITE_APR")
    if counts["P3"] == 0:
        fail_reasons.append("NO_P3")
    hard_err = [e for e in errors if e.startswith(("SEDE_MISMATCH", "STUB", "LAT_FLIP"))]
    if hard_err:
        fail_reasons.append(f"HARD_ERR={hard_err[:5]}")
    status = "PASS" if not fail_reasons else "FAIL"

    pdf_path = PDFS.get(aid)
    pdf_txt = pdf_extract(pdf_path) if pdf_path else ""
    pdf_info = pdf_p_hits(pdf_txt) if pdf_txt and not pdf_txt.startswith("[") else {"error": pdf_txt}

    return {
        "analisi_id": aid,
        "colloquio_id": row["colloquio_id"],
        "paziente_id": row["paziente_id"],
        "data_analisi": row["data_analisi"],
        "grezzo_len": len(grezzo),
        "pulito_len": len(pulito),
        "s_lens": {
            "descrizione_sintomi": len(s_desc),
            "storia_clinica": len(s_storia),
            "fattori_aggravanti": len(s_agg),
            "fattori_allevianti": len(s_all),
        },
        "o_keys": list(obj.keys()) if isinstance(obj, dict) else [],
        "o_len": len(o_blob),
        "s_preview_desc": clip(s_desc, 450),
        "s_preview_storia": clip(s_storia, 450),
        "domains": {"S": s_dom, "grezzo": g_dom, "O": o_dom, "storia": storia_dom},
        "code_tipo_counter": dict(tipo_c),
        "code_sezione_counter": dict(sez_c),
        "counts": counts,
        "bucket_domains": {"P1": p1_dom, "P2": p2_dom, "P3": p3_dom},
        "gaps": {"P1": gap_p1, "P2": gap_p2, "P3": gap_p3},
        "errors": errors,
        "status": status,
        "fail_reasons": fail_reasons,
        "soap_code_keys": soap_code_keys(soap)[:40],
        "sample_codes": {k: v[:8] for k, v in buckets.items()},
        "all_codes": buckets,
        "pdf": {
            "path": str(pdf_path) if pdf_path else None,
            "exists": bool(pdf_path and pdf_path.exists()),
            "hits": pdf_info,
        },
    }


def try_alignment_helpers():
    """Import project helpers if present; report signatures only."""
    info = {"found": [], "errors": []}
    sys.path.insert(0, str(ROOT))
    for mod_name in (
        "core.codici",
        "core.codici_icd",
        "core.soap_codici",
        "core.distribuzione_codici",
        "core.allinea_codici",
    ):
        try:
            __import__(mod_name)
            info["found"].append(mod_name)
        except Exception as e:
            info["errors"].append(f"{mod_name}: {type(e).__name__}")

    # search filesystem for function
    hits = []
    for p in ROOT.rglob("*.py"):
        if "venv" in p.parts or ".venv" in p.parts or "node_modules" in p.parts:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "allinea_coerenza_distribuzione_p1_p2" in txt or re.search(
            r"def\s+codici_p[123]\b", txt
        ):
            hits.append(str(p.relative_to(ROOT)))
    info["file_hits"] = hits[:40]
    return info


def main():
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    helpers = try_alignment_helpers()
    report = {"helpers": helpers, "analisi": {}}
    for aid in (482, 483):
        report["analisi"][str(aid)] = audit_analisi(cur, aid)

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # console summary
    print("=== HELPERS ===")
    print(json.dumps(helpers, ensure_ascii=False, indent=2))
    print()
    for aid in ("482", "483"):
        a = report["analisi"][aid]
        print("=" * 72)
        print(
            f"ANALISI {aid} | colloquio {a['colloquio_id']} | {a['status']} | "
            f"counts={a['counts']}"
        )
        print(f"  domains S={a['domains']['S']}")
        print(f"  domains grezzo={a['domains']['grezzo']}")
        print(f"  domains O={a['domains']['O']}")
        print(f"  bucket_domains={a['bucket_domains']}")
        print(f"  gaps={a['gaps']}")
        print(f"  fail_reasons={a['fail_reasons']}")
        print(f"  errors={a['errors'][:12]}")
        print(f"  tipo_counter={a['code_tipo_counter']}")
        print(f"  sezione_counter={a['code_sezione_counter']}")
        print(f"  soap_code_keys={a['soap_code_keys'][:15]}")
        print(f"  s_preview: {a['s_preview_desc'][:300]}")
        print(f"  storia: {a['s_preview_storia'][:300]}")
        pdf = a["pdf"]
        print(f"  PDF exists={pdf['exists']} path={pdf['path']}")
        hits = pdf.get("hits") or {}
        if isinstance(hits, dict) and "error" not in hits:
            print(f"  PDF P1 snips={len(hits.get('P1') or [])} P2={len(hits.get('P2') or [])} P3={len(hits.get('P3') or [])}")
            print(f"  PDF code_like n={len(hits.get('code_like') or [])} sample={hits.get('code_like')[:15]}")
            for lab in ("P1", "P2", "P3"):
                if hits.get(lab):
                    print(f"    {lab}[0]={hits[lab][0]}")
        else:
            print(f"  PDF hits={hits}")
        for b in ("P1", "P2", "P3", "UNK"):
            items = a["sample_codes"].get(b) or []
            print(f"  -- {b} sample ({len(a['all_codes'][b])}) --")
            for it in items[:5]:
                print(
                    f"     [{it.get('tipo')}] {it.get('codice') or it.get('codice_icf')} "
                    f"reg={it.get('regione')} lat={it.get('lato')} | {clip(it.get('condizione'),140)}"
                )
    print(f"\nWrote {OUT}")


if __name__ == "__main__":
    main()
