# -*- coding: utf-8 -*-
"""
Gate esami/referti in S: solo documentazione diagnostica in ``esami_referti_citati``.

Evita che anamnesi, sintomi o percorsi finiscano in «Esami/referti in anamnesi».
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_RX_MODALITA_ESAME = re.compile(
    r"(?i)\b("
    r"risonanza\s+magnetica|\brmn\b|\brm\s+(?:cervical|lomb|bacino|ginocchio|spalla|del\s+)?|"
    r"\btac\b|\btc\b|\brx\b|radiograf\w*|lastra|"
    r"ecograf\w*|\beco\b|ecodoppler|"
    r"emocromo|\bpcr\b|uricem|creatinin\w*|"
    r"fattore\s+reumatoide|esami?\s+(?:ematic\w*|reumatic\w*|del\s+sangue)|"
    r"elettromiograf\w*|\bemg\b|holter|ecg\b|elettrocardiograf\w*|"
    r"ago(?:aspirat|biops)|pet\b|scintigraf\w*|densitometr\w*"
    r")\b"
)
_RX_REFERTO_CON_REPERTO = re.compile(
    r"(?i)\b(refert[oa]|esame\s+(?:di\s+)?(?:controllo|imaging)|"
    r"reperti?\s+(?:di\s+)?(?:rm|tac|rx))\b"
)
_RX_REPERTO_IMAGING = re.compile(
    r"(?i)\b(discopat\w*|protrusion\w*|ernia\s+discale|verticalizz\w*|"
    r"artros\w*\s+(?:cervical|lomb)|stenosi\s+canalare)\b"
)
_RX_HA_ESEGUITO_ESAME = re.compile(
    r"(?i)\bha\s+eseguito\s+(?:una?\s+)?(?:risonanza|\brmn\b|\brm\b|\btac\b|\brx\b|ecograf)"
)
_RX_NON_ESAME = re.compile(
    r"(?i)\b("
    r"intervent[oi]|operazion[ei]|protesi|artroplast|tiroidectom|"
    r"frattur\w*|distacco\s+tendin|meniscectom|"
    r"paziente\s+con\s+anamnesi|precedent[ei]\s+episod|"
    r"fisioterap|osteopat|consulenz|trattament\w*\s+(?:fisic|conservativ)|"
    r"miglioramento\s+generale|modulazion\w*\s+(?:neuro|del\s+stato)"
    r")\b"
)
_RX_SINTOMO_SENZA_ESAME = re.compile(
    r"(?i)\b("
    r"dolor\w*|limitaz\w*|rigid\w*|fastid\w*|parestes\w*|"
    r"cefale\w*|lombalg\w*|cervicalg\w*"
    r")\b"
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip())


def strip_header_esami(line: str) -> str:
    s = _norm(line)
    s = re.sub(
        r"(?i)^esami[/\s]*referti\s+(?:in\s+anamnesi|citati)\s*:\s*",
        "",
        s,
    ).strip()
    return s


def riga_sembrava_referto_esame(line: str) -> bool:
    """True se la riga descrive esame/referto citato (non anamnesi generica)."""
    s = strip_header_esami(line)
    if len(s) < 6:
        return False
    if _RX_NON_ESAME.search(s) and not _RX_MODALITA_ESAME.search(s):
        return False
    if _RX_MODALITA_ESAME.search(s):
        return True
    if _RX_HA_ESEGUITO_ESAME.search(s):
        return True
    if _RX_REFERTO_CON_REPERTO.search(s) and _RX_REPERTO_IMAGING.search(s):
        return True
    if _RX_REPERTO_IMAGING.search(s) and re.search(
        r"(?i)\b(?:rmn|\brm\b|tac|\brx\b|risonanza|radiograf)\b", s
    ):
        return True
    return False


def riga_ok_per_esami_referti(line: str) -> bool:
    return riga_sembrava_referto_esame(line)


def _dest_spill_da_esami(line: str) -> str:
    s = strip_header_esami(line)
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        dest = classifica_riga_subiettiva(s, evolutiva=False)
        if dest == "sintomo":
            return "sintomi_attuali"
        if dest == "iter":
            return "storia_recente_problema_attuale"
        if dest in ("anamnesi_remota", "esami"):
            return "anamnesi_patologica_remota"
    except Exception:
        pass
    if _RX_SINTOMO_SENZA_ESAME.search(s) and not _RX_MODALITA_ESAME.search(s):
        return "sintomi_attuali"
    return "anamnesi_patologica_remota"


def gate_righe_esami(
    lines: List[str],
) -> Tuple[List[str], Dict[str, List[str]]]:
    """Separa righe esame genuine vs spill verso altri bucket."""
    keep: List[str] = []
    spill: Dict[str, List[str]] = {
        "anamnesi_patologica_remota": [],
        "storia_recente_problema_attuale": [],
        "sintomi_attuali": [],
    }
    seen: set[str] = set()
    for raw in lines or []:
        for chunk in _split_chunks(str(raw or "")):
            src = strip_header_esami(chunk)
            if len(src) < 6:
                continue
            k = src.lower()[:140]
            if k in seen:
                continue
            seen.add(k)
            if riga_ok_per_esami_referti(src):
                keep.append(src)
            else:
                bucket = _dest_spill_da_esami(src)
                spill[bucket].append(src)
    return keep, spill


def _split_chunks(text: str) -> List[str]:
    s = _norm(text)
    if not s:
        return []
    try:
        from core.step1_subjective_smistamento import split_riga_per_smistamento

        out: List[str] = []
        for piece in split_riga_per_smistamento(s):
            out.extend(_split_esami_inline(piece))
        return out
    except Exception:
        return _split_esami_inline(s)


def _split_esami_inline(s: str) -> List[str]:
    parts = re.split(r"(?<=[.;])\s+(?=(?:RMN|TAC|RX|RM\b|Emocromo|Risonanza))", s)
    if len(parts) <= 1:
        parts = re.split(r"\s*;\s+", s)
    return [p.strip() for p in parts if p.strip()]


def _append_to_estr(estr: Dict[str, Any], key: str, line: str) -> None:
    try:
        from core.step1_subjective_smistamento import _append_unique

        _append_unique(estr, key, line)
    except Exception:
        s = _norm(line)
        if not s:
            return
        arr = estr.setdefault(key, [])
        if s not in arr:
            arr.append(s)


def hygiene_esami_estratto_inplace(estr: Dict[str, Any]) -> None:
    """Pulisce ``esami_referti_citati`` e re-smista righe non pertinenti."""
    if not isinstance(estr, dict):
        return
    raw = [str(x).strip() for x in (estr.get("esami_referti_citati") or []) if str(x).strip()]
    keep, spill = gate_righe_esami(raw)
    estr["esami_referti_citati"] = keep
    for key, lines in spill.items():
        for ln in lines:
            _append_to_estr(estr, key, ln)

    anam = [str(x).strip() for x in (estr.get("anamnesi_patologica_remota") or []) if str(x).strip()]
    promossi: List[str] = []
    anam_keep: List[str] = []
    for ln in anam:
        body, _, esami_tail = _estrai_esami_embedded(ln)
        if esami_tail:
            promossi.extend(esami_tail)
        if body:
            anam_keep.append(body)
    if promossi:
        estr["anamnesi_patologica_remota"] = anam_keep
        k2, sp2 = gate_righe_esami(promossi)
        for x in k2:
            _append_to_estr(estr, "esami_referti_citati", x)
        for key, lines in sp2.items():
            for ln in lines:
                _append_to_estr(estr, key, ln)

    dedupe_esami_contro_anamnesi_inplace(estr)


def _estrai_esami_embedded(line: str) -> Tuple[str, str, List[str]]:
    """Separa eventuale coda «Esami/referti: …» incollata in anamnesi."""
    try:
        from core.step1_subjective_smistamento import split_embedded_storia_prose

        body, _, esami = split_embedded_storia_prose(line)
        if esami.strip():
            chunks = _split_esami_inline(esami)
            return body.strip(), "", chunks
    except Exception:
        pass
    return line.strip(), "", []


def dedupe_esami_contro_anamnesi_inplace(estr: Dict[str, Any]) -> None:
    """Rimuove da esami ciò che è già coperto in anamnesi/iter (stessa documentazione)."""
    if not isinstance(estr, dict):
        return
    esami = [str(x).strip() for x in (estr.get("esami_referti_citati") or []) if str(x).strip()]
    if not esami:
        return
    contesto = []
    for key in (
        "anamnesi_patologica_remota",
        "storia_recente_problema_attuale",
        "sintomi_attuali",
    ):
        contesto.extend(str(x).strip() for x in (estr.get(key) or []) if str(x).strip())
    try:
        from core.step1_storia_filter import dedupe_esami_contro_storia

        estr["esami_referti_citati"] = dedupe_esami_contro_storia(esami, contesto)
    except Exception:
        pass


def gate_esami_storia_parsed(parsed: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Filtra blocco esami già parsato da ``storia_clinica``."""
    if not isinstance(parsed, dict):
        return parsed or {}
    from core.storia_clinica_format import BLOCCO_ANAMNESI_REMOTA, BLOCCO_COMORBIDITA, BLOCCO_ESAMI

    ex = list(parsed.get(BLOCCO_ESAMI) or [])
    anam = list(parsed.get(BLOCCO_ANAMNESI_REMOTA) or [])
    comorb = list(parsed.get(BLOCCO_COMORBIDITA) or [])
    keep, spill = gate_righe_esami(ex)
    out = dict(parsed)
    out[BLOCCO_ESAMI] = keep
    for ln in spill.get("anamnesi_patologica_remota") or []:
        if ln not in anam:
            anam.append(ln)
    out[BLOCCO_ANAMNESI_REMOTA] = anam
    out[BLOCCO_COMORBIDITA] = comorb
    return out
