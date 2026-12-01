class ComplexityScoreCalculator:
    """Calcolatore dello Score di Complessità Clinica (SCC)"""
    
    def calcola_score_complessita_clinica(self, codici_confermati, analisi_soap, dati_paziente, metriche_vitali=None, tart_data=None, hrv_data=None):
        """
        Calcola Score di Complessità Clinica basato su evidence literature
        
        Integra dati da:
        - Analisi SOAP (assessment)
        - Metriche vitali (se disponibili)
        - Codici ICD-11
        - Dati TART (Tissue Alteration, Asymmetry, Restriction, Tenderness) - se disponibili
        
        Args:
            codici_confermati: Lista di codici ICD-11
            analisi_soap: Analisi SOAP completa
            dati_paziente: Dati anagrafici del paziente
            metriche_vitali: Lista di metriche vitali (opzionale)
            tart_data: Dati TART (opzionale) - dict con 'media_tart', 'num_nodi', 'tart_max'
            hrv_data: Dati HRV (opzionale) - dict con 'rmssd', 'sdnn', 'pnn50', 'lf_hf_ratio', 'stress_index', 'mean_hr', 'hf_power'
        
        References:
        - Dworkin RH, et al. Pain. 2005;113(1-2):9-19.
        - Charlson ME, et al. J Chronic Dis. 1987;40(5):373-83.
        - Nijs J, et al. J Orthop Sports Phys Ther. 2021;51(5):213-221.
        """
        assessment = analisi_soap.get('assessment', {}) if analisi_soap else {}
        metriche_vitali = metriche_vitali or []
        tart_data = tart_data or {}
        hrv_data = hrv_data or {}
        
        # Gestisci il caso in cui codici_confermati sia None
        codici_confermati = codici_confermati or []
        
        # 1. COMPLESSITA' DIAGNOSTICA (Contributo totale: 35%)
        # Inventario-based: conta solo condizioni ancora attive (esclude già marcate risolte).
        num_attuali, num_pregressi, condizioni_vas_alte = self._conteggio_codici_per_scc(codici_confermati)
        complessita_diagnostica = min(
            num_attuali * 1.5 + condizioni_vas_alte * 1.0 + num_pregressi * 0.2,
            7.0,
        )
        
        # 2. SEVERITA' SINTOMI (Contributo totale: 40% = 25% PHS + 15% cronicità)
        # DUE TIPI DI VALUTAZIONE CON SIGNIFICATI DIVERSI (NON COMBINATI):
        # - PHS (Perceived Health Score) - SOAP: percezione della salute generale (10=salute ottima, 0=salute pessima)
        #   NOTA: Per il calcolo dello score, invertiamo: score_vah = 10 - vah
        # - VAS condizione (codici_icd[].vas_condizione): intensità/gravità per condizione
        vah = assessment.get("phs")
        if vah is None:
            vah = assessment.get("vah")
        if vah is None:
            vah = assessment.get("vas_medio", 5)
        fonte_vah = (
            "analisi SOAP (estratto dal colloquio)"
            if (
                assessment.get("phs") is not None
                or assessment.get("vah") is not None
                or assessment.get("vas_medio") is not None
            )
            else "default (5)"
        )
        
        if vah is None:
            vah = 5
        vah_per_score = 10 - vah
        
        vas_condizioni_icd = [
            c.get("vas_condizione", 0)
            for c in codici_confermati
            if isinstance(c, dict)
            and self._codice_attivo_per_scc(c)
            and c.get("vas_condizione") is not None
            and (c.get("vas_condizione") or 0) > 0
        ]
        vas_medio_icd = None
        num_condizioni_vas = 0
        if vas_condizioni_icd:
            vas_medio_icd = sum(vas_condizioni_icd) / len(vas_condizioni_icd)
            num_condizioni_vas = len(vas_condizioni_icd)
        
        # Maggiore tra PHS invertito e media VAS sulle condizioni ancora attive
        vas_medio = vah_per_score
        vas_attuali = [
            float(c.get("vas_condizione") or 0)
            for c in codici_confermati
            if isinstance(c, dict)
            and self._codice_attivo_per_scc(c)
            and str(c.get("tipo") or "").strip().lower() == "attuale"
            and (c.get("vas_condizione") or 0) > 0
        ]
        if vas_attuali:
            vas_medio = max(vas_medio, sum(vas_attuali) / len(vas_attuali))
        fonte_vas = f"PHS (Perceived Health Score, invertito per score): {fonte_vah}"
        durata_mesi_raw = assessment.get("mesi_durata", 6)
        if durata_mesi_raw is None:
            durata_mesi_raw = 6
        durata_mesi = durata_mesi_raw
        cronicita_score = min(durata_mesi / 6.0, 4)  # Max 4 punti per >24 mesi
        
        # 3. IMPATTO FUNZIONALE (Contributo totale: 25% = 15% limitazione + 10% giorni compromessi)
        limitazione_funzionale_raw = assessment.get("limitazione_funzionale", 5)
        if limitazione_funzionale_raw is None:
            limitazione_funzionale_raw = 5
        limitazione_attivita = limitazione_funzionale_raw / 2.0  # 0-5
        if limitazione_attivita <= 2.5 and analisi_soap:
            limitazione_attivita = max(
                limitazione_attivita,
                self._infer_limitazione_da_objective(analisi_soap.get("objective") or {}),
            )
        
        giorni_compromessi_raw = assessment.get("giorni_compromessi", 0)
        if giorni_compromessi_raw is None:
            giorni_compromessi_raw = 0
        giorni_compromessi = giorni_compromessi_raw / 7.0 * 3  # 0-3
        
        # 4. PARAMETRI DI COMPLESSITÀ AGGIUNTIVI (Contributo aggiuntivo: fino a 20%)
        qualita_sonno = assessment.get("qualita_sonno_psqi")
        fatica = assessment.get("fatica_fss")
        ansia = assessment.get("ansia_hads")
        depressione = assessment.get("depressione_hads")
        qualita_vita = assessment.get("qualita_vita_sf36")
        numero_farmaci = assessment.get("numero_farmaci", 0)
        supporto_sociale = assessment.get("supporto_sociale", "sufficiente")
        comorbidita_multiple = assessment.get("comorbidita_multiple", False)
        
        contributo_complessita_aggiuntiva = 0
        
        if qualita_sonno is not None:
            contributo_complessita_aggiuntiva += (qualita_sonno / 21.0) * 3.0
        
        if fatica is not None:
            contributo_complessita_aggiuntiva += (fatica / 63.0) * 4.0
        
        if ansia is not None or depressione is not None:
            ansia_score = (ansia / 21.0) if ansia is not None else 0
            dep_score = (depressione / 21.0) if depressione is not None else 0
            contributo_complessita_aggiuntiva += ((ansia_score + dep_score) / 2.0) * 5.0
        
        if qualita_vita is not None:
            contributo_complessita_aggiuntiva += ((100 - qualita_vita) / 100.0) * 3.0
        
        if numero_farmaci is None:
            numero_farmaci = 0
        if numero_farmaci > 0:
            contributo_complessita_aggiuntiva += min(numero_farmaci / 5.0, 1.0) * 2.0
        
        supporto_score = {
            "assente": 2.0,
            "scarso": 1.5,
            "sufficiente": 1.0,
            "buono": 0.5,
        }.get(str(supporto_sociale or "sufficiente").lower(), 1.0)
        contributo_complessita_aggiuntiva += supporto_score
        
        if comorbidita_multiple:
            contributo_complessita_aggiuntiva += 1.0
        
        # TART (Tissue Alteration, Asymmetry, Restriction, Tenderness) - peso: 2%
        # Indica complessità tissutale e disfunzioni somatiche
        if tart_data:
            media_tart = tart_data.get('media_tart', 0)
            num_nodi = tart_data.get('num_nodi', 0)
            tart_max = tart_data.get('tart_max', 0)
            
            # 🆕 VALIDAZIONE: Assicura che i valori TART non siano None
            if media_tart is None:
                media_tart = 0
            if num_nodi is None:
                num_nodi = 0
            if tart_max is None:
                tart_max = 0
            
            # Calcola contributo basato su media TART e numero di nodi interessati
            # Media TART: 0-3 (0=normale, 3=severa)
            # Numero nodi: indica estensione delle disfunzioni
            if media_tart > 0 and num_nodi > 0:
                # Contributo basato su media TART (0-3) normalizzato a 0-1
                contributo_tart_media = (media_tart / 3.0) * 1.0  # Max 1 punto
                
                # Contributo basato su numero di nodi (più nodi = più complessità)
                # Normalizza: 1 nodo = 0.2, 5+ nodi = 1.0
                contributo_tart_nodi = min(num_nodi / 5.0, 1.0) * 1.0  # Max 1 punto
                
                # Media dei due contributi (bilanciamento tra severità e estensione)
                contributo_tart = (contributo_tart_media + contributo_tart_nodi) / 2.0
                
                # Applica peso 2% (scalato su 20 punti totali)
                contributo_complessita_aggiuntiva += contributo_tart * 2.0
        
        # 5. PARAMETRI EMATOCHIMICI (Contributo aggiuntivo: fino a 5%)
        # Estrai parametri ematochimici dalle metriche vitali
        contributo_ematochimico = 0
        
        if metriche_vitali:
                # Cerca parametri ematochimici nelle metriche
                for metrica in metriche_vitali:
                    tipo = str(metrica.get('tipo_metrica', '')).lower()
                    valore = metrica.get('valore')
                    
                    # 🆕 VALIDAZIONE: Salta se valore è None o non numerico
                    if valore is None:
                        continue
                    
                    # 🆕 VALIDAZIONE: Assicura che valore sia numerico
                    try:
                        valore = float(valore)
                    except (ValueError, TypeError):
                        continue
                    
                    # PCR (Proteina C Reattiva) - indicatore infiammatorio (peso: 1.5%)
                    if 'pcr' in tipo or 'proteina c reattiva' in tipo:
                        # Valori normali: <3 mg/L, elevati: >10 mg/L indicano infiammazione significativa
                        if valore > 10:
                            contributo_ematochimico += 1.5
                        elif valore > 3:
                            contributo_ematochimico += 0.75
                    
                    # VES (Velocità di Eritrosedimentazione) - indicatore infiammatorio (peso: 1%)
                    elif 'ves' in tipo or 'velocità eritrosedimentazione' in tipo:
                        # Valori normali: <20 mm/h (uomini), <30 mm/h (donne)
                        if valore > 50:
                            contributo_ematochimico += 1.0
                        elif valore > 30:
                            contributo_ematochimico += 0.5
                    
                    # Creatinina/eGFR - funzionalità renale (peso: 0.5%)
                    elif 'creatinina' in tipo:
                        # Valori normali: 0.6-1.2 mg/dL, elevati indicano insufficienza renale
                        if valore > 1.5:
                            contributo_ematochimico += 0.5
                    elif 'egfr' in tipo or 'filtrazione glomerulare' in tipo:
                        # Valori normali: >60 mL/min/1.73m², <60 indica insufficienza renale
                        if valore < 60:
                            contributo_ematochimico += 0.5
                    
                    # ALT/AST - funzionalità epatica (peso: 0.25% ciascuno)
                    elif 'alt' in tipo or 'gpt' in tipo:
                        # Valori normali: <40 U/L, elevati indicano danno epatico
                        if valore > 40:
                            contributo_ematochimico += 0.25
                    elif 'ast' in tipo or 'got' in tipo:
                        # Valori normali: <40 U/L, elevati indicano danno epatico
                        if valore > 40:
                            contributo_ematochimico += 0.25
                    
                    # Bilirubina - funzionalità epatica (peso: 0.25%)
                    elif 'bilirubina' in tipo:
                        # Valori normali: <1.2 mg/dL, elevati indicano ittero
                        if valore > 1.2:
                            contributo_ematochimico += 0.25
                    
                    # Glicemia/HbA1c - diabete (peso: 0.5%)
                    elif 'glicemia' in tipo:
                        # Valori normali: 70-100 mg/dL, >126 indica diabete
                        if valore > 126:
                            contributo_ematochimico += 0.5
                    elif 'hba1c' in tipo:
                        # Valori normali: <5.7%, >6.5% indica diabete
                        if valore > 6.5:
                            contributo_ematochimico += 0.5
                    
                    # Emoglobina - anemia (peso: 0.5%)
                    elif 'emoglobina' in tipo or ('hb' in tipo and 'hba1c' not in tipo):
                        # Valori normali: 12-16 g/dL (donne), 14-18 g/dL (uomini)
                        if valore < 12:
                            contributo_ematochimico += 0.5
                    
                    # Vitamina D - correlata a dolore cronico (peso: 0.5%)
                    elif 'vitamina d' in tipo:
                        # Valori normali: >30 ng/mL, <20 indica carenza
                        if valore < 20:
                            contributo_ematochimico += 0.5
                    
                    # Sodio/Potassio - equilibrio elettrolitico (peso: 0.25% ciascuno)
                    elif 'sodio' in tipo or 'na' in tipo:
                        # Valori normali: 135-145 mEq/L
                        if valore < 135 or valore > 145:
                            contributo_ematochimico += 0.25
                    elif 'potassio' in tipo or 'k' in tipo:
                        # Valori normali: 3.5-5.0 mEq/L
                        if valore < 3.5 or valore > 5.0:
                            contributo_ematochimico += 0.25
                    
                    # Globuli Bianchi - indicatore infiammatorio/infezione (peso: 0.5%)
                    elif 'globuli bianchi' in tipo or 'wbc' in tipo or 'leucociti' in tipo:
                        # Valori normali: 4.0-11.0 x 10^9/L
                        if valore < 4.0 or valore > 11.0:
                            contributo_ematochimico += 0.5
        
        # Limita il contributo ematochimico a max 5 punti
        contributo_ematochimico = min(contributo_ematochimico, 5.0)
        
        # 🆕 6. PARAMETRI HRV (Heart Rate Variability) - Contributo aggiuntivo: fino a 3%
        # L'HRV è un indicatore importante dello stato neurovegetativo e dello stress
        contributo_hrv = 0
        
        if hrv_data:
            try:
                rmssd = hrv_data.get('rmssd')
                sdnn = hrv_data.get('sdnn')
                stress_index = hrv_data.get('stress_index')
                lf_hf_ratio = hrv_data.get('lf_hf_ratio')
                
                # 🆕 VALIDAZIONE: Assicura che i valori non siano None
                if rmssd is not None:
                    # RMSSD: Valori normali 20-50 ms per adulti sani
                    # Valori bassi (<20 ms) indicano stress elevato o disfunzione parasimpatica
                    # Contributo: 0.5% se RMSSD < 20 ms (stress elevato)
                    if rmssd < 20:
                        contributo_hrv += 0.5
                    elif rmssd < 30:
                        contributo_hrv += 0.25
                
                if sdnn is not None:
                    # SDNN: Valori normali 30-100 ms per adulti sani
                    # Valori bassi (<30 ms) indicano variabilità ridotta (stress/stato patologico)
                    # Contributo: 0.5% se SDNN < 30 ms (variabilità ridotta)
                    if sdnn < 30:
                        contributo_hrv += 0.5
                    elif sdnn < 50:
                        contributo_hrv += 0.25
                
                if stress_index is not None:
                    # Stress Index: Valori normali 50-200 (arbitrary units)
                    # Valori elevati (>200) indicano stress elevato
                    # Contributo: 0.5% se Stress Index > 200 (stress elevato)
                    if stress_index > 200:
                        contributo_hrv += 0.5
                    elif stress_index > 150:
                        contributo_hrv += 0.25
                
                if lf_hf_ratio is not None:
                    # LF/HF Ratio: Valori normali 0.5-2.0
                    # Valori elevati (>2.0) indicano predominanza simpatica (stress)
                    # Valori molto bassi (<0.5) indicano predominanza parasimpatica eccessiva
                    # Contributo: 0.5% se ratio > 2.5 o < 0.3 (squilibrio neurovegetativo)
                    if lf_hf_ratio > 2.5 or lf_hf_ratio < 0.3:
                        contributo_hrv += 0.5
                    elif lf_hf_ratio > 2.0 or lf_hf_ratio < 0.5:
                        contributo_hrv += 0.25
                
            except Exception as e:
                # Se c'è un errore nel processamento HRV, continua senza HRV
                print(f"⚠️ Errore nel processamento dati HRV per SCC: {e}")
                contributo_hrv = 0
        
        # Limita il contributo HRV a max 3 punti
        contributo_hrv = min(contributo_hrv, 3.0)
        
        # Limita il contributo aggiuntivo totale a max 20 punti (parametri complessità + ematochimici + HRV)
        contributo_complessita_aggiuntiva = min(contributo_complessita_aggiuntiva + contributo_ematochimico + contributo_hrv, 20.0)
        
        # Calcolo score finale con pesi evidence-based
        # Pesi base: 35% diagnostica + 40% sintomi + 25% funzionale = 100%
        # Pesi aggiuntivi: fino a 20% per parametri di complessità
        
        # 🆕 VALIDAZIONE: Assicura che tutti i valori siano numerici e non None
        complessita_diagnostica = complessita_diagnostica if complessita_diagnostica is not None else 0
        vas_medio = vas_medio if vas_medio is not None else 0
        cronicita_score = cronicita_score if cronicita_score is not None else 0
        limitazione_attivita = limitazione_attivita if limitazione_attivita is not None else 0
        giorni_compromessi = giorni_compromessi if giorni_compromessi is not None else 0
        contributo_complessita_aggiuntiva = contributo_complessita_aggiuntiva if contributo_complessita_aggiuntiva is not None else 0
        
        contributo_carico_soap = self._contributo_carico_clinico_soap(analisi_soap)

        score_base = (
            complessita_diagnostica * 0.35 +           # 35% complessità diagnostica
            (vas_medio * 0.25) +                       # 25% intensità dolore (parte di severità sintomi)
            (cronicita_score * 0.15) +                 # 15% cronicità (parte di severità sintomi)
            (limitazione_attivita * 0.15) +            # 15% limitazione funzionale (parte di impatto funzionale)
            (giorni_compromessi * 0.10)                # 10% giorni compromessi (parte di impatto funzionale)
        )
        
        # Aggiungi contributo parametri aggiuntivi (scalato per non superare 100)
        score_totale = (
            score_base
            + (contributo_complessita_aggiuntiva * 0.2)
            + contributo_carico_soap
        )
        
        # Normalizzazione su scala 0-100 (moltiplicato per 10 per avere range 0-100)
        score_normalizzato = min(score_totale * 10, 100)
        
        return {
            'score_totale': round(score_normalizzato, 1),
            'componenti': {
                'complessita_diagnostica': round(complessita_diagnostica, 1),
                'severita_sintomi': round(vas_medio + cronicita_score, 1),
                'impatto_funzionale': round(limitazione_attivita + giorni_compromessi, 1),
                'parametri_complessita': round(contributo_complessita_aggiuntiva, 1),
                'carico_clinico_soap': round(contributo_carico_soap, 1),
            },
            'interpretazione': self._interpreta_score_complessita(score_normalizzato),
            'fonte_vas': fonte_vas,
            'vas_medio_calcolato': round(vas_medio, 1),
            'vah': round(vah, 1),  # PHS (Perceived Health Score) = percezione salute (SOAP) - USATO PER LO SCORE
            'vas_generale': round(vah, 1),  # ✅ Mantenuto per compatibilità retroattiva
            'vas_medio_icd': round(vas_medio_icd, 1) if vas_medio_icd is not None else None,  # Media VAS condizione (codici ICD); solo informativo
            'num_condizioni_vas': num_condizioni_vas,  # Numero condizioni con VAS
            'parametri_estratti': {
                'qualita_sonno_psqi': qualita_sonno,
                'fatica_fss': fatica,
                'ansia_hads': ansia,
                'depressione_hads': depressione,
                'qualita_vita_sf36': qualita_vita,
                'numero_farmaci': numero_farmaci,
                'supporto_sociale': supporto_sociale,
                'comorbidita_multiple': comorbidita_multiple,
                'tart_media': tart_data.get('media_tart') if tart_data else None,
                'tart_num_nodi': tart_data.get('num_nodi') if tart_data else None,
                'tart_max': tart_data.get('tart_max') if tart_data else None,
                'hrv_rmssd': hrv_data.get('rmssd') if hrv_data else None,
                'hrv_sdnn': hrv_data.get('sdnn') if hrv_data else None,
                'hrv_stress_index': hrv_data.get('stress_index') if hrv_data else None,
                'hrv_lf_hf_ratio': hrv_data.get('lf_hf_ratio') if hrv_data else None,
                'hrv_data_rilevazione': hrv_data.get('data_rilevazione') if hrv_data else None
            }
        }
    
    def _interpreta_score_complessita(self, score):
        """Interpreta il score in base a cut-off clinici (scala 0-100)"""
        if score < 30:
            return "Bassa complessità - Gestione standard"
        elif score < 60:
            return "Moderata complessità - Approccio multidisciplinare consigliato"
        elif score < 80:
            return "Alta complessità - Valutazione specialistica raccomandata"
        else:
            return "Complessità molto alta - Management interdisciplinare necessario"

    @staticmethod
    def _codice_attivo_per_scc(codice) -> bool:
        """True se la voce conta come carico attivo (non già chiusa come risolto)."""
        if not isinstance(codice, dict):
            return False
        try:
            from core.codici_overlap_controller import voce_e_sintomo_risolto

            if voce_e_sintomo_risolto(codice):
                return False
        except Exception:
            if str(codice.get("stato_clinico_voce") or "").strip().lower() == "risolto":
                return False
            if str(codice.get("ruolo_percorso") or "").strip().lower() in (
                "sintomo_risolto",
                "ex_motivo_archivio",
            ):
                return False
        evo = str(codice.get("evoluzione") or "").strip().lower()
        if evo in ("continuita_risolto", "chiusura_evidenza_seduta"):
            return False
        return True

    @staticmethod
    def _conteggio_codici_per_scc(codici_confermati) -> tuple:
        """Conta condizioni attuali/pregresse (esclude voci già marcate risolte)."""
        attuali = 0
        pregressi = 0
        vas_alte = 0
        for c in codici_confermati or []:
            if not isinstance(c, dict):
                continue
            tipo = str(c.get("tipo") or "").strip().lower()
            attivo = ComplexityScoreCalculator._codice_attivo_per_scc(c)
            if tipo == "pregresso":
                pregressi += 1
                continue
            if not attivo:
                continue
            if tipo in ("attuale", "icd-11", "icf", "osiics", "persistenti", "persistente"):
                attuali += 1
            if (c.get("vas_condizione") or 0) > 3:
                vas_alte += 1
        return attuali, pregressi, vas_alte

    @staticmethod
    def _contributo_carico_clinico_soap(analisi_soap: dict) -> float:
        """Rafforza SCC quando il referto (A/O) descrive carico clinico articolato."""
        import re

        if not isinstance(analisi_soap, dict):
            return 0.0
        ass = analisi_soap.get("assessment") or {}
        obj = analisi_soap.get("objective") or {}
        boost = 0.0
        n_prob = len(ass.get("problemi_clinici") or [])
        n_ds = len(obj.get("disfunzioni_somatiche") or [])
        oxe = obj.get("osservazioni_esame")
        n_oxe = len(oxe) if isinstance(oxe, list) else 0
        boost += min(n_prob * 0.55, 3.0)
        boost += min(n_ds * 0.10, 2.0)
        boost += min(n_oxe * 0.06, 1.5)
        gen = " ".join(
            str(x) for x in (ass.get("osservazioni_generiche") or []) if str(x).strip()
        )
        if re.search(
            r"storia\s+clinica\s+complessa|approccio\s+integrato|qualit[aà]\s+della\s+vita.*compromess",
            gen,
            re.I,
        ):
            boost += 1.5
        return min(boost, 2.0)

    @staticmethod
    def _infer_limitazione_da_objective(objective: dict) -> float:
        """Se in A manca limitazione_funzionale, inferisce da limitazioni in O (0–5)."""
        import re

        if not isinstance(objective, dict):
            return 0.0
        parts = []
        for key in ("limitazioni_funzionali", "osservazioni_esame", "segni_clinici"):
            raw = objective.get(key)
            if isinstance(raw, list):
                parts.extend(str(x) for x in raw)
            elif isinstance(raw, str):
                parts.append(raw)
        text = " ".join(parts).lower()
        if not text.strip():
            return 0.0
        n_marcate = len(re.findall(r"\b(?:marcata|severa|importante)\s+limitazione", text))
        n_limit = len(re.findall(r"\blimitazione", text))
        if n_marcate >= 2 or n_limit >= 6:
            return 4.0
        if n_limit >= 3:
            return 3.0
        if n_limit >= 1:
            return 2.0
        return 0.0
    
    def mostra_dashboard_complessita(
        self, paziente_id, analisi_list, metriche_vitali=None, analisi_focus=None
    ):
        """Dashboard completa con score di complessità.

        ``analisi_focus``: seduta selezionata (nav prev/next); default prima in lista.
        """
        import streamlit as st
        import pandas as pd
        import plotly.express as px
        
        if not analisi_list and not analisi_focus:
            st.info("📭 Nessuna analisi disponibile per calcolare lo score di complessità")
            return
        
        ultima_analisi = analisi_focus if isinstance(analisi_focus, dict) else None
        if not ultima_analisi:
            ultima_analisi = analisi_list[0] if analisi_list else None
        if not ultima_analisi:
            st.info("📭 Nessuna analisi disponibile per calcolare lo score di complessità")
            return
        codici = ultima_analisi.get('codici_icd') or []
        
        # 🆕 VALIDAZIONE: Assicura che codici sia una lista
        if not isinstance(codici, list):
            codici = []
        
        # 🆕 VALIDAZIONE: Normalizza i codici per assicurarsi che problema_n esista
        for codice in codici:
            if isinstance(codice, dict) and 'problema_n' not in codice:
                codice['problema_n'] = None
        
        # Calcola score con integrazione metriche vitali
        try:
            score_complessita = self.calcola_score_complessita_clinica(
                codici, 
                ultima_analisi.get('analisi_soap', {}),
                {},
                metriche_vitali=metriche_vitali
            )
        except Exception as e:
            import traceback
            st.error(f"❌ Errore nel calcolo dello score di complessità: {str(e)}")
            with st.expander("🔍 Dettagli errore (debug)", expanded=True):
                st.code(traceback.format_exc())
                st.markdown("### 📋 Informazioni contesto errore:")
                st.write(f"- **Paziente ID:** {paziente_id}")
                st.write(f"- **Numero analisi:** {len(analisi_list)}")
                st.write(f"- **Numero codici:** {len(codici)}")
                st.write(f"- **Tipo Errore:** {type(e).__name__}")
            # Restituisci score di fallback
            score_complessita = {
                'score_totale': 0,
                'componenti': {},
                'interpretazione': "Errore nel calcolo - dati insufficienti o non validi"
            }
        
        # Visualizzazione
        st.subheader("🎯 Score di Complessità Clinica (SCC)")
        
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric(
                "Score Complessità Clinica",
                f"{score_complessita['score_totale']}/100",
                help="Basato su Dworkin et al. 2005 - Pain composite measures"
            )
        
        with col2:
            st.metric(
                "Condizioni Attive",
                len(codici),
                help="Numero di condizioni ICD-11 identificate"
            )
        
        with col3:
            st.metric(
                "Livello Complessità",
                score_complessita['interpretazione'].split(' - ')[0],
                help=score_complessita['interpretazione']
            )
        
        # Grafico componenti
        componenti = score_complessita.get('componenti', {})
        if componenti and isinstance(componenti, dict):
            # 🆕 VALIDAZIONE: Assicura che i valori non siano None
            componenti_validi = {
                k: (v if v is not None else 0) 
                for k, v in componenti.items()
            }
            if componenti_validi:
                fig = px.bar(
                    x=list(componenti_validi.keys()),
                    y=list(componenti_validi.values()),
                    title="Componenti Score di Complessità",
                    labels={'x': 'Componente', 'y': 'Punteggio'}
                )
                st.plotly_chart(fig, width='stretch')
            else:
                st.info("📊 Nessun dato disponibile per il grafico componenti")
        else:
            st.info("📊 Nessun dato disponibile per il grafico componenti")
        
        # Mostra i due VAS separati con significati chiari
        vah = score_complessita.get('vah') or score_complessita.get('vas_generale', 0)  # PHS (compatibilità)
        vas_medio_icd = score_complessita.get('vas_medio_icd')
        vas_medio_calcolato = score_complessita.get('vas_medio_calcolato', 0)
        num_condizioni_vas = score_complessita.get('num_condizioni_vas', 0)
        
        st.markdown("### 📊 Valutazioni Utilizzate")
        
        col_v1, col_v2 = st.columns(2)
        
        with col_v1:
            st.metric(
                "PHS - Perceived Health Score / Salute percepita",
                f"{vah}/10",
                help="PHS (Perceived Health Score): salute percepita 0-10 (10=ottima, 0=pessima). Modificabile in Analisi SOAP. USATO PER LO SCORE (invertito: 10=ottima=bassa complessità)."
            )
            st.caption("🏥 **Coefficiente Aspecifico di Salute Generale** (10=ottima, 0=pessima)")
            st.caption("✅ Modificabile - **Usato per lo score** (invertito)")
        
        with col_v2:
            if vas_medio_icd is not None:
                st.metric(
                    "VAS condizione (media)",
                    f"{vas_medio_icd}/10",
                    help=f"Media intensità/gravità per condizione (codici ICD/ICF, {num_condizioni_vas} condizioni). Se condizione = dolore → VAS dolore. Solo informativo, non usato per lo score."
                )
                st.caption(f"💊 **Intensità/gravità condizione** (0=minima, 10=massima; se dolore = VAS dolore)")
                st.caption(f"📋 Media {num_condizioni_vas} condizioni (solo informativo)")
            else:
                st.metric("VAS condizione (media)", "N/D")
                st.caption("💊 Intensità/gravità per condizione")
                st.caption("Nessuna condizione con VAS")
        
        # Spiegazione dettagliata
        with st.expander("ℹ️ Modello a tre concetti (PHS, VAS condizione, VAS dolore)", expanded=False):
            st.markdown("""
            **Tre concetti distinti (NON combinati):**
            
            1. **PHS - Perceived Health Score / Salute percepita** ⭐ **USATO PER LO SCORE**
               - **Significato**: Salute percepita generale (un valore per colloquio)
               - **Scala**: 10 = salute ottima, 0 = salute pessima (logica opposta al VAS condizione)
               - Estratto dal colloquio; modificabile in Analisi SOAP
               - Per lo score viene invertito (10-vah) perché 10=ottima=bassa complessità
            
            2. **VAS condizione** (campo vas_condizione per ogni codice ICD/ICF) — solo informativo
               - **Significato**: Intensità/gravità della singola condizione (dolore e/o altro)
               - **Scala**: 0 = assente/minima, 10 = massima
               - Quando la condizione è il dolore → in clinica si chiama **VAS dolore** (stesso valore)
               - Media mostrata qui = media di tutti i vas_condizione; usata per condizioni croniche (VAS > 3)
               - **NON** combinato con PHS per lo score
            """)
        
        # Nota sulle metriche vitali (solo per informazione, non usate per lo score)
        if metriche_vitali:
            vas_metriche = [m for m in metriche_vitali if 'vas' in m.get('tipo_metrica', '').lower() or 'dolore' in m.get('tipo_metrica', '').lower()]
            if vas_metriche:
                st.caption(f"📊 Nota: VAS nelle metriche vitali disponibile ({vas_metriche[0].get('valore', 'N/D')}/10) ma non utilizzato per il calcolo dello score")
        
        # Dettagli interpretazione
        with st.expander("📊 Dettagli Interpretazione Score", expanded=True):
            st.info(f"**{score_complessita['interpretazione']}**")
            st.markdown("""
            **Riferimenti Evidence-Based:**
            - **Dworkin et al. (2005)**: Composite pain scales
            - **Charlson et al. (1987)**: Multimorbidity indices  
            - **Nijs et al. (2021)**: Pain complexity factors
            """)
            
            # Tabella componenti dettagliata
            st.markdown("**Componenti dello Score:**")
            comp_data = []
            for comp, valore in componenti.items():
                peso = '35%' if 'diagnostica' in comp else '40%' if 'sintomi' in comp else '25%' if 'funzionale' in comp else '20%'
                comp_data.append({
                    'Componente': comp.replace('_', ' ').title(),
                    'Punteggio': valore,
                    'Peso': peso
                })
            
            st.table(pd.DataFrame(comp_data))
            
            # Mostra parametri estratti dal colloquio
            parametri_estratti = score_complessita.get('parametri_estratti', {})
            if parametri_estratti:
                st.markdown("---")
                st.markdown("**📋 Parametri di Complessità Estratti dal Colloquio:**")
                
                parametri_trovati = []
                if parametri_estratti.get('qualita_sonno_psqi') is not None:
                    parametri_trovati.append(f"✅ Qualità del sonno (PSQI): {parametri_estratti['qualita_sonno_psqi']}/21")
                if parametri_estratti.get('fatica_fss') is not None:
                    parametri_trovati.append(f"✅ Fatica (FSS): {parametri_estratti['fatica_fss']}/63")
                if parametri_estratti.get('ansia_hads') is not None:
                    parametri_trovati.append(f"✅ Ansia (HADS): {parametri_estratti['ansia_hads']}/21")
                if parametri_estratti.get('depressione_hads') is not None:
                    parametri_trovati.append(f"✅ Depressione (HADS): {parametri_estratti['depressione_hads']}/21")
                if parametri_estratti.get('qualita_vita_sf36') is not None:
                    parametri_trovati.append(f"✅ Qualità della vita (SF-36): {parametri_estratti['qualita_vita_sf36']}/100")
                if parametri_estratti.get('numero_farmaci', 0) > 0:
                    parametri_trovati.append(f"✅ Numero farmaci: {parametri_estratti['numero_farmaci']}")
                if parametri_estratti.get('supporto_sociale'):
                    parametri_trovati.append(f"✅ Supporto sociale: {parametri_estratti['supporto_sociale']}")
                if parametri_estratti.get('comorbidita_multiple'):
                    parametri_trovati.append("✅ Comorbidità multiple: Sì")
                
                # 🆕 TART (Tissue Alteration, Asymmetry, Restriction, Tenderness)
                if parametri_estratti.get('tart_media') is not None:
                    tart_info = f"✅ TART: Media {parametri_estratti['tart_media']:.2f}"
                    if parametri_estratti.get('tart_num_nodi'):
                        tart_info += f" | Nodi: {parametri_estratti['tart_num_nodi']}"
                    if parametri_estratti.get('tart_max'):
                        tart_info += f" | Max: {parametri_estratti['tart_max']:.2f}"
                    parametri_trovati.append(tart_info)
                
                # 🆕 HRV (Heart Rate Variability)
                hrv_params = []
                if parametri_estratti.get('hrv_rmssd') is not None:
                    hrv_params.append(f"RMSSD: {parametri_estratti['hrv_rmssd']:.2f} ms")
                if parametri_estratti.get('hrv_sdnn') is not None:
                    hrv_params.append(f"SDNN: {parametri_estratti['hrv_sdnn']:.2f} ms")
                if parametri_estratti.get('hrv_stress_index') is not None:
                    hrv_params.append(f"Stress Index: {parametri_estratti['hrv_stress_index']:.2f}")
                if parametri_estratti.get('hrv_lf_hf_ratio') is not None:
                    hrv_params.append(f"LF/HF: {parametri_estratti['hrv_lf_hf_ratio']:.2f}")
                
                if hrv_params:
                    hrv_info = f"✅ HRV (Heart Rate Variability): {', '.join(hrv_params)}"
                    if parametri_estratti.get('hrv_data_rilevazione'):
                        hrv_info += f" | Data: {parametri_estratti['hrv_data_rilevazione']}"
                    parametri_trovati.append(hrv_info)
                
                if parametri_trovati:
                    for param in parametri_trovati:
                        st.write(param)
                else:
                    st.info("ℹ️ Nessun parametro di complessità esplicitamente menzionato nel colloquio. Lo score è calcolato solo sui parametri base.")
            
            # Parametri mancanti per valutazione completa
            st.markdown("---")
            st.markdown("**📋 Parametri per Valutazione Completa:**")
            st.markdown("""
            **Parametri attualmente utilizzati:**
            - ✅ VAS condizione (da codici ICD; se condizione = dolore → VAS dolore) - da analisi SOAP o metriche vitali
            - ✅ Durata sintomi (cronicità)
            - ✅ Limitazione funzionale
            - ✅ Giorni compromessi
            - ✅ Numero condizioni ICD-11
            - ✅ Parametri ematochimici (se disponibili)
            - ✅ TART (Tissue Alteration, Asymmetry, Restriction, Tenderness) - peso 2%
            - ✅ HRV (Heart Rate Variability) - peso 3% - RMSSD, SDNN, Stress Index, LF/HF Ratio
            
            **Parametri disponibili ma non ancora integrati:**
            - ⚠️ Mobilità articolare (dalle metriche vitali)
            - ⚠️ Forza muscolare (dalle metriche vitali)
            - ⚠️ Pressione arteriosa (dalle metriche vitali)
            
            **Parametri mancanti per valutazione completa:**
            - ❌ Qualità del sonno (Pittsburgh Sleep Quality Index - PSQI)
            - ❌ Fatica/Fatigue (Fatigue Severity Scale - FSS)
            - ❌ Ansia/Depressione (HADS, PHQ-9, GAD-7)
            - ❌ Qualità della vita (SF-36, EQ-5D)
            - ❌ Uso di farmaci (numero, tipo, compliance)
            - ❌ Supporto sociale (valutazione supporto familiare/sociale)
            - ❌ Comorbidità multiple (indice di comorbilità)
            
            **Raccomandazione:** Aggiungere questi parametri nelle metriche vitali per una valutazione più completa.
            """)
