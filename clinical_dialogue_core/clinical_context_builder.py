import json
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Optional

class ClinicalContextBuilder:
    """
    Costruttore del contesto clinico per AI context-aware
    Integra dati storici, evolutivi e pattern per analisi intelligente
    """
    
    def __init__(self, db_manager, paziente_model, colloquio_model, analisi_model):
        self.db = db_manager
        self.paziente_model = paziente_model
        self.colloquio_model = colloquio_model
        self.analisi_model = analisi_model
    
    def build_complete_context(self, paziente_id: str, current_colloquio_text: str = None) -> Dict:
        """
        Costruisce il contesto clinico completo per analisi AI
        """
        try:
            context = {
                'paziente_id': paziente_id,
                'timestamp_analisi': datetime.now().isoformat(),
                'contesto_evolutivo': self._build_evolutionary_context(paziente_id),
                'dati_biometrici': self._extract_biometric_context(paziente_id),
                'pattern_clinici': self._extract_clinical_patterns(paziente_id),
                'timeline_sintomi': self._build_symptom_timeline(paziente_id),
                'raccomandazioni_attive': self._get_active_recommendations(paziente_id),
                'contesto_corrente': {}
            }
            
            # Aggiungi contesto del colloquio corrente se disponibile
            if current_colloquio_text:
                context['contesto_corrente'] = {
                    'testo_colloquio': current_colloquio_text[:2000],  # Limite per AI
                    'temi_rilevanti': self._extract_relevant_themes(current_colloquio_text),
                    'urgenza_rilevata': self._detect_urgency_level(current_colloquio_text)
                }
            
            return context
            
        except Exception as e:
            print(f"❌ Errore nella costruzione contesto clinico: {e}")
            return self._build_fallback_context(paziente_id)
    
    def _build_evolutionary_context(self, paziente_id: str) -> Dict:
        """
        Costruisce il contesto evolutivo del paziente
        """
        try:
            evolutivo = {
                'storia_clinica': {},
                'andamento_sintomi': [],
                'efficacia_trattamenti': [],
                'trend_complessivo': 'stabile'
            }
            
            # Recupera analisi storiche (aumentato a 10 per migliore contesto)
            analisi_storiche = self.analisi_model.get_analisi_con_colloquio(paziente_id, limit=10)
            
            if not analisi_storiche:
                evolutivo['storia_clinica'] = {'primo_incontro': True}
                return evolutivo
            
            # Analizza l'evoluzione nel tempo
            evolutivo['numero_incontri'] = len(analisi_storiche)
            evolutivo['primo_incontro'] = analisi_storiche[-1]['data_colloquio']
            evolutivo['ultimo_incontro'] = analisi_storiche[0]['data_colloquio']
            
            # Estrai evoluzione sintomi dalle analisi SOAP
            sintomi_tracker = {}
            
            for analisi in analisi_storiche:
                if not analisi.get('analisi_soap'):
                    continue
                    
                soap = analisi['analisi_soap']
                data_colloquio = analisi['data_colloquio']
                
                # Analizza sintomi subjective
                if 'subjective' in soap and 'descrizione_sintomi' in soap['subjective']:
                    sintomi = self._extract_symptoms_from_text(soap['subjective']['descrizione_sintomi'])
                    for sintomo, intensita in sintomi.items():
                        if sintomo not in sintomi_tracker:
                            sintomi_tracker[sintomo] = []
                        sintomi_tracker[sintomo].append({
                            'data': data_colloquio,
                            'intensita': intensita,
                            'colloquio_id': analisi['colloquio_id']
                        })
            
            # Costruisci andamento sintomi
            for sintomo, rilevazioni in sintomi_tracker.items():
                if len(rilevazioni) >= 2:
                    trend = self._calculate_symptom_trend(rilevazioni)
                    evolutivo['andamento_sintomi'].append({
                        'sintomo': sintomo,
                        'trend': trend['direzione'],
                        'variazione_intensita': trend['variazione'],
                        'stabilita': trend['stabilita'],
                        'ultima_rilevazione': rilevazioni[0]['data']
                    })
            
            # Calcola trend complessivo
            evolutivo['trend_complessivo'] = self._calculate_overall_trend(evolutivo['andamento_sintomi'])
            
            return evolutivo
            
        except Exception as e:
            print(f"❌ Errore nella costruzione contesto evolutivo: {e}")
            return {}
    
    def _extract_biometric_context(self, paziente_id: str) -> Dict:
        """
        Estrae il contesto biometrico e funzionale del paziente
        """
        try:
            biometrico = {
                'dati_myoton': [],
                'dati_stabilometria': [],
                'dati_hrv': [],
                'limiti_funzionali': []
            }
            
            # Recupera dati Myoton (se disponibili)
            try:
                myoton_data = self.db.get_misurazioni_myoton_paziente(paziente_id, limit=10)
                if myoton_data:
                    biometrico['dati_myoton'] = self._process_myoton_data(myoton_data)
            except Exception as e:
                print(f"⚠️ Dati Myoton non disponibili: {e}")
            
            # Recupera dati Stabilometria (se disponibili)
            try:
                stabilometria_data = self.db.get_sessioni_stabilometria_complete(paziente_id, limit=5)
                if stabilometria_data:
                    biometrico['dati_stabilometria'] = self._process_stabilometria_data(stabilometria_data)
            except Exception as e:
                print(f"⚠️ Dati Stabilometria non disponibili: {e}")
            
            # Recupera dati HRV (se disponibili)
            try:
                hrv_data = self.db.get_hrv_paziente(paziente_id, limit=10)
                if hrv_data:
                    biometrico['dati_hrv'] = self._process_hrv_data(hrv_data)
            except Exception as e:
                print(f"⚠️ Dati HRV non disponibili: {e}")
            
            return biometrico
            
        except Exception as e:
            print(f"❌ Errore nell'estrazione contesto biometrico: {e}")
            return {}
    
    def _extract_clinical_patterns(self, paziente_id: str) -> List[Dict]:
        """
        Estrae pattern clinici ricorrenti dal storico
        """
        try:
            patterns = []
            
            # Recupera tutti i colloqui
            colloqui = self.colloquio_model.get_colloqui_paziente(paziente_id)
            
            if len(colloqui) < 2:
                return patterns
            
            # Analizza pattern temporali
            pattern_temporale = self._analyze_temporal_patterns(colloqui)
            if pattern_temporale:
                patterns.append(pattern_temporale)
            
            # Analizza pattern sintomatologici
            pattern_sintomi = self._analyze_symptom_patterns(colloqui)
            if pattern_sintomi:
                patterns.append(pattern_sintomi)
            
            # Analizza pattern funzionali
            pattern_funzionale = self._analyze_functional_patterns(colloqui)
            if pattern_funzionale:
                patterns.append(pattern_funzionale)
            
            return patterns
            
        except Exception as e:
            print(f"❌ Errore nell'estrazione pattern clinici: {e}")
            return []
    
    def _build_symptom_timeline(self, paziente_id: str) -> List[Dict]:
        """
        Costruisce una timeline dettagliata dei sintomi
        """
        try:
            timeline = []
            
            # Recupera analisi con colloqui
            analisi_con_colloqui = self.analisi_model.get_analisi_con_colloquio(paziente_id, limit=10)
            
            for analisi in analisi_con_colloqui:
                if not analisi.get('analisi_soap'):
                    continue
                
                evento = {
                    'data': analisi['data_colloquio'],
                    'tipo_colloquio': analisi.get('tipo_colloquio', 'Generico'),
                    'sintomi_principali': [],
                    'limiti_funzionali': [],
                    'interventi_proposti': []
                }
                
                soap = analisi['analisi_soap']
                
                # Estrai sintomi da subjective
                if 'subjective' in soap:
                    subjective = soap['subjective']
                    if 'descrizione_sintomi' in subjective:
                        sintomi = self._extract_symptoms_from_text(subjective['descrizione_sintomi'])
                        evento['sintomi_principali'] = [
                            {'sintomo': k, 'intensita': v} 
                            for k, v in sintomi.items()
                        ]
                
                # Estrai limiti funzionali da objective
                if 'objective' in soap:
                    objective = soap['objective']
                    if 'limitazioni_funzionali' in objective:
                        evento['limiti_funzionali'] = self._extract_functional_limits(
                            objective['limitazioni_funzionali']
                        )
                
                # Estrai interventi da plan
                if 'plan' in soap:
                    plan = soap['plan']
                    if 'raccomandazioni_immediate' in plan:
                        evento['interventi_proposti'] = plan['raccomandazioni_immediate']
                
                timeline.append(evento)
            
            return sorted(timeline, key=lambda x: x['data'], reverse=True)
            
        except Exception as e:
            print(f"❌ Errore nella costruzione timeline sintomi: {e}")
            return []
    
    def _get_active_recommendations(self, paziente_id: str) -> List[Dict]:
        """
        Recupera raccomandazioni attive dal storico
        """
        try:
            raccomandazioni = []
            
            # Recupera l'ultima analisi
            analisi_recenti = self.analisi_model.get_analisi_paziente(paziente_id)
            if not analisi_recenti:
                return raccomandazioni
            
            ultima_analisi = analisi_recenti[0]
            if not ultima_analisi.get('analisi_soap'):
                return raccomandazioni
            
            soap = ultima_analisi['analisi_soap']
            
            # Estrai raccomandazioni dal plan
            if 'plan' in soap:
                plan = soap['plan']
                
                if 'raccomandazioni_immediate' in plan:
                    for racc in plan['raccomandazioni_immediate']:
                        raccomandazioni.append({
                            'tipo': 'immediata',
                            'testo': racc,
                            'priorita': 'alta',
                            'data_riferimento': ultima_analisi['data_analisi']
                        })
                
                if 'esami_consigliati' in plan:
                    for esame in plan['esami_consigliati']:
                        raccomandazioni.append({
                            'tipo': 'esame',
                            'testo': f"Esame consigliato: {esame}",
                            'priorita': 'media',
                            'data_riferimento': ultima_analisi['data_analisi']
                        })
            
            return raccomandazioni
            
        except Exception as e:
            print(f"❌ Errore nel recupero raccomandazioni attive: {e}")
            return []
    
    def _extract_symptoms_from_text(self, text: str) -> Dict[str, int]:
        """
        Estrae sintomi e intensità dal testo (semplificato)
        """
        sintomi = {}
        
        if not text:
            return sintomi
        
        text_lower = text.lower()
        
        # Mappa termini di intensità
        intensita_termini = {
            'lieve': 2, 'leggero': 2, 'modesto': 2,
            'moderato': 4, 'medio': 4,
            'forte': 6, 'intenso': 6, 'severa': 6, 'severità': 6,
            'acuto': 8, 'lancinante': 8, 'insopportabile': 10
        }
        
        # Sintomi comuni da cercare
        sintomi_comuni = [
            'dolore', 'rigidità', 'tensione', 'formicolio', 'debolezza',
            'infiammazione', 'gonfiore', 'limitazione', 'instabilità'
        ]
        
        for sintomo in sintomi_comuni:
            if sintomo in text_lower:
                # Cerca termini di intensità vicini al sintomo
                intensita = 3  # Default
                parole = text_lower.split()
                
                for i, parola in enumerate(parole):
                    if sintomo in parola:
                        # Controlla parole vicine per intensità
                        for j in range(max(0, i-2), min(len(parole), i+3)):
                            if parole[j] in intensita_termini:
                                intensita = max(intensita, intensita_termini[parole[j]])
                
                sintomi[sintomo] = intensita
        
        return sintomi
    
    def _extract_functional_limits(self, text: str) -> List[str]:
        """
        Estrae limiti funzionali dal testo
        """
        if not text:
            return []
        
        limits = []
        text_lower = text.lower()
        
        limiti_comuni = [
            'camminare', 'salire scale', 'sollevare', 'piegarsi',
            'girarsi', 'stare in piedi', 'sedersi', 'sdraiarsi'
        ]
        
        for limite in limiti_comuni:
            if limite in text_lower:
                limits.append(limite)
        
        return limits
    
    def _calculate_symptom_trend(self, rilevazioni: List[Dict]) -> Dict:
        """
        Calcola il trend di un sintomo nel tempo
        """
        if len(rilevazioni) < 2:
            return {'direzione': 'stabile', 'variazione': 0, 'stabilita': 'alta'}
        
        # Ordina per data (più recente prima)
        rilevazioni_ordinate = sorted(rilevazioni, key=lambda x: x['data'], reverse=True)
        
        # Confronta le ultime due rilevazioni
        ultima = rilevazioni_ordinate[0]['intensita']
        penultima = rilevazioni_ordinate[1]['intensita']
        
        variazione = ultima - penultima
        variazione_percentuale = (variazione / penultima * 100) if penultima > 0 else 0
        
        if abs(variazione_percentuale) < 10:
            return {'direzione': 'stabile', 'variazione': variazione_percentuale, 'stabilita': 'alta'}
        elif variazione > 0:
            return {'direzione': 'peggioramento', 'variazione': variazione_percentuale, 'stabilita': 'media'}
        else:
            return {'direzione': 'miglioramento', 'variazione': variazione_percentuale, 'stabilita': 'media'}
    
    def _calculate_overall_trend(self, andamento_sintomi: List[Dict]) -> str:
        """
        Calcola il trend complessivo basato su tutti i sintomi
        """
        if not andamento_sintomi:
            return 'dati_insufficienti'
        
        miglioramenti = sum(1 for s in andamento_sintomi if s['trend'] == 'miglioramento')
        peggioramenti = sum(1 for s in andamento_sintomi if s['trend'] == 'peggioramento')
        
        if miglioramenti > peggioramenti:
            return 'miglioramento'
        elif peggioramenti > miglioramenti:
            return 'peggioramento'
        else:
            return 'stabile'
    
    def _analyze_temporal_patterns(self, colloqui: List[Dict]) -> Optional[Dict]:
        """
        Analizza pattern temporali negli incontri
        """
        if len(colloqui) < 3:
            return None
        
        # Calcola intervalli tra incontri
        date_colloqui = []
        for colloquio in colloqui:
            try:
                data = datetime.strptime(colloquio['data_colloquio'], '%Y-%m-%d %H:%M:%S')
                date_colloqui.append(data)
            except:
                continue
        
        if len(date_colloqui) < 3:
            return None
        
        date_colloqui.sort(reverse=True)
        
        # Calcola intervalli medi
        intervalli = []
        for i in range(len(date_colloqui)-1):
            intervallo = (date_colloqui[i] - date_colloqui[i+1]).days
            intervalli.append(intervallo)
        
        intervallo_medio = sum(intervalli) / len(intervalli)
        
        return {
            'tipo_pattern': 'temporale',
            'descrizione': f'Intervallo medio tra incontri: {intervallo_medio:.1f} giorni',
            'frequenza_rilevazione': len(intervalli),
            'intervallo_medio_giorni': intervallo_medio,
            'regolarita': 'alta' if max(intervalli) - min(intervalli) < 7 else 'media'
        }
    
    def _analyze_symptom_patterns(self, colloqui: List[Dict]) -> Optional[Dict]:
        """
        Analizza pattern sintomatologici ricorrenti
        """
        # Implementazione semplificata - in produzione usare AI
        return None
    
    def _analyze_functional_patterns(self, colloqui: List[Dict]) -> Optional[Dict]:
        """
        Analizza pattern funzionali ricorrenti
        """
        # Implementazione semplificata - in produzione usare AI
        return None
    
    def _extract_relevant_themes(self, text: str) -> List[str]:
        """
        Estrae temi rilevanti dal testo del colloquio
        """
        if not text:
            return []
        
        text_lower = text.lower()
        temi = []
        
        temi_comuni = {
            'dolore': ['dolore', 'male', 'fastidio', 'sofferenza'],
            'mobilità': ['camminare', 'muovere', 'spostare', 'alzare', 'piegare'],
            'lavoro': ['lavoro', 'ufficio', 'attività', 'professionale'],
            'sonno': ['dormire', 'sonno', 'notte', 'riposo'],
            'stress': ['stress', 'ansia', 'preoccupazione', 'tensione']
        }
        
        for tema, parole in temi_comuni.items():
            for parola in parole:
                if parola in text_lower:
                    temi.append(tema)
                    break
        
        return list(set(temi))  # Rimuovi duplicati
    
    def _detect_urgency_level(self, text: str) -> str:
        """
        Rileva il livello di urgenza dal testo
        """
        if not text:
            return 'bassa'
        
        text_lower = text.lower()
        
        indicatori_urgenza = {
            'critica': ['emergenza', 'urgente', 'immediato', 'ospedale', 'pronto soccorso'],
            'alta': ['forte dolore', 'improvviso', 'peggioramento rapido', 'incapace'],
            'media': ['persistente', 'costante', 'intermittente', 'fastidio']
        }
        
        for livello, indicatori in indicatori_urgenza.items():
            for indicatore in indicatori:
                if indicatore in text_lower:
                    return livello
        
        return 'bassa'
    
    def _process_myoton_data(self, myoton_data: List) -> List[Dict]:
        """Processa dati Myoton per il contesto"""
        processed = []
        for data in myoton_data[:3]:  # Limita a 3 misurazioni recenti
            processed.append({
                'muscolo': data.get('muscolo', ''),
                'stiffness': data.get('stiffness', 0),
                'elasticity': data.get('elasticity_index', 0),
                'data_rilevazione': data.get('data_rilevazione', '')
            })
        return processed
    
    def _process_stabilometria_data(self, stabilometria_data: List) -> List[Dict]:
        """Processa dati Stabilometria per il contesto"""
        processed = []
        for data in stabilometria_data[:2]:  # Limita a 2 sessioni recenti
            processed.append({
                'data_sessione': data.get('data_sessione', ''),
                'profilo_clinico': data.get('profilo_clinico', ''),
                'punteggio_stabilita': data.get('punteggio_stabilita', 0),
                'bilanciamento': data.get('bilanciamento', '')
            })
        return processed
    
    def _process_hrv_data(self, hrv_data: List) -> List[Dict]:
        """Processa dati HRV per il contesto"""
        processed = []
        for data in hrv_data[:5]:  # Limita a 5 rilevazioni recenti
            processed.append({
                'data_rilevazione': data.get('data_rilevazione', ''),
                'rmssd': data.get('rmssd', 0),
                'stress_index': data.get('stress_index', 0),
                'fase_test': data.get('fase_test', '')
            })
        return processed
    
    def _build_fallback_context(self, paziente_id: str) -> Dict:
        """
        Costruisce un contesto di fallback minimale
        """
        return {
            'paziente_id': paziente_id,
            'timestamp_analisi': datetime.now().isoformat(),
            'contesto_evolutivo': {'primo_incontro': True},
            'dati_biometrici': {},
            'pattern_clinici': [],
            'timeline_sintomi': [],
            'raccomandazioni_attive': [],
            'contesto_corrente': {},
            'note': 'Contesto costruito in modalità fallback - dati limitati'
        }
