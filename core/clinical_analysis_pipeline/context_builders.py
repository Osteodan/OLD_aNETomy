# -*- coding: utf-8 -*-
"""Costruzione contesto prompt condiviso (anchor, CORE, storico, apprendimenti)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class CodificaContextParams:
    """Parametri per ``build_codifica_supplementare_context``."""

    paziente_id: str
    colloquio_id: Optional[int]
    testo_per_soap: str
    modalita_classificazione: str
    include_evolutivo: bool
    is_primo_colloquio: bool = False
    storia_evolutiva: str = ""
    apprendimenti_testo: str = ""
    step2_reminder: str = ""
    red_flags_prompt: str = ""
    allow_cross_colloquio_anchor: bool = False
    light_minimal: bool = False


@dataclass
class CodificaContextBlocks:
    """Blocchi testuali già formattati (per prompt monolitico o phased)."""

    supplementare: str
    anamnesi_blocco: str
    storico_blocco: str
    core_blocco: str
    anchor_blocco: str
    objective_anchor_blocco: str
    storia_blocco: str


def _join_blocks(*parts: str) -> str:
    return "\n\n".join(p for p in parts if (p or "").strip())


def build_codifica_supplementare_context(
    gemini_svc: Any,
    params: CodificaContextParams,
) -> CodificaContextBlocks:
    """
    Unifica la costruzione del contesto oggi duplicata in intelligente/evolutivo.
    ``gemini_svc`` è un'istanza ``GeminiService``.
    """
    paziente_id = params.paziente_id
    colloquio_id = params.colloquio_id
    modalita = (params.modalita_classificazione or "standard").strip().lower()

    analisi_anchor, anchor_blocco, _stesso = gemini_svc._risolvi_analisi_anchor_icd(
        paziente_id,
        colloquio_id,
        params.is_primo_colloquio,
        params.modalita_classificazione,
        allow_cross_colloquio=params.allow_cross_colloquio_anchor,
    )
    anchor_blocco = (anchor_blocco or "").strip()
    if anchor_blocco:
        anchor_blocco = f"{anchor_blocco}\n\n"

    anamnesi_blocco = ""
    objective_anchor_blocco = ""
    try:
        from core.prompt_blocchi_paziente import (
            formatta_blocco_anamnesi_persistente,
            serializza_objective_anchor_da_analisi,
        )

        anamnesi_blocco = (
            formatta_blocco_anamnesi_persistente(
                gemini_svc._carica_anamnesi_persistente_paziente(paziente_id)
            )
            or ""
        )
        if analisi_anchor:
            objective_anchor_blocco = (
                serializza_objective_anchor_da_analisi(analisi_anchor) or ""
            )
    except Exception as e:
        logger.warning("Blocchi paziente non applicati: %s", e)

    core_blocco = ""
    try:
        from core.anamnesi_master_core import carica_master_dict
        from core.config import Config as _CfgCore
        from core.prompt_blocchi_paziente import formatta_blocco_core_anamnesi_master

        if (
            getattr(_CfgCore, "CORE_ANAMNESI_MASTER_ENABLED", True)
            and getattr(gemini_svc, "colloquio_model", None)
            and getattr(gemini_svc.colloquio_model, "db", None)
        ):
            core_blocco = (
                formatta_blocco_core_anamnesi_master(
                    carica_master_dict(gemini_svc.colloquio_model.db, paziente_id)
                )
                or ""
            )
    except Exception:
        pass

    storico_blocco = ""
    try:
        from core.config import Config as _CfgHist
        from core.prompt_storico_clinico import formatta_blocco_cronologia_soap_pregresso

        skip_hist = False
        if (
            getattr(_CfgHist, "SOAP_REANALISI_NO_HISTORY", True)
            and getattr(gemini_svc, "analisi_model", None)
            and colloquio_id
        ):
            try:
                if gemini_svc.analisi_model.get_ultima_analisi_per_colloquio(colloquio_id):
                    skip_hist = True
            except Exception:
                pass
        if (
            not skip_hist
            and getattr(_CfgHist, "PROMPT_SOAP_HISTORY_ENABLED", True)
            and getattr(gemini_svc, "colloquio_model", None)
            and getattr(gemini_svc.colloquio_model, "db", None)
        ):
            storico_blocco = (
                formatta_blocco_cronologia_soap_pregresso(
                    gemini_svc.colloquio_model.db,
                    paziente_id,
                    colloquio_id_corrente=colloquio_id,
                    limit=5,
                )
                or ""
            )
    except Exception as e:
        logger.warning("Cronologia SOAP non iniettata: %s", e)

    # Antropometria anagrafica + sintesi strumentali/clinici (sempre, se DB disponibile)
    cartella_blocco = ""
    try:
        from core.paziente_contesto_clinico import build_blocchi_contesto_cartella_paziente

        _db_cart = (
            getattr(gemini_svc.colloquio_model, "db", None)
            if getattr(gemini_svc, "colloquio_model", None)
            else None
        )
        if _db_cart and paziente_id:
            cartella_blocco, _, _ = build_blocchi_contesto_cartella_paziente(
                _db_cart, paziente_id
            )
    except Exception as e:
        logger.warning("Contesto cartella (antropometria/strumentali) non iniettato: %s", e)

    def _fmt(b: str) -> str:
        b = (b or "").strip()
        return f"{b}\n\n" if b else ""

    ana = _fmt(anamnesi_blocco)
    sto = _fmt(storico_blocco)
    cor = _fmt(core_blocco)
    anc = anchor_blocco if anchor_blocco.endswith("\n\n") else _fmt(anchor_blocco)
    obj = _fmt(objective_anchor_blocco)
    cart = _fmt(cartella_blocco)
    storia = _fmt(params.storia_evolutiva) if params.include_evolutivo else ""

    apps_txt = params.apprendimenti_testo
    sto_txt = storico_blocco
    if params.light_minimal:
        try:
            from core.config import Config as _CfgLight

            if getattr(_CfgLight, "STEP2_LIGHT_SKIP_APPRENDIMENTI", True):
                apps_txt = ""
            sto_txt = ""
        except Exception:
            apps_txt = ""
            sto_txt = ""
        sto = _fmt(sto_txt)

    supplementare = _join_blocks(
        apps_txt,
        params.red_flags_prompt,
        params.step2_reminder,
        cart,
        f"{ana}{sto}{cor}{anc}{obj}".strip(),
        storia,
    )
    if params.light_minimal:
        try:
            from core.config import Config as _CfgCap

            cap = int(getattr(_CfgCap, "STEP2_LIGHT_SUPPLEMENT_MAX_CHARS", 8000) or 8000)
            if cap > 0 and len(supplementare) > cap:
                supplementare = supplementare[:cap] + "\n…[contesto troncato per codifica leggera]…"
        except Exception:
            pass

    return CodificaContextBlocks(
        supplementare=supplementare,
        anamnesi_blocco=anamnesi_blocco,
        storico_blocco=storico_blocco,
        core_blocco=core_blocco,
        anchor_blocco=anchor_blocco,
        objective_anchor_blocco=objective_anchor_blocco,
        storia_blocco=params.storia_evolutiva,
    )


def load_apprendimenti_text(gemini_svc: Any, testo_per_soap: str) -> str:
    try:
        from features.evolutive_analysis import EvolutiveAnalysis

        ev = EvolutiveAnalysis(
            gemini_svc.colloquio_model.db if gemini_svc.colloquio_model else None
        )
        apps = ev.carica_apprendimenti_rilevanti(
            testo_per_soap,
            tipo_contenuto="analisi_soap",
            limit=getattr(gemini_svc, "APPRENDIMENTI_PROMPT_LIMIT", 5),
        )
        if not apps:
            return ""
        out = (
            "\n\n**═══════════════════════════════════════════════════════════════════════════════════**\n"
            "**ESEMPI CORRETTI DAL SISTEMA DI APPRENDIMENTO:**\n"
            "**═══════════════════════════════════════════════════════════════════════════════════**\n\n"
        )
        for idx, app in enumerate(apps, 1):
            out += f"**Esempio {idx}:** {app}\n\n"
        out += "**Usa questi esempi come riferimento per migliorare la qualità dell'analisi.**\n"
        return out
    except Exception:
        return ""
