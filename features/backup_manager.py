import os
import shutil
import gc
from datetime import datetime

class BackupManager:
    """Gestore avanzato per operazioni di backup e ripristino"""
    
    def __init__(self, db_manager):
        self.db = db_manager
    
    def create_backup(self, backup_type='completo', user_id=None):
        """Crea un backup del database"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_filename = f"anetomy_backup_{timestamp}_{backup_type}.db"
            
            # Crea una copia del database
            backup_path = os.path.join("backups", backup_filename)
            os.makedirs("backups", exist_ok=True)
            
            # Copia il database
            shutil.copy2(self.db.db_path, backup_path)
            
            # Registra nel database
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                file_size = os.path.getsize(backup_path)
                
                cursor.execute('''
                    INSERT INTO backup_log (user_id, nome_file, dimensione, tipo_backup, note)
                    VALUES (?, ?, ?, ?, ?)
                ''', (user_id, backup_filename, file_size, backup_type, f'Backup {backup_type} automatico'))
                
                conn.commit()
            
            return backup_filename, file_size
        except Exception as e:
            return None, None
    
    def get_backup_list(self):
        """Ottiene la lista dei backup"""
        with self.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                SELECT b.*, u.username 
                FROM backup_log b
                LEFT JOIN utenti u ON b.user_id = u.id
                ORDER BY b.data_backup DESC
                LIMIT 50
            ''')
            
            backups = cursor.fetchall()
            
            columns = ['id', 'user_id', 'nome_file', 'dimensione', 'data_backup', 'tipo_backup', 'note', 'username']
            return [dict(zip(columns, backup)) for backup in backups]
    
    def restore_backup(self, backup_filename, user_id):
        """Ripristina un backup"""
        try:
            backup_path = os.path.join("backups", backup_filename)
            
            if not os.path.exists(backup_path):
                return False, "File di backup non trovato"
            
            # Chiudi tutte le connessioni al database
            gc.collect()
            
            # Sostituisci il database corrente con il backup
            shutil.copy2(backup_path, self.db.db_path)
            
            # Registra log
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO log_attivita (user_id, tipo_azione, descrizione)
                    VALUES (?, ?, ?)
                ''', (user_id, 'ripristino_backup', f'Ripristinato backup: {backup_filename}'))
                
                conn.commit()
            
            return True, "Backup ripristinato con successo"
        except Exception as e:
            return False, f"Errore durante il ripristino: {str(e)}"
    
    def cleanup_old_backups(self, days_to_keep=30):
        """Pulisce i backup più vecchi di un certo numero di giorni"""
        try:
            backup_dir = "backups"
            if not os.path.exists(backup_dir):
                return
            
            cutoff_time = datetime.now().timestamp() - (days_to_keep * 24 * 60 * 60)
            deleted_count = 0
            
            for filename in os.listdir(backup_dir):
                file_path = os.path.join(backup_dir, filename)
                if os.path.isfile(file_path) and filename.endswith('.db'):
                    file_time = os.path.getctime(file_path)
                    if file_time < cutoff_time:
                        os.remove(file_path)
                        deleted_count += 1
            
            return deleted_count
        except Exception as e:
            return 0