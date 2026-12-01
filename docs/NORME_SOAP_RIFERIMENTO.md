# Norme SOAP — documento di riferimento

**Progetto:** aNETomy (workspace locale)
**Data:** 1 settembre 2026
**Versione documento:** 1.1 — norme + problematiche note per riga (browser_grezzo + Step1/scrub + workspace rule `soap-s-completezza`)

> Documento di conservazione per clinici e sviluppatori. Ogni riga è esportabile in Excel via `NORME_SOAP_RIFERIMENTO.csv` (UTF-8 BOM). La colonna **Problematiche note** registra gap e bug noti da test di seduta.

---

## Indice

- [Percorso prodotto (browser_grezzo)](#percorso-prodotto-browser_grezzo)
- [S — descrizione_sintomi e Subjective](#s-descrizione_sintomi-e-subjective)
- [Checklist completezza S (workspace rule)](#checklist-completezza-s-workspace-rule)
- [APR / storia_clinica](#apr-storia_clinica)
- [Fattori aggravanti / allevianti](#fattori-aggravanti-allevianti)
- [O — Objective](#o-objective)
- [A / P1 codici (non Plan)](#a-p1-codici-non-plan)
- [Codici gate e sync S/O](#codici-gate-e-sync-so)
- [Privacy](#privacy)
- [MAX_TOKENS e gestione troncamento](#max_tokens-e-gestione-troncamento)
- [Tipo seduta e routing](#tipo-seduta-e-routing)
- [Validazione e FSE](#validazione-e-fse)
- [Norme narrative condivise](#norme-narrative-condivise)
- [Limiti noti / non coperti](#limiti-noti-non-coperti)

**Totale norme:** 124 righe

---

## Percorso prodotto (browser_grezzo)

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| PATH-01 | Path produzione browser_grezzo default ON | Pipeline analisi; tutte le sedute inquadramento | Con ANETOMY_SOAP_BROWSER_PATH=1 (default): grezzo anonimizzato → una chiamata Gemini SOAP completa; fallback Step1-codifica solo se PATH=0 | core/soap_browser_path.py; core/config.py | Se SOAP incompleta, verificare env ANETOMY_SOAP_BROWSER_PATH e log principale_browser_grezzo | Nessuna nota |
| PATH-02 | Step1 saltato prima della SOAP (browser) | Pipeline browser_grezzo; latenza | ANETOMY_SOAP_BROWSER_SKIP_STEP1=1 (default): niente inventario Step1 LLM prima della chiamata SOAP; Step1 può restare opzionale/dopo | core/config.py; core/clinical_analysis_pipeline/session.py | Per forzare Step1-first: SKIP_STEP1=0 e/o BROWSER_PATH=0 | Drift vs regola dev Step1-first (vedi LIM-03); inventario deterministico assente pre-SOAP |
| PATH-03 | Pipeline B disattivata su browser_grezzo | Post-Gemini S; path browser | ANETOMY_SOAP_BROWSER_PIPELINE_B=off (default): nessuna prosa_da_grezzo/polish Pipeline B dopo browser_grezzo; S owned dal COMPITO LLM. Abilita con =on (writer, non gate/floor) | services/gemini_service.py; core/config.py; core/soap_browser_path.py | Toggle: =on per riattivare writer B su browser | Nessuna nota |
| PATH-03b | Path A rich-S gate + force B | Post-phased S; Path A | Richness ≠ raw length. `path_a_s_needs_prosa_polish`: thin/slotty/mash/semicolon-checklist / absurd dump (>DS hard-cap) / wrong clinical signals → run Path-A-owned `prosa_da_grezzo`. Skip B only on rich continuous prosa. `ANETOMY_SOAP_PATH_A_FORCE_B=1` always runs B under Path A (gate never logs «owned and rich» skip). `.env` loaded by `core/config.py` + launcher `_env()` so Gate/Clinica see FORCE_B after restart. CC-equivalent: `ANETOMY_SOAP_PHASED=0` + `ANETOMY_SOAP_BROWSER_PIPELINE_B=on` | core/soap_phased_pipeline.py; core/config.py; services/gemini_service.py; tools/launcher_unified.py | Force-B for canary; restart launcher after `.env` change; keep PIPELINE_B=on when Path A polish needed | False-rich 839/840: length≈25k skipped B because live process lacked `.env` FORCE_B |
| PATH-04 | ICD supplement disattivato su browser | Codici post-SOAP | ANETOMY_SOAP_BROWSER_ICD_SUPPLEMENT=0 (default): codici dalla risposta SOAP principale, senza seconda chiamata Gemini ICD | services/gemini_service.py; core/config.py | Se ICD vuoti: carry-forward/codici da grezzo + banner troncamento, non supplement automatico | ICD vuoti post-troncamento: carry-forward best-effort; operatore completa manualmente (LIM-08) |
| PATH-05 | System instruction = solo COMPITO (+ §6 condizionale) | Prompt Gemini browser | Niente REGOLE RIGIDE 1–5 né schema essay nel prompt; COMPITO Medical Scribe + schema hint; response_schema tipizzato già alla 1ª chiamata | core/soap_browser_compito.py; core/soap_browser_path.py | Prompt >2800 char = regressione latenza/qualità | Drift possibile vs matrice SOAP_PROFILI_REGOLE (LIM-04) |
| PATH-06 | Retry COMPITO più chiaro su JSON invalido/vuoto | Chiamata Gemini browser | Fino a 1 retry con BROWSER_COMPITO_RETRY se risposta vuota, JSON non decodificabile o S incompleta; best-of interno in _generate_browser_grezzo_soap | services/gemini_service.py | Controllare finish_reason e _last_browser_grezzo_meta nei log | Retry non garantisce completezza S se lock browser attivo e COMPITO ripete pattern incompleti |
| PATH-07 | Flag _soap_browser_grezzo su SOAP persistita | Post-map JSON → SOAP | mark_soap_browser_grezzo(): attiva lock prosa, skip sovrascrittura Step1 precomp, skip Pipeline B e scrub riscrittura S | core/soap_browser_path.py | Verificare flag in SOAP JSON se rewriter modificano descrizione_sintomi | Nessuna nota |
| PATH-08 | Temperatura e cap token browser | Chiamata Gemini | Temp default 0.15; max_output 8192 (cap); hard_cap 12288; input lungo >20k char → primo pass già a hard_cap | core/config.py; services/gemini_service.py | Override: ANETOMY_SOAP_BROWSER_MAX_OUTPUT_TOKENS / HARD_CAP_TOKENS | Grezzo >34k char può troncare ancora una volta (es. seduta 188) nonostante hard_cap immediato |
| PATH-09 | Modello default flash-lite (latenza) | browser_grezzo; Smart+Clinica | Default `gemini-2.5-flash-lite` via `ANETOMY_SOAP_BROWSER_MODEL` / Config.GEMINI_MODEL_BROWSER; override UI o env esplicito | core/config.py; core/gemini_model_prefs.py; application/smart/analysis_runtime.py | Per più precisione: menu UI Flash/Gemma/Pro o `ANETOMY_SOAP_BROWSER_MODEL=gemini-2.5-flash` | Flash pieno su grezzi >20k può arrivare a ~3 min con 2 call MAX_TOKENS (lezione col. 194) |
| PATH-10 | Retry MAX_TOKENS lean / skip | browser_grezzo post-1ª call | Se S usabile + S+O → skip 2ª call (P1/ICD in post); se S usabile ma O incompleta → 2ª call COMPITO lean S+O (cap ≤8192, no dump ICD); altrimenti COMPITO_RETRY. Meta: `lean_path` | services/gemini_service.py; core/soap_browser_path.py | Log: `lean_path=skip_s_usable\|lean_so_retry\|clearer_retry` + `PHASE_TIMING … fase=gemini` | Disattiva lean: `ANETOMY_SOAP_BROWSER_LEAN_MAX_TOKENS_RETRY=0` |

---

## S — descrizione_sintomi e Subjective

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| S-01 | Prosa narrativa continua (1–2 paragrafi) | S — descrizione_sintomi; browser + canone | Motivo visita, cronologia, impatto funzionale in prosa fluida; vietati bullet ed etichette a distretto (- Cervicale:, Distretto:) | core/soap_browser_compito.py; .cursor/rules/soap-s-completezza.mdc | Se compare elenco distretti: scrub/post-process o rigenerare; non accettare stub elenco | COMPITO browser a volte emette elenco distretto; scrub no-op se _soap_browser_grezzo lock |
| S-02 | Lead = motivo attuale della visita | S — descrizione_sintomi; prima visita e rientro | Aprire con perché viene oggi; vietato prefisso fisso «Come motivo di consulto riferisce» | .cursor/rules/soap-s-completezza.mdc; docs/SOAP_PROFILI_REGOLE.md | Riscrivere lead con motivo odierno evidence-gated dal grezzo | Nessuna nota |
| S-03 | Tutti i domini sintomatici attestati | S — descrizione_sintomi | Includere ogni distretto paziente-reported nel grezzo (es. lombare+ginocchio+mascella), non solo il dominante | .cursor/rules/soap-s-completezza.mdc; core/soap_extract_quality.py | Confrontare S col grezzo; integrare domini mancanti | Domini secondari omessi se COMPITO privilegia motivo dominante; scrub non integra su browser lock (LIM-02) |
| S-04 | HPI evidence-gated per dominio | S — descrizione_sintomi | Per ogni dominio acuto: sede, lateralità, onset, decorso/durata, stato attuale, ADL se detti; slot durata/notte/FANS/percorso cure | .cursor/rules/soap-s-completezza.mdc; core/s_clinical_inventory.py | Preferire arricchimento deterministico da grezzo, no invent | Slot HPI parziali su browser: arricchimento deterministico saltato se Step1 skip; dipende da COMPITO |
| S-05 | Lateralità a finestra (~40–80 char) | S; APR; eventi trauma | Attaccare dx/sx solo se grezzo lo dà vicino ad anatomia o compenso controlaterale certo; non inventare | .cursor/rules/soap-s-completezza.mdc; core/lateralita_chiarimenti_anamnesi.py | Se ambiguo bilaterale senza lato → omettere lato | Placeholder «(lato?)» quando grezzo attesta lato ma finestra ASR ambigua (LIM-17); test posizione confonde lateralità |
| S-06 | Lock prosa browser_grezzo | Post-process S | Se _soap_browser_grezzo: soap_extract_quality e rewriter legacy sono no-op su descrizione_sintomi | core/s_prosa_lock.py; core/soap_extract_quality.py | Fix a monte nel COMPITO/retry, non scrub post-hoc | Scrub/anti-stub inutilizzabili su S locked; unica via: retry COMPITO o edit operatore |
| S-07 | Lock operatore su sintomi | UI dashboard; edit manuale | subjective_sintomi_editato_operatore → _operator_lock_sintomi: sync/polish non sovrascrivono descrizione_sintomi | core/s_prosa_lock.py; ui/dashboard.py | Edit operatore vince; reset lock solo se operatore rigenera | Nessuna nota |
| S-08 | Segregazione rientro (nuova_valutazione) | S; tipo seduta riapertura | Motivo oggi in descrizione_sintomi; filone N-1 e meta-iter rimossi; APR stabile in storia_clinica | core/s_riapertura_segregation.py | Verificare profilo nuova_valutazione/riattivazione_da_manutenzione | Spillover filone N-1 residuo su edge case riapertura/manutenzione |
| S-09 | No meta-iter / motivo originale in S | S; evolutiva e rientro | Strip frasi tipo «iter di indagine», «motivo consultazione originale», dump blocco N-1 | core/s_riapertura_segregation.py; core/soap_subjective_evolutiva.py | Se compare in PDF: applicare rimuovi_meta_iter_da_sintomi | Meta-iter può comparire in PDF se export precede scrub o su browser lock |
| S-10 | Voce paziente only in S | S — tutti i campi narrativi | Vietati reperti esame, palpazione, ROM, TART/Sticky, leak OBIETTIVO/ASSESSMENT/PLAN in descrizione_sintomi | .cursor/rules/soap-s-completezza.mdc; core/soap_evidence_gate.py | Scrub leak O→S prima export PDF | Leak O→S residuo ~21% corpus; TART/Sticky/test posizione occasionali in S |
| S-11 | Anti-stub distretto | Scrub soap_extract_quality | Vietato «Distretto: Dolore/Fastidio» nudo se grezzo ha modificatori (notte, durata, lateralità, filoni) | core/soap_extract_quality.py | Espandere da grezzo o rifiutare SOAP | No-op su browser lock; stub distretto accettati se COMPITO non arricchisce |
| S-12 | Anti-shrink | Sync/polish S | Non sostituire S ricca con stub più corto se grezzo ha più domini | .cursor/rules/soap-s-completezza.mdc | Gate accettazione: len/domini S ≥ inventario grezzo | Non applicabile su browser locked; shrink possibile se COMPITO condensa |
| S-13 | No arricchimento da dump SOAP organizzato | Step1; inventario S | Se sorgente apre con SUBJECTIVE/OBIETTIVO/ASSESSMENT/PLAN → non usare per inventario/HPI paziente | .cursor/rules/soap-s-completezza.mdc | Tagliare leak OAP; usare solo dialogo/ASR grezzo | Dump SOAP organizzato ~5% corpus ancora rischioso se non rilevato |
| S-14 | Follow-up: andamento in S, continuità in A | S; FU_LIVE profilo | descrizione_sintomi = delta odierno (migliorato/peggiorato/novità); vietato riscrivere prima visita intera | docs/SOAP_PROFILI_REGOLE.md; core/narrazione_evolutiva_seduta.py | Filoni e trend → Assessment, non storia_clinica | Follow-up a volte riscrive intera narrazione prima visita in S invece del solo delta |
| S-15 | Vietato «Novità di questa seduta» fuori follow-up vero | S; prima visita / rientro | Formula ammessa solo con seduta precedente analizzata e follow-up evolutivo reale | .cursor/rules/soap-s-completezza.mdc | Su prima visita o nuova_valutazione: rimuovere formula | Formula compare su rientro/nuova_valutazione se tipo seduta mal classificato |
| S-16 | Step1-first canonico (regola dev) vs browser_grezzo (prodotto) | Architettura; .cursor rule vs runtime | Regola workspace: inventario Step1 evidence-gated + scrub rete sicurezza. Prodotto default: browser_grezzo salta Step1 e produce S via COMPITO | .cursor/rules/soap-s-completezza.mdc; core/soap_browser_path.py | Su browser: scrub non riscrive S; completezza demandata a COMPITO+evidence gate | Drift documentale attivo prod vs dev (LIM-03); checklist S-CHK non auto-enforced su browser |
| S-17 | Lean inventario Step1 ≠ S scheletrica | Step1 LLM vs Pipeline B/scrub | Snelling/lean solo per atomi inventario Step1; prosa S finale resta ricca (Pipeline B o COMPITO browser) | .cursor/rules/soap-s-completezza.mdc | Non accorciare prompt B/scrub anti-stub per allinearsi al lean | Nessuna nota |
| S-18 | §6 browser solo follow-up stesso motivo | Prompt system browser | BROWSER_RULE_6_FOLLOWUP aggiunto solo per follow_up_stesso_motivo/continuita_trattamento con storico | core/soap_browser_path.py | Altri tipi seduta: niente §6 confronto STORICO nel COMPITO base | §6 assente su nuova_valutazione/riattivazione anche con storico rilevante |

---

## Checklist completezza S (workspace rule)

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| S-CHK-01 | Gate accettazione S vs grezzo | QA S | Ogni fatto clinico detto deve comparire in sede corretta; altrimenti S non al 100% | .cursor/rules/soap-s-completezza.mdc | Non passare a O/A/P finché S non conforme | Checklist manuale; non enforced automaticamente su browser_grezzo |
| S-CHK-02 | Inventario domini prima prosa (Step1 path) | Step1 + scrub | ~90% colloqui ≥2 domini: contare distretti grezzo vs S | .cursor/rules/soap-s-completezza.mdc | enrich_step1_da_grezzo_inplace se inventario incompleto | Non applicabile su path browser default (Step1 skip) |
| S-CHK-03 | Percorso cure trasversale | S bullet opzionale | Se attestato: bullet «Percorso di cure» in sintomi riferiti | .cursor/rules/soap-s-completezza.mdc | fisio/RM/ortopedico/FANS senza beneficio | Percorso cure spesso omesso su browser se COMPITO non lo include |
| S-CHK-04 | Ordine lavoro S→O→A→P | Processo dev/clinico | Completare S prima di toccare O, poi A, poi P | .cursor/rules/soap-s-completezza.mdc | Fix S richiede test regressione ≥2 colloqui sintetici | Nessuna nota |
| S-CHK-05 | Test regressione S obbligatori | CI/dev | Almeno 2 pattern clinici diversi per fix estrazione/scrub S | tests/test_soap_extract_quality.py; tests/test_apr_fattori_lettura_bullets.py | Eseguire pytest su area toccata | Copertura browser_grezzo incompleta vs path Step1-first |

---

## APR / storia_clinica

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| APR-01 | Core Anamnesis = SoT longitudinale paziente | storia_clinica; repository paziente | Atomi APR persistiti per paziente; compone_storia_apr_da_core ricostruisce bullet da repository | core/anamnesi_master_core.py | Verificare Core Anamnesi in UI paziente se APR incompleta | Core APR vuota alla prima seduta finché non si salva analisi; UI mostra storia_clinica incompleta |
| APR-02 | Inject APR in storia_clinica ON (default) | Post-SOAP sync | ANETOMY_CORE_ANAMNESI_INJECT_STORIA=1: storia_clinica APR da core + nuovi atomi seduta | core/config.py; core/anamnesi_master_core.py | Disabilita inject solo per debug: env=0 | Mashup seduta 391 persiste in core/storia fino a re-analisi o merge manuale atomi |
| APR-03 | 1 trattino = 1 evento clinico | storia_clinica bullet | Ogni bullet APR = un solo fatto (intervento ≠ bite ≠ farmaco ≠ frattura); mashup spezzati da scrub_storia_clinica_apr | core/soap_extract_quality.py; tests/test_apr_fattori_lettura_bullets.py | Controllare count bullet vs eventi nel grezzo | Mashup se starter split mancante; atomi con operator-lock non spezzati |
| APR-04 | Ordine lettura APR | storia_clinica bullet | Cronologico età (infanzia→adulto) se presente; altrimenti famiglia: traumi→interventi→patologie→terapie; parità → ordine inserimento | core/soap_extract_quality.py; core/anamnesi_master_core.py | Non reshuffle random post-scrub | Nessuna nota |
| APR-05 | Sync prior baseline da seduta precedente | Evolutiva; Step1 longitudinale | carica_baseline_step1_precedente + merge: APR stabile preservata; motivi storici archiviati | core/step1_longitudinale.py; core/memoria_anamnestica_paziente.py | Su follow-up: delta non sovrascrive baseline | Nessuna nota |
| APR-06 | No episodio acuto N-1 in APR | Riapertura; storia_clinica | Episodi acuti filone precedente (es. blocco post-massaggio) → motivazioni percorso o S odierna, non atomi APR stabili | core/s_riapertura_segregation.py; features/soap_validator.py | Validator non reinietta problemi N-1 come attuale P1 | Nessuna nota |
| APR-07 | Split starter capitalizzati | Scrub APR mashup | Splitter: Lesione, Distacco, Frattura, Trauma, Intervento, Ha iniziato, Pulizia/artroscopia, Terapia farmacologica, Un incidente… | core/soap_extract_quality.py (_spezza_atomi_apr) | Non spezzare mid-frase («per distacco/ricostruzione») | «Ha iniziato» fixato; altri starter (Provando, Intorno ai, Terapia farmacologica) possono restare mashup; operator-lock skip split |
| APR-08 | Mai «Nessun dato» se grezzo ha eventi | storia_clinica | Se inventario/grezzo attesta trauma/chirurgia/farmaci → APR popolata | .cursor/rules/soap-s-completezza.mdc | Integrare da grezzo deterministico | «Nessun dato» su prima analisi se core non ancora popolato e inject non ha atomi |
| APR-09 | Delta follow-up fuori da storia_clinica | S vs storia; evolutiva | Andamento sintomi odierni → descrizione_sintomi/Assessment; storia_clinica = baseline remota | docs/SOAP_PROFILI_REGOLE.md (S-SEP-01) | Non copiare «invariati» N-1 in storia | Delta follow-up ancora copiato in storia su edge case evolutiva |
| APR-10 | Eventi anamnestici ≠ ipotesi diagnostiche | storia vs Assessment | Condizioni passate/diagnosticate → storia_clinica; ipotesi_diagnostiche solo interpretazioni attuali/da confermare | docs/REGOLE_SOAP_E_SEZIONI_EVOLUTIVE.md | Spostare diagnosi storiche da ipotesi a storia | Diagnosi storiche ancora in ipotesi_diagnostiche su output LLM grezzo |
| APR-11 | Dedup atomi APR | Scrub storia_clinica | Dedup per chiave normalizzata preservando ordine e header sezione | core/soap_extract_quality.py (_dedupe_atomi_apr_lines) | Duplicati post-merge core+LLM → dedup automatico | Dedup aggressivo può collassare eventi distinti semanticamente simili |

---

## Fattori aggravanti / allevianti

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| FAT-01 | Un dominio/proposizione per riga | fattori_aggravanti; fattori_allevianti | Split virgole/punto e virgola; un problema → suoi fattori | core/soap_extract_quality.py (scrub_fattori_modulanti) | No liste comma-separated multi-dominio | Nessuna nota |
| FAT-02 | Ordine fattori per dominio sintomatico | fattori_* | Ordine allineato a elenco domini S quando possibile (_bucket_ordine_fattore) | core/soap_extract_quality.py | Dominio mancante → bucket generico in coda | Nessuna nota |
| FAT-03 | Split per problema/sede | fattori_* | Formato «Sede/problema → fattori»; niente mashup multi-distretto su una riga | .cursor/rules/soap-s-completezza.mdc | Riscrivere per distretto se misti | Mashup multi-distretto residuo se S non elenca domini esplicitamente |
| FAT-04 | No inferenze non dette | fattori_allevianti | Vietato «nessun alleviante» se paziente non l'ha detto | .cursor/rules/soap-s-completezza.mdc | Lasciare vuoto o omettere campo | LLM occasionalmente inventa «nessun fattore alleviante» |
| FAT-05 | No parentesi spazzatura | fattori_* | Pulizia parentesi incomplete e frammenti ASR | core/soap_extract_quality.py | Allineare a ripara_parentesi su O se analogo | Parentesi ASR troncate non sempre pulite |

---

## O — Objective

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| O-01 | Limitazioni funzionali = solo ADL | O — limitazioni_funzionali | Solo difficoltà funzionali/deambulazione/ADL paziente; dump TART/Texture/palpazione → drop o DS | core/soap_output_polish.py (scrub_limitazioni_solo_funzionali) | Spostare reperti esame in osservazioni_esame/DS | POST_GEMINI_LIGHT (default ON) salta polish completo; TART/palpazione possono restare in limitazioni |
| O-02 | DS/TART in disfunzioni_somatiche | O — disfunzioni_somatiche; DS | Note «Distretto: TART N» → voci DS via ds_da_note_esame; non in limitazioni_funzionali | core/ds_da_note_esame.py | Verificare tab DS in UI dopo analisi | DS duplicate occasionali post-light polish; dedupe non sempre cattura varianti vicine |
| O-03 | Dedupe reperti clinici | osservazioni_esame; segni_clinici | dedupe_clinical_lines / fingerprint: elimina parafrasi duplicate preservando ordine | core/osservazioni_esame_referto.py; core/soap_output_polish.py | Controllare PDF O per ripetizioni | Dedupe saltato o parziale con POST_GEMINI_LIGHT; ripetizioni visibili in PDF O |
| O-04 | Mapping distretto polso ≠ piede | Note esame; DS; codici | Se corpo ha marker piede, titolo polso/mano non tiene (mash ASR) | core/distretto_da_master.py; core/osservazioni_esame_referto.py | Rititolare bullet Distretto: … coerente | Fix parziale: mash ASR «mano… dito del piede» residuo (LIM-09) |
| O-05 | Ripara parentesi troncate | Campi O stringa | ripara_parentesi_aperte_o su limitazioni, segni_clinici, osservazioni_esame | core/soap_output_polish.py; core/subjective_s_gate.py | Pattern «Texture changes (scaleni tesi.» → fix o drop | Parentesi troncate ASR non sempre riparabili; riga droppata o lasciata sporca |
| O-06 | Solo reperti esame in seduta | O — tutti i campi | Palpazione, ROM, test odierni del terapista; follow-up: solo nuovi reperti | docs/SOAP_PROFILI_REGOLE.md; core/attribuzione_s_o_reperti.py | Non ricopiare O seduta precedente | Istruzione test («metti mano sulla spalla») a volte finisce in O come reperto o confonde distretto (LIM-10) |
| O-07 | Filtra dialogo ASR e metadati TART | osservazioni_esame | Righe dialogo/filler ASR riformulate o droppate; metadati dizionario TART filtrati | core/osservazioni_esame_referto.py | Note d'esame devono essere prosa clinica | Filler ASR residuo su grezzi rumorosi |
| O-08 | Abbreviazioni espanse in O (prompt) | Prompt browser COMPITO | ROM, ATM, TART, DS, HRV: scrivere per esteso in output LLM | core/soap_browser_compito.py | Post-process può normalizzare per PDF | Abbreviazioni non sempre espanse se light polish attivo |
| O-09 | osservazioni_esame = array bullet esame | O struttura JSON | Una stringa = un reperto palpazione/test; giudizi sintetici → assessment.osservazioni_generiche | docs/REGOLE_SOAP_E_SEZIONI_EVOLUTIVE.md | UI preferisce osservazioni_esame con fallback legacy | Nessuna nota |
| O-10 | Evidence gate O non ancorato | Post-process evolutiva/prima visita | scrub_objective_unanchored: rimuove reperti O senza ancora nel grezzo | core/soap_evidence_gate.py | Solo se pattern inventati; non tagliare reperti terapista espliciti | Gate può tagliare reperti terapista legittimi se ancora ASR debole o parafrasi lontana |

---

## A / P1 codici (non Plan)

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| A-01 | P1 editabili da tile Assessment | UI Codici & VAS / Assessment | problemi_clinici priorità 1 modificabili; edit P1 → sync labels codici | core/soap_ap_tile_edit.py | Dopo edit P1 salvare tile per propagazione | Nessuna nota |
| A-02 | Harmonize assessment evolutivo | Post-salvataggio tile A | harmonize_assessment_evolution: allinea trend, categorizzazione, problemi dopo edit | core/soap_evolution_assessment.py; core/soap_ap_tile_edit.py | Verificare categorizzazione_sintomi coerente | Harmonize non sempre riallinea chip codici immediatamente |
| A-03 | Propaga descrizione P1 → codici | Codici & VAS | sync_codici_labels_da_problemi: motivazione/condizione sulle righe ICD allineate a P1 | core/soap_ap_tile_edit.py | Se label codice stale → risalvare da Assessment | Label chip codice stale dopo edit P1 finché non si risalva tile Assessment |
| A-04 | No split narrative blob P1 | problemi_clinici | descrizione_e_blob: non spezzare «Il paziente si presenta…»; split solo ≥2 segmenti nosologici distinti | core/assessment_problemi_blob.py | Frammenti monchi → compact_problemi_frammenti_narrativi | Nessuna nota |
| A-05 | Privacy scrub su Assessment | Post-LLM | scrub_soap_privacy_inplace su assessment e codici | core/privacy_llm_output_scrub.py | Verificare assenza nomi in PDF | Nessuna nota |
| A-06 | Solo problemi attivi di seduta in A/ICD (browser) | Assessment; classificazione_icd | Traumi/cure remote → anamnesi; A/ICD = attuali evidence-gated | core/soap_browser_compito.py | Spostare pregressi a tipo pregresso/storia | Pregressi/comorbidità storiche ancora in P1 su output browser |
| A-07 | vah/VAS solo se numerici nel grezzo | Assessment; codici vas_condizione | Non inventare 0; null se non attestato | core/soap_browser_compito.py | PHS sale=miglioramento; VAS condizione scende=miglioramento | VAS=0 occasionalmente inventato se grezzo non numerico |
| A-08 | Demota filoni anamnesi non in sintomi oggi | Assessment problemi | Problema pregresso non citato oggi → tipo=pregresso, non P1 | core/assessment_referto_compose.py | Evita P1 dominati da comorbidità storiche | P2 chip tipo=pregresso errato su seduta 406; demotion incompleta su filoni ambigui |
| A-09 | Piano (Plan) separato da P1 codici | Plan vs Assessment/Codici | P = indicazioni terapista esplicite; P1 = problemi clinici/codici motivo — non confondere | docs/REGOLE_SOAP_E_SEZIONI_EVOLUTIVE.md §6 | Plan solo da «prescrivo/consiglio» espliciti | Plan e P1 occasionalmente confusi nell'output LLM |
| A-10 | Max problemi P1/P2/P3 per referto | Assessment PDF | Cap _MAX_PROBLEMI_P1=6; consolidamento eccesso priorità | core/assessment_referto_compose.py | Raggruppare problemi minori in P2/P3 | Nessuna nota |

---

## Codici gate e sync S/O

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| COD-01 | Gate s_attuale con evidenza in sintomi | Codici & VAS tipo attuale | Voce attuale richiede evidenza in descrizione_sintomi (s_attuale), non solo storia_clinica | core/codici_sync_soap_s_o.py | Rigettare/spostare a pregresso se solo in storia | Gate logic fixato; chip label UI può lagare fino a sync/pulisci manuale |
| COD-02 | Evidenza S sintomi + O ammessi per attuali | Sync codici-SOAP | _evidenza_in_sintomi_attuali o _evidenza_in_objective per mantenere tipo attuale | core/codici_sync_soap_s_o.py | Allineare testo codice a sezione SOAP corretta | Nessuna nota |
| COD-03 | Baseline solo da storia_clinica | Codici pregresso/P2 | _evidenza_in_storia_baseline: match su storia + regole regione | core/codici_sync_soap_s_o.py; core/codici_anamnesi_baseline.py | Integra baseline da storia se mancante | Chip label pregresso lag dopo edit storia_clinica |
| COD-04 | pulisci_e_allinea_codici_con_soap_s_o | Post-import/sync codici | Pulizia voci senza evidenza; riallinea tipo e motivazione | core/codici_sync_soap_s_o.py | Eseguire prima di validazione codici | Codici orphan (problema_n dangling) dopo rimozione P1 in Assessment |
| COD-05 | Messaggio regola S/O prima codici | UI operatore | messaggio_regola_so_prima_codici spiega ambito s_attuale vs baseline | core/codici_sync_soap_s_o.py | Mostrato quando voce non allineata | Nessuna nota |
| COD-06 | ICD da S/anamnesi; ICF da O/DS | Prompt + sync | Attribuzione codici: sintomi paziente → ICD; reperti funzionali O/DS → ICF | core/soap_browser_compito.py; docs/REGOLE_SOAP_E_SEZIONI_EVOLUTIVE.md | Non codificare osservazioni tecniche senza diagnosi | Mismatch distretto ICD calcagno↔Modulo Scapolo-Palmare (LIM-11) |
| COD-07 | Hallux solo reperto O | Edge case sync | _voce_hallux_solo_reperto_o: codice alluce solo se evidenza O, non S sola | core/codici_sync_soap_s_o.py | Spostare in ICF/O se reperto palpatorio | Nessuna nota |
| COD-08 | Defer ICD batch (default) | Config produzione | ANETOMY_DEFER_AI_ICD: suggerimenti da completare in Codici & VAS | core/config.py | Operatore conferma codici prima validazione | Nessuna nota |
| COD-09 | Anti-ridondanza problemi-codici | Assessment + codici | Descrizione completa in problemi_clinici; codici collegati via problema_n | docs/REGOLE_SOAP_E_SEZIONI_EVOLUTIVE.md | No duplicazione narrativa in ogni codice | Ridondanza narrativa codici-problemi residua su output LLM |
| COD-10 | Gate P1 multi-dominio da S | Path Codici→PDF post-map | Ogni dominio in descrizione_sintomi → ≥1 P1 Attuale (condizione+distretto+lato; ICD null ok); inventario corpus-general | core/codici_coerenza_clinica.py (`integra_motivi_p1_da_subjective`) | Verificare gap con sync S→Codici; non solo cervicale/vestibolare | Fallback lead alieno non deve più bloccare piede/mano |
| COD-11 | Micro-agente ICD P1/P2 (opzionale) | Gap senza codice / ambigui | Propone ICD con evidenza; veto sede/lemma; non riscrive S/O | core/codici_p1_icd_agente.py | `ANETOMY_P1_ICD_AGENT=1` o `=auto`; default off | Distinto da OMS_SELECTION_AGENT |

---

## Privacy

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| PRIV-01 | Scrub post-LLM su SOAP e Step1 | Tutte le pipeline | scrub_soap_privacy_inplace / scrub_step1_parsed_privacy dopo generazione AI | core/privacy_llm_output_scrub.py | Grezzo già anonimizzato in ingresso; scrub = difesa in profondità | Nessuna nota |
| PRIV-02 | Anonymizer nomi noti e pattern | Ingresso e scrub | privacy_anonymizer + _scrub_known_and_common_names su output | core/privacy_anonymizer.py; core/privacy_llm_output_scrub.py | Aggiornare known_names da anagrafica de-identificata | Falso positivo raro su parole italiane capitalizzate (toponimi, termini comuni) |
| PRIV-03 | Scrub «Paziente Nome» e nameish | Testo clinico | Pattern nome proprio e «paziente <Nome>» → placeholder | core/privacy_llm_output_scrub.py | text_has_privacy_leak per QA pre-export | Stesso falso positivo su capitalizzazioni cliniche/toponimi non in whitelist |
| PRIV-04 | Export PDF sanitizzato | Export SOAP PDF | soap_export_sanitize + pulisci_storia_clinica_per_export | core/soap_export_sanitize.py; core/anamnesi_master_core.py | Verificare PDF prima invio FSE | PDF tronca «Altri Sintomi» su testi lunghi; drift vs JSON SOAP (LIM-14) |
| PRIV-05 | Privacy by Design versione informativa | Config app | Config.PRIVACY_INFORMATIVE_VERSION tracciata per conformità GDPR | core/config.py | Allineare export paziente a versione informativa corrente | Nessuna nota |

---

## MAX_TOKENS e gestione troncamento

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| TOK-01 | Budget output adattivo (browser) | browser_grezzo | browser_max_output_tokens_for_body_chars: cap scala con lunghezza grezzo | services/gemini_service.py; core/soap_browser_path.py | Input >20k char → hard_cap immediato; >~35–40k char (es. 153) rischio MAX_TOKENS persistente | Dopo fail-fast: max 2 call; non aspettare bump chain |
| TOK-02 | Fail-fast retry MAX_TOKENS (max 2 call, lean) | browser_grezzo | Prima chiamata + al più 1 retry. Se S usabile: skip o retry lean S+O (no secondo monolith ICD). Meta: `fail_fast_max_tokens`, `llm_calls`, `map_so_incomplete`, `lean_path`, `duration_ms` | services/gemini_service.py; core/soap_browser_path.py | Grezzi >20k char: rischio MAX_TOKENS; atteso ≤2 call, preferibilmente 1 se S+O ok; log `PHASE_TIMING fase=gemini/post/persist` | Lezione 153 (4× hang) + 194 (~3.3 min flash 2× monolith): lean/skip + default lite |
| TOK-03 | Hard-cap DS + abort map solo-S | browser_grezzo post-map / accept | `SOAP_BROWSER_DS_HARD_CAP_CHARS` (default 6000) clampa descrizione_sintomi dump; map con S e O vuoto → errore (non successo silenzioso) | core/soap_browser_path.py; services/gemini_service.py | Se SOAP fallisce per map incompleto: rianalizzare o ridurre grezzo; verificare banner truncated | Clamp non spezza Approccio A sotto soglia |
| TOK-04 | ICD supplement skip su browser | Post-SOAP browser | Skip seconda chiamata ICD se browser path e ICD_SUPPLEMENT=0 | services/gemini_service.py | Seed metriche ICD da grezzo se vuoto | Nessuna nota |
| TOK-05 | Banner troncamento salvaged | UI post-analisi | collect_browser_grezzo_warnings: se S/O completi malgrado troncamento → banner demoted salvaged | core/soap_pipeline_warnings.py | Operatore: verificare codici/Plan se banner bestof_truncated | Banner salvaged può mascherare codici/Plan incompleti |
| TOK-06 | Step1 fail-fast MAX_TOKENS (lean) | Path Step1-first (non browser default) | STEP1_FAIL_FAST_ON_MAX_TOKENS: 1 sola chiamata LLM inventario; enrich deterministico post-fail | tests/test_step1_max_tokens_fail_fast.py; core/step1_lean_path.py | Non retry monolith 8k→12k su inventario | Nessuna nota |
| TOK-07 | Lean compact ≠ spegnere Pipeline B | Architettura token | Fail-fast inventario non disabilita Pipeline B né checklist completezza S (path non-browser) | .cursor/rules/soap-s-completezza.mdc | Separare tuning Step1 da qualità S finale | Nessuna nota |
| TOK-08 | Meta finish_reason per banner | Diagnostica | _last_browser_grezzo_meta: finish_reason, truncated, out_tokens per UI/log | services/gemini_service.py | MAX_TOKENS ≠ errore connessione | Nessuna nota |

---

## Tipo seduta e routing

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| SED-01 | §6 browser solo follow_up_stesso_motivo | Prompt browser evolutiva | BROWSER_RULE_6_FOLLOWUP solo se tipo in follow_up_stesso_motivo/continuita_trattamento | core/soap_browser_path.py | Altri tipi: hint evolutivo separato, no §6 | Nessuna nota |
| SED-02 | nuova_valutazione → evolutiva tipizzata | Router analisi | Non browser NEW blank slate: modalita evolutiva + segregazione rientro + hint profilo | core/analisi_tipo_seduta_router.py | Motivo oggi in S; storia in anamnesi | Nessuna nota |
| SED-03 | Riapertura segregazione APR/S/A | nuova_valutazione; riattivazione | applica_segregazione_riapertura_su_soap: S pulita, APR stabile, A senza spillover N-1 | core/s_riapertura_segregation.py | Test: test_riapertura_segregation.py | Spillover N-1 residuo su casi edge (vedi S-08) |
| SED-04 | inquadramento = path browser intatto | Primo accesso / NEW | Solo INQUADRAMENTO usa browser_grezzo standard senza forzare evolutiva tipizzata | core/analisi_tipo_seduta_router.py | Non misclassificare follow-up come inquadramento | Follow-up classificato inquadramento per errore operatore → SOAP non evolutiva |
| SED-05 | manutenzione_preventiva SOAP lean | Profilo seduta | S solo novità oggi; baseline in storia; hint system dedicato | core/analisi_tipo_seduta_router.py | No re-inventario prima visita | Nessuna nota |
| SED-06 | riattivazione_da_manutenzione | Profilo seduta | Confronto con prior manutenzione; path evolutiva + segregazione riapertura | core/analisi_tipo_seduta_router.py; core/s_riapertura_segregation.py | Verificare _era_in_manutenzione su prior | Nessuna nota |
| SED-07 | LEGACY_BY_COUNT fallback | Colloquio senza tipo UI | Se tipo seduta assente → comportamento storico da n. sedute analizzate | core/analisi_tipo_seduta_router.py | Impostare tipo seduta in UI per comportamento deterministico | Comportamento imprevedibile se tipo seduta non confermato in UI |
| SED-08 | 5 tipi seduta UI canonici | UI profilo analisi | inquadramento | follow_up_stesso_motivo | manutenzione_preventiva | riattivazione_da_manutenzione | nuova_valutazione | core/seduta_percorso_clinico.py; ui/profilo_conferma_analisi.py | Operatore deve confermare profilo pre-analisi | Profilo non confermato → routing errato e prompt hint assente |

---

## Validazione e FSE

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| VAL-01 | Flag validazione singola validato_da_user_id | Analisi SOAP; DB | Una analisi validata quando validato_da_user_id valorizzato | models/analisi.py; ui/dashboard.py | Validazione esplicita operatore | Validazione non blocca export PDF né accodamento FSE |
| VAL-02 | Reset validazione su modifica SOAP/codici | Persist analisi | Edit SOAP o codici → validato_da_user_id = NULL + banner UI | models/analisi.py; ui/dashboard.py | Ri-validare dopo ogni modifica sostanziale | Nessuna nota |
| VAL-03 | Metadati FSE persistiti su scheda | UI dashboard SOAP | Tipo documento, setting, date → salvati su analisi prima export | ui/dashboard.py | Compilare expander «Metadati per invio FSE» | Edit metadati FSE non rigenera PDF automaticamente |
| VAL-04 | Invio coda Anagrafica (non invio automatico FSE) | UI → App Anagrafica | Genera PDF + metadati → DB Anagrafica; invio fascicolo resta manuale in App Anagrafica | ui/dashboard.py; docs/GUIDA_TS_E_FSE_ANAGRAFICA.md | Aprire App Anagrafica → Sistema FSE per firma/invio | SOAP non FSE-ready senza revisione umana obbligatoria (LIM-15) |
| VAL-05 | Gate colloquio readiness | Pre-analisi | colloquio_readiness verifica prerequisiti (grezzo, consenso, profilo) | core/colloquio_readiness.py | Risolvere blocker in UI prima di analizzare | Readiness non verifica completezza S post-analisi |

---

## Norme narrative condivise

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| NARR-01 | Italiano clinico leggibile | Tutte le sezioni | Frasi complete; no glue ASR; no dialogo verbatim in A | docs/SOAP_PROFILI_REGOLE.md; core/clinical_text_orthography.py | Scrub NARR post-Gemini | Scrub NARR saltato con POST_GEMINI_LIGHT; glue ASR residuo |
| NARR-02 | Attribuzione ATTR-01 | S/O/A/P | Paziente→S; terapista seduta→O; giudizio→A; indicazioni→P | docs/SOAP_PROFILI_REGOLE.md | Post-process vince su Gemini se discordante | Attribuzione errata residua su output LLM senza full polish |
| NARR-03 | Piano P-01 solo esplicito | Plan | Vietato inventare sedute, esami, follow-up non detti | docs/SOAP_PROFILI_REGOLE.md | Vuoto o «da definire» se assente | Plan inventato occasionalmente se troncamento o LLM overreach |
| NARR-04 | Sede anatomica struttura+lato | S/O | Vietato «zona/parte dx/sx» senza nominare struttura | docs/SOAP_PROFILI_REGOLE.md; core/soap_s_organizzazione.py | Espandere con anatomia esplicita | «Parte destra/sinistra» senza struttura ancora presente in output grezzo |

---

## Limiti noti / non coperti

| ID | Norma / regola | Dove si applica | Come funziona | File / modulo principale | Note operatore | Problematiche note |
|---|---|---|---|---|---|---|
| LIM-01 | Tre sistemi modalità non unificati | Architettura | UI intelligente/evolutiva, Step1 primo/evolutiva, soap_build archetype — profile_id unico non ancora unificato | docs/SOAP_PROFILI_REGOLE.md §7 | Citare profile_id quando si modifica prompt | Issue strutturale aperto; regressioni cross-path frequenti |
| LIM-02 | Completezza narrative LLM-dependent su browser | S browser_grezzo | Post-process non riscrive prosa S locked: nuance onset/ADL oltre regex può mancare se COMPITO fallisce | core/s_prosa_lock.py; .cursor/rules/soap-s-completezza.mdc | Retry COMPITO o edit operatore | Issue attiva: S al 100% richiede review umana su molti colloqui |
| LIM-03 | Step1-first vs browser drift documentale | Doc vs runtime | Regola workspace Step1-first; produzione default browser skip Step1 | .cursor/rules/soap-s-completezza.mdc; core/config.py | Audit per-path quando si cambia default env | Drift attivo tra .cursor rule e runtime default |
| LIM-04 | Prompt Gemini non ancora allineati a SOAP_PROFILI_REGOLE | Prompt | Drift possibile tra prompt legacy e matrice §4 profili | docs/SOAP_PROFILI_REGOLE.md §7 | Post-process deterministico come rete sicurezza | Issue attiva; profili FU_LIVE/PV_LIVE parzialmente coperti |
| LIM-05 | Onset/ADL/nuance oltre marker regex | S estrazione | Copertura piena può richiedere LLM in estrazione; post-process copre inventario/lateralità/APR/HPI attestati | .cursor/rules/soap-s-completezza.mdc | Non pretendere 100% solo regex su browser | Nuance narrative spesso assenti su browser locked |
| LIM-06 | LEGACY_FORCE_EVOLUTIVA ramo intelligente raro | Pipeline legacy | Con ANETOMY_LEGACY_FORCE_EVOLUTIVA=1 prima visita sotto evolutiva | core/config.py | Comportamento follow-up vs prima visita da verificare per path | Ramo raro; comportamento imprevedibile |
| LIM-07 | SEDUTA_LIVE soap_build poco raggiungibile | soap_build v2 | Archetype live seduta non in produzione mainstream | docs/SOAP_PROFILI_REGOLE.md | Usare profili PV_LIVE/FU_LIVE documentati | Non usato in produzione |
| LIM-08 | ICD vuoti post-troncamento best-effort | Codici browser | Carry-forward/seed da grezzo; operatore completa in Codici & VAS | services/gemini_service.py | Banner bestof_truncated → controllo manuale codici | Issue attiva su colloqui lunghi |
| LIM-09 | Mash polso/mano vs piede — fix parziale | O; DS; distretto mapping | distretto_da_master corregge titolo se marker piede nel corpo; casi ASR complessi residui | core/distretto_da_master.py; tests/test_distretto_da_master.py | Verificare bullet Distretto: dopo analisi | Issue parzialmente fixata; mash «mano… dito del piede» ancora possibile (O-04) |
| LIM-10 | Test posizione «mano sulla spalla» vs reperto | O; S; lateralità | Istruzione posizionale terapista confusa con sintomo paziente o lateralità esame | tests/test_o_skip_lean_completeness.py; tests/test_lateralita_segnale_incerta.py | Distinguere comando test da dolore paziente | Issue attiva: finisce in S, O o lateralità errata |
| LIM-11 | ICD distretto mismatch calcagno/scapolo | Codici; DS mapping | Calcagno/podalico mappato su Modulo Scapolo-Palmare o viceversa | core/ds_da_note_esame.py; core/codici_pdf_distretto.py | Verificare distretto su chip codice | Issue attiva su sedute piede/calcagno con ASR ambiguo |
| LIM-12 | Placeholder «Prima visita» in A su follow-up | Assessment; evolutiva | Stub «Prima visita: filoni clinici da confermare…» compare su follow-up con materiale S+O | core/soap_pipeline_ec/compile_assessment.py; services/gemini_service.py | Riscrivere sintesi_interpretativa se stub | Issue attiva su output LLM evolutivo |
| LIM-13 | Red flag intestino — falso positivo | Red flags; anamnesi | Riferimenti anamnestici intestinali/storici triggerano red flag acuto | features/red_flags.py | Verificare contesto pregresso vs acuto | Falso positivo su «in passato», «pregresso» non sempre esclusi |
| LIM-14 | Drift PDF vs JSON SOAP | Export PDF; UI | Layout PDF tronca sezioni (Altri Sintomi) o differisce da JSON persistito | core/soap_export_sanitize.py; ui/dashboard.py | Confrontare PDF con dashboard prima FSE | Issue attiva; export PDF non rispecchia sempre il JSON persistito |
| LIM-15 | SOAP non FSE-ready senza review umana | Validazione; FSE; export | Nessun gate automatico blocca invio se S/O/A/P incompleti o codici orphan | ui/dashboard.py; docs/GUIDA_TS_E_FSE_ANAGRAFICA.md | Review obbligatoria pre-accodamento FSE | Issue strutturale: validazione ≠ readiness FSE |
| LIM-16 | Qualità audio non corregge bug strutturali | ASR; pipeline | Miglior ASR riduce errori trascrizione ma non fix split APR, lock browser, codici orphan | — | Non attribuire a ASR problemi di post-process | Issue di percezione: audio buono ≠ SOAP corretta |
| LIM-17 | Lateralità «(lato?)» con lato attestato | S; APR; lateralità | Placeholder incerto quando grezzo ha marker lato ma finestra ASR non catturata | core/lateralita_chiarimenti_anamnesi.py; tests/test_lateralita_segnale_incerta.py | Verificare grezzo vs bullet APR/S | Issue attiva; correlata S-05 |
| LIM-18 | Codici orphan e chip P2 errati post-edit A | Codici; Assessment | Rimozione P1 lascia codici dangling; chip P2 tipo=pregresso errato (seduta 406) | core/codici_sync_soap_s_o.py; core/soap_ap_tile_edit.py | Eseguire pulisci_e_allinea dopo edit Assessment | Issue attiva; richiede sync manuale codici |

---

## Note di utilizzo

1. **Priorità in caso di conflitto:** post-process deterministico e regole di questo documento vincono sull'output LLM grezzo (`docs/SOAP_PROFILI_REGOLE.md` §6).
2. **Percorso produzione:** default `browser_grezzo` (Step1 skip, Pipeline B off). La regola workspace `.cursor/rules/soap-s-completezza.mdc` resta canonica per **qualità S** e per il path Step1-first quando attivo.
3. **Problematiche note:** `—` o `Nessuna nota` = comportamento stabile in test; altrimenti gap/bug da sedute reali. Le righe LIM-* aggregano limiti strutturali; le righe per-norma rimandano a LIM-* quando rilevante.
4. **Aggiornamento:** ogni modifica a prompt, scrub, gate o fix bug deve aggiornare la riga corrispondente (norma + problematiche) in questo file e nel CSV.
