# Mappatura: aree UI → chiamate AI (Gemini / Gemma)

Documento di riferimento per capire **dove** l’app invoca modelli Google (testo o visione) e **con quale logica**. Aggiornare questo file quando si aggiungono flussi o si cambiano i default.

**Principi**

- **Ruolo Gemini (non decisore):** funge da **ETL cognitivo** / interruttore di linguaggio: trasforma testo de-identificato in struttura (SOAP, liste codici, JSON). **Ipotesi probabilistiche** (es. diffusione PTF) e aggregazioni di rete sono calcolate da **algoritmi deterministici** in `models/anatomical_network.py` (e affini) su dati **dopo** validazione umana.
- **Human-in-the-loop (Nuovo Colloquio → dashboard):** dopo ogni estrazione riuscita, SOAP e codici vengono **salvati subito** in `analisi` (`_persisti_analisi_post_ai_e_finalizza` in `ui/pages.py` / `launchers/pages.py`). La revisione clinica e **SOP-003** avvengono dalla **dashboard paziente** (SOAP, ICD, **validazione cartella** con `validato_da_user_id` / `data_validazione` in `ui/dashboard.py`).
- **Analisi colloquio (SOAP)**: il modello è quello in `st.session_state['gemini_modello_analisi']`, con fallback da `Config.GEMINI_MODEL_DEFAULT` (default **`gemini-2.5-flash-lite`**, economia; override env) e lista ammessi in `core/gemini_model_prefs.py` (`resolve_modello_preferito`).
- **Traduzioni per WHO** e **Vision (referti)**: **primo tentativo** da `Config.GEMINI_MODEL_NON_SOAP_FIRST` (default `gemini-2.5-flash-lite`, economia; override env omonimo), poi fallback nella lista definita in `services/who_service.py` / `ui/dashboard.py`. **Non** passano dal selectbox del colloquio. La cache globale del client WHO (`_WHO_GEMINI_MODEL`) usa il primo modello che istanzia con successo fino al riavvio processo.

---

## Tabella principale (UI → tipo di chiamata)

| Area UI (Streamlit) | Azione utente | Tipo di chiamata | File / funzione principale | Modello / note |
|---------------------|---------------|------------------|----------------------------|----------------|
| **Nuovo Colloquio** (`PaginaNuovoColloquioUnificato`) | Salva e analizza con AI; tab Storico (Analizza / Analizza ora); colloquio caricato per analisi | **Testo** — SOAP completa (modalità intelligente o evolutiva) | `services/analysis_service.py` → `GeminiService.analizza_con_gemini_intelligente` / `analizza_con_gemini_evolutivo` | Selectbox **Modello AI** + `GEMINI_MODEL_DEFAULT`; persistenza immediata in `analisi` (`_persisti_analisi_post_ai_e_finalizza`); SOP-003 in dashboard |
| **Dashboard paziente** — **Codici & VAS** (2ª passata / verifica bozza) | Verifica sintomi–ICD mirata o su tutta la bozza | **Testo** — seconda chiamata Gemini su analisi già salvata | `reingegnerizzazione_v2/ui/verifica_icd_seconda_passata.py` → `analizza_colloquio_completo` con `focus_problema_n` / bozza | Modello da sessione dedicata; l’analisi è **già** in `analisi` (persistenza immediata da Nuovo Colloquio); questa passata è revisione/codifica aggiuntiva |
| **Dashboard paziente** — **Codici & VAS** / ricerca ICD-ICF | Ricerca termine verso WHO | **Testo** — traduzione IT→EN (`who_translate` in audit) poi **WHO API** | `services/who_service.py`: `search_icd11`, `search_icf`, `auto_coding` → `_translate_with_gemini` | Primo: `GEMINI_MODEL_NON_SOAP_FIRST`, poi fallback in `_get_gemini_model()` |
| **Dashboard paziente** — **Dati ematochimici** | Upload immagine/PDF pagina lab | **Vision** — estrazione JSON parametri | `ui/dashboard.py` (`_mostra_dati_ematochimici` / upload → `generate_content`); audit `vision_ematochimici` | Primo: `GEMINI_MODEL_NON_SOAP_FIRST`, poi lista Flash/Pro (vedi sorgente) |
| **Dashboard paziente** — **Referto radiologico** (upload) | Upload immagine referto | **Vision** — estrazione strutturata | `ui/dashboard.py`; audit `vision_referto_radiologico` | Come sopra |
| **Verifica compatibilità modello** | All’uso della prima analisi SOAP (o probe) | **Testo** — prompt minimo “OK” | `services/gemini_service.py` → `_get_compatible_model` | Catena di fallback se il preferito fallisce |
| **Statistiche / audit costi** (Gestione) | Consultazione log | Nessuna generazione | Lettura DB audit | Solo traccia consumi già avvenuti |

---

## Pipeline post-AI (non è un secondo LLM)

Flusso concettuale: **LN → Gemini (ETL) → JSON/strutture → persistenza in `analisi` → [validazione medico / SOP-003 in dashboard] → euristiche / WHO → algoritmi statistici deterministici** (ove applicabile; i moduli che richiedono convalida usano i flag su `analisi`).

Dopo la SOAP, **codifica ICD/ICF**: normalizzazione locale, MMS SQLite dove configurato, **WHO API** per risoluzione/verifica (`services/analysis_service.py`, `core/codifica_pipeline.py`). **Red flag** e **score complessità**: euristiche (`features/`, `AnalysisService`), non Gemini. **Diffusione in rete anatomica** (`simulate_ptf_diffusion`, dashboard): solo valori numerici strutturati già in piattaforma; nessun LLM nella fase di propagazione.

---

## Script e batch

| Contesto | Chiamata | File |
|----------|----------|------|
| Analisi batch colloqui da riga comando | Stessa `analizza_colloquio_completo` | `tools/batch_analizza_colloqui_paziente.py` |

---

## Funzioni “AI” dichiarate ma senza modello reale (placeholder)

| Nome | Comportamento attuale |
|------|------------------------|
| `GeminiService.genera_sintesi_evolutiva_paziente` | Risposta strutturata “in sviluppo” |
| `AnalysisService.genera_sintesi_evolutiva` | Chiama il metodo sopra |
| `PaginaDashboardPaziente._genera_sintesi_ai` | Dati mock |
| `ColloquioModel.genera_sintesi_automatica_incontro` | Sintesi testuale da scambi, senza Gemini |
| `AnalysisService.analizza_hrv_con_ai` / `analizza_tart_con_ai` | Placeholder valori fissi |
| `GeminiService._estrai_con_gemini_e_master` | Ritorna `[]` (stub) |

---

## Riferimenti rapidi file

- Config default modello: `core/config.py` (`GEMINI_MODEL_DEFAULT`)
- Lista modelli UI e legenda colloquio: `core/gemini_model_prefs.py`
- Orchestrazione analisi: `services/analysis_service.py`, `services/gemini_service.py`
- Traduzione WHO: `services/who_service.py`
- Vision dashboard: `ui/dashboard.py` (cerca `vision_ematochimici`, `vision_referto_radiologico`)
