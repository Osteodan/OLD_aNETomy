"""
Sanitizzazione Input per Sicurezza
Priorità 1.2 - Miglioramento Robustezza e Sicurezza

Sanitizzazione input per prevenire:
- SQL Injection
- XSS (Cross-Site Scripting)
- Caratteri di controllo pericolosi
- Overflow di dati
"""
import re
import html
from typing import Any, Optional

class InputSanitizer:
    """Sanitizzazione input per sicurezza"""
    
    @staticmethod
    def sanitize_text(text: str, max_length: int = 10000, allow_html: bool = False) -> str:
        """
        Pulisce testo da caratteri pericolosi.
        
        Args:
            text: Testo da sanitizzare
            max_length: Lunghezza massima consentita
            allow_html: Se True, permette HTML (default: False per sicurezza)
            
        Returns:
            Testo sanitizzato
        """
        if not text:
            return ""
        
        # Rimuovi caratteri di controllo (eccetto tab, newline, carriage return)
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', text)
        
        # Limita lunghezza
        text = text[:max_length]
        
        # Escape HTML se non permesso
        if not allow_html:
            text = html.escape(text)
        
        return text.strip()
    
    @staticmethod
    def sanitize_sql_identifier(identifier: str) -> str:
        """
        Valida identificatori SQL (nomi tabelle/colonne).
        
        Args:
            identifier: Identificatore da validare
            
        Returns:
            Identificatore validato
            
        Raises:
            ValueError: Se identificatore non valido
        """
        if not identifier:
            raise ValueError("Identificatore SQL non può essere vuoto")
        
        # Solo alfanumerici e underscore, deve iniziare con lettera o underscore
        if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', identifier):
            raise ValueError(f"Identificatore SQL non valido: {identifier}")
        
        return identifier
    
    @staticmethod
    def sanitize_number(value: Any, min_value: Optional[float] = None, 
                       max_value: Optional[float] = None) -> float:
        """
        Sanitizza e valida un numero.
        
        Args:
            value: Valore da sanitizzare
            min_value: Valore minimo consentito
            max_value: Valore massimo consentito
            
        Returns:
            Numero validato
            
        Raises:
            ValueError: Se valore non valido o fuori range
        """
        try:
            num = float(value)
            
            if min_value is not None and num < min_value:
                raise ValueError(f"Valore {num} inferiore al minimo consentito ({min_value})")
            
            if max_value is not None and num > max_value:
                raise ValueError(f"Valore {num} superiore al massimo consentito ({max_value})")
            
            # Verifica NaN e Inf
            if not (num == num):  # NaN check
                raise ValueError("Valore non è un numero valido (NaN)")
            
            if abs(num) == float('inf'):
                raise ValueError("Valore infinito non consentito")
            
            return num
        except (ValueError, TypeError) as e:
            if isinstance(e, ValueError) and ("inferiore" in str(e) or "superiore" in str(e) or "NaN" in str(e) or "infinito" in str(e)):
                raise
            raise ValueError(f"Valore non è un numero valido: {value}")
    
    @staticmethod
    def sanitize_paziente_id(paziente_id: str) -> str:
        """
        Valida e sanitizza ID paziente.
        
        Args:
            paziente_id: ID paziente da validare
            
        Returns:
            ID paziente sanitizzato
            
        Raises:
            ValueError: Se formato non valido
        """
        if not paziente_id:
            raise ValueError("ID paziente non può essere vuoto")
        
        paziente_id = paziente_id.strip()
        
        # Formato atteso: P-XXXXXX (almeno 6 caratteri dopo P-)
        if not re.match(r'^P-[A-Z0-9]{6,}$', paziente_id):
            raise ValueError(f"Formato ID paziente non valido: {paziente_id}. Atteso: P-XXXXXX")
        
        return paziente_id
    
    @staticmethod
    def sanitize_metrica_name(nome: str) -> str:
        """
        Sanitizza nome metrica (rimuove caratteri pericolosi).
        
        Args:
            nome: Nome metrica da sanitizzare
            
        Returns:
            Nome sanitizzato
        """
        if not nome:
            return ""
        
        # Rimuovi caratteri di controllo
        nome = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', nome)
        
        # Limita lunghezza
        nome = nome[:100].strip()
        
        return nome
    
    @staticmethod
    def sanitize_unita_misura(unita: str) -> str:
        """
        Sanitizza unità di misura.
        
        Args:
            unita: Unità di misura da sanitizzare
            
        Returns:
            Unità sanitizzata
        """
        if not unita:
            return ""
        
        # Rimuovi caratteri di controllo
        unita = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', unita)
        
        # Limita lunghezza
        unita = unita[:20].strip()
        
        return unita
