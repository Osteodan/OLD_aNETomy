# -*- coding: utf-8 -*-
"""Step2 EC — compilazione deterministica SOAP da extract (no LLM).

``descrizione_sintomi`` è di proprietà della Pipeline B (LLM extract→compile);
qui resta solo stub vuoto + storia/fattori/O/A/P.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Set


_RX_DUP_SPACE = re.compile(r"\s{2,}")


def _norm_key(s: str) -> str:
    t = _RX_DUP_SPACE.sub(" ", str(s or "").strip().lower())
    t = re.sub(r"[^\wàèéìòù\s]+", " ", t, flags=re.I)
    return _RX_DUP_SPACE.sub(" ", t).strip()


def _ensure_period(s: str) -> str:
    t = (s or "").strip()
    if not t:
        return ""
    if not t.endswith((".", "!", "?")):
        t += "."
    return t


def compile_descrizione_sintomi(extract: Dict[str, Any]) -> str:
    """Stub: prosa S scritta solo da Pipeline B (``core.soap_pipeline_b``)."""
    return ""


_RX_FARMACO_PRESCRITTIVO = re.compile(
    r"(?i)\b("
    r"tachipirin\w*|paracetamol\w*|ibuprofen\w*|ketoprofen\w*|"
    r"fans|antinfiammator\w*|aspir\w*|augmentin\w*|antibiot\w*"
    r")\b"
)


def _normalizza_consiglio_farmaco(testo: str) -> str:
    """Non prescrivere farmaci: consiglio di consultare il medico."""
    t = str(testo or "").strip()
    if not t:
        return ""
    if not _RX_FARMACO_PRESCRITTIVO.search(t):
        return t
    return (
        "Consiglio di consultare il medico curante per eventuale copertura "
        "analgesica/antinfiammatoria, se indicata."
    )


def _normalizza_voci_farmaco(voci: List[str]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for v in voci:
        n = _normalizza_consiglio_farmaco(str(v or "").strip())
        if not n:
            continue
        k = _norm_key(n)
        if k in seen:
            continue
        seen.add(k)
        out.append(n)
    return out


def _apr_stem_key(text: str) -> str:
    """Chiave APR: togli bullet/punteggiatura e lateralità debole per collassare gemelli nudi."""
    t = _norm_key(re.sub(r"^[-•*]\s*", "", str(text or "")))
    t = t.rstrip(" .;,:")
    t = re.sub(
        r"\b(sinistr[oa]|destr[oa]|bilaterale|sx|dx)\b",
        "",
        t,
    )
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\bdel\b|\bdella\b|\bdello\b|\bdei\b|\bdelle\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _apr_has_lato(text: str) -> bool:
    return bool(re.search(r"(?i)\b(sinistr[oa]|destr[oa]|sx|dx)\b", str(text or "")))


def compile_storia_clinica(extract: Dict[str, Any]) -> str:
    s = (extract or {}).get("S") if isinstance(extract, dict) else {}
    if not isinstance(s, dict):
        return ""
    bullets: List[str] = []
    seen: Set[str] = set()
    seen_stem: Set[str] = set()
    for a in s.get("apr") or []:
        t = str(a).strip()
        if not t:
            continue
        key = _norm_key(t).rstrip(" .;,:")
        stem = _apr_stem_key(t)
        if key in seen:
            continue
        # Collassa solo stub nudi ripetuti («Patologia ginocchio»×2); tiene sx/dx distinti
        if stem and stem in seen_stem and not _apr_has_lato(t):
            continue
        seen.add(key)
        if stem:
            seen_stem.add(stem)
        if not t.startswith("-"):
            t = f"- {t}"
        bullets.append(_ensure_period(t))
    for f in s.get("farmaci") or []:
        t = str(f).strip()
        if not t:
            continue
        key = _norm_key(f"farmaco {t}")
        if key in seen:
            continue
        seen.add(key)
        line = f"- Terapia farmacologica: {t}"
        bullets.append(_ensure_period(line))
    return "\n".join(bullets).strip()


def _fattori_lines(items: List[Dict[str, str]]) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for it in items or []:
        if not isinstance(it, dict):
            continue
        testo = str(it.get("testo") or "").strip()
        if not testo:
            continue
        key = _norm_key(testo)
        if key in seen:
            continue
        seen.add(key)
        dom = str(it.get("dominio") or "").strip()
        if dom:
            line = f"- {dom}: {testo}"
        else:
            line = f"- {testo}"
        out.append(_ensure_period(line))
    return out


def compile_soap_from_extract(extract: Dict[str, Any]) -> Dict[str, Any]:
    """SOAP analisi_soap da extract EC (deterministico)."""
    s = (extract or {}).get("S") if isinstance((extract or {}).get("S"), dict) else {}
    o = (extract or {}).get("O") if isinstance((extract or {}).get("O"), dict) else {}
    a = (extract or {}).get("A") if isinstance((extract or {}).get("A"), dict) else {}
    p = (extract or {}).get("P") if isinstance((extract or {}).get("P"), dict) else {}

    desc = compile_descrizione_sintomi(extract)
    storia = compile_storia_clinica(extract)
    agg = _fattori_lines(s.get("fattori_aggravanti") or [])
    allv = _fattori_lines(s.get("fattori_allevianti") or [])

    palp = [str(x).strip() for x in (o.get("palpazione") or []) if str(x).strip()]
    funz = [str(x).strip() for x in (o.get("funzionale") or []) if str(x).strip()]
    # Scrub ASR / mismatch Distretto + dedupe cross-sezione O
    try:
        from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

        palp = scrub_righe_esame_dialogo(palp)
        funz = scrub_righe_esame_dialogo(funz)
    except Exception:
        pass
    seen_o: Set[str] = set()
    palp_d: List[str] = []
    for x in palp:
        k = _norm_key(x)
        if not k or k in seen_o:
            continue
        seen_o.add(k)
        palp_d.append(x)
    funz_d: List[str] = []
    for x in funz:
        k = _norm_key(x)
        if not k or k in seen_o:
            continue
        # near-dup vs palpazione
        if any(
            len(k) >= 20 and (k in sk or sk in k)
            for sk in seen_o
            if len(sk) >= 20
        ):
            continue
        seen_o.add(k)
        funz_d.append(x)
    palp, funz = palp_d, funz_d
    lim_txt = "\n".join(f"- {x}" for x in funz) if funz else ""
    try:
        from core.soap_output_polish import compatta_limitazioni_funzionali

        lim_txt = compatta_limitazioni_funzionali(lim_txt, obs=palp) or lim_txt
    except Exception:
        pass
    filoni = [str(x).strip() for x in (a.get("filoni") or []) if str(x).strip()]
    incertezze = [str(x).strip() for x in (a.get("incertezze") or []) if str(x).strip()]

    soap: Dict[str, Any] = {
        "subjective": {
            "descrizione_sintomi": desc,
            "storia_clinica": storia,
            "fattori_aggravanti": agg,
            "fattori_allevianti": allv,
        },
        "objective": {
            "osservazioni_esame": palp,
            "limitazioni_funzionali": lim_txt,
            "segni_clinici": "",
            "disfunzioni_somatiche": [],
            "trigger_points": [],
        },
        "assessment": {
            "ipotesi_diagnostiche": filoni,
            "osservazioni_specifiche": incertezze,
            "osservazioni_generiche": [],
            "problemi_clinici": [],
            "categorizzazione_sintomi": {"risolti": [], "persistenti": [], "nuovi": []},
        },
        "plan": {
            "raccomandazioni_immediate": [
                str(x).strip() for x in (p.get("in_seduta") or []) if str(x).strip()
            ],
            # Fase A Plan P: autocura resta in esercizi_autocura; non in mattonella.
            "terapie_prescritte": [],
            "esercizi_autocura": [
                str(x).strip() for x in (p.get("autocura") or []) if str(x).strip()
            ],
            "monitoraggio_followup": [
                str(x).strip() for x in (p.get("followup") or []) if str(x).strip()
            ],
            "monitoraggio": "; ".join(
                str(x).strip() for x in (p.get("followup") or []) if str(x).strip()
            ),
            "esami_consigliati": [],
            "farmaci_post_seduta": _normalizza_voci_farmaco(
                [str(x).strip() for x in (p.get("farmaci_post") or []) if str(x).strip()]
            ),
            "interventi_in_seduta": _normalizza_voci_farmaco(
                [
                    str(x).strip()
                    for x in (p.get("in_seduta") or [])
                    if str(x).strip()
                ]
            ),
        },
        "_soap_pipeline_ec": True,
        "_soap_lock_ec": True,
        "_soap_lock_operatore_sintomi": True,
    }
    return soap


def compile_narrativa_pulito(extract: Dict[str, Any]) -> str:
    """Testo organizzato leggibile (bozza Step1 UI) da extract."""
    soap = compile_soap_from_extract(extract)
    sub = soap.get("subjective") or {}
    obj = soap.get("objective") or {}
    ass = soap.get("assessment") or {}
    plan = soap.get("plan") or {}
    parts: List[str] = ["ANAMNESI (Soggettivo):"]
    if sub.get("storia_clinica"):
        parts.append("Anamnesi:")
        parts.append(str(sub["storia_clinica"]))
    if sub.get("descrizione_sintomi"):
        parts.append("Sintomi riferiti:")
        parts.append(str(sub["descrizione_sintomi"]))
    parts.append("")
    parts.append("OBIETTIVO (se eseguito):")
    if obj.get("osservazioni_esame"):
        parts.append("Palpazione TART:")
        for x in obj["osservazioni_esame"]:
            parts.append(f"- {x}")
    if obj.get("limitazioni_funzionali"):
        parts.append("Valutazione funzionale:")
        parts.append(str(obj["limitazioni_funzionali"]))
    parts.append("")
    parts.append("VALUTAZIONE EVOLUTIVA DELLO STATO CLINICO / ASSESSMENT:")
    for h in ass.get("ipotesi_diagnostiche") or []:
        parts.append(f"- {h}")
    parts.append("")
    parts.append("PLAN:")
    for r in plan.get("raccomandazioni_immediate") or []:
        parts.append(f"- {r}")
    for t in plan.get("terapie_prescritte") or []:
        parts.append(f"- {t}")
    if plan.get("monitoraggio"):
        parts.append(f"- {plan['monitoraggio']}")
    return "\n".join(parts).strip()


def merge_extract_into_soap(soap: Dict[str, Any], extract: Dict[str, Any]) -> Dict[str, Any]:
    """Sovrascrive S/O/A/P dalla compile EC; preserva DS/trigger e arricchisce O."""
    compiled = compile_soap_from_extract(extract)
    out = dict(soap) if isinstance(soap, dict) else {}
    prev_obj = out.get("objective") if isinstance(out.get("objective"), dict) else {}
    for key in ("subjective", "assessment", "plan"):
        if key in compiled:
            out[key] = compiled[key]
    new_obj = compiled.get("objective") if isinstance(compiled.get("objective"), dict) else {}
    obj = dict(new_obj or {})
    if isinstance(prev_obj, dict):
        prev_ds = prev_obj.get("disfunzioni_somatiche")
        if isinstance(prev_ds, list) and prev_ds:
            obj["disfunzioni_somatiche"] = prev_ds
        prev_tp = prev_obj.get("trigger_points")
        if isinstance(prev_tp, list) and prev_tp:
            obj["trigger_points"] = prev_tp
        prev_oxe = prev_obj.get("osservazioni_esame")
        cur_oxe = obj.get("osservazioni_esame")
        merged_oxe: List[str] = []
        seen: Set[str] = set()
        for src in (cur_oxe, prev_oxe):
            items = src if isinstance(src, list) else ([src] if isinstance(src, str) and src.strip() else [])
            for x in items:
                t = str(x or "").strip()
                if not t:
                    continue
                k = _norm_key(t)
                if k in seen:
                    continue
                seen.add(k)
                merged_oxe.append(t)
        if merged_oxe:
            obj["osservazioni_esame"] = merged_oxe
        if prev_obj.get("segni_clinici") and not obj.get("segni_clinici"):
            obj["segni_clinici"] = prev_obj.get("segni_clinici")
    out["objective"] = obj
    out["_soap_pipeline_ec"] = True
    out["_soap_lock_ec"] = True
    out["_soap_lock_operatore_sintomi"] = True
    out["_soap_pipeline_ec_extract"] = extract
    return out
