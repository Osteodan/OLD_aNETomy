#!/usr/bin/env python3
"""
Backup periodico aNETomy Clinic AI - per esecuzione da cron (VPS).
Crea un backup completo del database clinico, criptato con AES (Fernet), e lo registra in backup_log.
Se esiste `data/anetomy_anagrafica.db` (app Anagrafica, silos separato), crea anche un file
`anetomy_anagrafica_<timestamp>.db.encrypted` nella cartella backups/.
Uso: eseguire dalla root del progetto con la stessa ENCRYPTION_KEY dell'app.

  cd /path/to/AIClinic_v7.5.1
  export ENCRYPTION_KEY="..."   # oppure .env / .streamlit/secrets.toml
  python scripts/backup_periodico.py

Per cron (es. ogni giorno alle 03:00):
  0 3 * * * cd /path/to/AIClinic_v7.5.1 && . .env 2>/dev/null; python scripts/backup_periodico.py >> /var/log/anetomy_backup.log 2>&1
"""
from __future__ import print_function

import os
import sys
from pathlib import Path

# Root del progetto (parent di scripts/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Carica .env se presente (per ENCRYPTION_KEY)
_env = PROJECT_ROOT / ".env"
if _env.exists():
    try:
        with open(_env) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, _, v = line.partition("=")
                    k, v = k.strip(), v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
    except Exception as e:
        print("AVVISO: impossibile leggere .env:", e, file=sys.stderr)

# Opzionale: carica da .streamlit/secrets.toml (solo ENCRYPTION_KEY)
_secrets = PROJECT_ROOT / ".streamlit" / "secrets.toml"
if _secrets.exists():
    try:
        with open(_secrets) as f:
            for line in f:
                line = line.strip()
                if line.startswith('ENCRYPTION_KEY') and '=' in line:
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v and "ENCRYPTION_KEY" not in os.environ:
                        os.environ["ENCRYPTION_KEY"] = v
                    break
    except Exception as e:
        print("AVVISO: impossibile leggere secrets.toml:", e, file=sys.stderr)


def get_db_path():
    """Percorso database: data/anetomy_database.db o anetomy_database.db in root."""
    data_db = PROJECT_ROOT / "data" / "anetomy_database.db"
    root_db = PROJECT_ROOT / "anetomy_database.db"
    if data_db.exists():
        return str(data_db)
    if root_db.exists():
        return str(root_db)
    return str(data_db)


def get_anagrafica_db_path():
    """Percorso DB anagrafica (silos separato dalla clinica)."""
    try:
        from core.config import Config

        p = Path(Config.ANAGRAFICA_DB_PATH)
        if p.is_file():
            return str(p)
    except Exception:
        pass
    fallback = PROJECT_ROOT / "data" / "anetomy_anagrafica.db"
    return str(fallback) if fallback.is_file() else None


def backup_anagrafica_encrypted():
    """Se esiste il file DB anagrafica, crea copia criptata in backups/ (stessa chiave del backup clinico)."""
    path = get_anagrafica_db_path()
    if not path or not os.path.isfile(path):
        return None
    try:
        from datetime import datetime
        from core.crypto_manager import CryptoManager

        backups_dir = PROJECT_ROOT / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_name = str(backups_dir / f"temp_anetomy_anagrafica_{timestamp}.db")
        enc_name = f"anetomy_anagrafica_{timestamp}.db.encrypted"
        enc_path = str(backups_dir / enc_name)

        import shutil

        shutil.copy2(path, temp_name)
        with open(temp_name, "rb") as f:
            raw = f.read()
        enc = CryptoManager.encrypt_backup_file(raw)
        with open(enc_path, "wb") as f:
            f.write(enc)
        if os.path.exists(temp_name):
            os.remove(temp_name)
        size = os.path.getsize(enc_path)
        return enc_name, size
    except Exception as e:
        print("AVVISO: backup DB anagrafica non creato:", e, file=sys.stderr)
        return None


def get_admin_user_id(db_manager):
    """Restituisce l'id del primo utente admin per registrare il backup in backup_log."""
    try:
        with db_manager.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT id FROM utenti WHERE ruolo = 'admin' AND attivo = 1 LIMIT 1")
            row = cur.fetchone()
            return row[0] if row else 1
    except Exception:
        return 1


def main():
    if not os.environ.get("ENCRYPTION_KEY"):
        print("ERRORE: Imposta ENCRYPTION_KEY (variabile d'ambiente, .env o .streamlit/secrets.toml).", file=sys.stderr)
        sys.exit(1)

    db_path = get_db_path()
    if not os.path.exists(db_path):
        print("ERRORE: Database non trovato:", db_path, file=sys.stderr)
        sys.exit(1)

    try:
        from core.database import DatabaseManager
        from core.utils import BackupManager
    except ImportError as e:
        print("ERRORE: Esegui dalla root del progetto (es. cd /path/to/AIClinic_v7.5.1).", e, file=sys.stderr)
        sys.exit(1)

    db = DatabaseManager(db_path)
    db.init_all_databases()
    backup_mgr = BackupManager(db)
    user_id = get_admin_user_id(db)

    filename, size = backup_mgr.create_backup(
        backup_type="completo",
        user_id=user_id,
        user_role="admin",
        paziente_model=None,
    )

    if filename and size is not None:
        print("OK Backup creato:", filename, "({:.1f} MB)".format(size / (1024 * 1024)))
    else:
        print("ERRORE: Creazione backup fallita.", file=sys.stderr)
        sys.exit(1)

    extra = backup_anagrafica_encrypted()
    if extra:
        name, sz = extra
        print(
            "OK Backup anagrafica (silos separato):",
            name,
            "({:.3f} MB)".format(sz / (1024 * 1024)),
        )


if __name__ == "__main__":
    main()
