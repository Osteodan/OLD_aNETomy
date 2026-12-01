import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import os
import base64
import io
import contextlib
import numpy as np
import shutil
from PIL import Image
import json
import plotly.express as px
import re
from difflib import SequenceMatcher
import time
from core.config import Config
from ui import layout_kit

try:
    from streamlit_drawable_canvas import st_canvas as st_canvas_contratti
except ImportError:
    st_canvas_contratti = None

class PaginaGestioneUtenti:
    """Pagina di gestione utenti per admin e supervisori"""
    USERS_CACHE_TTL_SEC = 20
    CONTRATTI_CACHE_TTL_SEC = 30
    
    def __init__(self, auth_manager):
        self.auth = auth_manager

    @staticmethod
    @staticmethod
    def _profilo_styles() -> None:
        """Stili condivisi — delega a ui.layout_kit (unica fonte)."""
        layout_kit.ensure_styles()

    @staticmethod
    def _profilo_nav(options, *, key: str, default=None):
        """Navigazione primaria profilo: tab sottolineate."""
        return layout_kit.nav_tabs(options, key=key, default=default)

    @staticmethod
    def _profilo_subnav(options, *, key: str, default=None, label: str = "Sottosezione"):
        """Sottomenu a chip (stile distinto dalla nav primaria a tab)."""
        return layout_kit.nav_chips(options, key=key, default=default, label=label)

    @staticmethod
    def _render_guida_sintetica_gdpr_app(*, sezione: str) -> None:
        """Guida contestuale alla sola sezione attiva (niente mappa delle tre voci)."""
        PaginaGestioneUtenti._profilo_styles()
        s = (sezione or "").strip().lower()
        if s in ("contratti", "contratto"):
            html = """
            <div class="anet-gdpr-guide">
              <p class="t">Cosa fai in Contratti</p>
              <p class="s">
                Qui firmi l’adesione al progetto: <strong>Contratto di partecipazione</strong> e <strong>NDA</strong>
                (un solo testo per Fase&nbsp;1 e Fase&nbsp;2 — non due contratti diversi).
              </p>
              <ul>
                <li>Leggi i testi → spunta <strong>presa visione e accettazione</strong> → firma una volta per entrambi i PDF.</li>
                <li>La firma grafica diventa <strong>firma master</strong> sul profilo (riusabile in GDPR con consenso).</li>
                <li>Scaricare i PDF è facoltativo: l’archivio ufficiale nasce dalla firma a schermo.</li>
              </ul>
            </div>
            """
        elif s in ("gdpr", "gdpr e privacy", "privacy"):
            html = """
            <div class="anet-gdpr-guide">
              <p class="t">Cosa firmi tu e cosa chiedi al paziente</p>
              <p class="s">
                <strong>Nomina</strong> e <strong>Integrazione Art.&nbsp;30</strong> le firmi <em>tu</em>.
                <strong>Art.&nbsp;13</strong> va fatta leggere al paziente; il <strong>Modulo Art.&nbsp;9</strong>
                è il testo di riferimento per il consenso dati sanitari / ricerca–AI.
              </p>
              <ul>
                <li><strong>Consenso paziente:</strong> il terapista lo raccoglie in
                    <strong>App Anagrafica → scheda paziente → tab Consensi</strong>
                    (area dedicata alla firma del consenso).</li>
                <li>La firma può avvenire <strong>in studio</strong> oppure inviando al paziente la modulistica
                    tramite il <strong>portale</strong> (link WhatsApp/email dalla stessa scheda).</li>
                <li>Poi verifica in <strong>Registro consensi</strong>.</li>
              </ul>
            </div>
            """
        else:
            html = """
            <div class="anet-gdpr-guide">
              <p class="t">Registro consensi</p>
              <p class="s">
                Verifica dei consensi già raccolti. La firma del paziente avviene in
                <strong>Anagrafica → Consensi</strong> (in studio o via portale).
              </p>
            </div>
            """
        st.markdown(html, unsafe_allow_html=True)

    @staticmethod
    def _profilo_page_header(title: str, subtitle: str = None) -> None:
        """Titolo sezione (senza messaggio/sottotitolo sotto — meno rumore)."""
        layout_kit.page_header(title, subtitle)

    @staticmethod
    def _profilo_block_title(title: str) -> None:
        layout_kit.block_title(title)

    @staticmethod
    def _doc_field_html(label: str, value: str, *, missing: bool = False) -> str:
        v = (value or "").strip() or "—"
        miss = missing or v in ("N/A", "—", "")
        return layout_kit.doc_field_html(label, v, missing=miss)

    def _render_preview_dati_compilazione_documenti(
        self, user_id, user_data_completo, user_role, *, context: str = "profilo_personale",
        key_suffix: str = "main",
    ) -> None:
        """Card dati anagrafici usati nei PDF (layout allineato al profilo)."""
        if not user_data_completo:
            return
        PaginaGestioneUtenti._profilo_styles()

        nome_completo = (
            f"{user_data_completo.get('nome', '')} {user_data_completo.get('cognome', '')}".strip()
            or "N/A"
        )
        struttura = user_data_completo.get("struttura", "") or "N/A"
        indirizzo = user_data_completo.get("indirizzo_completo", "") or "N/A"
        email = user_data_completo.get("email", "") or "N/A"
        piva = user_data_completo.get("partita_iva", "") or "N/A"
        cf = user_data_completo.get("codice_fiscale", "") or "N/A"
        telefono = user_data_completo.get("telefono", "") or "N/A"
        pec = user_data_completo.get("pec", "") or "N/A"

        dati_mancanti = []
        if nome_completo == "N/A":
            dati_mancanti.append("Nome e Cognome")
        if cf == "N/A" and piva == "N/A":
            dati_mancanti.append("Codice Fiscale o P.IVA")
        if email == "N/A":
            dati_mancanti.append("Email")

        _btn_key = f"btn_modifica_anagrafica_doc_{context}_{user_id}_{key_suffix}"
        with st.container(border=True):
            h_l, h_r = st.columns([3.2, 1])
            with h_l:
                layout_kit.preview_head(
                    "Dati per i documenti",
                    "Precompilano Contratto e NDA",
                )
            with h_r:
                if context == "profilo_personale":
                    if st.button(
                        "Modifica",
                        key=_btn_key,
                        width="stretch",
                        type="secondary",
                    ):
                        layout_kit.request_profilo_nav(
                            "Dati personali", return_to="Documenti"
                        )
                        st.rerun()
                else:
                    if st.button(
                        "Modifica",
                        key=_btn_key,
                        width="stretch",
                        type="secondary",
                    ):
                        recuperato = self._get_user_data_completo(user_id)
                        if recuperato:
                            st.session_state.modifica_user_id = user_id
                            st.session_state.modifica_user_data = recuperato
                            st.session_state.apri_tab_lista_utenti = True
                            st.session_state.pagina_corrente = "👥 Gestione Utenti"
                            st.rerun()
                        else:
                            st.error("Errore nel recupero dati utente.")
            if dati_mancanti:
                st.caption(f"Mancano: {', '.join(dati_mancanti)}")
            st.markdown(
                "<div class='anet-doc-grid anet-doc-grid-compact'>"
                + self._doc_field_html("Nome e cognome", nome_completo, missing=nome_completo == "N/A")
                + self._doc_field_html("P.IVA", piva, missing=piva == "N/A")
                + self._doc_field_html("Struttura", struttura, missing=struttura == "N/A")
                + self._doc_field_html("Codice fiscale", cf, missing=cf == "N/A")
                + self._doc_field_html("Indirizzo", indirizzo, missing=indirizzo == "N/A")
                + self._doc_field_html("Telefono", telefono, missing=telefono == "N/A")
                + self._doc_field_html("Email", email, missing=email == "N/A")
                + self._doc_field_html("PEC", pec, missing=pec == "N/A")
                + "</div>",
                unsafe_allow_html=True,
            )

    def _invalida_cache_utenti(self, user_role, current_user_id):
        """Invalida tutte le cache relative agli utenti quando i dati cambiano"""
        # Pulisci tutte le cache che iniziano con 'users_' o 'user_data_' o 'contratti_utente_'
        keys_to_remove = []
        for key in list(st.session_state.keys()):
            if key.startswith('users_') or key.startswith('user_data_') or key.startswith('contratti_utente_'):
                keys_to_remove.append(key)
            # Rimuovi anche le chiavi di tempo associate
            if key.endswith('_time'):
                base_key = key.replace('_time', '')
                if base_key.startswith('users_') or base_key.startswith('user_data_') or base_key.startswith('contratti_utente_'):
                    keys_to_remove.append(key)
        
        for key in keys_to_remove:
            if key in st.session_state:
                del st.session_state[key]

    def _invalida_session_cache_contratti(self):
        """Svuota cache Streamlit sui contratti (dopo upload; evita PDF 'spariti' per 20–30s)."""
        for key in list(st.session_state.keys()):
            if key.startswith("contratti_utente_") or key.startswith("users_admin_contratti_"):
                del st.session_state[key]
        # Notifica sidebar admin: stesso conteggio di get_contratti_pending()
        for k in (
            "contratti_pending_count",
            "contratti_pending_count_time",
            "contratti_pending_items",
        ):
            st.session_state.pop(k, None)

    def _mostra_bacheca_feedback_admin(self, viewer_user_id):
        """Messaggi dall'amministratore: in evidenza all'apertura profilo se non letti."""
        rows = self.auth.get_messaggi_feedback_admin_per_utente(viewer_user_id, limit=40)
        if not rows:
            return
        n_unread = self.auth.conta_messaggi_feedback_admin_non_letti(viewer_user_id)
        layout_kit.ensure_styles()

        def _riga_storico(r, *, key_suffix: str):
            mid = r.get("id")
            dt = str(r.get("data_creazione") or "")[:19]
            who = (r.get("admin_username") or "").strip() or "amministratore"
            c_txt, c_del = st.columns([5, 1])
            with c_txt:
                st.markdown(f"**{r.get('titolo', '—')}**  \n_{dt}_ · da @{who}")
                if r.get("testo"):
                    st.markdown(r["testo"])
            with c_del:
                if mid is not None and st.button(
                    "Elimina",
                    key=f"fb_del_{viewer_user_id}_{mid}_{key_suffix}",
                    type="secondary",
                    width="stretch",
                ):
                    if self.auth.elimina_messaggio_feedback_admin(mid, viewer_user_id):
                        st.rerun()
                    else:
                        st.error("Eliminazione non riuscita.")
            st.divider()

        if n_unread:
            with st.container(border=True):
                layout_kit.preview_head(
                    f"Messaggi dall’amministratore · {n_unread} da leggere",
                    "Leggi qui sotto, poi segna come letti. Possono riguardare documenti, fase o piano.",
                )
                unread_rows = [r for r in rows if not bool(r.get("letto"))]
                for r in unread_rows:
                    dt = str(r.get("data_creazione") or "")[:19]
                    who = (r.get("admin_username") or "").strip() or "amministratore"
                    with st.container(border=True):
                        st.markdown(f"**🔔 {r.get('titolo', '—')}**")
                        st.caption(f"{dt} · da @{who}")
                        if r.get("testo"):
                            st.markdown(r["testo"])
                if st.button(
                    "✓ Segna tutti come letti",
                    key=f"fb_mark_read_all_{viewer_user_id}",
                    type="primary",
                ):
                    self.auth.marca_feedback_admin_letti_tutti(viewer_user_id)
                    st.rerun()
                letti = [r for r in rows if bool(r.get("letto"))]
                if letti:
                    with st.expander(f"Archivio ({len(letti)} già letti)", expanded=False):
                        st.caption("Puoi eliminare singoli messaggi o svuotare lo storico già letto.")
                        if st.button(
                            "Svuota storico letti",
                            key=f"fb_del_all_read_in_unread_{viewer_user_id}",
                            type="secondary",
                        ):
                            self.auth.elimina_messaggi_feedback_admin_letti(viewer_user_id)
                            st.rerun()
                        for r in letti:
                            _riga_storico(r, key_suffix="arch")
            return

        # Nessun non letto: riga sobria sopra il menu (cronologia in expander)
        with st.container(border=True):
            layout_kit.preview_head(
                "Messaggi dall’amministratore",
                "Nessun messaggio da leggere",
            )
            with st.expander("Apri storico", expanded=False):
                st.caption("Comunicazioni su documenti, fase, piano o note. Puoi eliminarle dallo storico.")
                if st.button(
                    "Svuota storico",
                    key=f"fb_del_all_read_{viewer_user_id}",
                    type="secondary",
                ):
                    n = self.auth.elimina_messaggi_feedback_admin_letti(viewer_user_id)
                    if n:
                        st.rerun()
                for r in rows:
                    _riga_storico(r, key_suffix="hist")

    def _mostra_inbox_admin_utenti(self, admin_user_id):
        """Casella messaggi/richieste provenienti dagli utenti (es. cambio piano)."""
        import json

        from core.product_entitlements import COMMERCIAL_LABELS, commercial_label

        try:
            n_unread = self.auth.conta_messaggi_inbox_admin_non_letti()
            n_piano = self.auth.conta_richieste_piano_in_attesa()
            msgs = self.auth.get_messaggi_inbox_admin(limit=40)
            pending_piani = self.auth.get_richieste_piano_abbonamento(
                limit=30, solo_in_attesa=True
            )
            # Allinea messaggi legacy già gestiti (niente Approva/Rifiuta su richieste chiuse)
            _reconciled = False
            for m in msgs or []:
                if m.get("tipo") != "richiesta_piano":
                    continue
                raw_meta = m.get("meta_json")
                meta = {}
                if raw_meta:
                    try:
                        meta = (
                            json.loads(raw_meta)
                            if isinstance(raw_meta, str)
                            else (raw_meta or {})
                        )
                    except Exception:
                        meta = {}
                rid_m = meta.get("richiesta_id")
                if rid_m is None:
                    continue
                stato_r = self.auth.get_stato_richiesta_piano(rid_m)
                if stato_r not in ("approvato", "rifiutato"):
                    continue
                titolo = (m.get("titolo") or "").strip()
                gia_ok = titolo.startswith("✓ Piano") or titolo.startswith("✕ Piano")
                if gia_ok and m.get("letto"):
                    continue
                try:
                    self.auth.marca_inbox_richiesta_piano_gestita(rid_m, esito=stato_r)
                    _reconciled = True
                except Exception:
                    pass
            if _reconciled:
                n_unread = self.auth.conta_messaggi_inbox_admin_non_letti()
                msgs = self.auth.get_messaggi_inbox_admin(limit=40)
        except Exception as e:
            st.caption(f"Inbox admin non disponibile: {e}")
            return

        layout_kit.ensure_styles()
        flash = st.session_state.pop("_flash_inbox_admin", None)
        flash_e = st.session_state.pop("_flash_inbox_admin_err", None)
        titolo_box = "Casella — comunicazioni con gli utenti"
        if n_unread or n_piano:
            parti = []
            if n_piano:
                parti.append(f"{n_piano} piano in attesa")
            if n_unread:
                parti.append(f"{n_unread} non lett{'o' if n_unread == 1 else 'i'}")
            titolo_box = "Casella — " + " · ".join(parti)

        with st.container(border=True):
            layout_kit.preview_head(
                titolo_box,
                "Qui arrivano le richieste degli account (piano, documenti) e puoi rispondere.",
            )
            if flash:
                st.success(flash)
            if flash_e:
                st.warning(flash_e)
            st.caption(
                "L’amministratore non gestisce i pazienti: gestisce gli **utenti** della piattaforma "
                "e le loro richieste. Approvare un piano applica il listino all’account (pagamento offline)."
            )

            # Coda piano: fonte di verità (anche se il messaggio inbox mancava)
            if pending_piani:
                st.markdown("##### Richieste cambio piano")
                for r in pending_piani:
                    rid = r.get("id")
                    who = (r.get("username") or "").strip() or f"id {r.get('user_id')}"
                    da = commercial_label(r.get("piano_da")) if r.get("piano_da") else "—"
                    a = COMMERCIAL_LABELS.get(r.get("piano_a"), r.get("piano_a") or "—")
                    dt = str(r.get("data_richiesta") or "")[:19]
                    with st.expander(
                        f"🔔 Piano · @{who}: {da} → {a} · {dt}",
                        expanded=True,
                    ):
                        nota = r.get("nota")
                        risposte = {}
                        if nota:
                            try:
                                risposte = (
                                    json.loads(nota)
                                    if isinstance(nota, str) and str(nota).strip().startswith("{")
                                    else {}
                                )
                            except Exception:
                                risposte = {}
                        if risposte:
                            for k, lab in (
                                ("motivo", "Motivo"),
                                ("tempistica", "Tempistica"),
                                ("soddisfazione", "Soddisfazione"),
                                ("dettaglio", "Nota"),
                            ):
                                v = risposte.get(k)
                                if v:
                                    st.markdown(f"- **{lab}:** {v}")
                            sblocchi = risposte.get("sblocchi") or []
                            if sblocchi:
                                st.caption("Sblocchi: " + " · ".join(str(x) for x in sblocchi))
                        elif nota:
                            st.caption(str(nota)[:500])
                        c1, c2 = st.columns(2)
                        with c1:
                            if st.button(
                                "Approva e applica piano",
                                key=f"inbox_admin_ok_piano_r_{rid}",
                                type="primary",
                                width="stretch",
                            ):
                                ok, msg = self.auth.approva_richiesta_piano(
                                    rid, admin_user_id
                                )
                                st.session_state[
                                    "_flash_inbox_admin" if ok else "_flash_inbox_admin_err"
                                ] = msg
                                st.rerun()
                        with c2:
                            if st.button(
                                "Rifiuta",
                                key=f"inbox_admin_no_piano_r_{rid}",
                                type="secondary",
                                width="stretch",
                            ):
                                ok, msg = self.auth.rifiuta_richiesta_piano(
                                    rid, admin_user_id
                                )
                                st.session_state[
                                    "_flash_inbox_admin" if ok else "_flash_inbox_admin_err"
                                ] = msg
                                st.rerun()
            else:
                st.caption("Nessuna richiesta di cambio piano in attesa.")

            st.markdown("##### Altri messaggi")
            if n_unread:
                if st.button(
                    "Segna tutti come letti",
                    key=f"inbox_admin_mark_all_{admin_user_id}",
                    type="secondary",
                ):
                    self.auth.marca_tutti_inbox_admin_letti()
                    st.rerun()

            # Evita duplicati: coda piano in attesa già mostrata sopra
            altri = []
            pending_ids = {int(p["id"]) for p in (pending_piani or []) if p.get("id") is not None}
            for m in msgs or []:
                if m.get("tipo") != "richiesta_piano":
                    altri.append(m)
                    continue
                meta = {}
                raw_meta = m.get("meta_json")
                if raw_meta:
                    try:
                        meta = json.loads(raw_meta) if isinstance(raw_meta, str) else (raw_meta or {})
                    except Exception:
                        meta = {}
                rid_m = meta.get("richiesta_id")
                try:
                    rid_m = int(rid_m) if rid_m is not None else None
                except (TypeError, ValueError):
                    rid_m = None
                if rid_m is not None and rid_m in pending_ids:
                    continue
                altri.append(m)

            if not altri:
                st.caption("Nessun altro messaggio.")
            for m in altri:
                mid = m.get("id")
                unread = not bool(m.get("letto"))
                dt = str(m.get("data_creazione") or "")[:19]
                who = (m.get("username") or "").strip() or f"id {m.get('user_id')}"
                em = (m.get("email") or "").strip()
                pref = "🔔 " if unread else ""
                with st.expander(
                    f"{pref}{m.get('titolo') or 'Messaggio'} · @{who} · {dt}",
                    expanded=unread,
                ):
                    if em:
                        st.caption(em)
                    if m.get("testo"):
                        st.markdown(m["testo"])
                    meta = {}
                    raw_meta = m.get("meta_json")
                    if raw_meta:
                        try:
                            meta = json.loads(raw_meta) if isinstance(raw_meta, str) else (raw_meta or {})
                        except Exception:
                            meta = {}
                    richiesta_id = meta.get("richiesta_id")
                    if m.get("tipo") == "richiesta_piano" and richiesta_id:
                        piano_a = meta.get("piano_a") or ""
                        stato_r = self.auth.get_stato_richiesta_piano(richiesta_id)
                        st.caption(
                            f"Piano richiesto: **{COMMERCIAL_LABELS.get(piano_a, piano_a)}** · "
                            f"richiesta #{richiesta_id}"
                        )
                        if stato_r == "approvato":
                            st.success(
                                "Richiesta **approvata** — piano già applicato all’account. "
                                "Nessuna altra azione necessaria."
                            )
                        elif stato_r == "rifiutato":
                            st.info(
                                "Richiesta **rifiutata**. Nessuna altra azione necessaria."
                            )
                        elif stato_r == "in_attesa":
                            c1, c2, c3 = st.columns(3)
                            with c1:
                                if st.button(
                                    "Approva e applica piano",
                                    key=f"inbox_admin_ok_piano_{mid}",
                                    type="primary",
                                    width="stretch",
                                ):
                                    ok, msg = self.auth.approva_richiesta_piano(
                                        richiesta_id, admin_user_id
                                    )
                                    st.session_state[
                                        "_flash_inbox_admin" if ok else "_flash_inbox_admin_err"
                                    ] = msg
                                    st.rerun()
                            with c2:
                                if st.button(
                                    "Rifiuta",
                                    key=f"inbox_admin_no_piano_{mid}",
                                    type="secondary",
                                    width="stretch",
                                ):
                                    ok, msg = self.auth.rifiuta_richiesta_piano(
                                        richiesta_id, admin_user_id
                                    )
                                    st.session_state[
                                        "_flash_inbox_admin" if ok else "_flash_inbox_admin_err"
                                    ] = msg
                                    st.rerun()
                            with c3:
                                if unread and st.button(
                                    "Segna letto",
                                    key=f"inbox_admin_read_{mid}",
                                    type="secondary",
                                    width="stretch",
                                ):
                                    self.auth.marca_messaggio_inbox_admin_letto(mid)
                                    st.rerun()
                        else:
                            st.caption("Stato richiesta non disponibile.")
                        if stato_r in ("approvato", "rifiutato") and unread:
                            if st.button(
                                "Segna come letto",
                                key=f"inbox_admin_read_piano_done_{mid}",
                                type="secondary",
                            ):
                                self.auth.marca_messaggio_inbox_admin_letto(mid)
                                st.rerun()
                    elif unread:
                        if st.button(
                            "Segna come letto",
                            key=f"inbox_admin_read_only_{mid}",
                            type="secondary",
                        ):
                            self.auth.marca_messaggio_inbox_admin_letto(mid)
                            st.rerun()
                    # Risposta rapida all'utente
                    dest = m.get("user_id")
                    if dest and dest != admin_user_id:
                        PaginaGestioneUtenti._widget_invia_feedback_admin(
                            self.auth, dest, key_prefix=f"inbox_reply_{mid}"
                        )

    @staticmethod
    def _widget_invia_feedback_admin(auth, dest_user_id, key_prefix: str):
        """Form admin → utente (compliance, scheda GDPR, …)."""
        sess = st.session_state.get("user") or {}
        if sess.get("ruolo") != "admin":
            return
        uid_adm = sess.get("user_id")
        if not dest_user_id or dest_user_id == uid_adm:
            return
        with st.expander("📨 Invia messaggio / feedback all'utente", expanded=False):
            st.caption(
                "Il messaggio compare in **Gestione utenti → Il Mio Profilo**, tab **Dati personali**, in cima alla pagina."
            )
            with st.form(key=f"fbadm_form_{key_prefix}"):
                tit = st.text_input("Oggetto", placeholder="Es. Manca la dichiarazione collaboratore (Fase 1)")
                txt = st.text_area("Testo del messaggio", height=140, placeholder="Istruzioni chiare per l'utente…")
                send = st.form_submit_button("📤 Invia messaggio", type="primary")
            if send:
                if not (tit or "").strip():
                    st.warning("Inserisci almeno l'oggetto.")
                elif auth.invia_messaggio_feedback_admin(dest_user_id, tit, txt, uid_adm):
                    st.success("Messaggio inviato. L'utente lo vedrà al prossimo accesso al profilo.")
                    st.rerun()
                else:
                    st.error("Invio non riuscito (verifica di essere connesso come amministratore).")

    @staticmethod
    def _project_root_dir():
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    @staticmethod
    def _resolve_contract_file_path(path_str):
        """Path DB può essere relativo: prova cwd, root progetto (Config), parent di ui/."""
        if not path_str or not str(path_str).strip():
            return None
        p = os.path.normpath(str(path_str).strip())
        if os.path.isabs(p) and os.path.isfile(p):
            return p
        for base in (os.getcwd(), str(Config._PROJECT_ROOT), PaginaGestioneUtenti._project_root_dir()):
            cand = os.path.normpath(os.path.join(base, p))
            if os.path.isfile(cand):
                return cand
        return p

    @staticmethod
    def _contratto_ha_pdf_in_db(row) -> bool:
        """True solo se risulta un upload/archiviazione PDF (path o data caricamento), non solo stato 'In attesa'."""
        if not row:
            return False
        fp = row.get("file_path_firmato")
        if fp is not None and str(fp).strip():
            return True
        if row.get("data_caricamento_firmato"):
            return True
        return False

    def _render_archivio_pdf_compact(
        self,
        *,
        subtitle: str,
        items: list,
        caption: str = None,
    ) -> None:
        """
        Card archivio PDF: una riga per documento (stato | Scarica).
        items: dict con chiavi label, ha_pdf, stato, data_car, path, file_name, key;
               opzionale path_hint (admin).
        """
        layout_kit.ensure_styles()
        with st.container(border=True):
            layout_kit.preview_head("Archivio PDF firmati", subtitle)
            if caption:
                st.caption(caption)
            for it in items:
                label = it.get("label") or "Documento"
                ha_pdf = bool(it.get("ha_pdf"))
                stato = it.get("stato") or "Non compilato"
                data_car = (it.get("data_car") or "")[:19]
                path = it.get("path")
                c_l, c_r = st.columns([2.2, 1])
                with c_l:
                    if ha_pdf:
                        st.markdown(f"**{label}** · in archivio")
                        st.caption(data_car or stato)
                        if it.get("path_hint"):
                            st.caption(f"`{it['path_hint']}`")
                    elif stato in ("In attesa approvazione", "Approvato", "Rifiutato"):
                        st.markdown(f"**{label}** · in coda senza PDF")
                        st.caption(f"Stato: {stato}")
                    else:
                        st.markdown(f"**{label}** · non ancora caricato")
                        st.caption(it.get("empty_hint") or "PDF non ancora registrato")
                with c_r:
                    if not ha_pdf:
                        continue
                    resolved = self._resolve_contract_file_path(path) if path else None
                    if resolved and os.path.isfile(resolved):
                        try:
                            with open(resolved, "rb") as f:
                                pdf_data = f.read()
                            st.download_button(
                                label="Scarica",
                                data=pdf_data,
                                file_name=it.get("file_name") or "documento.pdf",
                                mime="application/pdf",
                                key=it["key"],
                                width="stretch",
                                type="secondary",
                            )
                        except (FileNotFoundError, IOError, OSError):
                            st.caption("File assente")
                        except Exception as e:
                            error_type = str(type(e).__name__)
                            if (
                                "MediaFileStorageError" not in error_type
                                and "Bad filename" not in str(e)
                            ):
                                st.caption("Download non disponibile")
                    else:
                        st.caption("Path non valido")

    @staticmethod
    def _dati_compilati_as_dict(row) -> dict:
        if not row:
            return {}
        raw = row.get("dati_compilati")
        if raw is None:
            return {}
        if isinstance(raw, dict):
            return raw
        try:
            return json.loads(raw) if isinstance(raw, str) else {}
        except Exception:
            return {}

    @staticmethod
    def _firma_schermo_png_bytes(contratto_row, nda_row):
        """Decodifica firma_su_schermo_png_b64 da una delle due righe contratto; None se assente o non PNG valido."""
        import base64
        for row in (contratto_row, nda_row):
            if not row:
                continue
            d = PaginaGestioneUtenti._dati_compilati_as_dict(row)
            b64 = d.get("firma_su_schermo_png_b64")
            if not isinstance(b64, str) or not b64.strip():
                continue
            try:
                raw = base64.b64decode(b64.strip())
            except Exception:
                continue
            if len(raw) < 24 or raw[:4] != b"\x89PNG":
                continue
            return raw
        return None

    def _resolve_firma_master(self, user_id, contratto_row=None, nda_row=None):
        """Firma master dal profilo; fallback da Contratto/NDA già firmati (e migrazione sul profilo)."""
        master = self.auth.get_firma_master_utente(user_id)
        if master:
            return master
        png = self._firma_schermo_png_bytes(contratto_row, nda_row)
        if not png:
            return None
        ft = ""
        for row in (contratto_row, nda_row):
            d = self._dati_compilati_as_dict(row)
            ft = (d.get("firma_testuale") or "").strip()
            if ft:
                break
        self.auth.salva_firma_master_utente(user_id, png, ft)
        return self.auth.get_firma_master_utente(user_id)

    def _render_firma_master_o_canvas(
        self,
        *,
        user_id,
        user_data,
        key_prefix: str,
        documento_etichetta: str,
        conferma_label: str,
        on_success,
        contratto_row=None,
        nda_row=None,
    ) -> None:
        """
        Se esiste firma master in DB: anteprima + flag consenso esplicito.
        Altrimenti (o se l'utente chiede di ridisegnare): canvas.
        ``on_success(firma_png: bytes, firma_testuale: str) -> tuple[bool, str]``
        """
        force_key = f"{key_prefix}_force_canvas"
        force_canvas = bool(st.session_state.get(force_key))
        master = self._resolve_firma_master(user_id, contratto_row, nda_row)

        if master and not force_canvas:
            st.caption(
                f"Firma già registrata nel database"
                + (f" ({master.get('data_iso')[:19]})" if master.get("data_iso") else "")
                + ". Spunta il consenso sotto per usarla; altrimenti «Ridisegna firma» riapre il canvas."
            )
            if master.get("testuale"):
                st.caption(f"Firmatario: **{master['testuale']}**")
            try:
                st.image(master["png_bytes"], width=280, caption="Anteprima firma registrata")
            except Exception:
                st.info("Firma registrata (anteprima non visualizzabile).")

            consenso = st.checkbox(
                f"Selezionando questa casella do il consenso: verrà utilizzata la mia firma "
                f"già registrata nel database per convalidare i dati di **{documento_etichetta}**, "
                f"senza ridisegnarla. Se non ci fosse una firma registrata, si riaprirebbe il canvas.",
                key=f"{key_prefix}_consenso_master",
                value=False,
            )
            c1, c2 = st.columns(2)
            with c1:
                if st.button(
                    conferma_label,
                    key=f"{key_prefix}_ok_master",
                    type="primary",
                    width="stretch",
                    disabled=not consenso,
                ):
                    if not consenso:
                        st.error("Spunta il consenso per usare la firma registrata.")
                    else:
                        ft = master.get("testuale") or self._prefill_nome_cognome_firma_testuale(
                            user_data
                        )
                        ok, msg = on_success(master["png_bytes"], ft)
                        if ok:
                            self._invalida_session_cache_contratti()
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
            with c2:
                if st.button(
                    "Ridisegna firma",
                    key=f"{key_prefix}_ridisegna",
                    width="stretch",
                ):
                    st.session_state[force_key] = True
                    st.rerun()
            return

        # Nessuna firma master (o ridisegno richiesto) → canvas
        if st_canvas_contratti is None:
            st.warning(
                "Per la firma grafica sul server è necessario: `pip install streamlit-drawable-canvas`"
            )
            return

        if force_canvas and master:
            st.info("Ridisegna la firma nel riquadro. Al conferma sostituirà quella registrata sul profilo.")
            if st.button("Annulla: usa firma già registrata", key=f"{key_prefix}_annulla_ridisegno"):
                st.session_state.pop(force_key, None)
                st.rerun()
        else:
            st.caption(
                "Nessuna firma registrata sul profilo: disegna qui sotto. "
                "Verrà salvata nel database e riusabile sui documenti successivi (con consenso)."
            )

        _sess_img = f"{key_prefix}_img"
        _sess_clr = f"{key_prefix}_clr"
        if _sess_clr not in st.session_state:
            st.session_state[_sess_clr] = 1
        elif st.session_state[_sess_clr] == 0:
            st.session_state[_sess_clr] = 1
        _ft_key = f"{key_prefix}_txt"
        self._widget_firma_testuale(
            _ft_key,
            user_data,
            "Nome e cognome del firmatario (testo leggibile, obbligatorio)",
        )
        st.caption("Disegna nel riquadro bianco (mouse o touch).")
        _ck = f"{key_prefix}_cv_{st.session_state[_sess_clr]}"
        self._css_firma_canvas_drawable()
        with PaginaGestioneUtenti._container_firma_canvas():
            _res = st_canvas_contratti(key=_ck, **self._kwargs_st_canvas_firma())
        PaginaGestioneUtenti._nudge_drawable_canvas_layout()
        if _res is not None and _res.image_data is not None:
            st.session_state[_sess_img] = _res.image_data
        ccb, ccf = st.columns([1, 2])
        with ccb:
            if st.button("Cancella", key=f"{key_prefix}_canc", width="stretch"):
                st.session_state.pop(_sess_img, None)
                st.session_state[_sess_clr] = st.session_state.get(_sess_clr, 0) + 1
                st.rerun()
        with ccf:
            if st.button(
                conferma_label,
                key=f"{key_prefix}_ok_canvas",
                type="primary",
                width="stretch",
            ):
                img_data = st.session_state.get(_sess_img)
                _ftv = (st.session_state.get(_ft_key) or "").strip()
                if not _ftv:
                    st.error("Inserisci nome e cognome del firmatario in testo leggibile.")
                elif img_data is None:
                    st.error("Disegna la firma nel riquadro prima di confermare.")
                else:
                    try:
                        img = Image.fromarray(np.asarray(img_data, dtype=np.uint8), mode="RGBA")
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        firma_png = buf.getvalue()
                        self.auth.salva_firma_master_utente(user_id, firma_png, _ftv)
                        st.session_state.pop(force_key, None)
                        ok, msg = on_success(firma_png, _ftv)
                        if ok:
                            st.session_state.pop(_sess_img, None)
                            self._invalida_session_cache_contratti()
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)
                    except Exception as ex:
                        st.error(f"Errore elaborazione firma: {ex}")

    @staticmethod
    def _css_firma_canvas_drawable():
        """Rende visibile l'iframe di streamlit-drawable-canvas con tema Streamlit scuro (spesso altrimenti trasparente)."""
        _css_flag = "_anetomy_drawable_canvas_css_v4"
        if st.session_state.get(_css_flag):
            return
        st.markdown(
            """
            <style>
            /* Contenitore Streamlit del componente: senza min-height l’iframe può montare a altezza 0 (tab GDPR / tema scuro). */
            [data-testid="stCustomComponentV1"] {
                min-height: 228px !important;
                display: block !important;
            }
            /* Canvas dentro contenitore bordato Streamlit */
            div[data-testid="stVerticalBlockBorderWrapper"] iframe {
                min-height: 220px !important;
                min-width: 280px !important;
                width: 100% !important;
                max-width: 700px !important;
                height: 220px !important;
                background-color: #ffffff !important;
                border: 2px solid #64748b !important;
                border-radius: 8px;
                box-sizing: border-box;
            }
            /* drawable-canvas: iframe titolo fisso nella build ufficiale */
            iframe[title="streamlit_drawable_canvas"],
            [data-testid="stCustomComponentV1"] iframe,
            div[data-testid="element-container"] iframe[title="streamlit_drawable_canvas"] {
                min-height: 220px !important;
                height: 220px !important;
                min-width: 280px !important;
                width: 100% !important;
                max-width: 700px !important;
                background-color: #ffffff !important;
                border: 2px solid #64748b !important;
                border-radius: 8px;
                box-sizing: border-box;
                opacity: 1 !important;
                visibility: visible !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
        st.session_state[_css_flag] = True

    @staticmethod
    def _nudge_drawable_canvas_layout():
        """Dopo il mount, un resize ritardato aiuta Fabric/iframe dentro tab a calcolare le dimensioni (riquadro bianco)."""
        try:
            st.components.v1.html(
                "<script>"
                "function n(){ window.dispatchEvent(new Event('resize')); }"
                "setTimeout(n, 40);"
                "setTimeout(n, 200);"
                "setTimeout(n, 600);"
                "</script>",
                height=0,
                width=0,
            )
        except Exception:
            pass

    @staticmethod
    def _container_firma_canvas():
        """Contenitore con bordo se supportato (Streamlit ≥ 1.29), altrimenti container semplice."""
        try:
            return st.container(border=True)
        except TypeError:
            return st.container()

    @staticmethod
    def _nota_stato_approvazione_documenti_card(user_dict):
        """Testo breve per riepilogo utente (Gestione utenti): stato legale / documenti."""
        role = (user_dict.get("ruolo") or "").lower()
        if role == "admin":
            return (
                "caption",
                "📋 **Approvazione documenti:** non applicabile (account amministratore).",
            )
        usl = user_dict.get("user_status_legale")
        if usl == "Approved":
            return (
                "ok",
                "📋 **Approvazione documenti:** **Approvata** — accesso AI coerente con documentazione (salvo altri blocchi di fase).",
            )
        if usl == "Pending":
            return (
                "warn",
                "📋 **Approvazione documenti:** **In sospeso** — contratti/GDPR da completare o in verifica; l’accesso AI può risultare bloccato.",
            )
        return (
            "info",
            "📋 **Approvazione documenti:** **Non impostata** — considerare da completare (come Pending).",
        )

    @staticmethod
    def _kwargs_st_canvas_firma():
        """width/height e sfondo bianco espliciti: senza, il riquadro può non comparire (tema scuro)."""
        return dict(
            fill_color="rgba(0, 0, 0, 1)",
            stroke_width=3,
            stroke_color="#0f172a",
            background_color="#ffffff",
            height=220,
            width=600,
            drawing_mode="freedraw",
            display_toolbar=False,
            update_streamlit=True,
            point_display_radius=2,
        )

    @staticmethod
    def _prefill_nome_cognome_firma_testuale(user_data):
        if not user_data:
            return ""
        n = f"{user_data.get('nome', '') or ''} {user_data.get('cognome', '') or ''}".strip()
        return n or (user_data.get("username") or "")

    def _widget_firma_testuale(self, widget_key: str, user_data, label: str):
        """Campo nome/cognome sopra il canvas; precompila dal profilo alla prima apertura."""
        init_k = f"{widget_key}_prefill_done"
        if init_k not in st.session_state:
            st.session_state[widget_key] = PaginaGestioneUtenti._prefill_nome_cognome_firma_testuale(
                user_data
            )
            st.session_state[init_k] = True
        return st.text_input(
            label,
            key=widget_key,
            placeholder="Nome e cognome in stampatello o leggibile",
        )

    def _archivia_pdfs_firma_schermo(
        self,
        user_id,
        user_data_completo,
        contratto_row,
        nda_row,
        firma_png: bytes,
        firma_testuale: str = None,
    ):
        """
        Genera Contratto e/o NDA con firma PNG, salva sotto contratti_firmati/user_<id>/,
        aggiorna DB (salva_contratto_firmato). Solo righe senza PDF già registrato.
        """
        from ui.components import UIComponents

        if not user_id or not firma_png or not user_data_completo:
            return False, "Dati insufficienti (profilo utente o firma non disponibili)."
        ft = (firma_testuale or "").strip()
        if not ft and contratto_row:
            ft = (self._dati_compilati_as_dict(contratto_row).get("firma_testuale") or "").strip()
        if not ft and nda_row:
            ft = (self._dati_compilati_as_dict(nda_row).get("firma_testuale") or "").strip()
        done = []
        contratti_dir = Config.contratti_firmati_user_dir(user_id)
        contratti_dir.mkdir(parents=True, exist_ok=True)

        def _ts():
            return datetime.now().strftime("%Y%m%d_%H%M%S")

        if contratto_row and not self._contratto_ha_pdf_in_db(contratto_row):
            dati_c = dict(self._dati_compilati_as_dict(contratto_row))
            if ft:
                dati_c["firma_testuale"] = ft
            pdf_b = UIComponents._genera_contratto_pdf(
                user_data=user_data_completo,
                dati_compilati=dati_c if dati_c else None,
                firma_partecipante_png=firma_png,
                firma_testuale=ft,
            )
            if not pdf_b:
                return False, "Generazione PDF contratto non riuscita."
            fp = str(contratti_dir / f"contratto_co_sviluppo_{_ts()}.pdf")
            with open(fp, "wb") as f:
                f.write(pdf_b)
            self.auth.salva_contratto_firmato(user_id, "contratto_co_sviluppo", fp)
            done.append("Contratto")

        if nda_row and not self._contratto_ha_pdf_in_db(nda_row):
            pdf_n = UIComponents._genera_nda_pdf(
                user_data=user_data_completo,
                firma_ricevente_png=firma_png,
                firma_testuale=ft,
            )
            if not pdf_n:
                return (
                    False,
                    "Generazione PDF NDA non riuscita."
                    + (" Il contratto è stato comunque archiviato." if done else ""),
                )
            fp = str(contratti_dir / f"nda_{_ts()}.pdf")
            with open(fp, "wb") as f:
                f.write(pdf_n)
            self.auth.salva_contratto_firmato(user_id, "nda", fp)
            done.append("NDA")

        if not done:
            return False, "Nessun PDF da generare: risultano già archiviati o mancano le righe contratto/NDA."
        return True, "Archiviati: " + ", ".join(done) + f" in `{contratti_dir}`."

    def _archivia_nomina_firma_schermo(
        self, user_id, user_data_completo, firma_png: bytes, firma_testuale: str = None
    ):
        """Genera PDF Nomina come incaricato con firma PNG, salva in `contratti_firmati`, aggiorna tabella `contratti`."""
        from core.pdf_generator_reportlab import PDFGeneratorReportLab

        if not user_id or not firma_png or not user_data_completo:
            return False, "Dati insufficienti (profilo utente o firma non disponibili)."
        ft = (firma_testuale or "").strip()
        contratti_utente = self.auth.get_contratti_utente(user_id)
        nomina = self._pick_contratto_row(contratti_utente, "nomina_responsabile")
        if nomina and self._contratto_ha_pdf_in_db(nomina):
            return False, "La Nomina risulta già archiviata con PDF."

        iso = datetime.now().isoformat(timespec="seconds")
        firma_b64 = base64.b64encode(firma_png).decode("ascii")
        merge_firma = {
            "firma_su_schermo_png_b64": firma_b64,
            "firma_su_schermo_data_iso": iso,
        }
        if ft:
            merge_firma["firma_testuale"] = ft
        if not nomina:
            self.auth.salva_contratto(
                user_id,
                "nomina_responsabile",
                dati_compilati=merge_firma,
                stato="In compilazione",
            )
        else:
            self.auth.merge_dati_compilati_contratto(
                user_id, "nomina_responsabile", merge_firma
            )

        try:
            gen = PDFGeneratorReportLab()
            pdf_b = gen.genera_nomina_incaricato(
                user_data_completo,
                firma_incaricato_png=firma_png,
                data_firma_iso=iso,
                firma_testuale=ft,
            )
        except Exception as ex:
            return False, f"Generazione PDF Nomina non riuscita: {ex}"
        if not pdf_b:
            return False, "Generazione PDF Nomina non riuscita."

        contratti_dir = Config.contratti_firmati_user_dir(user_id)
        contratti_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fp = str(contratti_dir / f"nomina_incaricato_{ts}.pdf")
        with open(fp, "wb") as f:
            f.write(pdf_b)
        if not self.auth.salva_contratto_firmato(user_id, "nomina_responsabile", fp):
            return False, "Salvataggio Nomina nel database non riuscito."
        return True, f"Nomina archiviata in `{fp}`."

    def _archivia_integrazione_firma_schermo(
        self, user_id, user_data_completo, firma_png: bytes, firma_testuale: str = None
    ):
        """Genera PDF Integrazione al Registro con firma del titolare, salva in archivio e tabella `contratti`."""
        if not user_id or not firma_png or not user_data_completo:
            return False, "Dati insufficienti (profilo utente o firma non disponibili)."
        ft = (firma_testuale or "").strip()
        contratti_utente = self.auth.get_contratti_utente(user_id)
        row = self._pick_contratto_row(contratti_utente, "integrazione_registro")
        if row and self._contratto_ha_pdf_in_db(row):
            return False, "L'Integrazione al Registro risulta già archiviata con PDF."

        iso = datetime.now().isoformat(timespec="seconds")
        firma_b64 = base64.b64encode(firma_png).decode("ascii")
        merge_firma = {
            "firma_su_schermo_png_b64": firma_b64,
            "firma_su_schermo_data_iso": iso,
        }
        if ft:
            merge_firma["firma_testuale"] = ft
        if not row:
            self.auth.salva_contratto(
                user_id,
                "integrazione_registro",
                dati_compilati=merge_firma,
                stato="In compilazione",
            )
        else:
            self.auth.merge_dati_compilati_contratto(
                user_id, "integrazione_registro", merge_firma
            )

        pdf_b = self._genera_pdf_integrazione_registro_trattamenti(
            user_id=user_id,
            firma_titolare_png=firma_png,
            data_firma_iso=iso,
            firma_testuale=ft,
        )
        if not pdf_b:
            return False, "Generazione PDF Integrazione al Registro non riuscita."

        contratti_dir = Config.contratti_firmati_user_dir(user_id)
        contratti_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fp = str(contratti_dir / f"integrazione_registro_{ts}.pdf")
        with open(fp, "wb") as f:
            f.write(pdf_b)
        if not self.auth.salva_contratto_firmato(user_id, "integrazione_registro", fp):
            return False, "Salvataggio Integrazione nel database non riuscito."
        return True, f"Integrazione al Registro archiviata in `{fp}`."

    @staticmethod
    def _pick_contratto_row(contratti_utente, tipo_documento):
        """
        Più righe per stesso tipo (es. bozze successive): usa quella con PDF caricato,
        altrimenti la riga con id più alto. Evita che next() prenda una bozza vuota.
        """
        matches = [c for c in (contratti_utente or []) if c.get("tipo_documento") == tipo_documento]
        if not matches:
            return None
        with_file = [c for c in matches if c.get("file_path_firmato")]
        pool = with_file if with_file else matches
        return max(pool, key=lambda c: (c.get("id") or 0))

    @staticmethod
    def _doc_in_coda_approvazione_admin(stato, file_path=None, data_approvazione=None):
        """
        True se l'admin può approvare/ripristinare il documento.
        Include disallineamenti: PDF o data approvazione presenti ma stato «In compilazione».
        """
        s = (stato or "").strip()
        if s == "In attesa approvazione":
            return True
        if s == "In compilazione" and (file_path or data_approvazione):
            return True
        return False

    @staticmethod
    def _doc_disallineato_in_compilazione(stato, file_path=None, data_approvazione=None):
        """PDF o approvazione passata ma stato ancora «In compilazione» (serve ripristino admin)."""
        s = (stato or "").strip()
        return s == "In compilazione" and bool(file_path or data_approvazione)
    
    def mostra(self):
        user_role = st.session_state.user['ruolo']
        current_user_id = st.session_state.user['user_id']
        
        # Titolo/guida: chrome in mostra_barra_nav_mobile_area_principale
        if user_role == "admin":
            st.caption(
                "Area piattaforma: **Casella**, **Account**, documenti e log — "
                "non i pazienti clinici. In **Utenti** puoi scegliere vista compatta o estesa."
            )

        # Chip ruolo/piano/accesso: solo profilo personale (operatore/supervisore).
        # L’admin non “ha un piano da aggiornare” qui: gestisce gli account altrui.
        if user_role in ("operatore", "supervisore"):
            # Messaggi admin in cima, sopra chip e menu profilo
            self._mostra_bacheca_feedback_admin(current_user_id)
            try:
                from ui.entitlements_ui import render_mio_profilo_ruolo_e_piano
                _sess = st.session_state.get("user") or {}
                render_mio_profilo_ruolo_e_piano(
                    user_dict=_sess,
                    user_id=current_user_id,
                )
            except Exception as e:
                st.caption(f"Riepilogo ruolo/piano non disponibile: {e}")
            # Pannello «Aggiorna piano»: solo chip + form, niente menu profilo sotto
            if st.session_state.get(f"profilo_explain_topic_{current_user_id}") == "piano":
                return
        
        # ✅ Operatori: vista "Il Mio Profilo" limitata (solo i propri dati)
        if user_role == 'operatore':
            # ✅ Cache per evitare query ripetute
            cache_key_operatore = f'user_data_operatore_{current_user_id}'
            cache_time_key_op = f'{cache_key_operatore}_time'
            
            # ✅ FIX: Controlla il cache senza modificare session_state se valido
            current_time = time.time()
            cache_time = st.session_state.get(cache_time_key_op, 0)
            
            if cache_key_operatore not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
                users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
                st.session_state[cache_key_operatore] = users
                st.session_state[cache_time_key_op] = current_time
            else:
                users = st.session_state[cache_key_operatore]
            if users:
                user_data = users[0]  # Prendi il primo (e unico) utente (se stesso)
                
                # Pill (non st.tabs): con le tab Streamlit esegue tutti i blocchi e il canvas firma resta 0×0.
                _prof_nav_op = ["Dati personali", "Documenti", "Costi API"]
                _sel_op = self._profilo_nav(
                    _prof_nav_op,
                    key=f"profilo_nav_op_v3_{current_user_id}",
                )
                if _sel_op == _prof_nav_op[0]:
                    if layout_kit.peek_profilo_nav_return() == "Documenti":
                        if st.button(
                            "← Torna a Documenti",
                            key=f"profilo_torna_documenti_op_{current_user_id}",
                            type="secondary",
                        ):
                            layout_kit.consume_profilo_nav_return()
                            layout_kit.request_profilo_nav("Documenti")
                            st.rerun()
                    if st.session_state.get('modifica_password_user') == current_user_id:
                        self._mostra_form_modifica_password(current_user_id, user_data.get('username', ''), user_role)
                    else:
                        self._profilo_page_header(
                            "Dati personali",
                            "Anagrafica, API Key Gemini, logo e dati per i documenti.",
                        )
                    user_data_completo_op = self._get_user_data_completo(current_user_id)
                    self._mostra_form_modifica_utente(
                        current_user_id,
                        user_data_completo_op if user_data_completo_op else user_data,
                        user_role,
                        key_prefix="profilo_operatore",
                    )
                elif _sel_op == _prof_nav_op[1]:
                    self._mostra_contratto_gdpr_operatore(current_user_id, user_data, user_role, context="profilo_personale")
                else:
                    self._mostra_costi_utilizzo_api(current_user_id, user_role)
            else:
                st.error("❌ Impossibile recuperare i tuoi dati. Contatta l'amministratore.")
            return
        
        # 🆕 Supervisori: vista "Il Mio Profilo" con tab (Dati Personali, GDPR, Costi, Gestione Utenti)
        elif user_role == 'supervisore':
            # ✅ Cache per evitare query ripetute
            cache_key_supervisore = f'user_data_supervisore_{current_user_id}'
            cache_time_key_sup = f'{cache_key_supervisore}_time'
            
            # ✅ FIX: Controlla il cache senza modificare session_state se valido
            current_time = time.time()
            cache_time = st.session_state.get(cache_time_key_sup, 0)
            
            if cache_key_supervisore not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
                users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
                st.session_state[cache_key_supervisore] = users
                st.session_state[cache_time_key_sup] = current_time
            else:
                users = st.session_state[cache_key_supervisore]
            
            if users:
                # Trova i dati del supervisore corrente
                user_data = None
                for u in users:
                    if u.get('id') == current_user_id:
                        user_data = u
                        break
                
                if not user_data:
                    # Se non trovato, usa il primo
                    user_data = users[0] if users else None
                
                if user_data:
                    _prof_nav_sup = [
                        "Dati personali",
                        "Documenti",
                        "Costi API",
                        "Gestione utenti",
                    ]
                    _sel_sup = self._profilo_nav(
                        _prof_nav_sup,
                        key=f"profilo_nav_sup_v3_{current_user_id}",
                    )
                    if _sel_sup == _prof_nav_sup[0]:
                        if layout_kit.peek_profilo_nav_return() == "Documenti":
                            if st.button(
                                "← Torna a Documenti",
                                key=f"profilo_torna_documenti_sup_{current_user_id}",
                                type="secondary",
                            ):
                                layout_kit.consume_profilo_nav_return()
                                layout_kit.request_profilo_nav("Documenti")
                                st.rerun()
                        if st.session_state.get('modifica_password_user') == current_user_id:
                            self._mostra_form_modifica_password(current_user_id, user_data.get('username', ''), user_role)
                        else:
                            self._profilo_page_header(
                                "Dati personali",
                                "Anagrafica, API Key Gemini, logo e dati per i documenti.",
                            )
                        user_data_completo_sup = self._get_user_data_completo(current_user_id)
                        self._mostra_form_modifica_utente(
                            current_user_id,
                            user_data_completo_sup if user_data_completo_sup else user_data,
                            user_role,
                            key_prefix="profilo_supervisore",
                        )
                    elif _sel_sup == _prof_nav_sup[1]:
                        self._mostra_contratto_gdpr_operatore(current_user_id, user_data, user_role, context="profilo_personale")
                    elif _sel_sup == _prof_nav_sup[2]:
                        self._mostra_costi_utilizzo_api(current_user_id, user_role)
                    else:
                        self._mostra_gestione_utenti_completa(user_role, current_user_id, users)
                else:
                    st.error("❌ Impossibile recuperare i tuoi dati. Contatta l'amministratore.")
            else:
                st.error("❌ Impossibile recuperare i tuoi dati. Contatta l'amministratore.")
            return
        
        elif user_role not in ['admin', 'supervisore']:
            st.error("❌ Accesso negato. Solo admin, supervisori e operatori possono accedere a questa pagina.")
            # Pulisci stati di modifica anche in caso di accesso negato
            if 'modifica_user_id' in st.session_state:
                del st.session_state.modifica_user_id
            if 'modifica_user_data' in st.session_state:
                del st.session_state.modifica_user_data
            if 'modifica_password_user' in st.session_state:
                del st.session_state.modifica_password_user
            if 'modifica_password_username' in st.session_state:
                del st.session_state.modifica_password_username
            return
        
        # ✅ Admin: mostra direttamente la gestione utenti (senza tab profilo personale)
        if user_role == 'admin':
            # Recupera utenti per admin
            current_user_id = st.session_state.user['user_id']
            cache_key_users = f'users_list_{user_role}_{current_user_id}'
            cache_time_key = f'{cache_key_users}_time'
            
            current_time = time.time()
            cache_time = st.session_state.get(cache_time_key, 0)
            
            if cache_key_users not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
                users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
                st.session_state[cache_key_users] = users
                st.session_state[cache_time_key] = current_time
            else:
                users = st.session_state[cache_key_users]
            
            # Mostra gestione utenti completa
            self._mostra_gestione_utenti_completa(user_role, current_user_id, users)
            return
    
    def _mostra_gestione_utenti_completa(self, user_role, current_user_id, users):
        """
        Mostra la sezione completa di gestione utenti (statistiche, tab, ecc.)
        Utilizzata sia per admin che per supervisori (dentro il tab Gestione Utenti)
        
        Args:
            user_role: Ruolo dell'utente corrente ('admin' o 'supervisore')
            current_user_id: ID dell'utente corrente
            users: Lista degli utenti già recuperata (passata come parametro per evitare query duplicate)
        """
        # Statistiche utenti - filtra in base al ruolo
        utenti_attivi = len([u for u in users if u['attivo']])
        utenti_disattivati = len([u for u in users if not u['attivo']])
        operatori_attivi = len([u for u in users if u['ruolo'] == 'operatore' and u['attivo']])
        
        # ✅ FIX: Conta sempre direttamente dal database per evitare problemi di cache
        # Questo assicura che il conteggio sia sempre aggiornato
        with self.auth.db.get_connection() as conn:
            cursor = conn.cursor()
            # Conta solo utenti visibili in base al ruolo
            if user_role == 'admin':
                cursor.execute("SELECT COUNT(*) FROM utenti WHERE user_status_legale = 'Approved'")
            elif user_role == 'supervisore' and current_user_id:
                cursor.execute('''
                    SELECT COUNT(*) FROM utenti 
                    WHERE user_status_legale = 'Approved' 
                    AND (id = ? OR (creato_da = ? AND LOWER(TRIM(ruolo)) IN ('operatore', 'segreteria')))
                ''', (current_user_id, current_user_id))
            elif current_user_id:
                cursor.execute('''
                    SELECT COUNT(*) FROM utenti 
                    WHERE user_status_legale = 'Approved' AND id = ?
                ''', (current_user_id,))
            else:
                utenti_approvati = 0
                cursor = None
            
            if cursor:
                utenti_approvati = cursor.fetchone()[0] or 0
            else:
                utenti_approvati = 0

        # Header + KPI allineati allo stile profilo / documenti
        PaginaGestioneUtenti._profilo_styles()
        self._profilo_page_header(
            "Gestione utenti",
            "Account, casella, accessi e documenti — non i pazienti clinici.",
        )
        if user_role == "admin":
            st.markdown(
                """
                <div class="anet-doc-intro">
                  <p class="t">Area amministratore</p>
                  <p class="s"><strong>Casella</strong> — richieste piano e messaggi dagli utenti · <strong>Utenti</strong> — account e piani · <strong>Nuovo accesso</strong> — crea account · <strong>Log</strong> — cronologia · <strong>Documenti</strong> — contratti e GDPR</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                """
                <div class="anet-doc-intro">
                  <p class="t">Account della struttura</p>
                  <p class="s"><strong>Utenti</strong> — elenco · <strong>Nuovo accesso</strong> — es. segreteria · <strong>Log</strong> — cronologia</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

        with st.container(border=True):
            h_l, h_r = st.columns([3.5, 1])
            with h_l:
                st.markdown(
                    """
                    <div class="anet-doc-preview-head" style="margin-bottom:0.35rem;">
                      <p class="t">Riepilogo account</p>
                      <p class="s">Numeri dalla banca dati · stesso criterio dell’elenco</p>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with h_r:
                if st.button(
                    "Aggiorna",
                    help="Ricarica elenco e numeri dalla banca dati",
                    key="btn_refresh_stats_gestione_utenti",
                    width="stretch",
                ):
                    self._invalida_cache_utenti(user_role, current_user_id)
                    for key in list(st.session_state.keys()):
                        if "users_" in key or key.endswith("_time"):
                            del st.session_state[key]
                    st.rerun()
            st.markdown(
                f"""
                <div class="anet-kpi-grid">
                  <div class="anet-kpi"><p class="l">Totale</p><p class="v">{len(users)}</p></div>
                  <div class="anet-kpi ok"><p class="l">Attivi</p><p class="v">{utenti_attivi}</p></div>
                  <div class="anet-kpi muted"><p class="l">Disattivi</p><p class="v">{utenti_disattivati}</p></div>
                  <div class="anet-kpi"><p class="l">Operatori</p><p class="v">{operatori_attivi}</p></div>
                  <div class="anet-kpi ok"><p class="l">Approvati</p><p class="v">{utenti_approvati}</p></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.caption("Approvati = stato legale «Approved» (visibili secondo il tuo ruolo).")
        
        # Dopo creazione utente: torna alla lista (radio admin o script legacy se restano tab altrove)
        _ADM_NAV_CASELLA = "Casella"
        _ADM_NAV_UTENTI = "Utenti"
        _ADM_NAV_NUOVO = "Nuovo accesso"
        _ADM_NAV_LOG = "Log"
        _ADM_NAV_DOC = "Documenti"
        # Chip «Accesso» / notifiche sidebar: preferisci tab
        _pref_nav = st.session_state.pop("admin_nav_prefer", None)
        if _pref_nav == "Utenti":
            st.session_state[f"adm_gestione_nav_{current_user_id}"] = _ADM_NAV_UTENTI
        elif _pref_nav == "Casella":
            st.session_state[f"adm_gestione_nav_{current_user_id}"] = _ADM_NAV_CASELLA
        # Flag dedicato casella (sidebar notifiche piano)
        if st.session_state.pop("admin_inbox_tab_first", None):
            st.session_state[f"adm_gestione_nav_{current_user_id}"] = _ADM_NAV_CASELLA
        if st.session_state.get('redirigi_a_lista_utenti'):
            if user_role == "admin":
                st.session_state[f"adm_gestione_nav_{current_user_id}"] = _ADM_NAV_UTENTI
            st.markdown("""
            <script>
            window.addEventListener('load', function() {
                const tabs = document.querySelectorAll('[data-baseweb="tab"]');
                if (tabs.length > 0) {
                    tabs[0].click();
                }
            });
            </script>
            """, unsafe_allow_html=True)
            del st.session_state.redirigi_a_lista_utenti

        # Modifica anagrafica da lista: stessa cosa per la radio admin
        if st.session_state.get('apri_tab_lista_utenti'):
            if user_role == "admin":
                st.session_state[f"adm_gestione_nav_{current_user_id}"] = _ADM_NAV_UTENTI
            st.markdown("""
            <script>
            window.addEventListener('load', function() {
                const tabs = document.querySelectorAll('[data-baseweb="tab"]');
                if (tabs.length > 0) {
                    tabs[0].click();
                }
            });
            </script>
            """, unsafe_allow_html=True)
        
        # Da notifica contratti: apri subito la sezione Documenti (radio sotto).
        gdpr_first = user_role == "admin" and st.session_state.get("admin_gdpr_tab_first", False)
        _adm_nav_key = f"adm_gestione_nav_{current_user_id}"

        def _render_tab_casella():
            self._mostra_inbox_admin_utenti(current_user_id)

        def _render_tab_lista():
            if st.session_state.get('utente_appena_creato'):
                st.success("✅ **Utente creato con successo!** La lista è stata aggiornata qui sotto.")
                del st.session_state.utente_appena_creato
            if st.session_state.get('apri_tab_lista_utenti'):
                st.success("✅ **Form di modifica dati anagrafici disponibile qui sotto.**")
                st.info("💡 I dati anagrafici dell'utente sono stati caricati. Scorri verso il basso per vedere il form di modifica.")
            if st.session_state.get('modifica_user_id'):
                if st.session_state.get('apri_tab_lista_utenti'):
                    del st.session_state.apri_tab_lista_utenti
                modifica_user_id = st.session_state.modifica_user_id
                modifica_user_data = st.session_state.get('modifica_user_data')
                if not modifica_user_data or (not modifica_user_data.get('luogo_nascita') and not modifica_user_data.get('data_nascita') and not modifica_user_data.get('citta_residenza')):
                    modifica_user_data = self._get_user_data_completo(modifica_user_id)
                    if modifica_user_data:
                        st.session_state.modifica_user_data = modifica_user_data
                if modifica_user_data:
                    self._mostra_form_modifica_utente(
                        modifica_user_id,
                        modifica_user_data,
                        user_role,
                        key_prefix="tab_lista",
                    )
                else:
                    st.error("❌ Errore nel recupero dati utente. Riprova.")
                st.markdown("---")
            if st.session_state.get('modifica_password_user'):
                self._mostra_form_modifica_password(st.session_state.modifica_password_user, st.session_state.modifica_password_username, user_role)
                st.markdown("---")
            self._mostra_lista_utenti(user_role, users)

        def _render_tab_nuovo():
            if user_role == 'admin':
                self._mostra_form_nuovo_utente()
            elif user_role == 'supervisore':
                self._mostra_form_nuovo_utente_segreteria()
            else:
                st.info("ℹ️ Solo amministratori e supervisori possono creare nuovi accessi da questa sezione.")

        def _render_tab_log():
            self._mostra_log_attivita(user_role, current_user_id)

        def _render_tab_gdpr_admin():
            st.caption(
                "**Coda approvazioni** e **Scheda utente** (sotto) usano solo la sezione selezionata, così il canvas firma non resta in pannelli nascosti."
            )
            if st.session_state.get("admin_gdpr_tab_first"):
                c1, c2 = st.columns([3, 1])
                with c2:
                    if st.button(
                        "Lista utenti come prima voce",
                        key="btn_admin_reset_tab_order",
                        help="Toglie la priorità «Documenti» dalla notifica contratti",
                    ):
                        st.session_state.admin_gdpr_tab_first = False
                        st.rerun()
            self._mostra_contratto_gdpr(user_role, current_user_id)

        if user_role == "admin":
            _adm_opts = [
                _ADM_NAV_CASELLA,
                _ADM_NAV_UTENTI,
                _ADM_NAV_NUOVO,
                _ADM_NAV_LOG,
                _ADM_NAV_DOC,
            ]
            # Migra chiavi radio legacy (icone lunghe) → etichette corte
            _legacy_map = {
                "🔍 Utenti (cerca / modifica)": _ADM_NAV_UTENTI,
                "➕ Nuovo accesso": _ADM_NAV_NUOVO,
                "📊 Log attività": _ADM_NAV_LOG,
                "📄 Documenti e approvazioni": _ADM_NAV_DOC,
            }
            _cur = st.session_state.get(_adm_nav_key)
            if _cur in _legacy_map:
                st.session_state[_adm_nav_key] = _legacy_map[_cur]
            if gdpr_first:
                st.session_state[_adm_nav_key] = _ADM_NAV_DOC
            # Default: Casella se ci sono richieste/messaggi, altrimenti Utenti
            _default = _ADM_NAV_UTENTI
            if gdpr_first:
                _default = _ADM_NAV_DOC
            else:
                try:
                    if (
                        self.auth.conta_richieste_piano_in_attesa()
                        or self.auth.conta_messaggi_inbox_admin_non_letti()
                    ):
                        _default = _ADM_NAV_CASELLA
                except Exception:
                    _default = _ADM_NAV_CASELLA
            _adm_pick = self._profilo_subnav(
                _adm_opts,
                key=_adm_nav_key,
                default=_default,
                label="Sezione gestione utenti",
            )
            if _adm_pick == _ADM_NAV_CASELLA:
                _render_tab_casella()
            elif _adm_pick == _ADM_NAV_UTENTI:
                _render_tab_lista()
            elif _adm_pick == _ADM_NAV_NUOVO:
                _render_tab_nuovo()
            elif _adm_pick == _ADM_NAV_LOG:
                _render_tab_log()
            else:
                _render_tab_gdpr_admin()
        else:
            _sup_opts = [_ADM_NAV_UTENTI, _ADM_NAV_NUOVO, _ADM_NAV_LOG]
            _sup_key = f"sup_gestione_nav_{current_user_id}"
            _sup_pick = self._profilo_subnav(
                _sup_opts,
                key=_sup_key,
                default=_ADM_NAV_UTENTI,
                label="Sezione gestione utenti",
            )
            if _sup_pick == _sup_opts[0]:
                _render_tab_lista()
            elif _sup_pick == _sup_opts[1]:
                _render_tab_nuovo()
            else:
                _render_tab_log()

    @staticmethod
    def _stato_approvazione_breve(user_dict) -> str:
        """Etichetta corta per elenco: In attesa / Approvato / — (admin)."""
        if (user_dict.get("ruolo") or "").strip().lower() == "admin":
            return "—"
        usl = (user_dict.get("user_status_legale") or "").strip()
        if usl == "Approved":
            return "Approvato"
        return "In attesa"

    @staticmethod
    def _is_in_attesa_approvazione(user_dict) -> bool:
        if (user_dict.get("ruolo") or "").strip().lower() == "admin":
            return False
        return (user_dict.get("user_status_legale") or "").strip() != "Approved"

    def _conteggio_pazienti_per_utente(self):
        """
        Pazienti distinti per utente (creatore o terapista referente).
        Ritorna dict[user_id] -> count.
        """
        out = {}
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT user_id, COUNT(DISTINCT paziente_id) AS n
                    FROM (
                        SELECT creato_da AS user_id, id AS paziente_id
                        FROM pazienti
                        WHERE creato_da IS NOT NULL
                        UNION
                        SELECT terapista_referente_id AS user_id, id AS paziente_id
                        FROM pazienti
                        WHERE terapista_referente_id IS NOT NULL
                    ) AS t
                    GROUP BY user_id
                    """
                )
                for row in cursor.fetchall():
                    try:
                        if isinstance(row, dict) or hasattr(row, "keys"):
                            uid, n = row["user_id"], row["n"]
                        else:
                            uid, n = row[0], row[1]
                        out[int(uid)] = int(n or 0)
                    except (TypeError, ValueError, KeyError):
                        continue
        except Exception:
            return {}
        return out

    def _mostra_lista_utenti(self, user_role, users):
        """Mostra la lista degli utenti con opzioni di modifica"""
        if not users:
            st.info("Nessun utente trovato.")
            return

        from collections import Counter
        try:
            from core.product_entitlements import commercial_label, resolve_effective_tier
        except Exception:
            commercial_label = None
            resolve_effective_tier = None

        # Mappa completa (include admin) per paternità e conteggi
        users_by_id = {}
        for u in users:
            try:
                users_by_id[int(u["id"])] = u
            except (TypeError, ValueError, KeyError):
                continue

        # Admin: non elencare gli account amministratore
        if user_role == "admin":
            users = [
                u for u in users
                if (u.get("ruolo") or "").strip().lower() != "admin"
            ]
            if not users:
                st.info("Nessun utente (non admin) da mostrare.")
                return

        # Quante utenze ha creato ciascun account (creato_da → N)
        utenze_create_per_id = Counter()
        for u in users_by_id.values():
            cid = u.get("creato_da_id")
            if cid is not None:
                try:
                    utenze_create_per_id[int(cid)] += 1
                except (TypeError, ValueError):
                    pass

        pazienti_per_id = self._conteggio_pazienti_per_utente()

        def _piano_label(u):
            if resolve_effective_tier is None or commercial_label is None:
                return (u.get("product_tier") or "base") or "—"
            try:
                return commercial_label(resolve_effective_tier(user_id=u.get("id"), user_dict=u))
            except Exception:
                return (u.get("product_tier") or "base") or "—"

        def _fase_label(u):
            f = (u.get("fase_progetto") or "").strip()
            return f if f in ("Fase 1", "Fase 2") else "Fase 1"

        def _padre_username(u):
            """Paternità solo se creato da un utente non-admin."""
            cid = u.get("creato_da_id")
            if cid is None:
                return None
            try:
                parent = users_by_id.get(int(cid))
            except (TypeError, ValueError):
                parent = None
            if parent is not None:
                if (parent.get("ruolo") or "").strip().lower() == "admin":
                    return None
                return (parent.get("username") or "").strip() or None
            # Parent non in mappa: se c'è username JOIN, mostralo (non era admin escluso)
            uname = (u.get("creato_da_username") or "").strip()
            return uname or None

        self._profilo_block_title("Elenco account")
        if user_role == "admin":
            st.markdown(
                "In elenco: **approvazione**, **fase**, **piano**, **pazienti**, "
                "**utenze create** e **paternità** (se creato da un altro utente, non dall’admin). "
                "Apri la scheda per email, documenti e azioni."
            )
        else:
            st.markdown(
                "Scegli sotto **come visualizzare** l’elenco, poi usa **Cerca** e i filtri nel riquadro."
            )

        vista = st.radio(
            "Visualizzazione elenco",
            [
                "Schede chiuse — apri solo l’utente che ti serve (meno scroll)",
                "Tutti i dettagli visibili — stile lista classica, tutto aperto",
            ],
            horizontal=True,
            key="lista_utenti_vista_mode",
        )
        vista_compatta = vista.startswith("Schede")

        with st.container(border=True):
            st.markdown("**Filtri e ricerca**")
            if user_role == "admin":
                col_q, col_appr, col_fase = st.columns([2, 1, 1])
                with col_q:
                    q_raw = st.text_input(
                        "Cerca",
                        placeholder="Username, email, nome…",
                        key="lista_utenti_filtro_testo",
                    )
                with col_appr:
                    filtro_approvazione = st.selectbox(
                        "Approvazione",
                        ["Tutti", "In attesa", "Approvati"],
                        key="lista_utenti_filtro_approvazione",
                    )
                with col_fase:
                    filtro_fase = st.selectbox(
                        "Fase",
                        ["Tutte", "Fase 1", "Fase 2"],
                        key="lista_utenti_filtro_fase",
                    )
                col_piano, col_ruolo, col_stato = st.columns(3)
                with col_piano:
                    filtro_piano = st.selectbox(
                        "Piano",
                        ["Tutti", "Base", "Studio", "Completa"],
                        key="lista_utenti_filtro_piano",
                    )
                with col_ruolo:
                    filtro_ruolo = st.selectbox(
                        "Ruolo",
                        ["Tutti", "supervisore", "operatore", "segreteria"],
                        key="lista_utenti_filtro_ruolo_v2",
                    )
                with col_stato:
                    filtro_stato = st.selectbox(
                        "Account",
                        ["Tutti", "Attivi", "Disattivi"],
                        key="lista_utenti_filtro_attivo",
                    )
            else:
                filtro_approvazione = "Tutti"
                filtro_fase = "Tutte"
                filtro_piano = "Tutti"
                col_q, col_filtro1, col_filtro2 = st.columns([2, 1, 1])
                with col_q:
                    q_raw = st.text_input(
                        "Cerca",
                        placeholder="Username, email, nome…",
                        key="lista_utenti_filtro_testo",
                    )
                with col_filtro1:
                    filtro_ruolo = st.selectbox("Ruolo", ["Tutti", "admin", "supervisore", "operatore", "segreteria"])
                with col_filtro2:
                    filtro_stato = st.selectbox("Stato account", ["Tutti", "Attivi", "Disattivi"])

        users_filtrati = users
        if filtro_ruolo == "segreteria":
            users_filtrati = [
                u for u in users_filtrati
                if (u.get('ruolo') or '').strip().lower() == 'segreteria'
                or (
                    (u.get('ruolo') or '').strip().lower() == 'operatore'
                    and (u.get('app_access') or 'clinica') == 'anagrafica'
                )
            ]
        elif filtro_ruolo != "Tutti":
            users_filtrati = [u for u in users_filtrati if u['ruolo'] == filtro_ruolo]
        if filtro_stato != "Tutti":
            if filtro_stato == "Attivi":
                users_filtrati = [u for u in users_filtrati if u['attivo']]
            else:
                users_filtrati = [u for u in users_filtrati if not u['attivo']]

        if user_role == "admin":
            if filtro_approvazione == "In attesa":
                users_filtrati = [u for u in users_filtrati if self._is_in_attesa_approvazione(u)]
            elif filtro_approvazione == "Approvati":
                users_filtrati = [
                    u for u in users_filtrati
                    if (u.get("ruolo") or "").strip().lower() != "admin"
                    and (u.get("user_status_legale") or "").strip() == "Approved"
                ]
            if filtro_fase != "Tutte":
                users_filtrati = [u for u in users_filtrati if _fase_label(u) == filtro_fase]
            if filtro_piano != "Tutti":
                users_filtrati = [u for u in users_filtrati if _piano_label(u) == filtro_piano]

        search_q = (q_raw or "").strip().lower()
        if search_q:
            def _match(u):
                parts = [
                    u.get("username") or "",
                    u.get("email") or "",
                    u.get("nome") or "",
                    u.get("cognome") or "",
                    u.get("struttura") or "",
                ]
                return any(search_q in (p or "").lower() for p in parts)

            users_filtrati = [u for u in users_filtrati if _match(u)]

        if user_role == "admin":
            # Prima chi è in attesa di approvazione, poi per username
            users_filtrati = sorted(
                users_filtrati,
                key=lambda u: (
                    0 if self._is_in_attesa_approvazione(u) else 1,
                    (u.get("username") or "").lower(),
                ),
            )
        else:
            users_filtrati = sorted(users_filtrati, key=lambda u: (u.get("username") or "").lower())

        if not users_filtrati:
            st.info("Nessun utente corrisponde a filtri o ricerca.")
            return

        n_attesa = sum(1 for u in users_filtrati if self._is_in_attesa_approvazione(u))
        st.markdown(f"### {len(users_filtrati)} utente/i con questi filtri")
        if user_role == "admin" and n_attesa:
            st.caption(f"Di cui **{n_attesa}** in attesa di approvazione documenti (in cima all’elenco).")
        else:
            st.caption("Legenda accesso app: **Clinica** · **Anagrafica** · **Entrambe**")
        if user_role == "admin":
            st.caption(
                "Apri **Modifica** per cambiare piano (Base / Studio / Completa) o i dati anagrafici."
            )

        def _colonne_info_e_azioni(u, can_modify_u, ruolo_disp):
            uid = u["id"]
            n_create = int(utenze_create_per_id.get(int(uid), 0) or 0)
            n_paz = int(pazienti_per_id.get(int(uid), 0) or 0)
            padre = _padre_username(u)
            col_info, col_actions = st.columns([3, 1])
            with col_info:
                if user_role == "admin":
                    parti = [
                        f"**Approvazione:** {self._stato_approvazione_breve(u)}",
                        f"**Fase:** {_fase_label(u)}",
                        f"**Piano:** {_piano_label(u)}",
                        f"**Pazienti:** {n_paz}",
                    ]
                    if n_create:
                        parti.append(f"**Utenze create:** {n_create}")
                    if padre:
                        parti.append(f"**Creato da:** @{padre}")
                    st.markdown(" · ".join(parti))
                    st.write(
                        f"**Email:** {u.get('email', 'N/A')} · "
                        f"**Nome:** {u.get('nome', 'N/A')} {u.get('cognome', 'N/A')} · "
                        f"**Ruolo:** {ruolo_disp}"
                    )
                else:
                    st.write(f"**Email:** {u.get('email', 'N/A')} · **Nome:** {u.get('nome', 'N/A')} {u.get('cognome', 'N/A')}")
                st.write(f"**Struttura:** {u.get('struttura', 'N/A')}")
                _kind_appr, _txt_appr = PaginaGestioneUtenti._nota_stato_approvazione_documenti_card(u)
                if _kind_appr == "ok":
                    st.success(_txt_appr)
                elif _kind_appr == "warn":
                    st.warning(_txt_appr)
                elif _kind_appr == "info":
                    st.info(_txt_appr)
                else:
                    st.caption(_txt_appr)
                rilevazioni_abilitate = u.get('rilevazioni_abilitate', True)
                st.write(f"**Rilevazioni:** {'Abilitate' if rilevazioni_abilitate else 'Disabilitate'}")
                if user_role != "admin":
                    st.write(f"**Piano prodotto:** {_piano_label(u)}")
                if u['ruolo'] == 'supervisore':
                    if u.get('tipo_supervisore'):
                        st.info(f"📌 **Tipo supervisore:** {u['tipo_supervisore']}")
                    else:
                        st.warning("⚠️ Assegna un **tipo supervisore** per tracciare i feedback negli apprendimenti AI.")
                st.caption(f"Creato: {u.get('data_creazione', 'N/A')} · Ultimo accesso: {u.get('ultimo_accesso', 'N/A')}")
                if padre:
                    st.caption(f"Paternità account: @{padre}")
                elif u.get('creato_da_username') and user_role != "admin":
                    st.caption(f"Creato da: {u['creato_da_username']}")
            with col_actions:
                if can_modify_u:
                    ck = f"confirm_delete_{uid}"
                    if st.session_state.get(ck):
                        st.warning("⚠️ **Eliminazione in attesa:** clicca di nuovo **Elimina** per confermare.")
                    if st.button("🔄 Attiva/Disattiva", key=f"toggle_{uid}", width="stretch"):
                        nuovo_stato = not u['attivo']
                        if self.auth.update_user_status(uid, nuovo_stato, st.session_state.user['user_id'], user_role):
                            st.success(f"✅ Utente {'attivato' if nuovo_stato else 'disattivato'} con successo!")
                            self._invalida_cache_utenti(user_role, st.session_state.user.get('user_id'))
                            st.rerun()
                        else:
                            st.error("❌ Errore durante l'aggiornamento")
                    if st.button("✏️ Modifica", key=f"edit_{uid}", width="stretch"):
                        user_data_completo = self._get_user_data_completo(uid)
                        st.session_state.modifica_user_id = uid
                        st.session_state.modifica_user_data = user_data_completo if user_data_completo else u
                        st.rerun()
                    if st.button("🔑 Password", key=f"pwd_{uid}", width="stretch"):
                        st.session_state.modifica_password_user = uid
                        st.session_state.modifica_password_username = u['username']
                        st.rerun()
                    if st.button("🗑️ Elimina", key=f"delete_{uid}", width="stretch", type="secondary"):
                        if st.session_state.get(ck):
                            if self.auth.delete_user(uid, st.session_state.user['user_id']):
                                st.success("✅ Utente eliminato con successo!")
                                self._invalida_cache_utenti(user_role, st.session_state.user.get('user_id'))
                                if ck in st.session_state:
                                    del st.session_state[ck]
                                st.rerun()
                            else:
                                st.error("❌ Errore durante l'eliminazione")
                        else:
                            st.session_state[ck] = True
                            # Rerun: al prossimo run compare il warning persistente sopra (non solo nello stesso frame del click).
                            st.rerun()
                else:
                    st.caption("Nessuna azione disponibile per questo utente.")

        for user in users_filtrati:
            can_modify = False
            if user_role == 'admin':
                can_modify = True
            elif user_role == 'supervisore':
                if user['id'] == st.session_state.user['user_id']:
                    can_modify = True
                elif str(user.get('ruolo') or '').strip().lower() in ('operatore', 'segreteria') and user.get('creato_da_id') == st.session_state.user['user_id']:
                    can_modify = True

            ruolo_display = user['ruolo']
            if (user.get('ruolo') or '').strip().lower() == 'segreteria' or (
                user.get('ruolo') == 'operatore' and (user.get('app_access') or 'clinica') == 'anagrafica'
            ):
                ruolo_display = 'segreteria'
            elif user['ruolo'] == 'supervisore' and user.get('tipo_supervisore'):
                ruolo_display += f" ({user['tipo_supervisore']})"

            stato_breve = "Attivo" if user['attivo'] else "Disattivo"
            app_access_raw = (user.get("app_access") or "clinica").strip().lower()
            app_access_disp = {
                "clinica": "Clinica",
                "anagrafica": "Anagrafica",
                "entrambe": "Entrambe",
            }.get(app_access_raw, app_access_raw or "Clinica")

            n_create = int(utenze_create_per_id.get(int(user["id"]), 0) or 0)
            n_paz = int(pazienti_per_id.get(int(user["id"]), 0) or 0)
            padre = _padre_username(user)
            if user_role == "admin":
                appr = self._stato_approvazione_breve(user)
                parti_lbl = [
                    str(user.get("username") or ""),
                    appr,
                    _fase_label(user),
                    _piano_label(user),
                    f"{n_paz} pazienti",
                ]
                if n_create:
                    parti_lbl.append(f"{n_create} utenze create")
                if padre:
                    parti_lbl.append(f"di @{padre}")
                if not user.get("attivo"):
                    parti_lbl.append("Disattivo")
                exp_label = " · ".join(parti_lbl)
            else:
                exp_label = f"👤 {user['username']} · {ruolo_display} · Accesso: {app_access_disp} · {stato_breve}"
                exp_label += f" · Piano: {_piano_label(user)}"
                if padre:
                    exp_label += f" · di @{padre}"

            if vista_compatta:
                # Se c'è conferma eliminazione in sospeso, tieni la scheda aperta (altrimenti al rerun si richiude)
                _ck_exp = f"confirm_delete_{user['id']}"
                _exp_aperto = bool(st.session_state.get(_ck_exp))
                with st.expander(exp_label, expanded=_exp_aperto):
                    _colonne_info_e_azioni(user, can_modify, ruolo_display)
            else:
                with st.container(border=True):
                    st.markdown(f"#### {exp_label}")
                    _colonne_info_e_azioni(user, can_modify, ruolo_display)
                st.markdown("")
    
    def _mostra_form_nuovo_utente(self):
        """Mostra il form per creare un nuovo utente"""
        user_role = st.session_state.user['ruolo']
        
        # FASE 1: Solo admin può creare utenti
        if user_role != 'admin':
            st.error("❌ **Accesso negato:** Solo gli amministratori possono creare nuovi utenti.")
            st.info("💡 Contatta un amministratore per richiedere la creazione di un nuovo utente.")
            return
        
        self._profilo_block_title("Nuovo utente")
        current_user_id = st.session_state.user['user_id']
        
        with st.form("nuovo_utente_form", clear_on_submit=False):
            username = st.text_input("Username *", help="Nome utente univoco per il login", key="nuovo_username")
            email = st.text_input("Email", key="nuovo_email")
            nome = st.text_input("Nome", key="nuovo_nome")
            cognome = st.text_input("Cognome", key="nuovo_cognome")
            
            # Ruolo: solo admin può creare utenti
            # Inizializza session_state se non esiste (solo prima della creazione del widget)
            # ✅ IMPORTANTE: Inizializza PRIMA di creare il widget per evitare errori
            ruolo_default = st.session_state.get('nuovo_utente_ruolo', "operatore")
            
            ruolo = st.selectbox(
                "Ruolo *", 
                ["admin", "supervisore", "operatore"], 
                key="nuovo_utente_ruolo",
                index=["admin", "supervisore", "operatore"].index(ruolo_default) if ruolo_default in ["admin", "supervisore", "operatore"] else 2
            )
            # Il widget aggiorna automaticamente st.session_state.nuovo_utente_ruolo - NON modificarlo manualmente
            
            # Tipo Supervisore: solo se si sta creando un supervisore
            tipo_supervisore = None
            # Usa session_state per verificare il ruolo selezionato (aggiornato in tempo reale)
            ruolo_selezionato = st.session_state.get('nuovo_utente_ruolo', ruolo if 'ruolo' in locals() else 'operatore')
            
            if user_role == 'admin' and ruolo_selezionato == 'supervisore':
                st.markdown("---")
                st.markdown("### 📌 Tipo Supervisore")
                st.info("💡 **Importante:** Il tipo supervisore viene registrato automaticamente negli apprendimenti AI quando questo supervisore fornisce feedback.")
                tipo_supervisore_selezionato = st.selectbox(
                    "Tipo Supervisore *",
                    ["", "Consulente Scientifico", "Consulente Marketing", "Consulente Clinico", "Consulente Tecnico", "Altro"],
                    key="nuovo_tipo_supervisore",
                    help="Seleziona il tipo di supervisore. Questo campo verrà registrato negli apprendimenti AI quando il supervisore fornisce feedback."
                )
                if tipo_supervisore_selezionato == "Altro":
                    tipo_supervisore = st.text_input("Specifica tipo supervisore", key="nuovo_tipo_supervisore_altro", placeholder="Es: Consulente Formazione, Consulente Qualità...")
                elif tipo_supervisore_selezionato:
                    tipo_supervisore = tipo_supervisore_selezionato
            
            # Struttura: se supervisore, usa la sua struttura
            if user_role == 'supervisore':
                # Recupera la struttura del supervisore
                # ✅ Cache per evitare query ripetute
                cache_key_struttura = f'users_struttura_{user_role}_{current_user_id}'
                cache_time_key_str = f'{cache_key_struttura}_time'
                
                # ✅ FIX: Controlla il cache senza modificare session_state se valido
                current_time = time.time()
                cache_time = st.session_state.get(cache_time_key_str, 0)
                
                if cache_key_struttura not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
                    users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
                    st.session_state[cache_key_struttura] = users
                    st.session_state[cache_time_key_str] = current_time
                else:
                    users = st.session_state[cache_key_struttura]
                
                struttura_supervisore = next((u.get('struttura') for u in users if u['id'] == current_user_id), None)
                struttura = struttura_supervisore or st.text_input("Struttura", key="nuovo_struttura")
            else:
                struttura = st.text_input("Struttura", key="nuovo_struttura")
            
            password = st.text_input("Password *", type="password", help="Password iniziale per l'utente", key="nuovo_password")
            password_confirm = st.text_input("Conferma Password *", type="password", key="nuovo_password_confirm")
            
            st.markdown("---")
            st.markdown("### 🔐 Accesso Applicazioni")
            ruolo_per_app = st.session_state.get("nuovo_utente_ruolo", ruolo)
            if (ruolo_per_app or "").strip().lower() == "admin":
                app_access = "clinica"
                st.caption(
                    "Ruolo **admin**: usa solo l’App Clinica (**Gestione utenti**). "
                    "L’App Anagrafica non è disponibile per questo ruolo."
                )
            else:
                app_access_default = st.session_state.get('nuovo_utente_app_access', "clinica")
                app_access = st.selectbox(
                    "Accesso Applicazioni *",
                    ["clinica", "anagrafica", "entrambe"],
                    key="nuovo_utente_app_access",
                    index=["clinica", "anagrafica", "entrambe"].index(app_access_default) if app_access_default in ["clinica", "anagrafica", "entrambe"] else 0,
                    help="Seleziona a quali applicazioni l'utente può accedere:\n"
                         "- **Clinica**: Solo App Clinica (dati clinici)\n"
                         "- **Anagrafica**: Solo App Anagrafica (dati identificativi)\n"
                         "- **Entrambe**: Accesso completo a entrambe le app"
                )
                st.caption("💡 **Nota:** Gli utenti con accesso solo 'Anagrafica' (es. segretarie) non possono accedere ai dati clinici per rispettare il principio di minimizzazione dei dati.")

            from core.product_entitlements import COMMERCIAL_LABELS, TIER_ORDER
            st.markdown("### 📦 Piano prodotto (Base / Studio / Completa)")
            _nuovo_tier_opts = [f"{COMMERCIAL_LABELS[t]} ({t})" for t in TIER_ORDER]
            _nuovo_tier_sel = st.selectbox(
                "Piano commerciale *",
                _nuovo_tier_opts,
                index=2,  # Completa di default per nuovi utenti (retrocompatibile)
                key="nuovo_utente_product_tier",
                help="Base = anagrafica light + clinica base; Studio = + admin anagrafica; Completa = tutto.",
            )
            nuovo_product_tier = _nuovo_tier_sel.split("(")[-1].rstrip(")")
            
            st.markdown("---")
            st.markdown("### 🖼️ Personalizzazione Logo e Intestazione (Opzionale)")
            
            # Upload logo
            st.markdown("#### Logo Personalizzato")
            st.caption("Carica un logo personalizzato che apparirà nei report PDF (formati supportati: PNG, JPG, JPEG)")
            nuovo_logo = st.file_uploader(
                "Carica Logo",
                type=['png', 'jpg', 'jpeg'],
                key="logo_upload_nuovo",
                help="Il logo verrà utilizzato nell'header dei report PDF generati"
            )
            
            if nuovo_logo:
                # Mostra anteprima
                try:
                    from PIL import Image as PILImage
                    img = PILImage.open(nuovo_logo)
                    st.image(img, width=200, caption="Anteprima nuovo logo")
                except:
                    st.warning("⚠️ Impossibile visualizzare l'anteprima del logo")
            
            # Intestazione/Footer personalizzato
            st.markdown("#### Intestazione/Footer Report")
            st.caption("Testo personalizzato che apparirà nel footer dei report PDF (es: indirizzo, telefono, P.IVA, ecc.)")
            footer_text = st.text_area(
                "Intestazione/Footer Personalizzato",
                height=150,
                key="footer_text_nuovo",
                help="Puoi inserire più righe. Questo testo apparirà nel footer dei report PDF generati.",
                placeholder="Esempio:\nThe Anatomical Network APS\nVia Fermo 2c, 00182 Roma\nTel: +39 0670307188 | P.IVA: 08832150588"
            )
            
            submitted = st.form_submit_button("✅ Crea Utente", type="primary")
            
            if submitted:
                # Inizializza flag di errore
                errore_validazione = False
                
                # ✅ NOTA: I valori vengono automaticamente preservati nel session_state grazie alle chiavi (key)
                # e a clear_on_submit=False. Non possiamo modificarli manualmente qui perché Streamlit
                # non permette di modificare session_state per chiavi usate da widget nello stesso run.
                
                # Validazione campi obbligatori
                if not username:
                    st.error("❌ **Username** è obbligatorio. Inserisci un username valido.")
                    errore_validazione = True
                if not password:
                    st.error("❌ **Password** è obbligatoria. Inserisci una password.")
                    errore_validazione = True
                elif password != password_confirm:
                    st.error("❌ **Le password non corrispondono.** Verifica che il campo 'Password' e 'Conferma Password' siano identici.")
                    errore_validazione = True
                    # ✅ NOTA: Le password vengono sempre cancellate per sicurezza, ma gli altri campi vengono preservati
                
                # Procedi solo se non ci sono errori di validazione
                if not errore_validazione:
                    try:
                        # Gestione logo se caricato
                        logo_path_to_save = None
                        if nuovo_logo:
                            # Crea directory se non esiste
                            logos_dir = "logos_personalizzati"
                            if not os.path.exists(logos_dir):
                                os.makedirs(logos_dir)
                            
                            # Salva file temporaneo (verrà rinominato dopo la creazione utente)
                            file_ext = nuovo_logo.name.split('.')[-1] if '.' in nuovo_logo.name else 'png'
                            temp_logo_path = os.path.join(logos_dir, f"temp_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{file_ext}")
                            
                            with open(temp_logo_path, "wb") as f:
                                f.write(nuovo_logo.getbuffer())
                            
                            logo_path_to_save = temp_logo_path
                        
                        # ✅ Verifica: solo admin può assegnare tipo_supervisore
                        tipo_supervisore_finale = None
                        if ruolo == 'supervisore' and user_role == 'admin':
                            tipo_supervisore_finale = tipo_supervisore
                        elif ruolo == 'supervisore' and user_role != 'admin':
                            # Se un supervisore sta creando un supervisore (non dovrebbe essere possibile, ma per sicurezza)
                            tipo_supervisore_finale = None
                        
                        user_id = self.auth.register_user(
                            username=username,
                            email=email,
                            password=password,
                            ruolo=ruolo,
                            nome=nome,
                            cognome=cognome,
                            struttura=struttura,
                            tipo_supervisore=tipo_supervisore_finale,
                            logo_path=logo_path_to_save,
                            creato_da=current_user_id,
                            app_access=app_access,
                            current_user_role=user_role
                        )
                        
                        if user_id:
                            # Salva footer se fornito
                            if footer_text:
                                self.auth.salva_footer_report_utente(user_id, footer_text)
                            try:
                                self.auth.set_user_product_tier(
                                    user_id,
                                    nuovo_product_tier,
                                    modificato_da=current_user_id,
                                )
                            except Exception as e:
                                st.warning(f"Utente creato, ma piano non impostato: {e}")
                            
                            # Imposta flag per reindirizzare alla tab Lista Utenti
                            st.session_state.utente_appena_creato = True
                            st.session_state.redirigi_a_lista_utenti = True
                            
                            # ✅ NOTA: Non puliamo manualmente le chiavi del form perché:
                            # 1. Streamlit non permette di eliminare chiavi usate da widget nello stesso run
                            # 2. Con clear_on_submit=False i valori vengono preservati, ma dopo il rerun
                            #    l'utente verrà reindirizzato alla tab "Lista Utenti", quindi non vedrà più il form
                            # 3. I campi verranno comunque resettati quando l'utente tornerà alla tab "Nuovo Utente"
                            
                            # ✅ Invalida cache utenti per aggiornare la lista
                            self._invalida_cache_utenti(user_role, current_user_id)
                            st.rerun()
                        else:
                            st.error("❌ **Errore durante la creazione.** Username o email già esistenti. Verifica i campi 'Username' e 'Email'.")
                    except Exception as e:
                        st.error(f"❌ **Errore durante la creazione:** {str(e)}")
                        from ui.debug_ui import log_and_maybe_show_traceback
                        log_and_maybe_show_traceback(context="ui")
    def _mostra_form_nuovo_utente_segreteria(self):
        """Form per supervisori: crea solo utenti segreteria (accesso esclusivo all'App Anagrafica, no Clinica)."""
        user_role = st.session_state.user['ruolo']
        current_user_id = st.session_state.user['user_id']
        if user_role != 'supervisore':
            return
        st.subheader("➕ Crea utente segreteria")
        st.info("""
        **Utente solo App Anagrafica (segreteria)**  
        L'account creato potrà accedere **solo** all'App Anagrafica (dati identificativi pazienti).  
        Non avrà accesso all'App Clinica (dati clinici anonimi), in linea con il principio di minimizzazione dei dati.
        """)
        with st.form("nuovo_utente_segreteria_form", clear_on_submit=False):
            username = st.text_input("Username *", help="Nome utente univoco per il login (es. segreteria_studio)", key="segreteria_username")
            email = st.text_input("Email", key="segreteria_email")
            nome = st.text_input("Nome", key="segreteria_nome")
            cognome = st.text_input("Cognome", key="segreteria_cognome")
            password = st.text_input("Password *", type="password", help="Password iniziale per l'utente", key="segreteria_password")
            password_confirm = st.text_input("Conferma Password *", type="password", key="segreteria_password_confirm")
            submitted = st.form_submit_button("✅ Crea utente segreteria", type="primary")
            if submitted:
                if not username or not username.strip():
                    st.error("❌ **Username** è obbligatorio.")
                elif not password or password != password_confirm:
                    st.error("❌ Inserisci la password e confermala correttamente.")
                else:
                    try:
                        user_id = self.auth.register_user(
                            username=username.strip(),
                            email=(email or "").strip() or None,
                            password=password,
                            ruolo="segreteria",
                            nome=(nome or "").strip() or None,
                            cognome=(cognome or "").strip() or None,
                            struttura=None,
                            creato_da=current_user_id,
                            app_access="anagrafica",
                            current_user_role="supervisore",
                            current_user_id=current_user_id,
                        )
                        if user_id:
                            # Assegna alla segreteria gli stessi pazienti (bacheca) accessibili al supervisore
                            try:
                                from models.pazienti import PazienteModel
                                tipo_supervisore = st.session_state.user.get("tipo_supervisore")
                                with self.auth.db.get_connection() as conn:
                                    cur = conn.cursor()
                                    cur.execute("SELECT tipo_supervisore FROM utenti WHERE id = ?", (current_user_id,))
                                    row = cur.fetchone()
                                    if row and row[0]:
                                        tipo_supervisore = row[0]
                                paziente_model = PazienteModel(self.auth.db)
                                ids_bacheca = paziente_model.get_pazienti_accessibili_ids(
                                    current_user_id, "supervisore", tipo_supervisore
                                )
                                permessi_segreteria = {
                                    "anagrafici": 1, "soap": 0, "metriche": 0,
                                    "strumentali": 0, "followup": 0,
                                }
                                for paziente_id in ids_bacheca:
                                    paziente_model.aggiungi_operatore_autorizzato(
                                        paziente_id, user_id, current_user_id, permessi_segreteria
                                    )
                            except Exception as e:
                                # Non bloccare la creazione se l'allineamento bacheca fallisce
                                st.warning(f"Utente creato. Attenzione: allineamento bacheca non completato: {e}")
                            st.session_state.utente_appena_creato = True
                            st.session_state.redirigi_a_lista_utenti = True
                            self._invalida_cache_utenti(user_role, current_user_id)
                            st.success("✅ **Utente segreteria creato.** Ha accesso alla stessa bacheca pazienti del supervisore (solo App Anagrafica).")
                            st.rerun()
                        else:
                            st.error("❌ Username o email già esistenti. Scegli un altro username.")
                    except Exception as e:
                        st.error(f"❌ Errore durante la creazione: {str(e)}")
    
    @staticmethod
    def _clear_form_widget_keys(key_prefix: str, user_id) -> None:
        """Rimuove da session_state i widget keyed del form profilo/modifica (forza reload da DB)."""
        pref = f"{key_prefix}_"
        uid = str(user_id)
        keep = {f"{key_prefix}_form_gen_{user_id}"}
        for k in list(st.session_state.keys()):
            sk = str(k)
            if sk in keep:
                continue
            if sk.startswith(pref) and uid in sk:
                del st.session_state[k]

    def _mostra_form_modifica_utente(self, user_id, user_data, user_role, *, key_prefix: str = "modifica"):
        """Mostra il form per modificare un utente"""
        profilo_personale = str(key_prefix).startswith("profilo_")
        # ✅ Titolo diverso per operatori / profilo personale
        if profilo_personale:
            pass  # titolo già gestito nella sezione profilo
        elif user_role == 'operatore':
            st.subheader("✏️ Modifica i Miei Dati")
        else:
            st.subheader(f"✏️ Modifica Utente: {user_data.get('username', 'N/A')}")

        _flash = st.session_state.pop("_flash_profilo_dati_salvati", None)
        if _flash:
            st.markdown(
                f"""
                <div style="
                    margin: 0 0 0.85rem 0; padding: 0.75rem 0.95rem; border-radius: 12px;
                    background: rgba(16,185,129,0.16); border: 1px solid rgba(52,211,153,0.5);
                    color: #a7f3d0; font-weight: 650; font-size: 0.95rem;
                ">{_flash}</div>
                """,
                unsafe_allow_html=True,
            )
        
        # ✅ Bottone "Torna alla Lista" solo per admin/supervisori in modalità gestione (non sul proprio profilo)
        if user_role != 'operatore' and not profilo_personale:
            if st.button("← Torna alla Lista", key=f"{key_prefix}_torna_lista_modifica_{user_id}"):
                # ✅ Controlla se le chiavi esistono prima di eliminarle
                if 'modifica_user_id' in st.session_state:
                    del st.session_state.modifica_user_id
                if 'modifica_user_data' in st.session_state:
                    del st.session_state.modifica_user_data
                st.rerun()

        # Piano prodotto in evidenza (fuori dal form lungo) — solo admin in gestione utenti
        product_tier_choice = None
        if user_role == "admin" and not profilo_personale:
            from core.product_entitlements import (
                COMMERCIAL_LABELS,
                TIER_ORDER,
                commercial_label,
                normalize_tier,
                resolve_effective_tier,
            )
            self.auth._ensure_product_tier_column()
            st.markdown("---")
            st.markdown("### 📦 Piano prodotto (Base / Studio / Completa)")
            st.info(
                "**Qui imposti l'abbonamento dell'utente.** "
                "Base = clinica essenziale + anagrafica light · "
                "Studio = + Fatturazione/TS/FSE · "
                "Completa = tutto (strumentali e moduli ricerca)."
            )
            _tier_raw = (user_data.get("product_tier") or self.auth.get_user_product_tier(user_id) or "").strip()
            _eff = resolve_effective_tier(
                user_id=user_id,
                user_dict={**user_data, "product_tier": _tier_raw or None},
            )
            st.caption(f"Piano effettivo adesso: **{commercial_label(_eff)}** (`{_eff}`)")
            _tier_opts = ["(default Completa — non impostato)"] + [
                f"{COMMERCIAL_LABELS[t]} ({t})" for t in TIER_ORDER
            ]
            if _tier_raw:
                _norm = normalize_tier(_tier_raw)
                _idx = 1 + TIER_ORDER.index(_norm) if _norm in TIER_ORDER else 0
            else:
                _idx = 0
            _tier_sel = st.selectbox(
                "Seleziona piano commerciale",
                _tier_opts,
                index=_idx,
                key=f"{key_prefix}_product_tier_top_{user_id}",
            )
            if _tier_sel.startswith("("):
                product_tier_choice = ""
            else:
                product_tier_choice = _tier_sel.split("(")[-1].rstrip(")")
            if st.button("💾 Salva solo il piano", key=f"{key_prefix}_salva_piano_{user_id}", type="primary"):
                try:
                    self.auth.set_user_product_tier(
                        user_id,
                        product_tier_choice or None,
                        modificato_da=st.session_state.user["user_id"],
                    )
                    user_data["product_tier"] = product_tier_choice or None
                    st.session_state.modifica_user_data = user_data
                    # Non scrivere su st.session_state[key del selectbox] qui:
                    # il widget è già istanziato in questo run → StreamlitAPIException.
                    # Il selectbox ha già il valore scelto; al rerun resta allineato.
                    self._invalida_cache_utenti(user_role, st.session_state.user.get("user_id"))
                    if user_id == st.session_state.user.get("user_id"):
                        st.session_state.user["product_tier"] = product_tier_choice or None
                    for k in list(st.session_state.keys()):
                        if str(k).startswith("entitlements_payload_"):
                            del st.session_state[k]
                    st.session_state["_flash_piano_prodotto"] = (
                        f"✅ Piano prodotto aggiornato a "
                        f"**{commercial_label(product_tier_choice or 'completa')}**."
                    )
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore salvataggio piano: {e}")
            _flash_piano = st.session_state.pop("_flash_piano_prodotto", None)
            if _flash_piano:
                st.success(_flash_piano)

            # Template cartella / scheda di prescrizione (per utente)
            from core.cartella_prescrizione_templates import (
                DEFAULT_TEMPLATE,
                TEMPLATE_META,
                TEMPLATE_ORDER,
                normalize_cartella_template,
                template_meta,
            )

            self.auth._ensure_cartella_prescrizione_template_column()
            st.markdown("---")
            st.markdown("### 🧾 Cartella / scheda di prescrizione")
            st.info(
                "**Template PDF personalizzato per questo utente.** "
                "Default = Scheda di Prescrizione Fisioterapica (modello standard). "
                "SportHealth = Cartella SHAPE (sintesi SportHealth × aNETomy × OFI)."
            )
            _tpl_raw = (
                user_data.get("cartella_prescrizione_template")
                or self.auth.get_user_cartella_prescrizione_template(user_id)
                or DEFAULT_TEMPLATE
            )
            _tpl_cur = normalize_cartella_template(_tpl_raw)
            st.caption(
                f"Template attivo: **{template_meta(_tpl_cur).get('label_ui')}** (`{_tpl_cur}`)"
            )
            _tpl_opts = [
                f"{TEMPLATE_META[t]['label_ui']} ({t})" for t in TEMPLATE_ORDER
            ]
            _tpl_idx = (
                TEMPLATE_ORDER.index(_tpl_cur) if _tpl_cur in TEMPLATE_ORDER else 0
            )
            _tpl_sel = st.selectbox(
                "Seleziona template cartella/prescrizione",
                _tpl_opts,
                index=_tpl_idx,
                key=f"{key_prefix}_cartella_tpl_top_{user_id}",
            )
            _tpl_choice = _tpl_sel.split("(")[-1].rstrip(")")
            if st.button(
                "💾 Salva template cartella",
                key=f"{key_prefix}_salva_cartella_tpl_{user_id}",
                type="primary",
            ):
                try:
                    self.auth.set_user_cartella_prescrizione_template(
                        user_id,
                        _tpl_choice,
                        modificato_da=st.session_state.user["user_id"],
                    )
                    user_data["cartella_prescrizione_template"] = _tpl_choice
                    st.session_state.modifica_user_data = user_data
                    self._invalida_cache_utenti(
                        user_role, st.session_state.user.get("user_id")
                    )
                    if user_id == st.session_state.user.get("user_id"):
                        st.session_state.user[
                            "cartella_prescrizione_template"
                        ] = _tpl_choice
                    st.session_state["_flash_cartella_tpl"] = (
                        f"✅ Template cartella aggiornato a "
                        f"**{template_meta(_tpl_choice).get('label_ui')}**."
                    )
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore salvataggio template cartella: {e}")
            _flash_tpl = st.session_state.pop("_flash_cartella_tpl", None)
            if _flash_tpl:
                st.success(_flash_tpl)
        
        # Mostra logo attuale se presente (nel profilo: anteprima nella sezione Logo)
        logo_attuale = user_data.get('logo_personalizzato')
        if logo_attuale and os.path.exists(logo_attuale) and not profilo_personale:
            st.markdown("### 🖼️ Logo Attuale")
            col_logo1, col_logo2, col_logo3 = st.columns([1, 2, 1])
            with col_logo2:
                try:
                    st.image(logo_attuale, width=200, caption="Logo personalizzato attuale")
                except:
                    st.info("⚠️ Logo non visualizzabile")
        
        # Recupera footer attuale
        footer_attuale = self.auth.get_footer_report_utente(user_id)
        
        # Verifica se l'utente sta modificando se stesso (solo così può vedere/modificare l'API key)
        is_modifying_self = user_id == st.session_state.user.get('user_id')
        
        # Recupera dati utente SEMPRE dal database per essere sicuri
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT ruolo, tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                result = cursor.fetchone()
                if result:
                    user_ruolo_modificato = result[0] or ''
                    user_tipo_supervisore = result[1] or ''
                    # Aggiorna user_data per le verifiche successive
                    user_data['ruolo'] = user_ruolo_modificato
                    user_data['tipo_supervisore'] = user_tipo_supervisore
                else:
                    user_ruolo_modificato = user_data.get('ruolo', '') or ''
                    user_tipo_supervisore = user_data.get('tipo_supervisore', '') or ''
        except Exception as e:
            st.error(f"Errore nel recupero dati utente: {e}")
            user_ruolo_modificato = user_data.get('ruolo', '') or ''
            user_tipo_supervisore = user_data.get('tipo_supervisore', '') or ''
        
        # Recupera API key attuale SOLO se l'utente sta modificando se stesso
        api_key_attuale = None
        if is_modifying_self:
            api_key_attuale = self.auth.get_api_key_utente(user_id)
        
        # Sezione API Key — compatta (fuori dal form; valori letti da session_state al submit)
        dettatura_cloud_opt_in = False
        if is_modifying_self:
            has_key = bool(api_key_attuale)

            if profilo_personale:
                PaginaGestioneUtenti._profilo_styles()
                # Non mostrare i controlli account se si sta già modificando la password
                _pwd_mode = st.session_state.get("modifica_password_user") == user_id
                if not _pwd_mode:
                    with st.container(border=True):
                        st.markdown(
                            """
                            <div class="anet-prof-account-head">
                              <p class="t">🔐 Accesso e AI</p>
                              <p class="s">Credenziali e chiave Gemini — separate dai dati anagrafici</p>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )
                        col_ai, col_pwd = st.columns([1.75, 1])
                        with col_ai:
                            if has_key:
                                st.markdown(
                                    '<div class="anet-prof-api-status on"><span class="dot"></span>'
                                    "API Key Gemini · salvata sul account</div>",
                                    unsafe_allow_html=True,
                                )
                            else:
                                st.markdown(
                                    '<div class="anet-prof-api-status off"><span class="dot"></span>'
                                    "API Key Gemini · mancante (serve per le analisi AI)</div>",
                                    unsafe_allow_html=True,
                                )

                            if has_key:
                                c_show, c_rm = st.columns(2)
                                with c_show:
                                    mostra_key = st.checkbox(
                                        "Mostra chiave",
                                        key=f"{key_prefix}_mostra_key_{user_id}",
                                        value=False,
                                        help="Visualizza la API Key attualmente salvata",
                                    )
                                with c_rm:
                                    rimuovi_api_key = st.checkbox(
                                        "Rimuovi al salvataggio",
                                        key=f"{key_prefix}_rimuovi_api_key_{user_id}",
                                        help="Elimina la chiave salvata quando premi Salva",
                                    )
                                if mostra_key and not rimuovi_api_key:
                                    st.code(api_key_attuale, language=None)
                                elif not mostra_key and not rimuovi_api_key:
                                    tail = api_key_attuale[-4:] if len(api_key_attuale) >= 4 else "····"
                                    st.caption(f"Anteprima: `····{tail}`")
                            else:
                                mostra_key = False
                                rimuovi_api_key = False

                            nuova_api_key = st.text_input(
                                "Nuova API Key" if has_key else "Google Gemini API Key",
                                type="password",
                                value="",
                                key=f"{key_prefix}_api_key_{user_id}",
                                disabled=bool(has_key and rimuovi_api_key),
                                help=(
                                    "Lascia vuoto per mantenere quella attuale, oppure incolla una nuova chiave."
                                    if has_key
                                    else "Incolla la tua API Key di Google Gemini."
                                ),
                                placeholder=(
                                    "Vuoto = mantieni · oppure incolla per sostituire"
                                    if has_key
                                    else "Incolla la API Key Gemini…"
                                ),
                            )
                            if has_key and rimuovi_api_key:
                                st.caption("La chiave verrà eliminata al salvataggio dei dati personali.")

                        with col_pwd:
                            st.markdown(
                                """
                                <div class="anet-prof-pwd-box">
                                  <p class="t">Password di accesso</p>
                                  <p class="s">Aggiorna la password del tuo account. Non modifica i dati anagrafici.</p>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                            if st.button(
                                "Modifica password",
                                key=f"{key_prefix}_modifica_password_{user_id}",
                                width="stretch",
                                type="secondary",
                            ):
                                st.session_state.modifica_password_user = user_id
                                st.session_state.modifica_password_username = user_data.get("username", "")
                                st.rerun()

                # Adesione dettatura cloud APS (profilo): indipendente da GCP server
                _opt_in_attuale = False
                try:
                    _opt_in_attuale = bool(self.auth.get_dettatura_cloud_opt_in(user_id))
                except Exception:
                    _opt_in_attuale = False
                _svc_ok = False
                _svc_reason = ""
                try:
                    from core.gcp_stt import get_status as _gcp_stt_status

                    _st = _gcp_stt_status()
                    _svc_ok = bool(_st.configured)
                    _svc_reason = (_st.reason or "").strip()
                except Exception:
                    pass
                with st.container(border=True):
                    st.markdown("**Dettatura cloud — adesione APS** (quota mensile)")
                    st.caption(
                        "Opzionale. Adesione sul profilo **indipendente** dalla configurazione "
                        "Google Cloud sul server: puoi attivarla/disattivarla anche senza contratto. "
                        "Con servizio attivo: audio → backend APS → Google Cloud STT → testo. "
                        "Se disattiva: in Smart solo digita/incolla."
                    )
                    dettatura_cloud_opt_in = st.checkbox(
                        "Adesione dettatura cloud sul mio account",
                        value=_opt_in_attuale,
                        key=f"{key_prefix}_dettatura_cloud_{user_id}",
                    )
                    if _svc_ok:
                        st.caption("Servizio cloud configurato sul server.")
                    elif _opt_in_attuale:
                        st.caption(
                            "Adesione salvata. Servizio non ancora attivo sul server"
                            + (f" ({_svc_reason})" if _svc_reason else "")
                            + " — microfono Colloquio non disponibile."
                        )
                    else:
                        st.caption(
                            "Servizio non ancora attivo sul server"
                            + (f" ({_svc_reason})" if _svc_reason else "")
                            + ". Puoi comunque salvare l’adesione per prove locali."
                        )

            else:
                st.markdown("---")
                st.markdown("### 🔑 Configurazione API Key")
                st.caption(
                    "Una volta salvata sul account non va reinserita a ogni login."
                    if has_key
                    else "Inserisci la chiave per usare le funzionalità AI."
                )

                if has_key:
                    c_show, c_rm = st.columns(2)
                    with c_show:
                        mostra_key = st.checkbox(
                            "Mostra chiave",
                            key=f"{key_prefix}_mostra_key_{user_id}",
                            value=False,
                            help="Visualizza la API Key attualmente salvata",
                        )
                    with c_rm:
                        rimuovi_api_key = st.checkbox(
                            "Rimuovi al salvataggio",
                            key=f"{key_prefix}_rimuovi_api_key_{user_id}",
                            help="Elimina la chiave salvata quando premi Salva",
                        )
                    if mostra_key and not rimuovi_api_key:
                        st.code(api_key_attuale, language=None)
                    elif not mostra_key and not rimuovi_api_key:
                        tail = api_key_attuale[-4:] if len(api_key_attuale) >= 4 else "····"
                        st.caption(f"Anteprima: `····{tail}` — spunta «Mostra chiave» per intera.")
                else:
                    mostra_key = False
                    rimuovi_api_key = False

                nuova_api_key = st.text_input(
                    "Nuova API Key" if has_key else "Google Gemini API Key",
                    type="password",
                    value="",
                    key=f"{key_prefix}_api_key_{user_id}",
                    disabled=bool(has_key and rimuovi_api_key),
                    help=(
                        "Lascia vuoto per mantenere quella attuale, oppure incolla una nuova chiave per sostituirla."
                        if has_key
                        else "Incolla la tua API Key di Google Gemini."
                    ),
                    placeholder=(
                        "Vuoto = mantieni · oppure incolla per sostituire"
                        if has_key
                        else "Incolla la API Key Gemini…"
                    ),
                )
                if has_key and rimuovi_api_key:
                    st.caption("La chiave verrà eliminata al salvataggio dei dati personali.")
        
        # Tipo supervisore — fuori dal form (admin può modificarlo su altri utenti)
        if user_ruolo_modificato == 'supervisore':
            is_admin = user_role == 'admin'
            is_not_self = user_id != st.session_state.user.get('user_id')
            tipo_attuale = user_tipo_supervisore or ""
            opzioni = ["", "Consulente Scientifico", "Consulente Marketing", "Consulente Clinico", "Consulente Tecnico", "Altro"]

            if is_admin and is_not_self:
                st.markdown("---")
                st.caption("Il tipo viene registrato negli apprendimenti AI quando questo supervisore dà feedback.")
                if tipo_attuale in opzioni:
                    index_default = opzioni.index(tipo_attuale)
                else:
                    index_default = 0
                st.selectbox(
                    "Tipo supervisore",
                    opzioni,
                    index=index_default,
                    key=f"{key_prefix}_tipo_supervisore_{user_id}",
                    help="Assegnato in creazione; modificabile solo da admin.",
                )
            elif profilo_personale:
                if tipo_attuale:
                    st.caption(f"Tipo supervisore: **{tipo_attuale}** · modificabile solo da admin")
                else:
                    st.caption("Tipo supervisore non assegnato.")
            else:
                st.markdown("---")
                if tipo_attuale:
                    st.info(f"Tipo supervisore: **{tipo_attuale}** (modificabile solo da admin)")
                else:
                    st.warning("Tipo supervisore non assegnato — serve per tracciare i feedback negli apprendimenti AI.")
        
        _form_gen_key = f"{key_prefix}_form_gen_{user_id}"
        _form_gen = int(st.session_state.get(_form_gen_key, 0) or 0)
        with st.form(f"{key_prefix}_modifica_utente_{user_id}_g{_form_gen}", clear_on_submit=False):
            if profilo_personale:
                from datetime import date as _date_cls
                _fk = f"{key_prefix}_g{_form_gen}"

                self._profilo_block_title("Dati personali")
                st.caption("Anagrafica, profilo professionale e dati fiscali usati anche nei documenti (contratti / GDPR).")

                r1c1, r1c2 = st.columns(2)
                with r1c1:
                    username = st.text_input(
                        "Username *",
                        value=user_data.get('username', ''),
                        key=f"{_fk}_username_{user_id}",
                        help="Nome utente univoco per il login",
                    )
                    nome = st.text_input(
                        "Nome",
                        value=user_data.get('nome', ''),
                        key=f"{_fk}_nome_{user_id}",
                    )
                    struttura = st.text_input(
                        "Struttura",
                        value=user_data.get('struttura', ''),
                        key=f"{_fk}_struttura_{user_id}",
                    )
                with r1c2:
                    email = st.text_input(
                        "Email",
                        value=user_data.get('email', ''),
                        key=f"{_fk}_email_{user_id}",
                    )
                    cognome = st.text_input(
                        "Cognome",
                        value=user_data.get('cognome', ''),
                        key=f"{_fk}_cognome_{user_id}",
                    )

                st.markdown("**Profilo professionale**")
                r2c1, r2c2, r2c3 = st.columns(3)
                with r2c1:
                    _tit_opts = ["", "Dott.", "Dott.ssa", "Dr.", "Dr.ssa", "Ft.", "Ft.ssa", "Prof.", "Prof.ssa"]
                    _tit_cur = user_data.get("titolo_professionale") or ""
                    titolo_professionale = st.selectbox(
                        "Titolo",
                        options=_tit_opts,
                        index=_tit_opts.index(_tit_cur) if _tit_cur in _tit_opts else 0,
                        key=f"{_fk}_titolo_{user_id}",
                        help="Compare nella Cartella SHAPE / scheda di prescrizione",
                    )
                with r2c2:
                    ordine_professionale = st.text_input(
                        "Iscritta/o all'ordine",
                        value=user_data.get("ordine_professionale") or "",
                        key=f"{_fk}_ordine_{user_id}",
                        placeholder="es. Ordine Fisioterapisti di Roma",
                        help="Compare in Cartella SHAPE come «Iscritta/o all'ordine»",
                    )
                with r2c3:
                    numero_iscrizione_ordine = st.text_input(
                        "N° iscrizione all'ordine",
                        value=user_data.get("numero_iscrizione_ordine") or "",
                        key=f"{_fk}_n_iscrizione_{user_id}",
                        placeholder="es. 12345",
                    )

                st.markdown("**Residenza e contatti**")
                col_anag1, col_anag2 = st.columns(2)
                with col_anag1:
                    luogo_nascita = st.text_input(
                        "Luogo di nascita",
                        value=user_data.get('luogo_nascita', '') or '',
                        key=f"{_fk}_luogo_nascita_{user_id}",
                    )
                    data_nascita_str = user_data.get('data_nascita', '') or ''
                    data_nascita_value = None
                    if data_nascita_str:
                        try:
                            data_nascita_value = datetime.strptime(data_nascita_str, '%Y-%m-%d').date()
                        except Exception:
                            pass
                    data_nascita = st.date_input(
                        "Data di nascita",
                        value=data_nascita_value,
                        min_value=_date_cls(1900, 1, 1),
                        max_value=_date_cls.today(),
                        key=f"{_fk}_data_nascita_{user_id}",
                        format="DD/MM/YYYY",
                    )
                    citta_residenza = st.text_input(
                        "Città di residenza",
                        value=user_data.get('citta_residenza', '') or '',
                        key=f"{_fk}_citta_residenza_{user_id}",
                    )
                with col_anag2:
                    indirizzo_completo = st.text_input(
                        "Indirizzo completo",
                        value=user_data.get('indirizzo_completo', '') or '',
                        key=f"{_fk}_indirizzo_completo_{user_id}",
                    )
                    telefono = st.text_input(
                        "Telefono",
                        value=user_data.get('telefono', '') or '',
                        key=f"{_fk}_telefono_{user_id}",
                    )
                    pec = st.text_input(
                        "PEC",
                        value=user_data.get('pec', '') or '',
                        key=f"{_fk}_pec_{user_id}",
                    )

                st.markdown("**Dati fiscali**")
                fisc1, fisc2, fisc3 = st.columns(3)
                with fisc1:
                    partita_iva = st.text_input(
                        "Partita IVA",
                        value=user_data.get('partita_iva', '') or '',
                        key=f"{_fk}_partita_iva_{user_id}",
                    )
                with fisc2:
                    codice_fiscale = st.text_input(
                        "Codice Fiscale",
                        value=user_data.get('codice_fiscale', '') or '',
                        key=f"{_fk}_codice_fiscale_{user_id}",
                    )
                with fisc3:
                    codice_destinatario = st.text_input(
                        "Codice destinatario",
                        value=user_data.get('codice_destinatario', '') or '',
                        key=f"{_fk}_codice_destinatario_{user_id}",
                    )
            else:
                st.markdown("### 📋 Dati Personali")
                username = st.text_input("Username *", value=user_data.get('username', ''), help="Nome utente univoco per il login")
                email = st.text_input("Email", value=user_data.get('email', ''))
                nome = st.text_input("Nome", value=user_data.get('nome', ''))
                cognome = st.text_input("Cognome", value=user_data.get('cognome', ''))
                struttura = st.text_input("Struttura", value=user_data.get('struttura', ''))
                st.markdown("#### Profilo professionale")
                r2c1, r2c2, r2c3 = st.columns(3)
                with r2c1:
                    titolo_professionale = st.text_input(
                        "Titolo",
                        value=user_data.get("titolo_professionale") or "",
                        placeholder="Dott. / Ft. / …",
                    )
                with r2c2:
                    ordine_professionale = st.text_input(
                        "Iscritta/o all'ordine",
                        value=user_data.get("ordine_professionale") or "",
                    )
                with r2c3:
                    numero_iscrizione_ordine = st.text_input(
                        "N° iscrizione all'ordine",
                        value=user_data.get("numero_iscrizione_ordine") or "",
                    )
            
            # Recupera tipo_supervisore da session_state se presente
            # Se è modificabile, il widget ha già aggiornato session_state con la chiave del widget
            if user_ruolo_modificato == 'supervisore':
                if user_role == 'admin' and user_id != st.session_state.user.get('user_id'):
                    # Widget modificabile - leggi dalla chiave del widget (il widget aggiorna automaticamente session_state)
                    tipo_selezionato = st.session_state.get(f"{key_prefix}_tipo_supervisore_{user_id}", None)
                    # Se "Altro" è selezionato, leggi il valore dal campo testo
                    if tipo_selezionato == "Altro":
                        tipo_supervisore = st.session_state.get(f"{key_prefix}_tipo_supervisore_altro_{user_id}", None)
                    elif tipo_selezionato:
                        tipo_supervisore = tipo_selezionato
                    else:
                        tipo_supervisore = None
                else:
                    # Solo visualizzazione - usa il valore attuale dal database
                    tipo_supervisore = user_tipo_supervisore or None
            else:
                tipo_supervisore = None
            
            # Campo sottoruolo (legacy, mantenuto per compatibilità)
            sottoruolo = user_data.get('sottoruolo', '')
            
            # Sezione API Key rimossa da qui - ora è all'inizio, fuori dal form
            # Recupera i valori dalla session_state se l'utente sta modificando se stesso
            if is_modifying_self:
                nuova_api_key = st.session_state.get(f"{key_prefix}_api_key_{user_id}", "")
                rimuovi_api_key = st.session_state.get(f"{key_prefix}_rimuovi_api_key_{user_id}", False)
                _dict_key = f"{key_prefix}_dettatura_cloud_{user_id}"
                if _dict_key in st.session_state:
                    dettatura_cloud_opt_in = bool(st.session_state.get(_dict_key))
                else:
                    try:
                        dettatura_cloud_opt_in = bool(
                            self.auth.get_dettatura_cloud_opt_in(user_id)
                        )
                    except Exception:
                        dettatura_cloud_opt_in = False
            else:
                # Se un admin sta modificando un altro utente, mostra solo un messaggio informativo
                st.markdown("---")
                st.info("ℹ️ La configurazione dell'API Key è personale e può essere gestita solo da ciascun utente nel proprio profilo.")
                nuova_api_key = None
                rimuovi_api_key = False
                # Admin può abilitare/disabilitare dettatura cloud (quota) sull'account
                _opt_admin = False
                try:
                    _opt_admin = bool(self.auth.get_dettatura_cloud_opt_in(user_id))
                except Exception:
                    _opt_admin = False
                if user_role == "admin":
                    dettatura_cloud_opt_in = st.checkbox(
                        "Adesione dettatura cloud APS (quota mensile) — su questo account",
                        value=_opt_admin,
                        key=f"{key_prefix}_dettatura_cloud_{user_id}",
                        help="Indipendente da GCP sul server. Equivalente a Preferenze Smart / profilo.",
                    )
                else:
                    dettatura_cloud_opt_in = _opt_admin
                    st.caption(
                        "Dettatura cloud: "
                        + ("attiva" if _opt_admin else "disattiva")
                        + " (solo admin può modificarla qui)."
                    )
            
            if profilo_personale:
                _fk = f"{key_prefix}_g{_form_gen}"
                st.session_state.pop("_profilo_focus_section", None)
                app_access_attuale = user_data.get('app_access', 'clinica') or 'clinica'

                if user_role != "admin":
                    self._profilo_block_title("Accesso applicazioni")
                    _acc_lbl = {
                        "clinica": "Clinica",
                        "anagrafica": "Anagrafica",
                        "entrambe": "Entrambe",
                    }.get(app_access_attuale, app_access_attuale)
                    st.caption(f"Impostato dall’admin: **{_acc_lbl}** · non modificabile qui.")
                    app_access = app_access_attuale
                else:
                    self._profilo_block_title("Accesso applicazioni")
                    app_access = st.selectbox(
                        "Accesso applicazioni *",
                        ["clinica", "anagrafica", "entrambe"],
                        key=f"{_fk}_app_access_{user_id}",
                        index=["clinica", "anagrafica", "entrambe"].index(app_access_attuale)
                        if app_access_attuale in ["clinica", "anagrafica", "entrambe"] else 0,
                    )

                self._profilo_block_title("Logo e intestazione report")
                st.caption("Compare nei PDF generati (contratti, report).")
                if logo_attuale and os.path.exists(logo_attuale):
                    try:
                        st.image(logo_attuale, width=140, caption="Logo attuale")
                    except Exception:
                        st.caption("Logo attuale non visualizzabile.")
                nuovo_logo = st.file_uploader(
                    "Carica logo (PNG/JPG)",
                    type=['png', 'jpg', 'jpeg'],
                    key=f"{_fk}_logo_upload_{user_id}",
                )
                if nuovo_logo:
                    try:
                        from PIL import Image as PILImage
                        st.image(PILImage.open(nuovo_logo), width=140, caption="Anteprima")
                    except Exception:
                        st.warning("Anteprima non disponibile")
                rimuovi_logo = st.checkbox(
                    "Rimuovi logo personalizzato",
                    key=f"{_fk}_rimuovi_logo_{user_id}",
                )
                footer_text = st.text_area(
                    "Footer / intestazione report",
                    value=footer_attuale or '',
                    height=100,
                    key=f"{_fk}_footer_text_{user_id}",
                    placeholder="Indirizzo, telefono, P.IVA…",
                )
            else:
                _fk = f"{key_prefix}_g{_form_gen}"
                st.markdown("---")
                app_access_attuale = user_data.get('app_access', 'clinica') or 'clinica'
                st.markdown("### 🔐 Accesso Applicazioni")
                _ruolo_mod = (user_data.get("ruolo") or "").strip().lower()
                if _ruolo_mod == "admin":
                    app_access = "clinica"
                    st.caption(
                        "Ruolo **admin**: solo App Clinica (**Gestione utenti**). "
                        "App Anagrafica non disponibile."
                    )
                else:
                    app_access = st.selectbox(
                        "Accesso Applicazioni *",
                        ["clinica", "anagrafica", "entrambe"],
                        key=f"{_fk}_app_access_{user_id}",
                        index=["clinica", "anagrafica", "entrambe"].index(app_access_attuale) if app_access_attuale in ["clinica", "anagrafica", "entrambe"] else 0,
                        help="Seleziona a quali applicazioni l'utente può accedere:\n"
                             "- **Clinica**: Solo App Clinica (dati clinici)\n"
                             "- **Anagrafica**: Solo App Anagrafica (dati identificativi)\n"
                             "- **Entrambe**: Accesso completo a entrambe le app"
                    )
                    st.caption("💡 **Nota:** Gli utenti con accesso solo 'Anagrafica' (es. segretarie) non possono accedere ai dati clinici per rispettare il principio di minimizzazione dei dati.")
            
                st.markdown("---")
                st.markdown("### 🖼️ Personalizzazione Logo e Intestazione")
                st.markdown("#### Logo Personalizzato")
                st.caption("Compare nei report PDF (PNG, JPG, JPEG).")
                nuovo_logo = st.file_uploader(
                    "Carica Logo",
                    type=['png', 'jpg', 'jpeg'],
                    key=f"{_fk}_logo_upload_{user_id}",
                    help="Il logo verrà utilizzato nell'header dei report PDF generati"
                )
                if nuovo_logo:
                    try:
                        from PIL import Image as PILImage
                        img = PILImage.open(nuovo_logo)
                        st.image(img, width=200, caption="Anteprima nuovo logo")
                    except Exception:
                        st.warning("⚠️ Impossibile visualizzare l'anteprima del logo")
                rimuovi_logo = st.checkbox(
                    "Rimuovi logo personalizzato",
                    key=f"{_fk}_rimuovi_logo_{user_id}",
                )
                st.markdown("#### Intestazione/Footer Report")
                st.caption("Testo in calce ai PDF (indirizzo, telefono, P.IVA, …).")
                footer_text = st.text_area(
                    "Intestazione/Footer Personalizzato",
                    value=footer_attuale or '',
                    height=150,
                    key=f"{_fk}_footer_text_{user_id}",
                    help="Puoi inserire più righe. Questo testo apparirà nel footer dei report PDF generati.",
                    placeholder="Esempio:\nThe Anatomical Network APS\nVia Fermo 2c, 00182 Roma\nTel: +39 0670307188 | P.IVA: 08832150588"
                )
                st.markdown("---")
                st.markdown("### 💼 Dati Fiscali")
                st.caption("Usati per documenti legali (GDPR, contratti, ecc.).")
                fisc1, fisc2 = st.columns(2)
                with fisc1:
                    partita_iva = st.text_input(
                        "Partita IVA",
                        value=user_data.get('partita_iva', '') or '',
                        key=f"{_fk}_partita_iva_{user_id}",
                        help="Partita IVA della struttura (es: IT12345678901)"
                    )
                with fisc2:
                    codice_fiscale = st.text_input(
                        "Codice Fiscale",
                        value=user_data.get('codice_fiscale', '') or '',
                        key=f"{_fk}_codice_fiscale_{user_id}",
                        help="Codice fiscale (per persone fisiche)"
                    )
                st.markdown("#### 📝 Dati Anagrafici (per documenti legali)")
                col_anag1, col_anag2 = st.columns(2)
                with col_anag1:
                    luogo_nascita = st.text_input(
                        "Luogo di Nascita",
                        value=user_data.get('luogo_nascita', '') or '',
                        key=f"{_fk}_luogo_nascita_{user_id}",
                        help="Luogo di nascita (es: Roma)"
                    )
                    data_nascita_str = user_data.get('data_nascita', '') or ''
                    data_nascita_value = None
                    if data_nascita_str:
                        try:
                            data_nascita_value = datetime.strptime(data_nascita_str, '%Y-%m-%d').date()
                        except Exception:
                            pass
                    from datetime import date
                    data_nascita = st.date_input(
                        "Data di Nascita",
                        value=data_nascita_value,
                        min_value=date(1900, 1, 1),
                        max_value=date.today(),
                        key=f"{_fk}_data_nascita_{user_id}",
                        help="Data di nascita",
                        format="DD/MM/YYYY"
                    )
                with col_anag2:
                    citta_residenza = st.text_input(
                        "Città di Residenza",
                        value=user_data.get('citta_residenza', '') or '',
                        key=f"{_fk}_citta_residenza_{user_id}",
                        help="Città di residenza (per 'residente in')"
                    )
                indirizzo_completo = st.text_input(
                    "Indirizzo Completo",
                    value=user_data.get('indirizzo_completo', '') or '',
                    key=f"{_fk}_indirizzo_completo_{user_id}",
                    help="Indirizzo completo (via, numero civico, CAP, città)"
                )
                tel1, tel2 = st.columns(2)
                with tel1:
                    telefono = st.text_input(
                        "Telefono",
                        value=user_data.get('telefono', '') or '',
                        key=f"{_fk}_telefono_{user_id}",
                        help="Numero di telefono della struttura"
                    )
                with tel2:
                    pec = st.text_input(
                        "PEC",
                        value=user_data.get('pec', '') or '',
                        key=f"{_fk}_pec_{user_id}",
                        help="Indirizzo PEC (opzionale)"
                    )
                codice_destinatario = st.text_input(
                    "Codice Destinatario",
                    value=user_data.get('codice_destinatario', '') or '',
                    key=f"{_fk}_codice_destinatario_{user_id}",
                    help="Codice destinatario per fatturazione elettronica (opzionale)"
                )
            
            submitted = st.form_submit_button(
                "Registra dati personali" if profilo_personale else "💾 Salva Modifiche",
                type="primary",
            )
            
            if submitted:
                if not username:
                    st.error("❌ Username è obbligatorio")
                else:
                    try:
                        # Gestione logo
                        logo_path_to_save = None
                        if rimuovi_logo:
                            logo_path_to_save = ""  # Stringa vuota per rimuovere
                        elif nuovo_logo:
                            # Salva il nuovo logo
                            # Crea directory se non esiste
                            logos_dir = "logos_personalizzati"
                            if not os.path.exists(logos_dir):
                                os.makedirs(logos_dir)
                            
                            # Salva file temporaneo
                            file_ext = nuovo_logo.name.split('.')[-1] if '.' in nuovo_logo.name else 'png'
                            temp_logo_path = os.path.join(logos_dir, f"temp_{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{file_ext}")
                            
                            with open(temp_logo_path, "wb") as f:
                                f.write(nuovo_logo.getbuffer())
                            
                            # Rinomina file permanente
                            new_logo_path = os.path.join(logos_dir, f"{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{file_ext}")
                            if os.path.exists(temp_logo_path):
                                os.rename(temp_logo_path, new_logo_path)
                                logo_path_to_save = new_logo_path
                                
                                # Rimuovi vecchio logo se esiste
                                if logo_attuale and os.path.exists(logo_attuale) and logo_attuale != new_logo_path:
                                    try:
                                        os.remove(logo_attuale)
                                    except:
                                        pass
                        
                        # Gestione data_nascita (converti in stringa)
                        data_nascita_str = None
                        if data_nascita:
                            data_nascita_str = data_nascita.strftime('%Y-%m-%d')
                        
                        # Aggiorna dati utente
                        result = self.auth.update_user_data(
                            user_id=user_id,
                            username=username,
                            email=email,
                            nome=nome,
                            cognome=cognome,
                            struttura=struttura,
                            logo_path=logo_path_to_save,
                            modificato_da=st.session_state.user['user_id'],
                            current_user_role=user_role,
                            tipo_supervisore=tipo_supervisore if (user_role == 'admin' and user_ruolo_modificato == 'supervisore' and tipo_supervisore is not None) else None,
                            partita_iva=partita_iva,
                            indirizzo_completo=indirizzo_completo,
                            telefono=telefono,
                            pec=pec,
                            codice_fiscale=codice_fiscale,
                            codice_destinatario=codice_destinatario,
                            luogo_nascita=luogo_nascita if luogo_nascita else None,
                            data_nascita=data_nascita_str,
                            citta_residenza=citta_residenza if citta_residenza else None,
                            app_access=app_access,
                            titolo_professionale=(titolo_professionale or "").strip() or "",
                            ordine_professionale=(ordine_professionale or "").strip() or "",
                            numero_iscrizione_ordine=(numero_iscrizione_ordine or "").strip() or "",
                        )
                        
                        # Salva footer se modificato
                        if footer_text != footer_attuale:
                            self.auth.salva_footer_report_utente(user_id, footer_text)
                        
                        # Gestione API key - SOLO se l'utente sta modificando se stesso
                        if is_modifying_self:
                            if rimuovi_api_key:
                                # Rimuovi API key
                                self.auth.salva_api_key_utente(user_id, "")
                                st.info("ℹ️ API Key rimossa. Dovrai inserirla nuovamente.")
                                # Aggiorna session_state
                                st.session_state.api_key = ""
                                if 'api_key_saved' in st.session_state.user:
                                    del st.session_state.user['api_key_saved']
                                # ✅ Invalida cache API key nella sidebar
                                if 'api_key_configured_cache' in st.session_state:
                                    del st.session_state['api_key_configured_cache']
                            elif nuova_api_key and nuova_api_key.strip():
                                # Salva nuova API key
                                if self.auth.salva_api_key_utente(user_id, nuova_api_key.strip()):
                                    # ✅ Aggiorna immediatamente session_state e ricarica dal database
                                    api_key_salvata = self.auth.get_api_key_utente(user_id)
                                    if api_key_salvata:
                                        st.session_state.api_key = api_key_salvata
                                        st.session_state.user['api_key_saved'] = api_key_salvata
                                    else:
                                        # Fallback: usa quella appena salvata
                                        st.session_state.api_key = nuova_api_key.strip()
                                        st.session_state.user['api_key_saved'] = nuova_api_key.strip()
                                    
                                    # ✅ Invalida cache API key nella sidebar per forzare refresh
                                    if 'api_key_configured_cache' in st.session_state:
                                        del st.session_state['api_key_configured_cache']
                                    
                                    st.success("✅ API Key salvata e attivata! Puoi utilizzarla immediatamente.")

                        # Opt-in dettatura cloud (self o admin su account altrui)
                        try:
                            _dict_saved = self.auth.set_dettatura_cloud_opt_in(
                                user_id, bool(dettatura_cloud_opt_in)
                            )
                            if not _dict_saved:
                                st.warning(
                                    "Dettatura cloud non aggiornata "
                                    "(colonna DB o permesso). Riprova dopo un refresh."
                                )
                        except Exception as _e_dict:
                            st.warning(f"Dettatura cloud non aggiornata: {_e_dict}")
                        if result:
                            if user_role == 'admin' and product_tier_choice is not None:
                                try:
                                    self.auth.set_user_product_tier(
                                        user_id,
                                        product_tier_choice or None,
                                        modificato_da=st.session_state.user['user_id'],
                                    )
                                    if is_modifying_self:
                                        st.session_state.user['product_tier'] = product_tier_choice or None
                                        # Invalida cache entitlements sidebar
                                        for k in list(st.session_state.keys()):
                                            if str(k).startswith("entitlements_payload_"):
                                                del st.session_state[k]
                                except Exception as e:
                                    st.warning(f"Dati salvati, ma piano prodotto non aggiornato: {e}")
                            # ✅ Invalida cache utenti per aggiornare la lista / profilo
                            self._invalida_cache_utenti(user_role, st.session_state.user.get('user_id'))
                            if 'modifica_user_id' in st.session_state:
                                del st.session_state.modifica_user_id
                            if 'modifica_user_data' in st.session_state:
                                del st.session_state.modifica_user_data
                            # Allinea session utente corrente + reset widget form (altrimenti i key Streamlit
                            # tengono i vecchi valori e la pagina sembra non aggiornarsi).
                            if is_modifying_self and st.session_state.get("user"):
                                u = st.session_state.user
                                u["username"] = username
                                u["email"] = email
                                u["nome"] = nome
                                u["cognome"] = cognome
                                u["struttura"] = struttura
                            PaginaGestioneUtenti._clear_form_widget_keys(key_prefix, user_id)
                            st.session_state[_form_gen_key] = _form_gen + 1
                            st.session_state["_flash_profilo_dati_salvati"] = (
                                "✅ Registrazione avvenuta: i dati personali, fiscali e anagrafici sono stati salvati."
                                if profilo_personale
                                else "✅ Utente modificato con successo!"
                            )
                            # Se si era arrivati da Documenti → Modifica, torna lì dopo il salvataggio
                            if profilo_personale:
                                _back = layout_kit.consume_profilo_nav_return()
                                if _back:
                                    layout_kit.request_profilo_nav(_back)
                            st.rerun()
                        else:
                            st.error("❌ Errore durante la modifica. Verifica i permessi.")
                    except Exception as e:
                        st.error(f"❌ Errore: {str(e)}")
                        from ui.debug_ui import log_and_maybe_show_traceback
                        log_and_maybe_show_traceback(context="ui")
    def _mostra_form_modifica_password(self, user_id, username, user_role):
        """Mostra il form per modificare la password di un utente"""
        st.subheader(f"🔑 Modifica Password: {username}")
        
        if st.button("← Torna alla Lista", key="torna_lista_password"):
            del st.session_state.modifica_password_user
            del st.session_state.modifica_password_username
            st.rerun()
        
        with st.form(f"modifica_password_{user_id}", clear_on_submit=False):
            nuova_password = st.text_input("Nuova Password *", type="password", help="Inserisci la nuova password")
            conferma_password = st.text_input("Conferma Password *", type="password")
            
            submitted = st.form_submit_button("💾 Salva Password", type="primary")
            
            if submitted:
                if not nuova_password:
                    st.error("❌ Password è obbligatoria")
                elif nuova_password != conferma_password:
                    st.error("❌ Le password non corrispondono")
                else:
                    try:
                        result = self.auth.change_password(
                            user_id=user_id,
                            nuova_password=nuova_password,
                            modificato_da=st.session_state.user['user_id'],
                            current_user_role=user_role
                        )
                        
                        if result:
                            st.success("✅ Password modificata con successo!")
                            # ✅ Invalida cache utenti per aggiornare la lista
                            self._invalida_cache_utenti(user_role, st.session_state.user.get('user_id'))
                            del st.session_state.modifica_password_user
                            del st.session_state.modifica_password_username
                            st.rerun()
                        else:
                            st.error("❌ Errore durante la modifica. Verifica i permessi.")
                    except Exception as e:
                        st.error(f"❌ Errore: {str(e)}")
    
    def _mostra_log_attivita(self, user_role, current_user_id):
        """Mostra il log delle attività"""
        self._profilo_block_title("Log attività")
        
        # Filtri
        col1, col2 = st.columns(2)
        with col1:
            limite = st.number_input("Numero di log da mostrare", min_value=10, max_value=500, value=100, step=10)
        with col2:
            filtro_tipo = st.selectbox("Filtra per tipo", ["Tutti", "login", "logout", "creazione_utente", "cambio_stato_utente", "eliminazione_utente", "backup", "ripristino_backup"])
        
        # Recupera log
        if user_role == 'supervisore':
            logs = self.auth.get_user_logs_for_supervisor(current_user_id, limit=limite)
        else:
            logs = self.auth.get_user_logs(limit=limite)
        
        # Applica filtro tipo
        if filtro_tipo != "Tutti":
            logs = [log for log in logs if log.get('tipo_azione') == filtro_tipo]
        
        if not logs:
            st.info("Nessun log trovato.")
            return
        
        # Mostra log
        for log in logs:
            tipo_icona = {
                'login': '🔓',
                'logout': '🔒',
                'creazione_utente': '👥',
                'cambio_stato_utente': '🔄',
                'eliminazione_utente': '🗑️',
                'backup': '💾',
                'ripristino_backup': '🔄'
            }.get(log.get('tipo_azione', ''), '📝')
            
            col1, col2, col3 = st.columns([3, 2, 2])
            
            with col1:
                st.write(f"{tipo_icona} **{log.get('tipo_azione', 'N/A').replace('_', ' ').title()}**")
                if log.get('descrizione'):
                    st.caption(log['descrizione'])
                if log.get('dettagli'):
                    st.caption(log['dettagli'])
            
            with col2:
                st.write(f"👤 {log.get('username', 'N/A')}")
            
            with col3:
                data_azione = log.get('data_azione', '')
                if data_azione:
                    try:
                        if isinstance(data_azione, str):
                            data_formattata = data_azione[:19] if len(data_azione) > 19 else data_azione
                        else:
                            data_formattata = str(data_azione)
                        st.caption(f"🕒 {data_formattata}")
                    except:
                        st.caption("🕒 N/A")
                else:
                    st.caption("🕒 N/A")
            
            st.markdown("---")
    
    def _mostra_contratto_gdpr_operatore(self, user_id, user_data, user_role, context="profilo_personale"):
        """Documenti: stesso titolo delle altre sezioni profilo + sottomenu a chip."""
        self._profilo_page_header("Documenti")
        _flash = st.session_state.pop("_flash_profilo_dati_salvati", None)
        if _flash:
            st.caption(_flash.replace("✅ ", ""))
        _cg_inner = ["Contratti", "GDPR e Privacy", "Registro consensi"]
        _cg_pick = self._profilo_subnav(
            _cg_inner,
            key=f"contr_gdpr_inner_v3_{context}_{user_id}",
            label="Sottosezione documenti",
        )

        if _cg_pick == _cg_inner[0]:
            self._render_guida_sintetica_gdpr_app(sezione="contratti")
            if user_role == 'operatore':
                st.info("I contratti di co-sviluppo e NDA non sono disponibili per il ruolo operatore.")
            elif user_role in ['admin', 'supervisore']:
                self._mostra_form_contratto(user_id, user_data, user_role, solo_visualizzazione=False, context=context)
        elif _cg_pick == _cg_inner[1]:
            self._mostra_form_gdpr(
                user_id, user_data, user_role, context=context, subject_role=user_role
            )
        else:
            self._render_guida_sintetica_gdpr_app(sezione="consensi")
            self._mostra_registro_consensi_utente(
                user_id, user_data, user_role, context=context, subject_role=user_role
            )
    
    def _mostra_scheda_documenti_utente_gdpr(self, users, user_role, current_user_id):
        """Selezione utente + sottotab Contratti / GDPR / Registro (vista compatta in altezza)."""
        if user_role in ["admin", "supervisore"]:
            user_options = {f"{u['username']} ({u['ruolo']})": u["id"] for u in users}
            c_sel, _ = st.columns([2, 1])
            with c_sel:
                selected_user_label = st.selectbox(
                    "Utente",
                    options=list(user_options.keys()),
                    key="gdpr_scheda_select_utente",
                )
            selected_user_id = user_options[selected_user_label]
            selected_user_data = next((u for u in users if u["id"] == selected_user_id), None)
            if user_role == "admin" and selected_user_id == current_user_id:
                st.caption(
                    "Come admin non compili il contratto qui: solo consultazione PDF e stato."
                )
        else:
            selected_user_id = current_user_id
            selected_user_data = next((u for u in users if u["id"] == current_user_id), None)
            st.caption(f"Profilo: **{selected_user_data['username'] if selected_user_data else 'N/A'}**")

        if st.session_state.get("apri_tab_lista_utenti") and st.session_state.get("modifica_user_id"):
            with st.expander("✏️ Modifica dati anagrafici (apri se necessario)", expanded=True):
                modifica_user_id = st.session_state.modifica_user_id
                modifica_user_data = st.session_state.get("modifica_user_data")
                if not modifica_user_data:
                    modifica_user_data = self._get_user_data_completo(modifica_user_id)
                    if modifica_user_data:
                        st.session_state.modifica_user_data = modifica_user_data
                if modifica_user_data:
                    self._mostra_form_modifica_utente(
                        modifica_user_id,
                        modifica_user_data,
                        user_role,
                        key_prefix="gdpr_expander",
                    )
                    del st.session_state.apri_tab_lista_utenti
                else:
                    st.error("❌ Impossibile caricare i dati utente.")

        subject_role = (selected_user_data or {}).get("ruolo") or "operatore"

        if user_role == "admin" and selected_user_id != current_user_id:
            PaginaGestioneUtenti._widget_invia_feedback_admin(
                self.auth, selected_user_id, f"scheda_gdpr_u{selected_user_id}"
            )

        _sch_nav = ["Contratti", "GDPR e Privacy", "Registro consensi"]
        _sch_pick = self._profilo_subnav(
            _sch_nav,
            key=f"scheda_gdpr_sub_{selected_user_id}",
            label="Area documenti scheda utente",
        )
        if _sch_pick == _sch_nav[0]:
            self._render_guida_sintetica_gdpr_app(sezione="contratti")
            is_admin_viewing = user_role == "admin"
            self._mostra_form_contratto(
                selected_user_id,
                selected_user_data,
                user_role,
                solo_visualizzazione=is_admin_viewing,
                context="gestione_utenti",
            )
        elif _sch_pick == _sch_nav[1]:
            self._mostra_form_gdpr(
                selected_user_id,
                selected_user_data,
                user_role,
                context="gestione_utenti",
                subject_role=subject_role,
            )
        else:
            self._render_guida_sintetica_gdpr_app(sezione="consensi")
            self._mostra_registro_consensi_utente(
                selected_user_id,
                selected_user_data,
                user_role,
                context="gestione_utenti",
                subject_role=subject_role,
            )

    def _mostra_contratto_gdpr(self, user_role, current_user_id):
        """Contratti e GDPR in Gestione utenti (sotto titolo già presente)."""
        if st.session_state.get("apri_tab_lista_utenti") and st.session_state.get("modifica_user_id"):
            st.warning("⚠️ Per modificare i dati anagrafici usa la tab **Utenti** in alto, oppure l’expander nella scheda **Scheda utente**.")
            st.caption("Percorso: tab Utenti → cerca l’account → **Modifica**.")

        cache_key_users_gdpr = f"users_list_gdpr_{user_role}_{current_user_id}"
        cache_time_key_gdpr = f"{cache_key_users_gdpr}_time"
        current_time = time.time()
        cache_time = st.session_state.get(cache_time_key_gdpr, 0)
        if cache_key_users_gdpr not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
            users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
            st.session_state[cache_key_users_gdpr] = users
            st.session_state[cache_time_key_gdpr] = current_time
        else:
            users = st.session_state[cache_key_users_gdpr]

        if user_role == "admin":
            _adm_doc_nav = ["Coda approvazioni", "Scheda utente"]
            _adm_doc_key = f"admin_contratto_gdpr_nav_{current_user_id}"
            _legacy_doc = {
                "⚡ Coda approvazioni": _adm_doc_nav[0],
                "👤 Scheda utente (PDF / GDPR / consensi)": _adm_doc_nav[1],
            }
            _cur_doc = st.session_state.get(_adm_doc_key)
            if _cur_doc in _legacy_doc:
                st.session_state[_adm_doc_key] = _legacy_doc[_cur_doc]
            _adm_pick = self._profilo_subnav(
                _adm_doc_nav,
                key=_adm_doc_key,
                label="Vista documenti admin",
            )
            if _adm_pick == _adm_doc_nav[0]:
                st.caption(
                    "Filtra per stato, **apri una riga** per note, PDF firmati e pulsanti **Approva / Rifiuta**. "
                    "Se un utente ha firmato ma non compare in coda, prova il filtro **In compilazione** "
                    "oppure **Tutti** (caso disallineamento: PDF presente ma stato errato)."
                )
                self._mostra_pannello_admin_contratti()
            else:
                st.caption("Scegli un utente e passa tra Contratti, GDPR e Registro consensi.")
                self._mostra_scheda_documenti_utente_gdpr(users, user_role, current_user_id)
            return

        self._mostra_scheda_documenti_utente_gdpr(users, user_role, current_user_id)
    
    def _mostra_form_contratto(self, user_id, user_data, user_role, solo_visualizzazione=False, context="profilo_personale"):
        """
        Form per i dati contrattuali - Flusso completo: bozza → compilazione → invio → approvazione admin
        
        Args:
            user_id: ID dell'utente di cui visualizzare/modificare il contratto
            user_data: Dati utente
            user_role: Ruolo dell'utente corrente (admin, supervisore, operatore)
            solo_visualizzazione: Se True, admin sta solo visualizzando (non può compilare)
            context: Contesto di chiamata ("profilo_personale" o "gestione_utenti") per chiavi uniche
        """
        
        # Se admin sta visualizzando (altro utente o se stesso): solo visualizzazione (non compilazione)
        # CONTROLLO PRECOCE: se siamo in modalità visualizzazione, esegui solo quella parte e esci
        if solo_visualizzazione:
            # Recupera stato contratto dal database (solo per visualizzazione)
            contratti_utente = self.auth.get_contratti_utente(user_id)
            contratto_co_sviluppo = self._pick_contratto_row(contratti_utente, "contratto_co_sviluppo")
            stato_contratto = contratto_co_sviluppo.get('stato', 'Non compilato') if contratto_co_sviluppo else "Non compilato"
            # Verifica che user_id sia valido
            if not user_id:
                st.error("❌ ID utente non valido")
                return
            
            current_user_id = st.session_state.user.get('user_id')
            is_viewing_self = (user_id == current_user_id) if current_user_id else False
            
            # Se user_data non è disponibile, recuperalo con cache
            if not user_data:
                # ✅ Cache per evitare query ripetute
                cache_key_user_data_fallback = f'user_data_fallback_{user_role}_{current_user_id}_{user_id}'
                cache_time_key_fallback = f'{cache_key_user_data_fallback}_time'
                
                # ✅ FIX: Controlla il cache senza modificare session_state se valido
                current_time = time.time()
                cache_time = st.session_state.get(cache_time_key_fallback, 0)
                
                if cache_key_user_data_fallback not in st.session_state or (current_time - cache_time) > self.USERS_CACHE_TTL_SEC:
                    users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role=user_role)
                    st.session_state[cache_key_user_data_fallback] = users
                    st.session_state[cache_time_key_fallback] = current_time
                else:
                    users = st.session_state[cache_key_user_data_fallback]
                
                user_data = next((u for u in users if u['id'] == user_id), None)
                if not user_data:
                    st.error(f"❌ Impossibile recuperare i dati dell'utente con ID: {user_id}")
                    return
            
            if is_viewing_self:
                st.markdown(f"### 📋 Visualizzazione Contratto - Utente: {user_data['username'] if user_data else 'N/A'} (Admin)")
                st.info("ℹ️ **Modalità visualizzazione:** Come amministratore, puoi visualizzare i dettagli del contratto ma non compilarlo.")
            else:
                st.markdown(f"### 📋 Visualizzazione Contratto - Utente: {user_data['username'] if user_data else 'N/A'}")
                st.info("ℹ️ **Modalità visualizzazione:** Stai visualizzando il contratto di questo utente. Puoi verificare i dati e approvare/rifiutare dal pannello admin sopra.")
            
            # Mostra solo informazioni (non form compilabile)
            # NOTA: NON mostriamo il testo del contratto nella sezione admin, solo i pulsanti download
            st.markdown("---")
            st.markdown("#### 📄 Documenti Precompilati")
            st.warning(
                "**Non sono i PDF firmati:** qui sotto sono solo **bozze** del **Contratto unico** "
                "(testo che copre Fase 1 + Fase 2) e dell’**NDA**, con i dati anagrafici. "
                "Il PDF **firmato** compare più sotto in **Contratti firmati in archivio** o in "
                f"`{Config.contratti_firmati_user_dir(user_id)}`."
            )
            
            # Recupera dati utente completi per compilare i PDF
            user_data_completo = self._get_user_data_completo(user_id) if user_id else None
            
            # Download Contratto Co-Sviluppo PDF
            from ui.components import UIComponents
            col1, col2 = st.columns(2)
            
            with col1:
                if hasattr(UIComponents, '_genera_contratto_pdf'):
                    try:
                        contratto_pdf = UIComponents._genera_contratto_pdf(user_data_completo)
                        if contratto_pdf:
                            st.download_button(
                                label="📥 Scarica Contratto Co-Sviluppo PDF",
                                data=contratto_pdf,
                                file_name=f"ACCORDO_CO-SVILUPPO_PARTECIPAZIONE_ASSOCIATIVA_{user_data['username'] if user_data else 'utente'}.pdf",
                                mime="application/pdf",
                                width='stretch',
                                key=f"download_contratto_admin_{user_id}_precompilato",
                                type="secondary"
                            )
                    except Exception as e:
                        st.error(f"❌ Errore nella generazione del contratto: {str(e)}")
            
            with col2:
                if hasattr(UIComponents, '_genera_nda_pdf'):
                    try:
                        nda_pdf = UIComponents._genera_nda_pdf(user_data_completo)
                        if nda_pdf:
                            st.download_button(
                                label="📥 Scarica NDA PDF",
                                data=nda_pdf,
                                file_name=f"ACCORDO_NDA_{user_data['username'] if user_data else 'utente'}.pdf",
                                mime="application/pdf",
                                width='stretch',
                                key=f"download_nda_admin_{user_id}_precompilato",
                                type="secondary"
                            )
                    except Exception as e:
                        st.error(f"❌ Errore nella generazione del NDA: {str(e)}")
            
            st.markdown("---")
            st.markdown("#### 📋 Informazioni Contratto")
            
            # Mostra stato contratto
            if contratto_co_sviluppo:
                stati_colori = {
                    "In compilazione": "🟡",
                    "In attesa approvazione": "🟠",
                    "Approvato": "🟢",
                    "Rifiutato": "🔴"
                }
                icona_stato = stati_colori.get(stato_contratto, "⚪")
                st.markdown(f"**Stato:** {icona_stato} {stato_contratto}")
                
                if contratto_co_sviluppo.get('data_invio'):
                    st.markdown(f"**Data invio:** {contratto_co_sviluppo['data_invio']}")
                if contratto_co_sviluppo.get('data_approvazione'):
                    st.markdown(f"**Data approvazione:** {contratto_co_sviluppo['data_approvazione']}")
                if contratto_co_sviluppo.get('note_admin'):
                    st.markdown(f"**Note admin:** {contratto_co_sviluppo['note_admin']}")
                
                # Visualizza contratti firmati caricati
                st.markdown("---")
                nda_contratto_admin = self._pick_contratto_row(contratti_utente, "nda")
                _uname_a = user_data["username"] if user_data else "utente"
                self._render_archivio_pdf_compact(
                    subtitle="PDF registrati dal sistema",
                    caption=(
                        f"Cartella: `{Config.contratti_firmati_user_dir(user_id)}` "
                        "(colonna `file_path_firmato`). Se vuota ma in coda → manca archiviazione PDF."
                    ),
                    items=[
                        {
                            "label": "Contratto",
                            "ha_pdf": self._contratto_ha_pdf_in_db(contratto_co_sviluppo),
                            "stato": stato_contratto,
                            "data_car": (contratto_co_sviluppo or {}).get("data_caricamento_firmato"),
                            "path": (contratto_co_sviluppo or {}).get("file_path_firmato"),
                            "path_hint": (contratto_co_sviluppo or {}).get("file_path_firmato"),
                            "file_name": f"contratto_co_sviluppo_{_uname_a}.pdf",
                            "key": f"download_contratto_co_sviluppo_admin_{user_id}_firmato",
                        },
                        {
                            "label": "NDA",
                            "ha_pdf": self._contratto_ha_pdf_in_db(nda_contratto_admin),
                            "stato": (nda_contratto_admin or {}).get("stato", "Non compilato"),
                            "data_car": (nda_contratto_admin or {}).get("data_caricamento_firmato"),
                            "path": (nda_contratto_admin or {}).get("file_path_firmato"),
                            "path_hint": (nda_contratto_admin or {}).get("file_path_firmato"),
                            "file_name": f"nda_{_uname_a}.pdf",
                            "key": f"download_nda_admin_{user_id}_firmato",
                        },
                    ],
                )
                
                firma_png_adm = self._firma_schermo_png_bytes(contratto_co_sviluppo, nda_contratto_admin)
                manca_pdf_adm = (not self._contratto_ha_pdf_in_db(contratto_co_sviluppo)) or (
                    nda_contratto_admin and not self._contratto_ha_pdf_in_db(nda_contratto_admin)
                )
                if firma_png_adm and manca_pdf_adm:
                    st.markdown("---")
                    st.markdown("#### 📎 Recupero PDF da firma su schermo")
                    st.caption(
                        "Genera i PDF con la firma grafica salvata in `dati_compilati` e registrali in "
                        f"`{Config.contratti_firmati_user_dir(user_id)}`, senza upload manuale da parte dell’utente."
                    )
                    if st.button(
                        "📄 Genera e archivia PDF Contratto e/o NDA da firma su schermo",
                        key=f"btn_archivia_firma_schermo_admin_{user_id}",
                        type="primary",
                        width="stretch",
                    ):
                        ok_a, msg_a = self._archivia_pdfs_firma_schermo(
                            user_id,
                            user_data_completo,
                            contratto_co_sviluppo,
                            nda_contratto_admin,
                            firma_png_adm,
                        )
                        if ok_a:
                            self._invalida_session_cache_contratti()
                            st.success(msg_a)
                            st.rerun()
                        else:
                            st.error(msg_a)
                elif manca_pdf_adm and not firma_png_adm:
                    st.markdown("---")
                    st.caption(
                        "ℹ️ Per generare i PDF da qui serve `firma_su_schermo_png_b64` valido (PNG decodificabile) "
                        "in `dati_compilati` del contratto o dell’NDA; altrimenti va ripristinata la firma o corretto il dato a mano."
                    )
            else:
                st.info("ℹ️ Nessun contratto presente per questo utente")
            
            st.markdown("---")
            fase_utente_admin = self.auth.get_user_fase_progetto(user_id)
            st.markdown("#### 📋 Dichiarazione di collaborazione (sandbox — Fase 1)")
            if fase_utente_admin == "Fase 2":
                st.caption(
                    "Profilo **Fase 2**: la dichiarazione sandbox non è in genere richiesta; "
                    "per *Approved* servono Contratto, NDA, Nomina e Integrazione al registro."
                )
            contratti_admin_dich = self.auth.get_contratti_utente(user_id)
            dich_adm = next(
                (c for c in contratti_admin_dich if c.get('tipo_documento') == 'dichiarazione_collaboratore'),
                None,
            )
            if dich_adm and dich_adm.get('stato') == 'Approvato' and dich_adm.get('contratto_accettato'):
                dd_adm = {}
                if dich_adm.get('dati_compilati'):
                    try:
                        raw_d = dich_adm.get('dati_compilati')
                        dd_adm = json.loads(raw_d) if isinstance(raw_d, str) else (raw_d or {})
                    except Exception:
                        dd_adm = {}
                st.success("✅ Dichiarazione registrata")
                st.caption(f"Firma: **{dd_adm.get('firma_testuale', '—')}**")
            else:
                st.info(
                    "ℹ️ Dichiarazione sandbox non registrata o incompleta "
                    + ("(tipico solo per utenti in Fase 1)." if fase_utente_admin == "Fase 1" else "(per Fase 2 di solito non necessaria).")
                )
            
            # IMPORTANTE: return OBBLIGATORIO per evitare di mostrare il form di compilazione
            # Questo impedisce l'esecuzione del codice successivo che mostra "STEP 1"
            # Se vedi ancora "STEP 1", il problema è cache di Streamlit - riavvia l'app
            return  # <-- Esce dalla funzione QUI, non mostra il form di compilazione
        
        # ==========================================
        # SEZIONE COMPILAZIONE (solo per utenti NON admin)
        # Questo codice viene eseguito SOLO se solo_visualizzazione=False
        # ==========================================
        
        # Controllo di sicurezza: se siamo in modalità visualizzazione, non dovremmo mai arrivare qui
        if solo_visualizzazione:
            st.error("❌ ERRORE: Tentativo di mostrare form di compilazione in modalità visualizzazione")
            return
        
        # Recupera stato contratto dal database (per utenti normali)
        contratti_utente = self.auth.get_contratti_utente(user_id)
        user_fase_progetto = self.auth.get_user_fase_progetto(user_id)
        contratto_co_sviluppo = next((c for c in contratti_utente if c.get('tipo_documento') == 'contratto_co_sviluppo'), None)
        nda_contratto = next((c for c in contratti_utente if c.get('tipo_documento') == 'nda'), None)
        stato_contratto = contratto_co_sviluppo.get('stato', 'Non compilato') if contratto_co_sviluppo else "Non compilato"
        
        # Recupera dati compilati se disponibili (per usare nel PDF)
        dati_compilati_per_pdf = {}
        if contratto_co_sviluppo and contratto_co_sviluppo.get('dati_compilati'):
            import json
            try:
                if isinstance(contratto_co_sviluppo.get('dati_compilati'), str):
                    dati_compilati_per_pdf = json.loads(contratto_co_sviluppo.get('dati_compilati'))
                else:
                    dati_compilati_per_pdf = contratto_co_sviluppo.get('dati_compilati', {})
            except:
                dati_compilati_per_pdf = {}
        
        PaginaGestioneUtenti._profilo_styles()
        _fase_caption = (
            "Il tuo account è in **Fase 2** (ricerca): oltre a Contratto e NDA completa Nomina e gli altri adempimenti richiesti."
            if user_fase_progetto == "Fase 2"
            else "Il tuo account è in **Fase 1** (sandbox): Contratto e NDA restano gli stessi; in più serve la dichiarazione di collaborazione."
        )
        st.markdown(
            """
            <div class="anet-doc-intro">
              <p class="t">Contratti aNETomy</p>
              <p class="s">Contratto di partecipazione e NDA sono <strong>unici</strong>: un solo testo che disciplina Fase&nbsp;1 (demo) e Fase&nbsp;2 (ricerca). Non esistono due versioni da firmare. I PDF usano i dati del profilo.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.caption(_fase_caption)
        
        # Recupera dati utente completi per generare PDF
        user_data_completo = self._get_user_data_completo(user_id) if user_id else None
        
        # Preview Dati per Compilazione Documenti
        self._render_preview_dati_compilazione_documenti(
            user_id, user_data_completo, user_role, context=context, key_suffix="contratti"
        )
        
        PaginaGestioneUtenti._profilo_styles()
        with st.container(border=True):
            st.markdown(
                """
                <div class="anet-doc-preview-head">
                  <p class="t">Lettura documenti</p>
                  <p class="s">Contratto unico (Fase 1 + Fase 2) e NDA — apri, leggi, poi accetta sotto</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            try:
                from core.contratti_fase1_html_document import (
                    get_contratto_co_sviluppo_html_document,
                    get_nda_fase1_html_document,
                )
                from ui.components import UIComponents

                _ud = user_data_completo if user_data_completo else user_data
                with st.expander("Contratto di partecipazione", expanded=False):
                    _html_c = get_contratto_co_sviluppo_html_document(
                        _ud, dati_compilati_per_pdf if dati_compilati_per_pdf else None
                    )
                    st.components.v1.html(_html_c, height=280, scrolling=True)
                    st.caption("Fine lettura — download facoltativo")
                    if hasattr(UIComponents, "_genera_contratto_pdf"):
                        try:
                            contratto_pdf = UIComponents._genera_contratto_pdf(
                                user_data=_ud,
                                dati_compilati=dati_compilati_per_pdf if dati_compilati_per_pdf else None,
                            )
                            if contratto_pdf:
                                st.download_button(
                                    label="Scarica PDF Contratto",
                                    data=contratto_pdf,
                                    file_name="ACCORDO_CO-SVILUPPO_PARTECIPAZIONE_ASSOCIATIVA.pdf",
                                    mime="application/pdf",
                                    key=f"download_contratto_{user_id}",
                                    width="stretch",
                                    type="secondary",
                                )
                        except Exception as e:
                            st.error(f"Errore PDF Contratto: {e}")
                            from ui.debug_ui import log_and_maybe_show_traceback
                            log_and_maybe_show_traceback(context="ui")
                with st.expander("NDA (Accordo di Riservatezza)", expanded=False):
                    _html_n = get_nda_fase1_html_document(_ud)
                    st.components.v1.html(_html_n, height=280, scrolling=True)
                    st.caption("Fine lettura — download facoltativo")
                    if hasattr(UIComponents, "_genera_nda_pdf"):
                        try:
                            nda_pdf = UIComponents._genera_nda_pdf(user_data_completo)
                            if nda_pdf:
                                st.download_button(
                                    label="Scarica PDF NDA",
                                    data=nda_pdf,
                                    file_name="ACCORDO_NDA_aNETomy_ClinicAI.pdf",
                                    mime="application/pdf",
                                    key=f"download_nda_{user_id}",
                                    width="stretch",
                                    type="secondary",
                                )
                        except Exception as e:
                            st.error(f"Errore PDF NDA: {e}")
                            from ui.debug_ui import log_and_maybe_show_traceback
                            log_and_maybe_show_traceback(context="ui")
            except Exception as e:
                st.warning(f"Lettura HTML non disponibile: {e}")

        # Presa visione + accettazione subito dopo la lettura
        contratto_accettato = (
            contratto_co_sviluppo.get("contratto_accettato", False) if contratto_co_sviluppo else False
        )
        nda_accettato = nda_contratto.get("contratto_accettato", False) if nda_contratto else False
        entrambi_accettati = bool(contratto_accettato and nda_accettato)

        with st.container(border=True):
            st.markdown(
                """
                <div class="anet-doc-preview-head">
                  <p class="t">✅ Presa visione e accettazione</p>
                  <p class="s">Un solo flag per Contratto e NDA — poi firma sotto</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if entrambi_accettati:
                _d_acc_c = (contratto_co_sviluppo or {}).get("data_accettazione") or ""
                _d_acc_n = (nda_contratto or {}).get("data_accettazione") or ""
                st.success("Presa visione e accettazione già registrate per Contratto e NDA.")
                if _d_acc_c or _d_acc_n:
                    st.caption(
                        f"Contratto: {_d_acc_c or '—'} · NDA: {_d_acc_n or '—'}"
                    )

            with st.form(key=f"form_accettazione_contratti_{user_id}_{user_role}_{context}"):
                presa_visione_accetto = st.checkbox(
                    "Dichiaro di aver preso visione del Contratto di partecipazione e dell’NDA "
                    "e di accettarli integralmente (un solo accordo: Fase 1 e Fase 2).",
                    value=entrambi_accettati,
                    key=f"presa_visione_accetto_{user_id}_{context}",
                    help="Spuntando questa casella registri lettura e accettazione di entrambi i documenti.",
                )
                salva_accettazione = st.form_submit_button(
                    "Salva presa visione e accettazione",
                    width="stretch",
                    type="primary",
                )
                if salva_accettazione:
                    try:
                        if presa_visione_accetto:
                            self.auth.salva_contratto(
                                user_id=user_id,
                                tipo_documento="contratto_co_sviluppo",
                                contratto_letto=True,
                                contratto_accettato=True,
                            )
                            self.auth.salva_contratto(
                                user_id=user_id,
                                tipo_documento="nda",
                                contratto_letto=True,
                                contratto_accettato=True,
                            )
                            st.success("Presa visione e accettazione salvate.")
                            st.rerun()
                        else:
                            if contratto_accettato:
                                self.auth.salva_contratto(
                                    user_id=user_id,
                                    tipo_documento="contratto_co_sviluppo",
                                    contratto_accettato=False,
                                )
                            if nda_accettato:
                                self.auth.salva_contratto(
                                    user_id=user_id,
                                    tipo_documento="nda",
                                    contratto_accettato=False,
                                )
                            if contratto_accettato or nda_accettato:
                                st.info("Accettazione rimossa.")
                                st.rerun()
                            else:
                                st.warning("Spunta il flag per registrare presa visione e accettazione.")
                    except Exception as e:
                        st.error(f"Errore nel salvataggio dell'accettazione: {str(e)}")
                        from ui.debug_ui import log_and_maybe_show_traceback
                        log_and_maybe_show_traceback(context="ui")

        # --- Dichiarazione collaborazione sandbox (Fase 1); in Fase 2 di solito non richiesta ---
        user_fase_contr = user_fase_progetto
        if user_fase_contr == "Fase 1":
            with st.container(border=True):
                self._profilo_block_title("Dichiarazione di collaborazione (Fase 1)")
                st.caption(
                    "Solo adempimento sandbox Fase 1 (non è un secondo contratto). "
                    "Contratto e NDA restano i documenti unici firmati sotto."
                )
                dich_doc = next(
                    (
                        c
                        for c in contratti_utente
                        if c.get("tipo_documento") == "dichiarazione_collaboratore"
                    ),
                    None,
                )
                dich_ok = bool(
                    dich_doc
                    and dich_doc.get("stato") == "Approvato"
                    and dich_doc.get("contratto_accettato")
                )
                dati_dich = {}
                if dich_doc and dich_doc.get("dati_compilati"):
                    try:
                        raw = dich_doc.get("dati_compilati")
                        dati_dich = json.loads(raw) if isinstance(raw, str) else (raw or {})
                    except Exception:
                        dati_dich = {}
                ud_prev = user_data_completo if user_data_completo else (user_data or {})
                default_firma = (dati_dich.get("firma_testuale") or "").strip() or (
                    f"{ud_prev.get('nome', '') or ''} {ud_prev.get('cognome', '') or ''}".strip()
                )
                if dich_ok:
                    st.success("Dichiarazione registrata")
                    st.caption(f"Firma: **{dati_dich.get('firma_testuale', '—')}**")
                else:
                    with st.form(key=f"form_dichiarazione_collab_{user_id}_{user_role}_{context}"):
                        ho_letto = st.checkbox(
                            "Dichiaro di collaborare al progetto aNETomy nella Fase 1 (sandbox / dati sintetici), "
                            "nel rispetto del protocollo di ricerca.",
                            value=False,
                            key=f"dich_accetto_{user_id}_{context}",
                        )
                        firma_txt = st.text_input(
                            "Firma (nome e cognome in stampatello o leggibile)",
                            value=default_firma,
                            key=f"dich_firma_{user_id}_{context}",
                        )
                        submitted = st.form_submit_button("Registra dichiarazione", type="primary")
                        if submitted:
                            if not ho_letto:
                                st.error("Devi confermare la dichiarazione.")
                            elif not (firma_txt and firma_txt.strip()):
                                st.error("Inserisci nome e cognome per la firma.")
                            else:
                                self.auth.salva_contratto(
                                    user_id=user_id,
                                    tipo_documento="dichiarazione_collaboratore",
                                    dati_compilati={"firma_testuale": firma_txt.strip()},
                                    stato="Approvato",
                                    contratto_letto=True,
                                    contratto_accettato=True,
                                )
                                self._invalida_cache_utenti(
                                    user_role, st.session_state.user.get("user_id")
                                )
                                st.success("Dichiarazione salvata.")
                                st.rerun()
        elif user_fase_contr == "Fase 2":
            st.caption(
                "In **Fase 2** non serve la dichiarazione sandbox: l’adesione è già nel Contratto e nell’NDA."
            )

        # Firma (dopo presa visione / accettazione)
        with st.container(border=True):
            st.markdown(
                """
                <div class="anet-doc-preview-head">
                  <p class="t">✍️ Firma su schermo</p>
                  <p class="s">Una firma per Contratto e NDA (master in database, riusabile con consenso)</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            contratti_utente_aggiornati = self.auth.get_contratti_utente(user_id)
            contratto_co_sviluppo_agg = self._pick_contratto_row(
                contratti_utente_aggiornati, "contratto_co_sviluppo"
            )
            nda_contratto_agg = self._pick_contratto_row(contratti_utente_aggiornati, "nda")
            contratto_accettato_agg = (
                contratto_co_sviluppo_agg.get("contratto_accettato", False)
                if contratto_co_sviluppo_agg
                else False
            )
            nda_accettato_agg = (
                nda_contratto_agg.get("contratto_accettato", False) if nda_contratto_agg else False
            )

            if not contratto_accettato_agg or not nda_accettato_agg:
                st.caption(
                    "Completa **Presa visione e accettazione** sopra: poi compare qui il riquadro firma "
                    "(vale per entrambi i PDF)."
                )
            elif not user_data_completo:
                st.warning("Completa i dati del profilo per generare i PDF con la firma su schermo.")
            else:
                manca_self = (
                    (contratto_co_sviluppo_agg and not self._contratto_ha_pdf_in_db(contratto_co_sviluppo_agg))
                    or (nda_contratto_agg and not self._contratto_ha_pdf_in_db(nda_contratto_agg))
                )
                entrambi_pdf = (
                    contratto_co_sviluppo_agg
                    and nda_contratto_agg
                    and self._contratto_ha_pdf_in_db(contratto_co_sviluppo_agg)
                    and self._contratto_ha_pdf_in_db(nda_contratto_agg)
                )
                if entrambi_pdf:
                    st.success(
                        "Contratto e NDA già archiviati come PDF. Puoi scaricarli nella sezione sotto."
                    )
                elif manca_self:
                    st.caption(
                        "Una firma vale per **Contratto e NDA**. Se hai già una firma sul profilo, "
                        "puoi riusarla con consenso esplicito; altrimenti disegni una volta e viene registrata nel database."
                    )

                    def _on_firma_contratti(firma_png, firma_testuale):
                        firma_b64 = base64.b64encode(firma_png).decode("ascii")
                        iso = datetime.now().isoformat()
                        pl = {
                            "firma_su_schermo_png_b64": firma_b64,
                            "firma_su_schermo_data_iso": iso,
                            "firma_testuale": firma_testuale,
                            "firma_master_consenso": True,
                        }
                        ok_m1 = self.auth.merge_dati_compilati_contratto(
                            user_id, "contratto_co_sviluppo", pl
                        )
                        ok_m2 = self.auth.merge_dati_compilati_contratto(user_id, "nda", pl)
                        if not ok_m1 or not ok_m2:
                            return (
                                False,
                                "Impossibile salvare la firma: verifica di aver salvato "
                                "l’accettazione di entrambi i contratti.",
                            )
                        return self._archivia_pdfs_firma_schermo(
                            user_id,
                            user_data_completo,
                            contratto_co_sviluppo_agg,
                            nda_contratto_agg,
                            firma_png,
                            firma_testuale,
                        )

                    self._render_firma_master_o_canvas(
                        user_id=user_id,
                        user_data=user_data_completo,
                        key_prefix=f"contr_firma_{user_id}_{context}",
                        documento_etichetta="il Contratto di partecipazione e l’NDA",
                        conferma_label="Conferma e salva PDF Contratto + NDA",
                        on_success=_on_firma_contratti,
                        contratto_row=contratto_co_sviluppo_agg,
                        nda_row=nda_contratto_agg,
                    )
                    # Rigenera da firma già in documenti (legacy) se master/PDF mancanti
                    firma_png_self = self._firma_schermo_png_bytes(
                        contratto_co_sviluppo_agg, nda_contratto_agg
                    )
                    if firma_png_self and manca_self:
                        st.caption(
                            "Se la firma è nei documenti ma i PDF mancano, puoi rigenerarli."
                        )
                        if st.button(
                            "Rigenera PDF da firma già nei documenti",
                            key=f"btn_archivia_firma_self_{user_id}_{context}",
                            type="secondary",
                            width="stretch",
                        ):
                            self.auth.salva_firma_master_utente(
                                user_id,
                                firma_png_self,
                                (
                                    self._dati_compilati_as_dict(contratto_co_sviluppo_agg).get(
                                        "firma_testuale"
                                    )
                                    or self._dati_compilati_as_dict(nda_contratto_agg).get(
                                        "firma_testuale"
                                    )
                                    or ""
                                ),
                            )
                            ok_s, msg_s = self._archivia_pdfs_firma_schermo(
                                user_id,
                                user_data_completo,
                                contratto_co_sviluppo_agg,
                                nda_contratto_agg,
                                firma_png_self,
                            )
                            if ok_s:
                                self._invalida_session_cache_contratti()
                                st.success(msg_s)
                                st.rerun()
                            else:
                                st.error(msg_s)
        
        st.markdown("---")
        contratti_utente_visualizza = self.auth.get_contratti_utente(user_id)
        contratto_co_sviluppo_vis = self._pick_contratto_row(
            contratti_utente_visualizza, "contratto_co_sviluppo"
        )
        nda_contratto_vis = self._pick_contratto_row(contratti_utente_visualizza, "nda")
        _uname = (user_data or {}).get("username", "utente") if user_data else "utente"
        self._render_archivio_pdf_compact(
            subtitle="Contratto + NDA unici (Fase 1 e Fase 2) · registrati dal sistema",
            items=[
                {
                    "label": "Contratto",
                    "ha_pdf": self._contratto_ha_pdf_in_db(contratto_co_sviluppo_vis),
                    "stato": (contratto_co_sviluppo_vis or {}).get("stato", "Non compilato"),
                    "data_car": (contratto_co_sviluppo_vis or {}).get("data_caricamento_firmato"),
                    "path": (contratto_co_sviluppo_vis or {}).get("file_path_firmato"),
                    "file_name": f"contratto_co_sviluppo_{_uname}.pdf",
                    "key": f"download_contratto_co_sviluppo_firmato_{user_id}",
                    "empty_hint": "Firma e archivia sopra per generare il PDF",
                },
                {
                    "label": "NDA",
                    "ha_pdf": self._contratto_ha_pdf_in_db(nda_contratto_vis),
                    "stato": (nda_contratto_vis or {}).get("stato", "Non compilato"),
                    "data_car": (nda_contratto_vis or {}).get("data_caricamento_firmato"),
                    "path": (nda_contratto_vis or {}).get("file_path_firmato"),
                    "file_name": f"nda_{_uname}.pdf",
                    "key": f"download_nda_firmato_{user_id}",
                    "empty_hint": "Firma e archivia sopra per generare il PDF",
                },
            ],
        )

        if stato_contratto != "Non compilato":
            st.caption(f"Stato contratto: **{stato_contratto}**")
    
    def _mostra_pannello_admin_contratti(self):
        """
        Pannello admin per gestire le richieste di contratto in attesa.
        
        SISTEMA INTERNO DI GESTIONE:
        Il contratto NON viene inviato via email o mezzi esterni, ma viene gestito
        completamente all'interno del sistema attraverso:
        
        1. Database SQLite: tabella 'contratti' con tutti i dati
           - user_id, stato, dati_compilati (JSON), contratto_letto, contratto_accettato
           - data_lettura, data_accettazione, data_invio, file_path_firmato
           - data_approvazione, data_rifiuto, note_admin
        
        2. Filesystem locale: PDF firmato sotto la root del progetto in
           contratti_firmati/user_<id>/ (path assoluto in DB; vedi Config.contratti_firmati_user_dir).
        
        3. Notifiche interne: Badge nella sidebar admin quando ci sono contratti in attesa
        
        L'admin accede qui automaticamente quando un utente invia un contratto.
        Il sistema è completamente interno, senza dipendenze esterne.
        """
        
        opzioni_filtro = [
            "Tutti",
            "In attesa approvazione",
            "Approvato",
            "Rifiutato",
            "In compilazione",
            "Non compilato",
        ]
        f1, f2 = st.columns([1, 2])
        with f1:
            filtro_stato = st.selectbox(
                "Mostra richieste",
                opzioni_filtro,
                index=1,
                key="filtro_stato_contratti_admin",
                help="Predefinito: solo ciò che richiede un’azione. Allarga con «Tutti» se serve.",
            )
        with f2:
            st.caption(
                "Ogni utente è in un **pannello espandibile**: apri solo chi ti interessa per ridurre lo scroll."
            )
        
        # Recupera tutti gli utenti con i loro contratti (con cache)
        current_user_id = st.session_state.user.get('user_id')
        cache_key_admin_contratti = f'users_admin_contratti_{current_user_id}'
        cache_time_key_admin = f'{cache_key_admin_contratti}_time'
        
        if cache_key_admin_contratti not in st.session_state or time.time() - st.session_state.get(cache_time_key_admin, 0) > self.USERS_CACHE_TTL_SEC:
            users = self.auth.get_all_users(current_user_id=current_user_id, current_user_role='admin')
            st.session_state[cache_key_admin_contratti] = users
            st.session_state[cache_time_key_admin] = time.time()
        else:
            users = st.session_state[cache_key_admin_contratti]
        
        # Costruisci lista con stati contratti
        # ✅ Cache per contratti utente per evitare query ripetute nel loop
        richieste_contratti = []
        for user in users:
            user_id = user['id']
            cache_key_contratti = f'contratti_utente_{user_id}'
            cache_time_key_contratti = f'{cache_key_contratti}_time'
            
            if cache_key_contratti not in st.session_state or time.time() - st.session_state.get(cache_time_key_contratti, 0) > self.CONTRATTI_CACHE_TTL_SEC:
                contratti_utente = self.auth.get_contratti_utente(user_id)
                st.session_state[cache_key_contratti] = contratti_utente
                st.session_state[cache_time_key_contratti] = time.time()
            else:
                contratti_utente = st.session_state[cache_key_contratti]
            
            # Stesso tipo può avere più righe (bozze): prendi quella con PDF o id più alto
            contratto_co_sviluppo = self._pick_contratto_row(contratti_utente, 'contratto_co_sviluppo')
            nda = self._pick_contratto_row(contratti_utente, 'nda')
            nomina = self._pick_contratto_row(contratti_utente, 'nomina_responsabile')
            integrazione = self._pick_contratto_row(contratti_utente, 'integrazione_registro')
            
            # Aggiungi alla lista se ha almeno un contratto o se vogliamo mostrare tutti
            stato_contratto = contratto_co_sviluppo.get('stato', 'Non compilato') if contratto_co_sviluppo else 'Non compilato'
            stato_nda = nda.get('stato', 'Non compilato') if nda else 'Non compilato'
            stato_nomina = nomina.get('stato', 'Non compilato') if nomina else 'Non compilato'
            stato_integrazione = integrazione.get('stato', 'Non compilato') if integrazione else 'Non compilato'
            
            # Determina lo stato principale: se almeno un contratto è in attesa, mostra l'utente
            # Priorità: Contratto Co-Sviluppo > NDA > Nomina > Integrazione
            stato_principale = stato_contratto
            if stato_contratto != 'In attesa approvazione' and stato_nda == 'In attesa approvazione':
                stato_principale = stato_nda
            elif (
                stato_contratto != 'In attesa approvazione'
                and stato_nda != 'In attesa approvazione'
                and stato_nomina == 'In attesa approvazione'
            ):
                stato_principale = stato_nomina
            elif (
                stato_contratto != 'In attesa approvazione'
                and stato_nda != 'In attesa approvazione'
                and stato_nomina != 'In attesa approvazione'
                and stato_integrazione == 'In attesa approvazione'
            ):
                stato_principale = stato_integrazione
            
            richieste_contratti.append({
                'user_id': user_id,
                'username': user.get('username', 'N/A'),
                'email': user.get('email', 'N/A'),
                'nome': user.get('nome', ''),
                'cognome': user.get('cognome', ''),
                'stato': stato_principale,  # Usa lo stato principale (almeno un contratto in attesa)
                'stato_contratto_originale': stato_contratto,  # Mantieni anche lo stato originale per riferimento
                'stato_nda': stato_nda,
                'stato_nomina': stato_nomina,
                'stato_integrazione': stato_integrazione,
                'contratto_letto': contratto_co_sviluppo.get('contratto_letto', False) if contratto_co_sviluppo else False,
                'contratto_accettato': contratto_co_sviluppo.get('contratto_accettato', False) if contratto_co_sviluppo else False,
                'data_lettura': contratto_co_sviluppo.get('data_lettura', None) if contratto_co_sviluppo else None,
                'data_accettazione': contratto_co_sviluppo.get('data_accettazione', None) if contratto_co_sviluppo else None,
                'data_invio': contratto_co_sviluppo.get('data_invio', None) if contratto_co_sviluppo else None,
                'file_path': contratto_co_sviluppo.get('file_path_firmato', None) if contratto_co_sviluppo else None,
                'file_path_nda': nda.get('file_path_firmato', None) if nda else None,
                'file_path_nomina': nomina.get('file_path_firmato', None) if nomina else None,
                'file_path_integrazione': integrazione.get('file_path_firmato', None) if integrazione else None,
                'data_caricamento_firmato': contratto_co_sviluppo.get('data_caricamento_firmato') if contratto_co_sviluppo else None,
                'data_caricamento_nda': nda.get('data_caricamento_firmato') if nda else None,
                'data_caricamento_nomina': nomina.get('data_caricamento_firmato') if nomina else None,
                'data_caricamento_integrazione': integrazione.get('data_caricamento_firmato') if integrazione else None,
                'note_admin': contratto_co_sviluppo.get('note_admin', '') if contratto_co_sviluppo else '',
                'dati_compilati': contratto_co_sviluppo.get('dati_compilati', {}) if contratto_co_sviluppo else {},
                'data_approvazione': contratto_co_sviluppo.get('data_approvazione', None) if contratto_co_sviluppo else None,
                'data_approvazione_nda': nda.get('data_approvazione', None) if nda else None,
                'data_approvazione_preliminare': contratto_co_sviluppo.get('data_approvazione_preliminare', None) if contratto_co_sviluppo else None,
                'pec_ricevuta': contratto_co_sviluppo.get('pec_ricevuta', False) if contratto_co_sviluppo else False,
                'cartaceo_ricevuto': contratto_co_sviluppo.get('cartaceo_ricevuto', False) if contratto_co_sviluppo else False,
                'data_rifiuto': contratto_co_sviluppo.get('data_rifiuto', None) if contratto_co_sviluppo else None,
            })
        
        if not richieste_contratti:
            st.info("ℹ️ Nessun utente trovato")
            return
        
        # Applica filtro
        if filtro_stato != "Tutti":
            # Per "In attesa approvazione", mostra tutti gli utenti che hanno ALMENO UN contratto in attesa
            # (stato sulla riga «effettiva» per tipo, vedi _pick_contratto_row). get_contratti_pending() conta
            # le versioni correnti (MAX id per user+tipo) in attesa — stesso spirito, non le sole bozze vecchie.
            if filtro_stato == "In attesa approvazione":
                richieste_contratti = [
                    r for r in richieste_contratti
                    if (
                        self._doc_in_coda_approvazione_admin(
                            r.get("stato_contratto_originale"),
                            r.get("file_path"),
                            r.get("data_approvazione"),
                        )
                        or self._doc_in_coda_approvazione_admin(
                            r.get("stato_nda"),
                            r.get("file_path_nda"),
                            r.get("data_approvazione_nda"),
                        )
                        or r.get("stato_nomina") == "In attesa approvazione"
                        or r.get("stato_integrazione") == "In attesa approvazione"
                    )
                ]
            else:
                richieste_contratti = [r for r in richieste_contratti if r.get('stato') == filtro_stato]
        
        if not richieste_contratti:
            st.info(f"ℹ️ Nessuna richiesta con stato '{filtro_stato}'")
            return
        
        stati_badge = {
            "Non compilato": ("⚪", "Non compilato"),
            "In compilazione": ("🟡", "In compilazione"),
            "In attesa approvazione": ("🟠", "In attesa"),
            "Approvato": ("🟢", "Approvato"),
            "Rifiutato": ("🔴", "Rifiutato"),
        }

        for richiesta in richieste_contratti:
            nome_completo = f"{richiesta.get('nome', '')} {richiesta.get('cognome', '')}".strip()
            if not nome_completo:
                nome_completo = richiesta.get("username", "N/A")
            s_c = richiesta.get("stato_contratto_originale") or richiesta.get("stato", "Non compilato")
            s_nda = richiesta.get("stato_nda", "Non compilato")
            s_nom = richiesta.get("stato_nomina", "Non compilato")
            s_int = richiesta.get("stato_integrazione", "Non compilato")
            c0, n0 = stati_badge.get(s_c, ("⚪", s_c))
            c1, n1 = stati_badge.get(s_nda, ("⚪", s_nda))
            c2, n2 = stati_badge.get(s_nom, ("⚪", s_nom))
            c3, n3 = stati_badge.get(s_int, ("⚪", s_int))
            exp_title = (
                f"{nome_completo} · Contratto {c0} {n0} · NDA {c1} {n1} · Nomina {c2} {n2} · Integr. {c3} {n3}"
            )
            with st.expander(exp_title, expanded=False):
                st.caption(f"📧 {richiesta.get('email', 'N/A')} · @{richiesta.get('username', '')}")

                col_info1, col_info2 = st.columns(2)

                with col_info1:
                    st.markdown("**📋 Lettura e accettazione**")
                    
                    # Stato lettura e accettazione
                    contratto_letto = richiesta.get("contratto_letto", False)
                    contratto_accettato = richiesta.get("contratto_accettato", False)
                    s_contr_ok = (
                        richiesta.get("stato_contratto_originale") == "Approvato"
                    )
                    gap_db = s_contr_ok and (
                        not contratto_letto or not contratto_accettato
                    )

                    if gap_db:
                        st.error(
                            "⚠️ **Disallineamento:** il contratto risulta **Approvato** in piattaforma "
                            "(firma / flusso completato), ma **lettura** e/o **accettazione** non sono "
                            "registrate nel database. Può dipendere da dati legacy o percorsi misti. "
                            "Dopo **verifica documentale**, puoi allineare i flag senza cambiare lo stato Approvato."
                        )
                        if st.button(
                            "🔧 Allinea lettura e accettazione nel DB (Contratto + NDA se già Approvati)",
                            key=f"allinea_lettura_acc_{richiesta['user_id']}",
                            help="Imposta lette/accettate le righe contratto_co_sviluppo e nda in stato Approvato.",
                        ):
                            if self.auth.admin_allinea_lettura_accettazione_fase1(
                                richiesta["user_id"]
                            ):
                                st.success("Database aggiornato.")
                                self._invalida_cache_utenti(
                                    "admin", current_user_id
                                )
                                self._invalida_session_cache_contratti()
                                uid = richiesta["user_id"]
                                for k in (
                                    f"contratti_utente_{uid}",
                                    f"contratti_utente_{uid}_time",
                                    f"users_admin_contratti_{current_user_id}",
                                    f"users_admin_contratti_{current_user_id}_time",
                                ):
                                    st.session_state.pop(k, None)
                                st.rerun()
                            else:
                                st.caption(
                                    "Nessuna riga modificata (flag già presenti o documenti non Approvati)."
                                )

                    if contratto_letto:
                        data_lettura = richiesta.get("data_lettura", "N/A")
                        st.success(
                            f"✅ **Contratto letto** - Data: {data_lettura}"
                        )
                    elif not gap_db:
                        st.warning(
                            "⚠️ **Contratto non ancora letto** dall'utente"
                        )

                    if contratto_accettato:
                        data_accettazione = richiesta.get(
                            "data_accettazione", "N/A"
                        )
                        st.success(
                            f"✅ **Contratto accettato** - Data: {data_accettazione}"
                        )
                    elif contratto_letto and not gap_db:
                        st.error(
                            "❌ **Contratto letto ma non ancora accettato**"
                        )
                    elif not contratto_letto and not gap_db:
                        st.info("ℹ️ **In attesa di lettura**")
                    
                    st.markdown("---")
                    st.markdown("#### 📅 Date Principali")
                    
                    if richiesta.get('data_invio'):
                        st.caption(f"📤 **Inviato il:** {richiesta['data_invio']}")
                    
                    if richiesta.get('data_approvazione'):
                        st.caption(f"✅ **Approvato il:** {richiesta['data_approvazione']}")
                    
                    if richiesta.get('data_rifiuto'):
                        st.caption(f"❌ **Rifiutato il:** {richiesta['data_rifiuto']}")
                
                with col_info2:
                    st.markdown("**📎 Tracciamento opzionale (PEC / cartaceo)**")
                    st.caption(
                        "L’accesso si basa su **firma su schermo** e **approvazione admin**. "
                        "PEC e cartaceo sono solo **note di archivio** se la struttura li raccoglie comunque."
                    )
                    if richiesta.get('data_approvazione_preliminare'):
                        st.caption(f"📅 **Prima approvazione contratto (audit):** {richiesta['data_approvazione_preliminare']}")
                    
                    if richiesta.get('stato') == "Approvato":
                        st.markdown("---")
                        st.markdown("#### 📄 Ricezione PEC o cartaceo (facoltativo)")
                        
                        pec_ricevuta = richiesta.get('pec_ricevuta', False)
                        cartaceo_ricevuto = richiesta.get('cartaceo_ricevuto', False)
                        
                        col_pec, col_cart = st.columns(2)
                        with col_pec:
                            pec_check = st.checkbox(
                                "✅ PEC Ricevuta",
                                value=pec_ricevuta,
                                key=f"pec_ricevuta_{richiesta['user_id']}",
                                help="Opzionale: segna se hai ricevuto una PEC (non vincola lo sblocco).",
                            )
                        with col_cart:
                            cart_check = st.checkbox(
                                "✅ Cartaceo Ricevuto",
                                value=cartaceo_ricevuto,
                                key=f"cartaceo_ricevuto_{richiesta['user_id']}",
                                help="Opzionale: segna se hai ricevuto una copia cartacea (non vincola lo sblocco).",
                            )
                        
                        if pec_check != pec_ricevuta or cart_check != cartaceo_ricevuto:
                            if st.button("💾 Salva", key=f"salva_doc_originale_{richiesta['user_id']}"):
                                success = self.auth.aggiorna_ricevuta_documento(
                                    user_id=richiesta['user_id'],
                                    tipo_documento='contratto_co_sviluppo',
                                    pec_ricevuta=pec_check,
                                    cartaceo_ricevuto=cart_check
                                )
                                if success:
                                    st.success("✅ Flag documento originale aggiornati!")
                                    st.rerun()
                                else:
                                    st.error("❌ Errore nel salvataggio")
                
                # Download contratti firmati (path assoluto o relativo alla cartella progetto)
                file_path_contratto = richiesta.get('file_path')
                file_path_nda = richiesta.get('file_path_nda')
                resolved_c = self._resolve_contract_file_path(file_path_contratto) if file_path_contratto else None
                resolved_nda = self._resolve_contract_file_path(file_path_nda) if file_path_nda else None
                ok_c = resolved_c and os.path.isfile(resolved_c)
                ok_nda = resolved_nda and os.path.isfile(resolved_nda)
                if richiesta.get('data_caricamento_firmato'):
                    st.caption(f"📎 Contratto caricato in piattaforma il: {richiesta.get('data_caricamento_firmato')}")
                if richiesta.get('data_caricamento_nda'):
                    st.caption(f"📎 NDA caricato in piattaforma il: {richiesta.get('data_caricamento_nda')}")
                if ok_c or ok_nda:
                    st.markdown("---")
                    _items_coda = []
                    if ok_c or file_path_contratto:
                        _items_coda.append(
                            {
                                "label": "Contratto",
                                "ha_pdf": bool(ok_c or file_path_contratto),
                                "stato": richiesta.get("stato_contratto_originale")
                                or richiesta.get("stato")
                                or "Non compilato",
                                "data_car": richiesta.get("data_caricamento_firmato"),
                                "path": file_path_contratto,
                                "file_name": f"contratto_co_sviluppo_{richiesta['username']}.pdf",
                                "key": f"download_admin_contratto_{richiesta['user_id']}",
                            }
                        )
                    if ok_nda or file_path_nda:
                        _items_coda.append(
                            {
                                "label": "NDA",
                                "ha_pdf": bool(ok_nda or file_path_nda),
                                "stato": richiesta.get("stato_nda") or "Non compilato",
                                "data_car": richiesta.get("data_caricamento_nda"),
                                "path": file_path_nda,
                                "file_name": f"nda_{richiesta['username']}.pdf",
                                "key": f"download_admin_nda_{richiesta['user_id']}",
                            }
                        )
                    self._render_archivio_pdf_compact(
                        subtitle="PDF in coda di approvazione",
                        items=_items_coda,
                    )
                elif file_path_contratto or file_path_nda:
                    st.warning(
                        "⚠️ Nel database risulta un percorso per il/i PDF firmato/i, ma il file non è stato trovato "
                        f"sul computer (cartella progetto o percorsi assoluti). "
                        f"Contratto: `{file_path_contratto or '—'}` · NDA: `{file_path_nda or '—'}`"
                    )
                
                # Azioni admin: in attesa approvazione o disallineati (PDF/approvazione passata ma «In compilazione»).
                contratto_in_attesa = self._doc_in_coda_approvazione_admin(
                    richiesta.get("stato_contratto_originale"),
                    richiesta.get("file_path"),
                    richiesta.get("data_approvazione"),
                )
                nda_in_attesa = self._doc_in_coda_approvazione_admin(
                    richiesta.get("stato_nda"),
                    richiesta.get("file_path_nda"),
                    richiesta.get("data_approvazione_nda"),
                )
                contratto_disall = self._doc_disallineato_in_compilazione(
                    richiesta.get("stato_contratto_originale"),
                    richiesta.get("file_path"),
                    richiesta.get("data_approvazione"),
                )
                nda_disall = self._doc_disallineato_in_compilazione(
                    richiesta.get("stato_nda"),
                    richiesta.get("file_path_nda"),
                    richiesta.get("data_approvazione_nda"),
                )
                contratto_rifiutato = richiesta.get('stato_contratto_originale') == "Rifiutato"
                nda_rifiutato = richiesta.get('stato_nda') == "Rifiutato"

                uid_coda = richiesta["user_id"]

                def _refresh_dopo_rifirma_contratti_coda():
                    self._invalida_cache_utenti("admin", current_user_id)
                    self._invalida_session_cache_contratti()
                    for k in (
                        f"contratti_utente_{uid_coda}",
                        f"contratti_utente_{uid_coda}_time",
                        f"users_admin_contratti_{current_user_id}",
                        f"users_admin_contratti_{current_user_id}_time",
                    ):
                        st.session_state.pop(k, None)
                    time.sleep(0.15)
                    st.rerun()

                if contratto_in_attesa or nda_in_attesa:
                    st.markdown("**⚙️ Approva o rifiuta**")
                    if contratto_disall or nda_disall:
                        st.warning(
                            "**Disallineamento rilevato:** uno o più documenti risultano «In compilazione» ma hanno "
                            "PDF in archivio o una data di approvazione precedente. Usa **Approva** per ripristinare "
                            "lo stato corretto e sbloccare l’accesso utente."
                        )
                    if contratto_in_attesa and nda_in_attesa:
                        if contratto_disall or nda_disall:
                            st.caption("Da ripristinare: Contratto co-sviluppo e NDA.")
                        else:
                            st.caption("In attesa: Contratto co-sviluppo e NDA.")
                    elif contratto_in_attesa:
                        st.caption(
                            "Da ripristinare: Contratto co-sviluppo."
                            if contratto_disall
                            else "In attesa: Contratto co-sviluppo."
                        )
                    elif nda_in_attesa:
                        st.caption(
                            "Da ripristinare: NDA."
                            if nda_disall
                            else "In attesa: NDA."
                        )
                    
                    # Note admin
                    note_admin = st.text_area(
                        "📝 Note Admin (opzionale)",
                        value=richiesta.get('note_admin', ''),
                        key=f"note_admin_{richiesta['user_id']}",
                        height=60,
                        help="Note private per l'admin (non visibili all'utente)"
                    )
                    
                    # Pulsanti di azione
                    col_btn1, col_btn2 = st.columns(2)
                    
                    with col_btn1:
                        if st.button("✅ Approva Contratto e NDA", key=f"approva_contratto_{richiesta['user_id']}", type="primary", width='stretch'):
                            # Approva Contratto Co-Sviluppo
                            success_contratto = self.auth.approva_contratto(
                                user_id=richiesta['user_id'],
                                tipo_documento='contratto_co_sviluppo',
                                note_admin=note_admin
                            )
                            
                            # Approva anche l'NDA se è in attesa
                            success_nda = True
                            if nda_in_attesa:
                                success_nda = self.auth.approva_contratto(
                                    user_id=richiesta['user_id'],
                                    tipo_documento='nda',
                                    note_admin=note_admin
                                )
                            
                            if success_contratto and success_nda:
                                st.success("✅ **Contratto Co-Sviluppo e NDA approvati con successo!**")
                                st.info(
                                    "✅ Documenti approvati. Lo **stato legale** si aggiorna in automatico quando i requisiti "
                                    "di fase sono completi (Fase 1: dichiarazione; Fase 2: Nomina e Integrazione al registro). "
                                    "**PEC/cartaceo** sono solo tracciamento opzionale in scheda."
                                )
                                _refresh_dopo_rifirma_contratti_coda()
                            elif success_contratto:
                                st.success("✅ Contratto Co-Sviluppo approvato!")
                                st.warning("⚠️ Errore nell'approvazione dell'NDA. Riprova.")
                                self._invalida_cache_utenti('admin', current_user_id)
                                self._invalida_session_cache_contratti()
                                st.rerun()
                            else:
                                st.error("❌ Errore nell'approvazione del Contratto Co-Sviluppo.")
                    
                    with col_btn2:
                        if st.button("❌ Rifiuta", key=f"rifiuta_contratto_{richiesta['user_id']}", type="secondary", width='stretch'):
                            # Rifiuta Contratto Co-Sviluppo
                            success_rifiuto = self.auth.rifiuta_contratto(
                                user_id=richiesta['user_id'],
                                tipo_documento='contratto_co_sviluppo',
                                note_admin=note_admin
                            )
                            
                            if success_rifiuto:
                                st.warning("⚠️ Contratto rifiutato.")
                                self._invalida_cache_utenti('admin', current_user_id)
                                self._invalida_session_cache_contratti()
                                st.rerun()
                            else:
                                st.error("❌ Errore nel rifiuto")

                    st.caption(
                        "🔄 **Richiedi nuova firma** — Rimuove PDF in archivio e firma salvata; stato torna a "
                        "**In compilazione** così l'utente ritrova il riquadro firma nel profilo (accettazioni già salvate restano)."
                    )
                    if st.button(
                        "🔄 Richiedi nuova firma (Contratto e/o NDA in coda)",
                        key=f"rifirma_attesa_{richiesta['user_id']}",
                        type="secondary",
                        width="stretch",
                    ):
                        ok_rf, msg_rf = self.auth.admin_richiedi_nuova_firma_contratto_e_nda(
                            richiesta["user_id"],
                            (note_admin or "").strip() or None,
                        )
                        if ok_rf:
                            st.success(msg_rf)
                            _refresh_dopo_rifirma_contratti_coda()
                        else:
                            st.error(msg_rf)

                elif contratto_rifiutato or nda_rifiutato:
                    st.markdown("**🔄 Ripristina firma utente**")
                    st.caption(
                        "Contratto e/o NDA risultano **Rifiutati**: puoi far rigenerare PDF e firma senza approvare. "
                        "L'utente vedrà di nuovo la firma su schermo nel profilo."
                    )
                    note_solo_rifirma = st.text_area(
                        "📝 Note admin (opzionale)",
                        value="",
                        key=f"note_admin_solo_rifirma_{richiesta['user_id']}",
                        height=50,
                    )
                    if st.button(
                        "🔄 Richiedi nuova firma (Contratto e/o NDA)",
                        key=f"rifirma_rifiutato_{richiesta['user_id']}",
                        type="primary",
                        width="stretch",
                    ):
                        ok_rf, msg_rf = self.auth.admin_richiedi_nuova_firma_contratto_e_nda(
                            richiesta["user_id"],
                            (note_solo_rifirma or "").strip() or None,
                        )
                        if ok_rf:
                            st.success(msg_rf)
                            _refresh_dopo_rifirma_contratti_coda()
                        else:
                            st.error(msg_rf)
                
                # Nomina / Integrazione: stesso stato «In attesa approvazione» del DB ma fino ad ora
                # senza pulsanti admin → restavano in coda notifiche anche con C+NDA già approvati.
                nomina_in_attesa = richiesta.get("stato_nomina") == "In attesa approvazione"
                integrazione_in_attesa = richiesta.get("stato_integrazione") == "In attesa approvazione"
                if nomina_in_attesa or integrazione_in_attesa:
                    st.markdown("---")
                    st.markdown("#### 📋 Nomina e integrazione al registro")
                    st.info(
                        "**Azione richiesta:** uno o più documenti GDPR risultano inviati e **in attesa della tua approvazione**. "
                        "Finché non approvi o rifiuti, restano nel contatore notifiche sidebar."
                    )
                    note_gdpr = st.text_area(
                        "📝 Note admin (Nomina / Integrazione, opzionale)",
                        value="",
                        key=f"note_admin_nomina_int_{richiesta['user_id']}",
                        height=50,
                    )
                    file_path_nomina = richiesta.get("file_path_nomina")
                    file_path_integrazione = richiesta.get("file_path_integrazione")
                    resolved_nom = (
                        self._resolve_contract_file_path(file_path_nomina)
                        if file_path_nomina
                        else None
                    )
                    resolved_int = (
                        self._resolve_contract_file_path(file_path_integrazione)
                        if file_path_integrazione
                        else None
                    )
                    ok_nom = resolved_nom and os.path.isfile(resolved_nom)
                    ok_int = resolved_int and os.path.isfile(resolved_int)

                    uid = richiesta["user_id"]

                    def _refresh_dopo_contratto():
                        self._invalida_cache_utenti("admin", current_user_id)
                        self._invalida_session_cache_contratti()
                        for k in (
                            f"contratti_utente_{uid}",
                            f"contratti_utente_{uid}_time",
                            f"users_admin_contratti_{current_user_id}",
                            f"users_admin_contratti_{current_user_id}_time",
                        ):
                            st.session_state.pop(k, None)
                        time.sleep(0.15)
                        st.rerun()

                    if nomina_in_attesa:
                        st.markdown("**Nomina incaricato**")
                        if richiesta.get("data_caricamento_nomina"):
                            st.caption(
                                f"📎 Caricata il: {richiesta.get('data_caricamento_nomina')}"
                            )
                        if ok_nom:
                            try:
                                with open(resolved_nom, "rb") as f:
                                    pdf_nom_b = f.read()
                                st.download_button(
                                    label="📥 Scarica Nomina firmata",
                                    data=pdf_nom_b,
                                    file_name=f"nomina_{richiesta['username']}.pdf",
                                    mime="application/pdf",
                                    key=f"dl_nomina_adm_{uid}_{int(time.time())}",
                                    width="stretch",
                                )
                            except OSError:
                                st.warning("⚠️ File Nomina non leggibile dal server.")
                        elif file_path_nomina:
                            st.warning(
                                f"⚠️ Path Nomina in DB ma file assente: `{file_path_nomina}`"
                            )
                        cn1, cn2 = st.columns(2)
                        with cn1:
                            if st.button(
                                "✅ Approva Nomina",
                                key=f"approva_nomina_{uid}",
                                type="primary",
                                width="stretch",
                            ):
                                if self.auth.approva_contratto(
                                    uid, "nomina_responsabile", note_gdpr or None
                                ):
                                    st.success("✅ Nomina approvata.")
                                    _refresh_dopo_contratto()
                                else:
                                    st.error("❌ Approvazione Nomina non riuscita.")
                        with cn2:
                            if st.button(
                                "❌ Rifiuta Nomina",
                                key=f"rifiuta_nomina_{uid}",
                                width="stretch",
                            ):
                                if self.auth.rifiuta_contratto(
                                    uid, "nomina_responsabile", note_gdpr or None
                                ):
                                    st.warning("⚠️ Nomina rifiutata.")
                                    _refresh_dopo_contratto()
                                else:
                                    st.error("❌ Rifiuto Nomina non riuscito.")

                    if integrazione_in_attesa:
                        st.markdown("**Integrazione al registro**")
                        if richiesta.get("data_caricamento_integrazione"):
                            st.caption(
                                f"📎 Caricata il: {richiesta.get('data_caricamento_integrazione')}"
                            )
                        if ok_int:
                            try:
                                with open(resolved_int, "rb") as f:
                                    pdf_i_b = f.read()
                                st.download_button(
                                    label="📥 Scarica Integrazione firmata",
                                    data=pdf_i_b,
                                    file_name=f"integrazione_{richiesta['username']}.pdf",
                                    mime="application/pdf",
                                    key=f"dl_int_adm_{uid}_{int(time.time())}",
                                    width="stretch",
                                )
                            except OSError:
                                st.warning("⚠️ File Integrazione non leggibile dal server.")
                        elif file_path_integrazione:
                            st.warning(
                                f"⚠️ Path Integrazione in DB ma file assente: `{file_path_integrazione}`"
                            )
                        ci1, ci2 = st.columns(2)
                        with ci1:
                            if st.button(
                                "✅ Approva Integrazione",
                                key=f"approva_integrazione_{uid}",
                                type="primary",
                                width="stretch",
                            ):
                                if self.auth.approva_contratto(
                                    uid, "integrazione_registro", note_gdpr or None
                                ):
                                    st.success("✅ Integrazione approvata.")
                                    _refresh_dopo_contratto()
                                else:
                                    st.error("❌ Approvazione Integrazione non riuscita.")
                        with ci2:
                            if st.button(
                                "❌ Rifiuta Integrazione",
                                key=f"rifiuta_integrazione_{uid}",
                                width="stretch",
                            ):
                                if self.auth.rifiuta_contratto(
                                    uid, "integrazione_registro", note_gdpr or None
                                ):
                                    st.warning("⚠️ Integrazione rifiutata.")
                                    _refresh_dopo_contratto()
                                else:
                                    st.error("❌ Rifiuto Integrazione non riuscito.")
    
    def _mostra_form_gdpr(
        self, user_id, user_data, viewer_role, context="profilo_personale", subject_role=None
    ):
        """
        Sezione Gestione Compliance e Protezione Dati - Standard Manuale Privacy

        Args:
            user_id: ID dell'utente di cui si mostrano i documenti GDPR
            user_data: Dati utente (dict da lista utenti o profilo)
            viewer_role: Ruolo di chi sta usando l'interfaccia (es. admin in gestione utenti)
            context: "profilo_personale" o "gestione_utenti" (chiavi Streamlit)
            subject_role: Ruolo dell'utente `user_id` (per filtri pazienti/consensi); default = viewer_role
        """
        subject_role = subject_role or viewer_role

        self._render_guida_sintetica_gdpr_app(sezione="gdpr")
        self._gdpr_avviso_consenzi_mancanti(user_id, user_data, subject_role, context)
        
        # ==========================================
        # SEZIONE 1: Preview Dati Fiscali
        # ==========================================
        user_data_completo = self._get_user_data_completo(user_id)
        self._render_preview_dati_compilazione_documenti(
            user_id, user_data_completo, viewer_role, context=context, key_suffix="gdpr"
        )
        
        st.markdown("---")

        PaginaGestioneUtenti._profilo_styles()
        with st.container(border=True):
            st.markdown(
                """
                <div class="anet-doc-preview-head">
                  <p class="t">Lettura documenti GDPR</p>
                  <p class="s">Tu firmi Nomina e Integrazione · Art.&nbsp;13 e Art.&nbsp;9 sono per il paziente</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            fase_gdpr = self.auth.get_user_fase_progetto(user_id)
            if fase_gdpr == "Fase 2":
                st.caption("Fase 2: Nomina e registro di solito richiesti. PDF scaricabili in facoltativo.")
            else:
                st.caption("Leggi i testi; firma Nomina/Integrazione se richieste per il tuo stato account.")

            from core.contratti_fase1_html_document import get_readable_html_from_pdf_bytes

            pdf_int = self._genera_pdf_integrazione_registro_trattamenti(user_id)
            pdf_nom = self._genera_pdf_nomina_incaricato(user_id)
            pdf_inf = self._genera_pdf_informativa_estesa_art13(user_id)
            pdf_mod = self._genera_pdf_modulo_consenso_ai(user_id)

            st.caption(
                "**Consenso paziente:** area dedicata in **App Anagrafica → scheda paziente → Consensi** "
                "(firma in studio oppure invio modulistica via **portale**)."
            )

            self._profilo_block_title("Da firmare tu")
            with st.expander("Integrazione al Registro (Art. 30)", expanded=False):
                st.caption("Per te: documenta i trattamenti (anche AI) nel registro.")
                if pdf_int:
                    st.components.v1.html(
                        get_readable_html_from_pdf_bytes(pdf_int), height=280, scrolling=True
                    )
                else:
                    st.caption("Anteprima non disponibile (generazione PDF fallita).")

            with st.expander("Nomina incaricato", expanded=False):
                st.caption("Per te: ruolo di incaricato nel progetto (Art. 28–29).")
                if pdf_nom:
                    st.components.v1.html(
                        get_readable_html_from_pdf_bytes(pdf_nom), height=280, scrolling=True
                    )
                else:
                    st.caption("Anteprima non disponibile (generazione PDF fallita).")

            self._profilo_block_title("Per il paziente (non firmare qui)")
            st.caption(
                "I moduli operativi per il paziente (informativa, consenso, firma) sono in "
                "**App Anagrafica → scheda paziente → Consensi** (anche via portale). "
                "Qui sotto trovi solo il testo di riferimento da leggere."
            )
            with st.expander("Informativa Art. 13", expanded=False):
                st.caption(
                    "Da far leggere al paziente prima del consenso. "
                    "In Anagrafica → Consensi c’è l’informativa unificata e la generazione PDF sul paziente."
                )
                if pdf_inf:
                    st.components.v1.html(
                        get_readable_html_from_pdf_bytes(pdf_inf), height=280, scrolling=True
                    )
                else:
                    st.caption("Anteprima non disponibile (generazione PDF fallita).")

            with st.expander("Modulo Art. 9 (consenso dati sanitari / ricerca–AI)", expanded=False):
                st.caption(
                    "Testo di riferimento. La firma del consenso (studio o portale) avviene in "
                    "**Anagrafica → Consensi**, non in questa pagina."
                )
                if pdf_mod:
                    st.components.v1.html(
                        get_readable_html_from_pdf_bytes(pdf_mod), height=280, scrolling=True
                    )
                else:
                    st.caption("Anteprima non disponibile (generazione PDF fallita).")

        with st.container(border=True):
            st.markdown(
                """
                <div class="anet-doc-preview-head">
                  <p class="t">Firma Nomina e Integrazione</p>
                  <p class="s">Solo documenti del professionista</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.caption(
                "Riusa la firma master (con consenso) oppure canvas se non è registrata."
            )
            self._css_firma_canvas_drawable()

            contratti_utente = self.auth.get_contratti_utente(user_id)
            nomina = self._pick_contratto_row(contratti_utente, "nomina_responsabile")
            stato_nomina = nomina.get("stato", "Non compilato") if nomina else "Non compilato"
            ha_pdf_nom = nomina and self._contratto_ha_pdf_in_db(nomina)
            user_data_completo_nom = self._get_user_data_completo(user_id)
            contratto_co_sv = self._pick_contratto_row(contratti_utente, "contratto_co_sviluppo")
            nda_co_sv = self._pick_contratto_row(contratti_utente, "nda")

            if stato_nomina != "Non compilato":
                st.info(f"**Stato Nomina:** {stato_nomina}")

            if ha_pdf_nom:
                st.success("Nomina: PDF già registrato in archivio — non serve una nuova firma qui.")
            elif not user_data_completo_nom:
                st.warning(
                    "Impossibile leggere l’anagrafica utente dal database. "
                    "Apri **Dati personali** e salva, poi riprova."
                )
            else:
                def _on_nomina(firma_png, firma_testuale):
                    return self._archivia_nomina_firma_schermo(
                        user_id, user_data_completo_nom, firma_png, firma_testuale
                    )

                self._render_firma_master_o_canvas(
                    user_id=user_id,
                    user_data=user_data_completo_nom,
                    key_prefix=f"nom_firma_{user_id}_{viewer_role}_{context}",
                    documento_etichetta="la Nomina come incaricato del trattamento",
                    conferma_label="Conferma e salva Nomina in archivio",
                    on_success=_on_nomina,
                    contratto_row=contratto_co_sv,
                    nda_row=nda_co_sv,
                )

            st.markdown("##### Integrazione al Registro dei Trattamenti")
            st.caption(
                "Documento distinto dalla Nomina (Art. 30). Stessa firma master, consenso separato."
            )
            contratti_integ = self.auth.get_contratti_utente(user_id)
            integrazione_row = self._pick_contratto_row(contratti_integ, "integrazione_registro")
            stato_integr = (
                integrazione_row.get("stato", "Non compilato") if integrazione_row else "Non compilato"
            )
            ha_pdf_integr = integrazione_row and self._contratto_ha_pdf_in_db(integrazione_row)

            if stato_integr != "Non compilato":
                st.info(f"**Stato Integrazione al Registro:** {stato_integr}")

            if ha_pdf_integr:
                st.success(
                    "Integrazione al Registro: PDF già registrato in archivio — non serve una nuova firma qui."
                )
            elif not user_data_completo_nom:
                st.warning(
                    "Impossibile leggere l’anagrafica utente dal database. "
                    "Apri **Dati personali** e salva, poi riprova."
                )
            else:
                def _on_integ(firma_png, firma_testuale):
                    return self._archivia_integrazione_firma_schermo(
                        user_id, user_data_completo_nom, firma_png, firma_testuale
                    )

                self._render_firma_master_o_canvas(
                    user_id=user_id,
                    user_data=user_data_completo_nom,
                    key_prefix=f"int_firma_{user_id}_{viewer_role}_{context}",
                    documento_etichetta="l’Integrazione al Registro dei Trattamenti (Art. 30)",
                    conferma_label="Conferma e salva Integrazione in archivio",
                    on_success=_on_integ,
                    contratto_row=contratto_co_sv,
                    nda_row=nda_co_sv,
                )

        st.markdown("---")
        layout_kit.ensure_styles()
        with st.container(border=True):
            layout_kit.preview_head(
                "Download PDF",
                "Facoltativo · bozze e copie firmate",
            )
            st.caption(
                "Se Nomina/Integrazione sono già firmate in digitale, preferisci il PDF firmato."
            )

            int_pdf_firmato_path = None
            nom_pdf_firmato_path = None
            try:
                _cu_p3 = self.auth.get_contratti_utente(user_id)
                _ir = self._pick_contratto_row(_cu_p3, "integrazione_registro")
                if _ir and self._contratto_ha_pdf_in_db(_ir):
                    int_pdf_firmato_path = self._resolve_contract_file_path(
                        _ir.get("file_path_firmato")
                    )
                _nr = self._pick_contratto_row(_cu_p3, "nomina_responsabile")
                if _nr and self._contratto_ha_pdf_in_db(_nr):
                    nom_pdf_firmato_path = self._resolve_contract_file_path(
                        _nr.get("file_path_firmato")
                    )
            except Exception:
                int_pdf_firmato_path = None
                nom_pdf_firmato_path = None

            def _dl_riga(label, *, bozza=None, bozza_name=None, bozza_key=None,
                        firmato_path=None, firmato_name=None, firmato_key=None):
                c_l, c_b, c_f = st.columns([2.0, 1.0, 1.0])
                with c_l:
                    st.markdown(f"**{label}**")
                with c_b:
                    if bozza is not None:
                        st.download_button(
                            label="Bozza",
                            data=bozza,
                            file_name=bozza_name,
                            mime="application/pdf",
                            key=bozza_key,
                            width="stretch",
                            type="secondary",
                        )
                with c_f:
                    if firmato_path and os.path.isfile(firmato_path):
                        try:
                            with open(firmato_path, "rb") as _fh:
                                _data = _fh.read()
                            st.download_button(
                                label="Firmato",
                                data=_data,
                                file_name=firmato_name,
                                mime="application/pdf",
                                key=firmato_key,
                                width="stretch",
                                type="secondary",
                            )
                        except OSError:
                            st.caption("—")
                    elif firmato_key:
                        st.caption("—")

            _dl_riga(
                "Integrazione Registro",
                bozza=pdf_int,
                bozza_name="Integrazione_Registro_Trattamenti_AI.pdf",
                bozza_key=f"download_integrazione_registro_{user_id}",
                firmato_path=int_pdf_firmato_path,
                firmato_name="Integrazione_Registro_Trattamenti_firmato.pdf",
                firmato_key=f"download_integrazione_firmata_{user_id}",
            )
            _dl_riga(
                "Nomina incaricato",
                bozza=pdf_nom,
                bozza_name="Nomina_Incaricato_Trattamento_aNETomy.pdf",
                bozza_key=f"download_nomina_incaricato_{user_id}",
                firmato_path=nom_pdf_firmato_path,
                firmato_name="Nomina_Incaricato_Trattamento_firmato.pdf",
                firmato_key=f"download_nomina_firmata_{user_id}",
            )
            _dl_riga(
                "Informativa Art. 13",
                bozza=pdf_inf,
                bozza_name="Informativa_Estesa_Art13_aNETomy.pdf",
                bozza_key=f"download_informativa_estesa_{user_id}",
            )
            _dl_riga(
                "Modulo Art. 9",
                bozza=pdf_mod,
                bozza_name="Modulo_Consenso_Art9_AI_aNETomy.pdf",
                bozza_key=f"download_modulo_consenso_art9_{user_id}",
            )

        with st.expander("Documentazione tecnica (manuale privacy, Google Cloud)", expanded=False):
            st.caption("Materiali per chi deve approfondire configurazione e conformità.")
            manuale_path = "MANUALE_GESTIONE_PRIVACY_ANETOMY.md"
            if os.path.exists(manuale_path):
                try:
                    with open(manuale_path, "r", encoding="utf-8") as f:
                        manuale_content = f.read()
                    with st.expander("Manuale gestione privacy aNETomy", expanded=False):
                        st.markdown(manuale_content)
                    m1, m2 = st.columns(2)
                    with m1:
                        st.download_button(
                            label="Manuale (.md)",
                            data=manuale_content.encode("utf-8"),
                            file_name="MANUALE_GESTIONE_PRIVACY_ANETOMY.md",
                            mime="text/markdown",
                            key="download_manuale_privacy_md",
                            width="stretch",
                            type="secondary",
                        )
                    with m2:
                        pdf_manuale = self._genera_pdf_manuale_privacy(manuale_content)
                        if pdf_manuale:
                            st.download_button(
                                label="Manuale (PDF)",
                                data=pdf_manuale,
                                file_name="MANUALE_GESTIONE_PRIVACY_ANETOMY.pdf",
                                mime="application/pdf",
                                key="download_manuale_privacy_pdf",
                                width="stretch",
                                type="secondary",
                            )
                except Exception as e:
                    st.warning(f"Errore caricamento manuale: {e}")
            else:
                st.caption("File MANUALE_GESTIONE_PRIVACY_ANETOMY.md non trovato nella cartella progetto.")

            st.markdown("---")
            guida_google_path = "GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md"
            if os.path.exists(guida_google_path):
                try:
                    with open(guida_google_path, "r", encoding="utf-8") as f:
                        guida_content = f.read()
                    with st.expander("Guida Google Cloud (BYOK / GDPR)", expanded=False):
                        st.markdown(guida_content)
                    st.download_button(
                        label="Guida Google Cloud (.md)",
                        data=guida_content.encode("utf-8"),
                        file_name="GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md",
                        mime="text/markdown",
                        key="download_guida_google_cloud",
                        width="stretch",
                        type="secondary",
                    )
                except Exception as e:
                    st.warning(f"Errore caricamento guida: {e}")
            else:
                st.caption("File GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md non trovato.")

        st.caption(
            "Anonimizzazione locale attiva · registro attività protetto · "
            "area a supporto del Registro trattamenti (Art. 30) e del manuale privacy."
        )
    
    def _mostra_informativa_paziente_stampabile(self):
        """Mostra Informativa Partecipanti alla Ricerca in formato HTML stampabile"""
        from core.informativa_paziente import (
            render_informativa_unificata_footer_stampabile_html,
            render_informativa_unificata_sezioni_html_print,
        )

        corpo = render_informativa_unificata_sezioni_html_print()
        footer = render_informativa_unificata_footer_stampabile_html()

        html_content = f"""
        <style>
        @media print {{
            @page {{
                size: A4;
                margin: 20mm;
            }}
            body {{ 
                margin: 0; 
                padding: 0;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }}
            .no-print, header, footer, nav, aside, .stApp, .stButton, button, 
            [data-testid="stHeader"], [data-testid="stSidebar"] {{
                display: none !important;
            }}
            .print-only {{ display: block !important; }}
            .modulo-container {{ 
                max-width: 100%;
                margin: 0;
                padding: 0;
                font-family: 'Times New Roman', serif;
                font-size: 12pt;
                line-height: 1.6;
                color: #000;
                background: white;
            }}
            h1 {{ font-size: 18pt; text-align: center; margin-bottom: 20px; page-break-after: avoid; }}
            h2 {{ font-size: 14pt; margin-top: 20px; margin-bottom: 10px; page-break-after: avoid; }}
            p {{ margin-bottom: 10px; text-align: justify; }}
        }}
        @media screen {{
            .print-only {{ display: none; }}
            .modulo-container {{
                background: white;
                padding: 30px;
                border: 1px solid #ddd;
                border-radius: 8px;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                max-width: 800px;
                margin: 0 auto;
            }}
        }}
        .modulo-container {{
            font-family: 'Times New Roman', serif;
            font-size: 12pt;
            line-height: 1.6;
            color: #000;
        }}
        .titolo {{
            text-align: center;
            font-size: 18pt;
            font-weight: bold;
            margin-bottom: 10px;
        }}
        .sottotitolo {{
            text-align: center;
            font-size: 12pt;
            margin-bottom: 30px;
        }}
        .sezione {{
            margin-top: 20px;
            margin-bottom: 15px;
        }}
        .sezione-titolo {{
            font-size: 14pt;
            font-weight: bold;
            margin-bottom: 8px;
        }}
        .sezione-testo {{
            text-align: justify;
            margin-bottom: 15px;
        }}
        .data-generazione {{
            text-align: right;
            font-style: italic;
            margin-top: 30px;
            font-size: 10pt;
        }}
        </style>
        
        <div class="modulo-container">
            <div class="titolo">INFORMATIVA PRIVACY UNIFICATA</div>
            <div class="sottotitolo">per i Pazienti di aNETomy Clinic AI (Art. 13 GDPR)</div>
            {corpo}
            {footer}
        </div>
        """
        
        st.markdown(html_content, unsafe_allow_html=True)
    
    def _mostra_modulo_consenso_ai_stampabile(self):
        """Mostra Modulo Consenso AI in formato HTML stampabile"""
        from datetime import datetime
        
        html_content = f"""
        <style>
        @media print {{
            @page {{
                size: A4;
                margin: 20mm;
            }}
            body {{ 
                margin: 0; 
                padding: 0;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }}
            .no-print, header, footer, nav, aside, .stApp, .stButton, button, 
            [data-testid="stHeader"], [data-testid="stSidebar"] {{
                display: none !important;
            }}
            .print-only {{ display: block !important; }}
            .modulo-container {{ 
                max-width: 100%;
                margin: 0;
                padding: 0;
                font-family: 'Times New Roman', serif;
                font-size: 12pt;
                line-height: 1.6;
                color: #000;
                background: white;
            }}
            h1 {{ font-size: 18pt; text-align: center; margin-bottom: 20px; page-break-after: avoid; }}
            h2 {{ font-size: 14pt; margin-top: 20px; margin-bottom: 10px; page-break-after: avoid; }}
            p {{ margin-bottom: 10px; text-align: justify; }}
            .campo-compilazione {{
                border-bottom: 1px solid #000;
                min-width: 200px;
                display: inline-block;
                margin-left: 10px;
            }}
        }}
        @media screen {{
            .print-only {{ display: none; }}
            .modulo-container {{
                background: white;
                padding: 30px;
                border: 1px solid #ddd;
                border-radius: 8px;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                max-width: 800px;
                margin: 0 auto;
            }}
        }}
        .modulo-container {{
            font-family: 'Times New Roman', serif;
            font-size: 12pt;
            line-height: 1.8;
            color: #000;
        }}
        .titolo {{
            text-align: center;
            font-size: 18pt;
            font-weight: bold;
            margin-bottom: 10px;
        }}
        .sottotitolo {{
            text-align: center;
            font-size: 12pt;
            margin-bottom: 30px;
        }}
        .sezione {{
            margin-top: 20px;
            margin-bottom: 15px;
        }}
        .sezione-titolo {{
            font-size: 14pt;
            font-weight: bold;
            margin-bottom: 10px;
        }}
        .campo-riga {{
            margin-bottom: 15px;
        }}
        .campo-label {{
            display: inline-block;
            min-width: 150px;
            font-weight: bold;
        }}
        .campo-compilazione {{
            border-bottom: 1px solid #000;
            min-width: 300px;
            display: inline-block;
            margin-left: 10px;
            height: 20px;
        }}
        .testo-consenso {{
            text-align: justify;
            margin: 15px 0;
            padding: 10px;
            background-color: #f9f9f9;
            border-left: 3px solid #2563eb;
        }}
        .importante {{
            font-weight: bold;
            color: #dc2626;
            margin: 15px 0;
        }}
        .firma-sezione {{
            margin-top: 40px;
            margin-bottom: 20px;
        }}
        .firma-riga {{
            margin-bottom: 30px;
        }}
        .data-generazione {{
            text-align: right;
            font-style: italic;
            margin-top: 30px;
            font-size: 10pt;
        }}
        </style>
        
        <div class="modulo-container">
            <div class="titolo">MODULO DI CONSENSO</div>
            <div class="sottotitolo">al Trattamento dei Dati Sanitari mediante Intelligenza Artificiale</div>
            <div class="sottotitolo">(Art. 9 GDPR - Dati Sanitari)</div>
            
            <div class="sezione">
                <div class="sezione-titolo">Dati del Partecipante alla Ricerca</div>
                
                <div class="campo-riga">
                    <span class="campo-label">Nome e Cognome:</span>
                    <span class="campo-compilazione">&nbsp;</span>
                </div>
                
                <div class="campo-riga">
                    <span class="campo-label">Data di Nascita:</span>
                    <span class="campo-compilazione">&nbsp;</span>
                </div>
                
                <div class="campo-riga">
                    <span class="campo-label">Codice Fiscale:</span>
                    <span class="campo-compilazione">&nbsp;</span>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Consenso Informato</div>
                
                <div class="testo-consenso">
                    Il/La sottoscritto/a, presa visione dell'informativa privacy, consente espressamente al 
                    trattamento dei propri dati sanitari mediante l'utilizzo del servizio <strong>Google Gemini (BYOK)</strong> 
                    nella funzione di <strong>motore di estrazione (ETL cognitivo)</strong>: il modello <strong>non</strong> sostituisce 
                    il decisore clinico, ma supporta il <strong>parsing</strong> del linguaggio naturale del professionista verso 
                    <strong>dati strutturati</strong> (es. campi tipo SOAP, proposte di codifica, output in formato tabellare/JSON lato pipeline). 
                    I <strong>moduli statistici e algoritmi deterministici</strong> della piattaforma operano sui dati già strutturati, 
                    separatamente dall'output probabilistico del modello linguistico, per indicatori, validazioni e analisi di supporto alla ricerca.
                </div>
                
                <ul style="margin-left: 30px; margin-top: 10px;">
                    <li>Estrazione e strutturazione assistita dei colloqui clinici de-identificati</li>
                    <li>Proposta di codici diagnostici (ICD-11/ICF) e campi clinici strutturati</li>
                    <li>Supporto all'identificazione di disfunzioni somatiche e red flag (sempre sottoposti a revisione umana)</li>
                </ul>
                
                <div class="importante" style="background-color: #fef2f2; padding: 15px; border-left: 4px solid #dc2626;">
                    <strong>IMPORTANTE:</strong> I dati vengono anonimizzati <strong>localmente sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</strong> mediante software proprietario di anonimizzazione gestito da The Anatomical Network APS (Titolare del Trattamento) prima dell'invio all'AI - asset tecnologico fondamentale per il brevetto. Nessun dato identificativo viene condiviso con servizi esterni. <strong>L'elaborazione AI avviene nell'infrastruttura cloud privata del ricercatore/fisioterapista</strong> (che partecipa come Incaricato del Trattamento), garantendo che la potenza di calcolo IA sia vincolata alla regione UE scelta dal ricercatore. Il calcolo IA avviene nel progetto Google Cloud personale del ricercatore/fisioterapista.
                </div>
                
                <div style="background-color: #fef3c7; padding: 15px; border-left: 4px solid #92400e; margin-top: 15px;">
                    <strong>Modello BYOK (Bring Your Own Key):</strong> Il ricercatore/fisioterapista utilizza la propria API Key di Google Cloud Vertex AI. L'account Google Cloud è di <strong>proprietà e sotto la responsabilità del Ricercatore</strong>, non dell'APS. Il Ricercatore è responsabile di configurare correttamente il proprio account Google Cloud per garantire che i dati vengano elaborati esclusivamente nella regione EU (europe-west3 o europe-west4) seguendo la 'Guida Configurazione Google Cloud GDPR' fornita dall'APS.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Validazione dati estratti (Human-in-the-Loop)</div>
                <div style="background-color: #dbeafe; padding: 15px; border-left: 4px solid #1e40af; margin-top: 10px;">
                    Il sistema include una fase obbligatoria di <strong>validazione dei dati estratti</strong> dal ricercatore, ai sensi dell'<strong>Art. 22 GDPR</strong>. 
                    Dopo l'ETL cognitivo, la proposta SOAP/codici è <strong>registrata nel database</strong> (<code>analisi</code>); il professionista la <strong>revisiona</strong> dalla <strong>dashboard paziente</strong> e deve verificare che l'ETL abbia <strong>letto correttamente</strong> il colloquio de-identificato prima che i dati si considerino <strong>convalidati</strong> per l'uso clinico esteso e per gli <strong>algoritmi statistici deterministici</strong>. Nella dashboard, il ricercatore DEVE spuntare la casella: 
                    <strong>"Valido i dati estratti (ETL cognitivo) — Ho preso visione, verificato e approvo quanto sopra prima dell'uso clinico e degli algoritmi statistici interni"</strong>. 
                    Questo garantisce il controllo umano finale (human-in-the-loop) su tutte le estrazioni AI per finalità di ricerca.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Zero-Persistence e Separazione Dati</div>
                <div style="background-color: #d1fae5; padding: 15px; border-left: 4px solid #065f46; margin-top: 10px;">
                    L'API Key del ricercatore viene usata solo per la chiamata API e NON viene mai salvata insieme ai risultati (Zero-Persistence Policy). I dati identificativi e la chiave API sono conservati in tabelle database separate.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Base Giuridica - RICERCA SCIENTIFICA</div>
                <div class="testo-consenso">
                    <ul style="margin-left: 30px; margin-top: 10px;">
                        <li>Art. 6(1)(e) GDPR: Interesse pubblico (ricerca scientifica)</li>
                        <li>Art. 9(2)(i) GDPR: Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)</li>
                        <li>Art. 9(2)(a) GDPR: Consenso esplicito per finalità di ricerca scientifica</li>
                        <li><strong>Art. 22 GDPR: Garanzia intervento umano</strong> (validazione obbligatoria ricercatore)</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Natura del Progetto</div>
                <div class="testo-consenso">
                    Questo è un progetto di ricerca scientifica pura. NON è un prodotto commerciale. 
                    I dati sono trattati ESCLUSIVAMENTE per finalità di ricerca e pubblicazione scientifica (dati anonimizzati).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">Diritto di Ritiro dalla Ricerca</div>
                <div class="testo-consenso">
                    Il partecipante può ritirarsi dalla ricerca in qualsiasi momento, senza pregiudicare la liceità del 
                    trattamento basato sul consenso prestato prima del ritiro. I dati già anonimizzati possono essere conservati se necessari per la ricerca.
                </div>
            </div>
            
            <div class="firma-sezione">
                <div class="firma-riga">
                    <div class="campo-riga">
                        <span class="campo-label">Data:</span>
                        <span class="campo-compilazione">&nbsp;</span>
                    </div>
                </div>
                
                <div class="firma-riga">
                    <div class="campo-riga">
                        <span class="campo-label">Firma del Partecipante alla Ricerca:</span>
                        <span class="campo-compilazione" style="min-width: 400px;">&nbsp;</span>
                    </div>
                </div>
                
                <div class="firma-riga">
                    <div class="campo-riga">
                        <span class="campo-label">Firma del Responsabile Scientifico / Ricercatore:</span>
                        <span class="campo-compilazione" style="min-width: 400px;">&nbsp;</span>
                    </div>
                </div>
            </div>
            
            <div class="data-generazione">
                Modulo generato il {datetime.now().strftime('%d/%m/%Y')}
            </div>
        </div>
        """
        
        st.markdown(html_content, unsafe_allow_html=True)
    
    def _mostra_costi_utilizzo_api(self, user_id, user_role):
        """
        Mostra statistiche su costi e utilizzo API Gemini per l'utente corrente.
        IMPORTANTE: Ogni utente vede SOLO i propri costi (basati sulla propria API key).
        """
        self._profilo_page_header(
            "Costi API",
            "Consumi registrati dall’app con la tua API Key Gemini (BYOK).",
        )
        with st.expander("Come leggere questi numeri", expanded=False):
            st.markdown(
                "- Qui vedi solo le **chiamate tracciate in audit** (analisi AI, ecc.).\n"
                "- La **fattura Google** può essere più alta se usi la stessa chiave anche fuori dall’app.\n"
                "- EUR: conversione indicativa da USD (× 0,92)."
            )

        col1, col2 = st.columns(2)
        with col1:
            periodo = st.selectbox(
                "Periodo",
                ["Ultimi 7 giorni", "Ultimi 30 giorni", "Ultimi 90 giorni", "Ultimo anno", "Tutti"],
                key="filtro_periodo_costi_user"
            )
        
        with col2:
            modello_filtro = st.selectbox(
                "Modello",
                ["Tutti", "gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.5-pro", "gemini-3.0-flash", "gemini-1.5-flash"],
                key="filtro_modello_costi_user"
            )
        
        # Calcola date filtro
        from datetime import timedelta
        oggi = datetime.now()
        if periodo == "Ultimi 7 giorni":
            data_inizio = oggi - timedelta(days=7)
        elif periodo == "Ultimi 30 giorni":
            data_inizio = oggi - timedelta(days=30)
        elif periodo == "Ultimi 90 giorni":
            data_inizio = oggi - timedelta(days=90)
        elif periodo == "Ultimo anno":
            data_inizio = oggi - timedelta(days=365)
        else:
            data_inizio = None
        
        # Recupera dati dall'audit log - FILTRA PER USER_ID
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Query base - FILTRA PER USER_ID (ogni utente vede solo i propri costi)
                query = '''
                    SELECT 
                        timestamp,
                        versione_api,
                        successo,
                        prompt_tokens,
                        output_tokens,
                        total_tokens,
                        thoughts_tokens,
                        cached_tokens,
                        input_cost_usd,
                        output_cost_usd,
                        total_cost_usd,
                        tempo_impiegato_ms
                    FROM audit_log_api
                    WHERE tipo_api = 'gemini'
                    AND user_id = ?  -- CRITICO: Filtra solo per l'utente corrente
                '''
                
                params = [user_id]  # Sempre filtra per user_id
                
                # Filtro periodo
                if data_inizio:
                    query += ' AND timestamp >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                # Filtro modello
                if modello_filtro != "Tutti":
                    query += ' AND versione_api LIKE ?'
                    params.append(f'%{modello_filtro}%')
                
                query += ' ORDER BY timestamp DESC'
                
                cursor.execute(query, params)
                risultati = cursor.fetchall()
                
                if not risultati:
                    st.info("Nessun utilizzo API nel periodo selezionato.")
                    st.caption("I costi compaiono dopo le analisi AI fatte con la tua API Key.")
                    return
                
                # Converti in DataFrame
                df = pd.DataFrame(risultati, columns=[
                    'timestamp', 'versione_api', 'successo', 'prompt_tokens', 
                    'output_tokens', 'total_tokens', 'thoughts_tokens', 'cached_tokens',
                    'input_cost_usd', 'output_cost_usd', 'total_cost_usd', 'tempo_impiegato_ms'
                ])
                
                # Converti timestamp
                df['timestamp'] = pd.to_datetime(df['timestamp'])
                df['data'] = df['timestamp'].dt.date
                
                # Costi: ricalcolo con tariffe correnti (non i total_cost_usd storici in audit)
                from core.token_cost_tracker import TokenCostTracker

                def _ricalcola_costo_usd_row(r):
                    vn = r['versione_api']
                    if pd.isna(vn) or str(vn).strip() == '':
                        vn = 'gemini-2.5-flash'
                    else:
                        vn = str(vn).strip()
                    return TokenCostTracker.calculate_cost(
                        vn,
                        int(r['prompt_tokens'] or 0),
                        int(r['output_tokens'] or 0),
                        int(r['thoughts_tokens'] or 0),
                        int(r['cached_tokens'] or 0),
                    )['total_cost']

                df['total_cost_usd'] = df.apply(_ricalcola_costo_usd_row, axis=1)
                
                # Metriche principali
                st.caption(
                    "Stima con **tariffe attuali** · EUR indicativo (USD × 0,92)."
                )
                col1, col2, col3, col4 = st.columns(4)
                
                costo_totale_usd = df['total_cost_usd'].sum()
                costo_totale_eur = costo_totale_usd * 0.92  # Conversione USD -> EUR
                token_totali = df['total_tokens'].sum()
                chiamate_totali = len(df)
                chiamate_riuscite = len(df[df['successo'] == 1])
                
                with col1:
                    st.metric("Costo", f"€{costo_totale_eur:.4f}")
                with col2:
                    st.metric("Token", f"{token_totali:,}")
                with col3:
                    st.metric("Chiamate", f"{chiamate_totali:,}")
                with col4:
                    tasso_successo = (chiamate_riuscite / chiamate_totali * 100) if chiamate_totali > 0 else 0
                    st.metric("Successo", f"{tasso_successo:.1f}%")
                
                # Grafici
                self._profilo_block_title("Andamento")
                
                # Grafico costi giornalieri
                costi_giornalieri = df.groupby('data')['total_cost_usd'].sum().reset_index()
                costi_giornalieri['Costo (EUR)'] = costi_giornalieri['total_cost_usd'] * 0.92
                costi_giornalieri.columns = ['Data', 'Costo (USD)', 'Costo (EUR)']
                
                fig_costi = px.line(
                    costi_giornalieri, 
                    x='Data', 
                    y='Costo (EUR)',
                    title='Costi Giornalieri API Gemini (EUR)',
                    markers=True
                )
                fig_costi.update_layout(height=400)
                st.plotly_chart(fig_costi, width='stretch')
                
                # Grafico token giornalieri
                token_giornalieri = df.groupby('data')['total_tokens'].sum().reset_index()
                token_giornalieri.columns = ['Data', 'Token']
                
                fig_token = px.bar(
                    token_giornalieri,
                    x='Data',
                    y='Token',
                    title='Token Utilizzati per Giorno',
                    color='Token',
                    color_continuous_scale='Blues'
                )
                fig_token.update_layout(height=400)
                st.plotly_chart(fig_token, width='stretch')
                
                # Statistiche per modello
                st.markdown("---")
                self._profilo_block_title("Per modello")
                
                stats_modello = df.groupby('versione_api').agg({
                    'total_cost_usd': ['sum', 'mean', 'count'],
                    'total_tokens': 'sum',
                    'prompt_tokens': 'sum',
                    'output_tokens': 'sum'
                }).round(6)
                
                stats_modello.columns = ['Costo Totale', 'Costo Medio', 'Chiamate', 'Token Totali', 'Token Input', 'Token Output']
                stats_modello = stats_modello.sort_values('Costo Totale', ascending=False)
                
                st.dataframe(stats_modello, width='stretch')
                
                # Tabella dettagliata (ultime 50 chiamate)
                st.markdown("---")
                self._profilo_block_title("Ultime chiamate")
                
                df_dettaglio = df.head(50)[[
                    'timestamp', 'versione_api', 'total_tokens', 
                    'prompt_tokens', 'output_tokens', 'total_cost_usd', 'successo'
                ]].copy()
                
                df_dettaglio['successo'] = df_dettaglio['successo'].map({1: '✅', 0: '❌'})
                df_dettaglio.columns = ['Data/Ora', 'Modello', 'Token Totali', 'Token Input', 'Token Output', 'Costo (USD)', 'Stato']
                df_dettaglio['Costo (EUR)'] = df_dettaglio['Costo (USD)'] * 0.92
                df_dettaglio['Costo (EUR)'] = df_dettaglio['Costo (EUR)'].apply(lambda x: f"€{x:.6f}")
                df_dettaglio = df_dettaglio[['Data/Ora', 'Modello', 'Token Totali', 'Token Input', 'Token Output', 'Costo (EUR)', 'Stato']]
                
                st.dataframe(df_dettaglio, width='stretch', hide_index=True)
                
                # Export dati
                st.markdown("---")
                if st.button("📥 Esporta Dati CSV", key="export_costi_csv_user"):
                    csv = df.to_csv(index=False)
                    st.download_button(
                        label="Scarica CSV",
                        data=csv,
                        file_name=f"costi_api_gemini_{datetime.now().strftime('%Y%m%d')}.csv",
                        mime="text/csv"
                    )
                
        except Exception as e:
            st.error(f"❌ Errore nel recupero dati: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
    def _get_user_data_completo(self, user_id):
        """Recupera tutti i dati utente dal database incluso i campi fiscali, sottoruolo, tipo_supervisore e footer_report"""
        try:
            self.auth._ensure_product_tier_column()
            self.auth._ensure_profilo_professionale_columns()
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT id, username, email, nome, cognome, struttura,
                           titolo_professionale, ordine_professionale, numero_iscrizione_ordine,
                           partita_iva, indirizzo_completo, telefono, pec, 
                           codice_fiscale, codice_destinatario, sottoruolo, tipo_supervisore,
                           luogo_nascita, data_nascita, citta_residenza,
                           COALESCE(app_access, 'clinica') as app_access,
                           product_tier, piano_abbonamento
                    FROM utenti
                    WHERE id = ?
                ''', (user_id,))
                row = cursor.fetchone()
                if row:
                    columns = [desc[0] for desc in cursor.description]
                    return dict(zip(columns, row))
                return None
        except Exception as e:
            st.error(f"❌ Errore nel recupero dati utente: {str(e)}")
            return None
    
    def _genera_pdf_informativa_paziente(self, user_id=None):
        """Genera PDF Informativa Privacy per Pazienti usando ReportLab"""
        try:
            from core.pdf_generator_reportlab import PDFGeneratorReportLab
            
            # Recupera dati utente loggato
            if user_id is None:
                user_id = st.session_state.user.get('user_id')
            
            user_data = self._get_user_data_completo(user_id)
            if not user_data:
                st.error("❌ Impossibile recuperare i dati utente")
                return None
            
            # Genera PDF con ReportLab
            generator = PDFGeneratorReportLab()
            return generator.genera_informativa_paziente(user_data)
            
        except Exception as e:
            st.error(f"❌ Errore nella generazione del PDF: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
            return None
    
    def _genera_pdf_modulo_consenso_ai(self, user_id=None):
        """Genera PDF Modulo Consenso AI usando ReportLab"""
        try:
            from core.pdf_generator_reportlab import PDFGeneratorReportLab
            
            # Recupera dati utente loggato
            if user_id is None:
                user_id = st.session_state.user.get('user_id')
            
            user_data = self._get_user_data_completo(user_id)
            if not user_data:
                st.error("❌ Impossibile recuperare i dati utente")
                return None
            
            # Genera PDF con ReportLab
            generator = PDFGeneratorReportLab()
            return generator.genera_modulo_consenso_ai(user_data)
            
        except Exception as e:
            st.error(f"❌ Errore nella generazione del PDF: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
            return None

    @staticmethod
    def _chunked_ids(paziente_ids, size=400):
        ids = [x for x in paziente_ids if x is not None]
        for i in range(0, len(ids), size):
            yield ids[i : i + size]

    def _count_pazienti_fase2_reali_senza_consenso_dati_sanitari(self, paziente_ids):
        """Partecipanti Fase 2 non sintetici, nell'insieme dato, senza riga consenso attiva dati_sanitari."""
        if not paziente_ids:
            return 0
        total = 0
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                for chunk in self._chunked_ids(paziente_ids):
                    ph = ",".join(["?"] * len(chunk))
                    cursor.execute(
                        f"""
                        SELECT COUNT(*) FROM pazienti p
                        WHERE p.id IN ({ph})
                          AND p.fase_progetto = 'Fase 2'
                          AND (p.dati_sintetici = 0 OR p.dati_sintetici IS NULL)
                          AND (p.data_eliminazione IS NULL)
                          AND NOT EXISTS (
                            SELECT 1 FROM consensi_pazienti c
                            WHERE c.paziente_id = p.id
                              AND c.revocato = 0
                              AND c.tipo_consenso = 'dati_sanitari'
                          )
                        """,
                        chunk,
                    )
                    row = cursor.fetchone()
                    total += int(row[0] if row else 0)
            return total
        except Exception:
            return 0

    def _fetch_consenzi_per_paziente_ids(self, paziente_ids, limit=2000):
        if not paziente_ids:
            return []
        rows_all = []
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                for chunk in self._chunked_ids(paziente_ids):
                    if len(rows_all) >= limit:
                        break
                    ph = ",".join(["?"] * len(chunk))
                    cursor.execute(
                        f"""
                        SELECT
                            paziente_id,
                            data_consenso,
                            versione_informativa,
                            tipo_consenso,
                            revocato,
                            data_revoca
                        FROM consensi_pazienti
                        WHERE paziente_id IN ({ph})
                        ORDER BY data_consenso DESC
                        """,
                        chunk,
                    )
                    rows_all.extend(cursor.fetchall())
            rows_all.sort(key=lambda r: (r[1] is None, r[1] or ""), reverse=True)
            return rows_all[:limit]
        except Exception:
            return []

    def _ids_pazienti_fase2_senza_consenso(self, paziente_ids, max_list=50):
        if not paziente_ids:
            return []
        out = []
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                for chunk in self._chunked_ids(paziente_ids):
                    ph = ",".join(["?"] * len(chunk))
                    cursor.execute(
                        f"""
                        SELECT p.id FROM pazienti p
                        WHERE p.id IN ({ph})
                          AND p.fase_progetto = 'Fase 2'
                          AND (p.dati_sintetici = 0 OR p.dati_sintetici IS NULL)
                          AND (p.data_eliminazione IS NULL)
                          AND NOT EXISTS (
                            SELECT 1 FROM consensi_pazienti c
                            WHERE c.paziente_id = p.id
                              AND c.revocato = 0
                              AND c.tipo_consenso = 'dati_sanitari'
                          )
                        ORDER BY p.id
                        """,
                        chunk,
                    )
                    for r in cursor.fetchall():
                        out.append(r[0])
                        if len(out) >= max_list:
                            return out
            return out
        except Exception:
            return []

    def _gdpr_avviso_consenzi_mancanti(self, user_id, user_data, subject_role, context):
        try:
            from models.pazienti import PazienteModel

            pm = PazienteModel(self.auth.db)
            tipo_sup = (user_data or {}).get("tipo_supervisore")
            pids = pm.get_pazienti_ids_per_registro_consenso(
                user_id, subject_role, tipo_sup
            )
            n = self._count_pazienti_fase2_reali_senza_consenso_dati_sanitari(pids)
            if n <= 0:
                return
            st.warning(
                f"**Consensi pazienti:** risultano **{n}** partecipante/i in **Fase 2** (dati reali) senza un consenso "
                "**dati_sanitari** registrato in App Clinica, tra i partecipanti di competenza di questo profilo. "
                "Apri la tab **📋 Registro consensi** per i dettagli."
            )
        except Exception:
            pass

    def _mostra_registro_consensi_utente(
        self,
        registro_user_id,
        registro_user_data,
        viewer_role,
        context="profilo_personale",
        subject_role=None,
    ):
        """Registro consensi filtrato ai soli pazienti accessibili al profilo (no dump globale)."""
        subject_role = subject_role or viewer_role
        if context == "gestione_utenti":
            st.caption(
                "Consensi archiviati in App Clinica relativi **solo ai partecipanti del profilo selezionato** "
                "(referente, operatore autorizzato o estensione accessi clinici consentita al ruolo). "
                "L’amministratore non visualizza l’intero registro del sistema."
            )
        else:
            st.caption(
                "Solo i consensi su partecipanti di cui sei **referente** o **operatore autorizzato** "
                "(e, se applicabile, gli altri accessi clinici previsti per il tuo ruolo)."
            )

        try:
            from models.pazienti import PazienteModel

            pm = PazienteModel(self.auth.db)
            tipo_sup = (registro_user_data or {}).get("tipo_supervisore")
            pids = pm.get_pazienti_ids_per_registro_consenso(
                registro_user_id, subject_role, tipo_sup
            )
        except Exception as e:
            st.error(f"❌ Impossibile determinare i partecipenti per il registro: {e}")
            return

        if not pids:
            st.info(
                "ℹ️ Nessun partecipente associato a questo profilo per cui mostrare consensi. "
                "Se sei amministratore senza pazienti come referente, il registro resta vuoto di proposito."
            )
            return

        n_manc = self._count_pazienti_fase2_reali_senza_consenso_dati_sanitari(pids)
        if n_manc > 0:
            ids_manc = self._ids_pazienti_fase2_senza_consenso(pids, max_list=30)
            st.error(
                f"**{n_manc}** partecipante/i Fase 2 (dati reali) **senza** consenso **dati_sanitari** registrato."
            )
            if ids_manc:
                shown = ", ".join(str(x) for x in ids_manc)
                if n_manc > len(ids_manc):
                    st.caption(
                        f"ID senza consenso registrato (primi {len(ids_manc)} di {n_manc}): {shown}"
                    )
                else:
                    st.caption(f"ID senza consenso registrato: {shown}")
            st.caption(
                "Registra il consenso secondo le procedure dello studio (es. modulo cartaceo / portale anagrafica) "
                "e assicurati che risulti in `consensi_pazienti` dopo la sincronizzazione."
            )
        else:
            st.success(
                "✅ Per i partecipanti Fase 2 (reali) nel tuo ambito risulta presente un consenso **dati_sanitari**."
            )

        rows = self._fetch_consenzi_per_paziente_ids(pids)
        if not rows:
            st.info("ℹ️ Nessuna riga in `consensi_pazienti` per i partecipenti di questo ambito.")
            return

        df = pd.DataFrame(
            rows,
            columns=[
                "ID Paziente",
                "Data Consenso",
                "Versione Informativa",
                "Tipo Consenso",
                "Revocato",
                "Data Revoca",
            ],
        )

        def _fmt_ts_cell(x):
            if x is None or (isinstance(x, str) and not str(x).strip()):
                return ""
            t = pd.to_datetime(x, errors="coerce")
            if pd.isna(t):
                return ""
            return t.strftime("%d/%m/%Y %H:%M")

        df["Data Consenso"] = df["Data Consenso"].apply(_fmt_ts_cell)
        df["Data Revoca"] = df["Data Revoca"].apply(_fmt_ts_cell)
        df["Revocato"] = df["Revocato"].apply(lambda x: "Sì" if x else "No")

        st.dataframe(df, width="stretch", hide_index=True)
        st.caption(f"Righe mostrate: {len(df)} (ambito profilo, max 2000).")

    def _genera_pdf_integrazione_registro_trattamenti(
        self,
        user_id=None,
        firma_titolare_png=None,
        data_firma_iso=None,
        firma_testuale=None,
    ):
        """Genera PDF Integrazione al Registro dei Trattamenti.

        Se `firma_titolare_png` è valorizzato, la firma è incorporata sotto «Firma Titolare»
        (stesso schema Nomina / contratti con firma su schermo).
        """
        try:
            # Recupera dati utente loggato (Titolare) se non specificato
            if user_id is None:
                user_id = st.session_state.user.get('user_id')
            
            # Recupera dati completi del titolare per eventuale uso futuro
            user_data = self._get_user_data_completo(user_id) if user_id else None
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
            import io
            import os
            from datetime import datetime
            
            buffer = io.BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4,
                                   leftMargin=2*cm, rightMargin=2*cm,
                                   topMargin=2*cm, bottomMargin=2*cm)
            
            # Logo aNETomy piccolo per footer (in basso a destra)
            logo_anetomy_path = "logo_anetomy_W.png"
            logo_anetomy_img = None
            if os.path.exists(logo_anetomy_path):
                try:
                    logo_anetomy_img = Image(logo_anetomy_path, width=1.2*cm, height=0.6*cm)
                except Exception as e:
                    print(f"⚠️ Errore caricamento logo aNETomy: {e}")
            
            styles = getSampleStyleSheet()
            story = []
            
            # Titolo
            title_style = ParagraphStyle(
                'Title',
                parent=styles['Heading1'],
                fontSize=16,
                textColor=colors.HexColor('#1f2937'),
                spaceAfter=20,
                alignment=TA_CENTER,
                fontName='Helvetica-Bold'
            )
            story.append(Paragraph("INTEGRAZIONE AL REGISTRO DEI TRATTAMENTI", title_style))
            story.append(Paragraph("Trattamento Dati Sanitari mediante Intelligenza Artificiale", styles['Normal']))
            story.append(Spacer(1, 20))
            
            # Data documento (formato richiesto: 09/01/2026)
            data_doc = "09/01/2026"
            
            # Contenuto - Versione corretta e allineata con Manuale Privacy v1.3
            content = [
                ("<b>1. Descrizione del Trattamento</b>",
                 "Il presente documento integra il Registro dei Trattamenti di The Anatomical Network APS (Titolare del Trattamento) ai sensi dell'Art. 30 GDPR, descrivendo il trattamento dei dati sanitari mediante sistemi di Intelligenza Artificiale (IA) per finalità ESCLUSIVAMENTE di ricerca scientifica tramite piattaforma aNETomy Clinic AI - Progetto di Ricerca Scientifica."),
                ("<b>2. Finalità del Trattamento</b>",
                 "Analisi automatica dei colloqui clinici, generazione di codici diagnostici (ICD-11/ICF), identificazione di disfunzioni somatiche, rilevamento di red flags clinici, supporto alla diagnosi e alla pianificazione terapeutica mediante AI con <b>validazione obbligatoria del professionista sanitario (human-in-the-loop)</b>."),
                ("<b>3. Categorie di Dati Trattati</b>",
                 "- Dati sanitari e clinici (anamnesi, esame obiettivo, diagnosi, prescrizioni)<br/>- Dati anagrafici anonimizzati (PII rimosse localmente prima dell'invio)<br/>- Dati antropometrici in forma aggregata (età range, peso/altezza generalizzati)<br/>- Dati temporali relativizzati (date convertite in riferimenti relativi)"),
                ("<b>4. Flusso AI e Anonimizzazione Local-First</b>",
                 "Il flusso di elaborazione AI prevede:<br/>(1) Raccolta dati dalla valutazione SOAP (partecipante alla ricerca)<br/>(2) <b>Anonimizzazione locale automatica sulla VPS OVH situata a Roubaix, Francia (UE)</b> mediante PrivacyAnonymizer (software proprietario gestito da The Anatomical Network APS - Titolare del Trattamento) - rimozione completa PII prima dell'invio<br/>(3) Invio dati <b>esclusivamente anonimizzati</b> a Google Gemini API tramite <b>API Key personale del Ricercatore/Fisioterapista (modello BYOK)</b><br/>(4) Elaborazione AI in regione EU (configurazione responsabilità ricercatore)<br/>(5) Restituzione risultati anonimizzati<br/>(6) <b>Validazione obbligatoria ricercatore</b> (human-in-the-loop) prima salvataggio<br/>(7) Audit log senza conservazione contenuti"),
                ("<b>5. Modello BYOK (Bring Your Own Key) e Responsabilità</b>",
                 "Il sistema utilizza modello 'Bring Your Own Key' (BYOK):<br/>- Il ricercatore/fisioterapista utilizza la propria API Key di Google Cloud Vertex AI<br/>- L'account Google Cloud è di proprietà e sotto responsabilità esclusiva del Ricercatore<br/>- Il Ricercatore DEVE configurare <b>Data Residency EU (europe-west3/europe-west4)</b> seguendo Guida Tecnica fornita<br/>- The Anatomical Network APS fornisce software anonimizzazione e istruzioni, ma NON può configurare account Google Cloud del Ricercatore<br/>- Calcolo IA avviene nel progetto Google Cloud personale del ricercatore"),
                ("<b>6. Base Giuridica - RICERCA SCIENTIFICA</b>",
                 "- Art. 6(1)(e) GDPR: Interesse pubblico (ricerca scientifica)<br/>- Art. 9(2)(i) GDPR: Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)<br/>- Art. 9(2)(a) GDPR: <b>Consenso esplicito del partecipante alla ricerca</b> per trattamento dati sanitari mediante AI<br/>- Art. 22 GDPR: Garanzia intervento umano (validazione obbligatoria ricercatore)"),
                ("<b>7. Conservazione - RICERCA SCIENTIFICA</b>",
                 "- Dati identificativi: Durata progetto di ricerca + 5 anni (max) per eventuali analisi post-hoc<br/>- Dati anonimizzati: Possono essere conservati indefinitamente per finalità di ricerca scientifica futura<br/>- Log Google: 55 giorni (policy Google per monitoraggio abusi)"),
                ("<b>8. Misure di Sicurezza e Controlli Tecnici</b>",
                 "- <b>Anonimizzazione local-first</b> sulla VPS OVH Roubaix, Francia (UE)<br/>- <b>Validazione obbligatoria professionista</b> (human-in-the-loop) con controllo software<br/>- <b>Separazione API Key-Risposta</b>: API Key salvata separatamente, mai con risposta<br/>- <b>Crittografia</b>: HTTPS/TLS 1.2+, AES-256 per dati a riposo<br/>- <b>Audit log</b>: Registrazione chiamate senza contenuti<br/>- <b>Verifica consenso</b>: Blocco elaborazione se consenso non valido<br/>- <b>System instructions</b>: Istruzioni privacy configurate per AI<br/>- <b>Zero-Persistence</b>: API Key usata solo per chiamata, non associata a risposta<br/>- <b>Reminder configurazione</b>: Alert sistema per configurazione Data Residency EU<br/><br/><b>Note Specifiche per Brevetto</b>: L'algoritmo di anonimizzazione local-first rappresenta asset tecnologico fondamentale e punto chiave per protezione brevettuale."),
            ]
            
            # Aggiungi data e allegato PRIMA del contenuto
            story.append(Spacer(1, 20))
            story.append(Paragraph(f"<b>Data documento:</b> {data_doc}", styles['Normal']))
            story.append(Spacer(1, 20))
            
            # Aggiungi contenuto
            for title, text in content:
                story.append(Spacer(1, 15))
                story.append(Paragraph(title, styles['Heading3']))
                story.append(Paragraph(text, styles['Normal']))
            
            # Aggiungi allegato e firme DOPO il contenuto
            story.append(Spacer(1, 30))
            story.append(Paragraph("<b>Allegato:</b> Manuale Privacy completo aNETomy Clinic AI v1.3 (9 Gennaio 2026)", styles['Normal']))
            story.append(Spacer(1, 30))
            if firma_titolare_png:
                story.append(Paragraph("<b>Firma Titolare</b> (sottoscritta su schermo):", styles['Normal']))
                story.append(Spacer(1, 8))
                _ft_i = (firma_testuale or "").strip()
                if _ft_i:
                    from xml.sax.saxutils import escape

                    story.append(
                        Paragraph(
                            f"<b>Firmatario (nome e cognome, leggibile):</b> {escape(_ft_i)}",
                            styles["Normal"],
                        )
                    )
                    story.append(Spacer(1, 6))
                try:
                    _sig_buf = io.BytesIO(firma_titolare_png)
                    _sig_buf.seek(0)
                    sig_flow = Image(
                        _sig_buf,
                        width=6 * cm,
                        height=2.5 * cm,
                        kind="proportional",
                    )
                    story.append(sig_flow)
                except Exception as ex:
                    story.append(
                        Paragraph(
                            f"<i>Impossibile incorporare l'immagine firma: {ex}</i>",
                            styles["Normal"],
                        )
                    )
                if data_firma_iso:
                    story.append(Spacer(1, 8))
                    story.append(
                        Paragraph(
                            f"<i>Data/ora registrazione firma: {data_firma_iso}</i>",
                            styles["Normal"],
                        )
                    )
                story.append(Spacer(1, 15))
                story.append(
                    Paragraph(
                        "<b>Firma Responsabile (The Anatomical Network APS):</b> _________________________ <b>Data:</b> ____",
                        styles['Normal'],
                    )
                )
            else:
                story.append(Paragraph("Firma Titolare: _________________________ Data: ____", styles['Normal']))
                story.append(Spacer(1, 10))
                story.append(Paragraph("Firma Responsabile: _________________________ Data: ____", styles['Normal']))
            
            # Funzione per header e footer con logo aNETomy in basso a destra
            def make_header_footer(logo_img):
                def header_footer(canvas, doc):
                    canvas.saveState()
                    page_width = A4[0]
                    page_height = A4[1]
                    right_margin = 2*cm
                    bottom_margin = 2*cm
                    
                    # FOOTER: Logo aNETomy piccolo in basso a destra con data e orario
                    try:
                        logo_width = 1.2*cm
                        logo_height = 0.6*cm
                        
                        # Data e orario di stampa
                        today = datetime.now().strftime("%d/%m/%Y %H:%M")
                        canvas.setFont('Helvetica-Oblique', 8)
                        canvas.setFillColor(colors.HexColor('#6b7280'))
                        text_width = canvas.stringWidth(today, 'Helvetica-Oblique', 8)
                        
                        # Posiziona data a destra, poi logo accanto (se disponibile)
                        if logo_img:
                            x_text = page_width - right_margin - text_width - logo_width - 0.2*cm
                            y_bottom = bottom_margin - 0.3*cm
                            y_text = y_bottom + (logo_height / 2) - 0.1*cm
                            
                            # Disegna prima la data, poi il logo
                            canvas.drawString(x_text, y_text, today)
                            try:
                                logo_img.drawOn(canvas, x_text + text_width + 0.2*cm, y_bottom)
                            except Exception as e:
                                print(f"⚠️ Errore disegno logo aNETomy: {e}")
                        else:
                            # Solo data se logo non disponibile
                            x_text = page_width - right_margin - text_width
                            y_text = bottom_margin
                            canvas.drawString(x_text, y_text, today)
                    except Exception as e:
                        print(f"⚠️ Errore disegno footer: {e}")
                        # Fallback: solo data
                        try:
                            today = datetime.now().strftime("%d/%m/%Y %H:%M")
                            canvas.setFont('Helvetica-Oblique', 8)
                            canvas.setFillColor(colors.HexColor('#6b7280'))
                            text_width = canvas.stringWidth(today, 'Helvetica-Oblique', 8)
                            x_text = page_width - right_margin - text_width
                            y_text = bottom_margin
                            canvas.drawString(x_text, y_text, today)
                        except:
                            pass
                    
                    canvas.restoreState()
                return header_footer
            
            header_footer_func = make_header_footer(logo_anetomy_img)
            doc.onFirstPage = header_footer_func
            doc.onLaterPages = header_footer_func
            
            doc.build(story)
            buffer.seek(0)
            return buffer.getvalue()
            
        except Exception as e:
            st.error(f"❌ Errore nella generazione del PDF: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
            return None
    
    def _genera_pdf_nomina_incaricato(self, user_id=None):
        """Genera PDF Nomina come Incaricato del Trattamento (Art. 29 GDPR) usando ReportLab"""
        try:
            from core.pdf_generator_reportlab import PDFGeneratorReportLab
            
            # Recupera dati utente loggato (Ricercatore/Incaricato)
            if user_id is None:
                user_id = st.session_state.user.get('user_id')
            
            user_data = self._get_user_data_completo(user_id)
            if not user_data:
                st.error("❌ Impossibile recuperare i dati utente")
                return None
            
            # Genera PDF con ReportLab
            generator = PDFGeneratorReportLab()
            return generator.genera_nomina_incaricato(user_data)
            
        except Exception as e:
            st.error(f"❌ Errore nella generazione del PDF: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
            return None
    
    def _genera_pdf_nomina_responsabile(self, user_id=None):
        """DEPRECATO - Usa _genera_pdf_nomina_incaricato() invece. Mantenuto per retrocompatibilità."""
        return self._genera_pdf_nomina_incaricato(user_id)
    
    def _genera_pdf_informativa_estesa_art13(self, user_id=None):
        """Genera PDF Informativa Estesa Art. 13 GDPR usando ReportLab"""
        try:
            from core.pdf_generator_reportlab import PDFGeneratorReportLab
            
            # Recupera dati utente loggato
            if user_id is None:
                user_id = st.session_state.user.get('user_id')
            
            user_data = self._get_user_data_completo(user_id)
            if not user_data:
                st.error("❌ Impossibile recuperare i dati utente")
                return None
            
            # Genera PDF con ReportLab
            generator = PDFGeneratorReportLab()
            return generator.genera_informativa_estesa_art13(user_data)
            
        except Exception as e:
            st.error(f"❌ Errore nella generazione del PDF: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
            return None
    
    def _genera_pdf_manuale_privacy(self, manuale_content):
        """Genera PDF del Manuale di Gestione Privacy da Markdown"""
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image
            from reportlab.lib import colors
            from reportlab.lib.units import cm
            from reportlab.lib.enums import TA_LEFT, TA_CENTER
            import io
            import os
            import re
            from datetime import datetime
            
            buffer = io.BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4,
                                   leftMargin=2*cm, rightMargin=2*cm,
                                   topMargin=2*cm, bottomMargin=2*cm)
            
            # Logo aNETomy piccolo per footer (in basso a destra)
            logo_anetomy_path = "logo_anetomy_W.png"
            logo_anetomy_img = None
            if os.path.exists(logo_anetomy_path):
                try:
                    logo_anetomy_img = Image(logo_anetomy_path, width=1.2*cm, height=0.6*cm)
                except Exception as e:
                    print(f"⚠️ Errore caricamento logo aNETomy: {e}")
            
            styles = getSampleStyleSheet()
            story = []
            
            # Stili personalizzati
            title_style = ParagraphStyle(
                'Title',
                parent=styles['Heading1'],
                fontSize=18,
                textColor=colors.HexColor('#1f2937'),
                spaceAfter=12,
                alignment=TA_CENTER,
                fontName='Helvetica-Bold'
            )
            
            h1_style = ParagraphStyle(
                'H1',
                parent=styles['Heading1'],
                fontSize=16,
                textColor=colors.HexColor('#1f2937'),
                spaceAfter=10,
                spaceBefore=12,
                fontName='Helvetica-Bold'
            )
            
            h2_style = ParagraphStyle(
                'H2',
                parent=styles['Heading2'],
                fontSize=14,
                textColor=colors.HexColor('#374151'),
                spaceAfter=8,
                spaceBefore=10,
                fontName='Helvetica-Bold'
            )
            
            h3_style = ParagraphStyle(
                'H3',
                parent=styles['Heading3'],
                fontSize=12,
                textColor=colors.HexColor('#4b5563'),
                spaceAfter=6,
                spaceBefore=8,
                fontName='Helvetica-Bold'
            )
            
            # Parsa il contenuto Markdown in modo semplificato
            lines = manuale_content.split('\n')
            current_paragraph = []
            
            for line in lines:
                line_orig = line
                line = line.strip()
                
                if not line:
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        # Converti markdown base
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        text = re.sub(r'__(.+?)__', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    continue
                
                # Titoli
                if line.startswith('# '):
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    story.append(Paragraph(line[2:], title_style))
                    story.append(Spacer(1, 12))
                elif line.startswith('## '):
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    story.append(Paragraph(line[3:], h1_style))
                    story.append(Spacer(1, 8))
                elif line.startswith('### '):
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    story.append(Paragraph(line[4:], h2_style))
                    story.append(Spacer(1, 6))
                elif line.startswith('#### '):
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    story.append(Paragraph(line[5:], h3_style))
                    story.append(Spacer(1, 4))
                elif line.startswith('---'):
                    if current_paragraph:
                        text = ' '.join(current_paragraph)
                        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                        para = Paragraph(text, styles['Normal'])
                        story.append(para)
                        current_paragraph = []
                    story.append(Spacer(1, 12))
                else:
                    current_paragraph.append(line_orig)
            
            # Aggiungi ultimo paragrafo
            if current_paragraph:
                text = ' '.join(current_paragraph)
                text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
                para = Paragraph(text, styles['Normal'])
                story.append(para)
            
            # Funzione per header e footer con logo aNETomy in basso a destra
            def make_header_footer(logo_img):
                def header_footer(canvas, doc):
                    canvas.saveState()
                    page_width = A4[0]
                    page_height = A4[1]
                    right_margin = 2*cm
                    bottom_margin = 2*cm
                    
                    # FOOTER: Logo aNETomy piccolo in basso a destra con data e orario
                    if logo_img:
                        try:
                            logo_width = 1.2*cm
                            logo_height = 0.6*cm
                            
                            # Data e orario di stampa
                            today = datetime.now().strftime("%d/%m/%Y %H:%M")
                            canvas.setFont('Helvetica-Oblique', 8)
                            canvas.setFillColor(colors.HexColor('#6b7280'))
                            text_width = canvas.stringWidth(today, 'Helvetica-Oblique', 8)
                            
                            # Posiziona data a destra, poi logo accanto
                            x_text = page_width - right_margin - text_width - logo_width - 0.2*cm
                            y_bottom = bottom_margin - 0.3*cm
                            y_text = y_bottom + (logo_height / 2) - 0.1*cm
                            
                            # Disegna prima la data, poi il logo
                            canvas.drawString(x_text, y_text, today)
                            logo_img.drawOn(canvas, x_text + text_width + 0.2*cm, y_bottom)
                        except Exception as e:
                            print(f"⚠️ Errore disegno logo aNETomy: {e}")
                    
                    canvas.restoreState()
                return header_footer
            
            header_footer_func = make_header_footer(logo_anetomy_img)
            doc.onFirstPage = header_footer_func
            doc.onLaterPages = header_footer_func
            
            doc.build(story)
            buffer.seek(0)
            return buffer.getvalue()
            
        except Exception as e:
            print(f"❌ Errore nella generazione del PDF del manuale: {str(e)}")
            import traceback
            print(traceback.format_exc())
            return None
    
    def _mostra_integrazione_registro_stampabile(self):
        """Mostra Integrazione Registro Trattamenti in formato HTML stampabile"""
        from datetime import datetime
        
        html_content = f"""
        <style>
        @media print {{
            @page {{ size: A4; margin: 20mm; }}
            body {{ margin: 0; padding: 0; }}
            .no-print, header, footer, nav, aside, .stApp, .stButton, button, 
            [data-testid="stHeader"], [data-testid="stSidebar"] {{
                display: none !important;
            }}
            .modulo-container {{ 
                max-width: 100%; margin: 0; padding: 0;
                font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.6;
            }}
        }}
        @media screen {{
            .modulo-container {{
                background: white; padding: 30px; border: 1px solid #ddd;
                border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                max-width: 800px; margin: 0 auto;
            }}
        }}
        .modulo-container {{
            font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.6;
        }}
        .titolo {{ text-align: center; font-size: 18pt; font-weight: bold; margin-bottom: 10px; }}
        .sezione {{ margin-top: 20px; margin-bottom: 15px; }}
        .sezione-titolo {{ font-size: 14pt; font-weight: bold; margin-bottom: 8px; }}
        .sezione-testo {{ text-align: justify; margin-bottom: 15px; }}
        </style>
        <div class="modulo-container">
            <div class="titolo">INTEGRAZIONE AL REGISTRO DEI TRATTAMENTI</div>
            <div style="text-align: center; margin-bottom: 10px;">Trattamento Dati Sanitari mediante Intelligenza Artificiale</div>
            <div style="text-align: center; margin-bottom: 30px; font-weight: bold;">Data documento: 09/01/2026</div>
            
            <div class="sezione">
                <div class="sezione-titolo">1. Descrizione del Trattamento</div>
                <div class="sezione-testo">
                    Il presente documento integra il Registro dei Trattamenti del Professionista Sanitario/Titolare del Trattamento ai sensi dell'Art. 30 GDPR, 
                    descrivendo il trattamento dei dati sanitari mediante sistemi di Intelligenza Artificiale (IA) per l'analisi clinica assistita tramite piattaforma aNETomy Clinic AI.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">2. Finalità del Trattamento</div>
                <div class="sezione-testo">
                    Analisi automatica dei colloqui clinici, generazione di codici diagnostici (ICD-11/ICF), identificazione di disfunzioni somatiche, 
                    rilevamento di red flags clinici, supporto alla diagnosi e alla pianificazione terapeutica mediante AI con 
                    <strong>validazione obbligatoria del professionista sanitario (human-in-the-loop)</strong>.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">3. Categorie di Dati Trattati</div>
                <div class="sezione-testo">
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li>Dati sanitari e clinici (anamnesi, esame obiettivo, diagnosi, prescrizioni)</li>
                        <li>Dati anagrafici anonimizzati (PII rimosse localmente prima dell'invio)</li>
                        <li>Dati antropometrici in forma aggregata (età range, peso/altezza generalizzati)</li>
                        <li>Dati temporali relativizzati (date convertite in riferimenti relativi)</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">4. Flusso AI e Anonimizzazione Local-First</div>
                <div class="sezione-testo">
                    Il flusso di elaborazione AI prevede:<br/>
                    (1) Raccolta dati dal colloquio clinico<br/>
                    (2) <strong>Anonimizzazione locale automatica sulla VPS OVH situata a Roubaix, Francia (UE)</strong> mediante PrivacyAnonymizer 
                    (software proprietario gestito da The Anatomical Network APS - Titolare del Trattamento) - rimozione completa PII prima dell'invio<br/>
                    (3) Invio dati <strong>esclusivamente anonimizzati</strong> a Google Gemini API tramite <strong>API Key personale del Ricercatore/Fisioterapista (modello BYOK)</strong><br/>
                    (4) Elaborazione AI in regione EU (configurazione responsabilità ricercatore)<br/>
                    (5) Restituzione risultati anonimizzati<br/>
                    (6) <strong>Validazione obbligatoria professionista</strong> (human-in-the-loop) prima salvataggio<br/>
                    (7) Audit log senza conservazione contenuti
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">5. Modello BYOK (Bring Your Own Key) e Responsabilità</div>
                <div class="sezione-testo">
                    Il sistema utilizza modello 'Bring Your Own Key' (BYOK):<br/>
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li>Il professionista sanitario (Titolare) utilizza la propria API Key di Google Cloud Vertex AI</li>
                        <li>L'account Google Cloud è di proprietà e sotto responsabilità esclusiva del Medico</li>
                        <li>Il Medico DEVE configurare <strong>Data Residency EU (europe-west3/europe-west4)</strong> seguendo Guida Tecnica fornita</li>
                        <li>The Anatomical Network APS fornisce software anonimizzazione e istruzioni, ma NON può configurare account Google Cloud del Medico</li>
                        <li>Calcolo IA avviene nel progetto Google Cloud personale del professionista</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">6. Base Giuridica</div>
                <div class="sezione-testo">
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li>Art. 6(1)(e) GDPR: Interesse pubblico (ricerca scientifica)</li>
                        <li>Art. 9(2)(i) GDPR: Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)</li>
                        <li>Art. 9(2)(a) GDPR: <strong>Consenso esplicito del partecipante alla ricerca</strong> per trattamento dati sanitari mediante AI</li>
                        <li>Art. 22 GDPR: Garanzia intervento umano (validazione obbligatoria ricercatore)</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">7. Conservazione</div>
                <div class="sezione-testo">
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li>Dati identificativi: Durata progetto di ricerca + 5 anni (max) per eventuali analisi post-hoc</li>
                        <li>Dati anonimizzati: Possono essere conservati indefinitamente per finalità di ricerca scientifica futura</li>
                        <li>Log Google: 55 giorni (policy Google per monitoraggio abusi)</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8. Misure di Sicurezza e Controlli Tecnici</div>
                <div class="sezione-testo">
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li><strong>Anonimizzazione local-first</strong> sulla VPS OVH Roubaix, Francia (UE)</li>
                        <li><strong>Validazione obbligatoria professionista</strong> (human-in-the-loop) con controllo software</li>
                        <li><strong>Separazione API Key-Risposta</strong>: API Key salvata separatamente, mai con risposta</li>
                        <li><strong>Crittografia</strong>: HTTPS/TLS 1.2+, AES-256 per dati a riposo</li>
                        <li><strong>Audit log</strong>: Registrazione chiamate senza contenuti</li>
                        <li><strong>Verifica consenso</strong>: Blocco elaborazione se consenso non valido</li>
                        <li><strong>System instructions</strong>: Istruzioni privacy configurate per AI</li>
                        <li><strong>Zero-Persistence</strong>: API Key usata solo per chiamata, non associata a risposta</li>
                        <li><strong>Reminder configurazione</strong>: Alert sistema per configurazione Data Residency EU</li>
                    </ul>
                    <div style="margin-top: 15px; padding: 10px; background-color: #f0f9ff; border-left: 3px solid #0284c7;">
                        <strong>Note Specifiche per Brevetto</strong>: L'algoritmo di anonimizzazione local-first rappresenta asset tecnologico fondamentale e punto chiave per protezione brevettuale.
                    </div>
                </div>
            </div>
            
            <div style="margin-top: 40px;">
                <div style="margin-bottom: 20px;">
                    <strong>Allegato:</strong> Manuale Privacy completo aNETomy Clinic AI v1.3 (9 Gennaio 2026)
                </div>
                <div style="margin-top: 30px;">
                    <strong>Firma Titolare:</strong> _________________________ <strong>Data:</strong> ____
                </div>
                <div style="margin-top: 15px;">
                    <strong>Firma Responsabile:</strong> _________________________ <strong>Data:</strong> ____
                </div>
            </div>
        </div>
        """
        
        st.markdown(html_content, unsafe_allow_html=True)
    
    def _mostra_nomina_responsabile_stampabile(self):
        """Mostra Nomina Responsabile in formato HTML stampabile"""
        from datetime import datetime
        from core.pdf_template_helper import PDFTemplateHelper
        
        # Recupera dati utente loggato (Titolare)
        user_id = st.session_state.user.get('user_id')
        user_data = self._get_user_data_completo(user_id) if user_id else None
        
        # Prepara dati titolare usando lo stesso helper dei PDF
        helper = PDFTemplateHelper()
        titolare = helper.prepare_titolare_context(user_data) if user_data else {
            'nome_completo': '_________________________',
            'indirizzo': '_________________________',
            'partita_iva': '_________________________',
            'codice_fiscale': '_________________________',
            'telefono': '_________________________',
            'pec': '_________________________',
            'codice_destinatario': '_________________________'
        }
        
        # Costruisci stringa dati titolare
        titolare_html = f"{titolare['nome_completo']}"
        if titolare.get('indirizzo'):
            titolare_html += f"<br/>{titolare['indirizzo']}"
        if titolare.get('partita_iva'):
            titolare_html += f"<br/>P.IVA: {titolare['partita_iva']}"
        if titolare.get('codice_fiscale'):
            titolare_html += f"<br/>Codice Fiscale: {titolare['codice_fiscale']}"
        if titolare.get('telefono'):
            titolare_html += f"<br/>Telefono: {titolare['telefono']}"
        if titolare.get('pec'):
            titolare_html += f"<br/>PEC: {titolare['pec']}"
        if titolare.get('codice_destinatario'):
            titolare_html += f"<br/>Codice Destinatario: {titolare['codice_destinatario']}"
        
        html_content = """
        <style>
        @media print {{
            @page {{ size: A4; margin: 20mm; }}
            body {{ margin: 0; padding: 0; }}
            .no-print, header, footer, nav, aside, .stApp, .stButton, button, 
            [data-testid="stHeader"], [data-testid="stSidebar"] {{
                display: none !important;
            }}
            .modulo-container {{ 
                max-width: 100%; margin: 0; padding: 0;
                font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.6;
            }}
        }}
        @media screen {{
            .modulo-container {{
                background: white; padding: 30px; border: 1px solid #ddd;
                border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                max-width: 800px; margin: 0 auto;
            }}
        }}
        .modulo-container {{
            font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.8;
        }}
        .titolo {{ text-align: center; font-size: 18pt; font-weight: bold; margin-bottom: 10px; }}
        .sezione {{ margin-top: 20px; margin-bottom: 15px; }}
        .sezione-titolo {{ font-size: 14pt; font-weight: bold; margin-bottom: 10px; }}
        .campo-compilazione {{
            border-bottom: 1px solid #000;
            min-width: 280px;
            display: inline-block;
            margin-left: 8px;
            min-height: 22px;
            vertical-align: bottom;
            padding: 0 4px 2px 4px;
        }}
        </style>
        <div class="modulo-container">
            <div class="titolo">NOMINA A RESPONSABILE DEL TRATTAMENTO</div>
            <div style="text-align: center; margin-bottom: 30px;">ai sensi dell'Art. 28 GDPR</div>
            
            <div class="sezione">
                <div class="sezione-titolo">IL TITOLARE DEL TRATTAMENTO</div>
                <div>""" + titolare_html + """</div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">NOMINA COME RESPONSABILE DEL TRATTAMENTO</div>
                <div>The Anatomical Network APS<br/>Ruolo: Gestore dell'infrastruttura tecnologica e della VPS</div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">OGGETTO DELLA NOMINA</div>
                <div>
                    Il Responsabile è incaricato di fornire la piattaforma software aNETomy Clinic AI per il trattamento dei dati sanitari 
                    dei pazienti del Titolare, limitatamente alle funzionalità di elaborazione mediante Intelligenza Artificiale.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">OBBLIGHI DEL RESPONSABILE</div>
                <div>
                    Il Responsabile (The Anatomical Network APS) si impegna a: (1) Processare i dati solo su istruzioni del Titolare; 
                    (2) <strong>Fornire e gestire il software di anonimizzazione locale sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</strong> (asset tecnologico fondamentale per il brevetto) che esegue l'anonimizzazione dei dati prima dell'invio a servizi AI esterni; 
                    (3) Garantire che l'anonimizzazione local-first avvenga sulla VPS OVH situata a Roubaix, Francia (Unione Europea) prima che qualsiasi dato lasci il sistema; 
                    (4) Fornire istruzioni tecniche complete per la configurazione Google Cloud; 
                    (5) Non utilizzare i dati per finalità diverse; 
                    (6) Assicurare misure di sicurezza tecniche e organizzative; 
                    (7) Non trasferire dati a terzi senza autorizzazione; 
                    (8) <strong>Implementare e mantenere sistema di validazione obbligatoria professionista (human-in-the-loop)</strong> ai sensi dell'Art. 22 GDPR; 
                    (9) <strong>Garantire separazione API Key-Risposta (Zero-Persistence Policy)</strong> - API Key salvata separatamente, mai con risultati; 
                    (10) <strong>Mantenere audit trail completo della validazione umana</strong> con registrazione di chi ha validato e quando.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">DURATA</div>
                <div>
                    La presente nomina ha durata indeterminata, salvo revoca da parte del Titolare con preavviso di 30 giorni.
                </div>
            </div>
            
            <div style="margin-top: 40px;">
                <div style="margin-bottom: 30px;">
                    <strong>Firma Titolare:</strong> <span class="campo-compilazione">&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
                    <strong>Data:</strong> <span class="campo-compilazione" style="min-width: 120px;">&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
                </div>
                <div style="margin-bottom: 30px;">
                    <strong>Firma Responsabile:</strong> <span class="campo-compilazione">&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
                    <strong>Data:</strong> <span class="campo-compilazione" style="min-width: 120px;">&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;</span>
                </div>
            </div>
            
            <div style="text-align: right; font-style: italic; margin-top: 30px; font-size: 10pt;">
                Documento generato il 05/01/2026
            </div>
        </div>
        """
        
        st.markdown(html_content, unsafe_allow_html=True)
    
    def _mostra_informativa_estesa_stampabile(self):
        """Mostra Informativa Estesa Art. 13 in formato HTML stampabile con dettagli anonimizzazione"""
        from datetime import datetime
        from core.pdf_template_helper import PDFTemplateHelper
        
        # Recupera dati utente loggato (Titolare)
        user_id = st.session_state.user.get('user_id')
        user_data = self._get_user_data_completo(user_id) if user_id else None
        
        # Prepara dati titolare usando lo stesso helper dei PDF
        helper = PDFTemplateHelper()
        titolare = helper.prepare_titolare_context(user_data) if user_data else {
            'nome_completo': '_________________________',
            'indirizzo': '_________________________',
            'partita_iva': '_________________________',
            'codice_fiscale': '_________________________',
            'telefono': '_________________________',
            'pec': '_________________________',
            'codice_destinatario': '_________________________'
        }
        
        # Costruisci stringa dati titolare
        titolare_html = f"{titolare['nome_completo']}"
        if titolare.get('indirizzo'):
            titolare_html += f"<br/>{titolare['indirizzo']}"
        if titolare.get('partita_iva'):
            titolare_html += f"<br/>P.IVA: {titolare['partita_iva']}"
        if titolare.get('codice_fiscale'):
            titolare_html += f"<br/>Codice Fiscale: {titolare['codice_fiscale']}"
        if titolare.get('telefono'):
            titolare_html += f"<br/>Telefono: {titolare['telefono']}"
        if titolare.get('pec'):
            titolare_html += f"<br/>PEC: {titolare['pec']}"
        if titolare.get('codice_destinatario'):
            titolare_html += f"<br/>Codice Destinatario: {titolare['codice_destinatario']}"
        
        # Stringa per contatti (sezione 9)
        contatti_html = f"{titolare['nome_completo']}"
        if titolare.get('indirizzo'):
            contatti_html += f"<br/>{titolare['indirizzo']}"
        if titolare.get('telefono'):
            contatti_html += f"<br/>Telefono: {titolare['telefono']}"
        if titolare.get('pec'):
            contatti_html += f"<br/>PEC: {titolare['pec']}"
        
        html_content = """
        <style>
        @media print {{
            @page {{ size: A4; margin: 20mm; }}
            body {{ margin: 0; padding: 0; }}
            .no-print, header, footer, nav, aside, .stApp, .stButton, button, 
            [data-testid="stHeader"], [data-testid="stSidebar"] {{
                display: none !important;
            }}
            .modulo-container {{ 
                max-width: 100%; margin: 0; padding: 0;
                font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.6;
            }}
        }}
        @media screen {{
            .modulo-container {{
                background: white; padding: 30px; border: 1px solid #ddd;
                border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);
                max-width: 800px; margin: 0 auto;
            }}
        }}
        .modulo-container {{
            font-family: 'Times New Roman', serif; font-size: 12pt; line-height: 1.6;
        }}
        .titolo {{ text-align: center; font-size: 18pt; font-weight: bold; margin-bottom: 10px; }}
        .sezione {{ margin-top: 20px; margin-bottom: 15px; }}
        .sezione-titolo {{ font-size: 14pt; font-weight: bold; margin-bottom: 8px; }}
        .sezione-testo {{ text-align: justify; margin-bottom: 15px; }}
        .importante {{ font-weight: bold; color: #dc2626; margin: 15px 0; padding: 10px; background-color: #fef2f2; border-left: 3px solid #dc2626; }}
        </style>
        <div class="modulo-container">
            <div class="titolo">INFORMATIVA ESTESA</div>
            <div style="text-align: center; margin-bottom: 10px;">ai sensi dell'Art. 13 del Regolamento UE 2016/679 (GDPR)</div>
            <div style="text-align: center; margin-bottom: 30px;">Trattamento Dati Sanitari mediante Intelligenza Artificiale</div>
            
            <div class="sezione">
                <div class="sezione-titolo">1. Titolare del Trattamento</div>
                <div class="sezione-testo">
                    """ + titolare_html + """
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">2. Finalità del Trattamento</div>
                <div class="sezione-testo">
                    I dati personali vengono trattati ESCLUSIVAMENTE per finalità di ricerca scientifica. Il progetto NON ha finalità di assistenza sanitaria clinica o commerciale. Finalità specifiche: sviluppo e validazione sistema AI per analisi SOAP, validazione accuratezza codici ICD-11, validazione efficacia algoritmo anonimizzazione, studio efficacia validazione umana obbligatoria, creazione dataset anonimizzato per future ricerche, pubblicazione risultati in riviste scientifiche (dati anonimizzati).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">3. Base Giuridica</div>
                <div class="sezione-testo">
                    <ul style="margin-left: 20px; padding-left: 20px;">
                        <li>Art. 6(1)(e) GDPR: Interesse pubblico (ricerca scientifica)</li>
                        <li>Art. 9(2)(i) GDPR: Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)</li>
                        <li>Art. 9(2)(a) GDPR: Consenso esplicito per finalità di ricerca scientifica</li>
                        <li><strong>Art. 22 GDPR: Garanzia intervento umano</strong> (validazione obbligatoria ricercatore)</li>
                    </ul>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">4. Dati Trattati</div>
                <div class="sezione-testo">
                    Dati anagrafici, dati sanitari e clinici (anamnesi, esame obiettivo, diagnosi, prescrizioni), dati antropometrici.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">5. Anonimizzazione Local-First</div>
                <div class="importante">
                    <strong>IMPORTANTE:</strong> I dati sanitari vengono anonimizzati <strong>localmente sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</strong> 
                    mediante software proprietario di anonimizzazione gestito da The Anatomical Network APS (Titolare del Trattamento) prima di essere inviati a servizi AI esterni. 
                    Questo significa che: 
                    (1) I dati identificativi (nomi, indirizzi, telefoni, email, codice fiscale) vengono rimossi automaticamente; 
                    (2) Le date vengono convertite in riferimenti relativi (es: '33 anni fa'); 
                    (3) Solo dati anonimizzati vengono inviati a Google Gemini API; 
                    (4) I dati identificativi NON vengono mai condivisi con servizi esterni.
                    <strong>Il software di anonimizzazione locale è un asset tecnologico fondamentale gestito dal Titolare del Trattamento (The Anatomical Network APS) come parte della propria infrastruttura tecnica.</strong>
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">6. Conservazione</div>
                <div class="sezione-testo">
                    I dati vengono conservati per il tempo necessario alle finalità del trattamento e secondo gli obblighi di legge 
                    (minimo 10 anni per documentazione sanitaria).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">7. Diritti dell'Interessato</div>
                <div class="sezione-testo">
                    Il paziente ha diritto di accesso (Art. 15), rettifica (Art. 16), cancellazione (Art. 17), 
                    limitazione (Art. 18), portabilità (Art. 20), opposizione (Art. 21) ai propri dati personali.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8. Trasferimenti Dati e Modello BYOK (Bring Your Own Key)</div>
                <div class="sezione-testo">
                    <strong>Flusso Elaborazione IA (Intelligenza Artificiale):</strong> (1) Raccolta dati dal colloquio clinico; 
                    (2) <strong>Anonimizzazione locale automatica sulla VPS OVH situata a Roubaix, Francia (Unione Europea)</strong> mediante software proprietario gestito da The Anatomical Network APS (Titolare del Trattamento) - rimozione PII prima dell'invio (asset tecnologico fondamentale per il brevetto); 
                    (3) Invio dati anonimizzati a Google Gemini API tramite API Key personale del Ricercatore/Fisioterapista (modello BYOK); 
                    (4) Elaborazione IA (Intelligenza Artificiale) per analisi SOAP e codifica; 
                    (5) Restituzione risultati anonimizzati; 
                    (6) Audit log senza conservazione contenuti.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8.1 Modello BYOK (Bring Your Own Key)</div>
                <div class="sezione-testo">
                    Il sistema utilizza un modello 'Bring Your Own Key' (BYOK), dove il professionista sanitario (Titolare del Trattamento) utilizza la propria API Key di Google Cloud Vertex AI. 
                    <strong>L'account Google Cloud è di proprietà e sotto la responsabilità del Medico</strong>, non dell'APS (The Anatomical Network APS). 
                    Il Medico è responsabile di configurare correttamente il proprio account Google Cloud per garantire che i dati vengano elaborati esclusivamente nella regione EU (europe-west3 o europe-west4) seguendo la 'Guida Configurazione Google Cloud GDPR' fornita dall'APS. 
                    L'APS fornisce il software di anonimizzazione locale sulla VPS OVH situata a Roubaix, Francia (Unione Europea) e istruzioni tecniche, ma non può configurare direttamente l'account Google Cloud del Medico (limitazione tecnica Google).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8.2 Trasferimento Dati</div>
                <div class="sezione-testo">
                    I dati anonimizzati vengono inviati <strong>all'account Google Cloud personale del Titolare</strong> tramite API Key dedicata. 
                    <strong>Il calcolo IA avviene nel progetto Google Cloud personale del professionista sanitario</strong>. 
                    L'elaborazione avviene nella regione UE configurata dal Titolare stesso. I dati identificativi non vengono mai trasferiti. 
                    Google conserva i dati anonimizzati per 55 giorni per monitoraggio abusi, secondo policy Google.
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8.3 Separazione Responsabilità</div>
                <div class="sezione-testo">
                    L'anonimizzazione dei dati è opera di The Anatomical Network APS (Titolare del Trattamento) mediante software proprietario gestito sulla VPS - punto chiave per il brevetto. 
                    Il 'motore' del calcolo IA (progetto Google Cloud e API Key) è invece di <strong>proprietà del ricercatore/fisioterapista</strong> che partecipa al progetto come Incaricato del Trattamento (Art. 29 GDPR).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8.4 Validazione dati estratti (Human-in-the-Loop)</div>
                <div class="sezione-testo" style="background-color: #dbeafe; padding: 15px; border-left: 4px solid #1e40af;">
                    Ai sensi dell'<strong>Art. 22 GDPR</strong>, il sistema include validazione obbligatoria del professionista sanitario sui <strong>dati estratti</strong> (output strutturato dell'ETL cognitivo): dopo l'ETL la proposta è registrata in <strong>analisi</strong>; dalla <strong>dashboard paziente</strong> il medico completa la convalida. 
                    Il medico mantiene il controllo decisionale finale. Il servizio Gemini <strong>non è il decisore clinico</strong>; opera come motore di parsing verso dati tabellari/JSON. In dashboard, il professionista DEVE spuntare la casella obbligatoria: 
                    <strong>"Valido i dati estratti (ETL cognitivo) — Ho preso visione, verificato e approvo quanto sopra prima dell'uso clinico e degli algoritmi statistici interni"</strong>. 
                    Il sistema registra nel database chi ha validato e quando (audit trail completo).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">8.5 Zero-Persistence e Separazione Dati</div>
                <div class="sezione-testo" style="background-color: #d1fae5; padding: 15px; border-left: 4px solid #065f46;">
                    API Key usata solo per chiamata, non salvata con risultati. Dati identificativi e chiave API conservati separatamente. 
                    L'API Key del medico viene usata esclusivamente per la chiamata API e NON viene mai salvata insieme ai risultati (Zero-Persistence Policy). 
                    I dati identificativi e la chiave API sono conservati in tabelle database separate (<code>utenti</code> vs <code>analisi</code>).
                </div>
            </div>
            
            <div class="sezione">
                <div class="sezione-titolo">9. Contatti</div>
                <div class="sezione-testo">
                    Per esercitare i propri diritti o per richiedere informazioni, contattare:<br/>""" + contatti_html + """
                </div>
            </div>
            
            <div style="text-align: right; font-style: italic; margin-top: 30px; font-size: 10pt;">
                Documento generato il 05/01/2026
            </div>
        </div>
        """
        
        st.markdown(html_content, unsafe_allow_html=True)

class PaginaBackup:
    """Pagina di gestione backup"""
    
    def __init__(self, backup_manager, auth_manager, paziente_model=None):
        self.backup_manager = backup_manager
        self.auth = auth_manager
        self.paziente_model = paziente_model

    def _mostra_pannello_stato_backup_offsite_admin(self, st_chk: dict | None) -> None:
        """
        Pannello fisso (solo admin): stato ultimo check repo offsite, promemoria e procedure VPS.
        """
        from core.offsite_check_status import is_offsite_check_failing, status_file_path

        path_json = status_file_path()
        st.subheader("🖥️ Stato controlli backup (infrastruttura VPS)")

        if st_chk is None:
            stato_label = "⚠️ **Stato non disponibile**"
            stato_body = (
                "Non risulta leggibile alcun file di esito (`offsite_repo_check_status.json`). "
                "Spesso significa che il **cron sul server** non ha ancora eseguito lo script di check, "
                "o che il path non coincide con quello letto dall’app (variabile `OFFSITE_CHECK_STATUS_JSON`)."
            )
            st.warning(f"{stato_label} — {stato_body}")
        elif st_chk.get("ok") is True:
            ts = st_chk.get("timestamp", "—")
            st.success(
                f"✅ **Controllo repository Git offsite: ultimo esito OK.** "
                f"Ultimo controllo registrato (UTC): `{ts}`"
            )
        elif is_offsite_check_failing(st_chk):
            ts = (st_chk or {}).get("timestamp", "?")
            repo = (st_chk or {}).get("repo_dir", "")
            bad = (st_chk or {}).get("bad_files") or []
            err = (st_chk or {}).get("error")
            st.error(
                "🚨 **Controllo repository backup offsite: stato FAIL.** "
                "Nel repository Git offsite risultano file sensibili tracciati da git, oppure errore di configurazione. "
                f"Ultimo controllo (UTC): `{ts}`"
            )
            if err:
                st.warning(f"**Errore:** {err}")
            if repo:
                st.caption(f"Repository locale controllato dalla VPS: `{repo}`")
            if bad:
                st.write("**File segnalati nell’indice git:**")
                for b in bad:
                    st.code(b, language=None)
        else:
            st.info(
                "ℹ️ **Esito controllo non chiaro:** il file JSON esiste ma non contiene `ok: true/false` atteso. "
                "Verificare lo script `offsite_check_status_writer.py` sul server."
            )

        st.caption(f"File di stato letto dall’app: `{path_json}`")

        st.markdown(
            """
**Promemoria**
- Questo riquadro riguarda il **controllo periodico del repository Git offsite** (assenza di `.db`/`.sql` tracciati).  
- **Non** sostituisce la verifica dei backup **GPG**, del **push offsite**, né dell’**audit JSONL** sul server: per quelli servono i log indicati sotto.  
- Se non compare alcun JSON aggiornato, in interfaccia può sembrare «tutto silenzioso» anche quando il cron non è configurato: controllare sempre anche SSH.
            """
        )

        with st.expander("📋 Procedure di verifica sulla VPS (SSH)", expanded=False):
            st.markdown(
                """
Esegui come utente del servizio (es. `ubuntu`), adattando i path alla tua installazione.

**1. Log ultimo controllo repo offsite**
```bash
tail -n 40 /home/ubuntu/offsite_repo_check.log
```

**2. Contenuto file di stato (stesso dato che legge questa pagina)**
```bash
cat /path/alla/app/data/offsite_repo_check_status.json
```
(sostituisci con il path reale; deve coincidere con `OFFSITE_CHECK_STATUS_JSON` se impostata.)

**3. Log push backup cifrati verso il remoto**
```bash
tail -n 30 /home/ubuntu/offsite_push_gpg.log
```

**4. Audit trail backup GPG (ultime righe)**
```bash
tail -n 25 /home/ubuntu/backup_registry.jsonl
```

Documentazione completa: `docs/BACKUP_CRON_VPS.md` e Manuale Privacy §21.1.
                """
            )

        st.info(
            "Dopo correzioni sul server, rieseguire lo script di check o attendere il prossimo cron; "
            "ricaricare questa pagina per aggiornare lo stato."
        )
    
    def mostra(self):
        # Titolo/guida: chrome in mostra_barra_nav_mobile_area_principale
        
        user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
        if user_role not in ['admin', 'supervisore', 'operatore']:
            st.error("❌ Accesso negato. Solo admin, supervisori e operatori possono accedere a questa pagina.")
            return

        if user_role == 'admin':
            from core.offsite_check_status import read_offsite_repo_check_status

            st_chk = read_offsite_repo_check_status()
            self._mostra_pannello_stato_backup_offsite_admin(st_chk)
            st.markdown("---")
        elif user_role == 'supervisore':
            from core.offsite_check_status import read_offsite_repo_check_status, is_offsite_check_failing

            st_chk = read_offsite_repo_check_status()
            if is_offsite_check_failing(st_chk):
                ts = (st_chk or {}).get('timestamp', '?')
                repo = (st_chk or {}).get('repo_dir', '')
                bad = (st_chk or {}).get('bad_files') or []
                err = (st_chk or {}).get('error')
                st.error(
                    '🚨 **Controllo repository backup offsite: stato FAIL.** '
                    'Nel repository Git offsite risultano file sensibili tracciati da git, oppure errore di configurazione. '
                    f'Ultimo controllo (UTC): `{ts}`'
                )
                if err:
                    st.warning(f'**Errore:** {err}')
                if repo:
                    st.caption(f'Repository locale controllato dalla VPS: `{repo}`')
                if bad:
                    st.write('**File segnalati nell’indice git:**')
                    for b in bad:
                        st.code(b, language=None)
                st.info(
                    'Intervento sulla VPS (SSH): procedure in `docs/BACKUP_CRON_VPS.md` e log '
                    '`/home/ubuntu/offsite_repo_check.log`. Dopo la correzione, rieseguire lo script di check sulla VPS.'
                )
                st.markdown("---")
        
        # ✅ Tab aggiuntiva per pulizia database (solo admin)
        if user_role == 'admin':
            tab1, tab2, tab3 = st.tabs(["💾 Crea Backup", "📥 Ripristina Backup", "🧹 Pulizia Database"])
        else:
            tab1, tab2 = st.tabs(["💾 Crea Backup", "📥 Ripristina Backup"])
        
        with tab1:
            st.subheader("💾 Crea Nuovo Backup")
            
            # Messaggio diverso in base al ruolo
            if user_role == 'admin':
                st.info("💡 **Backup Completo:** Include tutti i dati del database (pazienti, colloqui, analisi, utenti, etc.)")
                button_label = "✅ Crea Backup Completo"
            elif user_role == 'supervisore':
                st.info("💡 **Backup Supervisore:** Include solo i pazienti tuoi e degli operatori della tua cerchia, con relativi colloqui e analisi.")
                button_label = "✅ Crea Backup Supervisore"
            else:  # operatore
                st.info("💡 **Backup Operatore:** Include solo i tuoi pazienti registrati, con relativi colloqui e analisi.")
                button_label = "✅ Crea Backup Operatore"
            
            if st.button(button_label, type="primary"):
                with st.spinner("Creazione backup in corso..."):
                    try:
                        backup_filename, file_size = self.backup_manager.create_backup(
                            backup_type='completo' if user_role == 'admin' else user_role,
                            user_id=st.session_state.user['user_id'],
                            user_role=user_role,
                            paziente_model=self.paziente_model
                        )
                        
                        if backup_filename:
                            st.success(f"✅ Backup creato con successo!")
                            st.info(f"📁 File: {backup_filename}")
                            st.info(f"💾 Dimensione: {file_size / 1024 / 1024:.2f} MB")
                            
                            # Log attività
                            self.auth.log_activity(
                                user_id=st.session_state.user['user_id'],
                                tipo_azione='backup',
                                descrizione=f"Backup creato: {backup_filename}"
                            )
                            
                            # Bottone per scaricare il backup (criptato)
                            import os
                            backup_path = os.path.join("backups", backup_filename)
                            if os.path.exists(backup_path):
                                with open(backup_path, 'rb') as f:
                                    backup_data = f.read()
                                    # Il backup è già criptato, scaricalo così com'è
                                    st.download_button(
                                        label="⬇️ Scarica Backup (Criptato)",
                                        data=backup_data,
                                        file_name=backup_filename,
                                        mime="application/octet-stream",  # File binario criptato
                                        key=f"download_backup_{backup_filename}",
                                        help="Backup criptato con AES. Usa la funzione di ripristino per decriptare automaticamente."
                                    )
                                    st.info("🔒 **Backup criptato:** Il file è protetto con crittografia AES. Per ripristinarlo, usa la funzione 'Ripristina Backup' che decripterà automaticamente.")
                        else:
                            st.error("❌ Errore durante la creazione del backup")
                    except Exception as e:
                        st.error(f"❌ Errore: {str(e)}")
                        from ui.debug_ui import log_and_maybe_show_traceback
                        log_and_maybe_show_traceback(context="ui")
        with tab2:
            st.subheader("📥 Ripristina Backup")
            if user_role == 'admin':
                st.warning("⚠️ ATTENZIONE: Il ripristino sovrascriverà tutti i dati attuali del database!")
            else:
                st.warning("⚠️ ATTENZIONE: Il ripristino sovrascriverà i dati dei tuoi pazienti nel database!")
                st.info("💡 Solo gli admin possono ripristinare backup completi. Tu puoi ripristinare solo i tuoi backup.")
            
            # Lista backup disponibili (filtrata per ruolo)
            all_backups = self.backup_manager.get_backup_list()
            
            # Filtra backup in base al ruolo
            if user_role == 'admin':
                backups = all_backups  # Admin vede tutti
            else:
                # Supervisori e operatori vedono solo i propri backup
                backups = [b for b in all_backups if b.get('user_id') == st.session_state.user['user_id']]
            
            if not backups:
                st.info("Nessun backup trovato.")
            else:
                st.write(f"**Backup disponibili:** {len(backups)}")
                
                for backup in backups:
                    col1, col2, col3, col4, col5 = st.columns([3, 1, 1, 1, 1])
                    
                    with col1:
                        st.write(f"**{backup['nome_file']}**")
                        st.caption(f"Creato il: {backup['data_backup']}")
                    
                    with col2:
                        # Bottone per scaricare il backup (criptato o non criptato)
                        import os
                        backup_path = os.path.join("backups", backup['nome_file'])
                        if os.path.exists(backup_path):
                            try:
                                with open(backup_path, 'rb') as f:
                                    backup_data = f.read()
                                    
                                # Determina MIME type in base a se è criptato
                                is_encrypted = backup['nome_file'].endswith('.encrypted')
                                mime_type = "application/octet-stream" if is_encrypted else "application/x-sqlite3"
                                label = "⬇️ Scarica (Criptato)" if is_encrypted else "⬇️ Scarica"
                                
                                st.download_button(
                                    label=label,
                                    data=backup_data,
                                    file_name=backup['nome_file'],
                                    mime=mime_type,
                                    key=f"download_{backup['id']}_{int(time.time())}",
                                    help="Backup criptato con AES" if is_encrypted else "Backup non criptato (legacy)"
                                )
                            except (FileNotFoundError, IOError, OSError) as e:
                                st.warning(f"⚠️ File backup non trovato: {backup_path}")
                            except Exception as e:
                                # Ignora errori di MediaFileStorageError di Streamlit
                                if 'MediaFileStorageError' not in str(type(e).__name__):
                                    st.error(f"❌ Errore nel caricamento del backup: {str(e)}")
                    
                    with col3:
                        # Solo admin può ripristinare backup completi, altri solo i propri backup
                        can_restore = False
                        if user_role == 'admin':
                            can_restore = True
                        elif backup.get('user_id') == st.session_state.user['user_id']:
                            can_restore = True
                        
                        if can_restore:
                            if st.button("📥 Ripristina", key=f"restore_{backup['id']}"):
                                if st.session_state.get(f"confirm_restore_{backup['id']}"):
                                    with st.spinner("Ripristino in corso..."):
                                        try:
                                            success, message = self.backup_manager.restore_backup(
                                                backup['nome_file'],
                                                st.session_state.user['user_id']
                                            )
                                            if success:
                                                st.success("✅ Backup ripristinato con successo!")
                                                
                                                # Log attività
                                                self.auth.log_activity(
                                                    user_id=st.session_state.user['user_id'],
                                                    tipo_azione='ripristino_backup',
                                                    descrizione=f"Backup ripristinato: {backup['nome_file']}"
                                                )
                                                
                                                st.rerun()
                                            else:
                                                st.error(f"❌ {message}")
                                        except Exception as e:
                                            st.error(f"❌ Errore: {str(e)}")
                                else:
                                    st.session_state[f"confirm_restore_{backup['id']}"] = True
                                    st.warning("⚠️ Clicca di nuovo per confermare il ripristino")
                                    st.rerun()
                        else:
                            st.caption("🔒 Solo admin o creatore")
                    
                    with col4:
                        st.write(f"{(backup.get('dimensione', 0) or 0) / 1024 / 1024:.1f} MB")
                    
                    with col5:
                        if backup.get('note'):
                            st.caption(backup['note'])
                    
                    st.markdown("---")
        
        # ✅ Tab Pulizia Database (solo admin)
        if user_role == 'admin':
            with tab3:
                self._mostra_pulizia_database()
    
    def _mostra_pulizia_database(self):
        """Mostra la sezione per pulire il database (solo admin)"""
        st.subheader("🧹 Pulizia Database")
        st.warning("⚠️ **ATTENZIONE CRITICA:** Questa sezione permette di eliminare dati dal database. Usa con estrema cautela!")
        
        # ✅ Chiarimento: differenza con pulizia dati paziente nella dashboard
        st.info("💡 **Nota:** Questa funzione elimina dati da TUTTO il database. Per eliminare dati di un singolo paziente, usa la funzione '🧹 Pulisci Dati' nella Dashboard del paziente.")
        
        st.markdown("---")
        
        st.markdown("### 📊 Statistiche Database")
        
        # Mostra statistiche attuali
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                stats = {}
                
                # Conta record per tabella
                tabelle = [
                    ('utenti', 'Utenti'),
                    ('pazienti', 'Pazienti'),
                    ('colloqui', 'Colloqui'),
                    ('analisi', 'Analisi'),
                    ('followup', 'Follow-up'),
                    ('_apprendimento_ai', 'Apprendimenti AI'),
                    ('contratti', 'Contratti'),
                    ('log_attivita', 'Log Attività'),
                    ('sessioni', 'Sessioni'),
                ]
                
                col1, col2, col3 = st.columns(3)
                for idx, (tabella, nome) in enumerate(tabelle):
                    try:
                        cursor.execute(f'SELECT COUNT(*) FROM {tabella}')
                        count = cursor.fetchone()[0]
                        stats[tabella] = count
                        
                        with [col1, col2, col3][idx % 3]:
                            st.metric(nome, count)
                    except Exception as e:
                        with [col1, col2, col3][idx % 3]:
                            st.metric(nome, "N/A")
                            print(f"⚠️ Errore conteggio {tabella}: {e}")
        except Exception as e:
            st.error(f"❌ Errore nel recupero statistiche: {str(e)}")
        
        st.markdown("---")
        st.markdown("### 🗑️ Opzioni di Pulizia")
        
        # Opzioni di pulizia selettiva
        with st.expander("📋 Pulizia Selettiva", expanded=False):
            st.info("💡 Seleziona quali tabelle vuoi pulire. Le tabelle di sistema (utenti, sessioni) non possono essere eliminate.")
            
            pulizia_opzioni = {}
            
            col1, col2 = st.columns(2)
            with col1:
                pulizia_opzioni['pazienti'] = st.checkbox("Elimina tutti i pazienti", key="clean_pazienti")
                pulizia_opzioni['colloqui'] = st.checkbox("Elimina tutti i colloqui", key="clean_colloqui")
                pulizia_opzioni['analisi'] = st.checkbox("Elimina tutte le analisi", key="clean_analisi")
                pulizia_opzioni['followup'] = st.checkbox("Elimina tutti i follow-up", key="clean_followup")
            
            with col2:
                pulizia_opzioni['apprendimenti'] = st.checkbox("Elimina tutti gli apprendimenti AI", key="clean_apprendimenti")
                pulizia_opzioni['contratti'] = st.checkbox("Elimina tutti i contratti", key="clean_contratti")
                pulizia_opzioni['log'] = st.checkbox("Elimina tutti i log attività", key="clean_log")
                pulizia_opzioni['sessioni'] = st.checkbox("Elimina tutte le sessioni", key="clean_sessioni")
            
            if any(pulizia_opzioni.values()):
                st.markdown("---")
                st.error("⚠️ **ATTENZIONE:** Questa operazione è IRREVERSIBILE!")
                
                # Doppia conferma
                conferma1 = st.checkbox("✅ Ho capito che questa operazione è irreversibile", key="confirm_clean_1")
                conferma2 = st.text_input("Digita 'ELIMINA' per confermare", key="confirm_clean_2", type="default")
                
                if conferma1 and conferma2 == "ELIMINA":
                    if st.button("🗑️ Esegui Pulizia Selettiva", type="primary", key="execute_clean_selective"):
                        with st.spinner("Pulizia in corso..."):
                            try:
                                eliminati = self._esegui_pulizia_selettiva(pulizia_opzioni)
                                if eliminati:
                                    st.success(f"✅ Pulizia completata! Eliminati {sum(eliminati.values())} record totali.")
                                    for tabella, count in eliminati.items():
                                        if count > 0:
                                            st.info(f"  - {tabella}: {count} record eliminati")
                                    
                                    # Log attività
                                    self.auth.log_activity(
                                        user_id=st.session_state.user['user_id'],
                                        tipo_azione='pulizia_database',
                                        descrizione=f"Pulizia selettiva database: {', '.join([k for k, v in pulizia_opzioni.items() if v])}"
                                    )
                                    
                                    st.rerun()
                                else:
                                    st.warning("⚠️ Nessun record eliminato")
                            except Exception as e:
                                st.error(f"❌ Errore durante la pulizia: {str(e)}")
                                from ui.debug_ui import log_and_maybe_show_traceback
                                log_and_maybe_show_traceback(context="ui")
                elif conferma1 and conferma2 != "ELIMINA" and conferma2:
                    st.error("❌ Testo di conferma non corretto. Digita esattamente 'ELIMINA'")
        
        st.markdown("---")
        
        # Pulizia completa (solo dati, mantiene struttura)
        with st.expander("🔥 Pulizia Completa Database (Mantiene Struttura)", expanded=False):
            st.error("⚠️ **PERICOLO ESTREMO:** Questa operazione eliminerà TUTTI i dati da TUTTE le tabelle (eccetto utenti admin).")
            st.warning("La struttura del database verrà mantenuta, ma tutti i dati verranno eliminati.")
            
            conferma_completa_1 = st.checkbox("✅ Ho capito che eliminerò TUTTI i dati", key="confirm_clean_all_1")
            conferma_completa_2 = st.text_input("Digita 'ELIMINA TUTTO' per confermare", key="confirm_clean_all_2", type="default")
            
            if conferma_completa_1 and conferma_completa_2 == "ELIMINA TUTTO":
                if st.button("🔥 Esegui Pulizia Completa", type="primary", key="execute_clean_all"):
                    with st.spinner("Pulizia completa in corso..."):
                        try:
                            eliminati = self._esegui_pulizia_completa()
                            if eliminati:
                                st.success(f"✅ Pulizia completa eseguita! Eliminati {sum(eliminati.values())} record totali.")
                                
                                # Log attività
                                self.auth.log_activity(
                                    user_id=st.session_state.user['user_id'],
                                    tipo_azione='pulizia_database_completa',
                                    descrizione="Pulizia completa database eseguita"
                                )
                                
                                st.rerun()
                        except Exception as e:
                            st.error(f"❌ Errore durante la pulizia completa: {str(e)}")
                            from ui.debug_ui import log_and_maybe_show_traceback
                            log_and_maybe_show_traceback(context="ui")
            elif conferma_completa_1 and conferma_completa_2 != "ELIMINA TUTTO" and conferma_completa_2:
                st.error("❌ Testo di conferma non corretto. Digita esattamente 'ELIMINA TUTTO'")
    
    def _esegui_pulizia_selettiva(self, opzioni):
        """Esegue la pulizia selettiva del database"""
        eliminati = {}
        
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Mappa tabelle
                tabelle_map = {
                    'pazienti': 'pazienti',
                    'colloqui': 'colloqui',
                    'analisi': 'analisi',
                    'followup': 'followup',
                    'apprendimenti': '_apprendimento_ai',
                    'contratti': 'contratti',
                    'log': 'log_attivita',
                    'sessioni': 'sessioni'
                }
                
                for opzione, tabella in tabelle_map.items():
                    if opzioni.get(opzione):
                        # Conta prima
                        cursor.execute(f'SELECT COUNT(*) FROM {tabella}')
                        count_before = cursor.fetchone()[0]
                        
                        # Elimina
                        cursor.execute(f'DELETE FROM {tabella}')
                        count_deleted = cursor.rowcount
                        
                        # ✅ Reset sequenza ID auto-increment
                        try:
                            cursor.execute(f"DELETE FROM sqlite_sequence WHERE name='{tabella}'")
                            print(f"🔄 Reset sequenza ID per {tabella}")
                        except Exception as e:
                            # Se la tabella non ha sequenza (non usa AUTOINCREMENT), ignora l'errore
                            print(f"ℹ️ Nessuna sequenza da resettare per {tabella}: {e}")
                        
                        eliminati[tabella] = count_deleted
                        
                        print(f"🗑️ Eliminati {count_deleted} record da {tabella}")

                        # Analisi cancellate senza toccare colloqui/pazienti: ripulisci
                        # Step 1 e repository anamnesi (altrimenti riappaiono in ri-analisi).
                        if opzione == "analisi" and count_deleted:
                            try:
                                cursor.execute(
                                    """
                                    UPDATE colloqui SET
                                        data_analisi = NULL,
                                        step1_snapshot_json = NULL,
                                        step1_clinical_extract = NULL,
                                        step1_clinical_extract_json = NULL,
                                        step1_clinical_extract_hash = NULL,
                                        step1_clinical_extract_model = NULL,
                                        step1_clinical_extract_updated_at = NULL,
                                        step1_source_replaced = 0,
                                        step1_source_replaced_at = NULL,
                                        testo_colloquio_pulito = CASE
                                            WHEN COALESCE(testo_colloquio_pulito_verificato, 0) = 1
                                            THEN testo_colloquio_pulito
                                            ELSE NULL
                                        END,
                                        testo_colloquio_pulito_verificato = CASE
                                            WHEN COALESCE(testo_colloquio_pulito_verificato, 0) = 1
                                            THEN testo_colloquio_pulito_verificato
                                            ELSE 0
                                        END
                                    """
                                )
                                try:
                                    cursor.execute("UPDATE pazienti SET core_anamnesi_json = NULL")
                                except Exception:
                                    pass
                                try:
                                    cursor.execute("DELETE FROM termini_nuovi_da_revisione")
                                except Exception:
                                    pass
                                print(
                                    "🧹 Reset Step 1 (cache) e Core Anamnesi dopo pulizia analisi"
                                )
                            except Exception as e:
                                print(f"⚠️ Reset artefatti post-analisi incompleto: {e}")
                
                conn.commit()
                
        except Exception as e:
            print(f"❌ Errore pulizia selettiva: {e}")
            raise
        
        return eliminati
    
    def _esegui_pulizia_completa(self):
        """Esegue la pulizia completa del database (mantiene solo utenti admin)"""
        eliminati = {}
        
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Ordine di eliminazione (rispetta foreign keys)
                tabelle_da_pulire = [
                    ('analisi', 'Analisi'),
                    ('colloqui', 'Colloqui'),
                    ('followup', 'Follow-up'),
                    ('pazienti', 'Pazienti'),
                    ('_apprendimento_ai', 'Apprendimenti AI'),
                    ('contratti', 'Contratti'),
                    ('log_attivita', 'Log Attività'),
                    ('sessioni', 'Sessioni'),
                ]
                
                for tabella, nome in tabelle_da_pulire:
                    try:
                        # Conta prima
                        cursor.execute(f'SELECT COUNT(*) FROM {tabella}')
                        count_before = cursor.fetchone()[0]
                        
                        # Elimina
                        cursor.execute(f'DELETE FROM {tabella}')
                        count_deleted = cursor.rowcount
                        
                        # ✅ Reset sequenza ID auto-increment
                        try:
                            cursor.execute(f"DELETE FROM sqlite_sequence WHERE name='{tabella}'")
                            print(f"🔄 Reset sequenza ID per {tabella}")
                        except Exception as e:
                            # Se la tabella non ha sequenza (non usa AUTOINCREMENT), ignora l'errore
                            print(f"ℹ️ Nessuna sequenza da resettare per {tabella}: {e}")
                        
                        eliminati[tabella] = count_deleted
                        print(f"🗑️ Eliminati {count_deleted} record da {tabella}")
                    except Exception as e:
                        print(f"⚠️ Errore eliminazione {tabella}: {e}")
                        eliminati[tabella] = 0
                
                # Mantieni solo utenti admin (elimina altri utenti)
                cursor.execute('SELECT COUNT(*) FROM utenti WHERE ruolo != "admin"')
                count_non_admin = cursor.fetchone()[0]
                
                if count_non_admin > 0:
                    cursor.execute('DELETE FROM utenti WHERE ruolo != "admin"')
                    eliminati['utenti_non_admin'] = cursor.rowcount
                    print(f"🗑️ Eliminati {cursor.rowcount} utenti non-admin")
                    
                    # ✅ Reset sequenza ID per utenti (se necessario)
                    try:
                        cursor.execute("DELETE FROM sqlite_sequence WHERE name='utenti'")
                        print("🔄 Reset sequenza ID per utenti")
                    except Exception as e:
                        print(f"ℹ️ Nessuna sequenza da resettare per utenti: {e}")
                
                conn.commit()
                
        except Exception as e:
            print(f"❌ Errore pulizia completa: {e}")
            raise
        
        return eliminati

class PaginaGestioneApprendimenti:
    """Pagina di gestione apprendimenti AI - Sistema di feedback"""
    
    def __init__(self, db_manager, auth_manager):
        self.db = db_manager
        self.auth = auth_manager
        from features.evolutive_analysis import EvolutiveAnalysis
        self.evolutive_analysis = EvolutiveAnalysis(db_manager)
    
    def _puo_agire_sugli_apprendimenti(self, user_id=None, user_role=None):
        """
        Verifica se l'utente può eseguire azioni sugli apprendimenti.
        Solo Admin e Consulenti Clinici possono agire (approvare/rifiutare/modificare).
        Gli altri sottoruoli possono solo visualizzare.
        """
        if not user_role:
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
        if not user_id:
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
        
        # Admin può sempre agire
        if user_role == 'admin':
            return True
        
        # Supervisori: solo Consulente Clinico può agire
        if user_role == 'supervisore' and user_id:
            try:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        tipo_supervisore = result[0]
                        sottoruolo = result[1]  # Campo legacy, mantenuto per compatibilità
                        # Verifica se è Consulente Clinico (controlla prima tipo_supervisore, poi sottoruolo come fallback)
                        if tipo_supervisore == 'Consulente Clinico':
                            return True
                        # Fallback: controlla anche sottoruolo (campo legacy) per compatibilità
                        if sottoruolo == 'Consulente Clinico':
                            return True
            except Exception as e:
                print(f"⚠️ Errore verifica permessi: {e}")
        
        return False
    
    def mostra(self):
        # Titolo/guida: chrome in mostra_barra_nav_mobile_area_principale

        user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
        user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None

        if user_role not in ['admin', 'supervisore']:
            st.error("Accesso negato. Solo admin e supervisori possono usare questa pagina.")
            return

        stats = self._get_statistiche_rapide()
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            st.metric("Totale", stats["totali"])
        with m2:
            st.metric("In attesa", stats["pending"], help="Da approvare o rifiutare")
        with m3:
            st.metric("Approvati", stats["approved"], help="Usati dall’AI")
        with m4:
            st.metric("Rifiutati", stats["rejected"])

        self._mostra_lista_apprendimenti()

        st.caption(
            "Per **statistiche aggregate**, grafici e **esportazione** (JSON/CSV) apri il menu **Statistiche** "
            "→ scheda **Apprendimenti AI**."
        )
    
    def _get_statistiche_rapide(self):
        """Ottiene statistiche rapide degli apprendimenti"""
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT 
                        COUNT(*) as totali,
                        SUM(utilizzi_positivi) as positivi,
                        SUM(utilizzi_negativi) as negativi,
                        AVG(utilizzi_positivi - utilizzi_negativi) as score_medio,
                        SUM(CASE WHEN stato_approvazione IS NULL OR stato_approvazione = 'Pending' THEN 1 ELSE 0 END) as pending,
                        SUM(CASE WHEN stato_approvazione = 'Approved' THEN 1 ELSE 0 END) as approved,
                        SUM(CASE WHEN stato_approvazione = 'Rejected' THEN 1 ELSE 0 END) as rejected
                    FROM _apprendimento_ai
                ''')
                
                result = cursor.fetchone()
                return {
                    'totali': result[0] or 0,
                    'positivi': result[1] or 0,
                    'negativi': result[2] or 0,
                    'score_medio': result[3] or 0.0,
                    'pending': result[4] or 0,
                    'approved': result[5] or 0,
                    'rejected': result[6] or 0
                }
        except Exception as e:
            print(f"⚠️ Errore statistiche: {e}")
            return {'totali': 0, 'positivi': 0, 'negativi': 0, 'score_medio': 0.0, 'pending': 0, 'approved': 0, 'rejected': 0}
    
    def _highlight_differences(self, testo_originale, testo_corretto):
        """
        Evidenzia le differenze tra due testi usando colori verde/rosso.
        ✅ MIGLIORATO: Word-level diff invece di character-level per evidenziare solo le parole cambiate.
        """
        if not testo_originale and not testo_corretto:
            return "", ""
        if not testo_originale:
            testo_corretto_escaped = self._escape_html(testo_corretto)
            return "", f'<span style="background-color: #90EE90; padding: 2px 4px; border-radius: 3px; color: #000000;">{testo_corretto_escaped}</span>'
        if not testo_corretto:
            testo_originale_escaped = self._escape_html(testo_originale)
            return f'<span style="background-color: #FFB6C6; padding: 2px 4px; border-radius: 3px; color: #000000;">{testo_originale_escaped}</span>', ""
        
        def escape_html(text):
            """Escape HTML special characters"""
            return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#x27;')
        
        # ✅ WORD-LEVEL DIFF: Dividi in parole per un confronto più preciso
        import re
        
        def split_into_words(text):
            """Divide il testo in parole preservando spazi e punteggiatura"""
            # Usa regex per dividere mantenendo spazi e punteggiatura
            return re.findall(r'\S+|\s+', text)
        
        parole_originale = split_into_words(testo_originale)
        parole_corretto = split_into_words(testo_corretto)
        
        # Usa SequenceMatcher sulle parole invece che sui caratteri
        matcher = SequenceMatcher(None, parole_originale, parole_corretto)
        html_originale = ""
        html_corretto = ""
        
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == 'equal':
                # Parole uguali - nessun highlight
                html_originale += escape_html(''.join(parole_originale[i1:i2]))
                html_corretto += escape_html(''.join(parole_corretto[j1:j2]))
            elif tag == 'delete':
                # Parole rimosse - rosso
                parole_rimosse = ''.join(parole_originale[i1:i2])
                html_originale += f'<span style="background-color: #FFB6C6; padding: 2px 4px; border-radius: 3px; text-decoration: line-through; color: #000000;">{escape_html(parole_rimosse)}</span>'
            elif tag == 'insert':
                # Parole aggiunte - verde
                parole_aggiunte = ''.join(parole_corretto[j1:j2])
                html_corretto += f'<span style="background-color: #90EE90; padding: 2px 4px; border-radius: 3px; color: #000000;">{escape_html(parole_aggiunte)}</span>'
            elif tag == 'replace':
                # Parole sostituite - rosso per originale, verde per nuovo
                parole_rimosse = ''.join(parole_originale[i1:i2])
                parole_aggiunte = ''.join(parole_corretto[j1:j2])
                html_originale += f'<span style="background-color: #FFB6C6; padding: 2px 4px; border-radius: 3px; text-decoration: line-through; color: #000000;">{escape_html(parole_rimosse)}</span>'
                html_corretto += f'<span style="background-color: #90EE90; padding: 2px 4px; border-radius: 3px; color: #000000;">{escape_html(parole_aggiunte)}</span>'
        
        return html_originale, html_corretto
    
    def _escape_html(self, text):
        """Escape HTML special characters"""
        if not text:
            return ""
        return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;').replace("'", '&#x27;')
    
    def _rimuovi_scrubbing_per_admin(self, testo):
        """
        Rimuove lo scrubbing per mostrare il testo originale all'admin.
        Cerca pattern [Nome Rimosso] e li sostituisce con placeholder più leggibili.
        """
        if not testo:
            return testo
        
        # Pattern comuni di scrubbing
        testo = re.sub(r'\[Nome Rimosso\]', '[🔒 Nome Anonimizzato]', testo)
        return testo
    
    def _opzioni_ruoli_filtro_cached(self):
        """Ruoli per il filtro avanzato (una query per sessione)."""
        k = "_cache_ruoli_filtro_apprendimenti_v1"
        if k in st.session_state:
            return st.session_state[k]
        ruoli_standard = [
            "Consulente Scientifico",
            "Consulente Clinico",
            "Consulente Marketing",
            "Consulente Tecnico",
        ]
        ruoli_disponibili = ["Tutti"] + ruoli_standard.copy()
        ruoli_trovati = set()
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                try:
                    cursor.execute(
                        """
                        SELECT DISTINCT sottoruolo_validatore
                        FROM _apprendimento_ai
                        WHERE sottoruolo_validatore IS NOT NULL AND sottoruolo_validatore != ''
                        """
                    )
                    for ruolo_tuple in cursor.fetchall():
                        if ruolo_tuple and ruolo_tuple[0]:
                            ruoli_trovati.add(str(ruolo_tuple[0]).strip())
                except Exception as e1:
                    print(f"⚠️ Errore recupero ruoli da apprendimenti: {e1}")
                try:
                    cursor.execute("PRAGMA table_info(utenti)")
                    columns = [col[1] for col in cursor.fetchall()]
                    if "tipo_supervisore" in columns:
                        cursor.execute(
                            """
                            SELECT DISTINCT tipo_supervisore FROM utenti
                            WHERE tipo_supervisore IS NOT NULL AND tipo_supervisore != ''
                            """
                        )
                        for ruolo_tuple in cursor.fetchall():
                            if ruolo_tuple and ruolo_tuple[0]:
                                ruolo_val = str(ruolo_tuple[0]).strip()
                                if ruolo_val and ruolo_val != "None":
                                    ruoli_trovati.add(ruolo_val)
                    if "sottoruolo" in columns:
                        cursor.execute(
                            """
                            SELECT DISTINCT sottoruolo FROM utenti
                            WHERE sottoruolo IS NOT NULL AND sottoruolo != ''
                            """
                        )
                        for ruolo_tuple in cursor.fetchall():
                            if ruolo_tuple and ruolo_tuple[0]:
                                ruolo_val = str(ruolo_tuple[0]).strip()
                                if ruolo_val and ruolo_val != "None":
                                    ruoli_trovati.add(ruolo_val)
                except Exception as e2:
                    print(f"⚠️ Errore recupero ruoli da utenti: {e2}")
                if ruoli_trovati:
                    for ruolo in sorted(ruoli_trovati):
                        if ruolo not in ruoli_disponibili:
                            ruoli_disponibili.append(ruolo)
        except Exception as e:
            print(f"⚠️ Errore recupero ruoli: {e}")
            if len(ruoli_disponibili) <= 1:
                ruoli_disponibili = ["Tutti"] + ruoli_standard.copy()
        if len(ruoli_disponibili) <= 1:
            ruoli_disponibili = ["Tutti"] + ruoli_standard.copy()
        st.session_state[k] = ruoli_disponibili
        return ruoli_disponibili

    _TIPI_APPRENDIMENTO_ORDINE = ("analisi_soap", "codici_icd", "disfunzioni")

    def _etichetta_tipo_apprendimento(self, tipo):
        return {
            "analisi_soap": "Analisi SOAP",
            "codici_icd": "Codici ICD",
            "disfunzioni": "Disfunzioni",
        }.get(tipo or "", tipo or "Altro")

    def _df_riepilogo_apprendimenti(self, apps, include_col_tipo=False):
        """DataFrame sintetico per scansione rapida (stessa riga = stesso id sotto).

        «Saldo utilità» = utilizzi_positivi − utilizzi_negativi (voti «utile / poco utile»
        nella gestione apprendimenti). Non va confuso con lo stato di approvazione AI.
        """
        rows = []
        for app in apps:
            score = app["utilizzi_positivi"] - app["utilizzi_negativi"]
            stato = app["stato_approvazione"]
            if stato == "Approved":
                st_lbl = "Approvato"
            elif stato == "Rejected":
                st_lbl = "Rifiutato"
            else:
                st_lbl = "In attesa"
            preview = (app.get("correzione") or app.get("contenuto") or "").replace("\n", " ").strip()
            if len(preview) > 140:
                preview = preview[:137] + "..."
            r = {"ID": app["id"]}
            if include_col_tipo:
                r["Tipo"] = self._etichetta_tipo_apprendimento(app.get("tipo_contenuto"))
            r.update(
                {
                    "Stato": st_lbl,
                    "Saldo utilità": score,
                    "Utili +": app["utilizzi_positivi"],
                    "Utili −": app["utilizzi_negativi"],
                    "Data": app["data_creazione"],
                    "Autore": app["username"] or "—",
                    "Anteprima correzione": preview,
                }
            )
            rows.append(r)
        return pd.DataFrame(rows)

    def _render_scheda_apprendimento(
        self, app, user_role, mostra_tipo_nel_titolo=True, in_expander=True
    ):
        """Dettaglio apprendimento: confronto, correzione, approvazione (expander o pannello sotto tabella)."""
        score = app["utilizzi_positivi"] - app["utilizzi_negativi"]
        score_color = "🟢" if score > 0 else "🔴" if score < 0 else "🟡"

        stato = app["stato_approvazione"]
        if stato == "Approved":
            stato_badge = "Approvato"
        elif stato == "Rejected":
            stato_badge = "Rifiutato"
        else:
            stato_badge = "In attesa"

        tipo_part = f" · {app['tipo_contenuto']} " if mostra_tipo_nel_titolo else " · "
        exp_label = (
            f"#{app['id']}{tipo_part}· {score_color} {score} "
            f"(+{app['utilizzi_positivi']}/−{app['utilizzi_negativi']}) · {stato_badge}"
        )
        cm = (
            st.expander(exp_label, expanded=False)
            if in_expander
            else contextlib.nullcontext()
        )
        with cm:
            if not in_expander:
                tipo_hdr = (
                    f" · {self._etichetta_tipo_apprendimento(app.get('tipo_contenuto'))}"
                    if mostra_tipo_nel_titolo
                    else ""
                )
                st.subheader(f"Apprendimento #{app['id']}{tipo_hdr}")
                st.caption(
                    f"{stato_badge} · saldo utilità {score} (Utili+ {app['utilizzi_positivi']}, Utili− {app['utilizzi_negativi']})"
                )
            uid = st.session_state.user.get("user_id") if st.session_state.get("user") else None
            meta_a, meta_b = st.columns(2)
            with meta_a:
                st.caption(
                    f"**Da:** {app['username'] or 'Sistema'} · **Data:** {app['data_creazione']} · "
                    f"**Contesto:** {app['contesto'] or '—'}"
                )
            with meta_b:
                val_txt = "—"
                if app.get("sottoruolo_validatore") or app.get("validatore_username"):
                    val_txt = (app.get("sottoruolo_validatore") or "").strip()
                    if app.get("validatore_username"):
                        val_txt = f"{val_txt} ({app['validatore_username']})".strip()
                st.caption(
                    f"**Stato:** {stato_badge} · **Validazione:** {val_txt} · "
                    f"**Ultimo uso:** {app['data_ultimo_utilizzo'] or '—'}"
                )

            st.markdown(
                "**Confronto** — rosso: rimosso dall’originale; verde: aggiunto in correzione."
            )

            user_id = uid
            tipo_supervisore = None
            sottoruolo = None

            if user_id:
                try:
                    with self.auth.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            "SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?",
                            (user_id,),
                        )
                        result = cursor.fetchone()
                        if result:
                            tipo_supervisore = result[0]
                            sottoruolo = result[1]
                except Exception:
                    pass

            puo_vedere_originale = (
                user_role == "admin"
                or tipo_supervisore in ["Consulente Scientifico", "Consulente Clinico"]
                or sottoruolo in ["Consulente Scientifico", "Consulente Clinico"]
            )

            if puo_vedere_originale:
                if app.get("contenuto_originale_non_scrubbed"):
                    contenuto_originale = app["contenuto_originale_non_scrubbed"] or ""
                else:
                    contenuto_originale = app["contenuto"] or ""
                    contenuto_originale = self._rimuovi_scrubbing_per_admin(contenuto_originale)
                correzione_testo = app.get("correzione") or ""
            else:
                contenuto_originale = app["contenuto"] or ""
                correzione_testo = app.get("correzione") or ""

            html_originale, html_corretto = self._highlight_differences(
                contenuto_originale, correzione_testo
            )

            col_orig, col_corr = st.columns(2)

            with col_orig:
                st.markdown("**Testo originale (AI)**")
                st.caption("Output automatico da confrontare")
                if html_originale:
                    st.markdown(
                        f'<div style="background-color: #fff5f5; padding: 15px; border-radius: 8px; border: 2px solid #dc3545; min-height: 250px; max-height: 400px; overflow-y: auto; white-space: pre-wrap; word-wrap: break-word; font-family: monospace; font-size: 0.9em; line-height: 1.6; color: #000000;">{html_originale}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.info("⚠️ Nessun contenuto originale disponibile")

            with col_corr:
                st.markdown("**Correzione proposta**")
                st.caption("Versione del professionista")
                if html_corretto:
                    st.markdown(
                        f'<div style="background-color: #f0fff4; padding: 15px; border-radius: 8px; border: 2px solid #28a745; min-height: 250px; max-height: 400px; overflow-y: auto; white-space: pre-wrap; word-wrap: break-word; font-family: monospace; font-size: 0.9em; line-height: 1.6; color: #000000;">{html_corretto}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.warning(
                        "⚠️ Nessuna correzione disponibile - questo apprendimento potrebbe essere incompleto"
                    )

            if contenuto_originale and correzione_testo:
                import difflib

                diff = list(
                    difflib.unified_diff(
                        contenuto_originale.splitlines(keepends=True),
                        correzione_testo.splitlines(keepends=True),
                        lineterm="",
                    )
                )
                num_modifiche = len(
                    [
                        d
                        for d in diff
                        if d.startswith(("+", "-")) and not d.startswith(("+++", "---"))
                    ]
                )
                if num_modifiche > 0:
                    with st.expander("Statistiche confronto (opzionale)", expanded=False):
                        col_summary = st.columns(3)
                        with col_summary[0]:
                            st.metric("Modifiche (circa)", num_modifiche)
                        with col_summary[1]:
                            lunghezza_orig = len(contenuto_originale.split())
                            lunghezza_corr = len(correzione_testo.split())
                            diff_parole = lunghezza_corr - lunghezza_orig
                            st.metric("Δ parole", f"{diff_parole:+d}")
                        with col_summary[2]:
                            similarita = difflib.SequenceMatcher(
                                None, contenuto_originale, correzione_testo
                            ).ratio()
                            st.metric("Similarità", f"{similarita * 100:.1f}%")

            st.markdown("**Correzione (modificabile)**")
            correzione_edit = st.text_area(
                "Testo correzione",
                value=correzione_testo,
                height=200,
                key=f"correction_{app['id']}",
                help="Testo usato dall’AI dopo l’approvazione.",
                label_visibility="collapsed",
            )
            puo_agire = self._puo_agire_sugli_apprendimenti(uid, user_role)
            if puo_agire:
                if st.button(
                    "Salva correzione",
                    key=f"save_{app['id']}",
                    type="primary",
                    width="stretch",
                ):
                    if correzione_edit != correzione_testo:
                        if self._aggiorna_apprendimento(app["id"], correzione_edit):
                            st.success("Correzione salvata.")
                            st.rerun()
                        else:
                            st.error("Salvataggio non riuscito.")
                    else:
                        st.info("Nessuna modifica da salvare.")
            else:
                st.caption("Solo lettura: solo admin e consulente clinico possono modificare.")

            st.markdown("**Approvazione**")
            if not puo_agire:
                st.caption("Solo admin e consulente clinico possono approvare o rifiutare.")
            else:
                stato_attuale = app["stato_approvazione"]
                sottoruolo_badge = ""
                if uid:
                    try:
                        with self.auth.db.get_connection() as conn:
                            cursor = conn.cursor()
                            cursor.execute(
                                "SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?",
                                (uid,),
                            )
                            result = cursor.fetchone()
                            if result:
                                sottoruolo_badge = (result[0] or result[1] or "").strip()
                    except Exception:
                        pass
                col_rap1, col_rap2, col_rap3 = st.columns(3)
                with col_rap1:
                    if stato_attuale != "Approved":
                        label_approva = (
                            f"Approva ({sottoruolo_badge})" if sottoruolo_badge else "Approva"
                        )
                        if st.button(
                            label_approva,
                            key=f"quick_approve_{app['id']}",
                            width="stretch",
                            type="primary",
                        ):
                            if self._approva_apprendimento(app["id"]):
                                st.success("Apprendimento approvato.")
                                st.rerun()
                    else:
                        st.caption("Già approvato")
                with col_rap2:
                    if stato_attuale != "Rejected":
                        if st.button(
                            "Rifiuta",
                            key=f"quick_reject_{app['id']}",
                            width="stretch",
                        ):
                            if self._rifiuta_apprendimento(app["id"]):
                                st.success("Apprendimento rifiutato.")
                                st.rerun()
                    else:
                        st.caption("Già rifiutato")
                with col_rap3:
                    if stato_attuale != "Pending":
                        if st.button(
                            "Riporta in attesa",
                            key=f"quick_reset_{app['id']}",
                            width="stretch",
                        ):
                            if self._cambia_stato_apprendimento(app["id"], "Pending"):
                                st.success("Stato aggiornato.")
                                st.rerun()
                    else:
                        st.caption("Già in attesa")

            with st.expander("Elimina o voto utilità", expanded=False):
                if puo_agire:
                    st.caption(
                        "Eliminazione irreversibile. Il voto utilità è separato dallo stato di approvazione."
                    )
                    conferma_elimina_key = f"confirm_delete_{app['id']}"
                    conferma_elimina = st.checkbox(
                        "Confermo di voler eliminare questo apprendimento",
                        key=conferma_elimina_key,
                    )
                    if conferma_elimina:
                        if st.button(
                            "Elimina definitivamente",
                            key=f"delete_{app['id']}",
                            type="secondary",
                            width="stretch",
                        ):
                            if self._elimina_apprendimento(app["id"]):
                                if conferma_elimina_key in st.session_state:
                                    del st.session_state[conferma_elimina_key]
                                st.success("Apprendimento eliminato.")
                                st.rerun()
                            else:
                                st.error("Eliminazione non riuscita.")
                    st.markdown("**Voto utilità**")
                    col_fb1, col_fb2 = st.columns(2)
                    with col_fb1:
                        if st.button(
                            "Segnala utile",
                            key=f"pos_{app['id']}",
                            width="stretch",
                        ):
                            if self._aggiungi_feedback_positivo(app["id"]):
                                st.success("Feedback positivo registrato.")
                                st.rerun()
                    with col_fb2:
                        if st.button(
                            "Segnala poco utile",
                            key=f"neg_{app['id']}",
                            width="stretch",
                        ):
                            if self._aggiungi_feedback_negativo(app["id"]):
                                st.success("Feedback negativo registrato.")
                                st.rerun()
                else:
                    st.caption("Azione non disponibile per il tuo ruolo.")

    def _mostra_lista_apprendimenti(self):
        """Mostra la lista degli apprendimenti con opzioni di modifica/eliminazione e approvazione"""
        st.subheader("Elenco")
        user_role = st.session_state.user.get("ruolo") if st.session_state.get("user") else None

        c_st, c_tp = st.columns(2)
        with c_st:
            filtro_stato = st.selectbox(
                "Stato",
                ["Tutti", "In attesa", "Approvati", "Rifiutati"],
                key="apprendimenti_filtro_stato",
                help="Filtra per stato di approvazione nel database",
            )
        with c_tp:
            filtro_tipo = st.selectbox(
                "Tipo contenuto",
                ["Tutti", "analisi_soap", "codici_icd", "disfunzioni"],
                key="apprendimenti_filtro_tipo",
            )

        with st.expander("Altri filtri (ruolo, saldo utilità, ordinamento)", expanded=False):
            r1, r2, r3 = st.columns(3)
            with r1:
                ruoli_disponibili = self._opzioni_ruoli_filtro_cached()
                filtro_ruolo = st.selectbox(
                    "Ruolo validatore",
                    ruoli_disponibili,
                    key="filtro_ruolo_apprendimenti",
                )
            with r2:
                filtro_score = st.selectbox(
                    "Saldo utilità (Utili+ − Utili−)",
                    ["Tutti", "Solo positivi", "Solo negativi", "Neutri"],
                    key="apprendimenti_filtro_score",
                    help="Filtra per differenza tra voti utile e poco utile, non per stato Approvato/Rifiutato.",
                )
            with r3:
                ordine = st.selectbox(
                    "Ordina per",
                    [
                        "Saldo utilità (decrescente)",
                        "Utilizzi positivi",
                        "Data creazione",
                        "Data ultimo utilizzo",
                        "Stato approvazione",
                    ],
                    key="apprendimenti_ordine",
                )
        
        # Recupera apprendimenti
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Verifica se esiste colonna contenuto_originale_non_scrubbed
                cursor.execute("PRAGMA table_info(_apprendimento_ai)")
                columns_info = cursor.fetchall()
                columns = [col[1] for col in columns_info]
                has_originale_non_scrubbed = 'contenuto_originale_non_scrubbed' in columns
                
                if has_originale_non_scrubbed:
                    query = '''
                    SELECT 
                        a.id, a.tipo_contenuto, a.contenuto, a.correzione,
                        a.utilizzi_positivi, a.utilizzi_negativi,
                        a.data_creazione, a.data_ultimo_utilizzo, a.contesto,
                            u.username, a.stato_approvazione, a.id_validatore, a.sottoruolo_validatore,
                            u_val.username as validatore_username, a.contenuto_originale_non_scrubbed
                    FROM _apprendimento_ai a
                    LEFT JOIN utenti u ON a.user_id = u.id
                        LEFT JOIN utenti u_val ON a.id_validatore = u_val.id
                    '''
                else:
                    query = '''
                        SELECT 
                            a.id, a.tipo_contenuto, a.contenuto, a.correzione,
                            a.utilizzi_positivi, a.utilizzi_negativi,
                            a.data_creazione, a.data_ultimo_utilizzo, a.contesto,
                            u.username, a.stato_approvazione, a.id_validatore, a.sottoruolo_validatore,
                            u_val.username as validatore_username, NULL as contenuto_originale_non_scrubbed
                        FROM _apprendimento_ai a
                        LEFT JOIN utenti u ON a.user_id = u.id
                        LEFT JOIN utenti u_val ON a.id_validatore = u_val.id
                '''
                
                conditions = []
                params = []
                
                # Applica filtri
                if filtro_tipo != "Tutti":
                    conditions.append("a.tipo_contenuto = ?")
                    params.append(filtro_tipo)
                
                if filtro_ruolo != "Tutti":
                    conditions.append("a.sottoruolo_validatore = ?")
                    params.append(filtro_ruolo)

                if filtro_stato == "In attesa":
                    conditions.append(
                        "(a.stato_approvazione IS NULL OR a.stato_approvazione = 'Pending')"
                    )
                elif filtro_stato == "Approvati":
                    conditions.append("a.stato_approvazione = 'Approved'")
                elif filtro_stato == "Rifiutati":
                    conditions.append("a.stato_approvazione = 'Rejected'")
                
                if conditions:
                    query += " WHERE " + " AND ".join(conditions)
                
                # Aggiungi ordinamento
                if ordine == "Saldo utilità (decrescente)":
                    query += " ORDER BY (a.utilizzi_positivi - a.utilizzi_negativi) DESC"
                elif ordine == "Utilizzi positivi":
                    query += " ORDER BY a.utilizzi_positivi DESC"
                elif ordine == "Data creazione":
                    query += " ORDER BY a.data_creazione DESC"
                elif ordine == "Stato approvazione":
                    query += " ORDER BY a.stato_approvazione, a.data_creazione DESC"
                else:
                    query += " ORDER BY a.data_ultimo_utilizzo DESC NULLS LAST"
                
                cursor.execute(query, params)
                rows = cursor.fetchall()
                
                if not rows:
                    st.info("Nessun apprendimento trovato.")
                    return
                
                # Applica filtro score
                apprendimenti = []
                for row in rows:
                    score = row[4] - row[5]  # positivi - negativi
                    if filtro_score == "Solo positivi" and score <= 0:
                        continue
                    elif filtro_score == "Solo negativi" and score >= 0:
                        continue
                    elif filtro_score == "Neutri" and score != 0:
                        continue
                    
                    apprendimenti.append({
                        'id': row[0],
                        'tipo_contenuto': row[1],
                        'contenuto': row[2],
                        'correzione': row[3],
                        'utilizzi_positivi': row[4],
                        'utilizzi_negativi': row[5],
                        'data_creazione': row[6],
                        'data_ultimo_utilizzo': row[7],
                        'contesto': row[8],
                        'username': row[9],
                        'stato_approvazione': row[10] or 'Pending',
                        'id_validatore': row[11],
                        'sottoruolo_validatore': row[12],
                        'validatore_username': row[13],
                        'contenuto_originale_non_scrubbed': row[14] if len(row) > 14 else None
                    })
                
                # Mostra apprendimenti: tabella interattiva (selezione riga) + pannello dettaglio
                def _blocco_tabella_e_schede(
                    subset, mostra_tipo_tabella, mostra_tipo_titolo_scheda, table_key
                ):
                    if not subset:
                        st.caption("Nessun elemento in questa categoria con i filtri attuali.")
                        return
                    df_sum = self._df_riepilogo_apprendimenti(
                        subset, include_col_tipo=mostra_tipo_tabella
                    )
                    column_config = {
                        "ID": st.column_config.NumberColumn("ID", width="small", format="%.0f"),
                        "Stato": st.column_config.TextColumn(
                            "Stato",
                            width="small",
                            help="Approvazione dell’apprendimento (Pending / Approvato / Rifiutato).",
                        ),
                        "Saldo utilità": st.column_config.NumberColumn(
                            "Saldo utilità",
                            width="small",
                            format="%.0f",
                            help="Utili+ minus Utili−: quante volte è stato segnalato «utile» meno «poco utile». Non è lo stato di approvazione.",
                        ),
                        "Utili +": st.column_config.NumberColumn(
                            "Utili +",
                            width="small",
                            format="%.0f",
                            help="Conteggio «Segnala utile» su questa voce.",
                        ),
                        "Utili −": st.column_config.NumberColumn(
                            "Utili −",
                            width="small",
                            format="%.0f",
                            help="Conteggio «Segnala poco utile» su questa voce.",
                        ),
                        "Data": st.column_config.TextColumn("Data", width="medium"),
                        "Autore": st.column_config.TextColumn("Autore", width="small"),
                        "Anteprima correzione": st.column_config.TextColumn(
                            "Anteprima correzione", width="large"
                        ),
                    }
                    if mostra_tipo_tabella:
                        column_config["Tipo"] = st.column_config.TextColumn(
                            "Tipo", width="small"
                        )

                    event = st.dataframe(
                        df_sum,
                        column_config=column_config,
                        use_container_width=True,
                        hide_index=True,
                        height=min(420, max(120, 42 + 36 * len(subset))),
                        on_select="rerun",
                        selection_mode="single-row",
                        key=table_key,
                    )
                    st.caption(
                        "**Saldo utilità** = Utili+ − Utili− (voti di utilità dal pannello azioni; "
                        "non è la qualità clinica né lo **Stato** di approvazione). "
                        "Seleziona una riga: sotto compaiono confronto, modifica e approvazione."
                    )

                    rows_sel = []
                    if event is not None:
                        sel = getattr(event, "selection", None)
                        if sel is not None:
                            rows_sel = list(getattr(sel, "rows", None) or ())

                    if not rows_sel:
                        st.info("Seleziona una riga nella tabella qui sopra.")
                        return
                    try:
                        row_i = int(rows_sel[0])
                        app_id = int(df_sum.iloc[row_i]["ID"])
                    except (IndexError, KeyError, ValueError, TypeError):
                        st.warning("Selezione non valida. Riprova.")
                        return

                    app_sel = next((a for a in subset if a["id"] == app_id), None)
                    if not app_sel:
                        st.warning("Record non trovato.")
                        return

                    st.divider()
                    self._render_scheda_apprendimento(
                        app_sel,
                        user_role,
                        mostra_tipo_nel_titolo=mostra_tipo_titolo_scheda,
                        in_expander=False,
                    )

                if filtro_tipo == "Tutti":
                    by_tipo = {t: [] for t in self._TIPI_APPRENDIMENTO_ORDINE}
                    altri = []
                    for app in apprendimenti:
                        t = app.get("tipo_contenuto") or ""
                        if t in by_tipo:
                            by_tipo[t].append(app)
                        else:
                            altri.append(app)
                    tab_labels = [
                        f"{self._etichetta_tipo_apprendimento(t)} ({len(by_tipo[t])})"
                        for t in self._TIPI_APPRENDIMENTO_ORDINE
                    ]
                    subset_lists = [by_tipo[t] for t in self._TIPI_APPRENDIMENTO_ORDINE]
                    if altri:
                        tab_labels.append(
                            f"Altri tipi ({len(altri)})"
                        )
                        subset_lists.append(altri)
                    tabs = st.tabs(tab_labels)
                    has_altri = bool(altri)
                    tab_keys = [
                        "apprendimenti_grid_soap",
                        "apprendimenti_grid_icd",
                        "apprendimenti_grid_disfunzioni",
                    ]
                    if has_altri:
                        tab_keys.append("apprendimenti_grid_altri")
                    for idx, subset in enumerate(subset_lists):
                        with tabs[idx]:
                            is_altri_tab = has_altri and idx == len(subset_lists) - 1
                            _blocco_tabella_e_schede(
                                subset,
                                mostra_tipo_tabella=is_altri_tab,
                                mostra_tipo_titolo_scheda=is_altri_tab,
                                table_key=tab_keys[idx],
                            )
                else:
                    _blocco_tabella_e_schede(
                        apprendimenti,
                        mostra_tipo_tabella=False,
                        mostra_tipo_titolo_scheda=True,
                        table_key="apprendimenti_grid_filtered",
                    )

                
        except Exception as e:
            st.error(f"❌ Errore: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
    def _aggiorna_apprendimento(self, app_id, nuova_correzione, motivo_modifica=None):
        """Aggiorna un apprendimento, salva versione nello storico e registra audit log"""
        try:
            # ✅ Verifica permessi: solo Admin e Consulenti Clinici possono agire
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            if not self._puo_agire_sugli_apprendimenti(user_id, user_role):
                return False
            tipo_supervisore = None
            
            if user_role == 'supervisore' and user_id:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result and result[0]:
                        tipo_supervisore = result[0]
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ NUOVO: Recupera correzione attuale per salvare nello storico
                cursor.execute('SELECT correzione, contesto FROM _apprendimento_ai WHERE id = ?', (app_id,))
                risultato = cursor.fetchone()
                if not risultato:
                    return False
                
                correzione_attuale = risultato[0]
                contesto_attuale = risultato[1]
                
                # ✅ NUOVO: Salva versione corrente nello storico (solo se correzione è cambiata)
                if correzione_attuale != nuova_correzione:
                    # Calcola numero versione
                    cursor.execute('''
                        SELECT COALESCE(MAX(versione), 0) + 1
                        FROM _apprendimento_ai_storico
                        WHERE apprendimento_id = ?
                    ''', (app_id,))
                    nuova_versione = cursor.fetchone()[0] or 1
                    
                    # Salva nello storico
                    cursor.execute('''
                        INSERT INTO _apprendimento_ai_storico 
                        (apprendimento_id, versione, correzione, contesto, modificato_da, motivo_modifica)
                        VALUES (?, ?, ?, ?, ?, ?)
                    ''', (app_id, nuova_versione, correzione_attuale, contesto_attuale, user_id, motivo_modifica))
                
                # Aggiungi tipo_supervisore al contesto se presente
                nuovo_contesto = contesto_attuale or ""
                if tipo_supervisore:
                    if nuovo_contesto:
                        nuovo_contesto += f" | Tipo Supervisore: {tipo_supervisore}"
                    else:
                        nuovo_contesto = f"Tipo Supervisore: {tipo_supervisore}"
                
                cursor.execute('''
                    UPDATE _apprendimento_ai
                    SET correzione = ?, data_ultimo_utilizzo = CURRENT_TIMESTAMP, contesto = ?
                    WHERE id = ?
                ''', (nuova_correzione, nuovo_contesto, app_id))
                conn.commit()
                
                # ✅ NUOVO: Log audit
                if correzione_attuale != nuova_correzione:
                    self.evolutive_analysis._log_azione_apprendimento(
                        app_id,
                        'modified',
                        motivo=motivo_modifica or "Modifica correzione",
                        dettagli={'versione_precedente': correzione_attuale[:100], 'versione_nuova': nuova_correzione[:100]}
                    )
                
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore aggiornamento: {e}")
            import traceback
            print(traceback.format_exc())
            return False
    
    def _elimina_apprendimento(self, app_id):
        """Elimina un apprendimento e registra audit log"""
        try:
            # ✅ Verifica permessi: solo Admin e Consulenti Clinici possono agire
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            if not self._puo_agire_sugli_apprendimenti(user_id, user_role):
                return False
            
            # ✅ NUOVO: Log audit PRIMA dell'eliminazione (per avere i dati)
            self.evolutive_analysis._log_azione_apprendimento(
                app_id,
                'deleted',
                motivo="Apprendimento eliminato",
                dettagli={'eliminato_da': user_id}
            )
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM _apprendimento_ai WHERE id = ?', (app_id,))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore eliminazione: {e}")
            return False
    
    def _aggiungi_feedback_positivo(self, app_id):
        """Aggiunge un feedback positivo e registra il sottoruolo del supervisore"""
        try:
            # ✅ Verifica permessi: solo Admin e Consulenti Clinici possono agire
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            if not self._puo_agire_sugli_apprendimenti(user_id, user_role):
                return False
            tipo_supervisore = None
            
            if user_role == 'supervisore' and user_id:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result and result[0]:
                        tipo_supervisore = result[0]
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                # Recupera contesto attuale
                cursor.execute('SELECT contesto FROM _apprendimento_ai WHERE id = ?', (app_id,))
                contesto_attuale = cursor.fetchone()
                contesto_attuale = contesto_attuale[0] if contesto_attuale else None
                
                # Aggiungi tipo_supervisore al contesto se presente
                nuovo_contesto = contesto_attuale or ""
                if tipo_supervisore:
                    if nuovo_contesto:
                        nuovo_contesto += f" | Tipo Supervisore: {tipo_supervisore}"
                    else:
                        nuovo_contesto = f"Tipo Supervisore: {tipo_supervisore}"
                
                cursor.execute('''
                    UPDATE _apprendimento_ai
                    SET utilizzi_positivi = utilizzi_positivi + 1,
                        data_ultimo_utilizzo = CURRENT_TIMESTAMP,
                        contesto = ?
                    WHERE id = ?
                ''', (nuovo_contesto, app_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore feedback positivo: {e}")
            return False
    
    def _aggiungi_feedback_negativo(self, app_id):
        """Aggiunge un feedback negativo e registra il sottoruolo del supervisore"""
        try:
            # ✅ Verifica permessi: solo Admin e Consulenti Clinici possono agire
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            if not self._puo_agire_sugli_apprendimenti(user_id, user_role):
                return False
            tipo_supervisore = None
            
            if user_role == 'supervisore' and user_id:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result and result[0]:
                        tipo_supervisore = result[0]
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                # Recupera contesto attuale
                cursor.execute('SELECT contesto FROM _apprendimento_ai WHERE id = ?', (app_id,))
                contesto_attuale = cursor.fetchone()
                contesto_attuale = contesto_attuale[0] if contesto_attuale else None
                
                # Aggiungi tipo_supervisore al contesto se presente
                nuovo_contesto = contesto_attuale or ""
                if tipo_supervisore:
                    if nuovo_contesto:
                        nuovo_contesto += f" | Tipo Supervisore: {tipo_supervisore}"
                    else:
                        nuovo_contesto = f"Tipo Supervisore: {tipo_supervisore}"
                
                    cursor.execute('''
                        UPDATE _apprendimento_ai
                        SET utilizzi_negativi = utilizzi_negativi + 1,
                            contesto = ?
                        WHERE id = ?
                    ''', (nuovo_contesto, app_id))
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore feedback negativo: {e}")
            return False
    
    def _approva_apprendimento(self, app_id):
        """
        Approva un apprendimento e registra il validatore e il sottoruolo.
        ✅ PRIVACY A VALLE: Applica scrubbing SOLO quando si approva (stato Approved).
        Il testo originale viene pulito prima di renderlo disponibile all'AI.
        """
        try:
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            if user_role not in ['admin', 'supervisore']:
                return False
            
            # Recupera tipo_supervisore o sottoruolo dell'utente
            tipo_supervisore = None
            sottoruolo = None
            
            if user_id:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        tipo_supervisore = result[0]
                        sottoruolo = result[1]
            
            # Determina sottoruolo_validatore: priorità a tipo_supervisore, poi sottoruolo
            sottoruolo_validatore = tipo_supervisore or sottoruolo
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ Recupera il testo originale (non scrubbed) e la correzione
                cursor.execute('''
                    SELECT contenuto_originale_non_scrubbed, correzione, contenuto, tipo_contenuto
                    FROM _apprendimento_ai
                    WHERE id = ?
                ''', (app_id,))
                result = cursor.fetchone()
                
                if not result:
                    return False
                
                contenuto_originale_non_scrubbed = result[0]
                correzione_non_scrubbed = result[1]
                contenuto_attuale = result[2]
                tipo_contenuto = result[3]
                
                # ✅ Applica scrubbing SOLO quando si approva
                # Usa contenuto_originale_non_scrubbed se disponibile, altrimenti contenuto_attuale
                testo_da_scrub = contenuto_originale_non_scrubbed if contenuto_originale_non_scrubbed else contenuto_attuale
                correzione_da_scrub = correzione_non_scrubbed if correzione_non_scrubbed else result[1]
                
                # Applica scrubbing
                contenuto_scrubbed = self.evolutive_analysis._scrub_nomi_propri(testo_da_scrub) if testo_da_scrub else None
                correzione_scrubbed = self.evolutive_analysis._scrub_nomi_propri(correzione_da_scrub) if correzione_da_scrub else None
                
                # ✅ Aggiorna con stato Approved e testo scrubbed
                cursor.execute('''
                    UPDATE _apprendimento_ai
                    SET stato_approvazione = 'Approved',
                        id_validatore = ?,
                        sottoruolo_validatore = ?,
                        contenuto = COALESCE(?, contenuto),
                        correzione = COALESCE(?, correzione)
                    WHERE id = ?
                ''', (user_id, sottoruolo_validatore, contenuto_scrubbed[:500] if contenuto_scrubbed else None, correzione_scrubbed if correzione_scrubbed else None, app_id))
                conn.commit()
                
                # ✅ NUOVO: Log audit
                self.evolutive_analysis._log_azione_apprendimento(
                    app_id,
                    'approved',
                    motivo=f"Approvato da {sottoruolo_validatore or 'Admin'}",
                    dettagli={'sottoruolo_validatore': sottoruolo_validatore, 'id_validatore': user_id}
                )
                
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore approvazione: {e}")
            import traceback
            print(traceback.format_exc())
            return False
    
    def _cambia_stato_apprendimento(self, app_id, nuovo_stato):
        """
        Cambia lo stato di un apprendimento.
        Permette di modificare lo stato in qualsiasi momento (Pending, Approved, Rejected).
        Solo Admin e Consulenti Clinici possono eseguire questa azione.
        """
        try:
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            # ✅ Verifica permessi: solo Admin e Consulenti Clinici possono agire
            if not self._puo_agire_sugli_apprendimenti(user_id, user_role):
                return False
            
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Se si sta approvando, applica scrubbing e registra validatore
                if nuovo_stato == 'Approved':
                    # Recupera tipo_supervisore o sottoruolo dell'utente
                    tipo_supervisore = None
                    sottoruolo = None
                    if user_id:
                        cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                        result = cursor.fetchone()
                        if result:
                            tipo_supervisore = result[0]
                            sottoruolo = result[1]
                    
                    sottoruolo_validatore = tipo_supervisore or sottoruolo
                    
                    # Recupera il testo originale (non scrubbed) e la correzione
                    cursor.execute('''
                        SELECT contenuto_originale_non_scrubbed, correzione, contenuto, tipo_contenuto
                        FROM _apprendimento_ai
                        WHERE id = ?
                    ''', (app_id,))
                    result = cursor.fetchone()
                    
                    if not result:
                        return False
                    
                    contenuto_originale_non_scrubbed = result[0]
                    correzione_non_scrubbed = result[1]
                    contenuto_attuale = result[2]
                    
                    # Applica scrubbing solo ora che si approva
                    # Usa contenuto_originale_non_scrubbed se disponibile, altrimenti contenuto_attuale
                    testo_da_scrub = contenuto_originale_non_scrubbed if contenuto_originale_non_scrubbed else contenuto_attuale
                    correzione_da_scrub = correzione_non_scrubbed if correzione_non_scrubbed else result[1]
                    
                    # Applica scrubbing
                    contenuto_scrubbed = self.evolutive_analysis._scrub_nomi_propri(testo_da_scrub) if testo_da_scrub else None
                    correzione_scrubbed = self.evolutive_analysis._scrub_nomi_propri(correzione_da_scrub) if correzione_da_scrub else None
                    
                    # Aggiorna con stato Approved, scrubbing applicato e validatore
                    cursor.execute('''
                        UPDATE _apprendimento_ai 
                        SET stato_approvazione = ?,
                            id_validatore = ?,
                            sottoruolo_validatore = ?,
                            contenuto = COALESCE(?, contenuto),
                            correzione = COALESCE(?, correzione)
                        WHERE id = ?
                    ''', (nuovo_stato, user_id, sottoruolo_validatore, contenuto_scrubbed[:500] if contenuto_scrubbed else None, correzione_scrubbed if correzione_scrubbed else None, app_id))
                    
                    # ✅ NUOVO: Log audit per approvazione
                    self.evolutive_analysis._log_azione_apprendimento(
                        app_id,
                        'approved',
                        motivo=f"Approvato da {sottoruolo_validatore or 'Admin'}",
                        dettagli={'sottoruolo_validatore': sottoruolo_validatore, 'id_validatore': user_id}
                    )
                elif nuovo_stato == 'Rejected':
                    # Per Rejected, registra validatore ma non applica scrubbing
                    tipo_supervisore = None
                    sottoruolo = None
                    if user_id:
                        cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                        result = cursor.fetchone()
                        if result:
                            tipo_supervisore = result[0]
                            sottoruolo = result[1]
                    
                    sottoruolo_validatore = tipo_supervisore or sottoruolo
                    
                    cursor.execute('''
                        UPDATE _apprendimento_ai 
                        SET stato_approvazione = ?,
                            id_validatore = ?,
                            sottoruolo_validatore = ?
                        WHERE id = ?
                    ''', (nuovo_stato, user_id, sottoruolo_validatore, app_id))
                    
                    # ✅ NUOVO: Log audit per rifiuto
                    self.evolutive_analysis._log_azione_apprendimento(
                        app_id,
                        'rejected',
                        motivo=f"Rifiutato da {sottoruolo_validatore or 'Admin'}",
                        dettagli={'sottoruolo_validatore': sottoruolo_validatore, 'id_validatore': user_id}
                    )
                else:  # Pending
                    # Per Pending, rimuovi validatore e sottoruolo (torna allo stato iniziale)
                    cursor.execute('''
                        UPDATE _apprendimento_ai 
                        SET stato_approvazione = ?,
                            id_validatore = NULL,
                            sottoruolo_validatore = NULL
                        WHERE id = ?
                    ''', (nuovo_stato, app_id))
                    
                    # ✅ NUOVO: Log audit per ripristino a Pending
                    self.evolutive_analysis._log_azione_apprendimento(
                        app_id,
                        'modified',
                        motivo="Stato ripristinato a 'In Attesa'",
                        dettagli={'nuovo_stato': 'Pending'}
                    )
                
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            print(f"⚠️ Errore cambio stato apprendimento: {e}")
            import traceback
            print(traceback.format_exc())
            return False
    
    def _rifiuta_apprendimento(self, app_id):
        """Rifiuta un apprendimento e registra il validatore e il sottoruolo"""
        return self._cambia_stato_apprendimento(app_id, 'Rejected')
    
    def _mostra_statistiche_dettagliate(self):
        """Mostra statistiche dettagliate degli apprendimenti"""
        st.subheader("📊 Statistiche Dettagliate")
        
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Statistiche per tipo
                cursor.execute('''
                    SELECT 
                        tipo_contenuto,
                        COUNT(*) as count,
                        SUM(utilizzi_positivi) as tot_positivi,
                        SUM(utilizzi_negativi) as tot_negativi,
                        AVG(utilizzi_positivi - utilizzi_negativi) as score_medio
                    FROM _apprendimento_ai
                    GROUP BY tipo_contenuto
                ''')
                
                stats_tipo = cursor.fetchall()
                
                if stats_tipo:
                    st.write("**Statistiche per Tipo di Contenuto:**")
                    df_tipo = pd.DataFrame(stats_tipo, columns=['Tipo', 'Conteggio', 'Positivi', 'Negativi', 'Score Medio'])
                    st.dataframe(df_tipo, width='stretch')
                    
                    # Grafico a barre
                    fig = px.bar(df_tipo, x='Tipo', y='Score Medio', title='Score Medio per Tipo')
                    st.plotly_chart(fig, width='stretch')
                
                # Top 10 apprendimenti più utilizzati
                cursor.execute('''
                    SELECT 
                        tipo_contenuto,
                        contenuto,
                        correzione,
                        utilizzi_positivi,
                        utilizzi_negativi,
                        (utilizzi_positivi - utilizzi_negativi) as score
                    FROM _apprendimento_ai
                    ORDER BY (utilizzi_positivi - utilizzi_negativi) DESC
                    LIMIT 10
                ''')
                
                top_apprendimenti = cursor.fetchall()
                
                if top_apprendimenti:
                    st.write("**Top 10 Apprendimenti (per Score):**")
                    df_top = pd.DataFrame(top_apprendimenti, columns=['Tipo', 'Contenuto', 'Correzione', 'Positivi', 'Negativi', 'Score'])
                    st.dataframe(df_top, width='stretch')
                
                # Apprendimenti per utente
                cursor.execute('''
                    SELECT 
                        u.username,
                        COUNT(*) as count,
                        SUM(a.utilizzi_positivi) as tot_positivi
                    FROM _apprendimento_ai a
                    LEFT JOIN utenti u ON a.user_id = u.id
                    GROUP BY u.username
                    ORDER BY count DESC
                ''')
                
                stats_utente = cursor.fetchall()
                
                if stats_utente:
                    st.write("**Apprendimenti per Utente:**")
                    df_utente = pd.DataFrame(stats_utente, columns=['Utente', 'Conteggio', 'Totale Positivi'])
                    st.dataframe(df_utente, width='stretch')
                
        except Exception as e:
            st.error(f"❌ Errore: {str(e)}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
    def _mostra_esportazione(self):
        """Mostra opzioni di esportazione"""
        st.subheader("💾 Esportazione Apprendimenti")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.write("**Esporta in formato JSON:**")
            if st.button("📥 Esporta Tutti (JSON)", type="primary"):
                try:
                    with self.auth.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute('''
                            SELECT 
                                tipo_contenuto, contenuto, correzione,
                                utilizzi_positivi, utilizzi_negativi,
                                data_creazione, contesto
                            FROM _apprendimento_ai
                        ''')
                        
                        rows = cursor.fetchall()
                        apprendimenti = []
                        for row in rows:
                            apprendimenti.append({
                                'tipo_contenuto': row[0],
                                'contenuto': row[1],
                                'correzione': row[2],
                                'utilizzi_positivi': row[3],
                                'utilizzi_negativi': row[4],
                                'data_creazione': row[5],
                                'contesto': row[6]
                            })
                        
                        json_data = json.dumps(apprendimenti, indent=2, ensure_ascii=False, default=str)
                        st.download_button(
                            label="⬇️ Scarica JSON",
                            data=json_data,
                            file_name=f"apprendimenti_ai_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                            mime="application/json"
                        )
                except Exception as e:
                    st.error(f"❌ Errore: {str(e)}")
        
        with col2:
            st.write("**Esporta in formato CSV:**")
            if st.button("📥 Esporta Tutti (CSV)", type="primary"):
                try:
                    with self.auth.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute('''
                            SELECT 
                                tipo_contenuto, contenuto, correzione,
                                utilizzi_positivi, utilizzi_negativi,
                                data_creazione, contesto
                            FROM _apprendimento_ai
                        ''')
                        
                        rows = cursor.fetchall()
                        df = pd.DataFrame(rows, columns=['Tipo', 'Contenuto', 'Correzione', 'Positivi', 'Negativi', 'Data', 'Contesto'])
                        csv = df.to_csv(index=False)
                        st.download_button(
                            label="⬇️ Scarica CSV",
                            data=csv,
                            file_name=f"apprendimenti_ai_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                            mime="text/csv"
                        )
                except Exception as e:
                    st.error(f"❌ Errore: {str(e)}")
                
                st.markdown("---")
        st.write("**Filtra per esportazione:**")
        
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            filtro_tipo_export = st.selectbox("Tipo contenuto", ["Tutti", "analisi_soap", "codici_icd", "disfunzioni"], key="export_tipo")
        with col_f2:
            min_score = st.number_input("Score minimo", min_value=-100, max_value=100, value=0, key="export_score")
        
        if st.button("📥 Esporta Filtrati (JSON)", type="secondary"):
            try:
                with self.auth.db.get_connection() as conn:
                    cursor = conn.cursor()
                    
                    query = '''
                        SELECT 
                            tipo_contenuto, contenuto, correzione,
                            utilizzi_positivi, utilizzi_negativi,
                            data_creazione, contesto
                        FROM _apprendimento_ai
                        WHERE (utilizzi_positivi - utilizzi_negativi) >= ?
                    '''
                    params = [min_score]
                    
                    if filtro_tipo_export != "Tutti":
                        query += " AND tipo_contenuto = ?"
                        params.append(filtro_tipo_export)
                    
                    cursor.execute(query, params)
                    rows = cursor.fetchall()
                    
                    apprendimenti = []
                    for row in rows:
                        apprendimenti.append({
                            'tipo_contenuto': row[0],
                            'contenuto': row[1],
                            'correzione': row[2],
                            'utilizzi_positivi': row[3],
                            'utilizzi_negativi': row[4],
                            'data_creazione': row[5],
                            'contesto': row[6]
                        })
                    
                    json_data = json.dumps(apprendimenti, indent=2, ensure_ascii=False, default=str)
                    st.download_button(
                        label="⬇️ Scarica JSON Filtrato",
                        data=json_data,
                        file_name=f"apprendimenti_ai_filtrati_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                        mime="application/json"
                    )
            except Exception as e:
                st.error(f"❌ Errore: {str(e)}")


class PaginaDashboardCompliance:
    """Dashboard Compliance GDPR per Admin - Scenario B"""
    
    def __init__(self, auth_manager, db_manager):
        self.auth = auth_manager
        self.db = db_manager
    
    def mostra(self):
        user_role = st.session_state.user.get('ruolo')
        
        if user_role != 'admin':
            st.error("❌ Accesso riservato agli amministratori")
            return

        # Allinea user_status_legale al DB (documenti approvati Fase 1/2) prima di metriche ed elenchi
        self.auth.sync_user_status_legale_dashboard()
        
        # Titolo: chrome sidebar
        
        # Statistiche generali
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            utenti_totali = self._get_utenti_totali()
            st.metric("👥 Utenti Totali", utenti_totali)
        
        with col2:
            utenti_approvati = self._get_utenti_approvati()
            st.metric("✅ Utenti Approvati", utenti_approvati)
        
        with col3:
            utenti_pending = self._get_utenti_pending()
            st.metric("⏳ Utenti in Attesa", utenti_pending)
        
        with col4:
            partecipanti_fase2 = self._get_partecipanti_fase2()
            st.metric("🔬 Partecipanti Fase 2", partecipanti_fase2)
        
        st.divider()
        
        # Alert e non conformità
        st.subheader("⚠️ Alert e Non Conformità")
        
        alert_tab1, alert_tab2, alert_tab3 = st.tabs(["📋 Contratti", "📝 Consensi", "🔒 Accessi"])
        
        with alert_tab1:
            self._mostra_alert_contratti()
        
        with alert_tab2:
            self._mostra_alert_consensi()
        
        with alert_tab3:
            self._mostra_alert_accessi()
    
    def _get_utenti_totali(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM utenti WHERE ruolo != "admin"')
            return cursor.fetchone()[0]
    
    def _get_utenti_approvati(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM utenti WHERE user_status_legale = "Approved"')
            return cursor.fetchone()[0]
    
    def _get_utenti_pending(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM utenti WHERE user_status_legale = "Pending"')
            return cursor.fetchone()[0]
    
    def _get_partecipanti_fase2(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) FROM pazienti 
                WHERE fase_progetto = "Fase 2" AND dati_sintetici = 0
            ''')
            return cursor.fetchone()[0]
    
    def _compliance_sintesi_stato_non_approved(self, user_id):
        """
        Spiega perché user_status_legale può non essere Approved anche se NDA/contratto risultano approvati
        (Fase 2 senza nomina/integrazione, Fase 1 con documenti mancanti, ecc.).
        """
        if self.auth.utente_segretaria_solo_anagrafica(user_id):
            return [
                "**Segreteria (solo App Anagrafica):** non richiede Contratto/NDA né dichiarazione collaboratore per la ricerca. "
                "Lo stato legale dovrebbe risultare *Approved* (ricalcolo automatico all’apertura di questa dashboard)."
            ]
        fase = self.auth.get_user_fase_progetto(user_id) or "Fase 1"
        lines = []
        stati_fase2 = {}

        tipi_req = [
            ("contratto_co_sviluppo", "Contratto co-sviluppo"),
            ("nda", "NDA"),
            ("nomina_responsabile", "Nomina incaricato al trattamento"),
            ("integrazione_registro", "Integrazione al registro dei trattamenti"),
        ]

        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            def ultimo_stato(tipo):
                cursor.execute(
                    """
                    SELECT stato FROM contratti
                    WHERE user_id = ? AND tipo_documento = ?
                    ORDER BY id DESC LIMIT 1
                    """,
                    (user_id, tipo),
                )
                r = cursor.fetchone()
                return r["stato"] if r else None

            if fase != "Fase 1":
                for tipo, _label in tipi_req:
                    stati_fase2[tipo] = ultimo_stato(tipo)

        if fase == "Fase 1":
            ok_f1, mancanti = self.auth.verifica_documenti_fase1(user_id)
            if not ok_f1:
                lines.append(
                    "**Fase 1:** documentazione non completa: " + ", ".join(mancanti) + "."
                )
            else:
                lines.append(
                    "**Fase 1:** NDA, Contratto e Dichiarazione collaboratore risultano tutti con requisiti soddisfatti."
                )
        else:
            manca = []
            for tipo, label in tipi_req:
                st = stati_fase2.get(tipo)
                if st != "Approvato":
                    manca.append(f"{label} ({st or 'assente'})")
            if manca:
                lines.append(
                    "**Fase 2:** per lo stato **Approved** servono **quattro** documenti approvati "
                    "(Contratto, NDA, **Nomina**, **Integrazione al registro**). "
                    "Non risulta completato: " + "; ".join(manca) + "."
                )

        if not lines:
            lines.append(
                "Non risultano motivi automatici evidenti: controllare in **Gestione utenti** righe duplicate, rifiuti o "
                "aggiornamenti manuali dello stato legale."
            )

        return lines

    def _mostra_alert_contratti(self):
        admin_uid = (st.session_state.get("user") or {}).get("user_id")
        if admin_uid:
            cron_adm = self.auth.get_messaggi_feedback_admin_cronologia_inviati_da(admin_uid, limit=30)
            if cron_adm:
                with st.expander("📬 Messaggi che hai inviato agli utenti (cronologia)", expanded=False):
                    st.caption(
                        "Qui restano traccia anche se l’utente non compare più nell’elenco sotto "
                        "(es. dopo *Approved* o esonero documentazione). Il destinatario legge in **Profilo**; "
                        "lo stato «letto» si aggiorna solo se preme **Segna tutti come letti** (aprire il messaggio non basta)."
                    )
                    for r in cron_adm:
                        dt = str(r.get("data_creazione") or "")[:19]
                        dest = (r.get("dest_username") or "").strip() or f"id {r.get('user_id_destinatario')}"
                        em = (r.get("dest_email") or "").strip()
                        suf = f" · {em}" if em else ""
                        if r.get("letto"):
                            dl = str(r.get("data_lettura") or "")[:19]
                            stato_lett = f"letto" + (f" il {dl}" if dl else "")
                        else:
                            stato_lett = "non letto (solo dopo «Segna tutti come letti» nel profilo)"
                        st.markdown(
                            f"**{r.get('titolo') or '—'}**  \n_{dt}_ → `@{dest}`{suf} · stato: **{stato_lett}**"
                        )
                        if r.get("testo"):
                            st.caption((r["testo"] or "")[:500] + ("…" if len((r.get("testo") or "")) > 500 else ""))
                        st.markdown("---")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT u.id, u.username, u.email, u.user_status_legale
                FROM utenti u
                WHERE u.ruolo != 'admin' 
                AND IFNULL(TRIM(u.user_status_legale), '') != 'Approved'
                ORDER BY u.data_creazione DESC
            ''')
            
            utenti_non_approvati = cursor.fetchall()
            
            if utenti_non_approvati:
                st.warning(
                    f"⚠️ **{len(utenti_non_approvati)} utenti con stato legale ≠ Approved** "
                    f"(colonna `utenti.user_status_legale` — controlla accesso AI / conformità globale)"
                )
                st.caption(
                    "**Non è** l’elenco dei «contratti da approvare in coda» (quello è in Gestione utenti → Documenti). "
                    "Qui compaiono i profili il cui **stato legale** non è ancora *Approved*: tipicamente manca documentazione "
                    "(**Nomina** / **Integrazione al registro** in Fase 2, **dichiarazione** in Fase 1, contratti non ancora approvati dall’admin, ecc.). "
                    "La firma su schermo e l’approvazione sostituiscono l’obbligo PEC. In alto la pagina **ricalcola** lo stato dal DB."
                )
                
                for utente in utenti_non_approvati:
                    with st.expander(f"👤 {utente['username']} ({utente['email']})"):
                        st.write(f"**Stato legale:** {utente['user_status_legale'] or '—'}")
                        PaginaGestioneUtenti._widget_invia_feedback_admin(
                            self.auth, utente["id"], f"compl_{utente['id']}"
                        )
                        msg_to = self.auth.get_messaggi_feedback_admin_per_utente(utente["id"], limit=8)
                        if msg_to:
                            with st.expander(
                                f"📋 Messaggi già inviati a @{utente['username']} (id {utente['id']})",
                                expanded=False,
                            ):
                                for r in msg_to:
                                    dt = str(r.get("data_creazione") or "")[:19]
                                    who = (r.get("admin_username") or "").strip() or "admin"
                                    st.markdown(f"**{r.get('titolo') or '—'}**  \n_{dt}_ · da `@{who}`")
                                    if r.get("testo"):
                                        st.markdown(r["testo"])
                                    st.markdown("---")
                        st.caption("**Perché compare qui:**")
                        for riga in self._compliance_sintesi_stato_non_approved(utente["id"]):
                            st.markdown(f"- {riga}")
                        st.markdown(
                            "**Stato documenti** (stessa riga «corrente» di Gestione utenti: priorità al PDF, altrimenti id più alto)"
                        )

                        contratti_list = self.auth.get_contratti_utente(utente["id"])
                        fase_u = self.auth.get_user_fase_progetto(utente["id"]) or "Fase 1"

                        def _pick_doc(tipo):
                            return self.auth._pick_contratto_row_corrente(contratti_list, tipo)

                        def _riga_doc_compliance(tipo, label, richiedi_accettazione_dich=False):
                            row_p = _pick_doc(tipo)
                            if not row_p:
                                st.write(f"❌ **{label}** (`{tipo}`): *nessuna riga — non compilato o non salvato*")
                                return
                            ok = row_p.get("stato") == "Approvato"
                            if richiedi_accettazione_dich:
                                ok = ok and bool(row_p.get("contratto_accettato"))
                            ic = "✅" if ok else "⏳"
                            st.write(f"{ic} **{label}** (`{tipo}`): {row_p.get('stato', '—')}")

                        if fase_u == "Fase 1":
                            st.caption(
                                "In **Fase 1** ci sono **tre** passaggi indipendenti: Contratto e NDA (firma su schermo + **approvazione admin**) "
                                "e la **Dichiarazione collaboratore** (checkbox + firma testuale) che **solo l’utente** invia da "
                                "**Profilo → Contratti**. Spesso Contratto/NDA risultano approvati mentre la dichiarazione non è mai stata inviata: "
                                "il profilo resta *Pending* finché non la completa."
                            )
                            _riga_doc_compliance("contratto_co_sviluppo", "Contratto co-sviluppo")
                            _riga_doc_compliance("nda", "NDA")
                            _riga_doc_compliance(
                                "dichiarazione_collaboratore",
                                "Dichiarazione collaboratore (sandbox)",
                                richiedi_accettazione_dich=True,
                            )
                            for opt_t, opt_lab in (
                                ("nomina_responsabile", "Nomina"),
                                ("integrazione_registro", "Integrazione al registro"),
                            ):
                                rp = _pick_doc(opt_t)
                                if rp:
                                    ic = "✅" if rp.get("stato") == "Approvato" else "⏳"
                                    st.caption(f"{ic} Anche presente: **{opt_lab}** → `{rp.get('stato')}`")
                        else:
                            st.caption(
                                "In **Fase 2** per *Approved* servono **Contratto**, **NDA**, **Nomina** e **Integrazione al registro** approvati dall’admin."
                            )
                            _riga_doc_compliance("contratto_co_sviluppo", "Contratto co-sviluppo")
                            _riga_doc_compliance("nda", "NDA")
                            _riga_doc_compliance("nomina_responsabile", "Nomina incaricato")
                            _riga_doc_compliance("integrazione_registro", "Integrazione al registro dei trattamenti")
                            rp_d = _pick_doc("dichiarazione_collaboratore")
                            if rp_d:
                                st.caption(
                                    f"ℹ️ Dichiarazione Fase 1 in archivio: `{rp_d.get('stato')}` (in Fase 2 non è il requisito per *Approved*)."
                                )
            else:
                st.success("✅ Tutti gli utenti hanno stato legale **Approved**")
    
    def _mostra_alert_consensi(self):
        """Solo indicatori aggregati: niente elenco globale ID paziente (privacy / competenza per utente)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT COUNT(*) as totale
                FROM pazienti
                WHERE fase_progetto = 'Fase 2'
                  AND (dati_sintetici = 0 OR dati_sintetici IS NULL)
                  AND (data_eliminazione IS NULL)
                """
            )
            totale_pazienti_fase2 = cursor.fetchone()["totale"]

            if totale_pazienti_fase2 == 0:
                st.info("ℹ️ **Nessun partecipante Fase 2 (reale) registrato**")
                st.caption(
                    "Quando verranno registrati partecipanti alla Fase 2, qui compariranno indicatori aggregati sui consensi."
                )
                return

            cursor.execute(
                """
                SELECT COUNT(*) FROM pazienti p
                WHERE p.fase_progetto = 'Fase 2'
                  AND (p.dati_sintetici = 0 OR p.dati_sintetici IS NULL)
                  AND (p.data_eliminazione IS NULL)
                  AND NOT EXISTS (
                    SELECT 1 FROM consensi_pazienti c
                    WHERE c.paziente_id = p.id
                      AND c.revocato = 0
                      AND c.tipo_consenso = 'dati_sanitari'
                  )
                """
            )
            senza_consenso = cursor.fetchone()[0]

            if senza_consenso > 0:
                st.warning(
                    f"⚠️ **{senza_consenso}** partecipanti Fase 2 (reali) **senza** consenso **dati_sanitari** "
                    f"registrato in App Clinica (su **{totale_pazienti_fase2}** totali in Fase 2)."
                )
                st.caption(
                    "L’elenco per paziente e le azioni operative sono di competenza del **professionista referente**: "
                    "area **Gestione utenti / profilo → Contratto e GDPR → 📋 Registro consensi** (filtrato per utente)."
                )
            else:
                st.success(
                    f"✅ Tutti i {totale_pazienti_fase2} partecipanti Fase 2 (reali) hanno almeno un consenso **dati_sanitari** registrato."
                )
    
    def _mostra_alert_accessi(self):
        fase_2_globale = self.auth.get_fase_2_globale()
        
        if fase_2_globale:
            st.success("✅ **Fase 2 abilitata globalmente**")
        else:
            st.info("ℹ️ **Fase 2 disabilitata** - Solo Fase 1 (Sandbox) disponibile")
        
        # Utenti con accesso bloccato
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COUNT(*) FROM utenti 
                WHERE user_status_legale = "Pending" AND ruolo != "admin"
            ''')
            utenti_bloccati = cursor.fetchone()[0]
            
            if utenti_bloccati > 0:
                st.warning(f"⚠️ **{utenti_bloccati} utenti con accesso AI bloccato**")
    

class PaginaGestioneFasi:
    """Gestione Fase 1/Fase 2 per Admin"""
    
    def __init__(self, auth_manager, db_manager):
        self.auth = auth_manager
        self.db = db_manager
    
    def mostra(self):
        user_role = st.session_state.user.get('ruolo')
        user_id = st.session_state.user.get('user_id')
        
        if user_role != 'admin':
            st.error("❌ Accesso riservato agli amministratori")
            return
        
        # Titolo: chrome sidebar
        
        # Controllo globale Fase 2
        st.subheader("🌐 Controllo Globale Fase 2")
        
        fase_2_globale = self.auth.get_fase_2_globale()
        
        col1, col2 = st.columns([2, 1])
        
        with col1:
            if fase_2_globale:
                st.success("✅ **Fase 2 (Studio di Validazione Clinica) è ABILITATA**")
                st.info("""
                Gli utenti autorizzati possono ora:
                - Inserire dati reali di partecipanti alla ricerca
                - Utilizzare la piattaforma per lo studio di validazione clinica
                - Richiede consenso informato per ogni partecipante
                """)
            else:
                st.warning("⚠️ **Fase 2 (Studio di Validazione Clinica) è DISABILITATA**")
                st.info("""
                Attualmente solo la **Fase 1 (Sandbox)** è disponibile:
                - Dati completamente sintetici
                - Zero rischio GDPR
                - Ambiente di test e familiarizzazione
                """)
        
        with col2:
            if fase_2_globale:
                if st.button("🔒 Disabilita Fase 2", type="secondary", width='stretch'):
                    self.auth.set_fase_2_globale(False, user_id)
                    st.success("✅ Fase 2 disabilitata. Gli utenti hanno ricevuto un messaggio in profilo.")
                    st.rerun()
            else:
                # Checkbox + un solo pulsante: in Streamlit non si possono annidare widget
                # sotto un altro pulsante (al rerun il primo non è più "premuto" e il flusso sparisce).
                st.warning("⚠️ **Attenzione:** Abilitare Fase 2 solo dopo:")
                st.write("""
                1. ✅ Documentazione protocollo di ricerca completata
                2. ✅ Documentazione GDPR completa
                3. ✅ Protocollo di studio finalizzato
                4. ✅ Formazione ricercatori completata
                """)
                conferma_f2 = st.checkbox(
                    "Confermo di aver verificato tutti i requisiti",
                    key="fase2_abilita_requisiti_ok",
                )
                if st.button(
                    "🔓 Abilita Fase 2",
                    type="primary",
                    width="stretch",
                    disabled=not conferma_f2,
                    key="btn_abilita_fase2_globale",
                ):
                    self.auth.set_fase_2_globale(True, user_id)
                    st.success(
                        "✅ Fase 2 abilitata. Gli utenti hanno ricevuto un messaggio in profilo "
                        "(la loro fase personale non cambia finché non la assegni sotto)."
                    )
                    st.rerun()
        
        st.divider()
        
        # Gestione Fase Utenti
        st.subheader("👥 Gestione Fase per Utenti")
        st.caption(
            "Assegnare **Fase 2** a un account invia automaticamente un messaggio nel suo profilo "
            "con le istruzioni su Nomina e Integrazione Art. 30."
        )
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, username, email, fase_progetto, user_status_legale
                FROM utenti
                WHERE ruolo != 'admin'
                ORDER BY username
            ''')
            
            utenti = cursor.fetchall()
        
        if utenti:
            st.write(f"**{len(utenti)} utenti trovati**")
            
            for utente in utenti:
                with st.expander(f"👤 {utente['username']} ({utente['email']})"):
                    col1, col2 = st.columns(2)
                    
                    with col1:
                        st.write(f"**Fase Attuale:** {utente['fase_progetto']}")
                        st.write(f"**Stato Legale:** {utente['user_status_legale']}")
                    
                    with col2:
                        nuova_fase = st.selectbox(
                            "Cambia Fase",
                            ["Fase 1", "Fase 2"],
                            index=0 if utente['fase_progetto'] == "Fase 1" else 1,
                            key=f"fase_{utente['id']}"
                        )
                        
                        if nuova_fase != utente['fase_progetto']:
                            if st.button("💾 Salva", key=f"save_{utente['id']}"):
                                self.auth.set_user_fase_progetto(
                                    utente['id'], nuova_fase, admin_user_id=user_id
                                )
                                st.success(
                                    f"✅ Fase aggiornata a {nuova_fase}. "
                                    "Messaggio inviato all’utente nel profilo."
                                )
                                st.rerun()
        
        st.divider()
        
        # Informazioni
        st.subheader("ℹ️ Informazioni")
        
        st.markdown("""
        **Fase 1 (Sandbox):**
        - Ambiente di test con dati sintetici
        - Zero rischio GDPR
        - Accesso immediato
        - Nessun consenso richiesto
        
        **Fase 2 (Validazione Clinica):**
        - Dati reali di partecipanti alla ricerca
        - Richiede documentazione di ricerca completata
        - Consenso informato obbligatorio
        - Conformità GDPR completa
        """)


class PaginaStatisticheAnalisi:
    """
    Statistiche di piattaforma per l'admin:
    acquisizione dati, costi API, salute pipeline AI, KPI apprendimenti, enrollment.
    """

    def __init__(self, auth_manager, db_manager):
        self.auth = auth_manager
        self.db = db_manager

    def _accesso_statistiche_apprendimenti_supervisore(self):
        """Stesso criterio della sidebar: supervisore Consulente Clinico può vedere dati apprendimenti."""
        user = st.session_state.get("user") or {}
        uid = user.get("user_id")
        role = (user.get("ruolo") or "").lower()
        if role != "supervisore" or not uid:
            return False
        try:
            with self.auth.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?",
                    (uid,),
                )
                r = cursor.fetchone()
                if not r:
                    return False
                return r[0] == "Consulente Clinico" or r[1] == "Consulente Clinico"
        except Exception:
            return False

    def _mostra_apprendimenti_statistiche_ed_esportazione(self):
        """Riutilizza la logica di PaginaGestioneApprendimenti (stesso DB)."""
        pagina_app = PaginaGestioneApprendimenti(self.db, self.auth)
        t_stat, t_exp = st.tabs(["Statistiche", "Esportazione"])
        with t_stat:
            pagina_app._mostra_statistiche_dettagliate()
        with t_exp:
            pagina_app._mostra_esportazione()

    @staticmethod
    def _etichetta_voce_gemini_audit(contesto_tecnico):
        """Mappa il suffisso tecnico `::voce` in un'etichetta leggibile per il report."""
        if not contesto_tecnico or not str(contesto_tecnico).strip():
            return "—"
        key = str(contesto_tecnico).strip().lower()
        m = {
            "who_translate": "Traduzione WHO (ICD/ICF)",
            "vision_ematochimici": "Vision — ematochimica",
            "vision_referto_radiologico": "Vision — referto radiologico",
            "model_compatibility_probe": "Test selezione modello",
        }
        return m.get(key, str(contesto_tecnico).strip())

    @staticmethod
    def _split_versione_api_audit_display(versione_api):
        """Da `versione_api` audit: (modello_base, voce_leggibile)."""
        vn = (versione_api or "").strip() or "gemini-2.5-flash"
        if "::" in vn:
            base, voce = vn.split("::", 1)
            return (
                base.replace("models/", "").strip(),
                PaginaStatisticheAnalisi._etichetta_voce_gemini_audit(voce),
            )
        return (vn.replace("models/", "").strip(), "Analisi AI colloquio (SOAP)")

    def mostra(self):
        user_role = st.session_state.user.get("ruolo")

        if user_role != "admin":
            self._mostra_qualita_risposte_jsonl()
            if self._accesso_statistiche_apprendimenti_supervisore():
                st.markdown("---")
                st.subheader("📚 Apprendimenti AI")
                st.caption(
                    "Aggregati ed esportazione sulle correzioni in archivio. "
                    "Per approvare o modificare le singole voci usa **Gestione Apprendimenti**."
                )
                self._mostra_apprendimenti_statistiche_ed_esportazione()
            st.info(
                "ℹ️ Report di piattaforma (acquisizione dati, costi API, enrollment) "
                "sono riservati all’amministratore."
            )
            return

        from ui import layout_kit

        layout_kit.ensure_styles()
        st.caption(
            "Area **admin**: monitora quanto dati arrivano, quanto costa l’AI e se la pipeline è sana. "
            "Non è una cartella clinica. Azioni su utenti/documenti → **Gestione utenti**; "
            "azioni su singole correzioni AI → **Gestione Apprendimenti**."
        )

        # Ordine per priorità ruolo admin (acquisizione → costi → ops → KPI → enrollment)
        tab_acq, tab_costi, tab_pipe, tab_appr, tab_enroll = st.tabs(
            [
                "📥 Acquisizione dati",
                "💰 Costi API",
                "⚙️ Pipeline AI",
                "📚 Apprendimenti (KPI)",
                "👥 Enrollment",
            ]
        )
        with tab_acq:
            self._mostra_panoramica_attivita_clinica()
        with tab_costi:
            st.caption(
                "Consumi Gemini **di sistema** (audit). I costi personali BYOK restano nel profilo di ciascun utente."
            )
            self._mostra_report_costi_utilizzo_admin()
        with tab_pipe:
            st.caption(
                "Salute **tecnica** della pipeline (latenza, token, parse JSON) — non qualità clinica del contenuto."
            )
            self._mostra_qualita_risposte_jsonl()
        with tab_appr:
            st.caption(
                "Solo aggregati ed esportazione. Per approvare o modificare le voci apri "
                "**Gestione Apprendimenti** nella sidebar."
            )
            if st.button(
                "Apri Gestione Apprendimenti",
                key="stats_goto_apprendimenti",
                type="secondary",
            ):
                st.session_state.pagina_corrente = "📚 Gestione Apprendimenti"
                st.rerun()
            self._mostra_apprendimenti_statistiche_ed_esportazione()
        with tab_enroll:
            st.caption(
                "Snapshot di **adesione** alla piattaforma (account e partecipanti demo/reali). "
                "Per gestire account, documenti e stati legali usa **Gestione utenti** e **Dashboard Compliance** — "
                "qui non si apre nessuna cartella clinica."
            )
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("##### Account (non admin)")
                self._mostra_statistiche_utenti()
            with c2:
                st.markdown("##### Partecipanti: demo vs reali")
                self._mostra_statistiche_ricerca()

    def _mostra_qualita_risposte_jsonl(self):
        """Riepilogo da `data/analisi_response_stats.jsonl` (lunghezza risposte, token, JSON, tempi)."""
        try:
            from core.analisi_stats_reader import get_summary, get_stats_file_path

            path = get_stats_file_path()
            if not path.exists():
                st.info(
                    "📭 Nessun dato ancora. Esegui almeno un'analisi (principale o evolutiva): "
                    "i dati verranno salvati in automatico in `data/analisi_response_stats.jsonl`."
                )
                st.code("data/analisi_response_stats.jsonl", language="text")
                return
            summary = get_summary(path=path)
            n = summary.get("n", 0)
            if n == 0:
                st.info("📭 Nessun record nel file. Esegui un'analisi per popolare le statistiche.")
                return
            st.caption(
                "Metriche **tecniche** utili per capire dimensioni delle risposte, affidabilità del parse JSON "
                "e tempi lato app — non sostituiscono una valutazione clinica del contenuto."
            )
            st.success(f"📈 **{n}** analisi registrate")
            st.info(
                "**95° percentile:** valore sotto al quale ricade circa il **95%** delle misure. "
                "Indica come vanno le analisi “tipiche” senza far pesare troppo pochi casi estremi (molto lunghi o lentissimi). "
                "La **media** invece può essere alzata da qualche outlier."
            )

            def _cell(desc):
                if not desc:
                    return {"min": "—", "mean": "—", "max": "—", "p95": "—"}
                return {
                    "min": desc.get("min", "—"),
                    "mean": desc.get("mean", "—"),
                    "max": desc.get("max", "—"),
                    "p95": desc.get("p95", "—"),
                }

            rc = summary.get("response_chars") or {}
            jc = summary.get("json_chars") or {}
            ot = summary.get("output_tokens") or {}
            du = summary.get("duration_ms") or {}
            rows_q = [
                {
                    "Misura": "Lunghezza risposta Gemini (caratteri)",
                    **_cell(rc),
                },
                {
                    "Misura": "Blocco JSON estratto (caratteri)",
                    **_cell(jc),
                },
            ]
            if ot and ot.get("max", 0) > 0:
                rows_q.append(
                    {
                        "Misura": "Token in uscita (da API)",
                        **_cell(ot),
                    }
                )
            else:
                rows_q.append(
                    {
                        "Misura": "Token in uscita (da API)",
                        "min": "n/d",
                        "mean": "n/d",
                        "max": "n/d",
                        "p95": "n/d",
                    }
                )
            if du and (du.get("max", 0) > 0 or du.get("mean", 0) > 0):
                rows_q.append(
                    {
                        "Misura": "Tempo risposta (ms, lato app)",
                        **_cell(du),
                    }
                )
            else:
                rows_q.append(
                    {
                        "Misura": "Tempo risposta (ms, lato app)",
                        "min": "n/d",
                        "mean": "n/d",
                        "max": "n/d",
                        "p95": "n/d",
                    }
                )

            df_q = pd.DataFrame(rows_q)
            df_q = df_q.rename(
                columns={
                    "Misura": "Cosa si misura",
                    "min": "Minimo",
                    "mean": "Media",
                    "max": "Massimo",
                    "p95": "95° perc.",
                }
            )
            st.dataframe(df_q, width="stretch", hide_index=True)
            st.caption(
                "Tempo risposta: dall’invio della richiesta al completamento in app (rete + elaborazione), non solo il server Google. "
                "«n/d» = dato assente nei record (es. token se l’API non ha restituito usage, o tempi in file vecchi)."
            )
            st.markdown("---")
            jok = summary.get("json_parse_ok", {})
            st.subheader("✅ Esito parsing JSON")
            st.dataframe(
                pd.DataFrame(
                    [
                        {"Esito": "Parse riuscito", "N. analisi": jok.get("true", 0)},
                        {"Esito": "Parse in errore", "N. analisi": jok.get("false", 0)},
                        {"Esito": "Non classificato", "N. analisi": jok.get("other", 0)},
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
            if summary.get("by_tipo"):
                with st.expander("📋 Dettaglio per tipo (principale / evolutiva)", expanded=False):
                    _labels_bt = {
                        "response_chars": "Lunghezza risposta (caratteri)",
                        "json_chars": "Blocco JSON estratto (caratteri)",
                        "output_tokens": "Token in uscita",
                        "duration_ms": "Tempo risposta (ms)",
                    }
                    for tipo_key, dati in summary["by_tipo"].items():
                        if not isinstance(dati, dict):
                            continue
                        st.markdown(f"**{tipo_key}** — {dati.get('n', '?')} analisi nel campione")
                        subrows = []
                        for mk, lab in _labels_bt.items():
                            block = dati.get(mk)
                            if not block:
                                continue
                            subrows.append(
                                {
                                    "Misura": lab,
                                    "Minimo": block.get("min"),
                                    "Media": block.get("mean"),
                                    "Massimo": block.get("max"),
                                    "95° perc.": block.get("p95"),
                                }
                            )
                        if subrows:
                            st.dataframe(pd.DataFrame(subrows), width="stretch", hide_index=True)
        except Exception as e:
            st.error(f"Errore caricamento statistiche: {e}")
            from ui.debug_ui import log_and_maybe_show_traceback
            log_and_maybe_show_traceback(context="ui")
    def _mostra_report_costi_utilizzo_admin(self):
        """Report aggregato admin con totali generali del sistema"""
        st.markdown("### 💰 Costi e utilizzo API Gemini")
        st.info(
            "**Costi stimati**, token e chiamate in base a **periodo** e **modello** selezionati. "
            "I volumi di dati acquisiti (colloqui, scale, strumentali) sono nella scheda **Acquisizione dati**."
        )
        with st.expander(
            "ℹ️ Perché la **fattura Google** può mostrare più token di quanto riportato qui?",
            expanded=False,
        ):
            st.markdown(
                "I totali di questa pagina sono calcolati **solo** sulle righe in **`audit_log_api`**: "
                "analisi AI dei colloqui, traduzioni WHO, Vision su referti, test di compatibilità modello, ecc. "
                "(vedi colonna **Voce / attività** nel dettaglio). "
                "**Non** coprono tutto l’uso della chiave sul progetto Google Cloud se usi la stessa chiave altrove."
            )
            st.markdown(
                "Esempi di consumo **fatturato da Google** ma **non** presente in questo audit:\n"
                "- **Altri client** con la stessa chiave (AI Studio, script esterni, altre app).\n"
                "- **Chiavi/progetti diversi** o fattura aggregata in modo diverso dal filtro periodo qui."
            )

        col_f1, col_f2 = st.columns(2)
        with col_f1:
            periodo = st.selectbox(
                "Periodo",
                ["Ultimi 7 giorni", "Ultimi 30 giorni", "Ultimi 90 giorni", "Ultimo anno", "Tutti"],
                key="filtro_periodo_admin",
            )
        _modelli_audit = self._get_distinct_versioni_gemini_audit()
        _modelli_default = [
            "gemini-2.5-flash-lite",
            "gemini-2.5-flash",
            "gemini-2.5-pro",
            "gemini-3.0-flash",
            "gemini-1.5-flash",
            "gemini-1.5-pro",
            "gemini-pro",
        ]
        opzioni_modello = ["Tutti"] + sorted(set(_modelli_audit) | set(_modelli_default), key=str.lower)
        with col_f2:
            modello_filtro = st.selectbox(
                "Modello / voce (Gemini)",
                opzioni_modello,
                key="filtro_modello_admin_costi",
                help="Filtra su ciò che è salvato in audit: solo modello (es. gemini-2.5-flash) oppure riga completa con voce (es. gemini-2.5-flash::who_translate). «Tutti» = periodo intero.",
            )
        
        # Import esplicito per evitare conflitti
        from datetime import datetime as dt, timedelta as td
        oggi = dt.now()
        if periodo == "Ultimi 7 giorni":
            data_inizio = oggi - td(days=7)
        elif periodo == "Ultimi 30 giorni":
            data_inizio = oggi - td(days=30)
        elif periodo == "Ultimi 90 giorni":
            data_inizio = oggi - td(days=90)
        elif periodo == "Ultimo anno":
            data_inizio = oggi - td(days=365)
        else:
            data_inizio = None
        
        st.markdown("---")
        st.markdown("#### 💰 Costi Totali API")
        st.caption(
            "Stima EUR da token in audit × tariffe attuali (`gemini_pricing.json` o default). "
            "EUR ≈ USD×0,92. La fattura Google può differire."
        )
        if modello_filtro != "Tutti":
            st.caption(
                f"Filtro attivo su audit: **{modello_filtro}** (match su `versione_api`)."
            )
        costo_totale_usd = self._get_costo_totale_sistema(data_inizio, modello_filtro)
        costo_totale_eur = costo_totale_usd * 0.92  # Conversione USD -> EUR (tasso approssimativo)
        token_totali = self._get_token_totali_sistema(data_inizio, modello_filtro)
        chiamate_totali = self._get_chiamate_totali_sistema(data_inizio, modello_filtro)
        costo_medio_usd = costo_totale_usd / chiamate_totali if chiamate_totali > 0 else 0.0
        costo_medio_eur = costo_medio_usd * 0.92
        df_riep_costi = pd.DataFrame(
            [
                {"Indicatore": "Costo totale stimato", "Valore": f"€ {costo_totale_eur:.4f}"},
                {"Indicatore": "Token totali (audit)", "Valore": f"{token_totali:,}"},
                {"Indicatore": "Chiamate Gemini registrate", "Valore": f"{chiamate_totali:,}"},
                {"Indicatore": "Costo medio per chiamata", "Valore": f"€ {costo_medio_eur:.6f}"},
            ]
        )
        st.dataframe(df_riep_costi, width="stretch", hide_index=True)
        
        # Proiezione costi futuri
        st.markdown("---")
        st.markdown("#### 📈 Proiezione Costi Futuri")
        
        # Calcola statistiche per proiezione
        chiamate_con_costo = self._get_chiamate_con_costo(data_inizio, modello_filtro)
        if chiamate_con_costo > 0:
            # Calcola media giornaliera basata sul periodo selezionato
            if data_inizio:
                giorni_periodo = (dt.now() - data_inizio).days
                if giorni_periodo == 0:
                    giorni_periodo = 1
            else:
                # Se non c'è filtro, usa ultimi 30 giorni
                giorni_periodo = 30
            
            costo_giornaliero_medio = costo_totale_eur / giorni_periodo if giorni_periodo > 0 else 0
            costo_mensile_proiettato = costo_giornaliero_medio * 30
            costo_annuo_proiettato = costo_giornaliero_medio * 365
            
            df_proj = pd.DataFrame(
                [
                    {"Proiezione": "Costo medio al giorno (nel periodo)", "Importo (EUR)": f"{costo_giornaliero_medio:.4f}"},
                    {"Proiezione": "A tendenza su 30 giorni", "Importo (EUR)": f"{costo_mensile_proiettato:.2f}"},
                    {"Proiezione": "A tendenza su 365 giorni", "Importo (EUR)": f"{costo_annuo_proiettato:.2f}"},
                ]
            )
            st.dataframe(df_proj, width="stretch", hide_index=True)
            
            _filtro_txt = f" e sul modello **{modello_filtro}**" if modello_filtro != "Tutti" else ""
            st.caption(
                f"Proiezioni lineari sul periodo selezionato{_filtro_txt}; i costi reali possono variare."
            )
        else:
            st.warning(
                "⚠️ Nessun dato di costo disponibile per periodo e modello selezionati. "
                "Le proiezioni saranno disponibili dopo chiamate API con costo registrato in audit."
            )
        
        # Dettaglio costi per modello e voce (tipo di chiamata)
        st.markdown("---")
        st.markdown("#### 🔍 Dettaglio per modello e voce di utilizzo")
        with st.expander("ℹ️ Come leggere questa tabella", expanded=False):
            st.markdown(
                "- Ogni riga = somma delle righe audit con **quella** `versione_api`.\n"
                "- Senza suffisso `::tipo` l’etichetta voce è **predefinita** (di solito analisi colloquio).\n"
                "- Attività distinte (WHO, Vision, probe) compaiono come **righe separate** se salvate come `modello::voce`.\n"
                "- **0 token** con chiamate > 0: usage non salvato in audit (probe/vecchie versioni)."
            )
        
        try:
            from core.token_cost_tracker import TokenCostTracker

            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT
                        versione_api,
                        COUNT(*) AS chiamate,
                        COALESCE(SUM(COALESCE(prompt_tokens, 0) + COALESCE(output_tokens, 0) + COALESCE(thoughts_tokens, 0)), 0) AS token_totali,
                        COALESCE(SUM(COALESCE(prompt_tokens, 0)), 0) AS sp,
                        COALESCE(SUM(COALESCE(output_tokens, 0)), 0) AS so,
                        COALESCE(SUM(COALESCE(thoughts_tokens, 0)), 0) AS sth,
                        COALESCE(SUM(COALESCE(cached_tokens, 0)), 0) AS sc
                    FROM audit_log_api
                    WHERE tipo_api = 'gemini'
                """
                params = []

                if data_inizio:
                    query += " AND timestamp >= ?"
                    params.append(data_inizio.strftime("%Y-%m-%d %H:%M:%S"))

                if modello_filtro != "Tutti":
                    query += " AND versione_api LIKE ?"
                    params.append(f"%{modello_filtro}%")

                query += " GROUP BY versione_api"

                cursor.execute(query, params)
                stats_modello = cursor.fetchall()

                if stats_modello:
                    rows = []
                    for row in stats_modello:
                        vn = row["versione_api"] if row["versione_api"] else "gemini-2.5-flash"
                        mod_base, voce_label = self._split_versione_api_audit_display(vn)
                        costo_tot_usd = TokenCostTracker.total_cost_usd_from_aggregated_tokens(
                            vn,
                            int(row["sp"]),
                            int(row["so"]),
                            int(row["sth"]),
                            int(row["sc"]),
                        )
                        ch = int(row["chiamate"])
                        costo_med_usd = costo_tot_usd / ch if ch else 0.0
                        rows.append(
                            {
                                "Modello": mod_base,
                                "Voce / attività": voce_label,
                                "Chiamate": ch,
                                "Token Totali": int(row["token_totali"]),
                                "Costo Totale (USD)": costo_tot_usd,
                                "Costo Medio (USD)": costo_med_usd,
                            }
                        )
                    df = pd.DataFrame(rows)
                    df = df.sort_values("Costo Totale (USD)", ascending=False)
                    df["Costo Totale (EUR)"] = (df["Costo Totale (USD)"] * 0.92).round(4)
                    df["Costo Medio (EUR)"] = (df["Costo Medio (USD)"] * 0.92).round(6)
                    df = df[
                        [
                            "Modello",
                            "Voce / attività",
                            "Chiamate",
                            "Token Totali",
                            "Costo Totale (EUR)",
                            "Costo Medio (EUR)",
                        ]
                    ]
                    st.dataframe(df, width="stretch", hide_index=True)
                else:
                    st.info("📊 Nessun dato di costo disponibile per il periodo selezionato.")
        except Exception as e:
            st.error(f"Errore nel recupero statistiche: {e}")
        
        # Gestione Prezzi API
        st.markdown("---")
        st.markdown("#### ⚙️ Gestione Prezzi API Gemini")
        
        from core.token_cost_tracker import TokenCostTracker
        
        st.markdown("##### 📋 Tariffe di riferimento (per 1M token, USD)")
        st.markdown("""
| Modello | Prezzo Input | Prezzo Output | Ideale per |
| :--- | ---: | ---: | :--- |
| **Gemini 2.5 Flash-Lite** | $0.10 | $0.40 | Altissima velocità, costi minimi. |
| **Gemini 2.5 Flash** | $0.30 | $2.50 | Bilanciamento tra costi e prestazioni. |
| **Gemini 2.5 Pro** | $1.25 | $10.00 | Compiti complessi e ragionamento. |
""")
        st.caption("Fonte: [Google AI – Gemini API pricing](https://ai.google.dev/pricing). I valori nel modulo sotto possono essere personalizzati per allineare i calcoli al listino del tuo progetto.")
        
        pricing_info = TokenCostTracker.get_pricing_file_info()
        
        if pricing_info['using_file']:
            st.success(f"✅ Usando prezzi personalizzati da file")
            if pricing_info['last_updated']:
                st.caption(f"Ultimo aggiornamento: {pricing_info['last_updated']}")
        else:
            st.info("ℹ️ Usando prezzi di default. Puoi personalizzarli qui sotto.")
        
        with st.expander("🔧 Modifica Prezzi API", expanded=False):
            st.markdown("**Aggiorna i prezzi per 1 milione di token (in USD)**")
            st.caption("Fonte ufficiale: https://ai.google.dev/pricing")
            
            # Carica prezzi attuali
            current_pricing = TokenCostTracker._get_pricing()
            # Rimuovi metadata se presente
            pricing_to_edit = {k: v for k, v in current_pricing.items() if not k.startswith('_metadata')}
            
            # Form per modificare prezzi
            with st.form("form_aggiorna_prezzi"):
                st.markdown("**Gemini 2.5 Flash-Lite**")
                col1, col2 = st.columns(2)
                with col1:
                    flash_lite_25_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-flash-lite', {}).get('input', 0.10)), min_value=0.0, step=0.001, format="%.6f", key="flash_lite25_input")
                with col2:
                    flash_lite_25_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-flash-lite', {}).get('output', 0.40)), min_value=0.0, step=0.001, format="%.6f", key="flash_lite25_output")
                
                st.markdown("**Gemini 2.5 Flash**")
                col1, col2 = st.columns(2)
                with col1:
                    flash_25_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-flash', {}).get('input', 0.30)), min_value=0.0, step=0.001, format="%.6f", key="flash25_input")
                with col2:
                    flash_25_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-flash', {}).get('output', 2.50)), min_value=0.0, step=0.001, format="%.6f", key="flash25_output")
                
                st.markdown("**Gemini 2.5 Pro**")
                col1, col2 = st.columns(2)
                with col1:
                    pro_25_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-pro', {}).get('input', 1.25)), min_value=0.0, step=0.001, format="%.6f", key="pro25_input")
                with col2:
                    pro_25_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-2.5-pro', {}).get('output', 10.00)), min_value=0.0, step=0.001, format="%.6f", key="pro25_output")
                
                st.markdown("**Gemini 3.0 Flash**")
                col1, col2 = st.columns(2)
                with col1:
                    flash_30_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-3.0-flash', {}).get('input', 0.10)), min_value=0.0, step=0.001, format="%.6f", key="flash30_input")
                with col2:
                    flash_30_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-3.0-flash', {}).get('output', 0.40)), min_value=0.0, step=0.001, format="%.6f", key="flash30_output")
                
                st.markdown("**Gemini 1.5 Flash**")
                col1, col2 = st.columns(2)
                with col1:
                    flash_15_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-1.5-flash', {}).get('input', 0.075)), min_value=0.0, step=0.001, format="%.6f", key="flash15_input")
                with col2:
                    flash_15_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-1.5-flash', {}).get('output', 0.30)), min_value=0.0, step=0.001, format="%.6f", key="flash15_output")
                
                st.markdown("**Gemini 1.5 Pro**")
                col1, col2 = st.columns(2)
                with col1:
                    pro_15_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-1.5-pro', {}).get('input', 1.25)), min_value=0.0, step=0.001, format="%.6f", key="pro15_input")
                with col2:
                    pro_15_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-1.5-pro', {}).get('output', 5.00)), min_value=0.0, step=0.001, format="%.6f", key="pro15_output")
                
                st.markdown("**Gemini Pro**")
                col1, col2 = st.columns(2)
                with col1:
                    pro_input = st.number_input("Input (per 1M token)", value=float(pricing_to_edit.get('gemini-pro', {}).get('input', 0.50)), min_value=0.0, step=0.001, format="%.6f", key="pro_input")
                with col2:
                    pro_output = st.number_input("Output (per 1M token)", value=float(pricing_to_edit.get('gemini-pro', {}).get('output', 1.50)), min_value=0.0, step=0.001, format="%.6f", key="pro_output")
                
                submitted = st.form_submit_button("💾 Salva Prezzi", type="primary")
                
                if submitted:
                    # Costruisci dizionario prezzi
                    new_pricing = {
                        'gemini-2.5-flash-lite': {'input': flash_lite_25_input, 'output': flash_lite_25_output},
                        'gemini-2.5-flash': {'input': flash_25_input, 'output': flash_25_output},
                        'gemini-2.5-pro': {'input': pro_25_input, 'output': pro_25_output},
                        'gemini-3.0-flash': {'input': flash_30_input, 'output': flash_30_output},
                        'gemini-1.5-flash': {'input': flash_15_input, 'output': flash_15_output},
                        'gemini-1.5-pro': {'input': pro_15_input, 'output': pro_15_output},
                        'gemini-pro': {'input': pro_input, 'output': pro_output},
                        # Aggiungi anche varianti con 'models/'
                        'models/gemini-2.5-flash-lite': {'input': flash_lite_25_input, 'output': flash_lite_25_output},
                        'models/gemini-2.5-flash': {'input': flash_25_input, 'output': flash_25_output},
                        'models/gemini-2.5-pro': {'input': pro_25_input, 'output': pro_25_output},
                        'models/gemini-3.0-flash': {'input': flash_30_input, 'output': flash_30_output},
                        'models/gemini-1.5-flash': {'input': flash_15_input, 'output': flash_15_output},
                        'models/gemini-1.5-pro': {'input': pro_15_input, 'output': pro_15_output},
                        'models/gemini-pro': {'input': pro_input, 'output': pro_output},
                    }
                    
                    if TokenCostTracker.save_pricing_to_file(new_pricing):
                        st.success("✅ Prezzi aggiornati con successo!")
                        st.info("💡 I nuovi prezzi verranno utilizzati per tutte le chiamate future.")
                        st.rerun()
                    else:
                        st.error("❌ Errore durante il salvataggio dei prezzi.")
            
            # Pulsante per ripristinare i prezzi di default
            if pricing_info['using_file']:
                if st.button("🔄 Ripristina Prezzi di Default", type="secondary"):
                    try:
                        pricing_file = TokenCostTracker._get_pricing_file_path()
                        if pricing_file.exists():
                            os.remove(pricing_file)
                            TokenCostTracker.reload_pricing()
                            st.success("✅ Prezzi ripristinati ai valori di default!")
                            st.rerun()
                    except Exception as e:
                        st.error(f"❌ Errore durante il ripristino: {e}")

    def _mostra_panoramica_attivita_clinica(self):
        """Volumi di dati acquisiti (aggregati) — framing admin: progresso acquisizione, non clinica operativa."""
        st.markdown("### Progresso acquisizione dati")
        st.caption(
            "Indicatori **aggregati** sul database: quanto materiale gli utenti stanno caricando "
            "(colloqui, analisi, scale, strumentali). Non apre cartelle pazienti. "
            "Il **periodo** filtra colloqui, analisi e rilevazioni; i conteggi partecipanti sono globali."
        )
        periodo = st.selectbox(
            "Periodo (colloqui, analisi, strumentali)",
            ["Ultimi 7 giorni", "Ultimi 30 giorni", "Ultimi 90 giorni", "Ultimo anno", "Tutti"],
            key="filtro_periodo_admin_clinica",
        )
        from datetime import datetime as dt, timedelta as td

        oggi = dt.now()
        if periodo == "Ultimi 7 giorni":
            data_inizio = oggi - td(days=7)
        elif periodo == "Ultimi 30 giorni":
            data_inizio = oggi - td(days=30)
        elif periodo == "Ultimi 90 giorni":
            data_inizio = oggi - td(days=90)
        elif periodo == "Ultimo anno":
            data_inizio = oggi - td(days=365)
        else:
            data_inizio = None

        pazienti_totali = self._get_pazienti_totali_sistema()
        pazienti_fase1 = self._get_pazienti_per_fase("Fase 1")
        pazienti_fase2 = self._get_pazienti_per_fase("Fase 2")
        pazienti_con_dati = self._get_pazienti_con_dati()
        pazienti_con_dati_f1 = self._get_pazienti_con_dati(fase="Fase 1")
        pazienti_con_dati_f2 = self._get_pazienti_con_dati(fase="Fase 2")
        ric_tot = self._get_ricercatori_totali()
        ric_f1 = self._get_ricercatori_per_fase("Fase 1")
        ric_f2 = self._get_ricercatori_per_fase("Fase 2")
        ric_con_dati = self._get_ricercatori_con_acquisizione()
        ric_con_dati_f1 = self._get_ricercatori_con_acquisizione(fase="Fase 1")
        ric_con_dati_f2 = self._get_ricercatori_con_acquisizione(fase="Fase 2")
        colloqui_totali = self._get_colloqui_totali_sistema(data_inizio)
        colloqui_analizzati = self._get_colloqui_analizzati(data_inizio)
        media_colloqui = colloqui_totali / pazienti_con_dati if pazienti_con_dati > 0 else 0
        tipo_colloqui = self._get_distribuzione_tipi_colloqui(data_inizio)
        analisi_totali = self._get_analisi_totali_sistema(data_inizio)
        analisi_con_codici = self._get_analisi_con_codici(data_inizio)
        media_analisi = analisi_totali / pazienti_con_dati if pazienti_con_dati > 0 else 0
        codici_totali = self._get_codici_totali_estratti(data_inizio)
        codici_validati = self._get_codici_validati_totali(data_inizio)
        tasso_validazione = (codici_validati / codici_totali * 100) if codici_totali > 0 else 0
        rilevazioni_tart = self._get_rilevazioni_tart_totali(data_inizio)
        disfunzioni_somatiche = self._get_disfunzioni_somatiche_totali(data_inizio)
        trigger_points = self._get_trigger_points_totali(data_inizio)
        followup_totali = self._get_followup_totali(data_inizio)
        misurazioni_myoton = self._get_misurazioni_myoton_totali(data_inizio)
        sessioni_hrv = self._get_sessioni_hrv_totali(data_inizio)
        sessioni_stabilo = self._get_sessioni_stabilometria_totali(data_inizio)
        metriche_vitali = self._get_metriche_vitali_totali(data_inizio)

        st.markdown("---")
        st.markdown("#### Ricercatori (account)")
        st.caption(
            "Le fasi sono **per utente** e possono essere **asincrone**: nuovi ricercatori in Fase 1 "
            "mentre altri sono già in Fase 2. Non coincide con la fase dei partecipanti (codici P-)."
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {"Voce": "Ricercatori totali (non admin)", "Valore": ric_tot},
                    {"Voce": "In Fase 1 (sandbox)", "Valore": ric_f1},
                    {"Voce": "In Fase 2 (validazione)", "Valore": ric_f2},
                    {
                        "Voce": "Con almeno un partecipante / acquisizione (totale)",
                        "Valore": ric_con_dati,
                    },
                    {"Voce": "— di cui ricercatori in Fase 1", "Valore": ric_con_dati_f1},
                    {"Voce": "— di cui ricercatori in Fase 2", "Valore": ric_con_dati_f2},
                ]
            ),
            width="stretch",
            hide_index=True,
        )

        st.markdown("---")
        st.markdown("#### Partecipanti (codici P-)")
        st.caption(
            "Fase del **partecipante** (record clinico), indipendente dalla fase del ricercatore che lo gestisce."
        )
        st.dataframe(
            pd.DataFrame(
                [
                    {"Voce": "Partecipanti totali", "Valore": pazienti_totali},
                    {"Voce": "Fase 1", "Valore": pazienti_fase1},
                    {"Voce": "Fase 2", "Valore": pazienti_fase2},
                    {"Voce": "Con almeno un dato caricato (totale)", "Valore": pazienti_con_dati},
                    {"Voce": "— di cui Fase 1", "Valore": pazienti_con_dati_f1},
                    {"Voce": "— di cui Fase 2", "Valore": pazienti_con_dati_f2},
                ]
            ),
            width="stretch",
            hide_index=True,
        )

        st.markdown("---")
        st.markdown("#### Colloqui (nel periodo)")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Voce": "Colloqui totali", "Valore": colloqui_totali},
                    {"Voce": "Colloqui analizzati con AI", "Valore": colloqui_analizzati},
                    {"Voce": "Media colloqui per partecipante con dati", "Valore": f"{media_colloqui:.1f}"},
                    {"Voce": "Tipi di colloquio distinti", "Valore": len(tipo_colloqui)},
                ]
            ),
            width="stretch",
            hide_index=True,
        )

        st.markdown("---")
        st.markdown("#### Analisi e codici (nel periodo)")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Voce": "Analisi totali", "Valore": analisi_totali},
                    {"Voce": "Analisi con codici", "Valore": analisi_con_codici},
                    {"Voce": "Media analisi per partecipante con dati", "Valore": f"{media_analisi:.1f}"},
                    {"Voce": "Codici rilevati (conteggio)", "Valore": codici_totali},
                    {"Voce": "Codici validati", "Valore": codici_validati},
                    {"Voce": "Tasso validazione codici", "Valore": f"{tasso_validazione:.1f}%"},
                ]
            ),
            width="stretch",
            hide_index=True,
        )

        st.markdown("---")
        st.markdown("#### Dati strumentali e scale (nel periodo)")
        st.dataframe(
            pd.DataFrame(
                [
                    {"Voce": "Rilevazioni TART", "Valore": rilevazioni_tart},
                    {"Voce": "Disfunzioni somatiche", "Valore": disfunzioni_somatiche},
                    {"Voce": "Trigger point", "Valore": trigger_points},
                    {"Voce": "Follow-up", "Valore": followup_totali},
                    {"Voce": "Misurazioni Myoton", "Valore": misurazioni_myoton},
                    {"Voce": "Sessioni HRV", "Valore": sessioni_hrv},
                    {"Voce": "Sessioni stabilometria", "Valore": sessioni_stabilo},
                    {"Voce": "Metriche vitali", "Valore": metriche_vitali},
                ]
            ),
            width="stretch",
            hide_index=True,
        )
        st.caption(
            "Prossimo passo previsto: filtri su dati **anonimi** per tipo/periodo/fase "
            "(explorer ricerca). Questa vista resta un cruscotto di copertura."
        )

    def _mostra_statistiche_utenti(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Distribuzione per fase
            cursor.execute('''
                SELECT fase_progetto, COUNT(*) as count
                FROM utenti
                WHERE ruolo != 'admin'
                GROUP BY fase_progetto
            ''')
            
            distribuzione_fase = cursor.fetchall()
            
            if distribuzione_fase:
                st.caption(
                    "Fasi **asincrone per account**: un ricercatore può restare in Fase 1 "
                    "mentre altri sono già in Fase 2. Escluso admin."
                )
                df_f = pd.DataFrame(
                    [{"Fase progetto": (r["fase_progetto"] or "—"), "N. utenti": r["count"]} for r in distribuzione_fase]
                )
                st.dataframe(df_f, width="stretch", hide_index=True)
            else:
                st.info("Nessun utente non-admin da mostrare.")
            
            # Distribuzione per stato legale
            cursor.execute('''
                SELECT user_status_legale, COUNT(*) as count
                FROM utenti
                WHERE ruolo != 'admin'
                GROUP BY user_status_legale
            ''')
            
            distribuzione_stato = cursor.fetchall()
            
            if distribuzione_stato:
                st.caption("Stesso insieme, per stato legale.")
                df_s = pd.DataFrame(
                    [
                        {"Stato legale": (r["user_status_legale"] or "—"), "N. utenti": r["count"]}
                        for r in distribuzione_stato
                    ]
                )
                st.dataframe(df_s, width="stretch", hide_index=True)
    
    def _mostra_statistiche_ricerca(self):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Statistiche pazienti
            cursor.execute('''
                SELECT 
                    fase_progetto,
                    dati_sintetici,
                    COUNT(*) as count
                FROM pazienti
                GROUP BY fase_progetto, dati_sintetici
            ''')
            
            stats_pazienti = cursor.fetchall()
            
            if stats_pazienti:
                st.caption("Codici P- per fase e tipo dati (demo/sintetici vs reali) — conteggi aggregati.")
                rows = []
                for row in stats_pazienti:
                    tipo = "Sintetici" if row["dati_sintetici"] else "Reali"
                    rows.append(
                        {
                            "Fase progetto": row["fase_progetto"] or "—",
                            "Tipo partecipanti": tipo,
                            "N. partecipanti": row["count"],
                        }
                    )
                st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            else:
                st.info("Nessun partecipante in anagrafica.")
    
    # ==========================================
    # METODI HELPER - REPORT COSTI E UTILIZZO
    # ==========================================
    
    def _get_distinct_versioni_gemini_audit(self):
        """Versioni `versione_api` presenti in audit per Gemini (per opzioni filtro admin)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT DISTINCT versione_api
                    FROM audit_log_api
                    WHERE tipo_api = 'gemini'
                      AND versione_api IS NOT NULL
                      AND TRIM(versione_api) != ''
                    ORDER BY versione_api
                    """
                )
                rows = cursor.fetchall()
                out = []
                for row in rows:
                    out.append(row["versione_api"] if isinstance(row, dict) else row[0])
                return out
        except Exception:
            return []
    
    def _get_costo_totale_sistema(self, data_inizio, modello_filtro=None):
        """Costo totale API (USD) ricalcolato con tariffe correnti da token aggregati per modello."""
        from core.token_cost_tracker import TokenCostTracker

        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT versione_api,
                           COALESCE(SUM(COALESCE(prompt_tokens, 0)), 0) AS sp,
                           COALESCE(SUM(COALESCE(output_tokens, 0)), 0) AS so,
                           COALESCE(SUM(COALESCE(thoughts_tokens, 0)), 0) AS sth,
                           COALESCE(SUM(COALESCE(cached_tokens, 0)), 0) AS sc
                    FROM audit_log_api
                    WHERE tipo_api = 'gemini'
                """
                params = []

                if data_inizio:
                    query += " AND timestamp >= ?"
                    params.append(data_inizio.strftime("%Y-%m-%d %H:%M:%S"))

                if modello_filtro and modello_filtro != "Tutti":
                    query += " AND versione_api LIKE ?"
                    params.append(f"%{modello_filtro}%")

                query += " GROUP BY versione_api"

                cursor.execute(query, params)
                rows = cursor.fetchall()
                total_usd = 0.0
                for row in rows:
                    vn = row["versione_api"] if row["versione_api"] else "gemini-2.5-flash"
                    total_usd += TokenCostTracker.total_cost_usd_from_aggregated_tokens(
                        vn,
                        int(row["sp"]),
                        int(row["so"]),
                        int(row["sth"]),
                        int(row["sc"]),
                    )
                return float(total_usd)
        except Exception as e:
            import logging

            logger = logging.getLogger(__name__)
            logger.error(f"Errore calcolo costo totale: {e}")
            return 0.0
    
    def _get_token_totali_sistema(self, data_inizio, modello_filtro=None):
        """Token totali utilizzati (opz. filtro su versione_api)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COALESCE(SUM(total_tokens), 0) FROM audit_log_api WHERE tipo_api = "gemini"'
                params = []
                
                if data_inizio:
                    query += ' AND timestamp >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                if modello_filtro and modello_filtro != "Tutti":
                    query += ' AND versione_api LIKE ?'
                    params.append(f"%{modello_filtro}%")
                
                cursor.execute(query, params)
                result = cursor.fetchone()[0]
                return result if result else 0
        except:
            return 0
    
    def _get_chiamate_totali_sistema(self, data_inizio, modello_filtro=None):
        """Chiamate API totali (opz. filtro su versione_api)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM audit_log_api WHERE tipo_api = "gemini"'
                params = []
                
                if data_inizio:
                    query += ' AND timestamp >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                if modello_filtro and modello_filtro != "Tutti":
                    query += ' AND versione_api LIKE ?'
                    params.append(f"%{modello_filtro}%")
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_chiamate_con_costo(self, data_inizio, modello_filtro=None):
        """Chiamate con token registrati (per proiezioni coerenti col ricalcolo costi)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = """
                    SELECT COUNT(*) FROM audit_log_api
                    WHERE tipo_api = 'gemini'
                      AND (
                          COALESCE(prompt_tokens, 0) + COALESCE(output_tokens, 0) + COALESCE(thoughts_tokens, 0)
                      ) > 0
                """
                params = []

                if data_inizio:
                    query += " AND timestamp >= ?"
                    params.append(data_inizio.strftime("%Y-%m-%d %H:%M:%S"))

                if modello_filtro and modello_filtro != "Tutti":
                    query += " AND versione_api LIKE ?"
                    params.append(f"%{modello_filtro}%")

                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_token_input_totali(self, data_inizio):
        """Token input totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COALESCE(SUM(prompt_tokens), 0) FROM audit_log_api WHERE tipo_api = "gemini"'
                params = []
                
                if data_inizio:
                    query += ' AND timestamp >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                cursor.execute(query, params)
                result = cursor.fetchone()[0]
                return result if result else 0
        except:
            return 0
    
    def _get_token_output_totali(self, data_inizio):
        """Token output totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COALESCE(SUM(output_tokens), 0) FROM audit_log_api WHERE tipo_api = "gemini"'
                params = []
                
                if data_inizio:
                    query += ' AND timestamp >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                cursor.execute(query, params)
                result = cursor.fetchone()[0]
                return result if result else 0
        except:
            return 0
    
    def _get_ricercatori_totali(self):
        """Account non-admin (ricercatori / operatori / supervisori)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COUNT(*) FROM utenti WHERE ruolo != 'admin'"
                )
                return int(cursor.fetchone()[0] or 0)
        except Exception:
            return 0

    def _get_ricercatori_per_fase(self, fase):
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT COUNT(*) FROM utenti
                    WHERE ruolo != 'admin' AND TRIM(COALESCE(fase_progetto, '')) = ?
                    """,
                    (fase,),
                )
                return int(cursor.fetchone()[0] or 0)
        except Exception:
            return 0

    def _get_ricercatori_con_acquisizione(self, fase=None):
        """
        Ricercatori collegati ad almeno un partecipante (creato_da / referente)
        o a una validazione analisi. Opzionale filtro sulla fase dell'account.
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                sql = """
                    SELECT COUNT(DISTINCT u.id)
                    FROM utenti u
                    WHERE u.ruolo != 'admin'
                      AND (
                        EXISTS (
                          SELECT 1 FROM pazienti p
                          WHERE p.creato_da = u.id OR p.terapista_referente_id = u.id
                        )
                        OR EXISTS (
                          SELECT 1 FROM analisi a
                          WHERE a.validato_da_user_id = u.id
                        )
                      )
                """
                params = []
                if fase:
                    sql += " AND TRIM(COALESCE(u.fase_progetto, '')) = ?"
                    params.append(fase)
                cursor.execute(sql, params)
                return int(cursor.fetchone()[0] or 0)
        except Exception:
            return 0

    def _get_pazienti_totali_sistema(self):
        """Pazienti totali registrati"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM pazienti')
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_pazienti_per_fase(self, fase):
        """Pazienti per fase progetto"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM pazienti WHERE fase_progetto = ?', (fase,))
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_pazienti_con_dati(self, fase=None):
        """Pazienti con almeno un colloquio o analisi (opzionale: solo una fase_progetto)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if fase:
                    cursor.execute(
                        """
                        SELECT COUNT(DISTINCT x.paziente_id)
                        FROM (
                            SELECT paziente_id FROM colloqui
                            UNION
                            SELECT paziente_id FROM analisi
                        ) AS x
                        INNER JOIN pazienti p ON p.id = x.paziente_id
                        WHERE p.fase_progetto = ?
                        """,
                        (fase,),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT COUNT(DISTINCT paziente_id)
                        FROM (
                            SELECT paziente_id FROM colloqui
                            UNION
                            SELECT paziente_id FROM analisi
                        )
                        """
                    )
                return cursor.fetchone()[0]
        except Exception:
            return 0
    
    def _get_colloqui_totali_sistema(self, data_inizio):
        """Colloqui totali registrati"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM colloqui'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_colloquio >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_colloqui_analizzati(self, data_inizio):
        """Colloqui analizzati con AI"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM colloqui WHERE data_analisi IS NOT NULL'
                params = []
                
                if data_inizio:
                    query += ' AND data_colloquio >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_distribuzione_tipi_colloqui(self, data_inizio):
        """Tipi di colloqui registrati"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT DISTINCT tipo_colloquio FROM colloqui'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_colloquio >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return [row[0] for row in cursor.fetchall() if row[0]]
        except:
            return []
    
    def _get_analisi_totali_sistema(self, data_inizio):
        """Analisi totali effettuate"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM analisi'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_analisi >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_analisi_con_codici(self, data_inizio):
        """Analisi con codici ICD-11/ICF"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = '''
                    SELECT COUNT(*) FROM analisi 
                    WHERE codici_icd IS NOT NULL AND codici_icd != '[]' AND codici_icd != ''
                '''
                params = []
                
                if data_inizio:
                    query = query.replace('WHERE', 'WHERE data_analisi >= ? AND')
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_codici_totali_estratti(self, data_inizio):
        """Totale codici estratti (conta effettiva dei codici, non solo analisi)"""
        try:
            import json
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = '''
                    SELECT codici_icd FROM analisi 
                    WHERE codici_icd IS NOT NULL AND codici_icd != '[]' AND codici_icd != ''
                '''
                params = []
                
                if data_inizio:
                    query += ' AND data_analisi >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                rows = cursor.fetchall()
                
                totale_codici = 0
                for row in rows:
                    try:
                        codici = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        if isinstance(codici, list):
                            totale_codici += len(codici)
                    except:
                        pass
                
                return totale_codici
        except:
            return 0
    
    def _get_codici_validati_totali(self, data_inizio):
        """Totale codici validati (analisi con codici e validato_da_user_id non null)"""
        try:
            import json
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = '''
                    SELECT codici_icd FROM analisi 
                    WHERE codici_icd IS NOT NULL AND codici_icd != '[]' AND codici_icd != ''
                    AND validato_da_user_id IS NOT NULL
                '''
                params = []
                
                if data_inizio:
                    query += ' AND data_analisi >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                rows = cursor.fetchall()
                
                totale_codici = 0
                for row in rows:
                    try:
                        codici = json.loads(row[0]) if isinstance(row[0], str) else row[0]
                        if isinstance(codici, list):
                            totale_codici += len(codici)
                    except:
                        pass
                
                return totale_codici
        except:
            return 0
    
    def _get_rilevazioni_tart_totali(self, data_inizio):
        """Rilevazioni TART totali (PTF)"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM tart_rilevazioni WHERE tipo_rilevazione = "PTF"'
                params = []
                
                if data_inizio:
                    query += ' AND data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_disfunzioni_somatiche_totali(self, data_inizio):
        """Disfunzioni somatiche totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM tart_rilevazioni WHERE tipo_rilevazione = "Disfunzione_Somatica"'
                params = []
                
                if data_inizio:
                    query += ' AND data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_trigger_points_totali(self, data_inizio):
        """Trigger points totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM tart_rilevazioni WHERE tipo_rilevazione = "Trigger_Point"'
                params = []
                
                if data_inizio:
                    query += ' AND data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d %H:%M:%S'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_followup_totali(self, data_inizio):
        """Follow-up totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM followup'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_misurazioni_myoton_totali(self, data_inizio):
        """Misurazioni Myoton totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM myoton_measurements'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_sessioni_hrv_totali(self, data_inizio):
        """Sessioni HRV totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM hrv_sessioni'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_sessione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_sessioni_stabilometria_totali(self, data_inizio):
        """Sessioni stabilometria totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM stabilometria_sessioni'
                params = []
                
                if data_inizio:
                    query += ' WHERE data_sessione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
    
    def _get_metriche_vitali_totali(self, data_inizio):
        """Metriche vitali totali"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                query = 'SELECT COUNT(*) FROM followup WHERE tipo_metrica IS NOT NULL'
                params = []
                
                if data_inizio:
                    query += ' AND data_rilevazione >= ?'
                    params.append(data_inizio.strftime('%Y-%m-%d'))
                
                cursor.execute(query, params)
                return cursor.fetchone()[0]
        except:
            return 0
