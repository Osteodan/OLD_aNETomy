"""OCR locale per dati stampati su tessera TEAM / documenti (RapidOCR + euristiche)."""
from __future__ import annotations

import re
from typing import Any

import numpy as np

try:
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    RapidOCR = None

_OCR_ENGINE: RapidOCR | None = None

_CF_RE = re.compile(
    r"[A-Z]{6}[0-9]{2}[A-Z][0-9]{2}[A-Z][0-9]{3}[A-Z]",
    re.IGNORECASE,
)
_DATA_RE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_SKIP_LINE = re.compile(
    r"(TESSERA|EUROPEA|ASSICURAZIONE|MALATTIA|COGNOME|NOME|DATA\s+DI\s+NASCITA|"
    r"NUMERO\s+IDENTIFICAZIONE|ISTITUZIONE|SCADENZA|SSN|MIN\s+SALUTE)",
    re.IGNORECASE,
)


def ocr_disponibile() -> bool:
    return RapidOCR is not None


def _engine() -> RapidOCR:
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        if RapidOCR is None:
            raise ImportError("Installa rapidocr-onnxruntime")
        _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _pil_rgb(image: Any):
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
        im = Image.fromarray(np.asarray(image))
    return im.convert("RGB")


def _preprocess(rgb: "Any") -> "Any":
    """Contrasto e ridimensionamento leggeri per migliorare lettura su foto."""
    import cv2
    import numpy as np

    arr = np.array(rgb)
    h, w = arr.shape[:2]
    if max(h, w) < 900:
        s = 900 / max(h, w)
        arr = cv2.resize(arr, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)


def ocr_immagine_tessera(image: Any) -> tuple[str, list[tuple[float, str]]]:
    """
    Esegue OCR e restituisce testo completo e righe ordinate per posizione verticale (alto → basso).
    """
    pil = _pil_rgb(image)
    if pil is None:
        return "", []
    arr = _preprocess(pil)
    result, _ = _engine()(arr)
    if not result:
        return "", []
    ordered: list[tuple[float, str]] = []
    for row in result:
        if len(row) < 2:
            continue
        box, text = row[0], str(row[1]).strip()
        if not text:
            continue
        try:
            ys = [float(p[1]) for p in box]
            yc = sum(ys) / len(ys)
        except (TypeError, ValueError, IndexError):
            yc = 0.0
        ordered.append((yc, text))
    ordered.sort(key=lambda x: x[0])
    lines = [t for _, t in ordered]
    return "\n".join(lines), ordered


def _cf_da_testo(s: str) -> str | None:
    compact = re.sub(r"\s+", "", s.upper())
    m = _CF_RE.search(compact)
    return m.group(0).upper() if m else None


def _date_iso(ddmmyyyy: str) -> str:
    d, m, y = ddmmyyyy.split("/")
    return f"{y}-{m}-{d}"


def _estrai_nome_cognome(righe: list[str]) -> tuple[str | None, str | None]:
    candidati: list[str] = []
    for raw in righe:
        t = raw.strip()
        if len(t) < 2 or len(t) > 48:
            continue
        if _DATA_RE.search(t) or _CF_RE.search(re.sub(r"\s+", "", t.upper())):
            continue
        if re.search(r"\d{12,}", re.sub(r"\s+", "", t)):
            continue
        if _SKIP_LINE.search(t):
            continue
        if not re.match(r"^[A-Za-zÀ-ÿ'’\s\-]+$", t):
            continue
        u = t.upper()
        if u in {"IT"}:
            continue
        candidati.append(t.strip().title())
    if len(candidati) >= 2:
        return candidati[0], candidati[1]
    if len(candidati) == 1:
        return candidati[0], None
    return None, None


def estrai_campi_da_testo_ocr(testo: str, righe_ord: list[tuple[float, str]] | None = None) -> dict[str, str]:
    """
    Da testo OCR prova a ricavare CF, data nascita (YYYY-MM-DD), numero tessera, cognome, nome.
    Le euristiche possono sbagliare: l'utente deve controllare.
    """
    out: dict[str, str] = {}
    if not testo or not testo.strip():
        return out
    cf = _cf_da_testo(testo)
    if cf:
        out["codice_fiscale"] = cf

    dates = _DATA_RE.findall(testo)
    seen_y: dict[str, int] = {}
    for d in dates:
        parts = d.split("/")
        y = int(parts[2])
        seen_y[d] = y
    for d, y in seen_y.items():
        if 1920 <= y <= 2015:
            out.setdefault("data_nascita", _date_iso(d))
        elif 2020 <= y <= 2045:
            out.setdefault("scadenza_tessera", d)

    compact_digits = re.sub(r"\D", "", testo)
    for m in re.finditer(r"8\d{19,21}", compact_digits):
        chunk = m.group(0)
        if len(chunk) >= 18:
            out.setdefault("numero_tessera", chunk[:20])
            break
    if "numero_tessera" not in out:
        longn = re.findall(r"\d{18,22}", compact_digits)
        if longn:
            out["numero_tessera"] = max(longn, key=len)

    righe = [t for _, t in righe_ord] if righe_ord else [ln.strip() for ln in testo.splitlines() if ln.strip()]
    cog, nom = _estrai_nome_cognome(righe)
    if cog:
        out["cognome"] = cog
    if nom:
        out["nome"] = nom
    return out
