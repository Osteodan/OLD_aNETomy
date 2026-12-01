# Regole generali SOAP per profilo di analisi

Documento **canonico** (produzione allineata a aNETomy_2.2 + post-process attuali).  
Obiettivo: una sola tabella di verità su **cosa** va in S/O/A/P a seconda del profilo con cui si analizza il colloquio.

Implementazione correlata: `core/soap_build/contract.py`, `core/soap_step1_invariants.py`,
`core/soap_subjective_evolutiva.py`, `services/gemini_service.py` (`PROMPT_SOAP_*`),
`core/soap_prosa_referto.py` (NARR / sintassi).

---

## 1. Assi del profilo

Ogni analisi è l’intersezione di **quattro assi**:

| Asse | Valori | Come si decide |
|------|--------|----------------|
| **Visita** | `prima_visita` · `follow_up` | Esiste già un colloquio **analizzato** precedente sullo stesso paziente? No → prima; Sì → follow-up |
| **Input** | `live_transcript` · `referto_integrato` · `copia_operatore` · `resoconto_clinico` | Forma del testo (colloquio grezzo vs referto terapista vs template ANAMNESI/O/A/P vs dettatura seduta/ciclo) |
| **Codifica** | `standard_icd` · `sportiva_osiics` | `modalita_classificazione` in UI |
| **Pipeline** | `direct_soap` · `step1_first` | `ANETOMY_LEGACY_DIRECT_SOAP` (`1` = diretta, default; `0` = Step 1-first) |

**Produzione attuale (default):**

- Pipeline = **`direct_soap`** (grezzo → una SOAP Gemini → referto a sezioni ricostruito)
- Visita = **`prima_visita`** o **`follow_up`** (da storia paziente)
- Input tipico = **`live_transcript`**
- Codifica = **`standard_icd`** salvo scelta Sportiva

---

## 2. Regole condivise (tutti i profili)

Valgono **sempre**, indipendentemente dal profilo.

### Attribuzione (ATTR-01)

| Contenuto | Sezione |
|-----------|---------|
| Voce **paziente** (sensazioni, limiti nel racconto, diario riferito) | **S** |
| Anamnesi remota / comorbidità / terapie croniche / esami passati | **S — storia_clinica** |
| Reperti **del terapista in seduta** (palpazione, ROM, test) | **O** |
| Giudizio, filoni, trend, ipotesi | **A** |
| Indicazioni esplicite (esercizi, esami da fare, follow-up) | **P** |

### Qualità narrativa (NARR)

- Italiano clinico **leggibile**: frasi complete, ortografia, niente «Che la gamba…», «Nota anche sente…», glue ASR.
- Niente dialogo verbatim né dump ASR in A.
- Niente meta «Il terapista osserva che…» nei reperti (scrivere direttamente il reperto).
- Niente leak O/A in S (`Tc≥1`, `rete somatica`, `Valutazione mobilità…`, `sintesi interpretativa`).

### Organizzazione S (S-ORG)

- **Sede anatomica**: ogni sintomo con **struttura + lato** quando noti. Vietato «zona/parte sinistra|destra» senza nominare la struttura.
- **Niente slash-etichette**: vietato «Anca / coscia / coscia». Prosa continua.
- **Step 1 dal grezzo**: in `direct_soap`, campo `trascrizione_clinica_organizzata` (ANAMNESI/O/A/P) scritto dal colloquio, non ricostruito dai box SOAP.
- Implementazione: `core/soap_s_organizzazione.py`, `legacy_direct_soap.py`, persist in `gemini_service._build_trascrizione_clinica_step1`.

### Codici

- Evidenza in **S / anamnesi** → suggerimenti P1/P2 (motivo / baseline).
- Evidenza in **O / DS** → suggerimenti P3.
- **Sportiva:** stessi S/O/A/P narrativi; taxonomy **OSIICS** al posto di ICD/ICF.

### Piano (P-01)

- Solo quanto **esplicito** in seduta o nelle note operatore.
- Vietato inventare sedute, esami o follow-up non detti.

---

## 3. Matrice profili (runtime)

| `profile_id` | Visita | Input | Codifica | Quando |
|--------------|--------|-------|----------|--------|
| `PV_LIVE_STD` | prima_visita | live_transcript | standard | Primo colloquio analizzato, ICD |
| `FU_LIVE_STD` | follow_up | live_transcript | standard | Seduta successiva, ICD |
| `PV_LIVE_SPO` | prima_visita | live_transcript | sportiva | Primo, OSIICS |
| `FU_LIVE_SPO` | follow_up | live_transcript | sportiva | Follow-up, OSIICS |
| `REF_*` | * | referto_integrato | * | Testo = resoconto/referto terapista |
| `COP_*` | * | copia_operatore | * | Template sezioni ANAMNESI/O/A/P già scritto |
| `RC_*` | * | resoconto_clinico | * | Dettatura terapista (singola seduta o ciclo/percorso) |

(`direct_soap` vs `step1_first` modifica **come** si costruisce, non **dove** vanno i contenuti.)

---

## 4. Contratto S/O/A/P per profilo

### 4.1 Prima visita — `PV_LIVE_*` (e primo colloquio sotto evolutiva)

| Box | Regola |
|-----|--------|
| **S — descrizione_sintomi** | **Motivo di consulto** + sintomi attuali **voce paziente**. Prosa clinica. No esame, no rete Tc, no meta-iter. |
| **S — storia_clinica** | Solo **baseline** (anamnesi remota, comorbidità, farmaci, esami passati). No sintomi odierni. |
| **O** | Solo reperti di **questa** seduta. Se assenti → O vuota (ammesso). |
| **A** | Giudizio iniziale; problemi `attuale`; categorizzazione soprattutto **nuovi**. Non duplicare l’elenco sintomi in «persistenti». |
| **P** | Solo indicazioni esplicite di oggi. |

ID regola: `S-MOTIVO-01`, `A-02`, `O-01`, `P-01`.

### 4.2 Follow-up / evolutiva — `FU_LIVE_*` (es. colloquio 163)

| Box | Regola |
|-----|--------|
| **S — descrizione_sintomi** | **Andamento di oggi**: migliorato / peggiorato / invariato / novità / condizione generale **riferita dal paziente**. **Priorità al delta**. Vietato riscrivere la prima visita; vietato ripetere «come motivo di consulto» su ogni miglioramento. |
| **S — storia_clinica** | Preserva anamnesi remota; può archiviare motivi storici; **non** ci va il delta odierno. |
| **O** | Solo **nuovi** reperti di questa seduta (non ricopiare O della volta scorsa). |
| **A** | Trend, filoni (`stato_evolutivo`), continuità vs seduta precedente, ipotesi aggiornate. Qui sta la continuità clinica, **non** in S. |
| **P** | Indicazioni di oggi (+ monitoraggio coerente col delta). |

ID regola: `S-EVOL-01…`, `MODE-EVO-01`, `S-SEP-01`.

### 4.3 Referto integrato — `REF_*`

| Box | Regola |
|-----|--------|
| **S** | Preambolo / racconto paziente se presente; altrimenti S ridotta + nota «sorgente referto». |
| **O** | Esiti strumentali / reperti già formulati nel referto (non inventare da piano). |
| **A/P** | Dal giudizio e dal piano **espliciti** nel referto. |

### 4.4 Copia operatore — `COP_*`

| Box | Regola |
|-----|--------|
| **S/O/A/P** | Parse deterministico delle sezioni già scritte; lock operatore su sintomi se editati. |
| **P** | Da `piano_esplicito` / sezione PLAN del template. |

### 4.5 Resoconto clinico — `RC_*` (`resoconto_clinico`)

Sorgente: dettatura narrativa del terapista (non dialogo paziente; non report RM/gait; non template Copia).

Profili: `singola_seduta` · `ciclo_percorso` (auto + override su Step1 `_profilo_resoconto_clinico`).

| Box | Regola |
|-----|--------|
| **S** | Fatti anamnestici/motivo dal riassunto. **Ciclo:** percorso (tappe/cadenze/eccezioni) + stato di **oggi**. Anti-shrink. |
| **O** | Reperti/test/ROM/imaging di seduta citati nel resoconto. |
| **A** | Sintesi breve evidence-gated (niente oltre il testo). |
| **P** | Consigli, controlli, tecniche eseguite solo se espliciti. |

Implementazione: `core/resoconto_clinico.py`, `ColloquioBuildMode.RESOCONTO_CLINICO`.

---

## 5. Tabella rapida «dove metto X?»

| Elemento clinico | Prima visita | Follow-up |
|------------------|--------------|-----------|
| Dolore/motivo per cui viene oggi | **S sintomi** | Solo se **ancora** il focus di oggi o novità; altrimenti andamento in S e filone in **A** |
| «Sto meglio / peggio rispetto alla volta scorsa» | — | **S sintomi** (andamento) |
| Ipertensione / ictus / farmaci cronici | **S storia** | **S storia** (preserva) |
| Palpazione, ROM, test in seduta | **O** | **O** (solo nuovi) |
| `Tc≥1` / rete / sintesi interpretativa | **A** (o note rete), mai S | idem |
| «Valutazione mobilità…» | **O** | **O** |
| Esercizi / RM da fare / rivalutazione | **P** | **P** |

---

## 6. Pipeline e precedenza

Ordine concettuale (anche in `direct_soap`):

1. **Profilo** (visita × input × codifica × pipeline)
2. **Generazione / compilazione** sezioni secondo §4
3. **Scrub & NARR** (leak O/A→S, sintassi, dump ASR, meta terapista)
4. **Codici** secondo asse codifica
5. **Persist** SOAP + referto a sezioni (ANAMNESI/O/A/P) se previsto

Se Gemini e le regole post-process discordano → **vincono le regole di questo documento** (post-process deterministico).

---

## 7. Gap noti (da chiudere nel tempo)

1. Tre sistemi di “modalità” (UI intelligente/evolutiva, Step1 primo/evolutiva, soap_build archetype) non ancora unificati in un solo `profile_id`.
2. Con `LEGACY_FORCE_EVOLUTIVA=1` il ramo «intelligente» dedicato è raro: la prima visita passa come sotto-caso dell’evolutiva.
3. `SEDUTA_LIVE` in soap_build oggi poco raggiungibile.
4. Allineare i prompt Gemini a questo file (stessi `profile_id` / bullet) per ridurre drift.

---

## 8. Come usare questo documento

- **Prodotto / clinica:** decisione su cosa deve apparire in cartella per prima vs follow-up.
- **Dev:** ogni modifica a prompt o scrub deve citare il `profile_id` e la riga della matrice §4.
- **QA:** test regressione per `PV_LIVE_STD` e `FU_LIVE_STD` almeno (motivo vs andamento; no leak O/A in S; prosa leggibile).
