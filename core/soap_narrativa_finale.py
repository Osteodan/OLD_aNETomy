# -*- coding: utf-8 -*-
"""
Finalizzazione narrativa trasversale SOAP (S/O/A/P).

Regole generali (NARR-SOAP) — applicabili a ogni box, salvo lock operatore su S sintomi:

  NARR-01  **Registro referto**: terza persona clinica; niente dialogo verbatim né meta
           «il terapista osserva/nota che…».
  NARR-02  **Depurazione ASR/junk**: frammenti, filler, leak di titoli sezione (S-/P-/Anamnesi:).
  NARR-03  **Ortografia clinica**: apostrofi, refusi frequenti, termini anatomici canonici.
  NARR-04  **Punteggiatura**: spazi doppi, spazi prima di virgola/punto, maiuscole iniziali frase.
  NARR-05  **Forma per box**:
           - ``descrizione_sintomi`` → prosa continua levigata (non bullet);
           - ``storia_clinica`` → blocchi strutturati (baseline/comorbidità/esami), bullet ammessi;
           - ``objective`` / liste → voci distretto:reperto o frasi brevi depurate;
           - ``assessment`` → giudizio clinico, no ripetizione integrale di S;
           - ``plan`` → indicazioni concise (monitoraggio, terapie, follow-up).
  NARR-06  **Rispetto operatore**: non riscrivere ``descrizione_sintomi`` se
           ``sintomi_riferiti_operatore`` è True.
  NARR-07  **Idempotenza**: sicuro rilanciare su SOAP già normalizzata.

Entry point unico: ``finalizza_narrazione_soap`` (pipeline analisi, persistenza, PDF).
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Dict, List, Optional

_MODALITA_PROSA = "prosa"
_MODALITA_BULLET = "bullet"
_MODALITA_PIANO = "piano"
_MODALITA_CLINICO = "clinico"


def pulisci_testo_narrativo(
    text: str,
    *,
    modalita: str = _MODALITA_PROSA,
) -> str:
    """Passo generico di pulizia testuale (NARR-01…04)."""
    t = str(text or "").replace("\r\n", "\n").strip()
    if not t:
        return ""
    try:
        from core.soap_step1_invariants import strip_soap_section_prefix_leak

        t = strip_soap_section_prefix_leak(t)
    except Exception:
        pass
    try:
        from core.soap_prosa_referto import pulisci_prosa_referto, pulisci_voce_piano

        if modalita == _MODALITA_PIANO:
            t = pulisci_voce_piano(t)
        else:
            t = pulisci_prosa_referto(t)
    except Exception:
        pass
    if modalita == _MODALITA_PROSA:
        try:
            from core.clinical_narrative_flow import normalizza_chiarezza_motivo

            t = normalizza_chiarezza_motivo(t) or t
        except Exception:
            pass
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        t = normalize_clinical_italian_orthography(t)
    except Exception:
        pass
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _pulisci_blocco_strutturato(text: str) -> str:
    """Bullet e titoli-sezione (storia clinica, esami in anamnesi)."""
    if not (text or "").strip():
        return ""
    lines_out: List[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            if lines_out and lines_out[-1] != "":
                lines_out.append("")
            continue
        m = re.match(r"^(\s*[-*•]\s*)(.+)$", line)
        if m:
            body = pulisci_testo_narrativo(m.group(2).strip(), modalita=_MODALITA_CLINICO)
            if body:
                lines_out.append(f"- {body.lstrip('-•* ').strip()}")
            continue
        if re.match(
            r"(?i)^(?:###\s*)?(?:anamnesi|comorbidit|esami|motivazioni|evoluzione)\b",
            line.strip(),
        ):
            lines_out.append(line.strip())
            continue
        cleaned = pulisci_testo_narrativo(line.strip(), modalita=_MODALITA_CLINICO)
        if cleaned:
            lines_out.append(cleaned)
    return "\n".join(lines_out).strip()


def _pulisci_lista_voci(items: Any, *, modalita: str = _MODALITA_CLINICO) -> Any:
    if isinstance(items, list):
        out: List[str] = []
        for x in items:
            if not isinstance(x, str):
                continue
            c = pulisci_testo_narrativo(x, modalita=modalita)
            if c:
                out.append(c)
        return out
    if isinstance(items, str):
        return pulisci_testo_narrativo(items, modalita=modalita)
    return items


def _finalizza_subjective(
    sub: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]],
) -> None:
    try:
        from core.soap_step1_invariants import (
            scrub_descrizione_sintomi_operatore,
            subjective_sintomi_editato_operatore,
        )
    except Exception:
        subjective_sintomi_editato_operatore = lambda _s: False  # type: ignore
        scrub_descrizione_sintomi_operatore = lambda t: t  # type: ignore

    operator_lock = subjective_sintomi_editato_operatore(sub)

    sc = sub.get("storia_clinica")
    if isinstance(sc, str) and sc.strip():
        try:
            from core.copia_anamnesi_normalize import normalize_storia_clinica_soap

            sc = normalize_storia_clinica_soap(sc)
        except Exception:
            sc = _pulisci_blocco_strutturato(sc)
        else:
            sc = _pulisci_blocco_strutturato(sc)
        sub["storia_clinica"] = sc

    ds = str(sub.get("descrizione_sintomi") or "").strip()
    if ds:
        try:
            from core.soap_pipeline_b.guards import skip_s_postwriters

            skip_s = skip_s_postwriters()
        except Exception:
            skip_s = False
        if skip_s:
            try:
                from core.soap_step1_invariants import strip_soap_section_prefix_leak

                sub["descrizione_sintomi"] = strip_soap_section_prefix_leak(ds)
            except Exception:
                sub["descrizione_sintomi"] = ds
        elif operator_lock:
            sub["descrizione_sintomi"] = scrub_descrizione_sintomi_operatore(ds)
        else:
            try:
                from core.clinical_narrative_flow import finalizza_prosa_descrizione_sintomi

                sub["descrizione_sintomi"] = finalizza_prosa_descrizione_sintomi(
                    ds,
                    step1_parsed=step1_parsed,
                    allow_ricompila_da_step1=False,
                )
            except Exception:
                sub["descrizione_sintomi"] = pulisci_testo_narrativo(ds, modalita=_MODALITA_PROSA)
            ds_out = str(sub.get("descrizione_sintomi") or "").strip()
            if ds_out:
                try:
                    from core.soap_step1_invariants import strip_soap_section_prefix_leak

                    sub["descrizione_sintomi"] = strip_soap_section_prefix_leak(ds_out)
                except Exception:
                    pass

    for key in ("fattori_aggravanti", "fattori_allevianti"):
        val = sub.get(key)
        if val is not None:
            sub[key] = _pulisci_lista_voci(val, modalita=_MODALITA_CLINICO)

    med = sub.get("medicazioni_attuali")
    if isinstance(med, str) and med.strip():
        sub["medicazioni_attuali"] = pulisci_testo_narrativo(med, modalita=_MODALITA_CLINICO)
    elif isinstance(med, list):
        sub["medicazioni_attuali"] = _pulisci_lista_voci(med, modalita=_MODALITA_CLINICO)


def _finalizza_objective(obj: Dict[str, Any]) -> None:
    for key in ("segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
        if key in obj:
            obj[key] = _pulisci_lista_voci(obj.get(key), modalita=_MODALITA_CLINICO)
    oxe = obj.get("osservazioni_esame")
    if isinstance(oxe, list):
        obj["osservazioni_esame"] = _pulisci_lista_voci(oxe, modalita=_MODALITA_CLINICO)
    elif isinstance(oxe, str) and oxe.strip():
        obj["osservazioni_esame"] = pulisci_testo_narrativo(oxe, modalita=_MODALITA_CLINICO)


def _finalizza_assessment(ass: Dict[str, Any]) -> None:
    try:
        from core.copia_anamnesi_normalize import _clean_valutazione_body
    except Exception:
        _clean_valutazione_body = lambda x: pulisci_testo_narrativo(x, modalita=_MODALITA_CLINICO)  # type: ignore

    for key in ("ipotesi_diagnostiche", "osservazioni_generiche", "osservazioni_specifiche", "trend_evolutivo"):
        raw = ass.get(key)
        if isinstance(raw, list):
            ass[key] = [
                _clean_valutazione_body(pulisci_testo_narrativo(str(x), modalita=_MODALITA_CLINICO))
                for x in raw
                if str(x).strip()
                and _clean_valutazione_body(pulisci_testo_narrativo(str(x), modalita=_MODALITA_CLINICO))
            ]
        elif isinstance(raw, str) and raw.strip():
            ass[key] = _clean_valutazione_body(pulisci_testo_narrativo(raw, modalita=_MODALITA_CLINICO))

    rapp = ass.get("rappresentazione_del_problema")
    if isinstance(rapp, str) and rapp.strip():
        ass["rappresentazione_del_problema"] = _clean_valutazione_body(
            pulisci_testo_narrativo(rapp, modalita=_MODALITA_CLINICO)
        )

    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        for ck in ("risolti", "persistenti", "nuovi"):
            if isinstance(cat.get(ck), list):
                cat[ck] = _pulisci_lista_voci(cat[ck], modalita=_MODALITA_CLINICO)

    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        for p in pc:
            if isinstance(p, dict) and p.get("descrizione"):
                p["descrizione"] = pulisci_testo_narrativo(
                    str(p["descrizione"]), modalita=_MODALITA_CLINICO
                )


def _finalizza_plan(plan: Dict[str, Any], *, trascrizione: str = "") -> None:
    try:
        from core.plan_trattamento import normalizza_plan_trattamento

        merged = normalizza_plan_trattamento(dict(plan))
        if isinstance(merged, dict):
            plan.clear()
            plan.update(merged)
    except Exception:
        pass
    # Auto-compila scheda Prescrizione (catalogo) da interventi / trascrizione espliciti.
    try:
        from core.prescrizione_fisioterapica import applica_prescrizione_a_plan
        from core.solo_valutazione import is_solo_valutazione

        tx = (trascrizione or "").strip() or str(
            plan.get("_trascrizione_riferimento") or ""
        ).strip()
        # Solo Valutazione: forza merge catalogo anche se già presenti voci
        _force = is_solo_valutazione(plan)
        applica_prescrizione_a_plan(
            plan, trascrizione=tx, solo_se_vuoto=not _force
        )
    except Exception:
        pass
    for pk in (
        "raccomandazioni_immediate",
        "suggerimenti_terapeutici",
        "monitoraggio",
        "esami_consigliati",
    ):
        raw = plan.get(pk)
        if isinstance(raw, list):
            plan[pk] = _pulisci_lista_voci(raw, modalita=_MODALITA_PIANO)
        elif isinstance(raw, str) and raw.strip():
            plan[pk] = pulisci_testo_narrativo(raw, modalita=_MODALITA_PIANO)
    # terapie_prescritte: stringhe legacy o dict {nome, numero_sedute}
    raw_ter = plan.get("terapie_prescritte")
    if isinstance(raw_ter, list):
        cleaned_ter = []
        for item in raw_ter:
            if isinstance(item, dict):
                nome = pulisci_testo_narrativo(
                    str(item.get("nome") or item.get("terapia") or ""),
                    modalita=_MODALITA_PIANO,
                )
                if not nome:
                    continue
                voce = dict(item)
                voce["nome"] = nome
                cleaned_ter.append(voce)
            elif isinstance(item, str) and item.strip():
                c = pulisci_testo_narrativo(item, modalita=_MODALITA_PIANO)
                if c:
                    cleaned_ter.append(c)
        plan["terapie_prescritte"] = cleaned_ter
    elif isinstance(raw_ter, str) and raw_ter.strip():
        plan["terapie_prescritte"] = pulisci_testo_narrativo(
            raw_ter, modalita=_MODALITA_PIANO
        )


def finalizza_narrazione_soap(
    soap: Dict[str, Any],
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    inplace: bool = False,
) -> Dict[str, Any]:
    """
    Applica NARR-SOAP a tutti i box testuali della SOAP.
    Da invocare in coda a ``apply_compiled_soap_invariants`` / persistenza analisi.
    """
    if not isinstance(soap, dict):
        return soap or {}
    out = soap if inplace else deepcopy(soap)

    sub = out.get("subjective")
    if isinstance(sub, dict):
        sub = dict(sub)
        _finalizza_subjective(sub, step1_parsed=step1_parsed)
        out["subjective"] = sub

    obj = out.get("objective")
    if isinstance(obj, dict):
        obj = dict(obj)
        _finalizza_objective(obj)
        out["objective"] = obj

    ass = out.get("assessment")
    if isinstance(ass, dict):
        ass = dict(ass)
        _finalizza_assessment(ass)
        out["assessment"] = ass

    plan = out.get("plan")
    if isinstance(plan, dict):
        plan = dict(plan)
        _tx = ""
        try:
            _tx = str(
                out.get("_trascrizione_riferimento")
                or (step1_parsed or {}).get("_testo_colloquio_grezzo")
                or (step1_parsed or {}).get("trascrizione")
                or plan.get("_trascrizione_riferimento")
                or ""
            )
        except Exception:
            _tx = ""
        _finalizza_plan(plan, trascrizione=_tx)
        # Priorita CF auto-generate: OFF by default (selective rollback).
        # JSON storico resta; applica_* e no-op se flag disabilitato.
        try:
            from core.priorita_clinico_funzionali import (
                applica_priorita_generate,
                priorita_cf_auto_generate_enabled,
            )

            if priorita_cf_auto_generate_enabled():
                applica_priorita_generate(
                    plan,
                    soap=out,
                    grezzo=_tx,
                    preserve_confermate=True,
                    replace_proposte=True,
                )
        except Exception:
            pass
        out["plan"] = plan

    try:
        from core.soap_prosa_referto import applica_prosa_referto_soap

        out = applica_prosa_referto_soap(out, inplace=True)
    except Exception:
        pass

    try:
        from core.soap_subjective_lint import strip_therapist_voice_from_subjective_dict

        out = strip_therapist_voice_from_subjective_dict(out)
    except Exception:
        pass

    return out
