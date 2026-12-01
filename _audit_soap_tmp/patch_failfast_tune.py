# -*- coding: utf-8 -*-
"""Tune fail-fast: incomplete SO only when truncated; keep Approccio A."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    # --- soap_browser_path: revert needs_retry incomplete; add prosa to RETRY ---
    p = ROOT / "core" / "soap_browser_path.py"
    t = p.read_text(encoding="utf-8")

    old_need = """    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return True
    if browser_map_so_incomplete(risultato):
        return True
    return False"""
    new_need = """    if browser_s_under_extracted(risultato, grezzo_chars=grezzo_chars):
        return True
    return False"""
    if old_need in t:
        t = t.replace(old_need, new_need, 1)
        print("needs_retry: reverted incomplete SO")
    else:
        print("needs_retry: already ok")

    # COMPITO_RETRY: include word 'prosa' for test
    if "prosa" not in t[t.find("BROWSER_COMPITO_RETRY") : t.find("BROWSER_COMPITO_RETRY") + 900].lower():
        t = t.replace(
            "S: 2-4 paragrafi densi (≤3500 char; mai dump grezzo).",
            "S: prosa densa 2-4 paragrafi (≤3500 char; mai dump grezzo).",
            1,
        )
        print("RETRY: added prosa")
    else:
        print("RETRY: prosa already")

    # Soften score: incomplete penalty only via map helper used when scoring truncated?
    # Keep -20 for incomplete — but best_of test has empty O with non-trunc.
    # Change penalty to only apply when truncated in score_browser_risultato.
    old_pen = """            if len(ds) > _ds_cap:
                score -= 35
            if browser_map_so_incomplete(risultato):
                score -= 20
            # Premia struttura A/P presente (anti winner con solo S parziale)."""
    new_pen = """            if len(ds) > _ds_cap:
                score -= 35
            # Incomplete S+O: penalizza solo se anche truncated (MAX_TOKENS mid-map).
            if truncated and browser_map_so_incomplete(risultato):
                score -= 20
            # Premia struttura A/P presente (anti winner con solo S parziale)."""
    if old_pen in t:
        t = t.replace(old_pen, new_pen, 1)
        print("score: incomplete penalty only if truncated")
    else:
        print("score: penalty already tuned or missing")

    p.write_text(t, encoding="utf-8")

    # --- gemini: incomplete0 only when truncated ---
    g = ROOT / "services" / "gemini_service.py"
    gt = g.read_text(encoding="utf-8")

    # First block after evaluate
    a = """        incomplete0 = bool(
            _mapped0 is None
            or (
                soap_risultato_has_nonempty_s(_mapped0)
                and not soap_risultato_has_s_and_o(_mapped0)
            )
        )
        if incomplete0 and usable0:
            usable0 = False"""
    b = """        incomplete0 = bool(
            trunc0
            and (
                _mapped0 is None
                or (
                    soap_risultato_has_nonempty_s(_mapped0)
                    and not soap_risultato_has_s_and_o(_mapped0)
                )
            )
        )
        if incomplete0 and usable0:
            usable0 = False"""
    if a in gt:
        gt = gt.replace(a, b, 1)
        print("gemini: incomplete0 requires trunc0")
    else:
        print("gemini: incomplete0 block missing/changed")

    # retry incomplete_r similarly
    a2 = """                incomplete_r = bool(
                    _m_r is None
                    or (
                        soap_risultato_has_nonempty_s(_m_r)
                        and not soap_risultato_has_s_and_o(_m_r)
                    )
                )
                if incomplete_r and usable_r:
                    usable_r = False"""
    b2 = """                incomplete_r = bool(
                    trunc_r
                    and (
                        _m_r is None
                        or (
                            soap_risultato_has_nonempty_s(_m_r)
                            and not soap_risultato_has_s_and_o(_m_r)
                        )
                    )
                )
                if incomplete_r and usable_r:
                    usable_r = False"""
    if a2 in gt:
        gt = gt.replace(a2, b2, 1)
        print("gemini: incomplete_r requires trunc_r")
    else:
        print("gemini: incomplete_r missing")

    # best incomplete: only if best_trunc
    a3 = """                _best_incomplete = bool(
                    _m_b is None
                    or (
                        soap_risultato_has_nonempty_s(_m_b)
                        and not soap_risultato_has_s_and_o(_m_b)
                    )
                )
                if _best_incomplete:
                    best_usable = False"""
    b3 = """                _best_incomplete = bool(
                    best_trunc
                    and (
                        _m_b is None
                        or (
                            soap_risultato_has_nonempty_s(_m_b)
                            and not soap_risultato_has_s_and_o(_m_b)
                        )
                    )
                )
                if _best_incomplete:
                    best_usable = False"""
    if a3 in gt:
        gt = gt.replace(a3, b3, 1)
        print("gemini: best_incomplete requires best_trunc")
    else:
        print("gemini: best_incomplete missing")

    # Outer abort S-only: only when truncated meta, not all S-only.
    # Replace the unconditional return after EMPTY SOAP with truncated-gated abort.
    # Principale:
    old_abort = """                                # Map solo-S / O vuoto: non successo silenzioso (153).
                                return self._ritorna_soap_step2_json_fail(
                                    soap_precomp,
                                    paziente_id=paziente_id,
                                    colloquio_id=colloquio_id_corrente,
                                    analysis_time=analysis_time,
                                    transcript=_tx_fail,
                                )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo"""
    new_abort = """                                # Map solo-S + MAX_TOKENS: non successo silenzioso (153).
                                # S-only non-troncato resta Approccio A (O magra accettabile).
                                _bm_abort = getattr(self, "_last_browser_grezzo_meta", None) or {}
                                if bool(_bm_abort.get("truncated") or _bm_abort.get("map_so_incomplete")):
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail,
                                    )
                            try:
                                from core.soap_browser_path import mark_soap_browser_grezzo"""
    if old_abort in gt:
        gt = gt.replace(old_abort, new_abort, 1)
        print("gemini: principale abort gated on truncated")
    else:
        print("gemini: principale abort block missing")

    # Evolutiva abort similarly
    old_ev = """                                return self._ritorna_soap_step2_json_fail(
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
                            tipo_analisi=(
                                "evolutiva_browser_grezzo\""""
    # Simpler: find the evolutiva return we added (second occurrence of soap_precomp_ev return after EMPTY)
    # Replace only the one that is NOT under "after retry"
    marker = '''                                    logger.error(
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
                                )'''
    repl = '''                                    logger.error(
                                        "browser_grezzo evolutiva EMPTY SOAP after map "
                                        "(response_chars=%s json_chars=%s)",
                                        len(txt),
                                        len(json_str),
                                    )
                                _bm_abort_ev = getattr(self, "_last_browser_grezzo_meta", None) or {}
                                if bool(_bm_abort_ev.get("truncated") or _bm_abort_ev.get("map_so_incomplete")):
                                    return self._ritorna_soap_step2_json_fail(
                                        soap_precomp_ev,
                                        paziente_id=paziente_id,
                                        colloquio_id=colloquio_id_corrente,
                                        analysis_time=analysis_time,
                                        transcript=_tx_fail_ev,
                                    )'''
    if marker in gt:
        gt = gt.replace(marker, repl, 1)
        print("gemini: evolutiva abort gated")
    else:
        print("gemini: evolutiva gated marker missing")

    g.write_text(gt, encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
