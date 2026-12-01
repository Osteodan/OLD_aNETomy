# Mapping EDPB Guidelines 1/2026 ↔ aNETomy Clinic AI

**Fonte ufficiale (EN):** [EDPB Guidelines 1/2026 on processing of personal data for scientific research purposes](https://www.edpb.europa.eu/system/files/2026-04/edpb_guidelines_202601_scientificresearch_en.pdf) (adottate 15 aprile 2026). Copia locale: `docs/edpb_guidelines_202601_scientificresearch_en.pdf`.

**Ambito progetto:** documentazione e implementazione software nel repository **aNETomy** (progetto di ricerca The Anatomical Network APS).

**Avvertenza:** questo documento è un **supporto tecnico-organizzativo** per allineare evidenze interne al testo EDPB. **Non** sostituisce parere legale, DPIA, registro Art. 30 o valutazione del Comitato Etico.

---

## Legenda colonne «Evidenza aNETomy»

| Prefisso | Significato |
|----------|-------------|
| **DOC** | `MANUALE_GESTIONE_PRIVACY_ANETOMY.md`, `GUIDA_SINTETICA_GDPR_ANETOMY.md`, `docs/AUDIT_READINESS.md`, ecc. |
| **CODE** | Implementazione in codice (path nel repo) |
| **GAP** | Azione o chiarimento consigliato |

---

## 1. Introduction (EDPB §1)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| Ricerca scientifica e diritti fondamentali; salvaguardie Art. 89(1) | **DOC:** Manuale (Parte I: natura ricerca, basi giuridiche Art. 9; Parte III DPIA; Parte V misure tecniche). **DOC:** `GUIDA_SINTETICA_GDPR_ANETOMY.md` (principi Art. 5). | Verificare aggiornamento testi se il protocollo CE o le finalità cambiano. |
| Complemento diritto nazionale / UE non armonizzato dal GDPR | **DOC:** Manuale richiama normativa ricerca e CE. | EDPB esclude dettaglio MS law: **GAP** — allineamento esplicito con normativa italiana e provvedimenti CE da mantenere aggiornati. |

---

## 2. Scope — «scientific research purposes» (EDPB §2, incl. 2.1–2.3)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| Sei fattori indicativi (metodo, etica, verificabilità, autonomia ricercatori, obiettivi, contributo alla conoscenza) | **DOC:** Manuale descrive protocollo Fase 2, obiettivi O1–O5, supervisione UniFi (contesto pubblicazioni), partner FIFS, **non** prodotto commerciale di mass market. | **GAP:** dimostrabilità «genuinely scientific» = **verbali CE + protocollo firmato** archiviati fuori dal solo repo se non già presenti. |
| Infrastrutture dati di ricerca (2.2) | Piattaforma è **sistema di supporto** a studi clinici controllati, non un repository nazionale aperto. | Se in futuro si apre a **riusi secondari** multi-progetto, rivalutare accessi, criteri ammissione e **Art. 89** come per infrastrutture EDPB. |
| Operazioni accessorie (estrazione, curazione, **anon./pseud.** prima dei progetti) (2.3) | **CODE:** `core/privacy_anonymizer.py` (`PrivacyAnonymizer`); uso in `services/gemini_service.py`, `models/colloqui.py`. **DOC:** Manuale §15 anonimizzazione, flusso local-first. | Documentare che l’anonimizzazione pre-invio cloud è **motivata da finalità di ricerca** e proporzionata (coerente con EDPB §2.3 e §8.3). |

---

## 3. Data protection principles — Art. 5 (EDPB §3)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| **3.1 Purpose limitation** (presunzione compatibilità; ulteriore trattamento verso altro titolare) | **DOC:** Registro finalità ricerca; nota guida su **finalità distinte** (TS, FSE, anagrafica) vs sola ricerca. | **GAP:** registro Art. 30 e informative **per finalità** devono coprire ogni trattamento attivo; evitare «scope creep» non documentato. |
| **3.2 Storage limitation** (conservazione prolungata per ricerca) | **DOC:** Manuale §8 conservazione; guida (conservazione identificativi / post-ricerca). | Allineare **policy di retention** effettiva su DB e backup a quanto scritto nel manuale e nel protocollo. |

---

## 4. Lawfulness — Art. 6 e 9 (EDPB §4)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| **4.1 Consent** — libero, specifico; **broad** / **dynamic** consent (4.1.2) | **CODE:** `ConsentManager` + tabella `consensi_pazienti` con `versione_informativa`; `verifica_consenso_ai` in `core/privacy_anonymizer.py`; chiamate in `services/gemini_service.py`. **DOC:** modulo consenso / informativa ricerca. | Se si adotta **broad consent** per aree di ricerca, EDPB richiede **garanzie aggiuntive** e standard etici: valutare se il modello attuale (consenso per versione informativa + protocollo) è sufficiente o serve **dynamic consent** per sotto-progetti. |
| **4.1.3** Consenso partecipazione ricerca (etica / non-GDPR) | **DOC:** integrazione con consenso informato CE. | **GAP:** tracciare in audit che il consenso **GDPR** e il consenso **CE** non si confondano (documentazione procedurale). |
| **4.2** Art. 6(1)(e) interesse pubblico / autorità ufficiale | **DOC:** Manuale menziona contesti di ricerca e partner; verificare se attività rientrano in atti che coprono anche soggetti privati (cfr. EDPB §4.2). | Valutazione legale caso per caso. |
| **4.3** Legittimo interesse (6(1)(f)) | Possibile per trattamenti non sanitari (es. anagrafica professionisti FIFS in manuale). | **GAP:** bilanciamento LI documentato dove usato. |
| **4.4** Categorie particolari — Art. 9 (consenso esplicito 9(2)(a); deroghe 9(2)(g)(i)(j)) | **DOC:** Art. 9(2)(a) + 9(2)(i) come basi principali per ricerca sanitaria. | Confermare con legale che la **combinazione** basi scelta copre ogni flusso (SOAP, AI, export, backup). |

---

## 5. Obligations to inform — Art. 12–14 (EDPB §5)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| Trasparenza per **tutto** il periodo di conservazione; aggiornamenti se il trattamento cambia | **DOC:** Informativa partecipanti; procedure diritti. | **SOP:** `docs/SOP_AGGIORNAMENTO_INFORMATIVA_VERSIONE.md` (procedura versione informativa + `consensi_pazienti`). |
| Informazione quando i dati **non** sono raccolti direttamente dall’interessato; eccezioni 14(5) | Dipende da flussi (import, bridge anagrafica). **DOC:** `services/anagrafica_bridge.py` (sincronizzazioni). | Verificare **Art. 14** per ogni canale di acquisizione indiretta. |
| Ruolo del **processor** nel fornire informazioni | **DOC:** BYOK / Gemini — responsabilità configurazione lato ricercatore. | **GAP:** chiarisce in contratto/nomina chi risponde alle richieste degli interessati per dati trattati dal fornitore cloud. |

---

## 6. Data subjects’ rights — Art. 15–21 (EDPB §6)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| Eccezioni **cancellazione** per ricerca (17(3)) se impossibile/serio pregiudizio **e** garanzie appropriate | **DOC:** `GUIDA_SINTETICA_GDPR_ANETOMY.md` (diritti, limiti su dati anonimizzati); SOP diritti. | Implementare evidenze operative (risposte a richieste, template) coerenti con eccezioni. |
| **Opposizione** — limiti per ricerca (Art. 21(6)) | **DOC:** Tabella diritti in guida sintetica. | Allineare risposte scritture interessati al testo EDPB §6.3. |
| Diritti di accesso / portabilità | **DOC:** SOP e strumenti export GDPR in `docs/export_gdpr_zip/`, `tools/export_gdpr_docs_html.py`. | Test periodici come in `docs/AUDIT_READINESS.md`. |

---

## 7. Attribution of responsibility — controller / processor (EDPB §7)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| Ruoli chiari in **protocolli** e **PPP** multi-attore | **DOC:** Manuale §1 (Titolare APS, Responsabili Art. 28 verso partner, incaricati). | **GAP:** se la collaborazione con atenei diventa **joint controllership** (co-determinazione finalità/mezzi), aggiornare analisi: oggi il manuale enfatizza **Art. 28** e collaboratori individuali. |
| Processor | VPS OVH, eventuali fornitori; **DOC:** Parte II manuale. | Nomine e DPA aggiornate. |

---

## 8. Appropriate safeguards — Art. 89(1) (EDPB §8)

| Temi EDPB | Evidenza aNETomy | Note / GAP |
|------------|------------------|------------|
| **8.2** DPIA e analisi del rischio | **DOC:** Manuale Parte III (DPIA ricerca); `GUIDA_SINTETICA_GDPR_ANETOMY.md`. | Mantenere DPIA **versionata** con modifiche prodotto (es. nuovi moduli AI). |
| **8.3** Anonimizzazione e pseudonimizzazione | **CODE:** `PrivacyAnonymizer`. **DOC:** Manuale §15, flusso pre-Gemini. | EDPB: usare anon/pseud **finché** le finalità lo consentono; identificativi solo se **strettamente necessario**. Documentare **revisione periodica**. |
| **8.4** Dati genetici / biometrici | Valutazione caso per caso su dati effettivamente trattati. | **GAP:** se il perimetro dati include biomarcatori sensibili, mappare esplicitamente a §8.4. |
| **8.5** Altre misure (sicurezza, formazione, audit) | **DOC:** Parte V, backup GPG, offsite, `docs/AUDIT_READINESS.md`, `docs/BACKUP_CRON_VPS.md`. **CODE:** `audit_log_api`, log consensi. | **GAP:** policy su account **admin** che bypassano il controllo consenso pre-AI (`docs/AUDIT_READINESS.md`) — definire e allegare evidenza in audit. |

---

## Riferimenti incrociati codice (estratti)

Gate consenso strutturato e versione informativa:

```625:659:c:\Users\sfeno\Desktop\aNETomy\aNETomy\core\privacy_anonymizer.py
    def verifica_consenso_ai(self, paziente_id: str, versione_informativa_richiesta: str = "1.0") -> bool:
        """
        Verifica se il paziente ha dato consenso valido per analisi AI
        ...
                cursor.execute('''
                    SELECT versione_informativa, revocato, data_consenso
                    FROM consensi_pazienti
                    WHERE paziente_id = ? AND tipo_consenso = 'dati_sanitari'
                    AND (revocato IS NULL OR revocato = 0)
                    ORDER BY data_consenso DESC
                    LIMIT 1
                ''', (paziente_id,))
                ...
                if versione_consenso != versione_informativa_richiesta:
                    logger.warning(f"Consenso non aggiornato per paziente {paziente_id}: {versione_consenso} vs {versione_informativa_richiesta}")
```

---

## Checklist operativa rapida (post-mapping)

1. Aggiornare **Registro Art. 30** e informative se cambiano finalità (ricerca vs TS/FSE/anagrafica).  
2. Completare **evidenze CE** (protocollo, approvazione) per fattori EDPB §2.1.  
3. ~~Policy admin / consenso pre-AI~~ — **aggiornato (Manuale v2.4 + codice):** anche `admin` in Fase 2 passa da gate consenso e checkbox; v. `docs/AUDIT_READINESS.md`.  
4. Riesaminare **broad/dynamic consent** vs modello attuale con DPO dopo lettura integrale §4.1.2 delle Guidelines.  
5. Rivalutare **joint controllers** solo se un ente acquisisse **co-decisione** sul trattamento (oggi: APS capofila unico, Manuale §1.2.1).  

---

**Ultimo aggiornamento:** aprile 2026 — mapping rispetto al PDF EDPB in `docs/edpb_guidelines_202601_scientificresearch_en.pdf` (67 pagine).
