# -*- coding: utf-8 -*-
"""
Allineamento longitudinale dei `problemi_clinici` tra sedute.

Obiettivo: ridurre l'effetto "reinvenzione" ad ogni visita (nuovi `problema_n`/descrizioni
lievemente diverse) riusando i riferimenti della baseline / seduta precedente.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


def _norm_txt(s: Any) -> str:
    t = str(s or "").strip().lower()
    if not t:
        return ""
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^\w\s\-àèéìòù]", "", t, flags=re.UNICODE)
    return t.strip()


_STOP = {
    "dolore",
    "dolori",
    "rigidità",
    "rigidita",
    "fastidio",
    "limitazione",
    "funzionale",
    "cronico",
    "acuto",
    "dx",
    "sx",
    "destra",
    "sinistra",
    "bilaterale",
    "persistente",
    "nuovo",
    "recente",
    "paziente",
    "riferisce",
    "riferito",
    "segnala",
    "persistenza",
    "permangono",
}

_RX_VOCE_PAZIENTE = re.compile(
    r"(?i)^(?:il\s+)?(?:paziente\s+)?(?:riferisce|riferito|segnala)\s+"
)
_RX_FRAGMENTO_S = re.compile(
    r"(?i)^(?:con\s+)?(?:maggiore\s+)?(?:fastidio|dolore)\s+(?:a\s+)?(?:destra|sinistra)\b"
)

_STEM_ANATOMICI = (
    "lomb",
    "cervic",
    "dors",
    "ginocch",
    "polpacc",
    "tendin",
    "intorpid",
    "formicol",
    "parestes",
    "spalla",
    "anca",
    "mandib",
    "atm",
    "achill",
    "cavigl",
    "pied",
    "torac",
    "sacro",
    "bacin",
)


def _desc(p: dict) -> str:
    raw = str(p.get("descrizione") or p.get("titolo") or p.get("testo") or "").strip()
    raw = raw.split("| O:")[0].strip()
    raw = _RX_VOCE_PAZIENTE.sub("", raw).strip(" ,.;")
    return raw


def _stems_anatomici(testo: str) -> set[str]:
    s = _norm_txt(testo)
    out: set[str] = set()
    for stem in _STEM_ANATOMICI:
        if stem in s:
            out.add(stem)
    reg = _estrai_regione(testo)
    if reg:
        out.add(reg)
    return out


def _tokenize(s: str) -> set[str]:
    t = _norm_txt(s)
    if not t:
        return set()
    parts = [p for p in re.split(r"[\s\-]+", t) if p]
    tok = {p for p in parts if len(p) >= 3 and p not in _STOP}
    tok |= _stems_anatomici(s)
    return tok


def _estrai_regione(t: str) -> str:
    """Stesso mapping conservativo usato altrove (keywords)."""
    s = _norm_txt(t)
    mapping = {
        "ginocchio": "ginocchio",
        "anca": "anca",
        "spalla": "spalla",
        "gomito": "gomito",
        "polso": "polso",
        "mano": "mano",
        "caviglia": "caviglia",
        "piede": "piede",
        "achille": "achille",
        "gamba": "gamba",
        "coscia": "coscia",
        "polpacc": "polpaccio",
        "lomb": "lombare",
        "rachide": "rachide",
        "cervic": "cervicale",
        "dors": "dorsale",
        "atm": "atm",
        "mandib": "atm",
        "torace": "torace",
        "costol": "torace",
        "bacino": "bacino",
        "pelvi": "bacino",
        "sacroiliac": "bacino",
        "sacroiliaca": "bacino",
        "sacroiliache": "bacino",
        "sacro": "bacino",
        "intorpid": "parestesia",
        "formicol": "parestesia",
        "parestes": "parestesia",
    }
    for k, v in mapping.items():
        if k in s:
            return v
    return ""


def _sim_jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter <= 0:
        return 0.0
    return inter / max(1, len(a | b))


def _pn_int(p: dict) -> Optional[int]:
    try:
        return int(p.get("problema_n"))
    except (TypeError, ValueError):
        return None


def _codice_stem(c: dict) -> str:
    try:
        from core.codici_stem import normalizza_stem_codice_clinico

        return str(normalizza_stem_codice_clinico(c) or "").strip()
    except Exception:
        pass
    for k in ("codice_icd11", "codice_icd", "codice_icf", "codice"):
        v = str(c.get(k) or "").strip().upper()
        if len(v) >= 3:
            return v
    return ""


def _regione_da_codice(c: dict) -> str:
    blob = " ".join(
        str(c.get(k) or "")
        for k in ("condizione", "motivazione", "descrizione_breve", "condition")
    )
    return _estrai_regione(blob)


def _linee_categorizzazione_ref(ass_ref: Optional[dict]) -> List[str]:
    if not isinstance(ass_ref, dict):
        return []
    cat = ass_ref.get("categorizzazione_sintomi") or {}
    if not isinstance(cat, dict):
        return []
    out: List[str] = []
    for key in ("persistenti", "nuovi", "risolti"):
        for raw in cat.get(key) or []:
            s = str(raw or "").strip()
            if s:
                out.append(s)
    return out


def _problemi_attuali_da_assessment(ass: dict) -> List[dict]:
    out: List[dict] = []
    for p in (ass.get("problemi_clinici") or []):
        if isinstance(p, dict) and str(p.get("tipo") or "attuale").strip().lower() != "pregresso":
            out.append(p)
    return out


def accumula_riferimento_longitudinale(
    soap_immediato: Optional[dict],
    storico_soap: Optional[List[dict]] = None,
) -> Tuple[List[dict], Optional[dict]]:
    """
    Unisce filoni «attuale» dalla seduta N-1 e da tutte le sedute anteriori.
    Priorità regione/descrizione sulla seduta immediatamente precedente; lo storico
    recupera filoni assenti in N-1 (es. cervicalgia in visita 1, assente in 2, di nuovo in 3).
    """
    pool: List[dict] = []
    seen_region: Dict[str, dict] = {}
    seen_desc_key: set = set()

    def _add_problema(p: dict) -> None:
        d = _desc(p)
        if not d:
            return
        reg = _estrai_regione(d) or ""
        dk = _norm_txt(d)[:60]
        if dk in seen_desc_key:
            return
        if reg and reg in seen_region:
            return
        seen_desc_key.add(dk)
        if reg:
            seen_region[reg] = p
        pool.append(p)

    if isinstance(soap_immediato, dict):
        ass_i = soap_immediato.get("assessment") or {}
        if isinstance(ass_i, dict):
            for p in _problemi_attuali_da_assessment(ass_i):
                _add_problema(p)

    for soap in storico_soap or []:
        if not isinstance(soap, dict) or soap is soap_immediato:
            continue
        ass = soap.get("assessment") or {}
        if not isinstance(ass, dict):
            continue
        for p in _problemi_attuali_da_assessment(ass):
            _add_problema(p)

    cat_merged: Dict[str, List[str]] = {"persistenti": [], "nuovi": [], "risolti": []}
    seen_cat: set = set()

    def _merge_cat(soap: dict) -> None:
        ass = soap.get("assessment") or {}
        if not isinstance(ass, dict):
            return
        cat = ass.get("categorizzazione_sintomi") or {}
        if not isinstance(cat, dict):
            return
        for key in ("persistenti", "nuovi", "risolti"):
            for raw in cat.get(key) or []:
                s = str(raw or "").strip()
                if not s or s in seen_cat:
                    continue
                seen_cat.add(s)
                cat_merged[key].append(s)

    if isinstance(soap_immediato, dict):
        _merge_cat(soap_immediato)
    for soap in storico_soap or []:
        if isinstance(soap, dict):
            _merge_cat(soap)

    ass_ref: Optional[dict] = None
    if isinstance(soap_immediato, dict):
        ass_ref = dict(soap_immediato.get("assessment") or {})
    elif cat_merged.get("persistenti") or cat_merged.get("nuovi") or cat_merged.get("risolti"):
        ass_ref = {}
    if ass_ref is not None:
        ass_ref["categorizzazione_sintomi"] = cat_merged

    return pool, ass_ref


def filone_gia_nel_percorso_clinico(
    problema: dict,
    pn: Optional[int],
    pool_ref: List[dict],
    assessment_ref: Optional[dict],
    codici_correnti: Optional[List[dict]] = None,
    *,
    soglia_sim: float = 0.28,
) -> bool:
    """True se il filone compare già in una seduta precedente (non solo N-1)."""
    desc = _desc(problema)
    if not desc:
        return False
    reg = _estrai_regione(desc)
    tok = _tokenize(desc)

    if pn is not None and isinstance(codici_correnti, list):
        codici_pn = [c for c in codici_correnti if isinstance(c, dict) and _pn_int(c) == pn]
        if codici_pn and any(
            str(c.get("stato_temporale") or "").strip().lower() in ("gia_presente", "cronico_baseline")
            for c in codici_pn
            if _codice_stem(c)
        ):
            return True

    for p in pool_ref:
        d_p = _desc(p)
        reg_p = _estrai_regione(d_p)
        if reg and reg_p and reg == reg_p:
            return True
        if _sim_jaccard(tok, _tokenize(d_p)) >= soglia_sim:
            return True
        stems_c = _stems_anatomici(desc)
        stems_p = _stems_anatomici(d_p)
        if stems_c and stems_p and (stems_c & stems_p):
            return True

    for line in _linee_categorizzazione_ref(assessment_ref):
        reg_l = _estrai_regione(line)
        if reg and reg_l and reg == reg_l:
            return True
        if _sim_jaccard(tok, _tokenize(line)) >= max(soglia_sim, 0.32):
            return True

    return False


def _mappa_stem_problema_ref(
    codici_ref: Optional[List[dict]],
    attuali_p: List[dict],
) -> Dict[str, int]:
    """stem codice → problema_n nella visita precedente."""
    out: Dict[str, int] = {}
    if isinstance(codici_ref, list):
        for c in codici_ref:
            if not isinstance(c, dict):
                continue
            stem = _codice_stem(c)
            pn = _pn_int(c)
            if stem and pn is not None:
                out.setdefault(stem, pn)
    for p in attuali_p:
        pn = _pn_int(p)
        if pn is None:
            continue
        for stem in _tokenize(_desc(p)):
            if len(stem) >= 5:
                out.setdefault(stem, pn)
    return out


def _mappa_textuale(
    attuali_c: List[dict],
    attuali_p: List[dict],
    *,
    soglia_sim: float,
    used_ref: set[int],
) -> Dict[int, int]:
    ref: List[tuple] = []
    for p in attuali_p:
        pn_i = _pn_int(p)
        if pn_i is None:
            continue
        d = _desc(p)
        if not d:
            continue
        ref.append((pn_i, d, _estrai_regione(d), _tokenize(d)))

    out: Dict[int, int] = {}
    for c in attuali_c:
        pn_ci = _pn_int(c)
        if pn_ci is None or pn_ci in out:
            continue
        d_c = _desc(c)
        if not d_c:
            continue
        reg_c = _estrai_regione(d_c)
        tok_c = _tokenize(d_c)

        best = None
        best_score = 0.0
        for pn_r, d_r, reg_r, tok_r in ref:
            if pn_r in used_ref:
                continue
            if reg_c and reg_r and reg_c != reg_r:
                continue
            s = _sim_jaccard(tok_c, tok_r)
            stems_c = _stems_anatomici(d_c)
            stems_r = _stems_anatomici(d_r)
            if stems_c and stems_r and (stems_c & stems_r):
                s = max(s, 0.36)
            if reg_c and reg_c == reg_r:
                s += 0.12
                if stems_c & stems_r:
                    s = max(s, 0.42)
                elif reg_c in ("cervicale", "lombare", "anca", "ginocchio", "parestesia"):
                    s = max(s, 0.45)
            if s > best_score:
                best_score = s
                best = pn_r
        if best is not None and best_score >= soglia_sim:
            out[pn_ci] = int(best)
            used_ref.add(int(best))
    return out


def _mappa_stesso_problema_n(
    attuali_c: List[dict],
    attuali_p: List[dict],
    used_ref: set[int],
) -> Dict[int, int]:
    prev_pn = {_pn_int(p) for p in attuali_p if _pn_int(p) is not None}
    out: Dict[int, int] = {}
    for c in attuali_c:
        pn_c = _pn_int(c)
        if pn_c is None or pn_c in out:
            continue
        if pn_c in prev_pn and pn_c not in used_ref:
            out[pn_c] = pn_c
            used_ref.add(pn_c)
    return out


def _mappa_da_codici(
    attuali_c: List[dict],
    attuali_p: List[dict],
    codici_correnti: Optional[List[dict]],
    codici_ref: Optional[List[dict]],
    used_ref: set[int],
) -> Dict[int, int]:
    if not isinstance(codici_correnti, list):
        return {}
    stem_to_pn = _mappa_stem_problema_ref(codici_ref, attuali_p)
    out: Dict[int, int] = {}
    by_pn: Dict[int, List[dict]] = {}
    for c in codici_correnti:
        if not isinstance(c, dict):
            continue
        pn = _pn_int(c)
        if pn is None:
            continue
        by_pn.setdefault(pn, []).append(c)

    for c in attuali_c:
        pn_c = _pn_int(c)
        if pn_c is None or pn_c in out:
            continue
        codici_pn = by_pn.get(pn_c) or []
        for cod in codici_pn:
            stem = _codice_stem(cod)
            pn_r = stem_to_pn.get(stem)
            if pn_r is not None and pn_r not in used_ref:
                out[pn_c] = int(pn_r)
                used_ref.add(int(pn_r))
                break
            reg_c = _regione_da_codice(cod) or _estrai_regione(_desc(c))
            if not reg_c:
                continue
            cands = [
                _pn_int(p)
                for p in attuali_p
                if _pn_int(p) is not None
                and _pn_int(p) not in used_ref
                and _estrai_regione(_desc(p)) == reg_c
            ]
            if len(cands) == 1:
                out[pn_c] = int(cands[0])
                used_ref.add(int(cands[0]))
                break
    return out


def _mappa_da_categorizzazione_e_regione(
    attuali_c: List[dict],
    attuali_p: List[dict],
    ass_ref: Optional[dict],
    used_ref: set[int],
) -> Dict[int, int]:
    out: Dict[int, int] = {}
    cat_lines = _linee_categorizzazione_ref(ass_ref)
    for c in attuali_c:
        pn_c = _pn_int(c)
        if pn_c is None or pn_c in out:
            continue
        reg_c = _estrai_regione(_desc(c))
        if not reg_c:
            continue
        if not any(_estrai_regione(line) == reg_c for line in cat_lines):
            if not any(_estrai_regione(_desc(p)) == reg_c for p in attuali_p):
                continue
        cands = [
            _pn_int(p)
            for p in attuali_p
            if _pn_int(p) is not None
            and _pn_int(p) not in used_ref
            and _estrai_regione(_desc(p)) == reg_c
        ]
        if len(cands) == 1:
            out[pn_c] = int(cands[0])
            used_ref.add(int(cands[0]))
            continue
        if not cands:
            continue
        tok_c = _tokenize(_desc(c))
        best_pn = None
        best_score = 0.0
        for pn_r in cands:
            pr = next(p for p in attuali_p if _pn_int(p) == pn_r)
            s = _sim_jaccard(tok_c, _tokenize(_desc(pr)))
            if reg_c:
                s = max(s, 0.4)
            if s > best_score:
                best_score = s
                best_pn = pn_r
        if best_pn is not None and best_score >= 0.28:
            out[pn_c] = int(best_pn)
            used_ref.add(int(best_pn))
    return out


def _mappa_codici_gia_presenti(
    attuali_c: List[dict],
    attuali_p: List[dict],
    codici_correnti: Optional[List[dict]],
    used_ref: set[int],
) -> Dict[int, int]:
    """Filoni i cui codici sono ``gia_presente`` non possono essere emersi in seduta."""
    if not isinstance(codici_correnti, list):
        return {}
    by_pn: Dict[int, List[dict]] = {}
    for c in codici_correnti:
        if not isinstance(c, dict):
            continue
        pn = _pn_int(c)
        if pn is None:
            continue
        by_pn.setdefault(pn, []).append(c)

    out: Dict[int, int] = {}
    for prob in attuali_c:
        pn_c = _pn_int(prob)
        if pn_c is None or pn_c in out:
            continue
        codici_pn = by_pn.get(pn_c) or []
        if not codici_pn:
            continue
        if not any(
            str(c.get("stato_temporale") or "").strip().lower() in ("gia_presente", "cronico_baseline")
            for c in codici_pn
            if _codice_stem(c)
        ):
            continue
        reg_c = _estrai_regione(_desc(prob)) or _regione_da_codice(codici_pn[0])
        if not reg_c:
            continue
        cands = [
            _pn_int(p)
            for p in attuali_p
            if _pn_int(p) is not None
            and _pn_int(p) not in used_ref
            and _estrai_regione(_desc(p)) == reg_c
        ]
        if len(cands) >= 1:
            out[pn_c] = int(cands[0])
            used_ref.add(int(cands[0]))
    return out


def costruisci_mappa_problema_n(
    problemi_correnti: List[dict],
    problemi_ref: List[dict],
    *,
    soglia_sim: float = 0.28,
    codici_correnti: Optional[List[dict]] = None,
    codici_ref: Optional[List[dict]] = None,
    assessment_ref: Optional[dict] = None,
) -> Dict[int, int]:
    """
    Ritorna mapping {problema_n_corrente -> problema_n_ref} per problemi sovrapponibili.
    Passi: stesso pn → testo → codici → categorizzazione/regione → codici già presenti.
    """
    attuali_c = [p for p in problemi_correnti or [] if isinstance(p, dict)]
    attuali_p = [p for p in problemi_ref or [] if isinstance(p, dict)]
    if not attuali_c or not attuali_p:
        return {}

    used_ref: set[int] = set()
    out: Dict[int, int] = {}

    for chunk in (
        _mappa_stesso_problema_n(attuali_c, attuali_p, used_ref),
        _mappa_textuale(attuali_c, attuali_p, soglia_sim=soglia_sim, used_ref=used_ref),
        _mappa_da_codici(attuali_c, attuali_p, codici_correnti, codici_ref, used_ref),
        _mappa_da_categorizzazione_e_regione(attuali_c, attuali_p, assessment_ref, used_ref),
        _mappa_codici_gia_presenti(attuali_c, attuali_p, codici_correnti, used_ref),
    ):
        for k, v in chunk.items():
            if k not in out:
                out[k] = v
    return out


def riallinea_problemi_e_codici(
    soap_corrente: dict,
    codici_correnti: Optional[List[dict]],
    soap_ref: Optional[dict],
    *,
    soglia_sim: float = 0.34,
) -> Tuple[dict, Optional[List[dict]]]:
    """
    Se trova sovrapposizioni tra `problemi_clinici` correnti e reference (baseline/precedente),
    riusa i `problema_n` reference e aggiorna anche i codici che li puntano.
    """
    if not isinstance(soap_corrente, dict) or not isinstance(soap_ref, dict):
        return soap_corrente, codici_correnti

    ass_c = soap_corrente.get("assessment")
    ass_r = soap_ref.get("assessment")
    if isinstance(ass_c, str) or isinstance(ass_r, str):
        # non forziamo parse qui; caller può passare già dict
        return soap_corrente, codici_correnti
    if not isinstance(ass_c, dict) or not isinstance(ass_r, dict):
        return soap_corrente, codici_correnti

    pc_c = ass_c.get("problemi_clinici")
    pc_r = ass_r.get("problemi_clinici")
    if not isinstance(pc_c, list) or not isinstance(pc_r, list):
        return soap_corrente, codici_correnti

    pc_c_dicts = [p for p in pc_c if isinstance(p, dict)]
    pc_r_dicts = [p for p in pc_r if isinstance(p, dict)]
    if not pc_c_dicts or not pc_r_dicts:
        return soap_corrente, codici_correnti

    m = costruisci_mappa_problema_n(
        pc_c_dicts,
        pc_r_dicts,
        soglia_sim=soglia_sim,
        assessment_ref=ass_r,
        codici_correnti=codici_correnti,
    )
    if not m:
        return soap_corrente, codici_correnti

    # applica mapping sui problemi clinici
    for p in pc_c_dicts:
        try:
            pn = int(p.get("problema_n"))
        except (TypeError, ValueError):
            continue
        if pn in m:
            p["problema_n_precedente_match"] = pn
            p["problema_n"] = m[pn]

    # applica mapping ai codici
    if isinstance(codici_correnti, list):
        for c in codici_correnti:
            if not isinstance(c, dict):
                continue
            try:
                pn = int(c.get("problema_n"))
            except (TypeError, ValueError):
                continue
            if pn in m:
                c["problema_n_precedente_match"] = pn
                c["problema_n"] = m[pn]

    # riordina problemi per problema_n crescente (stabile)
    try:
        pc_c_dicts.sort(key=lambda x: int(x.get("problema_n")) if x.get("problema_n") is not None else 10**9)
        ass_c["problemi_clinici"] = pc_c_dicts
        soap_corrente["assessment"] = ass_c
    except Exception:
        pass

    return soap_corrente, codici_correnti

