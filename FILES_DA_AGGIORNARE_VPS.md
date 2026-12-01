# File da Aggiornare sulla VPS

## 📋 Riepilogo Modifiche

Dopo le modifiche effettuate, questi sono i file che devi caricare sulla VPS per aggiornare l'applicazione.

---

## 🔧 File Modificati per Funzionalità "Utenti Approvati"

### 1. `core/auth.py`
**Modifica:** Aggiunto campo `user_status_legale` a tutte le query SQL in `get_all_users()`

**Cosa fa:** Recupera il campo `user_status_legale` dal database per permettere il conteggio degli utenti approvati.

**Percorso completo:**
```
core/auth.py
```

**Righe modificate:**
- Riga ~332: Query admin - aggiunto `u.user_status_legale`
- Riga ~348: Query supervisore (for_authorization) - aggiunto `u.user_status_legale`
- Riga ~360: Query supervisore (fallback) - aggiunto `u.user_status_legale`
- Riga ~372: Query supervisore - aggiunto `u.user_status_legale`
- Riga ~384: Query operatore - aggiunto `u.user_status_legale`
- Riga ~396: Lista colonne - aggiunto `'user_status_legale'`

---

### 2. `ui/pages_management.py`
**Modifica:** Già presente il codice per mostrare "Account Approvati"

**Cosa fa:** Calcola e mostra la metrica degli utenti approvati nella pagina "Gestione Utenti"

**Percorso completo:**
```
ui/pages_management.py
```

**Righe rilevanti:**
- Riga ~147: Calcolo `utenti_approvati`
- Riga ~159: Visualizzazione metrica "✅ Account Approvati"

**Nota:** Questo file potrebbe essere già aggiornato sulla VPS. Verifica se la metrica "Account Approvati" appare già, altrimenti carica anche questo file.

---

## 📦 Come Aggiornare sulla VPS

### Metodo 1: SCP (da Windows PowerShell)

```powershell
# Sostituisci con i tuoi dati VPS
$vps_user = "ubuntu"
$vps_host = "indirizzo_vps"
$vps_path = "~/MiniApp/AI_Clinic"

# Carica core/auth.py
scp core/auth.py ${vps_user}@${vps_host}:${vps_path}/core/

# Carica ui/pages_management.py (se necessario)
scp ui/pages_management.py ${vps_user}@${vps_host}:${vps_path}/ui/
```

### Metodo 2: Git (se usi Git)

```bash
# Sulla VPS
cd ~/MiniApp/AI_Clinic
git pull origin main  # o il tuo branch
```

### Metodo 3: Manuale (copiare contenuto)

1. Connettiti alla VPS: `ssh ubuntu@indirizzo_vps`
2. Vai nella directory: `cd ~/MiniApp/AI_Clinic`
3. Crea backup:
   ```bash
   cp core/auth.py core/auth.py.backup
   cp ui/pages_management.py ui/pages_management.py.backup
   ```
4. Modifica i file con `nano` o `vi` copiando il contenuto aggiornato

---

## ✅ Verifica dopo l'Aggiornamento

1. **Riavvia Streamlit** sulla VPS:
   ```bash
   # Se usi systemd
   sudo systemctl restart streamlit
   
   # Se usi screen/tmux
   # Ctrl+C per fermare, poi:
   streamlit run app.py
   ```

2. **Verifica che funzioni:**
   - Accedi alla pagina "👥 Gestione Utenti"
   - Controlla che la metrica "✅ Account Approvati" mostri il numero corretto
   - Verifica che non ci siano errori nei log

---

## 📝 Note Importanti

- **Backup:** Sempre crea un backup prima di sostituire i file sulla VPS
- **Permessi:** Assicurati che i file mantengano i permessi corretti
- **Dipendenze:** Non ci sono dipendenze aggiuntive da installare
- **Database:** Non sono necessarie modifiche al database (il campo `user_status_legale` esiste già)

---

## 🔍 File NON da Aggiornare

- **Nginx:** Già configurato direttamente sulla VPS (file `/etc/nginx/sites-available/clinic.anetomy.net`)
- **Database:** Nessuna modifica necessaria
- **Configurazioni:** Nessuna modifica a `.streamlit/config.toml` o altri file di config

---

## 📋 Checklist Aggiornamento

- [ ] Backup file esistenti sulla VPS
- [ ] Caricato `core/auth.py`
- [ ] Caricato `ui/pages_management.py` (se necessario)
- [ ] Riavviato Streamlit
- [ ] Verificato funzionamento metrica "Account Approvati"
- [ ] Controllato log per eventuali errori
