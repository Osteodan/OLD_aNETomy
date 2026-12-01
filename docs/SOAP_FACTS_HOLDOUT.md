# SOAP Facts — checklist holdout / gold

Validazione **corpus-general** prima di alzare `ANETOMY_SOAP_FACTS_CUTOVER=1`.
Mai pezze `if colloquio_id == …` / stringhe paziente.

## Fixture minime

| Path | Ruolo |
|------|--------|
| `testdata/soap_facts/synth_cervicale_multi_trauma.txt` | Pattern A: cervicale + path cure + APR trauma + O tipizzato |
| `testdata/soap_facts/synth_lombare_ginocchio_brux.txt` | Pattern B: multi-dominio + brux + note routing O/A/P |
| `testdata/soap_facts/*_facts_gold.json` | Holdout reale — **solo** schema / `verifica[]` attese |
| `testdata/soap_facts/*_verifica_expected.json` | Reason substring minime (holdout) |

Rigenera pilot (non pezza): `python tools/build_soap_facts_pilot_gold.py`

## Checklist pre-cutover

1. **S prosa canone** — `descrizione_sintomi` apre con motivo attuale; onset/concomitanti in prosa; **no** dump `- Distretto:`; tutti i domini sintomatici attestati.
2. **O pulita** — niente leak S (`riferisce`, anamnesi), niente `(lato?)`, niente mash multi-distretto in una riga; un finding tipizzato per riga.
3. **Note routing** — sintomi/QoL → S additiva; test/ROM → O; ipotesi → A; piano → P; hard conflict → `verifica[]` (no silent-drop).
4. **`verifica[]`** — ambiguità ASR/farmaci/livelli presenti; UI Smart seduta mostra «Da confermare».
5. **Cutover OFF** — path produzione = `browser_grezzo` + enrich additivo (regressione `test_facts_cutover_off_*`).
6. **Cutover ON (fixture)** — compiler body sostituisce S/O/A/P; Gemini SOAP saltato (ICD opzionale/vuoto).
7. **≥2 pattern clinici diversi** passano `pytest tests/test_soap_facts_pipeline.py -q`.
8. **Holdout reale** (`153`, `212`, …) — solo assert schema/`verifica` reasons; se fallisce, correggere regola generale, non il grezzo paziente.

## Comandi

```powershell
pytest tests/test_soap_facts_pipeline.py tests/test_soap_strangler_unit.py -q
```

## Abilitare cutover (produzione locale)

```powershell
$env:ANETOMY_SOAP_FACTS_CUTOVER = "1"
# Shadow resta attivo automaticamente con cutover.
# Opt-out shadow solo se cutover OFF: $env:ANETOMY_SOAP_FACTS_SHADOW = "0"
```

Default: **cutover OFF**. Non deployare VPS da questa checklist.
