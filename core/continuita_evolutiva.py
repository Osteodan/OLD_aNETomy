# -*- coding: utf-8 -*-
"""
Continuità evolutiva dei `problemi_clinici` tra sedute — regole generali (tutti i pazienti).

Problema risolto: in follow-up ogni filone «attuale» riceveva di default `stato_evolutivo`
= `iniziale`, quindi `categorizzazione_sintomi` marcava tutto come «nuovo» ad ogni visita,
perdendo il filo evolutivo. Il matching con la visita precedente avveniva solo al salvataggio
(allineamento di `problema_n`) senza aggiornare lo stato.

Regole applicate (deterministiche, indipendenti dal paziente):

  R1. Aggancio: ogni filone «attuale» corrente viene confrontato con i filoni «attuale»
      della seduta immediatamente precedente e, se assenti lì, con tutte le sedute
      anteriori (matching per regione anatomica + token descrizione + categorizzazione).
  R2. Stato evolutivo dal confronto, non default «iniziale»:
        - filone che ritrova un corrispondente precedente → filone PERSISTENTE; il
          qualificatore (stabile / in_miglioramento / in_peggioramento) deriva dal VAS
          quando disponibile, altrimenti `stabile`. Gli stati evolutivi espliciti già
          posti dal modello (peggiorato, in_risoluzione, risolto, …) sono preservati.
        - filone senza corrispondente → `iniziale` (davvero nuovo).
  R3. Continuità di `problema_n`: il filone persistente mantiene il `problema_n` della
      visita precedente (annota `problema_n_precedente_match`).
  R4. `categorizzazione_sintomi` ri-derivata dai filoni (nuovi/persistenti/risolti).
  R5. `trend_evolutivo` derivato dal mix di stati quando è assente/generico.

Conservativo: non «risolve» né inventa filoni precedenti non più citati (la risoluzione
resta guidata da evidenze testuali a monte, es. `descrive_sintomo_risolto_o_negato`).
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

# Stati evolutivi "generici" che possono essere sovrascritti dal confronto longitudinale;
# gli stati espliciti (peggiorato, in_risoluzione, risolto, migliorato, …) sono preservati.
_STATI_GENERICI = frozenset(
    {
        "",
        "iniziale",
        "in_valutazione_iniziale",
        "non_valutabile",
        "emerso_in_seduta",
        "stabile",
    }
)

_STATI_EMERSO = frozenset({"emerso_in_seduta", "iniziale", "in_valutazione_iniziale"})

_TREND_GENERICI = frozenset(
    {
        "",
        "in valutazione evolutiva",
        "in valutazione",
        "prima visita — percorso clinico da avviare",
    }
)


def continuita_evolutiva_abilitata() -> bool:
    """Flag generale; disattivabile via ANETOMY_CONTINUITA_EVOLUTIVA=0."""
    try:
        from core.soap_regole_evolutive import soap_regole_evolutive_abilitate

        if not soap_regole_evolutive_abilitate():
            return False
    except Exception:
        return False
    val = str(os.getenv("ANETOMY_CONTINUITA_EVOLUTIVA", "1")).strip().lower()
    return val not in ("0", "false", "no", "off")


def _problemi_attuali(ass: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in (ass.get("problemi_clinici") or []):
        if isinstance(p, dict) and str(p.get("tipo") or "attuale").strip().lower() != "pregresso":
            out.append(p)
    return out


def _vas_trend_problema(
    problema_n: Any, codici_correnti: Optional[List[Dict[str, Any]]]
) -> Optional[str]:
    """Deriva stabile/in_miglioramento/in_peggioramento dal VAS dei codici del filone,
    se annotato (`vas_trend_breve` / `vas_delta_vs_precedente`). None se non disponibile."""
    if not isinstance(codici_correnti, list) or problema_n is None:
        return None
    try:
        pn = int(problema_n)
    except (TypeError, ValueError):
        return None
    trend_breve: Optional[str] = None
    delta_min = None
    for c in codici_correnti:
        if not isinstance(c, dict):
            continue
        try:
            if int(c.get("problema_n")) != pn:
                continue
        except (TypeError, ValueError):
            continue
        tb = str(c.get("vas_trend_breve") or "").strip().lower()
        if tb in ("stabile", "in_miglioramento", "in_peggioramento"):
            trend_breve = tb
        d = c.get("vas_delta_vs_precedente")
        if isinstance(d, (int, float)):
            delta_min = d if delta_min is None else (d if abs(d) > abs(delta_min) else delta_min)
    if trend_breve:
        return trend_breve
    if isinstance(delta_min, (int, float)):
        if abs(delta_min) < 0.5:
            return "stabile"
        return "in_miglioramento" if delta_min < 0 else "in_peggioramento"
    return None


def _filone_gia_tracciato_precedentemente(
    problema: Dict[str, Any],
    pn: Optional[int],
    *,
    attuali_p: List[Dict[str, Any]],
    ass_p: Dict[str, Any],
    codici_correnti: Optional[List[Dict[str, Any]]],
    mappa: Dict[int, int],
) -> Optional[int]:
    """
    Se il filone compare già nel percorso (codici gia_presente, regione in seduta prec.),
    ritorna il problema_n precedente da agganciare — evita falsi «emerso in seduta».
    """
    if pn is None or pn in mappa:
        return mappa.get(pn) if pn in mappa else None
    reg = ""
    try:
        from core.problemi_clinici_longitudinale import (
            _desc,
            _estrai_regione,
            _pn_int,
            _regione_da_codice,
            _codice_stem,
        )

        reg = _estrai_regione(_desc(problema))
    except Exception:
        reg = ""

    if isinstance(codici_correnti, list):
        codici_pn = [c for c in codici_correnti if isinstance(c, dict) and _pn_int(c) == pn]
        stems = [_codice_stem(c) for c in codici_pn if _codice_stem(c)]
        if codici_pn and stems and any(
            str(c.get("stato_temporale") or "").strip().lower() in ("gia_presente", "cronico_baseline")
            for c in codici_pn
            if _codice_stem(c)
        ):
            reg = reg or _regione_da_codice(codici_pn[0])
        for c in codici_pn:
            reg_c = _regione_da_codice(c) or reg
            if not reg_c:
                continue
            cands = [
                _pn_int(p)
                for p in attuali_p
                if _pn_int(p) is not None and _estrai_regione(_desc(p)) == reg_c
            ]
            if len(cands) == 1:
                return int(cands[0])
            if cands:
                return int(cands[0])

    if reg:
        cands = [
            _pn_int(p)
            for p in attuali_p
            if _pn_int(p) is not None and _estrai_regione(_desc(p)) == reg
        ]
        if len(cands) >= 1:
            return int(cands[0])
        try:
            from core.problemi_clinici_longitudinale import _linee_categorizzazione_ref

            for line in _linee_categorizzazione_ref(ass_p):
                if _estrai_regione(line) == reg:
                    if cands:
                        return int(cands[0])
                    break
        except Exception:
            pass
    return None


def _merge_codici_ref_longitudinale(
    codici_precedenti: Optional[List[Dict[str, Any]]],
    storico_codici: Optional[List[Dict[str, Any]]],
) -> Optional[List[Dict[str, Any]]]:
    """Unisce codici N-1 con lo storico (dedupe per stem ICD)."""
    out: List[Dict[str, Any]] = []
    seen_stems: set = set()
    try:
        from core.problemi_clinici_longitudinale import _codice_stem
    except Exception:
        _codice_stem = None  # type: ignore

    for batch in (codici_precedenti, storico_codici):
        if not isinstance(batch, list):
            continue
        for c in batch:
            if not isinstance(c, dict):
                continue
            stem = _codice_stem(c) if _codice_stem else ""
            if stem and stem in seen_stems:
                continue
            out.append(c)
            if stem:
                seen_stems.add(stem)
    return out or None


def applica_continuita_evolutiva(
    soap_corrente: Dict[str, Any],
    soap_precedente: Optional[Dict[str, Any]],
    *,
    codici_correnti: Optional[List[Dict[str, Any]]] = None,
    codici_precedenti: Optional[List[Dict[str, Any]]] = None,
    storico_soap: Optional[List[Dict[str, Any]]] = None,
    storico_codici: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Aggiorna `stato_evolutivo` dei filoni attuali in base alla seduta precedente e,
    se necessario, a tutte le sedute anteriori; ri-deriva categorizzazione e trend.
    In-place safe (ritorna soap).
    """
    if not continuita_evolutiva_abilitata():
        return soap_corrente
    if not isinstance(soap_corrente, dict):
        return soap_corrente
    if not isinstance(soap_precedente, dict) and not storico_soap:
        return soap_corrente
    ass_c = soap_corrente.get("assessment")
    if not isinstance(ass_c, dict):
        return soap_corrente

    attuali_c = _problemi_attuali(ass_c)
    if not attuali_c:
        return soap_corrente

    ass_p: Dict[str, Any] = {}
    attuali_p_immediate: List[Dict[str, Any]] = []
    if isinstance(soap_precedente, dict):
        ass_p_raw = soap_precedente.get("assessment")
        if isinstance(ass_p_raw, dict):
            ass_p = ass_p_raw
            attuali_p_immediate = _problemi_attuali(ass_p)

    try:
        from core.problemi_clinici_longitudinale import (
            accumula_riferimento_longitudinale,
            costruisci_mappa_problema_n,
            filone_gia_nel_percorso_clinico,
        )
    except Exception:
        return soap_corrente

    pool_ref, ass_ref_merged = accumula_riferimento_longitudinale(soap_precedente, storico_soap)
    attuali_p = pool_ref if pool_ref else attuali_p_immediate

    codici_ref = _merge_codici_ref_longitudinale(codici_precedenti, storico_codici)
    ass_ref_for_match = ass_ref_merged if isinstance(ass_ref_merged, dict) else ass_p

    mappa = costruisci_mappa_problema_n(
        attuali_c,
        attuali_p,
        codici_correnti=codici_correnti,
        codici_ref=codici_ref,
        assessment_ref=ass_ref_for_match,
    )

    n_persistenti = 0
    n_peggiorati = 0
    n_migliorati = 0
    for p in attuali_c:
        try:
            pn = int(p.get("problema_n"))
        except (TypeError, ValueError):
            pn = None
        stato = str(p.get("stato_evolutivo") or "").strip().lower()

        pn_prec = mappa.get(pn) if pn is not None else None
        if pn_prec is None and pn is not None:
            pn_prec = _filone_gia_tracciato_precedentemente(
                p,
                pn,
                attuali_p=attuali_p,
                ass_p=ass_ref_for_match,
                codici_correnti=codici_correnti,
                mappa=mappa,
            )
            if pn_prec is not None and pn not in mappa:
                mappa[pn] = int(pn_prec)

        if pn is not None and pn in mappa:
            # R3: continuità del riferimento al filone precedente
            p["problema_n_precedente_match"] = mappa[pn]
            p["continuita_filone"] = "persistente"
            # R2: aggiorna stato solo se generico (preserva stati espliciti del modello)
            if stato in _STATI_GENERICI:
                vas_trend = _vas_trend_problema(pn, codici_correnti)
                stato = vas_trend or "stabile"
                p["stato_evolutivo"] = stato
            n_persistenti += 1
            if stato in ("peggiorato", "in_peggioramento"):
                n_peggiorati += 1
            elif stato in ("migliorato", "in_miglioramento", "in_risoluzione"):
                n_migliorati += 1
        else:
            if filone_gia_nel_percorso_clinico(
                p,
                pn,
                attuali_p,
                ass_ref_for_match,
                codici_correnti,
            ):
                p["continuita_filone"] = "persistente"
                if stato in _STATI_GENERICI:
                    vas_trend = _vas_trend_problema(pn, codici_correnti)
                    stato = vas_trend or "stabile"
                    p["stato_evolutivo"] = stato
                n_persistenti += 1
                if stato in ("peggiorato", "in_peggioramento"):
                    n_peggiorati += 1
                elif stato in ("migliorato", "in_miglioramento", "in_risoluzione"):
                    n_migliorati += 1
            else:
                # Filone davvero nuovo in questa seduta (mai tracciato nel percorso).
                if stato in _STATI_EMERSO or stato in ("", "non_valutabile", "stabile"):
                    p["stato_evolutivo"] = "emerso_in_seduta"
                p["continuita_filone"] = "nuovo"

    # R4: ri-deriva categorizzazione coerente con gli stati aggiornati
    try:
        from core.soap_evolution_assessment import harmonize_assessment_evolution

        soap_corrente = harmonize_assessment_evolution(soap_corrente)
        ass_c = soap_corrente.get("assessment") or ass_c
    except Exception:
        pass

    # R5: trend evolutivo derivato dal mix, solo se assente/generico
    trend = str(ass_c.get("trend_evolutivo") or "").strip()
    if trend.lower() in _TREND_GENERICI:
        if n_peggiorati and not n_migliorati:
            label = "Peggioramento di uno o più filoni rispetto alla seduta precedente"
        elif n_peggiorati and n_migliorati:
            label = "Quadro misto: alcuni filoni migliorati, altri peggiorati"
        elif n_migliorati:
            label = "Miglioramento dei filoni in continuità con la seduta precedente"
        elif n_persistenti:
            label = "Filoni clinici stabili rispetto alla seduta precedente"
        else:
            label = trend or "In valutazione evolutiva"
        ass_c["trend_evolutivo"] = label
        soap_corrente["assessment"] = ass_c

    try:
        from core.soap_evolution_assessment import integra_evoluzione_seduta_in_assessment

        ae = soap_corrente.get("analisi_evolutiva")
        soap_corrente = integra_evoluzione_seduta_in_assessment(soap_corrente, ae if isinstance(ae, dict) else None)
    except Exception:
        pass

    return soap_corrente
