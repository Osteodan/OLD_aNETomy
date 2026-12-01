"""
Regole di sicurezza per upload documenti clinici (laboratorio / radiologia).

Principio: il client deve ritagliare o redigere nome, cognome e data di nascita **prima**
dell'invio; il server applica controlli strutturali (tipo, dimensione, magic bytes) e
può rifiutare file sospetti. Difesa in profondità: niente sostituto della redazione lato client.
"""
from __future__ import annotations

import os
from typing import Final, Optional, Tuple

# Estensioni ammesse sul disco (derivate da content-type / magic)
ALLOWED_EXTENSIONS: Final[frozenset[str]] = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp"})

_DEFAULT_MAX_MB = 15


def max_upload_bytes() -> int:
    raw = os.getenv("CLINICAL_UPLOAD_MAX_MB", str(_DEFAULT_MAX_MB)).strip()
    try:
        mb = max(1, min(50, int(raw)))
    except ValueError:
        mb = _DEFAULT_MAX_MB
    return mb * 1024 * 1024


def sniff_content_type(data: bytes) -> Optional[str]:
    """Rileva MIME da magic bytes; None se non riconosciuto."""
    if len(data) < 12:
        return None
    if data[:4] == b"%PDF":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def extension_for_mime(mime: str) -> str:
    return {
        "application/pdf": ".pdf",
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
    }.get(mime, "")


def validate_clinical_upload(
    data: bytes,
    *,
    declared_content_type: Optional[str],
) -> Tuple[bool, str, str]:
    """
    Returns:
        (ok, mime_rilevato_o_vuoto, messaggio_errore)
    """
    max_b = max_upload_bytes()
    if len(data) > max_b:
        return False, "", f"File troppo grande (max {max_b // (1024 * 1024)} MB)"
    if len(data) < 16:
        return False, "", "File troppo piccolo o vuoto"

    sniffed = sniff_content_type(data)
    if not sniffed:
        return False, "", "Formato non ammesso (solo PDF o immagine PNG/JPEG/WebP)"

    if declared_content_type:
        d = declared_content_type.split(";")[0].strip().lower()
        allowed_declared = {
            "application/pdf",
            "image/png",
            "image/jpeg",
            "image/webp",
        }
        if d in allowed_declared and d != sniffed:
            # Content-Type dichiarato coerente con famiglia ma diverso sniff (es. jpg vs jpeg)
            if not (d.startswith("image/") and sniffed.startswith("image/")):
                return False, sniffed, "Content-Type non coerente con il contenuto reale"

    return True, sniffed, ""
