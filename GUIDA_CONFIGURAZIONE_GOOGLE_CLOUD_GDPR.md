# 🔒 Guida: Configurazione Google Cloud Console per GDPR (Opzionale)

## 📋 Introduzione

Questa guida spiega come configurare **Google Cloud Console** per aggiungere un **livello aggiuntivo di protezione** all'applicazione aNETomy Clinic AI.

### ✅ IMPORTANTE: Conformità GDPR già Garantita

**L'applicazione è già GDPR-compliant** anche senza questa configurazione grazie all'**anonimizzazione local-first** implementata nel codice.

Questa configurazione è **OPZIONALE** e aggiunge un livello aggiuntivo di protezione a livello di infrastruttura Google Cloud.

### 🛡️ Protezione Principale (Già Attiva - GDPR-Compliant)

L'applicazione ha già implementato le seguenti protezioni che garantiscono la conformità GDPR:

- ✅ **Anonimizzazione local-first automatica** (PROTEZIONE PRINCIPALE)
  - I dati vengono de-identificati sulla VPS OVH Roubaix, Francia - UE **PRIMA dell'invio**
  - Algoritmo proprietario PrivacyAnonymizer rimuove completamente tutti i PII (Personally Identifiable Information)
  - Il testo originale con dati identificativi **NON lascia mai la VPS OVH**
  - Solo il testo anonimizzato viene inviato a Google Gemini API
  - **Conformità GDPR garantita** perché i dati inviati sono de-identificati e non collegabili a persone fisiche

- ✅ **Modello BYOK (Bring Your Own Key)**: Ogni ricercatore/fisioterapista utilizza la propria API Key di Google Cloud
- ✅ **Verifica consensi GDPR**: Richiede consenso esplicito prima di elaborare (verificato automaticamente)
- ✅ **Audit log**: Registra le chiamate senza salvare contenuti (solo metadati)
- ✅ **System instructions privacy**: Istruzioni all'AI configurate nel codice per non memorizzare dati identificativi
- ✅ **Validazione human-in-the-loop (SOP-003)**: obbligo di convalida ricercatore/fisioterapista in **dashboard** dopo persistenza dell’analisi (non più gate pre-salvataggio in Nuovo Colloquio)

### 🔧 Configurazione Opzionale (Livello Aggiuntivo)

Questa guida spiega come configurare **opzionalmente** le seguenti impostazioni su Google Cloud Console per aggiungere un ulteriore livello di protezione:

- 🔹 **Enterprise Privacy Mode** (disabilita logging e training automatico su Google)
- 🔹 **Data Residency EU** (garantisce che i dati anonimizzati rimangano in Europa)

**Nota tecnica**: L'applicazione utilizza l'API REST di Google Gemini (`google.generativeai`) tramite API Key. Le impostazioni di privacy e data residency vengono configurate a livello di progetto Google Cloud attraverso Vertex AI o le impostazioni del progetto.

### ⚠️ Quando Configurare (Opzionale)

- **Chi deve farlo**: Solo il **proprietario/admin dell'account Google Cloud** o chi ha accesso amministrativo al progetto
- **Quando farlo**: **OPZIONALMENTE**, se si desidera aggiungere un livello aggiuntivo di protezione
- **Cosa fa**: Configura le impostazioni di privacy a livello di progetto Google Cloud
- **Effetto**: Dopo la configurazione, **TUTTI gli operatori** beneficiano automaticamente delle protezioni aggiuntive

---

## 📝 Prerequisiti

Prima di iniziare, assicurati di avere:

1. ✅ **Account Google Cloud** attivo
2. ✅ **Progetto Google Cloud** creato (quello usato per l'API Key di Gemini)
3. ✅ **Permessi amministrativi** sul progetto (ruolo: Owner o Editor con permessi Vertex AI / Generative AI)
4. ✅ **API Key di Google Gemini** già configurata nell'applicazione (modello BYOK - Bring Your Own Key)
5. ✅ **Accesso a Google Cloud Console**: https://console.cloud.google.com/

**Nota sul modello BYOK**: L'applicazione utilizza un modello "Bring Your Own Key" (BYOK) dove ogni ricercatore/fisioterapista utilizza la propria API Key di Google Cloud. La configurazione descritta in questa guida deve essere eseguita sul progetto Google Cloud personale del ricercatore.

---

## 🚀 Procedura Passo-Passo

### Passo 1: Accedi a Google Cloud Console

1. Apri il browser e vai a: **https://console.cloud.google.com/**
2. Effettua il login con l'account Google associato al progetto
3. Seleziona il **progetto corretto** dal menu a tendina in alto (quello dove hai creato l'API Key di Gemini)

   ```
   [Menu Progetto] → Seleziona il progetto corretto
   ```

### Passo 2: Vai alle Impostazioni Vertex AI / Generative AI

**⚠️ NOTA TECNICA IMPORTANTE**: 

L'applicazione utilizza l'API REST di Google Gemini (`google.generativeai`) tramite API Key. 

**Limitazione tecnica**: L'SDK `google-generativeai` **NON supporta** la specifica diretta dell'endpoint/regione EU nel codice. Pertanto, le impostazioni di privacy e data residency **DEVONO essere configurate manualmente** su Google Cloud Console.

**Due possibili percorsi di configurazione:**

1. **Vertex AI Settings** (se disponibile): Le impostazioni di Vertex AI possono influenzare anche l'API REST di Gemini se configurate a livello di progetto
2. **APIs & Services** → **Generative AI API** → **Settings**: Impostazioni specifiche per l'API REST di Gemini

**Raccomandazione**: Configurare entrambi i percorsi se disponibili per massima sicurezza.

1. Nel menu laterale sinistro, cerca **"Vertex AI"** o **"Generative AI"** (se non lo vedi, usa la barra di ricerca in alto)
2. Clicca su **"Vertex AI"** o **"Generative AI"**
3. Nel menu laterale, vai a:
   ```
   Vertex AI → Settings → Data & Privacy
   ```
   
   **Percorso alternativo (se Vertex AI non è visibile):**
   - Prova: **APIs & Services** → **Vertex AI API** → **Settings** → **Data & Privacy**
   - Oppure: **IAM & Admin** → **Settings** → cerca "Data Residency" o "Privacy"
   
   **Percorso completo:**
   - Vertex AI / Generative AI (menu principale)
   - Settings (sottomenu)
   - Data & Privacy (sezione)

### Passo 3: Configura Enterprise Privacy Mode

1. Nella pagina **"Data & Privacy"**, cerca la sezione **"Enterprise Privacy Mode"** o **"Privacy Settings"**
2. Se disponibile, vedrai un'interruttore o un pulsante per abilitarlo
3. **Abilita Enterprise Privacy Mode**:
   - ✅ Questo disabilita il logging automatico delle richieste
   - ✅ Questo disabilita l'uso dei dati per addestramento globale
   - ✅ I dati NON vengono usati per migliorare i modelli Google

   **Nota**: Se non vedi questa opzione, potrebbe non essere disponibile per il tuo tipo di account. In tal caso, passa al Passo 4.

### Passo 4: Configura Data Residency (Regione EU)

⚠️ **IMPORTANTE**: Questo è il passo più critico per la conformità GDPR.

1. Nella stessa pagina **"Data & Privacy"**, cerca la sezione **"Data Residency"** o **"Data Location"**
2. Seleziona **"Europe"** o **"EU"** come regione
3. Scegli una delle seguenti regioni:
   - **`europe-west3`** (Francoforte, Germania) - **CONSIGLIATO**
   - **`europe-west4`** (Paesi Bassi) - Alternativa valida
   
   **Perché è importante:**
   - Garantisce che i dati rimangano nello Spazio Economico Europeo (SEE)
   - Facilita la conformità GDPR (Art. 44-49)
   - Riduce complessità per trasferimenti dati extra-UE

4. **Salva** le impostazioni

### Passo 5: Verifica Data Retention Policies

1. Nella sezione **"Data Retention"** o **"Retention Policies"**, verifica:
   - ✅ I dati vengono conservati solo per il periodo necessario
   - ✅ Non ci sono policy di conservazione eccessivamente lunghe
   - ✅ Le policy sono conformi al GDPR

2. Se possibile, configura la conservazione minima (Google conserva comunque per 55 giorni per monitoraggio abusi, ma questo è minimo)

### Passo 6: Verifica Data Opt-out

1. Cerca la sezione **"Data Opt-out"** o **"Training Data Opt-out"**
2. Assicurati che sia **attivo/enabled**
3. Questo garantisce che i dati NON vengano usati per addestrare modelli globali

### Passo 7: Salva e Verifica

1. Clicca su **"Save"** o **"Salva"** per applicare tutte le modifiche
2. Attendi la conferma che le modifiche sono state applicate
3. **Verifica** che tutte le impostazioni siano corrette:
   - ✅ Enterprise Privacy Mode: **Enabled** (se disponibile)
   - ✅ Data Residency: **Europe (europe-west3 o europe-west4)**
   - ✅ Data Opt-out: **Enabled**
   - ✅ Data Retention: **Configurato correttamente**

---

## 🔗 Link Diretti

Per accedere direttamente alla pagina di configurazione:

**Link diretto Data & Privacy (Vertex AI):**
```
https://console.cloud.google.com/vertex-ai/settings/data-privacy
```

**Link diretto Vertex AI Dashboard:**
```
https://console.cloud.google.com/vertex-ai
```

**Link alternativo (APIs & Services):**
```
https://console.cloud.google.com/apis/dashboard
```

**Nota**: Se il link Vertex AI non funziona, prova ad accedere tramite **APIs & Services** e cerca "Vertex AI API" o "Generative AI API" nelle impostazioni.

**Link diretto Google Cloud Console:**
```
https://console.cloud.google.com/
```

---

## ✅ Verifica della Configurazione

Dopo aver completato la configurazione, verifica che tutto sia corretto:

### Checklist Verifica

- [ ] Enterprise Privacy Mode abilitato (se disponibile)
- [ ] Data Residency configurato su **Europe (europe-west3 o europe-west4)**
- [ ] Data Opt-out attivo
- [ ] Data Retention policies verificate
- [ ] Modifiche salvate con successo

### Come Verificare

1. Torna alla pagina **Vertex AI → Settings → Data & Privacy**
2. Controlla che tutte le impostazioni siano come configurate
3. Se tutto è corretto, la configurazione è completata ✅

---

## ⚠️ Limitazioni e Note Importanti

### Limitazioni Google

1. **Conservazione 55 giorni**: Google conserva comunque i dati per **55 giorni** per monitoraggio abusi (policy Google, non modificabile)
2. **Dati disconnessi**: I dati vengono disconnessi dall'account prima di revisione umana
3. **Non usati per training**: I dati NON vengono usati per addestramento senza consenso esplicito (policy Google)

### Misure di Mitigazione già Implementate

L'applicazione ha già implementato misure di protezione:

- ✅ **Anonimizzazione local-first**: I dati vengono de-identificati PRIMA dell'invio a Google, eseguita sulla VPS OVH situata a Roubaix, Francia (UE) mediante algoritmo proprietario PrivacyAnonymizer
- ✅ **Modello BYOK (Bring Your Own Key)**: Il ricercatore/fisioterapista utilizza la propria API Key di Google Cloud, garantendo separazione delle responsabilità
- ✅ **System instructions**: L'AI riceve istruzioni per non memorizzare dati identificativi (configurate nel codice)
- ✅ **Audit log**: Registra le chiamate senza salvare contenuti (solo metadati)
- ✅ **Consenso esplicito**: Richiede consenso GDPR prima di elaborare (verificato automaticamente)
- ✅ **Validazione human-in-the-loop (SOP-003)**: obbligo di convalida ricercatore/fisioterapista in **dashboard** dopo persistenza dell’analisi (non più gate pre-salvataggio in Nuovo Colloquio)

### Conformità GDPR

**✅ CONFORMITÀ GDPR GARANTITA**: L'applicazione è già GDPR-compliant anche senza configurazione Google Cloud Console perché:

1. **Anonimizzazione Local-First (Protezione Principale)**:
   - I dati sono anonimizzati localmente sulla VPS OVH (Roubaix, Francia - UE) **PRIMA dell'invio** mediante algoritmo proprietario PrivacyAnonymizer
   - I dati inviati sono **completamente de-identificati** e non collegabili a persone fisiche (PII completamente rimosse)
   - Il testo originale con dati identificativi **NON lascia mai la VPS OVH**
   - Solo il testo anonimizzato viene inviato a Google Gemini API tramite API Key personale del ricercatore (modello BYOK)

2. **Conformità GDPR Art. 25 (Privacy by Design)**:
   - L'anonimizzazione locale implementa il principio di Privacy by Design
   - I dati identificativi non vengono mai trasmessi a terze parti
   - La minimizzazione dei dati è garantita a livello di codice

3. **Conformità GDPR Art. 32 (Sicurezza del Trattamento)**:
   - Dati anonimizzati prima dell'invio
   - Audit log delle chiamate
   - Consenso esplicito richiesto
   - Validazione human-in-the-loop

**Conclusione**: La configurazione Google Cloud Console (Enterprise Privacy Mode e Data Residency EU) è **opzionale** e aggiunge ulteriori livelli di protezione a livello di infrastruttura Google Cloud, ma **NON è necessaria per la conformità GDPR** che è già garantita dall'anonimizzazione local-first.

---

## 🔧 Troubleshooting

### Problema: Non vedo "Enterprise Privacy Mode"

**Possibili cause:**
- Il tuo account non ha accesso a questa funzionalità (potrebbe richiedere account Enterprise)
- La funzionalità non è disponibile nella tua regione
- Il progetto non ha i permessi necessari

**Soluzione:**
- **Non è critico**: L'applicazione è già GDPR-compliant con anonimizzazione local-first sulla VPS OVH (Roubaix, Francia - UE)
- La configurazione è opzionale e aggiunge solo un livello aggiuntivo di protezione
- Se desideri comunque configurare, prova almeno **Data Residency EU**
- Contatta il supporto Google Cloud se necessario

### Problema: Non vedo "Data Residency"

**Possibili cause:**
- Il menu potrebbe essere in un'altra posizione
- Potrebbe essere chiamato "Data Location" o "Region Settings"
- L'API REST di Gemini potrebbe avere un percorso di configurazione diverso da Vertex AI

**Soluzione:**
1. Cerca nel menu **Vertex AI → Settings** o **APIs & Services → Vertex AI API → Settings**
2. Cerca "Region", "Location", "Residency", o "Data Location"
3. Se non lo trovi in Vertex AI, prova:
   - **APIs & Services** → **Vertex AI API** → **Settings**
   - **IAM & Admin** → **Settings** → cerca "Data Residency"
   - **Google Cloud → Settings → Project Settings** → cerca "Data Residency" o "Region"
4. Per l'API REST di Gemini, le impostazioni potrebbero essere a livello di progetto Google Cloud piuttosto che specifiche di Vertex AI

### Problema: Le modifiche non si salvano

**Possibili cause:**
- Permessi insufficienti (serve ruolo Owner o Editor con permessi Vertex AI)
- Problema temporaneo di Google Cloud Console

**Soluzione:**
1. Verifica i permessi del tuo account sul progetto
2. Prova a ricaricare la pagina e riprovare
3. Contatta l'admin del progetto se necessario

### Problema: Non ho accesso a Google Cloud Console

**Soluzione:**
- Contatta il proprietario/admin dell'account Google Cloud
- Chiedi di essere aggiunto al progetto con ruolo **Editor** o **Owner**
- Oppure chiedi all'admin di seguire questa guida

---

## 📞 Supporto

### Documentazione Google

- **Vertex AI Data & Privacy**: https://cloud.google.com/vertex-ai/docs/data-governance
- **Google Cloud Console Help**: https://cloud.google.com/docs/overview

### Contatti

Se hai problemi con la configurazione:
1. Consulta la documentazione Google Cloud
2. Contatta il supporto Google Cloud (se hai un account supportato)
3. Verifica i permessi del tuo account sul progetto

---

## ❓ Domande Frequenti (FAQ)

### Q: Devo configurare questo per ogni operatore?

**A:** No! La configurazione è **una volta per tutto il progetto**. Dopo la configurazione, tutti gli operatori beneficiano automaticamente delle protezioni.

### Q: Cosa succede se non configuro Enterprise Privacy Mode?

**A:** **L'applicazione è già GDPR-compliant** anche senza questa configurazione. L'anonimizzazione local-first è la protezione principale:

- ✅ I dati sono anonimizzati localmente sulla VPS OVH (Roubaix, Francia - UE) **PRIMA dell'invio** mediante algoritmo proprietario PrivacyAnonymizer
- ✅ I dati inviati sono **completamente de-identificati** e non collegabili a persone fisiche (PII completamente rimosse)
- ✅ Il testo originale con dati identificativi **NON lascia mai la VPS OVH**
- ✅ Solo il testo anonimizzato viene inviato a Google Gemini API tramite API Key personale del medico (modello BYOK)
- 🔹 Enterprise Privacy Mode aggiunge solo un ulteriore livello di protezione a livello di infrastruttura Google Cloud (opzionale)

### Q: Posso configurare questo dopo aver iniziato a usare l'app?

**A:** Sì, puoi configurare in qualsiasi momento. La configurazione è **opzionale** perché l'applicazione è già GDPR-compliant grazie all'anonimizzazione local-first. Questa configurazione aggiunge solo un livello aggiuntivo di protezione.

### Q: Devo pagare per Enterprise Privacy Mode?

**A:** Dipende dal tipo di account Google Cloud. Alcune funzionalità potrebbero richiedere un account Enterprise. Controlla la documentazione Google per i dettagli.

### Q: Come verifico che la configurazione funziona?

**A:** Dopo la configurazione:
1. Verifica che le impostazioni siano salvate correttamente
2. L'applicazione continuerà a funzionare normalmente
3. I dati saranno protetti secondo le impostazioni configurate

### Q: Devo riconfigurare l'API Key dopo questa configurazione?

**A:** No, l'API Key rimane la stessa. La configurazione è a livello di progetto, non di API Key.

---

## 📝 Checklist Finale

Prima di considerare la configurazione completata, verifica:

- [ ] Accesso a Google Cloud Console effettuato
- [ ] Progetto corretto selezionato
- [ ] Pagina Vertex AI → Settings → Data & Privacy aperta
- [ ] Enterprise Privacy Mode abilitato (se disponibile)
- [ ] Data Residency configurato su **Europe (europe-west3 o europe-west4)**
- [ ] Data Opt-out attivo
- [ ] Data Retention policies verificate
- [ ] Modifiche salvate con successo
- [ ] Configurazione verificata

---

## ✅ Conclusione

### 🛡️ Conformità GDPR (Già Garantita)

**L'applicazione è già GDPR-compliant** anche senza questa configurazione grazie all'**anonimizzazione local-first**:

- ✅ I dati sono anonimizzati localmente sulla VPS OVH (Roubaix, Francia - UE) **PRIMA dell'invio**
- ✅ Il testo originale con dati identificativi **NON lascia mai la VPS OVH**
- ✅ Solo il testo anonimizzato viene inviato a Google Gemini API
- ✅ I dati inviati sono completamente de-identificati (PII rimosse)
- ✅ Conformità GDPR Art. 25 (Privacy by Design) e Art. 32 (Sicurezza) garantite

### 🔹 Configurazione Opzionale (Livello Aggiuntivo)

Se completi questa configurazione opzionale, aggiungi ulteriori protezioni a livello di infrastruttura Google Cloud:

1. 🔹 I dati anonimizzati rimarranno in Europa (conformità GDPR Art. 44-49 aggiuntiva)
2. 🔹 I dati anonimizzati non verranno usati per addestramento globale (protezione aggiuntiva)
3. 🔹 Tutti gli operatori beneficeranno automaticamente delle protezioni aggiuntive

**Riassunto**: La conformità GDPR è già garantita dall'anonimizzazione local-first. Questa configurazione è **opzionale** e aggiunge solo un livello aggiuntivo di protezione a livello di infrastruttura Google Cloud.

---

**Riferimento incrociato (non Google):** Trattamenti nell’**App Anagrafica** distinti dall’elaborazione AI (es. fatturazione, Sistema Tessera Sanitaria, Fascicolo Sanitario Elettronico, ricevute di invio) sono descritti nel **Manuale di Gestione Privacy** (versione **2.2**, Sez. **8.4.1**). La presente guida riguarda solo la configurazione opzionale **Google Cloud / Vertex AI**.

---

**Ultima modifica**: Marzo 2026  
**Versione**: 1.1







