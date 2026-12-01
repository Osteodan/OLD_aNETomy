# -*- coding: utf-8 -*-
"""Helper UI: nasconde traceback/tecnici agli utenti non admin."""
from __future__ import annotations

import logging
import traceback
from typing import Optional

import streamlit as st

_logger = logging.getLogger(__name__)


def ui_debug_enabled() -> bool:
    try:
        import os

        if str(os.environ.get("ANETOMY_UI_DEBUG", "") or "").strip() in (
            "1",
            "true",
            "True",
        ):
            return True
    except Exception:
        pass
    try:
        user = st.session_state.get("user") or {}
        return str(user.get("ruolo") or "").lower() == "admin"
    except Exception:
        return False


def log_and_maybe_show_traceback(
    exc: Optional[BaseException] = None,
    *,
    context: str = "ui",
) -> None:
    """Logga l'errore; mostra expander tecnico solo per admin / ANETOMY_UI_DEBUG."""
    if exc is not None:
        _logger.exception("%s: %s", context, exc)
        tb = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__)
        )
    else:
        _logger.error("%s\n%s", context, traceback.format_exc())
        tb = traceback.format_exc()
    if ui_debug_enabled() and tb and tb.strip() != "NoneType: None":
        with st.expander("🔍 Dettagli tecnici (solo admin)", expanded=False):
            st.code(tb)
