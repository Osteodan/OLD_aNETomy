# -*- coding: utf-8 -*-
"""
Entry-point sottili per analisi tipizzate (paralleli all'inquadramento NEW).

Il path ``inquadramento`` resta in ``GeminiService.analizza_con_gemini_intelligente``
/ browser_grezzo e **non** passa da qui.

Gli altri tipi risolvono a pipeline evolutiva tipizzata
(``force_modalita=evolutiva`` + hint profilo via router).
"""
from __future__ import annotations

from typing import Any, Dict

from core.analisi_tipo_seduta_router import (
    AnalisiPathKind,
    AnalisiRoute,
    allows_inquadramento_browser_path,
    is_inquadramento_browser_path,
    resolve_analisi_route,
    stub_analisi_result,
)
from core.seduta_percorso_clinico import TipoSedutaPercorso


def dispatch_analisi_per_tipo(
    *,
    tipo_seduta_percorso: Any = None,
    profilo_percorso_json: Any = None,
) -> AnalisiRoute:
    """Risolve la route senza eseguire Gemini (hook di test / UI)."""
    return resolve_analisi_route(
        tipo_seduta_percorso=tipo_seduta_percorso,
        profilo_percorso_json=profilo_percorso_json,
    )


def run_handler_stub(route: AnalisiRoute) -> Dict[str, Any]:
    """Blocco esplicito (es. guard senza storia): messaggio, no SOAP finta."""
    return stub_analisi_result(route)


def handler_in_trattamento_entry() -> AnalisiRoute:
    """«In trattamento»: riuso evolutiva (vedi AnalysisService → modalita evolutiva)."""
    return resolve_analisi_route(TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO)


def handler_manutenzione_entry() -> AnalisiRoute:
    """Manutenzione preventiva → evolutiva tipizzata."""
    return resolve_analisi_route(TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA)


def handler_riattivazione_entry() -> AnalisiRoute:
    """Riattivazione da manutenzione → evolutiva tipizzata."""
    return resolve_analisi_route(TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE)


def handler_nuova_valutazione_entry() -> AnalisiRoute:
    """Nuovo motivo con storia → evolutiva tipizzata."""
    return resolve_analisi_route(TipoSedutaPercorso.NUOVA_VALUTAZIONE)


def assert_not_inquadramento_browser(route: AnalisiRoute) -> bool:
    """True se la route non è il path NEW (per test di regressione)."""
    return not is_inquadramento_browser_path(route) and not allows_inquadramento_browser_path(
        route
    )


__all__ = [
    "AnalisiPathKind",
    "dispatch_analisi_per_tipo",
    "run_handler_stub",
    "handler_in_trattamento_entry",
    "handler_manutenzione_entry",
    "handler_riattivazione_entry",
    "handler_nuova_valutazione_entry",
    "assert_not_inquadramento_browser",
]
