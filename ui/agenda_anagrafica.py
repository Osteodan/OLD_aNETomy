# -*- coding: utf-8 -*-
"""Agenda segreteria in App Anagrafica — stessa fonte ``appuntamenti`` (DB clinica)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import streamlit as st

from services.appuntamenti_store import (
    OverlapError,
    RISPOSTA_PAZIENTE_LABEL,
    format_giorno_umano,
    get_preferenze_operatore,
    group_appuntamenti_by_day,
    is_giorno_lavorativo,
    mese_griglia_celle,
    mese_range,
    riepilogo_giorni_range,
    shift_mese,
    shift_settimana,
    settimana_lun_dom,
)


def _label_paziente(anagrafica_model, codice: str) -> str:
    if not codice or not anagrafica_model:
        return codice or "—"
    try:
        p = anagrafica_model.get_paziente_by_codice(codice)
    except Exception:
        p = None
    if not p:
        return codice
    parts = [p.get("cognome"), p.get("nome")]
    nome = " ".join(x for x in parts if x)
    return f"{nome} ({codice})" if nome else codice


def _cerca_anagrafica(anagrafica_model, q: str, *, limit: int = 20) -> List[Dict[str, Any]]:
    q = (q or "").strip()
    if not q or not anagrafica_model:
        return []
    if q.upper().startswith("P-"):
        row = anagrafica_model.get_paziente_by_codice(q.upper())
        return [row] if row else []
    seen = set()
    out: List[Dict[str, Any]] = []
    for kwargs in (
        {"cognome": q, "limit": limit},
        {"nome": q, "limit": limit},
        {"telefono": q, "limit": limit},
    ):
        try:
            rows = anagrafica_model.cerca_paziente(**kwargs) or []
        except Exception:
            rows = []
        for r in rows:
            pid = (r.get("codice_paziente") or "").strip()
            if not pid or pid in seen:
                continue
            seen.add(pid)
            out.append(r)
            if len(out) >= limit:
                return out
    return out


def _badge_risposta(r: Dict[str, Any]) -> str:
    rip = r.get("risposta_paziente")
    if not rip:
        return ""
    return RISPOSTA_PAZIENTE_LABEL.get(rip, rip)


class PaginaAgendaAnagrafica:
    """Vista giorno + CRUD base per segreteria/front-office."""

    def __init__(self, bridge, anagrafica_model, auth=None, paziente_model_clinica=None):
        self.bridge = bridge
        self.model = anagrafica_model
        self.auth = auth
        self.paziente_model_clinica = paziente_model_clinica

    @staticmethod
    def _parse_day(day: Any) -> date:
        if isinstance(day, date):
            return day
        try:
            return date.fromisoformat(str(day)[:10])
        except ValueError:
            return date.today()

    @staticmethod
    def _queue_giorno(day: Any) -> str:
        """
        Accoda cambio giorno per il prossimo run.
        Non tocca mai ``agenda_anag_date_input`` / ``agenda_anag_vista``
        (key widget — vietato dopo istanza).
        """
        iso = PaginaAgendaAnagrafica._parse_day(day).isoformat()
        st.session_state["agenda_anag_goto_giorno"] = iso
        return iso

    @staticmethod
    def _apply_giorno_before_widgets(day: Any) -> str:
        """Solo in ``_apply_pending_nav``: sync giorno + key date_input *prima* dei widget."""
        d = PaginaAgendaAnagrafica._parse_day(day)
        iso = d.isoformat()
        st.session_state["agenda_anag_giorno"] = iso
        st.session_state["agenda_anag_date_input"] = d
        return iso

    # Alias storico: sempre pending (mai scrivere key widget dopo istanza).
    _set_giorno_state = _queue_giorno

    def _apply_pending_nav(self) -> None:
        """Applica goto giorno/vista *prima* dei widget (evita StreamlitAPIException)."""
        goto_g = st.session_state.pop("agenda_anag_goto_giorno", None)
        if goto_g is None:
            goto_g = st.session_state.pop("agenda_anag_giorno_pending", None)
        goto_v = st.session_state.pop("agenda_anag_goto_vista", None)
        if goto_g:
            self._apply_giorno_before_widgets(goto_g)
        if goto_v in ("Giorno", "Settimana", "Mese"):
            st.session_state["agenda_anag_vista"] = goto_v

    @staticmethod
    def _goto_giorno(day_iso: str) -> None:
        """Navigazione da griglia mese/settimana → Giorno (pending, non tocca key radio/date)."""
        PaginaAgendaAnagrafica._queue_giorno(day_iso)
        st.session_state["agenda_anag_goto_vista"] = "Giorno"
        st.rerun()

    def mostra(self) -> None:
        # Critico: applicare pending PRIMA di st.radio(key="agenda_anag_vista")
        self._apply_pending_nav()

        st.markdown(
            """
            <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px;
                        border-left: 4px solid #20c997; margin-bottom: 16px;
                        border: 1px solid rgba(32, 201, 151, 0.35);">
                <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">📅 Agenda</h2>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if not self.bridge:
            st.error("Bridge non disponibile: impossibile caricare l’agenda.")
            return

        user = st.session_state.get("user") or {}
        uid = user.get("user_id")
        ops = self._operatori_agenda(uid)
        labels = ["Tutti"] + [f"{o['label']} (#{o['id']})" for o in ops]
        ids = [None] + [o["id"] for o in ops]
        cur_sel = st.session_state.get("agenda_anag_operatore")
        try:
            idx0 = ids.index(int(cur_sel)) if cur_sel not in (None, "", "tutti") else 0
        except (ValueError, TypeError):
            idx0 = 0
            if uid is not None:
                try:
                    idx0 = ids.index(int(uid))
                except ValueError:
                    idx0 = 0
        # selectbox: solo key + session state (niente index= dual-init)
        if (
            "agenda_anag_op_select" not in st.session_state
            or st.session_state.get("agenda_anag_op_select") not in labels
        ):
            st.session_state["agenda_anag_op_select"] = labels[idx0]
        sel = st.selectbox(
            "Agenda di",
            labels,
            key="agenda_anag_op_select",
        )
        oid = ids[labels.index(sel)] if sel in labels else None
        st.session_state["agenda_anag_operatore"] = oid if oid is not None else "tutti"

        # Giorno di riferimento (stringa) → seed della key date_input solo se assente
        giorno_default = st.session_state.get("agenda_anag_giorno") or date.today()
        if isinstance(giorno_default, str):
            try:
                giorno_default = date.fromisoformat(giorno_default[:10])
            except ValueError:
                giorno_default = date.today()
        elif not isinstance(giorno_default, date):
            giorno_default = date.today()

        # Radio / date_input: solo Session State (niente value=/index= insieme alla key)
        if "agenda_anag_vista" not in st.session_state:
            st.session_state["agenda_anag_vista"] = "Giorno"
        if "agenda_anag_date_input" not in st.session_state:
            st.session_state["agenda_anag_date_input"] = giorno_default
            st.session_state["agenda_anag_giorno"] = giorno_default.isoformat()

        vista = st.radio(
            "Vista",
            ["Giorno", "Settimana", "Mese"],
            horizontal=True,
            key="agenda_anag_vista",
            label_visibility="collapsed",
        )

        c_prev, c_day, c_next, c_oggi, c_new = st.columns(
            [1, 2, 1, 1, 1.2], vertical_alignment="center"
        )
        with c_prev:
            if st.button("◀", key="agenda_anag_prev", width="stretch"):
                cur = self._parse_day(st.session_state.get("agenda_anag_date_input"))
                if vista == "Settimana":
                    self._queue_giorno(shift_settimana(cur, -1))
                elif vista == "Mese":
                    self._queue_giorno(shift_mese(cur, -1))
                else:
                    self._queue_giorno(cur - timedelta(days=1))
                st.rerun()
        with c_day:
            # key only — nessun value= (evita warning Streamlit dual-init)
            giorno = st.date_input(
                "Data",
                key="agenda_anag_date_input",
                label_visibility="collapsed",
            )
            if isinstance(giorno, date):
                st.session_state["agenda_anag_giorno"] = giorno.isoformat()
            else:
                giorno = self._parse_day(st.session_state.get("agenda_anag_date_input"))
        with c_next:
            if st.button("▶", key="agenda_anag_next", width="stretch"):
                if vista == "Settimana":
                    self._queue_giorno(shift_settimana(giorno, 1))
                elif vista == "Mese":
                    self._queue_giorno(shift_mese(giorno, 1))
                else:
                    self._queue_giorno(giorno + timedelta(days=1))
                st.rerun()
        with c_oggi:
            if st.button("Oggi", key="agenda_anag_oggi", width="stretch"):
                self._queue_giorno(date.today())
                st.rerun()
        with c_new:
            if st.button("＋ Nuovo", key="agenda_anag_nuovo_btn", type="primary", width="stretch"):
                st.session_state["agenda_anag_mode"] = "nuovo"
                st.session_state.pop("agenda_anag_edit_id", None)
                st.rerun()

        # Seconda riga full-width: non dentro la colonna data (altrimenti sbilancia ‹ ›)
        st.caption(format_giorno_umano(giorno.isoformat()))

        day_s = giorno.isoformat()
        mode = st.session_state.get("agenda_anag_mode")
        edit_id = st.session_state.get("agenda_anag_edit_id")

        if mode == "nuovo":
            self._form_nuovo(day_s, operatore_id=oid or uid)
            return
        if mode == "edit" and edit_id:
            self._form_edit(int(edit_id))
            return
        if mode == "trattamenti":
            # Tutti → operatore corrente; altrimenti quello di «Agenda di»
            settings_oid = oid if oid is not None else uid
            self._gestisci_trattamenti(
                operatore_id=settings_oid,
                from_tutti=(oid is None),
            )
            return

        if st.button(
            "Impostazioni",
            key="agenda_anag_tratt_btn",
            width="stretch",
        ):
            st.session_state["agenda_anag_mode"] = "trattamenti"
            st.rerun()

        if vista == "Settimana":
            self._vista_settimana(giorno, operatore_id=oid)
            return
        if vista == "Mese":
            self._vista_mese(giorno, operatore_id=oid)
            return

        self._cerca_slot_voce(day_s, operatore_id=oid or uid)
        self._vista_giorno(day_s, operatore_id=oid)

    def _vista_giorno(self, day_s: str, *, operatore_id: Optional[int]) -> None:
        try:
            pack = self.bridge.agenda_giorno_timeline(day_s, operatore_id=operatore_id) or {}
        except Exception:
            pack = {}
        timeline = pack.get("timeline") or []
        conflitti = int(pack.get("conflitti") or 0)
        fascia = pack.get("fascia") or {}
        booked = [b for b in timeline if b.get("kind") != "free"]
        free_slots = [b for b in timeline if b.get("kind") == "free"]
        slot_inizi = pack.get("slot_inizi") or []
        finestre = pack.get("finestre_libere") or []
        dur_ui = int(pack.get("slot_durata_ui") or 60)
        if free_slots and not slot_inizi:
            from services.appuntamenti_store import espandi_liberi_in_inizi

            slot_inizi = espandi_liberi_in_inizi(free_slots, durata_minuti=dur_ui)
        st.markdown(f"**{format_giorno_umano(day_s)}**")
        lavorativo = True
        if operatore_id is not None and self.bridge.db_clinica_path:
            try:
                prefs = get_preferenze_operatore(
                    self.bridge.db_clinica_path, int(operatore_id)
                )
                lavorativo = is_giorno_lavorativo(prefs, day_s)
            except Exception:
                lavorativo = True
        st.caption(
            f"Fascia {fascia.get('inizio', '08:00')}–{fascia.get('fine', '20:00')}"
            + (f" · operatore #{operatore_id}" if operatore_id is not None else " · tutti")
        )
        if not lavorativo:
            if booked:
                st.caption("Giorno non lavorativo · orari liberi non proposti")
            else:
                st.info("Giorno non lavorativo — nessun orario libero proposto.")
        if conflitti > 0:
            st.warning(
                f"{conflitti} appuntament{'o' if conflitti == 1 else 'i'} sovrappost"
                f"{'o' if conflitti == 1 else 'i'} in questo giorno."
            )
        if booked:
            for block in booked:
                if block.get("kind") == "pausa":
                    et = block.get("etichetta") or "Pausa"
                    st.caption(
                        f"{block.get('ora')}  Pausa"
                        + (f" · {et}" if et != "Pausa" else "")
                        + f"  · {block.get('ora_fine') or ''}"
                    )
                else:
                    a = block.get("appt") or {}
                    self._row_busy_compact(a, block)
        else:
            st.info("Nessun appuntamento in questo giorno.")
            if st.button("+ Nuovo", key=f"agenda_empty_nuovo_{day_s}", width="stretch"):
                st.session_state["agenda_anag_mode"] = "nuovo"
                self._queue_giorno(day_s)
                st.rerun()

        if slot_inizi or free_slots:
            show_free = st.toggle(
                "Mostra orari liberi",
                value=False,
                key=f"agenda_toggle_free_{day_s}",
            )
            if show_free:
                if finestre:
                    st.caption(
                        "Libero "
                        + ", ".join(f"dalle {f.replace('–', ' alle ')}" for f in finestre)
                        + f" · {dur_ui} min"
                    )
                if slot_inizi:
                    # Griglia tap: orari, non gap da centinaia di minuti
                    n = len(slot_inizi)
                    cols_n = min(4, max(2, n))
                    for i in range(0, n, cols_n):
                        cols = st.columns(cols_n)
                        for j, col in enumerate(cols):
                            if i + j >= n:
                                break
                            s = slot_inizi[i + j]
                            ora = s.get("ora") or "09:00"
                            with col:
                                if st.button(
                                    ora,
                                    key=f"agenda_free_{ora}_{day_s}_{i+j}",
                                    width="stretch",
                                ):
                                    st.session_state["agenda_anag_mode"] = "nuovo"
                                    st.session_state["agenda_anag_ora_pref"] = ora
                                    self._queue_giorno(day_s)
                                    st.rerun()
                else:
                    st.caption(f"Nessun orario per visite da {dur_ui} min.")
        elif not booked:
            st.caption("Nessun orario libero.")

    def _vista_settimana(self, ref: date, *, operatore_id: Optional[int]) -> None:
        """Griglia 7 celle lun–dom (stile mese), tap → vista giorno."""
        start, end = settimana_lun_dom(ref)
        try:
            rows = self.bridge.list_appuntamenti_range(
                start.isoformat(),
                end.isoformat(),
                operatore_id=operatore_id,
            )
        except Exception:
            rows = []
        by_day = group_appuntamenti_by_day(rows)
        wd_it = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")
        st.caption(
            f"Settimana {start.strftime('%d/%m')} – {end.strftime('%d/%m')}"
            + (f" · op. #{operatore_id}" if operatore_id is not None else " · tutti")
        )
        st.markdown(
            "<div style='display:grid;grid-template-columns:repeat(7,1fr);gap:4px;"
            "font-size:0.7rem;color:#94a3b8;text-align:center;margin-bottom:4px'>"
            + "".join(f"<span>{w}</span>" for w in wd_it)
            + "</div>",
            unsafe_allow_html=True,
        )
        cols = st.columns(7)
        d = start
        for col in cols:
            key = d.isoformat()
            n = len(by_day.get(key) or [])
            with col:
                # Solo giorno nel bottone — conteggio sotto, tipografia diversa
                if st.button(str(d.day), key=f"agenda_wk_cell_{key}", width="stretch"):
                    self._goto_giorno(key)
                if n > 0:
                    st.markdown(
                        f"<div style='text-align:center;margin:-0.35rem 0 0.25rem;"
                        f"font-size:0.62rem;font-weight:700;color:#94a3b8;"
                        f"letter-spacing:0.02em'>{n}&nbsp;app.</div>",
                        unsafe_allow_html=True,
                    )
            d += timedelta(days=1)

    def _vista_mese(self, ref: date, *, operatore_id: Optional[int]) -> None:
        start, end = mese_range(ref)
        try:
            rows = self.bridge.list_appuntamenti_range(
                start.isoformat(),
                end.isoformat(),
                operatore_id=operatore_id,
            )
        except Exception:
            rows = []
        riepilogo = riepilogo_giorni_range(
            rows, data_da=start.isoformat(), data_a=end.isoformat()
        )
        by_key = {r["data"]: r for r in riepilogo}
        mesi = (
            "",
            "gennaio",
            "febbraio",
            "marzo",
            "aprile",
            "maggio",
            "giugno",
            "luglio",
            "agosto",
            "settembre",
            "ottobre",
            "novembre",
            "dicembre",
        )
        st.caption(
            f"{mesi[start.month]} {start.year}"
            + (f" · op. #{operatore_id}" if operatore_id is not None else " · tutti")
        )
        st.markdown(
            "<div style='display:grid;grid-template-columns:repeat(7,1fr);gap:4px;"
            "font-size:0.7rem;color:#94a3b8;text-align:center;margin-bottom:4px'>"
            "<span>lun</span><span>mar</span><span>mer</span><span>gio</span>"
            "<span>ven</span><span>sab</span><span>dom</span></div>",
            unsafe_allow_html=True,
        )
        cells = mese_griglia_celle(ref)
        # 6 rows × 7 — streamlit columns per riga
        for row_i in range(0, len(cells), 7):
            row = cells[row_i : row_i + 7]
            cols = st.columns(7)
            for col, cell_day in zip(cols, row):
                with col:
                    if cell_day is None:
                        st.markdown("<div style='min-height:2.4rem'></div>", unsafe_allow_html=True)
                        continue
                    key = cell_day.isoformat()
                    info = by_key.get(key) or {"count": 0}
                    n = int(info.get("count") or 0)
                    if st.button(
                        str(cell_day.day), key=f"agenda_mo_{key}", width="stretch"
                    ):
                        self._goto_giorno(key)
                    if n > 0:
                        st.markdown(
                            f"<div style='text-align:center;margin:-0.35rem 0 0.15rem;"
                            f"font-size:0.62rem;font-weight:700;color:#94a3b8;"
                            f"letter-spacing:0.02em'>{n}&nbsp;app.</div>",
                            unsafe_allow_html=True,
                        )

    def _row_busy_compact(self, a: Dict[str, Any], block: Dict[str, Any]) -> None:
        """Riga piatta vista giorno: ora · paziente · durata (tap → modifica)."""
        pid = a.get("codice_paziente") or "—"
        label = _label_paziente(self.model, pid)
        ora = block.get("ora") or a.get("ora") or "—"
        colore = a.get("trattamento_colore") or "#94a3b8"
        dur = a.get("durata_minuti") or block.get("durata_minuti") or 60
        flags = []
        if a.get("sovrapposto") or block.get("sovrapposto"):
            flags.append("overlap")
        rip_lab = _badge_risposta(a)
        if rip_lab:
            flags.append(rip_lab)
        flag_s = (" · " + " · ".join(flags)) if flags else ""
        c1, c2 = st.columns([5, 1])
        with c1:
            st.markdown(
                f'<div style="border-left:3px solid {colore};padding:0.35rem 0.5rem;'
                f'margin:0.1rem 0;font-size:0.95rem">'
                f"<strong style='font-variant-numeric:tabular-nums'>{ora}</strong>"
                f"&nbsp;&nbsp;{label}"
                f"<span style='color:#94a3b8'> · {dur}′{flag_s}</span></div>",
                unsafe_allow_html=True,
            )
        with c2:
            if st.button("›", key=f"agenda_edit_{a.get('id')}", width="stretch"):
                st.session_state["agenda_anag_mode"] = "edit"
                st.session_state["agenda_anag_edit_id"] = int(a["id"])
                st.rerun()

    def _row_busy(self, a: Dict[str, Any], block: Dict[str, Any]) -> None:
        pid = a.get("codice_paziente") or "—"
        label = _label_paziente(self.model, pid)
        ora = block.get("ora") or a.get("ora") or "—"
        ora_fine = block.get("ora_fine") or ""
        colore = a.get("trattamento_colore") or "#94a3b8"
        rip_lab = _badge_risposta(a)
        flags = []
        if a.get("sovrapposto") or block.get("sovrapposto"):
            flags.append("⚠ Sovrapposto")
        if rip_lab:
            flags.append(rip_lab)
        flag_s = " · ".join(flags)
        with st.container(border=True):
            st.markdown(
                f'<div style="border-left:5px solid {colore};padding-left:0.65rem">'
                f"<strong>{ora}"
                f"{('–' + ora_fine) if ora_fine else ''}</strong> — {label}<br/>"
                f"<span style='color:#94a3b8;font-size:0.85rem'>"
                f"{a.get('trattamento_nome') or '—'} · {a.get('durata_minuti') or 60} min · "
                f"{(a.get('stato') or '').replace('_', ' ')}"
                f"{(' · ' + flag_s) if flag_s else ''}"
                f"</span></div>",
                unsafe_allow_html=True,
            )
            if a.get("nota_paziente") and a.get("risposta_paziente") == "spostamento_richiesto":
                st.caption(f"Preferenza paziente: {a.get('nota_paziente')}")
            b1, b2 = st.columns(2)
            with b1:
                if st.button("Modifica", key=f"agenda_edit_{a.get('id')}", width="stretch"):
                    st.session_state["agenda_anag_mode"] = "edit"
                    st.session_state["agenda_anag_edit_id"] = int(a["id"])
                    st.rerun()
            with b2:
                if (a.get("stato") or "") != "annullato":
                    if st.button(
                        "Annulla",
                        key=f"agenda_ann_{a.get('id')}",
                        width="stretch",
                    ):
                        st.session_state[f"agenda_confirm_ann_{a.get('id')}"] = True
            if st.session_state.get(f"agenda_confirm_ann_{a.get('id')}"):
                st.warning("Annullare questo appuntamento?")
                y, n = st.columns(2)
                with y:
                    if st.button(
                        "Sì, annulla",
                        key=f"agenda_ann_yes_{a.get('id')}",
                        type="primary",
                        width="stretch",
                    ):
                        try:
                            self.bridge.annulla_appuntamento(int(a["id"]))
                            st.session_state.pop(f"agenda_confirm_ann_{a.get('id')}", None)
                            st.success("Appuntamento annullato.")
                            st.rerun()
                        except Exception:
                            st.error("Annullamento non riuscito.")
                with n:
                    if st.button(
                        "No",
                        key=f"agenda_ann_no_{a.get('id')}",
                        width="stretch",
                    ):
                        st.session_state.pop(f"agenda_confirm_ann_{a.get('id')}", None)
                        st.rerun()

    def _operatori_agenda(self, uid: Optional[int]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        seen = set()
        user = st.session_state.get("user") or {}
        if uid is not None:
            lab = (
                f"{user.get('cognome') or ''} {user.get('nome') or ''}".strip()
                or user.get("username")
                or f"Utente {uid}"
            )
            out.append({"id": int(uid), "label": lab + " (tu)"})
            seen.add(int(uid))
        if self.auth and uid is not None:
            try:
                rows = self.auth.get_all_users(
                    current_user_id=uid,
                    current_user_role=(user.get("ruolo") or "operatore"),
                ) or []
            except Exception:
                rows = []
            for r in rows:
                try:
                    rid = int(r[0] if not isinstance(r, dict) else r.get("id"))
                except (TypeError, ValueError, IndexError):
                    continue
                if rid in seen:
                    continue
                seen.add(rid)
                if isinstance(r, dict):
                    lab = (
                        f"{r.get('cognome') or ''} {r.get('nome') or ''}".strip()
                        or r.get("username")
                        or f"Utente {rid}"
                    )
                else:
                    # tuple: id, username, ... nome, cognome around indices
                    uname = r[1] if len(r) > 1 else str(rid)
                    nome = r[9] if len(r) > 9 else ""
                    cognome = r[10] if len(r) > 10 else ""
                    lab = f"{cognome or ''} {nome or ''}".strip() or uname
                out.append({"id": rid, "label": lab})
        return out

    def _cerca_slot_voce(self, day_s: str, *, operatore_id: Optional[int]) -> None:
        if operatore_id is None:
            return
        with st.expander("🎤 Cerca slot", expanded=False):
            q = st.text_area(
                "Testo",
                key="agenda_anag_slot_q",
                height=70,
                placeholder="es. mercoledì tra 1 mese pomeriggio",
                label_visibility="collapsed",
            )
            if st.button("Cerca slot", key="agenda_anag_slot_go", type="primary"):
                from services.agenda_slot_voice import propone_slot_da_testo

                tratt = self.bridge.list_agenda_trattamenti(
                    solo_attivi=True, operatore_id=int(operatore_id)
                )
                prop = propone_slot_da_testo(
                    self.bridge.db_clinica_path,
                    q,
                    operatore_id=int(operatore_id),
                    trattamenti=tratt,
                )
                if not prop.get("ok"):
                    st.error(
                        prop.get("error")
                        or "Nessuno spazio libero trovato per quella richiesta."
                    )
                else:
                    st.session_state["agenda_anag_slot_prop"] = prop
            prop = st.session_state.get("agenda_anag_slot_prop")
            if prop and prop.get("ok"):
                p = prop["parsed"]
                s = prop["slot"]
                extra = (prop.get("ok_message") or "").strip()
                base_msg = (
                    f"Proposto: {p['giorno']} · {s['ora']} · "
                    f"{s.get('durata_minuti') or p['durata_minuti']} min"
                    + (
                        f" · {p['trattamento_nome']}"
                        if p.get("trattamento_nome")
                        else ""
                    )
                )
                st.success(f"{extra} {base_msg}".strip() if extra else base_msg)
                if st.button("Scegli paziente e prenota", key="agenda_anag_slot_conf"):
                    st.session_state["agenda_anag_mode"] = "nuovo"
                    self._queue_giorno(p["giorno"])
                    st.session_state["agenda_anag_ora_pref"] = s["ora"]
                    if p.get("trattamento_id"):
                        st.session_state["agenda_anag_tid_pref"] = p["trattamento_id"]
                    st.session_state.pop("agenda_anag_slot_prop", None)
                    st.rerun()

    def _date_chips(self, center: date, *, key_prefix: str) -> None:
        """Scroller semplificato ±3 giorni (tap → aggiorna giorno form)."""
        cols = st.columns(7)
        for i, col in enumerate(cols):
            d = center + timedelta(days=i - 3)
            lab = format_giorno_umano(d.isoformat())
            # chip corto
            if " · " in lab:
                short = lab.split(" · ", 1)[0]
            else:
                short = lab.split(" ")[0][:3]
            short = f"{short}\n{d.day}/{d.month}"
            with col:
                if st.button(
                    short,
                    key=f"agenda_chip_{key_prefix}_{d.isoformat()}",
                    width="stretch",
                    type="primary" if d == center else "secondary",
                ):
                    self._queue_giorno(d)
                    st.rerun()

    def _back_day(self) -> None:
        st.session_state.pop("agenda_anag_mode", None)
        st.session_state.pop("agenda_anag_edit_id", None)
        st.session_state.pop("agenda_anag_ora_pref", None)
        st.session_state.pop("agenda_anag_paziente_id", None)
        st.session_state.pop("agenda_anag_tid_pref", None)

    def _form_nuovo(self, day_s: str, *, operatore_id: Optional[int] = None) -> None:
        if st.button("← Torna al giorno", key="agenda_nuovo_back"):
            self._back_day()
            st.rerun()
        st.subheader("Nuovo appuntamento")
        pid = st.session_state.get("agenda_anag_paziente_id")
        if not pid:
            q = st.text_input(
                "Cerca paziente (nome, cognome, telefono o codice P-)",
                key="agenda_anag_search_q",
            )
            if q and len(q.strip()) >= 2:
                hits = _cerca_anagrafica(self.model, q.strip())
                if not hits:
                    st.info("Nessun risultato. Puoi creare un paziente minimo sotto.")
                for h in hits:
                    lab = f"{h.get('cognome') or ''} {h.get('nome') or ''}".strip()
                    cod = h.get("codice_paziente") or ""
                    if st.button(
                        f"{lab} · {cod}",
                        key=f"agenda_pick_{cod}",
                        width="stretch",
                    ):
                        st.session_state["agenda_anag_paziente_id"] = cod
                        st.rerun()
            with st.expander("Nuovo paziente (nome, cognome, telefono)", expanded=False):
                with st.form("agenda_min_paz"):
                    cognome = st.text_input("Cognome*")
                    nome = st.text_input("Nome*")
                    telefono = st.text_input("Telefono*")
                    if st.form_submit_button("Crea e usa", type="primary"):
                        nuovo = self._crea_paziente_minimo(nome, cognome, telefono)
                        if nuovo:
                            st.session_state["agenda_anag_paziente_id"] = nuovo
                            st.success(f"Creato {nuovo}")
                            st.rerun()
            return

        st.info(f"Paziente: {_label_paziente(self.model, pid)}")
        if st.button("Cambia paziente", key="agenda_cambia_pz"):
            st.session_state.pop("agenda_anag_paziente_id", None)
            st.rerun()
        oid = int(operatore_id) if operatore_id is not None else None
        trattamenti = (
            self.bridge.list_agenda_trattamenti(solo_attivi=True, operatore_id=oid)
            or []
        )
        ora_def = st.session_state.get("agenda_anag_ora_pref") or "09:00"
        tid_pref = st.session_state.get("agenda_anag_tid_pref")
        try:
            day0 = date.fromisoformat(day_s[:10])
        except ValueError:
            day0 = date.today()
        self._date_chips(day0, key_prefix="nuovo")
        with st.form("agenda_crea_form"):
            t_opts = ["— senza tipo —"] + [
                f"{t['nome']} ({t['durata_minuti']} min)" for t in trattamenti
            ]
            t_ids = [None] + [int(t["id"]) for t in trattamenti]
            t_idx = 0
            if tid_pref is not None and int(tid_pref) in [x for x in t_ids if x]:
                t_idx = t_ids.index(int(tid_pref))
            t_sel = st.selectbox("Trattamento", t_opts, index=t_idx)
            tid = t_ids[t_opts.index(t_sel)] if t_sel in t_opts else None
            dur_def = 60
            if tid:
                for t in trattamenti:
                    if int(t["id"]) == tid:
                        dur_def = int(t.get("durata_minuti") or 60)
                        break
            day_s2 = st.session_state.get("agenda_anag_giorno") or day_s
            try:
                data_val = date.fromisoformat(str(day_s2)[:10])
            except ValueError:
                data_val = day0
            st.caption(format_giorno_umano(data_val.isoformat()))
            data = st.date_input("Data", value=data_val)
            ora = st.text_input("Ora (HH:MM)", value=ora_def)
            durata = st.number_input(
                "Durata (min)", min_value=5, max_value=240, step=5, value=dur_def
            )
            note = st.text_input("Note (opz.)", max_chars=200)
            if st.form_submit_button("Salva appuntamento", type="primary"):
                try:
                    row = self.bridge.crea_appuntamento(
                        codice_paziente=pid,
                        data=data.isoformat(),
                        ora=ora,
                        durata_minuti=int(durata),
                        note=note or None,
                        trattamento_id=tid,
                        operatore_id=oid,
                        creato_da=oid,
                        abilita_portale=True,
                    )
                    if not row:
                        st.error("Salvataggio non riuscito.")
                    else:
                        st.success("Appuntamento salvato.")
                        self._back_day()
                        self._queue_giorno(data)
                        st.rerun()
                except OverlapError as e:
                    st.error(str(e))
                    sug = getattr(e, "suggerimento_ora", None)
                    if sug:
                        st.session_state["agenda_anag_ora_pref"] = sug
                        st.info(f"Prossimo libero suggerito: {sug} — modifica l’ora e riprova.")
                except Exception as e:
                    st.error(f"Errore: {type(e).__name__}")

    def _form_edit(self, appuntamento_id: int) -> None:
        if st.button("← Torna al giorno", key="agenda_edit_back"):
            self._back_day()
            st.rerun()
        appt = self.bridge.get_appuntamento(appuntamento_id)
        if not appt:
            st.error("Appuntamento non trovato.")
            self._back_day()
            return
        st.subheader("Modifica appuntamento")
        st.caption(_label_paziente(self.model, appt.get("codice_paziente") or ""))
        rip = appt.get("risposta_paziente")
        if rip == "spostamento_richiesto":
            st.warning(
                "Paziente ha richiesto uno spostamento"
                + (f": {appt.get('nota_paziente')}" if appt.get("nota_paziente") else "")
            )
        elif rip == "annullato":
            st.error("Annullato dal paziente")
        elif rip == "confermato":
            st.success("Confermato dal paziente")

        oid = appt.get("operatore_id")
        trattamenti = (
            self.bridge.list_agenda_trattamenti(
                solo_attivi=True,
                operatore_id=int(oid) if oid is not None else None,
            )
            or []
        )
        data0 = appt.get("data") or (appt.get("inizio") or "")[:10]
        ora0 = appt.get("ora") or "09:00"
        try:
            data_val = date.fromisoformat(data0)
        except ValueError:
            data_val = date.today()
        self._date_chips(data_val, key_prefix=f"edit_{appuntamento_id}")
        try:
            data_val = date.fromisoformat(
                str(st.session_state.get("agenda_anag_giorno") or data_val)[:10]
            )
        except ValueError:
            pass
        st.caption(format_giorno_umano(data_val.isoformat()))
        with st.form("agenda_edit_form"):
            t_opts = ["— senza tipo —"] + [
                f"{t['nome']} ({t['durata_minuti']} min)" for t in trattamenti
            ]
            t_ids = [0] + [int(t["id"]) for t in trattamenti]
            cur_tid = int(appt.get("trattamento_id") or 0)
            idx = t_ids.index(cur_tid) if cur_tid in t_ids else 0
            t_sel = st.selectbox("Trattamento", t_opts, index=idx)
            tid = t_ids[t_opts.index(t_sel)]
            data = st.date_input("Data", value=data_val)
            ora = st.text_input("Ora (HH:MM)", value=ora0)
            durata = st.number_input(
                "Durata (min)",
                min_value=5,
                max_value=240,
                step=5,
                value=int(appt.get("durata_minuti") or 60),
            )
            stato = st.selectbox(
                "Stato",
                ["confermato", "da_confermare", "completato", "annullato"],
                index=["confermato", "da_confermare", "completato", "annullato"].index(
                    appt.get("stato")
                    if appt.get("stato")
                    in ("confermato", "da_confermare", "completato", "annullato")
                    else "confermato"
                ),
            )
            note = st.text_input("Note (opz.)", value=appt.get("note") or "", max_chars=200)
            if st.form_submit_button("Salva modifiche", type="primary"):
                try:
                    row = self.bridge.aggiorna_appuntamento(
                        int(appuntamento_id),
                        data=data.isoformat(),
                        ora=ora,
                        durata_minuti=int(durata),
                        note=note or None,
                        stato=stato,
                        trattamento_id=int(tid),
                    )
                    if not row:
                        st.error("Aggiornamento non riuscito.")
                    else:
                        st.success("Modifiche salvate.")
                        self._back_day()
                        self._queue_giorno(data)
                        st.rerun()
                except OverlapError as e:
                    st.error(str(e))
                    sug = getattr(e, "suggerimento_ora", None)
                    if sug:
                        st.info(
                            f"Prossimo libero suggerito: {sug} — modifica l’ora e riprova."
                        )
                except Exception as e:
                    st.error(f"Errore: {type(e).__name__}")

        with st.expander("Altro", expanded=False):
            if appt.get("stato") != "annullato":
                if st.button(
                    "Annulla appuntamento",
                    key="agenda_edit_annulla",
                    type="secondary",
                ):
                    try:
                        self.bridge.aggiorna_appuntamento(
                            int(appuntamento_id), stato="annullato"
                        )
                        st.success("Appuntamento annullato.")
                        self._back_day()
                        st.rerun()
                    except Exception as e:
                        st.error(f"Annullamento fallito: {type(e).__name__}")

    def _gestisci_trattamenti(
        self,
        *,
        operatore_id: Optional[int] = None,
        from_tutti: bool = False,
    ) -> None:
        if st.button("← Torna all’agenda", key="agenda_tratt_back"):
            self._back_day()
            st.rerun()
        st.subheader("Impostazioni")
        if operatore_id is None:
            st.warning("Seleziona un operatore in «Agenda di».")
            return
        if not self.bridge.db_clinica_path:
            st.error("DB clinica non disponibile.")
            return
        oid = int(operatore_id)
        st.caption(f"Operatore #{oid}" + (" · da Tutti" if from_tutti else ""))

        from services.appuntamenti_store import (
            GIORNI_LABEL_IT,
            PALETTE_COLORI,
            aggiorna_pausa_operatore,
            crea_pausa_operatore,
            elimina_pausa_operatore,
            get_preferenze_operatore,
            list_pause_operatore,
            set_preferenze_operatore,
        )

        fascia = get_preferenze_operatore(self.bridge.db_clinica_path, oid)

        # --- Giorni e orario (come Smart) ---
        with st.form("agenda_fascia_form"):
            st.markdown("**Giorni e orario**")
            g_sel = set(fascia.get("giorni") or [0, 1, 2, 3, 4])
            cols_g = st.columns(7)
            giorni_on: List[int] = []
            for i, col in enumerate(cols_g):
                with col:
                    if st.checkbox(
                        GIORNI_LABEL_IT[i],
                        value=i in g_sel,
                        key=f"agenda_anag_g_{oid}_{i}",
                    ):
                        giorni_on.append(i)
            c1, c2 = st.columns(2)
            with c1:
                fi = st.text_input("Inizio", value=fascia.get("inizio") or "08:00")
            with c2:
                ff = st.text_input("Fine", value=fascia.get("fine") or "20:00")
            if st.form_submit_button("Salva giorni e orari"):
                try:
                    set_preferenze_operatore(
                        self.bridge.db_clinica_path,
                        oid,
                        giorno_inizio=fi,
                        giorno_fine=ff,
                        giorni=giorni_on,
                    )
                    st.success("Giorni e orari salvati.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

        # --- Pause CRUD ---
        st.markdown("**Pause**")
        with st.form("agenda_pausa_new"):
            et = st.text_input("Etichetta (opz.)", value="Pranzo", placeholder="es. Pranzo")
            c1, c2 = st.columns(2)
            with c1:
                pi = st.text_input("Inizio pausa", value="13:00")
            with c2:
                pf = st.text_input("Fine pausa", value="14:00")
            st.caption("Giorni")
            cols_pg = st.columns(7)
            giorni_p: List[int] = []
            for i, col in enumerate(cols_pg):
                with col:
                    if st.checkbox(
                        GIORNI_LABEL_IT[i],
                        value=False,
                        key=f"agenda_anag_pg_{oid}_{i}",
                    ):
                        giorni_p.append(i)
            if st.form_submit_button("Aggiungi pausa"):
                try:
                    crea_pausa_operatore(
                        self.bridge.db_clinica_path,
                        oid,
                        ora_inizio=pi,
                        ora_fine=pf,
                        etichetta=et,
                        giorni=giorni_p or None,
                    )
                    st.success("Pausa aggiunta.")
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))

        pause_rows = list_pause_operatore(
            self.bridge.db_clinica_path, oid, solo_attive=False
        )
        for p in pause_rows:
            pid = int(p["id"])
            p_giorni = set(p.get("giorni") or [])
            with st.expander(
                f"{p.get('etichetta') or 'Pausa'} · {p.get('ora_inizio')}–{p.get('ora_fine')}",
                expanded=False,
            ):
                with st.form(f"agenda_pausa_edit_{pid}"):
                    et_e = st.text_input(
                        "Etichetta",
                        value=p.get("etichetta") or "Pausa",
                        key=f"pe_et_{pid}",
                    )
                    c1, c2 = st.columns(2)
                    with c1:
                        pi_e = st.text_input(
                            "Inizio",
                            value=p.get("ora_inizio") or "13:00",
                            key=f"pe_i_{pid}",
                        )
                    with c2:
                        pf_e = st.text_input(
                            "Fine",
                            value=p.get("ora_fine") or "14:00",
                            key=f"pe_f_{pid}",
                        )
                    cols_pe = st.columns(7)
                    giorni_pe: List[int] = []
                    for i, col in enumerate(cols_pe):
                        with col:
                            if st.checkbox(
                                GIORNI_LABEL_IT[i],
                                value=i in p_giorni if p_giorni else False,
                                key=f"agenda_anag_pe_{pid}_{i}",
                            ):
                                giorni_pe.append(i)
                    b1, b2 = st.columns(2)
                    with b1:
                        save_p = st.form_submit_button("Salva")
                    with b2:
                        del_p = st.form_submit_button("Elimina")
                    if save_p:
                        try:
                            aggiorna_pausa_operatore(
                                self.bridge.db_clinica_path,
                                pid,
                                operatore_id=oid,
                                ora_inizio=pi_e,
                                ora_fine=pf_e,
                                etichetta=et_e,
                                giorni=giorni_pe if giorni_pe else [],
                            )
                            st.success("Pausa aggiornata.")
                            st.rerun()
                        except ValueError as e:
                            st.error(str(e))
                    if del_p:
                        try:
                            elimina_pausa_operatore(
                                self.bridge.db_clinica_path,
                                pid,
                                operatore_id=oid,
                            )
                            st.rerun()
                        except ValueError as e:
                            st.error(str(e))

        # --- Trattamenti CRUD ---
        st.markdown("**Trattamenti**")
        with st.form("agenda_tratt_new"):
            nome = st.text_input("Nome", placeholder="es. Prima visita")
            durata = st.number_input(
                "Durata (min)", min_value=5, max_value=240, step=5, value=60
            )
            colore = st.selectbox("Colore", list(PALETTE_COLORI))
            if st.form_submit_button("Aggiungi trattamento"):
                if (nome or "").strip():
                    try:
                        self.bridge.crea_agenda_trattamento(
                            nome=nome.strip(),
                            durata_minuti=int(durata),
                            colore=colore,
                            operatore_id=oid,
                        )
                        st.success("Trattamento creato.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Creazione fallita: {type(e).__name__}")
                else:
                    st.error("Inserisci un nome.")

        rows = (
            self.bridge.list_agenda_trattamenti(solo_attivi=False, operatore_id=oid)
            or []
        )
        if not rows:
            st.caption("Nessun trattamento ancora.")
        for t in rows:
            tid = int(t["id"])
            attivo = bool(t.get("attivo"))
            with st.expander(
                f"{t.get('nome')} · {t.get('durata_minuti')} min"
                + ("" if attivo else " · disattivo"),
                expanded=False,
            ):
                with st.form(f"agenda_tratt_edit_{tid}"):
                    st.markdown(
                        f"<span style='display:inline-block;width:12px;height:12px;"
                        f"border-radius:3px;background:{t.get('colore') or '#94a3b8'};"
                        f"margin-right:6px'></span>",
                        unsafe_allow_html=True,
                    )
                    nome_e = st.text_input(
                        "Nome", value=t.get("nome") or "", key=f"te_n_{tid}"
                    )
                    dur_e = st.number_input(
                        "Durata (min)",
                        min_value=5,
                        max_value=240,
                        step=5,
                        value=int(t.get("durata_minuti") or 60),
                        key=f"te_d_{tid}",
                    )
                    cols_pal = list(PALETTE_COLORI)
                    cur_col = (t.get("colore") or cols_pal[0]).lower()
                    idx_c = next(
                        (i for i, c in enumerate(cols_pal) if c.lower() == cur_col), 0
                    )
                    col_e = st.selectbox(
                        "Colore", cols_pal, index=idx_c, key=f"te_c_{tid}"
                    )
                    b1, b2 = st.columns(2)
                    with b1:
                        save_t = st.form_submit_button("Salva")
                    with b2:
                        toggle_t = st.form_submit_button(
                            "Disattiva" if attivo else "Riattiva"
                        )
                    if save_t:
                        try:
                            self.bridge.aggiorna_agenda_trattamento(
                                tid,
                                nome=nome_e.strip(),
                                durata_minuti=int(dur_e),
                                colore=col_e,
                                operatore_id=oid,
                            )
                            st.success("Trattamento aggiornato.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Salvataggio fallito: {type(e).__name__}")
                    if toggle_t:
                        try:
                            self.bridge.aggiorna_agenda_trattamento(
                                tid,
                                attivo=not attivo,
                                operatore_id=oid,
                            )
                            st.rerun()
                        except Exception as e:
                            st.error(f"Aggiornamento fallito: {type(e).__name__}")

    def _crea_paziente_minimo(
        self, nome: str, cognome: str, telefono: str
    ) -> Optional[str]:
        from core.utils import GeneratoreCodiciPaziente

        n = (nome or "").strip()
        c = (cognome or "").strip()
        t = (telefono or "").strip()
        if not n or not c or not t:
            st.error("Inserisci cognome, nome e telefono.")
            return None
        user = st.session_state.get("user") or {}
        uid = user.get("user_id")
        gen = GeneratoreCodiciPaziente()
        codice = None
        for _ in range(8):
            candidate = gen.genera_codice_semplice()
            if self.model.get_paziente_by_codice(candidate):
                continue
            codice = candidate
            break
        if not codice:
            st.error("Impossibile generare codice.")
            return None
        ok_c, msg_c = self.bridge.crea_solo_codice_in_clinica(
            codice, user_id=uid, fase_progetto="Fase 1", dati_sintetici=True
        )
        if not ok_c:
            st.error(msg_c or "Creazione in Clinica fallita.")
            return None
        ok, err = self.model.crea_paziente_anagrafico(
            codice,
            {
                "nome": n,
                "cognome": c,
                "telefono": t,
            },
            uid,
        )
        if not ok:
            st.error(err or "Creazione anagrafica fallita.")
            return None
        return codice
