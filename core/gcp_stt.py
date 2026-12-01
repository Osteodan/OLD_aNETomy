# -*- coding: utf-8 -*-
"""
Google Cloud Speech-to-Text — servizio centralizzato APS (Smart Dettatura).

Credenziali solo server-side (``GOOGLE_APPLICATION_CREDENTIALS`` / ADC).
Fail-closed: se non configurato, ``is_configured()`` è False e recognize rifiuta.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Chunk MediaRecorder tipici: webm/opus; wav lineare accettato come fallback.
_ENCODING_BY_EXT = {
    ".webm": "WEBM_OPUS",
    ".ogg": "OGG_OPUS",
    ".wav": "LINEAR16",
    ".flac": "FLAC",
    ".mp3": "MP3",
    ".m4a": "MP3",  # best-effort; prefer webm/wav
}


def _truthy(raw: Optional[str]) -> bool:
    return (raw or "").strip().lower() in ("1", "true", "yes", "on")


def gcp_stt_enabled_flag() -> bool:
    """Env master switch (default OFF)."""
    return _truthy(os.getenv("ANETOMY_GCP_STT_ENABLED"))


def gcp_stt_language() -> str:
    return (os.getenv("ANETOMY_GCP_STT_LANGUAGE") or "it-IT").strip() or "it-IT"


def gcp_stt_project() -> str:
    return (
        (os.getenv("ANETOMY_GCP_STT_PROJECT") or "").strip()
        or (os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
        or (os.getenv("GCLOUD_PROJECT") or "").strip()
    )


def webspeech_legacy_enabled() -> bool:
    """Optional escape hatch: force browser Web Speech even when GCP is on."""
    return _truthy(os.getenv("ANETOMY_WEBSPEECH_LEGACY"))


def resolve_stt_ui_mode(*, opt_in: bool = False) -> dict:
    """
    UI mode for Smart Colloquio / Preferenze.

    Policy:
      - GCP configurato + opt-in → ``gcp`` (mic cloud APS)
      - GCP non configurato → ``webspeech`` (browser Web Speech, prova locale;
        non richiede ``ANETOMY_WEBSPEECH_LEGACY``)
      - GCP configurato senza opt-in → ``none`` (solo digita/incolla),
        salvo escape ``ANETOMY_WEBSPEECH_LEGACY=1`` → ``webspeech``

    Adesione profilo (``opt_in``) resta indipendente da GCP server-side:
    l'utente può aderire anche senza contratto; il mic cloud compare solo
    se ``opt_in`` e servizio configurato. Senza GCP il mic locale resta
    disponibile via Web Speech.

    Returns keys:
      stt_mode: ``gcp`` | ``webspeech`` | ``none``
      dettatura_cloud_opt_in, dettatura_cloud_service_ok,
      dettatura_cloud_show, webspeech_legacy_show,
      dettatura_adesione_pending_service, dettatura_cloud_service_reason
    """
    stt = get_status()
    opted = bool(opt_in)
    configured = bool(stt.configured)
    legacy = webspeech_legacy_enabled()
    if opted and configured:
        mode = "gcp"
    elif not configured or legacy:
        # No GCP (local prove) or explicit legacy flag → browser Web Speech.
        mode = "webspeech"
    else:
        # GCP ready but user has not opted in → type/paste only.
        mode = "none"
    return {
        "stt_mode": mode,
        "dettatura_cloud_opt_in": opted,
        "dettatura_cloud_service_ok": configured,
        "dettatura_cloud_show": mode == "gcp",
        "webspeech_legacy_show": mode == "webspeech",
        # Preferenze: adesione cloud salvata ma GCP non ancora attivo.
        # Colloquio con Web Speech non nasconde il mic (webspeech ha priorità).
        "dettatura_adesione_pending_service": bool(opted and not configured),
        "dettatura_cloud_service_reason": stt.reason or "",
    }


def max_chunk_bytes() -> int:
    raw = (os.getenv("ANETOMY_GCP_STT_MAX_CHUNK_MB") or "2").replace(",", ".")
    try:
        mb = float(raw)
    except ValueError:
        mb = 2.0
    return int(max(0.25, min(mb, 10.0)) * 1024 * 1024)


def default_chunk_ms() -> int:
    """
    Durata target segmento MediaRecorder (ms) per UI Colloquio / profilo.

    Segmenti corti → meno latenza percettiva. Floor 1200 / cap 8000.
    Override: ``ANETOMY_GCP_STT_CHUNK_MS``.
    """
    raw = (os.getenv("ANETOMY_GCP_STT_CHUNK_MS") or "2000").replace(",", ".")
    try:
        ms = int(float(raw))
    except ValueError:
        ms = 2000
    return max(1200, min(ms, 8000))


def stt_model_name() -> str:
    """
    Modello Speech-to-Text v1.

    Default ``latest_short``: ottimizzato per enunciati brevi (chunk live).
    Override: ``ANETOMY_GCP_STT_MODEL``.
    """
    return (os.getenv("ANETOMY_GCP_STT_MODEL") or "latest_short").strip() or "latest_short"


# Client gRPC riutilizzato (handshake costoso a ogni chunk).
_speech_client = None


@dataclass(frozen=True)
class GcpSttStatus:
    enabled: bool
    configured: bool
    language: str
    project: str
    reason: str = ""


def credentials_path_ok() -> Tuple[bool, str]:
    """
    Verifica presenza credenziali usable.
    Accetta file ``GOOGLE_APPLICATION_CREDENTIALS`` oppure ADC già disponibile
    (Cloud Run / GCE) se ``ANETOMY_GCP_STT_ALLOW_ADC=1``.
    """
    path = (os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
    if path:
        p = Path(path)
        if p.is_file():
            return True, str(p)
        return False, f"GOOGLE_APPLICATION_CREDENTIALS non trovato: {path}"
    if _truthy(os.getenv("ANETOMY_GCP_STT_ALLOW_ADC")):
        return True, "ADC"
    return (
        False,
        "Imposta GOOGLE_APPLICATION_CREDENTIALS (JSON service account) "
        "oppure ANETOMY_GCP_STT_ALLOW_ADC=1 su ambiente GCP.",
    )


def get_status() -> GcpSttStatus:
    lang = gcp_stt_language()
    project = gcp_stt_project()
    if not gcp_stt_enabled_flag():
        return GcpSttStatus(
            enabled=False,
            configured=False,
            language=lang,
            project=project,
            reason="ANETOMY_GCP_STT_ENABLED non attivo (fail-closed).",
        )
    ok_cred, cred_msg = credentials_path_ok()
    if not ok_cred:
        return GcpSttStatus(
            enabled=True,
            configured=False,
            language=lang,
            project=project,
            reason=cred_msg,
        )
    # Project opzionale per client recognize (ADC/file bastano); utile in log.
    return GcpSttStatus(
        enabled=True,
        configured=True,
        language=lang,
        project=project,
        reason=f"ok ({cred_msg})",
    )


def is_configured() -> bool:
    return get_status().configured


def _guess_encoding(filename: str, content_type: Optional[str] = None) -> str:
    name = (filename or "").strip().lower()
    ct = (content_type or "").strip().lower()
    for ext, enc in _ENCODING_BY_EXT.items():
        if name.endswith(ext):
            return enc
    if "webm" in ct:
        return "WEBM_OPUS"
    if "ogg" in ct:
        return "OGG_OPUS"
    if "wav" in ct or "wave" in ct:
        return "LINEAR16"
    if "flac" in ct:
        return "FLAC"
    if "mpeg" in ct or "mp3" in ct:
        return "MP3"
    # Default MediaRecorder Chrome
    return "WEBM_OPUS"


def recognize_audio_bytes(
    raw: bytes,
    *,
    filename: str = "chunk.webm",
    content_type: Optional[str] = None,
) -> str:
    """
    Recognize sincrono (chunk corto). Solleva ValueError/RuntimeError con messaggio IT.
    Non persiste audio.
    """
    status = get_status()
    if not status.configured:
        raise RuntimeError(
            status.reason
            or "Dettatura cloud non configurata sul server (fail-closed)."
        )
    if not raw:
        raise ValueError("Audio vuoto.")
    hard = max_chunk_bytes()
    if len(raw) > hard:
        raise ValueError(
            f"Chunk audio troppo grande ({len(raw)} byte; limite {hard})."
        )

    try:
        from google.cloud import speech_v1 as speech
    except ImportError as exc:
        raise RuntimeError(
            "Pacchetto google-cloud-speech assente. "
            "Sul VPS: pip install google-cloud-speech"
        ) from exc

    encoding_name = _guess_encoding(filename, content_type)
    encoding = getattr(
        speech.RecognitionConfig.AudioEncoding,
        encoding_name,
        speech.RecognitionConfig.AudioEncoding.WEBM_OPUS,
    )

    client = _get_speech_client(speech)
    config_kwargs = {
        "encoding": encoding,
        "language_code": status.language,
        "enable_automatic_punctuation": True,
        "model": stt_model_name(),
    }
    # LINEAR16 richiede sample rate se noto; MediaRecorder webm no.
    if encoding_name == "LINEAR16":
        try:
            rate = int((os.getenv("ANETOMY_GCP_STT_SAMPLE_RATE") or "16000").strip())
        except ValueError:
            rate = 16000
        config_kwargs["sample_rate_hertz"] = rate

    config = speech.RecognitionConfig(**config_kwargs)
    audio = speech.RecognitionAudio(content=raw)
    try:
        response = client.recognize(config=config, audio=audio)
    except Exception as exc:
        logger.warning("GCP STT recognize failed: %s", exc)
        raise RuntimeError(f"Trascrizione cloud non riuscita: {exc}") from exc

    parts = []
    for result in response.results or []:
        alts = result.alternatives
        if alts:
            t = (alts[0].transcript or "").strip()
            if t:
                parts.append(t)
    return " ".join(parts).strip()


def _get_speech_client(speech_mod):
    """Riusa un solo SpeechClient per processo (meno latenza per chunk)."""
    global _speech_client
    if _speech_client is None:
        _speech_client = speech_mod.SpeechClient()
    return _speech_client


def reset_speech_client_for_tests() -> None:
    """Solo test: azzera il client cached."""
    global _speech_client
    _speech_client = None
