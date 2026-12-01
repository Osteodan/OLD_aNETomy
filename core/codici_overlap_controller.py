# -*- coding: utf-8 -*-
"""
Controller sovrapposizione sintomi ↔ Codici (multi-visita / Ricalcola da S).

Politica (prima passata)
------------------------
Match keys (ordine):
  1. stem codice clinico (ICD/ICF/OSIICS) se valido
  2. dominio anatomico normalizzato (regione da condizione/motivazione)
  3. concetto clinico / alias (``chiavi_unificazione``)

Su overlap in **import da S** (P1):
  - **skip** auto-add del duplicato (non append cieco)
  - restituisce esito con flag ``già presente`` (anche se la riga esistente è
    «sintomo risolto» / ``stato_clinico_voce=risolto`` — resta storia)

Ricalcola non tocca voci confermate, lock operatore, né risolte (vedi
``_voce_protetta_ricalcola_da_s``).

Rimanente (controller completo, non in questo modulo):
  - merge motivazione su riga esistente vs solo flag
  - UI banner «già presente» in griglia
  - riattivazione automatica se S ripropone un sintomo risolto
"""
from __future__ import annotations

from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from core.codici_stem import normalizza_stem_codice_clinico


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def voce_e_sintomo_risolto(voce: Any) -> bool:
    """True se percorso/stato indicano sintomo risolto (storia, non attivo)."""
    if not isinstance(voce, dict):
        return False
    if _norm(voce.get("stato_clinico_voce")) == "risolto":
        return True
    ruolo = _norm(voce.get("ruolo_percorso"))
    return ruolo in ("sintomo_risolto", "ex_motivo_archivio")


def dominio_sintomo_normalizzato(voce: Any) -> Optional[str]:
    """Dominio anatomico (una regione) per match soft tra motivazioni diverse."""
    if not isinstance(voce, dict):
        return None
    explicit = _norm(voce.get("regione_anatomica"))
    if explicit:
        return explicit
    try:
        from core.codici_problema_n_geo import region_labels_da_testo
    except Exception:
        return None
    blob = " ".join(
        str(voce.get(k) or "")
        for k in (
            "condizione",
            "motivazione",
            "citazione_colloquio",
            "descrizione_codice",
            "descrizione",
            "localizzazione_distretto",
        )
    )
    regs = sorted(region_labels_da_testo(blob) or [])
    if not regs:
        return None
    # Preferisci lombare a dorso se entrambi (EN «back» + lombare IT).
    if "lombare" in regs:
        return "lombare"
    return regs[0]


# Alias distretto: stesso sintomo citato con etichette diverse.
_DOMINIO_ALIAS = {
    "lombare": frozenset({"lombare", "dorso"}),
    "dorso": frozenset({"lombare", "dorso"}),
}


def _domini_equivalenti(dom: Optional[str]) -> FrozenSet[str]:
    if not dom:
        return frozenset()
    return _DOMINIO_ALIAS.get(dom, frozenset({dom}))


def chiave_match_sintomo(voce: Any) -> Tuple[str, ...]:
    """Tuple di chiavi utili al match (stem, dominio, concetto)."""
    keys: List[str] = []
    if not isinstance(voce, dict):
        return tuple()
    stem = normalizza_stem_codice_clinico(voce)
    if stem and not str(stem).startswith("TXT:"):
        keys.append(f"stem:{stem}")
        # Senza laterality (&XK…) — leaf decimals restano distinti (ME84.0 ≠ ME84.2).
        leaf = str(stem).split("&")[0]
        if leaf and leaf != stem:
            keys.append(f"stem:{leaf}")
    # Stem ICD citati solo nel testo (Ripopola / [WHO: · CODE])
    try:
        from core.codici_anamnesi_baseline import _stems_icd_da_testo_anamnesi

        blob = " ".join(
            str(voce.get(k) or "")
            for k in (
                "condizione",
                "motivazione",
                "citazione_anamnesi",
                "citazione_colloquio",
                "descrizione_codice",
                "descrizione",
            )
        )
        for st in sorted(_stems_icd_da_testo_anamnesi(blob)):
            keys.append(f"stem:{st}")
            leaf = st.split("&")[0]
            if leaf and leaf != st:
                keys.append(f"stem:{leaf}")
    except Exception:
        pass
    dom = dominio_sintomo_normalizzato(voce)
    for d in sorted(_domini_equivalenti(dom)):
        keys.append(f"dom:{d}")
    try:
        from core.codici_dedup_merge import chiavi_unificazione

        for k in sorted(chiavi_unificazione(voce)):
            keys.append(f"conc:{k}")
    except Exception:
        pass
    return tuple(keys)


def trova_sovrapposizione_in_codici(
    esistenti: Any,
    candidato: dict,
) -> Optional[Dict[str, Any]]:
    """
    Se ``candidato`` overlap-pa una voce già in Codici, ritorna
    ``{indice, motivo, match_key, risolto, voce}``; altrimenti None.
    """
    if not isinstance(candidato, dict):
        return None
    cand_keys = set(chiave_match_sintomo(candidato))
    if not cand_keys:
        return None
    # Preferisci match stem > dominio > concetto
    prio = ("stem:", "dom:", "conc:")
    best: Optional[Dict[str, Any]] = None
    best_rank = 99
    for i, row in enumerate(esistenti or []):
        if not isinstance(row, dict):
            continue
        inter = cand_keys & set(chiave_match_sintomo(row))
        if not inter:
            continue
        rank = 99
        match_key = sorted(inter)[0]
        for j, pref in enumerate(prio):
            hit = next((k for k in inter if k.startswith(pref)), None)
            if hit:
                rank = j
                match_key = hit
                break
        if rank < best_rank:
            best_rank = rank
            if match_key.startswith("stem:"):
                motivo = "già presente (stesso codice)"
            elif match_key.startswith("dom:"):
                motivo = "già presente (stesso distretto sintomatico)"
            else:
                motivo = "già presente (stesso concetto clinico)"
            best = {
                "indice": i,
                "motivo": motivo,
                "match_key": match_key,
                "risolto": voce_e_sintomo_risolto(row),
                "voce": row,
                "flag_ui": "già presente",
            }
        if best_rank == 0:
            break
    return best


def candidato_gia_presente_in_codici(esistenti: Any, candidato: dict) -> bool:
    return trova_sovrapposizione_in_codici(esistenti, candidato) is not None


def annota_skip_sovrapposizione(candidato: dict, hit: Dict[str, Any]) -> dict:
    """Metadato diagnostico su candidato scartato (non persistito come riga)."""
    out = dict(candidato)
    out["_skip_sovrapposizione"] = True
    out["_sovrapposizione_motivo"] = hit.get("motivo")
    out["_sovrapposizione_match"] = hit.get("match_key")
    out["_sovrapposizione_risolto"] = bool(hit.get("risolto"))
    return out
