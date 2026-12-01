# -*- coding: utf-8 -*-
"""
Sintesi traiettoria codici P1/P2 sul percorso paziente (Smart seduta).

Aggrega condizioni ICD/ICF che ricorrono nelle sedute analizzate, distinguendo:
  · P1 — motivo/sintomi attuali (ambito dinamici / p1_attuali)
  · P2 — baseline / anamnesi (ambito costanti / p2_baseline)

P3 (esame O) è escluso: non caratterizza l'excursus paziente-reported.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Tuple

from application.smart.andamento_stato import _parse_codici
from application.smart.quadro_operativo import _as_dict, _norm_soap

# Rumore tipico nelle etichette P1 solo-narrative: senza questo
# «Dolore/limitazione cervicale» e «Dolore cervicale» generano stem diversi
# → riga «Nuovo» senza VAS prec. pur essendo la stessa condizione.
_LABEL_NOISE = re.compile(
    r"\b("
    r"dolore|limitazione|limitato|limitata|fastidio|sintomi|sintomo|"
    r"problema|problemi|disturbo|disturbi|algie|algia|pain|"
    r"unspecified|non\s+specificat[oa]i?"
    r")\b",
    re.I,
)


def _fold_label(lab: str) -> str:
    s = " ".join(str(lab or "").split())
    folded = unicodedata.normalize("NFKD", s.lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return folded


def _formal_stem(raw: Any) -> str:
    """Codice formale normalizzato (no spazi; taglia post-coordinazione ICD-11 ``&…``).

    Soft-equiv WHO: ``ME84.2Z`` → ``ME84.2`` (foglia unspecified ``Z`` dopo leaf
    numerico). Non collassa ``BA00.Z`` (``.Z`` senza cifre prima della Z).
    """
    stem = str(raw or "").strip().upper().replace(" ", "")
    if not stem:
        return ""
    if "&" in stem:
        stem = stem.split("&", 1)[0].strip()
    # ME84.2Z ↔ ME84.2 (stesso concetto clinico tra sedute)
    if stem.endswith("Z") and re.match(r"^[A-Z0-9]+\.\d+Z$", stem):
        stem = stem[:-1]
    return stem


def _stem_soft_keys(stem: str) -> List[str]:
    """Chiavi soft-equivalenti per lookup VAS prec. (canonico + variante Z)."""
    s = str(stem or "").strip().upper().replace(" ", "")
    if not s:
        return []
    base = s.split("&", 1)[0].strip()
    keys = {s, base}
    if base.endswith("Z") and re.match(r"^[A-Z0-9]+\.\d+Z$", base):
        keys.add(base[:-1])
    elif re.match(r"^[A-Z0-9]+\.\d+$", base):
        keys.add(base + "Z")
    return [k for k in keys if k]


def _label_agg_stem(lab: str) -> str:
    """
    Stem da etichetta: toglie filler (dolore/limitazione/…) così varianti
    narrative della stessa sede condividono la chiave di traiettoria.
    """
    folded = _fold_label(lab)
    if not folded:
        return ""
    folded = _LABEL_NOISE.sub(" ", folded)
    folded = re.sub(r"[^a-z0-9]+", "_", folded).strip("_")
    if not folded:
        # Solo rumore (es. «Dolore»): fallback sull'etichetta intera piegata
        folded = re.sub(r"[^a-z0-9]+", "_", _fold_label(lab)).strip("_")
    if not folded:
        return ""
    return "L:" + folded[:48]


def _stem(c: Mapping[str, Any]) -> str:
    """
    Chiave stabile per aggregare la traiettoria.

    Preferisce il codice formale (senza ``&`` post-coord.); se manca (tipico di
    P1/P2 solo-narrativi in ``codici_icd``), usa uno stem da condizione/label
    *normalizzato* (rumore clinico generico rimosso) così non nascano righe
    «Nuovo» con VAS prec. vuoto al cambio di wording tra sedute.

    VAS prec. legge solo ``vas_condizione`` / ``vas`` per-codice — non
    ``assessment.vas_medio`` (media globale, non per condizione).
    """
    raw = (
        c.get("codice_icd11")
        or c.get("codice_icd")
        or c.get("codice_icf")
        or c.get("codice_osics")
        or c.get("codice")
        or ""
    )
    formal = _formal_stem(raw)
    if formal:
        return formal
    lab = str(
        c.get("condizione")
        or c.get("descrizione")
        or c.get("label")
        or c.get("nome")
        or ""
    ).strip()
    if not lab:
        return ""
    return _label_agg_stem(lab)


def _label(c: Mapping[str, Any], *, max_len: int = 36) -> str:
    lab = str(
        c.get("condizione")
        or c.get("descrizione")
        or c.get("label")
        or c.get("nome")
        or c.get("codice")
        or "Condizione"
    ).strip()
    lab = " ".join(lab.split())
    if len(lab) > max_len:
        lab = lab[: max_len - 1] + "…"
    return lab or "Condizione"


def _vas(c: Mapping[str, Any]) -> Optional[float]:
    """VAS per-codice (Clinica / Smart quick-edit).

    Ordine: ``vas_condizione`` → ``vas`` → campi alternativi frequenti
    (``intensita`` / ``intensità`` / ``valore_vas`` / …).

    Non usa ``assessment.vas_medio``: è una media seduta, non il valore della
    singola condizione — non è adatto a VAS prec. in Excursus.
    """
    for k in (
        "vas_condizione",
        "vas",
        "intensita",
        "intensità",
        "valore_vas",
        "vas_score",
        "vas_value",
    ):
        v = c.get(k)
        if v is None or v == "":
            continue
        try:
            fv = float(str(v).replace(",", ".").split("/")[0].strip())
        except (TypeError, ValueError):
            continue
        if fv < 0:
            continue
        return round(max(0.0, min(10.0, fv)), 1)
    return None


def _lookup_prior_vas(
    prior_idx: Mapping[str, Optional[float]],
    stem: str,
) -> Tuple[bool, Optional[float]]:
    """
    Cerca VAS prec. per stem o soft-equivalente.

    Ritorna ``(found_key, value)``: ``found_key`` True se lo stem (o soft-eq)
    compare nello storico anche con valore None (codice visto, mai scorato).
    """
    if not stem or not isinstance(prior_idx, Mapping):
        return False, None
    keys = _stem_soft_keys(stem)
    # Preferisci un valore numerico su qualsiasi chiave soft
    best_num: Optional[float] = None
    saw_key = False
    for k in keys:
        if k not in prior_idx:
            continue
        saw_key = True
        v = prior_idx.get(k)
        if isinstance(v, (int, float)) and best_num is None:
            best_num = float(v)
    if best_num is not None:
        return True, best_num
    return saw_key, None


def _problemi_by_n(soap: Any) -> Dict[Any, dict]:
    data = _norm_soap(soap if isinstance(soap, dict) else {})
    ass = _as_dict(data.get("assessment"))
    pc = ass.get("problemi_clinici")
    if not isinstance(pc, list):
        return {}
    return {
        p.get("problema_n"): p
        for p in pc
        if isinstance(p, dict) and p.get("problema_n") is not None
    }


def strato_p1_p2(
    codice: Mapping[str, Any],
    problemi_by_n: Optional[Mapping[Any, dict]] = None,
) -> Optional[str]:
    """
    Restituisce ``P1`` / ``P2`` oppure None (P3 / non classificabile).

    Ordine:
      1. ambiti UI espliciti / fonte esame → P3 escluso
      2. ``classifica_tipo_codice`` (attuale→P1, cronica/pregresso→P2)
      3. ``classifica_ambito_codice_soap`` (dinamici→P1, costanti→P2)
      4. fallback su ``tipo`` / ``ambito_ui`` letterali
    """
    if not isinstance(codice, dict):
        return None
    pb = dict(problemi_by_n or {})

    amb_ui = str(codice.get("ambito_ui") or "").strip().lower()
    if amb_ui in ("p3_valutazione_o", "valutazione_o"):
        return None
    if amb_ui in ("p1_attuali", "motivo_seduta"):
        return "P1"
    if amb_ui in ("p2_baseline", "baseline_cronica"):
        return "P2"

    fc = str(codice.get("fonte_codifica") or "").strip().lower()
    orig = str(codice.get("origine_codifica") or "").strip().lower()
    if fc in ("icf_terapista", "funzionamento_o_a", "esame_obiettivo"):
        return None
    if orig in ("accorpato_nodo_regione", "disfunzione_somatica", "ds_strutturata"):
        return None

    bucket = None
    TIPO_ATTUALE = "attuale"
    TIPO_CRONICA = "cronica"
    TIPO_PREGRESSO = "pregresso"
    try:
        from core.metriche_vas_scc import (
            TIPO_ATTUALE as _TA,
            TIPO_CRONICA as _TC,
            TIPO_PREGRESSO as _TP,
            classifica_tipo_codice,
        )

        TIPO_ATTUALE, TIPO_CRONICA, TIPO_PREGRESSO = _TA, _TC, _TP
        bucket = classifica_tipo_codice(dict(codice))
        if bucket in (TIPO_CRONICA, TIPO_PREGRESSO):
            return "P2"
    except Exception:
        bucket = None

    try:
        from core.codici_ambito_clinico import (
            AMBITO_COSTANTE,
            AMBITO_DINAMICO,
            AMBITO_VALUTAZIONE_O,
            classifica_ambito_codice_soap,
        )

        amb = classifica_ambito_codice_soap(dict(codice), pb)
        if amb == AMBITO_VALUTAZIONE_O:
            return None
        if amb == AMBITO_COSTANTE:
            return "P2"
        if amb == AMBITO_DINAMICO and bucket == TIPO_ATTUALE:
            return "P1"
    except Exception:
        pass

    tipo = str(codice.get("tipo") or "").strip().lower()
    if tipo in ("pregresso", "remoto", "baseline", "anamnesi", "cronica", "cronico"):
        return "P2"
    if tipo in ("attuale", "sintomo", "acuto", "corrente") or bucket == TIPO_ATTUALE:
        return "P1"
    return None


def _codes_from_analisi(an: Optional[Mapping[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[Any, dict]]:
    """
    Codici P1/P2 da riga analisi.

    Preferisce ``codici_icd`` (colonna Clinica); se vuota, SOAP
    ``assessment.codici`` / ``classificazione_icd``.

    Se la colonna ha il codice ma senza ``vas_condizione`` e la SOAP sullo
    stesso stem ce l'ha, arricchisce in-place (stesso store che Smart quick-edit
    scrive) così VAS prec. della seduta successiva può leggerlo.
    """
    if not an:
        return [], {}
    soap = _norm_soap(an.get("analisi_soap"))
    pb = _problemi_by_n(soap)
    codes = _parse_codici(an.get("codici_icd"))
    ass = _as_dict(soap.get("assessment"))
    soap_codes = _parse_codici(
        ass.get("codici") or soap.get("codici") or soap.get("classificazione_icd")
    )
    if not codes:
        codes = list(soap_codes)
    elif soap_codes:
        vas_by_stem: Dict[str, float] = {}
        for sc in soap_codes:
            st = _stem(sc)
            vv = _vas(sc)
            if st and vv is not None and st not in vas_by_stem:
                vas_by_stem[st] = vv
        if vas_by_stem:
            enriched: List[Dict[str, Any]] = []
            for c in codes:
                row = dict(c)
                if _vas(row) is None:
                    st = _stem(row)
                    if st and st in vas_by_stem:
                        row["vas_condizione"] = vas_by_stem[st]
                enriched.append(row)
            codes = enriched
    return codes, pb


def _prior_vas_index_from_acc(
    acc: Mapping[str, Mapping[str, Any]],
    *,
    current_colloquio_id: Optional[int],
) -> Dict[str, Optional[float]]:
    """Indice stem→VAS prec. da tutte le apparizioni (anche fuori dal pool UI).

    Indice anche le chiavi soft-equivalenti (``ME84.2`` / ``ME84.2Z``) così il
    merge attuali trova il prev anche se la seduta corrente usa la variante Z.
    """
    out: Dict[str, Optional[float]] = {}
    for stem, row in (acc or {}).items():
        st = str(stem or "").strip()
        if not st:
            continue
        appearances = list(row.get("appearances") or [])
        in_cur = bool(row.get("in_current"))
        vas_prev, vas_att = _prev_attuale_from_appearances(
            appearances,
            current_colloquio_id=current_colloquio_id,
            in_current=in_cur,
        )
        if isinstance(vas_prev, (int, float)):
            val: Optional[float] = float(vas_prev)
        elif not in_cur and isinstance(vas_att, (int, float)):
            val = float(vas_att)
        else:
            val = None
        for k in _stem_soft_keys(st):
            # Non sovrascrivere un numerico già presente con None
            if k in out and out[k] is not None and val is None:
                continue
            if k not in out or out[k] is None:
                out[k] = val
            elif val is not None:
                out[k] = val
    return out


def _trend_from_series(vas_chrono: List[Optional[float]]) -> Optional[str]:
    """Ultimi due VAS numerici → stabile / in_miglioramento / in_peggioramento."""
    nums = [v for v in vas_chrono if isinstance(v, (int, float))]
    if len(nums) < 2:
        return None
    prev, curr = float(nums[-2]), float(nums[-1])
    d = curr - prev
    if abs(d) < 0.5:
        return "stabile"
    return "in_miglioramento" if d < 0 else "in_peggioramento"


def _vas_label(v: Any) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else "—"


def _prev_attuale_from_appearances(
    appearances: List[Tuple[int, Optional[float]]],
    *,
    current_colloquio_id: Optional[int],
    in_current: bool,
) -> Tuple[Optional[float], Optional[float]]:
    """
    ``vas_prev`` = VAS dell'ultima seduta precedente in cui il codice compare.
    ``vas_attuale`` = VAS di questa seduta se presente; altrimenti ultimo noto
    (sola lettura in UI) oppure None se non c'è storico.

    Prima apparizione (brand-new): ``vas_prev`` resta None — corretto.
    """
    if not appearances:
        return None, None
    if current_colloquio_id is None:
        vas_attuale = appearances[-1][1]
        vas_prev = appearances[-2][1] if len(appearances) >= 2 else None
        return vas_prev, vas_attuale

    cur = int(current_colloquio_id)
    prior = [(cid, v) for cid, v in appearances if int(cid) != cur]
    # Chrono already ordered; keep only those before current by position
    prior_before: List[Tuple[int, Optional[float]]] = []
    vas_on_current: Optional[float] = None
    saw_current = False
    for cid, v in appearances:
        if int(cid) == cur:
            vas_on_current = v
            saw_current = True
            continue
        if not saw_current:
            prior_before.append((cid, v))
    # If current not in series order (shouldn't happen), use all non-current as prior
    if not saw_current and prior:
        prior_before = list(prior)

    # Ultima occorrenza prima di current con VAS numerico (skip None)
    vas_prev: Optional[float] = None
    for _cid, v in reversed(prior_before):
        if v is not None:
            vas_prev = v
            break
    if in_current or saw_current:
        vas_attuale = vas_on_current
    else:
        # Non in questa seduta: mostra ultimo noto (non editabile).
        # vas_prev = penultima con valore (non ripetere l'unico noto in «prec.»).
        last_known = None
        prev_known = None
        for _cid, v in appearances:
            if v is None:
                continue
            if last_known is not None:
                prev_known = last_known
            last_known = v
        vas_attuale = last_known
        if not saw_current:
            vas_prev = prev_known
    return vas_prev, vas_attuale


_TREND_UI = {
    "stabile": "→",
    "in_miglioramento": "↓",
    "in_peggioramento": "↑",
}
_TREND_WORD = {
    "stabile": "stabile",
    "in_miglioramento": "migliora",
    "in_peggioramento": "peggiora",
}


def annotate_trajectory_edit_indices(
    items: List[Mapping[str, Any]],
    codes: Any,
) -> List[Dict[str, Any]]:
    """
    Aggancia ``edit_idx`` / ``editable`` agli item se lo stem è nella lista
    codici della seduta corrente (stesso indice usato da ``qe_cod_vas_*``).
    """
    idx_by_stem: Dict[str, int] = {}
    if isinstance(codes, list):
        for i, c in enumerate(codes):
            if not isinstance(c, dict):
                continue
            st = _stem(c)
            if not st:
                continue
            for k in _stem_soft_keys(st):
                if k not in idx_by_stem:
                    idx_by_stem[k] = i
    out: List[Dict[str, Any]] = []
    for raw in items or []:
        it = dict(raw)
        st = str(it.get("stem") or "").strip()
        idx = None
        if st:
            for k in _stem_soft_keys(st):
                if k in idx_by_stem:
                    idx = idx_by_stem[k]
                    break
        # Solo se on_this_seduta / in_current (e stem in lista corrente): editabile
        on_seduta = bool(it.get("on_this_seduta") or it.get("in_current"))
        editable = idx is not None and on_seduta
        it["edit_idx"] = idx if editable else None
        it["editable"] = editable
        it["on_this_seduta"] = on_seduta
        it["in_current"] = on_seduta
        out.append(it)
    return out


def build_codes_trajectory(
    events: List[Mapping[str, Any]],
    analisi_by_colloquio: Mapping[int, Mapping[str, Any]],
    *,
    current_colloquio_id: Optional[int] = None,
    max_items: int = 12,
    min_sedute_prefer: int = 2,
) -> Dict[str, Any]:
    """
    Aggrega codici P1/P2 lungo le sedute della timeline.

    Preferisce codici visti in ≥``min_sedute_prefer`` sedute; se nessuno ricorre,
    mostra comunque lo storico (utile su follow-up senza codici attuali).

    Ogni item espone ``vas_prev`` / ``vas_attuale`` e i flag
    ``on_this_seduta`` / ``in_current`` / ``is_new`` per la tabella Excursus unificata.
    """
    empty: Dict[str, Any] = {
        "has_data": False,
        "items": [],
        "n_p1": 0,
        "n_p2": 0,
        "n_ricorrenti": 0,
        "prior_vas_by_stem": {},
    }
    chrono = sorted(
        [e for e in (events or []) if isinstance(e, dict)],
        key=lambda e: (str(e.get("data") or ""), int(e.get("colloquio_id") or 0)),
    )
    if not chrono:
        return empty

    # stem → accumulator
    acc: Dict[str, Dict[str, Any]] = {}
    for ev in chrono:
        try:
            cid = int(ev.get("colloquio_id"))
        except (TypeError, ValueError):
            continue
        an = analisi_by_colloquio.get(cid) or {}
        codes, pb = _codes_from_analisi(an)
        data_s = str(ev.get("data") or "")[:10]
        is_current = (
            current_colloquio_id is not None and int(current_colloquio_id) == cid
        )
        seen_stem_this_seduta: set = set()
        for c in codes:
            stem = _stem(c)
            if not stem or stem in seen_stem_this_seduta:
                continue
            strato = strato_p1_p2(c, pb)
            if strato not in ("P1", "P2"):
                continue
            seen_stem_this_seduta.add(stem)
            vas = _vas(c)
            row = acc.get(stem)
            if row is None:
                disp0 = str(
                    c.get("codice_icd11")
                    or c.get("codice")
                    or c.get("codice_icd")
                    or c.get("codice_icf")
                    or ""
                ).strip()
                if not disp0:
                    short = _label(c, max_len=18)
                    disp0 = short if short != "Condizione" else "—"
                row = {
                    "stem": stem,
                    "codice": disp0,
                    "label": _label(c),
                    "strato": strato,
                    "sedute_count": 0,
                    "last_seen": data_s,
                    "last_vas": vas,
                    "vas_series": [],
                    "appearances": [],  # (colloquio_id, vas)
                    "in_current": False,
                    "display_code": disp0,
                }
                acc[stem] = row
            row["sedute_count"] = int(row["sedute_count"]) + 1
            row["last_seen"] = data_s or row["last_seen"]
            row["last_vas"] = vas if vas is not None else row.get("last_vas")
            row["vas_series"].append(vas)
            row["appearances"].append((cid, vas))
            # Preferisci etichetta/strato più recenti (e P1 se conflitto su stessa stem)
            row["label"] = _label(c) or row["label"]
            if strato == "P1" or row.get("strato") != "P1":
                row["strato"] = strato
            if is_current:
                row["in_current"] = True
            disp = str(
                c.get("codice_icd11")
                or c.get("codice")
                or c.get("codice_icd")
                or c.get("codice_icf")
                or ""
            ).strip()
            if disp:
                row["display_code"] = disp
            elif not row.get("display_code") or str(row.get("display_code") or "").startswith(
                "L:"
            ):
                # Senza codice formale: etichetta corta in colonna Codice
                short = _label(c, max_len=18)
                row["display_code"] = short if short != "Condizione" else "—"
            row["codice"] = row["display_code"]

    if not acc:
        return empty

    items_all: List[Dict[str, Any]] = []
    for row in acc.values():
        trend = _trend_from_series(list(row.get("vas_series") or []))
        lv = row.get("last_vas")
        in_cur = bool(row.get("in_current"))
        appearances = list(row.get("appearances") or [])
        vas_prev, vas_attuale = _prev_attuale_from_appearances(
            appearances,
            current_colloquio_id=current_colloquio_id,
            in_current=in_cur,
        )
        sedute_n = int(row.get("sedute_count") or 0)
        # Nuovo = prima apparizione sul percorso è questa seduta
        first_cid = appearances[0][0] if appearances else None
        is_new = bool(
            in_cur
            and current_colloquio_id is not None
            and first_cid is not None
            and int(first_cid) == int(current_colloquio_id)
            and sedute_n == 1
        )
        if (
            in_cur
            and sedute_n >= 2
            and vas_prev is None
            and any(v is None for _cid, v in appearances[:-1] or [])
        ):
            import logging

            logging.getLogger(__name__).debug(
                "codes_trajectory: stem=%s sedute=%s vas_prev=None "
                "(storico senza VAS numerico su apparizioni prior)",
                row.get("stem"),
                sedute_n,
            )
        items_all.append(
            {
                "stem": row.get("stem") or "",
                "codice": row.get("codice") or row.get("stem"),
                "label": row.get("label") or "Condizione",
                "strato": row.get("strato") or "P1",
                "sedute_count": sedute_n,
                "last_seen": row.get("last_seen") or "—",
                "last_vas": lv,
                "vas_label": _vas_label(lv),
                "vas_prev": vas_prev,
                "vas_prev_label": _vas_label(vas_prev),
                "vas_attuale": vas_attuale,
                "vas_attuale_label": _vas_label(vas_attuale),
                "vas_trend": trend,
                "vas_trend_mark": _TREND_UI.get(trend or "", ""),
                "vas_trend_label": _TREND_WORD.get(trend or "", ""),
                "in_current": in_cur,
                "on_this_seduta": in_cur,
                "is_new": is_new,
                "editable": False,
                "edit_idx": None,
            }
        )

    ricorrenti = [i for i in items_all if int(i["sedute_count"]) >= int(min_sedute_prefer)]
    on_current = [i for i in items_all if i.get("on_this_seduta")]
    # Preferisci ricorrenti, ma non escludere mai gli attuali di questa seduta
    # (anche se compaiono per la prima volta → badge Nuovo).
    if ricorrenti:
        seen_stems: set = set()
        pool: List[Dict[str, Any]] = []
        for i in on_current + ricorrenti:
            st = str(i.get("stem") or "")
            if st and st in seen_stems:
                continue
            if st:
                seen_stems.add(st)
            pool.append(i)
    else:
        pool = list(items_all)
    # Stable multi-key (ultimo sort = priorità): attuali → P1 → sedute → last_seen
    pool.sort(key=lambda i: str(i.get("last_seen") or ""), reverse=True)
    pool.sort(key=lambda i: -int(i.get("sedute_count") or 0))
    pool.sort(key=lambda i: 0 if i.get("strato") == "P1" else 1)
    pool.sort(key=lambda i: 0 if i.get("on_this_seduta") else 1)
    items = pool[: max(1, int(max_items))]

    n_p1 = sum(1 for i in items if i.get("strato") == "P1")
    n_p2 = sum(1 for i in items if i.get("strato") == "P2")
    return {
        "has_data": bool(items),
        "items": items,
        "n_p1": n_p1,
        "n_p2": n_p2,
        "n_ricorrenti": len(ricorrenti),
        # Indice completo (anche stem fuori dal pool UI) per merge attuali
        "prior_vas_by_stem": _prior_vas_index_from_acc(
            acc, current_colloquio_id=current_colloquio_id
        ),
    }


def _row_from_current_code(
    c: Mapping[str, Any],
    *,
    edit_idx: Optional[int] = None,
    vas_prev: Optional[float] = None,
    is_new: bool = True,
    sedute_count: int = 1,
) -> Dict[str, Any]:
    """Riga excursus sintetica per un codice attuale non ancora in traiettoria."""
    stem = _stem(c)
    disp = str(
        c.get("codice_icd11")
        or c.get("codice")
        or c.get("codice_icd")
        or c.get("codice_icf")
        or ""
    ).strip()
    lab = _label(c)
    if not disp:
        short = _label(c, max_len=18)
        disp = short if short != "Condizione" else "—"
    vas = _vas(c)
    strato = strato_p1_p2(c) or "P1"
    # Brand-new (prima volta sul percorso): vas_prev None è corretto.
    # Se lo storico ha già lo stesso stem (lookup), riempi VAS prec.
    return {
        "stem": stem,
        "codice": disp,
        "label": lab,
        "strato": strato,
        "sedute_count": max(1, int(sedute_count)),
        "last_seen": "—",
        "last_vas": vas,
        "vas_label": _vas_label(vas),
        "vas_prev": vas_prev,
        "vas_prev_label": _vas_label(vas_prev),
        "vas_attuale": vas,
        "vas_attuale_label": _vas_label(vas),
        "vas_trend": None,
        "vas_trend_mark": "",
        "vas_trend_label": "",
        "in_current": True,
        "on_this_seduta": True,
        "is_new": bool(is_new),
        "editable": edit_idx is not None,
        "edit_idx": edit_idx,
    }


def merge_attuali_into_trajectory(
    items: List[Mapping[str, Any]],
    codes: Any,
    *,
    prior_vas_by_stem: Optional[Mapping[str, Optional[float]]] = None,
) -> List[Dict[str, Any]]:
    """
    Unisce i codici P1/P2 della seduta corrente nella lista excursus.

    Evita duplicati per stem; marca ``on_this_seduta`` e ``is_new`` se assenti
    dallo storico (prima apparizione).

    Se un attuale non è già in ``items`` ma lo stem compare in
    ``prior_vas_by_stem`` (o in uno stem storico fuori pool), valorizza
    ``vas_prev`` invece di lasciare sempre vuoto il percorso «attuali-only».
    """
    out: List[Dict[str, Any]] = [dict(i) for i in (items or []) if isinstance(i, dict)]
    by_stem: Dict[str, Dict[str, Any]] = {}
    for it in out:
        st = str(it.get("stem") or "").strip()
        if st:
            by_stem[st] = it
            it["on_this_seduta"] = bool(it.get("on_this_seduta") or it.get("in_current"))
            it["in_current"] = bool(it.get("in_current") or it.get("on_this_seduta"))
            if "is_new" not in it:
                it["is_new"] = bool(
                    it.get("on_this_seduta") and int(it.get("sedute_count") or 0) <= 1
                )

    prior_idx: Dict[str, Optional[float]] = {}
    if isinstance(prior_vas_by_stem, Mapping):
        for k, v in prior_vas_by_stem.items():
            sk = str(k or "").strip()
            if sk:
                prior_idx[sk] = float(v) if isinstance(v, (int, float)) else None
    # Anche dagli item già in lista (vas_prev noto)
    for it in out:
        st = str(it.get("stem") or "").strip()
        if st and st not in prior_idx and isinstance(it.get("vas_prev"), (int, float)):
            prior_idx[st] = float(it["vas_prev"])
        # Se storico non in current ma ha last_vas / vas_attuale e sedute>=1,
        # quel valore è il «prev» per un attuale che rientra sullo stesso stem.
        if (
            st
            and st not in prior_idx
            and not it.get("on_this_seduta")
            and isinstance(it.get("vas_attuale"), (int, float))
        ):
            prior_idx[st] = float(it["vas_attuale"])
        elif (
            st
            and st not in prior_idx
            and not it.get("on_this_seduta")
            and isinstance(it.get("last_vas"), (int, float))
        ):
            prior_idx[st] = float(it["last_vas"])

    if not isinstance(codes, list):
        return out

    for i, c in enumerate(codes):
        if not isinstance(c, dict):
            continue
        strato = strato_p1_p2(c)
        if strato not in ("P1", "P2"):
            continue
        st = _stem(c)
        if not st:
            continue
        existing = by_stem.get(st)
        if existing is None:
            # Soft-equiv: ME84.2 vs ME84.2Z già in lista sotto altra chiave
            for alt in _stem_soft_keys(st):
                if alt != st and alt in by_stem:
                    existing = by_stem[alt]
                    by_stem[st] = existing
                    existing["stem"] = st
                    break
        if existing is not None:
            existing["in_current"] = True
            existing["on_this_seduta"] = True
            cur_vas = _vas(c)
            if cur_vas is not None:
                existing["vas_attuale"] = cur_vas
                existing["vas_attuale_label"] = _vas_label(cur_vas)
                existing["last_vas"] = cur_vas
                existing["vas_label"] = _vas_label(cur_vas)
            # Se vas_prev mancava ma lo storico index ce l'ha (anche soft-eq)
            if existing.get("vas_prev") is None:
                _found, prev_v = _lookup_prior_vas(prior_idx, st)
                if prev_v is not None:
                    existing["vas_prev"] = prev_v
                    existing["vas_prev_label"] = _vas_label(prev_v)
            if int(existing.get("sedute_count") or 0) > 1 or existing.get("vas_prev") is not None:
                existing["is_new"] = False
            elif "is_new" not in existing:
                existing["is_new"] = int(existing.get("sedute_count") or 0) <= 1
            continue
        # Nuova riga: cerca VAS prec. dallo storico stesso stem / soft-eq
        had_history, prev = _lookup_prior_vas(prior_idx, st)
        row = _row_from_current_code(
            c,
            edit_idx=i,
            vas_prev=prev if had_history else None,
            is_new=not had_history,
            sedute_count=2 if had_history else 1,
        )
        if had_history:
            row["is_new"] = False
            row["sedute_count"] = max(2, int(row.get("sedute_count") or 2))
        out.append(row)
        by_stem[st] = row
        for alt in _stem_soft_keys(st):
            by_stem.setdefault(alt, row)

    # Attuali in testa
    out.sort(key=lambda i: 0 if i.get("on_this_seduta") else 1)
    return out


def attach_trajectory_to_quick_metrics(
    quick_metrics: Dict[str, Any],
    trajectory: Optional[Mapping[str, Any]],
    *,
    codes_for_edit: Any = None,
) -> Dict[str, Any]:
    """Mergia ``trajectory`` in ``quick_metrics`` per il template codes synth unificato."""
    qm = dict(quick_metrics or {})
    traj = dict(trajectory or {}) if trajectory else {}
    items = [dict(i) for i in (traj.get("items") or []) if isinstance(i, dict)]
    prior_idx = traj.get("prior_vas_by_stem") if isinstance(traj.get("prior_vas_by_stem"), dict) else {}
    edit_src = codes_for_edit
    if edit_src is None:
        edit_src = qm.get("_codes_for_edit")
    if isinstance(edit_src, list) and edit_src:
        items = merge_attuali_into_trajectory(
            items, edit_src, prior_vas_by_stem=prior_idx
        )
        items = annotate_trajectory_edit_indices(items, edit_src)
    else:
        for it in items:
            it["on_this_seduta"] = bool(it.get("on_this_seduta") or it.get("in_current"))
            it["in_current"] = bool(it.get("in_current") or it.get("on_this_seduta"))
            if "is_new" not in it:
                it["is_new"] = bool(
                    it.get("on_this_seduta") and int(it.get("sedute_count") or 0) <= 1
                )
    qm["trajectory"] = items
    qm["trajectory_has"] = bool(items) or bool(traj.get("has_data"))
    n_p1 = sum(1 for i in items if i.get("strato") == "P1")
    n_p2 = sum(1 for i in items if i.get("strato") == "P2")
    qm["trajectory_n_p1"] = n_p1 if items else int(traj.get("n_p1") or 0)
    qm["trajectory_n_p2"] = n_p2 if items else int(traj.get("n_p2") or 0)
    qm["trajectory_n_ricorrenti"] = int(traj.get("n_ricorrenti") or 0)
    qm["trajectory_editable"] = any(bool(i.get("editable")) for i in items)
    return qm


def build_andamento_card_metrics(
    events: List[Mapping[str, Any]],
    analisi_by_colloquio: Mapping[int, Mapping[str, Any]],
    *,
    colloquio_id: int,
    quick_metrics: Optional[Mapping[str, Any]] = None,
    codes_for_edit: Any = None,
    max_items: int = 12,
) -> Dict[str, Any]:
    """
    Excursus per **una** card andamento/elenco sedute.

    A differenza del dettaglio ``/sedute/{id}`` (una sola ``current``), l'elenco
    renderizza N card nello stesso HTML: ogni card deve ricalcolare
    ``vas_prev`` con ``current_colloquio_id`` = quella seduta. Riutilizzare la
    trajectory globale della timeline (current=selected o None) lascia VAS
    prec. vuoti/sbagliati sulle altre card.
    """
    try:
        cid = int(colloquio_id)
    except (TypeError, ValueError):
        return dict(quick_metrics or {})
    traj = build_codes_trajectory(
        events,
        analisi_by_colloquio,
        current_colloquio_id=cid,
        max_items=max_items,
    )
    return attach_trajectory_to_quick_metrics(
        dict(quick_metrics or {}),
        traj,
        codes_for_edit=codes_for_edit,
    )
