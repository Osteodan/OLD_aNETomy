# -*- coding: utf-8 -*-
"""
Compilazione assistita (Gemini) dei campi ``plan.cartella_ofi``
per la Cartella SHAPE (sintesi SportHealth × aNETomy × OFI).

Ruolo LLM: ETL cognitivo — estrae e riformula dal colloquio/SOAP;
non inventa diagnosi, terapie o dati anagrafici assenti.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core.pdf_prescrizione import CARTELLA_OFI_KEYS, cartella_ofi_from_plan

logger = logging.getLogger(__name__)

# Set unico — niente campi duplicati (anamnesi/patologie fuse in contesto_clinico, ecc.)
_KEYS_LLM = (
    "diagnosi_valutazione",
    "contesto_clinico",
    "medico_referente",
    "obiettivi",
    "indicazioni_strategie",
    "test_movimento",
    "esami_consigliati",
    "arto_note",
    "arto_dx",
    "arto_sx",
)


def _as_dict(blob: Any) -> Dict[str, Any]:
    if isinstance(blob, dict):
        return blob
    if isinstance(blob, str) and blob.strip():
        try:
            d = json.loads(blob)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


def _soap_compact(soap: Dict[str, Any]) -> str:
    sub = _as_dict(soap.get("subjective"))
    obj = _as_dict(soap.get("objective") or soap.get("obiettivo"))
    ass = _as_dict(soap.get("assessment"))
    plan = _as_dict(soap.get("plan"))
    bits: List[str] = []
    for label, val in (
        ("S sintomi", sub.get("descrizione_sintomi") or sub.get("storia_clinica")),
        ("O limitazioni", obj.get("limitazioni_funzionali")),
        ("O osservazioni", obj.get("osservazioni_esame")),
        ("A problemi", ass.get("problemi_clinici")),
        ("A ipotesi", ass.get("ipotesi_diagnostiche")),
        ("P interventi", plan.get("interventi_in_seduta")),
        ("P terapie", plan.get("terapie_prescritte")),
        ("P indicazioni", plan.get("indicazioni_terapista") or plan.get("note_prescrizione")),
    ):
        if val in (None, "", [], {}):
            continue
        if isinstance(val, (list, dict)):
            try:
                s = json.dumps(val, ensure_ascii=False)[:2500]
            except Exception:
                s = str(val)[:2500]
        else:
            s = str(val).strip()[:2500]
        bits.append(f"{label}: {s}")
    return "\n".join(bits) if bits else "(SOAP non strutturata)"


def build_prompt_cartella_ofi(
    *,
    trascrizione: str,
    soap: Optional[Dict[str, Any]] = None,
    codici_icd: Optional[List[Any]] = None,
) -> str:
    soap = soap if isinstance(soap, dict) else {}
    codici_lines: List[str] = []
    for c in codici_icd or []:
        if isinstance(c, dict):
            code = str(c.get("codice") or c.get("code") or "").strip()
            title = str(c.get("titolo") or c.get("descrizione") or "").strip()
            if code or title:
                codici_lines.append(f"{code} — {title}".strip(" —"))
        elif str(c).strip():
            codici_lines.append(str(c).strip())
    keys_json = ", ".join(f'"{k}"' for k in _KEYS_LLM)
    tx = (trascrizione or "").strip()
    if len(tx) > 14000:
        tx = tx[:14000] + "\n…[troncato]"
    return f"""Sei un assistente clinico che compila la **Cartella SHAPE**
(sintesi unica: scheda SportHealth + standard aNETomy + completezza OFI, senza doppioni).
Operi come **ETL cognitivo**: riformuli in italiano professionale e conciso ciò che è **esplicitamente**
nel colloquio / SOAP. **Non inventare**. Se assente → "".

Campi (set unico):
- diagnosi_valutazione: diagnosi / valutazione funzionale (NO ripetere l'anamnesi qui)
- contesto_clinico: anamnesi + patologie associate + quadro rilevante (UN solo testo; no doppioni con diagnosi)
- medico_referente: solo se citato
- obiettivi: obiettivi del programma (brevi, realistici)
- indicazioni_strategie: precauzioni / strategie (oltre gli interventi già in Piano P; non ripetere l'elenco terapie)
- test_movimento: CSV tra Bioval, Gait analysis, Run analysis, Squat analysis, Test di salto, Valutazione del ROM
- esami_consigliati: CSV tra RX, Ecografia, Risonanza Magnetica, Tac, Esami del sangue, Elettromiografia
- arto_note: sede breve
- arto_dx / arto_sx: "1" se coinvolto, altrimenti ""

NON compilare diario né valutazione_finale (follow-up nel tempo).

**Codici:**
{chr(10).join(codici_lines) if codici_lines else "(nessuno)"}

**SOAP:**
{_soap_compact(soap)}

**Colloquio:**
---
{tx or "(assente)"}
---

Rispondi **solo** JSON valido, chiavi:
{{ {keys_json} }}
"""


def parse_cartella_ofi_llm_response(raw: str) -> Dict[str, str]:
    txt = (raw or "").strip()
    txt = re.sub(r"^```json\s*", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"^```\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt)
    start = txt.find("{")
    end = txt.rfind("}") + 1
    if start < 0 or end <= start:
        return {}
    try:
        data = json.loads(txt[start:end])
    except json.JSONDecodeError:
        try:
            from core.json_llm_parse import parse_json_llm_response

            data, _ = parse_json_llm_response(txt[start:end])
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}
    out: Dict[str, str] = {}
    allowed = set(CARTELLA_OFI_KEYS) | set(_KEYS_LLM)
    for k in allowed:
        if k not in data:
            continue
        if k in ("diario", "valutazione_finale"):
            continue
        v = data.get(k)
        if v is None:
            continue
        s = str(v).strip()
        if s and s.lower() not in ("null", "none", "n/a", "na", "-"):
            out[k] = s
    return out


def merge_cartella_ofi(
    plan: Optional[Dict[str, Any]],
    generated: Dict[str, str],
    *,
    overwrite: bool = True,
) -> Dict[str, Any]:
    base = dict(plan) if isinstance(plan, dict) else {}
    cur = cartella_ofi_from_plan(base)
    for k, v in (generated or {}).items():
        if k not in CARTELLA_OFI_KEYS:
            continue
        if not overwrite and (cur.get(k) or "").strip():
            continue
        if str(v).strip():
            cur[k] = str(v).strip()
    # compat legacy mirror (una sola direzione, senza creare doppioni in UI)
    if cur.get("diagnosi_valutazione") and not cur.get("diagnosi_medica"):
        cur["diagnosi_medica"] = cur["diagnosi_valutazione"]
    if cur.get("contesto_clinico"):
        if not cur.get("patologie_associate"):
            cur["patologie_associate"] = cur["contesto_clinico"]
        if not cur.get("anamnesi"):
            cur["anamnesi"] = cur["contesto_clinico"]
    if cur.get("medico_referente") and not cur.get("mmg_riferimento"):
        cur["mmg_riferimento"] = cur["medico_referente"]
    if cur.get("indicazioni_strategie") and not cur.get("esiti_strategie"):
        cur["esiti_strategie"] = cur["indicazioni_strategie"]
    cleaned = {k: v for k, v in cur.items() if (v or "").strip()}
    base["cartella_ofi"] = cleaned or None
    return base


def compila_cartella_ofi_con_gemini(
    *,
    api_key: str,
    trascrizione: str,
    soap: Optional[Dict[str, Any]] = None,
    codici_icd: Optional[List[Any]] = None,
    modello: str = "gemini-2.5-flash-lite",
) -> Tuple[Dict[str, str], Optional[str]]:
    if not (api_key or "").strip():
        return {}, "API key Gemini assente"
    prompt = build_prompt_cartella_ofi(
        trascrizione=trascrizione or "",
        soap=soap,
        codici_icd=codici_icd,
    )
    try:
        import google.generativeai as genai

        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(modello)
        resp = model.generate_content(prompt)
        raw = getattr(resp, "text", None) or ""
        if not raw and getattr(resp, "candidates", None):
            try:
                raw = resp.candidates[0].content.parts[0].text
            except Exception:
                raw = ""
        parsed = parse_cartella_ofi_llm_response(raw)
        if not parsed:
            return {}, "Risposta modello non interpretabile"
        return parsed, None
    except Exception as e:
        logger.exception("compila_cartella_ofi_con_gemini")
        return {}, str(e)
