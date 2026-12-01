# -*- coding: utf-8 -*-
"""Adapter AI opzionale → lista ClinicalFact (JSON schema).

Default OFF. Non spezza detector-first: fallimenti → None (pipeline usa solo detector).

Flag:
  ANETOMY_SOAP_STRANGLER_AI=1          → tenta extract Gemini JSON
  ANETOMY_SOAP_STRANGLER_AI_PREFER=1   → prefer_ai (AI prima, detector additivo)
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

FACT_JSON_SCHEMA_HINT = """
Restituisci SOLO un JSON oggetto (fatti atomici — VIETATO prosa SOAP completa):
{
  "facts": [
    {
      "id": "opzionale",
      "kind": "symptom|limitation|hpi_slot|path_of_care|apr_event|finding|test|palpation|imaging|interpretation|treatment_done|treatment_plan|drug|medication|comorbidity|laterality_pending|activity|other",
      "source": "paziente|clinico|documento|incerto",
      "dest": "S|O|A|P|ignore",
      "text_norm": "fatto clinico breve normalizzato, senza inventare",
      "text_raw": "span grezzo opzionale",
      "anatomy_ref": "cervicale|lombare|spalla|ginocchio|masticazione|voce|piede|mano|anca|…",
      "laterality": "right|left|bilateral|unspecified",
      "confidence": 0.0-1.0,
      "needs_review": false,
      "ambiguity_reason": "",
      "section_affinity": "S|O|DS|A|P|APR",
      "attributes": {"o_slot": "segni|limitazioni|note", "structural": false},
      "evidence": [{"quote": "frase attestata dal grezzo", "confidence": 0.7}]
    }
  ],
  "codici_candidati": [
    {
      "ambito": "P1|P2|P3",
      "condizione": "breve",
      "distretto": "anatomy_ref",
      "laterality": "right|left|bilateral|unspecified",
      "evidenza": "citazione breve",
      "codice": null
    }
  ]
}
ATTRIBUZIONE OBBLIGATORIA:
- source=paziente solo voce paziente; clinico=esami/test/palpazione/interpretazioni/trattamenti;
  documento=ref imaging/referti; incerto se speaker non chiaro → needs_review=true.
- dest: S←paziente; O←osservazioni/test/documento; A←interpretation (ipotesi); P←treatment_*;
  ignore se non clinico.
- Incerto / ASR dubbio (L1.L32, fascia tora colombare, farmaco senza dose) → needs_review=true
  + ambiguity_reason; NON inventare lateralità/farmaci/chirurgia/score TART.
Distribuzione P1/P2/P3 (facts→codici; compile_codes):
- P1 = sintomi paziente (source paziente, dest S); P2 = APR/drug; P3 = finding/test O.
Vietati stub («A livello…», «[Paziente]»), mismatch sede/label; DS solo structural=true;
sopraspinoso → anatomy_ref=spalla; niente dump dialogo.
""".strip()

def ai_extract_enabled() -> bool:
    raw = os.getenv("ANETOMY_SOAP_STRANGLER_AI", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def ai_prefer_enabled() -> bool:
    raw = os.getenv("ANETOMY_SOAP_STRANGLER_AI_PREFER", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def try_extract_ai_facts(
    grezzo: str,
    *,
    force: bool = False,
) -> Optional[List[Dict[str, Any]]]:
    """
    Chiama Gemini (se flag/keys) e ritorna lista dict fatti, oppure None.

    ``force=True`` bypassa il flag env (solo test/manual).
    """
    if not force and not ai_extract_enabled():
        return None
    tr = str(grezzo or "").strip()
    if len(tr) < 40:
        return None

    try:
        from core.soap_strangler.extract import ai_extract_ready

        if not ai_extract_ready() and not force:
            return None
    except Exception:
        pass

    try:
        raw = _call_gemini_facts(tr)
    except Exception as exc:  # noqa: BLE001
        logger.info("strangler AI extract skip: %s", exc)
        return None
    return parse_ai_facts_json(raw)


def parse_ai_facts_json(raw: str) -> Optional[List[Dict[str, Any]]]:
    """Parsing tollerante di risposta JSON → lista fact dict."""
    text = str(raw or "").strip()
    if not text:
        return None
    data = _loads_json_loose(text)
    if data is None:
        return None
    items = data.get("facts") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return None
    out: List[Dict[str, Any]] = []
    for raw_f in items:
        if not isinstance(raw_f, dict):
            continue
        label = str(raw_f.get("label") or "").strip()
        if not label:
            continue
        # normalizza anatomy_ref se presente
        anat = str(raw_f.get("anatomy_ref") or "").strip()
        if anat:
            try:
                from core.soap_strangler.anatomy import resolve_anatomy_ref

                resolved = resolve_anatomy_ref(anat)
                if resolved:
                    raw_f = {**raw_f, "anatomy_ref": resolved}
            except Exception:
                pass
        # force shoulder for sopraspinoso labels
        lab_l = label.lower()
        if any(
            x in lab_l
            for x in ("sopraspinos", "sovraspinos", "pollice in basso", "cuffia")
        ):
            raw_f = {**raw_f, "anatomy_ref": "spalla"}
        out.append(raw_f)
    return out or None


def _loads_json_loose(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", text)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def _call_gemini_facts(grezzo: str) -> str:
    """Riusa stack Gemini già presente nel repo (browser/OMS)."""
    import google.generativeai as genai

    api_key = (
        os.getenv("GEMINI_API_KEY")
        or os.getenv("ANETOMY_GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or ""
    ).strip()
    if not api_key:
        try:
            from core.api_key_manager import APIKeyManager

            api_key = str(APIKeyManager.get_gemini_api_key() or "").strip()
        except Exception:
            api_key = ""
    if not api_key:
        raise RuntimeError("api_key_assente")

    try:
        from core.config import Config

        model_name = (
            getattr(Config, "GEMINI_MODEL_NON_SOAP_FIRST", None)
            or getattr(Config, "GEMINI_MODEL_DEFAULT", None)
            or "gemini-2.5-flash-lite"
        )
    except Exception:
        model_name = "gemini-2.5-flash-lite"

    # Cap grezzo: evita dump enorme
    snippet = grezzo if len(grezzo) <= 24000 else grezzo[:24000]
    prompt = (
        "Sei un estrattore di fatti clinici per cartella SOAP osteopatica.\n"
        f"{FACT_JSON_SCHEMA_HINT}\n\n"
        "GREZZO COLLOQUIO:\n"
        f"{snippet}\n"
    )
    genai.configure(api_key=api_key)
    gen_cfg: Dict[str, Any] = {
        "temperature": 0.1,
        "max_output_tokens": 4096,
        "response_mime_type": "application/json",
    }
    model = genai.GenerativeModel(model_name=model_name, generation_config=gen_cfg)
    try:
        from services.gemini_service import GeminiService

        svc = GeminiService.__new__(GeminiService)
        resp = svc._generate_content_with_rpc_timeout(model, prompt, 45.0)
        return svc._extract_response_text(resp) or ""
    except Exception:
        resp = model.generate_content(prompt)
        return getattr(resp, "text", None) or ""
