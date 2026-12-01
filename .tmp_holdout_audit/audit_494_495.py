# -*- coding: utf-8 -*-
"""Holdout audit post-contratto P1/P2/P3 — analisi 494/495 (solo lettura)."""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from pypdf import PdfReader

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[0]
DB = ROOT / "data" / "anetomy_database.db"
PDFS = {
    494: Path(r"c:\Users\sfeno\Downloads\SOAP_494_20261007_225246.pdf"),
    495: Path(r"c:\Users\sfeno\Downloads\SOAP_495_20261007_225443.pdf"),
}
FORBIDDEN_COLLOQUIO = {153, 194, 188, 212, 159}
FORBIDDEN_PAZIENTE = {153, 194, 188, 212, 159}

# Domain detectors for S prose (corpus-general, not patient-specific)
DOMAIN_PATTERNS = [
    ("cervicale", re.compile(r"cervical|collo\b|nuc[ae]|trapezi", re.I)),
    ("lombare", re.compile(r"lombar|rachide\s+lomb|schiena\s+(bassa|lomb)|lombalgia", re.I)),
    ("dorsale", re.compile(r"dorsal|toracic|scapolar(?!\s+dx|\s+sx)", re.I)),
    ("spalla", re.compile(r"spalla", re.I)),
    ("gomito", re.compile(r"gomito", re.I)),
    ("polso_mano", re.compile(r"polso|scafoide|\bmano\b|dito|dita", re.I)),
    ("anca", re.compile(r"\banca\b|coxalgia", re.I)),
    ("ginocchio", re.compile(r"ginocchi", re.I)),
    ("caviglia_piede", re.compile(r"cavigli|piede|alluce|plantare|capsulite", re.I)),
    ("mascella_atm", re.compile(r"mascell|atm|masticaz|brux|serrat|mandibol|bite", re.I)),
    ("cranio_cefalea", re.compile(r"cefalea|emicrania|testa\b|cranic", re.I)),
]


def clip(s, n=200):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def bucket(c: dict) -> str:
    amb = str(c.get("ambito_ui") or "").lower().strip()
    if amb == "p1_attuali":
        return "P1"
    if amb == "p2_baseline":
        return "P2"
    if amb == "p3_valutazione_o":
        return "P3"
    oms = str(c.get("oms_categoria") or "").lower().strip()
    if oms in ("p1", "p2", "p3"):
        return oms.upper()
    tipo = str(c.get("tipo") or "").lower().strip()
    if tipo in ("attuale", "sintomo", "current", "p1"):
        return "P1"
    if tipo in ("pregresso", "anamnesi", "baseline", "storico", "remoto", "p2", "pregressa", "passato"):
        return "P2"
    if tipo in ("obiettivo", "esame", "esame (o)", "ds", "icf", "reperto", "funzionale", "p3", "obiettiva"):
        return "P3"
    return "UNK"


def pdf_tipo(c: dict, b: str) -> str:
    tipo = str(c.get("tipo") or "").lower()
    if b == "P1" or tipo == "attuale":
        return "Attuale"
    if b == "P2" or tipo in ("pregresso", "anamnesi", "baseline"):
        return "Anamnesi remota"
    if b == "P3" or tipo in ("obiettivo", "esame", "esame (o)", "icf", "ds"):
        return "Esame O"
    return tipo or "?"


def domains_in_text(text: str) -> list[str]:
    found = []
    for name, rx in DOMAIN_PATTERNS:
        if rx.search(text or ""):
            found.append(name)
    return found


def domain_match(domain: str, item: dict) -> bool:
    blob = " ".join(
        str(x or "")
        for x in (
            item.get("condizione"),
            item.get("descrizione"),
            item.get("distretto"),
            item.get("motivazione"),
        )
    ).lower()
    aliases = {
        "cervicale": ("cervical", "collo", "nuca", "trapezi", "rachide c"),
        "lombare": ("lombar", "schiena", "rachide l"),
        "dorsale": ("dorsal", "toracic", "scapolar"),
        "spalla": ("spalla", "cuffia", "acromion"),
        "gomito": ("gomito", "epicondil"),
        "polso_mano": ("polso", "mano", "scafoide", "dito", "dita", "carpo"),
        "anca": ("anca", "cox"),
        "ginocchio": ("ginocchi", "menisc", "rotul", "gnocchi"),
        "caviglia_piede": ("cavigli", "piede", "alluce", "plantare", "capsulite", "metatars"),
        "mascella_atm": ("mascell", "atm", "mastic", "brux", "mandib", "bite", "tmj"),
        "cranio_cefalea": ("cefalea", "emicrania", "testa", "cran"),
    }
    return any(a in blob for a in aliases.get(domain, (domain,)))


def extract_pdfs() -> dict[int, str]:
    texts = {}
    for aid, p in PDFS.items():
        r = PdfReader(str(p))
        pages = []
        for i, page in enumerate(r.pages):
            pages.append(f"===== PAGE {i+1} =====\n" + (page.extract_text() or ""))
        body = "\n".join(pages)
        (OUT / f"SOAP_{aid}.txt").write_text(body, encoding="utf-8")
        texts[aid] = body
        print(f"PDF {aid}: pages={len(r.pages)} chars={len(body)}")
    return texts


def parse_pdf_sections(txt: str) -> dict:
    """Heuristic section lengths + tipo labels from PDF text."""
    low = txt.lower()
    # S length: between SUBJECTIVE/Soggettivo and OBJECTIVE/Obiettivo
    s_m = re.search(
        r"(?:SUBJECTIVE|SOGGETTIV[OA]|Anamnesi|Sintomi)(.*?)(?:OBJECTIVE|OBIETTIV[OA]|Assessment|Valutazione|PLAN|Piano)",
        txt,
        re.I | re.S,
    )
    s_block = s_m.group(1) if s_m else ""
    # dump markers
    dump = bool(
        re.search(
            r"SUBJECTIVE\s*:|OBIETTIVO\s*:|ASSESSMENT\s*:|PLAN\s*:|A livello\s+\w+|Distretto\s*:",
            txt,
            re.I,
        )
    )
    stub = bool(re.search(r"(?:Distretto|A livello)[:\s]+\w+\s*$", txt, re.M | re.I))
    attuale_n = len(re.findall(r"\bAttuale\b", txt))
    anamnesi_n = len(re.findall(r"Anamnesi\s+remota|Pregresso|Baseline", txt, re.I))
    esame_n = len(re.findall(r"Esame\s*\(?O\)?|\bObiettivo\b|\bICF\b", txt, re.I))
    return {
        "chars": len(txt),
        "s_block_chars": len(re.sub(r"\s+", " ", s_block)),
        "s_block_preview": clip(s_block, 600),
        "dump_markers": dump,
        "stub_like": stub,
        "label_Attuale": attuale_n,
        "label_Anamnesi": anamnesi_n,
        "label_EsameO": esame_n,
        "has_P1_header": bool(re.search(r"\bP1\b|problemi\s+attuali|Sintomi\s+attuali", low)),
        "has_P2_header": bool(re.search(r"\bP2\b|anamnesi\s+remota|baseline", low)),
        "has_P3_header": bool(re.search(r"\bP3\b|esame\s*\(?o\)?|valutazione\s+o", low)),
    }


def summarize(c: dict, b: str) -> dict:
    return {
        "bucket": b,
        "tipo_pdf": pdf_tipo(c, b),
        "ambito_ui": c.get("ambito_ui"),
        "tipo": c.get("tipo"),
        "oms_categoria": c.get("oms_categoria"),
        "condizione": clip(c.get("condizione") or c.get("descrizione") or "", 160),
        "descrizione": clip(c.get("descrizione") or "", 140),
        "distretto": c.get("regione_anatomica")
        or c.get("localizzazione_distretto")
        or c.get("distretto"),
        "lateralita": c.get("lateralita") or c.get("lato"),
        "codice": c.get("codice") or c.get("codice_icd11") or c.get("codice_icd"),
        "codice_icf": c.get("codice_icf"),
        "fonte_codifica": c.get("fonte_codifica"),
        "motivazione": clip(c.get("motivazione") or "", 120),
    }


def audit_one(cur, aid: int, pdf_txt: str) -> dict:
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

    try:
        cid = int(row["colloquio_id"])
    except (TypeError, ValueError):
        cid = row["colloquio_id"]
    raw_pid = row.get("paziente_id")
    try:
        pid = int(raw_pid) if raw_pid is not None else None
        pid_label = pid
    except (TypeError, ValueError):
        pid = None
        pid_label = raw_pid
    # Burned set is colloquio IDs (and numeric paziente ids if ever used)
    burned_c = isinstance(cid, int) and cid in FORBIDDEN_COLLOQUIO
    burned_p = isinstance(pid, int) and pid in FORBIDDEN_PAZIENTE
    # Also flag if colloquio's paziente numeric id matches burned (via join)
    try:
        col_pid = col.get("paziente_id")
        col_pid_i = int(col_pid) if col_pid is not None else None
        if col_pid_i in FORBIDDEN_PAZIENTE:
            burned_p = True
            if pid is None:
                pid = col_pid_i
    except (TypeError, ValueError):
        col_pid_i = None

    buckets = {"P1": [], "P2": [], "P3": [], "UNK": []}
    for c in codes:
        if not isinstance(c, dict):
            buckets["UNK"].append({"raw": clip(c)})
            continue
        b = bucket(c)
        buckets[b].append(summarize(c, b))

    counts = {k: len(v) for k, v in buckets.items()}
    s_domains = domains_in_text(s_desc)
    # coverage: each S domain has ≥1 P1 Attuale matching
    coverage = {}
    for d in s_domains:
        hits = [it for it in buckets["P1"] if domain_match(d, it)]
        coverage[d] = {
            "p1_hits": len(hits),
            "ok": len(hits) >= 1,
            "examples": [it["condizione"] for it in hits[:3]],
        }
    missing_domains = [d for d, v in coverage.items() if not v["ok"]]

    # P3 purity: tipo should be Esame O / obiettivo; no pure symptom-only
    p3_issues = []
    o_markers = ("palpaz", "tart", "tensione", "asimm", "disfunzione", "rom", "range", "reperto", "ipomobil", "limitazione articolare")
    for it in buckets["P3"]:
        if it["tipo_pdf"] not in ("Esame O", "obiettivo", "esame", "esame (o)", "icf", "ds") and str(it.get("tipo") or "").lower() not in (
            "obiettivo",
            "esame",
            "esame (o)",
            "icf",
            "ds",
        ):
            p3_issues.append(f"tipo_non_esameO: {it['tipo']} / {it['tipo_pdf']} — {it['condizione']}")
        blob = f"{it['condizione']} {it['descrizione']}".lower()
        if any(m in blob for m in ("riferisce", "dolore al", "sintomo")) and not any(m in blob for m in o_markers):
            p3_issues.append(f"P3_possibile_sintomo: {it['condizione']}")

    p1_issues = []
    for it in buckets["P1"]:
        blob = f"{it['condizione']} {it['descrizione']} {it['motivazione']}".lower()
        if any(m in blob for m in o_markers) and "dolore" not in blob and "fastidio" not in blob:
            p1_issues.append(f"P1_possibile_leak_O: {it['condizione']}")
        if it["tipo_pdf"] != "Attuale" and str(it.get("tipo") or "").lower() != "attuale":
            p1_issues.append(f"P1_tipo_non_Attuale: {it['tipo_pdf']} — {it['condizione']}")

    p1_empty = counts["P1"] == 0 and len(s_domains) > 0

    # S readability
    s_len = len(s_desc)
    bullet_n = len(re.findall(r"(?m)^\s*[-•]\s+", s_desc))
    livello_n = len(re.findall(r"A livello\s+", s_desc, re.I))
    distretto_n = len(re.findall(r"Distretto\s*:", s_desc, re.I))
    dump_s = bool(re.search(r"SUBJECTIVE|OBIETTIVO|ASSESSMENT|PLAN|TART|Sticky", s_desc, re.I))
    s_breve = s_len < 350 and (bullet_n <= 1) and len(s_domains) >= 2
    s_notes = []
    if s_breve:
        s_notes.append(f"S_breve_sospetta: chars={s_len} bullets={bullet_n} domains={s_domains}")
    if dump_s:
        s_notes.append("S_dump_OAP_o_jargon")
    if livello_n or distretto_n:
        s_notes.append(f"S_elenco_vietato: A_livello={livello_n} Distretto={distretto_n}")
    if s_len > 1800:
        s_notes.append(f"S_molto_lunga: chars={s_len}")

    pdf_info = parse_pdf_sections(pdf_txt)

    # Contract verdict
    contract_ok = True
    contract_partial = False
    reasons = []
    if burned_c or burned_p:
        reasons.append("BRUCIATO")
        contract_ok = False
    if p1_empty:
        reasons.append("P1_vuoto_con_domini_S")
        contract_ok = False
    if missing_domains:
        reasons.append(f"domini_S_senza_P1: {missing_domains}")
        contract_ok = False
        contract_partial = True
    if p3_issues:
        reasons.append(f"P3_impuro: {p3_issues[:3]}")
        contract_partial = True
        contract_ok = False
    if p1_issues:
        reasons.append(f"P1_issues: {p1_issues[:3]}")
        contract_partial = True
        contract_ok = False
    if s_notes:
        reasons.append(f"S_issues: {s_notes}")
        contract_partial = True
        # short S alone may be partial not hard fail if P1 coverage ok
        if any("dump" in x.lower() for x in s_notes):
            contract_ok = False
    if counts["P3"] == 0 and len(re.sub(r"\s+", "", o_blob)) > 150:
        reasons.append("O_presente_ma_P3=0")
        contract_partial = True
        contract_ok = False
    if counts["P2"] == 0 and re.search(
        r"intervent|protesi|frattur|trauma|farmac|tiroid|bite|artroscop", s_storia, re.I
    ):
        reasons.append("APR_in_S_ma_P2=0")
        contract_partial = True

    if contract_ok and not reasons:
        verdict = "ok"
    elif contract_ok and contract_partial:
        verdict = "parziale"
    elif not contract_ok and (missing_domains or p1_empty or p3_issues or burned_c or burned_p):
        # hard fails
        if burned_c or burned_p or p1_empty or (missing_domains and len(missing_domains) == len(s_domains)):
            verdict = "no"
        else:
            verdict = "parziale"
    else:
        verdict = "parziale" if reasons else "ok"

    # Refine: if only minor S length / P2 missing → parziale; if P1 coverage full + P3 clean + not burned → ok even with soft notes
    hard = bool(burned_c or burned_p or p1_empty or missing_domains or p3_issues or (counts["P3"] == 0 and len(o_blob) > 150))
    soft_only = bool(reasons) and not hard and not p1_issues
    if hard and (p1_empty or burned_c or burned_p or (missing_domains and len(missing_domains) >= max(1, len(s_domains) - 0))):
        if p1_empty or burned_c or burned_p or len(missing_domains) >= 2:
            verdict = "no"
        else:
            verdict = "parziale"
    elif hard:
        verdict = "parziale"
    elif soft_only:
        verdict = "parziale"
    elif not reasons:
        verdict = "ok"
    else:
        verdict = "parziale" if reasons else "ok"

    # paziente codice
    paz_cod = pid_label if isinstance(pid_label, str) else None
    try:
        key = pid if pid is not None else raw_pid
        if key is not None:
            prow = cur.execute("SELECT * FROM pazienti WHERE id=?", (key,)).fetchone()
            if not prow and isinstance(pid_label, str):
                prow = cur.execute(
                    "SELECT * FROM pazienti WHERE codice=? OR codice_paziente=?",
                    (pid_label, pid_label),
                ).fetchone()
            if prow:
                pd = dict(prow)
                paz_cod = pd.get("codice") or pd.get("codice_paziente") or paz_cod
                if pid is None:
                    try:
                        pid = int(pd.get("id"))
                    except Exception:
                        pass
    except Exception:
        pass

    return {
        "analisi_id": aid,
        "colloquio_id": cid,
        "paziente_id": pid if pid is not None else pid_label,
        "paziente_codice": paz_cod,
        "data_analisi": row.get("data_analisi"),
        "holdout_fresco": not (burned_c or burned_p),
        "burned_colloquio": burned_c,
        "burned_paziente": burned_p,
        "counts": counts,
        "ambito_counter": dict(Counter(str(c.get("ambito_ui")) for c in codes if isinstance(c, dict))),
        "tipo_counter": dict(Counter(str(c.get("tipo")) for c in codes if isinstance(c, dict))),
        "s_len": s_len,
        "s_domains": s_domains,
        "s_domain_p1_coverage": coverage,
        "missing_p1_domains": missing_domains,
        "p1_empty": p1_empty,
        "p1_issues": p1_issues,
        "p3_issues": p3_issues,
        "s_notes": s_notes,
        "s_preview": clip(s_desc, 800),
        "storia_preview": clip(s_storia, 500),
        "o_len": len(o_blob),
        "grezzo_len": len(grezzo or ""),
        "pdf": pdf_info,
        "items": buckets,
        "reasons": reasons,
        "verdict": verdict,
    }


def main():
    pdf_texts = extract_pdfs()
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    report = {}
    for aid in PDFS:
        report[aid] = audit_one(cur, aid, pdf_texts[aid])

    out_json = OUT / "audit_494_495_report.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = []
    lines.append("HOLDOUT AUDIT 494/495 — contratto P1/P2/P3")
    lines.append("=" * 72)
    for aid, r in report.items():
        lines.append("")
        lines.append(f"### ANALISI {aid}")
        lines.append(
            f"colloquio={r['colloquio_id']} paziente={r['paziente_id']} codice={r['paziente_codice']} "
            f"fresco={r['holdout_fresco']} burned_c={r['burned_colloquio']} burned_p={r['burned_paziente']}"
        )
        lines.append(f"data_analisi={r['data_analisi']} grezzo_len={r['grezzo_len']} S_len={r['s_len']} O_len={r['o_len']}")
        lines.append(f"counts={r['counts']} ambito={r['ambito_counter']} tipo={r['tipo_counter']}")
        lines.append(f"S_domains={r['s_domains']} missing_P1={r['missing_p1_domains']} P1_vuoto={r['p1_empty']}")
        lines.append(f"coverage={json.dumps(r['s_domain_p1_coverage'], ensure_ascii=False)}")
        lines.append(f"p1_issues={r['p1_issues']}")
        lines.append(f"p3_issues={r['p3_issues']}")
        lines.append(f"s_notes={r['s_notes']}")
        lines.append(f"pdf={json.dumps(r['pdf'], ensure_ascii=False)[:500]}")
        lines.append(f"S: {r['s_preview']}")
        lines.append(f"Storia: {r['storia_preview']}")
        for b in ("P1", "P2", "P3", "UNK"):
            items = r["items"][b]
            lines.append(f"-- {b} ({len(items)}) --")
            for i, it in enumerate(items, 1):
                lines.append(
                    f"  {i}. [{it.get('tipo_pdf')}] {it.get('condizione')} | "
                    f"dist={it.get('distretto')} lat={it.get('lateralita')} | "
                    f"ICD={it.get('codice')} ICF={it.get('codice_icf')}"
                )
        lines.append(f"REASONS: {r['reasons']}")
        lines.append(f"VERDICT: {r['verdict']}")

    # summary table
    lines.append("")
    lines.append("TABELLA")
    lines.append(
        f"{'analisi':>7} {'col':>5} {'paz':>5} {'fresco':>6} {'P1':>3} {'P2':>3} {'P3':>3} "
        f"{'domS':>4} {'gapP1':>5} {'Slen':>5} {'verdict':>8}"
    )
    for aid, r in report.items():
        lines.append(
            f"{aid:>7} {r['colloquio_id']:>5} {r['paziente_id']:>5} "
            f"{'SI' if r['holdout_fresco'] else 'NO':>6} "
            f"{r['counts']['P1']:>3} {r['counts']['P2']:>3} {r['counts']['P3']:>3} "
            f"{len(r['s_domains']):>4} {len(r['missing_p1_domains']):>5} {r['s_len']:>5} "
            f"{r['verdict']:>8}"
        )

    text = "\n".join(lines)
    (OUT / "audit_494_495.txt").write_text(text, encoding="utf-8")
    print(text)
    print(f"\nWrote {out_json}")


if __name__ == "__main__":
    main()
