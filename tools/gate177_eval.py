# -*- coding: utf-8 -*-
"""Metriche condivise Gate 177 (T-C): DB, output LLM fresco, post-pipeline."""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from tools.verifica_step1_5_passate import DEFAULT_GREZZO, GOLD_PATH, evaluate_against_gold

RESULTS_DIR = Path(__file__).resolve().parent / "benchmark_step1_results"
LAST_LLM_PATH = RESULTS_DIR / "GATE177_LAST_LLM.json"


def _catalog_frattura_count(text: str) -> int:
    return len(re.findall(r"(?i)precedente frattura del", text or ""))


def _json_leak(text: str) -> bool:
    if not text:
        return False
    return bool(
        re.search(r'["\']sintomi_attuali["\']|\{\s*"narrativa_clinica_estratta"', text)
    )


def _corpus_text(narr: str, parsed: Optional[dict]) -> str:
    if not isinstance(parsed, dict):
        return narr or ""
    from tools.verifica_step1_5_passate import _corpus

    return _corpus(parsed, narr)


def artifact_after_pipeline(narr: str, parsed: Optional[dict]) -> Tuple[str, Optional[dict]]:
    """Applica sanitize Step 1 (v9+) e ricostruisce narrativa da estratto se utile."""
    if not isinstance(parsed, dict):
        try:
            from core.step1_sanitize import sanitize_step1_narrativa

            clean, _ = sanitize_step1_narrativa(narr or "")
            return clean, None
        except Exception:
            return (narr or "").strip(), None

    p = copy.deepcopy(parsed)
    try:
        from core.step1_pipeline import finalize_step1_output_inplace

        finalize_step1_output_inplace(p, source_narrativa=narr)
    except Exception:
        try:
            from core.step1_pipeline import sanitize_step1_parsed_inplace

            sanitize_step1_parsed_inplace(p)
        except Exception:
            pass

    try:
        from core.clinical_extract_step1 import _narrativa_clinica_usabile
        from core.step1_sanitize import sanitize_step1_narrativa

        narr_out = str(p.get("narrativa_clinica_estratta") or _narrativa_clinica_usabile(p) or narr or "").strip()
        narr_out, _ = sanitize_step1_narrativa(narr_out)
        return narr_out.strip(), p
    except Exception:
        return (narr or "").strip(), p


def _metrics_bundle(
    grezzo: str,
    narr: str,
    parsed: Optional[dict],
    gold: dict,
) -> Dict[str, Any]:
    ev = evaluate_against_gold(grezzo, narr, parsed, gold)
    corpus = _corpus_text(narr, parsed)
    return {
        **ev,
        "catalog_frattura": _catalog_frattura_count(corpus),
        "json_leak": _json_leak(narr or ""),
    }


def save_last_llm_artifact(
    *,
    fase: str,
    narr: str,
    parsed: Optional[dict],
    grezzo: str,
    seconds: float = 0.0,
    pipeline_version: str = "",
) -> Path:
    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    raw_metrics = _metrics_bundle(grezzo, narr, parsed, gold)
    narr_s, parsed_s = artifact_after_pipeline(narr, parsed)
    sanitized_metrics = _metrics_bundle(grezzo, narr_s, parsed_s, gold)

    payload = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "fase": fase,
        "pipeline_version": pipeline_version,
        "grezzo_chars": len(grezzo or ""),
        "seconds": round(seconds, 1),
        "raw": {"narrativa": narr, "parsed": parsed, "metrics": raw_metrics},
        "sanitized": {"narrativa": narr_s, "parsed": parsed_s, "metrics": sanitized_metrics},
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    LAST_LLM_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return LAST_LLM_PATH


def load_last_llm_artifact() -> Optional[Dict[str, Any]]:
    if not LAST_LLM_PATH.is_file():
        return None
    try:
        return json.loads(LAST_LLM_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def eval_db_and_fresh_llm() -> Dict[str, Any]:
    from core.config import Config
    from core.database import DatabaseManager
    from core.step1_sanitize import is_degenerate, repetition_stats
    from models.colloqui import ColloquioModel

    gold = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    grezzo = DEFAULT_GREZZO.read_text(encoding="utf-8", errors="replace")
    cm = ColloquioModel(DatabaseManager(Config.DB_PATH))

    snap = cm.get_step1_snapshot(177) or {}
    narr = (snap.get("narrativa") or "").strip()
    parsed = snap.get("parsed") if isinstance(snap.get("parsed"), dict) else None
    ev_snap = _metrics_bundle(grezzo, narr, parsed, gold)

    col = cm.get_colloquio_by_id(177) or {}
    pulito = (col.get("testo_colloquio_pulito") or "").strip()
    ev_pulito = _metrics_bundle(grezzo, pulito, None, gold)
    st = repetition_stats(pulito) if pulito else {"max_repeat": 0}

    fresh: Optional[Dict[str, Any]] = None
    artifact = load_last_llm_artifact()
    if isinstance(artifact, dict):
        raw_m = ((artifact.get("raw") or {}).get("metrics") or {})
        san_m = ((artifact.get("sanitized") or {}).get("metrics") or {})
        fresh = {
            "saved_at": artifact.get("saved_at"),
            "fase_saved": artifact.get("fase"),
            "pipeline_version": artifact.get("pipeline_version"),
            "raw": raw_m,
            "sanitized": san_m,
            "sanitized_narr_len": len(
                str((artifact.get("sanitized") or {}).get("narrativa") or "")
            ),
            "sanitized_degenerato": is_degenerate(
                str((artifact.get("sanitized") or {}).get("narrativa") or "")
            ),
        }

    return {
        "snapshot": ev_snap,
        "pulito": ev_pulito,
        "pulito_degenerato": is_degenerate(pulito) if pulito else False,
        "pulito_max_repeat": st.get("max_repeat", 0),
        "pulito_catalog_frattura": _catalog_frattura_count(pulito),
        "pulito_json_leak": _json_leak(pulito),
        "pulito_starts_anamnesi": pulito.upper().startswith("ANAMNESI") if pulito else False,
        "llm_fresh": fresh,
    }
