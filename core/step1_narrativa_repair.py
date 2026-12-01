# -*- coding: utf-8 -*-
"""
Riparazione deterministica narrativa Step 1 post-LLM / post-enrich.

- Scarta artefatti dialogici (meta-discorso ASR, «no no», definizioni).
- Sposta antropometria (altezza/peso/BMI) in Obiettivo — Valutazione funzionale.
- Ricostruisce `narrativa_clinica_estratta` da blocchi ripuliti + facts.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import (
    _PLACEHOLDER_TRASCRIZIONE,
    _RX_VITALS,
    normalize_step1_fact_meta,
    synthesize_narrativa_from_parsed_step1,
)
from core.step1_soggettivo_split import (
    is_step1_section_placeholder,
    split_anamnesi_sintomi_bullets,
)

_RX_DIALOGUE_GARBAGE = re.compile(
    r"(?i)(?:"
    r"\bno\s+no\b|"
    r"non\s+è\s+una\s+commozione|"
    r"la\s+concussione\s+non\s+è|"
    r"non\s+è\s+.*\s+e\s+no\b|"
    r"volevo\s+dire|"
    r"ti\s+stavo\s+chiedendo|"
    r"definizione\s+di|"
    r"in\s+realtà\s+non|"
    r"^[\s\-–—]*(?:sì|si|no)[\s,]*$"
    r")"
)

_RX_META_LESSON = re.compile(
    r"(?i)\b(?:concussione|commozione)\b.{0,40}\b(?:non\s+è|non\s+e')\b"
)


def is_dialogue_garbage(text: str) -> bool:
    t = (text or "").strip()
    if len(t) < 4:
        return True
    if _RX_DIALOGUE_GARBAGE.search(t) or _RX_META_LESSON.search(t):
        return True
    if re.search(r"(?i)\b(?:paziente|terapista|medico)\s*:", t):
        return True
    words = re.findall(r"[a-zàèéìòù']+", t.lower())
    if len(words) <= 3 and any(w in words for w in ("no", "sì", "si", "ok", "cioè")):
        return True
    return False


def is_antropometria(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    return bool(_RX_VITALS.search(t)) and bool(
        re.search(r"(?i)\b(?:altezza|peso|bmi|kg|metri?)\b", t)
    )


def _iter_section_bullets(blob: str) -> List[str]:
    out: List[str] = []
    for ln in (blob or "").replace("\r\n", "\n").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        if is_step1_section_placeholder(ln):
            continue
        if re.match(r"(?i)^(?:OBIETTIVO|VALUTAZIONE|PLAN|ANAMNESI\s*\()", ln):
            continue
        if re.match(r"^[-*•]\s+", ln):
            out.append(re.sub(r"^[-*•]\s+", "", ln).strip())
        elif ln.startswith("-") and len(ln) > 1:
            out.append(ln[1:].strip())
        elif not re.match(r"(?i)^(?:anamnesi|sintomi\s+riferiti|palpazione|valutazione)\s*:", ln):
            out.append(ln)
    return [x for x in out if x]


def _format_bullets(items: List[str]) -> str:
    clean = [x for x in items if x and not is_dialogue_garbage(x)]
    if not clean:
        return ""
    return "\n".join(f"- {t}" for t in clean)


def _clean_bullet_list(items: List[str]) -> Tuple[List[str], List[str], List[str]]:
    """(anamnesi, sintomi, obiettivo_funzionale)"""
    anam: List[str] = []
    sint: List[str] = []
    obj: List[str] = []
    for line in items:
        if is_dialogue_garbage(line):
            continue
        if is_antropometria(line):
            obj.append(line)
            continue
        from core.step1_soggettivo_split import classify_line_anamnesi_vs_sintomo

        if classify_line_anamnesi_vs_sintomo(line) == "sint":
            sint.append(line)
        else:
            anam.append(line)
    return anam, sint, obj


def _repair_facts(facts: Any) -> List[Dict[str, Any]]:
    if not isinstance(facts, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in facts:
        if not isinstance(item, dict):
            continue
        testo = str(item.get("testo") or item.get("label") or "").strip()
        if not testo or is_dialogue_garbage(testo):
            continue
        tipo = str(item.get("tipo") or "altro").strip()
        sez = str(item.get("sezione_soap_probabile") or "").strip()
        temp = str(item.get("temporalita") or "incerto").strip()
        tipo_n, sez_n, temp_n = normalize_step1_fact_meta(testo, tipo, sez, temp)
        fd = dict(item)
        fd["testo"] = testo
        fd["tipo"] = tipo_n
        fd["sezione_soap_probabile"] = sez_n
        fd["temporalita"] = temp_n
        out.append(fd)
    return out


def _facts_to_blocchi(facts: List[Dict[str, Any]]) -> Dict[str, str]:
    anam: List[str] = []
    sint: List[str] = []
    palp: List[str] = []
    func: List[str] = []
    assess: List[str] = []
    plan: List[str] = []
    for f in facts:
        testo = str(f.get("testo") or "").strip()
        if not testo:
            continue
        sez = str(f.get("sezione_soap_probabile") or "").strip().upper()
        tipo = str(f.get("tipo") or "").lower()
        if is_antropometria(testo) or (sez == "O" and tipo in ("esame_o_referto", "reperto_obiettivo")):
            if is_antropometria(testo) or tipo == "reperto_obiettivo":
                func.append(testo)
            else:
                palp.append(testo)
        elif sez == "P" or tipo == "piano_esplicito":
            plan.append(testo)
        elif sez == "A":
            assess.append(testo)
        elif sez == "O":
            func.append(testo)
        elif tipo == "sintomo" or sez == "S":
            from core.step1_soggettivo_split import split_fact_to_anamnesi_sintomo

            if split_fact_to_anamnesi_sintomo(f) == "sint":
                sint.append(testo)
            else:
                anam.append(testo)
        else:
            anam.append(testo)
    return {
        "anamnesi_blocco": _format_bullets(anam),
        "sintomi_riferiti_blocco": _format_bullets(sint),
        "palpatoria_blocco": _format_bullets(palp),
        "valutazione_funzionale_blocco": _format_bullets(func),
        "assessment_blocco": _format_bullets(assess),
        "plan_blocco": _format_bullets(plan),
    }


def _narrativa_mostly_empty(narr: str) -> bool:
    if not (narr or "").strip():
        return True
    low = narr.lower()
    if _PLACEHOLDER_TRASCRIZIONE.lower() in low:
        placeholders = low.count("nessun dato clinico esplicito")
        bullets = len(re.findall(r"(?m)^\s*-\s+", narr))
        real = len(
            [
                ln
                for ln in narr.split("\n")
                if ln.strip()
                and "nessun dato clinico" not in ln.lower()
                and not re.match(r"(?i)^(?:anamnesi|sintomi|palpazione|valutazione|plan)", ln.strip())
            ]
        )
        return placeholders >= 2 and real <= 3 and bullets <= 4
    return False


def repair_step1_parsed(parsed: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    Ripulisce e riallinea sezioni Step 1.

    Ritorna (parsed_riparato, stats).
    """
    stats: Dict[str, Any] = {"repaired": False, "garbage_dropped": 0, "vitals_moved": 0}
    if not isinstance(parsed, dict):
        return parsed, stats

    out = deepcopy(parsed)
    garbage = 0

    facts = _repair_facts(out.get("facts"))
    out["facts"] = facts

    anam_items: List[str] = []
    sint_items: List[str] = []
    obj_items: List[str] = []

    for key, bucket in (
        ("anamnesi_blocco", "anam"),
        ("sintomi_riferiti_blocco", "sint"),
        ("sintomi_blocco", "sint"),
    ):
        raw = str(out.get(key) or "")
        for b in _iter_section_bullets(raw):
            if is_dialogue_garbage(b):
                garbage += 1
                continue
            if is_antropometria(b):
                obj_items.append(b)
                stats["vitals_moved"] = int(stats.get("vitals_moved", 0)) + 1
                continue
            if bucket == "sint":
                sint_items.append(b)
            else:
                anam_items.append(b)
        if key in out and key != "anamnesi_blocco":
            out.pop(key, None)

    narr = str(out.get("narrativa_clinica_estratta") or "")
    if narr:
        m_anam = re.search(
            r"(?ims)anamnesi\s*:\s*(.*?)(?=^\s*sintomi\s+riferiti\s*:|\Z)",
            narr,
        )
        m_sint = re.search(
            r"(?ims)sintomi\s+riferiti\s*:\s*(.*?)(?=^\s*OBIETTIVO|\Z)",
            narr,
        )
        if m_anam:
            a, s, o = _clean_bullet_list(_iter_section_bullets(m_anam.group(1)))
            anam_items.extend(a)
            sint_items.extend(s)
            obj_items.extend(o)
        if m_sint:
            a, s, o = _clean_bullet_list(_iter_section_bullets(m_sint.group(1)))
            sint_items.extend(s)
            obj_items.extend(o)

    anam_items = list(dict.fromkeys(anam_items))
    sint_items = list(dict.fromkeys(sint_items))
    obj_items = list(dict.fromkeys(obj_items))

    if not sint_items and anam_items and is_step1_section_placeholder(
        str(out.get("sintomi_riferiti_blocco") or "")
    ):
        storia, sint = split_anamnesi_sintomi_bullets("\n".join(f"- {x}" for x in anam_items))
        anam_items = _iter_section_bullets(storia)
        sint_items = _iter_section_bullets(sint)

    blocchi_from_facts = _facts_to_blocchi(facts)
    for bk in (
        "anamnesi_blocco",
        "sintomi_riferiti_blocco",
        "palpatoria_blocco",
        "valutazione_funzionale_blocco",
        "assessment_blocco",
        "plan_blocco",
    ):
        merged: List[str] = []
        if bk == "anamnesi_blocco":
            merged = anam_items
        elif bk == "sintomi_riferiti_blocco":
            merged = sint_items
        elif bk == "valutazione_funzionale_blocco":
            merged = obj_items + _iter_section_bullets(str(out.get(bk) or ""))
        else:
            merged = _iter_section_bullets(str(out.get(bk) or ""))
        extra = _iter_section_bullets(blocchi_from_facts.get(bk) or "")
        for x in extra:
            if x not in merged:
                merged.append(x)
        formatted = _format_bullets(merged)
        if formatted:
            out[bk] = formatted
        else:
            out.pop(bk, None)

    force_rebuild = _narrativa_mostly_empty(narr) or garbage > 0 or stats.get("vitals_moved")
    if force_rebuild or not narr.strip():
        rebuilt = synthesize_narrativa_from_parsed_step1(out)
        if rebuilt.strip():
            from core.colloquio_archivio_testi import prepara_trascrizione_da_step1

            out["narrativa_clinica_estratta"] = prepara_trascrizione_da_step1(rebuilt, out) or rebuilt
            stats["repaired"] = True
            stats["narrativa_rebuilt"] = True

    stats["garbage_dropped"] = garbage
    return out, stats
