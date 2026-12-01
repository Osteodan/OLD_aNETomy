import hashlib
import secrets
from datetime import datetime, timedelta
import sqlite3
import streamlit as st  # <-- Aggiungi questo import
from core.logger import get_logger
import bcrypt  # FASE 0: Password hashing sicuro
from core.feature_flags import FeatureFlags  # FASE 1: Feature flags
from core.metrics import MetricsCollector  # FASE 1: Metrics

class AuthManager:
    def __init__(self, db_manager):
        self.db = db_manager
        self.logger = get_logger('anetomy.auth')
        self.metrics = MetricsCollector(db_manager)  # FASE 1: Metrics collector
        # Migrazione lazy-safe: colonne dettatura cloud (opt-in + usage) su DB già esistenti
        try:
            self._ensure_dettatura_cloud_columns()
        except Exception:
            pass
    
    def hash_password(self, password):
        """
        Crea hash della password usando bcrypt (FASE 0: Sicurezza Critica).
        
        Args:
            password: Password da hashare
            
        Returns:
            Hash bcrypt della password (stringa)
        """
        salt = bcrypt.gensalt(rounds=12)  # 12 rounds (OWASP standard)
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        return hashed.decode('utf-8')
    
    def verify_password(self, password, password_hash):
        """
        Verifica la password usando bcrypt (con retrocompatibilità SHA-256).
        
        FASE 0: Timing attack resistant - bcrypt.checkpw() è time-constant.
        
        Supporta retrocompatibilità:
        - Nuove password: bcrypt (standard OWASP, timing attack resistant)
        - Vecchie password: SHA-256 (migrazione automatica)
        
        Args:
            password: Password da verificare
            password_hash: Hash della password (bcrypt o SHA-256 legacy)
            
        Returns:
            True se password corretta, False altrimenti
        """
        if not password or not password_hash:
            # Time-constant: sempre False, stesso tempo di esecuzione
            return False
        
        try:
            # Prova prima con bcrypt (nuovo standard)
            # ✅ bcrypt.checkpw() è time-constant (resiste a timing attacks)
            password_bytes = password.encode('utf-8')
            hash_bytes = password_hash.encode('utf-8')
            if bcrypt.checkpw(password_bytes, hash_bytes):
                return True
        except (ValueError, TypeError):
            # Se bcrypt fallisce, potrebbe essere SHA-256 legacy
            pass
        
        # Retrocompatibilità: verifica con SHA-256 (vecchio sistema)
        # ⚠️ NOTA: SHA-256 comparison non è time-constant, ma è solo per retrocompatibilità
        # Le password verranno migrate a bcrypt al prossimo cambio password
        try:
            sha256_hash = hashlib.sha256(password.encode()).hexdigest()
            # Usa hmac.compare_digest() per timing attack resistance (se disponibile)
            import hmac
            if hmac.compare_digest(sha256_hash.encode(), password_hash.encode()):
                # ✅ Migrazione automatica: re-hashare con bcrypt al prossimo login
                # Nota: La migrazione viene fatta esplicitamente in register_user/change_password
                return True
        except Exception:
            pass
        
        # Time-constant: sempre False, stesso tempo di esecuzione
        return False
    
    def create_session_token(self):
        """Crea un token di sessione sicuro"""
        return secrets.token_urlsafe(32)
    
    def login_user(self, username, password, app_type="clinica"):
        """
        Autentica un utente per una specifica app
        
        Args:
            username: Username dell'utente
            password: Password dell'utente
            app_type: Tipo di app ("clinica" o "anagrafica")
        
        Returns:
            Dict con dati utente se login riuscito e accesso consentito, None altrimenti
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT id, username, password_hash, ruolo, attivo, COALESCE(rilevazioni_abilitate, 1) as rilevazioni_abilitate, tipo_supervisore, COALESCE(app_access, 'clinica') as app_access, product_tier, piano_abbonamento
                    FROM utenti 
                    WHERE username = ? AND attivo = TRUE
                ''', (username,))
                
                user = cursor.fetchone()
                
                if user and self.verify_password(password, user[2]):  # password_hash è al indice 2
                    user_id, username, _, ruolo, attivo, rilevazioni_abilitate, tipo_supervisore, app_access, product_tier, piano_abbonamento = user
                    
                    # Verifica accesso all'app richiesta
                    ruolo_login_l = (ruolo or "").strip().lower()
                    if app_type == "anagrafica" and ruolo_login_l == "admin":
                        # L'admin governa utenti/dati in Clinica (Hub); non usa App Anagrafica.
                        self.logger.log_warning(
                            message=f"Tentativo accesso App Anagrafica negato per admin {username}",
                            action="login_access_denied",
                            details={
                                "username": username,
                                "app_type": app_type,
                                "ruolo": ruolo,
                            },
                        )
                        return None
                    if app_type == "clinica" and (
                        app_access == "anagrafica" or ruolo_login_l == "segreteria"
                    ):
                        # Utente ha solo accesso anagrafica, non può accedere a clinica
                        self.logger.log_warning(
                            message=f"Tentativo accesso app clinica negato per utente {username} (solo accesso anagrafica)",
                            action='login_access_denied',
                            details={'username': username, 'app_type': app_type, 'app_access': app_access}
                        )
                        return None
                    elif app_type == "anagrafica" and app_access == "clinica":
                        # Solo App Clinica in profilo: consentito comunque il login su App Anagrafica
                        # (completamento scheda anagrafica sullo stesso codice P- già usato in Clinica).
                        pass
                    # Se app_access è "entrambe", "anagrafica" o "clinica" con app anagrafica, accesso consentito
                    
                    # Aggiorna ultimo accesso
                    cursor.execute('''
                        UPDATE utenti 
                        SET ultimo_accesso = CURRENT_TIMESTAMP 
                        WHERE id = ?
                    ''', (user_id,))
                    
                    # Crea sessione
                    session_token = self.create_session_token()
                    
                    # FASE 1: Durata sessione 24h (limite sicuro)
                    # Usa feature flag per controllo graduale
                    if FeatureFlags.get_flag('session_24h_enabled'):
                        session_duration_hours = 24  # FASE 1: Limite sicuro
                    else:
                        session_duration_hours = 720  # Legacy: 30 giorni (retrocompatibilità)
                    
                    scadenza = datetime.now() + timedelta(hours=session_duration_hours)
                    ultimo_accesso = datetime.now()  # FASE 1: Inizializza ultimo_accesso
                    
                    cursor.execute('''
                        INSERT INTO sessioni (user_id, session_token, data_scadenza, ultimo_accesso)
                        VALUES (?, ?, ?, ?)
                    ''', (user_id, session_token, scadenza, ultimo_accesso))
                    
                    # Registra log database (legacy)
                    cursor.execute('''
                        INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                        VALUES (?, ?, ?)
                    ''', (user_id, 'login', 'Accesso al sistema'))
                    
                    conn.commit()
                    
                    # Recupera API key salvata per l'utente
                    api_key_saved = self.get_api_key_utente(user_id)
                    
                    # ✅ LOG STRUTTURATO: Login riuscito
                    self.logger.log_action(
                        message=f"Login riuscito per utente {username}",
                        action='login',
                        user_id=user_id,
                        details={
                            'username': username,
                            'ruolo': ruolo,
                            'session_token_hash': hashlib.sha256(session_token.encode()).hexdigest()[:8]
                        }
                    )
                    
                    # FASE 1: Metrics - Login successo
                    self.metrics.increment('login.success.count', {'username': username})
                    self.metrics.increment('session.created.count')
                    
                    return {
                        'user_id': user_id,
                        'username': username,
                        'ruolo': ruolo,
                        'attivo': attivo,
                        'rilevazioni_abilitate': bool(rilevazioni_abilitate),
                        'session_token': session_token,
                        'api_key_saved': api_key_saved,  # API key salvata nel database
                        'tipo_supervisore': tipo_supervisore,  # Tipo supervisore
                        'app_access': app_access,  # Accesso app (clinica, anagrafica, entrambe)
                        'product_tier': (product_tier or None),
                        'piano_abbonamento': piano_abbonamento,
                        'cartella_prescrizione_template': self.get_user_cartella_prescrizione_template(
                            user_id
                        ),
                    }
                else:
                    # ✅ LOG STRUTTURATO: Login fallito
                    self.logger.log_warning(
                        message=f"Tentativo login fallito per username: {username}",
                        action='login_failed',
                        details={'username': username}
                    )
                    return None
        except Exception as e:
            # ✅ LOG STRUTTURATO: Errore login
            self.logger.log_error(
                error=e,
                action='login',
                context={'username': username}
            )
            return None
    
    def verify_session(self, session_token):
        """
        Verifica la validità di una sessione.
        
        FASE 1: Verifica sia scadenza massima (24h) che timeout inattività (4h).
        Ottimizzato con cache per ridurre query database frequenti.
        """
        # Usa cache con TTL breve (30 secondi) per ridurre query
        # Il timestamp viene usato per invalidare periodicamente la cache
        import time
        cache_key = f"{session_token}_{int(time.time() / 30)}"  # Cambia ogni 30 secondi
        
        # Cache a livello di modulo (solo stringhe hashable) — vedi _verify_session_cached_data
        user_data = _verify_session_cached_data(self.db.db_path, session_token, cache_key)
        
        if user_data:
            # Throttle: evita WRITE SQLite a ogni rerun Streamlit (timeout inattività è 4h)
            _touch_ultimo_accesso_throttled(self.db, session_token)
        
        return user_data

    def verify_session_for_http(self, session_token: str):
        """
        Verifica sessione per FastAPI / client HTTP: stessa logica di ``verify_session`` ma
        senza ``st.cache_data`` (compatibile con processo uvicorn senza dipendere dalla cache Streamlit).
        Aggiorna ``ultimo_accesso`` come ``verify_session``.
        """
        if not session_token or not isinstance(session_token, str):
            return None
        token = session_token.strip()
        if not token:
            return None
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT s.user_id, u.username, u.ruolo, u.attivo, s.data_scadenza, s.ultimo_accesso,
                       u.tipo_supervisore, COALESCE(u.app_access, 'clinica') AS app_access,
                       u.product_tier, u.piano_abbonamento
                FROM sessioni s
                JOIN utenti u ON s.user_id = u.id
                WHERE s.session_token = ? AND s.attiva = TRUE AND u.attivo = TRUE
                """,
                (token,),
            )
            row = cursor.fetchone()
        if not row:
            return None
        user_id, username, ruolo, attivo, scadenza, ultimo_accesso, tipo_supervisore, app_access, product_tier, piano_abbonamento = row
        now = datetime.now()
        scadenza_dt = _parse_sqlite_datetime(scadenza)
        if scadenza_dt is None or now >= scadenza_dt:
            self.metrics.increment("session.expired.count", {"user_id": user_id})
            return None
        if FeatureFlags.get_flag("session_timeout_4h_enabled") and ultimo_accesso:
            ultimo_accesso_dt = _parse_sqlite_datetime(ultimo_accesso)
            if ultimo_accesso_dt is not None:
                if (now - ultimo_accesso_dt) >= timedelta(hours=4):
                    self.metrics.increment("session.timeout.count", {"user_id": user_id})
                    return None
        _touch_ultimo_accesso_throttled(self.db, token)
        api_key_saved = self.get_api_key_utente(user_id)
        return {
            "user_id": user_id,
            "username": username,
            "ruolo": ruolo,
            "tipo_supervisore": tipo_supervisore,
            "app_access": app_access,
            "api_key_saved": api_key_saved,
            "product_tier": product_tier,
            "piano_abbonamento": piano_abbonamento,
            "cartella_prescrizione_template": self.get_user_cartella_prescrizione_template(
                user_id
            ),
        }
    
    def logout_user(self, session_token):
        """Disconnette un utente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE sessioni 
                SET attiva = FALSE 
                WHERE session_token = ?
            ''', (session_token,))
            
            conn.commit()
    
    def register_user(self, username, email, password, ruolo, creato_da, nome=None, cognome=None, struttura=None, logo_path=None, current_user_role=None, tipo_supervisore=None, app_access="clinica", current_user_id=None):
        """
        Registra un nuovo utente.
        Se creato da un supervisore, la struttura viene automaticamente impostata uguale a quella del supervisore.
        I supervisori possono creare solo utenti **segreteria** (ruolo ``segreteria``, solo App Anagrafica).
        
        Args:
            app_access: Accesso applicazioni ("clinica", "anagrafica", "entrambe"). Default: "clinica"
            current_user_id: Obbligatorio se current_user_role == 'supervisore': ID del supervisore autenticato;
                imposta in modo attendibile ``creato_da`` (non si può attribuire la segreteria a un altro creatore).
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Se creato da un supervisore: solo utenti segreteria (ruolo dedicato + solo App Anagrafica)
            if current_user_role == 'supervisore':
                ruolo = 'segreteria'
                app_access = 'anagrafica'
                if current_user_id is None:
                    return None
                creato_da = int(current_user_id)
                cursor.execute('SELECT ruolo, struttura FROM utenti WHERE id = ?', (creato_da,))
                creator_row = cursor.fetchone()
                if not creator_row or creator_row[0] != 'supervisore':
                    return None
                if creator_row[1]:
                    struttura = creator_row[1]
            
            try:
                password_hash = self.hash_password(password)
                
                cursor.execute('''
                    INSERT INTO utenti (username, email, password_hash, ruolo, creato_da, nome, cognome, struttura, logo_personalizzato, tipo_supervisore, rilevazioni_abilitate, app_access)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (username, email, password_hash, ruolo, creato_da, nome, cognome, struttura, logo_path, tipo_supervisore, True, app_access))
                
                user_id = cursor.lastrowid
                
                # Se il logo è stato fornito ma il path contiene "temp_", rinominalo con l'user_id
                if logo_path and user_id and 'temp_' in logo_path:
                    try:
                        import os
                        logos_dir = "logos_personalizzati"
                        if not os.path.exists(logos_dir):
                            os.makedirs(logos_dir)
                        
                        # Estrai estensione
                        file_ext = logo_path.split('.')[-1] if '.' in logo_path else 'png'
                        new_logo_path = os.path.join(logos_dir, f"{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{file_ext}")
                        
                        # Se il file esiste, rinominalo
                        if os.path.exists(logo_path):
                            os.rename(logo_path, new_logo_path)
                            logo_path = new_logo_path
                            # Aggiorna nel database
                            cursor.execute('UPDATE utenti SET logo_personalizzato = ? WHERE id = ?', (logo_path, user_id))
                    except Exception as e:
                        print(f"Errore nel rinomina logo: {e}")
                
                # Segreteria (solo App Anagrafica): nessun contratto ricerca — stato legale conforme
                from core.segreteria_terapista import is_utente_segretaria_solo_anagrafica

                acc_norm = (app_access or "clinica").strip().lower()
                if is_utente_segretaria_solo_anagrafica(ruolo, acc_norm):
                    cursor.execute(
                        "UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?",
                        (user_id,),
                    )
                
                # Registra log
                nome_completo = f"{nome} {cognome}".strip() if nome or cognome else username
                cursor.execute('''
                    INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                    VALUES (?, ?, ?)
                ''', (creato_da, 'creazione_utente', f'Creato utente {nome_completo} ({username}) con ruolo {ruolo}'))
                
                conn.commit()
                
                return user_id
            except sqlite3.IntegrityError:
                return None
    
    def get_all_users(self, current_user_id=None, current_user_role=None, for_authorization=False):
        """
        Ottiene gli utenti visibili in base al ruolo dell'utente corrente.
        - admin: vede tutti gli utenti
        - supervisore: vede il proprio account + tutti gli operatori che ha creato (creato_da = current_user_id)
        - operatore: vede solo il proprio account
        
        Args:
            current_user_id: ID dell'utente corrente
            current_user_role: Ruolo dell'utente corrente ('admin', 'supervisore', 'operatore')
            for_authorization: Se True, per supervisori mostra anche operatori della stessa struttura
        """
        self._ensure_product_tier_column()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Se è admin, mostra tutti gli utenti
            if current_user_role == 'admin':
                cursor.execute('''
                    SELECT u.id, u.username, u.email, u.ruolo, u.attivo, 
                           u.data_creazione, u.ultimo_accesso, c.username as creato_da_username,
                           u.creato_da as creato_da_id, u.nome, u.cognome, u.struttura, u.logo_personalizzato, u.sottoruolo, u.tipo_supervisore,
                           COALESCE(u.rilevazioni_abilitate, 1) as rilevazioni_abilitate, u.user_status_legale, COALESCE(u.app_access, 'clinica') as app_access, u.product_tier,
                           COALESCE(NULLIF(TRIM(u.fase_progetto), ''), 'Fase 1') as fase_progetto
                    FROM utenti u
                    LEFT JOIN utenti c ON u.creato_da = c.id
                    ORDER BY u.data_creazione DESC
                ''')
            # Se è supervisore e for_authorization=True, mostra operatori della stessa struttura
            elif current_user_role == 'supervisore' and for_authorization and current_user_id:
                # Ottieni struttura dell'utente corrente
                cursor.execute('SELECT struttura FROM utenti WHERE id = ?', (current_user_id,))
                struttura_result = cursor.fetchone()
                if struttura_result and struttura_result[0]:
                    struttura = struttura_result[0]
                    cursor.execute('''
                        SELECT u.id, u.username, u.email, u.ruolo, u.attivo, 
                               u.data_creazione, u.ultimo_accesso, c.username as creato_da_username,
                               u.creato_da as creato_da_id, u.nome, u.cognome, u.struttura, u.logo_personalizzato, u.sottoruolo, u.tipo_supervisore,
                               COALESCE(u.rilevazioni_abilitate, 1) as rilevazioni_abilitate, u.user_status_legale,
                               COALESCE(u.app_access, 'clinica') as app_access, u.product_tier,
                               COALESCE(NULLIF(TRIM(u.fase_progetto), ''), 'Fase 1') as fase_progetto
                        FROM utenti u
                        LEFT JOIN utenti c ON u.creato_da = c.id
                        WHERE LOWER(TRIM(u.ruolo)) IN ('operatore', 'segreteria') AND u.struttura = ? AND u.attivo = TRUE
                        ORDER BY u.data_creazione DESC
                    ''', (struttura,))
                else:
                    # Se non ha struttura, mostra solo se stesso
                    cursor.execute('''
                        SELECT u.id, u.username, u.email, u.ruolo, u.attivo, 
                               u.data_creazione, u.ultimo_accesso, c.username as creato_da_username,
                               u.creato_da as creato_da_id, u.nome, u.cognome, u.struttura, u.logo_personalizzato, u.sottoruolo, u.tipo_supervisore,
                               COALESCE(u.rilevazioni_abilitate, 1) as rilevazioni_abilitate, u.user_status_legale,
                               COALESCE(u.app_access, 'clinica') as app_access, u.product_tier,
                               COALESCE(NULLIF(TRIM(u.fase_progetto), ''), 'Fase 1') as fase_progetto
                        FROM utenti u
                        LEFT JOIN utenti c ON u.creato_da = c.id
                        WHERE u.id = ?
                        ORDER BY u.data_creazione DESC
                    ''', (current_user_id,))
            # Se è supervisore, mostra se stesso + tutti gli operatori che ha creato
            elif current_user_role == 'supervisore' and current_user_id:
                cursor.execute('''
                    SELECT u.id, u.username, u.email, u.ruolo, u.attivo, 
                           u.data_creazione, u.ultimo_accesso, c.username as creato_da_username,
                           u.creato_da as creato_da_id, u.nome, u.cognome, u.struttura, u.logo_personalizzato, u.sottoruolo, u.tipo_supervisore,
                           COALESCE(u.rilevazioni_abilitate, 1) as rilevazioni_abilitate, u.user_status_legale,
                           COALESCE(u.app_access, 'clinica') as app_access, u.product_tier,
                           COALESCE(NULLIF(TRIM(u.fase_progetto), ''), 'Fase 1') as fase_progetto
                    FROM utenti u
                    LEFT JOIN utenti c ON u.creato_da = c.id
                    WHERE u.id = ? OR (u.creato_da = ? AND LOWER(TRIM(u.ruolo)) IN ('operatore', 'segreteria'))
                    ORDER BY u.data_creazione DESC
                ''', (current_user_id, current_user_id))
            # Se è operatore, mostra solo il proprio account
            elif current_user_id:
                cursor.execute('''
                    SELECT u.id, u.username, u.email, u.ruolo, u.attivo, 
                           u.data_creazione, u.ultimo_accesso, c.username as creato_da_username,
                           u.creato_da as creato_da_id, u.nome, u.cognome, u.struttura, u.logo_personalizzato, u.sottoruolo, u.tipo_supervisore,
                           COALESCE(u.rilevazioni_abilitate, 1) as rilevazioni_abilitate, u.user_status_legale,
                           COALESCE(u.app_access, 'clinica') as app_access, u.product_tier,
                           COALESCE(NULLIF(TRIM(u.fase_progetto), ''), 'Fase 1') as fase_progetto
                    FROM utenti u
                    LEFT JOIN utenti c ON u.creato_da = c.id
                    WHERE u.id = ?
                    ORDER BY u.data_creazione DESC
                ''', (current_user_id,))
            # Se non è specificato, per sicurezza mostra solo il proprio account (se user_id disponibile)
            else:
                return []
            
            users = cursor.fetchall()
            
            columns = ['id', 'username', 'email', 'ruolo', 'attivo', 'data_creazione', 'ultimo_accesso', 'creato_da_username', 'creato_da_id', 'nome', 'cognome', 'struttura', 'logo_personalizzato', 'sottoruolo', 'tipo_supervisore', 'rilevazioni_abilitate', 'user_status_legale', 'app_access', 'product_tier', 'fase_progetto']
            result = []
            for user in users:
                if isinstance(user, dict) or hasattr(user, "keys"):
                    user_dict = dict(user)
                    if not user_dict.get("fase_progetto"):
                        user_dict["fase_progetto"] = "Fase 1"
                else:
                    user_dict = dict(zip(columns, user))
                # Mantieni retrocompatibilità: creato_da contiene il username
                user_dict['creato_da'] = user_dict.get('creato_da_username', '')
                # Assicura che rilevazioni_abilitate sia un booleano
                if 'rilevazioni_abilitate' in user_dict:
                    user_dict['rilevazioni_abilitate'] = bool(user_dict['rilevazioni_abilitate'])
                else:
                    user_dict['rilevazioni_abilitate'] = True  # Default se non presente
                # ✅ FIX: Assicura che user_status_legale sia sempre una stringa (None -> None, ma gestito correttamente)
                if 'user_status_legale' in user_dict and user_dict['user_status_legale'] is None:
                    user_dict['user_status_legale'] = None  # Mantieni None per distinguere da 'Approved'
                if not (user_dict.get("fase_progetto") or "").strip():
                    user_dict["fase_progetto"] = "Fase 1"
                result.append(user_dict)
            return result
    
    def update_user_status(self, user_id, attivo, modificato_da, current_user_role=None):
        """
        Attiva/disattiva un utente.
        - Admin può attivare/disattivare tutti gli utenti
        - Supervisori possono attivare/disattivare solo gli operatori che hanno creato
        - Operatori non possono modificare lo status di altri utenti
        """
        # Verifica permessi
        if current_user_role == 'admin':
            # Admin può modificare tutti
            pass
        elif current_user_role == 'supervisore':
            # Supervisore può modificare solo operatori che ha creato (non se stesso)
            if user_id == modificato_da:
                return False  # Non può modificare il proprio status
            # Verifica se l'utente da modificare è un operatore creato da questo supervisore
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT ruolo, creato_da FROM utenti WHERE id = ?', (user_id,))
                user_info = cursor.fetchone()
                if not user_info:
                    return False
                user_ruolo, creato_da = user_info
                # Può modificare solo operatori / segreteria che ha creato
                if str(user_ruolo or "").strip().lower() not in ('operatore', 'segreteria') or creato_da != modificato_da:
                    return False
        else:
            # Operatori e altri ruoli non possono modificare lo status di altri utenti
            return False
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE utenti 
                SET attivo = ? 
                WHERE id = ?
            ''', (attivo, user_id))
            
            # Registra log
            stato = "attivato" if attivo else "disattivato"
            cursor.execute('''
                INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                VALUES (?, ?, ?)
            ''', (modificato_da, 'cambio_stato_utente', f'Utente {user_id} {stato}'))
            
            conn.commit()
            return True
    
    def update_rilevazioni_abilitate(self, user_id, rilevazioni_abilitate, modificato_da, current_user_role=None):
        """
        Abilita/disabilita le rilevazioni per un utente.
        - Admin può modificare tutti gli utenti
        - Supervisori possono modificare solo gli operatori che hanno creato
        - Operatori non possono modificare le rilevazioni di altri utenti
        """
        # Verifica permessi (stessa logica di update_user_status)
        if current_user_role == 'admin':
            # Admin può modificare tutti
            pass
        elif current_user_role == 'supervisore':
            # Supervisore può modificare solo operatori che ha creato (non se stesso)
            if user_id == modificato_da:
                return False  # Non può modificare il proprio stato
            # Verifica se l'utente da modificare è un operatore creato da questo supervisore
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT ruolo, creato_da FROM utenti WHERE id = ?', (user_id,))
                user_info = cursor.fetchone()
                if not user_info:
                    return False
                user_ruolo, creato_da = user_info
                if str(user_ruolo or "").strip().lower() not in ('operatore', 'segreteria') or creato_da != modificato_da:
                    return False
        else:
            # Operatori e altri ruoli non possono modificare le rilevazioni di altri utenti
            return False
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE utenti 
                SET rilevazioni_abilitate = ? 
                WHERE id = ?
            ''', (rilevazioni_abilitate, user_id))
            
            # Registra log
            stato = "abilitate" if rilevazioni_abilitate else "disabilitate"
            cursor.execute('''
                INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                VALUES (?, ?, ?)
            ''', (modificato_da, 'cambio_rilevazioni_abilitate', f'Rilevazioni {stato} per utente {user_id}'))
            
            conn.commit()
            return True
    
    def delete_user(self, user_id, eliminato_da):
        """Elimina definitivamente un utente (solo admin). Prima rimuove/aggiorna tutti i riferimenti FK per evitare IntegrityError."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Ottieni info utente prima di eliminare
            cursor.execute('SELECT username FROM utenti WHERE id = ?', (user_id,))
            user_info = cursor.fetchone()
            
            if not user_info:
                return False
            
            username = user_info[0]
            
            # 1. Altri utenti che puntano a questo (creato_da)
            cursor.execute('UPDATE utenti SET creato_da = NULL WHERE creato_da = ?', (user_id,))
            
            # 2. Sessioni, log, backup: elimina righe che referenziano l'utente
            cursor.execute('DELETE FROM sessioni WHERE user_id = ?', (user_id,))
            cursor.execute('DELETE FROM log_attivita WHERE user_id = ?', (user_id,))
            cursor.execute('DELETE FROM backup_log WHERE user_id = ?', (user_id,))
            try:
                cursor.execute('DELETE FROM contratti WHERE user_id = ?', (user_id,))
                cursor.execute('DELETE FROM utenti_contatti_report WHERE utente_id = ?', (user_id,))
            except Exception:
                pass
            
            # 3. Azzera riferimenti user_id / aggiornato_da / modificato_da
            for stmt, params in [
                ('UPDATE _apprendimento_ai SET user_id = NULL WHERE user_id = ?', (user_id,)),
                ('UPDATE _metriche_utilizzo SET user_id = NULL WHERE user_id = ?', (user_id,)),
                ('UPDATE configurazione_sistema SET aggiornato_da = NULL WHERE aggiornato_da = ?', (user_id,)),
            ]:
                try:
                    cursor.execute(stmt, params)
                except Exception:
                    pass
            
            # 4. Tabelle con operatore_id (stesso DB core): azzera riferimento
            for table in ('metriche_monitoraggio', 'followup_pazienti', 'tart_rilevazioni',
                          'hrv_data', 'hrv_sessioni', 'hrv_report', 'myoton_sessioni'):
                try:
                    cursor.execute(f'UPDATE {table} SET operatore_id = NULL WHERE operatore_id = ?', (user_id,))
                except Exception:
                    pass  # Tabella o colonna può non esistere
            
            # 4b. pazienti_operatori_autorizzati: operatore_id è NOT NULL → elimina righe (es. segreteria autorizzata sui pazienti)
            try:
                cursor.execute('DELETE FROM pazienti_operatori_autorizzati WHERE operatore_id = ?', (user_id,))
            except Exception:
                pass
            try:
                cursor.execute(
                    'UPDATE pazienti_operatori_autorizzati SET autorizzato_da = NULL WHERE autorizzato_da = ?',
                    (user_id,),
                )
            except Exception:
                pass
            
            # 4c. Sessioni dialogo clinico (terapista_id → utenti)
            try:
                cursor.execute('DELETE FROM sessioni_dialogo_attive WHERE terapista_id = ?', (user_id,))
            except Exception:
                pass
            
            # 5. Pazienti: azzera creato_da / terapista_referente_id se presenti
            try:
                cursor.execute('UPDATE pazienti SET creato_da = NULL WHERE creato_da = ?', (user_id,))
            except Exception:
                pass
            try:
                cursor.execute('UPDATE pazienti SET terapista_referente_id = NULL WHERE terapista_referente_id = ?', (user_id,))
            except Exception:
                pass
            
            # 6. Tabelle apprendimenti / audit (se esistono)
            try:
                cursor.execute('UPDATE audit_log_apprendimenti SET utente_id = NULL WHERE utente_id = ?', (user_id,))
            except Exception:
                pass
            try:
                cursor.execute('UPDATE _apprendimento_ai_storico SET modificato_da = NULL WHERE modificato_da = ?', (user_id,))
            except Exception:
                pass
            
            # 7. Elimina utente
            cursor.execute('DELETE FROM utenti WHERE id = ?', (user_id,))
            
            # 8. Registra log eliminazione (con l'admin che ha eseguito)
            cursor.execute('''
                INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                VALUES (?, ?, ?)
            ''', (eliminato_da, 'eliminazione_utente', f'Utente {username} (ID: {user_id}) eliminato definitivamente'))
            
            conn.commit()
            return True
    
    def update_user_data(
        self,
        user_id,
        username=None,
        nome=None,
        cognome=None,
        email=None,
        struttura=None,
        logo_path=None,
        modificato_da=None,
        current_user_role=None,
        sottoruolo=None,
        tipo_supervisore=None,
        partita_iva=None,
        indirizzo_completo=None,
        telefono=None,
        pec=None,
        codice_fiscale=None,
        codice_destinatario=None,
        luogo_nascita=None,
        data_nascita=None,
        citta_residenza=None,
        app_access=None,
        titolo_professionale=None,
        ordine_professionale=None,
        numero_iscrizione_ordine=None,
    ):
        """
        Aggiorna i dati di un utente (username, nome, cognome, email, struttura, logo_personalizzato, dati fiscali, app_access, profilo professionale).
        - Admin può modificare tutti gli utenti
        - Supervisori possono modificare se stessi e gli operatori che hanno creato
        - Operatori possono modificare solo se stessi
        """
        self._ensure_profilo_professionale_columns()
        # Verifica permessi
        if current_user_role == 'admin':
            # Admin può modificare tutti
            pass
        elif current_user_role == 'supervisore':
            # Supervisore può modificare se stesso o operatori che ha creato
            if user_id != modificato_da:
                # Verifica se l'utente da modificare è un operatore creato da questo supervisore
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT ruolo, creato_da FROM utenti WHERE id = ?', (user_id,))
                    user_info = cursor.fetchone()
                    if not user_info:
                        return False
                    user_ruolo, creato_da = user_info
                    if str(user_ruolo or "").strip().lower() not in ('operatore', 'segreteria') or creato_da != modificato_da:
                        return False
        else:
            # Operatori e altri ruoli possono modificare solo se stessi
            if user_id != modificato_da:
                return False
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            try:
                # Verifica se lo username è già utilizzato da un altro utente
                if username is not None:
                    cursor.execute('SELECT id FROM utenti WHERE username = ? AND id != ?', (username, user_id))
                    if cursor.fetchone():
                        return False  # Username già esistente per un altro utente
                
                # Costruisci la query dinamicamente solo per i campi forniti
                updates = []
                params = []
                
                if username is not None:
                    updates.append("username = ?")
                    params.append(username)
                if nome is not None:
                    updates.append("nome = ?")
                    params.append(nome)
                if cognome is not None:
                    updates.append("cognome = ?")
                    params.append(cognome)
                if email is not None:
                    updates.append("email = ?")
                    params.append(email)
                if struttura is not None:
                    updates.append("struttura = ?")
                    params.append(struttura)
                if titolo_professionale is not None:
                    updates.append("titolo_professionale = ?")
                    params.append(titolo_professionale)
                if ordine_professionale is not None:
                    updates.append("ordine_professionale = ?")
                    params.append(ordine_professionale)
                if numero_iscrizione_ordine is not None:
                    updates.append("numero_iscrizione_ordine = ?")
                    params.append(numero_iscrizione_ordine)
                if logo_path is not None:
                    # Se logo_path è una stringa vuota o None esplicito, imposta NULL
                    if logo_path == "":
                        updates.append("logo_personalizzato = NULL")
                    else:
                        updates.append("logo_personalizzato = ?")
                        params.append(logo_path)
                # Campi fiscali
                if partita_iva is not None:
                    updates.append("partita_iva = ?")
                    params.append(partita_iva)
                if indirizzo_completo is not None:
                    updates.append("indirizzo_completo = ?")
                    params.append(indirizzo_completo)
                if telefono is not None:
                    updates.append("telefono = ?")
                    params.append(telefono)
                if pec is not None:
                    updates.append("pec = ?")
                    params.append(pec)
                if codice_fiscale is not None:
                    updates.append("codice_fiscale = ?")
                    params.append(codice_fiscale)
                if codice_destinatario is not None:
                    updates.append("codice_destinatario = ?")
                    params.append(codice_destinatario)
                if luogo_nascita is not None:
                    updates.append("luogo_nascita = ?")
                    params.append(luogo_nascita)
                if data_nascita is not None:
                    updates.append("data_nascita = ?")
                    params.append(data_nascita)
                if citta_residenza is not None:
                    updates.append("citta_residenza = ?")
                    params.append(citta_residenza)
                if sottoruolo is not None:
                    updates.append("sottoruolo = ?")
                    params.append(sottoruolo)
                if tipo_supervisore is not None:
                    updates.append("tipo_supervisore = ?")
                    params.append(tipo_supervisore)
                if app_access is not None:
                    updates.append("app_access = ?")
                    params.append(app_access)
                
                if not updates:
                    return False  # Nessun campo da aggiornare
                
                params.append(user_id)
                
                query = f"UPDATE utenti SET {', '.join(updates)} WHERE id = ?"
                cursor.execute(query, params)
                
                # Registra log
                if modificato_da:
                    campi_modificati = []
                    if username is not None:
                        campi_modificati.append("username")
                    if nome is not None:
                        campi_modificati.append("nome")
                    if cognome is not None:
                        campi_modificati.append("cognome")
                    if email is not None:
                        campi_modificati.append("email")
                    if struttura is not None:
                        campi_modificati.append("struttura")
                    if logo_path is not None:
                        campi_modificati.append("logo")
                    if partita_iva is not None or indirizzo_completo is not None or telefono is not None or pec is not None or codice_fiscale is not None or codice_destinatario is not None:
                        campi_modificati.append("dati_fiscali")
                    
                    descrizione = f'Dati utente {user_id} modificati: {", ".join(campi_modificati)}'
                    cursor.execute('''
                        INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                        VALUES (?, ?, ?)
                    ''', (modificato_da, 'modifica_dati_utente', descrizione))
                
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False  # Username o email già esistente o altro errore di integrità
            except Exception as e:
                print(f"Errore nell'aggiornamento dati utente: {e}")
                return False
    
    def get_dati_emittente_fatturazione(self, user_id):
        """
        Dati emittente per ricevuta / FatturaPA / export TS: letti dal profilo `utenti`.
        Se non c'è sessione o utente non trovato, fallback a Config.TITOLARE_TRATTAMENTO.
        Con utente loggato, denominazione e dati fiscali non usano più i valori globali APS.
        """
        from core.config import Config

        cfg = dict(Config.TITOLARE_TRATTAMENTO or {})
        bank_defaults = {
            "conto_intestatario": (cfg.get("conto_intestatario") or "").strip(),
            "iban": (cfg.get("iban") or "").strip(),
            "bic_swift": (cfg.get("bic_swift") or "").strip(),
            "banca": (cfg.get("banca") or "").strip(),
        }
        if user_id is None:
            return cfg

        try:
            uid = int(user_id)
        except (TypeError, ValueError):
            return cfg

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT nome_studio, nome, cognome, username, email,
                       partita_iva, codice_fiscale, pec, telefono,
                       indirizzo_completo, citta_residenza, struttura, responsabile_firma
                FROM utenti WHERE id = ?
                """,
                (uid,),
            )
            row = cursor.fetchone()

        if not row:
            return cfg

        (
            nome_studio,
            nome,
            cognome,
            username,
            email,
            partita_iva,
            codice_fiscale,
            pec,
            telefono,
            indirizzo_completo,
            citta_residenza,
            struttura,
            responsabile_firma,
        ) = row

        nome = (nome or "").strip()
        cognome = (cognome or "").strip()
        ns = (nome_studio or "").strip()
        denom = ns or f"{nome} {cognome}".strip() or (username or "").strip()
        addr_parts = [
            p for p in [(indirizzo_completo or "").strip(), (citta_residenza or "").strip()] if p
        ]
        indirizzo = " • ".join(addr_parts) if addr_parts else ""

        resp = (responsabile_firma or "").strip() or f"{nome} {cognome}".strip()

        return {
            "nome_completo": denom,
            "indirizzo": indirizzo,
            "partita_iva": (partita_iva or "").strip(),
            "codice_fiscale": (codice_fiscale or "").strip(),
            "telefono": (telefono or "").strip(),
            "pec": (pec or "").strip(),
            "email": (email or "").strip(),
            "ruolo": (struttura or "").strip(),
            "responsabile_scientifico": resp,
            **bank_defaults,
        }

    def change_password(self, user_id, nuova_password, modificato_da, current_user_role=None):
        """
        Modifica la password di un utente.
        - Admin può modificare la password di tutti gli utenti
        - Supervisori possono modificare la password di se stessi e degli operatori che hanno creato
        - Operatori possono modificare solo la propria password
        """
        # Verifica permessi
        if current_user_role == 'admin':
            # Admin può modificare tutti
            pass
        elif current_user_role == 'supervisore':
            # Supervisore può modificare se stesso o operatori che ha creato
            if user_id != modificato_da:
                # Verifica se l'utente da modificare è un operatore creato da questo supervisore
                with self.db.get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.execute('SELECT ruolo, creato_da FROM utenti WHERE id = ?', (user_id,))
                    user_info = cursor.fetchone()
                    if not user_info:
                        return False
                    user_ruolo, creato_da = user_info
                    if str(user_ruolo or "").strip().lower() not in ('operatore', 'segreteria') or creato_da != modificato_da:
                        return False
        else:
            # Operatori e altri ruoli possono modificare solo se stessi
            if user_id != modificato_da:
                return False
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            try:
                password_hash = self.hash_password(nuova_password)
                
                cursor.execute('''
                    UPDATE utenti 
                    SET password_hash = ?
                    WHERE id = ?
                ''', (password_hash, user_id))
                
                # Registra log
                cursor.execute('''
                    INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                    VALUES (?, ?, ?)
                ''', (modificato_da, 'cambio_password', f'Password modificata per utente ID: {user_id}'))
                
                conn.commit()
                return True
            except Exception as e:
                return False
    
    def reset_password(self, user_id, modificato_da, current_user_role=None):
        """Resetta la password a quella predefinita (solo admin)"""
        # Solo admin può resettare password
        if current_user_role != 'admin':
            return False
        return self.change_password(user_id, "password123", modificato_da, current_user_role)
    
    def get_user_logs(self, user_id=None, limit=100):
        """
        Ottiene i log delle attività.
        - Se user_id è specificato, restituisce solo i log di quell'utente
        - Se user_id è None, restituisce tutti i log (solo per admin)
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            if user_id:
                cursor.execute('''
                    SELECT l.*, u.username 
                    FROM log_attivita l
                    JOIN utenti u ON l.user_id = u.id
                    WHERE l.user_id = ?
                    ORDER BY l.data_azione DESC
                    LIMIT ?
                ''', (user_id, limit))
            else:
                cursor.execute('''
                    SELECT l.*, u.username 
                    FROM log_attivita l
                    JOIN utenti u ON l.user_id = u.id
                    ORDER BY l.data_azione DESC
                    LIMIT ?
                ''', (limit,))
            
            logs = cursor.fetchall()
            
            columns = ['id', 'user_id', 'tipo_azione', 'descrizione', 'dati_azione', 'data_azione', 'indirizzo_ip', 'username']
            return [dict(zip(columns, log)) for log in logs]
    
    def log_activity(self, user_id, tipo_azione, descrizione=None, dettagli=None, dati_azione=None):
        """
        Registra un'attività nel log
        """
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                # Combina descrizione e dettagli se entrambi presenti
                descrizione_completa = descrizione
                if dettagli:
                    if descrizione_completa:
                        descrizione_completa = f"{descrizione_completa} - {dettagli}"
                    else:
                        descrizione_completa = dettagli
                
                cursor.execute('''
                    INSERT INTO log_attivita (user_id, tipo_azione, descrizione, dati_azione)
                    VALUES (?, ?, ?, ?)
                ''', (user_id, tipo_azione, descrizione_completa, dati_azione))
                
                conn.commit()
                return True
        except Exception as e:
            # 🔒 FIX: Logging strutturato con fallback sicuro per compatibilità
            try:
                if hasattr(self, 'logger') and self.logger is not None:
                    if hasattr(self.logger, 'log_error'):
                        self.logger.log_error(
                            error=e,
                            user_id=user_id,
                            action=f"log_activity_{tipo_azione}",
                            context={
                                "tipo_azione": tipo_azione,
                                "descrizione": descrizione,
                                "dettagli": dettagli
                            }
                        )
                    elif hasattr(self.logger, 'error'):
                        self.logger.error(
                            f"Errore nel log attività: {e} | user_id={user_id} | tipo={tipo_azione}",
                            exc_info=True
                        )
                    else:
                        raise AttributeError("Logger non ha metodi di logging disponibili")
                else:
                    raise AttributeError("Logger non disponibile")
            except Exception as log_error:
                print(f"⚠️ Errore nel log attività: {e}")
                if "logger" not in str(log_error).lower():
                    print(f"⚠️ [FALLBACK] Errore anche nel logger: {log_error}")
            
            try:
                if hasattr(self, 'metrics') and self.metrics is not None:
                    if hasattr(self.metrics, 'increment'):
                        self.metrics.increment(
                            "log.failure.count",
                            labels={"error_type": type(e).__name__, "component": "log_activity"}
                        )
            except Exception as metric_error:
                try:
                    if hasattr(self, 'logger') and self.logger is not None:
                        if hasattr(self.logger, 'log_warning'):
                            self.logger.log_warning(
                                f"Impossibile registrare metrica errore logging: {metric_error}",
                                action="metrics_failure"
                            )
                        elif hasattr(self.logger, 'warning'):
                            self.logger.warning(f"Impossibile registrare metrica: {metric_error}")
                except:
                    pass
            
            return False
    
    def get_user_logs_for_supervisor(self, supervisor_id, limit=100):
        """
        Ottiene i log delle attività per un supervisore.
        Restituisce i log relativi al supervisore e agli operatori che ha creato.
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Utenti creati dal supervisore (operatori clinici + segreteria)
            cursor.execute('''
                SELECT id FROM utenti 
                WHERE creato_da = ? AND LOWER(TRIM(ruolo)) IN ('operatore', 'segreteria')
            ''', (supervisor_id,))
            operatori_ids = [row[0] for row in cursor.fetchall()]
            
            # Aggiungi anche l'ID del supervisore stesso
            user_ids = [supervisor_id] + operatori_ids
            
            if not user_ids:
                return []
            
            # Crea placeholders per la query IN
            placeholders = ','.join(['?'] * len(user_ids))
            
            cursor.execute(f'''
                SELECT l.*, u.username 
                FROM log_attivita l
                JOIN utenti u ON l.user_id = u.id
                WHERE l.user_id IN ({placeholders})
                ORDER BY l.data_azione DESC
                LIMIT ?
            ''', (*user_ids, limit))
            
            logs = cursor.fetchall()
            
            columns = ['id', 'user_id', 'tipo_azione', 'descrizione', 'dati_azione', 'data_azione', 'indirizzo_ip', 'username']
            return [dict(zip(columns, log)) for log in logs]
    
    # ============================================================================
    # GESTIONE FOOTER REPORT PERSONALIZZATO (NUOVO APPROCCIO)
    # ============================================================================
    
    def get_footer_report_utente(self, user_id):
        """Recupera il footer report personalizzato per un utente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT footer_report FROM utenti WHERE id = ?', (user_id,))
            result = cursor.fetchone()
            return result['footer_report'] if result and result['footer_report'] else None
    
    def salva_footer_report_utente(self, user_id, footer_text):
        """Salva il footer report personalizzato per un utente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            footer_clean = footer_text.strip() if footer_text else None
            cursor.execute('UPDATE utenti SET footer_report = ? WHERE id = ?', (footer_clean, user_id))
            conn.commit()
            return True
    
    # ============================================================================
    # GESTIONE API KEY GEMINI PER UTENTE
    # ============================================================================
    
    def salva_api_key_utente(self, user_id, api_key):
        """
        Salva l'API key Gemini per un utente (criptata con AES - Fernet).
        FASE 0: Sicurezza Critica - Crittografia AES invece di base64.
        """
        from core.crypto_manager import CryptoManager
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if api_key and api_key.strip():
                # Crittografia AES (Fernet) - FASE 0: Sicurezza Critica
                api_key_encrypted = CryptoManager.encrypt_api_key(api_key.strip())
                cursor.execute('UPDATE utenti SET gemini_api_key_encrypted = ? WHERE id = ?', 
                             (api_key_encrypted, user_id))
            else:
                # Rimuovi API key se vuota
                cursor.execute('UPDATE utenti SET gemini_api_key_encrypted = NULL WHERE id = ?', (user_id,))
            conn.commit()
            return True
    
    def get_api_key_utente(self, user_id):
        """
        Recupera l'API key Gemini per un utente (decrittografia AES - Fernet).
        FASE 0: Sicurezza Critica - Supporta retrocompatibilità con base64.
        """
        from core.crypto_manager import CryptoManager
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT gemini_api_key_encrypted FROM utenti WHERE id = ?', (user_id,))
            result = cursor.fetchone()
            if result:
                # Accedi al valore usando l'indice o il nome della colonna
                api_key_encrypted = result[0] if isinstance(result, tuple) else result['gemini_api_key_encrypted']
                if api_key_encrypted:
                    try:
                        # Decrittografia AES (Fernet) - FASE 0: Sicurezza Critica
                        # Supporta retrocompatibilità con base64 (vecchio sistema)
                        api_key = CryptoManager.decrypt_api_key(api_key_encrypted)
                        return api_key
                    except Exception as e:
                        print(f"⚠️ Errore decrittografia API key: {e}")
                        return None
            return None

    # ========================================================================
    # DETTATURA CLOUD (Google Cloud STT — opt-in APS)
    # ========================================================================

    @staticmethod
    def _row_value(row, index: int = 0, key: str | None = None, default=None):
        """
        Lettura sicura da sqlite3.Row / tuple / mapping.
        Con row_factory=Row, ``SELECT COALESCE(col, 0)`` NON espone la chiave ``col``
        (la chiave è l'espressione) → usare sempre l'indice, non row[key].
        """
        if row is None:
            return default
        try:
            return row[index]
        except (IndexError, KeyError, TypeError):
            pass
        if key:
            try:
                if hasattr(row, "keys") and key in row.keys():
                    return row[key]
            except (IndexError, KeyError, TypeError):
                pass
            try:
                return row.get(key, default)  # type: ignore[attr-defined]
            except Exception:
                pass
        return default

    def _ensure_dettatura_cloud_columns(self):
        """Colonne opt-in + contatori usage mensili (MVP quota). Idempotente."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA table_info(utenti)")
                cols = {row[1] for row in cursor.fetchall()}
                specs = (
                    ("dettatura_cloud_opt_in", "INTEGER DEFAULT 0"),
                    ("dettatura_cloud_chunks_mese", "INTEGER DEFAULT 0"),
                    ("dettatura_cloud_bytes_mese", "INTEGER DEFAULT 0"),
                    ("dettatura_cloud_usage_yyyymm", "TEXT"),
                )
                altered = False
                for col, decl in specs:
                    if col not in cols:
                        cursor.execute(f"ALTER TABLE utenti ADD COLUMN {col} {decl}")
                        altered = True
                if altered:
                    conn.commit()
        except Exception as e:
            self.logger.log_error(error=e, action="ensure_dettatura_cloud_columns")

    def get_dettatura_cloud_opt_in(self, user_id) -> bool:
        """True se l'utente ha attivato la dettatura cloud (quota mensile aggiuntiva)."""
        if not user_id:
            return False
        self._ensure_dettatura_cloud_columns()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT COALESCE(dettatura_cloud_opt_in, 0) AS dettatura_cloud_opt_in "
                    "FROM utenti WHERE id = ?",
                    (user_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return False
                val = self._row_value(
                    row, 0, key="dettatura_cloud_opt_in", default=0
                )
                return bool(int(val or 0))
        except (IndexError, KeyError):
            # Colonna/alias assente o Row senza chiave: fail-closed silenzioso
            return False
        except Exception as e:
            # "no such column" → riprova dopo ensure; altri errori → False senza bloccare UI
            msg = str(e).lower()
            if "no such column" in msg and "dettatura_cloud" in msg:
                try:
                    self._ensure_dettatura_cloud_columns()
                    with self.db.get_connection() as conn:
                        cursor = conn.cursor()
                        cursor.execute(
                            "SELECT COALESCE(dettatura_cloud_opt_in, 0) AS dettatura_cloud_opt_in "
                            "FROM utenti WHERE id = ?",
                            (user_id,),
                        )
                        row = cursor.fetchone()
                        if not row:
                            return False
                        val = self._row_value(
                            row, 0, key="dettatura_cloud_opt_in", default=0
                        )
                        return bool(int(val or 0))
                except Exception:
                    return False
            self.logger.log_error(
                error=e, action="get_dettatura_cloud_opt_in", user_id=user_id
            )
            return False

    def set_dettatura_cloud_opt_in(self, user_id, enabled: bool) -> bool:
        """Attiva/disattiva opt-in dettatura cloud (profilo utente o admin)."""
        if not user_id:
            return False
        self._ensure_dettatura_cloud_columns()
        flag = 1 if enabled else 0

        def _do_update() -> None:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE utenti SET dettatura_cloud_opt_in = ? WHERE id = ?",
                    (flag, user_id),
                )
                conn.commit()

        try:
            _do_update()
            return True
        except Exception as e:
            msg = str(e).lower()
            if "no such column" in msg and "dettatura_cloud" in msg:
                try:
                    self._ensure_dettatura_cloud_columns()
                    _do_update()
                    return True
                except Exception as e2:
                    self.logger.log_error(
                        error=e2, action="set_dettatura_cloud_opt_in", user_id=user_id
                    )
                    return False
            self.logger.log_error(
                error=e, action="set_dettatura_cloud_opt_in", user_id=user_id
            )
            return False

    def increment_dettatura_cloud_usage(
        self, user_id, *, chunks: int = 1, bytes_count: int = 0
    ) -> None:
        """Contatore leggero mensile (user_id + chunk/byte) per futura quota."""
        if not user_id:
            return
        self._ensure_dettatura_cloud_columns()
        from datetime import datetime as _dt

        yyyymm = _dt.now().strftime("%Y%m")
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT COALESCE(dettatura_cloud_chunks_mese, 0) AS chunks,
                           COALESCE(dettatura_cloud_bytes_mese, 0) AS bytes,
                           dettatura_cloud_usage_yyyymm AS yyyymm
                    FROM utenti WHERE id = ?
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return
                cur_chunks = int(self._row_value(row, 0, default=0) or 0)
                cur_bytes = int(self._row_value(row, 1, default=0) or 0)
                cur_month = str(self._row_value(row, 2, default="") or "").strip()
                if cur_month != yyyymm:
                    cur_chunks = 0
                    cur_bytes = 0
                cursor.execute(
                    """
                    UPDATE utenti SET
                        dettatura_cloud_chunks_mese = ?,
                        dettatura_cloud_bytes_mese = ?,
                        dettatura_cloud_usage_yyyymm = ?
                    WHERE id = ?
                    """,
                    (
                        cur_chunks + max(0, int(chunks or 0)),
                        cur_bytes + max(0, int(bytes_count or 0)),
                        yyyymm,
                        user_id,
                    ),
                )
                conn.commit()
        except Exception as e:
            self.logger.log_error(
                error=e, action="increment_dettatura_cloud_usage", user_id=user_id
            )

    def get_dettatura_cloud_usage(self, user_id) -> dict:
        """Riepilogo usage mese corrente (MVP)."""
        empty = {"yyyymm": "", "chunks": 0, "bytes": 0}
        if not user_id:
            return empty
        self._ensure_dettatura_cloud_columns()
        from datetime import datetime as _dt

        yyyymm = _dt.now().strftime("%Y%m")
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT COALESCE(dettatura_cloud_chunks_mese, 0) AS chunks,
                           COALESCE(dettatura_cloud_bytes_mese, 0) AS bytes,
                           dettatura_cloud_usage_yyyymm AS yyyymm
                    FROM utenti WHERE id = ?
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
                if not row:
                    return empty
                cur_month = str(self._row_value(row, 2, default="") or "").strip()
                if cur_month != yyyymm:
                    return {"yyyymm": yyyymm, "chunks": 0, "bytes": 0}
                return {
                    "yyyymm": yyyymm,
                    "chunks": int(self._row_value(row, 0, default=0) or 0),
                    "bytes": int(self._row_value(row, 1, default=0) or 0),
                }
        except (IndexError, KeyError):
            return empty
        except Exception as e:
            self.logger.log_error(
                error=e, action="get_dettatura_cloud_usage", user_id=user_id
            )
            return empty
   
    # GESTIONE CONTATTI REPORT (INDIRIZZI E TELEFONI PER FOOTER PDF) - DEPRECATA
    # ============================================================================
    # Mantenuti per retrocompatibilità, ma si consiglia di usare get_footer_report_utente/salva_footer_report_utente
    
    def get_contatti_report_utente(self, user_id):
        """Recupera i contatti report (indirizzi e telefoni) di un utente (DEPRECATO)"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, tipo, valore, ordine
                FROM utenti_contatti_report
                WHERE utente_id = ?
                ORDER BY tipo ASC, ordine ASC, id ASC
            ''', (user_id,))
            
            contatti = cursor.fetchall()
            columns = ['id', 'tipo', 'valore', 'ordine']
            result = [dict(zip(columns, contatto)) for contatto in contatti]
            return {
                'indirizzi': [c for c in result if c['tipo'] == 'indirizzo'],
                'telefoni': [c for c in result if c['tipo'] == 'telefono']
            }
    
    def salva_contatti_report_utente(self, user_id, contatti):
        """Salva i contatti report per un utente (DEPRECATO)
        
        contatti: dict con chiavi 'indirizzi' e 'telefoni', ciascuna lista di stringhe
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Elimina contatti esistenti
            cursor.execute('DELETE FROM utenti_contatti_report WHERE utente_id = ?', (user_id,))
            
            # Aggiungi nuovi contatti
            indirizzi = contatti.get('indirizzi', [])
            telefoni = contatti.get('telefoni', [])
            
            for idx, indirizzo in enumerate(indirizzi):
                if indirizzo and indirizzo.strip():
                    cursor.execute('''
                        INSERT INTO utenti_contatti_report (utente_id, tipo, valore, ordine)
                        VALUES (?, ?, ?, ?)
                    ''', (user_id, 'indirizzo', indirizzo.strip(), idx))
            
            for idx, telefono in enumerate(telefoni):
                if telefono and telefono.strip():
                    cursor.execute('''
                        INSERT INTO utenti_contatti_report (utente_id, tipo, valore, ordine)
                        VALUES (?, ?, ?, ?)
                    ''', (user_id, 'telefono', telefono.strip(), idx))
            
            conn.commit()
            return True
    
    # ============================================================================
    # GESTIONE CONTRATTI E DOCUMENTI LEGALI
    # ============================================================================
    
    def salva_contratto(self, user_id, tipo_documento, dati_compilati=None, stato=None, contratto_letto=False, contratto_accettato=False):
        """Salva o aggiorna un contratto per un utente.

        Se `stato` è omesso su un contratto esistente, lo stato corrente non viene modificato
        (evita di azzerare «Approvato» quando si aggiorna solo lettura/accettazione).
        """
        import json
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Verifica se esiste già un contratto di questo tipo per questo utente
            cursor.execute('''
                SELECT id FROM contratti 
                WHERE user_id = ? AND tipo_documento = ?
            ''', (user_id, tipo_documento))
            
            existing = cursor.fetchone()
            
            if existing:
                # Aggiorna contratto esistente
                updates = ["updated_at = CURRENT_TIMESTAMP"]
                params = []
                if stato is not None:
                    updates.insert(0, "stato = ?")
                    params.append(stato)
                
                if dati_compilati is not None:
                    updates.append("dati_compilati = ?")
                    params.append(json.dumps(dati_compilati))
                
                if contratto_letto:
                    updates.append("contratto_letto = 1")
                    updates.append("data_lettura = CURRENT_TIMESTAMP")
                
                # Gestisci accettazione: se True imposta, se False rimuovi
                if contratto_accettato:
                    updates.append("contratto_accettato = 1")
                    updates.append("data_accettazione = CURRENT_TIMESTAMP")
                else:
                    # Se contratto_accettato è False e il contratto esiste, rimuovi l'accettazione
                    # Verifica se era già accettato prima
                    cursor.execute('''
                        SELECT contratto_accettato FROM contratti 
                        WHERE id = ?
                    ''', (existing['id'],))
                    old_contratto = cursor.fetchone()
                    if old_contratto and old_contratto.get('contratto_accettato'):
                        updates.append("contratto_accettato = 0")
                        updates.append("data_accettazione = NULL")
                
                params.append(existing['id'])
                
                cursor.execute(f'''
                    UPDATE contratti 
                    SET {', '.join(updates)}
                    WHERE id = ?
                ''', params)
            else:
                # Crea nuovo contratto
                stato_nuovo = stato if stato is not None else "In compilazione"
                cursor.execute('''
                    INSERT INTO contratti (user_id, tipo_documento, stato, dati_compilati, contratto_letto, contratto_accettato, data_lettura, data_accettazione)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    user_id, tipo_documento, stato_nuovo,
                    json.dumps(dati_compilati) if dati_compilati else None,
                    1 if contratto_letto else 0,
                    1 if contratto_accettato else 0,
                    datetime.now().isoformat() if contratto_letto else None,
                    datetime.now().isoformat() if contratto_accettato else None
                ))
            
            conn.commit()
            return True
    
    def merge_dati_compilati_contratto(self, user_id, tipo_documento, merge_dict):
        """Aggiorna solo dati_compilati (merge JSON) senza toccare stato/accettazione."""
        import json
        if not merge_dict:
            return True
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                '''
                SELECT id, dati_compilati FROM contratti
                WHERE user_id = ? AND tipo_documento = ?
                ORDER BY id DESC LIMIT 1
                ''',
                (user_id, tipo_documento),
            )
            row = cursor.fetchone()
            if not row:
                return False
            base = {}
            if row['dati_compilati']:
                try:
                    base = json.loads(row['dati_compilati'])
                except Exception:
                    base = {}
            if not isinstance(base, dict):
                base = {}
            base.update(merge_dict)
            cursor.execute(
                '''
                UPDATE contratti SET dati_compilati = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                ''',
                (json.dumps(base), row['id']),
            )
            conn.commit()
            return True
    
    def salva_contratto_firmato(self, user_id, tipo_documento, file_path):
        """Salva il path del PDF firmato (path assoluto). Se non esiste riga contratto, la crea (UPDATE poteva aggiornare 0 righe)."""
        import os
        if file_path:
            file_path = os.path.normpath(os.path.abspath(file_path))
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE contratti 
                SET file_path_firmato = ?,
                    data_caricamento_firmato = CURRENT_TIMESTAMP,
                    stato = 'In attesa approvazione',
                    data_invio = CURRENT_TIMESTAMP,
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND tipo_documento = ?
            ''', (file_path, user_id, tipo_documento))
            if cursor.rowcount == 0:
                cursor.execute(
                    '''
                    INSERT INTO contratti (
                        user_id, tipo_documento, stato,
                        file_path_firmato, data_caricamento_firmato, data_invio,
                        contratto_letto, contratto_accettato,
                        updated_at
                    )
                    VALUES (?, ?, 'In attesa approvazione', ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, 1, CURRENT_TIMESTAMP)
                    ''',
                    (user_id, tipo_documento, file_path),
                )
            conn.commit()
            return True

    def segna_contratti_in_coda_approvazione_portale(self, user_id):
        """Dopo accettazione e firma su portale: Contratto e NDA in coda admin senza upload PDF."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            for tipo in ("contratto_co_sviluppo", "nda"):
                cursor.execute(
                    """
                    UPDATE contratti SET
                        stato = 'In attesa approvazione',
                        data_invio = COALESCE(data_invio, CURRENT_TIMESTAMP),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = ? AND tipo_documento = ?
                      AND contratto_accettato = 1
                      AND stato NOT IN ('Approvato', 'Rifiutato')
                    """,
                    (user_id, tipo),
                )
            conn.commit()
            return True

    def segna_nomina_in_attesa_da_portale(self, user_id):
        """Nomina: coda approvazione senza caricamento file (PDF scaricato dal portale)."""
        self.salva_contratto(
            user_id, "nomina_responsabile", stato="In attesa approvazione"
        )
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE contratti SET
                    data_invio = COALESCE(data_invio, CURRENT_TIMESTAMP),
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND tipo_documento = 'nomina_responsabile'
                  AND id = (
                      SELECT id FROM contratti
                      WHERE user_id = ? AND tipo_documento = 'nomina_responsabile'
                      ORDER BY id DESC LIMIT 1
                  )
                """,
                (user_id, user_id),
            )
            conn.commit()
        return True

    def approva_contratto(self, user_id, tipo_documento, note_admin=None):
        """Approva un contratto e aggiorna lo stato legale dell'utente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            # Verifica se è la prima approvazione (per registrare data_approvazione_preliminare)
            cursor.execute('''
                SELECT data_approvazione_preliminare FROM contratti 
                WHERE user_id = ? AND tipo_documento = ?
            ''', (user_id, tipo_documento))
            existing = cursor.fetchone()
            is_first_approval = not existing or not existing[0]

            # Contratto co-sviluppo e NDA: all'approvazione admin i flag lettura/accettazione devono
            # risultare coerenti (evita liste "Approvato" ma "non letto" dopo firma digitale / flussi misti).
            extra_lettura_sql = ""
            if tipo_documento in ("contratto_co_sviluppo", "nda"):
                extra_lettura_sql = """
                        , contratto_letto = 1
                        , contratto_accettato = 1
                        , data_lettura = COALESCE(data_lettura, CURRENT_TIMESTAMP)
                        , data_accettazione = COALESCE(data_accettazione, CURRENT_TIMESTAMP)"""

            # Aggiorna stato contratto
            if is_first_approval:
                # Prima approvazione: data_approvazione_preliminare (solo audit in DB; non vincola più sblocco)
                cursor.execute(
                    f'''
                    UPDATE contratti 
                    SET stato = 'Approvato',
                        data_approvazione = CURRENT_TIMESTAMP,
                        data_approvazione_preliminare = CURRENT_TIMESTAMP,
                        note_admin = ?,
                        updated_at = CURRENT_TIMESTAMP
                        {extra_lettura_sql}
                    WHERE user_id = ? AND tipo_documento = ?
                    ''',
                    (note_admin, user_id, tipo_documento),
                )
            else:
                # Approvazione successiva: non sovrascrivere data_approvazione_preliminare
                cursor.execute(
                    f'''
                    UPDATE contratti 
                    SET stato = 'Approvato',
                        data_approvazione = CURRENT_TIMESTAMP,
                        note_admin = ?,
                        updated_at = CURRENT_TIMESTAMP
                        {extra_lettura_sql}
                    WHERE user_id = ? AND tipo_documento = ?
                    ''',
                    (note_admin, user_id, tipo_documento),
                )

            conn.commit()

        # Dopo chiusura connessione: evita "database is locked" aprendo altre connessioni mentre la prima è attiva
        user_fase = self.get_user_fase_progetto(user_id)

        # FASE 1: verifica_documenti_fase1 + aggiornamento stato legale (usa proprie connessioni)
        if user_fase == 'Fase 1':
            documenti_ok, _ = self.verifica_documenti_fase1(user_id)
            if documenti_ok:
                self._aggiorna_user_status_legale_fase1(user_id)
        elif user_fase == 'Fase 2':
            self._ricomputa_user_status_legale_fase2(user_id)

        return True

    def _ricomputa_user_status_legale_fase2(self, user_id):
        """
        Allinea user_status_legale per Fase 2: Contratto, NDA, Nomina e Integrazione al registro (Art. 30)
        tutti Approvati → Approved.
        La firma su schermo e l’approvazione admin sostituiscono l’obbligo di invio PEC/cartaceo per lo sblocco.
        """
        if self.utente_segretaria_solo_anagrafica(user_id):
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?",
                    (user_id,),
                )
                conn.commit()
            return True
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            # Un documento Approvato per ciascun tipo (non solo COUNT(*) >= 3 su righe duplicate)
            cursor.execute(
                """
                SELECT COUNT(DISTINCT tipo_documento) FROM contratti
                WHERE user_id = ? AND tipo_documento IN (
                    'contratto_co_sviluppo', 'nda', 'nomina_responsabile', 'integrazione_registro'
                )
                  AND stato = 'Approvato'
                """,
                (user_id,),
            )
            tipi_approvati = cursor.fetchone()[0]
            if tipi_approvati < 4:
                cursor.execute(
                    """
                    UPDATE utenti SET user_status_legale = 'Pending' WHERE id = ?
                    """,
                    (user_id,),
                )
                conn.commit()
                return False

            cursor.execute(
                """
                UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?
                """,
                (user_id,),
            )
            conn.commit()
        return True

    def sync_user_status_legale_dashboard(self):
        """
        Ricalcola user_status_legale per ogni non-admin prima degli elenchi compliance
        (Fase 1 / Fase 2 in base ai documenti approvati).
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id FROM utenti WHERE ruolo != ?", ("admin",))
            ids = [r["id"] for r in cursor.fetchall()]
        for uid in ids:
            if self.utente_segretaria_solo_anagrafica(uid):
                with self.db.get_connection() as conn:
                    c2 = conn.cursor()
                    c2.execute(
                        "UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?",
                        (uid,),
                    )
                    conn.commit()
                self.get_user_status_legale(uid)
                continue
            fase = self.get_user_fase_progetto(uid)
            if fase == "Fase 1":
                self._aggiorna_user_status_legale_fase1(uid, quiet=True)
            elif fase == "Fase 2":
                self._ricomputa_user_status_legale_fase2(uid)
            self.get_user_status_legale(uid)

    def admin_allinea_lettura_accettazione_contratto(self, user_id, tipo_documento):
        """
        Ripara righe già Approvate con contratto_letto / contratto_accettato assenti (dati legacy o bug).
        Solo contratto_co_sviluppo e nda (stesso schema colonne).
        """
        if tipo_documento not in ("contratto_co_sviluppo", "nda"):
            return False
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE contratti
                SET contratto_letto = 1,
                    contratto_accettato = 1,
                    data_lettura = COALESCE(data_lettura, data_approvazione, CURRENT_TIMESTAMP),
                    data_accettazione = COALESCE(data_accettazione, data_approvazione, CURRENT_TIMESTAMP),
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND tipo_documento = ? AND stato = 'Approvato'
                """,
                (user_id, tipo_documento),
            )
            conn.commit()
            return cursor.rowcount > 0

    def admin_allinea_lettura_accettazione_fase1(self, user_id):
        """Allinea Contratto + NDA per l'utente, solo dove già Approvato e flag mancanti."""
        ok = False
        for tipo in ("contratto_co_sviluppo", "nda"):
            if self.admin_allinea_lettura_accettazione_contratto(user_id, tipo):
                ok = True
        return ok

    def rifiuta_contratto(self, user_id, tipo_documento, note_admin=None):
        """Rifiuta un contratto"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                UPDATE contratti 
                SET stato = 'Rifiutato',
                    data_rifiuto = CURRENT_TIMESTAMP,
                    note_admin = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND tipo_documento = ?
            ''', (note_admin, user_id, tipo_documento))
            
            # Reset user_status_legale se contratto rifiutato
            cursor.execute('''
                UPDATE utenti 
                SET user_status_legale = 'Pending'
                WHERE id = ?
            ''', (user_id,))
            
            conn.commit()
            return True

    @staticmethod
    def _pick_contratto_row_corrente(contratti_list, tipo_documento):
        """Allineato a Gestione utenti: riga con PDF se c'è, altrimenti id massimo."""
        matches = [c for c in (contratti_list or []) if c.get("tipo_documento") == tipo_documento]
        if not matches:
            return None
        with_file = [c for c in matches if c.get("file_path_firmato")]
        pool = with_file if with_file else matches
        return max(pool, key=lambda c: (c.get("id") or 0))

    @staticmethod
    def _append_nota_richiesta_nuova_firma(existing_note, extra_admin_note):
        stamp = datetime.now().isoformat(timespec="seconds")
        line = f"[Richiesta nuova firma {stamp}]"
        if extra_admin_note and str(extra_admin_note).strip():
            line += f" {str(extra_admin_note).strip()}"
        base = (existing_note or "").strip()
        return f"{base}\n{line}".strip() if base else line

    def admin_richiedi_nuova_firma(self, user_id, tipo_documento, nota_admin=None):
        """
        Azzera PDF in archivio e firma in dati_compilati; stato -> In compilazione.
        Consentito solo se la riga corrente è In attesa approvazione o Rifiutato.
        L'utente rivede il riquadro firma nel profilo (accettazione resta se già salvata).
        """
        import json
        if tipo_documento not in ("contratto_co_sviluppo", "nda"):
            return False, "Tipo documento non supportato."
        contratti = self.get_contratti_utente(user_id)
        row = self._pick_contratto_row_corrente(contratti, tipo_documento)
        if not row:
            return False, f"Nessuna riga {tipo_documento} per questo utente."
        stato = (row.get("stato") or "").strip()
        if stato not in ("In attesa approvazione", "Rifiutato"):
            return False, f"Stato «{stato}»: richiedi nuova firma solo da «In attesa approvazione» o «Rifiutato»."
        rid = row.get("id")
        if not rid:
            return False, "Riga contratto senza id."
        new_json = None
        raw = row.get("dati_compilati")
        if raw:
            try:
                d = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except Exception:
                d = {}
            if isinstance(d, dict):
                for k in ("firma_su_schermo_png_b64", "firma_su_schermo_data_iso", "firma_testuale"):
                    d.pop(k, None)
                new_json = json.dumps(d) if d else None
        merged_note = self._append_nota_richiesta_nuova_firma(row.get("note_admin"), nota_admin)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE contratti SET
                    file_path_firmato = NULL,
                    data_caricamento_firmato = NULL,
                    data_invio = NULL,
                    data_rifiuto = NULL,
                    stato = 'In compilazione',
                    dati_compilati = ?,
                    note_admin = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (new_json, merged_note, rid),
            )
            conn.commit()
            if cursor.rowcount == 0:
                return False, "Aggiornamento non eseguito."
        return True, "OK"

    def admin_richiedi_nuova_firma_contratto_e_nda(self, user_id, nota_admin=None):
        """Ripristina firma per Contratto e NDA dove lo stato consente (una o entrambe le righe)."""
        done = []
        errs = []
        for tipo in ("contratto_co_sviluppo", "nda"):
            ok, msg = self.admin_richiedi_nuova_firma(user_id, tipo, nota_admin)
            if ok:
                done.append(self.label_tipo_documento_approvazione(tipo))
            elif msg and "Nessuna riga" in msg:
                continue
            else:
                errs.append(msg)
        if done:
            return True, "Ripristinata possibilità di firma per: " + ", ".join(done)
        return False, (errs[0] if errs else "Nessun Contratto/NDA in stato attesa o rifiutato da ripristinare.")
    
    def get_contratti_utente(self, user_id):
        """Recupera tutti i contratti di un utente"""
        import json
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT * FROM contratti 
                WHERE user_id = ?
                ORDER BY created_at DESC
            ''', (user_id,))
            
            contratti = []
            for row in cursor.fetchall():
                contratto = dict(row)
                if contratto.get('dati_compilati'):
                    try:
                        contratto['dati_compilati'] = json.loads(contratto['dati_compilati'])
                    except:
                        pass
                contratti.append(contratto)
            
            return contratti

    def invia_messaggio_feedback_admin(self, dest_user_id, titolo, testo, admin_user_id):
        """Solo un utente con ruolo admin può inviare. Messaggio visibile al destinatario nel profilo."""
        titolo = (titolo or "").strip()
        if not dest_user_id or not titolo:
            return False
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT ruolo FROM utenti WHERE id = ?", (admin_user_id,))
            adm = cursor.fetchone()
            if not adm or (adm["ruolo"] or "").strip() != "admin":
                return False
            cursor.execute("SELECT id FROM utenti WHERE id = ?", (dest_user_id,))
            if not cursor.fetchone():
                return False
            cursor.execute(
                """
                INSERT INTO messaggi_feedback_admin (user_id_destinatario, titolo, testo, creato_da)
                VALUES (?, ?, ?, ?)
                """,
                (dest_user_id, titolo[:500], (testo or "")[:20000], admin_user_id),
            )
            conn.commit()
        return True

    def get_messaggi_feedback_admin_per_utente(self, user_id, limit=50):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT m.id, m.titolo, m.testo, m.data_creazione, m.letto, m.creato_da,
                       u.username AS admin_username
                FROM messaggi_feedback_admin m
                LEFT JOIN utenti u ON u.id = m.creato_da
                WHERE m.user_id_destinatario = ?
                ORDER BY m.data_creazione DESC
                LIMIT ?
                """,
                (user_id, limit),
            )
            return [dict(r) for r in cursor.fetchall()]

    def get_messaggi_feedback_admin_cronologia_inviati_da(self, admin_user_id, limit=40):
        """Messaggi inviati da questo admin (per tracciamento in dashboard compliance)."""
        if not admin_user_id:
            return []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT m.id, m.titolo, m.testo, m.data_creazione, m.letto, m.data_lettura,
                       m.user_id_destinatario,
                       u.username AS dest_username, u.email AS dest_email
                FROM messaggi_feedback_admin m
                LEFT JOIN utenti u ON u.id = m.user_id_destinatario
                WHERE m.creato_da = ?
                ORDER BY m.data_creazione DESC
                LIMIT ?
                """,
                (int(admin_user_id), int(limit)),
            )
            return [dict(r) for r in cursor.fetchall()]

    def conta_messaggi_feedback_admin_non_letti(self, user_id):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT COUNT(*) FROM messaggi_feedback_admin
                WHERE user_id_destinatario = ? AND IFNULL(letto, 0) = 0
                """,
                (user_id,),
            )
            return int(cursor.fetchone()[0])

    def marca_feedback_admin_letti_tutti(self, user_id):
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE messaggi_feedback_admin
                SET letto = 1, data_lettura = CURRENT_TIMESTAMP
                WHERE user_id_destinatario = ? AND IFNULL(letto, 0) = 0
                """,
                (user_id,),
            )
            conn.commit()
            return cursor.rowcount

    def elimina_messaggio_feedback_admin(self, msg_id, user_id) -> bool:
        """Il destinatario può cancellare un proprio messaggio dalla bacheca."""
        if not msg_id or not user_id:
            return False
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    DELETE FROM messaggi_feedback_admin
                    WHERE id = ? AND user_id_destinatario = ?
                    """,
                    (int(msg_id), int(user_id)),
                )
                conn.commit()
                return cursor.rowcount > 0
        except Exception as e:
            self.logger.log_error(
                error=e, action="elimina_messaggio_feedback_admin", user_id=user_id
            )
            return False

    def elimina_messaggi_feedback_admin_letti(self, user_id) -> int:
        """Cancella dallo storico i messaggi già letti del destinatario."""
        if not user_id:
            return 0
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    DELETE FROM messaggi_feedback_admin
                    WHERE user_id_destinatario = ? AND IFNULL(letto, 0) = 1
                    """,
                    (int(user_id),),
                )
                conn.commit()
                return int(cursor.rowcount or 0)
        except Exception as e:
            self.logger.log_error(
                error=e, action="elimina_messaggi_feedback_admin_letti", user_id=user_id
            )
            return 0

    @staticmethod
    def label_tipo_documento_approvazione(tipo_documento):
        """Etichetta leggibile per notifiche admin / elenchi in attesa."""
        m = {
            "contratto_co_sviluppo": "Contratto co-sviluppo",
            "nda": "NDA",
            "nomina_responsabile": "Nomina incaricato",
            "integrazione_registro": "Integrazione al registro",
            "dichiarazione_collaboratore": "Dichiarazione collaboratore",
        }
        return m.get(tipo_documento, tipo_documento or "Documento")
    
    def get_contratti_pending(self):
        """
        Contratti in attesa di approvazione (per admin).

        Conta solo la **versione corrente** per coppia (user_id, tipo_documento): riga con id massimo.
        Così bozze/duplicati storici ancora «In attesa» non gonfiano il numero rispetto a Gestione utenti.
        Esclude utenti con ruolo admin.
        """
        import json
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT c.*, u.username, u.email, u.nome, u.cognome
                FROM contratti c
                JOIN utenti u ON c.user_id = u.id
                WHERE c.stato = 'In attesa approvazione'
                  AND u.ruolo != 'admin'
                  AND c.id = (
                      SELECT MAX(c2.id) FROM contratti c2
                      WHERE c2.user_id = c.user_id AND c2.tipo_documento = c.tipo_documento
                  )
                ORDER BY c.data_invio DESC
            ''')
            
            contratti = []
            for row in cursor.fetchall():
                contratto = dict(row)
                if contratto.get('dati_compilati'):
                    try:
                        contratto['dati_compilati'] = json.loads(contratto['dati_compilati'])
                    except:
                        pass
                contratti.append(contratto)
            
            return contratti
    
    def get_user_status_legale(self, user_id):
        """Recupera lo stato legale di un utente (nessun blocco da countdown PEC/cartaceo: firma su schermo + approvazione)."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT user_status_legale FROM utenti WHERE id = ?', (user_id,))
            result = cursor.fetchone()
            return result['user_status_legale'] if result and result['user_status_legale'] else 'Pending'

    def utente_segretaria_solo_anagrafica(self, user_id):
        """
        Segreteria: operatore con accesso esclusivo all'App Anagrafica (no Clinica).
        Non partecipa alla ricerca: esente da Contratto/NDA/dichiarazione e da pacchetto Fase 2.
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT ruolo, COALESCE(app_access, 'clinica') AS app_access
                FROM utenti WHERE id = ?
                """,
                (user_id,),
            )
            row = cursor.fetchone()
        if not row:
            return False
        from core.segreteria_terapista import is_utente_segretaria_solo_anagrafica

        return is_utente_segretaria_solo_anagrafica(row["ruolo"], row["app_access"])

    def allinea_stato_legale_se_segretaria(self, user_id):
        """Imposta Approved per profili segreteria (solo App Anagrafica), senza contratti ricerca."""
        if not self.utente_segretaria_solo_anagrafica(user_id):
            return
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?",
                (user_id,),
            )
            conn.commit()
    
    def verifica_documenti_fase1(self, user_id):
        """
        Verifica se l'utente ha completato e fatto approvare i documenti necessari per la Fase 1.
        Documenti richiesti: NDA, Contratto Co-Sviluppo e Dichiarazione di collaborazione (firma).
        Restituisce: (tutti_approvati: bool, documenti_mancanti: list)

        Usa l'ultima riga **Approvata** per tipo (non il massimo id globale): una bozza successiva
        non deve invalidare un contratto/NDA già approvati.
        """
        if self.utente_segretaria_solo_anagrafica(user_id):
            return True, []
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Verifica NDA
            cursor.execute('''
                SELECT stato FROM contratti 
                WHERE user_id = ? AND tipo_documento = 'nda' AND stato = 'Approvato'
                ORDER BY id DESC LIMIT 1
            ''', (user_id,))
            nda = cursor.fetchone()
            nda_approvato = nda is not None
            
            # Verifica Contratto Co-Sviluppo
            cursor.execute('''
                SELECT stato FROM contratti 
                WHERE user_id = ? AND tipo_documento = 'contratto_co_sviluppo' AND stato = 'Approvato'
                ORDER BY id DESC LIMIT 1
            ''', (user_id,))
            contratto = cursor.fetchone()
            contratto_approvato = contratto is not None
            
            # Dichiarazione di collaborazione (registrata dall'utente con firma testuale; stato Approvato al salvataggio)
            cursor.execute('''
                SELECT stato, contratto_accettato FROM contratti 
                WHERE user_id = ? AND tipo_documento = 'dichiarazione_collaboratore' AND stato = 'Approvato'
                ORDER BY id DESC LIMIT 1
            ''', (user_id,))
            dich = cursor.fetchone()
            dich_ok = bool(
                dich and dich['contratto_accettato']
            )
            
            documenti_mancanti = []
            if not nda_approvato:
                documenti_mancanti.append('NDA (Accordo di Riservatezza)')
            if not contratto_approvato:
                documenti_mancanti.append('Contratto di Co-Sviluppo')
            if not dich_ok:
                documenti_mancanti.append('Dichiarazione di collaborazione al progetto (con firma)')
            
            tutti_approvati = nda_approvato and contratto_approvato and dich_ok
            
            return tutti_approvati, documenti_mancanti
    
    def _aggiorna_user_status_legale_fase1(self, user_id, quiet=False):
        """
        Aggiorna automaticamente user_status_legale a 'Approved' per utenti Fase 1
        quando hanno NDA + Contratto approvati.
        Viene chiamato quando i documenti Fase 1 sono completati.
        """
        # verifica_documenti_fase1 apre già una connessione: non annidarla dentro un altro with
        # (evita RuntimeError: generator didn't stop after throw() con @contextmanager).
        documenti_ok, documenti_mancanti = self.verifica_documenti_fase1(user_id)

        if not documenti_ok:
            if not quiet:
                print(f"⚠️ Fase 1: Documenti non completi per user_id={user_id}: {documenti_mancanti}")
            return False

        if not quiet:
            print(f"✅ Fase 1: Documenti OK per user_id={user_id}, aggiorno user_status_legale a 'Approved'")

        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE utenti SET user_status_legale = 'Approved' WHERE id = ?
                """,
                (user_id,),
            )
            conn.commit()
            if not quiet:
                print(f"✅ Fase 1: user_status_legale aggiornato a 'Approved' per user_id={user_id}")
            return True

    # ------------------------------------------------------------------
    # PERIODO DI GRAZIA 15 GIORNI (CONTRATTO CO-SVILUPPO)
    # ------------------------------------------------------------------

    def _verifica_countdown_15gg(self, user_id):
        """Deprecato: non più usato. L’obbligo PEC/cartaceo per lo sblocco è stato rimosso (firma su schermo)."""
        return

    def get_fase_2_globale(self):
        """Recupera lo stato globale della Fase 2 (abilitata/disabilitata)"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT valore FROM configurazione_sistema WHERE chiave = ?', ('fase_2_globale',))
            result = cursor.fetchone()
            if result:
                return result['valore'] == '1'
            return False  # Default: Fase 2 disabilitata se chiave assente
    
    def set_fase_2_globale(self, abilitata, admin_user_id):
        """Imposta lo stato globale della Fase 2 (solo admin) e avvisa gli utenti in bacheca."""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            valore = '1' if abilitata else '0'
            cursor.execute('''
                INSERT OR REPLACE INTO configurazione_sistema 
                (chiave, valore, descrizione, aggiornato_da, data_aggiornamento)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', ('fase_2_globale', valore, 
                  'Controllo globale Fase 2: 0=disabilitata, 1=abilitata', admin_user_id))
            conn.commit()

        # Comunicazione: tutti gli account non-admin
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id FROM utenti WHERE ruolo != 'admin' AND attivo = 1"
                )
                dests = [r["id"] if hasattr(r, "keys") else r[0] for r in cursor.fetchall()]
            if abilitata:
                titolo = "Fase 2 disponibile sulla piattaforma"
                testo = (
                    "L’amministratore ha **abilitato la Fase 2** (validazione clinica) a livello di progetto.\n\n"
                    "Questo **non** cambia automaticamente la tua fase personale: "
                    "resti in Fase 1 finché l’admin non assegna la Fase 2 al tuo account.\n\n"
                    "Quando il tuo profilo passerà in Fase 2 ti arriverà un messaggio dedicato "
                    "con i documenti da completare (Nomina, Integrazione Art. 30)."
                )
            else:
                titolo = "Fase 2 disabilitata sulla piattaforma"
                testo = (
                    "L’amministratore ha **disabilitato la Fase 2** a livello di progetto. "
                    "Le operazioni restano in logica **Fase 1 (sandbox)** finché non verrà riabilitata."
                )
            for uid in dests:
                try:
                    self.invia_messaggio_feedback_admin(uid, titolo, testo, admin_user_id)
                except Exception:
                    pass
        except Exception as e:
            self.logger.log_error(error=e, action="notify_fase_2_globale")
        return True
    
    def get_user_fase_progetto(self, user_id):
        """Recupera la fase progetto di un utente"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT fase_progetto FROM utenti WHERE id = ?', (user_id,))
            result = cursor.fetchone()
            if result and result['fase_progetto'] and result['fase_progetto'].strip():
                return result['fase_progetto'].strip()
            # Se la fase non è impostata, imposta default e salva (solo admin imposta Fase 2 ufficiale per utente)
            try:
                cursor.execute('UPDATE utenti SET fase_progetto = ? WHERE id = ?', ('Fase 1', user_id))
                conn.commit()
            except Exception as e:
                self.logger.log_error(error=e, action='set_default_fase', user_id=user_id)
            return 'Fase 1'
    
    def set_user_fase_progetto(self, user_id, fase_progetto, admin_user_id=None):
        """
        Imposta la fase progetto di un utente (solo admin).
        Se cambia rispetto al valore precedente e c'è admin_user_id, invia messaggio in profilo.
        """
        nuova = (fase_progetto or "").strip()
        if nuova not in ("Fase 1", "Fase 2"):
            return False
        precedente = self.get_user_fase_progetto(user_id)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE utenti SET fase_progetto = ? WHERE id = ?",
                (nuova, user_id),
            )
            conn.commit()
        if admin_user_id and precedente != nuova:
            try:
                if nuova == "Fase 2":
                    titolo = "Il tuo account è passato a Fase 2"
                    testo = (
                        "L’amministratore ha impostato il tuo profilo su **Fase 2** "
                        "(validazione clinica / ricerca con dati reali).\n\n"
                        "**Cosa fare ora**\n"
                        "1. Apri **Il Mio Profilo → Documenti**\n"
                        "2. Completa **Nomina** e **Integrazione al Registro (Art. 30)** "
                        "oltre a Contratto e NDA già in uso\n"
                        "3. Per i partecipanti **reali**, registra il consenso in App Anagrafica / Clinica\n\n"
                        "**Finché i documenti non sono completi e approvati restano bloccati:**\n"
                        "- la **dashboard clinica** del paziente (colloqui e percorso di cura)\n"
                        "- **analisi AI** / salva e analizza sul colloquio\n"
                        "- **registrazione di partecipanti reali** (dati clinici + consenso Fase 2)\n\n"
                        "Puoi comunque aprire il profilo e completare i documenti in **Contratto e GDPR**."
                    )
                else:
                    titolo = "Il tuo account è tornato a Fase 1"
                    testo = (
                        "L’amministratore ha impostato il tuo profilo su **Fase 1 (sandbox)**. "
                        "Operi di nuovo in ambiente demo con dati sintetici; "
                        "la dichiarazione di collaborazione sandbox può essere richiesta di nuovo."
                    )
                self.invia_messaggio_feedback_admin(user_id, titolo, testo, admin_user_id)
            except Exception as e:
                self.logger.log_error(error=e, action="notify_user_fase_progetto", user_id=user_id)
        return True

    def _ensure_product_tier_column(self):
        """Crea la colonna product_tier se manca (installazioni già avviate)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA table_info(utenti)")
                cols = {row[1] for row in cursor.fetchall()}
                if "product_tier" not in cols:
                    cursor.execute("ALTER TABLE utenti ADD COLUMN product_tier TEXT")
                    conn.commit()
        except Exception as e:
            self.logger.log_error(error=e, action="ensure_product_tier_column")

    def _ensure_cartella_prescrizione_template_column(self):
        """Crea la colonna cartella_prescrizione_template se manca."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA table_info(utenti)")
                cols = {row[1] for row in cursor.fetchall()}
                if "cartella_prescrizione_template" not in cols:
                    cursor.execute(
                        "ALTER TABLE utenti ADD COLUMN cartella_prescrizione_template TEXT"
                    )
                    conn.commit()
        except Exception as e:
            self.logger.log_error(
                error=e, action="ensure_cartella_prescrizione_template_column"
            )

    def _ensure_profilo_professionale_columns(self):
        """Titolo professionale, ordine di iscrizione e numero iscrizione."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA table_info(utenti)")
                cols = {row[1] for row in cursor.fetchall()}
                for col in (
                    "titolo_professionale",
                    "ordine_professionale",
                    "numero_iscrizione_ordine",
                ):
                    if col not in cols:
                        cursor.execute(f"ALTER TABLE utenti ADD COLUMN {col} TEXT")
                conn.commit()
        except Exception as e:
            self.logger.log_error(
                error=e, action="ensure_profilo_professionale_columns"
            )

    def _ensure_firma_master_columns(self):
        """Firma grafica master (PNG base64) riusabile sui documenti con consenso esplicito."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("PRAGMA table_info(utenti)")
                cols = {row[1] for row in cursor.fetchall()}
                for col in (
                    "firma_master_png_b64",
                    "firma_master_testuale",
                    "firma_master_data_iso",
                ):
                    if col not in cols:
                        cursor.execute(f"ALTER TABLE utenti ADD COLUMN {col} TEXT")
                conn.commit()
        except Exception as e:
            self.logger.log_error(error=e, action="ensure_firma_master_columns")

    def salva_firma_master_utente(self, user_id, firma_png: bytes, firma_testuale: str = "") -> bool:
        """Registra la firma grafica master dell'utente (riuso documenti successivi)."""
        import base64
        from datetime import datetime

        if not user_id or not firma_png:
            return False
        if len(firma_png) < 24 or firma_png[:4] != b"\x89PNG":
            return False
        self._ensure_firma_master_columns()
        b64 = base64.b64encode(firma_png).decode("ascii")
        ft = (firma_testuale or "").strip()
        iso = datetime.now().isoformat()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE utenti
                    SET firma_master_png_b64 = ?,
                        firma_master_testuale = ?,
                        firma_master_data_iso = ?
                    WHERE id = ?
                    """,
                    (b64, ft or None, iso, user_id),
                )
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action="salva_firma_master_utente")
            return False

    def get_firma_master_utente(self, user_id):
        """
        Restituisce dict con png_bytes, b64, testuale, data_iso oppure None.
        """
        import base64

        if not user_id:
            return None
        self._ensure_firma_master_columns()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    SELECT firma_master_png_b64, firma_master_testuale, firma_master_data_iso
                    FROM utenti WHERE id = ?
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
            if not row:
                return None
            if isinstance(row, dict) or hasattr(row, "keys"):
                b64 = row["firma_master_png_b64"]
                testuale = row["firma_master_testuale"]
                data_iso = row["firma_master_data_iso"]
            else:
                b64, testuale, data_iso = row[0], row[1], row[2]
            if not b64 or not str(b64).strip():
                return None
            try:
                raw = base64.b64decode(str(b64).strip())
            except Exception:
                return None
            if len(raw) < 24 or raw[:4] != b"\x89PNG":
                return None
            return {
                "png_bytes": raw,
                "b64": str(b64).strip(),
                "testuale": (testuale or "").strip(),
                "data_iso": data_iso,
            }
        except Exception as e:
            self.logger.log_error(error=e, action="get_firma_master_utente")
            return None

    def rimuovi_firma_master_utente(self, user_id) -> bool:
        """Cancella la firma master dal profilo."""
        if not user_id:
            return False
        self._ensure_firma_master_columns()
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    UPDATE utenti
                    SET firma_master_png_b64 = NULL,
                        firma_master_testuale = NULL,
                        firma_master_data_iso = NULL
                    WHERE id = ?
                    """,
                    (user_id,),
                )
                conn.commit()
            return True
        except Exception as e:
            self.logger.log_error(error=e, action="rimuovi_firma_master_utente")
            return False

    def get_user_product_tier(self, user_id):
        """Piano commerciale esplicito (base/studio/completa) o None se non impostato."""
        self._ensure_product_tier_column()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT product_tier FROM utenti WHERE id = ?', (user_id,))
            result = cursor.fetchone()
            if not result:
                return None
            raw = result['product_tier'] if isinstance(result, dict) or hasattr(result, 'keys') else result[0]
            if raw is None:
                return None
            s = str(raw).strip()
            return s or None

    def set_user_product_tier(self, user_id, product_tier, *, modificato_da=None):
        """
        Imposta il piano commerciale (flag Base/Studio/Completa).
        ``product_tier=None`` o stringa vuota rimuove il flag (torna al fallback Completa).
        """
        from core.product_entitlements import TIER_ORDER, normalize_tier

        self._ensure_product_tier_column()
        if product_tier is None or str(product_tier).strip() == "":
            value = None
        else:
            value = normalize_tier(product_tier)
            if value not in TIER_ORDER:
                raise ValueError(f"product_tier non valido: {product_tier}")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE utenti SET product_tier = ? WHERE id = ?', (value, user_id))
            conn.commit()
        self.logger.log_action(
            message=f"product_tier aggiornato a {value!r}",
            action='set_product_tier',
            user_id=modificato_da or user_id,
            details={'target_user_id': user_id, 'product_tier': value},
        )
        return True

    def _ensure_richieste_piano_table(self):
        """Richieste di cambio piano (in attesa di approvazione admin)."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS richieste_piano_abbonamento (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        piano_da TEXT,
                        piano_a TEXT NOT NULL,
                        nota TEXT,
                        stato TEXT NOT NULL DEFAULT 'in_attesa',
                        data_richiesta TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                        FOREIGN KEY (user_id) REFERENCES utenti(id)
                    )
                    """
                )
                conn.commit()
        except Exception as e:
            self.logger.log_error(error=e, action="ensure_richieste_piano_table")

    def _ensure_inbox_admin_table(self):
        """Messaggi / richieste dagli utenti verso l'amministratore."""
        try:
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS messaggi_inbox_admin (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        titolo TEXT NOT NULL,
                        testo TEXT,
                        tipo TEXT NOT NULL DEFAULT 'generico',
                        meta_json TEXT,
                        letto INTEGER NOT NULL DEFAULT 0,
                        data_creazione TEXT NOT NULL DEFAULT (datetime('now','localtime')),
                        data_lettura TEXT,
                        FOREIGN KEY (user_id) REFERENCES utenti(id) ON DELETE CASCADE
                    )
                    """
                )
                cursor.execute(
                    "CREATE INDEX IF NOT EXISTS idx_inbox_admin_letto "
                    "ON messaggi_inbox_admin(letto, data_creazione)"
                )
                conn.commit()
        except Exception as e:
            self.logger.log_error(error=e, action="ensure_inbox_admin_table")

    def invia_messaggio_a_admin(
        self, user_id, titolo, testo, *, tipo: str = "generico", meta: dict = None
    ):
        """Utente → casella amministratore."""
        import json

        titolo = (titolo or "").strip()
        if not user_id or not titolo:
            return False
        self._ensure_inbox_admin_table()
        meta_s = None
        if meta:
            try:
                meta_s = json.dumps(meta, ensure_ascii=False)
            except Exception:
                meta_s = str(meta)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO messaggi_inbox_admin
                    (user_id, titolo, testo, tipo, meta_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    titolo[:500],
                    (testo or "")[:20000],
                    (tipo or "generico")[:80],
                    meta_s,
                ),
            )
            conn.commit()
        return True

    def get_messaggi_inbox_admin(self, *, limit: int = 40, solo_non_letti: bool = False):
        self._ensure_inbox_admin_table()
        try:
            self.sync_inbox_from_richieste_piano()
        except Exception as e:
            self.logger.log_error(error=e, action="sync_inbox_before_get")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if solo_non_letti:
                cursor.execute(
                    """
                    SELECT m.id, m.user_id, m.titolo, m.testo, m.tipo, m.meta_json,
                           m.letto, m.data_creazione, m.data_lettura, u.username, u.email
                    FROM messaggi_inbox_admin m
                    LEFT JOIN utenti u ON u.id = m.user_id
                    WHERE m.letto = 0
                    ORDER BY m.data_creazione DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                )
            else:
                cursor.execute(
                    """
                    SELECT m.id, m.user_id, m.titolo, m.testo, m.tipo, m.meta_json,
                           m.letto, m.data_creazione, m.data_lettura, u.username, u.email
                    FROM messaggi_inbox_admin m
                    LEFT JOIN utenti u ON u.id = m.user_id
                    ORDER BY m.letto ASC, m.data_creazione DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                )
            rows = cursor.fetchall()
            out = []
            for row in rows:
                if isinstance(row, dict) or hasattr(row, "keys"):
                    out.append(dict(row))
                else:
                    out.append(
                        {
                            "id": row[0],
                            "user_id": row[1],
                            "titolo": row[2],
                            "testo": row[3],
                            "tipo": row[4],
                            "meta_json": row[5],
                            "letto": row[6],
                            "data_creazione": row[7],
                            "data_lettura": row[8],
                            "username": row[9] if len(row) > 9 else None,
                            "email": row[10] if len(row) > 10 else None,
                        }
                    )
            return out

    def sync_inbox_from_richieste_piano(self) -> int:
        """
        Allinea la casella admin alle richieste piano in_attesa.
        Se una richiesta esiste ma manca il messaggio inbox (bug/legacy), lo crea.
        Ritorna quanti messaggi sono stati creati.
        """
        import json

        from core.product_entitlements import (
            COMMERCIAL_LABELS,
            commercial_label,
            commercial_price_eur,
        )

        self._ensure_inbox_admin_table()
        self._ensure_richieste_piano_table()
        pending = self.get_richieste_piano_abbonamento(limit=100, solo_in_attesa=True)
        if not pending:
            return 0

        existing_ids = set()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT meta_json FROM messaggi_inbox_admin
                WHERE tipo = 'richiesta_piano'
                ORDER BY id DESC
                LIMIT 400
                """
            )
            for row in cursor.fetchall():
                raw = (
                    row["meta_json"]
                    if isinstance(row, dict) or hasattr(row, "keys")
                    else row[0]
                )
                if not raw:
                    continue
                try:
                    meta = json.loads(raw) if isinstance(raw, str) else (raw or {})
                except Exception:
                    continue
                rid = meta.get("richiesta_id")
                if rid is not None:
                    try:
                        existing_ids.add(int(rid))
                    except (TypeError, ValueError):
                        pass

        creati = 0
        for r in pending:
            rid = r.get("id")
            uid = r.get("user_id")
            if not rid or not uid:
                continue
            try:
                rid_i = int(rid)
            except (TypeError, ValueError):
                continue
            if rid_i in existing_ids:
                continue
            piano_da = r.get("piano_da") or ""
            piano_a = r.get("piano_a") or ""
            da_lbl = commercial_label(piano_da) if piano_da else "—"
            a_lbl = COMMERCIAL_LABELS.get(piano_a, piano_a)
            username = (r.get("username") or "").strip() or f"id {uid}"
            risposte = {}
            nota = r.get("nota")
            if nota:
                try:
                    risposte = (
                        json.loads(nota)
                        if isinstance(nota, str) and nota.strip().startswith("{")
                        else {"dettaglio": nota}
                    )
                except Exception:
                    risposte = {"dettaglio": str(nota)}
            testo = (
                f"**Utente:** @{username}\n"
                f"**Richiesta piano:** {da_lbl} → **{a_lbl}** "
                f"({commercial_price_eur(piano_a)} €/mese IVA esclusa)\n\n"
                "_Messaggio ripristinato automaticamente dalla coda richieste._"
            )
            if self.invia_messaggio_a_admin(
                uid,
                f"Richiesta piano: {da_lbl} → {a_lbl}",
                testo,
                tipo="richiesta_piano",
                meta={
                    "richiesta_id": rid_i,
                    "piano_da": piano_da,
                    "piano_a": piano_a,
                    "risposte": risposte,
                    "sync_backfill": True,
                },
            ):
                existing_ids.add(rid_i)
                creati += 1
        return creati

    def conta_messaggi_inbox_admin_non_letti(self) -> int:
        self._ensure_inbox_admin_table()
        try:
            self.sync_inbox_from_richieste_piano()
        except Exception as e:
            self.logger.log_error(error=e, action="sync_inbox_before_count")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM messaggi_inbox_admin WHERE letto = 0")
            row = cursor.fetchone()
            if not row:
                return 0
            try:
                return int(row[0])
            except Exception:
                return int(list(dict(row).values())[0])

    def conta_richieste_piano_in_attesa(self) -> int:
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM richieste_piano_abbonamento WHERE stato = 'in_attesa'"
            )
            row = cursor.fetchone()
            if not row:
                return 0
            try:
                return int(row[0])
            except Exception:
                return int(list(dict(row).values())[0])

    def marca_messaggio_inbox_admin_letto(self, msg_id) -> bool:
        if not msg_id:
            return False
        self._ensure_inbox_admin_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE messaggi_inbox_admin
                SET letto = 1, data_lettura = datetime('now','localtime')
                WHERE id = ?
                """,
                (msg_id,),
            )
            conn.commit()
        return True

    def marca_tutti_inbox_admin_letti(self) -> bool:
        self._ensure_inbox_admin_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE messaggi_inbox_admin
                SET letto = 1, data_lettura = datetime('now','localtime')
                WHERE letto = 0
                """
            )
            conn.commit()
        return True

    def richiedi_piano_abbonamento(self, user_id, piano_nuovo, *, risposte: dict = None):
        """
        Invia richiesta di cambio piano all'admin (NON applica il piano).
        Ritorna (ok, messaggio).
        """
        import json

        from core.product_entitlements import (
            COMMERCIAL_LABELS,
            TIER_ORDER,
            commercial_label,
            commercial_price_eur,
            normalize_tier,
        )

        if not user_id:
            return False, "Utente non valido."
        nuovo = normalize_tier(piano_nuovo)
        if nuovo not in TIER_ORDER:
            return False, f"Piano non valido: {piano_nuovo}"

        attuale_raw = self.get_user_product_tier(user_id)
        attuale = normalize_tier(attuale_raw) if attuale_raw else None
        if attuale == nuovo:
            return False, f"Sei già sul piano **{commercial_label(nuovo)}**."

        # Evita spam: una sola richiesta in attesa per utente
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id FROM richieste_piano_abbonamento
                WHERE user_id = ? AND stato = 'in_attesa'
                ORDER BY id DESC LIMIT 1
                """,
                (user_id,),
            )
            pending = cursor.fetchone()
            if pending:
                return (
                    False,
                    "Hai già una richiesta di cambio piano **in attesa**. "
                    "Attendi la risposta dell’amministratore.",
                )

        risposte = risposte or {}
        nota_json = json.dumps(risposte, ensure_ascii=False)[:4000]
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO richieste_piano_abbonamento
                    (user_id, piano_da, piano_a, nota, stato)
                VALUES (?, ?, ?, ?, 'in_attesa')
                """,
                (user_id, attuale or "", nuovo, nota_json),
            )
            conn.commit()
            richiesta_id = cursor.lastrowid

        cursor_u = None
        username = str(user_id)
        with self.db.get_connection() as conn:
            cursor_u = conn.cursor()
            cursor_u.execute("SELECT username, email FROM utenti WHERE id = ?", (user_id,))
            ur = cursor_u.fetchone()
            if ur:
                if isinstance(ur, dict) or hasattr(ur, "keys"):
                    username = ur.get("username") or username
                    email = ur.get("email") or ""
                else:
                    username = ur[0] or username
                    email = ur[1] if len(ur) > 1 else ""
            else:
                email = ""

        da_lbl = commercial_label(attuale) if attuale else "default"
        a_lbl = COMMERCIAL_LABELS.get(nuovo, nuovo)
        linee = [
            f"**Utente:** @{username}" + (f" ({email})" if email else ""),
            f"**Richiesta piano:** {da_lbl} → **{a_lbl}** ({commercial_price_eur(nuovo)} €/mese IVA esclusa)",
            f"**Tipo:** {'⬆️ aumento' if (risposte or {}).get('direzione') == 'upgrade' else ('⬇️ riduzione' if (risposte or {}).get('direzione') == 'downgrade' else 'cambio')}",
            "",
            "**Questionario:**",
        ]
        labels_q = {
            "direzione": "Direzione",
            "motivo": "Motivo principale",
            "funzioni": "Funzioni necessarie",
            "tempistica": "Tempistica",
            "operatori": "Operatori previsti",
            "impatto": "Impatto sul lavoro",
            "sblocchi": "Funzioni sbloccate",
            "rinunce": "Funzioni a cui si rinuncia",
            "soddisfazione": "Soddisfazione piattaforma",
            "aree_poco_usate": "Aree poco usate",
            "carico_lavoro": "Carico di lavoro",
            "rivalutazione_futura": "Rivalutazione futura",
            "dettaglio": "Dettaglio aggiuntivo",
        }
        for k, lab in labels_q.items():
            v = risposte.get(k)
            if v is None or v == "" or v == []:
                continue
            if k == "direzione":
                v = {"upgrade": "Aumento piano", "downgrade": "Riduzione piano"}.get(v, v)
            if isinstance(v, list):
                v = ", ".join(str(x) for x in v)
            linee.append(f"- **{lab}:** {v}")

        testo = "\n".join(linee)
        try:
            ok_inbox = self.invia_messaggio_a_admin(
                user_id,
                f"Richiesta piano: {da_lbl} → {a_lbl}",
                testo,
                tipo="richiesta_piano",
                meta={
                    "richiesta_id": richiesta_id,
                    "piano_da": attuale or "",
                    "piano_a": nuovo,
                    "risposte": risposte,
                },
            )
            if not ok_inbox:
                # La richiesta resta in coda: sync admin la ripristina in casella
                self.logger.log_error(
                    error=RuntimeError("invia_messaggio_a_admin returned False"),
                    action="richiedi_piano_inbox",
                )
        except Exception as e:
            self.logger.log_error(error=e, action="richiedi_piano_inbox")
        return (
            True,
            f"Richiesta inviata all’amministratore: **{da_lbl} → {a_lbl}**. "
            "Il piano resterà invariato finché non viene approvato.",
        )

    def approva_richiesta_piano(self, richiesta_id, admin_user_id):
        """Admin applica il piano richiesto e chiude la richiesta."""
        from core.product_entitlements import commercial_label

        if not richiesta_id or not admin_user_id:
            return False, "Parametri non validi."
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, user_id, piano_a, stato FROM richieste_piano_abbonamento WHERE id = ?",
                (richiesta_id,),
            )
            row = cursor.fetchone()
        if not row:
            return False, "Richiesta non trovata."
        if isinstance(row, dict) or hasattr(row, "keys"):
            rid, uid, piano_a, stato = row["id"], row["user_id"], row["piano_a"], row["stato"]
        else:
            rid, uid, piano_a, stato = row[0], row[1], row[2], row[3]
        if stato != "in_attesa":
            return False, f"Richiesta già gestita (stato: {stato})."
        self.set_user_product_tier(uid, piano_a, modificato_da=admin_user_id)
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE richieste_piano_abbonamento SET stato = 'approvato' WHERE id = ?",
                (rid,),
            )
            conn.commit()
        # Notifica utente
        try:
            self.invia_messaggio_feedback_admin(
                uid,
                f"Piano aggiornato a {commercial_label(piano_a)}",
                f"La tua richiesta di passaggio al piano **{commercial_label(piano_a)}** "
                "è stata approvata dall’amministratore. Il pagamento/contratto resta gestito offline.",
                admin_user_id,
            )
        except Exception:
            pass
        try:
            self.marca_inbox_richiesta_piano_gestita(rid, esito="approvato")
        except Exception as e:
            self.logger.log_error(error=e, action="marca_inbox_piano_approvato")
        return True, f"Piano **{commercial_label(piano_a)}** applicato all’utente."

    def rifiuta_richiesta_piano(self, richiesta_id, admin_user_id, *, motivo: str = ""):
        if not richiesta_id or not admin_user_id:
            return False, "Parametri non validi."
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, user_id, piano_a, stato FROM richieste_piano_abbonamento WHERE id = ?",
                (richiesta_id,),
            )
            row = cursor.fetchone()
        if not row:
            return False, "Richiesta non trovata."
        if isinstance(row, dict) or hasattr(row, "keys"):
            rid, uid, piano_a, stato = row["id"], row["user_id"], row["piano_a"], row["stato"]
        else:
            rid, uid, piano_a, stato = row[0], row[1], row[2], row[3]
        if stato != "in_attesa":
            return False, f"Richiesta già gestita (stato: {stato})."
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE richieste_piano_abbonamento SET stato = 'rifiutato' WHERE id = ?",
                (rid,),
            )
            conn.commit()
        try:
            from core.product_entitlements import commercial_label
            body = f"La richiesta di passaggio a **{commercial_label(piano_a)}** non è stata approvata."
            if motivo:
                body += f"\n\nMotivo: {motivo}"
            self.invia_messaggio_feedback_admin(
                uid, "Richiesta piano non approvata", body, admin_user_id
            )
        except Exception:
            pass
        try:
            self.marca_inbox_richiesta_piano_gestita(rid, esito="rifiutato")
        except Exception as e:
            self.logger.log_error(error=e, action="marca_inbox_piano_rifiutato")
        return True, "Richiesta rifiutata."

    def get_stato_richiesta_piano(self, richiesta_id):
        """Stato richiesta piano: in_attesa | approvato | rifiutato | None se assente."""
        if not richiesta_id:
            return None
        try:
            rid = int(richiesta_id)
        except (TypeError, ValueError):
            return None
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT stato FROM richieste_piano_abbonamento WHERE id = ?",
                (rid,),
            )
            row = cursor.fetchone()
        if not row:
            return None
        if isinstance(row, dict) or hasattr(row, "keys"):
            return (row.get("stato") or "").strip() or None
        return (row[0] or "").strip() or None

    def marca_inbox_richiesta_piano_gestita(self, richiesta_id, *, esito: str) -> int:
        """
        Aggiorna i messaggi inbox legati a una richiesta piano: titolo + letto.
        Ritorna quanti messaggi aggiornati.
        """
        import json

        try:
            rid = int(richiesta_id)
        except (TypeError, ValueError):
            return 0
        esito_n = (esito or "").strip().lower()
        if esito_n not in ("approvato", "rifiutato"):
            esito_n = "gestito"
        pref = {
            "approvato": "✓ Piano approvato",
            "rifiutato": "✕ Piano rifiutato",
            "gestito": "Piano gestito",
        }.get(esito_n, "Piano gestito")

        self._ensure_inbox_admin_table()
        aggiornati = 0
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, titolo, meta_json FROM messaggi_inbox_admin
                WHERE tipo = 'richiesta_piano'
                ORDER BY id DESC
                LIMIT 300
                """
            )
            rows = cursor.fetchall()
            for row in rows:
                if isinstance(row, dict) or hasattr(row, "keys"):
                    mid, titolo, raw = row["id"], row.get("titolo"), row.get("meta_json")
                else:
                    mid, titolo, raw = row[0], row[1], row[2]
                meta = {}
                if raw:
                    try:
                        meta = json.loads(raw) if isinstance(raw, str) else (raw or {})
                    except Exception:
                        meta = {}
                try:
                    rid_m = int(meta.get("richiesta_id")) if meta.get("richiesta_id") is not None else None
                except (TypeError, ValueError):
                    rid_m = None
                if rid_m != rid:
                    continue
                base = (titolo or "").strip()
                for old in ("✓ Piano approvato: ", "✕ Piano rifiutato: ", "Piano gestito: "):
                    if base.startswith(old):
                        base = base[len(old) :]
                        break
                if base.lower().startswith("richiesta piano:"):
                    nuovo_titolo = f"{pref}: {base.split(':', 1)[1].strip()}"
                elif base:
                    nuovo_titolo = f"{pref}: {base}"
                else:
                    nuovo_titolo = pref
                meta = dict(meta)
                meta["esito"] = esito_n
                cursor.execute(
                    """
                    UPDATE messaggi_inbox_admin
                    SET letto = 1, titolo = ?, meta_json = ?
                    WHERE id = ?
                    """,
                    (nuovo_titolo, json.dumps(meta, ensure_ascii=False), mid),
                )
                aggiornati += 1
            conn.commit()
        return aggiornati

    def richiedi_e_applica_piano_abbonamento(self, user_id, piano_nuovo, *, nota: str = ""):
        """Deprecated: usa richiedi_piano_abbonamento (solo richiesta all'admin)."""
        return self.richiedi_piano_abbonamento(
            user_id, piano_nuovo, risposte={"dettaglio": nota} if nota else {}
        )

    def get_richieste_piano_abbonamento(self, *, limit: int = 30, user_id=None, solo_in_attesa: bool = False):
        """Elenco richieste piano (admin o storico utente)."""
        self._ensure_richieste_piano_table()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            if user_id is not None:
                cursor.execute(
                    """
                    SELECT r.id, r.user_id, r.piano_da, r.piano_a, r.nota, r.stato, r.data_richiesta,
                           u.username
                    FROM richieste_piano_abbonamento r
                    LEFT JOIN utenti u ON u.id = r.user_id
                    WHERE r.user_id = ?
                    ORDER BY r.data_richiesta DESC
                    LIMIT ?
                    """,
                    (user_id, int(limit)),
                )
            elif solo_in_attesa:
                cursor.execute(
                    """
                    SELECT r.id, r.user_id, r.piano_da, r.piano_a, r.nota, r.stato, r.data_richiesta,
                           u.username
                    FROM richieste_piano_abbonamento r
                    LEFT JOIN utenti u ON u.id = r.user_id
                    WHERE r.stato = 'in_attesa'
                    ORDER BY r.data_richiesta DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                )
            else:
                cursor.execute(
                    """
                    SELECT r.id, r.user_id, r.piano_da, r.piano_a, r.nota, r.stato, r.data_richiesta,
                           u.username
                    FROM richieste_piano_abbonamento r
                    LEFT JOIN utenti u ON u.id = r.user_id
                    ORDER BY r.data_richiesta DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                )
            rows = cursor.fetchall()
            out = []
            for row in rows:
                if isinstance(row, dict) or hasattr(row, "keys"):
                    out.append(dict(row))
                else:
                    out.append(
                        {
                            "id": row[0],
                            "user_id": row[1],
                            "piano_da": row[2],
                            "piano_a": row[3],
                            "nota": row[4],
                            "stato": row[5],
                            "data_richiesta": row[6],
                            "username": row[7] if len(row) > 7 else None,
                        }
                    )
            return out

    def get_user_cartella_prescrizione_template(self, user_id):
        """Template cartella/prescrizione (``standard`` / ``sporthealth``) o None → default standard."""
        from core.cartella_prescrizione_templates import normalize_cartella_template

        self._ensure_cartella_prescrizione_template_column()
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT cartella_prescrizione_template FROM utenti WHERE id = ?",
                (user_id,),
            )
            result = cursor.fetchone()
            if not result:
                return None
            raw = (
                result["cartella_prescrizione_template"]
                if isinstance(result, dict) or hasattr(result, "keys")
                else result[0]
            )
            if raw is None:
                return None
            s = str(raw).strip()
            return normalize_cartella_template(s) if s else None

    def set_user_cartella_prescrizione_template(
        self, user_id, template, *, modificato_da=None
    ):
        """
        Imposta il template PDF cartella/prescrizione.
        ``None`` / stringa vuota → scheda standard (default).
        """
        from core.cartella_prescrizione_templates import (
            DEFAULT_TEMPLATE,
            TEMPLATE_META,
            normalize_cartella_template,
        )

        self._ensure_cartella_prescrizione_template_column()
        if template is None or str(template).strip() == "":
            value = DEFAULT_TEMPLATE
        else:
            value = normalize_cartella_template(template)
            if value not in TEMPLATE_META:
                raise ValueError(f"cartella_prescrizione_template non valido: {template}")
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE utenti SET cartella_prescrizione_template = ? WHERE id = ?",
                (value, user_id),
            )
            conn.commit()
        self.logger.log_action(
            message=f"cartella_prescrizione_template aggiornato a {value!r}",
            action="set_cartella_prescrizione_template",
            user_id=modificato_da or user_id,
            details={
                "target_user_id": user_id,
                "cartella_prescrizione_template": value,
            },
        )
        return True
    
    def get_giorni_rimanenti_grazia(self, user_id):
        """Sempre None: il countdown PEC/cartaceo non è più applicato allo sblocco (firma su schermo)."""
        return None

    def aggiorna_ricevuta_documento(self, user_id, tipo_documento='contratto_co_sviluppo',
                                    pec_ricevuta=None, cartaceo_ricevuto=None):
        """
        Aggiorna i flag pec_ricevuta / cartaceo_ricevuto (tracciamento opzionale in archivio).
        Non sono più necessari per lo sblocco; se segnati, mantiene comunque user_status_legale = Approved.
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()

            updates = []
            params = []

            if pec_ricevuta is not None:
                updates.append("pec_ricevuta = ?")
                params.append(1 if pec_ricevuta else 0)

            if cartaceo_ricevuto is not None:
                updates.append("cartaceo_ricevuto = ?")
                params.append(1 if cartaceo_ricevuto else 0)

            if not updates:
                return False

            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.extend([user_id, tipo_documento])

            cursor.execute(f'''
                UPDATE contratti
                SET {', '.join(updates)}
                WHERE user_id = ? AND tipo_documento = ?
            ''', params)

            # Se almeno uno dei due flag è True, sblocca definitivamente l'AI (approvazione permanente)
            if (pec_ricevuta is True) or (cartaceo_ricevuto is True):
                cursor.execute('''
                    UPDATE utenti
                    SET user_status_legale = 'Approved'
                    WHERE id = ?
                ''', (user_id,))

            conn.commit()
            return True


def _parse_sqlite_datetime(value):
    """Parse datetime da SQLite (con o senza frazioni di secondo, es. '.333353')."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        if len(s) >= 19:
            s = s[:19]
        return datetime.strptime(s, '%Y-%m-%d %H:%M:%S')


# Throttle touch ultimo_accesso: Streamlit chiama verify_session a ogni rerun.
_ULTIMO_ACCESSO_TOUCH_SEC = 60.0
_ultimo_accesso_touch_at: dict[str, float] = {}


def _touch_ultimo_accesso_throttled(db_manager, session_token: str) -> None:
    """Aggiorna ultimo_accesso al massimo una volta ogni ~60s per token (meno WRITE su SQLite)."""
    import time as _time

    if not session_token:
        return
    tok = str(session_token).strip()
    if not tok:
        return
    now_m = _time.monotonic()
    prev = _ultimo_accesso_touch_at.get(tok)
    if prev is not None and (now_m - prev) < _ULTIMO_ACCESSO_TOUCH_SEC:
        return
    _ultimo_accesso_touch_at[tok] = now_m
    now = datetime.now()
    with db_manager.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE sessioni SET ultimo_accesso = ? WHERE session_token = ?",
            (now, tok),
        )
        conn.commit()


@st.cache_data(ttl=30, show_spinner=False)
def _verify_session_cached_data(db_path: str, session_token: str, cache_key: str):
    """
    Verifica sessione con cache Streamlit: solo argomenti hashable (stringhe).
    Non può essere metodo di istanza: Streamlit non può fare hash di self.
    """
    from core.database import DatabaseManager

    db = DatabaseManager(db_path)
    auth = AuthManager(db)
    with auth.db.get_connection() as conn:
        cursor = conn.cursor()

        cursor.execute('''
            SELECT s.user_id, u.username, u.ruolo, u.attivo, s.data_scadenza, s.ultimo_accesso, u.tipo_supervisore, COALESCE(u.app_access, 'clinica') as app_access, u.product_tier, u.piano_abbonamento
            FROM sessioni s
            JOIN utenti u ON s.user_id = u.id
            WHERE s.session_token = ? AND s.attiva = TRUE AND u.attivo = TRUE
        ''', (session_token,))

        session = cursor.fetchone()

        if session:
            user_id, username, ruolo, attivo, scadenza, ultimo_accesso, tipo_supervisore, app_access, product_tier, piano_abbonamento = session
            now = datetime.now()
            scadenza_dt = _parse_sqlite_datetime(scadenza)

            if scadenza_dt is None or now >= scadenza_dt:
                auth.metrics.increment('session.expired.count', {'user_id': user_id})
                return None

            if FeatureFlags.get_flag('session_timeout_4h_enabled') and ultimo_accesso:
                ultimo_accesso_dt = _parse_sqlite_datetime(ultimo_accesso)
                if ultimo_accesso_dt is not None:
                    timeout_inattivita = timedelta(hours=4)
                    if (now - ultimo_accesso_dt) >= timeout_inattivita:
                        auth.metrics.increment('session.timeout.count', {'user_id': user_id})
                        return None

            api_key_saved = auth.get_api_key_utente(user_id)
            return {
                'user_id': user_id,
                'username': username,
                'ruolo': ruolo,
                'tipo_supervisore': tipo_supervisore,
                'app_access': app_access,
                'api_key_saved': api_key_saved,
                'product_tier': product_tier,
                'piano_abbonamento': piano_abbonamento,
                'cartella_prescrizione_template': auth.get_user_cartella_prescrizione_template(
                    user_id
                ),
            }

        return None