"""UI Streamlit: lettura barcode/QR e OCR da foto per precompilare campi anagrafici."""
import streamlit as st

from core.barcode_scan import decodifica_barcode_immagine, estrai_prefill_da_codici, lettore_barcode_disponibile
from core.ocr_tessera import estrai_campi_da_testo_ocr, ocr_disponibile, ocr_immagine_tessera


def render_lettore_barcode_tessera(
    *,
    key_prefix: str = "lettore_ts",
    session_key_cf: str = "nuovo_paz_cf",
) -> None:
    """Compat: delega al lettore unificato (barcode + OCR)."""
    render_lettore_import_tessera(
        key_prefix=key_prefix,
        session_key_cf=session_key_cf,
    )


def render_lettore_import_tessera(
    *,
    key_prefix: str = "lettore_ts",
    session_key_cf: str = "nuovo_paz_cf",
    session_key_nome: str = "nuovo_paz_nome",
    session_key_cognome: str = "nuovo_paz_cognome",
    session_key_data: str = "nuovo_paz_data_nascita",
) -> None:
    """
    Expander: tab Barcode e tab OCR (testo stampato sulla tessera).
    """
    barcode_ok = lettore_barcode_disponibile()
    ocr_ok = ocr_disponibile()
    if not barcode_ok and not ocr_ok:
        st.warning(
            "Import da foto non disponibile: installa **zxing-cpp** e **rapidocr-onnxruntime** "
            "(`pip install zxing-cpp rapidocr-onnxruntime`)."
        )
        return

    with st.expander("📷 Import da tessera (foto)", expanded=False):
        st.caption(
            "Inquadra la tessera **piatta**, con **luce uniforme** (evita riflessi sul barcode). "
            "Usa **Testo (OCR)** per cognome, nome, CF e date stampate; **Codice a barre** solo per il payload nel barcode."
        )
        tab_bc, tab_ocr = st.tabs(["Codice a barre / QR", "Testo (OCR)"])

        with tab_bc:
            if not barcode_ok:
                st.info("Installa **zxing-cpp** per usare questa scheda.")
            else:
                st.caption("Utile quando il codice è leggibile senza riflessi.")
                _tab_cam_up(
                    key_prefix,
                    f"{key_prefix}_bc",
                    "Decodifica barcode",
                    _run_barcode,
                    session_key_cf,
                    None,
                    None,
                    None,
                )

        with tab_ocr:
            if not ocr_ok:
                st.info("Installa **rapidocr-onnxruntime** per leggere i dati stampati.")
            else:
                st.caption(
                    "Legge **nome**, **cognome**, **codice fiscale**, **date** e **numero tessera** dal testo stampato. "
                    "Verifica sempre i campi prima di salvare."
                )
                _tab_cam_up(
                    key_prefix,
                    f"{key_prefix}_ocr",
                    "Leggi testo (OCR)",
                    _run_ocr,
                    session_key_cf,
                    session_key_nome,
                    session_key_cognome,
                    session_key_data,
                )


def _tab_cam_up(
    key_prefix: str,
    tab_key: str,
    label_btn: str,
    runner,
    session_key_cf: str,
    session_key_nome: str | None,
    session_key_cognome: str | None,
    session_key_data: str | None,
) -> None:
    t_cam, t_up = st.tabs(["Webcam", "Carica immagine"])
    with t_cam:
        shot = st.camera_input(
            "Foto tessera",
            key=f"{tab_key}_cam",
            label_visibility="collapsed",
        )
        if shot and st.button(label_btn, key=f"{tab_key}_dec_cam", type="primary"):
            runner(
                shot,
                key_prefix,
                session_key_cf,
                session_key_nome,
                session_key_cognome,
                session_key_data,
            )
    with t_up:
        up = st.file_uploader(
            "Immagine (PNG/JPG)",
            type=["png", "jpg", "jpeg", "webp"],
            key=f"{tab_key}_up",
        )
        if up and st.button(label_btn, key=f"{tab_key}_dec_up", type="primary"):
            runner(
                up,
                key_prefix,
                session_key_cf,
                session_key_nome,
                session_key_cognome,
                session_key_data,
            )


def _run_barcode(
    img,
    key_prefix: str,
    session_key_cf: str,
    _n,
    _c,
    _d,
) -> None:
    try:
        decoded = decodifica_barcode_immagine(img)
    except ImportError as e:
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"Errore decodifica: {e}")
        return

    if not decoded:
        st.warning(
            "Nessun codice rilevato. Prova **luce più diffusa**, meno riflessi, "
            "e la scheda **Testo (OCR)** per i dati stampati."
        )
        return

    lines = [f"**{d['type']}**: `{d['data']}`" for d in decoded]
    st.success("Codice/i rilevato/i:\n" + "\n".join(lines))

    prefill = estrai_prefill_da_codici(decoded)
    if prefill.get("codice_fiscale"):
        st.session_state[session_key_cf] = prefill["codice_fiscale"]
        st.info("Codice fiscale applicato al modulo sotto.")
    if prefill.get("numero_tessera"):
        st.session_state[f"{key_prefix}_ultimo_numero_tessera"] = prefill["numero_tessera"]
        st.info(f"Numero tessera: `{prefill['numero_tessera']}`")
    if not prefill.get("codice_fiscale") and not prefill.get("numero_tessera"):
        st.caption("Prova la scheda **Testo (OCR)** per leggere CF e anagrafica stampati.")
    st.rerun()


def _run_ocr(
    img,
    key_prefix: str,
    session_key_cf: str,
    session_key_nome: str | None,
    session_key_cognome: str | None,
    session_key_data: str | None,
) -> None:
    try:
        with st.spinner("OCR in corso (primo avvio può scaricare i modelli)…"):
            testo, ordered = ocr_immagine_tessera(img)
    except ImportError as e:
        st.error(str(e))
        return
    except Exception as e:
        st.error(f"Errore OCR: {e}")
        return

    if not testo.strip():
        st.warning("Nessun testo rilevato. Meglio fuoco, luce uniforme, tessera intera nell'inquadratura.")
        return

    campi = estrai_campi_da_testo_ocr(testo, ordered)
    if not campi:
        st.warning(
            "Testo acquisito ma nessun campo riconosciuto automaticamente. "
            "Riprova con una foto più nitida."
        )
        return

    parti = []
    if campi.get("cognome") and session_key_cognome:
        st.session_state[session_key_cognome] = campi["cognome"]
        parti.append("cognome")
    if campi.get("nome") and session_key_nome:
        st.session_state[session_key_nome] = campi["nome"]
        parti.append("nome")
    if campi.get("codice_fiscale"):
        st.session_state[session_key_cf] = campi["codice_fiscale"]
        parti.append("codice fiscale")
    if campi.get("data_nascita") and session_key_data:
        st.session_state[session_key_data] = campi["data_nascita"]
        parti.append("data di nascita")
    if campi.get("numero_tessera"):
        st.session_state[f"{key_prefix}_ultimo_numero_tessera"] = campi["numero_tessera"]
        parti.append("numero tessera")
    if campi.get("scadenza_tessera"):
        st.caption(f"Scadenza tessera (solo informativa): **{campi['scadenza_tessera']}**")

    if parti:
        st.success(
            "Campi proposti (verifica prima di salvare): **"
            + "**, **".join(parti)
            + "**."
        )
    else:
        st.info("Nessun campo mappato ai box del modulo; vedi testo grezzo.")
    st.rerun()
