# -*- coding: utf-8 -*-
"""Quarantena writer Anamnesi / ciclo S↔P2 (non SSOT).

Decisione prodotto (2026-09): stop pezze APR; ``anamnesis_atoms`` resta shadow-only.
Preferiamo **rompere in modo chiaro** (Anamnesi vuota o solo prosa grezzo/Step1)
piuttosto che un ciclo soft-ripopola/allinea che finge completezza.

Flag
----
``ANAMNESIS_LEGACY_WRITERS`` — default ``0`` = quarantena ON (legacy spenti).
Imposta ``1`` / ``true`` / ``yes`` / ``on`` per riaccendere i writer sotto.

KEEP (non spegnere — infrastruttura / path solidi abbastanza)
--------------------------------------------------------------
- Gate/login, anagrafica, colloqui, persist analisi, export PDF base
- Griglia Codici UI (P1/P2/P3) + SOAP O/A/P visualizzazione
- Estrazione sintomi S (Pipeline B / scrub completezza) — **non** Anamnesi APR
- CTA manuale ``esegui_ripopola_anamnesi_manuale`` (correzione operatore P2→S;
  resta attiva anche con flag=0 — ``bypass_quarantine`` + log
  ``anamnesis_quarantine_allow=esegui_ripopola_anamnesi_manuale``;
  i ``quarantine_skip`` soft dopo ``update_analisi`` restano attesi)
- ``core/anamnesis_atoms_contract.py`` + ``scripts/shadow_anamnesis_atoms.py`` + tests
  (apply SSOT **non** cablato; ``ANAMNESIS_ATOMS_APPLY`` resta 0)

QUARANTINE (no-op se flag=0) — autori paralleli Anamnesi
--------------------------------------------------------
- Soft ``ripopola_storia_clinica_da_codici_apr`` mid-pipeline (codici_pipeline)
- ``allinea_storia_apr_ssot_da_p2`` (force rewrite S ← P2 automatico)
- ``applica_core_anamnesi_a_subjective`` (iniezione Core/memoria in S)

DROP-LATER (file restano; non nuovi pezzi catalogo)
--------------------------------------------------
- Cataloghi/regex APR paziente-specifici, merge multipli Step1↔SOAP su storia,
  scrub anti-stub APR, pezze laterality stem-dedup “per colloquio”
- Apply UI di ``anamnesis_atoms`` (vietato accendere finché shadow non è sensato)

Path minimo con quarantena ON
-----------------------------
grezzo → (opz. atomi shadow) → sintomi S da SOAP esistente;
``storia_clinica`` = quanto lascia Step1/LLM **senza** rewrite P2/Core automatico;
Anamnesi può restare vuota o stub — è intenzionale.
Correzione operatore: bottone «Ripopola anamnesi da Codici» (CTA) resta attiva
tramite ``esegui_ripopola_anamnesi_manuale`` (rewrite diretto; **non** passa dalla
entry soft ``ripopola_storia_clinica_da_codici_apr``). Nei log: look for
``anamnesis_quarantine_allow=esegui_ripopola_anamnesi_manuale``. I
``anamnesis_quarantine_skip=ripopola_…`` su Persist/salvataggio codici sono
attesi (soft auto spenta) e **non** significano che la CTA sia fallita.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def anamnesis_legacy_writers_enabled() -> bool:
    """True solo se ``ANAMNESIS_LEGACY_WRITERS=1`` (default ``0`` = quarantena)."""
    raw = (os.getenv("ANAMNESIS_LEGACY_WRITERS", "0") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def anamnesis_quarantine_active() -> bool:
    """True quando i writer legacy Anamnesi/P2→S sono spenti."""
    return not anamnesis_legacy_writers_enabled()


def log_anamnesis_quarantine_skip(where: str) -> None:
    """Log strutturato per audit: ``anamnesis_quarantine_skip=<where>``."""
    logger.info("anamnesis_quarantine_skip=%s", where)


def log_anamnesis_quarantine_allow(where: str) -> None:
    """Log CTA/manual allow: ``anamnesis_quarantine_allow=<where>`` (non soft mid-pipeline)."""
    logger.info("anamnesis_quarantine_allow=%s", where)
