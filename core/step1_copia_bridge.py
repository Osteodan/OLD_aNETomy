# -*- coding: utf-8 -*-
"""Bridge L2 Copia → estratto_strutturato + policy L4 (produzione e sim)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

SOAP_FORBIDDEN_PATTERNS = [
    r"\bcatania\b",
    r"\bgemelli\b",
    r"\bcampus\b",
    r"\bvarese\b",
    r"\bdell['']?anna\b",
    r"\bprof\.\s",
    r"\bfisioterapist\w*\b.*\briferit",
    r"note operatore",
]
EXPORT_ARTIFACT_PATTERNS = [
    r"^###\s",
    r"\*\*Note operatore",
    r"dell\.anca",
    r"dallAuto",
    r"LObiettivo",
]


def _split_copia_sections(text: str) -> Dict[str, str]:
    markers = [
        (r"(?i)^ANAMNESI\s*\(Soggettivo\)\s*:", "anamnesi"),
        (r"(?i)^OBIETTIVO\s*\(se eseguito\)\s*:", "obiettivo"),
        (r"(?i)^VALUTAZIONE EVOLUTIVA.*?/ ASSESSMENT\s*:", "assessment"),
        (r"(?i)^PLAN\s*:", "plan"),
        (r"(?i)^NOTE OPERATORE\s*:", "note_operatore"),
    ]
    lines = text.replace("\r\n", "\n").split("\n")
    idx_map: List[Tuple[int, str]] = []
    for i, line in enumerate(lines):
        for pat, key in markers:
            if re.match(pat, line.strip()):
                idx_map.append((i, key))
                break
    idx_map.sort(key=lambda x: x[0])
    out: Dict[str, str] = {}
    for j, (start, key) in enumerate(idx_map):
        end = idx_map[j + 1][0] if j + 1 < len(idx_map) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        pat = markers[[k for _, k in markers].index(key)][0]
        body = re.sub(pat, "", body, count=1, flags=re.I).strip()
        out[key] = body
    return out


def _bullets(block: str) -> List[str]:
    items: List[str] = []
    for line in (block or "").replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^[-*•]\s*(.+)", line)
        if m:
            items.append(m.group(1).strip())
        elif re.match(r"(?i)^(palpazione tart|valutazione funzionale)\s*:", line):
            continue
        elif line.endswith(":") and len(line) < 60:
            continue
        elif items and not re.match(r"^[-*•]", line):
            items[-1] = items[-1] + " " + line
        elif len(line) > 15:
            items.append(line)
    return [x for x in items if len(x) > 2]


def _split_anamnesi_sintomi(anam_block: str) -> Tuple[str, str]:
    lines = anam_block.replace("\r\n", "\n").split("\n")
    out_anam, out_sint, mode = [], [], "anam"
    for line in lines:
        if re.match(r"(?i)^Sintomi riferiti\s*:", line.strip()):
            mode = "sint"
            rest = re.sub(r"(?i)^Sintomi riferiti\s*:\s*", "", line.strip())
            if rest:
                out_sint.append(rest)
            continue
        (out_sint if mode == "sint" else out_anam).append(line)
    return "\n".join(out_anam), "\n".join(out_sint)


def _split_obiettivo(obiettivo: str) -> Tuple[List[str], List[str]]:
    palp: List[str] = []
    func: List[str] = []
    mode = "func"
    for line in (obiettivo or "").replace("\r\n", "\n").split("\n"):
        ls = line.strip()
        if re.match(r"(?i)^Palpazione TART\s*:", ls):
            mode = "palp"
            rest = re.sub(r"(?i)^Palpazione TART\s*:\s*", "", ls)
            if rest:
                palp.append(rest.lstrip("- ").strip())
            continue
        if re.match(r"(?i)^Valutazione funzionale\s*:", ls):
            mode = "func"
            rest = re.sub(r"(?i)^Valutazione funzionale\s*:\s*", "", ls)
            if rest:
                func.append(rest.lstrip("- ").strip())
            continue
        m = re.match(r"^[-*•]\s*(.+)", ls)
        if m:
            (palp if mode == "palp" else func).append(m.group(1).strip())
        elif len(ls) > 15:
            (palp if mode == "palp" else func).append(ls)
    return palp, func


def bridge_l2_copia_to_estratto(text: str) -> Dict[str, Any]:
    """Bridge L2 v1: narrativa Copia → estratto_strutturato."""
    sec = _split_copia_sections(text)
    anamnesi_block, sintomi_block = _split_anamnesi_sintomi(sec.get("anamnesi", ""))
    if not sintomi_block.strip():
        m = re.split(r"(?i)Sintomi riferiti\s*:\s*", sec.get("anamnesi", ""), maxsplit=1)
        if len(m) == 2:
            anamnesi_block, sintomi_block = m[0], m[1]

    anam_bullets = _bullets(anamnesi_block)
    sint_bullets = _bullets(sintomi_block)
    o_bullets = _bullets(sec.get("obiettivo", ""))
    a_bullets = _bullets(sec.get("assessment", ""))
    p_bullets = _bullets(sec.get("plan", ""))
    note_op = _bullets(sec.get("note_operatore", ""))

    farmaci: List[str] = []
    anam_remota: List[str] = []
    for b in anam_bullets:
        bl = b.lower()
        if any(
            k in bl
            for k in (
                "farmaci",
                "metformina",
                "ozempic",
                "cardioaspirina",
                "statine",
                "pressione",
                "colesterol",
                "diabete",
                "psa",
                "coronarografia",
            )
        ):
            farmaci.append(b)
        else:
            anam_remota.append(b)

    return {
        "narrativa_clinica_estratta": text.strip(),
        "estratto_strutturato": {
            "sintomi_attuali": sint_bullets,
            "sintomi_invariati_rispetto_baseline": [],
            "evoluzione_rispetto_seduta_precedente": [],
            "storia_recente_problema_attuale": [],
            "anamnesi_patologica_remota": anam_remota,
            "farmaci_comorbidita_fattori_rischio": farmaci,
            "esami_referti_citati": [
                b for b in anam_bullets if "coronarografia" in b.lower() or "psa" in b.lower()
            ],
            "reperti_obiettivi_terapista": o_bullets,
            "piano_esplicito": [b for b in p_bullets if not re.match(r"(?i)^note operatore", b)],
        },
        "note_operatore_integrale": "\n".join(note_op),
        "_bridge_sim": {"assessment_lines": a_bullets},
        "_bridge_version": "l2_v1",
    }


def bridge_l2_v2(text: str) -> Dict[str, Any]:
    """Bridge L2 v2: split O (palpazione/func), sintomi robusti."""
    sec = _split_copia_sections(text)
    anamnesi_block, sintomi_block = _split_anamnesi_sintomi(sec.get("anamnesi", ""))
    anam_bullets = _bullets(anamnesi_block)
    sint_bullets = _bullets(sintomi_block)
    palp, func = _split_obiettivo(sec.get("obiettivo", ""))
    a_bullets = _bullets(sec.get("assessment", ""))
    p_bullets = _bullets(sec.get("plan", ""))
    note_op = _bullets(sec.get("note_operatore", ""))

    farmaci: List[str] = []
    esami: List[str] = []
    anam_remota: List[str] = []
    rx_farm = re.compile(
        r"(?i)farmaci|metformina|ozempic|cardioaspirina|statine|pressione|colesterol|diabete|psa|coronarograf"
    )
    rx_esame = re.compile(
        r"(?i)emocromo|ves|pcr|risonanza|rx\b|ecodoppler|piastrin|creatinin|coronarograf|psa"
    )
    for b in anam_bullets:
        bl = b.lower()
        if re.match(r"(?i)^anamnesi\s*:", b):
            b = re.sub(r"(?i)^anamnesi\s*:\s*", "", b).strip()
        if rx_farm.search(b):
            farmaci.append(b)
        elif rx_esame.search(b) or "psa" in bl:
            esami.append(b)
            if "psa" in bl or "coronarografia" in bl:
                anam_remota.append(b)
        else:
            anam_remota.append(b)

    reperti: List[str] = []
    for p in palp:
        reperti.append(f"Palpazione: {p}" if not p.lower().startswith("palpazione") else p)
    reperti.extend(func)

    return {
        "narrativa_clinica_estratta": text.strip(),
        "estratto_strutturato": {
            "sintomi_attuali": sint_bullets,
            "sintomi_invariati_rispetto_baseline": [],
            "evoluzione_rispetto_seduta_precedente": [],
            "storia_recente_problema_attuale": [],
            "anamnesi_patologica_remota": anam_remota,
            "farmaci_comorbidita_fattori_rischio": farmaci,
            "esami_referti_citati": esami,
            "reperti_obiettivi_terapista": reperti,
            "piano_esplicito": [b for b in p_bullets if not re.match(r"(?i)^note operatore", b)],
        },
        "clinical_medical_reasoning": {
            "ipotesi_cliniche": a_bullets[:5],
            "osservazioni_generiche": a_bullets,
        },
        "note_operatore_integrale": "\n".join(note_op),
        "_bridge_version": "l2_v2",
    }


def policy_l4_filter(parsed: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Filtro MUST NOT → escluso_anonimato; farmaci soft → suggerimenti_da_validare."""
    out = json.loads(json.dumps(parsed))
    est = out.get("estratto_strutturato") or {}
    escluso: List[str] = []
    suggerimenti: List[str] = []

    def _filter_list(key: str, soft: bool = False) -> None:
        arr = est.get(key) or []
        kept: List[str] = []
        for line in arr:
            ll = line.lower()
            if any(re.search(p, ll) for p in SOAP_FORBIDDEN_PATTERNS):
                escluso.append(f"{key}: {line}")
                continue
            if soft and any(
                k in ll for k in ("metformina", "ozempic", "farmaci", "statine", "cardioaspirina", "pressione")
            ):
                suggerimenti.append(line)
                continue
            kept.append(line)
        est[key] = kept

    for k in (
        "sintomi_attuali",
        "anamnesi_patologica_remota",
        "storia_recente_problema_attuale",
        "farmaci_comorbidita_fattori_rischio",
        "piano_esplicito",
        "reperti_obiettivi_terapista",
    ):
        _filter_list(k, soft=(k == "farmaci_comorbidita_fattori_rischio"))

    out["estratto_strutturato"] = est
    out["escluso_anonimato"] = escluso
    out["suggerimenti_da_validare"] = suggerimenti
    out["note_operatore_integrale"] = ""
    stats = {"escluso_n": len(escluso), "suggerimenti_n": len(suggerimenti)}
    return out, stats


def maybe_apply_copia_bridge(
    parsed: Optional[Dict[str, Any]],
    *,
    narrativa: str,
    testo_base: str,
    engine: str = "bridge_fallback",
) -> Dict[str, Any]:
    """
    Applica bridge Copia se engine=copia o estratto LLM non usabile (bridge_fallback).
    Sempre applica policy_l4_filter sul risultato.
    """
    from core.soap_compila_da_step1 import _estratto_strutturato_usabile

    source = (narrativa or testo_base or "").strip()
    eng = (engine or "gemini").strip().lower()

    if eng == "copia":
        parsed = bridge_l2_v2(source)
    elif eng == "bridge_fallback":
        if not _estratto_strutturato_usabile(parsed):
            bridged = bridge_l2_v2(source)
            if isinstance(parsed, dict):
                narr = str(parsed.get("narrativa_clinica_estratta") or "").strip() or bridged.get(
                    "narrativa_clinica_estratta"
                )
                bridged["narrativa_clinica_estratta"] = narr
                for k in (
                    "facts",
                    "tart_gradi_espliciti",
                    "_step1_pipeline",
                    "_step1_modalita",
                    "_step1_baseline_present",
                    "red_flags",
                ):
                    if parsed.get(k) is not None and bridged.get(k) is None:
                        bridged[k] = parsed[k]
                parsed = bridged
            else:
                parsed = bridged
    elif not isinstance(parsed, dict):
        parsed = {}

    parsed, _ = policy_l4_filter(parsed)
    return parsed
