# Report di allineamento alle EDPB Guidelines 1/2026 (ricerca scientifica)

**Progetto:** aNETomy Clinic AI — The Anatomical Network APS  
**Riferimento normativo:** [EDPB Guidelines 1/2026](https://www.edpb.europa.eu/system/files/2026-04/edpb_guidelines_202601_scientificresearch_en.pdf) — PDF locale: `docs/edpb_guidelines_202601_scientificresearch_en.pdf`  
**Documenti correlati:** `docs/MAPPING_EDPB_202601_ANETOMY.md`, Manuale Privacy, `GUIDA_SINTETICA_GDPR_ANETOMY.md`, `docs/AUDIT_READINESS.md`

**Nota legale:** questo report è **descrittivo e organizzativo**. Non costituisce audit di conformità legale né sostituisce il parere del DPO o del legale.

---

## 1. Sintesi esecutiva

| Valutazione globale | **Allineamento sostanziale con margini di governance** |
|----------------------|--------------------------------------------------------|

Il progetto risulta **coerente con l’impostazione delle linee EDPB** su ricerca e GDPR: finalità di ricerca documentate, basi giuridiche su dati particolari (Art. 9), misure tecniche forti (anonimizzazione pre-cloud, consenso versionato prima dell’AI, human-in-the-loop, DPIA e sicurezza descritte nel manuale).

I **gap** individuati non sono necessariamente «violazioni», ma **aree dove un ispettore o un revisore** potrebbe chiedere: *«dove sta scritto? chi ha deciso? come lo dimostrate?»*. Chiudere questi gap significa passare da un allineamento **qualitativo buono** a un allineamento **dimostrabile** sotto stress di audit.

---

## 2. Cosa intendiamo per «GAP» in questo report

| Termine | Significato qui |
|---------|-----------------|
| **GAP** | Mancanza o debolezza di **tracciabilità documentale**, **policy esplicita**, o **chiarezza di ruoli** rispetto a un punto delle Guidelines — non sempre assenza di misura tecnica. |
| **Rischio** | Se emerge contestazione (interessato, Garante, partner), senza evidenza scritta la posizione è più difficile da difendere. |
| **Azione** | Completare documenti, procedure, contratti o test — spesso a basso costo tecnico, alto valore di compliance. |

---

## 3. Spiegazione approfondita dei singoli GAP

### GAP A — Dimostrabilità «ricerca scientifica genuina» (EDPB §2, sei fattori)

**Cosa chiede l’EDPB:** per applicare le regole «ricerca» del GDPR il trattamento deve essere **genuinamente** finalizzato a ricerca scientifica (metodo, standard etici, verificabilità, autonomia dei ricercatori, obiettivi chiari, contributo alla conoscenza).

**Perché è un gap:** Il manuale descrive bene il contesto, ma l’**EDPB e il Garante** si aspettano che la prova principale sia **fuori dal software**: protocollo di studio, **parere favorevole del Comitato Etico**, eventuali condizioni CE.

**Cosa fare:** Archiviare (e versionare) **protocollo + approvazione CE + eventuali emendamenti**; opzionale ma utile: una pagina nel fascicolo privacy che elenca i sei fattori e rimanda ai paragrafi del protocollo che li soddisfano.

---

### GAP B — Finalità multiple (ricerca vs TS / FSE / anagrafica) e Art. 5 / Art. 30

**Cosa chiede l’EDPB:** limitazione delle finalità; compatibilità del riuso; chiarezza se i dati servono a più finalità.

**Perché è un gap:** La vostra **guida sintetica** dice già che TS, FSE e anagrafica comportano finalità **diverse** dalla sola ricerca. Se il **registro dei trattamenti** o le **informative** coprono solo la ricerca, c’è **disallineamento dichiarazione ↔ realtà operativa**.

**Cosa fare:** Registro Art. 30 con **voci o sezioni distinte** (o allegati) per ogni finalità; informative (o moduli) coerenti; evitare funzioni attive in produzione senza finalità registrata.

---

### GAP C — Broad consent / dynamic consent (EDPB §4.1.2)

**Cosa chiede l’EDPB:** se le finalità non sono note in anticipo, si può parlare di **broad consent** solo con **garanzie aggiuntive** e standard etici; in alternativa **dynamic consent** (rinnovi per progetto) o combinazione.

**Perché è un gap:** Il sistema ha **consenso per tipo + versione informativa** (`consensi_pazienti`) — approccio **specifico e tracciabile**, molto positivo. Il gap è **solo valutativo**: se il protocollo prevede **più sotto-studi** o riusi imprevedibili, il DPO deve confermare se il modello attuale basta o serve esplicitare **dynamic** / **broad** + salvaguardie come da §4.1.2.

**Cosa fare:** Una nota scritta (1–2 pagine) firmata da responsabile/DPO: «Per il protocollo X usiamo [modello]; rispetto a EDPB §4.1.2 le salvaguardie sono: …».

---

### GAP D — Separazione consenso GDPR vs consenso etico CE (EDPB §4.1.3)

**Cosa chiede l’EDPB:** distinzione tra consenso **privacy** e consensi/obblighi previsti da **norme etiche o di ricerca** (non sempre coincidenti).

**Perché è un gap:** Se nei processi interni si usa un’unica «scheda consenso» senza distinguere, in audit si crea confusione su **quale consenso** copre cosa.

**Cosa fare:** In SOP o checklist: due checkbox distinte (CE vs privacy), riferimenti a moduli diversi, chi conserva l’originale.

---

### GAP E — Legittimo interesse (Art. 6(1)(f)) dove applicabile

**Cosa chiede l’EDPB:** se si usa LI, il **bilanciamento** deve essere documentato (interesse legittimo vs diritti dell’interessato).

**Perché è un gap:** Il manuale cita esempi (es. dati non sanitari su professionisti). Se in produzione si usa davvero LI, serve **Testo di bilanciamento** (anche tabella) allegato al registro.

**Cosa fare:** Solo dove usate LI: documento «LIA» sintetico + retention.

---

### GAP F — Trasparenza nel tempo e Art. 13–14 (EDPB §5)

**Cosa chiede l’EDPB:** informare per **tutta** la durata del trattamento; aggiornare se cambiano finalità o destinatari rilevanti.

**Perché è un gap:** Avete già **versione informativa** nel DB — ottimo per **rinnovi**. Manca spesso la **procedura operativa**: chi invia l’aggiornamento, entro quanto, come si riacquisisce consenso se serve.

**Cosa fare:** SOP «cambio versione informativa» + template email/lettera al partecipante.

---

### GAP G — Art. 14 (dati non raccolti direttamente dall’interessato)

**Cosa chiede l’EDPB:** informativa anche quando i dati arrivano da terzi, salvo eccezioni strette.

**Perché è un gap:** Bridge anagrafica / import possono attivare **Art. 14** se l’interessato non è stato informato alla fonte.

**Cosa fare:** Mappa flussi «origine dati» → per ognuno: informativa Art. 13 o 14 + eccezione motivata se usata.

---

### GAP H — Ruoli e richieste degli interessati verso il cloud (processor / BYOK)

**Cosa chiede l’EDPB:** anche i **processor** possono dover collaborare alla trasparenza; va chiarita la **ripartizione** con il titolare.

**Perché è un gap:** Con **BYOK** gran parte della configurazione è sul ricercatore; chi risponde all’accesso Art. 15 sui log lato Google va **scritto** (nomina / accordo / FAQ interna).

**Cosa fare:** Clausola o allegato tecnico: «Richieste diritti relative a … si gestiscono così …».

---

### GAP I — Eccezioni diritti (cancellazione / opposizione) in ricerca (EDPB §6)

**Cosa chiede l’EDPB:** le eccezioni (es. Art. 17(3)) valgono solo se la cancellazione **rende impossibile o pregiudica seriamente** la ricerca **e** ci sono **garanzie appropriate**.

**Perché è un gap:** Il manuale/guida lo spiegano; serve **coerenza operativa** nelle risposte scritte agli interessati (template legalmente rivisti).

**Cosa fare:** Template risposta «richiesta cancellazione in studio di ricerca» con riferimenti normativi e tempi.

---

### GAP J — Joint controllers vs soli responsabili Art. 28 (EDPB §7)

**Cosa chiede l’EDPB:** in partnership pubblico-privato o protocolli multi-soggetto, può emergere **contitolarità** (decidono insieme finalità/mezzi).

**Aggiornamento progetto (v2.4 manuale):** **The Anatomical Network APS** è l’**unico capofila** decisionale sul trattamento nella piattaforma di ricerca descritta; collaboratori e partner **non** hanno potere decisionale su finalità/mezzi (schema **Art. 28** o mandati, non **Art. 26** salvo futuri accordi scritti espliciti).

**Cosa fare:** Revisione legale **solo se** cambiano accordi e un ente esterno acquisisce potere di **co-decisione** sul trattamento.

---

### GAP K — Dati genetici / biometrici (EDPB §8.4)

**Cosa chiede l’EDPB:** misure rafforzate dove si trattano tali categorie.

**Aggiornamento progetto:** **Nessun dato genetico**; **sì** a segnali da strumentazione (postura, miotonometria, gait, HRV, ecc.) che possono rientrare in **dati biometrici** / sanitari particolari — ora esplicitati in **Manuale §5.3.1** e **§13.4 DPIA**.

**Cosa fare:** Mantenere il DPIA allineato a elenco strumenti e flussi di conservazione.

---

### GAP L — Account **admin** e controllo consenso pre-AI *(chiusura tecnica)*

**Cosa chiede l’EDPB (implicito via accountability Art. 5(2), 24):** le misure devono essere **effettive**; eccezioni devono essere **governate**.

**Aggiornamento (Manuale v2.4 + codice):** il gate `verifica_consenso_ai` e la **checkbox consenso** in acquisizione clinica valgono **anche per `admin`** in Fase 2; `docs/AUDIT_READINESS.md` aggiornato.

**Cosa fare:** Continuare a **limitare** gli account admin e documentare chi li detiene in produzione.

---

### GAP M — Retention effettiva vs manuale *(parzialmente chiuso in documentazione)*

**Cosa chiede l’EDPB:** conservazione limitata nel tempo; per ricerca possibile prolungamento ma **motivato**.

**Verifica svolta:** il manuale conteneva tensioni (tabella 18–24 mesi vs backup 30 giorni vs audit 3 anni). Con **Manuale v2.4 §8.1** + **§8.1.1** si chiarisce che **30 giorni** è retention delle **copie di backup VPS**, non del DB di produzione; audit API **3 anni**; fiscale **10 anni** dove applicabile.

**Cosa fare:** Allineare **cron** server e **registro Art. 30** ai valori reali e annotare revisioni.

---

## 4. Scorecard di allineamento (per area EDPB)

Legenda: **●●●** forte | **●●○** adeguato, azioni di chiarezza consigliate | **●○○** da completare | **○** non applicabile / da verificare

| Area Guidelines | Allineamento | Commento breve |
|-----------------|--------------|----------------|
| §1 Introduzione (diritti + Art. 89) | **●●●** | Manuale e DPIA coprono il bilanciamento. |
| §2 Ambito «ricerca scientifica» | **●●○** | Narrativa solida; **GAP A** su evidenze CE/protocollo. |
| §3 Principi Art. 5 (finalità, conservazione) | **●●○** | **GAP B, M** su multi-finalità e retention operativa. |
| §4 Liceità Art. 6–9 | **●●○** | Consenso/versione in codice solido; **GAP C, D, E** su modelli di consenso e LI. |
| §5 Trasparenza Art. 12–14 | **●●○** | Informative presenti; **GAP F, G, H** su processi e Art. 14 / cloud. |
| §6 Diritti interessati | **●●○** | Documentazione diritti; **GAP I** su template operativi. |
| §7 Ruoli titolare / responsabile / contitolarità | **●●●** | APS capofila unico; Art. 28 per partner; nessuna contitolarità salvo accordi futuri. |
| §8 Salvaguardie Art. 89 (DPIA, anon, sicurezza) | **●●●** | Anonimizzazione, audit, backup; biometrici/genetici chiariti in manuale §5.3.1 / §13.4. |

**Media ponderata (giudizio qualitativo):** tra **●●○** e **●●●** — cioè **allineamento buono**, con **azioni di governance** per rendere l’allineamento **provabile** e robusto sotto audit.

---

## 5. Priorità consigliate (ordine pratico)

1. **GAP B** — Registro Art. 30 fuori linea: usare **Manuale §18.9** come bozza per il trattamento TS/FSE/fatturazione paziente.  
2. **GAP A** — Fascicolo CE quando individuato; intanto **disegno studio** + traccia ricerca CE in corso (già in manuale intestazione).  
3. **GAP F** — Procedura versione informativa: **`docs/SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md`**.  
4. **GAP I + G + H** — Template risposte diritti + Art. 14 + BYOK (Manuale §14.2).  
5. **GAP C, E** — backlog DPO/legale.

---

## 6. Riferimenti

- Mapping dettagliato: `docs/MAPPING_EDPB_202601_ANETOMY.md`  
- Checklist audit: `docs/AUDIT_READINESS.md`  
- PDF EDPB: `docs/edpb_guidelines_202601_scientificresearch_en.pdf`  
- SOP aggiornamento informativa: `docs/SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md`

---

## 7. FAQ — chiarimenti sui gap (E, G, I)

### E) «Legittimo interesse» (Art. 6(1)(f)) — a cosa si riferiva il gap?

Solo per trattamenti dove **non** usate né consenso né contratto né obbligo di legge, ma un **interesse legittimo** vostro o di un terzo (es. alcune attività amministrative lievi, sicurezza rete, **non** il nucleo sanitario-ricerca). Il GDPR impone un **test di bilanciamento** scritto: perché l’interesse è legittimo, perché prevale (o non prevale) sui diritti dell’interessato, alternative meno invasive. Se **non** usate mai il 6(1)(f), il gap **non vi riguarda**.

### G) Esempio pratico Art. 14 (dati non raccolti direttamente dall’interessato)

**Scenario:** il paziente viene registrato dall’**App Anagrafica** dello studio con dati minimi; il **codice P-** arriva in **App Clinica** via bridge. Il paziente non ha aperto lui la Clinica: i dati clinici successivi sono comunque su di lui. Se per quel canale **non** è già stata data un’informativa che copre anche l’uso in Clinica/TS/FSE, può scattare l’obbligo di **Art. 14** (o informativa equivalente al primo contatto), salvo eccezioni. **Azione:** per ogni flusso «chi inserisce cosa, da dove» tenere un foglio **origine → base giuridica → informativa**.

### I) «Risposte coerenti riviste dal legale» — che significa?

Quando un partecipante chiede **cancellazione** o **opposizione**, la legge prevede **motivazioni** e talvolta **eccezioni** in ambito ricerca (es. Art. 17(3) GDPR). «Coerenti» = la risposta dice la **stessa cosa** che manuale, protocollo e registro dicono (stessi tempi, stesse finalità). «Riviste dal legale» = un avvocato/DPO controlla che la lettera citi gli articoli giusti e non prometta l’impossibile. Non è un obbligo di software: è **modello di lettera** + formazione operatori.

**Versione report:** 1.1 — aprile 2026 (allineamento Manuale v2.4 e chiusura L/M documentale)
