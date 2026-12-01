# ⚡ Quick Reference: Configurazione Google Cloud GDPR
## Per Progetto di Ricerca Scientifica

## 🎯 In 5 Minuti

### Chi deve farlo?
- ✅ **Proprietario/Admin dell'account Google Cloud** (una volta per tutto il progetto)
- ✅ **Ricercatore/Fisioterapista** che partecipa al progetto di ricerca
- ❌ **NON l'operatore** (l'operatore non deve fare nulla)

### Link Diretto
```
https://console.cloud.google.com/vertex-ai/settings/data-privacy
```

### 3 Passi Essenziali

1. **Accedi** a Google Cloud Console → Seleziona il progetto corretto
2. **Vai a**: Vertex AI → Settings → Data & Privacy
3. **Configura**:
   - ✅ **Data Residency** → **Europe (europe-west3 o europe-west4)** ⚠️ CRITICO
   - ✅ **Enterprise Privacy Mode** → **Enabled** (se disponibile)
   - ✅ **Data Opt-out** → **Enabled**

### ⚠️ Più Importante

**Data Residency EU** è la configurazione più critica per GDPR:
- Scegli: `europe-west3` (Francoforte) o `europe-west4` (Paesi Bassi)
- Garantisce che i dati rimangano in Europa

### ✅ Cosa è già Attivo (Automatico)

L'applicazione ha già:
- ✅ Anonimizzazione locale automatica
- ✅ Verifica consensi GDPR
- ✅ Audit log
- ✅ System instructions privacy

### 📎 Altri documenti privacy

- **Manuale GDPR (v2.2)** — Sez. **8.4.1**: App Anagrafica, Sistema TS, FSE, ricevute (trattamenti non legati a Google Cloud).

### 📖 Guida Completa

Per istruzioni dettagliate, vedi: **`GUIDA_CONFIGURAZIONE_GOOGLE_CLOUD_GDPR.md`**

---

**Nota**: Anche senza questa configurazione, l'app è già protetta. La configurazione aggiunge un ulteriore livello di protezione.







