# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def patch_meta_and_evolutiva() -> None:
    p = ROOT / "services" / "gemini_service.py"
    t = p.read_text(encoding="utf-8")
    old_meta = """                "fail_fast_max_tokens": bool(
                    best_trunc or _best_incomplete or int(llm_calls.get("n") or 0) <= 2
                )
                and bool(best_trunc or _best_incomplete or hard_fail_icd),
                "map_so_incomplete": bool(_best_incomplete),"""
    new_meta = """                "fail_fast_max_tokens": bool(best_trunc or _best_incomplete),
                "map_so_incomplete": bool(_best_incomplete),"""
    if old_meta in t:
        t = t.replace(old_meta, new_meta, 1)
        print("meta cleaned")
    else:
        print("meta already clean or missing")

    old_ev = """                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map_ev, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo

                                soap_m = risultato.get("analisi_soap")
                                if isinstance(soap_m, dict):
                                    mark_soap_browser_grezzo(
                                        soap_m,
                                        transcript=(
                                            testo_gemini_soap
                                            or testo_per_soap
                                            or ""
                                        ),
                                    )
                                    risultato["analisi_soap"] = soap_m
                            except Exception:
                                pass
                        self._log_analisi_response_stats(
                            tipo_analisi=("""
    new_ev = """                            if not soap_risultato_has_s_and_o(risultato):
                                try:
                                    from core.soap_browser_path import (
                                        dump_browser_map_loss_diagnostics,
                                    )

                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s) — %s",
                                        len(txt),
                                        len(json_str),
                                        dump_browser_map_loss_diagnostics(
                                            _parsed_pre_map_ev, mapped=risultato
                                        ),
                                    )
                                except Exception:
                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                                return self._ritorna_soap_step2_json_fail(
                                    soap_precomp_ev,
                                    paziente_id=paziente_id,
                                    colloquio_id=colloquio_id_corrente,
                                    analysis_time=analysis_time,
                                    transcript=_tx_fail_ev,
                                )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo

                                soap_m = risultato.get("analisi_soap")
                                if isinstance(soap_m, dict):
                                    mark_soap_browser_grezzo(
                                        soap_m,
                                        transcript=(
                                            testo_gemini_soap
                                            or testo_per_soap
                                            or ""
                                        ),
                                    )
                                    risultato["analisi_soap"] = soap_m
                            except Exception:
                                pass
                        self._log_analisi_response_stats(
                            tipo_analisi=("""
    if "evolutiva EMPTY SOAP after map" in t and "soap_precomp_ev" in new_ev:
        if "Map solo-S" not in t[t.find("browser_grezzo evolutiva EMPTY SOAP after map") : t.find("browser_grezzo evolutiva EMPTY SOAP after map") + 900]:
            if old_ev not in t:
                # try simpler insert after evolutiva error log block
                marker = '''                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo'''
                repl = '''                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                                return self._ritorna_soap_step2_json_fail(
                                    soap_precomp_ev,
                                    paziente_id=paziente_id,
                                    colloquio_id=colloquio_id_corrente,
                                    analysis_time=analysis_time,
                                    transcript=_tx_fail_ev,
                                )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo'''
                if marker in t:
                    t = t.replace(marker, repl, 1)
                    print("evolutiva abort inserted (simple)")
                else:
                    print("evolutiva marker not found")
            else:
                t = t.replace(old_ev, new_ev, 1)
                print("evolutiva abort via full block")
        else:
            print("evolutiva already aborted")

    # Clamp after salvage
    old_sal = '''                    best_usable = browser_response_usable_for_accept(
                        salvaged, grezzo_chars=body_chars
                    )
                    best_score = score_browser_risultato(
                        salvaged, truncated=False, grezzo_chars=body_chars
                    )'''
    new_sal = '''                    try:
                        from core.soap_browser_path import apply_browser_ds_hard_cap

                        apply_browser_ds_hard_cap(salvaged)
                    except Exception:
                        pass
                    best_usable = browser_response_usable_for_accept(
                        salvaged, grezzo_chars=body_chars
                    )
                    best_score = score_browser_risultato(
                        salvaged, truncated=False, grezzo_chars=body_chars
                    )'''
    if "apply_browser_ds_hard_cap(salvaged)" not in t:
        if old_sal in t:
            t = t.replace(old_sal, new_sal, 1)
            print("salvage clamp added")
        else:
            print("salvage needle missing")
    else:
        print("salvage clamp already")

    p.write_text(t, encoding="utf-8")
    print("gemini followup written")


def write_tests() -> None:
    p = ROOT / "tests" / "test_browser_truncation_metrics.py"
    t = p.read_text(encoding="utf-8")

    # Replace mime_at_hard_cap test with fail-fast test
    old_test_name = "def test_generate_browser_grezzo_mime_at_hard_cap_when_retry_still_trunc(monkeypatch):"
    if "def test_generate_browser_grezzo_fail_fast_max_tokens_incomplete(monkeypatch):" in t:
        print("fail-fast test already present")
    elif old_test_name in t:
        # Find start of old test through next def
        start = t.find(old_test_name)
        # next def after start
        nxt = t.find("\ndef ", start + 10)
        new_test = '''def test_generate_browser_grezzo_fail_fast_max_tokens_incomplete(monkeypatch):
    """153: MAX_TOKENS + map incompleto → max 2 call, no bump/mime chain 4+."""
    monkeypatch.setenv("ANETOMY_SOAP_BROWSER_PATH", "1")
    monkeypatch.setenv("ANETOMY_SOAP_BROWSER_LONG_INPUT_CHARS", "100")
    monkeypatch.setenv("ANETOMY_SOAP_BROWSER_HARD_CAP_TOKENS", "8192")
    monkeypatch.setenv("ANETOMY_SOAP_BROWSER_MAX_OUTPUT_TOKENS", "8192")
    monkeypatch.setenv("ANETOMY_SOAP_BROWSER_MAX_LLM_CALLS", "2")
    import core.config as cfg

    reload(cfg)
    from services.gemini_service import GeminiService

    # Solo S (O vuoto) + truncated — tipico mid-JSON MAX_TOKENS
    trunc_incomplete = (
        '{"analisi_soap":{"subjective":{"descrizione_sintomi":'
        '"Viene per dolore cervicale e lombare con capsulite piede e '
        'parestesie mano sinistra da un anno e mezzo.",'
        '"storia_clinica":"APR trauma"},'
        '"objective":{},'
        '"assessment":{},"plan":{}},"classificazione_icd":[]}'
    )

    class _FakeResp:
        def __init__(self, text, truncated=False):
            self.text = text
            self._truncated = truncated
            self.candidates = []
            self.usage_metadata = None

    svc = GeminiService.__new__(GeminiService)
    import google.generativeai as genai

    monkeypatch.setattr(genai, "configure", lambda **kwargs: None)

    class _FakeModel:
        def __init__(self, *a, **k):
            pass

    monkeypatch.setattr(genai, "GenerativeModel", _FakeModel)

    calls = {"n": 0}

    def _gen(model, user_msg, timeout_seconds):
        calls["n"] += 1
        return _FakeResp(trunc_incomplete, truncated=True)

    def _meta(resp):
        return {
            "text": getattr(resp, "text", "") or "",
            "finish_reason": "MAX_TOKENS",
            "truncated": True,
            "output_tokens": 16000,
        }

    monkeypatch.setattr(svc, "_generate_content_with_rpc_timeout", _gen)
    monkeypatch.setattr(svc, "_extract_response_meta", _meta)
    monkeypatch.setattr(svc, "_extract_response_text", lambda r: getattr(r, "text", "") or "")

    out = svc._generate_browser_grezzo_soap(
        api_key="k",
        modello_compatibile="gemini-2.5-flash-lite",
        testo_trascrizione="paziente con dolore " * 80,
    )
    assert calls["n"] <= 2, calls["n"]
    meta = getattr(svc, "_last_browser_grezzo_meta", {}) or {}
    assert int(meta.get("llm_calls") or 0) <= 2
    assert int(meta.get("n_candidates") or 0) <= 2
    assert meta.get("fail_fast_max_tokens") is True
    assert meta.get("map_so_incomplete") is True
    assert out is not None


def test_browser_ds_hard_cap_clamps_monolith():
    import core.soap_browser_path as sbp

    reload(sbp)
    huge = ("Dolore cervicale notturno. " * 400).strip()
    assert len(huge) > sbp.browser_ds_hard_cap_chars()
    mapped = sbp.map_browser_json_to_app_risultato(
        {
            "analisi_soap": {
                "subjective": {
                    "descrizione_sintomi": huge,
                    "storia_clinica": "Trauma.",
                },
                "objective": {"segni_clinici": "ROM ridotto"},
                "assessment": {},
                "plan": {},
            },
            "classificazione_icd": [],
        }
    )
    ds = mapped["analisi_soap"]["subjective"]["descrizione_sintomi"]
    assert len(ds) <= sbp.browser_ds_hard_cap_chars()
    assert mapped.get("_soap_ds_hard_capped") is True
    assert sbp.browser_map_so_incomplete(
        {
            "analisi_soap": {
                "subjective": {"descrizione_sintomi": "Dolore cervicale lungo " * 5},
                "objective": {},
            }
        }
    )


'''
        t = t[:start] + new_test + t[nxt + 1 :]
        print("tests: replaced mime_at_hard with fail-fast")
    else:
        print("tests: old test name not found")

    p.write_text(t, encoding="utf-8")
    print("tests written")


if __name__ == "__main__":
    patch_meta_and_evolutiva()
    write_tests()
    print("OK")
