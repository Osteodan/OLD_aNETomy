"""
Script per migrare il database dalla root del progetto alla directory locale 'data/'
Questo evita conflitti con OneDrive sync su Windows.

Uso:
    python scripts/migrate_database_to_local.py
"""
import shutil
import os
from pathlib import Path

def migrate_database():
    """Migra il database dalla root alla directory data/"""
    project_root = Path(__file__).parent.parent
    old_db_path = project_root / "anetomy_database.db"
    data_dir = project_root / "data"
    new_db_path = data_dir / "anetomy_database.db"
    
    # Crea directory data se non esiste
    data_dir.mkdir(exist_ok=True)
    
    # Verifica se esiste il vecchio database
    if not old_db_path.exists():
        print("[OK] Nessun database da migrare (database gia in posizione corretta o non esistente)")
        return
    
    # Verifica se esiste già il nuovo database
    if new_db_path.exists():
        try:
            response = input(f"[WARNING] Il database in {new_db_path} esiste gia. Sovrascrivere? (s/n): ")
            if response.lower() != 's':
                print("[CANCELLATO] Migrazione annullata")
                return
        except (EOFError, KeyboardInterrupt):
            # Modalità non interattiva, sovrascrivi
            print("[INFO] Modalita non interattiva, sovrascrivo database esistente")
        new_db_path.unlink()
    
    try:
        # Copia il database
        print(f"[INFO] Copiando database da {old_db_path} a {new_db_path}...")
        shutil.copy2(old_db_path, new_db_path)
        
        # Verifica che la copia sia riuscita
        if new_db_path.exists() and new_db_path.stat().st_size == old_db_path.stat().st_size:
            print("[OK] Database migrato con successo!")
            print(f"   Vecchio: {old_db_path}")
            print(f"   Nuovo: {new_db_path}")
            
            # Chiedi se eliminare il vecchio database (solo se interattivo)
            try:
                response = input("[INFO] Eliminare il vecchio database? (s/n): ")
                if response.lower() == 's':
                    old_db_path.unlink()
                    print("[OK] Vecchio database eliminato")
                else:
                    print("[INFO] Vecchio database mantenuto (puoi eliminarlo manualmente)")
            except (EOFError, KeyboardInterrupt):
                # Modalità non interattiva, mantieni il vecchio database
                print("[INFO] Vecchio database mantenuto (modalita non interattiva)")
        else:
            print("[ERRORE] Errore: La copia non e riuscita correttamente")
            
    except Exception as e:
        print(f"[ERRORE] Errore durante la migrazione: {e}")
        if new_db_path.exists():
            new_db_path.unlink()
            print("   File parziale eliminato")

if __name__ == "__main__":
    migrate_database()
