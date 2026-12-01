# -*- coding: utf-8 -*-
"""
Tipologie P2 (baseline): trauma · chirurgico · morbidità · farmacologico.

Usato per sottosezioni in Codici & VAS e campo ``baseline_tipologia`` sulle righe.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

TIPO_TRAUMATOLOGICO = "traumatologico"
TIPO_CHIRURGICO = "chirurgico"
TIPO_MORBIDITA = "morbidita"
TIPO_FARMACOLOGICO = "farmacologico"

PairIdx = Tuple[int, dict]

_ORDINE_TIPO = (
    TIPO_TRAUMATOLOGICO,
    TIPO_CHIRURGICO,
    TIPO_MORBIDITA,
    TIPO_FARMACOLOGICO,
)

_RULE_TIPO: Dict[str, str] = {
    "frattura_omero": TIPO_TRAUMATOLOGICO,
    "frattura_scafoide_polso": TIPO_TRAUMATOLOGICO,
    "distacco_epifisario_radio": TIPO_TRAUMATOLOGICO,
    "frattura_radio_ulna": TIPO_TRAUMATOLOGICO,
    "distorsione_caviglia": TIPO_TRAUMATOLOGICO,
    "trauma_contusione_spalla": TIPO_TRAUMATOLOGICO,
    "intervento_nervo_ulnare": TIPO_CHIRURGICO,
    "trauma_craniofacciale": TIPO_TRAUMATOLOGICO,
    "frattura_naso": TIPO_TRAUMATOLOGICO,
    "ematoma_intradurale_extradurale": TIPO_TRAUMATOLOGICO,
    "protesi_anca_bilaterale": TIPO_CHIRURGICO,
    "protesi_anca_sinistra": TIPO_CHIRURGICO,
    "protesi_anca_destra": TIPO_CHIRURGICO,
    "coxartrosi": TIPO_MORBIDITA,
    "intervento_spalla_sinistra": TIPO_CHIRURGICO,
    "intervento_spalla_destra": TIPO_CHIRURGICO,
    "epicondilite_gomito": TIPO_CHIRURGICO,
    "interventi_addominali": TIPO_CHIRURGICO,
    "psa": TIPO_MORBIDITA,
    "calcificazioni_coronarie": TIPO_MORBIDITA,
    "ipertensione": TIPO_MORBIDITA,
    "ipercolesterolemia": TIPO_MORBIDITA,
    "diabete": TIPO_MORBIDITA,
    "aritmia": TIPO_MORBIDITA,
    "terapia_cardioaspirina": TIPO_FARMACOLOGICO,
    "terapia_dimagrante": TIPO_FARMACOLOGICO,
    "bruxismo_bite": TIPO_MORBIDITA,
}

_META_TIPO: Dict[str, Dict[str, str]] = {
    TIPO_TRAUMATOLOGICO: {
        "titolo": "🦴 Traumatologico",
        "caption": "Fratture, commozioni, ematomi e postumi traumatici documentati in **S — Storia clinica**.",
    },
    TIPO_CHIRURGICO: {
        "titolo": "🔪 Chirurgico",
        "caption": "Interventi, protesi, artroscopie e procedure operatorie pregresse.",
    },
    TIPO_MORBIDITA: {
        "titolo": "🫀 Morbidità / comorbidità",
        "caption": "Patologie croniche e comorbidità stabili (cardio-metaboliche, degenerative, PSA, ecc.).",
    },
    TIPO_FARMACOLOGICO: {
        "titolo": "💊 Terapia cronica / farmacologico",
        "caption": "Trattamenti farmacologici cronici o preventivi citati in anamnesi (es. cardioaspirina, terapie dimagranti).",
    },
}

_CHIP_TIPO: Dict[str, str] = {
    TIPO_TRAUMATOLOGICO: "🦴 Trauma",
    TIPO_CHIRURGICO: "🔪 Chirurgico",
    TIPO_MORBIDITA: "🫀 Morbidità",
    TIPO_FARMACOLOGICO: "💊 Farmaci",
}


def tipologia_per_nome_regola(rule_name: str) -> str:
    rname = str(rule_name or "").strip()
    if rname.startswith("intervento_libero:"):
        return TIPO_CHIRURGICO
    if rname.startswith("anamnesi_patologica:"):
        return TIPO_MORBIDITA
    if rname.startswith("apr_atom:"):
        # Tipologia da testo dell'atomo (slug / coda rule name)
        inferred = _infer_tipologia_da_testo(
            {"condizione": rname.split(":", 1)[-1].replace("_", " ")}
        )
        return inferred
    return _RULE_TIPO.get(rname, TIPO_MORBIDITA)


def opzioni_tipologia_select() -> Tuple[List[str], List[str]]:
    """Valori e etichette per selectbox Modifica (tipologia P2)."""
    labels = [_META_TIPO[t]["titolo"] for t in _ORDINE_TIPO]
    return list(_ORDINE_TIPO), labels


def normalizza_tipologia_salvata(val: str) -> str:
    v = str(val or "").strip().lower()
    return v if v in _ORDINE_TIPO else TIPO_MORBIDITA


def applica_tipologia_operatore(codice: dict, tipologia: str) -> dict:
    if not isinstance(codice, dict):
        return codice
    codice["baseline_tipologia"] = normalizza_tipologia_salvata(tipologia)
    codice["baseline_tipologia_operatore"] = True
    return codice


def _infer_tipologia_da_testo(codice: dict) -> str:
    blob = " ".join(
        str(codice.get(k) or "")
        for k in ("condizione", "motivazione", "descrizione_codice", "descrizione")
    ).lower()
    if re.search(
        r"fracture|frattura|trauma|concussion|commozion|hematoma|ematoma|epiphyseal|scaphoid|"
        r"distorsion|sprain|contusion|lussaz",
        blob,
    ):
        return TIPO_TRAUMATOLOGICO
    if re.search(
        r"surgery|surgical|arthroplast|prosthes|replac(?:ement)?|intervention|intervento|"
        r"protesi|artroscop|hip.{0,25}(?:prosthes|replac|arthroplast)|"
        r"(?:prosthes|replac|arthroplast).{0,25}hip|protesi.{0,20}anca|anca.{0,20}protesi|"
        r"nervo\s+ulnare|ulnar\s+nerve",
        blob,
    ):
        return TIPO_CHIRURGICO
    if re.search(r"(?i)\bbite\b|bruxism|digrign", blob):
        return TIPO_MORBIDITA
    if re.search(
        r"aspirin|cardioaspirina|antiplatelet|antiaggregant|mugiaro|dimagr|farmaco|terapia|"
        r"medication|therapy|statine|metformin|ozempic",
        blob,
    ):
        return TIPO_FARMACOLOGICO
    return TIPO_MORBIDITA


def classifica_tipologia_baseline(codice: dict) -> str:
    if not isinstance(codice, dict):
        return TIPO_MORBIDITA
    if codice.get("baseline_tipologia_operatore"):
        stored = str(codice.get("baseline_tipologia") or "").strip().lower()
        if stored in _ORDINE_TIPO:
            return stored
    rname = str(codice.get("baseline_rule_name") or "").strip()
    if rname:
        return tipologia_per_nome_regola(rname)
    try:
        from core.codici_anamnesi_baseline import _regola_per_codice_baseline

        rule = _regola_per_codice_baseline(codice)
        if rule:
            return tipologia_per_nome_regola(str(rule.get("name") or ""))
    except Exception:
        pass
    inferred = _infer_tipologia_da_testo(codice)
    if inferred != TIPO_MORBIDITA:
        return inferred
    stored = str(codice.get("baseline_tipologia") or "").strip().lower()
    if stored in _ORDINE_TIPO:
        return stored
    return TIPO_MORBIDITA


def applica_tipologia_baseline_a_codice(codice: dict) -> dict:
    if not isinstance(codice, dict):
        return codice
    codice["baseline_tipologia"] = classifica_tipologia_baseline(codice)
    return codice


def allinea_tipologia_baseline_codici(codici: List[dict], soap: Any) -> List[dict]:
    """Aggiorna ``baseline_tipologia`` sulle righe P2 (salvo scelta operatore)."""
    if not isinstance(codici, list):
        return codici
    try:
        from core.codici_distribuzione_regole import AMBITO_P2, inferisci_blocco_target, _problemi_by_n
    except Exception:
        return codici
    pb = _problemi_by_n(soap) if isinstance(soap, dict) else {}
    for c in codici:
        if not isinstance(c, dict) or c.get("baseline_tipologia_operatore"):
            continue
        if inferisci_blocco_target(c, pb) != AMBITO_P2:
            continue
        c["baseline_tipologia"] = classifica_tipologia_baseline(c)
    return codici


def chip_tipologia_baseline(codice: dict) -> str:
    return _CHIP_TIPO.get(classifica_tipologia_baseline(codice), "")


def blocchi_p2_per_tipologia(pairs: List[PairIdx]) -> List[Tuple[Dict[str, str], List[PairIdx]]]:
    """Suddivide le voci P2 in sottosezioni trauma / chirurgico / morbidità / farmaci."""
    buckets: Dict[str, List[PairIdx]] = {t: [] for t in _ORDINE_TIPO}
    for gi, codice in pairs or []:
        if not isinstance(codice, dict):
            continue
        tipo = classifica_tipologia_baseline(codice)
        buckets.setdefault(tipo, []).append((gi, codice))
    out: List[Tuple[Dict[str, str], List[PairIdx]]] = []
    for tipo in _ORDINE_TIPO:
        chunk = buckets.get(tipo) or []
        if not chunk:
            continue
        meta = dict(_META_TIPO[tipo])
        meta["tipologia"] = tipo
        out.append((meta, chunk))
    return out
