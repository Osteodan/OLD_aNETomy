"""Estrazione testo da file trascrizione (ASR / sottotitoli) — senza Streamlit."""
from __future__ import annotations

import re
from typing import List, Optional, Union


ALLOWED_EXTENSIONS = (".txt", ".md", ".srt", ".vtt", ".webvtt")
# MIME espliciti: su Windows/Chrome un .txt arriva spesso come text/plain;
# Streamlit mostra «text/plain files are not allowed» se type= ha solo estensioni
# e il drop avviene su un uploader audio-only (o senza MIME testo).
TEXT_UPLOAD_MIME_TYPES = (
    "text/plain",
    "text/markdown",
    "text/x-markdown",
    "text/vtt",
    "application/x-subrip",
)
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB

# UX condivisa Smart HTML + Clinica Streamlit (stessa impostazione di acquisizione testo).
FILE_TRASCRIZIONE_LABEL_IT = "File trascrizione testo (opz.)"
FILE_TRASCRIZIONE_HELP_IT = (
    "Solo testo: .txt, .md, .srt, .vtt / .webvtt. Max 2 MB. "
    "Il file non viene archiviato."
)


def streamlit_text_upload_types() -> List[str]:
    """Valori per ``st.file_uploader(type=…)``: estensioni + MIME testo."""
    exts = [ext.lstrip(".") for ext in ALLOWED_EXTENSIONS]
    return list(dict.fromkeys([*exts, *TEXT_UPLOAD_MIME_TYPES]))


def html_text_accept_attr() -> str:
    """Attributo HTML ``accept`` per ``<input type=file>`` (Smart Colloquio)."""
    parts: List[str] = list(ALLOWED_EXTENSIONS)
    parts.extend(TEXT_UPLOAD_MIME_TYPES)
    return ",".join(parts)

def is_text_transcript_filename(nome_file: Optional[str]) -> bool:
    name_l = (nome_file or "").lower().strip()
    return bool(name_l) and name_l.endswith(ALLOWED_EXTENSIONS)


def decode_bytes_trascrizione(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def srt_vtt_to_plain(text: str) -> str:
    """Estrae il testo da .srt / .vtt rimuovendo indici cue e righe timestamp."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if text.upper().startswith("WEBVTT"):
        text = re.sub(r"^WEBVTT\s*", "", text, flags=re.I).lstrip("\n")
    blocks = re.split(r"\n\s*\n+", text)
    ts_pattern = re.compile(r"^\s*\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s+-->\s+")
    out_chunks = []
    for block in blocks:
        lines = [ln.rstrip() for ln in block.split("\n")]
        if not lines:
            continue
        if lines[0].strip().upper().startswith("NOTE"):
            continue
        idx = 0
        if lines[0].strip().isdigit():
            idx = 1
        if idx >= len(lines):
            continue
        if ts_pattern.match(lines[idx]):
            idx += 1
        body = lines[idx:]
        cleaned = []
        for b in body:
            if ts_pattern.match(b.strip()):
                continue
            b = re.sub(r"<[^>]+>", "", b)
            if b.strip():
                cleaned.append(b)
        if cleaned:
            out_chunks.append("\n".join(cleaned))
    return "\n\n".join(out_chunks).strip()


def plain_trascrizione_da_upload(nome_file: str, raw: bytes) -> str:
    """Come in Clinica: testo da .txt/.md oppure plain da .srt/.vtt."""
    if raw is None:
        return ""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"File troppo grande (max {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)."
        )
    name_l = (nome_file or "").lower().strip()
    if name_l and not name_l.endswith(ALLOWED_EXTENSIONS):
        raise ValueError(
            "Formato non supportato. Usa .txt, .md, .srt, .vtt o .webvtt."
        )
    text = decode_bytes_trascrizione(raw)
    if name_l.endswith((".srt", ".vtt", ".webvtt")):
        return srt_vtt_to_plain(text)
    return (text or "").strip()


def resolve_testo_colloquio(
    *,
    testo_manuale: Optional[str],
    nome_file: Optional[str],
    raw: Optional[bytes],
    audio_nome: Optional[str] = None,
    audio_raw: Optional[bytes] = None,
    api_key: Optional[str] = None,
    user_id: Optional[Union[int, str]] = None,
) -> str:
    """
    Priorità: audio ASR (se abilitato e presente) → file testo → testo digitato/incollato.

    Se il textarea ha già testo sostanziale **e** c'è anche audio, si preferisce il testo
    (evita seconda ASR dopo «Trascrivi → testo grezzo» se il file resta selezionato).
    L'audio non viene persistito: solo la trascrizione diventa testo grezzo.
    ``api_key`` / ``user_id`` allineano ASR alla stessa risoluzione delle analisi SOAP.
    """
    manuale = (testo_manuale or "").strip()
    if audio_raw:
        # Anti doppia chiamata: testo già popolato da preview ASR → non ritrascrivere.
        if len(manuale) >= 80:
            return manuale
        from core.colloquio_asr import colloquio_asr_enabled, transcribe_audio_bytes

        if not colloquio_asr_enabled():
            raise ValueError(
                "Import audio ASR disattivato "
                "(imposta ANETOMY_COLLOQUIO_ASR=1 e riavvia)."
            )
        plain_au = transcribe_audio_bytes(
            audio_raw,
            audio_nome or "colloquio.m4a",
            api_key=api_key,
            user_id=user_id,
        )
        if (plain_au or "").strip():
            return plain_au.strip()
        raise ValueError("Trascrizione audio vuota.")
    if raw:
        plain = plain_trascrizione_da_upload(nome_file or "upload.txt", raw)
        if plain.strip():
            return plain.strip()
    return manuale
