# -*- coding: utf-8 -*-
"""
Helper DS → ICF (funzioni corporee b*) e ponte verso P3 attività.

Canone P3: **non** da TART/DS. ``integra_codici_da_disfunzioni_somatiche``
delega a ``integra_codici_p3_da_objective`` che seeda solo attività di vita
(S / limitazioni ADL). ``estrai_righe_icf_da_disfunzioni_somatiche`` resta
disponibile per lookup/WHO su DS, ma non entra più nel re-seed P3 automatico.
"""

from __future__ import annotations

import copy
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from core.codici_pdf_distretto import etichetta_distretto_pdf, regione_anatomica_key

_ORIGINI_DS_AUTO = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
    }
)


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def _t_da_ds(ds: dict) -> int:
    tart = ds.get("tart") if isinstance(ds.get("tart"), dict) else {}
    try:
        t = int(round(float(tart.get("T") or tart.get("Tc") or 0)))
    except (TypeError, ValueError):
        t = 0
    return max(0, min(3, t))


def _blob_ds(ds: dict) -> str:
    return " ".join(
        str(ds.get(k) or "")
        for k in (
            "nodo_specifico",
            "nodo",
            "regione",
            "modulo",
            "distretto_osservazione",
            "note",
        )
    )


def distretto_da_ds(ds: dict) -> str:
    """Chiave distretto (es. cervicale, ginocchio) da nodo/modulo DS."""
    if not isinstance(ds, dict):
        return ""
    dist = str(ds.get("distretto_osservazione") or "").strip()
    if dist:
        k = regione_anatomica_key({"condizione": dist, "localizzazione_distretto": dist})
        if k:
            return k
    k = regione_anatomica_key({"condizione": _blob_ds(ds)})
    if k:
        return k
    mod = str(ds.get("modulo") or ds.get("regione") or "").lower()
    if "occipito-cervic" in mod or "cervic" in mod:
        return "cervicale"
    if "costo-toraco-lomb" in mod or "lomb" in mod:
        return "lombare"
    if "toraco-cost" in mod or "torac" in mod:
        return "dorsale"
    if "scapolo-palmare" in mod or "palmare" in mod:
        return "spalla"
    if "podalico-crurale" in mod or "crurale" in mod:
        n = _blob_ds(ds)
        if "ginocchio" in n:
            return "ginocchio"
        if "caviglia" in n or "tibio-tars" in n or "tarsic" in n:
            return "caviglia"
        if "alluce" in n or "piede" in n or "metatarso" in n:
            return "piede"
        return "piede"
    if "cranio-facciale" in mod or "temporomandibol" in _blob_ds(ds):
        return "atm"
    return ""


def _nodo_label(ds: dict) -> str:
    return str(ds.get("nodo_specifico") or ds.get("nodo") or "").strip()


# Selezione del codice ICF in base al tipo di reperto descritto nella DS (allineato a TART:
# R=restrizione→mobilità, T=tessuto→tono, Tenderness→dolore). Il grado Tc resta il
# qualificatore di gravità. La mobilità (b710) ha priorità come reperto funzionale cardine
# ed è il default quando la DS non porta un descrittore specifico.
_ICF_CODE_RULES: Tuple[Tuple[str, str, "re.Pattern[str]"], ...] = (
    (
        "b710",
        "Mobilità articolare",
        re.compile(
            r"(?i)\b(mobilit\w*|movimento|moviment\w*|flession\w*|estension\w*|rotazion\w*|"
            r"inclinazion\w*|abduzion\w*|adduzion\w*|escursion\w*|r\.?o\.?m\.?|range|"
            r"limitazion\w*|blocc\w*|torsion\w*|restrizion\w*)\b"
        ),
    ),
    (
        "b735",
        "Tono muscolare",
        re.compile(
            r"(?i)\b(iperton\w*|ipoton\w*|ton[oi]\b|contrattur\w*|spasm\w*|tension\w*|"
            r"tes[oaei]\b|rigid\w*)\b"
        ),
    ),
    (
        "b280",
        "Dolore alla palpazione",
        re.compile(r"(?i)\b(dolor\w*|dolorabil\w*|dolenz\w*|tender\w*|algi\w*)\b"),
    ),
    (
        "b715",
        "Stabilità articolare",
        re.compile(r"(?i)\b(instabil\w*|lassit\w*|cediment\w*|ipermobil\w*)\b"),
    ),
    (
        "b730",
        "Forza muscolare",
        re.compile(r"(?i)\b(forza|iposten\w*|debolezz\w*|deficit\s+di\s+forza)\b"),
    ),
)
_ICF_CODE_DEFAULT = ("b710", "Limitazione funzionale")


def _icf_code_da_ds(ds: dict) -> Tuple[str, str]:
    """(codice_icf, etichetta_funzione) dal descrittore clinico della DS."""
    blob = _blob_ds(ds)
    for code, label, rx in _ICF_CODE_RULES:
        if rx.search(blob):
            return code, label
    return _ICF_CODE_DEFAULT


def riga_icf_da_gruppo_ds(
    distretto_key: str,
    ds_rows: List[dict],
    *,
    codice_icf: str = "b710",
    etichetta_funzione: str = "Limitazione funzionale",
) -> Optional[dict]:
    if not distretto_key or not ds_rows:
        return None
    nodi: List[str] = []
    seen: set = set()
    tc_max = 0
    for ds in ds_rows:
        if not isinstance(ds, dict):
            continue
        tc_max = max(tc_max, _t_da_ds(ds))
        n = _nodo_label(ds)
        if n and n.lower() not in seen:
            nodi.append(n)
            seen.add(n.lower())
    if tc_max < 1 or not nodi:
        return None
    label = etichetta_distretto_pdf(distretto_key) or distretto_key.replace("_", " ")
    nodi_str = "; ".join(nodi[:12])
    if len(nodi) > 12:
        nodi_str += f"; … (+{len(nodi) - 12})"
    cond = (
        f"{codice_icf.upper()} — {etichetta_funzione} {label.lower()} "
        f"({nodi_str}, Tc max {tc_max})"
    )
    row = {
        "condizione": cond[:900],
        "codice_icf": codice_icf,
        "codice": codice_icf,
        "tipo": "ICF",
        "fonte_codifica": "icf_terapista",
        "origine_codifica": "accorpato_nodo_regione",
        "sezione_ui": "codici_soap",
        "nodi_anatomici": nodi,
        "tc_gravita_max": tc_max,
        "accorpamento_da_n": len(ds_rows),
        "regione_anatomica": distretto_key,
        "distretto_icf": distretto_key,
        "stato_rilevazione": "🤖 Automatica",
        "tipo_problema_suggested": "attuale",
    }
    try:
        from core.codici_termine_who_strato import arricchisci_voce_icf_termine_who

        row = arricchisci_voce_icf_termine_who(row)
    except Exception:
        pass
    return row


def estrai_righe_icf_da_disfunzioni_somatiche(soap: Dict[str, Any]) -> List[dict]:
    if not isinstance(soap, dict):
        return []
    obj = soap.get("objective") or soap.get("obiettivo")
    if not isinstance(obj, dict):
        return []
    ds_list = obj.get("disfunzioni_somatiche")
    if not isinstance(ds_list, list):
        return []
    # Gruppo per (distretto, codice ICF): un distretto può esprimere più funzioni
    # corporee (es. mobilità b710 + tono b735) con gravità Tc distinte.
    gruppi: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    etichette: Dict[str, str] = {}
    for ds in ds_list:
        if not isinstance(ds, dict) or _t_da_ds(ds) < 1:
            continue
        key = distretto_da_ds(ds)
        if not key:
            continue
        code, label = _icf_code_da_ds(ds)
        etichette[code] = label
        gruppi[(key, code)].append(ds)
    out: List[dict] = []
    for (key, code) in sorted(gruppi.keys()):
        row = riga_icf_da_gruppo_ds(
            key,
            gruppi[(key, code)],
            codice_icf=code,
            etichetta_funzione=etichette.get(code, _ICF_CODE_DEFAULT[1]),
        )
        if row:
            out.append(row)
    return out


def _merge_problema_n_da_problemi(riga: dict, soap: Dict[str, Any]) -> None:
    """Best-effort: collega ICF DS al problema_n con stesso distretto in descrizione."""
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return
    dist = str(riga.get("distretto_icf") or riga.get("regione_anatomica") or "")
    if not dist:
        return
    for p in pc:
        if not isinstance(p, dict) or p.get("problema_n") is None:
            continue
        desc = str(p.get("descrizione") or "").lower()
        if dist in desc or dist[:4] in desc:
            riga["problema_n"] = p.get("problema_n")
            return


def integra_codici_da_disfunzioni_somatiche(
    codici: Any,
    soap: Dict[str, Any],
) -> List[dict]:
    """
    Re-seed P3 da attività di vita (delega a ``integra_codici_p3_da_objective``).

    DS/TART restano in O e **non** generano P3. Fallback legacy DS-only se il
    modulo P3 non è importabile.
    Preserva codici manuali / WHO / sintomi_anamnesi / lock operatore.
    """
    if not isinstance(soap, dict):
        return codici if isinstance(codici, list) else []
    try:
        from core.codici_p3_da_objective import integra_codici_p3_da_objective

        merged = integra_codici_p3_da_objective(codici, soap)
        for r in merged:
            if _norm(r.get("origine_codifica")) in _ORIGINI_DS_AUTO | {
                "componente_o",
                "esame_obiettivo_componente",
            }:
                _merge_problema_n_da_problemi(r, soap)
        return merged
    except Exception:
        pass

    # Fallback: non seedare più DS→P3 (TART ≠ attività di vita).
    base = [copy.deepcopy(c) for c in (codici or []) if isinstance(c, dict)]
    return [
        c
        for c in base
        if _norm(c.get("origine_codifica")) not in _ORIGINI_DS_AUTO
    ]
