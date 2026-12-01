# Backup VPS (cron) — aNETomy Clinic AI

Questo documento descrive la configurazione **operativa** dei backup sul VPS e la checklist di verifica.

## Panoramica

Sul VPS coesistono due livelli di backup:

- **Backup VPS (infrastrutturale)**: script bash + cifratura **GPG** + audit trail JSONL.
- **Backup applicativo**: backup cifrati **AES/Fernet** (UI / `scripts/backup_periodico.py`) con registrazione in tabella `backup_log`.

Questo file riguarda **il livello VPS**.

## Sorgenti reali (DB)

- **DB clinico**: `/home/ubuntu/MiniApp/aNETomy/data/anetomy_database.db`
- **DB anagrafico**: `/home/ubuntu/MiniApp/aNETomy/data/anetomy_anagrafica.db`

## Destinazioni (directory backup)

- Clinico: `/home/ubuntu/backups/clinico/`
- Anagrafico: `/home/ubuntu/backups/anagrafico/`
- Full app (DR): `/home/ubuntu/backups/full/`

## Script VPS

Directory script:

- `/home/ubuntu/scripts/`

Script principali:

- `backup_clinico.sh`
- `backup_anagrafico.sh`
- `backup_full.sh`

## Crittografia (GPG)

Chiavi separate per separazione logica dei dati:

- **Clinico**: key id `63CA09AD7DF5C9CF`
- **Anagrafico**: key id `3919480B516EF90F`

Comando verifica chiavi:

```bash
gpg --list-keys --keyid-format LONG
```

## Crontab (schedule)

Verifica crontab:

```bash
crontab -l
```

### Inventario schedulazioni VPS (non solo `ubuntu`)

Il crontab dell’utente `ubuntu` **non** rappresenta “tutta la VPS”. Per un inventario completo:

```bash
crontab -l
sudo crontab -l
sudo crontab -u www-data -l 2>/dev/null || true

sudo cat /etc/crontab
sudo ls -la /etc/cron.d/
sudo ls -la /etc/cron.hourly /etc/cron.daily /etc/cron.weekly /etc/cron.monthly

systemctl list-timers --all | head -n 50
```

File spool crontab utente (tipico Ubuntu):

- `/var/spool/cron/crontabs/ubuntu`

### Job legacy da rimuovere (o sostituire) — rischio compliance

Sul VPS possono essere presenti job “SISTEMA BACKUP DEFINITIVO” che chiamano:

- `/home/ubuntu/final_backup_system.sh` (SQLite `.backup` → file `.db` in chiaro → `git push`)
- `/home/ubuntu/local_backup_only.sh` (backup locale `.db` + `gzip`, non cifrato)
- `/home/ubuntu/cleanup_backups.sh` (pulizie su path legacy)

Problemi tipici:

- **duplicazione** con `backup_clinico.sh` (stesso slot `0 */3 * * *`)
- **path DB legacy** (`/home/ubuntu/MiniApp/AI_Clinic/anetomy_database.db`) non allineato al deploy attuale (`/home/ubuntu/MiniApp/aNETomy/data/anetomy_database.db`)
- **copie in chiaro** di dati sanitari/identificativi (non coerenti con il modello GPG+registry)

**Raccomandazione operativa:** disattivare questi job dal crontab di `ubuntu` e mantenere solo il blocco GPG (`/home/ubuntu/scripts/backup_*.sh`) finché non esiste una variante offsite che archivia **solo artefatti cifrati** (es. `.gpg`).

### Crontab “pulito” consigliato (solo GPG + retention)

Prima di modificare:

```bash
crontab -l > /home/ubuntu/crontab_backup_$(date +%Y%m%d_%H%M%S).txt
```

Esempio contenuto consigliato:

```cron
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

0 */3 * * * /home/ubuntu/scripts/backup_clinico.sh >> /home/ubuntu/backup_anetomy.log 2>&1
0 1 * * * /home/ubuntu/scripts/backup_anagrafico.sh >> /home/ubuntu/backup_anetomy.log 2>&1
0 2 * * 0 /home/ubuntu/scripts/backup_full.sh >> /home/ubuntu/backup_anetomy.log 2>&1
0 3 * * * find /home/ubuntu/backups/clinico -name "*.gpg" -mtime +30 -delete
0 4 * * 0 find /home/ubuntu -name "backup_*.log" -mtime +90 -delete
```

Esempio configurazione (riferimento operativo):

- Clinico: ogni 3 ore
- Anagrafico: ogni giorno alle 01:00
- Full app: domenica alle 02:00
- Retention clinico: cancellazione automatica oltre 30 giorni (`find -mtime +30 -delete`)

## Backup offsite (repository Git privato)

Dopo i backup GPG sul VPS, uno script può replicare **solo** gli artefatti cifrati e il registry su un repository Git remoto (es. GitHub privato) per disaster recovery geografico.

- **Script:** `/home/ubuntu/scripts/offsite_push_gpg.sh`
- **Contenuto nel repo:** cartella `backups_gpg/` (solo `*.tar.gz.gpg`) + `backup_registry.jsonl` nella root del repo locale `/home/ubuntu/anetomy_backups_repo`
- **Log:** `/home/ubuntu/offsite_push_gpg.log`
- **Schedulazione tipica (crontab `ubuntu`):** `20 */6 * * *` (ogni 6 ore, minuto 20 per evitare sovrapposizioni con i backup ogni 3 ore)

Verifica ultimo push:

```bash
tail -n 30 /home/ubuntu/offsite_push_gpg.log
```

**Nota:** eventuali file `.db` storici nel repository remoto da vecchie procedure non fanno parte di questo flusso; valutare pulizia o repository separato “solo GPG” se richiesto da policy interna.

### Controllo periodico repository offsite (nessun DB/SQL in chiaro nell’indice git)

Nel repository del progetto sono presenti:

- **`scripts/check_offsite_backup_repo_plaintext.sh`** — controllo git
- **`scripts/offsite_check_status_writer.py`** — scrive lo stato per l’interfaccia admin (Streamlit)

Sul VPS: lo **script bash** va in `/home/ubuntu/scripts/` (o path equivalente). Il **`offsite_check_status_writer.py`** può stare **nella cartella `scripts/` del deploy dell’app** (es. `/home/ubuntu/MiniApp/aNETomy/scripts/`): lo script bash lo trova automaticamente se `APP_ROOT` punta alla radice dell’app (default `/home/ubuntu/MiniApp/aNETomy`), oppure resta valido metterlo **accanto** al `.sh` in `/home/ubuntu/scripts/`. Override: variabile `OFFSITE_STATUS_WRITER`.

Esempio percorsi:

- `/home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh`
- `/home/ubuntu/MiniApp/aNETomy/scripts/offsite_check_status_writer.py` *(tipico dopo sync del progetto)*

Rendere eseguibile lo script bash:

```bash
chmod +x /home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh
```

Lo script controlla che `git ls-files` nel repo locale `anetomy_backups_repo` non elenchi file con estensione `.db`, `.sql` o varianti compresse `.gz` (regex: `\.(db|sql)(\.gz)?$`). Risultato in log:

- `/home/ubuntu/offsite_repo_check.log`

Test manuale:

```bash
REPO_DIR=/home/ubuntu/anetomy_backups_repo bash /home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh
tail -n 30 /home/ubuntu/offsite_repo_check.log
```

**Crontab consigliata (es. ogni lunedì alle 06:10):**

```cron
10 6 * * 1 /home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh >> /home/ubuntu/offsite_repo_check.log 2>&1
```

(Lo script scrive già su `offsite_repo_check.log`; reindirizzare anche `stdout`/`stderr` evita mail di cron “sporche” se il sistema invia output di cron all’MTA.)

Se il controllo trova file sensibili tracciati, lo script termina con exit code `1`. In caso di directory non valida (non è un repo git), exit code `2`.

### Allerta in app (consigliato): file JSON + pagina **💾 Backup**

La VPS **non può** inviare email senza un **MTA o relay SMTP** configurato (Postfix, **msmtp** verso Gmail, ecc.). Il flusso consigliato è locale allo stesso server dove gira aNETomy:

1. Lo script bash chiama **`offsite_check_status_writer.py`** e scrive un file JSON nella cartella `data` dell’app, predefinito:
   - **`/home/ubuntu/MiniApp/aNETomy/data/offsite_repo_check_status.json`**
2. Override del path (se il deploy non usa il path sopra):
   - variabile d’ambiente **`OFFSITE_CHECK_STATUS_JSON`** (punta al file `.json` completo). **Stesso valore** nel crontab (o script wrapper del cron) **e** nel servizio che avvia Streamlit (systemd `Environment=`, `.env`, ecc.), così lo script e l’app leggono lo stesso file. Se non impostata, l’app usa `data/offsite_repo_check_status.json` accanto a `anetomy_database.db` (come da `core.config`).
3. In interfaccia (**💾 Backup**): l’**admin** ha un pannello fisso in cima con stato OK/FAIL/non disponibile, promemoria e procedure SSH di verifica; il **supervisore** vede solo un avviso quando l’ultimo controllo ha esito **FAIL** (o errore di configurazione).

**Permessi:** l’utente che esegue il cron (tipicamente `ubuntu`) deve poter **scrivere** il file nella directory `data` dell’app (stesso utente del processo Streamlit o gruppo/`chmod` adeguati).

Test manuale del writer (dopo un check):

```bash
cat /home/ubuntu/MiniApp/aNETomy/data/offsite_repo_check_status.json
```

### Email opzionale (FAIL)

Se si desidera anche l’email, impostare **`SEND_OFFSITE_ALERT_EMAIL=1`** (nel crontab o nell’ambiente). Lo script userà `mail` o `sendmail` solo in quel caso. Destinatario: **`ALERT_EMAIL`** (default `osteodan@gmail.com`). Serve comunque **mailutils** + relay (es. **msmtp** + Gmail con password per app):

```bash
sudo apt update
sudo apt install -y mailutils msmtp msmtp-mta
```

Esempio test dopo configurazione:

```bash
echo "test aNETomy check" | mail -s "test aNETomy" osteodan@gmail.com
```

**Opzione** `MAILTO` **nel crontab:** in cima al crontab, `MAILTO=...` fa inviare a cron l’output dei comandi (meno strutturato dell’email opzionale dello script).

Per la cronologia Git remota già pushata in caso di FAIL valgono le avvertenze del manuale (eventuale `git filter-repo` o nuovo repo).

## Audit trail tecnico (JSONL)

File:

- `/home/ubuntu/backup_registry.jsonl`

Formato:

- una riga JSON per evento
- campi tipici: `timestamp`, `type`, `file`, `size`, `hash` (SHA256), `status`, `error` (solo in caso di fallimento)

Verifica rapida:

```bash
ls -la /home/ubuntu/backup_registry.jsonl
tail -n 10 /home/ubuntu/backup_registry.jsonl
```

## Log operativo

- `/home/ubuntu/backup_anetomy.log`

```bash
tail -n 100 /home/ubuntu/backup_anetomy.log
```

## Checklist di verifica (post-change / audit)

1) Esistenza sorgenti DB:

```bash
ls -la /home/ubuntu/MiniApp/aNETomy/data/anetomy_database.db
ls -la /home/ubuntu/MiniApp/aNETomy/data/anetomy_anagrafica.db
```

2) Esecuzione manuale test:

```bash
bash /home/ubuntu/scripts/backup_clinico.sh
bash /home/ubuntu/scripts/backup_anagrafico.sh
```

3) Verifica output:

```bash
tail -n 5 /home/ubuntu/backup_registry.jsonl
ls -la /home/ubuntu/backups/clinico | tail -n 5
ls -la /home/ubuntu/backups/anagrafico | tail -n 5
```

## Troubleshooting

### `source_not_found`

Significa che lo script non trova il DB sorgente. Verifica che `BACKUP_SOURCE` punti al path corretto in `MiniApp/aNETomy/data/`.

```bash
grep -n 'BACKUP_SOURCE=' /home/ubuntu/scripts/backup_clinico.sh /home/ubuntu/scripts/backup_anagrafico.sh
```

