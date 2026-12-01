import json
import re
from datetime import datetime

class EvolutiveAnalysis:
    """Sistema di analisi evolutiva per pazienti"""
    
    def __init__(self, db_manager):
        self.db = db_manager
    
    def _scrub_nomi_propri(self, testo):
        """
        Rimuove pattern che sembrano nomi propri per garantire anonimizzazione.
        Pattern riconosciuti:
        - "Paziente X", "Sig. Nome", "Sig.ra Nome", "Dott. Nome"
        - Nomi propri con iniziale maiuscola seguiti da cognome con iniziale maiuscola
        - Pattern comuni come "Mario Rossi", "Paziente Mario", etc.
        """
        if not testo:
            return testo
        
        # Pattern per titoli e nomi comuni
        pattern_titoli = [
            r'\b(Sig\.|Sig\.ra|Sig\.ssa|Dott\.|Dott\.ssa|Dr\.|Dr\.ssa|Prof\.|Prof\.ssa)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b',
            r'\bPaziente\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b',
            r'\b[A-Z][a-z]+\s+[A-Z][a-z]+\b',  # Nome Cognome (pattern base)
        ]
        
        testo_scrubbed = testo
        for pattern in pattern_titoli:
            testo_scrubbed = re.sub(pattern, '[Nome Rimosso]', testo_scrubbed, flags=re.IGNORECASE)
        
        # Rimuovi anche pattern come "il paziente X", "paziente X" dove X è una singola lettera maiuscola
        testo_scrubbed = re.sub(r'\b(paziente|sig\.|sig\.ra|dott\.)\s+[A-Z]\b', r'\1 [Nome Rimosso]', testo_scrubbed, flags=re.IGNORECASE)
        
        return testo_scrubbed
    
    def genera_storia_clinica_paziente(self, paziente_id):
        """Genera una sintesi della storia clinica del paziente per l'analisi evolutiva"""
        from models.colloqui import ColloquioModel
        from models.analisi import AnalisiModel
        
        colloqui_model = ColloquioModel(self.db)
        analisi_model = AnalisiModel(self.db)
        
        # Recupera tutti i colloqui e analisi precedenti
        colloqui = colloqui_model.get_colloqui_paziente(paziente_id)
        analisi_list = analisi_model.get_analisi_paziente(paziente_id)
        
        if len(colloqui) <= 1:
            return {
                'primo_colloquio': True,
                'sintesi_evolutiva': "PRIMO COLLOQUIO - Nessuna storia precedente disponibile",
                'colloqui_precedenti': []
            }
        
        # Prendi gli ultimi 5 colloqui per l'analisi evolutiva (escludendo l'ultimo che è quello corrente)
        colloqui_precedenti = colloqui[1:6]  # Esclude il più recente (quello corrente)
        analisi_precedenti = analisi_list[1:6] if len(analisi_list) > 1 else []
        
        sintesi_evolutiva = f"""
STORIA CLINICA - PAZIENTE {paziente_id}
Colloqui precedenti analizzati: {len(colloqui_precedenti)}

CRONOLOGIA EVOLUTIVA:
"""
        
        for i, (colloquio, analisi) in enumerate(zip(colloqui_precedenti, analisi_precedenti)):
            data_colloquio = colloquio['data_colloquio'].split()[0] if colloquio['data_colloquio'] else 'Data sconosciuta'
            sintesi_evolutiva += f"""
--- COLLOQUIO {i+1} ({data_colloquio}) ---
Tipo: {colloquio.get('tipo_colloquio', 'N/D')}
Sintomi principali: {colloquio.get('testo_colloquio', '')[:200]}...
"""
            
            if analisi and analisi.get('analisi_soap'):
                soap = analisi['analisi_soap']
                assessment = soap.get('assessment', {})
                vah = assessment.get('vah') or assessment.get('vas_medio', 'N/D')  # PHS (solo salute generale)
                priorita = assessment.get('priorita_clinica', 'N/D')
                codici = analisi.get('codici_icd') or soap.get('classificazione_icd') or []
                if isinstance(codici, str):
                    try:
                        codici = json.loads(codici)
                    except (TypeError, ValueError):
                        codici = []
                vas_condizioni = [c.get('vas_condizione') for c in codici if isinstance(c, dict) and c.get('vas_condizione') is not None]
                vas_medio_dolore = f"{sum(vas_condizioni)/len(vas_condizioni):.1f}" if vas_condizioni else "N/D"
                sintesi_evolutiva += f"PHS (Salute): {vah}/10 | VAS condizione (media): {vas_medio_dolore}/10 | Priorità: {priorita}\n"
            
            if analisi and analisi.get('codici_icd'):
                codici_principali = [c.get('condizione', '') for c in analisi['codici_icd'][:3]]
                sintesi_evolutiva += f"Diagnosi principali: {', '.join(codici_principali)}\n"
        
        # CONFRONTO ESPLICITO PHS E VAS CONDIZIONE TRA COLLOQUI (modello a tre concetti)
        # PHS = assessment.vah (salute generale, 10=ottima) → miglioramento se SALE
        # VAS condizione = media da codici_icd[].vas_condizione (intensità/gravità condizione; se dolore = VAS dolore) → miglioramento se SCENDE
        if analisi_precedenti:
            vah_trend = []  # PHS (Perceived Health Score) - deve SALIRE con miglioramento
            vas_dolore_trend = []  # VAS condizione (media codici) - deve SCENDERE con miglioramento
            
            for analisi in analisi_precedenti:
                assessment = analisi.get('analisi_soap', {}).get('assessment', {})
                vah = assessment.get('vah') or assessment.get('vas_medio')  # PHS (solo salute generale)
                if vah is not None:
                    vah_trend.append(vah)
                
                # VAS condizione: media da codici_icd[].vas_condizione (assessment.vas_medio = questa media, non PHS)
                codici = analisi.get('codici_icd') or analisi.get('analisi_soap', {}).get('classificazione_icd') or []
                if isinstance(codici, str):
                    try:
                        codici = json.loads(codici)
                    except (TypeError, ValueError):
                        codici = []
                vas_condizioni = [c.get('vas_condizione') for c in codici if isinstance(c, dict) and c.get('vas_condizione') is not None]
                if vas_condizioni:
                    vas_dolore_trend.append(sum(vas_condizioni) / len(vas_condizioni))
            
            # Trend PHS (salute generale) - deve SALIRE con miglioramento
            if len(vah_trend) > 1:
                if vah_trend[-1] > vah_trend[0]:
                    trend_vah = "MIGLIORAMENTO"
                elif vah_trend[-1] < vah_trend[0]:
                    trend_vah = "PEGGIORAMENTO"
                else:
                    trend_vah = "STABILITÀ"
                
                sintesi_evolutiva += f"\n📈 TREND PHS (Salute Generale): {trend_vah} ({vah_trend[0]} → {vah_trend[-1]}/10)"
                sintesi_evolutiva += f"\n   ⚠️ PHS deve SALIRE con miglioramento (10 = salute ottima)"
            
            # Trend VAS condizione (media codici ICD) - deve SCENDERE con miglioramento; se condizione = dolore → VAS dolore
            if len(vas_dolore_trend) > 1:
                if vas_dolore_trend[-1] < vas_dolore_trend[0]:
                    trend_vas = "MIGLIORAMENTO"
                elif vas_dolore_trend[-1] > vas_dolore_trend[0]:
                    trend_vas = "PEGGIORAMENTO"
                else:
                    trend_vas = "STABILITÀ"
                
                sintesi_evolutiva += f"\n📉 TREND VAS condizione (media): {trend_vas} ({vas_dolore_trend[0]:.1f} → {vas_dolore_trend[-1]:.1f}/10)"
                sintesi_evolutiva += f"\n   ⚠️ VAS condizione deve SCENDERE con miglioramento (0 = minima; se dolore = VAS dolore)"
            elif vah_trend and len(vah_trend) > 1:
                sintesi_evolutiva += f"\n📉 TREND VAS condizione: N/D (nessun vas_condizione nei codici ICD per il confronto)"
        
        return {
            'primo_colloquio': False,
            'sintesi_evolutiva': sintesi_evolutiva,
            'colloqui_precedenti': colloqui_precedenti,
            'analisi_precedenti': analisi_precedenti
        }
    
    def salva_analisi_evolutiva(self, paziente_id, analisi_evolutiva):
        """Salva l'analisi evolutiva nel database"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Crea tabella per analisi evolutive se non esiste
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS analisi_evolutive (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        paziente_id TEXT NOT NULL,
                        data_analisi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        dati_evolutivi TEXT NOT NULL,
                        tipo_analisi TEXT DEFAULT 'evolutiva_colloquio',
                        FOREIGN KEY (paziente_id) REFERENCES pazienti (id)
                    )
                ''')
                
                # Inserisci l'analisi evolutiva
                cursor.execute('''
                    INSERT INTO analisi_evolutive (paziente_id, dati_evolutivi)
                    VALUES (?, ?)
                ''', (paziente_id, json.dumps(analisi_evolutiva)))
                
                conn.commit()
            
            return True
            
        except Exception as e:
            return False
    
    def carica_apprendimenti_rilevanti(self, testo_colloquio, tipo_contenuto="analisi_soap", limit=10, soglia_similarita=0.70):
        """
        Carica apprendimenti rilevanti dal database per migliorare l'analisi.
        Versione migliorata con ricerca semantica più intelligente e calcolo similarità.
        Filtra solo apprendimenti con stato_approvazione = 'Approved'.
        Per contenuti clinici, dà priorità ai sottoruoli 'Consulente Scientifico' e 'Consulente Clinico'.
        
        Args:
            testo_colloquio: Testo del colloquio da analizzare
            tipo_contenuto: Tipo di contenuto ('analisi_soap', 'codici_icd', etc.)
            limit: Numero massimo di apprendimenti da restituire
            soglia_similarita: Soglia minima di similarità (0.0-1.0), default 0.70
                              Apprendimenti con similarità < soglia vengono scartati
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Estrai parole chiave significative (filtra stop words comuni)
                stop_words = {'il', 'la', 'lo', 'gli', 'le', 'di', 'a', 'da', 'in', 'con', 'su', 'per', 'tra', 'fra', 
                             'un', 'una', 'uno', 'e', 'o', 'ma', 'se', 'che', 'come', 'quando', 'dove', 'perché'}
                parole_chiave = [p.lower().strip('.,!?;:()[]') for p in testo_colloquio.split() 
                                if len(p) > 3 and p.lower() not in stop_words][:15]
                
                apprendimenti = []
                apprendimenti_visti = set()  # Per evitare duplicati
                
                # Determina se il tipo_contenuto è clinico
                tipi_clinici = ['analisi_soap', 'disfunzioni']
                is_clinico = tipo_contenuto in tipi_clinici
                
                # Cerca apprendimenti per tipo contenuto e parole chiave
                for parola in parole_chiave:
                    # Query base: solo apprendimenti approvati (include contenuto_originale_non_scrubbed se disponibile)
                    query_base = '''
                        SELECT contenuto, correzione, utilizzi_positivi, utilizzi_negativi, contesto, sottoruolo_validatore,
                               COALESCE(contenuto_originale_non_scrubbed, contenuto) as contenuto_originale
                        FROM _apprendimento_ai 
                        WHERE tipo_contenuto = ? 
                        AND (contenuto LIKE ? OR correzione LIKE ?)
                        AND stato_approvazione = 'Approved'
                        AND utilizzi_positivi > utilizzi_negativi
                    '''
                    
                    # Se è contenuto clinico, ordina per priorità sottoruoli clinici
                    if is_clinico:
                        query_base += '''
                        ORDER BY 
                            CASE 
                                WHEN sottoruolo_validatore IN ('Consulente Scientifico', 'Consulente Clinico') THEN 1
                                ELSE 2
                            END,
                            utilizzi_positivi DESC, utilizzi_negativi ASC
                        '''
                    else:
                        query_base += '''
                        ORDER BY utilizzi_positivi DESC, utilizzi_negativi ASC
                        '''
                    
                    query_base += ' LIMIT 3'
                    
                    cursor.execute(query_base, (tipo_contenuto, f'%{parola}%', f'%{parola}%'))
                    
                    risultati = cursor.fetchall()
                    for contenuto, correzione, positivi, negativi, contesto, sottoruolo_validatore, contenuto_originale in risultati:
                        # Evita duplicati
                        key = f"{contenuto[:50]}_{correzione[:50]}"
                        if key not in apprendimenti_visti:
                            apprendimenti_visti.add(key)
                            # ✅ Il contenuto nel DB è già scrubbed (stato Approved)
                            # Non serve applicare scrubbing qui perché è già stato applicato all'approvazione
                            correzione_finale = correzione if correzione else ""
                            
                            # Formatta apprendimento con contesto se disponibile
                            apprendimento = correzione_finale
                            if contesto:
                                apprendimento = f"[Contesto: {contesto}] {correzione_finale}"
                            if sottoruolo_validatore:
                                apprendimento = f"[Validato da: {sottoruolo_validatore}] {apprendimento}"
                            
                            # Calcola priorità per ordinamento finale
                            priorita = 0
                            if is_clinico and sottoruolo_validatore in ['Consulente Scientifico', 'Consulente Clinico']:
                                priorita = 1
                            
                            apprendimenti.append({
                                'correzione': apprendimento,
                                'contenuto': contenuto,
                                'contenuto_originale': contenuto_originale,
                                'utilizzi_positivi': positivi,
                                'utilizzi_negativi': negativi,
                                'score': positivi - negativi,
                                'priorita': priorita
                            })
                
                # ✅ NUOVO: Calcola similarità per ogni apprendimento trovato
                from difflib import SequenceMatcher
                apprendimenti_con_similarita = []
                testo_colloquio_lower = testo_colloquio.lower()
                
                for app in apprendimenti:
                    # Calcola similarità tra colloquio e contenuto originale dell'apprendimento
                    # Usa il contenuto originale (non la correzione) per calcolare similarità
                    contenuto_originale = app.get('contenuto_originale') or app.get('contenuto', '')
                    if contenuto_originale:
                        contenuto_lower = contenuto_originale.lower()
                        similarita = SequenceMatcher(None, testo_colloquio_lower, contenuto_lower).ratio()
                        app['similarita'] = similarita
                        
                        # Filtra per soglia similarità
                        if similarita >= soglia_similarita:
                            apprendimenti_con_similarita.append(app)
                        else:
                            # Log apprendimenti scartati per debug (solo se similarità > 0.5 per evitare spam)
                            if similarita > 0.5:
                                print(f"⚠️ Apprendimento scartato: similarità {similarita:.2f} < soglia {soglia_similarita}")
                
                # Ordina per priorità (se clinico), poi per similarità, poi per score
                apprendimenti_con_similarita.sort(
                    key=lambda x: (x['priorita'], x.get('similarita', 0), x['score']), 
                    reverse=True
                )
                
                # Restituisci solo le correzioni (per compatibilità con codice esistente)
                return [a['correzione'] for a in apprendimenti_con_similarita[:limit]]
                
        except Exception as e:
            print(f"⚠️ Errore nel caricamento apprendimenti: {e}")
            return []
    
    def _log_azione_apprendimento(self, apprendimento_id, azione, motivo=None, dettagli=None):
        """
        Registra azione su apprendimento nell'audit log.
        
        Args:
            apprendimento_id: ID dell'apprendimento
            azione: Tipo di azione ('created', 'approved', 'rejected', 'modified', 'deleted')
            motivo: Motivo dell'azione (opzionale)
            dettagli: Dettagli aggiuntivi in formato dict (opzionale)
        """
        try:
            import json
            import streamlit as st
            
            user_id = st.session_state.user.get('user_id') if st.session_state.get('user') else None
            user_role = st.session_state.user.get('ruolo') if st.session_state.get('user') else None
            
            # Recupera sottoruolo se supervisore
            sottoruolo = None
            if user_role == 'supervisore' and user_id:
                try:
                    with self.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute('SELECT tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                        result = cursor.fetchone()
                        if result:
                            sottoruolo = result[0] or result[1]
                except:
                    pass
            
            dettagli_json = json.dumps(dettagli) if dettagli else None
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO audit_log_apprendimenti 
                    (apprendimento_id, azione, utente_id, sottoruolo, motivo, dettagli)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (apprendimento_id, azione, user_id, sottoruolo, motivo, dettagli_json))
                conn.commit()
        except Exception as e:
            print(f"⚠️ Errore nel logging azione apprendimento: {e}")
    
    def rileva_conflitti(self, apprendimenti):
        """
        Rileva apprendimenti in conflitto per stesso contesto.
        
        Args:
            apprendimenti: Lista di apprendimenti da verificare
            
        Returns:
            Lista di tuple (app1, app2) con apprendimenti in conflitto
        """
        from difflib import SequenceMatcher
        conflitti = []
        
        for i, app1 in enumerate(apprendimenti):
            for app2 in apprendimenti[i+1:]:
                if self._sono_in_conflitto(app1, app2):
                    conflitti.append((app1, app2))
        
        return conflitti
    
    def _sono_in_conflitto(self, app1, app2):
        """
        Verifica se due apprendimenti sono in conflitto.
        
        Due apprendimenti sono in conflitto se:
        - Hanno stesso contesto (o contesti simili)
        - Hanno contenuto originale simile (>80% similarità)
        - Hanno correzioni diverse (<50% similarità)
        """
        from difflib import SequenceMatcher
        
        # Stesso contesto o contesti simili
        contesto1 = (app1.get('contesto') or '').lower()
        contesto2 = (app2.get('contesto') or '').lower()
        if contesto1 and contesto2 and contesto1 != contesto2:
            similarita_contesto = SequenceMatcher(None, contesto1, contesto2).ratio()
            if similarita_contesto < 0.7:  # Contesti troppo diversi
                return False
        
        # Contenuto originale simile
        contenuto1 = (app1.get('contenuto_originale') or app1.get('contenuto', '')).lower()
        contenuto2 = (app2.get('contenuto_originale') or app2.get('contenuto', '')).lower()
        
        if not contenuto1 or not contenuto2:
            return False
        
        similarita_contenuto = SequenceMatcher(None, contenuto1, contenuto2).ratio()
        if similarita_contenuto < 0.8:  # Contenuti troppo diversi
            return False
        
        # Correzioni diverse
        correzione1 = (app1.get('correzione') or '').lower()
        correzione2 = (app2.get('correzione') or '').lower()
        
        if not correzione1 or not correzione2:
            return False
        
        similarita_correzioni = SequenceMatcher(None, correzione1, correzione2).ratio()
        if similarita_correzioni > 0.5:  # Correzioni troppo simili
            return False
        
        # Conflitto rilevato
        return True
    
    def risolvi_conflitto(self, app1, app2):
        """
        Risolve un conflitto tra due apprendimenti usando criteri di priorità.
        
        Criteri (in ordine):
        1. Sottoruolo validatore (Consulente Clinico > Consulente Scientifico > altri)
        2. Score più alto (utilizzi_positivi - utilizzi_negativi)
        3. Data approvazione più recente
        
        Returns:
            ID dell'apprendimento che prevale
        """
        # Priorità sottoruoli
        priorita_ruoli = {
            'Consulente Clinico': 3,
            'Consulente Scientifico': 2,
            'Consulente Marketing': 1,
            'Consulente Tecnico': 1
        }
        
        ruolo1 = app1.get('sottoruolo_validatore', '')
        ruolo2 = app2.get('sottoruolo_validatore', '')
        priorita1 = priorita_ruoli.get(ruolo1, 0)
        priorita2 = priorita_ruoli.get(ruolo2, 0)
        
        if priorita1 > priorita2:
            return app1.get('id')
        elif priorita2 > priorita1:
            return app2.get('id')
        
        # Se stessa priorità, usa score
        score1 = app1.get('score', 0)
        score2 = app2.get('score', 0)
        
        if score1 > score2:
            return app1.get('id')
        elif score2 > score1:
            return app2.get('id')
        
        # Se stesso score, usa data ultimo utilizzo (più recente = migliore)
        data1 = app1.get('data_ultimo_utilizzo')
        data2 = app2.get('data_ultimo_utilizzo')
        
        if data1 and data2:
            if data1 > data2:
                return app1.get('id')
            elif data2 > data1:
                return app2.get('id')
        
        # Default: primo apprendimento
        return app1.get('id')
    
    def apprendi_da_feedback(self, testo_originale, correzione, tipo_contenuto="analisi_soap", user_id=None, contesto=None):
        """
        Memorizza correzioni per migliorare le future analisi AI.
        Versione migliorata con tracking utente, contesto, scrubbing e sistema di approvazione.
        ✅ PRIVACY A VALLE: Lo scrubbing viene applicato SOLO quando si approva (stato Approved).
        Durante la revisione, il testo originale viene salvato senza scrubbing per permettere una revisione efficace.
        ✅ IMPORTANTE: TUTTI gli apprendimenti vengono salvati come 'Pending', indipendentemente dal ruolo.
        L'approvazione avviene SOLO quando un supervisore/admin li approva esplicitamente nella pagina "Gestione Apprendimenti".
        La validazione SOAP/ICD nella dashboard NON approva automaticamente gli apprendimenti.
        """
        try:
            # ✅ NON applicare scrubbing qui - verrà applicato solo quando si approva
            # Salva il testo originale senza scrubbing per permettere revisione efficace
            testo_originale_non_scrubbed = testo_originale
            correzione_non_scrubbed = correzione
            
            # ✅ Scrubbing applicato SOLO se admin (approvazione immediata)
            # Per altri utenti, lo scrubbing verrà applicato quando si approva
            testo_originale_scrubbed = None
            correzione_scrubbed = None
            
            # Recupera ruolo, tipo_supervisore e sottoruolo dell'utente
            user_role = None
            tipo_supervisore = None
            sottoruolo = None
            if user_id:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT ruolo, tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        user_role = result[0]
                        tipo_supervisore = result[1]
                        sottoruolo = result[2]
            
            # ✅ IMPORTANTE: Tutti gli apprendimenti vengono salvati come 'Pending'
            # L'approvazione avviene SOLO quando un supervisore/admin li approva esplicitamente
            # nella pagina "Gestione Apprendimenti". La validazione SOAP/ICD nella dashboard
            # NON approva automaticamente gli apprendimenti.
            stato_approvazione = 'Pending'
            id_validatore = None
            sottoruolo_validatore = None
            
            # Aggiungi tipo_supervisore al contesto se presente
            nuovo_contesto = contesto or ""
            if tipo_supervisore:
                if nuovo_contesto:
                    nuovo_contesto += f" | Tipo Supervisore: {tipo_supervisore}"
                else:
                    nuovo_contesto = f"Tipo Supervisore: {tipo_supervisore}"
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Verifica se esiste colonna contenuto_originale_non_scrubbed
                cursor.execute("PRAGMA table_info(_apprendimento_ai)")
                columns = [col[1] for col in cursor.fetchall()]
                has_originale_non_scrubbed = 'contenuto_originale_non_scrubbed' in columns
                
                # Cerca apprendimento esistente simile
                # ✅ Usa testo originale (non scrubbed) per la ricerca, più affidabile
                testo_ricerca = testo_originale_non_scrubbed[:100] if testo_originale_non_scrubbed else (testo_originale_scrubbed[:100] if testo_originale_scrubbed else "")
                if testo_ricerca:
                    cursor.execute('''
                        SELECT id, utilizzi_positivi, utilizzi_negativi 
                        FROM _apprendimento_ai 
                        WHERE tipo_contenuto = ? AND (contenuto LIKE ? OR contenuto_originale_non_scrubbed LIKE ?)
                        ORDER BY utilizzi_positivi DESC
                        LIMIT 1
                    ''', (tipo_contenuto, f"%{testo_ricerca}%", f"%{testo_ricerca}%"))
                    risultato = cursor.fetchone()
                else:
                    # Se non c'è testo da cercare, non cercare apprendimenti esistenti
                    risultato = None
                
                if risultato:
                    apprendimento_id, positivi, negativi = risultato
                    # Aggiorna apprendimento esistente
                    if has_originale_non_scrubbed:
                        # ✅ Salva sempre contenuto_originale_non_scrubbed per revisione
                        # Se è Approved, usa testo_scrubbed per contenuto, altrimenti usa testo originale
                        contenuto_finale = testo_originale_scrubbed[:500] if stato_approvazione == 'Approved' else testo_originale_non_scrubbed[:500]
                        correzione_finale = correzione_scrubbed if stato_approvazione == 'Approved' else correzione_non_scrubbed
                        
                        cursor.execute('''
                            UPDATE _apprendimento_ai 
                            SET utilizzi_positivi = ?, 
                                contenuto = ?,
                                correzione = ?,
                                contenuto_originale_non_scrubbed = COALESCE(contenuto_originale_non_scrubbed, ?),
                                data_ultimo_utilizzo = CURRENT_TIMESTAMP,
                                contesto = COALESCE(?, contesto),
                                stato_approvazione = ?,
                                id_validatore = COALESCE(?, id_validatore),
                                sottoruolo_validatore = COALESCE(?, sottoruolo_validatore)
                            WHERE id = ?
                        ''', (positivi + 1, contenuto_finale, correzione_finale, testo_originale_non_scrubbed[:500], nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore, apprendimento_id))
                    else:
                        # Fallback se colonna non esiste
                        contenuto_finale = testo_originale_scrubbed[:500] if stato_approvazione == 'Approved' else testo_originale_non_scrubbed[:500]
                        correzione_finale = correzione_scrubbed if stato_approvazione == 'Approved' else correzione_non_scrubbed
                        
                        cursor.execute('''
                            UPDATE _apprendimento_ai 
                            SET utilizzi_positivi = ?, 
                                contenuto = ?,
                                correzione = ?,
                                data_ultimo_utilizzo = CURRENT_TIMESTAMP,
                                contesto = COALESCE(?, contesto),
                                stato_approvazione = ?,
                                id_validatore = COALESCE(?, id_validatore),
                                sottoruolo_validatore = COALESCE(?, sottoruolo_validatore)
                            WHERE id = ?
                        ''', (positivi + 1, contenuto_finale, correzione_finale, nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore, apprendimento_id))
                else:
                    # Crea nuovo apprendimento
                    if has_originale_non_scrubbed:
                        # ✅ Salva sempre contenuto_originale_non_scrubbed per revisione
                        # Se è Approved, usa testo_scrubbed per contenuto, altrimenti usa testo originale
                        contenuto_finale = testo_originale_scrubbed[:500] if stato_approvazione == 'Approved' else testo_originale_non_scrubbed[:500]
                        correzione_finale = correzione_scrubbed if stato_approvazione == 'Approved' else correzione_non_scrubbed
                        
                        cursor.execute('''
                            INSERT INTO _apprendimento_ai 
                            (tipo_contenuto, contenuto, correzione, contenuto_originale_non_scrubbed, utilizzi_positivi, user_id, contesto, stato_approvazione, id_validatore, sottoruolo_validatore)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (tipo_contenuto, contenuto_finale, correzione_finale, testo_originale_non_scrubbed[:500], 1, user_id, nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore))
                        nuovo_apprendimento_id = cursor.lastrowid
                    else:
                        # Fallback se colonna non esiste
                        contenuto_finale = testo_originale_scrubbed[:500] if stato_approvazione == 'Approved' else testo_originale_non_scrubbed[:500]
                        correzione_finale = correzione_scrubbed if stato_approvazione == 'Approved' else correzione_non_scrubbed
                        
                        cursor.execute('''
                            INSERT INTO _apprendimento_ai 
                            (tipo_contenuto, contenuto, correzione, utilizzi_positivi, user_id, contesto, stato_approvazione, id_validatore, sottoruolo_validatore)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (tipo_contenuto, contenuto_finale, correzione_finale, 1, user_id, nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore))
                        nuovo_apprendimento_id = cursor.lastrowid
                
                conn.commit()
                
                # ✅ NUOVO: Log audit per creazione apprendimento
                if 'nuovo_apprendimento_id' in locals():
                    self._log_azione_apprendimento(
                        nuovo_apprendimento_id,
                        'created',
                        motivo=f"Apprendimento creato da feedback (tipo: {tipo_contenuto})",
                        dettagli={'contesto': nuovo_contesto, 'stato_iniziale': stato_approvazione}
                    )
                
                return True
        except Exception as e:
            print(f"⚠️ Errore nel salvataggio feedback: {e}")
            return False
    
    def registra_feedback_negativo(self, testo_originale, motivo, tipo_contenuto="analisi_soap", user_id=None):
        """
        Registra un feedback negativo per migliorare il sistema.
        Applica scrubbing e sistema di approvazione come apprendi_da_feedback.
        Se user_id è un supervisore, registra automaticamente il sottoruolo nel contesto.
        """
        try:
            # Applica scrubbing per rimuovere nomi propri
            testo_originale_scrubbed = self._scrub_nomi_propri(testo_originale)
            motivo_scrubbed = self._scrub_nomi_propri(motivo)
            
            # Recupera ruolo, tipo_supervisore e sottoruolo dell'utente
            user_role = None
            tipo_supervisore = None
            sottoruolo = None
            if user_id:
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT ruolo, tipo_supervisore, sottoruolo FROM utenti WHERE id = ?', (user_id,))
                    result = cursor.fetchone()
                    if result:
                        user_role = result[0]
                        tipo_supervisore = result[1]
                        sottoruolo = result[2]
            
            # ✅ IMPORTANTE: Tutti gli apprendimenti vengono salvati come 'Pending'
            # L'approvazione avviene SOLO quando un supervisore/admin li approva esplicitamente
            # nella pagina "Gestione Apprendimenti". La validazione SOAP/ICD nella dashboard
            # NON approva automaticamente gli apprendimenti.
            stato_approvazione = 'Pending'
            id_validatore = None
            sottoruolo_validatore = None
            
            # Aggiungi tipo_supervisore al contesto se presente
            nuovo_contesto = f"DA EVITARE: {motivo_scrubbed}"
            if tipo_supervisore:
                nuovo_contesto += f" | Tipo Supervisore: {tipo_supervisore}"
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT id, utilizzi_negativi 
                    FROM _apprendimento_ai 
                    WHERE tipo_contenuto = ? AND contenuto LIKE ?
                    LIMIT 1
                ''', (tipo_contenuto, f"%{testo_originale_scrubbed[:100]}%"))
                
                risultato = cursor.fetchone()
                
                if risultato:
                    apprendimento_id, negativi = risultato
                    cursor.execute('''
                        UPDATE _apprendimento_ai 
                        SET utilizzi_negativi = ?, 
                            contesto = COALESCE(?, contesto),
                            stato_approvazione = ?,
                            id_validatore = COALESCE(?, id_validatore),
                            sottoruolo_validatore = COALESCE(?, sottoruolo_validatore)
                        WHERE id = ?
                    ''', (negativi + 1, nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore, apprendimento_id))
                else:
                    # Crea nuovo record con feedback negativo
                    cursor.execute('''
                        INSERT INTO _apprendimento_ai 
                        (tipo_contenuto, contenuto, correzione, utilizzi_negativi, user_id, contesto, stato_approvazione, id_validatore, sottoruolo_validatore)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (tipo_contenuto, testo_originale_scrubbed[:500], f"DA EVITARE: {motivo_scrubbed}", 1, user_id, nuovo_contesto, stato_approvazione, id_validatore, sottoruolo_validatore))
                    nuovo_apprendimento_id = cursor.lastrowid
                
                conn.commit()
                
                # ✅ NUOVO: Log audit per creazione apprendimento feedback negativo
                if 'nuovo_apprendimento_id' in locals():
                    self._log_azione_apprendimento(
                        nuovo_apprendimento_id,
                        'created',
                        motivo=f"Apprendimento creato da feedback negativo (tipo: {tipo_contenuto})",
                        dettagli={'contesto': nuovo_contesto, 'stato_iniziale': stato_approvazione, 'tipo': 'feedback_negativo'}
                    )
                
                return True
        except Exception as e:
            print(f"⚠️ Errore nel salvataggio feedback negativo: {e}")
            return False
    
    def registra_utilizzo(self, tipo_evento, dati_evento=None, user_id=None):
        """
        Registra un evento di utilizzo per migliorare il sistema
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                dati_json = json.dumps(dati_evento) if dati_evento else None
                
                cursor.execute('''
                    INSERT INTO _metriche_utilizzo (tipo_evento, dati_evento, user_id)
                    VALUES (?, ?, ?)
                ''', (tipo_evento, dati_json, user_id))
                
                conn.commit()
        except Exception:
            pass