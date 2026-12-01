"""
Validatori centralizzati per input
Risolve la criticità #4: Mancanza di Validazione Input Critica
"""
from typing import List, Optional, Dict, Any
from datetime import datetime
from core.date_utils import DateUtils
from core.metric_validator import MetricValidator
from core.input_sanitizer import InputSanitizer

class ValidationError(Exception):
    """Eccezione per errori di validazione"""
    pass

class InputValidator:
    """Validatori per input dell'applicazione"""
    
    @staticmethod
    def validate_paziente_data(dati_paziente: Dict[str, Any]) -> List[str]:
        """
        Valida i dati di un paziente.
        
        Args:
            dati_paziente: Dizionario con dati paziente
            
        Returns:
            Lista di errori (vuota se valido)
        """
        errori = []
        
        # Data visita obbligatoria
        data_visita = dati_paziente.get('data_visita')
        if not data_visita:
            errori.append("Data visita è obbligatoria")
        elif not DateUtils.is_valid_date(data_visita):
            errori.append("Data visita non valida")
        
        # Età (se fornita, deve essere valida)
        eta = dati_paziente.get('eta')
        if eta is not None:
            try:
                eta_int = int(eta)
                if eta_int < 0 or eta_int > 150:
                    errori.append("Età deve essere tra 0 e 150 anni")
            except (ValueError, TypeError):
                errori.append("Età deve essere un numero valido")
        
        # Sesso (se fornito, deve essere M o F)
        sesso = dati_paziente.get('sesso')
        if sesso and sesso not in ['M', 'F', '']:
            errori.append("Sesso deve essere 'M' o 'F'")
        
        # Peso (se fornito, deve essere positivo)
        peso = dati_paziente.get('peso')
        if peso is not None:
            try:
                peso_float = float(peso)
                if peso_float < 0 or peso_float > 500:
                    errori.append("Peso deve essere tra 0 e 500 kg")
            except (ValueError, TypeError):
                errori.append("Peso deve essere un numero valido")
        
        # Altezza (se fornita, deve essere positiva)
        altezza = dati_paziente.get('altezza')
        if altezza is not None:
            try:
                altezza_float = float(altezza)
                if altezza_float < 0 or altezza_float > 300:
                    errori.append("Altezza deve essere tra 0 e 300 cm")
            except (ValueError, TypeError):
                errori.append("Altezza deve essere un numero valido")
        
        return errori
    
    @staticmethod
    def validate_colloquio_data(
        paziente_id: str,
        testo_colloquio: str,
        data_colloquio: Optional[Any] = None
    ) -> List[str]:
        """
        Valida i dati di un colloquio.
        
        Args:
            paziente_id: ID del paziente
            testo_colloquio: Testo del colloquio
            data_colloquio: Data del colloquio (opzionale)
            
        Returns:
            Lista di errori (vuota se valido)
        """
        errori = []
        
        # Paziente ID obbligatorio
        if not paziente_id or not paziente_id.strip():
            errori.append("ID paziente è obbligatorio")
        
        # Testo colloquio obbligatorio e con lunghezza minima
        if not testo_colloquio or not testo_colloquio.strip():
            errori.append("Testo del colloquio è obbligatorio")
        else:
            testo_clean = testo_colloquio.strip()
            if len(testo_clean) < 10:
                errori.append("Il colloquio deve contenere almeno 10 caratteri")
            if len(testo_clean) > 50000:
                errori.append("Il colloquio non può superare 50.000 caratteri")
            
            # Controllo contenuto minimo (almeno 5 parole)
            parole = testo_clean.split()
            if len(parole) < 5:
                errori.append("Il colloquio deve contenere almeno 5 parole")
        
        # Data colloquio (se fornita, deve essere valida)
        if data_colloquio and not DateUtils.is_valid_date(data_colloquio):
            errori.append("Data colloquio non valida")
        
        return errori
    
    @staticmethod
    def validate_paziente_id(paziente_id: str) -> bool:
        """Verifica se un ID paziente è valido"""
        if not paziente_id or not paziente_id.strip():
            return False
        
        # Formato atteso: P-XXXXXX
        paziente_id = paziente_id.strip()
        if not paziente_id.startswith('P-'):
            return False
        
        if len(paziente_id) < 4:
            return False
        
        return True
    
    @staticmethod
    def validate_metrica_monitoraggio(
        tipo_metrica: str,
        valore: Any,
        unita_misura: str,
        paziente_id: Optional[str] = None
    ) -> List[str]:
        """
        Valida i dati di una metrica di monitoraggio.
        
        Args:
            tipo_metrica: Tipo di metrica (es: "Frequenza Cardiaca")
            valore: Valore numerico
            unita_misura: Unità di misura (es: "bpm")
            paziente_id: ID paziente (opzionale, per logging)
            
        Returns:
            Lista di errori (vuota se valido)
        """
        errori = []
        
        # 1. Sanitizzazione input base
        try:
            tipo_metrica = InputSanitizer.sanitize_metrica_name(tipo_metrica)
            unita_misura = InputSanitizer.sanitize_unita_misura(unita_misura)
        except Exception as e:
            errori.append(f"Errore sanitizzazione input: {str(e)}")
            return errori
        
        # 2. Validazione valore numerico
        try:
            valore_float = InputSanitizer.sanitize_number(valore, min_value=0)
        except ValueError as e:
            errori.append(f"Valore non valido: {str(e)}")
            return errori
        
        # 3. Validazione metrica specifica (coerenza tipo/unita, range clinici)
        is_valid, metric_errors = MetricValidator.validate_metrica(
            tipo_metrica=tipo_metrica,
            valore=valore_float,
            unita_misura=unita_misura,
            warn_only=False  # Errori bloccanti
        )
        
        if not is_valid:
            errori.extend(metric_errors)
        else:
            # Aggiungi warning se presenti (non bloccanti ma informativi)
            for warning in metric_errors:
                if warning.startswith("⚠️"):
                    errori.append(warning)  # Warning come info, non bloccanti
        
        return errori


