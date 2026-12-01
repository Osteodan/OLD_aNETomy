# -*- coding: utf-8 -*-
"""
Riporto automatico di voci **baseline** (chip «Baseline cronica») dallo storico
quando l’analisi corrente le omette: protesi d’anca, stati post-chirurgici, ecc.
non devono «sparire» solo perché il modello non le ha riscritte in seduta.

Disattivabile con ``ANETOMY_BASELINE_CARRY_FORWARD=0``.
"""
from __future__ import annotations

import json
import os
from copy import deepcopy
from typing import Any, Callable, Dict, List, Optional, Set

from core.codici_ambito_clinico import (
    AMBITO_COSTANTE,
    normalizza_baseline_cronica_soap_e_codici,
    partiziona_codici_soap,
)
from core.codici_classificazione_filtro import is_legacy_mappa_rete_row


def _parse_soap(blob: Any) -> dict:
    if isinstance(blob, dict):
        return blob
    if isinstance(blob, str) and blob.strip():
        try:
            o = json.loads(blob)
            return o if isinstance(o, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _parse_codici(blob: Any) -> List[dict]:
    if isinstance(blob, list):
        return [x for x in blob if isinstance(x, dict)]
    if isinstance(blob, str) and blob.strip():
        try:
            c = json.loads(blob)
            return [x for x in c if isinstance(x, dict)] if isinstance(c, list) else []
        except json.JSONDecodeError:
            return []
    return []


def stems_presenti_in_lista(
    codici: List[dict], stem_fn: Callable[[dict], Optional[str]]
) -> Set[str]:
    out: Set[str] = set()
    for c in codici:
        if not isinstance(c, dict):
            continue
        st = stem_fn(c)
        if st:
            out.add(st)
    return out


def _problemi_pregresso_pn(soap: dict) -> Set[Any]:
    ass = _parse_soap(soap).get("assessment")
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except json.JSONDecodeError:
            ass = {}
    if not isinstance(ass, dict):
        return set()
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return set()
    out: Set[Any] = set()
    for p in pc:
        if not isinstance(p, dict):
            continue
        if str(p.get("tipo") or "").strip().lower() != "pregresso":
            continue
        n = p.get("problema_n")
        if n is not None:
            out.add(n)
    return out


def estrai_templates_baseline_da_storico(
    analisi_rows: List[dict],
    stem_fn: Callable[[dict], Optional[str]],
    max_templates: int = 48,
) -> Dict[str, dict]:
    """
    Per ogni stem di ambito **costante** (baseline), tiene la copia più **recente**
    tra le analisi in ``analisi_rows`` (ordinate dalla più recente alla più vecchia).
    """
    templates: Dict[str, dict] = {}
    for row in analisi_rows:
        if not isinstance(row, dict):
            continue
        soap = _parse_soap(row.get("analisi_soap"))
        codici = _parse_codici(row.get("codici_icd"))
        if not codici:
            continue
        ass = soap.get("assessment")
        if isinstance(ass, str):
            try:
                ass = json.loads(ass)
            except json.JSONDecodeError:
                ass = {}
        if not isinstance(ass, dict):
            continue
        pc = ass.get("problemi_clinici")
        if not isinstance(pc, list) or not pc:
            continue
        pc_eff = deepcopy(pc)
        soap_only = [c for c in codici if isinstance(c, dict) and not is_legacy_mappa_rete_row(c)]
        try:
            normalizza_baseline_cronica_soap_e_codici(
                {"assessment": {"problemi_clinici": pc_eff}}, soap_only
            )
        except Exception:
            pass
        part = partiziona_codici_soap(soap_only, pc_eff)
        for c in part.get(AMBITO_COSTANTE) or []:
            if not isinstance(c, dict):
                continue
            if str(c.get("stato_clinico_voce") or "").strip().lower() == "risolto":
                continue
            st = stem_fn(c)
            if not st or st in templates:
                continue
            cc = deepcopy(c)
            cc.pop("correzione_problema_n_auto", None)
            templates[st] = cc
            if len(templates) >= max_templates:
                return templates
    return templates


def merge_baseline_mancanti(
    soap_corrente: dict,
    codici_correnti: List[dict],
    templates: Dict[str, dict],
    stem_fn: Callable[[dict], Optional[str]],
) -> List[dict]:
    """
    Aggiunge i template baseline il cui stem non compare già nell’elenco corrente.

    Se elimini una voce **baseline** ma in SOAP resta un problema `pregresso` coerente,
    al prossimo salvataggio la voce può **tornare**: è voluto (carry-forward).
    Per disattivare: variabile d’ambiente ``ANETOMY_BASELINE_CARRY_FORWARD=0``.
    """
    if not isinstance(codici_correnti, list):
        return codici_correnti
    if not templates:
        return codici_correnti
    presenti = stems_presenti_in_lista(codici_correnti, stem_fn)
    pn_ok = _problemi_pregresso_pn(soap_corrente if isinstance(soap_corrente, dict) else {})
    out = list(codici_correnti)
    for st, tpl in templates.items():
        if st in presenti:
            continue
        cc = deepcopy(tpl)
        cc["riporto_baseline_storico"] = True
        cc["nota_riporto_baseline"] = (
            "Baseline reintrodotta dallo storico: in questa seduta l’analisi non aveva ripetuto la voce "
            "(protesi / stato cronico verificabile in sedute precedenti)."
        )
        pn = cc.get("problema_n")
        if pn is not None and pn not in pn_ok:
            if pn_ok:
                try:
                    cc["problema_n"] = min(int(x) for x in pn_ok)
                except (TypeError, ValueError):
                    cc["problema_n"] = next(iter(pn_ok))
            else:
                cc["problema_n"] = None
        out.append(cc)
    return out


def carry_forward_abilitato() -> bool:
    v = os.getenv("ANETOMY_BASELINE_CARRY_FORWARD", "1").strip().lower()
    return v not in ("0", "false", "no", "off")
