"""
Whisper locale per ASR colloquio (live chunk + upload).

Dipendenza opzionale: ``faster-whisper`` (preferito) oppure ``openai-whisper``.
Se assente → errore chiaro con hint ``pip install faster-whisper``.

Privacy: audio ephemeral in RAM/temp; nessun BLOB a lungo termine.

Lingua: sempre forzata a italiano (``it`` / task=transcribe). Mai auto-detect —
il decode unconstrained produce mix EN/IT/ES/CJK tipici su chunk mic rumorosi.

Default modello: ``small`` (``base`` troppo debole su dialogo clinico IT).
Override: ``ANETOMY_WHISPER_MODEL=tiny|base|small|medium|…``.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

WHISPER_INSTALL_HINT = (
    "Whisper locale non installato. "
    "Esegui: pip install faster-whisper "
    "(alternativa: pip install openai-whisper). "
    "Poi riavvia Gate/Smart/Clinica."
)

# Default prodotto: small (~500MB download una tantum). base è troppo debole
# su italiano clinico (garbling fonetico tipo «fadiglio»/«massighi»).
DEFAULT_WHISPER_MODEL_SIZE = "small"

# Prompt iniziale generico (corpus MSK/ORL) — bias lessicale, NON patient-specific.
# Whisper lo usa come contesto di decode; termini ricorrenti in colloqui osteopatici.
WHISPER_IT_CLINICAL_INITIAL_PROMPT = (
    "Colloquio clinico in italiano. Terminologia frequente: dolore, rigidità, "
    "limitazione, orecchio, trago, mandibola, articolazione temporomandibolare, "
    "ATM, masticazione, bruxismo, digrignamento, cefalea, emicrania, "
    "emicranico, metà faccia, cervicale, collo, lombare, schiena, ginocchio, "
    "spalla, anca, caviglia, piede, parestesia, formicolio, antinfiammatorio, "
    "FANS, fisioterapia, ortopedico, risonanza, infiltrazione, osteopata, "
    "intervento, protesi, frattura, trauma, distorsione."
)

# Decode: beam >1 migliora IT clinico; temperature 0 riduce inventiva fonetica.
DEFAULT_BEAM_SIZE = 5
DEFAULT_TEMPERATURE = 0.0
DEFAULT_NO_SPEECH_THRESHOLD = 0.6

# Container tipici MediaRecorder / upload che openai-whisper decodifica male
# se passati grezzi → convertire a wav 16 kHz mono via ffmpeg.
_CONVERT_SUFFIXES = frozenset({".webm", ".ogg", ".opus", ".mp4", ".m4a", ".mpeg", ".mpga"})

# Script non-latini: marker di drift multilingual / allucinazione.
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_GREEK_RE = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff]")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04ff]")

_model_lock = threading.Lock()
_cached_model: Any = None
_cached_backend: Optional[str] = None
_cached_key: Optional[Tuple[str, str, str]] = None


def whisper_install_hint() -> str:
    return WHISPER_INSTALL_HINT


def whisper_model_size() -> str:
    raw = (os.getenv("ANETOMY_WHISPER_MODEL") or "").strip().lower()
    if raw:
        return raw
    try:
        from core.config import Config

        return (
            getattr(Config, "WHISPER_MODEL_SIZE", None) or DEFAULT_WHISPER_MODEL_SIZE
        ).strip().lower()
    except Exception:
        return DEFAULT_WHISPER_MODEL_SIZE


def whisper_initial_prompt() -> str:
    """
    Prompt iniziale IT clinico (override via ``ANETOMY_WHISPER_INITIAL_PROMPT``).

    Stringa vuota env → disabilita il prompt. Default = lessico MSK/ORL generico.
    """
    if "ANETOMY_WHISPER_INITIAL_PROMPT" in os.environ:
        return (os.environ.get("ANETOMY_WHISPER_INITIAL_PROMPT") or "").strip()
    try:
        from core.config import Config

        cfg = getattr(Config, "WHISPER_INITIAL_PROMPT", None)
        if cfg is not None:
            return str(cfg).strip()
    except Exception:
        pass
    return WHISPER_IT_CLINICAL_INITIAL_PROMPT


def normalize_whisper_language(raw: Optional[str]) -> str:
    """
    ISO code per Whisper (sempre italiano salvo override esplicito valido).

    ``auto`` / ``detect`` / vuoto → ``it`` (mai auto-detect: drift multilingual).
    Accetta anche ``italian`` → ``it``.
    """
    s = (raw or "").strip().lower().replace("_", "-")
    if not s or s in ("auto", "detect", "none", "multilingual", "multi"):
        return "it"
    if s in ("italian", "italiano", "it-it"):
        return "it"
    # Alias comuni → ISO
    aliases = {
        "en": "en",
        "english": "en",
        "es": "es",
        "spanish": "es",
        "fr": "fr",
        "french": "fr",
        "de": "de",
        "german": "de",
    }
    if s in aliases:
        return aliases[s]
    # Già ISO-ish (2–3 lettere)
    if re.fullmatch(r"[a-z]{2,3}", s):
        return s
    return "it"


def whisper_language() -> str:
    raw = (os.getenv("ANETOMY_WHISPER_LANGUAGE") or "").strip().lower()
    if raw:
        return normalize_whisper_language(raw)
    try:
        from core.config import Config

        return normalize_whisper_language(
            getattr(Config, "WHISPER_LANGUAGE", None) or "it"
        )
    except Exception:
        return "it"


def whisper_device() -> str:
    """``auto`` | ``cpu`` | ``cuda``."""
    raw = (os.getenv("ANETOMY_WHISPER_DEVICE") or "").strip().lower()
    if raw:
        return raw
    try:
        from core.config import Config

        return (getattr(Config, "WHISPER_DEVICE", None) or "auto").strip().lower()
    except Exception:
        return "auto"


def _resolve_device_and_compute() -> Tuple[str, str]:
    """Ritorna (device, compute_type) per faster-whisper."""
    pref = whisper_device()
    if pref == "cpu":
        return "cpu", "int8"
    if pref == "cuda":
        return "cuda", "float16"
    # auto
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            return "cuda", "float16"
    except Exception:
        pass
    return "cpu", "int8"


def whisper_backend_available() -> Optional[str]:
    """
    ``faster-whisper`` | ``openai-whisper`` | None.
    Non carica il modello; solo import check.
    """
    try:
        import faster_whisper  # noqa: F401

        return "faster-whisper"
    except Exception:
        pass
    try:
        import whisper  # noqa: F401

        return "openai-whisper"
    except Exception:
        return None


def reset_whisper_model_cache() -> None:
    """Per test: scarica il singleton in-process."""
    global _cached_model, _cached_backend, _cached_key
    with _model_lock:
        _cached_model = None
        _cached_backend = None
        _cached_key = None


def _whisper_decode_kwargs(lang: str, *, backend: str) -> Dict[str, Any]:
    """
    Parametri di decode condivisi (faster-whisper / openai-whisper).

    - language forzata, task=transcribe
    - initial_prompt lessico clinico IT (se non disabilitato)
    - beam_size / temperature / no_speech_threshold
    - condition_on_previous_text=False (evita drift su chunk live)
    """
    prompt = whisper_initial_prompt()
    kw: Dict[str, Any] = {
        "language": lang,
        "task": "transcribe",
        "beam_size": DEFAULT_BEAM_SIZE,
        "temperature": DEFAULT_TEMPERATURE,
        "condition_on_previous_text": False,
        "no_speech_threshold": DEFAULT_NO_SPEECH_THRESHOLD,
    }
    if prompt:
        kw["initial_prompt"] = prompt
    if backend == "faster-whisper":
        kw["vad_filter"] = True
    else:
        # openai-whisper: fp16=False su CPU tipico
        kw["fp16"] = False
    return kw


def _transcribe_with_kwargs(model, audio_path: str, kw: Dict[str, Any]):
    """Chiama model.transcribe togliendo kwargs non supportati da build vecchie."""
    attempt = dict(kw)
    optional_drop_order = (
        "initial_prompt",
        "condition_on_previous_text",
        "no_speech_threshold",
        "beam_size",
        "temperature",
        "vad_filter",
        "fp16",
    )
    last_exc: Optional[TypeError] = None
    for _ in range(len(optional_drop_order) + 1):
        try:
            return model.transcribe(audio_path, **attempt)
        except TypeError as exc:
            last_exc = exc
            dropped = False
            for key in optional_drop_order:
                if key in attempt:
                    attempt.pop(key, None)
                    dropped = True
                    break
            if not dropped:
                raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Whisper transcribe fallita senza TypeError.")


def _load_model():
    global _cached_model, _cached_backend, _cached_key
    size = whisper_model_size() or DEFAULT_WHISPER_MODEL_SIZE
    device_pref = whisper_device() or "auto"
    lang = whisper_language() or "it"
    key = (size, device_pref, lang)
    with _model_lock:
        if _cached_model is not None and _cached_key == key:
            return _cached_model, _cached_backend
        backend = whisper_backend_available()
        if backend is None:
            raise RuntimeError(WHISPER_INSTALL_HINT)
        if backend == "faster-whisper":
            from faster_whisper import WhisperModel

            device, compute = _resolve_device_and_compute()
            if device_pref == "cpu":
                device, compute = "cpu", "int8"
            elif device_pref == "cuda":
                device, compute = "cuda", "float16"
            logger.info(
                "Whisper load faster-whisper model=%s device=%s compute=%s lang=%s",
                size,
                device,
                compute,
                lang,
            )
            model = WhisperModel(size, device=device, compute_type=compute)
        else:
            import whisper

            device = "cpu"
            if device_pref == "cuda":
                device = "cuda"
            elif device_pref == "auto":
                try:
                    import torch

                    if torch.cuda.is_available():
                        device = "cuda"
                except Exception:
                    pass
            logger.info(
                "Whisper load openai-whisper model=%s device=%s lang=%s",
                size,
                device,
                lang,
            )
            model = whisper.load_model(size, device=device)
        _cached_model = model
        _cached_backend = backend
        _cached_key = key
        return model, backend


def _suffix_for_filename(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext in (".webm", ".wav", ".mp3", ".m4a", ".ogg", ".mpeg", ".mpga", ".mp4", ".opus"):
        return ext
    return ".webm"


def _ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _maybe_convert_to_wav16k(
    src_path: str,
    filename: str,
    *,
    progress_callback=None,
) -> Tuple[str, bool]:
    """
    webm/ogg/mp4/… → wav PCM 16 kHz mono (openai-whisper + chunk mic).

    Ritorna (path_da_usare, converted). Se ffmpeg assente/fallisce → path originale.
    """
    suffix = Path(filename or src_path).suffix.lower()
    if suffix not in _CONVERT_SUFFIXES:
        return src_path, False
    if not _ffmpeg_available():
        logger.warning(
            "Whisper: ffmpeg assente — trascodifica %s saltata "
            "(openai-whisper su webm può allucinare lingue).",
            suffix,
        )
        return src_path, False

    def _emit(msg: str) -> None:
        if progress_callback:
            try:
                progress_callback(msg)
            except Exception:
                pass

    out_path: Optional[str] = None
    try:
        _emit("Conversione audio → wav 16 kHz mono…")
        fd, out_path = tempfile.mkstemp(prefix="anetomy_whisper_", suffix=".wav")
        os.close(fd)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            src_path,
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            out_path,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=120, check=False)
        if proc.returncode != 0 or not os.path.isfile(out_path):
            err = (proc.stderr or b"").decode("utf-8", errors="replace")[:240]
            logger.warning("Whisper ffmpeg→wav fallita (rc=%s): %s", proc.returncode, err)
            try:
                os.unlink(out_path)
            except OSError:
                pass
            return src_path, False
        if os.path.getsize(out_path) < 64:
            try:
                os.unlink(out_path)
            except OSError:
                pass
            return src_path, False
        return out_path, True
    except Exception as exc:
        logger.warning("Whisper ffmpeg→wav errore: %s", exc)
        if out_path:
            try:
                os.unlink(out_path)
            except OSError:
                pass
        return src_path, False


def _strip_non_italian_script(text: str) -> str:
    """Rimuove run CJK/greco/cirillico evidenti (rete di sicurezza post-decode)."""
    if not text:
        return text
    cleaned = _CJK_RE.sub("", text)
    cleaned = _GREEK_RE.sub("", cleaned)
    cleaned = _CYRILLIC_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r" ?([,.!;:?])", r"\1", cleaned)
    return cleaned.strip()


def _looks_non_italian_dominated(text: str) -> bool:
    if not text:
        return False
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 8:
        return False
    foreign = sum(
        1
        for c in letters
        if _CJK_RE.match(c) or _GREEK_RE.match(c) or _CYRILLIC_RE.match(c)
    )
    return (foreign / max(len(letters), 1)) >= 0.15


def transcribe_audio_whisper(
    data: bytes,
    filename: str = "chunk.webm",
    *,
    language: Optional[str] = None,
    progress_callback=None,
) -> str:
    """
    Trascrive bytes audio con Whisper locale.

    Lingua forzata (default ``it``), ``task=transcribe`` (mai translate).
    Container MediaRecorder → wav 16 kHz se ffmpeg disponibile.
    """
    if not data:
        raise ValueError("Chunk audio vuoto.")

    def _emit(msg: str) -> None:
        if progress_callback:
            try:
                progress_callback(msg)
            except Exception:
                pass

    model, backend = _load_model()
    lang = normalize_whisper_language(language or whisper_language() or "it")
    suffix = _suffix_for_filename(filename)
    tmp_path: Optional[str] = None
    wav_path: Optional[str] = None
    converted = False
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(data)
            tmp_path = tmp.name
        audio_path, converted = _maybe_convert_to_wav16k(
            tmp_path, filename or suffix, progress_callback=progress_callback
        )
        if converted:
            wav_path = audio_path
        _emit(
            f"Whisper ({backend}, model={whisper_model_size()}, "
            f"lang={lang}, task=transcribe)…"
        )
        decode_kw = _whisper_decode_kwargs(lang, backend=backend)
        if backend == "faster-whisper":
            # language=ISO; task=transcribe; VAD riduce allucinazioni su silenzio.
            segments, _info = _transcribe_with_kwargs(
                model, audio_path, decode_kw
            )
            parts = []
            for seg in segments:
                t = (getattr(seg, "text", None) or "").strip()
                if t:
                    parts.append(t)
            text = " ".join(parts).strip()
        else:
            # openai-whisper: stessi language/prompt/beam; mai None/auto.
            result = _transcribe_with_kwargs(
                model, audio_path, decode_kw
            )
            text = (result.get("text") or "").strip() if isinstance(result, dict) else ""

        if _looks_non_italian_dominated(text):
            logger.warning(
                "Whisper output non-italiano dominante (lang forced=%s, backend=%s): %r",
                lang,
                backend,
                text[:160],
            )
        text = _strip_non_italian_script(text)
        return text
    finally:
        for p in (tmp_path, wav_path if converted else None):
            if p:
                try:
                    os.unlink(p)
                except OSError:
                    pass
