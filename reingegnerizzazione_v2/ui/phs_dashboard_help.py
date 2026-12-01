# -*- coding: utf-8 -*-
"""Testi guida PHS per la dashboard (tooltip + pannello informativo)."""

from __future__ import annotations

import streamlit as st

PHS_METRIC_HELP = (
    "PHS (Perceived Health Score): salute percepita generale 0–10 "
    "(10 = ottima, 0 = pessima). Migliora se **sale**. "
    "Distinto dal VAS condizione (intensità per singolo codice ICD)."
)

PHS_SLIDER_HELP = (
    "Salute percepita generale del paziente. Non è la media del dolore/VAS distrettuali. "
    "In assenza di frasi esplicite nel colloquio il sistema può usare il valore predefinito 5 — "
    "correggilo qui se necessario."
)


def render_phs_guida_expander(*, key_suffix: str = "", expanded: bool = False) -> None:
    """Pannello guida accanto alle metriche PHS in dashboard."""
    suffix = f"_{key_suffix}" if key_suffix else ""
    with st.expander("ℹ️ Come si determina il PHS?", expanded=expanded):
        st.markdown(
            """
**PHS** = *Perceived Health Score* (campo `assessment.vah` / `phs`): percezione della **salute generale**,
non l’intensità del dolore su un distretto.

**Non confondere con:**
- **VAS condizione** (`codici_icd[].vas_condizione`) → gravità/intensità **per ogni condizione**; migliora se **scende**.
- **VAS medio P1** → media dei VAS condizione sulle condizioni attuali; **non** è il PHS.

---

**Ordine di priorità (calcolo automatico)**

1. **Frasi esplicite** nel colloquio o nello Step 1, ad es.:
   - numeriche: «PHS 7/10», «salute percepita 8», «la mia salute in generale è 6/10»
   - qualitative: «mi sento bene» → ~7.5 · «sto malissimo / non sto bene in generale» → ~2.5
2. **Metriche vitali** AI con tipo PHS / salute percepita (se presenti).
3. **Seduta evolutiva** (se non c’è estrazione diretta):
   - «meglio / salute migliorata in generale» → PHS seduta precedente **+1**
   - «peggio in generale» → PHS precedente **−1**
   - altrimenti → **mantiene** il PHS della seduta precedente
4. **Valore AI / template** o, se mancano segnali, **default 5**.

---

**Cosa non influenza il PHS**

- VAS dolore distrettuale («lombalgia 8/10»)
- Media VAS P1, codici ICD, SCC, priorità clinica, limitazioni in O

Se nel colloquio si parla **solo** di sintomi locali, è normale che resti al valore predefinito finché non compare
una frase sulla salute **generale** o finché non lo imposti manualmente.

---

**Suggerimenti pratici**

- In seduta, chiedere esplicitamente: *«In generale, come valuta la sua salute da 0 a 10?»*
- In **Modifica**, usa lo slider PHS per correggere un valore automatico non adeguato.
- Il trend PHS è **opposto** al VAS condizione: PHS che **sale** = salute percepita migliore.
            """
        )


def phs_fonte_caption(assessment: dict | None) -> str | None:
    """Breve didascalia sulla fonte del PHS salvato (se tracciata)."""
    if not isinstance(assessment, dict):
        return None
    fonte = str(assessment.get("_phs_fonte_seduta") or "").strip()
    if not fonte:
        return None
    labels = {
        "esplicito": "estratto dal testo colloquio/Step 1",
        "qualitativo": "inferito da frasi sulla salute generale",
        "gemini": "metriche vitali AI",
        "evoluzione": "aggiornato da evoluzione vs seduta precedente",
        "precedente": "ereditato dalla seduta precedente",
        "gemini_soap": "proposto da AI SOAP (verifica se plausibile)",
        "default": "valore predefinito (5) — nessun segnale esplicito trovato",
    }
    return labels.get(fonte, fonte)
