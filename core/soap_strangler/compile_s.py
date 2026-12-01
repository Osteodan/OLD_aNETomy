# -*- coding: utf-8 -*-
"""Compilatore S deterministico da FactSet (canone motivo + prosa per dominio).

Nessuna catena rewrite; L2 si rigenera da L1. Vietato dump ASR/dialogo.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.soap_strangler.anatomy import label_it
from core.soap_strangler.layout_text import (
    attach_laterality_once,
    collapse_double_laterality,
    is_inventory_stub,
    laterality_side_in_text,
    strip_inventory_stub,
)
from core.soap_strangler.schema import (
    FactDest,
    FactKind,
    FactSet,
    FactSource,
    Laterality,
    SectionAffinity,
)

_RX_ASR_DUMP = re.compile(
    r"(?i)(?:"
    r"\b\d{1,2}:\d{2}\b|"  # timestamp ASR
    r"\b(?:allora|quindi|ecco|va\s+bene|ok)\b.{0,40}\b(?:allora|quindi)\b|"
    r"SUBJECTIVE|OBIETTIVO|ASSESSMENT|\bPLAN\b|"
    r"\btart\b|\bsticky\b|"
    r"\[Paziente\]|\[Indirizzo\]"
    r")"
)

_RX_DIALOGUE_FILLER = re.compile(
    r"(?i)\b(?:allora|quindi|ecco|capito|va\s+beh|mmm|ok\s+ok)\b"
)


def compile_subjective(factset: FactSet) -> Dict[str, Any]:
    """
    Prosa S canone:
      Motivo attuale (lead).
      Poi frasi per dominio (non elenco Distretto: stub).
      Percorso cure / concomitanti / APR atomici.
    """
    symptoms = [
        f
        for f in factset.facts
        if f.kind == FactKind.SYMPTOM and f.section_affinity == SectionAffinity.S
    ]
    hpi = [f for f in factset.facts if f.kind == FactKind.HPI_SLOT]
    paths = [f for f in factset.facts if f.kind == FactKind.PATH_OF_CARE]
    apr = [
        f
        for f in factset.facts
        if (
            f.kind == FactKind.APR_EVENT
            or f.section_affinity == SectionAffinity.APR
            or f.kind in (FactKind.DRUG, FactKind.MEDICATION)
        )
        and not _exclude_from_storia(f)
    ]
    activities = [f for f in factset.facts if f.kind == FactKind.ACTIVITY]

    hpi_by_anat: Dict[str, List[str]] = {}
    hpi_global: List[str] = []
    for h in hpi:
        slot = str((h.attributes or {}).get("slot") or "")
        # FANS resta globale (già gestito sotto)
        if slot == "fans" or re.search(r"(?i)\bfans\b|antinfiammator", h.label or ""):
            continue
        if h.anatomy_ref:
            hpi_by_anat.setdefault(h.anatomy_ref, []).append(h.label)
        else:
            hpi_global.append(h.label)

    # Filtra stub inventario; lead = primo dominio anatomico (motivo dominante)
    symptoms = [s for s in symptoms if not is_inventory_stub(s.label or "")]
    anat_syms = [s for s in symptoms if s.anatomy_ref]
    conc_syms = [s for s in symptoms if not s.anatomy_ref]
    parts: List[str] = []
    if anat_syms or conc_syms:
        lead = anat_syms[0] if anat_syms else conc_syms[0]
        lead_hpi = hpi_by_anat.get(lead.anatomy_ref or "", [])
        motivo = _motivo_from_symptom(lead, lead_hpi)
        parts.append(f"Viene per {motivo}.")

        # HPI lead non già nel motivo (onset/notte/progressione) → frase cronologica
        lead_extra = _lead_hpi_narrative(lead, lead_hpi, motivo)
        if lead_extra:
            parts.append(lead_extra)

        # Concomitanti anatomici + sistemici in prosa fluida
        conc_bits: List[str] = []
        rest = (anat_syms[1:] if anat_syms else []) + (
            conc_syms if anat_syms else conc_syms[1:]
        )
        for sym in rest:
            bit = _concomitant_clause(
                sym, hpi_by_anat.get(sym.anatomy_ref or "", [])
            )
            if bit and bit.lower() not in motivo.lower():
                conc_bits.append(bit)
        if conc_bits:
            parts.append("Riferisce inoltre " + "; ".join(conc_bits) + ".")
    else:
        parts.append("Viene per valutazione dei sintomi riferiti.")

    def _append_sentence(s: str) -> None:
        t = _clean_prose(s)
        if not t or is_inventory_stub(t):
            return
        if not t.endswith((".", "!", "?")):
            t += "."
        if t[0].islower():
            t = t[0].upper() + t[1:]
        if t not in parts:
            parts.append(t)

    # HPI globali (senza anatomia) attestati
    for lab in hpi_global:
        _append_sentence(lab)

    # HPI FANS attestati (slot) — solo se presenti nei facts
    for h in hpi:
        slot = str((h.attributes or {}).get("slot") or "")
        if slot == "fans" or re.search(r"(?i)\bfans\b|antinfiammator", h.label or ""):
            _append_sentence(h.label)

    for act in activities:
        _append_sentence(act.label)

    for p in paths:
        s = _normalize_path_sentence(_clean_prose(p.label))
        if not s or is_inventory_stub(s):
            continue
        if s not in parts:
            parts.append(s)
    descrizione = " ".join(parts).strip()
    descrizione = re.sub(r"\s{2,}", " ", descrizione)
    descrizione = collapse_double_laterality(descrizione)
    descrizione = strip_inventory_stub(descrizione)
    # Fail-soft: se ancora spesso ASR, ricostruisci da anatomia+HPI senza label grezze
    if _looks_like_asr_dump(descrizione) or is_inventory_stub(descrizione):
        descrizione = _rebuild_from_domains(symptoms, hpi_by_anat, paths, activities)
        descrizione = collapse_double_laterality(descrizione)

    storia_lines: List[str] = []
    seen_apr_keys: set = set()
    for a in apr:
        line = _clean_prose(a.label)
        if not line or _looks_like_asr_dump(line):
            continue
        if _exclude_from_storia(a):
            continue
        if not line.endswith((".", "!", "?")):
            line += "."
        key = _apr_dedupe_key(line)
        if key in seen_apr_keys:
            continue
        seen_apr_keys.add(key)
        if line not in storia_lines:
            storia_lines.append(line)

    return {
        "descrizione_sintomi": descrizione,
        "storia_clinica": "\n".join(f"- {x}" for x in storia_lines) if storia_lines else "",
        "fattori_aggravanti": "",
        "fattori_allevianti": "",
        "_strangler_domains": [s.anatomy_ref for s in symptoms if s.anatomy_ref],
    }


def _exclude_from_storia(f) -> bool:
    """Farmaci ambigui / needs_review / dest ignore → solo verifica, non Storia certa."""
    if getattr(f, "dest", None) == FactDest.IGNORE:
        return True
    if getattr(f, "source", None) == FactSource.INCERTO:
        return True
    if getattr(f, "needs_review", False) and f.kind in (
        FactKind.DRUG,
        FactKind.MEDICATION,
    ):
        return True
    amb = str(getattr(f, "ambiguity_reason", "") or "")
    if "drug_name_asr_unclear" in amb:
        return True
    lab = str(getattr(f, "label", "") or "")
    if re.search(
        r"(?i)terapia\s+farmacologica:\s*(?:bulldog|mugiano|escort|cittadine|labcopsi)\b",
        lab,
    ):
        return True
    return False


def _apr_dedupe_key(line: str) -> str:
    """Chiave atomica APR: evita mash/duplicati (stesso evento ripetuto)."""
    t = re.sub(r"\s+", " ", str(line or "").lower()).strip(" .-")
    # Famiglie evento (corpus-general): un bullet per famiglia+sede
    if re.search(r"\btiroidectomia\b", t):
        return "apr:tiroidectomia"
    if re.search(r"\b(?:intervento|operat|chirurgic|menisc|lca).{0,60}\bginocch", t) or re.search(
        r"\bginocch.{0,40}(?:operat|intervento|menisc)", t
    ):
        side = "dx" if re.search(r"\bdestr", t) else ("sx" if re.search(r"\bsinistr", t) else "")
        return f"apr:intervento_ginocchio:{side}"
    if re.search(r"\b(?:digrign|brux|bite)\b", t):
        return "apr:brux_bite"
    if re.search(r"terapia\s+farmacologica:\s*(\w+)", t):
        m = re.search(r"terapia\s+farmacologica:\s*(\w+)", t)
        return f"apr:drug:{(m.group(1) if m else '')}"
    # primi token significativi
    toks = [w for w in re.findall(r"[a-zàèéìòù0-9]+", t) if len(w) > 2][:6]
    return " ".join(toks) if toks else t[:60]


def _rebuild_from_domains(symptoms, hpi_by_anat, paths, activities) -> str:
    parts: List[str] = []
    if symptoms:
        lead = symptoms[0]
        parts.append(f"Viene per {_motivo_from_symptom(lead)}.")
        for sym in symptoms:
            lab = label_it(sym.anatomy_ref) or "Sintomo"
            bit = lab.lower()
            side = laterality_side_in_text(sym.label or "")
            if side is None and sym.laterality != Laterality.UNSPECIFIED:
                bit = attach_laterality_once(bit, sym.laterality)
            elif side == "right":
                bit = f"{bit} a destra"
            elif side == "left":
                bit = f"{bit} a sinistra"
            extras = []
            for h in hpi_by_anat.get(sym.anatomy_ref or "", []):
                core = re.sub(r"(?i)^durata/onset:\s*", "", str(h or "")).strip()
                if core and not _looks_like_asr_dump(core) and not is_inventory_stub(core):
                    extras.append(core)
            sent = f"Riferisce sintomi a livello {bit}"
            if extras:
                sent += f" ({'; '.join(extras[:2])})"
            sent += "."
            parts.append(collapse_double_laterality(sent))
    else:
        parts.append("Viene per valutazione dei sintomi riferiti.")
    for act in activities:
        s = _clean_prose(act.label)
        if s and not _looks_like_asr_dump(s) and not is_inventory_stub(s):
            parts.append(s if s.endswith(".") else s + ".")
    for p in paths:
        s = _normalize_path_sentence(_clean_prose(p.label))
        if not s or _looks_like_asr_dump(s) or is_inventory_stub(s):
            continue
        parts.append(s)
    return collapse_double_laterality(" ".join(parts))


def _motivo_from_symptom(fact, hpi_bits: Optional[List[str]] = None) -> str:
    """Motivo attuale in prosa (canone S ricca), non stub inventario lean."""
    lab = label_it(fact.anatomy_ref) if fact.anatomy_ref else ""
    base = _clean_prose(fact.label or "")
    base = strip_inventory_stub(base)
    base = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", base).strip()
    hpi_bits = list(hpi_bits or [])

    # Stub «Riferisce sintomi a livello X» / inventario → motivo clinico breve
    stub_lvl = bool(
        re.search(r"(?i)^riferisce\s+sintomi\s+a\s+livello\b", base or "")
        or is_inventory_stub(base)
        or not base
    )
    if stub_lvl and lab:
        bit = lab.lower()
        if laterality_side_in_text(base or "") is None:
            bit = attach_laterality_once(bit, fact.laterality)
        else:
            side = laterality_side_in_text(base)
            if side == "right":
                bit = f"{bit} a destra"
            elif side == "left":
                bit = f"{bit} a sinistra"
        bit = collapse_double_laterality(bit)
        fase = str((fact.attributes or {}).get("fase") or "").lower()
        if fase in ("residua",) or re.search(r"(?i)residu", base or ""):
            head = f"fastidio residuo a livello {bit}"
        else:
            head = f"dolore/fastidio a livello {bit}"
        tempo = _first_tempo_hpi(hpi_bits)
        if tempo and tempo.lower() not in head.lower():
            head = f"{head} {tempo}"
        return head

    if base and not _looks_like_asr_dump(base) and not is_inventory_stub(base):
        short = base.split(".")[0].strip()
        # Allinea laterality fact se voce senza lato
        if lab and laterality_side_in_text(short) is None:
            short = attach_laterality_once(
                short, fact.laterality, anatomy_label=lab
            )
        tempo = _first_tempo_hpi(hpi_bits)
        if tempo and tempo.lower() not in short.lower():
            short = f"{short} {tempo}"
        if len(short) > 110:
            short = short[:107] + "…"
        return short[0].lower() + short[1:] if short else "valutazione clinica"
    if lab:
        bit = attach_laterality_once(lab.lower(), fact.laterality)
        return f"dolore/fastidio a livello {collapse_double_laterality(bit)}"
    return "valutazione clinica"


def _first_tempo_hpi(hpi_bits: List[str]) -> str:
    for h in hpi_bits or []:
        core = re.sub(r"(?i)^durata/onset:\s*", "", str(h or "")).strip()
        if re.search(
            r"(?i)\b(?:da\s+|durata|onset|mese|anno|estate|settiman|giorn)",
            core,
        ):
            return core.rstrip(".")
    return ""


def _lead_hpi_narrative(fact, hpi_bits: List[str], motivo: str) -> str:
    """Frase HPI lead (notte/mattina/progressione) non già nel motivo."""
    extras: List[str] = []
    motivo_l = (motivo or "").lower()
    for h in hpi_bits or []:
        core = re.sub(r"(?i)^durata/onset:\s*", "", str(h or "")).strip()
        if not core or _looks_like_asr_dump(core) or is_inventory_stub(core):
            continue
        if core.lower() in motivo_l:
            continue
        if re.search(r"(?i)\b(?:da\s+|durata|onset|mese|anno|estate)", core):
            continue  # già nel motivo via _first_tempo_hpi
        extras.append(core.rstrip("."))
    if not extras:
        return ""
    joined = "; ".join(extras[:3])
    if not joined[0].isupper():
        joined = joined[0].upper() + joined[1:]
    return joined if joined.endswith((".", "!", "?")) else joined + "."


def _concomitant_clause(fact, hpi_bits: List[str]) -> str:
    """Clausola concomitante lowercase-ready per «Riferisce inoltre …»."""
    sent = _clean_prose(_symptom_sentence(fact, hpi_bits))
    if not sent or is_inventory_stub(sent) or _looks_like_asr_dump(sent):
        return ""
    # Evita ripetere formula lead-like
    sent = re.sub(r"(?i)^riferisce\s+(?:inoltre\s+)?", "", sent).strip()
    sent = sent.rstrip(".")
    # «Al ginocchio persiste un fastidio…» → più naturale in coda
    sent = re.sub(
        r"(?i)^al\s+(?P<sede>\w+)\s+persiste\s+un\s+(?P<rest>.+)$",
        r"\g<rest> al \g<sede>",
        sent,
    )
    sent = re.sub(
        r"(?i)^sintomi\s+a\s+livello\s+",
        "sintomi a livello ",
        sent,
    )
    if not sent:
        return ""
    if sent[0].isupper() and len(sent) > 1:
        sent = sent[0].lower() + sent[1:]
    return sent


def _normalize_path_sentence(s: str) -> str:
    """Canone: «Ha già intrapreso un percorso di cure con …»."""
    t = str(s or "").strip()
    if not t:
        return ""
    m = re.search(
        r"(?i)percorso\s+di\s+cure\s+gi[aà]\s+intrapreso\s*:\s*(.+)$",
        t,
    )
    if m:
        body = m.group(1).strip().rstrip(".")
        t = f"Ha già intrapreso un percorso di cure con {body}"
    elif not re.search(r"(?i)ha\s+gi[aà]\s+intrapreso", t):
        if "percorso" not in t.lower():
            t = f"Ha già intrapreso un percorso di cure con {t.rstrip('.')}"
        else:
            t = f"Ha già intrapreso un percorso di cure: {t.rstrip('.')}"
    if not t.endswith((".", "!", "?")):
        t += "."
    return t


def _symptom_sentence(fact, hpi_bits: List[str]) -> str:
    body = _clean_prose(fact.label or "")
    body = strip_inventory_stub(body)
    if not body or _looks_like_asr_dump(body) or is_inventory_stub(body):
        lab = label_it(fact.anatomy_ref) or "Sintomo"
        body = f"Riferisce sintomi a livello {lab.lower()}."
        body = attach_laterality_once(body, fact.laterality, anatomy_label=lab)
    # Stub scheletrico «Fastidio/dolore + anatomia» senza HPI → arricchisci
    if re.match(
        r"(?i)^(?:fastidio/?\s*dolore|dolore/?\s*fastidio)\b.{0,40}$",
        body.strip().rstrip("."),
    ) and hpi_bits:
        lab = label_it(fact.anatomy_ref) or ""
        bit = lab.lower() if lab else "sede riferita"
        if laterality_side_in_text(body) is None:
            bit = attach_laterality_once(bit, fact.laterality)
        body = f"Riferisce sintomi a livello {bit}."
    if body and not body[0].isupper():
        body = body[0].upper() + body[1:]
    extras = []
    seen_extra: set = set()

    def _norm_hpi_key(x: str, *, cap: int = 0) -> str:
        t = re.sub(r"(?i)^durata/onset:\s*", "", x).lower()
        t = re.sub(r"\s+", " ", t).strip()
        t = re.sub(r"\bcirca\s+", "", t)
        t = re.sub(r"\bquasi\s+", "", t)
        t = re.sub(r"\bpeggioramento/dolore\s+notturno\b", "notturno", t)
        t = re.sub(r"\bdolore\s+notturno\b", "notturno", t)
        if cap > 0:
            return t[:cap]
        return t

    body_norm = _norm_hpi_key(body)  # intero body — non troncare
    for h in hpi_bits:
        h = str(h or "").strip()
        if not h:
            continue
        core = re.sub(r"(?i)^durata/onset:\s*", "", h).strip()
        if (
            core
            and core.lower() not in body.lower()
            and not _looks_like_asr_dump(core)
            and not is_inventory_stub(core)
            and not re.search(r"(?i)\bfans\b|antinfiammator", core)
        ):
            key = _norm_hpi_key(core, cap=80)
            if not key or key in seen_extra or key in body_norm:
                continue
            # Evita «da un mese» se body già ha «da quasi un mese» / «un mese»
            if re.search(r"(?i)\bmese\b", key) and re.search(r"(?i)\bmese\b", body_norm):
                continue
            if re.search(r"(?i)\banno\b", key) and re.search(r"(?i)\banno\b", body_norm):
                continue
            if re.search(r"(?i)notturn", key) and re.search(r"(?i)notturn|notte", body_norm):
                continue
            if re.search(r"(?i)mattin|risvegl", key) and re.search(
                r"(?i)mattin|risvegl", body_norm
            ):
                continue
            seen_extra.add(key)
            extras.append(core)
    # Ordine tipico: durata → notte/mattina → progressione
    def _hpi_rank(x: str) -> int:
        xl = x.lower()
        if re.search(r"(?i)\bda\s+|durata|onset|mese|anno|estate", xl):
            return 0
        if re.search(r"(?i)notturn|notte", xl):
            return 1
        if re.search(r"(?i)mattin|risvegl", xl):
            return 2
        if re.search(r"(?i)peggior|miglior|decorso|progress", xl):
            return 3
        return 4

    extras = sorted(extras, key=_hpi_rank)[:4]
    if extras:
        if not body.endswith((".", "!", "?")):
            body += "."
        body += " " + "; ".join(extras)
        if not body.endswith((".", "!", "?")):
            body += "."
    lab = label_it(fact.anatomy_ref) if fact.anatomy_ref else ""
    body = attach_laterality_once(body, fact.laterality, anatomy_label=lab)
    return collapse_double_laterality(body)


def _clean_prose(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    if not t:
        return ""
    # drop placeholder privacy ASR
    t = re.sub(r"\[(?:Paziente|Indirizzo)\]", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = strip_inventory_stub(t)
    t = collapse_double_laterality(t)
    if _looks_like_asr_dump(t):
        # tieni solo prima frase "clinica" se possibile
        for sent in re.split(r"(?<=[.!?])\s+", t):
            if len(sent) >= 20 and not _looks_like_asr_dump(sent):
                return collapse_double_laterality(sent.strip())
        m = re.search(r"^[^.!?]+[.!?]", t)
        if m and not _looks_like_asr_dump(m.group(0)):
            return collapse_double_laterality(m.group(0).strip())
        return ""
    return t


def _looks_like_asr_dump(text: str) -> bool:
    s = str(text or "")
    if not s:
        return False
    if _RX_ASR_DUMP.search(s) and len(s) > 120:
        return True
    fillers = len(_RX_DIALOGUE_FILLER.findall(s))
    if fillers >= 4 and len(s) > 200:
        return True
    if len(re.findall(r"\b\d{1,2}:\d{2}\b", s)) >= 2:
        return True
    return False


def format_additive_s_prose(items: List[str], *, lead_existing: str = "") -> str:
    """
    Formatta sintomi/QoL additivi (note clinico) in prosa fluida canone,
    non come dump di bullet «- …».

    Se ``lead_existing`` è vuoto e gli item formano un motivo chiaro → apre con
    «Viene per…». Altrimenti frasi «Riferisce inoltre…» / concatenazione fluida.
    Corpus-general: niente stringhe paziente-specifiche.
    """
    cleaned: List[str] = []
    seen: set = set()
    for raw in items or []:
        t = re.sub(r"\s+", " ", str(raw or "")).strip()
        t = t.lstrip("-•* ").strip()
        t = strip_inventory_stub(t)
        t = collapse_double_laterality(t)
        if not t or is_inventory_stub(t) or _looks_like_asr_dump(t):
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(t)
    if not cleaned:
        return ""

    existing = re.sub(r"\s+", " ", str(lead_existing or "")).strip()
    # S vuota → narrativa breve motivo + concomitanti
    if not existing:
        if len(cleaned) == 1:
            one = cleaned[0]
            if not one.lower().startswith("viene per"):
                short = one.split(".")[0]
                if len(short) > 100:
                    short = short[:97] + "…"
                motivo = short[0].lower() + short[1:] if short else "valutazione clinica"
                return f"Viene per {motivo}."
            return one if one.endswith((".", "!", "?")) else one + "."
        lead = cleaned[0]
        rest = cleaned[1:]
        short = lead.split(".")[0]
        if len(short) > 100:
            short = short[:97] + "…"
        motivo = short[0].lower() + short[1:] if short else "valutazione clinica"
        parts = [f"Viene per {motivo}."]
        soft = []
        for r in rest:
            bit = r.rstrip(".")
            if bit:
                soft.append(bit[0].lower() + bit[1:] if bit[0].isupper() else bit)
        if soft:
            parts.append("Riferisce inoltre " + "; ".join(soft) + ".")
        return collapse_double_laterality(" ".join(parts))

    # S già presente → append prosa fluida (no bullet)
    add_bits: List[str] = []
    for t in cleaned:
        if t.lower() in existing.lower():
            continue
        bit = t.rstrip(".")
        if not bit:
            continue
        if bit[0].isupper() and len(bit) > 1:
            bit = bit[0].lower() + bit[1:]
        add_bits.append(bit)
    if not add_bits:
        return ""
    if len(add_bits) == 1:
        sent = f"Riferisce inoltre {add_bits[0]}."
    else:
        sent = "Riferisce inoltre " + "; ".join(add_bits) + "."
    return collapse_double_laterality(sent)


def weave_additive_into_s(prod_s: str, note_items: List[str]) -> str:
    """Unisce S produzione + fatti nota in prosa (mai dump bullet nudo)."""
    cur = str(prod_s or "").strip()
    # Se produzione è solo elenco bullet stub → ricostruisci
    bullet_only = bool(cur) and all(
        ln.strip().startswith("-") or not ln.strip() for ln in cur.splitlines()
    )
    if bullet_only:
        bullets = [
            ln.lstrip("-•* ").strip()
            for ln in cur.splitlines()
            if ln.strip().startswith("-")
        ]
        cur = format_additive_s_prose(bullets) or cur
    add = format_additive_s_prose(note_items, lead_existing=cur)
    if not add:
        return cur
    if not cur:
        return add
    if add.lower() in cur.lower():
        return cur
    return (cur.rstrip() + " " + add).strip()
