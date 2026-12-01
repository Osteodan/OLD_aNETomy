# Coerenza documentazione privacy ↔ codice (aNETomy)

**Scopo:** tracciare dove il **Manuale / Guida** trovano riscontro nel **codice** e segnalare eccezioni note. Aggiornare questo file quando cambiano affermazioni di compliance o il flusso software.

**Ultimo allineamento documentale:** settembre 2026 (Manuale **v2.7**: dettatura facoltativa della nota clinica §22.4.3; informativa v2.7). La funzione Google Cloud Speech-to-Text UE è un requisito di progetto e non deve essere dichiarata operativa finché i test sotto non risultino superati.

---

## 1. Consenso GDPR prima dell’AI (Fase 2)

| Affermazione documentale | Implementazione | Note |
|--------------------------|-----------------|------|
| Blocco analisi SOAP/Gemini senza consenso valido (Fase 2) | `services/gemini_service.py` (`analizza_con_gemini_intelligente`, `analizza_con_gemini_evolutivo`): `ConsentManager.verifica_consenso_ai` + `Config.VERSIONE_INFORMATIVA_PRIVACY` | Fase letta da `AuthManager.get_user_fase_progetto` per **tutti** i ruoli |
| Stesso gate in UI «salva + analizza» | `reingegnerizzazione_v2/ui/analysis_prechecks.py` | |
| Estrazione AI da immagini (ematochimici / referti) | `ui/dashboard.py` → `assert_gemini_consent_ui` prima di `genai.configure` | Richiede `paziente_id` in Fase 2 |
| Flag + tabella consensi | `models/pazienti.py` (`_ensure_consensi_pazienti_per_ai`), `core/privacy_anonymizer.py` (`ConsentManager`) | |
| Checkbox consenso prima salvataggio clinico | `ui/pages.py` (Fase 2, tutti i ruoli) | |
| Versione informativa | `core/config.py` → `VERSIONE_INFORMATIVA_PRIVACY` | Allineare al PDF consegnato (cfr. `docs/SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md`) |
| SOP-003 — validazione dati estratti (post-persistenza) | Dopo estrazione Gemini da **Nuovo Colloquio** (`ui/pages.py`, `launchers/pages.py`): `_persisti_analisi_post_ai_e_finalizza` → `salva_analisi_colloquio` **subito** (form **Salva e analizza**, tab **Storico**, aggiorna e analizza). Checkbox e traccia `validato_da_user_id` / `data_validazione` in **`ui/dashboard.py`** → `_mostra_validazione_analisi` | Nessun gate pre-DB in Nuovo Colloquio; human-in-the-loop sulla **dashboard** |
| Comunicazione ruolo IA (ETL, non decisore) | Tutorial home `launchers/pages.py` / `ui/pages.py` (card «Analizzare valutazioni SOAP») | Allineato a **Manuale §19.0–19.3**; stesso flusso persistenza + SOP-003 dashboard nei due moduli |

**Eccezioni / attenzioni**

- **`launchers/pages.py`:** duplicato di supporto; **stesso percorso** di `ui/pages.py` (persistenza analisi post-ETL, validazione cartella in dashboard). L’installazione standard resta `app.py` → `ui.pages` — se modificate il flusso in uno, aggiornate l’altro.
- **`services/who_service.py`**: traduzione termini con Gemini **senza** `paziente_id` — solo stringhe generiche da dizionario/query; non tratta dossier clinico. Se in futuro collegaste query a dati identificativi, rieseguire valutazione e gate.
- **Script CLI** (`tools/batch_analizza_colloqui_paziente.py`, ecc.): possono bypassare UI; uso solo in ambienti controllati; non sostenere in audit «solo ciò che lo script fa in produzione» senza policy scritta.

---

## 2. API Key (BYOK) e separazione dal contenuto clinico

| Affermazione | Implementazione | Note |
|--------------|-----------------|------|
| Chiave memorizzata in modo sicuro sul profilo | `core/auth.py` → `salva_api_key_utente` / `get_api_key_utente` con `CryptoManager` (Fernet) | Non è base64 in chiaro per i record nuovi |
| Chiave **non** è il campo `analisi_soap` / JSON clinico | `models/analisi.py` — risposta in `analisi_soap`, `codici_icd`; percorso principale `salva_analisi_colloquio` senza includere la secret key | Colonna legacy `api_key_hash` può esistere per percorsi `salva_analisi` / batch: deve contenere solo **etichetta o hash**, mai la chiave in chiaro |

---

## 3. Anonimizzazione prima dell’invio a Gemini (SOAP / testo)

| Affermazione | Implementazione | Note |
|--------------|-----------------|------|
| PrivacyAnonymizer prima della chiamata | `services/gemini_service.py` (dopo gate consenso), `models/colloqui.py` | |
| Vision (immagini) | Prompt vieta PII; **non** passa dal PrivacyAnonymizer testuale — il rischio è mitigato da prompt + filtri post-risposta in `dashboard.py` | Documentare come «de-identificazione per prompt + post-filter», non come anonimizzazione algoritmica PII su immagine |

---

## 4. Audit log API (senza contenuto clinico)

| Affermazione | Implementazione | Note |
|--------------|-----------------|------|
| Tabella `audit_log_api` con token/costi, senza testo colloquio | `core/privacy_anonymizer.py` → `AuditLogger.log_api_call` | Campo `errori` è JSON di messaggi errore: in teoria potrebbe contenere frammenti se l’API restituisce testo sensibile in errore — rischio residuo basso |

---

## 5. Residenza dati / endpoint UE

| Affermazione | Implementazione | Note |
|--------------|-----------------|------|
| Manuale §26.2: **non** c’è enforcement codice dell’endpoint EU | `services/gemini_service.py` usa `genai.configure(api_key=...)` senza forzatura endpoint | Coerente con la documentazione che dice che la conformità EU dipende dalla **Console Google** del titolare |

---

## 6. Ruoli admin (Fase 2)

| Affermazione | Implementazione | Note |
|--------------|-----------------|------|
| Consenso pre-AI anche per admin | `gemini_service`, `pages`, `pazienti`, `dashboard` + gate centralizzato | Admin in **Fase 1** non richiede consenso (sandbox) |

---

## 7. Verifica «100%+» sul repo (cosa è automatizzabile)

| Controllo | Stato | Come |
|-----------|--------|------|
| Elenco esaustivo dei file applicativi che chiamano `genai.configure` / `GenerativeModel(` | **OK** (aprile 2026) | `python tools/verify_privacy_external_ai_inventory.py` — esce con codice 0 se nessun nuovo `.py` (fuori `venv/`, `.git/`, `tools/`) introduce chiamate non in allowlist. La cartella `tools/` è esclusa dalla scansione: gli script devono delegare a `services/` (cfr. §1 eccezione CLI). |
| Consenso runtime, anonimizzazione, BYOK su DB reale | Non automatizzabile nel solo repo | Test manuali / staging, registro trattamenti, CE definitivo. |
| Residenza / processing location Google | Non nel codice | Console Google del titolare (cfr. §5). |

---

## 8. Dettatura facoltativa della nota clinica

| Requisito documentale | Evidenza tecnica richiesta prima dell’attivazione | Stato |
|-----------------------|--------------------------------------------------|-------|
| Nessuna Web Speech generica | rimozione/disabilitazione di `webkitSpeechRecognition` e dei relativi percorsi Smart/Clinica | **DA VERIFICARE** |
| Attivazione solo per utenti aderenti al servizio aggiuntivo | flag profilo/abbonamento controllato lato server; default disattivato | **DA IMPLEMENTARE** |
| Push-to-talk, segmenti brevi, nessun ascolto continuo | test UI, timeout, arresto su rilascio/errore/chiusura pagina | **DA IMPLEMENTARE** |
| Credenziali Google non esposte al client | service account e chiamate esclusivamente dal backend | **DA IMPLEMENTARE** |
| Progetto centralizzato Associazione The Anatomical Network, Speech-to-Text UE | verifica endpoint/recognizer UE e configurazione del progetto | **DA CONFIGURARE** |
| Data logging disattivato | evidenza Console e test/configurazione | **DA DOCUMENTARE** |
| Nessun audio conservato | assenza di file, object storage, payload nei log e backup; eliminazione buffer | **DA TESTARE** |
| Anonimizzazione prima di visualizzazione/persistenza/Gemini | test automatici e manuali con identificativi simulati | **DA IMPLEMENTARE/TESTARE** |
| Conferma operatore prima del salvataggio | stato bozza e comando esplicito | **DA IMPLEMENTARE** |
| Log tecnici senza contenuto clinico | audit di log applicativi, reverse proxy e error tracking | **DA TESTARE** |

**Regola di rilascio:** finché tutte le righe non risultano completate con evidenza, la dettatura deve restare disabilitata sui dati reali; digitazione e incolla rimangono disponibili.

---

## Manutenzione

Dopo ogni modifica a: `gemini_service.py`, `dashboard.py`, `who_service.py`, `privacy_anonymizer.py`, `auth.py`, `ConsentManager`, backend Speech-to-Text e componenti UI della dettatura, aggiornare questa matrice e il **Manuale §27.2**. Aggiungere test che impediscano la reintroduzione di `webkitSpeechRecognition` nei flussi clinici.
