# -*- coding: utf-8 -*-
"""
Differenziazione Termine WHO (EN) per strato/fonte — regole corpus-general.

P1 / ICD (sintomi_anamnesi, HPI) → termine orientato al sintomo/diagnosi
  (es. Cervical spine pain / ME84.0).

P3 / ICF (icf_terapista, funzionamento_o_a, asse ICF) → titolo funzione ICF
  (es. Mobility of joint functions (cervical) / b710), mai la frase sintomo ICD
  dello stesso tema anatomico.

Usato da: ``termine_ricerca_who_auto``, colonna Termine WHO in griglia,
seeding ICF da O/DS, ricerca auto (query ICF senza omogeneizzazione ICD).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Tuple

# Titoli ufficiali ICF (EN) per stem usati in P3 / esame.
_ICF_TITLE_EN: Dict[str, str] = {
    "b280": "Sensation of pain",
    "b710": "Mobility of joint functions",
    "b7100": "Mobility of a single joint",
    "b7101": "Mobility of several joints",
    "b715": "Stability of joint functions",
    "b730": "Muscle power functions",
    "b735": "Muscle tone functions",
    "b760": "Control of voluntary movement functions",
    "b770": "Gait pattern functions",
    "b780": "Sensations related to muscles and movement functions",
    "s75002": "Structure of ankle and foot",
    "s720": "Structure of shoulder region",
    "s7202": "Joints of shoulder region",
}

# IT etichette funzione (seeding DS) → titolo EN
_ICF_LABEL_IT_EN: Tuple[Tuple[str, str], ...] = (
    (r"(?i)\bmobilit\w*\s+(di\s+una\s+singola\s+articolazione|articolare)\b", "Mobility of joint functions"),
    (r"(?i)\bmobilit\w*\b", "Mobility of joint functions"),
    (r"(?i)\btono\s+muscolare\b", "Muscle tone functions"),
    (r"(?i)\bforza\s+muscolare\b", "Muscle power functions"),
    (r"(?i)\bstabilit\w*\s+articolare\b", "Stability of joint functions"),
    (r"(?i)\bdolore\s+alla\s+palpazione\b", "Sensation of pain"),
    (r"(?i)\blimitazione\s+funzionale\b", "Mobility of joint functions"),
)

_DISTRETTO_EN: Dict[str, str] = {
    "cervicale": "cervical",
    "lombare": "lumbar",
    "dorsale": "thoracic",
    "rachide": "spine",
    "spalla": "shoulder",
    "gomito": "elbow",
    "polso": "wrist",
    "mano": "hand",
    "anca": "hip",
    "ginocchio": "knee",
    "caviglia": "ankle",
    "piede": "foot",
    "alluce": "hallux",
    "atm": "TMJ",
    "bacino": "pelvis",
    "torace": "thorax",
    "gamba": "leg",
    "coscia": "thigh",
    "achille": "Achilles",
}

_RX_ICF_TITLE_EN = re.compile(
    r"(?i)\b("
    r"mobility of (?:a single joint|several joints|joint functions)|"
    r"muscle tone functions|muscle power functions|"
    r"stability of joint functions|sensation of pain|"
    r"control of voluntary movement|gait pattern functions|"
    r"sensations related to muscles|structure of\b"
    r")"
)

# Frasi tipiche MMS/ICD-11 che non devono finire come Termine WHO su P3 ICF.
_RX_ICD_SYMPTOM_EN = re.compile(
    r"(?i)\b("
    r"cervical(?:\s+spine)?\s+pain|neck\s+pain|low\s+back\s+pain|"
    r"back\s+pain|spine\s+pain|pain\s+in\s+joint|"
    r"sprain|strain or sprain|fracture of|osteoarthritis of|"
    r"essential hypertension|contusion of"
    r")\b"
)

_FONTI_ICF_P3 = frozenset(
    {
        "icf_terapista",
        "funzionamento_o_a",
    }
)

_ORIGINI_ICF_DS = frozenset(
    {
        "accorpato_nodo_regione",
        "disfunzione_somatica",
        "ds_strutturata",
    }
)


def _s(v: Any) -> str:
    return str(v or "").strip()


def _norm_icf_code(raw: Any) -> str:
    c = _s(raw).lower().replace(" ", "")
    if c.startswith("icf:"):
        c = c[4:]
    return c


def codice_icf_da_voce(row: Optional[dict]) -> str:
    """Stem ICF dalla voce (codice_icf / codice se stile ICF)."""
    if not isinstance(row, dict):
        return ""
    for k in ("codice_icf", "codice"):
        c = _norm_icf_code(row.get(k))
        if not c or c in ("n/d", "nd", "—", "-"):
            continue
        if re.match(r"^[bsde]\d", c, re.I):
            return c
    return ""


def voce_is_icf_p3(row: Optional[dict]) -> bool:
    """True se la voce è strato P3 / asse ICF (non ICD sintomo P1)."""
    if not isinstance(row, dict):
        return False
    fonte = _s(row.get("fonte_codifica")).lower()
    if fonte in _FONTI_ICF_P3:
        return True
    origine = _s(row.get("origine_codifica")).lower()
    if origine in _ORIGINI_ICF_DS:
        return True
    amb = _s(row.get("ambito_ui")).lower()
    if amb in ("p3_valutazione_o", "p3", "valutazione_o"):
        return True
    tipo = _s(row.get("tipo")).upper()
    if tipo == "ICF":
        return True
    if _s(row.get("codice_icf")):
        return True
    return bool(codice_icf_da_voce(row))


def titolo_icf_en_da_codice(codice_icf: str) -> str:
    """Titolo ufficiale ICF EN per stem (fallback: stem stesso)."""
    c = _norm_icf_code(codice_icf)
    if not c:
        return ""
    if c in _ICF_TITLE_EN:
        return _ICF_TITLE_EN[c]
    # Prefisso più lungo prima (b7100 prima di b710)
    for stem in sorted(_ICF_TITLE_EN.keys(), key=len, reverse=True):
        if c == stem or c.startswith(stem):
            return _ICF_TITLE_EN[stem]
    return ""


def _titolo_icf_en_da_testo_it(blob: str) -> str:
    t = _s(blob)
    if not t:
        return ""
    for rx, en in _ICF_LABEL_IT_EN:
        if re.search(rx, t):
            return en
    return ""


def distretto_en_da_voce(row: Optional[dict]) -> str:
    """Qualificatore anatomico EN (cervical, lumbar, …) se attestato."""
    if not isinstance(row, dict):
        return ""
    for k in ("distretto_icf", "regione_anatomica", "localizzazione_distretto"):
        key = _s(row.get(k)).lower().replace(" ", "_")
        if key in _DISTRETTO_EN:
            return _DISTRETTO_EN[key]
        # etichetta IT grezza
        for it, en in _DISTRETTO_EN.items():
            if it in key:
                return en
    try:
        from core.codici_pdf_distretto import regione_anatomica_key

        rk = regione_anatomica_key(row)
        if rk in _DISTRETTO_EN:
            return _DISTRETTO_EN[rk]
    except Exception:
        pass
    return ""


def _sembra_titolo_icf_en(testo: str) -> bool:
    return bool(_RX_ICF_TITLE_EN.search(_s(testo)))


def sembra_frase_sintomo_icd_en(testo: str) -> bool:
    """True se il testo è tipico ICD/MMS sintomo (da non riusare su P3 ICF)."""
    t = _s(testo)
    if not t:
        return False
    if _sembra_titolo_icf_en(t):
        return False
    return bool(_RX_ICD_SYMPTOM_EN.search(t))


def format_termine_icf_en(titolo: str, distretto_en: str = "") -> str:
    """«Mobility of joint functions (cervical)» oppure solo il titolo."""
    tit = " ".join(_s(titolo).split())
    if not tit:
        return ""
    d = _s(distretto_en)
    if d and d.lower() not in tit.lower():
        return f"{tit} ({d})"[:140]
    return tit[:140]


def termine_who_icf_da_voce(row: Optional[dict]) -> str:
    """
    Termine WHO (EN) per voce P3/ICF: titolo funzione, non sintomo ICD.

    Priorità:
    1. descrizione_codice / descrizione / termine_who_operatore se già titolo ICF EN
       (scarta frasi sintomo ICD omogeneizzate per errore);
    2. titolo ufficiale da codice_icf;
    3. mappa etichetta IT in condizione (Mobilità articolare → Mobility…);
    4. fallback generico Mobility… se codice assente ma fonte ICF.
    """
    if not isinstance(row, dict):
        return ""
    dist = distretto_en_da_voce(row)
    code = codice_icf_da_voce(row)

    for k in ("descrizione_codice", "descrizione", "termine_who_operatore", "condition"):
        raw = _s(row.get(k))
        if len(raw) < 3:
            continue
        if sembra_frase_sintomo_icd_en(raw):
            continue
        if _sembra_titolo_icf_en(raw):
            # Togli eventuale prefisso «b710 — »
            cleaned = re.sub(r"(?i)^[bsde]\d[\w.]*\s*[—\-–:]\s*", "", raw).strip()
            return format_termine_icf_en(cleaned or raw, dist)

    from_code = titolo_icf_en_da_codice(code) if code else ""
    if from_code:
        return format_termine_icf_en(from_code, dist)

    blob_it = " ".join(
        _s(row.get(k))
        for k in ("condizione", "motivazione", "citazione_colloquio", "evidenza_testuale")
    )
    from_it = _titolo_icf_en_da_testo_it(blob_it)
    if from_it:
        return format_termine_icf_en(from_it, dist)

    if voce_is_icf_p3(row):
        return format_termine_icf_en("Mobility of joint functions", dist)
    return ""


def arricchisci_voce_icf_termine_who(row: Dict[str, Any]) -> Dict[str, Any]:
    """
    In seeding P3: imposta ``descrizione_codice`` / ``termine_who_operatore`` EN ICF
    senza toccare la ``condizione`` IT clinica (B710 — Mobilità…).
    Non sovrascrive lock operatore su termine_who già valorizzato.
    """
    if not isinstance(row, dict) or not voce_is_icf_p3(row):
        return row
    out = dict(row)
    term = termine_who_icf_da_voce(out)
    if not term:
        return out
    base_title = titolo_icf_en_da_codice(codice_icf_da_voce(out)) or term
    # descrizione_codice = titolo ufficiale senza qualificatore distretto
    cur_desc = _s(out.get("descrizione_codice")) or _s(out.get("descrizione"))
    if not cur_desc or sembra_frase_sintomo_icd_en(cur_desc) or not _sembra_titolo_icf_en(cur_desc):
        out["descrizione_codice"] = base_title
        out["descrizione"] = base_title
    locked = bool(out.get("lock_modifica_operatore")) and bool(_s(out.get("termine_who_operatore")))
    if not locked:
        cur_two = _s(out.get("termine_who_operatore"))
        if not cur_two or sembra_frase_sintomo_icd_en(cur_two) or not _sembra_titolo_icf_en(cur_two):
            out["termine_who_operatore"] = term
    return out
