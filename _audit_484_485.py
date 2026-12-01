# -*- coding: utf-8 -*-
"""Audit SOAP analyses 484 / 485 (PDF + DB) — S + P1/P2/P3 checklist."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "anetomy_database.db"
PDFS = {
    484: Path(r"c:\Users\sfeno\Downloads\SOAP_484_20261007_163048.pdf"),
    485: Path(r"c:\Users\sfeno\Downloads\SOAP_485_20261007_163412.pdf"),
}
OUT = ROOT / "_audit_484_485_report.json"

DOMAIN_PATS = {
    "cervicale": r"cervical|collo|nuca",
    "lombare": r"lombar|\bsacro\b|lombosacr",
    "dorsale": r"dorsal|toracic|scapolar",
    "ginocchio": r"ginocchi",
    "anca": r"\banca\b|coxofemor",
    "spalla": r"spalla",
    "mascella": r"mascell|\batm\b|mastic|brux|serrat|mandibol|malocclus",
    "piede": r"piede|alluce|caviglia|metatars|polpacc",
    "vestibolare": r"vertigin|acufen|equilibrio|sballo|instabilit",
    "polso": r"polso|radio.?ulna|ulnare",
    "gomito": r"gomito",
    "testa": r"mal di testa|cefalea|emicran",
    "parestesia": r"parestes|formicol|addorment|intorpid",
}

DUMP_PATS = [
    (r"\bSUBJECTIVE\b|\bOBIETTIVO\b|\bASSESSMENT\b|\bPLAN\b", "SOAP_DUMP"),
    (r"\boperatore\s*:|\bterapeuta\s*:|\bdottore\s*:", "OPERATORE_LABEL"),
    (r"trascrizione|whisper|\bASR\b", "ASR_META"),
    (r"\bintake\b|questionario|scala VAS", "INTAKE"),
    (r"\bTART\b|\bsticky\b|disfunzione somatica", "O_JARGON_IN_S"),
    (r"Novità di questa seduta|Come motivo di consulto riferisce", "BANNED_LEAD"),
    (r"Distretto\s*:\s*(Dolore|Fastidio)\s*$", "STUB_DISTRETTO"),
    (r"\bdoppiaggio\b", "POSSIBLE_ASR_LEAK"),
]


def domains(text: str) -> list[str]:
    t = text or ""
    return [k for k, p in DOMAIN_PATS.items() if re.search(p, t, re.I)]


def clip(s, n=220):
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
    if "p1" in sez or "attual" in sez or "sintom" in sez or "seduta" in sez:
        return "P1"
    if "p2" in sez or "anamnes" in sez or "baseline" in sez or "remot" in sez:
        return "P2"
    if "p3" in sez or "icf" in sez or "obiett" in sez:
        return "P3"
    return "UNK"


def get_lato(c: dict):
    for k, v in c.items():
        if "lato" in str(k).lower() and v not in (None, "", []):
            return v
    m = re.search(
        r"\b(destra|sinistra|destro|sinistro|bilaterale)\b",
        str(c.get("condizione") or ""),
        re.I,
    )
    return m.group(1) if m else None


def summarize_item(c: dict) -> dict:
    return {
        "tipo": c.get("tipo"),
        "sezione_ui": c.get("sezione_ui"),
        "condizione": clip(c.get("condizione") or c.get("label") or "", 260),
        "codice": c.get("codice") or c.get("codice_icd"),
        "codice_icf": c.get("codice_icf"),
        "regione": c.get("regione_anatomica")
        or c.get("distretto_icf")
        or c.get("distretto"),
        "lato": get_lato(c),
    }


def code_domains(items: list[dict]) -> list[str]:
    blob = " ".join(f"{i.get('condizione','')} {i.get('regione','')}" for i in items)
    return domains(blob)


def laterality_hits(text: str):
    return re.findall(
        r"\b(destra|sinistra|destro|sinistro|bilaterale|dx|sx)\b", text or "", re.I
    )


def fans_path(text: str):
    fans = bool(
        re.search(
            r"FANS|antinfiammator|ibuprofen|nurofen|okirox|tachipirin|cortison",
            text or "",
            re.I,
        )
    )
    path = bool(
        re.search(
            r"fisioterap|ortopedic|osteopat|infiltraz|RM\b|risonanza|fisiatra|bite",
            text or "",
            re.I,
        )
    )
    return fans, path


def dump_flags(text: str):
    return [name for pat, name in DUMP_PATS if re.search(pat, text or "", re.I | re.M)]


def audit_one(cur, aid: int) -> dict:
    row = dict(cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone())
    col = dict(
        cur.execute("SELECT * FROM colloqui WHERE id=?", (row["colloquio_id"],)).fetchone()
    )
    grezzo = col.get("testo_colloquio_grezzo") or col.get("testo_colloquio") or ""
    pulito = col.get("testo_colloquio_pulito") or ""
    soap = json.loads(row["analisi_soap"] or "{}")
    codes_raw = json.loads(row["codici_icd"] or "[]")
    if not isinstance(codes_raw, list):
        codes_raw = []

    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    plan = soap.get("plan") or {}
    s_desc = str(sub.get("descrizione_sintomi") or "")
    s_storia = str(sub.get("storia_clinica") or "")
    s_agg = str(sub.get("fattori_aggravanti") or "")
    s_all = str(sub.get("fattori_allevianti") or "")
    s_med = str(sub.get("medicazioni_attuali") or "")
    s_all_text = "\n".join([s_desc, s_storia, s_agg, s_all, s_med])

    buckets: dict[str, list] = {"P1": [], "P2": [], "P3": [], "UNK": []}
    tipo_c: Counter = Counter()
    sez_c: Counter = Counter()
    for c in codes_raw:
        if not isinstance(c, dict):
            buckets["UNK"].append({"raw": clip(c)})
            continue
        tipo_c[str(c.get("tipo"))] += 1
        sez_c[str(c.get("sezione_ui"))] += 1
        buckets[classify_code(c)].append(summarize_item(c))

    g_dom = domains(grezzo)
    s_dom = domains(s_desc)
    storia_dom = domains(s_storia)
    gap_s = sorted(set(g_dom) - set(s_dom) - set(storia_dom))
    gap_desc = sorted(set(g_dom) - set(s_dom))

    fans_g, path_g = fans_path(grezzo)
    fans_s, path_s = fans_path(s_all_text)

    apr_bullets = [
        ln.strip()
        for ln in s_storia.splitlines()
        if ln.strip().startswith("-") or (ln.strip() and ln.strip()[0].isdigit())
    ]
    if not apr_bullets and s_storia.strip():
        apr_bullets = [
            x.strip() for x in re.split(r"(?<=[.!;])\s+", s_storia) if x.strip()
        ]

    mashup = []
    for b in apr_bullets:
        markers = re.findall(
            r"Intervento|Frattura|Trauma|Bite|Tiroide|Farmac|Lesione|Distacco|Protesi|PSA|Ematoma|Incidente",
            b,
            re.I,
        )
        if len({m.lower() for m in markers}) >= 2:
            mashup.append(clip(b, 160))

    pdf_path = PDFS[aid]
    pdf_txt = "\n".join((p.extract_text() or "") for p in PdfReader(str(pdf_path)).pages)
    m_p = re.search(r"P\s*[—\-–]\s*PIANO(.*?)(?:Contatti|$)", pdf_txt, re.S | re.I)
    pdf_p = m_p.group(1) if m_p else ""
    m_s = re.search(
        r"S\s*[—\-–]\s*SOGGETTIVO(.*?)(?:O\s*[—\-–]\s*OBIETTIVO|A\s*[—\-–]|P\s*[—\-–]|RED FLAGS|Codici)",
        pdf_txt,
        re.S | re.I,
    )
    pdf_s = m_s.group(1) if m_s else ""

    meta = {
        "pipeline_b_polished": bool(soap.get("_soap_pipeline_b_polished")),
        "anti_shrink": bool(soap.get("_soap_browser_s_anti_shrink")),
        "anti_shrink_domains": soap.get("_soap_browser_s_anti_shrink_domains"),
        "anti_shrink_concomitanti": soap.get(
            "_soap_browser_s_anti_shrink_concomitanti"
        ),
        "browser_grezzo": bool(soap.get("_soap_browser_grezzo")),
        "conformita_gate": soap.get("_conformita_gate"),
        "s_agent_keys": sorted((soap.get("_soap_s_agent_report") or {}).keys())
        if isinstance(soap.get("_soap_s_agent_report"), dict)
        else type(soap.get("_soap_s_agent_report")).__name__,
    }

    o_leak = bool(
        re.search(r"\bTART\b|sticky|trigemino|OBIETTIVO|ROM\b|palpaz", s_desc, re.I)
    )

    errors = []
    for bname, items in buckets.items():
        for it in items:
            cond = it.get("condizione") or ""
            reg = str(it.get("regione") or "").lower()
            if re.search(r"cervical", cond, re.I) and any(
                x in reg for x in ("anca", "lombar", "ginocchi", "piede")
            ):
                errors.append(
                    f"SEDE_MISMATCH cervical→{reg} [{bname}] {clip(cond,100)}"
                )
            if re.search(r"lombar|sacro", cond, re.I) and "cervic" in reg:
                errors.append(
                    f"SEDE_MISMATCH lombare→cervicale [{bname}] {clip(cond,100)}"
                )
            if re.search(
                r"^(Distretto|Sede)\s*:\s*(Dolore|Fastidio)\s*$", cond, re.I
            ):
                errors.append(f"STUB [{bname}] {cond}")
            if cond and len(cond.strip()) < 8:
                errors.append(f"SHORT [{bname}] {cond}")
            if bname == "P1" and re.search(
                r"history|pregress|anni fa|da bambino|trenta", cond, re.I
            ):
                errors.append(f"P1_TOXIC_REMOTE? {clip(cond,120)}")

    for bname in ("P1", "P2", "P3"):
        for it in buckets[bname]:
            lat = str(it.get("lato") or "").lower()
            cond = it.get("condizione") or ""
            if not lat:
                continue
            for anat in (
                "spalla",
                "ginocchio",
                "piede",
                "alluce",
                "cervical",
                "collo",
                "lomb",
                "mascell",
                "mandib",
            ):
                if anat not in (cond + " " + str(it.get("regione") or "")).lower():
                    continue
                wins = re.findall(
                    rf".{{0,40}}{anat}.{{0,40}}",
                    s_desc + "\n" + s_storia,
                    re.I,
                )
                sides = []
                for w in wins:
                    sides += re.findall(
                        r"destra|sinistra|destro|sinistro|bilaterale", w, re.I
                    )
                if not sides:
                    continue
                code_left = "sinistr" in lat
                code_right = "destr" in lat
                s_left = any("sinistr" in s.lower() for s in sides)
                s_right = any("destr" in s.lower() for s in sides)
                s_bil = any("bilateral" in s.lower() for s in sides)
                if s_bil:
                    continue
                if code_left and s_right and not s_left:
                    errors.append(
                        f"LAT_FLIP? [{bname}] code=sx S=dx anat={anat} {clip(cond,80)}"
                    )
                if code_right and s_left and not s_right:
                    errors.append(
                        f"LAT_FLIP? [{bname}] code=dx S=sx anat={anat} {clip(cond,80)}"
                    )

    p1_dom = code_domains(buckets["P1"])
    p2_dom = code_domains(buckets["P2"])
    p3_dom = code_domains(buckets["P3"])
    gap_p1 = sorted(set(s_dom) - set(p1_dom) - {"testa", "parestesia"})

    o_blob = json.dumps(obj, ensure_ascii=False)

    # grezzo snippets for key domains
    grezzo_snips = {}
    for d, pat in DOMAIN_PATS.items():
        if d not in g_dom:
            continue
        m = re.search(rf".{{0,50}}(?:{pat}).{{0,80}}", grezzo, re.I)
        if m:
            grezzo_snips[d] = clip(m.group(0), 140)

    return {
        "analisi_id": aid,
        "colloquio_id": row["colloquio_id"],
        "paziente_id": row["paziente_id"],
        "data_analisi": row["data_analisi"],
        "data_colloquio": col.get("data_colloquio"),
        "grezzo_len": len(grezzo),
        "pulito_len": len(pulito),
        "s_lens": {
            "descrizione_sintomi": len(s_desc),
            "storia_clinica": len(s_storia),
            "aggravanti": len(s_agg),
            "allevianti": len(s_all),
            "medicazioni": len(s_med),
            "s_total": len(s_all_text),
        },
        "s_desc": s_desc,
        "s_storia": s_storia,
        "s_agg": s_agg,
        "s_all": s_all,
        "s_med": s_med,
        "domains": {
            "grezzo": g_dom,
            "S_desc": s_dom,
            "storia": storia_dom,
            "O": domains(o_blob),
        },
        "grezzo_snips": grezzo_snips,
        "gap_domains_desc_vs_grezzo": gap_desc,
        "gap_domains_S_vs_grezzo": gap_s,
        "dump_flags_S": dump_flags(s_desc + "\n" + s_storia),
        "dump_flags_pdf_S": dump_flags(pdf_s),
        "o_jargon_in_S": o_leak,
        "laterality_S": laterality_hits(s_desc + "\n" + s_storia)[:40],
        "fans_path": {
            "grezzo_fans": fans_g,
            "S_fans": fans_s,
            "grezzo_path": path_g,
            "S_path": path_s,
        },
        "apr_bullets_n": len(apr_bullets),
        "apr_bullets": apr_bullets[:25],
        "apr_mashup": mashup,
        "code_counts": {k: len(v) for k, v in buckets.items()},
        "code_tipo": dict(tipo_c),
        "code_sez": dict(sez_c),
        "bucket_domains": {"P1": p1_dom, "P2": p2_dom, "P3": p3_dom},
        "gap_p1_vs_S": gap_p1,
        "codes": buckets,
        "errors": errors,
        "meta": meta,
        "plan_preview": clip(json.dumps(plan, ensure_ascii=False), 600),
        "pdf_len": len(pdf_txt),
        "pdf_s_preview": clip(pdf_s, 700),
        "pdf_p_preview": clip(pdf_p, 700),
        "o_keys": list(obj.keys()) if isinstance(obj, dict) else [],
        "o_len": len(o_blob),
        "classificazione_keys": list((soap.get("classificazione_icd") or {}).keys())
        if isinstance(soap.get("classificazione_icd"), dict)
        else [],
    }


def main():
    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    reports = [audit_one(cur, aid) for aid in (484, 485)]
    OUT.write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Wrote", OUT)

    for r in reports:
        print("\n" + "=" * 70)
        print(
            f"ANALISI {r['analisi_id']} | colloquio {r['colloquio_id']} | paziente {r['paziente_id']}"
        )
        print(f"data_analisi={r['data_analisi']} data_col={r['data_colloquio']}")
        print(f"grezzo={r['grezzo_len']} pulito={r['pulito_len']} S_lens={r['s_lens']}")
        print(f"domains grezzo={r['domains']['grezzo']}")
        print(
            f"domains S_desc={r['domains']['S_desc']} storia={r['domains']['storia']}"
        )
        print(f"gap desc vs grezzo={r['gap_domains_desc_vs_grezzo']}")
        print(f"gap S(total) vs grezzo={r['gap_domains_S_vs_grezzo']}")
        print(f"dump_flags_S={r['dump_flags_S']} o_jargon={r['o_jargon_in_S']}")
        print(f"fans/path={r['fans_path']}")
        print(f"APR bullets={r['apr_bullets_n']} mashup={r['apr_mashup']}")
        print(f"lat S={r['laterality_S'][:20]}")
        print(f"codes counts={r['code_counts']} tipo={r['code_tipo']}")
        print(f"P1 dom={r['bucket_domains']['P1']} gap_p1={r['gap_p1_vs_S']}")
        print(f"P2 dom={r['bucket_domains']['P2']}")
        print(f"P3 dom={r['bucket_domains']['P3']}")
        print(f"errors={r['errors']}")
        print(f"meta={r['meta']}")
        print("--- S DESC ---")
        print(r["s_desc"])
        print("--- STORIA ---")
        print(r["s_storia"])
        print("--- AGG ---")
        print(r["s_agg"])
        print("--- ALL ---")
        print(r["s_all"])
        print("--- MED ---")
        print(r["s_med"])
        print("--- P1 ---")
        for it in r["codes"]["P1"]:
            print(" ", it)
        print("--- P2 ---")
        for it in r["codes"]["P2"]:
            print(" ", it)
        print("--- P3/UNK ---")
        for it in r["codes"]["P3"] + r["codes"]["UNK"]:
            print(" ", it)
        print("--- GREZZO SNIPS ---")
        for k, v in r["grezzo_snips"].items():
            print(f"  {k}: {v}")
        print("--- PLAN ---")
        print(r["plan_preview"])
        print("--- PDF P ---")
        print(r["pdf_p_preview"])


if __name__ == "__main__":
    main()
