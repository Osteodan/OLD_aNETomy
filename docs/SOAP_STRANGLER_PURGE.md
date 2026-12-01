# SOAP Strangler — purge pre-nucleo + freeze legacy

Inventario di ciò che è stato **eliminato** prima del nuovo strato clinico
(fatti clinici → compilatore SOAP → gate fail-closed) e di ciò che resta
sul path di produzione da **ritirare al cutover**.

> **Stato (2026-10-07):** path produzione = **legacy** (default).
> Shadow **ricollegato** in modo sicuro: hook in `applica_motori_soap_corpus`
> solo se `ANETOMY_SOAP_STRANGLER_SHADOW=1`; cutover resta hard-off
> (`_CUTOVER_HARD_OFF=True` + richiede env `CUTOVER=1` se hard-off abbassato).
> Doc operativa: `docs/SOAP_STRANGLER.md`.

## Freeze operativo (da ora)

| Azione | Regola |
|--------|--------|
| Lavoro qualità SOAP | **Solo** `core/soap_strangler/` + gold |
| `soap_extract_quality` / polish O additivo | **FREEZE** — niente nuove pezze regex per qualità |
| Eccezione freeze | Solo bug bloccante crash (non “S incompleta”) |
| Cutover | Hard-off; nessun deploy cutover senza gold firmati |

Decisione architetturale:

| Azione | Target |
|--------|--------|
| TENERE | `s_clinical_inventory`, `anamnesi_remota`, master anatomico, OMS/ICF, ASR, UI, PDF, DB, privacy |
| SMETTERE (strategia) | lock V1, salvage/best-of, DS da note libere come SSOT, scrub additivo caso-per-caso, gate cieco come verità |
| FREEZE (non spezzare ora) | `soap_extract_quality`, `soap_output_polish`, dashboard, `gemini_service` (ancora runtime) |
| NUOVO (shadow) | `core/soap_strangler/*`, `testdata/soap_gold/`, gate fail-closed, flag `ANETOMY_SOAP_STRANGLER_*` |

---

## Eliminato in questa purge (sicuro)

### Artefatti root / cartelle tmp

- Tutti i file root `_tmp_*` (~166) e `_audit_*` (9)
- Cartelle `_audit_tmp/`, `_audit_s_tmp/`, `_rollback_backup_20260829/`
- Clutter root correlato: `_cmp*`, `_scan*`, `_t*.txt`, `_u*.txt`, `_w.py`,
  `tmp_274.json`, `pytest_out.txt`, `_gate_uvicorn_restart.log`, `_assist_key.txt`
- Dump audit in `data/_audit_*`

### Tool / script one-off (zero import runtime prodotto)

- `tools/audit_*.py`, `scripts/audit_*.py`
- `tools/benchmark_step1_*.py`, `tools/benchmark_step1_results/`
- `tools/step1_batch_scenarios_audit.py`
- `tools/eval_*.py`, `tools/simulate_*.py`, `tools/soap_stability_5x_colloquio.py`
- `tools/step1_attuale_backup/`
- `tools/_tmp_*`, `scripts/_tmp_*`, `tools/_audit_check_db.py`, `scripts/_audit_check_db.py`

### Doc one-off

- `docs/VALIDAZIONE_PE97CE6_RISULTATI.md` (esito sedute ad hoc)

### Codice runtime (solo dump disco)

- `dump_browser_map_loss_diagnostics` in `core/soap_browser_path.py`:
  resta la summary per i log; **niente** scrittura sotto `_audit_s_tmp`.

---

## Tenuto (e perché)

| Pezzo | Perché |
|-------|--------|
| `core/s_clinical_inventory.py` + scrub/polish SOAP | Path produzione; inventario S riusato da strangler (detector) |
| `services/gemini_service.py`, dashboard, PDF, DB | App ancora su path vecchio |
| `core/soap_extract_quality.py`, `soap_output_polish.py`, `soap_corpus_gate.py` | Ancora agganciati; **freeze** qualità — rimozione a blocco al cutover |
| Salvage / best-of (`soap_browser_path`, warning pipeline) | Strategia da spegnere al cutover, non ora |
| `core/gemini_audit_helper.py` | Audit **API** Gemini (privacy/consumo), non audit SOAP one-off |
| `reingegnerizzazione_v2/` | Importato da UI/services/application; non è garbage |
| `backups/*.encrypted`, `features/backup_manager.py` | Backup prodotto |
| Regole canone S (checklist completezza, `.cursor/rules`) | Spec manutenibile; target = strangler |
| `docs/SOAP_CORPUS_GATE.md`, test corpus gate | Spec/rete sicurezza attuale; da riallineare al gate fail-closed nuovo |
| Test su pezze ancora nel codice | Codice sotto test ancora presente |

---

## Da ritirare al cutover (non rimosso)

1. **Salvage / best-of browser** — `browser_salvage_s_from_candidates`,
   `_soap_salvage_da_transcript`, warning `bestof_truncated*` /
   `soap_truncated_salvaged`.
2. **Scrub additivo caso-per-caso** — espansioni in `soap_extract_quality` /
   polish che compensano inventario incompleto invece di fatti clinici
   (**già in freeze: non aggiungerne di nuove**).
3. **DS da note libere come SSOT** — sync note→DS obbligatorio e marker
   `O_NOTE_DS_GAP` come verità (vedi `docs/SOAP_CORPUS_GATE.md`).
4. **Gate cieco come verità** — `soap_corpus_gate` resta rete di sicurezza
   finché il compilatore SOAP nuovo non è fail-closed; poi riallineare
   marker al contratto fatti→SOAP.
5. **Lock V1 / path paralleli sperimentali** — isolare dietro flag default-off
   se ancora presenti; non cancellare finché i call-site dipendono da essi.
6. **Doc storiche di pezza** — `docs/SOAP_CORREZIONI_SISTEMA_EVOLUTIVA.md`,
   `docs/STEP1_CLEANUP_BACKLOG.md`, `docs/STEP1_CALLSITE_AUDIT.md`:
   utili come audit call-site; non insegnano più il balletto come soluzione
   target (target = strangler).

---

## Smoke post-purge

```bash
python -c "from core import soap_browser_path, s_clinical_inventory; from core import soap_corpus_gate; print('ok')"
pytest tests/test_soap_browser_path.py::test_browser_map_loss_diagnostics_writes_keys -q
```

## Smoke strangler

```bash
python -c "from core.soap_strangler import run_strangler_pipeline, shadow_enabled; print('shadow', shadow_enabled()); print(run_strangler_pipeline('Dolore cervicale notturno da un anno. Fastidio masticazione.')['accepted'])"
pytest tests/test_soap_strangler_unit.py tests/test_soap_strangler_gold.py -q
# opzionale seed DB (diversi colloqui, tutti draft):
python tools/seed_soap_gold_from_db.py
```

Attivare shadow in runtime:

```powershell
$env:ANETOMY_SOAP_STRANGLER_SHADOW = "1"
```

Report in `data/soap_strangler_shadow/` (o `ANETOMY_SOAP_STRANGLER_SHADOW_DIR`).
Cutover: abbassare `_CUTOVER_HARD_OFF` **e** `ANETOMY_SOAP_STRANGLER_CUTOVER=1`
solo dopo gold clinico firmato.
