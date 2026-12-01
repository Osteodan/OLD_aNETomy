# -*- coding: utf-8 -*-
"""
P0 — Coverage gate grezzo → SOAP (S∪O∪A).

Sicurezza: integra SOLO linee cliniche template/validate.
MAI appendere o preservare dump ASR grezzo in S.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_MARKER_SPECS: Tuple[Tuple[str, str, Dict[str, Any]], ...] = (
    ("clavicola", r"clavicol\w*", {"kind": "anat"}),
    ("coccige", r"coccig\w*", {"kind": "anat"}),
    ("gamba", r"\b(?:gamba|coscia)\b", {"kind": "anat", "need": r"sciatic|piriform|tiragg|dolore\s+dietro|cosci\w*\s+(?:sinistr|destr)"}),
    ("iliaca", r"iliac\w*", {"kind": "anat"}),
    ("piede", r"\b(?:piede|dito)\b", {"kind": "anat", "need": r"scossa|elettric|ipersens|livido|dolor|male"}),
    ("intestino", r"\b(?:intestin\w*|disbios\w*)\b", {"kind": "anat"}),
    ("diaframma", r"diaframm\w*", {"kind": "anat"}),
    ("spalla", r"\bspalla\b", {"kind": "anat"}),
    ("scossa", r"scossa\s+elettric\w*", {"kind": "sintomo"}),
    ("yoga", r"\byoga\b", {"kind": "evento", "min_count": 2}),
)

# Legacy template rimossi — policy in ``core.soap_evidence_gate.safe_coverage_line_for_marker``.
_EXTRAS_SICURI: Tuple[Tuple[str, str, str], ...] = ()

_RX_TERAPISTA_LINE = re.compile(
    r"(?i)^\s*(?:\[?\s*terapista\s*\]?|ti\s+spiego|allora\s+ti|"
    r"facciamo\s+(?:un|una)|ti\s+mando|ti\s+mander|"
    r"mettiamo|misuro|palpo|valutiamo)\b"
)
_RX_PLACEHOLDER = re.compile(r"(?i)nessun\s+dato\s+clinico\s+esplicito")
_RX_TAG_ATTORE = re.compile(r"(?i)\[\s*(?:paziente|terapista|operatore)\s*\]")
_RX_DIALOG_OPENER = re.compile(
    r"(?i)^\s*(?:riferisce\s+)?(?:buttami|fai\s+conto|come\s+va\??|dimmi|"
    r"allora\s+quello|capito\s+che)\b"
)


def _strip_timestamps(text: str) -> str:
    t = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(text or ""))
    return re.sub(r"\s+", " ", t).strip()


def testo_voce_paziente_approssimata(grezzo: str) -> str:
    raw = str(grezzo or "")
    if not raw.strip():
        return ""
    parts: List[str] = []
    chunks = re.split(r"(?i)\[\s*paziente\s*\]", raw)
    if len(chunks) > 1:
        for ch in chunks[1:]:
            pezzo = re.split(r"(?i)\[\s*(?:terapista|operatore)\s*\]", ch, maxsplit=1)[0]
            parts.append(pezzo.strip())
    if parts:
        return _strip_timestamps(" ".join(parts))
    kept: List[str] = []
    for ln in re.split(r"[\n.]+", raw):
        s = ln.strip()
        if len(s) < 18 or _RX_TERAPISTA_LINE.search(s):
            continue
        if re.search(
            r"(?i)\b(?:sento|mi\s+fa\s+male|dolore|fastidio|quando\s+(?:cammino|sto)|"
            r"mi\s+succede|ho\s+(?:un|una)|è\s+peggior|mi\s+sembra)\b",
            s,
        ):
            kept.append(s)
    if kept:
        return _strip_timestamps(". ".join(kept))
    return _strip_timestamps(raw)


def extract_markers_from_text(text: str, *, apply_min_count: bool = True) -> Set[str]:
    low = _strip_timestamps(text).lower()
    if len(low) < 12:
        return set()
    found: Set[str] = set()
    for key, pat, meta in _MARKER_SPECS:
        matches = list(re.finditer(pat, low, flags=re.I))
        if not matches:
            continue
        min_count = int(meta.get("min_count") or 1) if apply_min_count else 1
        if len(matches) < min_count:
            continue
        need = meta.get("need")
        if need:
            ok = False
            for m in matches:
                window = low[max(0, m.start() - 60) : m.end() + 60]
                if re.search(need, window, flags=re.I):
                    ok = True
                    break
            if not ok:
                continue
        found.add(key)
    return found


def extract_markers_from_grezzo(grezzo: str) -> Set[str]:
    return extract_markers_from_text(
        testo_voce_paziente_approssimata(grezzo) or grezzo,
        apply_min_count=True,
    )


def _descrizione_sintomi_testo(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    raw = sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or ""
    if isinstance(raw, list):
        return " ".join(str(x).strip() for x in raw if str(x).strip())
    return str(raw or "").strip()


def _soap_bundle_soa(soap: Dict[str, Any]) -> str:
    chunks: List[str] = [_descrizione_sintomi_testo(soap)]
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    for k in ("storia_clinica", "motivo_consulto", "fattori_aggravanti", "fattori_allevianti"):
        v = sub.get(k)
        if v:
            chunks.append(str(v))
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    for k, v in (obj or {}).items():
        if isinstance(v, (str, int, float)):
            chunks.append(str(v))
        elif isinstance(v, list):
            chunks.append(" ".join(str(x) for x in v[:40]))
        elif isinstance(v, dict):
            chunks.append(str(v)[:800])
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    for k in ("problemi_clinici", "ipotesi_diagnostiche", "osservazioni"):
        v = ass.get(k)
        if isinstance(v, list):
            for item in v[:30]:
                if isinstance(item, dict):
                    chunks.append(str(item.get("descrizione") or item.get("testo") or item))
                else:
                    chunks.append(str(item))
        elif v:
            chunks.append(str(v))
    vi = ass.get("valutazione_interpretativa") if isinstance(ass.get("valutazione_interpretativa"), dict) else {}
    if vi:
        chunks.append(str(vi.get("sintesi_interpretativa") or ""))
        for b in vi.get("sintesi_blocchi") or []:
            if isinstance(b, dict):
                chunks.append(str(b.get("testo") or ""))
    return " ".join(c for c in chunks if c)


def s_e_placeholder_o_vuota(soap: Dict[str, Any]) -> bool:
    s = _descrizione_sintomi_testo(soap)
    if not s or len(s.strip()) < 40:
        return True
    if _RX_PLACEHOLDER.search(s):
        return True
    try:
        from core.step1_soggettivo_split import is_step1_section_placeholder

        if is_step1_section_placeholder(s):
            return True
    except Exception:
        pass
    return False


def s_e_dump_asr(soap: Dict[str, Any]) -> bool:
    s = _descrizione_sintomi_testo(soap)
    if not s:
        return False
    if _RX_TAG_ATTORE.search(s) or _RX_DIALOG_OPENER.search(s):
        return True
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(s):
            return True
    except Exception:
        pass
    # Dump lungo con molte domande o ripetizioni tipiche ASR
    if len(s) > 900 and s.count("?") >= 3:
        return True
    if len(s) > 700 and s.count(",") >= 25 and s.count(".") <= 8:
        return True
    return False


def missing_markers(grezzo: str, soap: Dict[str, Any]) -> List[str]:
    expected = extract_markers_from_grezzo(grezzo)
    if not expected:
        return []
    present = extract_markers_from_text(_soap_bundle_soa(soap))
    return sorted(expected - present)


def _linea_clinica_sicura(line: str) -> bool:
    s = str(line or "").strip()
    if len(s) < 24 or len(s) > 280:
        return False
    if _RX_TAG_ATTORE.search(s) or _RX_DIALOG_OPENER.search(s):
        return False
    if s.count("?") >= 2:
        return False
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(s):
            return False
    except Exception:
        pass
    try:
        from core.motivo_consulto_estrazione import riga_senza_valore_clinico

        if riga_senza_valore_clinico(s):
            return False
    except Exception:
        pass
    # Deve avere almeno un segnale clinico
    if not re.search(
        r"(?i)\b(?:dolor|fastidio|sensazion|tiragg|rigid|limitat|scossa|"
        r"sintomatolog|tensione|blocco|lassit|ipersens|yoga|intestin|clavicol|"
        r"coccig|sciatic|piriform|diaframm|spalla|iliac)\w*\b",
        s,
    ):
        return False
    return True


_PRIORITA_MARKER = (
    "gamba",
    "scossa",
    "clavicola",
    "coccige",
    "iliaca",
    "spalla",
    "diaframma",
    "intestino",
    "yoga",
    "piede",
)


def _linee_sicure_per_marker(grezzo: str, markers: Sequence[str]) -> List[str]:
    """Estrattore filtrato + evidence gate. Mai diagnosi nominate inventate."""
    want = set(markers)
    by_key: Dict[str, str] = {}
    extracted: List[str] = []

    try:
        from core.motivo_consulto_estrazione import estrai_sintomi_principali_esaustivi_da_grezzo

        extracted = list(
            estrai_sintomi_principali_esaustivi_da_grezzo(grezzo, max_items=10) or []
        )
        for line in extracted:
            if not _linea_clinica_sicura(line):
                continue
            try:
                from core.soap_evidence_gate import (
                    line_contains_invented_diagnosis,
                    line_has_grezzo_anchor,
                )

                if line_contains_invented_diagnosis(line, grezzo):
                    continue
                if not line_has_grezzo_anchor(line, grezzo, patient_voice_only=True):
                    continue
            except Exception:
                pass
            mk = extract_markers_from_text(line, apply_min_count=False)
            for k in mk & want:
                by_key.setdefault(k, line)
    except Exception:
        pass

    try:
        from core.soap_evidence_gate import safe_coverage_line_for_marker

        for key in want:
            if key in by_key:
                continue
            line = safe_coverage_line_for_marker(key, grezzo, extracted_lines=extracted)
            if line and _linea_clinica_sicura(line):
                by_key[key] = line
    except Exception:
        pass

    ordered: List[str] = []
    seen = set()
    for k in _PRIORITA_MARKER:
        line = by_key.get(k)
        if not line or line in seen:
            continue
        ordered.append(line)
        seen.add(line)
    for k, line in by_key.items():
        if line not in seen:
            ordered.append(line)
            seen.add(line)
    return ordered[:8]


def _set_descrizione_sintomi(soap: Dict[str, Any], text: str) -> None:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    if not isinstance(sub, dict):
        sub = {}
        soap["subjective"] = sub
    t = str(text or "").strip()
    try:
        from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

        t = ripara_sintassi_prosa_clinica(t) or t
    except Exception:
        pass
    # Niente «Riferisce» automatico su template già clinici (evita «Riferisce … riferito»)
    t = re.sub(r"(?i)^\s*riferisce\s+", "", t).strip()
    if t:
        t = t[0].upper() + t[1:]
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(t) or _RX_TAG_ATTORE.search(t):
            return
    except Exception:
        if _RX_TAG_ATTORE.search(t):
            return
    sub["descrizione_sintomi"] = t
    soap["subjective"] = sub


def _append_linee_a_s(soap: Dict[str, Any], linee: Sequence[str]) -> int:
    cur = _descrizione_sintomi_testo(soap)
    # Non appendere mai a un dump ASR
    if s_e_dump_asr(soap):
        return 0
    safe = [x for x in linee if _linea_clinica_sicura(x)]
    if not safe:
        return 0
    cur_l = cur.lower()
    pezzi = [cur] if cur and not _RX_PLACEHOLDER.search(cur) and len(cur) >= 40 else []
    added = 0
    for line in safe:
        s = line.strip()
        key = re.sub(r"\s+", " ", s.lower())[:70]
        if key and key in cur_l:
            continue
        if any(key[:50] in re.sub(r"\s+", " ", p.lower()) for p in pezzi):
            continue
        if not s.endswith((".", "!", "?")):
            s += "."
        pezzi.append(s)
        added += 1
        cur_l += " " + key
    if added:
        _set_descrizione_sintomi(soap, " ".join(p.strip() for p in pezzi if p.strip()))
        soap["_s_da_grezzo_coverage"] = True
    return added


def apply_soap_coverage_gate(
    soap: Dict[str, Any],
    grezzo: str,
    *,
    pulito: Optional[str] = None,
    pulito_verificato: bool = False,
) -> Dict[str, Any]:
    """
    Verifica marker grezzo ⊆ S∪O∪A.

    - Se S è dump ASR → la sostituisce con linee cliniche sicure (non appende al dump).
    - Se mancano marker → aggiunge solo template clinici sicuri.
    - Non blocca il persist; marca ``_coverage_need_review`` se restano gap/dump.
    """
    if not isinstance(soap, dict):
        return soap or {}
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        if skip_s_postwriters(soap):
            soap["_coverage_gate"] = {
                "ok": True,
                "skipped": True,
                "reason": "pipeline_b",
            }
            return soap
    except Exception:
        pass
    g = str(grezzo or "").strip()
    if len(g) < 60:
        soap["_coverage_gate"] = {
            "ok": True,
            "skipped": True,
            "reason": "grezzo_troppo_corto",
        }
        return soap

    pulito_s = str(pulito or "").strip()
    pulito_sintomi_placeholder = False
    if pulito_s and _RX_PLACEHOLDER.search(pulito_s):
        m_sint = re.search(
            r"(?is)sintomi\s+riferiti\s*:\s*(.*?)(?=\n\s*[A-ZÀÈÉÌÒÙ][A-ZÀÈÉÌÒÙa-zàèéìòù ]{2,}:|\Z)",
            pulito_s,
        )
        blocco = (m_sint.group(1) if m_sint else "") or ""
        pulito_sintomi_placeholder = bool(_RX_PLACEHOLDER.search(blocco))

    expected = sorted(extract_markers_from_grezzo(g))
    missing_before = missing_markers(g, soap)
    s_empty = s_e_placeholder_o_vuota(soap)
    s_dump = s_e_dump_asr(soap)
    actions: List[str] = []
    added = 0

    # PRIORITÀ: ripulire dump ASR in S (regressione grave stile 324)
    if s_dump:
        linee = _linee_sicure_per_marker(g, expected or missing_before)
        if linee:
            text = " ".join(
                (x if x.endswith((".", "!", "?")) else x + ".") for x in linee[:7]
            )
            _set_descrizione_sintomi(soap, text)
            # Se _set ha rifiutato (improbabile su template), forza testo template
            if s_e_dump_asr(soap) or s_e_placeholder_o_vuota(soap):
                sub = soap.setdefault("subjective", {})
                if isinstance(sub, dict):
                    sub["descrizione_sintomi"] = text
            soap["_s_da_grezzo_coverage"] = True
            soap["_s_dump_asr_replaced"] = True
            actions.append("replace_dump_asr_s")
            added = len(linee[:7])
        else:
            actions.append("dump_asr_detected_no_safe_lines")

    missing_mid = missing_markers(g, soap)
    s_empty = s_e_placeholder_o_vuota(soap)
    s_dump = s_e_dump_asr(soap)

    must_fill = (not s_dump) and (
        bool(missing_mid)
        or s_empty
        or (pulito_sintomi_placeholder and not pulito_verificato and (s_empty or missing_mid))
    )
    if must_fill and not (pulito_verificato and not s_empty and not missing_mid):
        targets = list(missing_mid) if missing_mid else expected
        linee = _linee_sicure_per_marker(g, targets or expected)
        if s_empty and linee:
            text = " ".join(
                (x if x.endswith((".", "!", "?")) else x + ".") for x in linee[:7]
            )
            _set_descrizione_sintomi(soap, text)
            soap["_s_da_grezzo_coverage"] = True
            actions.append("replace_s_from_safe_templates")
            added = len(linee[:7])
        elif linee:
            n = _append_linee_a_s(soap, linee)
            added = n
            if n:
                actions.append(f"append_{n}_safe_linee")

    # Se abbiamo ricostruito S da template sicuri, non passare da apri_prosa
    # (aggiungerebbe «Riferisce … riferito»). Solo riparazione sintassi leggera.
    if actions and not s_e_dump_asr(soap):
        try:
            from core.soap_prosa_referto import ripara_sintassi_prosa_clinica

            sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
            if isinstance(sub, dict) and sub.get("descrizione_sintomi"):
                t = ripara_sintassi_prosa_clinica(str(sub["descrizione_sintomi"]))
                t = re.sub(r"(?i)^\s*riferisce\s+", "", t or "").strip()
                if t:
                    sub["descrizione_sintomi"] = t[0].upper() + t[1:]
                    soap["subjective"] = sub
        except Exception:
            pass
    elif not actions and not s_e_dump_asr(soap):
        try:
            from core.soap_evolutiva_reconciler import reconcile_descrizione_sintomi

            soap = reconcile_descrizione_sintomi(soap)
        except Exception:
            pass

    missing_after = missing_markers(g, soap)
    still_dump = s_e_dump_asr(soap)
    ok = (not missing_after) and (not still_dump) and (not s_e_placeholder_o_vuota(soap))
    report = {
        "ok": ok,
        "expected_markers": expected,
        "missing_before": missing_before,
        "missing_after": missing_after,
        "s_was_placeholder": s_empty,
        "s_was_dump_asr": s_dump,
        "pulito_sintomi_placeholder": pulito_sintomi_placeholder,
        "pulito_verificato": bool(pulito_verificato),
        "linee_aggiunte": added,
        "actions": actions,
    }
    soap["_coverage_gate"] = report
    if not ok or still_dump:
        soap["_coverage_need_review"] = True
        soap["_coverage_missing_markers"] = missing_after
    else:
        soap.pop("_coverage_need_review", None)
        soap.pop("_coverage_missing_markers", None)

    # Scrub diagnosi nominate non attestate (policy evidence gate)
    try:
        from core.soap_evidence_gate import scrub_invented_diagnoses_from_text

        sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
        ds = str(sub.get("descrizione_sintomi") or "").strip()
        if ds:
            cleaned, inv_rm = scrub_invented_diagnoses_from_text(ds, g)
            if inv_rm:
                sub["descrizione_sintomi"] = cleaned or ds
                soap["subjective"] = sub
                meta = soap.setdefault("_hallucination_scrub", {})
                if isinstance(meta, dict):
                    meta["coverage_invented_removed"] = inv_rm
    except Exception:
        pass

    return soap
