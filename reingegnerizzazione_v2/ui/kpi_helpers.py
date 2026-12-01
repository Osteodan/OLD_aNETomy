from __future__ import annotations

import streamlit as st


def _estrai_phs_da_soap(soap_data):
    """Estrae PHS (salute percepita) da analisi SOAP. Ritorna float o None."""
    if not soap_data or not isinstance(soap_data, dict):
        return None
    assessment = soap_data.get("assessment") or {}
    if isinstance(assessment, str):
        try:
            import json

            assessment = json.loads(assessment)
        except Exception:
            return None
    raw = (
        (assessment or {}).get("phs")
        or (assessment or {}).get("vah")
        or (assessment or {}).get("vas_medio")
    )
    if raw is not None:
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass
    return None


def _estrai_priorita_da_soap(soap_data):
    """Estrae priorità clinica da SOAP.

    Ritorna ordine numerico per sort: 1=Urgente, 2=Alta, 3=Media, 4=Bassa.
    """
    if not soap_data or not isinstance(soap_data, dict):
        return 5
    assessment = soap_data.get("assessment") or {}
    if isinstance(assessment, str):
        try:
            import json

            assessment = json.loads(assessment)
        except Exception:
            return 5
    p = (assessment or {}).get("priorita_clinica") or (assessment or {}).get("priorita")
    if p is None:
        return 5
    if isinstance(p, (int, float)):
        try:
            return min(5, max(1, int(p)))
        except (TypeError, ValueError):
            return 5
    s = str(p).lower().strip()
    if "urgent" in s:
        return 1
    if "alt" in s or "high" in s:
        return 2
    if "med" in s or "media" in s:
        return 3
    if "bass" in s or "low" in s:
        return 4
    return 5


def _render_phs_sparkline(phs_values, *, height=36, width=100):
    """Renderizza sparkline PHS in modo tollerante agli errori."""
    if not phs_values or len(phs_values) < 2:
        st.caption("—")
        return
    try:
        import altair as alt
        import pandas as pd

        df = pd.DataFrame({"x": range(len(phs_values)), "PHS": phs_values})
        chart = (
            alt.Chart(df)
            .mark_line(color="#38bdf8", strokeWidth=2.5)
            .encode(
                x=alt.X(
                    "x:Q",
                    title=None,
                    axis=alt.Axis(labels=False, ticks=False, domainColor="#64748b"),
                ),
                y=alt.Y(
                    "PHS:Q",
                    title=None,
                    scale=alt.Scale(domain=[0, 10]),
                    axis=alt.Axis(labels=False, ticks=False, domainColor="#64748b"),
                ),
            )
            .properties(height=height, width=width, background="#334155")
            .configure_view(strokeWidth=0, cornerRadius=6)
        )
        st.altair_chart(chart, width="stretch")
    except Exception:
        st.caption("—")

