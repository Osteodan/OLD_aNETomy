"""
Helper Streamlit per piani prodotto (legge sessione; logica in core/application).
"""
from __future__ import annotations

from html import escape
from typing import Any, Dict, Mapping, Optional, Set

import streamlit as st

from application.entitlements import EntitlementsService
from core.cartella_prescrizione_templates import (
    resolve_cartella_template,
    template_meta as cartella_template_meta,
)
from core.product_entitlements import (
    ANAGRAFICA_MENU_ENTITLEMENTS,
    CLINICA_MENU_ENTITLEMENTS,
    DASHBOARD_TILE_ENTITLEMENTS,
    commercial_label,
    filter_menu_labels,
)


_svc = EntitlementsService()


def _user_dict() -> Dict[str, Any]:
    u = st.session_state.get("user")
    return dict(u) if isinstance(u, Mapping) else {}


def current_product_tier() -> str:
    u = _user_dict()
    return _svc.effective_tier(user_id=u.get("user_id"), user_dict=u)


def current_cartella_prescrizione_template() -> str:
    """Template PDF scheda/cartella per l'utente in sessione (default: standard)."""
    u = _user_dict()
    return resolve_cartella_template(user_dict=u, user_id=u.get("user_id"))


def current_cartella_prescrizione_meta() -> Dict[str, str]:
    return cartella_template_meta(current_cartella_prescrizione_template())


def current_entitlements_payload() -> Dict[str, Any]:
    u = _user_dict()
    tier = _svc.effective_tier(user_id=u.get("user_id"), user_dict=u)
    cache_key = f"entitlements_payload_{u.get('user_id')}_{tier}"
    cached = st.session_state.get(cache_key)
    if isinstance(cached, dict):
        return cached
    payload = _svc.payload_for_user(user_id=u.get("user_id"), user_dict=u)
    st.session_state[cache_key] = payload
    if st.session_state.get("user") is not None:
        st.session_state.user["product_tier"] = payload.get("product_tier")
    return payload


def session_can(entitlement_key: str) -> bool:
    u = _user_dict()
    return _svc.can(entitlement_key, user_id=u.get("user_id"), user_dict=u)


def filter_clinica_menu(items):
    tier = current_product_tier()
    return filter_menu_labels(tier, items, CLINICA_MENU_ENTITLEMENTS)


def filter_anagrafica_menu(items):
    tier = current_product_tier()
    return filter_menu_labels(tier, items, ANAGRAFICA_MENU_ENTITLEMENTS)


def dashboard_tile_allowed(tile_id: str) -> bool:
    key = DASHBOARD_TILE_ENTITLEMENTS.get(tile_id)
    if key is None:
        return True
    return session_can(key)


def render_plan_badge(*, compact: bool = True) -> None:
    """Badge piano nella sidebar (informativo)."""
    tier = current_product_tier()
    label = commercial_label(tier)
    if compact:
        st.caption(f"Piano: **{label}**")
    else:
        st.info(f"Piano attivo: **{label}** (`{tier}`)")


_ROLE_EXPLAIN: Dict[str, str] = {
    "admin": (
        "Gestisce account, documenti, fasi di progetto e impostazioni della piattaforma."
    ),
    "supervisore": (
        "Coordina operatori e segreteria della struttura; può gestire gli utenti collegati."
    ),
    "operatore": (
        "Lavora sui pazienti assegnati: colloqui, analisi e cartella, nei limiti del piano."
    ),
    "segreteria": (
        "Accesso tipico all’App Anagrafica (identità e consensi). Non tratta la cartella SOAP."
    ),
}

_PLAN_EXPLAIN: Dict[str, str] = {
    "base": (
        "**Base** — Clinica quotidiana essenziale + Anagrafica leggera.\n\n"
        "- **Clinica:** pazienti, nuovo colloquio, analisi SOAP, conferma codici, scale, "
        "validazione e prescrizione.\n"
        "- **Anagrafica:** elenco / nuovo paziente e consensi (senza Fatturazione, Sistema TS, Sistema FSE).\n"
        "- **Non include:** moduli strumentali (HRV, Myoton, PTF, posturale…), dati clinici avanzati "
        "(ematochimici, referti, score complessità) e strumenti admin di ricerca."
    ),
    "studio": (
        "**Studio** — tutto il piano Base **più** la gestione amministrativa Anagrafica.\n\n"
        "- **Anagrafica admin:** Fatturazione (documenti e incassi), Sistema TS, Sistema FSE, portale paziente.\n"
        "- **Clinica:** come Base (percorso visita quotidiano).\n"
        "- **Non include:** i moduli clinici/strumentali di ricerca della Completa."
    ),
    "completa": (
        "**Completa** — accesso pieno alla piattaforma.\n\n"
        "- Tutto Studio (clinica base + amministrazione Anagrafica).\n"
        "- **Più** moduli avanzati: dati strumentali (HRV, posturale, nodi, PTF, Myoton), "
        "monitoraggio clinico avanzato, apprendimenti AI, compliance, fasi, statistiche e report ricerca."
    ),
}

_APP_ACCESS_EXPLAIN: Dict[str, str] = {
    "clinica": "Può entrare nell’**App Clinica** (dati clinici / ricerca).",
    "anagrafica": "Può entrare nell’**App Anagrafica** (identità e adempimenti).",
    "entrambe": "Può entrare in **entrambe** le app (Clinica e Anagrafica).",
}


def _display_role_label(user: Mapping[str, Any]) -> str:
    ruolo = (user.get("ruolo") or "operatore").strip().lower()
    app_access = (user.get("app_access") or "clinica").strip().lower()
    if ruolo == "segreteria" or (ruolo == "operatore" and app_access == "anagrafica"):
        return "segreteria"
    tipo = (user.get("tipo_supervisore") or "").strip()
    if ruolo == "supervisore" and tipo:
        return f"supervisore ({tipo})"
    return ruolo


def render_mio_profilo_ruolo_e_piano(
    *,
    user_dict: Optional[Mapping[str, Any]] = None,
    user_id: Optional[int] = None,
) -> None:
    """Tre card ruolo / piano / accesso con azioni chiare."""
    from core.auth import AuthManager
    from core.config import Config
    from core.database import DatabaseManager
    from core.product_entitlements import (
        COMMERCIAL_LABELS,
        TIER_MONTHLY_EUR,
        TIER_ORDER,
        commercial_plan_option_label,
        commercial_price_eur,
        motivi_cambio_piano,
        tier_rank,
        unlock_bullets_between,
    )
    from ui import layout_kit

    u = dict(user_dict) if isinstance(user_dict, Mapping) else _user_dict()
    uid = user_id if user_id is not None else u.get("user_id")
    if uid is not None and "user_id" not in u:
        u["user_id"] = uid

    ruolo_raw = (u.get("ruolo") or "operatore").strip().lower()
    app_access = (u.get("app_access") or "clinica").strip().lower()
    ruolo_key = (
        "segreteria"
        if ruolo_raw == "segreteria" or (ruolo_raw == "operatore" and app_access == "anagrafica")
        else ruolo_raw
    )
    ruolo_label = _display_role_label(u)
    tier = _svc.effective_tier(user_id=uid, user_dict=u)
    plan_label = commercial_label(tier)
    app_access_label = {
        "clinica": "Solo Clinica",
        "anagrafica": "Solo Anagrafica",
        "entrambe": "Clinica + Anagrafica",
    }.get(app_access, app_access or "Solo Clinica")

    explain_key = f"profilo_explain_topic_{uid}"
    current = st.session_state.get(explain_key)
    can_gestione_utenti = ruolo_raw in ("supervisore", "admin")

    _flash_p = st.session_state.pop("_flash_piano_self_update", None)
    if _flash_p:
        st.success(_flash_p)

    layout_kit.ensure_styles()
    st.markdown(
        """
        <style>
        .anet-prof-chip-card .k {
          font-size: 0.62rem; letter-spacing: 0.07em; text-transform: uppercase;
          opacity: 0.62; font-weight: 600; margin: 0 0 0.14rem 0; line-height: 1.1;
        }
        .anet-prof-chip-card .v {
          font-size: 0.95rem; font-weight: 650; line-height: 1.25; margin: 0 0 0.35rem 0;
        }
        .anet-prof-chip-card.ruolo { border-left: 3px solid #2E86AB; padding-left: 0.55rem; }
        .anet-prof-chip-card.piano { border-left: 3px solid #20c997; padding-left: 0.55rem; }
        .anet-prof-chip-card.accesso { border-left: 3px solid #e9a825; padding-left: 0.55rem; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns(3, gap="small")
    with c1:
        with st.container(border=True):
            st.markdown(
                f'<div class="anet-prof-chip-card ruolo"><p class="k">Ruolo</p>'
                f'<p class="v">{escape(ruolo_label)}</p></div>',
                unsafe_allow_html=True,
            )
            if st.button(
                "Chiudi" if current == "ruolo" else "Dettaglio ruolo",
                key=f"profilo_chip_ruolo_{uid}",
                width="stretch",
                type="secondary",
            ):
                st.session_state[explain_key] = None if current == "ruolo" else "ruolo"
                st.rerun()
    with c2:
        with st.container(border=True):
            st.markdown(
                f'<div class="anet-prof-chip-card piano"><p class="k">Piano</p>'
                f'<p class="v">{escape(plan_label)}</p></div>',
                unsafe_allow_html=True,
            )
            if st.button(
                "Chiudi" if current == "piano" else "Aggiorna piano",
                key=f"profilo_chip_piano_{uid}",
                width="stretch",
                type="secondary",
            ):
                st.session_state[explain_key] = None if current == "piano" else "piano"
                st.rerun()
    with c3:
        with st.container(border=True):
            st.markdown(
                f'<div class="anet-prof-chip-card accesso"><p class="k">Accesso</p>'
                f'<p class="v">{escape(app_access_label)}</p></div>',
                unsafe_allow_html=True,
            )
            _acc_btn = (
                "Gestione utenti"
                if can_gestione_utenti
                else ("Chiudi" if current == "accesso" else "Info accesso")
            )
            if st.button(
                _acc_btn,
                key=f"profilo_chip_accesso_{uid}",
                width="stretch",
                type="secondary",
            ):
                if can_gestione_utenti and ruolo_raw == "supervisore":
                    st.session_state[explain_key] = None
                    layout_kit.request_profilo_nav("Gestione utenti")
                    st.rerun()
                elif can_gestione_utenti and ruolo_raw == "admin":
                    # Admin: la pagina è già Gestione utenti — apri tab Utenti se presente
                    st.session_state[explain_key] = None
                    st.session_state["admin_nav_prefer"] = "Utenti"
                    st.rerun()
                else:
                    st.session_state[explain_key] = (
                        None if current == "accesso" else "accesso"
                    )
                    st.rerun()

    topic = st.session_state.get(explain_key)
    if topic == "ruolo":
        with st.container(border=True):
            layout_kit.preview_head("Ruolo", _display_role_label(u))
            st.caption(_ROLE_EXPLAIN.get(ruolo_key, _ROLE_EXPLAIN["operatore"]))
            if ruolo_raw == "supervisore" and (u.get("tipo_supervisore") or "").strip():
                st.caption(f"Tipo assegnato: {u.get('tipo_supervisore')}")
    elif topic == "piano":
        st.caption(
            f"Piano attuale: **{plan_label}** ({commercial_price_eur(tier)} €/mese, IVA esclusa). "
            "La richiesta va all’**amministratore**: il piano cambia solo dopo approvazione."
        )
        with st.container(border=True):
            layout_kit.preview_head("Richiesta cambio piano", "Invio all’admin")
            _opts = [commercial_plan_option_label(t) for t in TIER_ORDER]
            _idx = TIER_ORDER.index(tier) if tier in TIER_ORDER else len(TIER_ORDER) - 1
            nuovo_opt = st.selectbox(
                "Piano richiesto",
                _opts,
                index=_idx,
                key=f"profilo_richiesta_piano_sel_{uid}",
            )
            piano_a = next(
                (t for t in TIER_ORDER if commercial_plan_option_label(t) == nuovo_opt),
                None,
            )
            rank_da = tier_rank(tier)
            rank_a = tier_rank(piano_a) if piano_a else rank_da
            unlocks = unlock_bullets_between(tier, piano_a) if piano_a else []
            motivi = motivi_cambio_piano(tier, piano_a) if piano_a else []

            if piano_a is None or rank_a == rank_da:
                st.info("Seleziona un piano **diverso** da quello attuale per compilare il questionario.")
                direzione = "invariato"
            elif rank_a > rank_da:
                direzione = "upgrade"
                st.caption("⬆️ Aumento piano")
                if unlocks:
                    st.caption("Con questo passaggio sblocchi: **" + "** · **".join(unlocks) + "**.")
                motivo = st.radio(
                    "Perché vuoi salire di piano?",
                    motivi,
                    key=f"profilo_richiesta_piano_motivo_up_{uid}_{piano_a}",
                    horizontal=True,
                )
                tempistica = st.radio(
                    "Quando ti servirebbe?",
                    ["Subito", "Entro 30 giorni", "Senza urgenza"],
                    key=f"profilo_richiesta_piano_temp_up_{uid}",
                    horizontal=True,
                )
                dettaglio = st.text_input(
                    "Nota (facoltativa)",
                    key=f"profilo_richiesta_piano_det_up_{uid}",
                    placeholder="Es. serve TS entro fine mese…",
                )
            else:
                direzione = "downgrade"
                st.caption("⬇️ Riduzione piano")
                lascia = unlock_bullets_between(piano_a, tier)
                if lascia:
                    st.caption(
                        "Con questo passaggio rinunci a: **" + "** · **".join(lascia) + "**."
                    )
                motivo = st.radio(
                    "Perché vuoi scendere di piano?",
                    motivi,
                    key=f"profilo_richiesta_piano_motivo_dn_{uid}_{piano_a}",
                    horizontal=True,
                )
                soddisfazione = st.radio(
                    "Soddisfazione complessiva?",
                    ["Alta", "Media", "Bassa"],
                    key=f"profilo_richiesta_piano_soddisf_dn_{uid}",
                    horizontal=True,
                )
                dettaglio = st.text_input(
                    "Nota (facoltativa)",
                    key=f"profilo_richiesta_piano_det_dn_{uid}",
                    placeholder="Cosa potremmo migliorare?",
                )

            can_send = direzione in ("upgrade", "downgrade") and bool(motivi)
            if can_send and st.button(
                "Invia richiesta all’amministratore",
                key=f"profilo_richiesta_piano_ok_{uid}",
                type="primary",
            ):
                if direzione == "upgrade":
                    risposte = {
                        "direzione": "upgrade",
                        "motivo": motivo,
                        "tempistica": tempistica,
                        "sblocchi": unlocks,
                        "dettaglio": (dettaglio or "").strip(),
                    }
                else:
                    risposte = {
                        "direzione": "downgrade",
                        "motivo": motivo,
                        "soddisfazione": soddisfazione,
                        "rinunce": unlock_bullets_between(piano_a, tier),
                        "dettaglio": (dettaglio or "").strip(),
                    }
                auth = AuthManager(DatabaseManager(Config.DB_PATH))
                ok, msg = auth.richiedi_piano_abbonamento(
                    uid, piano_a, risposte=risposte
                )
                if ok:
                    st.session_state["_flash_piano_self_update"] = msg
                    st.session_state[explain_key] = None
                    st.rerun()
                else:
                    st.warning(msg)
            st.markdown(
                "| Piano | Canone | Clinica | Anagrafica |\n"
                "|-------|--------|---------|------------|\n"
                f"| **Base** | **{TIER_MONTHLY_EUR['base']} €/mese** | SOAP, codici, scale | Light |\n"
                f"| **Studio** | **{TIER_MONTHLY_EUR['studio']} €/mese** | Come Base | + Fatt./TS/FSE |\n"
                f"| **Completa** | **{TIER_MONTHLY_EUR['completa']} €/mese** | + ricerca | Come Studio |"
            )
            st.caption(
                "Quote indicative IVA esclusa · pagamento offline dopo approvazione admin."
            )
        try:
            auth_h = AuthManager(DatabaseManager(Config.DB_PATH))
            hist = auth_h.get_richieste_piano_abbonamento(limit=3, user_id=uid)
            if hist:
                st.caption(
                    "Ultime richieste: "
                    + " · ".join(
                        f"{(h.get('data_richiesta') or '')[:16]} → "
                        f"**{COMMERCIAL_LABELS.get(h.get('piano_a'), h.get('piano_a'))}** "
                        f"({h.get('stato')})"
                        for h in hist
                    )
                )
        except Exception:
            pass
    elif topic == "accesso":
        with st.container(border=True):
            layout_kit.preview_head("Accesso", app_access_label)
            st.caption(_APP_ACCESS_EXPLAIN.get(app_access, _APP_ACCESS_EXPLAIN["clinica"]))
            if can_gestione_utenti:
                st.caption("Imposta Solo Clinica / Solo Anagrafica / Clinica + Anagrafica sugli account in Gestione utenti.")
            else:
                st.caption("Lo imposta il supervisore o l’amministratore.")


def render_upgrade_info(entitlement_key: str, *, feature_name: Optional[str] = None) -> None:
    name = feature_name or entitlement_key
    tier = current_product_tier()
    st.warning(
        f"**{name}** non è inclusa nel piano **{commercial_label(tier)}**. "
        "Passa a un piano superiore (Studio o Completa) o chiedi all'amministratore di attivare il flag."
    )
