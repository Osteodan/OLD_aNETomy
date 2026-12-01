# -*- coding: utf-8 -*-
import re
from pathlib import Path

out = []
for rel in [
    "core/codici_distribuzione_regole.py",
    "core/codici_pdf_distretto.py",
    "core/strati_clinici.py",
]:
    t = Path(rel).read_text(encoding="utf-8", errors="ignore")
    out.append(f"==== {rel}")
    for pat in [
        r"Esame \(O\)",
        r"tipo_display",
        r"def .*tipo",
        r"P1",
        r"P3",
        r"esame",
        r"attuale",
        r"palpaz",
        r"scalen",
        r"tart",
        r"remap",
        r"riclass",
    ]:
        pass
    # focused windows
    for m in re.finditer(
        r"(?i).{0,60}(Esame \(O\)|tipo_display|P1\b|P3\b|riclass|forza_esame|as_esame|bucket).{0,100}",
        t,
    ):
        s = m.group(0).replace("\n", " ")
        out.append("  " + s[:220])

Path(".tmp_holdout_audit/probe_remap.txt").write_text("\n".join(out), encoding="utf-8")
print("wrote", len(out), "lines")
