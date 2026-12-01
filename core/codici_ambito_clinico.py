# -*- coding: utf-8 -*-
"""
Classificazione interna dei codici SOAP (timeline, filtro «solo baseline», ecc.):

1) **costanti** — collegati a `problemi_clinici` con tipo `pregresso` (baseline cronica in UI).
2) **dinamici** — voci attuali / sintomi / fonti S su problemi `attuale` o non classificati.
3) **valutazione_o** — `icf_terapista` / `funzionamento_o_a`.

In **Visualizza** i codici sono raggruppati in **tre blocchi** (P1 attuali · P2 baseline · P3 valutazione O);
l’etichetta «baseline cronica» resta in chip solo se serve fuori contesto di blocco.

Le voci deprecate per etichette «mappa rete» vanno omesse prima della partizione
(``drop_legacy_mappa_rete_rows`` / timeline).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Tuple

AMBITO_COSTANTE = "costanti"
AMBITO_DINAMICO = "dinamici"
AMBITO_VALUTAZIONE_O = "valutazione_o"


def _norm(s: Any) -> str:
    return str(s or "").strip().lower()


def _stem_icd11_o_icf(codice: dict) -> str:
    if not isinstance(codice, dict):
        return ""
    raw = (
        codice.get("codice_icd11")
        or codice.get("codice_icf")
        or codice.get("codice_osics")
        or codice.get("codice")
        or ""
    )
    return str(raw).strip().upper().replace(" ", "")


def codice_e_baseline_cronico_fallback(codice: dict) -> bool:
    """
    True se il codice descrive baseline cronica P2 (catalogo PAT-P2-* o regola baseline).
    Vedi ``core.codici_pattern_clinici_catalog`` e regole COD-P2-*.
    """
    from core.codici_anamnesi_baseline import codice_e_regola_baseline_structural

    if codice_e_regola_baseline_structural(codice):
        return True
    from core.codici_pattern_clinici_catalog import codice_e_baseline_cronica_catalogo

    return codice_e_baseline_cronica_catalogo(codice)


# Alias retrocompatibile (chiamate esterne / storico)
codice_e_baseline_rinite_allergica = codice_e_baseline_cronico_fallback


def normalizza_baseline_cronica_soap_e_codici(soap: Any, codici_icd: Any) -> None:
    """
    Correzione minima **dopo** l'inferenza: se tutte le righe SOAP S di un
    `problema_n` passano `codice_e_baseline_cronico_fallback`, forza `pregresso`
    per coerenza con chip **Baseline cronica** in elenco unico. Non implementa la «logica di acquisizione»
    completa — quella è nei prompt Gemini.
    """
    if not isinstance(soap, dict) or not isinstance(codici_icd, list):
        return
    ass = soap.get("assessment")
    if isinstance(ass, str):
        ass = _parse_json_dict(ass)
        soap["assessment"] = ass
    if not isinstance(ass, dict):
        return
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return
    problemi_by_n: Dict[Any, dict] = {
        p.get("problema_n"): p
        for p in pc
        if isinstance(p, dict) and p.get("problema_n") is not None
    }
    by_pn: Dict[Any, List[dict]] = defaultdict(list)
    for c in codici_icd:
        if not isinstance(c, dict):
            continue
        su = str(c.get("sezione_ui") or "").strip().lower() or "codici_soap"
        if su != "codici_soap":
            continue
        fc = _norm(c.get("fonte_codifica"))
        if fc in ("icf_terapista", "funzionamento_o_a"):
            continue
        pn = c.get("problema_n")
        if pn is None:
            continue
        by_pn[pn].append(c)

    for pn, rows in by_pn.items():
        if not rows or not all(codice_e_baseline_cronico_fallback(r) for r in rows):
            continue
        p = problemi_by_n.get(pn)
        if isinstance(p, dict) and _norm(p.get("tipo")) == "attuale":
            p["tipo"] = "pregresso"


def classifica_ambito_codice_soap(codice: dict, problemi_by_n: Dict[Any, dict]) -> str:
    """
    Classifica una voce nella lista clinica SOAP (sezione UI standard).

    P3 (O): ICF terapista e righe accorpate da disfunzioni somatiche.
    P2 (baseline): solo condizioni croniche/pregresse documentate, non sintomi transitori.
    P1 (attuale): motivo di consulto, sintomi odierni, anche se problema_n mal classificato.
    """
    if not isinstance(codice, dict):
        return AMBITO_DINAMICO

    fc = _norm(codice.get("fonte_codifica"))
    orig = _norm(codice.get("origine_codifica"))

    def _ambito_da_scelta_operatore() -> Optional[str]:
        """Strato scelto in griglia (o inserimento manuale) ha priorità su fonte/euristiche."""
        amb_ui = _norm(codice.get("ambito_ui"))
        if amb_ui in ("p1_attuali", "motivo_seduta"):
            return AMBITO_DINAMICO
        if amb_ui in ("p2_baseline", "baseline_cronica"):
            return AMBITO_COSTANTE
        if amb_ui in ("p3_valutazione_o", "valutazione_o"):
            return AMBITO_VALUTAZIONE_O
        t = _norm(codice.get("tipo"))
        if t == "pregresso":
            return AMBITO_COSTANTE
        if t == "attuale":
            return AMBITO_DINAMICO
        return None

    # Griglia Strato / ➕ Nuovo: ``ambito_ui_operatore`` vince su fonte ICF/esame e baseline.
    if codice.get("ambito_ui_operatore"):
        scelto = _ambito_da_scelta_operatore()
        if scelto is not None:
            return scelto

    if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return AMBITO_VALUTAZIONE_O
    if orig in ("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"):
        return AMBITO_VALUTAZIONE_O

    # Tab ➕ Nuovo / griglia: la scelta P1/P2 dell'operatore vince sulle euristiche baseline
    # (es. ipertensione catalogata P2 non deve trascinare un P1 manuale «attuale»).
    try:
        from core.codici_sync_soap_s_o import voce_e_inserimento_manuale_operatore

        if voce_e_inserimento_manuale_operatore(codice):
            scelto = _ambito_da_scelta_operatore()
            if scelto is not None:
                return scelto
    except Exception:
        pass

    # Interventi chirurgici da anamnesi remota: sempre baseline/pregresso (mai motivo di consulto).
    if fc == "anamnesi_remota_intervento" or orig == "intervento_chirurgico_da_anamnesi":
        return AMBITO_COSTANTE

    if codice_e_baseline_cronico_fallback(codice):
        return AMBITO_COSTANTE

    if orig in ("core_anamnesi_baseline", "core_anamnesi_primo_colloquio"):
        return AMBITO_COSTANTE

    from core.codici_distribuzione_regole import (
        codice_descrive_sintomo_risolto,
        codice_descrive_sintomo_transitorio,
        problema_descrive_sintomo_transitorio,
    )

    # «Risolto» vale per sintomi attuali (P1), non per trauma/storia clinica remota (P2).
    if _norm(codice.get("stato_clinico_voce")) == "risolto":
        return AMBITO_DINAMICO

    if codice_descrive_sintomo_transitorio(codice) or codice_descrive_sintomo_risolto(codice):
        return AMBITO_DINAMICO

    pn = codice.get("problema_n")
    if pn is not None and pn in problemi_by_n:
        tipo_p = _norm(problemi_by_n[pn].get("tipo")) or "attuale"
        if tipo_p == "pregresso" and not problema_descrive_sintomo_transitorio(problemi_by_n[pn]):
            if not codice_descrive_sintomo_transitorio(codice):
                return AMBITO_COSTANTE

    if _norm(codice.get("tipo_problema_suggested")) == "attuale":
        return AMBITO_DINAMICO

    try:
        from core.metriche_vas_scc import TIPO_ATTUALE, TIPO_CRONICA, classifica_tipo_codice

        bucket = classifica_tipo_codice(codice)
        if bucket == TIPO_CRONICA:
            return AMBITO_COSTANTE
        if bucket == TIPO_ATTUALE:
            return AMBITO_DINAMICO
    except Exception:
        pass

    return AMBITO_DINAMICO


def partiziona_codici_soap(
    codici_soap: List[dict], problemi_clinici: List[Any]
) -> Dict[str, List[dict]]:
    problemi_by_n = {
        p.get("problema_n"): p
        for p in problemi_clinici
        if isinstance(p, dict) and p.get("problema_n") is not None
    }
    out = {AMBITO_COSTANTE: [], AMBITO_DINAMICO: [], AMBITO_VALUTAZIONE_O: []}
    for c in codici_soap:
        if not isinstance(c, dict):
            continue
        amb = classifica_ambito_codice_soap(c, problemi_by_n)
        out[amb].append(c)
    return out


def _parse_json_dict(blob: Any) -> dict:
    import json

    if isinstance(blob, dict):
        return blob
    if isinstance(blob, str) and blob.strip():
        try:
            o = json.loads(blob)
            return o if isinstance(o, dict) else {}
        except Exception:
            return {}
    return {}


def _problemi_from_soap_analisi(analisi_soap: Any) -> List[Any]:
    d = _parse_json_dict(analisi_soap)
    ass = d.get("assessment")
    if isinstance(ass, str):
        ass = _parse_json_dict(ass)
    if not isinstance(ass, dict):
        return []
    pc = ass.get("problemi_clinici")
    return pc if isinstance(pc, list) else []


def _parse_codici_icd(raw: Any) -> List[dict]:
    import json

    c = raw
    if isinstance(c, str):
        try:
            c = json.loads(c)
        except Exception:
            c = []
    if not isinstance(c, list):
        return []
    return [x for x in c if isinstance(x, dict)]


def _data_colloquio_analisi(
    row: dict, colloquio_model: Any
) -> Tuple[str, str]:
    """(iso_sort yyyy-mm-dd, display)"""
    cid = row.get("colloquio_id")
    if colloquio_model and cid:
        try:
            coll = colloquio_model.get_colloquio_by_id(cid)
            if coll and coll.get("data_colloquio"):
                raw_d = coll["data_colloquio"]
                ds = str(raw_d)[:10].replace("/", "-")
                try:
                    disp = colloquio_model.formatta_data_per_visualizzazione(raw_d)
                except Exception:
                    disp = ds
                return ds, disp
        except Exception:
            pass
    return "", "—"


def _stem_codice_timeline(c: dict) -> str:
    """Allineato a `normalizza_stem_codice_clinico` (stesso stem di dedup / stato temporale)."""
    from core.codici_stem import normalizza_stem_codice_clinico

    st = normalizza_stem_codice_clinico(c) if isinstance(c, dict) else None
    return (st or "").strip().upper()


def _vas_codice(c: dict) -> Optional[float]:
    v = c.get("vas_condizione", c.get("vas"))
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _etichetta_codice(c: dict) -> str:
    return str(
        c.get("codice_icd11")
        or c.get("codice_icf")
        or c.get("codice_osics")
        or c.get("codice")
        or "—"
    ).strip()


def _is_icf_voce(c: dict) -> bool:
    t = _norm(c.get("tipo"))
    if "icf" in t and "icd" not in t:
        return True
    if c.get("codice_icf") and not (
        c.get("codice_icd11") or c.get("codice_osics")
    ):
        return True
    return False


def _dedupe_dinamici_per_stem(din: List[dict]) -> List[dict]:
    """Stessa seduta: un solo VAS per stem (prevale l’ultima occorrenza nella lista)."""
    order: List[str] = []
    by_stem: Dict[str, dict] = {}
    for c in din:
        if not isinstance(c, dict):
            continue
        st = _stem_codice_timeline(c)
        if not st or st == "—":
            continue
        if st not in by_stem:
            order.append(st)
        by_stem[st] = c
    return [by_stem[s] for s in order]


def timeline_codici_dinamici(
    analisi_rows: List[dict],
    colloquio_model: Any,
    row_is_sportiva: Callable[[dict], bool],
    want_sportiva: bool,
    max_sedute: int = 20,
) -> List[dict]:
    """
    Per ogni analisi (stessa modalità), estrae i codici **dinamici** con VAS e andamento
    rispetto alla seduta precedente in cui compariva lo **stesso stem** codice.

    Ordine output: cronologico **crescente** (vecchio → recente). La UI può invertire.

    Ogni elemento::
        ``data_sort``, ``data_display``, ``colloquio_id``, ``analisi_id``,
        ``voci``: [{ ``stem``, ``etichetta``, ``vas``, ``vas_prev``, ``delta``,
                    ``trend`` in (``nuovo``, ``su``, ``giù``, ``stabile``, ``n/d``),
                    ``condizione``, ``is_icf`` }]
    """
    EPS = 0.05
    raw_rows: List[dict] = []
    for row in analisi_rows:
        if not isinstance(row, dict):
            continue
        if bool(row_is_sportiva(row)) != bool(want_sportiva):
            continue
        codici = _parse_codici_icd(row.get("codici_icd"))
        soap = row.get("analisi_soap")
        problemi = _problemi_from_soap_analisi(soap)
        from copy import deepcopy

        from core.codici_classificazione_filtro import is_legacy_mappa_rete_row

        soap_only = [c for c in codici if not is_legacy_mappa_rete_row(c)]
        pc_eff = deepcopy(problemi)
        normalizza_baseline_cronica_soap_e_codici(
            {"assessment": {"problemi_clinici": pc_eff}}, soap_only
        )
        part = partiziona_codici_soap(soap_only, pc_eff)
        din = _dedupe_dinamici_per_stem(part.get(AMBITO_DINAMICO) or [])
        din = [
            c
            for c in din
            if str(c.get("stato_clinico_voce") or "").strip().lower() != "risolto"
        ]
        if not din:
            continue
        ds, disp = _data_colloquio_analisi(row, colloquio_model)
        raw_rows.append(
            {
                "data_sort": ds,
                "data_display": disp,
                "_din": din,
                "_colloquio_id": row.get("colloquio_id"),
                "_analisi_id": row.get("id"),
            }
        )

    raw_rows.sort(key=lambda x: (x.get("data_sort") or "", x.get("data_display") or ""))
    if max_sedute and len(raw_rows) > max_sedute:
        raw_rows = raw_rows[-max_sedute:]

    last_vas_by_stem: Dict[str, float] = {}
    righe: List[dict] = []
    for block in raw_rows:
        din = block["_din"]
        voci: List[dict] = []
        for c in din:
            stem = _stem_codice_timeline(c)
            eti = _etichetta_codice(c)
            vas = _vas_codice(c)
            cond = (c.get("condizione") or c.get("diagnosis") or "").strip()
            if len(cond) > 72:
                cond = cond[:69] + "…"
            prev = last_vas_by_stem.get(stem)
            trend = "n/d"
            delta = None
            if vas is None:
                trend = "n/d"
            elif prev is None:
                trend = "nuovo"
            else:
                delta = vas - prev
                if abs(delta) < EPS:
                    trend = "stabile"
                elif delta > 0:
                    trend = "su"
                else:
                    trend = "giù"
            voci.append(
                {
                    "stem": stem,
                    "etichetta": eti,
                    "vas": vas,
                    "vas_prev": prev,
                    "delta": delta,
                    "trend": trend,
                    "condizione": cond,
                    "is_icf": _is_icf_voce(c),
                }
            )
            if vas is not None:
                last_vas_by_stem[stem] = vas
        righe.append(
            {
                "data_sort": block["data_sort"],
                "data_display": block["data_display"],
                "colloquio_id": block.get("_colloquio_id"),
                "analisi_id": block.get("_analisi_id"),
                "voci": voci,
            }
        )
    return righe
