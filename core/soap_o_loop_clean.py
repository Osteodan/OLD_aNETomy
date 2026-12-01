# -*- coding: utf-8 -*-
"""
Objective (O) loop / S→O leak / dialog / sintesi-esame cleaner.

Wired as a safety net on classic ``o_p_da_grezzo`` (browser_grezzo + Pipeline B)
and Path-A polish; UI «Pulisci testo O» still calls the same APIs.

``osservazioni_esame`` = **Sintesi dell'esame obiettivo**: short Distretto:reperto
lines destined to seed DS (with brief motivation), sunto of segni / limitazioni /
fattori — **not** a second dump of segni clinici (no ROT/Lasègue boilerplate).

Safety:
- Detectors gate every mutation. Clean well-formed O → **identity** (same text out).
- Surgical: collapse district-paren loops / exam-cmd / Manovra d'esame wrappers;
  drop imaging/diagnosis piles; demash nested foreign districts; strip segni-overlap
  / therapist dialog / empty district stubs; dedupe (omit nonsense over inventing).
- Preserves attested laterality (destro/sinistra/dx/sx) — never strips side words.
- General patterns (any district) — no patient/colloquio IDs.
- Does **not** rewrite S/A/P section bodies.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Anatomy / district tokens usable as junk paren tags «(ginocchio) (ginocchio)…».
# Laterality (destra/sinistra/dx/sx) intentionally excluded — those are clinical.
_DISTRICT_TOKEN = (
    r"(?:ginocchi\w*|anca|coxofemoral\w*|spalla|scapola|cervical\w*|collo|nuca|"
    r"lombare|lomb\w*|dorsal\w*|toracic\w*|sacro|bacino|gomito|polso|mano|"
    r"cavigli\w*|piede|alluce|tallone|atm|mandibol\w*|mascell\w*|cranio|capo|testa|"
    r"rachide|gamba|gluteo|natic\w*|generale)"
)

# Run of ≥2 identical-or-any district paren tags → loop mash.
_RX_DISTRICT_PAREN_TAG = re.compile(
    rf"(?i)\(\s*{_DISTRICT_TOKEN}\s*\)"
)
_RX_DISTRICT_PAREN_LOOP = re.compile(
    rf"(?i)(?:\(\s*{_DISTRICT_TOKEN}\s*\)\s*){{2,}}"
)

# Therapist teaching / exam commands leaked into O prose (not findings).
# Prefix must NOT consume a district header colon («Ginocchio: stendi…»).
_RX_EXAM_CMD_MASH = re.compile(
    r"(?i)(?:^|(?<=[\s,;\-])|(?<=\w))"
    r"(?:e\s+)?"
    r"(?:stendi|distendi|spingi(?:\s+e\s+(?:distendi|stendi))?|allunga)\s+"
    r"(?:il\s+|la\s+|l['\u2019])?"
    rf"{_DISTRICT_TOKEN}"
    r"(?:\s+(?:destro|sinistro|destra|sinistra|dx|sx|bilateral\w*))?"
)

# extract_exam often labels instructions as «Manovra d'esame: stendi… (ginocchio)».
_RX_MANOVRA_ESAME = re.compile(
    r"(?i)(?:^|[\s,;:\-]+)"
    r"manovra\s+d['\u2019]?esame\s*"
    r"(?:"
    r":\s*(?:stendi|distendi|spingi|allunga)[^.\n]*|"
    r":\s*|"
    r"\.?"
    r")"
)

# Imaging / radiology-diagnosis dumps — not palpation / test / pattern findings.
_RX_IMAGING_DIAG_CLAUSE = re.compile(
    r"(?i)\b(?:"
    r"ernie?\s+discal\w*|"
    r"ernia\s+discale|"
    r"(?:protrus\w*|estrus\w*|bulging)\s+discal\w*|"
    r"compressione\s+(?:della\s+)?radice(?:\s+nervosa)?|"
    r"disidratazione\s+discale|"
    r"listesi|"
    r"stenosi\s+(?:del\s+)?canal\w*|"
    r"(?:rmn?|risonanza|rx|radiograf\w*|tac|tc|eco(?:graf\w*)?)\s+"
    r"(?:mostra|evidenzia|rileva|segnala)"
    r")\b"
)

# Clear subjective / HPI narrative markers — general, not case-specific keywords.
_RX_S_NARRATIVE_MARKERS = re.compile(
    r"(?i)\b(?:"
    r"riferisce|"
    r"(?:il|la)\s+paziente\s+(?:riferisce|descrive|lamenta|ha)|"
    r"motivo\s+di\s+consulto|"
    r"da\s+quanto\s+tempo|"
    r"ha\s+avuto\s+(?:difficolt|dolore|fastid|blocchi?)|"
    r"ha\s+(?:eseguito|fatto)\s+(?:degli\s+)?eserciz|"
    r"(?:dopo|durante|con)\s+(?:l['\u2019])?eserciz(?:io|i)\b|"
    r"nel\s+tentativo\s+di|"
    r"\[Paziente\]|"
    r"mi\s+(?:fa\s+male|spiega)|"
    r"ci\s+combatto|"
    r"prossima\s+seduta|"
    r"esercizi?\s+da\s+fare|"
    # HPI timing that belongs in S, not O findings (842: «al risveglio mattutino»)
    r"al\s+risveglio(?:\s+mattutin\w*)?|"
    r"(?:al|di)\s+mattino|"
    r"di\s+mattina|"
    r"rigidit[aà]\s+mattutina"
    r")\b"
)

# Fragment-level HPI timing to strip from O clauses that also carry exam signal.
_RX_S_HPI_FRAGMENT = re.compile(
    r"(?i)(?:^|[\s,;])(?:"
    r"al\s+risveglio(?:\s+mattutin\w*)?|"
    r"(?:al|di)\s+mattino|"
    r"di\s+mattina"
    r")(?=[\s,;.]|$)"
)

# Therapist spoken dialog / positioning meta leaked into O findings (188-class).
_RX_THERAPIST_DIALOG = re.compile(
    r"(?i)(?:^|[\s,;]|e\s+)"
    r"(?:"
    r"ce\s+l['\u2019]hai\b[^.\n?]{0,80}|"
    r"l['\u2019]hai\s+(?:sicuramente\s+)?pi[uù]\s+rigid\w*[^.\n?]{0,60}|"
    r"hai\s+(?:sicuramente\s+)?pi[uù]\s+rigid\w*[^.\n?]{0,60}"
    r")"
    r"(?:\s*,?\s*ok\s*\?)?"
)
_RX_TRAILING_OK_Q = re.compile(r"(?i)\s*,?\s*ok\s*\?\s*$")
_RX_POSITIONING_META = re.compile(
    r"(?i)\b(?:positioning|valutazione\s+sul\s+lettino(?:\s*/\s*positioning)?)\b"
)
# Empty / tautological district body («È la parte lombare», «la parte cervicale»).
_RX_EMPTY_DISTRICT_STUB = re.compile(
    r"(?i)^(?:[-*•]\s*)?(?P<header>[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?)\s*:\s*"
    r"(?:[eè]\s+)?(?:la\s+)?parte\s+"
    r"(?P<body_dist>[A-Za-zÀ-ÿ][\wÀ-ÿ]{2,30})"
    r"\s*\.?\s*$"
)

# Orphan ASR/quote glue: «Cingoli scapolari.'.» / «'Dolore al tallone»
# 842 uses period-quote-period (`.' .`), not only letter-quote.
_ORPHAN_QUOTES = "'\"«»`\u2018\u2019\u201c\u201d"
_RX_ORPHAN_QUOTE_LEAD = re.compile(
    r"(?i)(?:(?<=:)\s*|(?<=\s)|^)[" + _ORPHAN_QUOTES + r"]+(?=[A-Za-zÀ-ÿ])"
)
_RX_ORPHAN_QUOTE_TRAIL = re.compile(
    r"(?i)(?<=[A-Za-zÀ-ÿ0-9.,;:])[" + _ORPHAN_QUOTES + r"]+(?=[.,;:\s]|$)"
)

# Exam-density markers that protect a clause from S-leak drop.
_RX_O_EXAM_DENSITY = re.compile(
    r"(?i)\b(?:"
    r"in\s+seduta|all['\u2019]?esame|osservat\w*|rilevat\w*|palpaz\w*|"
    r"test\s+di|rom\b|tart\b|positivo|negativo|"
    r"las[eè]gue|rot\b|rigidit\w*|tension\w*|limitaz\w*\s+(?:in|della|del)|"
    r"mobilit[aà]\s+(?:ridott|limitat|ok)|"
    r"dolorabilit\w*|iperton\w*|contrattur\w*|"
    r"piede\s+piatto|lordosi|cifosi|"
    r"tesi\b|tesa\b|teso\b"
    r")\b"
)

# Nested « - Distretto: » mash inside a bullet / prose line.
_RX_NESTED_DISTRICT = re.compile(
    r"(?i)(?:^|(?<=[\s,;])|(?<=-))\s*-?\s*"
    r"(?P<header>"
    r"(?:ginocchi\w*|anca|coxofemoral\w*|spalla|scapola|cervical\w*|collo|nuca|"
    r"lombare|lomb\w*|dorsal\w*|toracic\w*|sacro|bacino|gomito|polso(?:\s+mano)?|"
    r"mano|cavigli\w*|piede|alluce|tallone|atm|mandibol\w*|mascell\w*|cranio|capo|testa|"
    r"rachide|gamba|gluteo|natic\w*|arto\s+superiore|arto\s+inferiore|generale)"
    r"(?:\s+(?:destro|sinistro|destra|sinistra|dx|sx|bilateral\w*|sinistra|destra))?)"
    r"\s*:\s*"
)

_RX_LINE_DISTRICT_HEAD = re.compile(
    r"(?i)^(?P<bullet>[-*•]\s*)?(?P<header>[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?)\s*:\s*(?P<body>.*)$"
)

_RX_BULLET = re.compile(r"^[-*•]\s*")

# High-freq short n-gram mash: same 2–4 word chunk repeated ≥3 times in a row.
_RX_WORD = re.compile(r"[A-Za-zÀ-ÿ0-9']+")

_RX_LATERALITY_TAIL = re.compile(
    r"(?i)\s+(?:destro|sinistro|destra|sinistra|dx|sx|bilateral\w*)\s*$"
)

# Prosa tipica di «Segni clinici» — non va nella Sintesi (seed DS).
# Include ASR-broken «All Anca, all. Esame obiettivo» / mashed Lasegue.
# Standalone «test di Lasègue negativo» (clean finding) is NOT overlap.
_RX_SEGNI_OVERLAP_CLAUSE = re.compile(
    r"(?i)\b(?:"
    r"all['\u2019.]?\s*esame\s+obiettivo\b|"
    r"all\s+[A-Za-zÀ-ÿ]{3,20}\s*,?\s*all\.?\s*esame\s+obiettivo\b|"
    r"(?:i\s+)?rot\b(?:\s+sono)?(?:\s+ok)?|"
    r"mobilit[aà]\s+in\s+las[eè]gue(?:\s+degli?\s+arti)?\s+"
    r"(?:non\s+elicit\w*|senza)\s+dolore(?:\s+nevralgico)?|"
    r"las[eè]gue(?:\s+degli?\s+arti)?\s+non\s+elicit\w*\s+dolore(?:\s+nevralgico)?|"
    # Mashed «test di Lasegue negativo … e ma presente rigidità»
    r"test\s+di\s+las[eè]gue\s+negativ\w*(?:\s+per\s+dolore[^.\n]{0,40})?(?=\s+e\s+ma\b)|"
    r"non\s+elicit\w*\s+dolore\s+nevralgico(?:\s*,?\s*ma\s+solo)?"
    r")\b"
)
# Orphan ASR fragment left after splitting «All Anca, all. Esame…»
_RX_ALL_DISTRICT_ORPHAN = re.compile(
    r"(?i)^(?:[-*•]\s*)?all\s+"
    + _DISTRICT_TOKEN
    + r"\s*,?\s*$"
)

# Segnali utili a compilare DS (palpazione / pattern / motivazione breve).
_RX_DS_SINTESI_SIGNAL = re.compile(
    r"(?i)\b(?:"
    r"tension\w*|tesi\b|tesa\b|teso\b|"
    r"rigidit\w*|contrattur\w*|iperton\w*|indolenz\w*|"
    r"densit\w*|dolorabilit\w*|doloros\w*|dolent\w*|"
    r"trigger|tart\b|sticky|fascial\w*|paravertebr\w*|"
    r"pattern|piatto|valgism\w*|asimmetr\w*|"
    r"limitaz\w*|limitat\w*|rom\b"
    r")\b"
)


def _normalize_ws_cosmetic(t: str) -> str:
    """Light space/punct tidy after surgical removals (does not rewrite prose)."""
    s = str(t or "")
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    s = re.sub(r"([,;])\s*[,;]+", r"\1 ", s)
    s = re.sub(r"(?i)\s+-\s+-\s+", " — ", s)
    s = re.sub(r"(?i)(?:\s+-\s*){2,}", " — ", s)
    s = re.sub(r"\s+\.", ".", s)
    s = re.sub(r"\s{2,}", " ", s)
    return s.strip(" ,;-\t")


def _district_stem(header: str) -> str:
    h = str(header or "").strip().lower()
    h = _RX_LATERALITY_TAIL.sub("", h).strip()
    h = re.sub(r"\s+", " ", h)
    # Collapse «polso mano» → polso family
    if h.startswith("polso"):
        return "polso"
    if h.startswith("ginocchi"):
        return "ginocchio"
    if h.startswith("lomb"):
        return "lombare"
    if h.startswith("dorsal") or h.startswith("toracic") or h in {"dorso", "schiena"}:
        return "dorsale"
    if h.startswith("cervical") or h in {"collo", "nuca"}:
        return "cervicale"
    if h.startswith("natic") or h.startswith("glute"):
        return "gluteo"
    # ATM / trigemino / mandibola share one family (842 mash under ATM header)
    if (
        "trigemin" in h
        or re.search(r"(?i)\batm\b", h)
        or h.startswith("mandibol")
        or h.startswith("mascell")
    ):
        return "atm"
    if h.startswith("arto superiore") or h in {"braccio", "braccia"}:
        return "arto superiore"
    if h.startswith("arto inferiore") or h in {"gamba", "gambe"}:
        return "arto inferiore"
    if h.startswith("spalla") or h.startswith("scapola") or "scapolari" in h:
        return "spalla"
    return h


def detect_district_paren_loop(text: str) -> bool:
    """True if ≥2 consecutive district-paren tags (any district)."""
    return bool(_RX_DISTRICT_PAREN_LOOP.search(str(text or "")))


def detect_exam_cmd_mash(text: str) -> bool:
    """True if therapist stendi/spingi/distendi/allunga + district leaked into O prose."""
    return bool(_RX_EXAM_CMD_MASH.search(str(text or "")))


def detect_manovra_esame_mash(text: str) -> bool:
    """True if «Manovra d'esame» instruction wrapper leaked into O prose."""
    return bool(_RX_MANOVRA_ESAME.search(str(text or "")))


def detect_imaging_diag_dump(text: str) -> bool:
    """True if imaging/diagnosis dump tokens appear (not palpation/test findings)."""
    return bool(_RX_IMAGING_DIAG_CLAUSE.search(str(text or "")))


# Foreign anatomy prepositional tail under a headed line
# (841/842-class: «ATM / trigemino: … al ginocchio destro»,
# «braccia e delle spalle al ginocchio destro»).
_RX_FOREIGN_ANATOMY_TAIL = re.compile(
    # Prepositional attach only (al/alla/a livello…). Avoid bare «delle spalle»
    # under Dorsale — that is co-mentioned girdle, not a foreign district nest.
    r"(?i)(?:^|[\s,;])(?:a\s+livello\s+(?:del(?:la|lo)?|di)|"
    r"al|alla|ai|alle|del(?:la|lo)?|sul(?:la)?)\s+"
    r"(?P<anat>"
    r"ginocchi\w*|anca|spalla|spalle|scapola|scapolari|cervical\w*|collo|nuca|"
    r"lombare|lomb\w*|dorsal\w*|toracic\w*|dorso|schiena|gomito|polso|mano|"
    r"cavigli\w*|piede|alluce|tallone|atm|trigemin\w*|mandibol\w*|mascell\w*|"
    r"glute\w*|coscia|gamba|bracci\w*|arto\s+superiore|arto\s+inferiore"
    r")"
    r"(?:\s+(?:destro|sinistro|destra|sinistra|dx|sx))?"
)

_ATM_FAMILY = frozenset({"atm", "trigemino", "mandibola", "mascella"})
_ARTO_SUP_FAMILY = frozenset({"arto superiore", "spalla", "braccio", "braccia"})


def _anatomy_same_family(stem: str, anat: str) -> bool:
    """True if primary district and attached anatomy share a clinical family."""
    s = str(stem or "").strip().lower()
    a = str(anat or "").strip().lower()
    if not s or not a:
        return False
    if s == a or a in s or s in a:
        return True
    if s in _ATM_FAMILY and a in _ATM_FAMILY:
        return True
    if s in _ARTO_SUP_FAMILY and a in _ARTO_SUP_FAMILY:
        return True
    return False


def _foreign_anatomy_tail_in_body(primary_stem: str, body: str) -> bool:
    """True if body attaches a different anatomical district via al/alla/a livello."""
    stem = _district_stem(primary_stem)
    for m in _RX_FOREIGN_ANATOMY_TAIL.finditer(str(body or "")):
        anat = _district_stem(m.group("anat") or "")
        if anat and stem and not _anatomy_same_family(stem, anat):
            return True
    return False


def _strip_foreign_anatomy_tails(primary_stem: str, body: str) -> str:
    """Remove only foreign prepositional anatomy tails; keep same-family anchors."""
    stem = _district_stem(primary_stem)

    def _repl(m: re.Match) -> str:
        anat = _district_stem(m.group("anat") or "")
        if anat and stem and not _anatomy_same_family(stem, anat):
            return ""
        return m.group(0)

    return _RX_FOREIGN_ANATOMY_TAIL.sub(_repl, str(body or ""))


def _strip_bare_cross_anatomy_near_first(text: str, *, window: int = 55) -> str:
    """
    Strip bare mash attach right after anatomy tokens.

    «Fastidio alla base del collo al ginocchio, rigidità… dolore al ginocchio…»
    → drop the near «al ginocchio» after collo; keep later «dolore al ginocchio».
    Also «dolore al ginocchio alla spalla» → drop «alla spalla».
    Preserves destro/sinistra on kept clauses.
    """
    s = str(text or "")
    if not s.strip():
        return s
    # Walk every anatomy token; strip foreign prepositional attach in a short window.
    out = s
    for m0 in list(re.finditer(rf"(?i)\b({_DISTRICT_TOKEN})\b", s)):
        stem0 = _district_stem(m0.group(1))
        if not stem0:
            continue
        # Work on current out; remap by searching the same stem near original offset
        m_cur = None
        for mc in re.finditer(rf"(?i)\b({_DISTRICT_TOKEN})\b", out):
            if _district_stem(mc.group(1)) == stem0 and abs(mc.start() - m0.start()) < 40:
                m_cur = mc
                break
        if m_cur is None:
            continue
        cut = min(len(out), m_cur.end() + max(12, int(window)))
        head, mid, tail = out[: m_cur.end()], out[m_cur.end() : cut], out[cut:]

        def _repl(m: re.Match, _stem=stem0) -> str:
            anat = _district_stem(m.group("anat") or "")
            if anat and not _anatomy_same_family(_stem, anat):
                return ""
            return m.group(0)

        mid2 = _RX_FOREIGN_ANATOMY_TAIL.sub(_repl, " " + mid.lstrip())
        if mid and not mid2.startswith(" ") and mid2:
            mid2 = " " + mid2.lstrip()
        out = head + mid2 + tail
    return _normalize_ws_cosmetic(out)


def _strip_orphan_quote_artifacts(text: str) -> str:
    """Drop ASR orphan quotes glued to O findings (identity when none)."""
    s = str(text or "")
    if not s:
        return s
    if not (_RX_ORPHAN_QUOTE_LEAD.search(s) or _RX_ORPHAN_QUOTE_TRAIL.search(s)):
        return s
    s = _RX_ORPHAN_QUOTE_LEAD.sub(" ", s)
    s = _RX_ORPHAN_QUOTE_TRAIL.sub("", s)
    # «scapolari.'.» → after quote drop may leave «scapolari..»
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"([,;:])\1+", r"\1", s)
    return s


def _strip_s_hpi_fragments(text: str) -> str:
    """Strip HPI timing fragments from O prose; keep residual exam signal."""
    s = str(text or "")
    if not s or not _RX_S_HPI_FRAGMENT.search(s):
        return s
    s = _RX_S_HPI_FRAGMENT.sub(" ", s)
    s = re.sub(r"(?i)\s+e\s+e\s+", " e ", s)
    s = re.sub(r"(?i)^\s*e\s+", "", s)
    s = re.sub(r"(?i)\s+e\s*$", "", s)
    return s


def detect_orphan_quote_artifacts(text: str) -> bool:
    """True if orphan leading/trailing quote glue is present."""
    t = str(text or "")
    return bool(_RX_ORPHAN_QUOTE_LEAD.search(t) or _RX_ORPHAN_QUOTE_TRAIL.search(t))


def detect_s_hpi_fragment_leak(text: str) -> bool:
    """True if O prose carries S HPI timing fragments (risveglio/mattino)."""
    return bool(_RX_S_HPI_FRAGMENT.search(str(text or "")))


def _first_anatomy_stem_in_prose(text: str) -> str:
    """First anatomy token stem in unheaded prose (for foreign-tail demash)."""
    m = re.search(
        rf"(?i)\b({_DISTRICT_TOKEN})\b",
        str(text or ""),
    )
    if not m:
        return ""
    return _district_stem(m.group(1))


def detect_cross_district_mash(text: str) -> bool:
    """
    True if a district-headed line nests another foreign district via « - Distretto: »
    or attaches a foreign anatomy prepositional tail (al ginocchio / a livello del…).
    Also true for unheaded prose with foreign prepositional anatomy mash
    («collo al ginocchio»).
    """
    t = str(text or "")
    if not t.strip():
        return False
    for line in t.replace("\r\n", "\n").split("\n"):
        m = _RX_LINE_DISTRICT_HEAD.match(line.strip())
        if not m:
            # Prose with embedded nested headers still counts
            if _RX_NESTED_DISTRICT.search(line):
                return True
            # Unheaded: «Fastidio alla base del collo al ginocchio…»
            stem0 = _first_anatomy_stem_in_prose(line)
            if stem0 and _foreign_anatomy_tail_in_body(stem0, line):
                return True
            continue
        primary = _district_stem(m.group("header"))
        body = m.group("body") or ""
        for nm in _RX_NESTED_DISTRICT.finditer(" " + body):
            nested = _district_stem(nm.group("header"))
            if nested and nested != primary:
                return True
        if _foreign_anatomy_tail_in_body(primary, body):
            return True
    return False


def detect_therapist_dialog_leak(text: str) -> bool:
    """True if therapist spoken dialog / ok? / positioning meta leaked into O."""
    t = str(text or "")
    if not t.strip():
        return False
    if _RX_THERAPIST_DIALOG.search(t):
        return True
    if _RX_TRAILING_OK_Q.search(t):
        return True
    if _RX_POSITIONING_META.search(t):
        return True
    return False


def detect_empty_district_stub(text: str) -> bool:
    """True if a headed line is only a tautology («Lombare: È la parte lombare»)."""
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        m = _RX_EMPTY_DISTRICT_STUB.match(line.strip())
        if not m:
            continue
        hdr = _district_stem(m.group("header") or "")
        body_d = _district_stem(m.group("body_dist") or "")
        if hdr and body_d and (
            hdr == body_d or body_d in hdr or hdr in body_d
        ):
            return True
    return False


def detect_segni_overlap_in_sintesi(text: str) -> bool:
    """True if Sintesi carries segni-clinici boilerplate (ROT / Lasègue / All'esame…)."""
    t = str(text or "")
    if _RX_SEGNI_OVERLAP_CLAUSE.search(t):
        return True
    # ASR orphan «All Anca» after broken All'esame split
    for line in t.replace("\r\n", "\n").split("\n"):
        for bit in re.split(r"(?i)\s+e\s+|\s*;\s*|\s*,\s*|\s+-\s+", line):
            if _RX_ALL_DISTRICT_ORPHAN.match(bit.strip()):
                return True
    return False


def detect_duplicate_district_bullets(text: str) -> bool:
    """True if the same district stem appears as a headed line more than once."""
    stems: List[str] = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        m = _RX_LINE_DISTRICT_HEAD.match(line.strip().lstrip("-*• ").strip())
        if not m:
            m = _RX_LINE_DISTRICT_HEAD.match(line.strip())
        if not m:
            continue
        stems.append(_district_stem(m.group("header")))
    return len(stems) != len(set(stems))


def detect_short_ngram_mash(text: str, *, min_repeats: int = 3) -> bool:
    """
    True if a short word n-gram (2–4 tokens) repeats consecutively ≥ min_repeats.
    Catches fused token loops beyond paren tags.
    """
    words = _RX_WORD.findall(str(text or "").lower())
    if len(words) < min_repeats * 2:
        return False
    for n in (2, 3, 4):
        if len(words) < n * min_repeats:
            continue
        i = 0
        while i + n * min_repeats <= len(words):
            gram = tuple(words[i : i + n])
            if not any(len(w) >= 3 for w in gram):
                i += 1
                continue
            reps = 1
            j = i + n
            while j + n <= len(words) and tuple(words[j : j + n]) == gram:
                reps += 1
                j += n
            if reps >= min_repeats:
                return True
            i += 1
    return False


def detect_s_narrative_leak_clause(clause: str) -> bool:
    """
    True if clause looks like subjective/HPI narrative, not an exam finding.
    Requires S markers AND lacks exam-density anchors (conservative).
    """
    c = _RX_BULLET.sub("", str(clause or "")).strip()
    if len(c) < 8:
        return False
    if not _RX_S_NARRATIVE_MARKERS.search(c):
        return False
    if _RX_O_EXAM_DENSITY.search(c):
        return False
    return True


def objective_text_needs_loop_leak_clean(text: str) -> bool:
    """Gate: any detector fire on this string (segni/limitazioni/generic O)."""
    t = str(text or "")
    if not t.strip():
        return False
    if detect_district_paren_loop(t):
        return True
    if detect_exam_cmd_mash(t):
        return True
    if detect_manovra_esame_mash(t):
        return True
    if detect_imaging_diag_dump(t):
        return True
    if detect_cross_district_mash(t):
        return True
    if detect_short_ngram_mash(t):
        return True
    if detect_orphan_quote_artifacts(t):
        return True
    if detect_s_hpi_fragment_leak(t):
        return True
    if detect_therapist_dialog_leak(t):
        return True
    if detect_empty_district_stub(t):
        return True
    if detect_segni_overlap_in_sintesi(t):
        return True
    # Clause-level S leak (split softly)
    for chunk in re.split(r"(?<=[.!?])\s+|\n+|;\s+", t):
        if detect_s_narrative_leak_clause(chunk):
            return True
    return False


def _strip_therapist_dialog(text: str) -> str:
    """Drop therapist spoken clauses / trailing ok? / positioning meta; keep findings."""
    s = str(text or "")
    if not s:
        return s
    s = _RX_THERAPIST_DIALOG.sub(" ", s)
    s = _RX_TRAILING_OK_Q.sub("", s)
    # Positioning / lettino meta alone → drop the clause; if mixed, strip the token run
    if _RX_POSITIONING_META.search(s):
        # Whole-line procedural positioning with no DS signal → empty
        core = _RX_BULLET.sub("", s).strip()
        m = _RX_LINE_DISTRICT_HEAD.match(core)
        body = (m.group("body") if m else core) or ""
        if _RX_POSITIONING_META.search(body) and not _RX_DS_SINTESI_SIGNAL.search(body):
            return ""
        s = _RX_POSITIONING_META.sub(" ", s)
    # Orphan trailing «?» after dialog strip (keep clinical «?»)
    s = re.sub(r"\s*\?\s*$", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;")
    return s


def _drop_empty_district_stub_lines(text: str) -> str:
    """Omit tautological «Distretto: È la parte Distretto» lines."""
    kept: List[str] = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        sline = line.strip()
        if not sline:
            continue
        m = _RX_EMPTY_DISTRICT_STUB.match(sline)
        if m:
            hdr = _district_stem(m.group("header") or "")
            body_d = _district_stem(m.group("body_dist") or "")
            if hdr and body_d and (
                hdr == body_d or body_d in hdr or hdr in body_d
            ):
                continue
        kept.append(sline)
    return "\n".join(kept)


def _strip_segni_overlap_in_field(text: str) -> str:
    """Apply segni-overlap strip per headed/unheaded line (ROT/Lasègue boilerplate)."""
    raw = str(text or "")
    if not raw.strip() or not detect_segni_overlap_in_sintesi(raw):
        return raw
    kept: List[str] = []
    for line in raw.replace("\r\n", "\n").split("\n"):
        sline = line.strip()
        if not sline:
            continue
        bullet = sline.lstrip().startswith(("-", "*", "•"))
        core = sline.lstrip("-*• ").strip()
        m = _RX_LINE_DISTRICT_HEAD.match(core)
        if m:
            header = m.group("header").strip()
            body = _strip_segni_overlap_clauses(m.group("body") or "")
            if not body:
                continue
            kept.append(f"{'- ' if bullet else ''}{header}: {body}")
        else:
            body = _strip_segni_overlap_clauses(core)
            if body:
                kept.append(f"{'- ' if bullet else ''}{body}")
    return "\n".join(kept)


def sintesi_esame_needs_compact(text: str) -> bool:
    """Gate for Sintesi dell'esame obiettivo (osservazioni_esame)."""
    t = str(text or "")
    if not t.strip():
        return False
    if objective_text_needs_loop_leak_clean(t):
        return True
    if detect_segni_overlap_in_sintesi(t):
        return True
    if detect_duplicate_district_bullets(t):
        return True
    return False


def _strip_segni_overlap_clauses(body: str) -> str:
    """
    Drop ROT / Lasègue-negativo / «All'esame obiettivo» clauses from a sintesi body.
    Keep residual DS-seed findings (tensione, densità, rigidità palpatoria…).
    """
    s = str(body or "").strip()
    if not s or not detect_segni_overlap_in_sintesi(s):
        return s
    # ASR break «…. All Anca, all. Esame…» — drop the mangled All+district glue first
    s = re.sub(
        rf"(?i)(?:^|[.!?]\s*)all\s+{_DISTRICT_TOKEN}\s*,?\s*"
        r"(?=all\.?\s*esame\s+obiettivo\b)",
        " ",
        s,
    )
    s = re.sub(r"\s{2,}", " ", s).strip()
    # Soft split on conjunctions / dashes used in mashed prose
    parts = re.split(r"(?i)(\s+e\s+|\s*;\s*|\s*,\s*|\s+-\s+)", s)
    # Mashed Lasègue fragment after split loses the «e ma» lookahead context
    _rx_lasegue_frag = re.compile(
        r"(?i)^(?:test\s+di\s+)?las[eè]gue\s+negativ\w*"
        r"(?:\s+per\s+dolore(?:\s+\w+)?)?\s*$"
    )
    body_has_other_ds = bool(
        _RX_DS_SINTESI_SIGNAL.search(
            _rx_lasegue_frag.sub(" ", _RX_SEGNI_OVERLAP_CLAUSE.sub(" ", s))
        )
    )
    kept: List[str] = []
    i = 0
    while i < len(parts):
        piece = parts[i]
        if i % 2 == 1:
            i += 1
            continue
        clause = piece.strip(" ,;-")
        if not clause:
            i += 1
            continue
        # Orphan «All Anca» left by ASR break of All'esame → drop
        if _RX_ALL_DISTRICT_ORPHAN.match(clause):
            i += 2
            continue
        # Isolated Lasègue fragment in a multi-finding mash line → drop
        if body_has_other_ds and _rx_lasegue_frag.match(clause):
            i += 2
            continue
        if _RX_SEGNI_OVERLAP_CLAUSE.search(clause):
            bits_salvage: List[str] = []
            # Keep clinical prose before the boilerplate marker
            m_ov = _RX_SEGNI_OVERLAP_CLAUSE.search(clause)
            if m_ov and m_ov.start() > 8:
                pre = clause[: m_ov.start()].strip(" ,;-.")
                # Drop trailing glue after a period («…. all. Esame»)
                pre = re.sub(r"(?i)[.!?]\s*$", "", pre).strip(" ,;-")
                if pre and _RX_DS_SINTESI_SIGNAL.search(pre):
                    bits_salvage.append(pre)
            # Salvage trailing DS signal after «ma solo …»
            m_solo = re.search(
                r"(?i)\b(?:ma\s+|e\s+)?solo\s+(?:presenza\s+di\s+)?(.+)$",
                clause,
            )
            if m_solo and _RX_DS_SINTESI_SIGNAL.search(m_solo.group(1)):
                salvage = m_solo.group(1).strip(" ,;-")
                if salvage:
                    bits_salvage.append(salvage)
            for salvage in bits_salvage:
                if kept:
                    kept.append(" e ")
                kept.append(salvage)
            i += 2
            continue
        if kept:
            kept.append(" e ")
        kept.append(clause)
        i += 1
    out = "".join(kept).strip(" ,;-")
    out = re.sub(r"(?i)^\s*e\s+", "", out).strip()
    out = re.sub(r"(?i)\s+e\s*$", "", out).strip(" ,;-")
    out = re.sub(r"(?i)^\s*solo\s+", "", out).strip()
    # Drop dangling «al ginocchio» after mash strip (district already in header)
    out = re.sub(r"(?i)\s+e\s+al\s+\w+\s*$", "", out).strip(" ,;-")
    out = re.sub(r"\s{2,}", " ", out)
    # Drop leftovers that are only segni boilerplate with no DS signal
    if out and detect_segni_overlap_in_sintesi(out) and not _RX_DS_SINTESI_SIGNAL.search(out):
        return ""
    return out


def _dedupe_district_lines(text: str) -> str:
    """Keep first headed bullet per district stem; merge if later adds new DS signal."""
    lines_out: List[str] = []
    by_stem: Dict[str, int] = {}
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        sline = line.strip()
        if not sline:
            continue
        m = _RX_LINE_DISTRICT_HEAD.match(sline.lstrip("-*• ").strip())
        bullet = sline.lstrip().startswith("-") or sline.lstrip().startswith("•")
        if not m:
            m = _RX_LINE_DISTRICT_HEAD.match(sline)
        if not m:
            lines_out.append(sline)
            continue
        stem = _district_stem(m.group("header"))
        header = m.group("header").strip()
        body = (m.group("body") or "").strip()
        if stem in by_stem:
            idx = by_stem[stem]
            prev = lines_out[idx]
            pm = _RX_LINE_DISTRICT_HEAD.match(prev.lstrip("-*• ").strip()) or _RX_LINE_DISTRICT_HEAD.match(
                prev
            )
            prev_body = (pm.group("body") if pm else prev).strip()
            # Skip if body already contained
            if body and body.lower() not in prev_body.lower():
                # Append only novel DS-signal fragment
                if _RX_DS_SINTESI_SIGNAL.search(body):
                    merged = f"{prev_body}; {body}".strip("; ")
                    lines_out[idx] = f"{'- ' if bullet or prev.lstrip().startswith('-') else ''}{header}: {merged}"
            continue
        rendered = f"{'- ' if bullet else ''}{header}: {body}".strip()
        by_stem[stem] = len(lines_out)
        lines_out.append(rendered)
    return "\n".join(lines_out)


def compact_sintesi_esame_obiettivo(text: str) -> str:
    """
    Compact Sintesi dell'esame obiettivo for DS seeding.

    After loop/cmd/imaging/demash clean: strip segni-overlap, drop lines without
    DS signal, dedupe districts. Identity when already clean and compact.
    """
    raw = text if isinstance(text, str) else str(text or "")
    if not raw.strip():
        return raw
    if not sintesi_esame_needs_compact(raw):
        return raw
    t = (
        clean_o_text_loop_leak(raw)
        if objective_text_needs_loop_leak_clean(raw)
        else raw
    )
    if not t.strip():
        return ""

    # Line-wise: strip segni-overlap; keep only DS-seed lines
    kept: List[str] = []
    for line in t.replace("\r\n", "\n").split("\n"):
        sline = line.strip()
        if not sline:
            continue
        bullet = sline.lstrip().startswith("-") or sline.lstrip().startswith("•")
        core = sline.lstrip("-*• ").strip()
        m = _RX_LINE_DISTRICT_HEAD.match(core)
        if m:
            header = m.group("header").strip()
            body = _strip_segni_overlap_clauses(m.group("body") or "")
            if not body:
                continue
            if not _RX_DS_SINTESI_SIGNAL.search(body):
                # Pure test-result leftovers (e.g. only «ROT ok») → omit
                continue
            kept.append(f"{'- ' if bullet else ''}{header}: {body}")
        else:
            body = _strip_segni_overlap_clauses(core)
            if body and _RX_DS_SINTESI_SIGNAL.search(body):
                kept.append(f"{'- ' if bullet else ''}{body}")
    t2 = _dedupe_district_lines("\n".join(kept))
    t2 = _finalize_cleaned_o_lines(
        t2,
        raw_had_bullet=raw.lstrip().startswith("-") or raw.lstrip().startswith("•"),
    )
    return t2


def synthesize_sintesi_esame_from_o_boxes(obj: Dict[str, Any]) -> str:
    """
    Build Sintesi from segni / limitazioni / fattori / current note lines.
    Only DS-signal clauses; fail-loud omit (no invent). Used when compacting
    osservazioni on manual Pulisci testo O.
    """
    if not isinstance(obj, dict):
        return ""
    chunks: List[str] = []
    for key in (
        "osservazioni_esame",
        "segni_clinici",
        "limitazioni_funzionali",
        "fattori_rischio",
    ):
        val = obj.get(key)
        if isinstance(val, list):
            for x in val:
                if isinstance(x, str) and x.strip():
                    chunks.append(x.strip())
        elif isinstance(val, str) and val.strip():
            chunks.append(val.strip())
    if not chunks:
        return ""
    blob = "\n".join(chunks)
    return compact_sintesi_esame_obiettivo(blob)


def _collapse_short_ngram_mash(text: str, *, min_repeats: int = 3) -> str:
    """Keep first occurrence of a consecutive repeated 2–4 word n-gram."""
    words = _RX_WORD.findall(str(text or ""))
    if len(words) < min_repeats * 2:
        return text
    lower = [w.lower() for w in words]
    keep_idx = [True] * len(words)
    for n in (4, 3, 2):
        i = 0
        while i + n * min_repeats <= len(words):
            if not keep_idx[i]:
                i += 1
                continue
            gram = tuple(lower[i : i + n])
            if not any(len(w) >= 3 for w in gram):
                i += 1
                continue
            reps = 1
            j = i + n
            while j + n <= len(words) and tuple(lower[j : j + n]) == gram:
                if not all(keep_idx[j : j + n]):
                    break
                reps += 1
                j += n
            if reps >= min_repeats:
                for k in range(i + n, j):
                    keep_idx[k] = False
                i = j
            else:
                i += 1
    if all(keep_idx):
        return text
    out_words = [w for w, k in zip(words, keep_idx) if k]
    return " ".join(out_words)


def _strip_imaging_diag_clauses(text: str) -> str:
    """
    Drop imaging/diagnosis clauses joined by «e» / «,» / «;».
    Keep exam-attestable remnants (piede piatto, rigidità, tensioni…).
    Fail-loud: omit the bad clause; never invent replacements.
    """
    s = str(text or "")
    if not detect_imaging_diag_dump(s):
        return s

    # Preserve leading «Header: » if present
    head = ""
    body = s
    hm = re.match(r"(?i)^((?:[-*•]\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?\s*:\s*)(.*)$", s)
    if hm:
        head, body = hm.group(1), hm.group(2)

    # Split on conjunctions while keeping separators for rejoin of kept bits
    parts = re.split(r"(?i)(\s+e\s+|\s*;\s*|\s*,\s*)", body)
    kept: List[str] = []
    i = 0
    while i < len(parts):
        piece = parts[i]
        if i % 2 == 1:
            # separator — attach only if both sides kept (handled below)
            i += 1
            continue
        clause = piece.strip(" ,;")
        if not clause:
            i += 1
            continue
        if _RX_IMAGING_DIAG_CLAUSE.search(clause):
            # Drop clause; also skip following separator
            i += 2
            continue
        # Leading «possibile …» hanging from prior drop
        clause = re.sub(r"(?i)^(e\s+|possibile\s+)+", "", clause).strip(" ,;")
        if not clause:
            i += 1
            continue
        if kept:
            # Prefer « e » between remaining clinical bits
            kept.append(" e ")
        kept.append(clause)
        i += 1

    body2 = "".join(kept).strip(" ,;")
    body2 = re.sub(r"(?i)^\s*e\s+", "", body2).strip()
    body2 = re.sub(r"(?i)\s+e\s*$", "", body2).strip(" ,;")
    body2 = re.sub(r"\s{2,}", " ", body2)
    if not body2:
        return ""
    return (head + body2).strip()


def _demash_cross_district_lines(text: str) -> str:
    """
    Split nested « - ForeignDistrict: … » out of a headed bullet into sibling bullets.
    Omit empty headers; do not invent findings.
    """
    raw = str(text or "")
    if not detect_cross_district_mash(raw):
        return raw

    lines_out: List[str] = []
    seen_norm: set = set()

    def _emit(header: str, body: str, *, bullet: bool) -> None:
        body_c = _normalize_ws_cosmetic(body)
        if not body_c:
            return
        # Drop leftover manovra-only / cmd-only bodies
        if detect_manovra_esame_mash(body_c) and not _RX_O_EXAM_DENSITY.search(body_c):
            return
        hdr = str(header or "").strip()
        if not hdr:
            line = (("- " if bullet else "") + body_c).strip()
        else:
            line = f"{'- ' if bullet else ''}{hdr}: {body_c}".strip()
        key = re.sub(r"\s+", " ", line.lower()).strip()
        if key in seen_norm:
            return
        seen_norm.add(key)
        lines_out.append(line)

    for line in raw.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            continue
        m = _RX_LINE_DISTRICT_HEAD.match(line.strip())
        if not m:
            # Unheaded line with nested districts: promote each nested chunk
            if _RX_NESTED_DISTRICT.search(line):
                # Treat whole line as body under empty primary
                body = line.strip()
                # Prepend sentinel so nested matcher finds first « - X: »
                work = body if body.lstrip().startswith("-") else f"- _:{body}"
                # Fall through via fake header parse below
                m2 = _RX_LINE_DISTRICT_HEAD.match(work.lstrip("- ").strip())
                if m2 is None and work.startswith("- _:"):
                    primary_h = "_"
                    primary_body = body
                    bullet = True
                else:
                    lines_out.append(line)
                    continue
            else:
                # Unheaded bare mash near first anatomy («collo al ginocchio»).
                stem0 = _first_anatomy_stem_in_prose(line)
                if stem0 and _foreign_anatomy_tail_in_body(stem0, line):
                    cleaned = _strip_bare_cross_anatomy_near_first(line)
                    if cleaned:
                        lines_out.append(cleaned)
                    continue
                lines_out.append(line)
                continue
        else:
            primary_h = m.group("header")
            primary_body = m.group("body") or ""
            bullet = bool(m.group("bullet")) or raw.lstrip().startswith("-")

        # Walk nested district starts in primary_body
        spans: List[Tuple[int, int, str]] = []  # start, end_of_header_colon, header
        search_blob = primary_body
        for nm in _RX_NESTED_DISTRICT.finditer(search_blob):
            spans.append((nm.start(), nm.end(), nm.group("header")))

        if not spans:
            # Strip foreign anatomy prepositional tails (trigemino … al ginocchio)
            body_out = primary_body
            if _foreign_anatomy_tail_in_body(primary_h, primary_body):
                body_out = _strip_foreign_anatomy_tails(primary_h, primary_body)
                body_out = _normalize_ws_cosmetic(body_out)
            _emit(primary_h, body_out, bullet=bullet)
            continue

        # Primary segment = text before first nested
        first_start = spans[0][0]
        primary_seg = search_blob[:first_start].strip(" -")
        # Bare mash near first anatomy («collo al ginocchio,») — keep later
        # clinical «dolore al ginocchio…» clauses intact.
        if primary_h and primary_h != "_":
            if _foreign_anatomy_tail_in_body(primary_h, primary_seg):
                # Headed: full foreign-tail strip under declared district
                primary_seg = _normalize_ws_cosmetic(
                    _strip_foreign_anatomy_tails(primary_h, primary_seg)
                )
        elif _first_anatomy_stem_in_prose(primary_seg):
            primary_seg = _strip_bare_cross_anatomy_near_first(primary_seg)
        if primary_h != "_":
            _emit(primary_h, primary_seg, bullet=True)
        elif primary_seg:
            _emit("", primary_seg, bullet=True)

        for i, (start, end, hdr) in enumerate(spans):
            next_start = spans[i + 1][0] if i + 1 < len(spans) else len(search_blob)
            seg = search_blob[end:next_start].strip(" -")
            if _district_stem(hdr) == _district_stem(primary_h) and primary_h != "_":
                # Same family — append to primary if we already emitted; else emit
                if seg:
                    _emit(hdr, seg, bullet=True)
            else:
                _emit(hdr, seg, bullet=True)

    if not lines_out:
        return ""
    # If original was a single line without newlines and we only demashed into
    # one kept line, return that; else join with newlines.
    return "\n".join(lines_out)


def _strip_exam_cmd_and_manovra(text: str) -> str:
    """Surgical strip of exam commands + Manovra d'esame wrappers."""
    t = str(text or "")
    if detect_manovra_esame_mash(t):
        t = _RX_MANOVRA_ESAME.sub(" ", t)
    if detect_exam_cmd_mash(t):
        t = _RX_EXAM_CMD_MASH.sub(" ", t)
        t = _RX_DISTRICT_PAREN_TAG.sub(" ", t)
    # Orphan «Manovra d'esame» leftovers after cmd strip
    t = re.sub(r"(?i)\bmanovra\s+d['\u2019]?esame\b\.?", " ", t)
    return t


def strip_exam_noise_from_descrizione_sintomi(text: str) -> str:
    """
    DS (``descrizione_sintomi``) precision helper: drop exam-cmd / Manovra /
    district-paren loops that leaked from O mash. Never invents content.
    Identity when clean.
    """
    raw = text if isinstance(text, str) else str(text or "")
    if not raw.strip():
        return raw
    needs = (
        detect_exam_cmd_mash(raw)
        or detect_manovra_esame_mash(raw)
        or detect_district_paren_loop(raw)
    )
    if not needs:
        return raw
    t = raw
    if detect_district_paren_loop(t):
        t = _RX_DISTRICT_PAREN_LOOP.sub(" ", t)
        t = re.sub(
            rf"(?i)(?:^|[\s,;:\-])\(\s*{_DISTRICT_TOKEN}\s*\)(?=[\s,;:\.\-]|$)",
            " ",
            t,
        )
    t = _strip_exam_cmd_and_manovra(t)
    t = _normalize_ws_cosmetic(t)
    return t


def clean_o_text_loop_leak(text: str) -> str:
    """
    Surgical clean of one O field string.
    If no detector fires → return ``text`` unchanged (identity, including whitespace).
    """
    raw = text if isinstance(text, str) else str(text or "")
    if not objective_text_needs_loop_leak_clean(raw):
        return raw

    t = raw

    # 1) Collapse district-paren loops (any district) — remove the whole run.
    if detect_district_paren_loop(t):
        t = _RX_DISTRICT_PAREN_LOOP.sub(" ", t)
        t = re.sub(
            rf"(?i)(?:^|[\s,;:\-])\(\s*{_DISTRICT_TOKEN}\s*\)(?=[\s,;:\.\-]|$)",
            " ",
            t,
        )

    # 2) Strip therapist exam-command mash + Manovra d'esame wrappers
    if detect_exam_cmd_mash(t) or detect_manovra_esame_mash(t):
        t = _strip_exam_cmd_and_manovra(t)

    # 3) Drop imaging / diagnosis piles (keep exam-attestable remnants)
    if detect_imaging_diag_dump(t):
        # Line-wise so multiline Note d'esame keep sibling bullets
        if "\n" in t:
            kept_img: List[str] = []
            for line in t.replace("\r\n", "\n").split("\n"):
                if not line.strip():
                    continue
                cleaned_line = _strip_imaging_diag_clauses(line)
                if cleaned_line.strip():
                    # Drop header-only empties («- Piede sinistra:»)
                    if re.match(
                        r"(?i)^(?:[-*•]\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?\s*:\s*$",
                        cleaned_line.strip(),
                    ):
                        continue
                    kept_img.append(cleaned_line)
            t = "\n".join(kept_img) if kept_img else ""
        else:
            t = _strip_imaging_diag_clauses(t)

    # 4) Demash nested foreign districts into sibling bullets
    if detect_cross_district_mash(t):
        t = _demash_cross_district_lines(t)

    # 5) High-freq short n-gram mash
    if detect_short_ngram_mash(t):
        t = _collapse_short_ngram_mash(t)

    # 6) Strip S HPI timing fragments (risveglio/mattino) even inside exam clauses
    if detect_s_hpi_fragment_leak(t):
        if "\n" in t:
            t = "\n".join(
                _normalize_ws_cosmetic(_strip_s_hpi_fragments(ln))
                for ln in t.replace("\r\n", "\n").split("\n")
                if ln.strip()
            )
        else:
            t = _normalize_ws_cosmetic(_strip_s_hpi_fragments(t))

    # 7) Drop S-narrative clauses (keep exam clauses)
    if any(
        detect_s_narrative_leak_clause(ch)
        for ch in re.split(r"(?<=[.!?])\s+|\n+|;\s+", t)
    ):
        kept_lines: List[str] = []
        for line in t.replace("\r\n", "\n").split("\n"):
            if not line.strip():
                continue
            bullet = bool(_RX_BULLET.match(line.strip()))
            bits: List[str] = []
            for chunk in re.split(r"(?<=[.!?])\s+|;\s+", line):
                c = chunk.strip().strip(" ,;")
                if not c:
                    continue
                if detect_s_narrative_leak_clause(c):
                    continue
                bits.append(c)
            if not bits:
                continue
            joined = " ".join(bits) if bullet or len(bits) == 1 else "; ".join(bits)
            kept_lines.append(joined)
        t = "\n".join(kept_lines) if kept_lines else ""

    # 8) Orphan quote artifacts («Cingoli scapolari.'» / «'Dolore al tallone»)
    if detect_orphan_quote_artifacts(t):
        if "\n" in t:
            t = "\n".join(
                _normalize_ws_cosmetic(_strip_orphan_quote_artifacts(ln))
                for ln in t.replace("\r\n", "\n").split("\n")
                if ln.strip()
            )
        else:
            t = _normalize_ws_cosmetic(_strip_orphan_quote_artifacts(t))

    # 9) Therapist dialog / positioning meta / trailing «ok?»
    if detect_therapist_dialog_leak(t):
        if "\n" in t:
            kept_d: List[str] = []
            for ln in t.replace("\r\n", "\n").split("\n"):
                if not ln.strip():
                    continue
                cleaned_d = _normalize_ws_cosmetic(_strip_therapist_dialog(ln))
                if cleaned_d.strip():
                    # Drop header-only after dialog strip
                    if re.match(
                        r"(?i)^(?:[-*•]\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?\s*:\s*$",
                        cleaned_d.strip(),
                    ):
                        continue
                    kept_d.append(cleaned_d)
            t = "\n".join(kept_d) if kept_d else ""
        else:
            t = _normalize_ws_cosmetic(_strip_therapist_dialog(t))

    # 10) Empty district tautology stubs
    if detect_empty_district_stub(t):
        t = _drop_empty_district_stub_lines(t)

    # 11) ROT / Lasègue / «All'esame obiettivo» boilerplate in segni/prose
    if detect_segni_overlap_in_sintesi(t):
        t = _strip_segni_overlap_in_field(t)

    t = _finalize_cleaned_o_lines(t, raw_had_bullet=raw.lstrip().startswith("-"))
    return t


def _finalize_cleaned_o_lines(text: str, *, raw_had_bullet: bool) -> str:
    """Drop empty/header-only remnants; cosmetic normalize; preserve bullet lead."""
    if not text:
        return ""
    normed: List[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        sline = line.strip()
        if not sline:
            continue
        if re.match(
            r"(?i)^(?:[-*•]\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?\s*:\s*$",
            sline,
        ):
            continue
        body_only = re.sub(
            r"(?i)^(?:[-*•]\s*)?[A-Za-zÀ-ÿ][\wÀ-ÿ /]{0,40}?\s*:\s*",
            "",
            sline,
        ).strip(" -—,;")
        if not body_only:
            continue
        if sline.lstrip().startswith("-"):
            rest_n = _normalize_ws_cosmetic(sline.lstrip()[1:].lstrip())
            if rest_n:
                normed.append(f"- {rest_n}")
        else:
            xn = _normalize_ws_cosmetic(sline)
            if xn:
                normed.append(xn)
    if not normed:
        return ""
    if len(normed) == 1:
        t = normed[0]
        if raw_had_bullet and not t.lstrip().startswith("-"):
            t = "- " + t.lstrip("- ").strip()
        return t
    return "\n".join(normed)


def _apply_to_field(val: Any) -> Tuple[Any, bool]:
    """Return (new_val, changed). Identity when clean."""
    if isinstance(val, list):
        out: List[str] = []
        changed = False
        for x in val:
            if not isinstance(x, str):
                out.append(x)  # type: ignore[arg-type]
                continue
            cleaned = clean_o_text_loop_leak(x)
            if cleaned != x:
                changed = True
            if cleaned.strip():
                out.append(cleaned)
            elif x.strip():
                changed = True
        return out, changed
    if isinstance(val, str):
        cleaned = clean_o_text_loop_leak(val)
        return cleaned, cleaned != val
    return val, False


def clean_objective_loop_leak(obj: Dict[str, Any]) -> bool:
    """
    In-place surgical clean of objective text fields.
    Returns True if any field changed.
    Does **not** touch subjective / assessment / plan.
    Does **not** invent content; empty after drop is allowed.
    """
    if not isinstance(obj, dict):
        return False
    changed = False
    for key in ("segni_clinici", "limitazioni_funzionali"):
        if key not in obj:
            continue
        new_v, ch = _apply_to_field(obj.get(key))
        if ch:
            obj[key] = new_v
            changed = True
    # Limitazioni: demash distretto / doppioni (stesso motore di polish O).
    if "limitazioni_funzionali" in obj:
        lim_raw = obj.get("limitazioni_funzionali")
        lim_txt = (
            "\n".join(str(x) for x in lim_raw if isinstance(x, str) and str(x).strip())
            if isinstance(lim_raw, list)
            else (lim_raw if isinstance(lim_raw, str) else "")
        )
        if lim_txt.strip():
            try:
                from core.soap_output_polish import compatta_limitazioni_funzionali

                lim2 = compatta_limitazioni_funzionali(lim_txt)
            except Exception:
                lim2 = lim_txt
            if lim2 != lim_txt:
                obj["limitazioni_funzionali"] = lim2
                changed = True
    if "osservazioni_esame" in obj:
        raw_oxe = obj.get("osservazioni_esame")
        # Sintesi dell'esame obiettivo: compact for DS seed (not a second segni dump).
        if isinstance(raw_oxe, list):
            joined = "\n".join(str(x) for x in raw_oxe if isinstance(x, str) and str(x).strip())
        elif isinstance(raw_oxe, str):
            joined = raw_oxe
        else:
            joined = ""
        compacted = compact_sintesi_esame_obiettivo(joined) if joined.strip() else ""
        # If sintesi empties after compact, sunto DS-signal clauses from O boxes.
        if not compacted.strip():
            from_boxes = synthesize_sintesi_esame_from_o_boxes(
                {**obj, "osservazioni_esame": ""}
            )
            if from_boxes.strip():
                compacted = from_boxes
        if isinstance(raw_oxe, list):
            new_lines = [ln for ln in compacted.split("\n") if ln.strip()] if compacted else []
            old_lines = [str(x) for x in raw_oxe if isinstance(x, str)]
            if new_lines != old_lines:
                obj["osservazioni_esame"] = new_lines
                changed = True
        elif isinstance(raw_oxe, str):
            if compacted != raw_oxe:
                obj["osservazioni_esame"] = compacted
                changed = True
    # DS note fields may echo S-leak / paren loops — scrub note text only (freeze nodes).
    ds = obj.get("disfunzioni_somatiche")
    if isinstance(ds, list):
        for item in ds:
            if not isinstance(item, dict):
                continue
            for nk in ("note", "riga_origine", "dettaglio"):
                raw = item.get(nk)
                if not isinstance(raw, str) or not raw.strip():
                    continue
                cleaned = clean_o_text_loop_leak(raw)
                if cleaned != raw:
                    item[nk] = cleaned
                    changed = True
    return changed


def apply_o_loop_leak_clean_on_soap(soap: Dict[str, Any]) -> bool:
    """
    Manual entrypoint: clean O loop/leak on ``soap['objective']``.
    Returns True if O text changed. Never mutates S/A/P section bodies.
    """
    if not isinstance(soap, dict):
        return False
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return False
    return clean_objective_loop_leak(obj)


def persist_o_loop_leak_clean(
    soap: Dict[str, Any],
    *,
    analisi_model: Any = None,
    analisi_id: Any = None,
) -> bool:
    """
    Manual persist: apply loop/leak clean and save analisi if changed.
    Does not reset validation / does not recompute A/codici.
    """
    if not apply_o_loop_leak_clean_on_soap(soap):
        return False
    if not analisi_model or not analisi_id:
        return True
    try:
        return bool(
            analisi_model.update_analisi(
                analisi_id,
                analisi_soap=soap,
                reset_validazione=False,
                skip_ricalcola_assessment=True,
                skip_allinea_codici_subjective=True,
            )
        )
    except Exception:
        return False
