# Origine del testo S ripetuto in rianalisi (ASR + inventario)

Perché, quando la rianalisi va male (flash-lite / MAX_TOKENS / Pipeline B OFF), la Subjective torna **sempre uguale**: frammenti grezzo ASR + bullet HPI strutturati — non (solo) non-determinismo Gemini.

## Il pezzo ripetuto (pattern)

```text
Con dolori alla notte, quindi cervicale movimento della testa molto limitato
Da quanto tempo… un anno e mezzo… palestra… ginocchio…
Dolore cervicale notturno… dopo incidente…
Dolore dorso-lombare…
Fastidio/dolore alla spalla…
masticazione… mano sinistra… Anca…
FANS…
Percorso di cure già intrapreso: … ortopedica, RM, … osteopata (~10 giorni).
```

- **Lead** = apertura telegrafica del grezzo / stub Gemini troncato.
- **Corpo** = inventario deterministico (`linee_sintomi_inventario_da_grezzo` + `path_cura_lines`).

Stesso grezzo ? stesso inventario ? stesso mashup a ogni rianalisi.

## Catena esatta (browser_grezzo)

1. **Gemini** (spesso flash-lite) produce S troncata / stub ASR, oppure `lean_so_retry` dopo MAX_TOKENS.
2. **Salvage** (`browser_salvage_s_from_candidates`) può copiare una S «più lunga» da un candidato MAX_TOKENS — ancora ASR/stub, non prosa ricca.
3. **Pipeline B OFF** ? niente `prosa_da_grezzo` + polish (nessuna riscrittura narrativa).
4. **`mark_soap_browser_grezzo` / `run_s_completezza_motor` ? `apply_browser_s_anti_shrink`**:
   - se S è thin vs inventario multi-dominio ? `_browser_rebuild_ds_from_inventory(tr, lead=ds0)`;
   - oppure `build_prosa_s_da_inventario(tr, lead=ds0)`.
5. **Glue**: `lead_s + " " + seed_inventario` dove `seed` = `_seed_descrizione_from_inventory` (join delle linee inventario + «Percorso di cure già intrapreso: …»).
6. **Buco lead**: `strip_dialogo_asr_da_s_text` / `testo_e_dump_dialogo_asr_s` **non** scartano il lead telegrafico (ha lemmi clinici) ? mash ASR+inventario.
7. **Buco seed (post-#34)**: anche senza lead ASR, l’inventario HPI appende fatti ridondanti con `;`, e `strip_dialogo_asr_da_s_text` spezzava su `;` + aggiungeva `.` ? mash «dopo incidente. dolore notturno.» / «palestra. con insorgenza…».

Log tipici: `lean_so_retry`, `browser_grezzo salvage S…`, `browser_grezzo anti-shrink S: domains_added=…` / `_soap_browser_s_rebuilt_inventory`.

## Funzioni coinvolte

| Ruolo | Dove |
|---|---|
| Inventario atomi + path | `core/s_clinical_inventory.py` ? `linee_sintomi_inventario_da_grezzo`, `path_cura_lines` |
| HPI enrich / sport join | `_arricchisci_linea_hpi_anti_stub`, `_hpi_attivita_sport_da_grezzo` |
| Seed join | `core/soap_s_agent.py` ? `_seed_descrizione_from_inventory` |
| Glue lead+seed | `core/soap_browser_path.py` ? `_browser_rebuild_ds_from_inventory` |
| Orchestratore anti-shrink | `apply_browser_s_anti_shrink` |
| Twin path | `core/s_completezza_motor.py` ? `build_prosa_s_da_inventario` |

## Fix Phase 1 (#34) — ASR lead

**Non glueare lead telegrafico ASR** davanti all’inventario.

- Gate: `lead_s_e_telegraphic_asr_mash` in `core/soap_extract_quality.py`.
- Lead clinico pulito («Viene per…») resta ammesso.
- Test: `test_anti_shrink_rejects_telegraphic_asr_lead_on_153_like`.

## Fix Phase 2 (questo PR) — inventory seed mash

Dopo #34 Daniele vede ancora:

```text
Ha ripreso attività in palestra. con insorgenza/peggioramento al ginocchio…
Dolore cervicale notturno… dopo incidente. dolore notturno.
limitazione dei movimenti del capo. Dolore cervicale intenso al risveglio…
Percorso di cure già intrapreso: …
```

Root cause (deterministico):

1. `_arricchisci_linea_hpi_anti_stub` appendeva fatti già coperto con wording leggermente diverso (`dolore notturno` vs `Dolore cervicale notturno`; `movimenti` vs `movimento`) joinati con `;`.
2. Sport HPI: `Ha ripreso… palestra; con insorgenza…`.
3. `strip_dialogo_asr_da_s_text` spezzava su `;` e forzava `.` ? frasi telegrafiche.
4. Seed era join grezzo di linee inventario, non prosa canone.

Fix:

- Dedupe semantico `_hpi_fact_gia_coperto` + join HPI con `, ` (non `;`).
- Sport/lavoro clause join con `, `.
- Strip ASR: **non** split su `;`.
- Rebuild preferisce `build_prosa_s_da_inventario`; gate `inventory_seed_e_telegraphic_mash` ? refuse rebuild se ancora mash.
- Risveglio/mattino integrato nel bullet cervicale (no riga ridondante).
- **Non** reintrodurre #33 O/A; **non** mutare 588; #32 CF selective-remove resta.

Test: `test_anti_shrink_inventory_seed_not_telegraphic_mash_153_palestra` (+ assert anti-mash su 153-like).

## Operativo

- SOAP buona già in DB: **non rianalizzare**; restore forensic.
- Nuova run dopo Phase 2: anti-shrink emette prosa inventario (o rifiuta) senza atomi telegrafici glued.
