# Gate definitivo browser_grezzo (colloquio 153 / mush S)

Per Daniele: perché la rianalisi ripetuta produceva sempre mush, cosa cambia ora, e **quando** puoi rianalizzare.

## Perché si ripeteva sempre lo stesso mush

1. `gemini-2.5-flash-lite` su grezzo ~44k → `MAX_TOKENS`.
2. Il path trattava la S come «usabile» (`skip_s_usable`) **oppure** l’anti-shrink ricostruiva da inventario atomi telegrafici.
3. Pipeline B OFF → nessuna prosa ricca da grezzo.
4. `sintomi_prose_normalize` poteva «lavare» il mash e farlo sembrare OK.
5. Risultato tipico (analisi 593):  
   `Ha ripreso attività in palestra… dopo incidente. dolore notturno. limitazione…`

Stesso grezzo → stesso inventario → stesso mush a ogni Rianalizza.

## Cosa cambia (definitivo)

| Gate | Comportamento |
|---|---|
| Grezzo lungo + `MAX_TOKENS` | **Mai** `skip_s_usable` → 1 retry automatico con modello **non-lite** (`flash-lite` → `flash`) |
| S mash ASR/inventario | Rifiutata come successo; retry non-lite; se resta mush → **HARD FAIL** (no persist) |
| Anti-shrink inventory rebuild | Rifiuta dump atomi (`dopo incidente. dolore notturno.`); seed HPI narrativo (#36) |
| `sintomi_prose_normalize` | Non laundera mash in «successo leggibile» |
| Post-mark | Flag `_soap_browser_s_not_persistable` + abort persist |

Preserve #32 / #34. Nessuno scrubber O/A di #33.

## Stato DB colloquio 153 (questa macchina)

- Analisi live: **588** forensic ripristinata (dopo mush **593**).
- Backup 593 in `_backup_analisi_153/`; forensic in `_tmp_/analisi_588_forensic/` (recuperato da `git stash`).
- Grezzo intatto (len 43925). Pulito + step1 ripristinati dal dump forensic.
- SOAP sha live == forensic.

## Istruzioni per Daniele

1. **Restart** dell’app sul tip `local-restore-plus-ux` @ `3f2383b` (= [#32](https://github.com/Osteodan/AI_Clinic/pull/32)+[#34](https://github.com/Osteodan/AI_Clinic/pull/34)+[#35](https://github.com/Osteodan/AI_Clinic/pull/35)+[#36](https://github.com/Osteodan/AI_Clinic/pull/36)).
2. Colloquio **153** deve mostrare analisi **588** (S: «Il paziente lamenta…», con masticazione / lombare / ginocchio / mano / anca).
3. **Non rianalizzare** per uso clinico — la SOAP buona è già restaura. Una nuova rianalisi crea un nuovo id e rischia di cancellare 588.
4. Rianalizza **solo** se vuoi **testare** il hard gate (modello preferito `gemini-2.5-flash`, Pipeline B ON). Se il gate fallisce: SOAP mush **non** salvata.

## Branch / PR (già merged)

| PR | Fix |
|---|---|
| [#35](https://github.com/Osteodan/AI_Clinic/pull/35) | Path B: `skip_s_usable` + prose_normalize mash |
| [#36](https://github.com/Osteodan/AI_Clinic/pull/36) | Path A: inventory-seed telegraphic mash |
