# -*- coding: utf-8 -*-
"""Ancora timing clinico relativo alla ``data_colloquio`` della seduta fonte.

Sempre (ogni seduta/paziente): un orologio relativo («N giorni/settimane/mesi fa»,
«ieri») è significativo solo vs la seduta in cui è stato detto. Riusato mesi dopo
(Smart Step4 / evolutiva) diventa un orologio falso. Qui:

1. in persistenza Motivo/storia: converte relative → forma ancorata privacy-safe
   (mese+anno senza giorno, es. «verso fine giugno 2026»);
2. in merge cross-seduta: toglie orologi relativi ancora fluttuanti dal testo
   corrente se non già ancorati.

Corpus-general: nessun pattern paziente- o colloquio-specifico.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

_MONTHS_IT = (
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)

# già ancorato a calendario (mese[+anno]) o a «prima della seduta di <mese>»
_RX_ALREADY_ANCHORED = re.compile(
    r"(?i)\b(?:"
    r"(?:inizio|met[aà]|fine|verso(?:\s+(?:inizio|met[aà]|fine))?)\s+"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)"
    r"(?:\s+(?:19|20)\d{2})?"
    r"|"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)\s+(?:19|20)\d{2}"
    r"|"
    r"prima\s+della\s+seduta\s+di\s+"
    r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)"
    r")\b"
)

# «(circa|all'incirca|verso)? N (giorno|giorni|settimana|…) fa»
# oppure «N giorni prima della visita/seduta/consulto»
_RX_RELATIVE = re.compile(
    r"(?i)(?P<approx>\b(?:circa|all['’]incirca|verso|quasi)\s+)?"
    r"(?P<num>\d{1,3})\s*"
    r"(?P<unit>giorn[oi]|settiman[ae]|mes[ei]|ann[oi])\s+"
    r"(?P<mode>fa|prima\s+dell[a'’]\s*(?:visita|seduta|consulto|colloquio))"
)

_RX_IERI = re.compile(
    r"(?i)\b(?P<approx>circa\s+|verso\s+)?"
    r"(?P<word>l['’]altro\s+ieri|ieri)\b"
)

_RX_DA_UNITA = re.compile(
    r"(?i)\bda\s+(?P<approx>circa\s+|all['’]incirca\s+)?"
    r"(?P<num>\d{1,3})\s*"
    r"(?P<unit>giorn[oi]|settiman[ae]|mes[ei]|ann[oi])\b"
)


def parse_data_colloquio(raw: Any) -> Optional[date]:
    """Estrae ``date`` da stringa ISO/datetime/date; None se assente/invalida."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    s = str(raw).strip()
    if not s:
        return None
    # "2026-07-07 14:20" / "2026-07-07T14:20:00" / "2026-07-07"
    head = s[:19].replace("T", " ")
    for fmt, n in (
        ("%Y-%m-%d %H:%M:%S", 19),
        ("%Y-%m-%d %H:%M", 16),
        ("%Y-%m-%d", 10),
    ):
        try:
            return datetime.strptime(head[:n], fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _unit_to_days(num: int, unit: str) -> int:
    u = (unit or "").lower()
    if u.startswith("giorn"):
        return num
    if u.startswith("settiman"):
        return num * 7
    if u.startswith("mes"):
        return num * 30
    if u.startswith("ann"):
        return num * 365
    return num


def format_anchored_month(event: date, *, approx: bool = True) -> str:
    """Forma privacy-safe: mese+anno senza giorno calendario.

    Terzi di mese → «verso inizio / a metà / verso fine <mese> <anno>».
    """
    month = _MONTHS_IT[event.month - 1]
    year = event.year
    day = event.day
    if day <= 10:
        phase = "verso inizio"
    elif day <= 20:
        phase = "a metà"
    else:
        phase = "verso fine"
    # «verso inizio/fine» e «a metà» sono già approssimati — evita «circa verso…»
    body = f"{phase} {month} {year}"
    if approx and not phase.startswith(("verso", "a ")):
        return f"circa {body}"
    return body


def _replace_relative_match(m: re.Match, seduta: date) -> str:
    span_start = m.start()
    # Se subito dopo c'è già un ancoraggio calendario, non toccare
    tail = m.string[m.end() : m.end() + 48]
    if _RX_ALREADY_ANCHORED.search(tail):
        return m.group(0)
    # Se la frase contiene già mese+anno a sinistra vicino, lascia
    head = m.string[max(0, span_start - 40) : span_start]
    if _RX_ALREADY_ANCHORED.search(head):
        return m.group(0)

    num = int(m.group("num"))
    days = _unit_to_days(num, m.group("unit"))
    event = seduta - timedelta(days=days)
    # «circa» se l'originale lo aveva o se unità grezze (mesi/anni)
    had_approx = bool(m.group("approx"))
    unit = (m.group("unit") or "").lower()
    approx = had_approx or unit.startswith("mes") or unit.startswith("ann")
    return format_anchored_month(event, approx=approx)


def _replace_ieri_match(m: re.Match, seduta: date) -> str:
    word = (m.group("word") or "").lower().replace("'", "'")
    if "altro" in word:
        event = seduta - timedelta(days=2)
    else:
        event = seduta - timedelta(days=1)
    return format_anchored_month(event, approx=bool(m.group("approx")))


def _replace_da_unita_match(m: re.Match, seduta: date) -> str:
    """«da (circa) N giorni/settimane» ≈ onset N unità fa → mese ancorato."""
    span_start = m.start()
    tail = m.string[m.end() : m.end() + 48]
    if _RX_ALREADY_ANCHORED.search(tail):
        return m.group(0)
    head = m.string[max(0, span_start - 40) : span_start]
    if _RX_ALREADY_ANCHORED.search(head):
        return m.group(0)
    num = int(m.group("num"))
    days = _unit_to_days(num, m.group("unit"))
    event = seduta - timedelta(days=days)
    unit = (m.group("unit") or "").lower()
    approx = bool(m.group("approx")) or unit.startswith("mes") or unit.startswith("ann")
    return format_anchored_month(event, approx=approx)


def anchor_relative_time_phrases(text: str, data_colloquio: Any) -> str:
    """Converte relative fluttuanti in forma ancorata a ``data_colloquio``.

    Se manca la data seduta, lascia il testo invariato.
    Non riscrive frasi già ancorate a mese/anno.
    Sempre corpus-general: nessuna eccezione per paziente/colloquio.
    """
    t = str(text or "")
    if not t.strip():
        return t
    seduta = parse_data_colloquio(data_colloquio)
    if seduta is None:
        return t

    def _rel(m: re.Match) -> str:
        return _replace_relative_match(m, seduta)

    def _ieri(m: re.Match) -> str:
        return _replace_ieri_match(m, seduta)

    def _da(m: re.Match) -> str:
        return _replace_da_unita_match(m, seduta)

    out = _RX_RELATIVE.sub(_rel, t)
    out = _RX_DA_UNITA.sub(_da, out)
    out = _RX_IERI.sub(_ieri, out)
    return out


def strip_unanchored_relative_clock(text: str) -> str:
    """Toglie orologi relativi fluttuanti (per merge cross-seduta).

    Lascia il fatto clinico; rimuove «N giorni/settimane/mesi fa», «da N …»
    e «ieri» non già seguiti/preceduti da ancoraggio mese.
    """
    t = str(text or "")
    if not t.strip():
        return t

    def _drop_if_floating(m: re.Match) -> str:
        tail = m.string[m.end() : m.end() + 48]
        head = m.string[max(0, m.start() - 40) : m.start()]
        if _RX_ALREADY_ANCHORED.search(tail) or _RX_ALREADY_ANCHORED.search(head):
            return m.group(0)
        return ""

    out = _RX_RELATIVE.sub(_drop_if_floating, t)
    out = _RX_DA_UNITA.sub(_drop_if_floating, out)
    out = _RX_IERI.sub(_drop_if_floating, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = re.sub(r"([,;:]){2,}", r"\1", out)
    out = re.sub(r"\s+\.", ".", out)
    return out.strip(" ,;")


def has_unanchored_relative_clock(text: str) -> bool:
    """True se resta un «N … fa» / «da N …» / ieri non ancorato a mese."""
    t = str(text or "")
    if not t.strip():
        return False
    for rx in (_RX_RELATIVE, _RX_DA_UNITA, _RX_IERI):
        for m in rx.finditer(t):
            tail = t[m.end() : m.end() + 48]
            head = t[max(0, m.start() - 40) : m.start()]
            if not (
                _RX_ALREADY_ANCHORED.search(tail) or _RX_ALREADY_ANCHORED.search(head)
            ):
                return True
    return False


_SUBJECTIVE_KEYS = (
    "descrizione_sintomi",
    "storia_clinica",
    "evoluzione",
    "motivo_consulto",
    "sintomi_correlati",
    "sintomi_associati",
)


def anchor_soap_subjective_relative_times(
    soap: Optional[Dict[str, Any]],
    data_colloquio: Any,
) -> Optional[Dict[str, Any]]:
    """Ancora relative in campi Motivo/storia della SOAP (in-place)."""
    if not isinstance(soap, dict):
        return soap
    seduta = parse_data_colloquio(data_colloquio)
    if seduta is None:
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    for k in _SUBJECTIVE_KEYS:
        v = sub.get(k)
        if isinstance(v, str) and v.strip():
            nv = anchor_relative_time_phrases(v, seduta)
            if nv != v:
                sub[k] = nv
        elif isinstance(v, list):
            sub[k] = [
                anchor_relative_time_phrases(str(x), seduta)
                if isinstance(x, str)
                else x
                for x in v
            ]
    soap["subjective"] = sub
    # Motivo polish before-snapshot (se presente) — allinea mem≠DB
    before = soap.get("_soap_section_polish_before")
    if isinstance(before, dict):
        for k in ("descrizione_sintomi", "storia_clinica"):
            v = before.get(k)
            if isinstance(v, str) and v.strip():
                before[k] = anchor_relative_time_phrases(v, seduta)
    return soap


def reanchor_or_strip_for_cross_seduta(
    text: str,
    *,
    source_data_colloquio: Any = None,
) -> str:
    """Per testo storico riusato su seduta successiva.

    Se c'è ``source_data_colloquio``, ancora; altrimenti strip dell'orologio relativo.
    """
    t = str(text or "")
    if not t.strip():
        return t
    if parse_data_colloquio(source_data_colloquio) is not None:
        return anchor_relative_time_phrases(t, source_data_colloquio)
    return strip_unanchored_relative_clock(t)
