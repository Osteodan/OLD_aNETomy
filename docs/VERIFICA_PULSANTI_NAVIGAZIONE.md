# Verifica pulsanti e reindirizzamenti – App Clinica e Anagrafica

Report del controllo sui pulsanti principali e sulle azioni di navigazione (aggiornato a seguito della richiesta di verifica globale).

---

## Correzioni applicate

### 1. **"Tutte le Analisi" (vista SOAP) – già sistemato in precedenza**
- **Problema:** Cliccando "Tutte le Analisi" dalla vista analisi di un colloquio (aperto da timeline) si restava sulla stessa analisi singola.
- **Causa:** Restava impostato `colloquio_da_visualizzare_soap`, quindi il flusso mostrava ancora l’analisi del colloquio e non la lista.
- **Soluzione:** Al click su "Tutte le Analisi" viene rimosso `colloquio_da_visualizzare_soap` e si mostra la lista completa.

### 2. **"Vai a Timeline clinica" (barra SOAP)**
- Al click viene rimosso `colloquio_da_visualizzare_soap` e vengono impostati blocco/sottopagina su `generali` / `timeline`, così si torna alla Timeline.

### 3. **"Torna alla Timeline" (dalla lista analisi)**
- Se la lista è stata aperta dalla Timeline (`lista_analisi_from_timeline`), il pulsante "Torna alla Timeline" ora imposta correttamente `dashboard_subpage_generali_{paziente_id} = "timeline"` (e blocco `generali`) così si ritorna alla vista Timeline e non all’ultima analisi.

### 4. **"Torna all'elenco" (Anagrafica – dettaglio paziente)**
- **Problema:** Dopo "Torna all'elenco" si poteva finire sulla Home invece che sull’elenco pazienti.
- **Soluzione:** In `_torna_elenco_anagrafica()` viene impostato `pagina_anagrafica = "👥 Elenco pazienti"` prima del `st.rerun()`, così si torna sempre all’elenco. Corretto anche l’uso di `del st.session_state["dettaglio_codice_paziente"]`.

### 5. **"Apri App Anagrafica" (Dashboard Clinica – popover Anagrafica)**
- **Problema:** Il link portava all’Anagrafica senza codice paziente (solo base URL).
- **Soluzione:** L’URL è ora `{base_anagrafica}?codice={paziente_id}` così si apre direttamente la scheda del paziente corrente in Anagrafica.

---

## Pulsanti verificati (comportamento atteso)

### Sidebar / componenti (Clinica)
| Pulsante | Azione |
|----------|--------|
| Home | `pagina_corrente = "🏠 Home"` → Home |
| Nuovo Colloquio | `pagina_corrente = "🎙️ Nuovo Colloquio"` → Nuovo colloquio |
| Dashboard Paziente | Imposta Dashboard e resetta blocco/sottopagina, `colloquio_da_visualizzare_soap`, `mostra_lista_analisi`, `analisi_selezionata`, `lista_analisi_from_timeline` → vista principale tre aree |
| ◀ Torna a {blocco} | Azzera la sottopagina del blocco corrente → mattonelle (timeline, SOAP, ecc.) |
| **← {destinazione}** (SOAP con drill-down e stack) | Unico pulsante primario in sidebar: testo dinamico con la destinazione (troncata se lunga); `pop_from_soap_drilldown` + snapshot in `core/dashboard_nav_return.py`. Nessun pulsante duplicato nel corpo SOAP. |
| ◀ Torna alle sezioni | Azzera blocco e sottopagine → mattonelle Dati generali / strumentali / clinici |
| Link rapidi 👤 🔬 📊 | Imposta blocco (generali/strumentali/clinici) e azzera sottopagine → sezione scelta |
| Voci menu (I Miei Pazienti, Cerca, ecc.) | `pagina_corrente` → pagina corrispondente |
| Gestione Contratti / Il Mio Profilo / Backup / Gestione Apprendimenti | → rispettive pagine |
| Logout | Logout e rerun |

### Dashboard paziente (Clinica)
| Pulsante | Azione |
|----------|--------|
| Torna alla Ricerca | `pagina_corrente = "🔍 Cerca Paziente"` → Cerca paziente (paziente non deselezionato) |
| Nuovo Colloquio | → Pagina Nuovo Colloquio |
| Report Iter / Report Dettagliato | Generano PDF e mostrano download |
| Modifica Anagrafica / Modifica Informazioni | `modifica_paziente = True` → modifica |
| Apri App Anagrafica | Link a Anagrafica con `?codice={paziente_id}` |
| Pulisci Dati / Elimina Paziente | Flag per flussi di conferma (solo referente) |

### Vista SOAP (Dashboard)
| Pulsante | Azione |
|----------|--------|
| ← Indietro (sidebar) | Se si è entrati in SOAP da timeline/lista/report codici dinamici, ripristina quel contesto (vedi tabella sidebar). |
| Tutte le Analisi | `mostra_lista_analisi = True`, rimuove `colloquio_da_visualizzare_soap` → lista analisi |
| Vai a Timeline clinica | Blocco/sottopagina → generali/timeline, rimuove `colloquio_da_visualizzare_soap` → Timeline |
| Torna all'Analisi Corrente | (quando si è in lista) → torna a vista analisi/ultima analisi |
| Torna alla Timeline | (dalla lista se arrivati da timeline) → Timeline (con subpage impostata) |
| Dalla lista: Vedi / Elimina | Visualizza analisi o elimina (con conferma se ultima) |

### Timeline (Dashboard)
| Pulsante | Azione |
|----------|--------|
| Tutte le analisi | `mostra_lista_analisi = True`, `lista_analisi_from_timeline = True` → lista analisi |
| Apri colloquio (su card) | `colloquio_da_visualizzare_soap = id`, blocco/sottopagina → generali/soap → vista SOAP di quel colloquio |

### Anagrafica
| Pulsante | Azione |
|----------|--------|
| Apri scheda (in elenco) | `dettaglio_codice_paziente = codice` → dettaglio paziente |
| Dashboard Clinica / Nuovo colloquio | Link a Clinica con `?paziente=...` e opzionale `&vista=nuovo_colloquio` (solo se `app_access` clinica/entrambe) |
| Torna all'elenco (in dettaglio) | `_torna_elenco_anagrafica()` → imposta `pagina_anagrafica = "👥 Elenco pazienti"` e rimuove dettaglio → Elenco |

### App principale (app.py)
| Pulsante | Azione |
|----------|--------|
| Vai ai Miei Pazienti (in caso errore) | `pagina_corrente = "👥 I Miei Pazienti"` |
| Cerca Paziente (dashboard senza paziente / da dialogo) | `pagina_corrente = "🔍 Cerca Paziente"` |
| Vai all'App Anagrafica (link) | URL Anagrafica (in sezione Anagrafica e Bacheca con `?codice={paziente_id}`) |

---

## File modificati in questa verifica

- `ui/dashboard.py`: link "Apri App Anagrafica" con `?codice=`, "Torna alla Timeline" dalla lista con subpage corretta (oltre a fix precedenti su "Tutte le Analisi" e "Vai a Timeline"). Navigazione «indietro» da SOAP drill-down: `push_return` / `stack_key` da `core/dashboard_nav_return.py`; niente pulsante primario duplicato nel contenuto SOAP.
- `ui/components.py`: sidebar **← {label stack}** (primary) quando c’è stack di ritorno da SOAP drill-down.
- `core/dashboard_nav_return.py`: stack LIFO per paziente (snapshot blocco/sottopagine).
- `ui/pages_anagrafica.py`: `_torna_elenco_anagrafica()` imposta `pagina_anagrafica = "👥 Elenco pazienti"` e usa `del st.session_state["dettaglio_codice_paziente"]`.

---

## Note

- I **link_button** (es. Anagrafica, Clinica, WhatsApp, email) non modificano lo stato dell’app: aprono URL esterni o altra porta; il comportamento dipende dalla destinazione.
- I pulsanti che impostano solo flag (es. `modifica_paziente`, `mostra_eliminazione_completa`) sono stati considerati corretti se il flusso successivo (stesso run o rerun) gestisce il flag e mostra la UI corretta.
- Per pulsanti dentro form, popover o expander la logica è stata verificata nei punti critici di navigazione (Torna, Tutte le Analisi, Timeline, Elenco).
