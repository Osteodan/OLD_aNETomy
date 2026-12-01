"""Decodifica barcode 1D/2D e QR da immagini (es. tessera TEAM, etichette). Usa zxing-cpp (portabile su Windows)."""
from __future__ import annotations

import re
from typing import Any

try:
    import zxingcpp
except ImportError:
    zxingcpp = None

_CF_RE = re.compile(r"^[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z]$", re.IGNORECASE)


def lettore_barcode_disponibile() -> bool:
    return zxingcpp is not None


def _pil_da_streamlit_o_pil(image: Any):
    from PIL import Image
    import numpy as np

    if image is None:
        return None
    if isinstance(image, Image.Image):
        im = image
    elif hasattr(image, "read"):
        image.seek(0)
        im = Image.open(image)
    else:
        arr = np.asarray(image)
        im = Image.fromarray(arr)
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    return im


def decodifica_barcode_immagine(image: Any) -> list[dict[str, str]]:
    """
    Decodifica tutti i codici presenti (Code128, QR, EAN, DataMatrix, ecc.).

    image: PIL.Image, numpy array, oggetto da st.camera_input / file_uploader
    """
    if not lettore_barcode_disponibile():
        raise ImportError("Installa zxing-cpp: pip install zxing-cpp")
    pil = _pil_da_streamlit_o_pil(image)
    if pil is None:
        return []
    results = zxingcpp.read_barcodes(pil)
    out: list[dict[str, str]] = []
    for b in results:
        if not b.valid:
            continue
        fmt = str(b.format).replace("BarcodeFormat.", "").replace("::", "_")
        text = (b.text or "").strip()
        if text:
            out.append({"type": fmt, "data": text})
    return out


def estrai_prefill_da_codici(decoded: list[dict[str, str]]) -> dict[str, str]:
    """
    Da stringhe lette prova a ricavare CF e numero tessera (solo euristiche).

    Il barcode sulla TEAM spesso contiene solo il numero tessera; il **codice fiscale**
    stampato non è sempre nel barcode: va letto o digitato.
    """
    prefill: dict[str, str] = {}
    for item in decoded:
        s = (item.get("data") or "").strip()
        if not s:
            continue
        su = s.upper().replace(" ", "")
        if _CF_RE.match(su):
            prefill["codice_fiscale"] = su
        elif s.isdigit() and len(s) >= 15:
            prefill["numero_tessera"] = s
    return prefill
