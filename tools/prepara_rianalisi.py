# -*- coding: utf-8 -*-
"""Prepara un colloquio a una ri-analisi pulita: invalida lo snapshot Step 1 in cache.

Necessario quando lo Step 1 salvato è degenerato: senza invalidarlo, la pipeline
lo riuserebbe (stabilità) e ri-servirebbe l'output rotto.

Uso:
    python tools/prepara_rianalisi.py --colloquio 177           # dry-run
    python tools/prepara_rianalisi.py --colloquio 177 --apply   # applica
"""
from __future__ import annotations

import argparse
import sys

sys.path.insert(0, ".")

from core.config import Config
from core.database import DatabaseManager
from core.step1_sanitize import (
    has_structured_leak,
    is_degenerate,
    repetition_stats,
    sanitize_step1_narrativa,
)
from models.colloqui import ColloquioModel


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--colloquio", type=int, required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    db = DatabaseManager(Config.DB_PATH)
    cm = ColloquioModel(db)
    cid = args.colloquio

    snap = cm.get_step1_snapshot(cid)
    if isinstance(snap, dict):
        narr = (snap.get("narrativa") or "")
        st = repetition_stats(narr)
        print(f"  snapshot presente: len={len(narr)} degenerato={is_degenerate(narr)} "
              f"max_repeat={st['max_repeat']}")
    else:
        print("  nessuno snapshot Step 1 in cache.")

    c = cm.get_colloquio_by_id(cid)
    pulito = (c or {}).get("testo_colloquio_pulito") or ""
    print(f"  testo_colloquio_pulito: len={len(pulito)} degenerato={is_degenerate(pulito)}")

    if not args.apply:
        print("\nDRY-RUN: rilancia con --apply per invalidare lo snapshot (la ri-analisi lo rigenerera').")
        return 0

    ok = cm.cancella_step1_snapshot(cid)
    print(f"\n  snapshot invalidato: {ok}")

    # Bonifica il testo visualizzato nella sezione Step 1 (ripetizioni + scaffolding JSON/markdown).
    if pulito and (is_degenerate(pulito) or has_structured_leak(pulito)):
        cleaned, changed = sanitize_step1_narrativa(pulito)
        if changed and cleaned.strip():
            cm.aggiorna_testo_colloquio_pulito(cid, cleaned, origine="bonifica")
            print(f"  testo Step 1 bonificato: {len(pulito)} -> {len(cleaned)} caratteri")

    print("  Ora ri-analizza il colloquio in app: lo Step 1 verra' rigenerato e bonificato.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
