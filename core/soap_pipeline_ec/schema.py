# -*- coding: utf-8 -*-
"""Schema extract S/O/A/P + SOCRATES (fatti, non prosa referto)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

SOCRATES_KEYS = (
    "site",
    "onset",
    "character",
    "radiation",
    "associations",
    "timing",
    "exacerbating_relieving",
    "severity",
)

_META_RX = re.compile(
    r"(?i)\b(se\s+riferit[oa]|se\s+dett[oa]|se\s+attestat[oa]|se\s+presente)\b"
)


def _norm(s: Any) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    return t


def _clean_clause(s: Any) -> str:
    t = _norm(s)
    if not t:
        return ""
    if _META_RX.search(t):
        return ""
    return t


def _as_list(val: Any) -> List[str]:
    if val is None:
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


def _norm_socrates(raw: Any) -> Dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out: Dict[str, str] = {}
    for k in SOCRATES_KEYS:
        v = _clean_clause(src.get(k) or "")
        out[k] = v
    return out


def _norm_dominio(raw: Any, *, idx: int = 0) -> Optional[Dict[str, Any]]:
    if isinstance(raw, str):
        t = _clean_clause(raw)
        if not t:
            return None
        return {
            "etichetta": f"Dominio {idx + 1}",
            "lato": "",
            "socrates": {k: "" for k in SOCRATES_KEYS},
            "hpi": [t],
        }
    if not isinstance(raw, dict):
        return None
    etichetta = _clean_clause(raw.get("etichetta") or raw.get("label") or raw.get("distretto") or "")
    if not etichetta:
        etichetta = f"Dominio {idx + 1}"
    lato = _clean_clause(raw.get("lato") or raw.get("lateralita") or "").lower()
    if lato in ("dx", "destra", "right"):
        lato = "destra"
    elif lato in ("sx", "sinistra", "left"):
        lato = "sinistra"
    elif lato not in ("destra", "sinistra", "bilaterale"):
        lato = ""
    soc = _norm_socrates(raw.get("socrates") or raw.get("hpi_socrates") or {})
    hpi = _as_list(raw.get("hpi") or raw.get("note") or raw.get("clausole"))
    # Se hpi vuoto, costruisci da SOCRATES valorizzati
    if not hpi:
        bits = [soc[k] for k in SOCRATES_KEYS if soc.get(k)]
        if bits:
            hpi = [". ".join(bits)]
    if not hpi and not any(soc.values()):
        return None
    return {
        "etichetta": etichetta,
        "lato": lato,
        "socrates": soc,
        "hpi": hpi,
    }


def _norm_fattori(raw: Any) -> List[Dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, str]] = []
    for it in raw:
        if isinstance(it, str):
            t = _clean_clause(it)
            if t:
                out.append({"dominio": "", "testo": t})
            continue
        if not isinstance(it, dict):
            continue
        testo = _clean_clause(it.get("testo") or it.get("label") or it.get("fattore") or "")
        if not testo:
            continue
        out.append(
            {
                "dominio": _clean_clause(it.get("dominio") or it.get("distretto") or ""),
                "testo": testo,
            }
        )
    return out


def empty_extract() -> Dict[str, Any]:
    return {
        "S": {
            "motivo": "",
            "domini": [],
            "percorso_cure": [],
            "apr": [],
            "farmaci": [],
            "fattori_aggravanti": [],
            "fattori_allevianti": [],
        },
        "O": {"palpazione": [], "funzionale": []},
        "A": {"filoni": [], "incertezze": []},
        "P": {
            "in_seduta": [],
            "autocura": [],
            "followup": [],
            "farmaci_post": [],
        },
    }


def normalize_extract_payload(raw: Any) -> Dict[str, Any]:
    """Normalizza JSON LLM → extract canonico."""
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
                    return empty_extract()
            else:
                return empty_extract()
    if not isinstance(data, dict):
        return empty_extract()

    # Accetta anche wrapper {"extract": {...}} / chiavi lowercase
    if "S" not in data and "s" in data:
        data = {
            "S": data.get("s") or data.get("subjective"),
            "O": data.get("o") or data.get("objective"),
            "A": data.get("a") or data.get("assessment"),
            "P": data.get("p") or data.get("plan"),
        }
    if isinstance(data.get("extract"), dict):
        data = data["extract"]

    s_in = data.get("S") if isinstance(data.get("S"), dict) else {}
    o_in = data.get("O") if isinstance(data.get("O"), dict) else {}
    a_in = data.get("A") if isinstance(data.get("A"), dict) else {}
    p_in = data.get("P") if isinstance(data.get("P"), dict) else {}

    domini: List[Dict[str, Any]] = []
    for i, d in enumerate(s_in.get("domini") or s_in.get("domains") or []):
        nd = _norm_dominio(d, idx=i)
        if nd:
            domini.append(nd)

    out = empty_extract()
    out["S"] = {
        "motivo": _clean_clause(s_in.get("motivo") or s_in.get("motivo_consulto") or ""),
        "domini": domini,
        "percorso_cure": _as_list(s_in.get("percorso_cure") or s_in.get("path_of_care")),
        "apr": _as_list(s_in.get("apr") or s_in.get("anamnesi") or s_in.get("storia_clinica")),
        "farmaci": _as_list(s_in.get("farmaci")),
        "fattori_aggravanti": _norm_fattori(s_in.get("fattori_aggravanti")),
        "fattori_allevianti": _norm_fattori(s_in.get("fattori_allevianti")),
    }
    out["O"] = {
        "palpazione": _as_list(o_in.get("palpazione") or o_in.get("osservazioni_esame")),
        "funzionale": _as_list(o_in.get("funzionale") or o_in.get("limitazioni_funzionali")),
    }
    out["A"] = {
        "filoni": _as_list(a_in.get("filoni") or a_in.get("ipotesi") or a_in.get("ipotesi_diagnostiche")),
        "incertezze": _as_list(a_in.get("incertezze")),
    }
    out["P"] = {
        "in_seduta": _as_list(p_in.get("in_seduta") or p_in.get("interventi_in_seduta")),
        "autocura": _as_list(p_in.get("autocura") or p_in.get("esercizi_autocura")),
        "followup": _as_list(p_in.get("followup") or p_in.get("monitoraggio")),
        "farmaci_post": _as_list(p_in.get("farmaci_post")),
    }
    return out


def extract_has_clinical_content(extract: Dict[str, Any]) -> bool:
    if not isinstance(extract, dict):
        return False
    s = extract.get("S") or {}
    if _norm(s.get("motivo")):
        return True
    if s.get("domini") or s.get("apr") or s.get("percorso_cure"):
        return True
    o = extract.get("O") or {}
    if o.get("palpazione") or o.get("funzionale"):
        return True
    a = extract.get("A") or {}
    if a.get("filoni"):
        return True
    p = extract.get("P") or {}
    if p.get("in_seduta") or p.get("autocura") or p.get("followup"):
        return True
    return False
