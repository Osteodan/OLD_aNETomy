# -*- coding: utf-8 -*-
"""
Pipeline prima visita: fatti grezzi → reconciliazione baseline/episodio → SOAP evolutiva.

Step logici (allineati al modello prodotto):
  1. Fact extraction (prompt Step 1 + enrich post-sanitize)
  2. Reconciliation (tag episodio_clinico su clinical_facts)
  3. Objective mapping (osservato vs interpretazione)
  4. Clinical coding guardrails (prima visita = pochi codici)
  5. SOAP composer (S/O/A/P da estratto, assessment probabilistico)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

EPISODIO_BASELINE = "baseline"
EPISODIO_ACUTE = "acute"
EPISODIO_UNKNOWN = "unknown"

CONFIDENZA_ALTA = "alta"


def cap_piano_righe_from_module(lines: List[str]) -> List[str]:
    try:
        from core.soap_fedele_colloquio import cap_piano_righe

        return cap_piano_righe(lines)
    except Exception:
        return [str(x).strip() for x in lines if str(x).strip()][:7]

CONFIDENZA_MEDIA = "media"
CONFIDENZA_BASSA = "bassa"

_RE_INTERPRETAZIONE_REPERTO = re.compile(
    r"(?i)(?:"
    r"\bpossibile\b|\bsospett\w*|\bprobabile\b|\bipotizz\w*|da\s+confermare|"
    r"sembr[ae]\s+indicare|compatibile\s+con|"
    r"componente\s+neuro|disregolazione|"
    r"tensione\s+trigemin|irritazione\s+(?:del\s+)?nervo"
    r")",
)
_RE_INFERENZA_SINTOMO = re.compile(
    r"(?i)\b(sospetta|probabilmente|ipotizz|da\s+confermare|"
    r"sembr[ae]\s+riferire|attribuisce\s+a)\b",
)
_RE_CAUSALITA = re.compile(
    r"(?i)\b(dovuto\s+a|causato\s+da|secondari[ao]\s+a|"
    r"conseguenza\s+di|per\s+cui|quindi)\b",
)

_BASELINE_ARRAY_KEYS = frozenset(
    {
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
    }
)
_ACUTE_ARRAY_KEYS = frozenset(
    {
        "sintomi_attuali",
        "sintomi_invariati_rispetto_baseline",
        "storia_recente_problema_attuale",
        "reperti_obiettivi_terapista",
        "piano_esplicito",
    }
)

_MAX_CODICI_PRIMA_VISITA = 8


def prima_visita_pipeline_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "PRIMA_VISITA_PIPELINE_ENABLED", True))
    except Exception:
        return True


def is_prima_visita_step1(step1_parsed: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(step1_parsed, dict):
        return False
    if step1_parsed.get("_step1_modalita") == "evolutiva":
        return False
    try:
        from core.step1_longitudinale import is_seduta_evolutiva

        if is_seduta_evolutiva(step1_parsed):
            return False
    except Exception:
        pass
    return True


def infer_episodio_clinico(array_key: str, text: str = "") -> str:
    key = str(array_key or "").strip()
    if key in _BASELINE_ARRAY_KEYS:
        return EPISODIO_BASELINE
    if key in _ACUTE_ARRAY_KEYS:
        if key == "storia_recente_problema_attuale" and _RE_INTERPRETAZIONE_REPERTO.search(
            text or ""
        ):
            return EPISODIO_UNKNOWN
        return EPISODIO_ACUTE
    return EPISODIO_UNKNOWN


def _norm_filono_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())[:120]


def infer_confidenza_estrazione(text: str, *, array_key: str = "") -> str:
    t = str(text or "").strip()
    if not t:
        return CONFIDENZA_BASSA
    if _RE_CAUSALITA.search(t) or _RE_INTERPRETAZIONE_REPERTO.search(t):
        return CONFIDENZA_BASSA
    if _RE_INFERENZA_SINTOMO.search(t):
        return CONFIDENZA_MEDIA
    if array_key == "reperti_obiettivi_terapista" and re.search(
        r"(?i)\b(rilevat|in\s+seduta|palpaz|rom\b|test\s+)",
        t,
    ):
        return CONFIDENZA_ALTA
    if array_key in ("sintomi_attuali", "sintomi_invariati_rispetto_baseline"):
        return CONFIDENZA_ALTA
    if array_key in _BASELINE_ARRAY_KEYS:
        return CONFIDENZA_MEDIA
    return CONFIDENZA_MEDIA


def enrich_clinical_facts_prima_visita(
    facts: List[Dict[str, Any]],
    structured: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Tag obbligatori episodio_clinico + testo_grezzo + confidenza su ogni fact."""
    phrase_by_id: Dict[str, str] = {}
    if isinstance(structured, dict):
        from core.step1_pipeline import _ARRAY_CATEGORIA, dedup, split_fact

        for arr_key in _ARRAY_CATEGORIA:
            for phrase in dedup(structured.get(arr_key)):
                for chunk in split_fact(str(phrase)):
                    from core.step1_pipeline import generate_fact_id, infer_sottocategoria
                    from core.step1_pipeline import normalize_distretto, extract_lato

                    cat = _ARRAY_CATEGORIA[arr_key]
                    dist = normalize_distretto(chunk)
                    lat = extract_lato(dist, chunk)
                    sub = infer_sottocategoria(chunk)
                    fid = generate_fact_id(cat, sub, dist, lat)
                    phrase_by_id[fid] = chunk.strip()

    out: List[Dict[str, Any]] = []
    for f in facts or []:
        if not isinstance(f, dict):
            continue
        row = dict(f)
        fid = str(row.get("fact_id") or "").strip()
        grezzo = phrase_by_id.get(fid) or str(row.get("testo_grezzo") or "").strip()
        row["testo_grezzo"] = grezzo[:500] if grezzo else ""
        ak = str(row.get("_array_key") or row.get("categoria") or "")
        row["episodio_clinico"] = infer_episodio_clinico(ak, grezzo or row.get("testo_grezzo") or "")
        row["confidenza_estrazione"] = infer_confidenza_estrazione(
            grezzo, array_key=ak
        )
        out.append(row)
    return out


def _build_facts_with_array_keys(structured: Dict[str, Any]) -> List[Dict[str, Any]]:
    from core.step1_pipeline import _ARRAY_CATEGORIA, dedup, split_fact, generate_fact_id
    from core.step1_pipeline import infer_sottocategoria, normalize_distretto, extract_lato

    facts: List[Dict[str, Any]] = []
    for arr_key, cat in _ARRAY_CATEGORIA.items():
        for phrase in dedup(structured.get(arr_key)):
            for chunk in split_fact(str(phrase)):
                dist = normalize_distretto(chunk)
                lat = extract_lato(dist, chunk)
                sub = infer_sottocategoria(chunk)
                facts.append(
                    {
                        "fact_id": generate_fact_id(cat, sub, dist, lat),
                        "categoria": cat,
                        "sottocategoria": sub,
                        "distretto": dist,
                        "lato": lat,
                        "stato": "risolto" if cat == "anamnesi_remota" else "attivo",
                        "temporalita": "cronico" if cat in ("anamnesi_remota", "farmaco_comorbidita") else "acuto",
                        "_array_key": arr_key,
                        "testo_grezzo": chunk.strip(),
                    }
                )
    return facts


def reconcile_prima_visita_inplace(step1_parsed: Dict[str, Any]) -> Dict[str, Any]:
    """
    Step 2 — Reconciliation: baseline storica vs episodio attuale (reason for visit).
    """
    if not isinstance(step1_parsed, dict):
        return {}
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    facts = step1_parsed.get("clinical_facts")
    if not isinstance(facts, list) or not facts:
        facts = _build_facts_with_array_keys(estr)
        step1_parsed["clinical_facts"] = facts

    facts = enrich_clinical_facts_prima_visita(facts, estr)
    step1_parsed["clinical_facts"] = facts

    baseline_ids: List[str] = []
    acute_ids: List[str] = []
    unknown_ids: List[str] = []

    for f in facts:
        fid = str(f.get("fact_id") or "").strip()
        if not fid:
            continue
        ep = str(f.get("episodio_clinico") or EPISODIO_UNKNOWN).strip().lower()
        if ep == EPISODIO_BASELINE:
            baseline_ids.append(fid)
        elif ep == EPISODIO_ACUTE:
            acute_ids.append(fid)
        else:
            unknown_ids.append(fid)

    baseline_lines: Dict[str, List[str]] = {k: [] for k in _BASELINE_ARRAY_KEYS}
    acute_lines: Dict[str, List[str]] = {k: [] for k in _ACUTE_ARRAY_KEYS}

    for f in facts:
        ak = str(f.get("_array_key") or "").strip()
        if not ak:
            cat = str(f.get("categoria") or "")
            rev = {
                "sintomo": "sintomi_attuali",
                "storia_recente": "storia_recente_problema_attuale",
                "anamnesi_remota": "anamnesi_patologica_remota",
                "farmaco_comorbidita": "farmaci_comorbidita_fattori_rischio",
                "esame": "esami_referti_citati",
                "reperto": "reperti_obiettivi_terapista",
                "piano": "piano_esplicito",
            }
            ak = rev.get(cat, "")
        txt = str(f.get("testo_grezzo") or "").strip()
        if not txt or not ak:
            continue
        ep = str(f.get("episodio_clinico") or EPISODIO_UNKNOWN)
        if ep == EPISODIO_BASELINE and ak in baseline_lines:
            baseline_lines[ak].append(txt)
        elif ep == EPISODIO_ACUTE and ak in acute_lines:
            acute_lines[ak].append(txt)

    step1_parsed["prima_visita_reconciliation"] = {
        "version": "prima_visita.v1",
        "baseline_storica": baseline_lines,
        "episodio_attuale": acute_lines,
        "fact_ids_baseline": baseline_ids,
        "fact_ids_acute": acute_ids,
        "fact_ids_unknown": unknown_ids,
    }
    return step1_parsed["prima_visita_reconciliation"]


def _merge_objective_interpretazioni_in_assessment(
    objective: Dict[str, Any],
    assessment: Dict[str, Any],
) -> None:
    """Sposta interpretazioni O temporanee in ipotesi A (senza duplicare osservazioni_specifiche)."""
    if not isinstance(objective, dict) or not isinstance(assessment, dict):
        return
    raw = objective.pop("_interpretazioni_prima_visita", None)
    if not raw:
        return
    ip = assessment.get("ipotesi_diagnostiche") or []
    if not isinstance(ip, list):
        ip = [str(ip)] if ip else []
    seen = {re.sub(r"\s+", " ", str(x).lower().strip())[:120] for x in ip if x}
    for ln in raw:
        s = str(ln or "").strip()
        if not s:
            continue
        k = re.sub(r"\s+", " ", s.lower().strip())[:120]
        if k in seen:
            continue
        seen.add(k)
        if not s.lower().startswith("[ipotesi"):
            s = f"[Ipotesi di lavoro — confidenza bassa] {s}"
        ip.append(s)
    assessment["ipotesi_diagnostiche"] = ip[:8]
    assessment["osservazioni_specifiche"] = []


def split_reperti_osservato_interpretazione(
    lines: List[str],
) -> Tuple[List[str], List[str]]:
    """Step 3 — O: osservato vs interpretazione clinica (non diagnosi)."""
    osservati: List[str] = []
    interpretazioni: List[str] = []
    for ln in lines or []:
        s = str(ln or "").strip()
        if not s:
            continue
        if _RE_INTERPRETAZIONE_REPERTO.search(s):
            interpretazioni.append(f"[Interpretazione da confermare] {s}")
        else:
            osservati.append(s)
    return osservati, interpretazioni


def build_assessment_prima_visita(step1_parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Step 5 — Assessment probabilistico, aperto, con confidenza."""
    cmr = step1_parsed.get("clinical_medical_reasoning") if isinstance(step1_parsed, dict) else {}
    if not isinstance(cmr, dict):
        cmr = {}

    ipotesi_raw = cmr.get("ipotesi_o_filoni_da_verificare") or []
    filoni: List[str] = []
    for x in ipotesi_raw if isinstance(ipotesi_raw, list) else []:
        t = str(x).strip()
        if t:
            filoni.append(t)

    ipotesi_diagnostiche: List[str] = []
    for filo in filoni[:3]:
        conf = CONFIDENZA_MEDIA
        if re.search(r"(?i)\b(possibil|sospett|da\s+confermare|ipotizz)\b", filo):
            conf = CONFIDENZA_BASSA
        ipotesi_diagnostiche.append(
            f"[Ipotesi di lavoro — confidenza {conf}] {filo}"
        )

    try:
        from core.soap_fedele_colloquio import dedupe_assessment_ipotesi

        ipotesi_diagnostiche = dedupe_assessment_ipotesi(ipotesi_diagnostiche)[:3]
    except Exception:
        ipotesi_diagnostiche = ipotesi_diagnostiche[:3]

    osservazioni_generiche: List[str] = []
    rapp = str(cmr.get("rappresentazione_del_problema") or "").strip()
    if rapp:
        short = rapp.strip()
        if len(short) > 180:
            short = short[:180].rstrip() + "…"
        osservazioni_generiche.append(
            f"[Quadro iniziale — da confermare] {short}"
        )

    # A-02 / prima seduta: i sintomi sono in S; non creare filoni da sintomi_attuali
    # (evita categorizzazione «persistenti» via harmonize_assessment_evolution).
    problemi: List[Dict[str, Any]] = []

    return {
        "vah": 5,
        "vas_medio": 5,
        "priorita_clinica": "media",
        "problemi_clinici": problemi,
        "categorizzazione_sintomi": {
            "risolti": [],
            # A-02: in prima visita i sintomi sono già in S — non duplicare in Assessment
            "persistenti": [],
            "nuovi": [],
        },
        "ipotesi_diagnostiche": ipotesi_diagnostiche,
        "osservazioni_specifiche": [],
        "osservazioni_generiche": osservazioni_generiche,
        "trend_evolutivo": "Prima visita — percorso clinico da avviare",
        "livello_certezza_globale": "basso",
    }


def build_plan_prima_visita(step1_parsed: Dict[str, Any]) -> Dict[str, Any]:
    """Step 5 — Plan con monitoraggio, rivalutazione, conferme al follow-up."""
    estr = step1_parsed.get("estratto_strutturato") if isinstance(step1_parsed, dict) else {}
    if not isinstance(estr, dict):
        estr = {}
    piano = [str(x).strip() for x in (estr.get("piano_esplicito") or []) if str(x).strip()]
    cmr = step1_parsed.get("clinical_medical_reasoning") or {}
    incertezze = []
    if isinstance(cmr, dict):
        incertezze = [
            str(x).strip()
            for x in (cmr.get("incertezze_e_dati_da_verificare") or [])
            if str(x).strip()
        ]

    monitorare: List[str] = []
    rivalutare: List[str] = []
    confermare: List[str] = []

    for u in incertezze[:8]:
        confermare.append(f"Al follow-up: confermare — {u}")
    monitorare.append(
        "Monitorare evoluzione sintomi motivo di consulto e tolleranza alle attività quotidiane."
    )
    monitorare.append(
        "Monitorare risposta a trattamento/ esercizi concordati in seduta."
    )
    rivalutare.append(
        "Rivalutare in seduta successiva: mobilità distretti limitati e sintomi notturni."
    )
    if any(re.search(r"(?i)\batm|mastic|odontoi|trigemin", p) for p in piano + incertezze):
        confermare.append(
            "Valutazione odontoiatrica/ATM se persistono sintomi masticatori (da confermare)."
        )
    if any(re.search(r"(?i)\bpsa|cardio|ipertension", p) for p in (estr.get("farmaci_comorbidita_fattori_rischio") or [])):
        monitorare.append(
            "Continuare monitoraggio comorbidità e parametri già in carico al medico curante."
        )

    raccomandazioni = cap_piano_righe_from_module(piano)

    def _pulisci_voce_monitor(s: str) -> str:
        t = (s or "").strip().rstrip(".")
        t = re.sub(r"(?i)^monitorare\s*:\s*", "", t).strip()
        t = re.sub(r"(?i)^monitorare\s+", "", t).strip()
        t = re.sub(r"(?i)^rivalutare\s*:\s*", "", t).strip()
        t = re.sub(r"(?i)^rivalutare\s+", "", t).strip()
        if t and t[0].islower():
            t = t[0].upper() + t[1:]
        return t

    mon_clean = [_pulisci_voce_monitor(x) for x in monitorare[:3] if _pulisci_voce_monitor(x)]
    riv_clean = [_pulisci_voce_monitor(x) for x in rivalutare[:2] if _pulisci_voce_monitor(x)]
    conf_clean = [x.strip() for x in confermare[:4] if str(x).strip()]

    mon_parts: List[str] = []
    if mon_clean:
        mon_parts.append("Monitorare: " + "; ".join(mon_clean) + ".")
    if riv_clean:
        mon_parts.append("Rivalutare: " + "; ".join(riv_clean) + ".")
    if conf_clean:
        mon_parts.append("Confermare al follow-up: " + "; ".join(conf_clean) + ".")
    monitoraggio_txt = "\n".join(mon_parts)
    monitor_struct = mon_parts + conf_clean

    return {
        "raccomandazioni_immediate": raccomandazioni,
        "esami_consigliati": [],
        "esami_stratificati": [],
        "monitoraggio": monitoraggio_txt,
        "monitoraggio_followup": monitor_struct,
        "terapie_prescritte": [],
        "numero_sedute": 0,
        "suggerimenti_terapeutici": [],
        "piano_evolutivo": {
            "monitorare": monitorare,
            "rivalutare": rivalutare,
            "confermare_follow_up": confermare,
        },
    }


def apply_objective_prima_visita(objective: Dict[str, Any], step1_parsed: Dict[str, Any]) -> None:
    """Step 3 — separa osservazioni da interpretazioni; DS/trigger = osservazioni."""
    if not isinstance(objective, dict):
        return
    estr = step1_parsed.get("estratto_strutturato") if isinstance(step1_parsed, dict) else {}
    reperti = []
    if isinstance(estr, dict):
        reperti = [str(x).strip() for x in (estr.get("reperti_obiettivi_terapista") or []) if str(x).strip()]
    osservati, interpretazioni = split_reperti_osservato_interpretazione(reperti)
    objective["osservazioni_esame"] = osservati
    # Interpretazioni solo in Assessment (ipotesi/CMR), non in O duplicato per PDF.
    if interpretazioni:
        objective["_interpretazioni_prima_visita"] = interpretazioni[:6]
    objective.pop("osservazioni_interpretazione", None)
    objective.pop("osservazioni_specifiche", None)
    objective["segni_clinici"] = ""
    objective["nota_disfunzioni_somatiche"] = (
        "Le disfunzioni somatiche rilevate (PTF/TART) descrivono alterazioni tissutali "
        "in seduta, non costituiscono diagnosi nosologiche."
    )
    objective["nota_trigger_point"] = (
        "I trigger point sono reperti di dolorabilità/tensione locale, non entità patologiche autonome."
    )


def _is_storia_ipotesi_line(text: str) -> bool:
    try:
        from core.soap_fedele_colloquio import is_storia_ipotesi_terapista_line

        return is_storia_ipotesi_terapista_line(text)
    except Exception:
        return False


def apply_subjective_prima_visita(subjective: Dict[str, Any], step1_parsed: Dict[str, Any]) -> None:
    """S più vicino al paziente: motivo da sintomi grezzi, anamnesi separata."""
    rec = step1_parsed.get("prima_visita_reconciliation") if isinstance(step1_parsed, dict) else {}
    if not isinstance(rec, dict):
        return
    acute = rec.get("episodio_attuale") or {}
    baseline = rec.get("baseline_storica") or {}
    if not isinstance(acute, dict):
        acute = {}
    if not isinstance(baseline, dict):
        baseline = {}

    motivo_lines: List[str] = []
    for key in ("sintomi_attuali", "sintomi_invariati_rispetto_baseline"):
        motivo_lines.extend(acute.get(key) or [])

    storia_parts: List[str] = []
    if baseline.get("anamnesi_patologica_remota"):
        try:
            from core.soap_compila_da_step1 import scrub_privacy_clinical_text

            remota = [
                scrub_privacy_clinical_text(str(x))
                for x in baseline["anamnesi_patologica_remota"][:20]
                if scrub_privacy_clinical_text(str(x))
            ]
        except Exception:
            remota = baseline["anamnesi_patologica_remota"][:20]
        storia_parts.append(
            "Anamnesi patologica remota (baseline):\n"
            + "\n".join(f"- {x}" for x in remota)
        )
    if baseline.get("farmaci_comorbidita_fattori_rischio"):
        storia_parts.append(
            "Comorbidità e terapia cronica:\n"
            + "\n".join(f"- {x}" for x in baseline["farmaci_comorbidita_fattori_rischio"][:12])
        )
    motivo_blob = re.sub(
        r"\s+",
        " ",
        " ".join(str(x) for x in motivo_lines if str(x).strip()).lower(),
    )

    def _iter_line_ok(line: str) -> bool:
        s = str(line or "").strip()
        if not s or _is_storia_ipotesi_line(s):
            return False
        if re.search(r"(?i)\bmotivo\s+di\s+consulto\s+primario\b", s):
            return False
        core = re.sub(
            r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*", "", s
        ).strip().lower()
        if core and len(core) > 12 and motivo_blob and core[:60] in motivo_blob:
            return False
        return True

    iter_lines: List[str] = []
    if acute.get("storia_recente_problema_attuale"):
        iter_lines = [
            x
            for x in acute["storia_recente_problema_attuale"][:18]
            if _iter_line_ok(x)
        ]
        try:
            from core.anamnesi_master_core import _sembra_trascrizione_asr_o_dialogo

            iter_lines = [
                x for x in iter_lines if not _sembra_trascrizione_asr_o_dialogo(str(x))
            ]
        except Exception:
            pass
    # Arricchisce iter da estratto già sanitizzato (senza toccare pipeline Step 1).
    if len(iter_lines) < 8 and isinstance(step1_parsed.get("estratto_strutturato"), dict):
        seen_i = {re.sub(r"\s+", " ", str(x).lower().strip())[:100] for x in iter_lines}
        for raw in step1_parsed["estratto_strutturato"].get("storia_recente_problema_attuale") or []:
            line = str(raw or "").strip()
            if not line or not _iter_line_ok(line):
                continue
            try:
                from core.anamnesi_master_core import _sembra_trascrizione_asr_o_dialogo

                if _sembra_trascrizione_asr_o_dialogo(line):
                    continue
            except Exception:
                if len(re.findall(r"(?i)specialist[ao]", line)) >= 3:
                    continue
            k = re.sub(r"\s+", " ", line.lower().strip())[:100]
            if k in seen_i:
                continue
            seen_i.add(k)
            iter_lines.append(line)
            if len(iter_lines) >= 18:
                break
    if iter_lines:
        try:
            from core.soap_compila_da_step1 import scrub_privacy_clinical_text

            iter_lines = [
                scrub_privacy_clinical_text(str(x))
                for x in iter_lines
                if scrub_privacy_clinical_text(str(x))
            ]
        except Exception:
            pass
        storia_parts.append(
            "Iter del problema attuale:\n" + "\n".join(f"- {x}" for x in iter_lines)
        )
    if baseline.get("esami_referti_citati"):
        try:
            from core.step1_storia_filter import dedupe_esami_contro_storia

            esami_show = dedupe_esami_contro_storia(
                baseline["esami_referti_citati"][:12],
                iter_lines,
            )
        except Exception:
            esami_show = baseline["esami_referti_citati"][:12]
        if esami_show:
            storia_parts.append(
                "Esami/referti in anamnesi:\n"
                + "\n".join(f"- {x}" for x in esami_show)
            )

    if motivo_lines:
        try:
            from core.soap_fedele_colloquio import format_motivo_descrizione

            subjective["descrizione_sintomi"] = format_motivo_descrizione(motivo_lines)
        except Exception:
            subjective["descrizione_sintomi"] = ". ".join(motivo_lines[:8])
    if storia_parts:
        subjective["storia_clinica"] = "\n\n".join(storia_parts)


def _prefer_compila_subjective(
    step1_parsed: Dict[str, Any], subjective: Dict[str, Any]
) -> bool:
    try:
        from core.config import Config

        if not getattr(Config, "PRIMA_VISITA_USE_COMPILA_SUBJECTIVE", True):
            return False
    except Exception:
        pass
    if step1_parsed.get("_bridge_version"):
        return True
    if not (
        str(subjective.get("storia_clinica") or "").strip()
        or str(subjective.get("descrizione_sintomi") or "").strip()
    ):
        return False
    try:
        from core.step1_bridge_copia import estratto_strutturato_usabile

        return estratto_strutturato_usabile(step1_parsed)
    except Exception:
        return True


def _refresh_subjective_motivo_from_estratto(
    subjective: Dict[str, Any], step1_parsed: Dict[str, Any]
) -> None:
    """Aggiorna motivo da narrativa Step 1 (preferita); estratto solo se narrativa assente."""
    try:
        from core.soap_step1_invariants import (
            motivo_sintomi_from_step1_parsed,
            scrub_descrizione_sintomi_field,
        )

        cleaned = motivo_sintomi_from_step1_parsed(step1_parsed)
        if cleaned:
            subjective["descrizione_sintomi"] = cleaned
            estr = step1_parsed.get("estratto_strutturato")
            if isinstance(estr, dict):
                farm = [
                    str(x).strip()
                    for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
                    if str(x).strip()
                ]
                if farm and not str(subjective.get("medicazioni_attuali") or "").strip():
                    from core.soap_step1_invariants import scrub_medicazioni_field

                    subjective["medicazioni_attuali"] = scrub_medicazioni_field(
                        "; ".join(farm[:6])
                    )
            return
    except Exception:
        pass

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return
    try:
        from core.step1_longitudinale import (
            format_motivo_descrizione,
            is_seduta_evolutiva,
            motivo_sintomi_da_estratto,
        )

        if not is_seduta_evolutiva(step1_parsed):
            ml = motivo_sintomi_da_estratto(estr, evolutiva=False)
            if ml:
                from core.soap_step1_invariants import scrub_descrizione_sintomi_field

                subjective["descrizione_sintomi"] = scrub_descrizione_sintomi_field(
                    format_motivo_descrizione(ml), step1_parsed
                )
            elif str(subjective.get("descrizione_sintomi") or "").strip():
                from core.soap_step1_invariants import scrub_descrizione_sintomi_field

                subjective["descrizione_sintomi"] = scrub_descrizione_sintomi_field(
                    subjective.get("descrizione_sintomi") or "", step1_parsed
                )
        farm = [
            str(x).strip()
            for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
            if str(x).strip()
        ]
        if farm and not str(subjective.get("medicazioni_attuali") or "").strip():
            from core.soap_step1_invariants import scrub_medicazioni_field

            subjective["medicazioni_attuali"] = scrub_medicazioni_field(
                "; ".join(farm[:6])
            )
    except Exception:
        pass


def apply_prima_visita_soap_compose(
    soap: Dict[str, Any],
    step1_parsed: Dict[str, Any],
) -> Dict[str, Any]:
    """Step 5 — applica S/O/A/P prima visita su bozza SOAP."""
    if not isinstance(soap, dict) or not isinstance(step1_parsed, dict):
        return soap or {}
    out = dict(soap)
    sub_compila = dict(out.get("subjective") or {})
    if _prefer_compila_subjective(step1_parsed, sub_compila):
        out["subjective"] = sub_compila
        _refresh_subjective_motivo_from_estratto(out["subjective"], step1_parsed)
    else:
        apply_subjective_prima_visita(out.setdefault("subjective", {}), step1_parsed)
    apply_objective_prima_visita(out.setdefault("objective", {}), step1_parsed)
    # Bozza A (solo CMR/ipotesi); problemi e categorizzazione da codici in apply_assessment_da_codici
    out["assessment"] = build_assessment_prima_visita(step1_parsed)
    out["_assessment_pending_codici"] = True
    _merge_objective_interpretazioni_in_assessment(
        out.setdefault("objective", {}),
        out["assessment"],
    )
    plan_pv = build_plan_prima_visita(step1_parsed)
    prev_plan = out.get("plan") if isinstance(out.get("plan"), dict) else {}
    if isinstance(prev_plan, dict):
        for k, v in plan_pv.items():
            if v not in (None, "", []):
                prev_plan[k] = v
        out["plan"] = prev_plan
    else:
        out["plan"] = plan_pv
    out["_prima_visita_compose"] = True
    try:
        from core.soap_fedele_colloquio import polish_soap_fedele_colloquio

        out = polish_soap_fedele_colloquio(out, step1_parsed=step1_parsed)
        out["_prima_visita_compose"] = True
    except Exception:
        pass
    return out


def filter_codici_prima_visita(
    codici: List[Dict[str, Any]],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    max_codici: int = _MAX_CODICI_PRIMA_VISITA,
) -> List[Dict[str, Any]]:
    """Step 4 — pochi codici, solo con evidenza sufficiente."""
    if not isinstance(codici, list):
        return []
    scored: List[Tuple[int, Dict[str, Any]]] = []
    for c in codici:
        if not isinstance(c, dict):
            continue
        score = 0
        code = str(c.get("codice") or c.get("codice_icd") or "").strip()
        motiv = str(c.get("motivazione") or "").strip()
        vas = c.get("vas_condizione")
        if code and not code.upper().startswith("N/D"):
            score += 3
        if len(motiv) >= 24:
            score += 2
        if vas is not None and str(vas).strip() not in ("", "N/D", "n/d"):
            try:
                float(vas)
                score += 1
            except (TypeError, ValueError):
                pass
        tipo = str(c.get("tipo") or "").strip().lower()
        if tipo == "pregresso":
            score += 1
        if re.search(r"(?i)\b(sospett|possibil|ipotizz|da\s+confermare)\b", motiv):
            score -= 2
        if score >= 2:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:max_codici]]


def apply_prima_visita_pipeline_inplace(step1_parsed: Dict[str, Any]) -> List[str]:
    """Entry point post–Step 1 sanitize."""
    warnings: List[str] = []
    if not prima_visita_pipeline_enabled() or not is_prima_visita_step1(step1_parsed):
        return warnings
    try:
        reconcile_prima_visita_inplace(step1_parsed)
        warnings.append("prima_visita: reconciliation baseline/episodio applicata.")
    except Exception as e:
        warnings.append(f"prima_visita: reconciliation fallita ({e}).")
    return warnings


def prima_visita_step1_prompt_block() -> str:
    """Blocco Step 1 — estrazione grezza, meno inferenze (solo primo colloquio)."""
    return """
**PRIMA VISITA — ESTRAZIONE FATTI (prioritario su interpretazione):**
- Estrai **fatti grezzi** vicini al linguaggio del paziente; **vietate** inferenze implicite (pattern causali, «dovuto a», «secondario a») se non dette esplicitamente.
- `sintomi_attuali`: solo ciò che il paziente **riferisce** oggi; non chiudere il quadro con etichette diagnostiche.
- `reperti_obiettivi_terapista`: solo ciò che il clinico **osserva/misura** in seduta; separa da ipotesi (le ipotesi vanno in CMR, non in O).
- `clinical_medical_reasoning.ipotesi_o_filoni_da_verificare`: **filoni probabilistici** («da confermare», «possibile»), **non** diagnosi definitive inventate.
- `clinical_medical_reasoning.incertezze_e_dati_da_verificare`: elenca cosa manca per confermare il quadro (follow-up).
- Baseline vs episodio: remoto/traumi/protesi/cronici stabili → anamnesi/farmaci; motivo e iter attuale → sintomi/storia recente.
""".strip()


def prima_visita_step2_prompt_block() -> str:
    """Blocco da appendere al prompt Gemini (analisi intelligente / primo colloquio)."""
    return """
**PRIMA VISITA — REGOLE COMPILAZIONE SOAP (prioritarie):**
1. **SUBJECTIVE:** linguaggio vicino al paziente; vietate inferenze causali e diagnosi nel motivo.
2. **OBJECTIVE:** solo osservazioni; interpretazioni in `osservazioni_specifiche` con formulazione «da confermare».
3. **Disfunzioni somatiche (PTF/TART):** alterazioni tissutali in seduta, NON diagnosi. Trigger point = reperti locali, NON patologie.
4. **ASSESSMENT:** probabilistico e aperto; ipotesi con livello di confidenza; includere alternative/differenziale; NON chiudere il quadro diagnostico.
5. **PLAN:** oltre al dettato del terapista, indicare cosa **monitorare**, **rivalutare** e **confermare al follow-up**.
6. **CODICI (prima visita):** massimo 8 voci; NON codificare senza evidenza esplicita; in dubbio omettere o marcare come da confermare.
""".strip()
