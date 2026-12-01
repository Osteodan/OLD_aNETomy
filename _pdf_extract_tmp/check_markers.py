# -*- coding: utf-8 -*-
import sys
import json
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
for aid in (501, 502):
    d = json.loads(
        Path(
            rf"c:\Users\sfeno\Desktop\aNETomy - Copia\_pdf_extract_tmp\analisi_{aid}.json"
        ).read_text(encoding="utf-8")
    )
    soap = d["analisi_soap"]
    for sec in ("subjective", "objective", "assessment", "plan"):
        blob = json.dumps(soap.get(sec) or {}, ensure_ascii=False)
        low = blob.lower()
        hits = [
            n
            for n in (
                "recupero automatico",
                "operatore:",
                "paziente:",
                "[00:",
                "coglioni",
                "nte ha",
                "barcollame",
            )
            if n in low
        ]
        print(aid, sec, "hits", hits, "len", len(blob))
    print(aid, "warnings", soap.get("_pipeline_warnings"))
    print(aid, "s_agent", soap.get("_soap_s_agent_report"))
    for i, c in enumerate(d["codici_icd"]):
        if isinstance(c, dict):
            cond = (c.get("condizione") or "")[:90]
            code = c.get("codice") or c.get("code_icf") or c.get("codice_icf")
            print(f"  ICD{i}: tipo={c.get('tipo')} code={code} cond={cond!r}")
