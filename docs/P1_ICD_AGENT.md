# Gate P1 multi-dominio + micro-agente ICD

## Gate deterministico (sempre)

`integra_motivi_p1_da_subjective` (path Codici → PDF / sync S→Codici):

- ogni dominio sintomatico in `descrizione_sintomi` → ≥1 voce P1 Attuale
- campi: condizione + distretto + lato (se attestato); **ICD null ok**
- inventario: stesso corpus-general di S (`inventario_domini_sintomatici`)

Helper: `gap_domini_p1_da_subjective`, `regioni_sintomatiche_da_subjective`.

## Micro-agente (opzionale)

`core/codici_p1_icd_agente.py` — solo voci P1/P2 senza ICD o ambigue.

| Variabile | Effetto |
|---|---|
| unset / `0` / `off` | **Default OFF** |
| `ANETOMY_P1_ICD_AGENT=1` | ON (serve API key a runtime) |
| `ANETOMY_P1_ICD_AGENT=auto` | ON solo se `GEMINI_API_KEY` / `ANETOMY_GEMINI_API_KEY` |

Non riscrive S/O. Veto hard: sede mismatch + lemma. Fail/timeout → defer (lascia ICD vuoto).

Distinto da `ANETOMY_OMS_SELECTION_AGENT` (selezione tra top-N WHO già ricercati).

## Ritest su colloqui nuovi

1. (Opzionale) `set ANETOMY_P1_ICD_AGENT=1` e riavvia app.
2. Apri colloquio nuovo con S multi-dominio già completa.
3. Codici & VAS → sync / ricalcola da S (o salva analisi).
4. Controlla: un P1 Attuale per ogni distretto in `descrizione_sintomi`; lato se detto; ICD può restare vuoto senza agente.
5. Con agente ON: voci gap mostrano `p1_icd_agent` in meta; codice solo se veto ok.

```bash
python -m pytest tests/test_p1_domain_gate_icd_agente.py tests/test_codici_coerenza_clinica.py -q
```
