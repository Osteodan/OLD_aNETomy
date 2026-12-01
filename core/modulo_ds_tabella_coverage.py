# -*- coding: utf-8 -*-
"""
Copertura tabella SPC / aNETomy: una DS salvata solo come «regione» (es. Arto inferiore SX)
con un dato modulo vale come copertura per tutti i nodi della tabella appartenenti a quel modulo.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


def gravita_indice_da_record_ds(r: Optional[Dict[str, Any]]) -> int:
    """
    Indice gravità 0–3 coerente per: DS automatica (tart_globale), manuale analitica (SDSS da tart_2–5),
    manuale semplice / modulo (tart_1).
    """
    if not r:
        return 0
    try:
        t2 = int(r.get("tart_2") or 0)
        t3 = int(r.get("tart_3") or 0)
        t4 = int(r.get("tart_4") or 0)
        t5 = int(r.get("tart_5") or 0)
    except (TypeError, ValueError):
        t2 = t3 = t4 = t5 = 0
    # Solo T (o auto): A/R/Tenderness assenti → tart_1 o tart_globale o T
    if t3 == 0 and t4 == 0 and t5 == 0:
        try:
            tg = r.get("tart_globale")
            if tg is not None and int(tg) > 0:
                return max(0, min(3, int(tg)))
        except (TypeError, ValueError):
            pass
        try:
            t1 = int(r.get("tart_1") or 0)
            if t1 > 0:
                return max(0, min(3, t1))
        except (TypeError, ValueError):
            pass
        return max(0, min(3, t2))
    sdss = t2 + t3 + t4 + t5
    if sdss > 0:
        if sdss <= 3:
            g = 0
        elif sdss <= 6:
            g = 1
        elif sdss <= 9:
            g = 2
        else:
            g = 3
        return max(0, min(3, g))
    try:
        tg = r.get("tart_globale")
        if tg is not None and int(tg) > 0:
            return max(0, min(3, int(tg)))
    except (TypeError, ValueError):
        pass
    try:
        t1 = int(r.get("tart_1") or 0)
    except (TypeError, ValueError):
        t1 = 0
    return max(0, min(3, t1))


def _norm_nodo_testo(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def alias_dizionario_ds_a_nodo(tart_get_termini) -> Dict[str, str]:
    """termine_lower / nodo_lower -> nome nodo canonico (da dizionario estrazione Sezione O)."""
    out: Dict[str, str] = {}
    if not tart_get_termini:
        return out
    try:
        d = tart_get_termini()
        if not isinstance(d, dict):
            return out
        for side in ("unilaterali", "bilaterali"):
            bloc = d.get(side) or {}
            if not isinstance(bloc, dict):
                continue
            for term, nodo in bloc.items():
                t = (term or "").strip().lower()
                n = (nodo or "").strip()
                if t and n:
                    out[t] = n
                if n:
                    out[n.lower()] = n
    except Exception:
        pass
    return out

# Regione UI (nodo quando si sceglie «Nessun nodo specifico») → copre intero modulo in vista tabella
REGIONI_CHE_COPRONO_MODULO: Dict[str, frozenset] = {
    "Modulo Podalico-Crurale SN": frozenset(
        {"Arto inferiore SX", "Arto inferiore SN", "Arto inferiore"}
    ),
    "Modulo Podalico-Crurale DX": frozenset(
        {"Arto inferiore DX", "Arto inferiore"}
    ),
    "Modulo Scapolo-Palmare SN": frozenset({"Arto superiore SX", "Arto superiore"}),
    "Modulo Scapolo-Palmare DX": frozenset({"Arto superiore DX", "Arto superiore"}),
    "Modulo Addomino-Pelvi-Crurale SN": frozenset(
        {"Arto inferiore SX", "Regione pelvica", "Bacino", "Addome", "Regione pubica"}
    ),
    "Modulo Addomino-Pelvi-Crurale DX": frozenset(
        {"Arto inferiore DX", "Regione pelvica", "Bacino", "Addome", "Regione pubica"}
    ),
    "Modulo Costo-Toraco-Lombare": frozenset(
        {
            "Colonna lombare",
            "Colonna dorsale",
            "Bacino",
            "Regione lombare",
            "Regione toraco-lombare",
            "Regione lombo-sacrale",
            "Regione sacrale",
            "Regione sacro-iliaca",
            "Regione sacro-coccigea",
            "Regione pelvica",
            "Regione pubica",
            "Regione dell'anca",
            "Arto inferiore SX",
            "Arto inferiore DX",
        }
    ),
    "Modulo Toraco-Costale Medio": frozenset(
        {
            "Torace",
            "Gabbia toracica",
            "Regione toracica",
            "Regione costocondrale",
            "Regione sternocondrale",
            "Regione costovertebrale",
            "Colonna dorsale",
        }
    ),
    "Modulo Sterno-Pettorale": frozenset(
        {"Torace", "Gabbia toracica", "Regione sternoclavicolare", "Regione sternocondrale"}
    ),
    "Modulo Cranio-Facciale": frozenset({"Cranio", "Regione della testa"}),
    "Modulo Occipito-Cervico-Toracico": frozenset(
        {
            "Colonna cervicale",
            "Regione cervicale",
            "Regione occipito-cervicale",
            "Regione cervico-toracica",
            "Regione della testa",
        }
    ),
}


# Una sola riga DS per acquisizione "intero modulo" manuale (etichetta unica in UI)
MODULO_INTERO_UNICO_TAG = "[[MODULO_INTERO_UNICO]]"


def record_e_ds_modulo_intero_unico(r: Optional[Dict[str, Any]]) -> bool:
    if not r:
        return False
    return MODULO_INTERO_UNICO_TAG in str(r.get("note") or "")


def _nodi_set_modulo_ptf(nome_modulo: str, tart_get_moduli) -> set:
    """Nomi nodo del modulo biomeccanico (tart_moduli), come in tabella SPC."""
    out: set = set()
    if not nome_modulo or not tart_get_moduli:
        return out
    try:
        target = (nome_modulo or "").strip()
        for m in tart_get_moduli():
            if (m.get("nome") or "").strip() == target:
                out = set(m.get("nodi") or [])
                break
    except Exception:
        pass
    return out


def _regioni_per_modulo(nome_modulo: str) -> Optional[frozenset]:
    m = (nome_modulo or "").strip()
    if m in REGIONI_CHE_COPRONO_MODULO:
        return REGIONI_CHE_COPRONO_MODULO[m]
    for k, v in REGIONI_CHE_COPRONO_MODULO.items():
        if k.strip() == m:
            return v
    return None


def trova_ds_copertura_tabella(
    tutte_ds: List[Dict[str, Any]],
    nodo_tabella: str,
    modulo_riga: str,
    alias_termine_a_nodo: Optional[Dict[str, str]] = None,
    tart_get_moduli=None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Ritorna (record_ds, tipo): diretto | modulo_intero | modulo_regione | nessuno.
    tart_get_moduli: per DS «modulo intero» a scheda unica → copre tutti i nodi PTF del modulo (es. tabella 55).
    """
    nt = (nodo_tabella or "").strip()
    nt_norm = _norm_nodo_testo(nt)

    def _risolvi(alias: Optional[Dict[str, str]], nome: str) -> str:
        n = (nome or "").strip()
        if alias and n.lower() in alias:
            return (alias[n.lower()] or n).strip()
        return n

    nt_ris = _risolvi(alias_termine_a_nodo, nt)
    for r in tutte_ds:
        nn = (r.get("nodo") or "").strip()
        nn_ris = _risolvi(alias_termine_a_nodo, nn)
        if (
            nn == nt
            or nn.lower() == nt.lower()
            or nn_ris == nt
            or nn == nt_ris
            or nn_ris == nt_ris
        ):
            return r, "diretto"
    for r in tutte_ds:
        nn = (r.get("nodo") or "").strip()
        if _norm_nodo_testo(nn) == nt_norm:
            return r, "diretto"
    # Match testuale parziale (nomi lunghi)
    for r in tutte_ds:
        nn = (r.get("nodo") or "").strip()
        if nt in nn or nn in nt:
            if min(len(nn), len(nt)) >= 8:
                return r, "diretto"
    # Nomi corti tabella master (es. segmenti): match se stringhe normalizzate coincidenti o contenimento stretto
    if len(nt) >= 3:
        for r in tutte_ds:
            nn = (r.get("nodo") or "").strip()
            nn_ris = _risolvi(alias_termine_a_nodo, nn)
            if len(nn) >= 3 and (nt_ris == nn_ris or nt == nn_ris or nn_ris == nt):
                return r, "diretto"
            ntn, nnr = _norm_nodo_testo(nt), _norm_nodo_testo(nn_ris)
            if ntn == nnr or (len(ntn) >= 5 and (ntn in nnr or nnr in ntn)):
                return r, "diretto"
    mod_row = (modulo_riga or "").strip()
    if mod_row and tart_get_moduli:
        nodi_mod = _nodi_set_modulo_ptf(mod_row, tart_get_moduli)
        if nt in nodi_mod:
            for r in tutte_ds:
                if not record_e_ds_modulo_intero_unico(r):
                    continue
                if (r.get("modulo") or "").strip() == mod_row:
                    return r, "modulo_intero"
    regioni = _regioni_per_modulo(mod_row)
    if regioni:
        for r in tutte_ds:
            if (r.get("modulo") or "").strip() != mod_row:
                continue
            n = (r.get("nodo") or "").strip()
            if n in regioni:
                return r, "modulo_regione"
    return None, "nessuno"


def inferisci_modulo_da_nodo_ptf(nodo: str, tart_get_moduli) -> str:
    """Dal nome nodo PTF (es. nei 55) ricava il modulo dai tart_moduli."""
    n = (nodo or "").strip()
    if not n or not tart_get_moduli:
        return ""
    try:
        for m in tart_get_moduli():
            if n in (m.get("nodi") or []):
                return (m.get("nome") or "").strip()
    except Exception:
        pass
    return ""
