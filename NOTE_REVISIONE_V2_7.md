# aNETomy — note di revisione privacy/GDPR v2.7

## Decisioni recepite

- Denominazione aggiornata in **Associazione The Anatomical Network**.
- La Web Speech generica del browser non è il modello autorizzato per dati clinici reali.
- Nuova funzione prevista: **Dettatura facoltativa della nota clinica**, scelta dal singolo utente e soggetta a quota mensile aggiuntiva.
- La funzione assiste l’operatore nella compilazione del campo testuale; non registra né trascrive continuativamente il colloquio del paziente.
- Fornitore previsto: Google Cloud Speech-to-Text mediante progetto centralizzato dell’Associazione, CDPA, configurazione UE e data logging disattivato.
- Microfono solo push-to-talk, segmenti brevi, divieto di pronunciare identificativi e nessuna conservazione audio da parte di aNETomy.
- Il testo restituito è anonimizzato localmente da aNETomy prima della visualizzazione, della persistenza e dell’eventuale invio a Gemini.
- Digitazione e incolla restano sempre disponibili.

## Gate obbligatorio prima dell’attivazione

La funzione deve rimanere disabilitata sui dati reali finché non risultino completati e documentati:

1. account e progetto Google Cloud correttamente intestati;
2. CDPA e SCC applicabili archiviati;
3. endpoint/recognizer UE verificato nel codice;
4. data logging e programmi facoltativi di miglioramento disattivati;
5. service account con privilegi minimi e credenziali solo backend;
6. accordi Art. 28 e registro Art. 30 aggiornati secondo i ruoli effettivi;
7. DPIA compilata, approvata e firmata;
8. informativa con dati reali del titolare e del fornitore;
9. rimozione o disabilitazione dei percorsi `webkitSpeechRecognition`;
10. test di push-to-talk, timeout, assenza di file audio e contenuti clinici nei log;
11. test dell’anonimizzazione prima di visualizzazione, persistenza e Gemini;
12. allineamento di `Config.VERSIONE_INFORMATIVA_PRIVACY` alla versione 2.7 e gestione della nuova presa visione/consenso ove richiesta.

## Campi non compilabili senza decisioni o evidenze esterne

Restano intenzionalmente da compilare: dati fiscali e contatti del titolare, attribuzione definitiva dei ruoli per uso clinico e ricerca, estremi del Comitato Etico, riferimenti contrattuali Google, endpoint effettivo, conservazione del prodotto Gemini utilizzato, nominativi e firme della DPIA.

Il pacchetto non costituisce da solo un parere legale né dimostra l’avvenuta implementazione tecnica: contiene testi aggiornati e un gate verificabile per il rilascio.
