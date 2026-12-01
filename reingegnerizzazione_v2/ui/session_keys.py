from __future__ import annotations

# Colloquio/analisi flow keys
KEY_COLLOQUIO_DA_VISUALIZZARE = "colloquio_da_visualizzare"
KEY_COLLOQUIO_DA_CARICARE_ANALISI = "colloquio_da_caricare_analisi"
KEY_ANALISI_IN_CORSO = "_analisi_in_corso"
# Bozza estrazione (ETL cognitivo) in attesa di conferma medico prima di persistere analisi / alimentare statistica
KEY_ANALISI_ESTRAZIONE_DA_VALIDARE = "_analisi_estrazione_da_validare"
KEY_PROFILO_ANALISI_PENDING = "_profilo_analisi_pending"
# Calm stop after MAX_TOKENS / truncated S+O / browser_grezzo HARD FAIL → Riprendi
KEY_SOAP_TOKEN_FAIL_RETRY = "_soap_token_fail_retry"
KEY_MOSTRA_STORICO_COLLOQUI = "mostra_storico_colloqui"
KEY_TEMPLATE_USED_FOR_COLLOQUIO = "template_used_for_colloquio"
