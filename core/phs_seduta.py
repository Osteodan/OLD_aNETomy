# -*- coding: utf-8 -*-
"""
Aggiornamento **PHS (Perceived Health Score)** a ogni seduta.

PHS = salute percepita generale (0–10, 10 = ottima). Distinto dal VAS condizione sui codici ICD.

Pipeline:
  1. Valore esplicito nel colloquio / Step 1 / metriche Gemini
  2. Seduta evolutiva: inferenza qualitativa da evoluzione vs PHS seduta precedente
  3. Fallback evolutiva: mantieni PHS precedente (non resettare a 5)
  4. Prima seduta senza segnali: default 5
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_PHS_ESPLICITO = re.compile(
    r"(?i)\b("
    r"phs|salute\s+percepita|perceived\s+health|"
    r"salute\s+generale|stato\s+di\s+salute\s+generale|"
    r"bene\s+essere\s+generale"
    r")\b[^.\n]{0,40}?"
    r"(\d{1,2})\s*(?:/\s*10|su\s+10|su\s+dieci)?"
)
_RX_PHS_ESPLICITO_INV = re.compile(
    r"(?i)(\d{1,2})\s*(?:/\s*10|su\s+10)\s*[^.\n]{0,30}?\b("
    r"phs|salute\s+percepita|salute\s+generale"
    r")\b"
)
_RX_SALUTE_SCORE = re.compile(
    r"(?i)\b(?:la\s+)?(?:mia\s+)?salute\s+(?:in\s+generale\s+)?(?:è|e\s+)?"
    r"(\d{1,2})\s*(?:/\s*10|su\s+10)?"
)
_RX_MI_SENTO_SCORE = re.compile(
    r"(?i)\bmi\s+sent[oa]\s+(?:in\s+)?(?:media|discreta|buona|ottima|pessima)\s*"
    r"(?:un\s+)?(\d{1,2})\s*(?:/\s*10|su\s+10)?"
)
_RX_MI_SENTO_FRAZIONE = re.compile(
    r"(?i)\bmi\s+sent[oa]\s+(?:un\s+)?(\d{1,2})\s*/\s*10\b"
)
_RX_VAS_DOLore = re.compile(
    r"(?i)\b("
    r"dolor[ei]?|lombalg|cefalea|cervical|ginocch|schiena|"
    r"fastidio\s+al|bruciore|disturbo\s+al"
    r")\b"
)
# Niente "in forma" / "tutto bene" nudi: tipici saluti ASR, non PHS.
# Richiede ancoraggio a salute generale / "mi sento|sto" (non «mi sono fatta male» = trauma).
_RX_QUAL_BENE = re.compile(
    r"(?i)\b("
    r"mi\s+sent[oa]\s+(?:discretamente\s+|abbastanza\s+)?bene(?:\s+in\s+generale)?|"
    r"sto\s+(?:discretamente\s+|abbastanza\s+)?bene\s+in\s+generale|"
    r"salute\s+(?:abbastanza\s+)?buona|"
    r"(?:mi\s+sent[oa]|sto)\s+in\s+forma|"
    r"benessere\s+(?:generale\s+)?(?:buono|discreto)|"
    r"in\s+generale\s+(?:mi\s+sent[oa]|sto)\s+(?:discretamente\s+|abbastanza\s+)?bene"
    r")\b"
)
_RX_QUAL_MALE = re.compile(
    r"(?i)\b("
    r"sto\s+malissimo|"
    r"mi\s+sent[oa]\s+(?:malissimo|pessim[oa]|distrutt[oaie])|"
    r"mi\s+sent[oa]\s+(?:davvero\s+|proprio\s+)?male\s+in\s+generale|"
    r"sto\s+male\s+in\s+generale|"
    r"distrutt[oaie]\s+in\s+generale|"
    r"in\s+generale\s+(?:mi\s+sent[oa]|sto)\s+(?:malissimo|male|distrutt[oaie])|"
    r"salute\s+pessima|non\s+sto\s+bene\s+in\s+generale|"
    r"non\s+mi\s+sent[oa]\s+(?:per\s+niente\s+)?bene\s+in\s+generale|"
    r"salute\s+(?:molto\s+)?compromessa"
    r")\b"
)
_RX_QUAL_MEDIO = re.compile(
    r"(?i)\b("
    r"mi\s+sent[oa]\s+cos[iì]\s+cos[iì]|"
    r"sto\s+cos[iì]\s+cos[iì](?:\s+in\s+generale)?|"
    r"salute\s+(?:cos[iì]\s+cos[iì]|n[eé]\s+bene\s+n[eé]\s+male)|"
    r"in\s+generale\s+(?:n[eé]\s+bene\s+n[eé]\s+male|cos[iì]\s+cos[iì])"
    r")\b"
)
_RX_EVO_MIGLIORA = re.compile(
    r"(?i)\b("
    r"miglior(?:ato|amento)|meglio\s+(?:in\s+)?generale|"
    r"sto\s+(?:un\s+p[oò]\s+)?meglio|beneficio\s+generale|"
    r"salute\s+migliorata|mi\s+sent[oa]\s+meglio"
    r")\b"
)
_RX_EVO_PEGGIORA = re.compile(
    r"(?i)\b("
    r"peggior(?:ato|amento)|peggio\s+(?:in\s+)?generale|"
    r"sto\s+peggio|salute\s+peggiorata|mi\s+sent[oa]\s+peggio"
    r")\b"
)


def _clamp_phs(val: float) -> float:
    return max(0.0, min(10.0, float(val)))


def phs_probably_confused_with_vas(
    phs_val: Optional[float],
    vas_medio: Optional[float],
    *,
    tolerance: float = 1.2,
) -> bool:
    """True se PHS e VAS medio sono troppo vicini (tipico errore LLM)."""
    if phs_val is None or vas_medio is None:
        return False
    try:
        return abs(float(phs_val) - float(vas_medio)) < tolerance
    except (TypeError, ValueError):
        return False


def scrub_phs_confuso_con_vas_in_assessment(
    assessment: Dict[str, Any],
    vas_medio: Optional[float] = None,
    *,
    tolerance: float = 1.2,
) -> bool:
    """
    Rimuove PHS/vah dall'assessment se indistinguibile dal VAS medio sintomi.
    Ritorna True se ha ripulito valori confusi.
    """
    if not isinstance(assessment, dict):
        return False
    vm = vas_medio
    if vm is None:
        vm = _coerce_phs(assessment.get("vas_medio"))
    phs_raw = assessment.get("phs")
    if phs_raw is None:
        phs_raw = assessment.get("vah")
    phs = _coerce_phs(phs_raw)
    if not phs_probably_confused_with_vas(phs, vm, tolerance=tolerance):
        return False
    assessment.pop("phs", None)
    assessment.pop("vah", None)
    return True


def _coerce_phs(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return _clamp_phs(float(raw))
    s = str(raw).strip()
    if not s:
        return None
    m = re.search(r"(\d{1,2})(?:\s*[/.,]\s*10)?", s)
    if not m:
        return None
    try:
        v = float(m.group(1))
        if 0 <= v <= 10:
            return v
    except (TypeError, ValueError):
        pass
    return None


def _chunk_vicino_dolore(chunk: str) -> bool:
    """Evita di scambiare VAS dolore distrettuale con PHS."""
    return bool(_RX_VAS_DOLore.search(chunk or ""))


def estrai_phs_esplicito_da_testo(testo: str) -> Optional[float]:
    """Estrae solo PHS numerico / etichettato (niente inferenze qualitative)."""
    blob = str(testo or "")
    if not blob.strip():
        return None

    for rx in (_RX_PHS_ESPLICITO, _RX_PHS_ESPLICITO_INV, _RX_SALUTE_SCORE):
        m = rx.search(blob)
        if m:
            v = _coerce_phs(m.group(m.lastindex))
            if v is not None:
                return v

    for m in _RX_MI_SENTO_SCORE.finditer(blob):
        start = max(0, m.start() - 80)
        chunk = blob[start : m.end() + 40]
        if not _chunk_vicino_dolore(chunk):
            v = _coerce_phs(m.group(1))
            if v is not None:
                return v

    for m in _RX_MI_SENTO_FRAZIONE.finditer(blob):
        start = max(0, m.start() - 80)
        chunk = blob[start : m.end() + 40]
        if _chunk_vicino_dolore(chunk):
            continue
        v = _coerce_phs(m.group(1))
        if v is not None:
            return v
    return None


def estrai_phs_qualitativo_da_testo(testo: str) -> Optional[float]:
    """Inferenza qualitativa su salute generale (non saluti ASR tipo «sei in forma»)."""
    blob = str(testo or "")
    if not blob.strip():
        return None
    if _RX_QUAL_MALE.search(blob):
        return 2.5
    if _RX_QUAL_BENE.search(blob):
        return 7.5
    if _RX_QUAL_MEDIO.search(blob):
        return 5.5
    return None


def estrai_phs_da_testo(testo: str) -> Optional[float]:
    """Estrae PHS esplicito o qualitativo dal testo colloquio."""
    return estrai_phs_esplicito_da_testo(testo) or estrai_phs_qualitativo_da_testo(testo)


def _testo_da_step1(step1_parsed: Optional[Dict[str, Any]]) -> str:
    if not isinstance(step1_parsed, dict):
        return ""
    parts: List[str] = []
    for key in (
        "narrativa_clinica_estratta",
        "testo_sorgente",
        "_testo_colloquio_per_tipo",
    ):
        v = step1_parsed.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    estr = step1_parsed.get("estratto_strutturato")
    if isinstance(estr, dict):
        for arr_key in (
            "evoluzione_rispetto_seduta_precedente",
            "sintomi_attuali",
            "storia_recente_problema_attuale",
        ):
            for line in estr.get(arr_key) or []:
                s = str(line or "").strip()
                if s:
                    parts.append(s)
    cmr = step1_parsed.get("clinical_medical_reasoning")
    if isinstance(cmr, dict):
        for key in ("rappresentazione_del_problema", "timeline_clinica"):
            val = cmr.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
            elif isinstance(val, list):
                parts.extend(str(x).strip() for x in val if str(x).strip())
    return "\n".join(parts)


def estrai_phs_da_step1(step1_parsed: Optional[Dict[str, Any]]) -> Optional[float]:
    return estrai_phs_da_testo(_testo_da_step1(step1_parsed))


def estrai_phs_da_metriche_gemini(risultato: Optional[Dict[str, Any]]) -> Optional[float]:
    if not isinstance(risultato, dict):
        return None
    for metrica in risultato.get("metriche_vitali") or []:
        if not isinstance(metrica, dict):
            continue
        tipo = str(metrica.get("tipo_metrica") or metrica.get("tipo") or "").lower()
        if not any(k in tipo for k in ("phs", "salute percepita", "salute generale", "vah")):
            continue
        v = _coerce_phs(metrica.get("valore") or metrica.get("valore_numerico"))
        if v is not None:
            return v
    return None


def inferisci_phs_da_evoluzione(
    testo: str,
    *,
    phs_precedente: Optional[float],
) -> Optional[float]:
    """Delta qualitativo rispetto alla seduta precedente (solo se c'è PHS precedente)."""
    if phs_precedente is None:
        return None
    blob = str(testo or "")
    if not blob.strip():
        return None
    mig = bool(_RX_EVO_MIGLIORA.search(blob))
    peg = bool(_RX_EVO_PEGGIORA.search(blob))
    if mig and not peg:
        return _clamp_phs(phs_precedente + 1.0)
    if peg and not mig:
        return _clamp_phs(phs_precedente - 1.0)
    if mig and peg:
        return phs_precedente
    return None


def risolvi_phs_seduta(
    *,
    testo_colloquio: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    risultato_gemini: Optional[Dict[str, Any]] = None,
    phs_precedente: Optional[float] = None,
    phs_corrente: Optional[float] = None,
    vas_medio: Optional[float] = None,
    evolutiva: bool = False,
    default_prima_visita: float = 5.0,
) -> Tuple[Optional[float], str]:
    """
    Ritorna (valore_phs, fonte).
    fonte: esplicito | qualitativo | gemini | evoluzione | precedente | gemini_soap | default
    """
    blob = "\n".join(
        x
        for x in (
            str(testo_colloquio or "").strip(),
            _testo_da_step1(step1_parsed),
        )
        if x
    )

    v = estrai_phs_esplicito_da_testo(blob)
    if v is not None:
        return v, "esplicito"

    v = estrai_phs_qualitativo_da_testo(blob)
    if v is not None:
        return v, "qualitativo"

    v = estrai_phs_da_metriche_gemini(risultato_gemini)
    if v is not None:
        return v, "gemini"

    if evolutiva:
        v = inferisci_phs_da_evoluzione(blob, phs_precedente=phs_precedente)
        if v is not None:
            return v, "evoluzione"
        if phs_precedente is not None:
            return phs_precedente, "precedente"
        if phs_corrente is not None and phs_corrente != default_prima_visita:
            if not _phs_gemini_spurio_zero(phs_corrente, blob):
                return phs_corrente, "gemini_soap"
        return default_prima_visita, "default"

    if phs_corrente is not None and not _phs_gemini_spurio_zero(phs_corrente, blob):
        return phs_corrente, "gemini_soap"
    return default_prima_visita, "default"


def _phs_gemini_spurio_zero(phs_corrente: Any, blob: str) -> bool:
    """True se LLM ha messo vah=0 senza PHS esplicito 0 nel grezzo (es. schema example)."""
    try:
        if abs(float(phs_corrente)) > 1e-9:
            return False
    except (TypeError, ValueError):
        return False
    # 0 attestato nel testo (PHS 0/10) → non spurio
    if estrai_phs_esplicito_da_testo(blob) is not None:
        return False
    return True


def carica_phs_seduta_precedente(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
    *,
    analisi_model: Any = None,
) -> Optional[float]:
    try:
        if analisi_model is None and db is not None:
            from models.analisi import AnalisiModel

            analisi_model = AnalisiModel(db)
        from core.step1_evolutivo import load_previous_soap_full

        prev = load_previous_soap_full(
            db, str(paziente_id or ""), colloquio_id_escluso, analisi_model=analisi_model
        )
        if not isinstance(prev, dict):
            return None
        ass = prev.get("assessment")
        return phs_da_assessment(ass if isinstance(ass, dict) else {})
    except Exception:
        return None


def phs_da_assessment(assessment: Optional[Dict[str, Any]]) -> Optional[float]:
    if not isinstance(assessment, dict):
        return None
    try:
        from reingegnerizzazione_v2.ui.assessment_extractors import estrai_phs_raw_with_phs_fallback

        return _coerce_phs(estrai_phs_raw_with_phs_fallback(assessment))
    except Exception:
        return _coerce_phs(assessment.get("phs") or assessment.get("vah"))


def scrivi_phs_in_assessment(
    assessment: Dict[str, Any],
    phs: float,
    *,
    fonte: str = "",
) -> None:
    if not isinstance(assessment, dict):
        return
    v = round(_clamp_phs(phs), 1)
    assessment["phs"] = v
    assessment["vah"] = v
    if fonte:
        assessment["_phs_fonte_seduta"] = fonte


def aggiorna_phs_assessment_seduta(
    assessment: Dict[str, Any],
    *,
    testo_colloquio: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    risultato_gemini: Optional[Dict[str, Any]] = None,
    phs_precedente: Optional[float] = None,
    evolutiva: bool = False,
    default_prima_visita: float = 5.0,
) -> Dict[str, Any]:
    """Aggiorna PHS/vah in assessment per la seduta corrente."""
    if not isinstance(assessment, dict):
        return assessment or {}
    phs_corrente = phs_da_assessment(assessment)
    vas_medio = _coerce_phs(assessment.get("vas_medio"))
    phs, fonte = risolvi_phs_seduta(
        testo_colloquio=testo_colloquio,
        step1_parsed=step1_parsed,
        risultato_gemini=risultato_gemini,
        phs_precedente=phs_precedente,
        phs_corrente=phs_corrente,
        vas_medio=vas_medio,
        evolutiva=evolutiva,
        default_prima_visita=default_prima_visita,
    )
    if phs is not None:
        scrivi_phs_in_assessment(assessment, phs, fonte=fonte)
    return assessment


def aggiorna_phs_in_soap(
    soap: Dict[str, Any],
    *,
    testo_colloquio: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    risultato_gemini: Optional[Dict[str, Any]] = None,
    phs_precedente: Optional[float] = None,
    evolutiva: Optional[bool] = None,
) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        ass = {}
        soap["assessment"] = ass
    evo = evolutiva
    if evo is None and isinstance(step1_parsed, dict):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            evo = is_seduta_evolutiva(step1_parsed)
        except Exception:
            evo = False
    aggiorna_phs_assessment_seduta(
        ass,
        testo_colloquio=testo_colloquio,
        step1_parsed=step1_parsed,
        risultato_gemini=risultato_gemini,
        phs_precedente=phs_precedente,
        evolutiva=bool(evo),
    )
    soap["assessment"] = ass
    return soap
