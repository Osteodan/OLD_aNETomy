"""
Gestore Crittografia per API Keys
FASE 0 - BLOCCO IMMEDIATO: Sicurezza Critica
"""
import base64
import os
from pathlib import Path

# Import Streamlit (opzionale, per fallback)
try:
    import streamlit as st
    STREAMLIT_AVAILABLE = True
except ImportError:
    STREAMLIT_AVAILABLE = False
    st = None

# Import toml per lettura diretta file (fallback)
try:
    import toml
    TOML_AVAILABLE = True
except ImportError:
    TOML_AVAILABLE = False

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.backends import default_backend

class CryptoManager:
    """Gestore crittografia per API keys usando AES (Fernet)"""
    
    @staticmethod
    def _get_encryption_key():
        """
        Recupera o genera la chiave di crittografia.
        
        Priorità:
        1. st.secrets (configurazione Streamlit) - RACCOMANDATO
        2. Lettura diretta da .streamlit/secrets.toml (fallback)
        3. Variabile d'ambiente ENCRYPTION_KEY
        4. Generazione automatica (sconsigliato per produzione)
        """
        # Priorità 1: Streamlit secrets (RACCOMANDATO per produzione)
        if STREAMLIT_AVAILABLE:
            try:
                # Prova a leggere da st.secrets (disponibile solo durante esecuzione Streamlit)
                if hasattr(st, 'secrets'):
                    try:
                        secrets = st.secrets
                        if secrets is not None:
                            key_str = secrets.get("ENCRYPTION_KEY", "")
                            if key_str:
                                # Se è una stringa, convertila in bytes
                                if isinstance(key_str, str):
                                    # Se è già una chiave Fernet valida (base64 URL-safe)
                                    try:
                                        # Verifica che sia una chiave Fernet valida
                                        Fernet(key_str.encode() if isinstance(key_str, str) else key_str)
                                        return key_str.encode() if isinstance(key_str, str) else key_str
                                    except:
                                        # Genera chiave da password usando PBKDF2
                                        return CryptoManager._derive_key_from_password(key_str)
                    except (AttributeError, KeyError, RuntimeError, TypeError):
                        # Streamlit secrets non disponibile (es: durante import o test)
                        pass
            except (AttributeError, KeyError, FileNotFoundError, RuntimeError, NameError):
                # st non è disponibile (es: durante import o test)
                pass
        
        # Priorità 2: Lettura diretta da .streamlit/secrets.toml (fallback)
        if TOML_AVAILABLE:
            try:
                secrets_path = Path(".streamlit") / "secrets.toml"
                if secrets_path.exists():
                    # Leggi il file come testo e rimuovi BOM se presente
                    content = secrets_path.read_text(encoding='utf-8-sig')  # utf-8-sig rimuove BOM automaticamente
                    secrets_data = toml.loads(content)
                    key_str = secrets_data.get("ENCRYPTION_KEY", "")
                    if key_str:
                        # Verifica che sia una chiave Fernet valida
                        try:
                            Fernet(key_str.encode() if isinstance(key_str, str) else key_str)
                            return key_str.encode() if isinstance(key_str, str) else key_str
                        except:
                            # Genera chiave da password usando PBKDF2
                            return CryptoManager._derive_key_from_password(key_str)
            except (FileNotFoundError, KeyError, Exception):
                # File non trovato o errore di lettura
                pass
        
        # Priorità 2: Variabile d'ambiente
        key_str = os.getenv('ENCRYPTION_KEY', '')
        if key_str:
            try:
                return key_str.encode() if isinstance(key_str, str) else key_str
            except:
                return CryptoManager._derive_key_from_password(key_str)
        
        # Priorità 4: Generazione automatica (SOLO per sviluppo/test)
        # AVVISO: In produzione DEVI configurare ENCRYPTION_KEY in st.secrets o variabile d'ambiente
        print("AVVISO: Chiave di crittografia non configurata. Usando chiave generata automaticamente.")
        print("IMPORTANTE: Configura ENCRYPTION_KEY in .streamlit/secrets.toml per produzione!")
        # Genera una chiave casuale (NON persistente tra riavvii)
        key = Fernet.generate_key()
        return key
    
    @staticmethod
    def _derive_key_from_password(password: str):
        """Deriva una chiave Fernet da una password usando PBKDF2"""
        password_bytes = password.encode()
        salt = b'anetomy_salt_2025'  # Salt fisso (in produzione, salvare salt separatamente)
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=100000,
            backend=default_backend()
        )
        key = base64.urlsafe_b64encode(kdf.derive(password_bytes))
        return key
    
    @staticmethod
    def encrypt_api_key(api_key: str) -> str:
        """
        Cripta un'API key usando AES (Fernet).
        
        Args:
            api_key: API key da criptare
            
        Returns:
            API key criptata (base64 encoded)
        """
        if not api_key:
            return ""
        
        try:
            key = CryptoManager._get_encryption_key()
            fernet = Fernet(key)
            encrypted = fernet.encrypt(api_key.encode())
            return encrypted.decode()  # Ritorna come stringa base64
        except Exception as e:
            print(f"Errore crittografia API key: {e}")
            # Fallback: ritorna base64 (per retrocompatibilità)
            return base64.b64encode(api_key.encode()).decode()
    
    @staticmethod
    def decrypt_api_key(encrypted_api_key: str) -> str:
        """
        Decripta un'API key usando AES (Fernet).
        
        Supporta anche decrittografia da base64 (retrocompatibilità).
        
        Args:
            encrypted_api_key: API key criptata (base64 encoded)
            
        Returns:
            API key decriptata o None se errore
        """
        if not encrypted_api_key:
            return None
        
        try:
            key = CryptoManager._get_encryption_key()
            fernet = Fernet(key)
            decrypted = fernet.decrypt(encrypted_api_key.encode())
            return decrypted.decode()
        except Exception as e:
            # Prova decrittografia base64 (retrocompatibilità con vecchie API keys)
            try:
                decrypted = base64.b64decode(encrypted_api_key).decode()
                return decrypted
            except:
                print(f"Errore decrittografia API key: {e}")
                return None
    
    @staticmethod
    def generate_encryption_key() -> str:
        """
        Genera una nuova chiave di crittografia Fernet.
        
        Returns:
            Chiave generata (base64 URL-safe string)
        """
        key = Fernet.generate_key()
        return key.decode()  # Ritorna come stringa
    
    @staticmethod
    def encrypt_backup_file(backup_data: bytes) -> bytes:
        """
        Cripta un file di backup usando AES (Fernet).
        FASE 0 - BLOCCO IMMEDIATO: Crittografia backup per compliance GDPR/HIPAA.
        
        Args:
            backup_data: Dati del backup da criptare (bytes)
            
        Returns:
            Dati criptati (bytes)
        """
        if not backup_data:
            return b""
        
        try:
            key = CryptoManager._get_encryption_key()
            fernet = Fernet(key)
            encrypted = fernet.encrypt(backup_data)
            return encrypted
        except Exception as e:
            print(f"Errore crittografia backup: {e}")
            raise
    
    @staticmethod
    def decrypt_backup_file(encrypted_backup_data: bytes) -> bytes:
        """
        Decripta un file di backup usando AES (Fernet).
        FASE 0 - BLOCCO IMMEDIATO: Decrittografia backup per ripristino.
        
        Args:
            encrypted_backup_data: Dati criptati del backup (bytes)
            
        Returns:
            Dati decriptati (bytes) o None se errore
        """
        if not encrypted_backup_data:
            return None
        
        try:
            key = CryptoManager._get_encryption_key()
            fernet = Fernet(key)
            decrypted = fernet.decrypt(encrypted_backup_data)
            return decrypted
        except Exception as e:
            print(f"Errore decrittografia backup: {e}")
            return None
