# -*- coding: utf-8 -*-
"""
Continuità consapevole delle NEGAZIONI (regola generale, tutti i pazienti).

Problema: una comorbidità mai confermata o **esplicitamente negata** dal paziente
(es. «No, pressione» → ipertensione assente) veniva talvolta codificata e poi
**propagata** ad ogni seduta dal carry-forward della baseline, falsando il quadro.

Regola: se la trascrizione sorgente **nega** una comorbidità (e non la afferma
altrove), la voce comorbidità corrispondente NON va registrata né riportata dallo
storico. Conservativo: agisce solo su comorbidità croniche note (lista sotto),
solo in presenza di una negazione esplicita; non tocca sintomi/filoni osteopatici.

Disattivabile con ``ANETOMY_FILTRO_COMORBIDITA_NEGATE=0``.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

# Concetti comorbidità: (canonico, keyword TESTO, regex CONDIZIONE codice, esclusione_ctx).
# `esclusione_ctx`: se matcha intorno alla keyword, l'occorrenza NON è la comorbidità
# (es. «pressione» = manovra manuale, non pressione arteriosa). None = nessuna esclusione.
_COMORBIDITA: Tuple[
    Tuple[str, "re.Pattern[str]", "re.Pattern[str]", Optional["re.Pattern[str]"]], ...
] = (
    (
        "ipertensione",
        re.compile(r"(?i)\b(pressione|iperten\w*|iperteso|ipertesa)\b"),
        re.compile(r"(?i)(iperten|hypertension|high\s+blood\s+pressure|pressione\s+alta)"),
        # «pressione» manuale (palpazione/manovra) → non è pressione arteriosa.
        re.compile(
            r"(?i)(\bfar\w*\s+(?:un\s+po'?\s+di\s+)?pressione|\bcon\s+la\s+pressione|"
            r"\bdi\s+pressione|\brisolt\w*\s+con\s+la\s+pressione|"
            r"pressione\s+(?:qui|l[ìi]|sul|sulla|sullo|sui|sopra|sotto|su\b|qua))"
        ),
    ),
    (
        "diabete",
        re.compile(r"(?i)\b(diabet\w*|glicemi\w*|glicemico)\b"),
        re.compile(r"(?i)(diabet|glyc[ae]m|blood\s+sugar)"),
        None,
    ),
    (
        "ipercolesterolemia",
        re.compile(r"(?i)\b(colesterol\w*|dislipidem\w*)\b"),
        re.compile(r"(?i)(cholesterol|dislipid|hyperlipid|ipercolesterol)"),
        None,
    ),
)

# Spie di NEGAZIONE (la comorbidità è assente/esclusa) — incluse formule «nella norma».
_NEG_CUE = re.compile(
    r"(?i)(\bno\b|\bniente\b|\bnessun\w*|\bnega\w*|\bnegativ\w*|\bassent\w*|"
    r"\besclus\w+|\bmai\b|\bnon\s+(?:ho|ha|hanno|prende|prendo|assum\w+|soffr\w+)|"
    r"\bnella\s+norma\b|\bnei\s+limiti\b|\bnei\s+range\b|\bnella\s+media\b|"
    r"\bnormal\w*|\bregolar\w*|\ba\s+posto\b|\bnella?\s+norm\w*)"
)
# Spie di AFFERMAZIONE (la comorbidità è presente): hanno precedenza sulla negazione.
_AFF_CUE = re.compile(
    r"(?i)(\bsoffr\w+|\biperteso\b|\bipertesa\b|\bdiabetic\w+|"
    r"\bin\s+terapia\b|\bin\s+trattamento\b|\bdiagnosi\b|\bdiagnosticat\w+|"
    r"\balta\b|\belevat\w+|\bscompensat\w+|\bvalori\s+alti\b)"
)

_FINESTRA = 36  # caratteri intorno alla keyword in cui cercare neg/aff


def filtro_negazioni_abilitato() -> bool:
    try:
        from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

        if not soap_regole_evolutive_abilitate():
            return False
    except Exception:
        return False
    v = str(os.getenv("ANETOMY_FILTRO_COMORBIDITA_NEGATE", "1")).strip().lower()
    return v not in ("0", "false", "no", "off")


def comorbidita_negate_da_testo(testo: str) -> Set[str]:
    """Insieme dei concetti comorbidità **negati** (e non affermati) nel testo."""
    t = str(testo or "")
    if not t:
        return set()
    negate: Set[str] = set()
    for canonico, rx_kw, _rx_cond, rx_excl in _COMORBIDITA:
        negato = False
        affermato = False
        for m in rx_kw.finditer(t):
            a = max(0, m.start() - _FINESTRA)
            b = min(len(t), m.end() + _FINESTRA)
            ctx = t[a:b]
            # Occorrenza non pertinente (es. «pressione» = manovra manuale): ignora.
            if rx_excl is not None and rx_excl.search(ctx):
                continue
            if _AFF_CUE.search(ctx):
                affermato = True
                break
            if _NEG_CUE.search(ctx):
                negato = True
        if negato and not affermato:
            negate.add(canonico)
    return negate


def comorbidita_affermate_da_testo(testo: str) -> Set[str]:
    """Concetti comorbidità **affermati** (presenti) nel testo — hanno precedenza
    sulle negazioni della baseline (la comorbidità può svilupparsi nel tempo)."""
    t = str(testo or "")
    if not t:
        return set()
    out: Set[str] = set()
    for canonico, rx_kw, _rx_cond, rx_excl in _COMORBIDITA:
        for m in rx_kw.finditer(t):
            a = max(0, m.start() - _FINESTRA)
            b = min(len(t), m.end() + _FINESTRA)
            ctx = t[a:b]
            if rx_excl is not None and rx_excl.search(ctx):
                continue
            if _AFF_CUE.search(ctx):
                out.add(canonico)
                break
    return out


def _condizione_codice(c: Dict[str, Any]) -> str:
    for k in ("condizione", "descrizione", "descrizione_breve", "diagnosis", "descrizione_codice"):
        v = str((c or {}).get(k) or "").strip()
        if v:
            return v
    return ""


def _codice_e_comorbidita_negata(c: Dict[str, Any], negate: Set[str]) -> bool:
    if not negate or not isinstance(c, dict):
        return False
    cond = _condizione_codice(c)
    if not cond:
        return False
    for canonico, _rx_kw, rx_cond, _rx_excl in _COMORBIDITA:
        if canonico in negate and rx_cond.search(cond):
            return True
    return False


def filtra_codici_comorbidita_negate(
    codici: Optional[List[Dict[str, Any]]], negate: Set[str]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Rimuove dai codici le comorbidità negate. Ritorna (tenuti, rimossi)."""
    if not isinstance(codici, list) or not negate:
        return (codici if isinstance(codici, list) else []), []
    tenuti: List[Dict[str, Any]] = []
    rimossi: List[Dict[str, Any]] = []
    for c in codici:
        if _codice_e_comorbidita_negata(c, negate):
            rimossi.append(c)
        else:
            tenuti.append(c)
    return tenuti, rimossi


def _problema_e_comorbidita_negata(p: Dict[str, Any], negate: Set[str]) -> bool:
    if not negate or not isinstance(p, dict):
        return False
    desc = str(p.get("descrizione") or p.get("condition") or "")
    if not desc:
        return False
    for canonico, _rx_kw, rx_cond, _rx_excl in _COMORBIDITA:
        if canonico in negate and rx_cond.search(desc):
            return True
    return False


def applica_filtro_negazioni(
    soap: Optional[Dict[str, Any]],
    codici: Optional[List[Dict[str, Any]]],
    testo_sorgente: str,
    testo_baseline: str = "",
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[List[Dict[str, Any]]], Set[str]]:
    """
    Rimuove da `codici` e da `soap.assessment.problemi_clinici` le comorbidità
    esplicitamente negate. Considera anche le negazioni della visita baseline
    (`testo_baseline`) per evitare la **propagazione** via carry-forward, ma
    un'affermazione nella visita corrente ha sempre la precedenza (la comorbidità
    può svilupparsi nel tempo). Ritorna (soap, codici, negate).
    """
    if not filtro_negazioni_abilitato():
        return soap, codici, set()
    negate = comorbidita_negate_da_testo(testo_sorgente)
    if testo_baseline:
        negate_baseline = comorbidita_negate_da_testo(testo_baseline)
        affermate_ora = comorbidita_affermate_da_testo(testo_sorgente)
        negate = negate | (negate_baseline - affermate_ora)
    if not negate:
        return soap, codici, negate

    if isinstance(codici, list):
        codici, _rimossi = filtra_codici_comorbidita_negate(codici, negate)

    if negate and db is not None and paziente_id:
        try:
            pulisci_master_comorbidita_negate(db, str(paziente_id), negate)
        except Exception:
            pass

    if isinstance(soap, dict):
        ass = soap.get("assessment")
        if isinstance(ass, dict):
            pc = ass.get("problemi_clinici")
            if isinstance(pc, list):
                ass["problemi_clinici"] = [
                    p
                    for p in pc
                    if not (isinstance(p, dict) and _problema_e_comorbidita_negata(p, negate))
                ]
                soap["assessment"] = ass
    return soap, codici, negate


def pulisci_master_comorbidita_negate(
    db: Any, paziente_id: str, negate: Set[str]
) -> None:
    """Rimuove voci Core Anamnesi allineate a comorbidità negate (evita re-iniezione)."""
    if not negate or not db or not (paziente_id or "").strip():
        return
    try:
        from core.anamnesi_master_core import carica_master_dict, salva_master_dict
    except Exception:
        return
    rx_per_concetto = {
        "ipertensione": re.compile(
            r"(?i)(ipertension|pressione\s+arteriosa|terapia.*pressione|antipertensiv)"
        ),
        "diabete": re.compile(r"(?i)(diabet|glicemi)"),
        "ipercolesterolemia": re.compile(r"(?i)(colesterol|dislipid)"),
    }
    master = carica_master_dict(db, paziente_id)
    voci = master.get("voci") if isinstance(master, dict) else None
    if not isinstance(voci, list) or not voci:
        return
    kept = []
    for voce in voci:
        if not isinstance(voce, dict):
            kept.append(voce)
            continue
        testo = str(voce.get("t") or "")
        scarta = False
        for canonico in negate:
            rx = rx_per_concetto.get(canonico)
            if rx and rx.search(testo):
                scarta = True
                break
        if not scarta:
            kept.append(voce)
    if len(kept) != len(voci):
        master["voci"] = kept
        salva_master_dict(db, paziente_id, master)
