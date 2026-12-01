# -*- coding: utf-8 -*-
"""Testo red flags per SOAP (vista/PDF): esteso, senza voci rifiutate di default."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping

RF_STATO_OPTS = ("in_attesa", "approvato", "rifiutato")
RF_GRAV_OPTS = ("bassa", "media", "alta")

_RF_META_PREFIX = (
    r"(?is)^\s*(?:trovato\s+termine:\s*['\"][^'\"]+['\"]\s*[-–—]\s*categoria:\s*[^.]+[.\s]*)?"
    r"(?:pre-triage\s+semantico\s*\([^)]*\)\s*\|?\s*)?"
)
_RF_EVIDENCE_QUOTES = r"(?is)evidenza:\s*[«\"“]?([^»\"”]{8,280})[»\"”]?"


def _as_dict(raw: Any) -> Dict[str, Any]:
    return raw if isinstance(raw, dict) else {}


def _scrub(text: str) -> str:
    t = str(text or "").strip()
    try:
        from application.smart.scrub_report_prose import scrub_smart_prose

        return scrub_smart_prose(t)
    except Exception:
        return t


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


def soap_text_for_red_flag_context(soap: Any) -> str:
    """Contesto clinico strutturato (S) — non la trascrizione grezza ASR."""
    data = soap if isinstance(soap, dict) else {}
    sub = _as_dict(data.get("subjective"))
    parts = [
        str(sub.get("motivo_consulto") or "").strip(),
        str(sub.get("descrizione_sintomi") or sub.get("sintomi_riferiti") or "").strip(),
        str(sub.get("storia_clinica") or "").strip(),
        str(sub.get("evoluzione") or "").strip(),
    ]
    return "\n".join(p for p in parts if p)


_RX_ASR_SNIPPET = re.compile(
    r"(?i)(?:"
    r"\[\s*(?:paziente|terapista|medico|operatore|clinico)\s*\]|"  # tag speaker
    r"[a-zàèéìòù]{1,4}\]\s|"  # colla tipo «te] quello»
    r"…\s*[a-z]{1,4}\]|"  # «…te]»
    r"\bmagari\b|"
    r"\bmi\s+[eè]\s+venut|"
    r"\bquello\.\s+mi\b|"
    r"\bperch[eé]\s+quelle\s+sono\b|"
    r"\bse\s+sono\s+cos[iì]\s+prolungat"
    r")"
)


def is_verbatim_asr_snippet(text: str) -> bool:
    """True se il testo è un frammento dialogico/ASR da non mostrare in SOAP/RF."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().strip("«»\"“”…")
    if not t or len(t) < 8:
        return True
    if _RX_ASR_SNIPPET.search(t):
        return True
    try:
        from application.smart.scrub_report_prose import is_dialogue_asr_junk

        if is_dialogue_asr_junk(t):
            return True
    except Exception:
        pass
    try:
        from core.soap_prosa_referto import is_dump_asr_in_referto

        if is_dump_asr_in_referto(t):
            return True
    except Exception:
        pass
    # Ellissi + prosa spezzata tipica del grezzo
    if t.startswith("…") or t.endswith("…"):
        if re.search(r"(?i)\b(?:mi|ma|perché|quello|quelle|così)\b", t):
            return True
    return False


def sanitize_passaggio_colloquio(quote: str) -> str:
    """
    Passaggio RF: solo parafrasi clinica breve; omette ASR/dialogo grezzo.
    Mantiene il flag; lo snip grezzo non va in UI/PDF.
    """
    q = re.sub(r"\s+", " ", str(quote or "")).strip().strip("«»\"“”")
    if not q:
        return ""
    try:
        from application.smart.scrub_report_prose import scrub_smart_prose

        q = scrub_smart_prose(q).strip()
    except Exception:
        pass
    if not q or is_verbatim_asr_snippet(q):
        return ""
    # Ancora troppo colloquiale / prima persona dialogica
    if re.search(
        r"(?i)\b(?:mi\s+[eè]|io\s+(?:sono|ho)|guarda|capito|adesso\s+no)\b", q
    ):
        return ""
    return q[:320]


def _snippet_around_keyword(testo: str, keyword: str, *, radius: int = 110) -> str:
    src = str(testo or "")
    kw = str(keyword or "").strip()
    if not src or not kw:
        return ""
    low = src.lower()
    candidates = [kw]
    toks = [t for t in re.split(r"\s+", kw) if t]
    if len(toks) >= 2:
        for n in (4, 3, 2):
            if len(toks) >= n:
                candidates.append(" ".join(toks[:n]))
    if toks and toks[0].lower() not in {c.lower() for c in candidates}:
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
    return sanitize_passaggio_colloquio(snip[:220])


def red_flag_reason_text(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> str:
    if not isinstance(entry, Mapping):
        return ""
    for key in ("motivo_breve", "motivazione"):
        t = str(entry.get(key) or "").strip()
        if t and len(t) >= 8:
            return t[:280]
    for key in ("citazione_evidenza", "evidence"):
        t = str(entry.get(key) or "").strip()
        if t and len(t) >= 8:
            clean = sanitize_passaggio_colloquio(t)
            if clean:
                return f"«{clean[:220]}»"
            continue
    ns = str(entry.get("note_semantiche") or "").strip()
    if ns:
        m = re.search(_RF_EVIDENCE_QUOTES, ns)
        if m:
            quote = sanitize_passaggio_colloquio(m.group(1).strip())
            motivo = re.sub(_RF_META_PREFIX, "", ns[: m.start()]).strip(" |.;")
            if motivo and len(motivo) >= 8 and "evidenza:" not in motivo.lower():
                if quote:
                    return f"{motivo[:180]} («{quote[:160]}»)"
                return motivo[:280]
            if quote:
                return f"«{quote[:220]}»"
        cleaned_ns = re.sub(_RF_META_PREFIX, "", ns).strip(" |.;")
        if cleaned_ns and len(cleaned_ns) >= 8 and not is_verbatim_asr_snippet(cleaned_ns):
            return cleaned_ns[:280]
    desc = str(entry.get("descrizione") or "").strip()
    if desc:
        m = re.search(_RF_EVIDENCE_QUOTES, desc)
        if m:
            quote = sanitize_passaggio_colloquio(m.group(1).strip())
            motivo = re.sub(_RF_META_PREFIX, "", desc[: m.start()]).strip(" |.;")
            if motivo and len(motivo) >= 8 and "evidenza:" not in motivo.lower():
                if quote:
                    return f"{motivo[:180]} («{quote[:160]}»)"
                return motivo[:280]
            if quote:
                return f"«{quote[:220]}»"
        cleaned = re.sub(_RF_META_PREFIX, "", desc).strip(" |.;")
        if (
            cleaned
            and len(cleaned) >= 12
            and not cleaned.lower().startswith("trovato termine")
            and not is_verbatim_asr_snippet(cleaned)
        ):
            return cleaned[:280]
    kw = str(entry.get("keyword") or "").strip()
    snip = _snippet_around_keyword(contesto_testo, kw)
    if snip:
        return f"«{snip}»"
    return ""


def _rf_provenienza_label(entry: Mapping[str, Any]) -> str:
    prov = str(entry.get("provenienza") or "").strip().lower()
    ns = str(entry.get("note_semantiche") or "").lower()
    desc = str(entry.get("descrizione") or "").lower()
    if (
        "semantic" in prov
        or "pre-triage" in ns
        or "medical scribe" in ns
        or "pre-triage semantico" in ns
    ):
        return "Step 1 · triage semantico (LLM sul colloquio)"
    if entry.get("citazione_evidenza") or entry.get("evidence"):
        return "Step 1 · match keyword nel testo del colloquio"
    if "trovato termine" in desc:
        return "Step 1 · match keyword nel testo del colloquio"
    return "Step 1/2 · segnalazione automatica da analisi"


def _default_azione(cat: str) -> str:
    cat = (cat or "").lower()
    if cat == "traumatico":
        return (
            "Annota in O sequele residue; escludi instabilità/deficit neurologico se rilevante."
        )
    if cat == "viscerale":
        return (
            "Correla con farmaci/sintomi sistemici; rivaluta se il quadro non spiega il dolore."
        )
    if cat == "infettivo":
        return "Verifica segni locali/sistemici e tempistica; rivaluta se progressivo."
    if cat == "vascolare":
        return "Ispeziona sede/polsi; no tecniche su lesione; invio se aperte/dubbie."
    if cat == "neurologico":
        return "Deficit/sfinteri/progressione · se + stop manovre e invio."
    if cat:
        return "Verifica pertinenza clinica e documenta in O/A se confermato."
    return ""


def red_flag_soap_card(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> Dict[str, str]:
    """Record strutturato per UI (expander / Smart): un punto = un'analisi."""
    if not isinstance(entry, Mapping):
        t = str(entry or "").strip()
        return {
            "title": t,
            "categoria": "generico",
            "keyword": t,
            "stato": "in_attesa",
            "gravita": "media",
            "fonte": "",
            "motivo": "",
            "passaggio": "",
            "azione": "",
        }

    cat = str(entry.get("categoria") or entry.get("tipo") or "generico").strip() or "generico"
    kw = str(entry.get("keyword") or "").strip()
    stato = _rf_norm_stato(entry.get("stato_suggerimento"))
    grav = _rf_norm_grav(entry.get("gravita"))
    title = cat.capitalize()
    if kw:
        title = f"{title} · {kw}"

    motivo = ""
    for key in ("motivo_breve", "motivazione"):
        motivo = str(entry.get(key) or "").strip()
        if motivo:
            break
    if not motivo:
        ns = str(entry.get("note_semantiche") or "").strip()
        if ns:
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

    quote = ""
    for key in ("citazione_evidenza", "evidence"):
        quote = str(entry.get(key) or "").strip()
        if quote:
            break
    if not quote:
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
    quote = sanitize_passaggio_colloquio(quote)

    azione = str(entry.get("azione_raccomandata") or "").strip()
    if not azione:
        azione = _default_azione(cat)

    return {
        "title": title,
        "categoria": cat,
        "keyword": kw,
        "stato": stato.replace("_", " "),
        "gravita": grav,
        "fonte": _rf_provenienza_label(entry),
        "motivo": _scrub(motivo)[:320] if motivo else "",
        "passaggio": quote,
        "azione": azione,
    }


def iter_red_flags_soap_cards(
    soap: Any,
    *,
    include_rifiutati: bool = False,
) -> List[Dict[str, str]]:
    rows = extract_red_flags_list(soap, include_rifiutati=include_rifiutati)
    if not rows:
        return []
    ctx = soap_text_for_red_flag_context(soap)
    return [red_flag_soap_card(e, contesto_testo=ctx) for e in rows if e]


def format_red_flag_soap_detail(
    entry: Mapping[str, Any],
    *,
    contesto_testo: str = "",
) -> str:
    """Blocco esteso testo (PDF / fallback): cosa · fonte · passaggio · azione."""
    card = red_flag_soap_card(entry, contesto_testo=contesto_testo)
    if not card.get("title"):
        return ""
    lines = [
        f"• {card['title']}",
        f"  Stato: {card['stato']} · Gravità: {card['gravita']}",
    ]
    if card.get("fonte"):
        lines.append(f"  Rilevato da: {card['fonte']}")
    if card.get("motivo"):
        lines.append(f"  Motivo clinico: {card['motivo']}")
    if card.get("passaggio"):
        q = card["passaggio"]
        if not (q.startswith("«") or q.startswith('"')):
            q = f"«{q}»"
        lines.append(f"  Passaggio nel colloquio: {q}")
    if card.get("azione"):
        lines.append(f"  Azione raccomandata: {card['azione']}")
    return "\n".join(lines)


def extract_red_flags_list(soap: Any, *, include_rifiutati: bool = False) -> List[Dict[str, Any]]:
    data = soap if isinstance(soap, dict) else {}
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


def format_red_flags_for_soap(
    soap: Any,
    *,
    include_rifiutati: bool = False,
) -> str:
    """Testo multi-blocco RF per SOAP (default: senza rifiutati)."""
    rows = extract_red_flags_list(soap, include_rifiutati=include_rifiutati)
    if not rows:
        return ""
    ctx = soap_text_for_red_flag_context(soap)
    blocks = [
        format_red_flag_soap_detail(e, contesto_testo=ctx) for e in rows if e
    ]
    return "\n\n".join(b for b in blocks if b)
