# 📋 MANUALE DI GESTIONE DATI E PRIVACY PER PROGETTO DI RICERCA
## aNETomy Clinic AI - Progetto di Ricerca Scientifica

**Versione:** 2.7 — Continuazione v2.5 + **Dettatura facoltativa della nota clinica** (§22.4.3), prevista tramite Google Cloud Speech-to-Text su progetto centralizzato Associazione The Anatomical Network  
**Data:** Settembre 2026  
**Conformità:** GDPR (Reg. UE 2016/679), D.Lgs. 196/2003, Linee Guida Garante Privacy, Normativa Ricerca Scientifica  
**Stato di attivazione:** la precedente dettatura facoltativa della nota clinica generica del browser non è il modello conforme documentato. La nuova funzione Speech-to-Text deve rimanere disabilitata sui dati reali fino al completamento dei prerequisiti tecnici, contrattuali e documentali elencati al §22.4.3.

---

## 🎯 SCOPO DEL DOCUMENTO

Il presente Manuale di Gestione Dati e Privacy è redatto specificamente per il **Progetto di Ricerca Scientifica "aNETomy Clinic AI"**. 

**Natura del Progetto:**
- **Tipo:** Progetto di Ricerca Scientifica Pura
- **Fase Attuale:** Fase 2 - Studio di Validazione Clinica Controllata (6 mesi)
- **Finalità:** Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata della valutazione medico/fisioterapica basata sul metodo SOAP e sulla codifica ICD-11, con anonimizzazione local-first dei dati sensibili
- **Non è un prodotto commerciale** pronto per l'immissione sul mercato
- **Esente dall'AI Act** ai sensi dell'Art. 2(5) - Ricerca Scientifica

**Base Giuridica Principale:**
- **Art. 9(2)(j) GDPR:** Interessi pubblici nel settore della sanità pubblica (ricerca scientifica)
- **Art. 9(2)(a) GDPR:** Consenso esplicito per finalità di ricerca scientifica

**Responsabile Scientifico:** Dr. Daniele Della Posta (Ideatore e Titolare della Piattaforma, Presidente di Associazione The Anatomical Network)  

**Regola sui ruoli:** i ruoli GDPR sono attribuiti per singola finalità e devono essere confermati dagli accordi. Per il progetto di ricerca l’Associazione può operare come titolare se determina finalità e mezzi; nell’uso clinico autonomo il professionista o lo studio può essere titolare e l’Associazione responsabile tecnico ex Art. 28, con Google Cloud quale eventuale sub-responsabile per Speech-to-Text. L’Associazione non deve essere indicata contemporaneamente come titolare e responsabile del medesimo trattamento.
**Ente Capofila:** Associazione The Anatomical Network  
**Collaboratori Scientifici:**
- Prof. Ferdinando Paternostro - Ricercatore del Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze (supervisione metodologica e validazione statistica)
- Dr. Jacopo Junio Valerio Branca - Ricercatore del Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze (supervisione metodologica e validazione statistica)

**Partner di Ricerca:**
- Federazione Italiana Fisioterapisti dello Sport (FIFS) (reclutamento professionisti e validazione sul campo)

**Comitato Etico (stato al 2026):** L’approvazione da parte di un **Comitato Etico (CE)** non è sempre immediata; il progetto è in **fase di individuazione** di un CE competente e di presentazione della proposta di **disegno dello studio** ai fini di parere favorevole. Fino al deposito dell’esito formale, i campi «nome CE / protocollo» nei moduli restano **da compilare** non appena disponibili. Ciò **non** sostituisce gli obblighi privacy GDPR (documentati separatamente dal percorso etico-deontologico del CE).

---

## 📚 INDICE GENERALE

### PARTE I - CORPO CENTRALE (Progetto di Ricerca)
1. [Anagrafica e Organigramma](#1-anagrafica-e-organigramma)
2. [Etica della Ricerca e Approvazione Comitato Etico](#2-etica-della-ricerca-e-approvazione-comitato-etico)
3. [Definizioni di Legge](#3-definizioni-di-legge)
4. [Basi Giuridiche del Trattamento](#4-basi-giuridiche-del-trattamento)
5. [Diritti degli Interessati](#5-diritti-degli-interessati)
6. [Categorie di Dati Trattati](#6-categorie-di-dati-trattati)
7. [Finalità del Trattamento](#7-finalità-del-trattamento)
8. [Conservazione dei Dati](#8-conservazione-dei-dati)

### PARTE II - ALLEGATO TECNICO SaaS & VPS
8. [Architettura del Sistema](#8-architettura-del-sistema) (include [8.5 Flusso completo di acquisizione e trattamento dati](#85-flusso-completo-di-acquisizione-e-trattamento-dati))
9. [Sicurezza del Server VPS](#9-sicurezza-del-server-vps)
10. [Multi-Tenancy e Separazione Dati](#10-multi-tenancy-e-separazione-dati)
11. [Misure di Sicurezza Informatica](#11-misure-di-sicurezza-informatica)
12. [Cifratura e Protezione Dati](#12-cifratura-e-protezione-dati)

### PARTE III - VALUTAZIONE D'IMPATTO SULLA RICERCA (DPIA)
13. [DPIA - Data Protection Impact Assessment per Progetto di Ricerca](#13-dpia-data-protection-impact-assessment-per-progetto-di-ricerca) (incl. [§13.4 Biometrici / genetici](#134-perimetro-dati-biometrici-e-assenza-di-dati-genetici-aggiornamento-dpia))
14. [Analisi del Trattamento mediante AI](#14-analisi-del-trattamento-mediante-ai)
15. [Algoritmo di Anonimizzazione](#15-algoritmo-di-anonimizzazione)
16. [Rischi e Mitigazioni AI](#16-rischi-e-mitigazioni-ai)
17. [Controllo Qualità e Validazione](#17-controllo-qualità-e-validazione)

### PARTE IV - REGISTRO DEI TRATTAMENTI E SOP
18. [Registro dei Trattamenti (Art. 30 GDPR)](#18-registro-dei-trattamenti-art-30-gdpr) (incl. [§18.9 TS / FSE / fatturazione paziente](#189-trattamento-8-adempimenti-fiscali-tessera-sanitaria-e-fse-sul-paziente-in-carico-allo-studio))
19. [Procedure Operative Standard (SOP)](#19-procedure-operative-standard-sop)
20. [Gestione Data Breach](#20-gestione-data-breach)
21. [Backup e Disaster Recovery](#21-backup-e-disaster-recovery)
22. [Esercizio Diritti Interessati](#22-esercizio-diritti-interessati) (include [22.4 Misure Tecniche - Integrazione Flussi Tecnici](#224-misure-tecniche---integrazione-flussi-tecnici-addendum-v21))
23. [Manutenzione e Aggiornamenti](#23-manutenzione-e-aggiornamenti)
24. [Clausola di Manleva e Responsabilità dell'Utente](#24-clausola-di-manleva-e-responsabilità-dellutente)
25. [Protezione della Proprietà Intellettuale](#25-protezione-della-proprietà-intellettuale)

### PARTE V - VERIFICA TECNICA E CONFORMITÀ IMPLEMENTATA
26. [Conferma Tecnica Privacy GDPR](#26-conferma-tecnica-privacy-gdpr)
27. [Documentazione Tecnica di Riferimento](#27-documentazione-tecnica-di-riferimento)
28. [Revisioni e Aggiornamenti Tecnici](#28-revisioni-e-aggiornamenti-tecnici)

---

# PARTE I - CORPO CENTRALE (Progetto di Ricerca)

## 1. ANAGRAFICA E ORGANIGRAMMA

### 1.1 Titolare del Trattamento

**Dati del Titolare:**
- **Nome/Ragione Sociale:** Associazione The Anatomical Network
- **Titolare:** Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta.
- **Indirizzo:** _________________________
- **Partita IVA:** _________________________
- **Codice Fiscale:** _________________________
- **Telefono:** _________________________
- **PEC:** _________________________

**Ruolo:** Il Titolare del Trattamento è l'ente responsabile del progetto di ricerca scientifica "aNETomy Clinic AI". Il Titolare ha la responsabilità principale del trattamento e decide le finalità e i mezzi del trattamento stesso nell'ambito del progetto di ricerca.

**Responsabile Scientifico:**
- **Nome:** Dr. Daniele Della Posta
- **Qualifica:** Ideatore e Titolare della Piattaforma, Presidente di Associazione The Anatomical Network
- **Affiliazione:** Associazione The Anatomical Network
- **Email:** _________________________

**Ente Capofila:**
- **Nome Ente:** Associazione The Anatomical Network
- **Ruolo:** Capofila e coordinatore operativo del progetto
- **Titolare del Trattamento:** Associazione The Anatomical Network (responsabile principale del trattamento dati)

**Collaboratori Scientifici:**
- **Prof. Ferdinando Paternostro** - Ricercatore del Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze
  - Ruolo: Supervisione metodologica sugli aspetti di ricerca clinica e validazione statistica
  - **Nomina come Responsabile del Trattamento:** Sì (per attività di analisi statistica e supervisione metodologica - vedi Sezione 1.5)
- **Dr. Jacopo Junio Valerio Branca** - Ricercatore del Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze
  - Ruolo: Supervisione metodologica sugli aspetti di ricerca clinica e validazione statistica
  - **Nomina come Responsabile del Trattamento:** Sì (per attività di analisi statistica e supervisione metodologica - vedi Sezione 1.5)

**Nota – Rapporti con l’Università di Firenze:** Non sussiste alcun accordo con l’Università degli Studi di Firenze (UniFi) in quanto istituzione. La collaborazione è stipulata **direttamente** con i singoli ricercatori (Prof. Paternostro e Dr. Jacopo Junio Valerio Branca) in qualità di **collaboratori scientifici volontari** (free lance). La loro affiliazione al Dipartimento di Medicina Clinica e Sperimentale (UniFi) è indicata a solo titolo di contesto professionale e per il **ruolo che avranno nelle future pubblicazioni** scientifiche derivanti dal progetto; tale ruolo sarà definito in sede di redazione degli articoli.


- **Federazione Italiana Fisioterapisti dello Sport (FIFS)**
  - Ruolo: Reclutamento di professionisti clinici e validazione sul campo in ambito sportivo-riabilitativo
  - Referenti: Dr. Riccardo Torquati (Presidente FIFS), Dr. Andrea Bonetto
  - **Nomina come Responsabile del Trattamento:** Sì (per attività di reclutamento e validazione clinica - vedi Sezione 1.5)

### 1.2 Gestione Tecnica dell'Infrastruttura

**NOTA IMPORTANTE - Scenario B (Associazione = Titolare Unico):**
In questo scenario, Associazione The Anatomical Network è il Titolare del Trattamento. L'Associazione non può essere "Responsabile del Trattamento" di se stessa (Art. 28 GDPR si applica solo a soggetti esterni che trattano dati per conto del Titolare).

**Gestione Tecnica Interna:**
- **Infrastruttura VPS:** Associazione The Anatomical Network gestisce direttamente la propria infrastruttura tecnologica (VPS OVH, Roubaix, Francia - UE) come parte delle proprie attività di Titolare
- **Software di Anonimizzazione:** L'anonimizzazione local-first è gestita internamente dall'Associazione mediante software proprietario (PrivacyAnonymizer) installato sulla VPS
- **Piattaforma:** aNETomy Clinic AI (marchio registrato di Daniele Della Posta)
- **Funzione:** Fornitura e gestione dell'infrastruttura tecnologica (VPS) e del software di anonimizzazione per l'elaborazione dei dati sanitari mediante Intelligenza Artificiale nell'ambito del progetto di ricerca scientifica

**Responsabili del Trattamento (Art. 28 GDPR) - Solo Partner Esterni:**
I veri Responsabili del Trattamento ai sensi dell'Art. 28 GDPR sono i partner esterni che trattano dati per conto dell'Associazione:
- **Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)** - per analisi statistica (vedi Sezione 1.5)
- **FIFS (Dr. Riccardo Torquati, Dr. Andrea Bonetto)** - per reclutamento e validazione clinica (vedi Sezione 1.5)

### 1.2.1 Capofila e potere decisionale (assenza di contitolarità)

**Associazione The Anatomical Network** è l’**unico capofila** del progetto software e del trattamento nell’ambito della piattaforma di ricerca descritta: decide **finalità e mezzi** del trattamento nei confronti dell’infrastruttura e del processo di ricerca strumentato dall’applicazione. I **collaboratori scientifici** e i **partner** (inclusa FIFS) **non** dispongono di ruolo decisionale GDPR sulle finalità o sui mezzi del trattamento; operano nei limiti di **nomine a Responsabile del trattamento** (Art. 28) o di mandati professionali **contrattualmente definiti**, senza configurare **contitolarità** (Art. 26) salvo futuri accordi scritti espliciti che modifichino tale schema (da riflettere allora nel registro e nel presente manuale).

### 1.3 Amministratore di Sistema

**Ruolo:** L'Amministratore di Sistema è responsabile della gestione tecnica della piattaforma, inclusa:
- Configurazione e manutenzione del server VPS
- Gestione accessi e autenticazione
- Monitoraggio sicurezza
- Backup e disaster recovery
- Gestione chiavi SSH e accessi root
- Configurazione firewall e sicurezza network

**Designazione:** [Nome Amministratore di Sistema se applicabile]

### 1.3.1 Nomina Formale Amministratore di Sistema

**Documento di Nomina:**

TITOLARE DEL TRATTAMENTO: _________________________  
**NOMINA COME AMMINISTRATORE DI SISTEMA:** [Nome Amministratore]

**OGGETTO DELLA NOMINA:**
Il sottoscritto Amministratore di Sistema è incaricato di:
- Gestione tecnica del server VPS (configurazione, manutenzione, aggiornamenti)
- Accesso root/SSH al server (chiavi SSH gestite secondo procedure di sicurezza)
- Monitoraggio sicurezza e log di sistema
- Gestione backup e disaster recovery
- Configurazione firewall e misure di sicurezza network

**OBBLIGHI DELL'AMMINISTRATORE:**
1. **Sicurezza Accessi:**
   - Chiavi SSH gestite con password complesse
   - Accessi SSH registrati in log dedicati
   - Rotazione chiavi SSH periodica (ogni 90 giorni)
   - Nessun accesso condiviso o chiavi SSH su sistemi non autorizzati

2. **Log e Tracciamento:**
   - Tutti gli accessi SSH vengono registrati (timestamp, IP, comandi eseguiti)
   - Log conservati per 1 anno
   - Review log mensile per attività sospette

3. **Separazione Dati:**
   - L'Amministratore NON ha accesso ai contenuti dei database (solo gestione tecnica)
   - Accesso limitato a configurazioni sistema, non a dati pazienti
   - Nessuna possibilità di visualizzare dati identificativi

4. **Confidenzialità:**
   - Obbligo di riservatezza su tutti i dati e configurazioni
   - Divieto accesso non autorizzato
   - Notifica immediata al Titolare in caso di incidenti

**DURATA:**
La presente nomina ha durata pari a 18 (diciotto) mesi decorrenti dalla data di avvio ufficiale della Fase 2 di validazione clinica, o fino a revoca da parte del Titolare con preavviso di 30 giorni.

Firma Titolare: _________________________ Data: ____  
Firma Amministratore di Sistema: _________________________ Data: ____

**Allegati:**
- Elenco chiavi SSH autorizzate
- Procedure gestione accessi SSH
- Template log accessi

### 1.4 Incaricati del Trattamento

Gli incaricati del trattamento sono:
- **Responsabile Scientifico** (Dr. Daniele Della Posta) - coordinamento generale
- **Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)** - supervisione metodologica e analisi statistica
- **Fisioterapisti FIFS** - validazione clinica sul campo (Fase 2) (sotto supervisione Dr. Riccardo Torquati, Dr. Andrea Bonetto)
- **Soci co-sviluppatori** - testing usabilità e feedback (Fase 1)
- **Personale tecnico** del Responsabile (solo per manutenzione, senza accesso a dati identificativi)
- **Supervisori/Consulenti** del progetto (con accessi limitati e NDA)

**Distinzione per Fase:**
- **Fase 1 (Co-sviluppo):** Soci/fisioterapisti co-sviluppatori testano in scenari simulati
- **Fase 2 (Validazione):** Fisioterapisti FIFS partecipano allo studio osservazionale pilota con dati reali (richiede approvazione Comitato Etico)

---

### 1.5 Governance della Collaborazione Istituzionale e Accordi di Cooperazione

**Base Giuridica:**
La collaborazione tra Associazione The Anatomical Network (Titolare), Collaboratori Scientifici e FIFS è regolata da **Accordi di Cooperazione per la Ricerca (Research Collaboration Agreements)** che specificano ruoli, responsabilità e flussi di dati nel rispetto del GDPR e del protocollo di studio, ove effettivamente approvato dal Comitato Etico.

#### 1.5.1 Accordi di Cooperazione per la Ricerca

**Rapporto con i Collaboratori Scientifici (Paternostro e Branca):** La collaborazione con Prof. Paternostro e Dr. Jacopo Junio Valerio Branca non è regolata da un accordo con l’Università di Firenze (UniFi). L’accordo è stipulato **direttamente con i due ricercatori** in qualità di **collaboratori scientifici volontari** (free lance); la loro affiliazione UniFi è indicata per contesto e per il **ruolo nelle future pubblicazioni**, da definire in sede di redazione degli articoli.

**Documenti Richiesti (da predisporre prima della Fase 2):**

1. **Accordo di Cooperazione Associazione – Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)**
   - Stipulato con i singoli ricercatori (nessun accordo con UniFi come ente)
   - Specifica responsabilità per analisi statistica e supervisione metodologica
   - Definisce flussi di dati tra Associazione e Collaboratori Scientifici
   - Nomina formale come Responsabili del Trattamento per le attività specifiche (Art. 28 GDPR)
   - Ruolo nelle pubblicazioni scientifiche da definire in seguito
   - Garanzie di sicurezza e conformità GDPR

2. **Accordo di Cooperazione Associazione - FIFS**
   - Specifica responsabilità FIFS per reclutamento professionisti e validazione clinica
   - Definisce flussi di dati tra Associazione e FIFS
   - Nomina formale Dr. Riccardo Torquati e Dr. Andrea Bonetto come Responsabili del Trattamento per attività specifiche
   - Garanzie di sicurezza e conformità GDPR

#### 1.5.2 Responsabilità Specifiche per Partner

**Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca):**

| Attività | Responsabilità GDPR | Tipo Dati | Base Giuridica |
|----------|---------------------|-----------|----------------|
| Supervisione metodologica | Responsabile del Trattamento (Art. 28 GDPR) | Dati anonimizzati per analisi statistica | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) |
| Validazione statistica | Responsabile del Trattamento (Art. 28 GDPR) | Dati aggregati e anonimizzati | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) |
| Analisi metriche O2, O3, O4 | Responsabile del Trattamento (Art. 28 GDPR) | Dati anonimizzati per validazione | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) |

**Federazione Italiana Fisioterapisti dello Sport (Dr. Riccardo Torquati, Dr. Andrea Bonetto):**

| Attività | Responsabilità GDPR | Tipo Dati | Base Giuridica |
|----------|---------------------|-----------|----------------|
| Reclutamento professionisti | Responsabile del Trattamento (Art. 28 GDPR) | Dati anagrafici professionisti (non pazienti) | Art. 6(1)(f) GDPR (interesse legittimo) |
| Coordinamento validazione clinica | Responsabile del Trattamento (Art. 28 GDPR) | Dati anonimizzati per validazione O2, O3, O4 | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) |
| Raccolta feedback fisioterapisti | Responsabile del Trattamento (Art. 28 GDPR) | Dati anonimizzati per metriche O3 | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) |

#### 1.5.3 Flussi di Dati tra i Soggetti

**Flusso 1: Associazione → Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)**

```
Associazione (Titolare)
    ↓
[Dati anonimizzati per analisi statistica]
    ↓
Collaboratori Scientifici (Responsabili - Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)
    ↓
[Analisi statistiche, validazione metriche O2, O3, O4]
    ↓
[Report anonimizzati per pubblicazione]
```

**Garanzie:**
- Dati sempre anonimizzati prima del trasferimento
- Trasferimento solo per finalità di ricerca specificate nel protocollo
- Accordi di cooperazione che specificano misure di sicurezza
- Nomina formale ai sensi Art. 28 GDPR

**Flusso 2: Associazione → FIFS**

```
Associazione (Titolare)
    ↓
[Dati anonimizzati per validazione clinica]
    ↓
FIFS (Responsabili - Dr. Riccardo Torquati, Dr. Andrea Bonetto)
    ↓
[Coordinamento fisioterapisti, raccolta feedback, validazione O2, O3, O4]
    ↓
[Report anonimizzati per ricerca]
```

**Garanzie:**
- Dati sempre anonimizzati prima del trasferimento
- Trasferimento solo per finalità di ricerca specificate nel protocollo
- Accordi di cooperazione che specificano misure di sicurezza
- Nomina formale ai sensi Art. 28 GDPR

**Flusso 3: FIFS → Associazione (Reclutamento)**

```
FIFS (Responsabili - Dr. Riccardo Torquati, Dr. Andrea Bonetto)
    ↓
[Dati anagrafici professionisti fisioterapisti - NON dati pazienti]
    ↓
Associazione (Titolare)
    ↓
[Gestione accessi piattaforma per professionisti]
```

**Garanzie:**
- Solo dati anagrafici professionisti (non dati sanitari pazienti)
- Base giuridica: Art. 6(1)(f) GDPR (interesse legittimo per ricerca)
- Finalità: Reclutamento professionisti per studio di validazione

#### 1.5.4 Nomine Formali come Responsabili del Trattamento

**Nomina Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca):**

**Documento di Nomina (Art. 28 GDPR):**

TITOLARE DEL TRATTAMENTO: Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta  
**NOMINA COME RESPONSABILI DEL TRATTAMENTO:** Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca  
**AFFILIAZIONE:** Collaboratori scientifici volontari (affiliazione: Dipartimento di Medicina Clinica e Sperimentale, UniFi; nessun accordo con l'Ateneo; operano a titolo personale)

**OGGETTO DELLA NOMINA:**
I Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca), in qualità di collaboratori scientifici volontari (affiliazione: Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze; nessun accordo con l'Ateneo), sono nominati Responsabili del Trattamento ai sensi dell'Art. 28 GDPR per le seguenti attività nell'ambito del progetto di ricerca "aNETomy Clinic AI":

- Supervisione metodologica sugli aspetti di ricerca clinica
- Analisi statistica dei dati anonimizzati per validazione metriche O2, O3, O4
- Elaborazione statistica per pubblicazione scientifica
- Validazione metodologica del protocollo di studio

**OBBLIGHI DEL RESPONSABILE:**
1. Trattare dati ESCLUSIVAMENTE per finalità di ricerca scientifica specificate nel protocollo
2. Ricevere solo dati anonimizzati (nessun dato identificativo)
3. Implementare misure di sicurezza adeguate (Art. 32 GDPR)
4. Non utilizzare dati per finalità diverse dalla ricerca
5. Garantire conformità GDPR per tutte le attività svolte
6. Notificare immediatamente al Titolare eventuali violazioni dati

**DURATA:**
Durata pari a 18 (diciotto) mesi decorrenti dalla data di avvio ufficiale della Fase 2 di validazione clinica, o fino a revoca da parte del Titolare con preavviso di 30 giorni.

Firma Titolare: _________________________ Data: ____  
Firma Responsabile (Prof. Ferdinando Paternostro): _________________________ Data: ____  
Firma Responsabile (Dr. Jacopo Junio Valerio Branca): _________________________ Data: ____

---

**Nomina FIFS (Dr. Riccardo Torquati, Dr. Andrea Bonetto):**

**Documento di Nomina (Art. 28 GDPR):**

TITOLARE DEL TRATTAMENTO: Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta  
**NOMINA COME RESPONSABILE DEL TRATTAMENTO:** Federazione Italiana Fisioterapisti dello Sport (FIFS)  
REFERENTI: Dr. Riccardo Torquati (Presidente FIFS), Dr. Andrea Bonetto

**OGGETTO DELLA NOMINA:**
La Federazione Italiana Fisioterapisti dello Sport (FIFS), rappresentata da Dr. Riccardo Torquati e Dr. Andrea Bonetto, è nominata Responsabile del Trattamento ai sensi dell'Art. 28 GDPR per le seguenti attività nell'ambito del progetto di ricerca "aNETomy Clinic AI":

- Reclutamento di professionisti fisioterapisti per lo studio di validazione (Fase 2)
- Coordinamento validazione clinica sul campo in ambito sportivo-riabilitativo
- Raccolta feedback da parte di fisioterapisti per metriche O3 (usabilità)
- Validazione accuratezza raccomandazioni ICD-11 (metrica O2)
- Validazione complexity score (metrica O4)

**OBBLIGHI DEL RESPONSABILE:**
1. Trattare dati ESCLUSIVAMENTE per finalità di ricerca scientifica specificate nel protocollo
2. Ricevere solo dati anonimizzati per validazione (nessun dato identificativo pazienti)
3. Per reclutamento: trattare solo dati anagrafici professionisti (non dati sanitari pazienti)
4. Implementare misure di sicurezza adeguate (Art. 32 GDPR)
5. Non utilizzare dati per finalità diverse dalla ricerca
6. Garantire conformità GDPR per tutte le attività svolte
7. Notificare immediatamente al Titolare eventuali violazioni dati

**DURATA:**
Durata pari a 18 (diciotto) mesi decorrenti dalla data di avvio ufficiale della Fase 2 di validazione clinica, o fino a revoca da parte del Titolare con preavviso di 30 giorni.

Firma Titolare: _________________________ Data: ____  
Firma Responsabile (Dr. Riccardo Torquati / Dr. Andrea Bonetto): _________________________ Data: ____

#### 1.5.5 Separazione delle Responsabilità

**Principio Chiave:**
Ogni partner tratta solo i dati necessari per le proprie attività specifiche nel protocollo di ricerca. I dati identificativi dei partecipanti alla ricerca rimangono sempre sotto il controllo del Titolare (Associazione) e vengono anonimizzati prima di qualsiasi trasferimento ai partner.

**Mappa delle Responsabilità:**

```
┌─────────────────────────────────────────────────────────┐
│ Associazione The Anatomical Network, in persona del Dr. Daniele Della Posta (TITOLARE) │
│ - Gestione dati identificativi partecipanti             │
│ - Anonimizzazione local-first                           │
│ - Coordinamento generale progetto                       │
└─────────────────────────────────────────────────────────┘
           │                    │
           ↓                    ↓
┌──────────────────────┐  ┌──────────────────────┐
│ Collaboratori Scient. │  │ FIFS                 │
│ (RESPONSABILE)       │  │ (RESPONSABILE)       │
│ Paternostro, Branca  │  │ Dr. Torquati         │
│ (volontari, no accordo│  │                      │
│  con UniFi)          │  │ - Reclutamento       │
│ - Analisi statistica │  │ - Validazione clinica│
│ - Validazione O2,O3,O4│ │ - Solo dati anonimi  │
│ - Solo dati anonimi  │  │                      │
└──────────────────────┘  └──────────────────────┘
```

#### 1.5.6 Documentazione degli Accordi

**Documenti da Conservare:**
- Accordi di Cooperazione per la Ricerca (Research Collaboration Agreements)
- Nomine formali come Responsabili del Trattamento (Art. 28 GDPR)
- Registro dei Trattamenti aggiornato con attività dei partner
- Documentazione flussi di dati tra i soggetti
- Garanzie di sicurezza implementate da ciascun partner

**Revisione Periodica:**
- Review trimestrale degli accordi durante il progetto
- Verifica conformità alle attività specificate
- Aggiornamento in caso di modifiche al protocollo di studio

---

### 1.5 Governance della Collaborazione Istituzionale e Accordi di Cooperazione

**Base Normativa:**
La collaborazione tra Associazione The Anatomical Network (Titolare), Collaboratori Scientifici e FIFS è regolata da **Accordi di Cooperazione per la Ricerca (Research Collaboration Agreements)** che specificano ruoli, responsabilità e flussi di dati nel rispetto del GDPR e del protocollo di studio, ove effettivamente approvato dal Comitato Etico.

#### 1.5.1 Accordi di Cooperazione per la Ricerca

**Documenti Formali:**
- **Accordo di Cooperazione Associazione - Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca):** Regola supervisione metodologica e analisi statistica
- **Accordo di Cooperazione Associazione - FIFS:** Regola reclutamento professionisti e validazione clinica
- **Protocollo di Studio:** Approvato dal Comitato Etico, definisce obiettivi e metodologia

**Contenuti degli Accordi:**
1. **Definizione Ruoli GDPR:**
   - Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta: Titolare del Trattamento (responsabile principale)
   - Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca): Responsabili del Trattamento (per attività specifiche)
   - FIFS: Responsabile del Trattamento (per attività specifiche)

2. **Responsabilità Specifiche per Partner:**
   - **Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca):**
     - Supervisione metodologica ricerca clinica
     - Analisi statistica dati (metriche O2, O3, O4)
     - Validazione scientifica risultati
     - Raccolta e analisi dati per System Usability Scale (O3)
     - Elaborazione statistica correlazione complexity score (O4)
   
   - **FIFS (Dr. Riccardo Torquati, Dr. Andrea Bonetto):**
     - Reclutamento fisioterapisti per validazione clinica
     - Coordinamento validazione sul campo (Fase 2)
     - Raccolta valutazioni cliniche per confronto con AI
     - Validazione accuratezza codici ICD-11 (O2 - panel esperti)

3. **Flussi di Dati tra Soggetti:**

   **Flusso 1: Associazione → Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)**
   - **Dati Trasferiti:** Dati anonimizzati per analisi statistica (metriche O2, O3, O4)
   - **Formato:** Dataset anonimizzato, aggregato, senza identificativi
   - **Finalità:** Analisi statistica, validazione scientifica, elaborazione risultati
   - **Garanzie:** 
     - Dati già anonimizzati prima del trasferimento
     - Accordo di cooperazione con clausole GDPR
     - Nomina formale Collaboratori Scientifici come Responsabili (Art. 28 GDPR)
     - Obbligo anonimizzazione ulteriore se necessario
   
   **Flusso 2: Associazione → FIFS**
   - **Dati Trasferiti:** Dati anonimizzati per validazione clinica (valutazioni SOAP anonimizzate)
   - **Formato:** Dataset anonimizzato per confronto cieco valutazioni AI vs clinici esperti
   - **Finalità:** Validazione accuratezza raccomandazioni ICD-11 (O2)
   - **Garanzie:**
     - Dati già anonimizzati prima del trasferimento
     - Accordo di cooperazione con clausole GDPR
     - Nomina formale FIFS come Responsabile (Art. 28 GDPR)
     - Accesso limitato solo a fisioterapisti autorizzati
   
   **Flusso 3: FIFS → Associazione**
   - **Dati Trasferiti:** Feedback validazione clinica, valutazioni esperti, metriche O2
   - **Formato:** Report aggregati, dati anonimizzati
   - **Finalità:** Integrazione risultati validazione nel progetto
   - **Garanzie:** Nessun dato identificativo incluso nei feedback

   **Flusso 4: Collaboratori Scientifici → Associazione**
   - **Dati Trasferiti:** Risultati analisi statistica, report metriche O3, O4
   - **Formato:** Report aggregati, statistiche, dati anonimizzati
   - **Finalità:** Integrazione risultati analisi statistica nel progetto
   - **Garanzie:** Nessun dato identificativo incluso nei report

#### 1.5.2 Nomina Formale Responsabili del Trattamento (Art. 28 GDPR)

**Collaboratori Scientifici - Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca**

**Documento di Nomina:**
- **Titolare:** Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta
- **Responsabili Nominati:** Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca
- **Affiliazione:** Ricercatori del Dipartimento di Medicina Clinica e Sperimentale, Sezione Anatomia e Istologia, Università degli Studi di Firenze

**Oggetto della Nomina:**
I Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca) sono nominati Responsabili del Trattamento ai sensi dell'Art. 28 GDPR per le seguenti attività nell'ambito del progetto di ricerca:

1. Supervisione metodologica sugli aspetti di ricerca clinica
2. Analisi statistica dei dati anonimizzati (metriche O2, O3, O4)
3. Raccolta e analisi dati per System Usability Scale (O3)
4. Elaborazione statistica correlazione complexity score (O4)
5. Validazione scientifica dei risultati della ricerca

**Dati Trattati:**
- Dati anonimizzati (già de-identificati prima del trasferimento)
- Dataset aggregati per analisi statistica
- Report e metriche (senza identificativi)

**Obblighi del Responsabile:**
- Trattare dati solo per finalità specificate nell'accordo
- Implementare misure di sicurezza adeguate (Art. 32 GDPR)
- Non utilizzare dati per finalità diverse dalla ricerca
- Garantire che incaricati rispettino obblighi di riservatezza
- Notificare Titolare in caso di data breach
- Assistere Titolare nell'esercizio diritti interessati

Durata: La presente nomina ha durata pari a 18 (diciotto) mesi decorrenti dalla data di avvio ufficiale della Fase 2 di validazione clinica, o fino a revoca da parte del Titolare con preavviso di 30 giorni.

Firma Titolare: _________________________ Data: ____  
Firma Responsabile (Prof. Ferdinando Paternostro): _________________________ Data: ____  
Firma Responsabile (Dr. Jacopo Junio Valerio Branca): _________________________ Data: ____

---

**FIFS - Dr. Riccardo Torquati, Dr. Andrea Bonetto**

**Documento di Nomina:**
- **Titolare:** Associazione The Anatomical Network, in persona del suo Presidente e Responsabile Scientifico Dr. Daniele Della Posta
- **Responsabile Nominato:** Federazione Italiana Fisioterapisti dello Sport (FIFS)
- **Referenti:** Dr. Riccardo Torquati (Presidente FIFS), Dr. Andrea Bonetto

**Oggetto della Nomina:**
La Federazione Italiana Fisioterapisti dello Sport (FIFS) è nominata Responsabile del Trattamento ai sensi dell'Art. 28 GDPR per le seguenti attività nell'ambito del progetto di ricerca:

1. Reclutamento di fisioterapisti per validazione clinica (Fase 2)
2. Coordinamento validazione sul campo in ambito sportivo-riabilitativo
3. Raccolta valutazioni cliniche per confronto cieco con valutazioni AI
4. Validazione accuratezza codici ICD-11 (O2 - panel esperti FIFS)
5. Coordinamento partecipazione fisioterapisti allo studio osservazionale pilota

**Dati Trattati:**
- Dati anonimizzati (già de-identificati prima del trasferimento)
- Valutazioni SOAP anonimizzate per confronto
- Feedback validazione clinica (senza identificativi)
- Metriche O2 (concordanza codici ICD-11)

**Obblighi del Responsabile:**
- Trattare dati solo per finalità specificate nell'accordo
- Implementare misure di sicurezza adeguate (Art. 32 GDPR)
- Non utilizzare dati per finalità diverse dalla ricerca
- Garantire che fisioterapisti autorizzati rispettino obblighi di riservatezza
- Notificare Titolare in caso di data breach
- Assistere Titolare nell'esercizio diritti interessati
- Limitare accesso dati solo a fisioterapisti autorizzati per validazione

Durata: La presente nomina ha durata pari a 18 (diciotto) mesi decorrenti dalla data di avvio ufficiale della Fase 2 di validazione clinica, o fino a revoca da parte del Titolare con preavviso di 30 giorni.

Firma Titolare: _________________________ Data: ____  
Firma Responsabile (Dr. Riccardo Torquati / Dr. Andrea Bonetto): _________________________ Data: ____

#### 1.5.3 Misure di Sicurezza per Trasferimenti tra Partner

**Principi Applicati:**
1. **Anonimizzazione Pre-Trasferimento:**
   - Tutti i dati trasferiti ai partner sono già anonimizzati sulla VPS OVH
   - Nessun dato identificativo viene mai trasferito
   - Verifica anonimizzazione prima di ogni trasferimento

2. **Accordi Formali:**
   - Accordi di cooperazione con clausole GDPR specifiche
   - Nomina formale Responsabili (Art. 28 GDPR)
   - Obblighi di riservatezza per incaricati

3. **Limitazione Accesso:**
   - Accesso dati limitato solo a personale autorizzato
   - Log accessi per audit trail
   - Separazione ruoli e responsabilità

4. **Monitoraggio e Audit:**
   - Review periodiche conformità accordi
   - Audit trasferimenti dati
   - Report al Comitato Etico

#### 1.5.4 Responsabilità Condivisa e Coordinamento

**Coordinamento Generale:**
- **Responsabile Scientifico (Dr. Daniele Della Posta):** Coordinamento generale progetto
- **Prof. Ferdinando Paternostro:** Coordinamento supervisione metodologica e analisi statistica
- **Dr. Riccardo Torquati, Dr. Andrea Bonetto:** Coordinamento reclutamento e validazione clinica

**Comunicazione e Report:**
- Report periodici al Comitato Etico sullo stato della ricerca
- Coordinamento tra partner per conformità protocollo
- Gestione condivisa eventi avversi o incidenti

**Conformità Protocollo:**
- Tutti i partner si impegnano a rispettare rigorosamente il protocollo di studio approvato
- Notifica modifiche al Comitato Etico
- Coordinamento per pubblicazione risultati (dati anonimizzati)

---

## 2. ETICA DELLA RICERCA E APPROVAZIONE COMITATO ETICO

### 2.1 Approvazione Comitato Etico

**Comitato Etico:**
- **Nome Comitato:** [Comitato Etico dell'Ateneo coinvolto o comitato etico indipendente - da specificare]
- **Numero Protocollo:** _________________________
- **Data Approvazione:** _________________________
- **Scadenza Approvazione:** _________________________
- **Nota:** L'approvazione del protocollo di ricerca è richiesta per l'utilizzo di dati reali nello studio di validazione (Fase 2)

**Documenti Approvati:**
- Protocollo di Studio
- Informativa Partecipanti
- Modulo Consenso Informato
- DPIA (Data Protection Impact Assessment)

**Obblighi:**
- Rispetto rigoroso del protocollo approvato
- Notifica modifiche al Comitato Etico
- Report periodici sullo stato della ricerca
- Notifica eventi avversi o incidenti

### 2.2 Protocollo di Studio

**Titolo Progetto:** "Sviluppo e validazione di un sistema di intelligenza artificiale per l'analisi standardizzata della valutazione medico / fisioterapica basata sul metodo SOAP e sulla codifica ICD-11, con anonimizzazione local-first dei dati sensibili"

**Titolo Breve:** "aNETomy Clinic AI – Piattaforma di supporto decisionale per la valutazione del paziente nella sfera riabilitativa"

**Obiettivi della Ricerca (misurabili):**

1. **O1 – Validazione dell'algoritmo di anonimizzazione "local-first"**
   - Metrica: Tasso di re-identificazione ≤ 0,1% su dataset di test sintetici
   - Partner: Associazione & Team di Sviluppo

2. **O2 – Accuratezza delle raccomandazioni ICD-11**
   - Metrica: Concordanza ≥ 85% con panel di esperti FIFS su 200 casi simulati
   - Partner: FIFS & Collaboratori Scientifici (analisi statistica)

3. **O3 – Usabilità e utilità percepita (UX Clinico)**
   - Metrica: System Usability Scale (SUS) ≥ 68/100 da parte di ≥ 30 fisioterapisti tester
   - Partner: Collaboratori Scientifici (raccolta e analisi dati)

4. **O4 – Affidabilità del "complexity score"**
   - Metrica: Correlazione ≥ 0,75 con tempi di trattamento effettivi in studio osservazionale pilota
   - Partner: Collaboratori Scientifici & FIFS

5. **O5 – Creazione di un dataset di casi clinici anonimizzati**
   - Metrica: Raccolta di ≥ 500 valutazioni SOAP anonimizzate, con consenso informato, per future ricerche
   - Partner: Associazione & FIFS

**Metodologia e Fasi del Progetto:**

- **Fase 1 – Co-sviluppo e Testing Usabilità (3 mesi):**
  - Accesso alla piattaforma beta da parte di un gruppo selezionato di soci/fisioterapisti (co-sviluppatori)
  - Raccolta di feedback qualitativi su usabilità e flusso di lavoro
  - Testing preliminare dell'anonimizzazione

- **Fase 2 – Studio di Validazione Clinica Controllata (6 mesi):**
  - Studio osservazionale pilota coordinato dai Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca) con fisioterapisti FIFS
  - Confronto cieco tra le valutazioni AI e quelle di clinici esperti
  - Raccolta sistematica dei dati per le metriche O2, O3, O4

- **Fase 3 – Analisi Dati, Disseminazione e Pubblicazione (9 mesi):**
  - Elaborazione statistica delle metriche sotto la supervisione dei Collaboratori Scientifici (Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca)
  - Redazione di almeno un articolo scientifico congiunto (Associazione, Collaboratori Scientifici, FIFS) da sottomettere a rivista peer-reviewed
  - Presentazione dei risultati a un convegno nazionale del settore

**Criteri di Inclusione/Esclusione:**
- [Da specificare nel protocollo approvato dal Comitato Etico]

**Durata Progetto:**
- **Durata Complessiva:** 18 mesi (3 mesi co-sviluppo + 6 mesi validazione + 9 mesi analisi e pubblicazione)
- **Inizio:** _________________________
- **Fine Prevista:** _________________________

### 2.3 Consenso Informato per Partecipanti alla Ricerca

**Natura del Consenso:**
Il consenso informato per la partecipazione alla ricerca è **diverso** dal consenso per il trattamento dati sanitari in ambito clinico. Il partecipante deve:
1. Comprendere gli obiettivi della ricerca
2. Essere informato sui rischi e benefici
3. Essere consapevole del diritto di ritirarsi in qualsiasi momento
4. Firmare il modulo di consenso informato specifico per la ricerca

**Modulo Consenso Informato:**
- Deve essere conforme al protocollo approvato dal Comitato Etico
- Deve includere informativa completa ai sensi dell'Art. 13 GDPR
- Deve specificare la finalità di ricerca scientifica
- Deve indicare la base giuridica (Art. 9(2)(j) o Art. 9(2)(a) GDPR)

**Registrazione Consenso:**
- Consenso registrato nel sistema con: partecipante_id, data_consenso, versione_protocollo
- Modulo firmato conservato separatamente
- Verifica consenso prima di ogni elaborazione dati

**Revoca Consenso:**
- Il partecipante può revocare il consenso in qualsiasi momento
- I dati già raccolti possono essere conservati se anonimizzati e necessari per la ricerca
- Cessazione elaborazione su nuovi dati dopo revoca

### 2.4 Governance della Ricerca

**Comitato Scientifico:**
- [Composizione e ruoli]

**Monitoraggio:**
- Review periodiche dei dati raccolti
- Verifica conformità al protocollo
- Valutazione eventi avversi
- Report al Comitato Etico

**Pubblicazione Risultati:**
- I risultati della ricerca saranno pubblicati in forma anonimizzata
- Nessun dato identificativo sarà incluso nelle pubblicazioni
- Rispetto delle linee guida per la pubblicazione di ricerca scientifica

---

## 3. DEFINIZIONI DI LEGGE

### 3.1 Riferimenti Normativi

Il presente Manuale Privacy per Progetto di Ricerca si basa sui seguenti riferimenti normativi:

- **Regolamento (UE) 2016/679** (GDPR) - Regolamento Generale sulla Protezione dei Dati
- **D.Lgs. 196/2003** (Codice Privacy) - come modificato dal D.Lgs. 101/2018
- **Linee Guida Garante Privacy** su:
  - Trattamento dati sanitari per ricerca scientifica
  - Cloud computing e ricerca
  - Intelligenza Artificiale e dati sanitari in ricerca
  - Ricerca scientifica e protezione dati
- **Normativa sulla Ricerca Scientifica:**
  - Codice Deontologico per la Ricerca
  - Linee Guida per Comitati Etici
  - Norme per la conduzione di studi clinici
- **AI Act (Reg. UE 2024/...) - Esenzione Ricerca Scientifica (Art. 2(5))**

### 3.2 Definizioni Chiave (Art. 4 GDPR)

**Dato Personale:** Qualsiasi informazione riguardante una persona fisica identificata o identificabile.

**Dato Sanitario:** Dato personale relativo alla salute fisica o mentale di una persona, inclusi i dati relativi ai servizi sanitari.

**Trattamento:** Qualsiasi operazione o insieme di operazioni, compiute con o senza l'ausilio di processi automatizzati, applicate a dati personali.

**Titolare del Trattamento:** La persona fisica o giuridica che determina le finalità e i mezzi del trattamento.

**Responsabile del Trattamento:** La persona fisica o giuridica che tratta dati personali per conto del Titolare.

**Interessato:** La persona fisica cui si riferiscono i dati personali (in questo caso, il partecipante alla ricerca).

**Consenso:** Manifestazione di volontà, libera, specifica, informata e inequivocabile dell'interessato. Nel contesto della ricerca scientifica, il consenso è specifico per la partecipazione alla ricerca e per il trattamento dati a fini di ricerca.

**Partecipante alla Ricerca:** Persona che partecipa volontariamente al progetto di ricerca scientifica, dopo aver fornito consenso informato.

**Anonimizzazione:** Processo mediante il quale i dati personali vengono irreversibilmente trasformati in modo che l'interessato non sia più identificabile.

**Pseudonimizzazione:** Trattamento dei dati personali in modo che non possano più essere attribuiti a un interessato specifico senza l'utilizzo di informazioni aggiuntive.

---

## 4. BASI GIURIDICHE DEL TRATTAMENTO

### 4.1 Base Giuridica Principale (Art. 6 GDPR)

**Art. 6(1)(e) GDPR - Interesse Pubblico:**
Il trattamento dei dati personali è necessario per l'esecuzione di un compito di interesse pubblico o connesso all'esercizio di pubblici poteri (ricerca scientifica).

**Art. 6(1)(f) GDPR - Interesse Legittimo:**
Il trattamento è necessario per il perseguimento di un interesse legittimo del titolare (ricerca scientifica), purché non prevalgano gli interessi o i diritti e le libertà fondamentali dell'interessato.

### 4.2 Base Giuridica per Dati Sanitari (Art. 9 GDPR) - RICERCA SCIENTIFICA

**Art. 9(2)(j) GDPR - Interessi Pubblici nel Settore della Sanità Pubblica:**
Il trattamento dei dati sanitari è necessario per **finalità di ricerca scientifica** nel settore della sanità pubblica, nel rispetto delle condizioni e delle garanzie previste dalla legge.

**Art. 9(2)(a) GDPR - Consenso Esplicito per Ricerca:**
Il trattamento dei dati sanitari mediante Intelligenza Artificiale per finalità di ricerca scientifica richiede il **consenso esplicito** del partecipante, previa informativa completa ai sensi dell'Art. 13 GDPR e conformemente al protocollo di studio, ove effettivamente approvato dal Comitato Etico.

**Nota Importante:**
Per progetti di ricerca scientifica, l'Art. 9(2)(j) GDPR è la base giuridica primaria, purché:
- La ricerca sia condotta nel rispetto del protocollo approvato dal Comitato Etico
- Siano implementate misure di protezione adeguate (anonimizzazione, pseudonimizzazione)
- I dati siano trattati solo per le finalità di ricerca specificate
- Sia garantito il diritto di ritiro del consenso

### 4.3 Trattamento mediante Cloud e AI in Ricerca Scientifica

**Interpretazione Normativa Aggiornata:**
- Il trattamento mediante servizi cloud per ricerca scientifica è consentito purché il Responsabile garantisca misure di sicurezza adeguate
- L'uso di AI su dati sanitari per ricerca richiede DPIA (Data Protection Impact Assessment) ai sensi dell'Art. 35 GDPR
- L'anonimizzazione local-first prima dell'invio a servizi AI esterni è considerata best practice dal Garante e **essenziale per la ricerca scientifica**
- **Esenzione AI Act:** Il progetto è esente dall'AI Act ai sensi dell'Art. 2(5) in quanto ricerca scientifica pura

---

## 5. DIRITTI DEGLI INTERESSATI

### 5.1 Diritto di Accesso (Art. 15 GDPR)

Il partecipante alla ricerca ha diritto di ottenere conferma dell'esistenza o meno di dati personali che lo riguardano e di accedere a tali dati.

**Modalità di Esercizio:**
- Richiesta scritta al Titolare (email o raccomandata)
- Risposta entro 30 giorni (prorogabile a 60 giorni in casi complessi)
- Fornitura gratuita delle informazioni (salvo richieste manifestamente infondate o eccessive)

### 5.2 Diritto di Rettifica (Art. 16 GDPR)

Il partecipante alla ricerca ha diritto di ottenere la rettifica dei dati personali inesatti che lo riguardano.

**Modalità di Esercizio:**
- Richiesta scritta al Titolare
- Correzione immediata o entro 30 giorni
- Comunicazione della rettifica a terzi se i dati sono stati comunicati

### 5.3 Diritto alla Cancellazione - "Diritto all'Oblio" (Art. 17 GDPR)

Il partecipante alla ricerca ha diritto di ottenere la cancellazione dei dati personali che lo riguardano.

**Limitazioni Specifiche per Ricerca Scientifica:**
- **Dati già anonimizzati:** Se i dati sono già stati anonimizzati e sono necessari per la ricerca, possono essere conservati
- **Dati necessari per ricerca:** I dati possono essere conservati se necessari per il completamento della ricerca scientifica, purché anonimizzati
- **Obblighi di conservazione:** Dati identificativi conservati per durata progetto + periodo necessario per pubblicazione risultati
- **Esercizio diritto di difesa in giudizio**
- **Interessi legittimi del Titolare** (completamento ricerca scientifica)

### 5.4 Diritto di Limitazione del Trattamento (Art. 18 GDPR)

Il partecipante alla ricerca ha diritto di ottenere la limitazione del trattamento quando:
- Contesta l'esattezza dei dati
- Il trattamento è illecito
- I dati non sono più necessari ma servono per l'esercizio di un diritto o per la ricerca

### 5.5 Diritto alla Portabilità dei Dati (Art. 20 GDPR)

Il partecipante alla ricerca ha diritto di ricevere i dati personali in un formato strutturato, di uso comune e leggibile da dispositivo automatico.

**Nota per Ricerca:**
Il diritto alla portabilità si applica ai dati forniti direttamente dal partecipante. I dati derivati dall'elaborazione AI possono essere inclusi se tecnicamente fattibile.

**Formato di Esportazione:**
- JSON strutturato
- CSV per dati tabellari
- PDF per documentazione clinica

### 5.6 Diritto di Opposizione (Art. 21 GDPR)

Il partecipante alla ricerca ha diritto di opporsi al trattamento dei dati personali che lo riguardano.

**Limitazioni Specifiche per Ricerca:**
- **Non applicabile** se il trattamento è necessario per finalità di ricerca scientifica (Art. 21(6) GDPR)
- Il partecipante può comunque **ritirarsi dalla ricerca** in qualsiasi momento (diritto di revoca consenso)
- Applicabile per finalità di profilazione o marketing (non rilevante per questo progetto)

### 5.7 Diritto di Revoca del Consenso e Ritiro dalla Ricerca

Il partecipante alla ricerca può **revocare il consenso** e **ritirarsi dalla ricerca** in qualsiasi momento, senza pregiudicare la liceità del trattamento basato sul consenso prestato prima della revoca.

**Effetti della Revoca/Ritiro:**
- **Cessazione immediata** della raccolta di nuovi dati
- **Cessazione elaborazione AI** su nuovi dati del partecipante
- **Conservazione dati già raccolti:**
  - Se i dati sono già anonimizzati e necessari per la ricerca, possono essere conservati
  - I dati identificativi possono essere conservati solo se necessari per il completamento della ricerca e per un periodo limitato
  - I dati devono essere anonimizzati il prima possibile dopo il ritiro
- **Rimozione dati identificativi** dal database attivo (conservazione solo in forma anonimizzata se necessaria)

**Procedura Ritiro:**
- Il partecipante può ritirarsi contattando il Responsabile Scientifico
- Registrazione ritiro nel sistema con data e motivo (se fornito)
- Anonimizzazione immediata dei dati se possibile

---

## 6. CATEGORIE DI DATI TRATTATI

### 5.1 Dati Anagrafici

- Nome e cognome
- Data e luogo di nascita
- Codice fiscale
- Indirizzo di residenza
- Telefono
- Email

### 5.2 Dati Sanitari e Clinici

- Anamnesi (patologica, fisiologica, farmacologica)
- Esame obiettivo
- Diagnosi
- Prescrizioni terapeutiche
- Esiti di esami strumentali
- Follow-up e monitoraggio evolutivo

### 5.3 Dati Antropometrici

- Età (in forma aggregata/range)
- Peso
- Altezza
- Indici derivati (es. BMI da peso/altezza)

### 5.3.1 Segnali strumentali, posturali e fisiologici (Art. 9; cfr. dati «biometrici»)

Il perimetro dello studio **non** include **dati genetici** (nessuna analisi di sequenze genetiche o marcatori genomici). Possono invece essere trattati **dati sanitari** e, a seconda delle modalità di acquisizione, dati rientranti nella nozione di **dati biometrici** ai sensi dell’Art. 4(14) GDPR (es. **segnali da strumenti posturali**, **miotonometria**, **analisi della marcia / gait**, **variabilità cardiaca / HRV**, altre serie temporali da sensori), ove tali trattamenti siano **necessari e proporzionati** al protocollo e coperti da **consenso esplicito** e/o altra base di legge applicabile. Tali categorie vanno **esplicitate nel DPIA** e nel registro (Art. 30), con misure di **minimizzazione** e sicurezza coerenti con l’Art. 89 ove si tratti di ricerca.

### 5.4 Dati Medico/Struttura

**Finalità del Trattamento:**
I dati del professionista sanitario e della struttura vengono trattati per:
- Fatturazione e gestione contratto SaaS
- Personalizzazione documenti clinici (logo, intestazioni, footer)
- Identificazione e autenticazione utente
- Gestione account e permessi

**Categorie di Dati:**
- **Dati Anagrafici Professionista:**
  - Nome e cognome
  - Partita IVA
  - Codice Fiscale
  - Indirizzo studio/clinica
  - Telefono
  - Email
  - PEC (se disponibile)

- **Dati Struttura:**
  - Nome/Ragione Sociale
  - Logo personalizzato (immagine)
  - Intestazione/Footer personalizzati per report PDF
  - Configurazioni personalizzate

- **Dati Fiscali:**
  - Partita IVA
  - Codice Fiscale
  - Dati per fatturazione

**Separazione e Isolamento:**
- **Segregazione Multi-Tenancy:** I dati di ogni professionista/struttura sono completamente isolati in database separati
- **Nessun Accesso Cross-Tenant:** I dati di un professionista non sono accessibili ad altri professionisti
- **Personalizzazione Isolata:** Logo e intestazioni sono associati solo al professionista proprietario
- **Sicurezza Asset:** I file (logo, configurazioni) sono crittografati e accessibili solo al proprietario

**Base Giuridica:**
- Art. 6(1)(b) GDPR - Esecuzione contratto SaaS
- Art. 6(1)(f) GDPR - Interesse legittimo (personalizzazione servizio)

**Conservazione:**
- Durata contratto SaaS + 10 anni (obblighi fiscali)
- Dati cancellati alla scadenza contratto (salvo obblighi di legge)

### 5.5 Dati di Utilizzo Sistema

- Log di accesso (timestamp, IP, user agent)
- Audit log chiamate API (senza contenuti)
- Preferenze utente (configurazioni app)

### 5.6 Dati Anonimizzati per AI

- Testo colloquio anonimizzato (PII rimosse)
- Riferimenti temporali relativi (es: "33 anni fa")
- Dati clinici de-identificati

---

## 7. FINALITÀ DEL TRATTAMENTO

### 7.0 Finalità concorrenti (ricerca e adempimenti di legge sul paziente «pagante»)

I partecipanti possono essere **informati del contesto di ricerca** e, al contempo, **pazienti dello studio professionale** con rapporto economico e obblighi di **fatturazione**, **tracciabilità delle prestazioni** e invio dati ai sistemi **Tessera Sanitaria (TS)** e **Fascicolo Sanitario Elettronico (FSE)** ove applicabile. Non si tratta di «finalità accessorie implicite», ma di **trattamenti distinti** imposti o resi necessari dalla normativa e dalla prassi amministrativo-contabile: devono risultare **chiaramente separati** nel **Registro dei trattamenti (Art. 30)** e nelle **informative / consensi** (Art. 13), senza confusione con il consenso etico al protocollo di ricerca (percorso **CE**, v. §1 e SOP-001).

### 7.1 Finalità Principali - RICERCA SCIENTIFICA

**Finalità centrale del progetto aNETomy Clinic AI:** ricerca scientifica (validazione controllata, obiettivi di studio). I dati raccolti nell’ambito della valutazione clinica possono essere **anche** trattati per le finalità di cui al §7.0, che devono essere **documentate separatamente**.

1. **Sviluppo e Validazione Sistema AI:**
   - Sviluppo algoritmo di analisi automatica valutazioni SOAP (Soggettivo, Oggettivo, Analisi, Piano)
   - Validazione accuratezza generazione codici diagnostici ICD-11 per disfunzioni somatiche
   - Validazione del "complexity score" basato su parametri clinici multipli
   - Testing sistema di supporto decisionale per valutazione riabilitativa

2. **Ricerca su Anonimizzazione Local-First:**
   - Validazione efficacia algoritmo anonimizzazione local-first (O1: tasso re-identificazione ≤ 0,1%)
   - Analisi qualità dati anonimizzati per ricerca
   - Validazione protezione privacy in contesto AI

3. **Ricerca su Usabilità e Validazione Clinica:**
   - Studio efficacia validazione umana obbligatoria (human-in-the-loop)
   - Valutazione usabilità percepita da parte di fisioterapisti (O3: SUS ≥ 68/100)
   - Analisi feedback e miglioramento continuo
   - Validazione accuratezza raccomandazioni ICD-11 (O2: concordanza ≥ 85%)

4. **Creazione Dataset e Pubblicazione:**
   - Creazione dataset anonimizzato di ≥ 500 valutazioni SOAP (O5)
   - Pubblicazione risultati in riviste scientifiche peer-reviewed (dati anonimizzati)
   - Presentazione a convegni nazionali del settore
   - Condivisione conoscenza scientifica

### 7.2 Finalità NON attribuite al protocollo di ricerca «aNETomy» in quanto tale

Il **disegno di studio** e la **validazione** del sistema **non** perseguono, **in quanto finalità del progetto di ricerca**, obiettivi di:
- ❌ Commercializzazione del software come dispositivo medico per l’assistenza clinica di routine
- ❌ Marketing o profilazione commerciale verso i partecipanti

**Nota:** la **prestazione professionale** sul paziente (inclusa valutazione clinica) e gli **adempimenti di legge** (fatturazione, conservazione documentale, **TS**, **FSE**) sono finalità **legittime e distinte** del titolare dello studio / professionista, v. **§7.0** e **§18.9** (registro Art. 30). Non vanno confuse con la sola finalità «ricerca» del protocollo software, ma **non possono essere omesse** dal registro né dalle informative ove operativi.

---

## 8. CONSERVAZIONE DEI DATI

### 8.1 Durata Conservazione - RICERCA SCIENTIFICA

**Dati Identificativi:**
- **Durata Progetto:** Conservati per tutta la durata del progetto di ricerca
- **Post-Progetto:** Dati identificativi anonimizzati il prima possibile dopo la fine del progetto
- **Pubblicazione:** Dati identificativi rimossi prima della pubblicazione dei risultati
- **Conservazione Massima:** Durata progetto + fino a 5 anni per eventuali analisi post-hoc **solo se** necessarie, **motivate per iscritto** e coerenti con il protocollo e con eventuali **vincoli del Comitato Etico** competente (in fase di individuazione, v. intestazione documento)

**Dati Anonimizzati:**
- **Conservazione a Lungo Termine:** I dati anonimizzati possono essere conservati indefinitamente per finalità di ricerca scientifica futura, purché:
  - Siano completamente anonimizzati (irreversibilmente)
  - Non sia possibile la re-identificazione
  - Sia garantita la conformità GDPR per dati anonimizzati

**Dati per Elaborazione AI:**
- Conservati solo per il tempo necessario all'elaborazione
- Conservazione lato Google da verificare e documentare rispetto al prodotto, piano e contratto effettivamente utilizzati; non assumere una durata uniforme.

**Audit Log:**
- Conservazione 3 anni per finalità di sicurezza e conformità

**Tabella Data Retention (riferimento per ispettori e audit):**

| Categoria dati | Periodo di conservazione | Base / motivazione |
|-----------------|--------------------------|--------------------|
| Dati clinici identificabili nel **DB di produzione** (studio / ricerca) | Durata dello studio indicata nel protocollo (es. **18–24 mesi** come ordine di grandezza per la Fase 2); in ogni caso entro il tetto **durata progetto + fino a 5 anni** solo se **documentato** (analisi post-hoc, vincoli CE, pubblicazione) | Ricerca; limitazione conservazione Art. 5(1)(e) |
| **Backup VPS** «clinico» (copie snapshot su disco server) | **Rotazione ~30 giorni** (job automatici su copie di backup) | Misure tecniche di disaster recovery; **non** equivale alla cancellazione del database di produzione |
| Dati anagrafici / documenti **fatturazione** / ricevute TS–FSE | **10 anni** (ordine di grandezza tipico obblighi contabili; confermare con consulente fiscale) | Obbligo di legge |
| Log accessi applicativi / sistema | **6–12 mesi** (configurazione server) | Sicurezza, troubleshooting |
| **Audit log API** (senza contenuto clinico) | **3 anni** (come da §8.1 sopra) | Accountability, conformità |

### 8.1.1 Coerenza tra livelli (DB attivo vs backup vs log)

Per evitare ambiguità in audit: (1) la **conservazione nel database applicativo** segue la **durata dello studio** e le decisioni documentate di anonimizzazione / chiusura; (2) la **retention breve** (es. 30 giorni) si applica alle **copie di backup automatizzate** sul VPS, non al principale archivio clinico finché il protocollo richiede disponibilità dei dati; (3) i **termini fiscali** (10 anni) valgono per le **categorie documentali** e anagrafiche fiscali, non per ogni campo clinico grezzo; (4) eventuali **disallineamenti** tra cron e manuale vanno **annotati nel registro** o corretti nella configurazione. La colonna «Base / motivazione» del registro Art. 30 deve essere **aggiornata** a ogni modifica sostanziale di retention.

### 8.2 Criteri di Cancellazione

I dati vengono cancellati:
- **Fine Progetto:** Dati identificativi anonimizzati dopo la fine del progetto
- **Ritiro Partecipante:** Dati identificativi rimossi immediatamente, conservazione solo anonimizzata se necessaria per ricerca
- **Pubblicazione:** Dati identificativi rimossi prima della pubblicazione
- **Scadenza Periodo Conservazione:** Cancellazione dati identificativi alla scadenza del periodo di conservazione
- **Richiesta Partecipante:** Cancellazione su richiesta (salvo dati già anonimizzati necessari per ricerca)

### 8.3 Anonimizzazione Post-Ricerca

**Procedura:**
- Al termine del progetto, tutti i dati identificativi devono essere anonimizzati
- Verifica che l'anonimizzazione sia irreversibile
- Conservazione solo dati anonimizzati per eventuali analisi future
- Documentazione processo di anonimizzazione

---

# PARTE II - ALLEGATO TECNICO SaaS & VPS

## 8. ARCHITETTURA DEL SISTEMA (Aggiornato V. 1.3)

Il sistema aNETomy Clinic AI è progettato secondo i principi di **Privacy by Design** e **Privacy by Default**, utilizzando un'architettura a "Responsabilità Condivisa" che separa nettamente l'identità del partecipante alla ricerca dall'elaborazione dell'Intelligenza Artificiale.

### 8.1 Il Ciclo di Vita del Dato (Local-First De-identification)

**1. Input Locale:**
- Il Medico inserisce i dati clinici nella dashboard ospitata sulla VPS OVH situata a Roubaix, Francia (Unione Europea).

**2. Anonimizzazione Pre-Invio (Gateway di Sicurezza):**
- Prima che qualsiasi dato lasci la VPS, un algoritmo proprietario esegue lo "scrubbing" semantico.
- I dati identificativi (PII) vengono rimossi o sostituiti con identificativi anonimi.
- **Il testo originale con dati sensibili non lascia mai la VPS di controllo.**

**3. Elaborazione IA Esterna (BYOK):**
- Il sistema invia esclusivamente il testo de-identificato al modello Gemini tramite la **API Key personale del Medico**.

**4. Riconciliazione:**
- L'output dell'IA torna alla VPS, dove viene ricollegato al record del partecipante alla ricerca per la sola visualizzazione del ricercatore autorizzato.

### 8.2 Componenti Tecnici

**Backend:**
- Python 3.10+
- Framework: Streamlit
- Database: SQLite con backup automatici
- Crittografia: AES-256 per dati sensibili
- **Algoritmo Anonimizzazione:** PrivacyAnonymizer (proprietario, local-first)

**Frontend:**
- Interfaccia web responsive
- Autenticazione multi-fattore
- Dashboard real-time

**Integrazioni:**
- Google Gemini API (per analisi AI) - **BYOK (Bring Your Own Key)**
- WHO API (per verifica codici ICD-11)

### 8.3 Architettura Accessi e Ruoli

- **Database unico:** Un solo database con isolamento logico basato su ruoli e assegnazioni
- **Ruoli applicativi:** Admin, Supervisore (con sottoruoli), Operatore; i permessi sono applicati a livello applicativo (vedi Sezione 10 e documento «GERARCHIA_UTENTI_E_PERMESSI»)
- **Assegnazione pazienti:** Ogni paziente ha un terapista referente (`terapista_referente_id`); accessi aggiuntivi tramite tabella `pazienti_operatori_autorizzati`
- **Nessun accesso non autorizzato:** Le query su pazienti/colloqui/analisi filtrano sempre per utente e ruolo

### 8.4 App Anagrafica collegata

È presente un’**applicazione anagrafica collegata** (App Anagrafica) che gestisce i **dati identificativi** dei partecipanti (nome, cognome, codice fiscale, indirizzo, telefono, email, consensi, fatturazione, referti) in modo **separato** dall’app principale (App Clinica), per rispettare il principio di minimizzazione e la separazione tra dati clinici anonimizzati e dati anagrafici. L’App Anagrafica supporta anche la **gestione amministrativa e documentale** (contatti, corrispondenza, documenti di incasso, fatturazione elettronica, referti, consensi, **coda Sistema TS**, **coda Sistema FSE**, archiviazione **ricevute di invio**), nel rispetto delle basi giuridiche applicabili e delle indicazioni del professionista / commercialista (vedi sotto § 8.4.1).

**Collegamento tra le due app:**
- **Chiave di collegamento:** il **codice paziente** (`P-XXXXXX`) è l’unico identificatore condiviso.
- **App Clinica (AIClinic):** database `anetomy_database.db` — dati clinici, colloqui, analisi SOAP; identificatore paziente = codice `P-XXXXXX`; nessun dato identificativo (PII) nei contenuti inviati all’AI.
- **App Anagrafica:** database separato `anetomy_anagrafica.db` (o equivalente) — tabella `pazienti_anagrafica` con `codice_paziente`, nome, cognome, CF, contatti, consensi, dati fatturazione/referti.

**Coerenza con i ruoli e gli accessi:**
- L’accesso ai dati nell’App Anagrafica è allineato alla **stessa logica di accesso** dell’App Clinica: un utente può vedere/modificare solo le anagrafiche dei pazienti per cui è **terapista referente** o **autorizzato** (tabella `pazienti_operatori_autorizzati`). Il bridge tra le due app utilizza il database principale per verificare `terapista_referente_id` e le autorizzazioni prima di esporre dati identificativi.
- I ruoli applicativi (Admin, Supervisore, Operatore) e la gerarchia descritta nel documento **«GERARCHIA_UTENTI_E_PERMESSI»** e nella Sezione 10 si applicano anche all’App Anagrafica, in modo che la gestione dei dati identificativi rispetti gli stessi criteri di necessità e minimizzazione.

**Documentazione tecnica:** architettura dettagliata, schema database anagrafica e flussi tra le due app sono descritti nel documento **«ARCHITETTURA_APP_ANAGRAFICA»** (vedi Sezione 27 – Documentazione Tecnica di Riferimento).

#### 8.4.1 Adempimenti amministrativi, fiscali e sistemi istituzionali (Sistema TS, FSE, ricevute)

Oltre ai dati identificativi e ai consensi, l’App Anagrafica consente al **professionista / titolare dello studio** di gestire strumenti connessi a **obblighi di legge o a finalità amministrativo-contabili** e di **continuità documentale**. Le presenti indicazioni hanno valore **descrittivo del funzionamento software**; la **qualificazione giuridica** del trattamento (base giuridica, categorie di dati, conservazione) resta **onere del Titolare / professionista** e va allineata al registro trattamenti e al parere del consulente fiscale/legale.

**Documenti di incasso e fatturazione (registro in App Anagrafica)**  
- Finalità tipiche: gestione del rapporto economico con il paziente, adempimenti contabili e fiscali, conservazione documentale.  
- Il sistema consente di generare **ricevute PDF**, **proforma**, **XML FatturaPA** e di registrare i file nel **registro documenti** associato al codice paziente.  
- **Opposizione al Sistema TS (730 precompilato):** se l’assistito esercita l’opposizione ai sensi della normativa di riferimento (es. **art. 3 D.M. 31 luglio 2015**), il professionista può **tracciare** l’evento nell’app (flag su coda TS, annotazione su ricevuta) e **non** trasmettere i dati al Sistema TS o trasmetterli secondo le modalità previste dalla normativa applicabile.  
- **Trattamento dati:** in linea generale rientrano tra gli adempimenti connessi all’attività professionale; per le **categorie particolari** eventualmente coinvolte (dati sanitari in contesto fiscale) la base giuridica va definita caso per caso (es. obblighi legali, esecuzione contratto, consenso ove richiesto).

**Sistema Tessera Sanitaria (spese sanitarie / tracciato per 730 precompilato)**  
- L’app predisporre una **coda di invio** e l’**export XML** secondo il tracciato ufficiale; l’invio effettivo avviene tramite **portale o strumenti** messi a disposizione dall’Amministrazione finanziaria.  
- Possono essere registrati **protocollo**, **note di esito** e **file di ricevuta** (PDF o immagine del portale) **caricati nell’applicazione** e conservati in percorsi dedicati sul sistema (`ts_ricevute`), per **tracciabilità** dell’operazione e prova dell’invio.  
- **Minimizzazione:** trattare solo i dati necessari al tracciato; conservare le ricevute per il tempo utile agli adempimenti e alla difesa in sede contabile.

**Sistema FSE (Fascicolo Sanitario Elettronico / invio documenti al fascicolo)**  
- L’app gestisce una **coda documenti** (es. PDF e metadati predisposti dalla Clinica) per supportare l’**invio manuale** verso i **portali regionali** (es. flusso regionale Lazio o altro, secondo configurazione del professionista).  
- Dopo l’upload sul portale istituzionale, l’operatore può **allegare la ricevuta o lo screenshot** dell’esito (protocollo, conferma) **nell’app**, con archiviazione in percorsi dedicati (`fse_ricevute`), e aggiornare lo stato della riga in coda.  
- **Finalità:** supporto all’adempimento degli obblighi o alle buone pratiche di invio al FSE e **tracciabilità** interna; non sostituisce l’uso dei canali ufficiali regionali.

**Scheda paziente (vista operatore)**  
- Nella scheda del paziente possono essere mostrati, per i soli utenti autorizzati, **riepiloghi** coerenti con quanto sopra (documenti registrati, stato coda TS/FSE), per **correttezza operativa** e continuità assistenziale-amministrativa, senza modificare le regole di accesso già descritte (referente / autorizzato).

**Sicurezza e conservazione**  
- I file di ricevuta e i documenti generati risiedono **sullo stesso ambiente** dell’App Anagrafica (server/VPS o postazione dedicata), con **controllo degli accessi** tramite autenticazione e profilazione; i **backup** seguono le policy già definite per il database anagrafico (vedi Sez. 21 e documentazione backup).  
- È opportuno **non** conservare duplicati non necessari al di fuori dell’ambiente controllato; in caso di migrazione o export, applicare le stesse misure di **riservatezza** previste per gli altri dati identificativi.

### 8.5 Flusso completo di acquisizione e trattamento dati

Il presente paragrafo descrive in modo unitario il **flusso di acquisizione e trattamento dei dati** dall’ingresso in piattaforma fino alla conservazione e all’accesso, in conformità al principio di minimizzazione e alla tracciabilità richiesta dal GDPR.

#### 8.5.1 Fasi del flusso (sintesi)

| Fase | Descrizione | Dove | Note privacy |
|------|-------------|------|--------------|
| **1. Registrazione paziente** | Creazione anagrafica partecipante con codice anonimo `P-XXXXXX`; assegnazione terapista referente e, opzionalmente, operatori autorizzati. | App Clinica, DB `pazienti` | Dati identificativi non obbligatori in creazione; modello “anonimo/codice”. |
| **2. Inserimento colloquio** | Nella **pagina Nuovo Colloquio** (Clinica / Smart): testo della seduta **digitato**, **incollato**, oppure prodotto in tempo reale tramite **Dettatura facoltativa della nota clinica** (API di riconoscimento vocale del browser; in Chrome tipicamente servizio Google) nel campo colloquio grezzo; note operatore opzionali. Non è previsto un percorso Whisper in-app sul colloquio. | Input testo → anonimizzazione → DB `colloqui` | aNETomy tratta principalmente il **testo** risultante; **non** conserva un file audio di sessione come un registratore dedicato. **Il sistema anonimizza il testo prima di registrarlo nel DB**; in `colloqui.testo_colloquio` è salvata solo la versione già anonimizzata. Per l’eventuale elaborazione audio lato browser/terza parte → §22.4.3. |
| **3. Richiesta analisi AI (ETL cognitivo)** | L’utente avvia l’analisi; il sistema legge il testo da DB e lo invia al servizio esterno dopo eventuale ulteriore anonimizzazione. Il modello **non** sostituisce il giudizio clinico: opera come **motore di estrazione** (lettura linguaggio naturale → strutturazione, es. JSON / campi SOAP). | VPS → API Google Gemini (BYOK) | Solo testo anonimizzato inviato; nessun PII verso l’esterno. |
| **4. Strutturazione e regole locali** | La risposta del servizio esterno (strutture proposte) viene normalizzata e sottoposta a **validazioni e correzioni deterministiche** in applicativo (`SOAPValidator`, pipeline codici, euristiche score/red flag). | Codice applicativo (`features/`, `core/`) | Separazione tra output probabilistico del modello e **algoritmi statistici/deterministici** dedicati (es. score, classificazioni ausiliarie, moduli di simulazione su grafo anatomico). |
| **5. Cartella SOAP e codici** | SOAP/ICD e metadati collegati a `colloquio_id`/`paziente_id` in `analisi`. | DB `analisi` | Dopo ETL riuscito, persistenza **immediata** del record; nessuna API Key in chiaro salvata con la risposta. |
| **6. Accesso e visualizzazione** | Elenco pazienti, colloqui e analisi filtrati per ruolo (admin / supervisore / operatore) e per referente/autorizzato. | App Clinica | Filtro applicativo obbligatorio (`_get_pazienti_accessibili_ids`); nessun accesso cross-utente non autorizzato. |
| **7. Validazione umana (SOP-003)** | L’operatore/supervisore **revisiona e corregge** SOAP/ICD dalla **dashboard paziente**; completa la **validazione cartella** (checkbox e traccia `validato_da_user_id`, `data_validazione` su `analisi`) prima dell’uso definitivo nei flussi che richiedono convalida. | App Clinica (`ui/dashboard.py`), DB `analisi` | Human-in-the-loop **post**-persistenza; audit su record già salvato. |
| **8. Backup** | Backup manuali (dall’interfaccia) e/o periodici (script `scripts/backup_periodico.py` da cron); tutti i backup sono criptati (AES/Fernet) e registrati in `backup_log`. | Cartella `backups/`, tabella `backup_log` | Solo copie criptate; documentazione in Sez. 21 e `docs/BACKUP_CRON_VPS.md`. |
| **9. Dati identificativi e amministrativi (opzionale)** | Nome, cognome, CF, contatti, consensi, **documenti di incasso**, **coda Sistema TS / FSE**, **ricevute di invio** archiviate: gestiti nell’**App Anagrafica** collegata, collegamento tramite codice paziente `P-XXXXXX`. | App Anagrafica, DB separato + file di archivio (ricevute) | Separazione netta dati clinici (anonimizzati) / dati anagrafici e documentali; stesse regole di accesso (referente/autorizzato); vedi § 8.4.1. |

#### 8.5.2 Schema di sintesi del flusso operativo (dettagliato)

Il trattamento si articola su **due binari paralleli** che comunicano esclusivamente tramite un sistema di **Tokenizzazione/ID (Bridge)**:

**Binario Clinico (Analisi AI):**
- **Input:** Il ricercatore apre una scheda dell’**App Clinica** per il nuovo paziente e inserisce i **dati antropometrici** tramite digitazione o, ove disponibile in UI, dettatura facoltativa della nota clinica, ove il servizio Speech-to-Text UE sia stato attivato. Il sistema genera un **ID_Paziente** (es. P-999). Da lì clicca su un bottone per accedere all’**App Anagrafica** separata.
- **Rientro in App Clinica:** Una volta completata la registrazione anagrafica, il ricercatore torna nell’App Clinica e, nella **pagina Nuovo Colloquio**, inserisce il **testo** della seduta (digitazione, paste, o **Dettatura facoltativa della nota clinica** nel campo grezzo; facoltativamente le **note aggiuntive**); da lì salva il colloquio e, se abilitato, avvia l’**analisi con AI** (non esiste un modulo separato di compilazione SOAP manuale in inserimento colloquio).
- **Anonimizzazione:** Il modulo **local-first** rimuove i riferimenti diretti (PII) dal testo **prima del salvataggio sul DB** e **prima dell’invio all’analisi con AI**.
- **Analisi AI:** Google Gemini riceve solo il testo anonimizzato associato a P-999 (nessun nome, cognome o CF).
- **Storage:** Il Database Clinico contiene solo note cliniche e ID (nessun dato identificativo).

**Binario Anagrafico (Amministrativo):**
- **Input:** Il ricercatore accede all’**App Anagrafica** separata (tramite bottone dall’App Clinica) e completa l’acquisizione dei **dati anagrafici** per il riconoscimento e la fatturazione.
- **Associazione:** Inserisce i dati identificativi (Nome, Cognome, CF) collegandoli allo **stesso ID_Paziente** (es. P-999) generato nell’App Clinica.
- **Storage:** Il Database Anagrafico risiede in un file separato (`anetomy_anagrafica.db`) con crittografia dedicata.

**Perché questa architettura:**
- **Segregazione visiva:** L'AI (nel Binario Clinico) non ha modo di "vedere" il Database Anagrafico; i due ambienti sono fisicamente e logicamente separati.
- **Bridge come cerniera:** La comunicazione tra i due binari è mediata dal Bridge, che agisce come "dogana" per i **soli ID** (chiavi alfanumeriche di associazione); non vengono mai trasferiti Nome, Cognome o CF verso il modulo clinico/AI.
- **Ruolo del ricercatore:** Il ricercatore è l'unico punto di contatto tra i due binari (è lui che "sa" che P-999 corrisponde a un determinato interessato); il sistema è sollevato da responsabilità su incroci di dati non autorizzati.

#### 8.5.2a Diagramma di flusso (flusso corretto del lavoro: dati in ingresso → storage → AI → accesso)

```
[Utente autenticato]
        │
        ▼
[App Clinica: apre scheda nuovo paziente] → inserimento dati antropometrici (digitazione o dettatura facoltativa della nota clinica ove esposta in UI)
        │
        ▼
[Sistema genera ID_Paziente (es. P-XXXXXX)] → terapista_referente_id, eventuali operatori autorizzati
        │
        ▼
[Bottone: accesso all’App Anagrafica separata] ──────────────────────────────────────┐
        │                                                                             │
        │  [App Anagrafica: completamento dati anagrafici per riconoscimento e         │
        │   fatturazione, collegati a P-XXXXXX]                                       │
        │                          │                                                  │
        │                          ▼                                                  │
        │  [Registrazione completata → ritorno all’App Clinica] ───────────────────────┘
        │
        ▼
[App Clinica: inserimento testo colloquio nella pagina Nuovo Colloquio]
        │
        ▼
[Anonimizzazione local-first del testo] → PrivacyAnonymizer (PII rimosse) PRIMA del salvataggio in DB e PRIMA dell’invio all’AI
        │
        ▼
[Salvataggio in DB: colloqui.testo_colloquio (già anonimizzato)] → base per cartella SOAP
        │
        ▼
[Richiesta analisi AI] → lettura testo da DB (già anonimizzato)
        │
        ▼
[Invio a Google Gemini] → solo testo anonimizzato (BYOK); risposta ricevuta
        │
        ▼
[Salvataggio risposta in analisi] → analisi_soap, codici ICD, collegamento colloquio_id/paziente_id
        │
        ▼
[Visualizzazione / modifica / validazione] ← filtro per ruolo e referente/autorizzato
        │
        ▼
[Backup] → backup manuali e/o periodici (script cron); tutti criptati (AES), registrati in backup_log
```

#### 8.5.3 Punti di conformità nel flusso

- **Minimizzazione:** In App Clinica non sono obbligatori dati identificativi in fase di creazione paziente; il testo del colloquio è anonimizzato **prima** della scrittura in DB.
- **Limitazione delle finalità:** I dati sono utilizzati solo per finalità di ricerca (protocollo approvato) e per la gestione clinica/amministrativa descritta (App Anagrafica, backup).
- **Trasparenza e tracciabilità:** Ruoli e accessi sono documentati (GERARCHIA_UTENTI_E_PERMESSI); validazione umana e backup sono registrati (backup_log, validato_da_user_id, data_validazione).
- **Integrità e riservatezza:** Backup criptati; dati identificativi confinati in App Anagrafica con collegamento solo tramite codice paziente; nessun invio di PII a servizi esterni (Gemini).

Per il dettaglio su soggetti GDPR, ruoli applicativi e tabelle principali si rimanda al documento **«PRESENTAZIONE_FLUSSO_DATI_REVISIONE_TECNICA»** (Sezione 27).

---

## 9. SICUREZZA DEL SERVER VPS

### 9.1 Caratteristiche VPS - Ubicazione Confermata

**Proprietario:** Associazione The Anatomical Network  
**Fornitore:** OVH SAS  
**Ubicazione Primaria:** RBX - Roubaix, Francia (Unione Europea)  
**Data Center:** Campus OVH Roubaix (RBX)  

**Indirizzi di Rete:**
- **IPv4 Pubblico:** 51.210.4.195 (geolocalizzato a Gravelines, FR - routing OVH)
- **IPv6 Pubblico:** 2001:41d0:52:200::5e0 (Roubaix, FR)
- **Gateway IPv6:** 2001:41d0:52:200::1 (Roubaix, FR)

**Spiegazione Connettività:**
Il server utilizza connettività multi-homed OVH:
- **IPv4:** Esce da infrastruttura OVH Gravelines (GRA)
- **IPv6:** Esce da infrastruttura OVH Roubaix (RBX)
- **Entrambe le ubicazioni sono in Francia (UE)**

**Conferma Ubicazione UE:**
- **Città:** Roubaix, Francia 🇫🇷
- **Regione:** Hauts-de-France (UE)
- **Provider:** OVH SAS (AS16276) - Società francese
- **Fuso orario:** Europe/Paris

**Verifica Conformità GDPR:**
✅ Tutti i data center coinvolti sono in **Francia (UE)**  
✅ Provider è **OVH SAS**, società francese con sede nell'UE  
✅ Nessun trasferimento extra-UE nel flusso dati principale

**Tipo:** Virtual Private Server dedicato

**Specifiche Tecniche:**
- Sistema operativo: Linux (distribuzione aggiornata)
- Firewall: Configurato e attivo
- Monitoraggio: 24/7
- Backup: Automatici giornalieri

### 9.2 Misure di Sicurezza Fisica

Il server VPS è ospitato in data center OVH con:
- Controllo accessi fisico (badge, biometrico)
- Videosorveglianza 24/7
- Redundanza alimentazione (UPS, generatori)
- Controllo ambientale (temperatura, umidità)
- Protezione antincendio

### 9.3 Aggiornamenti e Manutenzione

- **Aggiornamenti Sistema:** Automatici per patch di sicurezza critiche
- **Manutenzione Programmata:** Notificata con 48h di preavviso
- **Monitoraggio:** Log di sistema e alert automatici

---

## 10. MULTI-TENANCY E ISOLAMENTO DEI DATI

Il sistema aNETomy Clinic AI è progettato per ospitare molteplici professionisti e strutture sanitarie all'interno della medesima infrastruttura (SaaS), garantendo al contempo la massima riservatezza tramite una separazione logica rigorosa.

### 10.1 Architettura di Separazione Logica

L'applicazione utilizza un **database unico** con isolamento dei dati basato su **ruoli applicativi** e **assegnazione pazienti**. L'accesso ai dati clinici (pazienti, colloqui, analisi SOAP) non è legato a un "tenant" per struttura, ma è determinato da:

- **Ruolo dell'utente** (Admin, Supervisore, Operatore) e, per i Supervisori, dal **sottoruolo** (es. Consulente Clinico);
- **Terapista referente**: ogni paziente è associato a un utente referente (`terapista_referente_id`);
- **Operatori autorizzati**: la tabella `pazienti_operatori_autorizzati` consente di concedere l'accesso a un paziente anche ad altri operatori oltre al referente.

Ogni lettura/scrittura sui pazienti e sui dati clinici passa attraverso il modello dati che applica i filtri in base a `user_id`, `user_role` e alle tabelle di assegnazione. Il riferimento completo ai permessi per ruolo è documentato nel documento **«GERARCHIA_UTENTI_E_PERMESSI»** (vedi Documentazione Tecnica di Riferimento).

### 10.2 Ruoli Applicativi e Accesso ai Dati (conformità gestione ruoli)

La piattaforma implementa tre **ruoli** principali, con regole di accesso coerenti con il principio di minimizzazione e di necessità del trattamento:

| Ruolo | Accesso pazienti e dati clinici | Note GDPR |
|-------|----------------------------------|-----------|
| **Admin** | Completo: tutti i pazienti e tutte le analisi | Incaricato con delega del Titolare per gestione tecnica e utenti; accesso necessario per manutenzione, backup e conformità. |
| **Supervisore** | In base al sottoruolo: **Consulente Clinico** vede tutti i pazienti; gli altri supervisori vedono solo i pazienti di cui sono referente/autorizzato o i pazienti degli operatori che hanno creato. | Incaricati per supervisione metodologica e validazione; accesso limitato al necessario per il ruolo. |
| **Operatore** | Solo i pazienti per cui è **terapista referente** o **autorizzato** (tabella `pazienti_operatori_autorizzati`). | Incaricati del trattamento in ambito clinico; isolamento per evitare accessi non necessari. |

**Terapista referente e operatori autorizzati:**  
- Il campo `pazienti.terapista_referente_id` identifica l'utente principale responsabile del rapporto con il paziente.  
- La tabella `pazienti_operatori_autorizzati` consente di assegnare ulteriori operatori a uno specifico paziente (es. collaboratori dello stesso studio).  
- Le query che restituiscono l'elenco pazienti applicano sempre il filtro derivante da ruolo, referente e autorizzazioni; non è possibile, a livello applicativo, elencare o aprire dati di pazienti non accessibili per quel ruolo/utente.

### 10.3 Garanzie di Isolamento

**Filtri obbligatori:** Ogni query di lettura o scrittura sui pazienti e sui dati clinici (colloqui, analisi) utilizza l'elenco degli ID pazienti accessibili per l'utente corrente (`_get_pazienti_accessibili_ids`). È tecnicamente impossibile per un Operatore visualizzare o modificare dati di pazienti di cui non è referente o autorizzato.

**Dati utente e struttura:** I dati anagrafici degli utenti (nome, cognome, email, struttura, logo) sono memorizzati nella tabella `utenti` e vengono utilizzati solo nel contesto della sessione autenticata e in base ai permessi di visualizzazione (es. un Operatore non vede l'elenco di altri utenti).

**Prevenzione accessi non autorizzati:** Il controllo di accesso viene effettuato a livello applicativo prima di ogni visualizzazione o modifica di paziente/analisi; le azioni sensibili (eliminazione dati, pulizia database, gestione utenti) sono riservate ad Admin o, dove previsto, al Supervisore secondo la gerarchia documentata.

### 10.4 Controlli di Accesso

- **Autenticazione obbligatoria** per ogni accesso
- **Timeout sessione** automatico dopo inattività
- **Log accessi** con timestamp e IP
- **Blocco account** dopo tentativi falliti

---

## 11. MISURE DI SICUREZZA INFORMATICA

### 11.1 Firewall e Network Security

**Firewall Configurato:**
- Blocco porte non necessarie
- Whitelist IP per accessi amministrativi (se configurato)
- Protezione DDoS
- Monitoraggio traffico sospetto

**HTTPS/TLS:**
- Tutte le comunicazioni utilizzano HTTPS
- TLS 1.2 o superiore
- Certificati SSL validi e aggiornati

### 11.2 Protezione da Attacchi

**Misure Implementate:**
- **SQL Injection:** Query parametrizzate, validazione input
- **XSS (Cross-Site Scripting):** Sanitizzazione output
- **CSRF:** Token di protezione
- **Brute Force:** Limitazione tentativi, CAPTCHA
- **Malware:** Scansione automatica, aggiornamenti antivirus

### 11.3 Monitoraggio e Alert

- **Log di Sistema:** Centralizzati e analizzati
- **Alert Automatici:** Per attività sospette
- **Dashboard Monitoraggio:** Real-time per amministratori
- **Incident Response:** Procedure documentate

---

## 12. CIFRATURA E PROTEZIONE DATI

### 12.1 Crittografia Dati in Transito

**HTTPS/TLS:**
- Tutte le comunicazioni client-server utilizzano HTTPS
- TLS 1.2 o superiore
- Certificati SSL/TLS validi

**Comunicazioni API:**
- Google Gemini API: HTTPS obbligatorio
- WHO API: HTTPS obbligatorio
- Validazione certificati

### 12.2 Crittografia Dati a Riposo

**Database:**
- Database SQLite con crittografia opzionale
- Backup crittografati (AES-256)
- Chiavi di crittografia gestite separatamente

**File System:**
- Permessi file system restrittivi
- Separazione logica dati
- Backup crittografati

### 12.3 Gestione Chiavi

- **Chiavi di Crittografia:** Gestite separatamente dai dati
- **Rotazione Chiavi:** Programmata e documentata
- **Accesso Chiavi:** Limitato ad amministratori autorizzati
- **Backup Chiavi:** In locazione sicura separata

---

# PARTE III - VALUTAZIONE D'IMPATTO AI (DPIA)

## 13. DPIA - DATA PROTECTION IMPACT ASSESSMENT PER PROGETTO DI RICERCA

### 13.1 Obbligo di DPIA (Art. 35 GDPR) - RICERCA SCIENTIFICA

**Base Giuridica:**
Il trattamento mediante Intelligenza Artificiale su dati sanitari per finalità di ricerca scientifica richiede una **Data Protection Impact Assessment (DPIA)** ai sensi dell'Art. 35 GDPR, poiché:
- Tratta dati sanitari (categoria particolare - Art. 9)
- Utilizza tecnologie innovative (AI)
- Trasferisce dati a servizi cloud esterni (Google Gemini)
- **Contesto di ricerca scientifica** richiede valutazione specifica dei rischi per i partecipanti

### 13.2 Scopo della DPIA per Ricerca Scientifica

La presente DPIA valuta:
- **Rischi** per i diritti e le libertà dei partecipanti alla ricerca
- **Rischi specifici** del contesto di ricerca scientifica
- **Misure di mitigazione** implementate per proteggere i partecipanti
- **Residui rischi** e accettabilità nel contesto della ricerca
- **Monitoraggio continuo** dell'efficacia delle misure durante la ricerca
- **Conformità** con il protocollo di studio, ove effettivamente approvato dal Comitato Etico

### 13.3 Metodologia per Ricerca Scientifica

**Standard di Riferimento:**
- ISO 27001 (Gestione Sicurezza Informazioni)
- ISO 27005 (Gestione Rischi)
- Linee Guida Garante Privacy su AI e dati sanitari in ricerca
- **Linee Guida per Ricerca Scientifica:**
  - Dichiarazione di Helsinki
  - Good Clinical Practice (GCP)
  - Linee Guida Comitati Etici per Ricerca

**Approccio Specifico per Ricerca:**
- Identificazione asset e processi nel contesto di ricerca
- Valutazione rischi (probabilità × impatto) per partecipanti alla ricerca
- Valutazione rischi per il progetto di ricerca stesso
- Implementazione controlli specifici per ricerca scientifica
- Monitoraggio continuo durante la ricerca
- Review periodiche con Comitato Etico

### 13.4 Perimetro «dati biometrici» e assenza di dati genetici (aggiornamento DPIA)

Nel DPIA dello studio e nelle revisioni periodiche vanno dichiarati in modo esplicito: (1) **assenza di trattamento di dati genetici** nel senso dell’Art. 4(13) GDPR; (2) eventuale trattamento di **dati biometrici** e/o **segnali fisiologici** derivanti da strumentazione (postura, miotonometria, analisi del passo, HRV, ecc.), con valutazione di **necessità**, **finalità**, **conservazione** e misure di sicurezza, in coerenza con il **§5.3.1** del presente manuale e con le **Linee guida EDPB** applicabili in materia di ricerca e salvaguardie (Art. 89 GDPR).

---

## 14. INFRASTRUTTURA CLOUD E RESPONSABILITÀ (Aggiornato V. 1.3)

Il sistema **non utilizza un'infrastruttura IA centralizzata**, ma opera come un "Bridge" tra il professionista e il proprio fornitore di calcolo.

### 14.1 Modello Bring Your Own Key (BYOK)

Ogni professionista sanitario (Titolare del Trattamento) utilizza la **propria chiave di accesso (API Key) di Google Cloud Vertex AI**. Questo garantisce:

**Segregazione dei Dati:**
- Ogni medico opera in un ambiente cloud isolato e di sua proprietà.
- Nessuna condivisione di infrastruttura cloud tra professionisti.

**Controllo della Data Residency:**
- Il Medico è responsabile di impostare la regione di elaborazione su **Europe (europe-west3)** seguendo la **Guida Tecnica fornita** (`GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md`).
- La configurazione deve essere effettuata manualmente su Google Cloud Console dal proprietario dell'account.

### 14.2 Modello BYOK: chi è il «controllore» verso Google e dove sta l’API Key

**BYOK (Bring Your Own Key):** ogni operatore abilitato utilizza una **chiave API / progetto Google Cloud di sua titolarità** (o della propria struttura) per invocare Gemini/Vertex nella regione UE configurata. In questo modello, **Google** tratta i dati come **Responsabile del trattamento** (o sub-responsabile a cascata) rispetto al **configuratore dell’account** (in genere il professionista / titolare dello studio), mentre **Associazione The Anatomical Network** fornisce il software che **instrada** verso l’endpoint solo testo già anonimizzato.

**Persistenza dell’API Key nel sistema aNETomy (chiarimento tecnico):**
- La chiave è memorizzata nel DB **nel profilo utente** (`utenti`, campo cifrato / codificato) per **consentire il riuso** nelle sessioni di lavoro (**requisito operativo del BYOK**), non «a zero persistenza» in senso assoluto.
- Ciò che il GDPR e il manuale intendono come **separazione** è: la chiave **non** è salvata né loggata **assieme al contenuto clinico** delle analisi (`analisi`, `colloqui`, ecc.) — tabelle e flussi distinti.
- **Richieste degli interessati (Art. 15–22)** sui dati eventualmente trattati da Google devono essere **instradate**: il titolare dello studio risponde sui dati in app; per estratti o log lato cloud serve **coordinamento** con il fornitore secondo la console Google e il contratto del titolare con Google (documentare nel registro chi fa cosa).

**Output clinico:**
- Le analisi generate (SOAP/ICD-11) sono salvate nel database in formato JSON.
- Protette da crittografia a riposo (AES-256).
- L'accesso a tali dati è loggato e limitato esclusivamente al medico titolare del profilo.

### 14.3 Configurazione Google Enterprise Privacy

**Responsabilità del Medico:**
- Il Medico (Titolare del Trattamento) è responsabile della configurazione del proprio account Google Cloud.
- Deve attivare manualmente:
  - **Enterprise Privacy Mode** (se disponibile per il tipo di account)
  - **Data Residency → Regione EU** (europe-west3 o europe-west4) - **OBBLIGATORIO**
  - **Data Opt-out** (per evitare uso dati per training)

**Supporto Tecnico:**
- L'Associazione fornisce la **Guida Tecnica Completa** (`GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md`) con istruzioni passo-passo.
- All'avvio del sistema, un modulo di controllo tecnico (Reminder Rafforzato) segnala la necessità di configurazione.
- **L'Associazione non può configurare l'account Google Cloud del Medico** (limitazione tecnica Google).

**No Data Logging (Policy Google):**
- La conservazione lato Google dipende dal prodotto e dal contratto effettivamente utilizzati e deve essere verificata periodicamente; non riportare durate fisse non documentate.
- I dati inviati sono già **de-identificati** grazie all'anonimizzazione local-first.
- Enterprise Privacy Mode aggiunge un ulteriore livello di protezione.

---

## 15. ALGORITMO DI ANONIMIZZAZIONE

### 15.1 PrivacyAnonymizer - Implementazione Tecnica

**Linguaggio:** Python 3.10+  
**Librerie:** Regex, Spacy (it_core_news_lg), datetime

### 15.2 Processo di Anonimizzazione

**Ordine di Esecuzione (Ottimizzato):**

1. **Email** → `[Email]`
   - Pattern: `[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}`

2. **Codice Fiscale** → `[CF]`
   - Pattern: `[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]`

3. **Indirizzi** → `[Indirizzo]`
   - Pattern: Via/Viale/Piazza + nome via + numero + città + CAP

4. **Telefoni** → `[Telefono]`
   - Pattern: Numeri italiani (+39 opzionale, 9-10 cifre)

5. **Date Esatte** → Riferimenti relativi precisi
   - DD/MM/YYYY o YYYY/MM/DD → "X anni fa", "X mesi fa", etc.
   - Calcolo preciso usando data colloquio dal database

6. **Anni Isolati** → Riferimenti relativi precisi
   - "nel 1993" → "33 anni fa" (se colloquio 2026)
   - Pattern: `(nel|nell'|del|dell'|anno|l'anno)\s+(\d{4})`

7. **Età Esplicita** → Range
   - "ha 45 anni" → "circa 40-50 anni"

8. **Riferimenti Aziendali** → `[Struttura]`
   - Pattern: Nome + (Studio|Clinica|Centro|Ospedale)

9. **Nomi Propri** → `[Partecipante]`
   - Spacy NLP per identificazione entità PERSON
   - Fallback: Pattern regex per nomi comuni italiani

### 15.3 Precisione Calcolo Date

**Data Riferimento:**
- Sistema recupera `data_colloquio` dal database
- Usa quella data per calcolo preciso differenze temporali
- Esempio: Colloquio 15/01/2026, testo "nel 1993" → "33 anni fa" (preciso, non "circa")

**Vantaggi:**
- Date sempre precise rispetto al colloquio effettivo
- Non dipende dalla data corrente del sistema
- Funziona anche per colloqui passati o futuri

### 15.4 Validazione Anonimizzazione

**Test di Penetrazione:**
- Script automatico per verifica anonimizzazione
- 8 test case per vari tipi di PII
- Verifica che nessun dato identificativo passi all'AI

**Logging:**
- Registrazione sostituzioni effettuate (per audit)
- **NON conservazione** mapping originale → anonimizzato

---

## 16. RISCHI E MITIGAZIONI AI

### 16.1 Metodologia Valutazione Rischi

**Standard di Riferimento:**
- ISO 27005 (Gestione Rischi Informatici)
- Metodologia P × G = R (Probabilità × Gravità = Rischio)

**Scale di Valutazione:**

**Probabilità (P):**
- **1 - Molto Bassa:** Evento rarissimo, < 1% probabilità annua
- **2 - Bassa:** Evento raro, 1-10% probabilità annua
- **3 - Media:** Evento possibile, 10-30% probabilità annua
- **4 - Alta:** Evento probabile, 30-70% probabilità annua
- **5 - Molto Alta:** Evento frequente, > 70% probabilità annua

**Gravità (G):**
- **1 - Trascurabile:** Impatto minimo, nessun danno significativo
- **2 - Bassa:** Impatto limitato, danno contenuto
- **3 - Media:** Impatto moderato, danno significativo ma gestibile
- **4 - Alta:** Impatto elevato, danno grave
- **5 - Critica:** Impatto catastrofico, danno irreversibile

**Livello di Rischio (R = P × G):**
- **1-4:** Rischio Basso - Accettabile con controlli base
- **5-9:** Rischio Medio - Richiede misure di mitigazione
- **10-15:** Rischio Alto - Richiede misure di mitigazione forti
- **16-25:** Rischio Critico - Richiede misure di mitigazione immediate o accettazione esplicita

### 16.2 Matrice dei Rischi - Valutazione Numerica

| ID | Rischio | Probabilità (P) | Gravità (G) | Rischio (R=P×G) | Misure Mitigazione | Rischio Residuo |
|----|---------|-----------------|-------------|-----------------|-------------------|-----------------|
| R1 | Allucinazioni AI (diagnosi errata) | 3 (Media) | 4 (Alta) | **12 (Alto)** | Human-in-the-loop obbligatorio, validazione professionista, system instructions | 6 (Medio) |
| R2 | Re-identificazione dati anonimizzati | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Anonimizzazione multi-layer, verifica pre-invio, audit log | 4 (Basso) |
| R3 | Errore algoritmo anonimizzazione | 2 (Bassa) | 4 (Alta) | **8 (Medio)** | Pattern multipli, test penetrazione, ordine ottimizzato | 4 (Basso) |
| R4 | Accesso non autorizzato Google Gemini | 1 (Molto Bassa) | 3 (Media) | **3 (Basso)** | Anonimizzazione pre-invio, Enterprise Privacy Mode, Data Residency EU | 2 (Basso) |
| R5 | Perdita dati (data loss) | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Backup automatici, crittografia, disaster recovery | 4 (Basso) |
| R6 | Accesso non autorizzato server VPS | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Firewall, autenticazione forte, monitoraggio, log SSH | 4 (Basso) |
| R7 | Violazione multi-tenancy (accesso cross-tenant) | 1 (Molto Bassa) | 5 (Critica) | **5 (Medio)** | Database separati, isolamento logico, controllo accessi | 2 (Basso) |
| R8 | Data breach (fuga dati identificativi) | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Crittografia, backup, audit log, procedure incident response | 4 (Basso) |
| R9 | Mancata validazione risultati AI | 3 (Media) | 4 (Alta) | **12 (Alto)** | **✅ IMPLEMENTATO: validazione obbligatoria (SOP-003) in dashboard su record `analisi` già persistito; checkbox + `validato_da_user_id` / `data_validazione`; i flussi sensibili rispettano la convalida** | 4 (Basso) |
| R10 | Errore configurazione privacy (Enterprise Mode non attivo) | 2 (Bassa) | 3 (Media) | **6 (Medio)** | Checklist configurazione, reminder automatici, documentazione | 3 (Basso) |
| R11 | Accesso non autorizzato server VPS (SSH compromesso) | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Firewall, autenticazione forte, log SSH, rotazione chiavi, monitoraggio | 4 (Basso) |
| R12 | Violazione multi-tenancy (accesso cross-tenant) | 1 (Molto Bassa) | 5 (Critica) | **5 (Medio)** | Database separati, isolamento logico, controllo accessi, autenticazione | 2 (Basso) |
| R13 | Data breach (fuga dati identificativi) | 2 (Bassa) | 5 (Critica) | **10 (Alto)** | Crittografia, backup, audit log, procedure incident response, notifica Garante | 4 (Basso) |
| R14 | Mancata validazione risultati AI (bypass human-in-the-loop) | 3 (Media) | 4 (Alta) | **12 (Alto)** | **✅ IMPLEMENTATO: come R9; tracciamento su DB; nessun bypass UI documentato per marcare validato senza attraversare SOP-003** | 4 (Basso) |

**Legenda:**
- **Rischio Residuo:** Valutazione dopo implementazione misure di mitigazione
- **Rischio Accettabile:** ≤ 6 (Medio)
- **Rischio da Monitorare:** 7-9 (Medio-Alto)
- **Rischio da Mitigare:** ≥ 10 (Alto)

### 16.4 Rischio: Allucinazioni AI (Hallucinations) - R1

**Descrizione:**
Possibilità teorica di re-identificare pazienti da dati anonimizzati mediante tecniche di inferenza o correlazione.

**Valutazione:**
- **Probabilità:** 2 (Bassa) - Richiede tecniche avanzate e dataset esterni
- **Gravità:** 5 (Critica) - Violazione privacy grave, potenziale danno reputazionale e legale
- **Rischio Iniziale:** 10 (Alto)

**Misure di Mitigazione:**
1. **Anonimizzazione Multi-Layer:**
   - Rimozione PII dirette (nomi, indirizzi, telefoni, email, CF)
   - Sanificazione date (conversione in riferimenti relativi precisi)
   - Aggregazione dati antropometrici (range invece di valori esatti)
   - Riconoscimento anni isolati e conversione

2. **Nessun Dato Identificativo Inviati:**
   - Verifica automatica prima invio API
   - Audit log conferma anonimizzazione
   - Test penetrazione regolari

3. **Separazione Dati:**
   - Dati identificativi mai condivisi con AI
   - Conservazione locale solo nel database professionista
   - Nessun collegamento tra dati anonimizzati e identificativi

**Rischio Residuo:** 4 (Basso) - Accettabile con anonimizzazione multi-layer

### 16.6 Rischio: Errore Algoritmo Anonimizzazione - R3

**Descrizione:**
Possibilità che l'algoritmo di anonimizzazione non riconosca tutti i PII, lasciando passare dati identificativi all'AI esterna.

**Valutazione:**
- **Probabilità:** 2 (Bassa) - Algoritmo testato e validato, pattern multipli
- **Gravità:** 4 (Alta) - Violazione privacy, potenziale sanzione GDPR
- **Rischio Iniziale:** 8 (Medio)

**Misure di Mitigazione:**
1. **Pattern Multipli:**
   - Regex per pattern specifici (email, CF, indirizzi, telefoni)
   - NLP Spacy (it_core_news_lg) per nomi propri
   - Fallback pattern comuni italiani
   - Ordine ottimizzato (specifici prima, generici dopo)

2. **Test Penetrazione:**
   - Test automatici regolari (8 test case)
   - Verifica con dati reali (anonimizzati)
   - Validazione output anonimizzato

3. **Verifica Pre-Invio:**
   - Controllo automatico che testo anonimizzato non contenga PII
   - Log sostituzioni per audit
   - Blocco invio se PII rilevate

**Rischio Residuo:** 4 (Basso) - Accettabile con pattern multipli e test

### 16.7 Rischio: Accesso Non Autorizzato a Google Gemini - R4

**Descrizione:**
Possibilità che personale autorizzato o sub-responsabili del fornitore accedano ai dati secondo le condizioni del prodotto Google effettivamente utilizzato.

**Valutazione:**
- **Probabilità:** 1 (Molto Bassa) - Accesso limitato a personale Google autorizzato, policy restrittive
- **Gravità:** 3 (Media) - Dati già anonimizzati, nessun collegamento a persona fisica possibile
- **Rischio Iniziale:** 3 (Basso)

**Misure di Mitigazione:**
1. **Anonimizzazione Pre-Invio (Local-First):**
   - Dati già de-identificati prima invio
   - Anche in caso di accesso, nessun collegamento a persona fisica
   - **Data Residency EU:** Configurazione regione europe-west3 (Francoforte) o europe-west4 (Paesi Bassi) elimina complicazioni Privacy Shield/SCC

2. **Enterprise Privacy Mode:**
   - Configurazione Google Cloud Console (obbligatoria)
   - Limitazione accesso interno Google
   - Dati disconnessi dall'account prima revisione umana

3. **System Instructions:**
   - Istruzioni esplicite all'AI di non memorizzare dati identificativi
   - Divieto re-identificazione
   - Trasparenza: informativa aggiornata sulla conservazione effettiva prevista dal prodotto e dal contratto

**Rischio Residuo:** 2 (Basso) - Accettabile, dati già anonimizzati local-first

### 16.8 Rischio: Perdita Dati (Data Loss) - R5

**Descrizione:**
Possibilità di perdita dati per guasto hardware, errore software, attacco informatico, o errore umano.

**Valutazione:**
- **Probabilità:** 2 (Bassa) - Backup automatici, ridondanza, monitoraggio
- **Gravità:** 5 (Critica) - Perdita documentazione sanitaria, impossibilità continuare trattamento
- **Rischio Iniziale:** 10 (Alto)

**Misure di Mitigazione:**
1. **Backup Automatici:**
   - Backup giornalieri automatici (incrementali)
   - Backup settimanali completi
   - Backup crittografati (AES-256)
   - Conservazione multipla (locale + remoto EU)

2. **Redundanza:**
   - Database replicati
   - Monitoraggio integrità automatico
   - Verifica backup periodica

3. **Disaster Recovery:**
   - Procedure documentate (SOP-004)
   - Test periodici ripristino (semestrale)
   - Tempo ripristino garantito: < 24 ore

**Rischio Residuo:** 4 (Basso) - Accettabile con backup multipli e disaster recovery

---

## 17. CONTROLLO QUALITÀ E VALIDAZIONE

### 17.1 Validazione Risultati AI

**Processo di Validazione:**

1. **Revisione Professionista:**
   - Il professionista sanitario **revisiona sempre** i risultati AI
   - Modifica o integra se necessario
   - Approva prima di salvare

2. **Feedback Sistema:**
   - Possibilità di segnalare errori AI
   - Sistema apprende da feedback
   - Miglioramento continuo accuratezza

3. **Controllo Coerenza:**
   - Verifica coerenza risultati con dati partecipante alla ricerca
   - Alert per inconsistenze

### 17.2 Monitoraggio Performance AI

**Metriche Monitorate:**
- Accuratezza codici ICD-11 suggeriti (O2: concordanza ≥ 85% con panel esperti)
- Tempo risposta API
- Tasso errori/fallimenti
- Feedback positivi/negativi
- System Usability Scale (SUS) per usabilità percepita (O3: ≥ 68/100)
- Correlazione complexity score con tempi trattamento (O4: ≥ 0,75)

**Review Periodica:**
- Analisi mensile performance
- Identificazione pattern errori
- Aggiornamento system instructions se necessario

### 17.3 Audit e Conformità

**Audit Log:**
- Registrazione tutte le chiamate API
- Tracciamento senza conservazione contenuti
- Report conformità periodici

**Revisione DPIA:**
- Review annuale o in caso di cambiamenti significativi
- Aggiornamento misure se necessario
- Documentazione modifiche

---

# PARTE IV - REGISTRO DEI TRATTAMENTI E SOP

## 18. REGISTRO DEI TRATTAMENTI (ART. 30 GDPR)

### 18.1 Finalità del Registro

Il Registro dei Trattamenti documenta tutti i trattamenti di dati personali effettuati, ai sensi dell'Art. 30 GDPR.

### 18.2 Trattamento 1: Raccolta Dati Partecipanti alla Ricerca

| Campo | Valore |
|-------|--------|
| **Finalità** | **RICERCA SCIENTIFICA:** Raccolta dati per progetto di ricerca "aNETomy Clinic AI" - Sviluppo e validazione sistema AI per analisi clinica |
| **Categorie Interessati** | Partecipanti alla ricerca (volontari che hanno fornito consenso informato) |
| **Categorie Dati** | Dati anagrafici, dati sanitari e clinici, dati antropometrici |
| **Base Giuridica** | Art. 9(2)(j) GDPR (interessi pubblici ricerca scientifica) + Art. 9(2)(a) GDPR (consenso esplicito) |
| **Categorie Destinatari** | Responsabile Scientifico (Titolare), Ricercatori autorizzati, Responsabile (aNETomy), incaricati autorizzati, Collaboratori Scientifici (Responsabili - Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca), FIFS (Responsabili - Dr. Riccardo Torquati, Dr. Andrea Bonetto) |
| **Trasferimenti Extra-UE** | No (dati conservati in EU) |
| **Periodo Conservazione** | Durata progetto + 5 anni (dati identificativi), indefinito per dati anonimizzati |
| **Misure Sicurezza** | Crittografia, backup, accesso autenticato, audit log, anonimizzazione local-first |

### 18.3 Trattamento 2: Analisi Clinica Assistita da AI

| Campo | Valore |
|-------|--------|
| **Finalità** | Analisi automatica valutazioni SOAP (Soggettivo, Oggettivo, Analisi, Piano), generazione codici diagnostici ICD-11, identificazione disfunzioni somatiche, calcolo complexity score |
| **Categorie Interessati** | Partecipanti alla ricerca |
| **Categorie Dati** | Dati sanitari anonimizzati, dati antropometrici aggregati |
| **Categorie Destinatari** | Responsabile Scientifico (Titolare), Ricercatori autorizzati, Google Gemini API (Responsabile sub-fornitura) - **BYOK (Bring Your Own Key)**, Collaboratori Scientifici (Responsabili - Prof. Ferdinando Paternostro e Dr. Jacopo Junio Valerio Branca per analisi statistica), FIFS (Responsabili - Dr. Riccardo Torquati, Dr. Andrea Bonetto per validazione clinica) |
| **Trasferimenti Extra-UE** | **Configurazione Ricercatore:** Data Residency EU (europe-west3/europe-west4) elimina complicazioni Privacy Shield/SCC. **Responsabilità Ricercatore** per configurazione corretta. |
| **Periodo Conservazione** | Da verificare per prodotto e contratto Google effettivamente utilizzati; allegare evidenza. Il testo è anonimizzato localmente prima dell’invio a Gemini. |
| **Misure Sicurezza** | Anonimizzazione local-first (VPS OVH situata a Roubaix, Francia - UE), HTTPS/TLS, system instructions privacy, Enterprise Privacy Mode (configurazione Ricercatore), Data Residency EU (configurazione Ricercatore), audit log senza contenuti, **validazione obbligatoria ricercatore (SOP-003, dashboard, post-persistenza `analisi`)**, **Zero-Persistence API Key** |

#### 18.3.1 Fasi del Trattamento - Analisi AI

| Fase | Base Giuridica | Responsabile | Destinatari |
|------|----------------|--------------|-------------|
| **Anonimizzazione** | Consenso / Obblighi legali | Associazione The Anatomical Network (Software) | Nessuno (Processo Locale sulla VPS) |
| **Elaborazione IA** | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) / Consenso | Ricercatore (tramite propria API Key) | Google Cloud (Regione UE - configurazione Ricercatore) |
| **Archiviazione** | Ricerca Scientifica | Associazione The Anatomical Network (Host VPS) | Nessuno (Dati Cifrati - AES-256) |

### 18.4 Trattamento 3: Gestione Utenti e Accessi

| Campo | Valore |
|-------|--------|
| **Finalità** | Autenticazione, autorizzazione, gestione account utenti |
| **Categorie Interessati** | Ricercatori, professionisti sanitari collaboratori, operatori |
| **Categorie Dati** | Credenziali (hash), log accessi (timestamp, IP), preferenze utente |
| **Categorie Destinatari** | Titolare, Responsabile (aNETomy) |
| **Trasferimenti Extra-UE** | No |
| **Periodo Conservazione** | 3 anni per log accessi, durata progetto per dati utente |
| **Misure Sicurezza** | Password hash (bcrypt), HTTPS, timeout sessione, limitazione tentativi |

### 18.5 Trattamento 4: Backup e Disaster Recovery

| Campo | Valore |
|-------|--------|
| **Finalità** | Backup dati per disaster recovery e continuità operativa del progetto di ricerca |
| **Categorie Interessati** | Partecipanti alla ricerca, ricercatori |
| **Categorie Dati** | Dati sanitari **anonimizzati** (DB clinico); dati identificativi (DB anagrafico); documenti (es. PDF consensi/contratti) se presenti sul VPS |
| **Categorie Destinatari** | Titolare, Responsabile (aNETomy) |
| **Trasferimenti Extra-UE** | No (backup conservati in EU) |
| **Periodo Conservazione** | **Clinico**: retention 30 giorni. **Anagrafico**: retention 10 anni (policy). **Full app**: retention 3 copie (disaster recovery). |
| **Misure Sicurezza** | Backup VPS cifrati con **GPG** (RSA 4096) con **chiavi separate** per clinico e anagrafico; permessi UNIX sulle directory; separazione cartelle `backups/clinico` e `backups/anagrafico`; **audit trail tecnico** append-only in `/home/ubuntu/backup_registry.jsonl` (timestamp ISO, tipo, file, size, hash SHA256, status); retention automatica clinico via `find -mtime +30 -delete`. Backup applicativi (da UI/script) cifrati **AES/Fernet** e registrati in `backup_log`. |

### 18.6 Trattamento 5: Dati Medico/Struttura

| Campo | Valore |
|-------|--------|
| **Finalità** | Fatturazione e gestione contratto SaaS, personalizzazione documenti clinici (logo, intestazioni, footer), gestione account, autenticazione |
| **Categorie Interessati** | Professionisti sanitari, strutture |
| **Categorie Dati** | Dati anagrafici professionista (nome, P.IVA, CF, indirizzo, telefono, email), dati struttura (logo, intestazioni, configurazioni), dati fiscali |
| **Categorie Destinatari** | Titolare, Responsabile (aNETomy) per gestione piattaforma |
| **Trasferimenti Extra-UE** | No |
| **Periodo Conservazione** | Durata contratto SaaS + 10 anni (obblighi fiscali) |
| **Misure Sicurezza** | Segregazione multi-tenancy (database separati), crittografia, isolamento asset personalizzazione, accesso limitato |

### 18.7 Trattamento 6: Gestione Supervisori Co-Sviluppo

| Campo | Valore |
|-------|--------|
| **Finalità** | Co-sviluppo piattaforma, testing, feedback, miglioramento continuo |
| **Categorie Interessati** | Supervisori/Consulenti (Clinici, Scientifici, Marketing, Tecnici) |
| **Categorie Dati** | Dati anagrafici supervisori, feedback tecnici/clinici, dati di testing |
| **Categorie Destinatari** | Associazione The Anatomical Network (Titolare) |
| **Base Giuridica** | Art. 6(1)(b) GDPR (esecuzione accordo co-sviluppo) + Consenso esplicito |
| **Periodo Conservazione** | Durata accordo + 10 anni per obblighi fiscali |
| **Misure Sicurezza** | NDA integrato, accessi limitati per ruolo, audit log specifici |

### 18.8 Trattamento 7: Trasferimento Dati a Partner di Ricerca

| Campo | Valore |
|-------|--------|
| **Finalità** | Trasferimento dati anonimizzati a partner di ricerca per analisi statistica e validazione clinica (obiettivi O2, O3, O4 del progetto) |
| **Categorie Interessati** | Partecipanti alla ricerca (dati anonimizzati) |
| **Categorie Dati** | Dati sanitari anonimizzati, dati aggregati per analisi statistica, feedback anonimizzati |
| **Categorie Destinatari** | Università di Firenze (Responsabile - Prof. Ferdinando Paternostro), FIFS (Responsabili - Dr. Riccardo Torquati, Dr. Andrea Bonetto) |
| **Base Giuridica** | Art. 9(2)(j) GDPR (ricerca scientifica, ove applicabile) + Accordi di Cooperazione per la Ricerca + Nomine Art. 28 GDPR |
| **Trasferimenti Extra-UE** | No (tutti i partner sono in Italia/UE) |
| **Periodo Conservazione** | Durata progetto di ricerca + periodo necessario per pubblicazione risultati |
| **Misure Sicurezza** | Dati sempre anonimizzati prima del trasferimento, accordi di cooperazione, nomine formali Art. 28 GDPR, misure di sicurezza implementate dai partner |
| **Garanzie** | Solo dati anonimizzati trasferiti, nessun dato identificativo condiviso, finalità limitate al protocollo di ricerca, revisione trimestrale accordi |

### 18.9 Trattamento 8: Adempimenti fiscali, Tessera Sanitaria e FSE sul paziente in carico allo studio

| Campo | Valore |
|-------|--------|
| **Finalità** | Esecuzione del rapporto economico con il paziente; **fatturazione** delle prestazioni; adempimenti di **legge** o di prassi consolidata sull’invio/tracciamento dati verso **Sistema Tessera Sanitaria** e **Fascicolo Sanitario Elettronico** (ove applicabile); conservazione delle **ricevute** e della documentazione probatoria |
| **Categorie interessati** | Pazienti / partecipanti alla valutazione clinica (anche se informati del contesto di ricerca) |
| **Categorie dati** | Identificativi, dati di prestazione, importi, codici prestazione, metadati di invio, file di ricevuta, quanto necessario ai tracciati TS/FSE |
| **Base giuridica** | Art. 6(1)(b) e (c) GDPR (contratto / prestazione; obbligo legale); possibili ulteriori basi a seconda del caso; **distinte** dalle basi del solo trattamento «ricerca» (Art. 9 ove dati sanitari) |
| **Titolare del trattamento** | In genere il **professionista / titolare dello studio** (salvo diversa strutturazione); da concordare con il consulente fiscale/legale dello studio |
| **Destinatari** | Agenzia delle Entrate (indirettamente tramite adempimenti), sistemi TS/FSE, fornitori software abilitati alla trasmissione |
| **Periodo di conservazione** | Ordine di grandezza **10 anni** per documentazione fiscale e correlati (confermare con consulente); allineare a policy cartacea/digitali dello studio |
| **Misure di sicurezza** | Minimizzazione; accessi per ruolo; conservazione ricevute in percorsi dedicati (cfr. §8.4.1 manuale); non confondere i consensi con il solo modulo di ricerca |

**Nota:** questo trattamento va **registrato nel Registro Art. 30** del titolare dello studio (o allegato al registro dell’Associazione se l’Associazione tratta dati per conto dello studio solo in veste strettamente strumentale — qualificazione da definire con il legale). È **separato** dal consenso informato **CE** e dall’informativa **solo ricerca**.

---

## 19. PROCEDURE OPERATIVE STANDARD (SOP)

### 19.0 Ruolo dell’IA (Gemini): motore ETL cognitivo — non «decisore» clinico

**Scopo:** definire in modo operativo e trasparente cosa fa il servizio di intelligenza artificiale esterno nel flusso aNETomy, separando **estrazione/strutturazione** da **decisione clinica** e da **calcolo statistico interno**.

**Principi (architettura logica):**

1. **Interruttore di linguaggio (parsing / strutturazione):** il modello riceve testo clinico **già de-identificato** (cfr. SOP-002) e produce una **proposta strutturata** — in particolare campi coerenti con la valutazione SOAP, codici classificativi e metadati serializzabili (es. JSON) — a partire dal linguaggio naturale inserito dall’operatore. Ciò equivale funzionalmente a uno **step di estrazione-trasformazione-caricamento cognitivo** (ETL): *non* costituisce diagnosi autonoma né prescrizione.

2. **Algoritmi statistici interni (deterministici):** le grandezze cliniche e strutturali utilizzate per analisi quantitative nel software (es. **simulazioni di propagazione** su grafo anatomico, indicatori derivati da misure strumentali o da tabelle acquisite) sono calcolate da **componenti software deterministici** del progetto, con parametri noti e tracciabili. Tali moduli **non** delegano a Gemini il calcolo delle ipotesi probabilistiche di diffusione: eventualmente utilizzano **input** già presenti nel database (inclusi campi precedentemente **validati** dall’operatore, cfr. SOP-003).

3. **Human-in-the-loop — revisione e SOP-003:** dopo l’ETL cognitivo, la proposta SOAP/codici viene **persistita** in `analisi` (record non ancora marcati come convalidati). Il professionista **rivede e corregge** referto e codici dalla **dashboard paziente** (SOAP, ICD) e completa la **validazione cartella** (`validato_da_user_id` / `data_validazione` su `analisi`, cfr. **§19.3**). Finché non sono completati i passaggi applicabili, l’analisi non deve considerarsi referto definitivo per i flussi che richiedono convalida.

**Nota di accountability:** la responsabilità clinica e la decisione finale restano del **professionista** e del **protocollo di ricerca**; Gemini è trattato come **fornitore di servizio di elaborazione linguistica** su contenuti non identificanti, non come agente decisionale sostitutivo.

---

### 19.1 SOP-001: Gestione Consensi GDPR e Consenso Informato per Ricerca

**Scopo:** Garantire che ogni partecipante alla ricerca abbia fornito consenso informato per partecipazione al progetto di ricerca e trattamento dati sanitari mediante AI.

**Separazione GDPR vs Comitato Etico (CE):** il **consenso informato privacy** (Art. 6–9 GDPR, finalità trattamento dati, AI, diritti) e il **consenso / autorizzazione al protocollo di ricerca** richiesti dall’**etica della ricerca** e dal **CE** sono **atti distinti** (anche se possono essere raccolti con moduli vicini nel tempo). Il CE **non** «sostituisce» l’informativa GDPR né viceversa. I riferimenti al CE nei moduli di ricerca non devono essere confusi con le sole informative privacy.

**Procedura:**

1. **Prima del Reclutamento:**
   - Consegnare "Informativa Partecipanti alla Ricerca" (privacy GDPR) e, **quando disponibile**, la documentazione approvata o in corso di approvazione dal **Comitato Etico** competente per il disegno di studio
   - Spiegare obiettivi della ricerca, rischi e benefici
   - Spiegare trattamento mediante AI
   - Ottenere consenso informato scritto ("Modulo Consenso Informato per Ricerca")

2. **Registrazione Consenso:**
   - Inserire consenso nel sistema
   - Registrare: partecipante_id, data_consenso, versione_protocollo, numero_protocollo_comitato_etico
   - Conservare modulo firmato separatamente
   - **App Clinica (Fase 2):** alla conferma del consenso informato (primo salvataggio clinico o creazione paziente con consenso), il sistema allinea anche la tabella **`consensi_pazienti`** (tipo `dati_sanitari`, versione informativa allineata a `Config.VERSIONE_INFORMATIVA_PRIVACY`), usata dalla **verifica automatica pre-analisi AI** (`verifica_consenso_ai`). Ciò consente di **dimostrare** in audit coerenza tra flag su `pazienti`, blocco AI e traccia strutturata.

3. **Verifica Consenso:**
   - Sistema verifica automaticamente consenso prima ogni elaborazione AI
   - Blocco elaborazione se consenso non valido o scaduto
   - Verifica conformità con protocollo approvato

4. **Revoca Consenso / Ritiro dalla Ricerca:**
   - Partecipante può revocare consenso e ritirarsi in qualsiasi momento
   - Registrare revoca/ritiro nel sistema con data e motivo (se fornito)
   - Cessazione elaborazione AI su nuovi dati
   - Anonimizzazione immediata dati identificativi se possibile
   - Conservazione solo dati anonimizzati se necessari per ricerca

**Responsabile:** Responsabile Scientifico (Titolare)  
**Frequenza:** Ad ogni nuovo partecipante, verifica periodica conformità protocollo

---

### 19.2 SOP-002: Anonimizzazione Dati Prima Invio AI

**Scopo:** Garantire che nessun dato identificativo venga inviato a servizi AI esterni, in conformità con i requisiti di protezione dati per ricerca scientifica.

**Procedura:**

1. **Input Dati:**
   - Ricercatore/operatore inserisce il testo del colloquio nella **pagina Nuovo Colloquio** (campo **testo / colloquio grezzo** e note opzionali; può contenere PII in input) tramite digitazione, incolla, oppure **Dettatura facoltativa della nota clinica** (Google Cloud Speech-to-Text UE tramite backend → testo). Percorsi legacy basati su **Whisper** o upload audio ASR in-app sul colloquio **non** sono più il modello operativo documentato. **Prima di registrare il colloquio nel DB, il sistema anonimizza il testo** (PrivacyAnonymizer); nel database viene quindi salvato solo il testo già anonimizzato (`colloqui.testo_colloquio`). Dopo un’analisi AI **completata con successo**, per **minimizzazione dei dati**, il campo può essere aggiornato con l’**estratto clinico denso** (output Step 1) al posto della trascrizione anonima lunga, salvo indisponibilità dell’estrazione (resta allora la versione anonimizzata integra). Tale testo de-identificato è la base inviata al motore ETL cognitivo per la strutturazione SOAP/codici (cfr. **§19.0**).
   - **Testo da dettatura / trascrizione automatica:** Qualora l'inserimento avvenga tramite output di riconoscimento vocale (servizio Speech-to-Text autorizzato o altro strumento esterno), il **testo** deve essere **sempre sanificato/anonimizzato** prima della persistenza nel flusso clinico (stessa procedura di anonimizzazione locale). Non deve essere mai salvato né inviato ad AI testo "grezzo" da trascrizione senza aver applicato PrivacyAnonymizer. L’eventuale elaborazione dell’**audio** da parte del servizio del browser è distinta e descritta in [22.4.3](#2243-protocollo-di-acquisizione-tramite-trascrizione-speech-to-text).

2. **Anonimizzazione Automatica:**
   - Sistema esegue `PrivacyAnonymizer.anonymize_text()`
   - Rimozione: email, CF, indirizzi, telefoni, nomi, date esatte
   - Conversione: date → riferimenti relativi, anni isolati → riferimenti relativi

3. **Verifica Anonimizzazione:**
   - Sistema verifica che testo anonimizzato non contenga PII
   - Log sostituzioni effettuate (per audit e conformità ricerca)

4. **Invio API:**
   - Solo testo anonimizzato inviato a Google Gemini
   - HTTPS/TLS obbligatorio
   - System instructions privacy configurate

**Responsabile:** Sistema automatico, supervisione Responsabile (aNETomy)  
**Frequenza:** Ad ogni elaborazione AI
**Conformità:** Protocollo di studio, ove effettivamente approvato dal Comitato Etico

---

### 19.3 SOP-003: Validazione dati estratti e risultati AI (Human-in-the-Loop obbligatorio)

**Scopo:** Garantire che i **dati estratti e strutturati** dal motore ETL cognitivo (cfr. **§19.0**) — in pratica la proposta SOAP, i codici classificativi e i metadati collegati — siano **verificati dal professionista** prima di essere considerati stabilmente corretti e prima che alimentino flussi clinici e, ove applicabile, **moduli statistici deterministici** interni alla piattaforma che operano su misure e grafi già persistiti.

**Riferimento anonimizzazione:** Per le note cliniche originate da **dettatura facoltativa della nota clinica / trascrizione automatica**, il testo deve essere stato preventivamente sanificato secondo la [SOP-002 (Anonimizzazione)](#192-sop-002-anonimizzazione-dati-prima-invio-ai) prima di essere utilizzato per l'analisi AI; la validazione del ricercatore si applica anche al contenuto derivato da tale testo.

**Procedura:**

1. **Ricezione risultati (output «estrattivo»):**
   - Il sistema riceve dalla API Gemini la **proposta strutturata** (analisi SOAP, codici ICD-11/OSIICS, disfunzioni somatiche, indicatori associati al referto)
   - **Interfaccia «Nuovo Colloquio» (`ui/pages.py`, e `launchers/pages.py`):** form **Salva e analizza**, tab **Storico** (Analizza / Analizza ora), aggiorna e analizza — in tutti i casi, a estrazione riuscita, il sistema **scrive subito** il record in `analisi` (`_persisti_analisi_post_ai_e_finalizza`). La **checkbox SOP-003** e la revisione dettagliata SOAP/codici avvengono nella **dashboard paziente** (vedi punto 3).
   - **Dashboard paziente:** la procedura di **convalida cartella** (punto 3) integra il controllo con traccia `validato_da_user_id` / `data_validazione` su `analisi`

2. **Revisione ricercatore/fisioterapista (obbligatoria — controllo di correttezza «lettura»):**
   - **Obbligatorio:** il professionista deve verificare che l’IA abbia **interpretato e strutturato correttamente** il colloquio de-identificato (coerenza clinica, completezza, codici plausibili)
   - Controllo accuratezza codici ICD-11 suggeriti (ove applicabile alla validazione di studio)
   - Verifica completezza analisi SOAP (Soggettivo, Oggettivo, Analisi, Piano)
   - Controllo identificazione disfunzioni somatiche e metadati collegati
   - Verifica correttezza degli indicatori di complessità o altri punteggi calcolati **in piattaforma** ove visualizzati

3. **Validazione software (controllo tecnico — implementato):**
   - ✅ **IMPLEMENTATO (dashboard — SOP-003 cartella):** expander informativo sul ruolo ETL / statistica deterministica (`ui/dashboard.py`, `_mostra_validazione_analisi`); la casella SOP-003 e il pulsante **Salva Analisi** (disabilitato finché non validato) governano `validato_da_user_id` e `data_validazione` sul record `analisi` già creato dopo l’estrazione da Nuovo Colloquio.

4. **Modifica/Integrazione:**
   - Professionista può modificare o integrare risultati AI (anche dopo il salvataggio in `analisi`, da dashboard / SOAP)
   - Modifiche salvate con timestamp e user_id
   - Sistema salva versione finale approvata (con flag validazione)

5. **Feedback (Opzionale):**
   - Segnalazione errori AI per miglioramento sistema
   - Feedback positivo per conferma accuratezza
   - Sistema apprende da feedback per miglioramento continuo

**Responsabile:** Ricercatore autorizzato / Responsabile Scientifico - **Responsabilità scientifica e legale finale**  
**Frequenza:** Ad ogni elaborazione AI  
**Conformità:** Art. 22 GDPR - Decisioni automatizzate (garanzia intervento umano), Protocollo di studio, ove approvato

**Implementazione Tecnica:**
- **Persistenza post-ETL (Nuovo Colloquio):** `ui/pages.py` e `launchers/pages.py` — `_persisti_analisi_post_ai_e_finalizza` → `salva_analisi_colloquio` / `marca_data_analisi_colloquio` subito dopo estrazione riuscita.
- **Convalida post-persistenza (dashboard):** `ui/dashboard.py` — `_mostra_validazione_analisi` (expander «ETL cognitivo», checkbox SOP-003, tracciamento `validato_da_user_id` / `data_validazione` su `analisi`)
- Flusso «Salva e analizza»: `ui/pages.py` (e `launchers/pages.py`) — `_salva_e_analizza()` / `_analizza_colloquio_esistente()` / `_aggiorna_e_analizza_colloquio()` → estrazione → **`salva_analisi_colloquio`** → navigazione dashboard; **validazione cartella** in dashboard
- Servizio estrazione: `services/gemini_service.py` (Gemini come step di strutturazione; consenso e anonimizzazione pre-invio)
- Database: campi `validato_da_user_id` e `data_validazione` in `analisi`; avviso informativo in sezione propagazione PTF se esistono analisi non validate per il paziente (`ui/dashboard.py`, `_mostra_simulazione_diffusione_ptf`)

**Note Legali:**
- L’insieme delle misure (persistenza analisi dopo ETL, convalida **post**-persistenza in dashboard, modifiche manuali, audit su `analisi`) garantisce che il **professionista** conservi il controllo decisionale sul referto e sulle scelte rilevanti per il trattamento.
- La validazione obbligatoria (nei punti in cui il software la impone) supporta la prova dell’intervento umano
- L'IA esterna opera come **motore di estrazione/strutturazione** (cfr. §19.0), non come decisore clinico autonomo; fornisce **proposte** da sottoporre a revisione
- Il professionista ha **piena responsabilità clinica** e legale per i risultati finali
- La casella di validazione è **prova documentale** della revisione umana
- Il sistema registra automaticamente chi ha validato e quando (audit trail completo)

---

### 19.4 SOP-004: Backup Dati

**Scopo:** Garantire disponibilità dati in caso di perdita o corruzione.

**Procedura:**

1. **Backup periodico sul server (VPS):**
   - Sul server VPS è configurato un **backup periodico a livello di sistema** (es. cron o script che copia il database e/o la cartella `backups/`). Frequenza (es. giornaliera), destinazione e eventuale crittografia sono definiti nella configurazione del server; vanno documentati in sede di deploy/manutenzione.

2. **Backup dall’applicazione (manuali):**
   - I backup creati dall’utente (pagina «Backup») vengono salvati nella cartella **`backups/`** e sono **sempre crittografati** (AES/Fernet, estensione `.encrypted`). La tabella **`backup_log`** nel database registra solo questi backup (user_id, nome_file, dimensione, data_backup, tipo_backup, note). Backup scaricabili per conservazione esterna.

3. **Verifica Integrità:**
   - Verifica integrità backup e test periodici di ripristino secondo le procedure di manutenzione.

4. **Conservazione:**
   - Backup incrementali: 30 giorni; backup completi: 1 anno (o secondo politica configurata sul server). Cancellazione backup scaduti secondo configurazione.

**Responsabile:** Responsabile (aNETomy), supervisione Titolare  
**Frequenza:** Backup periodico: come configurato sul server (es. giornaliera); backup da app: on-demand (manuale).

---

### 19.5 SOP-005: Reclutamento Partecipanti alla Ricerca

**Scopo:** Garantire che il reclutamento dei partecipanti alla ricerca avvenga in conformità con il protocollo di studio, ove effettivamente approvato dal Comitato Etico.

**Procedura:**

1. **Verifica Criteri di Inclusione/Esclusione:**
   - Verificare che il potenziale partecipante soddisfi i criteri di inclusione del protocollo
   - Escludere se soddisfa criteri di esclusione
   - Documentare decisione inclusione/esclusione

2. **Informativa Partecipante:**
   - Consegnare "Informativa Partecipanti alla Ricerca" (versione approvata dal Comitato Etico)
   - Spiegare obiettivi, metodologia, rischi e benefici della ricerca
   - Spiegare trattamento dati mediante AI
   - Garantire tempo sufficiente per riflessione (minimo 24 ore)

3. **Consenso Informato:**
   - Ottenere consenso informato scritto firmato
   - Verificare che il partecipante abbia compreso le informazioni
   - Conservare modulo firmato separatamente
   - Registrare nel sistema: partecipante_id, data_consenso, versione_protocollo

4. **Registrazione Partecipante:**
   - Creare record partecipante nel sistema
   - Assegnare identificativo univoco
   - Collegare consenso informato al record

**Responsabile:** Responsabile Scientifico o Ricercatore autorizzato  
**Frequenza:** Ad ogni nuovo reclutamento  
**Conformità:** Protocollo di studio, ove effettivamente approvato dal Comitato Etico

---

### 19.6 SOP-006: Gestione Accessi e Autenticazione

**Scopo:** Garantire che solo personale autorizzato acceda ai dati del progetto di ricerca.

**Procedura:**

1. **Creazione Account:**
   - Solo Responsabile Scientifico può creare nuovi account
   - Credenziali iniziali comunicate in modo sicuro
   - Obbligo cambio password al primo accesso
   - Verifica autorizzazione per partecipazione al progetto

2. **Autenticazione:**
   - Login con username e password
   - Password hash (bcrypt, salt)
   - Timeout sessione dopo inattività

3. **Autorizzazione:**
   - Ruoli e permessi (responsabile scientifico, ricercatore, operatore)
   - Accesso solo a dati autorizzati per ruolo
   - Log accessi con timestamp e IP

4. **Gestione Password:**
   - Politica password (minimo 8 caratteri, complessità)
   - Cambio password periodico consigliato
   - Recupero password sicuro

**Responsabile:** Responsabile Scientifico, supervisione Titolare  
**Frequenza:** Continuo

---

### 19.7 SOP-007: Gestione Ritiro Partecipanti dalla Ricerca

**Scopo:** Garantire che il ritiro dei partecipanti dalla ricerca avvenga nel rispetto dei loro diritti e delle esigenze del progetto di ricerca.

**Procedura:**

1. **Ricezione Richiesta Ritiro:**
   - Partecipante può ritirarsi in qualsiasi momento (verbalmente o per iscritto)
   - Registrare richiesta con data e motivo (se fornito)
   - Informare partecipante sui diritti e conseguenze del ritiro

2. **Valutazione Dati Raccolti:**
   - Verificare se dati già raccolti sono anonimizzati
   - Valutare se dati identificativi sono necessari per completamento ricerca
   - Consultare Responsabile Scientifico se necessario

3. **Anonimizzazione Dati:**
   - Anonimizzare immediatamente dati identificativi se possibile
   - Conservare solo dati anonimizzati se necessari per ricerca
   - Rimuovere dati identificativi dal database attivo

4. **Cessazione Raccolta Dati:**
   - Cessare immediatamente raccolta nuovi dati dal partecipante
   - Cessare elaborazione AI su nuovi dati
   - Mantenere accesso ai dati anonimizzati per finalità di ricerca

5. **Comunicazione:**
   - Confermare ritiro al partecipante
   - Informare su conservazione dati anonimizzati (se necessari)
   - Documentare ritiro nel sistema

**Responsabile:** Responsabile Scientifico  
**Frequenza:** Su richiesta partecipante  
**Conformità:** Protocollo di studio, Art. 17 GDPR (limitazioni per ricerca)

---

### 19.8 SOP-010: Smarrimento Credenziali o Dispositivi (Notifica e Revoca)

**Scopo:** Definire la procedura in caso di smarrimento o furto di credenziali o dispositivi (es. PC, smartphone) utilizzati per l'accesso al sistema, al fine di limitare il rischio di accessi non autorizzati e di documentare l'operato dell'Associazione.

**Procedura:**

1. **Notifica da parte del ricercatore/socio:**
   - In caso di smarrimento credenziali o dispositivi (PC, tablet, smartphone) utilizzati per accedere alla piattaforma, il ricercatore/socio deve **notificare l'Associazione entro 24 ore** (email o canale dedicato indicato dal Titolare).

2. **Interventi dell'Associazione:**
   - L'Associazione **revoca il token di accesso** (o invalida la sessione/credenziali) dell'utente interessato.
   - L'Associazione **invalida i link del Portale Paziente** eventualmente generati o associati all'utente, ove tecnicamente possibile e pertinente, per evitare accessi tramite link già in circolazione.
   - Documentazione dell'evento (data notifica, misure adottate) per tracciabilità e in vista di eventuali obblighi di notifica (Art. 33–34 GDPR se configurabile come breach).

3. **Ripristino accesso:**
   - Nuove credenziali o riattivazione accesso solo dopo verifica identità e, se necessario, cambio password forzato.

**Responsabile:** Titolare / Amministratore di sistema  
**Frequenza:** Su notifica  
**Riferimento:** Sezione [20. Gestione Data Breach](#20-gestione-data-breach)

---

## 20. GESTIONE DATA BREACH

### 20.1 Definizione Data Breach

**Data Breach:** Violazione di sicurezza che comporta la distruzione, la perdita, la modifica, la divulgazione non autorizzata o l'accesso accidentale o illecito a dati personali.

### 20.2 Procedura di Gestione Data Breach

**Caso smarrimento credenziali o dispositivi:** Per smarrimento/furto di PC o credenziali da parte di un ricercatore/socio, si applica la [SOP-010 (Smarrimento Credenziali o Dispositivi)](#198-sop-010-smarrimento-credenziali-o-dispositivi-notifica-e-revoca): notifica all'Associazione entro 24 ore, revoca token e invalidazione link Portale Paziente.

**Fase 1: Rilevamento (entro 24h)**
- Identificazione incidente
- Valutazione immediata gravità
- Blocco accessi se necessario
- Documentazione incidente

**Fase 2: Contenimento (entro 48h)**
- Isolamento sistemi compromessi
- Rimozione minaccia
- Verifica estensione compromissione
- Backup dati integri

**Fase 3: Valutazione Impatto (entro 72h)**
- Analisi dati coinvolti
- Valutazione rischi per interessati
- Determinazione necessità notifica Garante

**Fase 4: Notifica (se richiesta)**
- **Garante Privacy:** Entro 72h se rischio alto
- **Interessati:** Se rischio alto per diritti e libertà
- Documentazione completa notifica

**Fase 5: Rimedi e Prevenzione**
- Implementazione misure correttive
- Aggiornamento procedure
- Training personale
- Review sicurezza

### 20.3 Template Notifica Garante

**Contenuto Notifica (Art. 33 GDPR):**
- Natura violazione
- Categorie dati e interessati coinvolti
- Probabili conseguenze
- Misure proposte o adottate

**Modalità:** Notifica online tramite portale Garante Privacy

### 20.4 Template Comunicazione Interessati

**Contenuto Comunicazione (Art. 34 GDPR):**
- Descrizione violazione in linguaggio chiaro
- Probabili conseguenze
- Misure adottate per mitigare rischi
- Contatti per informazioni

**Modalità:** Email o comunicazione scritta

---

## 21. BACKUP E DISASTER RECOVERY

### 21.1 Strategia Backup

**Backup periodico sul server (VPS) — configurazione verificata (Aprile 2026):**

| Tipo backup | Sorgente (DB reale) | Destinazione | Frequenza | Retention | Crittografia | Audit trail |
|-------------|----------------------|--------------|-----------|-----------|--------------|------------|
| Clinico | `/home/ubuntu/MiniApp/aNETomy/data/anetomy_database.db` | `/home/ubuntu/backups/clinico/` | Ogni 3 ore | 30 giorni | GPG (key id `63CA09AD7DF5C9CF`) | `/home/ubuntu/backup_registry.jsonl` |
| Anagrafico | `/home/ubuntu/MiniApp/aNETomy/data/anetomy_anagrafica.db` | `/home/ubuntu/backups/anagrafico/` | Ogni 24 ore (01:00) | 10 anni (policy) | GPG (key id `3919480B516EF90F`) | `/home/ubuntu/backup_registry.jsonl` |
| Full app | Cartella applicativa (disaster recovery) | `/home/ubuntu/backups/full/` | Domenica (02:00) | 3 copie | GPG | `/home/ubuntu/backup_registry.jsonl` (se implementato nello script) |

**Script VPS (esecuzione da crontab):**
- `/home/ubuntu/scripts/backup_clinico.sh`
- `/home/ubuntu/scripts/backup_anagrafico.sh`
- `/home/ubuntu/scripts/backup_full.sh`

**Log operativo VPS:** `/home/ubuntu/backup_anetomy.log`  

**Audit trail (tecnico):** `/home/ubuntu/backup_registry.jsonl` (JSONL: una riga per evento con hash SHA256).  
**Esito verifica:** dal `2026-04-14T13:00:16Z` sono presenti eventi `status: success` per clinico e anagrafico con file `.tar.gz.gpg` generati e hash SHA256.

**Backup offsite (repository Git dedicato, privato):** oltre alle copie sul VPS, gli artefatti cifrati vengono replicati su un **repository Git remoto** (es. GitHub privato) tramite script `/home/ubuntu/scripts/offsite_push_gpg.sh`. Nel repository vengono versionati **solo** i file `backups_gpg/**/*.tar.gz.gpg` e una copia di `backup_registry.jsonl` (nessun database in chiaro). Schedulazione tipica: **ogni 6 ore** (crontab utente `ubuntu`). Log dedicato: `/home/ubuntu/offsite_push_gpg.log`. **Controllo periodico:** script `check_offsite_backup_repo_plaintext.sh` (nel progetto: `scripts/check_offsite_backup_repo_plaintext.sh`) da copiare sul VPS come `/home/ubuntu/scripts/check_offsite_backup_repo_plaintext.sh`; verifica che nell’indice git del repo offsite non compaiano file `.db`/`.sql` tracciati; log: `/home/ubuntu/offsite_repo_check.log`; schedulazione tipica **settimanale** (crontab). In caso di **FAIL** (o directory non valida) lo script aggiorna un file di stato (`offsite_repo_check_status.json` nella cartella `data` dell’app sulla VPS) e **admin**/**supervisore** vedono un avviso nella pagina **💾 Backup** dell’applicazione. Email opzionale solo se configurato MTA/SMTP e `SEND_OFFSITE_ALERT_EMAIL=1` (vedi **`docs/BACKUP_CRON_VPS.md`**). Eventuali file storici `.db` eventualmente presenti nel repository da procedure legacy vanno valutati separatamente (non fanno parte del flusso attuale).

**Nota su job legacy (da disattivare nel crontab utente `ubuntu`):** sul VPS possono esistere script storici (`final_backup_system.sh`, `local_backup_only.sh`, `cleanup_backups.sh`) che creano copie **`.db` in chiaro** (e in alcuni casi le inviano su repository remoto) e puntano a path legacy (`/home/ubuntu/MiniApp/AI_Clinic/...`). Questi job **non devono** coesistere con il sistema GPG+registry (rischio duplicazioni, collisioni di schedule e copie non cifrate). La procedura di ripulizia e l’inventario completo delle schedulazioni VPS sono in **`docs/BACKUP_CRON_VPS.md`**.

**Backup dall’applicazione:**  
I backup creati dall’interfaccia (azione manuale) sono salvati in **`backups/`**, sempre **criptati** (AES/Fernet, estensione `.encrypted`), e registrati nella tabella **`backup_log`** (user_id, nome_file, dimensione, data_backup, tipo_backup, note).

**Tipi Backup (riferimento):**
- **Completo:** Tutti i dati del sistema (es. settimanale da server o on-demand da app)
- **Incrementale/Differenziale:** Come configurato a livello server (es. giornaliero)

**Conservazione (riferimento generico):** la retention effettiva dipende dal livello (VPS GPG vs backup applicativo AES/Fernet). Per il VPS, fare riferimento alla tabella sopra; per l’app, alla tabella `backup_log` e alla policy di retention configurata sul server.

**Ubicazione:**
- Locale: Server VPS (cartella `backups/` e/o copie di sistema)
- Remoto: repository Git dedicato (privato) con solo artefatti cifrati `.gpg` + registry JSONL, o altro backup cloud separato (EU), se configurato

**Script e documentazione:** Il progetto fornisce lo script **`scripts/backup_periodico.py`** per il backup periodico da cron lato applicazione (AES/Fernet + `backup_log`). Le istruzioni operative VPS (crontab, script, path sorgenti e checklist verifica) sono riportate in **`docs/BACKUP_CRON_VPS.md`**.

### 21.2 Disaster Recovery Plan

**Scenario 1: Perdita Database Locale**
- Ripristino da backup più recente
- Verifica integrità dati
- Notifica professionisti interessati
- Tempo ripristino: < 4 ore

**Scenario 2: Compromissione Server**
- Isolamento server compromesso
- Attivazione server di backup
- Ripristino dati da backup remoto
- Tempo ripristino: < 24 ore

**Scenario 3: Perdita Backup**
- Utilizzo backup remoto
- Verifica integrità
- Notifica professionisti
- Tempo ripristino: < 48 ore

### 21.3 Test Disaster Recovery

**Frequenza:** Semestrale  
**Procedura:**
- Simulazione scenario perdita dati
- Test ripristino da backup
- Verifica integrità dati ripristinati
- Documentazione risultati
- Aggiornamento procedure se necessario

---

## 22. ESERCIZIO DIRITTI INTERESSATI

### 22.1 Procedura Richiesta Diritti

**Ricezione Richiesta:**
- Richiesta scritta (email, raccomandata, form online)
- Verifica identità richiedente
- Registrazione richiesta

**Elaborazione:**
- Analisi richiesta e dati coinvolti
- Preparazione risposta
- Verifica completezza dati

**Risposta:**
- Entro 30 giorni (prorogabile a 60 in casi complessi)
- Formato richiesto (JSON, CSV, PDF)
- Gratuita (salvo richieste manifestamente infondate)

### 22.2 Diritto di Accesso - Procedura Dettagliata

1. **Ricezione Richiesta:**
   - Form: "Richiesta Accesso Dati Personali"
   - Verifica identità: documento identità

2. **Raccolta Dati:**
   - Query database per tutti i dati del partecipante alla ricerca
   - Colloqui, analisi, consensi informati, log accessi

3. **Preparazione Report:**
   - Formato strutturato (PDF o JSON)
   - Dati completi e aggiornati
   - Informazioni su finalità di ricerca e destinatari

4. **Invio Risposta:**
   - Email sicura o raccomandata
   - Documentazione invio

### 22.3 Diritto di Cancellazione - Procedura Dettagliata per Ricerca

1. **Verifica Ammissibilità:**
   - Controllo se dati sono già anonimizzati (possono essere conservati)
   - Verifica necessità dati per completamento ricerca
   - Verifica obblighi conservazione per pubblicazione risultati

2. **Cancellazione Parziale:**
   - Se dati necessari per ricerca: anonimizzazione immediata
   - Conservazione solo dati anonimizzati se necessari
   - Rimozione dati identificativi dal database attivo

3. **Cancellazione Completa:**
   - Solo se dati non necessari per ricerca e non anonimizzati
   - Cancellazione da database e backup
   - Documentazione cancellazione

4. **Comunicazione:**
   - Conferma cancellazione al partecipante
   - Informazione su dati conservati in forma anonimizzata (se necessari per ricerca)

### 22.4 Misure Tecniche - Integrazione Flussi Tecnici (Addendum v2.1)

*Integrazione Anagrafica Separata, Trascrizione Vocale e Portale Paziente.*

#### 22.4.1 Architettura a Database Disaccoppiati (Separazione Fisica)

Il sistema aNETomy adotta un'architettura a **"Due Teste"** per garantire la massima segregazione dei dati identificativi dai dati di ricerca.

- **Modulo Clinico (Research Core):** Gestisce le valutazioni SOAP e le analisi AI. Opera esclusivamente su identificativi alfanumerici (ID Paziente) privi di significato identificativo diretto.
- **Modulo Anagrafico (Legal & Admin):** Risiede in un database segregato (`anetomy_anagrafica.db`) accessibile solo tramite autenticazione separata. Contiene i dati necessari per obblighi di legge (Fatturazione, Contatti, Anagrafica fiscale).
- **Logica del Bridge:** Il collegamento tra i due moduli avviene tramite un "Bridge" unidirezionale. Il sistema clinico richiama il modulo anagrafico solo per finalità amministrative, senza mai importare nomi o codici fiscali all'interno dell'ambiente di analisi AI.

**Verifica log:** Nei log di sistema la **Sincronizzazione Bridge** non deve mai registrare in chiaro nomi o dati identificativi presenti nel database anagrafico; sono ammessi solo codice paziente (es. P-XXXXXX) e conteggi/statistiche.

#### 22.4.2 Flusso di Pseudonimizzazione Inversa (Privacy by Design)

Contrariamente ai sistemi gestionali classici, aNETomy implementa un flusso **"Research-First"**:

- **Fase 1 (Ricerca):** Il ricercatore inserisce i dati clinici nell'App Clinica. L'AI analizza i dati associandoli a un ID anonimo.
- **Fase 2 (Identificazione):** Solo se necessario per scopi extra-ricerca (es. emissione fattura), il ricercatore apre l'App Anagrafica tramite il Bridge, collegando l'identità al codice ID pre-esistente.

**Tutela:** Il dataset scientifico nasce e resta "pulito" da dati identificativi sin dal primo istante.

#### 22.4.3 Dettatura facoltativa della nota clinica — Google Cloud Speech-to-Text UE

La funzione è un ausilio alla compilazione del campo testuale da parte del **solo operatore**: non registra né trascrive continuativamente il colloquio del paziente. È un servizio opzionale, attivabile su scelta dell’utente e assoggettato a quota aggiuntiva. Digitazione e incolla restano sempre disponibili senza attivare il microfono.

**Flusso operativo obbligatorio:**

1. Il microfono è inattivo per impostazione predefinita e si attiva solo mediante comando esplicito **push-to-talk** dell’operatore.
2. La UI avvisa di non pronunciare nome, cognome, codice fiscale, indirizzi, recapiti o altri identificativi diretti.
3. L’operatore detta brevi segmenti di sintesi clinica; non viene acquisita intenzionalmente la voce del paziente.
4. Il backend, senza esporre credenziali al browser, invia il segmento a **Google Cloud Speech-to-Text** mediante progetto centralizzato intestato a Associazione The Anatomical Network e configurato per l’elaborazione UE.
5. Il testo restituito è sottoposto immediatamente all’algoritmo locale di anonimizzazione aNETomy prima della visualizzazione nel campo, della persistenza e di qualunque successivo invio a Gemini.
6. L’operatore verifica e conferma il testo anonimizzato prima del salvataggio.
7. Rilascio del pulsante, timeout o annullamento arrestano il microfono; i buffer temporanei sono eliminati e aNETomy non conserva file audio.

**Prerequisiti di attivazione:**

- Cloud Data Processing Addendum Google accettato e archiviato; Google indicato come responsabile o sub-responsabile secondo i ruoli applicabili;
- endpoint/multiregione UE verificato nel codice e nella configurazione, con evidenza conservata;
- data logging e programmi facoltativi di miglioramento disattivati;
- account di servizio con privilegi minimi, chiave custodita esclusivamente nel backend e rotazione delle credenziali;
- registro Art. 30, DPIA, informativa e accordi Art. 28 aggiornati;
- test che dimostrino assenza di salvataggio audio, arresto del microfono, anonimizzazione pre-persistenza e log privi di contenuto clinico;
- limiti di durata e consumo, audit tecnico e procedura di sospensione centralizzata.

**Dati e conservazione:** Google riceve il breve segmento audio sanitario prima che possa essere anonimizzato come testo. La minimizzazione deriva dalla dettatura riservata all’operatore, dal divieto di identificativi, dal push-to-talk e dalla brevità dei segmenti. aNETomy conserva esclusivamente il testo risultante dopo anonimizzazione e i metadati tecnici strettamente necessari; non conserva l’audio. Le affermazioni su mancata conservazione lato fornitore e localizzazione devono essere riesaminate periodicamente rispetto al prodotto e ai termini effettivamente utilizzati.

**Divieti:** non usare la Web Speech generica del browser, non registrare il colloquio, non lasciare il microfono in ascolto continuo, non salvare audio in Cloud Storage e non utilizzare ASR esterni non autorizzati.

#### 22.4.4 Portale Paziente e Accesso Temporaneo (Time-Limited Access) — Addendum C

Il sistema implementa il diritto di accesso dell'interessato (Art. 15 GDPR) tramite un portale dedicato con misure di sicurezza rinforzate:

- **Accesso a Tempo:** L'accesso del paziente ai propri documenti (referti, fatture) non è permanente. Avviene tramite Token univoci con scadenza temporale predefinita.
- **Minimizzazione dell'Esposizione:** Alla scadenza del termine, il link diventa inattivo, eliminando il rischio di accessi non autorizzati su canali di comunicazione non sicuri (es. vecchie email).
- **Segregazione Portale:** Il portale interagisce esclusivamente con il database anagrafico/documentale, restando isolato dal nucleo di ricerca AI.
- **Integrità documenti (Addendum C):** L'integrità dei documenti pubblicati sul Portale Paziente è garantita da sistemi di controllo che impediscono la modifica del referto una volta pubblicato dal ricercatore.

**Raccolta del consenso e firma elettronica da portale**

Il consenso può essere raccolto tramite il portale con firma elettronica tracciata su dispositivo. L’operatore predispone i consensi nella scheda del paziente e invia un link personale e temporaneo. Il paziente legge l’informativa, conferma le scelte e appone il segno grafico. Devono essere conservati versione e impronta del documento, scelte espresse, data/ora, evidenze di autenticazione e integrità e collegamento al codice paziente. Il valore probatorio va valutato in base al processo concretamente adottato; non qualificare automaticamente il segno grafico come firma digitale o equivalente in ogni caso alla firma autografa.

**Informativa unica e allineamento documenti (aggiornamento tecnico)**

- **Sorgente unica per l'informativa:** L'informativa privacy (Art. 13 GDPR) mostrata nel portale e nell'App Anagrafica è generata a partire dal **template ufficiale** `templates/pdf_legali/informativa_paziente.html`, lo stesso documento incluso nello zip *Documentazione_aNETomy_GDPR_Ricerca* (cartella *3_Documenti_per_il_Paziente*). Portale, app e documentazione condividono così un'unica sorgente.
- **Sezione Documenti nel portale:** il paziente può scaricare la copia PDF dell’informativa e delle scelte sottoscritte con firma elettronica. Il documento deve riportare versione, data/ora e identificativo di integrità.
- **Codice paziente non esposto al paziente:** Nel portale il **codice paziente (P-XXXXXX) non è mostrato** insieme ai dati anagrafici al paziente, per evitare tracce identificative incrociabili (privacy by design).
- **PDF "Copia consensi firmati":** Il PDF scaricabile dal portale o generato dall'operatore nell'App Anagrafica contiene: (1) in testata il **logo del professionista referente** (trasparenza preservata); (2) in **footer a sinistra** i dati del professionista (nome, cognome, struttura o testo personalizzato da profilo); (3) in footer a destra data di stampa e logo aNETomy; (4) **non contiene** nome e codice paziente nel corpo del documento, per evitare dati incrociabili.

---

## 23. MANUTENZIONE E AGGIORNAMENTI

### 23.1 Aggiornamenti Software

**Tipi Aggiornamenti:**
- **Sicurezza:** Patch critiche (immediate)
- **Funzionalità:** Aggiornamenti minori (mensili)
- **Major:** Versioni principali (semestrali)

**Procedura:**
- Test in ambiente di sviluppo
- Backup prima aggiornamento
- Applicazione aggiornamento
- Verifica funzionamento
- Rollback se problemi

**Notifica:**
- Professionisti informati con 48h preavviso
- Changelog aggiornamenti disponibile

### 23.2 Manutenzione Database

**Attività:**
- Ottimizzazione query
- Pulizia dati obsoleti (dopo periodo conservazione)
- Verifica integrità
- Compattazione database

**Frequenza:** Mensile

### 23.3 Review Sicurezza

**Attività:**
- Analisi log sicurezza
- Verifica configurazioni firewall
- Review accessi e permessi
- Test penetrazione (annuale)

**Frequenza:** Trimestrale

### 23.4 Aggiornamento Manuale Privacy

**Trigger Aggiornamento:**
- Nuove normative
- Cambiamenti significativi sistema
- Risultati audit
- Richieste Garante

**Procedura:**
- Revisione manuale
- Aggiornamento sezioni interessate
- Incremento versione
- Notifica professionisti
- Richiesta nuovo consenso se necessario

**Frequenza:** Annuale o su necessità

---

## 24. CLAUSOLA DI MANLEVA E RESPONSABILITÀ DELL'UTENTE

### 24.1 Responsabilità Configurazione Data Residency

Il Titolare (Medico) riconosce che la **conformità GDPR riguardo alla localizzazione geografica dei dati nel Cloud (Data Residency)** dipende dalla corretta configurazione del proprio account Google Cloud.

**Obblighi del Titolare:**
- Il Medico è responsabile di configurare correttamente il proprio account Google Cloud secondo le istruzioni fornite nella **"Guida Configurazione Google Cloud GDPR"** (`GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md`).
- Deve attivare manualmente:
  - **Data Residency → Regione EU** (europe-west3 o europe-west4) - **OBBLIGATORIO**
  - **Enterprise Privacy Mode** (se disponibile per il tipo di account)
  - **Data Opt-out** (per evitare uso dati per training)

**Supporto dell'Associazione:**
- L'Associazione fornisce le **istruzioni tecniche complete** e il **software di anonimizzazione local-first**.
- L'Associazione fornisce **reminder automatici** all'avvio del sistema per ricordare la configurazione necessaria.
- L'Associazione **non può configurare direttamente** l'account Google Cloud del Medico (limitazione tecnica Google).

**Limitazione di Responsabilità:**
- L'Associazione **non potrà essere ritenuta responsabile** per elaborazioni avvenute fuori dai confini UE qualora il Medico utilizzi una configurazione cloud diversa da quella indicata nella "Guida Configurazione Google Cloud".
- L'Associazione non può verificare o forzare via codice la configurazione Data Residency del Medico (limitazione SDK Google).
- La responsabilità per la conformità GDPR della configurazione cloud è del **Titolare del Trattamento (Medico)**.

### 24.2 Mitigazione Rischi

**Anonimizzazione Local-First:**
- Anche in caso di configurazione errata Data Residency, i dati inviati sono già **de-identificati** grazie all'anonimizzazione local-first sulla VPS OVH situata a Roubaix, Francia (Unione Europea).
- I dati anonimizzati non sono collegabili a persone fisiche, riducendo significativamente i rischi di violazione privacy.

**Raccomandazioni:**
- Il Medico è fortemente raccomandato a seguire la Guida Tecnica per garantire conformità GDPR completa.
- La configurazione Data Residency EU elimina complicazioni Privacy Shield/SCC e garantisce che i dati rimangano nello Spazio Economico Europeo.

### 24.3 Divieto di Utilizzo AI Esterne con IP aNETomy

L'Utente (Medico/Supervisore) si impegna a **non utilizzare** servizi di AI esterni (ChatGPT, Copilot, Claude, etc.) con:

1. **Codice sorgente** della piattaforma aNETomy
2. **Algoritmi proprietari** (anonimizzazione, complexity score, network anatomico)
3. **Dati anonimizzati** di pazienti
4. **Prompt engineering** e system instructions
5. **Apprendimenti AI** del sistema

**Eccezioni consentite:**
- Codice generico non specifico di aNETomy
- Documentazione tecnica generale
- Testi amministrativi/comunicativi

**Violazione:** Costituisce violazione grave del contratto e dell'NDA, con penali come specificato negli accordi sottoscritti.

---

## 25. PROTEZIONE DELLA PROPRIETÀ INTELLETTUALE

### 25.1 Asset Tecnologici Protetti

I seguenti componenti del sistema aNETomy Clinic AI sono protetti come **Segreto Industriale** e/o sono **suscettibili di brevettazione**:

1. **Algoritmo PrivacyAnonymizer:** Sistema di anonimizzazione local-first
2. **Complexity Score Algorithm:** Algoritmo di pesatura multi-parametrico
3. **Anatomical Network Model:** Modellazione grafo-based delle interconnessioni anatomiche
4. **Sistema di Apprendimento Adattivo:** Feedback loop con approvazione supervisionata

### 25.2 Obblighi di Riservatezza

Tutti gli utenti, indipendentemente dal ruolo, si impegnano a:
- Non tentare reverse engineering degli algoritmi
- Non divulgare architettura o logiche di funzionamento
- Firmare NDA specifico per attività di co-sviluppo
- Non utilizzare AI esterne (ChatGPT, Copilot) con codice/algoritmi proprietari

### 25.3 Proprietà dei Feedback

Tutti i feedback, suggerimenti e miglioramenti forniti dagli utenti diventano **proprietà di Associazione The Anatomical Network** senza diritto a compenso o attribuzione.

---

## ALLEGATI

### Allegato A: Mappa Processi Trattamento Dati

[Diagramma flussi trattamento dati]

### Allegato B: Elenco Incaricati del Trattamento

[Tabella con nome, ruolo, data nomina, formazione privacy]

### Allegato C: Modelli Informativa e Consenso

- Informativa Estesa Art. 13 GDPR
- Modulo Consenso Specifico Art. 9 GDPR

### Allegato D: Contratti e Nomine

- Nomina Responsabile del Trattamento (Art. 28 GDPR)
- Integrazione Registro Trattamenti

### Allegato E: Log e Report Audit

[Esempi log accessi, audit API, report conformità]

---

# PARTE V - VERIFICA TECNICA E CONFORMITÀ IMPLEMENTATA

## 26. CONFERMA TECNICA PRIVACY GDPR

**Data:** 9 Gennaio 2026  
**Versione:** 1.0  
**Stato:** ✅ Verificato nel Codice

### 26.1 ✅ BYOK: separazione API Key / risposta AI (cfr. §14.2)

#### **Conferma Tecnica:**

**API Key (modello BYOK):**
- ✅ **L’API Key è usata per autenticare le chiamate** all’API Google del titolare/configuratore
- ✅ **L’API Key NON viene salvata insieme alle righe di analisi** (`analisi`, ecc.) — vedi **§14.2** per il chiarimento: la chiave resta nel **profilo utente** (`utenti`, campo dedicato, codifica/cifratura lato app) per **riuso operativo**, separata dal **payload clinico** salvato nelle tabelle di analisi
- ✅ **Ogni operatore** ha la propria chiave nel proprio profilo (BYOK)

**Contenuto Risposta:**
- ⚠️ **La risposta AI viene salvata nel database in formato leggibile** (JSON)
- ⚠️ **Il contenuto della risposta è salvato** nei campi:
  - `analisi_soap` (TEXT, formato JSON) - contiene l'analisi SOAP completa (Soggettivo, Oggettivo, Analisi, Piano)
  - `codici_icd` (TEXT, formato JSON) - contiene i codici ICD-11 per disfunzioni somatiche
  - `complexity_score` (se implementato) - contiene il punteggio di complessità calcolato
- ⚠️ **Il contenuto è leggibile** da chi ha accesso al database

**Dettagli Implementazione:**

```python
# File: models/analisi.py, linea 22-23
analisi_soap_json = json.dumps(analisi_soap) if analisi_soap else None
codici_icd_json = json.dumps(codici_icd) if codici_icd else None

# Salvataggio nel database (linea 44-48)
cursor.execute('''
    INSERT INTO analisi (paziente_id, colloquio_id, analisi_soap, codici_icd, ...)
    VALUES (?, ?, ?, ?, ...)
''', (paziente_id, colloquio_id, analisi_soap_json, codici_icd_json, ...))
```

**Conclusione:**
- ✅ **API Key**: Persistenza solo nel profilo utente per BYOK; **nessun** campo `analisi` o `colloqui` che contenga la chiave
- ⚠️ **Risposta**: Salvata in formato leggibile nel database (necessario per funzionalità cliniche)
- ✅ **Separazione logica**: tabelle e flussi distinti (`utenti` vs `analisi`), cfr. **§14.2**

---

### 26.2 ⚠️ Enforcement della Regione: Endpoint EU Forzato

#### **Stato Attuale:**

**❌ NON IMPLEMENTATO** - Il codice attuale NON forza l'endpoint EU.

**Implementazione Attuale:**

```python
# File: services/gemini_service.py, linea 303
genai.configure(api_key=api_key)

# File: services/gemini_service.py, linea 313-316
model = genai.GenerativeModel(
    model_name=modello_compatibile,
    generation_config=generation_config
)
```

**Problema:**
- Il codice usa `genai.configure(api_key=api_key)` senza specificare endpoint o regione
- Non c'è enforcement che forza l'uso di endpoint EU (`europe-west3-aiplatform.googleapis.com` o `europe-west4-aiplatform.googleapis.com`)
- Se il medico configura male Google Cloud Console, il software NON lo blocca

**Soluzione Necessaria:**

Per forzare l'endpoint EU, è necessario modificare il codice per specificare esplicitamente l'endpoint:

```python
# Esempio di implementazione (DA IMPLEMENTARE)
import google.generativeai as genai

# Forza endpoint EU
genai.configure(
    api_key=api_key,
    transport='rest',  # Usa REST API
    client_options={
        'api_endpoint': 'https://europe-west3-aiplatform.googleapis.com'  # Endpoint EU
    }
)
```

**Nota**: L'SDK `google-generativeai` potrebbe non supportare direttamente la specifica dell'endpoint. In tal caso, potrebbe essere necessario:
1. Usare l'API REST diretta invece dell'SDK
2. Verificare la configurazione Google Cloud Console del medico
3. Implementare un controllo pre-chiamata che verifica la regione configurata

**Conclusione:**
- ❌ **NON implementato**: Il codice attuale NON forza l'endpoint EU
- ⚠️ **Rischio**: Se il medico configura male Google Cloud Console, i dati potrebbero andare a endpoint non-EU
- ✅ **Mitigazione**: L'anonimizzazione locale protegge comunque i dati

---

### 26.3 ✅ Sanitizzazione Pre-Invio: Anonimizzazione Locale

#### **Conferma Tecnica:**

**✅ IMPLEMENTATO CORRETTAMENTE** - L'anonimizzazione viene eseguita **PRIMA** dell'invio API, sulla VPS OVH.

**Flusso Implementato:**

```python
# File: services/gemini_service.py, linea 137-179

def analizza_con_gemini_intelligente(self, testo_colloquio, paziente_id, api_key, ...):
    # Step 1: Verifica Consenso GDPR (linea 152-157)
    if not self.consent_manager.verifica_consenso_ai(...):
        return {}, [], 0.0
    
    # Step 2: Recupera data colloquio per calcolo preciso (linea 159-174)
    data_riferimento = ...  # Dal database
    
    # Step 3: ANONIMIZZAZIONE LOCALE (linea 176-179) ⭐ PRIMA DELL'INVIO
    testo_anonimizzato, substitutions = self.anonymizer.anonymize_text(
        testo_colloquio, paziente_id, data_riferimento=data_riferimento
    )
    
    # Step 4: Solo DOPO l'anonimizzazione, invia a Google (linea 322)
    response = model.generate_content(prompt_con_system)  # Usa testo_anonimizzato
```

**Dettagli Anonimizzazione:**

```python
# File: core/privacy_anonymizer.py, linea 126-193

def anonymize_text(self, text: str, paziente_id: Optional[str] = None, 
                  data_riferimento: Optional[datetime] = None) -> Tuple[str, Dict]:
    """
    Anonimizza un testo rimuovendo tutte le PII
    Eseguito LOCALMENTE sulla VPS OVH PRIMA dell'invio API
    """
    # 1. Sostituisci email
    # 2. Sostituisci codice fiscale
    # 3. Sostituisci indirizzi
    # 4. Sostituisci telefoni
    # 5. Sanifica date esatte (converti in riferimenti relativi)
    # 6. Sostituisci età esplicita con range
    # 7. Sostituisci riferimenti aziendali
    # 8. Sostituisci nomi propri
    return anonymized_text, substitutions
```

**Conferma Critica per Brevetto:**

✅ **L'anonimizzazione viene eseguita LOCALMENTE sulla VPS OVH**  
✅ **L'anonimizzazione avviene PRIMA che il pacchetto dati venga spedito**  
✅ **Solo il testo anonimizzato viene inviato usando l'API Key del medico**  
✅ **Il testo originale con PII NON lascia mai la VPS OVH**

**Prova Tecnica:**

1. **Ordine di esecuzione** (verificato nel codice):
   - Linea 177: `testo_anonimizzato, substitutions = self.anonymizer.anonymize_text(...)`
   - Linea 322: `response = model.generate_content(prompt_con_system)` ← Usa `testo_anonimizzato`

2. **Dove viene eseguita**:
   - Il codice Python gira sulla VPS OVH
   - `PrivacyAnonymizer.anonymize_text()` viene eseguito in memoria sulla VPS
   - Il testo anonimizzato viene poi inviato via HTTPS a Google

3. **Separazione dati**:
   - Testo originale: Rimane nel database locale (`colloqui.testo_colloquio`)
   - Testo anonimizzato: Viene inviato a Google (non salvato separatamente)
   - Risposta AI: Viene salvata nel database locale (`analisi.analisi_soap`)

**Conclusione:**
- ✅ **Confermato**: Anonimizzazione locale sulla VPS OVH PRIMA dell'invio
- ✅ **Confermato**: Testo originale con PII NON lascia mai la VPS
- ✅ **Confermato**: Solo testo de-identificato viene inviato a Google
- ✅ **Punto chiave per brevetto**: ✅ VERIFICATO

---

## 27. DOCUMENTAZIONE TECNICA DI RIFERIMENTO

### 27.0 Coerenza affermazioni privacy ↔ codice

La **matrice di tracciabilità** (cosa promette il Manuale vs dove sta nel repository) è mantenuta in **`docs/CODE_PRIVACY_COHERENCE.md`** e va aggiornata quando si modificano flussi GDPR o testi normativi.

### 27.1 Documentazione di Riferimento

- **`GERARCHIA_UTENTI_E_PERMESSI.md`** – Descrizione completa dei ruoli applicativi (Admin, Supervisore, Operatore), sottoruoli e permessi su utenti, pazienti, analisi, backup e apprendimenti AI. Riferimento per la Sezione 10 (Multi-Tenancy e isolamento dati) e per la verifica della conformità degli accessi al principio di minimizzazione.
- **`docs/ARCHITETTURA_APP_ANAGRAFICA.md`** – Architettura App Anagrafica collegata: separazione database clinico/anagrafico, collegamento tramite codice paziente, allineamento permessi referente/autorizzato, code TS/FSE e percorsi archiviazione ricevute. Riferimento per le Sezioni **8.4** e **8.4.1**.
- **`PRESENTAZIONE_FLUSSO_DATI_REVISIONE_TECNICA.md`** – Presentazione dell’organizzazione del flusso dei dati (soggetti GDPR, ruoli piattaforma, flusso end-to-end, tabelle principali, controlli di accesso). Utilizzabile in sede di revisione tecnica del presente manuale.

### 27.2 File Verificati

I seguenti file del codice sorgente sono stati verificati per la conformità GDPR (elenco vivo; dettaglio in **`docs/CODE_PRIVACY_COHERENCE.md`**):

1. **`services/gemini_service.py`** — Chiamate API Google Gemini e gate consenso Fase 2
2. **`core/privacy_anonymizer.py`** — Anonimizzazione, `ConsentManager`, `AuditLogger`
3. **`core/ai_consent_gate.py`** — Gate consenso unificato per altri flussi Streamlit (es. Vision)
4. **`models/analisi.py`** — Persistenza analisi AI (separazione rispetto alla chiave segreta)
5. **`core/auth.py`** — Autenticazione; **crittografia Fernet** dell’API key in `utenti`
6. **`ui/pages.py`** — Checkbox consenso clinica; human-in-the-loop (contesto UI)
7. **`ui/dashboard.py`** — Estrazione Gemini Vision (referti / ematochimici) con gate consenso
8. **`reingegnerizzazione_v2/ui/analysis_prechecks.py`** — Precondizioni salva+analizza
9. **`models/anagrafica.py`** / **`ui/pages_anagrafica.py`** — App Anagrafica (Sez. 8.4.1)
10. **`services/anagrafica_bridge.py`** — Bridge Clinica ↔ Anagrafica

### 27.3 Riepilogo Tecnico Conformità

| Punto | Stato | Dettaglio |
|-------|-------|-----------|
| **BYOK / separazione API Key** | ✅ **Confermato** | Chiave in `utenti` (Fernet); risposta in `analisi` / JSON clinico; cfr. **§14.2** e **`docs/CODE_PRIVACY_COHERENCE.md`** |
| **Zero-Persistence Risposta** | ⚠️ **Parziale** | Risposta salvata in formato leggibile (necessario per funzionalità cliniche) |
| **Enforcement Regione EU** | ❌ **NON Implementato** | Codice NON forza endpoint EU, dipende da configurazione Google Cloud Console |
| **Sanitizzazione Pre-Invio** | ✅ **Confermato** | Anonimizzazione locale sulla VPS OVH PRIMA dell'invio API |
| **Human-in-the-Loop** | ✅ **Implementato** | Validazione obbligatoria professionista con controllo software |

### 27.4 Raccomandazioni Tecniche Prioritarie

1. **Implementare Enforcement Regione EU (Priorità Alta)**
   - Modificare `services/gemini_service.py` per forzare endpoint EU
   - Verificare supporto SDK `google-generativeai` per specifica endpoint
   - Se non supportato, considerare API REST diretta o controllo pre-chiamata

2. **Documentare Separazione API Key e Risposta**
   - Aggiungere commenti nel codice che chiariscono la separazione
   - Documentare che API Key e risposta sono in tabelle separate
   - Specificare che l'API Key NON viene mai salvata insieme alla risposta

3. **Considerare Crittografia Risposta (Opzionale)**
   - Se necessario per conformità, considerare crittografia della risposta nel database
   - Usare chiavi di crittografia per utente
   - Decrittare solo quando necessario per visualizzazione

---

## 28. REVISIONI E AGGIORNAMENTI TECNICI

### 28.1 Ciclo di Revisione Tecnica

**Frequenza:** Trimestrale o in caso di modifiche significative al codice

**Processo:**
1. **Audit Codice:** Revisione file sorgente per verificare conformità
2. **Test Sicurezza:** Penetration test e verifica anonimizzazione
3. **Aggiornamento Documentazione:** Modifica manuale in base a risultati audit
4. **Training Team:** Aggiornamento sviluppatori su requisiti privacy

### 28.2 Log delle Revisioni

| Data | Versione | Modifiche | Verificato da |
|------|----------|-----------|---------------|
| Gennaio 2025 | 1.0 | Verifica tecnica iniziale | Analisi codice sorgente |
| 9 Gennaio 2026 | 1.3 | Integrazione verifica tecnica nel manuale | Sviluppatori aNETomy |
| Marzo 2026 | 2.1 | Sez. 22.4.4: informativa da template unico, sezione Documenti portale, codice paziente non esposto, PDF copia consensi (logo/footer/dati professionista) | Aggiornamento documentazione |
| Marzo 2026 | 2.2 | **§ 8.4.1** nuovo: Sistema TS, Sistema FSE, documenti di incasso, archiviazione ricevute, opposizione TS (D.M. 31/07/2015); tabella fase 8 § 8.5.1 aggiornata; informativa paziente sez. 4: nota su trattamenti distinti (studio/professionista); Guida sintetica v2.1 | Allineamento a funzioni App Anagrafica |
| Aprile 2026 | 2.3 | Allineamento documentazione a **backup VPS** cifrati GPG con audit trail JSONL (path sorgenti reali DB + registry SHA256); aggiornamento flusso portale consensi (fallback selezione finalità se nulla predisposto) | Verifica operativa VPS + allineamento manuale |
| Aprile 2026 | 2.3 | Addendum §21.1: backup **offsite** su repository Git privato (solo `.gpg` + `backup_registry.jsonl`); script `offsite_push_gpg.sh`, log `offsite_push_gpg.log` | Verifica operativa VPS |
| Aprile 2026 | 2.3 | Addendum §21.1: controllo periodico repo offsite (`check_offsite_backup_repo_plaintext.sh`, log `offsite_repo_check.log`) | Documentazione + script in repository |
| Aprile 2026 | 2.3 | §21.1 / `docs/BACKUP_CRON_VPS.md`: allerta email su FAIL del check offsite (`ALERT_EMAIL` predefinito `osteodan@gmail.com`); istruzioni SMTP (msmtp/mailutils) | Documentazione + script in repository |
| Aprile 2026 | 2.3 | Check offsite: allerta in **UI** (pagina Backup admin/supervisore) da `offsite_repo_check_status.json`; email resa opzionale (`SEND_OFFSITE_ALERT_EMAIL`) | Documentazione + script in repository |
| Aprile 2026 | 2.3 | **`GUIDA_SINTETICA_GDPR_ANETOMY.md` v2.3:** allineamento sintesi a Manuale v2.3 (§21 backup/offsite/controllo repo); export HTML rigenerati | Chiusura allineamento documentazione GDPR |
| Aprile 2026 | 2.3 | §19.1: evidenza informatica `consensi_pazienti` allineata al consenso Fase 2 in App Clinica; implementazione in `PazienteModel` | Audit trail consenso pre-AI |
| Aprile 2026 | 2.3 | **`docs/AUDIT_READINESS.md`:** checklist pre-audit (documentazione, query SQL, VPS, ruolo admin); pacchetto zip GDPR `docs/Documentazione_GDPR_export_*.zip` | Preparazione evidenze audit |
| Maggio 2026 | 2.5 | **§19.0** nuovo: ruolo IA come ETL cognitivo (parsing NL → struttura/JSON); statistica deterministica interna; **§19.3** rinominata/integrata (*validazione dati estratti*); SOP-002 aggiornata (estratto post-analisi); implementazione UI avviso propagazione PTF + expander validazione in `dashboard.py`; allineamento `docs/CODE_PRIVACY_COHERENCE.md` e `GUIDA_SINTETICA` v2.5 | Allineamento governance AI |
| Maggio 2026 | 2.5 | **(Storico)** §19.3: gate pre-persistenza in Nuovo Colloquio (`KEY_ANALISI_ESTRAZIONE_DA_VALIDARE`) — **rimosso** nella revisione immediatamente successiva (riga sotto); documentazione di supporto aggiornata in quel ciclo | Sostituito da persistenza immediata + SOP-003 in dashboard |
| Maggio 2026 | 2.5 | **§19.3** revisione flusso: rimosso gate pre-persistenza in Nuovo Colloquio; persistenza immediata `analisi` (`_persisti_analisi_post_ai_e_finalizza`); SOP-003 sulla **dashboard** (validazione cartella); doc `MAPPING_AI_UI.md`, `CODE_PRIVACY_COHERENCE.md`, tutorial home | Opzione A — UX referto |
| Maggio 2026 | 2.5 | **Pulizia codice:** rimosso da `ui/dashboard.py` blocco morto «Storico completo / storico colloqui» (mai collegato al menu), che conteneva un vecchio **Analizza ora** senza gate; documentazione privacy riallineata | Coerenza codice ↔ GDPR interno |

### 28.3 Prossimi Step Tecnici

1. **Q1 2026:** Implementazione enforcement regione EU
2. **Q2 2026:** Review codice per miglioramenti crittografia
3. **Q3 2026:** Audit di sicurezza completo
4. **Q4 2026:** Aggiornamento DPIA in base a nuove linee guida

---

## ALLEGATI

### Allegato A: Mappa Processi Trattamento Dati

[Diagramma flussi trattamento dati]

### Allegato B: Elenco Incaricati del Trattamento

[Tabella con nome, ruolo, data nomina, formazione privacy]

### Allegato C: Modelli Informativa e Consenso

- Informativa Estesa Art. 13 GDPR
- Modulo Consenso Specifico Art. 9 GDPR

### Allegato D: Contratti e Nomine

- Nomina Responsabile del Trattamento (Art. 28 GDPR)
- Integrazione Registro Trattamenti

### Allegato E: Log e Report Audit

[Esempi log accessi, audit API, report conformità]

---

**Fine Manuale**

**Versione:** 2.0 - Adattato per Progetto di Ricerca  
**Data:** Gennaio 2026  
**Prossima Review:** Gennaio 2027

**Approvazione:**
- Titolare del Trattamento: _________________ Data: ____
- Responsabile del Trattamento: _________________ Data: ____
- Amministratore di Sistema: _________________ Data: ____

