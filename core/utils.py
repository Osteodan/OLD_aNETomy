import secrets
import re
import hashlib
import socket
from datetime import datetime, timedelta


def get_local_ip() -> str:
    """Restituisce l'IP locale della macchina sulla rete (es. 192.168.1.50). Per QR portale da cellulare."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip or "127.0.0.1"
    except Exception:
        return "127.0.0.1"


class GeneratoreCodiciPaziente:
    """Sistema per generare codici paziente univoci alfanumerici semplici"""
    
    def __init__(self):
        pass
    
    def genera_codice_semplice(self):
        """
        Genera un codice paziente semplice alfanumerico: P-XXXXX
        """
        # Genera parte casuale alfanumerica
        parte_casuale = secrets.token_hex(3).upper()  # 6 caratteri esadecimali
        codice = f"P-{parte_casuale}"
        
        return codice
    
    def valida_codice_paziente(self, codice):
        """Valida il formato di un codice paziente"""
        if not codice or len(codice) < 3:
            return False
        
        # Pattern per codice semplice: P-XXXXX
        pattern_semplice = r'^P-[A-Z0-9]{6}$'
        
        return bool(re.match(pattern_semplice, codice))

class BackupManager:
    """
    Gestore per operazioni di backup con crittografia AES.
    FASE 0 - BLOCCO IMMEDIATO: Crittografia backup per compliance GDPR/HIPAA
    """
    
    def __init__(self, db_manager):
        self.db = db_manager
    
    def create_backup(self, backup_type='completo', user_id=None, user_role=None, paziente_model=None):
        """
        Crea un backup del database con crittografia AES (GDPR/HIPAA compliant).
        - Admin: backup completo
        - Supervisore: backup solo dei suoi pazienti e degli operatori che ha creato
        - Operatore: backup solo dei suoi pazienti
        
        FASE 0: Tutti i backup vengono automaticamente criptati con AES (Fernet).
        """
        try:
            import shutil
            import os
            import sqlite3
            from core.crypto_manager import CryptoManager
            
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # Determina il tipo di backup in base al ruolo
            if user_role == 'admin':
                backup_type_final = 'completo'
                backup_filename_base = f"anetomy_backup_{timestamp}_completo.db"
                note_backup = "Backup completo (admin) - Criptato AES"
            elif user_role == 'supervisore':
                backup_type_final = 'supervisore'
                backup_filename_base = f"anetomy_backup_{timestamp}_supervisore.db"
                note_backup = "Backup supervisore (pazienti propri e operatori) - Criptato AES"
            elif user_role == 'operatore':
                backup_type_final = 'operatore'
                backup_filename_base = f"anetomy_backup_{timestamp}_operatore.db"
                note_backup = "Backup operatore (pazienti propri) - Criptato AES"
            else:
                backup_type_final = backup_type
                backup_filename_base = f"anetomy_backup_{timestamp}_{backup_type}.db"
                note_backup = f"Backup {backup_type} - Criptato AES"
            
            # Crea directory backup se non esiste
            os.makedirs("backups", exist_ok=True)
            
            # Crea backup temporaneo non criptato
            backup_temp_path = os.path.join("backups", f"temp_{backup_filename_base}")
            
            # Se è admin, copia tutto il database
            if user_role == 'admin':
                shutil.copy2(self.db.db_path, backup_temp_path)
            else:
                # Crea un backup filtrato
                self._create_filtered_backup(backup_temp_path, user_id, user_role, paziente_model)
            
            # 🔒 FASE 0: Crittografia backup con AES (GDPR/HIPAA compliance)
            backup_filename_encrypted = f"{backup_filename_base}.encrypted"
            backup_encrypted_path = os.path.join("backups", backup_filename_encrypted)
            
            try:
                # Leggi il file backup
                with open(backup_temp_path, 'rb') as f:
                    backup_data = f.read()
                
                # Cripta il backup
                encrypted_data = CryptoManager.encrypt_backup_file(backup_data)
                
                # Salva backup criptato
                with open(backup_encrypted_path, 'wb') as f:
                    f.write(encrypted_data)
                
                # Rimuovi backup temporaneo non criptato
                if os.path.exists(backup_temp_path):
                    os.remove(backup_temp_path)
                
                file_size = os.path.getsize(backup_encrypted_path)
                
            except Exception as e:
                # Se la crittografia fallisce, rimuovi file temporaneo e fallisci
                if os.path.exists(backup_temp_path):
                    os.remove(backup_temp_path)
                print(f"⚠️ Errore crittografia backup: {e}")
                raise
            
            # Registra nel database (nome file criptato)
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO backup_log (user_id, nome_file, dimensione, tipo_backup, note)
                    VALUES (?, ?, ?, ?, ?)
                ''', (user_id, backup_filename_encrypted, file_size, backup_type_final, note_backup))
                
                conn.commit()
            
            return backup_filename_encrypted, file_size
        except Exception as e:
            print(f"⚠️ Errore nella creazione backup: {e}")
            import traceback
            traceback.print_exc()
            return None, None
    
    def _create_filtered_backup(self, backup_path, user_id, user_role, paziente_model):
        """
        Crea un backup filtrato con solo i dati accessibili all'utente
        """
        import sqlite3
        
        # Crea un nuovo database per il backup
        backup_conn = sqlite3.connect(backup_path)
        backup_cursor = backup_conn.cursor()
        
        # Ottieni i pazienti accessibili
        if paziente_model:
            pazienti_ids = paziente_model._get_pazienti_accessibili_ids(user_id, user_role)
        else:
            # Fallback: se non abbiamo paziente_model, usa query diretta
            with self.db.get_connection() as conn:
                cursor = conn.cursor()
                if user_role == 'operatore':
                    cursor.execute('''
                        SELECT DISTINCT p.id
                        FROM pazienti p
                        WHERE (p.terapista_referente_id = ? OR p.id IN (
                               SELECT poa.paziente_id 
                               FROM pazienti_operatori_autorizzati poa 
                               WHERE poa.operatore_id = ?
                           ))
                           AND p.data_eliminazione IS NULL
                    ''', (str(user_id), user_id))
                elif user_role == 'supervisore':
                    # Pazienti del supervisore + pazienti degli operatori che ha creato
                    cursor.execute('''
                        SELECT DISTINCT p.id
                        FROM pazienti p
                        WHERE (p.terapista_referente_id = ?
                           OR p.id IN (
                               SELECT poa.paziente_id 
                               FROM pazienti_operatori_autorizzati poa 
                               WHERE poa.operatore_id = ?
                           )
                           OR p.terapista_referente_id IN (
                               SELECT u.id FROM utenti u WHERE u.creato_da = ? AND u.ruolo = 'operatore'
                           )
                           OR p.id IN (
                               SELECT DISTINCT poa.paziente_id
                               FROM pazienti_operatori_autorizzati poa
                               INNER JOIN utenti u ON poa.operatore_id = u.id
                               WHERE u.creato_da = ? AND u.ruolo = 'operatore'
                           ))
                           AND p.data_eliminazione IS NULL
                    ''', (str(user_id), user_id, user_id, user_id))
                else:
                    pazienti_ids = []
                pazienti_ids = [row[0] for row in cursor.fetchall()]
        
        if not pazienti_ids:
            # Nessun paziente accessibile, crea database vuoto con struttura
            self._copy_database_structure(backup_conn)
            backup_conn.commit()
            backup_conn.close()
            return
        
        # Copia la struttura del database
        self._copy_database_structure(backup_conn)
        
        # Copia i dati filtrati
        with self.db.get_connection() as source_conn:
            source_cursor = source_conn.cursor()
            
            # Copia pazienti
            if pazienti_ids:
                placeholders = ','.join(['?'] * len(pazienti_ids))
                try:
                    source_cursor.execute(f'''
                        SELECT * FROM pazienti WHERE id IN ({placeholders})
                    ''', pazienti_ids)
                    
                    pazienti_data = source_cursor.fetchall()
                    if pazienti_data:
                        source_cursor.execute("PRAGMA table_info(pazienti)")
                        columns = [col[1] for col in source_cursor.fetchall()]
                        columns_str = ', '.join(columns)
                        placeholders_str = ', '.join(['?'] * len(columns))
                        
                        for paziente in pazienti_data:
                            try:
                                backup_cursor.execute(f'''
                                    INSERT INTO pazienti ({columns_str}) VALUES ({placeholders_str})
                                ''', paziente)
                            except Exception as e:
                                print(f"⚠️ Errore inserimento paziente {paziente[0]}: {e}")
                                continue
                except Exception as e:
                    print(f"⚠️ Errore query pazienti: {e}")
                    raise
            
            # Copia colloqui dei pazienti accessibili
            if pazienti_ids:
                try:
                    source_cursor.execute(f'''
                        SELECT * FROM colloqui WHERE paziente_id IN ({placeholders})
                    ''', pazienti_ids)
                    
                    colloqui_data = source_cursor.fetchall()
                    if colloqui_data:
                        source_cursor.execute("PRAGMA table_info(colloqui)")
                        columns = [col[1] for col in source_cursor.fetchall()]
                        columns_str = ', '.join(columns)
                        placeholders_str = ', '.join(['?'] * len(columns))
                        
                        for colloquio in colloqui_data:
                            try:
                                backup_cursor.execute(f'''
                                    INSERT INTO colloqui ({columns_str}) VALUES ({placeholders_str})
                                ''', colloquio)
                            except Exception as e:
                                print(f"⚠️ Errore inserimento colloquio {colloquio[0]}: {e}")
                                continue
                except Exception as e:
                    print(f"⚠️ Errore query colloqui: {e}")
                    # Continua anche se ci sono errori
            
            # Copia analisi dei colloqui accessibili
            if colloqui_data:
                colloqui_ids = [c[0] for c in colloqui_data]  # ID dei colloqui
                if colloqui_ids:
                    placeholders_coll = ','.join(['?'] * len(colloqui_ids))
                    try:
                        source_cursor.execute(f'''
                            SELECT * FROM analisi WHERE colloquio_id IN ({placeholders_coll})
                        ''', colloqui_ids)
                        
                        analisi_data = source_cursor.fetchall()
                        if analisi_data:
                            source_cursor.execute("PRAGMA table_info(analisi)")
                            columns = [col[1] for col in source_cursor.fetchall()]
                            columns_str = ', '.join(columns)
                            placeholders_str = ', '.join(['?'] * len(columns))
                            
                            for analisi in analisi_data:
                                try:
                                    backup_cursor.execute(f'''
                                        INSERT INTO analisi ({columns_str}) VALUES ({placeholders_str})
                                    ''', analisi)
                                except Exception as e:
                                    print(f"⚠️ Errore inserimento analisi {analisi[0]}: {e}")
                                    continue
                    except Exception as e:
                        print(f"⚠️ Errore query analisi: {e}")
                        # Continua anche se ci sono errori
            
            # Copia followup dei pazienti accessibili
            if pazienti_ids:
                try:
                    source_cursor.execute(f'''
                        SELECT * FROM followup WHERE paziente_id IN ({placeholders})
                    ''', pazienti_ids)
                    
                    followup_data = source_cursor.fetchall()
                    if followup_data:
                        source_cursor.execute("PRAGMA table_info(followup)")
                        columns = [col[1] for col in source_cursor.fetchall()]
                        columns_str = ', '.join(columns)
                        placeholders_str = ', '.join(['?'] * len(columns))
                        
                        for fup in followup_data:
                            try:
                                backup_cursor.execute(f'''
                                    INSERT INTO followup ({columns_str}) VALUES ({placeholders_str})
                                ''', fup)
                            except Exception as e:
                                print(f"⚠️ Errore inserimento followup {fup[0]}: {e}")
                                continue
                except Exception as e:
                    print(f"⚠️ Errore query followup: {e}")
                    # Continua anche se ci sono errori
            
            # Copia pazienti_operatori_autorizzati per i pazienti accessibili
            if pazienti_ids:
                try:
                    source_cursor.execute(f'''
                        SELECT * FROM pazienti_operatori_autorizzati WHERE paziente_id IN ({placeholders})
                    ''', pazienti_ids)
                    
                    poa_data = source_cursor.fetchall()
                    if poa_data:
                        source_cursor.execute("PRAGMA table_info(pazienti_operatori_autorizzati)")
                        columns = [col[1] for col in source_cursor.fetchall()]
                        columns_str = ', '.join(columns)
                        placeholders_str = ', '.join(['?'] * len(columns))
                        
                        for poa in poa_data:
                            try:
                                backup_cursor.execute(f'''
                                    INSERT INTO pazienti_operatori_autorizzati ({columns_str}) VALUES ({placeholders_str})
                                ''', poa)
                            except Exception as e:
                                print(f"⚠️ Errore inserimento poa: {e}")
                                continue
                except Exception as e:
                    print(f"⚠️ Errore query pazienti_operatori_autorizzati: {e}")
                    # Continua anche se questa tabella non esiste o ha errori
        
        try:
            backup_conn.commit()
        except Exception as e:
            print(f"⚠️ Errore commit backup: {e}")
            backup_conn.rollback()
        finally:
            backup_conn.close()
    
    def _copy_database_structure(self, backup_conn):
        """Copia la struttura delle tabelle nel database di backup"""
        backup_cursor = backup_conn.cursor()
        
        # Ottieni tutte le CREATE TABLE statements dal database originale
        with self.db.get_connection() as source_conn:
            source_cursor = source_conn.cursor()
            
            # Ottieni lista tabelle (escludi tabelle di sistema SQLite)
            source_cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
            tables = [row[0] for row in source_cursor.fetchall()]
            
            for table in tables:
                try:
                    # Ottieni CREATE TABLE statement
                    source_cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))
                    create_stmt = source_cursor.fetchone()
                    if create_stmt and create_stmt[0]:
                        # Rimuovi riferimenti a FOREIGN KEY che potrebbero causare problemi
                        create_sql = create_stmt[0]
                        backup_cursor.execute(create_sql)
                except Exception as e:
                    print(f"⚠️ Errore creazione tabella {table}: {e}")
                    continue
            
            # Copia indici (escludi indici di sistema)
            try:
                source_cursor.execute("SELECT sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")
                indexes = source_cursor.fetchall()
                for idx in indexes:
                    if idx[0]:
                        try:
                            backup_cursor.execute(idx[0])
                        except Exception as e:
                            print(f"⚠️ Errore creazione indice: {e}")
                            pass  # Ignora errori su indici duplicati
            except Exception as e:
                print(f"⚠️ Errore copia indici: {e}")
    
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
        """
        Ripristina un backup (supporta backup criptati e non criptati).
        FASE 0: Decrittografia automatica se backup è criptato.
        """
        try:
            import shutil
            import os
            import gc
            from core.crypto_manager import CryptoManager
            
            backup_path = os.path.join("backups", backup_filename)
            
            if not os.path.exists(backup_path):
                return False, "File di backup non trovato"
            
            # Leggi il file backup
            with open(backup_path, 'rb') as f:
                backup_data = f.read()
            
            # 🔒 FASE 0: Verifica se il backup è criptato (estensione .encrypted o contenuto)
            is_encrypted = backup_filename.endswith('.encrypted')
            
            if is_encrypted:
                # Decripta il backup
                decrypted_data = CryptoManager.decrypt_backup_file(backup_data)
                if decrypted_data is None:
                    return False, "Errore nella decrittografia del backup. Verifica ENCRYPTION_KEY."
                backup_data = decrypted_data
            
            # Chiudi tutte le connessioni al database
            gc.collect()
            
            # Salva backup decriptato temporaneamente
            temp_backup_path = backup_path + ".temp"
            with open(temp_backup_path, 'wb') as f:
                f.write(backup_data)
            
            # Sostituisci il database corrente con il backup
            shutil.copy2(temp_backup_path, self.db.db_path)
            
            # Rimuovi file temporaneo
            if os.path.exists(temp_backup_path):
                os.remove(temp_backup_path)
            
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