# SOP — Aggiornamento versione informativa privacy e rinnovo consensi

**Riferimenti:** Art. 13(4) e 14 GDPR; `Config.VERSIONE_INFORMATIVA_PRIVACY` nel codice; tabella `consensi_pazienti` (campo `versione_informativa`); `ConsentManager.verifica_consenso_ai` in `core/privacy_anonymizer.py`.

**Scopo:** quando cambia il testo dell’informativa privacy (o le finalità comunicate agli interessati), garantire **trasparenza**, **tracciabilità** e **coerenza** tra documento consegnato, database e blocco analisi AI.

---

## 1. Trigger (quando attivare la procedura)

- Modifica sostanziale dell’informativa partecipanti (nuove finalità, nuovi destinatari, nuovi diritti, tempi di conservazione diversi, ecc.).
- Cambio di fornitore o modalità rilevante (es. nuovo sub-responsabile; attivazione, modifica o cessazione della **Dettatura facoltativa della nota clinica tramite Google Cloud Speech-to-Text UE**).
- Aggiornamento richiesto da parere legale / Garante / audit interno.

Modifiche **solo editoriali** (refusi, chiarimenti senza impatto giuridico) possono non richiedere nuovo consenso se il legale lo conferma; resta comunque utile **versionare** il PDF.

---

## 2. Ruoli

| Ruolo | Azione |
|-------|--------|
| **Responsabile scientifico / titolare** | Approva il nuovo testo e la data di efficacia |
| **Legale / DPO** | Valuta se serve nuovo consenso o solo informativa; redige o valida il testo |
| **Operatore amministrativo** | Aggiorna `VERSIONE_INFORMATIVA_PRIVACY` in codice/config dopo rilascio; coordina comunicazioni |
| **Ricercatori / operatori** | Riacquisiscono consensi dove richiesto; non avviano AI su Fase 2 senza consenso allineato alla versione corrente |

---

## 3. Passi operativi

1. **Assegnare un identificativo di versione** (es. `2.1`, `2026-04-18`) coerente con `Config.VERSIONE_INFORMATIVA_PRIVACY`.
2. **Pubblicare** il nuovo testo (PDF/HTML) e la **data di efficacia**.
3. **Comunicare** ai partecipanti attivi (email, carta, portale) con riepilogo delle modifiche materiali e allegato nuova informativa.
4. **Raccogliere** nuovo consenso ove necessario (firma o flusso portale); per l’app clinica, registrare riga in `consensi_pazienti` con la **nuova** `versione_informativa` e aggiornare il flag su `pazienti` se applicabile.
5. **Aggiornare il codice** (`core/config.py` o dove è definita `VERSIONE_INFORMATIVA_PRIVACY`) **solo dopo** che il canale di comunicazione è pronto, per evitare blocchi AI senza possibilità di rinnovo.
6. **Verificare** con un test (cfr. `docs/AUDIT_READINESS.md`): paziente Fase 2 con vecchia versione → analisi AI bloccata; dopo rinnovo → OK.
7. **Annotare** nel registro Art. 30 la modifica (data, versione, motivazione).

---

## 4. Evidenze per audit

- Copia archiviata dell’informativa **pre** e **post** modifica.
- Log o elenco delle comunicazioni inviate (data, destinatari se possibile senza violare minimizzazione).
- Export o query su `consensi_pazienti` per campionamento versioni attive.

---

**Versione SOP:** 1.0 — aprile 2026
