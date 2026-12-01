# Next Steps Reingegnerizzazione V2

## Priorita Alta

- Completare sostituzione chiavi/messaggi hardcoded residue in `ui/dashboard.py` fuori dal perimetro gia migrato (sezioni metriche/referti/import).
- Introdurre smoke test automatizzati minimi per i flussi critici:
  - `Nuovo Colloquio` (salva + analizza),
  - `Dashboard SOAP` (apri colloquio/vedi analisi/ritorni),
  - `Gestione Paziente` (modifica/pulizia/eliminazione con guard ruoli).
- Stabilizzare esecuzione `pytest` in ambiente Windows (errore capture stdout/stderr) con configurazione test dedicata.

## Priorita Media

- Estrarre in V2 i blocchi dashboard ancora molto lunghi in helper tematici:
  - timeline clinica,
  - lista analisi completa,
  - modali gestione paziente.
- Definire contratti applicativi (input/output) per i servizi V2 in `application/` con type hints piu rigidi.
- Aggiungere test unitari per i moduli V2 gia estratti:
  - `analysis_orchestrator`,
  - `analysis_prechecks`,
  - `recent_colloquio_guard`,
  - `dashboard_navigation`.

## Priorita Bassa

- Uniformare naming e stile dei messaggi UI legacy non ancora centralizzati.
- Ridurre ulteriormente duplicazioni CSS inline della dashboard.
- Preparare roadmap migrazione completa da `ui/` legacy a `reingegnerizzazione_v2/ui/`.

## Criterio di Uscita Fase

La fase si considera chiusa quando:

1. I flussi critici sono coperti da smoke test automatici e passano in locale.
2. `ui/pages.py` e `ui/dashboard.py` non contengono logiche business duplicate gia presenti nei moduli V2.
3. I moduli V2 hanno test base e documentazione minima.

**Stato:** la reingegnerizzazione **non e ancora considerata chiusa** finche i tre punti sopra non sono soddisfatti (vedi priorita in cima a questo file).

## Prestazioni navigazione

Linee guida sintetiche in `docs/PERFORMANCE_NAVIGAZIONE_STREAMLIT.md` (caching, rerun, fragment, limiti del modello Streamlit).
