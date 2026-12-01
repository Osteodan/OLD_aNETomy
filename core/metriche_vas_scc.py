# -*- coding: utf-8 -*-
"""
Metriche cliniche distinte: VAS (intensità sintomi attuali) vs SCC (complessità sistemica).

- **VAS medio** — media di ``vas_condizione`` solo su codici ``tipo: attuale`` (P1 / motivo di consulto).
- **SCC** — score 0–100 da ``ComplexityScoreCalculator``; baseline cronica e pregressi
  pesano la complessità sistemica, non il VAS.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.clinical_pipeline_contracts import (
    TEMPORALE_ATTUALE,
    TEMPORALE_BASELINE,
    TEMPORALE_PREGRESSO,
    canonical_temporal_status,
)

TIPO_ATTUALE = "attuale"
TIPO_PREGRESSO = "pregresso"
TIPO_CRONICA = "cronica"

_ATTUALE_LITERALI = frozenset(
    {
        "attuale",
        "corrente",
        "oggi",
        "in corso",
        "motivo attuale",
        "persistenti",
        "persistente",
    }
)
_CRONICA_LITERALI = frozenset(
    {
        "cronica",
        "cronico",
        "baseline",
        "comorbidita",
        "comorbidità",
        "terapia cronica",
        "repository",
    }
)
_PREGRESSO_LITERALI = frozenset(
    {
        "pregresso",
        "remoto",
        "storia",
        "anamnesi remota",
        "storico",
    }
)
_FONTI_BASELINE = frozenset(
    {
        "baseline_master",
        "prima_seduta_anamnesi",
        "core_anamnesi_primo_colloquio",
    }
)


def classifica_tipo_codice(codice: Dict[str, Any]) -> str:
    """
    Classifica un codice ICD/ICF in attuale | pregresso | cronica.
    Baseline/comorbidità cronica non entrano nel VAS medio.
    """
    if not isinstance(codice, dict):
        return TIPO_PREGRESSO

    tipo = str(codice.get("tipo") or "").strip().lower()
    ts_raw = (
        codice.get("temporal_status")
        or codice.get("stato_temporale")
        or codice.get("temporalita")
        or ""
    )
    status = canonical_temporal_status(str(ts_raw) if ts_raw else tipo, default="")
    fonte = str(codice.get("fonte_codifica") or "").strip().lower()

    if fonte in _FONTI_BASELINE:
        return TIPO_CRONICA
    if tipo in _CRONICA_LITERALI or status == TEMPORALE_BASELINE:
        return TIPO_CRONICA
    if tipo in _PREGRESSO_LITERALI or status == TEMPORALE_PREGRESSO:
        return TIPO_PREGRESSO
    if tipo in _ATTUALE_LITERALI or status == TEMPORALE_ATTUALE:
        return TIPO_ATTUALE
    if tipo in ("icd-11", "icf", "osiics"):
        return TIPO_ATTUALE
    if fonte in ("sintomi_anamnesi", "esame_obiettivo", "motivo_consulto"):
        return TIPO_ATTUALE
    return TIPO_PREGRESSO


def codice_conta_per_vas_medio(codice: Dict[str, Any]) -> bool:
    """True solo per condizioni attuali (P1) con VAS significativo del motivo di consulto."""
    return classifica_tipo_codice(codice) == TIPO_ATTUALE


def codice_conta_per_complessita_sistemica(codice: Dict[str, Any]) -> bool:
    """Baseline cronica e pregressi rilevanti alimentano il SCC, non il VAS."""
    return classifica_tipo_codice(codice) in (TIPO_CRONICA, TIPO_PREGRESSO)


def _float_vas(codice: Dict[str, Any]) -> Optional[float]:
    v = codice.get("vas_condizione")
    if v is None:
        v = codice.get("vas")
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv


def calc_vas_medio_attuali(codici: List[Dict[str, Any]]) -> Optional[float]:
    """
    Media VAS solo su codici ``tipo: attuale`` con ``vas_condizione`` valorizzato (>0).
    """
    vals: List[float] = []
    for c in codici or []:
        if not isinstance(c, dict) or not codice_conta_per_vas_medio(c):
            continue
        fv = _float_vas(c)
        if fv is not None and fv > 0:
            vals.append(fv)
    if not vals:
        return None
    return round(sum(vals) / len(vals), 1)


def _coerce_vas_0_10(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if fv <= 0:
        return None
    return round(max(0.0, min(10.0, fv)), 1)


def calc_vas_motivo_dominante(
    codici: List[Dict[str, Any]],
    analisi_soap: Optional[Dict[str, Any]] = None,
) -> Optional[float]:
    """
    VAS del **motivo dominante** (P1) per il carico allostatico — **non** la media P1.

    Fallback (in ordine):
    1. ``assessment.vas_motivo_dominante`` / ``assessment.vas_dominante`` (esplicito)
    2. ``assessment.motivo_dominante.vas`` (sotto-oggetto esplicito)
    3. primo codice attuale con ``problema_n == 1`` e ``vas_condizione`` > 0
    4. max ``vas_condizione`` tra codici attuali P1
    5. default ``5.0`` se nessun VAS attestato (evita carico senza componente sintomo)
    """
    ass: Dict[str, Any] = {}
    if isinstance(analisi_soap, dict):
        raw_ass = analisi_soap.get("assessment")
        if isinstance(raw_ass, dict):
            ass = raw_ass

    for key in ("vas_motivo_dominante", "vas_dominante"):
        fv = _coerce_vas_0_10(ass.get(key))
        if fv is not None:
            return fv

    md = ass.get("motivo_dominante")
    if isinstance(md, dict):
        fv = _coerce_vas_0_10(md.get("vas") or md.get("vas_condizione"))
        if fv is not None:
            return fv

    p1_vals: List[float] = []
    attuali_vals: List[float] = []
    for c in codici or []:
        if not isinstance(c, dict) or not codice_conta_per_vas_medio(c):
            continue
        fv = _float_vas(c)
        if fv is None or fv <= 0:
            continue
        fv = round(max(0.0, min(10.0, float(fv))), 1)
        attuali_vals.append(fv)
        pn = c.get("problema_n")
        try:
            if pn is not None and int(pn) == 1:
                p1_vals.append(fv)
        except (TypeError, ValueError):
            pass

    if p1_vals:
        return p1_vals[0]
    if attuali_vals:
        return max(attuali_vals)
    return 5.0


def conteggio_codici_per_metriche(
    codici: List[Dict[str, Any]],
) -> Tuple[int, int, int, int]:
    """
    Returns (n_attuali, n_pregressi, n_croniche, n_vas_alte_attuali).
    ``n_vas_alte_attuali``: attuali con VAS > 3 (severità sintomi attuali).
    """
    n_att, n_pre, n_cro, n_vas_alte = 0, 0, 0, 0
    for c in codici or []:
        if not isinstance(c, dict):
            continue
        bucket = classifica_tipo_codice(c)
        if bucket == TIPO_ATTUALE:
            n_att += 1
            fv = _float_vas(c)
            if fv is not None and fv > 3:
                n_vas_alte += 1
        elif bucket == TIPO_CRONICA:
            n_cro += 1
        else:
            n_pre += 1
    return n_att, n_pre, n_cro, n_vas_alte


def contributo_complessita_sistemica_codici(codici: List[Dict[str, Any]]) -> float:
    """
    Componente 0–7 (pre-normalizzazione SCC) da baseline cronica e pregressi.
    Non usa i VAS delle condizioni baseline.
    """
    _, n_pre, n_cro, _ = conteggio_codici_per_metriche(codici)
    raw = n_cro * 0.55 + n_pre * 0.35
    return min(raw, 7.0)


def estrai_scc_da_assessment(assessment: Dict[str, Any]) -> Optional[float]:
    if not isinstance(assessment, dict):
        return None
    for key in ("scc", "score_complessita"):
        val = assessment.get(key)
        if isinstance(val, dict):
            val = val.get("score_totale")
        if val is not None:
            try:
                return round(float(val), 1)
            except (TypeError, ValueError):
                pass
    return None


def calcola_scc_da_soap(
    codici: List[Dict[str, Any]],
    analisi_soap: Dict[str, Any],
) -> Optional[float]:
    """Calcolo leggero SCC al persist (stesso motore dell'analisi completa)."""
    try:
        from features.complexity_score import ComplexityScoreCalculator

        data = ComplexityScoreCalculator().calcola_score_complessita_clinica(
            codici or [],
            analisi_soap or {},
            {},
            None,
            None,
            None,
        )
        if isinstance(data, dict):
            tot = data.get("score_totale")
            if tot is not None:
                return round(float(tot), 1)
    except Exception:
        pass
    return None


# Seed ICF sintomo-level (non diagnosi ICD inventate) per metriche quando Gemini tronca ICD.
_DOMAIN_ICF_SEED: Dict[str, Tuple[str, str, str]] = {
    # dominio → (codice_icf, descrizione_en, condizione_it)
    "cervicale": ("b28010", "Pain in head and neck", "Dolore cervicale riferito"),
    "lombare": ("b28013", "Pain in back", "Dolore lombare riferito"),
    "spalla": ("b28014", "Pain in upper limb", "Dolore spalla riferito"),
    "ginocchio": ("b28015", "Pain in lower limb", "Dolore ginocchio riferito"),
    "mano": ("b28014", "Pain in upper limb", "Dolore mano/polso riferito"),
    "piede": ("b28015", "Pain in lower limb", "Dolore piede riferito"),
    "mandibolare": ("b28010", "Pain in head and neck", "Dolore/discomfort mandibolare riferito"),
    "voce": ("b310", "Voice functions", "Alterazione voce riferita"),
}


def _domini_da_soap_o_grezzo(
    analisi_soap: Dict[str, Any],
    testo_grezzo: str = "",
) -> List[str]:
    doms: List[str] = []
    seen = set()
    blob = ""
    if isinstance(analisi_soap, dict):
        sub = analisi_soap.get("subjective") if isinstance(analisi_soap.get("subjective"), dict) else {}
        blob = " ".join(
            str(sub.get(k) or "")
            for k in ("descrizione_sintomi", "storia_clinica", "sintomi_riferiti")
        )
    blob = f"{blob}\n{testo_grezzo or ''}"
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        for d in sorted(inventario_domini_sintomatici(blob) or set()):
            if d and d not in seen:
                seen.add(d)
                doms.append(d)
    except Exception:
        pass
    if not doms and blob.strip():
        # Fallback minimale su keyword anatomiche (solo se inventario non disponibile).
        low = blob.lower()
        for key, needles in (
            ("cervicale", ("cervic", "collo", "nuca")),
            ("lombare", ("lomb", "schiena bassa")),
            ("spalla", ("spalla",)),
            ("ginocchio", ("ginocchi",)),
            ("mandibolare", ("mandib", "atm", "masticaz", "brux")),
            ("piede", ("piede", "alluce")),
            ("mano", ("mano", "polso")),
        ):
            if any(n in low for n in needles) and key not in seen:
                seen.add(key)
                doms.append(key)
    return doms


def seed_codici_metriche_da_soap_grezzo(
    analisi_soap: Dict[str, Any],
    testo_grezzo: str = "",
    *,
    max_voci: int = 6,
) -> List[Dict[str, Any]]:
    """
    Seed minimale ICF da domini attestati (grezzo/S) — **solo metriche**.

    Non inventa diagnosi ICD-11; marca ``_seed_metriche`` / ``fonte_codifica``.
    Usato quando Gemini tronca e ``classificazione_icd`` resta vuota.
    """
    if not isinstance(analisi_soap, dict):
        return []
    out: List[Dict[str, Any]] = []
    for i, dom in enumerate(_domini_da_soap_o_grezzo(analisi_soap, testo_grezzo)):
        if len(out) >= max_voci:
            break
        meta = _DOMAIN_ICF_SEED.get(dom)
        if not meta:
            continue
        codice, desc_en, cond_it = meta
        out.append(
            {
                "codice": codice,
                "codice_icf": codice,
                "descrizione": desc_en,
                "condizione": cond_it,
                "tipo": TIPO_ATTUALE,
                "sezione_ui": "codici_soap",
                "fonte_codifica": "seed_metriche_grezzo",
                "problema_n": i + 1,
                "vas_condizione": None,
                "_seed_metriche": True,
            }
        )
    return out


def soap_rich_enough_for_scc_floor(analisi_soap: Dict[str, Any]) -> bool:
    """True se il corpo SOAP è abbastanza ricco da non meritare SCC=0 per soli ICD mancanti."""
    if not isinstance(analisi_soap, dict):
        return False
    sub = analisi_soap.get("subjective") if isinstance(analisi_soap.get("subjective"), dict) else {}
    obj = analisi_soap.get("objective") if isinstance(analisi_soap.get("objective"), dict) else {}
    ass = analisi_soap.get("assessment") if isinstance(analisi_soap.get("assessment"), dict) else {}
    ds_len = len(str((sub or {}).get("descrizione_sintomi") or "").strip())
    n_ds = len(obj.get("disfunzioni_somatiche") or []) if isinstance(obj.get("disfunzioni_somatiche"), list) else 0
    n_prob = len(ass.get("problemi_clinici") or []) if isinstance(ass.get("problemi_clinici"), list) else 0
    segni = len(str((obj or {}).get("segni_clinici") or "").strip())
    return ds_len >= 120 or n_ds >= 3 or n_prob >= 1 or segni >= 80


def applica_scc_floor_se_codici_assenti(
    analisi_soap: Dict[str, Any],
    codici: Optional[List[Dict[str, Any]]] = None,
) -> Optional[float]:
    """
    Se i codici sono vuoti ma il SOAP è ricco, calcola comunque SCC (PHS + carico SOAP).
    Evita il collasso a 0 tipico di troncamento ICD (regressione 373).
    """
    if not isinstance(analisi_soap, dict):
        return None
    if isinstance(codici, list) and len(codici) > 0:
        return None
    if not soap_rich_enough_for_scc_floor(analisi_soap):
        return None
    return calcola_scc_da_soap([], analisi_soap)


def arricchisci_assessment_metriche(
    analisi_soap: Dict[str, Any],
    codici: List[Dict[str, Any]],
    *,
    ricalcola_scc: bool = True,
    testo_grezzo: str = "",
    auto_seed_se_vuoti: bool = False,
) -> Dict[str, Any]:
    """
    Sincronizza ``assessment.vas_medio`` (solo attuali) e ``assessment.scc`` / ``score_complessita``.
    """
    if not isinstance(analisi_soap, dict):
        return analisi_soap or {}
    ass = analisi_soap.get("assessment")
    if not isinstance(ass, dict):
        ass = {}
        analisi_soap["assessment"] = ass

    codici_eff: List[Dict[str, Any]] = list(codici) if isinstance(codici, list) else []
    seeded = False
    if auto_seed_se_vuoti and not codici_eff:
        seeded_list = seed_codici_metriche_da_soap_grezzo(
            analisi_soap, testo_grezzo or ""
        )
        if seeded_list:
            codici_eff = seeded_list
            seeded = True
            # Espone i seed sulla SOAP solo se classificazione era vuota (metriche + UI VAS).
            existing = analisi_soap.get("classificazione_icd")
            if not isinstance(existing, list) or not existing:
                analisi_soap["classificazione_icd"] = list(seeded_list)

    vm = calc_vas_medio_attuali(codici_eff)
    if vm is not None:
        ass["vas_medio"] = vm
    else:
        ass.pop("vas_medio", None)

    if ricalcola_scc:
        scc = calcola_scc_da_soap(codici_eff, analisi_soap)
        if scc is None and not codici_eff:
            scc = applica_scc_floor_se_codici_assenti(analisi_soap, [])
        if scc is not None:
            ass["scc"] = scc
            ass["score_complessita"] = scc

    n_att, n_pre, n_cro, _ = conteggio_codici_per_metriche(codici_eff)
    ass["metriche_codici"] = {
        "n_attuali_vas": n_att,
        "n_pregressi_scc": n_pre,
        "n_croniche_scc": n_cro,
        "vas_medio_solo_attuali": vm,
        "seed_metriche": bool(seeded),
    }
    analisi_soap["assessment"] = ass
    return analisi_soap
