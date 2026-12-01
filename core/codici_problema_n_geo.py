# -*- coding: utf-8 -*-
"""
Allineamento ``problema_n`` ↔ distretto anatomico (voce codice vs ``problemi_clinici``).

Il modello spesso assegna ``problema_n`` per priorità narrativa o ordine nel prompt,
non per coerenza anatomica: es. dolore al **ginocchio** collegato a P.n solo **anca**.

Questo modulo applica correzioni **deterministiche** (regex su IT/EN) dopo l’inferenza
e **anche in salvataggio** analisi, così le righe già errate si riallineano al prossimo save.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

_REGIONE_RE_ETICHETTE: Tuple[Tuple[str, str], ...] = (
    (r"rachide\s+cervic", "collo"),
    (r"cervic|collo|neck|nuca", "collo"),
    (r"lomb|lumb|rachide\s*lomb", "lombare"),
    (r"dorsal|torac|costol|schien|\bback\b", "dorso"),
    (r"ginocchio|knee|gonalgia|quadricipite", "ginocchio"),
    (r"tallone|calcagn|heel|achill", "tallone"),
    (r"spalla|shoulder", "spalla"),
    (r"gomito|elbow", "gomito"),
    (r"polso|mano|wrist|scafoide|scaphoid|\bradio\b|radius|\bulna\b", "mano_polso"),
    (r"omer\w*|humerus", "omero"),
    (r"glute[oi]|natic|trocanter", "gluteo"),
    (r"clavicol", "clavicola"),
    (r"coscia|femore|thigh", "coscia"),
    (r"anca|hip|bacin", "anca"),
    (r"caviglia|ankle", "caviglia"),
    (r"piede|foot|plantar|podalic", "piede"),
    (r"trigemin|mandibol|atm\b|temporomandibol", "atm_trigemino"),
    (r"mastic|chewing", "masticazione"),
    # Face / nasal family (IT+EN) — trauma facciale ≡ nasal bone, ecc.
    (r"faccial|facial|\bface\b|\bviso\b|cranio[-\s]?faccial", "faccia"),
    (r"\bnas[oi]\b|nasal|\bnose\b", "naso"),
    (r"cranic|cranio|skull|cephalic|commozion|concussion|intracranial", "cranio"),
    (r"scapola|scapula", "spalla"),
    # abdomin* copre EN «abdominal» (abdomen ≠ abdomin-al)
    (r"addom|addome|abdomin|abdomen|addominal", "addome"),
)


def region_labels_da_testo(text: str) -> Set[str]:
    """Etichette anatomiche grossolane da testo clinico (IT/EN)."""
    if not text or not isinstance(text, str):
        return set()
    t = text.lower()
    # Evita falso positivo cervicitis/cervix → collo (MSK)
    try:
        from core.codici_mapping_anatomia import _RX_CERVIX_GYN_TOKEN

        t_collo = _RX_CERVIX_GYN_TOKEN.sub(" ", t)
    except Exception:
        t_collo = t
    out: Set[str] = set()
    for pat, lab in _REGIONE_RE_ETICHETTE:
        src = t_collo if lab == "collo" else t
        if re.search(pat, src, re.I):
            out.add(lab)
    return out


def regioni_distretto_voce_codice(item: dict) -> Set[str]:
    """
    Distretti anatomici della voce codice.

    Se l'operatore ha corretto focus/motivazione in griglia, usa **condizione + motivazione**
    editate (ignora conflitti legacy su P.n errato).
    """
    if not isinstance(item, dict):
        return set()
    blob_cond = " ".join(
        str(item.get(k) or "")
        for k in ("condizione", "diagnosis", "descrizione_codice", "descrizione")
    )
    blob_ev = " ".join(
        str(item.get(k) or "")
        for k in (
            "motivazione",
            "citazione_colloquio",
            "citazione_trascrizione",
            "evidenza_testuale",
            "localizzazione_distretto",
        )
    )
    rc = region_labels_da_testo(blob_cond)
    re_ = region_labels_da_testo(blob_ev)
    try:
        from core.codici_lock_operatore import voce_lock_operatore
    except Exception:
        voce_lock_operatore = lambda _x: False  # type: ignore
    if voce_lock_operatore(item):
        return rc or re_
    if rc and re_ and not (rc & re_):
        return re_
    return re_ or rc


def _testo_descrive_lab(desc: str, lab: str) -> bool:
    """True se la descrizione problema contiene keyword del distretto ``lab``."""
    if not desc or not lab:
        return False
    for pat, l in _REGIONE_RE_ETICHETTE:
        if l == lab and re.search(pat, desc, re.I):
            return True
    return False


def _parse_assessment(soap: Any) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return {}
    ass = soap.get("assessment")
    if isinstance(ass, str):
        try:
            ass = json.loads(ass)
        except (json.JSONDecodeError, TypeError):
            return {}
    return ass if isinstance(ass, dict) else {}


def allinea_problema_n_codici_a_distretti_soap(soap: Any, codici: Any) -> Any:
    """
    Corregge ``problema_n`` quando la voce codice indica distretti assenti dalla descrizione
    del problema collegato.

    Strategia:
    1) overlap esplicito su etichette distretto (stesso set) → ok;
    2) altrimenti cerca un altro ``problema_n`` la cui descrizione **contiene** almeno una
       keyword del distretto della voce (es. «ginocchio» in testo ↔ lab ``ginocchio``);
    3) se ancora nessuno: **sgancia** ``problema_n`` (``None``) e annota così l’operatore
       può scegliere in UI (meglio di lasciare P.4 «anca» su una riga «ginocchio»).
    """
    if not isinstance(codici, list):
        return codici
    ass = _parse_assessment(soap)
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list) or not pc:
        return codici

    probl_by_n: Dict[Any, dict] = {}
    for p in pc:
        if isinstance(p, dict) and p.get("problema_n") is not None:
            probl_by_n[p["problema_n"]] = p

    for item in codici:
        if not isinstance(item, dict):
            continue
        pn = item.get("problema_n")
        if pn is None or pn not in probl_by_n:
            continue

        rc = regioni_distretto_voce_codice(item)
        if not rc:
            continue

        pdesc = str(probl_by_n[pn].get("descrizione") or "")
        rp = region_labels_da_testo(pdesc)
        if not rp or (rc & rp):
            continue

        best_n = None
        best_key = (-1.0, -1, 0)
        for other_n, op in probl_by_n.items():
            if other_n == pn:
                continue
            ro = region_labels_da_testo(str(op.get("descrizione") or ""))
            inter = len(rc & ro)
            tipo = str(op.get("tipo") or "").strip().lower()
            bonus = 0.5 if tipo == "attuale" else 0.0
            score = float(inter) + bonus
            key = (score, inter, len(ro))
            if key > best_key:
                best_key = key
                best_n = other_n

        if best_n is not None and best_key[0] >= 1.0:
            item["problema_n"] = best_n
            item["correzione_problema_n_auto"] = (
                f"distretto_clinico: P.{pn}→P.{best_n} (voce vs descrizione problema)"
            )
            continue

        # Fallback: cerca keyword distretto della voce nella descrizione di altri problemi
        fallback_n = None
        fallback_key = (-1.0, -1)
        for lab in rc:
            for other_n, op in probl_by_n.items():
                if other_n == pn:
                    continue
                od = str(op.get("descrizione") or "")
                if not _testo_descrive_lab(od, lab):
                    continue
                tipo = str(op.get("tipo") or "").strip().lower()
                bonus = 0.5 if tipo == "attuale" else 0.0
                # Preferisci più match di label nella stessa descrizione
                nmatch = sum(1 for l2 in rc if _testo_descrive_lab(od, l2))
                key2 = (float(nmatch) + bonus, nmatch)
                if key2 > fallback_key:
                    fallback_key = key2
                    fallback_n = other_n

        if fallback_n is not None and fallback_key[0] >= 1.0:
            item["problema_n"] = fallback_n
            item["correzione_problema_n_auto"] = (
                f"distretto_keyword: P.{pn}→P.{fallback_n} (testo voce vs descrizione problema)"
            )
            continue

        # Nessun problema coerente: sgancia per evitare incoerenze gravi in UI/report
        item["problema_n"] = None
        item["correzione_problema_n_auto"] = (
            f"distretto: rimosso collegamento P.{pn} (voce su {sorted(rc)!s} vs problema solo {sorted(rp)!s}; "
            "nessun altro P.n compatibile in assessment)"
        )

    return codici
