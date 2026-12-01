# Manifest Migrazione

## Obiettivo

Consolidare in `reingegnerizzazione_v2/` tutte le modifiche di riordino e reingegnerizzazione.

## Modifiche gia realizzate (sorgente attuale)

- `ui/pages.py`
- `ui/dashboard.py`
- `ui/page_state.py`
- `docs/REINGEGNERIZZAZIONE_STEP_01_ORDINE.md`
- `docs/REPORT_VARIANTI_FILE.md`
- (generatore `tools/audit_varianti_file.py` ritirato; vedi `docs/SOAP_STRANGLER_PURGE.md`)

## Modalita di migrazione

1. Le prossime evoluzioni vengono sviluppate direttamente in `reingegnerizzazione_v2/`.
2. I componenti esistenti vengono portati gradualmente nel nuovo perimetro, per blocchi funzionali.
3. Quando un blocco e verificato, si decide se:
   - sostituire il blocco originale, oppure
   - mantenere una branch/stage di integrazione separata.

## Prossimo blocco

- Avvio cartella `reingegnerizzazione_v2/application/` con primo servizio applicativo colloqui/analisi.

## Implementato

- `reingegnerizzazione_v2/application/colloquio_analysis_service.py`
  - `salva_analisi_colloquio`
  - `marca_data_analisi_colloquio`
  - `aggiorna_note_operatore`
  - `anonimizza_testo_colloquio`
  - `compose_testo_per_analisi`
  - `get_paziente_id_da_colloquio`
- `reingegnerizzazione_v2/ui/colloquio_analysis_adapter.py`
  - factory `build_colloquio_analysis_service(...)`
- `reingegnerizzazione_v2/ui/analysis_feedback.py`
  - `finalizza_successo_analisi(...)`
  - `mostra_errore_analisi(...)`
- `reingegnerizzazione_v2/ui/analysis_orchestrator.py`
  - `esegui_analisi_colloquio(...)` con prerequisiti centralizzati (servizio + API key)
- `reingegnerizzazione_v2/ui/analysis_params.py`
  - `decidi_modalita_analisi_da_num_colloqui(...)`
  - `normalizza_tipo_rilevazione_anatomica(...)`
- `reingegnerizzazione_v2/ui/analysis_error_fallbacks.py`
  - `mostra_errore_analisi_con_traceback(...)`
- `reingegnerizzazione_v2/ui/analysis_messages.py`
  - costanti testuali centralizzate per success/error/warning dei flussi analisi
  - aggiunte costanti lock/reset per analisi in corso
- `reingegnerizzazione_v2/ui/session_keys.py`
  - chiavi `session_state` centralizzate per flusso colloquio/analisi
- `reingegnerizzazione_v2/ui/analysis_prechecks.py`
  - `check_precondizioni_salva_e_analizza(...)` per API key, consenso e lock analisi
- `reingegnerizzazione_v2/ui/recent_colloquio_guard.py`
  - `trova_colloquio_recente_duplicato(...)` per controllo anti-duplicato (stesso testo recente)
- `reingegnerizzazione_v2/ui/dashboard_state.py`
  - chiavi dashboard principali e helper `reset_dashboard_gestione_flags()`
  - esteso con chiavi stato SOAP/lista analisi e helper `reset_soap_selection_state()`
  - esteso con chiavi redirect/contesto visualizzazione analisi (`validazione_redirect_msg`, `analisi_da_visualizzare`, `colloquio_riferimento`)
  - esteso con chiavi stato sidebar/modalita sportiva (`modalita_sportiva_attiva`, `sidebar_rete_*`, `sidebar_paziente_id`)
- `reingegnerizzazione_v2/ui/dashboard_feedback.py`
  - helper `mostra_e_consuma_redirect_msg(...)` per messaggi redirect SOAP/ICD
- `reingegnerizzazione_v2/NEXT_STEPS.md`
  - backlog prioritizzato per prosecuzione reingegnerizzazione
- `reingegnerizzazione_v2/CHECKLIST_VERIFICA_RUNTIME.md`
  - checklist manuale di verifica runtime post-refactor
- Fix compatibilità schema DB su `models/colloqui.py`
  - inserimento colloquio reso dinamico in base alle colonne realmente presenti (evita fallimento su DB senza colonne nuove)
- `reingegnerizzazione_v2/ui/dashboard_messages.py`
  - messaggi sicurezza/dashboard centralizzati (permessi referente eliminazione)
  - esteso con messaggi autenticazione/accesso paziente/non trovato
- `reingegnerizzazione_v2/ui/dashboard_navigation.py`
  - helper navigazione SOAP da colloquio/analisi (`vai_a_soap_da_colloquio`, `vai_a_soap_da_analisi`)
  - helper apertura lista analisi da timeline (`apri_lista_analisi_da_timeline`)
  - helper ritorno timeline da lista analisi (`torna_a_timeline_da_lista`)
  - helper barra SOAP (`torna_ad_analisi_corrente`, `vai_a_timeline_da_soap`)
  - helper contesto visualizzazione analisi (`set_analisi_visualizzazione_contesto`)
- Integrazione trasparente su `ui/pages.py` (`PaginaNuovoColloquioUnificato`)
  - delega al servizio V2 per salvataggio analisi, data analisi, note operatore, anonimizzazione, compose testo analisi e lookup `paziente_id`
  - delega al modulo V2 feedback post-analisi (successo/errore)
  - delega al modulo V2 orchestrazione analisi nei principali flussi (nuovo, analisi esistente, aggiorna+analizza)
  - delega al modulo V2 parametri analisi (scelta modalita e normalizzazione tipo rilevazione)
  - delega al modulo V2 fallback errori analisi con traceback standardizzato
  - uso costanti messaggi V2 in punti principali dei flussi analisi
  - uso chiavi `session_state` V2 nei punti principali del flusso colloquio/analisi
  - delega pre-validazioni salva+analizza al modulo V2 dedicato
  - delega controllo anti-duplicato colloquio recente al modulo V2 dedicato
  - avviata migrazione dashboard: centralizzazione chiavi/flag gestione paziente nel blocco principale
  - completata sostituzione chiavi dashboard principali in `ui/dashboard.py` (stato gestione, analisi selezionata, colloquio SOAP)
  - centralizzati in V2 i messaggi di accesso negato/info per eliminazione referente
  - centralizzate azioni duplicate di navigazione Timeline/Codici -> SOAP
  - centralizzazione stato SOAP/lista analisi (`mostra_lista_analisi`, `lista_analisi_from_timeline`, `confirm_elimina_corrente_id`)
  - centralizzazione gestione redirect message e contesto visualizzazione analisi

- Estratti helper KPI PHS/priorita/sparkline da `ui/pages.py` in `reingegnerizzazione_v2/ui/kpi_helpers.py` (behavior-invariant)

- Estratti helper SOAP (`_descrizione_sintomi_testo`, `normalizza_soap_data`) da `ui/dashboard.py` in `reingegnerizzazione_v2/ui/soap_normalization.py` (behavior-invariant)

- Estratta logica costruzione eventi `Timeline clinica unificata` in `reingegnerizzazione_v2/ui/dashboard_timeline_logic.py` (data_label/phs/priorita/sintesi; UI invariata)

- Estratta logica guard/permessi modali gestione paziente (pulizia/eliminazione) in `reingegnerizzazione_v2/ui/paziente_management_guard.py` (UI invariata)

- Estratta logica preparazione righe “Tutte le Analisi” (data/parse assessment/PHS+priorità) in `reingegnerizzazione_v2/ui/dashboard_analisi_list_logic.py` (UI invariata)

- Estratta logica azioni lista analisi (session updates “Vedi”, guard conferma eliminazione corrente) in `reingegnerizzazione_v2/ui/dashboard_analisi_list_actions.py` (UI invariata)
  - aggiunto open-list da SOAP con reset `lista_analisi_from_timeline`

- Estratta logica selezione/validazione analisi specifica in `reingegnerizzazione_v2/ui/dashboard_analisi_specific_logic.py` (parse id, check appartenenza paziente, reset selezione; UI invariata)

- Estratta logica “SOAP da colloquio specifico” (pick analisi da result list/dict, check appartenenza paziente, normalizzazione `analisi_soap`, completamento campi minimi) in `reingegnerizzazione_v2/ui/dashboard_colloquio_specific_logic.py` (UI invariata)

- Estratta logica risoluzione `colloquio_id` mancante da `analisi_id` (scan colloqui paziente e match analisi) in `reingegnerizzazione_v2/ui/dashboard_colloquio_id_resolver.py` (UI invariata)

- Uniformata normalizzazione `analisi_soap` (JSON→dict + normalizzazione campi SOAP) con helper unico `reingegnerizzazione_v2/ui/analisi_soap_field.py` e applicata ai flussi “ultima analisi”, “analisi specifica” e “SOAP da colloquio specifico” (UI invariata)

- Centralizzata formattazione date (`YYYY-MM-DD` slicing, fallback, label `DD/MM/YYYY`) in `reingegnerizzazione_v2/ui/date_formatting.py` e usata nei moduli V2 (timeline/lista) + `ui/dashboard.py` (analisi specifica) (behavior-invariant)

- Centralizzata estrazione PHS/priorità da `assessment` (fallback legacy `vah → vas_medio`, default `N/D`) in `reingegnerizzazione_v2/ui/assessment_extractors.py` e usata in `ui/dashboard.py` + moduli V2 lista analisi (behavior-invariant)
  - completata sostituzione principali accessi diretti `assessment.get('vah'/'vas_medio')` nelle view SOAP e in alcuni report timeline (restano usi non-PHS di `vas_medio` come media ICD)

- Aggiunto helper URL app Anagrafica `reingegnerizzazione_v2/ui/anagrafica_urls.py` (`anagrafica_app_base_url`) e punti di accesso in `PaginaHome` + sidebar (`ui/components.py`); `PaginaNuovoPaziente` delega lo stesso helper per il link esistente (comportamento URL invariato)

- Dev locale: `tools/run_dev_both.ps1` avvia Clinica (8501) e Anagrafica (8502) in due finestre con `subst` su lettere diverse + URL incrociati localhost; `scripts/backup_periodico.py` esteso con backup criptato opzionale del DB anagrafica se il file esiste; `tools/README.md` aggiornato

- Packaging: `tools/crea_cartella_clinica_e_anagrafica.py` esteso con `reingegnerizzazione_v2/`, `launchers/`, file opzionale `mappature_nodi_specifici.json`, modalita `PACK_MODE` (`full` vs `runtime`); guida prestazioni Streamlit in `docs/PERFORMANCE_NAVIGAZIONE_STREAMLIT.md`; criterio chiusura fase esplicitato in `reingegnerizzazione_v2/NEXT_STEPS.md`
  - profilo default `PROFILE = "doppia_app"`: output **`aNETomy_Clinica_e_Anagrafica`** (full) + asset root (`network.xlsx`, `Lista_nodi_con_moduli.xlsx`, loghi) + struttura cartelle VPS + `README_VPS_CARICAMENTO.md`; `PROFILE = "vps_completo"` → `AI_Clinic_VPS_Completo`; script dedicato `tools/crea_cartella_clinica_e_anagrafica.py` e `launchers/Crea_pacchetto_Clinica_Anagrafica.bat`
