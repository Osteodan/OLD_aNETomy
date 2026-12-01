# -*- coding: utf-8 -*-
"""Parsing IT + proposta slot libero (voce/testo Agenda)."""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple


_WEEKDAYS = {
    "lunedi": 0,
    "martedi": 1,
    "mercoledi": 2,
    "giovedi": 3,
    "venerdi": 4,
    "sabato": 5,
    "domenica": 6,
}

_WEEKDAY_ALT = "|".join(sorted(_WEEKDAYS.keys(), key=len, reverse=True))

_MONTHS = {
    "gennaio": 1,
    "gen": 1,
    "febbraio": 2,
    "feb": 2,
    "marzo": 3,
    "mar": 3,
    "aprile": 4,
    "apr": 4,
    "maggio": 5,
    "mag": 5,
    "giugno": 6,
    "giu": 6,
    "luglio": 7,
    "lug": 7,
    "agosto": 8,
    "ago": 8,
    "settembre": 9,
    "set": 9,
    "sett": 9,
    "ottobre": 10,
    "ott": 10,
    "novembre": 11,
    "nov": 11,
    "dicembre": 12,
    "dic": 12,
}

_MONTH_ALT = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))

_NUM_WORDS = {
    "un": 1,
    "uno": 1,
    "una": 1,
    "due": 2,
    "tre": 3,
    "quattro": 4,
    "cinque": 5,
    "sei": 6,
    "sette": 7,
    "otto": 8,
    "nove": 9,
    "dieci": 10,
    "undici": 11,
    "dodici": 12,
}

# Fasce orarie soft (inizio, fine, centro preferito)
_FASCE: List[Tuple[re.Pattern, str, str, str, str]] = [
    (
        re.compile(r"\b(?:primo\s+pomeriggio|dopo\s+pranzo)\b"),
        "primo_pomeriggio",
        "12:30",
        "15:30",
        "14:00",
    ),
    (
        re.compile(
            r"\b(?:tardo\s+pomeriggio|tardo\s+pom|pomeriggio\s+tardi|"
            r"dal\s+pomeriggio\s+tardi)\b"
        ),
        "tardo_pomeriggio",
        "16:00",
        "19:00",
        "17:30",
    ),
    (
        re.compile(r"\bpomeriggio\b"),
        "pomeriggio",
        "14:00",
        "18:00",
        "16:00",
    ),
    (
        re.compile(r"\bmattina\b"),
        "mattina",
        "08:00",
        "12:00",
        "10:00",
    ),
    (
        re.compile(r"\bsera\b"),
        "sera",
        "18:00",
        "21:00",
        "19:00",
    ),
]


def _fold_accents(s: str) -> str:
    nk = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in nk if unicodedata.category(c) != "Mn")


def _norm(s: str) -> str:
    return _fold_accents((s or "").strip().lower())


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + int(months)) // 12
    m = (d.month - 1 + int(months)) % 12 + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last))


def _weekday_on_or_after(d: date, weekday: int) -> date:
    delta = (int(weekday) - d.weekday()) % 7
    return d + timedelta(days=delta)


def _next_weekday(oggi: date, weekday: int) -> date:
    delta = (weekday - oggi.weekday()) % 7
    if delta == 0:
        delta = 7
    return oggi + timedelta(days=delta)


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _resolve_year(base: date, month: int, day: int, year: Optional[int]) -> Optional[date]:
    if year is not None:
        return _safe_date(year, month, day)
    cand = _safe_date(base.year, month, day)
    if cand is None:
        return None
    if cand < base:
        cand = _safe_date(base.year + 1, month, day)
    return cand


def _parse_number_token(tok: str) -> Optional[int]:
    tok = (tok or "").strip().lower()
    if tok.isdigit():
        return int(tok)
    return _NUM_WORDS.get(tok)


def _extract_weekday(t: str) -> Optional[int]:
    m = re.search(rf"\b({_WEEKDAY_ALT})\b", t)
    if not m:
        return None
    return _WEEKDAYS[m.group(1)]


def _parse_relative_anchor(t: str, base: date) -> Tuple[Optional[date], bool, Optional[int]]:
    """
    Ritorna (ancoraggio, cue, mesi) dove mesi!=None se unità=mesi
    (timedelta mesi non è preciso → usiamo _add_months).
    """
    m = re.search(
        r"\btra\s+(\d{1,3}|un|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
        r"undici|dodici)\s+"
        r"(giorni|giorno|settimane|settimana|mesi|mese)\b",
        t,
    )
    if not m:
        return None, False, None
    n = _parse_number_token(m.group(1))
    if not n or n < 1:
        return None, True, None
    unit = m.group(2)
    if unit.startswith("giorn"):
        return base + timedelta(days=n), True, None
    if unit.startswith("settiman"):
        return base + timedelta(days=7 * n), True, None
    if unit.startswith("mes"):
        return _add_months(base, n), True, n
    return None, True, None


def _month_year_for_range(base: date, month: int) -> int:
    """Anno sensato per un mese nominato (se il mese è già finito → anno+1)."""
    last = calendar.monthrange(base.year, month)[1]
    end_this = date(base.year, month, last)
    if end_this < base:
        return base.year + 1
    return base.year


def _parse_month_half(
    t: str, base: date
) -> Optional[Tuple[date, date]]:
    """
    «prima/seconda metà di novembre» → (inizio, fine) inclusivi.
    Prima metà: 1–15; seconda: 16–ultimo.
    """
    m = re.search(
        rf"\b(?:nella\s+|in\s+)?(?:la\s+)?"
        rf"(prima|seconda)\s+meta\s+"
        rf"(?:di\s+|del\s+|d['’]\s*)?({_MONTH_ALT})\b",
        t,
    )
    if not m:
        return None
    half = m.group(1)
    month = _MONTHS[m.group(2)]
    year = _month_year_for_range(base, month)
    last = calendar.monthrange(year, month)[1]
    if half == "prima":
        return date(year, month, 1), date(year, month, min(15, last))
    return date(year, month, min(16, last)), date(year, month, last)


def _first_weekday_in_range(
    start: date, end: date, weekday: int
) -> Optional[date]:
    d = _weekday_on_or_after(start, weekday)
    if d <= end:
        return d
    return None


def _parse_italian_date(
    t: str, base: date
) -> Dict[str, Any]:
    """
    Riconosce date IT.
    Chiavi: giorno, cue, weekday_richiesto, range_inizio, range_fine, incompleto.
    """
    empty = {
        "giorno": None,
        "cue": False,
        "weekday_richiesto": None,
        "range_inizio": None,
        "range_fine": None,
        "incompleto": False,
    }

    if "dopodomani" in t:
        return {**empty, "giorno": base + timedelta(days=2), "cue": True}
    if re.search(r"\bdomani\b", t):
        return {**empty, "giorno": base + timedelta(days=1), "cue": True}
    if re.search(r"\boggi\b", t):
        return {**empty, "giorno": base, "cue": True}

    # Absolute: 12 ottobre [2026]
    m_named = re.search(
        rf"\b(?:il\s+giorno\s+|giorno\s+)?(\d{{1,2}})\s+({_MONTH_ALT})"
        rf"(?:\s+(\d{{4}}))?\b",
        t,
    )
    if m_named:
        dd = int(m_named.group(1))
        mm = _MONTHS[m_named.group(2)]
        yy = int(m_named.group(3)) if m_named.group(3) else None
        resolved = _resolve_year(base, mm, dd, yy)
        if resolved:
            return {**empty, "giorno": resolved, "cue": True}

    # 12/10, 12-10-2026
    mdate = re.search(r"\b(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?\b", t)
    if mdate:
        dd, mm = int(mdate.group(1)), int(mdate.group(2))
        yy_raw = mdate.group(3)
        yy = None
        if yy_raw:
            y = int(yy_raw)
            yy = y + 2000 if y < 100 else y
        if 1 <= mm <= 12 and 1 <= dd <= 31:
            resolved = _resolve_year(base, mm, dd, yy)
            if resolved:
                return {**empty, "giorno": resolved, "cue": True}

    # «prima/seconda metà di [mese]» ± weekday (prima del bare «questo giovedì»)
    half = _parse_month_half(t, base)
    wd = _extract_weekday(t)
    if half is not None:
        r0, r1 = half
        if wd is not None:
            hit = _first_weekday_in_range(r0, r1, wd)
            if hit is None:
                return {
                    **empty,
                    "giorno": None,
                    "cue": True,
                    "weekday_richiesto": wd,
                    "range_inizio": r0,
                    "range_fine": r1,
                    "incompleto": True,
                }
            return {
                **empty,
                "giorno": hit,
                "cue": True,
                "weekday_richiesto": wd,
                "range_inizio": r0,
                "range_fine": r1,
            }
        return {
            **empty,
            "giorno": r0,
            "cue": True,
            "range_inizio": r0,
            "range_fine": r1,
        }

    # Relative «tra N …» ± weekday
    anchor, rel_cue, _mesi = _parse_relative_anchor(t, base)
    if rel_cue:
        if anchor is None:
            return {**empty, "giorno": None, "cue": True, "weekday_richiesto": wd}
        if wd is not None:
            return {
                **empty,
                "giorno": _weekday_on_or_after(anchor, wd),
                "cue": True,
                "weekday_richiesto": wd,
            }
        return {**empty, "giorno": anchor, "cue": True}

    # «mercoledì prossimo»
    m_prox = re.search(
        rf"\b({_WEEKDAY_ALT})\s+prossim[oa]\b|\bprossim[oa]\s+({_WEEKDAY_ALT})\b",
        t,
    )
    if m_prox:
        name = m_prox.group(1) or m_prox.group(2)
        wdx = _WEEKDAYS[name]
        return {
            **empty,
            "giorno": _next_weekday(base, wdx),
            "cue": True,
            "weekday_richiesto": wdx,
        }

    # weekday solo / «questo giovedì» (solo se non c'è già un mese/finestra)
    if wd is not None and not re.search(rf"\b({_MONTH_ALT})\b", t):
        # «questo|sta settimana» → prossimo weekday (oggi escluso se già passato)
        return {
            **empty,
            "giorno": _next_weekday(base, wd),
            "cue": True,
            "weekday_richiesto": wd,
        }

    # Mese + weekday senza metà (es. «giovedì di novembre») → primo weekday del mese
    m_mese_wd = re.search(
        rf"\b(?:di\s+|del\s+|in\s+)?({_MONTH_ALT})\b",
        t,
    )
    if wd is not None and m_mese_wd:
        month = _MONTHS[m_mese_wd.group(1)]
        year = _month_year_for_range(base, month)
        r0 = date(year, month, 1)
        r1 = date(year, month, calendar.monthrange(year, month)[1])
        if r0 < base <= r1:
            r0 = base
        hit = _first_weekday_in_range(r0, r1, wd)
        if hit:
            return {
                **empty,
                "giorno": hit,
                "cue": True,
                "weekday_richiesto": wd,
                "range_inizio": r0,
                "range_fine": r1,
            }

    # «il giorno 12» senza mese
    m_solo = re.search(r"\b(?:il\s+)?giorno\s+(\d{1,2})\b", t)
    if m_solo:
        dd = int(m_solo.group(1))
        if 1 <= dd <= 31:
            resolved = _resolve_year(base, base.month, dd, None)
            if resolved is None and base.month < 12:
                resolved = _resolve_year(base, base.month + 1, dd, None)
            if resolved:
                return {**empty, "giorno": resolved, "cue": True}

    if re.search(rf"\b({_MONTH_ALT})\b", t):
        return {**empty, "giorno": None, "cue": True, "incompleto": True}

    return empty


def _parse_fascia(t: str) -> Optional[Dict[str, str]]:
    # «dopo le 15» / «dopo le ore 15» / «dopo le 15:30»
    m_dopo = re.search(
        r"\bdopo\s+(?:le\s+)?(?:ore\s+)?(\d{1,2})(?::(\d{2}))?\b",
        t,
    )
    if m_dopo:
        hh = int(m_dopo.group(1))
        mm = int(m_dopo.group(2) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            ora = f"{hh:02d}:{mm:02d}"
            return {
                "fascia_key": "dopo_le",
                "fascia_inizio": ora,
                "fascia_fine": "23:59",
                "preferred_ora": ora,
            }
    # «dalle 15» / «dal le 15 in poi»
    m_dalle = re.search(
        r"\bdall[ae]\s+(?:ore\s+)?(\d{1,2})(?::(\d{2}))?\b",
        t,
    )
    if m_dalle:
        hh = int(m_dalle.group(1))
        mm = int(m_dalle.group(2) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            ora = f"{hh:02d}:{mm:02d}"
            return {
                "fascia_key": "dopo_le",
                "fascia_inizio": ora,
                "fascia_fine": "23:59",
                "preferred_ora": ora,
            }
    for pat, key, inizio, fine, centro in _FASCE:
        if pat.search(t):
            return {
                "fascia_key": key,
                "fascia_inizio": inizio,
                "fascia_fine": fine,
                "preferred_ora": centro,
            }
    return None


def _parse_preferred_ora(t: str, default_ora: str) -> Tuple[str, bool]:
    """Ora soft: intorno/verso/circa/alle ore/le 12 / 12:00 (non «dopo le»)."""
    if re.search(r"\bdopo\s+(?:le\s+)?(?:ore\s+)?\d", t):
        # gestito come fascia «dopo_le»
        return default_ora, False
    patterns = (
        r"(?:intorno|verso|circa)\s+(?:alle\s+)?(?:ore\s+)?(?:le\s+)?"
        r"(\d{1,2})(?::(\d{2}))?\b",
        r"\balle\s+(?:ore\s+)?(\d{1,2})(?::(\d{2}))?\b",
        r"\bore\s+(\d{1,2})(?::(\d{2}))?\b",
        r"\b(\d{1,2}):(\d{2})\b",
    )
    for pat in patterns:
        mora = re.search(pat, t)
        if not mora:
            continue
        hh = int(mora.group(1))
        mm = int(mora.group(2) or 0)
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}", True
    return default_ora, False


def _parse_durata(t: str, default_durata: int) -> Tuple[int, bool]:
    mdur = re.search(
        r"\b(?:di\s+)?(\d{1,3})\s*(?:minuti|minuto|min|m)\b", t
    )
    if mdur:
        return max(5, min(int(mdur.group(1)), 480)), True
    return int(default_durata), False


def _match_trattamento(
    t: str, trattamenti: Optional[List[Dict[str, Any]]]
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Match fuzzy su voci operatore.
    Ritorna (trattamento|None, errore_ambiguita|None).
    «trattamento» generico → None senza errore.
    """
    if not trattamenti:
        return None, None
    # Solo parola generica
    if re.search(r"\btrattamenti?\b", t) and not any(
        _norm(str(tr.get("nome") or ""))
        and _norm(str(tr.get("nome"))) in t
        for tr in trattamenti
        if _norm(str(tr.get("nome") or "")) not in ("trattamento", "trattamenti")
    ):
        # potrebbe comunque matchare nomi specifici sotto
        pass

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for tr in trattamenti:
        nome = _norm(str(tr.get("nome") or ""))
        if not nome or nome in ("trattamento", "trattamenti"):
            continue
        score = 0.0
        if nome in t:
            score = 1.0
        else:
            tokens = [x for x in re.split(r"\W+", nome) if len(x) >= 3]
            if tokens and all(tok in t for tok in tokens):
                score = 0.92
            else:
                # miglior rapporto contro sottostringhe / nome vs testo
                score = SequenceMatcher(None, nome, t).ratio()
                for tok in tokens:
                    if tok in t:
                        score = max(score, 0.7 + 0.05 * len(tok))
        if score >= 0.55:
            scored.append((score, tr))

    if not scored:
        return None, None
    scored.sort(key=lambda x: (-x[0], -len(_norm(str(x[1].get("nome") or "")))))
    best_score, best = scored[0]
    # Ambiguità: due match molto vicini e entrambi alti
    if len(scored) > 1 and scored[1][0] >= 0.85 and abs(scored[1][0] - best_score) < 0.08:
        n1 = best.get("nome")
        n2 = scored[1][1].get("nome")
        return None, f"Quale trattamento? «{n1}» o «{n2}»?"
    if best_score < 0.55:
        return None, None
    return best, None


def parse_richiesta_slot_libera(
    testo: str,
    *,
    oggi: Optional[date] = None,
    trattamenti: Optional[List[Dict[str, Any]]] = None,
    default_ora: str = "08:00",
    default_durata: int = 60,
) -> Dict[str, Any]:
    """
    Estrae giorno, fascia/ora, durata e trattamento da testo libero IT.

    Esempi:
    - «mercoledì tra 1 mese nel primo pomeriggio»
    - «tra due settimane martedì mattina»
    - «12 ottobre 45 minuti intorno alle 12»
    """
    raw = (testo or "").strip()
    t = _norm(raw)
    base = oggi or date.today()
    preferred_ora = default_ora
    durata = int(default_durata)
    trattamento_id = None
    trattamento_nome = None
    parse_error = None
    fascia_info: Optional[Dict[str, str]] = None

    date_info = _parse_italian_date(t, base)
    giorno_d: Optional[date] = date_info.get("giorno")
    date_cue = bool(date_info.get("cue"))
    weekday_req = date_info.get("weekday_richiesto")
    range_inizio: Optional[date] = date_info.get("range_inizio")
    range_fine: Optional[date] = date_info.get("range_fine")

    if giorno_d is None and date_cue:
        if range_inizio and range_fine and weekday_req is not None:
            parse_error = (
                f"Nessun {_weekday_label(int(weekday_req))} "
                f"tra il {range_inizio.day}/{range_inizio.month} "
                f"e il {range_fine.day}/{range_fine.month}."
            )
        else:
            parse_error = (
                "Non ho capito la data. Prova «mercoledì tra 1 mese», "
                "«seconda metà di novembre giovedì» o «12 ottobre»."
            )
        giorno_d = base
    elif giorno_d is None:
        giorno_d = base

    clock_ora, time_parsed = _parse_preferred_ora(t, default_ora)
    fascia_info = _parse_fascia(t)
    if time_parsed:
        preferred_ora = clock_ora
    elif fascia_info:
        preferred_ora = fascia_info["preferred_ora"]
        time_parsed = True
    else:
        preferred_ora = default_ora

    durata, dur_parsed = _parse_durata(t, default_durata)

    tr_match, tr_err = _match_trattamento(t, trattamenti)
    if tr_err and parse_error is None:
        parse_error = tr_err
    if tr_match:
        trattamento_id = tr_match.get("id")
        trattamento_nome = tr_match.get("nome")
        if not dur_parsed and tr_match.get("durata_minuti"):
            durata = int(tr_match["durata_minuti"])

    if (
        parse_error is None
        and re.search(r"\b(?:intorno|verso|circa|alle|ore)\b", t)
        and not time_parsed
        and not fascia_info
    ):
        if re.search(
            r"(?:intorno|verso|circa|alle|ore)\s+(?:alle\s+|ore\s+|le\s+)?(?!\d)",
            t,
        ) and not re.search(r"\b\d{1,2}(?::\d{2})?\b", t):
            parse_error = (
                "Non ho capito l'orario. Prova «primo pomeriggio», "
                "«dopo le 15» o «alle 12»."
            )

    return {
        "raw": raw,
        "giorno": giorno_d.isoformat(),
        "preferred_ora": preferred_ora,
        "durata_minuti": durata,
        "trattamento_id": int(trattamento_id) if trattamento_id is not None else None,
        "trattamento_nome": trattamento_nome,
        "date_parsed": bool(date_cue and parse_error is None),
        "time_parsed": time_parsed,
        "durata_parsed": dur_parsed,
        "fascia_key": (fascia_info or {}).get("fascia_key"),
        "fascia_inizio": (fascia_info or {}).get("fascia_inizio"),
        "fascia_fine": (fascia_info or {}).get("fascia_fine"),
        "weekday_requested": weekday_req,
        "range_inizio": range_inizio.isoformat() if range_inizio else None,
        "range_fine": range_fine.isoformat() if range_fine else None,
        "parse_error": parse_error,
    }


def _weekday_label(wd: int) -> str:
    labels = (
        "lunedì",
        "martedì",
        "mercoledì",
        "giovedì",
        "venerdì",
        "sabato",
        "domenica",
    )
    if 0 <= int(wd) <= 6:
        return labels[int(wd)]
    return "giorno"


def _fmt_giorno_it(iso_day: str) -> str:
    try:
        d = date.fromisoformat((iso_day or "")[:10])
    except ValueError:
        return iso_day or "?"
    mesi = (
        "",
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
    return f"{d.day} {mesi[d.month]} {d.year}"


def _hhmm_max(a: str, b: str) -> str:
    return a if a >= b else b


def _hhmm_min(a: str, b: str) -> str:
    return a if a <= b else b


def propone_slot_da_testo(
    db_path: str,
    testo: str,
    *,
    operatore_id: int,
    trattamenti: Optional[List[Dict[str, Any]]] = None,
    oggi: Optional[date] = None,
    max_giorni_fallback: int = 14,
) -> Dict[str, Any]:
    """
    Parse + slot libero nella fascia richiesta (poi resto giorno / giorni dopo).
    """
    from services.appuntamenti_store import (
        get_preferenze_operatore,
        is_giorno_lavorativo,
        prossimo_giorno_lavorativo,
        trova_prossimo_slot_libero,
    )

    parsed = parse_richiesta_slot_libera(
        testo, oggi=oggi, trattamenti=trattamenti
    )
    if parsed.get("parse_error"):
        return {
            "parsed": parsed,
            "fascia": None,
            "slot": None,
            "ok": False,
            "error": parsed["parse_error"],
            "fallback_giorno": None,
        }

    op_fascia = get_preferenze_operatore(db_path, int(operatore_id))
    try:
        start = date.fromisoformat(parsed["giorno"])
    except ValueError:
        return {
            "parsed": parsed,
            "fascia": op_fascia,
            "slot": None,
            "ok": False,
            "error": "Non ho capito la data. Prova «mercoledì tra 1 mese» o «12/10».",
            "fallback_giorno": None,
        }

    if not is_giorno_lavorativo(op_fascia, start):
        richiesto = start
        alt = prossimo_giorno_lavorativo(op_fascia, start + timedelta(days=1))
        if alt is None:
            return {
                "parsed": parsed,
                "fascia": op_fascia,
                "slot": None,
                "ok": False,
                "error": (
                    f"Il {_fmt_giorno_it(richiesto.isoformat())} non è tra i tuoi giorni "
                    "lavorativi. Aggiorna giorni/orari in Impostazioni agenda."
                ),
                "fallback_giorno": None,
            }
        # riparte dal prossimo giorno lavorativo (es. domenica chiusa → lunedì)
        start = alt
        parsed = dict(parsed)
        parsed["giorno_richiesto"] = richiesto.isoformat()
        parsed["giorno"] = start.isoformat()
        parsed["giorno_richiesto_non_lavorativo"] = True

    band_in = parsed.get("fascia_inizio")
    band_out = parsed.get("fascia_fine")
    pref = parsed["preferred_ora"]
    wd_req = parsed.get("weekday_requested")
    range_end: Optional[date] = None
    if parsed.get("range_fine"):
        try:
            range_end = date.fromisoformat(str(parsed["range_fine"])[:10])
        except ValueError:
            range_end = None

    def _days_to_try() -> List[date]:
        days: List[date] = []
        # 1) weekday ripetuti nella finestra (es. seconda metà mese)
        if wd_req is not None:
            d = start
            limit = range_end or (start + timedelta(days=max(21, int(max_giorni_fallback))))
            while d <= limit:
                if is_giorno_lavorativo(op_fascia, d) and d not in days:
                    days.append(d)
                d = d + timedelta(days=7)
        # 2) altri giorni lavorativi nella finestra mese
        if range_end is not None:
            d = start
            while d <= range_end:
                if is_giorno_lavorativo(op_fascia, d) and d not in days:
                    days.append(d)
                d += timedelta(days=1)
        else:
            for off in range(0, max(1, int(max_giorni_fallback)) + 1):
                cand = start + timedelta(days=off)
                if is_giorno_lavorativo(op_fascia, cand) and cand not in days:
                    days.append(cand)
        return days

    sug = None
    used_day = start
    outside_band = False
    fallback = False
    note_band = None
    scanned_in_band = False
    if parsed.get("giorno_richiesto_non_lavorativo"):
        pass

    for cand in _days_to_try():
        if not is_giorno_lavorativo(op_fascia, cand):
            continue
        # 1) dentro fascia oraria richiesta ∩ fascia operatore
        if band_in and band_out:
            win_start = _hhmm_max(band_in, op_fascia["inizio"])
            win_end = _hhmm_min(band_out, op_fascia["fine"])
            if win_start < win_end:
                scanned_in_band = True
                trial = trova_prossimo_slot_libero(
                    db_path,
                    cand.isoformat(),
                    preferred_ora=pref,
                    durata_minuti=parsed["durata_minuti"],
                    operatore_id=int(operatore_id),
                    giorno_inizio=win_start,
                    giorno_fine=win_end,
                )
                if trial and trial.get("ora"):
                    sug = trial
                    used_day = cand
                    fallback = cand != start
                    outside_band = False
                    break
            # Per «dopo le X» non proporre mattina: resta in fascia
            if parsed.get("fascia_key") == "dopo_le":
                continue
            # 2) resto del giorno (stesso giorno) per fasce soft
            trial2 = trova_prossimo_slot_libero(
                db_path,
                cand.isoformat(),
                preferred_ora=pref,
                durata_minuti=parsed["durata_minuti"],
                operatore_id=int(operatore_id),
                giorno_inizio=op_fascia["inizio"],
                giorno_fine=op_fascia["fine"],
            )
            if trial2 and trial2.get("ora"):
                sug = trial2
                used_day = cand
                fallback = cand != start
                outside_band = True
                note_band = (
                    f"Nella fascia richiesta non c'era posto: "
                    f"propongo le {trial2['ora']}."
                )
                break
        else:
            trial = trova_prossimo_slot_libero(
                db_path,
                cand.isoformat(),
                preferred_ora=pref,
                durata_minuti=parsed["durata_minuti"],
                operatore_id=int(operatore_id),
                giorno_inizio=op_fascia["inizio"],
                giorno_fine=op_fascia["fine"],
            )
            if trial and trial.get("ora"):
                sug = trial
                used_day = cand
                fallback = cand != start
                break

    if sug and used_day.isoformat() != parsed["giorno"]:
        parsed = dict(parsed)
        parsed["giorno"] = used_day.isoformat()
        parsed["giorno_richiesto"] = start.isoformat()

    if not sug:
        g_it = _fmt_giorno_it(start.isoformat())
        dur = parsed["durata_minuti"]
        if parsed.get("fascia_key") == "dopo_le":
            fascia_lab = f"dopo le {pref}"
        elif parsed.get("fascia_key"):
            fascia_lab = str(parsed["fascia_key"]).replace("_", " ")
        else:
            fascia_lab = f"intorno alle {pref}"
        why = ""
        if scanned_in_band and parsed.get("fascia_key") == "dopo_le":
            why = f" — agenda piena {fascia_lab} nella finestra richiesta"
        elif range_end is not None:
            why = (
                f" — nessun posto tra il {_fmt_giorno_it(start.isoformat())} "
                f"e il {_fmt_giorno_it(range_end.isoformat())}"
            )
        return {
            "parsed": parsed,
            "fascia": op_fascia,
            "slot": None,
            "ok": False,
            "error": (
                f"Nessuno spazio di {dur} min il {g_it} ({fascia_lab}){why}. "
                "Prova un altro giorno o allarga la fascia oraria."
            ),
            "fallback_giorno": None,
        }

    msg_ok = None
    if fallback:
        msg_ok = (
            f"{_fmt_giorno_it(start.isoformat())} pieno → "
            f"{_fmt_giorno_it(used_day.isoformat())} alle {sug['ora']}"
        )
    elif outside_band and note_band:
        msg_ok = note_band

    return {
        "parsed": parsed,
        "fascia": op_fascia,
        "slot": sug,
        "ok": True,
        "error": None,
        "fallback_giorno": used_day.isoformat() if fallback else None,
        "ok_message": msg_ok,
        "outside_band": outside_band,
    }
