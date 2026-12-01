# -*- coding: utf-8 -*-
"""Helper per modifica mattonelle SOAP Assessment (A) e Piano (P)."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

STATI_EVOLUTIVI_PROBLEMA = (
    "non_valutabile",
    "risolto",
    "in_risoluzione",
    "stabile",
    "peggiorato",
    "in_peggioramento",
    "in_miglioramento",
    "migliorato",
    "emerso_in_seduta",
    "iniziale",
    "evoluto_stesso_filone",
)

ETICHETTE_STATI_EVOLUTIVI = {
    "non_valutabile": "Non valutabile",
    "risolto": "Risolto",
    "in_risoluzione": "In risoluzione",
    "stabile": "Stabile",
    "peggiorato": "Peggiorato",
    "in_peggioramento": "In peggioramento",
    "in_miglioramento": "In miglioramento",
    "migliorato": "Migliorato",
    "emerso_in_seduta": "Emerso in seduta (prima segnalazione)",
    "iniziale": "In valutazione iniziale (prima visita)",
    "evoluto_stesso_filone": "Evoluto (stesso filone)",
}

PRIORITA_CLINICA_OPZIONI = ("Bassa", "Media", "Alta", "Urgente")
URGENZA_VALUTAZIONE_OPZIONI = ("routine", "urgente", "immediata")


def linee_da_testo(testo: str) -> List[str]:
    raw = [x.strip() for x in (testo or "").splitlines() if x.strip()]
    try:
        from core.assessment_sezione_a_ui import dedup_voci_cliniche_testo

        return dedup_voci_cliniche_testo(raw)
    except Exception:
        return raw


def categorizzazione_dedupata_per_ui(assessment: Dict[str, Any]) -> Tuple[str, str, str]:
    """Estrae risolti/persistenti/nuovi come in visualizzazione A (senza duplicati)."""
    try:
        from core.assessment_sezione_a_ui import estrai_blocchi_evoluzione

        evo = estrai_blocchi_evoluzione(assessment)
        return (
            liste_a_testo(evo.get("risolti")),
            liste_a_testo(evo.get("persistenti")),
            liste_a_testo(evo.get("nuovi")),
        )
    except Exception:
        return estrai_categorizzazione_linee(assessment)


def liste_a_testo(items: Any) -> str:
    if isinstance(items, list):
        return "\n".join(str(x).strip() for x in items if str(x).strip())
    if items is None:
        return ""
    return str(items).strip()


def normalizza_assessment(assessment: Any) -> Dict[str, Any]:
    if isinstance(assessment, dict):
        return dict(assessment)
    return {}


def normalizza_plan(plan: Any) -> Dict[str, Any]:
    if isinstance(plan, dict):
        return dict(plan)
    return {}


def normalizza_problemi_clinici(raw: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for p in raw:
        if isinstance(p, dict):
            out.append(dict(p))
    return out


def estrai_categorizzazione_linee(assessment: Dict[str, Any]) -> Tuple[str, str, str]:
    cat = assessment.get("categorizzazione_sintomi")
    if not isinstance(cat, dict):
        return "", "", ""
    return (
        liste_a_testo(cat.get("risolti")),
        liste_a_testo(cat.get("persistenti")),
        liste_a_testo(cat.get("nuovi")),
    )


def applica_categorizzazione_sintomi(
    assessment: Dict[str, Any],
    risolti_txt: str,
    persistenti_txt: str,
    nuovi_txt: str,
) -> None:
    risolti = linee_da_testo(risolti_txt)
    persistenti = linee_da_testo(persistenti_txt)
    nuovi = linee_da_testo(nuovi_txt)
    if not (risolti or persistenti or nuovi):
        assessment.pop("categorizzazione_sintomi", None)
        return
    assessment["categorizzazione_sintomi"] = {
        "risolti": risolti,
        "persistenti": persistenti,
        "nuovi": nuovi,
    }


def indice_priorita_clinica(valore: Any) -> int:
    opzioni = PRIORITA_CLINICA_OPZIONI
    cur = str(valore or "Media").strip()
    try:
        return opzioni.index(cur)
    except ValueError:
        u = cur.upper()
        if "URGENT" in u:
            return 3
        if "ALTA" in u or "HIGH" in u:
            return 2
        if "MEDIA" in u or "MODERAT" in u:
            return 1
        return 0


def indice_urgenza(valore: Any) -> int:
    cur = str(valore or "routine").strip().lower()
    try:
        return URGENZA_VALUTAZIONE_OPZIONI.index(cur)
    except ValueError:
        return 0


def indice_stato_evolutivo(valore: Any) -> int:
    cur = str(valore or "non_valutabile").strip().lower()
    try:
        return STATI_EVOLUTIVI_PROBLEMA.index(cur)
    except ValueError:
        return 0


def indice_tipo_problema(valore: Any) -> int:
    return 0 if str(valore or "attuale").strip().lower() == "attuale" else 1


def costruisci_problemi_da_righe_form(
    righe: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Ogni riga: problema_n, descrizione, tipo, stato_evolutivo, gravita (opz.)."""
    out: List[Dict[str, Any]] = []
    seen_desc: set[str] = set()
    for row in righe:
        desc = str(row.get("descrizione") or "").strip()
        if not desc:
            continue
        import re

        dk = re.sub(r"[^\w]+", "", desc.lower())[:120]
        if dk in seen_desc:
            continue
        seen_desc.add(dk)
        pn = row.get("problema_n")
        try:
            pn_int = int(pn) if pn is not None and str(pn).strip() != "" else len(out) + 1
        except (TypeError, ValueError):
            pn_int = len(out) + 1
        tipo = str(row.get("tipo") or "attuale").strip().lower()
        if tipo not in ("attuale", "pregresso"):
            tipo = "attuale"
        stato = str(row.get("stato_evolutivo") or "non_valutabile").strip().lower()
        if stato not in STATI_EVOLUTIVI_PROBLEMA:
            stato = "non_valutabile"
        item: Dict[str, Any] = {
            "problema_n": pn_int,
            "descrizione": desc,
            "tipo": tipo,
            "stato_evolutivo": stato,
        }
        grav = str(row.get("gravita") or "").strip()
        if grav:
            item["gravita"] = grav
        out.append(item)
    return out


def ripara_assessment_problemi(assessment: Dict[str, Any]) -> Dict[str, Any]:
    """Dedup problema_n e normalizza lista problemi (stesso comportamento del validator)."""
    from features.soap_validator import SOAPValidator

    soap = {"assessment": copy.deepcopy(assessment)}
    soap = SOAPValidator(None).ripara_struttura_assessment_minima(soap)
    ass = soap.get("assessment")
    return ass if isinstance(ass, dict) else assessment


def prepara_soap_dopo_salvataggio_tile(
    soap: Dict[str, Any],
    *,
    preserve_categorizzazione: bool = False,
) -> Dict[str, Any]:
    from core.soap_evolution_assessment import harmonize_assessment_evolution
    from features.soap_validator import SOAPValidator

    soap = copy.deepcopy(soap)
    soap = SOAPValidator(None).ripara_struttura_assessment_minima(soap)
    return harmonize_assessment_evolution(
        soap, overwrite_categorizzazione=not preserve_categorizzazione
    )


def merge_analisi_evolutiva_trend(
    soap: Dict[str, Any],
    trend_evolutivo: str,
    vah_pct: Optional[float],
) -> None:
    ae = soap.get("analisi_evolutiva")
    if not isinstance(ae, dict):
        ae = {}
    trend = (trend_evolutivo or "").strip()
    if trend:
        ae["trend_evolutivo"] = trend
    elif "trend_evolutivo" in ae and not trend:
        ae.pop("trend_evolutivo", None)
    if vah_pct is not None:
        ae["vah_percentuale_miglioramento"] = round(float(vah_pct), 1)
    if ae:
        soap["analisi_evolutiva"] = ae
    elif "analisi_evolutiva" in soap:
        soap.pop("analisi_evolutiva", None)

    ass = soap.get("assessment")
    if isinstance(ass, dict) and trend:
        ass["trend_evolutivo"] = trend
        if vah_pct is not None:
            ass["vah_percentuale_miglioramento"] = round(float(vah_pct), 1)


def _pn_int(pn: Any) -> Optional[int]:
    try:
        return int(pn)
    except (TypeError, ValueError):
        return None


def _desc_core(desc: Any) -> str:
    return str(desc or "").split("| O:")[0].strip()


def problemi_fingerprint(problemi: List[Dict[str, Any]]) -> Tuple[Tuple[Any, ...], ...]:
    """Fingerprint stabile per rilevare edit P1 (n, tipo, stato, descrizione)."""
    rows: List[Tuple[Any, ...]] = []
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        rows.append(
            (
                _pn_int(p.get("problema_n")),
                str(p.get("tipo") or "attuale").strip().lower(),
                str(p.get("stato_evolutivo") or "").strip().lower(),
                _desc_core(p.get("descrizione")).lower(),
            )
        )
    return tuple(rows)


def normalizza_problemi_p1_per_ui(problemi: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Compact frammenti narrativi + scrub distretto (Mano/piede) prima della UI A."""
    from core.assessment_problemi_blob import compact_problemi_frammenti_narrativi

    return compact_problemi_frammenti_narrativi(normalizza_problemi_clinici(problemi))


def sync_codici_labels_da_problemi(
    codici: List[Dict[str, Any]],
    problemi: List[Dict[str, Any]],
    *,
    marca_lock: bool = True,
) -> List[Dict[str, Any]]:
    """
    Propaga descrizione P1 → motivazione/condizione sulle righe Codici & VAS
    con lo stesso ``problema_n`` (hinge). Non crea/elimina righe codice.
    """
    by_pn: Dict[int, Dict[str, Any]] = {}
    for p in problemi or []:
        if not isinstance(p, dict):
            continue
        pn = _pn_int(p.get("problema_n"))
        if pn is None:
            continue
        by_pn[pn] = p

    out: List[Dict[str, Any]] = []
    for c in codici or []:
        if not isinstance(c, dict):
            out.append(c)
            continue
        row = dict(c)
        pn = _pn_int(row.get("problema_n"))
        if pn is None or pn not in by_pn:
            out.append(row)
            continue
        desc = _desc_core(by_pn[pn].get("descrizione"))
        if not desc:
            out.append(row)
            continue
        prev = str(
            row.get("motivazione")
            or row.get("condizione")
            or row.get("descrizione_breve")
            or ""
        ).strip()
        if prev == desc:
            out.append(row)
            continue
        row["motivazione"] = desc[:400]
        # Solo se condizione era allineata alla vecchia etichetta IT (non codice WHO EN)
        cond = str(row.get("condizione") or "").strip()
        if cond and prev and cond[:80].lower() == prev[:80].lower():
            row["condizione"] = desc[:200]
        if marca_lock:
            try:
                from core.codici_lock_operatore import marca_lock_operatore

                marca_lock_operatore(row)
            except Exception:
                row["lock_modifica_operatore"] = True
        out.append(row)
    return out


def applica_problemi_p1_su_assessment(
    assessment: Dict[str, Any],
    problemi: List[Dict[str, Any]],
    *,
    overwrite_categorizzazione: bool = True,
) -> Dict[str, Any]:
    """
    Scrive ``problemi_clinici`` in A e, se richiesto, riallinea
    ``categorizzazione_sintomi`` (incidenza edit P1 → Assessment).
    """
    ass = dict(assessment or {})
    cleaned = normalizza_problemi_p1_per_ui(problemi)
    ass["problemi_clinici"] = cleaned
    ass = ripara_assessment_problemi(ass)
    if overwrite_categorizzazione:
        soap = prepara_soap_dopo_salvataggio_tile(
            {"assessment": ass},
            preserve_categorizzazione=False,
        )
        out = soap.get("assessment")
        return out if isinstance(out, dict) else ass
    return ass
