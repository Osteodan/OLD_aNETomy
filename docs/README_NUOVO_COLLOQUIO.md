# Guida: Nuovo Colloquio

Questa sezione serve per **registrare la seduta** (testo della visita o trascrizione) e **avviare l’analisi SOAP** con AI sul paziente selezionato.

## Flusso operativo

1. **Paziente** — Dalla dashboard o da **Cerca paziente**, apri il paziente e vai a **Nuovo colloquio**.
2. **Data e ora** — Imposta quando si è svolta la seduta.
3. **Testo del colloquio** — Incolla o detta il referto (rispettando l’anonimizzazione: niente nomi propri non necessari).
4. **Classificazione e rilevazioni** (expander in basso nel form) — Opzionale nella maggior parte dei casi:
   - **Standard (ICD‑11 / ICF)** — *Predefinito.* L’AI propone codici **ICD‑11** e **ICF** coerenti con SOAP (S/O, problemi attuali/pregressi, contesto rete se applicabile).
   - **Sportiva (OSIICS)** — Solo se la seduta va trattata con la **pipeline infortunistica / OSIICS** (stesso campo dati dell’analisi, schema diverso da ICD/ICF).
   - **Tipi di rilevazione** (PTF, Disfunzione somatica, Trigger point) — Cosa salvare sul colloquio; di solito restano tutti attivi.
5. **Salva e Analizza con AI** (o **Analizza** / **Analizza ora** dalla tab **Storico** sullo stesso paziente) — Esegue l’**ETL cognitivo** (Gemini) in modalità **diretta** (come aNETomy_2.2): dal grezzo viene generata la **SOAP**, poi il referto a sezioni (**ANAMNESI / OBIETTIVO / ASSESSMENT / PLAN**) viene ricostruito e salvato come bozza Step 1. Al termine l’**analisi** viene **scritta subito nel database**. La revisione clinica e la **validazione cartella (SOP-003)** si effettuano dalla **dashboard paziente** (SOAP, ICD, stato cartella), non più da una schermata intermedia in Nuovo Colloquio.

### Dove finiscono le sezioni SOAP (promemoria)

Regole complete per profilo (prima visita vs follow-up, ecc.): **`docs/SOAP_PROFILI_REGOLE.md`**.

| Contenuto | Sezione |
|-----------|---------|
| Voce paziente — **prima visita:** motivo/sintomi attuali · **follow-up:** andamento di oggi | **S** — Sintomi riferiti |
| Anamnesi remota, comorbidità, esami (baseline) | **S** — Storia clinica |
| Trend, filoni, ipotesi (continuità clinica) | **A** |
| Reperti, palpazione, ROM, test in seduta | **O** |
| Resoconto/referto del terapista (non colloquio diretto) | Nota automatica in SOAP; S può restare vuota/ridotta |
| Indicazioni esplicite (esercizi, esami, follow-up) | **P** |

Dalla **dashboard paziente** apri **Codici & VAS** sull’analisi interessata per **verificare, cercare e salvare** i codici definitivi (non è obbligatorio farlo tutto dal colloquio). Per la **convalida** sul record SOAP e la cartella, usa l’expander SOP-003 in dashboard.

---

## Dove finiscono i codici (dopo “Analizza”)

| Modalità colloquio | Cosa produce l’AI | Dove li confermi |
|--------------------|-------------------|-------------------|
| **Standard** | Suggerimenti **ICD‑11** e **ICF** (voci in `classificazione_icd`) | **Codici & VAS** → *Visualizza* (WHO ricerca unificata ICD+ICF, MMS locale per ICD‑11) e *Modifica* (revisione, aggiunta, verifiche batch WHO dove previsto) |
| **Sportiva** | Suggerimenti **OSIICS** (stesso archivio `codici_icd`, campi tipo `codice_osics`) | **Codici & VAS** → *Modifica* → ricerca su **`osiics_codes.csv`** (indice locale) + modulo manuale; **nessuna** consultazione WHO per i codici OSIICS |

Per costruire o aggiornare l’indice OSIICS da un foglio Excel ufficiale: `docs/README_OSIICS_LOCALE.md`.  
Per l’indice ICD‑11 MMS locale (opzionale, modalità standard): `docs/README_ICD11_MMS_LOCALE.md`.

Spesso le voci restano **bozza / da completare** finché non le confermi in **Codici & VAS** (impostazioni di prodotto possono rinviare esplicitamente la codifica “definitiva” a quella pagina).

---

## Supporto AI

L’AI supporta struttura SOAP e codifica secondo la **modalità** scelta. **Non sostituisce** il giudizio clinico né la scelta finale dei codici: la **conferma** resta in **Codici & VAS** e nella **validazione cartella (SOP-003)** in dashboard.

Per la tassonomia tecnica della pipeline clinica vedi anche `docs/STEP1_TASSONOMIA_CANONICA.md`.

---

## Best practice — dettatura parti anatomiche e gravità

Quando la seduta viene **registrata e trascritta**, conviene che il **terapista dica chiaramente** ad alta voce:

- **quale parte del corpo** state valutando (nome della **parte anatomica**), e  
- subito dopo (o nella stessa frase) **quanto è alterata** a parole: *lieve*, *moderato* / *moderata*, *forte* / *severa* (oppure **1 / 2 / 3** se usate i numeri).

Così il testo resta ordinato e leggibile: è il **dettato** che la trascrizione può riportare fedelmente.

Il sistema userà il referto sul **trovato in seduta** (ciò che osservate voi sul paziente) come testo **selezionato** per l’analisi: serve a vedere **come la disfunzione si collega e si diffonde nella rete anatomica**. Non è la stessa cosa del racconto del paziente sui suoi sintomi.

**Cosa tenere presente**

- La **gravità che date voi** dopo palpazione o esame **non è sempre uguale** al dolore o al disagio che descrive il paziente: sono due cose diverse.
- Prima di **“Salva e Analizza con AI”**, se serve **correggete il testo** del colloquio, così la parte usata per l’analisi sulla rete corrisponde a quello che avete realmente detto in seduta.

---

## Note

Verifica sempre il **paziente corretto** prima di salvare. I colloqui salvati sono visibili dallo **storico** nella stessa pagina e dalla **dashboard** del paziente.
