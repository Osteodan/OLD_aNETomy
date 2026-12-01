# -*- coding: utf-8 -*-
"""Rilevatore **deterministico** di interventi chirurgici dall'anamnesi.

Motivazione (richiesta utente): la baseline/anamnesi remota deve contenere gli
**interventi chirurgici** (oltre a malattie croniche e farmaci). Finora venivano
codificati solo se combaciavano con una lista fissa di regole (`_BASELINE_RULES`):
una trasposizione del nervo ulnare, una protesi di ginocchio, ecc. **non** previste
in lista venivano perse.

Qui niente lista chiusa: si riconosce la *morfologia* dell'intervento (operato/
intervento/protesi/artroscopia/trasposizione/osteosintesi/...) escludendo i falsi
positivi non-chirurgici (intervento fisioterapico/riabilitativo/conservativo), si
estrae il **distretto** quando presente e si emette una riga `pregresso`
(`codice N/D`, da verificare dall'operatore) ancorata al testo.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Procedure esplicitamente chirurgiche: la sola presenza implica intervento.
_RX_PROC_CHIR = re.compile(
    r"(?i)\b("
    r"protesi|artroprotesi|artroscop|artrodes|osteosintesi|sintesi\s+(?:con\s+)?(?:placca|viti|chiodo)|"
    r"trasposizion[ei]\s+(?:del\s+)?nervo|trasposizion[ei]\s+nervosa|"
    r"meniscectom|menisectom|tenotom|tenorraf|tenodes|capsuloplast|"
    r"ricostruzion[ei]\s+(?:del\s+)?(?:legamento|lca|lcp|crociato)|"
    r"laminectom|discectom|nucleoplast|artroprotes|emilaminectom|"
    r"erni(?:oplast|otom)|appendicectom|colecistectom|tonsillectom|isterectom|"
    r"decompression[ei]\s+(?:del\s+)?(?:nervo|canale)|release\s+(?:del\s+)?(?:tunnel|nervo)|"
    r"by[\s-]?pass|stent|safenectom|settoplast|rinosettoplast|mastoplast|"
    r"asportazion[ei]|exeresi|resezion[ei]|fissazione\s+(?:interna|esterna)"
    r")"
)

# Marker generici di intervento: chirurgici solo se NON in contesto non-chirurgico.
_RX_INTERVENTO_GEN = re.compile(r"(?i)\b(intervent[oi]|operat[oaie]|operazion[ei]|chirurgic[ohaei])\b")
# Negazioni: "non ... operato", "mai operato", "nessun intervento", "senza intervento".
_RX_NEGAZIONE = re.compile(
    r"(?i)\b(?:non|mai|nessun\w*|senza|negato|escluso)\b[^.;]{0,40}?"
    r"(?:intervent|operat|operazion|chirurgic|protesi|artroscop)"
)
_RX_NON_CHIRURGICO = re.compile(
    r"(?i)\b("
    r"fisioterap|riabilitativ|riabilitazion|conservativ|osteopat|manipolat|manual[ei]|"
    r"nutrizional|dietetic|psicolog|posturale|educativ|farmacolog|infiltrat|infiltrazion|"
    r"logoped|odontoiatric|ortodont"
    r")"
)

# Distretti anatomici (substring → etichetta canonica). Ordine: più specifici prima.
_DISTRETTI: tuple[tuple[str, str], ...] = (
    ("nervo ulnare", "nervo ulnare"),
    ("nervo mediano", "nervo mediano"),
    ("tunnel carpale", "tunnel carpale"),
    ("tendine d'achille", "tendine d'Achille"),
    ("tendine di achille", "tendine d'Achille"),
    ("achille", "tendine d'Achille"),
    ("crociato", "ginocchio"),
    ("menisco", "ginocchio"),
    ("rotul", "ginocchio"),
    ("ginocchio", "ginocchio"),
    ("anca", "anca"),
    ("spalla", "spalla"),
    ("cuffia dei rotatori", "spalla"),
    ("gomito", "gomito"),
    ("polso", "polso"),
    ("scafoide", "polso"),
    ("mano", "mano"),
    ("dito", "mano/piede"),
    ("alluce", "avampiede"),
    ("metatars", "avampiede"),
    ("caviglia", "caviglia"),
    ("malleol", "caviglia"),
    ("piede", "piede"),
    ("omero", "omero"),
    ("radio", "avambraccio"),
    ("ulna", "avambraccio"),
    ("femore", "femore"),
    ("tibia", "gamba"),
    ("rachide", "rachide"),
    ("colonna", "rachide"),
    ("vertebr", "rachide"),
    ("lombare", "rachide lombare"),
    ("cervicale", "rachide cervicale"),
    ("dorsale", "rachide dorsale"),
    ("disco", "rachide"),
    ("setto nasale", "naso"),
    ("naso", "naso"),
    ("appendice", "addome"),
    ("colecist", "addome"),
    ("ernia inguinale", "addome"),
    ("addom", "addome"),
    ("prostat", "prostata"),
    ("utero", "utero"),
    ("tonsill", "tonsille"),
)

_MAX_LEN_COND = 140


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def _split_frasi(testo: str) -> List[str]:
    """Spezza in frasi/righe: separatori di riga, bullet e punteggiatura forte."""
    if not testo:
        return []
    raw = re.split(r"[\r\n]+|(?<=[.;])\s+|\u2022|·| - ", str(testo))
    out: List[str] = []
    for r in raw:
        s = re.sub(r"^[\s\-•·*]+", "", str(r or "")).strip()
        if s:
            out.append(s)
    return out


def _e_chirurgica(frase: str) -> bool:
    if _RX_NEGAZIONE.search(frase):
        return False
    if _RX_PROC_CHIR.search(frase):
        return True
    if _RX_INTERVENTO_GEN.search(frase) and not _RX_NON_CHIRURGICO.search(frase):
        return True
    return False


def _distretto(frase: str) -> str:
    f = _norm(frase)
    for kw, label in _DISTRETTI:
        if kw in f:
            return label
    return ""


def _condizione_pulita(frase: str) -> str:
    """Etichetta sintetica leggibile a partire dalla frase d'origine."""
    s = re.sub(r"\s+", " ", str(frase or "").strip())
    s = re.sub(r"^(in\s+)?(infanzia|gioventù|gioventu|adolescenza|età\s+\w+)[,:]?\s*", "", s, flags=re.IGNORECASE)
    if len(s) > _MAX_LEN_COND:
        s = s[:_MAX_LEN_COND].rsplit(" ", 1)[0].rstrip(",;") + "…"
    return s[:1].upper() + s[1:] if s else s


def estrai_interventi_chirurgici(testo: str) -> List[Dict[str, str]]:
    """Estrae interventi chirurgici da testo libero (anamnesi/narrativa).

    Restituisce voci ``{"frase", "distretto", "condizione"}`` deduplicate per
    (distretto, fingerprint procedura).
    """
    visti: set[str] = set()
    out: List[Dict[str, str]] = []
    for frase in _split_frasi(testo):
        if not _e_chirurgica(frase):
            continue
        distretto = _distretto(frase)
        # Fingerprint: distretto + tipo procedura esplicita (se presente) → niente doppioni.
        proc = ""
        m = _RX_PROC_CHIR.search(frase)
        if m:
            proc = _norm(m.group(1))[:6]
        key = f"{distretto}|{proc}" if (distretto or proc) else _norm(frase)[:40]
        if key in visti:
            continue
        visti.add(key)
        out.append(
            {
                "frase": frase.strip(),
                "distretto": distretto,
                "condizione": _condizione_pulita(frase),
            }
        )
    return out


def _riga_intervento(item: Dict[str, str]) -> Dict[str, Any]:
    cond = item.get("condizione") or "Pregresso intervento chirurgico"
    return {
        "codice": "N/D",
        "codice_icd11": "N/D",
        "condizione": cond,
        "descrizione_codice": "History of surgical procedure",
        "tipo": "pregresso",
        "fonte_codifica": "anamnesi_remota_intervento",
        "categoria": "Anamnesi remota",
        "sezione_ui": "codici_soap",
        "problema_n": None,
        "vas_condizione": 0,
        "confidenza": "media",
        "stato_pipeline": "da_verificare_operatore",
        "stato_rilevazione": "🤖 Automatica",
        "origine_codifica": "intervento_chirurgico_da_anamnesi",
        "distretto_intervento": item.get("distretto") or "",
        # NB: niente `motivazione` (verrebbe usata come etichetta del problema da
        # `_label_codice`, sporcando il display). Audit in chiave dedicata.
        "nota_audit": f"Riporto deterministico intervento chirurgico da anamnesi: {item.get('frase','')[:180]}",
    }


def righe_codici_interventi(testo: str) -> List[Dict[str, Any]]:
    """Righe-codice ``pregresso`` (N/D) per ogni intervento riconosciuto nel testo."""
    return [_riga_intervento(it) for it in estrai_interventi_chirurgici(testo)]
