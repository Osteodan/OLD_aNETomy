# -*- coding: utf-8 -*-
"""
Accorpamento codici SOAP per filone clinico + regione anatomica.

Riduce righe ICF duplicate da nodi TART (es. C1..C7 stesso b710) mantenendo
nodi_anatomici, Tc max e problema_n allineato al filone.

Usato dalla simulazione integrazione; pronto per hook post-codifica / post-DS.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.codici_pdf_distretto import etichetta_distretto_pdf, regione_anatomica_key

# Allineamento regione -> problema_n (filone clinico simulato / default prima visita)
REGIONE_PROBLEMA_N_DEFAULT: Dict[str, int] = {
    "cervicale": 1,
    "collo": 1,
    "ginocchio": 2,
    "caviglia": 2,
    "atm": 3,
    "masticazione": 3,
    "lombare": 4,
    "dorsale": 4,
    "spalla": 4,
    "gomito": 5,
    "anca": 10,
}

_ORIGINI_RIGA_NODO_O = frozenset(
    {
        "sim_da_nodo_tart",
        "sim_da_nodo_tart_accorpato",
        "note_esame_tart",
        "ds_da_nodo",
    }
)


def regione_da_nodo(nodo: str) -> str:
    nl = (nodo or "").strip().lower()
    if re.match(r"^c[1-7]$", nl):
        return "cervicale"
    if "occipito-cervico" in nl or "modulo occipito" in nl:
        return "cervicale"
    if "scalen" in nl:
        return "cervicale"
    if "ginocchio" in nl:
        return "ginocchio"
    if "tibio-tarsica" in nl or "caviglia" in nl or "tarsic" in nl or "podalico-crurale" in nl:
        return "caviglia"
    if "coxo" in nl or re.search(r"\banca\b", nl):
        return "anca"
    if "temporomandibolare" in nl or "atm" in nl or "cranio-facciale" in nl:
        return "atm"
    if re.match(r"^l[1-5]$", nl) or "lomb" in nl or "toraco-lombare" in nl:
        return "lombare"
    if re.match(r"^d(?:[1-9]|1[0-2])$", nl) or "dors" in nl or "toraco-costale" in nl:
        return "dorsale"
    if "gleno" in nl or "spalla" in nl or "scapolo-palmare" in nl:
        return "spalla"
    if "gomito" in nl:
        return "gomito"
    return "altro"


def regione_da_codice(c: Dict[str, Any]) -> str:
    reg = str(c.get("regione_anatomica") or "").strip().lower()
    if reg and reg != "altro":
        return reg
    for src in (c.get("nodo_anatomico"), c.get("condizione"), c.get("motivazione")):
        r = regione_da_nodo(str(src or ""))
        if r != "altro":
            return r
    rk = regione_anatomica_key(c)
    if rk:
        return rk
    blob = str(c.get("condizione") or "").lower()
    for key in REGIONE_PROBLEMA_N_DEFAULT:
        if key in blob:
            return key
    return "altro"


def _infer_tipo_problema_codice(c: Dict[str, Any]) -> str:
    t = str(c.get("tipo_problema_suggested") or c.get("tipo") or "").strip().lower()
    if t in ("pregresso", "attuale"):
        return t
    if c.get("baseline_cronica") or c.get("baseline"):
        return "pregresso"
    blob = str(c.get("condizione") or c.get("motivazione") or "").lower()
    if any(x in blob for x in ("history", "pregress", "anamnesi", "esiti di")):
        return "pregresso"
    try:
        vas = float(c.get("vas_condizione") if c.get("vas_condizione") is not None else c.get("vas"))
        if vas == 0 and c.get("codice_icd11"):
            return "pregresso"
    except (TypeError, ValueError):
        pass
    return "attuale"


def assegna_problema_n_mancante(
    codici: List[Dict[str, Any]],
    *,
    regione_problema_n: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Assegna problema_n ai codici Gemini privi di collegamento (N/D in UI/PDF)."""
    regione_pn = regione_problema_n or REGIONE_PROBLEMA_N_DEFAULT
    out: List[Dict[str, Any]] = []
    pregresso_by_stem: Dict[str, int] = {}
    next_preg = 10

    for c in codici:
        if not isinstance(c, dict):
            continue
        row = dict(c)
        try:
            pn = int(row.get("problema_n") or 0)
        except (TypeError, ValueError):
            pn = 0
        if pn > 0:
            out.append(row)
            continue

        reg = regione_da_codice(row)
        is_preg = _infer_tipo_problema_codice(row) == "pregresso"
        if is_preg:
            stem = str(row.get("codice_icd11") or row.get("codice_icf") or reg or "altro").strip()[:24]
            if stem not in pregresso_by_stem:
                pregresso_by_stem[stem] = next_preg
                next_preg += 1
            row["problema_n"] = pregresso_by_stem[stem]
        elif reg in regione_pn:
            row["problema_n"] = regione_pn[reg]
        else:
            row["problema_n"] = 5
        out.append(row)
    return out


def abbrevia_nodi(nodi: List[str]) -> str:
    verts = sorted(
        {n.upper() for n in nodi if re.match(r"^c[1-7]$", n, re.I)},
        key=lambda x: int(x[1:]),
    )
    if len(verts) >= 3:
        return f"{verts[0]}-{verts[-1]}"
    if verts:
        return ", ".join(verts)
    bases: Dict[str, List[str]] = {}
    for n in nodi:
        nl = n.lower()
        lat = "SN" if re.search(r"\bsn\b", nl) else "DX" if re.search(r"\bdx\b", nl) else ""
        base = re.sub(r"\s+(dx|sn)\s*$", "", n, flags=re.I).strip()
        bases.setdefault(base, [])
        if lat and lat not in bases[base]:
            bases[base].append(lat)
    parts: List[str] = []
    for base, lats in bases.items():
        if len(lats) == 2:
            parts.append(f"{base} DX/SN")
        elif len(lats) == 1:
            parts.append(f"{base} {lats[0]}")
        else:
            parts.append(base)
    return "; ".join(parts[:4])


def condizione_accorpata_o(
    regione: str,
    nodi: List[str],
    tc_max: int,
    *,
    codice_icf: str = "",
) -> str:
    if regione == "altro" and nodi:
        regione = regione_da_nodo(nodi[0]) or regione
    label = etichetta_distretto_pdf(regione) or regione.replace("_", " ").title()
    if regione == "altro" and nodi:
        label = abbrevia_nodi(nodi) or label
    nodi_txt = abbrevia_nodi(nodi)
    distretto_label = label.lower() if label else regione
    icf = str(codice_icf or "").strip().lower()
    prefisso = f"{icf.upper()} — " if icf else ""
    base = f"{prefisso}Limitazione funzionale {distretto_label}"
    if nodi_txt:
        base += f" ({nodi_txt}"
        if tc_max:
            base += f", Tc max {tc_max}"
        base += ")"
    return base[:240]


def is_riga_codice_da_nodo_o(c: Dict[str, Any]) -> bool:
    if not isinstance(c, dict):
        return False
    if c.get("nodo_anatomico") and c.get("codice_icf"):
        return True
    orig = str(c.get("origine_codifica") or "")
    return orig in _ORIGINI_RIGA_NODO_O and bool(c.get("codice_icf"))


def descrizione_filone_da_codici(rows: List[Dict[str, Any]]) -> str:
    """Una riga per problema_n: ICD (S) + ICF (O) accorpati."""
    icd_rows = [r for r in rows if r.get("codice_icd11")]
    icf_rows = [r for r in rows if r.get("codice_icf")]
    parts: List[str] = []
    if icd_rows:
        parts.append(str(icd_rows[0].get("condizione") or "").strip())
    if icf_rows:
        o_parts: List[str] = []
        for r in icf_rows:
            t = str(r.get("condizione") or "").strip()
            if t and t not in o_parts:
                o_parts.append(t)
        if o_parts:
            parts.append("O: " + "; ".join(o_parts))
    if not parts:
        return f"Filone clinico ({len(rows)} codici)"
    return " | ".join(parts)[:240]


def accorpa_codici_per_nodo_e_regione(
    codici: List[Dict[str, Any]],
    *,
    regione_problema_n: Optional[Dict[str, int]] = None,
    origine_accorpato: str = "accorpato_nodo_regione",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Accorpa righe ICF con nodo_anatomico per (problema_n, stem ICF, fonte).

    Returns (altre_righe, righe_accorpate).
    """
    regione_pn = regione_problema_n or REGIONE_PROBLEMA_N_DEFAULT
    altre: List[Dict[str, Any]] = []
    da_nodo: List[Dict[str, Any]] = []

    for c in codici:
        if not isinstance(c, dict):
            continue
        if is_riga_codice_da_nodo_o(c) and str(c.get("origine_codifica") or "") != origine_accorpato:
            da_nodo.append(dict(c))
        else:
            altre.append(dict(c))

    buckets: Dict[Tuple[int, str, str, str], List[Dict[str, Any]]] = {}
    for row in da_nodo:
        nodo = str(row.get("nodo_anatomico") or "")
        regione = str(row.get("regione_anatomica") or "").strip().lower() or regione_da_nodo(nodo)
        pn = int(row.get("problema_n") or regione_pn.get(regione, 5))
        icf = str(row.get("codice_icf") or "b710").lower()
        fonte = str(row.get("fonte_codifica") or "icf_terapista")
        key = (pn, icf, fonte, regione)
        buckets.setdefault(key, []).append({**row, "_regione": regione})

    accorpati: List[Dict[str, Any]] = []
    for (pn, icf, fonte, regione), rows in sorted(buckets.items()):
        nodi = [str(r.get("nodo_anatomico") or "") for r in rows if r.get("nodo_anatomico")]
        tc_max = max(int(r.get("tc_gravita") or 0) for r in rows) if rows else 0
        accorpati.append(
            {
                "problema_n": pn,
                "condizione": condizione_accorpata_o(regione, nodi, tc_max, codice_icf=icf),
                "codice_icf": icf,
                "fonte_codifica": fonte,
                "origine_codifica": origine_accorpato,
                "sezione_ui": rows[0].get("sezione_ui") or "codici_soap",
                "nodi_anatomici": nodi,
                "tc_gravita_max": tc_max,
                "accorpamento_da_n": len(rows),
                "regione_anatomica": regione,
                "distretto_icf": regione,
            }
        )
    return altre, accorpati


def accorpa_codici_sessione(
    codici: List[Dict[str, Any]],
    *,
    regione_problema_n: Optional[Dict[str, int]] = None,
    dedup_icd: bool = True,
) -> List[Dict[str, Any]]:
    """
    Pipeline accorpamento completa:
    - accorpa ICF da nodi O per regione/filone
    - dedup ICD (S) senza fondere ICF O per solo stem
    - max 1 ICF terapista per (problema_n, stem, regione)
    """
    from core.codici_dedup_merge import deduplica_codici_sessione_completa

    altre, accorpati = accorpa_codici_per_nodo_e_regione(
        codici, regione_problema_n=regione_problema_n
    )

    icd_rows = [c for c in altre if c.get("codice_icd11")]
    rest = [c for c in altre if not c.get("codice_icd11")]
    regione_pn = regione_problema_n or REGIONE_PROBLEMA_N_DEFAULT

    for r in icd_rows:
        reg = regione_da_codice(r)
        if reg in regione_pn and r.get("fonte_codifica") == "sintomi_anamnesi":
            r.setdefault("regione_anatomica", reg)

    if dedup_icd and icd_rows:
        icd_rows = list(deduplica_codici_sessione_completa(icd_rows))

    out = icd_rows + accorpati + rest

    by_key: Dict[Tuple[int, str, str], Dict[str, Any]] = {}
    final: List[Dict[str, Any]] = []
    for c in out:
        if not isinstance(c, dict):
            continue
        icf = str(c.get("codice_icf") or "").lower()
        fonte = str(c.get("fonte_codifica") or "")
        if icf and fonte == "icf_terapista":
            pn = int(c.get("problema_n") or 0)
            reg = regione_da_codice(c)
            k = (pn, icf, reg)
            prev = by_key.get(k)
            if prev is None or int(c.get("accorpamento_da_n") or 0) >= int(prev.get("accorpamento_da_n") or 0):
                by_key[k] = c
            continue
        final.append(c)
    final.extend(by_key.values())
    final.sort(key=lambda x: (x.get("problema_n") or 99, x.get("fonte_codifica") or ""))
    return assegna_problema_n_mancante(final, regione_problema_n=regione_pn)


def codici_icf_da_disfunzioni_somatiche(
    soap: Dict[str, Any],
    *,
    regione_problema_n: Optional[Dict[str, int]] = None,
) -> List[Dict[str, Any]]:
    """Genera righe ICF grezze (pre-accorpamento) da objective.disfunzioni_somatiche."""
    regione_pn = regione_problema_n or REGIONE_PROBLEMA_N_DEFAULT
    obj = soap.get("objective") or soap.get("obiettivo") or {}
    if not isinstance(obj, dict):
        return []
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for ds in obj.get("disfunzioni_somatiche") or []:
        if not isinstance(ds, dict):
            continue
        nodo = str(ds.get("nodo_specifico") or ds.get("nodo") or "").strip()
        if not nodo:
            continue
        stem = nodo.lower()[:48]
        if stem in seen:
            continue
        seen.add(stem)
        nl = nodo.lower()
        regione = regione_da_nodo(nodo)
        pn = int(regione_pn.get(regione, 5))
        tc = 0
        tart = ds.get("tart")
        if isinstance(tart, dict):
            try:
                tc = int(tart.get("T") or 0)
            except (TypeError, ValueError):
                tc = 0
        icf = icf_da_regione_e_nodo(regione, nodo)
        out.append(
            {
                "problema_n": pn,
                "condizione": condizione_accorpata_o(
                    regione, [nodo], tc, codice_icf=icf
                ),
                "codice_icf": icf,
                "fonte_codifica": "icf_terapista",
                "origine_codifica": "ds_da_nodo",
                "sezione_ui": "codici_soap",
                "nodo_anatomico": nodo,
                "tc_gravita": tc,
                "regione_anatomica": regione,
            }
        )
    return out


def icf_da_regione_e_nodo(regione: str, nodo: str) -> str:
    """Stem ICF coerente con distretto; stesso stem su aree diverse → righe separate in accorpamento."""
    nl = (nodo or "").lower()
    if regione in ("cervicale", "lombare", "dorsale", "rachide"):
        return "b710"
    if regione in ("ginocchio", "anca", "spalla", "gomito", "caviglia", "polso"):
        return "b710"
    if regione in ("atm", "masticazione"):
        return "b280"
    if "ginocchio" in nl or "coxo" in nl or re.match(r"^c[1-7]$", nl):
        return "b710"
    return "b280"
