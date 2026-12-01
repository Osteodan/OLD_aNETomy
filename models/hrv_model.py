import sqlite3
from datetime import datetime
import json
import numpy as np
from scipy import signal
from scipy.fft import fft, fftfreq

try:
    from core.privacy_anonymizer import PrivacyAnonymizer
except ImportError:
    PrivacyAnonymizer = None

class HRVModel:
    def __init__(self, db_manager):
        self.db = db_manager
        self._anonymizer = PrivacyAnonymizer() if PrivacyAnonymizer else None

    def _anonimizza_testo_hrv(self, testo, paziente_id):
        """Anonimizza testo (condizioni/note) da file .hrd che possono contenere nome/cognome."""
        if not testo or not isinstance(testo, str) or not testo.strip():
            return testo
        if not self._anonymizer:
            return testo
        try:
            anon, _ = self._anonymizer.anonymize_text(testo.strip(), paziente_id=paziente_id)
            return anon.strip() if anon else testo
        except Exception:
            return testo

    def salva_rilevazione_hrv(self, paziente_id, data_rilevazione, tipo_analisi, fase_test,
                             sdnn, rmssd, pnn50, lf_power, hf_power, lf_hf_ratio,
                             lf_nu, hf_nu, mean_hr, stress_index, total_power=None,
                             vlf_power=None, durata_rilevazione=None, condizioni_rilevazione=None,
                             note=None, operatore_id=None):
        """Salva una rilevazione HRV nel database. Condizioni e note vengono anonimizzate (i file .hrd possono contenere nome/cognome)."""
        if condizioni_rilevazione:
            condizioni_rilevazione = self._anonimizza_testo_hrv(condizioni_rilevazione, paziente_id)
        if note:
            note = self._anonimizza_testo_hrv(note, paziente_id)
        return self.db.salva_rilevazione_hrv(
            paziente_id=paziente_id,
            data_rilevazione=data_rilevazione,
            tipo_analisi=tipo_analisi,
            fase_test=fase_test,
            sdnn=sdnn,
            rmssd=rmssd,
            pnn50=pnn50,
            lf_power=lf_power,
            hf_power=hf_power,
            lf_hf_ratio=lf_hf_ratio,
            lf_nu=lf_nu,
            hf_nu=hf_nu,
            mean_hr=mean_hr,
            stress_index=stress_index,
            total_power=total_power,
            vlf_power=vlf_power,
            durata_rilevazione=durata_rilevazione,
            condizioni_rilevazione=condizioni_rilevazione,
            note=note,
            operatore_id=operatore_id
        )
    
    def esiste_rilevazione_hrv(self, paziente_id, data_rilevazione, condizioni_rilevazione=None):
        """Verifica se esiste già una rilevazione con stessa data e condizioni (evita duplicati)."""
        return self.db.esiste_rilevazione_hrv(paziente_id, data_rilevazione, condizioni_rilevazione)

    def get_hrv_paziente(self, paziente_id, limit=100):
        """Recupera i dati HRV di un paziente"""
        return self.db.get_hrv_paziente(paziente_id, limit)

    def elimina_rilevazione_hrv(self, hrv_id, paziente_id=None):
        """Elimina una singola rilevazione HRV (per correzione acquisizioni errate)."""
        return self.db.elimina_rilevazione_hrv(hrv_id, paziente_id)

    def get_hrv_per_fase(self, paziente_id, fase_test, limit=10):
        """Recupera i dati HRV per una specifica fase"""
        return self.db.get_hrv_per_fase(paziente_id, fase_test, limit)
    
    def analizza_correlazione_hrv_soap(self, sintesi_hrv, soap_data):
        """
        Correla dati HRV con dati SOAP e restituisce interpretazioni cliniche.
        Le correlazioni dipendono da SOAP (es. affaticamento + VLF bassa); il significato clinico
        di parametri come VLF viene sempre riportato quando i dati sono validi, prescindendo dalla soglia.
        """
        correlazioni = []
        
        # Interpretazione clinica VLF sempre riportata quando i dati sono validi (non dipende da SOAP)
        vlf_power = sintesi_hrv.get('parametri_basali', {}).get('vlf_power') or \
                    sintesi_hrv.get('parametri_medi', {}).get('vlf_power', 0)
        total_power = sintesi_hrv.get('parametri_basali', {}).get('total_power') or \
                      sintesi_hrv.get('parametri_medi', {}).get('total_power', 0)
        vlf_power = vlf_power if vlf_power is not None else 0.0
        total_power = total_power if total_power is not None else 0.0
        if total_power > 0:
            vlf_percentuale = (vlf_power / total_power) * 100
            if vlf_percentuale < 20:
                correlazioni.append({
                    'tipo': 'interpretazione_clinica',
                    'severita': 'alta',
                    'titolo': 'VLF ridotta - Riserve sistemiche',
                    'messaggio': f"Potenza VLF {vlf_percentuale:.1f}% del totale (sotto soglia 20%). "
                                f"Indica possibile esaurimento delle riserve energetiche sistemiche. "
                                f"La VLF rappresenta la salute metabolica a lungo termine e la capacità "
                                f"di prevenire infortuni; un valore ridotto suggerisce di valutare recupero e carico.",
                    'parametri': {'vlf_percentuale': vlf_percentuale, 'total_power': total_power}
                })
            else:
                correlazioni.append({
                    'tipo': 'interpretazione_clinica',
                    'severita': 'bassa',
                    'titolo': 'VLF nella norma - Riserve sistemiche',
                    'messaggio': f"Potenza VLF {vlf_percentuale:.1f}% del totale (nella norma). "
                                f"Riserve energetiche sistemiche adeguate. La VLF rappresenta la salute "
                                f"metabolica a lungo termine e la capacità di prevenire infortuni.",
                    'parametri': {'vlf_percentuale': vlf_percentuale, 'total_power': total_power}
                })
        
        if not soap_data or not isinstance(soap_data, dict):
            return correlazioni
        
        # Estrai dati da tutte le sezioni SOAP rilevanti
        subjective = soap_data.get('subjective', {})
        assessment = soap_data.get('assessment', {})
        
        # Estrai testo descrittivo da multiple fonti
        descrizione_sintomi = subjective.get('descrizione_sintomi', '') if subjective else ''
        storia_clinica = subjective.get('storia_clinica', '') if subjective else ''
        
        # Estrai anche da assessment (osservazioni, ipotesi diagnostiche, ecc.)
        osservazioni_chiave = assessment.get('osservazioni_chiave', '') if assessment else ''
        osservazioni_specifiche = assessment.get('osservazioni_specifiche', []) if assessment else []
        ipotesi_diagnostiche = assessment.get('ipotesi_diagnostiche', []) if assessment else []
        
        # Converti liste in testo
        osservazioni_specifiche_text = ' '.join([str(obs) for obs in osservazioni_specifiche]) if isinstance(osservazioni_specifiche, list) else ''
        ipotesi_diagnostiche_text = ' '.join([str(ip) for ip in ipotesi_diagnostiche]) if isinstance(ipotesi_diagnostiche, list) else ''
        
        # Combina tutto il testo per la ricerca
        testo_completo = f"{descrizione_sintomi} {storia_clinica} {osservazioni_chiave} {osservazioni_specifiche_text} {ipotesi_diagnostiche_text}".lower()
        
        # Estrai parametri HRV
        lf_hf_ratio = sintesi_hrv.get('parametri_basali', {}).get('lf_hf_ratio') or \
                      sintesi_hrv.get('parametri_medi', {}).get('lf_hf_ratio', 0)
        rmssd = sintesi_hrv.get('parametri_basali', {}).get('rmssd') or \
                sintesi_hrv.get('parametri_medi', {}).get('rmssd', 0)
        
        # Correlazione 1: Bruxismo + LF/HF > 4.0
        if any(term in testo_completo for term in ['bruxismo', 'digrignamento', 'digrigna']):
            if lf_hf_ratio > 4.0:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'alta',
                    'titolo': 'Correlazione Bruxismo - Iperattivazione Simpatica',
                    'messaggio': f"Correlazione rilevata: l'iper-attivazione simpatica (LF/HF Ratio {lf_hf_ratio:.2f}) conferma l'origine tensiva del bruxismo riferito. Il sistema autonomico mostra una predominanza simpatica che può contribuire alla tensione muscolare masticatoria.",
                    'parametri': {
                        'sintomo_soap': 'Bruxismo',
                        'lf_hf_ratio': lf_hf_ratio,
                        'rmssd': rmssd
                    }
                })
        
        # Correlazione 2: Cefalea + LF/HF > 4.0
        if any(term in testo_completo for term in ['cefalea', 'mal di testa', 'emicrania', 'cefalee']):
            if lf_hf_ratio > 4.0:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'alta',
                    'titolo': 'Correlazione Cefalea - Iperattivazione Simpatica',
                    'messaggio': f"Correlazione rilevata: l'iper-attivazione simpatica (LF/HF Ratio {lf_hf_ratio:.2f}) conferma l'origine tensiva dei sintomi riferiti. Il sistema autonomico mostra una predominanza simpatica che può essere correlata alla tensione muscolare e alla cefalea.",
                    'parametri': {
                        'sintomo_soap': 'Cefalea',
                        'lf_hf_ratio': lf_hf_ratio,
                        'rmssd': rmssd
                    }
                })
        
        # Correlazione 3: Stress/Ansia + LF/HF > 4.0
        if any(term in testo_completo for term in ['stress', 'ansia', 'tensione', 'nervosismo', 'agitazione']):
            if lf_hf_ratio > 4.0:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'media',
                    'titolo': 'Correlazione Stress/Ansia - Iperattivazione Simpatica',
                    'messaggio': f"I dati HRV confermano lo stato di iperattivazione simpatica (LF/HF Ratio {lf_hf_ratio:.2f}) correlato ai sintomi di stress/ansia riferiti. Il sistema autonomico è in uno stato di allerta elevato.",
                    'parametri': {
                        'sintomo_soap': 'Stress/Ansia',
                        'lf_hf_ratio': lf_hf_ratio,
                        'rmssd': rmssd
                    }
                })
        
        # Correlazione 4: Affaticamento + RMSSD basso
        if any(term in testo_completo for term in ['affaticamento', 'stanchezza', 'fatica', 'esaurimento']):
            if rmssd < 30:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'media',
                    'titolo': 'Correlazione Affaticamento - Bassa Variabilità',
                    'messaggio': f"I dati HRV mostrano una ridotta capacità di adattamento (RMSSD {rmssd:.1f} ms) che conferma i sintomi di affaticamento riferiti. Il sistema autonomico ha difficoltà nel recupero.",
                    'parametri': {
                        'sintomo_soap': 'Affaticamento',
                        'lf_hf_ratio': lf_hf_ratio,
                        'rmssd': rmssd
                    }
                })
            
            # 🆕 Correlazione 4b: Affaticamento + VLF ridotta (validazione biometrica)
            vlf_power = sintesi_hrv.get('parametri_basali', {}).get('vlf_power') or \
                        sintesi_hrv.get('parametri_medi', {}).get('vlf_power', 0)
            total_power = sintesi_hrv.get('parametri_basali', {}).get('total_power') or \
                          sintesi_hrv.get('parametri_medi', {}).get('total_power', 0)
            
            # Gestisci None e assicura valori numerici
            vlf_power = vlf_power if vlf_power is not None else 0.0
            total_power = total_power if total_power is not None else 0.0
            
            if total_power > 0:
                vlf_percentuale = (vlf_power / total_power) * 100
                if vlf_percentuale < 20:
                    correlazioni.append({
                        'tipo': 'correlazione_clinica',
                        'severita': 'alta',
                        'titolo': 'Validazione Sintomo: Affaticamento Sistemico',
                        'messaggio': f"L'affaticamento riferito è validato biometricamente da una bassa potenza VLF "
                                    f"({vlf_percentuale:.1f}% della potenza totale), indicando un esaurimento delle "
                                    f"riserve energetiche sistemiche. La VLF rappresenta la salute metabolica a lungo "
                                    f"termine e la capacità di prevenire infortuni. Un valore ridotto conferma che "
                                    f"l'affaticamento non è solo percepito ma riflette una reale compromissione delle "
                                    f"riserve biologiche profonde.",
                        'parametri': {
                            'sintomo_soap': 'Affaticamento',
                            'vlf_power': vlf_power,
                            'vlf_percentuale': vlf_percentuale,
                            'total_power': total_power,
                            'rmssd': rmssd
                        }
                    })
        
        # 🆕 Correlazione 5: Affaticamento + Delta RMSSD negativo significativo (predittiva)
        if any(term in testo_completo for term in ['affaticamento', 'stanchezza', 'fatica', 'esaurimento']):
            delta_rmssd = sintesi_hrv.get('delta_efficacia', {}).get('rmssd', {})
            delta_perc = delta_rmssd.get('delta_percentuale', 0)
            if delta_perc < -50:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'alta',
                    'titolo': 'Validazione Sintomo: Affaticamento Post-Trattamento',
                    'messaggio': f"I dati HRV confermano che la stanchezza riferita è legata a una reale "
                                f"riduzione delle risorse adattative post-trattamento (riduzione RMSSD: "
                                f"{abs(delta_perc):.1f}%). Il sistema autonomico ha utilizzato risorse "
                                f"significative per integrare il trattamento. La stanchezza è quindi "
                                f"confermata da una reale riduzione delle capacità adattative misurate.",
                    'parametri': {
                        'sintomo_soap': 'Affaticamento',
                        'delta_rmssd_percentuale': delta_perc,
                        'rmssd_basale': delta_rmssd.get('basale', 0),
                        'rmssd_bilanciamento': delta_rmssd.get('bilanciamento', 0)
                    }
                })
        
        # 🆕 Correlazione 6: Difficoltà posizionali + RMSSD basso (predittiva)
        if any(term in testo_completo for term in ['difficoltà a girarsi', 'girarsi nel letto', 'cambiare posizione', 'fa i salti mortali']):
            rmssd_bilanciamento = sintesi_hrv.get('parametri_bilanciamento', {}).get('rmssd', 0)
            if rmssd_bilanciamento < 20:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'media',
                    'titolo': 'Correlazione: Rigidità Notturna e Basso Tono Vagale',
                    'messaggio': f"La difficoltà a cambiare posizione durante la notte è correlata a un "
                                f"basso tono vagale misurato durante il tentativo di rilascio dei tessuti "
                                f"(RMSSD: {rmssd_bilanciamento:.1f} ms). La rigidità notturna può essere "
                                f"una conseguenza della ridotta capacità di adattamento del sistema autonomico. "
                                f"Il sistema mostra difficoltà nell'integrare i movimenti durante il rilascio.",
                    'parametri': {
                        'sintomo_soap': 'Difficoltà posizionali',
                        'rmssd_bilanciamento': rmssd_bilanciamento
                    }
                })
        
        # 🆕 Correlazione 7: Gonfiore + Bassa variabilità (predittiva)
        if any(term in testo_completo for term in ['gonfio', 'gonfiore', 'gonfia', 'sensazione di gonfiore']):
            rmssd_bilanciamento = sintesi_hrv.get('parametri_bilanciamento', {}).get('rmssd', 0)
            if rmssd_bilanciamento < 25:
                correlazioni.append({
                    'tipo': 'correlazione_clinica',
                    'severita': 'media',
                    'titolo': 'Correlazione: Gonfiore e Disfunzione Autonomica',
                    'messaggio': f"La sensazione di gonfiore riferita è correlata a una ridotta variabilità "
                                f"autonomica (RMSSD: {rmssd_bilanciamento:.1f} ms). Il sistema autonomico "
                                f"mostra difficoltà nella regolazione delle funzioni viscerali, che può "
                                f"contribuire alla sensazione di gonfiore.",
                    'parametri': {
                        'sintomo_soap': 'Gonfiore',
                        'rmssd_bilanciamento': rmssd_bilanciamento
                    }
                })
        
        return correlazioni
    
    def salva_sessione_hrv(self, paziente_id, protocollo_utilizzato, fasi_completate, 
                          dati_completi, interpretazione_ai=None, note_cliniche=None, 
                          operatore_id=None):
        """Salva una sessione HRV completa"""
        return self.db.salva_sessione_hrv(
            paziente_id, protocollo_utilizzato, fasi_completate,
            dati_completi, interpretazione_ai, note_cliniche, operatore_id
        )
    
    def get_sessioni_hrv_paziente(self, paziente_id, limit=20):
        """Recupera le sessioni HRV di un paziente"""
        return self.db.get_sessioni_hrv_paziente(paziente_id, limit)
    
    def get_hrv_periodo_comparativo(self, paziente_id, data_inizio, data_fine):
        """Recupera dati HRV per analisi comparativa di periodo"""
        dati_hrv = self.get_hrv_paziente(paziente_id, limit=100)
        
        # Filtra per periodo
        dati_periodo = []
        for hrv in dati_hrv:
            try:
                data_rilevazione = hrv.get('data_rilevazione')
                if not data_rilevazione:
                    continue
                
                # Gestisce sia stringhe che oggetti date
                if isinstance(data_rilevazione, str):
                    data_hrv = datetime.strptime(data_rilevazione, '%Y-%m-%d').date()
                elif hasattr(data_rilevazione, 'date'):
                    data_hrv = data_rilevazione.date() if hasattr(data_rilevazione, 'date') else data_rilevazione
                else:
                    continue
                
                if data_inizio <= data_hrv <= data_fine:
                    dati_periodo.append(hrv)
            except (ValueError, TypeError, AttributeError):
                # Salta record con data non valida
                continue
        
        return dati_periodo
    
    def get_hrv_raggruppati_per_sessione(self, paziente_id):
        """
        Raggruppa i dati HRV per sessione (stessa data) e ordina per data.
        La chiave è sempre normalizzata a YYYY-MM-DD (string) per coerenza tra timeline e Sessioni Complete.
        Returns: dict con chiave=data_rilevazione (YYYY-MM-DD), valore=list di rilevazioni
        """
        dati_hrv = self.get_hrv_paziente(paziente_id, limit=100)
        
        sessioni = {}
        for hrv in dati_hrv:
            data_raw = hrv.get('data_rilevazione')
            if data_raw is None:
                continue
            data = str(data_raw).strip()[:10]
            if not data or len(data) < 10:
                continue
            if data not in sessioni:
                sessioni[data] = []
            sessioni[data].append(hrv)
        
        # Ordina le rilevazioni di ogni sessione per id ASC (cronologico: prima in tempo = iniziale, ultima = finale)
        for data in sessioni:
            sessioni[data].sort(key=lambda r: (r.get('id') or 0))
        
        # Ordina le sessioni per data (più recente prima)
        sessioni_ordinate = dict(sorted(sessioni.items(), key=lambda x: x[0], reverse=True))
        
        return sessioni_ordinate
    
    def analizza_sessione_hrv(self, rilevazioni_sessione, paziente_id=None, target_clinici=None):
        """
        Analizza una sessione HRV con multiple condizioni e genera una sintesi interpretativa
        MIGLIORATO: Analisi segmentata per fase, priorità alla fase basale (riposo)
        
        Args:
            rilevazioni_sessione: Lista di rilevazioni HRV della stessa sessione
            paziente_id: ID del paziente (opzionale, per integrazione cross-data)
            target_clinici: Dizionario con target clinici personalizzati (opzionale, se None e paziente_id disponibile, recupera automaticamente)
            
        Returns:
            dict: Sintesi analitica della sessione con analisi segmentata
        """
        if not rilevazioni_sessione or len(rilevazioni_sessione) == 0:
            return {'errore': 'Nessuna rilevazione nella sessione'}
        
        # 🆕 5. PERSONALIZZAZIONE RANGE: Recupera target clinici se non forniti
        if target_clinici is None and paziente_id:
            target_clinici = self.get_target_clinici_paziente(paziente_id)
        
        # 🆕 1. ANALISI SEGMENTATA: Isola la fase di riposo come basale
        fasi_rilevazioni = {}
        fase_riposo = None
        
        for rilevazione in rilevazioni_sessione:
            condizione = rilevazione.get('condizioni_rilevazione') or rilevazione.get('fase_test') or 'N/D'
            condizione_lower = condizione.lower()
            
            # Identifica fase di riposo (basale)
            if any(term in condizione_lower for term in ['riposo', 'basale', 'pre-trattamento', 'pre trattamento']):
                if fase_riposo is None:
                    fase_riposo = []
                fase_riposo.append(rilevazione)
            
            if condizione not in fasi_rilevazioni:
                fasi_rilevazioni[condizione] = []
            fasi_rilevazioni[condizione].append(rilevazione)
        
        # Estrai parametri chiave (globali e per fase)
        parametri = {
            'sdnn': [],
            'rmssd': [],
            'pnn50': [],
            'lf_hf_ratio': [],
            'vlf_power': [],
            'lf_power': [],
            'hf_power': [],
            'total_power': [],
            'mean_hr': [],
            'stress_index': [],
            'condizioni': []
        }
        
        # Parametri fase basale (riposo)
        parametri_basali = {
            'sdnn': [],
            'rmssd': [],
            'pnn50': [],
            'lf_hf_ratio': [],
            'vlf_power': [],
            'lf_power': [],
            'hf_power': [],
            'total_power': [],
            'mean_hr': [],
            'stress_index': []
        }
        
        # Parametri fase bilanciamento/rilascio
        parametri_bilanciamento = {
            'sdnn': [],
            'rmssd': [],
            'pnn50': [],
            'lf_hf_ratio': [],
            'vlf_power': [],
            'lf_power': [],
            'hf_power': [],
            'total_power': [],
            'mean_hr': [],
            'stress_index': []
        }
        
        for rilevazione in rilevazioni_sessione:
            condizione = rilevazione.get('condizioni_rilevazione') or rilevazione.get('fase_test') or 'N/D'
            condizione_lower = condizione.lower()
            
            # Estrai parametri globali
            if rilevazione.get('sdnn'):
                parametri['sdnn'].append(rilevazione.get('sdnn'))
            if rilevazione.get('rmssd'):
                parametri['rmssd'].append(rilevazione.get('rmssd'))
            if rilevazione.get('pnn50'):
                parametri['pnn50'].append(rilevazione.get('pnn50'))
            if rilevazione.get('lf_hf_ratio'):
                parametri['lf_hf_ratio'].append(rilevazione.get('lf_hf_ratio'))
            if rilevazione.get('vlf_power') is not None:
                parametri['vlf_power'].append(rilevazione.get('vlf_power', 0))
            if rilevazione.get('lf_power') is not None:
                parametri['lf_power'].append(rilevazione.get('lf_power', 0))
            if rilevazione.get('hf_power') is not None:
                parametri['hf_power'].append(rilevazione.get('hf_power', 0))
            if rilevazione.get('total_power') is not None:
                parametri['total_power'].append(rilevazione.get('total_power', 0))
            if rilevazione.get('mean_hr'):
                parametri['mean_hr'].append(rilevazione.get('mean_hr'))
            if rilevazione.get('stress_index'):
                parametri['stress_index'].append(rilevazione.get('stress_index'))
            
            parametri['condizioni'].append(condizione)
            
            # Estrai parametri fase basale
            if any(term in condizione_lower for term in ['riposo', 'basale', 'pre-trattamento', 'pre trattamento']):
                if rilevazione.get('sdnn'):
                    parametri_basali['sdnn'].append(rilevazione.get('sdnn'))
                if rilevazione.get('rmssd'):
                    parametri_basali['rmssd'].append(rilevazione.get('rmssd'))
                if rilevazione.get('pnn50'):
                    parametri_basali['pnn50'].append(rilevazione.get('pnn50'))
                if rilevazione.get('lf_hf_ratio'):
                    parametri_basali['lf_hf_ratio'].append(rilevazione.get('lf_hf_ratio'))
                if rilevazione.get('vlf_power') is not None:
                    parametri_basali['vlf_power'].append(rilevazione.get('vlf_power', 0))
                if rilevazione.get('lf_power') is not None:
                    parametri_basali['lf_power'].append(rilevazione.get('lf_power', 0))
                if rilevazione.get('hf_power') is not None:
                    parametri_basali['hf_power'].append(rilevazione.get('hf_power', 0))
                if rilevazione.get('total_power') is not None:
                    parametri_basali['total_power'].append(rilevazione.get('total_power', 0))
                if rilevazione.get('mean_hr'):
                    parametri_basali['mean_hr'].append(rilevazione.get('mean_hr'))
                if rilevazione.get('stress_index'):
                    parametri_basali['stress_index'].append(rilevazione.get('stress_index'))
            
            # Estrai parametri fase bilanciamento/rilascio
            if any(term in condizione_lower for term in ['bilanciamento', 'rilascio', 'post-trattamento', 'post trattamento', 'recupero']):
                if rilevazione.get('sdnn'):
                    parametri_bilanciamento['sdnn'].append(rilevazione.get('sdnn'))
                if rilevazione.get('rmssd'):
                    parametri_bilanciamento['rmssd'].append(rilevazione.get('rmssd'))
                if rilevazione.get('pnn50'):
                    parametri_bilanciamento['pnn50'].append(rilevazione.get('pnn50'))
                if rilevazione.get('lf_hf_ratio'):
                    parametri_bilanciamento['lf_hf_ratio'].append(rilevazione.get('lf_hf_ratio'))
                if rilevazione.get('vlf_power') is not None:
                    parametri_bilanciamento['vlf_power'].append(rilevazione.get('vlf_power', 0))
                if rilevazione.get('lf_power') is not None:
                    parametri_bilanciamento['lf_power'].append(rilevazione.get('lf_power', 0))
                if rilevazione.get('hf_power') is not None:
                    parametri_bilanciamento['hf_power'].append(rilevazione.get('hf_power', 0))
                if rilevazione.get('total_power') is not None:
                    parametri_bilanciamento['total_power'].append(rilevazione.get('total_power', 0))
                if rilevazione.get('mean_hr'):
                    parametri_bilanciamento['mean_hr'].append(rilevazione.get('mean_hr'))
                if rilevazione.get('stress_index'):
                    parametri_bilanciamento['stress_index'].append(rilevazione.get('stress_index'))
        
        # Calcola statistiche
        sintesi = {
            'data_sessione': rilevazioni_sessione[0].get('data_rilevazione'),
            'n_rilevazioni': len(rilevazioni_sessione),
            'condizioni_testate': list(set(parametri['condizioni'])),
            'parametri_medi': {},
            'parametri_range': {},
            'parametri_basali': {},  # 🆕 Parametri fase basale (riposo)
            'parametri_bilanciamento': {},  # 🆕 Parametri fase bilanciamento/rilascio
            'tendenze': {},
            'delta_efficacia': {},  # 🆕 Delta di efficacia del trattamento
            'interpretazione': {}
        }
        
        # Calcola medie e range globali
        # Parametri prioritari da includere sempre (anche se lista vuota)
        parametri_prioritari = ['vlf_power', 'lf_power', 'hf_power', 'total_power', 'rmssd', 'sdnn', 'lf_hf_ratio']
        
        for param_name, values in parametri.items():
            if param_name != 'condizioni':
                # Includi sempre i parametri prioritari, oppure quelli con valori
                if param_name in parametri_prioritari or values:
                    if values:
                        sintesi['parametri_medi'][param_name] = float(np.mean(values))
                        sintesi['parametri_range'][param_name] = {
                            'min': float(np.min(values)),
                            'max': float(np.max(values)),
                            'variazione': float(np.max(values) - np.min(values))
                        }
                    elif param_name in parametri_prioritari:
                        # Per parametri prioritari senza valori, inizializza con 0
                        sintesi['parametri_medi'][param_name] = 0.0
                        sintesi['parametri_range'][param_name] = {
                            'min': 0.0,
                            'max': 0.0,
                            'variazione': 0.0
                        }
        
        # 🆕 Calcola medie fase basale
        for param_name, values in parametri_basali.items():
            if values:
                sintesi['parametri_basali'][param_name] = float(np.mean(values))
        
        # 🆕 Calcola medie fase bilanciamento
        for param_name, values in parametri_bilanciamento.items():
            if values:
                sintesi['parametri_bilanciamento'][param_name] = float(np.mean(values))
        
        # 🆕 3. CALCOLO DELTA DI EFFICACIA: Variazione percentuale tra basale e bilanciamento
        if sintesi['parametri_basali'] and sintesi['parametri_bilanciamento']:
            delta_efficacia = {}
            
            # Delta RMSSD (capacità di adattamento)
            if 'rmssd' in sintesi['parametri_basali'] and 'rmssd' in sintesi['parametri_bilanciamento']:
                rmssd_basale = sintesi['parametri_basali']['rmssd']
                rmssd_bilanciamento = sintesi['parametri_bilanciamento']['rmssd']
                if rmssd_basale > 0:
                    delta_rmssd = ((rmssd_bilanciamento - rmssd_basale) / rmssd_basale) * 100
                    delta_efficacia['rmssd'] = {
                        'basale': float(rmssd_basale),
                        'bilanciamento': float(rmssd_bilanciamento),
                        'delta_percentuale': float(delta_rmssd)
                    }
            
            # Delta LF/HF (bilanciamento autonomico)
            if 'lf_hf_ratio' in sintesi['parametri_basali'] and 'lf_hf_ratio' in sintesi['parametri_bilanciamento']:
                lf_hf_basale = sintesi['parametri_basali']['lf_hf_ratio']
                lf_hf_bilanciamento = sintesi['parametri_bilanciamento']['lf_hf_ratio']
                delta_lf_hf = lf_hf_bilanciamento - lf_hf_basale
                delta_efficacia['lf_hf_ratio'] = {
                    'basale': float(lf_hf_basale),
                    'bilanciamento': float(lf_hf_bilanciamento),
                    'delta': float(delta_lf_hf),
                    'delta_percentuale': float(
                        ((lf_hf_bilanciamento - lf_hf_basale) / lf_hf_basale * 100) if lf_hf_basale and lf_hf_basale > 0 else 0.0
                    )
                }
            # Delta VLF% (riserve sistemiche / metabolica lungo termine)
            pb = sintesi['parametri_basali']
            pbi = sintesi['parametri_bilanciamento']
            tp_b, vlf_b = pb.get('total_power') or 0, pb.get('vlf_power')
            tp_bi, vlf_bi = pbi.get('total_power') or 0, pbi.get('vlf_power')
            if tp_b > 0 and vlf_b is not None and tp_bi > 0 and vlf_bi is not None:
                vlf_pct_b = (float(vlf_b) / float(tp_b)) * 100
                vlf_pct_bi = (float(vlf_bi) / float(tp_bi)) * 100
                delta_efficacia['vlf_percentuale'] = {
                    'basale': float(vlf_pct_b),
                    'bilanciamento': float(vlf_pct_bi),
                    'delta_punti': float(vlf_pct_bi - vlf_pct_b),
                    'delta_percentuale': float(
                        ((vlf_pct_bi - vlf_pct_b) / vlf_pct_b * 100) if vlf_pct_b > 0 else 0.0
                    )
                }
            # Delta SDNN
            if 'sdnn' in pb and 'sdnn' in pbi and pb['sdnn'] and pbi['sdnn']:
                sb, sbi = float(pb['sdnn']), float(pbi['sdnn'])
                if sb > 0:
                    delta_efficacia['sdnn'] = {
                        'basale': sb,
                        'bilanciamento': sbi,
                        'delta_percentuale': float(((sbi - sb) / sb) * 100)
                    }
            # Delta pNN50
            if 'pnn50' in pb and 'pnn50' in pbi and pb['pnn50'] is not None and pbi['pnn50'] is not None:
                pn_b, pn_bi = float(pb['pnn50']), float(pbi['pnn50'])
                if pn_b > 0:
                    delta_efficacia['pnn50'] = {
                        'basale': pn_b,
                        'bilanciamento': pn_bi,
                        'delta_percentuale': float(((pn_bi - pn_b) / pn_b) * 100)
                    }
            # Stress Index (delta assoluto; valori più bassi = meno stress)
            if 'stress_index' in pb and 'stress_index' in pbi and pb['stress_index'] is not None and pbi['stress_index'] is not None:
                si_b, si_bi = float(pb['stress_index']), float(pbi['stress_index'])
                delta_efficacia['stress_index'] = {
                    'basale': si_b,
                    'bilanciamento': si_bi,
                    'delta': float(si_bi - si_b)
                }
            # FC media
            if 'mean_hr' in pb and 'mean_hr' in pbi and pb['mean_hr'] is not None and pbi['mean_hr'] is not None:
                delta_efficacia['mean_hr'] = {
                    'basale': float(pb['mean_hr']),
                    'bilanciamento': float(pbi['mean_hr']),
                    'delta': float(float(pbi['mean_hr']) - float(pb['mean_hr']))
                }
            
            sintesi['delta_efficacia'] = delta_efficacia
        
        # Analizza tendenze tra condizioni
        if len(rilevazioni_sessione) > 1:
            # Ordina per condizioni per vedere l'andamento
            rilevazioni_ordinate = sorted(rilevazioni_sessione, 
                                        key=lambda x: x.get('condizioni_rilevazione') or x.get('fase_test', ''))
            
            # Analizza variazioni
            if len(parametri['rmssd']) > 1:
                rmssd_iniziale = parametri['rmssd'][0]
                rmssd_finale = parametri['rmssd'][-1]
                variazione_rmssd = ((rmssd_finale - rmssd_iniziale) / rmssd_iniziale * 100) if rmssd_iniziale > 0 else 0
                sintesi['tendenze']['rmssd'] = {
                    'iniziale': float(rmssd_iniziale),
                    'finale': float(rmssd_finale),
                    'variazione_percentuale': float(variazione_rmssd)
                }
            
            if len(parametri['lf_hf_ratio']) > 1:
                ratio_iniziale = parametri['lf_hf_ratio'][0]
                ratio_finale = parametri['lf_hf_ratio'][-1]
                variazione_ratio = ratio_finale - ratio_iniziale
                sintesi['tendenze']['lf_hf_ratio'] = {
                    'iniziale': float(ratio_iniziale),
                    'finale': float(ratio_finale),
                    'variazione': float(variazione_ratio)
                }
            
            if len(parametri['mean_hr']) > 1:
                hr_iniziale = parametri['mean_hr'][0]
                hr_finale = parametri['mean_hr'][-1]
                variazione_hr = hr_finale - hr_iniziale
                sintesi['tendenze']['mean_hr'] = {
                    'iniziale': float(hr_iniziale),
                    'finale': float(hr_finale),
                    'variazione': float(variazione_hr)
                }
        
        # Genera interpretazione (con priorità alla fase basale)
        sintesi['interpretazione'] = self._genera_interpretazione_sessione(sintesi, paziente_id=paziente_id, target_clinici=target_clinici)
        
        # 4. Correlazioni e interpretazioni cliniche: sempre calcolate (VLF sempre se dati validi; correlazioni SOAP se disponibili)
        if paziente_id:
            soap_data = self._recupera_dati_soap_paziente(paziente_id)
            correlazioni = self.analizza_correlazione_hrv_soap(sintesi, soap_data)
            if correlazioni:
                sintesi['interpretazione']['correlazioni_cross_data'] = correlazioni
        
        return sintesi
    
    def _recupera_dati_soap_paziente(self, paziente_id):
        """
        Recupera i dati SOAP più recenti del paziente per correlazione cross-data
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                # Recupera l'analisi SOAP più recente del paziente
                cursor.execute('''
                    SELECT a.analisi_soap 
                    FROM analisi a
                    JOIN colloqui c ON a.colloquio_id = c.id
                    WHERE c.paziente_id = ?
                    AND a.analisi_soap IS NOT NULL
                    AND a.analisi_soap != ''
                    ORDER BY c.data_colloquio DESC
                    LIMIT 1
                ''', (paziente_id,))
                
                result = cursor.fetchone()
                if result and result[0]:
                    soap_json = result[0]
                    if isinstance(soap_json, str):
                        return json.loads(soap_json)
                    elif isinstance(soap_json, dict):
                        return soap_json
        except Exception as e:
            # In caso di errore, ritorna None (correlazione non disponibile)
            pass
        
        return None
    
    def salva_target_clinici_paziente(self, paziente_id, target_clinici):
        """
        🆕 5. PERSONALIZZAZIONE RANGE: Salva target clinici personalizzati per un paziente
        
        Args:
            paziente_id: ID del paziente
            target_clinici: Dizionario con target personalizzati:
                - rmssd_min: Soglia minima RMSSD per considerare ottimale (default: 50)
                - rmssd_buona: Soglia minima RMSSD per considerare buona (default: 30)
                - lf_hf_max: Soglia massima LF/HF per considerare equilibrio (default: 4.0)
                - note: Note cliniche aggiuntive (es. "Paziente con ipertensione cronica")
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                # Crea tabella se non esiste
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS target_clinici_hrv (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        paziente_id INTEGER NOT NULL,
                        target_clinici TEXT NOT NULL,
                        data_creazione TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        data_aggiornamento TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (paziente_id) REFERENCES pazienti(id)
                    )
                ''')
                
                # Verifica se esiste già un target per questo paziente
                cursor.execute('SELECT id FROM target_clinici_hrv WHERE paziente_id = ?', (paziente_id,))
                existing = cursor.fetchone()
                
                target_json = json.dumps(target_clinici, ensure_ascii=False)
                
                if existing:
                    # Aggiorna
                    cursor.execute('''
                        UPDATE target_clinici_hrv 
                        SET target_clinici = ?, data_aggiornamento = CURRENT_TIMESTAMP
                        WHERE paziente_id = ?
                    ''', (target_json, paziente_id))
                else:
                    # Inserisci nuovo
                    cursor.execute('''
                        INSERT INTO target_clinici_hrv (paziente_id, target_clinici)
                        VALUES (?, ?)
                    ''', (paziente_id, target_json))
                
                conn.commit()
                return True
        except Exception as e:
            return False
    
    def get_target_clinici_paziente(self, paziente_id):
        """
        🆕 5. PERSONALIZZAZIONE RANGE: Recupera target clinici personalizzati per un paziente
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT target_clinici 
                    FROM target_clinici_hrv 
                    WHERE paziente_id = ?
                    ORDER BY data_aggiornamento DESC
                    LIMIT 1
                ''', (paziente_id,))
                
                result = cursor.fetchone()
                if result and result[0]:
                    target_json = result[0]
                    if isinstance(target_json, str):
                        return json.loads(target_json)
                    elif isinstance(target_json, dict):
                        return target_json
        except Exception:
            pass
        
        return None
    
    def _analizza_delta_relativo(self, sintesi):
        """
        🆕 INTERPRETAZIONE DINAMICA: Analizza il delta relativo rispetto alla fase basale
        per distinguere tra stanchezza da lavoro profondo e rigidità cronica
        
        Returns:
            list: Lista di insights dinamici
        """
        insights = []
        
        if not sintesi.get('parametri_basali') or not sintesi.get('delta_efficacia'):
            return insights
        
        rmssd_basale = sintesi['parametri_basali'].get('rmssd', 0)
        delta_rmssd = sintesi['delta_efficacia'].get('rmssd', {})
        delta_perc = delta_rmssd.get('delta_percentuale', 0)
        rmssd_bilanciamento = delta_rmssd.get('bilanciamento', 0)
        
        # 🆕 NUOVO: Analisi recupero durante bilanciamento/rilascio
        # Se RMSSD scende durante bilanciamento/rilascio → Sistema incapace di recuperare
        if rmssd_bilanciamento > 0 and delta_perc < -10:
            # Verifica se c'è una fase di bilanciamento/rilascio
            parametri_bilanciamento = sintesi.get('parametri_bilanciamento', {})
            if parametri_bilanciamento:
                insights.append({
                    'tipo': 'incapacita_recupero',
                    'severita': 'alta',
                    'titolo': 'Incapacità di Recupero durante Rilascio',
                    'messaggio': f"Il sistema mostra una <b>riduzione del RMSSD del {abs(delta_perc):.1f}%</b> durante la fase di "
                                f"bilanciamento/rilascio (da {rmssd_basale:.1f} ms a {rmssd_bilanciamento:.1f} ms). "
                                f"Questo indica che il sistema autonomico è <b>incapace di recuperare durante attività di rilascio</b>, "
                                f"nonostante queste tecniche dovrebbero normalmente favorire l'attivazione parasimpatica e il recupero. "
                                f"Questa risposta paradossale suggerisce una compromissione profonda della capacità di adattamento del sistema, "
                                f"possibile disfunzione viscerale, o necessità di un approccio terapeutico più graduale e progressivo.",
                    'parametri': {
                        'rmssd_basale': rmssd_basale,
                        'rmssd_bilanciamento': rmssd_bilanciamento,
                        'delta_percentuale': delta_perc
                    }
                })
        
        # Se basale eccellente (>50ms) ma crollo >50% → Elevato Costo Adattativo
        if rmssd_basale > 50 and delta_perc < -50:
            insights.append({
                'tipo': 'costo_adattativo',
                'severita': 'alta',
                'titolo': 'Elevato Costo Adattativo',
                'messaggio': f"Nonostante una base eccellente (RMSSD basale: {rmssd_basale:.1f} ms), "
                            f"si osserva un crollo del {abs(delta_perc):.1f}% durante il trattamento "
                            f"(RMSSD bilanciamento: {rmssd_bilanciamento:.1f} ms). Questo indica un "
                            f"'elevato costo adattativo': il sistema sta lavorando intensamente per "
                            f"integrare il trattamento, nonostante le buone risorse di partenza. "
                            f"È un segno di lavoro profondo, non di rigidità cronica.",
                'parametri': {
                    'rmssd_basale': rmssd_basale,
                    'rmssd_bilanciamento': rmssd_bilanciamento,
                    'delta_percentuale': delta_perc
                }
            })
        # Se basale bassa (<30ms) e stabile → Rigidità Cronica
        elif rmssd_basale < 30 and abs(delta_perc) < 10:
            insights.append({
                'tipo': 'rigidita_cronica',
                'severita': 'alta',
                'titolo': 'Rigidità Autonomica Cronica',
                'messaggio': f"RMSSD basale basso ({rmssd_basale:.1f} ms) con stabilità durante il "
                            f"trattamento (variazione: {delta_perc:.1f}%) indica rigidità cronica del "
                            f"sistema autonomico, non stanchezza da lavoro profondo. Il sistema mostra "
                            f"scarsa capacità di adattamento anche in condizioni di riposo.",
                'parametri': {
                    'rmssd_basale': rmssd_basale,
                    'delta_percentuale': delta_perc
                }
            })
        
        return insights
    
    def _analizza_dissociazione_segno_sintomo(self, sintesi, soap_data):
        """
        🆕 INTERPRETAZIONE DINAMICA: Analizza la dissociazione tra dolore riferito e risposta HRV
        
        Returns:
            list: Lista di insights sulla dissociazione segno/sintomo
        """
        insights = []
        
        if not soap_data:
            return insights
        
        # Estrai VAS o indicazioni di dolore dal SOAP
        subjective = soap_data.get('subjective', {})
        assessment = soap_data.get('assessment', {})
        
        # In assessment, vah/vas_medio = PHS (salute percepita, 10=ottima). Basso PHS può indicare stato compromesso.
        phs = assessment.get('vah') or assessment.get('vas_medio')
        vas_dolore = phs  # valore scala percezione (per parametri insight)
        # Cerca riferimenti a dolore nel testo
        testo_dolore = f"{subjective.get('descrizione_sintomi', '')} {assessment.get('osservazioni_chiave', '')}".lower()
        dolore_alto = False
        if phs is not None and phs < 3:
            dolore_alto = True
        elif any(term in testo_dolore for term in ['dolore intenso', 'dolore forte', 'dolore significativo', 'malissimo', 'dolore così forte']):
            dolore_alto = True
        
        # Recupera LF/HF durante il trattamento (bilanciamento o attivazione)
        lf_hf_trattamento = None
        if sintesi.get('parametri_bilanciamento', {}).get('lf_hf_ratio'):
            lf_hf_trattamento = sintesi['parametri_bilanciamento']['lf_hf_ratio']
        elif sintesi.get('parametri_medi', {}).get('lf_hf_ratio'):
            lf_hf_trattamento = sintesi['parametri_medi'].get('lf_hf_ratio', 0)
        
        # Dissociazione: stato compromesso/dolore ma LF/HF stabile
        if dolore_alto and lf_hf_trattamento and lf_hf_trattamento < 2.0:
            insights.append({
                'tipo': 'dissociazione_segno_sintomo',
                'severita': 'media',
                'titolo': 'Ottima Tolleranza Neurologica allo Stimolo Doloroso',
                'messaggio': f"Nonostante lo stato percepito compromesso (PHS: {phs if phs is not None else 'basso'}), "
                            f"il rapporto LF/HF rimane stabile ({lf_hf_trattamento:.2f}), indicando un equilibrio "
                            f"ottimale del sistema nervoso autonomo. Questo suggerisce un'ottima tolleranza neurologica "
                            f"allo stimolo doloroso: il sistema nervoso centrale rimane stabile nonostante la forte "
                            f"sollecitazione periferica.",
                'parametri': {
                    'phs': phs,
                    'lf_hf_ratio': lf_hf_trattamento
                }
            })
        # Dissociazione inversa: dolore basso ma LF/HF alto
        elif not dolore_alto and lf_hf_trattamento and lf_hf_trattamento > 4.0:
            insights.append({
                'tipo': 'dissociazione_segno_sintomo',
                'severita': 'media',
                'titolo': 'Iper-reattività Autonomica con Bassa Percezione del Dolore',
                'messaggio': f"Nonostante il dolore percepito sia basso, il sistema autonomico mostra una "
                            f"forte attivazione (LF/HF: {lf_hf_trattamento:.2f}). Questo può indicare una "
                            f"iper-reattività del sistema nervoso autonomo con possibile disconnessione "
                            f"tra percezione cosciente e risposta neurovegetativa.",
                'parametri': {
                    'vas_dolore': vas_dolore,
                    'lf_hf_ratio': lf_hf_trattamento
                }
            })
        
        return insights
    
    def _interpreta_fase_contextualizzata(self, sintesi, fase, parametri_fase):
        """
        🆕 INTERPRETAZIONE DINAMICA: Interpreta i parametri HRV in base alla fase specifica
        
        Args:
            sintesi: Dizionario con sintesi HRV
            fase: Nome della fase (es: 'Attivazione', 'Bilanciamento')
            parametri_fase: Dizionario con parametri della fase
            
        Returns:
            str: Interpretazione contestualizzata
        """
        lf_hf = parametri_fase.get('lf_hf_ratio', 0)
        rmssd = parametri_fase.get('rmssd', 0)
        fase_lower = fase.lower()
        
        interpretazione = ""
        
        # Fase di Attivazione
        if any(term in fase_lower for term in ['attivazione', 'att']):
            if lf_hf > 6.0:
                interpretazione = (f"Risposta fisiologica coerente allo sforzo (LF/HF: {lf_hf:.2f}). "
                                 f"L'attivazione simpatica è attesa durante le tecniche di mobilizzazione.")
            elif lf_hf < 2.0:
                interpretazione = (f"Risposta atipica: bassa attivazione simpatica durante lo sforzo "
                                 f"(LF/HF: {lf_hf:.2f}). Possibile ipotonia o riserva energetica limitata.")
        
        # Fase di Bilanciamento/Rilascio
        elif any(term in fase_lower for term in ['bilanciamento', 'rilascio', 'rilasci']):
            if lf_hf > 4.0:
                interpretazione = (f"Paradosso clinico: elevata attivazione simpatica durante tecniche di rilascio "
                                 f"(LF/HF: {lf_hf:.2f}). Questo indica 'Lavoro Interno Elevato': il sistema sta "
                                 f"faticando per integrare il rilascio di tensioni profonde (possibile fibrosi o "
                                 f"disfunzione viscerale/sacroiliaca).")
            elif lf_hf < 1.0:
                interpretazione = (f"Risposta ottimale al rilascio: spostamento verso parasimpatico "
                                 f"(LF/HF: {lf_hf:.2f}). Il sistema sta integrando efficacemente il trattamento.")
        
        return interpretazione
    
    def _genera_ipotesi_diagnostiche_weighted(self, sintesi, soap_data=None):
        """
        🆕 INTERPRETAZIONE DINAMICA: Genera ipotesi diagnostiche ordinate per forza dei dati HRV
        
        Returns:
            list: Lista di ipotesi diagnostiche con peso e evidenza
        """
        ipotesi = []
        
        rmssd_basale = sintesi.get('parametri_basali', {}).get('rmssd', 0)
        delta_rmssd = sintesi.get('delta_efficacia', {}).get('rmssd', {})
        delta_perc = delta_rmssd.get('delta_percentuale', 0)
        lf_hf_basale = sintesi.get('parametri_basali', {}).get('lf_hf_ratio', 0)
        lf_hf_bilanciamento = sintesi.get('parametri_bilanciamento', {}).get('lf_hf_ratio', 0)
        rmssd_bilanciamento = delta_rmssd.get('bilanciamento', 0)
        
        # Ipotesi 1: Sindrome da fatica cronica (RMSSD alto basale ma crolla)
        if rmssd_basale > 50 and delta_perc < -50:
            ipotesi.append({
                'ipotesi': 'Sindrome da Fatica Cronica / Esaurimento Adattativo',
                'peso': 0.9,
                'evidenza': f"RMSSD basale eccellente ({rmssd_basale:.1f} ms) ma crollo del {abs(delta_perc):.1f}% "
                           f"durante il trattamento indica esaurimento delle risorse adattative. Il sistema "
                           f"parte con buone risorse ma le esaurisce rapidamente durante lo sforzo.",
                'parametri_supporto': {
                    'rmssd_basale': rmssd_basale,
                    'delta_percentuale': delta_perc,
                    'rmssd_bilanciamento': rmssd_bilanciamento
                }
            })
        
        # Ipotesi 2: Sindrome da dolore miofasciale con iper-reattività
        if lf_hf_bilanciamento and lf_hf_bilanciamento > 6.0:
            ipotesi.append({
                'ipotesi': 'Sindrome da Dolore Miofasciale con Iper-reattività Tessutale',
                'peso': 0.85,
                'evidenza': f"LF/HF costantemente elevato durante trattamento manuale ({lf_hf_bilanciamento:.2f}) "
                           f"indica iper-reattività del sistema nervoso autonomo a stimoli tessutali. "
                           f"Il sistema risponde con eccessiva attivazione simpatica anche a stimoli lievi.",
                'parametri_supporto': {
                    'lf_hf_bilanciamento': lf_hf_bilanciamento
                }
            })
        
        # Ipotesi 3: Rigidità autonomica cronica
        if rmssd_basale < 30 and abs(delta_perc) < 10:
            ipotesi.append({
                'ipotesi': 'Rigidità Autonomica Cronica / Bassa Resilienza',
                'peso': 0.8,
                'evidenza': f"RMSSD basale basso ({rmssd_basale:.1f} ms) con stabilità durante trattamento "
                           f"(variazione: {delta_perc:.1f}%) indica rigidità cronica del sistema autonomico. "
                           f"Il sistema mostra scarsa capacità di adattamento anche in condizioni di riposo.",
                'parametri_supporto': {
                    'rmssd_basale': rmssd_basale,
                    'delta_percentuale': delta_perc
                }
            })
        
        # Ipotesi 4: Disfunzione autonomica con dissociazione
        if rmssd_basale > 40 and lf_hf_bilanciamento and lf_hf_bilanciamento > 8.0:
            ipotesi.append({
                'ipotesi': 'Disfunzione Autonomica con Iper-reattività Simpatica',
                'peso': 0.75,
                'evidenza': f"Buona variabilità basale (RMSSD: {rmssd_basale:.1f} ms) ma iperattivazione simpatica "
                           f"durante trattamento (LF/HF: {lf_hf_bilanciamento:.2f}) suggerisce disfunzione nella "
                           f"regolazione autonomica con eccessiva risposta allo stress.",
                'parametri_supporto': {
                    'rmssd_basale': rmssd_basale,
                    'lf_hf_bilanciamento': lf_hf_bilanciamento
                }
            })
        
        # 🆕 Ipotesi 5: Rischio Infortunio (Fragilità Biologica)
        # Se RMSSD basale > 50 ms MA VLF < 20% della total_power
        vlf_power_basale = sintesi.get('parametri_basali', {}).get('vlf_power', 0)
        total_power_basale = sintesi.get('parametri_basali', {}).get('total_power', 0)
        # Gestisci None e assicura valori numerici
        vlf_power_basale = vlf_power_basale if vlf_power_basale is not None else 0.0
        total_power_basale = total_power_basale if total_power_basale is not None else 0.0
        if total_power_basale > 0:
            vlf_percentuale = (vlf_power_basale / total_power_basale) * 100
            if rmssd_basale > 50 and vlf_percentuale < 20:
                ipotesi.append({
                    'ipotesi': 'Rischio Infortunio Elevato: Fragilità Biologica',
                    'peso': 0.85,
                    'evidenza': f"Rischio infortunio elevato: Nonostante l'ottimo recupero nervoso (RMSSD: {rmssd_basale:.1f} ms), "
                               f"la riserva metabolica profonda (VLF: {vlf_percentuale:.1f}% della potenza totale) è scarsa. "
                               f"Il sistema è biologicamente fragile sotto carico. La buona variabilità a breve termine "
                               f"maschera una debolezza nelle riserve energetiche sistemiche a lungo termine.",
                    'parametri_supporto': {
                        'rmssd_basale': rmssd_basale,
                        'vlf_power': vlf_power_basale,
                        'vlf_percentuale': vlf_percentuale,
                        'total_power': total_power_basale
                    }
                })
        
        # Ordina per peso (decrescente)
        ipotesi.sort(key=lambda x: x['peso'], reverse=True)
        
        return ipotesi
    
    def _genera_interpretazione_sessione(self, sintesi, paziente_id=None, target_clinici=None):
        """
        Genera un'interpretazione testuale della sessione HRV
        MIGLIORATO: Priorità alla fase basale, distinzione stabilità sana/patologica, target personalizzati
        🆕 INTERPRETAZIONE DINAMICA: Include analisi delta relativo, dissociazione segno/sintomo, contestualizzazione fasi
        """
        interpretazione = {
            'stato_generale': '',
            'variabilita': '',
            'bilanciamento_autonomico': '',
            'adattamento': '',
            'raccomandazioni': [],
            'correlazioni_cross_data': [],  # 🆕 Correlazioni con dati SOAP
            'insights_dinamici': [],  # 🆕 Nuovi insights dinamici
            'ipotesi_diagnostiche_weighted': []  # 🆕 Ipotesi pesate
        }
        
        # 🆕 1. PRIORITÀ ALLA FASE BASALE: Usa parametri basali se disponibili, altrimenti medie globali
        # La fase basale rappresenta la condizione cronica del paziente
        if sintesi.get('parametri_basali') and sintesi['parametri_basali']:
            rmssd_riferimento = sintesi['parametri_basali'].get('rmssd') or sintesi['parametri_medi'].get('rmssd', 0)
            sdnn_riferimento = sintesi['parametri_basali'].get('sdnn') or sintesi['parametri_medi'].get('sdnn', 0)
            lf_hf_riferimento = sintesi['parametri_basali'].get('lf_hf_ratio') or sintesi['parametri_medi'].get('lf_hf_ratio', 0)
            usa_basale = True
        else:
            rmssd_riferimento = sintesi['parametri_medi'].get('rmssd', 0)
            sdnn_riferimento = sintesi['parametri_medi'].get('sdnn', 0)
            lf_hf_riferimento = sintesi['parametri_medi'].get('lf_hf_ratio', 0)
            usa_basale = False
        
        # 🆕 5. PERSONALIZZAZIONE RANGE: Applica target clinici personalizzati se disponibili
        if target_clinici:
            # Soglia RMSSD personalizzata
            if 'rmssd_min' in target_clinici:
                rmssd_soglia_ottimale = target_clinici.get('rmssd_min', 30)
                rmssd_soglia_buona = target_clinici.get('rmssd_buona', 20)
            else:
                rmssd_soglia_ottimale = 50
                rmssd_soglia_buona = 30
            
            # Soglia LF/HF personalizzata
            if 'lf_hf_max' in target_clinici:
                lf_hf_soglia_equilibrio = target_clinici.get('lf_hf_max', 4.0)
            else:
                lf_hf_soglia_equilibrio = 4.0
        else:
            rmssd_soglia_ottimale = 50
            rmssd_soglia_buona = 30
            lf_hf_soglia_equilibrio = 4.0
        
        # Analisi variabilità (basata su fase basale se disponibile)
        if rmssd_riferimento > rmssd_soglia_ottimale and sdnn_riferimento > 100:
            interpretazione['variabilita'] = "🟢 **Variabilità ottimale** - Sistema autonomico ben funzionante con buona capacità di adattamento"
        elif rmssd_riferimento > rmssd_soglia_buona and sdnn_riferimento > 50:
            interpretazione['variabilita'] = "🟡 **Variabilità moderata** - Sistema autonomico funzionante ma con margini di miglioramento"
        else:
            interpretazione['variabilita'] = "🔴 **Variabilità ridotta** - Possibile affaticamento o stress del sistema autonomico"
        
        if usa_basale:
            interpretazione['variabilita'] += f" (valutazione basata su fase di riposo: RMSSD {rmssd_riferimento:.1f} ms)"
        
        # Analisi bilanciamento autonomico
        if 0.5 <= lf_hf_riferimento <= 2.0:
            interpretazione['bilanciamento_autonomico'] = "🟢 **Equilibrio simpatovagale ottimale** - Bilanciamento tra sistema simpatico e parasimpatico"
        elif lf_hf_riferimento < 0.5:
            interpretazione['bilanciamento_autonomico'] = "🟡 **Predominanza parasimpatica** - Stato di riposo/recupero, possibile ipotonia"
        elif lf_hf_riferimento > 5.0:
            interpretazione['bilanciamento_autonomico'] = "🔴 **Forte predominanza simpatica** - Stress elevato, sistema in allerta"
        else:
            interpretazione['bilanciamento_autonomico'] = "🟡 **Moderata predominanza simpatica** - Stress moderato"
        
        # 🆕 2. REVISIONE LOGICA ETICHETTE: Distingue tra stabilità sana e rigidità patologica
        # Calcola stabilità (variazione tra condizioni)
        variazione_rmssd = sintesi['parametri_range'].get('rmssd', {}).get('variazione', 0)
        stabilita = variazione_rmssd < 10  # Bassa variazione = stabilità
        
        # SE stabilità MA RMSSD < 30ms e LF/HF > 4.0, ALLORA è rigidità patologica
        rigidita_patologica = False
        if stabilita and rmssd_riferimento < 30 and lf_hf_riferimento > 4.0:
            rigidita_patologica = True
            interpretazione['variabilita'] = "🔴 **Rigidità Autonomica / Bassa Resilienza** - Variabilità stabile su valori bassi indica rigidità del sistema, non equilibrio. Il sistema mostra scarsa capacità di adattamento."
        
        # Analisi adattamento tra condizioni
        if 'tendenze' in sintesi and sintesi['tendenze']:
            tendenza_rmssd = sintesi['tendenze'].get('rmssd', {})
            if tendenza_rmssd:
                var_perc = tendenza_rmssd.get('variazione_percentuale', 0)
                if var_perc > 10:
                    interpretazione['adattamento'] = "🟢 **Miglioramento adattativo** - Aumento della variabilità durante la sessione, buona capacità di recupero"
                elif var_perc < -10:
                    interpretazione['adattamento'] = "🔴 **Riduzione adattativa** - Diminuzione della variabilità, possibile affaticamento"
                else:
                    # 🆕 Distingue tra stabilità sana e rigidità patologica
                    if rigidita_patologica:
                        interpretazione['adattamento'] = "🔴 **Rigidità Autonomica** - Variabilità stabile su valori bassi, sistema poco reattivo"
                    else:
                        interpretazione['adattamento'] = "🟡 **Stabilità** - Variabilità mantenuta tra le diverse condizioni"
            
            tendenza_ratio = sintesi['tendenze'].get('lf_hf_ratio', {})
            if tendenza_ratio:
                var_ratio = tendenza_ratio.get('variazione', 0)
                if var_ratio < -0.5:
                    interpretazione['adattamento'] += " | **Spostamento verso parasimpatico** - Miglioramento del recupero"
                elif var_ratio > 0.5:
                    interpretazione['adattamento'] += " | **Spostamento verso simpatico** - Aumento dello stress"
        
        # 🆕 3. DELTA DI EFFICACIA: Quantifica la risposta terapeutica
        if sintesi.get('delta_efficacia') and sintesi['delta_efficacia']:
            delta_rmssd = sintesi['delta_efficacia'].get('rmssd', {})
            if delta_rmssd:
                delta_perc = delta_rmssd.get('delta_percentuale', 0)
                if delta_perc > 0:
                    interpretazione['adattamento'] += f" | **Efficacia trattamento: +{delta_perc:.1f}% RMSSD** - Il trattamento ha prodotto un incremento del RMSSD del {abs(delta_perc):.1f}%, indicando una buona risposta terapeutica nonostante lo stress basale."
                elif delta_perc < -5:
                    interpretazione['adattamento'] += f" | **Attenzione: -{abs(delta_perc):.1f}% RMSSD** - Riduzione della capacità di adattamento durante il trattamento."
            dlf = sintesi['delta_efficacia'].get('lf_hf_ratio', {})
            if dlf and dlf.get('delta') is not None:
                dv = dlf['delta']
                if dv < -0.3:
                    interpretazione['adattamento'] += f" | **LF/HF:** spostamento parasimpatico (Δ {dv:+.2f})."
                elif dv > 0.3:
                    interpretazione['adattamento'] += f" | **LF/HF:** spostamento simpatico (Δ {dv:+.2f})."
            dvlf = sintesi['delta_efficacia'].get('vlf_percentuale', {})
            if dvlf and dvlf.get('delta_punti') is not None:
                dp = dvlf['delta_punti']
                if abs(dp) >= 2:
                    if dp > 0:
                        interpretazione['adattamento'] += f" | **VLF%:** +{dp:.1f} pp dopo trattamento (riserve sistemiche)."
                    else:
                        interpretazione['adattamento'] += f" | **VLF%:** {dp:.1f} pp dopo trattamento (monitorare riserve)."
            dsd = sintesi['delta_efficacia'].get('sdnn', {})
            if dsd and abs(dsd.get('delta_percentuale', 0)) >= 8:
                interpretazione['adattamento'] += f" | **SDNN:** variazione {dsd['delta_percentuale']:+.1f}% (variabilità globale)."
        
        # Raccomandazioni
        if rmssd_riferimento < rmssd_soglia_buona:
            interpretazione['raccomandazioni'].append("Considerare tecniche di recupero e gestione dello stress")
        if lf_hf_riferimento > lf_hf_soglia_equilibrio:
            interpretazione['raccomandazioni'].append("Valutare interventi per ridurre lo stress autonomico")
        if rigidita_patologica:
            interpretazione['raccomandazioni'].append("Rigidità autonomica rilevata: valutare approccio terapeutico mirato al recupero della variabilità")
        if sintesi['parametri_range'].get('rmssd', {}).get('variazione', 0) > 20:
            interpretazione['raccomandazioni'].append("Alta variabilità tra condizioni - monitorare la stabilità")
        
        # Stato generale - considera fase basale e rigidità patologica
        score = 0
        
        # Valutazione basata su fase basale (priorità clinica)
        if rmssd_riferimento > rmssd_soglia_ottimale:
            score += 2
        elif rmssd_riferimento > rmssd_soglia_buona:
            score += 1
        
        if 0.5 <= lf_hf_riferimento <= 2.0:
            score += 2
        elif 0.3 <= lf_hf_riferimento <= 3.0:
            score += 1
        
        # Penalizza rigidità patologica
        if rigidita_patologica:
            score = max(0, score - 2)  # Riduce significativamente lo score
        
        # Verifica se c'è stabilità nell'adattamento
        adattamento_stabilita = False
        if 'tendenze' in sintesi and sintesi['tendenze']:
            tendenza_rmssd = sintesi['tendenze'].get('rmssd', {})
            if tendenza_rmssd:
                var_perc = tendenza_rmssd.get('variazione_percentuale', 0)
                if -10 <= var_perc <= 10:
                    adattamento_stabilita = True
        
        # Genera stato generale
        if rigidita_patologica:
            interpretazione['stato_generale'] = "🔴 **Stato generale: Rigidità Autonomica** - Sistema con bassa resilienza e scarsa capacità di adattamento. La stabilità su valori bassi indica una condizione cronica che richiede attenzione."
        elif adattamento_stabilita and score >= 3:
            interpretazione['stato_generale'] = "🟡 **Stato generale: Discreto** - Sistema autonomico funzionante con stabilità tra le condizioni"
        elif score >= 4:
            interpretazione['stato_generale'] = "🟢 **Stato generale: Buono** - Sistema autonomico equilibrato e funzionante con buon adattamento"
        elif score >= 3:
            interpretazione['stato_generale'] = "🟢 **Stato generale: Buono** - Sistema autonomico equilibrato e funzionante"
        elif score >= 2:
            interpretazione['stato_generale'] = "🟡 **Stato generale: Discreto** - Sistema autonomico funzionante con margini di miglioramento"
        else:
            interpretazione['stato_generale'] = "🔴 **Stato generale: Da monitorare** - Sistema autonomico sotto stress o affaticato"
        
        if usa_basale:
            interpretazione['stato_generale'] += " (valutazione prioritaria su fase di riposo)"
        
        # 🆕 INTERPRETAZIONE DINAMICA: Analisi avanzate
        # 1. Analisi Delta Relativo
        insights_delta = self._analizza_delta_relativo(sintesi)
        interpretazione['insights_dinamici'].extend(insights_delta)
        
        # 🆕 1.5. Marker di Uscita dalla Cronicità: Monitoraggio incremento VLF per rigidità autonomica
        if rigidita_patologica and paziente_id:
            # Recupera dati storici per confronto tra sessioni
            dati_storici = self.get_hrv_paziente(paziente_id, limit=5)
            if len(dati_storici) >= 2:
                # Confronta VLF tra sessioni più recenti
                vlf_attuale = sintesi.get('parametri_basali', {}).get('vlf_power', 0)
                total_power_attuale = sintesi.get('parametri_basali', {}).get('total_power', 0)
                
                # Gestisci None e assicura valori numerici
                vlf_attuale = vlf_attuale if vlf_attuale is not None else 0.0
                total_power_attuale = total_power_attuale if total_power_attuale is not None else 0.0
                
                # Calcola VLF percentuale attuale
                vlf_perc_attuale = (vlf_attuale / total_power_attuale * 100) if total_power_attuale > 0 else 0
                
                # Trova VLF precedente (dalla sessione precedente)
                vlf_precedente = None
                for dato in dati_storici[1:]:  # Salta il primo (attuale)
                    vlf_prec = dato.get('vlf_power')
                    total_power_prec = dato.get('total_power', 0)
                    # Gestisci None
                    vlf_prec = vlf_prec if vlf_prec is not None else 0.0
                    total_power_prec = total_power_prec if total_power_prec is not None else 0.0
                    if vlf_prec is not None and total_power_prec > 0:
                        vlf_precedente = (vlf_prec / total_power_prec * 100)
                        break
                
                # Se c'è un incremento significativo della VLF
                if vlf_precedente is not None and vlf_perc_attuale > vlf_precedente + 5:
                    incremento = vlf_perc_attuale - vlf_precedente
                    interpretazione['insights_dinamici'].append({
                        'titolo': 'Segnale di Risoluzione della Cronicità',
                        'severita': 'bassa',
                        'messaggio': f"Segnale di risoluzione della cronicità: l'aumento della potenza VLF "
                                    f"({incremento:.1f}% incremento, da {vlf_precedente:.1f}% a {vlf_perc_attuale:.1f}%) "
                                    f"indica un ripristino dei ritmi omeostatici profondi, marker di reale guarigione biologica. "
                                    f"Nonostante la rigidità autonomica persistente (RMSSD: {rmssd_riferimento:.1f} ms), "
                                    f"il sistema sta recuperando le riserve metaboliche profonde.",
                        'parametri': {
                            'vlf_percentuale_attuale': vlf_perc_attuale,
                            'vlf_percentuale_precedente': vlf_precedente,
                            'incremento_percentuale': incremento,
                            'rmssd_basale': rmssd_riferimento
                        }
                    })
        
        # 2. Dissociazione Segno/Sintomo e Ipotesi Diagnostiche Weighted
        if paziente_id:
            soap_data = self._recupera_dati_soap_paziente(paziente_id)
            if soap_data:
                # Dissociazione Segno/Sintomo
                insights_dissociazione = self._analizza_dissociazione_segno_sintomo(sintesi, soap_data)
                interpretazione['insights_dinamici'].extend(insights_dissociazione)
                
                # Ipotesi Diagnostiche Weighted
                ipotesi = self._genera_ipotesi_diagnostiche_weighted(sintesi, soap_data)
                interpretazione['ipotesi_diagnostiche_weighted'] = ipotesi
        
        return interpretazione
    
    def genera_report_pdf_paziente(self, paziente_id, data_sessione, paziente_nome=None, user_id=None):
        """
        Genera un report PDF comprensibile per il paziente sulla sessione HRV
        
        Args:
            paziente_id: ID del paziente
            data_sessione: Data della sessione da analizzare
            paziente_nome: Nome del paziente (opzionale)
            user_id: ID dell'utente per recuperare logo personalizzato (opzionale)
            
        Returns:
            bytes: Contenuto del PDF
        """
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
        from reportlab.lib import colors
        from reportlab.lib.units import cm
        from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
        from reportlab.platypus import Image
        import io
        import os
        from datetime import datetime
        import matplotlib
        matplotlib.use('Agg')  # Backend non-interattivo per generare immagini
        import matplotlib.pyplot as plt
        import matplotlib.patches as mpatches
        
        # Recupera dati sessione
        sessioni = self.get_hrv_raggruppati_per_sessione(paziente_id)
        if data_sessione not in sessioni:
            return None
        
        rilevazioni = sessioni[data_sessione]
        sintesi = self.analizza_sessione_hrv(rilevazioni, paziente_id=paziente_id)
        
        if sintesi.get('errore'):
            return None
        
        # Recupera logo personalizzato utente (come negli altri report)
        logo_personalizzato_img = None
        nome_terapista = None
        if user_id:
            try:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT logo_personalizzato, nome, cognome FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        if result[0] and os.path.exists(result[0]):
                            try:
                                logo_personalizzato_img = Image(result[0], width=3*cm, height=1.5*cm)
                            except Exception as e:
                                # Se fallisce, prova a caricare direttamente il path
                                try:
                                    from PIL import Image as PILImage
                                    pil_img = PILImage.open(result[0])
                                    logo_personalizzato_img = Image(result[0], width=3*cm, height=1.5*cm)
                                except:
                                    pass
                        if result[1] and result[2]:
                            nome_terapista = f"{result[1]} {result[2]}"
            except Exception:
                pass
        
        # Logo aNETomy per footer (come negli altri report)
        logo_anetomy_path = "logo_anetomy_W.png"
        logo_anetomy_img = None
        if os.path.exists(logo_anetomy_path):
            try:
                logo_anetomy_img = Image(logo_anetomy_path, width=1.2*cm, height=0.6*cm)
            except Exception:
                # Prova path alternativo
                alt_paths = ["ui/logo_anetomy_W.png", "../logo_anetomy_W.png"]
                for alt_path in alt_paths:
                    if os.path.exists(alt_path):
                        try:
                            logo_anetomy_img = Image(alt_path, width=1.2*cm, height=0.6*cm)
                            break
                        except:
                            continue
        
        # Crea buffer PDF con margini per header/footer (come altri report)
        buffer = io.BytesIO()
        
        # Funzione combinata per header e footer (come negli altri report)
        def header_footer(canvas, doc):
            canvas.saveState()
            page_width = A4[0]
            page_height = A4[1]
            left_margin = 2*cm
            right_margin = 2*cm
            
            # HEADER: Logo personalizzato al centro (se presente)
            y_line_header = None
            if logo_personalizzato_img:
                try:
                    logo_width = 3*cm
                    logo_height = 1.5*cm
                    x_center = (page_width - logo_width) / 2
                    y_top = page_height - 1*cm - logo_height
                    logo_personalizzato_img.drawOn(canvas, x_center, y_top)
                    y_line_header = y_top - 0.5*cm
                except Exception:
                    pass
            
            # LINEA SEPARATRICE DOPO L'HEADER (sempre presente)
            if y_line_header is None:
                y_line_header = page_height - 2*cm
            canvas.setStrokeColor(colors.black)
            canvas.setLineWidth(0.5)
            canvas.line(left_margin, y_line_header, page_width - right_margin, y_line_header)
            
            # FOOTER: Logo aNETomy in basso a destra
            if logo_anetomy_img:
                try:
                    logo_width = 1.2*cm
                    logo_height = 0.6*cm
                    x_logo = page_width - right_margin - logo_width
                    y_logo = 1.5*cm
                    logo_anetomy_img.drawOn(canvas, x_logo, y_logo)
                except Exception:
                    pass
            
            # Data generazione in basso a sinistra
            canvas.setFont('Helvetica', 8)
            canvas.setFillColor(colors.HexColor('#6b7280'))
            canvas.drawString(left_margin, 1.5*cm, f"Generato il {datetime.now().strftime('%d/%m/%Y alle %H:%M')}")
            
            canvas.restoreState()
        
        doc = SimpleDocTemplate(buffer, pagesize=A4,
                               leftMargin=2*cm, rightMargin=2*cm,
                               topMargin=4.5*cm, bottomMargin=3*cm)
        
        styles = getSampleStyleSheet()
        story = []
        
        # Stili personalizzati (spazi ridotti per migliore compattezza)
        title_style = ParagraphStyle(
            'Title',
            parent=styles['Heading1'],
            fontSize=20,
            textColor=colors.HexColor('#1f2937'),
            spaceAfter=6,
            alignment=TA_CENTER,
            fontName='Helvetica-Bold'
        )
        
        subtitle_style = ParagraphStyle(
            'Subtitle',
            parent=styles['Heading2'],
            fontSize=14,
            textColor=colors.HexColor('#4b5563'),
            spaceAfter=8,
            alignment=TA_CENTER,
            fontName='Helvetica'
        )
        
        section_style = ParagraphStyle(
            'Section',
            parent=styles['Heading2'],
            fontSize=14,
            textColor=colors.HexColor('#1f2937',
            keepWithNext=1,
        ),
            spaceBefore=10,
            spaceAfter=6,
            fontName='Helvetica-Bold'
        )
        
        normal_style = ParagraphStyle(
            'Normal',
            parent=styles['Normal'],
            fontSize=11,
            spaceAfter=6,
            alignment=TA_JUSTIFY,
            leading=13
        )
        
        # Stile Heading3 personalizzato con spazi ridotti
        heading3_style = ParagraphStyle(
            'Heading3',
            parent=styles['Heading3'],
            fontSize=12,
            textColor=colors.HexColor('#1f2937'),
            spaceBefore=6,
            spaceAfter=4,
            fontName='Helvetica-Bold',
            leading=14
        )
        
        # Titolo
        story.append(Paragraph("REPORT ESAME HRV", title_style))
        story.append(Paragraph("Analisi della Variabilità della Frequenza Cardiaca", subtitle_style))
        story.append(Spacer(1, 6))
        
        # Informazioni paziente e sessione
        info_text = f"<b>Paziente:</b> {paziente_nome or paziente_id}<br/>"
        info_text += f"<b>Data esame:</b> {data_sessione}<br/>"
        info_text += f"<b>Numero rilevazioni:</b> {sintesi['n_rilevazioni']}"
        story.append(Paragraph(info_text, normal_style))
        story.append(Spacer(1, 10))
        
        # Introduzione
        story.append(Paragraph("<b>Cos'è l'esame HRV?</b>", section_style))
        intro_text = """
        L'esame HRV (Heart Rate Variability - Variabilità della Frequenza Cardiaca) è un'analisi non invasiva 
        che valuta il funzionamento del sistema nervoso autonomo, responsabile del controllo delle funzioni 
        involontarie del nostro organismo come la frequenza cardiaca, la pressione arteriosa e la digestione.
        <br/><br/>
        Durante la seduta di trattamento terapeutico manuale, abbiamo monitorato la tua variabilità cardiaca 
        nelle diverse fasi: <b>riposo</b>, <b>attivazione</b> (durante le tecniche di mobilizzazione e attivazione) 
        e <b>bilanciamento/rilascio</b> (durante le tecniche di rilascio e riequilibrio).
        """
        story.append(Paragraph(intro_text, normal_style))
        story.append(Spacer(1, 15))
        
        # Stato generale
        story.append(Paragraph("<b>Stato Generale del Tuo Sistema Autonomico</b>", section_style))
        stato_generale = sintesi['interpretazione'].get('stato_generale', '')
        story.append(Paragraph(stato_generale.replace('🟢', '').replace('🟡', '').replace('🔴', ''), normal_style))
        story.append(Spacer(1, 15))
        
        # Parametri principali
        story.append(Paragraph("<b>Parametri Principali della Sessione</b>", section_style))
        
        # 🆕 Se ci sono parametri basali, mostra quelli con nota, altrimenti medie globali
        usa_parametri_basali = sintesi.get('parametri_basali') and sintesi['parametri_basali']
        
        # Tabella parametri - usa Paragraph per word wrap
        cell_style = ParagraphStyle('CellStyle', parent=styles['Normal'], fontSize=9, leading=11)
        header_style = ParagraphStyle('HeaderStyle', parent=styles['Normal'], fontSize=10, fontName='Helvetica-Bold')
        
        # Determina valori da mostrare (priorità ai basali se disponibili)
        rmssd_valore = sintesi['parametri_basali'].get('rmssd') if usa_parametri_basali else sintesi['parametri_medi'].get('rmssd', 0)
        sdnn_valore = sintesi['parametri_basali'].get('sdnn') if usa_parametri_basali else sintesi['parametri_medi'].get('sdnn', 0)
        lf_hf_valore = sintesi['parametri_basali'].get('lf_hf_ratio') if usa_parametri_basali else sintesi['parametri_medi'].get('lf_hf_ratio', 0)
        mean_hr_valore = sintesi['parametri_medi'].get('mean_hr', 0)
        
        # 🆕 Valori VLF
        vlf_power_valore = sintesi['parametri_basali'].get('vlf_power') if usa_parametri_basali else sintesi['parametri_medi'].get('vlf_power', 0)
        total_power_valore = sintesi['parametri_basali'].get('total_power') if usa_parametri_basali else sintesi['parametri_medi'].get('total_power', 0)
        # Gestisci None e assicura valori numerici
        vlf_power_valore = vlf_power_valore if vlf_power_valore is not None else 0.0
        total_power_valore = total_power_valore if total_power_valore is not None else 0.0
        vlf_percentuale = (vlf_power_valore / total_power_valore * 100) if total_power_valore > 0 else 0.0
        
        # Etichetta parametro RMSSD
        rmssd_label = 'RMSSD (Fase Basale)' if usa_parametri_basali else 'RMSSD Medio'
        rmssd_desc = 'Indica la capacità di recupero e adattamento del sistema (valore basale prioritario)' if usa_parametri_basali else 'Indica la capacità di recupero e adattamento del sistema'
        
        param_data = [
            [Paragraph('<b>Parametro</b>', header_style), 
             Paragraph('<b>Valore</b>', header_style), 
             Paragraph('<b>Significato</b>', header_style)],
            [Paragraph(rmssd_label, cell_style), 
             Paragraph(f"{rmssd_valore:.1f} ms", cell_style), 
             Paragraph(rmssd_desc, cell_style)],
            [Paragraph('Potenza VLF (Riserva Sistemica)', cell_style),
             Paragraph(f"{vlf_percentuale:.1f}%", cell_style),
             Paragraph('Rappresenta la salute metabolica a lungo termine e la capacità di prevenire infortuni', cell_style)],
            [Paragraph('SDNN Medio', cell_style), 
             Paragraph(f"{sdnn_valore:.1f} ms", cell_style), 
             Paragraph('Misura la variabilità complessiva del sistema autonomico', cell_style)],
            [Paragraph('LF/HF Ratio', cell_style), 
             Paragraph(f"{lf_hf_valore:.2f}", cell_style), 
             Paragraph('Bilanciamento tra sistema simpatico (attivazione) e parasimpatico (riposo)', cell_style)],
            [Paragraph('Frequenza Cardiaca Media', cell_style), 
             Paragraph(f"{mean_hr_valore:.1f} bpm", cell_style), 
             Paragraph('Frequenza cardiaca media durante l\'esame', cell_style)]
        ]
        
        # Aggiungi nota se si usano parametri basali
        if usa_parametri_basali:
            story.append(Paragraph(
                "<i>Nota: I valori mostrati sono quelli della fase basale (riposo), che rappresentano la condizione cronica "
                "del sistema autonomico e hanno priorità nella valutazione clinica rispetto alle medie globali.</i>",
                ParagraphStyle('NoteStyle', parent=normal_style, fontSize=9, textColor=colors.HexColor('#6b7280'), fontStyle='italic')
            ))
            story.append(Spacer(1, 10))
        
        # Calcola larghezza colonne in base alla pagina (A4 width - margini)
        page_width = A4[0] - 4*cm  # Sottrai margini sinistro e destro
        param_table = Table(param_data, colWidths=[4*cm, 3*cm, page_width - 7*cm])
        param_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#3b82f6')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ]))
        story.append(param_table)
        story.append(Spacer(1, 10))
        
        # 🆕 NUOVA SEZIONE: Parametri Completi con Riferimenti e Interpretazione Clinica
        # Recupera dati paziente per età e sesso
        eta = None
        sesso = 'M'
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT eta, sesso FROM pazienti WHERE id = ?', (paziente_id,))
                result = cursor.fetchone()
                if result:
                    eta = result[0] if result[0] else 40
                    sesso = result[1] if result[1] else 'M'
        except:
            eta = 40
            sesso = 'M'
        
        # Calcola valori di riferimento
        valori_riferimento = self.calcola_valori_riferimento_hrv(eta, sesso)
        
        story.append(Paragraph("<b>Parametri Completi con Riferimenti Clinici</b>", section_style))
        story.append(Paragraph(
            f"I seguenti parametri sono confrontati con i valori di riferimento per la tua età ({eta} anni) e sesso ({'Maschio' if sesso == 'M' else 'Femmina'}). "
            "I colori indicano lo stato di ogni parametro: <font color='#10b981'><b>verde</b></font> = ottimale, "
            "<font color='#f59e0b'><b>giallo</b></font> = normale, <font color='#ef4444'><b>rosso</b></font> = richiede attenzione.",
            normal_style
        ))
        story.append(Spacer(1, 10))
        
        # Prepara dati per tabella completa
        parametri_completi = []
        
        # RMSSD
        rmssd_val = rmssd_valore
        interp_rmssd = self.interpreta_valore_rispetto_riferimento('rmssd', rmssd_val, valori_riferimento, eta, sesso)
        colore_rmssd = '#10b981' if interp_rmssd and interp_rmssd['colore'] == 'verde' else ('#f59e0b' if interp_rmssd and interp_rmssd['colore'] == 'giallo' else '#ef4444')
        stato_rmssd = interp_rmssd['label'] if interp_rmssd else 'N/D'
        parametri_completi.append([
            Paragraph('RMSSD', cell_style),
            Paragraph(f"<font color='{colore_rmssd}'><b>{rmssd_val:.1f} ms</b></font>", cell_style),
            Paragraph(f"{valori_riferimento['rmssd']['riferimento']:.1f} ms", cell_style),
            Paragraph(f"<font color='{colore_rmssd}'><b>{stato_rmssd}</b></font>", cell_style),
            Paragraph(interp_rmssd['messaggio_clinico'] if interp_rmssd else 'N/D', cell_style)
        ])
        
        # SDNN
        interp_sdnn = self.interpreta_valore_rispetto_riferimento('sdnn', sdnn_valore, valori_riferimento, eta, sesso)
        colore_sdnn = '#10b981' if interp_sdnn and interp_sdnn['colore'] == 'verde' else ('#f59e0b' if interp_sdnn and interp_sdnn['colore'] == 'giallo' else '#ef4444')
        stato_sdnn = interp_sdnn['label'] if interp_sdnn else 'N/D'
        parametri_completi.append([
            Paragraph('SDNN', cell_style),
            Paragraph(f"<font color='{colore_sdnn}'><b>{sdnn_valore:.1f} ms</b></font>", cell_style),
            Paragraph(f"{valori_riferimento['sdnn']['riferimento']:.1f} ms", cell_style),
            Paragraph(f"<font color='{colore_sdnn}'><b>{stato_sdnn}</b></font>", cell_style),
            Paragraph(interp_sdnn['messaggio_clinico'] if interp_sdnn else 'N/D', cell_style)
        ])
        
        # pNN50
        pnn50_val = sintesi['parametri_basali'].get('pnn50') if usa_parametri_basali else sintesi['parametri_medi'].get('pnn50', 0)
        if pnn50_val:
            interp_pnn50 = self.interpreta_valore_rispetto_riferimento('pnn50', pnn50_val, valori_riferimento, eta, sesso)
            colore_pnn50 = '#10b981' if interp_pnn50 and interp_pnn50['colore'] == 'verde' else ('#f59e0b' if interp_pnn50 and interp_pnn50['colore'] == 'giallo' else '#ef4444')
            stato_pnn50 = interp_pnn50['label'] if interp_pnn50 else 'N/D'
            parametri_completi.append([
                Paragraph('pNN50', cell_style),
                Paragraph(f"<font color='{colore_pnn50}'><b>{pnn50_val:.1f}%</b></font>", cell_style),
                Paragraph(f"{valori_riferimento['pnn50']['riferimento']:.1f}%", cell_style),
                Paragraph(f"<font color='{colore_pnn50}'><b>{stato_pnn50}</b></font>", cell_style),
                Paragraph(interp_pnn50['messaggio_clinico'] if interp_pnn50 else 'N/D', cell_style)
            ])
        
        # LF/HF Ratio
        interp_lf_hf = self.interpreta_valore_rispetto_riferimento('lf_hf_ratio', lf_hf_valore, valori_riferimento, eta, sesso)
        colore_lf_hf = '#10b981' if interp_lf_hf and interp_lf_hf['colore'] == 'verde' else ('#f59e0b' if interp_lf_hf and interp_lf_hf['colore'] == 'giallo' else ('#ef4444' if interp_lf_hf and interp_lf_hf['colore'] == 'rosso' else '#3b82f6'))
        stato_lf_hf = interp_lf_hf['label'] if interp_lf_hf else 'N/D'
        parametri_completi.append([
            Paragraph('LF/HF Ratio', cell_style),
            Paragraph(f"<font color='{colore_lf_hf}'><b>{lf_hf_valore:.2f}</b></font>", cell_style),
            Paragraph(f"{valori_riferimento['lf_hf_ratio']['riferimento']:.2f}", cell_style),
            Paragraph(f"<font color='{colore_lf_hf}'><b>{stato_lf_hf}</b></font>", cell_style),
            Paragraph(interp_lf_hf['messaggio_clinico'] if interp_lf_hf else 'N/D', cell_style)
        ])
        
        # VLF Power %
        interp_vlf = self.interpreta_valore_rispetto_riferimento('vlf_power_perc', vlf_percentuale, valori_riferimento, eta, sesso)
        colore_vlf = '#10b981' if interp_vlf and interp_vlf['colore'] == 'verde' else ('#f59e0b' if interp_vlf and interp_vlf['colore'] == 'giallo' else '#ef4444')
        stato_vlf = interp_vlf['label'] if interp_vlf else 'N/D'
        parametri_completi.append([
            Paragraph('VLF Power %', cell_style),
            Paragraph(f"<font color='{colore_vlf}'><b>{vlf_percentuale:.1f}%</b></font>", cell_style),
            Paragraph(f"{valori_riferimento['vlf_power_perc']['riferimento']:.1f}%", cell_style),
            Paragraph(f"<font color='{colore_vlf}'><b>{stato_vlf}</b></font>", cell_style),
            Paragraph(interp_vlf['messaggio_clinico'] if interp_vlf else 'N/D', cell_style)
        ])
        
        # Total Power
        interp_total = self.interpreta_valore_rispetto_riferimento('total_power', total_power_valore, valori_riferimento, eta, sesso)
        colore_total = '#10b981' if interp_total and interp_total['colore'] == 'verde' else ('#f59e0b' if interp_total and interp_total['colore'] == 'giallo' else '#ef4444')
        stato_total = interp_total['label'] if interp_total else 'N/D'
        parametri_completi.append([
            Paragraph('Total Power', cell_style),
            Paragraph(f"<font color='{colore_total}'><b>{total_power_valore:.0f} ms²</b></font>", cell_style),
            Paragraph(f"{valori_riferimento['total_power']['riferimento']:.0f} ms²", cell_style),
            Paragraph(f"<font color='{colore_total}'><b>{stato_total}</b></font>", cell_style),
            Paragraph(interp_total['messaggio_clinico'] if interp_total else 'N/D', cell_style)
        ])
        
        # Stress Index
        stress_index_val = sintesi['parametri_basali'].get('stress_index') if usa_parametri_basali else sintesi['parametri_medi'].get('stress_index', 0)
        if stress_index_val:
            interp_stress = self.interpreta_valore_rispetto_riferimento('stress_index', stress_index_val, valori_riferimento, eta, sesso)
            colore_stress = '#10b981' if interp_stress and interp_stress['colore'] == 'verde' else ('#f59e0b' if interp_stress and interp_stress['colore'] == 'giallo' else ('#ef4444' if interp_stress and interp_stress['colore'] == 'rosso' else '#f97316'))
            stato_stress = interp_stress['label'] if interp_stress else 'N/D'
            parametri_completi.append([
                Paragraph('Stress Index', cell_style),
                Paragraph(f"<font color='{colore_stress}'><b>{stress_index_val:.1f}</b></font>", cell_style),
                Paragraph(f"<{valori_riferimento['stress_index']['riferimento']:.0f}", cell_style),
                Paragraph(f"<font color='{colore_stress}'><b>{stato_stress}</b></font>", cell_style),
                Paragraph(interp_stress['messaggio_clinico'] if interp_stress else 'N/D', cell_style)
            ])
        
        # LF Power e HF Power (valori assoluti)
        lf_power_val = sintesi['parametri_basali'].get('lf_power') if usa_parametri_basali else sintesi['parametri_medi'].get('lf_power', 0)
        hf_power_val = sintesi['parametri_basali'].get('hf_power') if usa_parametri_basali else sintesi['parametri_medi'].get('hf_power', 0)
        if lf_power_val:
            parametri_completi.append([
                Paragraph('LF Power', cell_style),
                Paragraph(f"{lf_power_val:.1f} ms²", cell_style),
                Paragraph("N/D", cell_style),
                Paragraph("N/D", cell_style),
                Paragraph('Attività simpatica e parasimpatica (0.04-0.15 Hz)', cell_style)
            ])
        if hf_power_val:
            parametri_completi.append([
                Paragraph('HF Power', cell_style),
                Paragraph(f"{hf_power_val:.1f} ms²", cell_style),
                Paragraph("N/D", cell_style),
                Paragraph("N/D", cell_style),
                Paragraph('Attività parasimpatica/vagale (0.15-0.4 Hz)', cell_style)
            ])
        
        # Header tabella
        header_completi = [
            [Paragraph('<b>Parametro</b>', header_style),
             Paragraph('<b>Valore</b>', header_style),
             Paragraph('<b>Riferimento</b>', header_style),
             Paragraph('<b>Stato</b>', header_style),
             Paragraph('<b>Interpretazione Clinica</b>', header_style)]
        ]
        
        # Tabella completa con colori
        table_data_completi = header_completi + parametri_completi
        page_width = A4[0] - 4*cm
        table_completi = Table(table_data_completi, colWidths=[
            page_width * 0.20,  # Parametro
            page_width * 0.15,  # Valore
            page_width * 0.15,  # Riferimento
            page_width * 0.15,  # Stato
            page_width * 0.35   # Interpretazione
        ])
        
        # Stile tabella con colori alternati
        table_style_completi = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1f2937')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 8),
            ('RIGHTPADDING', (0, 0), (-1, -1), 8),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
        ]
        table_completi.setStyle(TableStyle(table_style_completi))
        story.append(table_completi)
        story.append(Spacer(1, 12))
        
        # 🆕 SEZIONE: Confronto Evolutivo (se ci sono sessioni precedenti)
        sessioni_tutte = self.get_hrv_raggruppati_per_sessione(paziente_id)
        if len(sessioni_tutte) > 1:
            story.append(PageBreak())
            story.append(Paragraph("<b>Evoluzione nel Tempo</b>", section_style))
            story.append(Paragraph(
                "Confronto dei parametri principali tra questa sessione e le sessioni precedenti per monitorare l'evoluzione del tuo sistema autonomico.",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            # Prepara dati per confronto
            sessioni_ordinate = sorted(sessioni_tutte.keys(), reverse=True)[:5]  # Ultime 5 sessioni
            evoluzione_data = [
                [Paragraph('<b>Data Sessione</b>', header_style),
                 Paragraph('<b>RMSSD (ms)</b>', header_style),
                 Paragraph('<b>SDNN (ms)</b>', header_style),
                 Paragraph('<b>LF/HF</b>', header_style),
                 Paragraph('<b>VLF %</b>', header_style)]
            ]
            
            for data_sess in sessioni_ordinate:
                rilev_sess = sessioni_tutte[data_sess]
                sintesi_sess = self.analizza_sessione_hrv(rilev_sess, paziente_id=paziente_id)
                
                rmssd_sess = sintesi_sess['parametri_basali'].get('rmssd') if sintesi_sess.get('parametri_basali') else sintesi_sess['parametri_medi'].get('rmssd', 0)
                sdnn_sess = sintesi_sess['parametri_basali'].get('sdnn') if sintesi_sess.get('parametri_basali') else sintesi_sess['parametri_medi'].get('sdnn', 0)
                lf_hf_sess = sintesi_sess['parametri_basali'].get('lf_hf_ratio') if sintesi_sess.get('parametri_basali') else sintesi_sess['parametri_medi'].get('lf_hf_ratio', 0)
                vlf_sess = sintesi_sess['parametri_basali'].get('vlf_power', 0) if sintesi_sess.get('parametri_basali') else sintesi_sess['parametri_medi'].get('vlf_power', 0)
                total_sess = sintesi_sess['parametri_basali'].get('total_power', 0) if sintesi_sess.get('parametri_basali') else sintesi_sess['parametri_medi'].get('total_power', 0)
                vlf_perc_sess = (vlf_sess / total_sess * 100) if total_sess > 0 else 0
                
                # Evidenzia sessione corrente
                if data_sess == data_sessione:
                    data_style = ParagraphStyle('DataCurrent', parent=cell_style, fontName='Helvetica-Bold', textColor=colors.HexColor('#3b82f6'))
                    evoluzione_data.append([
                        Paragraph(f"<b>{data_sess}</b> (attuale)", data_style),
                        Paragraph(f"{rmssd_sess:.1f}", cell_style),
                        Paragraph(f"{sdnn_sess:.1f}", cell_style),
                        Paragraph(f"{lf_hf_sess:.2f}", cell_style),
                        Paragraph(f"{vlf_perc_sess:.1f}%", cell_style)
                    ])
                else:
                    evoluzione_data.append([
                        Paragraph(data_sess, cell_style),
                        Paragraph(f"{rmssd_sess:.1f}", cell_style),
                        Paragraph(f"{sdnn_sess:.1f}", cell_style),
                        Paragraph(f"{lf_hf_sess:.2f}", cell_style),
                        Paragraph(f"{vlf_perc_sess:.1f}%", cell_style)
                    ])
            
            table_evoluzione = Table(evoluzione_data, colWidths=[page_width * 0.25] + [page_width * 0.1875] * 4)
            table_evoluzione.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#3b82f6')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e5e7eb')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9fafb')]),
            ]))
            story.append(table_evoluzione)
            story.append(Spacer(1, 10))
        
        # 🆕 1. ANALISI SEGMENTATA: Mostra parametri basali e bilanciamento
        if sintesi.get('parametri_basali') and sintesi['parametri_basali']:
            story.append(Paragraph("<b>Analisi Segmentata per Fase</b>", section_style))
            story.append(Paragraph(
                "La fase di riposo rappresenta la condizione basale cronica del tuo sistema autonomico. "
                "I valori di questa fase hanno priorità nella valutazione clinica perché indicano lo stato "
                "con cui entri in studio, non solo la media della sessione.",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            # Tabella comparativa basale vs bilanciamento
            segment_data = [
                [Paragraph('<b>Parametro</b>', header_style),
                 Paragraph('<b>Fase Basale (Riposo)</b>', header_style),
                 Paragraph('<b>Fase Bilanciamento/Rilascio</b>', header_style)],
            ]
            
            # RMSSD
            if sintesi['parametri_basali'].get('rmssd'):
                rmssd_basale = sintesi['parametri_basali']['rmssd']
                rmssd_bilanciamento = sintesi['parametri_bilanciamento'].get('rmssd', 'N/D') if sintesi.get('parametri_bilanciamento') else 'N/D'
                if isinstance(rmssd_bilanciamento, (int, float)):
                    rmssd_bilanciamento = f"{rmssd_bilanciamento:.1f} ms"
                segment_data.append([
                    Paragraph('RMSSD', cell_style),
                    Paragraph(f"{rmssd_basale:.1f} ms", cell_style),
                    Paragraph(str(rmssd_bilanciamento), cell_style)
                ])
            
            # LF/HF
            if sintesi['parametri_basali'].get('lf_hf_ratio'):
                lf_hf_basale = sintesi['parametri_basali']['lf_hf_ratio']
                lf_hf_bilanciamento = sintesi['parametri_bilanciamento'].get('lf_hf_ratio', 'N/D') if sintesi.get('parametri_bilanciamento') else 'N/D'
                if isinstance(lf_hf_bilanciamento, (int, float)):
                    lf_hf_bilanciamento = f"{lf_hf_bilanciamento:.2f}"
                segment_data.append([
                    Paragraph('LF/HF Ratio', cell_style),
                    Paragraph(f"{lf_hf_basale:.2f}", cell_style),
                    Paragraph(str(lf_hf_bilanciamento), cell_style)
                ])
            
            if len(segment_data) > 1:  # Se ci sono dati oltre l'header
                segment_table = Table(segment_data, colWidths=[4*cm, 4*cm, 4*cm])
                segment_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#3b82f6')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('FONTSIZE', (0, 0), (-1, 0), 10),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('BOTTOMPADDING', (0, 1), (-1, -1), 6),
                    ('LEFTPADDING', (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                ]))
                story.append(segment_table)
                story.append(Spacer(1, 8))  # Spazio ridotto dopo tabella
        
        # Analisi per fasi
        story.append(Paragraph("<b>Come Ti Sei Comportato nelle Diverse Fasi</b>", section_style))
        
        # Raggruppa per condizioni/fasi
        fasi_analisi = {}
        for rilevazione in rilevazioni:
            condizione = rilevazione.get('condizioni_rilevazione') or rilevazione.get('fase_test', 'N/D')
            if condizione not in fasi_analisi:
                fasi_analisi[condizione] = []
            fasi_analisi[condizione].append(rilevazione)
        
        # Descrivi ogni fase con contestualizzazione dinamica
        for fase, rilevazioni_fase in fasi_analisi.items():
            fase_nome = self._traduci_fase_paziente(fase)
            story.append(Paragraph(f"<b>{fase_nome}</b>", styles['Heading3']))
            
            # Calcola medie per questa fase
            rmssd_fase = [r.get('rmssd', 0) for r in rilevazioni_fase if r.get('rmssd')]
            lf_hf_fase = [r.get('lf_hf_ratio', 0) for r in rilevazioni_fase if r.get('lf_hf_ratio')]
            
            if rmssd_fase:
                rmssd_medio = sum(rmssd_fase) / len(rmssd_fase)
                lf_hf_medio = sum(lf_hf_fase) / len(lf_hf_fase) if lf_hf_fase else 0
                
                # 🆕 Usa interpretazione contestualizzata se disponibile
                parametri_fase = {'rmssd': rmssd_medio, 'lf_hf_ratio': lf_hf_medio}
                interpretazione_contextualizzata = self._interpreta_fase_contextualizzata(sintesi, fase, parametri_fase)
                
                if interpretazione_contextualizzata:
                    story.append(Paragraph(interpretazione_contextualizzata, normal_style))
                else:
                    # Fallback alla funzione originale
                    interpretazione_fase = self._interpreta_fase_paziente(fase, rmssd_medio, lf_hf_medio)
                    story.append(Paragraph(interpretazione_fase, normal_style))
            
            story.append(Spacer(1, 10))
        
        # Tendenze e adattamento
        if sintesi.get('tendenze'):
            story.append(Paragraph("<b>Andamento durante la Sessione</b>", section_style))
            
            tendenza_text = ""
            if 'rmssd' in sintesi['tendenze']:
                tend = sintesi['tendenze']['rmssd']
                var_perc = tend.get('variazione_percentuale', 0)
                if var_perc > 10:
                    tendenza_text += f"Durante la sessione, la tua capacità di recupero è migliorata del {abs(var_perc):.1f}%, "
                    tendenza_text += "indicando un buon adattamento alle tecniche terapeutiche applicate. "
                elif var_perc < -10:
                    tendenza_text += f"Durante la sessione, abbiamo osservato una riduzione della variabilità del {abs(var_perc):.1f}%, "
                    tendenza_text += "che potrebbe indicare un momento di affaticamento o necessità di recupero. "
                else:
                    tendenza_text += "Durante la sessione, la tua variabilità è rimasta stabile, "
                    tendenza_text += "indicando un buon equilibrio del sistema autonomico. "
            
            if sintesi['interpretazione'].get('adattamento'):
                adattamento = sintesi['interpretazione']['adattamento']
                tendenza_text += adattamento.replace('🟢', '').replace('🟡', '').replace('🔴', '')
            
            if tendenza_text:
                story.append(Paragraph(tendenza_text, normal_style))
            story.append(Spacer(1, 15))
        
        # 🆕 MODULO INSIGHT CLINICO AVANZATO: Analisi del Carico Interno
        # Le variabili verranno impostate dopo il calcolo delle medie per fase
        insight_attivato = False
        rmssd_riduzione_perc = None
        lf_hf_bilanciamento = None
        fase_bilanciamento_nome = None
        
        # Prepara dati per il grafico (necessario per calcolare le medie e verificare le condizioni)
        story.append(Paragraph("<b>Grafico Andamento Parametri HRV</b>", section_style))
        
        # Prepara dati per il grafico
        fasi_grafico = []
        rmssd_grafico = []
        lf_hf_grafico = []
        vlf_perc_grafico = []  # 🆕 VLF come percentuale
        
        # Raggruppa rilevazioni per fase
        fasi_ordinate = {}
        for rilevazione in rilevazioni:
            condizione = rilevazione.get('condizioni_rilevazione') or rilevazione.get('fase_test', 'N/D')
            if condizione not in fasi_ordinate:
                fasi_ordinate[condizione] = {'rmssd': [], 'lf_hf': [], 'vlf_perc': []}
            
            if rilevazione.get('rmssd'):
                fasi_ordinate[condizione]['rmssd'].append(rilevazione.get('rmssd'))
            if rilevazione.get('lf_hf_ratio'):
                fasi_ordinate[condizione]['lf_hf'].append(rilevazione.get('lf_hf_ratio'))
            # 🆕 Calcola VLF percentuale
            vlf_power = rilevazione.get('vlf_power', 0) or 0
            total_power = rilevazione.get('total_power', 0) or 0
            if total_power > 0 and vlf_power is not None:
                vlf_perc = (vlf_power / total_power) * 100
                fasi_ordinate[condizione]['vlf_perc'].append(vlf_perc)
        
        # Ordina fasi (riposo/basale prima, poi attivazione, poi bilanciamento)
        ordine_fasi = {'riposo': 1, 'basale': 1, 'pre-trattamento': 1, 'pre trattamento': 1,
                      'attivazione': 2, 'att': 2,
                      'bilanciamento': 3, 'rilascio': 3, 'post-trattamento': 3, 'post trattamento': 3, 'recupero': 3}
        
        def chiave_ordine(fase):
            fase_lower = fase.lower()
            for key, val in ordine_fasi.items():
                if key in fase_lower:
                    return val
            return 99  # Fasi non riconosciute alla fine
        
        fasi_sorted = sorted(fasi_ordinate.keys(), key=chiave_ordine)
        
        # Calcola medie per fase
        for fase in fasi_sorted:
            fase_nome = self._traduci_fase_paziente(fase)
            fasi_grafico.append(fase_nome)
            
            if fasi_ordinate[fase]['rmssd']:
                rmssd_medio = sum(fasi_ordinate[fase]['rmssd']) / len(fasi_ordinate[fase]['rmssd'])
                rmssd_grafico.append(rmssd_medio)
            else:
                rmssd_grafico.append(0)
            
            if fasi_ordinate[fase]['lf_hf']:
                lf_hf_medio = sum(fasi_ordinate[fase]['lf_hf']) / len(fasi_ordinate[fase]['lf_hf'])
                lf_hf_grafico.append(lf_hf_medio)
            else:
                lf_hf_grafico.append(0)
            
            # 🆕 Calcola VLF percentuale medio per fase
            if fasi_ordinate[fase]['vlf_perc']:
                vlf_perc_medio = sum(fasi_ordinate[fase]['vlf_perc']) / len(fasi_ordinate[fase]['vlf_perc'])
                vlf_perc_grafico.append(vlf_perc_medio)
            else:
                vlf_perc_grafico.append(0)
            
            # 🆕 Verifica condizioni per Insight Clinico Avanzato (dopo aver calcolato le medie)
            fase_lower = fase.lower()
            if any(term in fase_lower for term in ['bilanciamento', 'rilascio', 'rilasci']):
                fase_bilanciamento_nome = fase
                
                # Verifica LF/HF > 4.0
                if fasi_ordinate[fase]['lf_hf']:
                    lf_hf_medio_fase = sum(fasi_ordinate[fase]['lf_hf']) / len(fasi_ordinate[fase]['lf_hf'])
                    if lf_hf_medio_fase > 4.0:
                        insight_attivato = True
                        lf_hf_bilanciamento = lf_hf_medio_fase
                
                # Verifica riduzione RMSSD > 50% rispetto al basale
                if sintesi.get('parametri_basali') and sintesi['parametri_basali'].get('rmssd'):
                    rmssd_basale = sintesi['parametri_basali']['rmssd']
                    if fasi_ordinate[fase]['rmssd']:
                        rmssd_medio_fase = sum(fasi_ordinate[fase]['rmssd']) / len(fasi_ordinate[fase]['rmssd'])
                        if rmssd_basale > 0 and rmssd_medio_fase > 0:
                            rmssd_riduzione_perc = ((rmssd_basale - rmssd_medio_fase) / rmssd_basale) * 100
                            if rmssd_riduzione_perc > 50:
                                insight_attivato = True
                                if lf_hf_bilanciamento is None and fasi_ordinate[fase]['lf_hf']:
                                    lf_hf_bilanciamento = sum(fasi_ordinate[fase]['lf_hf']) / len(fasi_ordinate[fase]['lf_hf'])
        
        # Genera grafico solo se ci sono almeno 2 fasi
        if len(fasi_grafico) >= 2 and any(rmssd_grafico):
            try:
                # 🆕 Crea figura con 3 subplot (RMSSD, LF/HF, VLF)
                fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(10, 8))
                fig.patch.set_facecolor('white')
                
                # Grafico 1: RMSSD
                x_pos = range(len(fasi_grafico))
                bars1 = ax1.bar(x_pos, rmssd_grafico, color=['#3b82f6', '#10b981', '#f59e0b'][:len(fasi_grafico)], alpha=0.7)
                ax1.set_xlabel('Fase', fontsize=10, fontweight='bold')
                ax1.set_ylabel('RMSSD (ms)', fontsize=10, fontweight='bold')
                ax1.set_title('Andamento RMSSD durante la Sessione', fontsize=12, fontweight='bold')
                ax1.set_xticks(x_pos)
                ax1.set_xticklabels(fasi_grafico, rotation=15, ha='right', fontsize=9)
                ax1.grid(axis='y', alpha=0.3, linestyle='--')
                
                # Aggiungi valori sulle barre e evidenziazioni per insight clinico
                for i, (bar, val) in enumerate(zip(bars1, rmssd_grafico)):
                    if val > 0:
                        ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 1,
                                f'{val:.1f}', ha='center', va='bottom', fontsize=9, fontweight='bold')
                        
                        # 🆕 Evidenziazione: Se questa è la fase di bilanciamento e c'è riduzione >50%
                        if insight_attivato and rmssd_riduzione_perc and rmssd_riduzione_perc > 50:
                            fase_nome_grafico = fasi_grafico[i].lower()
                            if any(term in fase_nome_grafico for term in ['bilanciamento', 'rilascio', 'rilasci']):
                                # Box colorato per intensità adattamento
                                box_text = f"Lavoro Interno\nElevato\n(-{rmssd_riduzione_perc:.1f}%)"
                                ax1.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 15,
                                        box_text, ha='center', va='bottom', fontsize=8, fontweight='bold',
                                        bbox=dict(boxstyle='round,pad=0.5', facecolor='#fef3c7', edgecolor='#f59e0b', linewidth=2),
                                        color='#92400e')
                
                # Linea di riferimento per RMSSD ottimale (50ms) e buona (30ms)
                ax1.axhline(y=50, color='green', linestyle='--', alpha=0.5, linewidth=1, label='Ottimale (50 ms)')
                ax1.axhline(y=30, color='orange', linestyle='--', alpha=0.5, linewidth=1, label='Buona (30 ms)')
                ax1.legend(loc='upper right', fontsize=8)
                
                # Grafico 2: LF/HF Ratio
                if any(lf_hf_grafico):
                    bars2 = ax2.bar(x_pos, lf_hf_grafico, color=['#ef4444', '#f59e0b', '#10b981'][:len(fasi_grafico)], alpha=0.7)
                    ax2.set_xlabel('Fase', fontsize=10, fontweight='bold')
                    ax2.set_ylabel('LF/HF Ratio', fontsize=10, fontweight='bold')
                    ax2.set_title('Andamento LF/HF Ratio durante la Sessione', fontsize=12, fontweight='bold')
                    ax2.set_xticks(x_pos)
                    ax2.set_xticklabels(fasi_grafico, rotation=15, ha='right', fontsize=9)
                    ax2.grid(axis='y', alpha=0.3, linestyle='--')
                    
                    # Aggiungi valori sulle barre e evidenziazioni per insight clinico
                    for i, (bar, val) in enumerate(zip(bars2, lf_hf_grafico)):
                        if val > 0:
                            ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.1,
                                    f'{val:.2f}', ha='center', va='bottom', fontsize=9, fontweight='bold')
                            
                            # 🆕 Evidenziazione: Se questa è la fase di bilanciamento e LF/HF > 4.0
                            if insight_attivato and lf_hf_bilanciamento and lf_hf_bilanciamento > 4.0:
                                fase_nome_grafico = fasi_grafico[i].lower()
                                if any(term in fase_nome_grafico for term in ['bilanciamento', 'rilascio', 'rilasci']):
                                    # Icona "Lavoro Interno Elevato"
                                    ax2.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                                            "⚡ Lavoro\nInterno\nElevato", ha='center', va='bottom', fontsize=8, fontweight='bold',
                                            bbox=dict(boxstyle='round,pad=0.5', facecolor='#fef3c7', edgecolor='#f59e0b', linewidth=2),
                                            color='#92400e')
                    
                    # Linee di riferimento per equilibrio (0.5-2.0) e stress elevato (>4.0)
                    ax2.axhspan(0.5, 2.0, alpha=0.2, color='green', label='Equilibrio ottimale')
                    ax2.axhline(y=4.0, color='red', linestyle='--', alpha=0.5, linewidth=1, label='Stress elevato (>4.0)')
                    ax2.legend(loc='upper right', fontsize=8)
                
                # 🆕 Grafico 3: VLF Power (percentuale)
                if any(vlf_perc_grafico):
                    bars3 = ax3.bar(x_pos, vlf_perc_grafico, color=['#f97316', '#fb923c', '#fdba74'][:len(fasi_grafico)], alpha=0.7)
                    ax3.set_xlabel('Fase', fontsize=10, fontweight='bold')
                    ax3.set_ylabel('VLF Power (%)', fontsize=10, fontweight='bold')
                    ax3.set_title('Andamento VLF Power (Riserva Sistemica) durante la Sessione', fontsize=12, fontweight='bold')
                    ax3.set_xticks(x_pos)
                    ax3.set_xticklabels(fasi_grafico, rotation=15, ha='right', fontsize=9)
                    ax3.grid(axis='y', alpha=0.3, linestyle='--')
                    
                    # Aggiungi valori sulle barre
                    for i, (bar, val) in enumerate(zip(bars3, vlf_perc_grafico)):
                        if val > 0:
                            ax3.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.5,
                                    f'{val:.1f}%', ha='center', va='bottom', fontsize=9, fontweight='bold')
                    
                    # Linea di riferimento per VLF ottimale (>20%) e bassa (<20%)
                    ax3.axhline(y=20, color='orange', linestyle='--', alpha=0.5, linewidth=1, label='Soglia ottimale (20%)')
                    ax3.axhspan(0, 20, alpha=0.1, color='red', label='Riserva ridotta (<20%)')
                    ax3.legend(loc='upper right', fontsize=8)
                
                plt.tight_layout()
                
                # Salva grafico in buffer
                img_buffer = io.BytesIO()
                plt.savefig(img_buffer, format='png', dpi=150, bbox_inches='tight')
                img_buffer.seek(0)
                plt.close(fig)
                
                # Aggiungi immagine al PDF (altezza aumentata per 3 subplot)
                img = Image(img_buffer, width=16*cm, height=12.8*cm)  # Mantiene proporzione con 3 subplot
                story.append(img)
                story.append(Spacer(1, 8))
                
            except Exception as e:
                # Se il grafico fallisce, continua senza
                story.append(Paragraph(
                    f"<i>Grafico non disponibile</i>",
                    ParagraphStyle('ErrorStyle', parent=normal_style, fontSize=9, textColor=colors.HexColor('#6b7280'), fontStyle='italic')
                ))
                story.append(Spacer(1, 6))
        
        # 🆕 3. DELTA DI EFFICACIA: Quantifica la risposta terapeutica
        if sintesi.get('delta_efficacia') and sintesi['delta_efficacia']:
            story.append(Paragraph("<b>Efficacia del Trattamento</b>", section_style))
            
            delta_rmssd = sintesi['delta_efficacia'].get('rmssd', {})
            if delta_rmssd:
                delta_perc = delta_rmssd.get('delta_percentuale', 0)
                rmssd_basale = delta_rmssd.get('basale', 0)
                rmssd_bilanciamento = delta_rmssd.get('bilanciamento', 0)
                
                delta_text = f"""
                Il trattamento ha prodotto una variazione del RMSSD del <b>{delta_perc:+.1f}%</b> tra la fase di riposo 
                (valore basale: {rmssd_basale:.1f} ms) e la fase di bilanciamento/rilascio (valore finale: {rmssd_bilanciamento:.1f} ms).
                """
                
                if delta_perc > 0:
                    delta_text += f"<br/><br/>Questo incremento del {abs(delta_perc):.1f}% indica una <b>buona risposta terapeutica</b>, "
                    delta_text += "dimostrando che nonostante lo stress basale, il sistema ha migliorato la sua capacità di adattamento durante il trattamento."
                elif delta_perc < -5:
                    delta_text += f"<br/><br/>La riduzione del {abs(delta_perc):.1f}% richiede attenzione e potrebbe indicare la necessità "
                    delta_text += "di valutare l'approccio terapeutico o le condizioni del paziente durante il trattamento."
                else:
                    delta_text += f"<br/><br/>La variazione minima ({delta_perc:+.1f}%) indica che il sistema è rimasto stabile durante il trattamento."
                
                story.append(Paragraph(delta_text, normal_style))
                story.append(Spacer(1, 8))
        
        # 🆕 4. CORRELAZIONI CROSS-DATA: Mostra correlazioni HRV + SOAP
        # Recupera dati SOAP per mostrare anche i problemi clinici se non ci sono correlazioni
        soap_data_report = None
        if paziente_id:
            soap_data_report = self._recupera_dati_soap_paziente(paziente_id)
        
        if sintesi['interpretazione'].get('correlazioni_cross_data'):
            story.append(Paragraph("<b>Correlazioni Cliniche</b>", section_style))
            story.append(Paragraph(
                "I dati HRV sono stati correlati con le informazioni cliniche raccolte durante la valutazione SOAP. "
                "Le seguenti correlazioni possono aiutare a comprendere meglio l'origine dei sintomi.",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            for correlazione in sintesi['interpretazione']['correlazioni_cross_data']:
                titolo = correlazione.get('titolo', 'Correlazione Rilevata')
                messaggio = correlazione.get('messaggio', '')
                
                story.append(Paragraph(f"<b>{titolo}</b>", heading3_style))
                story.append(Paragraph(messaggio, normal_style))
                story.append(Spacer(1, 6))
            
            story.append(Spacer(1, 15))
        
        # 🆕 Mostra problemi clinici anche se non ci sono correlazioni specifiche
        if soap_data_report and not sintesi['interpretazione'].get('correlazioni_cross_data'):
            story.append(Paragraph("<b>Problemi Clinici Rilevati</b>", section_style))
            story.append(Paragraph(
                "Durante la valutazione clinica sono stati identificati i seguenti problemi che possono essere correlati "
                "ai risultati dell'esame HRV.",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            # Estrai informazioni da SOAP
            subjective = soap_data_report.get('subjective', {})
            assessment = soap_data_report.get('assessment', {})
            
            # Recupera ipotesi diagnostiche PRIMA di usarle
            ipotesi_diagnostiche = assessment.get('ipotesi_diagnostiche', []) if assessment else []
            
            # Mostra sintesi sintomatologia (non il testo grezzo)
            sintesi_sintomi = None
            if subjective.get('descrizione_sintomi'):
                sintesi_sintomi = self._sintetizza_sintomatologia(subjective.get('descrizione_sintomi', ''), ipotesi_diagnostiche)
                if sintesi_sintomi.strip():
                    story.append(Paragraph("<b>Sintomatologia riferita:</b>", heading3_style))
                    story.append(Paragraph(sintesi_sintomi, normal_style))
                    story.append(Spacer(1, 6))
            
            # Mostra ipotesi diagnostiche
            if ipotesi_diagnostiche and isinstance(ipotesi_diagnostiche, list) and len(ipotesi_diagnostiche) > 0:
                story.append(Paragraph("<b>Ipotesi diagnostiche:</b>", heading3_style))
                for ipotesi in ipotesi_diagnostiche:
                    if ipotesi and ipotesi.strip():
                        story.append(Paragraph(f"• {ipotesi}", normal_style))
                story.append(Spacer(1, 6))
            
            # 🆕 CORRELAZIONE SINTOMI-HRV: Aggiungi sezione che correla sintomi con parametri HRV
            if sintesi.get('parametri_medi') and (sintesi_sintomi or ipotesi_diagnostiche):
                story.append(Paragraph("<b>Correlazione tra Sintomatologia e Parametri HRV</b>", section_style))
                story.append(Paragraph(
                    "I parametri HRV misurati durante la sessione forniscono informazioni oggettive che possono essere correlate "
                    "con la sintomatologia riferita e le ipotesi diagnostiche.",
                    normal_style
                ))
                story.append(Spacer(1, 6))
                
                # Analizza correlazioni
                correlazioni_sintomi_hrv = []
                
                # RMSSD basso correlato con sintomi
                rmssd_medio = sintesi['parametri_medi'].get('rmssd', 0)
                if rmssd_medio < 30:
                    correlazioni_sintomi_hrv.append(
                        f"• <b>RMSSD ridotto ({rmssd_medio:.1f} ms):</b> Indica ridotta capacità di recupero del sistema autonomico. "
                        f"Questo può essere correlato a sintomi come stanchezza, difficoltà di recupero, e possibili disturbi del sonno. "
                        f"La sintomatologia riferita di 'stanchezza o fatica' trova riscontro oggettivo in questo parametro."
                    )
                
                # LF/HF elevato correlato con sintomi
                lf_hf_medio = sintesi['parametri_medi'].get('lf_hf_ratio', 0)
                if lf_hf_medio > 3.0:
                    correlazioni_sintomi_hrv.append(
                        f"• <b>LF/HF elevato ({lf_hf_medio:.2f}):</b> Indica predominanza simpatica e possibile stato di stress cronico. "
                        f"Questo può essere correlato a sintomi come dolori muscolari (es. cervicali, trapezi), tensione, "
                        f"e difficoltà di rilassamento. La 'cervicalgia cronica' e i 'blocchi forti a collo e trapezi' possono "
                        f"essere influenzati da questa attivazione simpatica persistente."
                    )
                
                # Stress Index elevato
                stress_index_medio = sintesi['parametri_medi'].get('stress_index', 0)
                if stress_index_medio > 150:
                    correlazioni_sintomi_hrv.append(
                        f"• <b>Stress Index elevato ({stress_index_medio:.1f}):</b> Indica elevato livello di stress sistemico. "
                        f"Questo può contribuire a sintomi come dolore cronico, rigidità muscolare, e difficoltà di recupero."
                    )
                
                # VLF Power basso
                vlf_power_medio = sintesi['parametri_medi'].get('vlf_power', 0)
                if vlf_power_medio > 0:
                    vlf_perc = (vlf_power_medio / sintesi['parametri_medi'].get('total_power', 1)) * 100 if sintesi['parametri_medi'].get('total_power', 0) > 0 else 0
                    if vlf_perc < 20:
                        correlazioni_sintomi_hrv.append(
                            f"• <b>VLF Power ridotto ({vlf_perc:.1f}%):</b> Indica ridotta riserva sistemica e possibile compromissione metabolica. "
                            f"Questo può essere correlato a sintomi di affaticamento cronico e difficoltà di recupero."
                        )
                
                # Disfunzione diaframmatica e respirazione
                if any('diaframm' in ip.lower() or 'respir' in ip.lower() for ip in ipotesi_diagnostiche if isinstance(ip, str)):
                    correlazioni_sintomi_hrv.append(
                        f"• <b>Disfunzione diaframmatica:</b> La sintomatologia riferita di 'respirare male' trova riscontro nelle misurazioni HRV. "
                        f"Un RMSSD ridotto può indicare compromissione della funzione vagale, che è strettamente correlata alla funzione diaframmatica."
                    )
                
                if correlazioni_sintomi_hrv:
                    for correlazione in correlazioni_sintomi_hrv:
                        story.append(Paragraph(correlazione, normal_style))
                        story.append(Spacer(1, 4))
                else:
                    story.append(Paragraph(
                        "I parametri HRV misurati sono nella norma e non mostrano correlazioni dirette con la sintomatologia riferita.",
                        normal_style
                    ))
                
                story.append(Spacer(1, 8))
            
            # Mostra osservazioni chiave
            osservazioni_chiave = assessment.get('osservazioni_chiave', '') if assessment else ''
            if osservazioni_chiave and osservazioni_chiave.strip():
                story.append(Paragraph("<b>Osservazioni cliniche:</b>", heading3_style))
                story.append(Paragraph(osservazioni_chiave, normal_style))
                story.append(Spacer(1, 6))
            
            story.append(Spacer(1, 10))  # Spazio ridotto prima della sezione successiva
        
        # 🆕 INSIGHTS DINAMICI: Mostra insights avanzati (delta relativo, dissociazione segno/sintomo)
        if sintesi['interpretazione'].get('insights_dinamici'):
            story.append(Spacer(1, 6))  # Spazio ridotto prima del titolo sezione
            story.append(Paragraph("<b>Analisi Clinica Avanzata</b>", section_style))
            story.append(Paragraph(
                "L'analisi approfondita dei dati HRV ha rivelato le seguenti informazioni cliniche specifiche "
                "per il tuo caso, che vanno oltre la semplice lettura dei valori numerici.",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            for insight in sintesi['interpretazione']['insights_dinamici']:
                titolo = insight.get('titolo', 'Insight Clinico')
                messaggio = insight.get('messaggio', '')
                severita = insight.get('severita', 'media')
                
                # Colore in base alla severità
                if severita == 'alta':
                    box_color = colors.HexColor('#fef2f2')
                    border_color = colors.HexColor('#dc2626')
                    text_color = colors.HexColor('#991b1b')
                elif severita == 'media':
                    box_color = colors.HexColor('#fef3c7')
                    border_color = colors.HexColor('#f59e0b')
                    text_color = colors.HexColor('#92400e')
                else:
                    box_color = colors.HexColor('#dbeafe')
                    border_color = colors.HexColor('#3b82f6')
                    text_color = colors.HexColor('#1e40af')
                
                insight_style = ParagraphStyle(
                    'InsightStyle',
                    parent=normal_style,
                    fontSize=11,
                    textColor=text_color,
                    backColor=box_color,
                    borderWidth=2,
                    borderColor=border_color,
                    borderPadding=12,
                    spaceBefore=4,
                    spaceAfter=8,
                    leading=14
                )
                
                story.append(Paragraph(f"<b>{titolo}</b>", heading3_style))
                story.append(Spacer(1, 4))  # Spazio ridotto tra titolo e box
                story.append(Paragraph(messaggio, insight_style))
                story.append(Spacer(1, 6))
            
            story.append(Spacer(1, 15))
        
        # 🆕 IPOTESI DIAGNOSTICHE WEIGHTED: Mostra ipotesi ordinate per forza dei dati
        if sintesi['interpretazione'].get('ipotesi_diagnostiche_weighted'):
            story.append(Paragraph("<b>Ipotesi Diagnostiche Supportate dai Dati HRV</b>", section_style))
            story.append(Paragraph(
                "Sulla base dell'analisi approfondita dei dati HRV, le seguenti ipotesi diagnostiche sono "
                "supportate con diversi livelli di evidenza. Le ipotesi sono ordinate per forza dei dati "
                "misurati (peso diagnostico).",
                normal_style
            ))
            story.append(Spacer(1, 10))
            
            for idx, ipotesi in enumerate(sintesi['interpretazione']['ipotesi_diagnostiche_weighted'], 1):
                nome_ipotesi = ipotesi.get('ipotesi', 'Ipotesi diagnostica')
                evidenza = ipotesi.get('evidenza', '')
                peso = ipotesi.get('peso', 0)
                
                # Calcola percentuale di confidenza
                confidenza_perc = int(peso * 100)
                
                story.append(Paragraph(f"<b>{idx}. {nome_ipotesi}</b> (Confidenza: {confidenza_perc}%)", heading3_style))
                story.append(Paragraph(evidenza, normal_style))
                story.append(Spacer(1, 6))
            
            story.append(Spacer(1, 15))
        
        # 🆕 Raccomandazioni Migliorate con Piano d'Azione
        story.append(Paragraph("<b>Piano d'Azione e Raccomandazioni</b>", section_style))
        
        raccomandazioni = sintesi['interpretazione'].get('raccomandazioni', [])
        
        # Verifica se è stato eseguito uno stress test respiratorio (cerca in TUTTE le rilevazioni del paziente, non solo questa sessione)
        stress_test_eseguito = False
        tecnica_assegnata = None
        miglior_delta_perc = 0.0
        
        # Recupera tutte le rilevazioni del paziente per trovare lo stress test
        tutte_rilevazioni = self.get_hrv_paziente(paziente_id, limit=100)
        
        # Cerca rilevazione basale per confronto (dalla prima seduta)
        rilevazione_basale = None
        for rilevazione in tutte_rilevazioni:
            condizioni = (rilevazione.get('condizioni_rilevazione') or '').lower()
            fase = (rilevazione.get('fase_test') or '').lower()
            if 'basale' in condizioni or 'riposo' in condizioni or ('basale' in fase and 'stress test' not in condizioni):
                rilevazione_basale = rilevazione
                break
        
        # Cerca rilevazioni di stress test e identifica la tecnica più efficace
        rilevazioni_stress_test = []
        termini_tecniche = ['6-4', '4-6', '5-2-5', '4-7-8', 'box', 'coerente', '7-11', '3-6-9', 'nadi', '2-1-2-1', 
                           'weil', 'shodhana', 'breathing']
        for rilevazione in tutte_rilevazioni:
            condizioni = (rilevazione.get('condizioni_rilevazione') or '').lower()
            fase = (rilevazione.get('fase_test') or '').lower()
            if 'stress test' in condizioni or 'stress test' in fase or any(term in condizioni or term in fase for term in termini_tecniche):
                rilevazioni_stress_test.append(rilevazione)
                stress_test_eseguito = True
        
        # Se ci sono rilevazioni di stress test, identifica la tecnica più efficace
        if rilevazioni_stress_test and rilevazione_basale:
            rmssd_basale = rilevazione_basale.get('rmssd', 0) or 0
            miglior_tecnica = None
            miglior_delta = -999
            
            for rilevazione in rilevazioni_stress_test:
                rmssd_test = rilevazione.get('rmssd', 0) or 0
                delta = rmssd_test - rmssd_basale
                delta_perc = (delta / rmssd_basale * 100) if rmssd_basale > 0 else 0
                
                condizioni = (rilevazione.get('condizioni_rilevazione') or '').lower()
                fase = (rilevazione.get('fase_test') or '').lower()
                
                if delta > miglior_delta:
                    miglior_delta = delta
                    miglior_delta_perc = delta_perc
                    # Identifica tecnica basata su condizioni o fase
                    if '7-11' in condizioni or '7-11' in fase:
                        miglior_tecnica = 'Respirazione 7-11'
                    elif '3-6-9' in condizioni or '3-6-9' in fase:
                        miglior_tecnica = 'Respirazione 3-6-9'
                    elif '4-7-8' in condizioni or '4-7-8' in fase or 'weil' in condizioni or 'weil' in fase:
                        miglior_tecnica = 'Respirazione 4-7-8 (Weil)'
                    elif '4-6' in condizioni or '4-6' in fase:
                        miglior_tecnica = 'Respirazione 4-6'
                    elif '5-2-5' in condizioni or '5-2-5' in fase:
                        miglior_tecnica = 'Respirazione 5-2-5'
                    elif 'box' in condizioni or 'box' in fase or 'breathing' in condizioni:
                        miglior_tecnica = 'Box Breathing (4-4-4-4)'
                    elif 'coerente' in condizioni or 'coerente' in fase:
                        miglior_tecnica = 'Respirazione Coerente (5.5-5.5)'
                    elif 'nadi' in condizioni or 'nadi' in fase or 'shodhana' in condizioni or 'shodhana' in fase:
                        miglior_tecnica = 'Nadi Shodhana (Alternata)'
                    elif '2-1-2-1' in condizioni or '2-1-2-1' in fase:
                        miglior_tecnica = 'Respirazione 2-1-2-1 (Ritmo Veloce)'
                    elif '6-4' in condizioni or '6-4' in fase:
                        miglior_tecnica = 'Respirazione 6-4'
            
            if miglior_tecnica:
                tecnica_assegnata = miglior_tecnica
        elif rilevazioni_stress_test:
            # Se non c'è basale ma ci sono stress test, usa la prima tecnica trovata
            for rilevazione in rilevazioni_stress_test:
                condizioni = (rilevazione.get('condizioni_rilevazione') or '').lower()
                fase = (rilevazione.get('fase_test') or '').lower()
                if '7-11' in condizioni or '7-11' in fase:
                    tecnica_assegnata = 'Respirazione 7-11'
                    break
                elif '3-6-9' in condizioni or '3-6-9' in fase:
                    tecnica_assegnata = 'Respirazione 3-6-9'
                    break
                elif '4-7-8' in condizioni or '4-7-8' in fase or 'weil' in condizioni or 'weil' in fase:
                    tecnica_assegnata = 'Respirazione 4-7-8 (Weil)'
                    break
                elif '4-6' in condizioni or '4-6' in fase:
                    tecnica_assegnata = 'Respirazione 4-6'
                    break
                elif '5-2-5' in condizioni or '5-2-5' in fase:
                    tecnica_assegnata = 'Respirazione 5-2-5'
                    break
                elif 'box' in condizioni or 'box' in fase or 'breathing' in condizioni:
                    tecnica_assegnata = 'Box Breathing (4-4-4-4)'
                    break
                elif 'coerente' in condizioni or 'coerente' in fase:
                    tecnica_assegnata = 'Respirazione Coerente (5.5-5.5)'
                    break
                elif 'nadi' in condizioni or 'nadi' in fase or 'shodhana' in condizioni or 'shodhana' in fase:
                    tecnica_assegnata = 'Nadi Shodhana (Alternata)'
                    break
                elif '2-1-2-1' in condizioni or '2-1-2-1' in fase:
                    tecnica_assegnata = 'Respirazione 2-1-2-1 (Ritmo Veloce)'
                    break
                elif '6-4' in condizioni or '6-4' in fase:
                    tecnica_assegnata = 'Respirazione 6-4'
                    break
        
        # Crea raccomandazioni specifiche basate sui parametri e riferimenti
        raccomandazioni_specifiche = []
        
        # Analizza ogni parametro e genera raccomandazioni specifiche
        if interp_rmssd and interp_rmssd['categoria'] == 'basso':
            racc_rmssd = []
            if stress_test_eseguito and tecnica_assegnata:
                # Mostra direttamente la tecnica assegnata con dettagli completi
                dettagli_tecnica = self._get_dettagli_tecnica_respiratoria(tecnica_assegnata)
                racc_rmssd.extend([
                    f'🫁 <b>Tecnica Respiratoria Assegnata: {tecnica_assegnata}</b>',
                    f'📋 <b>Come praticarla:</b> {dettagli_tecnica.get("descrizione", "")}',
                    f'⏱️ <b>Durata:</b> {dettagli_tecnica.get("tempo_totale", "")}',
                    f'📊 <b>Risultato test HRV:</b> Incremento RMSSD del {miglior_delta_perc:+.1f}% rispetto al basale (testato durante la prima seduta)',
                    '',
                    '⏰ <b>Protocollo da seguire a casa:</b>',
                    '   • Durata: 5 minuti per sessione',
                    '   • Frequenza: 3 volte al giorno',
                    '   • Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)',
                    '',
                    '📊 Monitoraggio: Valutare miglioramento HRV dopo 2 settimane di pratica regolare'
                ])
            else:
                racc_rmssd.extend([
                    '🔬 STRESS TEST RESPIRATORIO: In prima seduta, eseguire stress test con tecniche 6-4, 4-6, 5-2-5 per identificare la più efficace',
                    '📋 Protocollo Biofeedback Respiratorio: 5 minuti per sessione, 3 volte al giorno',
                    '⏰ Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)'
                ])
            racc_rmssd.extend([
                'Mantieni una routine di sonno regolare (7-9 ore per notte)',
                'Evita stimolanti (caffè, alcol) nelle 4-6 ore prima di dormire'
            ])
            raccomandazioni_specifiche.append({
                'titolo': 'Migliorare la Capacità di Recupero',
                'azione': f"Il tuo RMSSD ({rmssd_val:.1f} ms) è inferiore al riferimento ({valori_riferimento['rmssd']['riferimento']:.1f} ms).",
                'raccomandazioni': racc_rmssd
            })
        
        if interp_lf_hf and interp_lf_hf['categoria'] in ['simpatico', 'simpatico_alto']:
            racc_lf_hf = []
            if stress_test_eseguito and tecnica_assegnata:
                # Mostra direttamente la tecnica assegnata con dettagli completi
                dettagli_tecnica = self._get_dettagli_tecnica_respiratoria(tecnica_assegnata)
                racc_lf_hf.extend([
                    f'🫁 <b>Tecnica Respiratoria Assegnata: {tecnica_assegnata}</b>',
                    f'📋 <b>Come praticarla:</b> {dettagli_tecnica.get("descrizione", "")}',
                    f'⏱️ <b>Durata:</b> {dettagli_tecnica.get("tempo_totale", "")}',
                    f'📊 <b>Risultato test HRV:</b> Incremento RMSSD del {miglior_delta_perc:+.1f}% rispetto al basale (testato durante la prima seduta)',
                    '',
                    '⏰ <b>Protocollo da seguire a casa:</b>',
                    '   • Durata: 5 minuti per sessione',
                    '   • Frequenza: 3 volte al giorno',
                    '   • Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)'
                ])
            else:
                racc_lf_hf.extend([
                    '🔬 STRESS TEST RESPIRATORIO: Testare tecniche 4-6 (sera) o 5-2-5 per stimolare il parasimpatico',
                    '📋 Protocollo Biofeedback Respiratorio: 5 minuti per sessione, 3 volte al giorno (mattina, pomeriggio, sera)',
                    '🫁 Tecnica consigliata: Respirazione 4-6 (4 sec inspiro, 6 sec espiro) - maggiore attivazione parasimpatica'
                ])
            racc_lf_hf.extend([
                'Incorpora pause di recupero durante la giornata (5-10 minuti ogni 2 ore)',
                'Pratica tecniche di grounding o mindfulness',
                'Valuta la gestione del carico di lavoro e delle responsabilità',
                'Considera attività fisica moderata e regolare (camminata, nuoto)'
            ])
            raccomandazioni_specifiche.append({
                'titolo': 'Ridurre lo Stress Autonomico',
                'azione': f"Il tuo rapporto LF/HF ({lf_hf_valore:.2f}) indica predominanza simpatica.",
                'raccomandazioni': racc_lf_hf
            })
        
        if interp_vlf and interp_vlf['categoria'] == 'basso':
            raccomandazioni_specifiche.append({
                'titolo': 'Supportare la Riserva Sistemica',
                'azione': f"La tua riserva sistemica (VLF: {vlf_percentuale:.1f}%) è inferiore all'ottimale ({valori_riferimento['vlf_power_perc']['riferimento']:.1f}%).",
                'raccomandazioni': [
                    "Mantieni un'alimentazione bilanciata e regolare",
                    "Assicura un'adeguata idratazione (2-2.5 litri al giorno)",
                    'Evita diete estreme o digiuni prolungati',
                    'Considera supporto nutrizionale se necessario'
                ]
            })
        
        if interp_stress and interp_stress['categoria'] in ['alto', 'molto_alto']:
            racc_stress = []
            if stress_test_eseguito and tecnica_assegnata:
                # Mostra direttamente la tecnica assegnata con dettagli completi
                dettagli_tecnica = self._get_dettagli_tecnica_respiratoria(tecnica_assegnata)
                racc_stress.extend([
                    f'🫁 <b>Tecnica Respiratoria Assegnata: {tecnica_assegnata}</b>',
                    f'📋 <b>Come praticarla:</b> {dettagli_tecnica.get("descrizione", "")}',
                    f'⏱️ <b>Durata:</b> {dettagli_tecnica.get("tempo_totale", "")}',
                    f'📊 <b>Risultato test HRV:</b> Incremento RMSSD del {miglior_delta_perc:+.1f}% rispetto al basale (testato durante la prima seduta)',
                    '',
                    '⏰ <b>Protocollo da seguire a casa:</b>',
                    '   • Durata: 5 minuti per sessione',
                    '   • Frequenza: 3 volte al giorno',
                    '   • Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)'
                ])
            else:
                racc_stress.extend([
                    '🔬 STRESS TEST RESPIRATORIO: Eseguire stress test per identificare la tecnica respiratoria più efficace',
                    '📋 Protocollo Biofeedback Respiratorio: 5 minuti per sessione, 3 volte al giorno',
                    '🫁 Tecniche consigliate: 4-6 (sera) o 5-2-5 per stimolazione vagale e riduzione stress'
                ])
            racc_stress.extend([
                'Identifica e riduci le fonti di stress cronico',
                'Pratica tecniche di gestione dello stress (respirazione, rilassamento)',
                'Considera supporto professionale se lo stress è persistente',
                'Mantieni confini sani tra lavoro e vita personale'
            ])
            raccomandazioni_specifiche.append({
                'titolo': 'Gestire lo Stress',
                'azione': f"Il tuo indice di stress ({stress_index_val:.1f}) è elevato.",
                'raccomandazioni': racc_stress
            })
        
        # Aggiungi raccomandazioni dalla sintesi
        if raccomandazioni:
            for racc in raccomandazioni:
                raccomandazioni_specifiche.append({
                    'titolo': 'Raccomandazione Clinica',
                    'azione': racc,
                    'raccomandazioni': []
                })
        
        # Se non è stato eseguito stress test, aggiungi suggerimenti automatici basati su HRV
        if not stress_test_eseguito:
            # Recupera ultima rilevazione per calcolare suggerimenti
            ultima_rilevazione = rilevazioni[0] if rilevazioni else None
            if ultima_rilevazione:
                rmssd_val_sugg = ultima_rilevazione.get('rmssd', 0) or 0
                lf_hf_valore_sugg = ultima_rilevazione.get('lf_hf_ratio', 0) or 0
                stress_index_val_sugg = ultima_rilevazione.get('stress_index', 0) or 0
                
                tecniche_suggerite = []
                
                # Logica semplificata per suggerimenti (simile a quella della dashboard)
                if rmssd_val_sugg < 20:
                    tecniche_suggerite.append("Respirazione 7-11 o 3-6-9 (rilassamento profondo)")
                elif rmssd_val_sugg < 30:
                    tecniche_suggerite.append("Respirazione 4-6 o 5-2-5 (attivazione parasimpatica)")
                
                if lf_hf_valore_sugg > 5:
                    tecniche_suggerite.append("Respirazione 4-6 o 7-11 (riduzione predominanza simpatica)")
                elif lf_hf_valore_sugg > 3:
                    tecniche_suggerite.append("Box Breathing o Respirazione Coerente (bilanciamento)")
                
                if stress_index_val_sugg > 200:
                    tecniche_suggerite.append("Respirazione 7-11 o 4-7-8 (rilassamento profondo)")
                elif stress_index_val_sugg > 150:
                    tecniche_suggerite.append("Box Breathing o Respirazione Coerente (gestione stress)")
                
                if tecniche_suggerite:
                    # Aggiungi raccomandazione per stress test all'inizio
                    raccomandazioni_specifiche.insert(0, {
                        'titolo': 'Stress Test Respiratorio Consigliato',
                        'azione': 'I parametri HRV indicano che uno stress test respiratorio potrebbe identificare la tecnica più efficace per migliorare i parametri.',
                        'raccomandazioni': [
                            '🔬 Eseguire stress test con tecniche suggerite: ' + ', '.join(set(tecniche_suggerite[:3])),
                            '📋 Testare 2-3 tecniche per identificare quella con miglior incremento RMSSD',
                            '⏰ Dopo identificazione, assegnare protocollo: 5 minuti per sessione, 3 volte al giorno',
                            '📊 Monitorare miglioramento HRV dopo 2 settimane di pratica regolare'
                        ]
                    })
        
        # Se non ci sono raccomandazioni specifiche, usa quelle generiche
        if not raccomandazioni_specifiche:
            rmssd_medio = sintesi['parametri_medi'].get('rmssd', 0)
            lf_hf_medio = sintesi['parametri_medi'].get('lf_hf_ratio', 0)
            
            if rmssd_medio < 30:
                racc_rmssd_gen = []
                if stress_test_eseguito and tecnica_assegnata:
                    # Mostra direttamente la tecnica assegnata con dettagli completi
                    dettagli_tecnica = self._get_dettagli_tecnica_respiratoria(tecnica_assegnata)
                    racc_rmssd_gen.extend([
                        f'🫁 <b>Tecnica Respiratoria Assegnata: {tecnica_assegnata}</b>',
                        f'📋 <b>Come praticarla:</b> {dettagli_tecnica.get("descrizione", "")}',
                        f'⏱️ <b>Durata:</b> {dettagli_tecnica.get("tempo_totale", "")}',
                        f'📊 <b>Risultato test HRV:</b> Incremento RMSSD del {miglior_delta_perc:+.1f}% rispetto al basale (testato durante la prima seduta)',
                        '',
                        '⏰ <b>Protocollo da seguire a casa:</b>',
                        '   • Durata: 5 minuti per sessione',
                        '   • Frequenza: 3 volte al giorno',
                        '   • Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)'
                    ])
                else:
                    racc_rmssd_gen.extend([
                        '🔬 STRESS TEST RESPIRATORIO: In prima seduta, eseguire stress test con tecniche 6-4, 4-6, 5-2-5',
                        '📋 Protocollo Biofeedback Respiratorio: 5 minuti per sessione, 3 volte al giorno',
                        '🫁 Tecnica consigliata: 5-2-5 (stimolazione vagale) o 4-6 (sera) per migliorare RMSSD'
                    ])
                racc_rmssd_gen.extend([
                    'Pratica tecniche di rilassamento e respirazione',
                    'Mantieni una routine di sonno regolare',
                    'Considera attività di recupero attivo'
                ])
                raccomandazioni_specifiche.append({
                    'titolo': 'Migliorare il Recupero',
                    'azione': 'Il sistema autonomico mostra segni di affaticamento.',
                    'raccomandazioni': racc_rmssd_gen
                })
            if lf_hf_medio > 3.0:
                racc_lf_hf_gen = []
                if stress_test_eseguito and tecnica_assegnata:
                    # Mostra direttamente la tecnica assegnata con dettagli completi
                    dettagli_tecnica = self._get_dettagli_tecnica_respiratoria(tecnica_assegnata)
                    racc_lf_hf_gen.extend([
                        f'🫁 <b>Tecnica Respiratoria Assegnata: {tecnica_assegnata}</b>',
                        f'📋 <b>Come praticarla:</b> {dettagli_tecnica.get("descrizione", "")}',
                        f'⏱️ <b>Durata:</b> {dettagli_tecnica.get("tempo_totale", "")}',
                        f'📊 <b>Risultato test HRV:</b> Incremento RMSSD del {miglior_delta_perc:+.1f}% rispetto al basale (testato durante la prima seduta)',
                        '',
                        '⏰ <b>Protocollo da seguire a casa:</b>',
                        '   • Durata: 5 minuti per sessione',
                        '   • Frequenza: 3 volte al giorno',
                        '   • Timing: Mattina (mezz\'ora prima colazione), Pomeriggio (mezz\'ora prima pranzo), Sera (mezz\'ora prima cena o prima allenamento)'
                    ])
                else:
                    racc_lf_hf_gen.extend([
                        '🔬 STRESS TEST RESPIRATORIO: Testare tecniche 4-6 o 5-2-5 per bilanciare il sistema autonomico',
                        '📋 Protocollo Biofeedback Respiratorio: 5 minuti per sessione, 3 volte al giorno',
                        '🫁 Tecnica consigliata: Respirazione 4-6 (sera) per attivazione parasimpatica'
                    ])
                racc_lf_hf_gen.extend([
                    'Incorpora pause di recupero durante la giornata',
                    'Pratica tecniche di gestione dello stress',
                    'Valuta il carico di lavoro e le responsabilità'
                ])
                raccomandazioni_specifiche.append({
                    'titolo': 'Ridurre lo Stress',
                    'azione': 'Il sistema mostra attivazione simpatica elevata.',
                    'raccomandazioni': racc_lf_hf_gen
                })
            if rmssd_medio > 50 and 0.5 <= lf_hf_medio <= 2.0:
                raccomandazioni_specifiche.append({
                    'titolo': 'Mantenere l\'Equilibrio',
                    'azione': 'Il tuo sistema autonomico è ben bilanciato.',
                    'raccomandazioni': [
                        'Continua con le tue abitudini attuali',
                        'Mantieni uno stile di vita sano e bilanciato',
                        'Monitora regolarmente i tuoi parametri HRV'
                    ]
                })
        
        # Mostra raccomandazioni con formato migliorato
        for idx, racc_spec in enumerate(raccomandazioni_specifiche, 1):
            story.append(Paragraph(f"<b>{idx}. {racc_spec['titolo']}</b>", heading3_style))
            story.append(Spacer(1, 3))  # Spazio ridotto tra titolo e azione
            
            # Stile per l'azione senza box colorato (per evitare sovrapposizioni)
            azione_style = ParagraphStyle(
                'AzioneStyle',
                parent=normal_style,
                fontSize=11,
                spaceBefore=3,
                spaceAfter=6,
                leading=16
            )
            
            story.append(Paragraph(racc_spec['azione'], azione_style))
            
            if racc_spec['raccomandazioni']:
                story.append(Paragraph("<b>Azioni Terapeutiche Correttive Assegnate:</b>", ParagraphStyle('ActionTitle', parent=normal_style, fontSize=10, fontName='Helvetica-Bold')))
                for azione in racc_spec['raccomandazioni']:
                    story.append(Paragraph(f"✓ {azione}", ParagraphStyle('ActionItem', parent=normal_style, fontSize=10, leftIndent=20, spaceAfter=5)))
            
            story.append(Spacer(1, 10))
        
        story.append(Spacer(1, 10))
        
        # Note finali
        story.append(Paragraph("<b>Note Importanti</b>", section_style))
        note_text = """
        Questo esame fornisce informazioni sul funzionamento del tuo sistema nervoso autonomo durante il trattamento. 
        I risultati possono variare in base a diversi fattori come stress, sonno, alimentazione e attività fisica recente.
        <br/><br/>
        È importante considerare questi risultati nel contesto del tuo percorso terapeutico complessivo. 
        Il tuo terapista ti aiuterà a interpretare questi dati e a pianificare le sedute successive.
        """
        story.append(Paragraph(note_text, normal_style))
        story.append(Spacer(1, 10))
        
        # 🆕 SEZIONE: Riferimenti Bibliografici
        story.append(Paragraph("<b>Riferimenti Bibliografici e Metodologia</b>", section_style))
        story.append(Paragraph(
            "I valori di riferimento utilizzati in questo report sono basati su letteratura scientifica peer-reviewed. "
            "I range di normalità sono calcolati in base all'età e al sesso del paziente, come raccomandato dalle linee guida internazionali.",
            normal_style
        ))
        story.append(Spacer(1, 10))
        
        # Lista riferimenti bibliografici
        ref_style = ParagraphStyle(
            'RefStyle',
            parent=normal_style,
            fontSize=10,
            leftIndent=20,
            spaceAfter=8,
            leading=14
        )
        
        riferimenti = [
            "Task Force of the European Society of Cardiology and the North American Society of Pacing and Electrophysiology. Heart rate variability: standards of measurement, physiological interpretation and clinical use. <i>Circulation</i>. 1996;93(5):1043-1065.",
            "Shaffer F, Ginsberg JP. An Overview of Heart Rate Variability Metrics and Norms. <i>Frontiers in Public Health</i>. 2017;5:258. doi:10.3389/fpubh.2017.00258.",
            "Nunan D, Sandercock GR, Brodie DA. A quantitative systematic review of normal values for short-term heart rate variability in healthy adults. <i>Pacing and Clinical Electrophysiology</i>. 2010;33(11):1407-1417. doi:10.1111/j.1540-8159.2010.02841.x.",
            "Malik M, Bigger JT, Camm AJ, et al. Heart rate variability. Standards of measurement, physiological interpretation, and clinical use. <i>European Heart Journal</i>. 1996;17(3):354-381.",
            "Baevsky RM, Chernikova AG. Heart rate variability analysis: physiological foundations and main methods. <i>Cardiometry</i>. 2017;10:66-76. doi:10.12710/cardiometry.2017.10.6676.",
            "Vanderlei LCM, Pastre CM, Hoshi RA, Carvalho TD, Godoy MF. Basic notions of heart rate variability and its clinical applicability. <i>Revista Brasileira de Fisioterapia</i>. 2009;13(2):89-100.",
            "Kim HG, Cheon EJ, Bai DS, Lee YH, Koo BH. Stress and Heart Rate Variability: A Meta-Analysis and Review of the Literature. <i>Psychiatry Investigation</i>. 2018;15(3):235-245. doi:10.30773/pi.2017.08.17."
        ]
        
        story.append(Paragraph("<b>Riferimenti Principali:</b>", ParagraphStyle('RefTitle', parent=normal_style, fontSize=11, fontName='Helvetica-Bold')))
        for ref in riferimenti:
            story.append(Paragraph(ref, ref_style))
        
        story.append(Spacer(1, 15))
        
        # Metodologia
        story.append(Paragraph("<b>Metodologia di Calcolo:</b>", ParagraphStyle('MethodTitle', parent=normal_style, fontSize=11, fontName='Helvetica-Bold')))
        metodologia_text = """
        <b>Parametri Temporali:</b><br/>
        • <b>RMSSD</b> (Root Mean Square of Successive Differences): Misura la variabilità a breve termine, 
        principalmente influenzata dall'attività parasimpatica. Valori di riferimento diminuiscono con l'età 
        e sono generalmente più alti nelle donne.<br/><br/>
        
        • <b>SDNN</b> (Standard Deviation of NN intervals): Misura la variabilità complessiva del sistema autonomico. 
        Riflette sia l'attività simpatica che parasimpatica.<br/><br/>
        
        • <b>pNN50</b>: Percentuale di coppie di intervalli NN consecutivi che differiscono di più di 50ms. 
        Indice di funzione vagale.<br/><br/>
        
        <b>Parametri Spettrali:</b><br/>
        • <b>VLF</b> (Very Low Frequency, 0.003-0.04 Hz): Rappresenta la riserva sistemica e la salute metabolica. 
        Valori ottimali: 30-45% del Total Power.<br/><br/>
        
        • <b>LF</b> (Low Frequency, 0.04-0.15 Hz): Riflette sia attività simpatica che parasimpatica. 
        Valori normali: 20-50% del Total Power.<br/><br/>
        
        • <b>HF</b> (High Frequency, 0.15-0.4 Hz): Principalmente attività parasimpatica/vagale. 
        Valori normali: 15-40% del Total Power.<br/><br/>
        
        • <b>LF/HF Ratio</b>: Rapporto tra attività a bassa e alta frequenza. Indica il bilanciamento simpatovagale. 
        Valori ottimali: 0.8-1.5. Valori >3.0 indicano predominanza simpatica (stress).<br/><br/>
        
        <b>Stress Index:</b><br/>
        • Indice di Baevsky: Valuta il livello di stress del sistema autonomico. 
        Valori <30 = basso stress, 30-50 = normale, >50 = stress elevato, >70 = stress molto elevato.
        """
        story.append(Paragraph(metodologia_text, ref_style))
        story.append(Spacer(1, 15))
        
        # 🆕 SEZIONE: Note Cliniche per l'Interpretazione (aNETomy Clinical Intelligence)
        story.append(Paragraph("<b>Note Cliniche per l'Interpretazione</b>", ParagraphStyle('MethodTitle', parent=normal_style, fontSize=11, fontName='Helvetica-Bold')))
        note_cliniche_text = """
        Le seguenti note integrano i riferimenti scientifici standard (Shaffer & Ginsberg 2017, Nunan et al. 2010) 
        con le logiche di Clinical Intelligence proprie del sistema aNETomy per l'interpretazione dei dati HRV nel 
        contesto del trattamento manuale e della riabilitazione.<br/><br/>
        
        <b>• Priorità Fase Basale:</b> La valutazione dello stato cronico del paziente deve sempre basarsi sulla 
        fase di riposo (basale). I valori misurati durante questa fase riflettono la condizione di base del sistema 
        autonomico, indipendentemente dalle risposte acute al trattamento.<br/><br/>
        
        <b>• Il Paradosso del Rilascio:</b> Un aumento dell'LF/HF (stress) durante manovre di bilanciamento non è 
        necessariamente negativo, ma indica un "Lavoro Interno Elevato" necessario per integrare il trattamento. 
        Questo fenomeno riflette l'attivazione del sistema autonomico durante l'integrazione delle informazioni 
        somatosensoriali del trattamento manuale.<br/><br/>
        
        <b>• Delta di Efficacia:</b> Una riduzione del RMSSD superiore al 50% tra basale e trattamento indica un 
        alto costo adattativo per l'organismo. Questo suggerisce che il sistema sta investendo risorse significative 
        per processare il trattamento, che può essere interpretato come un indicatore di necessità di approccio 
        graduale o di fragilità sistemica.<br/><br/>
        
        <b>• Rischio Infortunio:</b> RMSSD normale associato a VLF < 20% suggerisce un'alta fragilità metabolica 
        nonostante il recupero apparente. Questo pattern indica che, sebbene il sistema mostri capacità di recupero 
        a breve termine (RMSSD), la riserva sistemica a lungo termine (VLF) è compromessa, aumentando il rischio 
        di infortuni o recidive durante attività fisiche o stress aggiuntivi.<br/><br/>
        
        <i>Queste note integrano i riferimenti scientifici standard con le logiche di Clinical Intelligence proprie 
        del sistema aNETomy Clinic AI.</i>
        """
        story.append(Paragraph(note_cliniche_text, ref_style))
        story.append(Spacer(1, 10))
        
        # Genera PDF con header e footer
        doc.build(story, onFirstPage=header_footer, onLaterPages=header_footer)
        buffer.seek(0)
        return buffer.getvalue()
    
    def _get_dettagli_tecnica_respiratoria(self, nome_tecnica):
        """
        Restituisce i dettagli di una tecnica respiratoria per il report
        
        Args:
            nome_tecnica: Nome della tecnica (es. "Respirazione 4-6")
        
        Returns:
            Dizionario con descrizione, tempo_totale, frequenza
        """
        dettagli_tecniche = {
            'Respirazione 6-4': {
                'descrizione': '6 secondi inspirazione, 4 secondi espirazione',
                'tempo_totale': '10 secondi per ciclo (6 cicli al minuto)',
                'frequenza': '6 cicli al minuto'
            },
            'Respirazione 4-6': {
                'descrizione': '4 secondi inspirazione, 6 secondi espirazione',
                'tempo_totale': '10 secondi per ciclo (6 cicli al minuto)',
                'frequenza': '6 cicli al minuto'
            },
            'Respirazione 5-2-5': {
                'descrizione': '5 secondi inspirazione, 2 secondi trattenimento, 5 secondi espirazione',
                'tempo_totale': '12 secondi per ciclo (5 cicli al minuto)',
                'frequenza': '5 cicli al minuto'
            },
            'Respirazione 4-7-8 (Weil)': {
                'descrizione': '4 secondi inspirazione, 7 secondi trattenimento, 8 secondi espirazione',
                'tempo_totale': '19 secondi per ciclo (3.2 cicli al minuto)',
                'frequenza': '3.2 cicli al minuto'
            },
            'Box Breathing (4-4-4-4)': {
                'descrizione': '4 secondi inspirazione, 4 secondi trattenimento, 4 secondi espirazione, 4 secondi pausa',
                'tempo_totale': '16 secondi per ciclo (3.75 cicli al minuto)',
                'frequenza': '3.75 cicli al minuto'
            },
            'Respirazione Coerente (5.5-5.5)': {
                'descrizione': '5.5 secondi inspirazione, 5.5 secondi espirazione',
                'tempo_totale': '11 secondi per ciclo (5.5 cicli al minuto)',
                'frequenza': '5.5 cicli al minuto'
            },
            'Respirazione 7-11': {
                'descrizione': '7 secondi inspirazione, 11 secondi espirazione',
                'tempo_totale': '18 secondi per ciclo (3.3 cicli al minuto)',
                'frequenza': '3.3 cicli al minuto'
            },
            'Respirazione 3-6-9': {
                'descrizione': '3 secondi inspirazione, 6 secondi trattenimento, 9 secondi espirazione',
                'tempo_totale': '18 secondi per ciclo (3.3 cicli al minuto)',
                'frequenza': '3.3 cicli al minuto'
            },
            'Nadi Shodhana (Alternata)': {
                'descrizione': 'Inspirazione narice sinistra, espirazione destra, inspirazione destra, espirazione sinistra (4-4-4-4)',
                'tempo_totale': '16 secondi per ciclo (3.75 cicli al minuto)',
                'frequenza': '3.75 cicli al minuto'
            },
            'Respirazione 2-1-2-1 (Ritmo Veloce)': {
                'descrizione': '2 secondi inspirazione, 1 secondo pausa, 2 secondi espirazione, 1 secondo pausa',
                'tempo_totale': '6 secondi per ciclo (10 cicli al minuto)',
                'frequenza': '10 cicli al minuto'
            }
        }
        
        return dettagli_tecniche.get(nome_tecnica, {
            'descrizione': 'Tecnica respiratoria selezionata in base ai risultati dello stress test HRV',
            'tempo_totale': 'Variabile in base alla tecnica',
            'frequenza': 'Variabile in base alla tecnica'
        })
    
    def _sintetizza_sintomatologia(self, testo_sintomi, ipotesi_diagnostiche=None):
        """
        Sintetizza la sintomatologia in una forma professionale e strutturata
        invece di mostrare il testo grezzo del colloquio
        
        Args:
            testo_sintomi: Testo completo della sintomatologia
            ipotesi_diagnostiche: Lista di ipotesi diagnostiche (opzionale, per contesto)
        
        Returns:
            Stringa con sintesi professionale della sintomatologia
        """
        if not testo_sintomi or not isinstance(testo_sintomi, str):
            return ""
        
        import re
        
        # Estrai sintomi chiave dal testo
        sintomi_estratti = []
        
        # Pattern per identificare sintomi comuni
        pattern_sintomi = {
            'dolore_cervicale': r'(?:dolori?|dolore)\s+(?:cervicali?|collo|nuca)',
            'mal_di_testa': r'(?:mal\s+di\s+testa|cefalea|emicrania)',
            'blocchi': r'(?:blocchi?|blocco)\s+(?:forti?|a|al)\s+(?:collo|trapezi|spalle?)',
            'trapezi': r'(?:trapezi?|trapezio)\s+(?:dolorosi?|tensioni?)',
            'stanchezza': r'(?:stanchezza|fatica|affaticamento|stanca|stanco)',
            'respirazione': r'(?:respirare\s+mal[eo]|difficoltà\s+respirator[ie]|disfunzione\s+diaframmatica)',
            'mandibola': r'(?:mandibola|atm|temporo.?mandibolare|click|clickos)',
            'ginocchio': r'(?:ginocchio|infortunio|intervento\s+chirurgico)',
        }
        
        testo_lower = testo_sintomi.lower()
        
        # Estrai sintomi trovati
        sintomi_trovati = []
        
        if re.search(pattern_sintomi['dolore_cervicale'], testo_lower):
            sintomi_trovati.append("dolori cervicali")
        
        if re.search(pattern_sintomi['mal_di_testa'], testo_lower):
            sintomi_trovati.append("cefalea")
        
        if re.search(pattern_sintomi['blocchi'], testo_lower):
            sintomi_trovati.append("blocchi articolari a collo e trapezi")
        
        if re.search(pattern_sintomi['trapezi'], testo_lower):
            sintomi_trovati.append("tensione muscolare ai trapezi")
        
        if re.search(pattern_sintomi['stanchezza'], testo_lower):
            sintomi_trovati.append("stanchezza/fatica")
        
        if re.search(pattern_sintomi['respirazione'], testo_lower):
            sintomi_trovati.append("difficoltà respiratorie")
        
        if re.search(pattern_sintomi['mandibola'], testo_lower):
            sintomi_trovati.append("disfunzione dell'articolazione temporo-mandibolare")
        
        if re.search(pattern_sintomi['ginocchio'], testo_lower):
            sintomi_trovati.append("pregresso infortunio al ginocchio sinistro (2016)")
        
        # Crea sintesi professionale
        if sintomi_trovati:
            # Capitalizza prima lettera di ogni sintomo
            sintomi_formattati = [s.capitalize() for s in sintomi_trovati[:5]]
            
            if len(sintomi_formattati) == 1:
                sintesi = f"Il paziente riferisce {sintomi_formattati[0]}."
            elif len(sintomi_formattati) == 2:
                sintesi = f"Il paziente riferisce {sintomi_formattati[0]} e {sintomi_formattati[1]}."
            else:
                sintesi = "Il paziente riferisce: " + ", ".join(sintomi_formattati[:-1]) + f" e {sintomi_formattati[-1]}."
            
            if len(sintomi_trovati) > 5:
                sintesi += " Sono presenti anche altri sintomi correlati."
            
            # Aggiungi note su cronicità se presente
            if 'cronico' in testo_lower or 'sempre' in testo_lower or 'borderline' in testo_lower:
                sintesi += " La sintomatologia presenta caratteristiche di cronicità."
            
            # Aggiungi note su miglioramenti se presenti
            if re.search(r'(?:miglioramento|migliora|percepisce\s+un\s+miglioramento)', testo_lower):
                sintesi += " Si osserva miglioramento della sintomatologia dopo il trattamento."
            
            return sintesi
        else:
            # Se non trova pattern specifici, crea una sintesi generica più pulita
            # Rimuovi frasi tipiche del colloquio
            testo_pulito = re.sub(r'(?:il\s+paziente\s+riferisce|riferisce\s+di|ha\s+riferito)', '', testo_lower, flags=re.IGNORECASE)
            testo_pulito = re.sub(r'(?:nonostante\s+non\s+lo\s+riferisca\s+esplicitamente[^.]*\.)', '', testo_pulito, flags=re.IGNORECASE)
            testo_pulito = re.sub(r'(?:il\s+terapista\s+le\s+chiede[^.]*\.)', '', testo_pulito, flags=re.IGNORECASE)
            testo_pulito = re.sub(r'(?:suggerendo\s+una\s+possibile[^.]*\.)', '', testo_pulito, flags=re.IGNORECASE)
            
            # Capitalizza prima lettera
            if testo_pulito.strip():
                testo_pulito = testo_pulito.strip().capitalize()
                # Assicura che finisca con punto
                if not testo_pulito.endswith('.'):
                    testo_pulito += "."
                return testo_pulito
        
        return ""
    
    def _pulisci_testo_colloquio(self, testo):
        """
        Pulisce il testo dalla sintomatologia rimuovendo le frasi tipiche del colloquio clinico
        e trasformando le citazioni dirette del paziente in linguaggio professionale con struttura grammaticale corretta
        """
        if not testo or not isinstance(testo, str):
            return testo
        
        import re
        
        # Dizionario di sostituzioni: termini colloquiali → termini professionali
        sostituzioni_citazioni = {
            r'\bparecchio\s+stanca\b': 'affaticamento significativo',
            r'\bparecchio\s+stanco\b': 'affaticamento significativo',
            r'\bmolto\s+meglio\b': 'miglioramento significativo',
            r'\bstare\s+attenta\b': 'prestare attenzione',
            r'\bstare\s+attento\b': 'prestare attenzione',
            r'\bmalissimo\s+le\s+spalle\b': 'dolore intenso alle spalle',
            r'\bmalissimo\b': 'dolore intenso',
            r'\bmi\s+dà\s+fastidio\b': 'fastidio',
            r'\bdevo\s+sopportare\s+quel\s+dolore\s+così\s+forte\b': 'dolore intenso',
            r'\bdolore\s+così\s+forte\b': 'dolore intenso',
            r'\banestetizzato\b': 'riduzione della sensibilità',
            r'\banestetizzata\b': 'riduzione della sensibilità',
            r'\bpiù\s+gonfia\b': 'sensazione di gonfiore',
            r'\bpiù\s+gonfio\b': 'sensazione di gonfiore',
            r'\bfa\s+i\s+salti\s+mortali\s+per\s+non\s+girarsi\b': 'difficoltà nel cambiare posizione',
            r'\bnon\s+più\s+presente\b': 'assente',
            r'\bnon\s+presente\b': 'assente',
        }
        
        # Funzione per sostituire citazioni
        def sostituisci_citazione(match):
            citazione = match.group(1).strip()
            citazione_lower = citazione.lower()
            # Cerca corrispondenze nel dizionario
            for pattern, sostituto in sostituzioni_citazioni.items():
                if re.search(pattern, citazione_lower, re.IGNORECASE):
                    return sostituto
            # Se non trova corrispondenza, mantieni il contenuto ma senza virgolette
            return citazione
        
        testo_pulito = testo
        
        # Sostituisci citazioni tra virgolette singole PRIMA di rimuovere le frasi
        testo_pulito = re.sub(r'\'([^\']+)\'', sostituisci_citazione, testo_pulito)
        
        # Sostituisci citazioni tra virgolette doppie
        testo_pulito = re.sub(r'"([^"]+)"', sostituisci_citazione, testo_pulito)
        
        # Sostituisci citazioni tra parentesi con virgolette dentro
        def sostituisci_citazione_parentesi(match):
            contenuto = match.group(0)
            # Estrai la citazione tra virgolette se presente
            citazione_match = re.search(r'[\'"]([^\'"]+)[\'"]', contenuto)
            if citazione_match:
                citazione = citazione_match.group(1).strip()
                citazione_lower = citazione.lower()
                for pattern, sostituto in sostituzioni_citazioni.items():
                    if re.search(pattern, citazione_lower, re.IGNORECASE):
                        return f'({sostituto})'
                return f'({citazione})'
            return ''
        
        testo_pulito = re.sub(r'\([^)]*[\'"]([^\'"]+)[\'"][^)]*\)', sostituisci_citazione_parentesi, testo_pulito)
        
        # Applica sostituzioni dirette anche al testo senza virgolette
        for pattern, sostituto in sostituzioni_citazioni.items():
            testo_pulito = re.sub(pattern, sostituto, testo_pulito, flags=re.IGNORECASE)
        
        # Frasi da rimuovere (pattern case-insensitive)
        frasi_da_rimuovere = [
            r'\bil\s+paziente\s+riferisce\s+di\b',
            r'\b(la|il)\s+paziente\s+riferisce\s+di\b',
            r'\bil\s+paziente\s+riferisce\b',
            r'\b(la|il)\s+paziente\s+riferisce\b',
            r'\bil\s+paziente\s+dice\b',
            r'\b(la|il)\s+paziente\s+dice\b',
            r'\bil\s+paziente\s+afferma\b',
            r'\bil\s+paziente\s+riporta\b',
            r'\bil\s+paziente\s+descrive\b',
            r'\bil\s+paziente\s+segnala\b',
            r'\bil\s+paziente\s+indica\b',
            r'\bil\s+paziente\s+menziona\b',
            r'\briferisce\s+di\s+essere\b',
            r'\briferisce\s+di\b',
            r'\briferisce\s+che\b',
            r'\briferisce\s+inoltre\b',
            r'\briferisce\s+di\s+sentirsi\b',
            r'\bdurante\s+il\s+colloquio\b',
            r'\bdurante\s+la\s+seduta\b',
            r'\bnell\'?\s*ambito\s+del\s+colloquio\b',
            r'\bnel\s+corso\s+del\s+colloquio\b',
            r'\bdurante\s+la\s+valutazione\b',
            r'\bsecondo\s+quanto\s+riferito\b',
            r'\bcome\s+riferito\b',
            r'\bcome\s+riportato\b',
            r'\bavverte\s+una\b',
            r'\bavverte\b',
            r'\bassociando\s+il\b',
        ]
        
        # Rimuovi ogni frase trovata
        for pattern in frasi_da_rimuovere:
            testo_pulito = re.sub(pattern, '', testo_pulito, flags=re.IGNORECASE)
        
        # Correzioni grammaticali e strutturali
        # Corregge "Di essere" → "Presenta"
        testo_pulito = re.sub(r'\bDi\s+essere\s+ancora\s+', 'Presenta ancora ', testo_pulito, flags=re.IGNORECASE)
        testo_pulito = re.sub(r'\bdi\s+essere\s+', 'presenta ', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "di sentirsi" → "sensazione di"
        testo_pulito = re.sub(r'\bdi\s+sentirsi\s+', 'sensazione di ', testo_pulito, flags=re.IGNORECASE)
        testo_pulito = re.sub(r'\bDi\s+sentirsi\s+', 'Sensazione di ', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "una sensazione di" seguito da sostantivo senza articolo
        testo_pulito = re.sub(r'\buna\s+sensazione\s+di([a-z])', r'una sensazione di \1', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "dopo il trattamento, una sensazione" → "dopo il trattamento, avverte una sensazione"
        testo_pulito = re.sub(r'\bdopo\s+il\s+trattamento,\s+una\s+sensazione\b', 'dopo il trattamento, avverte una sensazione', testo_pulito, flags=re.IGNORECASE)
        testo_pulito = re.sub(r'\bDopo\s+il\s+trattamento,\s+una\s+sensazione\b', 'Dopo il trattamento, avverte una sensazione', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "in unarea" → "in un'area"
        testo_pulito = re.sub(r'\bin\s+unarea\b', "in un'area", testo_pulito, flags=re.IGNORECASE)
        testo_pulito = re.sub(r'\bin\s+un\'?area\b', "in un'area", testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "dianestetizzatonella" → "di riduzione della sensibilità nella"
        testo_pulito = re.sub(r'\bdianestetizzatonella\b', 'di riduzione della sensibilità nella', testo_pulito, flags=re.IGNORECASE)
        testo_pulito = re.sub(r'\bdi\s+anestetizzatonella\b', 'di riduzione della sensibilità nella', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "durante il trattamento con onde durto" → "durante il trattamento con onde d'urto"
        testo_pulito = re.sub(r'\bonde\s+durto\b', "onde d'urto", testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "gonfiore al consumo" → "gonfiore associato al consumo"
        testo_pulito = re.sub(r'\bgonfiore\s+al\s+consumo\b', 'gonfiore associato al consumo', testo_pulito, flags=re.IGNORECASE)
        
        # Corregge "sensazione di gonfiore, gonfiore" → "sensazione di gonfiore"
        testo_pulito = re.sub(r'\bsensazione\s+di\s+gonfiore,\s+gonfiore\b', 'sensazione di gonfiore', testo_pulito, flags=re.IGNORECASE)
        
        # Rimuovi "riferisce" isolato rimasto
        testo_pulito = re.sub(r'\briferisce\s+', '', testo_pulito, flags=re.IGNORECASE)
        
        # Rimuovi parentesi vuote o con solo spazi
        testo_pulito = re.sub(r'\(\s*\)', '', testo_pulito)
        testo_pulito = re.sub(r'\(\s*,\s*\)', '', testo_pulito)
        
        # Pulisci spazi multipli e punteggiatura doppia
        testo_pulito = re.sub(r'\s+', ' ', testo_pulito)  # Spazi multipli
        testo_pulito = re.sub(r'\s*[.,;:]\s*[.,;:]', '.', testo_pulito)  # Punteggiatura doppia
        testo_pulito = re.sub(r'\s*\.\s*\.', '.', testo_pulito)  # Punti doppi
        
        # Rimuovi virgole e punti isolati rimasti
        testo_pulito = re.sub(r'\s*,\s*,', ',', testo_pulito)
        testo_pulito = re.sub(r'\s*\.\s*\.', '.', testo_pulito)
        
        # Rimuovi punti e virgole all'inizio
        testo_pulito = re.sub(r'^[.,;:\s]+', '', testo_pulito)
        
        # Rimuovi virgole e punti alla fine se seguiti da spazi
        testo_pulito = re.sub(r'[.,;:]\s*$', '.', testo_pulito)
        
        # Capitalizza la prima lettera se necessario
        if testo_pulito and testo_pulito[0].islower():
            testo_pulito = testo_pulito[0].upper() + testo_pulito[1:]
        
        return testo_pulito.strip()
    
    def _traduci_fase_paziente(self, fase):
        """Traduce il nome della fase in linguaggio comprensibile per il paziente"""
        traduzioni = {
            'Basale': 'Fase di Riposo',
            'Pre-Trattamento': 'Prima del Trattamento',
            'Post-Trattamento': 'Dopo il Trattamento',
            'Follow-up': 'Controllo',
            'Stress Test': 'Test di Stress',
            'Recovery': 'Fase di Recupero',
            'riposo': 'Fase di Riposo',
            'attivazione': 'Fase di Attivazione',
            'bilanciamento': 'Fase di Bilanciamento',
            'rilascio': 'Fase di Rilascio'
        }
        
        fase_lower = fase.lower()
        for key, value in traduzioni.items():
            if key.lower() in fase_lower:
                return value
        
        return fase
    
    def _interpreta_fase_paziente(self, fase, rmssd, lf_hf_ratio):
        """Genera un'interpretazione comprensibile per il paziente di una fase specifica"""
        fase_nome = self._traduci_fase_paziente(fase)
        
        interpretazione = f"Durante la <b>{fase_nome}</b>, "
        
        # Interpretazione RMSSD
        if rmssd > 50:
            interpretazione += "il tuo sistema ha mostrato un'ottima capacità di adattamento e recupero. "
        elif rmssd > 30:
            interpretazione += "il tuo sistema ha mostrato una buona capacità di adattamento. "
        else:
            interpretazione += "il tuo sistema ha mostrato una capacità di adattamento ridotta, che potrebbe indicare affaticamento o stress. "
        
        # Interpretazione LF/HF
        if 0.5 <= lf_hf_ratio <= 2.0:
            interpretazione += "Il bilanciamento tra sistema di attivazione e sistema di riposo era ottimale. "
        elif lf_hf_ratio < 0.5:
            interpretazione += "Il sistema di riposo era predominante, indicando uno stato di rilassamento. "
        elif lf_hf_ratio > 3.0:
            interpretazione += "Il sistema di attivazione era elevato, indicando una risposta allo stress o all'attivazione. "
        else:
            interpretazione += "Il sistema mostrava un moderato stato di attivazione. "
        
        return interpretazione
    
    def parse_hrd_file(self, file_content):
        """
        Parsa un file .hrd (Hosand Record Data) e calcola i parametri HRV
        
        Args:
            file_content: Contenuto del file .hrd come stringa o bytes
            
        Returns:
            dict: Dizionario con i parametri HRV calcolati e metadati
        """
        try:
            # Decodifica se necessario
            if isinstance(file_content, bytes):
                content_str = file_content.decode('utf-8')
            else:
                content_str = file_content
            
            # Parse JSON
            data = json.loads(content_str)
            
            # Data di rilevazione (radice o chiavi alternative)
            date_str = (
                data.get('Date') or data.get('date') or data.get('RecordingDate') or
                data.get('SessionDate') or ''
            )
            if isinstance(date_str, (int, float)):
                date_str = str(date_str)
            date_str = (date_str or '').strip()
            
            # Estrai metadati: comment e fase/condizione anche da chiavi alternative e oggetti annidati
            def _str_val(v):
                if v is None:
                    return ''
                if isinstance(v, (str, int, float)):
                    return str(v).strip()
                if isinstance(v, dict):
                    return v.get('Name') or v.get('Value') or v.get('Text') or str(v)
                return str(v)
            
            def _extract_from_obj(obj, key_contains):
                """Cerca in obj (e in sotto-oggetti comuni) un valore per chiavi che contengono key_contains."""
                if not isinstance(obj, dict):
                    return None
                key_contains = [k.lower() for k in key_contains]
                for k, v in obj.items():
                    if not isinstance(k, str) or v is None:
                        continue
                    k_low = k.lower()
                    if any(part in k_low for part in key_contains):
                        s = _str_val(v)
                        if s:
                            return s
                return None
            
            # Comment: radice + oggetti comuni (Metadata, Info, Session, Recording, ecc.)
            comment = (
                data.get('Comment') or data.get('comment') or data.get('Description') or data.get('description') or
                _extract_from_obj(data, ['comment', 'description', 'note', 'notes'])
            )
            if not comment and isinstance(data, dict):
                for nest in ('Metadata', 'Info', 'Session', 'Recording', 'Header', 'metadata', 'info', 'session'):
                    if nest in data and isinstance(data[nest], dict):
                        comment = comment or _extract_from_obj(data[nest], ['comment', 'description', 'condition', 'phase', 'fase'])
                        if comment:
                            break
            comment = _str_val(comment) if comment else ''
            
            # Fase/condizione: radice + stesse varianti e oggetti annidati
            fase_from_file = (
                data.get('Phase') or data.get('Fase') or data.get('Condition') or data.get('condition') or
                data.get('Stage') or data.get('TestPhase') or data.get('ConditionPhase') or
                data.get('PhaseName') or data.get('TestPhaseName')
            )
            if not fase_from_file and isinstance(data, dict):
                fase_from_file = _extract_from_obj(data, ['phase', 'fase', 'condition', 'stage', 'testphase'])
            if not fase_from_file and isinstance(data, dict):
                for key, val in data.items():
                    if val and isinstance(key, str) and isinstance(val, (str, int, float)):
                        k = key.lower()
                        if 'phase' in k or 'fase' in k or 'condition' in k or 'stage' in k:
                            fase_from_file = str(val).strip()
                            break
            if not fase_from_file and isinstance(data, dict):
                for nest in ('Metadata', 'Info', 'Session', 'Recording', 'Header', 'metadata', 'info', 'session'):
                    if nest in data and isinstance(data[nest], dict):
                        fase_from_file = _extract_from_obj(data[nest], ['phase', 'fase', 'condition', 'stage'])
                        if fase_from_file:
                            break
            if isinstance(fase_from_file, dict):
                fase_from_file = fase_from_file.get('Name') or fase_from_file.get('Value') or str(fase_from_file)
            if not fase_from_file and comment:
                # Inferenza da Comment (es. "Riposo", "Attivazione", "Rilascio", "Stress Test 6-4")
                c = comment.lower().strip()
                if any(x in c for x in ['riposo', 'rest', 'basale', 'baseline']):
                    fase_from_file = 'Riposo'
                elif any(x in c for x in ['attivazione', 'activation', 'attivo']):
                    fase_from_file = 'Attivazione'
                elif any(x in c for x in ['rilascio', 'release', 'rilasci']):
                    fase_from_file = 'Rilascio'
                elif any(x in c for x in ['pre-trattamento', 'pre trattamento']):
                    fase_from_file = 'Pre-Trattamento'
                elif any(x in c for x in ['post-trattamento', 'post trattamento']):
                    fase_from_file = 'Post-Trattamento'
                elif any(x in c for x in ['stress test']):
                    # Mantieni il testo completo se contiene pattern tipo 6-4, 4-6, 5-2-5, 4-7-8
                    if any(p in c for p in ['6-4', '4-6', '5-2-5', '4-7-8']):
                        fase_from_file = comment.strip()
                    else:
                        fase_from_file = 'Stress Test'
                elif any(x in c for x in ['recovery', 'recupero', 'follow-up', 'follow up']):
                    fase_from_file = 'Recovery' if 'recovery' in c or 'recupero' in c else 'Follow-up'
            if fase_from_file and isinstance(fase_from_file, str):
                fase_from_file = fase_from_file.strip()
            
            # Estrai dati RR intervals
            hr_data = data.get('HRData', {})
            values = hr_data.get('Values', [])
            
            if not values:
                return {'errore': 'Nessun dato RR trovato nel file'}
            
            # Estrai solo gli intervalli RR (primo elemento di ogni coppia)
            rr_intervals = np.array([v[0] for v in values if len(v) >= 1])  # in millisecondi
            
            # Filtra valori anomali (RR < 300ms o > 2000ms sono probabilmente artefatti)
            rr_intervals = rr_intervals[(rr_intervals >= 300) & (rr_intervals <= 2000)]
            
            if len(rr_intervals) < 10:
                return {'errore': 'Dati RR insufficienti per calcolare HRV (minimo 10 intervalli richiesti)'}
            
            # Calcola parametri temporali
            sdnn = float(np.std(rr_intervals))
            
            # RMSSD: Root Mean Square of Successive Differences
            if len(rr_intervals) > 1:
                differences = np.diff(rr_intervals)
                rmssd = float(np.sqrt(np.mean(differences ** 2)))
            else:
                rmssd = 0.0
            
            # pNN50: Percentuale di coppie di intervalli NN consecutivi che differiscono di più di 50ms
            if len(rr_intervals) > 1:
                differences = np.abs(np.diff(rr_intervals))
                nn50 = np.sum(differences > 50)
                pnn50 = float((nn50 / len(differences)) * 100)
            else:
                pnn50 = 0.0
            
            # Mean HR: Media della frequenza cardiaca
            heart_rates = np.array([v[1] for v in values if len(v) >= 2])  # bpm
            if len(heart_rates) > 0:
                mean_hr = float(np.mean(heart_rates))
            else:
                # Calcola da RR intervals se non disponibile
                mean_hr = float(60000 / np.mean(rr_intervals))  # 60000 ms / minuto
            
            # Calcola parametri spettrali usando FFT
            spectral_params = self._calcola_parametri_spettrali(rr_intervals)
            
            # Stress Index (simplified)
            stress_index = float(np.mean(rr_intervals) / np.std(rr_intervals)) if np.std(rr_intervals) > 0 else 0.0
            
            return {
                'success': True,
                'data_rilevazione': date_str.split()[0] if date_str else datetime.now().strftime('%Y-%m-%d'),
                'comment': comment,
                'fase_from_file': fase_from_file if fase_from_file else None,
                'sdnn': sdnn,
                'rmssd': rmssd,
                'pnn50': pnn50,
                'mean_hr': mean_hr,
                'stress_index': stress_index,
                'vlf_power': spectral_params.get('vlf_power', 0),
                'lf_power': spectral_params.get('lf_power', 0),
                'hf_power': spectral_params.get('hf_power', 0),
                'lf_hf_ratio': spectral_params.get('lf_hf_ratio', 0),
                'lf_nu': spectral_params.get('lf_nu', 0),
                'hf_nu': spectral_params.get('hf_nu', 0),
                'total_power': spectral_params.get('total_power', 0),
                'durata_rilevazione': len(rr_intervals),  # Numero di intervalli
                'n_intervalli': len(rr_intervals)
            }
            
        except json.JSONDecodeError as e:
            return {'errore': f'Errore nel parsing JSON: {str(e)}'}
        except Exception as e:
            return {'errore': f'Errore nel parsing file .hrd: {str(e)}'}
    
    def _calcola_parametri_spettrali(self, rr_intervals):
        """
        Calcola i parametri spettrali HRV usando FFT
        
        Args:
            rr_intervals: Array di intervalli RR in millisecondi
            
        Returns:
            dict: Parametri spettrali (LF, HF, LF/HF ratio, ecc.)
        """
        try:
            # Converti RR intervals in secondi
            rr_seconds = rr_intervals / 1000.0
            
            # Interpola i dati per avere campionamento uniforme (4 Hz)
            sampling_rate = 4.0  # Hz
            duration = np.sum(rr_seconds)
            time_points = np.linspace(0, duration, int(duration * sampling_rate))
            
            # Interpola gli intervalli RR
            cumulative_time = np.cumsum(rr_seconds)
            cumulative_time = np.insert(cumulative_time, 0, 0)
            interpolated_rr = np.interp(time_points, cumulative_time[:-1], rr_intervals)
            
            # Rimuovi trend (detrend)
            interpolated_rr = signal.detrend(interpolated_rr)
            
            # Applica FFT
            fft_values = fft(interpolated_rr)
            fft_freq = fftfreq(len(interpolated_rr), 1/sampling_rate)
            
            # Calcola power spectral density
            power = np.abs(fft_values) ** 2
            
            # Filtra solo frequenze positive
            positive_freq_idx = fft_freq > 0
            positive_freq = fft_freq[positive_freq_idx]
            positive_power = power[positive_freq_idx]
            
            # Bande di frequenza HRV
            # VLF: 0.0033 - 0.04 Hz (ritmi metabolici e ormonali profondi)
            # LF: 0.04 - 0.15 Hz
            # HF: 0.15 - 0.4 Hz
            vlf_idx = (positive_freq >= 0.0033) & (positive_freq < 0.04)
            lf_idx = (positive_freq >= 0.04) & (positive_freq <= 0.15)
            hf_idx = (positive_freq >= 0.15) & (positive_freq <= 0.4)
            
            vlf_power = float(np.sum(positive_power[vlf_idx])) if np.any(vlf_idx) else 0.0
            lf_power = float(np.sum(positive_power[lf_idx])) if np.any(lf_idx) else 0.0
            hf_power = float(np.sum(positive_power[hf_idx])) if np.any(hf_idx) else 0.0
            # Total power include ora anche la banda VLF (range 0.0033 - 0.4 Hz)
            total_power = float(np.sum(positive_power[(positive_freq >= 0.0033) & (positive_freq <= 0.4)]))
            
            # Valori normalizzati
            lf_nu = (lf_power / (lf_power + hf_power) * 100) if (lf_power + hf_power) > 0 else 0.0
            hf_nu = (hf_power / (lf_power + hf_power) * 100) if (lf_power + hf_power) > 0 else 0.0
            
            # LF/HF ratio
            lf_hf_ratio = (lf_power / hf_power) if hf_power > 0 else 0.0
            
            return {
                'vlf_power': vlf_power,
                'lf_power': lf_power,
                'hf_power': hf_power,
                'lf_hf_ratio': lf_hf_ratio,
                'lf_nu': lf_nu,
                'hf_nu': hf_nu,
                'total_power': total_power
            }
            
        except Exception as e:
            # In caso di errore, ritorna valori zero
            return {
                'vlf_power': 0.0,
                'lf_power': 0.0,
                'hf_power': 0.0,
                'lf_hf_ratio': 0.0,
                'lf_nu': 0.0,
                'hf_nu': 0.0,
                'total_power': 0.0
            }
    
    def calcola_valori_riferimento_hrv(self, eta=None, sesso='M', tipo_analisi='resting'):
        """
        Calcola valori di riferimento HRV basati su letteratura scientifica
        
        Riferimenti basati su:
        - Shaffer & Ginsberg (2017) - Standards for HRV analysis
        - Nunan et al. (2010) - Age and gender effects
        - Task Force of the European Society of Cardiology (1996)
        
        Args:
            eta: Età del paziente (anni)
            sesso: 'M' o 'F'
            tipo_analisi: 'resting', 'stress', 'recovery'
        
        Returns:
            dict: Valori di riferimento per ogni parametro HRV
        """
        if eta is None:
            eta = 40  # Default
        
        # Valori di riferimento basati su letteratura
        # RMSSD: diminuisce con l'età, più alto nelle donne
        if sesso == 'F':
            rmssd_normale = max(20, 55 - (eta - 20) * 0.5)
            rmssd_ottimale = max(30, 70 - (eta - 20) * 0.6)
            rmssd_basso = max(15, 35 - (eta - 20) * 0.4)
        else:
            rmssd_normale = max(20, 50 - (eta - 20) * 0.5)
            rmssd_ottimale = max(30, 65 - (eta - 20) * 0.6)
            rmssd_basso = max(15, 30 - (eta - 20) * 0.4)
        
        # SDNN: variabilità totale, diminuisce con l'età
        if sesso == 'F':
            sdnn_normale = max(30, 65 - (eta - 20) * 0.6)
            sdnn_ottimale = max(50, 100 - (eta - 20) * 0.8)
            sdnn_basso = max(20, 40 - (eta - 20) * 0.5)
        else:
            sdnn_normale = max(30, 60 - (eta - 20) * 0.6)
            sdnn_ottimale = max(50, 95 - (eta - 20) * 0.8)
            sdnn_basso = max(20, 35 - (eta - 20) * 0.5)
        
        # pNN50: percentuale differenze >50ms
        pnn50_normale = max(5, 15 - (eta - 20) * 0.2)
        pnn50_ottimale = max(10, 25 - (eta - 20) * 0.3)
        pnn50_basso = max(2, 8 - (eta - 20) * 0.15)
        
        # LF/HF Ratio: equilibrio simpatovagale
        # Normale: 0.5-2.0, ottimale: 0.8-1.5
        lf_hf_normale_min = 0.5
        lf_hf_normale_max = 2.0
        lf_hf_ottimale_min = 0.8
        lf_hf_ottimale_max = 1.5
        
        # VLF Power: percentuale del total power
        # Normale: 20-50%, ottimale: 30-45%
        vlf_perc_normale_min = 20
        vlf_perc_normale_max = 50
        vlf_perc_ottimale_min = 30
        vlf_perc_ottimale_max = 45
        
        # Total Power: dipende dall'età
        total_power_normale = max(500, 2000 - (eta - 20) * 30)
        total_power_ottimale = max(800, 3000 - (eta - 20) * 40)
        total_power_basso = max(300, 1000 - (eta - 20) * 20)
        
        # Stress Index: inverso (più basso = migliore)
        stress_index_normale_max = 50
        stress_index_ottimale_max = 30
        stress_index_alto = 70
        
        return {
            'rmssd': {
                'ottimale': {'min': rmssd_ottimale, 'max': float('inf'), 'label': 'Ottimale', 'colore': 'verde'},
                'normale': {'min': rmssd_normale, 'max': rmssd_ottimale, 'label': 'Normale', 'colore': 'giallo'},
                'basso': {'min': 0, 'max': rmssd_normale, 'label': 'Basso', 'colore': 'rosso'},
                'riferimento': rmssd_normale,
                'interpretazione': {
                    'ottimale': 'Eccellente capacità di recupero e adattamento autonomico',
                    'normale': 'Capacità di recupero adeguata',
                    'basso': 'Ridotta capacità di recupero, possibile affaticamento o stress cronico'
                }
            },
            'sdnn': {
                'ottimale': {'min': sdnn_ottimale, 'max': float('inf'), 'label': 'Ottimale', 'colore': 'verde'},
                'normale': {'min': sdnn_normale, 'max': sdnn_ottimale, 'label': 'Normale', 'colore': 'giallo'},
                'basso': {'min': 0, 'max': sdnn_normale, 'label': 'Basso', 'colore': 'rosso'},
                'riferimento': sdnn_normale,
                'interpretazione': {
                    'ottimale': 'Variabilità complessiva eccellente, sistema autonomico molto reattivo',
                    'normale': 'Variabilità complessiva adeguata',
                    'basso': 'Variabilità ridotta, possibile rigidità del sistema autonomico'
                }
            },
            'pnn50': {
                'ottimale': {'min': pnn50_ottimale, 'max': 100, 'label': 'Ottimale', 'colore': 'verde'},
                'normale': {'min': pnn50_normale, 'max': pnn50_ottimale, 'label': 'Normale', 'colore': 'giallo'},
                'basso': {'min': 0, 'max': pnn50_normale, 'label': 'Basso', 'colore': 'rosso'},
                'riferimento': pnn50_normale,
                'interpretazione': {
                    'ottimale': 'Alta variabilità a breve termine, buona funzione vagale',
                    'normale': 'Variabilità a breve termine adeguata',
                    'basso': 'Bassa variabilità a breve termine, possibile disfunzione vagale'
                }
            },
            'lf_hf_ratio': {
                'ottimale': {'min': lf_hf_ottimale_min, 'max': lf_hf_ottimale_max, 'label': 'Equilibrio', 'colore': 'verde'},
                'normale': {'min': lf_hf_normale_min, 'max': lf_hf_normale_max, 'label': 'Normale', 'colore': 'giallo'},
                'simpatico': {'min': 2.0, 'max': 5.0, 'label': 'Simpatico', 'colore': 'arancione'},
                'simpatico_alto': {'min': 5.0, 'max': float('inf'), 'label': 'Simpatico Alto', 'colore': 'rosso'},
                'parasimpatico': {'min': 0, 'max': lf_hf_normale_min, 'label': 'Parasimpatico', 'colore': 'blu'},
                'riferimento': 1.0,
                'interpretazione': {
                    'ottimale': 'Equilibrio simpatovagale ottimale',
                    'normale': 'Bilanciamento autonomico adeguato',
                    'simpatico': 'Predominanza simpatica, possibile stress moderato',
                    'simpatico_alto': 'Forte predominanza simpatica, stress elevato',
                    'parasimpatico': 'Predominanza parasimpatica, stato di riposo/recupero'
                }
            },
            'vlf_power_perc': {
                'ottimale': {'min': vlf_perc_ottimale_min, 'max': vlf_perc_ottimale_max, 'label': 'Ottimale', 'colore': 'verde'},
                'normale': {'min': vlf_perc_normale_min, 'max': vlf_perc_normale_max, 'label': 'Normale', 'colore': 'giallo'},
                'basso': {'min': 0, 'max': vlf_perc_normale_min, 'label': 'Basso', 'colore': 'arancione'},
                'alto': {'min': vlf_perc_normale_max, 'max': 100, 'label': 'Alto', 'colore': 'arancione'},
                'riferimento': 35,  # Percentuale media ottimale
                'interpretazione': {
                    'ottimale': 'Riserva sistemica e salute metabolica ottimali',
                    'normale': 'Riserva sistemica adeguata',
                    'basso': 'Riserva sistemica ridotta, possibile affaticamento metabolico',
                    'alto': 'Possibile disfunzione metabolica o stress cronico'
                }
            },
            'total_power': {
                'ottimale': {'min': total_power_ottimale, 'max': float('inf'), 'label': 'Ottimale', 'colore': 'verde'},
                'normale': {'min': total_power_normale, 'max': total_power_ottimale, 'label': 'Normale', 'colore': 'giallo'},
                'basso': {'min': 0, 'max': total_power_normale, 'label': 'Basso', 'colore': 'rosso'},
                'riferimento': total_power_normale,
                'interpretazione': {
                    'ottimale': 'Potenza totale eccellente, sistema molto reattivo',
                    'normale': 'Potenza totale adeguata',
                    'basso': 'Potenza totale ridotta, possibile rigidità del sistema'
                }
            },
            'stress_index': {
                'ottimale': {'min': 0, 'max': stress_index_ottimale_max, 'label': 'Basso Stress', 'colore': 'verde'},
                'normale': {'min': stress_index_ottimale_max, 'max': stress_index_normale_max, 'label': 'Stress Normale', 'colore': 'giallo'},
                'alto': {'min': stress_index_normale_max, 'max': stress_index_alto, 'label': 'Stress Alto', 'colore': 'arancione'},
                'molto_alto': {'min': stress_index_alto, 'max': 100, 'label': 'Stress Molto Alto', 'colore': 'rosso'},
                'riferimento': stress_index_normale_max,
                'interpretazione': {
                    'ottimale': 'Stress molto basso, sistema in equilibrio',
                    'normale': 'Stress entro range fisiologico',
                    'alto': 'Stress elevato, sistema in allerta',
                    'molto_alto': 'Stress molto elevato, possibile esaurimento'
                }
            }
        }
    
    def interpreta_valore_rispetto_riferimento(self, parametro, valore, valori_riferimento, eta=None, sesso='M'):
        """
        Interpreta un valore HRV rispetto ai valori di riferimento
        
        Args:
            parametro: Nome del parametro ('rmssd', 'sdnn', 'lf_hf_ratio', etc.)
            valore: Valore da interpretare
            valori_riferimento: Dizionario con valori di riferimento (da calcola_valori_riferimento_hrv)
            eta: Età del paziente
            sesso: Sesso del paziente
        
        Returns:
            dict: Interpretazione con categoria, colore, messaggio clinico
        """
        if parametro not in valori_riferimento:
            return None
        
        ref = valori_riferimento[parametro]
        interpretazione = {
            'valore': valore,
            'riferimento': ref.get('riferimento', 0),
            'categoria': None,
            'colore': None,
            'label': None,
            'messaggio_clinico': None,
            'severita': None
        }
        
        # Determina categoria in base al parametro
        if parametro == 'lf_hf_ratio':
            if ref['ottimale']['min'] <= valore <= ref['ottimale']['max']:
                interpretazione.update({
                    'categoria': 'ottimale',
                    'colore': 'verde',
                    'label': ref['ottimale']['label'],
                    'severita': 'bassa'
                })
            elif ref['normale']['min'] <= valore <= ref['normale']['max']:
                interpretazione.update({
                    'categoria': 'normale',
                    'colore': 'giallo',
                    'label': ref['normale']['label'],
                    'severita': 'bassa'
                })
            elif valore > ref['simpatico_alto']['min']:
                interpretazione.update({
                    'categoria': 'simpatico_alto',
                    'colore': 'rosso',
                    'label': ref['simpatico_alto']['label'],
                    'severita': 'alta'
                })
            elif valore > ref['simpatico']['min']:
                interpretazione.update({
                    'categoria': 'simpatico',
                    'colore': 'arancione',
                    'label': ref['simpatico']['label'],
                    'severita': 'media'
                })
            else:
                interpretazione.update({
                    'categoria': 'parasimpatico',
                    'colore': 'blu',
                    'label': ref['parasimpatico']['label'],
                    'severita': 'bassa'
                })
        elif parametro == 'vlf_power_perc':
            if ref['ottimale']['min'] <= valore <= ref['ottimale']['max']:
                interpretazione.update({
                    'categoria': 'ottimale',
                    'colore': 'verde',
                    'label': ref['ottimale']['label'],
                    'severita': 'bassa'
                })
            elif ref['normale']['min'] <= valore <= ref['normale']['max']:
                interpretazione.update({
                    'categoria': 'normale',
                    'colore': 'giallo',
                    'label': ref['normale']['label'],
                    'severita': 'bassa'
                })
            elif valore < ref['basso']['max']:
                interpretazione.update({
                    'categoria': 'basso',
                    'colore': 'arancione',
                    'label': ref['basso']['label'],
                    'severita': 'media'
                })
            else:
                interpretazione.update({
                    'categoria': 'alto',
                    'colore': 'arancione',
                    'label': ref['alto']['label'],
                    'severita': 'media'
                })
        elif parametro == 'stress_index':
            if valore <= ref['ottimale']['max']:
                interpretazione.update({
                    'categoria': 'ottimale',
                    'colore': 'verde',
                    'label': ref['ottimale']['label'],
                    'severita': 'bassa'
                })
            elif valore <= ref['normale']['max']:
                interpretazione.update({
                    'categoria': 'normale',
                    'colore': 'giallo',
                    'label': ref['normale']['label'],
                    'severita': 'bassa'
                })
            elif valore <= ref['alto']['max']:
                interpretazione.update({
                    'categoria': 'alto',
                    'colore': 'arancione',
                    'label': ref['alto']['label'],
                    'severita': 'media'
                })
            else:
                interpretazione.update({
                    'categoria': 'molto_alto',
                    'colore': 'rosso',
                    'label': ref['molto_alto']['label'],
                    'severita': 'alta'
                })
        else:
            # Per RMSSD, SDNN, pNN50, total_power (più alto = migliore)
            if valore >= ref['ottimale']['min']:
                interpretazione.update({
                    'categoria': 'ottimale',
                    'colore': 'verde',
                    'label': ref['ottimale']['label'],
                    'severita': 'bassa'
                })
            elif valore >= ref['normale']['min']:
                interpretazione.update({
                    'categoria': 'normale',
                    'colore': 'giallo',
                    'label': ref['normale']['label'],
                    'severita': 'bassa'
                })
            else:
                interpretazione.update({
                    'categoria': 'basso',
                    'colore': 'rosso',
                    'label': ref['basso']['label'],
                    'severita': 'media'
                })
        
        # Aggiungi messaggio clinico
        if 'interpretazione' in ref and interpretazione['categoria'] in ref['interpretazione']:
            interpretazione['messaggio_clinico'] = ref['interpretazione'][interpretazione['categoria']]
        
        return interpretazione
    
    def analizza_correlazione_clinica_hrv(self, rilevazione, condizioni_cliniche=None):
        """
        Analizza la correlazione tra parametri HRV e condizioni cliniche
        
        Args:
            rilevazione: Dizionario con parametri HRV
            condizioni_cliniche: Dizionario con condizioni cliniche del paziente
                Es: {'dolore': 5, 'stress': 'alto', 'fatica': 'moderata', 'sonno': 'scarso'}
        
        Returns:
            list: Lista di correlazioni rilevate
        """
        correlazioni = []
        
        rmssd = rilevazione.get('rmssd', 0) or 0
        lf_hf = rilevazione.get('lf_hf_ratio', 0) or 0
        stress_index = rilevazione.get('stress_index', 0) or 0
        vlf_power = rilevazione.get('vlf_power', 0) or 0
        total_power = rilevazione.get('total_power', 0) or 0
        vlf_perc = (vlf_power / total_power * 100) if total_power > 0 else 0
        
        if condizioni_cliniche:
            # Correlazione con dolore
            if 'dolore' in condizioni_cliniche:
                dolore = condizioni_cliniche['dolore']
                if isinstance(dolore, (int, float)) and dolore >= 5:
                    if rmssd < 30:
                        correlazioni.append({
                            'tipo': 'dolore_hrv',
                            'severita': 'alta',
                            'titolo': 'Dolore elevato e HRV ridotta',
                            'messaggio': f'Dolore elevato ({dolore}/10) associato a RMSSD basso ({rmssd:.1f} ms). '
                                       f'Indica possibile disfunzione autonomica correlata al dolore cronico.',
                            'raccomandazione': 'Valutare interventi per gestione del dolore e recupero autonomico'
                        })
                    if lf_hf > 3.0:
                        correlazioni.append({
                            'tipo': 'dolore_stress',
                            'severita': 'media',
                            'titolo': 'Dolore e stress autonomico',
                            'messaggio': f'Dolore elevato associato a predominanza simpatica (LF/HF: {lf_hf:.2f}). '
                                       f'Indica risposta di stress al dolore.',
                            'raccomandazione': 'Considerare tecniche di rilassamento e gestione dello stress'
                        })
            
            # Correlazione con fatica
            if 'fatica' in condizioni_cliniche:
                fatica = condizioni_cliniche['fatica']
                if isinstance(fatica, str) and 'alta' in fatica.lower() or (isinstance(fatica, (int, float)) and fatica >= 6):
                    if rmssd < 25:
                        correlazioni.append({
                            'tipo': 'fatica_hrv',
                            'severita': 'alta',
                            'titolo': 'Fatica elevata e recupero ridotto',
                            'messaggio': f'Fatica elevata associata a RMSSD molto basso ({rmssd:.1f} ms). '
                                       f'Indica possibile esaurimento del sistema di recupero.',
                            'raccomandazione': 'Prioritizzare recupero e gestione della fatica'
                        })
                    if vlf_perc < 20:
                        correlazioni.append({
                            'tipo': 'fatica_metabolica',
                            'severita': 'media',
                            'titolo': 'Fatica e riserva metabolica ridotta',
                            'messaggio': f'Fatica elevata associata a VLF basso ({vlf_perc:.1f}%). '
                                       f'Indica possibile affaticamento metabolico.',
                            'raccomandazione': 'Valutare supporto metabolico e recupero'
                        })
            
            # Correlazione con sonno
            if 'sonno' in condizioni_cliniche:
                sonno = condizioni_cliniche['sonno']
                if isinstance(sonno, str) and any(term in sonno.lower() for term in ['scarso', 'povero', 'disturbato']):
                    if rmssd < 30:
                        correlazioni.append({
                            'tipo': 'sonno_hrv',
                            'severita': 'media',
                            'titolo': 'Sonno disturbato e recupero ridotto',
                            'messaggio': f'Sonno di scarsa qualità associato a RMSSD basso ({rmssd:.1f} ms). '
                                       f'Il sonno disturbato può compromettere il recupero autonomico.',
                            'raccomandazione': 'Valutare igiene del sonno e possibili interventi'
                        })
            
            # Correlazione con stress percepito
            if 'stress' in condizioni_cliniche:
                stress = condizioni_cliniche['stress']
                if isinstance(stress, str) and 'alto' in stress.lower() or (isinstance(stress, (int, float)) and stress >= 7):
                    if lf_hf > 3.0:
                        correlazioni.append({
                            'tipo': 'stress_autonomico',
                            'severita': 'alta',
                            'titolo': 'Stress percepito e stress autonomico',
                            'messaggio': f'Stress percepito elevato confermato da predominanza simpatica (LF/HF: {lf_hf:.2f}). '
                                       f'Indica attivazione cronica del sistema di stress.',
                            'raccomandazione': 'Prioritizzare gestione dello stress e tecniche di rilassamento'
                        })
        
        return correlazioni