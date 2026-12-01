# -*- coding: utf-8 -*-
"""Deep audit: classify via product rules + dump full codes + PDF sections."""
from __future__ import annotations

import inspect
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core.codici_ambito_clinico import (  # noqa: E402
    AMBITO_COSTANTE,
    AMBITO_DINAMICO,
    AMBITO_VALUTAZIONE_O,
    classifica_ambito_codice_soap,
)
from core.codici_distribuzione_regole import (  # noqa: E402
    AMBITO_P1,
    AMBITO_P2,
    AMBITO_P3,
    allinea_coerenza_distribuzione_p1_p2,
    codice_e_riga_p3,
    inferisci_blocco_target,
)

DB = ROOT / "data" / "anetomy_database.db"
PDFS = {
    482: Path(r"c:\Users\sfeno\Downloads\SOAP_482_20261006_230020.pdf"),
    483: Path(r"c:\Users\sfeno\Downloads\SOAP_483_20261006_230358.pdf"),
}
OUT = ROOT / "_audit_p1p2p3_report.json"

DOMAIN_PATS = {
    "cervicale": r"cervical|collo|nuca",
    "lombare": r"lombar|\bschiena\b",
    "dorsale": r"dorsal|toracic",
    "ginocchio": r"ginocchi",
    "anca": r"\banca\b|coxofemor|passegger",
    "spalla": r"spalla",
    "mascella": r"mascell|\batm\b|mastic|brux",
    "piede": r"piede|alluce|caviglia|capsulit",
    "vestibolare": r"sballo|instabilit|vertigin|ubriac|equilibrio|formicol",
    "polso": r"polso|scafoide",
    "omero": r"omero",
}


def domains(text: str) -> list[str]:
    t = text or ""
    return [k for k, p in DOMAIN_PATS.items() if re.search(p, t, re.I)]


def clip(s, n=180):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n] + "…"


def pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    r = PdfReader(str(path))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def blocco_label(b: str) -> str:
    if b in (AMBITO_P1, AMBITO_DINAMICO):
        return "P1"
    if b in (AMBITO_P2, AMBITO_COSTANTE):
        return "P2"
    if b in (AMBITO_P3, AMBITO_VALUTAZIONE_O):
        return "P3"
    return str(b)


def main() -> None:
    print("allinea sig:", inspect.signature(allinea_coerenza_distribuzione_p1_p2))
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    report: dict = {"analisi": {}}

    for aid in (482, 483):
        row = dict(cur.execute("SELECT * FROM analisi WHERE id=?", (aid,)).fetchone())
        soap = json.loads(row["analisi_soap"] or "{}")
        codes = json.loads(row["codici_icd"] or "[]")
        col = dict(cur.execute("SELECT * FROM colloqui WHERE id=?", (row["colloquio_id"],)).fetchone())
        grezzo = col.get("testo_colloquio_grezzo") or col.get("testo_colloquio") or ""
        sub = soap.get("subjective") or {}
        obj = soap.get("objective") or {}
        s_desc = str(sub.get("descrizione_sintomi") or "")
        s_storia = str(sub.get("storia_clinica") or "")
        o_blob = json.dumps(obj, ensure_ascii=False)

        ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
        pc = ass.get("problemi_clinici") if isinstance(ass.get("problemi_clinici"), list) else []
        problemi_by_n = {
            p.get("problema_n"): p
            for p in pc
            if isinstance(p, dict) and p.get("problema_n") is not None
        }

        buckets: dict[str, list] = defaultdict(list)
        for i, c in enumerate(codes):
            if not isinstance(c, dict):
                buckets["RAW"].append({"i": i, "raw": str(c)[:120]})
                continue
            amb = classifica_ambito_codice_soap(c, problemi_by_n)
            blocco = inferisci_blocco_target(c, problemi_by_n)
            lab = blocco_label(blocco)
            lato = next(
                (c[k] for k in c if "lato" in k.lower() and c[k] not in (None, "")),
                None,
            )
            item = {
                "i": i,
                "ambito": amb,
                "blocco": blocco,
                "label": lab,
                "tipo": c.get("tipo"),
                "fonte": c.get("fonte_codifica"),
                "origine": c.get("origine_codifica"),
                "ambito_ui": c.get("ambito_ui"),
                "codice": c.get("codice") or c.get("codice_icd"),
                "icf": c.get("codice_icf"),
                "regione": c.get("regione_anatomica") or c.get("distretto_icf"),
                "lato": lato,
                "condizione": clip(c.get("condizione") or "", 220),
                "is_p3_helper": codice_e_riga_p3(c),
                "empty_cond": not str(c.get("condizione") or "").strip(),
                "empty_code": not bool(
                    c.get("codice") or c.get("codice_icd") or c.get("codice_icf")
                ),
            }
            buckets[lab].append(item)

        counts = {k: len(v) for k, v in buckets.items()}
        print("=" * 72)
        print(f"ANALISI {aid} col={row['colloquio_id']} PRODUCT_COUNTS={counts}")
        print(
            f"  S domains={domains(s_desc)} storia={domains(s_storia)} "
            f"grezzo={domains(grezzo)} O={domains(o_blob)}"
        )
        conf = soap.get("_conformita_gate") or {}
        rim = (conf.get("rimedi") if isinstance(conf, dict) else {}) or {}
        print(
            "  rimedi.codici_p1_p2_coerenza:",
            json.dumps(rim.get("codici_p1_p2_coerenza"), ensure_ascii=False)[:500],
        )
        mc = (soap.get("assessment") or {}).get("metriche_codici")
        print("  metriche_codici:", json.dumps(mc, ensure_ascii=False)[:400] if mc else None)

        errors: list[str] = []
        for lab, items in buckets.items():
            for it in items:
                if it.get("empty_cond"):
                    errors.append(f"EMPTY_COND [{lab}] i={it['i']}")
                if it.get("empty_code"):
                    errors.append(
                        f"EMPTY_CODE [{lab}] i={it['i']} cond={it['condizione'][:60]}"
                    )
                cond = it.get("condizione") or ""
                reg = str(it.get("regione") or "").lower()
                if re.search(r"cervical", cond, re.I) and "anca" in reg:
                    errors.append(f"SEDE_MISMATCH cervical→anca [{lab}] {cond[:80]}")
                if re.search(r"\banca\b", cond, re.I) and "cervic" in reg:
                    errors.append(f"SEDE_MISMATCH anca→cervicale [{lab}] {cond[:80]}")
                if cond.strip().lower() in ("lombare", "cervicale", "dolore", "fastidio"):
                    errors.append(f"STUB [{lab}] {cond}")

        def cdom(items):
            return domains(
                " ".join(f"{it.get('condizione','')} {it.get('regione','')}" for it in items)
            )

        p1d, p2d, p3d = (
            cdom(buckets.get("P1", [])),
            cdom(buckets.get("P2", [])),
            cdom(buckets.get("P3", [])),
        )
        s_dom = domains(s_desc)
        gap_p1_strict = sorted(set(s_dom) - set(p1d))
        gap_p2: list[str] = []
        if counts.get("P2", 0) == 0 and re.search(
            r"intervent|frattur|trauma|pregress", s_storia, re.I
        ):
            gap_p2.append("NO_P2")
        gap_p3: list[str] = []
        if counts.get("P3", 0) == 0:
            gap_p3.append("NO_P3")

        fail: list[str] = []
        if counts.get("P1", 0) == 0:
            fail.append("NO_P1")
        if gap_p1_strict:
            fail.append(f"P1_GAP={gap_p1_strict}")
        if counts.get("P2", 0) == 0 and "NO_P2" in gap_p2:
            fail.append("NO_P2")
        if counts.get("P3", 0) == 0:
            fail.append("NO_P3")
        hard = [e for e in errors if e.startswith(("SEDE_MISMATCH", "STUB", "EMPTY_"))]
        if hard:
            fail.append(f"HARD={hard[:8]}")
        status = "PASS" if not fail else "FAIL"

        for lab in ("P1", "P2", "P3"):
            print(f"  -- {lab} n={len(buckets.get(lab, []))} domains={cdom(buckets.get(lab, []))} --")
            for it in buckets.get(lab, [])[:15]:
                flags = []
                if it["empty_cond"]:
                    flags.append("EMPTY_COND")
                if it["empty_code"]:
                    flags.append("EMPTY_CODE")
                print(
                    f"    [{it['i']}] {flags} tipo={it['tipo']} fonte={it['fonte']} "
                    f"orig={it['origine']} ambito_ui={it['ambito_ui']}"
                )
                print(
                    f"         code={it['codice']} icf={it['icf']} "
                    f"reg={it['regione']} lat={it['lato']}"
                )
                print(f"         {it['condizione']}")

        print(f"  gaps P1_strict={gap_p1_strict} P2={gap_p2} P3={gap_p3}")
        print(f"  errors={errors}")
        print(f"  STATUS={status} fail={fail}")

        # allinea dry-run
        try:
            codes2 = json.loads(json.dumps(codes))
            soap2 = json.loads(json.dumps(soap))
            params = list(inspect.signature(allinea_coerenza_distribuzione_p1_p2).parameters)
            out = None
            for trial in (
                lambda: allinea_coerenza_distribuzione_p1_p2(codes2, soap2),
                lambda: allinea_coerenza_distribuzione_p1_p2(soap2, codes2),
                lambda: allinea_coerenza_distribuzione_p1_p2(codici=codes2, soap=soap2),
                lambda: allinea_coerenza_distribuzione_p1_p2(codes2),
            ):
                try:
                    out = trial()
                    break
                except TypeError:
                    continue
            if out is None:
                print("  allinea: no matching call shape; params=", params)
            else:
                maybe_codes = None
                if isinstance(out, tuple):
                    print(
                        "  allinea tuple:",
                        [
                            type(x).__name__
                            + (f":{len(x)}" if hasattr(x, "__len__") else "")
                            for x in out
                        ],
                    )
                    maybe_codes = (
                        out[0]
                        if isinstance(out[0], list)
                        else (out[1] if len(out) > 1 and isinstance(out[1], list) else None)
                    )
                elif isinstance(out, list):
                    maybe_codes = out
                elif isinstance(out, dict):
                    print("  allinea dict keys", list(out.keys())[:20])
                    maybe_codes = out.get("codici") or out.get("codici_icd")
                if isinstance(maybe_codes, list):
                    after = Counter()
                    for c in maybe_codes:
                        if isinstance(c, dict):
                            after[
                                blocco_label(inferisci_blocco_target(c, problemi_by_n))
                            ] += 1
                    print("  after allinea counts:", dict(after))
        except Exception as e:
            print("  allinea ERR", type(e).__name__, e)

        pdf_info: dict = {}
        pdfp = PDFS[aid]
        if pdfp.exists():
            txt = pdf_text(pdfp)
            m = re.search(r"CLASSIFICAZIONE ICD-11\s*/\s*ICF([\s\S]{0,3000})", txt, re.I)
            block = m.group(1) if m else ""
            block_n = re.sub(r"[ \t]+", " ", block)
            print("  PDF CLASSIF excerpt:\n", block_n[:1800])
            pdf_info = {
                "len": len(txt),
                "has_classificazione": bool(m),
                "tokens": {
                    lab: len(re.findall(rf"\b{lab}\b", txt, re.I))
                    for lab in (
                        "P1",
                        "P2",
                        "P3",
                        "Attuali",
                        "Remoti",
                        "Seduta",
                        "ICF",
                        "baseline",
                    )
                },
                "excerpt": clip(block_n, 1200),
                "code_like": re.findall(
                    r"\b([A-Z][A-Z0-9]?\d{1,2}(?:\.\d+)?|[bds]\d{3})\b", txt
                )[:40],
            }
            print(
                "  PDF tokens",
                pdf_info["tokens"],
                "code_like",
                pdf_info["code_like"][:20],
            )

        report["analisi"][str(aid)] = {
            "colloquio_id": row["colloquio_id"],
            "counts": counts,
            "domains": {
                "S": s_dom,
                "grezzo": domains(grezzo),
                "O": domains(o_blob),
                "storia": domains(s_storia),
            },
            "bucket_domains": {"P1": p1d, "P2": p2d, "P3": p3d},
            "gaps": {"P1": gap_p1_strict, "P2": gap_p2, "P3": gap_p3},
            "errors": errors,
            "status": status,
            "fail_reasons": fail,
            "s_preview": clip(s_desc, 400),
            "storia_preview": clip(s_storia, 400),
            "codes": {k: v for k, v in buckets.items()},
            "pdf": pdf_info,
            "n_problemi": len(pc),
        }

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WROTE", OUT)


if __name__ == "__main__":
    main()
