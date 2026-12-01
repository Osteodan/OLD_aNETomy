from datetime import datetime, timedelta
from core.logger import get_logger
from core.validators import InputValidator
from core.input_sanitizer import InputSanitizer
from core.error_handler import OperationResult

class FollowupModel:
    def __init__(self, db_manager):
        self.db = db_manager
        self.logger = get_logger('anetomy.followup')
    
    def aggiungi_followup(self, paziente_id, tipo_followup, descrizione, data_scadenza, priorita='media', note=''):
        """Aggiunge un nuovo follow-up per il paziente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                INSERT INTO followup_pazienti 
                (paziente_id, tipo_followup, descrizione, data_scadenza, priorita, note)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (paziente_id, tipo_followup, descrizione, data_scadenza, priorita, note))
            
            conn.commit()
    
    def aggiungi_controllo_periodico(self, paziente_id, tipo_controllo, frequenza_giorni, note=''):
        """Aggiunge un controllo periodico per il paziente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            oggi = datetime.now().date()
            prossimo_controllo = oggi + timedelta(days=frequenza_giorni)
            
            cursor.execute('''
                INSERT INTO controlli_pazienti 
                (paziente_id, tipo_controllo, frequenza_giorni, ultimo_controllo, prossimo_controllo, note)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (paziente_id, tipo_controllo, frequenza_giorni, oggi, prossimo_controllo, note))
            
            conn.commit()
    
    def registra_metrica_monitoraggio(self, paziente_id, tipo_metrica, valore, unita_misura, note='', data_rilevazione=None, operatore_id=None):
        """
        Registra una metrica di monitoraggio per il paziente.
        
        ✅ AGGIORNATO: Validazione completa input con controllo:
        - Coerenza tipo_metrica vs unita_misura
        - Range clinici appropriati
        - Sanitizzazione input
        
        ✅ AGGIORNATO (Priorità 1.3): Restituisce OperationResult con errori/warning separati
        """
        result = OperationResult()
        
        try:
            # ✅ VALIDAZIONE INPUT COMPLETA
            errori_validazione = InputValidator.validate_metrica_monitoraggio(
                tipo_metrica=tipo_metrica,
                valore=valore,
                unita_misura=unita_misura,
                paziente_id=paziente_id
            )
            
            if errori_validazione:
                # Separa errori bloccanti da warning
                errori_bloccanti = [e.replace("❌ ", "").replace("⚠️ ", "") for e in errori_validazione if e.startswith("❌")]
                warning = [e.replace("⚠️ ", "").strip() for e in errori_validazione if e.startswith("⚠️")]
                
                # Aggiungi errori bloccanti al risultato
                for errore in errori_bloccanti:
                    result.add_error(errore)
                
                # Aggiungi warning al risultato (non bloccanti)
                for warn in warning:
                    result.add_warning(warn)
                
                # Se ci sono errori bloccanti, logga e solleva eccezione
                if result.has_errors():
                    # ✅ LOG STRUTTURATO: Validazione fallita
                    self.logger.log_warning(
                        message=f"Validazione metrica fallita: {', '.join(errori_bloccanti)}",
                        action='registra_metrica',
                        user_id=operatore_id,
                        paziente_id=paziente_id,
                        details={
                            'tipo_metrica': tipo_metrica,
                            'valore': valore,
                            'unita_misura': unita_misura,
                            'errori': errori_bloccanti
                        }
                    )
                    # Restituisci risultato con errori (non sollevare eccezione, lascia gestire alla UI)
                    return result
                
                # Se ci sono solo warning, aggiungili al risultato e procedi
                if result.has_warnings():
                    # ✅ LOG STRUTTURATO: Warning validazione
                    self.logger.log_warning(
                        message=f"Warning validazione metrica: {', '.join(warning)}",
                        action='registra_metrica',
                        user_id=operatore_id,
                        paziente_id=paziente_id,
                        details={
                            'tipo_metrica': tipo_metrica,
                            'valore': valore,
                            'unita_misura': unita_misura,
                            'warning': warning
                        }
                    )
            
            # ✅ SANITIZZAZIONE INPUT
            tipo_metrica_clean = InputSanitizer.sanitize_metrica_name(tipo_metrica)
            unita_misura_clean = InputSanitizer.sanitize_unita_misura(unita_misura)
            valore_clean = InputSanitizer.sanitize_number(valore, min_value=0)
            note_clean = InputSanitizer.sanitize_text(note, max_length=500) if note else ''
            
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Se data_rilevazione non è specificata, usa oggi
                if data_rilevazione is None:
                    data_rilevazione = datetime.now().date()
                elif isinstance(data_rilevazione, str):
                    # Se è una stringa, convertila in date
                    from datetime import datetime as dt
                    data_rilevazione = dt.strptime(data_rilevazione, '%Y-%m-%d').date()
                
                cursor.execute('''
                    INSERT INTO metriche_monitoraggio 
                    (paziente_id, data_rilevazione, tipo_metrica, valore, unita_misura, note)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (paziente_id, data_rilevazione, tipo_metrica_clean, valore_clean, unita_misura_clean, note_clean))
                
                conn.commit()
                
                # ✅ LOG STRUTTURATO: Metrica registrata
                self.logger.log_action(
                    message=f"Metrica registrata: {tipo_metrica_clean} = {valore_clean} {unita_misura_clean}",
                    action='registra_metrica',
                    user_id=operatore_id,
                    paziente_id=paziente_id,
                    details={
                        'tipo_metrica': tipo_metrica_clean,
                        'valore': valore_clean,
                        'unita_misura': unita_misura_clean,
                        'data_rilevazione': str(data_rilevazione),
                        'warnings': result.warnings if result.has_warnings() else None
                    }
                )
                
                # Aggiungi dettagli al risultato
                result.add_detail('metrica_id', cursor.lastrowid)
                result.add_detail('tipo_metrica', tipo_metrica_clean)
                result.add_detail('valore', valore_clean)
                result.add_detail('unita_misura', unita_misura_clean)
                
                return result
                
        except Exception as e:
            # ✅ LOG STRUTTURATO: Errore registrazione metrica (database/altro)
            self.logger.log_error(
                error=e,
                action='registra_metrica',
                user_id=operatore_id,
                paziente_id=paziente_id,
                context={
                    'tipo_metrica': tipo_metrica,
                    'valore': valore,
                    'unita_misura': unita_misura,
                    'tipo_errore': 'database'
                }
            )
            result.add_error(f"Errore durante il salvataggio: {str(e)}")
            return result
    
    def get_followup_paziente(self, paziente_id):
        """Ottiene tutti i follow-up del paziente - VERSIONE CORRETTA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # ✅ CORREZIONE: query esplicita con solo colonne esistenti
            cursor.execute('''
                SELECT id, paziente_id, tipo_followup, data_followup, note, 
                       completato, operatore_id, data_creazione
                FROM followup_pazienti 
                WHERE paziente_id = ? 
                ORDER BY data_followup ASC
            ''', (paziente_id,))
            
            followups = cursor.fetchall()
            
            # Converti in dizionari per compatibilità
            columns = ['id', 'paziente_id', 'tipo_followup', 'data_followup', 
                      'note', 'completato', 'operatore_id', 'data_creazione']
            
            return [dict(zip(columns, row)) for row in followups]

    def get_followup_by_paziente(self, paziente_id):
        """Metodo alternativo per compatibilità con dashboard"""
        return self.get_followup_paziente(paziente_id)
    
    def get_controlli_paziente(self, paziente_id):
        """Ottiene tutti i controlli periodici del paziente - VERSIONE CORRETTA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # ✅ CORREZIONE: query esplicita
            cursor.execute('''
                SELECT id, paziente_id, tipo_controllo, frequenza_giorni, 
                       ultimo_controllo, prossimo_controllo, attivo, note, data_creazione
                FROM controlli_pazienti 
                WHERE paziente_id = ? AND attivo = TRUE
                ORDER BY prossimo_controllo ASC
            ''', (paziente_id,))
            
            controlli = cursor.fetchall()
            
            # Converti in dizionari
            columns = ['id', 'paziente_id', 'tipo_controllo', 'frequenza_giorni',
                      'ultimo_controllo', 'prossimo_controllo', 'attivo', 'note', 'data_creazione']
            
            return [dict(zip(columns, row)) for row in controlli]
    
    def get_metriche_paziente(self, paziente_id, tipo_metrica=None, limit=30):
        """Ottiene le metriche di monitoraggio del paziente - VERSIONE CORRETTA"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # ✅ CORREZIONE: query esplicita
            if tipo_metrica:
                cursor.execute('''
                    SELECT id, paziente_id, tipo_metrica, valore, unita_misura, 
                           data_rilevazione, note, operatore_id, data_creazione
                    FROM metriche_monitoraggio 
                    WHERE paziente_id = ? AND tipo_metrica = ?
                    ORDER BY data_rilevazione DESC
                    LIMIT ?
                ''', (paziente_id, tipo_metrica, limit))
            else:
                cursor.execute('''
                    SELECT id, paziente_id, tipo_metrica, valore, unita_misura, 
                           data_rilevazione, note, operatore_id, data_creazione
                    FROM metriche_monitoraggio 
                    WHERE paziente_id = ?
                    ORDER BY data_rilevazione DESC
                    LIMIT ?
                ''', (paziente_id, limit))
            
            metriche = cursor.fetchall()
            
            # Converti in dizionari
            columns = ['id', 'paziente_id', 'tipo_metrica', 'valore', 'unita_misura',
                      'data_rilevazione', 'note', 'operatore_id', 'data_creazione']
            
            return [dict(zip(columns, row)) for row in metriche]
    
    def completa_followup(self, followup_id):
        """Segna un follow-up come completato"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE followup_pazienti 
                SET completato = TRUE, data_completamento = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (followup_id,))
            
            conn.commit()
    
    def aggiorna_controllo(self, controllo_id):
        """Aggiorna la data dell'ultimo controllo e calcola il prossimo"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('SELECT frequenza_giorni FROM controlli_pazienti WHERE id = ?', (controllo_id,))
            risultato = cursor.fetchone()
            
            if risultato:
                frequenza_giorni = risultato[0]
                oggi = datetime.now().date()
                prossimo_controllo = oggi + timedelta(days=frequenza_giorni)
                
                cursor.execute('''
                    UPDATE controlli_pazienti 
                    SET ultimo_controllo = ?, prossimo_controllo = ?
                    WHERE id = ?
                ''', (oggi, prossimo_controllo, controllo_id))
            
            conn.commit()
    
    def get_riepilogo_followup(self, paziente_id):
        """Ottiene un riepilogo sintetico del follow-up del paziente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            oggi = datetime.now().date()
            scadenza_prossima = oggi + timedelta(days=7)
            
            # ✅ CORREZIONE: usa data_followup invece di data_scadenza
            cursor.execute('''
                SELECT COUNT(*) FROM followup_pazienti 
                WHERE paziente_id = ? AND completato = FALSE 
                AND data_followup BETWEEN ? AND ?
            ''', (paziente_id, oggi, scadenza_prossima))
            
            followup_scadenti = cursor.fetchone()[0]
            
            cursor.execute('''
                SELECT COUNT(*) FROM followup_pazienti 
                WHERE paziente_id = ? AND completato = TRUE
            ''', (paziente_id,))
            
            followup_completati = cursor.fetchone()[0]
            
            cursor.execute('''
                SELECT COUNT(*) FROM controlli_pazienti 
                WHERE paziente_id = ? AND attivo = TRUE 
                AND prossimo_controllo <= ?
            ''', (paziente_id, scadenza_prossima))
            
            controlli_scadenti = cursor.fetchone()[0]
            
            cursor.execute('''
                SELECT COUNT(DISTINCT tipo_metrica) FROM metriche_monitoraggio 
                WHERE paziente_id = ? AND data_rilevazione >= ?
            ''', (paziente_id, oggi - timedelta(days=7)))
            
            metriche_recenti = cursor.fetchone()[0]
            
            return {
                'followup_scadenti': followup_scadenti,
                'followup_completati': followup_completati,
                'controlli_scadenti': controlli_scadenti,
                'metriche_recenti': metriche_recenti
            }

    def aggiungi_metrica(self, paziente_id, tipo, valore, unita_misura, data_rilevazione, note="", operatore_id=None):
        """Aggiunge una nuova metrica di monitoraggio"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO metriche_monitoraggio 
                    (paziente_id, tipo_metrica, valore, unita_misura, data_rilevazione, note, operatore_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                ''', (
                    paziente_id,
                    tipo,
                    valore,
                    unita_misura,
                    data_rilevazione,
                    note,
                    operatore_id
                ))
                
                conn.commit()
                return True
                
        except Exception as e:
            print(f"Errore nel salvataggio metrica: {e}")
            return False
    
    def elimina_metriche_paziente(self, paziente_id):
        """Elimina tutte le metriche di un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM metriche_monitoraggio WHERE paziente_id = ?', (paziente_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'eliminazione metriche: {e}")
            return False
    
    def elimina_metrica(self, metrica_id, operatore_id=None):
        """Elimina una singola metrica"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM metriche_monitoraggio WHERE id = ?', (metrica_id,))
                conn.commit()
                
                # ✅ LOG STRUTTURATO: Metrica eliminata
                self.logger.log_action(
                    message=f"Metrica eliminata: ID {metrica_id}",
                    action='elimina_metrica',
                    user_id=operatore_id,
                    details={'metrica_id': metrica_id}
                )
                
                return True
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='elimina_metrica',
                user_id=operatore_id,
                context={'metrica_id': metrica_id}
            )
            return False
    
    def modifica_metrica(self, metrica_id, tipo_metrica=None, valore=None, unita_misura=None, 
                        data_rilevazione=None, note=None, operatore_id=None):
        """Modifica una metrica esistente"""
        result = OperationResult()
        
        try:
            # Recupera metrica esistente
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT tipo_metrica, valore, unita_misura, data_rilevazione, note, paziente_id
                    FROM metriche_monitoraggio WHERE id = ?
                ''', (metrica_id,))
                metrica_esistente = cursor.fetchone()
                
                if not metrica_esistente:
                    result.add_error(f"Metrica con ID {metrica_id} non trovata")
                    return result
                
                tipo_old, valore_old, unita_old, data_old, note_old, paziente_id = metrica_esistente
                
                # Usa valori nuovi se forniti, altrimenti mantieni quelli esistenti
                tipo_new = tipo_metrica if tipo_metrica is not None else tipo_old
                valore_new = valore if valore is not None else valore_old
                unita_new = unita_misura if unita_misura is not None else unita_old
                data_new = data_rilevazione if data_rilevazione is not None else data_old
                note_new = note if note is not None else note_old
                
                # ✅ VALIDAZIONE se valori sono stati modificati
                if tipo_metrica is not None or valore is not None or unita_misura is not None:
                    errori_validazione = InputValidator.validate_metrica_monitoraggio(
                        tipo_metrica=tipo_new,
                        valore=valore_new,
                        unita_misura=unita_new,
                        paziente_id=paziente_id
                    )
                    
                    if errori_validazione:
                        errori_bloccanti = [e.replace("❌ ", "").replace("⚠️ ", "") for e in errori_validazione if e.startswith("❌")]
                        warning = [e.replace("⚠️ ", "").strip() for e in errori_validazione if e.startswith("⚠️")]
                        
                        for errore in errori_bloccanti:
                            result.add_error(errore)
                        for warn in warning:
                            result.add_warning(warn)
                        
                        if result.has_errors():
                            return result
                
                # ✅ SANITIZZAZIONE
                tipo_clean = InputSanitizer.sanitize_metrica_name(tipo_new)
                unita_clean = InputSanitizer.sanitize_unita_misura(unita_new)
                valore_clean = InputSanitizer.sanitize_number(valore_new, min_value=0) if valore_new is not None else valore_old
                note_clean = InputSanitizer.sanitize_text(note_new, max_length=500) if note_new else note_old
                
                # Aggiorna nel database
                cursor.execute('''
                    UPDATE metriche_monitoraggio 
                    SET tipo_metrica = ?, valore = ?, unita_misura = ?, 
                        data_rilevazione = ?, note = ?
                    WHERE id = ?
                ''', (tipo_clean, valore_clean, unita_clean, data_new, note_clean, metrica_id))
                
                conn.commit()
                
                # ✅ LOG STRUTTURATO: Metrica modificata
                self.logger.log_action(
                    message=f"Metrica modificata: ID {metrica_id}",
                    action='modifica_metrica',
                    user_id=operatore_id,
                    paziente_id=paziente_id,
                    details={
                        'metrica_id': metrica_id,
                        'modifiche': {
                            'tipo': tipo_old != tipo_clean,
                            'valore': valore_old != valore_clean,
                            'unita': unita_old != unita_clean,
                            'data': data_old != data_new,
                            'note': note_old != note_clean
                        }
                    }
                )
                
                result.add_detail('metrica_id', metrica_id)
                return result
                
        except Exception as e:
            self.logger.log_error(
                error=e,
                action='modifica_metrica',
                user_id=operatore_id,
                context={'metrica_id': metrica_id}
            )
            result.add_error(f"Errore durante la modifica: {str(e)}")
            return result

    def elimina_followup_paziente(self, paziente_id):
        """Elimina tutti i follow-up di un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM followup_pazienti WHERE paziente_id = ?', (paziente_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'eliminazione followup: {e}")
            return False

    def elimina_controlli_paziente(self, paziente_id):
        """Elimina tutti i controlli di un paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM controlli_pazienti WHERE paziente_id = ?', (paziente_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'eliminazione controlli: {e}")
            return False

    def get_followup_scaduti(self):
        """Ottiene tutti i follow-up scaduti"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            oggi = datetime.now().date()
            
            # ✅ CORREZIONE: usa data_followup
            cursor.execute('''
                SELECT id, paziente_id, tipo_followup, data_followup, note
                FROM followup_pazienti 
                WHERE completato = FALSE AND data_followup < ?
                ORDER BY data_followup ASC
            ''', (oggi,))
            
            followups = cursor.fetchall()
            
            columns = ['id', 'paziente_id', 'tipo_followup', 'data_followup', 'note']
            return [dict(zip(columns, row)) for row in followups]

    def get_controlli_in_scadenza(self, giorni=7):
        """Ottiene i controlli in scadenza nei prossimi giorni"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            oggi = datetime.now().date()
            data_limite = oggi + timedelta(days=giorni)
            
            cursor.execute('''
                SELECT id, paziente_id, tipo_controllo, prossimo_controllo, note
                FROM controlli_pazienti 
                WHERE attivo = TRUE AND prossimo_controllo BETWEEN ? AND ?
                ORDER BY prossimo_controllo ASC
            ''', (oggi, data_limite))
            
            controlli = cursor.fetchall()
            
            columns = ['id', 'paziente_id', 'tipo_controllo', 'prossimo_controllo', 'note']
            return [dict(zip(columns, row)) for row in controlli]
    
    def elimina_referto_radiologico(self, referto_id):
        """Elimina un referto radiologico"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('DELETE FROM referti_radiologici WHERE id = ?', (referto_id,))
                conn.commit()
                return True
        except Exception as e:
            print(f"Errore nell'eliminazione referto: {e}")
            return False
    
    def salva_referto_radiologico(self, paziente_id, tipo_referto, data_esame, struttura=None, diagnosi=None, note=None, file_pdf_bytes=None, nome_file=None, numero_pagine=None, operatore_id=None):
        """Salva un referto radiologico.

        file_pdf_bytes e nome_file sono ignorati: lo schema DB e la policy privacy non memorizzano il PDF.
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO referti_radiologici 
                    (paziente_id, tipo_referto, data_esame, struttura, diagnosi, note, 
                     numero_pagine, operatore_id, data_caricamento)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ''', (paziente_id, tipo_referto, data_esame, struttura, diagnosi, note,
                      numero_pagine, operatore_id))
                
                conn.commit()
                return cursor.lastrowid
        except Exception as e:
            print(f"Errore nel salvataggio referto: {e}")
            return None
    
    def get_referti_radiologici_paziente(self, paziente_id, limit=50):
        """Ottiene i referti radiologici del paziente"""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT id, paziente_id, tipo_referto, data_esame, struttura, 
                           diagnosi, note, numero_pagine, data_caricamento, operatore_id
                    FROM referti_radiologici 
                    WHERE paziente_id = ?
                    ORDER BY data_esame DESC, data_caricamento DESC
                    LIMIT ?
                ''', (paziente_id, limit))
                
                referti = cursor.fetchall()
                
                columns = ['id', 'paziente_id', 'tipo_referto', 'data_esame', 'struttura',
                          'diagnosi', 'note', 'numero_pagine', 'data_caricamento', 'operatore_id']
                
                return [dict(zip(columns, row)) for row in referti]
        except Exception as e:
            print(f"Errore nel recupero referti: {e}")
            return []