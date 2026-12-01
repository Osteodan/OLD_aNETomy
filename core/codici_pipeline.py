# -*- coding: utf-8 -*-
"""
Pipeline **unica** per normalizzare codici SOAP + allineamento SOAP (P1/P2/P3, DS, dedup).

Usata da:
  - UI Codici & VAS (``mode=display``)
  - salvataggio analisi (``mode=persist``)
  - post-inferenza Gemini (``mode=inferenza`` — senza baseline/cache)
  - script di verifica

``display`` e ``persist`` eseguono gli **stessi** passaggi sui codici, così la pagina
mostra ciò che verrebbe scritto al save (salvo effetti collaterali cache DB al persist).
"""

from __future__ import annotations

import copy
from typing import Any, List, Optional, Tuple

MODE_DISPLAY = "display"
MODE_PERSIST = "persist"
MODE_INFERENZA = "inferenza"


def _as_list(codici: Any) -> List[dict]:
    if not isinstance(codici, list):
        return []
    return [c for c in codici if isinstance(c, dict)]


def _cache_enabled() -> bool:
    try:
        from core.config import Config

        return bool(getattr(Config, "CODICI_CACHE_PAZIENTE_ENABLED", True))
    except Exception:
        return True


def normalizza_codici_soap_sessione(
    soap: Any,
    codici: Any,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    mode: str = MODE_DISPLAY,
    sportiva: bool = False,
    integra_mancanti: bool = True,
    revoca_esclusioni_operatore: bool = False,
    preserva_lista_operatore: bool = False,
) -> Tuple[Any, List[dict]]:
    """
    Normalizza codici (e opzionalmente ``problemi_clinici`` nel SOAP) per UI o persist.

    Parameters
    ----------
    mode:
        - ``display`` / ``persist``: pipeline completa (baseline master + cache se db/id)
        - ``inferenza``: solo DS → regole P1/P2/P3 → dedup (post-Gemini, pre-save)
    integra_mancanti:
        Se False, **non aggiunge** righe da DS, Subjective, Core Anamnesi né cache
        (solo normalizza/allinea ciò che l'operatore ha già in lista). Usare in
        pagina Codici su analisi salvata e al salvataggio manuale post-eliminazione.
    revoca_esclusioni_operatore:
        Se True, rimuove dalla blacklist le voci di nuovo documentate in S/O
        (tipico flusso **Ricalcola da S** dopo eliminazione accidentale). Default False:
        in visualizzazione griglia l'esclusione resta finché l'operatore non ricalcola.
        I lock griglia sulle voci **già confermate** non vengono revocati.
    preserva_lista_operatore:
        Se True (persist dopo Elimina riga / edit griglia), **non** riesegue
        ``deduplica_codici_sessione_completa``: la lista è intenzionale e può
        contenere più voci con lo stesso stem (lombare A/B, omero dx/sx, …).
    sportiva:
        Se True (OSIICS), l'asse nosologico resta OSICS (nessuna normalizzazione
        ICD-specifica). L'ICF è però un asse funzionale sempre attivo: si esegue
        comunque il passo DS→ICF (O/DS con gravità Tc) anche in sportiva, perché
        affianca gli OSICS senza toccarli (aggiunge solo righe `tipo: "ICF"`).
    """
    if sportiva:
        out = _as_list(codici)
        if integra_mancanti and isinstance(soap, dict) and out:
            try:
                from core.codici_da_disfunzioni_somatiche import integra_codici_da_disfunzioni_somatiche

                out = integra_codici_da_disfunzioni_somatiche(out, soap)
            except Exception:
                pass
        return soap, out

    soap_work = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    out = [copy.deepcopy(c) for c in _as_list(codici)]

    # Soft ripopola mid-pipeline (legacy): no-op se ANAMNESIS_LEGACY_WRITERS=0.
    # Vedi core/anamnesis_quarantine.py — non riaccendere pezze APR senza misura shadow.
    if isinstance(soap_work, dict) and out:
        try:
            from core.storia_clinica_da_codici_apr import (
                ripopola_storia_clinica_da_codici_apr,
                storia_clinica_senza_contenuto,
            )

            _sub0 = soap_work.get("subjective")
            _sc0 = (
                (_sub0.get("storia_clinica") if isinstance(_sub0, dict) else "")
                or ""
            )
            if storia_clinica_senza_contenuto(_sc0):
                ripopola_storia_clinica_da_codici_apr(soap_work, out)
        except Exception:
            pass

    if db and paziente_id and revoca_esclusioni_operatore:
        try:
            from core.codici_esclusi_operatore import revoca_esclusioni_con_evidenza_soap

            revoca_esclusioni_con_evidenza_soap(db, paziente_id, soap_work, out)
        except Exception:
            pass
        for row in out:
            if isinstance(row, dict):
                # Confermate: mantieni lock (storia evolutiva). Solo le non confermate
                # si sbloccano per poter essere aggiornate da S.
                confermata = bool(row.get("confermato_umano")) or (
                    str(row.get("stato_pipeline") or "").strip().lower() == "confermato_umano"
                )
                if not confermata:
                    row.pop("lock_modifica_operatore", None)
                    row.pop("focus_griglia_operatore", None)

    try:
        from core.codici_classificazione_filtro import (
            drop_codici_mapping_anatomia_assurdo,
            drop_codici_righe_spazzatura,
            drop_legacy_mappa_rete_rows,
        )

        if not preserva_lista_operatore:
            out = drop_legacy_mappa_rete_rows(out)
            out = drop_codici_righe_spazzatura(out)
            out = drop_codici_mapping_anatomia_assurdo(out, soap=soap_work)
    except Exception:
        pass

    # Anche con lista vuota: DS→ICF e S→P1 devono poter creare le prime voci
    # (browser_grezzo under-extraction / troncamento Gemini).
    if integra_mancanti and isinstance(soap_work, dict):
        try:
            from core.codici_da_disfunzioni_somatiche import integra_codici_da_disfunzioni_somatiche

            out = integra_codici_da_disfunzioni_somatiche(out, soap_work)
        except Exception:
            pass

    # Sempre in display/persist/inferenza: allinea tipo/ambito_ui a fonte e problema_n.
    if (
        mode in (MODE_DISPLAY, MODE_PERSIST, MODE_INFERENZA)
        and isinstance(soap_work, dict)
        and out
    ):
        try:
            from core.codici_distribuzione_regole import applica_regole_distribuzione_codici

            soap_work, out = applica_regole_distribuzione_codici(soap_work, out)
        except Exception:
            pass

    if integra_mancanti and isinstance(soap_work, dict):
        try:
            from core.codici_coerenza_clinica import integra_motivi_p1_da_subjective

            out = integra_motivi_p1_da_subjective(soap_work, out)
        except Exception:
            pass
        # Micro-agente ICD opzionale (P1/P2 senza codice); non riscrive S/O.
        try:
            from core.codici_p1_icd_agente import arricchisci_codici_p1_icd_con_agente

            out = arricchisci_codici_p1_icd_con_agente(soap_work, out)
        except Exception:
            pass
        # Post-integra: svuota first-hit distretto≠lemma (es. capsulite→Metatarsalgia)
        try:
            from core.codici_oms_associazione import (
                oms_associazione_strict_enabled,
                sanitizza_condizione_ai_spuria,
            )

            if oms_associazione_strict_enabled():
                out = [sanitizza_condizione_ai_spuria(c) if isinstance(c, dict) else c for c in out]
        except Exception:
            pass

    if isinstance(soap_work, dict) and out and integra_mancanti:
        try:
            from core.codici_problema_n_geo import allinea_problema_n_codici_a_distretti_soap

            out = allinea_problema_n_codici_a_distretti_soap(soap_work, out)
        except Exception:
            pass

    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_coerenza_clinica import riallinea_codici_coerenza_clinica

            out = riallinea_codici_coerenza_clinica(soap_work, out)
        except Exception:
            pass

    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_coerenza_clinica import riallinea_motivazioni_da_subjective

            out = riallinea_motivazioni_da_subjective(soap_work, out)
        except Exception:
            pass

    full = mode in (MODE_DISPLAY, MODE_PERSIST) and integra_mancanti
    if full and db and paziente_id and out:
        try:
            from core.codici_anamnesi_baseline import applica_codici_baseline_da_core_anamnesi

            out = applica_codici_baseline_da_core_anamnesi(db, paziente_id, out)
        except Exception:
            pass

    # Persist/display griglia operatore: non sopprimere voci (protesi bilaterale, ecc.).
    if isinstance(soap_work, dict) and out and not preserva_lista_operatore:
        try:
            from core.codici_anamnesi_baseline import riallinea_codici_baseline_da_storia_clinica

            out = riallinea_codici_baseline_da_storia_clinica(
                soap_work, out, db=db, paziente_id=paziente_id
            )
        except Exception:
            pass

    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_coerenza_clinica import riallinea_codici_coerenza_clinica

            out = riallinea_codici_coerenza_clinica(soap_work, out)
        except Exception:
            pass

    # Motivazione IT + Termine WHO EN + dedupe stesso disturbo + diversità fatti.
    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_coerenza_clinica import diversifica_motivazioni_codici

            out = diversifica_motivazioni_codici(soap_work, out)
        except Exception:
            pass

    if (
        mode in (MODE_DISPLAY, MODE_PERSIST)
        and integra_mancanti
        and isinstance(soap_work, dict)
    ):
        try:
            from core.codici_sync_soap_s_o import pulisci_e_allinea_codici_con_soap_s_o, sync_codici_abilitato

            if sync_codici_abilitato():
                out, _ = pulisci_e_allinea_codici_con_soap_s_o(
                    soap_work,
                    out,
                    reintegra=integra_mancanti,
                    db=db,
                    paziente_id=paziente_id,
                )
                # Post-reintegra: lemma S vs codice (capsulite≠Metatarsalgia) — reintegra
                # richiama integra senza il sanitizza/riallinea che stanno *prima* di pulisci.
                if integra_mancanti and out:
                    try:
                        from core.codici_coerenza_clinica import (
                            riallinea_lemma_p1_da_subjective,
                        )

                        out = riallinea_lemma_p1_da_subjective(soap_work, out)
                    except Exception:
                        pass
                    try:
                        from core.codici_oms_associazione import (
                            oms_associazione_strict_enabled,
                            sanitizza_condizione_ai_spuria,
                        )

                        if oms_associazione_strict_enabled():
                            out = [
                                sanitizza_condizione_ai_spuria(c)
                                if isinstance(c, dict)
                                else c
                                for c in out
                            ]
                    except Exception:
                        pass
        except Exception:
            pass

    # Inferenza post-Gemini (pre-polish): solo reintegra S/O/DS, senza purge aggressivo
    # (S/O possono essere ancora thin; il post-polish fa sync completo).
    if mode == MODE_INFERENZA and integra_mancanti and isinstance(soap_work, dict):
        try:
            from core.codici_sync_soap_s_o import integra_mancanti_da_soap

            out = integra_mancanti_da_soap(
                soap_work, out, db=db, paziente_id=paziente_id
            )
        except Exception:
            pass
        try:
            from core.codici_soap_sezioni import allinea_fonti_icf_da_evidenza_objective

            out = allinea_fonti_icf_da_evidenza_objective(out, soap_work)
        except Exception:
            pass

    if full and db and paziente_id and out and _cache_enabled():
        try:
            from core.codici_cache_paziente import applica_cache_a_codici

            out = applica_cache_a_codici(db, paziente_id, out)
        except Exception:
            pass

    if out and not preserva_lista_operatore:
        try:
            from core.codici_dedup_merge import deduplica_codici_sessione_completa

            out = deduplica_codici_sessione_completa(out)
        except Exception:
            pass

    if db and paziente_id and not preserva_lista_operatore:
        try:
            from core.codici_esclusi_operatore import filtra_codici_esclusi_operatore

            out = filtra_codici_esclusi_operatore(db, paziente_id, out)
        except Exception:
            pass

    if mode in (MODE_DISPLAY, MODE_PERSIST) and isinstance(soap_work, dict) and out:
        try:
            from core.codici_distribuzione_regole import applica_regole_distribuzione_codici

            soap_work, out = applica_regole_distribuzione_codici(soap_work, out)
        except Exception:
            pass
        try:
            from core.codici_baseline_tipologia import allinea_tipologia_baseline_codici

            allinea_tipologia_baseline_codici(out, soap_work)
        except Exception:
            pass
        try:
            from core.codici_terapia_condizione import associa_terapie_farmacologiche_a_condizioni

            out = associa_terapie_farmacologiche_a_condizioni(out, soap_work)
        except Exception:
            pass
        # Dopo terapia/distribuzione: ripeti EN-norm + diversità.
        try:
            from core.codici_coerenza_clinica import diversifica_motivazioni_codici

            out = diversifica_motivazioni_codici(soap_work, out)
        except Exception:
            pass

    if db and paziente_id and not preserva_lista_operatore:
        try:
            from core.codici_esclusi_operatore import filtra_codici_esclusi_operatore

            out = filtra_codici_esclusi_operatore(db, paziente_id, out)
        except Exception:
            pass

    if not preserva_lista_operatore:
        try:
            from core.codici_classificazione_filtro import (
                drop_codici_mapping_anatomia_assurdo,
                drop_codici_righe_spazzatura,
            )

            out = drop_codici_righe_spazzatura(out)
            out = drop_codici_mapping_anatomia_assurdo(out, soap=soap_work)
        except Exception:
            pass

    # Soft ripopola rete S (legacy / quarantena).
    if (
        mode in (MODE_DISPLAY, MODE_PERSIST, MODE_INFERENZA)
        and isinstance(soap_work, dict)
        and out
    ):
        try:
            from core.storia_clinica_da_codici_apr import (
                ripopola_storia_clinica_da_codici_apr,
            )

            ripopola_storia_clinica_da_codici_apr(soap_work, out)
        except Exception:
            pass

    # allinea S←P2 post-persist (legacy SSOT / quarantena).
    if mode == MODE_PERSIST and isinstance(soap_work, dict) and out:
        try:
            from core.storia_clinica_da_codici_apr import allinea_storia_apr_ssot_da_p2

            allinea_storia_apr_ssot_da_p2(soap_work, out)
        except Exception:
            pass

    # Gate conformità su display/persist (apprendе; non modifica clinicamente i codici).
    if mode in (MODE_DISPLAY, MODE_PERSIST) and isinstance(soap_work, dict):
        try:
            from core.soap_conformita_gate import esegui_gate_post_pipeline

            soap_work, out, _rep = esegui_gate_post_pipeline(
                soap_work, out, db_manager=db, user_id=None
            )
        except Exception:
            pass

    if isinstance(soap, dict):
        return soap_work, out
    return soap, out


def riallinea_codici_da_soap_post_polish(
    soap: Any,
    codici: Any,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
) -> Tuple[Any, List[dict]]:
    """
    Dopo map + polish SOAP: stesse condizioni legacy leggere per i codici.

    ICD da S/anamnesi, ICF da O/DS, hinge ``problemi_clinici`` — senza nuova foresta
    di regole COMPITO. Riusa ``pulisci_e_allinea`` + ``allinea_fonti_icf`` + distribuzione.
    """
    soap_work = copy.deepcopy(soap) if isinstance(soap, dict) else {}
    out = [copy.deepcopy(c) for c in _as_list(codici)]

    # Soft ripopola pre-sync (legacy / quarantena).
    if isinstance(soap_work, dict) and out:
        try:
            from core.storia_clinica_da_codici_apr import (
                ripopola_storia_clinica_da_codici_apr,
            )

            ripopola_storia_clinica_da_codici_apr(soap_work, out)
        except Exception:
            pass

    try:
        from core.codici_classificazione_filtro import (
            drop_codici_mapping_anatomia_assurdo,
            drop_codici_righe_spazzatura,
            drop_legacy_mappa_rete_rows,
        )

        # Post-polish: drop sempre spazzatura/mappa (fix NameError su preserva_lista_operatore).
        out = drop_legacy_mappa_rete_rows(out)
        out = drop_codici_righe_spazzatura(out)
        out = drop_codici_mapping_anatomia_assurdo(out, soap=soap_work)
    except Exception:
        pass

    try:
        from core.codici_sync_soap_s_o import (
            pulisci_e_allinea_codici_con_soap_s_o,
            sync_codici_abilitato,
        )

        if sync_codici_abilitato() and isinstance(soap_work, dict):
            out, _ = pulisci_e_allinea_codici_con_soap_s_o(
                soap_work,
                out,
                reintegra=True,
                db=db,
                paziente_id=paziente_id,
            )
    except Exception:
        pass

    try:
        from core.codici_soap_sezioni import allinea_fonti_icf_da_evidenza_objective

        if isinstance(soap_work, dict):
            out = allinea_fonti_icf_da_evidenza_objective(out, soap_work)
    except Exception:
        pass

    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_distribuzione_regole import applica_regole_distribuzione_codici

            soap_work, out = applica_regole_distribuzione_codici(soap_work, out)
        except Exception:
            pass
        try:
            from core.codici_problema_n_geo import allinea_problema_n_codici_a_distretti_soap

            out = allinea_problema_n_codici_a_distretti_soap(soap_work, out)
        except Exception:
            pass

    if out:
        try:
            from core.codici_dedup_merge import deduplica_codici_sessione_completa

            out = deduplica_codici_sessione_completa(out)
        except Exception:
            pass

    try:
        from core.codici_classificazione_filtro import (
            drop_codici_mapping_anatomia_assurdo,
            drop_codici_righe_spazzatura,
        )

        out = drop_codici_righe_spazzatura(out)
        out = drop_codici_mapping_anatomia_assurdo(out, soap=soap_work)
    except Exception:
        pass

    # Dopo drop: re-seed P1 da sintomi S (hinge legacy). Non riapre dump N/D P2.
    if isinstance(soap_work, dict):
        try:
            from core.codici_coerenza_clinica import integra_motivi_p1_da_subjective

            out = integra_motivi_p1_da_subjective(soap_work, out)
        except Exception:
            pass
        try:
            from core.codici_p1_icd_agente import arricchisci_codici_p1_icd_con_agente

            out = arricchisci_codici_p1_icd_con_agente(soap_work, out)
        except Exception:
            pass
        try:
            from core.codici_oms_associazione import (
                oms_associazione_strict_enabled,
                sanitizza_condizione_ai_spuria,
            )

            if oms_associazione_strict_enabled():
                out = [
                    sanitizza_condizione_ai_spuria(c) if isinstance(c, dict) else c
                    for c in out
                ]
        except Exception:
            pass
        try:
            from core.codici_distribuzione_regole import applica_regole_distribuzione_codici

            soap_work, out = applica_regole_distribuzione_codici(soap_work, out)
        except Exception:
            pass
        # VAS qualitativo sui P1 appena (ri)creati — grezzo se annotato, altrimenti S.
        try:
            from core.vas_intensita_qualitativa import aggiorna_vas_in_soap

            blob = str(soap_work.get("_trascrizione_riferimento") or "").strip()
            if not blob:
                sub = soap_work.get("subjective")
                if isinstance(sub, dict):
                    blob = str(sub.get("descrizione_sintomi") or "").strip()
            if blob and out:
                aggiorna_vas_in_soap(soap_work, testo_colloquio=blob, codici=out)
        except Exception:
            pass

    # Soft ripopola rete S post-polish (legacy / quarantena).
    if isinstance(soap_work, dict) and out:
        try:
            from core.storia_clinica_da_codici_apr import (
                ripopola_storia_clinica_da_codici_apr,
            )

            ripopola_storia_clinica_da_codici_apr(soap_work, out)
        except Exception:
            pass

    # allinea S←P2 post-polish (legacy SSOT / quarantena).
    if isinstance(soap_work, dict) and out:
        try:
            from core.storia_clinica_da_codici_apr import allinea_storia_apr_ssot_da_p2

            allinea_storia_apr_ssot_da_p2(soap_work, out)
        except Exception:
            pass

    # Second pass (post section-polish): Motivazione IT + Termine WHO EN +
    # dedupe cross-lang/parafrasi + diversità — corpus-general, non solo
    # il path inferenza/display precedente al polish.
    if isinstance(soap_work, dict) and out:
        try:
            from core.codici_coerenza_clinica import diversifica_motivazioni_codici

            out = diversifica_motivazioni_codici(soap_work, out)
        except Exception:
            pass

    # Gate conformità + apprendimento (staging): controlla che le regole tengano.
    if isinstance(soap_work, dict):
        try:
            from core.soap_conformita_gate import esegui_gate_post_pipeline

            soap_work, out, _rep = esegui_gate_post_pipeline(
                soap_work, out, db_manager=db, user_id=None
            )
        except Exception:
            pass

    if isinstance(soap, dict):
        try:
            soap["classificazione_icd"] = list(out)
            if isinstance(soap_work, dict) and soap_work.get("_conformita_gate"):
                soap["_conformita_gate"] = soap_work["_conformita_gate"]
        except Exception:
            pass
        return soap_work, out
    return soap, out
