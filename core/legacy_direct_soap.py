# -*- coding: utf-8 -*-
"""
Analisi diretta grezzo → SOAP (opt-in / fallback).

Default OFF (`ANETOMY_LEGACY_DIRECT_SOAP=0`): pipeline Step 1-first
(grezzo → inventario Step 1 → SOAP, con grezzo come evidence).

Con `ANETOMY_LEGACY_DIRECT_SOAP=1`:
- una chiamata Gemini SOAP sul grezzo (troncato, default ~16k caratteri)
  solo senza grezzo utilizzabile, oppure con ``ANETOMY_LEGACY_DIRECT_FORCE=1``;
- con grezzo ≥~500 char Step 1 resta obbligatorio (salvo FORCE);
- Gemini può produrre ``trascrizione_clinica_organizzata`` dal grezzo
  → salvata in `testo_colloquio_pulito`.
"""

from __future__ import annotations


def is_legacy_direct_soap_enabled() -> bool:
    from core.config import Config

    return bool(getattr(Config, "LEGACY_DIRECT_SOAP_ENABLED", False))


# Nota architetturale (Step 1 vs grezzo):
# In direct mode Gemini deve riempire anche ``trascrizione_clinica_organizzata``
# DAL GREZZO. Il pulito non va più ricostruito solo dai box SOAP (fonte di
# scollamento grezzo↔Step1 come in SOAP_288).


def legacy_direct_soap_char_limit() -> int:
    from core.config import Config

    return int(getattr(Config, "LEGACY_DIRECT_SOAP_CHAR_LIMIT", 16000) or 16000)


def text_for_gemini_direct(testo_proc: str) -> str:
    """Tronca la trascrizione anonimizzata per il prompt SOAP (default 16k; head+tail)."""
    body = (testo_proc or "").strip()
    if not body:
        return ""
    from core.clinical_text_truncation import trunca_testo_preservando_note_operatore

    return trunca_testo_preservando_note_operatore(body, legacy_direct_soap_char_limit())


def effective_use_step1_soap_body(*, step1_applied: bool, use_step1_soap: bool) -> bool:
    # Se Step 1 è stato applicato (anche con flag legacy ON + grezzo), usa il body.
    return bool(use_step1_soap and step1_applied)


def legacy_analisi_modalita() -> str:
    """Come versione online: evolutiva (gestisce internamente il primo colloquio)."""
    from core.config import Config

    if getattr(Config, "LEGACY_FORCE_EVOLUTIVA", True):
        return "evolutiva"
    return "intelligente"


def colloquio_input_label_legacy() -> bool:
    return is_legacy_direct_soap_enabled()


def format_intelligente_colloquio_intro(
    testo: str,
    *,
    contiene_note_operatore: bool,
) -> str:
    """Blocco privacy + testo colloquio per prompt intelligente full."""
    t = (testo or "").strip()
    rc_blk = ""
    try:
        from core.resoconto_clinico import istruzioni_prompt_resoconto_clinico

        rc_blk = (istruzioni_prompt_resoconto_clinico(t) or "").strip()
    except Exception:
        rc_blk = ""
    try:
        from core.soap_browser_path import (
            format_browser_colloquio_intro,
            soap_browser_path_enabled,
        )

        if soap_browser_path_enabled():
            intro = format_browser_colloquio_intro(
                t, contiene_note_operatore=contiene_note_operatore
            )
            if rc_blk:
                return f"{rc_blk}\n\n{intro}"
            return intro
    except Exception:
        pass
    if is_legacy_direct_soap_enabled():
        note_blk = ""
        if contiene_note_operatore:
            note_blk = """
💡 **NOTE AGGIUNTIVE DELL'OPERATORE PRESENTI:**
Le note aggiuntive dell'operatore forniscono contesto aggiuntivo o osservazioni cliniche.
Considerale nel contesto dell'analisi, ma distingui tra informazioni del colloquio e note dell'operatore.
"""
        label = (
            "RESOCONTO CLINICO TERAPISTA (DE-IDENTIFICATO):"
            if rc_blk
            else "COLLOQUIO CLINICO (DE-IDENTIFICATO):"
        )
        rc_prefix = f"{rc_blk}\n\n" if rc_blk else ""
        return f"""{rc_prefix}**NOTA PRIVACY:** Il testo seguente è stato de-identificato per proteggere la privacy.
Contiene solo informazioni cliniche anonime. Analizza SOLO le informazioni cliniche.

{label}
"{t}"
{note_blk}
COMPITO:
1. Analizza il testo (può essere colloquiale, con errori, dialettale, trascrizione automatica)
   - Se il transcript ha tagli/refusi, ricostruisci il senso clinico in forma chiara e coerente. Priorità: accuratezza clinica, cronologia e funzionalità; evita sia il copia-incolla rumoroso sia la parafrasi eccessivamente rigida.
2. Estrai **tutti** i fatti clinicamente rilevanti (sintomi, remota, referti, esame, piano esplicito) e smistali nelle sezioni SOAP corrette
3. Genera analisi SOAP completa: **S** solo voce paziente; **O** solo esame; **A** sintesi senza inventare; **P** solo se detto
4. Lateralità in S solo se dichiarata dal paziente; comandi «destro/sinistro» in seduta → O
5. Identifica le condizioni/sintomi principali
6. Per ogni condizione, suggerisci il codice ICD-11 o ICF più appropriato (con `fonte_codifica` e `sezione_ui` corretti)
7. Considera il CONTESTO completo, cronologia, gravità, impatto funzionale
8. In **Plan → interventi_in_seduta** riporta le **tecniche terapeutiche eseguite o indicate** (mobilizzazione, manipolazione, rilascio, esercizi guidati, ecc.) con distretto/lato — **non** riscrivere in P gli esami/valutazioni già in Obiettivo

"""
    note_op = ""
    if contiene_note_operatore:
        note_op = """
💡 **NOTE AGGIUNTIVE DELL'OPERATORE PRESENTI:**
Le note operatore integrano il colloquio: usa anche qui ROM/test/stabilità osservati per **`objective.limitazioni_funzionali`** e struttura **`objective.disfunzioni_somatiche`** con `Nome_Nodo` dalla tabella anatomica quando possibile.
Considerale nel contesto dell'analisi, ma distingui tra informazioni del colloquio e note dell'operatore.
"""
    label = (
        "RESOCONTO CLINICO TERAPISTA (DE-IDENTIFICATO — estratto Step 1):"
        if rc_blk
        else "COLLOQUIO CLINICO (DE-IDENTIFICATO — estratto Step 1):"
    )
    rc_prefix = f"{rc_blk}\n\n" if rc_blk else ""
    return f"""{rc_prefix}**NOTA PRIVACY:** Il testo seguente è stato de-identificato ed è un **estratto clinico ad alta densità (Step 1)**.
Contiene solo informazioni cliniche anonime. Analizza SOLO le informazioni cliniche.

{label}
"{t}"
{note_op}
COMPITO:
1. Analizza il testo (può essere colloquiale, con errori, dialettale, trascrizione automatica)
2. Estrai informazioni cliniche rilevanti
3. Genera analisi SOAP completa e dettagliata
4. Identifica le condizioni/sintomi principali
5. Per ogni condizione, suggerisci il codice ICD-11 o ICF più appropriato
6. Considera il CONTESTO completo, cronologia, gravità, impatto funzionale

"""


def format_evolutivo_colloquio_header(
    *,
    primo_colloquio: bool,
    contiene_note_operatore: bool,
    testo_colloquio: str = "",
) -> tuple[str, str]:
    """
    Returns (section_title, privacy_note_line) for evolutivo prompt blocks.
    """
    rc_blk = ""
    try:
        from core.resoconto_clinico import istruzioni_prompt_resoconto_clinico

        rc_blk = (istruzioni_prompt_resoconto_clinico(testo_colloquio or "") or "").strip()
    except Exception:
        rc_blk = ""
    try:
        from core.soap_browser_path import (
            format_browser_evolutivo_header,
            soap_browser_path_enabled,
        )

        if soap_browser_path_enabled():
            title, privacy = format_browser_evolutivo_header(
                primo_colloquio=primo_colloquio
            )
            if rc_blk:
                if rc_blk:
                    title = (
                        "**RESOCONTO CLINICO DA ANALIZZARE (PRIMO):**"
                        if primo_colloquio
                        else "**RESOCONTO CLINICO DA ANALIZZARE:**"
                    )
                privacy = f"{rc_blk}\n\n{privacy}"
            return title, privacy
    except Exception:
        pass
    if is_legacy_direct_soap_enabled():
        if rc_blk:
            title = (
                "**RESOCONTO CLINICO DA ANALIZZARE (PRIMO):**"
                if primo_colloquio
                else "**RESOCONTO CLINICO DA ANALIZZARE:**"
            )
        elif primo_colloquio:
            title = "**COLLOQUIO DA ANALIZZARE (PRIMO COLLOQUIO):**"
        else:
            title = "**NUOVO COLLOQUIO DA ANALIZZARE:**"
        privacy = (
            "**NOTA PRIVACY:** Testo de-identificato. Analizza SOLO le informazioni cliniche."
        )
        if rc_blk:
            privacy = f"{rc_blk}\n\n{privacy}"
        return title, privacy
    if rc_blk:
        title = (
            "**RESOCONTO CLINICO DA ANALIZZARE (PRIMO — estratto Step 1):**"
            if primo_colloquio
            else "**RESOCONTO CLINICO DA ANALIZZARE (estratto Step 1):**"
        )
    elif primo_colloquio:
        title = "**COLLOQUIO DA ANALIZZARE (PRIMO COLLOQUIO — estratto clinico Step 1):**"
    else:
        title = "**NUOVO COLLOQUIO DA ANALIZZARE (estratto clinico Step 1):**"
    privacy = (
        "**NOTA PRIVACY:** Testo de-identificato e già distillato (Step 1): "
        "solo contenuto clinicamente rilevante.\nAnalizza SOLO le informazioni cliniche."
    )
    if rc_blk:
        privacy = f"{rc_blk}\n\n{privacy}"
    return title, privacy
