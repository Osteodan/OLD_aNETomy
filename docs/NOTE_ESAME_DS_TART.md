# Note d'esame → DS / TART — contratto e stabilità

> **Obiettivo di prodotto:** stessa grezzo + stesse note operatore → **stessa lista DS/TART**.
> La oscillazione 519→521→522 (es. 17→8→2 nodi) **non è varianza LLM accettabile**:
> è un **bug di architettura** (autorità DS legata alla forma libera dell’output Gemini).

Vedi anche: `docs/SOAP_FACTS_PIPELINE.md`, `core/soap_ssot_objective.py`,
`core/ds_da_note_esame.py`, `core/note_esame_ds_engine.py`.

---

## 1. Modello di autorità (oggi vs target)

| Layer | Ruolo | Autorità DS? |
|-------|--------|--------------|
| `note_operatore` / note cliniche | Reperti dettati dal clinico | **Sì** (fonte primaria stabile) |
| Finding tipizzati O (`ExamFinding` / facts) | Estratti deterministici da grezzo clinico + note | **Sì** (target) |
| `objective.osservazioni_esame` | **SSOT testuale** bullet «Distretto: …» | **Sì** (unica coda verso DS oggi) |
| `Palpazione` / `Movimenti` / `segni_clinici` / lim strutturali | Alias Gemini / viste | **No** — solo input al harvest, poi confluiscono in note |
| `disfunzioni_somatiche` Gemini libere | Ipotesi | **No** → `origine=anamnesi_colloquio` (Sospetta), non sostituiscono note→DS |
| Subjective (HPI/ADL) | Voce paziente | **No** |
| P3 / ADL | Attività di vita | **No** (TART ≠ P3) |
| Assessment / Plan | Giudizio / piano | **No** |

**Path obbligatorio TART:** finding d'esame → note canoniche → elenco DS
(`origine=note_esame_tart`). I parametri TART restano su note→DS; **mai** codici P3.

---

## 2. Tabella IN / OUT — cosa può entrare in note d'esame

Corpus-general (ogni colloquio). Niente stringhe paziente-specifiche.

### IN (genera o mantiene bullet in `osservazioni_esame` → candidati DS)

| Famiglia | Esempi | → DS? |
|----------|--------|-------|
| Palpazione / tessuto | dolorabilità, tensione, ipertono, trigger, sticky, fasciale | Sì se ancorabile a nodo |
| TART esplicito | `Distretto: TART 2 (moderato) su …` | Sì (grado operatore) |
| Test ortopedici / manovre | Jobe, Neer, Hawkins, empty-can, Lasegue, Spurling ± pos/neg | Sì se strutturale/positivo ancorabile; neg/normale → no DS |
| ROM / mobilità **osservata in seduta** con sede | «estensione ginocchio limitata dx», «ROM spalla ridotto» | In note; DS solo se c’è marker strutturale o test positivo (funzionale puro → lim, non obbliga DS) |
| Asimmetrie strutturali d’esame | valgismo, rotazione bacino, spalla alta osservata | Sì se ancorabile |
| Imaging citato come reperto obiettivo | «RM: lesione …» in contesto O | Opz. in note/segni; DS solo se clinico decide (non inventare da sola RM) |

### OUT (vietato in note d'esame / non genera DS automatica)

| Famiglia | Dove va |
|----------|---------|
| HPI / «riferisce…» / dialogo ASR paziente | **S** |
| ADL / difficoltà quotidiane (calzini, vassoio, carico come QoL) | **P3** / `limitazioni_funzionali` (ADL), non TART |
| Piano terapeutico, homework, «prossima seduta» | **P** |
| Giudizio sintetico («quadro in risoluzione», ipotesi) | **A** (`osservazioni_generiche`) |
| Metadati dizionario TART (`Termine:`, `Contesto: «…»`) | Drop (`osservazioni_esame_referto`) |
| Setting procedurale («decubito supino», «paziente esaminato») | Drop / non distretto |
| Stub ASR tronchi («… Granc.») | Drop |
| Normale / test negativo esplicito | Note opz.; **no** DS auto |

---

## 3. Perché oggi le ri-analisi divergono (bug)

1. Gemini scrive reperti in chiavi diverse (`osservazioni_esame` vs `Palpazione` /
   `Movimenti` vs prosa in `segni_clinici`) → harvest parziale → DS collassa o gonfia.
2. Il testo libero O cambia tra run (stesso grezzo) → parser note→nodo vede input diversi.
3. DS «Automatiche» / anamnestiche da LLM possono restare in lista accanto alle note→DS,
   confondendo il conteggio «selezione DS» in UI.
4. Non esiste ancora un **fingerprint di stabilità** fallibile in CI su grezzo+note fissi.

Conclusione: **non** «accettare varianza LLM»; **spegnere** l’autorità della forma libera O
sulla selezione DS.

---

## 4. Architettura raccomandata: **ibrido (C)** con motore dedicato

| Opzione | Pro | Contro | Verdetto |
|---------|-----|--------|----------|
| **A** Solo rafforzare `ds_da_note_esame` | Basso rischio, già in produzione | Resta dipendente da cosa Gemini mette (anche dopo confluisci) | Necessario ma **non sufficiente** |
| **B** Solo agente LLM «estrai finding» | Capisce prosa | Nuova varianza; costo; fail-open pericoloso | **No** come autorità |
| **C Ibrido** — motore dedicato deterministico | Stesso input → stesso output; allinea a facts→compile | Serve wiring + test stabilità | **Sì — percorso ufficiale** |

### Motore dedicato (`core/note_esame_ds_engine.py`)

```
grezzo clinico + note_operatore
        │
        ▼
[1] extract finding O (deterministico: extract_exam + note cliniche)
        │  ExamFinding[]  (sede, lato, kind, testo, structural?)
        ▼
[2] harvest alias Gemini (Palpazione/Movimenti/segni/lim strutturali)
        │  → candidati; se seed << harvest attestato → anti-wipe merge (union)
        ▼
[3] materializza osservazioni_esame canoniche (sorted + dedupe)
        │  SSOT testuale stabile
        ▼
[4] compile DS/TART  (ds_da_note_esame — idempotente)
        │  origine=note_esame_tart + manuali/anamnesi conservate
        ▼
[5] gate anti-collapse + fingerprint_ds_stabile
        │  DS collassa vs domini attestati → warn + recover merge/re-sync
```

- **LLM Gemini SOAP O**: prosa per PDF/UI; **non** decide il set DS.
- **Micro-agente** (come OMS): al massimo disambiguazione nodo master su finding già
  tipizzato, con veto hard + defer — **mai** inventare finding.
- Analogia: facts→compile S / prosa reviewer = polish; qui **compile DS** è il nucleo.

### Wiring produzione (fasi)

| Fase | Azione | Rischio |
|------|--------|---------|
| **F0** ✅ | Doc + motore stub: harvest unificato → sync esistente; test idempotenza | Basso |
| **F1** ✅ | Post-Gemini: `allinea_ds_stabile` via `allinea_objective_ssot` | Basso |
| **F2** ✅ | Seed note da `extract_exam` + `note_operatore` **prima** di fidarsi di O Gemini; con seed → autorità SSOT (no alias) | Medio |
| **F2b** ✅ | Anti-wipe merge + gate anti-collapse (`fingerprint_exam_domains`) — 524-class corpus-wide | Medio |
| **F3** ✅ | Gate `verifica_ds_stabile_su_fonti` / test fingerprint ×2 + varianti O | Basso |
| **F4** | Opz. micro-agente solo su ambiguità nodo (flag off di default) | Basso |

---

## 5. Contratto di stabilità (MUST)

1. **Idempotenza:** `allinea_ds_stabile(allinea_ds_stabile(soap))` non cambia
   `fingerprint_ds_stabile`.
2. **Indipendenza dalla forma chiave:** stesso contenuto clinico in
   `osservazioni_esame` **oppure** solo in `Palpazione`/`Movimenti` → stesso fingerprint DS
   (dopo harvest).
3. **Indipendenza da ri-analisi LLM:** a parità di grezzo + `note_operatore`, due run
   (anche con O Gemini diverso) devono produrre lo stesso set
   `{nodo_specifico, tart}` per le DS `note_esame_tart` (le Sospettate anamnestiche
   possono differire e **non** contano come selezione palpatoria).
4. **UI «DS selezionate»:** solo `note_esame_tart` + validate/manuali operatore
   (`ds_selezionata_in_obiettivo` già distingue Sospetta).
5. **Anti-wipe / anti-collapse (524-class, corpus-wide):** vedi §5.1.

### 5.1 Contratto anti-collapse (MUST)

Classe di bug: seed `extract_exam` magro (es. solo impingement) + `replace_authority`
che **cancella** note O già ricche (Palpazione / lim / segni) attestati nel grezzo
→ DS collassa a 1–2 nodi. Non è tolleranza LLM: è perdita di autorità esame.

| Regola | Comportamento |
|--------|----------------|
| **Anti-wipe merge** | Prima del replace: harvest da chiavi O exam-like. Se seed (righe **o** `fingerprint_exam_domains`) è **strettamente più magro** dell'harvest **attestato** in grezzo/note → **union** in `osservazioni_esame`, non blind replace. |
| **Evidence-gated** | Si mergiano solo righe con segnale finding + token/dominio presenti nel grezzo/note. Mai HPI («riferisce»), mai finding non attestati (no inventare). |
| **Gate invariante** | Dopo sync note→DS: se `count_ds_note_esame` collassa vs domini/righe attestati (`ds_collapse_vs_attested`) → `logger.warning` + recover (re-merge + re-sync una volta). |
| **Metrica** | `fingerprint_exam_domains(lines)` = token anatomici/strutturali sorted; metadati su objective: `_note_esame_anti_wipe`, `_note_esame_anti_collapse`, `_note_esame_harvest_attested_n`. |
| **TART ≠ P3** | Invariato: ADL resta P3; finding strutturali restano note→DS. |
| **SOAP facts cutover** | Resta OFF; nessun cutover ON da questo contratto. |

Regressione obbligatoria: ≥2 colloqui sintetici diversi (cervicale multi-finding vs
lombare+ginocchio+ATM) in `tests/test_note_esame_ds_engine.py` — thin seed + O rumoroso
non deve produrre `DS << domini attestati`; stesso grezzo+note → fingerprint stabile ×2.

---

## 6. Moduli e confini

| Modulo | Responsabilità |
|--------|----------------|
| `core/note_esame_ds_engine.py` | Contratto IN/OUT, harvest, materialize, fingerprint, entry `allinea_ds_stabile` |
| `core/ds_da_note_esame.py` | Parse riga → TART → nodo master; merge/purge |
| `core/osservazioni_esame_referto.py` | Scrub dialogo/metadati; prosa referto |
| `core/soap_ssot_objective.py` | Hook unico `allinea_objective_ssot` → chiama motore |
| `core/soap_strangler/extract_exam.py` + `compile_o.py` | Fatti tipizzati (F2+) |
| `core/soap_prosa_reviewer.py` | Solo prosa; **non** crea/purge DS |

---

## 7. Stato implementativo

1. ✅ Harvest F1 + seed F2 in `core/note_esame_ds_engine.py`.
2. ✅ Wiring: `allinea_objective_ssot(..., grezzo=, note_operatore=)` e
   `applica_motori_soap_corpus` (o_mode=export) passano grezzo/note.
3. ✅ Fixture stabilità A/B in `tests/test_note_esame_ds_engine.py`
   (`verifica_ds_stabile_su_fonti`).
4. ✅ F2b anti-wipe + gate anti-collapse + regressione E/F (cervicale vs
   lombare+ginocchio+ATM) e ASR C/D (524 diarization).
5. Prossimo: micro-agente nodo (F4, opt-in) solo su ambiguità master.

---

## 8. Checklist rapida IN/OUT (per prompt e review)

```text
□ Il bullet descrive un reperto di LETTINO/TEST (non «il paziente riferisce»)?
□ C’è sede anatomica (e lato se attestato)?
□ Non è solo ADL/P3?
□ Non è piano o assessment?
□ Se strutturale → deve comparire in osservazioni_esame e avere ≥1 DS (gate O_NOTE_DS_GAP)
□ Se funzionale puro → limitazioni_funzionali, non obbliga DS
```
