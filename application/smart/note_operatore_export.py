# -*- coding: utf-8 -*-
"""Note cliniche digitate dal terapista → export PDF / relazione.

``note_operatore`` (profilo Smart / colloquio) è testo **confermato dal terapista**,
non inventiva AI. Deve comparire in SOAP PDF e relazione clinica anche se Plan P
è vuoto o lo scrub anti-inventiva ha tenuto solo frammenti manovra.

Inoltre: se ``note_operatore`` è vuoto ma il ``testo_colloquio`` è una nota clinica
terapista (mezzi terapeutici, niente dialogo ASR), usarlo come sorgente verbatim
per lettera collegiale / relazione / PDF.

Mai esportare scaffolding S/O/A (ANAMNESI / OBIETTIVO / ASSESSMENT / placeholder /
continuità iter automatica): sotto «Note cliniche dell'operatore» restano solo
indicazioni terapeutiche (Plan P / linee terapia manuale·onde·laser·kinesi…).
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional

# Articoli elisi spezzati da ripara/glued: «dell. Escursione» / «dell.; Escursione»
_RX_FALSE_ELISION = re.compile(
    r"(?i)\b(dell|all|nell|dall|sull|coll|quest|un)\.\s*;?\s*([A-Za-zÀ-ÖØ-öø-ÿ]+)"
)
# «dell Anca» / «dell' Anca» senza apostrofo corretto
_RX_MISSING_APOS = re.compile(
    r"(?i)\b(dell|all|nell|dall|sull|coll)\s+([A-Za-zÀ-ÖØ-öø-ÿ]+)"
)

_RX_TREATMENT_MEANS = re.compile(
    r"(?i)\b(?:"
    r"onde\s+d['\u2019]?urto|laser|kinesi(?:terapia)?|\bKNT\b|tecar|"
    r"ultrasuon\w*|terapia\s+manuale|manipolaz\w*|mobilizzaz\w*|"
    r"esercizi\s+di|vedi\s+RM|\bedema\b|"
    r"terapia\s+mirata|terapia\s+fisica|trattamento\s+con|"
    r"percorso\s+terapeut"
    r")\b"
)
_RX_DIALOGUE_MARK = re.compile(
    r"(?im)^\s*(?:paziente|dottore|terapista|operatore|dr\.?|dra\.?)\s*[:\-]"
)

# Dump Step1 / SOAP organizzato — vietato sotto «Note cliniche dell'operatore»
_RX_SOAP_SCAFFOLD = re.compile(
    r"(?i)(?:"
    r"\bANAMNESI(?:\s*\([^)]*\))?\s*:|"
    r"\bOBIETTIVO(?:\s*\([^)]*\))?\s*:|"
    r"\bSUBJECTIVE\b|\bOBJECTIVE\b|"
    r"\bVALUTAZIONE\s+EVOLUTIVA\b|"
    r"\bASSESSMENT\s*:|"
    r"\bPalpazione\s+TART\s*:|"
    r"\bValutazione\s+funzionale\s*:|"
    r"\bSintomi\s+riferiti\s*:|"
    r"Nessun\s+dato\s+clinico\s+esplicito|"
    r"Condizione\s+motivo\s+(?:di\s+)?consultazione\s+originale|"
    r"aggiunta\s+automaticamente\s+per\s+continuit"
    r")"
)
_RX_PLACEHOLDER_LINE = re.compile(
    r"(?i)Nessun\s+dato\s+clinico\s+esplicito"
)
_RX_AUTO_CONTINUITY = re.compile(
    r"(?i)Condizione\s+motivo\s+(?:di\s+)?consultazione\s+originale|"
    r"aggiunta\s+automaticamente\s+per\s+continuit|"
    r"Unificato\s+automaticamente"
)
_RX_SECTION_HEADER_LINE = re.compile(
    r"(?i)^\s*(?:###\s*)?(?:"
    r"ANAMNESI(?:\s*\([^)]*\))?|"
    r"OBIETTIVO(?:\s*\([^)]*\))?|"
    r"SUBJECTIVE|OBJECTIVE|"
    r"VALUTAZIONE\s+EVOLUTIVA(?:\s+DELLO\s+STATO\s+CLINICO)?(?:\s*/\s*ASSESSMENT)?|"
    r"ASSESSMENT|PLAN|"
    r"Palpazione\s+TART|Valutazione\s+funzionale|Sintomi\s+riferiti|Anamnesi"
    r")\s*:?\s*$"
)
_RX_PLAN_HEADER = re.compile(r"(?im)^\s*(?:###\s*)?PLAN\s*:?\s*$")


def heal_false_elision_periods(text: str) -> str:
    """Ripara «dell. Escursione» / «dell Anca» tipici di scrub mid-elision."""
    t = str(text or "")
    if not t:
        return ""

    def _apos(m: re.Match[str]) -> str:
        art = m.group(1).lower()
        word = m.group(2)
        # Mantieni maiuscola solo se sembra nome proprio lungo; anatomia → minuscola
        fixed = word[:1].lower() + word[1:] if word else word
        return f"{art}'{fixed}"

    t = _RX_FALSE_ELISION.sub(_apos, t)
    t = _RX_MISSING_APOS.sub(_apos, t)
    return t


def looks_like_soap_scaffolding(text: str) -> bool:
    """True se il testo è dump Step1/SOAP (S/O/A), non nota terapeutica libera."""
    t = str(text or "").strip()
    if len(t) < 30:
        return False
    hits = _RX_SOAP_SCAFFOLD.findall(t)
    if len(hits) >= 2:
        return True
    if len(hits) >= 1 and (
        "Nessun dato clinico esplicito" in t
        or _RX_AUTO_CONTINUITY.search(t)
        or re.search(r"(?i)\bPLAN\s*:", t)
    ):
        return True
    try:
        from core.colloquio_trascrizione_clinica import sembra_trascrizione_clinica_organizzata

        if sembra_trascrizione_clinica_organizzata(t):
            return True
    except Exception:
        pass
    try:
        from core.soap_extract_quality import _e_dump_soap_organizzato

        if _e_dump_soap_organizzato(t):
            return True
    except Exception:
        pass
    return False


def _clean_therapeutic_lines(body: str) -> str:
    """Righe utili da un blocco PLAN: niente placeholder, header, continuità auto."""
    lines: list[str] = []
    for raw in str(body or "").replace("\r\n", "\n").split("\n"):
        s = re.sub(r"\s+", " ", raw).strip(" -\t•*")
        if not s:
            continue
        if _RX_SECTION_HEADER_LINE.match(s) or _RX_PLACEHOLDER_LINE.search(s):
            continue
        if _RX_AUTO_CONTINUITY.search(s):
            continue
        if re.match(r"(?i)^plan\s*:", s):
            s = re.sub(r"(?i)^plan\s*:\s*", "", s).strip()
            if not s or _RX_PLACEHOLDER_LINE.search(s):
                continue
        lines.append(s)
    if not lines:
        return ""
    # Preferisci linee con mezzi terapeutici; se nessuna, tieni solo prosa PLAN non-scaffolding
    therapeutic = [ln for ln in lines if _RX_TREATMENT_MEANS.search(ln)]
    chosen = therapeutic or lines
    out = " ".join(chosen).strip()
    out = re.sub(r"\s{2,}", " ", out)
    return heal_false_elision_periods(out)


def extract_therapeutic_export_text(text: str) -> str:
    """Solo indicazioni terapeutiche: strip S/O/A scaffolding, tieni Plan P / mezzi.

    - Nota libera terapista (Favato-class, senza header SOAP) → invariata (heal).
    - Dump ANAMNESI/OBIETTIVO/ASSESSMENT → solo corpo PLAN con terapie; altrimenti ''.
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    healed = heal_false_elision_periods(raw)
    if not looks_like_soap_scaffolding(healed):
        return healed

    plan_body = ""
    try:
        from core.colloquio_trascrizione_clinica import split_sezioni_trascrizione

        sec = split_sezioni_trascrizione(healed)
        plan_body = str(sec.get("PLAN") or "").strip()
    except Exception:
        plan_body = ""
    if not plan_body:
        # PLAN incollato mid-prosa senza split pulito
        m = re.search(r"(?is)\bPLAN\s*:\s*(.*)$", healed)
        if m:
            plan_body = m.group(1).strip()
            # taglia eventuale coda di sezioni successive rare
            plan_body = re.split(
                r"(?i)\b(?:ANAMNESI|OBIETTIVO|ASSESSMENT|VALUTAZIONE\s+EVOLUTIVA)\b",
                plan_body,
                maxsplit=1,
            )[0].strip()

    cleaned = _clean_therapeutic_lines(plan_body)
    if cleaned:
        return cleaned

    # Ultima rete: sole frasi con mezzi terapeutici, mai header S/O/A
    bits: list[str] = []
    for chunk in re.split(r"(?<=[.!?])\s+|\n+", healed):
        s = re.sub(r"\s+", " ", chunk).strip()
        if not s or len(s) < 12:
            continue
        if _RX_SECTION_HEADER_LINE.match(s) or _RX_PLACEHOLDER_LINE.search(s):
            continue
        if _RX_AUTO_CONTINUITY.search(s):
            continue
        if re.search(
            r"(?i)\b(?:ANAMNESI|OBIETTIVO|ASSESSMENT|Palpazione\s+TART|Sintomi\s+riferiti)\b",
            s,
        ):
            continue
        if _RX_TREATMENT_MEANS.search(s):
            bits.append(s.rstrip(" .;") + ("." if s[-1:] not in ".!?" else ""))
    return heal_false_elision_periods(" ".join(bits).strip())


def looks_like_therapist_clinical_note(text: str) -> bool:
    """True se il testo sembra nota clinica terapista, non dialogo ASR né dump SOAP."""
    t = str(text or "").strip()
    if len(t) < 40 or len(t) > 4500:
        return False
    if looks_like_soap_scaffolding(t):
        return False
    if _RX_DIALOGUE_MARK.search(t):
        return False
    # Dialoghi lunghi con molte domande → no
    if t.count("?") >= 4 and len(t) > 600:
        return False
    return bool(_RX_TREATMENT_MEANS.search(t))


def resolve_note_operatore_export(
    seduta: Optional[Mapping[str, Any]] = None,
    soap: Optional[Mapping[str, Any]] = None,
) -> str:
    """Testo note operatore da seduta Smart e/o SOAP allegata (+ nota-colloquio).

    Mai restituisce scaffolding S/O/A: solo terapie / nota clinica terapista pulita.
    """
    seduta = seduta if isinstance(seduta, Mapping) else {}
    soap = soap if isinstance(soap, Mapping) else {}
    if not soap and isinstance(seduta.get("analisi_soap"), Mapping):
        soap = seduta.get("analisi_soap") or {}
    for src in (
        seduta.get("note_operatore"),
        seduta.get("note_cliniche"),
        soap.get("note_operatore"),
        soap.get("_note_operatore"),
        soap.get("note_cliniche"),
    ):
        t = extract_therapeutic_export_text(str(src or "").strip())
        if t:
            return t
    # Fallback: testo colloquio già digitato come nota clinica (es. Favato)
    for src in (
        seduta.get("testo_colloquio"),
        seduta.get("testo_colloquio_grezzo"),
        soap.get("_trascrizione_riferimento"),
        soap.get("_testo_colloquio_grezzo"),
        soap.get("testo_colloquio_grezzo"),
    ):
        raw = str(src or "").strip()
        if looks_like_therapist_clinical_note(raw):
            return extract_therapeutic_export_text(raw)
        # Colloquio = dump SOAP con PLAN terapeutico: tieni solo P
        if looks_like_soap_scaffolding(raw):
            only_p = extract_therapeutic_export_text(raw)
            if only_p:
                return only_p
    return ""


def _norm_overlap(text: str) -> str:
    s = str(text or "").lower()
    s = re.sub(r"[^a-z0-9àèéìòù\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def note_operatore_already_covered(note: str, corpus: str, *, min_overlap: float = 0.85) -> bool:
    """True se il corpus (Plan/scheda) già contiene sostanzialmente la nota.

    Soglia alta: una scheda tronca/mangled non deve sopprimere la nota terapista
    completa (onde/laser/kinesi/edema/RM).
    """
    n = _norm_overlap(note)
    c = _norm_overlap(corpus)
    if not n or not c:
        return False
    if n in c:
        return True
    # Nota lunga: richiedi quasi tutti i token clinici già nel corpus.
    tn, tc = set(n.split()), set(c.split())
    if len(tn) < 6:
        return n[:80] in c
    inter = len(tn & tc)
    if inter / max(len(tn), 1) < min_overlap:
        return False
    # Mezzi terapeutici chiave nella nota devono restare nel corpus
    for key in ("onde", "laser", "kinesi", "edema", "rm"):
        if key in tn and key not in tc:
            return False
    return True


def format_note_operatore_block(note: str) -> str:
    """Prosa formale per relazione / PDF (etichetta + solo terapie / nota pulita)."""
    t = extract_therapeutic_export_text(str(note or "").strip())
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    if not t:
        return ""
    return f"Note cliniche dell'operatore: {t}"
