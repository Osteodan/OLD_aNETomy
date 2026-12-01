# -*- coding: utf-8 -*-
"""Guide in-app per Fatturazione, Sistema TS e Sistema FSE (App Anagrafica).

Le funzioni non sono completamente automatizzate: l'app prepara dati/file e tiene
traccia degli stati; l'invio ai sistemi esterni (SDI/intermediario, Sistema TS, portale FSE)
resta a carico dell'operatore secondo le procedure ufficiali.
"""

from __future__ import annotations

import streamlit as st

from core.streamlit_compat import link_button_compat

# Link ufficiali / istituzionali (informativi; gli URL dei portali possono cambiare)
URL_FATTURAPA = "https://www.fatturapa.gov.it/"
URL_ADE = "https://www.agenziaentrate.gov.it/"
URL_SISTEMA_TS = "https://sistemats1.sanita.finanze.it/portale/"
URL_SISTEMA_TS_SPESE = "https://sistemats1.sanita.finanze.it/portale/web/guest/spese-sanitarie"
URL_SISTEMA_TS_OPERATORI = "https://sistemats1.sanita.finanze.it/portale/operatori"
URL_SISTEMA_TS_AREA_RISERVATA = "https://sistemats1.sanita.finanze.it/portale/area-riservata-operatore"
URL_FSE_LAZIO = "https://www.salutelazio.it/fascicolo-sanitario-elettronico1"
URL_FSE_NSIS = "https://www.fascicolosanitario.gov.it/"


def _avviso_manuale():
    st.warning(
        "**Non è un invio automatico.** aNETomy prepara documenti, code e tracciamento; "
        "caricamento su portali esterni, firma e scadenze restano a carico tuo "
        "(o del commercialista / intermediario)."
    )


def render_guida_fatturazione():
    with st.expander("Guida — Fatturazione e documenti di incasso", expanded=False):
        _avviso_manuale()
        st.markdown(
            """
**Cosa fa l’app**  
Registra i documenti di incasso nel **registro** interno e genera file da scaricare:
- **Ricevuta PDF** — copia per il paziente (cortesia; **non** è fattura elettronica SDI)
- **XML FatturaPA** — tracciato per fattura elettronica da caricare su **SDI** o tramite **intermediario**

**Cosa fai tu (esterno)**  
1. Compila e salva il documento in **Fatturazione** (paziente, data, importi corretti).  
2. Scarica **PDF** e/o **XML**.  
3. Per la fattura elettronica: carica l’XML sul canale previsto (software intermediario / SDI) secondo le istruzioni del tuo commercialista.  
4. Conserva ricevute di consegna SDI se richieste.

**Collegamento al Sistema TS**  
Le fatture nel registro sono il **prerequisito** della sezione **Sistema TS** (spese 730).  
Senza fattura registrata con la data corretta non compariranno righe da preparare.

**Link utili**
            """
        )
        c1, c2 = st.columns(2)
        with c1:
            link_button_compat("FatturaPA (gov.it)", URL_FATTURAPA, width="stretch")
        with c2:
            link_button_compat("Agenzia delle Entrate", URL_ADE, width="stretch")
        st.caption(
            "Regime IVA, natura, numerazione e obblighi di conservazione: conferma sempre con il **commercialista**."
        )


def render_guida_sistema_ts():
    with st.expander("Guida — Sistema TS (spese sanitarie / 730)", expanded=True):
        _avviso_manuale()
        st.markdown(
            """
**Cosa fa l’app**  
1. Legge le **fatture** già in registro.  
2. Crea/aggiorna righe nella **coda invii TS** (stato, tipo spesa, opposizione, ecc.).  
3. Genera l’**XML** (tracciato spese / 730 precompilata) da scaricare.  
4. Ti permette di marcare **INVIATO** / **ERRORE** e di allegare la **ricevuta** del portale.

**Cosa fai tu sul Sistema TS (esterno)**  
1. Completa **Fatturazione** (data e importi corretti; serve **P.IVA** sul profilo utente per l’XML).  
2. Qui in app: **Prepara da fatture** → crea righe → **Coda** → **Scarica XML**.  
3. Accedi all’**Area riservata Operatori** del Sistema TS (SPID / CIE / smart card).  
4. Carica l’XML secondo la procedura ufficiale e le scadenze del calendario spese dell’anno.  
5. Torna in app: inserisci protocollo/note, allega ricevuta se disponibile, marca **INVIATO**.

**Flusso in app (riepilogo)**  
Fatturazione → Prepara da fatture (data giorno) → Coda invii TS → Export XML → *(portale TS)* → Marca inviato

**Se «Nessuna fattura trovata»**  
Non ci sono fatture per quella **data** (o per i pazienti visibili). Registra prima in Fatturazione o cambia data.

**Link ufficiali Sistema TS**
            """
        )
        c1, c2 = st.columns(2)
        with c1:
            link_button_compat("Portale Sistema TS", URL_SISTEMA_TS, width="stretch")
            link_button_compat("Spese sanitarie (info)", URL_SISTEMA_TS_SPESE, width="stretch")
        with c2:
            link_button_compat("Area operatori", URL_SISTEMA_TS_OPERATORI, width="stretch")
            link_button_compat("Area riservata operatore", URL_SISTEMA_TS_AREA_RISERVATA, width="stretch")
        st.caption(
            "Tipo spesa, natura IVA, opposizione e scadenze: documentazione Sistema TS + **commercialista**. "
            "L’app non sostituisce il portale ufficiale."
        )


def render_guida_sistema_fse():
    with st.expander("Guida — Sistema FSE (Fascicolo sanitario)", expanded=True):
        _avviso_manuale()
        st.markdown(
            """
**Cosa fa l’app**  
Gestisce la **coda documenti** arrivati dall’**App Clinica** (es. SOAP / PDF):
download PDF, stati (**DA_INVIARE** / **INVIATO_MANUALE** / **ERRORE**), note, allegato ricevuta, pacchetti ZIP.

**Cosa fai tu sul portale regionale (esterno)**  
1. In Clinica: documento pronto → **Invia ad Anagrafica (Sistema FSE)**.  
2. Qui: seleziona documento → **Scarica PDF**.  
3. Apponi **firma digitale PAdES** (ArubaSign, Dike, Infocert, ecc.).  
4. Accedi al **portale FSE** della tua regione e carica il file firmato.  
5. Conserva protocollo/ricevuta → in app allega ricevuta e **Marca INVIATO (manuale)**.

**ZIP in blocco**  
Per più documenti nella stessa data prestazione: genera ZIP + manifest, carica sul portale se consentito, poi marca inviato in blocco.

**Link (es. Lazio + info nazionali)**
            """
        )
        c1, c2 = st.columns(2)
        with c1:
            link_button_compat("Portale FSE Lazio", URL_FSE_LAZIO, width="stretch")
        with c2:
            link_button_compat("FSE — info nazionali", URL_FSE_NSIS, width="stretch")
        st.caption(
            "Formato, tempi e conservazione dipendono dal **portale regionale** e dalla normativa. "
            "Se operi fuori Lazio, usa il portale della tua ASL/regione (l’URL Lazio è un esempio operativo)."
        )


def testo_guida_home_amministrazione() -> str:
    """Testo sintetico + link per il settore B della Home Anagrafica."""
    return f"""
**Importante:** Fatturazione, TS e FSE **non sono automatici end-to-end**.  
L’app prepara registro, XML/PDF e code; tu (o il commercialista) completi l’invio sui portali esterni.

### 3 · Fatturazione
1. Apri **Fatturazione** → paziente, data, importi.  
2. Genera **Ricevuta PDF** e/o **XML FatturaPA**.  
3. Carica l’XML su SDI/intermediario se serve fattura elettronica.  
4. Le fatture in registro alimentano il **Sistema TS**.

- [FatturaPA]({URL_FATTURAPA}) · [Agenzia delle Entrate]({URL_ADE})

### 4 · Sistema TS (opzionale / se dovuto)
1. **Prepara da fatture** (stessa data) → crea righe in coda.  
2. Scarica **XML** (serve P.IVA sul profilo).  
3. Accedi all’[Area riservata Operatori Sistema TS]({URL_SISTEMA_TS_AREA_RISERVATA}) e carica l’XML.  
4. Torna in app → ricevuta/protocollo → marca **INVIATO**.

- [Portale Sistema TS]({URL_SISTEMA_TS}) · [Info spese sanitarie]({URL_SISTEMA_TS_SPESE}) · [Operatori]({URL_SISTEMA_TS_OPERATORI})

### 5 · Sistema FSE (opzionale / se previsto)
1. Documento dalla Clinica in coda.  
2. Scarica PDF → firma **PAdES**.  
3. Carica sul portale regionale (es. [FSE Lazio]({URL_FSE_LAZIO})).  
4. Marca **INVIATO_MANUALE** e allega ricevuta.

- [Info FSE nazionali]({URL_FSE_NSIS})

Nelle pagine **Fatturazione**, **Sistema TS** e **Sistema FSE** trovi guide espanse con gli stessi link cliccabili.
"""
