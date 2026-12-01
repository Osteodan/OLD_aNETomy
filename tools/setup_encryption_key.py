#!/usr/bin/env python3
"""
Script Helper per Generare e Configurare ENCRYPTION_KEY
FASE 0 - BLOCCO IMMEDIATO: Setup crittografia
"""
import os
import sys
from pathlib import Path

def generate_encryption_key():
    """Genera una nuova chiave di crittografia Fernet"""
    from cryptography.fernet import Fernet
    key = Fernet.generate_key().decode()
    return key

def setup_encryption_key():
    """Genera e configura ENCRYPTION_KEY"""
    print("🔑 Setup ENCRYPTION_KEY per FASE 0")
    print("=" * 50)
    print("")
    
    # Genera chiave
    print("📝 Generazione chiave di crittografia...")
    key = generate_encryption_key()
    
    print("✅ Chiave generata con successo!")
    print("")
    print("⚠️  IMPORTANTE: COPIA E SALVA QUESTA CHIAVE IN 2 LUOGHI SICURI!")
    print("=" * 50)
    print("")
    print(f"ENCRYPTION_KEY = \"{key}\"")
    print("")
    print("=" * 50)
    print("")
    
    # Crea directory .streamlit se non esiste
    streamlit_dir = Path(".streamlit")
    streamlit_dir.mkdir(exist_ok=True)
    
    secrets_file = streamlit_dir / "secrets.toml"
    
    # Verifica se esiste già
    if secrets_file.exists():
        response = input(f"⚠️  File {secrets_file} esiste già. Sovrascrivere? (s/N): ")
        if response.lower() != 's':
            print("❌ Operazione annullata.")
            return False
    
    # Scrivi chiave
    print(f"💾 Scrittura chiave in {secrets_file}...")
    try:
        with open(secrets_file, 'w') as f:
            f.write(f"# Chiave di crittografia AES (Fernet)\n")
            f.write(f"# Generata automaticamente da setup_encryption_key.py\n")
            f.write(f"# ⚠️  NON COMMITTARE QUESTO FILE IN GIT!\n")
            f.write(f"ENCRYPTION_KEY = \"{key}\"\n")
        print(f"✅ Chiave salvata in {secrets_file}")
    except Exception as e:
        print(f"❌ Errore durante la scrittura: {e}")
        return False
    
    # Verifica .gitignore
    gitignore_file = Path(".gitignore")
    gitignore_pattern = ".streamlit/secrets.toml"
    
    if gitignore_file.exists():
        with open(gitignore_file, 'r') as f:
            gitignore_content = f.read()
        
        if gitignore_pattern not in gitignore_content:
            print(f"📝 Aggiunta {gitignore_pattern} a .gitignore...")
            with open(gitignore_file, 'a') as f:
                f.write(f"\n# FASE 0: Crittografia\n{gitignore_pattern}\n")
            print(f"✅ {gitignore_pattern} aggiunto a .gitignore")
        else:
            print(f"✅ {gitignore_pattern} già presente in .gitignore")
    else:
        print(f"📝 Creazione .gitignore...")
        with open(gitignore_file, 'w') as f:
            f.write(f"# FASE 0: Crittografia\n{gitignore_pattern}\n")
        print(f"✅ .gitignore creato")
    
    print("")
    print("=" * 50)
    print("✅ SETUP COMPLETATO!")
    print("=" * 50)
    print("")
    print("📋 PROSSIMI PASSI:")
    print("1. ✅ Backup della chiave ENCRYPTION_KEY in luogo sicuro")
    print("2. ✅ Verifica che .streamlit/secrets.toml NON sia in Git")
    print("3. ✅ Esegui test: python tools/test_backup_encryption.py")
    print("")
    
    return True

if __name__ == "__main__":
    try:
        success = setup_encryption_key()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n❌ Operazione annullata dall'utente.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Errore: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
