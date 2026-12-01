from __future__ import annotations

import json

from reingegnerizzazione_v2.ui.soap_normalization import _descrizione_sintomi_testo
from reingegnerizzazione_v2.ui.date_formatting import ymd_to_ddmmyyyy, ymd_or_default


def format_data_timeline(data_str: str) -> str:
    """Formatta `YYYY-MM-DD` in `DD/MM/YYYY` per la timeline."""
    return ymd_to_ddmmyyyy(data_str, default="—")


def build_eventi_timeline_clinica_unificata(analisi_list, colloqui_by_id: dict) -> list[dict]:
    """
    Costruisce la lista eventi per la "Timeline clinica unificata".

    Restituisce una lista di dict con le stesse chiavi usate dall'UI legacy:
    `data`, `data_label`, `colloquio`, `analisi`, `analisi_id`, `tipo_colloquio`,
    `phs`, `priorita`, `sintesi_breve`, `colloquio_id`.
    """

    eventi: list[dict] = []

    for analisi in analisi_list or []:
        cid = analisi.get("colloquio_id")
        colloquio = colloqui_by_id.get(cid) if cid is not None else None

        # Data per cronologia = sempre data colloquio (inserita in Nuovo colloquio)
        data_raw = (colloquio.get("data_colloquio") if colloquio else "") or analisi.get(
            "data_colloquio"
        ) or analisi.get("data_analisi", "")
        data_raw = ymd_or_default(data_raw, default="") or ymd_or_default(
            (analisi.get("data_colloquio") or analisi.get("data_analisi") or ""), default=""
        )

        soap = analisi.get("analisi_soap") or analisi.get("soap_analysis")
        if isinstance(soap, str):
            try:
                soap = json.loads(soap)
            except Exception:
                soap = {}

        phs = priorita = sintesi_breve = None
        if isinstance(soap, dict):
            ass = soap.get("assessment") or {}
            if isinstance(ass, dict):
                phs = ass.get("phs") or ass.get("vah") or ass.get("vas_medio")
                priorita = ass.get("priorita_clinica") or ""

            subj = soap.get("subjective") or {}
            if isinstance(subj, dict) and subj.get("descrizione_sintomi"):
                ds_timeline = _descrizione_sintomi_testo(subj["descrizione_sintomi"])
                sintesi_breve = ds_timeline[:80] if ds_timeline else None
                if ds_timeline and len(ds_timeline) > 80 and sintesi_breve is not None:
                    sintesi_breve += "…"

        tipo_coll = (
            (colloquio.get("tipo_colloquio") if colloquio else None)
            or analisi.get("tipo_colloquio")
            or "Analisi"
        )
        tipo_coll = (tipo_coll or "Analisi").strip() or "Analisi"

        eventi.append(
            {
                "data": data_raw,
                "data_label": format_data_timeline(data_raw),
                "colloquio": colloquio,
                # Non tenere l'intera riga analisi (SOAP completa) nella card timeline
                "analisi": {"id": analisi.get("id"), "colloquio_id": cid},
                "analisi_id": analisi.get("id"),
                "colloquio_id": cid,
                "tipo_colloquio": tipo_coll,
                "phs": phs,
                "priorita": priorita,
                "sintesi_breve": sintesi_breve,
            }
        )

    return eventi
