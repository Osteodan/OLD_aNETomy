# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "services" / "gemini_service.py"
t = p.read_text(encoding="utf-8")

old = """        # Accetta subito se S ok, O presente (o non incompleto), non troncato.
        if usable0 and not trunc0 and not incomplete0:
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": False,
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": True,
                    "n_candidates": 1,
                    "bestof_truncated": False,
                    "llm_calls": int(llm_calls["n"]),
                    "fail_fast_max_tokens": False,
                    "map_so_incomplete": False,
                }
            except Exception:
                pass
            return response"""

new = """        # Accetta subito (Approccio A): non troncato + S non sotto-estratta.
        # O magra / soft-stub storia non forzano retry (test S-only + anti 153 hang).
        _s_ok0 = bool(
            _mapped0 is not None
            and soap_risultato_has_nonempty_s(_mapped0)
            and not browser_s_under_extracted(_mapped0, grezzo_chars=body_chars)
        )
        if _s_ok0 and not trunc0 and not incomplete0:
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": False,
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0),
                    "n_candidates": 1,
                    "bestof_truncated": False,
                    "llm_calls": int(llm_calls["n"]),
                    "fail_fast_max_tokens": False,
                    "map_so_incomplete": False,
                }
            except Exception:
                pass
            return response"""

if old not in t:
    raise SystemExit("accept block not found")
t = t.replace(old, new, 1)

# Need browser_s_under_extracted in imports
old_imp = """            browser_map_so_incomplete,
            browser_max_llm_calls,
            browser_max_output_tokens_for_body_chars,
            browser_response_usable_for_accept,"""
new_imp = """            browser_map_so_incomplete,
            browser_max_llm_calls,
            browser_max_output_tokens_for_body_chars,
            browser_response_usable_for_accept,
            browser_s_under_extracted,"""
if "browser_s_under_extracted," not in t[t.find("def _generate_browser_grezzo_soap") : t.find("def _generate_browser_grezzo_soap") + 1200]:
    if old_imp not in t:
        raise SystemExit("import needle missing")
    t = t.replace(old_imp, new_imp, 1)
    print("import under_extracted added")
else:
    print("import already")

p.write_text(t, encoding="utf-8")
print("accept Approccio A patched")
