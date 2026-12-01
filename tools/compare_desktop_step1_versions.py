# -*- coding: utf-8 -*-
"""
Confronta Step 1 di tutte le installazioni aNETomy sul Desktop (stesso grezzo + gold 177).

Uso:
  python tools/compare_desktop_step1_versions.py --passate 3
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

APP_ROOT = Path(__file__).resolve().parent.parent
BENCH = APP_ROOT / "tools" / "benchmark_step1_version.py"
OUT_DIR = APP_ROOT / "tools" / "benchmark_step1_results"
DESKTOP = Path(r"C:\Users\sfeno\Desktop")

VERSIONS: List[Dict[str, str]] = [
    {"label": "aNETomy", "folder": "aNETomy"},
    {"label": "aNETomy_Copia", "folder": "aNETomy - Copia"},
    {"label": "aNETomy_Copia_Copia", "folder": "aNETomy - Copia - Copia"},
    {"label": "aNETomy_Copia_REF", "folder": "aNETomy - Copia_REF"},
    {"label": "aNETomy_Copia_REF_Copia", "folder": "aNETomy - Copia_REF - Copia"},
    {"label": "aNETomy_Copia_REF_Copia_Copia", "folder": "aNETomy - Copia_REF - Copia - Copia"},
    {"label": "aNETomy_2", "folder": "aNETomy_2"},
    {"label": "aNETomy_bis", "folder": "aNETomy_bis"},
]


def _app_root(folder: str) -> Path:
    base = DESKTOP / folder
    nested = base / "aNETomy"
    if (nested / "core" / "config.py").is_file():
        return nested
    return base


def _run_one(label: str, root: Path, passate: int, model: str) -> Dict[str, Any]:
    out = OUT_DIR / f"DESKTOP_COMPARE_{label}.json"
    cmd = [
        sys.executable,
        str(BENCH),
        "--root",
        str(root),
        "--label",
        label,
        "--passate",
        str(passate),
        "--model",
        model,
        "--out",
        str(out),
    ]
    print(f"\n>>> {label} ({root})", flush=True)
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(APP_ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    elapsed = round(time.time() - t0, 1)
    if proc.returncode != 0:
        return {
            "label": label,
            "root": str(root),
            "error": (proc.stderr or proc.stdout or "exit non-zero")[-2000:],
            "elapsed_s": elapsed,
        }
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        if out.is_file():
            data = json.loads(out.read_text(encoding="utf-8"))
        else:
            return {"label": label, "root": str(root), "error": "no json output", "elapsed_s": elapsed}
    data["elapsed_s"] = elapsed
    return data


def _score_row(r: Dict[str, Any]) -> Dict[str, Any]:
    if r.get("error"):
        return {
            "label": r.get("label"),
            "status": "ERR",
            "recall_med": 0,
            "recall_max": 0,
            "recall_min": 0,
            "empty_n": "?",
            "gate_ok_n": 0,
            "mode": "—",
            "guard": "—",
            "tokens": "—",
            "note": str(r.get("error", ""))[:80],
        }
    cfg = r.get("config") or {}
    passes = r.get("passes") or []
    modes = sorted({p.get("mode") for p in passes if p.get("mode")})
    return {
        "label": r.get("label"),
        "status": "OK",
        "recall_med": round(float(r.get("recall_med") or 0), 4),
        "recall_max": round(float(r.get("recall_max") or 0), 4),
        "recall_min": round(float(r.get("recall_min") or 0), 4),
        "recall_spread": round(float(r.get("recall_spread") or 0), 4),
        "empty_n": r.get("empty_narrative_n", 0),
        "gate_ok_n": r.get("gate_ok_n", 0),
        "mode": ",".join(modes) or "?",
        "guard": cfg.get("step1_guard"),
        "tokens": cfg.get("step1_tokens"),
        "enrich": cfg.get("step1_enrich"),
        "time_med_s": round(float(r.get("time_med_s") or 0), 1),
        "passate": r.get("passate"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--passate", type=int, default=3)
    ap.add_argument("--model", default="gemini-2.5-flash")
    ap.add_argument("--only", default="", help="Label separati da virgola")
    args = ap.parse_args()

    only = {x.strip() for x in args.only.split(",") if x.strip()}
    results: List[Dict[str, Any]] = []

    for v in VERSIONS:
        if only and v["label"] not in only:
            continue
        root = _app_root(v["folder"])
        if not (root / "core" / "config.py").is_file():
            results.append({"label": v["label"], "error": f"root invalido: {root}"})
            continue
        results.append(_run_one(v["label"], root, args.passate, args.model))
        time.sleep(3)

    rows = [_score_row(r) for r in results]
    rows_sorted = sorted(
        [x for x in rows if x.get("status") == "OK"],
        key=lambda x: (x["recall_med"], x["recall_max"], -x["empty_n"]),
        reverse=True,
    )
    err_rows = [x for x in rows if x.get("status") != "OK"]

    print("\n" + "=" * 78)
    print("CLASSIFICA Step 1 — completezza clinica (recall gold 42 ancore, colloquio 177)")
    print(f"Passate per versione: {args.passate}")
    print("=" * 78)
    print(f"{'#':<3} {'versione':<28} {'med':>6} {'max':>6} {'min':>6} {'vuoti':>5} {'mode':<8} {'guard':>5} {'tok':>5}")
    for i, row in enumerate(rows_sorted, 1):
        print(
            f"{i:<3} {row['label']:<28} {row['recall_med']:>5.0%} {row['recall_max']:>5.0%} "
            f"{row['recall_min']:>5.0%} {row['empty_n']:>5} {row['mode']:<8} "
            f"{str(row['guard']):>5} {str(row['tokens']):>5}"
        )
    if err_rows:
        print("\nErrori:")
        for row in err_rows:
            print(f"  {row['label']}: {row.get('note', '?')}")

    if rows_sorted:
        best = rows_sorted[0]
        print(f"\nMigliore (recall medio): {best['label']} — med {best['recall_med']:.0%}, max {best['recall_max']:.0%}")

    summary = {
        "passate": args.passate,
        "model": args.model,
        "ranking": rows_sorted,
        "errors": err_rows,
        "raw": results,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "DESKTOP_STEP1_COMPARE.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nReport: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
