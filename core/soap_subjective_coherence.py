# -*- coding: utf-8 -*-
"""Coerenza Soggettivo: evita ripetizione anamnesi in descrizione_sintomi."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import List

_RE_ANAMNESIS_SENTENCE = re.compile(
    r"(?i)\b("
    r"ha\s+(?:avuto|subito)\s+(?:un\s+)?trauma|"
    r"trauma\s+cranico|"
    r"commozione\s+cerebrale|"
    r"frattura\s+del\s+naso|"
    r"ematoma\s+(?:intradurale|extradurale)|"
    r"perdita\s+di\s+conoscenza|"
    r"ha\s+subito\s+intervent\w*|"
    r"ha\s+inoltre\s+subito\s+intervent\w*|"
    r"intervent[oi]\s+chirurgic|"
    r"interventi\s+addominali\s+pregress|"
    r"riferisce\s+anche\s+interventi\s+addominali|"
    r"pulizia\s+artroscop|"
    r"distacco\s+tendineo|"
    r"distacco\s+epifisario|"
    r"protesi\s+(?:all.?)?anca|"
    r"coxartrosi\s+con\s+protesi|"
    r"in\s+adolescenza\s+ha\s+subito"
    r")\b"
)

_TOPIC_TOKENS = re.compile(r"[a-zàèéìòù]{4,}", re.IGNORECASE)

_STOP = frozenset(
    {
        "paziente",
        "riferisce",
        "inoltre",
        "anche",
        "stato",
        "sempre",
        "della",
        "delle",
        "degli",
        "nella",
        "nelle",
        "sono",
        "essere",
        "avere",
        "hanno",
        "aveva",
        "subito",
        "avuto",
        "interventi",
        "intervento",
        "chirurgici",
        "chirurgico",
        "pregressi",
        "pregresso",
    }
)


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOPIC_TOKENS.findall(text or "") if t.lower() not in _STOP}


def _overlap_ratio(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _split_sentences(text: str) -> List[str]:
    raw = (text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    return [p.strip() for p in parts if p.strip()]


def _sentence_covered_by_storia(sentence: str, storia: str, *, min_overlap: float = 0.45) -> bool:
    storia = (storia or "").strip()
    if not storia:
        return False
    if _overlap_ratio(sentence, storia) >= min_overlap:
        return True
    s_norm = re.sub(r"\s+", " ", sentence.lower())
    st_norm = re.sub(r"\s+", " ", storia.lower())
    if len(s_norm) >= 40 and s_norm in st_norm:
        return True
    for chunk in re.split(r"(?<=[.!?])\s+", storia):
        chunk = chunk.strip()
        if len(chunk) < 25:
            continue
        if SequenceMatcher(None, s_norm[:180], chunk.lower()[:180]).ratio() >= 0.72:
            return True
    return False


def _is_sintomo_attuale_sentence(sentence: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b("
            r"da\s+circa|"
            r"peggiorat|"
            r"riferisce\s+dolore|"
            r"lamenta|"
            r"limitazione\s+(?:del\s+)?movimento|"
            r"al\s+risveglio|"
            r"di\s+notte|"
            r"attualmente"
            r")\b",
            sentence,
        )
    )


def _should_drop_anamnesis_sentence(sentence: str, storia: str) -> bool:
    if not _RE_ANAMNESIS_SENTENCE.search(sentence):
        return False
    if _is_sintomo_attuale_sentence(sentence) and not re.search(
        r"(?i)\b(?:in\s+adolescenza|pregress[oi]?|intervent[oi]\s+chirurgic|trauma\s+cranico)\b",
        sentence,
    ):
        return False
    if _sentence_covered_by_storia(sentence, storia, min_overlap=0.35):
        return True
    if len(storia) >= 80 and not _is_sintomo_attuale_sentence(sentence):
        return True
    return False


def rimuovi_ripetizioni_anamnesi_in_sintomi(storia_clinica: str, descrizione_sintomi: str) -> str:
    """Rimuove da `descrizione_sintomi` frasi anamnestiche già presenti in `storia_clinica`."""
    storia = (storia_clinica or "").strip()
    sintomi = (descrizione_sintomi or "").strip()
    if not sintomi or not storia:
        return sintomi

    kept: List[str] = []
    for sent in _split_sentences(sintomi):
        if _should_drop_anamnesis_sentence(sent, storia):
            continue
        if (
            not _RE_ANAMNESIS_SENTENCE.search(sent)
            and _sentence_covered_by_storia(sent, storia)
            and len(sent) > 80
            and SequenceMatcher(
                None,
                re.sub(r"\s+", " ", sent.lower()),
                re.sub(r"\s+", " ", storia.lower()[: len(sent) + 200]),
            ).ratio()
            >= 0.65
        ):
            continue
        kept.append(sent)

    out = " ".join(kept).strip()
    if not out:
        for s in _split_sentences(sintomi):
            if not _RE_ANAMNESIS_SENTENCE.search(s):
                return s
        return sintomi[:400].strip()
    return out


def applica_coerenza_subjective(subjective: dict) -> dict:
    """Applica dedup anamnesi/sintomi in-place su dict subjective SOAP."""
    if not isinstance(subjective, dict):
        return subjective
    storia = subjective.get("storia_clinica")
    sintomi = subjective.get("descrizione_sintomi")
    if isinstance(storia, str) and isinstance(sintomi, str) and sintomi.strip():
        subjective["descrizione_sintomi"] = rimuovi_ripetizioni_anamnesi_in_sintomi(
            storia, sintomi
        )
    return subjective
