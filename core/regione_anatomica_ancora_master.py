# -*- coding: utf-8 -*-
"""
Ancoraggio `regione_anatomica` (etichette ICD / prompt Gemini) → `Nome_Nodo` della tabella master.

Quando Gemini non riempie `nodo_specifico`, la normalizzazione metteva la motivazione in `nodo_specifico`
(prosa) e l'UI mostrava frasi lunghe al posto dei nodi PTF/master.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

# (prefisso nome nodo senza DX/SN, richiede_lateralità)
_REGIONE_TO_NODO: Tuple[Tuple[str, str, bool], ...] = (
    ("regione lombare", "L5", False),
    ("regione lombo-sacrale", "L5", False),
    ("regione toraco-lombare", "D12", False),
    ("regione sacrale", "Sacro", False),
    ("regione sacro-iliaca", "Sacro", False),
    ("regione sacro-coccigea", "Sacro", False),
    ("regione cervicale", "C5", False),
    ("regione occipito-cervicale", "Occipite", False),
    ("regione della testa", "Occipite", False),
    ("regione cervico-toracica", "D1", False),
    ("regione toracica", "D7", False),
    ("regione pelvica", "Pube", True),
    ("regione pubica", "Pube", True),
    ("regione dell'anca", "Capsula articolare coxo-femorale", True),
    ("arto inferiore", "Capsula articolare del ginocchio", True),
    ("arto superiore", "Capsula articolare gleno-omerale", True),
    ("regione sternoclavicolare", "Clavicola", True),
    ("regione acromioclavicolare", "Capsula articolare acromion-clavicolare", True),
    ("gabbia toracica", "D7", False),
    ("regione costovertebrale", "D7", False),
    ("regione costocondrale", "D7", False),
    ("regione sternocondrale", "Osso Sterno", False),
    ("addome", "Pube", True),
)

_REGIONE_MAP = {a[0]: (a[1], a[2]) for a in _REGIONE_TO_NODO}


def _norm_regione(s: str) -> str:
    t = (s or "").strip().lower()
    t = t.replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", t)


def inferisci_lateralita_da_testo(testo: str) -> Optional[str]:
    """'SN' o 'DX' se deducibile, altrimenti None.

    Nota: i pattern usano lo stem flesso (`sinistr[oaie]`, `destr[oaie]`) perché un
    `\\b` subito dopo `sinistr`/`destr` non combacerebbe mai con «sinistro/destra».
    """
    tl = (testo or "").lower()
    if re.search(r"\b(?:sinistr[oaie]|sn|sx|left)\b", tl):
        return "SN"
    if re.search(r"\b(?:destr[oaie]|dx|right)\b", tl):
        return "DX"
    return None


def sembra_testo_clinico_lungo(s: str) -> bool:
    """True se `nodo_specifico` è quasi sicuramente prosa, non un nome nodo master."""
    x = (s or "").strip()
    if len(x) > 72:
        return True
    if x.count(" ") >= 5 and ("," in x or "." in x):
        return True
    return False


def ancora_nodo_da_regione_anatomica(regione: str, contesto: str) -> Optional[str]:
    """
    Ritorna un `Nome_Nodo` presente in master (con DX/SN se serve) o None.
    """
    r = _norm_regione(regione)
    if not r:
        return None
    hit = _REGIONE_MAP.get(r)
    if not hit:
        return None
    base, needs_lat = hit
    ctx = contesto or ""
    if needs_lat:
        side = inferisci_lateralita_da_testo(ctx)
        if not side:
            return None
        return f"{base} {side}"
    return base


def modulo_biomeccanico_per_nodo_ancora(nodo: str) -> Optional[str]:
    """Modulo PTF noto per i nodi ancorati (allineato a gemini_service._determina_modulo_da_nodo)."""
    n = (nodo or "").strip()
    if not n:
        return None
    moduli = {
        "L5": "Modulo Costo-Toraco-Lombare",
        "D12": "Modulo Costo-Toraco-Lombare",
        "Sacro": "Modulo Costo-Toraco-Lombare",
        "C5": "Modulo Occipito-Cervico-Toracico",
        "Occipite": "Modulo Occipito-Cervico-Toracico",
        "D1": "Modulo Occipito-Cervico-Toracico",
        "D7": "Modulo Toraco-Costale Medio ",
        "Pube DX": "Modulo Addomino-Pelvi-Crurale DX",
        "Pube SN": "Modulo Addomino-Pelvi-Crurale SN",
        "Capsula articolare coxo-femorale DX": "Modulo Addomino-Pelvi-Crurale DX",
        "Capsula articolare coxo-femorale SN": "Modulo Addomino-Pelvi-Crurale SN",
        "Capsula articolare del ginocchio DX": "Modulo Podalico-Crurale DX",
        "Capsula articolare del ginocchio SN": "Modulo Podalico-Crurale SN",
        "Capsula articolare gleno-omerale DX": "Modulo Scapolo-Palmare DX",
        "Capsula articolare gleno-omerale SN": "Modulo Scapolo-Palmare SN",
        "Clavicola DX": "Modulo Sterno-Pettorale",
        "Clavicola SN": "Modulo Sterno-Pettorale",
        "Capsula articolare acromion-clavicolare DX": "Modulo Scapolo-Palmare DX",
        "Capsula articolare acromion-clavicolare SN": "Modulo Scapolo-Palmare SN",
        "Osso Sterno": "Modulo Sterno-Pettorale",
    }
    if n in moduli:
        return (moduli[n] or "").strip()
    return None
