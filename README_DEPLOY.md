# AI_Clinic – Pacchetto per il server

Questa cartella contiene tutto il necessario per **App Clinica**, **App Anagrafica**, **manuali GDPR** e **documentazione**.

**Database:** restano **due file SQLite separati** (`data/anetomy_database.db` e `data/anetomy_anagrafica.db`), non un DB unificato. Il pacchetto è un’unica cartella di **codice** per il deploy; i silos dati sono indipendenti.

## Contenuto

- **app.py** – Avvio App Clinica (Streamlit)
- **app_anagrafica.py** – Avvio App Anagrafica
- **core/, models/, services/, ui/, features/, clinical_dialogue_core/, reingegnerizzazione_v2/** – Codice applicazione
- **templates/** – Template PDF legali
- **docs/** – Guide utente, procedure VPS, backup, GDPR
- **launchers/** – Scorciatoie Windows (opzionale)
- **scripts/** – Backup periodico, verifica encryption key, setup, ecc.
- **Manuali GDPR (root):** MANUALE_*, GERARCHIA_*, PRESENTAZIONE_*, guide Google Cloud GDPR

## Sul server

1. Carica questa cartella come `~/MiniApp/AI_Clinic` (o path usato sul VPS).
2. Crea ambiente virtuale e `pip install -r requirements.txt`.
3. Configura `.streamlit/secrets.toml` (o `.env`) con `ENCRYPTION_KEY` (vedi `tools/setup_encryption_key.py` o `docs/BACKUP_CRON_VPS.md`).
4. Crea le directory `data/`, `backups/`, `logs/` se non presenti.
5. Per backup periodico: `docs/PROCEDURA_CONTROLLO_VPS_PASSO_PASSO.md` e `docs/BACKUP_CRON_VPS.md`.

Generato da: `tools/crea_cartella_clinica_e_anagrafica.py` (opzioni in cima al file)

## Gate FastAPI (login unico, opzionale)

Servizio HTTP in `api/main.py`: maschera di login che usa **lo stesso database** e **`AuthManager.login_user`** delle app Streamlit. Dopo l’autenticazione reindirizza a **App Anagrafica** o **App Clinica** (`ANAGRAFICA_APP_URL` / `CLINICA_APP_URL`) aggiungendo il parametro `anetomy_session_token` (sessione già registrata nella tabella `sessioni`). Le app Streamlit leggono quel parametro una volta e poi eseguono il flusso già esistente con `verify_session` — per la Clinica, consensi, ruoli e controlli successivi restano quelli implementati nell’app.

**Avvio unico (un comando, un solo URL nel browser):** dalla root del progetto esegui `python tools/launcher_unified.py` oppure `.\tools\start_unified.ps1`. Partono insieme gate (8000), Clinica (8501) e Anagrafica (8502) con `GATE_LOGIN_URL` già impostato; apri solo **http://127.0.0.1:8000**. Nella finestra del launcher premi Invio per chiudere tutti i servizi.

**Avvio manuale (tre terminali):**

```text
# Terminale 1 — Clinica (es. 8501)
streamlit run app.py --server.port 8501

# Terminale 2 — Anagrafica (es. 8502)
streamlit run app_anagrafica.py --server.port 8502

# Terminale 3 — Gate (default 8000; override con GATE_PORT)
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Variabili utili: `CLINICA_APP_URL`, `ANAGRAFICA_APP_URL` (come per Streamlit), `GATE_PORT` (solo documentazione default in `Config`), `GATE_CORS_ORIGINS` (origini CORS separate da virgola). Se per la sola Clinica si vuole **solo** il redirect all’URL Streamlit senza token nell’URL (login manuale nell’app), impostare `GATE_CLINICA_STREAMLIT_LOGIN_ONLY=1`.

**Login unico (consigliato):** imposta `GATE_LOGIN_URL` con l’URL base del gate (es. `http://127.0.0.1:8000`). Con il gate avviato, sia la Clinica sia l’Anagrafica **non mostrano più il form login Streamlit**: reindirizzano automaticamente a quella pagina. Dopo l’accesso dal gate si torna all’app scelta già autenticati.

In produzione usare **HTTPS** davanti al gate e alle app; il token in query string è sensibile come ogni link con credenziali di sessione.
