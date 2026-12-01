# -*- coding: utf-8 -*-
"""
Orchestrator SOAP-BUILD v2 — pipeline unica pre-persistenza.

Centralizza l'ordine delle fasi che prima erano sparse in ``analisi.py``,
``gemini_service.py`` e moduli satellite.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from core.soap_build.classify import ColloquioBuildMode, classify_colloquio_build
from core.soap_build.contract import BUILD_PIPELINE_PHASES, SoapBuildReport
from core.soap_build.context import SoapBuildContext, SoapBuildResult
from core.soap_build.enforce import enforce_section_contracts
from core.soap_build.validate import validate_soap_build
from core.soap_build.builders import apply_section_builders

logger = logging.getLogger(__name__)


def _objective_has_clinical_content(soap: Dict[str, Any]) -> bool:
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    if not obj:
        return False
    if str(obj.get("segni_clinici") or "").strip():
        return True
    if str(obj.get("limitazioni_funzionali") or "").strip():
        return True
    oxe = obj.get("osservazioni_esame")
    if isinstance(oxe, list) and any(str(x).strip() for x in oxe):
        return True
    return False


def finalize_soap_for_persist(
    soap: Dict[str, Any],
    codici_icd: Optional[List[Dict[str, Any]]],
    ctx: SoapBuildContext,
    *,
    db: Any = None,
) -> SoapBuildResult:
    """
    Pipeline canonica pre-serializzazione JSON analisi.

    Fasi: classify → enforce → validate → invariants → guards → referto O →
    DS sync → core anamnesi → codici → narrativa.
    """
    if not isinstance(soap, dict):
        return SoapBuildResult(soap={}, codici_icd=list(codici_icd or []))

    mode = classify_colloquio_build(
        transcript=ctx.transcript,
        step1_parsed=ctx.step1_parsed,
        has_previous_analisi=ctx.has_previous_analisi,
        is_primo_colloquio=ctx.is_primo_colloquio,
    )
    report = SoapBuildReport(mode=mode.value, phases_run=[])

    out_soap = dict(soap)
    out_codici = list(codici_icd or [])

    def _phase(name: str) -> None:
        report.phases_run.append(name)

    # --- classify (già fatto) ---
    _phase("classify")

    # --- section builders (fonti per MODE) ---
    _phase("builders")
    out_soap, built = apply_section_builders(out_soap, mode=mode, ctx=ctx)
    report.enforced.extend(built)
    step1_work = ctx.step1_parsed

    # --- enforce ---
    _phase("enforce")
    out_soap, enforced = enforce_section_contracts(
        out_soap, mode=mode, step1_parsed=step1_work or ctx.step1_parsed
    )
    report.enforced.extend(enforced)
    for e in enforced:
        logger.info("SOAP-BUILD [%s] colloquio=%s: %s", mode.value, ctx.colloquio_id, e)

    # --- validate (pre-polish) ---
    _phase("validate")
    report = validate_soap_build(
        out_soap, mode=mode, step1_parsed=ctx.step1_parsed, report=report
    )
    for issue in report.issues:
        log_fn = logger.warning if issue.severity == "warning" else logger.error
        log_fn(
            "SOAP-BUILD QA [%s] %s — %s",
            issue.rule_id,
            issue.section.value if issue.section else "-",
            issue.message,
        )

    # --- invariants ---
    _phase("invariants")
    if ctx.step1_parsed:
        try:
            from core.soap_step1_invariants import apply_compiled_soap_invariants

            out_soap = apply_compiled_soap_invariants(
                out_soap,
                step1_parsed=step1_work or ctx.step1_parsed,
                skip_step1_sync=bool(out_soap.get("_step1_sync_applied")),
            )
        except Exception:
            logger.debug("apply_compiled_soap_invariants skip", exc_info=True)

    # --- section guards ---
    _phase("section_guards")
    try:
        from core.soap_section_guards import normalize_soap_section_boundaries

        out_soap = normalize_soap_section_boundaries(out_soap)
    except Exception:
        pass

    # --- objective referto formatter (solo se O ha contenuto clinico) ---
    _phase("objective_referto")
    if _objective_has_clinical_content(out_soap):
        try:
            from core.osservazioni_esame_referto import pulisci_soap_osservazioni_esame_referto

            out_soap = pulisci_soap_osservazioni_esame_referto(out_soap)
        except Exception:
            pass

    # --- DS sync ---
    _phase("disfunzioni_sync")
    try:
        from core.ds_da_note_esame import load_master_df_default, sync_osservazioni_esame_a_disfunzioni_somatiche

        _dfm = None
        try:
            _dfm = load_master_df_default()
        except Exception:
            pass
        out_soap = sync_osservazioni_esame_a_disfunzioni_somatiche(out_soap, master_df=_dfm)
    except Exception:
        pass

    # --- core anamnesi + codici (richiede db) ---
    if db and ctx.paziente_id:
        _phase("core_anamnesi")
        try:
            from core.anamnesi_master_core import (
                alimenta_master_da_testo_colloquio,
                applica_core_anamnesi_a_subjective,
            )
            from core.config import Config as _CfgM

            if (
                ctx.integra_codici_mancanti
                and getattr(_CfgM, "CORE_ANAMNESI_MASTER_ENABLED", True)
                and ctx.colloquio_id is not None
            ):
                alimenta_master_da_testo_colloquio(db, ctx.paziente_id, ctx.colloquio_id)
            if getattr(_CfgM, "CORE_ANAMNESI_MASTER_ENABLED", True):
                out_soap = applica_core_anamnesi_a_subjective(db, ctx.paziente_id, out_soap)
        except Exception:
            pass

        # --- memoria anamnestica stabile (anamnesi curata dall'operatore) ---
        _phase("memoria_anamnestica")
        try:
            from core.memoria_anamnestica_paziente import (
                aggiorna_memoria_da_soap,
                applica_memoria_stabile_a_soap,
            )

            out_soap = applica_memoria_stabile_a_soap(db, ctx.paziente_id, out_soap)
            aggiorna_memoria_da_soap(db, ctx.paziente_id, out_soap)
        except Exception:
            logger.debug("memoria anamnestica stabile skip", exc_info=True)

        _phase("codici")
        # Anche lista vuota: integra da S/O/DS se richiesto.
        try:
            from core.codici_pipeline import MODE_PERSIST, normalizza_codici_soap_sessione

            out_soap, out_codici = normalizza_codici_soap_sessione(
                out_soap,
                out_codici if isinstance(out_codici, list) else [],
                db=db,
                paziente_id=ctx.paziente_id,
                mode=MODE_PERSIST,
                integra_mancanti=ctx.integra_codici_mancanti,
                preserva_lista_operatore=ctx.preserva_lista_operatore,
            )
        except Exception:
            pass

    # --- narrativa finale ---
    _phase("narrativa")
    try:
        from core.soap_narrativa_finale import finalizza_narrazione_soap

        out_soap = finalizza_narrazione_soap(out_soap)
    except Exception:
        pass

    # --- ancora relative Motivo/storia a data_colloquio (anti orologio fluttuante) ---
    _phase("relative_time_anchor")
    try:
        from core.relative_time_anchor import anchor_soap_subjective_relative_times

        dc = getattr(ctx, "data_colloquio", None)
        if not dc and isinstance(out_soap, dict):
            dc = out_soap.get("_data_colloquio") or out_soap.get("data_colloquio")
        if dc:
            out_soap = anchor_soap_subjective_relative_times(out_soap, dc) or out_soap
    except Exception:
        logger.debug("relative_time_anchor skip", exc_info=True)

    # --- anamnesi operatore: ultimo writer (rete di sicurezza) ---
    # Narrativa/normalize passano da `smista_righe_anamnesi_remota`, che scarta i
    # fatti senza «ancora clinica» da corpus (es. «Appendicectomia nel 2015»):
    # legittimo su testo estratto, sbagliato su voci digitate nel profilo paziente.
    # Qui si ri-asseriscono, append-only, dopo ogni filtro.
    if db and ctx.paziente_id:
        _phase("anamnesi_operatore")
        try:
            from core.memoria_anamnestica_paziente import (
                carica_anamnesi_operatore,
                inietta_anamnesi_operatore_in_soap,
            )

            out_soap = inietta_anamnesi_operatore_in_soap(
                out_soap, carica_anamnesi_operatore(db, ctx.paziente_id)
            )
        except Exception:
            logger.debug("anamnesi operatore profilo skip", exc_info=True)

    # validate post-polish
    report = validate_soap_build(
        out_soap, mode=mode, step1_parsed=ctx.step1_parsed, report=report
    )

    return SoapBuildResult(soap=out_soap, codici_icd=out_codici, report=report)


def apply_soap_build_after_analysis(
    soap: Dict[str, Any],
    codici_icd: Optional[List[Dict[str, Any]]],
    *,
    db: Any = None,
    colloquio_id: Any = None,
    paziente_id: Optional[str] = None,
    transcript: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    clinical_source_json: Optional[Dict[str, Any]] = None,
    has_previous_analisi: bool = False,
    is_primo_colloquio: bool = False,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Entry point post-Gemini: applica SOAP-BUILD v2 se abilitato.
    """
    if not soap_build_v2_enabled() or not isinstance(soap, dict):
        return soap, list(codici_icd or [])
    step1_work = step1_parsed if isinstance(step1_parsed, dict) else None
    try:
        from core.resoconto_clinico import merge_resoconto_override_into_step1

        profilo_payload = None
        if db is not None and colloquio_id is not None:
            try:
                with db.get_connection() as conn:
                    row = conn.cursor().execute(
                        "SELECT profilo_percorso_json FROM colloqui WHERE id = ?",
                        (colloquio_id,),
                    ).fetchone()
                if row:
                    profilo_payload = row[0]
            except Exception:
                profilo_payload = None
        step1_work = merge_resoconto_override_into_step1(
            step1_work, profilo_payload=profilo_payload
        )
    except Exception:
        pass
    ctx = SoapBuildContext(
        colloquio_id=colloquio_id,
        paziente_id=paziente_id,
        transcript=transcript,
        step1_parsed=step1_work,
        has_previous_analisi=has_previous_analisi,
        is_primo_colloquio=is_primo_colloquio,
    )
    if clinical_source_json and ctx.step1_parsed is None:
        try:
            from models.analisi import AnalisiModel

            if db is not None:
                ctx.step1_parsed = AnalisiModel(db)._step1_parsed_da_clinical_source(
                    clinical_source_json, db=db, colloquio_id=colloquio_id
                )
        except Exception:
            pass
    result = finalize_soap_for_persist(soap, codici_icd, ctx, db=db)
    return result.soap, result.codici_icd


def soap_build_v2_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "SOAP_BUILD_V2_ENABLED", True))
    except Exception:
        return True
