# Step 1 Cleanup Backlog

Questo backlog traduce la tassonomia canonica in azioni di consolidamento concrete.

Riferimento architetturale: `docs/STEP1_TASSONOMIA_CANONICA.md`.
Audit operativo: `docs/STEP1_CALLSITE_AUDIT.md`.

## Obiettivo

Ridurre l'ambiguita della pipeline Step 1 senza rompere il runtime, procedendo per isolamento semantico, consolidamento e solo infine rimozione.

## Fase 1 - Gia eseguita

- definita la tassonomia canonica Step 1;
- reso il runtime default coerente con pipeline Step 1-first;
- collegata la tassonomia alla documentazione esistente.

## Fase 2 - Isolamento semantico

Obiettivo: rendere immediatamente riconoscibili i moduli canonici, legacy e sperimentali.

Azioni:

- rafforzare docstring e commenti nei moduli `legacy` e `experimental`;
- evitare nuovi import "trasversali" che mischino runtime canonico e runtime legacy;
- trattare il legacy solo come bypass esplicito.

## Fase 3 - Consolidamento della pipeline canonica

Obiettivo: ridurre le sovrapposizioni nella famiglia Step 1.

Priorita alta:

1. chiarire il ruolo canonico di `step1_clinical_extract_json`;
2. chiarire il ruolo derivato di `clinical_source_json`;
3. ridurre i post-process che operano sugli stessi slot in moduli diversi;
4. separare nettamente:
   - extract
   - sanitize
   - persist
   - project
   - sync

## Fase 4 - Isolamento del legacy

Moduli da mantenere ma considerare non canonici:

- `core/legacy_direct_soap.py`
- `core/legacy_storia_baseline.py`

Azioni suggerite:

- mantenerli attivi solo tramite flag dedicata;
- evitare che la documentazione generale li presenti come default;
- in futuro valutare collocazione in area `legacy/` o naming ancora piu esplicito.

## Fase 5 - Isolamento dello sperimentale

Modulo:

- `core/soap_unified_extract.py`

Azioni suggerite:

- mantenerlo disattivato di default;
- non usarlo come riferimento concettuale per la pipeline di produzione;
- valutarne il mantenimento solo se dimostra superiorita rispetto al path canonico.

## Fase 6 - Artefatti persistiti da razionalizzare

Artefatti presenti:

- `step1_clinical_extract_json`
- `clinical_source_json`
- `step1_snapshot_json`
- `testo_colloquio_pulito`

Decisione corrente:

- sorgente strutturata primaria: `step1_clinical_extract_json`
- derivato normalizzato/repository: `clinical_source_json`
- snapshot/cache: `step1_snapshot_json`
- supporto UX/reuse: `testo_colloquio_pulito`

Azioni suggerite:

1. verificare che nessun branch runtime tratti `testo_colloquio_pulito` come equivalente clinico pieno di Step 1;
2. limitare gli scenari in cui `clinical_source_json` sostituisce direttamente il parsed Step 1;
3. documentare per ogni artefatto:
   - chi lo scrive
   - chi lo legge
   - quando e autorevole

## Fase 7 - Candidati a revisione mirata

### Canonici da consolidare prima

- `core/clinical_extract_step1.py`
- `core/step1_pipeline.py`
- `core/step1_slot_completeness.py`
- `core/colloquio_canonical_repository.py`
- `core/step1_soap_sync.py`
- `services/gemini_service.py`

### Supporting da ricondurre sotto ownership chiara

- `core/anamnesi_remota_estrazione.py`
- `core/motivo_consulto_estrazione.py`
- `core/lateralita_chiarimenti_anamnesi.py`
- `core/interventi_motivazioni_chiarimenti.py`
- `core/step1_estratto_reorganize.py`
- `core/step1_storia_filter.py`
- `core/step1_reperti_filter.py`

### Da non trattare come runtime

- `tools/step1_attuale_backup/*`
- script `tools/` di compare, audit e profiling

## Criterio per rimozioni future

Un modulo puo essere candidato a rimozione solo se:

1. non e nel runtime canonico;
2. non e richiesto come fallback esplicito;
3. non e unico possessore di una regola ancora valida;
4. ha test o call-site che dimostrano la sua inutilita;
5. la sua responsabilita e stata assorbita altrove.

## Prossima mossa consigliata

La prossima fase utile non e ancora una rimozione massiva.

E questa:

1. inventario call-site dei moduli `legacy` e `experimental`;
2. tabella "chi scrive / chi legge" per ogni artefatto persistito Step 1;
3. consolidamento dei post-process Step 1 ridondanti prima di qualsiasi delete.
