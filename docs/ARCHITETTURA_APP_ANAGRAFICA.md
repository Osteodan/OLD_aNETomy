# Architettura App Anagrafica (aNETomy)

**Versione:** 1.0  
**Data:** Marzo 2026  
**Allineamento:** `MANUALE_GESTIONE_PRIVACY_ANETOMY.md` Sez. **8.4**, **8.4.1**, **27**

---

## 1. Scopo

Descrivere come l’**App Anagrafica** (`app_anagrafica.py`, porta tipica **8502**) si collega all’**App Clinica** senza unificare i database, e quali componenti gestiscono **dati identificativi**, **documenti di incasso**, **Sistema TS**, **Sistema FSE** e **archiviazione ricevute**.

---

## 2. Separazione dei database

| Componente | File / percorso tipico | Contenuto |
|------------|------------------------|-----------|
| **Clinica** | `data/anetomy_database.db` (`Config.DB_PATH`) | Pazienti per codice, colloqui anonimizzati, analisi SOAP, utenti |
| **Anagrafica** | `data/anetomy_anagrafica.db` (`Config.ANAGRAFICA_DB_PATH`) | `pazienti_anagrafica`, consensi, `fatture_paziente`, `ts_queue_spese`, `fse_queue_documenti`, ecc. |

**Ponte logico:** solo il **codice paziente** (`P-XXXXXX`). Nessun flusso automatico di PII dalla Clinica all’Anagrafica o viceversa oltre alle funzioni esplicitate nel codice (bridge, enqueue FSE, ecc.).

---

## 3. Controlli di accesso

Allineati al modello **referente / autorizzato** della Clinica:

- L’elenco `codici_anagrafica_consentiti` in sessione deriva da `terapista_referente_id` e `pazienti_operatori_autorizzati` sul DB clinico (servizio bridge).
- L’utente vede e modifica **solo** le anagrafiche consentite.

Riferimento permessi ruolo: **`GERARCHIA_UTENTI_E_PERMESSI.md`** (App Clinica). Per l’Anagrafica vale la **stessa identità utente** (login condiviso o policy deploy-specific).

---

## 4. Moduli funzionali (sintesi codice)

| Area | Tabelle / artefatti | Note privacy |
|------|---------------------|--------------|
| **Anagrafica e consensi** | `pazienti_anagrafica`, `consensi_firma` | Dati identificativi; Art. 9 GDPR |
| **Documenti di incasso** | `fatture_paziente`, file in `fatture/<codice>/` | Obblighi contabili/fiscali; flag `opposizione_ts` su ricevuta |
| **Sistema TS** | `ts_queue_spese`, export XML tracciato, file in `ts_ricevute/` | Comunicazione dati a fini 730; ricevuta portale opzionale; vedi Manuale **§ 8.4.1** |
| **Sistema FSE** | `fse_queue_documenti`, file in `fse_ricevute/` | Coda invio fascicolo; ricevuta upload opzionale; Manuale **§ 8.4.1** |
| **Scheda paziente** | Viste su registro + code TS/FSE | Solo utenti con accesso al codice |

---

## 5. Percorsi file sul server

Sotto la directory padre del file `anetomy_anagrafica.db` (tipicamente `data/`), possono essere create cartelle:

- `fatture/<codice_paziente>/` — PDF/XML registrati
- `ts_ricevute/<codice_paziente>/` e `ts_ricevute/_bulk/` — ricevute TS
- `fse_ricevute/<codice_paziente>/` e `fse_ricevute/_bulk/` — ricevute FSE

Backup: includere DB **e** cartelle di archivio ove presenti (vedi `docs/BACKUP_CRON_VPS.md`).

---

## 6. Riferimenti normativi e documentazione

- **Privacy (trattamento, basi giuridiche, opposizione TS):** `MANUALE_GESTIONE_PRIVACY_ANETOMY.md` § **8.4.1**
- **Flusso dati end-to-end:** `PRESENTAZIONE_FLUSSO_DATI_REVISIONE_TECNICA.md`
- **Codice di riferimento:** `models/anagrafica.py`, `ui/pages_anagrafica.py`, `services/anagrafica_bridge.py`

---

*Documento tecnico di supporto al registro trattamenti e al Manuale privacy; non sostituisce pareri legali o commercialistici.*
