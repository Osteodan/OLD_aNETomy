# -*- coding: utf-8 -*-
"""Schema fatti atomici per Pipeline B (non frammenti di prosa)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

FACT_TYPES = frozenset(
    {
        "sintomo",
        "anamnesi_remota",
        "contesto_vita",
        "terapia_in_corso",
        "red_flag",
        "fattore_aggravante",
        "fattore_alleviante",
    }
)
SPEAKERS = frozenset({"paziente", "terapista", "incerto"})
ROLES = frozenset({"primario", "associato", "secondario"})
ATTRIBUZIONI = frozenset({"paziente_esplicita", "assente"})

_RX_NON_ALNUM = re.compile(r"[^a-z0-9àèéìòù]+", re.I)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _norm_alnum(s: str) -> str:
    t = _norm_ws(s).lower()
    return _RX_NON_ALNUM.sub("", t)


def normalize_fact(raw: Any, *, idx: int = 0) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    tipo = str(raw.get("tipo") or "sintomo").strip().lower()
    if tipo not in FACT_TYPES:
        tipo = "sintomo"
    speaker = str(raw.get("speaker") or "paziente").strip().lower()
    if speaker not in SPEAKERS:
        speaker = "incerto"
    ruolo = str(raw.get("ruolo") or "associato").strip().lower()
    if ruolo not in ROLES:
        ruolo = "associato"
    quote = _norm_ws(raw.get("quote") or "")
    if len(quote) < 8:
        return None
    # Vietato mettere prosa incompleta come "valore"
    label = _norm_ws(raw.get("label") or raw.get("valore") or "")
    if not label:
        label = quote[:120]
    # Scarta pezzi chiaramente tronchi (finiscono con prep/articolo)
    if re.search(r"(?i)\b(?:di|del|della|un|una|il|la|come|se)\s*[.…]?\s*$", label):
        return None
    fid = str(raw.get("id") or f"f{idx+1:03d}")
    out: Dict[str, Any] = {
        "id": fid,
        "tipo": tipo,
        "ruolo": ruolo,
        "speaker": speaker,
        "label": label,
        "quote": quote,
        "distretto": _norm_ws(raw.get("distretto") or "") or None,
        "lateralita": _norm_ws(raw.get("lateralita") or "") or None,
        "qualita": _norm_ws(raw.get("qualita") or "") or None,
        "intensita": raw.get("intensita"),
        "andamento": _norm_ws(raw.get("andamento") or "") or None,
        "durata": _norm_ws(raw.get("durata") or "") or None,
        "certezza": str(raw.get("certezza") or "certa").lower(),
    }
    attr = str(raw.get("attribuzione_causale") or "").strip().lower()
    if attr in ATTRIBUZIONI:
        out["attribuzione_causale"] = attr
    # Rimuovi None
    return {k: v for k, v in out.items() if v is not None and v != ""}


def _quote_in_grezzo(quote: str, grezzo_norm: str, grezzo_alnum: str, *, min_ratio: float) -> str:
    """Ritorna '' | 'exact' | 'partial' | 'alnum' | 'token'."""
    q = _norm_ws(quote).lower()
    if len(q) < 8:
        return ""
    if q in grezzo_norm:
        return "exact"
    stem = q[: max(12, int(len(q) * min_ratio))]
    if stem and stem in grezzo_norm:
        return "partial"
    qa = _norm_alnum(q)
    if len(qa) >= 12 and qa in grezzo_alnum:
        return "alnum"
    # overlap tokeni significativi (≥3 token lunghi ≥4 char tutti presenti)
    toks = [t for t in re.findall(r"[a-zàèéìòù0-9]{4,}", q) if t]
    if len(toks) >= 3:
        hits = sum(1 for t in toks if t in grezzo_norm)
        if hits >= max(3, int(len(toks) * 0.7)):
            return "token"
    return ""


def validate_facts_against_grezzo(
    facts: List[Dict[str, Any]],
    grezzo: str,
    *,
    min_ratio: float = 0.55,
    soft: bool = False,
) -> List[Dict[str, Any]]:
    """
    Mantiene fatti con quote ritrovabile nel grezzo.

    ``soft=True``: se lo strict è vuoto, tiene fatti con label clinica ≥12 char
    (quote_match=soft) — evita B=0 fatti per parafrasi ASR.
    """
    g = _norm_ws(grezzo).lower()
    if len(g) < 40:
        return []
    g_alnum = _norm_alnum(g)
    ok: List[Dict[str, Any]] = []
    for f in facts:
        q = str(f.get("quote") or "")
        kind = _quote_in_grezzo(q, g, g_alnum, min_ratio=min_ratio)
        if not kind:
            continue
        f2 = dict(f)
        f2["verificata"] = True
        if kind != "exact":
            f2["quote_match"] = kind
        ok.append(f2)
    if ok or not soft:
        return ok
    # Soft fallback: label utilizzabile, speaker paziente/incerto
    soft_ok: List[Dict[str, Any]] = []
    for f in facts:
        lab = _norm_ws(f.get("label") or "")
        if len(lab) < 12:
            continue
        if f.get("speaker") not in ("paziente", "incerto", None):
            continue
        if f.get("tipo") not in (
            "sintomo",
            "fattore_aggravante",
            "fattore_alleviante",
            "contesto_vita",
            "red_flag",
            "anamnesi_remota",
            "terapia_in_corso",
        ):
            continue
        f2 = dict(f)
        f2["verificata"] = False
        f2["quote_match"] = "soft"
        soft_ok.append(f2)
    return soft_ok


def parse_facts_payload(raw: Any) -> List[Dict[str, Any]]:
    data = raw
    if isinstance(raw, str):
        import json

        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
            text = re.sub(r"\s*```$", "", text)
        # Estrai blocco JSON se il modello ha preambolo
        if not text.startswith("{") and not text.startswith("["):
            m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
            if m:
                text = m.group(1)
        try:
            data = json.loads(text)
        except Exception:
            try:
                from json_repair import repair_json

                data = json.loads(repair_json(text))
            except Exception:
                return []
    if isinstance(data, dict):
        items = data.get("fatti") or data.get("osservazioni") or data.get("facts") or []
    elif isinstance(data, list):
        items = data
    else:
        return []
    out: List[Dict[str, Any]] = []
    for i, it in enumerate(items):
        f = normalize_fact(it, idx=i)
        if f:
            out.append(f)
    return out
