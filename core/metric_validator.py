"""
Validatore Specifico per Metriche Cliniche
Priorità 1.2 - Miglioramento Robustezza e Sicurezza

Validazione metriche con:
- Coerenza tipo_metrica vs unita_misura
- Range clinici appropriati
- Validazione formato valori
"""
from typing import List, Dict, Tuple, Optional
from core.input_sanitizer import InputSanitizer

class MetricValidator:
    """
    Validatore per metriche cliniche.
    
    Verifica:
    1. Coerenza tra tipo_metrica e unita_misura
    2. Range clinici appropriati per ogni metrica
    3. Formato valori valido
    """
    
    # Mappa tipo_metrica -> unità di misura valide
    METRICHE_VALIDE = {
        # Vitali
        "Pressione Arteriosa": {
            "unita_valide": ["mmHg", "mm Hg"],
            "range_min": 50,
            "range_max": 250,
            "descrizione": "Pressione sistolica in mmHg"
        },
        "Pressione Arteriosa Sistolica": {
            "unita_valide": ["mmHg", "mm Hg"],
            "range_min": 50,
            "range_max": 250,
            "descrizione": "Pressione sistolica in mmHg"
        },
        "Pressione Arteriosa Diastolica": {
            "unita_valide": ["mmHg", "mm Hg"],
            "range_min": 30,
            "range_max": 150,
            "descrizione": "Pressione diastolica in mmHg"
        },
        "Pressione Diastolica": {
            "unita_valide": ["mmHg", "mm Hg"],
            "range_min": 30,
            "range_max": 150,
            "descrizione": "Pressione diastolica in mmHg"
        },
        "Frequenza Cardiaca": {
            "unita_valide": ["bpm", "BPM", "battiti/min", "battiti al minuto"],
            "range_min": 30,
            "range_max": 220,
            "descrizione": "Frequenza cardiaca in bpm"
        },
        "Frequenza Respiratoria": {
            "unita_valide": ["rpm", "RPM", "atti/min", "atti al minuto", "respiri/min"],
            "range_min": 8,
            "range_max": 40,
            "descrizione": "Frequenza respiratoria in rpm"
        },
        "Saturazione Ossigeno": {
            "unita_valide": ["%", "percento", "percent"],
            "range_min": 70,
            "range_max": 100,
            "descrizione": "Saturazione ossigeno in percentuale"
        },
        "Saturazione O2": {
            "unita_valide": ["%", "percento", "percent"],
            "range_min": 70,
            "range_max": 100,
            "descrizione": "Saturazione ossigeno in percentuale"
        },
        "Temperatura Corporea": {
            "unita_valide": ["°C", "C", "celsius", "gradi"],
            "range_min": 35.0,
            "range_max": 42.0,
            "descrizione": "Temperatura corporea in gradi Celsius"
        },
        
        # Dolore e Sintomi
        "Scala del Dolore": {
            "unita_valide": ["/10", "/ 10", "su 10", "0-10", "0/10"],
            "range_min": 0,
            "range_max": 10,
            "descrizione": "Scala del dolore da 0 a 10"
        },
        "VAS Dolore": {
            "unita_valide": ["/10", "/ 10", "su 10", "0-10", "0/10", "cm"],
            "range_min": 0,
            "range_max": 10,
            "descrizione": "Visual Analog Scale del dolore"
        },
        "Dolore": {
            "unita_valide": ["/10", "/ 10", "su 10", "0-10", "0/10"],
            "range_min": 0,
            "range_max": 10,
            "descrizione": "Intensità del dolore"
        },
        
        # Funzionali
        "Forza Muscolare": {
            "unita_valide": ["/5", "/ 5", "su 5", "0-5", "kg", "N"],
            "range_min": 0,
            "range_max": 5,
            "descrizione": "Forza muscolare (scala 0-5 o kg/N)"
        },
        "Flessibilità": {
            "unita_valide": ["gradi", "°", "cm", "mm"],
            "range_min": 0,
            "range_max": 180,
            "descrizione": "Flessibilità articolare"
        },
        "Resistenza": {
            "unita_valide": ["minuti", "min", "secondi", "sec"],
            "range_min": 0,
            "range_max": 300,
            "descrizione": "Resistenza in minuti"
        },
        
        # Scale di Valutazione
        "Mobilità": {
            "unita_valide": ["/10", "/ 10", "su 10", "0-10", "%"],
            "range_min": 0,
            "range_max": 10,
            "descrizione": "Mobilità funzionale"
        },
        "Qualità della Vita": {
            "unita_valide": ["/10", "/ 10", "su 10", "0-10", "%"],
            "range_min": 0,
            "range_max": 10,
            "descrizione": "Qualità della vita"
        },
    }
    
    @staticmethod
    def validate_metrica(
        tipo_metrica: str,
        valore: float,
        unita_misura: str,
        warn_only: bool = False
    ) -> Tuple[bool, List[str]]:
        """
        Valida una metrica clinica.
        
        Args:
            tipo_metrica: Tipo di metrica (es: "Frequenza Cardiaca")
            valore: Valore numerico
            unita_misura: Unità di misura (es: "bpm")
            warn_only: Se True, restituisce warning invece di errori
            
        Returns:
            Tuple (is_valid, lista_errori_warning)
        """
        errori = []
        
        # Normalizza tipo_metrica (rimuovi spazi extra, case insensitive)
        tipo_metrica_norm = tipo_metrica.strip()
        
        # Cerca corrispondenza (case insensitive)
        metrica_config = None
        for tipo_key, config in MetricValidator.METRICHE_VALIDE.items():
            if tipo_key.lower() == tipo_metrica_norm.lower():
                metrica_config = config
                tipo_metrica_norm = tipo_key  # Usa la chiave normalizzata
                break
        
        # Se metrica non trovata, warning ma non errore (potrebbe essere metrica custom)
        if not metrica_config:
            if warn_only:
                errori.append(
                    f"⚠️ Tipo metrica '{tipo_metrica}' non riconosciuto. "
                    f"Verifica coerenza con unità di misura '{unita_misura}'"
                )
            else:
                errori.append(
                    f"Tipo metrica '{tipo_metrica}' non riconosciuto. "
                    f"Metriche valide: {', '.join(MetricValidator.METRICHE_VALIDE.keys())}"
                )
            return (False, errori) if not warn_only else (True, errori)
        
        # 1. VALIDAZIONE: Coerenza unità di misura
        unita_norm = unita_misura.strip().lower()
        unita_valide_norm = [u.lower() for u in metrica_config["unita_valide"]]
        
        if unita_norm not in unita_valide_norm:
            errori.append(
                f"❌ Unità di misura '{unita_misura}' non valida per '{tipo_metrica}'. "
                f"Unità valide: {', '.join(metrica_config['unita_valide'])}"
            )
            if not warn_only:
                return (False, errori)
        
        # 2. VALIDAZIONE: Range clinico
        range_min = metrica_config["range_min"]
        range_max = metrica_config["range_max"]
        
        if valore < range_min:
            errori.append(
                f"⚠️ Valore {valore} {unita_misura} inferiore al range clinico minimo "
                f"({range_min} {unita_misura}) per '{tipo_metrica}'. "
                f"Verifica se il valore è corretto."
            )
            if not warn_only:
                return (False, errori)
        
        if valore > range_max:
            errori.append(
                f"⚠️ Valore {valore} {unita_misura} superiore al range clinico massimo "
                f"({range_max} {unita_misura}) per '{tipo_metrica}'. "
                f"Verifica se il valore è corretto."
            )
            if not warn_only:
                return (False, errori)
        
        # 3. VALIDAZIONE: Valore numerico valido
        try:
            InputSanitizer.sanitize_number(valore)
        except ValueError as e:
            errori.append(f"❌ Valore non valido: {str(e)}")
            if not warn_only:
                return (False, errori)
        
        # Se arriviamo qui, la metrica è valida (con eventuali warning)
        return (True, errori)
    
    @staticmethod
    def get_metrica_info(tipo_metrica: str) -> Optional[Dict]:
        """
        Ottiene informazioni su una metrica.
        
        Args:
            tipo_metrica: Tipo di metrica
            
        Returns:
            Dizionario con info metrica o None se non trovata
        """
        for tipo_key, config in MetricValidator.METRICHE_VALIDE.items():
            if tipo_key.lower() == tipo_metrica.strip().lower():
                return {
                    "tipo": tipo_key,
                    "unita_valide": config["unita_valide"],
                    "range_min": config["range_min"],
                    "range_max": config["range_max"],
                    "descrizione": config["descrizione"]
                }
        return None
    
    @staticmethod
    def get_tipologie_metriche() -> List[str]:
        """Restituisce lista di tutte le tipologie di metriche valide"""
        return list(MetricValidator.METRICHE_VALIDE.keys())
