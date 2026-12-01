import time
from datetime import datetime, timedelta

class QuotaManager:
    def __init__(self):
        self.requests_history = []
        self.daily_limit = 50  # Modifica in base alla tua quota
        self.rate_limit = 10   # Richieste per minuto
    
    def can_make_request(self):
        """Controlla se possiamo fare una nuova richiesta"""
        now = datetime.now()
        
        # 1. Controlla rate limit (richieste/minuto)
        minute_ago = now - timedelta(minutes=1)
        recent_requests = [r for r in self.requests_history if r > minute_ago]
        if len(recent_requests) >= self.rate_limit:
            return False, f"Rate limit: {len(recent_requests)} richieste nell'ultimo minuto"
        
        # 2. Controlla quota giornaliera
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today_requests = [r for r in self.requests_history if r > today]
        if len(today_requests) >= self.daily_limit:
            return False, f"Quota giornaliera esaurita: {len(today_requests)}/{self.daily_limit}"
        
        return True, "OK"
    
    def record_request(self, tokens_used=0):
        """Registra una richiesta"""
        self.requests_history.append(datetime.now())
        # Mantieni solo gli ultimi 1000 record
        if len(self.requests_history) > 1000:
            self.requests_history = self.requests_history[-1000:]
    
    def get_quota_info(self):
        """Ottieni info sulla quota"""
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        minute_ago = now - timedelta(minutes=1)
        
        today_requests = [r for r in self.requests_history if r > today]
        recent_requests = [r for r in self.requests_history if r > minute_ago]
        
        return {
            'today_used': len(today_requests),
            'today_limit': self.daily_limit,
            'minute_used': len(recent_requests),
            'minute_limit': self.rate_limit,
            'remaining_today': max(0, self.daily_limit - len(today_requests))
        }