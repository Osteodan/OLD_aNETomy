"""
Gestore centralizzato per API Keys
Risolve la criticità #5: API Key Gestita in Modo Inconsistente
"""
import hashlib
import os
from typing import Optional, Union

import streamlit as st


class APIKeyManager:
    """Gestore centralizzato per API keys"""

    @staticmethod
    def _key_from_user_id(user_id: Union[int, str, None]) -> str:
        """Profilo Osteodan (DB criptato) — stesso path di SmartService / analisi SOAP."""
        if user_id is None or user_id == "":
            return ""
        try:
            from core.auth import AuthManager
            from core.config import Config
            from core.database import DatabaseManager

            db = DatabaseManager(Config.DB_PATH)
            auth_manager = AuthManager(db)
            api_key = auth_manager.get_api_key_utente(user_id)
            return (api_key or "").strip()
        except Exception:
            return ""

    @staticmethod
    def _key_from_env() -> str:
        return (
            os.getenv("GEMINI_API_KEY")
            or os.getenv("ANETOMY_GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
            or ""
        ).strip()

    @staticmethod
    def get_gemini_api_key(user_id: Optional[Union[int, str]] = None) -> str:
        """
        Recupera l'API key di Gemini da fonti prioritarie.

        Priorità:
        1. st.secrets (configurazione Streamlit)
        2. ``user_id`` esplicito (FastAPI / Smart / ASR) → profilo DB
        3. session_state Streamlit (utente loggato / api_key sessione)
        4. Variabili d'ambiente (GEMINI_API_KEY / ANETOMY_GEMINI_API_KEY / GOOGLE_API_KEY)

        Returns:
            API key o stringa vuota se non trovata
        """
        # Priorità 1: Streamlit secrets
        try:
            if hasattr(st, "secrets") and st.secrets is not None:
                api_key = st.secrets.get("GEMINI_API_KEY", "")
                if api_key:
                    return str(api_key).strip()
        except (AttributeError, KeyError, FileNotFoundError, RuntimeError):
            pass

        # Priorità 2: user_id esplicito (Smart FastAPI / CLI — senza session Streamlit)
        if user_id is not None and user_id != "":
            api_key = APIKeyManager._key_from_user_id(user_id)
            if api_key:
                return api_key

        # Priorità 3: session Streamlit (assente in FastAPI / CLI → RuntimeError)
        try:
            user = st.session_state.get("user")
            logged_in = bool(st.session_state.get("logged_in"))
        except Exception:
            user = None
            logged_in = False

        if user and logged_in:
            api_key = (user.get("api_key_saved") or "") if isinstance(user, dict) else ""
            if api_key:
                return str(api_key).strip()
            try:
                sid = user.get("user_id") if isinstance(user, dict) else None
                api_key = APIKeyManager._key_from_user_id(sid)
                if api_key:
                    try:
                        st.session_state.user["api_key_saved"] = api_key
                        st.session_state.api_key = api_key
                    except Exception:
                        pass
                    return api_key
            except Exception:
                pass
        else:
            try:
                api_key = st.session_state.get("api_key", "") or ""
                if api_key:
                    return str(api_key).strip()
            except Exception:
                pass

        # Priorità 4: env (FastAPI / sviluppo / launcher)
        return APIKeyManager._key_from_env()
    
    @staticmethod
    def set_api_key(api_key: str) -> bool:
        """
        Imposta l'API key nella session state.
        
        Args:
            api_key: API key da salvare
            
        Returns:
            True se salvata con successo
        """
        if not api_key or not api_key.strip():
            return False
        
        st.session_state['api_key'] = api_key.strip()
        return True
    
    @staticmethod
    def hash_api_key(api_key: str) -> str:
        """
        Genera hash dell'API key per logging sicuro.
        
        Args:
            api_key: API key originale
            
        Returns:
            Hash SHA256 (primi 8 caratteri)
        """
        if not api_key:
            return ""
        
        return hashlib.sha256(api_key.encode()).hexdigest()[:8]
    
    @staticmethod
    def is_api_key_configured() -> bool:
        """Verifica se l'API key è configurata"""
        return bool(APIKeyManager.get_gemini_api_key())

