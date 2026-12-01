# -*- coding: utf-8 -*-
"""
Inventario statico: ogni file sorgente (fuori venv) che invoca l'SDK Google
generativeai deve essere noto e coerente con la policy privacy.

Esegui dalla root del progetto:
    python tools/verify_privacy_external_ai_inventory.py

Exit code 0 se l'inventario è completo; 1 se compare un nuovo file non autorizzato.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]

# File che contengono genai.configure o GenerativeModel( - devono restare in questa lista
# o essere aggiunti consapevolmente dopo revisione privacy.
ALLOWED = {
    "services/gemini_service.py": "Analisi SOAP: consenso Fase 2 in analizza_con_gemini_*; anonimizzazione pre-invio.",
    "ui/dashboard.py": "Vision ematochimici/referti: assert_gemini_consent_ui prima di genai.configure.",
    "services/who_service.py": "Eccezione: traduzione termini WHO (nessun paziente_id); v. docs/CODE_PRIVACY_COHERENCE.md.",
}

PATTERN = re.compile(
    r"(genai\.configure\s*\(|GenerativeModel\s*\()",
    re.MULTILINE,
)


def main() -> int:
    offenders: list[tuple[str, str]] = []
    for path in sorted(ROOT.rglob("*.py")):
        parts = path.parts
        if "venv" in parts or ".git" in parts:
            continue
        # Gli script in tools/ possono contenere stringhe di documentazione che matchano il pattern.
        if "tools" in parts:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not PATTERN.search(text):
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel not in ALLOWED:
            offenders.append((rel, "contiene chiamata generativeai non in ALLOWED"))

    if offenders:
        print("PRIVACY INVENTORY FAIL: nuovi file con Google generativeai non autorizzati in tools/verify_privacy_external_ai_inventory.py:\n")
        for rel, msg in offenders:
            print(f"  - {rel}: {msg}")
        print("\nAggiungi il file a ALLOWED con motivazione, oppure rimuovi la chiamata.")
        return 1

    print("PRIVACY INVENTORY OK - file con SDK Google generativeai:")
    for rel, note in sorted(ALLOWED.items()):
        print(f"  [OK] {rel}")
        print(f"      {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
