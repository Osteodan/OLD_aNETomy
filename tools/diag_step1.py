# -*- coding: utf-8 -*-
"""Diagnostica del PRIMO stadio: grezzo (ASR) -> LLM Step 1 (narrativa + facts).

Esegue SOLO lo Step 1 sul grezzo di un colloquio e salva su file UTF-8:
  - input grezzo (lunghezza + anteprima);
  - RISPOSTA GREZZA del modello (per vedere leak/troncamenti prima di ogni bonifica);
  - narrativa RAW (dal JSON) vs narrativa BONIFICATA (sanitize) + se c'erano leak;
  - tabella dei `facts` (tipo, temporalita, distretto, lateralita, sezione, rilevante, testo);
  - conteggi degli altri array (pre_soap, uncertain_items, excluded_noise, red_flags).

Richiede la chiave nell'ambiente:
    $env:GEMINI_API_KEY="..."; python tools/diag_step1.py --colloquio 177

L'output completo (con accentate corrette) va in: tools/_diag_step1_<id>.txt
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_ANETOMY_DIR = Path(__file__).resolve().parent.parent
if str(_ANETOMY_DIR) not in sys.path:
    sys.path.insert(0, str(_ANETOMY_DIR))

from core.config import Config
from core.database import DatabaseManager
from core.colloquio_archivio_testi import grezzo_per_pipeline_ai
from core.clinical_extract_step1 import build_step1_user_prompt, parse_step1_json_response
from core.step1_sanitize import has_structured_leak, sanitize_step1_narrativa
from models.colloqui import ColloquioModel


def _run_llm_raw(svc, grezzo: str, api_key: str, modello: str) -> tuple[str, float]:
    """Replica fedele del calcolo inner, ma RITORNA il testo grezzo del modello."""
    import time
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    generation_config = {"temperature": 0.15, "top_p": 0.85, "top_k": 25, "max_output_tokens": 8192}
    model = genai.GenerativeModel(model_name=modello, generation_config=generation_config)
    full_prompt = (
        f"{svc.SYSTEM_INSTRUCTIONS}\n\n"
        "**STEP 1 — Medical Clinical Scribe: JSON con `narrativa_clinica_estratta` "
        "(sezioni ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN); **vietato** JSON `analisi_soap`, codici ICD/ICF:**\n"
        + build_step1_user_prompt(grezzo)
    )
    t0 = time.time()
    response = svc._generate_content_with_rpc_timeout(model, full_prompt, svc.GEMINI_RPC_TIMEOUT_SEC)
    return (svc._extract_response_text(response) or ""), time.time() - t0


def _facts_table(facts: list) -> str:
    if not facts:
        return "  (nessun fact)"
    rows = []
    for f in facts:
        if not isinstance(f, dict):
            rows.append(f"  - {f!r}")
            continue
        rows.append(
            "  - [{fid}] tipo={tipo} temp={temp} distretto={dist} lat={lat} sez={sez} rilev={ril}\n"
            "      testo: {testo}".format(
                fid=f.get("fact_id", "?"),
                tipo=f.get("tipo", "-"),
                temp=f.get("temporalita", "-"),
                dist=f.get("distretto", "-") or "-",
                lat=f.get("lateralita", "-") or "-",
                sez=f.get("sezione_soap_probabile", "-") or "-",
                ril=f.get("clinicamente_rilevante", "-"),
                testo=(f.get("testo", "") or "").strip(),
            )
        )
    return "\n".join(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--colloquio", type=int, default=177)
    args = ap.parse_args()

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERRORE: imposta GEMINI_API_KEY nell'ambiente per eseguire lo Step 1 reale.")
        print('  PowerShell:  $env:GEMINI_API_KEY="la-tua-chiave"; python tools/diag_step1.py --colloquio 177')
        return 2

    cm = ColloquioModel(DatabaseManager(Config.DB_PATH))
    colloquio = cm.get_colloquio_by_id(args.colloquio)
    if not colloquio:
        print(f"ERRORE: colloquio {args.colloquio} non trovato.")
        return 2
    grezzo = grezzo_per_pipeline_ai(colloquio)
    if not grezzo:
        print("ERRORE: nessun testo grezzo per la pipeline AI.")
        return 2

    from services.gemini_service import GeminiService

    svc = GeminiService()
    if not svc.GEMINI_AVAILABLE:
        print("ERRORE: SDK Gemini non disponibile nell'ambiente.")
        return 2
    modello = svc._get_compatible_model(api_key, Config.GEMINI_MODEL_DEFAULT)

    print(f"Eseguo Step 1 su colloquio {args.colloquio} (grezzo {len(grezzo)} char) con {modello}...")
    raw, secs = _run_llm_raw(svc, grezzo, api_key, modello)
    print(f"Risposta ricevuta in {secs:.1f}s: {len(raw)} caratteri grezzi.")

    # Parsing ufficiale (post-bonifica) + parsing diretto del JSON per i facts.
    narr_sanitized, parsed = parse_step1_json_response(raw)
    data = parsed if isinstance(parsed, dict) else {}
    narr_raw = (data.get("narrativa_clinica_estratta") or "") if data else ""
    facts = data.get("facts") or []
    leak_raw = has_structured_leak(narr_raw) if narr_raw else None
    _, changed = sanitize_step1_narrativa(narr_raw) if narr_raw else ("", False)

    # Sospetto troncamento: il JSON non si chiude con '}'.
    troncato = bool(raw) and not raw.rstrip().endswith("}")

    out = Path(__file__).resolve().parent / f"_diag_step1_{args.colloquio}.txt"
    with out.open("w", encoding="utf-8") as fh:
        w = lambda s="": fh.write(str(s) + "\n")
        w("=" * 72); w(f"DIAGNOSTICA STEP 1 — colloquio {args.colloquio} — modello {modello} — {secs:.1f}s"); w("=" * 72)
        w(f"\nINPUT grezzo: {len(grezzo)} caratteri")
        w("-" * 72); w(grezzo[:1500] + ("\n…[anteprima troncata]…" if len(grezzo) > 1500 else ""))

        w("\n" + "=" * 72); w(f"RISPOSTA GREZZA DEL MODELLO: {len(raw)} caratteri | troncata={troncato}"); w("=" * 72)
        w(raw)

        w("\n" + "=" * 72); w(f"NARRATIVA (raw dal JSON): {len(narr_raw)} caratteri | structured_leak={leak_raw} | sanitize_changes={changed}"); w("=" * 72)
        w(narr_raw or "(assente / JSON non parsato)")

        w("\n" + "=" * 72); w(f"NARRATIVA (dopo bonifica): {len(narr_sanitized)} caratteri"); w("=" * 72)
        w(narr_sanitized or "(vuota)")

        w("\n" + "=" * 72); w(f"FACTS: {len(facts)} elementi"); w("=" * 72)
        w(_facts_table(facts))

        w("\n" + "=" * 72); w("ALTRI ARRAY (conteggi)"); w("=" * 72)
        for k in ("pre_soap", "uncertain_items", "excluded_noise", "red_flags_analysis", "tart_gradi_espliciti"):
            v = data.get(k)
            w(f"  {k}: {len(v) if isinstance(v, list) else '—'}")
            if isinstance(v, list) and v:
                for it in v:
                    w(f"      - {json.dumps(it, ensure_ascii=False) if isinstance(it, (dict, list)) else it}")

    # Riepilogo ASCII-safe a console.
    print("\n--- RIEPILOGO ---")
    print(f"  risposta grezza: {len(raw)} char | troncata: {troncato}")
    print(f"  narrativa raw: {len(narr_raw)} char | leak scaffolding: {leak_raw} | bonifica modifica: {changed}")
    print(f"  narrativa bonificata: {len(narr_sanitized)} char")
    print(f"  facts: {len(facts)} | pre_soap: {len(data.get('pre_soap') or [])} | "
          f"uncertain: {len(data.get('uncertain_items') or [])} | "
          f"red_flags: {len(data.get('red_flags_analysis') or [])}")
    print(f"\nOutput completo (UTF-8, accentate corrette): {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
