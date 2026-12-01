# -*- coding: utf-8 -*-
"""Tassonomia anatomica canonica minima (ID stabili + sinonimi).

Unifica i marker dominio già usati da ``s_clinical_inventory`` /
``_inventario_domini_da_grezzo`` quanto basta per S/O. Nessuna regex
paziente-specifica: solo mapping sinonimo → id.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# ID stabili (snake_case). Non rinominare senza migrazione schema.
CANONICAL_ANATOMY: Dict[str, Dict[str, object]] = {
    "cervicale": {
        "label_it": "Cervicale",
        "synonyms": ("cervicale", "collo", "capo", "neck", "cervical"),
    },
    "lombare": {
        "label_it": "Lombare",
        "synonyms": (
            "lombare",
            "lombalgia",
            "schiena",
            "dorso-lombare",
            "dorsolombare",
            "dorso lombare",
        ),
    },
    "toracica": {
        "label_it": "Toracica",
        "synonyms": ("toracica", "dorsale", "torace"),
    },
    "spalla": {
        "label_it": "Spalla",
        "synonyms": (
            "spalla",
            "spalle",
            "gleno-omerale",
            "glenomerale",
            "sopraspinoso",
            "sovraspinoso",
            "sovraspinato",
            "sopraspinato",
            "infraspinato",
            "sottospinato",
            "cuffia dei rotatori",
            "cuffia rotatori",
            "deltoide",
            "acromion",
        ),
    },
    "gomito": {
        "label_it": "Gomito",
        "synonyms": ("gomito", "epicondilo", "epicondilit"),
    },
    "polso": {
        "label_it": "Polso",
        "synonyms": ("polso", "scafoide", "radio distale"),
    },
    "mano": {
        "label_it": "Mano",
        "synonyms": ("mano", "mani", "dito della mano", "dita della mano"),
    },
    "anca": {
        "label_it": "Anca",
        "synonyms": ("anca", "coxo-femorale", "coxartros"),
    },
    "ginocchio": {
        "label_it": "Ginocchio",
        "synonyms": ("ginocchio", "ginocchia", "rotula", "menisco"),
    },
    "caviglia": {
        "label_it": "Caviglia",
        "synonyms": ("caviglia", "tibio-tarsica"),
    },
    "piede": {
        "label_it": "Piede",
        "synonyms": (
            "piede",
            "piedi",
            "alluce",
            "metatarso",
            "plantare",
            "capsulite",
            "mtp",
        ),
    },
    "masticazione": {
        "label_it": "Masticazione / ATM",
        "synonyms": (
            "masticazione",
            "mandibolare",
            "mandibola",
            "mascella",
            "atm",
            "brux",
            "bruxismo",
            "digrign",
            "temporomandibolare",
        ),
    },
    "voce": {
        "label_it": "Voce / lingua",
        "synonyms": ("voce", "lingua", "fonazione", "doppiatore", "parlato"),
    },
    "coscia": {
        "label_it": "Coscia",
        "synonyms": ("coscia", "crurale"),
    },
}

# Alias dominio inventario legacy → anatomy_ref
INVENTORY_DOMAIN_TO_ANATOMY: Dict[str, str] = {
    "cervicale": "cervicale",
    "lombare": "lombare",
    "ginocchio": "ginocchio",
    "spalla": "spalla",
    "mano": "mano",
    "piede": "piede",
    "anca": "anca",
    "voce": "voce",
    "masticazione": "masticazione",
    "mandibolare": "masticazione",
    "coscia": "coscia",
}

_SYN_INDEX: List[Tuple[str, str]] = []
for _aid, _meta in CANONICAL_ANATOMY.items():
    for _syn in _meta["synonyms"]:  # type: ignore[index]
        _SYN_INDEX.append((str(_syn).lower(), _aid))
# Match più lunghi prima (sopraspinoso prima di spalla substring accidental)
_SYN_INDEX.sort(key=lambda x: len(x[0]), reverse=True)


# Typo ASR frequenti → token da risolvere. NON completa fatti (no lateralità/farmaci).
_ANATOMY_TYPO_NORM: Dict[str, str] = {
    "cervivale": "cervicale",
    "cerviclale": "cervicale",
    "ginoccio": "ginocchio",
    "ginoccho": "ginocchio",
    "lomabre": "lombare",
    "lombatre": "lombare",
    "spala": "spalla",
    "spallla": "spalla",
    "mandibla": "mandibola",
    "mascella": "mascella",
    "cavigla": "caviglia",
}


def normalize_anatomy_typo(token: str) -> str:
    """Normalizza typo anatomici ASR senza inventare lateralità o fatti."""
    raw = re.sub(r"\s+", " ", str(token or "").strip().lower())
    if not raw:
        return ""
    if raw in _ANATOMY_TYPO_NORM:
        return _ANATOMY_TYPO_NORM[raw]
    for typo, canon in _ANATOMY_TYPO_NORM.items():
        if typo in raw:
            return raw.replace(typo, canon)
    return raw


def resolve_anatomy_ref(token: str) -> Optional[str]:
    """Risolve sinonimo/dominio inventario → id canonico, o None."""
    raw = normalize_anatomy_typo(token)
    if not raw:
        return None
    if raw in CANONICAL_ANATOMY:
        return raw
    if raw in INVENTORY_DOMAIN_TO_ANATOMY:
        return INVENTORY_DOMAIN_TO_ANATOMY[raw]
    for syn, aid in _SYN_INDEX:
        if raw == syn or raw.startswith(syn) or syn in raw:
            return aid
    return None


def label_it(anatomy_ref: str) -> str:
    meta = CANONICAL_ANATOMY.get(anatomy_ref) or {}
    return str(meta.get("label_it") or anatomy_ref or "")


def anatomy_refs_from_inventory_domains(domains) -> List[str]:
    out: List[str] = []
    seen = set()
    for d in domains or []:
        ref = resolve_anatomy_ref(str(d))
        if ref and ref not in seen:
            seen.add(ref)
            out.append(ref)
    return out
