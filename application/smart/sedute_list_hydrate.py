# -*- coding: utf-8 -*-
"""Hydrate Smart Sedute list panels — selected seduta only (no N× eager SOAP)."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional


def attach_sedute_list_panels(
    events: List[Mapping[str, Any]],
    *,
    paziente_id: Optional[str],
    selected_colloquio_id: Optional[int],
    analisi_by: Optional[Mapping[int, Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Attach quadro / quick_metrics / panel_nav only for the opened seduta.

    Strip + chart use light timeline events; full SOAP cards are O(1) on
    ``?seduta=`` (or none). Avoids N× get_seduta + N× quadro HTML on every
    path navigation.
    """
    from application.smart.codes_trajectory import build_andamento_card_metrics
    from application.smart.percorso_timeline import build_seduta_neighbors
    from application.smart.quadro_operativo import build_quadro_operativo
    from application.smart.soap_report_edit import extract_smart_quick_metrics

    pid = (paziente_id or "").strip() or None
    want = selected_colloquio_id
    by = dict(analisi_by or {})
    out: List[Dict[str, Any]] = []

    for ev in events or []:
        item = dict(ev)
        try:
            cid_i = int(item.get("colloquio_id"))
        except (TypeError, ValueError):
            cid_i = None
        item["seduta_pub"] = {
            "paziente_id": pid or item.get("paziente_id"),
            "colloquio_id": cid_i if cid_i is not None else item.get("colloquio_id"),
        }
        item["quadro"] = None
        item["quick_metrics"] = None
        item["panel_nav"] = None

        if cid_i is None or want is None or cid_i != want:
            out.append(item)
            continue

        an = by.get(cid_i) or {}
        soap = an.get("analisi_soap") if isinstance(an, Mapping) else None
        codici = an.get("codici_icd") if isinstance(an, Mapping) else None
        if not isinstance(soap, dict):
            soap = {}
        item["quadro"] = build_quadro_operativo(
            soap,
            profilo=item.get("profilo"),
            data_colloquio=item.get("data"),
        )
        try:
            qm_ev = extract_smart_quick_metrics(soap, codici_icd=codici)
            codes_edit = None
            codes_edit = soap.get("classificazione_icd")
            if not isinstance(codes_edit, list) or not codes_edit:
                ass = soap.get("assessment")
                if isinstance(ass, dict):
                    codes_edit = ass.get("codici")
            if not isinstance(codes_edit, list) or not codes_edit:
                codes_edit = codici
            item["quick_metrics"] = build_andamento_card_metrics(
                list(events),
                by,
                colloquio_id=cid_i,
                quick_metrics=qm_ev,
                codes_for_edit=codes_edit if isinstance(codes_edit, list) else None,
            )
            try:
                from application.smart.codes_grid_edit import (
                    codici_a_righe_smart_edit,
                    resolve_codes_for_smart,
                )

                _gs = resolve_codes_for_smart(soap, codes_fallback=codici)
                item["quick_metrics"]["grid_rows"] = codici_a_righe_smart_edit(_gs)
                item["quick_metrics"]["grid_count"] = len(
                    item["quick_metrics"]["grid_rows"]
                )
            except Exception:
                item["quick_metrics"].setdefault("grid_rows", [])
                item["quick_metrics"].setdefault("grid_count", 0)
        except Exception:
            item["quick_metrics"] = None

        try:
            # Full navigation between cards (only one panel is hydrated).
            nav = build_seduta_neighbors(
                list(events), current_colloquio_id=cid_i, inpage=False
            )
            if isinstance(nav, dict) and pid:
                for key in ("prev", "next", "current"):
                    node = nav.get(key)
                    if isinstance(node, dict) and node.get("colloquio_id"):
                        node["href"] = (
                            f"/smart/sedute?paziente_id={pid}"
                            f"&seduta={int(node['colloquio_id'])}"
                        )
            item["panel_nav"] = nav
        except Exception:
            item["panel_nav"] = None
        item["_hydrated"] = True
        out.append(item)
    return out


def paziente_ui_label(paziente: Optional[Mapping[str, Any]]) -> str:
    """Chrome breadcrumb label: patient code only — never cognome/nome in chiaro."""
    if not paziente:
        return "Paziente"
    pid = str(paziente.get("id") or paziente.get("codice_paziente") or "").strip()
    if pid:
        return pid
    return "Paziente"
