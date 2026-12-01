# -*- coding: utf-8 -*-
"""
Helper 2ª passata «Verifica sintomi»: non riscrivere Step 1 / SOAP / codici già curati.
"""
from __future__ import annotations

import copy
from typing import Any, List, Optional

from core.clinical_analysis_pipeline.session import (
    PreparedColloquioSession,
    prepare_anonymized_text,
    truncate_for_ai,
)
from core.clinical_analysis_pipeline.context import resolve_step1_for_pipeline


def build_frozen_step1_session(
    gemini_svc: Any,
    *,
    testo_colloquio: str,
    paziente_id: str,
    colloquio_id: Optional[int],
    api_key: str,
    modello_compatibile: str,
) -> PreparedColloquioSession:
    """
    Riutilizza Step 1 già salvato (snapshot / estratto) senza rilanciare Gemini Step 1.
    Se non c'è estratto, esegue ``prepare_colloquio_session`` una sola volta.
    """
    import copy

    from core.clinical_analysis_pipeline.session import prepare_colloquio_session

    testo_anon, n_subs = prepare_anonymized_text(
        gemini_svc,
        testo_colloquio=testo_colloquio,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
    )
    testo_proc = truncate_for_ai(testo_anon)
    testo_per_soap, step1_parsed, skip_step1, source = resolve_step1_for_pipeline(
        colloquio_id=colloquio_id,
        testo_anonimizzato=testo_proc,
        colloquio_model=getattr(gemini_svc, "colloquio_model", None),
        analisi_model=getattr(gemini_svc, "analisi_model", None),
    )
    if skip_step1 and (testo_per_soap or "").strip():
        red_flags: list = []
        try:
            red_flags = gemini_svc._compute_red_flags_pipeline(testo_anon, step1_parsed)
        except Exception:
            pass
        return PreparedColloquioSession(
            testo_anonimizzato=testo_anon,
            testo_proc=testo_proc,
            testo_per_soap=testo_per_soap.strip(),
            step1_parsed=step1_parsed,
            step1_applied=True,
            skip_step1=True,
            step1_source=source or "snapshot",
            red_flags=red_flags,
            anonymization_substitutions=n_subs,
        )
    return copy.deepcopy(
        prepare_colloquio_session(
            gemini_svc,
            testo_colloquio=testo_colloquio,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            api_key=api_key,
            modello_compatibile=modello_compatibile,
            contesto_label="verifica_sintomi",
            ui_caption=None,
        )
    )


def merge_codici_verifica_seconda_passata(
    bozza: List[dict],
    nuovi: List[dict],
    *,
    focus_problema_n: Optional[int] = None,
) -> List[dict]:
    """
    Mantiene tutte le righe della bozza; aggiunge solo codici **nuovi** (concetto non già presente).
    Con ``focus_problema_n`` accetta aggiunte solo per quel problema.
    """
    from core.codici_dedup_merge import concetto_clinico_gia_presente

    def _stem(c: dict) -> str:
        raw = str(c.get("codice_icd11") or c.get("codice_icf") or c.get("codice") or "").strip().upper()
        return raw.split("&")[0].strip() if raw else ""

    def _gia_presente(pool: List[dict], cand: dict) -> bool:
        pn = cand.get("problema_n")
        fc = str(cand.get("fonte_codifica") or "").strip().lower()
        st = _stem(cand)
        if st and st not in ("N/D", "N/A", "—", "-"):
            for x in pool:
                if _stem(x) != st:
                    continue
                if str(x.get("fonte_codifica") or "").strip().lower() != fc:
                    continue
                xpn = x.get("problema_n")
                if pn is None and xpn is None:
                    return True
                try:
                    if pn is not None and xpn is not None and int(pn) == int(xpn):
                        return True
                except (TypeError, ValueError):
                    pass
            return False
        return concetto_clinico_gia_presente(pool, cand)

    out: List[dict] = [copy.deepcopy(c) for c in (bozza or []) if isinstance(c, dict)]
    for c in nuovi or []:
        if not isinstance(c, dict):
            continue
        if focus_problema_n is not None:
            pn = c.get("problema_n")
            try:
                if pn is None or int(pn) != int(focus_problema_n):
                    continue
            except (TypeError, ValueError):
                continue
        if _gia_presente(out, c):
            continue
        out.append(copy.deepcopy(c))
    return out


def soap_dopo_verifica_seconda_passata(bozza_soap: Any, _nuova_soap: Any) -> Any:
    """La 2ª passata serve ai codici: il SOAP già revisionato dall'operatore non viene sostituito."""
    if isinstance(bozza_soap, dict) and bozza_soap:
        return copy.deepcopy(bozza_soap)
    if isinstance(_nuova_soap, dict):
        return copy.deepcopy(_nuova_soap)
    return bozza_soap if bozza_soap is not None else {}
