# -*- coding: utf-8 -*-
"""
Step 1 in analisi evolutiva: estratto a delta (non catalogo da primo colloquio).

Dopo l'estrazione LLM, riorganizza gli array verso:
- `evoluzione_rispetto_seduta_precedente` — confronto andamento
- `sintomi_attuali` — solo novità o cambiamenti vs baseline
- `storia_recente` — iter nuovo (esami/piani), non sintomi statici
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set

from core.step1_iter_evolutivo import is_evolutivo_line
from core.step1_storia_filter import _RX_PIANO_HINT

_RX_DELTA = re.compile(
    r"(?i)\b("
    r"miglior|peggior|beneficio|progress|stabilizz|"
    r"seduta\s+precedent|volta\s+precedent|rispetto\s+(?:alla|alla\s+)?(?:seduta|volta)|"
    r"meglio\s+dell|peggio\s+dell|"
    r"sensazione\s+positiva|trattamento\s+effettuat"
    r")\b",
)
_RX_SINTOMO_LIKE = re.compile(
    r"(?i)^(dolore|limitazione|rigidit|difficolt|debolezza|tensione\s+muscolare)\b",
)
_RX_FRAGMENT_JUNK = re.compile(
    r"(?i)^("
    r"peso|\.|,-\s*|"
    r"zaino\s*,?\s*sebbene|"
    r"maggiore\s+estensione|"
    r"apertura\s+e\s+distensione|"
    r"personal\s+trainer|"
    r"valutare\s+percorso$"
    r")$",
    re.I,
)
_RX_OBIETTIVO_TERAPIA = re.compile(
    r"(?i)\b("
    r"stabilizzazione\s+ delle?\s+problematiche|"
    r"necessit[aà]\s+di\s+stabilizzazione|"
    r"come\s+obiettivo\s+terapeutico"
    r")\b",
)
_RX_SONNO_EVOL = re.compile(
    r"(?i)\b(miglioramento\s+del\s+sonno\s+notturn|dormo\s+meglio\s+la\s+notte|"
    r"riposo\s+notturno\s+miglior)\b",
)
_RX_PIANO_STORIA = re.compile(
    r"(?i)\b("
    r"personal\s+trainer|ginnastica\s+mirata|fare\s+la\s+spesa|zaino|"
    r"incoraggiare\s+il\s+nuoto|pianificare\s+un\s+percorso|contattare\s+un\s+personal|"
    r"dosaggio\s+dei\s+carichi|onde\s+d['\u2019]?urto"
    r")\b",
)

_DISTRETTI_PATTERNS: List[tuple] = [
    (re.compile(r"(?i)\b(cervical\w*|collo|neck)\b"), "cervicale"),
    (re.compile(r"(?i)\b(lombare|lombosacral|schiena|low\s+back|lumbar)\b"), "lombare"),
    (re.compile(r"(?i)\b(ginocchi\w*|knee)\b"), "ginocchio"),
    (re.compile(r"(?i)\b(tallone|calcane)\b"), "tallone"),
    (re.compile(r"(?i)\b(spall\w*|shoulder)\b"), "spalla"),
    (re.compile(r"(?i)\b(polpaccio)\b"), "polpaccio"),
    (re.compile(r"(?i)\b(anc[ae]|hip)\b"), "anca"),
    (re.compile(r"(?i)\b(masticaz|atm|mandibol|jaw)\b"), "atm"),
    (re.compile(r"(?i)\b(gomito|elbow)\b"), "gomito"),
    (re.compile(r"(?i)\b(coscia|crural\w*)\b"), "coscia"),
    (re.compile(r"(?i)\b(pied[ei]|alluce|plantare)\b"), "piede"),
]

_MAX_EVOLUZIONE = 14
_MAX_STORIA_ITER = 10
_MAX_SINTOMI = 22


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower())[:160]


def _parse_soap_descrizione_sintomi(desc: str) -> List[str]:
    """
    Spezza `subjective.descrizione_sintomi` (prosa + bullet inline « - …»).
    Allinea ai criteri evolutivi della seduta successiva (cervicale, notte, capo, ecc.).
    """
    text = (desc or "").strip()
    if not text:
        return []
    out: List[str] = []
    seen: Set[str] = set()

    def _push(chunk: str) -> None:
        t = chunk.strip().lstrip("-•* ").strip()
        if len(t) < 10:
            return
        k = _norm_key(t)
        if k in seen:
            return
        seen.add(k)
        out.append(t)

    for block in re.split(r"\n+", text):
        block = block.strip()
        if not block:
            continue
        subchunks = re.split(r"\s+-\s+", block)
        for i, ch in enumerate(subchunks):
            ch = ch.strip()
            if not ch:
                continue
            if i == 0 and len(subchunks) > 1:
                for sent in re.split(
                    r"(?<=\.)\s+(?=(?:Mal\s|Dolore\s|Riferisce\s|Fastidio\s|Rigidit))",
                    ch,
                ):
                    _push(sent)
            else:
                _push(ch)

    if not out and text:
        _push(text)
    return out


def _estratto_storia_da_soap_subjective(sub: Dict[str, Any]) -> Dict[str, List[str]]:
    """Anamnesi/comorbidità/esami da ``storia_clinica`` SOAP (anche senza lock operatore)."""
    out: Dict[str, List[str]] = {
        "anamnesi_patologica_remota": [],
        "farmaci_comorbidita_fattori_rischio": [],
        "esami_referti_citati": [],
        "storia_recente_problema_attuale": [],
        "evoluzione_rispetto_seduta_precedente": [],
    }
    storia = str(sub.get("storia_clinica") or "").strip()
    if not storia:
        return out
    try:
        from core.storia_clinica_ui import _edit_text_to_lines, split_storia_clinica_per_ui

        blocks = split_storia_clinica_per_ui(storia, subjective=sub)
        out["anamnesi_patologica_remota"] = _edit_text_to_lines(
            blocks.get("anamnesi_remota") or ""
        )[:32]
        out["farmaci_comorbidita_fattori_rischio"] = _edit_text_to_lines(
            blocks.get("comorbidita") or ""
        )[:24]
        out["esami_referti_citati"] = _edit_text_to_lines(blocks.get("esami") or "")[:20]
        out["storia_recente_problema_attuale"] = _edit_text_to_lines(
            blocks.get("iter") or ""
        )[:20]
        out["evoluzione_rispetto_seduta_precedente"] = _edit_text_to_lines(
            blocks.get("evoluzione") or ""
        )[:16]
    except Exception:
        pass
    return out


def _baseline_from_soap_analisi(analisi: Any) -> Optional[Dict[str, Any]]:
    """Baseline da SOAP precedente (S operatore + problemi clinici + storia clinica)."""
    if not isinstance(analisi, dict):
        return None
    soap_raw = analisi.get("analisi_soap") or analisi.get("soap_analysis")
    if isinstance(soap_raw, str):
        try:
            soap = json.loads(soap_raw)
        except Exception:
            return None
    elif isinstance(soap_raw, dict):
        soap = soap_raw
    else:
        return None
    sub = soap.get("subjective") or {}
    if isinstance(sub, str):
        try:
            sub = json.loads(sub)
        except Exception:
            sub = {}
    if not isinstance(sub, dict):
        sub = {}
    operator_lock = bool(sub.get("sintomi_riferiti_operatore"))

    if operator_lock:
        try:
            from core.soap_to_step1_operatore import estratto_operatore_da_soap

            op = estratto_operatore_da_soap(soap)
            if isinstance(op.get("estratto_strutturato"), dict) and op["estratto_strutturato"]:
                return {
                    **op,
                    "_step1_baseline_source": "soap_operatore",
                }
        except Exception:
            pass

    sintomi: List[str] = []
    desc = str(sub.get("descrizione_sintomi") or "").strip()
    if desc:
        sintomi.extend(_parse_soap_descrizione_sintomi(desc))
    ass = soap.get("assessment") or {}
    if isinstance(ass, dict):
        for p in ass.get("problemi_clinici") or []:
            if not isinstance(p, dict):
                continue
            d = str(p.get("descrizione") or p.get("problema") or "").strip()
            if len(d) >= 10:
                k = _norm_key(d)
                if k not in {_norm_key(x) for x in sintomi}:
                    sintomi.append(d)

    storia_estr = _estratto_storia_da_soap_subjective(sub)
    anam = storia_estr.get("anamnesi_patologica_remota") or []
    comorb = storia_estr.get("farmaci_comorbidita_fattori_rischio") or []
    esami = storia_estr.get("esami_referti_citati") or []
    iter_lines = storia_estr.get("storia_recente_problema_attuale") or []
    evo_lines = storia_estr.get("evoluzione_rispetto_seduta_precedente") or []

    if not sintomi and not anam and not comorb and not esami:
        return None

    estr: Dict[str, Any] = {}
    if sintomi:
        estr["sintomi_attuali"] = sintomi[:22]
    if anam:
        estr["anamnesi_patologica_remota"] = anam
    if comorb:
        estr["farmaci_comorbidita_fattori_rischio"] = comorb
    if esami:
        estr["esami_referti_citati"] = esami
    if iter_lines:
        estr["storia_recente_problema_attuale"] = iter_lines
    if evo_lines:
        estr["evoluzione_rispetto_seduta_precedente"] = evo_lines

    return {
        "estratto_strutturato": estr,
        "narrativa_clinica_estratta": desc[:8000] if desc else "",
        "_soap_sintomi_riferiti": desc[:8000] if desc else "",
        "_step1_baseline_source": "soap",
    }


def _merge_list_union_prefer_first(
    primary: Any,
    secondary: Any,
    *,
    max_items: int = 40,
) -> List[str]:
    """Unione di liste baseline: wording del primo gruppo se simile, altrimenti appende."""
    out: List[str] = []
    seen: Set[str] = set()

    def _push(raw: Any) -> None:
        t = str(raw or "").strip()
        if len(t) < 8:
            return
        k = _norm_key(t)
        if not k or k in seen:
            return
        # Near-duplicate: stessa chiave o inclusione testuale lunga
        for existing in out:
            ek = _norm_key(existing)
            if len(k) > 14 and len(ek) > 14 and (k in ek or ek in k):
                return
        seen.add(k)
        out.append(t)

    for src in (primary or [], secondary or []):
        if not isinstance(src, list):
            continue
        for it in src:
            _push(it)
            if len(out) >= max_items:
                return out
    return out


def _merge_baseline_step1_and_soap(
    step1: Optional[Dict[str, Any]],
    soap_b: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Unisce Step 1 precedente e storia SOAP (anamnesi/comorbidità complete, non solo delta)."""
    if not isinstance(step1, dict) and not isinstance(soap_b, dict):
        return None
    if not isinstance(soap_b, dict):
        return step1
    if not isinstance(step1, dict):
        return soap_b

    merged: Dict[str, Any] = dict(step1)
    e1 = step1.get("estratto_strutturato")
    e2 = soap_b.get("estratto_strutturato")
    if not isinstance(e1, dict):
        e1 = {}
    if not isinstance(e2, dict):
        e2 = {}

    sintomi: List[str] = []
    seen: Set[str] = set()
    for src in (e1.get("sintomi_attuali") or [], e2.get("sintomi_attuali") or []):
        for it in src:
            t = str(it).strip()
            if not t:
                continue
            k = _norm_key(t)
            if k in seen:
                continue
            seen.add(k)
            sintomi.append(t)

    estr = dict(e1)
    estr["sintomi_attuali"] = sintomi[:24]

    operator_baseline = bool(soap_b.get("_soap_operatore_baseline"))
    # SOAP operatore: wording SOAP prima; altrimenti unione Step1+SOAP (completa baseline).
    baseline_keys = (
        ("anamnesi_patologica_remota", 40),
        ("farmaci_comorbidita_fattori_rischio", 32),
        ("esami_referti_citati", 24),
        ("storia_recente_problema_attuale", 20),
        ("evoluzione_rispetto_seduta_precedente", 16),
        ("fattori_aggravanti", 12),
        ("fattori_allevianti", 12),
    )
    for key, max_n in baseline_keys:
        e1_items = e1.get(key) if isinstance(e1.get(key), list) else []
        e2_items = e2.get(key) if isinstance(e2.get(key), list) else []
        if not e1_items and not e2_items:
            continue
        if operator_baseline:
            # SOAP editata dal terapista: autoritativa (niente junk LLM residuo).
            estr[key] = list(e2_items)[:max_n] if e2_items else list(e1_items)[:max_n]
        elif len(e2_items) >= len(e1_items):
            estr[key] = _merge_list_union_prefer_first(e2_items, e1_items, max_items=max_n)
        else:
            estr[key] = _merge_list_union_prefer_first(e1_items, e2_items, max_items=max_n)

    if operator_baseline:
        merged["_soap_operatore_baseline"] = True

    merged["estratto_strutturato"] = estr

    soap_desc = str(soap_b.get("_soap_sintomi_riferiti") or soap_b.get("narrativa_clinica_estratta") or "")
    narr = str(step1.get("narrativa_clinica_estratta") or "").strip()
    if soap_desc:
        merged["_soap_sintomi_riferiti"] = soap_desc
        merged["narrativa_clinica_estratta"] = (
            f"{narr}\n\n[Sintomi riferiti SOAP seduta precedente]\n{soap_desc}".strip()
            if narr
            else soap_desc
        )
    merged["_step1_baseline_source"] = "step1+soap"
    return merged


def load_previous_colloquio_id(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
) -> Optional[int]:
    cid, _, _ = load_previous_colloquio_ref(db, paziente_id, colloquio_id_escluso)
    return cid


def load_previous_colloquio_ref(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
) -> tuple[Optional[int], str, str]:
    """Ultimo colloquio precedente: (id, data display, data ISO YYYY-MM-DD)."""
    if db is None or not paziente_id:
        return None, "", ""
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            data_corrente = None
            if colloquio_id_escluso is not None and str(colloquio_id_escluso).strip() != "":
                cur.execute(
                    "SELECT data_colloquio FROM colloqui WHERE id = ?",
                    (colloquio_id_escluso,),
                )
                rc = cur.fetchone()
                data_corrente = rc[0] if rc and rc[0] else None
            if data_corrente:
                cur.execute(
                    """
                    SELECT id, data_colloquio FROM colloqui
                    WHERE paziente_id = ? AND id != ?
                      AND data_colloquio < ?
                    ORDER BY data_colloquio DESC, id DESC
                    LIMIT 1
                    """,
                    (str(paziente_id), colloquio_id_escluso, data_corrente),
                )
            else:
                cur.execute(
                    """
                    SELECT id, data_colloquio FROM colloqui
                    WHERE paziente_id = ? AND id != ?
                    ORDER BY data_colloquio DESC, id DESC
                    LIMIT 1
                    """,
                    (str(paziente_id), colloquio_id_escluso),
                )
            row = cur.fetchone()
        if not row or row[0] is None:
            return None, "", ""
        cid = int(row[0])
        raw_d = row[1] if len(row) > 1 else None
        disp = ""
        iso = ""
        if raw_d:
            disp = str(raw_d)[:10].replace("/", "-")
            try:
                from models.colloqui import ColloquioModel

                disp = ColloquioModel(db).formatta_data_per_visualizzazione(raw_d)
            except Exception:
                pass
            try:
                from core.seduta_percorso_clinico import parse_data_colloquio_date

                parsed_d = parse_data_colloquio_date(raw_d)
                if parsed_d is not None:
                    iso = parsed_d.isoformat()
            except Exception:
                iso = str(raw_d)[:10].replace("/", "-")
        return cid, disp, iso
    except Exception:
        return None, "", ""


def load_previous_soap_full(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
    *,
    analisi_model: Any = None,
) -> Optional[Dict[str, Any]]:
    """SOAP JSON dell'ultima analisi completata prima del colloquio corrente."""
    if analisi_model is None or not paziente_id:
        return None
    cid = load_previous_colloquio_id(db, str(paziente_id), colloquio_id_escluso)
    if not cid:
        return None
    try:
        rows = analisi_model.get_analisi_by_colloquio_id(cid)
        analisi = rows[0] if isinstance(rows, list) and rows else rows
        if not isinstance(analisi, dict):
            return None
        soap_raw = analisi.get("analisi_soap") or analisi.get("soap_analysis")
        if isinstance(soap_raw, str):
            try:
                soap = json.loads(soap_raw)
            except Exception:
                return None
        elif isinstance(soap_raw, dict):
            soap = soap_raw
        else:
            return None
        return soap if isinstance(soap, dict) and soap else None
    except Exception:
        return None


def load_previous_baseline(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
    *,
    analisi_model: Any = None,
) -> tuple[Optional[Dict[str, Any]], str]:
    """
    Baseline evolutiva: Step 1 precedente **e** sintomi riferiti dalla SOAP precedente (merge).
    Ritorna source in ('step1+soap', 'step1', 'soap', 'none').
    """
    step1 = load_previous_step1_parsed(db, paziente_id, colloquio_id_escluso)
    soap_b: Optional[Dict[str, Any]] = None
    prev_cid, prev_data_disp, prev_data_iso = load_previous_colloquio_ref(
        db, paziente_id, colloquio_id_escluso
    )
    if prev_cid and analisi_model is not None:
        try:
            rows = analisi_model.get_analisi_by_colloquio_id(prev_cid)
            analisi = rows[0] if isinstance(rows, list) and rows else rows
            soap_b = _baseline_from_soap_analisi(analisi)
        except Exception:
            soap_b = None

    merged = _merge_baseline_step1_and_soap(step1, soap_b)
    if isinstance(merged, dict):
        sanitize_baseline_step1_inplace(merged)
        if prev_data_disp:
            merged["_data_colloquio_precedente"] = prev_data_disp
        if prev_data_iso:
            merged["_data_colloquio_precedente_iso"] = prev_data_iso
        src = str(merged.get("_step1_baseline_source") or "step1+soap")
        return merged, src
    if isinstance(soap_b, dict):
        sanitize_baseline_step1_inplace(soap_b)
        if prev_data_disp:
            soap_b["_data_colloquio_precedente"] = prev_data_disp
        if prev_data_iso:
            soap_b["_data_colloquio_precedente_iso"] = prev_data_iso
        return soap_b, "soap"
    return None, "none"


def sanitize_baseline_step1_inplace(step1: Optional[Dict[str, Any]]) -> None:
    """Pulizia baseline prima di prompt evolutivo / merge (anti-propagazione cataloghi)."""
    if not isinstance(step1, dict):
        return
    try:
        from core.step1_pipeline import needs_step1_resanitize, sanitize_step1_parsed_inplace

        if needs_step1_resanitize(step1):
            sanitize_step1_parsed_inplace(step1)
    except Exception:
        pass


def load_previous_step1_parsed(
    db: Any,
    paziente_id: str,
    colloquio_id_escluso: Any,
) -> Optional[Dict[str, Any]]:
    """Ultimo `step1_clinical_extract_json` del paziente (colloquio precedente)."""
    if db is None or not paziente_id:
        return None
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT step1_clinical_extract_json
                FROM colloqui
                WHERE paziente_id = ?
                  AND id != ?
                  AND step1_clinical_extract_json IS NOT NULL
                  AND TRIM(step1_clinical_extract_json) != ''
                ORDER BY data_colloquio DESC, id DESC
                LIMIT 1
                """,
                (str(paziente_id), colloquio_id_escluso),
            )
            row = cur.fetchone()
        if not row or not row[0]:
            return None
        data = json.loads(row[0])
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def format_baseline_step1_for_prompt(prev: Optional[Dict[str, Any]], *, max_lines: int = 35) -> str:
    """Sintesi compatta dello Step 1 precedente per il prompt evolutivo."""
    if not isinstance(prev, dict):
        return ""
    estr = prev.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return ""
    lines: List[str] = []
    try:
        from core.step1_linguistic_disambig import extract_baseline_motivo_themes, format_motivo_baseline_hint

        hint = format_motivo_baseline_hint(extract_baseline_motivo_themes(prev))
        if hint:
            lines.append(f"- [{hint}]")
    except Exception:
        pass

    soap_sr = str(prev.get("_soap_sintomi_riferiti") or "").strip()
    if soap_sr:
        lines.append("- [Sintomi riferiti SOAP seduta precedente — criteri per confronto evolutivo]")
        for sent in _parse_soap_descrizione_sintomi(soap_sr)[:10]:
            lines.append(f"- [SOAP S] {sent[:280]}")

    for key, title in (
        ("sintomi_attuali", "Sintomi (baseline)"),
        ("anamnesi_patologica_remota", "Anamnesi remota (baseline)"),
        ("storia_recente_problema_attuale", "Iter precedente"),
        ("fattori_aggravanti", "Fattori aggravanti (baseline)"),
        ("fattori_allevianti", "Fattori allevianti (baseline)"),
    ):
        items = estr.get(key)
        if not isinstance(items, list):
            continue
        for it in items[:12]:
            t = str(it).strip()
            if t:
                lines.append(f"- [{title}] {t}")
            if len(lines) >= max_lines:
                break
        if len(lines) >= max_lines:
            break
    return "\n".join(lines)


def _baseline_keys(prev: Optional[Dict[str, Any]]) -> Set[str]:
    keys: Set[str] = set()
    if not isinstance(prev, dict):
        return keys
    estr = prev.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return keys
    for k in ("sintomi_attuali", "anamnesi_patologica_remota", "storia_recente_problema_attuale"):
        for it in estr.get(k) or []:
            nk = _norm_key(str(it))
            if len(nk) >= 10:
                keys.add(nk)
    return keys


def _distretti_in_line(text: str) -> Set[str]:
    out: Set[str] = set()
    for rx, label in _DISTRETTI_PATTERNS:
        if rx.search(text or ""):
            out.add(label)
    return out


def _baseline_distretti(prev: Optional[Dict[str, Any]]) -> Set[str]:
    out: Set[str] = set()
    if not isinstance(prev, dict):
        return out
    estr = prev.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return out
    for it in estr.get("sintomi_attuali") or []:
        out |= _distretti_in_line(str(it))
    return out


def _matches_baseline_symptom(
    line: str,
    baseline_keys: Set[str],
    baseline_distretti: Set[str],
) -> bool:
    k = _norm_key(line)
    if baseline_keys and k in baseline_keys:
        return True
    if not baseline_distretti:
        return False
    dist = _distretti_in_line(line)
    return bool(dist and dist & baseline_distretti)


def _is_delta_line(text: str) -> bool:
    if not (text or "").strip():
        return False
    try:
        from core.step1_storia_filter import is_generic_mobility_benefit_line

        if is_generic_mobility_benefit_line(text):
            return False
    except Exception:
        pass
    if is_evolutivo_line(text) or _RX_DELTA.search(text):
        return True
    return False


def apply_step1_evolutivo_postprocess_inplace(
    data: Dict[str, Any],
    previous: Optional[Dict[str, Any]],
) -> List[str]:
    """
    Riallinea l'estratto corrente alla logica seduta evolutiva.
    Ritorna warning per la pipeline.
    """
    warnings: List[str] = []
    if not isinstance(data, dict):
        return warnings

    estr = data.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        data["estratto_strutturato"] = estr

    try:
        from core.step1_bullet_merge import merge_fragment_bullets

        for key in (
            "sintomi_attuali",
            "sintomi_invariati_rispetto_baseline",
            "storia_recente_problema_attuale",
            "evoluzione_rispetto_seduta_precedente",
            "anamnesi_patologica_remota",
            "piano_esplicito",
            "reperti_obiettivi_terapista",
        ):
            raw = estr.get(key)
            if isinstance(raw, list) and raw:
                estr[key] = merge_fragment_bullets(raw)
    except Exception:
        pass

    baseline = _baseline_keys(previous)
    baseline_dist = _baseline_distretti(previous)
    try:
        from core.step1_linguistic_disambig import extract_baseline_motivo_themes

        motivo_themes = extract_baseline_motivo_themes(previous)
    except Exception:
        motivo_themes = {}
    evoluzione: List[str] = []
    storia_iter: List[str] = []
    sintomi_out: List[str] = []
    sintomi_invariati: List[str] = []
    anam_new: List[str] = []
    seen: Set[str] = set()

    for raw in estr.get("sintomi_invariati_rispetto_baseline") or []:
        line = str(raw).strip()
        if line:
            sintomi_invariati.append(line)

    def _add_unique(bucket: List[str], line: str) -> None:
        k = _norm_key(line)
        if not k or len(k) < 8 or k in seen:
            return
        if _RX_FRAGMENT_JUNK.match(line.strip()):
            return
        seen.add(k)
        bucket.append(line.strip())

    try:
        from core.step1_storia_filter import (
            _RX_FUNZIONALE_CARICO,
            is_catalog_synthesis_line,
        )

        for raw in estr.get("evoluzione_rispetto_seduta_precedente") or []:
            line = str(raw).strip()
            if not line or is_catalog_synthesis_line(line):
                continue
            if _RX_FUNZIONALE_CARICO.search(line) or _is_delta_line(line):
                _add_unique(evoluzione, line)
    except Exception:
        pass

    for raw in estr.get("sintomi_attuali") or []:
        line = str(raw).strip()
        if not line:
            continue
        if _is_delta_line(line):
            _add_unique(evoluzione, line)
            continue
        if _matches_baseline_symptom(line, baseline, baseline_dist):
            _add_unique(sintomi_invariati, line)
            continue
        _add_unique(sintomi_out, line)

    for raw in estr.get("storia_recente_problema_attuale") or []:
        line = str(raw).strip()
        if not line:
            continue
        try:
            from core.step1_linguistic_disambig import (
                is_false_sleep_improvement_line,
                is_paresthesia_addormenta_context,
                rewrite_as_motivo_consulto_line,
            )

            if is_false_sleep_improvement_line(line) or is_paresthesia_addormenta_context(
                line
            ):
                _add_unique(
                    sintomi_out,
                    rewrite_as_motivo_consulto_line(line, themes=motivo_themes),
                )
                continue
        except Exception:
            pass
        if _RX_SONNO_EVOL.search(line):
            _add_unique(evoluzione, line)
            continue
        if _RX_PIANO_STORIA.search(line) or _RX_PIANO_HINT.search(line):
            try:
                from core.step1_storia_filter import _RX_FUNZIONALE_CARICO

                if _RX_FUNZIONALE_CARICO.search(line):
                    _add_unique(evoluzione, line)
                    continue
            except Exception:
                pass
            piano = estr.get("piano_esplicito")
            if not isinstance(piano, list):
                piano = []
            if _norm_key(line) not in {_norm_key(str(x)) for x in piano}:
                estr["piano_esplicito"] = list(piano) + [line]
            continue
        if _is_delta_line(line):
            _add_unique(evoluzione, line)
        elif _RX_SINTOMO_LIKE.match(line):
            if _matches_baseline_symptom(line, baseline, baseline_dist):
                _add_unique(sintomi_invariati, line)
                continue
            _add_unique(sintomi_out, line)
        elif re.search(r"(?i)\b(risonanza|radiograf|tac\b|rm\b|esame)\b", line):
            _add_unique(storia_iter, line)
        elif not baseline or _norm_key(line) not in baseline:
            _add_unique(storia_iter, line)

    prev_anam = set()
    if isinstance(previous, dict):
        pe = (previous.get("estratto_strutturato") or {}).get("anamnesi_patologica_remota") or []
        prev_anam = {_norm_key(str(x)) for x in pe if str(x).strip()}

    for raw in estr.get("anamnesi_patologica_remota") or []:
        line = str(raw).strip()
        if not line:
            continue
        if prev_anam and _norm_key(line) in prev_anam:
            continue
        _add_unique(anam_new, line)

    try:
        from core.step1_storia_filter import filter_storia_recente_antiloop

        storia_filt, piano_extra, anam_extra, sint_extra = filter_storia_recente_antiloop(storia_iter)
        storia_iter = storia_filt
        piano = estr.get("piano_esplicito")
        if not isinstance(piano, list):
            piano = []
        piano_keys = {_norm_key(str(x)) for x in piano}
        for pl in piano_extra:
            if _norm_key(pl) not in piano_keys:
                piano.append(pl)
                piano_keys.add(_norm_key(pl))
        estr["piano_esplicito"] = piano[:24]
        for al in anam_extra:
            _add_unique(anam_new, al)
        sintomi = estr.get("sintomi_attuali")
        if not isinstance(sintomi, list):
            sintomi = []
        for sl in sint_extra:
            _add_unique(sintomi, sl)
        estr["sintomi_attuali"] = sintomi[:24]
    except Exception:
        pass

    try:
        from core.step1_storia_filter import (
            _RX_FUNZIONALE_CARICO,
            dedupe_lines,
            filter_evolution_lines,
        )

        evoluzione = filter_evolution_lines(evoluzione, max_items=_MAX_EVOLUZIONE)
        try:
            from core.step1_linguistic_disambig import demote_false_sleep_from_evolution

            evoluzione, sint_extra = demote_false_sleep_from_evolution(
                evoluzione, themes=motivo_themes
            )
            for sx in sint_extra:
                _add_unique(sintomi_out, sx)
        except Exception:
            pass
        piano_list = estr.get("piano_esplicito")
        if not isinstance(piano_list, list):
            piano_list = []
        piano_clean: List[str] = []
        for pl in piano_list:
            ps = str(pl).strip()
            if not ps:
                continue
            if _RX_FUNZIONALE_CARICO.search(ps) and not re.search(
                r"(?i)\b(continuare|valutare|onde|trainer|esercizi|sedut)\b", ps
            ):
                _add_unique(
                    evoluzione,
                    ps if len(ps) > 20 else "Miglioramento tolleranza attività con carico (es. spesa con zaino).",
                )
                continue
            piano_clean.append(ps)
        estr["piano_esplicito"] = dedupe_lines(piano_clean, max_items=16)
        evoluzione = filter_evolution_lines(evoluzione, max_items=_MAX_EVOLUZIONE)
    except Exception:
        pass

    estr["evoluzione_rispetto_seduta_precedente"] = evoluzione[:_MAX_EVOLUZIONE]
    estr["storia_recente_problema_attuale"] = storia_iter[:_MAX_STORIA_ITER]
    estr["sintomi_attuali"] = sintomi_out[:_MAX_SINTOMI]
    if sintomi_invariati:
        from core.step1_storia_filter import dedupe_lines

        estr["sintomi_invariati_rispetto_baseline"] = dedupe_lines(
            sintomi_invariati, max_items=_MAX_SINTOMI
        )
    elif previous:
        estr["sintomi_invariati_rispetto_baseline"] = []

    def _accumulate_baseline_field(
        field: str,
        *,
        current_delta: Optional[List[str]] = None,
        max_items: int = 40,
        delta_key: str = "",
    ) -> None:
        """Precedente + novità odierne (non lasciare solo il delta LLM)."""
        prev_lines: List[str] = []
        if isinstance(previous, dict):
            pe = (previous.get("estratto_strutturato") or {}).get(field) or []
            prev_lines = [str(x).strip() for x in pe if str(x).strip()]
        cur_raw = current_delta
        if cur_raw is None:
            cur_raw = estr.get(field) if isinstance(estr.get(field), list) else []
        cur_lines = [str(x).strip() for x in (cur_raw or []) if str(x).strip()]
        prev_keys = {_norm_key(x) for x in prev_lines}
        delta_only = [x for x in cur_lines if _norm_key(x) not in prev_keys]
        # Near-dup filter vs previous
        delta_clean: List[str] = []
        for line in delta_only:
            k = _norm_key(line)
            if any(
                len(k) > 14 and len(_norm_key(p)) > 14 and (k in _norm_key(p) or _norm_key(p) in k)
                for p in prev_lines
            ):
                continue
            delta_clean.append(line)
        cumulative = _merge_list_union_prefer_first(prev_lines, delta_clean, max_items=max_items)
        estr[field] = cumulative
        if delta_key and delta_clean:
            estr[delta_key] = delta_clean[:20]

    # Baseline cumulativa: anamnesi + comorbidità/farmaci + esami
    _accumulate_baseline_field(
        "anamnesi_patologica_remota",
        current_delta=anam_new,
        max_items=40,
        delta_key="anamnesi_patologica_remota_delta",
    )
    _accumulate_baseline_field(
        "farmaci_comorbidita_fattori_rischio",
        max_items=32,
        delta_key="farmaci_comorbidita_fattori_rischio_delta",
    )
    _accumulate_baseline_field(
        "esami_referti_citati",
        max_items=24,
        delta_key="esami_referti_citati_delta",
    )

    from core.step1_longitudinale import ensure_estratto_keys

    ensure_estratto_keys(estr)
    data["_step1_baseline_present"] = bool(baseline)
    if baseline:
        data["_step1_modalita"] = "evolutiva"
        try:
            from core.seduta_percorso_clinico import (
                annota_step1_natura_seduta,
                annota_step1_tipo_seduta,
                calcola_giorni_da_seduta_precedente,
                classifica_natura_presentazione,
                classifica_tipo_seduta_percorso,
                estrai_motivo_baseline_da_step1,
            )

            testo = str(data.get("_testo_colloquio_per_tipo") or data.get("testo_sorgente") or "")
            motivo_base = estrai_motivo_baseline_da_step1(previous)
            data["_motivo_baseline_percorso"] = motivo_base
            giorni = calcola_giorni_da_seduta_precedente(
                data_corrente=data.get("_data_colloquio_corrente"),
                baseline_step1=previous,
            )
            if giorni is None:
                raw_g = data.get("_giorni_da_seduta_precedente")
                if raw_g is not None:
                    try:
                        giorni = int(raw_g)
                    except (TypeError, ValueError):
                        giorni = None
            tipo = classifica_tipo_seduta_percorso(
                testo,
                step1_parsed=data,
                ha_sedute_precedenti=True,
                motivo_baseline=motivo_base,
                giorni_da_seduta_precedente=giorni,
            )
            annota_step1_tipo_seduta(data, tipo)
            natura = classifica_natura_presentazione(
                testo,
                tipo=tipo,
                step1_parsed=data,
                motivo_baseline=motivo_base,
            )
            annota_step1_natura_seduta(data, natura)
        except Exception:
            pass
        soap_sr = str(previous.get("_soap_sintomi_riferiti") or "").strip()
        if soap_sr:
            data["_motivo_seduta_precedente_archivio"] = soap_sr
        periodo = str(previous.get("_data_colloquio_precedente") or "").strip()
        if periodo:
            data["_periodo_seduta_precedente"] = periodo
        data["_step1_baseline_lateralita"] = previous
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                _LATERALITA_POSTPROCESS_FLAG,
                applica_postprocess_lateralita_step1,
            )

            raw_t = str(
                data.get("_testo_colloquio_grezzo")
                or data.get("testo_colloquio_grezzo")
                or data.get("_testo_colloquio_per_tipo")
                or data.get("testo_sorgente")
                or ""
            )
            if raw_t.strip() and not str(data.get("_testo_colloquio_grezzo") or "").strip():
                data["_testo_colloquio_grezzo"] = raw_t.strip()
            data.pop(_LATERALITA_POSTPROCESS_FLAG, None)
            applica_postprocess_lateralita_step1(
                data,
                transcript=raw_t,
                baseline_prev=previous,
            )
        except Exception:
            pass
        warnings.append(
            f"step1_evolutivo: baseline {len(baseline)} righe; "
            f"delta {len(evoluzione)} evoluzione, {len(sintomi_out)} sintomi nuovi/cambiati."
        )
    else:
        data["_step1_modalita"] = "primo"
        warnings.append(
            "step1_evolutivo: nessuna baseline Step 1 precedente; "
            "modalità forzata a primo (F6 reconcile evoluzione)."
        )
    return warnings


def build_analisi_evolutiva_from_step1(
    step1_parsed: Optional[Dict[str, Any]],
    previous: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Costruisce `analisi_evolutiva` con schema dashboard (migliorati/peggiorati/invariati/nuovi)."""
    if not isinstance(step1_parsed, dict):
        return {}
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return {}

    evo = [str(x).strip() for x in (estr.get("evoluzione_rispetto_seduta_precedente") or []) if str(x).strip()]
    sintomi = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
    invariati_saved = [
        str(x).strip() for x in (estr.get("sintomi_invariati_rispetto_baseline") or []) if str(x).strip()
    ]

    baseline_keys = _baseline_keys(previous)
    baseline_dist = _baseline_distretti(previous)
    # Se manca previous, usa comunque gli invariati già classificati come baseline nota
    if not baseline_keys and not baseline_dist:
        for line in invariati_saved:
            nk = _norm_key(line)
            if len(nk) >= 10:
                baseline_keys.add(nk)
            baseline_dist |= _distretti_in_line(line)

    migliorati: List[str] = []
    peggiorati: List[str] = []
    invariati: List[str] = []
    nuovi_emersi: List[str] = []
    seen_cs: Set[str] = set()

    def _push(bucket: List[str], line: str) -> None:
        k = _norm_key(line)
        if not k or k in seen_cs:
            return
        seen_cs.add(k)
        bucket.append(line.strip())

    try:
        from core.step1_storia_filter import (
            _RX_PIANO_HINT,
            filter_evolution_lines,
            is_generic_mobility_benefit_line,
        )

        evo_filtered = filter_evolution_lines(evo, max_items=10)
    except Exception:
        evo_filtered = evo[:10]

    _rx_neg_peggior = re.compile(r"(?i)\bnon\s+peggior|\bsenza\s+peggior|\bnon\s+si\s+[eè]\s+peggior")
    _rx_neg_miglior = re.compile(r"(?i)\bnon\s+(?:pi[uù]\s+)?miglior|\bsenza\s+miglior|\bnon\s+migliorat")
    _rx_peggior = re.compile(r"(?i)\bpeggior\w*")
    _rx_miglior = re.compile(
        r"(?i)\b(miglior\w*|beneficio|positiv\w*|progress\w*|meglio|pi[uù]\s+fluid|fluidit[aà])\b"
    )
    _rx_invariato = re.compile(
        r"(?i)\b(invariat\w*|persiste|stabile|resta\s+uguale|come\s+prima|senza\s+variazioni)\b"
    )

    for line in evo_filtered:
        if _RX_OBIETTIVO_TERAPIA.search(line):
            continue
        try:
            if _RX_PIANO_HINT.search(line):
                continue
            if is_generic_mobility_benefit_line(line):
                continue
        except Exception:
            pass
        # Negazioni prima dei match positivi (evita «non peggiorato» → peggiorati)
        if _rx_neg_peggior.search(line) or _rx_neg_miglior.search(line):
            _push(invariati, line)
        elif _rx_peggior.search(line):
            _push(peggiorati, line)
        elif _rx_miglior.search(line):
            _push(migliorati, line)
        elif _rx_invariato.search(line):
            _push(invariati, line)
        else:
            # Senza segnale chiaro: NON assumere miglioramento
            _push(invariati, line)

    for line in invariati_saved:
        _push(invariati, line)

    dist_gia_classificati: Set[str] = set()
    for bucket in (migliorati, peggiorati, invariati):
        for line in bucket:
            dist_gia_classificati |= _distretti_in_line(line)

    for line in sintomi:
        dist = _distretti_in_line(line)
        # Già coperto da un bucket evolutivo sullo stesso distretto → non è «nuovo»
        if dist and dist & dist_gia_classificati:
            continue
        if _matches_baseline_symptom(line, baseline_keys, baseline_dist):
            _push(invariati, line)
        else:
            _push(nuovi_emersi, line)

    if not (migliorati or peggiorati or invariati or nuovi_emersi):
        return {}

    migliora_n = len(migliorati)
    peggiora_n = len(peggiorati)
    if migliora_n > peggiora_n and migliora_n > 0:
        trend = "miglioramento"
    elif peggiora_n > migliora_n and peggiora_n > 0:
        trend = "peggioramento"
    elif migliora_n and peggiora_n:
        trend = "misto"
    else:
        trend = "stabile"

    andamento_parts = migliorati + peggiorati + (invariati[:2] if not (migliorati or peggiorati) else [])
    if not andamento_parts:
        andamento_parts = evo_filtered[:3]
    andamento = "; ".join(andamento_parts[:5]) if andamento_parts else trend

    efficacia = next(
        (
            x
            for x in evo + migliorati
            if re.search(
                r"(?i)\b(beneficio|terapia|trattament|movimento|terapia\s+in\s+corso|meglio)\b",
                x,
            )
        ),
        "",
    )

    return {
        "trend_evolutivo": trend,
        "andamento_globale": andamento,
        "confronto_sintomi": {
            "migliorati": migliorati[:12],
            "peggiorati": peggiorati[:12],
            "invariati": invariati[:16],
            "nuovi_emersi": nuovi_emersi[:12],
        },
        "efficacia_interventi": efficacia,
    }


def arricchisci_analisi_evolutiva_thin(evo: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Se Gemini ha lasciato etichette vuote (es. andamento=`miglioramento`), espande dai bucket."""
    if not isinstance(evo, dict):
        return {}
    out = dict(evo)
    cs = out.get("confronto_sintomi") if isinstance(out.get("confronto_sintomi"), dict) else {}
    mig = [str(x).strip() for x in (cs.get("migliorati") or []) if str(x).strip()]
    peg = [str(x).strip() for x in (cs.get("peggiorati") or []) if str(x).strip()]
    inv = [str(x).strip() for x in (cs.get("invariati") or []) if str(x).strip()]
    thin_labels = {
        "",
        "miglioramento",
        "peggioramento",
        "stabile",
        "misto",
        "in valutazione",
        "positiva",
        "negativa",
        "in corso",
        "da valutare",
    }
    andamento = str(out.get("andamento_globale") or "").strip()
    if andamento.lower() in thin_labels or len(andamento) < 24:
        parts = mig + peg + (inv[:2] if not (mig or peg) else [])
        if parts:
            out["andamento_globale"] = "; ".join(parts[:5])
    efficacia = str(out.get("efficacia_interventi") or "").strip()
    if efficacia.lower() in thin_labels or len(efficacia) < 12:
        richer = next(
            (
                x
                for x in mig + peg
                if re.search(r"(?i)\b(beneficio|terapia|trattament|meglio|miglior)\b", x)
            ),
            "",
        )
        if richer:
            out["efficacia_interventi"] = richer
        elif mig and not peg:
            out["efficacia_interventi"] = (
                "Segnali di beneficio su: " + "; ".join(m[:80] for m in mig[:2])
            )
        elif peg and not mig:
            out["efficacia_interventi"] = "Da rivalutare: persistono segnali di peggioramento."
        elif not efficacia:
            out["efficacia_interventi"] = "In corso di valutazione."
    return out


def applica_soap_corpo_da_step1_evolutiva(
    soap: Dict[str, Any],
    risultato: Dict[str, Any],
    *,
    testo_per_soap: str,
    step1_parsed: Optional[Dict[str, Any]],
    db: Any = None,
    paziente_id: Optional[str] = None,
    colloquio_id_escluso: Any = None,
    analisi_model: Any = None,
) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Seduta evolutiva: bozza unificata Step 1 + SOAP precedente (unico percorso)."""
    if not isinstance(step1_parsed, dict):
        return soap, risultato

    try:
        from core.step1_soap_bozza_evolutiva import applica_soap_evolutiva_da_step1

        return applica_soap_evolutiva_da_step1(
            soap,
            risultato,
            testo_per_soap=testo_per_soap,
            step1_parsed=step1_parsed,
            db=db,
            paziente_id=paziente_id,
            colloquio_id_escluso=colloquio_id_escluso,
            analisi_model=analisi_model,
        )
    except Exception:
        import logging

        logging.getLogger(__name__).warning(
            "Bozza SOAP evolutiva non applicata.",
            exc_info=True,
        )
        return soap, risultato
