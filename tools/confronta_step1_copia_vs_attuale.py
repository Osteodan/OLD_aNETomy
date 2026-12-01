# -*- coding: utf-8 -*-
"""
Confronto Step 1: versione Copia (ora attiva) vs versione attuale (backup).

Uso:
  python tools/confronta_step1_copia_vs_attuale.py [--colloquio-id 183] [--run-llm]

Senza --run-llm: confronta prompt + Step1 già salvato in DB (attuale) vs struttura attesa.
Con --run-llm: riestrae Step1 con il codice Copia attivo e salva il confronto in tools/step1_confronti/.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

BAK = ROOT / "tools" / "step1_attuale_backup"
OUT_DIR = ROOT / "tools" / "step1_confronti"
DB = ROOT / "data" / "anetomy_database.db"


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Impossibile caricare {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _estratto_counts(parsed: Optional[Dict[str, Any]]) -> Dict[str, int]:
    if not isinstance(parsed, dict):
        return {}
    estr = parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return {}
    out: Dict[str, int] = {}
    for k, v in estr.items():
        if isinstance(v, list):
            out[k] = sum(1 for x in v if str(x).strip())
        elif isinstance(v, str) and v.strip():
            out[k] = 1
    return out


def _load_colloquio(cid: int) -> Dict[str, Any]:
    con = sqlite3.connect(str(DB))
    con.row_factory = sqlite3.Row
    row = con.execute(
        """
        SELECT id, tipo_colloquio, testo_colloquio_grezzo, testo_colloquio,
               step1_clinical_extract, step1_clinical_extract_json
        FROM colloqui WHERE id=?
        """,
        (cid,),
    ).fetchone()
    con.close()
    if not row:
        raise SystemExit(f"Colloquio {cid} non trovato")
    return dict(row)


def _parse_step1_json(raw: str) -> Optional[Dict[str, Any]]:
    t = (raw or "").strip()
    if not t:
        return None
    try:
        data = json.loads(t)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def confronta_prompts(grezzo: str) -> Dict[str, Any]:
    from core.clinical_extract_step1 import (
        STEP1_SYSTEM_BRIEF as sys_copia,
        build_step1_user_prompt as prompt_copia,
    )

    bak_mod = _load_module(BAK / "clinical_extract_step1.py", "clinical_extract_step1_attuale")
    sys_att = bak_mod.STEP1_SYSTEM_BRIEF
    prompt_att = bak_mod.build_step1_user_prompt(grezzo)
    prompt_cop = prompt_copia(grezzo)
    return {
        "system_copia_chars": len(sys_copia),
        "system_attuale_chars": len(sys_att),
        "prompt_copia_chars": len(prompt_cop),
        "prompt_attuale_chars": len(prompt_att),
        "copia_ha_soap_seed": "soap_seed" in prompt_cop,
        "attuale_ha_soap_seed": "soap_seed" in prompt_att,
        "copia_ha_chi_parla": "CHI PARLA" in prompt_cop,
        "attuale_ha_chi_parla": "CHI PARLA" in prompt_att,
        "copia_ha_p0": "P0 — Array" in prompt_cop,
        "attuale_ha_p0": "P0 — Array" in prompt_att,
        "system_copia_head": sys_copia[:220],
        "system_attuale_head": sys_att[:220],
    }


def riepilogo_parsed(label: str, parsed: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not parsed:
        return {"label": label, "ok": False}
    narr = str(parsed.get("narrativa_clinica_estratta") or "")
    counts = _estratto_counts(parsed)
    return {
        "label": label,
        "ok": True,
        "narrativa_chars": len(narr),
        "narrativa_head": narr[:500],
        "estratto_counts": counts,
        "estratto_totale_bullet": sum(counts.values()),
        "ha_soap_seed": isinstance(parsed.get("soap_seed"), dict),
        "ha_cmr": isinstance(parsed.get("clinical_medical_reasoning"), dict),
        "sintomi_attuali": (parsed.get("estratto_strutturato") or {}).get("sintomi_attuali")
        if isinstance(parsed.get("estratto_strutturato"), dict)
        else [],
        "reperti": (parsed.get("estratto_strutturato") or {}).get("reperti_obiettivi_terapista")
        if isinstance(parsed.get("estratto_strutturato"), dict)
        else [],
        "piano": (parsed.get("estratto_strutturato") or {}).get("piano_esplicito")
        if isinstance(parsed.get("estratto_strutturato"), dict)
        else [],
    }


def run_llm_copia(grezzo: str, tipo: str = "primo", colloquio_id: int | None = None) -> Dict[str, Any]:
    from services.gemini_service import GeminiService

    svc = GeminiService()
    api_key = getattr(svc, "api_key", None) or os.getenv("GEMINI_API_KEY") or os.getenv(
        "GOOGLE_API_KEY"
    )
    if not api_key:
        try:
            from core.config import Config

            api_key = getattr(Config, "GEMINI_API_KEY", None) or getattr(
                Config, "GOOGLE_API_KEY", None
            )
        except Exception:
            pass
    if not api_key:
        # prova env file / secrets tipici
        for env_name in ("ANETOMY_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
            api_key = os.getenv(env_name)
            if api_key:
                break
    if not api_key:
        raise SystemExit("Nessuna API key Gemini trovata — impossibile --run-llm")

    contesto = "evolutiva" if (tipo or "").lower().startswith("evol") else "primo colloquio"
    modello = getattr(svc, "model_name", None) or "gemini-2.5-flash"
    testo, applied, parsed = svc._prepara_testo_step1_clinico(
        grezzo,
        api_key,
        modello,
        contesto_label=contesto,
        colloquio_id=colloquio_id,
    )
    return {
        "narrativa": testo,
        "parsed": parsed if isinstance(parsed, dict) else None,
        "applied": applied,
        "meta": {"applied": applied, "model": modello},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--colloquio-id", type=int, default=183)
    ap.add_argument("--run-llm", action="store_true")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    row = _load_colloquio(args.colloquio_id)
    grezzo = (row.get("testo_colloquio_grezzo") or row.get("testo_colloquio") or "").strip()
    if not grezzo:
        raise SystemExit(f"Colloquio {args.colloquio_id} senza grezzo")

    attuale_db = _parse_step1_json(row.get("step1_clinical_extract_json") or "")
    if not attuale_db and (row.get("step1_clinical_extract") or "").strip().startswith("{"):
        attuale_db = _parse_step1_json(row["step1_clinical_extract"])

    prompt_cmp = confronta_prompts(grezzo)
    report: Dict[str, Any] = {
        "colloquio_id": args.colloquio_id,
        "tipo_colloquio": row.get("tipo_colloquio"),
        "grezzo_chars": len(grezzo),
        "prompt_compare": prompt_cmp,
        "step1_attuale_db": riepilogo_parsed("attuale_db", attuale_db),
    }

    if args.run_llm:
        print("Eseguo Step1 LLM con codice Copia (attivo)…")
        llm = run_llm_copia(
            grezzo,
            str(row.get("tipo_colloquio") or "primo"),
            colloquio_id=args.colloquio_id,
        )
        report["step1_copia_llm"] = riepilogo_parsed("copia_llm", llm.get("parsed"))
        report["step1_copia_llm_meta"] = llm.get("meta")
        # Se parsed è None ma narrativa c'è, prova a ri-parsare
        if not llm.get("parsed") and (llm.get("narrativa") or "").strip():
            report["step1_copia_llm"]["narrativa_chars"] = len(llm["narrativa"])
            report["step1_copia_llm"]["narrativa_head"] = llm["narrativa"][:500]
            report["step1_copia_llm"]["ok"] = True
        (OUT_DIR / f"colloquio_{args.colloquio_id}_copia_full.json").write_text(
            json.dumps(
                llm.get("parsed")
                or {"narrativa_clinica_estratta": llm.get("narrativa") or ""},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        if attuale_db:
            (OUT_DIR / f"colloquio_{args.colloquio_id}_attuale_db.json").write_text(
                json.dumps(attuale_db, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    out_path = OUT_DIR / f"colloquio_{args.colloquio_id}_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # Stampa riassunto leggibile
    print("=== PROMPT ===")
    for k, v in prompt_cmp.items():
        if k.endswith("_head"):
            continue
        print(f"  {k}: {v}")
    print("\n=== STEP1 ATTUALE (DB) ===")
    print(json.dumps(report["step1_attuale_db"], ensure_ascii=False, indent=2)[:2500])
    if args.run_llm:
        print("\n=== STEP1 COPIA (LLM fresco) ===")
        print(json.dumps(report["step1_copia_llm"], ensure_ascii=False, indent=2)[:2500])
    print(f"\nReport: {out_path}")


if __name__ == "__main__":
    main()
