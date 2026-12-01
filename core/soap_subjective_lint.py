# -*- coding: utf-8 -*-
"""Lint leggero su Subjective dopo output AI (human-in-the-loop)."""
from __future__ import annotations

import json
import re
from typing import Any, List

# Formulazioni tipiche di voce clinico/terapista nel Soggettivo (depurazione + lint)
_PATTERNS: List[str] = [
    r"\bil\s+terapista\b",
    r"\bla\s+terapista\b",
    r"\bterapista\s+(?:conferma|valuta|riferisce|osserva|rileva|dichiara|sottolinea|nota|spiega|indica)\b",
    r"\bil\s+clinico\b",
    r"\bla\s+clinica\b",
    r"\bsecondo\s+il\s+(?:terapista|clinico|operatore)\b",
    r"\bsecondo\s+la\s+(?:terapista|clinica)\b",
    r"\blo\s+operatore\s+(?:conferma|valuta)\b",
    r"\bbei\s+sentito\s+(?:dal\s+)?terapista\b",
    r"\bil\s+medico\s+(?:conferma|valuta)\b",
    r"\b(?:osservo|osserviamo|noto|rilevo|constato)\s+che\b",
    r"\bdal\s+punto\s+di\s+vista\s+(?:clinico|tecnico)\b",
    r"\bin\s+valutazione\s+clinica\b",
    r"\bla\s+valutazione\s+(?:mostra|evidenzia|rileva)\b",
    r"\besame\s+obiettivo\s*:\s*",
    r"\besplorazione\s+(?:clinica|fisica)\b",
    r"\bil\s+colloquio\s+evidenzia\s+che\s+il\s+terapista\b",
    # Domande anamnestiche in 2ª persona (dialogo ASR copiato in S)
    r"^\s*mi\s+dici\s+(?:se|cosa|come|quando)\b",
    r"^\s*mi\s+(?:pu[oò]|puoi|potrebbe|sa)\s+dire\b",
    r"^\s*mi\s+racconti\b",
    r"^\s*(?:hai|ha)\s+avuto\s+(?:altri\s+)?(?:interventi|operazioni|chirurg)\w*\b",
    r"^\s*(?:hai|ha)\s+(?:mai\s+)?(?:fatto|subito)\s+(?:altri\s+)?(?:interventi|operazioni)\b",
    r"^\s*(?:ci\s+sono|c['’][eè])\s+stati\s+(?:altri\s+)?(?:interventi|sintomi)\b",
    r"^\s*(?:pu[oò]|puoi)\s+(?:descrivermi|spiegarmi|ripetermi)\b",
    r"^\s*(?:mi\s+)?(?:confermi|ripeti|spiega)\s+(?:se|che)\b",
    # Didattica / spiegazione al paziente (prima persona o "noi"), spesso scambiata per voce paziente
    r"\bcome\s+vede\b",  # rivolgersi al paziente (Lei) in seduta
    r"\bvedrai\s+che\b",
    r"\bnon\s+vorrei\s+far\s+vedere\b",
    r"\bnoi\s+dobbiamo\b",
    r"\bnoi\s+andiamo\s+a\s+sollecitare\b",
    r"\bdi\s+fondo\s+noi\s+dobbiamo\b",
    r"\bio\s+chiedo\b",  # terapista richiede movimento; diverso da «io non riesco»
    r"\bperò\s+come\s+vede\b",
    r"\bil\s+cervello\s+ha\s+perso\b",
    r"\b(?:dobbiamo|dovremmo)\s+rieducare\b",
    r"\bcontrollo\s+motorio\b.{0,50}\briacquis",
    r"\bcompens\w*.{0,80}\bottenere\s+poco\b",
    r"\bquando\s+riusciamo\s+a\b",
    # Esito esame / palpazione in voce clinica (non motivo di consulto del paziente)
    r"\ball['']esame\s+(?:obiettivo\s+)?(?:mostra|documenta|evidenzia|conferma)\b",
    r"\ball['']ispezione\s+(?:si\s+)?(?:nota|rileva|evidenzia)\b",
    r"\balla\s+palpazione\s+(?:si\s+)?(?:rileva|nota|evidenzia|mostra)\b",
    r"\b(?:durante|in)\s+(?:la\s+)?(?:valutazione|seduta)\s+(?:funzionale|clinica)\s+(?:si\s+)?(?:osserva|rileva|constata)\b",
    r"\b(?:mobilità|rom)\s+(?:viene\s+)?(?:misurata|valutata|testata)\b",
    r"\bil\s+terapista\s+(?:rileva|osserva|nota|constata|documenta)\b",
]

# Domanda terapista incastonata (anche dopo bullet «- », non solo a inizio frase)
_RE_INLINE_THERAPIST_Q = re.compile(
    r"(?i)(?:^|[.!:;\n]\s*|[-–—•*]\s*)("
    r"mi\s+dici\s+(?:se|cosa|come|quando)\b[^?]{0,220}\?"
    r"|mi\s+(?:pu[oò]|puoi|potrebbe)\s+dire\b[^?]{0,220}\?"
    r"|(?:hai|ha)\s+avuto\s+(?:altri\s+)?(?:interventi|operazioni)\w*\b[^?]{0,140}\?"
    r")",
)

# Anche senza prefisso (domanda incollata a metà riga anamnesi)
_RE_EMBEDDED_THERAPIST_Q = re.compile(
    r"(?i)\b("
    r"mi\s+dici\s+(?:se|cosa|come|quando)\b[^?]{0,220}\?"
    r"|mi\s+(?:pu[oò]|puoi|potrebbe)\s+dire\b[^?]{0,220}\?"
    r")",
)

# Token clinici/comuni: non vanno rimossi come «ASR salad» davanti a sì/no
_ASR_PEEL_STOP = frozenset(
    {
        "anni",
        "anno",
        "mesi",
        "mese",
        "settimane",
        "settimana",
        "giorni",
        "giorno",
        "destra",
        "sinistra",
        "bilaterale",
        "età",
        "eta",
        "ernia",
        "operata",
        "operato",
        "operati",
        "intervento",
        "interventi",
        "chirurgico",
        "chirurgica",
        "trauma",
        "frattura",
        "dolore",
        "riferisce",
        "anamnesi",
        "comorbidità",
        "comorbidita",
        "patologica",
        "volta",
        "volte",
        "due",
        "tre",
        "quattro",
    }
)
_RE_ASR_CLINICAL_TOKEN = re.compile(
    r"(?i)(?:ernia|operat|chirurg|frattur|intervent|trauma|dolor|lomb|cervic|"
    r"ginocchi|spalla|anca|età|eta|anni|mese|giorn)"
)
_RE_YN_DENIAL_AT = re.compile(
    r"(?i)\b(?:no|nò|si|sì)(?:\s+(?:no|nò))?\b[,.]?\s*"
    r"(?:non\s+ho|non\s+ne\s+ho|nessun)"
)

_RE_DENY_OTHER_SURGERY = re.compile(
    r"(?i)(?:^|(?<=\s))no(?:\s+no)?[,.]?\s*non\s+ho\s+"
    r"(?:nessun[oa]?|altri)(?:\s+\w+){0,6}\.?"
)


def _strip_asr_salad_before_yn(text: str) -> str:
    """Toglie gibberish ASR subito prima di un diniego sì/no, senza mangiare fatti clinici."""
    if not text:
        return text
    m = _RE_YN_DENIAL_AT.search(text)
    if not m:
        return text
    before = text[: m.start()]
    words = before.split()
    if not words:
        return text
    peel = 0
    for w in reversed(words):
        wl = re.sub(r"^[^\wàèéìòù]+|[^\wàèéìòù]+$", "", w, flags=re.IGNORECASE).lower()
        if not wl or len(wl) < 3:
            break
        if wl in _ASR_PEEL_STOP or _RE_ASR_CLINICAL_TOKEN.search(wl):
            break
        if not re.fullmatch(r"[a-zàèéìòù']{3,}", wl, flags=re.IGNORECASE):
            break
        peel += 1
        if peel >= 6:
            break
    if peel < 1:
        return text
    new_before = " ".join(words[:-peel]).rstrip()
    return f"{new_before} {text[m.start():]}".strip() if new_before else text[m.start() :].strip()


def _normalize_subjective(soap: Any) -> Any:
    if not isinstance(soap, dict):
        return None
    subj = soap.get("subjective")
    if isinstance(subj, str):
        try:
            return json.loads(subj)
        except (json.JSONDecodeError, TypeError):
            return None
    if isinstance(subj, dict):
        return subj
    return None


def _sentence_looks_like_therapist_voice(sentence: str) -> bool:
    if not isinstance(sentence, str) or len(sentence.strip()) < 5:
        return False
    low = sentence.lower()
    # eccezione: è ancora voce paziente se racconta cosa ha sentito/fatto col terapista in modo esplicito
    if re.search(
        r"\b(?:il\s+paziente|paziente|riferisce|dice|afferma|sostiene|racconta)\b.{0,80}\bterapista\b",
        low,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        return False
    # eccezione: paziente che nega o descrive propria difficoltà (non confondere con "io chiedo" del terapista)
    if re.search(
        r"^(?:io\s+)?(?:non\s+)?(?:ho|riesco|capisco|senti)\b",
        low.strip(),
        flags=re.IGNORECASE,
    ) and not re.search(r"\bio\s+chiedo\b", low):
        return False
    for pat in _PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return True
    return False


def strip_therapist_voice_from_text(text: str) -> str:
    """
    Rimuove frasi/segmenti che suonano in voce terapista/clinico (o dialogo ASR).
    Se la rimozione svuoterebbe il testo, restituisce l'originale.
    """
    if not isinstance(text, str) or not text.strip():
        return text
    # Togli domande anamnestiche incastonate (dialogo ASR → S / storia)
    cleaned = _RE_INLINE_THERAPIST_Q.sub(" ", text)
    cleaned = _RE_EMBEDDED_THERAPIST_Q.sub(" ", cleaned)
    # spezza per frasi (punto, punto escl., newline) e bullet « - »
    chunks = re.split(r"(?<=[.!?])\s+|\n+|(?<=\s)[-–—•*]\s+", cleaned)
    kept: List[str] = []
    for ch in chunks:
        t = ch.strip(" \t-–—•*")
        if not t:
            continue
        if _sentence_looks_like_therapist_voice(t):
            # es. «Io no No, in realtà è solo che io chiedo…» → conserva il diniego del paziente
            m_pref = re.match(
                r"^(?i)(io\s+no(?:\s+no)?)\s*[,.]?\s*(.+)$",
                t,
            )
            if m_pref:
                rest = m_pref.group(2).strip()
                if rest and _sentence_looks_like_therapist_voice(rest):
                    kept.append(m_pref.group(1).strip())
                    continue
                kept.append(t)
                continue
            continue
        # ASR word-salad prima di sì/no (es. «Contradermi adorf duplice No non ho…»)
        t = _strip_asr_salad_before_yn(t)
        # Normalizza diniego interventi in prosa clinica breve
        t = _RE_DENY_OTHER_SURGERY.sub(
            " Nega altri interventi chirurgici oltre a quelli già riferiti.",
            t,
        ).strip()
        if t:
            kept.append(t)
    out = " ".join(kept).strip()
    # Passata finale sul blob (ASR/diniego restati a metà riga dopo merge bullet)
    out = _strip_asr_salad_before_yn(out)
    out = _RE_DENY_OTHER_SURGERY.sub(
        " Nega altri interventi chirurgici oltre a quelli già riferiti.",
        out,
    )
    # ripulisci bullet doppi / spazi
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([,.;:])", r"\1", out)
    out = out.strip()
    if len(out) < 20 and len(text) > 40:
        return text
    return out if out else text


_RE_BULLET_LINE = re.compile(r"^\s*[-–—•*]\s*(.+)$")


def strip_therapist_voice_preserva_righe(text: str) -> str:
    """Come ``strip_therapist_voice_from_text`` ma una riga = un fatto.

    ``storia_clinica`` è un blocco a bullet (un evento APR per riga): unire le
    righe in un unico paragrafo genera mashup anamnestici.
    """
    if not isinstance(text, str) or "\n" not in text:
        return strip_therapist_voice_from_text(text)
    out: List[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if not raw.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        m = _RE_BULLET_LINE.match(raw)
        body = (m.group(1) if m else raw).strip()
        cleaned = str(strip_therapist_voice_from_text(body) or "").strip()
        if not cleaned:
            continue
        out.append(f"- {cleaned}" if m else cleaned)
    return "\n".join(out).strip() or text


def _strip_field(val: Any, *, preserva_righe: bool = False) -> Any:
    if isinstance(val, str):
        if preserva_righe:
            return strip_therapist_voice_preserva_righe(val)
        return strip_therapist_voice_from_text(val)
    if isinstance(val, dict):
        out = {}
        for k, v in val.items():
            out[k] = (
                _strip_field(v, preserva_righe=preserva_righe)
                if isinstance(v, (str, dict))
                else v
            )
        return out
    return val


def strip_therapist_voice_from_subjective_dict(soap: Any) -> Any:
    """Applica strip a descrizione_sintomi e storia_clinica (anche dict annidati)."""
    if not isinstance(soap, dict):
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    for key in ("descrizione_sintomi", "storia_clinica"):
        if key not in sub:
            continue
        new = _strip_field(sub.get(key), preserva_righe=(key == "storia_clinica"))
        if new != sub.get(key):
            sub[key] = new
    soap["subjective"] = sub
    return soap


def collect_subjective_lint_warnings(soap: Any) -> List[str]:
    """
    Restituisce avvisi qualitativi (non blocca il salvataggio).
    Utile per rilevare contaminazione S con voce del terapista.
    """
    subj = _normalize_subjective(soap)
    if not subj:
        return []
    parts: List[str] = []
    for key in ("descrizione_sintomi", "storia_clinica"):
        text = subj.get(key)
        if isinstance(text, dict):
            text = " ".join(str(v) for v in text.values() if isinstance(v, str))
        if isinstance(text, str) and text.strip():
            parts.append(text)
    if not parts:
        return []
    low = " ".join(parts).lower()
    for pat in _PATTERNS:
        if re.search(pat, low, flags=re.IGNORECASE):
            return [
                "In **Soggettivo** (`descrizione_sintomi` / `storia_clinica`) compare testo plausibilmente da "
                "**esame/terapista** o dialogo ASR (es. «mi dici se…», «il terapista conferma…»). "
                "Va depurato o spostato in **Obiettivo** / **Valutazione**. Verifica in modifica."
            ]
    if re.search(r"\bmi\s+dici\s+(?:se|cosa|come|quando)\b", low):
        return [
            "In **Soggettivo** compare una domanda anamnestica in 2ª persona (dialogo ASR). "
            "Va rimossa dalla Storia clinica / descrizione sintomi."
        ]
    return []
