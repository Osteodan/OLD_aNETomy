# Micro-agente selezione codice OMS

Prova controllata: dopo la ricerca WHO/MMS (query = lemma), se i candidati sono ambigui o il first-hit fallisce il lemma check, un micro-agente Gemini sceglie tra i top-N **oppure** deferisce N/D. I veto hard del motore restano sempre.

## Attivazione

| Variabile | Default (staging) | Effetto |
|---|---|---|
| `ANETOMY_OMS_SELECTION_AGENT=1` | ON | Agente attivo solo se necessario |
| `ANETOMY_OMS_SELECTION_AGENT=0` | — | Comportamento precedente (solo veto motore) |

Richiede anche associazione strict (`ANETOMY_OMS_ASSOCIAZIONE_STRICT=1`, già default ON).

API key: stessa di Gemini (`GEMINI_API_KEY` / profilo utente). Timeout/fail → **defer**, mai first-hit sporco.

## Quando scatta

1. Motore produce `condizione` (+ sede/lato) e ricerca candidati con query = lemma.
2. Valutazione lemma / appropriatezza clinica su ogni candidato.
3. **Short-circuit:** esattamente **1** candidato lemma-ok → proposta diretta, **nessuna** chiamata LLM.
4. **Agente** se:
   - **>1** candidato lemma-ok (ambiguità), oppure
   - **0** lemma-ok ma candidati presenti (first-hit / tutti falliscono il veto).
5. Post-scelta: `COND_CODICE_LEMMA_MISMATCH` e `NO_OVERWRITE_DIAG_CON_SINTOMO_VICINO` restano veto hard (anche se l’agente sbaglia → N/D).

## Audit sulla voce

Campi tipici dopo Ricerca auto / sync S→Codici:

- `oms_selection_agent` — `{invoked, esito, codice, confidenza, veto_hard?, …}`
- `oms_query` — query lemma usata
- `oms_esito` — `codice_proposto_da_confermare` | `nessuna_corrispondenza_adeguata` | …

## Verifica su colloquio 465 (S→Codici)

1. Imposta `ANETOMY_OMS_SELECTION_AGENT=1` (o lascia default) e **riavvia** Streamlit/app.
2. Apri il colloquio **465**, sezione SOAP con S completa (capsulite 1° dito + eventuali altri domini).
3. Vai in **Codici & VAS** → sync / generazione da S (o **Ricerca automatica** sulla griglia).
4. Controlla la riga piede/capsulite:
   - **condizione** resta capsulite (non Metatarsalgia);
   - **codice** non è `FB54.4`; tipicamente N/D o vuoto se nessun candidato capsulitis fedele;
   - in meta voce / debug: `oms_selection_agent.invoked` true se c’erano candidati ambigui/sbagliati; `oms_query` contiene `capsulit…`.
5. Per regressione automatica (senza rete):

```bash
python -m pytest tests/test_codici_oms_selezione_agente.py -q
```

## File toccati

- `core/codici_oms_selezione_agente.py` — agente + flag
- `core/codici_oms_associazione.py` — wiring in `seleziona_candidato_oms` + audit
- `core/codici_selezione_da_soap.py` — wiring leggero in `risolvi_codice_icd`
- `core/codici_griglia_ricerca_auto.py` — passa `api_key` / snippet
- `core/config.py` — `OMS_SELECTION_AGENT`
