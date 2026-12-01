"""
Sistema di Monitoring e Metriche per FASE 1
Tracking metriche operative per monitoring
"""
from datetime import datetime
from typing import Dict, List, Optional
import sqlite3

class MetricsCollector:
    """Raccoglitore di metriche per monitoring"""
    
    # Metriche FASE 1
    METRICS = [
        # Session metrics
        'session.expired.count',  # Sessioni scadute
        'session.refreshed.count',  # Sessioni rinnovate
        'session.timeout.count',  # Sessioni scadute per inattività
        'session.created.count',  # Nuove sessioni create
        
        # Login metrics
        'login.success.count',  # Login riusciti
        'login.failed.count',  # Login falliti
        'login.failed.rate_limited',  # Login bloccati da rate limiting
        'login.success.rate',  # Tasso di successo login
        
        # Rate limiting metrics
        'rate_limit.triggered.count',  # Rate limit attivati
        'rate_limit.by_username.count',  # Rate limit per username
        'rate_limit.by_ip.count',  # Rate limit per IP
        
        # Dependency metrics
        'dependency.vulnerabilities.critical',  # Vulnerabilità critiche
        'dependency.vulnerabilities.high',  # Vulnerabilità alte
        'dependency.scan.last_run',  # Ultima scansione
    ]
    
    def __init__(self, db_manager):
        self.db = db_manager
        self._ensure_metrics_table()
    
    def _ensure_metrics_table(self):
        """Crea tabella metriche se non esiste"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    metric_name TEXT NOT NULL,
                    metric_value REAL,
                    metric_count INTEGER DEFAULT 0,
                    labels TEXT,  -- JSON per labels aggiuntive
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    date_key TEXT  -- Chiave univoca: metric_name + labels + DATE(timestamp)
                )
            ''')
            # Crea indice unico per date_key
            cursor.execute('''
                CREATE UNIQUE INDEX IF NOT EXISTS idx_metrics_unique 
                ON metrics(metric_name, labels, date_key)
            ''')
            conn.commit()
    
    def increment(self, metric_name: str, labels: Optional[Dict] = None, count: int = 1):
        """
        Incrementa un contatore metrica.
        
        Args:
            metric_name: Nome metrica
            labels: Labels aggiuntive (dict)
            count: Valore incremento (default 1)
        """
        import json
        labels_json = json.dumps(labels) if labels else None
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            date_key = datetime.now().strftime('%Y-%m-%d')  # Chiave univoca per data
            cursor.execute('''
                INSERT INTO metrics (metric_name, metric_count, labels, timestamp, date_key)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?)
                ON CONFLICT(metric_name, labels, date_key) 
                DO UPDATE SET metric_count = metric_count + ?
            ''', (metric_name, count, labels_json, date_key, count))
            conn.commit()
    
    def set(self, metric_name: str, value: float, labels: Optional[Dict] = None):
        """
        Imposta valore metrica (gauge).
        
        Args:
            metric_name: Nome metrica
            value: Valore
            labels: Labels aggiuntive (dict)
        """
        import json
        labels_json = json.dumps(labels) if labels else None
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            date_key = datetime.now().strftime('%Y-%m-%d')  # Chiave univoca per data
            cursor.execute('''
                INSERT INTO metrics (metric_name, metric_value, labels, timestamp, date_key)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?)
                ON CONFLICT(metric_name, labels, date_key) 
                DO UPDATE SET metric_value = ?
            ''', (metric_name, value, labels_json, date_key, value))
            conn.commit()
    
    def get_metric(self, metric_name: str, labels: Optional[Dict] = None, hours: int = 24) -> Optional[float]:
        """
        Recupera valore metrica.
        
        Args:
            metric_name: Nome metrica
            labels: Labels aggiuntive (dict)
            hours: Ore di lookback (default 24)
            
        Returns:
            Valore metrica o None
        """
        import json
        labels_json = json.dumps(labels) if labels else None
        
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT metric_value, metric_count 
                FROM metrics 
                WHERE metric_name = ? 
                AND labels = ?
                AND timestamp > datetime('now', '-' || ? || ' hours')
                ORDER BY timestamp DESC
                LIMIT 1
            ''', (metric_name, labels_json, hours))
            
            result = cursor.fetchone()
            if result:
                return result[0] if result[0] is not None else result[1]
            return None
    
    def get_metrics_summary(self, hours: int = 24) -> Dict[str, float]:
        """
        Recupera riepilogo metriche.
        
        Args:
            hours: Ore di lookback (default 24)
            
        Returns:
            Dict con metrica -> valore
        """
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT metric_name, 
                       SUM(metric_count) as total_count,
                       AVG(metric_value) as avg_value
                FROM metrics 
                WHERE timestamp > datetime('now', '-' || ? || ' hours')
                GROUP BY metric_name
            ''', (hours,))
            
            results = cursor.fetchall()
            summary = {}
            for row in results:
                metric_name, count, value = row
                summary[metric_name] = count if count else value
            
            return summary
