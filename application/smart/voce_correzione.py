# -*- coding: utf-8 -*-
"""Correzioni vocali/testuali → proposta di patch sul report Smart (A/O/P).

Flusso minimo: testo dettato o trascritto → patch campi → anteprima → conferma SOAP.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

from application.smart.smart_report_fields import SMART_FIELD_LABELS, SMART_FIELD_KEYS
from application.smart.soap_report_edit import edit_form_from_soap

logger = logging.getLogger(__name__)

_FIELD_LABELS = dict(SMART_FIELD_LABELS)
_FIELD_KEYS = tuple(SMART_FIELD_KEYS)


def _norm_space(s: str) -> str:
    return " ".join(str(s or "").split()).strip()


def _lines(s: str) -> List[str]:
    out = []
    for ln in str(s or "").replace("\r\n", "\n").split("\n"):
        t = ln.strip(" \t-–—•*")
        if t:
            out.append(t)
    return out


def _join_lines(items: List[str]) -> str:
    return "\n".join(items)


def _add_line(current: str, line: str) -> str:
    line = _norm_space(line)
    if not line:
        return current or ""
    cur = _lines(current)
    low = {x.lower() for x in cur}
    if line.lower() not in low:
        cur.append(line)
    return _join_lines(cur)


def _remove_matching(current: str, needle: str) -> str:
    needle_l = _norm_space(needle).lower()
    if not needle_l:
        return current or ""
    kept = []
    for ln in _lines(current):
        if needle_l in ln.lower() or ln.lower() in needle_l:
            continue
        kept.append(ln)
    return _join_lines(kept)


def _detect_target_field(text: str) -> Optional[str]:
    low = text.lower()
    rules = [
        (r"\b(?:sintesi|valutazione\s+clinica|assessment)\b", "a_sintesi"),
        (r"\b(?:ipotesi|diagnos[iì]|problemi?)\b", "a_ipotesi"),
        (
            r"\b(?:limitazioni\s+funzionali|limitazione\s+funzionale|"
            r"funzione\s+di\s+spinta|rigidit[aà]\s+dell['’]?alluce)\b",
            "o_limitazioni",
        ),
        (
            r"\b(?:reperti|note\s+d['’]?esame|osservazioni?\s+(?:cliniche|esame)|"
            r"segni\s+clinic|obiettivo|palpazion)\b",
            "o_reperti",
        ),
        (r"\b(?:in\s+seduta|trattamento\s+in\s+seduta|interventi?\s+in\s+seduta)\b", "p_in_seduta"),
        (r"\b(?:consigli|educazione)\b", "p_consigli"),
        (r"\b(?:a\s+casa|lavoro\s+a\s+casa|eserciz|autocura)\b", "p_casa"),
        (r"\b(?:accertament|esami?\s+consigliat|rx\b|ecograf|risonanza)\b", "p_accertamenti"),
        (r"\b(?:prescrizione|percorso|terapie?\s+prescritt)\b", "p_percorso"),
        (r"\b(?:follow[\-\s]?up|monitoraggio|rivalut)\b", "p_followup"),
    ]
    for pat, field in rules:
        if re.search(pat, low, flags=re.I):
            return field
    return None


def _extract_payload(text: str) -> str:
    """Toglie prefissi tipo 'aggiungi a casa:' lasciando il contenuto."""
    t = _norm_space(text)
    t = re.sub(
        r"(?i)^(nella|nel|nella\s+sezione|per\s+la|per\s+il|alla|al)\s+"
        r"(?:sintesi|valutazione|ipotesi|problemi|reperti|note|segni|seduta|consigli|"
        r"casa|accertamenti|prescrizione|percorso|follow[\-\s]?up|monitoraggio)\s*"
        r"[:,\-]?\s*",
        "",
        t,
    )
    t = re.sub(
        r"(?i)^(aggiungi|aggiungere|metti|inserisci|togli|rimuovi|cancella|sostituisci|"
        r"modifica|correggi|scrivi|imposta)\s+"
        r"(?:(?:nella|nel|alla|al|in|a)\s+)?"
        r"(?:sintesi|valutazione|ipotesi|problemi|reperti|note(?:\s+d['’]?esame)?|segni|"
        r"seduta|consigli|casa|lavoro\s+a\s+casa|accertamenti|prescrizione|percorso|"
        r"follow[\-\s]?up|monitoraggio)\s*"
        r"[:,\-]?\s*",
        "",
        t,
    )
    t = re.sub(r"(?i)^(che|con|:)\s+", "", t)
    return t.strip(" .;")


def propose_patches_heuristic(base_form: Mapping[str, str], correzione: str) -> Dict[str, str]:
    """
    Parser leggero IT. Restituisce solo i campi da cambiare (valore finale completo).
    """
    text = _norm_space(correzione)
    if len(text) < 4:
        return {}

    low = text.lower()
    field = _detect_target_field(text)
    out: Dict[str, str] = {}

    # Sostituisci intera sintesi: "nella sintesi metti/scrivi/sostituisci ..."
    if field == "a_sintesi" or re.search(r"(?i)\bsintesi\b", low):
        if re.search(r"(?i)\b(sostituisci|riscrivi|metti|scrivi|imposta|diventa|sia)\b", low):
            payload = _extract_payload(text)
            if payload and len(payload) > 8:
                out["a_sintesi"] = payload
                return out
        if re.search(r"(?i)\b(aggiungi|aggiungere)\b", low):
            payload = _extract_payload(text)
            if payload:
                out["a_sintesi"] = _norm_space(
                    (base_form.get("a_sintesi") or "") + " " + payload
                )
                return out

    # Aggiungi / togli su liste
    is_add = bool(re.search(r"(?i)\b(aggiungi|aggiungere|metti|inserisci)\b", low))
    is_del = bool(re.search(r"(?i)\b(togli|rimuovi|cancella|elimina)\b", low))

    if field and (is_add or is_del):
        payload = _extract_payload(text)
        if not payload:
            return out
        cur = base_form.get(field) or ""
        if field == "a_sintesi":
            if is_add:
                out[field] = _norm_space(cur + " " + payload)
            elif is_del:
                # rimozione grezza della sottostringa
                cleaned = re.sub(re.escape(payload), "", cur, flags=re.I)
                out[field] = _norm_space(cleaned)
            return out
        if is_add:
            out[field] = _add_line(cur, payload)
        else:
            out[field] = _remove_matching(cur, payload)
        return out

    # "a casa: cammino 20 min" senza verbo
    if field and ":" in text:
        payload = text.split(":", 1)[1].strip()
        if payload:
            if field == "a_sintesi":
                out[field] = payload
            else:
                out[field] = _add_line(base_form.get(field) or "", payload)
            return out

    # Fallback: se parla di casa/seduta senza verbo → aggiungi
    if field and field.startswith("p_") and len(text) > 12:
        payload = _extract_payload(text) or text
        out[field] = _add_line(base_form.get(field) or "", payload)
        return out

    # Ultimo fallback: appendi alla sintesi come nota operatore
    if len(text) > 20 and not field:
        note = f"[Correzione] {text}"
        out["a_sintesi"] = _norm_space((base_form.get("a_sintesi") or "") + " " + note)
    return out


def _propose_patches_gemini(base_form: Mapping[str, str], correzione: str) -> Dict[str, str]:
    """Opzionale: JSON campi da aggiornare via Gemini (se disponibile)."""
    try:
        from application.smart.analysis_runtime import resolve_smart_modello, seed_analysis_runtime
        from services.gemini_service import GeminiService

        seed_analysis_runtime({}, modello=resolve_smart_modello())
        gs = GeminiService()
        modello = resolve_smart_modello()
        prompt = (
            "Sei un assistente clinico. Ti do i campi attuali del report Smart (A/O/P) "
            "e una CORREZIONE del terapista (dettata). "
            "Restituisci SOLO un JSON oggetto con le chiavi da modificare tra: "
            + ", ".join(_FIELD_KEYS)
            + ". "
            "Per le liste usa testo multilinea (una voce per riga). "
            "Non inventare dati clinici non richiesti. Se la correzione è ambigua, "
            "scegli il campo più plausibile. Nessun markdown.\n\n"
            f"CAMPI_ATTUALI:\n{json.dumps(dict(base_form), ensure_ascii=False)}\n\n"
            f"CORREZIONE:\n{correzione.strip()}\n"
        )
        model = gs._get_model(modello) if hasattr(gs, "_get_model") else None
        if model is None:
            # API tipica GeminiService
            if hasattr(gs, "model"):
                model = gs.model
        if model is None:
            return {}
        resp = gs._generate_content_with_rpc_timeout(model, prompt, 45.0)
        raw = getattr(resp, "text", None) or str(resp)
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
        data = json.loads(raw)
        if not isinstance(data, dict):
            return {}
        out = {}
        for k in _FIELD_KEYS:
            if k in data and data[k] is not None:
                out[k] = str(data[k]).strip()
        return out
    except Exception as e:
        logger.info("voce_correzione Gemini non usata: %s", e)
        return {}


def build_patch_preview(
    soap: Any,
    correzione: str,
    *,
    use_gemini: bool = True,
) -> Dict[str, Any]:
    """
    {
      correzione, method, form (completo post-patch),
      patches: [{field, label, before, after}]
    }
    """
    base = edit_form_from_soap(soap)
    correzione = _norm_space(correzione)
    if len(correzione) < 4:
        raise ValueError("Correzione troppo corta.")

    proposed = propose_patches_heuristic(base, correzione)
    method = "heuristic"
    if not proposed and use_gemini:
        proposed = _propose_patches_gemini(base, correzione)
        if proposed:
            method = "gemini"

    if not proposed:
        raise ValueError(
            "Non ho capito cosa modificare. Prova: "
            "«Aggiungi a casa: cammino 20 minuti» oppure "
            "«Nella sintesi metti: …»."
        )

    merged = dict(base)
    patches: List[Dict[str, str]] = []
    for k, v in proposed.items():
        if k not in _FIELD_KEYS:
            continue
        before = base.get(k) or ""
        after = v if v is not None else before
        if _norm_space(before) == _norm_space(after):
            continue
        merged[k] = after
        patches.append(
            {
                "field": k,
                "label": _FIELD_LABELS.get(k, k),
                "before": before or "—",
                "after": after or "—",
            }
        )

    if not patches:
        raise ValueError("La correzione non cambia nessun campo del report.")

    return {
        "correzione": correzione,
        "method": method,
        "form": merged,
        "patches": patches,
    }
