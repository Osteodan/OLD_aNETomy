# -*- coding: utf-8 -*-
"""Ripartizione deterministica Anamnesi vs Sintomi riferiti (Step 1 / SOAP S)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_PLACEHOLDER_MARK = "nessun dato clinico esplicito"

_RX_REMOTA = re.compile(
    r"(?i)\b("
    r"in\s+et[aà]\s+(?:adolescenz|giovane)|"
    r"a\s+(?:circa\s+)?\d{1,2}\s+anni|"
    r"pregress[oi]?|"
    r"intervent[oi]\s+chirurgic|"
    r"protesi\s+(?:all.?)?anca|"
    r"coxartrosi|"
    r"frattura\s+del|"
    r"trauma\s+cranico|"
    r"commozione\s+cerebrale|"
    r"distacco\s+epifisario|"
    r"incidente\s+(?:stradale|in\s+moto)|"
    r"visite?\s+ortopediche|"
    r"infiltrazion|"
    r"senza\s+reperti\s+significativ|"
    r"terapie\s+per\s+la\s+schiena\s+in\s+passato|"
    r"ipertensione\s+arteriosa\s+in\s+trattamento|"
    r"ipercolesterolemia\s+in\s+trattamento|"
    r"cardioaspirina|"
    r"psa\s+elevato|"
    r"in\s+monitoraggio|"
    r"analisi\s+ematochimiche|"
    r"artroscopia|"
    r"epicondilite|"
    r"distacco\s+tendini|"
    r"visita\s+osteopatica\s+con\s+manovre"
    r")\b"
)

_RX_ATTUALE = re.compile(
    r"(?i)\b("
    r"dolore\s+(?:al|alla|del|della|mattutino)|"
    r"limitazione\s+(?:del|dei|della)?\s*movimento|"
    r"limitazione\s+funzionale|"
    r"rigidit[aà]\s+muscolare|"
    r"peggiorat[oa]?|"
    r"al\s+risveglio|"
    r"mattutino|"
    r"di\s+notte|"
    r"molto\s+limitato|"
    r"massima\s+mobilit[aà]\s+con\s+dolor|"
    r"fastidio\s+nella\s+masticazione|"
    r"difficolt[aà]\s+a\s+(?:scendere|salire|cammin|accavall|mettere|indossare|calz)|"
    r"impossibil\w*|"
    r"accavall\w*|"
    r"calzin\w*|"
    r"non\s+(?:riesco|riesce)\s+a\b|"
    r"sospett[ao]\s+|"
    r"pi[uù]\s+marcato\s+rispetto|"
    r"lenta\s+riduzione\s+dei\s+movimenti|"
    r"da\s+(?:un\s+)?anno\s+e\s+mezzo|"
    r"descritto\s+come\s+micidiale|"
    r"antinfiammatori\s+senza\s+miglioramento"
    r")\b"
)

# Limitazioni ADL / funzionali riferite dal paziente → sintomi, non APR baseline.
_RX_LIMITAZIONE_FUNZIONALE_PAZIENTE = re.compile(
    r"(?i)\b("
    r"limitazione\s+funzionale|"
    r"limitaz\w*.{0,50}(?:accavall|calzin|funzion)|"
    r"impossibil\w*|"
    r"difficolt[aà]\s+(?:a|ad|nell['\u2019]?)\s*"
    r"(?:accavall|mettere|indossare|calz|scendere|salire|cammin)|"
    r"accavall\w*|"
    r"calzin\w*|"
    r"non\s+(?:riesco|riesce)\s+a\s+(?:accavall|mettere|indossare|calz)|"
    r"mettere\s+(?:i\s+)?calzin|"
    r"indossare\s+(?:i\s+)?calzin"
    r")\b"
)

_RX_TRAUMA_CHIRURGIA_CORE = re.compile(
    r"(?i)\b("
    r"frattur\w*|traum\w*|intervent\w*|operat\w*|protes\w*|artroscop\w*|"
    r"chirurg\w*|lussaz\w*|distacco\s+(?:tendin|epifis)|commozion\w*"
    r")\b"
)


def is_riga_limitazione_funzionale_paziente(line: str) -> bool:
    """True se la riga è una limitazione funzionale/ADL riferita dal paziente (non evento remoto)."""
    s = (line or "").strip()
    if not s or not _RX_LIMITAZIONE_FUNZIONALE_PAZIENTE.search(s):
        return False
    # Trauma/chirurgia + limitazione residua pregressa resta anamnesi.
    if _RX_TRAUMA_CHIRURGIA_CORE.search(s) and re.search(
        r"(?i)\b(?:anni\s+fa|in\s+et[aà]|pregress|dopo\s+l['\u2019]?intervent)\b",
        s,
    ):
        return False
    return True


def is_step1_section_placeholder(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if _PLACEHOLDER_MARK in t.lower():
        return True
    if t in {"-", "—", "n/a", "na", "nd"}:
        return True
    return False


def classify_line_anamnesi_vs_sintomo(line: str) -> str:
    """
    Classifica una riga/bullet: ``anam`` (pregresso) | ``sint`` (attuale).
    Default ``anam`` se ambiguo (evita di gonfiare i sintomi con storia remota),
    salvo limitazioni funzionali/ADL paziente → sempre ``sint``.
    """
    s = (line or "").strip()
    if not s:
        return "anam"
    if is_riga_limitazione_funzionale_paziente(s):
        return "sint"
    rem = bool(_RX_REMOTA.search(s))
    att = bool(_RX_ATTUALE.search(s))
    if att and not rem:
        return "sint"
    if rem and not att:
        return "anam"
    if att and rem:
        if re.search(r"(?i)in\s+et[aà]\s+(?:adolescenz|giovane)|a\s+\d{1,2}\s+anni", s):
            return "anam"
        return "sint"
    if re.search(r"(?i)\bda\s+(?:circa\s+)?\d|lenta\s+riduzione|ancora\s+presente\b", s):
        return "sint"
    return "anam"


def _iter_bullets(blob: str) -> List[str]:
    raw = (blob or "").strip()
    if not raw:
        return []
    raw = re.sub(r"(?i)^anamnesi\s*:\s*", "", raw, count=1).strip()
    lines: List[str] = []
    for ln in raw.replace("\r\n", "\n").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        if re.match(r"^[-*•]\s+", ln):
            lines.append(re.sub(r"^[-*•]\s+", "", ln).strip())
        elif ln.startswith("-") and len(ln) > 1:
            lines.append(ln[1:].strip())
        else:
            if lines and not re.match(r"^(?i)sintomi\s+riferiti", ln):
                lines[-1] = f"{lines[-1]} {ln}".strip()
            elif not re.match(r"^(?i)sintomi\s+riferiti", ln):
                lines.append(ln)
    return [x for x in lines if x and not is_step1_section_placeholder(x)]


def _format_bullets(items: List[str]) -> str:
    if not items:
        return ""
    return "\n".join(f"- {t}" for t in items)


def split_anamnesi_sintomi_bullets(blob: str) -> Tuple[str, str]:
    """Separa bullet/paragrafi in blocco Anamnesi misto → (anamnesi, sintomi)."""
    anam: List[str] = []
    sint: List[str] = []
    for bullet in _iter_bullets(blob):
        if classify_line_anamnesi_vs_sintomo(bullet) == "sint":
            sint.append(bullet)
        else:
            anam.append(bullet)
    return _format_bullets(anam), _format_bullets(sint)


def split_fact_to_anamnesi_sintomo(item: Dict[str, Any]) -> str:
    """``anam`` | ``sint`` da metadati fact Step 1."""
    if not isinstance(item, dict):
        return "anam"
    tipo = str(item.get("tipo") or "").strip().lower()
    temp = str(item.get("temporalita") or "").strip().lower()
    testo = str(item.get("testo") or "").strip()

    if tipo == "sintomo":
        return "sint"
    if tipo in ("anamnesi_remota", "comorbidita", "fattore_rischio"):
        return "anam"
    if tipo == "farmaco":
        return "anam" if temp in ("pregresso", "baseline", "") else "sint"
    if tipo == "storia_recente":
        return "sint" if temp == "attuale" else "anam"
    if temp == "attuale":
        return classify_line_anamnesi_vs_sintomo(testo)
    if temp in ("pregresso", "baseline"):
        return "anam"
    return classify_line_anamnesi_vs_sintomo(testo)


def split_facts_soggettivo(facts: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    anam: List[str] = []
    sint: List[str] = []
    for item in facts or []:
        if not isinstance(item, dict):
            continue
        testo = str(item.get("testo") or item.get("label") or "").strip()
        if not testo or is_step1_section_placeholder(testo):
            continue
        bucket = split_fact_to_anamnesi_sintomo(item)
        if bucket == "sint":
            sint.append(testo)
        else:
            anam.append(testo)
    return anam, sint


def format_soggettivo_anamnesi_sintomi(anamnesi: str, sintomi: str) -> str:
    """Corpo sezione ANAMNESI (Soggettivo) con sotto-sezioni."""
    a = (anamnesi or "").strip()
    s = (sintomi or "").strip()
    from core.clinical_extract_step1 import _PLACEHOLDER_TRASCRIZIONE

    ph = _PLACEHOLDER_TRASCRIZIONE
    return (
        "ANAMNESI (Soggettivo):\n"
        f"Anamnesi: {a or ph}\n"
        f"Sintomi riferiti: {s or ph}"
    )
