# -*- coding: utf-8 -*-
"""Proiezione Anamnesi S ↔ Codici P2 (path legacy — soft/auto in quarantena).

Dal 2026-09 soft-ripopola mid-pipeline e ``allinea_storia_apr_ssot_da_p2``
sono spenti se ``ANAMNESIS_LEGACY_WRITERS=0`` (default). Vedi
``core/anamnesis_quarantine.py``.

La CTA ``esegui_ripopola_anamnesi_manuale`` resta **sempre attiva** come
correzione operatore (P2→``storia_clinica``), anche con quarantena ON.

**Regola storica (legacy ON):** i soli eventi P2 erano trattati come SSOT per
``subjective.storia_clinica``; soft-ripopola / allinea riscrivevano S in automatico.
Quel ciclo auto non è «100%» — quarantena mirata, file non cancellati.

Formato bullet (CTA / legacy ON):
``- <voce IT P2> — <dettaglio se utile> [WHO: <termine IT|codice>]``
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core.anamnesis_quarantine import (
    anamnesis_legacy_writers_enabled,
    log_anamnesis_quarantine_allow,
    log_anamnesis_quarantine_skip,
)

logger = logging.getLogger(__name__)

_RX_MOTIV_DA_STORIA = re.compile(
    r"(?is)^\s*Da\s+storia\s+clinica\s*\(\s*SOAP\s*S\s*\)\s*:\s*(.+?)\s*$"
)
_RX_MOTIV_ALTRI_PREF = re.compile(
    r"(?is)^\s*(?:Riporto\s+deterministico\s+da\s+anamnesi\s+remota|"
    r"Prima\s+documentazione\s+in\s+seduta[^:]*|"
    r"Da\s+interventi\s+chirurgici\s*\(\s*SOAP\s*S\s*\))\s*:\s*(.+?)\s*$"
)
_RX_TERAPIA_ASSOCIATA = re.compile(
    r"(?is)\s*\[\s*Terapia\s+cronica\s+associata\s*:[^\]]*\]\s*"
)
_RX_HISTORY_EN = re.compile(r"(?i)^\s*History\s+of\b")
_RX_TRONCO = re.compile(r"(?i)\b(?:con|per|di|a|e|un|una|il|la|lo|gli|le)\s*$")
_RX_ORFANO = re.compile(
    r"(?i)^\s*(?:per\s+la\s+qual[ei]|per\s+cui|della\s+qual[ei]|"
    r"e\s+assume|ed\s+assume|e\s+prende|ed\s+ha)\b"
)
# Clause relative/connettive orfane mid-frase (dopo virgola o point)
_RX_CLAUSOLA_ORFANA = re.compile(
    r"(?is)\s*[,;:]?\s*(?:per\s+la\s+qual[ei]|per\s+cui|della\s+qual[ei]|"
    r"(?:e|ed)\s+assume|(?:e|ed)\s+prende)\b.*"
)
_RX_MULTI_EVENTO = re.compile(
    r"(?i)\b(?:e\s+trauma|;\s*|e\s+un\s+incidente|,\s+un\s+incidente|"
    r"e\s+(?:un[oa]?\s+)?frattura|,\s+(?:un[oa]?\s+)?frattura|"
    r"e\s+(?:un[oa]?\s+)?(?:ematoma|distacco|intervento)|"
    r",\s+(?:un[oa]?\s+)?(?:ematoma|distacco)|e\s+ematoma)\b"
)
_RX_LEAD_CON_TRONCO = re.compile(r"(?i)\b(?:con|per|di|a|e|un|una)\s*$")
_RX_NARRATIVA_POVERA = re.compile(
    r"(?i)^\s*(?:tra\s+i\s+\d|il\s+paziente|per\s+la\s+qual|"
    r"e\s+assume|ed\s+assume|un\s+incidente|viene\s+per|"
    r"riferisce\s+inoltre)\b"
)
_RX_WHO_TAG = re.compile(r"(?i)\[who:\s*[^\]]+\]")

# Label IT corte per regole baseline note (lead del bullet).
_LABEL_IT_DA_RULE: Dict[str, str] = {
    "frattura_omero": "Frattura dell'omero sinistro (pregressa)",
    "frattura_scafoide_polso": "Frattura scafoide/polso sinistro (pregressa)",
    "distacco_epifisario_radio": "Distacco epifisario del radio (pregresso)",
    "trauma_craniofacciale": "Trauma cranio-facciale / commozione (pregresso)",
    "frattura_naso": "Frattura del naso (pregressa)",
    "ematoma_intradurale_extradurale": "Ematoma intracranico (intra/extradurale)",
    "protesi_anca_bilaterale": "Protesi anca bilaterale (pregressa)",
    "coxartrosi": "Coxartrosi (pregressa)",
    "protesi_anca_sinistra": "Intervento/protesi anca sinistra",
    "protesi_anca_destra": "Intervento/protesi anca destra",
    "intervento_spalla_sinistra": "Intervento spalla sinistra (pregresso)",
    "intervento_spalla_destra": "Intervento spalla destra (pregresso)",
    "epicondilite_gomito": "Epicondilite/intervento gomito destro (pregresso)",
    "interventi_addominali": "Interventi chirurgici addominali (pregressi)",
    "psa": "PSA elevato / ipertrofia prostatica",
    "calcificazioni_coronarie": "Calcificazioni coronariche",
    "ipertensione": "Ipertensione arteriosa (in terapia)",
    "ipercolesterolemia": "Ipercolesterolemia (in terapia)",
    "diabete": "Diabete mellito",
    "aritmia": "Aritmia cardiaca (pregressa)",
    "terapia_cardioaspirina": "Terapia antiaggregante (cardioaspirina)",
    "terapia_dimagrante": "Terapia dimagrante farmacologica",
    "bruxismo_bite": "Bruxismo / uso di bite (pregresso)",
    "frattura_radio_ulna": "Frattura radio-ulna (pregressa)",
    "distorsione_caviglia": "Distorsione di caviglia (pregressa)",
    "trauma_contusione_spalla": "Trauma/contusione spalla (pregresso)",
    "intervento_nervo_ulnare": "Intervento al nervo ulnare (pregresso)",
}

# Termine WHO preferibilmente IT (catalogo baseline EN → IT).
_WHO_IT_DA_RULE: Dict[str, str] = {
    "frattura_omero": "Frattura dell'omero sinistro",
    "frattura_scafoide_polso": "Frattura del polso/scafoide sinistro",
    "distacco_epifisario_radio": "Lesione epifisaria del radio",
    "trauma_craniofacciale": "Trauma cranio-facciale / commozione",
    "frattura_naso": "Frattura del naso",
    "ematoma_intradurale_extradurale": "Ematoma intracranico",
    "protesi_anca_bilaterale": "Artroplastica bilaterale d'anca",
    "coxartrosi": "Coxartrosi / osteoartrosi dell'anca",
    "protesi_anca_sinistra": "Artroplastica/intervento anca sinistra",
    "protesi_anca_destra": "Artroplastica/intervento anca destra",
    "intervento_spalla_sinistra": "Chirurgia/fissazione spalla sinistra",
    "intervento_spalla_destra": "Chirurgia tendinea spalla destra",
    "epicondilite_gomito": "Epicondilite/intervento gomito destro",
    "interventi_addominali": "Chirurgia addominale",
    "psa": "PSA elevato / ipertrofia prostatica",
    "calcificazioni_coronarie": "Calcificazioni delle arterie coronarie",
    "ipertensione": "Ipertensione arteriosa",
    "ipercolesterolemia": "Ipercolesterolemia",
    "diabete": "Diabete mellito",
    "aritmia": "Aritmia cardiaca",
    "terapia_cardioaspirina": "Terapia antiaggregante preventiva",
    "terapia_dimagrante": "Farmacoterapia per controllo del peso",
    "bruxismo_bite": "Bruxismo / parafunzione dentofacciale",
    "frattura_radio_ulna": "Frattura radio-ulna",
    "distorsione_caviglia": "Distorsione di caviglia",
    "trauma_contusione_spalla": "Trauma/contusione di spalla",
    "intervento_nervo_ulnare": "Intervento al nervo ulnare",
}

# Condizioni EN del catalogo (e varianti tipiche in griglia) → termine WHO IT.
_CONDITION_EN_TO_WHO_IT: Dict[str, str] = {
    "history of fracture of left humerus": "Frattura dell'omero sinistro",
    "fracture of left humerus (history)": "Frattura dell'omero sinistro",
    "history of left wrist/scaphoid fracture": "Frattura del polso/scafoide sinistro",
    "fracture of scaphoid/wrist (history)": "Frattura del polso/scafoide sinistro",
    "history of epiphyseal injury of radius": "Lesione epifisaria del radio",
    "epiphyseal injury of radius (history)": "Lesione epifisaria del radio",
    "history of craniofacial trauma / concussion": "Trauma cranio-facciale / commozione",
    "craniofacial trauma or concussion (history)": "Trauma cranio-facciale / commozione",
    "history of nasal fracture": "Frattura del naso",
    "nasal fracture (history)": "Frattura del naso",
    "history of intracranial hematoma": "Ematoma intracranico",
    "intracranial hematoma (history)": "Ematoma intracranico",
    "history of bilateral hip arthroplasty": "Artroplastica bilaterale d'anca",
    "bilateral hip arthroplasty (history)": "Artroplastica bilaterale d'anca",
    "hip osteoarthritis": "Coxartrosi / osteoartrosi dell'anca",
    "osteoarthritis of hip": "Coxartrosi / osteoartrosi dell'anca",
    "history of left hip arthroplasty/intervention": "Artroplastica/intervento anca sinistra",
    "left hip intervention / arthroplasty (history)": "Artroplastica/intervento anca sinistra",
    "history of right hip arthroplasty/intervention": "Artroplastica/intervento anca destra",
    "right hip intervention / arthroplasty (history)": "Artroplastica/intervento anca destra",
    "history of left shoulder surgery / fixation": "Chirurgia/fissazione spalla sinistra",
    "left shoulder surgical fixation (history)": "Chirurgia/fissazione spalla sinistra",
    "history of right shoulder tendon surgery": "Chirurgia tendinea spalla destra",
    "right shoulder tendon surgery (history)": "Chirurgia tendinea spalla destra",
    "history of right elbow epicondylitis/intervention": "Epicondilite/intervento gomito destro",
    "right elbow epicondylitis/intervention (history)": "Epicondilite/intervento gomito destro",
    "history of abdominal surgery": "Chirurgia addominale",
    "abdominal surgery (history)": "Chirurgia addominale",
    "raised prostate specific antigen / prostate enlargement": "PSA elevato / ipertrofia prostatica",
    "raised psa / prostate enlargement": "PSA elevato / ipertrofia prostatica",
    "coronary artery calcification": "Calcificazioni delle arterie coronarie",
    "hypertension": "Ipertensione arteriosa",
    "hypercholesterolaemia": "Ipercolesterolemia",
    "hypercholesterolemia": "Ipercolesterolemia",
    "diabetes mellitus": "Diabete mellito",
    "cardiac arrhythmia": "Aritmia cardiaca",
    "cardiac arrhythmia (history)": "Aritmia cardiaca",
    "antiplatelet preventive therapy": "Terapia antiaggregante preventiva",
    "antiplatelet therapy (history)": "Terapia antiaggregante preventiva",
    "weight-management pharmacotherapy": "Farmacoterapia per controllo del peso",
    "weight-management drug therapy (history)": "Farmacoterapia per controllo del peso",
    "bruxism / teeth grinding (history)": "Bruxismo / parafunzione dentofacciale",
    "dentofacial parafunctional disorder / bruxism (history)": "Bruxismo / parafunzione dentofacciale",
}

_GENERIC_COVER_STOP = frozenset(
    {
        "pregressa",
        "pregresso",
        "pregressi",
        "baseline",
        "anamnesi",
        "storia",
        "clinica",
        "patologica",
        "remota",
        "history",
        "terapia",
        "intervento",
        "frattura",  # troppo generico da solo (naso vs omero)
        "trauma",
    }
)

# Token clinici per capire se una regola è già coperta da una frase estratta.
_RULE_COVER_TOKENS: Dict[str, Tuple[str, ...]] = {
    "frattura_omero": ("omero",),
    "frattura_scafoide_polso": ("scafoide", "polso"),
    "distacco_epifisario_radio": ("epifisario", "radio"),
    "trauma_craniofacciale": ("cranio", "commozion", "facciale"),
    "frattura_naso": ("naso",),
    "ematoma_intradurale_extradurale": ("ematoma", "intradural", "extradural"),
    "protesi_anca_bilaterale": ("anca", "bilater"),
    "coxartrosi": ("coxartrosi",),
    "protesi_anca_sinistra": ("anca", "protesi", "artroplastica"),
    "protesi_anca_destra": ("anca", "protesi", "artroplastica"),
    "intervento_spalla_sinistra": ("spalla",),
    "intervento_spalla_destra": ("spalla",),
    "epicondilite_gomito": ("epicondilit", "gomito"),
    "interventi_addominali": ("addominal",),
    "psa": ("psa", "prostat"),
    "calcificazioni_coronarie": ("coronar",),
    "ipertensione": ("ipertension", "pressione"),
    "ipercolesterolemia": ("colesterol", "statin"),
    "diabete": ("diabete", "metformina", "jardiance"),
    "aritmia": ("aritmia", "fibrillaz"),
    "terapia_cardioaspirina": ("cardioaspirina", "antiaggregant"),
    "terapia_dimagrante": ("dimagr", "liraglutide", "semaglutide", "mugiaro"),
    "bruxismo_bite": ("brux", "bite", "digrign"),
}

# Sinonimi clinici per dedup gemelli (WHO vs plain / label alternate).
# Merge solo stesso evento: naso↔ossa nasali, trauma cranico↔cranio-facciale, ecc.
_CONCEPT_SYNONYM_GROUPS: Tuple[frozenset, ...] = (
    frozenset({"naso", "nasale", "nasali"}),
    frozenset({"cranico", "cranio", "craniofacciale", "facciale", "commozione", "commozion"}),
    frozenset({"psa", "prostat", "prostatica", "prostatico", "ipertrofia"}),
    frozenset({"cardioaspirina", "antiaggregant", "antiaggregante"}),
    frozenset({"ipertension", "ipertensione", "pressione"}),
    frozenset({"omero", "omerale"}),
    frozenset({"coxartrosi", "osteoartrosi"}),
)


def _norm_key(s: str) -> str:
    return " ".join(str(s or "").lower().split())


def _tokeni_clinici_lead(frase: str) -> set:
    """Token ≥3 char del lead (senza WHO/coda), per match sinonimi."""
    core = re.sub(r"\s*\[who:[^\]]*\]\s*", "", _norm_key(frase), flags=re.I)
    core = core.split(" — ", 1)[0].strip()
    return {
        w
        for w in re.findall(r"[a-zàèéìòù0-9]{3,}", core)
        if w not in _GENERIC_COVER_STOP
    }


def _gruppi_sinonimo_toccati(tokens: set) -> frozenset:
    hit: set = set()
    for i, grp in enumerate(_CONCEPT_SYNONYM_GROUPS):
        if tokens & grp:
            hit.add(i)
    return frozenset(hit)


def _stesso_concetto_sinonimo(a: str, b: str) -> bool:
    """True se due lead descrivono lo stesso evento via sinonimi (naso/ossa nasali…)."""
    ta, tb = _tokeni_clinici_lead(a), _tokeni_clinici_lead(b)
    if not ta or not tb:
        return False
    ga, gb = _gruppi_sinonimo_toccati(ta), _gruppi_sinonimo_toccati(tb)
    if not ga or not gb or not (ga & gb):
        return False
    # Stesso gruppo sinonimo + stesso tipo evento (frattura/trauma/terapia/psa…)
    tip_a = set()
    tip_b = set()
    for tip, pats in (
        ("frattura", ("frattura", "fracture")),
        ("trauma", ("trauma", "commozion")),
        ("psa", ("psa", "prostat")),
        ("antiagg", ("cardioaspirina", "antiaggregant")),
        ("htn", ("ipertension", "pressione")),
        ("protesi", ("protesi", "artroplastica", "intervento")),
        ("cox", ("coxartrosi", "osteoartrosi")),
    ):
        if any(p in " ".join(ta) for p in pats) or ta & set(pats):
            tip_a.add(tip)
        if any(p in " ".join(tb) for p in pats) or tb & set(pats):
            tip_b.add(tip)
    if tip_a and tip_b and not (tip_a & tip_b):
        return False
    # Lateralità diversa → eventi distinti (anca sx ≠ anca dx)
    lat_a = {x for x in ta if x.startswith("sinistr") or x.startswith("destr")}
    lat_b = {x for x in tb if x.startswith("sinistr") or x.startswith("destr")}
    if lat_a and lat_b and not (lat_a & lat_b):
        return False
    return True


def _reverse_condition_en_to_who_it() -> Dict[str, str]:
    """IT label (norm) → EN condition catalogo."""
    rev: Dict[str, str] = {}
    for en, it in _CONDITION_EN_TO_WHO_IT.items():
        nk = _norm_key(it)
        if nk and nk not in rev:
            rev[nk] = en
    for rule, it in _WHO_IT_DA_RULE.items():
        nk = _norm_key(it)
        if not nk or nk in rev:
            continue
        try:
            from core.codici_anamnesi_baseline import baseline_condition_en_da_rule

            en_rule = baseline_condition_en_da_rule(rule)
            if en_rule:
                rev[nk] = en_rule
        except Exception:
            pass
    return rev


def en_condition_da_termine_who_it(testo: str) -> str:
    """
    Mapping IT→EN per termini WHO P2 (etichette ripopola S / griglia IT).

    Usa il catalogo ``_CONDITION_EN_TO_WHO_IT`` (inverso) e ``_WHO_IT_DA_RULE``.
    Ritorna stringa EN da usare in ricerca MMS/WHO, o '' se nessun match.
    Non inventa termini fuori catalogo.
    """
    t = str(testo or "").strip()
    if not t:
        return ""
    nk = _norm_key(t)
    if not nk:
        return ""
    # Già chiave EN del catalogo → restituisci forma canonica
    for en in _CONDITION_EN_TO_WHO_IT:
        if _norm_key(en) == nk:
            return en
    rev = _reverse_condition_en_to_who_it()
    if nk in rev:
        return rev[nk]
    return ""


def en_condition_da_baseline_rule_name(rule_name: str) -> str:
    """Condition EN del catalogo baseline da ``baseline_rule_name``."""
    rname = str(rule_name or "").strip()
    if not rname:
        return ""
    try:
        from core.codici_anamnesi_baseline import baseline_condition_en_da_rule

        return baseline_condition_en_da_rule(rname) or ""
    except Exception:
        return ""


_RX_SOLO_MARKDOWN_H = re.compile(r"^#{1,6}\s*$")
_RX_MARKDOWN_H_LINE = re.compile(r"(?m)^#{1,6}\s*.*$")


def storia_clinica_senza_contenuto(storia: Any) -> bool:
    """True se storia vuota o solo stub markdown (es. ``###`` da compose box vuoto)."""
    t = str(storia or "").strip()
    if not t:
        return True
    if _RX_SOLO_MARKDOWN_H.fullmatch(t):
        return True
    cleaned = _RX_MARKDOWN_H_LINE.sub("", t)
    cleaned = re.sub(r"(?m)^[-*•]\s*$", "", cleaned)
    cleaned = re.sub(r"\s+", "", cleaned)
    return not cleaned


def _p2_visibile_in_griglia_codici(item: dict) -> bool:
    """Stesso criterio UI Codici: condizione o codice (≠ N/A) presenti."""
    if not isinstance(item, dict):
        return False
    codice_val = (
        item.get("codice") or item.get("codice_icd11") or item.get("codice_osics") or ""
    )
    condizione = item.get("condizione") or item.get("diagnosis") or ""
    if str(codice_val).strip() and str(codice_val).strip().upper() != "N/A":
        return True
    if str(condizione).strip():
        return True
    return False


def _is_p2_apr_row(item: dict) -> bool:
    """True solo per voci P2 (anamnesi/comorbidità/storia). Mai P1 né P3."""
    if not isinstance(item, dict):
        return False
    amb = str(item.get("ambito_ui") or "").strip().lower()
    tipo = str(item.get("tipo") or item.get("tipologia") or "").strip().lower()
    # Hard exclude: priorità/ambito P1 (motivi attuali) e P3 (valutazione O)
    if amb in (
        "p1_attuali",
        "motivo_seduta",
        "p1",
        "p3_valutazione_o",
        "valutazione_o",
        "p3",
    ):
        return False
    if tipo in ("attuale", "valutazione_o", "p1", "p3", "esame"):
        # Anche se baseline_rule_name presente: se tipizzato P1/P3 resta fuori Anamnesi
        if amb not in ("p2_baseline", "baseline_cronica", "p2", "costante"):
            return False
    # Dolore/limitazione attuale anche se taggato P2 per errore
    blob_sint = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "descrizione_codice", "descrizione")
    )
    if re.search(
        r"(?i)\b(?:dolore|limitaz|rigidit|fastid|pain|stiffness|algia)\b",
        blob_sint,
    ) and not re.search(
        r"(?i)\b(?:intervento|protesi|chirurg|artroplast|history\s+of|"
        r"anamnesi\s+remot|in\s+et[aà]\s|frattura|fracture|trauma)\b",
        blob_sint,
    ):
        return False
    if tipo in ("pregresso", "baseline", "anamnesi", "p2"):
        return True
    if amb in ("p2_baseline", "baseline_cronica", "p2", "costante"):
        return True
    cat = str(item.get("categoria") or "").strip().lower()
    if "anamnesi" in cat or "baseline" in cat or "pregress" in cat or "comorbid" in cat:
        return True
    if item.get("baseline_rule_name") or item.get("baseline_riallineato_da_storia"):
        return True
    # Manuale / ricerca WHO: solo se chiaramente P2 (no P1/P3)
    try:
        from core.codici_sync_soap_s_o import voce_e_inserimento_manuale_operatore

        if voce_e_inserimento_manuale_operatore(item):
            if amb in ("p2_baseline", "baseline_cronica", "p2", "costante"):
                return True
            if tipo in ("pregresso", "baseline", "anamnesi", "p2"):
                return True
            mot = str(item.get("motivazione") or item.get("citazione_anamnesi") or "")
            if re.search(
                r"(?i)\b(?:anamnesi|storia\s+clinica|pregress|soap\s*s|baseline|comorbid)\b",
                mot,
            ):
                return True
    except Exception:
        pass
    try:
        from core.codici_anamnesi_baseline import (
            codice_e_regola_baseline_structural,
            codice_e_voce_baseline_p2,
        )

        if codice_e_regola_baseline_structural(item):
            return True
        if codice_e_voce_baseline_p2(item):
            return True
    except Exception:
        pass
    return False


def _pulisci_frase_apr(raw: str) -> str:
    t = str(raw or "").strip()
    if not t:
        return ""
    m = _RX_MOTIV_DA_STORIA.match(t)
    if m:
        t = m.group(1).strip()
    else:
        m2 = _RX_MOTIV_ALTRI_PREF.match(t)
        if m2:
            t = m2.group(1).strip()
    t = _RX_TERAPIA_ASSOCIATA.sub(" ", t).strip()
    t = re.sub(r"\s+", " ", t).strip(" .-;")
    return t


_RX_WHO_TAG_APERTO = re.compile(r"(?i)\[who:\s*[^\]]*$")
# Stem mid-word tipici da motivazioni griglia tagliate (~200 char): «dell'omer», «frattu», «per ten»
_RX_TRONCO_MIDWORD = re.compile(
    r"(?i)(?:"
    r"\bun\s+in\b|"
    r"\bfrattu\b|"
    r"\bartroplastica/\w{0,12}|"
    r"un\s+incid|"
    r"\bdell['']?\s*$|"
    r"\bcon\s+distacco\s*$|"
    r"\bdell['']omer\b|"
    r"\b(?:omer|scafoi|epifisar|tendinos|artroscop|intervent|artroplast|"
    r"distacc|commozion|intradural)\s*$|"
    r"\bper\s+ten\s*$"
    r")"
)
# Chiusura clinica completa (non tronco): «dell'omero» ok, «dell'omer» no
_RX_CHIUSURA_CLINICA_OK = re.compile(
    r"(?i)\b(?:prevenzione|da operare|jardiance\)|metformina\)|del naso|"
    r"dell['']omero|cardioaspirina|anni|pregress[oaie]?|"
    r"sinistr[oaie]?|destr[oaie]?|bilaterale)\s*$"
)


def _frase_tronca(frase: str) -> bool:
    t = str(frase or "").strip()
    if not t:
        return True
    if _RX_TRONCO.search(t):
        return True
    # Tag WHO non chiuso / mid-word tipici da motivazioni tagliate in griglia
    if _RX_WHO_TAG_APERTO.search(t) or _RX_TRONCO_MIDWORD.search(t):
        return True
    # Motivazioni tagliate a ~200–230 char spesso finiscono mid-clause
    if len(t) >= 180 and not re.search(r"[.!?)]\s*$", t):
        if _RX_CHIUSURA_CLINICA_OK.search(t):
            return False
        return True
    # Tronchi medi (~80–180) senza chiusura e senza keyword clinica finale
    if len(t) >= 80 and not re.search(r"[.!?)\]]\s*$", t):
        if _RX_CHIUSURA_CLINICA_OK.search(t):
            return False
        # Finale sospetto: articolo/preposizione + frammento corto
        if re.search(r"(?i)\b(?:un|una|il|la|lo|del|della|dei|delle|con|per)\s+\w{1,4}\s*$", t):
            return True
        # Taglio mid-frase dopo virgola («… extradurale, perdita»)
        if re.search(r",\s+\w{3,}\s*$", t):
            return True
    return False


# Marker anatomici per regola: se compaiono in coda di un'altra regola → leak mashup.
_RULE_ANATOMY_MARKERS: Dict[str, Tuple[str, ...]] = {
    "frattura_omero": ("omero", "omerale"),
    "frattura_scafoide_polso": ("scafoide",),
    "distacco_epifisario_radio": ("epifisario", "distacco"),
    "trauma_craniofacciale": ("cranio", "commozion", "facciale"),
    "frattura_naso": ("naso",),
    "ematoma_intradurale_extradurale": ("ematoma", "intradural", "extradural"),
    "protesi_anca_bilaterale": ("bilater",),
    "coxartrosi": ("coxartrosi",),
    "protesi_anca_sinistra": ("anca",),
    "protesi_anca_destra": ("anca",),
    "intervento_spalla_sinistra": ("spalla",),
    "intervento_spalla_destra": ("spalla",),
    "epicondilite_gomito": ("epicondilit", "gomito"),
    "interventi_addominali": ("addominal",),
    "psa": ("psa", "prostat"),
    "calcificazioni_coronarie": ("coronar",),
    "ipertensione": ("ipertension",),
    "ipercolesterolemia": ("colesterol",),
    "diabete": ("diabete", "metformina"),
    "aritmia": ("aritmia", "fibrillaz"),
    "terapia_cardioaspirina": ("cardioaspirina", "antiaggregant"),
    "bruxismo_bite": ("brux", "bite"),
}


def _token_propri_regola(rname: str) -> set:
    own = set(_RULE_COVER_TOKENS.get(rname) or ())
    own |= set(_RULE_ANATOMY_MARKERS.get(rname) or ())
    return own


def _anatomie_aliene_in_testo(testo: str, rname: str) -> bool:
    """True se il testo porta marker di un'altra regola P2 (mashup in coda)."""
    nk = _norm_key(testo)
    if not nk or not rname:
        return False
    own = _token_propri_regola(rname)
    for other, marks in _RULE_ANATOMY_MARKERS.items():
        if other == rname:
            continue
        for m in marks:
            if m not in nk:
                continue
            if m in own:
                continue
            # «radio» in distacco vs frattura_radio_ulna: ok se own ha radio
            if any(m == o or m.startswith(o) or o.startswith(m) for o in own if len(o) >= 4):
                continue
            return True
    return False


def _strip_clausole_aliene(dettaglio: str, rname: str) -> str:
    """Tieni solo clausole allineate alla regola; drop mashup «… e una frattura omero»."""
    t = str(dettaglio or "").strip()
    if not t or not rname:
        return t
    if not _anatomie_aliene_in_testo(t, rname):
        return t
    tokens = tuple(_token_propri_regola(rname))
    if not tokens:
        return ""
    pezzi = re.split(
        r"(?i)\s*(?:,\s*(?:e\s+)?|;|\.\s+|\be\s+(?:un[oa]?\s+)?)\s*",
        t,
    )
    pezzi = [p.strip(" .;,") for p in pezzi if p and len(p.strip()) >= 6]
    propri = [
        p
        for p in pezzi
        if any(tok in _norm_key(p) for tok in tokens)
        and not _anatomie_aliene_in_testo(p, rname)
    ]
    if not propri:
        span = _estrai_span_token_regola(t, tokens)
        span = _sanitizza_dettaglio_orfani(span or "")
        if (
            span
            and not _frase_tronca(span)
            and not _anatomie_aliene_in_testo(span, rname)
        ):
            return span
        return ""
    out = propri[0]
    if _frase_tronca(out) or _anatomie_aliene_in_testo(out, rname):
        return ""
    return out


def _motivo_orfano(frase: str) -> bool:
    """Frammenti relativi/connettivi non usabili come lead né come coda ambigua."""
    t = str(frase or "").strip()
    if not t:
        return True
    if _RX_ORFANO.match(t):
        return True
    if _frase_tronca(t):
        return True
    return False


def _looks_english_clinical(frase: str) -> bool:
    t = str(frase or "").strip()
    if not t:
        return False
    if _RX_HISTORY_EN.match(t):
        return True
    # Condizioni catalogo baseline tipiche senza History of
    nk = _norm_key(t)
    if nk in _CONDITION_EN_TO_WHO_IT:
        return True
    if re.search(
        r"(?i)\b(?:hypertension|diabetes mellitus|hypercholesterola?emia|"
        r"osteoarthritis|arthroplasty|antiplatelet|bruise|fracture of)\b",
        t,
    ):
        return True
    return False


def _traduci_condition_en(raw: str) -> str:
    t = _pulisci_frase_apr(raw)
    if not t:
        return ""
    nk = _norm_key(t)
    if nk in _CONDITION_EN_TO_WHO_IT:
        return _CONDITION_EN_TO_WHO_IT[nk]
    # Strip "History of " e riprova
    stripped = _RX_HISTORY_EN.sub("", t).strip()
    nk2 = _norm_key(stripped)
    if nk2 and nk2 in _CONDITION_EN_TO_WHO_IT:
        return _CONDITION_EN_TO_WHO_IT[nk2]
    # Chiave "history of X" → prova X
    if nk.startswith("history of "):
        tail = nk[len("history of ") :]
        if tail in _CONDITION_EN_TO_WHO_IT:
            return _CONDITION_EN_TO_WHO_IT[tail]
    return ""


_RX_HISTORY_OF_STRIP = re.compile(r"(?i)^\s*history\s+of\s+")

# Lessico minimo EN→IT per condition WHO senza mapping dedicato (voci manuali).
_EN_WORD_IT: Tuple[Tuple[str, str], ...] = (
    (r"\bfracture\b", "frattura"),
    (r"\binjury\b", "lesione"),
    (r"\btrauma\b", "trauma"),
    (r"\bsurgery\b", "chirurgia"),
    (r"\bintervention\b", "intervento"),
    (r"\barthroplasty\b", "artroplastica"),
    (r"\bosteoarthritis\b", "osteoartrosi"),
    (r"\bhypertension\b", "ipertensione"),
    (r"\bdiabetes mellitus\b", "diabete mellito"),
    (r"\bdiabetes\b", "diabete"),
    (r"\basthma\b", "asma"),
    (r"\bchronic kidney disease\b", "malattia renale cronica"),
    (r"\bleft\b", "sinistro/a"),
    (r"\bright\b", "destro/a"),
    (r"\bbilateral\b", "bilaterale"),
    (r"\bhip\b", "anca"),
    (r"\bshoulder\b", "spalla"),
    (r"\belbow\b", "gomito"),
    (r"\bwrist\b", "polso"),
    (r"\bknee\b", "ginocchio"),
    (r"\bnasal\b", "nasale"),
    (r"\bhumerus\b", "omero"),
    (r"\bintracranial\b", "intracranico/a"),
    (r"\bhematoma\b", "ematoma"),
    (r"\bhaematoma\b", "ematoma"),
    (r"\bconcussion\b", "commozione"),
    (r"\bantiplatelet\b", "antiaggregante"),
    (r"\bpreventive therapy\b", "terapia preventiva"),
    (r"\b\(history\)\b", "(pregresso)"),
)


def _humanizza_condition_en(raw: str) -> str:
    """Label IT ragionevole da condition EN (catalogo, lessico minimo, o titolo ripulito)."""
    t = _pulisci_frase_apr(raw)
    if not t:
        return ""
    mapped = _traduci_condition_en(t)
    if mapped:
        return mapped
    core = _RX_HISTORY_OF_STRIP.sub("", t).strip()
    if not core:
        return ""
    if re.search(r"[àèéìòù]", core) or re.search(
        r"(?i)\b(?:frattura|intervento|protesi|diabete|ipertensione|anamnesi|"
        r"pregress|terapia|asma|artrosi|malattia)\b",
        core,
    ):
        return core[0].upper() + core[1:] if core[0].islower() else core
    out = core
    for pat, repl in _EN_WORD_IT:
        out = re.sub(pat, repl, out, flags=re.I)
    out = re.sub(r"\s+", " ", out).strip(" .,;")
    if not out:
        return ""
    return out[0].upper() + out[1:] if out[0].islower() else out


def _fallback_label_da_riga(item: dict) -> str:
    """Label IT da regola baseline / condizione (mai inventa oltre il codice)."""
    rname = str(item.get("baseline_rule_name") or "").strip()
    if rname in _LABEL_IT_DA_RULE:
        return _LABEL_IT_DA_RULE[rname]
    if rname.startswith("intervento_libero:") or rname.startswith("anamnesi_patologica:"):
        tail = rname.split(":", 1)[-1].strip().replace("_", " ")
        if len(tail) >= 8:
            return tail[0].upper() + tail[1:]
    if rname.startswith("apr_atom:"):
        cit = str(item.get("citazione_anamnesi") or item.get("condizione") or "").strip()
        if len(cit) >= 8:
            return cit[0].upper() + cit[1:] if cit[0].islower() else cit
        tail = rname.split(":", 1)[-1].strip().replace("_", " ")
        if len(tail) >= 8:
            return tail[0].upper() + tail[1:]
    if rname and ":" not in rname and len(rname) >= 4:
        human = rname.replace("_", " ").strip()
        if human:
            return human[0].upper() + human[1:]
    for key in (
        "termine_who_operatore",
        "descrizione",
        "descrizione_codice",
        "condizione",
        "condition",
    ):
        raw = str(item.get(key) or "")
        if not raw.strip():
            continue
        it = _humanizza_condition_en(raw)
        if it and len(it) >= 4:
            return it
    return ""


def _voce_clinica_it(item: dict) -> str:
    """Voce usata nel codice / concetto P2 in italiano (lead obbligatorio)."""
    label = _fallback_label_da_riga(item)
    if label:
        return label.rstrip(" .;,")
    for key in ("condizione", "condition", "descrizione_codice", "descrizione"):
        frase = _pulisci_frase_apr(str(item.get(key) or ""))
        if frase and len(frase) >= 4:
            if _RX_HISTORY_EN.match(frase):
                frase = _RX_HISTORY_EN.sub("", frase).strip()
            if frase:
                return frase[0].upper() + frase[1:] if frase[0].islower() else frase
    stem = _codice_who_stem(item)
    if stem:
        return f"Condizione clinica ({stem})"
    return ""


def _codice_who_stem(item: dict) -> str:
    for key in ("codice_icd11", "codice", "icd11", "codice_icf"):
        c = str(item.get(key) or "").strip()
        if c and c.upper() not in ("N/D", "N/A", "-", "—"):
            return c.upper().replace(" ", "")[:16]
    return ""


def _termine_who_it(item: dict) -> str:
    """Termine WHO preferibilmente IT; altrimenti stem codice."""
    rname = str(item.get("baseline_rule_name") or "").strip()
    if rname in _WHO_IT_DA_RULE:
        return _WHO_IT_DA_RULE[rname]
    stem = _codice_who_stem(item)
    for key in (
        "termine_who_operatore",
        "condizione",
        "condition",
        "descrizione_codice",
        "descrizione",
    ):
        raw = str(item.get(key) or "")
        if not raw.strip():
            continue
        it = _traduci_condition_en(raw)
        if it:
            return it
        frase = _pulisci_frase_apr(raw)
        if not frase:
            continue
        if key == "termine_who_operatore" and not _looks_english_clinical(frase):
            return frase
        human = _humanizza_condition_en(frase)
        # Se humanizzazione ha prodotto IT (non ancora pieno di lemma EN), usala
        if human and not re.search(
            r"(?i)\b(?:fracture|history|injury|surgery|arthroplasty|of the)\b",
            human,
        ):
            return human
    return stem


def _frase_motivazione_raw(item: dict) -> str:
    for key in ("citazione_anamnesi", "motivazione", "motivazioni"):
        frase = _pulisci_frase_apr(str(item.get(key) or ""))
        if not frase or _looks_english_clinical(frase) or len(frase) < 8:
            continue
        # Boilerplate UI (inserimento WHO) non è dettaglio clinico
        if re.search(
            r"(?i)^\s*(?:inserito\s+da\s+ricerca\s+who|codice\s+who\s+in\s+griglia|"
            r"evidenza\s+minima|da\s+verificare)\b",
            frase,
        ):
            continue
        return frase
    return ""


def _atomizza_motivazione(frase: str) -> List[str]:
    if not frase:
        return []
    try:
        from core.soap_extract_quality import _ripulisci_atomo_apr, _spezza_atomi_apr
    except Exception:
        return [frase.rstrip(" .;,")]
    parts = _spezza_atomi_apr(frase) or [frase]
    out_p: List[str] = []
    for p in parts:
        cleaned = (_ripulisci_atomo_apr(p) or p or "").strip()
        if len(cleaned) >= 8:
            out_p.append(cleaned.rstrip(" .;,"))
    return out_p or [frase.rstrip(" .;,")]


def _surplus_oltre_label(dettaglio: str, label: str) -> str:
    """Se dettaglio = label (+ coda), ritorna solo la coda clinica utile."""
    d = str(dettaglio or "").strip()
    l = str(label or "").strip()
    if not d or not l:
        return ""
    l_core = re.sub(r"\s*\([^)]*\)\s*$", "", l).strip()
    for cand in (l, l_core):
        if not cand:
            continue
        if d.lower().startswith(cand.lower()):
            rest = d[len(cand) :].strip(" —–-:;,.")
            if len(rest) >= 3:
                return rest[0].upper() + rest[1:] if rest[0].islower() else rest
    # Label token-prefix (es. «Diabete mellito» ⊂ «Diabete mellito tipo 2 …»)
    dk = _norm_key(d)
    lk = _norm_key(l_core or l)
    if lk and dk.startswith(lk) and len(dk) > len(lk) + 2:
        # Ricostruisci coda dal testo originale dopo le prime N parole del label
        n_lab = len((l_core or l).split())
        parts = d.split()
        if len(parts) > n_lab:
            rest = " ".join(parts[n_lab:]).strip(" —–-:;,.")
            if len(rest) >= 3:
                return rest[0].upper() + rest[1:] if rest[0].islower() else rest
    return ""


def _dettaglio_ridondante(dettaglio: str, label: str) -> bool:
    dk = _norm_key(dettaglio)
    lk = _norm_key(label)
    if not dk or not lk:
        return True
    if dk == lk or dk in lk:
        return True
    # Label prefisso del dettaglio: non ridondante se c'è coda clinica
    if lk in dk and _surplus_oltre_label(dettaglio, label):
        return False
    if lk in dk:
        return True
    # Quasi stessi token clinici (label già dice tutto)
    d_toks = {w for w in re.findall(r"[a-zàèéìòù]{4,}", dk) if w not in _GENERIC_COVER_STOP}
    l_toks = {w for w in re.findall(r"[a-zàèéìòù]{4,}", lk) if w not in _GENERIC_COVER_STOP}
    if d_toks and l_toks and d_toks <= l_toks:
        return True
    return False


def _sanitizza_dettaglio_orfani(frase: str) -> str:
    """Taglia clause relative/orfane mid-frase; non lascia lead «Per la quale…»."""
    t = str(frase or "").strip()
    if not t:
        return ""
    # Se l'intera frase è orfana, prova a salvare solo coda utile dopo «assume»
    if _RX_ORFANO.match(t):
        if re.match(r"(?i)^\s*(?:e\s+|ed\s+)?(?:assume|prende)\b", t):
            extra = re.sub(r"(?i)^\s*(?:e\s+|ed\s+)?(?:assume|prende)\s+", "", t).strip()
            if extra:
                return extra[0].upper() + extra[1:] if extra[0].islower() else extra
            if "prevenzion" in t.lower():
                return "per prevenzione"
            return ""
        # «Per la quale ha subito…» senza lead clinico → scarta
        return ""
    # Taglia dalla prima clause relativa orfana in poi
    cut = _RX_CLAUSOLA_ORFANA.split(t, maxsplit=1)[0].strip(" ,;.")
    # Evita tronchi «… coxartrosi,» / «… con»
    if _RX_LEAD_CON_TRONCO.search(cut):
        cut = re.sub(r"(?i)\s+(?:con|per|di|a|e|un|una)\s*$", "", cut).strip(" ,;.")
    cut = cut.strip()
    # Lead narrativo povero / incidente tronco → non usabile come coda
    if cut and (
        _RX_NARRATIVA_POVERA.match(cut)
        or _RX_ORFANO.match(cut)
        or _frase_tronca(cut)
    ):
        # Prova a salvare solo sottospan clinico «frattura …»
        m = re.search(
            r"(?i)\b((?:frattura|trauma|ematoma|intervento|protesi|artroplastica|"
            r"diabete|ipertensione|terapia)\b.+)$",
            cut,
        )
        if m:
            cut = m.group(1).strip()
            if _RX_NARRATIVA_POVERA.match(cut) or _frase_tronca(cut):
                return ""
        else:
            return ""
    # «assume cardioaspirina…» residuo senza E
    cut = re.sub(r"(?i)^\s*assume\s+", "", cut).strip()
    if cut and cut[0].islower():
        cut = cut[0].upper() + cut[1:]
    return cut


def _estrai_span_token_regola(frase: str, tokens: Tuple[str, ...]) -> str:
    """Da mashup lungo, tieni solo la porzione clinicamente legata ai token regola."""
    t = str(frase or "").strip()
    if not t or not tokens:
        return t
    nk = _norm_key(t)
    if not any(tok in nk for tok in tokens):
        return ""
    # Spezza su congiunzioni / punti tipici mashup comorbidità
    pezzi = re.split(
        r"(?i)\s*(?:,\s*(?:e\s+)?|;\s+|\.\s+|\be\s+assume\b|\bed\s+assume\b)\s*",
        t,
    )
    pezzi = [p.strip(" .;,") for p in pezzi if p and len(p.strip()) >= 6]
    matched = [p for p in pezzi if any(tok in _norm_key(p) for tok in tokens)]
    # Preferisci pezzi clinici (non «un incidente…» / narrativa povera)
    clinici = [
        p
        for p in matched
        if not re.match(
            r"(?i)^\s*(?:tra\s+i\s+\d|il\s+paziente|un\s+incidente|viene\s+per|"
            r"riferisce\s+inoltre|e\s+assume|per\s+la\s+qual)",
            p,
        )
    ]
    pool = clinici or matched
    if pool:
        # Preferisci pezzo che inizia con keyword clinica
        pool.sort(
            key=lambda p: (
                0
                if re.match(
                    r"(?i)^\s*(?:frattura|trauma|ematoma|intervento|protesi|"
                    r"artroplastica|diabete|terapia|cardioaspirina)",
                    p,
                )
                else 1,
                len(p),
            )
        )
        return pool[0]
    # Fallback: finestra intorno al primo token
    for tok in tokens:
        m = re.search(re.escape(tok), t, flags=re.I)
        if not m:
            continue
        start = max(0, m.start() - 40)
        end = min(len(t), m.end() + 60)
        span = t[start:end].strip(" ,;.")
        # Evita di partire mid-word
        if start > 0:
            span = re.sub(r"^\S*\s+", "", span)
        return span
    return ""


def _dettaglio_motivazione_utile(item: dict, label: str) -> str:
    """Coda da motivazione solo se completa e aggiunge fatti oltre la voce P2."""
    frase = _frase_motivazione_raw(item)
    if not frase:
        return ""
    # Mai attaccare coda con WHO spezzato / tronco mid-word
    if _frase_tronca(frase) or _RX_WHO_TAG_APERTO.search(frase):
        return ""

    rname = str(item.get("baseline_rule_name") or "").strip()
    tokens = _RULE_COVER_TOKENS.get(rname) or ()
    # Motivazione di un'altra regola (es. scafoide su omero/naso): tratta come mashup
    alien_to_rule = bool(tokens) and not any(tok in _norm_key(frase) for tok in tokens)
    mashup = (
        alien_to_rule
        or bool(_RX_MULTI_EVENTO.search(frase))
        or len(frase) > 120
        or bool(_RX_CLAUSOLA_ORFANA.search(frase))
        or bool(_RX_WHO_TAG.search(frase))  # WHO già in motivazione → rischio nested tag
        or (tokens and bool(re.search(r"(?i)\bipertensione|ipercolesterol|diabete\b", frase))
            and rname == "terapia_cardioaspirina")
        # Comorbidità mashup: non mischiare diabete/colesterolo nel dettaglio ipertensione
        or (
            rname == "ipertensione"
            and bool(re.search(r"(?i)\b(?:diabete|ipercolesterol|metformina|jardiance)\b", frase))
        )
    )
    if alien_to_rule:
        # Nessun token della regola → nessuna coda (lead+WHO bastano)
        return ""

    candidati: List[str] = []
    if mashup or _motivo_orfano(frase):
        for atom in _atomizza_motivazione(frase):
            atom_s = _sanitizza_dettaglio_orfani(atom)
            if not atom_s or _motivo_orfano(atom_s):
                continue
            needs_span = bool(tokens) and (
                not any(tok in _norm_key(atom_s) for tok in tokens)
                or len(atom_s) > 90
                or bool(_RX_MULTI_EVENTO.search(atom_s))
                or (rname and _anatomie_aliene_in_testo(atom_s, rname))
            )
            if needs_span:
                span = _estrai_span_token_regola(atom, tokens)
                span = _sanitizza_dettaglio_orfani(span)
                if span and any(tok in _norm_key(span) for tok in tokens):
                    # Evita di riattaccare pezzi alieni
                    if len(span) > 90 or _RX_MULTI_EVENTO.search(span):
                        # Ultimo taglio: solo clausola col token
                        m = re.search(
                            r"(?i)\b([^,]{0,40}?(?:%s)[^,]{0,50})"
                            % "|".join(re.escape(t) for t in tokens),
                            span,
                        )
                        if m:
                            span = _sanitizza_dettaglio_orfani(m.group(1).strip())
                    if span and len(span) >= 8:
                        candidati.append(span)
                continue
            candidati.append(atom_s)
        if not candidati and tokens:
            span = _sanitizza_dettaglio_orfani(_estrai_span_token_regola(frase, tokens))
            if span:
                candidati.append(span)
        if not candidati and not _motivo_orfano(frase) and not mashup:
            candidati = [_sanitizza_dettaglio_orfani(frase)]
    else:
        candidati = [_sanitizza_dettaglio_orfani(frase)]

    for c in candidati:
        c = (c or "").strip().rstrip(" .;,")
        if len(c) < 8:
            continue
        if _frase_tronca(c):
            continue
        if rname:
            c = _strip_clausole_aliene(c, rname)
            if not c or len(c) < 8 or _frase_tronca(c):
                continue
        if _motivo_orfano(c) or _RX_ORFANO.match(c):
            # Orfani «E assume…»: se matchano la regola, salva solo la coda utile
            extra = re.sub(r"(?i)^\s*(?:e\s+|ed\s+)?(?:assume|prende)\s+", "", c).strip()
            if extra and not _dettaglio_ridondante(extra, label):
                if rname:
                    extra = _strip_clausole_aliene(extra, rname)
                if extra and not _frase_tronca(extra):
                    return extra[0].upper() + extra[1:] if extra[0].islower() else extra
            if "prevenzion" in c.lower():
                return "per prevenzione"
            continue
        # Preferisci coda oltre il lead (es. «tipo 2 con Metformina…»)
        surplus = _surplus_oltre_label(c, label)
        if surplus and len(surplus) >= 3:
            c = surplus
        elif _dettaglio_ridondante(c, label):
            continue
        # Mai lasciare clause orfana residua nella coda
        if _RX_CLAUSOLA_ORFANA.search(c):
            c = _sanitizza_dettaglio_orfani(c)
            if not c or _dettaglio_ridondante(c, label) or len(c) < 8:
                surplus2 = _surplus_oltre_label(c, label) if c else ""
                if surplus2 and len(surplus2) >= 3:
                    c = surplus2
                else:
                    continue
        if rname:
            c = _strip_clausole_aliene(c, rname)
            if not c or len(c) < 8 or _frase_tronca(c):
                continue
        if _dettaglio_ridondante(c, label):
            continue
        if _frase_tronca(c) or (rname and _anatomie_aliene_in_testo(c, rname)):
            continue
        return c
    return ""


def _compone_bullet_p2(item: dict) -> str:
    """Una riga P2 → bullet con voce clinica + eventuale dettaglio + WHO."""
    label = _voce_clinica_it(item)
    if not label:
        return ""
    detail = _dettaglio_motivazione_utile(item, label)
    who = _termine_who_it(item)
    stem = _codice_who_stem(item)

    if detail:
        # Una sola riga: newline in motivazione spezzerebbe il bullet in parse UI
        detail = re.sub(r"\s+", " ", str(detail)).strip()
        # Mai nested [WHO:…] nella coda (motivazioni già etichettate)
        detail = _RX_WHO_TAG.sub("", detail).strip(" —–-:;,.")
        rname = str(item.get("baseline_rule_name") or "").strip()
        if rname:
            detail = _strip_clausole_aliene(detail, rname)
        if (
            _frase_tronca(detail)
            or len(detail) < 3
            or (rname and _anatomie_aliene_in_testo(detail, rname))
        ):
            detail = ""
    if detail:
        # Lead capitalizzato stabile (mai lowercase tronco da motivazione)
        body = f"{label} — {detail}"
    else:
        body = label

    who_part = ""
    if who and stem and _norm_key(who) == _norm_key(stem):
        who_part = stem
    elif who:
        who_part = who
        if stem and stem.upper() not in _norm_key(who).upper():
            if stem.upper() not in body.upper():
                who_part = f"{who} · {stem}"
    elif stem:
        who_part = stem

    if who_part:
        if (
            not stem
            and _norm_key(who_part) == _norm_key(label)
            and not detail
        ):
            return body
        # Evita [WHO: stesso testo del lead] se c'è già lo stem: preferisci codice
        if stem and _norm_key(who_part) == _norm_key(label):
            who_part = stem
        return f"{body} [WHO: {who_part}]"
    return body


def _lead_bullet_senza_who(frase: str) -> str:
    """Solo lead clinico del bullet (prima di — / [WHO:]), per cover token-aware."""
    t = str(frase or "").strip()
    if not t:
        return ""
    t = _RX_WHO_TAG.sub("", t).strip()
    t = t.split(" — ", 1)[0].strip()
    return t


def _regola_coperta_da_frasi(rname: str, frasi: List[str]) -> bool:
    """Cover sui soli lead bullet (non sulle code motivazione, che possono essere mashup)."""
    tokens = _RULE_COVER_TOKENS.get(rname) or ()
    if not tokens:
        return False
    leads = [_lead_bullet_senza_who(f) for f in frasi]
    blob = _norm_key(" ".join(leads))
    # Per anca sinistra/destra richiedi almeno un token anatomico + intervento
    if rname in ("protesi_anca_sinistra", "protesi_anca_destra"):
        lato = "sinistr" if "sinistra" in rname else "destr"
        return ("anca" in blob and lato in blob) and (
            "protesi" in blob or "artroplastica" in blob or "intervento" in blob
        )
    if rname == "coxartrosi":
        return "coxartrosi" in blob or "osteoartrosi" in blob
    return any(tok in blob for tok in tokens)


def _dedup_append(out: List[str], seen: set[str], frase: str) -> None:
    key = _norm_key(frase)
    if not key or key in seen:
        return
    # Chiave concetto: senza coda WHO per non collidere su formati diversi
    concept = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", key).strip()
    concept = concept.split(" — ", 1)[0].strip()
    prefer_fn = None
    tax_same = None
    try:
        from core.codici_coerenza_clinica import (
            prefer_apr_line,
            stesso_fatto_apr_taxonomy,
        )

        prefer_fn = prefer_apr_line
        tax_same = stesso_fatto_apr_taxonomy
    except Exception:
        pass
    for i, prev in enumerate(out):
        pk = _norm_key(prev)
        prev_concept = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", pk).strip()
        prev_concept = prev_concept.split(" — ", 1)[0].strip()
        same = (
            key == pk
            or concept == prev_concept
            or _stesso_concetto_sinonimo(frase, prev)
            or (bool(tax_same) and tax_same(frase, prev))
        )
        if same:
            # Preferisci più ricca / EN catalog (#82-style APR twins)
            chosen = prefer_fn(prev, frase) if prefer_fn else (
                frase if len(frase) > len(prev) + 8 else prev
            )
            if chosen != prev:
                out[i] = chosen
                seen.discard(pk)
                seen.add(_norm_key(chosen))
            return
        if key in pk:
            return
        if pk in key and len(key) > len(pk) + 8:
            out[i] = frase
            seen.discard(pk)
            seen.add(key)
            return
    if _RX_TRONCO.search(frase) and " [who:" not in key:
        return
    # Accetta bullet corti se hanno WHO/codice o keyword clinica
    if len(frase.split()) < 3 and not re.search(
        r"(?i)(?:\[who:|\b(?:protesi|frattura|intervento|diabete|ipertensione|"
        r"psa|ematoma|coxartrosi|asma|artrosi|terapia|malattia|cardioaspirina|"
        r"metformina)\b|ipercolesterol)",
        frase,
    ):
        return
    seen.add(key)
    out.append(frase)


def estrai_frasi_apr_da_codici(codici: Any) -> List[str]:
    """Frasi APR dai P2/baseline.

    Preferenza: 1 riga P2 → 1 bullet con voce clinica IT + WHO.
    Motivazione solo come coda se completa e non ridondante.
    """
    if not isinstance(codici, list):
        return []

    # Stesso insieme della griglia Codici P2 (no stub senza condizione/codice)
    rows: List[dict] = [
        c
        for c in codici
        if isinstance(c, dict) and _is_p2_apr_row(c) and _p2_visibile_in_griglia_codici(c)
    ]
    if not rows:
        return []

    out: List[str] = []
    seen: set[str] = set()
    for item in rows:
        bullet = _compone_bullet_p2(item)
        if not bullet:
            # P2 in griglia senza bullet: lead minimo da condizione (mai drop silenzioso)
            lead = _voce_clinica_it(item) or str(
                item.get("condizione") or item.get("descrizione_codice") or ""
            ).strip()
            if lead:
                bullet = lead
            else:
                continue
        rname = str(item.get("baseline_rule_name") or "").strip()
        if rname and _regola_coperta_da_frasi(rname, out):
            # Anca sx/dx e coxartrosi: cover token-aware; altri concetti distinti restano
            # Se già coperto lessicalmente dallo stesso concetto, skip
            if _frase_coperta_da_storia(bullet, "\n".join(out)):
                continue
        _dedup_append(out, seen, bullet)

    return out


def _compone_storia_da_frasi(frasi: List[str]) -> str:
    """Compose lineare: non ri-atomizzare (evita frammenti «… con» / relative orfane)."""
    bullets = []
    for f in frasi:
        s = re.sub(r"\s+", " ", str(f or "")).strip().rstrip(".")
        if s:
            bullets.append(f"- {s}")
    if not bullets:
        return ""
    try:
        from core.storia_clinica_ui import LABEL_ANAMNESI

        label = str(LABEL_ANAMNESI or "Anamnesi patologica remota").rstrip(":")
    except Exception:
        label = "Anamnesi patologica remota (baseline)"
    return f"{label}:\n" + "\n".join(bullets)


def _frase_coperta_da_storia(frase: str, storia: str) -> bool:
    fk = _norm_key(frase)
    sk = _norm_key(storia)
    if not fk or not sk:
        return False
    # Confronta senza coda [WHO: …]
    fk_core = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", fk).strip()
    if fk_core in sk or fk in sk:
        return True
    lead = fk_core.split(" — ", 1)[0].strip()
    if lead and lead in sk:
        return True
    # Token clinici: strip punteggiatura, ignora filler generici
    raw_tokens = [re.sub(r"[^\wàèéìòù]", "", w) for w in fk_core.split()]
    tokens = [
        w
        for w in raw_tokens
        if len(w) >= 4 and w not in _GENERIC_COVER_STOP
    ][:12]
    if not tokens:
        return False
    if len(tokens) == 1:
        return tokens[0] in sk
    hits = sum(1 for w in tokens if w in sk)
    return hits >= max(2, int(0.6 * len(tokens)))


def frasi_apr_mancanti_in_storia(storia: Any, codici: Any) -> List[str]:
    """Fatti P2 non ancora presenti in ``storia_clinica``."""
    frasi = estrai_frasi_apr_da_codici(codici)
    if not frasi:
        return []
    cur = str(storia or "").strip()
    if storia_clinica_senza_contenuto(cur):
        return list(frasi)
    return [f for f in frasi if not _frase_coperta_da_storia(f, cur)]


def _parse_bullet_bodies(storia: str) -> List[str]:
    """Corpi bullet (senza ``- ``); se prosa senza elenco, una riga intera."""
    t = str(storia or "").strip()
    if not t:
        return []
    bodies: List[str] = []
    for ln in t.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        if re.match(r"(?i)^anamnesi\b", s) and s.endswith(":"):
            continue
        if s.startswith(("-", "*", "•")):
            bodies.append(s.lstrip("-*• ").strip())
        elif bodies:
            # coda wrapping della riga precedente
            bodies[-1] = f"{bodies[-1]} {s}".strip()
        else:
            bodies.append(s)
    return [b for b in bodies if b]


def _is_bullet_orfano_o_tronco(body: str) -> bool:
    t = str(body or "").strip()
    if not t:
        return True
    # Controlla lead/corpo SENZA tag WHO (orfano+[WHO:] resta orfano)
    core = _RX_WHO_TAG.sub("", t).strip().rstrip(" .;,")
    lead = core.split(" — ", 1)[0].strip() if core else ""
    if _RX_ORFANO.match(core) or _RX_ORFANO.match(lead):
        return True
    if _frase_tronca(lead):
        return True
    if _RX_NARRATIVA_POVERA.match(lead) or _RX_NARRATIVA_POVERA.match(core):
        # «Tra i 50…» / «Un incidente… con» senza voce clinica canone
        # Se ha già [WHO:] e lead clinico (non narrativa povera sul lead), ok
        if _RX_WHO_TAG.search(t) and not _RX_NARRATIVA_POVERA.match(lead):
            return False
        # Lead narrativo povero anche con WHO → orfano/tronco da drop
        if _RX_NARRATIVA_POVERA.match(lead):
            return True
        if not _RX_WHO_TAG.search(t):
            return True
    # Canone voce+[WHO:] con lead clinico → non orfano
    if _RX_WHO_TAG.search(t) and lead and not _RX_ORFANO.match(lead):
        return False
    if _frase_tronca(core):
        return True
    return False


def _bullet_clinicamente_valido_non_p2(body: str) -> bool:
    """Conserva solo linee S non mappabili a P2 ma clinicamente utili (non stub)."""
    t = str(body or "").strip()
    if not t or _is_bullet_orfano_o_tronco(t):
        return False
    if len(t) < 12:
        return False
    if re.search(
        r"(?i)\b(?:protesi|frattura|intervento|diabete|ipertension|"
        r"ipercolesterol\w*|colesterol\w*|psa|ematoma|coxartrosi|asma|artrosi|"
        r"terapia|malattia|trauma|chirurg|artroplastica|scafoide|omero|naso|"
        r"anca|spalla|metformina|jardiance|cardioaspirina|antiaggregant)\b",
        t,
    ):
        return True
    if re.search(r"(?i)ipercolesterol", t):
        return True
    if _RX_WHO_TAG.search(t):
        return True
    return False


def _stesso_fatto_apr(a: str, b: str) -> bool:
    """True se due bullet descrivono lo stesso fatto clinico (anche formati diversi)."""
    a0 = str(a or "").strip()
    b0 = str(b or "").strip()
    if not a0 or not b0:
        return False
    if _norm_key(a0) == _norm_key(b0):
        return True
    if _frase_coperta_da_storia(a0, b0) or _frase_coperta_da_storia(b0, a0):
        return True
    a_core = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", _norm_key(a0), flags=re.I)
    b_core = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", _norm_key(b0), flags=re.I)
    a_lead = a_core.split(" — ", 1)[0].strip()
    b_lead = b_core.split(" — ", 1)[0].strip()
    if a_lead and b_lead and (a_lead == b_lead or a_lead in b_lead or b_lead in a_lead):
        return True
    if _stesso_concetto_sinonimo(a0, b0):
        return True
    # Region×event taxonomy (IT/EN twins: hip prosthesis, elbow tendon, face/nasal, diabetes)
    try:
        from core.codici_coerenza_clinica import stesso_fatto_apr_taxonomy

        if stesso_fatto_apr_taxonomy(a0, b0):
            return True
    except Exception:
        pass
    return False


def _formato_p2_migliore(nuovo: str, vecchio: str) -> bool:
    """True se ``nuovo`` (da P2) è formato/canone migliore di ``vecchio`` in S."""
    n = str(nuovo or "").strip()
    v = str(vecchio or "").strip()
    if not n or not v:
        return bool(n and not v)
    if _norm_key(n) == _norm_key(v):
        return False
    if _is_bullet_orfano_o_tronco(v):
        return True
    n_who = bool(_RX_WHO_TAG.search(n))
    v_who = bool(_RX_WHO_TAG.search(v))
    if n_who and not v_who:
        return True
    if _RX_NARRATIVA_POVERA.match(v) and not _RX_NARRATIVA_POVERA.match(n):
        return True
    # Stesso fatto ma P2 ha dettaglio em-dash o stem codice in più
    if n_who and v_who and (" — " in n) and (" — " not in v) and len(n) > len(v) + 8:
        return True
    if n_who and v_who and len(n) > len(v) + 24:
        return True
    return False


def _storia_necessita_upgrade_formato(storia: Any, frasi: List[str]) -> bool:
    """True se S ha orfani/tronchi o fatti P2 in formato più povero del canone."""
    if not frasi:
        return False
    cur = str(storia or "").strip()
    if storia_clinica_senza_contenuto(cur):
        return False
    lines = _parse_bullet_bodies(cur)
    if any(_is_bullet_orfano_o_tronco(ln) for ln in lines):
        return True
    for f in frasi:
        for ln in lines:
            if _stesso_fatto_apr(ln, f) and _formato_p2_migliore(f, ln):
                return True
        # Fatto P2 “coperto” solo da blob narrativo senza bullet canone
        if _frase_coperta_da_storia(f, cur):
            matched = [ln for ln in lines if _stesso_fatto_apr(ln, f)]
            if not matched:
                # cover token-level su prosa mash → serve riscrittura bullet
                if not _RX_WHO_TAG.search(f):
                    continue
                # Se nessun bullet allineato al P2 ma i token ci sono → upgrade
                if not any(_RX_WHO_TAG.search(ln) and _stesso_fatto_apr(ln, f) for ln in lines):
                    # es. trauma senza WHO mentre P2 ha WHO
                    lead = re.sub(r"\s*\[who:[^\]]*\]\s*$", "", _norm_key(f), flags=re.I)
                    lead = lead.split(" — ", 1)[0].strip()
                    if lead and any(lead in _norm_key(ln) for ln in lines):
                        poor = next(
                            (
                                ln
                                for ln in lines
                                if lead in _norm_key(ln) and not _RX_WHO_TAG.search(ln)
                            ),
                            None,
                        )
                        if poor is not None:
                            return True
    return False


def _riscrivi_storia_apr_da_p2(cur: str, frasi: List[str]) -> Tuple[str, int]:
    """
    SSOT rewrite: ``storia_clinica`` = proiezione pura dei soli P2 (canone voce+[WHO:]).
    1 P2 → 1 bullet; nessun keep di linee S parallele (evita gemelli WHO/plain).
    Ritorna (nuova_storia, n_cambiamenti).
    """
    out: List[str] = []
    seen: set[str] = set()
    for f in frasi:
        _dedup_append(out, seen, f)

    new_storia = _compone_storia_da_frasi(out)
    if not new_storia.strip():
        return cur, 0
    if _norm_key(new_storia) == _norm_key(cur):
        return cur, 0

    lines = _parse_bullet_bodies(cur)
    old_bodies = [_norm_key(x) for x in lines]
    new_bodies = [_norm_key(x) for x in out]
    changes = max(1, abs(len(new_bodies) - len(old_bodies)))
    orphans_dropped = sum(1 for ln in lines if _is_bullet_orfano_o_tronco(ln))
    missing_before = sum(
        1 for f in frasi if not any(_stesso_fatto_apr(f, ln) for ln in lines)
    )
    extras_dropped = sum(
        1 for ln in lines if not any(_stesso_fatto_apr(ln, f) for f in frasi)
    )
    changes = max(changes, orphans_dropped + missing_before + extras_dropped, 1)
    return new_storia, changes


def storia_necessita_ripopola_da_codici(storia: Any, codici: Any) -> bool:
    """True se APR assente/stub/povera rispetto ai P2, o formato da normalizzare (CTA)."""
    if frasi_apr_mancanti_in_storia(storia, codici):
        return True
    frasi = estrai_frasi_apr_da_codici(codici)
    return _storia_necessita_upgrade_formato(storia, frasi)


def ripopola_storia_clinica_da_codici_apr(
    soap: Any,
    codici: Any,
    *,
    merge_missing: bool = True,
    force: bool = False,
    bypass_quarantine: bool = False,
) -> bool:
    """
    Allinea ``storia_clinica`` ai soli P2 (legacy SSOT).

    Quarantena: no-op se ``ANAMNESIS_LEGACY_WRITERS=0``, salvo
    ``bypass_quarantine=True`` (solo CTA manuale).

    - Storia vuota/stub + lock operatore: comunque recupera (save filtrato → S vuota).
    - Storia non vuota + lock operatore: non tocca (cura manuale), salvo ``force``.
    - ``force`` (CTA Ripopola): rewrite puro da P2 — aggiorna/toglie, mai duplica.
    - ``merge_missing`` senza force: solo se storia vuota, oppure rewrite se mancano
      fatti / formato povero (niente append di gemelli).
    """
    if not bypass_quarantine and not anamnesis_legacy_writers_enabled():
        # Soft/auto mid-pipeline only — CTA usa ``esegui_ripopola_anamnesi_manuale``.
        log_anamnesis_quarantine_skip("ripopola_storia_clinica_da_codici_apr")
        return False
    if bypass_quarantine:
        # Non dovrebbe essere chiamato dalla CTA (path dedicato sotto); audit se lo è.
        log_anamnesis_quarantine_allow("ripopola_storia_clinica_da_codici_apr")
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub

    cur = str(sub.get("storia_clinica") or "").strip()
    if storia_clinica_senza_contenuto(cur):
        cur = ""
    if sub.get("storia_clinica_operatore") and cur and not force:
        return False

    frasi = estrai_frasi_apr_da_codici(codici)
    if not frasi:
        return False

    if not cur:
        storia = _compone_storia_da_frasi(frasi)
        if not storia.strip():
            return False
        sub["storia_clinica"] = storia
        soap["subjective"] = sub
        soap["_storia_ripopolata_da_codici_apr"] = True
        return True

    if not merge_missing and not force:
        return False

    # SSOT: rewrite da P2 (CTA force, o soft se missing/upgrade — mai append)
    needs = force or bool(frasi_apr_mancanti_in_storia(cur, codici)) or _storia_necessita_upgrade_formato(
        cur, frasi
    )
    if not needs:
        return False

    new_storia, n_chg = _riscrivi_storia_apr_da_p2(cur, frasi)
    if n_chg > 0 and new_storia.strip() and _norm_key(new_storia) != _norm_key(cur):
        sub["storia_clinica"] = new_storia
        soap["subjective"] = sub
        soap["_storia_ripopolata_da_codici_apr"] = True
        if force:
            soap["_storia_normalize_force_da_codici_apr"] = True
            soap["_storia_normalize_changes"] = n_chg
        else:
            soap["_storia_merge_missing_da_codici_apr"] = True
        return True
    return False


def allinea_storia_apr_ssot_da_p2(soap: Any, codici: Any) -> bool:
    """
    Post-analisi / sync: sostituisci APR in S con proiezione P2 (legacy).

    Quarantena: no-op se ``ANAMNESIS_LEGACY_WRITERS=0``.
    Rispetta lock operatore (non wipe cura manuale). Solo voci P2.
    """
    if not anamnesis_legacy_writers_enabled():
        log_anamnesis_quarantine_skip("allinea_storia_apr_ssot_da_p2")
        return False
    if not isinstance(soap, dict):
        return False
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return False
    cur = str(sub.get("storia_clinica") or "").strip()
    if sub.get("storia_clinica_operatore") and cur and not storia_clinica_senza_contenuto(cur):
        return False
    frasi = estrai_frasi_apr_da_codici(codici)
    if not frasi:
        return False
    # Force rewrite ma solo se non lock (già gated sopra)
    return ripopola_storia_clinica_da_codici_apr(
        soap, codici, merge_missing=True, force=True
    )


def esegui_ripopola_anamnesi_manuale(
    soap: Any,
    codici: Any,
) -> Dict[str, Any]:
    """
    Path CTA terapista: force-rewrite da soli P2.

    **Non** passa da ``ripopola_storia_clinica_da_codici_apr`` (entry soft
    quarantinata nei log mid-pipeline): rewrite diretto, sempre ON anche con
    ``ANAMNESIS_LEGACY_WRITERS=0``. Soft / ``allinea_storia_apr_ssot_da_p2`` restano no-op.

    Drop orfani/tronchi/gemelli; 1 P2 griglia → 1 bullet. Idempotente se già canone
    (``ok=True`` anche senza delta — non fingere fallimento CTA).
    Strip leak P2/WHO da ``descrizione_sintomi`` / fattori (restano solo in anamnesi).
    Se P2 vuoti: non wipe; ``reason=empty_p2``.
    Ritorna ``{ok, added, storia, reason?}``.
    """
    result: Dict[str, Any] = {"ok": False, "added": 0, "storia": ""}
    if not isinstance(soap, dict):
        result["reason"] = "soap_invalid"
        return result
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub

    before = str(sub.get("storia_clinica") or "")
    frasi = estrai_frasi_apr_da_codici(codici)
    if not frasi:
        # Nessun wipe: lascia storia invariata; opz. strip leak WHO in sintomi/fattori
        stripped = _strip_p2_leaks_da_subjective(sub)
        result["storia"] = before
        result["reason"] = "empty_p2"
        if stripped:
            result["ok"] = True
            result["added"] = 1
            soap["_storia_p2_leaks_stripped"] = True
            log_anamnesis_quarantine_allow("esegui_ripopola_anamnesi_manuale")
        return result

    # Rewrite diretto (mai soft quarantined): 1 P2 → 1 bullet canone
    log_anamnesis_quarantine_allow("esegui_ripopola_anamnesi_manuale")
    new_storia, n_chg = _riscrivi_storia_apr_da_p2(before, frasi)
    if not (new_storia or "").strip():
        new_storia = _compone_storia_da_frasi(frasi)
        n_chg = max(int(n_chg or 0), 1) if (new_storia or "").strip() else 0
    if not (new_storia or "").strip():
        result["storia"] = before
        result["reason"] = "empty_projection"
        return result

    changed = _norm_key(new_storia) != _norm_key(before)
    sub["storia_clinica"] = new_storia
    soap["subjective"] = sub
    soap["_storia_ripopolata_da_codici_apr"] = True
    soap["_storia_normalize_force_da_codici_apr"] = True
    soap["_storia_normalize_changes"] = max(int(n_chg or 0), 1 if changed else 0)

    stripped = _strip_p2_leaks_da_subjective(sub)
    _allinea_interventi_chirurgici_da_storia(sub)

    after = str(sub.get("storia_clinica") or "")
    if storia_clinica_senza_contenuto(after) and not stripped:
        result["storia"] = after
        result["reason"] = "empty_after_write"
        return result

    sub["storia_clinica_operatore"] = True
    soap["_storia_ripopolata_manuale_da_codici"] = True
    if stripped:
        soap["_storia_p2_leaks_stripped"] = True
    result["ok"] = True
    n_norm = int(soap.get("_storia_normalize_changes") or 0)
    missing_n = len(frasi_apr_mancanti_in_storia(before, codici))
    result["added"] = max(missing_n, n_norm, 1 if stripped else 0, 1)
    result["storia"] = after
    logger.info(
        "anamnesis_manual_ripopola_ok changed=%s n_frasi=%s n_chg=%s",
        changed,
        len(frasi),
        n_norm,
    )
    return result


_RX_WHO_EVIDENZA_LEAK = re.compile(
    r"(?is)"
    r"(?:^|\n|\.\s*)"  # inizio frase / bullet
    r"(?:[-*•]\s*)?"
    r"(?:"
    r"[^.!\n]{0,160}?\binserito\s+da\s+(?:ricerca\s+who|operatore)\b[^.!\n]*"
    r"|"
    r"(?:fracture|history\s+of|injury|arthroplasty|osteoarthritis|"
    r"hypertension|diabetes|hypercholesterola?emia)\b[^.!\n]{0,120}?"
    r"(?:\([^)]{0,40}\))?\s*(?:—|-)?\s*inserito\s+da\s+(?:ricerca\s+who|operatore)\b[^.!\n]*"
    r"|"
    r"\[who:\s*[^\]]+\]"
    r")"
    r"\.?"
)

# Coda tossica: `(AB32 (AB32 … Da anamnesi patologica (SOAP S): … (AB32.0) inserito da operatore`
_RX_CODA_ANAMNESI_IN_SINTOMI = re.compile(
    r"(?is)"
    r"(?:\s*\(\s*[A-Z][A-Z0-9.]{0,14}\s*)*"  # nested `(AB32 ` aperti
    r"\s*Da\s+(?:anamnesi\s+patologica|storia\s+clinica|interventi\s+chirurgici)"
    r"\s*\(SOAP\s*S\)\s*:"
    r".{0,500}?"
    r"(?:\(\s*[A-Z0-9.&]+\s*\))?\s*"
    r"(?:—|-)?\s*inserito\s+da\s+(?:operatore|ricerca\s+who)\b\.?"
)

# Prefissi codice nested residui senza chiusura: `(AB32 (AB32 (AB32`
_RX_NESTED_CODE_OPENS = re.compile(
    r"(?:\(\s*[A-Z]{1,3}\d{1,4}(?:\.[A-Z0-9]+)?\s*){2,}",
    re.I,
)

# Tag/coda codice WHO isolati in sintomi (non in anamnesi)
_RX_WHO_CODE_PAREN = re.compile(
    r"(?i)\s*\(\s*[A-Z]{1,3}\d{1,4}(?:\.[A-Z0-9]+)?(?:&[A-Z0-9]+)?\s*\)"
    r"(?=\s*(?:—|-)?\s*inserito\s+da\b|\s*$|\s*[.])"
)


def _strip_who_p2_leak_testo(text: Any) -> Any:
    """Rimuove da un campo S (sintomi/fattori) leak WHO/P2 e tag [WHO:]."""
    if isinstance(text, list):
        kept: List[Any] = []
        for item in text:
            cleaned = _strip_who_p2_leak_testo(item)
            if isinstance(cleaned, str):
                if cleaned.strip() and not re.match(
                    r"(?i)^\s*inserito\s+da\s+(?:ricerca\s+who|operatore)\b", cleaned
                ):
                    kept.append(cleaned)
            elif cleaned not in (None, "", []):
                kept.append(cleaned)
        return kept
    t = str(text or "")
    if not t.strip():
        return t
    out = _RX_CODA_ANAMNESI_IN_SINTOMI.sub(" ", t)
    out = _RX_WHO_EVIDENZA_LEAK.sub(" ", out)
    out = re.sub(r"(?i)\s*\[who:\s*[^\]]+\]\s*", " ", out)
    out = _RX_NESTED_CODE_OPENS.sub(" ", out)
    out = _RX_WHO_CODE_PAREN.sub("", out)
    # Frammenti EN clinici residui da ricerca WHO attaccati in coda
    out = re.sub(
        r"(?is)(?:^|\s)(?:Fracture|History of|Injury|Arthroplasty)\b[^.!\n]{0,140}"
        r"(?:\([^)]*\))?\s*(?:inserito\s+da\s+(?:ricerca\s+who|operatore))?\.?\s*$",
        "",
        out,
    )
    # Prefisso meta SOAP residuo senza coda «inserito»
    out = re.sub(
        r"(?is)(?:^|\n|\.\s*)(?:[-*•]\s*)?"
        r"Da\s+(?:anamnesi\s+patologica|storia\s+clinica|interventi\s+chirurgici)"
        r"\s*\(SOAP\s*S\)\s*:[^.!\n]*\.?",
        " ",
        out,
    )
    out = re.sub(r"[ \t]+\n", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([.,;:])", r"\1", out)
    out = re.sub(r"\.{2,}", ".", out)
    return out.strip()


def _strip_p2_leaks_da_subjective(sub: Any) -> bool:
    """P2/WHO solo in ``storia_clinica``: strip da sintomi e fattori. Ritorna True se ha modificato."""
    if not isinstance(sub, dict):
        return False
    changed = False
    for key in (
        "descrizione_sintomi",
        "fattori_aggravanti",
        "fattori_allevianti",
        "sintomi_riferiti",
    ):
        if key not in sub:
            continue
        raw = sub.get(key)
        if raw in (None, "", []):
            continue
        cleaned = _strip_who_p2_leak_testo(raw)
        if isinstance(raw, list):
            if cleaned != raw:
                sub[key] = cleaned or None
                changed = True
        else:
            if str(cleaned or "").strip() != str(raw or "").strip():
                sub[key] = cleaned
                changed = True
    return changed


_RX_INTERVENTO_P2 = re.compile(
    r"(?i)\b(?:intervento|protesi|artroplastica|chirurg|artroscopia|pulizia)\b"
)


def _allinea_interventi_chirurgici_da_storia(sub: Any) -> None:
    """Ricostruisce ``interventi_chirurgici`` atomici da bullet anamnesi (no mashup PDF)."""
    if not isinstance(sub, dict):
        return
    sc = str(sub.get("storia_clinica") or "")
    if not sc.strip():
        return
    atoms: List[str] = []
    for ln in sc.splitlines():
        s = ln.strip().lstrip("-*• ").strip()
        if not s:
            continue
        core = _RX_WHO_TAG.sub("", s).strip()
        lead = core.split(" — ", 1)[0].strip()
        if not _RX_INTERVENTO_P2.search(lead):
            continue
        # Solo lead pulito (senza coda WHO spezzata)
        if lead and lead not in atoms:
            atoms.append(lead)
    raw = sub.get("interventi_chirurgici")
    # Mashup = una sola stringa con più eventi / WHO aperti
    is_mashup = False
    if isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], str):
        blob = raw[0]
        if _RX_WHO_TAG_APERTO.search(blob) or (
            _RX_INTERVENTO_P2.search(blob)
            and len(re.findall(r"(?i)\b(?:frattura|intervento|protesi)\b", blob)) >= 2
        ):
            is_mashup = True
    elif isinstance(raw, str) and raw.strip():
        is_mashup = True
    if atoms and (is_mashup or not raw):
        sub["interventi_chirurgici"] = atoms
    elif is_mashup and not atoms:
        sub["interventi_chirurgici"] = None
