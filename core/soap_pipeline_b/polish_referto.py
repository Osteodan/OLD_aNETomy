# -*- coding: utf-8 -*-
"""
Polish referto post Pipeline B (non riscrive ``descrizione_sintomi``).

Rimuove tag ASR, dialogo terapista e dump grezzo da storia / O / A / P.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_SPEAKER_TAG = re.compile(
    r"\s*\[\s*(?:paziente|terapista|medico|operatore|clinico)\s*\]\s*",
    re.I,
)
_RX_TERAPISTA_LINE = re.compile(
    r"(?i)^\s*(?:[-•*]\s*)?(?:terapista|operatore|clinico)\s*:\s*"
)
_RX_DIALOG_PLAN = re.compile(
    r"(?i)\b("
    r"ti spiego|ti mander|buttami|fai conto|come vedi|adesso\s+ti\s+"
    r"|facciamo un['']altra misurazione|ti mando degli esercizi"
    r")\b"
)
_RX_LIST_REPR = re.compile(r"""^\s*\[(?:\s*['\"].*['\"]\s*,?\s*)+\]\s*$""")
_RX_QUOTE_JUNK = re.compile(r"(?i)^(?:e\s+)?sentita\s+")


def strip_speaker_tags(text: str) -> str:
    t = str(text or "")
    if not t:
        return t
    t = _RX_SPEAKER_TAG.sub(" ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\s+\n", "\n", t)
    return t.strip()


def _is_therapist_dump_line(line: str) -> bool:
    s = str(line or "").strip()
    if len(s) < 8:
        return False
    if _RX_TERAPISTA_LINE.match(s):
        return True
    if _RX_SPEAKER_TAG.search(s):
        return True
    if _RX_DIALOG_PLAN.search(s):
        return True
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(s):
            return True
    except Exception:
        pass
    # Frammenti ASR tipici in osservazioni
    if re.search(r"(?i)\b(quanta mollato|migliore recensione|distruzione finiscono)\b", s):
        return True
    return False


def _clean_list_field(val: Any) -> Any:
    if isinstance(val, list):
        out: List[Any] = []
        for item in val:
            if isinstance(item, str):
                t = strip_speaker_tags(item)
                if not t or _is_therapist_dump_line(t):
                    continue
                if _RX_LIST_REPR.match(t):
                    continue
                out.append(t)
            else:
                out.append(item)
        return out
    if isinstance(val, str):
        t = strip_speaker_tags(val)
        if _is_therapist_dump_line(t) or _RX_LIST_REPR.match(t):
            return ""
        # Lista serializzata come stringa unica
        if t.startswith("[") and ("'," in t or '",' in t):
            return ""
        return t
    return val


def _clean_assessment(ass: Dict[str, Any]) -> Dict[str, Any]:
    for key in (
        "osservazioni_generiche",
        "osservazioni_specifiche",
        "ipotesi_diagnostiche",
        "trend_evolutivo",
        "sintesi_clinica",
        "filo_rosso",
        "quadro_clinico",
    ):
        if key in ass:
            ass[key] = _clean_list_field(ass.get(key))
    # sintesi_blocchi / visione_integrata
    vi = ass.get("visione_integrata")
    if isinstance(vi, dict):
        blocchi = vi.get("sintesi_blocchi")
        if isinstance(blocchi, list):
            nuovi = []
            for b in blocchi:
                if not isinstance(b, dict):
                    continue
                bb = dict(b)
                txt = bb.get("testo")
                if isinstance(txt, str):
                    t = strip_speaker_tags(txt)
                    if _is_therapist_dump_line(t):
                        continue
                    bb["testo"] = t
                nuovi.append(bb)
            vi["sintesi_blocchi"] = nuovi
            ass["visione_integrata"] = vi
    return ass


def _clean_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    for key in (
        "raccomandazioni_immediate",
        "obiettivi_terapeutici",
        "follow_up",
        "esercizi_assegnati",
        "indicazioni",
    ):
        if key not in plan:
            continue
        val = plan.get(key)
        if isinstance(val, list):
            plan[key] = [
                strip_speaker_tags(str(x))
                for x in val
                if str(x).strip() and not _is_therapist_dump_line(str(x))
            ]
        elif isinstance(val, str):
            t = strip_speaker_tags(val)
            plan[key] = "" if _is_therapist_dump_line(t) else t
    return plan


def _clean_objective(obj: Dict[str, Any]) -> Dict[str, Any]:
    for key in (
        "segni_clinici",
        "limitazioni_funzionali",
        "fattori_rischio",
        "osservazioni_esame",
    ):
        if key in obj:
            obj[key] = _clean_list_field(obj.get(key))
    return obj


def _clean_subjective_non_s(sub: Dict[str, Any]) -> Dict[str, Any]:
    """Pulisce storia/fattori; su S solo strip tag (nessuna ricucitura)."""
    for key in (
        "storia_clinica",
        "fattori_aggravanti",
        "fattori_allevianti",
        "medicazioni_attuali",
        "motivo_consulto",
    ):
        val = sub.get(key)
        if isinstance(val, str) and val.strip():
            t = strip_speaker_tags(val)
            # Se la storia è dump terapista, svuota il pezzo dumpy
            if key == "storia_clinica" and _is_therapist_dump_line(t):
                # prova a tenere solo frasi non dump — preserva newline (box anamnesi)
                parts = re.split(r"(?<=[.!?])\s+|\n+", t)
                kept = [p for p in parts if p.strip() and not _is_therapist_dump_line(p)]
                t = "\n".join(kept).strip()
            sub[key] = t
        elif isinstance(val, list):
            sub[key] = _clean_list_field(val)
    ds = sub.get("descrizione_sintomi")
    if isinstance(ds, str) and ds.strip():
        # Solo tag ASR — non organizza/raffina (Pipeline B)
        sub["descrizione_sintomi"] = strip_speaker_tags(ds)
    return sub


def polish_soap_after_pipeline_b(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Post-process sicuro con B attiva: toglie ASR/dialogo da O/A/P/storia.
    Non riscrive la prosa clinica di S oltre allo strip dei tag.
    """
    if not isinstance(soap, dict):
        return soap or {}
    out = soap
    sub = out.get("subjective")
    if isinstance(sub, dict):
        out["subjective"] = _clean_subjective_non_s(dict(sub))
    obj = out.get("objective")
    if isinstance(obj, dict):
        out["objective"] = _clean_objective(dict(obj))
    ass = out.get("assessment")
    if isinstance(ass, dict):
        out["assessment"] = _clean_assessment(dict(ass))
    plan = out.get("plan")
    if isinstance(plan, dict):
        out["plan"] = _clean_plan(dict(plan))
    out["_soap_pipeline_b_polished"] = True
    return out
