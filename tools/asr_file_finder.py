# -*- coding: utf-8 -*-
"""Trova file ASR (.txt) in cartella Pazienti-Audio per colloquio."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_MESI = {
    1: ("gen", "gennaio"),
    2: ("feb", "febbraio"),
    3: ("mar", "marzo"),
    4: ("apr", "aprile"),
    5: ("mag", "maggio"),
    6: ("giu", "giugno"),
    7: ("lug", "luglio"),
    8: ("ago", "agosto"),
    9: ("set", "settembre"),
    10: ("ott", "ottobre"),
    11: ("nov", "novembre"),
    12: ("dic", "dicembre"),
}

_FNAME = re.compile(
    r"(\d{1,2})\s+(\w{3,9})\s+alle\s+ore\s+(\d{1,2})-(\d{2})\.txt$",
    re.IGNORECASE,
)


def _norm_prefix(text: str, n: int = 160) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    return t[:n]


def _parse_data_colloquio(raw) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    if not raw:
        return None
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(str(raw).strip(), fmt)
        except ValueError:
            continue
    return None


def _mese_num(nome: str) -> int | None:
    n = (nome or "").strip().lower()[:3]
    for num, (abbr, _full) in _MESI.items():
        if n == abbr or n == _full[:3]:
            return num
    return None


def _parse_asr_filename(path: Path) -> tuple[int, int, int, int] | None:
    m = _FNAME.search(path.name)
    if not m:
        return None
    day = int(m.group(1))
    month = _mese_num(m.group(2))
    if month is None:
        return None
    hour = int(m.group(3))
    minute = int(m.group(4))
    return day, month, hour, minute


def _time_distance_minutes(dt: datetime, hour: int, minute: int) -> int:
    return abs((dt.hour * 60 + dt.minute) - (hour * 60 + minute))


def index_asr_files(audio_root: Path) -> list[tuple[Path, int, int, int, int]]:
    """Elenco (path, day, month, hour, minute) per ogni .txt riconosciuto."""
    if not audio_root.is_dir():
        return []
    out: list[tuple[Path, int, int, int, int]] = []
    for path in audio_root.rglob("*.txt"):
        parsed = _parse_asr_filename(path)
        if parsed:
            day, month, hour, minute = parsed
            out.append((path, day, month, hour, minute))
    return out


def find_asr_for_colloquio(
    colloquio: dict,
    audio_root: Path,
    *,
    max_time_delta_min: int = 90,
    min_prefix_match: float = 0.35,
) -> Path | None:
    """
    Cerca il file ASR più plausibile per un colloquio.

    1. Filtra per giorno/mese da `data_colloquio` (± tolleranza oraria).
    2. Se il grezzo in DB esiste, preferisce il file con prefisso testuale simile.
    """
    dt = _parse_data_colloquio(colloquio.get("data_colloquio"))
    if dt is None:
        return None

    grezzo = (colloquio.get("testo_colloquio_grezzo") or colloquio.get("testo_colloquio") or "").strip()
    grezzo_prefix = _norm_prefix(grezzo) if grezzo else ""

    indexed = index_asr_files(audio_root)
    if not indexed:
        return None

    day_candidates: list[tuple[Path, int]] = []
    for path, day, month, hour, minute in indexed:
        if day != dt.day or month != dt.month:
            continue
        delta = _time_distance_minutes(dt, hour, minute)
        if delta <= max_time_delta_min:
            day_candidates.append((path, delta))

    if not day_candidates and grezzo_prefix:
        for path, day, month, _hour, _minute in indexed:
            if day != dt.day or month != dt.month:
                continue
            day_candidates.append((path, 9999))

    if not day_candidates:
        return None

    if not grezzo_prefix:
        day_candidates.sort(key=lambda x: x[1])
        return day_candidates[0][0]

    scored: list[tuple[float, int, Path]] = []
    for path, delta in day_candidates:
        try:
            asr_prefix = _norm_prefix(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if not asr_prefix:
            continue
        common = sum(1 for a, b in zip(grezzo_prefix, asr_prefix) if a == b)
        ratio = common / max(len(grezzo_prefix), len(asr_prefix), 1)
        scored.append((ratio, delta, path))

    if not scored:
        day_candidates.sort(key=lambda x: x[1])
        return day_candidates[0][0]

    scored.sort(key=lambda x: (-x[0], x[1]))
    best_ratio, _best_delta, best_path = scored[0]
    if best_ratio >= min_prefix_match:
        return best_path
    if len(scored) == 1:
        return best_path
    return None
