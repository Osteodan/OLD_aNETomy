# -*- coding: utf-8 -*-
"""Termini predefiniti e validazione coppie termine→nodo per estrazione DS da Sezione O."""
from __future__ import annotations

import re
from typing import Dict, FrozenSet

TERMINI_BILATERALI_PREDEF: Dict[str, str] = {
    "ginocchio": "Capsula articolare del ginocchio",
    "piede": "Aponeurosi plantare",
    "fascia crurale": "Fascia crurale",
    "aponeurosi glutea": "Aponeurosi glutea",
    "fascia lata": "Fascia lata",
    "plantare": "Aponeurosi plantare",
    "crurale": "Fascia crurale",
    "glutea": "Aponeurosi glutea",
    "pube": "Pube",
    "bacino": "Pube",
    "pelvi": "Pube",
    "pelvice": "Pube",
    "pelvico": "Pube",
    "pelvica": "Pube",
    "anca": "Capsula articolare coxo-femorale",
    "fascia iliaca": "Fascia iliaca",
    "iliaca": "Fascia iliaca",
    "coxo-femorale": "Capsula articolare coxo-femorale",
    "coxofemorale": "Capsula articolare coxo-femorale",
    "spalla": "Capsula articolare gleno-omerale",
    "spalle": "Capsula articolare gleno-omerale",
    "scintilla": "Aponeurosi glutea",
    "glutei": "Aponeurosi glutea",
    "mani": "Aponeurosi palmare",
    "mano": "Aponeurosi palmare",
    "aponeurosi palmare": "Aponeurosi palmare",
    "fascia brachiale": "Fascia brachiale",
    "palmare": "Aponeurosi palmare",
    "brachiale": "Fascia brachiale",
    "gleno-omerale": "Capsula articolare gleno-omerale",
    "glenoomerale": "Capsula articolare gleno-omerale",
    "mandibola": "Capsula articolare temporomandibolare",
    "mascella": "Capsula articolare temporomandibolare",
    "temporomandibolare": "Capsula articolare temporomandibolare",
    "temporo-mandibolare": "Capsula articolare temporomandibolare",
    "bocca": "Capsula articolare temporomandibolare",
    "scrosci": "Capsula articolare temporomandibolare",
    "scrocchia": "Capsula articolare temporomandibolare",
    "fascia cervicale superficiale": "Fascia cervicale superficiale",
    "cervicale superficiale": "Fascia cervicale superficiale",
    "clavicola": "Clavicola",
    "dura madre craniale": "Dura madre craniale",
    "dura madre": "Dura madre craniale",
    "fascia endotoracica": "Fascia endotoracica",
    "endotoracica": "Fascia endotoracica",
    "fascia toracolombare": "Fascia toracolombare (lamina posteriore o superficiale)",
    "toracolombare": "Fascia toracolombare (lamina posteriore o superficiale)",
}

TERMINI_UNILATERALI_PREDEF: Dict[str, str] = {
    "collo": "C1",
    "c1": "C1",
    "c2": "C2",
    "c3": "C3",
    "c4": "C4",
    "c5": "C5",
    "c6": "C6",
    "c7": "C7",
    "c8": "C8",
    "cervicale": "C1",
    "atlante": "C1",
    "epistrofeo": "C2",
    "nuca": "Occipite",
    "occipite": "Occipite",
    "occipitale": "Occipite",
    "schiena": "L3",
    "lombare": "L5",
    "lombari": "L5",
    "lombare bassa": "L5",
    "lombare alta": "L3",
    "l3": "L3",
    "l4": "L4",
    "l5": "L5",
    "sacroiliaca": "Sacro",
    "sacroiliaco": "Sacro",
    "sacro-iliaca": "Sacro",
    "l1": "L1",
    "l2": "L2",
    "dorsale": "D7",
    "toracica": "D7",
    "d5": "D5",
    "d6": "D6",
    "d7": "D7",
    "d8": "D8",
    "d9": "D9",
    "d10": "D10",
    "d11": "D11",
    "d12": "D12",
    "sacro": "Sacro",
    "sacrale": "Sacro",
    "costola": "Costola",
    "costole": "Costola",
    "costa": "Costola",
    "ileo": "Ileo",
    "gastrocnemio": "Muscolo gastrocnemio",
    "semitendinoso": "Muscolo semitendinoso",
    "tibiale posteriore": "Tendine del tibiale posteriore",
    "cuneiforme": "Primo cuneiforme",
    "primo cuneiforme": "Primo cuneiforme",
    "retti sottocipitali": "Muscoli retti sottocipitali",
    "sfenoide": "Sfenoide",
    "dura madre spinale": "Dura madre spinale",
    "fascia cervicale profonda": "Fascia cervicale profonda",
    "sterno": "Osso Sterno",
    "osso sterno": "Osso Sterno",
}


def tokenizza_label_anatomico(s: str):
    return re.findall(r"[a-zàèéìòùäöü0-9]+", (s or "").lower())


def termine_allineato_a_tokens_nome_master(termine: str, nome_nodo: str) -> bool:
    raw_t = (termine or "").strip().lower()
    if not raw_t or not (nome_nodo or "").strip():
        return False
    n_base = (nome_nodo or "").strip().lower()
    n_base = re.sub(r"\s*(?:dx|sn)\s*$", "", n_base, flags=re.IGNORECASE).strip()
    t_tokens = tokenizza_label_anatomico(raw_t)
    n_tokens = tokenizza_label_anatomico(n_base)
    if not t_tokens or not n_tokens:
        return False
    if len(t_tokens) == 1:
        return t_tokens[0] in n_tokens
    for i in range(len(n_tokens) - len(t_tokens) + 1):
        if n_tokens[i : i + len(t_tokens)] == t_tokens:
            return True
    return False


def _build_allowlist_synonimi_senza_token_in_nodo() -> FrozenSet[str]:
    """Chiavi predefinite il cui target in master non contiene il token (sinonimi tipo collo→C1)."""
    out = set()
    for k, v in {**TERMINI_BILATERALI_PREDEF, **TERMINI_UNILATERALI_PREDEF}.items():
        if not termine_allineato_a_tokens_nome_master(k, v):
            out.add(k.strip().lower())
    return frozenset(out)


ALLOWLIST_SYNONIMI_DS: FrozenSet[str] = _build_allowlist_synonimi_senza_token_in_nodo()

# Aggettivi / sostantivi troppo corti e polisemici: da soli non devono mappare a un Nome_Nodo
# (es. «tendineo» nel testo del polpaccio → «Anello tendineo comune dell'occhio»).
TOKEN_SINGOLO_ESTRAZIONE_AMBIGUO: FrozenSet[str] = frozenset(
    {
        "tendineo",
        "tendinea",
        "tendinei",
        "tendinee",
        "tendine",
        "muscolare",
        "muscolo",
        "fasciale",
        "fascia",
        "capsula",
        "legamento",
        "articolare",
        "tessuto",
        "dolore",
        "doloroso",
        "dolorosa",
        "somatico",
        "somatica",
        "nervo",
        "nervoso",
        "vascolare",
        "infiammazione",
        "infiammatorio",
        "rigido",
        "rigida",
        "retrazione",
        "retratto",
    }
)


def termine_singolo_troppo_generico_estrazione(termine: str) -> bool:
    """True se il termine è una sola parola nella lista degli aggettivi generici (non usabile da sola)."""
    toks = tokenizza_label_anatomico(termine or "")
    if len(toks) != 1:
        return False
    return toks[0] in TOKEN_SINGOLO_ESTRAZIONE_AMBIGUO


def accetta_coppia_dizionario_custom(termine: str, nodo: str) -> bool:
    """
    Filtra righe SQLite dizionario_estrazione_ds: accetta solo coppie plausibili.
    Le voci apprese male (es. capo→legamento scapola) restano nel DB ma non si applicano.
    """
    t = (termine or "").strip().lower()
    n = (nodo or "").strip()
    if not t or not n:
        return False
    aligned = termine_allineato_a_tokens_nome_master(termine, nodo)
    if not aligned:
        if t in ALLOWLIST_SYNONIMI_DS:
            return True
        return False
    if termine_singolo_troppo_generico_estrazione(termine):
        return False
    return True


__all__ = [
    "TERMINI_BILATERALI_PREDEF",
    "TERMINI_UNILATERALI_PREDEF",
    "tokenizza_label_anatomico",
    "termine_allineato_a_tokens_nome_master",
    "accetta_coppia_dizionario_custom",
    "ALLOWLIST_SYNONIMI_DS",
    "TOKEN_SINGOLO_ESTRAZIONE_AMBIGUO",
    "termine_singolo_troppo_generico_estrazione",
]
