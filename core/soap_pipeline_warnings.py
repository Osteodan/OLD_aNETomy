# -*- coding: utf-8 -*-
"""
Avvisi strutturati pipeline SOAP (browser_grezzo / analisi).

Persistiti su ``soap['_pipeline_warnings']`` e mostrati in Clinica/Smart
dopo l'analisi (banner breve, non stack trace).

I log tecnici restano nei logger; l'UI clinica vede solo messaggi
brevi in italiano, senza nomi funzione o jargon pipeline.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# codice → (titolo IT breve, messaggio IT, severità)
_CATALOG: Dict[str, tuple] = {
    "soap_truncated": (
        "Analisi incompleta",
        "Alcuni campi possono mancare. Controlla SOAP e Codici, oppure rianalizza.",
        "warning",
    ),
    "soap_truncated_salvaged": (
        "Analisi da verificare",
        "S e O risultano usabili. Controlla Codici e le altre sezioni.",
        "info",
    ),
    "bestof_truncated": (
        "Analisi da verificare",
        "Alcuni campi o Codici possono essere incompleti. Controlla Codici e VAS.",
        "warning",
    ),
    "bestof_truncated_salvaged": (
        "Analisi da verificare",
        "Controlla Codici e VAS.",
        "info",
    ),
    "json_repaired": (
        "JSON riparato",
        "La risposta AI è stata riparata automaticamente.",
        "info",
    ),
    "codici_in_post": (
        "Analisi completata",
        "Controlla i Codici (griglia sotto, oppure Codici & VAS in Clinica).",
        "info",
    ),
    "icd_empty": (
        "Nessun codice ICD/ICF",
        "L'AI non ha estratto codici. Completa nella griglia Codici sotto, o in Codici & VAS.",
        "warning",
    ),
    "icd_seed_metriche": (
        "Codici metriche da grezzo",
        "Sono stati generati seed ICF dai domini del colloquio solo per "
        "VAS/SCC (non diagnosi cliniche). Verifica in Codici & VAS.",
        "info",
    ),
    "icd_carry_forward": (
        "Codici ripresi dall'analisi precedente",
        "I codici erano vuoti: ripresi dall'ultima analisi della stessa seduta. "
        "Verifica in Codici & VAS.",
        "info",
    ),
    "scc_unreliable": (
        "Metriche poco affidabili",
        "SCC/VAS a rischio per assenza codici. Rianalizza o completa i Codici.",
        "warning",
    ),
}

# Mai mostrare in UI clinica (restano su soap per debug/log).
# Seed / post-fill / carry-forward = note tecniche pipeline, non azione clinica.
_UI_HIDDEN_CODES = frozenset(
    {
        "json_repaired",
        "icd_seed_metriche",
        "icd_carry_forward",
        "codici_in_post",
        "soap_truncated_salvaged",
        "bestof_truncated_salvaged",
    }
)

# Con lean skip già gestito: non stackare truncated/bestof in UI.
_LEAN_SKIP_UI_DROP = frozenset(
    {
        "soap_truncated",
        "soap_truncated_salvaged",
        "bestof_truncated",
        "bestof_truncated_salvaged",
        "json_repaired",
    }
)


def catalog_entry(code: str) -> Dict[str, str]:
    titolo, messaggio, sev = _CATALOG.get(
        code,
        (
            code.replace("_", " ").title(),
            "Avviso procedura analisi.",
            "info",
        ),
    )
    return {"codice": code, "titolo": titolo, "messaggio": messaggio, "severita": sev}


def append_pipeline_warning(
    soap: Any,
    code: str,
    *,
    dettaglio: str = "",
) -> Any:
    """Aggiunge un avviso deduplicato per codice su ``soap['_pipeline_warnings']``."""
    if not isinstance(soap, dict) or not code:
        return soap
    entry = catalog_entry(str(code).strip())
    if dettaglio:
        # Dettaglio tecnico solo in log, non in UI (evita jargon in banner).
        logger.info(
            "pipeline_warning %s dettaglio=%s",
            entry["codice"],
            str(dettaglio)[:400],
        )
    lst = soap.get("_pipeline_warnings")
    if not isinstance(lst, list):
        lst = []
    existing = {
        str(x.get("codice") or "")
        for x in lst
        if isinstance(x, dict)
    }
    # Alias salvage ↔ raw: un solo banner per famiglia
    family = {
        "soap_truncated": "soap_truncated",
        "soap_truncated_salvaged": "soap_truncated",
        "bestof_truncated": "bestof_truncated",
        "bestof_truncated_salvaged": "bestof_truncated",
    }
    fam = family.get(entry["codice"], entry["codice"])
    existing_fams = {family.get(c, c) for c in existing}
    if fam in existing_fams or entry["codice"] in existing:
        soap["_pipeline_warnings"] = lst
        return soap
    lst.append(entry)
    soap["_pipeline_warnings"] = lst
    return soap


def get_pipeline_warnings(soap: Any) -> List[Dict[str, Any]]:
    if not isinstance(soap, dict):
        return []
    raw = soap.get("_pipeline_warnings")
    if not isinstance(raw, list):
        return []
    return [x for x in raw if isinstance(x, dict) and x.get("codice")]


def get_pipeline_warnings_for_ui(soap: Any) -> List[Dict[str, Any]]:
    """
    Solo avvisi clinici warning/error: catalogo fresco, niente jargon,
    niente banner verdi info (seed, codici-in-post, salvage).
    """
    raw = get_pipeline_warnings(soap)
    codes = {str(w.get("codice") or "") for w in raw}
    lean_skip = "codici_in_post" in codes
    out: List[Dict[str, Any]] = []
    seen_fam: set = set()
    family = {
        "soap_truncated": "soap_truncated",
        "soap_truncated_salvaged": "soap_truncated",
        "bestof_truncated": "bestof_truncated",
        "bestof_truncated_salvaged": "bestof_truncated",
    }
    for w in raw:
        code = str(w.get("codice") or "").strip()
        if not code or code in _UI_HIDDEN_CODES:
            continue
        if lean_skip and code in _LEAN_SKIP_UI_DROP:
            continue
        fam = family.get(code, code)
        if fam in seen_fam:
            continue
        seen_fam.add(fam)
        entry = catalog_entry(code)
        sev = str(entry.get("severita") or "").lower()
        if sev not in ("warning", "error", "danger"):
            continue
        out.append(entry)
    return out


def pipeline_warnings_summary_titles(soap: Any) -> List[str]:
    return [
        str(w.get("titolo") or w.get("codice") or "").strip()
        for w in get_pipeline_warnings_for_ui(soap)
        if str(w.get("titolo") or w.get("codice") or "").strip()
    ]


def emit_pipeline_warnings_to_streamlit(soap: Any) -> None:
    """Banner Streamlit post-analisi (Clinica): warning/info brevi, no jargon."""
    try:
        import streamlit as st
    except Exception:
        return
    for w in get_pipeline_warnings_for_ui(soap):
        titolo = str(w.get("titolo") or "").strip()
        msg = str(w.get("messaggio") or "").strip()
        sev = str(w.get("severita") or "info").lower()
        line = f"**{titolo}.** {msg}" if titolo else msg
        if not line.strip():
            continue
        if sev in ("warning", "error", "danger"):
            st.warning(line)
        else:
            st.info(line)


def collect_browser_grezzo_warnings(
    soap: Any,
    *,
    truncated: bool = False,
    bestof_truncated: bool = False,
    json_repaired: bool = False,
    n_codici: int = 0,
    seeded_metriche: bool = False,
    carried_forward: bool = False,
    scc_floor_applied: bool = False,
    salvage_ok: Optional[bool] = None,
    lean_path: str = "",
    codici_in_post: bool = False,
) -> Any:
    """
    Helper unico post-browser_grezzo: popola ``_pipeline_warnings``.

    Se ``salvage_ok`` (S/O completi, niente stub O troncati), demote i banner
    MAX_TOKENS/best-of a info. Su lean skip (``skip_s_usable`` / ``codici_in_post``)
    non stacka truncated+bestof+repair: un solo info «Analisi completata» (+ icd se vuoto).
    """
    if not isinstance(soap, dict):
        return soap
    if salvage_ok is None:
        try:
            from core.soap_browser_path import soap_salvage_structure_ok

            salvage_ok = soap_salvage_structure_ok(soap)
        except Exception:
            salvage_ok = False
    salvage_ok = bool(salvage_ok)
    n_cod = int(n_codici or 0)
    has_metric_codes = n_cod > 0 or seeded_metriche or carried_forward
    lean = str(lean_path or "").strip()
    lean_skip_clean = lean == "skip_s_usable" or bool(codici_in_post)

    if lean_skip_clean:
        logger.info(
            "pipeline_warnings lean_skip path=%s salvage=%s n_codici=%s "
            "truncated=%s bestof=%s json_repaired=%s",
            lean or "codici_in_post",
            salvage_ok,
            n_cod,
            truncated,
            bestof_truncated,
            json_repaired,
        )

    # Lean skip già gestito: un solo banner calmo, niente stack truncated+bestof+repair.
    if lean_skip_clean and salvage_ok:
        append_pipeline_warning(soap, "codici_in_post")
        if n_cod <= 0 and not seeded_metriche and not carried_forward:
            append_pipeline_warning(soap, "icd_empty")
        if seeded_metriche:
            append_pipeline_warning(soap, "icd_seed_metriche")
        if carried_forward:
            append_pipeline_warning(soap, "icd_carry_forward")
        return soap

    if truncated:
        append_pipeline_warning(
            soap,
            "soap_truncated_salvaged" if salvage_ok else "soap_truncated",
        )
    # bestof scary solo se struttura davvero incompleta O mancano del tutto i codici
    if bestof_truncated and not lean_skip_clean:
        if salvage_ok and has_metric_codes:
            append_pipeline_warning(soap, "bestof_truncated_salvaged")
        else:
            append_pipeline_warning(soap, "bestof_truncated")
    # json-repair: persistito per debug, nascosto in UI
    if json_repaired and not lean_skip_clean:
        append_pipeline_warning(soap, "json_repaired")
    if codici_in_post and not lean_skip_clean:
        append_pipeline_warning(soap, "codici_in_post")
    if n_cod <= 0 and not seeded_metriche and not carried_forward:
        append_pipeline_warning(soap, "icd_empty")
    if seeded_metriche:
        append_pipeline_warning(soap, "icd_seed_metriche")
    if carried_forward:
        append_pipeline_warning(soap, "icd_carry_forward")
    # Cry-wolf: non gridare SCC se seed/carry ha già riempito le metriche
    if scc_floor_applied and not has_metric_codes:
        append_pipeline_warning(soap, "scc_unreliable")
    elif scc_floor_applied and truncated and not salvage_ok:
        append_pipeline_warning(soap, "scc_unreliable")
    return soap
