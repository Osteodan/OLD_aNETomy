# -*- coding: utf-8 -*-
"""
Verifica Step 1 — 5 passate su grezzo colloquio 177 (o --grezzo path).

Confronta ogni estrazione contro ancore gold (tools/step1_gold_colloquio177.json).
Richiede GEMINI_API_KEY per passate LLM reali; senza chiave esegue solo baseline offline.

Uso:
  $env:GEMINI_API_KEY="..."; python tools/verifica_step1_5_passate.py --passate 5
  python tools/verifica_step1_5_passate.py --offline-only --passate 5
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_ANETOMY = Path(__file__).resolve().parent.parent
if str(_ANETOMY) not in sys.path:
    sys.path.insert(0, str(_ANETOMY))

GOLD_PATH = Path(__file__).resolve().parent / "step1_gold_colloquio177.json"
DEFAULT_GREZZO = Path(
    r"c:\Users\sfeno\OneDrive\Pazienti-Audio\Marzo 26\26 mar alle ore 14-56.txt"
)


def _norm(s: str) -> str:
    x = (s or "").strip().lower()
    x = unicodedata.normalize("NFKD", x)
    x = "".join(c for c in x if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", x).strip()


def _corpus(parsed: Optional[Dict[str, Any]], narr: str) -> str:
    parts: List[str] = [narr or ""]
    if isinstance(parsed, dict):
        for k in (
            "narrativa_clinica_estratta",
            "anamnesi_blocco",
            "sintomi_riferiti_blocco",
            "palpatoria_blocco",
            "valutazione_funzionale_blocco",
            "assessment_blocco",
            "plan_blocco",
        ):
            v = parsed.get(k)
            if isinstance(v, str):
                parts.append(v)
        facts = parsed.get("facts")
        if isinstance(facts, list):
            for f in facts:
                if isinstance(f, dict):
                    parts.append(str(f.get("testo") or ""))
        est = parsed.get("estratto_strutturato")
        if isinstance(est, dict):
            for arr in est.values():
                if isinstance(arr, list):
                    parts.extend(str(x) for x in arr if x)
        cmr = parsed.get("clinical_medical_reasoning")
        if isinstance(cmr, dict):
            for v in cmr.values():
                if isinstance(v, str):
                    parts.append(v)
                elif isinstance(v, list):
                    parts.extend(str(x) for x in v if x)
    return _norm("\n".join(parts))


def _anchor_hit(corpus_norm: str, anchor: Dict[str, Any]) -> bool:
    tokens = anchor.get("tokens") or []
    if not tokens:
        return False
    hits = sum(1 for t in tokens if t.lower() in corpus_norm)
    return hits >= min(2, len(tokens)) if len(tokens) > 1 else hits >= 1


def evaluate_against_gold(
    grezzo: str,
    narr: str,
    parsed: Optional[Dict[str, Any]],
    gold: Dict[str, Any],
) -> Dict[str, Any]:
    corpus = _corpus(parsed, narr)
    anchors = gold.get("anchors") or []
    covered: List[str] = []
    missing: List[str] = []
    for a in anchors:
        aid = str(a.get("id") or "")
        if _anchor_hit(corpus, a):
            covered.append(aid)
        else:
            missing.append(aid)
    total = len(anchors)
    recall = (len(covered) / total) if total else 0.0
    forbidden = []
    for pat in gold.get("forbidden_patterns") or []:
        if pat.lower() in corpus:
            forbidden.append(pat)
    from core.step1_gate import validate_step1_gate

    gate = validate_step1_gate(grezzo, narr, parsed, min_coverage=0.0)
    return {
        "recall_gold": recall,
        "covered_n": len(covered),
        "total_anchors": total,
        "missing": missing,
        "forbidden_in_output": forbidden,
        "gate_ok": gate.get("ok"),
        "gate_errors": gate.get("errors"),
        "gate_warnings": gate.get("warnings"),
        "fact_count": len(parsed.get("facts") or []) if isinstance(parsed, dict) else 0,
        "narr_len": len(narr or ""),
    }


def _run_llm_once(grezzo: str, api_key: str, model: str) -> Tuple[str, Optional[dict], float]:
    from core.config import Config
    from core.clinical_extract_step1 import preprocess_transcript_for_step1
    from services.gemini_service import GeminiService

    gs = GeminiService.__new__(GeminiService)
    gs.GEMINI_AVAILABLE = True
    gs.SYSTEM_INSTRUCTIONS = ""
    gs.GEMINI_RPC_TIMEOUT_SEC = float(getattr(Config, "STEP1_RPC_TIMEOUT_SEC", 180) or 180)
    gs.colloquio_model = None
    gs.analisi_model = None
    testo = preprocess_transcript_for_step1(grezzo)
    t0 = time.time()
    use_guard = bool(getattr(Config, "STEP1_USE_STABLE_GUARD", False))
    if use_guard:
        narr, secs, parsed, _meta = gs._gemini_step1_with_guard(testo, api_key, model)
        return narr, parsed, secs
    narr, applied, parsed = gs._prepara_testo_step1_clinico(
        testo,
        api_key,
        model,
        contesto_label="analisi",
        colloquio_id=None,
    )
    secs = time.time() - t0
    if getattr(Config, "STEP1_OFFLINE_ENRICH_ENABLED", False) and isinstance(parsed, dict):
        from core.step1_completeness import enrich_step1_from_grezzo
        from core.step1_narrativa_repair import repair_step1_parsed

        parsed, _ = enrich_step1_from_grezzo(grezzo, parsed)
        parsed, _ = repair_step1_parsed(parsed)
        narr = str((parsed or {}).get("narrativa_clinica_estratta") or narr or "").strip()
    return narr, parsed, secs


def _run_offline_once(grezzo: str) -> Tuple[str, Optional[dict], float]:
    """Baseline: safety-net + repair (no LLM)."""
    from core.clinical_pipeline_step1 import merge_safety_net_facts
    from core.step1_completeness import enrich_step1_from_grezzo
    from core.step1_narrativa_repair import repair_step1_parsed
    from core.clinical_extract_step1 import synthesize_narrativa_from_parsed_step1

    t0 = time.time()
    facts_raw = []
    for cf in merge_safety_net_facts([], grezzo):
        facts_raw.append(
            {
                "fact_id": cf.fact_id or "off",
                "testo": cf.label,
                "tipo": cf.category,
                "temporalita": cf.temporal_status,
                "sezione_soap_probabile": "",
            }
        )
    parsed: Dict[str, Any] = {
        "facts": facts_raw,
        "pre_soap": [],
        "uncertain_items": [],
        "excluded_noise": [],
    }
    parsed, _ = enrich_step1_from_grezzo(grezzo, parsed)
    parsed, _ = repair_step1_parsed(parsed)
    narr = str((parsed or {}).get("narrativa_clinica_estratta") or "").strip()
    if not narr:
        narr = synthesize_narrativa_from_parsed_step1(parsed or {})
    return narr, parsed, time.time() - t0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--passate", type=int, default=5)
    ap.add_argument("--grezzo", type=str, default="")
    ap.add_argument("--model", type=str, default="gemini-2.5-flash")
    ap.add_argument("--offline-only", action="store_true")
    ap.add_argument("--min-recall", type=float, default=0.85)
    args = ap.parse_args()

    grezzo_path = Path(args.grezzo) if args.grezzo else DEFAULT_GREZZO
    if not grezzo_path.is_file():
        print(f"Grezzo non trovato: {grezzo_path}")
        return 1
    grezzo = grezzo_path.read_text(encoding="utf-8", errors="replace")
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))

    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key and not args.offline_only:
        try:
            from core.auth import AuthManager
            from core.database import DatabaseManager
            from core.config import Config as _CfgDb

            _db = DatabaseManager(_CfgDb.DB_PATH)
            _auth = AuthManager(_db)
            with _db.get_connection() as _conn:
                _cur = _conn.cursor()
                _cur.execute(
                    "SELECT id FROM utenti WHERE gemini_api_key_encrypted IS NOT NULL "
                    "AND length(trim(gemini_api_key_encrypted)) > 0 LIMIT 1"
                )
                _row = _cur.fetchone()
            if _row:
                api_key = (_auth.get_api_key_utente(_row[0]) or "").strip()
        except Exception as _e:
            logger_msg = f"Caricamento chiave da DB non riuscito: {_e}"
            print(logger_msg)
    use_llm = bool(api_key) and not args.offline_only

    out_path = Path(__file__).resolve().parent / f"_verifica_step1_5x_{gold.get('colloquio_id', 177)}.txt"
    lines: List[str] = []
    lines.append(f"Grezzo: {grezzo_path} ({len(grezzo)} caratteri)")
    lines.append(f"Gold anchors: {len(gold.get('anchors', []))}")
    if use_llm:
        from core.config import Config as _Cfg

        mode_label = "LLM bis (1 chiamata)" if not getattr(
            _Cfg, "STEP1_USE_STABLE_GUARD", False
        ) else "LLM+guard"
        if getattr(_Cfg, "STEP1_OFFLINE_ENRICH_ENABLED", False):
            mode_label += "+enrich"
    else:
        mode_label = "OFFLINE ONLY (deterministico)"
    lines.append(f"Modalità: {mode_label}")
    lines.append("")

    results: List[Dict[str, Any]] = []
    for i in range(1, args.passate + 1):
        if use_llm:
            narr, parsed, secs = _run_llm_once(grezzo, api_key, args.model)
            mode = "llm"
        else:
            narr, parsed, secs = _run_offline_once(grezzo)
            mode = "offline"
        ev = evaluate_against_gold(grezzo, narr, parsed, gold)
        ev["passata"] = i
        ev["mode"] = mode
        ev["seconds"] = round(secs, 1)
        results.append(ev)
        lines.append(
            f"--- Passata {i} ({mode}) {secs:.1f}s ---\n"
            f"  recall gold: {ev['recall_gold']:.1%} ({ev['covered_n']}/{ev['total_anchors']})\n"
            f"  facts: {ev['fact_count']}  narrativa: {ev['narr_len']} char\n"
            f"  gate_ok: {ev['gate_ok']}\n"
            f"  forbidden: {ev['forbidden_in_output'] or 'nessuno'}\n"
            f"  missing ({len(ev['missing'])}): {', '.join(ev['missing'][:12])}"
            f"{'...' if len(ev['missing']) > 12 else ''}\n"
        )
        if not use_llm:
            lines.append("  (offline: passate successive identiche)\n")
            break

    recalls = [r["recall_gold"] for r in results]
    lines.append("\n=== SINTESI ===\n")
    lines.append(f"Passate eseguite: {len(results)}")
    lines.append(f"Recall min/med/max: {min(recalls):.1%} / {sum(recalls)/len(recalls):.1%} / {max(recalls):.1%}")
    stable = len(set(round(r, 3) for r in recalls)) == 1
    lines.append(f"Recall stabile tra passate: {'sì' if stable else 'no'}")
    ok_all = all(r >= args.min_recall for r in recalls) and all(not r["forbidden_in_output"] for r in results)
    lines.append(f"Soglia recall >= {args.min_recall:.0%}: {'OK' if ok_all else 'NON RAGGIUNTA'}")
    if not use_llm:
        lines.append(
            "\nPer 5 passate LLM reali: impostare GEMINI_API_KEY e rilanciare senza --offline-only.\n"
        )

    missing_union = set()
    for r in results:
        missing_union.update(r["missing"])
    if missing_union:
        lines.append(f"\nAncore mai coperte in nessuna passata ({len(missing_union)}):")
        id_to_label = {a["id"]: a.get("label", a["id"]) for a in gold.get("anchors", [])}
        for mid in sorted(missing_union):
            lines.append(f"  - {mid}: {id_to_label.get(mid, '')}")

    text = "\n".join(lines)
    out_path.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nReport salvato: {out_path}")
    return 0 if ok_all and use_llm else (2 if not ok_all else 0)


if __name__ == "__main__":
    raise SystemExit(main())
