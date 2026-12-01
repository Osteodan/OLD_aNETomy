# Script per la VPS (`scripts/`)

Questa cartella contiene **solo** file pensati per essere copiati o eseguiti sul **server** (path tipico: `/home/ubuntu/scripts/`) o per il backup da **cron** lato applicazione.

| File | Uso |
|------|-----|
| `check_offsite_backup_repo_plaintext.sh` | Controllo che nel repo Git offsite non ci siano `.db`/`.sql` tracciati da git. Cerca `offsite_check_status_writer.py` prima accanto al `.sh`, poi sotto `$APP_ROOT/scripts/` (default `APP_ROOT=/home/ubuntu/MiniApp/aNETomy`). |
| `offsite_check_status_writer.py` | Scrive `data/offsite_repo_check_status.json` per l’avviso in app (pagina Backup). Può restare in questa cartella del repo e finire sul VPS in `…/aNETomy/scripts/` senza duplicarlo in `/home/ubuntu/scripts/`. |
| `backup_periodico.py` | Backup AES/Fernet da cron (registra su `backup_log`). |
| `verifica_encryption_key_vps.sh` | Verifica chiave / ambiente sul server. |
| `verifica_configurazione_vps.sh` | Checklist configurazione VPS. |
| `verifica_database_vps.py` | Verifiche database sul server. |
| `configura_nginx_200mb.sh` / `configura_nginx_200mb_interattivo.sh` | Esempio limite upload Nginx (da adattare). |

Istruzioni operative: **`docs/BACKUP_CRON_VPS.md`**.

Gli script di **sviluppo** (launcher, test, build ICD-11, packaging, ecc.) sono in **`tools/`**.
