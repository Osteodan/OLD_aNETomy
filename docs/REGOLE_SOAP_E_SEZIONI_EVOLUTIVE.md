# Regole SOAP e sezioni evolutive – Riferimento completo

**File sorgente:** `services/gemini_service.py`  
**Scopo:** documento di riferimento per tutte le regole che guidano la costruzione della SOAP e dell’analisi evolutiva.

---

## Indice

1. [System instructions e compito](#1-system-instructions-e-compito)
2. [Attribuzione codici ICD-11/ICF](#2-attribuzione-codici-icd-11icf)
3. [Tre concetti: PHS, VAS condizione, VAS dolore](#3-tre-concetti-phs-vas-condizione-vas-dolore)
4. [Problemi clinici e collegamento problemi-codici](#4-problemi-clinici-e-collegamento-problemi-codici)
5. [Struttura JSON e template SOAP](#5-struttura-json-e-template-soap)
6. [Regole critiche PLAN](#6-regole-critiche-plan)
7. [Checklist obbligatoria pre-JSON](#7-checklist-obbligatoria-pre-json)
8. [Primo colloquio – istruzioni](#8-primo-colloquio--istruzioni)
9. [Regole classificazione ICD evolutive](#9-regole-classificazione-icd-evolutive)
10. [Contesto storico e nuovo colloquio](#10-contesto-storico-e-nuovo-colloquio)
11. [Regole confronto evolutivo e preservazione anamnesi](#11-regole-confronto-evolutivo-e-preservazione-anamnesi)
12. [Sintomi non specificati – vietato "risolto"](#12-sintomi-non-specificati--vietato-risolto)
13. [Struttura anamnesi nella SOAP](#13-struttura-anamnesi-nella-soap)
14. [Eventi anamnestici vs ipotesi diagnostiche](#14-eventi-anamnestici-vs-ipotesi-diagnostiche)
15. [Motivo di consultazione vs ipotesi diagnostiche](#15-motivo-di-consultazione-vs-ipotesi-diagnostiche)
16. [Categorizzazione sintomi – Risolti / Persistenti / Nuovi](#16-categorizzazione-sintomi--risolti--persistenti--nuovi)
17. [Checklist per verifica](#17-checklist-per-verifica)
18. [Regola d'oro anamnesi](#18-regola-doro-anamnesi)
19. [Continuità iter – condizioni motivo di consultazione](#19-continuità-iter--condizioni-motivo-di-consultazione)
20. [Criteri rigorosi migliorato/peggiorato/invariato/nuovo](#20-criteri-rigorosi-miglioratopeggioratoinvariatonuovo)
21. [Confronto evolutivo rigoroso](#21-confronto-evolutivo-rigoroso)

---

## 1. System instructions e compito

**Righe: 48-401**

- **Ruolo:** assistente clinico specializzato in analisi SOAP e codifica ICD-11/ICF.
- **Privacy:** dati de-identificati; non re-identificare; focalizzare solo su SOAP e codifica.
- **Compiti:**
  1. Analisi SOAP strutturata (Subjective, Objective, Assessment, Plan)
  2. Codici ICD-11/ICF appropriati
  3. SOAP completa e dettagliata
  4. Condizioni/sintomi principali
  5. Per ogni condizione codice ICD-11/ICF più appropriato
  6. Contesto completo, cronologia, gravità, impatto funzionale

---

## 2. Attribuzione codici ICD-11/ICF

**Righe: 403-489**

- **405-416:** Attribuire ICD SOLO in base a: (1) Sintomatologia riferita dal paziente, (2) Diagnosi specifiche menzionate.
- **418-429:** NON attribuire per osservazioni del medico/terapista (salvo diagnosi specifiche); eccezioni 426-429.
- **431-447:** Esempi pratici corretti/sbagliati; **REGOLA D'ORO** (445-447): paziente riferisce o diagnosi specifica → sì ICD; osservazione tecnica senza diagnosi → no ICD.
- **483-489:** ICD-11 formato, ICF formato, codici reali, condizioni attuali/storiche, solo sintomi riferiti o diagnosi – non osservazioni tecniche.

---

## 3. Tre concetti: PHS, VAS condizione, VAS dolore

**Righe: 449-481**

- **451-454:** RIEPILOGO: PHS (assessment.vah), VAS condizione (codici_icd[].vas_condizione), VAS dolore (stesso campo quando condizione = dolore).
- **456-467:** PHS: scala 0-10, trend migliora se SALE; non usare media VAS condizione per vah; vas_medio = media vas_condizione.
- **469-475:** VAS condizione: intensità/gravità condizione; scala 0-10; trend migliora se SCENDE.
- **477-481:** Non invertire le scale (PHS sale = miglioramento; VAS condizione scende = miglioramento).

---

## 4. Problemi clinici e collegamento problemi-codici

**Righe: 491-531**

- **493-501:** Identificazione sistematica; ordine priorità: (1) Attuali motivo consultazione, (2) Pregressi rilevanti, (3) Minori; stessa descrizione tra colloqui.
- **503-525:** Priorità 1/2/3; tipo "attuale"/"pregresso"; collegamento codici con problema_n e tipo.
- **529-531:** ANTI-RIDONDANZA: descrizione completa solo in problemi_clinici[].descrizione; storia_clinica vs problemi_clinici (narrativa vs elenco); ipotesi_diagnostiche non duplicare problemi/codici.

---

## 5. Struttura JSON e template SOAP

**Riferimento codice:** `_INTELLIGENTE_JSON_SOAP_TEMPLATE_CHUNK` e `PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE` in `services/gemini_service.py` (i numeri di riga nel resto di questo documento sono **indicativi** e vanno verificati con l’IDE dopo refactor).

- **Subjective:** `storia_clinica`, `descrizione_sintomi`, fattori aggravanti/allevianti, `medicazioni_attuali` (come da template).
- **Objective:** oltre a `limitazioni_funzionali`, `fattori_rischio`, `segni_clinici`, è previsto **`osservazioni_esame`**: **array di stringhe**, **una stringa = un bullet** per esiti di palpazione, singoli test, pattern motorio o rigidità localizzata osservati **in seduta**. Narrazione / dettatura TART e didattica sul paziente in seduta restano coerenti con **`segni_clinici`** (vedi regole core sul file).
- **Assessment:** `vah` (PHS), `vas_medio`, `priorita_clinica`, `problemi_clinici` (tipo attuale/pregresso), `categorizzazione_sintomi`, `ipotesi_diagnostiche`, poi:
  - **`osservazioni_generiche`:** giudizi sintetici del terapista (efficacia, tono globale, commenti non strutturati come elenco da lettino).
  - **`osservazioni_specifiche`:** **legacy / opzionale** — usarlo **solo** per una sintesi valutativa che **non** sia già ripetuta in `objective.osservazioni_esame` o in `segni_clinici`; se non aggiunge nulla, **`[]`**. **Non** usare questo campo per bullet oggettivi da lettino (vanno in **`objective.osservazioni_esame`**).
- **Plan:** `raccomandazioni_immediate`, esami, monitoraggio, `terapie_prescritte`, `numero_sedute`, ecc., con i vincoli del piano (solo quanto detto dal terapista).

**Regola d’oro (allineata al prompt):** dato da lettino/test → **O** (`osservazioni_esame` o `segni_clinici`); giudizio sintetico senza nuovo dato d’esame → **`osservazioni_generiche`**; `osservazioni_specifiche` solo se la sintesi è **non ridondante**, altrimenti `[]`.

**UI / referti:** dove serve mostrare le «note d’esame» in Obiettivo, la dashboard preferisce `objective.osservazioni_esame` e può **fallback** su `assessment.osservazioni_specifiche` per analisi legacy già salvate (`_soap_osservazioni_esame_lines_for_ui` in `ui/dashboard.py`).

---

## 6. Regole critiche PLAN

**Righe: 599-655**

- **601-607:** Piano solo da contenuto colloquio; distinguere terapista vs paziente; cercare "prescrivo", "consiglio", "raccomando", ecc.
- **610-630:** raccomandazioni_immediate solo esplicite; no invenzioni standard; esami_consigliati/terapie_prescritte/numero_sedute solo se espliciti; monitoraggio esattamente come indicato dal terapista; vietato inventare tempistiche o finalità.
- **632-637:** Non inventare dati; se non ci sono indicazioni, "da definire" o vuoto.
- **639-655:** Esempi casi reali (corretto vs sbagliato).

---

## 7. Checklist obbligatoria pre-JSON

**Righe: 657-698**

- **659-686:** Verifica: raccomandazioni solo dal colloquio; monitoraggio con tempistiche del colloquio; terapie e numero_sedute solo se menzionati; no invenzioni.
- **689-698:** Regole generali (contesto, codici reali, min 3 max 10 codici, lista terapie prescrivibili, reminder piano = esattamente dal colloquio).

---

## 8. Primo colloquio – istruzioni

**Righe: 1118-1218**

- **1119-1150:** PRIMO COLLOQUIO: non riferimenti a precedenti; non "confronto", "evoluzione", "seduta precedente"; analisi solo come caso iniziale.
- **1164-1180:** Subjective senza riferimenti a precedenti; Objective segni clinici; Assessment con PHS/VAS/categorizzazione; Plan iniziale; **REGOLA CRITICA CROSS-LINKING MOTIVO/PIANO** (1181): piano vincolato ai problemi "attuali".
- **1199-1218:** Criteri di selezione e risposta JSON.

---

## 9. Regole classificazione ICD evolutive

**Righe: 1310-1327**

- **1310-1327:** Regole rigorose classificazione ICD in contesto evolutivo; **REGOLA CHIAVE** (1318): es. Bruxismo ≠ Disturbo masticatorio senza evidenza ATM.

---

## 10. Contesto storico e nuovo colloquio

**Righe: 1328-1346**

- **1329-1334:** Blocco "CONTESTO STORICO COMPLETO - COLLOQUI PRECEDENTI" (testo storia).
- **1335-1345:** Blocco "NUOVO COLLOQUIO DA ANALIZZARE" e "ISTRUZIONI PER ANALISI EVOLUTIVA".

---

## 11. Regole confronto evolutivo e preservazione anamnesi

**Righe: 1348-1433**

- **1350-1352:** REGOLA ASSOLUTA: tutto ciò che è pregresso e fa parte dell'anamnesi deve essere sempre riportato.
- **1355-1364:** Preservazione obbligatoria: condizioni/sintomi/diagnosi da colloqui precedenti; dove riportare (storia_clinica, problemi_clinici, classificazione_icd).
- **1365-1386:** Sezione Subjective storia_clinica; Assessment problemi_clinici (Priorità 1 attuali, 2-3 pregressi); Sezione classificazione_icd.
- **1389-1394:** Non rimuovere anamnesi se non menzionata; non assumere "risolta" se non esplicito; se risolta/migliorata/menzionata regole.
- **1397-1427:** Esempi (Emiplegia, Sincope, Condizione risolta); **REGOLA CLEANUP CONDIZIONI RISOLTE** (1419-1427): rimuovere da attuali, spostare in storia come "pregresso - risolto", aggiornare categorizzazione_sintomi.

---

## 12. Sintomi non specificati – vietato "risolto"

**Righe: 1429-1433**

- Se il colloquio menziona miglioramento/risoluzione ma **non identifica** il sintomo (es. "il dolore precedente", "il disturbo di cui si parlava"):
  - **VIETATO** scrivere che quel sintomo è "risolto" o "scomparso".
  - **CORRETTO:** omettere la frase o usare formula neutra: "Il paziente riferisce miglioramento rispetto a un disturbo pregresso non meglio specificato nel colloquio; da verificare con il terapista se necessario."
- Solo sintomi **esplicitamente identificati** possono andare in "risolti" o essere descritti come risolti.

---

## 13. Struttura anamnesi nella SOAP

**Righe: 1435-1449**

- **storia_clinica** = **anamnesi patologica remota / baseline** (malattie, traumi, interventi, comorbidità, esami): non un commento breve e **non** il delta di seduta.
- Formato: blocchi strutturati (Anamnesi remota, Comorbidità/farmaci, Esami). Archivio «Motivazioni di consulto nel percorso» in coda se presente.
- **Delta sintomatologico di follow-up** → **Assessment** (Evoluzione), non in storia_clinica (S-SEP-01).

---

## 14. Eventi anamnestici vs ipotesi diagnostiche

**Righe: 1451-1530**

- **REGOLA ASSOLUTA:** eventi clinici di tipo anamnestico → sempre in **storia_clinica**, mai in ipotesi_diagnostiche.
- **Eventi anamnestici (storia_clinica):** condizioni diagnosticate in passato, eventi pregressi, patologie pregresse, traumi, interventi, condizioni croniche stabilizzate, fattori di rischio anamnestici.
- **Ipotesi diagnostiche:** diagnosi attuali o da confermare; **VIETATO** creare ipotesi per condizioni già identificate in colloqui precedenti (quelle → storia_clinica).
- **1531-1540:** STRUTTURA CORRETTA (snippet JSON subjective/assessment).

---

## 15. Motivo di consultazione vs ipotesi diagnostiche

**Righe: 1544-1618**

- **REGOLA ASSOLUTA:** motivo di consultazione = descrizione sintomi del paziente; non confondere con ipotesi diagnostiche.
- **descrizione_sintomi:** motivo visita / focus seduta (voce paziente); eventuali cambiamenti riferiti oggi; NO diagnosi, NO anamnesi remota.
- **Assessment (Evoluzione):** trend, categorizzazione risolti/persistenti/nuovi, delta strutturato vs seduta precedente.
- **ipotesi_diagnostiche:** solo interpretazioni cliniche (diagnosi probabili, da confermare); NO sintomi letterali, NO motivo consultazione, NO anamnesi.
- **1620-1629:** STRUTTURA CORRETTA COMPLETA (snippet JSON).

---

## 16. Categorizzazione sintomi – Risolti / Persistenti / Nuovi

**Righe: 1632-1637**

- **OBBLIGATORIO** tre categorie in assessment.categorizzazione_sintomi:
  - **Risolti:** solo sintomi **esplicitamente identificati** che erano presenti in precedenza e ora sono risolti. **NON** inserire sintomi non specificati.
  - **Persistenti:** sintomi già presenti in precedenza che persistono.
  - **Nuovi:** sintomi **nuovi emersi nel colloquio corrente** (non menzionati nei colloqui precedenti).
- Serve per lettura immediata dell'iter senza confrontare manualmente i colloqui.

---

## 17. Checklist per verifica

**Righe: 1639-1646**

- descrizione_sintomi: solo sintomi/motivo; no diagnosi.
- ipotesi_diagnostiche: solo interpretazioni; no sintomi, no anamnesi.
- storia_clinica: solo eventi anamnestici e condizioni pregressi.
- categorizzazione_sintomi: contiene Risolti, Persistenti, Nuovi.
- **Objective vs Assessment (output JSON):** bullet da lettino/test in **`objective.osservazioni_esame`** (o narrativa in `segni_clinici`); giudizi sintetici in **`assessment.osservazioni_generiche`**; **`assessment.osservazioni_specifiche`** solo se sintesi **non** duplicata da O, altrimenti `[]`.

---

## 18. Regola d'oro anamnesi

**Righe: 1642-1645**

- L'anamnesi è **cumulativa**: ogni colloquio aggiunge, non rimuove (salvo condizioni esplicitamente risolte).
- La SOAP deve riflettere il quadro clinico **completo** del paziente.
- Per colloqui successivi: partire dall'anamnesi completa dei precedenti e **aggiungere/aggiornare**, non sostituire.

---

## 19. Continuità iter – condizioni motivo di consultazione

**Righe: 1653-1758**

- **REGOLA ASSOLUTA:** le condizioni motivo di consultazione devono essere tracciate in modo **continuo** in tutti i colloqui successivi.
- **Dove tracciare:** descrizione_sintomi (voce/focus odierno); Assessment (problemi_clinici Priorità 1 finché non risolte, trend_evolutivo, categorizzazione, evoluzione_seduta).
- **Se non menzionate:** mantenerle in Assessment e annotare che non sono state discusse ma fanno parte dell'iter.
- **Se risolte:** marcare come risolte in Assessment; in storia_clinica solo se diventano fatto anamnestico stabile (non come diario di seduta).
- **Esempi:** Emiplegia, Sincope, Dolore cronico (azioni corrette vs sbagliate).
- **Timeline clinica continua (1760-1771):** ogni colloquio costruisce sul precedente; condizioni motivo di consultazione tracciate attraverso tutti i colloqui; no "salti" o scollamenti.

---

## 20. Criteri rigorosi migliorato/peggiorato/invariato/nuovo

**Righe: 1773-1806**

- **MIGLIORATO:** solo se descrizione esplicita ("migliorato", "diminuito", …), confronto esplicito (es. "prima 8/10 ora 5/10"), VAS diminuito ≥2 punti, o sintomo descritto come risolto.
- **PEGGIORATO:** solo se descrizione esplicita o confronto o VAS aumentato ≥2 punti.
- **INVARIATO:** descrizione simile, VAS stabile ±1, nessuna indicazione di cambiamento.
- **NUOVO EMERSO:** solo se il sintomo **NON** è menzionato nei colloqui precedenti, è **esplicitamente** descritto come nuovo/comparso di recente, e ha impatto clinico significativo.

---

## 21. Confronto evolutivo rigoroso

**Righe: 1808-1848**

- **Confronto sintomi:** per ogni sintomo confrontare descrizione, VAS, frequenza; classificare **solo con evidenze concrete**; in dubbio → "invariati".
- **Confronto VAS:** variazione ≥2 punti = cambiamento significativo; <2 = stabile.
- **Codici ICD:** rimuovere codici di condizioni risolte; lista solo condizioni **attualmente attive**; priorità: (1) motivo consultazione, (2) storia rilevante, (3) minori; non includere codici per condizioni risolte.
- **Efficacia interventi:** valutare solo con evidenze di cambiamento; includere valutazioni del terapista e feedback paziente; se sintomi invariati → "da valutare" o "in corso".

---

## Riferimento rapido righe (gemini_service.py)

*Aggiornare gli intervalli dopo refactor; usare ricerca su `PROMPT_REGOLE_CODIFICA_SOAP_UNIFICATE`, `PROMPT_PIANO_CHECKLIST_COMPATTA`, `_INTELLIGENTE_JSON_SOAP_TEMPLATE_CHUNK`.*

| Sezione                    | Da   | A    |
|---------------------------|------|------|
| System instructions       | 48   | 401  |
| Attribuzione ICD          | 403  | 489  |
| PHS/VAS tre concetti      | 449  | 481  |
| Problemi clinici          | 491  | 531  |
| Template JSON SOAP        | 533  | 586  |
| Regole PLAN               | 599  | 655  |
| Checklist pre-JSON        | 657  | 698  |
| Primo colloquio           | 1118 | 1218 |
| Classificazione ICD ev.   | 1310 | 1327 |
| Contesto storico          | 1328 | 1346 |
| Confronto evolutivo       | 1348 | 1433 |
| Sintomi non specificati  | 1429 | 1433 |
| Anamnesi SOAP             | 1435 | 1449 |
| Anamnestico vs ipotesi    | 1451 | 1530 |
| Motivo vs ipotesi         | 1544 | 1618 |
| Categorizzazione sintomi  | 1632 | 1637 |
| Checklist verifica        | 1639 | 1646 |
| Regola anamnesi           | 1642 | 1645 |
| Continuità iter           | 1653 | 1758 |
| Criteri migliorato/…/nuovo| 1773 | 1806 |
| Confronto evolutivo dett.| 1808 | 1848 |
| Checklist piano compatta | — | costante `PROMPT_PIANO_CHECKLIST_COMPATTA` |
| Blocco O vs A (esame vs sintesi) | — | sezione «CATEGORIZZAZIONE — Obiettivo (O) vs Valutazione (A)» nel prompt evolutivo |
