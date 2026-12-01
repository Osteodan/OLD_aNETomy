# -*- coding: utf-8 -*-
"""Patch fail-fast browser_grezzo MAX_TOKENS (colloquio 153)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HELPERS = '''
def browser_max_llm_calls() -> int:
    """
    Ceiling chiamate LLM in ``_generate_browser_grezzo_soap``.

    Default 2 = prima + 1 retry. Evita catena bump/mime (4+) su grezzi lunghi
    che restano MAX_TOKENS (lezione colloquio 153 / analisi 477).
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_MAX_LLM_CALLS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(getattr(Config, "SOAP_BROWSER_MAX_LLM_CALLS", "2") or "2")
        except Exception:
            raw = "2"
    try:
        n = int(raw)
    except Exception:
        n = 2
    return max(1, min(4, n))


def browser_ds_hard_cap_chars() -> int:
    """
    Ceiling ``descrizione_sintomi`` post-map (anti S monolitica ~60–80k).

    Approccio A intatto: non riscrive prosa sotto soglia; solo clamp dump.
    """
    raw = os.getenv("ANETOMY_SOAP_BROWSER_DS_HARD_CAP_CHARS", "").strip()
    if not raw:
        try:
            from core.config import Config

            raw = str(
                getattr(Config, "SOAP_BROWSER_DS_HARD_CAP_CHARS", "6000") or "6000"
            )
        except Exception:
            raw = "6000"
    try:
        n = int(raw)
    except Exception:
        n = 6000
    return max(1500, min(20000, n))


def browser_map_so_incomplete(risultato: Any) -> bool:
    """True se S ha testo ma O è vuota (map incompleto / MAX_TOKENS mid-JSON)."""
    if not isinstance(risultato, dict):
        return True
    if not soap_risultato_has_nonempty_s(risultato):
        return False
    return not soap_risultato_has_s_and_o(risultato)


def clamp_browser_descrizione_sintomi_text(
    text: str, *, max_chars: int | None = None
) -> str:
    """Taglia DS a fine frase prima di ``max_chars`` (dump monolitico)."""
    s = str(text or "").strip()
    if not s:
        return s
    cap = int(max_chars) if max_chars is not None else browser_ds_hard_cap_chars()
    if len(s) <= cap:
        return s
    cut = s[:cap]
    # Preferisci ultima fine frase
    best = -1
    for sep in (". ", "! ", "? ", ".\n", "!\n", "?\n"):
        i = cut.rfind(sep)
        if i > int(cap * 0.55):
            best = max(best, i + 1)
    if best > 0:
        out = cut[:best].strip()
    else:
        # fallback: ultimo spazio
        sp = cut.rfind(" ")
        out = (cut[:sp] if sp > int(cap * 0.5) else cut).strip()
    if out and out[-1] not in ".!?…":
        out = out.rstrip(" ,;") + "."
    return out


def apply_browser_ds_hard_cap(soap_or_risultato: Any) -> bool:
    """
    Applica hard-cap a ``descrizione_sintomi`` su SOAP o wrap risultato.
    Ritorna True se ha modificato.
    """
    if not isinstance(soap_or_risultato, dict):
        return False
    cap = browser_ds_hard_cap_chars()
    changed = False

    def _clamp_sub(sub: Any) -> bool:
        if not isinstance(sub, dict):
            return False
        ds = str(sub.get("descrizione_sintomi") or "")
        if len(ds) <= cap:
            return False
        new_ds = clamp_browser_descrizione_sintomi_text(ds, max_chars=cap)
        if new_ds != ds:
            sub["descrizione_sintomi"] = new_ds
            return True
        return False

    soap = soap_or_risultato.get("analisi_soap")
    if isinstance(soap, dict):
        sub = soap.get("subjective")
        if _clamp_sub(sub):
            changed = True
            soap_or_risultato["_soap_ds_hard_capped"] = True
    if isinstance(soap_or_risultato.get("subjective"), dict):
        if _clamp_sub(soap_or_risultato.get("subjective")):
            changed = True
            soap_or_risultato["_soap_ds_hard_capped"] = True
    return changed

'''


def patch_soap_browser_path() -> None:
    p = ROOT / "core" / "soap_browser_path.py"
    t = p.read_text(encoding="utf-8")
    if "def browser_max_llm_calls(" in t:
        print("soap_browser_path: helpers already present")
    else:
        needle = (
            "    return max(base, min(hard, max(8192, base * 2 if base < hard else hard)))\n"
            "\n\n"
            "def should_include_browser_followup_rules("
        )
        if needle not in t:
            raise SystemExit("insertion needle not found in soap_browser_path")
        t = t.replace(
            needle,
            "    return max(base, min(hard, max(8192, base * 2 if base < hard else hard)))\n"
            "\n"
            + HELPERS
            + "\n"
            "def should_include_browser_followup_rules(",
            1,
        )
        print("soap_browser_path: helpers inserted")

    # score: penalize oversize DS
    old_score = """            ds = str((sub or {}).get("descrizione_sintomi") or "")
            score += min(40, len(ds) // 40)
            # Premia struttura A/P presente (anti winner con solo S parziale)."""
    new_score = """            ds = str((sub or {}).get("descrizione_sintomi") or "")
            score += min(40, len(ds) // 40)
            # Penalizza S monolitica (dump grezzo): non deve battere un S+O completo.
            try:
                _ds_cap = browser_ds_hard_cap_chars()
            except Exception:
                _ds_cap = 6000
            if len(ds) > _ds_cap:
                score -= 35
            if browser_map_so_incomplete(risultato):
                score -= 20
            # Premia struttura A/P presente (anti winner con solo S parziale)."""
    if "if len(ds) > _ds_cap:" not in t:
        if old_score not in t:
            raise SystemExit("score needle not found")
        t = t.replace(old_score, new_score, 1)
        print("soap_browser_path: score penalty added")
    else:
        print("soap_browser_path: score penalty already present")

    # salvage: skip / clamp monolith donors
    old_salv = """        if g >= 12000 and len(ds) < 280:
            continue
        best_donor = d
        best_len = len(ds)"""
    new_salv = """        if g >= 12000 and len(ds) < 280:
            continue
        # Non salvare S monolitica (dump grezzo) sul winner.
        try:
            if len(ds) > browser_ds_hard_cap_chars():
                continue
        except Exception:
            if len(ds) > 6000:
                continue
        best_donor = d
        best_len = len(ds)"""
    if "Non salvare S monolitica" not in t:
        if old_salv not in t:
            raise SystemExit("salvage needle not found")
        t = t.replace(old_salv, new_salv, 1)
        print("soap_browser_path: salvage monolith skip added")
    else:
        print("soap_browser_path: salvage already patched")

    # map: apply hard cap at end — find return of map function
    if "apply_browser_ds_hard_cap(out)" not in t and "apply_browser_ds_hard_cap(risultato)" not in t:
        # Look for typical end pattern in map_browser_json_to_app_risultato
        # We'll add after building risultato, before return. Find function and last return.
        start = t.find("def map_browser_json_to_app_risultato(")
        if start < 0:
            raise SystemExit("map fn not found")
        # find next def after map
        next_def = t.find("\ndef ", start + 10)
        chunk = t[start:next_def]
        # last return in function
        last_ret = chunk.rfind("\n    return ")
        if last_ret < 0:
            raise SystemExit("map return not found")
        abs_ret = start + last_ret
        # extract return expression line(s) — usually `return {...}` or `return out`
        line_end = t.find("\n", abs_ret + 1)
        ret_line = t[abs_ret + 1 : line_end]
        # Insert clamp before return
        insert = (
            "\n    # Anti S monolitica post-map (grezzi lunghi / MAX_TOKENS dump).\n"
            "    try:\n"
            "        apply_browser_ds_hard_cap(_map_out)  # noqa: patched below\n"
            "    except Exception:\n"
            "        pass\n"
        )
        # Better: wrap return value
        # Change `return X` to assign then clamp then return
        indent_ret = ret_line
        if not indent_ret.startswith("    return "):
            raise SystemExit(f"unexpected return line: {indent_ret!r}")
        expr = indent_ret[len("    return ") :]
        replacement = (
            f"    _map_out = {expr}\n"
            f"    try:\n"
            f"        apply_browser_ds_hard_cap(_map_out)\n"
            f"    except Exception:\n"
            f"        pass\n"
            f"    return _map_out"
        )
        t = t[:abs_ret + 1] + replacement + t[line_end:]
        print("soap_browser_path: map hard-cap applied")
    else:
        print("soap_browser_path: map hard-cap already present")

    # browser_response_needs_retry: also incomplete SO
    old_need = """    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return True
    return False"""
    new_need = """    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return True
    if browser_map_so_incomplete(risultato):
        return True
    return False"""
    if "if browser_map_so_incomplete(risultato):" not in t[t.find("def browser_response_needs_retry") : t.find("def browser_response_needs_retry") + 800]:
        if old_need not in t:
            raise SystemExit("needs_retry needle not found")
        t = t.replace(old_need, new_need, 1)
        print("soap_browser_path: needs_retry incomplete SO")
    else:
        print("soap_browser_path: needs_retry already patched")

    # module docstring mention fail-fast
    if "fail-fast MAX_TOKENS" not in t[:1200]:
        t = t.replace(
            "- max_output_tokens capped (default 8192)\n",
            "- max_output_tokens capped (default 8192)\n"
            "- fail-fast MAX_TOKENS: max 2 LLM call (no bump/mime chain); "
            "DS hard-cap anti dump monolitico\n",
            1,
        )
        print("soap_browser_path: docstring updated")

    p.write_text(t, encoding="utf-8")
    print("soap_browser_path: written")


GEMINI_NEW_RETRY_BLOCK = r'''
        usable0, score0, _mapped0, meta0, trunc0, n_icd0 = _evaluate(response)
        # Map solo-S + truncated ≠ successo accettabile (lezione 153).
        incomplete0 = bool(
            _mapped0 is None
            or browser_map_so_incomplete(_mapped0)
            or not soap_risultato_has_s_and_o(_mapped0)
            if False
            else (
                _mapped0 is None
                or (
                    soap_risultato_has_nonempty_s(_mapped0)
                    and not soap_risultato_has_s_and_o(_mapped0)
                )
            )
        )
        if incomplete0 and usable0:
            usable0 = False
        _append_cand(response, usable0, score0, trunc0, n_icd0)
        if clearer_compito:
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": bool(trunc0),
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0),
                    "n_candidates": 1,
                    "bestof_truncated": bool(usable0 and trunc0),
                    "clearer_compito": True,
                    "llm_calls": int(llm_calls["n"]),
                    "fail_fast_max_tokens": bool(trunc0 or incomplete0),
                    "map_so_incomplete": bool(incomplete0),
                }
            except Exception:
                pass
            return response
        # Accetta subito se S+O ok e non troncato (ICD vuoto → seed metriche a valle).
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
            return response

        # Fail-fast: al più 1 retry (totale ≤ browser_max_llm_calls, default 2).
        # Niente bump/mime-at-hard chain (153: 4× MAX_TOKENS ≈ 5+ min).
        max_calls = browser_max_llm_calls()
        retry_cap = browser_retry_max_output_tokens(cap, body_chars=body_chars)
        if not usable0 and not trunc0 and not incomplete0:
            _log_unusable(
                "JSON invalido/S vuota — retry COMPITO_RETRY+schema",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        elif trunc0 or incomplete0:
            _log_unusable(
                "MAX_TOKENS o map S+O incompleto — retry fail-fast (max 2 call)",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        else:
            _log_unusable(
                "risposta non accettabile — retry COMPITO_RETRY",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )

        if llm_calls["n"] < max_calls:
            try:
                response_retry = _call(
                    clearer=True, with_schema=True, out_cap=retry_cap
                )
                usable_r, score_r, _m_r, meta_r, trunc_r, n_icd_r = _evaluate(
                    response_retry
                )
                incomplete_r = bool(
                    _m_r is None
                    or (
                        soap_risultato_has_nonempty_s(_m_r)
                        and not soap_risultato_has_s_and_o(_m_r)
                    )
                )
                if incomplete_r and usable_r:
                    usable_r = False
                _append_cand(response_retry, usable_r, score_r, trunc_r, n_icd_r)
                if not usable_r:
                    _log_unusable(
                        "retry fail-fast ancora non usabile — stop (no bump chain)",
                        meta_r,
                        score=score_r,
                        n_icd=n_icd_r,
                    )
                response = response_retry
            except Exception as e_retry:
                logger.warning("browser_grezzo schema retry fallita: %s", e_retry)
        else:
            logger.warning(
                "browser_grezzo fail-fast: già a max_llm_calls=%s — no retry",
                max_calls,
            )

        # Best-of: usable > non-troncato > ha ICD > score (regressione 367 + 373).
        # NOTA: niente need_bump / mime_at_hard (fail-fast corpus-general).
'''


def patch_gemini_service() -> None:
    p = ROOT / "services" / "gemini_service.py"
    t = p.read_text(encoding="utf-8")

    # Update imports inside _generate_browser_grezzo_soap
    old_imp = """        from core.soap_browser_path import (
            browser_generation_config,
            browser_hard_cap_output_tokens,
            browser_max_output_tokens_for_body_chars,
            browser_response_usable_for_accept,
            browser_retry_max_output_tokens,
            browser_system_instruction,
            count_browser_icd,
            extract_browser_json_slice,
            format_browser_user_message,
            map_browser_json_to_app_risultato,
            score_browser_risultato,
            select_best_browser_candidate,
        )"""
    new_imp = """        from core.soap_browser_path import (
            browser_generation_config,
            browser_hard_cap_output_tokens,
            browser_map_so_incomplete,
            browser_max_llm_calls,
            browser_max_output_tokens_for_body_chars,
            browser_response_usable_for_accept,
            browser_retry_max_output_tokens,
            browser_system_instruction,
            count_browser_icd,
            extract_browser_json_slice,
            format_browser_user_message,
            map_browser_json_to_app_risultato,
            score_browser_risultato,
            select_best_browser_candidate,
            soap_risultato_has_nonempty_s,
            soap_risultato_has_s_and_o,
        )"""
    if "browser_max_llm_calls" not in t[t.find("def _generate_browser_grezzo_soap") : t.find("def _generate_browser_grezzo_soap") + 2500]:
        if old_imp not in t:
            raise SystemExit("import block not found")
        t = t.replace(old_imp, new_imp, 1)
        print("gemini: imports updated")
    else:
        print("gemini: imports already updated")

    # Wrap _call with counter — replace def _call and add llm_calls
    if 'llm_calls = {"n": 0}' not in t:
        old_call = """        def _call(*, clearer: bool, with_schema: bool, out_cap: int):
            system = browser_system_instruction(
                extra_context=extra_system_context or "",
                include_followup_rules=bool(include_followup_rules),
                clearer_compito=bool(clearer),
            )
            gen_cfg = browser_generation_config(
                max_output_tokens=int(out_cap),
                include_response_schema=bool(with_schema),
                body_chars=body_chars,
            )
            model = genai.GenerativeModel(
                model_name=modello_compatibile,
                system_instruction=system,
                generation_config=gen_cfg,
            )
            return self._generate_content_with_rpc_timeout(
                model, user_msg, timeout_seconds
            )"""
        new_call = """        llm_calls = {"n": 0}

        def _call(*, clearer: bool, with_schema: bool, out_cap: int):
            llm_calls["n"] += 1
            system = browser_system_instruction(
                extra_context=extra_system_context or "",
                include_followup_rules=bool(include_followup_rules),
                clearer_compito=bool(clearer),
            )
            gen_cfg = browser_generation_config(
                max_output_tokens=int(out_cap),
                include_response_schema=bool(with_schema),
                body_chars=body_chars,
            )
            model = genai.GenerativeModel(
                model_name=modello_compatibile,
                system_instruction=system,
                generation_config=gen_cfg,
            )
            return self._generate_content_with_rpc_timeout(
                model, user_msg, timeout_seconds
            )"""
        if old_call not in t:
            raise SystemExit("_call block not found")
        t = t.replace(old_call, new_call, 1)
        print("gemini: llm_calls counter added")
    else:
        print("gemini: llm_calls already present")

    # Replace from usable0,_evaluate through Best-of comment before salvage
    start_marker = "        usable0, score0, _mapped0, meta0, trunc0, n_icd0 = _evaluate(response)"
    end_marker = "        # Best-of: usable > non-troncato > ha ICD > score (regressione 367 + 373)."
    if "fail_fast_max_tokens" in t and "no bump chain" in t:
        print("gemini: retry fail-fast already present")
    else:
        si = t.find(start_marker)
        ei = t.find(end_marker, si)
        if si < 0 or ei < 0:
            raise SystemExit(f"retry block markers not found si={si} ei={ei}")
        # Keep end_marker line — our new block ends with Best-of comment
        new_block = '''        usable0, score0, _mapped0, meta0, trunc0, n_icd0 = _evaluate(response)
        incomplete0 = bool(
            _mapped0 is None
            or (
                soap_risultato_has_nonempty_s(_mapped0)
                and not soap_risultato_has_s_and_o(_mapped0)
            )
        )
        if incomplete0 and usable0:
            usable0 = False
        _append_cand(response, usable0, score0, trunc0, n_icd0)
        if clearer_compito:
            try:
                self._last_browser_grezzo_meta = {
                    "truncated": bool(trunc0),
                    "n_icd": int(n_icd0 or 0),
                    "score": int(score0 or 0),
                    "usable": bool(usable0),
                    "n_candidates": 1,
                    "bestof_truncated": bool(usable0 and trunc0),
                    "clearer_compito": True,
                    "llm_calls": int(llm_calls["n"]),
                    "fail_fast_max_tokens": bool(trunc0 or incomplete0),
                    "map_so_incomplete": bool(incomplete0),
                }
            except Exception:
                pass
            return response
        # Accetta subito se S ok, O presente (o non incompleto), non troncato.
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
            return response

        # Fail-fast: al più 1 retry (totale ≤ max_llm_calls, default 2).
        # Niente bump/mime-at-hard chain (153: 4× MAX_TOKENS ≈ 5+ min hang).
        max_calls = browser_max_llm_calls()
        retry_cap = browser_retry_max_output_tokens(cap, body_chars=body_chars)
        if trunc0 or incomplete0:
            _log_unusable(
                "MAX_TOKENS o map S+O incompleto — retry fail-fast (max 2 call)",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )
        else:
            _log_unusable(
                "JSON invalido/S vuota — retry COMPITO_RETRY+schema",
                meta0,
                score=score0,
                n_icd=n_icd0,
            )

        if llm_calls["n"] < max_calls:
            try:
                response_retry = _call(
                    clearer=True, with_schema=True, out_cap=retry_cap
                )
                usable_r, score_r, _m_r, meta_r, trunc_r, n_icd_r = _evaluate(
                    response_retry
                )
                incomplete_r = bool(
                    _m_r is None
                    or (
                        soap_risultato_has_nonempty_s(_m_r)
                        and not soap_risultato_has_s_and_o(_m_r)
                    )
                )
                if incomplete_r and usable_r:
                    usable_r = False
                _append_cand(response_retry, usable_r, score_r, trunc_r, n_icd_r)
                if not usable_r:
                    _log_unusable(
                        "retry fail-fast ancora non usabile — stop (no bump chain)",
                        meta_r,
                        score=score_r,
                        n_icd=n_icd_r,
                    )
            except Exception as e_retry:
                logger.warning("browser_grezzo schema retry fallita: %s", e_retry)
        else:
            logger.warning(
                "browser_grezzo fail-fast: già a max_llm_calls=%s — no retry",
                max_calls,
            )

        # Best-of: usable > non-troncato > ha ICD > score (regressione 367 + 373).
'''
        t = t[:si] + new_block + t[ei + len(end_marker) + 1 :]
        # Remove old bump block if still present after our insertion
        # The old code after Best-of comment included bump — we need to remove from
        # "best = select..." wait - our replacement ended AT Best-of comment and
        # then continued from AFTER the old Best-of line. The bump block was BETWEEN
        # retry and Best-of, so it should be gone. Verify no need_bump left in function.
        print("gemini: retry fail-fast block replaced")

    # Update meta dict at end of function
    old_meta = """            self._last_browser_grezzo_meta = {
                "truncated": bool(best_trunc),
                "n_icd": int(best_n_icd or 0),
                "score": int(best_score or 0),
                "usable": bool(best_usable),
                "n_candidates": len(candidates),
                "bestof_truncated": bool(
                    best_usable and (best_trunc or hard_fail_icd)
                ),
                "hard_fail_icd": hard_fail_icd,
                "body_chars": int(body_chars or 0),
                "out_cap": int(cap),
                "hard_cap": int(hard_cap),
            }"""
    new_meta = """            # Re-eval incompleteness sul best mapped
            _best_incomplete = False
            try:
                _u_b, _s_b, _m_b, _mb, _tb, _nib = _evaluate(best_resp)
                _best_incomplete = bool(
                    _m_b is None
                    or (
                        soap_risultato_has_nonempty_s(_m_b)
                        and not soap_risultato_has_s_and_o(_m_b)
                    )
                )
                if _best_incomplete:
                    best_usable = False
            except Exception:
                pass
            self._last_browser_grezzo_meta = {
                "truncated": bool(best_trunc),
                "n_icd": int(best_n_icd or 0),
                "score": int(best_score or 0),
                "usable": bool(best_usable),
                "n_candidates": len(candidates),
                "bestof_truncated": bool(
                    best_usable and (best_trunc or hard_fail_icd)
                ),
                "hard_fail_icd": hard_fail_icd,
                "body_chars": int(body_chars or 0),
                "out_cap": int(cap),
                "hard_cap": int(hard_cap),
                "llm_calls": int(llm_calls.get("n") or len(candidates)),
                "fail_fast_max_tokens": bool(
                    best_trunc or _best_incomplete or int(llm_calls.get("n") or 0) <= 2
                )
                and bool(best_trunc or _best_incomplete or hard_fail_icd),
                "map_so_incomplete": bool(_best_incomplete),
            }"""
    if '"fail_fast_max_tokens"' not in t[t.find("hard_fail_icd = bool") : t.find("hard_fail_icd = bool") + 2000]:
        if old_meta not in t:
            # maybe already partially changed
            if '"llm_calls"' in t:
                print("gemini: meta already has llm_calls")
            else:
                raise SystemExit("meta block not found")
        else:
            t = t.replace(old_meta, new_meta, 1)
            print("gemini: meta fail-fast fields added")
    else:
        print("gemini: meta already patched")

    # Fix silent S-only: after EMPTY SOAP log for !s_and_o, return fail
    old_empty = '''                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss",
                                        len(txt),
                                        len(json_str),
                                    )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo'''
    new_empty = '''                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — schema/map loss",
                                        len(txt),
                                        len(json_str),
                                    )
                                # Map solo-S / O vuoto: non successo silenzioso (153).
                                return self._ritorna_soap_step2_json_fail(
                                    soap_precomp,
                                    paziente_id=paziente_id,
                                    colloquio_id=colloquio_id_corrente,
                                    analysis_time=analysis_time,
                                    transcript=_tx_fail,
                                )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo'''
    if "Map solo-S / O vuoto: non successo silenzioso" not in t:
        if old_empty not in t:
            raise SystemExit("EMPTY SOAP block not found (principale)")
        t = t.replace(old_empty, new_empty, 1)
        print("gemini: S-only abort after map (principale)")
    else:
        print("gemini: S-only abort already present")

    # docstring of _generate_browser_grezzo_soap
    old_doc = """        Fallback mime-only se schema API fallisce; JSON invalido/S vuota -> retry
        COMPITO_RETRY (+ bump token se MAX_TOKENS); tiene il best-of, non il solo retry."""
    new_doc = """        Fallback mime-only se schema API fallisce alla prima chiamata.
        Fail-fast MAX_TOKENS / map S+O incompleto: max 2 LLM call (1 retry),
        niente bump/mime chain; best-of sui candidati raccolti."""
    if "Fail-fast MAX_TOKENS / map S+O incompleto" not in t:
        if old_doc in t:
            t = t.replace(old_doc, new_doc, 1)
            print("gemini: docstring updated")
        else:
            print("gemini: docstring needle skipped")

    # Remove leftover bump if still there inside the function
    fn_start = t.find("def _generate_browser_grezzo_soap(")
    fn_end = t.find("\n    def _get_or_create_intelligente_cached_content_name", fn_start)
    fn_body = t[fn_start:fn_end]
    if "need_bump" in fn_body or "mime_at_hard" in fn_body:
        print("WARNING: bump chain still present in function — manual check needed")
    else:
        print("gemini: bump chain removed OK")

    p.write_text(t, encoding="utf-8")
    print("gemini_service: written")


def patch_config() -> None:
    p = ROOT / "core" / "config.py"
    t = p.read_text(encoding="utf-8")
    if "SOAP_BROWSER_MAX_LLM_CALLS" in t:
        print("config: already has MAX_LLM_CALLS")
        return
    needle = """    SOAP_BROWSER_LONG_INPUT_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_SOAP_BROWSER_LONG_INPUT_CHARS", "20000") or "20000"
    )"""
    if needle not in t:
        raise SystemExit("config needle not found")
    add = """    SOAP_BROWSER_LONG_INPUT_CHAR_THRESHOLD = int(
        os.getenv("ANETOMY_SOAP_BROWSER_LONG_INPUT_CHARS", "20000") or "20000"
    )
    # Fail-fast browser: max chiamate LLM (1a + 1 retry). No bump chain 4+.
    SOAP_BROWSER_MAX_LLM_CALLS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_MAX_LLM_CALLS", "2") or "2"
    )
    # Hard-cap descrizione_sintomi post-map (anti dump monolitico grezzi lunghi).
    SOAP_BROWSER_DS_HARD_CAP_CHARS = int(
        os.getenv("ANETOMY_SOAP_BROWSER_DS_HARD_CAP_CHARS", "6000") or "6000"
    )"""
    t = t.replace(needle, add, 1)
    p.write_text(t, encoding="utf-8")
    print("config: patched")


def patch_docs() -> None:
    p = ROOT / "docs" / "NORME_SOAP_RIFERIMENTO.md"
    t = p.read_text(encoding="utf-8")
    old = """| TOK-02 | Retry + best-of su troncamento | browser_grezzo | Multiple candidate (_call); score per usable/truncated/n_icd; sceglie best | services/gemini_service.py | Log bestof score e finish_reason | Best-of non sempre recupera Plan/ICD troncati |
| TOK-03 | Bump hard_cap se ICD vuoto/troncato | browser_grezzo post-eval | need_bump → retry a SOAP_BROWSER_HARD_CAP_OUTPUT_TOKENS (12288) | services/gemini_service.py | Se persistente: banner + carry-forward ICD | Bump singolo: troncamento persistente su colloqui molto lunghi |"""
    new = """| TOK-02 | Fail-fast retry MAX_TOKENS (max 2 call) | browser_grezzo | Prima chiamata + al più 1 retry COMPITO_RETRY; best-of su ≤2 candidati. Niente catena bump/mime 3–5 call. Meta: `fail_fast_max_tokens`, `llm_calls`, `map_so_incomplete` | services/gemini_service.py; core/soap_browser_path.py | Grezzi >20k char (soglia LONG_INPUT): rischio MAX_TOKENS anche a hard_cap 16384; atteso ≤2 call e stop, non hang 5+ min | Lezione colloquio 153 / analisi 477: 4× MAX_TOKENS + S monolitica |
| TOK-03 | Hard-cap DS + abort map solo-S | browser_grezzo post-map / accept | `SOAP_BROWSER_DS_HARD_CAP_CHARS` (default 6000) clampa descrizione_sintomi dump; map con S e O vuoto → errore (non successo silenzioso) | core/soap_browser_path.py; services/gemini_service.py | Se SOAP fallisce per map incompleto: rianalizzare o ridurre grezzo; verificare banner truncated | Clamp non spezza Approccio A sotto soglia |"""
    if "Fail-fast retry MAX_TOKENS (max 2 call)" in t:
        print("docs: already patched")
        return
    if old not in t:
        raise SystemExit("docs TOK needle not found")
    t = t.replace(old, new, 1)
    # Also update TOK-01 note
    t = t.replace(
        "| Input >20k char → hard_cap immediato | Grezzo >34k char può troncare ancora una volta nonostante budget alto (seduta 188) |",
        "| Input >20k char → hard_cap immediato; >~35–40k char (es. 153) rischio MAX_TOKENS persistente | Dopo fail-fast: max 2 call; non aspettare bump chain |",
        1,
    )
    p.write_text(t, encoding="utf-8")
    print("docs: patched")


def patch_compito_canon() -> None:
    p = ROOT / "core" / "soap_browser_compito.py"
    t = p.read_text(encoding="utf-8")
    if "≤3500 char" in t or "<=3500 char" in t:
        print("compito canon: already lean")
        return
    t2 = t.replace(
        "descrizione_sintomi in 2-4 paragrafi di prosa continua completa (motivo, onset, decorso, concomitanti, impatto).",
        "descrizione_sintomi in 2-4 paragrafi densi (tipicamente ≤3500 char; mai dump grezzo; motivo, onset, decorso, concomitanti, impatto). O non vuoto.",
        1,
    )
    t2 = t2.replace(
        "S = prosa continua ricca (2-4 paragrafi), spazi tra parole, senza bullet/etichette a distretto ne loop; tutti i sintomi attestati; anamnesi remota separata.",
        "S = prosa densa (2-4 paragrafi, ≤3500 char, mai dump), spazi tra parole, senza bullet/etichette a distretto; tutti i sintomi attestati. O obbligatorio anche breve.",
        1,
    )
    if t2 == t:
        print("compito canon: no replace (skip)")
        return
    p.write_text(t2, encoding="utf-8")
    print("compito canon: patched")


def main() -> None:
    patch_soap_browser_path()
    patch_config()
    patch_compito_canon()
    patch_gemini_service()
    patch_docs()
    print("DONE patches")


if __name__ == "__main__":
    main()
