---
cursor:
  subagentId: "bc-8e406cb1-59e5-5b97-ba37-ebe329823e3f"
---

# Phase B outcome - Priorita clinico-funzionali (generator + Rigenera)

**Done.** Evidence-gated generator + Rigenera; S/O/A never mutated; confirm != prescribe.

## PR / HEAD

- Draft PR: [#31](https://github.com/Osteodan/AI_Clinic/pull/31)
- Branch: `cursor/priorita-cf-phase-b-3e72` @ `52d61a9` (from Phase A `417cc9a` / #30)
- Choice: **new PR #31** for Phase B (includes Phase A tip); #30 stays Phase A cutover record.
- Not FF-merged into `local-restore-plus-ux` (draft for Daniele review, same pattern as #30).

## Shipped

| Item | Where |
|---|---|
| Generator | `core/priorita_clinico_funzionali.py` |
| Hook fine analisi | `finalizza_narrazione_soap` after `_finalizza_plan` |
| Rigenera (preserve confermate/modificate) | module + tile P button enabled |
| Evidenze required to emit | skip if no S/O; flags for ambiguous |
| KNT | empty unless real runs; relations = hypotheses only |
| Review PDF Evidenze | `media/Prescrizione_revisione_588_phase_b_evidenze.pdf` |

## Tests

22 priorita A+B + plan_no_autocura.

## Verify on 588 (Rigenera)

1. Pull `cursor/priorita-cf-phase-b-3e72` @ `52d61a9`.
2. Open analisi **588** / P-E4AB14 -> tile **P**.
3. Priorita CF + Evidenze (fonte); click **Rigenera priorita**.
4. Conferma one voce -> Rigenera again -> confirmed preserved; no terapie auto.
5. Colleague PDF: no AI. Review PDF: Evidenze; no Mobilizzazione from interventi.

## Phase C not done

Dedicated Revisione clinico-funzionale PDF template.
