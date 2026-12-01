"""Cache leggere per timeline/meta colloqui (senza grezzo/step1)."""

from __future__ import annotations


def invalidate_cache_meta_colloqui(paziente_id) -> None:
    """Invalida meta colloqui + timeline analisi in session_state."""
    if not paziente_id:
        return
    try:
        import streamlit as st

        for k in (
            f"colloqui_meta_{paziente_id}",
            f"colloqui_meta_{paziente_id}_time",
            f"analisi_timeline_{paziente_id}",
            f"analisi_timeline_{paziente_id}_time",
            # chiavi legacy numerazione progressiva (se presenti)
            f"numeri_colloquio_{paziente_id}",
            f"numeri_colloquio_{paziente_id}_time",
        ):
            st.session_state.pop(k, None)
    except Exception:
        pass
