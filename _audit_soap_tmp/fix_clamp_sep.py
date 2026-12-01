# -*- coding: utf-8 -*-
from __future__ import annotations

import ast
import re
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "core" / "soap_browser_path.py"
t = p.read_text(encoding="utf-8")
desired = 'for sep in (". ", "! ", "? ", ".\\n", "!\\n", "?\\n"):'
m = re.search(r'for sep in \("\. ", "! ", "\? ",', t)
if not m:
    raise SystemExit("no match start")
start = m.start()
end = t.find("):", start) + 2
print("BEFORE", repr(t[start:end]))
t = t[:start] + desired + t[end:]
print("AFTER", repr(desired))
p.write_text(t, encoding="utf-8")
ast.parse(t)
print("ast ok")
