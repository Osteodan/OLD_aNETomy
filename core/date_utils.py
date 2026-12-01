"""
Utility centralizzata per la gestione delle date
Risolve la criticità #3: Gestione Date Corrotta e Inconsistente
"""
from datetime import datetime, date
from typing import Optional, Union
from zoneinfo import ZoneInfo

# Fuso clinico: UI e prefill seduta sempre in ora italiana, anche se il server è UTC.
CLINIC_TZ_NAME = "Europe/Rome"
CLINIC_TZ = ZoneInfo(CLINIC_TZ_NAME)

class DateUtils:
    """Utility per formattazione e validazione date"""
    
    # Formati supportati
    FORMATS = [
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d %H:%M:%S.%f',
        '%Y-%m-%d %H:%M',
        '%Y-%m-%d',
        '%d/%m/%Y %H:%M:%S',
        '%d/%m/%Y %H:%M',
        '%d/%m/%Y'
    ]
    
    @staticmethod
    def format_for_db(date_value: Optional[Union[str, datetime, date]]) -> Optional[str]:
        """
        Formatta un valore di data per l'inserimento nel database.
        
        Args:
            date_value: Stringa, datetime, date o None
            
        Returns:
            Stringa formattata 'YYYY-MM-DD HH:MM:SS' o None
        """
        if not date_value:
            return None
        
        if isinstance(date_value, str):
            date_value = date_value.strip()
            if not date_value or date_value.lower() in ['none', 'null', '']:
                return None
            
            # Prova a parsare per validare
            parsed = DateUtils.parse_date(date_value)
            if parsed:
                return parsed.strftime('%Y-%m-%d %H:%M:%S')
            return None
        
        elif isinstance(date_value, datetime):
            return date_value.strftime('%Y-%m-%d %H:%M:%S')
        
        elif isinstance(date_value, date):
            # Converte date in datetime (mezzanotte) e poi formatta
            return datetime.combine(date_value, datetime.min.time()).strftime('%Y-%m-%d %H:%M:%S')
        
        return None
    
    @staticmethod
    def parse_date(date_str: str) -> Optional[datetime]:
        """
        Parsa una stringa data in datetime object.
        
        Args:
            date_str: Stringa data in vari formati
            
        Returns:
            datetime object o None se non valida
        """
        if not date_str or not isinstance(date_str, str):
            return None
        
        date_str = date_str.strip()
        if not date_str or date_str.lower() in ['none', 'null', '']:
            return None
        
        # Prova tutti i formati
        for fmt in DateUtils.FORMATS:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        
        return None
    
    @staticmethod
    def format_for_display(date_value: Optional[Union[str, datetime, date]]) -> str:
        """
        Formatta una data per la visualizzazione in italiano.
        
        Args:
            date_value: Stringa, datetime o date
            
        Returns:
            Stringa formattata 'DD/MM/YYYY HH:MM' o "Data non disponibile"
        """
        if not date_value:
            return "Data non disponibile"
        
        # Converti in datetime se necessario
        if isinstance(date_value, str):
            dt = DateUtils.parse_date(date_value)
            if not dt:
                return "Data non disponibile"
        elif isinstance(date_value, datetime):
            dt = date_value
        elif isinstance(date_value, date):
            # Converte date in datetime (mezzanotte)
            dt = datetime.combine(date_value, datetime.min.time())
        else:
            return "Data non disponibile"
        
        # Formatta in italiano
        return dt.strftime('%d/%m/%Y %H:%M')
    
    @staticmethod
    def is_valid_date(date_value: Optional[Union[str, datetime, date]]) -> bool:
        """
        Verifica se una data è valida.
        
        Args:
            date_value: Stringa, datetime, date o None
            
        Returns:
            True se valida, False altrimenti
        """
        if not date_value:
            return False
        
        # Accetta oggetti datetime
        if isinstance(date_value, datetime):
            return True
        
        # Accetta oggetti date (da st.date_input)
        if isinstance(date_value, date):
            return True
        
        # Accetta stringhe
        if isinstance(date_value, str):
            return DateUtils.parse_date(date_value) is not None
        
        return False
    
    @staticmethod
    def eta_da_data_nascita(
        data_nascita: Optional[Union[str, datetime, date]],
        *,
        riferimento: Optional[Union[datetime, date]] = None,
    ) -> Optional[int]:
        """
        Età in anni compiuti da data di nascita (anagrafica → clinica).

        Returns:
            Intero 1–130, oppure None se data assente/non valida.
        """
        if not data_nascita:
            return None
        if isinstance(data_nascita, datetime):
            nasc = data_nascita.date()
        elif isinstance(data_nascita, date):
            nasc = data_nascita
        elif isinstance(data_nascita, str):
            parsed = DateUtils.parse_date(data_nascita.strip())
            if not parsed:
                return None
            nasc = parsed.date()
        else:
            return None

        if riferimento is None:
            oggi = date.today()
        elif isinstance(riferimento, datetime):
            oggi = riferimento.date()
        else:
            oggi = riferimento

        if nasc > oggi:
            return None
        eta = oggi.year - nasc.year - ((oggi.month, oggi.day) < (nasc.month, nasc.day))
        if 0 < eta <= 130:
            return int(eta)
        return None

    @staticmethod
    def now_rome() -> datetime:
        """
        Instant «adesso» in Europe/Rome (aware).

        Usare per prefill data/ora seduta e per timestamp «now» clinici.
        Non convertire valori già salvati come wall-clock naive.
        """
        return datetime.now(CLINIC_TZ)

    @staticmethod
    def get_current_timestamp() -> str:
        """Timestamp corrente in Europe/Rome, formattato per DB (wall-clock)."""
        return DateUtils.now_rome().strftime('%Y-%m-%d %H:%M:%S')


