# Preparazione audit GDPR / privacy — aNETomy

Documento operativo per **allineare evidenze** a quanto descritto nel **Manuale di Gestione Privacy** e nelle SOP. Da usare come checklist interna prima di un audit o revisione.

---

## Passi pratici (in ordine)

1. **Apri il progetto** in Cursor / Explorer e individua la cartella `docs/export_gdpr_zip/` (contiene HTML + README + template legali copiati).
2. **Rigenera gli HTML** dopo ogni modifica ai `.md` o ai template legali: dalla **root del progetto** esegui nel terminale:
   ```bash
   python tools/export_gdpr_docs_html.py
   ```
3. **Crea (o aggiorna) lo zip** del pacchetto GDPR:
   - In **PowerShell**, dalla root del progetto (include anche questa checklist nel file zip):
     ```powershell
     Compress-Archive -Path "docs\export_gdpr_zip\*","docs\AUDIT_READINESS.md" -DestinationPath "docs\Documentazione_GDPR_export_YYYYMMDD.zip" -Force
     ```
   - Sostituisci **`YYYYMMDD`** con la data del pacchetto (es. `20260418`).
   - Il file **`docs/Documentazione_GDPR_export_*.zip`** contiene gli HTML generati da `tools/export_gdpr_docs_html.py` (manuale, guide, DPIA modello, coerenza codice, report/mapping EDPB, SOP informativa, TS/FSE, backup VPS, template legali, `README` export) + **`AUDIT_READINESS.md`**. È il file da allegare o archiviare per l’audit.
4. **Conserva una copia** dello zip con nome datato (e opzionalmente un hash SHA256 del file per integrità).
5. **Registro Art. 30:** prepara o aggiorna il documento del Titolare **fuori** da questa cartella (Word/PDF), come da Manuale §18 — non è generato dall’app.
6. **Prova consenso Fase 2:** con utente **non admin**, apri un paziente Fase 2, senza consenso tenta un’analisi AI → deve bloccarsi; poi registra il consenso (scheda clinica) e riprova → deve andare. Annota data e screenshot se serve.
7. **Query SQL (opzionale ma utile):** apri `data/anetomy_database.db` con [DB Browser for SQLite](https://sqlitebrowser.org/) o `sqlite3` e esegui le query della §3; esporta risultato in CSV per la cartella audit.
8. **VPS (se in scope):** raccogli path/log indicati in `docs/BACKUP_CRON_VPS.md` (backup, offsite, check repo).

---

## 1. Documentazione (versione e pacchetto)

| Azione | Come | Evidenza |
|--------|------|----------|
| Allineare testi | `MANUALE_*`, `GUIDA_*`, §28.2 revisioni | File `.md` in root / `docs/` |
| Rigenerare HTML | Dalla root: `python tools/export_gdpr_docs_html.py` | `docs/export_gdpr_zip/*.html` + copia in `docs/export_html/` (include DPIA modello, coerenza codice, EDPB, SOP informativa, TS/FSE, backup VPS) |
| Pacchetto da consegnare | Comprimere **`docs/export_gdpr_zip/`** (e README incluso) | Zip datato + hash opzionale |
| Registro Art. 30 | **Fuori dall’app**: documento Titolare aggiornato (Word/PDF) | File separato, versione e data |

Il **Registro dei trattamenti (Art. 30)** non è generato automaticamente dal software: va tenuto come **documento associativo** e aggiornato quando cambiano finalità, fornitori o misure (cfr. Manuale §18).

---

## 2. Controlli applicativi (Fase 2 — consenso pre-AI)

| Cosa dimostrare | Comportamento atteso | Verifica rapida |
|-------------------|----------------------|-----------------|
| Blocco analisi AI senza consenso | Operatore Fase 2, paziente senza consenso → messaggio errore da `verifica_consenso_ai` | Test in UI: tentativo analisi SOAP/Gemini |
| Coerenza DB | Flag `pazienti.consenso_informato` + riga in `consensi_pazienti` (tipo `dati_sanitari`, versione informativa) | Query SQL sotto |
| Portale / Anagrafica | Firma e traccia in DB anagrafico + PDF in archivio | Scheda paziente Anagrafica, tabella `consensi_firma` |

**Ruolo `admin` (Fase 2):** dal rilascio documentato con il Manuale v2.4, il **gate consenso pre-AI** e la **checkbox consenso** in prima acquisizione clinica valgono **anche per gli utenti admin** (stesso flusso degli altri ruoli). Il gate si applica quando il profilo utente ha **`fase_progetto` = Fase 2** in tabella `utenti` (come per gli altri ruoli): in **Fase 1** non è richiesto consenso (sandbox). Resta buona prassi limitare gli account admin, usare ambienti di test per sviluppo e **registrare** in audit chi detiene admin in produzione.

---

## 3. Query SQL dimostrative (App Clinica — `data/anetomy_database.db`)

Eseguire con `sqlite3` o un client GUI (solo lettura consigliata).

```sql
-- Ultimi consensi strutturati per analisi AI (versione e data)
SELECT paziente_id, tipo_consenso, versione_informativa, data_consenso, revocato
FROM consensi_pazienti
WHERE tipo_consenso = 'dati_sanitari'
ORDER BY data_consenso DESC
LIMIT 50;

-- Allineamento flag paziente vs tabella consensi (campione)
SELECT p.id, p.consenso_informato, p.data_consenso,
       (SELECT COUNT(*) FROM consensi_pazienti c
        WHERE c.paziente_id = p.id AND c.tipo_consenso = 'dati_sanitari'
        AND (c.revocato IS NULL OR c.revocato = 0)) AS righe_consensi_attive
FROM pazienti p
WHERE p.fase_progetto = 'Fase 2' OR p.consenso_informato = 1
LIMIT 100;
```

**App Anagrafica** (`data/anetomy_anagrafica.db`): verificare presenza record in `consensi_firma` e campi consenso su `pazienti_anagrafica` per i casi gestiti dal portale.

---

## 4. Audit trail tecnico (API / costi)

- Tabella `audit_log_api` (chiamate API, timestamp, esito — senza contenuto clinico).
- Dashboard Compliance / statistiche (se in uso): costi e volumi derivano da questi log.

---

## 5. Infrastruttura (VPS)

| Evidenza | Dove |
|----------|------|
| Backup GPG + registry | Manuale §21.1, `backup_registry.jsonl`, log VPS |
| Offsite solo cifrato | Policy + repo Git; check script + log `offsite_repo_check.log` |
| Stato check in app | File `data/offsite_repo_check_status.json` (se cron attivo) |

Dettaglio operativo: `docs/BACKUP_CRON_VPS.md`.

---

## 6. Ordine consigliato prima dell’audit

1. Aggiornare documentazione `.md` se ci sono state modifiche funzionali.
2. Eseguire `python tools/export_gdpr_docs_html.py` e conservare lo **zip** di `export_gdpr_zip` con **data nel nome file**.
3. Verificare versione **Registro Art. 30** cartaceo/informatico (Titolare).
4. Eseguire **test Fase 2** (consenso sì/no) e **esportare** o annotare esito.
5. Eseguire query SQL di campionamento (§3) e salvare output (CSV/screenshot).
6. Verificare **account admin** in produzione (numero limitato; `fase_progetto` coerente con uso Fase 1/2).
7. Opzionale: allegare ultimo **backup** crittografato policy o hash del registry JSONL (secondo policy interna).

---

## 7. Riferimenti

- Manuale: `MANUALE_GESTIONE_PRIVACY_ANETOMY.md` (§18 Registro incl. §18.9 TS/FSE, §19 SOP, §21 Backup; **§27.0** coerenza codice)
- Coerenza documentazione ↔ implementazione: `docs/CODE_PRIVACY_COHERENCE.md`
- SOP aggiornamento informativa / versione: `docs/SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md`
- Export: `docs/export_gdpr_zip/README.md`
- Backup VPS: `docs/BACKUP_CRON_VPS.md`

**Ultimo aggiornamento:** checklist operativa — da integrare con il vostro registro prove interne (verbali, date, responsabili).
