# SOAP Strangler — fatti clinici → compilatore → gate fail-closed

Path **produzione** = **legacy** (browser / scrub / `applica_motori_soap_corpus`).
Il nucleo `core/soap_strangler/` gira in **ombra** solo se esplicitamente attivato.
Cutover (sostituzione S/O) è **hard-off** finché non si firmi gold clinico.

## Freeze legacy (regola di lavoro)

**Niente pezze regex / scrub additivi su `soap_extract_quality` (né polish O
caso-per-caso) per “migliorare la qualità SOAP”.**

| Dove si lavora | Cosa è ammesso |
|----------------|----------------|
| `core/soap_strangler/*` | Extractor fatti, compiler S/O/P1–P3, gate, shadow |
| `testdata/soap_gold/` | Gold firmati dall’utente = criterio di successo |
| Legacy (`soap_extract_quality`, polish, salvage) | **FREEZE** — solo bug bloccante crash; nessuna pezza qualità |
| Cutover produzione | **OFF** finché doppio flag esplicito (vedi sotto) |

Se serve qualità SOAP nuova → fatti + compiler strangler + gold. Non “un’altra
regex sul path vecchio”.

## Flusso

```
L0 grezzo (immutabile)
   │
   ▼
L1 FactSet  ← detector-first (s_clinical_inventory + anamnesi)
            ← AI JSON opzionale (ANETOMY_SOAP_STRANGLER_AI=1)
   │
   ▼
validate_factset
   │
   ▼
compile_subjective (S)  →  compile_objective (O/DS tipizzati)
                      →  compile_codes (P1 da sintomi, P2 APR, P3 da O/DS)
                      →  compile_plan (template da P1)
   │
   ▼
gate_soap_document  (fail-closed)
   │
   ▼
L2 SoapDocument  (+ report shadow in data/soap_strangler_shadow/)
```

## Facts consult (Phase 1)

Architettura esterna: fatti tracciabili (`source`/`dest`/`needs_review`) → compiler →
`verifica[]`. Doc operativa: **`docs/SOAP_FACTS_PIPELINE.md`**. Gold pilot:
`testdata/soap_facts/`. Flag shadow aggiuntivo: `ANETOMY_SOAP_FACTS_SHADOW=1`
(alias dello strangler shadow — stesso hook, nessun cutover).

## Flag env

| Flag | Default | Effetto |
|------|---------|---------|
| `ANETOMY_SOAP_STRANGLER_SHADOW` | `0` | `1` → hook in `applica_motori_soap_corpus` esegue pipeline in parallelo, **non** muta S/O persistita |
| `ANETOMY_SOAP_FACTS_SHADOW` | `1` (runtime) | Default ON: report `data/soap_facts_shadow/` + enrich O/A/P additivo da note/clinico; opt-out `=0`. Sotto pytest default off. |
| `ANETOMY_SOAP_STRANGLER_CUTOVER` | `0` | Ignorato finché `_CUTOVER_HARD_OFF=True` in `shadow.py`. Anche dopo: serve `=1` **e** gate accepted |
| `ANETOMY_SOAP_STRANGLER_SHADOW_DIR` | *(vuoto)* | override cartella report (default `data/soap_strangler_shadow/`) |
| `ANETOMY_SOAP_STRANGLER_AI` | `0` | `1` → adapter Gemini riempie **fatti JSON** (non prosa SOAP); detector resta default / safety-net |
| `ANETOMY_SOAP_STRANGLER_AI_PREFER` | `0` | `1` → AI prima, detector additivo |

### Cutover = doppio flag esplicito

1. Abbassare `_CUTOVER_HARD_OFF = False` in `core/soap_strangler/shadow.py` (dopo gold)
2. **e** `$env:ANETOMY_SOAP_STRANGLER_CUTOVER = "1"`
3. **e** gate accepted

Finché (1) resta True, anche CUTOVER=1 non sovrascrive SOAP persistita.

## Come attivare shadow (PowerShell)

```powershell
cd "C:\Users\sfeno\Desktop\aNETomy - Copia"
$env:ANETOMY_SOAP_STRANGLER_SHADOW = "1"
# opzionale: $env:ANETOMY_SOAP_STRANGLER_SHADOW_DIR = "C:\path\reports"
# opzionale AI fatti: $env:ANETOMY_SOAP_STRANGLER_AI = "1"
```

Poi esegui analisi / sync / export come al solito. Dopo i motori legacy, se
shadow=1, compaiono report in `data/soap_strangler_shadow/`:

- `shadow_*.json` — metriche + issues
- `shadow_*.txt` — summary leggibile (domini, gate, preview S/O, P1/P2/P3)
- `metrics.jsonl` — append-only

Confronta shadow vs SOAP legacy. **Non** impostare cutover in produzione.

## Firma gold (criterio di successo)

Vedi `testdata/soap_gold/README.md` (checklist 7 punti). Solo dopo firma clinica
→ `status: gold_ready`. I draft `draft_needs_clinician` sono skippati dai test.

## Smoke / test

```powershell
python -c "from core.soap_strangler import run_strangler_pipeline, shadow_enabled; print('shadow', shadow_enabled()); print(run_strangler_pipeline('Dolore cervicale da un anno. Fastidio mandibola e voce.')['accepted'])"
pytest tests/test_soap_strangler_unit.py tests/test_soap_strangler_gold.py -q
```

## Cosa riusa / cosa non fa

- **Riusa:** `s_clinical_inventory`, `anamnesi_remota_estrazione`, tassonomia anatomica
  strangler, hook motori, stack Gemini (adapter opzionale), DB/UI/PDF invariati.
- **Non fa:** pezze su `soap_extract_quality` per qualità; salvage/best-of nuovi;
  rewrite prosa multi-pass; DS da note libere; limature PDF caso-per-caso sul legacy;
  stringhe paziente-specifiche.

## Qualità nucleo (target)

- **S:** no dump ASR/dialogo; domini da inventory; lateralità se attestata.
- **O:** slot corretti; test sopraspinoso/sovraspinato → **spalla**; drop tronchi tipo «Granc.».
- **DS:** solo strutturali tipizzate.
- **P1:** da fatti sintomo (mai da O); **P2** APR; **P3** da finding O/DS.
- **Gate:** fail-closed con report leggibile in shadow dir.

## Distribuzione P1/P2/P3 via prompt

Contratto esplicito nel COMPITO browser (`soap_browser_path` / `soap_browser_compito`) e nello
schema strangler AI (`FACT_JSON_SCHEMA_HINT` / `codici_candidati`): ogni voce ha ambito P1|P2|P3 +
condizione + distretto + laterality + evidenza; codice null se incerto. P1 ← domini S (≥1/dominio);
P2 ← APR; P3 ← esame oggi. Fail-soft post-map: `integra_motivi_p1_da_subjective` (non motore primario).

### Gate P1 vs micro-agente ICD

| Layer | Ruolo | Flag |
|---|---|---|
| **Gate deterministico** (`integra_motivi_p1_da_subjective` / `gap_domini_p1_da_subjective`) | Ogni dominio sintomatico in `descrizione_sintomi` (inventario corpus-general) → ≥1 P1 Attuale con condizione+distretto+lato se attestato; **ICD null ok** | Sempre on nel path Codici→PDF |
| **Micro-agente ICD** (`core/codici_p1_icd_agente.py`) | Solo voci P1/P2 senza codice o ambigue: propone ICD da candidati locali + snippet; motori accettano/rifiutano (veto sede/lemma). **Non riscrive S/O** | `ANETOMY_P1_ICD_AGENT=0` default; `=1` on; `=auto` on-se-chiave Gemini |

Distinto da `ANETOMY_OMS_SELECTION_AGENT` (scelta tra top-N WHO già ricercati). Nessun cutover strangler.

Vedi anche `docs/SOAP_STRANGLER_PURGE.md` e `testdata/soap_gold/README.md`.
