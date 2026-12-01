# -*- coding: utf-8 -*-
"""Uso di Streamlit da servizi anche in CLI (mock incompleto o modulo senza st.code)."""
from __future__ import annotations

import logging

_log = logging.getLogger(__name__)


def st_code_safe(body, **kwargs) -> None:
    """Chiama st.code se esiste ed è invocabile; altrimenti logga il testo."""
    if body is None:
        return
    text = body if isinstance(body, str) else str(body)
    if not text.strip():
        return
    try:
        import streamlit as st

        fn = getattr(st, "code", None)
        if callable(fn):
            fn(text, **kwargs)
            return
    except Exception:
        pass
    _log.error("(st.code non disponibile)\n%s", text)
