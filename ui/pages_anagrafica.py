"""Pagine UI per App Anagrafica - collegamento unidirezionale con App Clinica."""
import time
import base64
import io
import os
import streamlit as st
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlparse
from PIL import Image
try:
    from streamlit_drawable_canvas import st_canvas
except ImportError:
    st_canvas = None  # pip install streamlit-drawable-canvas per firma con dito
import qrcode
from core.config import Config
from core.anagrafica_access_codici import ha_accesso_app_anagrafica_per_codice
from core.informativa_paziente import get_informativa_paziente_html_document
from core.launcher_html import get_launcher_html
from core.utils import get_local_ip, GeneratoreCodiciPaziente
from core.date_utils import DateUtils
from core.session_transfer import append_session_query_param
from core.streamlit_compat import link_button_compat
from ui.components import UIComponents
from ui.guida_ts_fse_anagrafica import (
    render_guida_fatturazione,
    render_guida_sistema_fse,
    render_guida_sistema_ts,
)
from ui.lettore_tessera_barcode import render_lettore_barcode_tessera


def anagrafica_totale_pazienti_utente() -> int:
    """Numero di codici paziente (P-…) accessibili in App Anagrafica per l'utente corrente."""
    codici = st.session_state.get("codici_anagrafica_consentiti") or []
    return len(codici)


def _ensure_fse_queue_table_anagrafica(conn) -> None:
    """Crea tabella coda FSE nel DB Anagrafica se non esiste."""
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS fse_queue_documenti (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            codice_paziente TEXT NOT NULL,
            tipo_documento TEXT NOT NULL,
            data_prestazione TEXT,
            payload_soap_json TEXT,
            payload_meta_json TEXT,
            pdf_bytes BLOB,
            pdf_sha256 TEXT,
            stato TEXT DEFAULT 'DA_INVIARE',
            scadenza_invio TEXT,
            creato_da INTEGER,
            data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            note TEXT,
            ricevuta_file_path TEXT
        )
        """
    )
    try:
        cur.execute("PRAGMA table_info(fse_queue_documenti)")
        _fse_cols = [row[1] for row in cur.fetchall()]
        if _fse_cols and "ricevuta_file_path" not in _fse_cols:
            cur.execute("ALTER TABLE fse_queue_documenti ADD COLUMN ricevuta_file_path TEXT")
    except Exception:
        pass
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_fse_queue_codice_paziente
        ON fse_queue_documenti(codice_paziente, data_creazione)
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_fse_queue_stato_scadenza
        ON fse_queue_documenti(stato, scadenza_invio)
        """
    )
    conn.commit()


class PaginaCodaFSEAnagrafica:
    """Sistema FSE: coda documenti per invio al fascicolo (manuale oggi, automatico domani)."""

    def __init__(self, anagrafica_model):
        self.model = anagrafica_model

    def mostra(self):
        import pandas as pd
        import json
        import zipfile
        import csv

        st.markdown("""
        <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px; border-left: 4px solid #c9a227;
                    margin-bottom: 20px; border: 1px solid rgba(201, 162, 39, 0.3);">
            <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">📤 Sistema FSE</h2>
                <p style="color: #e2e8f0; margin: 4px 0 0 0; font-size: 0.9rem;">
                    Coda documenti dalla Clinica per il Fascicolo. Upload sul portale regionale:
                    <strong style="color:#fff;">manuale</strong> (firma PAdES + tracciamento qui).
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        render_guida_sistema_fse()

        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
        if not codici_ok:
            st.info(
                "Nessun codice P- risulta accessibile con le **stesse regole dell'App Clinica** "
                "(referente, operatore autorizzato, e in Fase 1 anche i pazienti sandbox condivisi se previsti)."
            )
            return

        colf1, colf2, colf3 = st.columns([1.2, 1, 1])
        with colf1:
            filtro_stato = st.selectbox(
                "Stato",
                options=["Tutti", "DA_INVIARE", "INVIATO_MANUALE", "ERRORE"],
                index=0,
                key="fse_queue_filtro_stato",
            )
        with colf2:
            solo_scaduti = st.checkbox("Solo scaduti", value=False, key="fse_queue_solo_scaduti")
        with colf3:
            limite = st.number_input("Max righe", min_value=50, max_value=5000, value=500, step=50, key="fse_queue_limite")

        with self.model.db.get_connection() as conn:
            _ensure_fse_queue_table_anagrafica(conn)
            cur = conn.cursor()
            placeholders = ",".join(["?"] * len(codici_ok))
            where = [f"codice_paziente IN ({placeholders})"]
            params = list(codici_ok)

            if filtro_stato != "Tutti":
                where.append("stato = ?")
                params.append(filtro_stato)

            if solo_scaduti:
                where.append("scadenza_invio IS NOT NULL AND date(scadenza_invio) < date('now')")

            where_sql = " AND ".join(where)
            cur.execute(
                f"""
                SELECT id, codice_paziente, tipo_documento, data_prestazione, scadenza_invio,
                       stato, data_creazione, note, ricevuta_file_path
                FROM fse_queue_documenti
                WHERE {where_sql}
                ORDER BY datetime(data_creazione) DESC
                LIMIT ?
                """,
                (*params, int(limite)),
            )
            rows = cur.fetchall()

        if not rows:
            st.info("Nessun documento in coda per i filtri selezionati.")
            return

        df = pd.DataFrame(
            rows,
            columns=[
                "ID",
                "Codice paziente",
                "Tipo documento",
                "Data prestazione",
                "Scadenza (5gg)",
                "Stato",
                "Creato il",
                "Note",
                "Percorso ricevuta",
            ],
        )
        if "Percorso ricevuta" in df.columns:
            df["Ricevuta invio"] = df["Percorso ricevuta"].apply(
                lambda x: Path(x).name if (x and str(x).strip()) else "—"
            )
            df_fse_show = df.drop(columns=["Percorso ricevuta"], errors="ignore")
        else:
            df_fse_show = df
        st.dataframe(df_fse_show, width="stretch", hide_index=True)
        st.caption(f"Righe mostrate: {len(df)}")

        with st.expander("⚡ Automazione assistita (invio in blocco - manuale)"):
            st.caption(
                "Per il portale manuale non possiamo garantire un vero 'invio automatico' multi-paziente. "
                "Qui però puoi fare un solo click per preparare un pacchetto (ZIP) con tutti i PDF da inviare oggi "
                "e poi marcarli in blocco dopo l'upload."
            )
            colb1, colb2, colb3 = st.columns([1, 1, 1])
            with colb1:
                solo_da_inviare = st.checkbox("Solo 'DA_INVIARE'", value=True, key="fse_queue_bulk_only_da_inviare")
            with colb2:
                data_target = st.date_input("Data prestazione", value=date.today(), key="fse_queue_bulk_date")
            with colb3:
                include_manifest = st.checkbox("Includi manifest.csv", value=True, key="fse_queue_bulk_manifest")

            # Filtra dal dataframe già mostrato (coerente coi permessi e filtri)
            df_bulk = df.copy()
            if solo_da_inviare:
                df_bulk = df_bulk[df_bulk["Stato"] == "DA_INVIARE"]
            df_bulk = df_bulk[df_bulk["Data prestazione"].fillna("") == str(data_target)]

            st.write(
                {
                    "documenti_selezionati": int(len(df_bulk)),
                    "data_prestazione": str(data_target),
                }
            )

            if len(df_bulk) > 0:
                ids = [int(x) for x in df_bulk["ID"].tolist()]
                if st.button("📦 Genera ZIP (PDF) per invio", use_container_width=True, key="fse_queue_bulk_zip"):
                    with self.model.db.get_connection() as conn:
                        _ensure_fse_queue_table_anagrafica(conn)
                        cur = conn.cursor()
                        placeholders = ",".join(["?"] * len(ids))
                        cur.execute(
                            f"""
                            SELECT id, codice_paziente, tipo_documento, data_prestazione, pdf_bytes, pdf_sha256
                            FROM fse_queue_documenti
                            WHERE id IN ({placeholders})
                            """,
                            (*ids,),
                        )
                        recs = cur.fetchall()

                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                        manifest_rows = []
                        for (_id, codice_paziente, tipo_doc, data_prest, pdf_b, sha) in recs:
                            if not pdf_b:
                                continue
                            safe_tipo = "".join([c if c.isalnum() else "_" for c in (tipo_doc or "DOC")])[:40]
                            safe_cod = "".join([c if c.isalnum() else "_" for c in (codice_paziente or "P")])[:40]
                            safe_date = (data_prest or "").replace("-", "")
                            filename = f"{safe_date}_{safe_cod}_{safe_tipo}_ID{_id}.pdf"
                            zf.writestr(filename, pdf_b)
                            manifest_rows.append(
                                {
                                    "id": _id,
                                    "codice_paziente": codice_paziente,
                                    "tipo_documento": tipo_doc,
                                    "data_prestazione": data_prest,
                                    "pdf_filename": filename,
                                    "pdf_sha256": sha,
                                }
                            )
                        if include_manifest:
                            m = io.StringIO()
                            w = csv.DictWriter(
                                m,
                                fieldnames=["id", "codice_paziente", "tipo_documento", "data_prestazione", "pdf_filename", "pdf_sha256"],
                            )
                            w.writeheader()
                            for r in manifest_rows:
                                w.writerow(r)
                            zf.writestr("manifest.csv", m.getvalue().encode("utf-8"))

                    zip_bytes = buf.getvalue()
                    zip_name = f"FSE_LAZIO_PACCHETTO_{str(data_target).replace('-','')}.zip"
                    st.download_button(
                        "⬇️ Scarica ZIP",
                        data=zip_bytes,
                        file_name=zip_name,
                        mime="application/zip",
                        use_container_width=True,
                        key="fse_queue_bulk_zip_download",
                    )
            else:
                st.info("Nessun documento corrispondente alla data selezionata (e filtri).")

            st.markdown("---")
            st.caption(
                "Puoi **caricare la ricevuta** del portale (PDF o immagine) insieme alla nota; il file viene archiviato e collegato a tutte le righe marcate."
            )
            bulk_note = st.text_input(
                "Nota invio comune (opzionale)",
                value="",
                key="fse_queue_bulk_note",
                placeholder="Es. protocollo / testo — oppure solo allegato sotto",
            )
            up_fse_bulk = st.file_uploader(
                "Allega ricevuta invio FSE (PDF, PNG, JPG…)",
                type=["pdf", "png", "jpg", "jpeg", "webp"],
                key="fse_queue_bulk_ricevuta",
                help="Stesso file per tutte le righe del blocco marcate INVIATO.",
            )
            if len(df_bulk) > 0 and st.button(
                "✅ Marca INVIATO (manuale) in blocco",
                use_container_width=True,
                key="fse_queue_bulk_mark_inviato",
                type="primary",
            ):
                ids = [int(x) for x in df_bulk["ID"].tolist()]
                bulk_rcv = None
                if up_fse_bulk is not None:
                    bulk_rcv = self.model.save_fse_ricevuta_file_bulk(
                        up_fse_bulk.getvalue(),
                        up_fse_bulk.name or "ricevuta_fse.pdf",
                    )
                    if not bulk_rcv:
                        st.error("Salvataggio ricevuta non riuscito.")
                        return
                with self.model.db.get_connection() as conn:
                    _ensure_fse_queue_table_anagrafica(conn)
                    cur = conn.cursor()
                    placeholders = ",".join(["?"] * len(ids))
                    if bulk_rcv and bulk_note and bulk_note.strip():
                        cur.execute(
                            f"""
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE',
                                note = COALESCE(NULLIF(?, ''), note),
                                ricevuta_file_path = ?
                            WHERE id IN ({placeholders})
                            """,
                            (bulk_note.strip(), bulk_rcv, *ids),
                        )
                    elif bulk_rcv:
                        cur.execute(
                            f"""
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE',
                                ricevuta_file_path = ?
                            WHERE id IN ({placeholders})
                            """,
                            (bulk_rcv, *ids),
                        )
                    elif bulk_note and bulk_note.strip():
                        cur.execute(
                            f"""
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE',
                                note = COALESCE(NULLIF(?, ''), note)
                            WHERE id IN ({placeholders})
                            """,
                            (bulk_note.strip(), *ids),
                        )
                    else:
                        cur.execute(
                            f"""
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE'
                            WHERE id IN ({placeholders})
                            """,
                            (*ids,),
                        )
                    conn.commit()
                st.success(f"Marcati {len(ids)} documenti come INVIATO_MANUALE.")
                st.rerun()

        # Dettaglio azioni
        sel_id = st.number_input(
            "ID documento (seleziona per azioni)",
            min_value=0,
            value=int(df.iloc[0]["ID"]) if len(df) > 0 else 0,
            step=1,
            key="fse_queue_sel_id",
        )
        if not sel_id:
            return

        with self.model.db.get_connection() as conn:
            _ensure_fse_queue_table_anagrafica(conn)
            cur = conn.cursor()
            cur.execute(
                """
                SELECT id, codice_paziente, tipo_documento, data_prestazione, payload_meta_json,
                       pdf_bytes, stato, scadenza_invio, data_creazione, note, ricevuta_file_path
                FROM fse_queue_documenti
                WHERE id = ?
                """,
                (int(sel_id),),
            )
            rec = cur.fetchone()

        if not rec:
            st.warning("Documento non trovato.")
            return

        (
            _id,
            codice_paziente,
            tipo_doc,
            data_prest,
            meta_json,
            pdf_bytes,
            stato,
            scadenza,
            creato_il,
            note,
            ricevuta_path_stored,
        ) = rec

        st.markdown("### Dettaglio")
        st.write(
            {
                "id": _id,
                "codice_paziente": codice_paziente,
                "tipo_documento": tipo_doc,
                "data_prestazione": data_prest,
                "scadenza_invio": scadenza,
                "stato": stato,
                "data_creazione": creato_il,
                "note": note,
            }
        )

        # Modifica metadati destinati a FSE (solo se ancora in coda)
        import json as _json_fse

        meta_obj = {}
        try:
            meta_obj = _json_fse.loads(meta_json) if meta_json else {}
            if not isinstance(meta_obj, dict):
                meta_obj = {}
        except Exception:
            meta_obj = {}

        with st.expander("✏️ Modifica metadati documento (coda FSE)", expanded=False):
            st.caption(
                "Aggiorna tipo/data/setting e campi testuali salvati in coda. "
                "Non rigenera il PDF: se cambi dati clinici, reinvia dalla Clinica."
            )
            _can_edit_meta = str(stato or "") == "DA_INVIARE"
            nuovo_tipo = st.text_input(
                "Tipo documento",
                value=str(tipo_doc or meta_obj.get("tipo_documento") or ""),
                key=f"fse_edit_tipo_{_id}",
                disabled=not _can_edit_meta,
            )
            nuova_data = st.text_input(
                "Data prestazione",
                value=str(data_prest or meta_obj.get("data_prestazione") or ""),
                key=f"fse_edit_data_{_id}",
                disabled=not _can_edit_meta,
            )
            nuovo_setting = st.text_input(
                "Setting",
                value=str(meta_obj.get("setting") or ""),
                key=f"fse_edit_setting_{_id}",
                disabled=not _can_edit_meta,
            )
            nuova_durata = st.number_input(
                "Durata (minuti)",
                min_value=0,
                max_value=480,
                value=int(meta_obj.get("durata_minuti") or 0),
                step=5,
                key=f"fse_edit_durata_{_id}",
                disabled=not _can_edit_meta,
            )

            def _join_lines(v):
                if isinstance(v, list):
                    return "\n".join(str(x) for x in v if x not in (None, ""))
                return str(v or "")

            tecniche_t = st.text_area(
                "Tecniche (una per riga)",
                value=_join_lines(meta_obj.get("tecniche")),
                key=f"fse_edit_tecniche_{_id}",
                height=70,
                disabled=not _can_edit_meta,
            )
            obiettivi_t = st.text_area(
                "Obiettivi (una per riga)",
                value=_join_lines(meta_obj.get("obiettivi")),
                key=f"fse_edit_obiettivi_{_id}",
                height=60,
                disabled=not _can_edit_meta,
            )
            prossimi_t = st.text_area(
                "Prossimi passi (una per riga)",
                value=_join_lines(meta_obj.get("prossimi_passi")),
                key=f"fse_edit_prossimi_{_id}",
                height=60,
                disabled=not _can_edit_meta,
            )
            if _can_edit_meta and st.button(
                "💾 Salva metadati coda",
                key=f"fse_queue_save_meta_{_id}",
                use_container_width=True,
                type="primary",
            ):
                def _split_lines(t):
                    return [x.strip() for x in str(t or "").splitlines() if x.strip()]

                meta_new = dict(meta_obj)
                meta_new.update(
                    {
                        "tipo_documento": (nuovo_tipo or "").strip() or tipo_doc,
                        "data_prestazione": (nuova_data or "").strip() or None,
                        "setting": (nuovo_setting or "").strip() or None,
                        "durata_minuti": int(nuova_durata) if nuova_durata else None,
                        "tecniche": _split_lines(tecniche_t),
                        "obiettivi": _split_lines(obiettivi_t),
                        "prossimi_passi": _split_lines(prossimi_t),
                    }
                )
                scadenza_new = None
                try:
                    dp = str(meta_new.get("data_prestazione") or "").strip()
                    if len(dp) >= 10:
                        from datetime import datetime, timedelta

                        base = datetime.strptime(dp[:10], "%Y-%m-%d")
                        scadenza_new = (base + timedelta(days=5)).strftime("%Y-%m-%d")
                except Exception:
                    scadenza_new = scadenza
                with self.model.db.get_connection() as conn:
                    _ensure_fse_queue_table_anagrafica(conn)
                    cur = conn.cursor()
                    cur.execute(
                        """
                        UPDATE fse_queue_documenti
                        SET tipo_documento = ?,
                            data_prestazione = ?,
                            payload_meta_json = ?,
                            scadenza_invio = ?
                        WHERE id = ?
                        """,
                        (
                            meta_new.get("tipo_documento"),
                            meta_new.get("data_prestazione"),
                            _json_fse.dumps(meta_new, ensure_ascii=False),
                            scadenza_new,
                            int(_id),
                        ),
                    )
                    conn.commit()
                st.success("Metadati coda FSE aggiornati.")
                st.rerun()
            elif not _can_edit_meta:
                st.info("Metadati modificabili solo con stato **DA_INVIARE**.")

        with st.expander("🧭 Invio Regione Lazio (manuale)"):
            st.caption(
                "Flusso tipico: scarica PDF → firma PAdES con il tuo strumento (es. ArubaSign/Dike/Infocert) → "
                "carica sul portale regionale → conserva ricevuta/protocollo → aggiorna stato e note qui."
            )
            # Nota: l'URL può cambiare; teniamo un link informativo stabile.
            lazio_portal_url = "https://www.salutelazio.it/fascicolo-sanitario-elettronico1"
            link_button_compat("Apri portale FSE Lazio", lazio_portal_url, use_container_width=True)
            st.markdown(
                "- **1)** Scarica il PDF da questa pagina\n"
                "- **2)** Apponi **firma digitale PAdES** (file PDF firmato)\n"
                "- **3)** Accedi al portale e carica il documento\n"
                "- **4)** Indica protocollo/note e **carica la ricevuta** del portale (consigliato), poi marca INVIATO"
            )

            note_invio_key = f"fse_queue_note_invio_{_id}"
            default_note = note or ""
            note_invio = st.text_area(
                "Note invio / Protocollo (testo libero)",
                value=st.session_state.get(note_invio_key, default_note),
                key=note_invio_key,
                height=100,
            )
            if ricevuta_path_stored and str(ricevuta_path_stored).strip() and Path(str(ricevuta_path_stored)).is_file():
                try:
                    _rp = str(ricevuta_path_stored)
                    _ext = Path(_rp).suffix.lower()
                    if _ext == ".pdf":
                        _mime = "application/pdf"
                    elif _ext == ".png":
                        _mime = "image/png"
                    elif _ext in (".jpg", ".jpeg"):
                        _mime = "image/jpeg"
                    elif _ext == ".webp":
                        _mime = "image/webp"
                    else:
                        _mime = "application/octet-stream"
                    st.download_button(
                        "⬇️ Scarica ricevuta invio archiviata",
                        data=Path(_rp).read_bytes(),
                        file_name=Path(_rp).name,
                        mime=_mime,
                        key=f"fse_dl_ricevuta_stored_{_id}",
                    )
                except OSError:
                    pass
            up_fse_rcv = st.file_uploader(
                "Allega ricevuta portale FSE (PDF o immagine) — opzionale",
                type=["pdf", "png", "jpg", "jpeg", "webp"],
                key=f"fse_queue_ricevuta_upload_{_id}",
                help="Salvata in archivio e collegata a questo documento in coda.",
            )
            coln1, coln2 = st.columns([1, 1])
            with coln1:
                if st.button("💾 Salva note", key=f"fse_queue_save_note_{_id}", use_container_width=True):
                    with self.model.db.get_connection() as conn:
                        _ensure_fse_queue_table_anagrafica(conn)
                        cur = conn.cursor()
                        cur.execute(
                            "UPDATE fse_queue_documenti SET note = ? WHERE id = ?",
                            ((note_invio or "").strip() or None, int(_id)),
                        )
                        conn.commit()
                    st.success("Note salvate.")
                    st.rerun()
            with coln2:
                st.caption("Suggerimento: incolla qui anche l'ID pratica o la ricevuta di upload.")

        cols = st.columns([1, 1, 1])
        with cols[0]:
            if pdf_bytes:
                fname = f"FSE_{codice_paziente}_{_id}.pdf"
                st.download_button(
                    "⬇️ Scarica PDF",
                    data=pdf_bytes,
                    file_name=fname,
                    mime="application/pdf",
                    key=f"fse_queue_dl_{_id}",
                    use_container_width=True,
                )
            else:
                st.caption("Nessun PDF allegato.")
        with cols[1]:
            if st.button("✅ Marca INVIATO (manuale)", key=f"fse_queue_mark_inviato_{_id}", use_container_width=True, type="primary"):
                ricevuta_fp = None
                if up_fse_rcv is not None:
                    ricevuta_fp = self.model.save_fse_ricevuta_file(
                        int(_id),
                        str(codice_paziente or ""),
                        up_fse_rcv.getvalue(),
                        up_fse_rcv.name or "ricevuta_fse.pdf",
                    )
                    if not ricevuta_fp:
                        st.error("Salvataggio ricevuta non riuscito.")
                        return
                note_val = (note_invio or "").strip() or None
                with self.model.db.get_connection() as conn:
                    _ensure_fse_queue_table_anagrafica(conn)
                    cur = conn.cursor()
                    if ricevuta_fp is not None:
                        cur.execute(
                            """
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE',
                                note = ?,
                                ricevuta_file_path = ?
                            WHERE id = ?
                            """,
                            (note_val, ricevuta_fp, int(_id)),
                        )
                    else:
                        cur.execute(
                            """
                            UPDATE fse_queue_documenti
                            SET stato = 'INVIATO_MANUALE',
                                note = ?
                            WHERE id = ?
                            """,
                            (note_val, int(_id)),
                        )
                    conn.commit()
                st.success("Marcato come INVIATO_MANUALE.")
                st.rerun()
        with cols[2]:
            if st.button("⚠️ Marca ERRORE", key=f"fse_queue_mark_err_{_id}", use_container_width=True, type="secondary"):
                with self.model.db.get_connection() as conn:
                    _ensure_fse_queue_table_anagrafica(conn)
                    cur = conn.cursor()
                    cur.execute("UPDATE fse_queue_documenti SET stato = 'ERRORE' WHERE id = ?", (int(_id),))
                    conn.commit()
                st.warning("Marcato come ERRORE.")
                st.rerun()


class PaginaFatturazioneAnagrafica:
    """Documenti di incasso: ricevuta PDF (paziente, non SDI) oppure XML FatturaPA + registro."""

    def __init__(self, anagrafica_model, auth):
        self.model = anagrafica_model
        self.auth = auth

    def mostra(self):
        import pandas as pd
        from pathlib import Path
        from decimal import ROUND_HALF_UP, Decimal
        from core.fatturapa import (
            DatiBonificoProforma,
            FatturaPA,
            FatturaPAIssuer,
            FatturaPARecipient,
            FatturaPALine,
            build_fatturapa_xml,
            build_ricevuta_pdf_bytes,
        )
        from core.config import Config

        st.markdown(
            """
            <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px; border-left: 4px solid #c9a227;
                        margin-bottom: 20px; border: 1px solid rgba(201, 162, 39, 0.3);">
                <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">💶 Documenti e incassi</h2>
                <p style="color: #e2e8f0; margin: 4px 0 0 0; font-size: 0.9rem;">
                    Due flussi distinti: <strong style="color:#fff;">Ricevuta PDF</strong> per il paziente (documento di cortesia, senza SDI) e
                    <strong style="color:#fff;">XML FatturaPA</strong> per fattura elettronica (export SDI/intermediario). Registro unico in basso.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        render_guida_fatturazione()

        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
        if not codici_ok:
            st.info(
                "Nessun codice P- risulta accessibile con le **stesse regole dell'App Clinica** "
                "(referente, operatore autorizzato, e in Fase 1 anche i pazienti sandbox condivisi se previsti)."
            )
            return

        tab1, tab2 = st.tabs(["📄 Nuovo documento", "📚 Registro documenti"])

        with tab1:
            with self.model.db.get_connection() as conn:
                cur = conn.cursor()
                placeholders = ",".join(["?"] * len(codici_ok))
                cur.execute(
                    f"""
                    SELECT codice_paziente, nome, cognome, codice_fiscale, partita_iva,
                           indirizzo_completo, cap, citta_residenza, provincia, pec, email
                    FROM pazienti_anagrafica
                    WHERE data_eliminazione IS NULL AND codice_paziente IN ({placeholders})
                    ORDER BY cognome, nome
                    """,
                    (*list(codici_ok),),
                )
                paz_rows = cur.fetchall()
            paz_by_codice = {}
            opts_codici = []
            for r in paz_rows:
                (
                    codice,
                    nome,
                    cognome,
                    cf,
                    piva,
                    ind,
                    cap,
                    citta,
                    prov,
                    pec,
                    email,
                ) = r
                opts_codici.append(codice)
                paz_by_codice[codice] = {
                    "codice_paziente": codice,
                    "nome": nome,
                    "cognome": cognome,
                    "codice_fiscale": cf,
                    "partita_iva": piva,
                    "indirizzo": ind,
                    "cap": cap,
                    "citta": citta,
                    "provincia": prov,
                    "pec": pec,
                    "email": email,
                }
            if not opts_codici:
                st.info("Nessun paziente anagrafico disponibile.")
                return

            # Selezione robusta: valore = codice paziente (chiave stabile), label = cognome/nome per leggibilità
            def _fmt_codice(cod: str) -> str:
                pp = paz_by_codice.get(cod) or {}
                nome = (pp.get("nome") or "").strip()
                cognome = (pp.get("cognome") or "").strip()
                label = f"{cognome} {nome}".strip()
                return f"{label} ({cod})" if label else str(cod)

            sel_codice = st.selectbox(
                "Paziente",
                options=opts_codici,
                index=0,
                key="fatt_sel_paziente",
                format_func=_fmt_codice,
            )
            p = paz_by_codice.get(sel_codice) or {}
            _kpat = f"__{sel_codice}"
            _uid_fatt = st.session_state.get("user", {}).get("user_id")
            _emit = f"_u{_uid_fatt}" if _uid_fatt is not None else "_u0"
            t_emittente = self.auth.get_dati_emittente_fatturazione(_uid_fatt)

            # Allinea campi cliente dall'anagrafica ogni volta che cambia il paziente (Streamlit altrimenti lascia vecchi valori in session_state)
            if st.session_state.get("fatt_last_sel_paziente_fatt") != sel_codice:
                st.session_state["fatt_last_sel_paziente_fatt"] = sel_codice
                _den = (
                    f"{(p.get('cognome') or '').strip()} {(p.get('nome') or '').strip()}".strip()
                    or p.get("codice_paziente")
                    or "Cliente"
                )
                st.session_state[f"fatt_cli_den{_kpat}"] = _den
                st.session_state[f"fatt_cli_cf{_kpat}"] = (p.get("codice_fiscale") or "").strip()
                st.session_state[f"fatt_cli_piva{_kpat}"] = (p.get("partita_iva") or "").strip()
                st.session_state[f"fatt_cli_pec{_kpat}"] = (p.get("pec") or "").strip()
                st.session_state[f"fatt_cli_email{_kpat}"] = (p.get("email") or "").strip()
                st.session_state[f"fatt_cli_ind{_kpat}"] = (p.get("indirizzo") or "").strip()
                st.session_state[f"fatt_cli_cap{_kpat}"] = (p.get("cap") or "").strip()
                st.session_state[f"fatt_cli_com{_kpat}"] = (p.get("citta") or "").strip()
                st.session_state[f"fatt_cli_prov{_kpat}"] = (p.get("provincia") or "").strip()
                st.session_state[f"fatt_cli_cod_dest{_kpat}"] = "0000000"

            st.markdown("#### Modalità")
            modalita_doc = st.radio(
                "Scegli il tipo di documento",
                options=["ricevuta_pdf", "fatturapa_xml"],
                index=0,
                key="fatt_modalita_doc",
                horizontal=True,
                format_func=lambda x: (
                    "📄 Ricevuta PDF — per il paziente (non SDI)"
                    if x == "ricevuta_pdf"
                    else "📑 XML FatturaPA — fattura elettronica (SDI/intermediario)"
                ),
            )
            is_pdf = modalita_doc == "ricevuta_pdf"
            if is_pdf:
                lbl_numero = "Numero ricevuta / riferimento"
                lbl_data = "Data documento"
                lbl_em_den = "Studio / denominazione professionista"
                sec_em = "Dati studio (chi emette la ricevuta)"
                sec_cli = "Dati paziente (destinatario)"
                sec_righe = "Dettaglio prestazione e importi"
                lbl_cli_den = "Nome o denominazione paziente"
                lbl_riga_descr = "Descrizione prestazione"
                hint_riep = "Riepilogo importi — ricevuta"
            else:
                lbl_numero = "Numero fattura (FatturaPA)"
                lbl_data = "Data fattura"
                lbl_em_den = "Denominazione (Cedente/Prestatore)"
                sec_em = "Dati emittente — Cedente/Prestatore (FatturaPA)"
                sec_cli = "Dati cliente — Cessionario/Committente (FatturaPA)"
                sec_righe = "Righe fattura — beni e servizi"
                lbl_cli_den = "Denominazione (ragione sociale o nome)"
                lbl_riga_descr = "Descrizione riga (prestazione / voce)"
                hint_riep = "Riepilogo importi — fattura"

            coln1, coln2 = st.columns([1, 1])
            with coln1:
                numero_default = (
                    self.model.get_next_numero_fattura()
                    if getattr(self.model, "get_next_numero_fattura", None)
                    else f"{date.today().year}-0001"
                )
                numero = st.text_input(lbl_numero, value=numero_default, key=f"fatt_numero{_emit}")
            with coln2:
                data_f = st.date_input(lbl_data, value=date.today(), key=f"fatt_data{_emit}")

            st.markdown(f"#### {sec_em}")
            t = t_emittente
            col_e1, col_e2 = st.columns([2, 1])
            with col_e1:
                em_den = st.text_input(lbl_em_den, value=t.get("nome_completo", ""), key=f"fatt_em_den{_emit}")
            with col_e2:
                em_regime = st.text_input("Regime fiscale (es. RF19)", value="RF19", key=f"fatt_em_regime{_emit}")
            col_e3, col_e4, col_e5 = st.columns([1, 1, 1])
            with col_e3:
                em_piva = st.text_input("P.IVA", value=t.get("partita_iva", ""), key=f"fatt_em_piva{_emit}")
            with col_e4:
                em_cf = st.text_input("Codice fiscale (opz.)", value=t.get("codice_fiscale", ""), key=f"fatt_em_cf{_emit}")
            with col_e5:
                em_nazione = st.text_input("Nazione", value="IT", key=f"fatt_em_nazione{_emit}")
            col_ea, col_eb, col_ec = st.columns([1, 1, 1])
            with col_ea:
                em_pec = st.text_input("PEC (emittente)", value=t.get("pec", ""), key=f"fatt_em_pec{_emit}")
            with col_eb:
                em_email = st.text_input("Email (emittente)", value=t.get("email", ""), key=f"fatt_em_email{_emit}")
            with col_ec:
                em_tel = st.text_input("Telefono (emittente)", value=t.get("telefono", ""), key=f"fatt_em_tel{_emit}")
            col_e6, col_e7, col_e8, col_e9 = st.columns([2, 1, 1, 1])
            with col_e6:
                em_ind = st.text_input("Indirizzo", value=t.get("indirizzo", ""), key=f"fatt_em_ind{_emit}")
            with col_e7:
                em_cap = st.text_input("CAP", value="", key=f"fatt_em_cap{_emit}")
            with col_e8:
                em_com = st.text_input("Comune", value="", key=f"fatt_em_com{_emit}")
            with col_e9:
                em_prov = st.text_input("Provincia", value="", key=f"fatt_em_prov{_emit}")

            st.markdown(f"#### {sec_cli}")
            # Chiavi widget per-paziente + sync sopra al cambio paziente
            cli_den_default = f"{(p.get('cognome') or '').strip()} {(p.get('nome') or '').strip()}".strip() or p.get("codice_paziente") or "Cliente"
            col_c1, col_c2 = st.columns([2, 1])
            with col_c1:
                cli_den = st.text_input(lbl_cli_den, value=cli_den_default, key=f"fatt_cli_den{_kpat}")
            with col_c2:
                if is_pdf:
                    st.caption("Codice destinatario SDI: non serve per la ricevuta PDF.")
                    cod_dest = "0000000"
                else:
                    cod_dest = st.text_input(
                        "Codice destinatario SDI",
                        value="0000000",
                        key=f"fatt_cli_cod_dest{_kpat}",
                        help="Per privati: 0000000",
                    )
            col_c3, col_c4, col_c5 = st.columns([1, 1, 1])
            with col_c3:
                cli_cf = st.text_input("CF (opz.)", value=p.get("codice_fiscale") or "", key=f"fatt_cli_cf{_kpat}")
            with col_c4:
                cli_piva = st.text_input("P.IVA (opz.)", value=p.get("partita_iva") or "", key=f"fatt_cli_piva{_kpat}")
            with col_c5:
                cli_pec = st.text_input("PEC (opz.)", value=p.get("pec") or "", key=f"fatt_cli_pec{_kpat}")
            col_c6, col_c7, col_c8, col_c9 = st.columns([2, 1, 1, 1])
            with col_c6:
                cli_ind = st.text_input("Indirizzo", value=p.get("indirizzo") or "", key=f"fatt_cli_ind{_kpat}")
            with col_c7:
                cli_cap = st.text_input("CAP", value=p.get("cap") or "", key=f"fatt_cli_cap{_kpat}")
            with col_c8:
                cli_com = st.text_input("Comune", value=p.get("citta") or "", key=f"fatt_cli_com{_kpat}")
            with col_c9:
                cli_prov = st.text_input("Provincia", value=p.get("provincia") or "", key=f"fatt_cli_prov{_kpat}")

            st.caption("Dati anagrafici aggiornati automaticamente al cambio paziente; puoi modificarli prima di generare il documento.")
            cli_email = st.text_input(
                "Email (opz.)",
                value="",
                key=f"fatt_cli_email{_kpat}",
                help="Da anagrafica; non inclusa nel XML FatturaPA minimo.",
            )

            st.markdown(f"#### {sec_righe}")
            descr = st.text_area(
                lbl_riga_descr,
                value="Prestazione fisioterapica",
                key="fatt_line_descr",
                height=90,
            )
            col_l1, col_l2, col_l3, col_l4 = st.columns([1, 1, 1, 1])
            with col_l1:
                qta = st.number_input("Quantità", min_value=0.0, value=1.0, step=1.0, key="fatt_line_qta")
            with col_l2:
                prezzo = st.number_input("Prezzo unitario", min_value=0.0, value=50.0, step=1.0, key="fatt_line_pu")
            with col_l3:
                aliquota = st.number_input("IVA %", min_value=0.0, value=0.0, step=1.0, key="fatt_line_iva")
            with col_l4:
                natura = st.text_input("Natura (se IVA 0)", value="N4", key="fatt_line_natura")

            contesto_emittente = st.radio(
                "Contesto emittente / prestazione",
                options=["lp_fisio", "centro", "medico"],
                index=0,
                key="fatt_contesto_emittente",
                horizontal=True,
                format_func=lambda x: {
                    "lp_fisio": "Fisioterapista libero professionista",
                    "centro": "Centro / struttura o fatturazione societaria",
                    "medico": "Prestazione prestata da medico",
                }[x],
            )
            if contesto_emittente == "lp_fisio":
                st.caption(
                    "Il contributo INPS 4% sulla prestazione sanitaria riguarda solo specifiche situazioni da lavoratore autonomo. "
                    "Attivalo solo se nel tuo caso è dovuto; in dubbio chiedi al commercialista."
                )
                contributo_inps = st.checkbox(
                    "Scorpora contributo INPS 4% dal totale (voce separata; il totale da pagare non aumenta)",
                    value=False,
                    key="fatt_inps_4",
                )
            else:
                contributo_inps = False
                if contesto_emittente == "centro":
                    st.caption(
                        "Per centro / struttura o fatturazione societaria questa voce di solito non si applica: contributo INPS non proposto."
                    )
                else:
                    st.caption(
                        "Per prestazione prestata da medico questa voce non è prevista qui: contributo INPS non proposto."
                    )

            causale = st.text_input("Causale (opz.)", value="", key="fatt_causale")
            metodo_pag = st.text_input("Metodo pagamento (opz.)", value="", key="fatt_metodo_pag")

            opposizione_ts_pdf = False
            if is_pdf:
                opposizione_ts_pdf = st.checkbox(
                    "Opposizione assistito al Sistema TS (730 precompilato)",
                    value=False,
                    key="fatt_opposizione_ts",
                    help="Se attivo, sulla ricevuta/proforma PDF viene riportata la dicitura di mancata trasmissione al TS (D.M. 31/07/2015 art. 3). Il flag è salvato nel registro con la fattura.",
                )

            tipo_pdf = "ricevuta"
            is_proforma_pdf = False
            bank_intest = ""
            bank_iban = ""
            bank_bic = ""
            bank_banca = ""
            bank_causale = ""
            note_pagamento = ""
            if is_pdf:
                tipo_pdf = st.radio(
                    "Tipo PDF (paziente)",
                    options=["ricevuta", "proforma"],
                    index=0,
                    key="fatt_tipo_pdf",
                    horizontal=True,
                    format_func=lambda x: (
                        "Ricevuta"
                        if x == "ricevuta"
                        else "Proforma (saldo differito / bonifico)"
                    ),
                )
                is_proforma_pdf = tipo_pdf == "proforma"
                if is_proforma_pdf:
                    st.caption(
                        "Proforma: copia informativa per pagamento dopo più sedute o con bonifico; non è fattura elettronica né FatturaPA."
                    )
                    note_pagamento = st.text_area(
                        "Modalità di pagamento (es. saldo dopo N sedute, bonifico entro data …)",
                        value="",
                        key=f"fatt_note_pagamento{_kpat}{_emit}",
                        height=72,
                    )
                    with st.expander("Coordinate bancarie (per il paziente)", expanded=True):
                        bank_intest = st.text_input(
                            "Intestatario conto",
                            value=(t.get("conto_intestatario") or em_den or "").strip(),
                            key=f"fatt_bank_intest{_kpat}{_emit}",
                        )
                        bank_iban = st.text_input(
                            "IBAN",
                            value=(t.get("iban") or "").strip(),
                            key=f"fatt_bank_iban{_kpat}{_emit}",
                            help="Con o senza spazi: nel PDF verrà mostrato compatto.",
                        )
                        bank_banca = st.text_input(
                            "Nome banca (opz.)",
                            value=(t.get("banca") or "").strip(),
                            key=f"fatt_bank_banca{_kpat}{_emit}",
                        )
                        bank_bic = st.text_input(
                            "BIC/SWIFT (opz.)",
                            value=(t.get("bic_swift") or "").strip(),
                            key=f"fatt_bank_bic{_kpat}{_emit}",
                        )
                        bank_causale = st.text_input(
                            "Causale bonifico (opz.)",
                            value=(f"Proforma {numero}" if (numero or "").strip() else ""),
                            key=f"fatt_bank_causale{_kpat}{_emit}",
                        )

            totale_compenso = float(qta) * float(prezzo)
            if contributo_inps:
                # Scorporo: il totale indicato (q.tà × prezzo) è quanto paga il paziente; il 4% è una quota INPS evidenziata, non un'aggiunta
                contributo_val = round(totale_compenso * 0.04, 2)
                netto_prestazione = round(totale_compenso - contributo_val, 2)
                imponibile = netto_prestazione
                iva_percent = 0.0
                imposta = 0.0
                totale = totale_compenso
            else:
                contributo_val = 0.0
                netto_prestazione = totale_compenso
                imponibile = totale_compenso
                iva_percent = float(aliquota)
                imposta = imponibile * (iva_percent / 100.0)
                totale = imponibile + imposta
            # Imposta di bollo (es. regime forfettario): oltre €77,47 sull'importo prestazione (q.tà × prezzo), tipicamente €2,00
            _bollo_soglia = 77.47
            _bollo_importo = 2.0
            applica_bollo = round(totale_compenso, 2) > _bollo_soglia
            bollo_val = round(_bollo_importo, 2) if applica_bollo else 0.0
            totale_con_bollo = round(totale + bollo_val, 2)
            st.caption(hint_riep)
            if contributo_inps:
                st.caption(
                    "Totale da pagare = Quantità × Prezzo. Il contributo INPS 4% è scorporato da quel totale "
                    "(compenso netto + contributo = totale; il totale non aumenta)."
                )
            if applica_bollo:
                st.caption(
                    f"**Imposta di bollo:** applicata €{_bollo_importo:.2f} perché l'importo prestazione (q.tà × prezzo) supera €{_bollo_soglia:.2f}. "
                    "Il totale da pagare include il bollo. Verifica con il commercialista."
                )
            if contributo_inps:
                riepilogo_dict = {
                    "Compenso prestazione (netto contributo) €": round(netto_prestazione, 2),
                    "Contributo INPS 4% (scorporato) €": round(contributo_val, 2),
                }
                if applica_bollo:
                    riepilogo_dict["Imposta di bollo €"] = round(bollo_val, 2)
                riepilogo_dict["IVA €"] = round(imposta, 2)
                riepilogo_dict["Totale da pagare €"] = round(totale_con_bollo, 2)
            else:
                riepilogo_dict = {
                    "Imponibile €": round(imponibile, 2),
                    "IVA €": round(imposta, 2),
                }
                if applica_bollo:
                    riepilogo_dict["Imposta di bollo €"] = round(bollo_val, 2)
                riepilogo_dict["Totale €"] = round(totale_con_bollo, 2)
            st.write(riepilogo_dict)

            def _riepilogo_pdf_inps_rows():
                r = [
                    ["Compenso prestazione (netto contributo) €", f"{round(netto_prestazione, 2):.2f}"],
                    ["Contributo INPS 4% (scorporato) €", f"{round(contributo_val, 2):.2f}"],
                ]
                if applica_bollo:
                    r.append(["Imposta di bollo €", f"{round(bollo_val, 2):.2f}"])
                r.append(["Totale da pagare €", f"{round(totale_con_bollo, 2):.2f}"])
                return r

            def _build_invoice() -> FatturaPA:
                issuer = FatturaPAIssuer(
                    denominazione=(em_den or "").strip() or "Emittente",
                    piva=(em_piva or "").strip(),
                    cf=(em_cf or "").strip() or None,
                    pec=(em_pec or "").strip() or None,
                    email=(em_email or "").strip() or None,
                    telefono=(em_tel or "").strip() or None,
                    regime_fiscale=(em_regime or "RF19").strip(),
                    indirizzo=(em_ind or "").strip(),
                    cap=(em_cap or "").strip(),
                    comune=(em_com or "").strip(),
                    provincia=(em_prov or "").strip(),
                    nazione=(em_nazione or "IT").strip() or "IT",
                )
                recipient = FatturaPARecipient(
                    denominazione=(cli_den or "").strip() or "Cliente",
                    cf=(cli_cf or "").strip() or None,
                    piva=(cli_piva or "").strip() or None,
                    indirizzo=(cli_ind or "").strip(),
                    cap=(cli_cap or "").strip(),
                    comune=(cli_com or "").strip(),
                    provincia=(cli_prov or "").strip(),
                    codice_destinatario=(cod_dest or "0000000").strip() or "0000000",
                    pec=(cli_pec or "").strip() or None,
                )
                _nat = (natura or "").strip() or "N4"
                _bollo_line = FatturaPALine(
                    descrizione="Imposta di bollo (importo prestazione oltre €77,47)",
                    quantita=Decimal("1"),
                    prezzo_unitario=Decimal(str(bollo_val)),
                    aliquota_iva=Decimal("0"),
                    natura=_nat,
                )
                if contributo_inps and contributo_val > 0:
                    qd = Decimal(str(qta or 0))
                    netto_d = Decimal(str(netto_prestazione))
                    if qd > 0:
                        pu_netto = (netto_d / qd).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    else:
                        pu_netto = Decimal("0")
                    line = FatturaPALine(
                        descrizione=(descr or "").strip() or "Prestazione",
                        quantita=qd,
                        prezzo_unitario=pu_netto,
                        aliquota_iva=Decimal("0"),
                        natura=_nat,
                    )
                    lines = [
                        line,
                        FatturaPALine(
                            descrizione="Contributo INPS 4% (scorporato)",
                            quantita=Decimal("1"),
                            prezzo_unitario=Decimal(str(contributo_val)),
                            aliquota_iva=Decimal("0"),
                            natura=_nat,
                        ),
                    ]
                    if applica_bollo and bollo_val > 0:
                        lines.append(_bollo_line)
                else:
                    line = FatturaPALine(
                        descrizione=(descr or "").strip() or "Prestazione",
                        quantita=Decimal(str(qta or 0)),
                        prezzo_unitario=Decimal(str(prezzo or 0)),
                        aliquota_iva=Decimal(str(aliquota or 0)),
                        natura=(natura or "").strip() or None,
                    )
                    lines = [line]
                    if applica_bollo and bollo_val > 0:
                        lines.append(_bollo_line)
                return FatturaPA(
                    numero=(numero or "").strip(),
                    data=data_f,
                    issuer=issuer,
                    recipient=recipient,
                    lines=lines,
                    causale=(causale or "").strip() or None,
                )

            col_btn1, col_btn2 = st.columns([1, 1])
            with col_btn1:
                if is_pdf:
                    _gen_lbl = (
                        "🧾 Genera proforma PDF (download)"
                        if is_proforma_pdf
                        else "🧾 Genera ricevuta PDF (download)"
                    )
                    if st.button(_gen_lbl, type="primary", use_container_width=True, key="fatt_gen_pdf"):
                        inv = _build_invoice()
                        _db = (
                            DatiBonificoProforma(
                                intestatario=(bank_intest or "").strip(),
                                iban=(bank_iban or "").strip(),
                                bic_swift=(bank_bic or "").strip(),
                                banca=(bank_banca or "").strip(),
                                causale=(bank_causale or "").strip(),
                                note_pagamento=(note_pagamento or "").strip(),
                            )
                            if is_proforma_pdf
                            else None
                        )
                        pdf_bytes = build_ricevuta_pdf_bytes(
                            inv,
                            titolo_documento=(
                                "Proforma / richiesta di pagamento"
                                if is_proforma_pdf
                                else "Ricevuta di prestazione"
                            ),
                            titolo_emittente="Studio / professionista",
                            titolo_destinatario="Paziente",
                            titolo_riquadro=(
                                "Dettaglio proforma" if is_proforma_pdf else "Dati ricevuta"
                            ),
                            is_proforma=bool(is_proforma_pdf),
                            dati_bonifico=_db,
                            riepilogo_rows=_riepilogo_pdf_inps_rows() if contributo_inps else None,
                            opposizione_ts=bool(opposizione_ts_pdf),
                        )
                        _pfx = "proforma_" if is_proforma_pdf else "ricevuta_"
                        _dl = "⬇️ Scarica proforma PDF" if is_proforma_pdf else "⬇️ Scarica ricevuta PDF"
                        st.download_button(
                            _dl,
                            data=pdf_bytes,
                            file_name=f"{_pfx}{inv.numero}.pdf".replace("/", "_").replace(" ", "_"),
                            mime="application/pdf",
                            use_container_width=True,
                            key="fatt_dl_pdf",
                        )
                else:
                    if st.button("🧾 Genera XML FatturaPA (download)", type="primary", use_container_width=True, key="fatt_gen_xml"):
                        inv = _build_invoice()
                        xml_bytes = build_fatturapa_xml(inv)
                        st.download_button(
                            "⬇️ Scarica XML FatturaPA",
                            data=xml_bytes,
                            file_name=f"IT{inv.issuer.piva}_{inv.numero}.xml".replace("/", "_").replace(" ", "_"),
                            mime="application/xml",
                            use_container_width=True,
                            key="fatt_dl_xml",
                        )

            with col_btn2:
                if is_pdf:
                    _save_lbl = (
                        "💾 Registra proforma PDF nel registro"
                        if is_proforma_pdf
                        else "💾 Registra ricevuta PDF nel registro"
                    )
                    if st.button(_save_lbl, use_container_width=True, key="fatt_salva_registro_pdf"):
                        user_id = st.session_state.get("user", {}).get("user_id")
                        codice_paziente = p.get("codice_paziente")
                        if not codice_paziente:
                            st.error("Codice paziente mancante.")
                        else:
                            inv = _build_invoice()
                            _db = (
                                DatiBonificoProforma(
                                    intestatario=(bank_intest or "").strip(),
                                    iban=(bank_iban or "").strip(),
                                    bic_swift=(bank_bic or "").strip(),
                                    banca=(bank_banca or "").strip(),
                                    causale=(bank_causale or "").strip(),
                                    note_pagamento=(note_pagamento or "").strip(),
                                )
                                if is_proforma_pdf
                                else None
                            )
                            pdf_bytes = build_ricevuta_pdf_bytes(
                                inv,
                                titolo_documento=(
                                    "Proforma / richiesta di pagamento"
                                    if is_proforma_pdf
                                    else "Ricevuta di prestazione"
                                ),
                                titolo_emittente="Studio / professionista",
                                titolo_destinatario="Paziente",
                                titolo_riquadro=(
                                    "Dettaglio proforma" if is_proforma_pdf else "Dati ricevuta"
                                ),
                                is_proforma=bool(is_proforma_pdf),
                                dati_bonifico=_db,
                                riepilogo_rows=_riepilogo_pdf_inps_rows() if contributo_inps else None,
                                opposizione_ts=bool(opposizione_ts_pdf),
                            )
                            root_dir = Path(Config.ANAGRAFICA_DB_PATH).parent
                            out_dir = root_dir / "fatture" / codice_paziente
                            out_dir.mkdir(parents=True, exist_ok=True)
                            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                            _pfx = "proforma_" if is_proforma_pdf else "ricevuta_"
                            pdf_path = out_dir / f"{_pfx}{inv.numero}_{ts}.pdf"
                            try:
                                pdf_path.write_bytes(pdf_bytes)
                            except Exception as e:
                                st.error(f"Errore salvataggio PDF su disco: {e}")
                                return
                            ok = (
                                self.model.crea_fattura(
                                    codice_paziente=codice_paziente,
                                    numero_fattura=inv.numero,
                                    data_fattura=str(data_f),
                                    importo=float(imponibile),
                                    iva=float(imposta),
                                    totale=float(totale_con_bollo),
                                    descrizione=(descr or "").strip(),
                                    metodo_pagamento=(metodo_pag or "").strip(),
                                    file_path=str(pdf_path),
                                    creato_da=user_id,
                                    opposizione_ts=bool(opposizione_ts_pdf),
                                )
                                if getattr(self.model, "crea_fattura", None)
                                else False
                            )
                            if ok:
                                st.success(
                                    "Proforma PDF registrata nel registro."
                                    if is_proforma_pdf
                                    else "Ricevuta PDF registrata nel registro."
                                )
                                st.rerun()
                            else:
                                st.error("Errore durante il salvataggio in registro (numero già usato?).")
                else:
                    if st.button("💾 Registra fattura XML nel registro", use_container_width=True, key="fatt_salva_registro"):
                        user_id = st.session_state.get("user", {}).get("user_id")
                        codice_paziente = p.get("codice_paziente")
                        if not codice_paziente:
                            st.error("Codice paziente mancante.")
                        else:
                            inv = _build_invoice()
                            xml_bytes = build_fatturapa_xml(inv)
                            root_dir = Path(Config.ANAGRAFICA_DB_PATH).parent
                            out_dir = root_dir / "fatture" / codice_paziente
                            out_dir.mkdir(parents=True, exist_ok=True)
                            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                            xml_path = out_dir / f"fattura_{inv.numero}_{ts}.xml"
                            try:
                                xml_path.write_bytes(xml_bytes)
                            except Exception as e:
                                st.error(f"Errore salvataggio XML su disco: {e}")
                                return
                            ok = (
                                self.model.crea_fattura(
                                    codice_paziente=codice_paziente,
                                    numero_fattura=inv.numero,
                                    data_fattura=str(data_f),
                                    importo=float(imponibile),
                                    iva=float(imposta),
                                    totale=float(totale_con_bollo),
                                    descrizione=(descr or "").strip(),
                                    metodo_pagamento=(metodo_pag or "").strip(),
                                    file_path=str(xml_path),
                                    creato_da=user_id,
                                )
                                if getattr(self.model, "crea_fattura", None)
                                else False
                            )
                            if ok:
                                st.success("Fattura elettronica (XML FatturaPA) registrata nel registro.")
                                st.rerun()
                            else:
                                st.error("Errore durante il salvataggio in registro (numero già usato?).")

        with tab2:
            filtro_cod = st.selectbox(
                "Filtro paziente (opzionale)",
                options=["Tutti"] + sorted(list(codici_ok)),
                index=0,
                key="fatt_reg_filtro_cod",
            )
            limit = st.number_input("Max righe", min_value=50, max_value=5000, value=300, step=50, key="fatt_reg_limit")
            codice_filter = None if filtro_cod == "Tutti" else filtro_cod
            rows = self.model.list_fatture(codice_filter, limit=int(limit)) if getattr(self.model, "list_fatture", None) else []
            if not rows:
                st.info("Nessun documento nel registro per i filtri selezionati.")
                return
            df = pd.DataFrame(
                rows,
                columns=[
                    "ID",
                    "Codice paziente",
                    "Numero",
                    "Data",
                    "Imponibile",
                    "IVA",
                    "Totale",
                    "Descrizione",
                    "Stato",
                    "Data pagamento",
                    "Metodo pagamento",
                    "File",
                    "Oppos. TS",
                    "Creato il",
                ],
            )
            st.dataframe(df, width="stretch", hide_index=True)
            st.caption(f"Righe mostrate: {len(df)}")

            sel = st.number_input(
                "ID documento (per scaricare il file allegato)",
                min_value=0,
                value=int(df.iloc[0]["ID"]) if len(df) > 0 else 0,
                step=1,
                key="fatt_reg_sel_id",
            )
            if not sel:
                return
            row = df[df["ID"] == int(sel)]
            if row.empty:
                st.warning("Documento non trovato.")
                return
            fp = str(row.iloc[0]["File"] or "").strip()
            if not fp:
                st.info("Nessun file associato a questo documento.")
                return
            try:
                fbytes = Path(fp).read_bytes()
                ext = (Path(fp).suffix or "").lower()
                if ext == ".pdf":
                    _fn = Path(fp).name.lower()
                    label = (
                        "⬇️ Scarica proforma PDF"
                        if _fn.startswith("proforma_")
                        else "⬇️ Scarica ricevuta PDF"
                    )
                    mime = "application/pdf"
                else:
                    label = "⬇️ Scarica XML FatturaPA"
                    mime = "application/xml"
                st.download_button(
                    label,
                    data=fbytes,
                    file_name=Path(fp).name,
                    mime=mime,
                    use_container_width=True,
                    key="fatt_reg_dl_file",
                )
            except Exception as e:
                st.error(f"Impossibile leggere il file associato: {e}")


class PaginaSistemaTSAnagrafica:
    """Sistema Tessera Sanitaria: coda invii spese sanitarie + export per caricamento portale."""

    def __init__(self, anagrafica_model, auth):
        self.model = anagrafica_model
        self.auth = auth

    def mostra(self):
        import pandas as pd
        from decimal import Decimal
        from core.ts_spese_xml import TsDocumentoSpesa, TsVoceSpesa, build_ts_precompilata_xml
        from core.ts_xsd_validator import validate_xml_against_xsd

        st.markdown(
            """
            <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px; border-left: 4px solid #c9a227;
                        margin-bottom: 20px; border: 1px solid rgba(201, 162, 39, 0.3);">
                <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">📡 Sistema TS (Spese sanitarie)</h2>
                <p style="color: #e2e8f0; margin: 4px 0 0 0; font-size: 0.9rem;">
                    Preparazione e export XML per il <strong style="color:#fff;">Sistema TS</strong>
                    (730 precompilato). L’invio sul portale ufficiale è <strong style="color:#fff;">manuale</strong>.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        render_guida_sistema_ts()

        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
        if not codici_ok:
            st.info(
                "Nessun codice P- risulta accessibile con le **stesse regole dell'App Clinica** "
                "(referente, operatore autorizzato, e in Fase 1 anche i pazienti sandbox condivisi se previsti)."
            )
            return

        tab1, tab2 = st.tabs(["⚙️ Prepara da fatture", "📬 Coda invii TS"])

        with tab1:
            st.caption("Crea righe TS a partire dalle fatture già presenti nel registro (idempotente per fattura).")
            col1, col2, col3 = st.columns([1, 1, 1])
            with col1:
                data_target = st.date_input("Data fattura", value=date.today(), key="ts_prep_data")
            with col2:
                pagamento_tracciato = st.checkbox("Pagamento tracciato", value=True, key="ts_prep_tracciato")
            with col3:
                opposizione = st.checkbox("Opposizione paziente", value=False, key="ts_prep_opposizione")
            col4, col5, col6 = st.columns([1, 1, 1])
            with col4:
                tipo_spesa = st.selectbox(
                    "Tipo spesa (TS)",
                    options=["SR", "SP", "TK", "FC", "FV", "AS", "AD", "CT", "PI", "IC", "AA", "SV"],
                    index=0,
                    key="ts_prep_tipo_spesa",
                    help="Codifica secondo tracciato TS (es. SR/SP).",
                )
            with col5:
                natura_iva = st.text_input(
                    "Natura IVA (se IVA 0)",
                    value="N2.2",
                    key="ts_prep_natura_iva",
                    help="Esempio forfettario: N2.2 (verifica con commercialista).",
                )
            with col6:
                dispositivo = st.number_input(
                    "Dispositivo",
                    min_value=1,
                    max_value=999,
                    value=1,
                    step=1,
                    key="ts_prep_dispositivo",
                    help="Valore 1..999 richiesto nel numDocumentoFiscale.",
                )

            with self.model.db.get_connection() as conn:
                cur = conn.cursor()
                placeholders = ",".join(["?"] * len(codici_ok))
                cur.execute(
                    f"""
                    SELECT f.id, f.codice_paziente, f.numero_fattura, f.data_fattura, f.totale,
                           p.codice_fiscale, p.nome, p.cognome
                    FROM fatture_paziente f
                    JOIN pazienti_anagrafica p ON p.codice_paziente = f.codice_paziente
                    WHERE f.codice_paziente IN ({placeholders})
                      AND date(f.data_fattura) = date(?)
                    ORDER BY f.id DESC
                    """,
                    (*list(codici_ok), str(data_target)),
                )
                fatt_rows = cur.fetchall()

            if not fatt_rows:
                st.info("Nessuna fattura trovata per la data selezionata.")
            else:
                df = pd.DataFrame(
                    fatt_rows,
                    columns=[
                        "Fattura ID",
                        "Codice paziente",
                        "Numero",
                        "Data",
                        "Totale",
                        "CF",
                        "Nome",
                        "Cognome",
                    ],
                )
                st.dataframe(df, width="stretch", hide_index=True)
                st.caption(f"Fatture trovate: {len(df)}")

                if st.button("➕ Crea/aggiorna righe TS per queste fatture", type="primary", use_container_width=True, key="ts_prep_btn"):
                    user_id = st.session_state.get("user", {}).get("user_id")
                    ok_n = 0
                    ko_n = 0
                    for fid in df["Fattura ID"].tolist():
                        ok = self.model.upsert_ts_from_fattura(
                            int(fid),
                            pagamento_tracciato=bool(pagamento_tracciato),
                            opposizione=bool(opposizione),
                            tipo_spesa=(tipo_spesa or "SR"),
                            natura_iva=(natura_iva or "").strip() or None,
                            dispositivo=int(dispositivo or 1),
                            creato_da=user_id,
                        )
                        if ok:
                            ok_n += 1
                        else:
                            ko_n += 1
                    st.success(f"Operazione completata. OK: {ok_n}, KO: {ko_n}")
                    st.rerun()

        with tab2:
            colf1, colf2, colf3 = st.columns([1.2, 1, 1])
            with colf1:
                filtro_stato = st.selectbox(
                    "Stato",
                    options=["Tutti", "DA_INVIARE", "INVIATO", "ERRORE"],
                    index=0,
                    key="ts_queue_filtro_stato",
                )
            with colf2:
                limite = st.number_input("Max righe", min_value=50, max_value=5000, value=500, step=50, key="ts_queue_limite")
            with colf3:
                export_only_da_inviare = st.checkbox("Export solo DA_INVIARE", value=True, key="ts_queue_export_only_da_inviare")

            stati = None if filtro_stato == "Tutti" else [filtro_stato]
            rows = self.model.list_ts_queue(stati=stati, limit=int(limite)) if getattr(self.model, "list_ts_queue", None) else []
            if not rows:
                st.info("Nessuna riga in coda TS per i filtri selezionati.")
                return
            dfq = pd.DataFrame(
                rows,
                columns=[
                    "ID",
                    "Codice paziente",
                    "Fattura ID",
                    "Numero documento",
                    "Data documento",
                    "Importo",
                    "Pagamento tracciato",
                    "Opposizione",
                    "Tipo spesa",
                    "Natura IVA",
                    "Aliquota IVA",
                    "Dispositivo",
                    "Protocollo",
                    "Stato",
                    "Creato il",
                    "Inviato il",
                    "Esito",
                    "Note",
                    "Percorso ricevuta",
                ],
            )
            if "Percorso ricevuta" in dfq.columns:
                dfq["Ricevuta"] = dfq["Percorso ricevuta"].apply(
                    lambda x: Path(x).name if (x and str(x).strip()) else "—"
                )
                df_show_q = dfq.drop(columns=["Percorso ricevuta"], errors="ignore")
            else:
                df_show_q = dfq
            # sicurezza: mostra solo righe dei pazienti consentiti
            dfq = dfq[dfq["Codice paziente"].isin(codici_ok)]
            st.dataframe(df_show_q, width="stretch", hide_index=True)
            st.caption(f"Righe mostrate: {len(dfq)}")

            # Export XML (tracciato TS) per upload portale
            df_export = dfq.copy()
            if export_only_da_inviare:
                df_export = df_export[df_export["Stato"] == "DA_INVIARE"]
            if len(df_export) > 0:
                st.markdown("---")
                colx1, colx2 = st.columns([1, 1])
                with colx1:
                    validate_xsd = st.checkbox(
                        "Valida XSD prima del download",
                        value=True,
                        key="ts_xsd_validate",
                        help="Valida l'XML contro lo schema ufficiale del kit Sistema TS (730_precompilata.xsd).",
                    )
                with colx2:
                    xsd_path = st.text_input(
                        "Percorso XSD (730_precompilata.xsd)",
                        value=str(
                            Path(Config.ANAGRAFICA_DB_PATH).parent
                            / "ts_specs"
                            / "kit730P_ver_20240214"
                            / "kit730P_ver_20240214"
                            / "ValidatoreXml"
                            / "730_precompilata.xsd"
                        ),
                        key="ts_xsd_path",
                    )

                # arricchisci con CF paziente per export
                with self.model.db.get_connection() as conn:
                    cur = conn.cursor()
                    placeholders = ",".join(["?"] * len(codici_ok))
                    cur.execute(
                        f"""
                        SELECT codice_paziente, codice_fiscale
                        FROM pazienti_anagrafica
                        WHERE codice_paziente IN ({placeholders})
                        """,
                        (*list(codici_ok),),
                    )
                    cf_map = {r[0]: r[1] for r in cur.fetchall()}
                _uid_ts = st.session_state.get("user", {}).get("user_id")
                t = self.auth.get_dati_emittente_fatturazione(_uid_ts)
                piva = (t.get("partita_iva") or "").strip()
                if not piva:
                    st.error(
                        "P.IVA emittente mancante: compilala nel profilo utente (Gestione utenti) "
                        "oppure in Config.TITOLARE_TRATTAMENTO se non usi profili per utente."
                    )
                else:
                    docs = []
                    for _, r in df_export.iterrows():
                        cod = r.get("Codice paziente")
                        cf = cf_map.get(cod)
                        numdoc = str(r.get("Numero documento") or "").strip()
                        datadoc = str(r.get("Data documento") or "").strip()
                        imp = r.get("Importo")
                        tipo = str(r.get("Tipo spesa") or "SR").strip() or "SR"
                        natura = (str(r.get("Natura IVA") or "").strip() or None)
                        aliquota = (str(r.get("Aliquota IVA") or "").strip() or None)
                        disp = int(r.get("Dispositivo") or 1)
                        tr = r.get("Pagamento tracciato")
                        opp = r.get("Opposizione")
                        try:
                            dt = date.fromisoformat(datadoc)
                        except Exception:
                            # fallback: se DB salva stringhe con timestamp, prendiamo solo YYYY-MM-DD
                            try:
                                dt = date.fromisoformat(datadoc[:10])
                            except Exception:
                                continue
                        voce = TsVoceSpesa(
                            tipo_spesa=tipo,
                            importo=Decimal(str(imp)),
                            natura_iva=natura,
                            aliquota_iva=aliquota,
                        )
                        docs.append(
                            TsDocumentoSpesa(
                                piva_erogatore=piva,
                                data_emissione=dt,
                                dispositivo=disp,
                                num_documento=numdoc,
                                data_pagamento=dt,
                                cf_cittadino=cf,
                                pagamento_tracciato=bool(tr) if tr is not None else None,
                                opposizione=bool(opp) if opp is not None else None,
                                voci=[voce],
                            )
                        )
                    if not docs:
                        st.warning("Nessun documento esportabile (dati incompleti).")
                    else:
                        xml_bytes = build_ts_precompilata_xml(docs)
                        if validate_xsd:
                            res = validate_xml_against_xsd(xml_bytes, xsd_path)
                            if not res.ok:
                                st.error("XML NON valido rispetto allo XSD del Sistema TS.")
                                with st.expander("Dettaglio errore validazione"):
                                    for e in res.errors:
                                        st.code(e)
                                st.caption("Correggi i dati (CF, P.IVA, num documento, importi, ecc.) e rigenera.")
                                # non offriamo download se la validazione fallisce
                                return
                            st.success("XML valido (XSD).")

                        st.download_button(
                            "⬇️ Export XML TS (precompilata)",
                            data=xml_bytes,
                            file_name=f"TS_precompilata_{date.today().isoformat()}.xml",
                            mime="application/xml",
                            use_container_width=True,
                            key="ts_dl_xml",
                        )

                        st.markdown("---")
                        st.caption(
                            "Puoi **caricare la ricevuta** del portale (PDF o immagine) oppure digitare protocollo/note; "
                            "il file viene salvato in archivio e collegato a tutte le righe marcate in questo blocco."
                        )
                        protocollo_bulk = st.text_input(
                            "Protocollo / testo ricevuta (opz. se carichi il file)",
                            value="",
                            key="ts_bulk_protocollo",
                            placeholder="Es. Protocollo 12345 — oppure lascia vuoto se allegato solo il file",
                        )
                        note_bulk = st.text_input(
                            "Note invio (opzionale)",
                            value="",
                            key="ts_bulk_note",
                            placeholder="Es. Caricato su portale TS alle 18:20",
                        )
                        up_bulk = st.file_uploader(
                            "Allega ricevuta portale (PDF, PNG, JPG…)",
                            type=["pdf", "png", "jpg", "jpeg", "webp"],
                            key="ts_bulk_ricevuta_file",
                            help="Opzionale: stesso allegato per tutte le righe esportate marcate INVIATO.",
                        )
                        if st.button(
                            "✅ Marca INVIATO in blocco (righe esportate)",
                            type="primary",
                            use_container_width=True,
                            key="ts_bulk_mark_inviato",
                        ):
                            ids = [int(x) for x in df_export["ID"].tolist()]
                            bulk_path = None
                            if up_bulk is not None:
                                bulk_path = self.model.save_ts_ricevuta_file_bulk(
                                    up_bulk.getvalue(),
                                    up_bulk.name or "ricevuta.pdf",
                                )
                                if not bulk_path:
                                    st.error("Salvataggio file ricevuta non riuscito.")
                                    return
                            with self.model.db.get_connection() as conn:
                                cur = conn.cursor()
                                placeholders = ",".join(["?"] * len(ids))
                                if bulk_path:
                                    cur.execute(
                                        f"""
                                        UPDATE ts_queue_spese
                                        SET stato = 'INVIATO',
                                            data_invio = CURRENT_TIMESTAMP,
                                            protocollo = COALESCE(NULLIF(?, ''), protocollo),
                                            note = CASE
                                                WHEN ? IS NULL OR ? = '' THEN note
                                                WHEN note IS NULL OR note = '' THEN ?
                                                ELSE note || ' | ' || ?
                                            END,
                                            ricevuta_file_path = ?
                                        WHERE id IN ({placeholders})
                                        """,
                                        (
                                            (protocollo_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            bulk_path,
                                            *ids,
                                        ),
                                    )
                                else:
                                    cur.execute(
                                        f"""
                                        UPDATE ts_queue_spese
                                        SET stato = 'INVIATO',
                                            data_invio = CURRENT_TIMESTAMP,
                                            protocollo = COALESCE(NULLIF(?, ''), protocollo),
                                            note = CASE
                                                WHEN ? IS NULL OR ? = '' THEN note
                                                WHEN note IS NULL OR note = '' THEN ?
                                                ELSE note || ' | ' || ?
                                            END
                                        WHERE id IN ({placeholders})
                                        """,
                                        (
                                            (protocollo_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            (note_bulk or "").strip(),
                                            *ids,
                                        ),
                                    )
                                conn.commit()
                            st.success(f"Marcati {len(ids)} record TS come INVIATO.")
                            st.rerun()
            else:
                st.info("Nessuna riga da esportare (in base ai filtri).")

            st.markdown("---")
            sel_id = st.number_input(
                "ID riga TS (per azioni)",
                min_value=0,
                value=int(dfq.iloc[0]["ID"]) if len(dfq) > 0 else 0,
                step=1,
                key="ts_queue_sel_id",
            )
            if not sel_id:
                return
            _row_sel = dfq[dfq["ID"] == int(sel_id)]
            _cod_sel = str(_row_sel.iloc[0]["Codice paziente"]).strip() if len(_row_sel) else ""
            _rcv_stored = (
                _row_sel.iloc[0]["Percorso ricevuta"] if len(_row_sel) and "Percorso ricevuta" in _row_sel.columns else None
            )
            if _rcv_stored and str(_rcv_stored).strip() and Path(str(_rcv_stored)).is_file():
                try:
                    _mime = "application/pdf" if str(_rcv_stored).lower().endswith(".pdf") else "image/png"
                    st.download_button(
                        "⬇️ Scarica ricevuta archiviata (questa riga)",
                        data=Path(str(_rcv_stored)).read_bytes(),
                        file_name=Path(str(_rcv_stored)).name,
                        mime=_mime,
                        key=f"ts_dl_ricevuta_{sel_id}",
                    )
                except OSError:
                    pass
            st.caption(
                "Per **INVIATO**: carica la ricevuta del portale (consigliato) e/o indica il protocollo; il file resta in archivio."
            )
            # Azioni stato manuali (finché non facciamo l'invio automatico al webservice TS)
            protocollo = st.text_input("Protocollo / testo (opz.)", value="", key="ts_queue_protocollo")
            note = st.text_input("Note/Esito (opz.)", value="", key="ts_queue_note")
            up_single = st.file_uploader(
                "Allega ricevuta portale (PDF o immagine) — opzionale",
                type=["pdf", "png", "jpg", "jpeg", "webp"],
                key="ts_queue_ricevuta_file",
                help="Salvato sotto la cartella dati anagrafica e collegato a questa riga TS.",
            )
            colb1, colb2, colb3 = st.columns([1, 1, 1])
            with colb1:
                if st.button("✅ Marca INVIATO", type="primary", use_container_width=True, key="ts_mark_inviato"):
                    ricevuta_path = None
                    if up_single is not None:
                        ricevuta_path = self.model.save_ts_ricevuta_file(
                            int(sel_id),
                            _cod_sel,
                            up_single.getvalue(),
                            up_single.name or "ricevuta.pdf",
                        )
                        if not ricevuta_path:
                            st.error("Salvataggio ricevuta non riuscito.")
                            return
                    self.model.mark_ts_status(
                        int(sel_id),
                        "INVIATO",
                        esito=(note or "").strip() or None,
                        protocollo=(protocollo or "").strip() or None,
                        ricevuta_file_path=ricevuta_path,
                    )
                    st.success("Marcato come INVIATO.")
                    st.rerun()
            with colb2:
                if st.button("⚠️ Marca ERRORE", use_container_width=True, key="ts_mark_err"):
                    self.model.mark_ts_status(
                        int(sel_id),
                        "ERRORE",
                        esito=(note or "").strip() or None,
                        protocollo=(protocollo or "").strip() or None,
                    )
                    st.warning("Marcato come ERRORE.")
                    st.rerun()
            with colb3:
                if st.button("↩️ Riporta a DA_INVIARE", use_container_width=True, key="ts_mark_da_inviare"):
                    self.model.mark_ts_status(
                        int(sel_id),
                        "DA_INVIARE",
                        esito=(note or "").strip() or None,
                        protocollo=(protocollo or "").strip() or None,
                    )
                    st.info("Marcato come DA_INVIARE.")
                    st.rerun()

def _esci_portale_pulisci_sessione_e_url():
    """Esci dal portale: stato sessione + query string. Senza rimuovere ?portale=&token= dall'URL,
    app_anagrafica.main() riapre il portale a ogni rerun.
    Preserva sessione operatore (login Clinica/Anagrafica) se presente prima dell'uscita."""
    pre_login = st.session_state.get("logged_in")
    pre_user = st.session_state.get("user")
    pre_token = st.session_state.get("session_token")
    for k in list(st.session_state.keys()):
        if k.startswith("portale_"):
            del st.session_state[k]
    # Ripristino esplicito: l'operatore che aveva aperto il link portale nella stessa scheda
    # deve tornare all'app Anagrafica loggato, non alla schermata login paziente/operatore.
    if pre_login:
        st.session_state.logged_in = True
        if pre_user is not None:
            st.session_state.user = pre_user
        if pre_token is not None:
            st.session_state.session_token = pre_token
    else:
        # Paziente: dopo l'uscita mostriamo una schermata dedicata (app_anagrafica) invece del login operatori
        st.session_state.portale_exit_landing = True
    qp = getattr(st, "query_params", None)
    if qp is not None:
        for key in ("portale", "token", "vista", "pin_ok", "assegnazione_id"):
            try:
                del qp[key]
            except Exception:
                pass


def _esci_portale_torna_al_pin():
    """
    Blocca la sessione portale e torna alla schermata PIN (stesso link/token).
    Non chiude l'accesso definitivo: per uscire del tutto usare «Esci» dalla schermata PIN.
    """
    keep = {"portale_paziente", "portale_codice_paziente", "portale_token"}
    for k in list(st.session_state.keys()):
        if k.startswith("portale_") and k not in keep:
            try:
                del st.session_state[k]
            except Exception:
                pass
    st.session_state.portale_pin_verificato = False
    st.session_state.portale_vista = "menu"
    qp = getattr(st, "query_params", None)
    if qp is not None:
        for key in ("pin_ok", "vista", "assegnazione_id"):
            try:
                del qp[key]
            except Exception:
                pass
    st.rerun()


def _portale_query_sync_vista(vista: str, assegnazione_id=None):
    """Allinea ?vista= (e opz. assegnazione_id) alla navigazione interna; main() del portale rilegge i param a ogni rerun."""
    qp = getattr(st, "query_params", None)
    if qp is None:
        return
    qp["vista"] = vista
    try:
        if assegnazione_id is not None:
            qp["assegnazione_id"] = str(int(assegnazione_id))
        else:
            del qp["assegnazione_id"]
    except Exception:
        try:
            del qp["assegnazione_id"]
        except Exception:
            pass


def _portale_query_sync_bacheca():
    _portale_query_sync_vista("bacheca")


def _qr_portale_as_png_bytes(url: str) -> bytes:
    """Genera immagine QR (PNG) che codifica l'URL del portale. Per invio su WhatsApp come icona."""
    if not url or not url.strip():
        return b""
    buf = io.BytesIO()
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(url.strip())
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


def _qr_codice_as_png_bytes(codice: str) -> bytes:
    """Genera immagine QR (PNG) che codifica solo il codice paziente P-XXXXXX. Per stampa etichette e Cerca Paziente in Clinica."""
    if not codice or not str(codice).strip():
        return b""
    buf = io.BytesIO()
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=10, border=4)
    qr.add_data(str(codice).strip())
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


def _url_app_clinica_base() -> str:
    """URL base dell'App Clinica: sempre porta 8501 in locale, così il pulsante 'Apri in App Clinica' apre la clinica e non l'anagrafica."""
    base = (getattr(Config, "CLINICA_APP_URL", None) or "").strip().rstrip("/") or "http://localhost:8501"
    try:
        p = urlparse(base)
        if (p.hostname or "").lower() in ("localhost", "127.0.0.1", ""):
            # Forza porta 8501 (Clinica) per evitare di aprire l'Anagrafica se è partita per prima
            port = 8501
            netloc = f"{p.hostname or 'localhost'}:{port}"
            scheme = p.scheme or "http"
            path = (p.path or "").rstrip("/") or ""
            return f"{scheme}://{netloc}{path}" if path else f"{scheme}://{netloc}"
    except Exception:
        pass
    return base if base else "http://localhost:8501"


def _url_portale_condivisibile(link_portale: str) -> str:
    """Restituisce l'URL portale con host condivisibile (localhost/127.0.0.1 → IP di rete). Formato: http://IP:8502/?portale=1&token=..."""
    if not link_portale or not link_portale.strip():
        return link_portale or ""
    try:
        p = urlparse(link_portale.strip())
        host = (p.hostname or "").lower()
        if host in ("localhost", "127.0.0.1", ""):
            netloc = f"{get_local_ip()}:{p.port}" if p.port else get_local_ip()
        else:
            netloc = p.netloc
        scheme = p.scheme or "http"
        path = (p.path or "").rstrip("/") or "/"
        query = p.query or ""
        if query:
            return f"{scheme}://{netloc}{path}?{query}" if path.endswith("/") else f"{scheme}://{netloc}{path}/?{query}"
        return f"{scheme}://{netloc}{path}"
    except Exception:
        return link_portale


def _torna_elenco_anagrafica():
    """Riporta alla lista pazienti; rimuove il parametro codice dall'URL per evitare che venga riapplicato al rerun."""
    if "dettaglio_codice_paziente" in st.session_state:
        del st.session_state.dettaglio_codice_paziente
    qp = getattr(st, "query_params", None)
    if qp is not None and "codice" in qp:
        try:
            del qp["codice"]
        except Exception:
            pass
    st.rerun()


def _logo_as_data_uri(path: str) -> str | None:
    """Legge un'immagine da file e restituisce data URI (base64) per uso in HTML."""
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as f:
            raw = f.read()
        ext = (os.path.splitext(path)[1] or "").lower()
        mime = "image/png" if ext == ".png" else "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
        b64 = base64.b64encode(raw).decode("utf-8")
        return f"data:{mime};base64,{b64}"
    except Exception:
        return None


def _cartella_consensi_firmati(codice_paziente: str) -> str:
    """Restituisce il percorso della cartella unica per i consensi firmati del paziente (creata se non esiste)."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    safe = (codice_paziente or "unknown").replace("/", "_").replace("\\", "_").strip() or "unknown"
    folder = os.path.join(root, "consensi_firmati", safe)
    os.makedirs(folder, exist_ok=True)
    return folder


def _salva_firma_su_schermo_png(codice_paziente: str, image_data) -> bool:
    """Salva l'immagine della firma su schermo (ndarray RGBA) come PNG nella cartella consensi_firmati. Restituisce True se ok."""
    if not codice_paziente or image_data is None:
        return False
    try:
        img = Image.fromarray(image_data.astype("uint8"), mode="RGBA")
        folder = _cartella_consensi_firmati(codice_paziente)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        name = f"firma_su_schermo_{ts}.png"
        path = os.path.join(folder, name)
        img.save(path, format="PNG")
        return True
    except Exception:
        return False


def _salva_documento_consenso_pdf(codice_paziente: str, pdf_bytes: bytes) -> bool:
    """Salva il PDF del documento consenso completo (autorizzazioni + firma) in consensi_firmati. Restituisce True se ok."""
    if not codice_paziente or not pdf_bytes:
        return False
    folder = _cartella_consensi_firmati(codice_paziente)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"documento_consenso_{codice_paziente}_{ts}.pdf"
    path = os.path.join(folder, name)
    try:
        with open(path, "wb") as f:
            f.write(pdf_bytes)
        return True
    except Exception:
        return False


def _landing_hero_html() -> str:
    """Landing page: testata, tre box, stile coerente."""
    _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _fonts = os.path.join(_root, "static", "fonts")
    _opificio_face = ""
    for _name in ("Opificio-Bold.woff2", "Opificio.woff2"):
        _p = os.path.join(_fonts, _name)
        if os.path.isfile(_p) and os.path.getsize(_p) < 2_000_000:
            try:
                with open(_p, "rb") as _f:
                    _b64 = base64.b64encode(_f.read()).decode("ascii")
                _opificio_face = (
                    "@font-face{font-family:'Opificio';src:url(data:font/woff2;base64,%s)format('woff2');"
                    "font-weight:700;font-display:swap;}" % _b64
                )
                break
            except Exception:
                pass

    return """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
    """ + _opificio_face + """
    /* Landing accostata allo sfondo Streamlit (gradiente navy) */
    .landing-wrap {
        font-family: 'Outfit', 'Segoe UI', Arial, sans-serif;
        width: 100% !important; max-width: 100% !important; margin: 0 !important; padding: 0 !important;
        box-sizing: border-box;
    }
    .landing-card {
        position: relative; width: 100%; box-sizing: border-box;
        background: linear-gradient(180deg, rgba(15, 23, 42, 0.95) 0%, rgba(30, 58, 95, 0.92) 100%);
        border-radius: 16px 16px 0 0; border: 1px solid rgba(201, 162, 39, 0.35); border-bottom: none;
        box-shadow: 0 2px 20px rgba(0,0,0,0.2); text-align: center; padding: 1.5rem 1.25rem 1.75rem;
    }
    .landing-badge {
        display: inline-flex; align-items: center; gap: 0.35rem;
        background: rgba(201, 162, 39, 0.25); border: 1px solid rgba(201, 162, 39, 0.5);
        color: #e2e8f0; font-size: 0.55rem; font-weight: 600; letter-spacing: 0.14em;
        text-transform: uppercase; padding: 0.4rem 0.85rem; border-radius: 999px; margin-bottom: 1.1rem;
    }
    .landing-logo-header {
        font-family: 'Opificio', 'Bebas Neue', sans-serif;
        font-size: clamp(1.85rem, 4vw, 2.35rem); font-weight: 700; letter-spacing: 0.03em;
        line-height: 1.15; margin: 0 0 0.5rem 0;
    }
    .landing-logo-header .landing-red { color: #94a3b8; }
    .landing-logo-header .landing-net { color: #ff3b4a; text-shadow: 0 0 14px rgba(255, 59, 74, 0.4); }
    .landing-logo-header .landing-reg {
        font-family: 'Outfit', sans-serif !important;
        font-size: 0.22em !important; font-weight: 400 !important;
        vertical-align: super; margin-left: 0.02em; color: #94a3b8 !important;
        position: relative; top: -0.15em; line-height: 1;
    }
    .landing-logo-header .landing-clinic {
        font-family: 'Outfit', sans-serif; font-size: 0.38em; font-weight: 500;
        letter-spacing: 0.08em; color: #cbd5e1; margin-left: 0.25rem;
    }
    .landing-underlines { display: flex; justify-content: center; gap: 0; margin: 0 auto 0.65rem; width: 180px; }
    .landing-underlines span { height: 2px; flex: 1; }
    .landing-underlines .u-red { background: #ff3b4a; border-radius: 1px 0 0 1px; }
    .landing-underlines .u-blue { background: #64748b; border-radius: 0 1px 1px 0; }
    .landing-tagline {
        font-size: 0.62rem; font-weight: 400; color: #94a3b8; margin: 0 0 1.5rem 0;
        letter-spacing: 0.2em; text-transform: uppercase; line-height: 1.4;
    }
    .landing-boxes {
        display: flex; justify-content: stretch; gap: 1rem; flex-wrap: nowrap; text-align: left; width: 100%;
    }
    .landing-box {
        flex: 1 1 0; min-width: 0; background: rgba(30, 58, 95, 0.5); border: 1px solid rgba(201, 162, 39, 0.3);
        border-radius: 12px; padding: 1.15rem 0.9rem; box-shadow: 0 2px 10px rgba(0,0,0,0.15);
    }
    .landing-box .ic { font-size: 1.4rem; display: block; margin-bottom: 0.5rem; text-align: center; }
    .landing-box .ttl {
        font-size: 0.82rem; font-weight: 700; color: #f1f5f9; text-align: center; margin: 0 0 0.5rem 0;
    }
    .landing-box .desc {
        font-size: 0.72rem; font-weight: 400; color: #cbd5e1; line-height: 1.45; margin: 0; text-align: left;
    }
    .landing-footer {
        font-size: 0.55rem; color: #94a3b8; text-align: center; padding: 0.5rem 0.75rem 0.65rem;
        background: linear-gradient(180deg, rgba(30, 58, 95, 0.9) 0%, rgba(15, 23, 42, 0.95) 100%);
        margin: 0 0 0.5rem 0 !important; width: 100%; max-width: 100%; box-sizing: border-box;
        border-radius: 0 0 16px 16px; border: 1px solid rgba(201, 162, 39, 0.35); border-top: 1px solid rgba(201, 162, 39, 0.2);
        box-shadow: 0 4px 16px rgba(0,0,0,0.15);
    }
    .landing-footer .landing-env {
        display: block; font-size: 0.48rem; font-weight: 400; letter-spacing: 0.06em;
        color: #64748b; text-transform: uppercase; margin-bottom: 0.3rem;
    }
    .landing-footer-line { font-size: 0.55rem; color: #94a3b8; }
    .landing-footer-line .landing-badge { display: inline; margin-bottom: 0; }
    .landing-footer-line .landing-footer-sep { margin: 0 0.4rem; color: #64748b; }
    form[data-testid="stForm"] {
        border-radius: 0 !important; border: 1px solid rgba(201, 162, 39, 0.35) !important; border-top: 1px solid rgba(201, 162, 39, 0.2) !important;
        border-bottom: none !important; background: rgba(30, 58, 95, 0.6) !important;
        margin: -1px 0 0 0 !important; width: 100% !important; max-width: 100% !important; box-sizing: border-box !important;
        padding: 1rem 1.5rem 1.15rem !important; box-shadow: none !important;
    }
    form[data-testid="stForm"] label, form[data-testid="stForm"] .stMarkdown p { color: #e2e8f0 !important; font-size: 0.85rem !important; }
    @media (max-width: 780px) {
        .landing-boxes { flex-wrap: wrap; }
        .landing-box { flex: 1 1 100%; }
    }
</style>
<div class="landing-wrap">
<div class="landing-card">
    <div class="landing-logo-header">
        <span class="landing-red">a</span><span class="landing-net">NET</span><span class="landing-red">omy</span><span class="landing-reg">®</span>
        <span class="landing-clinic">Clinic AI</span>
    </div>
    <div class="landing-underlines"><span class="u-red"></span><span class="u-blue"></span></div>
    <p class="landing-tagline">Clinical Intelligence System for Scientific Research</p>
    <div class="landing-boxes">
        <div class="landing-box">
            <span class="ic">🛡️</span>
            <div class="ttl">De-identificazione nativa</div>
            <p class="desc">Anonimizzazione dei dati sanitari su infrastruttura UE (Francia), conforme agli standard GDPR per la ricerca medica indipendente.</p>
        </div>
        <div class="landing-box">
            <span class="ic">🧠</span>
            <div class="ttl">Metodologia WHO</div>
            <p class="desc">Analisi clinica assistita per la codifica ICD-11 e ICF, per una documentazione scientifica standardizzata.</p>
        </div>
        <div class="landing-box">
            <span class="ic">🔬</span>
            <div class="ttl">Validazione scientifica</div>
            <p class="desc">Studio della complessità clinica in collaborazione con partner clinici di eccellenza.</p>
        </div>
    </div>
</div>
</div>
"""


class PaginaLoginAnagrafica:
    """Pagina di login Anagrafica: landing in alto + form accesso, tema Navy/Oro."""

    def __init__(self, auth):
        self.auth = auth

    def mostra(self):
        from ui.login_gate_redirect import maybe_redirect_to_single_login_page

        if maybe_redirect_to_single_login_page(anagrafica=True):
            return
        # Landing page di accesso (parte superiore): logo aNETomy®, tagline, tre feature
        st.markdown(_landing_hero_html(), unsafe_allow_html=True)

        st.markdown("""
        <style>
        section.main .block-container {
            background: transparent !important;
            padding: 1rem 1rem 1.25rem !important; max-width: 960px !important;
        }
        /* Landing + form stessa larghezza utile */
        section.main .block-container [data-testid="stMarkdownContainer"] { width: 100% !important; max-width: 100% !important; }
        form[data-testid="stForm"] button[kind="primary"] {
            background: linear-gradient(135deg, #b8860b 0%, #996f09 100%) !important;
            border-color: #c9a227 !important; color: #fff !important;
        }
        form[data-testid="stForm"] button[kind="primary"]:hover {
            background: #996f09 !important; border-color: #b8860b !important;
        }
        </style>
        """, unsafe_allow_html=True)
        with st.form("login_anagrafica"):
            st.markdown("""
            <style>
            input[type="text"][data-testid*="textInput"]:first-of-type { autocomplete: username !important; }
            input[type="password"] { autocomplete: current-password !important; }
            </style>
            """, unsafe_allow_html=True)
            _logo = UIComponents._load_logo_anetomy()
            if _logo and os.path.isfile(_logo):
                st.image(_logo, width=100)
            username = st.text_input("Username", placeholder="Inserisci il tuo username", key="login_username_anag")
            password = st.text_input("Password", type="password", placeholder="Inserisci la tua password", key="login_password_anag")
            col1, col2 = st.columns([1, 1])
            with col1:
                login_button = st.form_submit_button("🚪 Accedi", type="primary", width='stretch')
            with col2:
                reset_button = st.form_submit_button("🔄 Reset", type="secondary", width='stretch')
            if login_button:
                if username and password:
                    user_data = self.auth.login_user(username, password, app_type="anagrafica")
                    if user_data:
                        app_access = user_data.get("app_access", "clinica")
                        acc = (app_access or "clinica").strip().lower()
                        if acc not in ("anagrafica", "entrambe", "clinica"):
                            st.error("Accesso negato: profilo app non valido. Contatta l'amministratore.")
                        else:
                            st.session_state.logged_in = True
                            st.session_state.user = {
                                "user_id": user_data["user_id"],
                                "username": user_data["username"],
                                "ruolo": user_data["ruolo"],
                                "tipo_supervisore": user_data.get("tipo_supervisore"),
                                "app_access": user_data.get("app_access", "clinica"),
                                "product_tier": user_data.get("product_tier"),
                                "piano_abbonamento": user_data.get("piano_abbonamento"),
                            }
                            st.session_state.session_token = user_data["session_token"]
                            st.success("Accesso effettuato.")
                            st.rerun()
                    else:
                        st.error(
                            "Credenziali non valide, oppure questo account non può usare "
                            "l’App Anagrafica (gli amministratori di piattaforma usano solo l’App Clinica)."
                        )
                else:
                    st.error("Inserisci username e password.")
            if reset_button:
                st.rerun()

        _year = date.today().year
        st.markdown(f"""
        <div class="landing-footer">
            <div class="landing-footer-line">
                aNETomy® Clinic AI
                <span class="landing-footer-sep">·</span>
                Created by aNETomy® {_year}
            </div>
        </div>
        """, unsafe_allow_html=True)


class PaginaHomeAnagrafica:
    """Home dopo il login: hub operativo + note sulle modalità di gestione."""

    def mostra(self):
        from ui.home_anagrafica import render_home_anagrafica

        render_home_anagrafica(totale_pazienti=anagrafica_totale_pazienti_utente())


class PaginaElencoPazientiAnagrafica:
    def __init__(self, anagrafica_model):
        self.model = anagrafica_model

    def mostra(self):
        _n_elenco = anagrafica_totale_pazienti_utente()
        st.markdown(f"""
        <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px; border-left: 4px solid #c9a227;
                    margin-bottom: 20px; border: 1px solid rgba(201, 162, 39, 0.3);">
            <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">👥 Elenco pazienti</h2>
            <p style="color: #e2e8f0; margin: 4px 0 0 0; font-size: 0.9rem;">
                <strong style="color: #fef08a;">Totale: {_n_elenco}</strong> — schede anagrafiche a cui hai accesso
                (referente o autorizzato; estensioni per ruolo come in App Clinica).
            </p>
        </div>
        """, unsafe_allow_html=True)
        _flash_ok = st.session_state.pop("anagrafica_flash_ok", None)
        if _flash_ok:
            st.success(_flash_ok)
        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
        if not codici_ok:
            st.info(
                "Nessun codice P- risulta accessibile con le **stesse regole dell'App Clinica** "
                "(referente, operatore autorizzato, e in Fase 1 anche i pazienti sandbox condivisi se previsti)."
            )
            return
        
        # Recupera termine di ricerca dalla sidebar
        search_term = st.session_state.get("anagrafica_search_term", "").strip().upper()
        
        try:
            with self.model.db.get_connection() as conn:
                cur = conn.cursor()
                placeholders = ",".join(["?"] * len(codici_ok))
                
                # Query base
                query = f"""
                    SELECT codice_paziente, nome, cognome, telefono, email
                    FROM pazienti_anagrafica
                    WHERE data_eliminazione IS NULL AND codice_paziente IN ({placeholders})
                """
                params = list(codici_ok)
                
                # Aggiungi filtro di ricerca se presente
                if search_term:
                    query += """ AND (
                        UPPER(codice_paziente) LIKE ? OR
                        UPPER(COALESCE(nome, '')) LIKE ? OR
                        UPPER(COALESCE(cognome, '')) LIKE ? OR
                        UPPER(COALESCE(telefono, '')) LIKE ? OR
                        UPPER(COALESCE(email, '')) LIKE ?
                    )"""
                    search_pattern = f"%{search_term}%"
                    params.extend([search_pattern] * 5)
                
                query += " ORDER BY cognome, nome"
                
                cur.execute(query, params)
                rows = cur.fetchall()
        except Exception as e:
            st.error(f"Errore caricamento elenco: {e}")
            return
        
        if not rows:
            if search_term:
                st.info(f"Nessun paziente trovato per la ricerca '{search_term}'. Prova con altri termini.")
                # Codice tipo P-XXXXXX ma ancora senza riga in pazienti_anagrafica: l'elenco non può mostrarlo
                import re
                if re.match(r"^P-[A-Z0-9]{6}$", search_term):
                    st.warning(
                        f"**{search_term}** risulta tra i codici a cui hai accesso in Clinica, ma **non ha ancora una scheda salvata in Anagrafica**. "
                        "Questa pagina elenca solo anagrafiche già create. Usa **Nuovo paziente** con lo stesso codice per registrarla."
                    )
                    if st.button(
                        "➕ Apri «Nuovo paziente» con questo codice",
                        key=f"elenco_goto_nuovo_{search_term}",
                        type="primary",
                        width="stretch",
                    ):
                        st.session_state["codice_from_url"] = search_term
                        st.session_state["pagina_anagrafica"] = "➕ Nuovo paziente"
                        st.rerun()
            else:
                st.info("Nessuna anagrafica per i pazienti a cui hai accesso.")
            return
        
        # Con ricerca attiva: elenco diretto (evita che resti selezionata un'altra lettera dell'indice
        # e l'elenco risulti vuoto pur avendo match nella query).
        if search_term:
            st.success(f"🔍 Trovati {len(rows)} paziente/i per '{search_term}'")
            st.caption("Clicca **Apri scheda** per aprire l'anagrafica del paziente.")
            st.markdown("---")
            for row in rows:
                codice, nome, cognome, tel, email = row
                label = f"{cognome or ''} {nome or ''} ({codice})".strip() or codice
                tel_str = (tel or "").strip() or "—"
                email_str = (email or "").strip() or "—"
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.markdown(f"""
                    <div style="background: rgba(30, 58, 95, 0.5); padding: 14px 18px; border-radius: 10px; border: 1px solid rgba(201, 162, 39, 0.3);
                                margin-bottom: 10px; border-left: 3px solid #c9a227;">
                        <div style="color: #ffffff; font-weight: 600; font-size: 1rem;">{label}</div>
                        <div style="color: #e2e8f0; font-size: 0.82rem;">Tel: {tel_str} · Email: {email_str}</div>
                    </div>
                    """, unsafe_allow_html=True)
                with c2:
                    if st.button("Apri scheda", key=f"btn_search_{codice}", type="primary", width='stretch'):
                        st.session_state.dettaglio_codice_paziente = codice
                        st.rerun()
            return
        
        # Raggruppa per lettera iniziale del cognome (A–Z, senza cognome in "—")
        from collections import defaultdict
        per_lettera = defaultdict(list)
        for row in rows:
            codice, nome, cognome, tel, email = row
            cognome_str = (cognome or "").strip()
            if cognome_str:
                lettera = cognome_str[0].upper()
                if not lettera.isalpha():
                    lettera = "—"
            else:
                lettera = "—"
            per_lettera[lettera].append(row)
        
        # Elenco completo lettere: sempre A–Z + Altri (27 mattonelle)
        lettere_complete = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["—"]
        
        # Lettera selezionata (click su mattonella): valida se in A–Z o "—"
        lettera_selezionata = st.session_state.get("anagrafica_lettera_selezionata")
        if lettera_selezionata is not None and lettera_selezionata not in lettere_complete:
            lettera_selezionata = None
            if "anagrafica_lettera_selezionata" in st.session_state:
                del st.session_state["anagrafica_lettera_selezionata"]
        
        if lettera_selezionata is not None:
            # Vista elenco: solo i pazienti della lettera scelta (anche se 0)
            titolo_lettera = "Altri (senza cognome)" if lettera_selezionata == "—" else lettera_selezionata
            if st.button("← Torna all'indice lettere", key="torna_indice_lettere", type="secondary"):
                if "anagrafica_lettera_selezionata" in st.session_state:
                    del st.session_state["anagrafica_lettera_selezionata"]
                st.rerun()
            st.markdown(f"""
            <div style="background: rgba(201, 162, 39, 0.2); padding: 10px 16px; border-radius: 8px; margin: 12px 0 12px 0;
                        border-left: 4px solid #c9a227; border: 1px solid rgba(201, 162, 39, 0.4);">
                <span style="color: #ffffff; font-weight: 700; font-size: 1.15rem;">Lettere — {titolo_lettera}</span>
            </div>
            """, unsafe_allow_html=True)
            righe_lettera = per_lettera.get(lettera_selezionata, [])
            if not righe_lettera:
                st.info("Nessun paziente con cognome che inizia per questa lettera.")
            for row in righe_lettera:
                codice, nome, cognome, tel, email = row
                label = f"{cognome or ''} {nome or ''} ({codice})".strip() or codice
                tel_str = (tel or "").strip() or "—"
                email_str = (email or "").strip() or "—"
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.markdown(f"""
                    <div style="background: rgba(30, 58, 95, 0.5); padding: 14px 18px; border-radius: 10px; border: 1px solid rgba(201, 162, 39, 0.3);
                                margin-bottom: 10px; border-left: 3px solid #c9a227;">
                        <div style="color: #ffffff; font-weight: 600; font-size: 1rem;">{label}</div>
                        <div style="color: #e2e8f0; font-size: 0.82rem;">Tel: {tel_str} · Email: {email_str}</div>
                    </div>
                    """, unsafe_allow_html=True)
                with c2:
                    if st.button("Apri scheda", key=f"btn_{codice}", type="primary", width='stretch'):
                        st.session_state.dettaglio_codice_paziente = codice
                        st.rerun()
        else:
            # Vista mattonelle: griglia quadrata con tutte le lettere A–Z + Altri
            st.markdown("""
            <p style="color: #e2e8f0; font-size: 0.95rem; margin-bottom: 16px;">Seleziona una lettera per vedere l'elenco dei cognomi.</p>
            <style>
            /* Mattonelle quadrate: solo dentro l'expander Indice alfabetico */
            [data-testid="stExpander"] div[data-testid="column"] button[kind="primary"] {
                aspect-ratio: 1 / 1 !important; max-width: 70px !important; width: 100% !important;
                margin-left: auto !important; margin-right: auto !important; display: flex !important;
                align-items: center !important; justify-content: center !important;
                font-size: 1.05rem !important; font-weight: 700 !important;
            }
            </style>
            """, unsafe_allow_html=True)
            with st.expander("🔤 Indice alfabetico", expanded=True):
                n_cols = 9
                for row_start in range(0, len(lettere_complete), n_cols):
                    row_lettere = lettere_complete[row_start:row_start + n_cols]
                    cols = st.columns(n_cols)
                    for j, lettera in enumerate(row_lettere):
                        count = len(per_lettera.get(lettera, []))
                        label_tile = "Altri" if lettera == "—" else lettera
                        with cols[j]:
                            if st.button(
                                f"{label_tile}\n({count})",
                                key=f"btn_lettera_{lettera}",
                                width='stretch',
                                type="primary",
                            ):
                                st.session_state["anagrafica_lettera_selezionata"] = lettera
                                st.rerun()
                    if row_start + n_cols < len(lettere_complete):
                        st.markdown("<div style='margin-bottom: 10px;'></div>", unsafe_allow_html=True)


class PaginaNuovoPazienteAnagrafica:
    def __init__(self, anagrafica_model, bridge, auth, paziente_model_clinica=None):
        self.model = anagrafica_model
        self.bridge = bridge
        self.auth = auth
        self.paziente_model_clinica = paziente_model_clinica

    def mostra(self):
        st.markdown("""
        <div style="background: rgba(30, 58, 95, 0.6); padding: 16px 20px; border-radius: 12px; border-left: 4px solid #c9a227;
                    margin-bottom: 20px; border: 1px solid rgba(201, 162, 39, 0.3);">
            <h2 style="color: #ffffff; margin: 0; font-size: 1.4rem;">➕ Nuovo paziente anagrafico</h2>
            <p style="color: #e2e8f0; margin: 4px 0 0 0; font-size: 0.9rem;">
                Genera un nuovo codice (P-XXXXXX) oppure inserisci un codice <strong>già creato in App Clinica</strong>
                per aprire il salvataggio della scheda anagrafica sullo stesso codice (solo se sei referente o autorizzato in Clinica).
                In <strong>Fase 2</strong> scegli sotto se è un partecipante reale o un caso di esercitazione.
            </p>
        </div>
        """, unsafe_allow_html=True)
        user_id = st.session_state.get("user", {}).get("user_id")
        user_fase = self.auth.get_user_fase_progetto(user_id) if user_id else "Fase 1"
        # Pre-compilazione: da link (App Clinica → ?codice=P-XXX) o da "Genera nuovo codice"
        default_codice = st.session_state.pop("codice_from_url", None) or st.session_state.get("nuovo_codice_anagrafica") or ""
        if st.button("🆔 Genera nuovo codice", key="btn_genera_codice_anag", help="Genera un codice P-XXXXXX univoco per una nuova identità"):
            gen = GeneratoreCodiciPaziente()
            nuovo = gen.genera_codice_semplice()
            st.session_state["nuovo_codice_anagrafica"] = nuovo
            st.session_state["codice_generato_in_anagrafica"] = True
            st.rerun()
        render_lettore_barcode_tessera(key_prefix="nuovo_paz_ts", session_key_cf="nuovo_paz_cf")
        with st.form("nuovo_anagrafica"):
            codice = st.text_input("Codice paziente (es. P-FD622F)*", value=default_codice).strip().upper()
            nome = st.text_input("Nome", key="nuovo_paz_nome")
            cognome = st.text_input("Cognome", key="nuovo_paz_cognome")
            nickname = st.text_input(
                "Nickname / soprannome (opzionale)",
                key="nuovo_paz_nickname",
                help="Opzionale. Salvato in anagrafica; non mostrato sulla scheda paziente.",
            )
            codice_fiscale = st.text_input("Codice fiscale", key="nuovo_paz_cf")
            telefono = st.text_input("Telefono")
            email = st.text_input("Email")
            indirizzo = st.text_area("Indirizzo")
            data_nascita = st.text_input("Data nascita (YYYY-MM-DD oppure GG/MM/AAAA)", key="nuovo_paz_data_nascita")

            dati_sintetici_flag = True
            if user_fase == "Fase 2":
                st.markdown("**Tipo di registrazione**")
                tipo_reg = st.radio(
                    "Tipo di registrazione",
                    [
                        "Partecipante reale (studio — consenso richiesto in Clinica)",
                        "Dati inventati (esercitazione — senza consenso)",
                    ],
                    key="nuovo_anag_tipo_dato_f2",
                    label_visibility="collapsed",
                    help="Il flag viene salvato anche in App Clinica sul codice P-.",
                )
                dati_sintetici_flag = not tipo_reg.startswith("Partecipante reale")
                if dati_sintetici_flag:
                    st.caption(
                        "Esercitazione: il paziente sarà marcato come dati sintetici in Clinica "
                        "e non conterà tra i partecipanti reali dello studio."
                    )
                else:
                    st.caption(
                        "Partecipante reale: in App Clinica dovrai confermare il consenso informato "
                        "quando completi i dati clinici."
                    )
            else:
                st.caption(
                    "Account in **Fase 1**: la registrazione è in modalità esercitazione "
                    "(dati trattati come sintetici)."
                )

            if st.form_submit_button("Salva"):
                if not codice:
                    st.error("Codice paziente obbligatorio.")
                    return
                if data_nascita:
                    parsed = DateUtils.parse_date(data_nascita)
                    if not parsed:
                        st.error("Data di nascita non valida. Usa `YYYY-MM-DD` oppure `GG/MM/AAAA`.")
                        return
                    # Normalizza sempre a YYYY-MM-DD per il DB
                    data_nascita = parsed.strftime("%Y-%m-%d")
                if self.model.get_paziente_by_codice(codice):
                    st.error(f"Anagrafica già presente per {codice}.")
                    return
                # Flusso "nuova identità": codice generato qui → crea prima in clinica (solo id), poi anagrafica
                is_nuova_identita = (
                    st.session_state.get("codice_generato_in_anagrafica") and
                    codice == st.session_state.get("nuovo_codice_anagrafica")
                )
                if is_nuova_identita:
                    ok_clinica, msg_clinica = self.bridge.crea_solo_codice_in_clinica(
                        codice,
                        user_id,
                        fase_progetto=user_fase or "Fase 1",
                        dati_sintetici=dati_sintetici_flag,
                    )
                    if not ok_clinica:
                        st.error(f"Clinica: {msg_clinica}")
                        return
                    ok, err_msg = self.model.crea_paziente_anagrafico(
                        codice,
                        {
                            "nome": nome or None,
                            "cognome": cognome or None,
                            "nickname": (nickname or "").strip() or None,
                            "codice_fiscale": codice_fiscale or None,
                            "telefono": telefono or None,
                            "email": email or None,
                            "indirizzo_completo": indirizzo or None,
                            "data_nascita": data_nascita or None,
                        },
                        user_id,
                    )
                    if ok:
                        for k in (
                            "nuovo_codice_anagrafica",
                            "codice_generato_in_anagrafica",
                            "nuovo_paz_cf",
                            "nuovo_paz_nome",
                            "nuovo_paz_cognome",
                            "nuovo_paz_nickname",
                            "nuovo_paz_data_nascita",
                        ):
                            if k in st.session_state:
                                del st.session_state[k]
                        st.session_state["dettaglio_codice_paziente"] = codice
                        st.success("Identità creata. Apertura scheda paziente (QR disponibile in Dettaglio).")
                        st.rerun()
                    else:
                        _em = err_msg or "Operazione non riuscita."
                        if any(
                            s in _em
                            for s in ("imprevisto", "supporto", "salvataggio su database")
                        ):
                            st.error(_em)
                        else:
                            st.warning(_em)
                else:
                    # Flusso da Clinica: codice già presente (es. Fase 1) — verifica diritti come in App Anagrafica
                    uid = user_id
                    _u = st.session_state.get("user") or {}
                    role = _u.get("ruolo")
                    role_l = (role or "").strip().lower()
                    ts = _u.get("tipo_supervisore")
                    ts_n = (str(ts).strip() if ts is not None else None) or None
                    if self.paziente_model_clinica is not None:
                        if not ha_accesso_app_anagrafica_per_codice(
                            self.paziente_model_clinica, uid, role_l, ts_n, codice
                        ):
                            st.error(
                                "Non hai accesso a questo paziente in App Clinica (solo referente o autorizzato), "
                                "oppure l'account non può gestire questo codice in Anagrafica."
                            )
                            return
                    else:
                        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
                        if codice not in codici_ok:
                            st.error("Non hai accesso a questo paziente in App Clinica (solo referente o autorizzato).")
                            return
                    if not self.bridge.verifica_codice_paziente_clinica(codice):
                        st.error(f"Codice {codice} non presente in App Clinica.")
                        return
                    if (
                        user_fase == "Fase 2"
                        and self.bridge.paziente_fase2_reale_in_clinica(codice)
                        and not self.bridge.ha_consenso_valido_in_clinica(codice)
                    ):
                        st.error(
                            "Per questo partecipante (Fase 2, dati reali) è obbligatorio registrare in App Clinica "
                            "il consenso **dati sanitari** prima di creare l'anagrafica. I pazienti ancora in Fase 1 "
                            "in scheda clinica possono essere collegati senza quel passaggio."
                        )
                        return
                    ok, err_msg = self.model.crea_paziente_anagrafico(
                        codice,
                        {
                            "nome": nome or None,
                            "cognome": cognome or None,
                            "nickname": (nickname or "").strip() or None,
                            "codice_fiscale": codice_fiscale or None,
                            "telefono": telefono or None,
                            "email": email or None,
                            "indirizzo_completo": indirizzo or None,
                            "data_nascita": data_nascita or None,
                        },
                        user_id,
                    )
                    if ok:
                        for k in (
                            "nuovo_paz_cf",
                            "nuovo_paz_nome",
                            "nuovo_paz_cognome",
                            "nuovo_paz_nickname",
                            "nuovo_paz_data_nascita",
                        ):
                            if k in st.session_state:
                                del st.session_state[k]
                        st.success("Paziente anagrafico creato.")
                        st.rerun()
                    else:
                        _em = err_msg or "Operazione non riuscita."
                        if any(
                            s in _em
                            for s in ("imprevisto", "supporto", "salvataggio su database")
                        ):
                            st.error(_em)
                        else:
                            st.warning(_em)


# Etichette italiane per i campi anagrafici (dettaglio paziente)
_LABELS_ANAGRAFICA = {
    "codice_paziente": "Codice paziente",
    "nome": "Nome",
    "cognome": "Cognome",
    "codice_fiscale": "Codice fiscale",
    "partita_iva": "Partita IVA",
    "data_nascita": "Data di nascita",
    "luogo_nascita": "Luogo di nascita",
    "citta_residenza": "Città",
    "indirizzo_completo": "Indirizzo",
    "cap": "CAP",
    "provincia": "Provincia",
    "telefono": "Telefono",
    "telefono_alternativo": "Telefono alternativo",
    "email": "Email",
    "pec": "PEC",
    "data_registrazione": "Data registrazione",
    "data_ultimo_aggiornamento": "Ultimo aggiornamento",
    "note_anagrafiche": "Note",
    "modalita_fatturazione": "Modalità fatturazione",
    "codice_assicurazione": "Codice assicurazione",
}


def _campo(p: dict, chiave: str, etichetta: str, key_prefix: str = "", disabled: bool = True) -> str:
    """Mostra un singolo campo anagrafico con etichetta. Se disabled=False restituisce il valore (per form modifica); in modifica il campo è sempre mostrato anche se vuoto."""
    val = p.get(chiave)
    if val is None:
        val = ""
    if isinstance(val, str):
        val = val.strip()
    else:
        val = str(val).strip() if val else ""
    if disabled and not val:
        return ""
    if not val:
        val = ""
    k = f"anag_{key_prefix}_{chiave}" if key_prefix else f"anag_{chiave}"
    out = st.text_input(etichetta, value=val, key=k, disabled=disabled, label_visibility="visible")
    return (out or "").strip() if not disabled else ""


class PaginaDettaglioPazienteAnagrafica:
    def __init__(self, anagrafica_model, bridge, codice_paziente, paziente_model_clinica=None):
        self.model = anagrafica_model
        self.bridge = bridge
        self.codice = codice_paziente
        self.paziente_model = paziente_model_clinica  # PazienteModel(db_clinica) per token/QR/PIN portale

    def _render_tab_anagrafica(self, p):
        """Tab Anagrafica: dati identificativi e residenza; modalità visualizzazione o modifica."""
        pref = self.codice
        in_edit = st.session_state.get("anagrafica_edit_codice") == self.codice

        # CSS tab anagrafica: testi bianchi su sfondo scuro (ereditato da tema globale)
        st.markdown("""
        <style>
        section.main [data-testid="stTextInput"] input,
        section.main [data-testid="stTextArea"] textarea,
        section.main input[type="text"], section.main textarea {
            color: #ffffff !important; -webkit-text-fill-color: #ffffff !important; opacity: 1 !important;
        }
        section.main [data-testid="stVerticalBlock"] label { color: #ffffff !important; font-weight: 600 !important; }
        </style>
        """, unsafe_allow_html=True)

        if not in_edit:
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Identità**")
                _campo(p, "cognome", "Cognome", pref)
                _campo(p, "nome", "Nome", pref)
                _campo(p, "codice_fiscale", "Codice fiscale", pref)
                _campo(p, "partita_iva", "Partita IVA", pref)
                _campo(p, "data_nascita", "Data di nascita", pref)
                _campo(p, "luogo_nascita", "Luogo di nascita", pref)
            with col2:
                st.markdown("**Residenza e contatti**")
                _campo(p, "indirizzo_completo", "Indirizzo", pref)
                _campo(p, "cap", "CAP", pref)
                _campo(p, "citta_residenza", "Città", pref)
                _campo(p, "provincia", "Provincia", pref)
                _campo(p, "telefono", "Telefono", pref)
                _campo(p, "telefono_alternativo", "Telefono alternativo", pref)
                _campo(p, "email", "Email", pref)
                _campo(p, "pec", "PEC", pref)
            note = (p.get("note_anagrafiche") or "").strip()
            if note:
                st.markdown("**Note**")
                st.text_area("", value=note, key=f"note_anag_{pref}", disabled=True, label_visibility="collapsed", height=80)
            _campo(p, "modalita_fatturazione", "Modalità fatturazione", pref)
            _campo(p, "codice_assicurazione", "Codice assicurazione", pref)
            st.markdown("---")
            if st.button("✏️ Modifica dati", key=f"btn_edit_anag_{pref}", type="secondary"):
                st.session_state["anagrafica_edit_codice"] = self.codice
                st.rerun()
        else:
            # Form modifica: tutti i campi editabili
            with st.form(f"form_modifica_anag_{pref}"):
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("**Identità**")
                    cognome = _campo(p, "cognome", "Cognome", f"{pref}_edit", disabled=False)
                    nome = _campo(p, "nome", "Nome", f"{pref}_edit", disabled=False)
                    codice_fiscale = _campo(p, "codice_fiscale", "Codice fiscale", f"{pref}_edit", disabled=False)
                    partita_iva = _campo(p, "partita_iva", "Partita IVA", f"{pref}_edit", disabled=False)
                    data_nascita = _campo(p, "data_nascita", "Data di nascita", f"{pref}_edit", disabled=False)
                    luogo_nascita = _campo(p, "luogo_nascita", "Luogo di nascita", f"{pref}_edit", disabled=False)
                with col2:
                    st.markdown("**Residenza e contatti**")
                    indirizzo = _campo(p, "indirizzo_completo", "Indirizzo", f"{pref}_edit", disabled=False)
                    cap = _campo(p, "cap", "CAP", f"{pref}_edit", disabled=False)
                    citta = _campo(p, "citta_residenza", "Città", f"{pref}_edit", disabled=False)
                    provincia = _campo(p, "provincia", "Provincia", f"{pref}_edit", disabled=False)
                    telefono = _campo(p, "telefono", "Telefono", f"{pref}_edit", disabled=False)
                    telefono_alt = _campo(p, "telefono_alternativo", "Telefono alternativo", f"{pref}_edit", disabled=False)
                    email = _campo(p, "email", "Email", f"{pref}_edit", disabled=False)
                    pec = _campo(p, "pec", "PEC", f"{pref}_edit", disabled=False)
                note_edit = st.text_area("Note", value=(p.get("note_anagrafiche") or "").strip(), key=f"note_edit_{pref}", height=80)
                mod_fatt = _campo(p, "modalita_fatturazione", "Modalità fatturazione", f"{pref}_edit", disabled=False)
                cod_ass = _campo(p, "codice_assicurazione", "Codice assicurazione", f"{pref}_edit", disabled=False)
                col_btn1, col_btn2, _ = st.columns([1, 1, 2])
                with col_btn1:
                    salva = st.form_submit_button("Salva modifiche")
                with col_btn2:
                    annulla = st.form_submit_button("Annulla")
            if salva:
                dati = {
                    "cognome": cognome or None,
                    "nome": nome or None,
                    "codice_fiscale": codice_fiscale or None,
                    "partita_iva": partita_iva or None,
                    "data_nascita": data_nascita or None,
                    "luogo_nascita": luogo_nascita or None,
                    "indirizzo_completo": indirizzo or None,
                    "cap": cap or None,
                    "citta_residenza": citta or None,
                    "provincia": provincia or None,
                    "telefono": telefono or None,
                    "telefono_alternativo": telefono_alt or None,
                    "email": email or None,
                    "pec": pec or None,
                    "note_anagrafiche": (note_edit or "").strip() or None,
                    "modalita_fatturazione": mod_fatt or None,
                    "codice_assicurazione": cod_ass or None,
                }
                user_id = st.session_state.get("user", {}).get("user_id")
                if self.model.aggiorna_paziente_anagrafico(self.codice, dati, user_id=user_id):
                    if "anagrafica_edit_codice" in st.session_state:
                        del st.session_state["anagrafica_edit_codice"]
                    st.success("Dati anagrafici aggiornati.")
                    st.rerun()
                else:
                    st.error("Errore durante l'aggiornamento.")
            if annulla:
                if "anagrafica_edit_codice" in st.session_state:
                    del st.session_state["anagrafica_edit_codice"]
                st.rerun()

        st.markdown("---")
        url_clinica = f"{_url_app_clinica_base()}?paziente={quote(str(self.codice), safe='')}"
        url_clinica = append_session_query_param(url_clinica, st.session_state.get("session_token"))
        link_button_compat(
            "Apri in App Clinica",
            url_clinica,
            type="primary",
            width="content",
            open_in_new_tab=False,
        )
        st.caption(
            "Si apre l'App Clinica con questo paziente. "
            "Se sei già connesso qui, la sessione viene riusata; altrimenti richiesto login."
        )

        with st.expander("🗑️ Annulla registrazione (solo codice in Clinica)", expanded=False):
            st.caption(
                "Consentito **solo** se in App Clinica esiste **solo il codice** (riga minima nella tabella pazienti) "
                "e **nessun altro dato** collegato a quel codice (niente colloqui, consensi, portale, strumenti, ecc.). "
                "Appena risulta un qualsiasi altro record in Clinica, l’eliminazione va fatta **dall’App Clinica** "
                "(referente / eliminazione completa)."
            )
            if not self.bridge:
                st.warning("Collegamento con App Clinica non disponibile: impossibile verificare.")
            else:
                consentito, msg_gate = self.bridge.puo_rimuovere_solo_anagrafica(self.codice)
                if not consentito:
                    st.info(msg_gate)
                else:
                    st.warning("L’anagrafica verrà **rimossa** (soft delete). Operazione riservata a correzione errori.")
                    if self.bridge.verifica_codice_paziente_clinica(self.codice):
                        st.caption(
                            "In Clinica c’è solo la riga del codice (nessun altro dato collegato): verrà rimossa "
                            "insieme all’anagrafica."
                        )
                    _cf = f"anag_annulla_conf_{self.codice}"
                    _mf = f"anag_annulla_motivo_{self.codice}"
                    conf_txt = st.text_input(
                        "Conferma digitando il codice paziente",
                        key=_cf,
                        placeholder=self.codice,
                    )
                    motivo_txt = st.text_input("Motivo (opzionale)", key=_mf)
                    if st.button(
                        "Annulla registrazione",
                        key=f"anag_btn_elimina_{self.codice}",
                        type="primary",
                    ):
                        if (conf_txt or "").strip().upper() != self.codice.strip().upper():
                            st.error("Digita esattamente il codice paziente per confermare.")
                        else:
                            uid = (st.session_state.get("user") or {}).get("user_id")
                            if uid is None:
                                st.error("Sessione non valida.")
                            else:
                                ok_elim, err_elim = self.model.elimina_paziente_anagrafico_se_assente_in_clinica(
                                    self.codice,
                                    uid,
                                    self.bridge,
                                    paziente_model_clinica=self.paziente_model,
                                    motivo=(motivo_txt or "").strip() or None,
                                )
                                if ok_elim:
                                    st.session_state["anagrafica_flash_ok"] = (
                                        "Registrazione anagrafica annullata. Il codice non è più visibile in elenco."
                                    )
                                    if "dettaglio_codice_paziente" in st.session_state:
                                        del st.session_state["dettaglio_codice_paziente"]
                                    st.session_state.pagina_anagrafica = "👥 Elenco pazienti"
                                    st.rerun()
                                else:
                                    st.error(err_elim or "Operazione non riuscita.")

    def _render_tab_portale(self, p):
        """Tab Portale: link, invio WhatsApp/email, QR, icona, reset PIN."""
        if not self.paziente_model:
            st.info("La gestione del portale è disponibile quando l'App Clinica è configurata.")
            return
        st.caption(
            "Link per l'accesso del paziente (validità 18 mesi). Al primo accesso il paziente imposta un PIN; "
            "poi può riusare lo stesso link (anche dopo chiusura del browser) fino alla scadenza, senza reinserire il PIN."
        )
        base_url_portale = getattr(Config, "ANAGRAFICA_APP_URL", None) or ""
        portale_info = self.paziente_model.genera_o_recupera_token_portale(self.codice, base_url=base_url_portale)
        if not portale_info:
            st.warning("Impossibile generare il token per il portale paziente.")
            return
        link_portale = portale_info.get("url") or ""
        token_portale = portale_info.get("token") or ""
        data_scadenza = portale_info.get("data_scadenza") or ""
        # URL condivisibile: stesso host/porta ma con IP di rete se config è localhost (per file e WhatsApp)
        url_portale_condivisibile = _url_portale_condivisibile(link_portale)
        u_low = (url_portale_condivisibile or "").lower()
        if "127.0.0.1" in u_low or "localhost" in u_low:
            st.warning(
                "L’URL contiene **localhost** o **127.0.0.1**: dal telefono del paziente non raggiunge questo PC "
                "(127.0.0.1 è sempre il dispositivo che apre la pagina). "
                "Imposta la variabile d’ambiente **ANAGRAFICA_APP_URL** con l’IP LAN del PC (es. `http://192.168.1.50:8502`) "
                "oppure assicurati che il PC sia in rete e rigenera il link; poi **scarica di nuovo** il file HTML."
            )
        # Formato richiesto: http://192.168.1.142:8502/?portale=1&token=... (link diretto all'App Anagrafica)
        st.text_input("Link portale", value=url_portale_condivisibile, key=f"link_portale_anag_{self.codice}", disabled=True, label_visibility="collapsed")
        st.caption(f"URL App Anagrafica (portale con token). Scadenza: {data_scadenza[:10] if data_scadenza else '—'}")
        # Messaggio WhatsApp: solo l'URL. Encoding per wa.me: tutto il messaggio va codificato per la query string.
        msg_whatsapp = url_portale_condivisibile
        msg_email = f"{url_portale_condivisibile}\n\nLink portale paziente. Valido 18 mesi. Al primo accesso imposta un PIN. Non condividerlo."
        whatsapp_url = f"https://wa.me/?text={quote(msg_whatsapp, safe='')}"
        mailto_url = f"mailto:?subject=Link portale paziente&body={quote(msg_email)}"
        # Icona (QR) e file HTML: entrambi contengono l'indirizzo del portale; si inviano come allegati su WhatsApp
        html_portale = get_launcher_html(url_portale_condivisibile, for_iframe=False)
        qr_png_bytes = _qr_portale_as_png_bytes(url_portale_condivisibile)
        st.markdown("**Invio su WhatsApp** — Invia il **file HTML**: il paziente tocca l'allegato, poi Apri, e si apre il portale (cliccabile).")
        st.download_button(
            "Scarica file Portale aNETomy.html (cliccabile: tocca Apri e si apre il portale)",
            data=html_portale.encode("utf-8"),
            file_name="Portale aNETomy.html",
            mime="text/html",
            type="primary",
            key=f"download_html_portale_anag_{self.codice}",
            help="Invia questo file su WhatsApp. Il paziente tocca l'allegato e Apri: si apre il portale.",
        )
        st.caption("Poi apri WhatsApp, allega il file dalla cartella Download e invia. Il paziente tocca l'allegato e Apri: si apre il portale.")
        col_qr, col_wa, col_mail = st.columns([1, 1, 1])
        with col_qr:
            if qr_png_bytes:
                st.image(qr_png_bytes, caption="QR portale", width=100)
        with col_wa:
            link_button_compat("2️⃣ Apri WhatsApp con link già incollato", whatsapp_url, width='stretch')
        with col_mail:
            link_button_compat("✉️ Invia per email", mailto_url, width='stretch')
        st.caption("In WhatsApp: incolla il messaggio (se non si è incollato), **allega il file** Portale aNETomy.html dalla cartella Download, e invia.")
        st.info("Il file HTML e' cliccabile (tocca allegato e Apri). Il link 192.168.x.x nel messaggio spesso non e' tappabile.")
        with st.expander("Altre opzioni di condivisione (QR)"):
            if qr_png_bytes:
                st.image(qr_png_bytes, caption="QR portale (il paziente scansiona per aprire il link)", width=160)
                st.download_button("Scarica immagine QR", data=qr_png_bytes, file_name="Portale aNETomy.png", mime="image/png", key=f"download_qr_whatsapp_anag_{self.codice}")
        with st.expander("Opzioni portale"):
            if st.button("🔓 Resetta PIN portale", key=f"resetta_pin_portale_anag_{self.codice}", help="Se il paziente ha dimenticato il PIN"):
                if self.paziente_model.resetta_pin_portale(self.codice):
                    st.success("PIN resettato. Al prossimo accesso il paziente potrà impostare un nuovo PIN.")
                    st.rerun()
                else:
                    st.error("Impossibile resettare il PIN.")
            st.markdown("**Funzioni portale**")
            bridge = getattr(self, "bridge", None)
            if bridge is None and self.paziente_model is not None:
                try:
                    from services.anagrafica_bridge import AnagraficaBridge
                    from core.config import Config as _Cfg

                    bridge = AnagraficaBridge(
                        db_clinica_path=_Cfg.DB_PATH,
                        db_anagrafica_path=getattr(_Cfg, "ANAGRAFICA_DB_PATH", None),
                    )
                except Exception:
                    bridge = None
            if bridge:
                fun = bridge.get_funzioni_portale_attive()
                pren_on = st.checkbox(
                    "Mostra «Prenotazioni» al paziente",
                    value=bool(fun.get("prenotazioni")),
                    key=f"portale_prenotazioni_attiva_{self.codice}",
                )
                if pren_on != bool(fun.get("prenotazioni")):
                    if bridge.set_funzioni_portale(prenotazioni=pren_on):
                        st.success("Impostazione Prenotazioni aggiornata.")
                        st.rerun()
                    else:
                        st.error("Impossibile aggiornare le funzioni portale.")
            else:
                st.caption("Bridge non disponibile: impossibile modificare le funzioni portale da qui.")

    def _render_tab_consensi(self, p):
        """Tab Consensi: firma digitale, informativa, form consensi."""
        _p_pdf = dict(p) if p else {}
        if self.codice and not _p_pdf.get("codice_paziente"):
            _p_pdf["codice_paziente"] = self.codice
        _ruolo_gen = (st.session_state.get("user") or {}).get("ruolo")
        _msg_key = f"anagrafica_consensi_registrati_ok_{self.codice}"
        if st.session_state.pop(_msg_key, False):
            st.success("✅ Registrazione avvenuta. Consenso firmato e salvato nel database; documento consenso salvato in cartella consensi firmati. Pagina aggiornata.")
        pdf_key = f"pdf_consensi_anag_{self.codice}"

        st.warning("**Tutela APS:** L'operatore è responsabile di aver ottenuto il consenso del paziente prima di registrarlo. L'APS non risponde di uso non conforme da parte dell'operatore.")
        st.info(
            "**Profilo (operatore) vs anagrafica (paziente):** in **Il mio profilo / Gestione utenti**, "
            "**Nomina** e **Integrazione al registro** riguardano il professionista. L’**informativa estesa (Art. 13)** in quella sezione "
            "è nel contesto del rapporto titolare / incaricato e del progetto. "
            "Il **«Modulo consenso dati sanitari (Art. 9)»** è il testo **da far firmare al paziente** "
            "(stesso ambito del consenso **Ricerca/AI**); lo trovi anche **qui sotto (punto 1 bis)** come PDF, oltre che nel profilo. "
            "Qui registri inoltre informativa e consensi (privacy, ricerca/AI, TS/FSE, assistenza clinica) con evidenza su database."
        )

        st.markdown("#### 1️⃣ Presa visione — Informativa privacy unificata (Art. 13 GDPR)")
        with st.expander("📄 Apri per leggere l'informativa unificata (ricerca, TS/FSE, assistenza clinica)", expanded=False):
            st.caption(
                "Unico testo: ricerca scientifica, fatturazione/Tessera Sanitaria/FSE e assistenza sanitaria. "
                "In fondo puoi generare il PDF con i dati del paziente già compilati."
            )
            st.components.v1.html(get_informativa_paziente_html_document(_p_pdf), height=560, scrolling=True)
            _user_data_aps = {
                "nome": Config.TITOLARE_TRATTAMENTO.get("nome_completo", ""),
                "cognome": "",
                "indirizzo_completo": Config.TITOLARE_TRATTAMENTO.get("indirizzo", ""),
                "partita_iva": Config.TITOLARE_TRATTAMENTO.get("partita_iva", ""),
                "codice_fiscale": Config.TITOLARE_TRATTAMENTO.get("codice_fiscale", ""),
                "telefono": Config.TITOLARE_TRATTAMENTO.get("telefono", ""),
                "email": Config.TITOLARE_TRATTAMENTO.get("email", ""),
                "pec": Config.TITOLARE_TRATTAMENTO.get("pec", ""),
            }
            _pdf_inf_key = f"pdf_informativa_anag_{self.codice}"
            st.markdown("**PDF informativa (ultimo passo in questo riquadro)**")
            if st.button("🖨️ Prepara PDF informativa", key=f"gen_pdf_inf_{self.codice}", type="secondary"):
                with st.spinner("Generazione PDF..."):
                    try:
                        from core.pdf_generator_reportlab import PDFGeneratorReportLab

                        gen = PDFGeneratorReportLab()
                        branding_utente = None
                        if self.bridge and self.codice:
                            ref = self.bridge.get_dati_referente_portale(self.codice)
                            logo_r = self.bridge.get_logo_referente_portale(self.codice)
                            if ref or logo_r:
                                branding_utente = dict(ref or {})
                                if logo_r:
                                    branding_utente["logo_personalizzato"] = logo_r
                        pdf_bytes = gen.genera_informativa_paziente(
                            _user_data_aps,
                            paziente=_p_pdf,
                            branding_utente=branding_utente,
                            ruolo_generatore=_ruolo_gen,
                            codice_paziente_scheda=self.codice,
                        )
                        st.session_state[_pdf_inf_key] = pdf_bytes
                        st.success("PDF pronto. Usa il pulsante sotto per scaricarlo.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Errore generazione PDF: {e}")
            if st.session_state.get(_pdf_inf_key):
                _data_iso = date.today().strftime("%Y%m%d")
                st.download_button(
                    "⬇️ Scarica PDF informativa",
                    data=st.session_state[_pdf_inf_key],
                    file_name=f"Informativa_privacy_{self.codice}_{_data_iso}.pdf",
                    mime="application/pdf",
                    key=f"dl_pdf_inf_{self.codice}",
                    help="Solo testo informativa; la copia con consensi e firma è nel passo 3.",
                )

        st.caption(
            "Le sezioni su **fatturazione/TS/FSE** e **assistenza clinica** sono incluse nel punto 1 (informativa unificata)."
        )

        st.markdown("#### 1️⃣ bis Modulo consenso dati sanitari — ricerca / AI (Art. 9)")
        st.caption(
            "Stesso PDF del profilo (**GDPR → Modulo consenso Art. 9**): testo per la **firma del paziente** su carta, "
            "in alternativa o in aggiunta al consenso **Ricerca/AI** che registri al passo successivo con firma digitale."
        )
        _pdf_mod9_key = f"pdf_modulo_art9_anag_{self.codice}"
        if st.button(
            "🖨️ Prepara PDF modulo Art. 9 (ricerca / AI)",
            key=f"gen_pdf_mod9_anag_{self.codice}",
            type="secondary",
            help="Modulo partecipante: da far firmare al paziente; il contenuto è allineato al consenso Ricerca/AI.",
        ):
            with st.spinner("Generazione PDF..."):
                try:
                    from core.pdf_generator_reportlab import PDFGeneratorReportLab

                    gen = PDFGeneratorReportLab()
                    pdf_bytes = gen.genera_modulo_consenso_ai({}, paziente=_p_pdf)
                    st.session_state[_pdf_mod9_key] = pdf_bytes
                    st.success("PDF pronto. Usa il pulsante sotto per scaricarlo.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Errore generazione PDF: {e}")
        if st.session_state.get(_pdf_mod9_key):
            _data_iso = date.today().strftime("%Y%m%d")
            st.download_button(
                "⬇️ Scarica modulo consenso Art. 9 (ricerca / AI)",
                data=st.session_state[_pdf_mod9_key],
                file_name=f"Modulo_consenso_Art9_ricerca_AI_{self.codice}_{_data_iso}.pdf",
                mime="application/pdf",
                key=f"dl_pdf_mod9_anag_{self.codice}",
            )

        st.markdown("#### 2️⃣ Accettazione consensi e firma")
        st.caption(
            "Compila i consensi, indica nome o firma nel riquadro se serve, poi **Salva consensi**. "
            "La **copia PDF firmata** va generata per ultima, nella sezione sotto, dopo il salvataggio."
        )
        oggi = date.today().isoformat()
        _canvas_key_anag = f"anag_consensi_firma_canvas_{self.codice}"
        _show_firma_key = f"anag_mostra_spazio_firma_{self.codice}"
        st.markdown("##### ✍️ Firma su schermo (opzionale)")
        if not st.session_state.get(_show_firma_key):
            if st.button("✍️ Mostra spazio per la firma", key=f"btn_mostra_firma_{self.codice}", type="secondary"):
                st.session_state[_show_firma_key] = True
                st.rerun()
        else:
            if st.button("✖️ Nascondi spazio firma", key=f"btn_nascondi_firma_{self.codice}", type="secondary"):
                st.session_state[_show_firma_key] = False
                st.session_state.pop(f"anag_consensi_firma_canvas_{self.codice}", None)
                st.rerun()
            st.text_input(
                "Nome e cognome (se non usi il riquadro sotto)",
                key=f"anag_firma_testo_{self.codice}",
                placeholder="Nome Cognome",
                label_visibility="collapsed",
            )
            st.caption("Oppure firma nel riquadro sotto, poi usa **Salva consensi** nel modulo.")
            _clear_key_anag = f"anag_consensi_firma_clear_{self.codice}"
            if st_canvas is not None:
                if _clear_key_anag not in st.session_state:
                    st.session_state[_clear_key_anag] = 0
                _ck = f"anag_canvas_firma_{self.codice}_{st.session_state[_clear_key_anag]}"
                _canvas_result = st_canvas(
                    fill_color="rgba(0, 0, 0, 1)",
                    stroke_width=2,
                    stroke_color="#000000",
                    background_color="#f8f9fa",
                    height=140,
                    drawing_mode="freedraw",
                    key=_ck,
                    display_toolbar=False,
                )
                if _canvas_result is not None and _canvas_result.image_data is not None:
                    st.session_state[_canvas_key_anag] = _canvas_result.image_data
                if st.button("🗑️ Cancella firma", key=f"anag_cancella_firma_{self.codice}", type="secondary"):
                    st.session_state.pop(_canvas_key_anag, None)
                    st.session_state[_clear_key_anag] = st.session_state.get(_clear_key_anag, 0) + 1
                    st.rerun()
            else:
                st.caption("Per la firma su schermo installa: `pip install streamlit-drawable-canvas`")

        st.markdown("---")
        with st.form("form_consensi_anagrafica"):
            c_trattamento = st.checkbox(
                "Consenso al trattamento dei dati personali (GDPR)",
                value=bool(p.get("consenso_trattamento_dati")),
                key="consenso_trattamento",
            )
            st.caption(f"Data consenso: {p.get('data_consenso_trattamento') or '—'}")
            c_marketing = st.checkbox(
                "Consenso marketing / comunicazioni",
                value=bool(p.get("consenso_marketing")),
                key="consenso_marketing",
            )
            st.caption(f"Data consenso: {p.get('data_consenso_marketing') or '—'}")
            c_ricerca_ai = st.checkbox(
                "Consenso alla ricerca e all'uso di strumenti AI sui dati (per App Clinica)",
                value=bool(p.get("consenso_ricerca_ai")),
                key="consenso_ricerca_ai",
            )
            st.caption(f"Data consenso: {p.get('data_consenso_ricerca_ai') or '—'}")
            c_fatt_ts_fse = st.checkbox(
                "Consenso informato: fatturazione, Tessera Sanitaria e Fascicolo Sanitario Elettronico (FSE)",
                value=bool(p.get("consenso_fatturazione_ts_fse")),
                key="consenso_fatt_ts_fse_anag",
                help="Dopo lettura dell’informativa unificata (sez. 9): adempimenti amministrativi e finalità connesse a TS/FSE.",
            )
            st.caption(f"Data consenso: {p.get('data_consenso_fatturazione_ts_fse') or '—'}")
            c_clin_pag = st.checkbox(
                "Consenso informato: assistenza sanitaria e trattamento dati per le prestazioni cliniche",
                value=bool(p.get("consenso_prestazioni_cliniche_pagante")),
                key="consenso_clin_pag_anag",
                help="Dopo lettura dell’informativa unificata (sez. 10): prestazioni di cura e assistenza clinica, distinte dalla sola ricerca.",
            )
            st.caption(f"Data consenso: {p.get('data_consenso_prestazioni_cliniche_pagante') or '—'}")
            conferma_ottenuto = st.checkbox(
                "Confermo di aver ottenuto il consenso informato del paziente",
                value=False,
                key="conferma_consenso_anagrafica",
            )
            invio = st.form_submit_button("Salva consensi")
        if invio:
            richiede_consenso = (
                c_trattamento
                or c_marketing
                or c_ricerca_ai
                or c_fatt_ts_fse
                or c_clin_pag
            )
            if richiede_consenso and not conferma_ottenuto:
                st.error("Per registrare un consenso devi confermare di aver ottenuto il consenso informato del paziente.")
            else:
                firma_b64 = None
                canvas_data = st.session_state.get(_canvas_key_anag)
                if canvas_data is not None:
                    try:
                        img = Image.fromarray(canvas_data.astype("uint8"), mode="RGBA")
                        buf = io.BytesIO()
                        img.save(buf, format="PNG")
                        firma_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
                    except Exception:
                        pass
                if firma_b64 is None:
                    testo_firma = (st.session_state.get(f"anag_firma_testo_{self.codice}") or "").strip()
                    if testo_firma:
                        firma_b64 = base64.b64encode(testo_firma.encode("utf-8")).decode("ascii")
                user_id = st.session_state.get("user", {}).get("user_id")
                dati = {
                    "consenso_trattamento_dati": 1 if c_trattamento else 0,
                    "data_consenso_trattamento": oggi if c_trattamento else None,
                    "consenso_marketing": 1 if c_marketing else 0,
                    "data_consenso_marketing": oggi if c_marketing else None,
                    "consenso_ricerca_ai": 1 if c_ricerca_ai else 0,
                    "data_consenso_ricerca_ai": oggi if c_ricerca_ai else None,
                    "consenso_fatturazione_ts_fse": 1 if c_fatt_ts_fse else 0,
                    "data_consenso_fatturazione_ts_fse": oggi if c_fatt_ts_fse else None,
                    "consenso_prestazioni_cliniche_pagante": 1 if c_clin_pag else 0,
                    "data_consenso_prestazioni_cliniche_pagante": oggi if c_clin_pag else None,
                }
                if firma_b64:
                    if self.model.registra_consensi_firma_portale(
                        self.codice,
                        c_trattamento,
                        c_marketing,
                        c_ricerca_ai,
                        firma_b64,
                        ip_address=None,
                        consenso_fatturazione_ts_fse=c_fatt_ts_fse,
                        consenso_prestazioni_cliniche_pagante=c_clin_pag,
                    ):
                        p_agg = self.model.get_paziente_by_codice(self.codice)
                        ultima_firma_img = getattr(self.model, "get_ultima_firma_consensi_con_immagine", None) and self.model.get_ultima_firma_consensi_con_immagine(self.codice)
                        if p_agg and ultima_firma_img:
                            try:
                                from core.pdf_generator_reportlab import PDFGeneratorReportLab
                                logo_pro = self.bridge.get_logo_referente_portale(self.codice) if getattr(self.bridge, "get_logo_referente_portale", None) else None
                                dati_pro = self.bridge.get_dati_referente_portale(self.codice) if getattr(self.bridge, "get_dati_referente_portale", None) else None
                                gen = PDFGeneratorReportLab()
                                pdf_doc = gen.genera_copia_consensi_firmati_paziente(
                                    p_agg,
                                    ultima_firma_img,
                                    logo_professionista_path=logo_pro,
                                    dati_professionista=dati_pro,
                                    ruolo_generatore=_ruolo_gen,
                                    codice_paziente_scheda=self.codice,
                                )
                                _salva_documento_consenso_pdf(self.codice, pdf_doc)
                            except Exception:
                                pass
                        st.session_state.pop(_canvas_key_anag, None)
                        st.session_state.pop(_show_firma_key, None)
                        st.session_state.pop(f"anag_consensi_firma_clear_{self.codice}", None)
                        if c_ricerca_ai:
                            self.bridge.sincronizza_consenso_ricerca_ai(
                                self.codice, versione_informativa=Config.VERSIONE_INFORMATIVA_PRIVACY
                            )
                        else:
                            self.bridge.revoca_consenso_ricerca_ai_in_clinica(self.codice)
                        st.session_state[f"anagrafica_consensi_registrati_ok_{self.codice}"] = True
                        with st.spinner("Registrazione documento in corso..."):
                            time.sleep(2)
                        st.rerun()
                    else:
                        st.error("Errore durante il salvataggio di consensi e firma.")
                else:
                    if self.model.aggiorna_paziente_anagrafico(self.codice, dati, user_id):
                        if c_ricerca_ai:
                            self.bridge.sincronizza_consenso_ricerca_ai(
                                self.codice, versione_informativa=Config.VERSIONE_INFORMATIVA_PRIVACY
                            )
                        else:
                            self.bridge.revoca_consenso_ricerca_ai_in_clinica(self.codice)
                        st.success("Consensi aggiornati.")
                        st.rerun()
                    else:
                        st.error("Errore durante l'aggiornamento dei consensi.")

        st.markdown("---")
        st.markdown("#### 3️⃣ Copia PDF firmata (ultimo passo)")
        ultima_firma_pdf = (
            self.model.get_ultima_firma_consensi(self.codice)
            if getattr(self.model, "get_ultima_firma_consensi", None)
            else None
        )
        if ultima_firma_pdf and ultima_firma_pdf.get("data_firma"):
            data_f = str(ultima_firma_pdf["data_firma"])[:10] if ultima_firma_pdf.get("data_firma") else ""
            st.info(
                f"✍️ È registrata una firma digitale dal portale il **{data_f}**. "
                "Qui sotto puoi generare e scaricare la copia unificata per il paziente o per la cartella."
            )
            if st.button(
                "📄 Genera PDF – Copia consensi firmati",
                key=f"gen_pdf_cons_{self.codice}",
                type="secondary",
            ):
                with st.spinner("Generazione PDF..."):
                    ultima_con_img = (
                        getattr(self.model, "get_ultima_firma_consensi_con_immagine", None)
                        and self.model.get_ultima_firma_consensi_con_immagine(self.codice)
                    )
                    if ultima_con_img:
                        try:
                            from core.pdf_generator_reportlab import PDFGeneratorReportLab

                            logo_pro = None
                            dati_pro = None
                            if getattr(self, "bridge", None):
                                if getattr(self.bridge, "get_logo_referente_portale", None):
                                    logo_pro = self.bridge.get_logo_referente_portale(self.codice)
                                if getattr(self.bridge, "get_dati_referente_portale", None):
                                    dati_pro = self.bridge.get_dati_referente_portale(self.codice)
                            gen = PDFGeneratorReportLab()
                            p_pdf = (
                                self.model.get_paziente_by_codice(self.codice)
                                if getattr(self, "model", None) and self.codice
                                else None
                            )
                            if not p_pdf:
                                p_pdf = dict(p) if p else {}
                            pdf_bytes = gen.genera_copia_consensi_firmati_paziente(
                                p_pdf,
                                ultima_con_img,
                                logo_professionista_path=logo_pro,
                                dati_professionista=dati_pro,
                                ruolo_generatore=_ruolo_gen,
                                codice_paziente_scheda=self.codice,
                            )
                            st.session_state[pdf_key] = pdf_bytes
                            st.success("PDF pronto. Usa il pulsante sotto per scaricarlo.")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Errore generazione PDF: {e}")
                    else:
                        st.error("Impossibile recuperare i dati della firma per il PDF.")
            if st.session_state.get(pdf_key):
                pdf_bytes = st.session_state[pdf_key]
                data_file = (
                    str(ultima_firma_pdf.get("data_firma", ""))[:10].replace("-", "")
                    if ultima_firma_pdf
                    else ""
                )
                st.download_button(
                    "⬇️ Scarica PDF copia consensi firmati",
                    data=pdf_bytes,
                    file_name=f"Consensi_firmati_{self.codice}_{data_file}.pdf",
                    mime="application/pdf",
                    key=f"dl_pdf_cons_{self.codice}",
                    help="Copia unificata con informativa, consensi e firma.",
                )
        else:
            st.caption(
                "Disponibile dopo che i consensi con firma (portale o schermo) sono stati salvati al passo 2."
            )

    def _render_tab_qr_emission(self, p):
        """Tab QR Emission Center: QR identificativo (solo codice P-XXXXXX) per stampa etichette, download, Cerca Paziente in Clinica."""
        st.markdown("**Centro emissione QR identificativo** — Il QR codifica solo il codice paziente per identificazione rapida (Cerca Paziente in Clinica, etichette cartella).")
        qr_bytes = _qr_codice_as_png_bytes(self.codice)
        if not qr_bytes:
            st.error("Impossibile generare il QR.")
            return
        st.markdown("""
        <style>
        .qr-glow-box {
            display: inline-block;
            padding: 20px;
            border-radius: 12px;
            background: linear-gradient(135deg, rgba(30, 58, 95, 0.95) 0%, rgba(44, 82, 130, 0.9) 100%);
            box-shadow: 0 0 24px rgba(201, 162, 39, 0.25), 0 0 48px rgba(30, 58, 95, 0.15);
            border: 1px solid rgba(201, 162, 39, 0.5);
            margin: 12px 0;
        }
        .qr-glow-box img { border-radius: 8px; display: block; }
        </style>
        """, unsafe_allow_html=True)
        col_qr, col_actions = st.columns([1, 2])
        with col_qr:
            b64 = base64.b64encode(qr_bytes).decode("utf-8")
            st.markdown(f"""
            <div class="qr-glow-box">
                <img src="data:image/png;base64,{b64}" width="200" height="200" alt="QR {self.codice}" />
            </div>
            """, unsafe_allow_html=True)
        with col_actions:
            st.download_button(
                "📥 Scarica immagine QR (PNG)",
                data=qr_bytes,
                file_name=f"QR_Code_{self.codice}.png",
                mime="image/png",
                key=f"download_qr_codice_anag_{self.codice}",
                help="Per stampa su etichette o invio protetto.",
            )
            st.caption("Stampa su etichette per cartelle fisiche; il paziente o l'operatore può scansionare in App Clinica → Cerca Paziente.")
            st.markdown("---")
            st.markdown("**Uso:** Scansiona questo QR dalla sezione **Cerca Paziente** nell'App Clinica per aprire la dashboard del paziente (senza inserire il codice a mano).")

    def _render_tab_documenti(self):
        """Registro incassi, coda TS e coda FSE riferiti al paziente."""
        import pandas as pd

        st.caption(
            "Dati collegati a questo codice paziente. Per **nuove ricevute o fatture** usa la voce di menu **Documenti e incassi**; "
            "per **Sistema TS** e **Sistema FSE** le rispettive pagine del menu."
        )
        st.markdown("##### 🧾 Documenti di incasso (registro)")
        rows_f = self.model.list_fatture(self.codice, limit=200) if getattr(self.model, "list_fatture", None) else []
        if not rows_f:
            st.info("Nessun documento registrato in anagrafica per questo paziente.")
        else:
            df_f = pd.DataFrame(
                rows_f,
                columns=[
                    "ID",
                    "Codice",
                    "Numero",
                    "Data",
                    "Imponibile",
                    "IVA",
                    "Totale",
                    "Descrizione",
                    "Stato",
                    "Data pagamento",
                    "Metodo pagamento",
                    "Percorso file",
                    "Oppos. TS",
                    "Registrato il",
                ],
            )
            df_show = df_f.copy()
            if "Percorso file" in df_show.columns:
                df_show["Allegato"] = df_show["Percorso file"].apply(
                    lambda x: Path(x).name if (x and str(x).strip()) else "—"
                )
            df_show = df_show.drop(columns=["Codice", "Percorso file"], errors="ignore")
            st.dataframe(df_show, width="stretch", hide_index=True)
            st.caption(f"Documenti nel registro: {len(df_f)}")
            dl_opts = []
            for r in rows_f:
                fp = (r[11] if len(r) > 11 else None) or ""
                if fp and Path(fp).is_file():
                    dl_opts.append((int(r[0]), Path(fp).name, fp))
            if dl_opts:
                st.markdown("**Scarica allegato**")
                for _id, nome, fp in dl_opts:
                    try:
                        data_b = Path(fp).read_bytes()
                        ext = (Path(fp).suffix or "").lower()
                        mime = "application/pdf" if ext == ".pdf" else "application/xml" if ext == ".xml" else "application/octet-stream"
                        st.download_button(
                            f"⬇️ {nome} (ID {_id})",
                            data=data_b,
                            file_name=nome,
                            mime=mime,
                            key=f"anag_paz_dl_{self.codice}_{_id}",
                        )
                    except OSError:
                        pass

        st.markdown("---")
        st.markdown("##### 📡 Sistema TS (spese sanitarie / 730)")
        rows_ts = (
            self.model.list_ts_queue_paziente(self.codice, limit=200)
            if getattr(self.model, "list_ts_queue_paziente", None)
            else []
        )
        if not rows_ts:
            st.info("Nessuna riga in coda Sistema TS per questo paziente.")
        else:
            df_ts = pd.DataFrame(
                rows_ts,
                columns=[
                    "ID",
                    "Fattura ID",
                    "N. documento",
                    "Data doc.",
                    "Importo",
                    "Pag. tracciato",
                    "Opposizione",
                    "Tipo spesa",
                    "Natura IVA",
                    "Dispositivo",
                    "Protocollo",
                    "Stato",
                    "Creato il",
                    "Invio",
                    "Esito",
                    "Note",
                    "Percorso ricevuta TS",
                ],
            )
            if "Percorso ricevuta TS" in df_ts.columns:
                df_ts["Ricevuta"] = df_ts["Percorso ricevuta TS"].apply(
                    lambda x: Path(x).name if (x and str(x).strip()) else "—"
                )
                df_ts_show = df_ts.drop(columns=["Percorso ricevuta TS"], errors="ignore")
            else:
                df_ts_show = df_ts
            st.dataframe(df_ts_show, width="stretch", hide_index=True)
            st.caption(f"Righe TS: {len(df_ts)}")
            for r in rows_ts:
                rid, _fp = r[0], r[16] if len(r) > 16 else None
                if _fp and Path(str(_fp)).is_file():
                    try:
                        ext = (Path(str(_fp)).suffix or "").lower()
                        if ext == ".pdf":
                            mime = "application/pdf"
                        elif ext == ".png":
                            mime = "image/png"
                        elif ext in (".jpg", ".jpeg"):
                            mime = "image/jpeg"
                        elif ext == ".webp":
                            mime = "image/webp"
                        elif ext == ".gif":
                            mime = "image/gif"
                        else:
                            mime = "application/octet-stream"
                        st.download_button(
                            f"⬇️ Ricevuta TS riga {rid}",
                            data=Path(str(_fp)).read_bytes(),
                            file_name=Path(str(_fp)).name,
                            mime=mime,
                            key=f"anag_paz_ts_rcv_{self.codice}_{rid}",
                        )
                    except OSError:
                        pass

        st.markdown("---")
        st.markdown("##### 📤 Sistema FSE (fascicolo)")
        try:
            with self.model.db.get_connection() as conn:
                _ensure_fse_queue_table_anagrafica(conn)
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT id, tipo_documento, data_prestazione, scadenza_invio, stato, data_creazione, note, ricevuta_file_path
                    FROM fse_queue_documenti
                    WHERE codice_paziente = ?
                    ORDER BY datetime(data_creazione) DESC
                    LIMIT 200
                    """,
                    (self.codice,),
                )
                rows_fse = cur.fetchall()
        except Exception:
            rows_fse = []
        if not rows_fse:
            st.info("Nessun documento in coda per il Sistema FSE per questo paziente.")
        else:
            df_fse = pd.DataFrame(
                rows_fse,
                columns=[
                    "ID",
                    "Tipo documento",
                    "Data prestazione",
                    "Scadenza invio",
                    "Stato",
                    "Creato il",
                    "Note",
                    "Percorso ricevuta FSE",
                ],
            )
            if "Percorso ricevuta FSE" in df_fse.columns:
                df_fse["Ricevuta invio"] = df_fse["Percorso ricevuta FSE"].apply(
                    lambda x: Path(x).name if (x and str(x).strip()) else "—"
                )
                df_fse_paz = df_fse.drop(columns=["Percorso ricevuta FSE"], errors="ignore")
            else:
                df_fse_paz = df_fse
            st.dataframe(df_fse_paz, width="stretch", hide_index=True)
            st.caption(f"Documenti — Sistema FSE: {len(df_fse)}")
            for r in rows_fse:
                _fid = r[0]
                _fp = r[7] if len(r) > 7 else None
                if _fp and Path(str(_fp)).is_file():
                    try:
                        ext = (Path(str(_fp)).suffix or "").lower()
                        if ext == ".pdf":
                            mime = "application/pdf"
                        elif ext == ".png":
                            mime = "image/png"
                        elif ext in (".jpg", ".jpeg"):
                            mime = "image/jpeg"
                        elif ext == ".webp":
                            mime = "image/webp"
                        else:
                            mime = "application/octet-stream"
                        st.download_button(
                            f"⬇️ Ricevuta FSE documento {_fid}",
                            data=Path(str(_fp)).read_bytes(),
                            file_name=Path(str(_fp)).name,
                            mime=mime,
                            key=f"anag_paz_fse_rcv_{self.codice}_{_fid}",
                        )
                    except OSError:
                        pass

    def mostra(self):
        codici_ok = set(st.session_state.get("codici_anagrafica_consentiti") or [])
        if self.codice not in codici_ok:
            st.error("Accesso negato: non hai accesso a questo paziente (solo referente o autorizzato).")
            if st.button("← Torna all'elenco"):
                _torna_elenco_anagrafica()
            return
        p = self.model.get_paziente_by_codice(self.codice)
        if not p:
            st.warning("Paziente non trovato.")
            return
        cognome = (p.get("cognome") or "").strip()
        nome = (p.get("nome") or "").strip()
        titolo = f"{cognome} {nome}".strip() or self.codice
        # Header: titolo e codice con sfondo chiaro e testi ad alto contrasto (coerente con Home/Elenco)
        title_col = st.columns([1])[0]
        with title_col:
            st.markdown(f"""
            <div style='background: rgba(30, 58, 95, 0.6); padding: 12px 16px; border-radius: 8px; border-left: 4px solid #c9a227;
                        margin-bottom: 8px; border: 1px solid rgba(201, 162, 39, 0.3);'>
                <div style='color: #ffffff; font-size: 1.35rem; font-weight: 600; margin: 0;'>📋 {titolo}</div>
            </div>
            <div style='background: rgba(30, 58, 95, 0.5); padding: 10px 15px; border-radius: 8px; border: 1px solid rgba(201, 162, 39, 0.3);
                        border-left: 4px solid #c9a227; margin-bottom: 12px;'>
                <span style='color: #e2e8f0; font-weight: 600; font-size: 0.95rem;'>🆔 Codice: </span>
                <strong style='color: #ffffff; font-size: 1rem;'>{self.codice}</strong>
            </div>
            """, unsafe_allow_html=True)
        st.markdown("---")
        tab_anag, tab_doc, tab_portale, tab_qr, tab_consensi = st.tabs(
            ["📋 Anagrafica", "📄 Documenti e invii", "🔗 Portale paziente", "📱 QR identificativo", "✅ Consensi"]
        )
        with tab_anag:
            self._render_tab_anagrafica(p)
        with tab_doc:
            self._render_tab_documenti()
        with tab_portale:
            self._render_tab_portale(p)
        with tab_qr:
            self._render_tab_qr_emission(p)
        with tab_consensi:
            self._render_tab_consensi(p)


def _logo_portale(logo_path: str, width: int, alt: str) -> bool:
    """Mostra un logo nel portale se il file esiste. Restituisce True se mostrato."""
    if not logo_path or not os.path.exists(logo_path):
        return False
    try:
        st.image(logo_path, width=width)
        return True
    except Exception:
        return False


class PaginaPortalePin:
    """
    Schermata PIN portale paziente: "Imposta il tuo PIN" (primo accesso) o "Inserisci il tuo PIN" (accessi successivi).
    Stile coerente con il portale (logo, CSS mobile).
    """
    def __init__(self, bridge, codice_paziente: str, imposta: bool):
        self.bridge = bridge
        self.codice = codice_paziente
        self.imposta = imposta  # True = imposta nuovo PIN, False = inserisci PIN esistente

    def _inject_css_portale(self):
        """Stessi stili del portale per coerenza visiva."""
        st.markdown("""
        <style>
        [data-testid="stAppViewContainer"] section.main .block-container { max-width: 720px; padding: 1rem 1.5rem; }
        @media (max-width: 640px) {
            [data-testid="stAppViewContainer"] section.main .block-container { padding: 0.75rem 1rem; }
            button { min-height: 44px; }
        }
        .portale-titolo-principale { text-align: center; margin: 0; font-size: 1.35rem; font-weight: 600; color: #0f172a; }
        .portale-sottotitolo { text-align: center; margin: 0.25rem 0 0; font-size: 0.9rem; color: #475569; }
        .portale-header-logo-wrap { text-align: center; margin-bottom: 0.35rem; }
        .portale-header-logo-wrap img { max-width: 160px !important; height: auto !important; display: inline-block; }
        </style>
        """, unsafe_allow_html=True)

    def mostra(self):
        self._inject_css_portale()
        logo_pro = self.bridge.get_logo_referente_portale(self.codice) if getattr(self, "bridge", None) else None
        if not logo_pro:
            try:
                from ui.components import UIComponents
                logo_pro = UIComponents._load_logo_partner() or UIComponents._resolve_asset(
                    "logo_professionista.png"
                )
            except Exception:
                for path in ("Loghi_partner.png", "logo_professionista.png"):
                    if os.path.exists(path):
                        logo_pro = path
                        break
        data_uri = _logo_as_data_uri(logo_pro) if logo_pro else None
        if data_uri:
            st.markdown(
                f'<div class="portale-header-logo-wrap"><img src="{data_uri}" alt="Logo" /></div>',
                unsafe_allow_html=True,
            )
        st.caption(
            "Il link del portale resta valido **18 mesi**. Dopo il PIN, lo stesso link può riaprire il portale "
            "senza richiedere di nuovo il PIN finché il link non scade. Usa **«Chiudi link»** per uscire su questo dispositivo."
        )
        if self.imposta:
            st.markdown('<p class="portale-titolo-principale">🔐 Imposta il tuo PIN</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="portale-sottotitolo">Scegli un PIN di 4-12 caratteri per proteggere l\'accesso al portale. Non condividerlo.</p>',
                unsafe_allow_html=True,
            )
            with st.form("portale_imposta_pin"):
                pin1 = st.text_input("Nuovo PIN", type="password", placeholder="••••", max_chars=12, key="pin1")
                pin2 = st.text_input("Conferma PIN", type="password", placeholder="••••", max_chars=12, key="pin2")
                submit = st.form_submit_button("Salva e accedi")
                if submit:
                    if not pin1 or not pin2:
                        st.error("Inserisci il PIN in entrambi i campi.")
                    elif len(pin1) < 4 or len(pin1) > 12:
                        st.error("Il PIN deve essere tra 4 e 12 caratteri.")
                    elif pin1 != pin2:
                        st.error("I due PIN non coincidono.")
                    elif self.bridge.imposta_pin_portale(self.codice, pin1):
                        st.session_state["portale_pin_verificato"] = True
                        st.session_state["portale_pin_ok"] = self.bridge.genera_pin_ok_token(self.codice)
                        st.session_state["portale_ultima_attivita"] = time.time()
                        # Persisti in URL: così anche dopo chiusura browser il link resta "loggato"
                        # (pin_ok viene riletto da app_anagrafica.py).
                        qp = getattr(st, "query_params", None)
                        if qp is not None:
                            try:
                                qp["portale"] = "1"
                                tok = st.session_state.get("portale_token") or ""
                                if tok:
                                    qp["token"] = tok
                                qp["pin_ok"] = st.session_state.get("portale_pin_ok") or ""
                                qp["vista"] = None
                                qp["assegnazione_id"] = None
                            except Exception:
                                pass
                        st.success("PIN impostato. Accesso in corso...")
                        st.rerun()
                    else:
                        st.error("Impossibile salvare il PIN. Riprova.")
        else:
            st.markdown('<p class="portale-titolo-principale">🔐 Inserisci il tuo PIN</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="portale-sottotitolo">Inserisci il PIN che hai scelto per accedere al portale.</p>',
                unsafe_allow_html=True,
            )
            with st.form("portale_inserisci_pin"):
                pin = st.text_input("PIN", type="password", placeholder="••••", max_chars=12, key="pin_inserisci")
                submit = st.form_submit_button("Accedi")
                if submit:
                    if not pin or not pin.strip():
                        st.error("Inserisci il PIN.")
                    elif self.bridge.verifica_pin_portale(self.codice, pin):
                        st.session_state["portale_pin_verificato"] = True
                        st.session_state["portale_pin_ok"] = self.bridge.genera_pin_ok_token(self.codice)
                        st.session_state["portale_ultima_attivita"] = time.time()
                        # Persisti in URL: così anche dopo chiusura browser il link resta "loggato"
                        qp = getattr(st, "query_params", None)
                        if qp is not None:
                            try:
                                qp["portale"] = "1"
                                tok = st.session_state.get("portale_token") or ""
                                if tok:
                                    qp["token"] = tok
                                qp["pin_ok"] = st.session_state.get("portale_pin_ok") or ""
                                qp["vista"] = None
                                qp["assegnazione_id"] = None
                            except Exception:
                                pass
                        st.rerun()
                    else:
                        st.error("PIN non corretto. Riprova.")
        st.markdown("---")
        if st.button("Chiudi link (esci del tutto)", type="secondary", key="portale_pin_esci"):
            _esci_portale_pulisci_sessione_e_url()
            st.rerun()


class PaginaPortaleLauncher:
    """Pagina intermedia per il link portale (es. da WhatsApp / file HTML).

    Non usiamo più solo `components.html` + script `top.location`: l'iframe Streamlit ha sandbox
    e spesso blocca la navigazione della finestra principale, quindi il portale «non si apre».
    Il pulsante qui sotto è nella pagina principale e apre il portale nella stessa scheda.
    """
    def __init__(self, token: str, base_url: str):
        self.token = token
        self.base_url = (base_url or "").strip().rstrip("/")

    def mostra(self):
        base = self.base_url or (getattr(Config, "ANAGRAFICA_APP_URL", None) or "").strip().rstrip("/") or "http://localhost:8502"
        redirect_url = f"{base}?portale=1&token={quote(self.token, safe='')}"
        st.markdown("<style>section.main > div { max-width: 100%; padding: 0; }</style>", unsafe_allow_html=True)
        st.markdown("### Portale paziente aNETomy")
        st.info(
            "Tocca il pulsante qui sotto per aprire l’accesso al portale **nella stessa scheda**. "
            "Se prima non succedeva nulla, era un limite del riquadro incorporato nel browser."
        )
        link_button_compat(
            "Apri il portale paziente",
            redirect_url,
            type="primary",
            use_container_width=True,
            open_in_new_tab=False,
        )
        st.caption(
            "Stesso URL del link condiviso: dopo l’apertura inserisci il PIN se richiesto."
        )


class PaginaPortalePaziente:
    """Vista portale paziente: accesso con token, solo i propri dati (lettura). Logo da logos_personalizzati (profilo referente) e aNETomy."""
    def __init__(self, anagrafica_model, bridge, codice_paziente: str):
        self.model = anagrafica_model
        self.bridge = bridge
        self.codice = codice_paziente

    def _inject_css_portale(self):
        st.markdown("""
        <style>
        /* Portale paziente: layout e grafica ottimizzati per smartphone */
        [data-testid="stAppViewContainer"] section.main .block-container {
            max-width: 720px;
            padding-top: 1rem;
            padding-bottom: 2rem;
            padding-left: 1.5rem;
            padding-right: 1.5rem;
        }
        /* Smartphone: più padding laterale ridotto, font leggibile */
        @media (max-width: 640px) {
            [data-testid="stAppViewContainer"] section.main .block-container {
                padding-left: 1rem;
                padding-right: 1rem;
                padding-top: 0.75rem;
            }
            /* Expander come card: area di tap più grande, bordo arrotondato */
            [data-testid="stExpander"] {
                margin-bottom: 0.75rem;
                border-radius: 12px;
                overflow: hidden;
                border: 1px solid rgba(0,0,0,0.08);
                box-shadow: 0 1px 3px rgba(0,0,0,0.06);
            }
            [data-testid="stExpander"] > summary {
                padding: 1rem 1.25rem !important;
                min-height: 48px;
                font-size: 1rem !important;
                align-items: center;
            }
            [data-testid="stExpander"] [data-testid="stExpanderDetails"] {
                padding: 0 1.25rem 1.25rem !important;
            }
            /* Testo dentro expander più leggibile su mobile */
            [data-testid="stExpander"] p, [data-testid="stExpander"] .stText {
                font-size: 1rem !important;
                line-height: 1.5;
            }
            /* Pulsanti: area touch minima 44px */
            [data-testid="stAppViewContainer"] button {
                min-height: 44px;
                padding: 0.5rem 1rem;
            }
        }
        /* Separatore più discreto su mobile */
        @media (max-width: 640px) {
            hr {
                margin: 1rem 0 !important;
            }
        }
        /* Header portale: logo professionista centrato, massima dimensione senza abbassare il testo */
        .portale-header-logo-wrap {
            text-align: center;
            margin-bottom: 0.35rem;
        }
        .portale-header-logo-wrap img {
            max-width: 160px !important;
            width: auto !important;
            height: auto !important;
            display: inline-block;
        }
        /* Titolo ad alto contrasto: default chiaro per sfondo scuro (portale spesso su mobile/dark) */
        .portale-titolo-principale {
            text-align: center;
            margin: 0;
            font-size: 1.35rem;
            font-weight: 600;
            color: #f1f5f9 !important;
            text-shadow: 0 1px 2px rgba(0,0,0,0.4);
        }
        [data-theme="light"] .portale-titolo-principale {
            color: #0f172a !important;
            text-shadow: 0 0 1px rgba(255,255,255,0.5);
        }
        .portale-sottotitolo {
            text-align: center;
            margin: 0.25rem 0 0;
            font-size: 0.9rem;
            color: #cbd5e1 !important;
        }
        [data-theme="light"] .portale-sottotitolo {
            color: #475569 !important;
        }
        @media (max-width: 640px) {
            .portale-titolo-principale { font-size: 1.2rem; }
            .portale-sottotitolo { font-size: 0.85rem; }
        }
        /* Logo aNETomy in footer: stessa grandezza, ancorato a destra */
        .portale-footer-anetomy {
            text-align: right;
            margin-top: 1rem;
            margin-bottom: 0.5rem;
        }
        .portale-footer-anetomy img {
            max-width: 56px !important;
            width: auto !important;
            height: auto !important;
            opacity: 0.9;
            display: inline-block;
        }
        /* Menu portale: griglia 3 colonne × 2 righe */
        .portale-menu-grid-2x2 {
            display: grid !important;
            grid-template-columns: 1fr 1fr 1fr !important;
            gap: 0.75rem;
            margin: 1rem 0;
        }
        .portale-app-tile {
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 0.65rem 0.4rem;
            border-radius: 18px;
            background: rgba(255,255,255,0.08);
            border: 1px solid rgba(255,255,255,0.12);
            box-shadow: 0 2px 6px rgba(0,0,0,0.1);
            text-align: center;
            text-decoration: none;
            color: inherit;
            aspect-ratio: 1;
            min-height: 78px;
            transition: background 0.15s, transform 0.15s;
        }
        .portale-app-tile:hover {
            background: rgba(255,255,255,0.14);
            transform: scale(0.98);
        }
        .portale-app-tile .portale-tile-icon {
            font-size: 1.85rem;
            line-height: 1.2;
            margin-bottom: 0.35rem;
        }
        .portale-app-tile .portale-tile-label {
            font-size: 0.72rem;
            line-height: 1.2;
        }
        </style>
        """, unsafe_allow_html=True)

    def mostra(self):
        self._inject_css_portale()
        # Header: logo professionista al centro della testata (HTML centrato, più grande)
        logo_pro = self.bridge.get_logo_referente_portale(self.codice) if getattr(self, "bridge", None) else None
        if not logo_pro:
            try:
                from ui.components import UIComponents
                logo_pro = UIComponents._load_logo_partner() or UIComponents._resolve_asset(
                    "logo_professionista.png"
                )
            except Exception:
                for path in ("Loghi_partner.png", "logo_professionista.png"):
                    if os.path.exists(path):
                        logo_pro = path
                        break
        logo_anetomy = "logo_anetomy_W.png" if os.path.exists("logo_anetomy_W.png") else None
        data_uri = _logo_as_data_uri(logo_pro) if logo_pro else None
        if data_uri:
            st.markdown(
                f'<div class="portale-header-logo-wrap">'
                f'<img src="{data_uri}" alt="Logo professionista" class="portale-logo-pro" />'
                f'</div>',
                unsafe_allow_html=True,
            )
        st.markdown("""
        <p class="portale-titolo-principale">👤 Portale paziente</p>
        <p class="portale-sottotitolo">I tuoi dati e consensi · Accesso in sola lettura</p>
        """, unsafe_allow_html=True)
        st.markdown("---")
        p = self.model.get_paziente_by_codice(self.codice)
        if not p:
            st.warning("Dati anagrafici non ancora inseriti dal centro. Contatta la struttura.")
            if st.button("🔒 Blocca sessione (torna al PIN)", type="secondary", width='stretch', key="portale_esci_no_anag"):
                _esci_portale_torna_al_pin()
            return
        # Vista corrente: menu o pagina (anagrafica, consensi, cartella, bacheca)
        vista = st.session_state.get("portale_vista", "menu")
        # Nel portale non mostrare il codice paziente (privacy: evitare tracce identificative)
        campi_etichette = {
            "nome": "Nome",
            "cognome": "Cognome",
            "codice_fiscale": "Codice fiscale",
            "data_nascita": "Data di nascita",
            "telefono": "Telefono",
            "telefono_alternativo": "Telefono alternativo",
            "email": "Email",
            "indirizzo_completo": "Indirizzo",
            "cap": "CAP",
            "citta_residenza": "Città",
            "provincia": "Provincia",
        }

        def _torna_menu():
            st.session_state["portale_vista"] = "menu"
            qp = getattr(st, "query_params", None)
            if qp is not None and "vista" in qp:
                try:
                    qp["vista"] = None  # rimuove vista dall'URL
                except Exception:
                    pass
            st.rerun()

        if vista != "menu":
            # Link con ?vista=firma_consensi o ?vista=documenti (vecchi segnalibri) -> sezione unica Consensi
            if vista in ("firma_consensi", "documenti"):
                st.session_state["portale_vista"] = "consensi"
                st.rerun()
            # Pagina interna: pulsante indietro + contenuto
            if st.button("← Torna al menu", type="secondary", width='stretch', key="portale_back"):
                _torna_menu()
            st.markdown("---")
            if vista == "anagrafica":
                st.markdown("### 📋 I tuoi dati anagrafici")
                for k, label in campi_etichette.items():
                    v = p.get(k)
                    if v is not None and str(v).strip():
                        st.markdown(f"**{label}:** {v}")
            elif vista == "consensi":
                if st.session_state.pop("portale_firma_appena_registrata", False):
                    st.success("✅ Registrazione avvenuta. Consenso firmato e salvato.")
                st.markdown("### ✍️ Firma consensi")
                _p_port = dict(p)
                _p_port["codice_paziente"] = self.codice
                with st.expander("📄 Informativa privacy unificata (ricerca, TS/FSE, assistenza clinica)", expanded=True):
                    st.components.v1.html(get_informativa_paziente_html_document(_p_port), height=440, scrolling=True)
                c_trattamento = bool(p.get("consenso_trattamento_dati"))
                c_marketing = bool(p.get("consenso_marketing"))
                c_ricerca = bool(p.get("consenso_ricerca_ai"))
                c_fatt_ts = bool(p.get("consenso_fatturazione_ts_fse"))
                c_clin = bool(p.get("consenso_prestazioni_cliniche_pagante"))
                predisposto = c_trattamento or c_marketing or c_ricerca or c_fatt_ts or c_clin
                if predisposto:
                    st.caption(
                        "La struttura ha **già segnato** in scheda quali finalità ti propone: spunta **ogni voce** qui sotto, "
                        "conferma la lettura dell’informativa e appone la **firma**."
                    )
                    st.markdown("#### Accettazione esplicita per finalità")
                    st.caption("Spunta **tutte** le voci elencate prima della firma.")
                    if c_trattamento:
                        st.checkbox(
                            "Acconsento al **trattamento dei dati personali** per le finalità descritte nell’informativa (base del rapporto con lo studio).",
                            key=f"portale_chk_trattamento_{self.codice}",
                        )
                    if c_marketing:
                        st.checkbox(
                            "Acconsento a **comunicazioni promozionali o di marketing** (es. newsletter, offerte) come descritto nell’informativa.",
                            key=f"portale_chk_marketing_{self.codice}",
                        )
                    if c_ricerca:
                        st.checkbox(
                            "Acconsento alle finalità di **ricerca scientifica e/o utilizzo strumenti di supporto (es. AI)** come descritto nell’informativa.",
                            key=f"portale_chk_ricerca_{self.codice}",
                        )
                    if c_fatt_ts:
                        st.checkbox(
                            "Acconsento alle finalità legate a **fatturazione, Tessera Sanitaria, Fascicolo Sanitario Elettronico e interoperabilità** come descritto.",
                            key=f"portale_chk_fatt_ts_fse_{self.codice}",
                        )
                    if c_clin:
                        st.checkbox(
                            "Acconsento alle finalità di **assistenza clinica / prestazioni sanitarie** (anche a pagamento) come descritto nell’informativa.",
                            key=f"portale_chk_clin_{self.codice}",
                        )
                else:
                    st.caption(
                        "La struttura non ha ancora segnato i consensi dalla scheda interna: puoi **scegliere qui** a quali finalità acconsenti "
                        "dopo aver letto l’informativa (**almeno una** obbligatoria). Lo studio può anche predisporti in anticipo sull’anagrafica."
                    )
                    st.info(
                        "ℹ️ Seleziona solo le finalità che intendi accettare; quelle lasciate vuote resteranno **senza consenso**."
                    )
                    st.markdown("#### Finalità — selezione da parte tua")
                    st.checkbox(
                        "Acconsento al **trattamento dei dati personali** per le finalità descritte nell’informativa.",
                        key=f"portale_self_trattamento_{self.codice}",
                    )
                    st.checkbox(
                        "Acconsento a **comunicazioni promozionali o di marketing** come descritto nell’informativa.",
                        key=f"portale_self_marketing_{self.codice}",
                    )
                    st.checkbox(
                        "Acconsento alle finalità di **ricerca scientifica e/o strumenti di supporto (es. AI)** come descritto.",
                        key=f"portale_self_ricerca_{self.codice}",
                    )
                    st.checkbox(
                        "Acconsento a **fatturazione, Tessera Sanitaria, FSE e interoperabilità** come descritto.",
                        key=f"portale_self_fatt_ts_fse_{self.codice}",
                    )
                    st.checkbox(
                        "Acconsento a **assistenza clinica / prestazioni sanitarie** (anche a pagamento) come descritto.",
                        key=f"portale_self_clin_{self.codice}",
                    )
                ho_letto = st.checkbox(
                    "Confermo di aver **letto l’informativa** (art. 13 GDPR) in tutte le parti che riguardano le finalità che accetto sopra.",
                    key="portale_ho_letto",
                )
                st.markdown("---")
                firma_b64_to_save = None
                if st_canvas is not None:
                    st.markdown("**Firma qui sotto con il dito:**")
                    if "portale_firma_canvas_clear_cnt" not in st.session_state:
                        st.session_state["portale_firma_canvas_clear_cnt"] = 0
                    canvas_key = f"portale_canvas_firma_{self.codice}_{st.session_state['portale_firma_canvas_clear_cnt']}"
                    canvas_result = st_canvas(
                        fill_color="rgba(0, 0, 0, 1)",
                        stroke_width=2,
                        stroke_color="#000000",
                        background_color="#f8f9fa",
                        height=140,
                        drawing_mode="freedraw",
                        key=canvas_key,
                        display_toolbar=False,
                    )
                    if canvas_result is not None and canvas_result.image_data is not None:
                        st.session_state["portale_firma_canvas_data"] = canvas_result.image_data
                    col_canvas_btn, _ = st.columns([1, 3])
                    with col_canvas_btn:
                        if st.button("🗑️ Cancella", key="portale_firma_cancella", help="Cancella la firma e ridisegna"):
                            if "portale_firma_canvas_data" in st.session_state:
                                del st.session_state["portale_firma_canvas_data"]
                            st.session_state["portale_firma_canvas_clear_cnt"] = st.session_state.get("portale_firma_canvas_clear_cnt", 0) + 1
                            st.rerun()
                else:
                    st.caption("Per la firma con il dito su smartphone installa nel server: `pip install streamlit-drawable-canvas`")
                    firma_testo = st.text_input("Firma (scrivi nome e cognome)", key=f"portale_firma_testo_{self.codice}", placeholder="Nome Cognome")
                    if firma_testo and firma_testo.strip():
                        firma_b64_to_save = base64.b64encode(firma_testo.strip().encode("utf-8")).decode("ascii")
                if st.button("Conferma e invia", type="primary", key="portale_invia_firma"):
                    _pred = c_trattamento or c_marketing or c_ricerca or c_fatt_ts or c_clin
                    _ok_procedi = False
                    _eff_t = _eff_m = _eff_r = _eff_f = _eff_c = False
                    if _pred:
                        mancanti_finalita = []
                        if c_trattamento and not st.session_state.get(f"portale_chk_trattamento_{self.codice}"):
                            mancanti_finalita.append("trattamento dati")
                        if c_marketing and not st.session_state.get(f"portale_chk_marketing_{self.codice}"):
                            mancanti_finalita.append("marketing")
                        if c_ricerca and not st.session_state.get(f"portale_chk_ricerca_{self.codice}"):
                            mancanti_finalita.append("ricerca / AI")
                        if c_fatt_ts and not st.session_state.get(f"portale_chk_fatt_ts_fse_{self.codice}"):
                            mancanti_finalita.append("fatturazione / TS / FSE")
                        if c_clin and not st.session_state.get(f"portale_chk_clin_{self.codice}"):
                            mancanti_finalita.append("assistenza clinica / prestazioni")
                        if mancanti_finalita:
                            st.error(
                                "Devi accettare **tutte** le finalità che la struttura ti propone. "
                                "Manca ancora: **" + "**, **".join(mancanti_finalita) + "**."
                            )
                        elif not ho_letto:
                            st.error(
                                "Seleziona la conferma di aver letto l'informativa nelle parti che riguardano le finalità accettate."
                            )
                        else:
                            _eff_t, _eff_m, _eff_r = c_trattamento, c_marketing, c_ricerca
                            _eff_f, _eff_c = c_fatt_ts, c_clin
                            _ok_procedi = True
                    else:
                        _eff_t = bool(st.session_state.get(f"portale_self_trattamento_{self.codice}"))
                        _eff_m = bool(st.session_state.get(f"portale_self_marketing_{self.codice}"))
                        _eff_r = bool(st.session_state.get(f"portale_self_ricerca_{self.codice}"))
                        _eff_f = bool(st.session_state.get(f"portale_self_fatt_ts_fse_{self.codice}"))
                        _eff_c = bool(st.session_state.get(f"portale_self_clin_{self.codice}"))
                        if not (_eff_t or _eff_m or _eff_r or _eff_f or _eff_c):
                            st.error("Seleziona **almeno una** finalità a cui acconsenti.")
                        elif not ho_letto:
                            st.error(
                                "Seleziona la conferma di aver letto l'informativa nelle parti che riguardano le finalità che accetti."
                            )
                        else:
                            _ok_procedi = True
                    if _ok_procedi:
                            firma_b64_to_save = None
                            if st_canvas is not None:
                                img_data = st.session_state.get("portale_firma_canvas_data")
                                if img_data is None:
                                    st.error("Disegna la firma nel riquadro sopra.")
                                else:
                                    try:
                                        img = Image.fromarray(img_data.astype("uint8"), mode="RGBA")
                                        buf = io.BytesIO()
                                        img.save(buf, format="PNG")
                                        firma_b64_to_save = base64.b64encode(buf.getvalue()).decode("ascii")
                                    except Exception as e:
                                        st.error(f"Errore: {e}")
                                        firma_b64_to_save = None
                            else:
                                ft = (st.session_state.get(f"portale_firma_testo_{self.codice}") or "").strip()
                                if ft:
                                    firma_b64_to_save = base64.b64encode(ft.encode("utf-8")).decode("ascii")
                            if firma_b64_to_save:
                                if st_canvas is not None and "portale_firma_canvas_data" in st.session_state:
                                    del st.session_state["portale_firma_canvas_data"]
                                if self.model.registra_consensi_firma_portale(
                                    self.codice,
                                    _eff_t,
                                    _eff_m,
                                    _eff_r,
                                    firma_b64_to_save,
                                    consenso_fatturazione_ts_fse=_eff_f,
                                    consenso_prestazioni_cliniche_pagante=_eff_c,
                                ):
                                    p_agg = self.model.get_paziente_by_codice(self.codice)
                                    ultima_firma_img = getattr(self.model, "get_ultima_firma_consensi_con_immagine", None) and self.model.get_ultima_firma_consensi_con_immagine(self.codice)
                                    if p_agg and ultima_firma_img:
                                        try:
                                            from core.pdf_generator_reportlab import PDFGeneratorReportLab
                                            logo_pro = self.bridge.get_logo_referente_portale(self.codice) if getattr(self, "bridge", None) and getattr(self.bridge, "get_logo_referente_portale", None) else None
                                            dati_pro = self.bridge.get_dati_referente_portale(self.codice) if getattr(self, "bridge", None) and getattr(self.bridge, "get_dati_referente_portale", None) else None
                                            gen = PDFGeneratorReportLab()
                                            pdf_doc = gen.genera_copia_consensi_firmati_paziente(
                                                p_agg,
                                                ultima_firma_img,
                                                logo_professionista_path=logo_pro,
                                                dati_professionista=dati_pro,
                                                codice_paziente_scheda=self.codice,
                                            )
                                            _salva_documento_consenso_pdf(self.codice, pdf_doc)
                                        except Exception:
                                            pass
                                    if _eff_r and getattr(self, "bridge", None):
                                        self.bridge.sincronizza_consenso_ricerca_ai(
                                            self.codice, versione_informativa=Config.VERSIONE_INFORMATIVA_PRIVACY
                                        )
                                    st.session_state["portale_vista"] = "consensi"
                                    st.session_state["portale_firma_appena_registrata"] = True
                                    qp = getattr(st, "query_params", None)
                                    if qp is not None and "vista" in qp:
                                        try:
                                            qp["vista"] = None
                                        except Exception:
                                            pass
                                    st.rerun()
                                else:
                                    st.error("Errore nel salvataggio. Riprova.")
                            elif st_canvas is None:
                                st.error("Inserisci nome e cognome nel campo Firma.")
                st.markdown("---")
                st.markdown("### 📄 Copia dei consensi firmati (PDF)")
                st.caption("Dopo la firma puoi scaricare o stampare la copia dei consensi.")
                ultima_firma_doc = self.model.get_ultima_firma_consensi(self.codice) if getattr(self.model, "get_ultima_firma_consensi", None) else None
                if ultima_firma_doc and ultima_firma_doc.get("data_firma"):
                    ultima_con_img = getattr(self.model, "get_ultima_firma_consensi_con_immagine", None) and self.model.get_ultima_firma_consensi_con_immagine(self.codice)
                    if ultima_con_img:
                        try:
                            from core.pdf_generator_reportlab import PDFGeneratorReportLab
                            logo_pro = self.bridge.get_logo_referente_portale(self.codice) if getattr(self, "bridge", None) else None
                            dati_pro = self.bridge.get_dati_referente_portale(self.codice) if getattr(self, "bridge", None) else None
                            gen = PDFGeneratorReportLab()
                            p_pdf = (
                                self.model.get_paziente_by_codice(self.codice)
                                if getattr(self, "model", None) and self.codice
                                else None
                            )
                            if not p_pdf:
                                p_pdf = dict(p) if p else {}
                            pdf_bytes = gen.genera_copia_consensi_firmati_paziente(
                                p_pdf,
                                ultima_con_img,
                                logo_professionista_path=logo_pro,
                                dati_professionista=dati_pro,
                                codice_paziente_scheda=self.codice,
                            )
                            data_ff = str(ultima_firma_doc.get("data_firma", ""))[:10].replace("-", "")
                            st.download_button(
                                "📄 Scarica copia consensi firmati (PDF)",
                                data=pdf_bytes,
                                file_name=f"Consensi_firmati_{data_ff}.pdf",
                                mime="application/pdf",
                                key="portale_dl_consensi_firmati",
                                type="primary",
                                help="Contiene informativa privacy, riepilogo consensi e la tua firma. Puoi stamparlo.",
                            )
                        except Exception as e:
                            st.error(f"Errore generazione PDF: {e}")
                    else:
                        st.warning("Documento non disponibile.")
                else:
                    st.info("Dopo aver confermato e firmato sopra, qui potrai scaricare la copia in PDF.")
            elif vista == "cartella":
                st.markdown("### 📁 Dati clinici")
                st.info("Disponibile a breve. Potrai consultare qui il riepilogo dei tuoi dati clinici.")
            elif vista == "bacheca":
                st.markdown("### 📬 Bacheca")
                questionari_da_compilare = self.bridge.get_questionari_da_compilare(self.codice) if getattr(self, "bridge", None) else []
                if questionari_da_compilare:
                    st.markdown("**Questionari da compilare:**")
                    token = st.session_state.get("portale_token") or ""
                    pin_ok = st.session_state.get("portale_pin_ok") or ""
                    base = f"?portale=1&token={quote(token)}&pin_ok={quote(pin_ok)}" if token and pin_ok else f"?portale=1&token={quote(token)}" if token else ""
                    for q in questionari_da_compilare:
                        data_as = (q.get("data_assegnazione") or "")[:10]
                        link_compila = f"{base}&vista=questionario_compila&assegnazione_id={q['id']}" if base else ""
                        if link_compila:
                            st.markdown(f"📋 **{q.get('titolo', '')}** (assegnato il {data_as}) — [Compila]({link_compila})")
                        else:
                            if st.button(f"📋 Compila: {q.get('titolo', '')}", key=f"compila_q_{q['id']}"):
                                st.session_state["portale_vista"] = "questionario_compila"
                                st.session_state["portale_assegnazione_id"] = q["id"]
                                _portale_query_sync_vista("questionario_compila", q["id"])
                                st.rerun()
                        st.markdown("---")
                messaggi = self.bridge.get_bacheca_paziente(self.codice) if getattr(self, "bridge", None) else []
                st.markdown("**Messaggi:**")
                if not messaggi:
                    st.info("Nessun messaggio al momento.")
                else:
                    for m in messaggi:
                        with st.container():
                            data_creazione = m.get("data_creazione") or ""
                            if isinstance(data_creazione, str) and len(data_creazione) >= 10:
                                data_creazione = data_creazione[:10]
                            st.markdown(f"**{m.get('titolo', '')}**")
                            if data_creazione:
                                st.caption(f"📅 {data_creazione}")
                            st.markdown(m.get("testo", ""))
                            st.markdown("---")
            elif vista == "questionario_compila":
                assegnazione_id = st.session_state.get("portale_assegnazione_id")
                ass = self.bridge.get_assegnazione_for_portale(assegnazione_id, self.codice) if getattr(self, "bridge", None) and assegnazione_id else None
                if not ass:
                    st.warning("Questionario non trovato o già compilato.")
                    if st.button("← Torna alla bacheca", key="back_bacheca_q"):
                        st.session_state["portale_vista"] = "bacheca"
                        if "portale_assegnazione_id" in st.session_state:
                            del st.session_state["portale_assegnazione_id"]
                        _portale_query_sync_bacheca()
                        st.rerun()
                else:
                    st.markdown(f"### 📋 {ass.get('titolo', '')}")
                    if ass.get("descrizione"):
                        st.caption(ass["descrizione"])
                    domande = self.bridge.get_domande_questionario(ass["questionario_id"]) if getattr(self, "bridge", None) else []
                    problema_checkin = ""
                    altri_checkin = []
                    is_checkin = (ass.get("titolo") or "").strip() == "Come sta oggi"
                    if is_checkin and getattr(self, "bridge", None):
                        try:
                            _pack = self.bridge.get_sintomi_checkin_paziente(self.codice) or {}
                            problema_checkin = str(_pack.get("primario") or "")
                            altri_checkin = list(_pack.get("altri") or [])
                            if not problema_checkin:
                                problema_checkin = self.bridge.get_problema_principale_paziente(self.codice) or ""
                        except Exception:
                            problema_checkin = ""
                            altri_checkin = []
                    if is_checkin and problema_checkin:
                        st.caption(f"Problema principale: **{problema_checkin}**")
                        if altri_checkin:
                            st.caption("Altri sintomi: **" + "**, **".join(altri_checkin) + "**")
                    if is_checkin:
                        from core.checkin_problema_principale import espandi_domande_checkin_portale

                        domande = espandi_domande_checkin_portale(
                            domande,
                            primario=problema_checkin,
                            altri_sintomi=altri_checkin,
                        )
                    risposte = {}
                    for d in domande:
                        testo = d.get("testo_domanda") or d.get("testo") or ""
                        tipo = d.get("tipo_risposta") or d.get("tipo") or "testo_libero"
                        opzioni = d.get("opzioni") or []
                        did = d.get("id")
                        if tipo == "testo_libero":
                            risposte[did] = st.text_area(testo, key=f"q_risp_{did}", placeholder="Scrivi qui...")
                        elif tipo == "si_no":
                            risposte[did] = st.radio(testo, ["Sì", "No"], key=f"q_risp_{did}", horizontal=True)
                        elif tipo == "scala_1_5":
                            risposte[did] = st.slider(testo, 1, 5, 3, key=f"q_risp_{did}")
                        elif tipo == "slider" and isinstance(opzioni, (list, tuple)) and len(opzioni) >= 2:
                            vmin, vmax = float(opzioni[0]), float(opzioni[1])
                            step = float(opzioni[2]) if len(opzioni) > 2 else (1.0 if vmax - vmin <= 10 else 0.1)
                            default = (vmin + vmax) / 2 if step >= 1 else vmin
                            risposte[did] = st.slider(testo, min_value=vmin, max_value=vmax, value=default, step=step, key=f"q_risp_{did}")
                        elif tipo == "slider":
                            risposte[did] = st.slider(testo, 0.0, 10.0, 5.0, 1.0, key=f"q_risp_{did}")
                        elif tipo == "scelta_singola":
                            risposte[did] = st.radio(testo, opzioni if opzioni else ["Nessuna opzione"], key=f"q_risp_{did}")
                        elif tipo == "scelta_multipla":
                            risposte[did] = st.multiselect(testo, opzioni if opzioni else [], key=f"q_risp_{did}")
                        else:
                            risposte[did] = st.text_input(testo, key=f"q_risp_{did}")
                    if st.button("Invia risposte", type="primary", key="invia_risposte_q"):
                        risposte_clean = {k: v for k, v in risposte.items() if v is not None and (v != "" if isinstance(v, str) else True)}
                        if self.bridge.salva_risposte_questionario(assegnazione_id, self.codice, risposte_clean):
                            st.success("Risposte inviate. Grazie.")
                            if "portale_assegnazione_id" in st.session_state:
                                del st.session_state["portale_assegnazione_id"]
                            st.session_state["portale_vista"] = "bacheca"
                            _portale_query_sync_bacheca()
                            st.rerun()
                        else:
                            st.error("Errore nell'invio. Riprova.")
                    if st.button("← Annulla e torna alla bacheca", key="annulla_q"):
                        st.session_state["portale_vista"] = "bacheca"
                        if "portale_assegnazione_id" in st.session_state:
                            del st.session_state["portale_assegnazione_id"]
                        _portale_query_sync_bacheca()
                        st.rerun()
            elif vista == "prenotazioni":
                st.markdown("### 📅 I tuoi appuntamenti")
                st.caption(
                    "Puoi confermare, annullare o chiedere uno spostamento ai prossimi appuntamenti. "
                    "Lo studio riceve la richiesta in Agenda (non scegli tu lo slot)."
                )
                rows = []
                if getattr(self, "bridge", None):
                    try:
                        rows = self.bridge.get_appuntamenti_portale(self.codice) or []
                    except Exception:
                        rows = []
                if not rows:
                    st.info("Nessun appuntamento registrato al momento.")
                else:
                    from datetime import datetime as _dt
                    from services.appuntamenti_store import (
                        AppuntamentoPazienteError,
                        RISPOSTA_PAZIENTE_LABEL,
                    )

                    now_s = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
                    futuri = [
                        r
                        for r in rows
                        if (r.get("inizio") or "") >= now_s and r.get("stato") != "annullato"
                    ]
                    passati = [r for r in rows if r not in futuri]
                    _stato_it = {
                        "confermato": "Confermato",
                        "da_confermare": "Da confermare",
                        "annullato": "Annullato",
                        "completato": "Completato",
                    }

                    def _fmt_data_ora(r):
                        inizio = str(r.get("inizio") or "")
                        data_l = inizio[:10] if len(inizio) >= 10 else "—"
                        ora_l = inizio[11:16] if len(inizio) >= 16 else "—"
                        try:
                            data_l = _dt.strptime(data_l, "%Y-%m-%d").strftime("%d/%m/%Y")
                        except Exception:
                            pass
                        return data_l, ora_l

                    def _azione_portale(aid, azione, nota=None):
                        try:
                            out = self.bridge.risposta_paziente_appuntamento(
                                self.codice, int(aid), azione=azione, nota=nota
                            )
                            if out:
                                st.success("Richiesta registrata. Grazie.")
                                st.rerun()
                            else:
                                st.error("Operazione non riuscita. Riprova o contatta lo studio.")
                        except AppuntamentoPazienteError as e:
                            st.error(str(e) or "Operazione non consentita.")
                        except Exception:
                            st.error("Errore temporaneo. Riprova.")

                    if futuri:
                        st.markdown("#### Prossimi")
                        for r in futuri:
                            aid = int(r["id"])
                            data_l, ora_l = _fmt_data_ora(r)
                            rip = (r.get("risposta_paziente") or "") or None
                            rip_lab = RISPOSTA_PAZIENTE_LABEL.get(rip or "", "")
                            st.markdown(
                                f"**{data_l} · {ora_l}** — "
                                f"{_stato_it.get(r.get('stato'), r.get('stato') or '—')}"
                                f"{' · ' + str(r.get('durata_minuti')) + ' min' if r.get('durata_minuti') else ''}"
                            )
                            if rip_lab:
                                st.caption(f"La tua risposta: {rip_lab}")
                            if r.get("nota_paziente") and rip == "spostamento_richiesto":
                                st.caption(f"Preferenza: {r.get('nota_paziente')}")
                            if r.get("note"):
                                st.caption(str(r.get("note")))

                            c1, c2, c3 = st.columns(3)
                            with c1:
                                if st.button(
                                    "✓ Conferma",
                                    key=f"port_conf_{aid}",
                                    width="stretch",
                                    type="primary",
                                    disabled=(rip == "confermato"),
                                ):
                                    _azione_portale(aid, "confermato")
                            with c2:
                                if st.button(
                                    "✕ Annulla",
                                    key=f"port_ann_{aid}",
                                    width="stretch",
                                ):
                                    st.session_state[f"port_confirm_ann_{aid}"] = True
                            with c3:
                                if st.button(
                                    "↻ Spostamento",
                                    key=f"port_sp_{aid}",
                                    width="stretch",
                                ):
                                    st.session_state[f"port_form_sp_{aid}"] = True

                            if st.session_state.get(f"port_confirm_ann_{aid}"):
                                st.warning("Sei sicuro di voler annullare questo appuntamento?")
                                ya, na = st.columns(2)
                                with ya:
                                    if st.button(
                                        "Sì, annulla",
                                        key=f"port_ann_yes_{aid}",
                                        width="stretch",
                                        type="primary",
                                    ):
                                        st.session_state.pop(f"port_confirm_ann_{aid}", None)
                                        _azione_portale(aid, "annullato")
                                with na:
                                    if st.button(
                                        "No, indietro",
                                        key=f"port_ann_no_{aid}",
                                        width="stretch",
                                    ):
                                        st.session_state.pop(f"port_confirm_ann_{aid}", None)
                                        st.rerun()

                            if st.session_state.get(f"port_form_sp_{aid}"):
                                with st.form(key=f"port_sp_form_{aid}"):
                                    pref = st.text_input(
                                        "Preferenza oraria o motivo (opz.)",
                                        max_chars=200,
                                        placeholder="es. preferirei il pomeriggio",
                                        key=f"port_sp_nota_{aid}",
                                    )
                                    invia, chiudi = st.columns(2)
                                    with invia:
                                        ok_sp = st.form_submit_button(
                                            "Invia richiesta",
                                            type="primary",
                                            width="stretch",
                                        )
                                    with chiudi:
                                        no_sp = st.form_submit_button(
                                            "Annulla",
                                            width="stretch",
                                        )
                                if ok_sp:
                                    st.session_state.pop(f"port_form_sp_{aid}", None)
                                    _azione_portale(
                                        aid, "spostamento_richiesto", nota=pref
                                    )
                                elif no_sp:
                                    st.session_state.pop(f"port_form_sp_{aid}", None)
                                    st.rerun()
                            st.markdown("---")
                    if passati:
                        with st.expander("Storico recente", expanded=False):
                            for r in passati:
                                data_l, ora_l = _fmt_data_ora(r)
                                rip = (r.get("risposta_paziente") or "") or None
                                extra = ""
                                if rip:
                                    extra = f" · {RISPOSTA_PAZIENTE_LABEL.get(rip, rip)}"
                                st.markdown(
                                    f"{data_l} · {ora_l} — "
                                    f"{_stato_it.get(r.get('stato'), r.get('stato') or '—')}"
                                    f"{extra}"
                                )
        else:
            # Menu principale: anagrafica, consensi (firma + PDF), bacheca; resto da config.
            funzioni = self.bridge.get_funzioni_portale_attive() if getattr(self, "bridge", None) else {}
            tiles = [
                ("anagrafica", "📋", "Dati anagrafici"),
                ("consensi", "✍️", "Consensi"),
            ]
            if funzioni.get("bacheca", True):
                tiles.append(("bacheca", "📬", "Bacheca"))
            if funzioni.get("cartella", False):
                tiles.append(("cartella", "📁", "Dati clinici"))
            if funzioni.get("prenotazioni", False):
                tiles.append(("prenotazioni", "📅", "Prenotazioni"))
            token = st.session_state.get("portale_token") or ""
            pin_ok = st.session_state.get("portale_pin_ok") or ""
            if token and pin_ok:
                base = f"?portale=1&token={quote(token)}&pin_ok={quote(pin_ok)}"
            elif token:
                base = f"?portale=1&token={quote(token)}"
            else:
                base = ""
            if base and tiles:
                st.markdown("Scegli una sezione:")
                links = "".join(
                    f'<a href="{base}&vista={v}" class="portale-app-tile">'
                    f'<span class="portale-tile-icon">{icon}</span>'
                    f'<span class="portale-tile-label">{label}</span></a>'
                    for v, icon, label in tiles
                )
                st.markdown(
                    f'<div class="portale-menu-grid-2x2">{links}</div>',
                    unsafe_allow_html=True,
                )
            elif tiles:
                st.markdown("Scegli una sezione:")
                n = len(tiles)
                for i in range(0, n, 3):
                    row = tiles[i:i + 3]
                    c1, c2, c3 = st.columns(3)
                    for col, (v, icon, label) in zip([c1, c2, c3], row):
                        with col:
                            if st.button(f"{icon} {label}", key=f"portale_btn_{v}", width='stretch'):
                                st.session_state["portale_vista"] = v
                                st.rerun()

        # Logo aNETomy in basso a destra (HTML con text-align: right)
        if logo_anetomy:
            data_uri_anetomy = _logo_as_data_uri(logo_anetomy)
            if data_uri_anetomy:
                st.markdown(
                    f'<div class="portale-footer-anetomy">'
                    f'<img src="{data_uri_anetomy}" alt="aNETomy" />'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            else:
                col_spacer, col_anetomy = st.columns([3, 1])
                with col_anetomy:
                    _logo_portale(logo_anetomy, 56, "aNETomy")
        st.markdown("---")
        st.caption("Blocca la sessione: tornerai alla schermata PIN senza uscire dal link.")
        if st.button("🔒 Blocca sessione (torna al PIN)", type="secondary", width='stretch', key="portale_esci_footer"):
            _esci_portale_torna_al_pin()
