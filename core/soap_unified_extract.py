# -*- coding: utf-8 -*-
"""
Estrazione clinica unificata organizzata per sezioni SOAP.

⚠️ SPERIMENTALE.

Questo modulo non rappresenta la pipeline di produzione canonica.
La pipeline canonica e:
- Step 1 estratto;
- sanitize/enrich offline;
- persistenza artefatto Step 1;
- proiezione Step 1 -> SOAP;
- sync finale SOAP <- Step 1.

Attivare solo in test espliciti con `ANETOMY_SOAP_UNIFIED_EXTRACT=1`.
Non mescolare con altri path Step 1 nello stesso flusso.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

from core.clinical_extract_step1 import (
    STEP1_SYSTEM_BRIEF,
    _as_clean_list,
    _dedupe_string_list_loose,
    preprocess_transcript_for_step1,
)

# Chiavi JSON attese dal modello (allineate ai box SOAP dell'app)
SOAP_EXTRACT_SUBJECTIVE_KEYS = (
    "sintomi_riferiti",
    "anamnesi_patologica_remota",
    "storia_recente_iter",
    "evoluzione_seduta_precedente",
    "farmaci_comorbidita",
    "esami_citati_anamnesi",
    "fattori_aggravanti",
    "fattori_allevianti",
)

SOAP_EXTRACT_OBJECTIVE_KEYS = (
    "reperti_palpazione_esame",
    "test_funzionali_rom",
    "limitazioni_funzionali_osservate",
    "segni_clinici_osservati",
    "fattori_rischio_oggettivi",
)

SOAP_EXTRACT_ASSESSMENT_KEYS = (
    "valutazioni_cliniche",
    "ipotesi_diagnostiche",
    "osservazioni_generiche",
)

SOAP_EXTRACT_PLAN_KEYS = (
    "interventi_seduta",
    "esercizi_autocura",
    "esami_da_richiedere",
    "follow_up",
    "raccomandazioni",
)


def soap_unified_extract_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_UNIFIED_EXTRACT_ENABLED", False))
    except Exception:
        return False


def _escape_body(text: str) -> str:
    return (text or "").replace("{", "{{").replace("}", "}}")


def _lines(section: Any, key: str) -> List[str]:
    if not isinstance(section, dict):
        return []
    return _as_clean_list(section.get(key))


def build_soap_unified_extract_prompt(
    testo_anonimizzato: str,
    *,
    modalita: str = "primo",
    baseline_step1: Optional[Dict[str, Any]] = None,
) -> str:
    """Prompt unico: estrazione completa ASR → bucket SOAP (no codici ICD/ICF)."""
    body = _escape_body(preprocess_transcript_for_step1(testo_anonimizzato or ""))
    evolutiva = (modalita or "").strip().lower() == "evolutiva"
    baseline_blocco = ""
    if evolutiva and isinstance(baseline_step1, dict):
        try:
            from core.step1_evolutivo import format_baseline_step1_for_prompt

            baseline_blocco = format_baseline_step1_for_prompt(baseline_step1)
        except Exception:
            baseline_blocco = ""

    modalita_txt = (
        "SEDUTA EVOLUTIVA (follow-up): estrai **tutto** ciò che il paziente/clinico dice "
        "in questa seduta; per anamnesi remota riporta **solo eventi nuovi** non già in baseline. "
        "Per sintomi: nuovi, cambiati, invariati (usa bucket evoluzione / sintomi_riferiti)."
        if evolutiva
        else "PRIMO COLLOQUIO: estrai **tutti** gli elementi clinici citati nel transcript, "
        "senza comprimere eventi distinti in una sola riga generica."
    )

    schema_example = {
        "estrazione_clinica_soap": {
            "subjective": {k: ["…"] for k in SOAP_EXTRACT_SUBJECTIVE_KEYS},
            "objective": {k: ["…"] for k in SOAP_EXTRACT_OBJECTIVE_KEYS},
            "assessment": {k: ["…"] for k in SOAP_EXTRACT_ASSESSMENT_KEYS},
            "plan": {k: ["…"] for k in SOAP_EXTRACT_PLAN_KEYS},
        }
    }

    baseline_section = ""
    if baseline_blocco.strip():
        baseline_section = f"""
BASELINE SEDUTA PRECEDENTE (non duplicare se invariato; segnala solo delta o aggiunte):
{baseline_blocco}
"""

    return f"""{STEP1_SYSTEM_BRIEF}

MODALITÀ: {modalita_txt}
{baseline_section}

INPUT (trascrizione de-identificata, può contenere errori ASR):
---
{body}
---

COMPITO — **estrazione clinica completa organizzata SOAP** (NON generare `analisi_soap` finale, NON codici ICD/ICF):

1. **Scansiona l'intero transcript** e per ogni evidenza clinica ancorata al testo crea **una riga** nel bucket corretto.
2. **Non omettere** traumi, interventi, farmaci, sintomi, reperti palpatori, test, piano esplicito **se compaiono nel dialogo** (anche con refusi ASR).
3. **Non inventare** dati assenti. Parafrasi clinica breve; elimina solo filler/dialogo non clinico.
4. **Smistamento (ATTR-01):**
   - **S / subjective**: voce del paziente, anamnesi remota, iter/accertamenti, farmaci, esami citati in anamnesi, fattori aggravanti/allevianti riferiti.
   - **O / objective**: palpazione, test/ROM, limitazioni **osservate/misurate dal terapista** in seduta, segni visibili.
   - **A / assessment**: giudizi/ipotesi del clinico (probabilistiche se non certe).
   - **P / plan**: manovre in seduta, esercizi, esami da richiedere, follow-up detti dal terapista.
5. **Vietato** cataloghi anatomici infiniti o ripetizioni ASR identiche: deduplica, una riga per evento distinto.
6. Array vuoti `[]` se la sezione non ha contenuto nel transcript.

OUTPUT — solo JSON valido con questa struttura (sostituisci `…` con stringhe reali o `[]`):

{json.dumps(schema_example, ensure_ascii=False, indent=2)}

Nient'altro fuori dal JSON."""


def parse_soap_unified_extract_response(raw: str) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Parse risposta LLM → dict normalizzato. Ritorna (data, errori)."""
    errors: List[str] = []
    txt = str(raw or "").strip()
    if not txt:
        return None, ["risposta vuota"]
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.I)
        txt = re.sub(r"\s*```\s*$", "", txt)
    try:
        data = json.loads(txt)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", txt)
        if not m:
            return None, ["JSON non valido"]
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            return None, [f"JSON non valido: {e}"]

    if not isinstance(data, dict):
        return None, ["root non oggetto"]

    ext = data.get("estrazione_clinica_soap")
    if not isinstance(ext, dict):
        ext = data if any(k in data for k in ("subjective", "objective")) else None
    if not isinstance(ext, dict):
        return None, ["manca estrazione_clinica_soap"]

    out = {"estrazione_clinica_soap": _normalize_extract_sections(ext)}
    return out, errors


def _normalize_extract_sections(ext: Dict[str, Any]) -> Dict[str, Any]:
    """Normalizza liste stringa per sezione."""
    norm: Dict[str, Any] = {}
    for sec_name, keys in (
        ("subjective", SOAP_EXTRACT_SUBJECTIVE_KEYS),
        ("objective", SOAP_EXTRACT_OBJECTIVE_KEYS),
        ("assessment", SOAP_EXTRACT_ASSESSMENT_KEYS),
        ("plan", SOAP_EXTRACT_PLAN_KEYS),
    ):
        block = ext.get(sec_name) if isinstance(ext.get(sec_name), dict) else {}
        norm[sec_name] = {
            k: _dedupe_string_list_loose(_as_clean_list(block.get(k))) for k in keys
        }
    return norm


def unified_extract_to_step1_parsed(
    data: Dict[str, Any],
    *,
    modalita: str = "primo",
) -> Dict[str, Any]:
    """
    Converte estrazione SOAP → formato Step 1 legacy (`estratto_strutturato` + CMR)
    per riuso di compila/sync esistenti.
    """
    ext = (data or {}).get("estrazione_clinica_soap") or {}
    sub = ext.get("subjective") or {}
    obj = ext.get("objective") or {}
    ass = ext.get("assessment") or {}
    plan = ext.get("plan") or {}
    evolutiva = (modalita or "").strip().lower() == "evolutiva"

    reperti = _dedupe_string_list_loose(
        _lines(obj, "reperti_palpazione_esame")
        + _lines(obj, "test_funzionali_rom")
    )
    piano = _dedupe_string_list_loose(
        _lines(plan, "interventi_seduta")
        + _lines(plan, "esercizi_autocura")
        + _lines(plan, "esami_da_richiedere")
        + _lines(plan, "follow_up")
        + _lines(plan, "raccomandazioni")
    )

    estr: Dict[str, List[str]] = {
        "sintomi_attuali": _lines(sub, "sintomi_riferiti"),
        "sintomi_invariati_rispetto_baseline": [],
        "storia_recente_problema_attuale": _lines(sub, "storia_recente_iter"),
        "evoluzione_rispetto_seduta_precedente": _lines(sub, "evoluzione_seduta_precedente"),
        "anamnesi_patologica_remota": _lines(sub, "anamnesi_patologica_remota"),
        "farmaci_comorbidita_fattori_rischio": _lines(sub, "farmaci_comorbidita"),
        "esami_referti_citati": _lines(sub, "esami_citati_anamnesi"),
        "reperti_obiettivi_terapista": reperti,
        "piano_esplicito": piano,
    }

    if not evolutiva:
        estr["sintomi_invariati_rispetto_baseline"] = []
        estr["evoluzione_rispetto_seduta_precedente"] = []

    cmr = {
        "rappresentazione_del_problema": " ".join(_lines(ass, "valutazioni_cliniche")[:3]).strip(),
        "timeline_clinica": [],
        "fattori_contribuenti": [],
        "ipotesi_o_filoni_da_verificare": _lines(ass, "ipotesi_diagnostiche"),
        "incertezze_e_dati_da_verificare": [],
    }
    og = _lines(ass, "osservazioni_generiche")
    if og:
        cmr.setdefault("osservazioni_generiche", og)

    return {
        "estratto_strutturato": estr,
        "clinical_medical_reasoning": cmr,
        "clinical_facts": [],
        "narrativa_clinica_estratta": "",
        "_soap_unified_extract": True,
        "_estrazione_clinica_soap": deepcopy(ext),
        "_step1_modalita": "evolutiva" if evolutiva else "primo",
    }


def project_unified_extract_to_analisi_soap(
    data: Dict[str, Any],
    *,
    compose_mode: str = "default",
) -> Dict[str, Any]:
    """
    Proiezione diretta estrazione SOAP → `analisi_soap` (campi app).
    Usa compiler esistenti dove possibile.
    """
    step1 = unified_extract_to_step1_parsed(
        data, modalita="evolutiva" if compose_mode == "evolutiva" else "primo"
    )
    ext = (data or {}).get("estrazione_clinica_soap") or {}
    sub_ext = ext.get("subjective") or {}
    obj_ext = ext.get("objective") or {}
    ass_ext = ext.get("assessment") or {}
    plan_ext = ext.get("plan") or {}

    soap: Dict[str, Any] = {
        "subjective": {},
        "objective": {},
        "assessment": {},
        "plan": {},
    }

    try:
        from core.sintomi_step1_fidelity import compila_descrizione_sintomi_da_step1

        ds = compila_descrizione_sintomi_da_step1(step1)
        if ds.strip():
            soap["subjective"]["descrizione_sintomi"] = ds.strip()
    except Exception:
        sintomi = _lines(sub_ext, "sintomi_riferiti")
        if sintomi:
            soap["subjective"]["descrizione_sintomi"] = " ".join(sintomi[:12])

    try:
        from core.step1_soap_sync import _storia_clinica_da_estratto

        storia = _storia_clinica_da_estratto(step1, compose_mode=compose_mode)
        if storia.strip():
            soap["subjective"]["storia_clinica"] = storia
    except Exception:
        pass

    farm = _lines(sub_ext, "farmaci_comorbidita")
    if farm:
        try:
            from core.soap_step1_invariants import scrub_medicazioni_field

            soap["subjective"]["medicazioni_attuali"] = scrub_medicazioni_field(
                "; ".join(farm[:10])
            )
        except Exception:
            soap["subjective"]["medicazioni_attuali"] = "; ".join(farm[:10])

    agg = _lines(sub_ext, "fattori_aggravanti")
    alle = _lines(sub_ext, "fattori_allevianti")
    if agg:
        soap["subjective"]["fattori_aggravanti"] = agg if len(agg) > 1 else agg[0]
    if alle:
        soap["subjective"]["fattori_allevianti"] = alle if len(alle) > 1 else alle[0]

    reperti = step1.get("estratto_strutturato", {}).get("reperti_obiettivi_terapista") or []
    if reperti:
        soap["objective"]["osservazioni_esame"] = list(reperti)

    lim = _lines(obj_ext, "limitazioni_funzionali_osservate")
    if lim:
        soap["objective"]["limitazioni_funzionali"] = "; ".join(lim[:8])

    segni = _lines(obj_ext, "segni_clinici_osservati")
    if segni:
        soap["objective"]["segni_clinici"] = "; ".join(segni[:8])

    fr = _lines(obj_ext, "fattori_rischio_oggettivi")
    if fr:
        soap["objective"]["fattori_rischio"] = "; ".join(fr[:6])

    ip = _lines(ass_ext, "ipotesi_diagnostiche")
    if ip:
        soap["assessment"]["ipotesi_diagnostiche"] = ip
    og = _lines(ass_ext, "osservazioni_generiche")
    if og:
        soap["assessment"]["osservazioni_generiche"] = og

    rac = _dedupe_string_list_loose(
        _lines(plan_ext, "raccomandazioni") + _lines(plan_ext, "interventi_seduta")
    )
    if rac:
        soap["plan"]["raccomandazioni_immediate"] = rac
    esami = _lines(plan_ext, "esami_da_richiedere")
    if esami:
        soap["plan"]["esami_da_prescrivere"] = esami
        soap["plan"]["esami_consigliati"] = esami
    es_auto = _lines(plan_ext, "esercizi_autocura")
    if es_auto:
        soap["plan"]["esercizi_autocura"] = es_auto
    fu = _lines(plan_ext, "follow_up")
    if fu:
        soap["plan"]["monitoraggio_followup"] = fu

    soap["_soap_unified_projected"] = True
    return soap


def step1_parsed_from_unified(data: Dict[str, Any], *, modalita: str = "primo") -> Dict[str, Any]:
    """Alias pubblico per integrazione pipeline."""
    return unified_extract_to_step1_parsed(data, modalita=modalita)
