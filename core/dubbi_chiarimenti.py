# -*- coding: utf-8 -*-
"""
Risoluzione dubbi clinici (lateralità esclusa — v. lateralita_chiarimenti_anamnesi).

Persistenza su Step 1 colloquio + clinical_source analisi; riallinea sezione A.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.assessment_sezione_a_ui import (
    raccogli_dubbi_azionabili,
    _distretti_lateralita_chiusi_in_step1,
    _uncertain_e_dubbio_lateralita,
    _distretto_da_uncertain_lateralita,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _carica_step1_colloquio(db, colloquio_id: Any) -> Dict[str, Any]:
    if not db or colloquio_id is None:
        return {}
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT step1_clinical_extract_json FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
        if not row or not row[0]:
            return {}
        data = json.loads(row[0])
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _carica_step1_unificato_per_dubbi(
    db,
    *,
    colloquio_id: Any,
    analisi_id: Any = None,
) -> Dict[str, Any]:
    """Stessa vista Step 1 usata in UI A (colloquio + clinical_source)."""
    step1_db = _carica_step1_colloquio(db, colloquio_id)
    cs: Dict[str, Any] = {}
    if analisi_id is not None:
        try:
            with db.get_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT clinical_source_json FROM analisi WHERE id = ?",
                    (analisi_id,),
                )
                row = cur.fetchone()
            if row and row[0]:
                raw = row[0]
                cs = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(cs, dict):
                    cs = {}
        except Exception:
            cs = {}
    try:
        from core.cmr_supervisione import carica_step1_parsed_unificato

        merged = carica_step1_parsed_unificato(
            clinical_source_json=cs,
            step1_clinical_extract_json=step1_db,
        )
    except Exception:
        merged = dict(step1_db) if step1_db else {}
    if not isinstance(merged, dict):
        merged = {}
    if isinstance(step1_db, dict):
        merged = dict(merged) if isinstance(merged, dict) else {}
        for key in (
            "uncertain_items",
            "chiarimenti_lateralita",
            "chiarimenti_motivazione_intervento",
            "dubbi_risolti",
            "estratto_strutturato",
        ):
            if key in step1_db:
                merged[key] = step1_db[key]
    depura_uncertain_lateralita_obsoleti(merged)
    try:
        from core.interventi_motivazioni_chiarimenti import (
            depura_uncertain_motivazione_obsoleti,
        )

        depura_uncertain_motivazione_obsoleti(merged)
    except Exception:
        pass
    return merged


def depura_uncertain_lateralita_obsoleti(step1: Dict[str, Any]) -> int:
    """Rimuove voci uncertain di lateralità già chiuse in ``chiarimenti_lateralita``."""
    if not isinstance(step1, dict):
        return 0
    ui = step1.get("uncertain_items")
    if not isinstance(ui, list) or not ui:
        return 0
    chiusi = _distretti_lateralita_chiusi_in_step1(step1)
    if not chiusi:
        return 0
    nuovi: List[Any] = []
    n = 0
    for x in ui:
        if isinstance(x, dict) and _uncertain_e_dubbio_lateralita(x):
            dist = _distretto_da_uncertain_lateralita(x)
            if dist and dist in chiusi:
                n += 1
                continue
        nuovi.append(x)
    if n:
        step1["uncertain_items"] = nuovi
    return n


def _salva_step1_colloquio(db, colloquio_id: Any, step1: Dict[str, Any]) -> bool:
    if not db or colloquio_id is None or not isinstance(step1, dict):
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE colloqui SET step1_clinical_extract_json = ? WHERE id = ?",
                (json.dumps(step1, ensure_ascii=False), colloquio_id),
            )
            conn.commit()
        return True
    except Exception:
        return False


def _sync_clinical_source_da_step1(db, analisi_id: Any, step1: Dict[str, Any]) -> bool:
    if not db or analisi_id is None:
        return False
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT clinical_source_json FROM analisi WHERE id = ?",
                (analisi_id,),
            )
            row = cur.fetchone()
            if not row:
                return False
            raw = row[0]
            cs = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
            if not isinstance(cs, dict):
                cs = {}
            ui = step1.get("uncertain_items")
            if isinstance(ui, list):
                cs["uncertain_items"] = ui
            for key in (
                "chiarimenti_lateralita",
                "chiarimenti_motivazione_intervento",
                "dubbi_risolti",
            ):
                if key in step1:
                    cs[key] = step1[key]
            estr = step1.get("estratto_strutturato")
            if isinstance(estr, dict):
                cs["estratto_strutturato"] = estr
            cmr_s1 = step1.get("clinical_medical_reasoning")
            if isinstance(cmr_s1, dict):
                cs["clinical_medical_reasoning"] = cmr_s1
            cur.execute(
                "UPDATE analisi SET clinical_source_json = ? WHERE id = ?",
                (json.dumps(cs, ensure_ascii=False), analisi_id),
            )
            conn.commit()
        return True
    except Exception:
        return False


def _append_dubbio_risolto(
    step1: Dict[str, Any],
    *,
    item_id: str,
    kind: str,
    testo_originale: str,
    risposta: str = "",
    ignorato: bool = False,
) -> None:
    log = step1.get("dubbi_risolti")
    if not isinstance(log, list):
        log = []
    log.append(
        {
            "id": item_id,
            "kind": kind,
            "testo_originale": testo_originale,
            "risposta": (risposta or "").strip(),
            "ignorato": bool(ignorato),
            "risolto_at": _now_iso(),
        }
    )
    step1["dubbi_risolti"] = log


def riallinea_assessment_dopo_dubbi(
    db,
    *,
    analisi_id: Any,
    paziente_id: str,
    colloquio_id: Any,
) -> bool:
    """Ricomponi A dopo chiusura dubbi testuali (CMR / uncertain)."""
    if not db or analisi_id is None:
        return False
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            arricchisci_step1_da_colloquio_db,
            patch_assessment_lateralita_confermata,
            _carica_master_esteso,
        )
        from core.assessment_referto_compose import compose_assessment_referto

        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT analisi_soap, codici_icd FROM analisi WHERE id = ?",
                (analisi_id,),
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return False
            soap = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            codici_raw = row[1]
            codici: List[Dict[str, Any]] = []
            if codici_raw:
                codici = json.loads(codici_raw) if isinstance(codici_raw, str) else codici_raw
            if not isinstance(soap, dict):
                return False
        step1 = arricchisci_step1_da_colloquio_db(None, db, colloquio_id) or {}
        master = _carica_master_esteso(db, paziente_id)
        soap_out = compose_assessment_referto(
            soap,
            codici if isinstance(codici, list) else [],
            step1_parsed=step1,
            master=master,
            db=db,
            paziente_id=paziente_id,
        )
        ass = soap_out.get("assessment")
        if isinstance(ass, dict):
            soap_out["assessment"] = patch_assessment_lateralita_confermata(
                ass, step1, master=master
            )
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE analisi SET analisi_soap = ? WHERE id = ?",
                (json.dumps(soap_out, ensure_ascii=False), analisi_id),
            )
            conn.commit()
        return True
    except Exception:
        return False


def _norm_motivo_dubbio(testo: str) -> str:
    import re

    return re.sub(r"\s+", " ", (testo or "").strip().lower())[:160]


def _filtra_uncertain_dopo_rimozione(
    ui: List[Any],
    target: Dict[str, Any],
) -> List[Any]:
    t_mot = _norm_motivo_dubbio(str(target.get("testo") or ""))
    t_id = str(target.get("id") or target.get("chiarimento_id") or "")
    out: List[Any] = []
    for i, x in enumerate(ui):
        if not isinstance(x, dict):
            out.append(x)
            continue
        x_id = str(x.get("chiarimento_id") or "")
        x_mot = _norm_motivo_dubbio(str(x.get("motivo") or x.get("testo") or ""))
        if t_id and x_id and t_id == x_id:
            continue
        if t_mot and x_mot and (t_mot == x_mot or t_mot[:80] in x_mot):
            continue
        if target.get("uncertain_index") == i and t_mot and x_mot.startswith(t_mot[:60]):
            continue
        out.append(x)
    return out


def _filtra_cmr_incertezza_dopo_rimozione(inc: List[Any], testo_target: str) -> List[str]:
    t_norm = _norm_motivo_dubbio(testo_target)
    out: List[str] = []
    for x in inc:
        s = str(x or "").strip()
        if not s:
            continue
        if t_norm and _norm_motivo_dubbio(s) == t_norm:
            continue
        out.append(s)
    return out


def _parse_lato_da_risposta(risposta: str) -> Optional[str]:
    try:
        from core.lateralita_chiarimenti_anamnesi import _norm_lato
    except Exception:
        return None
    low = (risposta or "").strip().lower()
    if not low:
        return None
    for token in low.replace(",", " ").split():
        lat = _norm_lato(token)
        if lat:
            return lat
    return _norm_lato(low)


def persisti_pulizia_dubbi_obsoleti(
    db,
    *,
    colloquio_id: Any,
    analisi_id: Any = None,
) -> int:
    """Scrive su DB la rimozione di uncertain già risolti (lateralità / motivazione intervento)."""
    step1_db = _carica_step1_colloquio(db, colloquio_id)
    if not step1_db:
        return 0
    n = depura_uncertain_lateralita_obsoleti(step1_db)
    try:
        from core.interventi_motivazioni_chiarimenti import (
            depura_uncertain_motivazione_obsoleti,
        )

        n += depura_uncertain_motivazione_obsoleti(step1_db)
    except Exception:
        pass
    if not n:
        return 0
    _salva_step1_colloquio(db, colloquio_id, step1_db)
    if analisi_id is not None:
        _sync_clinical_source_da_step1(db, analisi_id, step1_db)
    return n


def registra_risposta_dubbio_testuale(
    db,
    *,
    paziente_id: str,
    colloquio_id: Any,
    analisi_id: Any,
    item_id: str,
    risposta: str = "",
    ignora: bool = False,
) -> Dict[str, Any]:
    """
    Chiude un dubbio ``uncertain`` o ``cmr`` rimuovendolo dalle liste pending.

    La risposta del terapista è registrata in ``dubbi_risolti``; se fornita e non ignorata,
    viene anche aggiunta in coda a ``clinical_medical_reasoning.rappresentazione_del_problema``.
    """
    item_id = str(item_id or "").strip()
    if not item_id or not db or colloquio_id is None:
        return {"ok": False, "error": "parametri mancanti"}

    step1 = _carica_step1_unificato_per_dubbi(
        db, colloquio_id=colloquio_id, analisi_id=analisi_id
    )
    if not step1:
        return {"ok": False, "error": "Step 1 non disponibile"}

    pending_lat: List[Dict[str, Any]] = []
    pending_mot: List[Dict[str, Any]] = []
    try:
        from core.lateralita_chiarimenti_anamnesi import carica_chiarimenti_pending_da_db

        pending_lat = carica_chiarimenti_pending_da_db(
            db,
            colloquio_id=colloquio_id,
            paziente_id=paziente_id,
            analisi_id=analisi_id,
        )
    except Exception:
        pass
    try:
        from core.interventi_motivazioni_chiarimenti import (
            carica_chiarimenti_motivazione_pending_da_db,
        )

        pending_mot = carica_chiarimenti_motivazione_pending_da_db(
            db,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
        )
    except Exception:
        pass

    cmr = step1.get("clinical_medical_reasoning")
    target = next(
        (
            d
            for d in raccogli_dubbi_azionabili(
                step1_parsed=step1,
                cmr=cmr,
                chiarimenti_pending=pending_lat,
                chiarimenti_motivazione_pending=pending_mot,
            )
            if d.get("id") == item_id
        ),
        None,
    )
    if not target:
        return {"ok": False, "error": "dubbio non trovato o già chiuso"}

    kind = str(target.get("kind") or "")
    testo_orig = str(target.get("testo") or "")
    risposta = str(risposta or "").strip()

    if kind == "lateralita":
        try:
            from core.config import Config

            if not getattr(Config, "LATERALITA_GRIGLIA_UI_ENABLED", False):
                return {
                    "ok": False,
                    "error": (
                        "Conferma lateralità da chiarimenti disattivata: "
                        "correggi sinistra/destra/bilaterale con la modifica sezione."
                    ),
                }
        except Exception:
            pass
        lato = _parse_lato_da_risposta(risposta)
        if not lato and not ignora:
            return {
                "ok": False,
                "error": "Per la lateralità usa i pulsanti Sinistro/Destro/Bilaterale "
                "oppure scrivi «sinistra», «destra» o «bilaterale».",
            }
        if ignora:
            return ignora_chiarimento_lateralita_operatore(
                db,
                colloquio_id=colloquio_id,
                analisi_id=analisi_id,
                paziente_id=paziente_id,
                distretto=str(target.get("distretto") or ""),
                chiarimento_id=str(target.get("chiarimento_id") or item_id),
            )
        from core.lateralita_chiarimenti_anamnesi import registra_conferma_lateralita

        return registra_conferma_lateralita(
            db,
            paziente_id,
            distretto=str(target.get("distretto") or ""),
            lato=lato or "",
            testo_origine=str(target.get("testo_step1") or testo_orig),
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            chiarimento_id=str(target.get("chiarimento_id") or item_id),
        )

    if kind == "motivazione_intervento":
        from core.interventi_motivazioni_chiarimenti import (
            registra_motivazione_intervento_operatore,
        )

        return registra_motivazione_intervento_operatore(
            db,
            paziente_id,
            colloquio_id=colloquio_id,
            analisi_id=analisi_id,
            chiarimento_id=str(target.get("chiarimento_id") or item_id),
            testo_riga=str(target.get("testo_step1") or testo_orig),
            motivazione="" if ignora else risposta,
            ignora=ignora,
        )

    if kind not in ("uncertain", "cmr"):
        return {"ok": False, "error": "dubbio non trovato o già chiuso"}

    step1_db = _carica_step1_colloquio(db, colloquio_id) or dict(step1)
    if kind == "uncertain":
        ui = step1_db.get("uncertain_items")
        if not isinstance(ui, list):
            ui = []
        step1_db["uncertain_items"] = _filtra_uncertain_dopo_rimozione(ui, target)
    elif kind == "cmr":
        cmr_db = step1_db.get("clinical_medical_reasoning")
        if not isinstance(cmr_db, dict):
            cmr_db = dict(cmr) if isinstance(cmr, dict) else {}
        inc = cmr_db.get("incertezze_e_dati_da_verificare")
        if not isinstance(inc, list):
            inc = []
        cmr_db["incertezze_e_dati_da_verificare"] = _filtra_cmr_incertezza_dopo_rimozione(
            inc, testo_orig
        )
        if risposta and not ignora:
            rep = str(cmr_db.get("rappresentazione_del_problema") or "").strip()
            nota = f"Chiarimento operatore: {risposta}"
            cmr_db["rappresentazione_del_problema"] = (
                f"{rep}\n{nota}".strip() if rep else nota
            )
        step1_db["clinical_medical_reasoning"] = cmr_db

    _append_dubbio_risolto(
        step1_db,
        item_id=item_id,
        kind=kind,
        testo_originale=testo_orig,
        risposta=risposta,
        ignorato=ignora,
    )
    depura_uncertain_lateralita_obsoleti(step1_db)

    if not _salva_step1_colloquio(db, colloquio_id, step1_db):
        return {"ok": False, "error": "salvataggio Step 1 fallito"}
    if analisi_id is not None:
        _sync_clinical_source_da_step1(db, analisi_id, step1_db)
        riallinea_assessment_dopo_dubbi(
            db,
            analisi_id=analisi_id,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        )
    return {"ok": True, "item_id": item_id, "ignorato": ignora}


def ignora_chiarimento_lateralita_operatore(
    db,
    *,
    colloquio_id: Any,
    analisi_id: Any,
    paziente_id: str,
    distretto: str,
    chiarimento_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Chiude un chiarimento lateralità pending senza imporre dx/sx."""
    from core.lateralita_chiarimenti_anamnesi import _chiudi_chiarimento_step1_in_db

    dist = str(distretto or "").strip().lower()
    if not dist:
        return {"ok": False, "error": "distretto mancante"}
    _chiudi_chiarimento_step1_in_db(
        db,
        colloquio_id,
        distretto=dist,
        stato="ignorato_validazione",
        motivo="Ignorato dal terapista in sezione A",
    )
    step1_db = _carica_step1_colloquio(db, colloquio_id)
    if step1_db:
        depura_uncertain_lateralita_obsoleti(step1_db)
        _salva_step1_colloquio(db, colloquio_id, step1_db)
        if analisi_id is not None:
            _sync_clinical_source_da_step1(db, analisi_id, step1_db)
    if analisi_id is not None:
        riallinea_assessment_dopo_dubbi(
            db,
            analisi_id=analisi_id,
            paziente_id=paziente_id,
            colloquio_id=colloquio_id,
        )
    return {"ok": True, "distretto": dist, "chiarimento_id": chiarimento_id}
