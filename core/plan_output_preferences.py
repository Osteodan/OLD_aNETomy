# -*- coding: utf-8 -*-
"""
Preferenze di output per la sezione Plan (P).

Modificano solo la presentazione dopo estrazione evidence-gated (Binario A).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.soap_prosa_referto import pulisci_voce_piano

CHIAVE_PREFS = "_plan_output_preferences"

DEFAULT_PLAN_OUTPUT_PREFERENCES: Dict[str, Any] = {
    "register": "tecnico",  # tecnico | plain
    "link_problema": False,
    "use_catalog_aliases": False,
    "granularity": "detailed",  # compact | detailed
}

_VALID_REGISTER = frozenset({"tecnico", "plain"})
_VALID_GRANULARITY = frozenset({"compact", "detailed"})


def resolve_plan_output_preferences(
    source: Optional[Dict[str, Any]] = None,
    *,
    soap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Risolve preferenze da SOAP, plan, profilo operatore o default.

    Chiavi accettate nel blob sorgente:
    ``register``, ``link_problema``, ``use_catalog_aliases``, ``granularity``.
    """
    out = dict(DEFAULT_PLAN_OUTPUT_PREFERENCES)
    candidates: List[Dict[str, Any]] = []
    if isinstance(source, dict):
        candidates.append(source)
        if isinstance(source.get(CHIAVE_PREFS), dict):
            candidates.append(source[CHIAVE_PREFS])
        plan = source.get("plan")
        if isinstance(plan, dict):
            candidates.append(plan)
            if isinstance(plan.get(CHIAVE_PREFS), dict):
                candidates.append(plan[CHIAVE_PREFS])
    if isinstance(soap, dict):
        candidates.append(soap)
        if isinstance(soap.get(CHIAVE_PREFS), dict):
            candidates.append(soap[CHIAVE_PREFS])
        prof = soap.get("_profilo_output_plan")
        if isinstance(prof, dict):
            candidates.append(prof)

    for blob in candidates:
        for key in DEFAULT_PLAN_OUTPUT_PREFERENCES:
            if key not in blob:
                continue
            val = blob[key]
            if key == "register" and str(val).lower() in _VALID_REGISTER:
                out["register"] = str(val).lower()
            elif key == "granularity" and str(val).lower() in _VALID_GRANULARITY:
                out["granularity"] = str(val).lower()
            elif key == "link_problema":
                out["link_problema"] = bool(val)
            elif key == "use_catalog_aliases":
                out["use_catalog_aliases"] = bool(val)
    return out


def set_plan_output_preferences(
    target: Dict[str, Any],
    prefs: Dict[str, Any],
) -> Dict[str, Any]:
    """Salva preferenze su SOAP o plan (persistibili con analisi)."""
    if not isinstance(target, dict):
        return target
    merged = resolve_plan_output_preferences(prefs)
    target[CHIAVE_PREFS] = merged
    return target


_RX_EMS_PAREN = re.compile(r"(?i)\s*\(\s*EMS\s*\)")
_RX_MEZIERES = re.compile(r"(?i)lavoro\s+m[eé]zi[eè]res\s*/?\s*")
_RX_INDICAZIONE = re.compile(r"(?i)^indicazione\s+a\s+")


def _plainifica_voce(testo: str) -> str:
    t = pulisci_voce_piano(testo)
    if not t:
        return ""
    t = _RX_EMS_PAREN.sub("", t)
    t = _RX_MEZIERES.sub("", t)
    t = _RX_INDICAZIONE.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    if t and not t.endswith("."):
        t += "."
    return t


def _alias_catalogo_voce(testo: str) -> str:
    t = str(testo or "").strip()
    if not t:
        return ""
    try:
        from core.prescrizione_fisioterapica import mappa_terapie_da_testo

        found = mappa_terapie_da_testo(
            t, escludi_pregresso=False, solo_con_cue_prescrizione=False
        )
        if found:
            return found[0] + ("." if not found[0].endswith(".") else "")
    except Exception:
        pass
    return t


def _compatta_voce(testo: str) -> str:
    t = str(testo or "").strip()
    if not t or len(t) <= 72:
        return pulisci_voce_piano(t)
    try:
        from core.plan_interventi_richness import _compattate_manovre_da_frase

        comp = _compattate_manovre_da_frase(t)
        if comp:
            return comp[0]
    except Exception:
        pass
    # Accorcia frasi lunghe mantenendo verbo iniziale
    t = re.sub(r"(?i)\s+(?:in\s+seduta|indicato\s+in\s+seduta)\.?\s*$", ".", t).strip()
    if len(t) > 100 and ";" in t:
        t = t.split(";", 1)[0].strip()
    return pulisci_voce_piano(t)


def _formatta_voce(testo: str, prefs: Dict[str, Any]) -> str:
    t = pulisci_voce_piano(testo)
    if not t:
        return ""
    if prefs.get("use_catalog_aliases"):
        aliased = _alias_catalogo_voce(t)
        if aliased:
            t = aliased
    if prefs.get("register") == "plain":
        t = _plainifica_voce(t)
    if prefs.get("granularity") == "compact":
        t = _compatta_voce(t)
    return t


def _formatta_lista(voci: List[str], prefs: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for v in voci or []:
        fmt = _formatta_voce(str(v), prefs)
        if not fmt:
            continue
        k = re.sub(r"\s+", " ", fmt.lower())[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(fmt)
    return out


def applica_preferenze_output_plan(
    plan: Dict[str, Any],
    *,
    soap: Optional[Dict[str, Any]] = None,
    prefs: Optional[Dict[str, Any]] = None,
    trascrizione: str = "",
) -> Dict[str, Any]:
    """
    Post-process formattazione P (non aggiunge contenuti).
    """
    if not isinstance(plan, dict):
        return {}
    resolved = resolve_plan_output_preferences(prefs or plan, soap=soap)
    plan[CHIAVE_PREFS] = resolved

    for key in (
        "interventi_in_seduta",
        "raccomandazioni_immediate",
        "esercizi_autocura",
        "esami_da_prescrivere",
        "esami_consigliati",
        "monitoraggio_followup",
    ):
        raw = plan.get(key)
        if isinstance(raw, list) and raw:
            plan[key] = _formatta_lista(raw, resolved)

    mon = plan.get("monitoraggio")
    if isinstance(mon, str) and mon.strip() and mon.strip() != "da definire con il terapista":
        parts = [p.strip() for p in re.split(r"\s·\s|;", mon) if p.strip()]
        fmt = _formatta_lista(parts, resolved)
        if fmt:
            plan["monitoraggio"] = " · ".join(fmt)
            if not plan.get("monitoraggio_followup"):
                plan["monitoraggio_followup"] = fmt

    ter = plan.get("terapie_prescritte")
    if isinstance(ter, list) and ter and resolved.get("use_catalog_aliases"):
        try:
            from core.prescrizione_fisioterapica import (
                normalizza_voci_prescrizione,
                serializza_voci_prescrizione,
            )

            voci = normalizza_voci_prescrizione(ter)
            for v in voci:
                nome = str(v.get("nome") or "")
                mapped = _alias_catalogo_voce(nome)
                if mapped:
                    v["nome"] = mapped.rstrip(".")
            plan["terapie_prescritte"] = serializza_voci_prescrizione(voci)
        except Exception:
            pass

    if resolved.get("link_problema") and isinstance(soap, dict):
        try:
            from core.plan_interventi_problema import allinea_interventi_in_seduta_a_problemi

            allinea_interventi_in_seduta_a_problemi(
                soap, trascrizione=trascrizione or str(soap.get("_trascrizione_riferimento") or "")
            )
        except Exception:
            pass

    plan["_plan_output_formatted"] = True
    return plan
