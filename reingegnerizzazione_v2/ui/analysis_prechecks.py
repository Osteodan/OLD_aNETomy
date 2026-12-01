from __future__ import annotations

import streamlit as st

from reingegnerizzazione_v2.ui.analysis_messages import (
    MSG_INFO_RESET_ANALISI_BLOCCATA,
    MSG_WARN_ANALISI_GIA_IN_CORSO,
)
from reingegnerizzazione_v2.ui.session_keys import KEY_ANALISI_IN_CORSO


def check_precondizioni_salva_e_analizza(
    *,
    user_role: str,
    user_fase: str,
    paziente_id: str,
    db,
) -> bool:
    """
    Verifica precondizioni UI del flusso salva+analizza.
    Ritorna True se si puo procedere, False altrimenti.
    """
    from core.api_key_manager import APIKeyManager

    api_key = APIKeyManager.get_gemini_api_key()
    if not api_key:
        st.error("❌ **API Key Gemini non configurata**")
        st.warning(
            f"""
                ⚠️ **È necessario configurare l'API Key di Google Gemini**

                Per utilizzare le funzionalità di analisi AI, devi:
                1. Ottenere una **API Key di Google Gemini** dal tuo account Google Cloud
                2. Configurare l'API Key nel tuo profilo utente

                **Come configurare:**
                1. Vai alla sezione **{'👤 Il Mio Profilo' if user_role in ['operatore', 'supervisore'] else '👥 Gestione Utenti'}**
                2. Modifica il tuo profilo utente
                3. Inserisci la tua **API Key Gemini** nel campo dedicato
                4. Salva le modifiche

                **Nota:** L'API Key è crittografata e salvata in modo sicuro nel database.
                """
        )
        nome_pagina = "👤 Il Mio Profilo" if user_role in ["operatore", "supervisore"] else "👥 Gestione Utenti"
        st.info(f"📍 Vai alla sezione **{nome_pagina}** → **Modifica Profilo** per configurare l'API Key.")
        return False

    if user_fase == "Fase 2":
        from core.config import Config
        from core.privacy_anonymizer import ConsentManager

        consent_manager = ConsentManager(db)
        consenso_valido = consent_manager.verifica_consenso_ai(
            paziente_id,
            versione_informativa_richiesta=Config.VERSIONE_INFORMATIVA_PRIVACY,
        )
        if not consenso_valido:
            st.error("❌ **Consenso informato mancante o non valido**")
            st.warning(
                """
                    ⚠️ **È necessario ottenere il consenso informato del partecipante alla ricerca**

                    Prima di procedere con l'elaborazione AI, devi:
                    1. Ottenere il consenso informato del partecipante (conforme al protocollo di ricerca)
                    2. Registrare il consenso nel sistema (App Clinica alla registrazione del paziente, oppure App Anagrafica nella scheda Consensi)

                    **Nota:** In Fase 1 (Sandbox) non è richiesto consenso perché si utilizzano solo dati sintetici. L'operatore è responsabile dell'uso corretto; l'APS non risponde di uso non conforme.
                    """
            )
            st.info("📍 Vai alla sezione del paziente per registrare il consenso informato.")
            return False

    if st.session_state.get(KEY_ANALISI_IN_CORSO, False):
        st.warning(MSG_WARN_ANALISI_GIA_IN_CORSO)
        st.info(MSG_INFO_RESET_ANALISI_BLOCCATA)
        return False

    return True
