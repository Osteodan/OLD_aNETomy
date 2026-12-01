# -*- coding: utf-8 -*-
"""Pannello «Profilo paziente»: percorso clinico + dati antropometrici.

Accessibile dalla barra dashboard. In Nuovo Colloquio il profilo si conferma
solo in fase di analisi (gate pre-AI), non come sezione della pagina colloquio.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

import streamlit as st

from ui.page_state import PAGINA_DASHBOARD_PAZIENTE

KEY_MOSTRA_PROFILO_PAZIENTE = "mostra_profilo_paziente"


def apri_profilo_paziente_su_dashboard(paziente_id: Any) -> None:
    """Torna alla dashboard e apre il pannello Profilo paziente."""
    if paziente_id:
        st.session_state["paziente_corrente"] = paziente_id
    st.session_state[KEY_MOSTRA_PROFILO_PAZIENTE] = True
    st.session_state.pagina_corrente = PAGINA_DASHBOARD_PAZIENTE
    st.rerun()


def chiudi_profilo_paziente() -> None:
    st.session_state[KEY_MOSTRA_PROFILO_PAZIENTE] = False


def profilo_paziente_richiesto() -> bool:
    return bool(st.session_state.get(KEY_MOSTRA_PROFILO_PAZIENTE))


def _bmi(peso: Any, altezza: Any) -> str:
    try:
        p = float(peso) if peso not in (None, "") else None
        a = float(altezza) if altezza not in (None, "") else None
        if not p or not a or a <= 0:
            return "N/D"
        return f"{p / ((a / 100.0) ** 2):.1f}"
    except (TypeError, ValueError):
        return "N/D"


def render_riepilogo_percorso_compatto(
    analisi_model: Any,
    paziente_id: Any,
    *,
    key_suffix: str = "nc",
    risolvi_analisi: Optional[Callable[[Any], Any]] = None,
) -> None:
    """Card compatta (Nuovo Colloquio): stato profilo + vai a Profilo paziente."""
    from core.percorso_clinico_profilo import snapshot_profilo_per_ui

    snap = None
    analisi = None
    try:
        if risolvi_analisi:
            analisi = risolvi_analisi(paziente_id)
        elif analisi_model and hasattr(analisi_model, "get_analisi_paziente"):
            lista = analisi_model.get_analisi_paziente(paziente_id) or []
            analisi = lista[0] if lista and isinstance(lista[0], dict) else None
        if analisi:
            soap = analisi.get("analisi_soap") or {}
            if isinstance(soap, str):
                import json

                try:
                    soap = json.loads(soap)
                except Exception:
                    soap = {}
            step1 = None
            try:
                from core.cmr_supervisione import carica_step1_parsed_unificato

                step1 = carica_step1_parsed_unificato(
                    clinical_source_json=analisi.get("clinical_source_json"),
                )
            except Exception:
                step1 = None
            snap = snapshot_profilo_per_ui(step1, soap)
    except Exception:
        snap = None

    with st.container(border=True):
        st.markdown("##### 👤 Profilo paziente")
        if snap:
            st.caption(
                f"**Percorso:** {snap.get('etichetta_profilo') or '—'} · "
                f"**Natura:** {snap.get('etichetta_natura') or '—'}"
            )
        else:
            st.caption("Nessuna analisi ancora — il profilo si definisce dopo la prima seduta.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button(
                "🧭 Apri Profilo paziente",
                key=f"apri_profilo_paziente_{key_suffix}_{paziente_id}",
                use_container_width=True,
                help="Apre in dashboard: percorso clinico + dati antropometrici.",
            ):
                apri_profilo_paziente_su_dashboard(paziente_id)
        with c2:
            st.caption("Modifica profilo e antropometria nella dashboard.")


def render_blocco_antropometrici(
    paziente: dict,
    *,
    bmi_fn: Optional[Callable[[Any, Any], str]] = None,
    key_suffix: str = "",
    on_modifica: Optional[Callable[[], None]] = None,
    include_anagrafica_links: bool = True,
) -> None:
    """Sezione dati visita / antropometrici (senza percorso).

    Con ``include_anagrafica_links=False`` restano solo lettura + modifica
    antropometria (i link Anagrafica stanno in Gestione, senza doppioni).
    """
    from core.config import Config
    from core.session_transfer import append_session_query_param
    from core.streamlit_compat import link_button_compat

    calc = bmi_fn or _bmi
    paziente_id = paziente.get("id")
    st.subheader("👤 Dati visita e antropometrici")
    col_anag1, col_anag2 = st.columns(2)
    with col_anag1:
        st.markdown("### 📋 Informazioni Personali")
        st.write(f"**Codice Paziente:** `{paziente.get('id')}`")
        st.write(f"**Data Registrazione:** {paziente.get('data_registrazione', 'N/D')}")
        st.write(f"**Data Ultima Visita:** {paziente.get('data_visita', 'Non specificata')}")
        eta_val = f"{paziente['eta']} anni" if paziente.get("eta") else "Non specificata"
        st.write(f"**Età:** {eta_val}")
        st.write(f"**Sesso:** {paziente.get('sesso', 'Non specificato')}")
    with col_anag2:
        st.markdown("### ⚖️ Parametri Antropometrici")
        peso_val = f"{paziente['peso']} kg" if paziente.get("peso") else "Non specificato"
        st.write(f"**Peso:** {peso_val}")
        altezza_val = (
            f"{paziente['altezza']} cm" if paziente.get("altezza") else "Non specificata"
        )
        st.write(f"**Altezza:** {altezza_val}")
        st.write(f"**BMI (kg/m²):** {calc(paziente.get('peso'), paziente.get('altezza'))}")

    # Note cliniche / anamnesi profilo: nascoste (non affidabili → SOAP S).
    # L’anamnesi in S resta dal percorso colloquio/analisi.

    st.markdown("---")
    _k = f"modifica_anagrafica_btn_{key_suffix}" if key_suffix else "modifica_anagrafica_btn"
    if st.button(
        "📝 Modifica dati antropometrici",
        key=_k,
        use_container_width=True,
    ):
        if on_modifica:
            on_modifica()
        else:
            from reingegnerizzazione_v2.ui.dashboard_state import KEY_MODIFICA_PAZIENTE

            st.session_state[KEY_MODIFICA_PAZIENTE] = True
            st.rerun()

    if not include_anagrafica_links:
        return

    st.markdown("---")
    st.caption("Scheda anagrafica (identità / documenti)")
    base_anag = (Config.ANAGRAFICA_APP_URL or "").strip().rstrip("/")
    if not base_anag:
        base_anag = "http://localhost:8502"
    if ":8501" in base_anag:
        base_anag = base_anag.replace(":8501", ":8502").rstrip("/")
    from urllib.parse import quote

    anagrafica_url = f"{base_anag}?codice={quote(str(paziente_id))}"
    anagrafica_url = append_session_query_param(
        anagrafica_url, st.session_state.get("session_token")
    )
    try:
        from services.anagrafica_bridge import AnagraficaBridge

        ha_anag = AnagraficaBridge(
            Config.DB_PATH, Config.ANAGRAFICA_DB_PATH
        ).verifica_codice_paziente_anagrafica(str(paziente_id))
    except Exception:
        ha_anag = False
    fase_p = (paziente.get("fase_progetto") or "Fase 1").strip()
    if ha_anag:
        link_button_compat(
            "🔗 Apri App Anagrafica",
            url=anagrafica_url,
            help="Apri l'app anagrafica sulla scheda di questo paziente",
            open_in_new_tab=False,
        )
        st.caption("Scheda anagrafica già presente per questo codice.")
    elif fase_p == "Fase 1":
        st.caption(
            "**Solo se manca l’anagrafica:** stesso codice P- e stessa sessione Clinica; "
            "in Anagrafica salvi i dati identificativi sul codice **già usato in Clinica**."
        )
        link_button_compat(
            "➕ Completa scheda in Anagrafica (stesso codice Clinica)",
            url=anagrafica_url,
            help="Apre l'Anagrafica su «Nuovo paziente» con questo codice P- precompilato",
            open_in_new_tab=False,
        )
    else:
        st.caption(
            "**Solo se manca l’anagrafica:** in Fase 2 possono servire consensi "
            "registrati in Clinica prima del salvataggio."
        )
        link_button_compat(
            "🔗 App Anagrafica (nuovo da codice)",
            url=anagrafica_url,
            help="Apre l'Anagrafica per creare la scheda; si applicano i controlli Fase 2.",
            open_in_new_tab=False,
        )


def render_blocco_anagrafica_gestione(paziente: dict, *, key_suffix: str = "") -> None:
    """Solo link Anagrafica (per popover Gestione) — bottone ben visibile."""
    from core.config import Config
    from core.session_transfer import append_session_query_param
    from core.streamlit_compat import link_button_compat
    from urllib.parse import quote

    paziente_id = paziente.get("id")
    base_anag = (Config.ANAGRAFICA_APP_URL or "").strip().rstrip("/") or "http://localhost:8502"
    if ":8501" in base_anag:
        base_anag = base_anag.replace(":8501", ":8502").rstrip("/")
    anagrafica_url = append_session_query_param(
        f"{base_anag}?codice={quote(str(paziente_id))}",
        st.session_state.get("session_token"),
    )
    try:
        from services.anagrafica_bridge import AnagraficaBridge

        ha_anag = AnagraficaBridge(
            Config.DB_PATH, Config.ANAGRAFICA_DB_PATH
        ).verifica_codice_paziente_anagrafica(str(paziente_id))
    except Exception:
        ha_anag = False
    fase_p = (paziente.get("fase_progetto") or "Fase 1").strip()
    _ = key_suffix  # riservato per eventuali key widget future
    _link_kw = dict(open_in_new_tab=False, type="primary", width="stretch")
    if ha_anag:
        st.caption("Scheda anagrafica già presente per questo codice.")
        link_button_compat(
            "🔗 Torna in Anagrafica",
            url=anagrafica_url,
            help="Apri l'app anagrafica sulla scheda di questo paziente",
            **_link_kw,
        )
    elif fase_p == "Fase 1":
        st.caption(
            "Codice in Clinica senza scheda Anagrafica: completa con la stessa sessione."
        )
        link_button_compat(
            "➕ Completa scheda Anagrafica",
            url=anagrafica_url,
            help="Nuovo record anagrafico collegato a questo codice",
            **_link_kw,
        )
    else:
        st.caption("Scheda Anagrafica mancante (in Fase 2 possono servire i consensi).")
        link_button_compat(
            "🔗 Anagrafica (nuovo da codice)",
            url=anagrafica_url,
            help="Controlli Fase 2 su consensi possono applicarsi al salvataggio",
            **_link_kw,
        )
