"""
Sistema di Logging Strutturato
Priorità 1.1 - Miglioramento Robustezza e Sicurezza

Logging centralizzato con:
- Formato strutturato (JSON-friendly)
- Rotazione automatica log files
- Livelli appropriati (INFO, WARNING, ERROR, CRITICAL)
- Contesto per ogni log (user_id, paziente_id, action, etc.)
"""
import logging
import json
import os
from datetime import datetime
from typing import Dict, Any, Optional
from logging.handlers import RotatingFileHandler

class StructuredLogger:
    """
    Logger strutturato con contesto e rotazione automatica.
    
    Features:
    - Log in formato JSON-friendly
    - Rotazione automatica (max 10MB, 5 backup)
    - Livelli di log appropriati
    - Contesto per tracciabilità (user_id, paziente_id, action, etc.)
    """
    
    @staticmethod
    def _create_io_error_filter():
        """Crea un filtro per sopprimere errori I/O su Windows/OneDrive"""
        class IOErrorFilter(logging.Filter):
            def filter(self, record):
                # Sopprimi errori OSError [Errno 22] Invalid argument
                if hasattr(record, 'exc_info') and record.exc_info:
                    exc_type, exc_value, exc_traceback = record.exc_info
                    if exc_type == OSError and exc_value:
                        if 'Invalid argument' in str(exc_value) or '[Errno 22]' in str(exc_value):
                            return False
                return True
        return IOErrorFilter()
    
    def __init__(self, name: str, log_dir: str = "logs"):
        """
        Inizializza il logger strutturato.
        
        Args:
            name: Nome del logger (solitamente __name__)
            log_dir: Directory per i log files
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(logging.INFO)
        
        # Evita duplicazione handlers
        if self.logger.handlers:
            return
        
        # Crea directory log se non esiste
        if not os.path.exists(log_dir):
            os.makedirs(log_dir)
        
        # Handler con rotazione automatica
        log_file = os.path.join(log_dir, "app.log")
        try:
            handler = RotatingFileHandler(
                log_file,
                maxBytes=10 * 1024 * 1024,  # 10MB
                backupCount=5,  # Mantieni 5 backup
                encoding='utf-8',
                delay=True  # Apre il file solo quando necessario
            )
            
            # Formato log strutturato
            formatter = logging.Formatter(
                '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s',
                datefmt='%Y-%m-%d %H:%M:%S'
            )
            handler.setFormatter(formatter)
            # Aggiungi filtro per sopprimere errori I/O su Windows/OneDrive
            handler.addFilter(self._create_io_error_filter())
            self.logger.addHandler(handler)
        except (OSError, IOError) as e:
            # Se non riesce a creare il file handler (es. OneDrive sync), usa solo console
            print(f"Warning: Impossibile creare file handler per log: {e}")
            print("Usando solo console handler per i log")
        
        # Handler console per sviluppo (opzionale)
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.WARNING)  # Solo warning e errori in console
        console_formatter = logging.Formatter(
            '%(levelname)-8s | %(name)s | %(message)s'
        )
        console_handler.setFormatter(console_formatter)
        # Aggiungi filtro anche al console handler
        console_handler.addFilter(self._create_io_error_filter())
        self.logger.addHandler(console_handler)
    
    def _format_log_data(
        self,
        message: str,
        level: str,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        action: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Formatta i dati del log in formato strutturato.
        
        Args:
            message: Messaggio principale
            level: Livello log (INFO, WARNING, ERROR, CRITICAL)
            user_id: ID utente (opzionale)
            paziente_id: ID paziente (opzionale)
            action: Azione eseguita (opzionale)
            details: Dettagli aggiuntivi (opzionale)
            
        Returns:
            Dizionario con dati strutturati
        """
        log_data = {
            'timestamp': datetime.now().isoformat(),
            'level': level,
            'message': message,
        }
        
        if user_id:
            log_data['user_id'] = user_id
        
        if paziente_id:
            log_data['paziente_id'] = paziente_id
        
        if action:
            log_data['action'] = action
        
        if details:
            log_data['details'] = details
        
        return log_data
    
    def log_action(
        self,
        message: str,
        action: str,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """
        Log per azioni utente.
        
        Args:
            message: Messaggio descrittivo
            action: Azione eseguita (es: 'login', 'create_paziente', 'update_metrica')
            user_id: ID utente che ha eseguito l'azione
            paziente_id: ID paziente coinvolto (se applicabile)
            details: Dettagli aggiuntivi
        """
        log_data = self._format_log_data(
            message, 'INFO', user_id, paziente_id, action, details
        )
        self.logger.info(json.dumps(log_data, ensure_ascii=False))
    
    def log_error(
        self,
        error: Exception,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        action: Optional[str] = None,
        context: Optional[Dict[str, Any]] = None
    ):
        """
        Log per errori con stack trace.
        
        Args:
            error: Eccezione sollevata
            user_id: ID utente (opzionale)
            paziente_id: ID paziente (opzionale)
            action: Azione che ha causato l'errore
            context: Contesto aggiuntivo per debugging
        """
        import traceback
        
        log_data = self._format_log_data(
            str(error),
            'ERROR',
            user_id,
            paziente_id,
            action,
            {
                'error_type': type(error).__name__,
                'traceback': traceback.format_exc(),
                'context': context or {}
            }
        )
        self.logger.error(json.dumps(log_data, ensure_ascii=False))
    
    def log_warning(
        self,
        message: str,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        action: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """
        Log per warning (situazioni anomale ma non critiche).
        
        Args:
            message: Messaggio di warning
            user_id: ID utente (opzionale)
            paziente_id: ID paziente (opzionale)
            action: Azione correlata
            details: Dettagli aggiuntivi
        """
        log_data = self._format_log_data(
            message, 'WARNING', user_id, paziente_id, action, details
        )
        self.logger.warning(json.dumps(log_data, ensure_ascii=False))
    
    def log_critical(
        self,
        message: str,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        action: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """
        Log per errori critici (situazioni che richiedono attenzione immediata).
        
        Args:
            message: Messaggio critico
            user_id: ID utente (opzionale)
            paziente_id: ID paziente (opzionale)
            action: Azione critica
            details: Dettagli aggiuntivi
        """
        log_data = self._format_log_data(
            message, 'CRITICAL', user_id, paziente_id, action, details
        )
        self.logger.critical(json.dumps(log_data, ensure_ascii=False))
    
    def log_info(
        self,
        message: str,
        user_id: Optional[int] = None,
        paziente_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """
        Log informativo generico.
        
        Args:
            message: Messaggio informativo
            user_id: ID utente (opzionale)
            paziente_id: ID paziente (opzionale)
            details: Dettagli aggiuntivi
        """
        log_data = self._format_log_data(
            message, 'INFO', user_id, paziente_id, None, details
        )
        self.logger.info(json.dumps(log_data, ensure_ascii=False))


# Singleton per logger principale dell'applicazione
_app_logger = None

def get_logger(name: str = None) -> StructuredLogger:
    """
    Factory function per ottenere un logger strutturato.
    
    Args:
        name: Nome del logger (default: 'anetomy')
        
    Returns:
        Istanza StructuredLogger
    """
    global _app_logger
    
    if name is None:
        name = 'anetomy'
    
    # Logger specifico per modulo
    return StructuredLogger(name)

def get_app_logger() -> StructuredLogger:
    """
    Ottiene il logger principale dell'applicazione.
    
    Returns:
        Istanza StructuredLogger per l'applicazione
    """
    global _app_logger
    
    if _app_logger is None:
        _app_logger = StructuredLogger('anetomy')
    
    return _app_logger
