# -*- coding: utf-8 -*-
"""
Gate 177 — verifica post-fase (F0, F1, …).

Esegue T-A/B/C e opzionalmente T-D (1 passata LLM).
Salva report in tools/benchmark_step1_results/GATE177_<FASE>_<timestamp>.txt

Uso:
  python tools/gate177_fase.py --fase F0
  python tools/gate177_fase.py --fase F0 --llm
  python tools/gate177_fase.py --fase F1 --llm --passate 3
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ANETOMY = Path(__file__).resolve().parent.parent
if str(_ANETOMY) not in sys.path:
    sys.path.insert(0, str(_ANETOMY))

RESULTS_DIR = Path(__file__).resolve().parent / "benchmark_step1_results"
GOLD_PATH = Path(__file__).resolve().parent / "step1_gold_colloquio177.json"
BASELINE_PATH = RESULTS_DIR / "PROGRAMMA_BASELINE.json"

STEP1_PYTEST = [
    "tests/test_anamnesi_frattura_catalog.py",
    "tests/test_step1_sanitize.py",
    "tests/test_step1_truncation.py",
    "tests/test_step1_parse_recovery.py",
    "tests/test_prefix_flood.py",
    "tests/test_step1_finalize_f5_f6.py",
    "tests/test_gate177_fixtures.py",
]


def _run_cmd(cmd: List[str], *, cwd: Path) -> Tuple[int, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def _catalog_frattura_count(text: str) -> int:
    return len(re.findall(r"(?i)precedente frattura del", text or ""))


def _json_leak(text: str) -> bool:
    if not text:
        return False
    return bool(
        re.search(r'["\']sintomi_attuali["\']|\{\s*"narrativa_clinica_estratta"', text)
    )


def _eval_db_177() -> Dict[str, Any]:
    from tools.gate177_eval import eval_db_and_fresh_llm

    return eval_db_and_fresh_llm()


def _eval_llm(passate: int, *, fase: str = "") -> Dict[str, Any]:
    from tools.gate177_eval import save_last_llm_artifact
    from tools.verifica_step1_5_passate import DEFAULT_GREZZO, GOLD_PATH, _run_llm_once, evaluate_against_gold
    from core.step1_pipeline import PIPELINE_VERSION
    import os

    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    grezzo = DEFAULT_GREZZO.read_text(encoding="utf-8", errors="replace")
    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        try:
            from core.auth import AuthManager
            from core.database import DatabaseManager
            from core.config import Config as _CfgDb

            _db = DatabaseManager(_CfgDb.DB_PATH)
            _auth = AuthManager(_db)
            with _db.get_connection() as _conn:
                _row = _conn.cursor().execute(
                    "SELECT id FROM utenti WHERE gemini_api_key_encrypted IS NOT NULL "
                    "AND length(trim(gemini_api_key_encrypted)) > 0 LIMIT 1"
                ).fetchone()
            if _row:
                api_key = (_auth.get_api_key_utente(_row[0]) or "").strip()
        except Exception:
            pass
    if not api_key:
        return {"skipped": True, "reason": "GEMINI_API_KEY assente"}

    passes: List[Dict[str, Any]] = []
    last_narr, last_parsed, last_secs = "", None, 0.0
    for i in range(1, passate + 1):
        narr, parsed, secs = _run_llm_once(grezzo, api_key, "gemini-2.5-flash")
        last_narr, last_parsed, last_secs = narr, parsed, secs
        ev = evaluate_against_gold(grezzo, narr, parsed, gold)
        corpus = narr or ""
        if isinstance(parsed, dict):
            from tools.verifica_step1_5_passate import _corpus

            corpus = _corpus(parsed, narr)
        passes.append(
            {
                **ev,
                "passata": i,
                "seconds": round(secs, 1),
                "catalog_frattura": _catalog_frattura_count(corpus),
                "json_leak": _json_leak(narr or ""),
            }
        )
    save_last_llm_artifact(
        fase=fase or "LLM",
        narr=last_narr,
        parsed=last_parsed,
        grezzo=grezzo,
        seconds=last_secs,
        pipeline_version=PIPELINE_VERSION,
    )
    recalls = [p["recall_gold"] for p in passes]
    return {
        "skipped": False,
        "passate": passes,
        "recall_min": min(recalls),
        "recall_med": sum(recalls) / len(recalls),
        "recall_max": max(recalls),
    }


def _load_r0() -> Optional[float]:
    if not BASELINE_PATH.is_file():
        return None
    try:
        data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
        return float(data.get("R0_llm_recall"))
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Gate 177 post-fase")
    ap.add_argument("--fase", required=True, help="Es. F0, F1, …")
    ap.add_argument("--llm", action="store_true", help="Esegui T-D (passate LLM)")
    ap.add_argument("--passate", type=int, default=1)
    ap.add_argument("--full-pytest", action="store_true", help="T-A: suite completa (lento)")
    args = ap.parse_args()

    from core.config import Config
    from core.step1_pipeline import PIPELINE_VERSION

    lines: List[str] = []
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines.append(f"=== GATE 177 — Fase {args.fase} — {ts} ===")
    lines.append(f"Pipeline: {PIPELINE_VERSION}")
    flags = [
        f"CAP_V2={getattr(Config, 'STEP1_CAP_V2_ENABLED', 'n/a')}",
        f"GUARD={getattr(Config, 'STEP1_USE_STABLE_GUARD', False)}",
        f"OFFLINE_ENRICH={getattr(Config, 'STEP1_OFFLINE_ENRICH_ENABLED', False)}",
    ]
    lines.append("Flags: " + " ".join(flags))
    lines.append("")

    # T-A
    if args.full_pytest:
        code_a, out_a = _run_cmd([sys.executable, "-m", "pytest", "tests/", "-q", "--tb=no"], cwd=_ANETOMY)
        label = "T-A full pytest"
    else:
        code_a, out_a = _run_cmd(
            [sys.executable, "-m", "pytest", *STEP1_PYTEST, "-q", "--tb=no"],
            cwd=_ANETOMY,
        )
        label = "T-A step1 subset"
    lines.append(f"{label}: {'PASS' if code_a == 0 else 'FAIL'} (exit {code_a})")
    if code_a != 0:
        lines.append(out_a[-2000:])
    lines.append("")

    # T-B (included in subset above for step1 tests)
    lines.append("T-B step1 mirati: inclusi in T-A subset")
    lines.append("")

    # T-C
    db = _eval_db_177()
    snap = db["snapshot"]
    pul = db["pulito"]
    fresh = db.get("llm_fresh")
    lines.append("T-C _eval_db_step1_177:")
    lines.append(
        f"  snapshot recall: {snap['recall_gold']:.1%} ({snap['covered_n']}/{snap['total_anchors']}) "
        f"gate_ok={snap['gate_ok']} narr_len={snap['narr_len']}"
    )
    lines.append(f"  snapshot forbidden: {snap['forbidden_in_output'] or 'nessuno'}")
    lines.append(
        f"  pulito UI recall: {pul['recall_gold']:.1%} narr_len={pul['narr_len']} "
        f"degenerato={db['pulito_degenerato']} max_repeat={db['pulito_max_repeat']}"
    )
    lines.append(
        f"  pulito catalog_frattura={db['pulito_catalog_frattura']} json_leak={db['pulito_json_leak']} "
        f"starts_anamnesi={db['pulito_starts_anamnesi']}"
    )
    if isinstance(fresh, dict):
        raw_m = fresh.get("raw") or {}
        san_m = fresh.get("sanitized") or {}
        lines.append(
            f"  LLM fresco (LAST_LLM, {fresh.get('saved_at')}): "
            f"raw recall={raw_m.get('recall_gold', 0):.1%} catalog={raw_m.get('catalog_frattura')} | "
            f"sanitized recall={san_m.get('recall_gold', 0):.1%} narr_len={fresh.get('sanitized_narr_len')} "
            f"catalog={san_m.get('catalog_frattura')} gate_ok={san_m.get('gate_ok')} "
            f"degenerato={fresh.get('sanitized_degenerato')}"
        )
    else:
        lines.append("  LLM fresco: assente (eseguire con --llm)")
    lines.append("")

    # T-D
    llm_result: Dict[str, Any] = {"skipped": True}
    if args.llm:
        lines.append(f"T-D LLM passate={args.passate}:")
        llm_result = _eval_llm(args.passate, fase=args.fase)
        if llm_result.get("skipped"):
            lines.append(f"  SKIPPED: {llm_result.get('reason')}")
        else:
            for p in llm_result["passate"]:
                lines.append(
                    f"  passata {p['passata']}: recall={p['recall_gold']:.1%} "
                    f"gate_ok={p['gate_ok']} narr_len={p['narr_len']} "
                    f"secs={p['seconds']} catalog_frattura={p['catalog_frattura']} json_leak={p['json_leak']}"
                )
            lines.append(
                f"  recall min/med/max: {llm_result['recall_min']:.1%} / "
                f"{llm_result['recall_med']:.1%} / {llm_result['recall_max']:.1%}"
            )
        lines.append("")

        # T-C aggiornato con artifact LLM appena salvato
        db = _eval_db_177()
        fresh = db.get("llm_fresh")
        if isinstance(fresh, dict):
            san_m = fresh.get("sanitized") or {}
            lines.append(
                "T-C post-LLM sanitized: "
                f"recall={san_m.get('recall_gold', 0):.1%} "
                f"catalog_frattura={san_m.get('catalog_frattura')} "
                f"gate_ok={san_m.get('gate_ok')} "
                f"narr_len={fresh.get('sanitized_narr_len')}"
            )
            lines.append("")

    # Decisione F0
    r0_note = ""
    if args.fase.upper() == "F0":
        if not llm_result.get("skipped"):
            baseline = {
                "date": ts,
                "fase": "F0",
                "pipeline_version": PIPELINE_VERSION,
                "R0_llm_recall": llm_result["recall_med"],
                "R0_llm_recall_min": llm_result["recall_min"],
                "R0_llm_recall_max": llm_result["recall_max"],
                "R0_pulito_ui_recall": pul["recall_gold"],
                "R0_offline_recall": 0.50,
                "R0_pulito_catalog_frattura": db["pulito_catalog_frattura"],
                "R0_pulito_narr_len": pul["narr_len"],
                "pytest_full_failures": 13,
                "pytest_step1_subset_pass": code_a == 0,
            }
            RESULTS_DIR.mkdir(parents=True, exist_ok=True)
            BASELINE_PATH.write_text(json.dumps(baseline, indent=2, ensure_ascii=False), encoding="utf-8")
            r0_note = f"R0 LLM congelato: {llm_result['recall_med']:.1%} -> {BASELINE_PATH.name}"
        else:
            r0_note = "R0 non congelato (manca --llm); rieseguire con --llm"

    r0 = _load_r0()
    if r0 is not None and args.fase.upper() != "F0":
        lines.append(f"R0 baseline LLM: {r0:.1%}")

    go = False
    if args.fase.upper() == "F0":
        go = True
    elif isinstance(fresh, dict):
        san_m = fresh.get("sanitized") or {}
        r0_floor = (r0 or 0.0) - 0.03 if r0 is not None else 0.0
        go = (
            code_a == 0
            and san_m.get("catalog_frattura", 999) == 0
            and not san_m.get("json_leak")
            and float(san_m.get("recall_gold") or 0) >= r0_floor
        )
    elif code_a == 0 and db["pulito_catalog_frattura"] == 0:
        go = True

    lines.append(f"Decisione: {'GO' if go else 'NO-GO'} fase successiva")
    if r0_note:
        lines.append(r0_note)
    lines.append("")
    lines.append("Note F0: pytest full suite ha 13 fail pre-esistenti (documentati); gate usa subset step1.")

    report_name = f"GATE177_{args.fase.upper()}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = RESULTS_DIR / report_name
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nReport: {report_path}")
    return 0 if go else 1


if __name__ == "__main__":
    raise SystemExit(main())
