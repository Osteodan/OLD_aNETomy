# SOAP corpus gate — regressione corpus-wide

> **Nota strangler:** questo gate resta rete di sicurezza sul path attuale.
> Non è la verità finale della nuova architettura (fatti clinici → compilatore SOAP →
> gate fail-closed). Vedi `docs/SOAP_STRANGLER_PURGE.md` (sezione «Da ritirare al cutover»).

Gate **deterministico** (no LLM) per evitare regressioni S/O/A su tutti i colloqui, non su un singolo caso.

## Lancio

```bash
# Offline (fixture multi-pattern, sempre)
pytest tests/test_soap_corpus_gate.py -q

# Con campionamento DB locale (default limit=50; override ANETOMY_CORPUS_GATE_DB_LIMIT)
set ANETOMY_CORPUS_GATE_DB=1
pytest tests/test_soap_corpus_gate.py -q

# Path DB custom
set ANETOMY_CORPUS_GATE_DB_PATH=C:\path\to\anetomy_database.db
pytest tests/test_soap_corpus_gate.py -q
```

Modulo: `core/soap_corpus_gate.py`  
Test: `tests/test_soap_corpus_gate.py`

## Contratto (marker)

| Codice | Fail se… |
|---|---|
| `S_STUB` | `Distretto: Dolore/Fastidio` nudo |
| `S_APR_MASHUP` | Due+ starter APR nello stesso bullet (no FP su frattura+intervento / incidente+trauma stesso evento) |
| `S_LEAK_OAP` | Dump SUBJECTIVE/O/A/P o jargon TART in S |
| `S_DOMAIN_GAP` | Qualsiasi dominio sintomatico grezzo attestato assente da S (no tolleranza len−1) |
| `O_PALP_IN_LIM` | Palpazione/TART in `limitazioni_funzionali` |
| `O_FUNZ_IN_NOTE` | Limitazione funzionale solo in note/segni |
| `O_NOTE_DS_GAP` | Reperto **strutturale** in note d'esame senza nodo DS corrispondente (funzionale puro escluso) |
| `A_LAT_FLIP` | Lato A opposto a S con canone grezzo/O concordante (no FP su A bilaterale) |
| `IDEM_SO` | Motori ×2 cambiano S+O |

### Note → DS (confine)

| Path | DS |
|---|---|
| Pulisci testo O / heal | **Freeze** nodi esistenti (`sync_ds=False`) |
| Export / PDF / consolidate / rianalisi | **Sync** note→DS obbligatorio (chiude `O_NOTE_DS_GAP`) |

Funzionale puro in note (mobilità, carico, vassoio) **non** obbliga DS. Reperti palpatori/strutturali sì.

## Entry point motori (obbligatori)

| Path prodotto | Hook |
|---|---|
| Rianalisi / post-Gemini | `finalizza_s_extract_quality_su_soap` + `consolidate_objective_sections` |
| Sync Step1→SOAP | `applica_motori_soap_corpus(..., o_mode="consolidate")` in coda |
| Open / Pulisci testo O | `heal_objective_quality_inplace` → `allinea_objective_ssot(sync_ds=False)` — freeze DS |
| Export / PDF / rianalisi | `sanitize_soap_for_export` / consolidate → S finalize + `allinea_objective_ssot(sync_ds=True)` — copertura note→DS |

Hook unico di comodo: `core.soap_corpus_gate.applica_motori_soap_corpus`.

O testo: **solo** `canonizza_objective_o` (atomizza → classifica → stem → laterality → render). Nessuna catena parallela scrub→formatta→promote.

## Inventario grezzi

| Sorgente | Dove |
|---|---|
| DB locale | `data/anetomy_database.db` (o root legacy) — tabelle `colloqui` (`testo_colloquio_grezzo` / `testo_colloquio` / `testo_colloquio_pulito`), `analisi` (`analisi_soap`) |
| Scan tool | `python tools/scan_step1_corpus.py` |
| Fixture gate | `synthetic_corpus_samples()` in `core/soap_corpus_gate.py` (≥5 pattern) |
| Test legacy caso-specifici | `tests/test_soap_465_*`, `test_soap_extract_quality` CORPUS_A/B/C, coverage/conformità gate |

Regola workspace: ~87 colloqui usabili con grezzo `len>~500` — il gate DB li campiona quando il file è presente.

## Limiti (senza LLM)

Il gate **non** garantisce:

- Completezza narrativa HPI (onset/ADL/nuance) oltre marker regex
- Qualità generazione Gemini / inventario Step1 LLM
- Coerenza clinica profonda A/P oltre flip laterality e leak
- Che ogni dominio concomitante abbia prosa fluida “da referto”

Garantisce invece: anti-stub, APR atomici, classifica slot O, idempotenza motori, no leak OAP in S, no flip laterality S↔A quando il lato è esplicito.
