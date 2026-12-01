# Rollback selettivo — priorità clinico-funzionali (auto)

**Decisione (Daniele, 2026-10-18 post review print 588):** togliere generazione/UI/PDF automatici delle priorità CF, obiettivi e dump evidenze lunghi. **Non** rollback pieno: restano i gate di sicurezza prescrittiva (#25–#29, #27). Rehab Evidence = modulo futuro separato — **non** implementare ora.

## Inventario keep vs remove

### KEEP (safety / essential P)

| Area | File (principali) | Perché |
|---|---|---|
| Fase A stop autocura?prescritte | `core/plan_da_grezzo.py`, `core/plan_terapie_buckets.py`, `core/prescrizione_fisioterapica.py`, `tests/test_plan_no_autocura_promote.py` | #27 |
| Prescrizione no codes / keep chapters | `core/pdf_prescrizione*.py`, layout keep | #25/#26 |
| Indicazioni documentate vs AI | `compone_indicazioni_per_terapista`, `lista_indicazioni_documentate`, `propone_prescrizione` (no scrape interventi) | #28 |
| PDF collega omit unvalidated AI + anti-tautologia | default `include_proposte_ai=False`, `filtra_proposte_anti_tautologia` | #29 |
| confirm?prescribe helpers | `assert_confirm_non_prescribe`, snapshot campi prescrittivi | invariante |
| Schema JSON `priorita_clinico_funzionali` | `lista_priorita_cf` / `normalizza_voce_*` | recovery storico; **no wipe** |

### REMOVE / DISABLE (auto CF generator + display)

| Area | File | Azione |
|---|---|---|
| Hook finalize | `soap_narrativa_finale` ? `applica_priorita_generate` | no-op se flag off |
| Generator / Rigenera | `core/priorita_clinico_funzionali.py` (`genera_*`, `rigenera_*`) | flag generate OFF |
| UI tile P / Prescrizione | `ui/dashboard.py` `_render_priorita_cf_block`, card PCF, Rigenera, «Stampa revisione» | hide se display off |
| Review print dump | `compone_indicazioni_per_terapista(..., include_priorita_ai)` | force off se display off |
| SOAP PDF field | `application/smart/soap_pdf.py` campo `priorita_clinico_funzionali` | skip render se display off |

### Shared / leave inert

- Modulo `core/priorita_clinico_funzionali.py` resta (schema + confirm?prescribe + generator dietro flag).
- Env override: `ANETOMY_PRIORITA_CF_GENERATE=1` / `ANETOMY_PRIORITA_CF_DISPLAY=1`.
- Storico: JSON in DB **invariato**; `lista_priorita_cf` legge ancora; UI/PDF non mostrano.

## Flags (default OFF)

```text
PRIORITA_CF_AUTO_GENERATE = False   # niente auto in finalize / Rigenera
PRIORITA_CF_AUTO_DISPLAY  = False   # niente UI/PDF/revisione dump
```

## P sintetico target

Solo indicazioni **documentate/validate** dal terapista. Niente tecniche AI, niente liste priorità/obiettivi/evidenze auto.

## Fuori scope

- Mutare S/O/A
- Cancellare validazioni o `priorita_clinico_funzionali` da JSON storici
- Implementare Rehab Evidence module
