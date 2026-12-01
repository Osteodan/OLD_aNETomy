# -*- coding: utf-8 -*-
"""
Router analisi parallele per ``TipoSedutaPercorso`` (profilo seduta UI).

Allineato alle 5 voci UI «Profilo per questa seduta» / «Tipo seduta»:

  1. inquadramento              → path NEW esistente (browser_grezzo / intelligente)
  2. follow_up_stesso_motivo    → pipeline evolutiva (stesso motivo, §6 browser)
  3. manutenzione_preventiva    → evolutiva tipizzata (SOAP lean / baseline in storia)
  4. riattivazione_da_manutenzione → evolutiva tipizzata (riapertura piano + memoria)
  5. nuova_valutazione          → evolutiva tipizzata (nuovo motivo con storia)

Contratto:
  - **Non modifica** COMPITO / Contesto / P1-VAS / master O / browser_grezzo
    dell'inquadramento: quel path resta intatto e si attiva solo per NEW.
  - Tipi ≠ inquadramento **non** devono cadere in silenzio sul grezzo→SOAP
    da prima visita: forzano ``modalita=evolutiva`` + hint di profilo (niente stub).
  - Se il tipo non è sul colloquio → ``LEGACY_BY_COUNT`` (comportamento attuale
    intelligente/evolutiva da n. sedute analizzate), senza cambiare NEW.

Direzione clinica:

  **Inquadramento** — cartella completa del motivo di oggi; unico vero primo
  accesso / nuovo filo senza obbligo di memoria di percorso in studio.

  **In trattamento (stesso motivo)** — delta sul filo attivo: S racconto
  evolutivo, A confronto filoni, §6 browser solo se stesso motivo + storico.
  Riuso ``analizza_con_gemini_evolutivo``.

  **Manutenzione preventiva** — check leggero del piano precedente; SOAP lean;
  S solo novità di oggi; baseline/motivi in storia_clinica; no re-inventario
  da prima visita. Stesso Gemini evolutivo + hint profilo.

  **Riattivazione da manutenzione** — rientro dopo periodo di manutenzione;
  confronto con prior; focus su riapertura piano. Evolutivo + hint.

  **Nuovo motivo con storia (rientro)** — SOAP full-ish con contesto pregresso
  (non blank slate NEW): motivo di oggi in testa S, storia in studio in anamnesi.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Union

from core.seduta_percorso_clinico import TipoSedutaPercorso

logger = logging.getLogger(__name__)

# Alias espliciti = valori UI / ``TipoSedutaPercorso`` (nessuna nuova enum parallela).
TIPO_INQUADRAMENTO = TipoSedutaPercorso.INQUADRAMENTO.value
TIPO_IN_TRATTAMENTO = TipoSedutaPercorso.FOLLOW_UP_STESSO_MOTIVO.value
TIPO_MANUTENZIONE = TipoSedutaPercorso.MANUTENZIONE_PREVENTIVA.value
TIPO_RIATTIVAZIONE = TipoSedutaPercorso.RIATTIVAZIONE_DA_MANUTENZIONE.value
TIPO_NUOVO_MOTIVO = TipoSedutaPercorso.NUOVA_VALUTAZIONE.value

TIPI_SEDUTA_UI = (
    TIPO_INQUADRAMENTO,
    TIPO_IN_TRATTAMENTO,
    TIPO_MANUTENZIONE,
    TIPO_RIATTIVAZIONE,
    TIPO_NUOVO_MOTIVO,
)


class AnalisiPathKind(str, Enum):
    """Handler di analisi risolto dal profilo seduta."""

    INQUADRAMENTO_BROWSER = "inquadramento_browser"
    EVOLUTIVA_STESSO_MOTIVO = "evolutiva_stesso_motivo"
    EVOLUTIVA_MANUTENZIONE = "evolutiva_manutenzione_preventiva"
    EVOLUTIVA_RIATTIVAZIONE = "evolutiva_riattivazione_da_manutenzione"
    EVOLUTIVA_NUOVA_VALUTAZIONE = "evolutiva_nuova_valutazione"
    LEGACY_BY_COUNT = "legacy_by_count"


# Hint system brevi (path evolutiva tipizzata; NON toccano COMPITO NEW).
_SYSTEM_HINT_PER_TIPO: Dict[str, str] = {
    TIPO_MANUTENZIONE: (
        "Profilo seduta: manutenzione preventiva. SOAP snella / check leggero del "
        "piano precedente: in S solo ciò che emerge oggi; baseline e motivazioni "
        "precedenti in storia_clinica; non re-inventario da prima visita; non forzare "
        "confronto andamento da follow-up sullo stesso motivo."
    ),
    TIPO_RIATTIVAZIONE: (
        "Profilo seduta: riattivazione da manutenzione. Non è prima visita: apri S "
        "col motivo di oggi; confronta con lo STORICO come memoria di percorso; "
        "focus sulla riapertura del piano di cura. In storia_clinica: solo APR "
        "stabile + sintesi breve del percorso già svolto (Motivazioni percorso). "
        "VIETATO riversare in descrizione_sintomi / lead S i sintomi attuali della "
        "seduta precedente; non etichettarli come «invariati» salvo citazione odierna."
    ),
    TIPO_NUOVO_MOTIVO: (
        "Profilo seduta: nuovo motivo con storia (rientro). SOAP completa con "
        "contesto pregresso (non cartella da zero): motivo di oggi in testa a S; "
        "memoria obbligatoria di baseline e percorso in studio in storia_clinica "
        "(APR stabile + Motivazioni percorso / filone precedente archiviato). "
        "VIETATO mischiare i sintomi della seduta precedente nel lead S; non "
        "trattare come inquadramento di primo accesso né come follow-up stesso motivo."
    ),
    TIPO_IN_TRATTAMENTO: (
        "Profilo seduta: in trattamento (stesso motivo). Confronta con STORICO sul "
        "filo attivo; in S stato attuale + delta; non cornice da prima visita."
    ),
}


@dataclass(frozen=True)
class AnalisiRoute:
    """Esito del router: cosa eseguire e se è sicuro rispetto al path NEW."""

    path: AnalisiPathKind
    tipo: Optional[str]
    implemented: bool
    # Se True, vietato chiamare intelligente / browser_grezzo prima visita.
    forbid_inquadramento_path: bool
    force_modalita: Optional[str]  # "evolutiva" | "intelligente" | None
    message: str
    handler_id: str

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["path"] = self.path.value
        return d


_MSG_BLOCKED_NO_PRIOR = (
    "Questo tipo di seduta richiede almeno un colloquio già analizzato. "
    "Imposta il profilo su «Inquadramento» oppure analizza prima la seduta "
    "precedente. Non eseguo l'inquadramento grezzo→SOAP da prima visita."
)

# Tipi evolutivi che, senza baseline analizzata, possono cadere in sicurezza
# sul path NEW/intelligente (evita 3× HARD_FAIL silenzioso stile colloquio 162).
_TIPI_SAFE_INQUADRAMENTO_SENZA_PRIOR = frozenset(
    {
        TIPO_NUOVO_MOTIVO,
    }
)

_ROUTES: Dict[str, AnalisiRoute] = {
    TIPO_INQUADRAMENTO: AnalisiRoute(
        path=AnalisiPathKind.INQUADRAMENTO_BROWSER,
        tipo=TIPO_INQUADRAMENTO,
        implemented=True,
        forbid_inquadramento_path=False,
        force_modalita=None,
        message=(
            "Inquadramento: path NEW esistente (browser_grezzo / intelligente) "
            "invariato."
        ),
        handler_id="handler_inquadramento_existing",
    ),
    TIPO_IN_TRATTAMENTO: AnalisiRoute(
        path=AnalisiPathKind.EVOLUTIVA_STESSO_MOTIVO,
        tipo=TIPO_IN_TRATTAMENTO,
        implemented=True,
        forbid_inquadramento_path=True,
        force_modalita="evolutiva",
        message=(
            "In trattamento (stesso motivo): riuso pipeline evolutiva esistente; "
            "mai inquadramento prima visita."
        ),
        handler_id="handler_in_trattamento_evolutiva",
    ),
    TIPO_MANUTENZIONE: AnalisiRoute(
        path=AnalisiPathKind.EVOLUTIVA_MANUTENZIONE,
        tipo=TIPO_MANUTENZIONE,
        implemented=True,
        forbid_inquadramento_path=True,
        force_modalita="evolutiva",
        message=(
            "Manutenzione preventiva: pipeline evolutiva tipizzata "
            "(SOAP lean; S solo novità di oggi; baseline in storia_clinica)."
        ),
        handler_id="handler_manutenzione_evolutiva",
    ),
    TIPO_RIATTIVAZIONE: AnalisiRoute(
        path=AnalisiPathKind.EVOLUTIVA_RIATTIVAZIONE,
        tipo=TIPO_RIATTIVAZIONE,
        implemented=True,
        forbid_inquadramento_path=True,
        force_modalita="evolutiva",
        message=(
            "Riattivazione da manutenzione: pipeline evolutiva tipizzata "
            "(nuovo motivo con memoria di percorso; non prima visita)."
        ),
        handler_id="handler_riattivazione_evolutiva",
    ),
    TIPO_NUOVO_MOTIVO: AnalisiRoute(
        path=AnalisiPathKind.EVOLUTIVA_NUOVA_VALUTAZIONE,
        tipo=TIPO_NUOVO_MOTIVO,
        implemented=True,
        forbid_inquadramento_path=True,
        force_modalita="evolutiva",
        message=(
            "Nuovo motivo con storia (rientro): pipeline evolutiva tipizzata "
            "(motivo di oggi in S + baseline/percorso in anamnesi)."
        ),
        handler_id="handler_nuova_valutazione_evolutiva",
    ),
}

_LEGACY_ROUTE = AnalisiRoute(
    path=AnalisiPathKind.LEGACY_BY_COUNT,
    tipo=None,
    implemented=True,
    forbid_inquadramento_path=False,
    force_modalita=None,
    message=(
        "Profilo seduta assente/sconosciuto: modalità analisi da conteggio "
        "sedute (comportamento legacy)."
    ),
    handler_id="handler_legacy_by_count",
)


def parse_tipo_seduta_percorso(
    tipo_seduta_percorso: Any = None,
    profilo_percorso_json: Any = None,
) -> Optional[TipoSedutaPercorso]:
    """Estrae ``TipoSedutaPercorso`` da stringa/enum o JSON profilo colloquio."""
    raw = tipo_seduta_percorso
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        try:
            from core.percorso_clinico_profilo import deserializza_profilo_colloquio

            payload = deserializza_profilo_colloquio(profilo_percorso_json)
        except Exception:
            payload = None
        if isinstance(payload, dict):
            raw = payload.get("tipo") or payload.get("_profilo_percorso_operatore")
    if isinstance(raw, TipoSedutaPercorso):
        return raw
    key = str(raw or "").strip().lower()
    if key in {e.value for e in TipoSedutaPercorso}:
        return TipoSedutaPercorso(key)
    return None


def resolve_analisi_route(
    tipo: Optional[Union[TipoSedutaPercorso, str]] = None,
    *,
    tipo_seduta_percorso: Any = None,
    profilo_percorso_json: Any = None,
    tipo_seduta_precedente: Any = None,
    step1_parsed: Any = None,
) -> AnalisiRoute:
    """
    Risolve l'handler analisi per il tipo seduta.

    NEW / inquadramento → path browser esistente (nessun redirect).
    Tipi ≠ inquadramento → evolutiva tipizzata (force_modalita=evolutiva).
    Riattivazione senza prior manutenzione → nuova_valutazione (stesso path tipizzato).
    """
    parsed = tipo
    if not isinstance(parsed, TipoSedutaPercorso):
        if parsed is not None and str(parsed).strip():
            parsed = parse_tipo_seduta_percorso(parsed, None)
        else:
            parsed = parse_tipo_seduta_percorso(
                tipo_seduta_percorso, profilo_percorso_json
            )
    if parsed is None:
        return _LEGACY_ROUTE
    try:
        from core.s_riapertura_segregation import (
            normalizza_riattivazione_senza_manutenzione,
        )

        parsed = normalizza_riattivazione_senza_manutenzione(
            parsed,
            tipo_precedente=tipo_seduta_precedente,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        )
    except Exception:
        pass
    if not isinstance(parsed, TipoSedutaPercorso):
        parsed = parse_tipo_seduta_percorso(parsed, None)
    if parsed is None:
        return _LEGACY_ROUTE
    route = _ROUTES.get(parsed.value)
    if route is None:
        return _LEGACY_ROUTE
    return route


def system_hint_analisi_per_tipo(tipo: Optional[str]) -> str:
    """Nota system breve per Gemini evolutivo tipizzato (stringa vuota se N/A)."""
    key = str(tipo or "").strip().lower()
    return _SYSTEM_HINT_PER_TIPO.get(key, "")


def is_evolutiva_tipizzata(route: AnalisiRoute) -> bool:
    """True se la route forza la pipeline evolutiva (non NEW, non legacy)."""
    return route.force_modalita == "evolutiva" and route.implemented


def is_inquadramento_browser_path(route: AnalisiRoute) -> bool:
    return route.path == AnalisiPathKind.INQUADRAMENTO_BROWSER


def allows_inquadramento_browser_path(route: AnalisiRoute) -> bool:
    """True solo se è lecito entrare nel path NEW grezzo→SOAP."""
    return not route.forbid_inquadramento_path


def stub_analisi_result(route: AnalisiRoute) -> Dict[str, Any]:
    """Risultato AnalysisService-compatible: fallimento esplicito, no SOAP finta."""
    msg = route.message or _MSG_BLOCKED_NO_PRIOR
    logger.info(
        "analisi_tipo_seduta_router blocked path=%s tipo=%s handler=%s",
        route.path.value,
        route.tipo,
        route.handler_id,
    )
    return {
        "successo": False,
        "red_flags": [],
        "analisi_soap": {},
        "codici_icd": [],
        "disfunzioni_somatiche": [],
        "score_complessita": {},
        "tempo_impiegato": 0,
        "errori": [msg],
        "analisi_route": route.to_dict(),
        "_analisi_tipo_seduta_stub": True,
    }


def apply_route_to_modalita(
    route: AnalisiRoute,
    modalita: str,
) -> str:
    """Applica ``force_modalita`` se presente; altrimenti lascia la modalità data."""
    if route.force_modalita:
        return route.force_modalita
    return modalita


def allows_safe_inquadramento_senza_prior(route: AnalisiRoute) -> bool:
    """True se il tipo può usare path NEW quando manca SOAP precedente."""
    tipo = str(getattr(route, "tipo", "") or "").strip()
    return tipo in _TIPI_SAFE_INQUADRAMENTO_SENZA_PRIOR


def route_safe_inquadramento_fallback(route: AnalisiRoute) -> AnalisiRoute:
    """
    Remap tipizzato «nuovo motivo» senza prior → allow intelligente/NEW.

    Non inventa SOAP evolutiva; esegue inquadramento grezzo→SOAP da questa seduta.
    """
    return AnalisiRoute(
        path=AnalisiPathKind.INQUADRAMENTO_BROWSER,
        tipo=route.tipo,
        implemented=True,
        forbid_inquadramento_path=False,
        force_modalita=None,
        message=(
            f"{route.message} Nessuna analisi precedente: eseguo inquadramento "
            "grezzo→SOAP su questa seduta (fallback sicuro, senza mush)."
        ),
        handler_id=f"{route.handler_id}_safe_inquadramento_senza_prior",
    )


def guard_non_inquadramento_su_intelligente(
    route: AnalisiRoute,
    modalita: str,
) -> Optional[Dict[str, Any]]:
    """
    Se un tipo non-NEW finirebbe su ``intelligente`` (path inquadramento),
    restituisce blocco esplicito invece di eseguire grezzo→SOAP da prima visita.

    Messaggio italiano chiaro (no mash di route.message + stub tecnici).
    """
    m = (modalita or "").strip().lower()
    if route.forbid_inquadramento_path and m in (
        "intelligente",
        "first",
        "first_visit",
    ):
        tipo_label = {
            TIPO_IN_TRATTAMENTO: "In trattamento (stesso motivo)",
            TIPO_MANUTENZIONE: "Manutenzione preventiva",
            TIPO_RIATTIVAZIONE: "Riattivazione da manutenzione",
            TIPO_NUOVO_MOTIVO: "Nuovo motivo con storia",
        }.get(str(route.tipo or ""), str(route.tipo or "questo profilo"))
        clear_msg = (
            f"Profilo «{tipo_label}»: {_MSG_BLOCKED_NO_PRIOR}"
        )
        blocked = AnalisiRoute(
            path=route.path,
            tipo=route.tipo,
            implemented=route.implemented,
            forbid_inquadramento_path=True,
            force_modalita=route.force_modalita,
            message=clear_msg,
            handler_id=f"{route.handler_id}_blocked_intelligente",
        )
        return stub_analisi_result(blocked)
    return None


def resolve_tipo_da_colloquio_id(
    colloquio_id: Any,
    *,
    colloquio_model: Any = None,
    gemini_service: Any = None,
) -> Optional[TipoSedutaPercorso]:
    """Carica il tipo dal JSON profilo sul colloquio (se disponibile)."""
    if colloquio_id is None:
        return None
    cm = colloquio_model
    if cm is None and gemini_service is not None:
        cm = getattr(gemini_service, "colloquio_model", None)
    if cm is None or not hasattr(cm, "get_colloquio_by_id"):
        return None
    try:
        coll = cm.get_colloquio_by_id(colloquio_id)
    except Exception:
        return None
    if not isinstance(coll, Mapping):
        return None
    return parse_tipo_seduta_percorso(None, coll.get("profilo_percorso_json"))
