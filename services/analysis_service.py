import streamlit as st
from core.streamlit_safe import st_code_safe
from features.red_flags import RedFlagDetector
from features.complexity_score import ComplexityScoreCalculator

class AnalysisService:
    """Servizio orchestratore per l'analisi clinica completa"""
    
    def __init__(self, gemini_service, who_service, hrv_model=None, tart_model=None):
        """Costruttore che accetta i servizi necessari"""
        self.gemini = gemini_service
        self.who = who_service
        self.hrv_model = hrv_model  # HRV model per integrazione nello score
        self.tart_model = tart_model  # TART model per salvataggio automatico parti anatomiche
        self.red_flag_detector = RedFlagDetector()
        self.complexity_calculator = ComplexityScoreCalculator()
    
    def analizza_colloquio_automatico(self, colloquio_id, paziente_id, testo_colloquio, api_key):
        """
        NUOVO METODO: Riconosce automaticamente il contesto e applica analisi appropriata
        """
        # 1. Riconoscimento automatico del contesto
        contesto = self._riconosci_contesto_automatico(testo_colloquio, paziente_id)
        
        # 2. Applica analisi appropriata
        if contesto == "primo_colloquio":
            return self.analizza_colloquio_completo(testo_colloquio, paziente_id, api_key, "intelligente")
        else:
            return self.analizza_colloquio_completo(testo_colloquio, paziente_id, api_key, "evolutiva")
    
    def _riconosci_contesto_automatico(self, testo_colloquio, paziente_id):
        """
        Riconosce automaticamente se è primo colloquio o evolutivo
        """
        # Controlla se esistono colloqui precedenti
        # Nota: colloquio_model verrà passato quando necessario
        try:
            # Questo verrà implementato quando abbiamo accesso al modello
            # Per ora usiamo un approccio basato sul testo
            colloqui_precedenti = []  # Placeholder
            
            if len(colloqui_precedenti) <= 1:
                return "primo_colloquio"
            
            # Analizza il testo per parole chiave di follow-up
            parole_followup = [
                "miglioramento", "peggioramento", "follow-up", "controllo", 
                "evoluzione", "progressi", "cambiamento", "persiste"
            ]
            
            testo_lower = testo_colloquio.lower()
            if any(parola in testo_lower for parola in parole_followup):
                return "colloquio_evolutivo"
            
            return "colloquio_evolutivo"  # Default evolutivo per sicurezza
        except:
            return "colloquio_evolutivo"  # Fallback
    
    def analizza_colloquio_completo(self, testo_colloquio, paziente_id, api_key, modalita="evolutiva", tart_model=None, colloquio_id=None, tipo_colloquio="Colloquio Anamnestico", modalita_classificazione="standard", tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point", modello_gemini=None, verifica_sintomi_profonda=False, bozza_soap=None, bozza_codici=None, focus_problema_n=None, frozen_step1_session=None, skip_persist_step1_pulito=False, solo_valutazione=False, tipo_seduta_percorso=None, profilo_percorso_json=None):
        """
        Esegue l'estrazione strutturata (ETL cognitivo via Gemini) e le euristiche locali; non sostituisce
        la validazione umana (SOP-003 in dashboard su `analisi` già persistita, ove il flusso applicativo lo richiede).

        Esegue l'analisi completa di un colloquio clinico con salvataggio automatico disfunzioni
        
        Args:
            tart_model: Se None, usa self.tart_model (se disponibile)
            tipo_colloquio: "Colloquio Anamnestico" o "Valutazione Palpatoria" - determina lo stato delle disfunzioni estratte
            modalita_classificazione: "standard" (ICD-11) o "sportiva" (OSIICS)
            tipo_rilevazione_anatomica: "PTF", "Disfunzione_Somatica", o "Trigger_Point" - determina come vengono salvate le parti anatomiche estratte
            solo_valutazione: se True, dopo Step 1 assembla la scheda Prescrizione (Step 2 dedicato)
            tipo_seduta_percorso / profilo_percorso_json: profilo UI; tipi ≠ inquadramento
                forzano evolutiva tipizzata (mai path NEW grezzo→SOAP).
        """
        # 🆕 Usa tart_model passato come parametro, altrimenti usa quello del costruttore
        import logging
        logger = logging.getLogger(__name__)
        
        tart_model_da_usare = tart_model if tart_model is not None else self.tart_model

        # Router parallelo per tipo seduta (NEW intatto; altri → evolutiva tipizzata).
        from core.analisi_tipo_seduta_router import (
            AnalisiPathKind,
            apply_route_to_modalita,
            guard_non_inquadramento_su_intelligente,
            resolve_analisi_route,
            resolve_tipo_da_colloquio_id,
            stub_analisi_result,
        )

        _tipo_resolved = None
        try:
            _tipo_resolved = resolve_tipo_da_colloquio_id(
                colloquio_id, gemini_service=self.gemini
            ) if tipo_seduta_percorso is None and profilo_percorso_json is None else None
        except Exception:
            _tipo_resolved = None
        _tipo_prec = None
        try:
            from core.percorso_clinico_profilo import deserializza_profilo_colloquio

            if colloquio_id and paziente_id and getattr(self.gemini, "colloquio_model", None):
                cols = self.gemini.colloquio_model.get_colloqui_paziente(paziente_id) or []
                others = [
                    c
                    for c in cols
                    if isinstance(c, dict) and c.get("id") != colloquio_id
                ]
                others.sort(
                    key=lambda c: str(c.get("data_colloquio") or ""), reverse=True
                )
                if others:
                    payload = deserializza_profilo_colloquio(
                        others[0].get("profilo_percorso_json")
                    )
                    if isinstance(payload, dict):
                        _tipo_prec = payload.get("tipo")
        except Exception:
            _tipo_prec = None
        _route = resolve_analisi_route(
            _tipo_resolved,
            tipo_seduta_percorso=tipo_seduta_percorso,
            profilo_percorso_json=profilo_percorso_json,
            tipo_seduta_precedente=_tipo_prec,
        )
        logger.info(
            "analisi_tipo_seduta_router path=%s tipo=%s handler=%s colloquio=%s",
            _route.path.value,
            _route.tipo,
            _route.handler_id,
            colloquio_id,
        )

        # Override resoconto clinico (gate UI → detector)
        _rc_sorg, _rc_prof = "auto", "auto"
        try:
            from core.resoconto_clinico import (
                applica_resoconto_override_da_profilo,
                clear_resoconto_override,
            )

            _payload_rc = profilo_percorso_json
            if _payload_rc is None and colloquio_id and getattr(self.gemini, "colloquio_model", None):
                try:
                    _coll_rc = self.gemini.colloquio_model.get_colloquio_by_id(colloquio_id)
                    if isinstance(_coll_rc, dict):
                        _payload_rc = _coll_rc.get("profilo_percorso_json")
                except Exception:
                    _payload_rc = None
            _rc_sorg, _rc_prof = applica_resoconto_override_da_profilo(_payload_rc)
            logger.info(
                "resoconto_clinico override sorgente=%s profilo=%s colloquio=%s",
                _rc_sorg,
                _rc_prof,
                colloquio_id,
            )
        except Exception:
            try:
                from core.resoconto_clinico import clear_resoconto_override

                clear_resoconto_override()
            except Exception:
                pass

        if _route.path != AnalisiPathKind.INQUADRAMENTO_BROWSER and not _route.implemented:
            try:
                from core.resoconto_clinico import clear_resoconto_override

                clear_resoconto_override()
            except Exception:
                pass
            return stub_analisi_result(_route)
        modalita = apply_route_to_modalita(_route, modalita)

        if modalita == "evolutiva" and paziente_id and colloquio_id:
            try:
                storia = self.gemini._genera_storia_clinica_paziente(
                    paziente_id, colloquio_id_da_escludere=colloquio_id
                )
                if storia.get("primo_colloquio"):
                    from core.analisi_tipo_seduta_router import (
                        allows_safe_inquadramento_senza_prior,
                        route_safe_inquadramento_fallback,
                    )

                    if allows_safe_inquadramento_senza_prior(_route):
                        # Colloquio 162-class: «nuovo motivo con storia» senza
                        # baseline analizzata → fallback NEW, no 3× HARD_FAIL mush.
                        logger.warning(
                            "Modalità evolutiva tipizzata (%s) senza colloquio "
                            "precedente analizzato (paziente=%s, colloquio=%s): "
                            "fallback inquadramento/intelligente sicuro",
                            getattr(_route, "tipo", None),
                            paziente_id,
                            colloquio_id,
                        )
                        _route = route_safe_inquadramento_fallback(_route)
                        modalita = "intelligente"
                    else:
                        logger.warning(
                            "Modalità evolutiva richiesta ma nessun colloquio "
                            "precedente analizzato (paziente=%s, colloquio=%s): "
                            "uso intelligente (guard tipizzato può bloccare)",
                            paziente_id,
                            colloquio_id,
                        )
                        modalita = "intelligente"
            except Exception as e:
                logger.warning("Verifica primo colloquio fallita (%s): proseguo con %s", e, modalita)

        _blocked = guard_non_inquadramento_su_intelligente(_route, modalita)
        if _blocked is not None:
            try:
                from core.resoconto_clinico import clear_resoconto_override

                clear_resoconto_override()
            except Exception:
                pass
            return _blocked
        
        risultati = {
            'successo': False,
            'red_flags': [],
            'analisi_soap': {},
            'codici_icd': [],
            'disfunzioni_somatiche': [],  # 🆕 Nuovo campo
            'score_complessita': {},
            'tempo_impiegato': 0,
            'errori': [],
            'analisi_route': _route.to_dict(),
        }
        
        try:
            from core.gemini_model_prefs import resolve_modello_preferito

            modello_preferito = resolve_modello_preferito(modello_gemini)

            # 1. Red flag: preferenza output SOAP post–Step 1 (geometrico + semantico in gemini_service); fallback qui sotto
            risultati['red_flags'] = []

            # 2. 🤖 ANALISI CON GEMINI AI
            # 🆕 MODIFICA DEFINITIVA: Ogni dato estratto automaticamente dalla Sezione O deve essere salvato con stato "🤖 Automatica"
            # L'icona della mano (✋) deve apparire solo dopo il click fisico di validazione dell'utente nella dashboard
            # RIMOSSO: Trigger automatico che imposta "Validata (Palpatoria)" quando trova "PALPAZIONE" nel testo
            stato_rilevazione = "🤖 Automatica"  # Stato nativo per dati estratti automaticamente
            
            clinical_source_json = None
            if modalita == "evolutiva":
                soap, codici, tempo_impiegato, clinical_source_json = self.gemini.analizza_con_gemini_evolutivo(
                    testo_colloquio,
                    paziente_id,
                    api_key,
                    tart_model_da_usare,
                    modello_preferito=modello_preferito,
                    colloquio_id_corrente=colloquio_id,
                    stato_rilevazione=stato_rilevazione,
                    modalita_classificazione=modalita_classificazione,
                    tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    verifica_sintomi_profonda=verifica_sintomi_profonda,
                    bozza_soap=bozza_soap,
                    bozza_codici=bozza_codici,
                    focus_problema_n=focus_problema_n,
                    solo_valutazione=solo_valutazione,
                )
            else:
                soap, codici, tempo_impiegato, clinical_source_json = self.gemini.analizza_con_gemini_intelligente(
                    testo_colloquio,
                    paziente_id,
                    api_key,
                    tart_model=tart_model_da_usare,
                    modello_preferito=modello_preferito,
                    colloquio_id_corrente=colloquio_id,
                    stato_rilevazione=stato_rilevazione,
                    modalita_classificazione=modalita_classificazione,
                    tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
                    verifica_sintomi_profonda=verifica_sintomi_profonda,
                    bozza_soap=bozza_soap,
                    bozza_codici=bozza_codici,
                    focus_problema_n=focus_problema_n,
                    frozen_step1_session=frozen_step1_session,
                    skip_persist_step1_pulito=skip_persist_step1_pulito,
                    solo_valutazione=solo_valutazione,
                )
            
            risultati['tempo_impiegato'] = tempo_impiegato
            risultati['clinical_source_json'] = clinical_source_json
            
            if soap:
                soap = dict(soap) if isinstance(soap, dict) else soap
                from reingegnerizzazione_v2.ui.analysis_params import soap_e_fallback_ai

                _mash_abort = False
                try:
                    from core.soap_browser_path import soap_browser_s_must_abort_persist

                    _mash_abort = bool(
                        isinstance(soap, dict)
                        and soap_browser_s_must_abort_persist(soap)
                    )
                except Exception:
                    _mash_abort = bool(
                        isinstance(soap, dict)
                        and (
                            soap.get("_soap_browser_s_not_persistable")
                            or soap.get("_soap_browser_s_mash")
                            or soap.get("_soap_browser_s_empty")
                            or soap.get("_soap_s_clinical_coverage_incomplete")
                        )
                    )
                # Belt: never mash_abort on non-empty S when every predicate
                # flag is False (248 @14:22 smoking-gun orphan live re-eval).
                # Empty ds on phased/browser may still abort without flags.
                if _mash_abort and isinstance(soap, dict):
                    _any_abort_flag = bool(
                        soap.get("_soap_browser_s_not_persistable")
                        or soap.get("_soap_browser_s_mash")
                        or soap.get("_soap_browser_s_empty")
                        or soap.get("_soap_s_clinical_coverage_incomplete")
                    )
                    _ds_belt = ""
                    try:
                        _sub_b = soap.get("subjective")
                        if isinstance(_sub_b, dict):
                            _ds_belt = str(
                                _sub_b.get("descrizione_sintomi") or ""
                            ).strip()
                    except Exception:
                        _ds_belt = ""
                    if not _any_abort_flag and _ds_belt:
                        logger.error(
                            "SOAP S mash_abort cleared: all predicate flags False "
                            "ds_len=%s (orphan live-hit) — persist allowed",
                            len(_ds_belt),
                        )
                        _mash_abort = False

                if soap_e_fallback_ai(soap) or (
                    isinstance(soap, dict)
                    and (
                        soap.get("_soap_salvage_gemini_fail")
                        or soap.get("_soap_analisi_fallita")
                        or soap.get("_soap_token_fail_calm")
                        or _mash_abort
                    )
                ):
                    # Stub / fallback / mash gate: non successo clinico / no PDF OK.
                    # Token/truncation → calm operator copy (no HARD FAIL scare).
                    try:
                        from core.soap_token_fail_calm import (
                            format_calm_errori_list,
                            is_token_fail_calm_case,
                        )

                        _calm = is_token_fail_calm_case(soap=soap) or bool(
                            isinstance(soap, dict) and soap.get("_soap_token_fail_calm")
                        )
                    except Exception:
                        _calm = False
                    if _mash_abort:
                        try:
                            from core.soap_browser_path import (
                                soap_browser_s_abort_reason,
                                soap_browser_s_abort_ui_message,
                            )

                            _abort_soap = soap if isinstance(soap, dict) else {}
                            _abort_reason = soap_browser_s_abort_reason(_abort_soap)
                            _f_mash = bool(_abort_soap.get("_soap_browser_s_mash"))
                            _f_empty = bool(_abort_soap.get("_soap_browser_s_empty"))
                            _f_cov = bool(
                                _abort_soap.get("_soap_s_clinical_coverage_incomplete")
                            )
                            _f_np = bool(
                                _abort_soap.get("_soap_browser_s_not_persistable")
                            )
                            if not (_f_mash or _f_empty or _f_cov or _f_np):
                                # Should be unreachable after flag-only must_abort;
                                # if hit, refuse mash default and allow diagnostics.
                                logger.error(
                                    "SOAP S abort persist ORPHAN all-flags-false "
                                    "reason=%s — refusing mash banner",
                                    _abort_reason or "(empty)",
                                )
                            logger.error(
                                "SOAP S abort persist reason=%s mash=%s empty=%s "
                                "coverage=%s not_persistable=%s",
                                _abort_reason or "(empty)",
                                _f_mash,
                                _f_empty,
                                _f_cov,
                                _f_np,
                            )
                            risultati["errori"].append(
                                soap_browser_s_abort_ui_message(_abort_soap)
                            )
                        except Exception:
                            risultati["errori"].append(
                                "Analisi AI non salvata: Subjective non accettata "
                                "(quality gate). Riprova con modello più forte / Pipeline B ON."
                            )
                    elif _calm:
                        risultati["errori"].append(format_calm_errori_list())
                    elif soap_e_fallback_ai(soap):
                        risultati["errori"].append(
                            "Analisi AI non completata: risposta Gemini vuota o JSON non decodificabile "
                            "(output troncato o errore API). Riprova o riduci la lunghezza del colloquio."
                        )
                    else:
                        risultati["errori"].append(
                            "Analisi AI fallita: risposta assente/troncata o non decodificabile. "
                            "Rianalizza — nessun referto di recupero automatico."
                        )
                    logger.error(
                        "SOAP analisi fallita/fallback paziente=%s colloquio=%s "
                        "fallita=%s salvage=%s token_calm=%s mash_abort=%s",
                        paziente_id,
                        colloquio_id,
                        bool(isinstance(soap, dict) and soap.get("_soap_analisi_fallita")),
                        bool(isinstance(soap, dict) and soap.get("_soap_salvage_gemini_fail")),
                        bool(_calm),
                        bool(_mash_abort),
                    )
                    risultati["analisi_soap"] = soap
                    risultati["successo"] = False
                else:
                    _rf_soap = soap.get('red_flags') if isinstance(soap, dict) else None
                    if isinstance(_rf_soap, list) and _rf_soap:
                        _norm_rf = []
                        for _rf in _rf_soap:
                            if isinstance(_rf, dict):
                                _d = dict(_rf)
                                _d.setdefault('stato_suggerimento', 'in_attesa')
                                _norm_rf.append(_d)
                            else:
                                _norm_rf.append({
                                    'keyword': str(_rf),
                                    'categoria': '',
                                    'gravita': 'media',
                                    'trovato': True,
                                    'stato_suggerimento': 'in_attesa',
                                })
                        soap['red_flags'] = _norm_rf
                        risultati['red_flags'] = _norm_rf
                    else:
                        _fallback_rf = self._check_red_flags_automatico(testo_colloquio, silent=True)
                        risultati['red_flags'] = _fallback_rf
                        if _fallback_rf:
                            _norm_rf = []
                            for _rf in _fallback_rf:
                                if isinstance(_rf, dict):
                                    _d = dict(_rf)
                                    _d.setdefault('stato_suggerimento', 'in_attesa')
                                    _norm_rf.append(_d)
                                else:
                                    _norm_rf.append({
                                        'keyword': str(_rf),
                                        'categoria': '',
                                        'gravita': 'media',
                                        'trovato': True,
                                        'stato_suggerimento': 'in_attesa',
                                    })
                            soap['red_flags'] = _norm_rf
                    risultati['analisi_soap'] = soap
                    risultati['successo'] = True
                    if risultati.get('red_flags'):
                        try:
                            self.red_flag_detector.mostra_alert_red_flags(risultati['red_flags'])
                        except Exception:
                            pass
            
            if codici:
                from core.config import Config

                if getattr(Config, "DEFER_AI_ICD_CODES_TO_DEDICATED_PAGE", True):
                    # Solo suggerimenti clinici: niente MMS locale, niente WHO in batch sul colloquio.
                    try:
                        from core.codifica_pipeline import converti_codici_ai_in_solo_suggerimenti

                        codici_verificati = converti_codici_ai_in_solo_suggerimenti(codici)
                    except Exception:
                        codici_verificati = codici
                    risultati["codici_icd"] = codici_verificati
                    try:
                        st.info(
                            "📋 **Codifica differita:** l’analisi ha salvato **suggerimenti** (testi clinici, VAS, legami ai problemi). "
                            "I codici **ICD/ICF** o **OSIICS** ufficiali si attribuiscono in **Codici & VAS** (WHO / OSIICS → **Modifica**). "
                            "Per tornare al flusso precedente (AI + WHO già in analisi): variabile d’ambiente `ANETOMY_DEFER_AI_ICD=0`."
                        )
                    except Exception:
                        pass
                    if soap:
                        risultati["score_complessita"] = self._calcola_score_complessita(
                            codici_verificati,
                            soap,
                            paziente_id=paziente_id,
                            tart_model=tart_model,
                            hrv_model=self.hrv_model,
                        )
                else:
                    # 2b. 🤖→📋→📚→🌐 Pipeline: AI → metadati → tabella MMS locale (PDF) → WHO se necessario → umano
                    try:
                        from core.codifica_pipeline import (
                            prepara_codici_dopo_ai,
                            applica_riconoscimento_locale_icd11_prima_who,
                            aggiorna_stato_pipeline_dopo_who,
                        )

                        codici = prepara_codici_dopo_ai(codici)
                        codici = applica_riconoscimento_locale_icd11_prima_who(codici)
                    except Exception:
                        pass
                    # 3. 🌐 VERIFICA CODICI CON WHO API (solo voci non già risolte in locale; ICF sempre qui)
                    if modalita_classificazione == "sportiva":
                        codici_verificati = codici
                    else:
                        codici_verificati = self._verifica_codici_con_who(codici, api_key)
                    try:
                        from core.codifica_pipeline import aggiorna_stato_pipeline_dopo_who

                        codici_verificati = aggiorna_stato_pipeline_dopo_who(
                            codici_verificati, modalita_classificazione
                        )
                    except Exception:
                        pass
                    risultati["codici_icd"] = codici_verificati
                    if codici_verificati and modalita_classificazione != "sportiva":
                        try:
                            st.caption(
                                "Codici ICD/ICF: assistenza automatica (**AI**, tabella MMS locale, **WHO** se serve). "
                                "**Validità clinica: solo dopo la verifica finale dell’operatore** (SOAP e/o Codici & VAS)."
                            )
                        except Exception:
                            pass

                    # 4. 📊 CALCOLO SCORE COMPLESSITÀ CLINICA
                    if soap:
                        risultati["score_complessita"] = self._calcola_score_complessita(
                            codici_verificati,
                            soap,
                            paziente_id=paziente_id,
                            tart_model=tart_model,
                            hrv_model=self.hrv_model,
                        )
            elif soap:
                # Senza codici: SCC da PHS/carico SOAP (anti-collasso 373), non lasciare 0 silenzioso.
                risultati["codici_icd"] = risultati.get("codici_icd") or []
                risultati["score_complessita"] = self._calcola_score_complessita(
                    [],
                    soap,
                    paziente_id=paziente_id,
                    tart_model=tart_model,
                    hrv_model=self.hrv_model,
                )
            # Coerenza O ↔ SCC (solo pulizia anamnesi finita per errore in O; le note generali in A restano intatte)
            if soap and isinstance(soap, dict):
                try:
                    from core.soap_scc_consistency import (
                        extract_scc_score_value,
                        normalize_soap_language_by_scc,
                    )

                    _scc_v = extract_scc_score_value(risultati.get("score_complessita"))
                    if _scc_v is not None:
                        soap = normalize_soap_language_by_scc(soap, _scc_v)
                except Exception:
                    pass
            # 5. 📌 Piano proattivo: suggerimenti test se PHS ≤5 o SCC elevato (≥70)
            if soap and isinstance(soap, dict):
                soap = self._aggiungi_suggerimenti_plan_proattivo(soap, risultati.get('score_complessita'))
                risultati['analisi_soap'] = soap
        
        except Exception as e:
            error_msg = f"Errore durante l'analisi: {str(e)}"
            risultati['errori'].append(error_msg)
            risultati['successo'] = False
            
            # ✅ Logging dettagliato per debug
            import traceback
            import logging
            logger = logging.getLogger(__name__)
            
            # Log completo dell'errore
            error_traceback = traceback.format_exc()
            logger.error(f"❌ Errore durante analisi colloquio: {error_msg}")
            logger.error(f"Traceback completo:\n{error_traceback}")
            
            # ✅ Mostra errore all'utente per debug con dettagli
            st.error(f"❌ {error_msg}")
            
            # Mostra sempre i dettagli dell'errore in un expander
            with st.expander("🔍 Dettagli errore (debug)", expanded=True):
                st_code_safe(error_traceback)
                
                # Informazioni aggiuntive per debug
                st.markdown("### 📋 Informazioni contesto errore:")
                st.write(f"- **Paziente ID:** {paziente_id}")
                st.write(f"- **Modalità:** {modalita}")
                st.write(f"- **Modalità Classificazione:** {modalita_classificazione}")
                st.write(f"- **Tipo Colloquio:** {tipo_colloquio}")
                st.write(f"- **Colloquio ID:** {colloquio_id}")
                
                # Mostra anche il tipo di errore specifico
                error_type = type(e).__name__
                st.write(f"- **Tipo Errore:** {error_type}")
                
                # Se è un NameError, mostra quale variabile manca
                if isinstance(e, NameError):
                    st.error(f"⚠️ **NameError:** Variabile '{e.name}' non definita")
                    st.info("💡 Questo errore indica che una variabile viene usata senza essere definita. Controlla il codice per variabili mancanti.")
        
        finally:
            try:
                from core.resoconto_clinico import clear_resoconto_override

                clear_resoconto_override()
            except Exception:
                pass

        return risultati

    def verifica_sintomi_icd_seconda_passata(
        self,
        testo_colloquio,
        paziente_id,
        api_key,
        *,
        colloquio_id=None,
        modalita_classificazione="standard",
        tipo_rilevazione_anatomica="PTF,Disfunzione_Somatica,Trigger_Point",
        modello_gemini=None,
        bozza_soap=None,
        bozza_codici=None,
        tart_model=None,
        focus_problema_n=None,
    ):
        """
        Seconda passata dedicata (Gemini): integra sintomi e codici lato **S** rispetto ai
        **problemi clinici** della bozza SOAP, senza esporre l’API generica `analizza_colloquio_completo`.

        Usa sempre la modalità **intelligente** con `verifica_sintomi_profonda` attiva lato `gemini_service`.
        **Non** riscrive Step 1 né il SOAP salvato; in UI i codici nuovi vengono **accodati** alla bozza.
        """
        from core.gemini_model_prefs import resolve_modello_preferito
        from core.verifica_sintomi_seconda_passata import build_frozen_step1_session

        modello_preferito = resolve_modello_preferito(modello_gemini)
        frozen_step1 = None
        try:
            frozen_step1 = build_frozen_step1_session(
                self.gemini,
                testo_colloquio=testo_colloquio,
                paziente_id=paziente_id,
                colloquio_id=colloquio_id,
                api_key=api_key,
                modello_compatibile=self.gemini._get_compatible_model(
                    api_key, modello_preferito, solo_scelta_utente=False
                ),
            )
        except Exception:
            frozen_step1 = None

        return self.analizza_colloquio_completo(
            testo_colloquio,
            paziente_id,
            api_key,
            "intelligente",
            tart_model=tart_model,
            colloquio_id=colloquio_id,
            modalita_classificazione=modalita_classificazione,
            tipo_rilevazione_anatomica=tipo_rilevazione_anatomica,
            modello_gemini=modello_gemini,
            verifica_sintomi_profonda=True,
            bozza_soap=bozza_soap,
            bozza_codici=bozza_codici,
            focus_problema_n=focus_problema_n,
            frozen_step1_session=frozen_step1,
            skip_persist_step1_pulito=True,
        )

    def _check_red_flags_automatico(self, testo_colloquio, silent=False):
        """Esegue il controllo automatico delle red flag (solo deterministico; `silent` evita doppio alert in UI)."""
        try:
            red_flags_trovati = self.red_flag_detector.check_red_flags_automatico(testo_colloquio)
            red_flags_con_gravita = self.red_flag_detector.valuta_gravita_red_flags(red_flags_trovati)
            
            if red_flags_con_gravita and not silent:
                self.red_flag_detector.mostra_alert_red_flags(red_flags_con_gravita)
            
            return red_flags_con_gravita
        
        except Exception as e:
            st.error(f"Errore nel controllo red flag: {str(e)}")
            return []
    
    def _verifica_codici_con_who(self, codici_icd, api_key):
        """Verifica i codici ICD/ICF con WHO API"""
        try:
            if not codici_icd:
                return []
            
            codici_verificati = self.who.verifica_codici_con_who_api(codici_icd, api_key)
            return codici_verificati
        
        except Exception as e:
            st.warning(f"Impossibile verificare codici con WHO API: {str(e)}")
            return codici_icd  # Restituisce i codici originali
    
    def _calcola_score_complessita(self, codici_confermati, analisi_soap, paziente_id=None, tart_model=None, hrv_model=None):
        """Calcola lo score di complessità clinica"""
        try:
            # Anche senza ICD: calcola da PHS / carico SOAP (anti-collasso SCC=0 su truncate 373).
            codici_confermati = codici_confermati or []
            
            # Recupera dati TART se disponibili
            tart_data = None
            if paziente_id and tart_model:
                try:
                    # Recupera le statistiche TART più recenti per il paziente
                    statistiche_sedute = tart_model.get_statistiche_per_seduta(paziente_id)
                    if statistiche_sedute and len(statistiche_sedute) > 0:
                        # Usa l'ultima seduta (più recente) per il calcolo SCC
                        ultima_seduta = statistiche_sedute[-1]
                        
                        # Recupera anche il TART massimo dalla sessione più recente
                        sessions = tart_model.get_ptf_session_data(paziente_id)
                        if sessions:
                            session_dates = sorted(sessions.keys(), reverse=False)
                            if session_dates:
                                ultima_session_data = sessions[session_dates[-1]]
                                tart_max = 0
                                for nodo_data in ultima_session_data:
                                    tart_values = [nodo_data.get(f'tart_{i}', 0) for i in range(1, 6)]
                                    tart_max = max(tart_max, max(tart_values) if tart_values else 0)
                                
                                tart_data = {
                                    'media_tart': ultima_seduta.get('media_tart', 0),
                                    'num_nodi': ultima_seduta.get('num_nodi', 0),
                                    'tart_max': tart_max
                                }
                except Exception as e:
                    # Se c'è un errore nel recupero TART, continua senza TART
                    print(f"⚠️ Errore nel recupero dati TART per SCC: {e}")
                    tart_data = None
            
            # 🆕 Recupera dati HRV se disponibili
            hrv_data = None
            if paziente_id and hrv_model:
                try:
                    # Recupera l'ultima rilevazione HRV per il paziente
                    dati_hrv = hrv_model.get_hrv_paziente(paziente_id, limit=1)
                    if dati_hrv and len(dati_hrv) > 0:
                        ultima_hrv = dati_hrv[0]
                        hrv_data = {
                            'rmssd': ultima_hrv.get('rmssd'),
                            'sdnn': ultima_hrv.get('sdnn'),
                            'pnn50': ultima_hrv.get('pnn50'),
                            'lf_hf_ratio': ultima_hrv.get('lf_hf_ratio'),
                            'stress_index': ultima_hrv.get('stress_index'),
                            'mean_hr': ultima_hrv.get('mean_hr'),
                            'hf_power': ultima_hrv.get('hf_power'),
                            'data_rilevazione': ultima_hrv.get('data_rilevazione')
                        }
                except Exception as e:
                    # Se c'è un errore nel recupero HRV, continua senza HRV
                    print(f"⚠️ Errore nel recupero dati HRV per SCC: {e}")
                    hrv_data = None
            
            score_data = self.complexity_calculator.calcola_score_complessita_clinica(
                codici_confermati, analisi_soap, {}, metriche_vitali=None, tart_data=tart_data, hrv_data=hrv_data
            )
            return score_data
        
        except Exception as e:
            st.warning(f"Errore nel calcolo score complessità: {str(e)}")
            return {
                'score_totale': 0,
                'componenti': {},
                'interpretazione': "Errore nel calculo"
            }
    
    def _aggiungi_suggerimenti_plan_proattivo(self, soap, score_complessita):
        """Se PHS ≤5 o SCC ≥70, aggiunge in plan suggerimenti per test (HRV, Myoton, PTF)."""
        if not soap or not isinstance(soap, dict):
            return soap
        soap = dict(soap)
        assessment = soap.get('assessment') or {}
        plan = soap.get('plan') or {}
        if not isinstance(plan, dict):
            plan = {}
        phs = assessment.get('phs') or assessment.get('vah')
        try:
            phs_val = float(phs) if phs is not None else None
        except (TypeError, ValueError):
            phs_val = None
        score_totale = None
        if isinstance(score_complessita, dict):
            score_totale = score_complessita.get('score_totale')
        try:
            score_val = float(score_totale) if score_totale is not None else None
        except (TypeError, ValueError):
            score_val = None
        suggerimenti = []
        if phs_val is not None and phs_val <= 5:
            suggerimenti.append("Considerare valutazione HRV per stato neurovegetativo/stress.")
            suggerimenti.append("Considerare analisi PTF per diffusione del dolore.")
        if score_val is not None and score_val >= 70:
            suggerimenti.append("Considerare valutazione Myoton per rigidità muscolare.")
            if "Considerare analisi PTF" not in str(suggerimenti):
                suggerimenti.append("Considerare analisi PTF per diffusione.")
        if not suggerimenti:
            return soap
        if 'suggerimenti_sistema' not in plan:
            plan['suggerimenti_sistema'] = []
        existing = plan.get('suggerimenti_sistema') or []
        if not isinstance(existing, list):
            existing = []
        for s in suggerimenti:
            if s not in existing:
                existing.append(s)
        plan['suggerimenti_sistema'] = existing
        soap['plan'] = plan
        return soap
    
    def genera_sintesi_evolutiva(self, paziente_id, api_key):
        """
        Genera una sintesi evolutiva della storia clinica del paziente
        """
        try:
            if not api_key:
                return None
            
            sintesi = self.gemini.genera_sintesi_evolutiva_paziente(paziente_id, api_key)
            return sintesi
        
        except Exception as e:
            st.error(f"Errore nella generazione sintesi evolutiva: {str(e)}")
            return None
    
    def analizza_hrv_con_ai(self, dati_hrv):
        """
        Analizza dati HRV con AI (placeholder per implementazione futura)
        """
        try:
            # Placeholder - da implementare con modello specifico
            return {
                "Stato Neuro-Vegetativo": "Parasimpatico predominante",
                "Livello Stress": "Basso-Moderato", 
                "Recupero": "Ottimale",
                "Raccomandazioni": "Mantenere routine attuale",
                "Note": "Analisi basata su pattern standard"
            }
        
        except Exception as e:
            return {
                "Errore": f"Impossibile analizzare dati HRV: {str(e)}",
                "Stato Neuro-Vegetativo": "N/D",
                "Livello Stress": "N/D",
                "Recupero": "N/D"
            }
    
    def analizza_tart_con_ai(self, dati_tart):
        """
        Analizza dati TART per rete anatomica (placeholder)
        """
        try:
            # Placeholder - da implementare con modello specifico
            return {
                "Pattern Disfunzionale": "Catena cinetica posteriore",
                "Priorità Trattamento": "Colonna lombare > Bacino",
                "Raccomandazioni": "Mobilizzazione fasciale + rinforzo core",
                "Note": "Analisi basata su pattern TART standard"
            }
        
        except Exception as e:
            return {
                "Errore": f"Impossibile analizzare dati TART: {str(e)}",
                "Pattern Disfunzionale": "N/D",
                "Priorità Trattamento": "N/D"
            }
    
    def valida_colloquio(self, testo_colloquio):
        """
        Valida il testo del colloquio prima dell'analisi
        """
        errori = []
        
        if not testo_colloquio or testo_colloquio.strip() == "":
            errori.append("Il testo del colloquio non può essere vuoto")
        
        if len(testo_colloquio) < 10:
            errori.append("Il colloquio è troppo breve per un'analisi significativa")
        
        if len(testo_colloquio) > 10000:
            errori.append("Il colloquio è troppo lungo (massimo 10.000 caratteri)")
        
        # Controllo contenuto minimo
        parole = testo_colloquio.split()
        if len(parole) < 5:
            errori.append("Il colloquio deve contenere almeno 5 parole")
        
        return errori
    
    def get_statistiche_analisi(self, paziente_id):
        """
        Restituisce statistiche sulle analisi del paziente
        """
        try:
            # Placeholder - da implementare con accesso al modello analisi
            return {
                'analisi_totali': 0,
                'ultima_analisi': None,
                'codici_identificati': 0,
                'score_medio': 0,
                'trend': 'stabile'
            }
        
        except Exception as e:
            return {
                'analisi_totali': 0,
                'ultima_analisi': None,
                'error': str(e)
            }

    def salva_tart_dopo_persist(
        self,
        *,
        paziente_id: str,
        colloquio_id,
        risultati: dict,
        tipo_rilevazione_anatomica: str = "",
        api_key: str | None = None,
        testo_colloquio: str = "",
        soap_override: dict | None = None,
    ) -> int:
        """Allinea DS/TART dopo il salvataggio cartella (percorso rapido da SOAP-O).

        Importante: ``finalize_soap_for_persist`` / sync note→DS fa ``deepcopy`` e
        scrive la SOAP arricchita sul DB, mentre ``risultati['analisi_soap']`` può
        restare la copia pre-sync. Preferire ``soap_override`` (SOAP letta dal DB
        dopo persist) oppure rieseguire sync note→DS qui prima del salvataggio
        TART — altrimenti PTF / Valutazione DS restano vuoti con DS già in SOAP.
        """
        if not self.tart_model or not self.gemini:
            return 0
        try:
            from core.config import Config

            if not getattr(Config, "TART_SAVE_DEFER_TO_PERSIST", True):
                return 0
        except Exception:
            pass
        soap = soap_override if isinstance(soap_override, dict) else None
        if soap is None:
            soap = (risultati or {}).get("analisi_soap")
        codici = (risultati or {}).get("codici_icd") or []
        if not isinstance(soap, dict):
            return 0
        # Rete di sicurezza: allinea DS dalle note anche se risultati è pre-sync.
        try:
            from core.ds_da_note_esame import (
                load_master_df_default,
                sync_osservazioni_esame_a_disfunzioni_somatiche,
            )

            _dfm = None
            try:
                _dfm = load_master_df_default()
            except Exception:
                _dfm = None
            soap = sync_osservazioni_esame_a_disfunzioni_somatiche(
                soap, master_df=_dfm
            )
            if isinstance(risultati, dict):
                risultati["analisi_soap"] = soap
        except Exception as e_sync:
            logger = getattr(self, "_logger", None)
            try:
                import logging

                (logger or logging.getLogger(__name__)).debug(
                    "salva_tart_dopo_persist DS sync skip: %s", e_sync
                )
            except Exception:
                pass
        operatore_id = None
        try:
            import streamlit as st

            user = st.session_state.get("user")
            if isinstance(user, dict):
                operatore_id = user.get("user_id")
        except Exception:
            pass
        try:
            n = int(
                self.gemini.salva_dati_anatomici_tart(
                    paziente_id=paziente_id,
                    soap_analysis=soap,
                    codici_icd=codici,
                    tart_model=self.tart_model,
                    operatore_id=operatore_id,
                    testo_originale=testo_colloquio or "",
                    tipo_rilevazione=tipo_rilevazione_anatomica or "",
                    api_key=api_key,
                    colloquio_id=colloquio_id,
                )
                or 0
            )
            if n <= 0:
                try:
                    import logging

                    _obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
                    _nds = _obj.get("disfunzioni_somatiche") if isinstance(_obj, dict) else None
                    logging.getLogger(__name__).warning(
                        "salva_tart_dopo_persist: 0 nodi salvati "
                        "(colloquio=%s ds_in_soap=%s)",
                        colloquio_id,
                        len(_nds) if isinstance(_nds, list) else 0,
                    )
                except Exception:
                    pass
            return n
        except Exception as e:
            try:
                import logging

                logging.getLogger(__name__).exception(
                    "salva_tart_dopo_persist fallita colloquio=%s: %s",
                    colloquio_id,
                    e,
                )
            except Exception:
                pass
            return 0