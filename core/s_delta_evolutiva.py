# -*- coding: utf-8 -*-
"""
Delta evolutivo strutturato tra sedute (dominio → stato).

Evidence-gated sull'inventario corrente + baseline precedente.
Niente citazioni ASR; le voci provengono dall'inventario refined.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_STATI = frozenset(
    {"migliorato", "peggiorato", "invariato", "nuovo", "risolto"}
)

_RX_WS = re.compile(r"\s+")


def _norm(s: str) -> str:
    return _RX_WS.sub(" ", str(s or "").strip().lower())


def _canon_dominio(raw: str) -> str:
    t = _norm(raw)
    if not t:
        return ""
    aliases = (
        ("cervical", "cervicale"),
        ("collo", "cervicale"),
        ("lomb", "lombare"),
        ("schiena", "lombare"),
        ("dorso", "lombare"),
        ("ginocch", "ginocchio"),
        ("spall", "spalla"),
        ("mastic", "masticazione"),
        ("mandibol", "masticazione"),
        ("mascell", "masticazione"),
        ("brux", "masticazione"),
        ("atm", "masticazione"),
        ("voce", "voce"),
        ("lingua", "voce"),
        ("pied", "piede"),
        ("alluce", "piede"),
        ("capsulit", "piede"),
        ("mano", "mano"),
        ("parestes", "mano"),
        ("anca", "anca"),
        ("coxartros", "anca"),
        ("coscia", "coscia"),
        ("crural", "coscia"),
        ("gamba", "coscia"),
    )
    for needle, canon in aliases:
        if needle in t:
            return canon
    return t.split()[0] if t else ""


def _distretti_in_text(text: str) -> Set[str]:
    out: Set[str] = set()
    try:
        from core.step1_evolutivo import _distretti_in_line

        out |= set(_distretti_in_line(text) or set())
    except Exception:
        pass
    low = _norm(text)
    for tok in (
        "cervicale",
        "lombare",
        "ginocchio",
        "spalla",
        "masticazione",
        "voce",
        "piede",
        "mano",
        "anca",
        "coscia",
    ):
        if tok in low or (tok == "coscia" and ("coscia" in low or "crural" in low)):
            out.add(tok)
        elif tok[:5] in low:
            out.add(tok)
    if "pied" in low or "alluce" in low:
        out.add("piede")
    if "atm" in low or "mastic" in low:
        out.add("masticazione")
    return out


def _scrub_voce_breve(line: str, *, max_len: int = 100) -> str:
    """Voce breve senza disfluenze ASR tipiche."""
    t = _RX_WS.sub(" ", str(line or "").strip())
    t = re.sub(r"(?i)\b(?:eh+|uhm+|cio[eè]|tipo|dici|come\s+si\s+chiama)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.;")
    if len(t) > max_len:
        t = t[: max_len - 1].rstrip() + "…"
    return t


def _augment_delta_from_evo_buckets(
    deltas: List[Dict[str, Any]],
    analisi_evolutiva: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Aggiunge domini presenti nei bucket evo ma assenti dall'inventario (voce scrubbata)."""
    if not isinstance(analisi_evolutiva, dict):
        return deltas
    cs = analisi_evolutiva.get("confronto_sintomi")
    if not isinstance(cs, dict):
        return deltas
    have = {str(d.get("dominio") or "") for d in deltas}
    mapping = (
        ("migliorati", "migliorato"),
        ("peggiorati", "peggiorato"),
        ("invariati", "invariato"),
        ("nuovi_emersi", "nuovo"),
    )
    extra: List[Dict[str, Any]] = []
    for key, stato in mapping:
        for line in cs.get(key) or []:
            found = _distretti_in_text(str(line))
            c = _canon_dominio(str(line))
            if c:
                found.add(c)
            for dom in found:
                if not dom or dom in have:
                    continue
                have.add(dom)
                extra.append(
                    {
                        "dominio": dom,
                        "stato": stato,
                        "lato_corrente": "",
                        "lato_precedente": "",
                        "voce": _scrub_voce_breve(str(line)),
                        "vas_prima": None,
                        "vas_dopo": None,
                        "offset_grezzo": None,
                        "fase": None,
                        "tempo_attestato": None,
                        "cambio_lateralita": False,
                    }
                )
    return list(deltas) + extra


def _lato_of(sym: Dict[str, Any]) -> str:
    lat = _norm(str(sym.get("lato") or ""))
    if lat in ("destra", "dx", "destro"):
        return "destra"
    if lat in ("sinistra", "sx", "sinistro"):
        return "sinistra"
    if "bilater" in lat:
        return "bilaterale"
    blob = _norm(
        " ".join(
            str(sym.get(k) or "")
            for k in ("voce_paziente", "terminologia_clinica", "dominio")
        )
    )
    if re.search(r"\b(?:destr[oaie]|\bdx\b)\b", blob) and not re.search(
        r"\b(?:sinistr|\bsx\b)\b", blob
    ):
        return "destra"
    if re.search(r"\b(?:sinistr[oaie]|\bsx\b)\b", blob) and not re.search(
        r"\b(?:destr|\bdx\b)\b", blob
    ):
        return "sinistra"
    return ""


def _body(sym: Dict[str, Any]) -> str:
    for k in ("terminologia_clinica", "voce_paziente"):
        t = _RX_WS.sub(" ", str(sym.get(k) or "").strip())
        if t:
            return t
    return ""


def _dominio_of(sym: Dict[str, Any]) -> str:
    d = _canon_dominio(str(sym.get("dominio") or ""))
    if d:
        return d
    return next(iter(_distretti_in_text(_body(sym) + " " + str(sym.get("dominio") or ""))), "")


def _sintomi_from_previous(
    previous_soap: Optional[Dict[str, Any]],
    previous_baseline: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Inventario minimo della seduta precedente (normalized o linee baseline)."""
    rows: List[Dict[str, Any]] = []
    if isinstance(previous_soap, dict):
        n = previous_soap.get("_step1_normalized")
        if isinstance(n, dict):
            for s in n.get("sintomi_attuali") or []:
                if isinstance(s, dict):
                    rows.append(dict(s))
        if not rows:
            sub = previous_soap.get("subjective")
            if isinstance(sub, dict):
                ds = str(sub.get("descrizione_sintomi") or "")
                for dom in _distretti_in_text(ds):
                    rows.append(
                        {
                            "dominio": dom.title(),
                            "voce_paziente": dom,
                            "lato": "",
                        }
                    )
    if not rows and isinstance(previous_baseline, dict):
        estr = previous_baseline.get("estratto_strutturato")
        if isinstance(estr, dict):
            for line in estr.get("sintomi_attuali") or []:
                t = str(line or "").strip()
                if not t:
                    continue
                doms = _distretti_in_text(t)
                dom = next(iter(doms), "")
                rows.append(
                    {
                        "dominio": (dom or "sintomo").title(),
                        "voce_paziente": t,
                        "lato": "",
                    }
                )
    return rows


def _stato_from_evo_buckets(
    dominio: str, analisi_evolutiva: Optional[Dict[str, Any]]
) -> Optional[str]:
    """Hint stato dai bucket LLM, solo se il dominio compare (no paste ASR)."""
    if not isinstance(analisi_evolutiva, dict) or not dominio:
        return None
    cs = analisi_evolutiva.get("confronto_sintomi")
    if not isinstance(cs, dict):
        return None
    mapping = (
        ("migliorati", "migliorato"),
        ("peggiorati", "peggiorato"),
        ("invariati", "invariato"),
        ("nuovi_emersi", "nuovo"),
    )
    for key, stato in mapping:
        for line in cs.get(key) or []:
            if dominio in _distretti_in_text(str(line)):
                return stato
    return None


def _stato_from_voce(voce: str) -> Optional[str]:
    t = _norm(voce)
    if not t:
        return None
    if re.search(r"\bnon\s+peggior|\bnon\s+miglior", t):
        return "invariato"
    if re.search(r"\bpeggior\w*", t):
        return "peggiorato"
    if re.search(
        r"\b(?:miglior\w*|attenuat\w*|meglio|meno\s+(?:dolor|fastid)|risolt\w*)\b",
        t,
    ):
        return "migliorato"
    if re.search(r"\b(?:invariat\w*|persiste|stabile|resta|come\s+prima)\b", t):
        return "invariato"
    return None


def build_delta_domini(
    current_sintomi: Sequence[Dict[str, Any]],
    *,
    previous_soap: Optional[Dict[str, Any]] = None,
    previous_baseline: Optional[Dict[str, Any]] = None,
    analisi_evolutiva: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Costruisce lista delta per dominio.

    Campi: dominio, stato, lato_corrente, lato_precedente, voce,
    vas_prima, vas_dopo, offset_grezzo, fase, tempo_attestato, cambio_lateralita.
    """
    curr = [s for s in (current_sintomi or []) if isinstance(s, dict)]
    prev_rows = _sintomi_from_previous(previous_soap, previous_baseline)

    prev_by_dom: Dict[str, Dict[str, Any]] = {}
    for s in prev_rows:
        d = _dominio_of(s)
        if d and d not in prev_by_dom:
            prev_by_dom[d] = s

    curr_by_dom: Dict[str, Dict[str, Any]] = {}
    for s in curr:
        d = _dominio_of(s)
        if not d:
            continue
        # Preferisci voce più ricca
        prev = curr_by_dom.get(d)
        if prev is None or len(_body(s)) > len(_body(prev)):
            curr_by_dom[d] = s

    deltas: List[Dict[str, Any]] = []
    seen: Set[str] = set()

    for dom, sym in curr_by_dom.items():
        seen.add(dom)
        lato_c = _lato_of(sym)
        prev_sym = prev_by_dom.get(dom)
        lato_p = _lato_of(prev_sym) if isinstance(prev_sym, dict) else ""
        voce = _body(sym)

        if prev_sym is None and not prev_by_dom:
            # Nessuna baseline → non inventare «nuovo»; tratta come attuale
            stato = _stato_from_voce(voce) or _stato_from_evo_buckets(
                dom, analisi_evolutiva
            ) or "invariato"
        elif prev_sym is None:
            stato = "nuovo"
        else:
            stato = (
                _stato_from_voce(voce)
                or _stato_from_evo_buckets(dom, analisi_evolutiva)
                or "invariato"
            )
        if stato not in _STATI:
            stato = "invariato"

        row: Dict[str, Any] = {
            "dominio": dom,
            "stato": stato,
            "lato_corrente": lato_c,
            "lato_precedente": lato_p,
            "voce": voce,
            "vas_prima": None,
            "vas_dopo": None,
            "offset_grezzo": sym.get("offset_grezzo"),
            "fase": sym.get("fase"),
            "tempo_attestato": sym.get("tempo_attestato"),
            "cambio_lateralita": bool(
                lato_c and lato_p and lato_c != lato_p
            ),
        }
        deltas.append(row)

    # Domini solo in baseline → risolto (se baseline esisteva)
    if prev_by_dom:
        for dom, prev_sym in prev_by_dom.items():
            if dom in seen:
                continue
            deltas.append(
                {
                    "dominio": dom,
                    "stato": "risolto",
                    "lato_corrente": "",
                    "lato_precedente": _lato_of(prev_sym),
                    "voce": _body(prev_sym) or dom,
                    "vas_prima": None,
                    "vas_dopo": None,
                    "offset_grezzo": None,
                    "fase": None,
                    "tempo_attestato": None,
                    "cambio_lateralita": False,
                }
            )

    def _sort_key(r: Dict[str, Any]) -> Tuple[int, int, str]:
        order = {
            "peggiorato": 0,
            "nuovo": 1,
            "migliorato": 2,
            "invariato": 3,
            "risolto": 4,
        }
        try:
            off = int(r["offset_grezzo"]) if r.get("offset_grezzo") is not None else 10**9
        except (TypeError, ValueError):
            off = 10**9
        return (order.get(str(r.get("stato")), 9), off, str(r.get("dominio") or ""))

    deltas.sort(key=_sort_key)
    deltas = _augment_delta_from_evo_buckets(deltas, analisi_evolutiva)
    deltas.sort(key=_sort_key)
    return deltas


def fingerprint_delta(delta: Sequence[Dict[str, Any]]) -> str:
    """Fingerprint stabile per hash compose evolutiva."""
    import hashlib
    import json

    rows = []
    for d in delta or []:
        if not isinstance(d, dict):
            continue
        rows.append(
            {
                "d": str(d.get("dominio") or ""),
                "s": str(d.get("stato") or ""),
                "lc": str(d.get("lato_corrente") or ""),
                "lp": str(d.get("lato_precedente") or ""),
                "cl": bool(d.get("cambio_lateralita")),
            }
        )
    rows.sort(key=lambda x: (x["d"], x["s"]))
    return hashlib.sha256(
        json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:16]


def evoluzione_seduta_from_delta(
    delta: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Struttura leggibile per assessment (niente dump di citazioni ASR).

    Sostituisce il dict grezzo ``{'migliorati': [...ASR...]}``.
    """
    buckets: Dict[str, List[str]] = {
        "migliorati": [],
        "peggiorati": [],
        "invariati": [],
        "nuovi": [],
        "risolti": [],
    }
    map_stato = {
        "migliorato": "migliorati",
        "peggiorato": "peggiorati",
        "invariato": "invariati",
        "nuovo": "nuovi",
        "risolto": "risolti",
    }
    for d in delta or []:
        if not isinstance(d, dict):
            continue
        dom = str(d.get("dominio") or "").strip()
        if not dom:
            continue
        stato = str(d.get("stato") or "")
        lato = str(d.get("lato_corrente") or d.get("lato_precedente") or "").strip()
        label = f"{dom} {lato}".strip() if lato else dom
        if d.get("cambio_lateralita"):
            lp = str(d.get("lato_precedente") or "")
            lc = str(d.get("lato_corrente") or "")
            label = f"{dom} (lato {lp}→{lc})"
        key = map_stato.get(stato)
        if key:
            buckets[key].append(label)

    n_mig = len(buckets["migliorati"])
    n_peg = len(buckets["peggiorati"])
    if n_mig > n_peg and n_mig:
        andamento = "miglioramento"
    elif n_peg > n_mig and n_peg:
        andamento = "peggioramento"
    elif n_mig and n_peg:
        andamento = "misto"
    else:
        andamento = "stabile"

    return {
        "migliorati": buckets["migliorati"],
        "peggiorati": buckets["peggiorati"],
        "invariati": buckets["invariati"],
        "nuovi": buckets["nuovi"],
        "risolti": buckets["risolti"],
        "andamento_globale": andamento,
    }
