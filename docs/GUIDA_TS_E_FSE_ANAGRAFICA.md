# Guida: Sistema TS (spese sanitarie) e Sistema FSE (Fascicolo sanitario elettronico)

Documento di riferimento per operatori che usano **App Anagrafica**. Non sostituisce normativa, circolari o indicazioni del commercialista / del fornitore del portale regionale.

---

## 1. Sistema TS — Spese sanitarie (730 precompilato)

### Scopo

Preparare **dati strutturati** sulle spese sanitarie già fatturate in app, in vista della trasmissione al **Sistema TS** (dati utilizzabili per il **730 precompilato** del cittadino). L’app **non** sostituisce il portale ufficiale di invio: si usa la **coda** e l’**export XML** secondo la procedura in vigore.

### Prerequisiti

- Fatture/ricevute **registrate nel registro** (sezione **Fatturazione**) con numero, data e importi corretti.
- **P.IVA dell’erogatore** compilata nel **profilo utente** (o in configurazione), necessaria per generare l’XML di export.

### Tab «Prepara da fatture»

| Voce | Uso pratico |
|------|-------------|
| **Data fattura** | Seleziona il **giorno** delle fatture da includere. Vengono elencate solo le fatture con `data_fattura` uguale a quella data, per i pazienti a cui hai accesso. |
| **Pagamento tracciato** | Indica se il pagamento rientra tra quelli **tracciabili** ai fini delle detrazioni (es. pagamenti elettronici identificabili). Valorizzazione richiesta dal tracciato. |
| **Opposizione paziente** | Attiva se il paziente si **oppone** alla trasmissione dei dati al Sistema TS (art. 3 D.M. 31/07/2015 e successive indicazioni). |
| **Tipo spesa (TS)** | Codice di **tipo spesa** previsto dal tracciato (es. **SR** per molte prestazioni sanitarie). La scelta dipende dalla **natura della prestazione** e dalla documentazione AdE/TS: in dubbio chiedi al commercialista. |
| **Natura IVA (se IVA 0)** | Con aliquota IVA zero, va indicata la **natura** (es. **N2.2** in regime forfettario). Deve essere coerente con fattura e regime. |
| **Dispositivo** | Numero **1–999** richiesto dal tracciato nel documento fiscale (riferimento a terminale / numerazione documento). |

Dopo aver impostato i campi, usa **Crea/aggiorna righe TS**: per ogni fattura del giorno viene creata (o aggiornata) una riga in coda. Se la riga esisteva già per quella fattura, si aggiornano i campi sopra senza duplicare il record.

### Tab «Coda invii TS»

- Visualizza lo **stato** di ogni riga (es. **DA_INVIARE**, **INVIATO**, **ERRORE**).
- Con righe **DA_INVIARE**, puoi **scaricare l’XML** per il caricamento sul canale previsto (validazione XSD opzionale).  
- Filtra per stato, limita le righe e, in export, puoi limitarti alle sole **DA_INVIARE**.

### Messaggio «Nessuna fattura trovata per la data selezionata»

Non ci sono fatture nel registro con quella **data** (o non per i pazienti visibili). Registra una fattura in **Fatturazione** o cambia data.

---

## 2. Sistema FSE — Fascicolo sanitario elettronico

### Scopo

La **coda FSE** raccoglie i **documenti** prodotti in **App Clinica** e inviati in Anagrafica per la gestione dell’invio al **Fascicolo sanitario elettronico** (regionali: es. **Lazio** con flusso manuale tramite portale). L’invio **effettivo** al FSE avviene **fuori dall’app** (portale regionale, firma, ecc.); qui tracci **stato**, **note**, **ricevute** e **PDF** da scaricare.

### Stati principali

| Stato | Significato |
|-------|-------------|
| **DA_INVIARE** | Documento in attesa di essere inviato al FSE (secondo procedura manuale). |
| **INVIATO_MANUALE** | Hai completato l’invio sul portale e hai **confermato** in app (eventualmente con ricevuta allegata). |
| **ERRORE** | Segnalazione di un problema (es. da gestire in follow-up). |

### Colonne utili

- **Tipo documento**, **Data prestazione**, **Scadenza (5gg)** — riferimenti temporali e di tipo documento.
- **Ricevuta** — file allegato dopo l’upload sul portale (tracciabilità).

### Flusso tipico (es. Regione Lazio)

1. Seleziona un documento dalla tabella (vedi **ID**).
2. **Scarica il PDF** dalla sezione dettaglio.
3. Apponi **firma digitale PAdES** al PDF con il tuo strumento (ArubaSign, Dike, Infocert, ecc.).
4. Accedi al **portale FSE** della regione (link in app nella sezione invio) e carica il file secondo le istruzioni del portale.
5. Conserva **protocollo / ricevuta** del portale.
6. In app: inserisci **note** (es. protocollo), allega la **ricevuta** se disponibile, poi **Marca INVIATO (manuale)**.

### Automazione assistita (ZIP)

Per più documenti nella stessa **data prestazione**: puoi generare un **ZIP** con i PDF e un **manifest.csv**, caricare sul portale in blocco (se consentito), poi **marcare in blocco** come inviato e allegare una ricevuta comune.

### Limitazioni

- L’app **non** invia in automatico al FSE nazionale/regionale: resta **manuale** salvo integrazioni future.
- Regole di **conservazione**, **formato** e **tempistiche** sono quelle del **portale regionale** e della normativa vigente.

---

## 3. Dove chiedere conferma e link utili

- **Fatturazione / SDI:** [FatturaPA](https://www.fatturapa.gov.it/) · [Agenzia delle Entrate](https://www.agenziaentrate.gov.it/)
- **TS:** tipi spesa, natura IVA, opposizione, tracciabilità → commercialista +  
  [Portale Sistema TS](https://sistemats1.sanita.finanze.it/portale/) ·  
  [Spese sanitarie](https://sistemats1.sanita.finanze.it/portale/web/guest/spese-sanitarie) ·  
  [Area riservata Operatori](https://sistemats1.sanita.finanze.it/portale/area-riservata-operatore)
- **FSE:** requisiti upload/firma/tempi → portale regionale (es. [FSE Lazio](https://www.salutelazio.it/fascicolo-sanitario-elettronico1)) ·  
  [Info FSE nazionali](https://www.fascicolosanitario.gov.it/)

**Nota:** aNETomy **non** invia automaticamente a TS/AdE né al FSE: prepara file e code; l’invio resta manuale.

---

*Ultimo aggiornamento: guide in-app Anagrafica (Home settore B + pagine Fatturazione/TS/FSE) con link ai portali.*
