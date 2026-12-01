# -*- coding: utf-8 -*-
"""Shadow non distruttivo per contratto anamnesis_atoms v1.

Confronta atomi JSON con storia_clinica / P2 attuali. Non riscrive S né P2.
ANAMNESIS_ATOMS_APPLY default 0; anche se 1, apply SSOT non è cablato in v1.

Esempi::

  python scripts/shadow_anamnesis_atoms.py --atoms tests/fixtures/anamnesis_atoms/heel_meniscus.json
  python scripts/shadow_anamnesis_atoms.py --atoms atoms.json --storia storia.txt --p2 p2.json
  python scripts/shadow_anamnesis_atoms.py --atoms atoms.json --out report.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, List, Mapping, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.anamnesis_atoms_contract import (  # noqa: E402
    anamnesis_atoms_apply_enabled,
    load_atoms_from_path,
    run_shadow_anamnesis_atoms,
)


def _read_text(path: Optional[str]) -> str:
    if not path:
        return ""
    return Path(path).read_text(encoding="utf-8")


def _read_p2(path: Optional[str]) -> List[Mapping[str, Any]]:
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return [x for x in data if isinstance(x, Mapping)]
    if isinstance(data, Mapping):
        for key in ("codici", "p2", "rows"):
            cand = data.get(key)
            if isinstance(cand, list):
                return [x for x in cand if isinstance(x, Mapping)]
    return []


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Shadow diff anamnesis_atoms vs S/P2 (non distruttivo)."
    )
    parser.add_argument("--atoms", required=True, help="JSON payload anamnesis_atoms")
    parser.add_argument("--storia", default="", help="File testo storia_clinica attuale")
    parser.add_argument("--p2", default="", help="JSON lista righe P2 attuali")
    parser.add_argument("--out", default="", help="Scrive report JSON (opzionale)")
    args = parser.parse_args(argv)

    parsed = load_atoms_from_path(args.atoms)
    storia = _read_text(args.storia) if args.storia else ""
    p2 = _read_p2(args.p2) if args.p2 else []

    # Se il fixture include storia/p2 di confronto, usali come default.
    atoms_path_data = json.loads(Path(args.atoms).read_text(encoding="utf-8"))
    if not storia and isinstance(atoms_path_data, dict):
        storia = str(atoms_path_data.get("storia_attuale") or "")
    if not p2 and isinstance(atoms_path_data, dict):
        emb = atoms_path_data.get("p2_attuali")
        if isinstance(emb, list):
            p2 = [x for x in emb if isinstance(x, Mapping)]

    report = run_shadow_anamnesis_atoms(
        {"schema_version": parsed.get("schema_version"), "anamnesis_atoms": parsed.get("anamnesis_atoms")},
        storia,
        p2,
    )
    report["cli"] = {
        "atoms_path": str(Path(args.atoms).resolve()),
        "apply_env": anamnesis_atoms_apply_enabled(),
        "note": "Shadow only — S/P2 non modificati.",
    }

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"Shadow report scritto: {args.out}")
        print(json.dumps(report.get("counts"), ensure_ascii=False, indent=2))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
