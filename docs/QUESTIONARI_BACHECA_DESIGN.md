# Questionari in Bacheca – Design dettagliato

## 1. Obiettivo

- **Operatore**: creare questionari (template con domande), assegnarli a uno o più pazienti; vedere quando sono stati compilati e le risposte.
- **Paziente**: in portale, sezione Bacheca, vedere oltre ai messaggi anche i **questionari da compilare**; aprire uno, rispondere alle domande, inviare.

---

## 2. Schema database (DB Clinica)

Tutto nel DB clinica (`anetomy_database.db`), stesso contesto di `portale_bacheca`.

### 2.1 `portale_questionari` (template)

| Campo | Tipo | Descrizione |
|-------|------|-------------|
| id | INTEGER PK | |
| titolo | TEXT | Es. "Questionario pre-visita" |
| descrizione | TEXT | Opzionale, istruzioni per il paziente |
| creato_da | INTEGER | user_id operatore |
| data_creazione | TIMESTAMP | |
| attivo | INTEGER | 1 = visibile per assegnazioni |

### 2.2 `portale_questionari_domande`

| Campo | Tipo | Descrizione |
|-------|------|-------------|
| id | INTEGER PK | |
| questionario_id | INTEGER FK | → portale_questionari.id |
| ordine | INTEGER | 1, 2, 3... per ordinare le domande |
| testo_domanda | TEXT | "Quanto è forte il dolore (1-5)?" |
| tipo_risposta | TEXT | `testo_libero`, `scelta_singola`, `scelta_multipla`, `scala_1_5`, `si_no` |
| opzioni | TEXT | JSON solo per scelta_singola/multipla, es. `["Opzione A","Opzione B"]` |

### 2.3 `portale_questionari_assegnati`

| Campo | Tipo | Descrizione |
|-------|------|-------------|
| id | INTEGER PK | |
| questionario_id | INTEGER FK | → portale_questionari.id |
| codice_paziente | TEXT | P-XXXXXX |
| assegnato_da | INTEGER | user_id |
| data_assegnazione | TIMESTAMP | |
| scadenza | DATE | Opzionale |
| stato | TEXT | `da_compilare` \| `compilato` |
| data_compilazione | TIMESTAMP | Compilato quando |

### 2.4 `portale_questionari_risposte`

| Campo | Tipo | Descrizione |
|-------|------|-------------|
| id | INTEGER PK | |
| assegnazione_id | INTEGER FK | → portale_questionari_assegnati.id |
| domanda_id | INTEGER FK | → portale_questionari_domande.id |
| valore | TEXT | Risposta (testo, o JSON per multipla) |
| data_invio | TIMESTAMP | |

---

## 3. Flusso operatore (App Clinica)

### 3.1 Dove si trova

- **Dashboard paziente**: sotto "Bacheca paziente", nuova sezione **"Questionari"**:
  - **Crea questionario** (expander): titolo, descrizione, aggiungi domande (testo + tipo; per scelta singola/multipla: opzioni separate da virgola o riga). Salva → crea template.
  - **Assegna a questo paziente**: select del questionario (solo attivi), eventuale data scadenza → crea record in `portale_questionari_assegnati` con stato `da_compilare`.
  - **Questionari assegnati a questo paziente**: tabella (questionario, data assegnazione, stato, data compilazione); se compilato, link/expander "Vedi risposte".

- **Gestione template**: si può fare tutto dalla dashboard paziente (crea + assegna); opzionale in futuro una pagina "Gestione questionari" con elenco di tutti i template e assegnazioni di massa.

### 3.2 Creazione questionario (form)

1. Titolo (obbligatorio).
2. Descrizione (opzionale).
3. Domande: per ciascuna:
   - Testo domanda
   - Tipo: Testo libero | Sì/No | Scala 1-5 | Scelta singola | Scelta multipla
   - Se Scelta singola/multipla: campo "Opzioni" (una per riga o separate da virgola)
4. Pulsante "Aggiungi altra domanda" (dinamico in Streamlit).
5. "Salva questionario" → INSERT in `portale_questionari` + INSERT in `portale_questionari_domande`.

### 3.3 Assegnazione

- Select: elenco questionari attivi.
- Data scadenza (opzionale).
- "Assegna a [Nome paziente]" → INSERT in `portale_questionari_assegnati` (questionario_id, codice_paziente, stato=da_compilare).

---

## 4. Flusso paziente (Portale – Bacheca)

### 4.1 Vista Bacheca (aggiornata)

- **Messaggi**: come oggi (titolo, data, testo).
- **Questionari da compilare**: elenco delle assegnazioni con stato `da_compilare` (e eventualmente non scadute). Per ciascuna: titolo questionario, data assegnazione, pulsante/link "Compila".
- Clic su "Compila" → **vista compilazione**: titolo, descrizione, lista domande con input in base a `tipo_risposta`:
  - `testo_libero` → `st.text_area` o `st.text_input`
  - `si_no` → `st.radio("Sì", "No")`
  - `scala_1_5` → `st.slider(1, 5)` o radio 1–5
  - `scelta_singola` → `st.radio` con opzioni da JSON
  - `scelta_multipla` → `st.multiselect` con opzioni da JSON
- Pulsante "Invia risposte" → INSERT in `portale_questionari_risposte` (una riga per domanda), UPDATE `portale_questionari_assegnati` set stato=compilato, data_compilazione=now(). Poi messaggio di conferma e ritorno alla lista bacheca.

### 4.2 URL / vista portale

- `vista=bacheca` → mostra messaggi + questionari da compilare.
- `vista=questionario_compila&assegnazione_id=123` → form compilazione per quell’assegnazione (solo se il codice paziente in sessione coincide e stato è da_compilare).

---

## 5. Riepilogo file da toccare

| Cosa | File |
|------|------|
| Tabelle + init | `models/pazienti.py` (o nuovo `models/questionari_portale.py`) |
| Metodi CRUD questionari, assegnazioni, risposte | Modello questionari / estensione PazienteModel |
| Bridge portale | `services/anagrafica_bridge.py`: get_questionari_da_compilare, get_domande_questionario, salva_risposte_questionario |
| UI operatore (crea, assegna, vedi risposte) | `app.py` (dashboard paziente) o `ui/dashboard.py` |
| UI portale bacheca + compilazione | `ui/pages_anagrafica.py`: vista bacheca con blocco questionari, vista questionario_compila |

---

## 6. Tipi risposta supportati (prima versione)

- **testo_libero**: campo testo lungo (textarea).
- **si_no**: Sì / No.
- **scala_1_5**: valore da 1 a 5 (slider o pulsanti).
- **scelta_singola**: una sola opzione da lista (radio).
- **scelta_multipla**: più opzioni (checkbox o multiselect).

Opzioni per scelta_singola e scelta_multipla salvate in `portale_questionari_domande.opzioni` come JSON array di stringhe.
