# -*- coding: utf-8 -*-
"""Sanitizzazione SOAP per export PDF/referto (L7)."""

from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, Optional, Tuple

from core.step1_copia_bridge import EXPORT_ARTIFACT_PATTERNS

_O_TEXT_KEYS = (
    "segni_clinici",
    "limitazioni_funzionali",
    "osservazioni_esame",
    "note_esame",
)


def objective_quality_locked(soap: Dict[str, Any], obj: Any = None) -> bool:
    """True se O è lock operatore: niente scrub automatico / persist heal.

    Nota: ``_soap_user_edited`` globale (edit S/A/P) NON blocca lo scrub O —
    altrimenti un salvataggio Subjective lascia O sporca per sempre in UI.
    Solo flag specifici sull'Obiettivo.
    """
    if not isinstance(soap, dict):
        return True
    o = obj if isinstance(obj, dict) else soap.get("objective")
    if not isinstance(o, dict):
        return True
    return bool(
        soap.get("_objective_user_edited")
        or o.get("_user_edited")
        or o.get("limitazioni_funzionali_operatore")
        or o.get("segni_clinici_operatore")
        or o.get("osservazioni_esame_operatore")
    )


def _normalize_o_blob_line(line: str) -> str:
    """Normalizza riga O per confronto (trailing '.' / whitespace cosmetici)."""
    s = str(line or "").replace("\r\n", "\n").strip()
    s = s.rstrip().rstrip(".")
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s


def objective_text_blob(obj: Any) -> str:
    """Blob confrontabile dei campi testo O (per detect change / idempotenza)."""
    if not isinstance(obj, dict):
        return ""
    parts: list[str] = []
    for k in _O_TEXT_KEYS:
        v = obj.get(k)
        if isinstance(v, list):
            parts.append(
                "\n".join(_normalize_o_blob_line(x) for x in v if str(x).strip())
            )
        else:
            raw = str(v or "").replace("\r\n", "\n")
            parts.append(
                "\n".join(
                    _normalize_o_blob_line(ln) for ln in raw.split("\n") if ln.strip()
                )
            )
    return "\n".join(parts)


def heal_objective_quality_inplace(
    soap: Dict[str, Any],
    *,
    force: bool = False,
) -> bool:
    """
    Hook «Pulisci O» / apertura: ``allinea_objective_ssot`` → ``canonizza_objective_o`` + ICF.

    **Freeze DS**: ``sync_ds=False`` — pulisce solo il **testo** O; non crea/purge nodi TART.
    Copertura note→DS (``O_NOTE_DS_GAP``) resta sui path sync: consolidate, sync O, export/PDF.
    Contratto corpus: ``core.soap_corpus_gate`` / ``docs/SOAP_CORPUS_GATE.md``.
    Ritorna True se testo O è cambiato.
    Con ``force=True`` ignora i lock operatore O.
    """
    if not isinstance(soap, dict):
        return False
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return False
    if not force and objective_quality_locked(soap, obj):
        return False
    before = objective_text_blob(obj)
    try:
        from core.soap_ssot_objective import (
            allinea_objective_ssot,
            fingerprint_objective_ds,
        )

        before_ds = fingerprint_objective_ds(obj)
        allinea_objective_ssot(
            soap,
            scrub=True,
            sync_ds=False,  # Pulisci O: freeze elenco DS/TART
            sanitize_icf=True,
            preserve_prosa=False,
        )
        obj2 = soap.get("objective") if isinstance(soap.get("objective"), dict) else obj
        # DS non devono mutare su questo path; testo O sì.
        _ = before_ds
        return before != objective_text_blob(obj2)
    except Exception:
        return False


def persist_objective_quality_heal(
    soap: Dict[str, Any],
    *,
    analisi_model: Any = None,
    analisi_id: Any = None,
    force: bool = False,
) -> bool:
    """
    Heal O + salva in ``analisi`` se cambiata.
    Non resetta validazione e non ricalcola A/codici (allineato a sync leggero).
    """
    if not analisi_model or not analisi_id:
        return False
    if not heal_objective_quality_inplace(soap, force=force):
        return False
    try:
        return bool(
            analisi_model.update_analisi(
                analisi_id,
                analisi_soap=soap,
                reset_validazione=False,
                skip_ricalcola_assessment=True,
                skip_allinea_codici_subjective=True,
            )
        )
    except Exception:
        return False


def persist_scrubbed_objective_from_export(
    soap_export: Dict[str, Any],
    *,
    soap_db_baseline: Optional[Dict[str, Any]] = None,
    analisi_model: Any = None,
    analisi_id: Any = None,
) -> bool:
    """
    Dopo sanitize export: se O è cambiata rispetto al DB e non è lock operatore,
    persiste solo ``objective`` (il resto del JSON DB resta intatto).
    """
    if not analisi_model or not analisi_id:
        return False
    if not isinstance(soap_export, dict) or objective_quality_locked(soap_export):
        return False
    obj_new = soap_export.get("objective")
    if not isinstance(obj_new, dict):
        return False
    base = soap_db_baseline if isinstance(soap_db_baseline, dict) else None
    if base is None:
        try:
            row = analisi_model.get_analisi_by_id(analisi_id) or {}
            raw = row.get("analisi_soap") or row.get("soap_analysis")
            if isinstance(raw, str) and raw.strip():
                base = json.loads(raw)
            elif isinstance(raw, dict):
                base = raw
        except Exception:
            base = None
    if not isinstance(base, dict):
        return False
    obj_old = base.get("objective") if isinstance(base.get("objective"), dict) else {}
    if objective_text_blob(obj_old) == objective_text_blob(obj_new):
        return False
    to_save = copy.deepcopy(base)
    to_save["objective"] = copy.deepcopy(obj_new)
    try:
        return bool(
            analisi_model.update_analisi(
                analisi_id,
                analisi_soap=to_save,
                reset_validazione=False,
                skip_ricalcola_assessment=True,
                skip_allinea_codici_subjective=True,
            )
        )
    except Exception:
        return False


def sanitize_soap_for_export(soap: Dict[str, Any]) -> Tuple[Dict[str, Any], int]:
    """Strip note operatore, ###, artefatti template e tag ASR prima dell'export.

    Motori corpus (stesso contratto di ``soap_corpus_gate``):
    1) ``finalizza_s_extract_quality_su_soap`` (S/APR/A-coerenza, lock-aware)
    2) più sotto: ``allinea_objective_ssot`` → ``canonizza_objective_o`` (O)
    """
    s = json.loads(json.dumps(soap))
    issues = 0
    # Gate conformità: rimedi (anamnesi/RF) + eventuale blocco export
    try:
        from core.soap_conformita_gate import assert_conformita_per_export

        codici = s.get("classificazione_icd") or s.get("codici_icd") or []
        s, codici, _rep = assert_conformita_per_export(s, codici, applica_rimedi=True)
        if isinstance(codici, list):
            s["classificazione_icd"] = codici
    except Exception as e:
        # Ri-alza solo il blocco conformità; altri errori non fermano l'export legacy
        from core.soap_conformita_rimedi import ConformitaExportBlocked

        if isinstance(e, ConformitaExportBlocked):
            raise
    # S finalize corpus (APR atomici / anti-stub / coerenza A) — stesso entrypoint rianalisi
    try:
        from core.soap_extract_quality import finalizza_s_extract_quality_su_soap

        _tr_exp = str(s.get("_trascrizione_riferimento") or s.get("_testo_colloquio_grezzo") or "")
        _s1_exp = s.get("_step1_parsed") if isinstance(s.get("_step1_parsed"), dict) else None
        finalizza_s_extract_quality_su_soap(s, transcript=_tr_exp, step1_parsed=_s1_exp)
    except Exception:
        pass
    # Anti-dump ASR/dialogo in S: esplicito pre-PDF (lezione 470: guard non nel path export).
    try:
        from core.soap_extract_quality import scrub_dialogo_asr_da_s_su_soap

        scrub_dialogo_asr_da_s_su_soap(s)
    except Exception:
        pass
    # Con Pipeline B: polish O/A/P/storia (S solo strip tag)
    try:
        from core.soap_pipeline_b.guards import soap_pipeline_b_enabled, skip_s_postwriters
        from core.soap_pipeline_b.polish_referto import polish_soap_after_pipeline_b

        if soap_pipeline_b_enabled() or skip_s_postwriters(s):
            s = polish_soap_after_pipeline_b(s)
    except Exception:
        pass
    sub = s.get("subjective") or {}
    plan = s.get("plan") or {}
    obj = s.get("objective") or {}
    ass = s.get("assessment") or {}

    def clean(t: str) -> str:
        nonlocal issues
        if not t:
            return t
        for p in EXPORT_ARTIFACT_PATTERNS:
            if re.search(p, t, re.I | re.M):
                issues += 1
        t = re.sub(r"(?im)^###\s+", "", t)
        t = re.sub(r"(?is)\*\*Note operatore.*$", "", t)
        t = re.sub(r"(?i)NOTE OPERATORE:.*?(?=\n\n|\Z)", "", t, flags=re.S)
        t = re.sub(
            r"\s*\[\s*(?:paziente|terapista|medico|operatore|clinico)\s*\]\s*",
            " ",
            t,
            flags=re.I,
        )
        # TeX/markdown sporco ($7/8$, TART $T=...$, Severità Tc: $2/3$) → testo piano
        t = re.sub(r"\$(\d+(?:/\d+)?)\$", r"\1", t)
        t = re.sub(r"\$([A-Za-z]=?\d+(?:/\d+)?)\$", r"\1", t)
        t = re.sub(r"\$([^$\n]{0,60})\$", r"\1", t)
        t = re.sub(r"\$+", "", t)
        # Residui tipo «Severità Tc: 2/3» già ok; togli backslash TeX residui
        t = re.sub(r"\\+", "", t)
        return re.sub(r"[ \t]{2,}", " ", t).strip()

    def clean_list(items: Any) -> Any:
        if isinstance(items, list):
            return [clean(str(x)) if isinstance(x, str) else x for x in items]
        if isinstance(items, str):
            return clean(items)
        return items

    sub["storia_clinica"] = clean(str(sub.get("storia_clinica") or ""))
    try:
        from core.soap_extract_quality import (
            filtra_stub_frammenti_storia_clinica,
            scrub_storia_clinica_apr,
        )

        sc0 = str(sub.get("storia_clinica") or "")
        has_bullets = any(
            re.match(r"^[-•*]\s+", ln.strip())
            for ln in sc0.replace("\r\n", "\n").split("\n")
            if ln.strip()
        )
        # Prosa continua Gemini: solo stub; elenco bullet: scrub APR completo.
        if has_bullets:
            sub["storia_clinica"] = scrub_storia_clinica_apr(sc0)
        else:
            sub["storia_clinica"] = filtra_stub_frammenti_storia_clinica(sc0)
    except Exception:
        pass
    # Post-mapping lean cleaner remota/patologica (audit log only).
    try:
        from core.anamnesi_remota_cleaner import clean_anamnesi_remota_on_soap

        clean_anamnesi_remota_on_soap(s, log_audit=True)
    except Exception:
        pass
    ds_raw = clean(str(sub.get("descrizione_sintomi") or ""))
    try:
        from core.s_prosa_lock import soap_v1_locked
        from core.soap_pipeline_ec.guards import skip_legacy_soap_rewriters
        from core.narrazione_evolutiva_seduta import depura_prosa_s_finale

        # Approccio A: export non depura la prosa Gemini (solo clean artefatti + stub sopra).
        if soap_v1_locked(s):
            pass
        elif skip_legacy_soap_rewriters(s):
            ds2 = depura_prosa_s_finale(ds_raw)
            if ds2 and len(ds2) >= 30:
                ds_raw = ds2
    except Exception:
        pass
    sub["descrizione_sintomi"] = ds_raw
    sub["medicazioni_attuali"] = clean(str(sub.get("medicazioni_attuali") or ""))
    s["subjective"] = sub

    if isinstance(obj, dict):
        # Scrub dialogo paziente/ASR (senza formatta/slash-scrub che rompe score 2/3).
        try:
            from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

            oxe = obj.get("osservazioni_esame")
            if oxe:
                obj["osservazioni_esame"] = scrub_righe_esame_dialogo(oxe)
            lim_raw = obj.get("limitazioni_funzionali")
            if lim_raw:
                scrubbed_lim = scrub_righe_esame_dialogo(lim_raw)
                obj["limitazioni_funzionali"] = (
                    "\n".join(scrubbed_lim) if scrubbed_lim else ""
                )
        except Exception:
            pass
        # O non è V1-locked come S: SSOT (scrub + note→DS + ICF) anche su export/re-PDF.
        try:
            from core.soap_ssot_objective import allinea_objective_ssot

            if not objective_quality_locked(s, obj):
                allinea_objective_ssot(
                    s,
                    scrub=True,
                    sync_ds=True,
                    sanitize_icf=True,
                    preserve_prosa=False,
                )
                obj = s.get("objective") if isinstance(s.get("objective"), dict) else obj
        except Exception:
            pass
        obj["osservazioni_esame"] = clean_list(obj.get("osservazioni_esame") or [])
        obj["limitazioni_funzionali"] = clean(str(obj.get("limitazioni_funzionali") or ""))
        # Post-mapping: group Objective limitazioni by distretto into prose
        # (safety net pre-PDF/UI; same spirit as anamnesi_remota_cleaner).
        if not objective_quality_locked(s, obj):
            try:
                from core.limitazioni_prose_normalize import (
                    apply_limitazioni_prose_normalize_on_obj,
                )

                apply_limitazioni_prose_normalize_on_obj(obj)
                obj["limitazioni_funzionali"] = clean(
                    str(obj.get("limitazioni_funzionali") or "")
                )
            except Exception:
                pass
        obj["segni_clinici"] = clean(str(obj.get("segni_clinici") or ""))
        ds = obj.get("disfunzioni_somatiche")
        if isinstance(ds, list):
            cleaned_ds = []
            for d in ds:
                if isinstance(d, dict):
                    dd = dict(d)
                    for k in ("note", "riga_origine", "nodo_specifico", "dettaglio", "severita_tc"):
                        if isinstance(dd.get(k), str):
                            dd[k] = clean(dd[k])
                    cleaned_ds.append(dd)
                elif isinstance(d, str):
                    cleaned_ds.append(clean(d))
                else:
                    cleaned_ds.append(d)
            obj["disfunzioni_somatiche"] = cleaned_ds
        s["objective"] = obj

    if isinstance(ass, dict):
        for k in ("osservazioni_specifiche", "osservazioni_generiche", "ipotesi_diagnostiche"):
            if k in ass:
                ass[k] = clean_list(ass.get(k))
        s["assessment"] = ass

    rec = plan.get("raccomandazioni_immediate") or []
    if isinstance(rec, list):
        plan["raccomandazioni_immediate"] = [
            clean(str(x))
            for x in rec
            if x
            and not re.search(
                r"(?i)note operatore|dell['']?anna|ti spiego|ti mander|buttami",
                str(x),
            )
        ]
    for pk in ("terapie_prescritte", "interventi_in_seduta", "monitoraggio"):
        if isinstance(plan.get(pk), list):
            plan[pk] = [clean(str(x)) for x in plan[pk] if x]
        elif isinstance(plan.get(pk), str):
            plan[pk] = clean(plan[pk])
    s["plan"] = plan
    try:
        from core.plan_interventi_problema import allinea_interventi_in_seduta_a_problemi

        allinea_interventi_in_seduta_a_problemi(
            s,
            trascrizione=str(s.get("_trascrizione_riferimento") or ""),
        )
    except Exception:
        pass
    # Safety net export/PDF: stesso revisore prosa del path motori (sedute già in DB).
    try:
        from core.soap_prosa_reviewer import review_soap_prosa

        review_soap_prosa(s, inplace=True)
    except Exception:
        pass
    return s, issues
