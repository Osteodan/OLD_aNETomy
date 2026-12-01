# Presentazione: organizzazione del flusso dei dati
## aNETomy Clinic AI – Supporto alla revisione tecnica del Manuale GDPR

**Scopo:** Documento descrittivo dell’organizzazione del flusso dei dati e dei ruoli di gestione, da utilizzare per la revisione tecnica del *Manuale di Gestione Dati e Privacy* (MANUALE_GESTIONE_PRIVACY_ANETOMY.md).

**Data:** Marzo 2026  
**Riferimento:** Progetto di Ricerca Scientifica aNETomy Clinic AI – Fase 2

---

## 1. Soggetti del trattamento (quadro GDPR)

| Soggetto | Ruolo GDPR | Nel progetto |
|----------|------------|--------------|
| **The Anatomical Network APS** | Titolare del Trattamento | Ente capofila; decide finalità e mezzi; gestisce infrastruttura VPS e piattaforma. |
| **Collaboratori Scientifici** (Prof. Paternostro, J.J.V. Branca – volontari; affiliazione UniFi; nessun accordo con l'Ateneo) | Responsabili del Trattamento (Art. 28) | Supervisione metodologica, analisi statistica su dati anonimizzati. |
| **FIFS** (Dr. Riccardo Torquati, Dr. Andrea Bonetto) | Responsabile del Trattamento (Art. 28) | Reclutamento professionisti, coordinamento validazione clinica su dati anonimizzati. |
| **Utenti della piattaforma** (Admin, Supervisori, Operatori) | Incaricati del trattamento | Operano nell’ambito delle istruzioni del Titolare; accesso ai dati limitato da ruoli applicativi. |

Il Manuale GDPR descrive in dettaglio Titolare, Responsabili, Incaricati e le relative nomine (Parte I, Sez. 1).

---

## 2. Ruoli applicativi nella piattaforma

La piattaforma prevede **tre ruoli** principali, con permessi diversi su utenti, pazienti, analisi e funzioni di sistema. Il dettaglio è nel documento **GERARCHIA_UTENTI_E_PERMESSI.md**.

| Ruolo | Chi vede i pazienti | Chi può modificare utenti | Backup | Note |
|-------|---------------------|---------------------------|--------|------|
| **Admin** | Tutti i pazienti | Tutti (crea/modifica/elimina utenti) | Backup completo | Gestione tecnica, conformità, manutenzione. |
| **Supervisore** | In base al sottoruolo: *Consulente Clinico* vede tutti; gli altri solo pazienti referente/autorizzato o degli operatori creati | Solo se stesso e operatori creati (se previsto) | Backup parziale (propri dati + operatori creati) | Supervisione metodologica, validazione. |
| **Operatore** | Solo pazienti per cui è **terapista referente** o **autorizzato** | Solo se stesso (profilo/password) | Backup solo propri dati | Uso clinico quotidiano; minimizzazione degli accessi. |

**Assegnazione pazienti:**

- Ogni paziente ha un **terapista referente** (`pazienti.terapista_referente_id`).
- Possono essere aggiunti **operatori autorizzati** per singolo paziente (tabella `pazienti_operatori_autorizzati`).
- Le query che restituiscono l’elenco pazienti applicano sempre i filtri per ruolo, referente e autorizzazioni (`_get_pazienti_accessibili_ids` nel modello `PazienteModel`).

---

## 3. Flusso end-to-end dei dati

### 3.1 Dati in ingresso (raccolta)

1. **Registrazione paziente (flusso corretto)**  
   Il ricercatore apre una scheda dell’**App Clinica** per il nuovo paziente e inserisce i **dati antropometrici** tramite dettatura (StT locale) o digitazione; il sistema genera un **ID_Paziente** (es. P999) e associa `terapista_referente_id` (e opzionalmente operatori autorizzati). Da lì clicca su un bottone per accedere all’**App Anagrafica** separata, dove completa l’acquisizione dei **dati anagrafici** per il riconoscimento e la fatturazione (collegati allo stesso ID_Paziente). Una volta completata la registrazione torna nell’App Clinica.

2. **Consenso e firma da portale (opzionale, prima o dopo la visita)**  
   L’operatore può inviare al paziente il link del **portale paziente** (es. via messaggio o email, anche prima della visita). Nell’App Anagrafica predispone i consensi per quel paziente (trattamento dati, marketing, ricerca/AI). Il paziente apre il link da smartphone, legge l’**informativa privacy** (Art. 13 GDPR, stessa del template ufficiale e dello zip documentazione), vede i consensi nella sezione **Firma consensi**, conferma e appone la **firma digitale** con il dito. Consensi e firma sono registrati nell’App Anagrafica (tabella `consensi_firma`); la firma è conservata in formato elettronico. Dalla sezione **Documenti** del portale il paziente può scaricare la copia in PDF dei consensi firmati (senza codice paziente nel documento); nel portale il codice paziente non è mostrato al paziente. In alternativa il consenso può essere raccolto in studio con modulo cartaceo.

3. **Colloquio clinico e analisi**  
   Tornato nell’App Clinica, il ricercatore inserisce il testo nella **pagina Nuovo Colloquio** (**trascrizione** della seduta e, se serve, **note aggiuntive**). Il testo viene **anonimizzato dal sistema (anonimizzazione local-first) prima di essere registrato nel DB** e prima dell’invio all’AI: solo il testo già anonimizzato viene salvato in `colloqui` (campo `testo_colloquio`), collegato a `paziente_id`. Tale testo è poi la base per realizzare la cartella SOAP tramite analisi AI.

4. **Richiesta analisi AI**  
   L’utente avvia l’analisi; il sistema legge il testo del colloquio dal DB (già anonimizzato in fase di salvataggio) e lo invia al servizio AI; eventuale ulteriore anonimizzazione è applicata prima dell’invio alle API esterne.

### 3.2 Anonimizzazione e invio a servizio esterno

5. **Anonimizzazione locale (VPS OVH – UE)**  
   Il testo del colloquio viene anonimizzato **sulla VPS** con `PrivacyAnonymizer` (sostituzione PII: nomi, codici fiscali, email, telefoni, indirizzi, date di nascita, ecc.) **prima di essere registrato nel DB**; in `colloqui.testo_colloquio` è quindi salvata solo la versione già anonimizzata. In fase di invio all’API viene utilizzato il testo così memorizzato (già anonimizzato).

6. **Chiamata API Google Gemini (ETL cognitivo)**  
   Viene inviato solo il testo anonimizzato (BYOK: API Key gestita dall’utente/struttura). La risposta dell’AI (proposta SOAP/ICD) viene normalizzata in applicativo (`SOAPValidator`, pipeline codici, euristiche).

6b. **Persistenza `analisi` e SOP-003 (dashboard)**  
   A estrazione riuscita, il sistema **scrive subito** il record in `analisi` (percorso `_persisti_analisi_post_ai_e_finalizza` in `ui/pages.py` / `launchers/pages.py`). La **validazione cartella** (checkbox, `validato_da_user_id` / `data_validazione`) e la revisione dettagliata SOAP/ICD avvengono dalla **dashboard paziente** — non da una schermata intermedia in Nuovo Colloquio. Nessuna associazione della API Key nel contenuto clinico salvato.

### 3.3 Storage e utilizzo interno

7. **Record analisi e collegamenti**  
   Il record `analisi` (es. `analisi_soap`, campi collegati a `colloquio_id` e quindi a `paziente_id`) contiene l’output ETL; resta **da convalidare** ai fini SOP-003 finché il professionista non completa i passaggi in dashboard. Il testo del colloquio (già anonimizzato in fase di salvataggio) resta in `colloqui`; non viene duplicato nella tabella analisi.

8. **Accesso ai dati in base al ruolo**  
   - **Operatore:** vede solo pazienti per cui è referente o autorizzato; per essi può vedere colloqui e analisi.  
   - **Supervisore (non Consulente Clinico):** vede pazienti di cui è referente/autorizzato più pazienti degli operatori che ha creato.  
   - **Supervisore Consulente Clinico:** vede tutti i pazienti.  
   - **Admin:** vede tutti i pazienti e tutte le analisi.

9. **Revisione clinica e integrazioni**  
   L’operatore/supervisore corregge o integra SOAP/ICD dalla dashboard; le modifiche vengono salvate e possono alimentare il sistema di apprendimenti (con approvazione da Admin/Consulente Clinico, come da GERARCHIA_UTENTI_E_PERMESSI). Completano il ciclo insieme a **SOP-003** (punto 6b).

### 3.3 Schema di sintesi del flusso operativo (Dettagliato)

Il trattamento si articola su **due binari paralleli** che comunicano esclusivamente tramite un sistema di **Tokenizzazione/ID (Bridge)**:

| | **Binario Clinico (Analisi AI)** | **Binario Anagrafico (Amministrativo)** |
|---|----------------------------------|----------------------------------------|
| **Input** | Il ricercatore apre una scheda dell’**App Clinica** per il nuovo paziente e inserisce i **dati antropometrici** tramite dettatura (StT locale) o digitazione. Il sistema genera un **ID_Paziente** (es. P999). Da lì clicca su un bottone per accedere all’**App Anagrafica** separata. | Il ricercatore completa nell’App Anagrafica l’acquisizione dei **dati anagrafici** per il riconoscimento e la fatturazione, collegandoli allo **stesso ID_Paziente** (es. P999) generato nell’App Clinica. Una volta completata la registrazione torna nell’App Clinica. |
| **Elaborazione / Associazione** | Tornato nell’App Clinica, il ricercatore inserisce il testo nella **pagina Nuovo Colloquio** (trascrizione e note). L’**anonimizzazione local-first** rimuove i riferimenti diretti (PII) **prima del salvataggio sul DB** e **prima dell’invio all’analisi con AI**. | I dati identificativi (Nome, Cognome, CF) restano nel Database Anagrafico; collegamento con il clinico solo tramite ID_Paziente (Bridge). |
| **Analisi / Storage** | Google Gemini riceve solo il testo anonimizzato associato a P-999; a fine ETL la proposta è persistita in `analisi`; convalida SOP-003 in dashboard. Il Database Clinico contiene solo note cliniche e ID (nessun dato identificativo). | Il Database Anagrafico risiede in un file separato (`anetomy_anagrafica.db`) con crittografia dedicata. |

**Perché questa versione è migliore:**
- **Segregazione visiva:** Chi legge capisce subito che l'AI (nel Binario Clinico) non ha modo di "vedere" il Database Anagrafico.
- **Bridge come cerniera:** La comunicazione tra i due binari è mediata dal Bridge, che agisce come "dogana" per i **soli ID** (chiavi alfanumeriche di associazione).
- **Ruolo del ricercatore:** Il ricercatore è l'unico punto di contatto tra i due binari (è lui che "sa" che P-999 è Mario Rossi), sollevando il sistema da responsabilità su incroci di dati non autorizzati.

**Diagramma di flusso (flusso corretto del lavoro):**

```
[Utente autenticato]
        │
        ▼
[App Clinica: apre scheda nuovo paziente]
        │
        ▼
[Inserimento dati antropometrici] ◄── dettatura (StT locale) o digitazione
        │
        ▼
[Sistema genera ID_Paziente (es. P999)]
        │
        ▼
[Bottone: accesso all’App Anagrafica separata] ─────────────────────────────┐
        │                                                                  │
        │  ┌───────────────────────────────────────────────────────────   │
        │  │  [App Anagrafica: completamento dati anagrafici              │
        │  │   per riconoscimento e fatturazione, collegati a P999]      │
        │  │                          │                                   │
        │  │                          ▼                                   │
        │  │  [Registrazione completata → ritorno all’App Clinica] ───────┘
        │  │
        ▼  ▼
[App Clinica: inserimento testo colloquio nella pagina Nuovo Colloquio]
        │
        ▼
[Anonimizzazione local-first] ──► rimuove riferimenti diretti PRIMA del salvataggio in DB e PRIMA dell’invio all’AI
        │
        ▼
[Salvataggio in DB: colloqui (testo_colloquio già anonimizzato, paziente_id)] ──► base per cartella SOAP
        │
        ▼
[Richiesta analisi AI] ──► Lettura testo da DB (già anonimizzato)
        │
        ▼
[Chiamata API Google Gemini] ──► Invio solo testo anonimizzato + ID (BYOK)
        │
        ▼
[Risposta AI — proposta strutturata] ──► normalizzazione locale (validator / pipeline)
        │
        ▼
[DB: analisi (analisi_soap, colloquio_id)] — persistenza immediata post-ETL — nessun dato identificativo / nessuna API Key nel referto
        │
        ▼
[Dashboard paziente: revisione SOAP/ICD + SOP-003 validazione cartella]
        │
        ▼
[Visualizzazione/modifica analisi] ◄── filtro per ruolo + referente + autorizzati
```

*Il Binario Anagrafico resta separato: collegamento solo tramite ID_Paziente (Bridge); nessun trasferimento di Nome, Cognome o CF verso il modulo clinico/AI.*

---

## 4. Tabelle principali e relazioni (riferimento tecnico)

| Tabella | Contenuto principale | Collegamenti | Note per la privacy |
|---------|----------------------|--------------|----------------------|
| **utenti** | id, username, email, ruolo, creato_da, struttura, tipo_supervisore, … | creato_da → utenti.id | Accesso agli elenchi utenti limitato per ruolo (Operatore non vede altri utenti). |
| **pazienti** | id (codice), terapista_referente_id, creato_da, dati anagrafici opzionali, … | terapista_referente_id → utenti.id | Filtro accesso: ruolo + referente + tabella operatori autorizzati. |
| **pazienti_operatori_autorizzati** | paziente_id, operatore_id | → pazienti.id, utenti.id | Estende l’accesso al paziente oltre al solo referente. |
| **colloqui** | id, paziente_id, testo_colloquio, … | paziente_id → pazienti.id | Testo anonimizzato prima del salvataggio in DB; solo su VPS, mai inviato in chiaro a terzi. |
| **analisi** | id, colloquio_id, analisi_soap, … | colloquio_id → colloqui.id | Risultato AI; collegamento a paziente solo tramite colloquio. |

Altre tabelle (es. `sessioni`, `tracciamento_evolutivo`, `apprendimenti`, contratti, log) sono coerenti con lo stesso modello: accesso legato a utente/ruolo e, dove applicabile, a paziente referente/autorizzato.

### 4.1 App Anagrafica collegata

È presente un’**applicazione anagrafica collegata** (App Anagrafica) che gestisce i **dati identificativi** (nome, cognome, codice fiscale, indirizzo, telefono, email, consensi, fatturazione, referti) in un **database separato** (`anetomy_anagrafica.db`). Il collegamento con l’App Clinica avviene solo tramite il **codice paziente** (`P-XXXXXX`). L’accesso ai dati nell’App Anagrafica rispetta la **stessa logica** di referente/autorizzato (verifica tramite bridge verso il DB principale: `terapista_referente_id` e `pazienti_operatori_autorizzati`). L’App Anagrafica supporta anche **documenti di incasso**, **coda Sistema TS** (spese sanitarie / tracciato 730), **coda Sistema FSE** (fascicolo), **archiviazione ricevute** di invio e tracciamento opposizione TS ove applicabile. Dettaglio privacy e basi giuridiche in *MANUALE_GESTIONE_PRIVACY_ANETOMY.md* **Sezioni 8.4 e 8.4.1** e in `docs/ARCHITETTURA_APP_ANAGRAFICA.md`.

### 4.2 Portale Paziente (Addendum C)

Il diritto di accesso dell’interessato (Art. 15 GDPR) è garantito tramite un **Portale Paziente** con accesso a tempo limitato:

- **Accesso a tempo:** token univoci con scadenza; alla scadenza il link diventa inattivo (minimizzazione dell’esposizione).
- **Segregazione:** il portale interagisce con il database anagrafico/documentale ed è isolato dal nucleo di ricerca AI.
- **Integrità documenti (Addendum C):** l’integrità dei documenti pubblicati sul Portale Paziente è garantita da sistemi di controllo che **impediscono la modifica del referto una volta pubblicato dal ricercatore**.

Riferimento: Manuale GDPR Sezione 22.4.4.

---

## 5. Controlli di accesso implementati

- **Autenticazione:** obbligatoria per ogni uso della piattaforma; gestione sessioni e timeout.
- **Autorizzazione:** ogni operazione su pazienti/colloqui/analisi passa dal modello dati che applica `_get_pazienti_accessibili_ids` (o equivalente) in base a `user_id`, `user_role` e sottoruolo.
- **Separazione logica:** nessun “tenant” per struttura; isolamento ottenuto con ruoli + terapista referente + operatori autorizzati.
- **Log:** accessi e azioni sensibili registrate per audit (estensione e conservazione come da Manuale e normativa).
- **Anonimizzazione pre-invio:** obbligatoria prima dell’invio a Google Gemini; nessun invio di testo non anonimizzato a servizi esterni.
- **Smarrimento credenziali o dispositivi (SOP-010):** in caso di smarrimento/furto di PC o credenziali, il ricercatore/socio deve **notificare l’APS entro 24 ore**; l’APS revoca il token di accesso e invalida i link del Portale Paziente. Riferimento: Manuale GDPR Sezione 19.8 (SOP-010) e 20.2.

---

## 6. Conservazione dati (Data Retention)

Per ispettori e audit, i periodi di conservazione dichiarati sono (Manuale GDPR Sezione 8.1):

| Categoria dati | Periodo | Base |
|----------------|---------|------|
| Dati clinici (ricerca) | 18–24 mesi | Durata dello studio di validazione |
| Dati anagrafici / Fatturazione | 10 anni | Obbligo fiscale e contabile |
| Log di sistema | 6–12 mesi | Sicurezza e conformità |

---

## 7. Allineamento al Manuale GDPR

Il *Manuale di Gestione Dati e Privacy* (MANUALE_GESTIONE_PRIVACY_ANETOMY.md) è stato aggiornato per:

- **Sezione 8.3:** descrivere l’architettura degli accessi in base a ruoli e assegnazione pazienti (non più solo “multi-tenant” generico).
- **Sezione 10:** introdurre i ruoli applicativi (Admin, Supervisore, Operatore), terapista referente e operatori autorizzati; allineare le “garanzie di isolamento” ai filtri effettivamente implementati nel codice.
- **Sezione 27:** includere il documento **GERARCHIA_UTENTI_E_PERMESSI.md** e **docs/ARCHITETTURA_APP_ANAGRAFICA.md** nella documentazione tecnica di riferimento.
- **Sezione 8.4 e 8.4.1:** descrivere l’**App Anagrafica collegata**: separazione database clinico/anagrafico, collegamento tramite codice paziente, allineamento degli accessi (referente/autorizzato) tra App Clinica e App Anagrafica; **adempimenti** (documenti incasso, Sistema TS, Sistema FSE, ricevute archiviate).
- **Sezione 8.1:** tabella **Data Retention** (dati clinici 18–24 mesi, anagrafici/fatturazione 10 anni, log 6–12 mesi) per riferimento ispettori.
- **Sezione 19.8 (SOP-010):** smarrimento credenziali o dispositivi: notifica APS entro 24 ore, revoca token, invalidazione link Portale Paziente; richiamo in Sezione 20 (Data Breach).
- **Sezione 22.4.4 (Addendum C):** Portale Paziente – integrità documenti (impossibilità di modifica del referto dopo pubblicazione).
- **Informative Art. 13 (template HTML):** nota in sez. «Dati trattati» su eventuali **trattamenti distinti** (studio professionale: TS, FSE, fatturazione), senza sostituire l’informativa dedicata alla ricerca.

La presente presentazione può essere usata in sede di **revisione tecnica** del Manuale per verificare che:

1. I soggetti (Titolare, Responsabili, Incaricati) e i flussi verso Collaboratori Scientifici e FIFS siano correttamente descritti.
2. I ruoli della piattaforma e le regole di accesso ai dati siano coerenti con il codice e con il principio di minimizzazione.
3. Il flusso dati (raccolta → storage → anonimizzazione → AI → analisi → accesso per ruolo) sia chiaramente rappresentato e allineato alle sezioni del Manuale (architettura, sicurezza, DPIA, registro trattamenti).
4. Portale Paziente (integrità documenti), Data Retention e procedura smarrimento credenziali (SOP-010) risultino allineati tra Manuale e presentazione.

---

**Fine presentazione**

*Documento predisposto per la revisione tecnica del Manuale GDPR – aNETomy Clinic AI.*
