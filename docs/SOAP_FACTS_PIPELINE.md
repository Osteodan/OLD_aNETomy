# SOAP Facts Pipeline (consult architecture)

Path **produzione** resta `browser_grezzo` + motori legacy. Questa pipeline gira in
**shadow** e produce fatti tracciabili → bozza SOAP → lista `verifica[]`.
Cutover produzione: **opt-in** `ANETOMY_SOAP_FACTS_CUTOVER` (default **OFF**).
**Niente pezze regex O/A/P** sul path produzione legacy.
**Niente hack paziente-/colloquio-specifici** nell’extractor o nel compiler.

Vedi anche `docs/SOAP_STRANGLER.md` (nucleo strangler riusato) e `docs/ACQUISIZIONE_VOCE.md`.

## Programma (acquisizione → facts → shadow → futuro cutover)

```
Box unico colloquio (+ note reinterpretazione OPPURE ⟦clinico⟧ / mic-on inline)
    → salvataggio: testo_colloquio + note_operatore (marcatori inline nel grezzo)
    → analisi Smart/Clinica: compose grezzo + blocco CLINICO/NOTE AGGIUNTIVE
    → browser_grezzo SOAP (produzione, invariata come path primario)
    → in parallelo: facts pipeline (grezzo dialogo + note_cliniche)
         → report data/soap_facts_shadow/  (default ON, opt-out =0)
         → enrich additivo S/O/A/P da note (secondo canale clinico)
         → sintomi/QoL nota → S+ anche su S ricca; mai replace S ricca→scheletrica
         → dedupe vs grezzo; hard conflict → verifica[]
    → cutover opt-in ANETOMY_SOAP_FACTS_CUTOVER=1 (default 0):
         SOAP body = facts-compiled S/O/A/P (+ note); Gemini SOAP saltato (ICD vuoto/opz.)
```

Wiring: `compose_testo_analisi_from_colloquio` → `applica_motori_soap_corpus` /
`SmartService.analizza_colloquio` → `maybe_run_facts_shadow_after_motori`.
Con cutover ON, Smart salta `browser_grezzo`/Gemini SOAP e usa `draft_to_production_soap`.
Split automatico del footer `NOTE AGGIUNTIVE` se `note_cliniche` non passata esplicitamente
(`split_analisi_grezzo_e_note`).

Vedi checklist gold: `docs/SOAP_FACTS_HOLDOUT.md`.

## Flusso facts

```
trascrizione (L0 grezzo, immutabile) + note_cliniche opz.
    → estrazione tracciabile: ClinicalFact[] (fatto + fonte + destinazione)
    → bozza SOAP (compiler deterministico)
    → verifica ambiguità (verifica[])
    → conferma operatore  (UI — contratto sotto)
    → salvataggio         (fuori scope cutover)
```

API: `core.soap_strangler.facts_pipeline.run_facts_pipeline(grezzo, note_cliniche=…)`.

## Schema SSOT — `ClinicalFact` (`soap-facts.v1`)

Moduli: `core/soap_strangler/schema.py` + `facts_schema.py`.

| Campo | Valori / note |
|-------|----------------|
| `id` / `fact_id` | stabile |
| `text_norm` | testo normalizzato (**no invenzioni**) |
| `text_raw` | span originale opzionale |
| `source` | `paziente` \| `clinico` \| `documento` \| `incerto` |
| `dest` | `S` \| `O` \| `A` \| `P` \| `ignore` |
| `kind` | `symptom` \| `limitation` \| `test` \| `palpation` \| `imaging` \| `interpretation` \| `treatment_done` \| `treatment_plan` \| `drug` \| `laterality_pending` \| … |
| `span` / `quote` / `timestamp` | evidenza sul grezzo |
| `confidence` | 0–1 |
| `needs_review` | bool |
| `ambiguity_reason` | es. `vertebral_level_asr_garbled`, `missing_laterality`, `drug_dosage_unclear`, `fascia_toraco_lombare_asr` |

**Lean** vale solo per atomi inventario LLM OUT — la prosa S compilata resta **ricca** evidence-gated.

---

## Regole di estrazione (ASR → ClinicalFact) — corpus-general

Famiglie **window-based** per ogni colloquio. Vietati stringhe paziente, date seduta, nomi cliniche/ospedali come unico pattern.

| Famiglia | `source` | `dest` | Note |
|----------|----------|--------|------|
| Anatomia + sintomo (voce paziente) | `paziente` | `S` | Inventario + finestra; **vietato** stub «sintomo riferito» |
| HPI slot (onset/durata/FANS/path) | `paziente` | `S` | Solo se attestato sul grezzo |
| APR / drug atomici | `paziente` | `S` | Un evento per fatto; dose dubbia → `needs_review` |
| Test / ROM / palpazione / osservazione movimento | `clinico` | `O` | TART solo con scala esplicita; altrimenti review |
| Segmenti mic-on `⟦mic:clinico_o⟧` / `⟦clinico⟧` / note reinterpretazione | `clinico` | `S`/`O`/`A`/`P` | Sintomi/QoL→S; osservazioni→O; ipotesi→A; piano/farmaci→P; vedi `docs/ACQUISIZIONE_VOCE.md` |
| Imaging / referto citato | `documento` (+ ref) | `O` | Senza ref → `needs_review` / `imaging_ref_unclear` |
| Interpretazione / ipotesi | `clinico` | `A` | Spesso `needs_review` (`interpretation_hypothesis_only`) |
| Trattamento eseguito oggi | `clinico` | `P` | `kind=treatment_done` |
| Piano / domicilio / rivalutazione | `clinico` | `P` | `kind=treatment_plan` |
| ASR anatomia / livelli vertebrali garbled | `incerto` | `ignore` o O+review | **Mai** inventare certezza di score/lato |

### Normalizzazione (frozen)

- Dizionario anatomico + typo ASR → `anatomy_ref` (**senza** completare fatti).
- **Mai** inventare lateralità / farmaci / chirurgia / score esame.
- Dubbio ASR → `needs_review=true` + `ambiguity_reason`; `source=incerto` se speaker non chiaro.

Moduli: `extract.py` (S/APR/HPI) + `extract_exam.py` (O/A/P/ASR) + `ambiguity.py` + `anatomy.py`.

---

## Regole di impaginazione (facts → bozza SOAP) — corpus-general

| Sezione | Regola |
|---------|--------|
| **S** | Prosa da `source=paziente`. Sintomi/QoL da note (`source=clinico`, dest S) → `note_sintomi_additivi` poi enrich **additivo** su produzione (anche S ricca). **Mai** replace S ricca con S scheletrica. Lead = motivo attuale dominante. **Vietato** doppia lateralità / stub inventario. HPI/APR solo se attestati. |
| **O** | Solo `clinico`/`documento` (test/palp/limitation/imaging). Un distretto per finding. No leak S, no linguaggio trattamento, no dump ASR. Fatti `needs_review` → solo `verifica[]`, non score «certo». |
| **A** | Sintesi breve da `interpretation`; ipotesi taggate; mai paste S/ASR. |
| **P** | Split `eseguito_oggi` (`treatment_done`) vs `programmato` (`treatment_plan`); niente invenzione. |
| Ambiguità / conflitto nota | → `verifica[]` — mai silent-drop dei fatti nota |

Moduli: `compile_draft.py`, `compile_s.py`, `compile_o.py`, `layout_text.py`.

---

## Shadow + cutover

```powershell
# Shadow facts: default ON (log + enrich additivo). Opt-out:
$env:ANETOMY_SOAP_FACTS_SHADOW = "0"
# report: data/soap_facts_shadow/

# Cutover facts→SOAP body (default OFF — non sostituisce browser_grezzo):
$env:ANETOMY_SOAP_FACTS_CUTOVER = "1"
# Con cutover=1 lo shadow si attiva comunque; Gemini SOAP viene saltato (ICD vuoto).

# Strangler pesante resta opt-in separato:
$env:ANETOMY_SOAP_STRANGLER_SHADOW = "1"
```

| Flag | Default | Effetto |
|------|---------|---------|
| `ANETOMY_SOAP_FACTS_SHADOW` | ON (runtime) | Log + enrich additivo S/O/A/P da note |
| `ANETOMY_SOAP_FACTS_CUTOVER` | **OFF** | ON → SOAP body = compiler facts (+ note); skip Gemini SOAP |
| `ANETOMY_SOAP_STRANGLER_*` | OFF / hard-off | Path strangler legacy (separato) |

Hook: `applica_motori_soap_corpus` → `maybe_run_shadow_after_motori`
→ facts shadow + (se cutover) `apply_facts_cutover_to_soap`.
Enrich (cutover OFF): additivo S+/O/A/P con dedupe; mai replace S ricca → scheletrica.

## Interfaccia conferma (UI Smart)

1. Dopo analisi, in **Seduta** compare il box **«Da confermare»** (`verifica_da_confermare` / `_verifica_ui`).
2. Ogni voce ha «Ok, visto» (ack persistito in `_verifica_ack` sulla SOAP) o «Segna tutti come visti».
3. Contratto completo (edit source/dest, preview side-by-side) resta evolutivo; oggi: lista ambiguità chiare, no jargon debug.

## Process recommendation (opzionale)

A fine seduta: 2–3 minuti di dettatura strutturata (S paziente / O score / P fatto+piano)
riduce ASR ambiguo su anatomia e livelli vertebrali. Non implementato qui.

## Testdata

| Path | Ruolo |
|------|--------|
| `testdata/soap_facts/synth_*.txt` | **Regressione obbligatoria** — ≥2 grezzi sintetici, pattern clinici diversi, stesse famiglie di regole |
| `testdata/soap_facts/*_facts_gold.json` | Holdout reale — **solo validazione** schema/verifica, mai oggetto di pezza `if colloquio_id==…` |
| `testdata/soap_facts/*_draft_soap.txt` | Output compiler da regole generali (rigenerabile) |

```powershell
pytest tests/test_soap_facts_pipeline.py tests/test_soap_strangler_unit.py -q
```

## OUT of scope

- Deploy VPS / cutover forzato in produzione senza gold
- Fix regex O/A/P ad hoc sul path `browser_grezzo` (oltre scrub O facts)
- Editor fatti source/dest completo
- UX dettatura fine-seduta strutturata
- Pezze per singolo colloquio/paziente
- Toolbar mic su Clinica Streamlit (gap documentato in `ACQUISIZIONE_VOCE.md`)
