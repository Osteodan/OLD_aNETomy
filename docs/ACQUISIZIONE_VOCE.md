# Acquisizione voce — contratto (fondazione)

Un solo box testo principale. La UI «Modo acquisizione» (radio Colloquio / Solo terapista) è stata rimossa: default `colloquio` (hidden/server); `solo_terapista` resta impostabile via API/programmazione (inferenza mic-only possibile in seguito).

## Modi (`acquisizione_modo`)

| Valore | Significato |
|--------|-------------|
| `colloquio` | Dialogo paziente / terapista (default) |
| `solo_terapista` | Referto dettato solo dal terapista (niente audio paziente) |

Persistito su `colloqui.acquisizione_modo`. Meta span opzionale: `acquisizione_segmenti_json`.

## Box unico + note cliniche

- Un textarea principale («Testo seduta»): dialogo paziente (+ eventuali segmenti clinico inline).
- Blocco **Note / reinterpretazione clinico** (opzionale, sotto il box): secondo canale clinico (sintomi/QoL, osservazioni, ipotesi, piano).
- Nessun select mid-session «Modo acquisizione» / tipo nota a metà sessione.

### Due vie equivalenti per testo clinico

Entrambe alimentano fatti `source=clinico` destinati a **S / O / A / P** (pipeline facts / shadow):

| Contenuto nota | Dest |
|----------------|------|
| Sintomi / QoL aggiunti dal terapista | **S** (additivo; mai replace di S ricca) |
| Osservazioni / test / findings | **O** |
| Ipotesi / correlazioni | **A** |
| Piano / consigli / farmaci | **P** |

Il dialogo unmarked resta il canale primario per la S; le note confermano (dedupe) o aggiungono/correggono. Conflitto duro → `verifica[]`, niente silent-drop.

| Via | Dove | Persistenza | Estrazione |
|-----|------|-------------|------------|
| **A — Note** | Campo «Note / reinterpretazione clinico» | `note_operatore` (alias logico `note_cliniche`) separato dal grezzo | `extract_factset(..., note_cliniche=…)` |
| **B — Inline** | Stesso box del colloquio, con marcatori | Dentro `testo_colloquio` / grezzo | Segmenti parsati da `core.acquisizione_sessione` |

Puoi usare **una sola** delle due, o entrambe (note + segmenti): i corpi clinico vengono uniti in estrazione.

## Microfono e segmenti clinico

Quando il microfono è **acceso** (cattura attiva), il testo appendato è marcato:

```text
⟦mic:clinico_o⟧…testo dettato…⟦/mic⟧
```

In alternativa (o in aggiunta), reinterpretazione tipizzata a mano / da cue:

```text
⟦clinico⟧…resoconto terapista (comportamento motorio, correlazione, consiglio…)…⟦/clinico⟧
```

Entrambi gli span → fatti clinico (narrative S/O/A/P + detector exam sul body):
`core.soap_strangler.extract_clinico_narrative` + exam markers.

Il dialogo **fuori** dai marcatori → inventario S (voce paziente). I segmenti clinico
restano esclusi dal path S grezzo (`patient_dialogue_text`); i sintomi/QoL nelle note
entrano in S solo via enrich additivo facts (non replace).

Cutover produzione SOAP → facts compiler: **opt-in** `ANETOMY_SOAP_FACTS_CUTOVER=1`
(default OFF). Vedi `docs/SOAP_FACTS_PIPELINE.md` e `docs/SOAP_FACTS_HOLDOUT.md`.

## Programma end-to-end (Copia)

1. **Salva** seduta Smart: box colloquio + (opz.) note reinterpretazione; i marcatori
   `⟦mic:…⟧` / `⟦clinico⟧` restano nel grezzo.
2. **Analisi**: `note_operatore` → blocco `NOTE AGGIUNTIVE` / etichetta CLINICO nel
   payload Gemini; i fatti shadow usano `note_cliniche` (campo o split dal footer).
3. **Shadow facts** (default ON): report in `data/soap_facts_shadow/`; enrich additivo
   S/O/A/P da note (sintomi/QoL→S+ in prosa, osservazioni→O, ipotesi→A, piano→P).
   S ricca non viene sostituita da S scheletrica (salvo cutover ON).
4. **Cutover** (`ANETOMY_SOAP_FACTS_CUTOVER=1`): SOAP body = compiler; Gemini SOAP saltato.
5. **UI**: box «Da confermare» su Seduta Smart per `verifica[]`.

Dettaglio pipeline: `docs/SOAP_FACTS_PIPELINE.md`.

## Comandi vocali (IT)

| Comando | Azione |
|---------|--------|
| `registra` / `riprendi` | Avvia / riprende la cattura mic |
| `pausa` / `stop` / `ferma` | Mette in pausa la cattura (chiude il segmento) |

Dopo «Avvia sessione» / «Sessione»:
- listener Web Speech idle ascolta «registra» (se legacy attivo);
- pulsanti Registra / Pausa restano come fallback (layout compatto).

### Gap noti

- Wake-word robusto / canale comandi dedicato su dettatura **cloud GCP**: TODO (oggi i comandi su GCP si riconoscono sul testo STT a chunk + listener Web Speech idle «registra»/«pausa» in standby, senza doppio `SpeechRecognition` in cattura).
- **Clinica Streamlit (out of scope UI):** stessa colonna DB (`note_operatore` / grezzo); la UI Streamlit **non** monta `dictation_toolbar.js` né i pulsanti Sessione/Registra/Pausa Smart. Per dettatura affidabile usa Smart (colloquio + profilo note). Allineare Clinica = lavoro UI separato.

Toolbar SSOT browser: `api/smart_ui/static/js/dictation_toolbar.js` (profilo note); colloquio riusa la stessa logica comandi + mic markers inline.

Modulo SSOT: `core/acquisizione_sessione.py`.
