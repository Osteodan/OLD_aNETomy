# -*- coding: utf-8 -*-
"""Campi canone del report Smart (vista + form modifica) da SOAP A/O/P."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Set

from application.smart.quadro_operativo import (
    _as_dict,
    _classify_free_advice,
    _collect_lines,
    _fingerprint,
    _first_text,
    _is_near_duplicate,
    _items,
    _norm_soap,
    extract_problemi_clinici_lines,
    extract_terapie_percorso_lines,
)

# Righe etichettate finite per errore in interventi_in_seduta (scheda.piano mashup).
_RX_LABELED_PLAN_LINE = re.compile(
    r"(?i)^\s*(?P<label>"
    r"In\s+seduta|Percorso|Casa|Consigli|Accertamenti|Follow[\s\-]?up"
    r")\s*:\s*(?P<body>.+?)\s*$"
)
_LABEL_TO_BUCKET = {
    "in seduta": "in_seduta",
    "percorso": "percorso",
    "casa": "casa",
    "consigli": "consigli",
    "accertamenti": "accertamenti",
    "follow-up": "followup",
    "follow up": "followup",
}

# Schema form Smart (S anamnesi + A/O/P; flag via liste dedicate)
SMART_FIELD_KEYS = (
    "s_motivo",
    "s_sintomi",
    "s_remota",
    "s_lateralita",
    "a_sintesi",
    "a_ipotesi",
    "o_limitazioni",
    "o_reperti",
    "p_in_seduta",
    "p_percorso",
    "p_casa",
    "p_consigli",
    "p_accertamenti",
    "p_followup",
    "yf_attivo",
    "yf_livello",
    "yf_motivi",
    "yf_nota",
)

SMART_FIELD_LABELS = {
    "s_motivo": "S · Motivo consulto",
    "s_sintomi": "S · Sintomi / racconto",
    "s_remota": "S · Anamnesi remota",
    "s_lateralita": "S · Lateralità",
    "a_sintesi": "A · Sintesi clinica",
    "a_ipotesi": "A · Ipotesi di lavoro",
    "o_limitazioni": "O · Limitazioni funzionali",
    "o_reperti": "O · Note d'esame",
    "p_in_seduta": "P · In seduta",
    "p_percorso": "P · Prescrizione / percorso",
    "p_casa": "P · Lavoro a casa",
    "p_consigli": "P · Consigli",
    "p_accertamenti": "P · Accertamenti",
    "p_followup": "P · Monitoraggio / follow-up",
    "yf_attivo": "Yellow flag · attivo",
    "yf_livello": "Yellow flag · livello",
    "yf_motivi": "Yellow flag · motivi",
    "yf_nota": "Yellow flag · nota",
}

RF_STATO_OPTS = ("in_attesa", "approvato", "rifiutato")
RF_GRAV_OPTS = ("bassa", "media", "alta")
RF_EDIT_SLOTS = 8


def _dedupe_keep_order(lines: List[str], *, limit: int = 20) -> List[str]:
    from application.smart.scrub_report_prose import scrub_smart_line

    out: List[str] = []
    seen: Set[str] = set()
    for raw in lines:
        cleaned = scrub_smart_line(raw)
        if not cleaned:
            continue
        if cleaned.startswith("{") and ("nome" in cleaned or "numero_sedute" in cleaned):
            continue
        fp = _fingerprint(cleaned)
        if _is_near_duplicate(fp, seen):
            continue
        seen.add(fp)
        out.append(cleaned)
        if len(out) >= limit:
            break
    return out


def extract_ipotesi_lines(ass: Mapping[str, Any], *, limit: int = 8) -> List[str]:
    """Ipotesi + problemi clinici non ridondanti (un solo elenco Smart)."""
    base = _items(
        ass.get("ipotesi_diagnostiche") or ass.get("ipotesi") or ass.get("diagnosi"),
        limit=limit,
    )
    problemi = extract_problemi_clinici_lines(ass, limit=limit)
    merged = list(base)
    seen = {_fingerprint(x) for x in base}
    for p in problemi:
        fp = _fingerprint(p)
        if _is_near_duplicate(fp, seen):
            continue
        seen.add(fp)
        merged.append(p)
    return _dedupe_keep_order(merged, limit=limit)


def extract_limitazioni_o(obj: Mapping[str, Any], *, limit: int = 8) -> List[str]:
    """Limitazioni funzionali (test / osservazione) — stesso campo della Clinica."""
    from application.smart.quadro_operativo import _is_o_placeholder_or_meta

    chunks: List[str] = []
    for line in _items(obj.get("limitazioni_funzionali"), limit=limit):
        if _is_o_placeholder_or_meta(line):
            continue
        chunks.append(line)
    return _dedupe_keep_order(chunks, limit=limit)


def extract_reperti_o(obj: Mapping[str, Any], *, limit: int = 10) -> List[str]:
    """Note d'esame: osservazioni_esame + segni + DS rilevate + ROM (non le limitazioni)."""
    from application.smart.quadro_operativo import (
        _is_o_placeholder_or_meta,
        extract_disfunzioni_reperti_lines,
    )

    chunks: List[str] = []
    for src in (
        _items(obj.get("osservazioni_esame"), limit=limit),
        _items(obj.get("segni_clinici"), limit=limit),
    ):
        for line in src:
            if _is_o_placeholder_or_meta(line):
                continue
            chunks.append(line)
    chunks.extend(extract_disfunzioni_reperti_lines(obj, limit=4))
    rom = _items(obj.get("range_of_motion") or obj.get("rom"), limit=3)
    for r in rom:
        if _is_o_placeholder_or_meta(r):
            continue
        chunks.append(r if r.lower().startswith("rom") else f"ROM: {r}")
    return _dedupe_keep_order(chunks, limit=limit)


def extract_plan_smart_fields(
    plan: Mapping[str, Any],
    *,
    trascrizione: str = "",
) -> Dict[str, List[str]]:
    """Popolamento P con spill terapie→casa e smistamento raccomandazioni."""
    # Enrich evidence-gated dal grezzo solo se P è magro — altrimenti un edit
    # operatore su monitoraggio_followup sembrerebbe «non salvato» al reload.
    plan_work: Mapping[str, Any] = plan
    tx = (trascrizione or "").strip()
    _fu_esistente = []
    if isinstance(plan, dict):
        for _src in (
            plan.get("monitoraggio_followup"),
            plan.get("monitoraggio"),
            plan.get("follow_up"),
        ):
            if isinstance(_src, list):
                _fu_esistente.extend(str(x).strip() for x in _src if str(x).strip())
            elif isinstance(_src, str) and _src.strip():
                _fu_esistente.append(_src.strip())
                break
            if _fu_esistente:
                break
    _fu_thin = not _fu_esistente or all(
        "da definire con il terapista" in x.lower() for x in _fu_esistente
    )
    if tx and len(tx) >= 80 and isinstance(plan, dict) and _fu_thin:
        try:
            from core.plan_da_grezzo import arricchisci_plan_da_grezzo

            plan_copy = dict(plan)
            arricchisci_plan_da_grezzo(plan_copy, grezzo=tx, merge=True)
            plan_work = plan_copy
        except Exception:
            plan_work = plan

    terapie, spill_casa = extract_terapie_percorso_lines(
        plan_work, limit=10, trascrizione=trascrizione
    )
    in_seduta = _dedupe_keep_order(
        _items(
            plan_work.get("interventi_in_seduta") or plan_work.get("trattamento"),
            limit=10,
        ),
        limit=8,
    )
    casa = _dedupe_keep_order(
        _items(plan_work.get("esercizi_autocura"), limit=10) + list(spill_casa),
        limit=10,
    )
    accertamenti = _dedupe_keep_order(
        _items(plan_work.get("esami_consigliati"), limit=8),
        limit=6,
    )
    consigli = _dedupe_keep_order(
        _items(
            plan_work.get("educazione") or plan_work.get("educazione_paziente"),
            limit=10,
        ),
        limit=8,
    )
    followup = _dedupe_keep_order(
        _items(
            plan_work.get("monitoraggio_followup")
            or plan_work.get("monitoraggio")
            or plan_work.get("follow_up")
            or plan_work.get("obiettivi"),
            limit=8,
        ),
        limit=5,
    )

    # raccomandazioni immediate → bucket giusto, senza ridondanza
    buckets = {
        "in_seduta": in_seduta,
        "casa": casa,
        "accertamenti": accertamenti,
        "consigli": consigli,
        "followup": followup,
        "percorso": terapie,
    }
    seen_all: Set[str] = set()
    for lst in buckets.values():
        for x in lst:
            seen_all.add(_fingerprint(x))

    for line in _collect_lines(plan_work.get("raccomandazioni_immediate"), limit=12):
        fp = _fingerprint(line)
        if _is_near_duplicate(fp, seen_all):
            continue
        key = _classify_free_advice(line)
        if key == "percorso" or key not in buckets:
            key = "consigli"
        lst = buckets[key]
        if len(lst) >= 8:
            continue
        lst.append(line)
        seen_all.add(fp)

    if not buckets["in_seduta"]:
        buckets["in_seduta"] = _dedupe_keep_order(
            _items(plan_work.get("piano_trattamento"), limit=6), limit=6
        )

    # Riestrae voci «Percorso:/Casa:/Follow-up: …» finite in in_seduta (mashup scheda).
    _redistribute_labeled_plan_lines(buckets)

    return {
        "p_in_seduta": buckets["in_seduta"],
        "p_percorso": buckets["percorso"],
        "p_casa": buckets["casa"],
        "p_consigli": buckets["consigli"],
        "p_accertamenti": buckets["accertamenti"],
        "p_followup": buckets["followup"],
    }


def _redistribute_labeled_plan_lines(buckets: Dict[str, List[str]]) -> None:
    """Sposta righe etichettate nello slot corretto; preferisce follow-up con timing."""
    for src_key in list(buckets.keys()):
        kept: List[str] = []
        for line in buckets.get(src_key) or []:
            m = _RX_LABELED_PLAN_LINE.match(str(line or ""))
            if not m:
                kept.append(line)
                continue
            lab = re.sub(r"\s+", " ", (m.group("label") or "").strip().lower())
            body = (m.group("body") or "").strip()
            dst = _LABEL_TO_BUCKET.get(lab)
            if not dst or dst == src_key or not body or dst not in buckets:
                kept.append(line)
                continue
            fp = _fingerprint(body)
            seen = {_fingerprint(x) for x in buckets[dst]}
            if not _is_near_duplicate(fp, seen):
                if dst == "followup":
                    has_timing = any(
                        _followup_has_concrete_timing(x) for x in buckets[dst]
                    )
                    if _followup_has_concrete_timing(body):
                        buckets[dst] = [body] + [
                            x
                            for x in buckets[dst]
                            if not _followup_is_generic_template(x)
                        ]
                    elif not (
                        _followup_is_generic_template(body) and has_timing
                    ):
                        buckets[dst].append(body)
                else:
                    buckets[dst].append(body)
            # Non tenere la riga etichettata nello slot sbagliato
        buckets[src_key] = kept


def _followup_has_concrete_timing(text: str) -> bool:
    return bool(
        re.search(
            r"(?i)\b(?:\d+\s*(?:settiman|giorn|mes)|mese\s+e\s+mezzo|"
            r"tra\s+(?:circa\s+)?(?:un|una|due|tre)\s+)",
            str(text or ""),
        )
    )


def _followup_is_generic_template(text: str) -> bool:
    low = str(text or "").lower()
    if _followup_has_concrete_timing(low):
        return False
    frags = (
        "evoluzione sintomi motivo",
        "tolleranza alle attività quotidiane",
        "tolleranza alle attivita quotidiane",
        "risposta a trattamento",
        "sintomi notturni",
    )
    return sum(1 for f in frags if f in low) >= 1


def format_piano_labeled_from_plan_fields(
    plan_f: Mapping[str, Any], *, max_len: int = 8000
) -> str:
    """Ricostruisce ``scheda.piano`` etichettato dai bucket Smart (export-aligned)."""
    try:
        from application.smart.note_operatore_export import heal_false_elision_periods
    except Exception:
        heal_false_elision_periods = lambda s: s  # type: ignore

    parts: List[str] = []
    for label, key in (
        ("In seduta", "p_in_seduta"),
        ("Percorso", "p_percorso"),
        ("Casa", "p_casa"),
        ("Consigli", "p_consigli"),
        ("Accertamenti", "p_accertamenti"),
        ("Follow-up", "p_followup"),
    ):
        lines = [
            heal_false_elision_periods(str(x).strip())
            for x in (plan_f.get(key) or [])
            if str(x).strip()
        ]
        lines = [x for x in lines if x]
        if not lines:
            continue
        # Terapista: fino a 12 righe/bucket — indicazioni complete, no mid-cut.
        short = "; ".join(lines[:12])
        parts.append(f"{label}: {short}")
    text = "\n".join(parts).strip()
    if max_len and len(text) > max_len:
        # Solo a confine di riga/bucket; mai ellissi mid-frase clinica.
        cut = text[:max_len].rsplit("\n", 1)[0].rstrip(" ;")
        return cut if cut else text
    return text


def extract_sintesi_from_assessment(
    ass: Mapping[str, Any],
    *,
    max_len: int = 4000,
    data_colloquio: Any = None,
    soap: Any = None,
) -> str:
    """
    Sintesi A Smart: da SOAP S / Contesto, **non** dump Lettura interpretativa.

    Se ``soap`` è passato usa ``compose_smart_sintesi_clinica``.
    """
    if soap is not None:
        from application.smart.compose_sintesi_da_soap import compose_smart_sintesi_clinica

        text = compose_smart_sintesi_clinica(soap, data_colloquio=data_colloquio)
        if max_len and len(text) > max_len:
            return text[: max_len - 1].rstrip() + "…"
        return text

    # Fallback legacy (solo assessment): evita Lettura se presente nei blocchi
    from application.smart.compose_sintesi_da_soap import (
        ripara_sintassi_sintesi_smart,
        strip_meta_lettura_clinica,
    )

    vi = _as_dict(ass.get("valutazione_interpretativa"))
    from_blocchi = ""
    blocchi = vi.get("sintesi_blocchi")
    if isinstance(blocchi, list) and blocchi:
        parts: List[str] = []
        for b in blocchi:
            if not isinstance(b, Mapping):
                continue
            tit = str(b.get("titolo") or "").strip().lower()
            txt = str(b.get("testo") or "").strip()
            if not txt or "lettura" in tit:
                continue
            if tit and "contesto" not in tit and tit not in {
                "inquadramento clinico",
                "quadro clinico",
                "",
            }:
                continue
            parts.append(txt)
        from_blocchi = "\n\n".join(parts)

    sintesi = _first_text(
        ass.get("sintesi_clinica"),
        from_blocchi,
        # VI completa solo se non c'è altro (poi strip meta)
        vi.get("sintesi_interpretativa") if not from_blocchi else "",
        max_len=max_len,
        data_colloquio=data_colloquio,
    )
    from application.smart.scrub_report_prose import scrub_smart_prose

    sintesi = scrub_smart_prose(sintesi, data_colloquio=data_colloquio)
    sintesi = strip_meta_lettura_clinica(sintesi)
    return ripara_sintassi_sintesi_smart(sintesi)


def _rf_norm_stato(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in RF_STATO_OPTS:
        return s
    if s in ("ok", "si", "sì", "yes", "confirmed", "confirmato"):
        return "approvato"
    if s in ("no", "reject", "scartato", "falso"):
        return "rifiutato"
    return "in_attesa"


def _rf_norm_grav(raw: Any) -> str:
    g = str(raw or "media").strip().lower()
    return g if g in RF_GRAV_OPTS else "media"


_RF_META_PREFIX = (
    r"(?is)^\s*(?:trovato\s+termine:\s*['\"][^'\"]+['\"]\s*[-–—]\s*categoria:\s*[^.]+[.\s]*)?"
    r"(?:pre-triage\s+semantico\s*\([^)]*\)\s*\|?\s*)?"
)
_RF_EVIDENCE_QUOTES = r"(?is)evidenza:\s*[«\"“]?([^»\"”]{8,280})[»\"”]?"


def soap_text_for_red_flag_context(soap: Any) -> str:
    """Contesto clinico strutturato (S) — non la trascrizione grezza ASR."""
    try:
        from core.red_flags_soap_text import soap_text_for_red_flag_context as _core_ctx

        return _core_ctx(soap)
    except Exception:
        pass
    data = _norm_soap(soap) if not isinstance(soap, dict) else soap
    if not isinstance(data, dict):
        return ""
    sub = _as_dict(data.get("subjective"))
    parts = [
        str(sub.get("motivo_consulto") or "").strip(),
        str(sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or "").strip(),
        str(sub.get("storia_clinica") or "").strip(),
        str(sub.get("evoluzione") or "").strip(),
    ]
    return "\n".join(p for p in parts if p)


def _snippet_around_keyword(testo: str, keyword: str, *, radius: int = 70) -> str:
    import re

    src = str(testo or "")
    kw = str(keyword or "").strip()
    if not src or not kw:
        return ""
    low = src.lower()
    candidates = [kw]
    # keyword lunghe: prova anche i primi 2–4 token (match più robusto su anamnesi)
    toks = [t for t in re.split(r"\s+", kw) if t]
    if len(toks) >= 2:
        for n in (4, 3, 2):
            if len(toks) >= n:
                candidates.append(" ".join(toks[:n]))
    if len(toks) >= 1 and toks[0].lower() not in {c.lower() for c in candidates}:
        candidates.append(toks[0])

    m = None
    for cand in candidates:
        kl = cand.lower().strip()
        if not kl:
            continue
        if " " in kl:
            matches = list(re.finditer(re.escape(kl), low))
        else:
            matches = list(re.finditer(rf"\b{re.escape(kl)}\b", low))
        if matches:
            m = matches[0]
            break
    if not m:
        return ""
    start = max(0, m.start() - radius)
    end = min(len(src), m.end() + radius)
    snip = re.sub(r"\s+", " ", src[start:end]).strip(" ,;:.\n\t")
    if start > 0:
        snip = "…" + snip
    if end < len(src):
        snip = snip + "…"
    return snip[:220]


def red_flag_reason_text(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> str:
    """Motivo clinico / citazione che spiega perché il RF è attivo."""
    import re

    if not isinstance(entry, Mapping):
        return ""

    for key in ("motivo_breve", "motivazione"):
        t = str(entry.get(key) or "").strip()
        if t and len(t) >= 8:
            return t[:280]

    for key in ("citazione_evidenza", "evidence"):
        t = str(entry.get(key) or "").strip()
        if t and len(t) >= 8:
            return f"«{t[:220]}»"

    ns = str(entry.get("note_semantiche") or "").strip()
    if ns:
        m = re.search(_RF_EVIDENCE_QUOTES, ns)
        if m:
            quote = m.group(1).strip()
            motivo = re.sub(_RF_META_PREFIX, "", ns[: m.start()]).strip(" |.;")
            if motivo and len(motivo) >= 8 and "evidenza:" not in motivo.lower():
                return f"{motivo[:180]} («{quote[:160]}»)"
            return f"«{quote[:220]}»"
        cleaned_ns = re.sub(_RF_META_PREFIX, "", ns).strip(" |.;")
        if cleaned_ns and len(cleaned_ns) >= 8:
            return cleaned_ns[:280]

    desc = str(entry.get("descrizione") or "").strip()
    if desc:
        m = re.search(_RF_EVIDENCE_QUOTES, desc)
        if m:
            quote = m.group(1).strip()
            motivo = re.sub(_RF_META_PREFIX, "", desc[: m.start()]).strip(" |.;")
            if motivo and len(motivo) >= 8 and "evidenza:" not in motivo.lower():
                return f"{motivo[:180]} («{quote[:160]}»)"
            return f"«{quote[:220]}»"
        cleaned = re.sub(_RF_META_PREFIX, "", desc).strip(" |.;")
        # Evita ripetere solo "Trovato termine…"
        if cleaned and len(cleaned) >= 12 and not cleaned.lower().startswith("trovato termine"):
            return cleaned[:280]

    kw = str(entry.get("keyword") or "").strip()
    snip = _snippet_around_keyword(contesto_testo, kw)
    if snip:
        return f"«{snip}»"
    return ""


def format_red_flag_line(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> str:
    """Riga leggibile: stato · categoria · keyword — perché (citazione/motivo)."""
    if not isinstance(entry, Mapping):
        t = str(entry or "").strip()
        return t
    stato = _rf_norm_stato(entry.get("stato_suggerimento"))
    cat = str(entry.get("categoria") or entry.get("tipo") or "").strip()
    kw = str(entry.get("keyword") or "").strip()
    if not kw:
        # descrizione grezza solo se non c'è keyword strutturata
        raw_desc = str(entry.get("descrizione") or "").strip()
        if raw_desc and "categoria:" not in raw_desc.lower():
            kw = raw_desc
    grav = _rf_norm_grav(entry.get("gravita"))
    bits = []
    if stato == "approvato":
        bits.append("✓")
    elif stato == "rifiutato":
        bits.append("✗")
    else:
        bits.append("?")
    if cat:
        bits.append(cat)
    if kw:
        bits.append(kw)
    if grav and grav != "media":
        bits.append(f"({grav})")
    head = " · ".join(bits) if len(bits) > 1 else (bits[0] if bits else "")
    reason = red_flag_reason_text(entry, contesto_testo=contesto_testo)
    if head and reason:
        # non duplicare se il motivo è già solo la keyword
        if reason.strip("«»").strip().lower() != kw.lower():
            return f"{head} — {reason}"
    return head


def _rf_provenienza_label(entry: Mapping[str, Any]) -> str:
    prov = str(entry.get("provenienza") or "").strip().lower()
    ns = str(entry.get("note_semantiche") or "").lower()
    desc = str(entry.get("descrizione") or "").lower()
    if (
        "semantic" in prov
        or "step1" in prov
        or "pre-triage semantico" in ns
        or "medical scribe" in ns
    ):
        return "Step 1 · triage semantico (LLM sul colloquio)"
    if entry.get("citazione_evidenza") or entry.get("evidence"):
        return "Step 1 · match keyword nel testo del colloquio"
    if "trovato termine" in desc:
        return "Step 1 · match keyword nel testo del colloquio"
    return "Step 1/2 · segnalazione automatica da analisi"


def format_red_flag_soap_detail(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> str:
    """
    Blocco esteso per SOAP completa: cosa è scattato, da dove nel colloquio, azione.
    (La scheda Smart resta sintetica; qui serve tracciabilità clinica.)
    """
    from application.smart.scrub_report_prose import scrub_smart_prose

    if not isinstance(entry, Mapping):
        t = str(entry or "").strip()
        return f"• {t}" if t else ""

    cat = str(entry.get("categoria") or entry.get("tipo") or "generico").strip()
    kw = str(entry.get("keyword") or "").strip()
    stato = _rf_norm_stato(entry.get("stato_suggerimento"))
    grav = _rf_norm_grav(entry.get("gravita"))
    head = f"• {cat.capitalize()}"
    if kw:
        head += f" · {kw}"
    lines = [
        head,
        f"  Stato: {stato.replace('_', ' ')} · Gravità: {grav}",
        f"  Rilevato da: {_rf_provenienza_label(entry)}",
    ]

    motivo = ""
    for key in ("motivo_breve", "motivazione"):
        motivo = str(entry.get(key) or "").strip()
        if motivo:
            break
    if not motivo:
        ns = str(entry.get("note_semantiche") or "").strip()
        if ns:
            import re

            cleaned = re.sub(_RF_META_PREFIX, "", ns)
            cleaned = re.sub(_RF_EVIDENCE_QUOTES, "", cleaned).strip(" |.;")
            if cleaned and "evidenza:" not in cleaned.lower():
                motivo = cleaned[:320]
    if not motivo:
        reason = red_flag_reason_text(entry, contesto_testo=contesto_testo)
        if reason and not reason.strip().startswith("«"):
            motivo = reason
    if not motivo and (cat or kw):
        label = kw or cat
        motivo = (
            f"Possibile segnale {cat or 'clinico'}: «{label}» emerso in anamnesi — "
            f"verificare sequele e pertinenza rispetto al quadro attuale."
        )
    if motivo:
        lines.append(f"  Motivo clinico: {scrub_smart_prose(motivo)[:320]}")

    quote = ""
    for key in ("citazione_evidenza", "evidence"):
        quote = str(entry.get(key) or "").strip()
        if quote:
            break
    if not quote:
        import re

        for blob in (
            str(entry.get("note_semantiche") or ""),
            str(entry.get("descrizione") or ""),
        ):
            m = re.search(_RF_EVIDENCE_QUOTES, blob)
            if m:
                quote = m.group(1).strip()
                break
    if not quote and kw:
        quote = _snippet_around_keyword(contesto_testo, kw, radius=110)
    if quote:
        try:
            from core.red_flags_soap_text import sanitize_passaggio_colloquio

            q = sanitize_passaggio_colloquio(quote)
        except Exception:
            q = scrub_smart_prose(quote).strip()
        if q:
            lines.append(f"  Passaggio nel colloquio: «{q[:320]}»")

    azione = str(entry.get("azione_raccomandata") or "").strip()
    if not azione:
        try:
            from core.red_flags_soap_text import _default_azione

            azione = _default_azione(cat)
        except Exception:
            if cat == "traumatico":
                azione = (
                    "Segna in Obiettivo eventuali sequele residue; evita manovre aggressive "
                    "e verifica instabilità o deficit neurologico se rilevanti."
                )
            elif cat == "viscerale":
                azione = (
                    "Se il dolore non sembra muscoloscheletrico, correlalo a farmaci/sintomi sistemici "
                    "e approfondisci o invia invece di trattare solo in locale."
                )
            elif cat == "infettivo":
                azione = (
                    "Verifica segni locali e sistemici (calore, tumefazione, febbre) e la tempistica; "
                    "rivaluta se il quadro è progressivo."
                )
            elif cat:
                azione = (
                    "Verifica la pertinenza clinica e documenta in Obiettivo/Assessment se confermato."
                )
    if azione:
        lines.append(f"  Azione raccomandata: {azione}")
    tipo = str(entry.get("tipo_segnale") or "").strip()
    if tipo:
        lines.append(f"  Tipo segnale: {tipo.replace('_', ' ')}")

    return "\n".join(lines)


def format_red_flags_for_soap(
    soap: Any,
    *,
    include_rifiutati: bool = False,
) -> str:
    """Testo multi-blocco RF per sezione SOAP completa (default: senza rifiutati)."""
    rows = extract_red_flags_list(soap, include_rifiutati=include_rifiutati)
    if not rows:
        return ""
    ctx = soap_text_for_red_flag_context(soap)
    blocks = [
        format_red_flag_soap_detail(e, contesto_testo=ctx) for e in rows if e
    ]
    return "\n\n".join(b for b in blocks if b)


def extract_red_flags_list(soap: Any, *, include_rifiutati: bool = True) -> List[Dict[str, Any]]:
    """Lista canone Clinica: top-level soap['red_flags'] (fallback A/S)."""
    data = _norm_soap(soap) if not isinstance(soap, dict) else soap
    if not isinstance(data, dict):
        data = {}
    raw = data.get("red_flags")
    if raw is None or raw == [] or raw == ():
        ass = _as_dict(data.get("assessment"))
        sub = _as_dict(data.get("subjective"))
        nested = ass.get("red_flags") or sub.get("red_flags")
        if nested:
            raw = nested
    out: List[Dict[str, Any]] = []
    if not isinstance(raw, (list, tuple)):
        if isinstance(raw, str) and raw.strip():
            raw = [raw]
        elif isinstance(raw, dict):
            raw = [raw]
        else:
            raw = []
    for item in raw:
        if isinstance(item, dict):
            stato = _rf_norm_stato(item.get("stato_suggerimento"))
            if not include_rifiutati and stato == "rifiutato":
                continue
            entry = {
                "categoria": str(item.get("categoria") or item.get("tipo") or "generico").strip()
                or "generico",
                "keyword": str(item.get("keyword") or "").strip()
                or str(item.get("descrizione") or "").strip(),
                "gravita": _rf_norm_grav(item.get("gravita")),
                "trovato": bool(item.get("trovato", True)),
                "stato_suggerimento": stato,
            }
            for k in (
                "descrizione",
                "azione_raccomandata",
                "note_semantiche",
                "motivo_breve",
                "motivazione",
                "citazione_evidenza",
                "evidence",
                "provenienza",
                "tipo_segnale",
            ):
                if item.get(k):
                    entry[k] = item[k]
            if entry["keyword"] or entry["categoria"] != "generico":
                out.append(entry)
        else:
            t = str(item or "").strip()
            if t:
                out.append(
                    {
                        "categoria": "generico",
                        "keyword": t,
                        "gravita": "media",
                        "trovato": True,
                        "stato_suggerimento": "in_attesa",
                    }
                )
    return out


def extract_yellow_flags(soap: Any) -> Dict[str, Any]:
    data = _norm_soap(soap) if not isinstance(soap, dict) else soap
    yf = {}
    if isinstance(data, dict):
        yf = data.get("yellow_flags_anamnestici") or {}
    if not isinstance(yf, dict):
        yf = {}
    motivi = yf.get("motivi") or []
    if isinstance(motivi, str):
        motivi = [motivi] if motivi.strip() else []
    elif not isinstance(motivi, (list, tuple)):
        motivi = []
    return {
        "attivo": bool(yf.get("attivo")),
        "livello": str(yf.get("livello") or ("moderato" if yf.get("attivo") else "nessuno")),
        "motivi": [str(m).strip() for m in motivi if str(m).strip()],
        "nota": str(yf.get("nota") or "").strip(),
    }


def extract_subjective_smart_fields(soap: Any) -> Dict[str, str]:
    """Campi S per form Modifica (motivo, sintomi, remota, lateralità)."""
    data = _norm_soap(soap)
    sub = _as_dict(data.get("subjective"))
    motivo = str(sub.get("motivo_consulto") or "").strip()
    sintomi = str(
        sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or ""
    ).strip()
    lateralita = ""
    # Estrai riga «Lateralità: …» se presente in sintomi
    rem_lines = []
    keep_sintomi = []
    for ln in sintomi.replace("\r\n", "\n").split("\n"):
        low = ln.strip().lower()
        if low.startswith("lateralit") or low.startswith("lato confermato"):
            lateralita = ln.split(":", 1)[-1].strip() if ":" in ln else ln.strip()
        else:
            keep_sintomi.append(ln)
    sintomi = "\n".join(keep_sintomi).strip()

    remota = ""
    storia_src = str(sub.get("storia_clinica") or "")
    if storia_src.strip():
        try:
            from core.soap_extract_quality import scrub_storia_clinica_apr

            tr = ""
            s1 = None
            if isinstance(data, dict):
                tr = str(data.get("_trascrizione_riferimento") or "").strip()
                if isinstance(data.get("_step1_parsed"), dict):
                    s1 = data.get("_step1_parsed")
            storia_src = scrub_storia_clinica_apr(
                storia_src, transcript=tr, step1_parsed=s1
            )
        except Exception:
            pass
    try:
        from core.storia_clinica_ui import split_storia_clinica_per_ui

        split = split_storia_clinica_per_ui(storia_src, subjective=sub)
        remota = str(split.get("anamnesi_remota") or "").strip()
        # Box unificato «Anamnesi patologica e comorbidità» → spesso in comorbidita
        if not remota:
            remota = str(split.get("comorbidita") or "").strip()
        if remota and split.get("anamnesi_remota") and split.get("comorbidita"):
            # Entrambi presenti: unisci senza perdere fatti
            com = str(split.get("comorbidita") or "").strip()
            if com and com not in remota:
                remota = f"{remota}\n{com}".strip()
    except Exception:
        remota = storia_src.strip()

    return {
        "s_motivo": motivo,
        "s_sintomi": sintomi,
        "s_remota": remota,
        "s_lateralita": lateralita,
    }


def build_smart_report_fields(
    soap: Any, *, data_colloquio: Any = None
) -> Dict[str, str]:
    """
    Unica fonte di popolazione per form Modifica e (via liste) report Smart.
    Include S (anamnesi), A/O/P e yellow flags (testo).
    Red flags: lista separata via extract_red_flags_list / edit slots.
    """
    data = _norm_soap(soap)
    try:
        from core.temporalita_prosa import resolve_data_colloquio, stamp_data_colloquio_on_soap

        dc = resolve_data_colloquio(
            data_riferimento=data_colloquio,
            soap=data if isinstance(data, dict) else None,
        )
        if dc is not None and isinstance(soap, dict):
            stamp_data_colloquio_on_soap(soap, dc)
    except Exception:
        dc = data_colloquio

    ass = _as_dict(data.get("assessment"))
    obj = _as_dict(data.get("objective"))
    plan = _as_dict(data.get("plan"))
    sub_f = extract_subjective_smart_fields(data)
    yf = extract_yellow_flags(data)

    sintesi = extract_sintesi_from_assessment(
        ass, max_len=4000, data_colloquio=dc, soap=data
    )

    _tx = ""
    if isinstance(data, dict):
        _tx = str(
            data.get("_trascrizione_riferimento")
            or data.get("_testo_colloquio_grezzo")
            or data.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    if not _tx and isinstance(soap, dict):
        _tx = str(
            soap.get("_trascrizione_riferimento")
            or soap.get("_testo_colloquio_grezzo")
            or soap.get("testo_colloquio_grezzo")
            or ""
        ).strip()
    plan_f = extract_plan_smart_fields(plan, trascrizione=_tx)
    return {
        **sub_f,
        "a_sintesi": sintesi,
        "a_ipotesi": "\n".join(extract_ipotesi_lines(ass, limit=8)),
        "o_limitazioni": "\n".join(extract_limitazioni_o(obj, limit=8)),
        "o_reperti": "\n".join(extract_reperti_o(obj, limit=10)),
        "p_in_seduta": "\n".join(plan_f["p_in_seduta"]),
        "p_percorso": "\n".join(plan_f["p_percorso"]),
        "p_casa": "\n".join(plan_f["p_casa"]),
        "p_consigli": "\n".join(plan_f["p_consigli"]),
        "p_accertamenti": "\n".join(plan_f["p_accertamenti"]),
        "p_followup": "\n".join(plan_f["p_followup"]),
        "yf_attivo": "1" if yf.get("attivo") else "0",
        "yf_livello": str(yf.get("livello") or "nessuno"),
        "yf_motivi": "\n".join(yf.get("motivi") or []),
        "yf_nota": str(yf.get("nota") or ""),
    }


def _empty_red_flag_edit_row() -> Dict[str, str]:
    return {
        "stato": "in_attesa",
        "categoria": "",
        "keyword": "",
        "gravita": "media",
        "motivo": "",
        "dettaglio": "",
    }


def red_flags_edit_slots(
    soap: Any,
    *,
    slots: int = RF_EDIT_SLOTS,
    blank: int = 0,
) -> List[Dict[str, str]]:
    """
    Righe form Modifica: solo RF esistenti (+ eventuali blank espliciti).

    Per default non aggiunge slot vuoti (uso rapido: niente muro di 3–8 righe vuote).
    Passare blank=1 per una riga «Aggiungi» già aperta.
    """
    existing = extract_red_flags_list(soap, include_rifiutati=True)
    ctx = soap_text_for_red_flag_context(soap)
    rows: List[Dict[str, str]] = []
    for e in existing[:slots]:
        detail = format_red_flag_soap_detail(e, contesto_testo=ctx)
        rows.append(
            {
                "stato": _rf_norm_stato(e.get("stato_suggerimento")),
                "categoria": str(e.get("categoria") or ""),
                "keyword": str(e.get("keyword") or ""),
                "gravita": _rf_norm_grav(e.get("gravita")),
                "motivo": red_flag_reason_text(e, contesto_testo=ctx),
                "dettaglio": detail,
            }
        )
    n_blank = max(0, int(blank or 0))
    while n_blank > 0 and len(rows) < slots:
        rows.append(_empty_red_flag_edit_row())
        n_blank -= 1
    return rows[:slots]


def lines_from_field(form: Mapping[str, Any], key: str) -> List[str]:
    raw = str(form.get(key) or "").replace("\r\n", "\n").replace("\r", "\n")
    out: List[str] = []
    for line in raw.split("\n"):
        t = line.strip(" \t-–—•*")
        if t and not (t.startswith("{") and "nome" in t):
            out.append(t)
    return out
