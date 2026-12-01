# -*- coding: utf-8 -*-
"""Filtro anti-dialogo/ASR per testo mostrato nel report Smart."""
from __future__ import annotations

import re
from typing import Any, List, Optional

_RX_SPEAKER = re.compile(
    r"\[\s*(?:paziente|terapista|medico|operatore|clinico)\s*\]",
    re.I,
)
# Dialogo colloquiale / filler tipici ASR finiti in P o A
_RX_DIALOG_JUNK = re.compile(
    r"(?i)\b("
    r"magari\s+eh|eh\s*,\s*ma|"
    r"magari\s+c['\u2019]?[eè]\s+stat|"
    r"non\s+(?:pu[oò]|puoi)\s+fare\s+adesso|"
    r"(?:è|e')\s+bene\s+che\s+facciamo|"
    r"facciamo\s+sfiammare|"
    r"tutto\s+bene\s+e\s+poi|"
    r"fai\s+conto|buttami|come\s+vedi|"
    r"ti\s+(?:spiego|mando|mander)|"
    r"guarda\s+che|capito\s*[?!,.]|"
    r"mi\s+[eè]\s+venut|"
    r"adesso\s+no\.?$"
    r")\b"
)
_RX_FILLER_TOKEN = re.compile(
    r"(?i)\b(?:eh|ah|boh|cioè|cioe|mmm+|uhm+|nèeh)\b"
)
_RX_CLINICAL_KEEP = re.compile(
    r"(?i)\b("
    r"dolore|lomb|cervic|spalla|anca|ginocchi|piede|cavigli|"
    r"rom\b|mobil|disfunz|miofasc|infiamm|edema|"
    r"eserciz|stretch|manipol|mobilizz|terapia|seduta|"
    r"ecograf|risonanza|rx\b|follow|monitor"
    r")\b"
)
_KEEP_AFTER_TAG = frozenset(
    {
        "ha",
        "ho",
        "un",
        "una",
        "il",
        "la",
        "le",
        "lo",
        "di",
        "da",
        "in",
        "su",
        "al",
        "e",
        "è",
        "ed",
        "si",
        "sì",
        "no",
        "mi",
        "me",
        "che",
        "con",
        "per",
        "non",
        "del",
        "della",
        "dei",
        "delle",
    }
)


def strip_speaker_artifacts(text: str) -> str:
    """Rimuove tag speaker e sillabe ASR attaccate (es. ``[Paziente]ndi``)."""
    t = str(text or "")
    if not t:
        return t
    try:
        from core.soap_pipeline_b.polish_referto import strip_speaker_tags

        t = strip_speaker_tags(t)
    except Exception:
        t = _RX_SPEAKER.sub(" ", t)

    # Se lo strip ha lasciato colla tipo «ndi è bene…»
    def _peel_glue(m: re.Match) -> str:
        glue = (m.group(1) or "").lower()
        if glue in _KEEP_AFTER_TAG:
            return glue + (m.group(2) or "")
        return m.group(2) or ""

    # tag ancora presenti (strip fallito) + colla
    t = re.sub(
        r"\[\s*(?:paziente|terapista|medico|operatore|clinico)\s*\]"
        r"([a-zàèéìòù]{1,4})?(\b)",
        _peel_glue,
        t,
        flags=re.I,
    )
    # colla orfana a inizio riga dopo rimozione tag (ndi / eh)
    t = re.sub(
        r"(?i)(?:^|(?<=[\n.!?]))\s*"
        r"(?:ndi|neh|eh|uhm+)\s+(?=[a-zàèéìòù])",
        " ",
        t,
    )
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+\n", "\n", t)
    return t.strip()


def is_dialogue_asr_junk(text: str) -> bool:
    """True se il frammento è dialogo ASR, non prosa clinica da referto."""
    t = " ".join(str(text or "").split()).strip()
    if len(t) < 4:
        return True
    if _RX_SPEAKER.search(t):
        return True
    # Residui di tag speaker ASR («te] quello», «…ndi]»)
    if re.search(r"(?i)(?:^|…|\s)[a-zàèéìòù]{1,4}\]\s", t) or re.search(
        r"(?i)…\s*[a-z]{1,4}\]", t
    ):
        return True
    try:
        from core.soap_pipeline_b.polish_referto import _is_therapist_dump_line

        if _is_therapist_dump_line(t):
            return True
    except Exception:
        pass
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(t):
            return True
    except Exception:
        pass
    if _RX_DIALOG_JUNK.search(t):
        return True
    # densità filler alta rispetto a contenuto clinico
    fillers = len(_RX_FILLER_TOKEN.findall(t))
    words = re.findall(r"[a-zàèéìòù']+", t.lower())
    if fillers >= 2 and len(words) <= 28:
        return True
    if fillers >= 1 and not _RX_CLINICAL_KEEP.search(t) and len(words) <= 18:
        return True
    # frasi tipiche di turni colloquio senza forma referto
    if re.search(r"(?i)\b(?:gli|le)\s+ha\s+consigliato\b", t) and (
        fillers or re.search(r"(?i)\b(?:magari|adesso\s+no|eh)\b", t)
    ):
        return True
    return False


def scrub_smart_line(text: str) -> Optional[str]:
    """Pulisce una voce elenco; ``None`` = scarta dal report."""
    t = strip_speaker_artifacts(text)
    if len(t) < 3:
        return None
    if is_dialogue_asr_junk(t):
        return None
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        t = ripara_sintassi_prosa_clinica(t) or t
    except Exception:
        pass
    t = " ".join(t.split()).strip()
    if len(t) < 3 or is_dialogue_asr_junk(t):
        return None
    return t


def scrub_smart_prose(text: str, *, data_colloquio: Any = None) -> str:
    """Pulisce un blocco prosa (es. sintesi): tiene solo frasi non-dialogo."""
    raw = strip_speaker_artifacts(text)
    if not raw:
        return ""
    try:
        from core.temporalita_prosa import allinea_riferimenti_temporali_stagionali

        raw = (
            allinea_riferimenti_temporali_stagionali(
                raw, data_riferimento=data_colloquio
            )
            or raw
        )
    except Exception:
        pass
    try:
        from application.smart.compose_sintesi_da_soap import (
            ripara_sintassi_sintesi_smart,
            strip_meta_lettura_clinica,
        )

        raw = strip_meta_lettura_clinica(raw)
        raw = ripara_sintassi_sintesi_smart(raw)
    except Exception:
        pass
    if not is_dialogue_asr_junk(raw) and _RX_SPEAKER.search(str(text or "")) is None:
        # blocco già accettabile: ripara sintassi leggera
        try:
            from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

            return (ripara_sintassi_prosa_clinica(raw) or raw).strip()
        except Exception:
            return raw

    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    kept: List[str] = []
    for p in parts:
        cleaned = scrub_smart_line(p)
        if cleaned:
            kept.append(cleaned)
    if not kept:
        return ""
    out = " ".join(kept).strip()
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        out = (ripara_sintassi_prosa_clinica(out) or out).strip()
    except Exception:
        pass
    return out
