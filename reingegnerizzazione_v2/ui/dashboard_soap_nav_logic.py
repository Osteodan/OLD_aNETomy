# -*- coding: utf-8 -*-
"""Navigazione SOAP sulla hub dashboard (prima → ultima seduta)."""

from __future__ import annotations

from typing import Any

from reingegnerizzazione_v2.ui.date_formatting import ymd_or_none, ymd_to_ddmmyyyy


def analisi_ha_soap(analisi: Any) -> bool:
    """True se la riga analisi porta un payload SOAP (anche vuoto strutturato)."""
    if not isinstance(analisi, dict) or not analisi.get("id"):
        return False
    soap = analisi.get("analisi_soap")
    if soap is None:
        soap = analisi.get("soap_analysis")
    if soap is None:
        return False
    if isinstance(soap, dict):
        return True
    if isinstance(soap, str):
        return bool(soap.strip())
    return False


def _sort_key_seduta(analisi: dict) -> tuple:
    """Chiave ASC: data seduta → data analisi → id."""
    dc = ymd_or_none(analisi.get("data_colloquio")) or ""
    da = ymd_or_none(analisi.get("data_analisi")) or ""
    try:
        aid = int(analisi.get("id") or 0)
    except (TypeError, ValueError):
        aid = 0
    return (dc or "9999-99-99", da or "9999-99-99", aid)


def _is_newer(a: dict, b: dict) -> bool:
    """True se ``a`` è più recente di ``b`` (re-analisi stessa seduta)."""
    return _sort_key_seduta(a) > _sort_key_seduta(b)


def build_soap_nav_elenco(analisi_list: list | None) -> list[dict]:
    """
    Elenco SOAP navigabili: una voce per seduta (colloquio), ordine cronologico ASC.

    Se lo stesso ``colloquio_id`` ha più analisi, resta l'ultima (data_analisi/id).
    Analisi senza colloquio restano voci distinte.
    """
    by_colloquio: dict[Any, dict] = {}
    senza_colloquio: list[dict] = []

    for raw in analisi_list or []:
        if not analisi_ha_soap(raw):
            continue
        analisi = dict(raw)
        cid = analisi.get("colloquio_id")
        if cid is None or cid == "":
            senza_colloquio.append(analisi)
            continue
        prev = by_colloquio.get(cid)
        if prev is None or _is_newer(analisi, prev):
            by_colloquio[cid] = analisi

    candidates = list(by_colloquio.values()) + senza_colloquio
    candidates.sort(key=_sort_key_seduta)

    out: list[dict] = []
    n = len(candidates)
    for i, a in enumerate(candidates):
        data_raw = a.get("data_colloquio") or a.get("data_analisi")
        data_display = ymd_to_ddmmyyyy(data_raw, default="N/D")
        out.append(
            {
                "analisi_id": a.get("id"),
                "colloquio_id": a.get("colloquio_id"),
                "index": i,  # 0-based
                "ordinal": i + 1,
                "total": n,
                "data_raw": ymd_or_none(data_raw),
                "data_display": data_display,
                "label": format_soap_nav_label(i + 1, n, data_display),
            }
        )
    return out


def format_soap_nav_label(
    ordinal: int,
    total: int,
    data_display: str | None,
    *,
    kind: str = "SOAP",
) -> str:
    """Etichetta compatta: «SOAP 2/5 · 06/10/2026» o «Seduta 2/5 · …»."""
    prefix = (kind or "SOAP").strip() or "SOAP"
    base = f"{prefix} {int(ordinal)}/{int(total)}"
    dd = (data_display or "").strip()
    if dd and dd not in ("N/D", "—", "-"):
        return f"{base} · {dd}"
    return base


def resolve_soap_nav_index(elenco: list[dict], analisi_id: Any) -> int:
    """Indice 0-based in elenco; default ultima (più recente) se id assente/sconosciuto."""
    if not elenco:
        return 0
    if analisi_id is None or analisi_id == "":
        return len(elenco) - 1
    try:
        want = int(analisi_id)
    except (TypeError, ValueError):
        want = analisi_id
    for i, row in enumerate(elenco):
        rid = row.get("analisi_id")
        try:
            if int(rid) == int(want):
                return i
        except (TypeError, ValueError):
            if rid == want:
                return i
    return len(elenco) - 1


def soap_nav_prev_next(
    elenco: list[dict], index: int
) -> tuple[Any | None, Any | None]:
    """Restituisce (prev_analisi_id, next_analisi_id); None ai bordi."""
    if not elenco:
        return None, None
    idx = max(0, min(int(index), len(elenco) - 1))
    prev_id = elenco[idx - 1]["analisi_id"] if idx > 0 else None
    next_id = elenco[idx + 1]["analisi_id"] if idx < len(elenco) - 1 else None
    return prev_id, next_id


def hub_soap_session_key(paziente_id: Any) -> str:
    return f"hub_soap_analisi_id_{paziente_id}"


def _ids_match(a: Any, b: Any) -> bool:
    try:
        return int(a) == int(b)
    except (TypeError, ValueError):
        return a == b and a is not None


def pick_analisi_for_nav(analisi_list: list | None, analisi_id: Any) -> dict | None:
    """Analisi completa allineata al nav (una per seduta); default ultima."""
    elenco = build_soap_nav_elenco(analisi_list)
    if not elenco:
        return None
    idx = resolve_soap_nav_index(elenco, analisi_id)
    want = elenco[idx].get("analisi_id")
    for raw in analisi_list or []:
        if isinstance(raw, dict) and _ids_match(raw.get("id"), want):
            return raw
    return None


def page_seduta_nav_state(
    analisi_list: list | None,
    prefer_analisi_id: Any,
    *,
    kind: str = "Seduta",
) -> dict:
    """
    Stato UI per prev/next seduta sulle pagine dati (SCC, metriche, HRV, …).

    Restituisce dict con: elenco, index, row, label, prev_id, next_id, analisi.
    """
    elenco = build_soap_nav_elenco(analisi_list)
    if not elenco:
        return {
            "elenco": [],
            "index": 0,
            "row": None,
            "label": f"Nessuna {kind.lower()}",
            "prev_id": None,
            "next_id": None,
            "analisi": None,
        }
    idx = resolve_soap_nav_index(elenco, prefer_analisi_id)
    row = elenco[idx]
    prev_id, next_id = soap_nav_prev_next(elenco, idx)
    label = format_soap_nav_label(
        row.get("ordinal") or (idx + 1),
        row.get("total") or len(elenco),
        row.get("data_display"),
        kind=kind,
    )
    return {
        "elenco": elenco,
        "index": idx,
        "row": row,
        "label": label,
        "prev_id": prev_id,
        "next_id": next_id,
        "analisi": pick_analisi_for_nav(analisi_list, row.get("analisi_id")),
    }
