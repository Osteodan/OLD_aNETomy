# -*- coding: utf-8 -*-
"""
Testo colloquio in DB: de-identificato + referto clinico leggibile.
Niente dialogo verbatim, citazioni ASR o meta «il paziente riferisce/dice».
"""

from __future__ import annotations

import re
from typing import List, Tuple

from core.soap_prosa_referto import pulisci_prosa_referto, pulisci_voce_piano

# Righe tipiche trascrizione / diarizzazione (non referto)
_RE_RIGA_SPEAKER = re.compile(
    r"^(?:(?:\d{1,2}:\d{2}(?::\d{2})?)|\[?\d{1,2}:\d{2}\]?)\s*"
    r"(?:paziente|terapista|operatore|medico|dott\.?|fisioterapista|ospite|speaker\s*\d*)\s*[:>\-–—]",
    re.IGNORECASE,
)
_RE_RIGA_SOLO_SPEAKER = re.compile(
    r"^(?:paziente|terapista|operatore|medico|fisioterapista)\s*[:>\-–—]\s*",
    re.IGNORECASE,
)
_RE_FILLER_RIGA = re.compile(
    r"^(?:eh|ehm|mh[mh]?|cioè|allora|ok|okay|va bene|bene|sì sì|no no|capito|perfetto|grazie)\s*[.!?]?\s*$",
    re.IGNORECASE,
)

# Meta-narrativa da togliere (tono referto diretto)
_META_COLLOQUIO = (
    r"\bil\s+paziente\s+riferisce\s+(?:di\s+)?",
    r"\b(?:la|il)\s+paziente\s+riferisce\s+(?:di\s+)?",
    r"\bil\s+paziente\s+(?:dice|afferma|riporta|descrive|segnala|indica|menziona)\s+(?:che\s+(?:ha|è|aveva)\s+)?",
    r"\b(?:la|il)\s+paziente\s+(?:dice|afferma)\s+(?:che\s+(?:ha|è|aveva)\s+)?",
    r"\bche\s+ha\s+",
    r"\bdurante\s+(?:il\s+)?colloquio\b",
    r"\bdurante\s+la\s+seduta\b",
    r"\bnell'?ambito\s+del\s+colloquio\b",
    r"\bnel\s+corso\s+del\s+colloquio\b",
    r"\bsecondo\s+quanto\s+riferito\b",
    r"\bcome\s+(?:riferito|riportato)\b",
    r"\bil\s+terapista\s+(?:osserva|nota|rileva|identifica|descrive|sottolinea)\s+(?:che\s+)?",
)

_RE_SEZIONE_SOAP = re.compile(
    r"^###\s+(Soggettivo|Obiettivo|Valutazione|Piano|Note operatore)",
    re.IGNORECASE | re.MULTILINE,
)


def sembra_estratto_clinico_strutturato(testo: str) -> bool:
    if not testo or not str(testo).strip():
        return False
    return bool(_RE_SEZIONE_SOAP.search(str(testo)))


def sembra_trascrizione_grezza(testo: str) -> bool:
    """Euristica: testo ancora vicino al dialogo/ASR."""
    if not testo:
        return False
    t = str(testo)
    if sembra_estratto_clinico_strutturato(t):
        return False
    if t.count("'") + t.count('"') >= 4:
        return True
    righe = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if not righe:
        return False
    speaker = sum(1 for ln in righe if _RE_RIGA_SPEAKER.match(ln) or _RE_RIGA_SOLO_SPEAKER.match(ln))
    if speaker >= 2 or (len(righe) >= 5 and speaker / len(righe) > 0.15):
        return True
    low = t.lower()
    if re.search(r"\b(?:paziente|terapista)\s*:", low) and len(righe) <= 40:
        return True
    return False


def _neutralizza_meta_colloquio(testo: str) -> str:
    t = testo
    for pat in _META_COLLOQUIO:
        t = re.sub(pat, "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    return t.strip()


def _pulisci_righe_trascrizione(righe: List[str]) -> List[str]:
    out: List[str] = []
    for raw in righe:
        ln = raw.strip()
        if not ln:
            if out and out[-1] != "":
                out.append("")
            continue
        if _RE_FILLER_RIGA.match(ln):
            continue
        if _RE_RIGA_SPEAKER.match(ln) or _RE_RIGA_SOLO_SPEAKER.match(ln):
            # Conserva solo il contenuto dopo il prefisso speaker
            m = re.match(
                r"^(?:(?:\d{1,2}:\d{2}(?::\d{2})?)\s*)?"
                r"(?:\[?\d{1,2}:\d{2}\]?\s*)?"
                r"(?:paziente|terapista|operatore|medico|fisioterapista)\s*[:>\-–—]\s*(.+)$",
                ln,
                re.IGNORECASE,
            )
            if m:
                corpo = pulisci_prosa_referto(m.group(1).strip())
                if corpo:
                    out.append(corpo)
            continue
        ln = pulisci_prosa_referto(ln)
        ln = _neutralizza_meta_colloquio(ln)
        if ln:
            out.append(ln)
    return out


def pulisci_trascrizione_per_archivio(testo: str) -> str:
    """
    Pulizia deterministica pre-salvataggio (post-anonimizzazione).
    Non sostituisce Step 1 ma riduce dialogo verbatim e rumore.
    """
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    t = testo.replace("\r\n", "\n").replace("\r", "\n")
    righe = _pulisci_righe_trascrizione(t.split("\n"))
    t = "\n".join(righe).strip()
    t = pulisci_prosa_referto(t)
    t = _neutralizza_meta_colloquio(t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _pulisci_corpo_sezione(corpo: str) -> str:
    if not corpo or not str(corpo).strip():
        return corpo
    righe_out: List[str] = []
    for ln in corpo.split("\n"):
        raw = ln.strip()
        if not raw:
            continue
        if raw.startswith("- "):
            item = pulisci_voce_piano(raw[2:].strip())
            item = _neutralizza_meta_colloquio(item)
            if item:
                righe_out.append(f"- {item}")
        else:
            p = pulisci_prosa_referto(raw)
            p = _neutralizza_meta_colloquio(p)
            if p:
                righe_out.append(p)
    return "\n".join(righe_out)


def normalizza_narrativa_clinica_per_db(narrativa: str) -> str:
    """Raffina estratto Step 1 (sezioni ###) per archivio e rilettura clinica."""
    if not isinstance(narrativa, str) or not narrativa.strip():
        return narrativa if isinstance(narrativa, str) else ""
    t = narrativa.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not sembra_estratto_clinico_strutturato(t):
        return pulisci_trascrizione_per_archivio(t)

    parti = re.split(r"(?=^###\s+)", t, flags=re.MULTILINE)
    blocchi: List[str] = []
    for blocco in parti:
        blocco = blocco.strip()
        if not blocco:
            continue
        if blocco.startswith("###"):
            nl = blocco.find("\n")
            if nl == -1:
                titolo = blocco
                corpo = ""
            else:
                titolo = blocco[:nl].strip()
                corpo = blocco[nl + 1 :].strip()
            corpo_p = _pulisci_corpo_sezione(corpo)
            blocchi.append(f"{titolo}\n{corpo_p}" if corpo_p else titolo)
        else:
            blocchi.append(pulisci_trascrizione_per_archivio(blocco))
    return "\n\n".join(blocchi).strip()


def prepara_testo_colloquio_per_db(testo: str) -> str:
    """
    Punto unico per `colloqui.testo_colloquio`: referto clinico archiviabile.
    """
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    if sembra_estratto_clinico_strutturato(testo):
        return normalizza_narrativa_clinica_per_db(testo)
    return pulisci_trascrizione_per_archivio(testo)
