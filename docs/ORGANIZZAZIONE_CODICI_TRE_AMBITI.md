# Organizzazione codici clinici (costanti, dinamici, O)

Obiettivo: seguire il **percorso clinico** senza mescolare ciò che è **stabile nel tempo**, ciò che **cambia a ogni seduta** e ciò che nasce dalla **valutazione oggettiva** del terapista.

## 1. Stati costanti (cronici / anamnesi)

- Codici SOAP collegati a `assessment.problemi_clinici[]` con **`tipo: pregresso`**.
- Rappresentano condizioni di lungo periodo o storia rilevante che **non vanno trattate come “novità” di seduta** se il problema resta invariato.
- **UI:** blocco dedicato in dashboard (Visualizza ICD/ICF), separato dai sintomi attuali.

## 2. Ambito dinamico (sintomi, motivo di consulto)

- Codici con fonte **`sintomi_anamnesi`**, **`icf_paziente`**, oppure legati a problemi **`tipo: attuale`** (e non classificati come valutazione O).
- **UI:** blocco dedicato + **timeline** sulle analisi del paziente (stessa modalità standard/sportiva) per vedere l’evoluzione tra sedute.

## 3. Valutazione oggettiva (O) / rilevazioni del terapista

- Codici con fonte **`icf_terapista`** o legacy **`funzionamento_o_a`** (limitazioni osservate/misurate in O).
- **Direzione prodotto:** mostrarli in elenco compatto ma **preferire l’associazione alle disfunzioni somatiche** (attributi della singola disfunzione) per evitare duplicazioni concettuali.
- **UI:** terzo blocco con nota esplicita al legame con le disfunzioni.

## 4. Contesto anatomico / mappa rete (non più in `classificazione_icd`)

- **Non** si aggiungono più righe ICD/ICF separate solo per etichettare la mappa anatomica / rete: la codifica WHO resta su sintomi e funzionamento; il dettaglio della rete e del TART resta in **O** (`objective.segni_clinici`, disfunzioni somatiche, narrazione).
- In **salvataggio**, `assicura_classificazione_icd_voci` **omette** eventuali voci legacy ancora presenti in JSON vecchi (filtro in `core/codici_classificazione_filtro.py`).

---

## Implementazione tecnica

- Modulo `core/codici_ambito_clinico.py`: `classifica_ambito_codice_soap`, `partiziona_codici_soap`, `timeline_codici_dinamici` (righe per seduta con `voci[]`: VAS, trend vs stesso codice nella seduta precedente).
- La classificazione usa **`problema_n` → `problemi_clinici`** e **`fonte_codifica`**; i dati legacy senza `problema_n` finiscono nel blocco **dinamico** salvo che la fonte sia terapista-O.

Estensioni future consigliate:

- Campo esplicito es. `ambito_clinico` su ogni voce `classificazione_icd` per override manuale.
- Collegamento 1:N tra voce ICF-O e id disfunzione somatica nel JSON analisi.
