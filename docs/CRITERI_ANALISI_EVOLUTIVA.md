# Criteri analisi evolutiva – Riepilogo e verifica

Riepilogo dei criteri evolutivi prefissati e stato di conformità nel codice.

---

## Modello a tre concetti (riferimento clinico e tecnico)

| Concetto | Campo / fonte | Significato | Trend miglioramento |
|----------|----------------|-------------|----------------------|
| **1. PHS** | `assessment.vah` | Salute percepita **generale** (un valore per colloquio). 10 = ottima, 0 = pessima. | **SALE** |
| **2. VAS condizione** | `codici_icd[].vas_condizione` | **Intensità/gravità della singola condizione** (dolore e/o altro: rigidità, limitazione, ecc.). Un valore per ogni codice. Media → `assessment.vas_medio`. | **SCENDE** |
| **3. VAS dolore** | Stesso campo `vas_condizione` | Quando la condizione **è** il dolore (es. lombalgia, cervicalgia), il valore in `vas_condizione` per quel codice è il **VAS dolore** per quella condizione. Termine clinico, non un campo separato. | Come VAS condizione |

**In sintesi:** PHS = solo `vah`; non derivare mai dal VAS medio. VAS medio (`assessment.vas_medio`) = media di `vas_condizione` dei codici ICD (calcolata, non copia del PHS). VAS dolore = uso clinico del valore quando la condizione è dolorosa.

---

## 1. PHS vs VAS condizione (distinzione obbligatoria)

| Criterio | PHS (Perceived Health Score) | VAS condizione |
|----------|------------------------------|----------------|
| **Cosa misura** | Percezione salute generale | Intensità/gravità della condizione ICD (dolore e/o altri aspetti) |
| **Scala** | 10 = ottima, 0 = pessima | 0 = assente/minima, 10 = massima |
| **Fonte dati** | **Solo** `assessment.vah` | `codici_icd[].vas_condizione` |
| **Trend miglioramento** | **SALE** (es. 5→7) | **SCENDE** (es. 8→3) |
| **Trend peggioramento** | **SCENDE** | **SALE** |

**Regola:** Il PHS proviene **solo** da `assessment.vah`. Il campo **`assessment.vas_medio`** è la **media dei VAS condizione** (`codici_icd[].vas_condizione`): intensità/gravità per ogni condizione, non solo dolore. Viene calcolato e salvato come media, non è una copia del PHS.

---

## 2. Criteri trend evolutivo (storia tra colloqui)

- **PHS:** confronto tra colloqui: se l’ultimo valore è **maggiore** del primo → MIGLIORAMENTO; se **minore** → PEGGIORAMENTO; uguale → STABILITÀ.
- **VAS condizione:** media di `vas_condizione` sui codici ICD per ogni analisi (intensità/gravità condizione, non solo dolore); se la media **diminuisce** tra primo e ultimo colloquio → MIGLIORAMENTO; se **aumenta** → PEGGIORAMENTO; uguale → STABILITÀ.
- **Primo colloquio:** nessun confronto evolutivo; nessun riferimento a “precedenti colloqui” o “evoluzione rispetto a…”; `trend_evolutivo` assente o “N/A - Primo colloquio”.

---

## 3. Preservazione anamnesi (SOAP evolutiva)

- Storia clinica pregressa e condizioni permanenti/croniche **sempre** riportate.
- Dove: `subjective.storia_clinica` e `assessment.problemi_clinici` con tipo `"pregresso"` (Priorità 2–3).
- Validazione: `SOAPValidator._verifica_storia_anamnestica_cumulativa` (e integrazione in `valida_e_corregge_soap_evolutiva`).

---

## 4. Motivo di consultazione primario (iter continuo)

- Condizioni motivo di consultazione in **Priorità 1** (`problema_n: 1, 2, 3…`) finché non dichiarate risolte.
- Tracciate in: `subjective.descrizione_sintomi`, `assessment.problemi_clinici` (tipo `"attuale"`), `assessment.trend_evolutivo`, `analisi_evolutiva.confronto_sintomi`.
- Validazione: `SOAPValidator._verifica_motivo_consultazione_primario` e `_traccia_condizioni_motivo_consultazione`.

---

## 5. Rimozione problemi risolti dalla SOAP evolutiva

- Se sintomo/condizione è “risolto”, “guarito”, “scomparso” (o simili):
  - **Rimuovere** da `classificazione_icd` / `codici_icd` con tipo `"attuale"`.
  - **Rimuovere** da `problemi_clinici` tipo `"attuale"`.
  - **Aggiornare** `categorizzazione_sintomi` / stato in Assessment (risolti).
  - In `storia_clinica` solo se diventa fatto anamnestico stabile (baseline), non come diario di risoluzione della seduta.
- Validazione: `SOAPValidator._rimuovi_problemi_risolti`.

---

## 6. Percentuale miglioramento PHS

- Formula: `((PHS_attuale - PHS_precedente) / PHS_precedente) * 100`.
- Esempio: 7 → 8 = +14,3% salute.
- Aggiunta a `assessment.trend_evolutivo` e (se previsto) a un campo dedicato (es. `vah_percentuale_miglioramento`).
- Implementazione: `SOAPValidator._calcola_percentuale_miglioramento_vah`.

---

## 7. Criteri rigorosi per cambiamenti (analisi_evolutiva)

- Classificare miglioramento/peggioramento solo con evidenze concrete:
  - variazione VAS condizione ≥ 2 punti **e/o**
  - descrizioni esplicite (“migliorato”, “peggiorato”, “risolto”).
- Implementazione: `SOAPValidator._verifica_criteri_cambiamento_rigorosi`.

---

## 8. Persistenza storico

- Ogni analisi resta **immutata** nello storico (collegata al proprio `colloquio_id`).
- Le analisi storiche sono usate per confronto evolutivo e per calcolo trend (PHS, VAS condizione, percentuale PHS).

---

## Verifica effettuata (codice)

- **`features/evolutive_analysis.py`**
  - **PHS:** trend calcolato da `assessment.vah` / `assessment.vas_medio`; miglioramento = valore che sale. OK.
  - **VAS condizione:** in passato veniva usato `assessment.vas_medio` (cioè PHS), duplicando il PHS. **Corretto:** il trend è ora calcolato dalla **media di `codici_icd[].vas_condizione`** (intensità/gravità condizione, non solo dolore); miglioramento = media che scende. In cronologia si mostra “VAS condizione” con questa media.
- **`features/soap_validator.py`:** passi 1–6 di `valida_e_corregge_soap_evolutiva` rispettano i criteri sopra (anamnesi, motivo consultazione, problemi risolti, percentuale PHS, criteri di cambiamento).
- **`services/gemini_service.py`:** prompt evolutivo distingue PHS da VAS condizione; primo colloquio senza riferimenti evolutivi; istruzioni per preservazione anamnesi, Priorità 1 e rimozione problemi risolti.

---

## Assegnazione valori in codice (evitare confusione)

- **PHS (salute percepita):** fonte canonica **solo** `assessment.vah`. In lettura usare solo `vah`; per dati legacy senza `vah` si può usare `assessment.vas_medio` come fallback (in passato poteva contenere il PHS). **Il PHS non si deriva mai** dalla media dei codici ICD.
- **VAS medio (assessment.vas_medio):** è la **media di `codici_icd[].vas_condizione`** (VAS per condizione: intensità/gravità della condizione, non solo dolore). Va calcolata e salvata alla generazione/salvataggio analisi; non è una copia del PHS.
- **VAS condizione:** `codici_icd[].vas_condizione` = intensità/gravità della condizione ICD (dolore e/o altri aspetti). Media tramite `_get_vas_medio_icd()` o `assessment.vas_medio` se già salvata.
- **Logica trend:** PHS migliora se **sale** (delta > 0). VAS condizione migliora se **scende** (delta < 0). Non invertire le due logiche.

---

## Riferimenti

- `GESTIONE_VAS_VAH_SISTEMA.md` – definizioni VAS/VAH e trend.
- `VERIFICA_SISTEMA_SOAP_EVOLUTIVO.md` – requisiti e checklist SOAP evolutiva.
