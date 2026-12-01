# -*- coding: utf-8 -*-
"""Merge narrativa O/A/P dal JSON del passaggio codifica leggero (primo colloquio) nella SOAP precompilata Step 1."""

from __future__ import annotations

import json
from typing import Any, Dict, List


def _dict(d: Any) -> Dict[str, Any]:
    return d if isinstance(d, dict) else {}


def _empty_list_or_str(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, list):
        return len(v) == 0
    if isinstance(v, str):
        return not v.strip()
    if isinstance(v, dict):
        return len(v) == 0
    return False


def _dedupe_str_list(items: List[str], *, max_n: int = 24) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for x in items:
        s = str(x).strip()
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
        if len(out) >= max_n:
            break
    return out


def merge_light_narrativa_supplement(soap: Dict[str, Any], risultato: Dict[str, Any]) -> Dict[str, Any]:
    """
    Integra solo campi ancora vuoti nella SOAP già compilata da Step 1.

    Fonti (in ordine): ``soap_narrativa_supplement`` oppure sotto-oggetti di ``analisi_soap``
    se il modello li ha restituiti senza la chiave dedicata.

    Con canone EC: no-op su Assessment (A già compilato); Obiettivo (O) si integra se vuoto.
    """
    if not isinstance(soap, dict) or not isinstance(risultato, dict):
        return soap
    ec_lock = False
    try:
        from core.soap_pipeline_ec.guards import soap_has_ec_or_b_lock

        ec_lock = soap_has_ec_or_b_lock(soap)
    except Exception:
        pass

    sup = None
    for key in (
        "soap_narrativa_supplement",
        "soapNarrativaSupplement",
        "narrativa_soap_supplement",
        "referto_soap_supplement",
    ):
        cand = risultato.get(key)
        if isinstance(cand, str) and cand.strip().startswith("{"):
            try:
                cand = json.loads(cand)
            except (json.JSONDecodeError, TypeError):
                cand = None
        if isinstance(cand, dict) and (cand.get("objective") or cand.get("assessment") or cand.get("plan")):
            sup = cand
            break
    if sup is None:
        raw = risultato.get("analisi_soap")
        if isinstance(raw, dict):
            sup = {
                "objective": raw.get("objective") or raw.get("obiettivo"),
                "assessment": raw.get("assessment") or raw.get("valutazione"),
                "plan": raw.get("plan"),
            }
        else:
            return soap

    obj_in = _dict(sup.get("objective"))
    if obj_in:
        obj = _dict(soap.get("objective") or soap.get("obiettivo"))
        for k in ("segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
            val = obj_in.get(k)
            if not _empty_list_or_str(val) and _empty_list_or_str(obj.get(k)):
                obj[k] = val
        oxe_in = obj_in.get("osservazioni_esame")
        if not _empty_list_or_str(oxe_in):
            cur = obj.get("osservazioni_esame")
            if _empty_list_or_str(cur):
                if isinstance(oxe_in, list):
                    obj["osservazioni_esame"] = list(oxe_in)
                elif isinstance(oxe_in, str):
                    obj["osservazioni_esame"] = [
                        ln.strip() for ln in oxe_in.splitlines() if ln.strip()
                    ]
            elif isinstance(cur, list) and isinstance(oxe_in, list):
                seen = {str(x).strip().lower() for x in cur if str(x).strip()}
                for x in oxe_in:
                    t = str(x or "").strip()
                    if t and t.lower() not in seen:
                        cur.append(t)
                        seen.add(t.lower())
                obj["osservazioni_esame"] = cur
        ds_in = obj_in.get("disfunzioni_somatiche")
        if isinstance(ds_in, list) and ds_in and _empty_list_or_str(obj.get("disfunzioni_somatiche")):
            obj["disfunzioni_somatiche"] = list(ds_in)
        soap["objective"] = obj

    ass_in = _dict(sup.get("assessment"))
    if ass_in and not ec_lock:
        ass = _dict(soap.get("assessment") or soap.get("valutazione"))
        for k in (
            "ipotesi_diagnostiche",
            "osservazioni_specifiche",
            "osservazioni_generiche",
            "categorizzazione_sintomi",
        ):
            if k in ass_in and not _empty_list_or_str(ass_in.get(k)) and _empty_list_or_str(ass.get(k)):
                ass[k] = ass_in[k]
        if isinstance(ass_in.get("problemi_clinici"), list) and ass_in["problemi_clinici"]:
            if _empty_list_or_str(ass.get("problemi_clinici")):
                ass["problemi_clinici"] = list(ass_in["problemi_clinici"])
        pc = str(ass_in.get("priorita_clinica") or "").strip().lower()
        if pc and pc not in ("", "n/d", "media"):
            curp = str(ass.get("priorita_clinica") or "").strip().lower()
            if curp in ("", "n/d", "media"):
                ass["priorita_clinica"] = ass_in["priorita_clinica"]
        soap["assessment"] = ass

    pl_in = _dict(sup.get("plan"))
    if pl_in and not ec_lock:
        pl = _dict(soap.get("plan"))
        racc = pl_in.get("raccomandazioni_immediate")
        if isinstance(racc, list) and racc and _empty_list_or_str(pl.get("raccomandazioni_immediate")):
            pl["raccomandazioni_immediate"] = list(racc)
        elif isinstance(racc, str) and racc.strip() and _empty_list_or_str(pl.get("raccomandazioni_immediate")):
            pl["raccomandazioni_immediate"] = [racc.strip()]
        ter = pl_in.get("terapie_prescritte")
        if isinstance(ter, list) and ter and _empty_list_or_str(pl.get("terapie_prescritte")):
            pl["terapie_prescritte"] = list(ter)
        mon = pl_in.get("monitoraggio")
        if isinstance(mon, str) and mon.strip():
            if not str(pl.get("monitoraggio") or "").strip() or str(pl.get("monitoraggio")).strip() == "da definire con il terapista":
                pl["monitoraggio"] = mon.strip()
        esami = pl_in.get("esami_consigliati")
        if isinstance(esami, list) and esami and _empty_list_or_str(pl.get("esami_consigliati")):
            pl["esami_consigliati"] = list(esami)
        soap["plan"] = pl

    return soap


def ensure_objective_prose_from_disfunzioni(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Se in Obiettivo ci sono DS strutturate ma mancano segni/osservazioni in prosa,
    sintetizza bullet minimi dall'elenco DS (referto non vuoto; non sostituisce testo già presente).
    """
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective") or soap.get("obiettivo")
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except (json.JSONDecodeError, TypeError):
            return soap
    if not isinstance(obj, dict):
        return soap
    ds = obj.get("disfunzioni_somatiche")
    if not isinstance(ds, list) or not ds:
        soap["objective"] = obj
        return soap

    segni = str(obj.get("segni_clinici") or "").strip()
    oxe = obj.get("osservazioni_esame")
    oxe_has = False
    if isinstance(oxe, list):
        oxe_has = any(str(x).strip() for x in oxe)
    elif isinstance(oxe, str):
        oxe_has = bool(str(oxe).strip())

    if segni and oxe_has:
        soap["objective"] = obj
        return soap

    bullets: List[str] = []
    for row in ds[:28]:
        if not isinstance(row, dict):
            continue
        n = str(row.get("nodo_specifico") or row.get("nodo") or "").strip()
        if not n:
            continue
        r = str(row.get("regione") or "").strip()
        st = str(row.get("stato_rilevazione") or "").strip()
        line = n + (f" — {r}" if r else "")
        if st:
            line += f" ({st})"
        line += "."
        bullets.append(line)

    if not oxe_has and bullets:
        obj["osservazioni_esame"] = _dedupe_str_list(bullets, max_n=24)
    if not segni:
        obj["segni_clinici"] = (
            "All'esame obiettivo risultano alterazioni somatiche segmentari strutturate "
            "(dettaglio anatomico nell'elenco sotto), in assenza di una sintesi discorsiva "
            "della palpazione nel materiale sorgente."
        )
    soap["objective"] = obj
    return soap
