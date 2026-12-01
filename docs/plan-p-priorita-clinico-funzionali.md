---
cursor:
  subagentId: "bc-83223f20-4c04-5389-9de5-5ead5b04581c"
---

**UPDATE 2026-10-18 (rollback selettivo):** generazione/UI/PDF auto delle priorita CF **disabilitate** (flag OFF). Safety #25-#29/#27 restano. Vedi Project store docs/priorita-cf-rollback-selettivo.md.



# Plan P — Priorità clinico-funzionali (sostituisce Proposte AI tecniche)

**Stato:** **Phase A (cutover) implementata** — generator / Rigenera / template Revisione = Phase B/C (in attesa review Daniele).  
**Branch Phase A:** `cursor/priorita-cf-phase-a-3e72` (base `cursor/local-restore-plus-ux` @ `61cdd06` + #28/#29).  
**Decisione prodotto (Daniele, 2026-10-18):** l’AI **non** genera tecniche né prescrizioni terapeutiche; identifica solo **priorità clinico-funzionali**. Il terapista sceglie gli interventi.  
**Supersede:** la Phase 2 «proposte terapeutiche con razionale ? tecniche» in [`prescrizione-proposte-ai-gate.md`](prescrizione-proposte-ai-gate.md). **Resta valido:** #29 — PDF collega omette AI di default (`include_proposte_ai=False`).  
**Correlati:** [`revisione-soap-plan-p.md`](revisione-soap-plan-p.md) (Fase A stop-promote; KNT qualitativo ancora aperto).

---

## Verdetto breve

| Prima (oggi / gate precedente) | Dopo (target) |
|---|---|
| UI/PDF «Proposte AI» = mirror di `interventi_in_seduta` (Mobilizzazione…, Rilascio…, Trattamento del trigemino…) | Sezione **«Priorità clinico-funzionali – Analisi AI da validare»** |
| Phase 2 prevista: tecniche gated su reperti O + razionale | **Niente tecniche AI**; solo priorità (distretto, evidenze, obiettivo funzionale) |
| Conferma proposta ? rischio promozione a direttiva/prescrizione | **Confermare priorità ? prescrittere**; canali prescrittivi restano separati |
| PDF collega (#29) senza Proposte AI | Invariato: collega = solo indicazioni validate; review print = priorità AI marcate non validate |

---

## 1. Mappa generatori attuali (post-#28/#29)

### 1.1 Spine Plan ? Prescrizione ? print

```
grezzo / Step1
  ? Gemini Plan (Binario A: suggerimenti_terapeutici=[])
  ? normalizza_plan_trattamento
       ? arricchisci_plan_da_grezzo          # slot espliciti dal grezzo
       ? migliora_interventi_in_seduta      # manovre da transcript ? interventi
       ? consolida_prescrizione_vs_piano
       ? distribuisci_terapie_buckets
  ? allinea_interventi_in_seduta_a_problemi # coda «(per …)» / motivo
  ? _finalizza_plan ? applica_prescrizione_a_plan ? propone_prescrizione
  ? persist SOAP
  ? UI tile P / tile Prescrizione / stampa
  ? PDF SOAP  |  PDF Prescrizione (collega default AI off | revisione AI on)
```

EC: `compile_soap_from_extract` ? `interventi_in_seduta` / `raccomandazioni_immediate` da `p.in_seduta`; `terapie_prescritte: []` (Fase A).

### 1.2 Ruoli campi oggi vs target

| Campo | Ruolo oggi | Ruolo target |
|---|---|---|
| `interventi_in_seduta` (+ mirror `raccomandazioni_immediate`) | Tecniche LLM/grezzo; fonte UI «Proposte AI» via `lista_interventi_piano` | Solo **fatto/indicato in seduta** se documentato/confermato terapista; **non** surrogate delle priorità AI |
| `terapie_prescritte` | Mattonella catalogo (checkbox); #28 non scrapa da interventi | Solo terapie **confermate** operatore |
| `esercizi_autocura` | Casa; no promote ? prescritte (Fase A) | Invariato |
| `indicazioni_terapista` / `note_prescrizione` | Direttive documentate per collega (#28/#29) | Unico testo prescrittivo free-form per PDF collega |
| `suggerimenti_terapeutici` | Forzato `[]` (Binario A) | Resta vuoto / legacy; **non** riusare per tecniche |
| **`priorita_clinico_funzionali[]`** (nuovo) | — | Unico bucket AI per priorità; stato `proposta_ai_da_validare` / `confermata` / `esclusa` / `modificata` |
| Provenienza per-voce | Assente (solo flag pipeline) | Su priorità + (fase successiva) su interventi documentati |

### 1.3 Funzioni chiave (touch list circoscritta)

| Area | File:funzione | Ruolo oggi | Cambio proposto (circoscritto) |
|---|---|---|---|
| Lista «proposte» UI/PDF | `prescrizione_fisioterapica.lista_interventi_piano` | Legge `interventi_in_seduta` | **Smettere** di usarla come Proposte AI; review print legge `priorita_clinico_funzionali` |
| Composer collega | `compone_indicazioni_per_terapista(..., include_proposte_ai=False)` | #29: collega senza AI; review appende interventi | Review: appende **priorità** (header nuovo), non tecniche da interventi |
| Header | `HEADER_PROPOSTE_AI_PENDENTI` | «Proposte AI (da validare…)» | Sostituire / affiancare `HEADER_PRIORITA_CF` |
| Catalogo assistito | `propone_prescrizione` / `applica_prescrizione_a_plan` | Solo mattonella + grezzo con cue; **non** scrapa interventi (#28) | **Non** alimentare da priorità; leave as-is |
| Enrich grezzo | `plan_da_grezzo.arricchisci_plan_da_grezzo` | Slot espliciti ? interventi | Non generare priorità da sole menzioni anatomiche educative |
| Manovre | `plan_interventi_richness.migliora_interventi_in_seduta` | Estrae manovre ? interventi | Resta per **documentato in seduta**; **non** feed priorità né UI AI |
| Motivo `(per …)` | `plan_interventi_problema.allinea_interventi_in_seduta_a_problemi` | Tautologie tipo trigemino | Display-only anti-tautologia (#29) resta; priorità non usano questo path |
| EC compile | `soap_pipeline_ec/compile_soap.compile_soap_from_extract` | `in_seduta` ? interventi | Non mappare `in_seduta` speculative ? priorità; priorità da generator dedicato |
| Finalize | `soap_narrativa_finale._finalizza_plan` | Chiama normalizza + `applica_prescrizione_a_plan` | Dopo normalizza: chiama generator priorità (read S/O/A); **no** mutate S/O/A |
| UI Prescrizione view | `dashboard._render_soap_sezione_prescrizione_view` | Blocco Proposte AI da `lista_interventi_piano` | Blocco **Priorità CF**; Conferma/Escludi/Modifica **senza** auto-append a note/catalogo |
| UI edit Prescrizione | `_render_soap_sezione_prescrizione` | Checkbox + «Compila terapie da colloquio» | Compila terapie resta cue-based; **non** da priorità |
| UI tile P | `_render_soap_sezione_p` | Edit interventi/autocura/FU/esami | Opzionale: stesso blocco priorità in P; interventi solo documentati |
| Stampa | `_render_stampa_prescrizione_ui` / `_genera_pdf_prescrizione_bytes` | Collega AI off; «Stampa revisione (con proposte AI)» | Revisione: priorità CF marcate; label bottone aggiornato |
| PDF | `pdf_prescrizione*` | Passa `include_proposte_ai` | Rinominare semanticamente `include_priorita_ai` (alias compat) |

**Fuori touch (hard):** scrittura Subjective / Objective / Assessment; scrub massivo SOAP storiche; lean Step1 S.

### 1.4 Cosa già shippato (#28 / #29) — riuso

1. Direttive collega = solo note documentate.  
2. `interventi_in_seduta` **non** alimentano `propone_prescrizione`.  
3. Default `include_proposte_ai=False` su PDF collega + anti-tautologia display.  
4. Secondario «Stampa revisione» con AI — **da riconvertire** a priorità, non tecniche.  
5. Empty state `EMPTY_INDICAZIONI_DOCUMENTATE`.

**Gap vs decisione Daniele:** in app le «Proposte AI» sono ancora tecniche da interventi; non esiste modello priorità; conferma non è modellata (e non deve diventare prescrizione).

---

## 2. Data model proposto

### 2.1 Campo nuovo (additive)

```text
plan.priorita_clinico_funzionali: [
  {
    "id": "pcf_<uuid>",
    "distretto_funzione": "Cervicale / rotazione cervicale",
    "lateralita": "dx" | "sx" | "bilaterale" | null,
    "evidenze": [
      {
        "testo": "Dolore notturno cervicale da ~18 mesi",
        "fonte": "subjective.descrizione_sintomi" | "objective.*" | "grezzo" | "assessment",
        "ref": "opzionale id/riga"
      }
    ],
    "rilevanza_funzionale": "Limitazione rotazione dx; impatto ADL se attestato",
    "aspetti_da_approfondire": [
      "Verificare relazione anatomico-funzionale X?Y (ipotesi)"
    ],
    "obiettivo_funzionale": "Migliorare tolleranza rotazione e sonno (no tecnica)",
    "relazioni_ipotesi": [
      {"da": "…", "a": "…", "nota": "ipotesi da verificare", "fonte_analisi": null}
    ],
    "knt": {
      "criteri_usati": [],           // solo se criteri/moduli MSK disponibili
      "analisi_eseguite": []         // FindPath/PTF/centralità/tensile: SOLO se run reali
    },
    "stato": "proposta_ai_da_validare" | "confermata" | "modificata" | "esclusa",
    "flag_verifica": null | "dato_ambiguo" | "lateralita_contraddittoria" | "incoerenza_anatomica" | …,
    "meta": {
      "generato_da": "priorita_cf_v1",
      "generato_at": "ISO-8601",
      "confermato_at": null,
      "confermato_da_user_id": null
    }
  }
]
```

### 2.2 Cosa **vietato** nel payload priorità

- Nomi di tecniche / manovre / dosaggi / sequenze / «sedute di …».  
- Vocabolario catalogo (`Mobilizzazione articolare`, `Rilascio miofasciale`, `Trattamento del …` come ordine).  
- Inventare hub KNT, FindPath, PTF, centralità, diffusione tensile se quelle analisi **non** sono state eseguite.  
- Soglie numeriche rigide su conteggio DS / TART per generare o scartare.

### 2.3 Compatibilità SOAP storiche

| Caso | Comportamento |
|---|---|
| SOAP con solo `interventi_in_seduta` tecniche (es. 588) | UI: **non** mostrarle come «Priorità CF». Opzionale soft-label «Interventi legacy (non priorità)» in tile P se ancora utili come storico. Review print: se `priorita_clinico_funzionali` assente ? sezione priorità vuota (non ripubblicare tecniche come AI). |
| SOAP con `terapie_prescritte` / note | Invariato; PDF collega ok. |
| Campo `priorita_clinico_funzionali` assente | `[]` implicito; nessuna generazione retroattiva obbligatoria su sola lettura. |
| Migrazione | Additive: nessun rewrite S/O/A; nessun delete massivo interventi. Cutover UI: header da Proposte AI ? Priorità CF quando il nuovo campo esiste **o** sempre (e tecniche smettono di apparire nel blocco AI). |

### 2.4 Conferma vs prescrizione (invariante centrale)

```text
stato: proposta_ai_da_validare  --[Conferma]-->  confermata
                                         ?
                                         ?  NON scrive terapie_prescritte
                                         ?  NON appende indicazioni_terapista
                                         ?  NON crea interventi_in_seduta
                                         ?  NON chiama applica_prescrizione_a_plan

Prescrizione resta solo da:
  checkbox catalogo  |  note tippate  |  «Compila terapie» cue-based (già gated)
```

---

## 3. Contenuto per priorità (quando documentabile)

Ogni priorità, **solo se** dati sufficienti e coerenti:

1. Distretto anatomico + lateralità (se attestata).  
2. Sintomi / limitazioni funzionali rilevanti (fonte S o grezzo).  
3. DS / reperti palpatori disponibili (fonte O).  
4. TART e altre misure cliniche se presenti.  
5. Relazioni anatomico-funzionali **come ipotesi** da esplorare (non nessi causali dimostrati).  
6. Obiettivo clinico-funzionale per la pianificazione (**senza** tecnica).  
7. Stato: `proposta_ai_da_validare` (default).

Se dati insufficienti, contraddittori, ambigui o anatomicamente incoerenti ? **non generare** la priorità; emettere `plan._flag_verifica_clinica[]` per l’operatore; **mai** auto-editare S/O/A.

### 3.1 KNT

- Consentito: organizzazione criteria / rete MSK **modulare** se già nel prodotto e supportata da reperti.  
- Relazioni = ipotesi da verificare.  
- Vietato inventare hub, FindPath/PTF, centralità, diffusione tensile senza run reale.  
- Preferire priorità supportate da finding disponibili; **niente** soglie numeriche rigide su conteggi DS/TART (allineato a decisione KNT qualitativa in revisione P).

---

## 4. Piano a fasi (implementazione futura)

### Phase A — Cutover UI/PDF semantico (minimo, compat #29) — **DONE**

1. [x] Introduzione campo `priorita_clinico_funzionali` (anche vuoto) + helper read (`core/priorita_clinico_funzionali.py`).  
2. [x] UI Prescrizione/P: titolo **«Priorità clinico-funzionali – Analisi AI da validare»** (blocco principale in tile P).  
3. [x] Smettere di popolare quel blocco da `lista_interventi_piano`.  
4. [x] PDF collega: invariato (`include_proposte_ai=False`).  
5. [x] Stampa revisione: priorità con header «da validare»; se assenti, **non** ripubblica tecniche da interventi.  
6. [x] Azioni Conferma / Modifica / Escludi con invariante **confirm ? prescribe**.  
7. [x] Test regressione #28/#29 + nuovi invarianti (`tests/test_priorita_clinico_funzionali_phase_a.py`).  
8. [x] SOAP PDF: interventi soft-label provenienza; priorità formattate (non dump); stub Rigenera / Revisione clinico-funzionale (disabled ? B/C).
9. [x] **Evidenze first-class** (addendum Daniele): evidenze[] con fonte identificabile prominent in schema helpers, tile P UI (blocco dedicato), SOAP PDF e review print.

### Phase B - Generator priorita (circoscritto a P) - **DONE**

1. [x] Generator in `core/priorita_clinico_funzionali.py` (`genera_priorita_da_soap`, `applica_priorita_generate`, `rigenera_priorita`).
2. [x] Input **read-only**: S / O / grezzo / A - scrittura solo su `plan.priorita_*` e flag.
3. [x] Gate: skip se evidenze insufficienti; ambiguita -> `flag_verifica`.
4. [x] Output strutturato; zero tecniche nel testo.
5. [x] Hook in `finalizza_narrazione_soap` dopo `_finalizza_plan`, senza toccare S/O/A.
6. [x] Interventi tecnici non diventano priorita AI (review/UI gia Phase A).
7. [x] Bottone Rigenera priorita senza overwrite silenzioso di confermate/modificate.

### Phase C — Hardening — **TODO**

- Template PDF dedicato «Revisione clinico-funzionale» (priorità + flag), distinto da Prescrizione collega.  
- Metadati provenienza allineati a [`revisione-soap-plan-p.md`](revisione-soap-plan-p.md).  
- Soft-filter storico: tecniche in interventi non appaiono più in alcun blocco «AI».  
- KNT wiring solo su analisi realmente eseguite.

---

## 5. UI & print (specifica)

| Superficie | Contenuto |
|---|---|
| App — blocco priorità | Lista editabile; badge stato; evidenze con fonte; obiettivo funzionale; Conferma / Modifica / Escludi |
| App — Prescrizione catalogo | Invariato; **nessun** auto-fill da priorità confermate |
| PDF collega (Prescrizione) | Solo `terapie_prescritte` + indicazioni documentate (#29) |
| Stampa revisione / review print | Priorità AI **chiaramente** «da validare»; flag incoerenze; **non** tecniche auto |
| SOAP PDF sezione P | Phase A: non obbligatorio cambiare; se si tocca, distinguere documentato vs priorità AI (decisione aperta) |

Struttura display per voce:

```text
Distretto/funzione | Evidenze cliniche (fonte) | Rilevanza funzionale
| Aspetti da approfondire | Obiettivo funzionale | Stato: proposta AI da validare
```

---

## 6. Test plan (sketch)

| ID | Asserzione |
|---|---|
| T1 | Generator non emette stringhe tecnica-like (`Mobilizzazione`, `Rilascio miofasciale`, `Trattamento del`, `Esercizi attivi/passivi` come ordine) su fixture 588-like |
| T2 | Priorità assente se solo menzione educativa anatomica senza reperti / inconsistenza |
| T3 | `stato=confermata` non modifica `terapie_prescritte`, `indicazioni_terapista`, `interventi_in_seduta` |
| T4 | PDF collega (`include_proposte_ai=False`) senza priorità e senza Proposte AI |
| T5 | Review print con priorità: header «da validare»; nessuna tecnica da `interventi_in_seduta` se `priorita_*` è la fonte |
| T6 | Lettura SOAP legacy solo-interventi: blocco Priorità CF vuoto (no backfill tecniche) |
| T7 | Flag incoerenza: priorità non generata; S/O/A byte-identici |
| T8 | Regressione Fase A / #28: autocura e interventi non entrano in `propone_prescrizione` |
| T9 | Due colloqui sintetici diversi (es. cervicale multi-dominio vs lombare+ginocchio) con priorità evidence-gated e lateralità solo se attestata |

---

## 7. Decisioni Daniele (chiuse 2026-10-18) + residuali Phase B/C

| # | Decisione | Stato Phase A |
|---|---|---|
| 1 | Priorità principalmente in SOAP **P**; Prescrizione resta operativa | Fatto (blocco editabile in P; read-only in Prescrizione) |
| 2 | SOAP PDF: priorità validate distinte da interventi/prescrizioni; tecniche AI non come interventi documentati | Fatto (label provenienza + priorità formate) |
| 3 | Interventi storici preservati; provenienza non verificabile ? marca | Soft-label legacy |
| 4 | Conferma = solo validazione clinico-funzionale (mai auto-prescribe) | Fatto |
| 5 | Generator a fine analisi + «Rigenera» senza overwrite confermate | DONE (generator + Rigenera) |
| 6 | Template autonomo «Revisione clinico-funzionale» | Stub UI; **Phase C** |

---

## 8. Fuori scope (invariato)

- Mutazione S / O / A.  
- Mass-delete SOAP storiche.  
- Auto-trasformazione priorità ? tecniche o catalogo.  
- Generator KNT completo / FindPath inventati (Phase B+).
