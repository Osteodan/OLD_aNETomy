# Caricamento sulla VPS — Checklist

Questa cartella (**aNETomy_Clinica_e_Anagrafica**) è pensata per essere **compressa (zip)** e **caricata sul server** (es. `/home/.../AI_Clinic`).

È **un solo pacchetto di codice** (due entrypoint: `app.py` e `app_anagrafica.py`), non un database unico. I dati restano su **due file SQLite separati** (`anetomy_database.db` e `anetomy_anagrafica.db` in `data/`), come previsto dall’architettura.

### Preparare una release completa (test locale → VPS)

Dalla **root del progetto** (workspace di sviluppo):

1. Genera una cartella clone senza venv/cache:  
   `python tools/prepara_pacchetto_vps.py`  
   (default: cartella sorella `aNETomy_Clinica_e_Anagrafica_VPS_<AAAAMMGG>`; oppure `--out "percorso"` e `--force` se la cartella esiste già.)
2. Entra nella cartella generata, crea `venv`, `pip install -r requirements.txt`.
3. Verifica `.streamlit/secrets.toml` (viene copiato se presente nel workspace).
4. Test locale unificato: `python tools/launcher_unified.py` → apri **http://127.0.0.1:8000** (gate + Clinica + Anagrafica).
5. Se tutto ok, comprimi la cartella in uno **zip** e caricala sulla VPS; sul server ripeti venv + pip e avvia i servizi (vedi punti sotto).

## Cosa c’è già nel pacchetto

- Codice applicazione (Clinica + Anagrafica), `reingegnerizzazione_v2/`, `templates/`, `tests/` (opzionale in produzione)
- `docs/` e manuali GDPR in root (`.md`)
- `scripts/` per backup, setup chiave, verifiche
- `.streamlit/config.toml` e `secrets.toml.example`
- Struttura vuota: `data/`, `backups/`, `logs/`, `contratti_firmati/`, `consensi_firmati/`, `logos_personalizzati/` (solo README / .gitkeep)

## Cosa fare sul server (a parte copiare questa cartella)

1. **Python:** `python3 -m venv venv` → `source venv/bin/activate` → `pip install -r requirements.txt`
2. **Segreti:** copia `.streamlit/secrets.toml.example` in `secrets.toml` e imposta `ENCRYPTION_KEY` (e altre chiavi necessarie).
3. **Variabili URL (se usi domini):** `CLINICA_APP_URL`, `ANAGRAFICA_APP_URL` nell’ambiente del servizio o in `.env`.
4. **Database (sempre due file distinti):** in `data/` avrai **due** SQLite separati — `anetomy_database.db` (clinica) e `anetomy_anagrafica.db` (anagrafica). Non vanno fusi né sostituiti con un unico DB (prima esecuzione, migrazione o ripristino da backup: vedi `docs/` e `scripts/`).
5. **Servizi:** due processi Streamlit distinti — `streamlit run app.py` (clinica) e `streamlit run app_anagrafica.py` (anagrafica), porte diverse (es. 8501 / 8502), come da tua procedura VPS.

## Cosa non va committato né condiviso in chiaro

- `secrets.toml` con chiavi reali
- Database con dati personali senza policy di trasferimento

---
Generato da `tools/crea_cartella_clinica_e_anagrafica.py`.
