# Modello di Data Protection Impact Assessment (DPIA) – Art. 35 GDPR

**Uso:** compilare tutti i campi tra parentesi quadre `[COMPILARE: …]` con i dati reali dell’ente e del trattamento. Eliminare le parentesi dopo la compilazione o esportare in PDF/Word per versione firmata.

**Avvertenza:** questo file è un **supporto operativo** e va **revisionato da legale e/o DPO** prima dell’adozione formale. Non sostituisce il registro dei trattamenti (Art. 30) né il parere del Comitato Etico ove applicabile.

**Coerenza interna:** allineare il contenuto a `MANUALE_GESTIONE_PRIVACY_ANETOMY.md` (in particolare §13 DPIA, §14 BYOK/cloud, §5.3.1 biometrici) e al registro Art. 30.

---

## Scheda di controllo versione

| Elemento | Valore |
|-----------|--------|
| Versione documento | `[COMPILARE: es. 1.0]` |
| Data | `[COMPILARE: GG/MM/AAAA]` |
| Prossima revisione | `[COMPILARE: data]` |
| Riferimento voce registro Art. 30 | `[COMPILARE: codice/nome voce]` |
| Titolo progetto / sistema | `[COMPILARE: es. aNETomy – nome studio]` |

---

## 1. Identificazione del titolare del trattamento (per questa DPIA)

> Indicare **chi** è titolare **per il trattamento oggetto di questa valutazione** (può essere l’Associazione, un’altra persona giuridica, o più titolari se contitolarità – da descrivere con precisione).

| Campo | Valore |
|--------|--------|
| Ragione sociale / denominazione | `[COMPILARE]` |
| Forma giuridica | `[COMPILARE: es. Associazione]` |
| Codice fiscale / P. IVA | `[COMPILARE]` |
| Sede legale | `[COMPILARE]` |
| PEC / email privacy | `[COMPILARE]` |
| Sito web (se pertinente) | `[COMPILARE]` |
| Referente privacy (interno) | `[COMPILARE: nome, ruolo]` |
| DPO (se nominato) – contatti | `[COMPILARE: nome, email, telefono o N/A]` |

**Descrizione del rapporto con altri soggetti** (se applicabile: professionisti, strutture sanitarie, Associazione fornitrice software, hosting):

`[COMPILARE: testo libero – es. chi è titolare sui dati clinici, chi fornisce solo software, chi è responsabile esterno, eventuale contitolarità e ripartizione]` 

---

## 2. Sintesi del trattamento (descrizione generale)

**2.1 Finalità del trattamento** (elenco puntato, senza genericità vuote):

`[COMPILARE: es. gestione partecipanti allo studio; raccolta dati clinici e strumentali; supporto documentazione; uso di strumenti di supporto con AI; fatturazione; …]` 

**2.2 Base giuridica** (per ciascuna finalità, indicare articolo GDPR e se dati particolari Art. 9):

| Finalità | Base giuridica (Art. 6) | Dati particolari (Art. 9) | Note |
|----------|-------------------------|---------------------------|------|
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |

**2.3 Contesto** (perché nasce il trattamento, pubblico dei destinatari del servizio):

`[COMPILARE]` 

**2.4 Natura del trattamento** (operazioni: raccolta, registrazione, organizzazione, conservazione, consultazione, comunicazione, cancellazione, profilazione, decisioni automatizzate, ecc.):

`[COMPILARE]` 

---

## 3. Ambito (scope)

**3.1 Categorie di interessati**

`[COMPILARE: es. partecipanti alla ricerca / pazienti; operatori sanitari; personale amministrativo; …]` 

**3.2 Categorie di dati personali**

`[COMPILARE: es. anagrafica, contatti, codice identificativo studio, cartella clinica, referti, immagini, log di sistema, …]` 

**3.3 Dati particolari (Art. 9) – dettaglio**

`[COMPILARE: es. dati relativi alla salute; …]` 

**3.4 Dati biometrici / segnali fisiologici (Art. 4(14) GDPR ove rilevanti)**

Compilare in coerenza con il manuale progettuale (dichiarazione esplicita obbligatoria in DPIA):

- **Trattamento di dati genetici** (Art. 4(13) GDPR): `[COMPILARE: SÌ / NO. Se NO, descrivere perché (es. nessuna sequenziazione, nessun marcatori genomici)]`  
- **Trattamento di dati biometrici o segnali strumentali** (postura, miotonometria, gait, HRV, ecc.): `[COMPILARE: SÌ / NO. Se SÌ, elenco preciso di tipologie e modalità di acquisizione]`  
- **Misure di minimizzazione** per tali dati: `[COMPILARE]` 

**3.5 Volumi indicativi** (ordine di grandezza: numero interessati, crescita prevista, volume storage):

`[COMPILARE]` 

**3.6 Ubicazione geografica dei dati** (server, cloud, sedi di accesso):

`[COMPILARE]` 

---

## 4. Ciclo di vita e flussi (diagramma narrativo)

Descrivere il flusso **dall’ingresso alla cancellazione**: origine dati → dove si salvano → chi accede → a chi vengono comunicati (interno/esterno) → tempi di conservazione → cancellazione/archiviazione.

`[COMPILARE: testo e/o riferimento a diagramma allegato]` 

**Allegati utili (opzionali):** `[COMPILARE: elenco allegati: schema di rete, elenco sistemi, …]` 

---

## 5. Uso di intelligenza artificiale e fornitori esterni

**5.1 Per finalità oggetto di questa DPIA si utilizza AI esterna?** `[COMPILARE: SÌ / NO]`  

Se **SÌ**, compilare:

| Voce | Dettaglio |
|------|-----------|
| Fornitore / servizio | `[COMPILARE: es. Google Gemini / Vertex AI]` |
| Ruolo GDPR del fornitore | `[COMPILARE: es. responsabile del trattamento ai sensi dell’Art. 28 – indicare se conforme al vostro schema BYOK/contratti]` |
| Tipo di dati inviati al fornitore | `[COMPILARE: es. testo de-identificato post-anonimizzazione; immagini referti; …]` |
| Misura tecnica pre-invio | `[COMPILARE: es. anonimizzazione locale; consenso Fase 2; chiave API del titolare; …]` |
| Regione / residenza dati configurata sul cloud | `[COMPILARE: es. EU – indicare regione se nota]` |
| Opzioni privacy console (es. opt-out training, enterprise) | `[COMPILARE: cosa è attivo su quale account]` |
| Durata conservazione lato fornitore (se nota da policy/contratto) | `[COMPILARE]` |

**5.2 Trasferimenti verso Paesi terzi** (se applicabili):

`[COMPILARE: SÌ / NO. Se SÌ: Paese, meccanismo (SCC, decisione di adeguatezza, deroghe Art. 49 se usate), riferimento contrattuale]` 

**5.3 Altri responsabili o sub-responsabili** (hosting, PEC, manutenzione, backup, supporto IT; inclusa la dettatura opzionale se attivata):

| Fornitore | Servizio | Ruolo (Art. 28 / altro) | Regione sede / trattamento | Contratto / DPA (sì/no, data) |
|-----------|----------|-------------------------|---------------------------|--------------------------------|
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| Google Cloud | Speech-to-Text per brevi note dettate dall’operatore; progetto centralizzato Associazione The Anatomical Network; nessun file audio conservato da aNETomy | `[COMPILARE: responsabile o sub-responsabile secondo i ruoli Art. 28]` | UE, indicare endpoint/multiregione e verifiche | CDPA/SCC: `[COMPILARE data e riferimento]` |
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |

> **Nota prodotto:** la Web Speech generica del browser non è il modello autorizzato. La funzione documentata è la dettatura facoltativa di brevi note dell’operatore tramite Google Cloud Speech-to-Text UE. Deve restare disabilitata finché i campi contrattuali e tecnici sopra non siano compilati e verificati.

---

## 6. Necessità e proporzionalità

**6.1 Perché il trattamento è necessario** rispetto alle finalità del §2:

`[COMPILARE]` 

**6.2 Perché le soluzioni scelte sono proporzionate** (incluso uso di AI, se presente):

`[COMPILARE]` 

**6.3 Alternative considerate** (es. nessuna AI, AI solo on-prem, riduzione campi, pseudonimizzazione):

| Alternativa | Motivo per cui non è stata scelta / è complementare |
|--------------|------------------------------------------------------|
| `[COMPILARE]` | `[COMPILARE]` |
| `[COMPILARE]` | `[COMPILARE]` |

---

## 7. Valutazione dei rischi per diritti e libertà degli interessati

Per **ogni scenario di rischio** significativo, compilare una riga (aggiungere righe se necessario).

**Scala suggerita (adattabile):** probabilità P = bassa / media / alta; gravità G = bassa / media / alta; livello complessivo = `[COMPILARE: es. matrice P×G interna]`.

| ID | Scenario di rischio | P | G | Diritti/le libertà lese (es. privacy, dignità, discriminazione, cura) | Misure già in atto | Misure aggiuntive pianificate | Responsabile | Tempistica |
|----|---------------------|---|---|------------------------------------------------------------------------|--------------------|--------------------------------|--------------|-------------|
| R1 | Accesso non autorizzato ai dati sanitari | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| R2 | Perdita integrità o disponibilità (incidente, ransomware) | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| R3 | Comunicazione indebita a fornitore cloud / Paese terzo | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| R4 | Errore o bias dell’AI con impatto su assistenza o documentazione | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| R5 | Identificazione indiretta dopo pseudonimizzazione/anonimizzazione | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| R6 | Dettatura della nota clinica: audio sanitario e identificativi pronunciati per errore inviati a Google Cloud prima dell’anonimizzazione testuale | `[COMPILARE]` | `[COMPILARE]` | Riservatezza, dignità, segreto professionale | Push-to-talk; avviso; divieto identificativi; segmenti brevi; endpoint UE; nessun audio conservato; anonimizzazione immediata testo | Test e blocco pre-attivazione; CDPA; registro; accordi Art. 28; revisione periodica termini e sub-responsabili | `[COMPILARE]` | `[COMPILARE]` |
| R7 | `[COMPILARE: altro]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |

---

## 8. Misure tecniche e organizzative (TOM) – inventario

**8.1 Sicurezza del sistema informativo** (accessi, MFA, aggiornamenti, antivirus, segregazione ambienti):

`[COMPILARE]` 

**8.2 Crittografia** (in transito TLS; a riposo su DB/storage – algoritmi o standard se noti):

`[COMPILARE]` 

**8.3 Backup e ripristino** (frequenza, test di restore, ubicazione):

`[COMPILARE]` 

**8.4 Registrazione accessi / audit** (chi, cosa, conservazione log):

`[COMPILARE]` 

**8.5 Gestione incidenti e violazioni** (Art. 33–34 – canali, tempi, responsabile):

`[COMPILARE]` 

**8.6 Diritti degli interessati** (Art. 15–22 – modalità di richiesta, tempi):

`[COMPILARE]` 

**8.7 Formazione del personale** (argomenti, frequenza, ultima edizione):

`[COMPILARE]` 

**8.8 Conservazione e cancellazione** (per categoria di dato – coerente con policy interna):

| Categoria dati | Base / criterio durata | Durata / trigger di cancellazione |
|----------------|------------------------|-----------------------------------|
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |

---

## 9. Residuo rischio e accettabilità

**9.1 Sintesi del rischio residuo** dopo le misure del §7–8:

`[COMPILARE]` 

**9.2 È accettabile procedere con il trattamento alle condizioni documentate?** `[COMPILARE: SÌ / NO / SÌ CON CONDIZIONI – specificare]` 

**9.3 Condizioni o presupposti** (es. completamento misura X entro data Y):

`[COMPILARE]` 

---

## 10. Consultazione preventiva (Art. 36 GDPR) e altri pareri

**10.1 È necessaria consultazione preventiva dell’autorità di controllo?**  
`[COMPILARE: SÌ / NO – motivazione; se incerto, indicare parere legale richiesto a]` 

**10.2 Comitato Etico / protocollo di ricerca** (se applicabile – riferimento protocollo, approvazione, condizioni):

`[COMPILARE: protocollo n. …, data approvazione CE, … oppure N/A]` 

---

## 11. Piano di monitoraggio e revisione

| Attività | Frequenza | Responsabile | Evidenza (documento/registro) |
|----------|-----------|--------------|-------------------------------|
| Revisione DPIA | `[COMPILARE: es. annuale / a cambio fornitore AI]` | `[COMPILARE]` | `[COMPILARE]` |
| Test disaster recovery | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| Verifica fornitori (DPA, SCC) | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |
| `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` | `[COMPILARE]` |

---

## 12. Approvazione e firme

Dichiarazione: il sottoscritto, in qualità di `[COMPILARE: ruolo – es. Presidente del C.d.A. / legale rappresentante]`, per conto di `[COMPILARE: ragione sociale]`,  
**approva** la presente DPIA versione `[COMPILARE]` del `[COMPILARE: data]`.

| Ruolo | Nome e cognome | Firma | Data |
|-------|----------------|-------|------|
| `[COMPILARE]` | `[COMPILARE]` | _________________ | `[COMPILARE]` |
| `[COMPILARE]` | `[COMPILARE]` | _________________ | `[COMPILARE]` |

---

## Allegato A – Elenco documenti di supporto (da allegare o indicare dove si trovano)

- `[COMPILARE: Registro Art. 30]`  
- `[COMPILARE: Informativa privacy / consensi]`  
- `[COMPILARE: Contratti Art. 28 / DPA fornitori]`  
- `[COMPILARE: Policy sicurezza]`  
- `[COMPILARE: Manuale privacy progetto]`  
- `[COMPILARE: altro]`  

---

## Allegato B – Sintesi per interessati (opzionale)

Testo breve (non sostitutivo dell’informativa) da usare internamente o in appendice al protocollo:

`[COMPILARE: max 10–15 righe in linguaggio semplice]` 

---

*Fine modello.*
