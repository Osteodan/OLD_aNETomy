# -*- coding: utf-8 -*-
"""
Interruttore unico per le **regole SOAP sperimentali** introdotte in prova.

Default **attivo** (filoni A e regole collegate):
  - sezione A «a filoni» (``ABILITA_FILONI_A``)
  - continuità evolutiva tra sedute
  - filtro comorbidità negate
  - priorità motivo per salienza + normalizzatore chiarezza S

Per disattivare: ``ANETOMY_SOAP_REGOLE_EVOLUTIVE=0``
(o in Streamlit secrets: ``soap_regole_evolutive: false``).
"""
from __future__ import annotations

import os


def soap_regole_evolutive_abilitate() -> bool:
    v = str(os.getenv("ANETOMY_SOAP_REGOLE_EVOLUTIVE", "1")).strip().lower()
    if v in ("0", "false", "no", "off"):
        return False
    if v in ("1", "true", "yes", "on"):
        return True
    # Streamlit secrets (opzionale)
    try:
        import streamlit as st

        if hasattr(st, "secrets") and st.secrets is not None:
            sec = st.secrets.get("soap_regole_evolutive")
            if sec is not None:
                return str(sec).strip().lower() in ("1", "true", "yes", "on")
    except Exception:
        pass
    return False
