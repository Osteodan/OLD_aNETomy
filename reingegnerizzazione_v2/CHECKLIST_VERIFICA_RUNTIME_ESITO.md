# Esito Checklist Verifica Runtime

Data: 2026-03-26

## Verifiche Automatiche

- [x] `py -3 -m compileall reingegnerizzazione_v2 ui/pages.py ui/dashboard.py`
- [x] Lint senza nuovi errori su perimetro V2 + `ui/pages.py` + `ui/dashboard.py`
- [x] Smoke import moduli UI (`ui.pages`, `ui.dashboard`)
- [x] Startup Streamlit (`app.py`) avviato con successo in headless (porta test 8510)

## Verifiche Manuali UI (da completare in sessione applicativa)

- [ ] Flusso Nuovo Colloquio: salva senza analisi
- [ ] Flusso Nuovo Colloquio: salva con analisi
- [ ] Dashboard SOAP: apri colloquio da timeline
- [ ] Dashboard SOAP: vedi analisi da timeline
- [ ] Dashboard SOAP: tutte le analisi -> torna timeline
- [ ] Gestione Paziente: guard referente su pulizia/eliminazione
- [ ] Redirect validazione SOAP/ICD mostrato e consumato correttamente

## Stato

- Automatico: PASS
- Manuale UI: IN ATTESA
