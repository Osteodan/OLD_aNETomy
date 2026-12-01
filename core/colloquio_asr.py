"""
ASR colloquio (legacy / opt-in): audio file → testo → anonimizza → SOAP su testo.

Flusso prodotto attuale
-----------------------
1. **Dettatura Web Speech** (Smart Colloquio / Clinica iframe): unico path voce in-app.
2. Paste / upload file testo invariato.
3. Anonimizzazione + ``testo_colloquio_grezzo``; SOAP / Step1 solo su testo.

Questo modulo resta per trascrizione file (Gemini default) se
``ANETOMY_COLLOQUIO_ASR=1``. Whisper live mic / MediaRecorder non sono più
esposti in UI; ``core/whisper_asr.py`` resta codice morto/legacy.

Privacy (path Gemini opt-in)
----------------------------
Solo trascrizione; temp + file remoto eliminati; con API key AI Studio la
residenza UE non è garantita come su Vertex.

Flag: ``ANETOMY_COLLOQUIO_ASR`` (default OFF; ``=1`` riattiva upload ASR).
Engine: ``ANETOMY_COLLOQUIO_ASR_ENGINE`` (default ``gemini``; ``whisper`` = legacy).
Gemini model: ``ANETOMY_COLLOQUIO_ASR_MODEL`` (default ``gemini-2.5-flash-lite``).
Chunking Gemini: ``ANETOMY_COLLOQUIO_ASR_CHUNKING`` / ``_CHUNK_SEC`` / overlap / min / coverage.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)

# Messaggio fail prodotto (loop / transcript monstre) — non accettare nel grezzo.
ASR_UNSTABLE_MSG_IT = (
    "Trascrizione AI instabile su questo audio; usa file testo o Whisper locale"
)

# Fail copertura durata (audio lungo → testo che copre solo l’inizio).
ASR_INCOMPLETE_MSG_TEMPLATE_IT = (
    "Trascrizione incompleta: audio {audio_min:.0f} min, testo copre ~{cover_min:.0f} min"
)

# Detector loop: stesso chunk di N frasi ripetuto M volte consecutive.
DEFAULT_LOOP_MIN_PHRASES = 1
DEFAULT_LOOP_MIN_REPEATS = 3
# Sospetto: una stessa frase (non banale) ≥ questa frazione del totale frasi.
DEFAULT_SUSPICIOUS_PHRASE_RATIO = 0.40
DEFAULT_SUSPICIOUS_MIN_PHRASES = 15

# Timestamp a inizio riga (Gemini / sottotitoli): MM:SS o HH:MM:SS, opz. millis / [].
_LINE_TIMESTAMP_RE = re.compile(
    r"^\s*[\[(]?"
    r"(?:(?:\d{1,2}:)?\d{1,2}:\d{2})(?:[,.]\d{1,3})?"
    r"[)\]]?\s*[-–—:]?\s*"
)
# Cattura il valore timestamp (gruppo) a inizio riga per coverage.
_LINE_TIMESTAMP_VALUE_RE = re.compile(
    r"^\s*[\[(]?"
    r"(?P<ts>(?:(?P<hh>\d{1,2}):)?(?P<mm>\d{1,2}):(?P<ss>\d{2})(?:[,.]\d{1,3})?)"
    r"[)\]]?\s*[-–—:]?\s*"
)
_PHRASE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")

# Estensioni accettate in Clinica / Smart (v1)
AUDIO_EXTENSIONS = (".m4a", ".mp3", ".wav", ".ogg", ".webm", ".mpeg", ".mpga")

# MIME tipici (Google Recorder / browser Windows → spesso audio/x-m4a o audio/mp4)
AUDIO_MIME_TYPES = (
    "audio/x-m4a",
    "audio/mp4",
    "audio/m4a",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/ogg",
    "audio/webm",
)

_MIME_BY_EXT = {
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".mpeg": "audio/mpeg",
    ".mpga": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".webm": "audio/webm",
}

# Limiti MVP (Files API / upload API key). Soft warn → UI; hard → errore chiaro.
DEFAULT_MAX_AUDIO_BYTES = 40 * 1024 * 1024  # hard cap: spezzare la registrazione
DEFAULT_WARN_AUDIO_BYTES = 8 * 1024 * 1024  # warning UI / stima tempo
# Sotto questa soglia: inline bytes (niente Files API + wait ACTIVE).
DEFAULT_INLINE_MAX_BYTES = 18 * 1024 * 1024
# Bitrate tipico voice m4a Google Recorder (~96–128 kbps) per stima durata.
_DEFAULT_BITRATE_KBPS = 112.0
# Compressione opzionale (ffmpeg se presente): mono 16 kHz AAC ~32 kbps.
_COMPRESS_TARGET_BYTES = 10 * 1024 * 1024
_FFMPEG_AAC_BITRATE = "32k"
_FFMPEG_SAMPLE_RATE = "16000"

# Chunking temporale (mitiga troncamento da max_output_tokens su sedute lunghe).
DEFAULT_CHUNK_SEC = 480.0  # 8 min
DEFAULT_CHUNK_OVERLAP_SEC = 20.0
DEFAULT_CHUNK_MIN_SEC = 600.0  # abilita chunking se audio ≥ 10 min
DEFAULT_COVERAGE_RATIO = 0.85
# Stima copertura da lunghezza testo se mancano timestamp (IT clinico ~9–12 c/s).
DEFAULT_CHARS_PER_SEC = 10.0
# Cap output per singola chiamata Gemini (per chunk o monolite).
DEFAULT_ASR_MAX_OUTPUT_TOKENS = 8192
# Sotto questa durata stimata non applicare coverage gate (evita falsi positivi).
_COVERAGE_GATE_MIN_AUDIO_SEC = 120.0

ProgressCb = Optional[Callable[[str], None]]

_ASR_PROMPT = (
    "Trascrivi integralmente in italiano il colloquio clinico contenuto in questo audio. "
    "Restituisci SOLO il testo della trascrizione (dialogo o dettato), senza titoli, "
    "senza markdown, senza riassunti e senza commenti. "
    "Non inserire timestamp (MM:SS / HH:MM:SS), numeri di riga o etichette di sottotitoli. "
    "Non elaborare SOAP, diagnosi o piani terapeutici."
)


class AsrUnstableError(RuntimeError):
    """Trascrizione ASR con loop/ripetizioni — non va nel grezzo clinico."""


class AsrIncompleteError(RuntimeError):
    """Trascrizione che non copre abbastanza della durata audio — non accettare."""


@dataclass(frozen=True)
class AsrLoopInfo:
    """Esito detector: chunk di ``phrase_count`` frasi × ``repeats`` cicli consecutivi."""

    start_phrase_idx: int
    phrase_count: int
    repeats: int
    truncated_text: str


@dataclass(frozen=True)
class AudioChunkSpec:
    """Segmento audio temporale per ASR chunked."""

    data: bytes
    filename: str
    start_sec: float
    end_sec: float

    @property
    def duration_sec(self) -> float:
        return max(0.0, float(self.end_sec) - float(self.start_sec))


def colloquio_asr_enabled() -> bool:
    """True se ASR file-audio è abilitato (default OFF; =1 per opt-in legacy)."""
    try:
        from core.config import Config

        return bool(getattr(Config, "COLLOQUIO_ASR_ENABLED", False))
    except Exception:
        raw = (os.getenv("ANETOMY_COLLOQUIO_ASR") or "0").strip().lower()
        return raw in ("1", "true", "yes", "on")


def asr_engine() -> str:
    """
    Engine ASR upload residuo: ``gemini`` (default) o ``whisper`` (legacy).

    Live mic Whisper non è più esposto in UI (endpoint → 410).
    Override: ``ANETOMY_COLLOQUIO_ASR_ENGINE`` / Config.COLLOQUIO_ASR_ENGINE.
    """
    env = (os.getenv("ANETOMY_COLLOQUIO_ASR_ENGINE") or "").strip().lower()
    if env:
        return env
    try:
        from core.config import Config

        configured = (getattr(Config, "COLLOQUIO_ASR_ENGINE", None) or "").strip().lower()
        if configured:
            return configured
    except Exception:
        pass
    return "gemini"


def live_chunk_sec() -> float:
    """Durata target chunk MediaRecorder (secondi), default 60."""
    env = (os.getenv("ANETOMY_COLLOQUIO_LIVE_CHUNK_SEC") or "").strip()
    if env:
        try:
            # Floor 15s: chunk troppo corti aumentano garbling fonetico su IT.
            return max(15.0, float(env.replace(",", ".")))
        except ValueError:
            pass
    try:
        from core.config import Config

        return max(15.0, float(getattr(Config, "COLLOQUIO_LIVE_CHUNK_SEC", 60.0) or 60.0))
    except Exception:
        return 60.0


def live_max_chunk_bytes() -> int:
    """Hard cap per singolo chunk live (default 8 MB)."""
    env = (os.getenv("ANETOMY_COLLOQUIO_LIVE_MAX_CHUNK_MB") or "").strip()
    if env:
        try:
            return int(max(0.5, float(env.replace(",", "."))) * 1024 * 1024)
        except ValueError:
            pass
    try:
        from core.config import Config

        return int(
            getattr(Config, "COLLOQUIO_LIVE_MAX_CHUNK_BYTES", 8 * 1024 * 1024)
            or (8 * 1024 * 1024)
        )
    except Exception:
        return 8 * 1024 * 1024


def asr_experimental_warning_it() -> str:
    """Warning UI residuo (ASR file opt-in); voce in-app = Web Speech."""
    engine = asr_engine()
    if engine == "whisper":
        return (
            "Whisper file-ASR è **legacy** (non esposto in UI Colloquio). "
            "Voce in-app: **Dettatura** Web Speech. "
            f"Modello Whisper: `{_whisper_model_label()}`."
        )
    chunk_on = "ON" if asr_chunking_enabled() else "OFF"
    return (
        f"⚠️ **Upload ASR cloud ({engine}) è sperimentale / legacy**: su sedute lunghe "
        "può **troncare** o loopare. Preferisci **Dettatura** (Web Speech) oppure file testo. "
        f"Chunking Gemini (`ANETOMY_COLLOQUIO_ASR_CHUNKING`, ora {chunk_on}) richiede ffmpeg. "
        f"Gate: copertura / loop → rifiuto («{ASR_UNSTABLE_MSG_IT}»)."
    )


def _whisper_model_label() -> str:
    try:
        from core.whisper_asr import whisper_model_size

        return whisper_model_size()
    except Exception:
        return "base"


def streamlit_audio_upload_types() -> List[str]:
    """
    Valori per ``st.file_uploader(type=…)``: estensioni + MIME.
    Include ``audio/x-m4a`` / ``audio/mp4`` (Google Recorder su Windows).
    """
    exts = [ext.lstrip(".") for ext in AUDIO_EXTENSIONS]
    return list(dict.fromkeys([*exts, *AUDIO_MIME_TYPES]))


def html_audio_accept_attr() -> str:
    """Attributo HTML ``accept`` per ``<input type=file>`` (Smart)."""
    parts: List[str] = list(AUDIO_EXTENSIONS)
    parts.extend(AUDIO_MIME_TYPES)
    return ",".join(parts)


def asr_disabled_hint_it() -> str:
    """Messaggio breve quando la sezione audio non è attiva."""
    return (
        "Import audio ASR disattivato "
        "(imposta `ANETOMY_COLLOQUIO_ASR=1` in env / `.env` / launcher, poi riavvia)."
    )


def _loop_min_phrases() -> int:
    raw = (os.getenv("ANETOMY_ASR_LOOP_MIN_PHRASES") or "").strip()
    if raw:
        try:
            n = int(raw)
            if n >= 1:
                return n
        except ValueError:
            pass
    return DEFAULT_LOOP_MIN_PHRASES


def _loop_min_repeats() -> int:
    raw = (os.getenv("ANETOMY_ASR_LOOP_MIN_REPEATS") or "").strip()
    if raw:
        try:
            n = int(raw)
            if n >= 2:
                return n
        except ValueError:
            pass
    return DEFAULT_LOOP_MIN_REPEATS


def _env_float(name: str, default: float, *, min_v: float = 0.0) -> float:
    raw = (os.getenv(name) or "").strip()
    if raw:
        try:
            v = float(raw.replace(",", "."))
            if v >= min_v:
                return v
        except ValueError:
            pass
    return float(default)


def _env_flag(name: str, default: bool = True) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return bool(default)
    return raw in ("1", "true", "yes", "on")


def asr_chunking_enabled() -> bool:
    """Chunking temporale ON/OFF (``ANETOMY_COLLOQUIO_ASR_CHUNKING``, default ON)."""
    # Env vince sempre su Config già caricato all'import.
    raw = (os.getenv("ANETOMY_COLLOQUIO_ASR_CHUNKING") or "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    try:
        from core.config import Config

        if hasattr(Config, "COLLOQUIO_ASR_CHUNKING"):
            return bool(getattr(Config, "COLLOQUIO_ASR_CHUNKING"))
    except Exception:
        pass
    return True


def asr_chunk_sec() -> float:
    return _env_float("ANETOMY_COLLOQUIO_ASR_CHUNK_SEC", DEFAULT_CHUNK_SEC, min_v=60.0)


def asr_chunk_overlap_sec() -> float:
    return _env_float(
        "ANETOMY_COLLOQUIO_ASR_CHUNK_OVERLAP_SEC",
        DEFAULT_CHUNK_OVERLAP_SEC,
        min_v=0.0,
    )


def asr_chunk_min_sec() -> float:
    """Soglia durata audio oltre la quale si attiva il chunking."""
    return _env_float(
        "ANETOMY_COLLOQUIO_ASR_CHUNK_MIN_SEC",
        DEFAULT_CHUNK_MIN_SEC,
        min_v=60.0,
    )


def asr_coverage_ratio() -> float:
    """Frazione minima durata audio che il transcript deve coprire (default 0.85)."""
    v = _env_float(
        "ANETOMY_COLLOQUIO_ASR_COVERAGE_RATIO",
        DEFAULT_COVERAGE_RATIO,
        min_v=0.5,
    )
    return min(0.99, max(0.5, v))


def asr_chars_per_sec() -> float:
    return _env_float(
        "ANETOMY_COLLOQUIO_ASR_CHARS_PER_SEC",
        DEFAULT_CHARS_PER_SEC,
        min_v=2.0,
    )


def asr_max_output_tokens() -> int:
    raw = (os.getenv("ANETOMY_COLLOQUIO_ASR_MAX_OUTPUT_TOKENS") or "").strip()
    if raw:
        try:
            n = int(raw)
            if n >= 1024:
                return n
        except ValueError:
            pass
    return DEFAULT_ASR_MAX_OUTPUT_TOKENS


def format_asr_incomplete_msg(audio_sec: float, cover_sec: float) -> str:
    """Messaggio italiano standard per trascrizione incompleta."""
    return ASR_INCOMPLETE_MSG_TEMPLATE_IT.format(
        audio_min=max(0.0, float(audio_sec)) / 60.0,
        cover_min=max(0.0, float(cover_sec)) / 60.0,
    )


def strip_asr_line_timestamps(text: str) -> str:
    """
    Rimuove timestamp ``MM:SS`` / ``HH:MM:SS`` (opz. millis / parentesi) a **inizio riga**.

    Non tocca orari/tempi in mezzo alla frase clinica.
    """
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out: List[str] = []
    for line in text.split("\n"):
        cleaned = _LINE_TIMESTAMP_RE.sub("", line, count=1)
        out.append(cleaned)
    # Collassa spazi multipli introdotti dallo strip, senza fondere le righe.
    joined = "\n".join(out)
    joined = re.sub(r"[ \t]{2,}", " ", joined)
    return joined.strip()


def parse_timestamp_token_to_sec(token: str) -> Optional[float]:
    """Converte ``MM:SS`` / ``HH:MM:SS`` (opz. millis) in secondi."""
    raw = (token or "").strip()
    if not raw:
        return None
    # togli milli
    raw = re.sub(r"[,.]\d{1,3}$", "", raw)
    parts = raw.split(":")
    try:
        if len(parts) == 2:
            mm, ss = int(parts[0]), int(parts[1])
            if mm < 0 or ss < 0 or ss >= 60:
                return None
            return float(mm * 60 + ss)
        if len(parts) == 3:
            hh, mm, ss = int(parts[0]), int(parts[1]), int(parts[2])
            if hh < 0 or mm < 0 or ss < 0 or mm >= 60 or ss >= 60:
                return None
            return float(hh * 3600 + mm * 60 + ss)
    except ValueError:
        return None
    return None


def last_transcript_timestamp_sec(text: str) -> Optional[float]:
    """
    Ultimo timestamp a inizio riga nel transcript grezzo (per coverage gate).
    Ritorna ``None`` se non ce ne sono.
    """
    if not (text or "").strip():
        return None
    last: Optional[float] = None
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = _LINE_TIMESTAMP_VALUE_RE.match(line)
        if not m:
            continue
        sec = parse_timestamp_token_to_sec(m.group("ts"))
        if sec is None:
            continue
        last = sec if last is None else max(last, sec)
    return last


def estimate_spoken_coverage_sec(text: str, *, chars_per_sec: Optional[float] = None) -> float:
    """
    Stima secondi di parlato coperti dalla lunghezza del testo (senza timestamp).
    Empirico IT clinico: ~10 caratteri / secondo di wall-clock (pause incluse).
    """
    cleaned = strip_asr_line_timestamps(text or "")
    # Normalizza whitespace per non gonfiare con loop di newline
    compact = re.sub(r"\s+", " ", cleaned).strip()
    if not compact:
        return 0.0
    rate = float(chars_per_sec if chars_per_sec is not None else asr_chars_per_sec())
    if rate <= 0:
        return 0.0
    return len(compact) / rate


def estimate_transcript_coverage_sec(text: str) -> float:
    """
    Copertura stimata: preferisci ultimo timestamp a inizio riga;
    altrimenti stima da lunghezza testo.
    """
    ts = last_transcript_timestamp_sec(text or "")
    if ts is not None and ts > 0:
        return float(ts)
    return estimate_spoken_coverage_sec(text or "")


def assert_transcript_covers_audio(
    text: str,
    audio_duration_sec: float,
    *,
    min_ratio: Optional[float] = None,
    prefer_timestamps: bool = True,
) -> float:
    """
    Verifica che il transcript copra almeno ``min_ratio`` della durata audio.

    Con ``prefer_timestamps=True`` (default, monolite): ultimo ``MM:SS`` a inizio
    riga se presente — cattura il caso «audio 40 min, testo si ferma a 18 min».
    Con ``prefer_timestamps=False`` (segmenti chunked): solo stima da caratteri,
    perché Gemini spesso riavvia i timestamp da 00:00 su ogni pezzo.

    Ritorna i secondi di copertura usati per il check.
    Raise ``AsrIncompleteError`` se insufficiente.
    """
    audio_sec = float(audio_duration_sec or 0.0)
    if audio_sec < _COVERAGE_GATE_MIN_AUDIO_SEC:
        return estimate_transcript_coverage_sec(text or "")

    ratio = float(min_ratio if min_ratio is not None else asr_coverage_ratio())
    if prefer_timestamps:
        ts = last_transcript_timestamp_sec(text or "")
        if ts is not None and ts > 0:
            cover = float(ts)
        else:
            cover = estimate_spoken_coverage_sec(text or "")
    else:
        cover = estimate_spoken_coverage_sec(text or "")

    if cover / audio_sec < ratio:
        msg = format_asr_incomplete_msg(audio_sec, cover)
        logger.warning(
            "ASR coverage fail: audio=%.0fs cover=%.0fs ratio=%.2f (min=%.2f) — %s",
            audio_sec,
            cover,
            cover / audio_sec if audio_sec else 0.0,
            ratio,
            msg,
        )
        raise AsrIncompleteError(msg)
    return cover


def join_asr_chunk_texts(parts: List[str], *, max_overlap_lines: int = 6) -> str:
    """
    Concatena trascrizioni di segmenti contigui, de-dupplicando righe di confine
    (overlap ffmpeg / ri-ascolto bordo).
    """
    cleaned_parts = [((p or "").replace("\r\n", "\n").replace("\r", "\n")).strip() for p in parts]
    cleaned_parts = [p for p in cleaned_parts if p]
    if not cleaned_parts:
        return ""
    acc = cleaned_parts[0]
    for nxt in cleaned_parts[1:]:
        acc = _dedupe_boundary(acc, nxt, max_lines=max_overlap_lines)
    return acc.strip()


def _norm_line_for_dedupe(line: str) -> str:
    s = strip_asr_line_timestamps(line or "")
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _dedupe_boundary(prev: str, nxt: str, *, max_lines: int = 6) -> str:
    prev_lines = [ln for ln in prev.split("\n") if ln.strip()]
    next_lines = [ln for ln in nxt.split("\n") if ln.strip()]
    if not prev_lines:
        return nxt
    if not next_lines:
        return prev

    max_k = min(max_lines, len(prev_lines), len(next_lines))
    for k in range(max_k, 0, -1):
        prev_tail = [_norm_line_for_dedupe(x) for x in prev_lines[-k:]]
        next_head = [_norm_line_for_dedupe(x) for x in next_lines[:k]]
        if prev_tail == next_head and all(prev_tail):
            merged_next = "\n".join(next_lines[k:])
            if merged_next.strip():
                return (prev.rstrip() + "\n" + merged_next.lstrip()).strip()
            return prev.strip()

    # Soft: prima riga next già contenuta nella coda prev
    first_norm = _norm_line_for_dedupe(next_lines[0])
    if first_norm and len(first_norm) >= 24:
        tail_blob = " ".join(_norm_line_for_dedupe(x) for x in prev_lines[-max_lines:])
        if first_norm in tail_blob:
            merged_next = "\n".join(next_lines[1:])
            if merged_next.strip():
                return (prev.rstrip() + "\n" + merged_next.lstrip()).strip()
            return prev.strip()

    return (prev.rstrip() + "\n" + nxt.lstrip()).strip()


def split_asr_phrases(text: str) -> List[str]:
    """Spezza in frasi / unità per il detector di ripetizione."""
    if not (text or "").strip():
        return []
    parts = [p.strip() for p in _PHRASE_SPLIT_RE.split(text.strip()) if p and p.strip()]
    if parts:
        return parts
    # Fallback: una riga = una frase
    return [ln.strip() for ln in text.split("\n") if ln.strip()]


def _join_phrases(phrases: List[str]) -> str:
    if not phrases:
        return ""
    # Se le frasi originali erano separate da newline senza punto, ripristina spazio.
    out: List[str] = []
    for p in phrases:
        p = p.strip()
        if not p:
            continue
        if out and not out[-1].endswith((".", "!", "?", "…")):
            out.append(p)
        else:
            out.append(p)
    return " ".join(out).strip()


def find_consecutive_phrase_loop(
    phrases: List[str],
    *,
    min_phrases: Optional[int] = None,
    min_repeats: Optional[int] = None,
) -> Optional[Tuple[int, int, int]]:
    """
    Trova il primo chunk di N frasi ripetuto M volte consecutive.

    Ritorna ``(start_idx, N, repeats)`` o ``None``.
    Preferisce il match più precoce; a parità, quello con più ripetizioni.
    """
    n_min = int(min_phrases if min_phrases is not None else _loop_min_phrases())
    m_min = int(min_repeats if min_repeats is not None else _loop_min_repeats())
    n_min = max(1, n_min)
    m_min = max(2, m_min)
    L = len(phrases)
    if L < n_min * m_min:
        return None

    best: Optional[Tuple[int, int, int]] = None
    # n da piccolo a grande: cattura anche loop di 1–2 frasi lunghe (bug Gemini).
    for n in range(n_min, (L // m_min) + 1):
        for i in range(0, L - n * m_min + 1):
            chunk = phrases[i : i + n]
            # Evita chunk troppo corti / filler (es. «Ok.» × 10)
            chunk_chars = sum(len(p) for p in chunk)
            if chunk_chars < 24 and n == 1:
                continue
            repeats = 1
            j = i + n
            while j + n <= L and phrases[j : j + n] == chunk:
                repeats += 1
                j += n
            if repeats < m_min:
                continue
            cand = (i, n, repeats)
            if best is None:
                best = cand
            else:
                # Precedenza: inizio più precoce; poi più ripetizioni; poi chunk più lungo.
                if (
                    cand[0] < best[0]
                    or (cand[0] == best[0] and cand[2] > best[2])
                    or (
                        cand[0] == best[0]
                        and cand[2] == best[2]
                        and cand[1] > best[1]
                    )
                ):
                    best = cand
            # Trovato un loop a questo i: non serve n più grandi sullo stesso start
            # se già abbiamo M ripetizioni che coprono fino a fine — ma continua
            # per trovare loop più lunghi sullo stesso i (stesso start).
    return best


def detect_asr_phrase_loop(
    text: str,
    *,
    min_phrases: Optional[int] = None,
    min_repeats: Optional[int] = None,
) -> Optional[AsrLoopInfo]:
    """
    Se un chunk di N frasi si ripete M volte consecutive, tronca al primo ciclo.

    Logga WARNING; il caller tipicamente **fallisce** ASR (niente grezzo monstre).
    """
    phrases = split_asr_phrases(text)
    hit = find_consecutive_phrase_loop(
        phrases, min_phrases=min_phrases, min_repeats=min_repeats
    )
    if hit is None:
        return None
    start, n, repeats = hit
    kept = phrases[: start + n]
    truncated = _join_phrases(kept)
    logger.warning(
        "ASR loop rilevato: chunk di %d frasi × %d ripetizioni consecutive "
        "(inizio frase idx=%d); troncato al primo ciclo (%d→%d caratteri). "
        "Trascrizione da rifiutare.",
        n,
        repeats,
        start,
        len(text),
        len(truncated),
    )
    return AsrLoopInfo(
        start_phrase_idx=start,
        phrase_count=n,
        repeats=repeats,
        truncated_text=truncated,
    )


def is_asr_transcript_suspicious(
    text: str,
    *,
    min_phrases: int = DEFAULT_SUSPICIOUS_MIN_PHRASES,
    phrase_ratio: float = DEFAULT_SUSPICIOUS_PHRASE_RATIO,
) -> bool:
    """
    True se una stessa frase non banale domina il transcript (ripetizioni eccessive),
    anche senza M cicli strettamente consecutivi sullo stesso chunk multi-frase.
    """
    phrases = split_asr_phrases(text)
    if len(phrases) < min_phrases:
        return False
    norm = [re.sub(r"\s+", " ", p.strip().lower()) for p in phrases]
    # Solo frasi con contenuto sufficiente
    substantial = [p for p in norm if len(p) >= 24]
    if len(substantial) < min_phrases:
        return False
    counts = Counter(substantial)
    _top, top_n = counts.most_common(1)[0]
    return (top_n / len(substantial)) >= phrase_ratio


def sanitize_asr_transcript(
    text: str,
    *,
    raise_on_loop: bool = True,
    min_phrases: Optional[int] = None,
    min_repeats: Optional[int] = None,
) -> str:
    """
    Post-process obbligatorio ASR:
    1. strip timestamp a inizio riga;
    2. detector loop → WARNING + (default) fail;
    3. transcript sospetto (ripetizioni eccessive) → fail.

    Con ``raise_on_loop=False`` restituisce il testo troncato al primo ciclo (test/debug).
    """
    cleaned = strip_asr_line_timestamps(text or "")
    if not cleaned.strip():
        return ""

    loop = detect_asr_phrase_loop(
        cleaned, min_phrases=min_phrases, min_repeats=min_repeats
    )
    if loop is not None:
        if raise_on_loop:
            raise AsrUnstableError(ASR_UNSTABLE_MSG_IT)
        return loop.truncated_text.strip()

    if is_asr_transcript_suspicious(cleaned):
        logger.warning(
            "ASR transcript sospetto (ripetizioni eccessive, %d caratteri): rifiuto.",
            len(cleaned),
        )
        if raise_on_loop:
            raise AsrUnstableError(ASR_UNSTABLE_MSG_IT)

    return cleaned.strip()


def asr_preferred_eea_location() -> str:
    """Regione documentata per ASR (allineata al reminder EEA dell'app)."""
    loc = (
        os.getenv("VERTEX_AI_LOCATION")
        or os.getenv("GOOGLE_CLOUD_LOCATION")
        or "europe-west3"
    ).strip().lower()
    if " " in loc or "(" in loc:
        loc = loc.split()[0].split("(")[0].strip()
    return loc or "europe-west3"


def asr_model_name() -> str:
    """
    Modello Gemini dedicato alla sola trascrizione audio.

    Default: ``gemini-2.5-flash-lite`` (multimodale con audio, più veloce/economico
    di flash/pro). Override: ``ANETOMY_COLLOQUIO_ASR_MODEL`` / Config.
    Separato da ``GEMINI_MODEL_DEFAULT`` (SOAP).
    """
    env = (os.getenv("ANETOMY_COLLOQUIO_ASR_MODEL") or "").strip()
    if env:
        return env
    try:
        from core.config import Config

        preferred = (getattr(Config, "COLLOQUIO_ASR_MODEL", None) or "").strip()
        if preferred:
            return preferred
    except Exception:
        pass
    return "gemini-2.5-flash-lite"


def asr_max_audio_bytes() -> int:
    """Hard cap byte (env ``ANETOMY_COLLOQUIO_ASR_MAX_MB``, default 40)."""
    raw = (os.getenv("ANETOMY_COLLOQUIO_ASR_MAX_MB") or "").strip()
    if raw:
        try:
            mb = float(raw.replace(",", "."))
            if mb > 0:
                return int(mb * 1024 * 1024)
        except ValueError:
            pass
    try:
        from core.config import Config

        configured = getattr(Config, "COLLOQUIO_ASR_MAX_BYTES", None)
        if configured:
            return int(configured)
    except Exception:
        pass
    return DEFAULT_MAX_AUDIO_BYTES


def asr_warn_audio_bytes() -> int:
    """Soglia warning UI (env ``ANETOMY_COLLOQUIO_ASR_WARN_MB``, default 8)."""
    raw = (os.getenv("ANETOMY_COLLOQUIO_ASR_WARN_MB") or "").strip()
    if raw:
        try:
            mb = float(raw.replace(",", "."))
            if mb > 0:
                return int(mb * 1024 * 1024)
        except ValueError:
            pass
    try:
        from core.config import Config

        configured = getattr(Config, "COLLOQUIO_ASR_WARN_BYTES", None)
        if configured:
            return int(configured)
    except Exception:
        pass
    return DEFAULT_WARN_AUDIO_BYTES


def guess_audio_mime(filename: str, fallback: str = "audio/mpeg") -> str:
    """MIME type da estensione file (corpus-general, no hack paziente)."""
    name = (filename or "").strip().lower()
    ext = Path(name).suffix.lower()
    if ext in _MIME_BY_EXT:
        return _MIME_BY_EXT[ext]
    guessed, _ = mimetypes.guess_type(name)
    if guessed and guessed.startswith("audio/"):
        return guessed
    return fallback


def is_supported_audio_filename(filename: str) -> bool:
    ext = Path((filename or "").strip().lower()).suffix.lower()
    return ext in AUDIO_EXTENSIONS


def format_bytes_it(n: int) -> str:
    """Byte → stringa leggibile (es. ``24.5 MB``)."""
    n = max(0, int(n))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


def estimate_duration_sec(
    size_bytes: int,
    *,
    bitrate_kbps: float = _DEFAULT_BITRATE_KBPS,
) -> float:
    """
    Stima durata da size (senza decodifica).
    Voice m4a tipico ~96–128 kbps → default 112 kbps.
    """
    size_bytes = max(0, int(size_bytes))
    if size_bytes <= 0 or bitrate_kbps <= 0:
        return 0.0
    bytes_per_sec = (bitrate_kbps * 1000.0) / 8.0
    return size_bytes / bytes_per_sec


def estimate_asr_wall_minutes(size_bytes: int) -> float:
    """
    Stima grezza tempo wall-clock ASR (upload + processing + generate).
    Empirico MVP: ~0.15–0.35× durata audio + overhead fisso; floor 0.5 min.
    """
    dur = estimate_duration_sec(size_bytes)
    # File grandi (Files API) più lenti; inline piccoli più rapidi.
    factor = 0.28 if size_bytes >= DEFAULT_WARN_AUDIO_BYTES else 0.18
    overhead_min = 0.4 if size_bytes >= DEFAULT_WARN_AUDIO_BYTES else 0.25
    mins = (dur / 60.0) * factor + overhead_min
    return max(0.5, round(mins, 1))


def asr_size_warning_it(size_bytes: int) -> Optional[str]:
    """
    Messaggio warning se file sopra soglia soft; None se ok.
    Non blocca: solo feedback UI prima di partire.
    """
    size_bytes = int(size_bytes or 0)
    warn = asr_warn_audio_bytes()
    hard = asr_max_audio_bytes()
    if size_bytes <= 0:
        return None
    if size_bytes > hard:
        return (
            f"Audio troppo grande ({format_bytes_it(size_bytes)}; "
            f"limite {format_bytes_it(hard)}). "
            "Spezza la registrazione in due parti più corte e riprova."
        )
    if size_bytes < warn:
        return None
    dur_min = estimate_duration_sec(size_bytes) / 60.0
    wall = estimate_asr_wall_minutes(size_bytes)
    chunk_hint = (
        "Con ffmpeg: spezzata in segmenti ~8 min (evita troncamento a metà). "
        if asr_chunking_enabled()
        else "Chunking OFF: rischio alto di trascrizione incompleta. "
    )
    return (
        f"Seduta lunga (~{format_bytes_it(size_bytes)}, "
        f"durata stimata ~{dur_min:.0f} min audio). "
        f"La trascrizione può richiedere circa {wall:.0f}–{max(wall + 1, wall * 1.5):.0f} minuti. "
        f"{chunk_hint}"
        "Se la copertura risulta insufficiente l’ASR viene **rifiutata** "
        "(niente grezzo a metà seduta). "
        "In alternativa: file testo / Whisper esterno."
    )


def ffmpeg_available() -> bool:
    """True se ``ffmpeg`` è nel PATH (compressione / chunking)."""
    return shutil.which("ffmpeg") is not None


def ffprobe_available() -> bool:
    """True se ``ffprobe`` è nel PATH (durata audio precisa)."""
    return shutil.which("ffprobe") is not None


def _emit(progress: ProgressCb, msg: str) -> None:
    if progress:
        try:
            progress(msg)
        except Exception:
            pass
    logger.info("ASR progress: %s", msg)


def probe_audio_duration_sec(
    data: bytes,
    filename: str = "colloquio.m4a",
) -> Optional[float]:
    """
    Durata audio in secondi via ``ffprobe``. ``None`` se non disponibile / errore.
    """
    if not data or not ffprobe_available():
        return None
    suffix = Path(filename or "a.m4a").suffix.lower() or ".m4a"
    src_path: Optional[str] = None
    try:
        fd, src_path = tempfile.mkstemp(prefix="anetomy_asr_probe_", suffix=suffix)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            src_path,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
        if proc.returncode != 0:
            return None
        out = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
        if not out:
            return None
        dur = float(out.replace(",", "."))
        if dur <= 0 or dur != dur:  # NaN
            return None
        return dur
    except Exception as exc:
        logger.warning("ASR ffprobe durata fallita: %s", exc)
        return None
    finally:
        if src_path:
            try:
                os.unlink(src_path)
            except OSError:
                pass


def resolve_audio_duration_sec(
    data: bytes,
    filename: str = "colloquio.m4a",
) -> Tuple[float, str]:
    """
    Ritorna ``(seconds, source)`` con source in
    ``ffprobe`` | ``size_estimate`` | ``unknown``.
    """
    probed = probe_audio_duration_sec(data, filename)
    if probed is not None and probed > 0:
        return float(probed), "ffprobe"
    est = estimate_duration_sec(len(data or b""))
    if est >= _COVERAGE_GATE_MIN_AUDIO_SEC:
        return float(est), "size_estimate"
    if est > 0:
        return float(est), "size_estimate"
    return 0.0, "unknown"


def plan_chunk_windows(
    duration_sec: float,
    *,
    chunk_sec: Optional[float] = None,
    overlap_sec: Optional[float] = None,
) -> List[Tuple[float, float]]:
    """
    Finestre ``(start, end)`` in secondi che coprono ``[0, duration]``.
    Overlap tra segmenti contigui; ultimo pezzo fino a fine audio.
    """
    dur = float(duration_sec or 0.0)
    if dur <= 0:
        return []
    csec = float(chunk_sec if chunk_sec is not None else asr_chunk_sec())
    osec = float(overlap_sec if overlap_sec is not None else asr_chunk_overlap_sec())
    csec = max(60.0, csec)
    osec = max(0.0, min(osec, csec * 0.4))
    step = max(30.0, csec - osec)
    windows: List[Tuple[float, float]] = []
    start = 0.0
    while start < dur - 1.0:
        end = min(dur, start + csec)
        windows.append((start, end))
        if end >= dur - 0.5:
            break
        start += step
        if start >= dur:
            break
    if not windows:
        windows = [(0.0, dur)]
    # Garantisce copertura fino a fine
    if windows[-1][1] < dur - 0.5:
        last_start = max(0.0, dur - csec)
        windows.append((last_start, dur))
    return windows


def extract_audio_segment_bytes(
    data: bytes,
    filename: str,
    start_sec: float,
    end_sec: float,
    *,
    progress: ProgressCb = None,
) -> bytes:
    """Estrae ``[start_sec, end_sec)`` con ffmpeg (re-encode voice AAC)."""
    if not ffmpeg_available():
        raise RuntimeError(
            "ffmpeg non trovato: necessario per spezzare sedute lunghe in segmenti ASR."
        )
    dur = max(0.5, float(end_sec) - float(start_sec))
    suffix = Path(filename or "a.m4a").suffix.lower() or ".m4a"
    src_path: Optional[str] = None
    out_path: Optional[str] = None
    try:
        fd_src, src_path = tempfile.mkstemp(prefix="anetomy_asr_seg_src_", suffix=suffix)
        try:
            os.write(fd_src, data)
        finally:
            os.close(fd_src)
        fd_out, out_path = tempfile.mkstemp(prefix="anetomy_asr_seg_", suffix=".m4a")
        os.close(fd_out)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{float(start_sec):.3f}",
            "-i",
            src_path,
            "-t",
            f"{dur:.3f}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            _FFMPEG_SAMPLE_RATE,
            "-c:a",
            "aac",
            "-b:a",
            _FFMPEG_AAC_BITRATE,
            out_path,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
        if proc.returncode != 0 or not os.path.isfile(out_path):
            err = (proc.stderr or b"").decode("utf-8", errors="replace")[:240]
            raise RuntimeError(f"ffmpeg segment fallito: {err}")
        with open(out_path, "rb") as fh:
            out = fh.read()
        if not out:
            raise RuntimeError("ffmpeg segment ha prodotto file vuoto.")
        return out
    finally:
        for p in (src_path, out_path):
            if p:
                try:
                    os.unlink(p)
                except OSError:
                    pass


def build_audio_chunks(
    data: bytes,
    filename: str,
    duration_sec: float,
    *,
    chunk_sec: Optional[float] = None,
    overlap_sec: Optional[float] = None,
    progress: ProgressCb = None,
) -> List[AudioChunkSpec]:
    """Spezza l’audio in segmenti temporali (richiede ffmpeg)."""
    windows = plan_chunk_windows(
        duration_sec, chunk_sec=chunk_sec, overlap_sec=overlap_sec
    )
    if len(windows) <= 1:
        return [
            AudioChunkSpec(
                data=data,
                filename=filename,
                start_sec=0.0,
                end_sec=float(duration_sec or 0.0),
            )
        ]
    chunks: List[AudioChunkSpec] = []
    base = Path(filename or "colloquio.m4a").stem
    for i, (start, end) in enumerate(windows):
        _emit(
            progress,
            f"Segmentazione audio {i + 1}/{len(windows)} "
            f"({start / 60.0:.1f}–{end / 60.0:.1f} min)…",
        )
        seg = extract_audio_segment_bytes(
            data, filename, start, end, progress=progress
        )
        chunks.append(
            AudioChunkSpec(
                data=seg,
                filename=f"{base}_part{i + 1:02d}.m4a",
                start_sec=float(start),
                end_sec=float(end),
            )
        )
    return chunks


def should_chunk_asr(
    duration_sec: float,
    *,
    force: bool = False,
) -> bool:
    """True se la durata richiede chunking (e chunking è abilitato)."""
    if force:
        return True
    if not asr_chunking_enabled():
        return False
    return float(duration_sec or 0.0) >= float(asr_chunk_min_sec())


def _resolve_api_key(
    api_key: Optional[str] = None,
    *,
    user_id: Optional[Union[int, str]] = None,
) -> str:
    """
    Stessa catena di SmartService / analisi SOAP:
    key esplicita → APIKeyManager (secrets → profilo user_id → session → env).
    """
    if api_key and str(api_key).strip():
        return str(api_key).strip()
    try:
        from core.api_key_manager import APIKeyManager

        key = APIKeyManager.get_gemini_api_key(user_id=user_id)
        if key:
            return str(key).strip()
    except Exception:
        pass
    return (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("ANETOMY_GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    ).strip()


def _missing_api_key_message(
    *,
    user_id: Optional[Union[int, str]] = None,
    had_explicit_key: bool = False,
) -> str:
    """Messaggio UI: key davvero assente vs bug di passaggio sessione Smart."""
    if had_explicit_key:
        return "API key Gemini passata vuota o non valida."
    if user_id is not None and user_id != "":
        return (
            "API key Gemini assente per questo account: "
            "non trovata nel profilo utente Osteodan né in secrets/env "
            "(GEMINI_API_KEY). Configurala nel profilo come per le analisi SOAP."
        )
    return (
        "API key Gemini non risolvibile: nessun user_id dalla sessione autenticata "
        "e nessuna key in secrets/env. Se le analisi SOAP funzionano, "
        "è un bug di passaggio sessione verso ASR (riavvia Gate/Smart)."
    )


def _wait_file_active(
    genai_mod,
    uploaded,
    *,
    timeout_sec: float = 180.0,
    progress: ProgressCb = None,
):
    """Attende stato ACTIVE sul file Gemini (processing asincrono)."""
    deadline = time.time() + timeout_sec
    state = getattr(getattr(uploaded, "state", None), "name", None) or ""
    poll = 0.5
    while state == "PROCESSING":
        if time.time() > deadline:
            raise TimeoutError(
                "Timeout in attesa dell'elaborazione del file audio su Gemini "
                f"(>{int(timeout_sec)}s). Riprova o spezza la registrazione."
            )
        _emit(progress, f"Elaborazione file su Gemini… ({state})")
        time.sleep(poll)
        poll = min(2.0, poll + 0.25)
        uploaded = genai_mod.get_file(uploaded.name)
        state = getattr(getattr(uploaded, "state", None), "name", None) or ""
    if state and state != "ACTIVE":
        raise RuntimeError(f"File audio Gemini non utilizzabile (stato={state}).")
    return uploaded


def _delete_remote_file(genai_mod, uploaded) -> None:
    name = getattr(uploaded, "name", None)
    if not name:
        return
    try:
        genai_mod.delete_file(name)
    except Exception as exc:
        logger.warning("Impossibile eliminare file ASR remoto Gemini (%s): %s", name, exc)


def _extract_response_text(response) -> str:
    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    # Fallback su candidates / parts
    try:
        parts = []
        for cand in getattr(response, "candidates", None) or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", None) or []:
                t = getattr(part, "text", None)
                if t:
                    parts.append(str(t))
        joined = "\n".join(parts).strip()
        if joined:
            return joined
    except Exception:
        pass
    raise RuntimeError("Risposta ASR Gemini vuota o non testuale.")


def _finish_reason_name(response) -> str:
    """Nome finish_reason del primo candidate (stringa upper), o ''."""
    try:
        for cand in getattr(response, "candidates", None) or []:
            fr = getattr(cand, "finish_reason", None)
            if fr is None:
                continue
            name = getattr(fr, "name", None)
            if name:
                return str(name).upper()
            return str(fr).upper()
    except Exception:
        pass
    return ""


def _assert_not_max_tokens(response, *, audio_sec: float = 0.0) -> None:
    """Fail se Gemini ha tagliato l’output per MAX_TOKENS."""
    reason = _finish_reason_name(response)
    if "MAX_TOKEN" in reason:
        cover = 0.0
        try:
            cover = estimate_transcript_coverage_sec(_extract_response_text(response))
        except Exception:
            pass
        audio = float(audio_sec or 0.0) or max(cover, 1.0)
        msg = format_asr_incomplete_msg(audio, cover)
        logger.warning("ASR finish_reason=MAX_TOKENS — %s", msg)
        raise AsrIncompleteError(msg)


def _asr_generation_config():
    """GenerationConfig con max_output_tokens dedicato ASR."""
    try:
        import google.generativeai as genai

        return genai.types.GenerationConfig(
            max_output_tokens=int(asr_max_output_tokens()),
            temperature=0.0,
        )
    except Exception:
        return {"max_output_tokens": int(asr_max_output_tokens()), "temperature": 0.0}


def _gemini_transcribe_once(
    genai_mod,
    gmodel,
    data: bytes,
    filename: str,
    *,
    mime: str,
    progress: ProgressCb = None,
    audio_sec_for_gate: float = 0.0,
) -> str:
    """
    Una chiamata Gemini (inline o Files API). Controlla MAX_TOKENS.
    Non applica sanitize/coverage globale.
    """
    suffix = Path(filename or "a.m4a").suffix.lower() or ".m4a"
    tmp_path: Optional[str] = None
    uploaded = None
    use_inline = len(data) <= DEFAULT_INLINE_MAX_BYTES
    gen_cfg = _asr_generation_config()
    try:
        if use_inline:
            _emit(progress, "Invio audio inline (senza Files API)…")
            audio_part = {"mime_type": mime, "data": data}
            response = gmodel.generate_content(
                [_ASR_PROMPT, audio_part],
                generation_config=gen_cfg,
            )
        else:
            _emit(progress, "Upload file su Gemini Files API…")
            fd, tmp_path = tempfile.mkstemp(prefix="anetomy_asr_", suffix=suffix)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
            uploaded = genai_mod.upload_file(
                path=tmp_path,
                mime_type=mime,
                display_name=f"colloquio_asr_tmp{suffix}",
            )
            uploaded = _wait_file_active(genai_mod, uploaded, progress=progress)
            _emit(progress, "Generazione trascrizione…")
            response = gmodel.generate_content(
                [_ASR_PROMPT, uploaded],
                generation_config=gen_cfg,
            )
        _assert_not_max_tokens(response, audio_sec=audio_sec_for_gate)
        return _extract_response_text(response)
    finally:
        if uploaded is not None:
            _delete_remote_file(genai_mod, uploaded)
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError as exc:
                logger.warning("Temp ASR non eliminato (%s): %s", tmp_path, exc)


def maybe_compress_audio_for_asr(
    data: bytes,
    filename: str,
    *,
    force: bool = False,
    progress: ProgressCb = None,
) -> Tuple[bytes, str, bool]:
    """
    Comprime audio con ffmpeg (se presente) per ridurre upload.

    Ritorna ``(bytes, filename, compressed)``.
    - Nessuna dipendenza Python nuova: solo binario ``ffmpeg`` nel PATH.
    - Se ffmpeg assente o fallisce → dati originali (documentato in UI).
    - Attiva se ``force``, oppure se size ≥ soglia warn / compress target.
    Privacy: temp locali eliminati sempre nel ``finally``.
    - Non tronca la durata: re-encode completo.
    """
    if not data:
        return data, filename, False
    size = len(data)
    should = force or size >= min(_COMPRESS_TARGET_BYTES, asr_warn_audio_bytes())
    if not should:
        return data, filename, False
    if not ffmpeg_available():
        logger.info(
            "ASR: file %s senza ffmpeg — upload originale (installa ffmpeg per comprimere).",
            format_bytes_it(size),
        )
        return data, filename, False

    suffix = Path(filename or "a.m4a").suffix.lower() or ".m4a"
    src_path: Optional[str] = None
    out_path: Optional[str] = None
    try:
        _emit(progress, "Compressione audio locale (ffmpeg, mono 16 kHz)…")
        fd_src, src_path = tempfile.mkstemp(prefix="anetomy_asr_src_", suffix=suffix)
        try:
            os.write(fd_src, data)
        finally:
            os.close(fd_src)
        fd_out, out_path = tempfile.mkstemp(prefix="anetomy_asr_cmp_", suffix=".m4a")
        os.close(fd_out)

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
            _FFMPEG_SAMPLE_RATE,
            "-c:a",
            "aac",
            "-b:a",
            _FFMPEG_AAC_BITRATE,
            out_path,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=180,
            check=False,
        )
        if proc.returncode != 0 or not os.path.isfile(out_path):
            err = (proc.stderr or b"").decode("utf-8", errors="replace")[:240]
            logger.warning("ASR ffmpeg compress fallita (rc=%s): %s", proc.returncode, err)
            return data, filename, False
        with open(out_path, "rb") as fh:
            compressed = fh.read()
        if not compressed or len(compressed) >= size:
            # Nessun guadagno → tieni originale
            return data, filename, False
        out_name = Path(filename or "colloquio.m4a").with_suffix(".m4a").name
        _emit(
            progress,
            f"Compresso {format_bytes_it(size)} → {format_bytes_it(len(compressed))}.",
        )
        return compressed, out_name, True
    except Exception as exc:
        logger.warning("ASR compressione saltata: %s", exc)
        return data, filename, False
    finally:
        for p in (src_path, out_path):
            if p:
                try:
                    os.unlink(p)
                except OSError:
                    pass


def transcribe_live_chunk(
    data: bytes,
    filename: str = "chunk.webm",
    *,
    apply_medical_fixes: bool = True,
    progress_callback: ProgressCb = None,
) -> str:
    """
    Trascrive un chunk mic breve con **Whisper locale** (sempre, no Gemini).

    Sanitize leggero (strip timestamp; anti-loop soft su chunk corti).
    Nessun coverage gate (durata chunk tipicamente 30–60s).
    """
    if not colloquio_asr_enabled():
        raise RuntimeError(
            "ASR colloquio disabilitato. Imposta ANETOMY_COLLOQUIO_ASR=1."
        )
    if not data:
        raise ValueError("Chunk audio vuoto.")
    limit = live_max_chunk_bytes()
    if len(data) > limit:
        raise ValueError(
            f"Chunk troppo grande ({format_bytes_it(len(data))}; "
            f"limite {format_bytes_it(limit)})."
        )
    from core.whisper_asr import transcribe_audio_whisper, whisper_install_hint

    try:
        text = transcribe_audio_whisper(
            data,
            filename or "chunk.webm",
            progress_callback=progress_callback,
        )
    except RuntimeError:
        raise
    except Exception as exc:
        msg = str(exc)
        if "not install" in msg.lower() or "No module" in msg:
            raise RuntimeError(whisper_install_hint()) from exc
        raise RuntimeError(f"Whisper live fallito: {exc}") from exc

    text = (text or "").strip()
    if not text:
        return ""
    # Chunk corti: strip timestamp; non fail-hard su anti-loop (meno critico).
    try:
        text = sanitize_asr_transcript(text, raise_on_loop=False)
    except AsrUnstableError:
        text = strip_asr_line_timestamps(text)
    if apply_medical_fixes and text:
        try:
            from services.gemini_service import apply_medical_asr_corrections

            text = apply_medical_asr_corrections(text)
        except Exception:
            pass
    return (text or "").strip()


def append_live_transcript(existing: str, chunk_text: str) -> str:
    """Unisce testo grezzo esistente + nuovo chunk (join hygiene / de-dup bordo)."""
    return join_asr_chunk_texts([(existing or "").strip(), (chunk_text or "").strip()])


def _transcribe_with_whisper_full(
    data: bytes,
    filename: str,
    *,
    apply_medical_fixes: bool = True,
    progress_callback: ProgressCb = None,
    max_bytes: Optional[int] = None,
) -> str:
    """Upload path con engine=whisper (file intero; coverage soft)."""
    from core.whisper_asr import transcribe_audio_whisper, whisper_install_hint

    if not data:
        raise ValueError("File audio vuoto.")
    limit = int(max_bytes if max_bytes is not None else asr_max_audio_bytes())
    if len(data) > limit:
        raise ValueError(
            f"Audio troppo grande ({format_bytes_it(len(data))}; "
            f"limite MVP {format_bytes_it(limit)}). "
            "Usa Registra live a chunk, oppure spezza il file."
        )
    if not is_supported_audio_filename(filename):
        raise ValueError(
            f"Formato non supportato ({filename}). "
            f"Usa: {', '.join(AUDIO_EXTENSIONS)}"
        )
    _emit(progress_callback, "Trascrizione Whisper locale…")
    try:
        text = transcribe_audio_whisper(
            data, filename, progress_callback=progress_callback
        )
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"{whisper_install_hint()} ({exc})") from exc
    text = (text or "").strip()
    if not text:
        raise RuntimeError("Trascrizione Whisper vuota.")
    try:
        text = sanitize_asr_transcript(text, raise_on_loop=True)
    except AsrUnstableError:
        _emit(progress_callback, ASR_UNSTABLE_MSG_IT)
        raise
    if apply_medical_fixes:
        try:
            from services.gemini_service import apply_medical_asr_corrections

            text = apply_medical_asr_corrections(text)
        except Exception:
            pass
    return text.strip()


def transcribe_audio_bytes(
    data: bytes,
    filename: str = "colloquio.m4a",
    *,
    api_key: Optional[str] = None,
    user_id: Optional[Union[int, str]] = None,
    model_name: Optional[str] = None,
    max_bytes: Optional[int] = None,
    apply_medical_fixes: bool = True,
    progress_callback: ProgressCb = None,
    compress: bool = True,
) -> str:
    """
    Trascrive audio in testo (Whisper locale default, o Gemini se engine=gemini).

    Sedute lunghe (Gemini): spezza in segmenti temporali (ffmpeg), trascrive,
    concatena con de-dup overlap, poi **coverage gate** + sanitize anti-loop.

    ``user_id`` (Smart autenticato) risolve la key dal profilo Osteodan
    come le analisi SOAP; in Clinica Streamlit basta la session (solo Gemini).
    """
    if not colloquio_asr_enabled():
        raise RuntimeError(
            "ASR colloquio disabilitato. Imposta ANETOMY_COLLOQUIO_ASR=1."
        )
    engine = asr_engine()
    if engine == "whisper":
        return _transcribe_with_whisper_full(
            data,
            filename,
            apply_medical_fixes=apply_medical_fixes,
            progress_callback=progress_callback,
            max_bytes=max_bytes,
        )
    if engine != "gemini":
        raise RuntimeError(
            f"Engine ASR sconosciuto: «{engine}». "
            "Usa whisper (default) o gemini (fallback upload)."
        )
    if not data:
        raise ValueError("File audio vuoto.")
    limit = int(max_bytes if max_bytes is not None else asr_max_audio_bytes())
    if len(data) > limit:
        raise ValueError(
            f"Audio troppo grande ({format_bytes_it(len(data))}; "
            f"limite MVP {format_bytes_it(limit)}). "
            "Spezza la registrazione in parti più corte e riprova."
        )
    if not is_supported_audio_filename(filename):
        raise ValueError(
            f"Formato non supportato ({filename}). "
            f"Usa: {', '.join(AUDIO_EXTENSIONS)}"
        )

    warn = asr_size_warning_it(len(data))
    if warn and len(data) <= limit:
        logger.info("ASR warning size: %s", warn)
        _emit(progress_callback, warn)

    had_explicit = api_key is not None
    key = _resolve_api_key(api_key, user_id=user_id)
    if not key:
        raise RuntimeError(
            _missing_api_key_message(
                user_id=user_id,
                had_explicit_key=had_explicit and not str(api_key or "").strip(),
            )
        )

    # Durata PRIMA della compressione: dopo AAC 32k la stima-da-size (112 kbps) mentirebbe.
    duration_sec, dur_source = resolve_audio_duration_sec(data, filename)

    work_data = data
    work_name = filename
    compressed = False
    if compress:
        work_data, work_name, compressed = maybe_compress_audio_for_asr(
            work_data,
            work_name,
            progress=progress_callback,
        )
        if len(work_data) > limit:
            raise ValueError(
                f"Audio ancora troppo grande dopo compressione "
                f"({format_bytes_it(len(work_data))}; limite {format_bytes_it(limit)}). "
                "Spezza la registrazione."
            )
        # Preferisci sempre ffprobe sul file di lavoro (stessa durata, misura precisa).
        probed = probe_audio_duration_sec(work_data, work_name)
        if probed is not None and probed > 0:
            duration_sec, dur_source = float(probed), "ffprobe"

    logger.info(
        "ASR durata: %.1fs (source=%s) size=%s compressed=%s",
        duration_sec,
        dur_source,
        len(work_data),
        compressed,
    )

    use_chunks = should_chunk_asr(duration_sec)
    if use_chunks and not ffmpeg_available():
        raise RuntimeError(
            f"Seduta lunga (~{duration_sec / 60.0:.0f} min): serve **ffmpeg** nel PATH "
            "per la trascrizione a segmenti (altrimenti Gemini tronca a metà). "
            "Installa ffmpeg, oppure usa **Registra live (Whisper)** / file testo, "
            "oppure spezza manualmente la registrazione. "
            "Per forzare (sconsigliato) una sola chiamata: "
            "ANETOMY_COLLOQUIO_ASR_CHUNKING=0."
        )

    mime = guess_audio_mime(work_name)
    model = (model_name or asr_model_name()).strip() or "gemini-2.5-flash-lite"
    eea = asr_preferred_eea_location()
    logger.info(
        "ASR colloquio: mime=%s size=%s compressed=%s model=%s eea_pref=%s "
        "chunking=%s (solo trascrizione; no SOAP)",
        mime,
        len(work_data),
        compressed,
        model,
        eea,
        use_chunks,
    )
    wall = estimate_asr_wall_minutes(len(work_data))
    if use_chunks:
        n_est = max(1, int(duration_sec / max(60.0, asr_chunk_sec() - asr_chunk_overlap_sec())) + 1)
        wall = max(wall, n_est * 0.8)
    _emit(
        progress_callback,
        f"Avvio trascrizione ({format_bytes_it(len(work_data))}, "
        f"~{duration_sec / 60.0:.0f} min audio, modello {model}"
        f"{', chunked' if use_chunks else ''}; "
        f"attesa tipica ~{wall:.0f} min)…",
    )

    import google.generativeai as genai

    genai.configure(api_key=key)
    gmodel = genai.GenerativeModel(model)

    raw_parts: List[str] = []
    if use_chunks:
        chunks = build_audio_chunks(
            work_data,
            work_name,
            duration_sec,
            progress=progress_callback,
        )
        for i, ch in enumerate(chunks):
            _emit(
                progress_callback,
                f"Trascrizione segmento {i + 1}/{len(chunks)} "
                f"({ch.start_sec / 60.0:.1f}–{ch.end_sec / 60.0:.1f} min)…",
            )
            part = _gemini_transcribe_once(
                genai,
                gmodel,
                ch.data,
                ch.filename,
                mime=guess_audio_mime(ch.filename),
                progress=progress_callback,
                audio_sec_for_gate=ch.duration_sec,
            )
            # Coverage locale sul pezzo: solo stima chars (timestampi spesso da 00:00).
            try:
                assert_transcript_covers_audio(
                    part,
                    ch.duration_sec,
                    min_ratio=max(0.55, asr_coverage_ratio() - 0.15),
                    prefer_timestamps=False,
                )
            except AsrIncompleteError:
                _emit(
                    progress_callback,
                    f"Segmento {i + 1}/{len(chunks)} incompleto rispetto alla durata.",
                )
                raise
            raw_parts.append(part)
        text = join_asr_chunk_texts(raw_parts)
    else:
        text = _gemini_transcribe_once(
            genai,
            gmodel,
            work_data,
            work_name,
            mime=mime,
            progress=progress_callback,
            audio_sec_for_gate=duration_sec,
        )

    text = (text or "").strip()
    if not text:
        raise RuntimeError("Trascrizione ASR vuota.")

    _emit(progress_callback, f"Trascrizione ricevuta ({len(text)} caratteri).")

    # Coverage gate GLOBALE (monolite): timestamp grezzi se presenti, altrimenti chars.
    # Path chunked: i segmenti sono già verificati; skip gate globale basato su
    # timestamp relativi che ripartono da 00:00 su ogni pezzo.
    if (
        not use_chunks
        and duration_sec >= _COVERAGE_GATE_MIN_AUDIO_SEC
        and dur_source in ("ffprobe", "size_estimate")
    ):
        try:
            assert_transcript_covers_audio(text, duration_sec, prefer_timestamps=True)
        except AsrIncompleteError as exc:
            _emit(progress_callback, str(exc))
            raise

    try:
        text = sanitize_asr_transcript(text, raise_on_loop=True)
    except AsrUnstableError:
        _emit(progress_callback, ASR_UNSTABLE_MSG_IT)
        raise
    if not text:
        raise RuntimeError("Trascrizione ASR vuota dopo pulizia timestamp.")

    if apply_medical_fixes:
        try:
            from services.gemini_service import apply_medical_asr_corrections

            text = apply_medical_asr_corrections(text)
        except Exception:
            pass
    return text.strip()


def privacy_notice_it() -> str:
    """Messaggio consenso/UI (italiano) per Clinica."""
    engine = asr_engine()
    hard = format_bytes_it(asr_max_audio_bytes())
    warn = format_bytes_it(asr_warn_audio_bytes())
    live_sec = int(live_chunk_sec())
    if engine == "whisper":
        return (
            "**ASR Whisper locale (legacy, non esposto in UI Colloquio).** "
            f"Modello `{_whisper_model_label()}` "
            "(`ANETOMY_WHISPER_MODEL`, device `ANETOMY_WHISPER_DEVICE`). "
            "Voce in-app: Web Speech Dettatura. "
            "SOAP / Step1 usano **solo il testo** dopo anonimizzazione. "
            f"Limite upload: {hard} (avviso ~{warn}). "
            f"(live_chunk legacy ~{live_sec}s)."
        )
    loc = asr_preferred_eea_location()
    model = asr_model_name()
    chunk_txt = (
        f"Chunking temporale **ON** (segmenti ~{int(asr_chunk_sec()) // 60} min se audio "
        f"≥{int(asr_chunk_min_sec()) // 60} min; overlap {int(asr_chunk_overlap_sec())}s)."
        if asr_chunking_enabled()
        else "Chunking temporale **OFF** (`ANETOMY_COLLOQUIO_ASR_CHUNKING=0`)."
    )
    ffmpeg_hint = (
        "ffmpeg trovato: compressione + chunking disponibili."
        if ffmpeg_available()
        else "Installa **ffmpeg** nel PATH per comprimere e spezzare sedute lunghe; "
        "senza ffmpeg le sedute ≥10 min vengono **rifiutate** (evita grezzo a metà)."
    )
    return (
        "**Audio → trascrizione (ASR), non SOAP diretto.** "
        f"Engine upload `{engine}` (`ANETOMY_COLLOQUIO_ASR_ENGINE`). "
        f"**Registra live** resta su Whisper locale (chunk ~{live_sec}s). "
        "Con engine gemini l’upload invia audio a **Gemini solo per la trascrizione** "
        f"(modello `{model}`; preferenza UE: `{loc}`); "
        "poi eliminato (temp + remoto). **Non** archiviato in DB. "
        "SOAP / Step1: **solo testo** anonimizzato. "
        f"{chunk_txt} "
        "Gate: copertura insufficiente → rifiuto; strip timestamp; loop → rifiuto "
        f"(«{ASR_UNSTABLE_MSG_IT}»). "
        f"Limite file: {hard} (avviso ~{warn}). {ffmpeg_hint}"
    )
