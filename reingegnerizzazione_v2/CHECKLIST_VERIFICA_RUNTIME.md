# Checklist Verifica Runtime (Manuale)

Usare questa checklist dopo ogni batch di refactor UI.

## Pre-check

- [ ] `py -3 -m compileall reingegnerizzazione_v2 ui/pages.py ui/dashboard.py`
- [ ] Lint senza nuovi errori sui file toccati.

## Flusso 1: Nuovo Colloquio

- [ ] Aprire `Nuovo Colloquio` con paziente valido.
- [ ] Salvare colloquio senza analisi.
- [ ] Salvare colloquio con analisi AI.
- [ ] Verificare redirect coerente verso dashboard/storico.
- [ ] Verificare gestione errori API key/servizio senza crash UI.

## Flusso 2: Dashboard SOAP

- [ ] Aprire analisi da timeline (colloquio).
- [ ] Aprire analisi da timeline (analisi diretta).
- [ ] Usare `Tutte le analisi`, poi `Torna alla Timeline`.
- [ ] Usare `Torna all'Analisi Corrente`.
- [ ] Verificare che i messaggi redirect validazione appaiano una sola volta.

## Flusso 3: Gestione Paziente

- [ ] Utente non referente: blocchi eliminazione corretti.
- [ ] Referente: dialogo pulizia dati accessibile.
- [ ] Referente: dialogo eliminazione completa accessibile.
- [ ] Modifica dati paziente salva correttamente.

## Flusso 4: Consistenza Stato Sessione

- [ ] Nessun loop di rerun.
- [ ] Nessuna chiave sessione orfana dopo navigazioni principali.
- [ ] Nessuna contaminazione tra pazienti (aprire due pazienti consecutivi).

## Esito

- [ ] PASS (tutti i check verdi)
- [ ] FAIL (annotare scenario e stacktrace)
