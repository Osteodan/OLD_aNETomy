"""
Sistema di tracking token e costi per API Gemini
Basato su: https://ai.google.dev/gemini-api/docs/tokens?hl=it&lang=python
"""
import logging
import json
import os
from typing import Optional, Dict
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

class TokenCostTracker:
    """
    Calcola i costi delle chiamate API Gemini basandosi sui token utilizzati.
    
    ⚠️ IMPORTANTE: Verifica sempre i prezzi aggiornati su:
    - https://ai.google.dev/pricing
    - https://cloud.google.com/vertex-ai/pricing
    
    Prezzi attuali (per 1M token) - Aggiornati (riferimento Google AI):
    - Gemini 2.5 Flash-Lite: Input $0.10, Output $0.40
    - Gemini 2.5 Flash: Input $0.30, Output $2.50
    - Gemini 2.5 Pro: Input $1.25, Output $10.00
    - Gemini 3.1 Pro preview: stesso ordine di grandezza Pro (verificare listino; aggiornare da pricing)
    - Gemma 4 (26B MoE / 31B): placeholder in _DEFAULT_PRICING — allineare a listino Gemma su ai.google.dev/pricing
    - Gemini 3.0 Flash: Input $0.10, Output $0.40 (fallback legacy; verificare su pricing)
    - Gemini 1.5 Flash: Input $0.075, Output $0.30
    - Gemini 1.5 Pro: Input $1.25, Output $5.00
    - Gemini Pro: Input $0.50, Output $1.50
    
    Nota: I prezzi possono variare in base a:
    - Regione (EU, US, etc.)
    - Tipo di utilizzo (on-demand vs committed use)
    - Promozioni o sconti attivi
    - Periodo gratuito (90 giorni) - i costi vengono comunque calcolati per proiezione
    """
    
    # Prezzi di default (hardcoded) - usati come fallback
    # Fonte: https://ai.google.dev/pricing (verificare periodicamente)
    # Ultimo aggiornamento: tabella ufficiale modelli 2.5 (Flash-Lite / Flash / Pro)
    _DEFAULT_PRICING = {
        'gemini-2.5-flash-lite': {'input': 0.10, 'output': 0.40},
        'gemini-2.5-flash': {'input': 0.30, 'output': 2.50},
        'gemini-2.5-pro': {'input': 1.25, 'output': 10.00},
        'gemini-3.0-flash': {'input': 0.10, 'output': 0.40},
        'gemini-1.5-flash': {'input': 0.075, 'output': 0.30},
        'gemini-1.5-pro': {'input': 1.25, 'output': 5.00},
        'gemini-pro': {'input': 0.50, 'output': 1.50},
        'gemini-3.1-pro-preview': {'input': 1.25, 'output': 10.00},
        'models/gemini-3.1-pro-preview': {'input': 1.25, 'output': 10.00},
        # Gemma 4 hosted (Gemini API): verificare https://ai.google.dev/pricing — placeholder sotto Flash/Pro
        'gemma-4-26b-a4b-it': {'input': 0.12, 'output': 0.45},
        'gemma-4-31b-it': {'input': 0.35, 'output': 2.00},
        'models/gemma-4-26b-a4b-it': {'input': 0.12, 'output': 0.45},
        'models/gemma-4-31b-it': {'input': 0.35, 'output': 2.00},
        'models/gemini-2.5-flash-lite': {'input': 0.10, 'output': 0.40},
        'models/gemini-2.5-flash': {'input': 0.30, 'output': 2.50},
        'models/gemini-2.5-pro': {'input': 1.25, 'output': 10.00},
        'models/gemini-3.0-flash': {'input': 0.10, 'output': 0.40},
        'models/gemini-1.5-flash': {'input': 0.075, 'output': 0.30},
        'models/gemini-1.5-pro': {'input': 1.25, 'output': 5.00},
        'models/gemini-pro': {'input': 0.50, 'output': 1.50},
    }
    
    # Cache per i prezzi caricati
    _PRICING_CACHE = None
    _PRICING_CACHE_TIMESTAMP = None
    
    @classmethod
    def _get_pricing_file_path(cls) -> Path:
        """Restituisce il percorso del file di configurazione prezzi"""
        # Usa la stessa directory del database (data/)
        from core.config import Config
        data_dir = Path(Config.DB_PATH).parent
        return data_dir / "gemini_pricing.json"
    
    @classmethod
    def _load_pricing_from_file(cls) -> Optional[Dict]:
        """Carica i prezzi da file JSON esterno"""
        try:
            pricing_file = cls._get_pricing_file_path()
            if pricing_file.exists():
                with open(pricing_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Valida struttura
                    if isinstance(data, dict):
                        # Valida che ogni entry abbia 'input' e 'output'
                        validated = {}
                        for key, value in data.items():
                            if isinstance(value, dict) and 'input' in value and 'output' in value:
                                validated[key] = {
                                    'input': float(value['input']),
                                    'output': float(value['output'])
                                }
                        if validated:
                            logger.info(f"✅ Prezzi caricati da file: {pricing_file}")
                            return validated
                    logger.warning(f"⚠️ Formato file prezzi non valido: {pricing_file}")
        except Exception as e:
            logger.warning(f"⚠️ Errore caricamento prezzi da file: {e}")
        return None
    
    @classmethod
    def _get_pricing(cls) -> Dict:
        """Restituisce i prezzi (da file se disponibile, altrimenti default)"""
        # Usa cache per evitare letture multiple
        if cls._PRICING_CACHE is not None:
            return cls._PRICING_CACHE
        
        # Prova a caricare da file
        file_pricing = cls._load_pricing_from_file()
        if file_pricing:
            cls._PRICING_CACHE = file_pricing
            cls._PRICING_CACHE_TIMESTAMP = datetime.now()
            return file_pricing
        
        # Fallback ai prezzi default
        cls._PRICING_CACHE = cls._DEFAULT_PRICING.copy()
        return cls._PRICING_CACHE
    
    @classmethod
    def reload_pricing(cls):
        """Ricarica i prezzi da file (utile dopo aggiornamenti)"""
        cls._PRICING_CACHE = None
        cls._PRICING_CACHE_TIMESTAMP = None
        return cls._get_pricing()
    
    @classmethod
    def save_pricing_to_file(cls, pricing: Dict) -> bool:
        """Salva i prezzi in un file JSON"""
        try:
            pricing_file = cls._get_pricing_file_path()
            # Crea directory se non esiste
            pricing_file.parent.mkdir(parents=True, exist_ok=True)
            
            # Aggiungi metadata
            data = {
                '_metadata': {
                    'last_updated': datetime.now().isoformat(),
                    'source': 'Admin interface',
                    'note': 'Prezzi aggiornati manualmente. Verifica sempre https://ai.google.dev/pricing'
                },
                **pricing
            }
            
            with open(pricing_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            # Ricarica cache
            cls.reload_pricing()
            logger.info(f"✅ Prezzi salvati in: {pricing_file}")
            return True
        except Exception as e:
            logger.error(f"❌ Errore salvataggio prezzi: {e}")
            return False
    
    @classmethod
    def get_pricing_file_info(cls) -> Dict:
        """Restituisce informazioni sul file di configurazione prezzi"""
        pricing_file = cls._get_pricing_file_path()
        info = {
            'file_path': str(pricing_file),
            'exists': pricing_file.exists(),
            'using_file': False,
            'last_updated': None
        }
        
        if pricing_file.exists():
            try:
                with open(pricing_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if '_metadata' in data:
                        info['using_file'] = True
                        info['last_updated'] = data['_metadata'].get('last_updated')
            except:
                pass
        
        return info
    
    @staticmethod
    def get_pricing(model_name: str) -> Dict[str, float]:
        """
        Restituisce i prezzi per un modello specifico.
        
        Args:
            model_name: Nome del modello (es. 'gemini-2.5-flash')
            
        Returns:
            Dict con 'input' e 'output' prices per 1M token
        """
        # Carica prezzi (da file o default)
        pricing = TokenCostTracker._get_pricing()
        
        # Normalizza nome modello
        model_key = model_name.lower()
        
        # Cerca match esatto
        if model_key in pricing:
            return pricing[model_key]
        
        # Cerca match parziale
        for key, prices in pricing.items():
            if key.startswith('_metadata'):
                continue  # Salta metadata
            if key.replace('models/', '') in model_key or model_key in key:
                return prices
        
        # Default: usa prezzi Gemini 2.5 Flash
        logger.warning(f"Prezzi non trovati per modello {model_name}, uso default (2.5-flash)")
        default_pricing = pricing.get('gemini-2.5-flash', TokenCostTracker._DEFAULT_PRICING['gemini-2.5-flash'])
        return default_pricing
    
    @staticmethod
    def calculate_cost(
        model_name: str,
        prompt_token_count: int,
        candidates_token_count: int,
        thoughts_token_count: int = 0,
        cached_content_token_count: int = 0
    ) -> Dict[str, float]:
        """
        Calcola il costo totale di una chiamata API.
        
        Args:
            model_name: Nome del modello utilizzato
            prompt_token_count: Token di input (prompt)
            candidates_token_count: Token di output (risposta)
            thoughts_token_count: Token usati per thinking (modelli 2.5+)
            cached_content_token_count: Token dalla cache (se usata)
            
        Returns:
            Dict con:
            - 'input_cost': Costo token input (prompt − cache, tariffa input)
            - 'output_cost': Costo **tutto** l'output fatturabile (candidati + thinking) alla tariffa output
            - 'thoughts_cost': Solo quota stimata dei thinking alla tariffa **output** (sottoinsieme di output_cost; informativo)
            - 'cached_cost': Token cache (approssimazione)
            - 'total_cost': Costo totale (in dollari)
            - 'total_tokens': Totale token utilizzati
        
        Nota pricing Google (Gemini 2.5): la tabella indica "Output price (including thinking tokens)":
        i thinking token vanno tariffati come **output**, non come input. Sommare candidati + thinking
        ed applicare `pricing['output']` (evita sottostima rispetto a fatturazione GCP).
        """
        pricing = TokenCostTracker.get_pricing(model_name)
        
        pt = int(prompt_token_count or 0)
        cand = int(candidates_token_count or 0)
        th = int(thoughts_token_count or 0)
        cach = int(cached_content_token_count or 0)
        
        # Input: prompt meno cache (i token in cache sono spesso tariffati diversamente; usiamo stima)
        input_tokens = pt - cach
        input_cost = (max(input_tokens, 0) / 1_000_000) * pricing['input']
        
        cached_cost = (cach / 1_000_000) * (pricing['input'] * 0.1)  # stima; la fattura GCP ha SKU dedicati
        
        # Output: visibile + thinking, entrambi alla tariffa output (allineato a documentazione Google)
        output_tokens_billed = cand + th
        output_cost = (output_tokens_billed / 1_000_000) * pricing['output']
        # Quota attribuibile ai soli thinking (solo per audit/UI; già inclusa in output_cost)
        thoughts_cost = (th / 1_000_000) * pricing['output']
        
        total_cost = input_cost + output_cost + cached_cost
        total_tokens = pt + cand + th
        
        return {
            'input_cost': round(input_cost, 6),
            'output_cost': round(output_cost, 6),
            'thoughts_cost': round(thoughts_cost, 6),
            'cached_cost': round(cached_cost, 6),
            'total_cost': round(total_cost, 6),
            'total_tokens': total_tokens,
            'prompt_tokens': pt,
            'output_tokens': cand,
            'thoughts_tokens': th,
            'cached_tokens': cach
        }
    
    @classmethod
    def total_cost_usd_from_aggregated_tokens(
        cls,
        model_name: Optional[str],
        sum_prompt: int,
        sum_output: int,
        sum_thoughts: int = 0,
        sum_cached: int = 0,
    ) -> float:
        """
        Costo USD con le tariffe correnti (default o gemini_pricing.json) da totali token
        aggregati per un modello. Utile per report che non devono usare total_cost_usd storico.
        """
        name = (model_name or "").strip() or "gemini-2.5-flash"
        d = cls.calculate_cost(
            name,
            int(sum_prompt or 0),
            int(sum_output or 0),
            int(sum_thoughts or 0),
            int(sum_cached or 0),
        )
        return float(d["total_cost"])
    
    @staticmethod
    def extract_usage_metadata(response) -> Optional[Dict]:
        """
        Estrae i metadati di utilizzo dalla risposta Gemini.
        
        Args:
            response: Oggetto risposta da model.generate_content()
            
        Returns:
            Dict con token counts o None se non disponibile
        """
        if not response:
            return None
        
        # Prova a estrarre usage_metadata
        if hasattr(response, 'usage_metadata') and response.usage_metadata:
            metadata = response.usage_metadata
            return {
                'prompt_token_count': getattr(metadata, 'prompt_token_count', 0),
                'candidates_token_count': getattr(metadata, 'candidates_token_count', 0),
                'total_token_count': getattr(metadata, 'total_token_count', 0),
                'thoughts_token_count': getattr(metadata, 'thoughts_token_count', 0) if hasattr(metadata, 'thoughts_token_count') else 0,
                'cached_content_token_count': getattr(metadata, 'cached_content_token_count', 0) if hasattr(metadata, 'cached_content_token_count') else 0,
            }
        
        return None
    
    @staticmethod
    def format_cost(cost_dict: Dict) -> str:
        """
        Formatta i costi in una stringa leggibile.
        
        Args:
            cost_dict: Dict restituito da calculate_cost()
            
        Returns:
            Stringa formattata con dettagli costi
        """
        return (
            f"💰 Costo: ${cost_dict['total_cost']:.6f} | "
            f"Token: {cost_dict['total_tokens']:,} "
            f"(Input: {cost_dict['prompt_tokens']:,}, "
            f"Output: {cost_dict['output_tokens']:,}"
            + (f", Thoughts: {cost_dict['thoughts_tokens']:,}" if cost_dict['thoughts_tokens'] > 0 else "")
            + ")"
        )
