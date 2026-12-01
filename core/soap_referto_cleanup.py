# -*- coding: utf-8 -*-
"""Pulizia post-compilazione referto SOAP (rinumerazione problema_n)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Union


def renumera_problema_n_da_uno(
    soap: Optional[Dict[str, Any]],
    codici: Optional[List[Any]] = None,
) -> None:
    """
    Rinumera ``assessment.problemi_clinici[].problema_n`` da 1..N in ordine
    e allinea ``problema_n`` sui codici se presente una mappa coerente.
    """
    if not isinstance(soap, dict):
        return
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return
    problemi = ass.get("problemi_clinici")
    if not isinstance(problemi, list) or not problemi:
        return

    old_to_new: Dict[Union[int, str], int] = {}
    new_list: List[Dict[str, Any]] = []
    next_n = 1
    for p in problemi:
        if not isinstance(p, dict):
            continue
        p2 = dict(p)
        old = p2.get("problema_n")
        p2["problema_n"] = next_n
        if old is not None and str(old).strip() != "":
            try:
                old_to_new[int(old)] = next_n
            except (TypeError, ValueError):
                old_to_new[str(old)] = next_n
            old_to_new[str(old)] = next_n
        new_list.append(p2)
        next_n += 1
    ass["problemi_clinici"] = new_list
    soap["assessment"] = ass

    if not isinstance(codici, list) or not old_to_new:
        return
    for c in codici:
        if not isinstance(c, dict):
            continue
        pn = c.get("problema_n")
        if pn is None or str(pn).strip() == "":
            continue
        mapped = None
        try:
            mapped = old_to_new.get(int(pn))
        except (TypeError, ValueError):
            mapped = None
        if mapped is None:
            mapped = old_to_new.get(str(pn))
        if mapped is not None:
            c["problema_n"] = mapped
