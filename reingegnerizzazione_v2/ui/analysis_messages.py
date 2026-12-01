from __future__ import annotations

# Success messages
MSG_ANALISI_OK_DASHBOARD = (
    "✅ Analisi completata! Apri la **dashboard paziente** per revisione SOAP/codici e **validazione cartella** (SOP-003)."
)
MSG_ANALISI_OK_GENERIC = (
    "✅ Analisi completata con successo! Apri la **dashboard paziente** per revisione SOAP, codici ICD "
    "e **validazione cartella** (SOP-003) prima dell'uso definitivo in score e statistiche interne."
)

# Generic analysis errors/warnings
MSG_ERR_ANALISI_COLLOQUIO = "❌ Errore durante l'analisi del colloquio"
MSG_WARN_VERIFICA_TESTO_E_API = "⚠️ Verifica che il testo del colloquio sia valido e che l'API Gemini sia configurata correttamente."

# No-analysis fallback (save/update flows)
MSG_INFO_SALVATO_SENZA_ANALISI = "⚠️ Il colloquio è stato salvato ma senza analisi."
MSG_INFO_SALVATO_SENZA_ANALISI_STORICO = "⚠️ Il colloquio è stato salvato ma senza analisi. Puoi provare ad analizzarlo manualmente dallo storico."
MSG_INFO_AGGIORNATO_SENZA_ANALISI = "⚠️ Il colloquio è stato aggiornato ma senza analisi."
MSG_INFO_AGGIORNATO_SENZA_ANALISI_STORICO = "⚠️ Il colloquio è stato aggiornato ma senza analisi. Puoi provare ad analizzarlo manualmente dallo storico."

# Incomplete analysis warnings
MSG_WARN_SALVATO_ANALISI_NON_COMPLETATA = "⚠️ Il colloquio è stato salvato ma l'analisi non è stata completata. Puoi provare ad analizzarlo manualmente dallo storico."
MSG_WARN_AGGIORNATO_ANALISI_NON_COMPLETATA = "⚠️ Il colloquio è stato aggiornato ma l'analisi non è stata completata. Puoi riprovare con Riprendi analisi o dallo storico."

# Token / truncation hard-fail (calm operator copy — no HARD FAIL scare)
MSG_TOKEN_FAIL_CALM = (
    "**Analisi interrotta** — La risposta dell'AI è risultata troppo lunga o incompleta. "
    "Il colloquio resta salvato: i tuoi dati non sono andati persi."
)
MSG_TOKEN_FAIL_INVITO = (
    "Puoi riprendere quando vuoi: Riprendi analisi riesegue sullo stesso testo."
)

# Prerequisite errors
MSG_ERR_SERVIZIO_ANALISI_NON_DISPONIBILE = "❌ Servizio di analisi non disponibile"
MSG_ERR_API_KEY_NON_CONFIGURATA = "❌ API Key Gemini non configurata. Configura la chiave nelle impostazioni."

# Analysis lock messages
MSG_WARN_ANALISI_GIA_IN_CORSO = "⏳ Analisi già in corso, attendere il completamento..."
MSG_INFO_RESET_ANALISI_BLOCCATA = "💡 Se l'analisi è bloccata, usa il pulsante '🔄 Reset Analisi' sopra il form per resettarla."
