# Guida: Backup

Questa sezione riguarda la **gestione dei backup** del sistema aNETomy Clinic AI.

## Funzionalità

- **Backup manuale**: avvia un backup del database (e eventuali dati allegati) su richiesta.
- **Backup automatici**: se configurati, i backup periodici vengono eseguiti in base alla pianificazione impostata dall’amministratore.
- **Ripristino**: in caso di necessità, è possibile ripristinare da un backup precedentemente creato (solitamente da amministratore o da procedura documentata).

## Dove vengono salvati i backup

I backup possono essere salvati in una cartella locale del server o su storage esterno, in base alla configurazione. Controlla la documentazione di installazione o chiedi all’amministratore di sistema.

## Crittografia e sicurezza

Se il sistema usa backup cifrati, conserva in modo sicuro la chiave di crittografia e le credenziali necessarie per il ripristino. Non condividere queste informazioni in canali non sicuri.

## Consigli

- Eseguire backup regolari prima di aggiornamenti importanti.
- Verificare periodicamente che i backup siano leggibili (test di ripristino).
- Conservare almeno una copia dei backup in un luogo diverso dal server di produzione.
