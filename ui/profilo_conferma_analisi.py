# -*- coding: utf-8 -*-
"""Conferma profilo percorso **prima** dell'analisi AI completa.

Dopo il salvataggio del colloquio il sistema propone un profilo; l'operatore
conferma o corregge, poi parte l'analisi con il profilo già salvato sulla seduta.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

import streamlit as st

from core.percorso_clinico_profilo import (
    deserializza_profilo_colloquio,
    etichetta_natura,
    etichetta_profilo,
    help_profilo,
    natura_ui_key,
    risolvi_profilo_e_natura,
    serializza_profilo_colloquio,
    snapshot_da_payload_colloquio,
)
from core.seduta_percorso_clinico import (
    NaturaPresentazioneSeduta,
    TipoSedutaPercorso,
)

KEY_PROFILO_ANALISI_PENDING = "_profilo_analisi_pending"


def proponi_profilo_pre_analisi(
    testo_colloquio: str,
    *,
    ha_sedute_precedenti: bool,
    profilo_colloquio_json: Any = None,
    step1_parsed: Any = None,
    motivo_baseline: Optional[list] = None,
    giorni_da_seduta_precedente: Optional[int] = None,
) -> Dict[str, Any]:
    """Proposta profilo da JSON seduta (se già impostato) oppure Step 1 / classificazione."""
    snap = snapshot_da_payload_colloquio(
        deserializza_profilo_colloquio(profilo_colloquio_json)
    )
    if snap:
        snap["già_impostato"] = True
        # Se non c'è override salvato, precompila col detector (operatore può correggere)
        if snap.get("sorgente_input") in (None, "", "auto"):
            try:
                from core.resoconto_clinico import proponi_resoconto_da_testo

                sug = proponi_resoconto_da_testo(testo_colloquio or "")
                snap["sorgente_input"] = sug.get("sorgente_input") or "auto"
                if snap.get("profilo_resoconto") in (None, "", "auto"):
                    snap["profilo_resoconto"] = sug.get("profilo_resoconto") or "auto"
            except Exception:
                snap.setdefault("sorgente_input", "auto")
                snap.setdefault("profilo_resoconto", "auto")
        return snap

    step1 = step1_parsed if isinstance(step1_parsed, dict) else {}
    if not motivo_baseline and step1.get("_motivo_baseline_percorso"):
        motivo_baseline = step1.get("_motivo_baseline_percorso")
    if giorni_da_seduta_precedente is None and step1.get("_giorni_da_seduta_precedente") is not None:
        giorni_da_seduta_precedente = step1.get("_giorni_da_seduta_precedente")

    tipo, natura, fonte = risolvi_profilo_e_natura(
        step1 or None,
        None,
        testo_colloquio=testo_colloquio or "",
        ha_sedute_precedenti=bool(ha_sedute_precedenti),
    )
    n_ui = natura_ui_key(tipo, natura, step1=step1 or None)
    out = {
        "tipo": tipo.value,
        "natura": natura.value,
        "natura_ui": n_ui,
        "fonte": fonte,
        "etichetta_profilo": etichetta_profilo(tipo),
        "etichetta_natura": etichetta_natura(
            n_ui if n_ui == "episodio_isolato" else natura
        ),
        "help": help_profilo(tipo),
        "già_impostato": False,
    }
    try:
        from core.resoconto_clinico import proponi_resoconto_da_testo

        out.update(proponi_resoconto_da_testo(testo_colloquio or ""))
    except Exception:
        out.setdefault("sorgente_input", "auto")
        out.setdefault("profilo_resoconto", "auto")
    return out


def render_readiness_avvisi_colloquio(
    colloquio: Optional[Dict[str, Any]],
) -> bool:
    """
    Banner Streamlit grezzo/Step1 prima dell'analisi.
    Ritorna True se l'analisi è bloccata (grezzo assente/non utilizzabile).
    """
    if not colloquio:
        st.error(
            "**Trascrizione assente** — carica o incolla il dialogo ASR grezzo "
            "prima di avviare l'analisi."
        )
        return True
    try:
        from core.colloquio_readiness import diagnostica_readiness_colloquio

        readiness = diagnostica_readiness_colloquio(colloquio)
    except Exception:
        return False
    for av in readiness.get("avvisi") or []:
        titolo = str(av.get("titolo") or "").strip()
        msg = str(av.get("messaggio") or "").strip()
        azione = str(av.get("azione") or "").strip()
        testo = f"**{titolo}** — {msg}" if titolo else msg
        if azione:
            testo = f"{testo}\n\n_{azione}_"
        livello = str(av.get("livello") or "warn").lower()
        if livello == "err":
            st.error(testo)
        else:
            st.warning(testo)
    return bool(readiness.get("blocca_analisi"))


def render_gate_conferma_profilo(
    pending: Dict[str, Any],
    *,
    key_suffix: str = "gate",
    colloquio: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """
    UI di conferma. Ritorna:
      ``conferma`` | ``annulla`` | ``None`` (ancora in attesa di click).
    """
    if not isinstance(pending, dict):
        return None
    proposta = pending.get("proposta") or {}
    cid = pending.get("colloquio_id")
    if colloquio is None and pending.get("colloquio"):
        colloquio = pending.get("colloquio")
    blocca = render_readiness_avvisi_colloquio(colloquio) if colloquio else False
    st.warning(
        "**Prima di analizzare** conferma due cose separate: "
        "(1) che testo è, (2) dove sta nel percorso di cura."
    )
    with st.container(border=True):
        gia = bool(proposta.get("già_impostato"))
        fonte = "già impostato da te" if gia else "proposto dal sistema"
        st.caption(f"Fonte: {fonte} · colloquio `{cid}`")

        # --- 1) Forma del testo (prima: è ciò che confonde di meno) ---
        try:
            from core.resoconto_clinico import (
                PROFILO_RESOCONTO_AUTO,
                SORGENTE_AUTO,
                SORGENTE_COLLOQUIO,
                SORGENTE_RESOCONTO,
                etichetta_profilo_resoconto_ui,
                etichetta_sorgente_input,
            )

            st.markdown("##### 1 · Che testo stai analizzando?")
            st.caption(
                "Forma del testo (dialogo paziente vs dettatura terapista) — "
                "non è il ruolo nel percorso di cura."
            )
            sorg_opts = [SORGENTE_AUTO, SORGENTE_RESOCONTO, SORGENTE_COLLOQUIO]
            sorg_cur = proposta.get("sorgente_input") or pending.get("sorgente_input") or SORGENTE_AUTO
            if sorg_cur not in sorg_opts:
                sorg_cur = SORGENTE_AUTO
            sorg_scelta = st.selectbox(
                "Forma del testo",
                options=sorg_opts,
                index=sorg_opts.index(sorg_cur),
                format_func=etichetta_sorgente_input,
                key=f"conferma_sorgente_input_{cid}_{key_suffix}",
            )
            prof_opts = [
                PROFILO_RESOCONTO_AUTO,
                "singola_seduta",
                "ciclo_percorso",
            ]
            if sorg_scelta != SORGENTE_COLLOQUIO:
                prof_cur = (
                    proposta.get("profilo_resoconto")
                    or pending.get("profilo_resoconto")
                    or PROFILO_RESOCONTO_AUTO
                )
                if prof_cur not in prof_opts:
                    prof_cur = PROFILO_RESOCONTO_AUTO
                prof_scelta = st.selectbox(
                    "Se è un resoconto, di cosa parla?",
                    options=prof_opts,
                    index=prof_opts.index(prof_cur),
                    format_func=etichetta_profilo_resoconto_ui,
                    key=f"conferma_profilo_resoconto_{cid}_{key_suffix}",
                    help=(
                        "Una sola seduta = cartella della visita di oggi. "
                        "Intero ciclo = arco mesi/anni + stato odierno."
                    ),
                )
            else:
                prof_scelta = PROFILO_RESOCONTO_AUTO
        except Exception:
            sorg_scelta = "auto"
            prof_scelta = "auto"

        # --- 2) Ruolo nel percorso ---
        st.markdown("##### 2 · Dove si colloca nel percorso di cura?")
        st.caption(
            "Indipendente dal punto 1: prima visita, prosecuzione, manutenzione, ecc."
        )
        vals = [e.value for e in TipoSedutaPercorso]
        labels = {e.value: etichetta_profilo(e) for e in TipoSedutaPercorso}
        cur = proposta.get("tipo") if proposta.get("tipo") in vals else (
            vals[1] if len(vals) > 1 else vals[0]
        )
        scelta = st.selectbox(
            "Ruolo nel percorso",
            options=vals,
            index=vals.index(cur),
            format_func=lambda v: labels.get(v, v),
            key=f"conferma_profilo_sel_{cid}_{key_suffix}",
            help=proposta.get("help") or "Guida S/A e continuità clinica.",
        )
        _sv_default = bool(
            proposta.get("solo_valutazione")
            or pending.get("solo_valutazione")
        )
        solo_val = st.checkbox(
            "Solo Valutazione (scheda Prescrizione)",
            value=_sv_default,
            key=f"conferma_solo_val_{cid}_{key_suffix}",
            help=(
                "Step 2 dedicato: assembla la scheda Prescrizione da interventi/terapie "
                "del colloquio (senza codifica ICD/DS completa)."
            ),
        )
        if solo_val:
            st.caption(
                "Ideale per inquadramento + passaggio al collega: PDF Prescrizione."
            )

        c1, c2 = st.columns(2)
        with c1:
            if st.button(
                "✅ Conferma e avvia analisi",
                key=f"conferma_profilo_ok_{cid}_{key_suffix}",
                type="primary",
                use_container_width=True,
                disabled=blocca,
            ):
                pending["_scelta_operatore"] = scelta
                pending["_solo_valutazione"] = bool(solo_val)
                pending["_sorgente_input"] = sorg_scelta
                pending["_profilo_resoconto"] = prof_scelta
                return "conferma"
        with c2:
            if st.button(
                "✕ Annulla analisi",
                key=f"conferma_profilo_no_{cid}_{key_suffix}",
                use_container_width=True,
            ):
                return "annulla"
    return None


def applica_scelta_a_pending(
    pending: Dict[str, Any],
    scelta_tipo: str,
    *,
    solo_valutazione: Optional[bool] = None,
    tipo_seduta_precedente: Any = None,
    step1_parsed: Any = None,
    sorgente_input: Optional[str] = None,
    profilo_resoconto: Optional[str] = None,
) -> Dict[str, Any]:
    """Aggiorna pending con tipo scelto e JSON da salvare sul colloquio."""
    try:
        from core.s_riapertura_segregation import (
            normalizza_riattivazione_senza_manutenzione,
        )

        scelta_tipo = str(
            normalizza_riattivazione_senza_manutenzione(
                scelta_tipo,
                tipo_precedente=tipo_seduta_precedente,
                step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
            )
            or scelta_tipo
        )
    except Exception:
        pass
    tipo = TipoSedutaPercorso(scelta_tipo)
    # Riapertura piano = nuovo motivo clinico (non continuità sul filo N-1).
    if tipo in (
        TipoSedutaPercorso.NUOVA_VALUTAZIONE,
        TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE,
    ):
        natura = NaturaPresentazioneSeduta.NUOVO_SINTOMO
    else:
        natura = NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO
        prev_n = (pending.get("proposta") or {}).get("natura")
        if prev_n in {e.value for e in NaturaPresentazioneSeduta}:
            natura = NaturaPresentazioneSeduta(str(prev_n))
    natura_ui = None
    if tipo == TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA and natura in (
        NaturaPresentazioneSeduta.NUOVO_SINTOMO,
        NaturaPresentazioneSeduta.MISTA,
    ):
        natura_ui = "episodio_isolato"
    if solo_valutazione is None:
        solo_valutazione = bool(
            pending.get("_solo_valutazione")
            or (pending.get("proposta") or {}).get("solo_valutazione")
        )
    if sorgente_input is None:
        sorgente_input = (
            pending.get("_sorgente_input")
            or (pending.get("proposta") or {}).get("sorgente_input")
            or "auto"
        )
    if profilo_resoconto is None:
        profilo_resoconto = (
            pending.get("_profilo_resoconto")
            or (pending.get("proposta") or {}).get("profilo_resoconto")
            or "auto"
        )
    pending["proposta"] = {
        "tipo": tipo.value,
        "natura": natura.value,
        "natura_ui": natura_ui or natura.value,
        "fonte": "operatore",
        "etichetta_profilo": etichetta_profilo(tipo),
        "etichetta_natura": etichetta_natura(natura_ui or natura),
        "help": help_profilo(tipo),
        "già_impostato": True,
        "solo_valutazione": bool(solo_valutazione),
        "sorgente_input": str(sorgente_input or "auto"),
        "profilo_resoconto": str(profilo_resoconto or "auto"),
    }
    pending["solo_valutazione"] = bool(solo_valutazione)
    pending["sorgente_input"] = str(sorgente_input or "auto")
    pending["profilo_resoconto"] = str(profilo_resoconto or "auto")
    pending["profilo_json"] = serializza_profilo_colloquio(
        tipo,
        natura,
        natura_ui=natura_ui,
        solo_valutazione=bool(solo_valutazione),
        sorgente_input=str(sorgente_input or "auto"),
        profilo_resoconto=str(profilo_resoconto or "auto"),
    )
    return pending
