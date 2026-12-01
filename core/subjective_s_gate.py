# -*- coding: utf-8 -*-
"""
Gate pre-prosa per la sezione S (analogo ai filtri strutturati di A).

Smista anamnesi/frammenti ASR fuori da ``descrizione_sintomi`` prima della
composizione narrativa; ripara parentesi orfane (es. «tiroide)»).
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

_RX_PRECEDENTI_EPISODI = re.compile(
    r"(?i)\b("
    r"precedent[ei]\s+episod\w*|episod[oi]\s+pregress\w*|"
    r"in\s+passato|storicamente|anamnesi\s+di|"
    r"storia\s+di\s+(?:lombalg|cefale|traum|intervent)"
    r")\b"
)
_RX_TIROIDE_ANAM = re.compile(
    r"(?i)\b("
    r"tiroidectom|tiroide|carcinoma\s+tiroideo|euthyrox|ipotiroid"
    r")\b"
)
_RX_FRAGMENTO_ORFANO = re.compile(
    r"(?i)^(?:\w+\)\s*(?:e\s+)?)+|^\w+\)\s*$"
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip())


def parentesi_sbilanciate(s: str) -> bool:
    t = str(s or "")
    return t.count("(") < t.count(")")


def ha_parentesi_orfana(s: str) -> bool:
    t = _norm(s)
    if not t:
        return False
    if _RX_FRAGMENTO_ORFANO.search(t):
        return True
    if parentesi_sbilanciate(t) and re.search(r"(?<!\()\w{2,}\)", t):
        return True
    return False


def depura_frase_sintomo(s: str) -> str:
    """Ripara frammenti ASR (parentesi tronche); non usare per lo spill anamnestico."""
    t = _norm(s)
    if not t:
        return ""
    t = re.sub(r"(?i)^riferisce\s+(?:inoltre\s+)?", "", t).strip()
    t = re.sub(r"(?i)^(?:\w+\)\s*e\s*)+", "", t).strip()
    t = re.sub(r"\(\s*\)", "", t).strip()
    while parentesi_sbilanciate(t) and ")" in t:
        t = re.sub(r"[^)]*\)\s*", " ", t, count=1).strip()
    t = re.sub(r"\s+", " ", t).strip(" ,;.-")
    if len(t) < 6:
        return ""
    return t


def _testo_per_classificazione(clause: str) -> str:
    """Testo leggermente ripulito per smistamento keep vs spill."""
    t = _norm(clause)
    if not t:
        return ""
    t = re.sub(r"(?i)^riferisce\s+(?:inoltre\s+)?", "", t).strip()
    t = re.sub(r"(?i)^(?:\w+\)\s*e\s*)+", "", t).strip()
    return t


def _classifica_riga(line: str, *, evolutiva: bool = True) -> str:
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        return classifica_riga_subiettiva(line, evolutiva=evolutiva)
    except Exception:
        return "skip"


def riga_ok_per_descrizione_sintomi(line: str, *, evolutiva: bool = True) -> bool:
    """True se la riga può restare in «Sintomi riferiti» (voce paziente attuale)."""
    try:
        from core.motivo_consulto_estrazione import e_riga_motivo_consulto_capo

        if e_riga_motivo_consulto_capo(line):
            return True
    except Exception:
        pass
    s = depura_frase_sintomo(line)
    if len(s) < 8:
        return False
    if ha_parentesi_orfana(s):
        return False
    if _RX_PRECEDENTI_EPISODI.search(s):
        if re.search(
            r"(?i)\b(oggi|attualmente|in\s+questo\s+momento|riferisce\s+ancora)\b", s
        ):
            pass
        else:
            try:
                from core.sintomi_riferiti_evolutiva import _RX_SINTOMO_CHIARO_S

                if not _RX_SINTOMO_CHIARO_S.search(s):
                    return False
            except Exception:
                return False
    if _RX_TIROIDE_ANAM.search(s):
        try:
            from core.sintomi_riferiti_evolutiva import _RX_SINTOMO_CHIARO_S

            if not _RX_SINTOMO_CHIARO_S.search(s):
                return False
        except Exception:
            if not re.search(r"(?i)\b(dolor|fastid|rigid|limitaz)", s):
                return False
    dest = _classifica_riga(s, evolutiva=evolutiva)
    if dest not in ("sintomo", "iter"):
        return False
    if not evolutiva:
        return True
    try:
        from core.sintomi_riferiti_evolutiva import (
            _RX_EVO_MARCATORE,
            _voce_e_sintomo_attuale,
        )

        if _RX_EVO_MARCATORE.search(s):
            return True
        return bool(_voce_e_sintomo_attuale(s))
    except Exception:
        return dest == "sintomo"


def _espandi_clausole_miste(clause: str) -> List[str]:
    """Separa sintomo attuale da «precedenti episodi …» nella stessa frase."""
    s = _norm(clause)
    if not s:
        return []
    if not re.search(r"(?i)\bprecedent[ei]\s+episod\w*\b", s):
        return [s]
    parts = re.split(r"(?i)\s+e\s+(?=precedenti\s+episod)", s)
    if len(parts) <= 1:
        parts = re.split(r"(?i)(?<=[a-z])\s*,?\s*(?=precedenti\s+episod)", s)
    return [p.strip() for p in parts if p.strip()]


def _split_clausole(testo: str) -> List[str]:
    s = _norm(testo)
    if not s:
        return []
    if re.search(
        r"(?i)\b(?:equitaz\w*|lezion\w*\s+(?:di\s+)?equitaz|comand\w*\s+a\s+cavallo)\b",
        s,
    ):
        return [s]
    try:
        from core.s_clinical_inventory import riga_e_hpi_attivita_sollecitazione

        if riga_e_hpi_attivita_sollecitazione(s):
            return [s]
    except Exception:
        pass
    try:
        from core.step1_subjective_smistamento import split_riga_per_smistamento

        parts: List[str] = []
        for chunk in re.split(r"(?<=[.!?])\s+", s):
            for piece in split_riga_per_smistamento(chunk):
                parts.extend(_espandi_clausole_miste(piece))
        return [p for p in parts if p.strip()]
    except Exception:
        raw = [p.strip() for p in re.split(r"(?<=[.!?;])\s+|,\s+(?=[a-z])", s) if p.strip()]
        out: List[str] = []
        for piece in raw:
            out.extend(_espandi_clausole_miste(piece))
        return out


def gate_righe_sintomi(
    lines: List[str],
    *,
    evolutiva: bool = True,
) -> Tuple[List[str], List[str]]:
    """Separa righe per ``descrizione_sintomi`` vs spill anamnestico."""
    keep: List[str] = []
    spill: List[str] = []
    seen: set[str] = set()
    for raw in lines or []:
        for clause in _split_clausole(str(raw or "")):
            src = _testo_per_classificazione(clause)
            if len(src) < 8:
                continue
            k = src.lower()[:140]
            if k in seen:
                continue
            seen.add(k)
            if riga_ok_per_descrizione_sintomi(src, evolutiva=evolutiva):
                cleaned = depura_frase_sintomo(src)
                if cleaned:
                    keep.append(cleaned)
            else:
                spill.append(src)
    return keep, spill


def gate_descrizione_sintomi(
    testo: str,
    *,
    evolutiva: bool = True,
) -> Tuple[str, List[str]]:
    """Filtra ``descrizione_sintomi`` già composta; spill → anamnesi."""
    s = _norm(testo)
    if not s:
        return "", []
    keep, spill = gate_righe_sintomi(_split_clausole(s), evolutiva=evolutiva)
    if not keep:
        return "", spill
    # Join fedele: compose_motivo_lines_to_prose ricompone per distretto e perde sintomi.
    return ". ".join(keep), spill


def spill_anamnesi_in_storia(storia: str, spill: List[str]) -> str:
    """Append righe anamnestiche respinte dal gate al blocco baseline."""
    lines = [_norm(x) for x in (spill or []) if _norm(x)]
    if not lines:
        return str(storia or "").strip()
    body = str(storia or "").strip()
    block = "Anamnesi patologica remota (baseline):\n" + "\n".join(
        f"- {ln.lstrip('-•* ')}" for ln in lines
    )
    if not body:
        return block
    if re.search(r"(?i)anamnesi\s+patologica\s+remota", body):
        return f"{body.rstrip()}\n" + "\n".join(
            f"- {ln.lstrip('-•* ')}" for ln in lines
        )
    return f"{body}\n\n{block}"


def spill_anamnesi_in_step1(step1_parsed: Dict[str, Any], spill: List[str]) -> None:
    if not spill or not isinstance(step1_parsed, dict):
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr
    anam = estr.get("anamnesi_patologica_remota")
    if not isinstance(anam, list):
        anam = []
    seen = {re.sub(r"\s+", " ", str(x).lower())[:140] for x in anam if str(x).strip()}
    for ln in spill:
        s = _norm(ln)
        if not s:
            continue
        k = s.lower()[:140]
        if k in seen:
            continue
        seen.add(k)
        anam.append(s)
    estr["anamnesi_patologica_remota"] = anam


def applica_gate_subjective_soap(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    evolutiva: Optional[bool] = None,
    rispetta_operatore: bool = True,
) -> Dict[str, Any]:
    """
    Gate pre-prosa su SOAP: pulisce ``descrizione_sintomi``, spill in ``storia_clinica``.
    """
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            return soap
    except Exception:
        pass
    out = copy.deepcopy(soap)
    sub = out.get("subjective")
    if not isinstance(sub, dict):
        return out
    sub = dict(sub)
    if rispetta_operatore and sub.get("sintomi_riferiti_operatore"):
        ds = str(sub.get("descrizione_sintomi") or "").strip()
        if ds and ha_parentesi_orfana(ds):
            fixed, _ = gate_descrizione_sintomi(ds, evolutiva=bool(evolutiva))
            if fixed:
                sub["descrizione_sintomi"] = fixed
        out["subjective"] = sub
        return out

    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds:
        out["subjective"] = sub
        return out

    # Pulito organizzato = SoT per S: non svuotare i sintomi in anamnesi.
    if out.get("_s_da_pulito_organizzato") or sub.get("_s_da_pulito_organizzato"):
        out["subjective"] = sub
        return out

    evo = evolutiva
    if evo is None and isinstance(step1_parsed, dict):
        try:
            from core.step1_longitudinale import is_seduta_evolutiva

            evo = is_seduta_evolutiva(step1_parsed)
        except Exception:
            evo = True
    if evo is None:
        evo = True

    cleaned, spill = gate_descrizione_sintomi(ds, evolutiva=bool(evo))
    if cleaned:
        sub["descrizione_sintomi"] = cleaned
    elif len(ds) >= 40 and re.search(
        r"(?i)\b(dolor|tiragg|sensazion|scossa|gonfior|fastid|rigid|limitat)\w*",
        ds,
    ):
        # Gate troppo aggressivo (lista sintomi lunga): conserva la prosa originale.
        sub["descrizione_sintomi"] = ds
        spill = []
    else:
        sub["descrizione_sintomi"] = None
    if spill:
        sub["storia_clinica"] = spill_anamnesi_in_storia(
            str(sub.get("storia_clinica") or ""), spill
        )
        if isinstance(step1_parsed, dict):
            spill_anamnesi_in_step1(step1_parsed, spill)
    out["subjective"] = sub
    return out
