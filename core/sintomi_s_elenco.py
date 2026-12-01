# -*- coding: utf-8 -*-
"""Sintomi in S come elenco (principali vs associati), stile anamnesi remota.

- Sintomi principali → ``descrizione_sintomi`` (bullet)
- Altri sintomi + iter clinico → sezione «Altri Sintomi» in ``storia_clinica``
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_RX_INCIPIT_FOLLOWUP = re.compile(
    r"(?i)^(?:riferisce\s+)?"
    r"rispetto\s+(?:alle\s+sedute\s+precedenti|alla\s+seduta\s+precedente)\s*,?\s*"
)
_RX_INCIPIT_MOTIVO = re.compile(
    r"(?i)^(?:riferisce\s+)?"
    r"(?:come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?|"
    r"il\s+motivo\s+di\s+consulto\s+[eè]\s+)\s*"
)
_RX_SPLIT_CLAUSE = re.compile(
    r"(?:"
    r"(?<=[.!?])\s+"
    r"|(?<=;)\s+"
    r"|(?<=,)\s+(?=inoltre\b|anche\b|mentre\b|che\s+(?:i|il|la|le)\b)"
    r"|\s+(?=Inoltre\b|Anche\b)"
    r")"
)
_RX_ITER = re.compile(
    r"(?i)\b("
    r"consultat\w*|ortopedic\w*|neurochirurg\w*|fisioterap\w*|osteopat\w*|"
    r"specialist\w*|senza\s+risoluzione|infiltrazioni|risonanza|TAC\b|RM\b|"
    r"visite?\s+specialist|iter\b"
    r")\b"
)
_RX_PRINCIPALE = re.compile(
    r"(?i)\b("
    r"cervical\w*|collo\b|capo\b|testa\b|mobilità\s+cervical|"
    r"moviment\w*\s+(?:della\s+)?testa|dolore\s+notturn|"
    r"lombalg\w*|lombare|mal\s+di\s+schiena|"
    r"motivo\s+di\s+consulto|insort\w+|blocco\s+lombare"
    r")\b"
)
_RX_ASSOCIATO = re.compile(
    r"(?i)\b("
    r"anca|piriforme|adduttor\w*|sacrale|"
    r"battito|cardiaco|corsa|aerobic\w*|marciare|marcia\b|"
    r"nordic|bastoncini|oscillazione|"
    r"bruxism\w*|mandibol\w*|masticaz|"
    r"ginocch\w*|spalla|gomito|cefalea|mal\s+di\s+testa"
    r")\b"
)
_RX_META_TERAPISTA = re.compile(
    r"(?i)^(?:che\s+i\s+muscoli|terapista\s+osserva|all'esame|"
    r"valutazione\s+funzionale)\b"
)


def _cap(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip(" ;,.")
    if not t:
        return ""
    if t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _pulisci_voce(s: str) -> str:
    t = _cap(re.sub(r"^[-*•]\s*", "", str(s or "").strip()))
    t = re.sub(r"(?i)^(inoltre|anche)\s+", "", t).strip()
    t = re.sub(r"(?i)^che\s+(?=i\s+muscoli\b|il\b|la\b|le\b)", "", t).strip()
    t = re.sub(r"(?i)^una\s+difficolt[aà]\b", "Difficoltà", t).strip()
    # Frammenti ASR spezzati
    t = re.sub(r"\bdell'\s*,", "dell'anca,", t)
    t = re.sub(r"\blanca\b", "l'anca", t)
    t = re.sub(r"(?i)\bdifficolt[aà]\s+difficolt[aà]\b", "Difficoltà", t)
    return _cap(t)


def _lines_to_bullets(lines: List[str]) -> str:
    out: List[str] = []
    seen: set[str] = set()
    for raw in lines:
        s = _pulisci_voce(raw)
        if len(s) < 8:
            continue
        k = re.sub(r"\s+", " ", s.lower())[:100]
        if k in seen:
            continue
        seen.add(k)
        out.append(f"- {s}")
    return "\n".join(out)


def strip_incipit_followup_falso(text: str, *, evolutiva: bool = False) -> str:
    """
    Su primo colloquio (o prosa senza vero delta di seduta) toglie
    «Rispetto alle sedute precedenti» spurio.
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    if evolutiva and re.search(
        r"(?i)\b(seduta\s+precedente|migliorat|peggiorat|persist)\b", s
    ):
        return s
    if _RX_INCIPIT_FOLLOWUP.match(s):
        # Cronico / insorgenza lunga ≠ follow-up di percorso
        if re.search(
            r"(?i)\b("
            r"da\s+circa\s+(?:un\s+)?(?:anno|mesi)|"
            r"da\s+[\d.,]+\s*anni|"
            r"progressiv\w*\s+ridott|"
            r"anno\s+e\s+mezzo|"
            r"presente\s+da\b"
            r")\b",
            s,
        ) or not evolutiva:
            s = _RX_INCIPIT_FOLLOWUP.sub("", s).strip()
            s = _cap(s)
    return s


def prosa_sintomi_a_voci(text: str) -> List[str]:
    """Spezza prosa aggregata in voci cliniche discrete."""
    raw = str(text or "").strip()
    if not raw:
        return []
    # Già elenco
    if re.search(r"(?m)^\s*[-*•]\s+\S", raw):
        return [
            re.sub(r"^[-*•]\s*", "", ln).strip()
            for ln in raw.splitlines()
            if re.sub(r"^[-*•]\s*", "", ln).strip()
        ]
    s = strip_incipit_followup_falso(raw, evolutiva=False)
    s = _RX_INCIPIT_MOTIVO.sub("", s).strip()
    s = re.sub(r"(?i)^che\s+(?=i\s+muscoli\b)", "", s).strip()
    pezzi = [p.strip(" ;,") for p in _RX_SPLIT_CLAUSE.split(s) if p and p.strip(" ;,")]
    # Unisci frammenti troppo corti al precedente
    out: List[str] = []
    for p in pezzi:
        p = _cap(p)
        if not p:
            continue
        if out and len(p) < 28 and not _RX_PRINCIPALE.search(p) and not _RX_ITER.search(p):
            out[-1] = out[-1].rstrip(". ") + "; " + p[0].lower() + p[1:]
        else:
            out.append(p)
    return out


def classifica_voci_sintomi(
    voci: List[str],
    *,
    evolutiva: bool = False,
) -> Tuple[List[str], List[str]]:
    """
    Tutti i sintomi paziente restano in «Sintomi riferiti».
    In «Altri Sintomi» va solo l'iter clinico (visite/esami/specialisti), non
    i distretti associati (anca/piriforme/…): quello split anatomico spezzava S.
    """
    del evolutiva
    principali: List[str] = []
    altri: List[str] = []
    for v in voci:
        s = str(v or "").strip()
        if len(s) < 8:
            continue
        if _RX_META_TERAPISTA.search(s):
            cleaned = _pulisci_voce(s)
            if cleaned and len(cleaned) >= 8:
                principali.append(cleaned)
            continue
        if _RX_ITER.search(s):
            altri.append(s)
            continue
        principali.append(s)
    if not principali and altri:
        # Nessun sintomo puro: prima voce iter come ancora clinica in S
        principali = [altri.pop(0)]
    return principali, altri


def format_sintomi_elenco(voci: List[str]) -> str:
    return _lines_to_bullets(voci)


def separa_descrizione_in_principali_e_altri(
    text: str,
    *,
    evolutiva: bool = False,
) -> Tuple[str, str]:
    """Ritorna (elenco sintomi, elenco iter) in formato bullet."""
    cleaned = strip_incipit_followup_falso(text, evolutiva=evolutiva)
    voci = prosa_sintomi_a_voci(cleaned)
    principali, altri = classifica_voci_sintomi(voci, evolutiva=evolutiva)
    return format_sintomi_elenco(principali), format_sintomi_elenco(altri)


def merge_altri_in_storia(
    storia: str,
    altri_bullets: str,
) -> str:
    """Inserisce/aggiorna la sezione Altri Sintomi senza duplicare."""
    from core.storia_clinica_ui import LABEL_ITER, split_storia_clinica_per_ui
    from core.storia_clinica_ui import compone_storia_clinica_da_blocchi_ui

    altri = str(altri_bullets or "").strip()
    if not altri:
        return str(storia or "").strip()
    parts = split_storia_clinica_per_ui(storia or "")
    existing = [
        re.sub(r"^[-*•]\s*", "", ln).strip()
        for ln in (parts.get("iter") or "").splitlines()
        if re.sub(r"^[-*•]\s*", "", ln).strip()
    ]
    new_lines = [
        re.sub(r"^[-*•]\s*", "", ln).strip()
        for ln in altri.splitlines()
        if re.sub(r"^[-*•]\s*", "", ln).strip()
    ]
    seen = {re.sub(r"\s+", " ", x.lower())[:100] for x in existing}
    for ln in new_lines:
        k = re.sub(r"\s+", " ", ln.lower())[:100]
        if k not in seen:
            existing.append(ln)
            seen.add(k)
    iter_txt = "\n".join(f"- {x}" for x in existing if x)
    return compone_storia_clinica_da_blocchi_ui(
        parts.get("anamnesi_remota") or "",
        parts.get("comorbidita") or "",
        parts.get("esami") or "",
        evoluzione=parts.get("evoluzione") or "",
        iter_problema=iter_txt,
        motivazioni_percorso=parts.get("motivazioni_percorso") or "",
    )


def applica_split_sintomi_a_subjective(
    subjective: Optional[Dict[str, Any]],
    *,
    evolutiva: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Normalizza S: tutti i sintomi in descrizione; solo iter → Altri Sintomi.

    Non spezza più per anatomia (anca/piriforme restano in Sintomi riferiti).
    """
    sub = dict(subjective or {}) if isinstance(subjective, dict) else {}
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if not ds:
        return sub
    # S già in formato EC lead + bullet: non rispezzare (evita mash tipo SOAP_248)
    if re.search(r"(?i)^come\s+motivo\s+di\s+consulto", ds) and re.search(
        r"(?m)^\s*-\s*(?:Cervicale|Lombare|Spalla|Mano|Ginocchio|Masticazione|"
        r"Percorso\s+di\s+cure):",
        ds,
    ):
        try:
            from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

            ds = taglia_leak_oap_da_prosa_s(ds)
        except Exception:
            pass
        cleaned = strip_incipit_followup_falso(ds, evolutiva=evolutiva)
        sub["descrizione_sintomi"] = cleaned if cleaned else ds
        return sub
    try:
        from core.colloquio_trascrizione_clinica import taglia_leak_oap_da_prosa_s

        ds = taglia_leak_oap_da_prosa_s(ds)
    except Exception:
        pass
    storia = str(sub.get("storia_clinica") or "")
    has_altri = bool(
        re.search(r"(?i)(?:Altri\s+Sintomi|Storia\s+recente\s+del\s+problema)", storia)
    )
    already_list = bool(re.search(r"(?m)^\s*[-*•]\s+\S", ds))
    # Split solo se c'è iter clinico da spostare, o incipit follow-up spurio
    needs_split = force or (
        bool(_RX_INCIPIT_FOLLOWUP.match(ds))
        or (not has_altri and bool(_RX_ITER.search(ds)))
        or (already_list and bool(_RX_ITER.search(ds)) and not has_altri)
    )
    if not needs_split:
        cleaned = strip_incipit_followup_falso(ds, evolutiva=evolutiva)
        sub["descrizione_sintomi"] = cleaned if cleaned else ds
        return sub

    principali, altri = separa_descrizione_in_principali_e_altri(ds, evolutiva=evolutiva)
    if principali:
        sub["descrizione_sintomi"] = principali
    elif ds:
        sub["descrizione_sintomi"] = strip_incipit_followup_falso(ds, evolutiva=evolutiva)
    if altri:
        sub["storia_clinica"] = merge_altri_in_storia(storia, altri)
    return sub