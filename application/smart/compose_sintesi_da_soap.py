# -*- coding: utf-8 -*-
"""Sintesi clinica Smart: prosa da SOAP S (fatti), non dump Lettura/panorama."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional

# Meta Clinica (Lettura / cartella / panorama) — non va nel box Smart «Sintesi clinica»
_RX_META_LETTURA = re.compile(
    r"(?i)(?:"
    r"in\s+cartella\s+sono\s+documentate\b[^.?!]*[.?!]|"
    r"nella\s+lettura\s+evolutiva\b[^.?!]*[.?!]|"
    r"il\s+panorama\s+interpretativo\b[^.?!]*[.?!]|"
    r"sul\s+piano\s+del\s+ragionamento\s+clinico\b[^.?!]*[.?!]|"
    r"sul\s+piano\s+strutturale\s+emerge\b[^.?!]*[.?!]|"
    r"come\s+filoni\s+di\s+baseline\b[^.?!]*[.?!]|"
    r"restano\s+da\s+chiarire\s*/\s*verificare\b[^.?!]*[.?!]|"
    r"si\s+tratta\s+di\s+prima\s+visita\b[^.?!]*[.?!]|"
    r"il\s+percorso\s+clinico\s+è\s+da\s+avviare\b[^.?!]*[.?!]|"
    r"i\s+filoni\s+andranno\s+confermati\b[^.?!]*[.?!]|"
    r"all['\u2019]?esame\s+obiettivo\s+manuale\b[^.?!]*[.?!]"
    r")"
)

_RX_DALLA_A_MESE = re.compile(
    r"(?i)\bdall['\u2019a]\s+a\s+"
    r"(gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)\b"
)
_RX_DALLA_ORFANO = re.compile(
    r"(?i)\bdall['\u2019a]\s+(?=circa\s+|un\s+|una\s+|\d)"
)
_RX_DI_AVER_ORFANO = re.compile(
    r"(?i)(?:(?<=^)|(?<=[.!?]\s))di\s+aver(?:e)?\s+"
)
_RX_SPACES = re.compile(r"\s{2,}")


def _as_dict(val: Any) -> dict:
    return val if isinstance(val, dict) else {}


def strip_meta_lettura_clinica(text: str) -> str:
    """Toglie frasi da Lettura/panorama/DS-cartella dal testo sintesi Smart."""
    t = str(text or "")
    if not t.strip():
        return ""
    t = _RX_META_LETTURA.sub(" ", t)
    t = _RX_SPACES.sub(" ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?])\s*[.!?]+", r"\1", t)
    return t.strip()


def ripara_sintassi_sintesi_smart(text: str) -> str:
    """Ripara orfani tipici post-allineamento temporale / ASR."""
    t = str(text or "").strip()
    if not t:
        return ""
    t = _RX_DALLA_A_MESE.sub(r"Da \1", t)
    t = _RX_DALLA_ORFANO.sub("Da ", t)
    # «Di aver sofferto…» → «Riferisce di aver sofferto…»
    t = _RX_DI_AVER_ORFANO.sub("Riferisce di aver ", t)
    t = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", t)
    t = _RX_SPACES.sub(" ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _testo_s_da_soap(soap: Mapping[str, Any]) -> str:
    sub = _as_dict(soap.get("subjective"))
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    motivo = str(sub.get("motivo_consulto") or "").strip()
    if ds:
        return ds
    return motivo


def _testo_contesto_blocchi(soap: Mapping[str, Any]) -> str:
    """Solo blocco Contesto clinico (niente Lettura)."""
    ass = _as_dict(soap.get("assessment"))
    vi = _as_dict(ass.get("valutazione_interpretativa"))
    blocchi = vi.get("sintesi_blocchi")
    if not isinstance(blocchi, list):
        try:
            from core.assessment_sintesi_soap import compose_blocchi_sintesi_clinica_soap

            blocchi = compose_blocchi_sintesi_clinica_soap(dict(soap))
        except Exception:
            blocchi = []
    parts = []
    for b in blocchi or []:
        if not isinstance(b, Mapping):
            continue
        tit = str(b.get("titolo") or "").strip().lower()
        txt = str(b.get("testo") or "").strip()
        if not txt:
            continue
        if "lettura" in tit or "ipotesi" in tit or "panorama" in tit:
            continue
        if tit and "contesto" not in tit and tit not in {
            "inquadramento clinico",
            "quadro clinico",
            "sintesi",
        }:
            # altri titoli non-lettura: tieni solo se sembrano contesto
            if tit.startswith("dal colloquio") or tit.startswith("esame"):
                pass
            elif tit not in {"", "contesto clinico"}:
                continue
        parts.append(txt)
    return "\n\n".join(parts).strip()


def compose_smart_sintesi_clinica(
    soap: Any,
    *,
    data_colloquio: Any = None,
) -> str:
    """
    Sintesi Smart = fatti clinici da SOAP S (e Contesto se serve),
    **non** la Lettura interpretativa / panorama / meta cartella.

    Priorità:
    1. ``assessment.sintesi_clinica`` (edit manuale Smart)
    2. ``subjective.descrizione_sintomi`` (+ motivo se assente)
    3. solo blocco «Contesto clinico» dai ``sintesi_blocchi``
    """
    if isinstance(soap, str):
        try:
            import json

            soap = json.loads(soap)
        except Exception:
            soap = {}
    if not isinstance(soap, Mapping):
        soap = {}

    ass = _as_dict(soap.get("assessment"))
    manuale = str(ass.get("sintesi_clinica") or "").strip()

    if manuale:
        raw = manuale
    else:
        raw = _testo_s_da_soap(soap)
        if not raw or len(raw) < 40:
            ctx = _testo_contesto_blocchi(soap)
            if ctx and len(ctx) > len(raw or ""):
                raw = ctx

    if not raw:
        return ""

    raw = strip_meta_lettura_clinica(raw)
    try:
        from core.temporalita_prosa import ripulisci_prosa_soggettivo

        raw = ripulisci_prosa_soggettivo(
            raw, data_riferimento=data_colloquio, soap=soap
        )
    except Exception:
        try:
            from core.temporalita_prosa import allinea_riferimenti_temporali_stagionali

            raw = allinea_riferimenti_temporali_stagionali(
                raw, data_riferimento=data_colloquio, soap=soap
            )
        except Exception:
            pass
        raw = ripara_sintassi_sintesi_smart(raw)
        raw = strip_meta_lettura_clinica(raw)

    try:
        from application.smart.scrub_report_prose import scrub_smart_prose

        raw = scrub_smart_prose(raw, data_colloquio=data_colloquio) or raw
    except Exception:
        pass

    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        raw = (ripara_sintassi_prosa_clinica(raw) or raw).strip()
    except Exception:
        pass

    raw = ripara_sintassi_sintesi_smart(raw)
    return raw.strip()
