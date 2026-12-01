# Indice OSIICS locale (modalità sportiva)

In **Codici & VAS** (colloquio in modalità **Sportiva**) l’app può offrire una **ricerca offline** su un CSV normalizzato, sullo stesso schema dell’indice ICD‑11 MMS locale.

## 1. Procurarsi un elenco codici

Usa un export ufficiale o di lavoro (Excel/CSV) del sistema **OSIICS** (es. versione 16), oppure un CSV già con colonne `codice` e `descrizione`.

## 2. Generare `osiics_codes.csv`

Dalla root del progetto:

```bash
python tools/build_osiics_index.py --input "PERCORSO/OSIICS.xlsx"
```

### File `OSIICSversion16.xlsx` (John Orchard)

Il primo foglio è solo **categorie IOC / regioni**, non l’elenco codici. Per l’indice completo (~1763 voci) usa il foglio principale:

```bash
python tools/build_osiics_index.py --input "OSIICSversion16.xlsx" --sheet "OSIICS 16.0 codes by IOC cats" --code-col Code --desc-col Diagnosis
```

I fogli *Added codes vers 16* e *Female codes* contengono per lo più codici già presenti nel foglio principale; l’unione non cambia il conteggio univoco.

Opzioni utili:

- `--output` — percorso CSV di destinazione (default: `data/classifications/osiics_codes.csv`)
- `--sheet` — indice (`0`, `1`, …) **oppure nome** del foglio Excel (consigliato per OSIICS 16)
- `--code-col` / `--desc-col` — nomi esatti delle colonne se l’auto‑rilevo non basta

Variabile d’ambiente **`ANETOMY_OSIICS_CSV`** (o entry in `secrets`/config) punta a un CSV alternativo.

## 3. Formato output

Il tool produce sempre:

| codice | descrizione |
|--------|-------------|
| …      | …           |

Stesso contratto di `icd11_mms_en.csv` per il modulo `core/osiics_local_lookup.py`.

## 4. In app

Con il file presente e valido, in **Modifica → Aggiungi nuovo codice** (analisi sportiva) compare la sezione **Ricerca locale OSIICS**: nessuna rete, solo filtro sul CSV.
