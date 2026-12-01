"""
Error Handling Centralizzato
Priorità 1.3 - Miglioramento Robustezza e Sicurezza

Gestione centralizzata di errori e warning con:
- Decorator per gestione automatica errori
- Separazione errori bloccanti da warning
- Feedback utente sincronizzato con logging
- Messaggi utente chiari e informativi
"""
from functools import wraps
from typing import Dict, List, Tuple, Optional, Any, Callable
import streamlit as st
from core.logger import get_logger

logger = get_logger('anetomy.error_handler')

class AppError(Exception):
    """
    Eccezione base applicazione con messaggio utente personalizzato.
    """
    def __init__(
        self, 
        message: str, 
        user_message: str = None, 
        error_code: str = None,
        details: Dict = None,
        is_warning: bool = False
    ):
        self.message = message
        self.user_message = user_message or message
        self.error_code = error_code
        self.details = details or {}
        self.is_warning = is_warning
        super().__init__(self.message)

class ValidationWarning(AppError):
    """Warning di validazione (non bloccante ma informativo)"""
    def __init__(self, message: str, user_message: str = None, details: Dict = None):
        super().__init__(
            message=message,
            user_message=user_message or message,
            error_code="VALIDATION_WARNING",
            details=details or {},
            is_warning=True
        )

class ValidationError(AppError):
    """Errore di validazione (bloccante)"""
    def __init__(self, message: str, user_message: str = None, details: Dict = None):
        super().__init__(
            message=message,
            user_message=user_message or message,
            error_code="VALIDATION_ERROR",
            details=details or {},
            is_warning=False
        )

class OperationResult:
    """
    Risultato di un'operazione con separazione errori/warning/successo.
    
    Permette di:
    - Restituire errori bloccanti
    - Restituire warning informativi
    - Tracciare successo con dettagli
    """
    def __init__(self):
        self.success = True
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.details: Dict = {}
    
    def add_error(self, error: str):
        """Aggiunge un errore bloccante"""
        self.success = False
        self.errors.append(error)
    
    def add_warning(self, warning: str):
        """Aggiunge un warning informativo"""
        self.warnings.append(warning)
    
    def add_detail(self, key: str, value: Any):
        """Aggiunge dettaglio al risultato"""
        self.details[key] = value
    
    def has_errors(self) -> bool:
        """Verifica se ci sono errori bloccanti"""
        return len(self.errors) > 0
    
    def has_warnings(self) -> bool:
        """Verifica se ci sono warning"""
        return len(self.warnings) > 0
    
    def is_success(self) -> bool:
        """Verifica se l'operazione è riuscita (nessun errore bloccante)"""
        return not self.has_errors()
    
    def to_dict(self) -> Dict:
        """Converte in dizionario per logging"""
        return {
            'success': self.success,
            'errors': self.errors,
            'warnings': self.warnings,
            'details': self.details
        }

def handle_errors(
    show_to_user: bool = True,
    log_errors: bool = True,
    action: str = None,
    user_id: Optional[int] = None,
    paziente_id: Optional[str] = None
):
    """
    Decorator per gestione errori centralizzata.
    
    Args:
        show_to_user: Se True, mostra errori all'utente
        log_errors: Se True, logga errori
        action: Nome azione per logging
        user_id: ID utente per logging
        paziente_id: ID paziente per logging
    
    Esempio:
        @handle_errors(action='create_paziente', user_id=lambda: st.session_state.user.get('user_id'))
        def crea_paziente(...):
            ...
    """
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Esegui funzione e cattura errori
            try:
                result = func(*args, **kwargs)
                
                # Se il risultato è un OperationResult, gestiscilo
                if isinstance(result, OperationResult):
                    # Logga warning se presenti
                    if log_errors and result.has_warnings():
                        logger.log_warning(
                            message=f"Warning durante {action or func.__name__}",
                            action=action or func.__name__,
                            user_id=user_id() if callable(user_id) else user_id,
                            paziente_id=paziente_id() if callable(paziente_id) else paziente_id,
                            details=result.to_dict()
                        )
                    
                    # Mostra warning all'utente
                    if show_to_user and result.has_warnings():
                        for warning in result.warnings:
                            st.warning(f"⚠️ {warning}")
                    
                    # Se ci sono errori, solleva eccezione
                    if result.has_errors():
                        error_msg = " | ".join(result.errors)
                        if show_to_user:
                            st.error(f"❌ **Errore:** {error_msg}")
                        raise ValidationError(error_msg, details=result.to_dict())
                
                return result
                
            except ValidationWarning as e:
                # Warning: logga e mostra all'utente
                if log_errors:
                    logger.log_warning(
                        message=e.message,
                        action=action or func.__name__,
                        user_id=user_id() if callable(user_id) else user_id,
                        paziente_id=paziente_id() if callable(paziente_id) else paziente_id,
                        details=e.details
                    )
                
                if show_to_user:
                    st.warning(f"⚠️ {e.user_message}")
                
                # I warning non bloccano l'esecuzione, restituisci None o risultato parziale
                return None
                
            except (ValidationError, AppError) as e:
                # Errore applicazione: logga e mostra all'utente
                if log_errors:
                    logger.log_error(
                        error=e,
                        action=action or func.__name__,
                        user_id=user_id() if callable(user_id) else user_id,
                        paziente_id=paziente_id() if callable(paziente_id) else paziente_id,
                        context=e.details
                    )
                
                if show_to_user:
                    st.error(f"❌ {e.user_message}")
                    if e.details:
                        with st.expander("🔍 Dettagli"):
                            st.json(e.details)
                
                # Rilancia per gestione upstream se necessario
                raise
                
            except Exception as e:
                # Errore generico: logga e mostra messaggio generico
                if log_errors:
                    logger.log_error(
                        error=e,
                        action=action or func.__name__,
                        user_id=user_id() if callable(user_id) else user_id,
                        paziente_id=paziente_id() if callable(paziente_id) else paziente_id,
                        context={'exception_type': type(e).__name__}
                    )
                
                if show_to_user:
                    st.error("❌ Errore imprevisto. Contattare il supporto.")
                    # In debug mode, mostra dettagli
                    if st.secrets.get('DEBUG', False) if hasattr(st, 'secrets') else False:
                        with st.expander("🔍 Dettagli errore (DEBUG)"):
                            st.exception(e)
                
                # Rilancia per gestione upstream
                raise
        
        return wrapper
    return decorator

def show_operation_result(result: OperationResult, success_message: str = None):
    """
    Mostra il risultato di un'operazione all'utente.
    
    Args:
        result: OperationResult da mostrare
        success_message: Messaggio da mostrare in caso di successo
    """
    # Mostra warning se presenti
    if result.has_warnings():
        for warning in result.warnings:
            st.warning(f"⚠️ {warning}")
    
    # Mostra errori se presenti
    if result.has_errors():
        st.error("❌ **Errori:**")
        for error in result.errors:
            st.error(f"  • {error}")
        return False
    
    # Mostra successo
    if success_message:
        st.success(success_message)
    return True
