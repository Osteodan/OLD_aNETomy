"""
Ambito clinico dei codici ICD/ICF: struttura a tre livelli (cronico / sintomatologia / rilevazione).
Usato per organizzare la dashboard e (opzionale) l’inferenza da AI senza sovrascrivere valori espliciti.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

# Valori canonici salvati in JSON
AMBITO_CRONICO = "cronico_presistente"
AMBITO_EPISODIO = "sintomatologia_consultazione"
AMBITO_RILEVAZIONE = "rilevazione_anatomica"

AMBITI_CANONICI = frozenset({AMBITO_CRONICO, AMBITO_EPISODIO, AMBITO_RILEVAZIONE})

AMBITO_LABELS_UI: Dict[str, str] = {
    AMBITO_CRONICO: "Condizione cronica / di lungo periodo (stabile nel tempo)",
    AMBITO_EPISODIO: "Sintomatologia / motivo di consultazione (evolutivo per seduta)",
    AMBITO_RILEVAZIONE: "Rilevazione anatomica / strutture in O (collegata a disfunzioni)",
}

AMBITI_FORM_ORDER = (AMBITO_CRONICO, AMBITO_EPISODIO, AMBITO_RILEVAZIONE)

_ALIASES = {
    "cronico": AMBITO_CRONICO,
    "cronico_presistente": AMBITO_CRONICO,
    "presistente": AMBITO_CRONICO,
    "lungo_periodo": AMBITO_CRONICO,
    "episodio": AMBITO_EPISODIO,
    "sintomatologia": AMBITO_EPISODIO,
    "consultazione": AMBITO_EPISODIO,
    "sintomatologia_consultazione": AMBITO_EPISODIO,
    "rilevazione": AMBITO_RILEVAZIONE,
    "anatomica": AMBITO_RILEVAZIONE,
    "rete": AMBITO_RILEVAZIONE,
    "rilevazione_anatomica": AMBITO_RILEVAZIONE,
}


def _normalizza_valore_salvato(raw: Optional[str]) -> Optional[str]:
    if not raw or not str(raw).strip():
        return None
    k = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if k in AMBITI_CANONICI:
        return k
    return _ALIASES.get(k)


def ambito_clinico_effettivo(
    codice: Mapping[str, Any],
    problemi_by_n: Optional[Mapping[Any, Mapping[str, Any]]] = None,
) -> str:
    """
    Ritorna l’ambito effettivo per UI e partizione (sola lettura, non muta codice).
    """
    if not isinstance(codice, dict):
        return AMBITO_EPISODIO
    esplicito = _normalizza_valore_salvato(codice.get("ambito_clinico"))
    if esplicito:
        return esplicito

    pn = codice.get("problema_n")
    if problemi_by_n and pn is not None and pn in problemi_by_n:
        tipo_p = str(problemi_by_n[pn].get("tipo") or "").strip().lower()
        if tipo_p == "pregresso":
            return AMBITO_CRONICO

    return AMBITO_EPISODIO


def arricchisci_ambito_clinico_su_lista(
    codici: Any,
    problemi_by_n: Optional[Mapping[Any, Mapping[str, Any]]] = None,
) -> Any:
    """
    Imposta ambito_clinico + ambito_clinico_inferito=True solo se il campo non è già valorizzato
    in modo esplicito (senza flag inferito precedente da confermare).
    """
    if not isinstance(codici, list):
        return codici
    for c in codici:
        if not isinstance(c, dict):
            continue
        if str(c.get("ambito_clinico") or "").strip():
            # Già presente (modello o utente): non sovrascrivere
            continue
        c["ambito_clinico"] = ambito_clinico_effettivo(c, problemi_by_n)
        c["ambito_clinico_inferito"] = True
    return codici


def estrai_problemi_dict_da_soap(soap: Any) -> Dict[Any, Dict[str, Any]]:
    """Da analisi_soap (dict o JSON) ottiene {problema_n: problema_dict}."""
    if not isinstance(soap, dict):
        return {}
    ass = soap.get("assessment")
    if isinstance(ass, str):
        try:
            import json

            ass = json.loads(ass)
        except Exception:
            ass = {}
    if not isinstance(ass, dict):
        return {}
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return {}
    out: Dict[Any, Dict[str, Any]] = {}
    for p in pc:
        if isinstance(p, dict) and "problema_n" in p:
            out[p.get("problema_n")] = p
    return out
