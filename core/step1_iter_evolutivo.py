# -*- coding: utf-8 -*-
"""
Arricchimento deterministico di `storia_recente_problema_attuale` (Step 1).

Recupera andamento, beneficio terapia/movimento, confronto con seduta precedente e
obiettivi di stabilizzazione quando il modello comprime tutto in «percorsi — referenti omessi».
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence, Set, Tuple

_RX_EVOLUTIVO = re.compile(
    r"(?i)\b("
    r"miglior(?:amento|ato|a)|peggior(?:amento|ato|a)|beneficio|progressiv|"
    r"stabilizz(?:azione|are|ato)|meglio\s+(?:dell['\u2019]?|della\s+)?(?:altra\s+volta|seduta|volta\s+precedent)|"
    r"rispetto\s+(?:alla\s+)?(?:seduta|visita|volta)\s+precedent|"
    r"confronto\s+con\s+(?:la\s+)?seduta|"
    r"variabilit[aà]\s+di\s+risposta|"
    r"risposta\s+(?:sintomatologica\s+)?(?:ai\s+)?trattament|"
    r"efficac(?:e|ia)\s+(?:della|del|dei)?|"
    r"aiuta(?:no)?\s+(?:con|a|il)|allevia(?:no)?|sollievo|"
    r"si\s+sent(?:e|ono)\s+meglio|"
    r"personal\s+trainer|palestra|nuoto|riabilitazione|"
    r"obiettivo\s+(?:di\s+)?stabilizz|"
    r"piano\s+(?:di\s+)?(?:allenamento|movimento|attivit[aà])|"
    r"moviment(?:o|i)\s+(?:guidat|terapeutic)|"
    r"eserciz(?:io|i)\s+(?:domiciliar|terapeutic)|"
    r"terapia\s+(?:manuale|fisica|conservativ).{0,40}(?:beneficio|miglior|efficac)|"
    r"(?:beneficio|miglior).{0,40}terapia"
    r")\b",
)

_RX_GENERIC_PLACEHOLDER = re.compile(
    r"(?i)^(?:"
    r"percorsi\s+(?:conservativi|specialistici|terapeutici|pregressi)|"
    r"referenti\s+omess|"
    r"variabilit[aà]\s+di\s+risposta\s+sintomatologica\s+ai\s+trattamenti\s+documentati\s+in\s+anamnesi"
    r")",
)

_RX_PROF = re.compile(
    r"(?i)\b(osteopat\w*|fisioterapist\w*|neurochirurg\w*|reumatolog\w*|"
    r"dentist\w*|fisiatr\w*|specialist\w*|ortoped\w*)\b",
)

_RX_VISIT_PREFIX = re.compile(
    r"(?is)^(?:"
    r"visita\s+(?:da|dal|presso)|"
    r"consulto\s+(?:con|da|presso)|"
    r"trattamento\s+(?:recente\s+)?(?:da|presso)"
    r")\b",
)

_STORIA_NARRATIVA_TITLES = (
    "### Storia recente del problema attuale / iter gia svolto",
    "### Storia recente del problema attuale / iter già svolto",
    "### Storia recente del problema attuale",
)


def is_mobility_catalog_spam_line(text: str) -> bool:
    from core.step1_storia_filter import is_mobility_catalog_line

    return is_mobility_catalog_line(text)


def is_evolutivo_line(text: str) -> bool:
    if not (text or "").strip():
        return False
    if is_mobility_catalog_spam_line(text):
        return False
    return bool(_RX_EVOLUTIVO.search(text))


def is_generic_iter_placeholder(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if _RX_GENERIC_PLACEHOLDER.search(t):
        return not is_evolutivo_line(t)
    if re.search(r"(?i)referenti\s+omess", t) and len(t) < 120:
        return not is_evolutivo_line(t)
    return False


def anonymize_itinerary_outcome(text: str) -> str:
    """Mantiene esito/andamento; toglie figure e luoghi dove possibile."""
    s = (text or "").strip()
    if not s:
        return s
    s = re.sub(r"(?i)\bvisita\s+(?:da|dal|presso)\s+[^,;.\n]{0,80}", "trattamento conservativo", s)
    s = re.sub(r"(?i)\bconsulto\s+(?:con|da|presso)\s+[^,;.\n]{0,80}", "consulenza specialistica", s)
    s = _RX_PROF.sub("specialista", s)
    s = re.sub(r"(?i)\s+(?:a|ad|presso)\s+[A-ZÀ-Ú][a-zàèéìòù]+(?:\s+[A-ZÀ-Ú][a-zàèéìòù]+)?\b", "", s)
    s = re.sub(r"\s+", " ", s).strip(" ,;.")
    return s


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())[:160]


def _bullets_from_prose(block: str) -> List[str]:
    out: List[str] = []
    for raw in (block or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        core = re.sub(r"^[-*•]\s*", "", line).strip()
        if core and core.lower() not in ("non riportato", "non riportata"):
            out.append(core)
    if not out and (block or "").strip():
        for part in re.split(r"(?<=[.;])\s+", block.strip()):
            p = part.strip()
            if len(p) >= 12:
                out.append(p)
    return out


def _narrativa_storia_block(narrativa: str) -> str:
    text = (narrativa or "").replace("\r\n", "\n")
    if not text.strip():
        return ""
    for title in _STORIA_NARRATIVA_TITLES:
        idx = text.find(title)
        if idx < 0:
            continue
        start = idx + len(title)
        rest = text[start:].lstrip("\n")
        m = re.search(r"(?m)^###\s+", rest)
        end = m.start() if m else len(rest)
        return rest[:end].strip()
    return ""


def collect_evolutivo_candidates(
    data: Dict[str, Any],
    *,
    extra_arrays: Sequence[str] = ("piano_esplicito", "sintomi_attuali"),
) -> Tuple[List[str], List[str]]:
    """
    Ritorna (candidati_evolutivi, chiavi_da_cui_rimuovere_per_sintomo).
    Non modifica `data`.
    """
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return [], []

    found: List[str] = []
    remove_from_sintomi: List[str] = []
    seen: Set[str] = set()

    def _add(line: str) -> None:
        clean = anonymize_itinerary_outcome(line)
        if len(clean) < 10 or is_generic_iter_placeholder(clean):
            return
        if not is_evolutivo_line(clean) and not _RX_VISIT_PREFIX.search(clean):
            return
        if _RX_VISIT_PREFIX.search(clean) and not is_evolutivo_line(clean):
            return
        key = _norm_key(clean)
        if key in seen:
            return
        seen.add(key)
        found.append(clean)

    narr = str(data.get("narrativa_clinica_estratta") or "")
    for b in _bullets_from_prose(_narrativa_storia_block(narr)):
        _add(b)

    for key in extra_arrays:
        raw = structured.get(key)
        if not isinstance(raw, list):
            continue
        for item in raw:
            s = str(item).strip()
            if not s:
                continue
            if key == "sintomi_attuali" and is_evolutivo_line(s):
                remove_from_sintomi.append(s)
                _add(s)
            elif key == "piano_esplicito" and is_evolutivo_line(s):
                _add(s)

    storia = structured.get("storia_recente_problema_attuale")
    if isinstance(storia, list):
        for item in storia:
            s = str(item).strip()
            if not s or is_generic_iter_placeholder(s):
                continue
            if is_evolutivo_line(s):
                _add(s)
            elif _RX_VISIT_PREFIX.search(s) or _RX_PROF.search(s):
                _add(s)

    return found, remove_from_sintomi


def enrich_storia_recente_evolutivo_inplace(data: Dict[str, Any]) -> List[str]:
    """
    Arricchisce `estratto_strutturato.storia_recente_problema_attuale` in place.
    Ritorna warning per pipeline stats.
    """
    warnings: List[str] = []
    structured = data.get("estratto_strutturato")
    if not isinstance(structured, dict):
        return warnings

    storia_raw = structured.get("storia_recente_problema_attuale")
    if not isinstance(storia_raw, list):
        storia_raw = []
    storia = [str(x).strip() for x in storia_raw if str(x).strip()]

    candidates, remove_sintomi = collect_evolutivo_candidates(data)
    if not candidates and not any(is_generic_iter_placeholder(x) for x in storia):
        return warnings

    sintomi = structured.get("sintomi_attuali")
    if isinstance(sintomi, list) and remove_sintomi:
        rm = {_norm_key(x) for x in remove_sintomi}
        structured["sintomi_attuali"] = [
            str(x).strip()
            for x in sintomi
            if str(x).strip() and _norm_key(str(x)) not in rm
        ]
        warnings.append(
            f"storia_recente: spostate {len(remove_sintomi)} voci evolutive da sintomi_attuali."
        )

    kept: List[str] = []
    seen: Set[str] = set()
    placeholders = 0

    for line in storia:
        if is_generic_iter_placeholder(line):
            placeholders += 1
            continue
        if is_evolutivo_line(line):
            clean = anonymize_itinerary_outcome(line)
        elif _RX_VISIT_PREFIX.search(line) or _RX_PROF.search(line):
            if is_evolutivo_line(line):
                clean = anonymize_itinerary_outcome(line)
            else:
                continue
        else:
            clean = line.strip()
        key = _norm_key(clean)
        if key not in seen:
            seen.add(key)
            kept.append(clean)

    for cand in candidates:
        key = _norm_key(cand)
        if key not in seen:
            seen.add(key)
            kept.append(cand)

    if placeholders and kept:
        warnings.append(
            f"storia_recente: rimossi {placeholders} placeholder generici sostituiti da evoluzione."
        )
    elif placeholders and candidates:
        warnings.append("storia_recente: placeholder generici sostituiti da evoluzione recuperata.")

    if kept:
        structured["storia_recente_problema_attuale"] = kept[:40]
    elif candidates:
        structured["storia_recente_problema_attuale"] = candidates[:40]

    return warnings
