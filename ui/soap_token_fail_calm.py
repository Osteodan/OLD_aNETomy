# -*- coding: utf-8 -*-
"""Streamlit UI: calm stop + Riprendi/Rianalizza for token/truncation hard-fail."""
from __future__ import annotations

from typing import Any, Callable, Mapping, Optional

import streamlit as st

from core.soap_token_fail_calm import (
    KEY_SOAP_TOKEN_FAIL_RETRY,
    calm_operator_messages,
    classify_token_fail_reason,
    format_calm_primary,
    is_token_fail_calm_case,
)


def store_token_fail_retry(payload: Mapping[str, Any]) -> None:
    if isinstance(payload, dict) and payload.get("colloquio_id"):
        st.session_state[KEY_SOAP_TOKEN_FAIL_RETRY] = dict(payload)


def clear_token_fail_retry() -> None:
    st.session_state.pop(KEY_SOAP_TOKEN_FAIL_RETRY, None)


def get_token_fail_retry() -> Optional[dict]:
    pending = st.session_state.get(KEY_SOAP_TOKEN_FAIL_RETRY)
    return dict(pending) if isinstance(pending, dict) else None


def emit_calm_token_fail_banner(
    *,
    reason: Optional[str] = None,
    dettaglio_tecnico: str = "",
    level: str = "info",
) -> None:
    """Primary operator message — info/warning, never scary HARD FAIL dump."""
    msgs = calm_operator_messages(reason)
    primary = format_calm_primary(reason)
    if level == "warning":
        st.warning(primary)
    else:
        st.info(primary)
    st.caption(msgs["invito"])
    detail = (dettaglio_tecnico or "").strip()
    if detail:
        with st.expander(msgs["dettaglio_label"], expanded=False):
            st.code(detail[:4000])


def render_calm_token_fail_with_retry(
    *,
    reason: Optional[str] = None,
    dettaglio_tecnico: str = "",
    cta_key: str = "soap_token_fail_riprendi",
    cta_label: Optional[str] = None,
    on_riprendi: Optional[Callable[[], None]] = None,
    use_rianalizza_label: bool = False,
) -> bool:
    """
    Show calm stop UI + CTA. Returns True if the operator clicked Riprendi.
    If ``on_riprendi`` is set, it is invoked on click before returning True.
    """
    msgs = calm_operator_messages(reason)
    emit_calm_token_fail_banner(
        reason=reason,
        dettaglio_tecnico=dettaglio_tecnico,
        level="info",
    )
    label = cta_label or (
        msgs["cta_rianalizza"] if use_rianalizza_label else msgs["cta_riprendi"]
    )
    clicked = st.button(
        f"🔄 {label}",
        key=cta_key,
        type="primary",
        width="stretch",
        help="Riesegue l'analisi sullo stesso colloquio salvato.",
    )
    if clicked:
        if on_riprendi is not None:
            on_riprendi()
        return True
    return False


def maybe_render_from_risultati(
    risultati: Optional[Mapping[str, Any]],
    *,
    cta_key: str,
    on_riprendi: Optional[Callable[[], None]] = None,
    fallback_warning: Optional[str] = None,
) -> bool:
    """
    If risultati look like a token/truncation fail, render calm UI.
    Returns True if calm path handled the error (caller should skip scary dump).
    """
    if not isinstance(risultati, dict):
        return False
    soap = risultati.get("analisi_soap")
    errori = risultati.get("errori")
    reason = classify_token_fail_reason(soap=soap, errori=errori)
    if reason is None and not is_token_fail_calm_case(errori=errori, soap=soap):
        return False
    detail = ""
    if isinstance(soap, dict):
        detail = str(soap.get("_soap_hard_fail_detail") or "")
        reason = reason or str(soap.get("_soap_hard_fail_reason") or "") or None
    if not detail and errori:
        detail = "\n".join(str(x) for x in errori) if isinstance(errori, list) else str(errori)
    if fallback_warning:
        st.caption(fallback_warning)
    clicked = render_calm_token_fail_with_retry(
        reason=reason,
        dettaglio_tecnico=detail,
        cta_key=cta_key,
        on_riprendi=on_riprendi,
    )
    return True if not clicked else True  # always handled; click triggers callback
