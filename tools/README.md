# Strumenti di sviluppo (`tools/`)

Gli script pensati **solo per la VPS** (backup cron, check offsite, verifiche server) stanno in **`scripts/`** — vedi `scripts/README.md`.

---

# Script di Test FASE 0 - BLOCCO IMMEDIATO

**Data:** 2026-01-14  
**Versione:** 7.5.0  
**Scopo:** Test critici pre-deploy per sicurezza FASE 0

---

## 🚀 Esecuzione Rapida

### Pacchetto deploy — **Clinica + Anagrafica** (cartella unica)

Dalla root del progetto (crea **`aNETomy_Clinica_e_Anagrafica`** con codice, `reingegnerizzazione_v2/`, `docs/`, manuali GDPR, `network.xlsx`, loghi, mappature, struttura `data/` ecc.):

```powershell
python tools/crea_cartella_clinica_e_anagrafica.py
```

Per opzioni avanzate (profili cartella) usa lo stesso script: parametri in cima al file `crea_cartella_clinica_e_anagrafica.py`.

Doppio clic da `launchers/Crea_pacchetto_Clinica_Anagrafica.bat`.

**Database:** una sola cartella di **codice** non significa DB unificato: restano **due file SQLite** in `data/` (`anetomy_database.db` clinica, `anetomy_anagrafica.db` anagrafica), silos separati.

Per nome cartella **`AI_Clinic_VPS_Completo`**: in `prepara_cartella_AI_Clinic.py` imposta `PROFILE = "vps_completo"`.

Per un pacchetto **solo runtime** senza docs/test: `PROFILE = "standard"`, `PACK_MODE = "runtime"`, `OUTPUT_NAME = "AI_Clinic_runtime"`.

### App Clinica e Anagrafica (porte fisse)

Per avere **Clinica su 8501** e **Anagrafica su 8502**, dalla root del progetto:

**Scorciatoie con icona (Windows):** nella cartella `launchers/` ci sono `Apri_Clinica.bat` e `Apri_Anagrafica.bat` (doppio clic). Per creare sul **Desktop** due collegamenti con icona distinta, esegui una volta:

```powershell
powershell -ExecutionPolicy Bypass -File ".\launchers\Crea_scorciatoie_Desktop.ps1"
```

(dalla root del progetto.)

**Opzione consigliata (una sola esecuzione, due finestre):**

```powershell
.\tools\run_dev_both.ps1
```

Avvia in parallelo le due app con `subst` su lettere diverse (Y: clinica, Z: anagrafica) e imposta `CLINICA_APP_URL` / `ANAGRAFICA_APP_URL` su `http://localhost:8501` e `http://localhost:8502` così i link tra le app funzionano in locale.

**Opzione manuale (due terminali):**

```powershell
# App Clinica → http://localhost:8501
.\tools\run_clinica.ps1

# App Anagrafica → http://localhost:8502 (in un altro terminale)
.\tools\run_anagrafica.ps1
```

### Deploy sul server (porte fisse)

Sul server **non devi impostare la porta a mano**: la imposti **una sola volta** nella configurazione del servizio (systemd, supervisor, Docker, ecc.).

1. **Avvio delle due app con porte fisse**  
   Ogni processo deve essere avviato con la propria porta:
   - **Clinica:** `streamlit run app.py --server.port 8501`
   - **Anagrafica:** `streamlit run app_anagrafica.py --server.port 8502`

2. **Variabili d’ambiente (opzionali ma consigliate)**  
   Se le app sono dietro dominio o reverse proxy, imposta gli URL pubblici così i link “Vai all’App Clinica” / “Vai all’App Anagrafica” funzionano:
   - `CLINICA_APP_URL` = URL pubblico dell’App Clinica (es. `https://clinica.tuodominio.it` o `http://IP_SERVER:8501`)
   - `ANAGRAFICA_APP_URL` = URL pubblico dell’App Anagrafica (es. `https://anagrafica.tuodominio.it` o `http://IP_SERVER:8502`)

   Puoi metterle in `.env`, in `.streamlit/secrets.toml` o nel file di servizio (systemd/supervisor).

3. **Esempio systemd (Linux)**  
   Due file tipo `/etc/systemd/system/aiclinic-clinica.service` e `aiclinic-anagrafica.service`, con:
   - clinica: `ExecStart=... streamlit run app.py --server.port 8501`
   - anagrafica: `ExecStart=... streamlit run app_anagrafica.py --server.port 8502`

In questo modo, una volta configurato il server, le porte restano fisse (8501 = Clinica, 8502 = Anagrafica) e non serve impostare nulla a mano a ogni avvio.

**Backup periodico:** `scripts/backup_periodico.py` crea il backup criptato del DB clinico e, se presente, anche un file separato `anetomy_anagrafica_*.db.encrypted` per il silos anagrafica (`data/anetomy_anagrafica.db`). Conservare entrambi i file in `backups/` nei ripristini.

### Esegui Tutti i Test (Consigliato)

**Windows (PowerShell):**
```powershell
.\tools\run_all_tests.ps1
```

**Linux/macOS (Bash):**
```bash
bash tools/run_all_tests.sh
```

### Esegui Test Singoli

```bash
# Test Timing Attack Resistance
pytest tests/test_timing_attack_resistance.py -v --tb=short

# Test Backup Encryption
python tools/test_backup_encryption.py
```

---

## 🔑 Setup ENCRYPTION_KEY

**Script Automatico (Consigliato):**
```bash
python tools/setup_encryption_key.py
```

**Manuale:**
```bash
# Genera chiave
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# Crea .streamlit/secrets.toml
mkdir -p .streamlit
echo "ENCRYPTION_KEY = \"la-tua-chiave-generata\"" > .streamlit/secrets.toml

# Verifica .gitignore
echo ".streamlit/secrets.toml" >> .gitignore
```

---

## 🔗 Server Launcher Portale (link WhatsApp in formato HTML)

Per far sì che il link inviato con **Invia con WhatsApp** apra direttamente una pagina HTML con l’icona del portale (come il file scaricato), senza caricare Streamlit, avviare il server launcher:

```bash
# Dalla root del progetto
set ANAGRAFICA_APP_URL=http://TUO_IP:8502
python tools/serve_launcher.py
```

Il server è in ascolto su **porta 8503** (modificabile con `LAUNCHER_PORT`). Impostare nell’ambiente dell’App Anagrafica (o in `.streamlit/secrets.toml` / variabili d’ambiente):

- **ANAGRAFICA_LAUNCHER_URL** = `http://TUO_IP:8503` (stesso host della Anagrafica, porta 8503)

Dopo averlo configurato, il pulsante **Invia con WhatsApp** userà il link al server launcher (`http://...:8503/?token=xxx`): il paziente apre l’HTML con icona e redirect, come dal file scaricato.

---

## 📋 Descrizione Script

### `crea_cartella_clinica_e_anagrafica.py`
Crea la cartella di deploy **aNETomy_Clinica_e_Anagrafica** (codice, docs, manuali GDPR, asset, struttura `data/`, ecc.). Esclude venv, database, segreti. Eseguire dalla root: `python tools/crea_cartella_clinica_e_anagrafica.py`. Per un **pacchetto intero** da testare in locale e poi caricare sulla VPS: `python tools/prepara_pacchetto_vps.py`.

### `backup_periodico.py` (in **`scripts/`**, per la VPS)
Script per **backup periodico** (es. da cron sul server VPS). Crea un backup completo criptato (AES/Fernet) con lo stesso flusso dell’app e registra in `backup_log` (come admin). Istruzioni complete (cron, ENCRYPTION_KEY, verifica): **`docs/BACKUP_CRON_VPS.md`**.

**Uso:** dalla root del progetto, con `ENCRYPTION_KEY` impostata: `python scripts/backup_periodico.py`

### `test_backup_encryption.py`
Verifica che i backup siano automaticamente criptati con AES (Fernet).

**Test:**
- ✅ Creazione backup criptato
- ✅ Estensione `.encrypted`
- ✅ File non è SQLite valido (è criptato)

### `setup_encryption_key.py`
Genera e configura ENCRYPTION_KEY automaticamente.

**Funzionalità:**
- ✅ Genera chiave Fernet
- ✅ Salva in `.streamlit/secrets.toml`
- ✅ Verifica/aggiorna `.gitignore`
- ✅ Istruzioni per backup chiave

### `run_all_tests.sh` / `run_all_tests.ps1`
Esegue tutti i test in sequenza e mostra riepilogo.

**Funzionalità:**
- ✅ Esegue tutti i 4 test critici
- ✅ Mostra risultati per ogni test
- ✅ Exit code 0 se tutti passano, 1 altrimenti

---

## ⚠️ Note Importanti

1. **ENCRYPTION_KEY:**
   - ⚠️ **CRITICO:** Configurare prima di eseguire test API keys
   - ⚠️ **NON** committare `.streamlit/secrets.toml` in Git
   - ⚠️ **Backup** chiave in luogo sicuro

2. **Dipendenze:**
   - Assicurarsi che `bcrypt` e `cryptography` siano installati:
     ```bash
     pip install -r requirements.txt
     ```

3. **Database:**
   - I test usano database temporanei (non modificano il DB principale)
   - I test creano automaticamente la directory `backups/` se non esiste

---

## 📊 Risultati Attesi

Tutti i test devono passare (exit code 0) prima del deploy in produzione.

**Esempio Output:**
```
🎉 TUTTI I TEST PASSATI! PRONTO PER DEPLOY!
```

---

## 🔗 Riferimenti

- **CHECKLIST_PRE_DEPLOY.md:** Checklist completa pre-deploy
- **CONFIGURAZIONE_SICUREZZA_FASE0.md:** Documentazione configurazione
- **IMPLEMENTAZIONE_FASE0_COMPLETATA.md:** Dettagli implementazione

---

**Status:** ✅ Script pronti per uso  
**Versione:** 1.0  
**Data:** 2026-01-14
