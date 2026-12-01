# SOAP evolutiva: correzioni di sistema (riferimento)

Documento di progetto: lezioni apprese da casi reali (es. percorso multi-visita con `problemi_clinici` incoerenti o assenti) e come il pipeline le gestisce. **Non dipende dalla chat**: aggiornare questo file se cambiano regole o file chiave.

## Flusso operativo tipico (operatore)

- Cancellare le analisi registrate e **rianalizzare dal colloquio nello storico** è un uso valido: le nuove esecuzioni passano dal **pipeline attuale** (`GeminiService` → `SOAPValidator` → salvataggio).
- Dopo modifiche al validatore o a `gemini_service.py`, **non serve** “ricordare” nulla a mano: basta rianalizzare.

## Problemi riscontrati e mitigazioni nel codice

| Problema | Causa tipica | Mitigazione |
|----------|----------------|---------------|
| `assessment.problemi_clinici` assente in UI / JSON | Il modello restituisce `null`; in Python `'problemi_clinici' in assessment` è vero ma il valore è `None` → il validatore poteva andare in errore e `gemini_service` ripristinava la SOAP **grezza** con `null`. | `SOAPValidator._assicura_assessment_e_problemi_clinici` all’inizio di `valida_e_corregge_soap_evolutiva`. |
| Lista problemi vuota ma ipotesi presenti | Output LLM parziale. | `SOAPValidator._compila_problemi_da_ipotesi_se_vuoto`. |
| Due voci con lo stesso `problema_n` | Output LLM. | `SOAPValidator._dedup_problema_n` in chiusura. |
| Definizioni di sintomi/problemi **sovrapponibili** (stesso contenuto in più voci) | Modello ripete formulazioni tra problemi attuali, o tra ipotesi e problemi. | `SOAPValidator._merge_problemi_attuali_simili` (soglia 0.78) + `_riduci_ipotesi_e_nuovi_motivi_ridondanti`; i codici ICD vengono riallineati tramite `_remap_codici_problema_n` in `gemini_service` dopo il merge. |
| Stesso **distretto** (es. ginocchio sx), sintomi **diversi** tra voci (dolore vs prurito/gonfiore) | Overlap lessicale basso → merge 0.78 non scatta. | `SOAPValidator._stesso_distretto_anatomico` + unifica descrizione; prompt evolutivo: un problema attuale per sede con evoluzione integrata. |
| `stato_evolutivo` assente su `problemi_clinici` | Modello o dati vecchi. | `SOAPValidator._assicura_assessment_e_problemi_clinici` → default `non_valutabile`. In merge stesso distretto si conserva uno dei due stati validi. |
| `fonte_codifica` assente su `classificazione_icd` | Modello o dati vecchi. | `assicura_classificazione_icd_voci` dopo dedup codici in `gemini_service` (analisi principale ed evolutiva). |
| **Voce terapista** nel Soggettivo (`descrizione_sintomi`) | Trascrizione mista o modello che sintetizza in terza persona clinica. | `core/soap_subjective_lint.py`: pattern estesi + `strip_therapist_voice_from_text` / `strip_therapist_voice_from_subjective_dict`; chiamato da `SOAPValidator._depura_voce_terapista_subjective` e dalla riparazione minima. Eccezioni per «mi ha detto il terapista…» (voce paziente). |
| Eccezione durante validazione completa | Qualsiasi errore nel validatore. | In `gemini_service`: dopo `except`, `SOAPValidator.ripara_struttura_assessment_minima` sulla SOAP. |
| Dati già salvati prima delle fix | DB storico. | Script `tools/repair_soap_problemi_db.py` (riparazione **minima**, non dipende dall’ordine delle analisi nel DB). |
| `plan.suggerimenti_terapeutici` assente | Analisi precedenti al campo. | `SOAPValidator._assicura_plan_struttura_minima` → default `[]`. Prompt: separato da indicazioni esplicite del terapista (`raccomandazioni_immediate`, ecc.). |

**S / P (prompt minimo):** in evolutivo, `storia_clinica` = contesto anamnestico già noto; `descrizione_sintomi` = voce paziente per la seduta corrente. `plan.suggerimenti_terapeutici` = solo proposte orientative non citate dal terapista (o `[]`).

**Assessment — evoluzione e codici:** ogni `problemi_clinici[]` può avere `stato_evolutivo` (`risolto` \| `in_risoluzione` \| `stabile` \| `peggiorato` \| `in_peggioramento` \| `non_valutabile`). Se mancante o non valido → `SOAPValidator` imposta `non_valutabile`. Ogni voce in `classificazione_icd` ha `fonte_codifica`: `sintomi_anamnesi` (ICD da S/storia) o `funzionamento_o_a` (ICF da limitazione/partecipazione coerente con O+A); se assente → `assicura_classificazione_icd_voci` in `gemini_service` (euristica su testo + default `sintomi_anamnesi`).

## File e punti d’ingresso

- `features/soap_validator.py` — `valida_e_corregge_soap_evolutiva`, `ripara_struttura_assessment_minima`
- `services/gemini_service.py` — dopo generazione SOAP, validazione + fallback
- `tools/repair_soap_problemi_db.py` — aggiorna `analisi_soap` già persistita
- (script audit one-off rimossi: vedi `docs/SOAP_STRANGLER_PURGE.md`)

## Limiti noti (non risolti solo con normalizzazione)

- **Numerazione `problema_n` vs `codici_icd`**: se il modello produce elenco problemi non allineato ai codici (ordine o numeri saltati), serve coerenza lato **prompt**, **post-processing** dedicato, o rianalisi. La deduplica evita duplicati sullo stesso numero, ma **non** rinumerizza tutta la lista in modo da aggiornare anche i codici.
- **`stato_temporale` sui codici**: logica in `AnalisiModel` al salvataggio; va valutato rispetto al numero di visite, separatamente dalla lista `problemi_clinici`.

## Manutenzione

Chi modifica la SOAP evolutiva dovrebbe:

1. Garantire che `problemi_clinici` sia **sempre** una lista dopo il validatore (mai `null`).
2. Evitare di introdurre controlli del tipo `if 'problemi_clinici' not in assessment` senza gestire `None`.
3. Preferire test su un paziente di prova con più colloqui dopo cambiamenti al validatore.
