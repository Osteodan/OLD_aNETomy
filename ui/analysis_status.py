# -*- coding: utf-8 -*-
"""Banner unico per lo stato dell'analisi AI: una sola riga che si aggiorna a ogni fase."""

from __future__ import annotations

import streamlit as st

_ACTIVE_KEY = "_analysis_status_active"
_CURRENT_KEY = "_analysis_status_current"
_LEVEL_KEY = "_analysis_status_level"
_TIMING_KEY = "_analysis_status_timing"
_placeholder = None


def begin_analysis_status(
    initial: str = "Analisi in corso…",
    *,
    level: str = "info",
) -> None:
    """Avvia il banner: un solo slot che si aggiorna a ogni fase."""
    global _placeholder
    st.session_state[_ACTIVE_KEY] = True
    st.session_state[_CURRENT_KEY] = None
    st.session_state[_LEVEL_KEY] = "info"
    st.session_state[_TIMING_KEY] = {}
    _placeholder = st.empty()
    set_analysis_status(initial, level=level)


def end_analysis_status() -> None:
    """Chiude il banner (dopo successo/errore finale)."""
    global _placeholder
    st.session_state.pop(_ACTIVE_KEY, None)
    st.session_state.pop(_CURRENT_KEY, None)
    st.session_state.pop(_LEVEL_KEY, None)
    st.session_state.pop(_TIMING_KEY, None)
    if _placeholder is not None:
        _placeholder.empty()
    _placeholder = None


def is_analysis_status_active() -> bool:
    return bool(st.session_state.get(_ACTIVE_KEY))


def record_analysis_timing(phase: str, seconds: float) -> None:
    """Registra secondi di una fase (step1, codifica, …) — mostrati in coda al banner."""
    if not is_analysis_status_active():
        return
    key = (phase or "").strip().lower()
    if not key:
        return
    timing = st.session_state.get(_TIMING_KEY)
    if not isinstance(timing, dict):
        timing = {}
        st.session_state[_TIMING_KEY] = timing
    timing[key] = max(0.0, float(seconds or 0.0))
    _paint()


def _timing_suffix() -> str:
    timing = st.session_state.get(_TIMING_KEY)
    if not isinstance(timing, dict) or not timing:
        return ""
    labels = (
        ("step1", "Step1"),
        ("gemini", "Gemini"),
        ("codifica", "Codifica"),
        ("post", "Post"),
        ("pipeline_b", "S/B"),
        ("persist", "Salvataggio"),
        ("tart", "DS"),
        ("soap_compile", "SOAP"),
    )
    parts = []
    for key, label in labels:
        val = timing.get(key)
        if val is None:
            continue
        parts.append(f"{label} {float(val):.0f}s")
    if not parts:
        return ""
    return " · " + " | ".join(parts)


def _display_message() -> str:
    base = str(st.session_state.get(_CURRENT_KEY) or "").strip()
    suffix = _timing_suffix()
    if not base:
        return suffix.strip(" ·") if suffix else ""
    if suffix and suffix in base:
        return base
    return f"{base}{suffix}"


def analysis_status_line() -> str:
    """Messaggio banner con suffisso tempi (per test e debug)."""
    return _display_message()


def set_analysis_status(message: str, *, level: str = "info") -> None:
    """Aggiorna il banner: sostituisce la riga precedente con la fase corrente."""
    global _placeholder
    msg = (message or "").strip()
    if not msg:
        return
    if not is_analysis_status_active():
        _emit_legacy(msg, level=level)
        return

    st.session_state[_CURRENT_KEY] = msg
    st.session_state[_LEVEL_KEY] = level
    _paint()


def emit_analysis_progress(message: str, *, level: str = "info") -> None:
    """Usato da gemini_service e altri moduli durante l'analisi."""
    if is_analysis_status_active():
        set_analysis_status(message, level=level)
    else:
        _emit_legacy(message, level=level)


def _paint() -> None:
    global _placeholder
    if _placeholder is None:
        return
    text = _display_message()
    if not text:
        _placeholder.empty()
        return
    lev = st.session_state.get(_LEVEL_KEY) or "info"
    with _placeholder.container():
        if lev == "success":
            st.success(text)
        elif lev == "warning":
            st.warning(text)
        elif lev == "caption":
            st.caption(text)
        elif lev == "error":
            st.error(text)
        else:
            st.info(text)


def _emit_legacy(message: str, *, level: str = "info") -> None:
    if level == "success":
        st.success(message)
    elif level == "warning":
        st.warning(message)
    elif level == "caption":
        st.caption(message)
    elif level == "error":
        st.error(message)
    else:
        st.info(message)
