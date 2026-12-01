# Tassonomia Canonica Step 1

Questo documento definisce la tassonomia ufficiale del sistema di estrazione Step 1.

Obiettivo: avere una sola lettura chiara del flusso, separando in modo netto:

- pipeline canonica di estrazione;
- moduli di supporto;
- moduli legacy;
- moduli sperimentali;
- artefatti persistiti;
- responsabilita di ogni fase.

## Principio guida

Lo Step 1 e il repository clinico strutturato da cui derivano SOAP, sincronizzazioni e carry-forward.

Il sistema deve privilegiare come default:

1. estrazione Step 1 dal colloquio corrente;
2. sanitizzazione e arricchimento deterministico dal grezzo;
3. persistenza di un artefatto Step 1 riusabile;
4. proiezione verso SOAP;
5. sincronizzazione SOAP <- Step 1.

I percorsi legacy o sperimentali non sono la sorgente canonica del sistema.

## Runtime families

### 1. Canonical Step 1 runtime

Percorso autorizzato di produzione per la nuova estrazione.

Fasi:

1. intake e anonimizzazione del colloquio;
2. decisione run-vs-reuse degli artefatti Step 1;
3. estrazione Step 1 LLM;
4. parse, sanitize e enrich offline;
5. persistenza dell'artefatto Step 1;
6. proiezione Step 1 -> SOAP;
7. sync finale SOAP <- Step 1;
8. persistenza analisi.

### 2. Legacy runtime

Percorso di compatibilita che invia la trascrizione quasi direttamente alla costruzione SOAP.

Regola di prodotto:

- il legacy non e la pipeline predefinita;
- il legacy non definisce la tassonomia;
- il legacy resta solo come fallback esplicito e controllato.

### 3. Experimental runtime

Percorsi da test o confronto, non sorgente di verita di produzione.

Esempio:

- estrazione unificata SOAP/Step 1.

## Struttura logica canonica

### A. Orchestrazione runtime

Responsabilita:

- preparare il testo;
- decidere se riusare un artefatto gia valido;
- decidere se eseguire Step 1;
- passare Step 1 alla costruzione SOAP.

Moduli canonici:

- `core/step1_runtime_policy.py`
- `core/clinical_analysis_pipeline/session.py`
- `core/clinical_analysis_pipeline/context.py`
- `core/clinical_analysis_pipeline/runner.py`
- `services/analysis_service.py`
- `services/gemini_service.py`

### B. Estrazione Step 1

Responsabilita:

- prompt;
- chiamata al modello;
- parse JSON;
- recupero output troncati o parziali.

Moduli canonici:

- `core/clinical_extract_step1.py`
- `core/step1_extract_compat.py`
- `core/step1_monolith_scribe.py`

### C. Sanitizzazione e arricchimento Step 1

Responsabilita:

- normalizzare gli slot;
- recuperare dati clinici dal grezzo;
- deduplicare;
- filtrare rumore ASR;
- ricostruire `clinical_facts`;
- applicare recovery deterministico quando il modello e incompleto.

Moduli canonici:

- `core/step1_pipeline.py`
- `core/step1_slot_completeness.py`
- `core/anamnesi_remota_estrazione.py`
- `core/motivo_consulto_estrazione.py`
- `core/lateralita_chiarimenti_anamnesi.py`
- `core/interventi_motivazioni_chiarimenti.py`
- `core/step1_estratto_reorganize.py`
- `core/step1_storia_filter.py`
- `core/step1_reperti_filter.py`

### D. Repository canonico e persistenza

Responsabilita:

- decidere quale artefatto Step 1 sia riusabile;
- leggere/scrivere gli artefatti Step 1;
- costruire il `clinical_source`;
- garantire continuita tra colloquio e analisi.

Moduli canonici:

- `core/colloquio_canonical_repository.py`
- `models/colloqui.py`
- `models/analisi.py`

### E. Proiezione e sincronizzazione SOAP

Responsabilita:

- compilare la SOAP partendo dallo Step 1;
- riallineare S/A/P allo Step 1 quando necessario;
- preservare la coerenza tra estratto strutturato e testo finale.

Moduli canonici:

- `core/soap_compila_da_step1.py`
- `core/step1_soap_sync.py`
- `core/step1_soap_project.py`
- `core/step1_soap_seed.py`
- `core/soap_to_step1_operatore.py`

## Classificazione dei moduli

### Canonici

Moduli che partecipano al flusso ufficiale Step 1-first.

- `core/clinical_analysis_pipeline/*`
- `core/clinical_extract_step1.py`
- `core/step1_pipeline.py`
- `core/step1_slot_completeness.py`
- `core/colloquio_canonical_repository.py`
- `core/soap_compila_da_step1.py`
- `core/step1_soap_sync.py`
- `services/gemini_service.py`
- `models/colloqui.py`
- `models/analisi.py`

### Di supporto

Moduli che affinano, correggono o specializzano lo Step 1, ma non sono il punto di ingresso principale.

- `core/anamnesi_remota_estrazione.py`
- `core/motivo_consulto_estrazione.py`
- `core/lateralita_chiarimenti_anamnesi.py`
- `core/interventi_motivazioni_chiarimenti.py`
- `core/clinical_text_orthography.py`
- `core/soap_step1_invariants.py`
- `core/prima_visita_pipeline.py`

### Legacy

Moduli mantenuti per compatibilita o fallback, non canonici per la nuova estrazione.

- `core/legacy_direct_soap.py`
- `core/legacy_storia_baseline.py`
- `core/step1_extract_compat.py` solo per gli helper di compatibilita, non come backbone concettuale.

### Sperimentali

Moduli non sorgente di verita, da usare solo in attivazioni esplicite.

- `core/soap_unified_extract.py`

### Backup e tooling

Moduli non runtime.

- `tools/step1_attuale_backup/*`
- script `tools/` di audit, compare o profiling Step 1

## Artefatti persistiti

Per ridurre l'ambiguita, ogni artefatto deve avere un ruolo esplicito.

### Artefatto clinico strutturato principale

- `step1_clinical_extract_json`

Ruolo:

- output strutturato Step 1 riusabile;
- base per sync e proiezione SOAP;
- payload di estrazione piu vicino alla verita clinica strutturata.

### Documento derivato normalizzato

- `clinical_source_json`

Ruolo:

- documento derivato dal Step 1 per uso di repository, carry-forward e proiezioni downstream;
- non deve introdurre contenuto nuovo non presente nello Step 1 o nel grezzo canonico.

### Snapshot / cache

- `step1_snapshot_json`
- `testo_colloquio_pulito`

Ruolo:

- supporto a reuse, auditing e UX;
- non devono competere concettualmente con lo Step 1 strutturato.

## Regole architetturali

### Regola 1. Step 1 first

La pipeline canonica parte dallo Step 1.

La costruzione SOAP non deve essere il punto che sostituisce l'estrazione Step 1, ma il punto che la consuma.

### Regola 2. Un solo percorso di produzione

In produzione il default deve essere:

- Step 1 canonico attivo;
- legacy bypass disattivato;
- moduli sperimentali disattivati.

### Regola 3. Un solo lessico

Parlare nel codice e nella documentazione di:

- `step1_parsed` come artefatto strutturato principale;
- `clinical_source` come derivato normalizzato;
- `legacy_direct` come bypass;
- `unified_extract` come sperimentale.

Evitare naming che faccia sembrare equivalenti oggetti con ruoli diversi.

### Regola 4. Fatti prima della narrativa

La narrativa e derivata. Gli slot e i fatti clinici vengono prima.

### Regola 5. Nessuna contaminazione cross-case

Nessun modulo puo importare contesto semantico da altri colloqui se non esplicitamente agganciato al paziente e al repository clinico previsto.

### Regola 6. ASR rumoroso non diventa verita clinica

Frammenti sporchi, monchi o privi di contenuto clinico non devono popolare da soli timeline o anamnesi.

## Policy di configurazione

Produzione allineata a aNETomy_2.2 (analisi diretta veloce):

- `ANETOMY_LEGACY_DIRECT_SOAP=1` (default)
- `ANETOMY_STEP1_CLINICAL_EXTRACT=1` (disponibile se si disattiva il direct)
- `ANETOMY_SOAP_UNIFIED_EXTRACT=0`
- `ANETOMY_SOAP_BODY_FROM_STEP1=1` (rilevante solo con Step 1-first)

Con `LEGACY_DIRECT=1`: grezzo → SOAP Gemini; il referto a sezioni
(ANAMNESI/OBIETTIVO/ASSESSMENT/PLAN) viene ricostruito dalla SOAP in `testo_colloquio_pulito`.

Per tornare a Step 1-first: `ANETOMY_LEGACY_DIRECT_SOAP=0`.

## Cleanup backlog consigliato

1. mantenere una sola pipeline di produzione esplicita;
2. isolare meglio i moduli legacy sotto naming/area dedicata;
3. chiarire definitivamente il ruolo dei quattro artefatti persistiti;
4. ridurre il numero di moduli Step 1 che fanno post-processing sovrapposto;
5. rimuovere o archiviare i backup non runtime una volta completata la migrazione.

## Decisione corrente

Da questo momento la tassonomia operativa del progetto e:

- produzione: analisi diretta grezzo → SOAP (come 2.2), con referto a sezioni ricostruito;
- opt-in: pipeline Step 1-first (`ANETOMY_LEGACY_DIRECT_SOAP=0`);
- sperimentazione: unified extract, solo opt-in;
- sorgente strutturata (se Step 1 attivo): `step1_clinical_extract_json`;
- derivato di repository: `clinical_source_json`.
