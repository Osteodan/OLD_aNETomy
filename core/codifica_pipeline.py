# -*- coding: utf-8 -*-
"""
Pipeline codici: AI → tabella MMS locale (PDF) → WHO se necessario; passo vincolante solo la verifica finale operatore.
Metadati salvati in ogni voce di codici_icd (JSON in analisi).
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, List, Optional

from core.codici_classificazione_filtro import VERIFICATO_MAPPA_LEGACY_KEY

# Campo opzionale sulle righe JSON: analisi colloquio in modalità «codifica differita».
SOLO_SUGGERIMENTO_KEY = "solo_suggerimento_post_analisi"


def _voce_protetta_da_defer_ai(c: dict) -> bool:
    """True se la voce va preservata (non demota a solo-suggerimento).

    Seduta successiva / rianalisi: le voci già confermate o riportate dallo storico
    non devono tornare «da verificare» solo perché DEFER_AI_ICD è attivo.
    """
    if c.get("confermato_umano") or str(c.get("stato_pipeline") or "").strip().lower() == (
        "confermato_umano"
    ):
        return True
    if c.get("ripreso_da_seduta_precedente") or c.get("ripreso_da_rianalisi_stesso_colloquio"):
        return True
    if c.get("riporto_baseline_storico"):
        return True
    orig = str(c.get("origine_continuita") or "").strip().lower()
    if orig in ("seduta_precedente", "baseline_storico", "rianalisi"):
        return True
    try:
        from core.codici_lock_operatore import voce_lock_operatore

        if voce_lock_operatore(c):
            return True
    except Exception:
        pass
    return False


def converti_codici_ai_in_solo_suggerimenti(codici: Any) -> Any:
    """
    Dopo l'output del modello: rimuove codici ufficiali e metadati WHO/MMS così che restino
    solo testi clinici / VAS / collegamenti problema da completare nella pagina Codici & VAS.

    Non tocca voci già confermate / riportate da seduta precedente (continuità Codici).
    Preserva ``testo_originale`` / ``concetto_normalizzato`` e sanitizza titoli patogenetici spurî.
    """
    import copy

    if not isinstance(codici, list):
        return codici
    out: List[Any] = []
    for c in codici:
        if not isinstance(c, dict):
            out.append(c)
            continue
        if _voce_protetta_da_defer_ai(c):
            out.append(copy.deepcopy(c))
            continue
        d = copy.deepcopy(c)
        for k in (
            "codice_icd11",
            "codice",
            "codice_osics",
            "link_who",
            "browserUrl",
            "verificato_who",
            "salta_verifica_who",
            "verificato_lookup_locale",
            VERIFICATO_MAPPA_LEGACY_KEY,
            "descrizione_who",
            "fonte_riconoscimento_codice",
        ):
            d.pop(k, None)
        d["origine_codifica"] = "suggerimento_ai"
        d["stato_pipeline"] = "in_attesa_codifica_who_osiics"
        d["confermato_umano"] = False
        d[SOLO_SUGGERIMENTO_KEY] = True
        d["pipeline_nota"] = (
            "Suggerimento da analisi colloquio: codice ICD/ICF/OSIICS da attribuire "
            "in Codici & VAS (WHO / OSIICS)."
        )
        try:
            from core.codici_oms_associazione import (
                oms_associazione_strict_enabled,
                sanitizza_condizione_ai_spuria,
            )

            if oms_associazione_strict_enabled():
                d = sanitizza_condizione_ai_spuria(d)
                # Dopo sanitizza, se non c'è chiarimento dedicato, resta in attesa codifica.
                if str(d.get("stato_pipeline") or "") not in (
                    "chiarimento_necessario",
                    "nessuna_corrispondenza_adeguata",
                ):
                    d["stato_pipeline"] = "in_attesa_codifica_who_osiics"
        except Exception:
            pass
        out.append(d)
    return out


def prepara_codici_dopo_ai(codici: Any) -> Any:
    """Dopo l'output del modello: origine AI, stato iniziale, non ancora confermato dall'operatore."""
    if not isinstance(codici, list):
        return codici
    for c in codici:
        if not isinstance(c, dict):
            continue
        c.setdefault("origine_codifica", "ai")
        c.setdefault("stato_pipeline", "ai_proposto")
        c.setdefault("confermato_umano", False)
        try:
            from core.codici_oms_associazione import (
                oms_associazione_strict_enabled,
                sanitizza_condizione_ai_spuria,
            )

            if oms_associazione_strict_enabled():
                fixed = sanitizza_condizione_ai_spuria(c)
                c.clear()
                c.update(fixed)
        except Exception:
            pass
    return codici


def applica_riconoscimento_locale_icd11_prima_who(codici: Any) -> Any:
    """
    Per voci ICD-11 MMS (non ICF): se il codice proposto dall'AI esiste nella tabella locale
    (CSV da PDF print WHO), imposta titolo EN e salta la verifica WHO salvo ANETOMY_FORZA_WHO_DOPO_LOCALE.
    """
    if not isinstance(codici, list):
        return codici
    forza_who = os.getenv("ANETOMY_FORZA_WHO_DOPO_LOCALE", "").lower() in (
        "1",
        "true",
        "yes",
    )
    try:
        from core.icd11_mms_local_lookup import get_icd11_mms_local_lookup
        from services.who_service import WHOService

        look = get_icd11_mms_local_lookup()
    except Exception:
        return codici
    if not look.is_available():
        return codici
    for c in codici:
        if not isinstance(c, dict):
            continue
        _raw = c.get("codice_icd11")
        if _raw is None or (isinstance(_raw, str) and not _raw.strip()):
            _raw = c.get("codice")
        codice_str = str(_raw).strip() if _raw not in (None, "") else ""
        if not codice_str or codice_str.upper() in ("N/A", "N/D"):
            continue
        if WHOService._voce_classificazione_is_icf(c, codice_str):
            continue
        row = look.get_exact(codice_str)
        if not row:
            continue
        c["codice_icd11"] = row["codice"]
        c["descrizione_who"] = row["descrizione"]
        c["verificato_lookup_locale"] = True
        c["fonte_riconoscimento_codice"] = "mms_tabella_pdf_en"
        c["pipeline_nota"] = (
            "Titolo MMS (EN) dalla tabella locale (PDF print ICD-11). "
            "WHO API non chiamata salvo variabile ANETOMY_FORZA_WHO_DOPO_LOCALE=1."
        )
        if not forza_who:
            c["salta_verifica_who"] = True
    return codici


def aggiorna_stato_pipeline_dopo_who(
    codici: Any, modalita_classificazione: str = "standard"
) -> Any:
    """
    Dopo verifica_codici_con_who_api: aggiorna stato_pipeline in base a verificato_who.
    In modalità sportiva (OSIICS) la WHO ICD non viene usata → stato dedicato.
    """
    if not isinstance(codici, list):
        return codici
    mod = (modalita_classificazione or "standard").strip().lower()
    is_sport = mod == "sportiva" or "sportiva" in mod
    for c in codici:
        if not isinstance(c, dict):
            continue
        if is_sport:
            c["stato_pipeline"] = "who_non_applicabile"
            c.setdefault(
                "pipeline_nota",
                "OSIICS: verifica ICD/WHO non applicata in modalità sportiva",
            )
            continue
        if c.get("salta_verifica_who") and c.get("verificato_lookup_locale"):
            c["stato_pipeline"] = "mms_locale_ok"
            continue
        v = c.get("verificato_who")
        if v is True:
            c["stato_pipeline"] = "who_verificato"
        elif v is False:
            c["stato_pipeline"] = "who_non_verificato"
        elif v == "errore":
            c["stato_pipeline"] = "who_errore"
        else:
            c["stato_pipeline"] = "who_non_verificato"
    return codici


def marca_conferma_umana_su_codici(
    codici: Any, timestamp_iso: Optional[str] = None
) -> Any:
    """Solo dopo la validazione formale dell'analisi (checkbox); non su salvataggi ICD di routine."""
    if not isinstance(codici, list):
        return codici
    ts = timestamp_iso
    if not ts:
        ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    for c in codici:
        if not isinstance(c, dict):
            continue
        c["confermato_umano"] = True
        c["data_conferma_umana"] = ts
        c["stato_pipeline"] = "confermato_umano"
    return codici


def tag_codice_manuale_who(codice: dict) -> dict:
    """Codice aggiunto/applicato dalla ricerca WHO in dashboard (non dall'AI)."""
    if not isinstance(codice, dict):
        return codice
    # Su riga già auto-estratta: forza marcatura operatore (setdefault non basta).
    codice["origine_codifica"] = "manuale_who"
    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    if fc not in ("operatore", "manuale_who"):
        codice["fonte_codifica"] = "operatore"
    codice.setdefault("stato_pipeline", "who_verificato")
    codice.setdefault("confermato_umano", False)
    # Scelto da elenco WHO in UI = risoluzione su namespace ufficiale
    codice.setdefault("verificato_who", True)
    return codice


def stato_pipeline_effettivo(codice: dict) -> str:
    """
    Stato normalizzato per UI, anche su JSON salvati prima dell'introduzione dei metadati pipeline.
    """
    if not isinstance(codice, dict):
        return ""
    if codice.get("confermato_umano") or (codice.get("stato_pipeline") or "").lower() == "confermato_umano":
        return "confermato_umano"
    sp = (codice.get("stato_pipeline") or "").strip().lower()
    if sp:
        return sp
    v = codice.get("verificato_who")
    if v is True:
        return "who_verificato"
    if v is False:
        return "who_non_verificato"
    if v == "errore":
        return "who_errore"
    return "legacy_metadati_assenti"
