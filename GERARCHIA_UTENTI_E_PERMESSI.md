# 👥 GERARCHIA UTENTI E PERMESSI
## Sistema aNETomy Clinic AI

**Versione:** 1.1  
**Data:** 31 Marzo 2026

---

## 📊 GERARCHIA UTENTI

```
👑 ADMIN
    ↓
👨‍⚕️ SUPERVISORE
    ├─ Consulente Clinico ⭐
    ├─ Consulente Scientifico
    ├─ Consulente Marketing
    └─ Consulente Tecnico
        ↓
👤 OPERATORE
```

---

## 👑 ADMIN (Amministratore)

### ✅ **Cosa PUÒ fare:**

#### **Gestione Utenti**
- ✅ **Visualizzare** tutti gli utenti del sistema
- ✅ **Creare** nuovi utenti (Admin, Supervisori, Operatori)
- ✅ **Modificare** tutti gli utenti (dati, password, stato)
- ✅ **Eliminare** utenti
- ✅ **Attivare/Disattivare** qualsiasi utente
- ✅ **Assegnare tipo_supervisore** ai supervisori
- ✅ **Reset password** di qualsiasi utente

#### **Gestione Contratti**
- ✅ **Visualizzare** tutti i contratti
- ✅ **Approvare/Rifiutare** contratti (Co-Sviluppo, NDA)
- ✅ **Visualizzare** contratti firmati caricati dagli utenti
- ✅ **Gestire** richieste di contratti

#### **Gestione Apprendimenti AI**
- ✅ **Visualizzare** tutti gli apprendimenti
- ✅ **Approvare/Rifiutare** apprendimenti
- ✅ **Modificare** apprendimenti (testo, stato)
- ✅ **Eliminare** apprendimenti
- ✅ **Visualizzare** testo originale (senza scrubbing)
- ✅ **Esportare** apprendimenti
- ✅ **Visualizzare** statistiche complete

#### **Backup e Manutenzione**
- ✅ **Creare backup completi** (tutti i dati)
- ✅ **Ripristinare backup**
- ✅ **Pulizia database** (eliminazione dati, reset ID)
- ✅ **Visualizzare** log attività di tutti gli utenti

#### **Profilo e GDPR**
- ✅ **Visualizzare** sezione "👥 Gestione Utenti"
- ✅ **Accesso completo** a tutte le tab (Dati Personali, Contratti, GDPR)
- ✅ **Modificare** tutti i propri dati
- ✅ **Scaricare** tutti i documenti GDPR/Privacy

#### **Pazienti e Analisi**
- ✅ **Accesso completo** a tutti i pazienti
- ✅ **Creare/Modificare/Eliminare** pazienti
- ✅ **Visualizzare** tutte le analisi
- ✅ **Modificare** analisi SOAP/ICD

### ❌ **Cosa NON può fare:**
- ❌ Nessuna limitazione (accesso completo al sistema)

---

## 👨‍⚕️ SUPERVISORE

### **Sottoruoli Disponibili:**
1. **Consulente Clinico** ⭐ (può agire sugli apprendimenti)
2. **Consulente Scientifico** (solo visualizzazione)
3. **Consulente Marketing** (solo visualizzazione)
4. **Consulente Tecnico** (solo visualizzazione)

---

### ✅ **Cosa PUÒ fare (TUTTI i Supervisori):**

#### **Gestione Utenti (Propri Profilo)**
- ✅ **Visualizzare** sezione "👤 Il Mio Profilo"
- ✅ **Visualizzare** se stesso + operatori che ha creato
- ✅ **Modificare** i propri dati personali
- ✅ **Modificare** dati degli operatori che ha creato
- ❌ **Creare** nuovi operatori (FASE 1: disabilitato, solo admin può creare)
- ✅ **Attivare/Disattivare** operatori che ha creato
- ✅ **Modificare password** di operatori che ha creato
- ✅ **Visualizzare** log attività propri + operatori creati

#### **Profilo e GDPR**
- ✅ **Accesso completo** a tutte le tab (Dati Personali, Contratti, GDPR)
- ✅ **Scaricare** tutti i documenti GDPR/Privacy
- ✅ **Visualizzare** Guida Configurazione Google Cloud GDPR

#### **Pazienti e Analisi**
- ✅ **Accesso completo** a tutti i pazienti
- ✅ **Creare/Modificare/Eliminare** pazienti
- ✅ **Visualizzare** tutte le analisi
- ✅ **Modificare** analisi SOAP/ICD

#### **Backup**
- ✅ **Creare backup** (solo propri dati + operatori creati)
- ✅ **Ripristinare backup**

#### **Gestione Apprendimenti AI**
- ✅ **Visualizzare** tutti gli apprendimenti
- ✅ **Visualizzare** statistiche complete
- ✅ **Visualizzare** contenuto originale e correzioni

---

### ⭐ **Cosa PUÒ fare SOLO Consulente Clinico:**

#### **Gestione Apprendimenti AI (Azioni)**
- ✅ **Approvare/Rifiutare** apprendimenti
- ✅ **Modificare** stato apprendimenti (Pending → Approved → Rejected)
- ✅ **Modificare** correzioni degli apprendimenti
- ✅ **Eliminare** apprendimenti
- ✅ **Aggiungere** feedback positivi/negativi
- ✅ **Esportare** apprendimenti
- ✅ **Visualizzare** testo originale (senza scrubbing)

**Nota:** Il sottoruolo "Consulente Clinico" viene registrato automaticamente come `sottoruolo_validatore` quando approva un apprendimento.

---

### ❌ **Cosa NON può fare (TUTTI i Supervisori):**
- ❌ **Creare** altri supervisori o admin
- ❌ **Creare** operatori (FASE 1: disabilitato, solo admin può creare)
- ❌ **Modificare** altri supervisori o admin
- ❌ **Eliminare** altri supervisori o admin
- ❌ **Visualizzare** tutti gli utenti (solo se stesso + operatori creati)
- ❌ **Pulizia database** (solo admin)
- ❌ **Visualizzare** log attività di altri supervisori/admin

### ❌ **Cosa NON può fare (Solo Consulenti Scientifico/Marketing/Tecnico):**
- ❌ **Approvare/Rifiutare** apprendimenti
- ❌ **Modificare** apprendimenti
- ❌ **Eliminare** apprendimenti
- ❌ **Visualizzare** testo originale senza scrubbing (solo Consulente Clinico e Admin)

---

## 👤 OPERATORE

### ✅ **Cosa PUÒ fare:**

#### **Gestione Profilo**
- ✅ **Visualizzare** sezione "👤 Il Mio Profilo"
- ✅ **Modificare** solo i propri dati personali
- ✅ **Modificare** la propria password
- ✅ **Visualizzare** solo il proprio account

#### **Profilo e GDPR**
- ✅ **Accesso** a tab "Dati Personali"
- ✅ **Accesso** a tab "Contratti" (vuota, per futuri contratti abbonamenti)
- ✅ **Accesso** a tab "GDPR e Privacy"
- ✅ **Scaricare** documenti GDPR/Privacy

#### **Pazienti e Analisi**
- ✅ **Visualizzare** solo pazienti a cui ha accesso (come referente o autorizzato)
- ✅ **Creare** nuovi pazienti
- ✅ **Modificare** pazienti a cui ha accesso
- ✅ **Visualizzare** analisi dei propri pazienti
- ✅ **Modificare** analisi SOAP/ICD dei propri pazienti
- ✅ **Creare** nuovi colloqui
- ✅ **Analizzare** colloqui con AI

#### **Backup**
- ✅ **Creare backup** (solo propri dati)
- ✅ **Ripristinare backup**

#### **Feedback AI**
- ✅ **Fornire feedback** durante validazione SOAP/ICD
- ✅ **Correggere** analisi AI (feedback salvato come 'Pending')

---

### ❌ **Cosa NON può fare:**
- ❌ **Visualizzare** altri utenti
- ❌ **Creare/Modificare/Eliminare** altri utenti
- ❌ **Visualizzare** log attività di altri utenti
- ❌ **Accedere** a "Gestione Apprendimenti AI"
- ❌ **Approvare** apprendimenti (devono essere approvati da Admin o Consulente Clinico)
- ❌ **Visualizzare** tutti i pazienti (solo quelli con accesso)
- ❌ **Pulizia database**

---

## 📋 TABELLA RIASSUNTIVA PERMESSI

| Funzionalità | Admin | Supervisore (Consulente Clinico) | Supervisore (Altri) | Operatore |
|--------------|-------|----------------------------------|---------------------|-----------|
| **Gestione Utenti** |
| Visualizzare tutti utenti | ✅ | ❌ | ❌ | ❌ |
| Visualizzare se stesso + operatori creati | ✅ | ✅ | ✅ | ❌ |
| Creare Admin/Supervisori | ✅ | ❌ | ❌ | ❌ |
| Creare Operatori | ✅ | ❌ (FASE 1) | ❌ (FASE 1) | ❌ |
| Modificare tutti utenti | ✅ | ❌ | ❌ | ❌ |
| Modificare operatori creati | ✅ | ✅ | ✅ | ❌ |
| Modificare se stesso | ✅ | ✅ | ✅ | ✅ |
| Eliminare utenti | ✅ | ❌ | ❌ | ❌ |
| Attivare/Disattivare utenti | ✅ | ✅ (solo operatori creati) | ✅ (solo operatori creati) | ❌ |
| **Gestione Apprendimenti AI** |
| Visualizzare apprendimenti | ✅ | ✅ | ✅ | ❌ |
| Approvare/Rifiutare | ✅ | ✅ | ❌ | ❌ |
| Modificare apprendimenti | ✅ | ✅ | ❌ | ❌ |
| Eliminare apprendimenti | ✅ | ✅ | ❌ | ❌ |
| Visualizzare testo originale | ✅ | ✅ | ❌ | ❌ |
| **Gestione Contratti** |
| Visualizzare tutti contratti | ✅ | ❌ | ❌ | ❌ |
| Approvare/Rifiutare contratti | ✅ | ❌ | ❌ | ❌ |
| **Backup** |
| Creare backup completo | ✅ | ❌ | ❌ | ❌ |
| Creare backup parziale | ✅ | ✅ | ✅ | ✅ |
| Ripristinare backup | ✅ | ✅ | ✅ | ✅ |
| Pulizia database | ✅ | ❌ | ❌ | ❌ |
| **Pazienti e Analisi** |
| Visualizzare tutti pazienti | ✅ | ✅ (solo Consulente Clinico) | ❌ | ❌ |
| Visualizzare pazienti con accesso | ✅ | ✅ | ✅ | ✅ |
| Creare/Modificare/Eliminare pazienti | ✅ | ✅ (tutti se Consulente Clinico, altrimenti solo con accesso) | ✅ (solo con accesso) | ✅ (solo con accesso) |
| Modificare analisi SOAP/ICD | ✅ | ✅ | ✅ | ✅ (solo propri pazienti) |
| Fornire feedback AI | ✅ | ✅ | ✅ | ✅ |
| **Profilo e GDPR** |
| Accesso completo tab | ✅ | ✅ | ✅ | ✅ (limitato) |
| Scaricare documenti GDPR | ✅ | ✅ | ✅ | ✅ |
| Visualizzare Guida Google Cloud | ✅ | ✅ | ✅ | ✅ |

---

## 🔐 REGOLE DI SICUREZZA

### **Isolamento Dati**
- **Operatori**: Vedono solo pazienti a cui hanno accesso (come referente o autorizzato)
- **Supervisori Consulente Clinico**: Vedono tutti i pazienti (accesso completo)
- **Supervisori (altri)**: Vedono solo pazienti con accesso diretto + pazienti degli operatori creati
- **Admin**: Accesso completo a tutto

### **Creazione Utenti**
- **Admin**: Può creare qualsiasi tipo di utente
- **Supervisore**: ❌ **DISABILITATO in Fase 1** - Non può creare operatori (solo admin)
- **Operatore**: Non può creare utenti

### **Modifica Utenti**
- **Admin**: Può modificare tutti gli utenti
- **Supervisore**: Può modificare se stesso + operatori che ha creato
- **Operatore**: Può modificare solo se stesso

### **Apprendimenti AI**
- **Tutti gli apprendimenti** vengono salvati come 'Pending' (indipendentemente dal ruolo)
- **Solo Admin e Consulente Clinico** possono approvare
- **Altri sottoruoli supervisore** possono solo visualizzare

### **Backup**
- **Admin**: Backup completo (tutti i dati)
- **Supervisore**: Backup parziale (solo propri dati + operatori creati)
- **Operatore**: Backup parziale (solo propri dati)

---

## 📝 NOTE IMPORTANTI

1. **Struttura Automatica**: ~~Quando un supervisore crea un operatore, la struttura viene automaticamente impostata uguale a quella del supervisore.~~ (FASE 1: I supervisori non possono creare operatori)

2. **Apprendimenti AI**: Il sistema di apprendimento richiede approvazione esplicita. Anche se un operatore fornisce feedback, questo deve essere approvato da Admin o Consulente Clinico prima di essere utilizzato dall'AI.

3. **Accesso Pazienti**: 
   - **Operatori**: Vedono solo i pazienti a cui hanno accesso (come referente o autorizzato)
   - **Supervisori Consulente Clinico**: Vedono tutti i pazienti (accesso completo)
   - **Supervisori (altri)**: Vedono solo pazienti con accesso diretto + pazienti degli operatori creati
   - **Admin**: Vedono tutti i pazienti (accesso completo)

4. **Tipo Supervisore**: Solo l'Admin può assegnare/modificare il `tipo_supervisore` di un supervisore. Questo determina i permessi sugli apprendimenti AI.

5. **Visualizzazione Testo Originale**: Solo Admin e Consulente Clinico possono visualizzare il testo originale degli apprendimenti senza scrubbing (per revisione efficace).

6. **Creazione Operatori (FASE 1)**: In questa fase del progetto di ricerca, la creazione di nuovi operatori è riservata esclusivamente agli amministratori. I supervisori non possono creare operatori.

---

**Fine Documento**

*Documento aggiornato: 31 Marzo 2026 (v1.1: sezione App Anagrafica TS/FSE/documenti)*







