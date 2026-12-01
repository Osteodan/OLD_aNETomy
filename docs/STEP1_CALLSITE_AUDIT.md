# Step 1 Call-Site Audit

Audit dei punti di chiamata reali della famiglia Step 1, legacy e experimental.

Riferimenti:

- `docs/STEP1_TASSONOMIA_CANONICA.md`
- `docs/STEP1_CLEANUP_BACKLOG.md`

## Sintesi esecutiva

Il codice `legacy` non e morto: e ancora agganciato a orchestrazione, generazione SOAP, sincronizzazione e dashboard.

Quindi:

- oggi non e prudente cancellarlo;
- oggi e prudente isolarlo meglio;
- l'eliminazione richiede prima un disaccoppiamento dei call-site.

Anche gli artefatti persistiti Step 1 non sono equivalenti: ciascuno ha lettori e scrittori diversi, quindi vanno razionalizzati con una matrice di ownership prima di qualsiasi merge o delete.

Aggiornamento di strutturazione:

- i gate centrali di runtime sono stati ricondotti a `core/step1_runtime_policy.py`;
- il modulo `legacy_direct_soap` non e piu il punto concettuale da cui il core del sistema deriva le decisioni principali di routing.

## 1. Audit call-site: `legacy_direct_soap`

### Ruolo

Bypass runtime che salta il vero Step 1 e invia la trascrizione verso il path SOAP.

### Call-site trovati

#### Runtime/orchestrazione

- `core/clinical_analysis_pipeline/session.py`
  - gate iniziale `is_legacy_direct_soap_enabled()`
  - se attivo, usa `text_for_gemini_direct()` e salta lo Step 1
- `core/clinical_analysis_pipeline/runner.py`
  - influenza il comportamento di precompilazione SOAP
- `services/gemini_service.py`
  - influenza modalita di analisi
  - influenza intro/prompt
  - influenza decisione su `effective_use_step1_soap_body()`
- `reingegnerizzazione_v2/ui/analysis_params.py`
  - usa la modalita legacy per parametri UI
- `core/soap_ai_stability.py`
  - usa il flag legacy in logiche di stabilita
- `core/step1_soap_sync.py`
  - legge la modalita legacy dentro il sync

#### Test

- `tests/test_legacy_direct_soap.py`
- `tests/test_step1_soap_sync.py`
- `tests/test_anamnesi_remota_estrazione_generale.py`

### Conclusione

`legacy_direct_soap` e ancora accoppiato ai nodi centrali del runtime.

Decisione:

- **non eliminabile ora**
- **isolabile semanticamente**
- **candidato a disaccoppiamento fase successiva**

## 2. Audit call-site: `legacy_storia_baseline`

### Ruolo

Compatibilita per ricostruire anamnesi/baseline quando il percorso legacy direct non produce una storia clinica sufficiente.

### Call-site trovati

#### Runtime

- `services/gemini_service.py`
  - integrazione baseline legacy in almeno due rami principali
- `ui/dashboard.py`
  - arricchimento SOAP per codici
  - fallback con `step1_sintetico_da_trascrizione()`
- `core/step1_soap_sync.py`
  - riconosce o richiama supporti legacy

#### Test

- `tests/test_legacy_storia_baseline.py`
- `tests/test_anamnesi_remota_estrazione_generale.py`

### Conclusione

`legacy_storia_baseline` e usato non solo in fase di generazione, ma anche a valle in dashboard e sync.

Decisione:

- **non eliminabile ora**
- va **progressivamente sostituito** da una baseline derivata dallo Step 1 canonico

## 3. Audit call-site: `soap_unified_extract`

### Ruolo

Percorso sperimentale di estrazione unificata organizzata per bucket SOAP.

### Call-site trovati

#### Runtime

- `services/gemini_service.py`
  - branch `_should_use_soap_unified_extract()`
  - chiamata `_gemini_soap_unified_extract()`
- `core/clinical_analysis_pipeline/runner.py`
  - proiezione `project_unified_extract_to_analisi_soap()` quando il parsed contiene `_soap_unified_extract`

#### Test

- `tests/test_soap_unified_extract.py`

### Conclusione

`soap_unified_extract` e molto meno invasivo del legacy, ma e ancora agganciato al runtime tramite branch espliciti.

Decisione:

- **mantenere disattivato**
- **non usare come riferimento concettuale**
- possibile candidato futuro a rimozione se il path canonico Step 1-first copre tutti i casi

## 4. Audit artefatti persistiti Step 1

## `step1_clinical_extract_json`

### Scrittori

- `services/gemini_service.py`
  - persistenza e riscrittura del JSON Step 1
- `models/colloqui.py`
  - colonne e reset

### Lettori

- `core/colloquio_canonical_repository.py`
  - reuse-vs-run decision
- `models/analisi.py`
  - recupero Step 1 per persistenza analisi e codici
- `ui/dashboard.py`
  - rilettura e supporto UI
- `core/anamnesi_master_core.py`
- `core/step1_soap_sync.py`
- `core/cmr_supervisione.py`
- test e tooling vari

### Stato

- e il miglior candidato a **sorgente strutturata primaria**
- e gia fortemente usato come riferimento runtime

## `clinical_source_json`

### Scrittori

- `core/clinical_extract_step1.py`
  - costruzione del documento derivato
- `core/colloquio_canonical_repository.py`
  - persistenza dopo Step 1
- `services/gemini_service.py`
  - passaggio verso persistenza finale
- `models/analisi.py`
  - salvataggio sull'analisi

### Lettori

- `models/analisi.py`
- `ui/dashboard.py`
- `ui/profilo_paziente_panel.py`
- `core/cmr_supervisione.py`
- `core/codici_anamnesi_baseline.py`
- `core/legacy_storia_baseline.py`
- `core/percorso_clinico_profilo.py`

### Stato

- e un **derivato normalizzato** molto usato a valle
- non dovrebbe competere concettualmente con il parsed Step 1 grezzo

## `step1_snapshot_json`

### Scrittori

- `models/colloqui.py`

### Lettori

- `models/colloqui.py`
- `ui/pages_management.py` per reset
- tooling mirato

### Stato

- sembra un artefatto di snapshot/cache
- molto meno centrale come sorgente clinica

## `testo_colloquio_pulito`

### Scrittori

- `services/gemini_service.py`
- `models/colloqui.py`
- `ui/pages.py` per editing/aggiornamento manuale

### Lettori

- `core/colloquio_canonical_repository.py`
- `models/analisi.py`
- `ui/dashboard.py`
- `core/step1_soap_sync.py`

### Stato

- e un testo organizzato utile per reuse e UX
- non deve essere trattato come equivalente completo dello Step 1 strutturato

## 5. Decisioni consigliate dopo l'audit

### Tenere come primario

- `step1_clinical_extract_json`

### Tenere come derivato

- `clinical_source_json`

### Tenere come cache/snapshot

- `step1_snapshot_json`
- `testo_colloquio_pulito`

### Non rimuovere ancora

- `core/legacy_direct_soap.py`
- `core/legacy_storia_baseline.py`
- `core/soap_unified_extract.py`

## 6. Ordine di bonifica consigliato

1. togliere dipendenze runtime da `legacy_direct_soap` nei punti di orchestrazione;
2. spostare la ricostruzione baseline su fonti Step 1 canoniche, riducendo `legacy_storia_baseline`;
3. limitare `soap_unified_extract` a test/lab o archiviarlo se non serve;
4. esplicitare in codice, per ogni artefatto persistito, se e:
   - source of truth
   - derived document
   - cache
   - editable text support

## 7. Esito

Il sistema e ora meglio tassonomizzato, ma la rimozione reale del superfluo richiede ancora un passaggio di disaccoppiamento tecnico.

La bonifica corretta non e "cancellare i file legacy", ma:

- togliere ai file legacy la responsabilita nel runtime principale;
- far diventare il runtime canonico autosufficiente;
- solo dopo archiviare o rimuovere.
