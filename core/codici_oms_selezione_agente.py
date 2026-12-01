# -*- coding: utf-8 -*-
"""
Micro-agente di selezione codice OMS (WHO/MMS).

Prova controllata: sceglie tra top-N candidati già ricercati dal motore
(query = lemma), oppure defer N/D. Non riscrive SOAP, non inventa diagnosi.

Quando scatta (flag ON):
  - >1 candidato lemma-ok (ambiguità), oppure
  - first-hit / tutti i candidati falliscono il lemma check (codice vuoto post-veto).

Short-circuit: 1 solo candidato lemma-ok → nessun LLM.

Post-scelta: il motore riapplica ``COND_CODICE_LEMMA_MISMATCH`` /
``NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO`` come veto hard.

Attivazione:
  ANETOMY_OMS_SELECTION_AGENT=1  (default ON in staging)
  ANETOMY_OMS_SELECTION_AGENT=0  → comportamento precedente (solo veto motore)
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence

logger = logging.getLogger(__name__)

EsitoAgente = Literal["ok", "defer"]

OMS_SELECTION_AGENT_TOP_N = 8
OMS_SELECTION_AGENT_TIMEOUT_SEC = 12.0
OMS_SELECTION_AGENT_MAX_SNIPPET = 280


def oms_selection_agent_enabled() -> bool:
    """Flag opt-in staging: default ON; disabilita con =0 / false / off."""
    raw = os.getenv("ANETOMY_OMS_SELECTION_AGENT", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


@dataclass
class OmsSelectionAgentResult:
    codice: str
    titolo: str
    confidenza: float
    esito: EsitoAgente
    motivo: str = ""

    def to_audit(self) -> Dict[str, Any]:
        d = asdict(self)
        d["invoked"] = True
        return d


def _s(v: Any) -> str:
    return str(v or "").strip()


def _codice_di(c: dict) -> str:
    for k in ("codice", "theCode", "code", "codice_icd11", "codice_icf"):
        v = _s(c.get(k))
        if v:
            return v
    return ""


def _titolo_di(c: dict) -> str:
    return _s(
        c.get("title")
        or c.get("descrizione")
        or c.get("descrizione_codice")
        or c.get("label")
        or c.get("name")
    )[:160]


def _score_di(c: dict) -> float:
    for k in ("score", "rankingScore", "matchScore", "_score"):
        try:
            return float(c.get(k))
        except (TypeError, ValueError):
            continue
    return 0.0


def normalizza_candidati_per_agente(
    candidati: Sequence[dict],
    *,
    top_n: int = OMS_SELECTION_AGENT_TOP_N,
) -> List[Dict[str, Any]]:
    """Lista tipizzata (codice, titolo, score) per il prompt; dedupe per codice."""
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for c in candidati or []:
        if not isinstance(c, dict):
            continue
        code = _codice_di(c)
        if not code:
            continue
        key = code.upper()
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "codice": code,
                "titolo": _titolo_di(c),
                "score": _score_di(c),
            }
        )
        if len(out) >= max(1, int(top_n)):
            break
    return out


def deve_invocare_agente_selezione(
    *,
    n_candidati: int,
    n_lemma_ok: int,
    enabled: Optional[bool] = None,
) -> bool:
    """
    True solo se il path si risolverebbe male / ambiguo.

    Short-circuit: 1 lemma-ok → False (no costo LLM).
    """
    if enabled is None:
        enabled = oms_selection_agent_enabled()
    if not enabled:
        return False
    if n_candidati <= 0:
        return False
    if n_lemma_ok == 1:
        return False
    # Ambiguità (>1 ok) oppure primo/tutti falliscono lemma (0 ok, candidati presenti)
    return n_lemma_ok != 1 and n_candidati >= 1


def _build_prompt(
    *,
    condizione: str,
    distretto: str,
    lato: str,
    candidati: List[Dict[str, Any]],
    transcript_snippet: str,
) -> str:
    payload = {
        "condizione": (condizione or "")[:200],
        "distretto": (distretto or "")[:80],
        "lato": (lato or "")[:40],
        "candidati": candidati,
        "transcript_snippet": (transcript_snippet or "")[:OMS_SELECTION_AGENT_MAX_SNIPPET],
    }
    return f"""Sei un micro-agente di selezione codice ICD-11/OMS.
Scegli AL PIÙ un codice dalla lista candidati, fedele al lemma clinico della condizione.
Vietato: inventare codici assenti dalla lista; sostituire diagnosi specifica con dolore generico dello stesso distretto (es. capsulite → Metatarsalgia); prosa SOAP.

Rispondi SOLO JSON:
{{"codice":"<codice o vuoto>","titolo":"<titolo candidato o vuoto>","confidenza":0.0,"esito":"ok"|"defer"}}

Regole esito:
- "ok" solo se un candidato della lista matcha il lemma (stesso concetto clinico).
- "defer" se nessuno è fedele, se ambiguità non risolvibile, o confidenza bassa.

Input:
{json.dumps(payload, ensure_ascii=False)}
"""


def _parse_agent_json(raw: str) -> Optional[OmsSelectionAgentResult]:
    txt = _s(raw)
    if not txt:
        return None
    txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
    txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}") + 1
    if start < 0 or end <= start:
        return None
    try:
        from core.json_utils import parse_json_llm_response

        data, _ = parse_json_llm_response(txt[start:end])
    except Exception:
        try:
            data = json.loads(txt[start:end])
        except Exception:
            return None
    if not isinstance(data, dict):
        return None
    esito_raw = _s(data.get("esito")).lower()
    esito: EsitoAgente = "ok" if esito_raw == "ok" else "defer"
    try:
        conf = float(data.get("confidenza") if data.get("confidenza") is not None else 0.0)
    except (TypeError, ValueError):
        conf = 0.0
    conf = max(0.0, min(1.0, conf))
    codice = _s(data.get("codice"))
    titolo = _s(data.get("titolo"))[:160]
    if esito == "ok" and not codice:
        esito = "defer"
    if esito == "ok" and conf < 0.35:
        esito = "defer"
        return OmsSelectionAgentResult(
            codice="",
            titolo="",
            confidenza=conf,
            esito="defer",
            motivo="confidenza_bassa",
        )
    return OmsSelectionAgentResult(
        codice=codice if esito == "ok" else "",
        titolo=titolo if esito == "ok" else "",
        confidenza=conf,
        esito=esito,
        motivo=_s(data.get("motivo"))[:120],
    )


def _resolve_api_key(api_key: Optional[str]) -> str:
    if _s(api_key):
        return _s(api_key)
    try:
        from core.api_key_manager import APIKeyManager

        return _s(APIKeyManager.get_gemini_api_key())
    except Exception:
        return _s(
            os.getenv("GEMINI_API_KEY")
            or os.getenv("ANETOMY_GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )


def _call_gemini_json(prompt: str, *, api_key: str, timeout_sec: float) -> str:
    """Chiamata Gemini corta; usa timeout RPC di GeminiService se disponibile."""
    import google.generativeai as genai

    try:
        from core.config import Config

        model_name = (
            getattr(Config, "GEMINI_MODEL_NON_SOAP_FIRST", None)
            or getattr(Config, "GEMINI_MODEL_DEFAULT", None)
            or "gemini-2.5-flash-lite"
        )
    except Exception:
        model_name = "gemini-2.5-flash-lite"

    genai.configure(api_key=api_key)
    gen_cfg: Dict[str, Any] = {
        "temperature": 0.1,
        "max_output_tokens": 256,
        "response_mime_type": "application/json",
    }
    model = genai.GenerativeModel(model_name=model_name, generation_config=gen_cfg)
    try:
        from services.gemini_service import GeminiService

        svc = GeminiService.__new__(GeminiService)
        resp = svc._generate_content_with_rpc_timeout(model, prompt, float(timeout_sec))
        txt = svc._extract_response_text(resp) or ""
        return txt
    except Exception:
        # Fallback senza GeminiService (test / ambienti ridotti)
        resp = model.generate_content(prompt)
        return getattr(resp, "text", None) or ""


def scegli_codice_oms_con_agente(
    *,
    condizione: str,
    distretto: str = "",
    lato: str = "",
    candidati: Sequence[dict],
    transcript_snippet: str = "",
    api_key: Optional[str] = None,
    timeout_sec: float = OMS_SELECTION_AGENT_TIMEOUT_SEC,
    agent_fn: Optional[Callable[..., OmsSelectionAgentResult]] = None,
) -> OmsSelectionAgentResult:
    """
    Invoca il micro-agente (o ``agent_fn`` mock). Timeout/fail → defer, mai first-hit sporco.
    """
    norm = normalizza_candidati_per_agente(candidati)
    if not norm:
        return OmsSelectionAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="nessun_candidato"
        )

    if agent_fn is not None:
        try:
            res = agent_fn(
                condizione=condizione,
                distretto=distretto,
                lato=lato,
                candidati=norm,
                transcript_snippet=transcript_snippet,
            )
            if isinstance(res, OmsSelectionAgentResult):
                return _vincola_a_lista(res, norm)
            if isinstance(res, dict):
                parsed = OmsSelectionAgentResult(
                    codice=_s(res.get("codice")),
                    titolo=_s(res.get("titolo")),
                    confidenza=float(res.get("confidenza") or 0.0),
                    esito="ok" if _s(res.get("esito")).lower() == "ok" else "defer",
                    motivo=_s(res.get("motivo")),
                )
                return _vincola_a_lista(parsed, norm)
        except Exception as exc:
            logger.info("oms_selection_agent mock/fn fail → defer: %s", exc)
            return OmsSelectionAgentResult(
                codice="", titolo="", confidenza=0.0, esito="defer", motivo="agent_fn_error"
            )

    key = _resolve_api_key(api_key)
    if not key:
        return OmsSelectionAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="api_key_assente"
        )

    prompt = _build_prompt(
        condizione=condizione,
        distretto=distretto,
        lato=lato,
        candidati=norm,
        transcript_snippet=transcript_snippet,
    )
    try:
        raw = _call_gemini_json(prompt, api_key=key, timeout_sec=timeout_sec)
        parsed = _parse_agent_json(raw)
        if parsed is None:
            return OmsSelectionAgentResult(
                codice="", titolo="", confidenza=0.0, esito="defer", motivo="json_invalido"
            )
        return _vincola_a_lista(parsed, norm)
    except Exception as exc:
        logger.info("oms_selection_agent fail → defer: %s", exc)
        return OmsSelectionAgentResult(
            codice="", titolo="", confidenza=0.0, esito="defer", motivo="timeout_o_errore"
        )


def _vincola_a_lista(
    res: OmsSelectionAgentResult, candidati: List[Dict[str, Any]]
) -> OmsSelectionAgentResult:
    """Se esito=ok ma codice non in lista → defer (anti-hallucination)."""
    if res.esito != "ok":
        return OmsSelectionAgentResult(
            codice="",
            titolo="",
            confidenza=res.confidenza,
            esito="defer",
            motivo=res.motivo or "defer",
        )
    code_u = res.codice.upper()
    for c in candidati:
        if _s(c.get("codice")).upper() == code_u:
            return OmsSelectionAgentResult(
                codice=_s(c.get("codice")),
                titolo=_s(c.get("titolo")) or res.titolo,
                confidenza=res.confidenza,
                esito="ok",
                motivo=res.motivo or "scelta_agente",
            )
    return OmsSelectionAgentResult(
        codice="",
        titolo="",
        confidenza=res.confidenza,
        esito="defer",
        motivo="codice_non_in_lista",
    )


def applica_scelta_agente_con_veto(
    *,
    condizione_blob: str,
    scelta: OmsSelectionAgentResult,
    candidati_raw: Sequence[dict],
) -> Dict[str, Any]:
    """
    Post-scelta: veto hard lemma. Ritorna dict con chiavi
    ``accettato``, ``candidato``, ``motivo_veto``, ``agent``.
    """
    audit = scelta.to_audit()
    if scelta.esito != "ok" or not scelta.codice:
        return {
            "accettato": False,
            "candidato": None,
            "motivo_veto": scelta.motivo or "defer",
            "agent": audit,
        }
    cand = None
    for c in candidati_raw or []:
        if not isinstance(c, dict):
            continue
        if _codice_di(c).upper() == scelta.codice.upper():
            cand = c
            break
    if cand is None:
        cand = {
            "codice": scelta.codice,
            "title": scelta.titolo,
            "descrizione": scelta.titolo,
        }
    blob = f"{_codice_di(cand)} {_titolo_di(cand)}"
    try:
        from core.codici_associazione_regole import valida_lemma_condizione_vs_codice

        ok, why = valida_lemma_condizione_vs_codice(condizione_blob, blob)
    except Exception:
        ok, why = True, "ok"
    if not ok:
        return {
            "accettato": False,
            "candidato": None,
            "motivo_veto": why,
            "agent": {**audit, "veto_hard": why, "esito": "defer"},
        }
    return {
        "accettato": True,
        "candidato": cand,
        "motivo_veto": "",
        "agent": audit,
    }
