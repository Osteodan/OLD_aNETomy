#!/usr/bin/env python3
"""
Test Backup Encryption
FASE 0 - BLOCCO IMMEDIATO: Verifica crittografia backup
"""
import tempfile
import os
import sys

# Aggiungi il path del progetto
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from core.utils import BackupManager
from core.database import DatabaseManager

def test_backup_encryption():
    """Test che i backup siano automaticamente criptati"""
    print("[TEST] Backup Encryption...")
    
    # Crea DB temporaneo
    temp_db = tempfile.NamedTemporaryFile(delete=False, suffix='.db')
    temp_db.close()
    
    try:
        db = DatabaseManager(temp_db.name)
        db.init_all_databases()
        backup_mgr = BackupManager(db)
        
        # Crea backup (dovrebbe essere automaticamente criptato)
        backup_filename, file_size = backup_mgr.create_backup('test', 1, 'admin')
        
        if not backup_filename:
            print("[FAIL] Creazione backup fallita")
            return False
        
        backup_path = os.path.join('backups', backup_filename)
        
        # Verifiche
        checks = [
            ("File backup creato", os.path.exists(backup_path)),
            ("Dimensione > 0", file_size > 0),
            ("Estensione .encrypted", backup_filename.endswith('.encrypted')),
        ]
        
        # Verifica che il file non sia SQLite valido (deve essere criptato)
        if os.path.exists(backup_path):
            with open(backup_path, 'rb') as f:
                header = f.read(16)
                sqlite_header = b'SQLite format 3\x00'
                checks.append(("File criptato (non e' SQLite valido)", header != sqlite_header))
        
        all_ok = True
        for desc, check in checks:
            if check:
                print(f"[OK] {desc}")
            else:
                print(f"[FAIL] {desc}")
                all_ok = False
        
        # Test decrittografia (opzionale, verifica che il restore funzioni)
        if all_ok:
            print("[OK] Verifica formato file criptato completata")
        
        return all_ok
        
    except Exception as e:
        print(f"[ERROR] Errore durante il test: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        # Cleanup
        if os.path.exists(temp_db.name):
            try:
                os.unlink(temp_db.name)
            except:
                pass

if __name__ == "__main__":
    if test_backup_encryption():
        print("\n[SUCCESS] TEST BACKUP ENCRYPTION PASSATO!")
        sys.exit(0)
    else:
        print("\n[FAIL] TEST BACKUP ENCRYPTION FALLITO!")
        sys.exit(1)
