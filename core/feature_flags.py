"""
Feature Flags per FASE 1 - PRIMA PRODUCTION DEPLOY
Gestione attivazione graduale delle funzionalità
"""
import streamlit as st
import os

class FeatureFlags:
    """Gestore Feature Flags per controllo graduale delle funzionalità"""
    
    # Feature Flags FASE 1
    FLAGS = {
        # Session Duration 24h
        'session_24h_enabled': {
            'default': True,
            'description': 'Abilita durata sessione 24h invece di 30 giorni',
            'phase': 'FASE 1'
        },
        'session_timeout_4h_enabled': {
            'default': True,
            'description': 'Abilita timeout inattività 4h',
            'phase': 'FASE 1'
        },
        
        # Rate Limiting
        'rate_limiting_enabled': {
            'default': False,  # Disabilitato inizialmente per testing
            'description': 'Abilita rate limiting login (5 tentativi/15 minuti)',
            'phase': 'FASE 1'
        },
        'rate_limiting_percentage': {
            'default': 0,  # 0% inizialmente (rollout graduale: 10%, 50%, 100%)
            'description': 'Percentuale utenti a cui applicare rate limiting (0-100)',
            'phase': 'FASE 1'
        },
        
        # Dependency Scanning
        'dependency_scanning_enabled': {
            'default': True,
            'description': 'Abilita dependency scanning automatico',
            'phase': 'FASE 1'
        },
        
        # 🆕 PREMIUM FEATURES - Tabelle Anatomiche
        'premium_tabella_trigger_points': {
            'default': False,
            'description': 'Abilita ricerca in tabella Trigger Points (premium)',
            'phase': 'PREMIUM'
        },
        'premium_tabella_master_completa': {
            'default': False,
            'description': 'Abilita ricerca in tabella master completa (2210+ nodi) - premium',
            'phase': 'PREMIUM'
        },
    }
    
    @staticmethod
    def get_flag(flag_name: str) -> bool:
        """
        Recupera valore di un feature flag.
        
        Priorità:
        1. Variabile d'ambiente (FASE1_<FLAG_NAME>)
        2. Streamlit secrets (feature_flags.<flag_name>)
        3. Valore default
        
        Args:
            flag_name: Nome del flag
            
        Returns:
            Valore del flag (bool)
        """
        # Priorità 1: Variabile d'ambiente
        env_key = f'FASE1_{flag_name.upper()}'
        env_value = os.getenv(env_key, '')
        if env_value:
            return env_value.lower() in ('true', '1', 'yes', 'on')
        
        # Priorità 2: Streamlit secrets
        try:
            if hasattr(st, 'secrets') and st.secrets is not None:
                secrets_flags = st.secrets.get('feature_flags', {})
                if flag_name in secrets_flags:
                    return bool(secrets_flags[flag_name])
        except (AttributeError, KeyError, FileNotFoundError, RuntimeError):
            pass
        
        # Priorità 3: Valore default
        if flag_name in FeatureFlags.FLAGS:
            return FeatureFlags.FLAGS[flag_name]['default']
        
        return False
    
    @staticmethod
    def get_flag_int(flag_name: str) -> int:
        """
        Recupera valore di un feature flag intero (es. percentage).
        
        Args:
            flag_name: Nome del flag
            
        Returns:
            Valore del flag (int)
        """
        # Priorità 1: Variabile d'ambiente
        env_key = f'FASE1_{flag_name.upper()}'
        env_value = os.getenv(env_key, '')
        if env_value:
            try:
                return int(env_value)
            except ValueError:
                pass
        
        # Priorità 2: Streamlit secrets
        try:
            if hasattr(st, 'secrets') and st.secrets is not None:
                secrets_flags = st.secrets.get('feature_flags', {})
                if flag_name in secrets_flags:
                    return int(secrets_flags[flag_name])
        except (AttributeError, KeyError, FileNotFoundError, RuntimeError):
            pass
        
        # Priorità 3: Valore default
        if flag_name in FeatureFlags.FLAGS:
            default_value = FeatureFlags.FLAGS[flag_name]['default']
            if isinstance(default_value, (int, float)):
                return int(default_value)
        
        return 0
    
    @staticmethod
    def is_rate_limiting_enabled_for_user(user_id: int = None) -> bool:
        """
        Verifica se rate limiting è abilitato per un utente specifico.
        
        Usa rollout graduale basato su percentuale e user_id.
        
        Args:
            user_id: ID utente (opzionale, per rollout graduale)
            
        Returns:
            True se rate limiting abilitato per questo utente
        """
        if not FeatureFlags.get_flag('rate_limiting_enabled'):
            return False
        
        percentage = FeatureFlags.get_flag_int('rate_limiting_percentage')
        
        # Se 0%, nessuno
        if percentage == 0:
            return False
        
        # Se 100%, tutti
        if percentage >= 100:
            return True
        
        # Rollout graduale basato su user_id
        if user_id is not None:
            # Hash user_id per distribuzione uniforme
            import hashlib
            hash_value = int(hashlib.md5(str(user_id).encode()).hexdigest(), 16)
            user_percentage = (hash_value % 100)
            return user_percentage < percentage
        
        # Se user_id non disponibile, usa default
        return False
    
    @staticmethod
    def get_all_flags() -> dict:
        """
        Recupera tutti i feature flags con valori attuali.
        
        Returns:
            Dict con nome flag -> valore attuale
        """
        flags = {}
        for flag_name in FeatureFlags.FLAGS:
            if flag_name.endswith('_percentage'):
                flags[flag_name] = FeatureFlags.get_flag_int(flag_name)
            else:
                flags[flag_name] = FeatureFlags.get_flag(flag_name)
        return flags
    
    @staticmethod
    def has_premium_access(user_id: int = None) -> bool:
        """
        Verifica se l'utente ha accesso premium.
        
        Args:
            user_id: ID utente (opzionale)
            
        Returns:
            True se l'utente ha accesso premium
        """
        if user_id is None:
            return False
        
        # Verifica nel database se l'utente ha abbonamento premium
        try:
            import streamlit as st
            from core.database import DatabaseManager
            from core.config import Config
            
            db = DatabaseManager(Config.DB_PATH)
            with db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('''
                    SELECT piano_abbonamento, data_scadenza_premium
                    FROM utenti
                    WHERE id = ?
                ''', (user_id,))
                
                result = cursor.fetchone()
                if result:
                    piano, scadenza = result
                    if piano == 'premium' and scadenza:
                        from datetime import datetime
                        try:
                            scadenza_dt = datetime.strptime(scadenza, '%Y-%m-%d %H:%M:%S')
                            if datetime.now() < scadenza_dt:
                                return True
                        except (ValueError, TypeError):
                            # Formato data non valido, considera scaduto
                            pass
        except Exception as e:
            # Log errore ma non bloccare
            import logging
            logger = logging.getLogger(__name__)
            logger.debug(f"Errore verifica premium per user_id {user_id}: {e}")
        
        return False
    
    @staticmethod
    def is_premium_feature_enabled(feature_name: str, user_id: int = None) -> bool:
        """
        Verifica se una feature premium è abilitata per l'utente.
        
        Args:
            feature_name: Nome della feature premium
            user_id: ID utente (opzionale)
            
        Returns:
            True se la feature è abilitata per l'utente
        """
        # Verifica prima se l'utente ha accesso premium
        if not FeatureFlags.has_premium_access(user_id):
            return False
        
        # Poi verifica il flag specifico
        return FeatureFlags.get_flag(feature_name)