# -*- coding: utf-8 -*-
"""Gate grezzo→APR anti-inventiva (corpus-general).

Drop atomi ``storia_clinica`` non attestati dal grezzo ASR; non promuovere
domande di screening del clinico a fatti positivi; scarta chiusure false
«nessun altro…» se il grezzo ha eventi APR. Preferisci escludere in dubbio
(preferenza remota lean).

Orphan time-only APR bullets («Risalenti al periodo universitario…»,
«Cinque anni fa» senza evento): attach the time cue to a clear neighboring
clinical event, else drop — never keep a standalone clock without a fact.
"""

from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

# Chiusure boilerplate che cancellano APR reale («nessun altro…»).
_RX_FALSE_DENIAL_APR = re.compile(
    r"(?i)^(?:"
    r"(?:non\s+ha|non\s+riferisce|nega|senza)\s+"
    r"(?:altre?\s+)?(?:patolog\w*|traum\w*|intervent\w*|malatt\w*|"
    r"comorbidit\w*|eventi?\s+rilevant\w*)"
    r"(?:\s+(?:o|né|ne)\s+(?:patolog\w*|traum\w*|intervent\w*|malatt\w*))?"
    r"(?:\s+\w+){0,8}"
    r"(?:riferit\w*|significativ\w*|rilevant\w*|not[ei]|noto)?|"
    r"nessun[aoe]?\s+(?:altr[oaie]?\s+)?"
    r"(?:patolog\w*|traum\w*|intervent\w*|malatt\w*|comorbidit\w*|"
    r"dato\s+anamnestic\w*|evento\s+rilevant\w*)"
    r"(?:\s+\w+){0,6}"
    r"(?:riferit\w*|significativ\w*|rilevant\w*)?|"
    r"anamnesi\s+(?:patologica\s+)?(?:remota\s+)?"
    r"(?:negativ\w*|silente|muta)|"
    r"niente\s+(?:di\s+)?(?:rilevant\w*|significativ\w*|altro)\s+"
    r"(?:in\s+)?(?:anamnesi|APR|storia)"
    r")\.?\s*$"
)

# Span di screening clinico (il lemma APR deve CADERE DENTRO lo span).
_RX_CLINICIAN_APR_SCREEN = re.compile(
    r"(?i)(?:"
    r"(?:hai|ha|avete)\s+(?:mai\s+)?(?:avuto\s+)?"
    r"(?:altri\s+)?"
    r"(?:traum|incident|distorsion|frattur|intervent|operaz|"
    r"patolog|malatt|contusion)\w*"
    r"[^.\n]{0,90}?(?:\?|a\s+posto|niente|nessun|posto\b)|"
    r"non\s+c['\u2019]?[eè]\s+avut[oaie]?\s+"
    r"(?:altri\s+)?"
    r"(?:traum|incident|distorsion|frattur|intervent)\w*"
    r"[^.\n]{0,90}?(?:\?|a\s+posto|niente|nessun|posto\b)|"
    r"(?:traum\w*|distorsion\w*|cavigli\w*|incident\w*|frattur\w*|"
    r"ginocch\w*|spall\w*)\w*"
    r"[^.\n]{0,40}\ba\s+posto\b"
    r")"
)

# Negazione che scopa il lemma (finestra stretta; no «a posto» remoto).
_RX_NEG_NEAR_APR = re.compile(
    r"(?i)\b(?:"
    r"non\s+(?:ho|ha)\s+(?:mai\s+)?(?:avuto\s+)?|"
    r"non\s+c['\u2019]?[eè]\s+avut|"
    r"senza\s+(?:un\s+|alcun\s+)?|"
    r"nessun[aoe]?\s+(?:altro\s+)?|"
    r"no\s*,?\s*(?:niente|nessun)|"
    r"niente\s+(?:di\s+)?(?:altro|traum|incident|frattur)"
    r")"
)

# Fatti clinici APR tipici (per classificare atomi da gateare).
_RX_APR_FACTISH = re.compile(
    r"(?i)\b(?:"
    # traum* → trauma/traumi (cranial family plural)
    r"traum|frattur|contusion|distorsion|lesione|commozione|distacco|"
    r"intervent|protesi|artroscop|arthroscop|operat|chirurg|laparoscop|"
    r"asportazion|miom|fibrom(?!ialg)|"
    r"microfratt|gesso|immobilizz|"
    r"diagnosi|cartilagin|patolog|"
    r"incident|caduta|ernia|ematoma|hematoma|"
    r"coxartros|gonartros|artros|osteoarthr|"
    r"ipertens|diabet|ipercolesterol|tiroid|endometr|"
    r"protrus\w*|epifis\w*|nevrit|neurit|\bbite\b|brux"
    r")\w*\b"
)

# Bullet solo-temporale senza evento clinico (orfano da mashup/split).
_RX_APR_TIME_ONLY = re.compile(
    r"(?i)^(?:"
    r"risalent[ei]\s+(?:al|all['\u2019]|alla|all)\s+"
    r"(?:periodo\s+|et[aà]\s+)?"
    r"(?:universitar\w*|adolescen\w*|giovinezz\w*|infanzi\w*|scolast\w*)"
    r"(?:\s*\([^)]*\))?|"
    r"(?:durante|nel|in)\s+(?:il\s+|lo\s+|l['\u2019]|la\s+)?"
    r"periodo\s+(?:universitar\w*|adolescen\w*|giovinezz\w*|infanzi\w*)|"
    r"in\s+et[aà]\s+"
    r"(?:universitar\w*|minor\w*|giovan\w*|pediatr\w*|adult\w*)"
    r"(?:\s+adult\w*)?|"
    r"in\s+(?:adolescenza|passato|giovane\s+et[aà]|infanzia)|"
    r"fin\s+dall['\u2019]?\s*(?:adolescenza|infanzia)|"
    r"da\s+(?:bambin\w*|ragazz\w*|giovan\w*)|"
    r"(?:circa\s+)?(?:molti|alcuni|vari|parecchi|"
    r"uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|\d{1,3})\s+"
    r"(?:anni|mesi|settimane)\s+fa|"
    r"circa\s+(?:\w+\s+)?(?:anni|mesi|settimane)\s+fa"
    r")\.?$"
)

# Cue temporale già presente su un atomo clinico (non ri-attaccare).
_RX_APR_HAS_TIME_CUE = re.compile(
    r"(?i)\b(?:"
    r"anni\s+fa|mesi\s+fa|settimane\s+fa|"
    r"in\s+et[aà]\s+\w+|da\s+(?:bambin|ragazz|giovan)\w*|"
    r"adolescen\w*|periodo\s+(?:universitar|adolescen|infanzi)|"
    r"risalent[ei]\s+al|"
    r"in\s+passato|pregress\w*|nel\s+\d{4}|anno\s+\d{4}|"
    r"da\s+giovane|in\s+giovane\s+et[aà]|in\s+infanzia|da\s+bambin\w*"
    r")\b"
)

_RX_APR_HEADER_LINE = re.compile(
    r"(?i)^(?:anamnesi|storia|comorbid|APR)\b"
)

# Token distintivi per soft-attestazione (lemma → varianti grezzo).
_ATOM_LEMMA_VARIANTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("cartilagin", ("cartilagin", "femoro[- ]?rotul", "rotula")),
    ("microfratt", ("microfratt", "micro[- ]?fratt")),
    ("laparoscop", ("laparoscop",)),
    ("distorsion", ("distorsion", "sprain")),
    ("cavigli", ("cavigli", "ankle")),
    ("contusion", ("contusion", "bruise")),
    ("spalla", ("spalla", "shoulder")),
    ("incident", ("incident",)),
    ("frattur", ("frattur", "fractur")),
    ("intervent", ("intervent", "operat", "chirurg", "surgery")),
    ("protesi", ("protesi", "prosthes", "arthroplast")),
    ("artroscop", ("artroscop", "arthroscop", "meniscectom")),
    ("ginocch", ("ginocch", "knee", "rotula", "femoro")),
    ("braccio", ("braccio", "arm", "omero", "humerus")),
    ("utero", ("utero", "ovar", "cist", "peri[- ]?uter", "miom", "fibrom")),
    ("miom", ("miom", "fibrom", "asportazion")),
    ("versamento", ("versamento", "ematic")),
    ("diabet", ("diabet", "metformin", "jardiance")),
    ("ipertens", ("ipertens", "hypertens")),
)


def e_false_denial_apr(atom: str) -> bool:
    """True se bullet è chiusura «nessun altro…» / anamnesi negativa boilerplate."""
    t = re.sub(r"^[-•*]\s*", "", str(atom or "").strip()).strip(" .")
    if not t:
        return False
    return bool(_RX_FALSE_DENIAL_APR.match(t))


def e_orphan_time_only_apr(atom: str) -> bool:
    """True se bullet è solo cue temporale, senza fatto clinico APR."""
    t = re.sub(r"\s+", " ", str(atom or "").strip())
    t = re.sub(r"^[-•*]\s*", "", t).strip(" -•*;,.")
    if not t or len(t) < 4:
        return False
    if _RX_APR_FACTISH.search(t):
        return False
    return bool(_RX_APR_TIME_ONLY.match(t))


def _apr_has_time_cue(atom: str) -> bool:
    t = re.sub(r"^[-•*]\s*", "", str(atom or "").strip()).strip()
    return bool(t and _RX_APR_HAS_TIME_CUE.search(t))


def _normalize_time_phrase_for_attach(core: str) -> str:
    """Normalizza orfano temporale a coda attaccabile («nel periodo…»)."""
    t = re.sub(r"\s+", " ", str(core or "").strip()).strip(" -•*;,.")
    if not t:
        return ""
    # «Risalenti al periodo universitario» → «nel periodo universitario»
    t = re.sub(
        r"(?i)^risalent[ei]\s+al\s+(?:periodo\s+)?",
        "nel periodo ",
        t,
    )
    t = re.sub(
        r"(?i)^risalent[ei]\s+all['\u2019]\s*(?:et[aà]\s+)?",
        "nell'età ",
        t,
    )
    t = re.sub(r"(?i)^risalent[ei]\s+alla\s+", "alla ", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    if t:
        t = t[0].lower() + t[1:]
    return t


def _nearest_clinical_neighbor(
    lines: Sequence[str],
    idx: int,
    *,
    direction: int,
) -> Optional[int]:
    """Indice del bullet clinico adiacente (direction -1 prev / +1 next)."""
    j = idx + direction
    while 0 <= j < len(lines):
        st = str(lines[j] or "").strip()
        if not st:
            j += direction
            continue
        if _RX_APR_HEADER_LINE.match(st) and not re.match(r"^[-•*]\s*", st):
            return None
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if e_orphan_time_only_apr(core):
            return None
        if _RX_APR_FACTISH.search(core):
            return j
        # Non-clinical prose blocks attach clarity.
        return None
    return None


def _apr_time_attach_priority(core: str) -> int:
    """
    Prefer datable disease/surgery hosts over thin trauma twins when both
    undated neighbors compete for an orphan time cue (corpus-general).
    """
    t = re.sub(r"\s+", " ", str(core or "").strip()).lower()
    if not t:
        return 0
    score = 0
    if re.search(
        r"(?i)\b(?:"
        r"miom|fibrom(?!ialg)|asportazion|intervent|operat|protesi|"
        r"artroscop|meniscectom|\w*ectom|diagnos|nevrit|neurit|"
        r"diabet|ipertens|coxartros|tiroid"
        r")\w*\b",
        t,
    ):
        score += 2
    # Thin cranial / bare trauma without extra detail — weaker time host.
    if re.search(r"(?i)\btraum", t) and not re.search(
        r"(?i)\b(?:divers|numer|pi[uù]|infant|adult|moto|cadut|commozion|"
        r"faccial|incident)",
        t,
    ):
        score -= 1
    return score


def merge_orphan_time_apr_lines(lines: Sequence[str]) -> List[str]:
    """
    Attach orphan time-only APR bullets to a clear clinical neighbor, else drop.

    Clear = exactly one adjacent clinical bullet without an existing time cue,
    or two undated neighbors with a unique higher attach-priority host
    (disease/surgery over thin trauma). True ties / none → drop.
    Does not invent events; only relocates an attested time phrase.
    """
    src = [str(ln or "") for ln in (lines or [])]
    if not src:
        return []

    attach_to: dict[int, str] = {}
    drop_idx: set[int] = set()

    for i, ln in enumerate(src):
        st = ln.strip()
        if not st:
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if not e_orphan_time_only_apr(core):
            continue
        phrase = _normalize_time_phrase_for_attach(core)
        if not phrase:
            drop_idx.add(i)
            continue
        prev_i = _nearest_clinical_neighbor(src, i, direction=-1)
        next_i = _nearest_clinical_neighbor(src, i, direction=1)
        candidates: List[int] = []
        for ni in (prev_i, next_i):
            if ni is None:
                continue
            ncore = re.sub(r"^[-•*]\s*", "", src[ni].strip()).strip()
            if _apr_has_time_cue(ncore):
                continue
            candidates.append(ni)
        # Deduplicate if somehow same
        candidates = list(dict.fromkeys(candidates))
        chosen: Optional[int] = None
        if len(candidates) == 1:
            chosen = candidates[0]
        elif len(candidates) == 2:
            c0 = re.sub(r"^[-•*]\s*", "", src[candidates[0]].strip()).strip()
            c1 = re.sub(r"^[-•*]\s*", "", src[candidates[1]].strip()).strip()
            p0 = _apr_time_attach_priority(c0)
            p1 = _apr_time_attach_priority(c1)
            if p0 > p1:
                chosen = candidates[0]
            elif p1 > p0:
                chosen = candidates[1]
        if chosen is not None:
            attach_to.setdefault(chosen, phrase)
            drop_idx.add(i)
        else:
            # Ambiguous tie or no clear host → drop.
            drop_idx.add(i)

    out: List[str] = []
    for i, ln in enumerate(src):
        if i in drop_idx:
            continue
        st = ln.strip()
        if not st:
            out.append(ln)
            continue
        if i in attach_to:
            bullet = bool(re.match(r"^[-•*]\s+", st))
            core = re.sub(r"^[-•*]\s*", "", st).strip().rstrip(" .;")
            merged = f"{core} {attach_to[i]}".strip()
            out.append(f"- {merged}" if bullet else merged)
        else:
            out.append(ln)
    return out


def scrub_orphan_time_apr_text(storia: str) -> str:
    """Apply orphan time merge/drop on a storia_clinica string."""
    raw = str(storia or "").replace("\r\n", "\n")
    if not raw.strip():
        return raw
    lines = merge_orphan_time_apr_lines(raw.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _lemma_hits_in_text(text: str, variants: Sequence[str]) -> List[re.Match]:
    hits: List[re.Match] = []
    for v in variants:
        rx = re.compile(rf"(?i)\b(?:{v})\w*\b")
        hits.extend(rx.finditer(text))
    hits.sort(key=lambda m: m.start())
    return hits


def _window_is_clinician_screen_or_negated(grezzo: str, start: int, end: int) -> bool:
    """True se il match cade *dentro* uno screening clinico o ha diniego locale."""
    for m in _RX_CLINICIAN_APR_SCREEN.finditer(grezzo):
        # Lemma overlap con span di domanda/screening.
        if start < m.end() and end > m.start():
            return True
    lo = max(0, start - 35)
    hi = min(len(grezzo), end + 25)
    win = grezzo[lo:hi]
    if _RX_NEG_NEAR_APR.search(win):
        return True
    return False


def _atom_lemma_bundle(atom: str) -> List[Tuple[str, Tuple[str, ...]]]:
    """Lemmi distintivi dell'atomo (chiave, varianti) presenti nel testo atomo."""
    t = str(atom or "").lower()
    out: List[Tuple[str, Tuple[str, ...]]] = []
    for key, variants in _ATOM_LEMMA_VARIANTS:
        if any(re.search(rf"(?i)\b(?:{v})\w*\b", t) for v in variants):
            out.append((key, variants))
    return out


def grezzo_attesta_atomo_apr(atom: str, grezzo: str) -> bool:
    """
    True se il grezzo attesta positivamente l'atomo APR (voce paziente).

    Screening clinico («distorsioni caviglie a posto?») e dinieghi non contano.
    """
    core = re.sub(r"^[-•*]\s*", "", str(atom or "").strip()).strip()
    if not core:
        return False
    if e_false_denial_apr(core):
        return False
    g = str(grezzo or "")
    if len(g.strip()) < 40:
        return False

    bundles = _atom_lemma_bundle(core)
    if not bundles and not _RX_APR_FACTISH.search(core):
        # Non classificato come fatto APR → non droppare aggressivamente.
        return True
    if not bundles:
        # Fatto APR generico: cerca token clinici dell'atomo nel grezzo.
        tokens = [
            w
            for w in re.findall(r"[A-Za-zÀ-ÿ]{5,}", core.lower())
            if w
            not in {
                "diagnosi",
                "pregressa",
                "pregresso",
                "riferita",
                "riferito",
                "occasione",
                "giovane",
                "adulta",
                "adulto",
                "sinistra",
                "destra",
                "history",
            }
        ][:6]
        if not tokens:
            return False
        pos = 0
        for tok in tokens:
            m = re.search(rf"(?i)\b{re.escape(tok)}\w*\b", g)
            if not m:
                continue
            if _window_is_clinician_screen_or_negated(g, m.start(), m.end()):
                continue
            pos += 1
        return pos >= max(1, min(2, len(tokens)))

    # Richiede almeno un lemma evento/diagnosi attestato; anatomia sola non basta
    # (evita «spalla attuale» → trauma/contusione inventata).
    eventish = {
        "cartilagin",
        "microfratt",
        "laparoscop",
        "distorsion",
        "contusion",
        "incident",
        "frattur",
        "intervent",
        "protesi",
        "artroscop",
        "diabet",
        "ipertens",
        "versamento",
        "miom",
        "utero",
    }

    event_ok = False
    for key, variants in bundles:
        hits = _lemma_hits_in_text(g, variants)
        positive = [
            h
            for h in hits
            if not _window_is_clinician_screen_or_negated(g, h.start(), h.end())
        ]
        if not positive:
            continue
        if key in eventish:
            event_ok = True
        # Diagnosi cartilagine / microfrattura / laparoscopia / miomi bastano da sole.
        if key in {
            "cartilagin",
            "microfratt",
            "laparoscop",
            "diabet",
            "ipertens",
            "miom",
        }:
            return True

    tax = None
    try:
        from core.codici_coerenza_clinica import taxonomy_key_apr_testo

        tax = taxonomy_key_apr_testo(core)
    except Exception:
        tax = None

    if tax:
        _reg, ev, _lat = tax
        # Region×event: serve lemma evento attestato; anatomia da sola no.
        if ev in {"injury_trauma", "surgery", "disease"} and not event_ok:
            return False
        # Evento grezzo-positivo basta (sede da tassonomia o assente).
        if event_ok:
            return True
        return False

    return bool(event_ok)


def grezzo_ha_eventi_apr_positivi(grezzo: str) -> bool:
    """True se il grezzo contiene almeno un evento APR paziente-affermato."""
    g = str(grezzo or "")
    if len(g.strip()) < 40:
        return False
    probes = (
        ("microfratt", ("microfratt",)),
        ("laparoscop", ("laparoscop",)),
        ("cartilagin", ("cartilagin",)),
        ("frattur", ("frattur", "fractur")),
        ("intervent", ("intervent", "operat", "chirurg", "laparoscop")),
        ("protesi", ("protesi", "prosthes")),
        ("artroscop", ("artroscop", "arthroscop")),
        ("distorsion", ("distorsion",)),
        ("ematoma", ("ematoma", "hematoma")),
    )
    for _key, variants in probes:
        for h in _lemma_hits_in_text(g, variants):
            if not _window_is_clinician_screen_or_negated(g, h.start(), h.end()):
                return True
    return False


def filtra_atomi_apr_inventiva(
    storia: str,
    grezzo: str,
) -> str:
    """
    Sottrae da ``storia_clinica`` atomi non attestati + false denial.

    Idempotente; senza grezzo restituisce la storia invariata.
    """
    raw = str(storia or "").replace("\r\n", "\n")
    g = str(grezzo or "").strip()
    if not raw.strip() or len(g) < 40:
        return raw

    lines = raw.split("\n")
    kept: List[str] = []
    positive_kept = 0
    for ln in lines:
        st = str(ln or "").strip()
        if not st:
            kept.append("")
            continue
        if re.match(r"(?i)^(?:anamnesi|storia|comorbid|APR)\b", st) and not re.match(
            r"^[-•*]\s*", st
        ):
            kept.append(st)
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        bullet = bool(re.match(r"^[-•*]\s+", st))
        if e_false_denial_apr(core):
            # Boilerplate «nessun altro» — drop (cancella APR reale se tenuto).
            continue
        # Time-only orphans are handled by merge_orphan_time_apr_lines upstream;
        # if any remain here, drop (no clinical event).
        if e_orphan_time_only_apr(core):
            continue
        if _RX_APR_FACTISH.search(core) and not grezzo_attesta_atomo_apr(core, g):
            continue
        kept.append(f"- {core}" if bullet else core)
        if _RX_APR_FACTISH.search(core):
            positive_kept += 1

    # Se dopo il filtro resta solo denial, toglilo.
    final: List[str] = []
    for ln in kept:
        st = str(ln or "").strip()
        if not st:
            final.append("")
            continue
        core = re.sub(r"^[-•*]\s*", "", st).strip()
        if e_false_denial_apr(core) and (
            positive_kept > 0 or grezzo_ha_eventi_apr_positivi(g)
        ):
            continue
        final.append(ln)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(final)).strip()
    # Defense: attach-or-drop any residual time-only orphans.
    return scrub_orphan_time_apr_text(text)


def assicura_atomi_apr_da_grezzo(storia: str, grezzo: str) -> str:
    """
    Appende atomi APR grezzo-attestati mancanti (rete additiva post-gate).

    Usa l'estrattore remota; ri-applica il gate così non rientra inventiva.
    """
    g = str(grezzo or "").strip()
    base = str(storia or "").strip()
    if len(g) < 60:
        return storia
    try:
        from core.anamnesi_remota_estrazione import (
            estrai_eventi_anamnesi_remota_da_transcript,
        )
    except Exception:
        return storia

    existing_low = base.lower()
    to_add: List[str] = []
    for raw in estrai_eventi_anamnesi_remota_da_transcript(g) or []:
        core = re.sub(r"^[-•*]\s*", "", str(raw or "").strip()).strip()
        if not core:
            continue
        if not grezzo_attesta_atomo_apr(core, g):
            continue
        # Soft presence
        tokens = [t for t in re.findall(r"[A-Za-zÀ-ÿ]{5,}", core.lower()) if len(t) >= 5][
            :4
        ]
        if tokens and all(t in existing_low for t in tokens):
            continue
        # Taxonomy twin already present?
        try:
            from core.codici_coerenza_clinica import taxonomy_key_apr_testo

            k_new = taxonomy_key_apr_testo(core)
            if k_new:
                twin = False
                for ln in base.splitlines():
                    c2 = re.sub(r"^[-•*]\s*", "", ln.strip()).strip()
                    if c2 and taxonomy_key_apr_testo(c2) == k_new:
                        twin = True
                        break
                if twin:
                    continue
        except Exception:
            pass
        to_add.append(f"- {core}")
        existing_low += " " + core.lower()

    if not to_add:
        return storia if storia.endswith("\n") or not base else base
    merged = base
    if merged and not merged.endswith("\n"):
        merged += "\n"
    merged += "\n".join(to_add)
    return filtra_atomi_apr_inventiva(merged.strip(), g)
