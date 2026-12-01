# -*- coding: utf-8 -*-
"""Accordo di genere SOAP da sesso anagrafica (M/F).

Prompt-only SESSO/GENERE non basta: S/O/P e Pass-2 polish spesso ignorano
il sesso (classico senza blocco cartella; polish senza direttiva). Questo
modulo:

1. espone una direttiva prompt compatta quando il sesso è noto;
2. allinea deterministicamente ``il/la paziente`` (+ articoli/participi
   adiacenti) quando ``sesso`` anagrafica è M o F;
3. se sesso assente → non inventa (lascia il testo; niente flip M↔F).

Idempotente. Non tocca lateralità anatomica né nomi propri.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_IL_PAZ = re.compile(r"(?i)\bil\s+paziente\b")
_RX_LA_PAZ = re.compile(r"(?i)\bla\s+paziente\b")
_RX_DEL_PAZ = re.compile(r"(?i)\bdel\s+paziente\b")
_RX_DELLA_PAZ = re.compile(r"(?i)\bdella\s+paziente\b")
_RX_DAL_PAZ = re.compile(r"(?i)\bdal\s+paziente\b")
_RX_DALLA_PAZ = re.compile(r"(?i)\bdalla\s+paziente\b")
_RX_AL_PAZ = re.compile(r"(?i)\bal\s+paziente\b")
_RX_ALLA_PAZ = re.compile(r"(?i)\balla\s+paziente\b")
_RX_NEL_PAZ = re.compile(r"(?i)\bnel\s+paziente\b")
_RX_NELLA_PAZ = re.compile(r"(?i)\bnella\s+paziente\b")
_RX_SUL_PAZ = re.compile(r"(?i)\bsul\s+paziente\b")
_RX_SULLA_PAZ = re.compile(r"(?i)\bsulla\s+paziente\b")

# Participio / ausiliare subito dopo «il/la paziente»
_RX_PART_AFTER = re.compile(
    r"(?i)\b((?:il|la)\s+paziente)\s+"
    r"(è\s+)?"
    r"(stato|stata|venuto|venuta|tornato|tornata|andato|andata|"
    r"presentatosi|presentatasi|inviato|inviata|valutato|valutata|"
    r"trattato|trattata|visitato|visitata)\b"
)

_PART_M = {
    "stata": "stato",
    "venuta": "venuto",
    "tornata": "tornato",
    "andata": "andato",
    "presentatasi": "presentatosi",
    "inviata": "inviato",
    "valutata": "valutato",
    "trattata": "trattato",
    "visitata": "visitato",
}
_PART_F = {v: k for k, v in _PART_M.items()}
_PART_F.update(
    {
        "stato": "stata",
        "venuto": "venuta",
        "tornato": "tornata",
        "andato": "andata",
        "presentatosi": "presentatasi",
        "inviato": "inviata",
        "valutato": "valutata",
        "trattato": "trattata",
        "visitato": "visitata",
    }
)


def norm_sesso_anagrafica(sesso: Any) -> Optional[str]:
    """``M`` / ``F`` se noto; altrimenti ``None`` (niente inventiva)."""
    s = str(sesso or "").strip().lower()
    if not s:
        return None
    if s in ("m", "maschio", "male", "uomo", "masculine", "maschile"):
        return "M"
    if s in ("f", "femmina", "female", "donna", "feminine", "femminile"):
        return "F"
    # Valori anagrafica comuni
    if s[:1] == "m" and "altro" not in s:
        return "M"
    if s[:1] == "f":
        return "F"
    return None


def resolve_sesso(
    *,
    sesso: Any = None,
    soap: Optional[Dict[str, Any]] = None,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Optional[str]:
    """Priorità: argomento → meta SOAP → anagrafica DB."""
    n = norm_sesso_anagrafica(sesso)
    if n:
        return n
    if isinstance(soap, dict):
        ant = soap.get("_paziente_antropometria")
        if isinstance(ant, dict):
            n = norm_sesso_anagrafica(ant.get("sesso"))
            if n:
                return n
        n = norm_sesso_anagrafica(soap.get("sesso"))
        if n:
            return n
    if db is not None and paziente_id:
        try:
            from core.paziente_contesto_clinico import carica_antropometria_anagrafica

            ant2 = carica_antropometria_anagrafica(db, paziente_id)
            return norm_sesso_anagrafica((ant2 or {}).get("sesso"))
        except Exception:
            return None
    return None


def gender_prompt_directive(sesso: Any) -> str:
    """Blocco compatto per system/extra prompt (vuoto se sesso ignoto)."""
    n = norm_sesso_anagrafica(sesso)
    if n == "F":
        return (
            "SESSO ANAGRAFICO: F (femminile). Accordo di genere obbligatorio in S/O/P: "
            "usa «la paziente», «della/dalla/alla paziente»; participi femminili "
            "(è stata, venuta, trattata). Vietato «il paziente» / maschile non supportato."
        )
    if n == "M":
        return (
            "SESSO ANAGRAFICO: M (maschile). Accordo di genere obbligatorio in S/O/P: "
            "usa «il paziente», «del/dal/al paziente»; participi maschili "
            "(è stato, venuto, trattato). Vietato «la paziente» / femminile non supportato."
        )
    return (
        "SESSO ANAGRAFICO: non disponibile. Non inventare «il paziente»/«la paziente»; "
        "preferisci aperti neutri («Viene per…», «Riferisce…»)."
    )


def _preserve_case(sample: str, replacement: str) -> str:
    if not sample:
        return replacement
    if sample.isupper():
        return replacement.upper()
    if sample[0].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement[:1].lower() + replacement[1:]


def _swap_art(text: str, rx_from: re.Pattern, to_phrase: str) -> str:
    def _repl(m: re.Match) -> str:
        return _preserve_case(m.group(0), to_phrase)

    return rx_from.sub(_repl, text)


def allinea_accordo_genere_testo(text: str, sesso: Any) -> str:
    """Allinea articoli/participi legati a «paziente» al sesso anagrafica."""
    n = norm_sesso_anagrafica(sesso)
    t = str(text or "")
    if not t or not n:
        return t

    if n == "F":
        t = _swap_art(t, _RX_IL_PAZ, "la paziente")
        t = _swap_art(t, _RX_DEL_PAZ, "della paziente")
        t = _swap_art(t, _RX_DAL_PAZ, "dalla paziente")
        t = _swap_art(t, _RX_AL_PAZ, "alla paziente")
        t = _swap_art(t, _RX_NEL_PAZ, "nella paziente")
        t = _swap_art(t, _RX_SUL_PAZ, "sulla paziente")
        part_map = _PART_F
    else:
        t = _swap_art(t, _RX_LA_PAZ, "il paziente")
        t = _swap_art(t, _RX_DELLA_PAZ, "del paziente")
        t = _swap_art(t, _RX_DALLA_PAZ, "dal paziente")
        t = _swap_art(t, _RX_ALLA_PAZ, "al paziente")
        t = _swap_art(t, _RX_NELLA_PAZ, "nel paziente")
        t = _swap_art(t, _RX_SULLA_PAZ, "sul paziente")
        part_map = _PART_M

    def _part_repl(m: re.Match) -> str:
        subj = m.group(1)
        aux = m.group(2) or ""
        part = m.group(3)
        # Riallinea anche il soggetto (già fatto sopra, ma ridondante ok)
        if n == "F":
            subj_out = _preserve_case(subj, "la paziente")
        else:
            subj_out = _preserve_case(subj, "il paziente")
        part_l = part.lower()
        new_part = part_map.get(part_l, part_l)
        new_part = _preserve_case(part, new_part)
        return f"{subj_out} {aux}{new_part}".replace("  ", " ")

    t = _RX_PART_AFTER.sub(_part_repl, t)
    return t


_SOAP_STR_SECTIONS: Tuple[str, ...] = (
    "subjective",
    "objective",
    "plan",
    "assessment",
)


def _walk_align(val: Any, sesso: str) -> Any:
    if isinstance(val, str):
        return allinea_accordo_genere_testo(val, sesso)
    if isinstance(val, list):
        return [_walk_align(x, sesso) for x in val]
    if isinstance(val, dict):
        return {k: _walk_align(v, sesso) for k, v in val.items()}
    return val


def allinea_accordo_genere_soap(
    soap: Dict[str, Any],
    sesso: Any = None,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Allinea prosa S/O/A/P al sesso anagrafica. No-op se sesso ignoto.

    Marca ``_soap_gender_aligned`` / ``_soap_gender_sesso`` quando applica.
    """
    if not isinstance(soap, dict):
        return soap or {}
    n = resolve_sesso(sesso=sesso, soap=soap, db=db, paziente_id=paziente_id)
    if not n:
        soap["_soap_gender_aligned"] = False
        soap["_soap_gender_sesso"] = None
        return soap

    for sec in _SOAP_STR_SECTIONS:
        blk = soap.get(sec)
        if blk is None:
            continue
        soap[sec] = _walk_align(blk, n)

    # Snapshots polish-before (se presenti) restano storici; non forziamo rewrite.
    soap["_soap_gender_aligned"] = True
    soap["_soap_gender_sesso"] = n
    return soap


def gender_mismatch_markers(text: str, sesso: Any) -> List[str]:
    """Marker residuali di disaccordo (per smoke/test)."""
    n = norm_sesso_anagrafica(sesso)
    t = str(text or "")
    if not n or not t:
        return []
    out: List[str] = []
    if n == "F":
        out.extend(m.group(0) for m in _RX_IL_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_DEL_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_DAL_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_AL_PAZ.finditer(t))
    else:
        out.extend(m.group(0) for m in _RX_LA_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_DELLA_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_DALLA_PAZ.finditer(t))
        out.extend(m.group(0) for m in _RX_ALLA_PAZ.finditer(t))
    return out
