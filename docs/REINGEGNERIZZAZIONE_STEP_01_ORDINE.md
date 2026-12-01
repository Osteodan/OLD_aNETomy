# Reingegnerizzazione Step 01 - Mettere Ordine

Obiettivo di questo step: creare ordine nel repository senza rompere il runtime.

## Obiettivi immediati

- Definire una baseline tecnica condivisa.
- Identificare i file "canonici" e i file varianti/duplicati.
- Ridurre ambiguita su naming, struttura e priorita di migrazione.
- Preparare gli step successivi (stabilizzazione e refactor per moduli).

## Problemi osservati

- Entrypoint monolitico in `app.py` (UI, orchestrazione e logica applicativa nello stesso flusso).
- Presenza di varianti file con suffissi ambientali o macchina locale:
  - `-Laptop_Osteodan.py`
  - `-STUDIO.py`
  - varianti duplicate multiple (es. `-Laptop_Osteodan-2.py`)
- Struttura coerente a macro-cartelle (`core`, `models`, `services`, `ui`) ma confini non sempre netti.

## Regole operative (da ora)

1. Una sola versione canonica per modulo runtime:
   - `core/<nome>.py`
   - `models/<nome>.py`
   - `services/<nome>.py`
   - `ui/<nome>.py`
2. Le varianti macchina/ambiente non vanno usate a runtime.
3. Le varianti vengono:
   - prima inventariate e confrontate,
   - poi consolidate nel file canonico,
   - infine archiviate o eliminate in step dedicato.
4. Nessuna rimozione distruttiva in questa fase.

## Output di questo step

- Documento di policy: `docs/REINGEGNERIZZAZIONE_STEP_01_ORDINE.md` (questo file).
- Documento di tassonomia runtime Step 1: `docs/STEP1_TASSONOMIA_CANONICA.md`.
- Report storico: `docs/REPORT_VARIANTI_FILE.md` (generatore one-off ritirato; vedi `docs/SOAP_STRANGLER_PURGE.md`).

## Criteri di completamento step 01

- Report varianti aggiornato e leggibile.
- Regole di naming approvate.
- Lista moduli prioritari per consolidamento definita.

## Prossimo step suggerito (step 02)

- Consolidamento prioritario dei moduli UI:
  - `ui/pages.py`
  - `ui/dashboard.py`
  - `ui/pages_anagrafica.py`
- Poi consolidamento servizi core:
  - `services/gemini_service.py`
  - `core/privacy_anonymizer.py`
  - `core/pdf_generator_reportlab.py`

## Collegamento con la nuova estrazione Step 1

Per la pipeline clinica, l'ordine architetturale di riferimento non e piu implicito.
La sorgente canonica e definita in `docs/STEP1_TASSONOMIA_CANONICA.md`, che separa:

- runtime canonico Step 1-first;
- percorsi legacy;
- percorsi sperimentali;
- artefatti persistiti e loro ruolo.

Questa separazione serve a evitare che fallback storici o moduli duplicati vengano interpretati come parte della nuova pipeline di produzione.

## Stato avanzamento (update operativo)

- `ui/pages.py` consolidato come file canonico (varianti escluse dal flusso runtime).
- Duplicazioni ridotte su:
  - navigazione pagina e redirect,
  - gestione `session_state`,
  - post-processing analisi (success/error/redirect),
  - anonimizzazione testo colloquio,
  - aggiornamento note operatore.
- Corretto bug di stabilita su parametro `tipo_rilevazione_anatomica` in aggiornamento colloquio.
- Estratto nuovo modulo `ui/page_state.py` per separare:
  - costanti pagina,
  - helper di navigazione,
  - helper di stato UI.

### Prossimi step concreti (step 03)

1. Applicare lo stesso pattern di separazione su `ui/dashboard.py`.
2. Introdurre un layer `application` per flussi colloquio/analisi (fuori da Streamlit pages).
3. Ridurre accesso diretto DB dalla UI tramite metodi orchestrati.
