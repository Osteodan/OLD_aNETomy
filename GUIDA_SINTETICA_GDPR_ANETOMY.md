# 📋 GUIDA SINTETICA GDPR PER PROGETTO DI RICERCA
## Documentazione aNETomy Clinic AI - Progetto di Ricerca Scientifica

**Versione:** 2.7 — Sintesi allineata al Manuale v2.7 (**Dettatura facoltativa della nota clinica** §22.4.3; continuità v2.5 ETL cognitivo)  
**Data:** Settembre 2026  
**Sistema:** aNETomy Clinic AI - Associazione The Anatomical Network  
**Tipo:** Progetto di Ricerca Scientifica Pura (Fase 2 - Studio di Validazione Clinica Controllata)

---

## 🎯 FINALITÀ DELLA GUIDA

Fornire una panoramica chiara e sintetica del GDPR e della documentazione correlata per:

- **Responsabile Scientifico** e **Ricercatori** (Titolare e Incaricati del trattamento)
- **Partecipanti alla Ricerca** (Interessati - volontari con consenso informato)
- **Partner di Ricerca** (Università di Firenze, FIFS)
- **Comitato Etico** e **Audit**

---

## 📚 I 7 PRINCIPI CHIAVE DEL GDPR (Art. 5)

### 1. Liceità, correttezza, trasparenza ✅

I dati devono essere trattati in modo lecito, corretto e trasparente

**Documento applicativo:** Informativa Estesa (Art. 13)

---

### 2. Limitazione delle finalità 🎯

I dati raccolti per scopi specifici non possono essere riutilizzati in modo incompatibile

**Documento applicativo:** Integrazione Registro Trattamenti

---

### 3. Minimizzazione dei dati 📉

Solo i dati necessari per le finalità prestabilite

**Documento applicativo:** Algoritmo PrivacyAnonymizer

---

### 4. Esattezza ✔️

I dati devono essere accurati e aggiornati

**Documento applicativo:** Diritti Interessati (SOP)

---

### 5. Limitazione della conservazione ⏳

I dati conservati solo per il tempo necessario

**Documento applicativo:** Politiche di Conservazione

---

### 6. Integrità e riservatezza 🔒

Sicurezza dei dati contro trattamento non autorizzato

**Documento applicativo:** Misure di Sicurezza Tecniche

---

### 7. Responsabilizzazione (Accountability) 📝

Il Titolare deve dimostrare la conformità

**Documento applicativo:** Manuale Privacy completo

---

## 🏛️ RUOLI GDPR NELLA PIATTAFORMA (PROGETTO DI RICERCA)

| Ruolo | Definizione GDPR | Chi è in aNETomy |
|-------|------------------|------------------|
| **Titolare della ricerca** | Decide finalità e mezzi dello specifico progetto di ricerca | Associazione The Anatomical Network, se confermato dal protocollo e dagli accordi |
| **Responsabile Scientifico** | Coordina il progetto di ricerca | Daniele Della Posta (Presidente Associazione) |
| **Responsabile per uso clinico autonomo** | Tratta dati per conto del professionista/studio titolare | Associazione The Anatomical Network, previa nomina Art. 28; Google Cloud può operare come sub-responsabile per Speech-to-Text |
| **Interessato** | Persona cui si riferiscono i dati | Partecipante alla ricerca (volontario con consenso informato) |
| **Incaricato** | Persona autorizzata dal Titolare/Responsabile | Ricercatori Università di Firenze, Fisioterapisti FIFS, Soci co-sviluppatori |

I ruoli si determinano per ciascuna finalità: l’Associazione non è contemporaneamente titolare e responsabile dello stesso trattamento. Per la ricerca può essere titolare; nell’uso clinico deciso autonomamente dal professionista/studio può essere responsabile tecnico, con accordo Art. 28.

---

## 📄 DOCUMENTAZIONE GDPR - MAPPA CONCETTUALE

### 📗 DOCUMENTO PRINCIPALE

**📘 MANUALE DI GESTIONE PRIVACY (v2.4 - Progetto di Ricerca + App Anagrafica)**

```
├── 📍 Scopo: Documentazione completa del sistema per progetto di ricerca
├── 📍 Base Giuridica: Art. 24 GDPR (Responsabilizzazione) + Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile)
├── 📍 Contiene:
│   ├── Parte I: Progetto di Ricerca (Etica, Comitato Etico, Protocollo)
│   ├── Parte II-IV: Requisiti standard GDPR adattati per ricerca
│   ├── Parte V: Verifiche tecniche implementate
│   ├── SOP: Procedure operative per ricerca
│   ├── Registro Trattamenti (finalità ricerca scientifica)
│   └── § 8.4.1: Adempimenti amministrativi (documenti incasso, Sistema TS, FSE, ricevute archiviate)
└── 📍 Per chi: Responsabile Scientifico, Ricercatori, Comitato Etico, Audit, Professionista/titolare studio
```

**Nota (Aprile 2026):** I partecipanti possono essere **pazienti paganti** dello studio: sussistono finalità **obbligatorie** di fatturazione e invio ai sistemi **Tessera Sanitaria** e **FSE** (ove applicabile), oltre alla finalità di **ricerca**. Non è una mera «burocrazia»: sono **trattamenti distinti** che devono comparire nel **registro Art. 30** (cfr. **Manuale §18.9** e **§7.0**) e nelle **informative / consensi** (Art. 13/14), separati dal percorso **Comitato Etico** quando attinente al protocollo. Il **CE** è in **fase di individuazione** per il disegno di studio (Manuale, intestazione). Dettaglio operativo App Anagrafica: **Manuale § 8.4.1**.

---

### 📕 REGISTRO DEI TRATTAMENTI (Art. 30)

**📙 INTEGRAZIONE AL REGISTRO**

```
├── 📍 Scopo: Documentare trattamento specifico AI
├── 📍 Base Giuridica: Art. 30 GDPR
├── 📍 Contiene:
│   ├── Descrizione trattamento AI
│   ├── Flusso anonimizzazione local-first
│   ├── Modello BYOK (Bring Your Own Key)
│   └── Misure sicurezza specifiche
└── 📍 Per chi: Allegato al registro principale
```

---

### 🤖 Ruolo dell’IA (Gemini): ETL cognitivo — non decisore

Allineato al **Manuale §19.0–19.3 (v2.5+)**:

- **Interruttore di linguaggio:** il servizio esterno legge il **linguaggio naturale** del medico (testo **de-identificato** in piattaforma) e lo **struttura** in dati tabellari / serializzabili (campi SOAP, codici, JSON di supporto): funzione assimilabile a un **ETL cognitivo** (estrazione / parsing), non a una diagnosi autonoma.
- **Algoritmi statistici interni:** i dati così strutturati — dopo la **validazione umana** — possono alimentare **moduli statistici deterministici** del software (es. **ipotesi probabilistiche di diffusione** su grafo anatomico). **Gemini non esegue** tali calcoli quantitativi.
- **Validazione dati estratti (human-in-the-loop):** dopo l’ETL in **Nuovo Colloquio**, l’output SOAP/codici viene **persistito subito** in `analisi`; la **revisione clinica** e la **validazione cartella (SOP-003)** — con traccia `validato_da_user_id` / `data_validazione` — avvengono dalla **dashboard paziente** (SOAP, ICD, expander di convalida). Il professionista resta responsabile del referto finale e delle verifiche previste dal protocollo.

---

### 🎤 Dettatura facoltativa della nota clinica

Allineata al **Manuale §22.4.3 (v2.7)**:

- **Finalità:** aiutare l’operatore a compilare brevi note cliniche; non registrare o trascrivere il colloquio del paziente.
- **Scelta dell’utente:** servizio opzionale a pagamento; digitazione e incolla restano sempre disponibili.
- **Fornitore:** Google Cloud Speech-to-Text mediante progetto centralizzato Associazione The Anatomical Network, CDPA accettato, endpoint UE e data logging disattivato.
- **Minimizzazione:** push-to-talk, segmenti brevi, divieto di pronunciare identificativi e nessuna acquisizione intenzionale della voce del paziente.
- **Anonimizzazione:** ogni segmento testuale restituito è anonimizzato localmente da aNETomy prima di visualizzazione, persistenza o invio a Gemini.
- **Audio:** nessun file audio conservato da aNETomy; buffer temporanei eliminati alla fine del segmento.
- **Stato:** la funzione deve restare disabilitata sui dati reali fino alla verifica di contratto, configurazione UE, codice, DPIA, registro e accordi Art. 28.

---

### 📘 NOMINA RESPONSABILE (Art. 28)

**📗 NOMINA A RESPONSABILE**

```
├── 📍 Scopo: Formalizzare rapporto Titolare-Responsabile
├── 📍 Base Giuridica: Art. 28 GDPR
├── 📍 Contiene:
│   ├── Oggetto nomina
│   ├── Obblighi Responsabile (Associazione)
│   ├── Responsabilità Titolare (Medico)
│   ├── Human-in-the-Loop obbligatorio
│   └── Clausole di manleva
└── 📍 Per chi: Da firmare da entrambe le parti
```

---

### 📙 INFORMATIVA PARTECIPANTI ALLA RICERCA (Art. 13)

**📕 INFORMATIVA PER PARTECIPANTI**

```
├── 📍 Scopo: Informare il partecipante sul trattamento per ricerca
├── 📍 Base Giuridica: Art. 13 GDPR + Protocollo Comitato Etico
├── 📍 Contiene:
│   ├── Finalità ricerca scientifica
│   ├── Base giuridica (Art. 9(2)(j) + Art. 9(2)(a) GDPR)
│   ├── Obiettivi del progetto di ricerca
│   ├── Diritti partecipante (incluso ritiro dalla ricerca)
│   ├── Flusso anonimizzazione AI
│   ├── Human-in-the-Loop
│   └── Contatti Responsabile Scientifico
└── 📍 Per chi: Consegnare a ogni partecipante prima del consenso informato
```

---

### 📒 CONSENSO INFORMATO PER RICERCA (Art. 9)

**📓 MODULO DI CONSENSO INFORMATO**

```
├── 📍 Scopo: Ottenere consenso informato per partecipazione alla ricerca
├── 📍 Base Giuridica: Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) + Art. 9(2)(a) GDPR (consenso esplicito)
├── 📍 Contiene:
│   ├── Dati partecipante
│   ├── Finalità ricerca scientifica (non commerciale)
│   ├── Obiettivi misurabili del progetto (O1-O5)
│   ├── Human-in-the-Loop
│   ├── Zero-Persistence API Key
│   ├── Base giuridica completa (Art. 6, 9, 22)
│   ├── Diritto ritiro dalla ricerca
│   └── Conservazione dati anonimizzati post-ricerca
└── 📍 Per chi: Firma da ogni partecipante (conforme protocollo Comitato Etico)
```

---

## 🔄 FLUSSO DOCUMENTALE OPERATIVO

### FASE 1: CONFIGURAZIONE INIZIALE

1. **📘 Manuale Privacy** → Formazione personale
2. **📗 Nomina Responsabile** → Firma con Associazione
3. **📙 Integrazione Registro** → Aggiornamento registro

---

### FASE 2: RECLUTAMENTO PARTECIPANTE

1. **📕 Informativa Partecipanti** → Consegnare al potenziale partecipante
2. **📓 Modulo Consenso Informato** → Ottenere firma (conforme protocollo Comitato Etico)
3. **📋 SOP-001** → Registrare consenso nel sistema (con versione protocollo)
4. **📋 SOP-005** → Verificare criteri inclusione/esclusione

---

### FASE 3: TRATTAMENTO IN CORSO (RICERCA)

1. **🔄 SOP-002** → Anonimizzazione automatica (local-first)
2. **🔄 SOP-003** → Validazione obbligatoria ricercatore/fisioterapista
3. **📊 Audit Log** → Registrazione attività per conformità ricerca
4. **📊 Raccolta Metriche** → Dati per obiettivi O1-O5

---

### FASE 4: GESTIONE DIRITTI E RITIRO

1. **📋 SOP diritti** → Gestione richieste partecipanti
2. **📋 SOP-007** → Gestione ritiro partecipanti dalla ricerca
3. **⚠️ SOP data breach** → Gestione incidenti
4. **🔄 Aggiornamenti** → Manutenzione documentazione
5. **📊 Report Comitato Etico** → Report periodici sullo stato ricerca

---

## 🛡️ MISURE TECNICHE CHIAVE GDPR

### 1. ANONIMIZZAZIONE LOCAL-FIRST 🔒

- **📍 GDPR:** Art. 25 (Privacy by Design)
- **📍 Documento:** Manuale Parte V + Informativa
- **📍 Implementazione:** PrivacyAnonymizer su VPS OVH Roubaix, Francia (UE)
- **📍 Perché:** Dati de-identificati PRIMA di lasciare controllo UE

---

### 2. HUMAN-IN-THE-LOOP OBBLIGATORIO 👨‍⚕️

- **📍 GDPR:** Art. 22 (Decisioni automatizzate)
- **📍 Documento:** SOP-003 (*Validazione dati estratti*) + Tutti i documenti
- **📍 Implementazione:** Dashboard — conferma esplicita che l'ETL cognitico ha strutturato correttamente i dati prima della convalida in DB e dell'uso nei flussi clinici/statistici interni
- **📍 Perché:** Il professionista resta responsabile del referto; l'IA fornisce solo proposte strutturate (cfr. §19.0 Manuale)

---

### 3. API KEY E SEPARAZIONE DAL CONTENUTO CLINICO 🔑

- **📍 GDPR:** Art. 32 (Sicurezza del trattamento)
- **📍 Documento:** Manuale **§14.2** e **§26.1** (BYOK: chiave nel profilo `utenti`; **mai** nelle tabelle `analisi` insieme al JSON clinico)
- **📍 Implementazione:** chiave personale (BYOK) per chiamate Google; risposta AI salvata separatamente
- **📍 Perché:** BYOK richiede persistenza della chiave sul profilo; il GDPR richiede di **non mescolare** credenziali e contenuto clinico nei medesimi record

---

### 4. BYOK (BRING YOUR OWN KEY) 🗝️

- **📍 GDPR:** Art. 28 / rapporti con fornitore cloud (processor)
- **📍 Documento:** Manuale **§14**; `GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md` se presente
- **📍 Implementazione:** API Key / progetto Google del titolare o dello studio; regione UE a carico del configuratore
- **📍 Perché:** Controllo del configuratore sull’account cloud e separazione tra fornitore software (Associazione) e fornitore calcolo (Google)

---

## 📊 DIRITTI DEGLI INTERESSATI (PARTECIPANTI ALLA RICERCA)

| Diritto | Articolo GDPR | Documento di riferimento | Note per Ricerca |
|---------|---------------|--------------------------|------------------|
| **Accesso** | Art. 15 | Informativa + SOP diritti | Applicabile |
| **Rettifica** | Art. 16 | SOP diritti | Applicabile |
| **Cancellazione** | Art. 17 | SOP diritti | Limitato: dati anonimizzati possono essere conservati se necessari per ricerca |
| **Limitazione** | Art. 18 | SOP diritti | Applicabile |
| **Portabilità** | Art. 20 | SOP diritti (formati JSON/PDF) | Applicabile ai dati forniti direttamente |
| **Opposizione** | Art. 21 | Informativa | Non applicabile se trattamento necessario per ricerca (Art. 21(6)) |
| **Ritiro dalla Ricerca** | Art. 7 + Protocollo | Modulo Consenso Informato | Diritto di ritirarsi in qualsiasi momento (SOP-007) |

---

## ⚠️ GESTIONE RISCHI E CONFORMITÀ

### DPIA (Data Protection Impact Assessment per Ricerca)

- **📍 GDPR:** Art. 35 (Valutazione d'impatto)
- **📍 Documento:** Manuale Parte III - DPIA per Progetto di Ricerca
- **📍 Quando:** Obbligatorio per AI su dati sanitari in contesto di ricerca
- **📍 Contenuto:** Matrice rischi + mitigazioni specifiche per partecipanti alla ricerca
- **📍 Conformità:** Protocollo di studio, ove effettivamente approvato dal Comitato Etico

---

### DATA BREACH PROCEDURE

- **📍 GDPR:** Art. 33-34 (Notifica violazione)
- **📍 Documento:** SOP-020 (Gestione Data Breach)
- **📍 Tempistiche:** Notifica Garante entro 72h se rischio alto

---

### AUDIT E VERIFICA

- **📍 GDPR:** Art. 24 (Responsabilizzazione)
- **📍 Documento:** Manuale Parte V + Log audit
- **📍 Frequenza:** Trimestrale tecnica, annuale completa

---

### BACKUP E CONTINUITÀ (sintesi — dettaglio in Manuale §21.1)

- **📍 Livelli:** backup **GPG** sul server (VPS) con **registry JSONL** (hash); replica **offsite** su repository Git **privato** con **solo** artefatti cifrati (`.gpg`) + registry; backup da **app** (AES/Fernet, tabella `backup_log`).
- **📍 Controllo compliance repo offsite:** verifica periodica che nell’indice Git non compaiano database/SQL in chiaro; esito anche visibile in app (pagina Backup per ruoli autorizzati) tramite file di stato; dettaglio operativo in **`docs/BACKUP_CRON_VPS.md`**.
- **📍 Privacy by design:** disporre di job legacy che copiano `.db` in chiaro su Git è **incompatibile** con il modello attuale — vedi Manuale §21.1 e check-list crontab.

---

## 📅 CALENDARIO OBBLIGHI

### GIORNALIERO

- ✅ Verifica consensi prima elaborazione AI
- ✅ Backup automatici (VPS GPG +, dove configurato, cron backup app cifrato)
- ✅ Monitoraggio log sicurezza

---

### MENSILE

- 🔄 Review log accessi e attività sospette
- 🔄 Aggiornamenti sicurezza software
- 🔄 Verifica backup

---

### TRIMESTRALE

- 📊 Audit tecnico compliance
- 📊 Review DPIA e rischi
- 📊 Aggiornamento formazione personale

---

### ANNUALE

- 🗓️ Review completa documentazione privacy
- 🗓️ Aggiornamento manuale privacy
- 🗓️ Test disaster recovery
- 🗓️ Valutazione fornitori (Art. 28)

---

## 🎯 PUNTI CHIAVE PER IL RESPONSABILE SCIENTIFICO

### 1. RESPONSABILITÀ PRINCIPALI 📝

- ✅ Rispettare rigorosamente il protocollo di studio, ove effettivamente approvato dal Comitato Etico
- ✅ Ottenere consenso informato da ogni partecipante (conforme protocollo)
- ✅ Configurare Data Residency EU su Google Cloud (se applicabile)
- ✅ Validare OBBLIGATORIAMENTE tutti i risultati AI (human-in-the-loop)
- ✅ Conservare dati identificativi per durata progetto + 5 anni (max)
- ✅ Anonimizzare dati identificativi post-ricerca
- ✅ Report periodici al Comitato Etico sullo stato della ricerca

---

### 2. DOCUMENTI DA CONSERVARE 🗄️

**Obbligatori:**
- Manuale Privacy (v2.4 - Progetto di Ricerca; dettaglio backup §21.1; §18.9 multi-finalità)
- Registro Trattamenti (finalità ricerca)
- Consensi Informati partecipanti (conforme protocollo Comitato Etico)
- Protocollo di Studio approvato
- Approvazione Comitato Etico

**Operativi:**
- Informativa consegnata
- Log attività
- Backup

**Contrattuali:**
- Nomina Responsabile
- Accordi fornitori

---

### 3. VERIFICHE PERIODICHE 🔍

- ☑️ Consensi informati partecipanti aggiornati e conformi protocollo
- ☑️ Conformità al protocollo di studio approvato
- ☑️ Configurazione Google Cloud corretta (EU region) - se applicabile
- ☑️ Backup funzionanti e testati
- ☑️ Ricercatori e personale formato su procedure privacy e ricerca
- ☑️ Report periodici al Comitato Etico
- ☑️ Raccolta metriche per obiettivi O1-O5

---

## 📞 IN CASO DI...

### AUDIT AUTORITÀ

- Presentare Manuale Privacy completo
- Mostrare Registro Trattamenti aggiornato
- Dimostrare Consensi pazienti raccolti
- Illustrare Misure tecniche implementate
- Fornire Log audit delle attività

---

### RICHIESTA PARTECIPANTE / RITIRO DALLA RICERCA

- Verificare identità richiedente
- Applicare SOP diritti interessati (con limitazioni specifiche per ricerca)
- Applicare SOP-007 per gestione ritiro dalla ricerca
- Rispondere entro 30 giorni (60 se complesso)
- Documentare tutto (incluso motivo ritiro se fornito)

---

### VIOLAZIONE DATI

- Attivare SOP data breach
- Valutare rischio entro 72 ore
- Notificare Garante se rischio alto
- Comunicare interessati se necessario

---

## ✅ CHECKLIST CONFORMITÀ FINALE (PROGETTO DI RICERCA)

- [ ] Documentazione completa e aggiornata (Manuale v2.4 - Progetto di Ricerca)
- [ ] Protocollo di studio: approvazione del Comitato Etico da documentare
- [ ] Consensi Informati per ricerca raccolti (conforme protocollo)
- [ ] Human-in-the-Loop implementato e verificato
- [ ] Anonimizzazione local-first funzionante
- [ ] Data Residency EU configurata su Google Cloud (se applicabile)
- [ ] Backup regolari e testati
- [ ] Ricercatori e personale formato su procedure GDPR e ricerca
- [ ] Audit log attivi e monitorati
- [ ] DPIA per Progetto di Ricerca completato e aggiornato
- [ ] Procedure incidenti pronte all'uso
- [ ] Report periodici al Comitato Etico
- [ ] Raccolta metriche per obiettivi O1-O5 in corso
- [ ] Verificata **coerenza codice ↔ Manuale** (`docs/CODE_PRIVACY_COHERENCE.md`, Manuale §27.0)

---

## 📌 NOTE FINALI

Questa guida sintetica rappresenta una **mappa concettuale** della documentazione GDPR del sistema aNETomy Clinic AI. 

Per dettagli completi, fare riferimento ai documenti specifici indicati:

- **Manuale di Gestione Privacy v2.4 (Progetto di Ricerca)** - Documentazione completa (§21 backup / offsite / DR; §18.9 TS/FSE; §27.0 coerenza codice)
- **`docs/CODE_PRIVACY_COHERENCE.md`** — Matrice affermazioni privacy ↔ file sorgente (manutenzione a ogni cambio rilevante)
- **Protocollo di Studio** - Approvato dal Comitato Etico
- **Registro dei Trattamenti** - Finalità ricerca scientifica
- **Nomina Responsabile Art. 28** - Relazione Titolare-Responsabile
- **Informativa Partecipanti Art. 13** - Informazione partecipanti alla ricerca
- **Modulo Consenso Informato Art. 9** - Consenso per partecipazione alla ricerca

---

**Versione:** 2.7 — Sintesi allineata al Manuale v2.7 (Dettatura facoltativa della nota clinica)  
**Data:** Settembre 2026  
**Sistema:** aNETomy Clinic AI - Progetto di Ricerca Scientifica  
**Associazione The Anatomical Network**  
**Responsabile Scientifico:** Daniele Della Posta




