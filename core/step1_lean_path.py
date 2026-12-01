# -*- coding: utf-8 -*-
"""Step1 lean: LLM = solo inventario fasi cliniche (non prosa S).

================================================================================
DISTINZIONE CRITICA — lean inventario ≠ S scheletrica
================================================================================

**Cosa è lean / snelling (qui):**
  Output token **dell'LLM Step1 inventario**: fasi cliniche, atomi APR/HPI,
  lateralità, path-of-care come elenco evidenziato. Racconti prolissi del
  paziente -> atomi clinici compatti. Zero narrativa SOAP verbose dal modello.

**Cosa NON è lean:**
  La **Subjective finale** (``descrizione_sintomi``). Resta **ricca** via
  Pipeline B (``prosa_da_grezzo`` + polish) + scrub completezza.

**Fail-fast:**
  ``MAX_TOKENS`` su inventario -> niente 2°/3° monolith. Enrich deterministico
  da grezzo resta attivo (``enrich_step1_da_grezzo`` / slot completeness).
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

_PRIVACY_BAN = (
    "PRIVACY: niente nomi/cognomi, CF, telefoni, email, indirizzi, "
    "date assolute di nascita/seduta, citazioni dialogo verbatim."
)

_EPISODIO_SINTESI = (
    "Episodi clinici prolissi -> un atomo sintetico per riga "
    "(trauma|chirurgia|farmaco|patologia + lateralità se attestata). "
    "Non copiare paragrafi ASR."
)


def lean_char_threshold() -> int:
    try:
        from core.config import Config

        return int(getattr(Config, "STEP1_LEAN_CHAR_THRESHOLD", 8000) or 8000)
    except Exception:
        return 8000


def lean_compact_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "STEP1_LEAN_COMPACT_ENABLED", True))
    except Exception:
        return True


LEAN_MAX_OUTPUT_TOKENS_HARD_CAP = 8192


def lean_max_output_tokens() -> int:
    try:
        from core.config import Config

        n = int(getattr(Config, "STEP1_LEAN_MAX_OUTPUT_TOKENS", 8192) or 8192)
    except Exception:
        n = 8192
    return max(1024, min(n, LEAN_MAX_OUTPUT_TOKENS_HARD_CAP))


def skip_lean_if_deterministic_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "STEP1_SKIP_LEAN_IF_DETERMINISTIC_OK", True))
    except Exception:
        return True


def skip_lean_char_threshold() -> int:
    try:
        from core.config import Config

        return int(getattr(Config, "STEP1_SKIP_LEAN_CHAR_THRESHOLD", 20000) or 20000)
    except Exception:
        return 20000


def try_deterministic_step1_inventory(
    transcript: str,
) -> Optional[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
    """Se grezzo molto lungo e slot critici già pieni da enrich -> salta lean LLM.

    Ritorna ``(narrativa, parsed, meta)`` oppure ``None`` (procedi con lean).
    """
    if not skip_lean_if_deterministic_enabled():
        return None
    txt = (transcript or "").strip()
    if len(txt) < max(500, skip_lean_char_threshold()):
        return None
    seed = empty_step1_shell(txt)
    try:
        from core.step1_completeness import enrich_step1_from_grezzo

        enriched, _stats = enrich_step1_from_grezzo(txt, seed)
        if isinstance(enriched, dict):
            seed = enriched
    except Exception:
        pass
    try:
        from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

        enrich_step1_da_grezzo_inplace(seed)
    except Exception:
        pass
    try:
        from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

        ensure_step1_slot_completeness_inplace(seed, transcript=txt)
    except Exception:
        pass
    # Prima del skip-lean: riempi O dal grezzo (repair). Thin O ≠ blocco skip /
    # forzatura lean: solo advisory + enrich/post-process (slot completeness).
    try:
        from core.objective_da_grezzo import estrai_reperti_da_grezzo

        es = seed.get("estratto_strutturato") if isinstance(seed, dict) else None
        if isinstance(es, dict):
            for line in estrai_reperti_da_grezzo(txt):
                bucket = es.setdefault("reperti_obiettivi_terapista", [])
                if not isinstance(bucket, list):
                    bucket = []
                    es["reperti_obiettivi_terapista"] = bucket
                k = re.sub(r"\s+", " ", str(line).lower())[:120]
                seen = {
                    re.sub(r"\s+", " ", str(x).lower())[:120]
                    for x in bucket
                    if str(x).strip()
                }
                if k and k not in seen:
                    bucket.append(line)
            from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

            ensure_step1_slot_completeness_inplace(seed, transcript=txt)
    except Exception:
        pass
    sc = seed.get("_step1_slot_completeness") or {}
    if not isinstance(sc, dict) or not bool(sc.get("critical_ok")):
        return None
    if seed.get("_step1_incomplete_for_soap"):
        return None
    narr_out = ""

    try:
        from core.clinical_extract_step1 import (
            _narrativa_da_estratto_strutturato,
            synthesize_narrativa_from_parsed_step1,
        )

        narr_out = (
            _narrativa_da_estratto_strutturato(seed)
            or synthesize_narrativa_from_parsed_step1(seed)
            or ""
        ).strip()
    except Exception:
        narr_out = ""
    if narr_out:
        seed["narrativa_clinica_estratta"] = narr_out
    es = seed.get("estratto_strutturato") if isinstance(seed, dict) else None
    has_inv = isinstance(es, dict) and any(
        isinstance(v, list) and any(str(x).strip() for x in v) for v in es.values()
    )
    if not has_inv and not narr_out:
        return None
    meta = {
        "attempts": 0,
        "final_state": "ok",
        "mode": "deterministic_skip_lean",
        "degraded": False,
        "truncated": False,
        "fail_fast": False,
        "lean_skipped": True,
        "deterministic_inventory": True,
        "s_completeness_still_required": True,
        "pipeline_b_owns_prosa_s": True,
    }
    return narr_out, seed, meta


def grezzo_is_long_for_lean(testo: str, *, threshold: Optional[int] = None) -> bool:
    thr = int(threshold) if threshold is not None else lean_char_threshold()
    return len((testo or "").strip()) >= max(500, thr)


def select_step1_path(
    testo: str,
    *,
    modalita_step1: str = "primo",
    ec_available: bool = False,
) -> str:
    """Percorso Step1 consigliato (solo inventario LLM).

    Ritorna: ``ec_skip`` | ``lean_compact`` | ``monolith_guard`` | ``narrativa_only``.
    """
    modo = (modalita_step1 or "").strip().lower()
    long = grezzo_is_long_for_lean(testo)

    if ec_available and modo != "evolutiva":
        try:
            from core.config import Config

            prefer = bool(getattr(Config, "STEP1_PREFER_EC_SKIP_MONOLITH", True))
        except Exception:
            prefer = True
        if prefer or long:
            return "ec_skip"

    if long and lean_compact_enabled():
        return "lean_compact"

    if long:
        try:
            from core.config import Config

            if bool(getattr(Config, "STEP1_NARRATIVA_ONLY_LONG_ENABLED", False)):
                return "narrativa_only"
        except Exception:
            pass

    return "monolith_guard"


def build_step1_lean_compact_prompt(testo_anonimizzato: str) -> str:
    """Prompt inventario-only: fasi cliniche, zero narrativa SOAP."""
    try:
        from core.clinical_extract_step1 import preprocess_transcript_for_step1

        body = preprocess_transcript_for_step1(testo_anonimizzato or "")
    except Exception:
        body = (testo_anonimizzato or "").strip()
    if len(body) > 100_000:
        body = body[:100_000] + "\n...[troncato]..."

    return f"""Ruolo: **rilevatore di fasi cliniche** del colloquio. NON sei un redattore SOAP.

Compito: estrarre SOLO inventario evidence-gated (atomi / fasi).
La prosa Subjective **ricca** (motivo, onset, concomitanti, path, HPI) la scrive
Pipeline B dal grezzo — non abbreviarla qui e non emettere stub «Distretto: dolore».

{_PRIVACY_BAN}

{_EPISODIO_SINTESI}

INPUT (de-identificato):
---
{body}
---

OUTPUT — SOLO JSON (niente markdown):
{{
  "estratto_strutturato": {{
    "sintomi_attuali": ["<dominio>; <lato se noto>; <HPI breve attestato>"],
    "anamnesi_patologica_remota": ["<un evento trauma|chirurgia|farmaco|patologia per riga + lato>"],
    "percorso_di_cure": ["<fisio|ortopedico|RM|infiltrazione|… se detto>"],
    "fattori_aggravanti": ["<sede -> fattore>"],
    "fattori_allevianti": ["<sede -> fattore>"],
    "reperti_obiettivi_terapista": ["<reperti O in seduta: palpazione/ROM/test/postura attestati; distretto+lato+esito>"]
  }}
}}

Regole ferree:
- Solo fatti detti nel transcript. Non inventare.
- Lateralità quando il grezzo la dà in finestra sull'anatomia/trauma/intervento.
- Timing solo relativo («circa 10 giorni fa», «anni fa») — mai date assolute.
- Un APR = un bullet (no mashup); racconto lungo -> un atomo sintetico, non paragrafo.
- Max 12 sintomi, 16 APR, 6 path, **fino a 16 reperti O** se attestati.
- **O obbligatorio** se nel transcript ci sono palpazione, ROM, test, postura:
  elenca i reperti in `reperti_obiettivi_terapista`.
- **Fattori:** solo modulanti attuali detti dal paziente.
- **Vietato**: narrativa lunga, `narrativa_clinica_estratta`, `facts[]`, ICD, dialogo verbatim, jargon TART/Sticky in S.

Rispondi SOLO con il JSON."""


def lean_fail_meta(
    *,
    reason: str = "max_tokens",
    truncated: bool = True,
    attempts: int = 1,
    mode: str = "lean_compact",
) -> Dict[str, Any]:
    """Meta fail-fast inventario. Non implica S thin: B/scrub restano obbligatori."""
    return {
        "reason": reason,
        "step1_fail_reason": reason,
        "truncated": bool(truncated),
        "attempts": int(attempts),
        "mode": mode,
        "degraded": True,
        "fail_fast": True,
        "lean_path": True,
        "s_completeness_still_required": True,
        "pipeline_b_owns_prosa_s": True,
    }


def empty_step1_shell(transcript: str) -> Dict[str, Any]:
    """Shell vuoto per enrich deterministico post-MAX_TOKENS."""
    return {
        "_testo_colloquio_grezzo": (transcript or "")[:200000],
        "_step1_pipeline": "deterministic_enrich",
        "_step1_llm_role": "inventory_fallback",
        "_s_prose_owner": "pipeline_b",
        "estratto_strutturato": {
            "sintomi_attuali": [],
            "storia_recente_problema_attuale": [],
            "anamnesi_patologica_remota": [],
            "farmaci_comorbidita_fattori_rischio": [],
            "esami_referti_citati": [],
            "percorso_di_cure": [],
            "fattori_aggravanti": [],
            "fattori_allevianti": [],
            "reperti_obiettivi_terapista": [],
            "piano_esplicito": [],
        },
    }


_LEAN_INVENTORY_CAPS = {
    "sintomi_attuali": 12,
    "anamnesi_patologica_remota": 16,
    "percorso_di_cure": 6,
    "fattori_aggravanti": 8,
    "fattori_allevianti": 8,
    "reperti_obiettivo_chiave": 16,
    "reperti_obiettivi_terapista": 16,
}


def _bridge_lean_reperti_o_inplace(parsed: Dict[str, Any]) -> None:
    es = parsed.get("estratto_strutturato")
    if not isinstance(es, dict):
        return
    canon = [
        str(x).strip()
        for x in (es.get("reperti_obiettivi_terapista") or [])
        if str(x).strip()
    ]
    alias = [
        str(x).strip()
        for x in (es.get("reperti_obiettivo_chiave") or [])
        if str(x).strip()
    ]
    if not canon and alias:
        es["reperti_obiettivi_terapista"] = alias[:16]
    elif alias:
        seen = {re.sub(r"\s+", " ", c.lower())[:120] for c in canon}
        for a in alias:
            k = re.sub(r"\s+", " ", a.lower())[:120]
            if k and k not in seen:
                seen.add(k)
                canon.append(a)
        es["reperti_obiettivi_terapista"] = canon[:16]
    es.pop("reperti_obiettivo_chiave", None)


def _cap_lean_inventory_inplace(parsed: Dict[str, Any]) -> None:
    es = parsed.get("estratto_strutturato")
    if not isinstance(es, dict):
        return
    for key, cap in _LEAN_INVENTORY_CAPS.items():
        raw = es.get(key)
        if isinstance(raw, list) and len(raw) > cap:
            es[key] = raw[:cap]


def parse_lean_compact_to_step1(
    raw_text: str,
    *,
    transcript: str = "",
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Parse inventario lean -> parsed; enrich deterministico da grezzo."""
    from core.clinical_extract_step1 import parse_step1_json_response

    _narr_llm, parsed = parse_step1_json_response(raw_text or "")
    if not isinstance(parsed, dict):
        try:
            from core.step1_extract_compat import recover_truncated_step1_json

            recovered = recover_truncated_step1_json(raw_text or "")
            if isinstance(recovered, dict):
                parsed = recovered
        except Exception:
            parsed = None
    if not isinstance(parsed, dict):
        return "", None
    parsed.pop("narrativa_clinica_estratta", None)
    if transcript and not str(parsed.get("_testo_colloquio_grezzo") or "").strip():
        parsed["_testo_colloquio_grezzo"] = transcript[:200000]
    parsed["_step1_pipeline"] = "lean_compact"
    parsed["_step1_llm_role"] = "inventory_only"
    parsed["_s_prose_owner"] = "pipeline_b"
    _bridge_lean_reperti_o_inplace(parsed)
    _cap_lean_inventory_inplace(parsed)
    try:
        from core.fattori_modulanti_estrazione import hygiene_fattori_estratto_inplace

        es = parsed.get("estratto_strutturato")
        if isinstance(es, dict):
            hygiene_fattori_estratto_inplace(es)
    except Exception:
        pass
    try:
        from core.step1_completeness import enrich_step1_from_grezzo

        enriched, _stats = enrich_step1_from_grezzo(transcript or "", parsed)
        if isinstance(enriched, dict):
            parsed = enriched
    except Exception:
        pass
    try:
        from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

        enrich_step1_da_grezzo_inplace(parsed)
    except Exception:
        pass
    try:
        from core.step1_slot_completeness import ensure_step1_slot_completeness_inplace

        ensure_step1_slot_completeness_inplace(parsed, transcript=transcript or "")
    except Exception:
        pass
    _bridge_lean_reperti_o_inplace(parsed)
    _cap_lean_inventory_inplace(parsed)
    narr_out = ""
    try:
        from core.clinical_extract_step1 import (
            _narrativa_da_estratto_strutturato,
            synthesize_narrativa_from_parsed_step1,
        )

        narr_out = (
            _narrativa_da_estratto_strutturato(parsed)
            or synthesize_narrativa_from_parsed_step1(parsed)
            or ""
        ).strip()
    except Exception:
        narr_out = ""
    if narr_out:
        parsed["narrativa_clinica_estratta"] = narr_out
    return narr_out, parsed
