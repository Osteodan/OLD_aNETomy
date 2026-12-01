# -*- coding: utf-8 -*-
"""
Filtro ipotesi / condizioni non confermate per ``anamnesi patologica remota``.

In anamnesi remota restano solo fatti longitudinali **documentati o confermati**
(traumi, interventi, diagnosi stabilite, esami con esito). Esclusi: ipotesi del
terapista, formulazioni probabilistiche, «riferito» senza documentazione, voci
«da verificare» / «non specificato».
"""

from __future__ import annotations

import re

_RX_IPOTESI_ESPLICITA = re.compile(
    r"(?i)\b("
    r"da\s+verificare|da\s+confermare|non\s+confermat|"
    r"ipotesi\s+(?:di\s+)?(?:lavoro\s+)?|impressione\s+clinic|"
    r"possibil[ei]|probabile|potrebbe\s+essere|ipotizz|presunt[oa]|presumibilmente|"
    r"sospett\w*|sembrerebbe|da\s+valutare|incerto|non\s+chiaro|"
    r"non\s+specificat\w*|citata?\s+in\s+riferimento|"
    r"interpretazione\s+(?:clinica|del\s+terapista)|"
    r"filone\s+da\s+verificare|quadro\s+sospetto\s+per"
    r")\b"
)

_RX_CONFERMATO = re.compile(
    r"(?i)\b("
    r"diagnosticat|diagnosi\s+di|documentat|refert|confermat|"
    r"intervent[oi]|operat(?:o|a|i|e)?|chirurgic|protes[ei]|artroscop|"
    r"frattur|distacco\s+(?:epifisario|tendin)|lussazion|"
    r"commozion|ematoma|trauma|incidente|"
    r"eseguit[oa]|coronarograf|risultat[oa]\s+(?:positiv|negativ)|"
    r"in\s+terapia\s+(?:con|farmaci)|terapia\s+cronica|"
    r"anamnesi\s+(?:di|positiva\s+per)|pregress[oa]"
    r")\b"
)

_RX_SOLO_RIFERITO = re.compile(r"(?i)\brifer(?:it[oaie]|isce)\b")

def _ha_fatto_clinico_confermato(low: str) -> bool:
    """Anchor di fatto documentato; ignora «senza intervento» come falso positivo."""
    if re.search(r"(?i)\b(?:senza\s+intervento|senza\s+esami\s+specific)\b", low):
        return False
    return bool(_RX_CONFERMATO.search(low))


_RX_TERAPISTA_VALUTAZIONE = re.compile(
    r"(?i)\b("
    r"valutazione\s+del\s+terapista|reperto\s+in\s+seduta|"
    r"il\s+terapista\s+(?:ritiene|suggerisce|ipotesizza)|"
    r"quadro\s+compatibile\s+con|potrebbe\s+trattarsi"
    r")\b"
)


def strip_clausole_non_confermate(text: str) -> str:
    """Rimuove parentesi/incisi «da verificare», «non confermato», ecc."""
    s = re.sub(r"\s+", " ", str(text or "").strip()).strip(" -")
    if not s:
        return ""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(
            r"\([^)]*(?:"
            r"non\s+confermat|da\s+verificare|citata?\s+in\s+riferimento|"
            r"non\s+specificat|da\s+confermare|ma\s+non\s+confermat"
            r")[^)]*\)",
            "",
            s,
            flags=re.I,
        ).strip()
        s = re.sub(
            r",?\s*(?:ma\s+)?(?:da\s+verificare|non\s+confermat[oa]\s+come\s+in\s+uso[^,.]*)",
            "",
            s,
            flags=re.I,
        ).strip(" ,;.")
    return re.sub(r"\s{2,}", " ", s).strip(" ,;.")


def is_ipotesi_o_non_confermata_anamnesi(text: str) -> bool:
    """
    True se la riga non va in anamnesi remota come condizione confermata.
    """
    s = strip_clausole_non_confermate(text)
    if not s or len(s) < 8:
        return True
    low = s.lower()
    if _RX_IPOTESI_ESPLICITA.search(low):
        if not (
            _ha_fatto_clinico_confermato(low)
            and not re.search(
                r"(?i)\b(?:non\s+confermat|da\s+verificare|da\s+confermare|"
                r"non\s+specificat\w*|possibil|probabile|ipotizz|sospett)\b",
                low,
            )
        ):
            return True
    if _RX_TERAPISTA_VALUTAZIONE.search(low):
        return True
    if _RX_SOLO_RIFERITO.search(low) and not _ha_fatto_clinico_confermato(low):
        return True
    if re.search(r"(?i)\b(?:senza\s+intervento|senza\s+esami\s+specific)\b", low) and _RX_SOLO_RIFERITO.search(
        low
    ):
        return True
    return False


def normalizza_riga_anamnesi_confermata(text: str) -> str:
    """Strip clausole speculative; stringa vuota se resta solo ipotesi."""
    s = strip_clausole_non_confermate(text)
    if not s or is_ipotesi_o_non_confermata_anamnesi(s):
        return ""
    return s
