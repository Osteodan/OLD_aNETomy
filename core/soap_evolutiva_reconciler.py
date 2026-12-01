# -*- coding: utf-8 -*-
"""
Reconciler post-LLM per SOAP evolutiva.

Allinea deterministicamente ciò che il prompt non riesce a garantire:
- carry-forward / placeholder ``storia_clinica``
- ``stato_evolutivo`` ↔ ``analisi_evolutiva.confronto_sintomi``
- problemi orfani per ``nuovi_emersi``
- opener S monchi («Riferisce che.»)
- ricategorizzazione assessment
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

_RX_RIFERISCE_CHE_DANGLING = re.compile(
    r"^\s*(?:Il\s+paziente\s+)?[Rr]iferisce\s+che\s*[.\u2026]*\s*",
    re.IGNORECASE,
)
_RX_CHE_PERIOD_ORPHAN = re.compile(
    r"(?i)\bche\s*[.\u2026]\s+(?=[A-ZÀÈÉÌÒÙ]|Il\s+paziente|La\s+paziente)",
)
_PLACEHOLDER_STORIA_ASSENTE = (
    "Anamnesi patologica remota non raccolta nelle sedute precedenti; da completare."
)


def _storia_corrente(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return ""
    v = sub.get("storia_clinica")
    if v is None:
        return ""
    return str(v).strip()


def _set_storia(soap: Dict[str, Any], text: str) -> None:
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    sub["storia_clinica"] = text


def _append_warning(soap: Dict[str, Any], msg: str) -> None:
    try:
        from features.soap_validator import SOAPValidator

        SOAPValidator._append_quality_warning(soap, msg)
    except Exception:
        warnings = soap.get("quality_warnings")
        if not isinstance(warnings, list):
            warnings = []
            soap["quality_warnings"] = warnings
        if msg not in warnings:
            warnings.append(msg)


def _distretti(text: str) -> set:
    try:
        from core.step1_evolutivo import _distretti_in_line

        return set(_distretti_in_line(text) or [])
    except Exception:
        return set()


_STOP_TOKENS = frozenset(
    {
        "dolore",
        "dolori",
        "sinistra",
        "sinistro",
        "destra",
        "destro",
        "paziente",
        "riferisce",
        "descritto",
        "descritta",
        "simile",
        "dopo",
        "durante",
        "quando",
        "ancora",
        "sempre",
        "molto",
        "poco",
        "insorto",
        "recente",
        "settimane",
        "giorni",
    }
)


_ANATOMY_KEYS = frozenset(
    {
        "iliaca",
        "iliaco",
        "coscia",
        "coccige",
        "clavicola",
        "lombare",
        "cervicale",
        "ginocchio",
        "spalla",
        "gomito",
        "anca",
        "sacro",
        "sciatica",
        "sciatalgia",
        "piriforme",
        "femore",
        "gamba",
    }
)


def _match_text(a: str, b: str) -> bool:
    da = (a or "").lower().strip()
    db = (b or "").lower().strip()
    if len(da) < 6 or len(db) < 6:
        return False
    # Contenzione sostanziale (non solo un token corto)
    if len(da) >= 12 and da in db:
        return True
    if len(db) >= 12 and db in da:
        return True
    ta = {
        t
        for t in re.split(r"[^\wàèéìòù]+", da)
        if len(t) >= 4 and t not in _STOP_TOKENS
    }
    tb = {
        t
        for t in re.split(r"[^\wàèéìòù]+", db)
        if len(t) >= 4 and t not in _STOP_TOKENS
    }
    inter = ta & tb
    if inter & _ANATOMY_KEYS:
        return True
    if ta and tb and len(inter) >= 2:
        return True
    # Distretto anatomico condiviso + almeno un token distintivo in comune
    da_d = _distretti(a)
    db_d = _distretti(b)
    if da_d and db_d and (da_d & db_d) and inter:
        return True
    return False


def _desc_problema(p: Dict[str, Any]) -> str:
    return str(p.get("descrizione") or p.get("condition") or p.get("diagnosi") or "").strip()


def _max_problema_n(problemi: Sequence[Any]) -> int:
    mx = 0
    for p in problemi:
        if not isinstance(p, dict):
            continue
        try:
            n = int(p.get("problema_n") or 0)
        except (TypeError, ValueError):
            n = 0
        if n > mx:
            mx = n
    return mx


def ripara_opener_s_dangling(text: str) -> str:
    """Elimina «Riferisce che.» / «Riferisce che un…» / complementatori orfani."""
    s = str(text or "").strip()
    if not s:
        return ""
    # «Riferisce che un miglioramento…» (che + articolo, senza verbo) → togli «che»
    s2 = re.sub(
        r"(?i)^\s*(?:Il\s+paziente\s+)?[Rr]iferisce\s+che\s+(un|una|il|lo|la|i|gli|le)\b",
        r"Riferisce \1",
        s,
        count=1,
    )
    had_dangling = s2 != s or bool(_RX_RIFERISCE_CHE_DANGLING.match(s))
    s = s2
    s = _RX_RIFERISCE_CHE_DANGLING.sub("", s).strip()
    s = _RX_CHE_PERIOD_ORPHAN.sub(". ", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = re.sub(r"^[.\u2026,\s]+", "", s).strip()
    # Dopo strip di «Riferisce che.» resta spesso «Il paziente ha notato…» — ok così.
    # Non passare da apri_prosa_voce_paziente (trasformerebbe in «Riferisce ha notato…»).
    if had_dangling and not re.match(r"(?i)^Riferisce\b", s):
        s = re.sub(
            r"(?i)^Il\s+paziente\s+(ha\s+notato|nota|riferisce|segnala|lamenta)\b",
            lambda m: m.group(1)[0].upper() + m.group(1)[1:],
            s,
            count=1,
        ).strip()
        if s and s[0].islower():
            s = s[0].upper() + s[1:]
        return s
    if s:
        s = s[0].upper() + s[1:]
    try:
        from core.clinical_narrative_flow import apri_prosa_voce_paziente

        s2 = apri_prosa_voce_paziente(s)
        if s2 and not _RX_RIFERISCE_CHE_DANGLING.match(s2):
            # Evita «Riferisce ha…» (complemento verbale senza soggetto)
            if re.match(r"(?i)^Riferisce\s+ha\b", s2):
                s2 = re.sub(r"(?i)^Riferisce\s+", "", s2).strip()
            s = s2.strip()
    except Exception:
        pass
    s = _RX_RIFERISCE_CHE_DANGLING.sub("", s).strip()
    # Evita di nuovo «che» superfluo
    s = re.sub(
        r"(?i)^\s*[Rr]iferisce\s+che\s+(un|una|il|lo|la)\b",
        r"Riferisce \1",
        s,
        count=1,
    )
    # «Riferisce un miglioramento…» (nome astratto, senza verbo) → «Nota un…»
    s = re.sub(
        r"(?i)^\s*[Rr]iferisce\s+(un|una)\s+"
        r"(miglioramento|peggioramento|diminuzione|aumento|riduzione|persistenza)\b",
        r"Nota \1 \2",
        s,
        count=1,
    )
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def reconcile_storia_clinica(
    soap: Dict[str, Any],
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    is_primo_colloquio: bool = False,
) -> Dict[str, Any]:
    """Carry-forward se possibile; altrimenti placeholder esplicito (no invenzione)."""
    if is_primo_colloquio:
        return soap
    try:
        from core.legacy_storia_baseline import (
            _prev_storia_soap,
            garantisce_storia_da_soap_precedente,
        )

        soap = garantisce_storia_da_soap_precedente(
            soap,
            db=db,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
            step1_parsed=step1_parsed if isinstance(step1_parsed, dict) else None,
        )
        prev = _prev_storia_soap(db, paziente_id, colloquio_id)
    except Exception:
        prev = None

    cur = _storia_corrente(soap)
    if cur:
        return soap

    # Baseline precedente assente o vuota: non inventare; placeholder + warning
    if not (prev or "").strip():
        _set_storia(soap, _PLACEHOLDER_STORIA_ASSENTE)
        _append_warning(
            soap,
            "Anamnesi remota assente anche nelle sedute precedenti: inserito "
            "placeholder esplicito (da completare). Nessun fatto inventato.",
        )
        soap["_storia_baseline_assente_archivio"] = True
    return soap


def _pool_from_confronto(evo: Dict[str, Any]) -> Dict[str, List[str]]:
    cs = evo.get("confronto_sintomi") if isinstance(evo, dict) else {}
    if not isinstance(cs, dict):
        cs = {}
    out: Dict[str, List[str]] = {}
    for key in ("migliorati", "peggiorati", "invariati", "nuovi_emersi"):
        out[key] = [str(x).strip() for x in (cs.get(key) or []) if str(x).strip()]
    return out


def reconcile_problemi_con_confronto(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Allinea stati + crea problemi orfani per nuovi_emersi non mappati."""
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    evo = soap.get("analisi_evolutiva")
    if not isinstance(evo, dict):
        return soap

    try:
        from core.step1_soap_bozza_evolutiva import _aggiorna_problemi_stato_da_confronto

        _aggiorna_problemi_stato_da_confronto(ass, evo)
    except Exception:
        pass

    problemi = ass.get("problemi_clinici")
    if not isinstance(problemi, list):
        problemi = []
        ass["problemi_clinici"] = problemi

    pools = _pool_from_confronto(evo)
    nuovi = pools.get("nuovi_emersi") or []
    if not nuovi:
        soap["assessment"] = ass
        return soap

    # Match esistenti (anche dopo aggiornamento stato)
    covered: List[bool] = [False] * len(nuovi)
    for p in problemi:
        if not isinstance(p, dict):
            continue
        if str(p.get("tipo") or "attuale").strip().lower() == "pregresso":
            continue
        desc = _desc_problema(p)
        if not desc:
            continue
        for i, voce in enumerate(nuovi):
            if covered[i]:
                continue
            if _match_text(desc, voce):
                covered[i] = True
                # Se era persistente/stabile per errore, forza emerso
                st = str(p.get("stato_evolutivo") or "").strip().lower()
                if st in ("", "stabile", "non_valutabile", "persistente"):
                    p["stato_evolutivo"] = "emerso_in_seduta"
                    p["continuita_filone"] = "nuovo"
                    p["evoluzione_sintomi"] = True

    next_n = _max_problema_n(problemi) + 1
    created = 0
    for i, voce in enumerate(nuovi):
        if covered[i]:
            continue
        # Evita creare orphan se un problema già dice quasi la stessa cosa
        if any(
            isinstance(p, dict) and _match_text(_desc_problema(p), voce)
            for p in problemi
        ):
            continue
        problemi.append(
            {
                "problema_n": next_n,
                "descrizione": voce[:240],
                "tipo": "attuale",
                "gravita": "da_valutare",
                "stato_evolutivo": "emerso_in_seduta",
                "continuita_filone": "nuovo",
                "evoluzione_sintomi": True,
                "priorita": 1,
            }
        )
        next_n += 1
        created += 1

    if created:
        _append_warning(
            soap,
            f"Reconciler evolutivo: creati **{created}** problemi clinici per "
            f"`nuovi_emersi` senza filone dedicato (evita sintomi orfani).",
        )

    # Se confronto ha migliorati ma tutti i problemi restano solo stabile: riallinea
    mig = pools.get("migliorati") or []
    if mig:
        any_mig_state = False
        for p in problemi:
            if not isinstance(p, dict):
                continue
            st = str(p.get("stato_evolutivo") or "").strip().lower()
            if st in ("in_risoluzione", "migliorato", "in_miglioramento"):
                any_mig_state = True
                break
        if not any_mig_state:
            for p in problemi:
                if not isinstance(p, dict):
                    continue
                if str(p.get("tipo") or "attuale").strip().lower() == "pregresso":
                    continue
                desc = _desc_problema(p)
                if desc and any(_match_text(desc, m) for m in mig):
                    p["stato_evolutivo"] = "in_risoluzione"
                    p["continuita_filone"] = "persistente"

    ass["problemi_clinici"] = problemi
    soap["assessment"] = ass
    return soap


def reconcile_descrizione_sintomi(soap: Dict[str, Any]) -> Dict[str, Any]:
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            return soap
    except Exception:
        pass
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    raw = sub.get("descrizione_sintomi")
    if raw is None:
        return soap
    if isinstance(raw, list):
        text = " ".join(str(x).strip() for x in raw if str(x).strip())
    else:
        text = str(raw)
    fixed = ripara_opener_s_dangling(text)
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        fixed = ripara_sintassi_prosa_clinica(fixed)
    except Exception:
        pass
    grezzo = str(soap.get("_trascrizione_riferimento") or "").strip()
    if grezzo:
        try:
            from core.motivo_consulto_estrazione import scrub_descrizione_sintomi_da_grezzo

            scrubbed = scrub_descrizione_sintomi_da_grezzo(fixed, grezzo)
            if scrubbed.strip():
                fixed = scrubbed
        except Exception:
            pass
    if fixed != text.strip():
        sub["descrizione_sintomi"] = fixed
        soap["subjective"] = sub
        soap["_s_opener_riparato"] = True
    return soap


def reconcile_analisi_evolutiva_da_assessment(soap: Dict[str, Any]) -> Dict[str, Any]:
    """
    Backfill minimo di ``analisi_evolutiva`` quando il modello lascia il blocco vuoto
    ma A ha già categorizzazione/trend (post-continuità o reconciler).
    """
    ae = soap.get("analisi_evolutiva")
    if isinstance(ae, dict):
        cs = ae.get("confronto_sintomi")
        if isinstance(cs, dict) and any(cs.get(k) for k in ("migliorati", "peggiorati", "invariati", "nuovi_emersi")):
            return soap
    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return soap
    cat = ass.get("categorizzazione_sintomi")
    if not isinstance(cat, dict):
        return soap
    persistenti = [str(x).strip() for x in (cat.get("persistenti") or []) if str(x).strip()]
    nuovi = [str(x).strip() for x in (cat.get("nuovi") or []) if str(x).strip()]
    risolti = [str(x).strip() for x in (cat.get("risolti") or []) if str(x).strip()]
    if not persistenti and not nuovi and not risolti:
        trend_only = str(ass.get("trend_evolutivo") or "").strip()
        if not trend_only:
            return soap
    confronto: Dict[str, List[str]] = {
        "migliorati": risolti[:12],
        "peggiorati": [],
        "invariati": persistenti[:16],
        "nuovi_emersi": nuovi[:16],
    }
    trend = str(ass.get("trend_evolutivo") or "").strip()
    ae_out: Dict[str, Any] = {"confronto_sintomi": confronto}
    if trend:
        ae_out["trend_evolutivo"] = trend
    soap["analisi_evolutiva"] = ae_out
    return soap


def reconcile_soap_evolutiva(
    soap: Any,
    codici: Any = None,
    *,
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id: Any = None,
    step1_parsed: Optional[Dict[str, Any]] = None,
    grezzo: Optional[str] = None,
    is_primo_colloquio: bool = False,
) -> Tuple[Any, Any]:
    """
    Punto unico post-LLM (prima del return di ``analizza_con_gemini_evolutivo``).

    Ritorna ``(soap, codici)``; ``codici`` è passato invariato (remap lasciato ad altri layer).
    """
    if not isinstance(soap, dict):
        return soap, codici
    if is_primo_colloquio:
        # Solo ripara opener S anche in prima visita se monco
        soap = copy.deepcopy(soap)
        soap = reconcile_descrizione_sintomi(soap)
        return soap, codici

    soap = copy.deepcopy(soap)

    soap = reconcile_storia_clinica(
        soap,
        db=db,
        paziente_id=paziente_id,
        colloquio_id=colloquio_id,
        step1_parsed=step1_parsed,
        is_primo_colloquio=False,
    )
    soap = reconcile_problemi_con_confronto(soap)
    soap = reconcile_descrizione_sintomi(soap)

    try:
        from core.soap_evolution_assessment import (
            harmonize_assessment_evolution,
            integra_evoluzione_seduta_in_assessment,
        )

        soap = integra_evoluzione_seduta_in_assessment(soap)
        soap = harmonize_assessment_evolution(soap, overwrite_categorizzazione=True)
    except Exception:
        pass

    soap = reconcile_analisi_evolutiva_da_assessment(soap)

    # Evidence gate: S seduta corrente only, no baseline bleed / diagnosi inventate
    grezzo_fin = str(grezzo or "").strip()
    if not grezzo_fin and isinstance(step1_parsed, dict):
        grezzo_fin = str(
            step1_parsed.get("_testo_colloquio_grezzo")
            or step1_parsed.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    if grezzo_fin:
        try:
            from core.soap_evidence_gate import soap_evolutiva_fidelity_gate

            soap = soap_evolutiva_fidelity_gate(
                soap, grezzo_fin, step1_parsed=step1_parsed
            )
        except Exception:
            pass

    soap["_soap_evolutiva_reconciled"] = True
    return soap, codici
