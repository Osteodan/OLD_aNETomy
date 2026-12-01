# -*- coding: utf-8 -*-
"""Andamento Smart: indice di carico da VAS motivo dominante, SCC e PHS."""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

from application.smart.quadro_operativo import _as_dict, _norm_soap


def _f(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, dict):
        val = val.get("score_totale") or val.get("value")
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _parse_codici(raw: Any) -> List[Dict[str, Any]]:
    if isinstance(raw, str) and raw.strip():
        try:
            import json

            raw = json.loads(raw)
        except Exception:
            return []
    if not isinstance(raw, list):
        return []
    return [c for c in raw if isinstance(c, dict)]


def _label_codice(c: Mapping[str, Any]) -> Tuple[str, str]:
    key = str(
        c.get("codice")
        or c.get("codice_icd")
        or c.get("codice_icf")
        or c.get("id")
        or ""
    ).strip()
    lab = str(
        c.get("descrizione")
        or c.get("label")
        or c.get("nome")
        or key
        or "Condizione"
    ).strip()
    lab = " ".join(lab.split())
    if len(lab) > 28:
        lab = lab[:27] + "…"
    if not key:
        key = lab.lower()
    return key, lab


def metrics_from_analisi(an: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """VAS motivo dominante, SCC e PHS da una riga analisi (carico allostatico)."""
    out: Dict[str, Any] = {"vas": None, "scc": None, "phs": None, "codes": []}
    if not an:
        return out
    soap = _norm_soap(an.get("analisi_soap"))
    ass = _as_dict(soap.get("assessment"))
    codes = _parse_codici(an.get("codici_icd"))
    if not codes:
        codes = _parse_codici(ass.get("codici") or soap.get("codici"))

    vas = None
    try:
        from core.metriche_vas_scc import calc_vas_motivo_dominante

        vas = calc_vas_motivo_dominante(codes, soap if isinstance(soap, dict) else None)
    except Exception:
        vas = None

    scc = None
    try:
        from core.metriche_vas_scc import estrai_scc_da_assessment

        scc = estrai_scc_da_assessment(ass)
    except Exception:
        scc = _f(ass.get("scc"))
    if scc is None:
        scc = _f(ass.get("score_complessita"))

    code_pts: List[Dict[str, Any]] = []
    try:
        from core.metriche_vas_scc import TIPO_ATTUALE, classifica_tipo_codice
    except Exception:
        classifica_tipo_codice = None  # type: ignore
        TIPO_ATTUALE = "attuale"

    for c in codes:
        if classifica_tipo_codice is not None:
            try:
                if classifica_tipo_codice(c) != TIPO_ATTUALE:
                    continue
            except Exception:
                pass
        fv = _f(c.get("vas_condizione")) or _f(c.get("vas"))
        if fv is None:
            continue
        fv = max(0.0, min(10.0, round(float(fv), 1)))
        key, lab = _label_codice(c)
        code_pts.append({"key": key, "label": lab, "vas": fv})

    if vas is not None:
        vas = max(0.0, min(10.0, round(float(vas), 1)))
    if scc is not None:
        scc = max(0.0, min(100.0, round(float(scc), 1)))

    phs = _f(ass.get("phs"))
    if phs is None:
        phs = _f(ass.get("vah"))
    if phs is not None:
        phs = max(0.0, min(10.0, round(float(phs), 1)))

    out["vas"] = vas
    out["scc"] = scc
    out["phs"] = phs
    out["codes"] = code_pts
    out["carico"] = carico_da_vas_scc(vas, scc, phs)
    return out


# Carico 0–10: VAS (intensità) + SCC (complessità) + PHS invertito (salute percepita).
# Più alto = più carico; migliora se scende. PHS alto riduce il carico (10 − PHS).
_W_VAS = 0.45
_W_SCC = 0.25
_W_PHS = 0.30


def carico_da_vas_scc(
    vas: Optional[float],
    scc: Optional[float],
    phs: Optional[float] = None,
) -> Optional[float]:
    """Sintesi unica: VAS 0–10, SCC 0–100 (/10), PHS 0–10 invertito."""
    parts: List[Tuple[float, float]] = []
    if vas is not None:
        parts.append((_W_VAS, max(0.0, min(10.0, float(vas)))))
    if scc is not None:
        parts.append((_W_SCC, max(0.0, min(10.0, float(scc) / 10.0))))
    if phs is not None:
        parts.append((_W_PHS, max(0.0, min(10.0, 10.0 - float(phs)))))
    if not parts:
        return None
    wsum = sum(w for w, _ in parts)
    val = sum(w * v for w, v in parts) / wsum
    return max(0.0, min(10.0, round(val, 1)))


def _short_date(s: Any) -> str:
    t = str(s or "").strip()
    if len(t) >= 10 and t[4] == "-" and t[7] == "-":
        return f"{t[8:10]}.{t[5:7]}"
    return t[:8] or "—"


def _fmt_num(val: Optional[float]) -> str:
    if val is None:
        return "—"
    v = float(val)
    if abs(v - round(v)) < 0.05:
        return str(int(round(v)))
    return f"{v:.1f}"


_TREND_WORD = {"down": "in calo", "up": "in aumento", "flat": "stabile"}


def _trend_globale(columns: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if len(columns) < 2:
        return None
    pack = _delta_pack(columns[-1].get("carico"), columns[0].get("carico"))
    if not pack:
        return None
    first_n = columns[0].get("n")
    word = _TREND_WORD.get(pack["dir"], "stabile")
    hint = f"dal n. {first_n}" if first_n is not None else "dal primo"
    return {
        **pack,
        "word": word,
        "hint": hint,
        "label": f"{word} {pack['label']}",
    }


def _delta_pack(curr: Optional[float], prev: Optional[float]) -> Optional[Dict[str, Any]]:
    if curr is None or prev is None:
        return None
    d = round(float(curr) - float(prev), 1)
    if d > 0.05:
        direction = "up"
    elif d < -0.05:
        direction = "down"
    else:
        direction = "flat"
    return {"value": d, "dir": direction, "label": f"{d:+.1f}".replace(".0", "").replace("+-", "-")}


def tono_carico(val: Optional[float]) -> str:
    """Banda cromatica: basso <4, medio <7, alto ≥7."""
    if val is None:
        return "na"
    v = float(val)
    if v < 4.0:
        return "basso"
    if v < 7.0:
        return "medio"
    return "alto"


_TONO_LABEL = {"basso": "leggero", "medio": "moderato", "alto": "elevato", "na": ""}


def _pct(val: Optional[float], vmax: float) -> int:
    if val is None:
        return 0
    return int(round(max(0.0, min(100.0, float(val) / vmax * 100.0))))


def _meters_for(carico: Optional[float]) -> List[Dict[str, Any]]:
    if carico is None:
        return []
    return [
        {
            "key": "carico",
            "label": "Carico allostatico",
            "display": _fmt_num(carico),
            "pct": _pct(carico, 10.0),
        }
    ]


def build_andamento_chart(
    events: List[Mapping[str, Any]],
    analisi_by_colloquio: Mapping[int, Mapping[str, Any]],
) -> Dict[str, Any]:
    """Una scheda per seduta analizzata: unico indice di carico (VAS+SCC)."""
    empty: Dict[str, Any] = {
        "has_data": False,
        "columns": [],
        "n_points": 0,
        "latest": None,
        "delta": {},
    }
    chrono = sorted(
        [e for e in (events or []) if isinstance(e, dict)],
        key=lambda e: (str(e.get("data") or ""), int(e.get("colloquio_id") or 0)),
    )
    if not chrono:
        return empty

    columns: List[Dict[str, Any]] = []
    prev_carico: Optional[float] = None
    for ev in chrono:
        try:
            cid = int(ev.get("colloquio_id"))
        except (TypeError, ValueError):
            continue
        an = analisi_by_colloquio.get(cid) or {}
        m = metrics_from_analisi(an)
        vas = m["vas"]
        scc = m["scc"]
        phs = m.get("phs")
        carico = m.get("carico")
        if carico is None:
            continue
        d_carico = _delta_pack(carico, prev_carico)
        prev_carico = carico
        columns.append(
            {
                "cid": cid,
                "n": ev.get("n"),
                "label": _short_date(ev.get("data")),
                "vas": vas,
                "scc": scc,
                "phs": phs,
                "carico": carico,
                "vas_label": _fmt_num(vas),
                "scc_label": _fmt_num(scc),
                "phs_label": _fmt_num(phs),
                "carico_label": _fmt_num(carico),
                "d_carico": d_carico,
                "tono": tono_carico(carico),
                "tono_label": _TONO_LABEL.get(tono_carico(carico), ""),
                "meters": _meters_for(carico),
                "has_data": True,
            }
        )

    if not columns:
        return empty

    latest = columns[-1]
    fonte_bits = []
    if latest.get("vas") is not None:
        fonte_bits.append(f"VAS motivo dominante {latest.get('vas_label')}")
    if latest.get("scc") is not None:
        fonte_bits.append(f"SCC {latest.get('scc_label')}")
    if latest.get("phs") is not None:
        fonte_bits.append(f"PHS {latest.get('phs_label')}")
    return {
        "has_data": True,
        "n_points": len(columns),
        "columns": columns,
        "latest": {
            "cid": latest["cid"],
            "n": latest.get("n"),
            "label": latest.get("label"),
            "vas": latest.get("vas"),
            "scc": latest.get("scc"),
            "phs": latest.get("phs"),
            "carico": latest.get("carico"),
            "vas_label": latest.get("vas_label"),
            "scc_label": latest.get("scc_label"),
            "phs_label": latest.get("phs_label"),
            "carico_label": latest.get("carico_label"),
            "fonte": " · ".join(fonte_bits),
            "tono": latest.get("tono"),
            "tono_label": latest.get("tono_label"),
        },
        "delta": {
            "carico": latest.get("d_carico"),
        },
        "trend": _trend_globale(columns),
    }
