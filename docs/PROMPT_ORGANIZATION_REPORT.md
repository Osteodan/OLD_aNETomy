# Report organizzazione prompt – Analisi SOAP / Gemini

**Scopo:** descrivere in modo strutturato come è organizzato il prompt in `services/gemini_service.py`, per supportare ottimizzazioni (riduzione lunghezza, ridondanze, velocità) e tracciare le **regole aggiornate** (Subjective evolutivo, checklist, post-process red flag).

**File sorgente principale:** `services/gemini_service.py`  
**Pipeline collegata:** `services/analysis_service.py` (normalizzazione `red_flags` + `stato_suggerimento`)

**Ultimo allineamento al codice:** `PROMPT_PIANO_CHECKLIST_COMPATTA` (punti **0** Subjective, **0b** Objective con `osservazioni_esame` vs `assessment.osservazioni_specifiche`, **1–5** piano/classificazione) inserita nel suffix intelligente (analisi principale ed evolutiva); blocco evolutivo aggiuntivo **O vs A** (`osservazioni_esame` / `segni_clinici` / `osservazioni_generiche` / `osservazioni_specifiche` legacy); lint post-output `core/soap_subjective_lint.py` + `GeminiService._notify_subjective_lint`.

---

## 1. Flussi e assemblaggio

| Flusso | Variabile prompt | Assemblaggio finale | Righe (indicative) |
|--------|------------------|---------------------|---------------------|
| Analisi principale | `prompt_completo` | `prompt_con_system = SYSTEM_INSTRUCTIONS + "\n\n" + prompt_completo` | `prompt_completo` = `prompt_prefix` + `cache_body` + `prompt_suffix` (vedi `analizza_con_gemini_intelligente`); `cache_body` ≈ regole unificate + sintesi S + template JSON; `prompt_suffix` append `PROMPT_PIANO_CHECKLIST_COMPATTA` |
| Analisi evolutiva (primo colloquio) | `prompt_ottimizzato` | Stessa formula con `prompt_ottimizzato` | ramo `if is_primo_colloquio` ~1277–1488 |
| Analisi evolutiva (successivi) | `prompt_ottimizzato` | Stessa formula; eventuale append red flag automatici | ramo `else` ~1491–2536; append ~2538–2544 |
| Invio API | — | `model.generate_content(prompt_con_system)` | principale: cercare `generate_content` nel ramo analisi principale; evolutivo: stesso pattern nel ramo evolutivo |

Le **SYSTEM_INSTRUCTIONS** (`self.SYSTEM_INSTRUCTIONS`) sono **~48–65**: inviate una sola volta in testa tramite concatenazione; includono privacy, compiti SOAP/ICD/disfunzioni/red flag e nota **Fase 2** sui motivi di consultazione.

---

## 2. Analisi principale – Ordine logico dei blocchi (`prompt_completo`)

| # | Blocco | Contenuto sintetico | Note |
|---|--------|---------------------|------|
| 0 | *(esterno)* `SYSTEM_INSTRUCTIONS` | Ruolo, privacy, compiti, tracciamento motivi | ~48–65 |
| 1 | Apprendimenti (opzionale) | Esempi da feedback | Variabile |
| 2 | Nota privacy + colloquio | Testo anonimizzato + note operatore | — |
| 3 | COMPITO | Punti sintetici analisi | — |
| 4 | ATTRIBUZIONE ICD-11/ICF | Fonti valide, eccezioni, esempi, regola d’oro | Molto verboso |
| 5 | PHS vs VAS condizione vs VAS dolore | Tre concetti, trend | Ripreso anche altrove |
| 6 | Codici ICD/ICF / OSIICS | Formato, modalità sportiva | Via `_costruisci_sezione_classificazione` |
| 7 | Problemi clinici | Priorità 1/2/3 | — |
| 8 | Collegamento problemi–codici | `problema_n`, tipo attuale/pregresso | — |
| 9 | Anti-ridondanza | problemi vs ICD vs storia vs ipotesi | — |
| 10 | Schema JSON (template) | `analisi_soap` + classificazione | In `cache_body` (`_INTELLIGENTE_JSON_SOAP_TEMPLATE_CHUNK` + chiusura dinamica classificazione) |
| 11 | REGOLE CORE e piano | Separazione S/O/A/P, ICD, anti-ridondanza, vincoli Plan | In `PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE` (parte del `cache_body`) |
| 12 | CHECKLIST pre-JSON (suffix) | `PROMPT_PIANO_CHECKLIST_COMPATTA` | **0** S; **0b** O (`osservazioni_esame`; `osservazioni_specifiche` opzionale); **1–5** piano + `classificazione_icd` |
| 13 | REGOLE IMPORTANTI | Contesto, codici, lista terapie, recap piano | In `prompt_suffix` dopo la checklist |

**Osservazione:** vincoli sul piano compaiono nel blocco core e di nuovo in checklist / REGOLE IMPORTANTI. ICD e PHS/VAS restano candidati a condensa (regola d’oro + 1–2 esempi).

---

## 3. Analisi evolutiva – Varianti di `prompt_ottimizzato`

### 3A. Primo colloquio (`is_primo_colloquio == True`) — ~1277–1488

- Header esplicito “PRIMO COLLOQUIO - NESSUN COLLOQUIO PRECEDENTE”.
- Inseriti: `storia_testo`, `apprendimenti_testo`, `istruzioni_modalita`, colloquio `testo_proc`, note operatore condizionali.
- **SOAP iniziale:** istruzioni per **Subjective** senza riferimenti a colloqui precedenti; enfatizza anche **struttura multi-distretto** (paragrafi con titolo) se compaiono più aree e **non** inserire valutazioni del terapista nel soggettivo (stesso principio dell’evolutivo).
- Schema JSON e classificazione nel corpo del prompt; regole ICD “in coda” al blocco primo colloquio (testo condiviso con evolutivo in parte duplicato).

### 3B. Colloquio evolutivo — ~1491–2536 (+ append opzionale ~2538–2544)

- Introduzione “analisi evolutiva”, contesto storico, nuovo colloquio.
- Istruzioni lunghe: confronto sintomi, ICD risolti, efficacia, trend conservativo, disfunzioni, mappature nodi/regioni, regole ICD (bruxismo, ecc.), schema JSON finale nel testo.

#### 3B.1 Subjective evolutivo — regole **aggiornate** (~2053–2069)

- **Regola “chi parla”:** `descrizione_sintomi` = **solo** ciò che il **paziente** riferisce. **Vietato** mescolare frasi tipo “Il terapista conferma/valuta…”. Destinazioni corrette: **`objective.segni_clinici`** (narrazione / TART); **`objective.osservazioni_esame`** (array di stringhe, un bullet = un esito di palpazione/test in seduta); **`assessment.osservazioni_generiche`** (giudizi sintetici globali, efficacia, tono “non catastrofico / in risoluzione”); **`assessment.osservazioni_specifiche`** solo se serve una **sintesi valutativa** davvero **non** già coperta da O — altrimenti **`[]`** (campo legacy / opzionale; **non** usare per duplicare bullet già in `osservazioni_esame`).
- **Struttura multi-distretto** (obbligatoria se ≥2 aree sintomatiche o follow-up ripetuti): blocco iniziale benessere (1–2 frasi) → sezioni con **etichette** (es. `Ginocchio sx:`, `Pollice sx:`) → ordine per **rilevanza clinica**, non per ordine casuale nel transcript → divieto di “muro di testo” dopo molti colloqui.
- Diari e cronologie **del paziente** restano nel Subjective (sotto il distretto pertinente). Valutazioni del terapista sull’evoluzione → **O/A**, non S.

#### 3B.2 Objective

- Estrazione esplicita di osservazioni del **terapista**: **`segni_clinici`** (narrazione, TART/dettatura estrattibile, didattica su ciò che osserva in seduta) e **`osservazioni_esame`** (bullet discreti da lettino/test, una stringa per voce). Coerente con la separazione dal Subjective e con il blocco **O vs A** in coda all’evolutivo.

#### 3B.3 Template JSON nel prompt — `descrizione_sintomi` (~2317)

- Istruzione inline: solo voce paziente, struttura multi-distretto, **no** “Il terapista conferma…”, no paragrafo unico dopo molti colloqui.

#### 3B.4 Checklist e verifiche **evolutiva**

- Nel corpo lungo dell’evolutivo resta la sezione **“7. CHECKLIST PER VERIFICA”** (coerenza S / ipotesi / storia / categorizzazione) e le regole dettagliate Subjective/Objective/Assessment (routing verso `osservazioni_esame`, `osservazioni_generiche`, `osservazioni_specifiche` come sopra).
- In coda, **stessa** `PROMPT_PIANO_CHECKLIST_COMPATTA` del flusso principale (punti 0, 0b, 1–5), seguita dal blocco esplicito **“CATEGORIZZAZIONE — Obiettivo (O) vs Valutazione (A)”** (quattro livelli: `osservazioni_esame`, `segni_clinici`, `osservazioni_generiche`, `osservazioni_specifiche` opzionale + regola d’oro anti-duplicazione).

### 3C. Red flag automatici dopo costruzione stringa — ~2538–2544

- Se il detector ha trovato keyword: `prompt_ottimizzato += "**RED FLAGS RILEVATI AUTOMATICAMENTE:**" + elenco`.

---

## 4. `generation_config` e assemblaggio evolutivo

| Parametro | Valore tipico | Righe |
|-----------|----------------|-------|
| `temperature` | 0.1 | ~821–826 (principale), ~2552–2557 (evolutivo) |
| `top_p` | 0.8 | idem |
| `top_k` | 20 | idem |
| `max_output_tokens` | 16384 | idem |

- `prompt_con_system` evolutivo: ~2566.

---

## 5. Post-output (non modifica il prompt, controlli qualità in UI)

### 5A. `analysis_service.py`

- **~124–142:** quando si inseriscono in SOAP le `red_flags` automatiche da `risultati`, ogni dict ottiene **`stato_suggerimento`** predefinito **`in_attesa`** se assente (`setdefault`). Allinea il JSON alla UI dashboard (suggerimenti approvato / rifiutato / in attesa).

### 5B. Lint leggero sul Subjective (`core/soap_subjective_lint.py`)

- **`collect_subjective_lint_warnings(soap)`:** regex su `subjective.descrizione_sintomi` per formulazioni plausibilmente in **voce terapista/clinico** (es. «il terapista conferma…»); restituisce messaggi per **warning** (nessun blocco salvataggio).
- **`GeminiService._notify_subjective_lint`:** dopo parsing SOAP, prima del messaggio di successo, in **analisi principale** e **analisi evolutiva** (dopo validazione `SOAPValidator` nel ramo evolutivo): `st.warning` + `logger.warning` per ogni messaggio.

---

## 6. Dove ridurre (per velocità / token) — invariato come obiettivo

| Intervento | Sezione | Effetto atteso |
|------------|---------|----------------|
| Eliminare ripetizioni “non inventare” | REGOLE CORE + checklist compatta + REGOLE IMPORTANTI | **Parziale:** sintesi vincoli Plan + recap breve in REGOLE IMPORTANTI |
| Ridurre esempi PLAN | Due esempi lunghi | **Fatto:** un esempio rapido |
| Condensare attribuzione ICD | Regola d’oro + 1 esempio per lato | −token |
| Condensare PHS/VAS | Un riepilogo + trend | −token |
| Checklist più corta | Pochi bullet essenziali | −token |
| Evolutivo: preservazione anamnesi | Regole numerate + 1 esempio | −token |
| Checklist duplicate nel testo evolutivo | Lista §7 + checklist compatta + blocco O vs A | Già presenti con ruoli diversi (verifica contenuti vs chiusura JSON); valutare accorciamento se si riducono token |

---

## 7. Riferimenti righe sintetici (`gemini_service.py`)

| Elemento | Righe (circa) |
|----------|----------------|
| `SYSTEM_INSTRUCTIONS` | 48–65 |
| `prompt_completo` (costruzione) | `analizza_con_gemini_intelligente`: prefix + `_intelligente_explicit_cache_user_text` + `_intelligente_prompt_suffix_dynamic` |
| `PROMPT_PIANO_CHECKLIST_COMPATTA` | ~423–437 |
| `PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE` | ~367+ (blocco core S/O/A/P + ICD) |
| `generation_config` (principale) | vicino alla chiamata `generate_content` in `analizza_con_gemini_intelligente` |
| `prompt_con_system` principale | stesso pattern `SYSTEM_INSTRUCTIONS + "\n\n" + prompt_completo` |
| CHECKLIST compatta (pre-JSON) | `PROMPT_PIANO_CHECKLIST_COMPATTA` inclusa in `_intelligente_prompt_suffix_dynamic` (~941) |
| `_notify_subjective_lint` / lint | import in testa al file; metodo ~473; chiamate ~1463 (principale) e ~3076 (evolutiva) |
| `else: prompt_ottimizzato` primo colloquio | 1277–1488 |
| `prompt_ottimizzato` evolutivo | 1491–2536 |
| Append red flag automatici | 2538–2544 |
| `generation_config` evolutivo | 2552–2557 |
| `prompt_con_system` evolutivo | 2566 |

*Nota:* in caso di refactor, rinumerare questa tabella con `grep` o l’IDE.

---

## 8. Documenti correlati nel repo

- **`PROMPT_AI_SUMMARY.md`:** riassunto narrativo del contenuto (non mappa righe; può essere meno aggiornato del presente report).
- **`docs/export_html/` / `docs/export_pdf/`:** generati da export; **non** sono fonte di verità se non rigenerati dopo le modifiche al codice o a questo `.md`.

---

*Report mantenuto per revisione prompt (lunghezza, ridondanze, coerenza S/O/A, tempi di risposta). Aggiornare questa pagina quando si modificano istruzioni in `gemini_service.py` o merge `red_flags` in `analysis_service.py`.*
