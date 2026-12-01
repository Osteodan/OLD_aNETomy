import json
import os
import sqlite3
import re
from datetime import datetime
import streamlit as st  # Per cache

from core.codici_stem import normalizza_stem_codice_clinico


def _invalida_cache_analisi_paziente(paziente_id):
    """Invalida la cache delle analisi del paziente così la dashboard mostra subito PHS e metriche aggiornate."""
    if paziente_id is None:
        return
    cache_key = f'analisi_{paziente_id}'
    cache_time_key = f'{cache_key}_time'
    if cache_key in st.session_state:
        del st.session_state[cache_key]
    if cache_time_key in st.session_state:
        del st.session_state[cache_time_key]
    for k in (f"analisi_timeline_{paziente_id}", f"analisi_timeline_{paziente_id}_time"):
        st.session_state.pop(k, None)


def _invalida_cache_analisi_by_id(analisi_id):
    """Invalida la cache per-id usata da get_analisi_by_id (e dalla UI SOAP)."""
    if analisi_id is None or analisi_id == '':
        return
    cache_key = f'analisi_by_id_{analisi_id}'
    cache_time_key = f'{cache_key}_time'
    st.session_state.pop(cache_key, None)
    st.session_state.pop(cache_time_key, None)


def _dict_da_cursor_row(cursor, row):
    """Allinea nomi colonne al risultato reale (SELECT * / JOIN) evitando shift su schema esteso."""
    if row is None:
        return None
    cols = [d[0] for d in (cursor.description or [])]
    return dict(zip(cols, row)) if cols else {}


def _idrata_campi_json_analisi(analisi_dict):
    """Decodifica JSON per campi testuali persistiti su `analisi`."""
    if not isinstance(analisi_dict, dict):
        return analisi_dict
    if analisi_dict.get("analisi_soap"):
        try:
            analisi_dict["analisi_soap"] = json.loads(analisi_dict["analisi_soap"])
        except Exception:
            pass
    if analisi_dict.get("codici_icd"):
        try:
            analisi_dict["codici_icd"] = json.loads(analisi_dict["codici_icd"])
        except Exception:
            pass
    cs = analisi_dict.get("clinical_source_json")
    if cs and isinstance(cs, str):
        try:
            analisi_dict["clinical_source_json"] = json.loads(cs)
        except Exception:
            pass
    if "analisi_soap" in analisi_dict and "soap_analysis" not in analisi_dict:
        analisi_dict["soap_analysis"] = analisi_dict["analisi_soap"]
    return analisi_dict


class AnalisiModel:
    def __init__(self, db_manager):
        self.db = db_manager

    def invalidate_cache_paziente(self, paziente_id):
        """Invalida la cache delle analisi del paziente (es. per forzare lettura PHS aggiornato in dashboard)."""
        _invalida_cache_analisi_paziente(paziente_id)

    def _soap_build_context(
        self,
        colloquio_id,
        paziente_id,
        *,
        clinical_source_json=None,
        integra_codici_mancanti: bool = True,
        preserva_lista_operatore: bool = False,
    ):
        from core.soap_build.orchestrator import SoapBuildContext

        transcript = ""
        step1 = None
        has_prev = False
        is_primo = True
        data_colloquio = None
        if colloquio_id:
            try:
                with self.db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT testo_colloquio_grezzo, testo_colloquio, "
                        "step1_clinical_extract_json, data_colloquio "
                        "FROM colloqui WHERE id = ?",
                        (colloquio_id,),
                    )
                    row = cur.fetchone()
                    if row:
                        transcript = str(row[0] or row[1] or "").strip()
                        if row[2]:
                            import json as _json

                            step1 = _json.loads(row[2])
                        data_colloquio = row[3] if len(row) > 3 else None
            except Exception:
                pass
            try:
                with self.db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT COUNT(*) FROM analisi WHERE paziente_id = ? AND colloquio_id != ?",
                        (paziente_id, colloquio_id),
                    )
                    has_prev = (cur.fetchone() or [0])[0] > 0
                    is_primo = not has_prev
            except Exception:
                pass
        if step1 is None and clinical_source_json:
            step1 = self._step1_parsed_da_clinical_source(
                clinical_source_json, db=self.db, colloquio_id=colloquio_id
            )
        return SoapBuildContext(
            colloquio_id=colloquio_id,
            paziente_id=str(paziente_id) if paziente_id else None,
            transcript=transcript,
            step1_parsed=step1 if isinstance(step1, dict) else None,
            has_previous_analisi=has_prev,
            is_primo_colloquio=is_primo,
            integra_codici_mancanti=integra_codici_mancanti,
            preserva_lista_operatore=preserva_lista_operatore,
            data_colloquio=data_colloquio,
        )

    def _applica_master_e_cache_pre_serializza(
        self,
        paziente_id,
        analisi_soap,
        codici_icd,
        colloquio_id=None,
        *,
        integra_codici_mancanti: bool = True,
        clinical_source_json=None,
        preserva_lista_operatore: bool = False,
    ):
        """Prima del JSON: alimenta Master dal transcript, inietta Core Anamnesis, allinea codici."""
        try:
            from core.soap_build.orchestrator import finalize_soap_for_persist, soap_build_v2_enabled

            if soap_build_v2_enabled() and isinstance(analisi_soap, dict):
                ctx = self._soap_build_context(
                    colloquio_id,
                    paziente_id,
                    clinical_source_json=clinical_source_json,
                    integra_codici_mancanti=integra_codici_mancanti,
                    preserva_lista_operatore=preserva_lista_operatore,
                )
                result = finalize_soap_for_persist(
                    analisi_soap,
                    codici_icd,
                    ctx,
                    db=self.db,
                )
                soap_out, codici_out = result.soap, result.codici_icd
                # Path A hybrid: grezzo primary O/P must win over persist builders.
                try:
                    from core.soap_phased_pipeline import (
                        soap_is_path_a,
                        write_path_a_o_p_primary_da_grezzo,
                    )

                    if isinstance(soap_out, dict) and soap_is_path_a(soap_out):
                        g = str(
                            soap_out.get("_trascrizione_riferimento")
                            or (ctx.transcript if ctx else "")
                            or ""
                        )
                        if len(g) >= 80:
                            soap_out = write_path_a_o_p_primary_da_grezzo(
                                soap_out, grezzo=g, late=True
                            )
                except Exception:
                    pass
                # Classic/grezzo: late persist builders can reinject exam mash.
                if isinstance(soap_out, dict):
                    try:
                        from core.soap_o_loop_clean import clean_objective_loop_leak

                        obj = soap_out.get("objective")
                        if isinstance(obj, dict) and clean_objective_loop_leak(obj):
                            soap_out["objective"] = obj
                            soap_out["_o_exam_scrubbed"] = True
                    except Exception:
                        pass
                return soap_out, codici_out
        except Exception:
            pass

        if isinstance(analisi_soap, dict):
            try:
                from core.soap_section_guards import normalize_soap_section_boundaries

                analisi_soap = normalize_soap_section_boundaries(analisi_soap)
            except Exception:
                pass
        if isinstance(analisi_soap, dict):
            try:
                from core.ds_da_note_esame import load_master_df_default, sync_osservazioni_esame_a_disfunzioni_somatiche

                _dfm = None
                try:
                    _dfm = load_master_df_default()
                except Exception:
                    _dfm = None
                # Sync DS dalle note complete PRIMA del merge referto (che raggruppa/riduce le righe).
                analisi_soap = sync_osservazioni_esame_a_disfunzioni_somatiche(
                    analisi_soap, master_df=_dfm
                )
            except Exception:
                pass
        if isinstance(analisi_soap, dict):
            try:
                from core.osservazioni_esame_referto import pulisci_soap_osservazioni_esame_referto

                # Presentazione referto: non deve rigenerare le DS (già allineate sopra).
                analisi_soap = pulisci_soap_osservazioni_esame_referto(analisi_soap)
            except Exception:
                pass
        if isinstance(analisi_soap, dict):
            try:
                from core.anamnesi_master_core import alimenta_master_da_testo_colloquio
                from core.config import Config as _CfgM
                from core.soap_to_step1_operatore import soap_ha_lock_operatore

                if (
                    integra_codici_mancanti
                    and getattr(_CfgM, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and colloquio_id is not None
                    and colloquio_id != ""
                    and not soap_ha_lock_operatore(analisi_soap)
                ):
                    alimenta_master_da_testo_colloquio(self.db, paziente_id, colloquio_id)
            except Exception:
                pass
        if isinstance(analisi_soap, dict):
            try:
                from core.anamnesi_master_core import applica_core_anamnesi_a_subjective
                from core.config import Config as _CfgM
                from core.soap_to_step1_operatore import soap_ha_lock_operatore

                if (
                    getattr(_CfgM, "CORE_ANAMNESI_MASTER_ENABLED", True)
                    and not soap_ha_lock_operatore(analisi_soap)
                ):
                    analisi_soap = applica_core_anamnesi_a_subjective(self.db, paziente_id, analisi_soap)
            except Exception:
                pass
            try:
                from core.memoria_anamnestica_paziente import (
                    aggiorna_memoria_da_soap,
                    applica_memoria_stabile_a_soap,
                )

                if isinstance(analisi_soap, dict) and paziente_id:
                    analisi_soap = applica_memoria_stabile_a_soap(
                        self.db, paziente_id, analisi_soap
                    )
                    aggiorna_memoria_da_soap(self.db, paziente_id, analisi_soap)
            except Exception:
                pass
        # Anche lista vuota: con integra_mancanti si possono creare voci da S/O/DS.
        if isinstance(codici_icd, list):
            try:
                from core.codici_pipeline import MODE_PERSIST, normalizza_codici_soap_sessione

                analisi_soap, codici_icd = normalizza_codici_soap_sessione(
                    analisi_soap,
                    codici_icd,
                    db=self.db,
                    paziente_id=paziente_id,
                    mode=MODE_PERSIST,
                    integra_mancanti=integra_codici_mancanti,
                    preserva_lista_operatore=preserva_lista_operatore,
                )
            except Exception:
                pass
        # Classic / grezzo O: late persist writers can reinject exam mash — re-scrub.
        if isinstance(analisi_soap, dict):
            try:
                from core.soap_o_loop_clean import clean_objective_loop_leak

                obj = analisi_soap.get("objective")
                if isinstance(obj, dict) and clean_objective_loop_leak(obj):
                    analisi_soap["objective"] = obj
                    analisi_soap["_o_exam_scrubbed"] = True
            except Exception:
                pass
        return analisi_soap, codici_icd

    @staticmethod
    def _step1_parsed_da_clinical_source(clinical_source_json, db=None, colloquio_id=None) -> dict | None:
        if not isinstance(clinical_source_json, dict):
            return None
        if clinical_source_json.get("clinical_medical_reasoning") or clinical_source_json.get(
            "estratto_strutturato"
        ):
            base = dict(clinical_source_json)
        elif clinical_source_json.get("clinical_facts"):
            base = dict(clinical_source_json)
        else:
            return None
        estr = base.get("estratto_strutturato")
        if (
            db is not None
            and colloquio_id is not None
            and (
                not isinstance(estr, dict)
                or not any(isinstance(v, list) and v for v in estr.values())
            )
        ):
            try:
                from core.lateralita_chiarimenti_anamnesi import ricostruisci_step1_da_contesto

                rebuilt = ricostruisci_step1_da_contesto(
                    db,
                    colloquio_id=colloquio_id,
                    clinical_source_json=clinical_source_json,
                )
                if isinstance(rebuilt, dict) and rebuilt.get("estratto_strutturato"):
                    return rebuilt
            except Exception:
                pass
        return base

    @staticmethod
    def _sync_vas_medio_assessment_da_codici(analisi_soap, codici_icd):
        if not isinstance(analisi_soap, dict) or not isinstance(codici_icd, list):
            return analisi_soap
        try:
            from core.metriche_vas_scc import arricchisci_assessment_metriche

            return arricchisci_assessment_metriche(analisi_soap, codici_icd)
        except Exception:
            pass
        ass = analisi_soap.get("assessment")
        if not isinstance(ass, dict):
            return analisi_soap
        vas_vals = []
        for c in codici_icd:
            if not isinstance(c, dict):
                continue
            if str(c.get("tipo") or "").strip().lower() != "attuale":
                continue
            v = c.get("vas_condizione") or c.get("vas")
            if v is None:
                continue
            try:
                vas_vals.append(float(v))
            except (TypeError, ValueError):
                pass
        if vas_vals:
            ass["vas_medio"] = round(sum(vas_vals) / len(vas_vals), 1)
            analisi_soap["assessment"] = ass
        return analisi_soap

    def _applica_assessment_da_codici_pre_persist(
        self,
        analisi_soap,
        codici_icd,
        *,
        colloquio_id=None,
        clinical_source_json=None,
        paziente_id=None,
    ):
        """Allinea assessment (problemi, ipotesi, categorizzazione) ai codici finali pre-JSON."""
        step1 = self._step1_parsed_da_clinical_source(
            clinical_source_json, db=self.db, colloquio_id=colloquio_id
        )
        if step1 is None and colloquio_id:
            try:
                from models.colloqui import ColloquioModel

                snap = ColloquioModel(self.db).get_step1_snapshot(colloquio_id)
                if isinstance(snap, dict) and isinstance(snap.get("parsed"), dict):
                    step1 = snap["parsed"]
            except Exception:
                pass
        if step1 is None and colloquio_id:
            try:
                with self.db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(
                        "SELECT clinical_source_json FROM analisi WHERE colloquio_id = ? "
                        "ORDER BY data_analisi DESC, id DESC LIMIT 1",
                        (colloquio_id,),
                    )
                    row = cur.fetchone()
                if row and row[0]:
                    raw = row[0]
                    if isinstance(raw, str):
                        raw = json.loads(raw)
                    step1 = self._step1_parsed_da_clinical_source(
                        raw, db=self.db, colloquio_id=colloquio_id
                    )
            except Exception:
                pass

        if colloquio_id:
            try:
                from core.lateralita_chiarimenti_anamnesi import (
                    arricchisci_step1_da_colloquio_db,
                )

                step1 = arricchisci_step1_da_colloquio_db(step1, self.db, colloquio_id)
            except Exception:
                pass

        if isinstance(analisi_soap, dict) and isinstance(step1, dict):
            try:
                from core.soap_to_step1_operatore import (
                    soap_ha_lock_operatore,
                    sync_step1_da_soap_operatore_inplace,
                )

                if soap_ha_lock_operatore(analisi_soap):
                    sync_step1_da_soap_operatore_inplace(step1, analisi_soap)
            except Exception:
                pass

        if isinstance(analisi_soap, dict) and codici_icd:
            master = None
            if paziente_id:
                try:
                    from core.lateralita_chiarimenti_anamnesi import _carica_master_esteso

                    master = _carica_master_esteso(self.db, str(paziente_id))
                except Exception:
                    pass
            try:
                from core.soap_pipeline_ec.legacy_cut import skip_legacy_postprocess_for_ec

                ec_lock = skip_legacy_postprocess_for_ec(analisi_soap)
            except Exception:
                ec_lock = False
            if not ec_lock:
                try:
                    from core.assessment_da_codici import apply_assessment_da_codici

                    analisi_soap = apply_assessment_da_codici(
                        analisi_soap,
                        codici_icd,
                        step1_parsed=step1,
                        prima_visita=None,
                        master=master,
                    )
                except Exception:
                    pass
                analisi_soap = self._sync_vas_medio_assessment_da_codici(analisi_soap, codici_icd)
                try:
                    from core.assessment_referto_compose import compose_assessment_referto

                    analisi_soap = compose_assessment_referto(
                        analisi_soap,
                        codici_icd,
                        step1_parsed=step1,
                        master=master,
                        db=self.db,
                        paziente_id=str(paziente_id) if paziente_id else None,
                    )
                except Exception:
                    pass
            else:
                analisi_soap = self._sync_vas_medio_assessment_da_codici(analisi_soap, codici_icd)
                try:
                    from core.soap_pipeline_ec.compile_assessment import compile_assessment_ec
                    from core.soap_pipeline_ec.post_sanitize import sanitize_assessment_ec

                    n_ec = analisi_soap.get("_step1_normalized")
                    analisi_soap = compile_assessment_ec(
                        analisi_soap,
                        n_ec if isinstance(n_ec, dict) else {},
                        codici=codici_icd if isinstance(codici_icd, list) else None,
                    )
                    analisi_soap = sanitize_assessment_ec(analisi_soap)
                except Exception:
                    pass
            try:
                from core.subjective_referto_compose import strip_subjective_quadro_legacy

                analisi_soap = strip_subjective_quadro_legacy(analisi_soap)
            except Exception:
                pass

        if isinstance(analisi_soap, dict):
            already_synced = bool(analisi_soap.get("_step1_sync_applied"))
            if not already_synced:
                try:
                    from core.step1_soap_sync import applica_sync_soap_se_step1_disponibile

                    analisi_soap = applica_sync_soap_se_step1_disponibile(
                        analisi_soap,
                        step1_parsed=step1,
                        db=self.db,
                        paziente_id=str(paziente_id) if paziente_id else None,
                        colloquio_id=colloquio_id,
                    )
                except Exception:
                    pass

        if isinstance(analisi_soap, dict) and not analisi_soap.get("_step1_sync_applied"):
            try:
                from core.soap_step1_invariants import apply_compiled_soap_invariants

                analisi_soap = apply_compiled_soap_invariants(
                    analisi_soap,
                    step1_parsed=step1,
                    db=self.db,
                    paziente_id=str(paziente_id) if paziente_id else None,
                    colloquio_id=colloquio_id,
                    skip_step1_sync=True,
                )
            except Exception:
                pass

        # Contesto→S (sintomatologia), poi età anagrafica come ultimo passo
        # (altrimenti Contesto→S reintroduce età inventata dall'LLM).
        if isinstance(analisi_soap, dict):
            try:
                from core.step1_soap_sync import _allinea_s_post_sync

                step1_tail = None
                grezzo_tail = ""
                if colloquio_id is not None:
                    try:
                        from core.anamnesi_remota_estrazione import (
                            carica_transcript_grezzo_da_db,
                        )

                        grezzo_tail = carica_transcript_grezzo_da_db(
                            self.db, colloquio_id
                        ) or ""
                    except Exception:
                        grezzo_tail = ""
                if grezzo_tail:
                    step1_tail = {"_testo_colloquio_grezzo": grezzo_tail}
                elif isinstance(step1, dict):
                    step1_tail = step1
                analisi_soap = _allinea_s_post_sync(
                    analisi_soap, step1_parsed=step1_tail
                )
            except Exception:
                try:
                    from core.sintomi_da_contesto import allinea_descrizione_sintomi_da_contesto

                    analisi_soap = allinea_descrizione_sintomi_da_contesto(analisi_soap)
                except Exception:
                    pass
            try:
                from core.assessment_eta_sync import applica_eta_paziente_a_soap

                analisi_soap = applica_eta_paziente_a_soap(
                    analisi_soap,
                    db=self.db,
                    paziente_id=str(paziente_id) if paziente_id else None,
                )
            except Exception:
                pass

        return analisi_soap, codici_icd

    def _normalizza_soap_pre_update(self, analisi_id, analisi_soap):
        """Prima di update_analisi: invarianti O + sync note d'esame → disfunzioni somatiche."""
        if not isinstance(analisi_soap, dict):
            return analisi_soap
        step1 = None
        colloquio_id = None
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT colloquio_id, clinical_source_json FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
            if row:
                colloquio_id = row[0]
                raw_cs = row[1]
                if raw_cs:
                    raw = json.loads(raw_cs) if isinstance(raw_cs, str) else raw_cs
                    step1 = self._step1_parsed_da_clinical_source(
                        raw, db=self.db, colloquio_id=colloquio_id
                    )
        except Exception:
            pass
        if step1 is None and colloquio_id:
            try:
                from models.colloqui import ColloquioModel

                snap = ColloquioModel(self.db).get_step1_snapshot(colloquio_id)
                if isinstance(snap, dict) and isinstance(snap.get("parsed"), dict):
                    step1 = snap["parsed"]
            except Exception:
                pass
        try:
            from core.soap_step1_invariants import apply_compiled_soap_invariants

            analisi_soap = apply_compiled_soap_invariants(
                analisi_soap, step1_parsed=step1, skip_step1_sync=True
            )
        except Exception:
            pass
        try:
            from core.subjective_referto_compose import strip_subjective_quadro_legacy

            analisi_soap = strip_subjective_quadro_legacy(analisi_soap)
        except Exception:
            pass
        return analisi_soap

    def _ricalcola_assessment_sezione_a(
        self,
        analisi_id,
        analisi_soap,
        *,
        paziente_id=None,
        colloquio_id=None,
    ):
        """Dopo modifica S: ricompone A (sintesi interpretativa) e allinea l'età anagrafica."""
        if not isinstance(analisi_soap, dict):
            return analisi_soap
        try:
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT codici_icd, clinical_source_json, paziente_id, colloquio_id "
                    "FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
            if not row:
                return analisi_soap
            pid = paziente_id or row[2]
            cid = colloquio_id or row[3]
            raw_codici = row[0]
            codici = raw_codici
            if isinstance(codici, str):
                try:
                    codici = json.loads(codici) if codici.strip() else []
                except (json.JSONDecodeError, TypeError):
                    codici = []
            if isinstance(codici, list) and codici:
                soap_out, _cod = self._applica_assessment_da_codici_pre_persist(
                    analisi_soap,
                    [dict(c) for c in codici if isinstance(c, dict)],
                    colloquio_id=cid,
                    clinical_source_json=row[1],
                    paziente_id=pid,
                )
                return soap_out
            from core.assessment_eta_sync import applica_eta_paziente_a_soap

            return applica_eta_paziente_a_soap(
                analisi_soap, db=self.db, paziente_id=pid
            )
        except Exception:
            return analisi_soap

    def _allinea_codici_icd_dopo_modifica_subjective(self, analisi_id, analisi_soap):
        """
        Dopo modifica della sezione S: riallinea codici ICD/ICF a ``descrizione_sintomi`` e ``storia_clinica``.
        Restituisce (soap, codici) se aggiornati, altrimenti None.
        """
        if not isinstance(analisi_soap, dict):
            return None
        try:
            from core.codici_anamnesi_baseline import snapshot_subjective_per_sync_codici

            nuovo_snap = snapshot_subjective_per_sync_codici(analisi_soap)
            with self.db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT analisi_soap, codici_icd, colloquio_id, paziente_id, clinical_source_json "
                    "FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
            if not row:
                return None
            raw_soap, raw_codici, colloquio_id, paziente_id, clinical_source_json = row
            if not paziente_id:
                return None
            old_soap = {}
            if isinstance(raw_soap, str) and raw_soap.strip():
                try:
                    old_soap = json.loads(raw_soap)
                except (json.JSONDecodeError, TypeError):
                    old_soap = {}
            elif isinstance(raw_soap, dict):
                old_soap = raw_soap
            vecchio_snap = snapshot_subjective_per_sync_codici(old_soap)
            if vecchio_snap == nuovo_snap:
                return None
            codici = raw_codici
            if isinstance(codici, str):
                try:
                    codici = json.loads(codici)
                except (json.JSONDecodeError, TypeError):
                    codici = []
            if not isinstance(codici, list) or not codici:
                return None
            codici_work = [dict(c) for c in codici if isinstance(c, dict)]
            soap_work, codici_work = self._applica_master_e_cache_pre_serializza(
                paziente_id,
                analisi_soap,
                codici_work,
                colloquio_id=colloquio_id,
                integra_codici_mancanti=True,
            )
            soap_work, codici_work = self._applica_assessment_da_codici_pre_persist(
                soap_work,
                codici_work,
                colloquio_id=colloquio_id,
                clinical_source_json=clinical_source_json,
                paziente_id=paziente_id,
            )
            return soap_work, codici_work
        except Exception:
            return None

    def _aggiorna_master_cache_dopo_commit(self, paziente_id, analisi_soap, codici_icd, analisi_id, colloquio_id=None):
        """Dopo commit: aggiorna repository Core Anamnesis e cache codici da analisi salvata."""
        try:
            from core.anamnesi_master_core import aggiorna_repository_dopo_salvataggio_analisi
            from core.codici_cache_paziente import aggiorna_cache_dopo_salvataggio

            aggiorna_repository_dopo_salvataggio_analisi(
                self.db, paziente_id, analisi_soap, analisi_id, colloquio_id=colloquio_id
            )
            aggiorna_cache_dopo_salvataggio(self.db, paziente_id, codici_icd)
        except Exception:
            pass
    
    def _estrai_stem_icf_da_blob_testo(self, blob: str):
        """Delega a `core.codici_stem` (stem ICF ricavato dal testo)."""
        from core.codici_stem import estrai_stem_icf_da_blob_testo

        return estrai_stem_icf_da_blob_testo(blob)

    def _codice_stem_normalizzato(self, codice: dict):
        """Stem univoco per confronto temporale (allineato a timeline e dedup)."""
        return normalizza_stem_codice_clinico(codice)

    def _annota_stato_temporale_codici(self, paziente_id, colloquio_id, codici_icd):
        """
        Marca ogni codice come:
        - 'nuovo': stem codice non presente in analisi precedenti dello stesso paziente
        - 'gia_presente': stesso stem già comparso in un colloquio/analisi precedente

        Nota: la vecchia chiave (codice+tipo+regione da condizione) generava troppi falsi «nuovo»
        quando cambiava la formulazione della condizione o il tipo.
        """
        if not isinstance(codici_icd, list):
            return codici_icd

        storico_stems = set()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            # Se colloquio_id è None, in SQL «colloquio_id != NULL» esclude tutto: carica comunque lo storico paziente.
            if colloquio_id is None or colloquio_id == "":
                cursor.execute(
                    """
                    SELECT codici_icd FROM analisi
                    WHERE paziente_id = ? AND codici_icd IS NOT NULL
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT 50
                    """,
                    (paziente_id,),
                )
            else:
                cursor.execute(
                    """
                    SELECT codici_icd FROM analisi
                    WHERE paziente_id = ? AND colloquio_id != ? AND codici_icd IS NOT NULL
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT 50
                    """,
                    (paziente_id, colloquio_id),
                )
            rows = cursor.fetchall()

        for row in rows:
            raw = row[0]
            if not raw:
                continue
            try:
                codici_storici = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                continue
            if not isinstance(codici_storici, list):
                continue
            for c in codici_storici:
                stem = self._codice_stem_normalizzato(c)
                if stem:
                    storico_stems.add(stem)

        out = []
        for c in codici_icd:
            if not isinstance(c, dict):
                out.append(c)
                continue
            cc = dict(c)
            stem = self._codice_stem_normalizzato(cc)
            # Flag di continuità: sempre «già presente», anche se lo storico stem
            # non è ancora in DB (es. prima persistenza dopo merge anchor).
            if (
                cc.get("ripreso_da_seduta_precedente")
                or cc.get("ripreso_da_rianalisi_stesso_colloquio")
                or cc.get("riporto_baseline_storico")
                or str(cc.get("origine_continuita") or "").strip().lower()
                in ("seduta_precedente", "baseline_storico", "rianalisi")
            ):
                cc["stato_temporale"] = "gia_presente"
                if cc.get("riporto_baseline_storico"):
                    try:
                        from core.codici_ambito_clinico import codice_e_baseline_cronico_fallback

                        if codice_e_baseline_cronico_fallback(cc):
                            cc["stato_temporale"] = "cronico_baseline"
                    except Exception:
                        pass
            else:
                try:
                    from core.codici_anchor_evolutivi import (
                        _continuita_esplicita_da_seduta_precedente,
                    )
                    from core.codici_sync_soap_s_o import voce_e_inserimento_manuale_operatore

                    _manuale_seduta = (
                        voce_e_inserimento_manuale_operatore(cc)
                        and not _continuita_esplicita_da_seduta_precedente(cc)
                    )
                except Exception:
                    _manuale_seduta = False
                if _manuale_seduta or str(cc.get("origine_continuita") or "").strip().lower() == (
                    "nuovo_seduta"
                ):
                    cc["stato_temporale"] = "nuovo"
                    cc["origine_continuita"] = "nuovo_seduta"
                else:
                    cc["stato_temporale"] = (
                        "gia_presente" if (stem and stem in storico_stems) else "nuovo"
                    )
                    if cc.get("stato_temporale") == "nuovo":
                        try:
                            from core.codici_ambito_clinico import codice_e_baseline_cronico_fallback

                            if codice_e_baseline_cronico_fallback(cc):
                                cc["stato_temporale"] = "cronico_baseline"
                        except Exception:
                            pass
                    if cc.get("stato_temporale") == "nuovo":
                        cc.setdefault("origine_continuita", "nuovo_seduta")
            out.append(cc)
        return out

    def _annota_ruoli_percorso_codici(self, soap, codici_icd, clinical_source_json=None):
        """Annota ``ruolo_percorso`` da profilo seduta (non sovrascrive override operatore)."""
        if not isinstance(codici_icd, list):
            return codici_icd
        try:
            from core.percorso_clinico_profilo import (
                applica_ruoli_percorso_a_codici,
                risolvi_profilo_e_natura,
            )

            step1 = None
            if clinical_source_json is not None:
                try:
                    from core.cmr_supervisione import carica_step1_parsed_unificato

                    step1 = carica_step1_parsed_unificato(
                        clinical_source_json=clinical_source_json
                    )
                except Exception:
                    step1 = None
            tipo, natura, _ = risolvi_profilo_e_natura(step1, soap)
            return applica_ruoli_percorso_a_codici(codici_icd, tipo=tipo, natura=natura)
        except Exception:
            return codici_icd

    def _unisci_voci_codice_clinico(self, base: dict, other: dict) -> dict:
        """Unisce due dict della stessa voce codice (stesso stem): arricchisce testi e VAS."""
        out = dict(base)

        def _num(v):
            try:
                if v is None or v == "":
                    return None
                return float(v)
            except (TypeError, ValueError):
                return None

        va, vb = _num(out.get("vas_condizione")), _num(other.get("vas_condizione"))
        # Continuità: preferisci il VAS della voce corrente (other), non il max
        if vb is not None:
            out["vas_condizione"] = other.get("vas_condizione")
        elif va is not None:
            out["vas_condizione"] = base.get("vas_condizione")
        # Se other è solo aggiornamento VAS su voce precedente, non sovrascrivere testi
        if other.get("ripreso_da_seduta_precedente") or base.get("ripreso_da_seduta_precedente"):
            return out
        for field in ("descrizione_codice", "motivazione", "descrizione", "categoria"):
            sa = len(str(out.get(field) or ""))
            sb = len(str(other.get(field) or ""))
            if sb > sa:
                out[field] = other.get(field)
        ca, cb = len(str(out.get("condizione") or "")), len(str(other.get("condizione") or ""))
        if cb > ca:
            out["condizione"] = other.get("condizione")
        if not str(out.get("sezione_ui") or "").strip() and str(other.get("sezione_ui") or "").strip():
            out["sezione_ui"] = other.get("sezione_ui")
        if not str(out.get("fonte_codifica") or "").strip() and str(other.get("fonte_codifica") or "").strip():
            out["fonte_codifica"] = other.get("fonte_codifica")
        if str(other.get("stato_clinico_voce") or "").strip().lower() == "risolto" or str(
            out.get("stato_clinico_voce") or ""
        ).strip().lower() == "risolto":
            out["stato_clinico_voce"] = "risolto"
        return out

    def _chiave_dedup_salvataggio_codice(self, codice: dict):
        """
        Chiave senza dipendere dalla sola stringa `condizione` (stesso MMS/ICF con etichette diverse
        veniva contato come due voci distinte).

        Per **sintomatici attuali** (S / ICF paziente, stesso `problema_n` e stem), unifica la chiave
        senza separare per `fonte_codifica`: evita doppioni ME84+ICF paziente duplicati in elenco.
        """
        stem = self._codice_stem_normalizzato(codice)
        tipo = str(codice.get("tipo") or "").strip().lower()
        # Un solo stem per sessione (niente doppioni S/O o fonti diverse sullo stesso MMS)
        if stem:
            return (
                "stem",
                stem,
                tipo if tipo in ("attuale", "pregresso", "icf") else "",
            )
        return (
            "legacy",
            str(codice.get("codice_icd11") or ""),
            str(codice.get("codice_icf") or ""),
            str(codice.get("codice") or ""),
            str(codice.get("condizione") or ""),
            str(codice.get("tipo") or ""),
        )

    def _deduplica_codici_icd_per_stem(self, codici_icd):
        """
        Rimuove duplicati con stesso codice (stem ICD-11 / ICF / OSICS) nello stesso problema_n,
        tipo e fonte_codifica. Unisce le occorrenze in un'unica riga più informativa.
        """
        if not codici_icd or not isinstance(codici_icd, list):
            return codici_icd

        # Solo frasi inequivocabili: parole isolate tipo «passato» in italiano generano falsi positivi
        # (es. «dolore passato al ginocchio») e facevano sparire voci ancora cliniche.
        frasi_risolto = (
            "non più presente",
            "non piu presente",
            "non è più presente",
            "non e piu presente",
            "non sono più presenti",
            "non sono piu presenti",
            "risolto clinicamente",
            "risolta clinicamente",
            "guarito del tutto",
            "guarita del tutto",
            "sintomi scomparsi",
            "sintomo scomparso",
            "in remissione completa",
            "refertato negativo",
            "cura conclusa",
            "dimesso senza sintomi",
        )

        n_in = len(codici_icd)
        n_unioni = 0
        key_order = []
        merged_by_key = {}
        out_tail = []

        for codice in codici_icd:
            if not isinstance(codice, dict):
                out_tail.append(codice)
                continue

            stato_condizione = str(codice.get("stato") or "").lower()
            condizione_testo = str(codice.get("condizione") or "").lower()
            descrizione_testo = str(codice.get("descrizione") or "").lower()
            blob = f"{condizione_testo} {descrizione_testo} {stato_condizione}".strip()
            condizione_risolta = any(f in blob for f in frasi_risolto)
            if condizione_risolta and not str(codice.get("stato_clinico_voce") or "").strip():
                codice = dict(codice)
                codice["stato_clinico_voce"] = "risolto"

            key = self._chiave_dedup_salvataggio_codice(codice)
            if key not in merged_by_key:
                merged_by_key[key] = dict(codice)
                key_order.append(key)
            else:
                merged_by_key[key] = self._unisci_voci_codice_clinico(merged_by_key[key], codice)
                n_unioni += 1

        result = [merged_by_key[k] for k in key_order] + out_tail
        n_out = len(result)
        if n_out < n_in:
            extra = f" ({n_unioni} unioni per stesso codice)" if n_unioni else ""
            print(f"[OK] De-duplicazione (stem): {n_in} codici -> {n_out} codici{extra}")
        return result

    def _trova_indice_voce_dedup_stem(self, codici: list, nuovo: dict):
        """Indice della voce esistente che unirebbe ``nuovo`` per stem/chiave salvataggio."""
        if not isinstance(nuovo, dict):
            return None
        key_n = self._chiave_dedup_salvataggio_codice(nuovo)
        stem_n = normalizza_stem_codice_clinico(nuovo)
        for i, c in enumerate(codici or []):
            if not isinstance(c, dict):
                continue
            if self._chiave_dedup_salvataggio_codice(c) == key_n:
                return i
            if stem_n and normalizza_stem_codice_clinico(c) == stem_n:
                return i
        return None

    def _trova_indice_merge_distretto_esistente(self, codici: list, nuovo: dict):
        """Indice voce che unirebbe ``nuovo`` per stesso problema_n + distretto anatomico."""
        if not isinstance(nuovo, dict):
            return None
        reg_n = self._estrai_regione_anatomica_key(nuovo)
        fc_n = str(nuovo.get("fonte_codifica") or "").strip().lower()
        pn_n = nuovo.get("problema_n")
        if (
            not reg_n
            or fc_n not in self._FONTI_SINTOMATICHE
            or not self._sintomatico_mergeabile_per_distretto(nuovo)
        ):
            return None
        for i, c in enumerate(codici or []):
            if not isinstance(c, dict):
                continue
            if not self._sintomatico_mergeabile_per_distretto(c):
                continue
            if (
                c.get("problema_n") == pn_n
                and self._estrai_regione_anatomica_key(c) == reg_n
                and str(c.get("fonte_codifica") or "").strip().lower() == fc_n
            ):
                return i
        return None

    def diagnostica_aggiunta_codice(
        self,
        codici_esistenti,
        nuovo,
        *,
        paziente_id=None,
        colloquio_id=None,
        soap=None,
    ) -> dict:
        """
        Anteprima aggiunta manuale: gate S/O e dedup pre-salvataggio (stem / distretto).

        Ritorna dict con ``ok``, ``motivo`` (IT), ``codice_motivo`` (gate_so|dedup_stem|dedup_distretto|ok).
        """
        import copy

        if not isinstance(nuovo, dict):
            return {
                "ok": False,
                "motivo": "Voce codice non valida.",
                "codice_motivo": "invalido",
                "n_prima": 0,
                "n_dopo": 0,
            }

        if soap is not None:
            try:
                from core.codici_sync_soap_s_o import voce_proposta_consentita_in_codici

                ok_so, msg_so = voce_proposta_consentita_in_codici(soap, nuovo)
                if not ok_so:
                    return {
                        "ok": False,
                        "motivo": msg_so,
                        "codice_motivo": "gate_so",
                        "n_prima": len(codici_esistenti or []),
                        "n_dopo": len(codici_esistenti or []),
                    }
            except Exception:
                pass

        base = [c for c in (codici_esistenti or []) if isinstance(c, dict)]
        n_prima = len(base)
        merged = [copy.deepcopy(c) for c in base] + [copy.deepcopy(nuovo)]

        idx_stem = self._trova_indice_voce_dedup_stem(base, nuovo)
        after_stem = self._deduplica_codici_icd_per_stem(merged)
        n_after_stem = len([x for x in after_stem if isinstance(x, dict)])

        if idx_stem is not None or n_after_stem <= n_prima:
            i = idx_stem if idx_stem is not None else 0
            if idx_stem is None and base:
                i = self._trova_indice_voce_dedup_stem(base, nuovo) or 0
            esistente = base[i] if 0 <= i < len(base) else {}
            code = str(
                esistente.get("codice_icd11")
                or esistente.get("codice_icf")
                or esistente.get("codice_osics")
                or esistente.get("codice")
                or normalizza_stem_codice_clinico(nuovo)
                or ""
            ).strip()
            label = str(esistente.get("condizione") or esistente.get("descrizione") or "").strip()
            return {
                "ok": False,
                "motivo": (
                    f"Il codice **{code or 'N/D'}** è già in elenco"
                    + (f" ({label})" if label else "")
                    + ". Modifica la riga esistente o scegli un codice ICD/ICF/OSIICS diverso."
                ),
                "codice_motivo": "dedup_stem",
                "indice_voce_esistente": i if idx_stem is not None else None,
                "n_prima": n_prima,
                "n_dopo": n_prima,
            }

        # Nuovo codice operatore (WHO / griglia): il persist usa skip_baseline e non
        # ricomprime per distretto. Non bloccare qui con compress ciclo-cura, altrimenti
        # «Aggiungi» fallisce (o sembra fallire) mentre il save terrebbe N+1.
        try:
            from core.codici_sync_soap_s_o import voce_e_inserimento_manuale_operatore

            if voce_e_inserimento_manuale_operatore(nuovo):
                return {
                    "ok": True,
                    "motivo": "",
                    "codice_motivo": "ok",
                    "n_prima": n_prima,
                    "n_dopo": n_prima + 1,
                }
        except Exception:
            pass

        after_full = after_stem
        if paziente_id is not None and colloquio_id is not None:
            after_full = self._comprimi_accumulo_codici_ciclo_cura(
                paziente_id, colloquio_id, after_stem
            )
        n_dopo = len([x for x in after_full if isinstance(x, dict)])

        if n_dopo <= n_prima:
            idx_reg = self._trova_indice_merge_distretto_esistente(base, nuovo)
            esistente = base[idx_reg] if idx_reg is not None and 0 <= idx_reg < len(base) else {}
            reg = self._estrai_regione_anatomica_key(nuovo) or "stesso distretto"
            label = str(esistente.get("condizione") or esistente.get("descrizione") or "").strip()
            code_e = str(
                esistente.get("codice_icd11")
                or esistente.get("codice_icf")
                or esistente.get("codice")
                or ""
            ).strip()
            dettaglio = ""
            if label:
                dettaglio = f" (riga: {label}" + (f", {code_e}" if code_e else "") + ")"
            return {
                "ok": False,
                "motivo": (
                    f"Un'altra voce attuale copre già **{reg}**{dettaglio}. "
                    "Il salvataggio unirebbe i due codici in una sola riga. "
                    "Usa **Revisiona** sulla voce esistente, cambia **Problema P.n** / distretto, "
                    "oppure scegli un codice non sovrapposto (es. patologia strutturale vs dolore ME84)."
                ),
                "codice_motivo": "dedup_distretto",
                "indice_voce_esistente": idx_reg,
                "n_prima": n_prima,
                "n_dopo": n_prima,
            }

        return {
            "ok": True,
            "motivo": "",
            "codice_motivo": "ok",
            "n_prima": n_prima,
            "n_dopo": n_dopo,
        }

    _FONTI_SINTOMATICHE = frozenset({"sintomi_anamnesi", "icf_paziente"})

    def _carica_stems_sintomatici_storico_recente(
        self, paziente_id, colloquio_id_escluso, limit_analisi: int = 15
    ) -> set:
        """Stem (ICD/ICF/OSIICS) già comparsi come sintomatici attuali nelle ultime analisi."""
        stems: set = set()
        if not paziente_id or not colloquio_id_escluso:
            return stems
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT codici_icd FROM analisi
                    WHERE paziente_id = ? AND colloquio_id != ? AND codici_icd IS NOT NULL
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT ?
                    """,
                    (paziente_id, colloquio_id_escluso, int(limit_analisi)),
                )
                rows = cursor.fetchall()
        except Exception:
            return stems
        for row in rows:
            raw = row[0]
            if not raw:
                continue
            try:
                lst = json.loads(raw) if isinstance(raw, str) else raw
            except Exception:
                continue
            if not isinstance(lst, list):
                continue
            for c in lst:
                if not isinstance(c, dict):
                    continue
                if str(c.get("tipo") or "").strip().lower() != "attuale":
                    continue
                fc = str(c.get("fonte_codifica") or "").strip().lower()
                if fc not in self._FONTI_SINTOMATICHE:
                    continue
                st = self._codice_stem_normalizzato(c)
                if st:
                    stems.add(st)
        return stems

    def _estrai_regione_anatomica_key(self, codice: dict) -> str:
        """Allinea a ``core.codici_pdf_distretto.regione_anatomica_key`` (stesso distretto → unifica)."""
        try:
            from core.codici_pdf_distretto import regione_anatomica_key

            return regione_anatomica_key(codice if isinstance(codice, dict) else {})
        except Exception:
            pass
        blob = " ".join(
            str(x or "")
            for x in (
                codice.get("condizione") if isinstance(codice, dict) else "",
                codice.get("descrizione_codice") if isinstance(codice, dict) else "",
                codice.get("descrizione") if isinstance(codice, dict) else "",
            )
        )
        if not isinstance(blob, str):
            return ""
        t = blob.lower()
        mapping = {
            "ginocchio": "ginocchio",
            "knee": "ginocchio",
            "anca": "anca",
            "hip": "anca",
            "spalla": "spalla",
            "shoulder": "spalla",
            "gomito": "gomito",
            "elbow": "gomito",
            "polso": "polso",
            "mano": "mano",
            "caviglia": "caviglia",
            "piede": "piede",
            "achille": "achille",
            "gamba": "gamba",
            "coscia": "coscia",
            "lomb": "lombare",
            "rachide": "rachide",
            "cervic": "cervicale",
            "dors": "dorsale",
            "atm": "atm",
            "mandib": "atm",
            "torace": "torace",
            "costol": "torace",
            "bacino": "bacino",
            "pelvi": "bacino",
        }
        for k, v in mapping.items():
            if k in t:
                return v
        return ""

    def _stem_sembra_icf(self, st: str) -> bool:
        """ICF tipo d450 / b280 (una lettera + cifre), distinto da MMS tipo ME84."""
        s = (st or "").upper().replace(" ", "")
        if len(s) < 3:
            return False
        if re.match(r"^[A-Z]{2,}\d", s):
            return False
        return bool(re.match(r"^[A-Z]\d{2,}", s))

    def _sintomatico_mergeabile_per_distretto(self, codice: dict) -> bool:
        """Dolore/rigidità/cronicità tipiche o ICF paziente: ok unificare se stesso distretto."""
        if not isinstance(codice, dict):
            return False
        if str(codice.get("codice_icf") or "").strip():
            return True
        st = (self._codice_stem_normalizzato(codice) or "").upper()
        if not st:
            return False
        if self._stem_sembra_icf(st):
            return True
        return bool(
            st.startswith("ME84")
            or st.startswith("MA10")
            or st.startswith("MG30")
        )

    def _rank_scelta_sovrapposizione(self, codice: dict) -> int:
        """Priorità in merge (coerente con dedup AI su ICD sintomatici)."""
        c = str(codice.get("codice_icd11") or codice.get("codice") or "").upper()
        if c.startswith("MG30"):
            return 5
        if c.startswith("ME84"):
            return 4
        if c.startswith("MA10"):
            return 3
        if c.startswith("B") or c.startswith("D"):
            return 2
        return 1

    def _vas_float_codice(self, codice: dict) -> float:
        v = codice.get("vas_condizione", codice.get("vas"))
        try:
            return float(v) if v is not None and v != "" else 0.0
        except (TypeError, ValueError):
            return 0.0

    def _dedup_sym_sovrapposizione_stesso_distretto(self, sym_rows: list) -> list:
        """
        Unifica righe sintomatiche attuali diverse ma clinicamente sovrapposte:
        stesso ``problema_n``, stessa regione da testo, stessa ``fonte_codifica``,
        solo per ICD dolore/rigidità/cronicità (ME84/MA10/MG30) o voci con ``codice_icf``.

        ANETOMY_MERGE_SOVAPP_DISTRETTO=0 disattiva.
        """
        if not sym_rows:
            return sym_rows
        off = os.getenv("ANETOMY_MERGE_SOVAPP_DISTRETTO", "1").strip().lower()
        if off in ("0", "false", "no", "off"):
            return sym_rows

        clusters: list = []
        k_to_i: dict = {}
        for c in sym_rows:
            if not isinstance(c, dict):
                clusters.append([c])
                continue
            reg = self._estrai_regione_anatomica_key(c)
            fc = str(c.get("fonte_codifica") or "").strip().lower()
            if (
                not reg
                or fc not in self._FONTI_SINTOMATICHE
                or not self._sintomatico_mergeabile_per_distretto(c)
            ):
                clusters.append([c])
                continue
            k = (c.get("problema_n"), reg, fc)
            if k not in k_to_i:
                k_to_i[k] = len(clusters)
                clusters.append([c])
            else:
                clusters[k_to_i[k]].append(c)

        out: list = []
        n_merged = 0
        for items in clusters:
            if len(items) == 1:
                out.append(items[0])
                continue
            ordered = sorted(
                items,
                key=lambda x: (
                    self._rank_scelta_sovrapposizione(x),
                    self._vas_float_codice(x),
                ),
                reverse=True,
            )
            acc = dict(ordered[0])
            for x in ordered[1:]:
                acc = self._unisci_voci_codice_clinico(acc, x)
                n_merged += 1
            out.append(acc)
        if n_merged:
            print(
                f"[OK] Sovrapposizione distretto: {len(sym_rows)} sintomatici attuali -> "
                f"{len(out)} ({n_merged} unioni per stesso problema_n+regione)"
            )
        return out

    def _merge_sym_att_bucket(self, bucket: list) -> list:
        """Unifica nella stessa seduta più righe sintomatiche attuali con stesso stem + fonte."""
        if not bucket:
            return []
        key_order = []
        merged_by_key = {}
        for c in bucket:
            if not isinstance(c, dict):
                continue
            st = self._codice_stem_normalizzato(c)
            fc = str(c.get("fonte_codifica") or "").strip().lower()
            if not st:
                key = ("__nistem__", id(c))
                merged_by_key[key] = dict(c)
                key_order.append(key)
                continue
            k = (st, fc)
            if k not in merged_by_key:
                merged_by_key[k] = dict(c)
                key_order.append(k)
            else:
                merged_by_key[k] = self._unisci_voci_codice_clinico(merged_by_key[k], c)
        return [merged_by_key[k] for k in key_order]

    def _cap_sym_att_per_ciclo_cura(
        self,
        sym_rows: list,
        stems_storico: set,
        max_sym: int,
    ) -> list:
        """Se troppi sintomatici attuali, tiene prima stem «nuovi» nello storico, poi VAS più alto."""
        if max_sym <= 0 or len(sym_rows) <= max_sym:
            return sym_rows

        def _vas(c: dict) -> float:
            v = c.get("vas_condizione", c.get("vas"))
            try:
                return float(v) if v is not None and v != "" else 0.0
            except (TypeError, ValueError):
                return 0.0

        def _score(c: dict) -> tuple:
            st = self._codice_stem_normalizzato(c)
            novelty = 0 if (st and st in stems_storico) else 1
            return (novelty, _vas(c))

        ranked = sorted(sym_rows, key=_score, reverse=True)
        cut = ranked[:max_sym]
        if len(cut) < len(sym_rows):
            print(
                f"[OK] Sintomatici attuali: {len(sym_rows)} -> {len(cut)} "
                f"(tetto ciclo cura={max_sym}; preferenza stem nuovi vs storico recente)"
            )
        return cut

    def _comprimi_accumulo_codici_ciclo_cura(
        self, paziente_id, colloquio_id, codici_icd: list
    ) -> list:
        """
        Riduce sovrapposizioni sintomatologiche nella successione delle sedute:
        - nella stessa lista, unifica attuali da S/paziente con stesso stem (fonte distinta);
        - unifica codici simili sullo stesso distretto (stesso ``problema_n`` + regione da testo),
          per ICD dolore/rigidità/cronicità (ME84/MA10/MG30) e per righe con ``codice_icf``;
        - tetto morbido sul numero di sintomatici attuali: in eccesso si privilegiano stem
          non presenti nelle ultime analisi e VAS più alto.

        ANETOMY_MAX_SINTOMATICI_ATTUALI: default 12, 0 = disattiva solo il tetto.
        ANETOMY_STORICO_STEM_ANALISI: profondità storica (default 15).
        ANETOMY_MERGE_SOVAPP_DISTRETTO: default 1; 0 = non unire per distretto anatomico.
        """
        if not codici_icd or not isinstance(codici_icd, list):
            return codici_icd

        try:
            max_sym = int(os.getenv("ANETOMY_MAX_SINTOMATICI_ATTUALI", "12").strip())
        except ValueError:
            max_sym = 12
        try:
            hist_n = int(os.getenv("ANETOMY_STORICO_STEM_ANALISI", "15").strip())
        except ValueError:
            hist_n = 15
        hist_n = max(1, min(hist_n, 50))

        stems_storico = self._carica_stems_sintomatici_storico_recente(
            paziente_id, colloquio_id, hist_n
        )

        def _is_sym_att(c: dict) -> bool:
            if not isinstance(c, dict):
                return False
            if str(c.get("tipo") or "").strip().lower() != "attuale":
                return False
            fc = str(c.get("fonte_codifica") or "").strip().lower()
            return fc in self._FONTI_SINTOMATICHE

        segments: list = []
        cur_sym: list = []
        for c in codici_icd:
            if _is_sym_att(c):
                cur_sym.append(c)
            else:
                if cur_sym:
                    segments.append(("sym", cur_sym))
                    cur_sym = []
                segments.append(("one", c))
        if cur_sym:
            segments.append(("sym", cur_sym))

        sym_flat: list = []
        for tag, p in segments:
            if tag == "sym":
                sym_flat.extend(p)
        sym_done = self._merge_sym_att_bucket(sym_flat)
        sym_done = self._dedup_sym_sovrapposizione_stesso_distretto(sym_done)
        sym_done = self._cap_sym_att_per_ciclo_cura(sym_done, stems_storico, max_sym)

        out: list = []
        sym_emitted = False
        for tag, p in segments:
            if tag == "one":
                out.append(p)
            elif not sym_emitted:
                out.extend(sym_done)
                sym_emitted = True
        return out

    @staticmethod
    def _strip_annotazioni_ui_volatili_codici(codici_icd):
        """Rimuove campi calcolati solo in lettura (ΔVAS) così non restano obsoleti nel JSON."""
        if not isinstance(codici_icd, list):
            return
        for c in codici_icd:
            if not isinstance(c, dict):
                continue
            c.pop("vas_seduta_precedente", None)
            c.pop("vas_delta_vs_precedente", None)
            c.pop("vas_trend_breve", None)

    def _fetch_analisi_recenti_soap_codici(
        self, paziente_id, colloquio_id_escluso, limit: int = 22
    ) -> list:
        """Righe ``{analisi_soap, codici_icd}`` da visite cronologicamente precedenti."""
        if paziente_id is None:
            return []
        data_corrente = (
            self._data_colloquio_per_id(colloquio_id_escluso)
            if colloquio_id_escluso not in (None, "")
            else None
        )
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if colloquio_id_escluso is None:
                cursor.execute(
                    """
                    SELECT analisi_soap, codici_icd
                    FROM analisi
                    WHERE paziente_id = ? AND codici_icd IS NOT NULL
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT ?
                    """,
                    (paziente_id, limit),
                )
            elif data_corrente:
                cursor.execute(
                    """
                    SELECT a.analisi_soap, a.codici_icd
                    FROM analisi a
                    JOIN colloqui c ON c.id = a.colloquio_id
                    WHERE a.paziente_id = ? AND a.codici_icd IS NOT NULL
                      AND a.colloquio_id != ?
                      AND c.data_colloquio < ?
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                    LIMIT ?
                    """,
                    (paziente_id, colloquio_id_escluso, data_corrente, limit),
                )
            else:
                cursor.execute(
                    """
                    SELECT analisi_soap, codici_icd
                    FROM analisi
                    WHERE paziente_id = ? AND codici_icd IS NOT NULL
                      AND (colloquio_id IS NULL OR colloquio_id != ?)
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT ?
                    """,
                    (paziente_id, colloquio_id_escluso, limit),
                )
            rows = cursor.fetchall()
        return [{"analisi_soap": r[0], "codici_icd": r[1]} for r in rows]

    def _parse_storico_longitudinale_continuita(
        self, paziente_id, colloquio_id_escluso, *, limit: int = 25
    ) -> tuple[list, list]:
        """SOAP e codici delle sedute precedenti (esclusa la corrente), per matching filoni."""
        rows = self._fetch_analisi_recenti_soap_codici(
            paziente_id, colloquio_id_escluso, limit=limit
        )
        storico_soap: list = []
        storico_codici: list = []
        for row in rows:
            raw_soap = row.get("analisi_soap")
            raw_codici = row.get("codici_icd")
            if raw_soap:
                try:
                    soap = json.loads(raw_soap) if isinstance(raw_soap, str) else raw_soap
                except Exception:
                    soap = None
                if isinstance(soap, dict):
                    storico_soap.append(soap)
            if raw_codici:
                try:
                    codici = (
                        json.loads(raw_codici) if isinstance(raw_codici, str) else raw_codici
                    )
                except Exception:
                    codici = None
                if isinstance(codici, list):
                    storico_codici.extend(c for c in codici if isinstance(c, dict))
        return storico_soap, storico_codici

    def _fetch_analisi_baseline_soap(self, paziente_id) -> dict | None:
        """Prima analisi salvata del paziente (baseline longitudinale)."""
        if not paziente_id:
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT analisi_soap
                    FROM analisi
                    WHERE paziente_id = ? AND analisi_soap IS NOT NULL
                    ORDER BY data_analisi ASC, id ASC
                    LIMIT 1
                    """,
                    (paziente_id,),
                )
                r = cursor.fetchone()
                raw = r[0] if r else None
        except Exception:
            return None
        if not raw:
            return None
        try:
            d = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return None
        return d if isinstance(d, dict) else None

    def _fetch_analisi_precedente_soap(self, paziente_id, colloquio_id_escluso) -> dict | None:
        """SOAP dell'ultima analisi su visita **cronologicamente precedente**."""
        if not paziente_id:
            return None
        data_corrente = (
            self._data_colloquio_per_id(colloquio_id_escluso)
            if colloquio_id_escluso not in (None, "")
            else None
        )
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if colloquio_id_escluso is None or colloquio_id_escluso == "":
                    cursor.execute(
                        """
                        SELECT analisi_soap
                        FROM analisi
                        WHERE paziente_id = ? AND analisi_soap IS NOT NULL
                        ORDER BY data_analisi DESC, id DESC
                        LIMIT 1
                        """,
                        (paziente_id,),
                    )
                elif data_corrente:
                    cursor.execute(
                        """
                        SELECT a.analisi_soap
                        FROM analisi a
                        JOIN colloqui c ON c.id = a.colloquio_id
                        WHERE a.paziente_id = ?
                          AND a.colloquio_id != ?
                          AND a.analisi_soap IS NOT NULL
                          AND c.data_colloquio < ?
                        ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                        LIMIT 1
                        """,
                        (paziente_id, colloquio_id_escluso, data_corrente),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT analisi_soap
                        FROM analisi
                        WHERE paziente_id = ?
                          AND (colloquio_id IS NULL OR colloquio_id != ?)
                          AND analisi_soap IS NOT NULL
                        ORDER BY data_analisi DESC, id DESC
                        LIMIT 1
                        """,
                        (paziente_id, colloquio_id_escluso),
                    )
                r = cursor.fetchone()
                raw = r[0] if r else None
        except Exception:
            return None
        if not raw:
            return None
        try:
            d = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return None
        return d if isinstance(d, dict) else None

    def _fetch_testo_colloquio_sorgente(self, colloquio_id) -> str:
        """Testo sorgente del colloquio (pulito se disponibile, altrimenti grezzo)."""
        if colloquio_id is None or colloquio_id == "":
            return ""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT testo_colloquio_pulito, testo_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                r = cursor.fetchone()
        except Exception:
            return ""
        if not r:
            return ""
        return str(r[0] or r[1] or "").strip()

    def _fetch_testo_colloquio_baseline(self, paziente_id, colloquio_id_corrente) -> str:
        """Testo del PRIMO colloquio del paziente (intake), per non propagare una
        comorbidità negata all'origine. Vuoto se il corrente è già il primo."""
        if not paziente_id:
            return ""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT id, testo_colloquio_pulito, testo_colloquio
                    FROM colloqui
                    WHERE paziente_id = ?
                    ORDER BY data_colloquio ASC, id ASC
                    LIMIT 1
                    """,
                    (paziente_id,),
                )
                r = cursor.fetchone()
        except Exception:
            return ""
        if not r:
            return ""
        if colloquio_id_corrente is not None and r[0] == colloquio_id_corrente:
            return ""
        return str(r[1] or r[2] or "").strip()

    def _fetch_soap_visita_precedente(self, paziente_id, colloquio_id) -> dict | None:
        """SOAP del colloquio **cronologicamente precedente** (per `data_colloquio`).

        A differenza di `_fetch_analisi_precedente_soap` (ordine per data_analisi),
        questo individua la visita clinicamente precedente, indispensabile per la
        continuità evolutiva quando più colloqui vengono (ri)analizzati lo stesso giorno.
        """
        if not paziente_id or colloquio_id is None or colloquio_id == "":
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                rc = cursor.fetchone()
                data_corrente = rc[0] if rc else None
                if not data_corrente:
                    return None
                cursor.execute(
                    """
                    SELECT a.analisi_soap
                    FROM analisi a
                    JOIN colloqui c ON c.id = a.colloquio_id
                    WHERE a.paziente_id = ?
                      AND a.colloquio_id != ?
                      AND a.analisi_soap IS NOT NULL
                      AND c.data_colloquio < ?
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                    LIMIT 1
                    """,
                    (paziente_id, colloquio_id, data_corrente),
                )
                r = cursor.fetchone()
                raw = r[0] if r else None
        except Exception:
            return None
        if not raw:
            return None
        try:
            d = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return None
        return d if isinstance(d, dict) else None

    def _fetch_codici_visita_precedente(self, paziente_id, colloquio_id) -> list | None:
        """Codici ICD/ICF del colloquio cronologicamente precedente."""
        if not paziente_id or colloquio_id is None or colloquio_id == "":
            return None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                )
                rc = cursor.fetchone()
                data_corrente = rc[0] if rc else None
                if not data_corrente:
                    return None
                cursor.execute(
                    """
                    SELECT a.codici_icd
                    FROM analisi a
                    JOIN colloqui c ON c.id = a.colloquio_id
                    WHERE a.paziente_id = ?
                      AND a.colloquio_id != ?
                      AND a.codici_icd IS NOT NULL
                      AND c.data_colloquio < ?
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                    LIMIT 1
                    """,
                    (paziente_id, colloquio_id, data_corrente),
                )
                r = cursor.fetchone()
                raw = r[0] if r else None
        except Exception:
            return None
        if not raw:
            return None
        try:
            codici = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            return None
        return codici if isinstance(codici, list) else None

    def _riporto_baseline_mancanti_da_storico(
        self, paziente_id, colloquio_id, soap: dict, codici: list
    ) -> list:
        """
        Reintegra voci **solo baseline** (chip costante) già presenti nello storico se l’elenco
        corrente non contiene più quello stem (tipico output AI incompleto seduta dopo seduta).
        """
        try:
            from core.codici_baseline_carry import (
                carry_forward_abilitato,
                estrai_templates_baseline_da_storico,
                merge_baseline_mancanti,
            )

            if not carry_forward_abilitato():
                return codici
            if not isinstance(codici, list) or not codici:
                return codici
            rows = self._fetch_analisi_recenti_soap_codici(
                paziente_id, colloquio_id, limit=22
            )
            templates = estrai_templates_baseline_da_storico(
                rows, self._codice_stem_normalizzato
            )
            if not templates:
                return codici
            soap_d = soap if isinstance(soap, dict) else {}
            return merge_baseline_mancanti(
                soap_d, codici, templates, self._codice_stem_normalizzato
            )
        except Exception:
            return codici

    def annota_vas_delta_vs_analisi_precedente(
        self, paziente_id, colloquio_id, codici_icd: list
    ) -> list:
        """
        Aggiunge ``vas_seduta_precedente``, ``vas_delta_vs_precedente``, ``vas_trend_breve``
        confrontando con l’analisi precedente (stesso stem). Solo lettura / UI: non altera il DB.
        """
        if (
            not isinstance(codici_icd, list)
            or not codici_icd
            or not paziente_id
            or not colloquio_id
        ):
            return codici_icd
        prev_raw = None
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT codici_icd FROM analisi
                    WHERE paziente_id = ? AND colloquio_id IS NOT NULL AND colloquio_id != ?
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT 1
                    """,
                    (paziente_id, colloquio_id),
                )
                r = cursor.fetchone()
                prev_raw = r[0] if r else None
        except Exception:
            return codici_icd
        if not prev_raw:
            return codici_icd
        try:
            prev_list = json.loads(prev_raw) if isinstance(prev_raw, str) else prev_raw
        except Exception:
            return codici_icd
        if not isinstance(prev_list, list):
            return codici_icd
        prev_vas = {}
        for c in prev_list:
            if not isinstance(c, dict):
                continue
            if str(c.get("stato_clinico_voce") or "").strip().lower() == "risolto":
                continue
            st = self._codice_stem_normalizzato(c)
            if st:
                prev_vas[st] = self._vas_float_codice(c)
        out = []
        for c in codici_icd:
            if not isinstance(c, dict):
                out.append(c)
                continue
            cc = dict(c)
            if str(cc.get("stato_clinico_voce") or "").strip().lower() == "risolto":
                out.append(cc)
                continue
            st = self._codice_stem_normalizzato(cc)
            if st and st in prev_vas:
                pv = prev_vas[st]
                cv = self._vas_float_codice(cc)
                cc["vas_seduta_precedente"] = pv
                d = round(cv - pv, 2)
                cc["vas_delta_vs_precedente"] = d
                if abs(d) < 0.05:
                    cc["vas_trend_breve"] = "stabile"
                elif d < 0:
                    cc["vas_trend_breve"] = "in_miglioramento"
                else:
                    cc["vas_trend_breve"] = "in_peggioramento"
            out.append(cc)
        return out

    def salva_analisi(self, paziente_id, colloquio_id, analisi_soap, codici_icd, note_operatore, modello_ai, api_key_hash):
        """Salva o sovrascrive un'analisi SOAP nel database"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # 🟢 PRIMA VERIFICA SE ESISTE GIA' UN'ANALISI PER QUESTO COLLOQUIO
            cursor.execute('''
                SELECT id FROM analisi WHERE colloquio_id = ?
            ''', (colloquio_id,))
            
            analisi_esistente = cursor.fetchone()
            
            if codici_icd and isinstance(codici_icd, list):
                codici_icd = self._deduplica_codici_icd_per_stem(codici_icd)
                codici_icd = self._comprimi_accumulo_codici_ciclo_cura(
                    paziente_id, colloquio_id, codici_icd
                )

            # Longitudinale: riallinea `problema_n` a baseline/precedente (riduce "nuovi" artificiali)
            if isinstance(analisi_soap, dict):
                try:
                    from core.problemi_clinici_longitudinale import riallinea_problemi_e_codici

                    soap_base = self._fetch_analisi_baseline_soap(paziente_id)
                    soap_prev = self._fetch_analisi_precedente_soap(paziente_id, colloquio_id)
                    if isinstance(soap_base, dict):
                        analisi_soap, codici_icd = riallinea_problemi_e_codici(
                            analisi_soap, codici_icd, soap_base
                        )
                    elif isinstance(soap_prev, dict):
                        analisi_soap, codici_icd = riallinea_problemi_e_codici(
                            analisi_soap, codici_icd, soap_prev
                        )
                except Exception:
                    pass

            if isinstance(analisi_soap, dict) and codici_icd:
                try:
                    from core.codici_ambito_clinico import (
                        normalizza_baseline_cronica_soap_e_codici,
                    )

                    normalizza_baseline_cronica_soap_e_codici(analisi_soap, codici_icd)
                except Exception:
                    pass

            if isinstance(analisi_soap, dict) and codici_icd:
                try:
                    from core.codici_problema_n_geo import (
                        allinea_problema_n_codici_a_distretti_soap,
                    )

                    codici_icd = allinea_problema_n_codici_a_distretti_soap(
                        analisi_soap, codici_icd
                    )
                except Exception:
                    pass

            if isinstance(analisi_soap, dict) and codici_icd:
                try:
                    codici_icd = self._riporto_baseline_mancanti_da_storico(
                        paziente_id, colloquio_id, analisi_soap, codici_icd
                    )
                    codici_icd = self._deduplica_codici_icd_per_stem(codici_icd)
                except Exception:
                    pass

            # Marca codici nuovi vs già presenti nel tempo
            codici_icd = self._annota_stato_temporale_codici(paziente_id, colloquio_id, codici_icd)
            codici_icd = self._annota_ruoli_percorso_codici(analisi_soap, codici_icd)

            self._strip_annotazioni_ui_volatili_codici(codici_icd)

            analisi_soap, codici_icd = self._applica_master_e_cache_pre_serializza(
                paziente_id, analisi_soap, codici_icd, colloquio_id
            )

            analisi_soap, codici_icd = self._applica_assessment_da_codici_pre_persist(
                analisi_soap,
                codici_icd,
                colloquio_id=colloquio_id,
                paziente_id=paziente_id,
            )

            # Continuità evolutiva: aggancia i filoni alla visita precedente e aggiorna
            # stato_evolutivo / categorizzazione (riduce i «nuovi» artificiali in follow-up).
            if isinstance(analisi_soap, dict):
                try:
                    from core.continuita_evolutiva import applica_continuita_evolutiva

                    soap_prev_evo = self._fetch_soap_visita_precedente(
                        paziente_id, colloquio_id
                    )
                    if not isinstance(soap_prev_evo, dict):
                        soap_prev_evo = self._fetch_analisi_precedente_soap(
                            paziente_id, colloquio_id
                        )
                    if isinstance(soap_prev_evo, dict):
                        codici_prev_evo = self._fetch_codici_visita_precedente(
                            paziente_id, colloquio_id
                        )
                        storico_soap, storico_codici = self._parse_storico_longitudinale_continuita(
                            paziente_id, colloquio_id
                        )
                        analisi_soap = applica_continuita_evolutiva(
                            analisi_soap,
                            soap_prev_evo,
                            codici_correnti=codici_icd,
                            codici_precedenti=codici_prev_evo,
                            storico_soap=storico_soap,
                            storico_codici=storico_codici,
                        )
                except Exception:
                    pass

            if isinstance(analisi_soap, dict):
                try:
                    from core.soap_evolution_assessment import integra_evoluzione_seduta_in_assessment

                    ae = analisi_soap.get("analisi_evolutiva")
                    analisi_soap = integra_evoluzione_seduta_in_assessment(
                        analisi_soap, ae if isinstance(ae, dict) else None
                    )
                except Exception:
                    pass

            # Continuità consapevole delle negazioni: una comorbidità negata dal
            # paziente (es. «No, pressione») non va registrata né propagata.
            try:
                from core.comorbidita_negate import applica_filtro_negazioni

                testo_sorgente = self._fetch_testo_colloquio_sorgente(colloquio_id)
                if testo_sorgente:
                    testo_baseline = self._fetch_testo_colloquio_baseline(
                        paziente_id, colloquio_id
                    )
                    analisi_soap, codici_icd, _neg = applica_filtro_negazioni(
                        analisi_soap,
                        codici_icd,
                        testo_sorgente,
                        testo_baseline,
                        db=self.db,
                        paziente_id=paziente_id,
                    )
            except Exception:
                pass

            # Converti in JSON
            analisi_soap_json = json.dumps(analisi_soap) if analisi_soap else None
            codici_icd_json = json.dumps(codici_icd) if codici_icd else None
            
            if analisi_esistente:
                # 🟢 SOVRASCRIVI L'ANALISI ESISTENTE
                analisi_id = analisi_esistente[0]
                cursor.execute('''
                    UPDATE analisi 
                    SET analisi_soap = ?, 
                        codici_icd = ?, 
                        note_operatore = ?, 
                        modello_utilizzato = ?, 
                        api_key_hash = ?,
                        data_analisi = CURRENT_TIMESTAMP,
                        versione_analisi = COALESCE(versione_analisi, 0) + 1
                    WHERE id = ?
                ''', (analisi_soap_json, codici_icd_json, note_operatore, modello_ai, api_key_hash, analisi_id))
                
                print(f"[OK] Analisi esistente aggiornata (ID: {analisi_id}, Versione incrementata)")
                # Invalida cache analisi paziente così la dashboard mostra subito PHS aggiornato
                _invalida_cache_analisi_paziente(paziente_id)
                _invalida_cache_analisi_by_id(analisi_id)
                
            else:
                # 🟢 CREA NUOVA ANALISI
                cursor.execute('''
                    INSERT INTO analisi 
                    (paziente_id, colloquio_id, analisi_soap, codici_icd, note_operatore, modello_utilizzato, api_key_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (paziente_id, colloquio_id, analisi_soap_json, codici_icd_json, note_operatore, modello_ai, api_key_hash))
                
                analisi_id = cursor.lastrowid
                # Evita UnicodeEncodeError su console Windows (cp1252)
                print(f"[OK] Nuova analisi creata (ID: {analisi_id})")
                _invalida_cache_analisi_paziente(paziente_id)
                _invalida_cache_analisi_by_id(analisi_id)
            
            conn.commit()
            self._aggiorna_master_cache_dopo_commit(paziente_id, analisi_soap, codici_icd, analisi_id, colloquio_id)
            return analisi_id

    def salva_analisi_colloquio(
        self,
        colloquio_id,
        paziente_id,
        soap_analysis,
        codici_icd,
        tempo_analisi,
        score_complessita=None,
        skip_baseline_carry_forward=False,
        clinical_source_json=None,
    ):
        """Salva analisi colloquio - VERSIONE SEMPLIFICATA PER COMPATIBILITÀ.

        ``skip_baseline_carry_forward``: se True, salvataggio guidato dall'operatore (griglia
        Codici / Elimina riga / quick-save): non riporta baseline dallo storico e **non**
        riesegue stem-dedup né compressione ciclo-cura sulla lista già intenzionale.
        Altrimenti Elimina 1 riga → persist → unioni stem/distretto potevano far sparire
        altre 3–4 voci «simile» (stesso MMS/tipo).

        ``clinical_source_json``: output strutturato Step 1 (facts, pre_soap, …); opzionale.
        """
        # Propaga profilo seduta (operatore) dal colloquio al SOAP se manca override
        if isinstance(soap_analysis, dict) and colloquio_id and not soap_analysis.get(
            "_profilo_percorso_operatore"
        ):
            try:
                from core.percorso_clinico_profilo import (
                    deserializza_profilo_colloquio,
                    set_profilo_operatore,
                )
                from core.seduta_percorso_clinico import (
                    NaturaPresentazioneSeduta,
                    TipoSedutaPercorso,
                )

                with self.db.get_connection() as _conn_p:
                    _cur_p = _conn_p.cursor()
                    try:
                        _cur_p.execute(
                            "SELECT profilo_percorso_json FROM colloqui WHERE id = ?",
                            (colloquio_id,),
                        )
                        _row_p = _cur_p.fetchone()
                    except Exception:
                        _row_p = None
                payload = deserializza_profilo_colloquio(_row_p[0] if _row_p else None)
                if payload and payload.get("tipo") in {e.value for e in TipoSedutaPercorso}:
                    _tipo = TipoSedutaPercorso(str(payload["tipo"]))
                    _nat = NaturaPresentazioneSeduta.CONTINUITA_TRATTAMENTO
                    if payload.get("natura") in {e.value for e in NaturaPresentazioneSeduta}:
                        _nat = NaturaPresentazioneSeduta(str(payload["natura"]))
                    _sv = bool(payload.get("solo_valutazione"))
                    soap_analysis = set_profilo_operatore(
                        soap_analysis,
                        tipo=_tipo,
                        natura=_nat,
                        natura_ui=payload.get("natura_ui"),
                        solo_valutazione=_sv if _sv else None,
                    )
                    if _sv:
                        try:
                            from core.solo_valutazione import set_flag_solo_valutazione

                            soap_analysis = set_flag_solo_valutazione(soap_analysis, True)
                        except Exception:
                            soap_analysis["_flag_solo_valutazione"] = True
            except Exception:
                pass

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("PRAGMA table_info(analisi)")
            analisi_cols = {r[1] for r in cursor.fetchall()}
            has_clinical_source_col = "clinical_source_json" in analisi_cols

            clinical_source_blob = None
            if clinical_source_json is not None and has_clinical_source_col:
                if isinstance(clinical_source_json, (dict, list)):
                    clinical_source_blob = json.dumps(clinical_source_json, ensure_ascii=False)
                elif isinstance(clinical_source_json, str) and clinical_source_json.strip():
                    clinical_source_blob = clinical_source_json.strip()
            
            # DE-DUPLICAZIONE / compressione: solo su creazione/pipeline automatica.
            # Con skip_baseline_carry_forward la lista è già quella voluta dall'operatore
            # (pop Elimina riga, edit griglia): non ri-unire per stem/distretto.
            if (
                codici_icd
                and isinstance(codici_icd, list)
                and not skip_baseline_carry_forward
            ):
                codici_icd = self._deduplica_codici_icd_per_stem(codici_icd)
                codici_icd = self._comprimi_accumulo_codici_ciclo_cura(
                    paziente_id, colloquio_id, codici_icd
                )
            elif (
                skip_baseline_carry_forward
                and codici_icd
                and isinstance(codici_icd, list)
            ):
                print(
                    f"[OK] Persist operatore: preservo {len(codici_icd)} codici "
                    "(no stem-dedup / no compressione ciclo-cura)"
                )

            # Longitudinale: riallinea `problema_n` a baseline/precedente (riduce "nuovi" artificiali)
            if isinstance(soap_analysis, dict):
                try:
                    from core.problemi_clinici_longitudinale import riallinea_problemi_e_codici

                    soap_base = self._fetch_analisi_baseline_soap(paziente_id)
                    soap_prev = self._fetch_analisi_precedente_soap(paziente_id, colloquio_id)
                    if isinstance(soap_base, dict):
                        soap_analysis, codici_icd = riallinea_problemi_e_codici(
                            soap_analysis, codici_icd, soap_base
                        )
                    elif isinstance(soap_prev, dict):
                        soap_analysis, codici_icd = riallinea_problemi_e_codici(
                            soap_analysis, codici_icd, soap_prev
                        )
                except Exception:
                    pass

            if isinstance(soap_analysis, dict) and codici_icd:
                try:
                    from core.codici_ambito_clinico import (
                        normalizza_baseline_cronica_soap_e_codici,
                    )

                    normalizza_baseline_cronica_soap_e_codici(soap_analysis, codici_icd)
                except Exception:
                    pass

            if (
                isinstance(soap_analysis, dict)
                and codici_icd
                and not skip_baseline_carry_forward
            ):
                try:
                    from core.codici_problema_n_geo import (
                        allinea_problema_n_codici_a_distretti_soap,
                    )

                    codici_icd = allinea_problema_n_codici_a_distretti_soap(
                        soap_analysis, codici_icd
                    )
                except Exception:
                    pass

            if (
                isinstance(soap_analysis, dict)
                and codici_icd
                and not skip_baseline_carry_forward
            ):
                try:
                    codici_icd = self._riporto_baseline_mancanti_da_storico(
                        paziente_id, colloquio_id, soap_analysis, codici_icd
                    )
                    codici_icd = self._deduplica_codici_icd_per_stem(codici_icd)
                except Exception:
                    pass

            # Marca codici nuovi vs già presenti nel tempo
            codici_icd = self._annota_stato_temporale_codici(paziente_id, colloquio_id, codici_icd)
            codici_icd = self._annota_ruoli_percorso_codici(
                soap_analysis, codici_icd, clinical_source_json=clinical_source_json
            )

            self._strip_annotazioni_ui_volatili_codici(codici_icd)

            soap_analysis, codici_icd = self._applica_master_e_cache_pre_serializza(
                paziente_id,
                soap_analysis,
                codici_icd,
                colloquio_id,
                integra_codici_mancanti=not skip_baseline_carry_forward,
                clinical_source_json=clinical_source_json,
                preserva_lista_operatore=skip_baseline_carry_forward,
            )

            soap_analysis, codici_icd = self._applica_assessment_da_codici_pre_persist(
                soap_analysis,
                codici_icd,
                colloquio_id=colloquio_id,
                clinical_source_json=clinical_source_json,
                paziente_id=paziente_id,
            )

            # Continuità evolutiva: aggancia i filoni alla visita precedente.
            if isinstance(soap_analysis, dict):
                try:
                    from core.continuita_evolutiva import applica_continuita_evolutiva

                    soap_prev_evo = self._fetch_soap_visita_precedente(
                        paziente_id, colloquio_id
                    )
                    if not isinstance(soap_prev_evo, dict):
                        soap_prev_evo = self._fetch_analisi_precedente_soap(
                            paziente_id, colloquio_id
                        )
                    if isinstance(soap_prev_evo, dict):
                        codici_prev_evo = self._fetch_codici_visita_precedente(
                            paziente_id, colloquio_id
                        )
                        storico_soap, storico_codici = self._parse_storico_longitudinale_continuita(
                            paziente_id, colloquio_id
                        )
                        soap_analysis = applica_continuita_evolutiva(
                            soap_analysis,
                            soap_prev_evo,
                            codici_correnti=codici_icd,
                            codici_precedenti=codici_prev_evo,
                            storico_soap=storico_soap,
                            storico_codici=storico_codici,
                        )
                except Exception:
                    pass

            if isinstance(soap_analysis, dict):
                try:
                    from core.soap_evolution_assessment import integra_evoluzione_seduta_in_assessment

                    ae = soap_analysis.get("analisi_evolutiva")
                    soap_analysis = integra_evoluzione_seduta_in_assessment(
                        soap_analysis, ae if isinstance(ae, dict) else None
                    )
                except Exception:
                    pass

            # Continuità consapevole delle negazioni (comorbidità negate dal paziente).
            # Skip su persist operatore: non droppare voci già intenzionali in griglia.
            if not skip_baseline_carry_forward:
                try:
                    from core.comorbidita_negate import applica_filtro_negazioni

                    _testo_src = self._fetch_testo_colloquio_sorgente(colloquio_id)
                    if _testo_src:
                        _testo_base = self._fetch_testo_colloquio_baseline(
                            paziente_id, colloquio_id
                        )
                        soap_analysis, codici_icd, _neg = applica_filtro_negazioni(
                            soap_analysis,
                            codici_icd,
                            _testo_src,
                            _testo_base,
                            db=self.db,
                            paziente_id=paziente_id,
                        )
                except Exception:
                    pass

            # SCC colonna DB: preferisci sempre il valore ricalcolato sul payload finale
            # (assessment dopo carry-forward codici / arricchisci_assessment_metriche).
            # Il parametro score_complessita del caller è spesso calcolato PRIMA (es. codici=2
            # su browser_grezzo) e altrimenti lascia la colonna stale rispetto a assessment.scc.
            if isinstance(soap_analysis, dict):
                ass_sc = soap_analysis.get("assessment")
                fresh_scc = None
                if isinstance(ass_sc, dict):
                    fresh_scc = ass_sc.get("scc")
                    if fresh_scc is None:
                        fresh_scc = ass_sc.get("score_complessita")
                if fresh_scc is None:
                    fresh_scc = soap_analysis.get("score_complessita")
                if fresh_scc is not None:
                    score_complessita = fresh_scc
                elif score_complessita is None:
                    pass  # keep None
            # else: keep caller score_complessita if soap non dict

            # Estrai il valore numerico se è un dizionario
            if isinstance(score_complessita, dict):
                score_value = score_complessita.get('score_totale', 0)
            elif isinstance(score_complessita, (int, float)):
                score_value = float(score_complessita)
            else:
                score_value = None
            
            if score_value is not None:
                try:
                    # SCC intero: meno «saltelli» visivi tra una rianalisi e l'altra (stessa scala 0–100).
                    score_value = float(round(float(score_value)))
                except (TypeError, ValueError):
                    score_value = None

            if isinstance(soap_analysis, dict) and score_value is not None:
                try:
                    from core.soap_scc_consistency import normalize_soap_language_by_scc

                    soap_analysis = normalize_soap_language_by_scc(soap_analysis, score_value)
                except Exception:
                    pass
                # Allinea assessment al valore persistito (evita 43 in colonna vs 56.5 in JSON).
                try:
                    ass_out = soap_analysis.get("assessment")
                    if not isinstance(ass_out, dict):
                        ass_out = {}
                        soap_analysis["assessment"] = ass_out
                    ass_out["scc"] = score_value
                    ass_out["score_complessita"] = score_value
                except Exception:
                    pass

            # Path A hybrid: assessment/step1 sync can re-inject inventiva P /
            # exam-cmd O after master primary seal — re-apply grezzo writers last.
            if isinstance(soap_analysis, dict):
                try:
                    from core.soap_phased_pipeline import (
                        soap_is_path_a,
                        write_path_a_o_p_primary_da_grezzo,
                    )

                    if soap_is_path_a(soap_analysis):
                        g = str(
                            soap_analysis.get("_trascrizione_riferimento") or ""
                        )
                        if len(g) < 80 and colloquio_id:
                            try:
                                from core.anamnesi_remota_estrazione import (
                                    carica_transcript_grezzo_da_db,
                                )

                                g = str(
                                    carica_transcript_grezzo_da_db(
                                        self.db, colloquio_id
                                    )
                                    or ""
                                )
                            except Exception:
                                pass
                        if len(g) >= 80:
                            soap_analysis = write_path_a_o_p_primary_da_grezzo(
                                soap_analysis, grezzo=g, late=True
                            )
                except Exception:
                    pass

            # Converti in JSON
            analisi_soap_json = json.dumps(soap_analysis) if soap_analysis else None
            codici_icd_json = json.dumps(codici_icd) if codici_icd else None
            
            # 🟢 VERIFICA SE ESISTE GIA' UN'ANALISI PER QUESTO COLLOQUIO
            cursor.execute('''
                SELECT id FROM analisi WHERE colloquio_id = ?
            ''', (colloquio_id,))
            
            analisi_esistente = cursor.fetchone()
            
            if analisi_esistente:
                # 🟢 AGGIORNA ANALISI ESISTENTE
                analisi_id = analisi_esistente[0]
                
                # ✅ CRITICO: Se l'analisi viene modificata, resetta SEMPRE la validazione
                # Questo assicura che ogni modifica richieda una nuova validazione
                # Verifica prima se era validata per log
                era_validata_prima = False
                if "validato_da_user_id" in analisi_cols:
                    cursor.execute(
                        "SELECT validato_da_user_id FROM analisi WHERE id = ?",
                        (analisi_id,),
                    )
                    risultato_validazione = cursor.fetchone()
                    era_validata_prima = (
                        risultato_validazione and risultato_validazione[0] is not None
                    )
                
                # Aggiorna con score_complessita se disponibile
                _has_validazione_cols = (
                    "validato_da_user_id" in analisi_cols
                    and "data_validazione" in analisi_cols
                )
                if score_value is not None:
                    if _has_validazione_cols:
                        cursor.execute('''
                            UPDATE analisi 
                            SET analisi_soap = ?, 
                                codici_icd = ?, 
                                score_complessita = ?,
                                data_analisi = CURRENT_TIMESTAMP,
                                versione_analisi = COALESCE(versione_analisi, 0) + 1,
                                validato_da_user_id = NULL,
                                data_validazione = NULL
                            WHERE id = ?
                        ''', (analisi_soap_json, codici_icd_json, score_value, analisi_id))
                    else:
                        cursor.execute('''
                            UPDATE analisi 
                            SET analisi_soap = ?, 
                                codici_icd = ?, 
                                score_complessita = ?,
                                data_analisi = CURRENT_TIMESTAMP,
                                versione_analisi = COALESCE(versione_analisi, 0) + 1
                            WHERE id = ?
                        ''', (analisi_soap_json, codici_icd_json, score_value, analisi_id))
                else:
                    if _has_validazione_cols:
                        cursor.execute('''
                            UPDATE analisi 
                            SET analisi_soap = ?, 
                                codici_icd = ?, 
                                data_analisi = CURRENT_TIMESTAMP,
                                versione_analisi = COALESCE(versione_analisi, 0) + 1,
                                validato_da_user_id = NULL,
                                data_validazione = NULL
                            WHERE id = ?
                        ''', (analisi_soap_json, codici_icd_json, analisi_id))
                    else:
                        cursor.execute('''
                            UPDATE analisi 
                            SET analisi_soap = ?, 
                                codici_icd = ?, 
                                data_analisi = CURRENT_TIMESTAMP,
                                versione_analisi = COALESCE(versione_analisi, 0) + 1
                            WHERE id = ?
                        ''', (analisi_soap_json, codici_icd_json, analisi_id))
                
                # Verifica che il reset sia avvenuto
                validazione_resettata = True
                if "validato_da_user_id" in analisi_cols:
                    cursor.execute(
                        "SELECT validato_da_user_id FROM analisi WHERE id = ?",
                        (analisi_id,),
                    )
                    risultato_dopo = cursor.fetchone()
                    validazione_resettata = (
                        risultato_dopo and risultato_dopo[0] is None
                    )
                
                print(f"[OK] Analisi esistente aggiornata (ID: {analisi_id}, Colloquio: {colloquio_id})")
                if score_value is not None:
                    print(f"   [OK] Score Complessità Clinica (SCC) salvato: {score_value}")
                if era_validata_prima:
                    print(f"   [OK] Validazione era presente - RESETTATA: {validazione_resettata}")
                else:
                    print(f"   [INFO] Analisi non era validata")
                _invalida_cache_analisi_paziente(paziente_id)
                _invalida_cache_analisi_by_id(analisi_id)
            else:
                # 🟢 CREA NUOVA ANALISI
                if score_value is not None:
                    cursor.execute('''
                        INSERT INTO analisi 
                        (paziente_id, colloquio_id, analisi_soap, codici_icd, modello_utilizzato, data_analisi, score_complessita)
                        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
                    ''', (paziente_id, colloquio_id, analisi_soap_json, codici_icd_json, 'Gemini AI', score_value))
                else:
                    cursor.execute('''
                        INSERT INTO analisi 
                        (paziente_id, colloquio_id, analisi_soap, codici_icd, modello_utilizzato, data_analisi)
                        VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ''', (paziente_id, colloquio_id, analisi_soap_json, codici_icd_json, 'Gemini AI'))
                
                analisi_id = cursor.lastrowid
                # Evita UnicodeEncodeError su console Windows (cp1252)
                print(f"[OK] Nuova analisi creata (ID: {analisi_id}, Colloquio: {colloquio_id})")
                if score_value is not None:
                    print(f"   [OK] Score Complessità Clinica (SCC) salvato: {score_value}")
                _invalida_cache_analisi_paziente(paziente_id)
                _invalida_cache_analisi_by_id(analisi_id)
            
            if has_clinical_source_col and clinical_source_blob is not None:
                if analisi_esistente:
                    try:
                        cursor.execute(
                            "SELECT clinical_source_json FROM analisi WHERE id = ?",
                            (analisi_id,),
                        )
                        _row_cs = cursor.fetchone()
                        _old_cs = None
                        if _row_cs and _row_cs[0]:
                            _raw_cs = _row_cs[0]
                            if isinstance(_raw_cs, str):
                                _old_cs = json.loads(_raw_cs)
                            elif isinstance(_raw_cs, dict):
                                _old_cs = _raw_cs
                        if isinstance(_old_cs, dict):
                            from core.cmr_supervisione import (
                                merge_clinical_source_preservando_cmr_supervisionato,
                            )

                            _new_cs = json.loads(clinical_source_blob)
                            clinical_source_blob = json.dumps(
                                merge_clinical_source_preservando_cmr_supervisionato(
                                    _new_cs, _old_cs
                                ),
                                ensure_ascii=False,
                            )
                    except Exception:
                        pass
                cursor.execute(
                    "UPDATE analisi SET clinical_source_json = ? WHERE id = ?",
                    (clinical_source_blob, analisi_id),
                )

            conn.commit()
            # Always re-stamp colloqui.data_analisi after DELETE→NEW / persist.
            # Delete clears it; forensic restore / salva alone historically left NULL
            # and broke evolutivo history lookup (cid 153 / 588 batch).
            try:
                self.sync_colloqui_data_analisi_da_analisi(colloquio_id)
            except Exception as e_sync:
                print(
                    f"[WARN] sync colloqui.data_analisi dopo salva analisi "
                    f"fallito (colloquio={colloquio_id}): {e_sync}"
                )
            self._aggiorna_master_cache_dopo_commit(paziente_id, soap_analysis, codici_icd, analisi_id, colloquio_id)
            if isinstance(clinical_source_json, dict):
                try:
                    from core.lateralita_chiarimenti_anamnesi import (
                        ensure_step1_lateralita_da_clinical_source,
                    )

                    ensure_step1_lateralita_da_clinical_source(
                        self.db,
                        colloquio_id,
                        clinical_source_json,
                        paziente_id=paziente_id,
                    )
                except Exception:
                    pass
            return analisi_id

    def sync_colloqui_data_analisi_da_analisi(self, colloquio_id) -> bool:
        """
        Set ``colloqui.data_analisi`` from the restored/current analisi row.

        Prefer the analisi row's ``data_analisi``; fall back to now if missing.
        Safe to call after forensic DELETE→INSERT restore.
        """
        if not colloquio_id:
            return False
        from models.colloqui import ColloquioModel

        data_from_analisi = None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT data_analisi FROM analisi
                WHERE colloquio_id = ?
                ORDER BY id DESC
                LIMIT 1
                """,
                (colloquio_id,),
            )
            row = cursor.fetchone()
            if row and row[0]:
                data_from_analisi = row[0]
        colloquio_model = ColloquioModel(self.db)
        return bool(
            colloquio_model.aggiorna_data_analisi(
                colloquio_id, data_analisi=data_from_analisi
            )
        )

    def delete_analisi_by_colloquio_id(self, colloquio_id):
        """Elimina tutte le analisi associate a un colloquio e resetta data_analisi"""
        return self.elimina_analisi_per_colloquio(colloquio_id)
    def get_analisi_paziente(self, paziente_id):
        """Recupera tutte le analisi di un paziente"""
        # ✅ CORREZIONE CRITICA: Verifica che paziente_id sia valido
        if not paziente_id or paziente_id == '':
            return []
        
        # Cache manuale nel session_state per evitare problemi con @st.cache_data su metodi di istanza
        cache_key = f'analisi_{paziente_id}'
        cache_time_key = f'{cache_key}_time'
        import time
        
        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            # ✅ CORREZIONE: Verifica che la cache sia per il paziente corretto
            cached_data = st.session_state[cache_key]
            if cached_data and isinstance(cached_data, list) and len(cached_data) > 0:
                # Verifica che il primo elemento della cache sia per il paziente corretto
                first_item = cached_data[0]
                if isinstance(first_item, dict) and first_item.get('paziente_id') != paziente_id:
                    # Cache errata - invalida e ricarica
                    del st.session_state[cache_key]
                    del st.session_state[cache_time_key]
                elif time.time() - cache_time < 60:  # Cache 60 secondi
                    return cached_data
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            # Ordine: la prima riga (analisi_list[0]) è l'ultima per data_analisi.
            # Attenzione: questa "ultima" non è scelta dall'utente in pagina: è solo la riga con
            # data_analisi più recente in DB. Se in SOAP l'utente sta guardando un altro colloquio,
            # le metriche che usano solo analisi_list[0] mostrerebbero dati di un'altra analisi (non visibile).
            cursor.execute('''
                SELECT a.*, c.data_colloquio AS data_colloquio
                FROM analisi a
                LEFT JOIN colloqui c ON c.id = a.colloquio_id
                WHERE a.paziente_id = ?
                ORDER BY a.data_analisi DESC, a.id DESC
            ''', (paziente_id,))
            rows = cursor.fetchall()
            
            analisi_list = []
            for row in rows:
                analisi_dict = _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))
                analisi_list.append(analisi_dict)
            
            # Salva in cache
            st.session_state[cache_key] = analisi_list
            st.session_state[cache_time_key] = time.time()
            return analisi_list

    def get_analisi_paziente_per_timeline(self, paziente_id):
        """
        Caricamento leggero per Timeline clinica: solo id/date/SOAP (no clinical_source,
        no codici idratati). Usare al posto di get_analisi_paziente all'apertura timeline.
        """
        import time

        if not paziente_id:
            return []
        cache_key = f"analisi_timeline_{paziente_id}"
        cache_time_key = f"{cache_key}_time"
        if cache_key in st.session_state:
            cache_time = st.session_state.get(cache_time_key, 0)
            if time.time() - cache_time < 60:
                return st.session_state[cache_key]

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT a.id, a.paziente_id, a.colloquio_id, a.data_analisi, a.analisi_soap,
                       c.data_colloquio AS data_colloquio, c.tipo_colloquio AS tipo_colloquio
                FROM analisi a
                LEFT JOIN colloqui c ON c.id = a.colloquio_id
                WHERE a.paziente_id = ?
                ORDER BY a.data_analisi DESC, a.id DESC
                """,
                (paziente_id,),
            )
            rows = cursor.fetchall()
            cols = [d[0] for d in (cursor.description or [])]
            analisi_list = []
            for row in rows:
                d = dict(zip(cols, row)) if cols else {}
                soap = d.get("analisi_soap")
                if isinstance(soap, str) and soap.strip():
                    try:
                        d["analisi_soap"] = json.loads(soap)
                    except Exception:
                        d["analisi_soap"] = {}
                elif not isinstance(soap, dict):
                    d["analisi_soap"] = {}
                analisi_list.append(d)

            st.session_state[cache_key] = analisi_list
            st.session_state[cache_time_key] = time.time()
            return analisi_list

    def _data_colloquio_per_id(self, colloquio_id) -> str | None:
        """Data colloquio (ISO/display) per filtrare visite cronologicamente precedenti."""
        if colloquio_id is None or colloquio_id == "":
            return None
        try:
            with self.db.get_connection() as conn:
                row = conn.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id,),
                ).fetchone()
            return row[0] if row and row[0] else None
        except Exception:
            return None

    def get_ultima_analisi_precedente(self, paziente_id, colloquio_id_escluso):
        """
        Ultima analisi del paziente su un **colloquio cronologicamente precedente**
        al corrente (``data_colloquio``), non l'ultima analisi salvata in assoluto.

        Evita contaminazione cross-visita quando si (ri)analizza una seduta vecchia
        mentre esistono analisi di colloqui successivi già processati.
        """
        if not paziente_id or colloquio_id_escluso is None or colloquio_id_escluso == "":
            return None
        data_corrente = self._data_colloquio_per_id(colloquio_id_escluso)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if data_corrente:
                cursor.execute(
                    """
                    SELECT a.*
                    FROM analisi a
                    JOIN colloqui c ON c.id = a.colloquio_id
                    WHERE a.paziente_id = ? AND a.colloquio_id != ?
                      AND c.data_colloquio < ?
                    ORDER BY c.data_colloquio DESC, a.data_analisi DESC, a.id DESC
                    LIMIT 1
                    """,
                    (paziente_id, colloquio_id_escluso, data_corrente),
                )
            else:
                cursor.execute(
                    """
                    SELECT * FROM analisi
                    WHERE paziente_id = ? AND colloquio_id != ?
                    ORDER BY data_analisi DESC, id DESC
                    LIMIT 1
                    """,
                    (paziente_id, colloquio_id_escluso),
                )
            row = cursor.fetchone()
            if not row:
                return None
            return _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))

    def get_ultima_analisi_per_colloquio(self, colloquio_id):
        """
        Ultima riga `analisi` per lo stesso colloquio (re-analisi della stessa seduta).
        Ordine: data_analisi DESC, id DESC. Senza cache Streamlit.
        """
        if colloquio_id is None or colloquio_id == "":
            return None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM analisi
                WHERE colloquio_id = ?
                ORDER BY data_analisi DESC, id DESC
                LIMIT 1
                """,
                (colloquio_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))

    def get_analisi_by_paziente(self, paziente_id):
        """Metodo alternativo per compatibilità con dashboard"""
        return self.get_analisi_paziente(paziente_id)
    
    def get_analisi_per_ptf_analysis(self, paziente_id):
        """Recupera le analisi per PTF Analysis ORDINATE PER DATA COLLOQUIO"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT a.*, c.data_colloquio 
                FROM analisi a 
                JOIN colloqui c ON a.colloquio_id = c.id 
                WHERE a.paziente_id = ? 
                ORDER BY c.data_colloquio DESC
            ''', (paziente_id,))
            
            rows = cursor.fetchall()
            
            analisi_list = []
            for row in rows:
                analisi_dict = _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))
                analisi_list.append(analisi_dict)
            
            return analisi_list
    
    def get_analisi_con_colloquio(self, paziente_id, limit=10):
        """Recupera analisi con dati colloquio per analisi evolutiva"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT 
                    a.*,
                    c.data_colloquio,
                    c.testo_colloquio,
                    c.tipo_colloquio
                FROM analisi a 
                JOIN colloqui c ON a.colloquio_id = c.id 
                WHERE a.paziente_id = ? 
                ORDER BY c.data_colloquio ASC
                LIMIT ?
            ''', (paziente_id, limit))
            
            rows = cursor.fetchall()
            
            analisi_list = []
            for row in rows:
                analisi_dict = _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))
                analisi_list.append(analisi_dict)
            
            return analisi_list
    
    def get_analisi_by_colloquio_id(self, colloquio_id):
        """Recupera l'analisi associata a un colloquio specifico - VERSIONE CORRETTA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT * FROM analisi 
                WHERE colloquio_id = ?
            ''', (colloquio_id,))
            
            rows = cursor.fetchall()  # Usa fetchall() invece di fetchone()
            
            if rows:
                analisi_list = []
                for row in rows:
                    analisi_dict = _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))
                    analisi_list.append(analisi_dict)
                
                return analisi_list  # ✅ Restituisci lista
            return []  # ✅ Restituisci lista vuota invece di None

    def analizza_colloquio_esistente(self, colloquio_id, operatore_id=None):
        """Esegue l'analisi SOAP su un colloquio già salvato"""
        try:
            # Recupera il colloquio
            from models.colloqui import ColloquioModel
            colloquio_model = ColloquioModel(self.db)
            colloquio = colloquio_model.get_colloquio_by_id(colloquio_id)
            
            if not colloquio:
                return {"errore": "Colloquio non trovato"}
            
            # Verifica che non abbia già un'analisi
            analisi_esistenti = self.get_analisi_by_colloquio_id(colloquio_id)
            if analisi_esistenti and len(analisi_esistenti) > 0:
                return {"errore": "Analisi già esistente per questo colloquio"}
            
            # Verifica che il colloquio abbia testo da analizzare
            testo_colloquio = colloquio.get('testo_colloquio', '')
            if not testo_colloquio or testo_colloquio.strip() == '':
                return {"errore": "Il colloquio non contiene testo da analizzare"}

            from reingegnerizzazione_v2.application.colloquio_analysis_service import (
                ColloquioAnalysisServiceV2,
            )
            from core.api_key_manager import APIKeyManager
            from services.analysis_service import AnalysisService
            from services.gemini_service import GeminiService
            from services.who_service import WHOService

            testo_per_analisi = ColloquioAnalysisServiceV2.compose_testo_per_analisi(
                testo_colloquio,
                colloquio.get("note_operatore"),
            )
            api_key = APIKeyManager.get_gemini_api_key()
            if not api_key:
                return {"errore": "API key Gemini non configurata (impossibile eseguire l'analisi)"}

            gemini_service = GeminiService(colloquio_model=colloquio_model, analisi_model=self)
            who_service = WHOService(db_manager=self.db)
            from models.tart import TartModel

            tart_model = TartModel(self.db)
            analysis_service = AnalysisService(
                gemini_service, who_service, tart_model=tart_model
            )

            mc = colloquio.get("modalita_classificazione") or "standard"
            modalita_class = mc.strip().lower() if isinstance(mc, str) and mc.strip() else "standard"
            tipo_rilev = (
                colloquio.get("tipo_rilevazione_anatomica")
                or "PTF,Disfunzione_Somatica,Trigger_Point"
            )

            from reingegnerizzazione_v2.ui.analysis_params import decidi_modalita_analisi_per_paziente

            _profilo_json = colloquio.get("profilo_percorso_json")
            modalita = decidi_modalita_analisi_per_paziente(
                self.db,
                colloquio["paziente_id"],
                colloquio_id,
                profilo_percorso_json=_profilo_json,
            )

            risultato_analisi = analysis_service.analizza_colloquio_completo(
                testo_per_analisi,
                colloquio["paziente_id"],
                api_key,
                modalita=modalita,
                colloquio_id=colloquio_id,
                modalita_classificazione=modalita_class,
                tipo_rilevazione_anatomica=tipo_rilev,
                profilo_percorso_json=_profilo_json,
            )

            if not risultato_analisi.get("successo"):
                errs = risultato_analisi.get("errori") or []
                return {
                    "errore": "; ".join(errs) if errs else "Analisi non completata",
                }
            if not risultato_analisi.get("analisi_soap"):
                return {"errore": "Analisi completata senza SOAP valida"}

            analisi_id = self.salva_analisi_colloquio(
                colloquio_id,
                colloquio["paziente_id"],
                risultato_analisi.get("analisi_soap", {}),
                risultato_analisi.get("codici_icd", []),
                risultato_analisi.get("tempo_impiegato", 0),
                risultato_analisi.get("score_complessita"),
                clinical_source_json=risultato_analisi.get("clinical_source_json"),
            )
            colloquio_model.aggiorna_data_analisi(colloquio_id)
            
            return {
                "successo": True,
                "analisi_id": analisi_id,
                "messaggio": "Analisi SOAP completata con successo",
                "data_analisi": datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            
        except Exception as e:
            return {"errore": f"Errore durante l'analisi del colloquio: {str(e)}"}
        
    def get_analisi_by_id(self, analisi_id):
        """Recupera un'analisi specifica per ID.

        Cache in session_state (60s) per evitare N query identiche nello stesso
        flusso SOAP (dettaglio, validazione, CMR, sezione S). Restituisce sempre
        una deepcopy così i caller possono mutare il dict senza sporcare la cache.
        Invalidare con ``_invalida_cache_analisi_by_id`` / update / delete.
        """
        import copy
        import time

        if analisi_id is None or analisi_id == '':
            return None

        cache_key = f'analisi_by_id_{analisi_id}'
        cache_time_key = f'{cache_key}_time'
        cached = st.session_state.get(cache_key)
        cache_time = st.session_state.get(cache_time_key, 0)
        if cached is not None and (time.time() - cache_time) < 60:
            return copy.deepcopy(cached)
        # Cache esplicita di miss (None) assente: un id inesistente non va cacheato a lungo

        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute('''
                SELECT * FROM analisi 
                WHERE id = ?
            ''', (analisi_id,))

            row = cursor.fetchone()
            if not row:
                return None
            result = _idrata_campi_json_analisi(_dict_da_cursor_row(cursor, row))
            st.session_state[cache_key] = result
            st.session_state[cache_time_key] = time.time()
            return copy.deepcopy(result)
        
    @staticmethod
    def _pulisci_artefatti_derivati_analisi_su_cursor(cursor, colloquio_id) -> None:
        """
        Rimuove dal DB tutto ciò che l'analisi ha prodotto sul colloquio
        (oltre alla riga ``analisi`` e allo Step 1 gestiti dal chiamante).

        Chiamare solo quando non restano analisi per ``colloquio_id``.
        """
        if colloquio_id is None or cursor is None:
            return
        cid = (colloquio_id,)
        for sql in (
            "DELETE FROM termini_nuovi_da_revisione WHERE colloquio_id = ?",
            "DELETE FROM tart_rilevazioni WHERE colloquio_id = ?",
            "DELETE FROM tracciamento_evolutivo WHERE colloquio_id = ?",
        ):
            try:
                cursor.execute(sql, cid)
            except Exception:
                # Tabella assente / schema legacy: non bloccare l'eliminazione analisi
                pass

    def elimina_analisi(self, analisi_id):
        """Elimina un'analisi specifica e resetta data_analisi se non ci sono altre analisi per quel colloquio"""
        try:
            paziente_id = None
            colloquio_id = None
            altre_analisi = 1
            risultato = None
            fatti_soap: list = []
            soap_pre = None
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # ✅ PRIMA recupera colloquio_id, paziente_id e SOAP (prima di eliminarla!)
                cursor.execute(
                    'SELECT colloquio_id, paziente_id, analisi_soap FROM analisi WHERE id = ?',
                    (analisi_id,),
                )
                risultato = cursor.fetchone()
                if risultato:
                    paziente_id = risultato[1]
                    soap_raw = risultato[2] if len(risultato) > 2 else None
                    if isinstance(soap_raw, str) and soap_raw.strip():
                        try:
                            soap_pre = json.loads(soap_raw)
                        except Exception:
                            soap_pre = None
                    elif isinstance(soap_raw, dict):
                        soap_pre = soap_raw
                
                if risultato and risultato[0]:
                    colloquio_id = risultato[0]
                    
                    # ✅ POI elimina l'analisi
                    cursor.execute('DELETE FROM analisi WHERE id = ?', (analisi_id,))
                    rows_deleted = cursor.rowcount
                    
                    # ✅ INFINE verifica se ci sono altre analisi per questo colloquio
                    cursor.execute('SELECT COUNT(*) FROM analisi WHERE colloquio_id = ?', (colloquio_id,))
                    altre_analisi = cursor.fetchone()[0]
                    
                    # ✅ Se non ci sono altre analisi, resetta data_analisi e gli artefatti Step 1
                    # nella STESSA transazione del DELETE (evita "database is locked" con Streamlit
                    # quando il reset apriva una seconda connessione dopo il commit).
                    # Lo Step 1 vive sul colloquio, non sull'analisi: senza azzerarlo riappare.
                    if altre_analisi == 0:
                        from models.colloqui import ColloquioModel

                        ColloquioModel(self.db).apply_reset_step1_dopo_elimina_analisi_on_cursor(
                            cursor, colloquio_id
                        )
                        print(f"[OK] Eliminata analisi {analisi_id} per colloquio {colloquio_id}")
                        print(f"[OK] Reset Step 1/cache colloquio {colloquio_id} (stessa transazione)")
                    else:
                        print(f"[OK] Eliminata analisi {analisi_id} per colloquio {colloquio_id} ({altre_analisi} analisi rimanenti)")
                else:
                    # Se non c'è colloquio_id, elimina comunque l'analisi
                    cursor.execute('DELETE FROM analisi WHERE id = ?', (analisi_id,))
                    print(f"[OK] Eliminata analisi {analisi_id} (senza colloquio_id associato)")
                    colloquio_id = None
                    altre_analisi = 1

                # Artefatti derivati (TART/DS/TP, termini, tracciamento): solo se non restano analisi
                if colloquio_id is not None and altre_analisi == 0:
                    self._pulisci_artefatti_derivati_analisi_su_cursor(cursor, colloquio_id)

                # Same-TX belt: if this was the patient's last analysis, clear Core /
                # anamnesi_persistente before commit so a reanalysis cannot read stale APR.
                if paziente_id is not None:
                    try:
                        cursor.execute(
                            "SELECT COUNT(*) FROM analisi WHERE paziente_id = ?",
                            (paziente_id,),
                        )
                        n_paz = int(cursor.fetchone()[0] or 0)
                        if n_paz == 0:
                            try:
                                cursor.execute(
                                    "UPDATE pazienti SET core_anamnesi_json = NULL, "
                                    "anamnesi_persistente = NULL WHERE id = ?",
                                    (paziente_id,),
                                )
                            except Exception:
                                # Schema legacy senza colonne: non bloccare il DELETE.
                                pass
                    except Exception:
                        pass

                conn.commit()

            if risultato and risultato[0] and altre_analisi == 0 and paziente_id is not None:
                try:
                    from models.colloqui import ColloquioModel

                    ColloquioModel.invalidate_colloqui_list_cache(paziente_id)
                except Exception:
                    pass

            if soap_pre is not None:
                try:
                    from core.anamnesi_master_core import estrai_fatti_da_soap

                    fatti_soap = estrai_fatti_da_soap(soap_pre)
                except Exception:
                    fatti_soap = []

            # Repository anamnesi + eventuale svuotamento se non restano analisi sul paziente
            if paziente_id is not None:
                try:
                    from core.anamnesi_master_core import pulisci_repository_dopo_elimina_analisi
                    from models.colloqui import ColloquioModel

                    info = pulisci_repository_dopo_elimina_analisi(
                        self.db,
                        str(paziente_id),
                        analisi_ids=[analisi_id],
                        fatti_per_analisi={analisi_id: fatti_soap, str(analisi_id): fatti_soap},
                    )
                    if info.get("rimossi"):
                        print(
                            f"[OK] Rimosse {info['rimossi']} voci repository anamnesi da analisi {analisi_id}"
                        )
                    if info.get("svuotato"):
                        ColloquioModel(self.db).reset_step1_tutti_colloqui_paziente(paziente_id)
                        print(
                            f"[OK] Nessuna analisi residua: svuotato Core Anamnesi e Step 1 per paziente {paziente_id}"
                        )
                except Exception as e:
                    print(
                        f"[WARN] pulisci_repository_dopo_elimina_analisi "
                        f"analisi {analisi_id}: {e}"
                    )

            _invalida_cache_analisi_paziente(paziente_id)
            _invalida_cache_analisi_by_id(analisi_id)
            
            return True
            
        except Exception as e:
            print(f"Errore nell'eliminazione analisi {analisi_id}: {e}")
            return False

    def elimina_analisi_per_colloquio(self, colloquio_id):
        """Elimina tutte le analisi associate a un colloquio specifico e resetta data_analisi"""
        try:
            paziente_id = None
            analisi_ids = []
            fatti_map: dict = {}
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT paziente_id FROM colloqui WHERE id = ?', (colloquio_id,))
                row = cursor.fetchone()
                if row:
                    paziente_id = row[0]

                cursor.execute(
                    'SELECT id, analisi_soap FROM analisi WHERE colloquio_id = ?',
                    (colloquio_id,),
                )
                for r in cursor.fetchall() or []:
                    aid = r[0]
                    analisi_ids.append(aid)
                    soap_raw = r[1] if len(r) > 1 else None
                    soap_obj = None
                    if isinstance(soap_raw, str) and soap_raw.strip():
                        try:
                            soap_obj = json.loads(soap_raw)
                        except Exception:
                            soap_obj = None
                    elif isinstance(soap_raw, dict):
                        soap_obj = soap_raw
                    if soap_obj is not None:
                        try:
                            from core.anamnesi_master_core import estrai_fatti_da_soap

                            fatti_map[aid] = estrai_fatti_da_soap(soap_obj)
                            fatti_map[str(aid)] = fatti_map[aid]
                        except Exception:
                            pass
                
                # ✅ PRIMA elimina le analisi
                cursor.execute('''
                    DELETE FROM analisi 
                    WHERE colloquio_id = ?
                ''', (colloquio_id,))
                
                rows_deleted = cursor.rowcount
                self._pulisci_artefatti_derivati_analisi_su_cursor(cursor, colloquio_id)

                from models.colloqui import ColloquioModel

                ColloquioModel(self.db).apply_reset_step1_dopo_elimina_analisi_on_cursor(
                    cursor, colloquio_id
                )
                conn.commit()

            from models.colloqui import ColloquioModel

            try:
                ColloquioModel.invalidate_colloqui_list_cache(paziente_id)
            except Exception:
                pass

            if paziente_id is not None and analisi_ids:
                try:
                    from core.anamnesi_master_core import pulisci_repository_dopo_elimina_analisi

                    info = pulisci_repository_dopo_elimina_analisi(
                        self.db,
                        str(paziente_id),
                        analisi_ids=analisi_ids,
                        fatti_per_analisi=fatti_map,
                    )
                    if info.get("svuotato"):
                        ColloquioModel(self.db).reset_step1_tutti_colloqui_paziente(paziente_id)
                except Exception:
                    pass
            _invalida_cache_analisi_paziente(paziente_id)
            print(f"[OK] Eliminate {rows_deleted} analisi per colloquio {colloquio_id}")
            print(f"[OK] Reset Step 1/cache colloquio {colloquio_id}")
            return rows_deleted
                
        except Exception as e:
            print(f"[ERROR] Errore eliminazione analisi per colloquio {colloquio_id}: {e}")
            import traceback
            traceback.print_exc()
            return 0
    
    def salva_codici_modificati(self, analisi_id, codici_confermati):
        """Salva i codici ICD/ICF modificati dall'utente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE analisi 
                    SET codici_icd = ?
                    WHERE id = ?
                ''', (json.dumps(codici_confermati), analisi_id))
                
                conn.commit()
                
                print(f"[OK] Codici aggiornati per analisi {analisi_id}")
                return True
        except Exception as e:
            print(f"[ERROR] Errore salvataggio codici: {e}")
            return False
    
    def update_analisi(
        self,
        analisi_id,
        analisi_soap=None,
        codici_icd=None,
        *,
        clinical_source_json=None,
        reset_validazione: bool = True,
        skip_ricalcola_assessment: bool = False,
        skip_allinea_codici_subjective: bool = False,
        preserva_codici_operatore: bool = False,
    ):
        """Aggiorna i dati di un'analisi esistente.

        ``preserva_codici_operatore``: salvataggio griglia/Smart — non droppare né
        riscrivere la lista codici (come ``skip_baseline_carry_forward`` su
        ``salva_analisi_colloquio``). A può aggiornarsi dai codici; la lista resta
        quella intenzionale dell'operatore.
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()

                # Quando cambiano i codici ICD (es. finalizzati in «Codici & VAS»), ri-deriva la
                # sezione A dagli stessi codici — coerente col primo salvataggio e merge-safe:
                # apply_assessment_da_codici preserva i problemi pregressi nei follow-up.
                if codici_icd is not None:
                    try:
                        _codici_list = codici_icd
                        if isinstance(_codici_list, str):
                            _codici_list = json.loads(_codici_list)
                        if not isinstance(_codici_list, list):
                            _codici_list = []
                        # Snapshot operatore: autorità lista (VAS/lato/codice/elimina).
                        _codici_operatore = [
                            dict(c) for c in _codici_list if isinstance(c, dict)
                        ]
                        _soap_for_a = analisi_soap
                        if isinstance(_soap_for_a, str):
                            _soap_for_a = json.loads(_soap_for_a)
                        _cid = None
                        _pid = None
                        cursor.execute(
                            'SELECT analisi_soap, colloquio_id, paziente_id FROM analisi WHERE id = ?',
                            (analisi_id,),
                        )
                        _row0 = cursor.fetchone()
                        if _row0:
                            _cid = _row0[1]
                            _pid = _row0[2]
                            if not isinstance(_soap_for_a, dict) and isinstance(_row0[0], str) and _row0[0].strip():
                                try:
                                    _soap_for_a = json.loads(_row0[0])
                                except Exception:
                                    _soap_for_a = None
                        if isinstance(_soap_for_a, dict) and _codici_list:
                            _soap_for_a, _codici_list = self._applica_assessment_da_codici_pre_persist(
                                _soap_for_a,
                                _codici_list,
                                colloquio_id=_cid,
                                paziente_id=_pid,
                            )
                            # Continuità evolutiva: aggancia i filoni alla visita precedente.
                            try:
                                from core.continuita_evolutiva import applica_continuita_evolutiva

                                _soap_prev_evo = self._fetch_soap_visita_precedente(_pid, _cid)
                                if not isinstance(_soap_prev_evo, dict):
                                    _soap_prev_evo = self._fetch_analisi_precedente_soap(_pid, _cid)
                                if isinstance(_soap_prev_evo, dict):
                                    _codici_prev_evo = self._fetch_codici_visita_precedente(_pid, _cid)
                                    _storico_soap, _storico_codici = (
                                        self._parse_storico_longitudinale_continuita(_pid, _cid)
                                    )
                                    _soap_for_a = applica_continuita_evolutiva(
                                        _soap_for_a,
                                        _soap_prev_evo,
                                        codici_correnti=(
                                            _codici_operatore
                                            if preserva_codici_operatore
                                            else _codici_list
                                        ),
                                        codici_precedenti=_codici_prev_evo,
                                        storico_soap=_storico_soap,
                                        storico_codici=_storico_codici,
                                    )
                            except Exception:
                                pass
                            # Continuità consapevole delle negazioni (comorbidità negate).
                            # Skip su persist operatore/Smart: non droppare voci già intenzionali.
                            if not preserva_codici_operatore:
                                try:
                                    from core.comorbidita_negate import applica_filtro_negazioni

                                    _testo_src = self._fetch_testo_colloquio_sorgente(_cid)
                                    if _testo_src:
                                        _testo_base = self._fetch_testo_colloquio_baseline(_pid, _cid)
                                        _soap_for_a, _codici_list, _neg = applica_filtro_negazioni(
                                            _soap_for_a,
                                            _codici_list,
                                            _testo_src,
                                            _testo_base,
                                            db=self.db,
                                            paziente_id=_pid,
                                        )
                                except Exception:
                                    pass
                            # A aggiornata → riscrivi anche il soap, anche se non era stato passato.
                            analisi_soap = _soap_for_a
                            if preserva_codici_operatore and _codici_operatore:
                                codici_icd = _codici_operatore
                                # Allinea copie SOAP alla lista operatore (no stale assessment.codici).
                                if isinstance(analisi_soap, dict):
                                    analisi_soap["classificazione_icd"] = _codici_operatore
                                    _ass = analisi_soap.get("assessment")
                                    if isinstance(_ass, dict):
                                        _ass = dict(_ass)
                                        _ass["codici"] = _codici_operatore
                                        analisi_soap["assessment"] = _ass
                            else:
                                codici_icd = _codici_list
                    except Exception:
                        pass

                # Costruisci la query UPDATE dinamicamente
                updates = []
                values = []
                
                if analisi_soap is not None:
                    analisi_soap = self._normalizza_soap_pre_update(analisi_id, analisi_soap)
                    try:
                        cursor.execute(
                            "SELECT colloquio_id, paziente_id FROM analisi WHERE id = ?",
                            (analisi_id,),
                        )
                        _lat_row = cursor.fetchone()
                    except Exception:
                        _lat_row = None
                    try:
                        from core.soap_to_step1_operatore import (
                            persist_step1_sync_da_soap_operatore,
                            soap_ha_lock_operatore,
                        )

                        if isinstance(analisi_soap, dict) and _lat_row and _lat_row[0]:
                            persist_step1_sync_da_soap_operatore(
                                self.db, _lat_row[0], analisi_soap
                            )
                            if soap_ha_lock_operatore(analisi_soap) and _lat_row[1]:
                                from core.anamnesi_master_core import (
                                    sincronizza_master_da_soap_operatore,
                                )

                                sincronizza_master_da_soap_operatore(
                                    self.db,
                                    _lat_row[1],
                                    analisi_soap,
                                    analisi_id=analisi_id,
                                )
                                try:
                                    from core.memoria_anamnestica_paziente import (
                                        aggiorna_memoria_da_soap,
                                    )

                                    aggiorna_memoria_da_soap(
                                        self.db, _lat_row[1], analisi_soap
                                    )
                                except Exception:
                                    pass
                    except Exception:
                        pass
                    if codici_icd is None:
                        # Modifiche Smart/report operatore: non riallineare A dai codici
                        # (altrimenti sintesi e scheda tornano al testo automatico).
                        _skip_allinea = bool(skip_allinea_codici_subjective)
                        if isinstance(analisi_soap, dict) and analisi_soap.get(
                            "_smart_report_edited"
                        ):
                            _skip_allinea = True
                        if not _skip_allinea:
                            try:
                                synced = self._allinea_codici_icd_dopo_modifica_subjective(
                                    analisi_id, analisi_soap
                                )
                                if synced is not None:
                                    analisi_soap, codici_icd = synced
                            except Exception:
                                pass
                    if not skip_ricalcola_assessment:
                        try:
                            analisi_soap = self._ricalcola_assessment_sezione_a(
                                analisi_id,
                                analisi_soap,
                                paziente_id=_lat_row[1] if _lat_row else None,
                                colloquio_id=_lat_row[0] if _lat_row else None,
                            )
                        except Exception:
                            pass
                    if _lat_row and _lat_row[0] and _lat_row[1]:
                        try:
                            from core.lateralita_chiarimenti_anamnesi import (
                                risolvi_chiarimenti_lateralita_da_soap_subjective,
                            )

                            risolvi_chiarimenti_lateralita_da_soap_subjective(
                                self.db,
                                colloquio_id=_lat_row[0],
                                paziente_id=_lat_row[1],
                                soap=analisi_soap,
                            )
                        except Exception:
                            pass
                    analisi_soap_json = json.dumps(analisi_soap) if not isinstance(analisi_soap, str) else analisi_soap
                    updates.append('analisi_soap = ?')
                    values.append(analisi_soap_json)
                
                if codici_icd is not None:
                    codici_icd_json = json.dumps(codici_icd) if not isinstance(codici_icd, str) else codici_icd
                    updates.append('codici_icd = ?')
                    values.append(codici_icd_json)

                if clinical_source_json is not None:
                    if isinstance(clinical_source_json, dict):
                        cs_blob = json.dumps(clinical_source_json, ensure_ascii=False)
                    elif isinstance(clinical_source_json, str) and clinical_source_json.strip():
                        cs_blob = clinical_source_json.strip()
                    else:
                        cs_blob = None
                    if cs_blob is not None:
                        updates.append('clinical_source_json = ?')
                        values.append(cs_blob)
                
                if not updates:
                    return False  # Nessun campo da aggiornare
                
                # Aggiungi sempre data_analisi e incrementa versione
                updates.append('data_analisi = CURRENT_TIMESTAMP')
                updates.append('versione_analisi = COALESCE(versione_analisi, 0) + 1')
                if reset_validazione and (analisi_soap is not None or codici_icd is not None):
                    updates.append('validato_da_user_id = NULL')
                    updates.append('data_validazione = NULL')
                
                values.append(analisi_id)
                
                query = f'''
                    UPDATE analisi 
                    SET {', '.join(updates)}
                    WHERE id = ?
                '''
                
                cursor.execute(query, tuple(values))
                conn.commit()
                
                # Invalida cache analisi paziente così la dashboard mostra subito PHS e metriche aggiornate
                cursor.execute(
                    'SELECT paziente_id, colloquio_id, codici_icd FROM analisi WHERE id = ?',
                    (analisi_id,),
                )
                row = cursor.fetchone()
                if row:
                    _invalida_cache_analisi_paziente(row[0])
                    _invalida_cache_analisi_by_id(analisi_id)
                    if analisi_soap is not None and row[0]:
                        _codici_cache = codici_icd
                        if _codici_cache is None and row[2]:
                            try:
                                _codici_cache = json.loads(row[2]) if isinstance(row[2], str) else row[2]
                            except Exception:
                                _codici_cache = []
                        _soap_cache = analisi_soap
                        if isinstance(_soap_cache, str):
                            try:
                                _soap_cache = json.loads(_soap_cache)
                            except Exception:
                                _soap_cache = None
                        if isinstance(_soap_cache, dict):
                            self._aggiorna_master_cache_dopo_commit(
                                row[0],
                                _soap_cache,
                                _codici_cache,
                                analisi_id,
                                colloquio_id=row[1],
                            )
                
                print(f"[OK] Analisi {analisi_id} aggiornata")
                return True
        except Exception as e:
            print(f"[ERROR] Errore aggiornamento analisi: {e}")
            import traceback
            traceback.print_exc()
            return False