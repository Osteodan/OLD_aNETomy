# -*- coding: utf-8 -*-
"""Compilatore O/DS da finding tipizzati.

DS solo da structural therapist findings (kind=FINDING, section_affinity=DS).
Note libere non tipizzate → non generano DS.
Drop tronchi ASR (es. «Granc.»). Test sopraspinoso → slot spalla, mai polso/mano.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from core.soap_strangler.anatomy import label_it, resolve_anatomy_ref
from core.soap_strangler.schema import FactKind, FactSet, Laterality, SectionAffinity

# Stub ASR monchi / clausole troncate (corpus-general, non paziente-specifiche).
# NB: abbreviazione tipo «Granc.» richiede MAIUSCOLA iniziale (no (?i) su quel ramo,
# altrimenti «ridotto.» / «limitato.» verrebbero scartati come tronchi).
_RX_TRUNC_ABBREV = re.compile(r"\b[A-ZÀÈÉÌÒÙ][a-zàèéìòù]{2,6}\.\s*$")
_RX_TRUNC_TAIL = re.compile(
    r"(?i)(?:"
    r"\s+(?:il|la|lo|di|da|che|per|con|una?)\s*$|"
    r"\.\.\.\s*$"
    r")"
)

# Marker clinici note del test sopraspinoso / cuffia (non anatomia polso).
_RX_SHOULDER_TEST = re.compile(
    r"(?i)\b(?:"
    r"sopraspinos\w*|sovraspinos\w*|infraspinat\w*|sottospinat\w*|"
    r"cuffia\s+(?:dei\s+)?rotatori|"
    r"pollice\s+in\s+basso|empty\s+can|jobe"
    r")\b"
)

# Leak S / dialogo anamnestico — mai in O compilato.
_RX_O_S_LEAK = re.compile(
    r"(?i)\b(?:"
    r"da\s+quanto\s+tempo|ci\s+combatto|mi\s+spiega|che\s+succede|"
    r"riferisce|con\s+dolori\s+alla\s+notte|partiamo\s+prima|"
    r"antinfiammator|fans\b|prossima\s+seduta|esercizi?\s+da\s+fare|"
    r"\[Paziente\]|\[Indirizzo\]|\b\d{1,2}:\d{2}\b"
    r")\b"
)
_RX_O_CLINICAL = re.compile(
    r"(?i)\b(?:"
    r"test|rom|palp|osserv|positivo|negativo|limitaz|tender|tart|"
    r"in\s+seduta|ridott|mobilit[aà]|movimento|manovra|deambul|zoppic|"
    r"andatura|flessione|estensione|abduzione|"
    # Reperti strutturali tipici (non dialogo): senza questi, linee ≥14 parole
    # venivano droppate come dump (es. tensione/cifosi/Jobe/impingement).
    r"tension\w*|iperton\w*|contrattur\w*|rigid\w*|cifos\w*|lordos\w*|"
    r"jobe|impingement|conflitto\s+subacromiale|coracoacrom\w*|"
    r"indolenz\w*|dolorabilit\w*|valgism\w*|rotazion\w*|dimensione\s+verticale|"
    r"polpacc\w*|scapol\w*|masseter\w*|trigger"
    r")\b"
)
# Placeholder lateralità / mash anatomico — strip in O.
_RX_LATO_JUNK = re.compile(r"(?i)\s*\(\s*lato\s*\?\s*\)")
_RX_ANAT_TOKEN = re.compile(
    r"(?i)\b(?:"
    r"cervical\w*|lomb\w*|dorsal\w*|toracic\w*|spalla|gomito|polso|mano|"
    r"anca|ginocch\w*|cavigli\w*|piede|alluce|mascell\w*|mandibol\w*|"
    r"omero|radio|ulna|femore|tibial\w*"
    r")\b"
)
_RX_ANAT_MASH = re.compile(
    r"(?i)\b(?:"
    r"(?:cervical\w*|lomb\w*|spalla|ginocch\w*|anca|gomito|polso|piede)"
    r"(?:\s*[/\|,;]\s*|\s+e\s+|\s+con\s+)"
    r"(?:cervical\w*|lomb\w*|spalla|ginocch\w*|anca|gomito|polso|piede)"
    r"(?:\s*[/\|,;]\s*|\s+e\s+|\s+con\s+)?"
    r"(?:cervical\w*|lomb\w*|spalla|ginocch\w*|anca|gomito|polso|piede)?"
    r")\b"
)


def scrub_o_line(text: str) -> str:
    """Rete produzione/compiler: strip (lato?), S-leak, mash anatomico."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return ""
    t = _RX_LATO_JUNK.sub("", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    # Trunc check PRIMA di strip punteggiatura (serve «Granc.» con punto finale)
    if _looks_truncated(t):
        return ""
    t = t.strip(" ,;.-")
    if not t or _is_o_dump_or_s_leak(t):
        return ""
    if _is_anatomic_mash(t):
        return ""
    return t


def scrub_o_slot_text(blob: str) -> str:
    """Pulisce un blocco O multi-riga (enrich produzione)."""
    kept: List[str] = []
    seen: set = set()
    for ln in str(blob or "").splitlines():
        raw = ln.strip()
        if not raw:
            continue
        core = raw.lstrip("-•* ").strip()
        cleaned = scrub_o_line(core)
        if not cleaned:
            continue
        key = cleaned.lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        kept.append(f"- {cleaned}")
    return "\n".join(kept)


def compile_objective(factset: FactSet) -> Dict[str, Any]:
    # Safety: accetta FINDING tipizzati + TEST/PALPATION/LIMITATION/IMAGING
    # (compile_draft li mappa a FINDING; qui rete se chiamati diretti).
    findings = [
        f
        for f in factset.facts
        if f.section_affinity in (SectionAffinity.O, SectionAffinity.DS)
        and f.kind
        in (
            FactKind.FINDING,
            FactKind.TEST,
            FactKind.PALPATION,
            FactKind.LIMITATION,
            FactKind.IMAGING,
        )
    ]

    segni: List[str] = []
    limitazioni: List[str] = []
    note: List[str] = []
    ds_items: List[Dict[str, Any]] = []
    seen_lines: set = set()

    for f in findings:
        slot = str((f.attributes or {}).get("o_slot") or "").strip().lower()
        if not slot:
            if f.kind == FactKind.LIMITATION:
                slot = "limitazioni"
            elif f.kind == FactKind.IMAGING:
                slot = "note"
            elif f.kind in (FactKind.TEST, FactKind.PALPATION):
                slot = "segni"
        structural = bool((f.attributes or {}).get("structural")) or (
            f.section_affinity == SectionAffinity.DS
        )
        anatomy = _effective_anatomy(f)
        line = _finding_line(f, anatomy_ref=anatomy)
        line = scrub_o_line(line) if line else ""
        if not line or _looks_truncated(line):
            continue
        if _is_o_dump_or_s_leak(line):
            continue
        key = line.lower()[:80]
        if key in seen_lines:
            continue
        seen_lines.add(key)

        if f.section_affinity == SectionAffinity.DS or structural:
            ds_items.append(_ds_from_finding(f, anatomy_ref=anatomy))
            if slot in ("segni", "segno", ""):
                segni.append(line)
            continue

        if slot in ("lim", "limitazioni", "limitazione", "rom"):
            limitazioni.append(line)
        elif slot in ("note", "nota"):
            # note non strutturali: restano note, NON → DS
            note.append(line)
        else:
            segni.append(line)

    return {
        "segni_clinici": "\n".join(f"- {x}" for x in segni) if segni else "",
        "limitazioni": "\n".join(f"- {x}" for x in limitazioni) if limitazioni else "",
        "note": "\n".join(f"- {x}" for x in note) if note else "",
        "disfunzioni_somatiche": ds_items,
        "_strangler_o": {
            "n_findings": len(findings),
            "n_ds": len(ds_items),
            "n_note_non_ds": len(note),
        },
    }


def _effective_anatomy(f) -> str:
    """Corregge mismap tipici (sopraspinoso sotto polso/mano → spalla)."""
    raw = str(f.anatomy_ref or "").strip()
    lab = f"{f.label or ''} {raw}"
    if _RX_SHOULDER_TEST.search(lab):
        return "spalla"
    if raw in ("polso", "mano") and _RX_SHOULDER_TEST.search(lab):
        return "spalla"
    resolved = resolve_anatomy_ref(raw) if raw else None
    return resolved or raw


def _looks_truncated(text: str) -> bool:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return True
    # Abbreviazioni cliniche ammesse a fine riga
    if re.search(r"(?i)\b(?:dx|sx|bilat|rom|vas|rm|rx|ecg|emg|mtp|atm)\.?\s*$", t):
        return False
    if _RX_TRUNC_ABBREV.search(t) or _RX_TRUNC_TAIL.search(t):
        return True
    # Trunc ASR tipo «… di Granc» (iniziale MAIUSCOLA, no (?i) sul token)
    if len(t) >= 24 and re.search(
        r"\b(?:di|una?|il|la|lo|del)\s+[A-ZÀÈÉÌÒÙ][a-zàèéìòù]{2,6}\.?$",
        t,
    ):
        return True
    # parola monca minuscola ≤3 char a fine frase lunga
    if len(t) >= 24 and re.search(r"[a-zàèéìòù]{4,}\s+[a-zàèéìòù]{1,3}\.?$", t):
        return True
    return False


def _is_anatomic_mash(text: str) -> bool:
    """True se ≥3 distretti distinti in una sola riga (mash anatomico)."""
    t = str(text or "")
    toks = {m.group(0).lower()[:6] for m in _RX_ANAT_TOKEN.finditer(t)}
    if len(toks) >= 3:
        return True
    if _RX_ANAT_MASH.search(t) and len(toks) >= 2 and len(t.split()) >= 10:
        # «cervicale / lombare / spalla: …» senza finding tipizzato chiaro
        if not _RX_O_CLINICAL.search(t):
            return True
    return False


def _is_o_dump_or_s_leak(text: str) -> bool:
    """Rifiuta paragrafi dialogo / leak S / dump ASR in O."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return True
    t = _RX_LATO_JUNK.sub("", t).strip()
    if _RX_O_S_LEAK.search(t):
        return True
    if _is_anatomic_mash(t):
        return True
    words = t.split()
    has_clinical = bool(_RX_O_CLINICAL.search(t))
    # Paragrafo lungo senza densità clinica tipizzata → dump.
    # Con marker clinico/strutturale (tensione, test, Jobe…) non droppare solo per lunghezza.
    if len(words) >= 22 and not has_clinical:
        return True
    if len(words) >= 14 and not has_clinical:
        return True
    # Mix anamnesi: molti «quindi/allora» + sintomi
    fillers = len(re.findall(r"(?i)\b(?:allora|quindi|ecco|ok)\b", t))
    if fillers >= 2 and re.search(r"(?i)\b(?:dolor|fastid|notte)\b", t):
        return True
    return False


def _finding_line(f, *, anatomy_ref: str = "") -> str:
    """Una riga = un distretto; niente linguaggio trattamento / sintomi paziente."""
    lab = (f.label or "").strip()
    lab = _RX_LATO_JUNK.sub("", lab).strip()
    if not lab:
        return ""
    if _is_o_dump_or_s_leak(lab):
        return ""
    # Drop leak S / trattamento
    if re.search(
        r"(?i)\b(?:riferisce|prossima\s+seduta|esercizi?\s+da\s+fare|trattament)\b",
        lab,
    ) and f.kind == FactKind.FINDING:
        # finding tipizzato con leak → tieni solo se ha marker esame
        if not re.search(r"(?i)\b(?:test|rom|palp|osserv|positivo|negativo|limitaz)\b", lab):
            return ""
    anat = label_it(anatomy_ref or f.anatomy_ref) if (anatomy_ref or f.anatomy_ref) else ""
    lat = _lat_short(f.laterality)
    # Evita doppia lateralità se già nel label
    if lat and re.search(r"(?i)\b(?:dx|sx|destr|sinistr|destra|sinistra)\b", lab):
        lat = ""
    if anat and anat.lower() not in lab.lower():
        prefix = anat
        if lat:
            prefix = f"{anat} {lat}"
        return f"{prefix}: {lab}"
    return lab


def _ds_from_finding(f, *, anatomy_ref: str = "") -> Dict[str, Any]:
    ref = anatomy_ref or f.anatomy_ref
    return {
        "nodo": str((f.attributes or {}).get("nodo") or ""),
        "regione": label_it(ref) if ref else "",
        "laterality": f.laterality.value if f.laterality else "unspecified",
        "descrizione": (f.label or "").strip(),
        "structural": True,
        "source_fact_id": f.fact_id,
    }


def _lat_short(lat: Laterality) -> str:
    if lat == Laterality.RIGHT:
        return "DX"
    if lat == Laterality.LEFT:
        return "SN"
    if lat == Laterality.BILATERAL:
        return "bilat."
    return ""
