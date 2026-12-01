# -*- coding: utf-8 -*-
"""
Step 1 EC — schema normalizzazione (pre-processing, parsing, clinical mapping).

Output: dati strutturati cronologici e mappati. Nessuna prosa SOAP.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from core.soap_pipeline_ec.schema import SOCRATES_KEYS, _clean_clause, _norm, _norm_socrates

TIMELINE_TYPES = frozenset(
    {
        "trauma",
        "intervento",
        "frattura",
        "lesione",
        "patologia",
        "trattamento",
        "referto",
        "farmaco",
        "altro",
    }
)
SPEAKERS = frozenset({"paziente", "terapista", "incerto"})


def empty_step1_normalized() -> Dict[str, Any]:
    return {
        "preprocessing": {
            "turni_paziente_n": 0,
            "turni_terapista_n": 0,
            "rumore_escluso": [],
        },
        "timeline_anamnesi": [],
        "biometria": {"eta": "", "altezza": "", "peso": ""},
        "profilo_sistemico": {
            "farmaci": [],
            "patologie_croniche": [],
            "comorbidita": [],
        },
        "sintomi_attuali": [],
        "percorso_cure": [],
        "reperti_esame_seduta": [],
        "referti_strumentali": [],
        "test_funzionali_seduta": [],
        "ragionamento_terapista": [],
        "indicazioni_terapista": [],
        "strategia_terapeutica": "",
        "fattori_aggravanti": [],
        "fattori_allevianti": [],
    }


def _norm_timeline_item(raw: Any, *, idx: int) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    evento = _clean_clause(raw.get("evento") or raw.get("descrizione") or raw.get("testo") or "")
    if not evento:
        return None
    tipo = str(raw.get("tipo") or "altro").strip().lower()
    if tipo not in TIMELINE_TYPES:
        tipo = "altro"
    lato = _clean_clause(raw.get("lato") or raw.get("lateralita") or "")
    voce = _clean_clause(raw.get("voce_paziente") or raw.get("grezzo") or "")
    term = _clean_clause(
        raw.get("terminologia_clinica") or raw.get("terminologia") or evento
    )
    return {
        "ordine": int(raw.get("ordine") or idx + 1),
        "periodo": _clean_clause(raw.get("periodo") or raw.get("eta_approx") or raw.get("onset") or ""),
        "tipo": tipo,
        "evento": evento,
        "lato": lato,
        "voce_paziente": voce,
        "terminologia_clinica": term,
        "speaker": str(raw.get("speaker") or "paziente").lower()
        if str(raw.get("speaker") or "paziente").lower() in SPEAKERS
        else "paziente",
    }


def _norm_sintomo(raw: Any, *, idx: int) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    dominio = _clean_clause(raw.get("dominio") or raw.get("etichetta") or raw.get("distretto") or "")
    if not dominio:
        dominio = f"Dominio {idx + 1}"
    voce = _clean_clause(raw.get("voce_paziente") or raw.get("grezzo") or "")
    term = _clean_clause(
        raw.get("terminologia_clinica")
        or raw.get("terminologia")
        or raw.get("hpi_clinico")
        or ""
    )
    soc = _norm_socrates(raw.get("socrates") or {})
    hpi = [_clean_clause(x) for x in (raw.get("hpi") or raw.get("clausole") or []) if _clean_clause(x)]
    if not term and not voce and not hpi and not any(soc.values()):
        return None
    lato = _clean_clause(raw.get("lato") or raw.get("lateralita") or "")
    sp = str(raw.get("speaker") or "paziente").lower()
    if sp not in SPEAKERS:
        sp = "paziente"
    return {
        "dominio": dominio,
        "lato": lato,
        "voce_paziente": voce,
        "terminologia_clinica": term,
        "socrates": soc,
        "hpi": hpi,
        "speaker": sp,
    }


def _as_str_list(val: Any) -> List[str]:
    if not val:
        return []
    if isinstance(val, str):
        t = _clean_clause(val)
        return [t] if t else []
    if isinstance(val, list):
        out: List[str] = []
        for x in val:
            t = _clean_clause(x)
            if t and t not in out:
                out.append(t)
        return out
    return []


def normalize_step1_payload(raw: Any) -> Dict[str, Any]:
    """Parse JSON LLM Step1 → schema normalizzato."""
    data = raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
            text = re.sub(r"\s*```$", "", text)
        try:
            data = json.loads(text)
        except Exception:
            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    data = json.loads(text[start:end])
                except Exception:
                    return empty_step1_normalized()
            else:
                return empty_step1_normalized()
    if not isinstance(data, dict):
        return empty_step1_normalized()

    if isinstance(data.get("step1_normalized"), dict):
        data = data["step1_normalized"]
    # Compat: output già in forma S/O/A/P flat → converti dopo
    if "S" in data and "sintomi_attuali" not in data:
        from core.soap_pipeline_ec.adapters import legacy_extract_to_normalized

        return legacy_extract_to_normalized(data)

    out = empty_step1_normalized()
    pre = data.get("preprocessing") if isinstance(data.get("preprocessing"), dict) else {}
    out["preprocessing"] = {
        "turni_paziente_n": int(pre.get("turni_paziente_n") or 0),
        "turni_terapista_n": int(pre.get("turni_terapista_n") or 0),
        "rumore_escluso": _as_str_list(pre.get("rumore_escluso")),
    }

    timeline: List[Dict[str, Any]] = []
    for i, it in enumerate(data.get("timeline_anamnesi") or data.get("timeline") or []):
        n = _norm_timeline_item(it, idx=i)
        if n:
            timeline.append(n)
    timeline.sort(key=lambda x: int(x.get("ordine") or 999))
    out["timeline_anamnesi"] = timeline

    bio = data.get("biometria") if isinstance(data.get("biometria"), dict) else {}
    out["biometria"] = {
        "eta": _clean_clause(bio.get("eta") or bio.get("età") or ""),
        "altezza": _clean_clause(bio.get("altezza") or ""),
        "peso": _clean_clause(bio.get("peso") or ""),
    }

    prof = data.get("profilo_sistemico") if isinstance(data.get("profilo_sistemico"), dict) else {}
    out["profilo_sistemico"] = {
        "farmaci": _as_str_list(prof.get("farmaci") or data.get("farmaci")),
        "patologie_croniche": _as_str_list(prof.get("patologie_croniche") or prof.get("patologie")),
        "comorbidita": _as_str_list(prof.get("comorbidita")),
    }

    sintomi: List[Dict[str, Any]] = []
    for i, it in enumerate(data.get("sintomi_attuali") or data.get("domini") or []):
        n = _norm_sintomo(it, idx=i)
        if n and n.get("speaker") in ("paziente", "incerto"):
            sintomi.append(n)
    out["sintomi_attuali"] = sintomi

    out["percorso_cure"] = _as_str_list(data.get("percorso_cure"))
    out["reperti_esame_seduta"] = _as_str_list(
        data.get("reperti_esame_seduta") or data.get("palpazione")
    )
    out["referti_strumentali"] = _as_str_list(data.get("referti_strumentali"))
    out["test_funzionali_seduta"] = _as_str_list(
        data.get("test_funzionali_seduta") or data.get("funzionale")
    )
    out["ragionamento_terapista"] = _as_str_list(
        data.get("ragionamento_terapista") or data.get("filoni")
    )
    out["indicazioni_terapista"] = _as_str_list(
        data.get("indicazioni_terapista") or data.get("indicazioni")
    )
    out["strategia_terapeutica"] = _clean_clause(
        data.get("strategia_terapeutica") or data.get("razionale_clinico") or ""
    )
    out["fattori_aggravanti"] = _as_str_list(data.get("fattori_aggravanti"))
    out["fattori_allevianti"] = _as_str_list(data.get("fattori_allevianti"))
    return out


def normalized_has_content(n: Dict[str, Any]) -> bool:
    if not isinstance(n, dict):
        return False
    if n.get("sintomi_attuali") or n.get("timeline_anamnesi"):
        return True
    if n.get("reperti_esame_seduta") or n.get("ragionamento_terapista"):
        return True
    if n.get("indicazioni_terapista") or n.get("percorso_cure"):
        return True
    return False
