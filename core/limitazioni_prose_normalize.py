# -*- coding: utf-8 -*-
"""
Post-mapping cleaner for Objective ``limitazioni_funzionali``.

Groups dump-style lines by distretto into one short clinical Italian prose
block per district. Deterministic — no LLM, no invented findings.

Spirit: anamnesi_remota_cleaner / sintomi_prose_normalize (post-map safety net).
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

_RX_BULLET = re.compile(r"^[-*•]\s+")
_RX_WORD = re.compile(r"[A-Za-zÀ-ÿ]{2,}")

# Display label (stable, clinician-facing) keyed by normalized alias.
_DISTRETTO_CANON: Dict[str, str] = {
    "anca": "Anca",
    "coxofemorale": "Anca",
    "cranio": "Cranio",
    "capo": "Cranio",
    "testa": "Cranio",
    "ginocchio": "Ginocchio",
    "gomito": "Gomito",
    "polso": "Polso/mano",
    "mano": "Polso/mano",
    "polso/mano": "Polso/mano",
    "polso / mano": "Polso/mano",
    "spalla": "Spalla",
    "cervicale": "Cervicale",
    "collo": "Cervicale",
    "nuca": "Cervicale",
    "dorsale": "Dorsale",
    "torace": "Dorsale",
    "lombare": "Lombare",
    "sacro": "Sacro",
    "bacino": "Sacro",
    "caviglia": "Caviglia",
    "piede": "Piede",
    "atm": "ATM",
    "mandibola": "ATM",
    "masticazione": "ATM",
    "arto superiore": "Arto superiore",
    "arto inferiore": "Arto inferiore",
    "gamba": "Arto inferiore",
    "braccio": "Arto superiore",
    "braccia": "Arto superiore",
    "generale": "Generale",
    "quadro generale": "Generale",
}

# Preferred print order (matched districts first, then insertion order leftovers).
_DISTRETTO_ORDER: Tuple[str, ...] = (
    "Cranio",
    "Cervicale",
    "Dorsale",
    "Lombare",
    "Sacro",
    "Spalla",
    "Arto superiore",
    "Gomito",
    "Polso/mano",
    "ATM",
    "Anca",
    "Ginocchio",
    "Arto inferiore",
    "Caviglia",
    "Piede",
    "Generale",
)

# ASR / tray junk prefixes echoed as district title ("All Anca", "all Cranio").
_RX_ALL_DISTRETTO = re.compile(
    r"(?i)^(?:all|al)\s+"
    r"(?:anca|cranio|capo|ginocchio|gomito|polso|mano|spalla|cervicale|"
    r"collo|lombare|dorsale|sacro|caviglia|piede|atm)\b\s*[,;:]?\s*"
)

# Nude locative stubs: "/ alla mano", "alla mano", "Polso / alla mano".
_RX_LOC_STUB = re.compile(
    r"(?i)^(?:[-*•]\s*)?(?:/?\s*)?(?:alla|del|della|di|al|a)\s+"
    r"(?:mano|polso|piede|anca|gomito|spalla|ginocchio|capo|collo)\s*\.?$"
)
_RX_SLASH_LOC_STUB = re.compile(
    r"(?i)^(?:[-*•]\s*)?(?:polso|mano|piede)?\s*/\s*(?:alla\s+)?(?:mano|polso|piede)\s*\.?$"
)

# Truncation / empty clinical meat.
# Trailing ellipsis / multi-dot (+ optional extra periods). Not a single final '.'.
_RX_TRUNC_DOTS = re.compile(r"(?:\.{2,}|\u2026)+\.*\s*$")
_RX_EMPTYISH = re.compile(r"(?i)^(?:n/?d|na|n\.a\.?|-|—|–|\.|/+)\s*$")

# Soft near-dup: shared clinical stems.
_STEM_STOP = frozenset(
    {
        "di",
        "del",
        "della",
        "dei",
        "delle",
        "da",
        "in",
        "a",
        "al",
        "alla",
        "e",
        "ed",
        "o",
        "lo",
        "la",
        "il",
        "un",
        "una",
        "con",
        "per",
        "su",
        "sul",
        "sulla",
        "dei",
        "nei",
        "nelle",
        "che",
        "si",
        "non",
        "piu",
        "più",
        "molto",
        "anche",
    }
)


def _fold(s: str) -> str:
    raw = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in raw if not unicodedata.combining(c)).lower()


def _token_stems(text: str) -> frozenset:
    toks = []
    for w in _RX_WORD.findall(_fold(text)):
        if w in _STEM_STOP or len(w) < 3:
            continue
        # Light stem: cut common Italian endings.
        stem = re.sub(r"(zione|zioni|mente|ita|ità|ita|ita)$", "", w)
        stem = re.sub(r"(i|e|a|o|ità)$", "", stem) if len(stem) > 4 else stem
        if len(stem) >= 3:
            toks.append(stem[:8])
    return frozenset(toks)


def _lines_from_blob(text: str) -> List[str]:
    raw = str(text or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    out: List[str] = []
    for ln in raw.split("\n"):
        s = ln.strip()
        if not s:
            continue
        s = _RX_BULLET.sub("", s).strip()
        if s:
            out.append(s)
    # Single-line mash with "; " district separators → split softly
    if len(out) == 1 and out[0].count(":") >= 2 and ";" in out[0]:
        parts = [p.strip() for p in re.split(r"\s*;\s*", out[0]) if p.strip()]
        if len(parts) >= 2:
            return parts
    return out


def _canon_label(raw: str) -> Optional[str]:
    t = _fold(raw or "").strip()
    t = re.sub(r"\s+", " ", t)
    if not t:
        return None
    if t in _DISTRETTO_CANON:
        return _DISTRETTO_CANON[t]
    # Strip laterality from title ("Anca sinistra" → Anca).
    t2 = re.sub(
        r"\s+(?:sinistr\w*|destr\w*|dx|sx|bilateral\w*)$",
        "",
        t,
    ).strip()
    if t2 in _DISTRETTO_CANON:
        return _DISTRETTO_CANON[t2]
    for alias, label in _DISTRETTO_CANON.items():
        if alias in t2 or t2 in alias:
            if len(alias) >= 4 or t2 == alias:
                return label
    return None


def _detect_distretto(text: str) -> Optional[str]:
    """Prefer explicit title; else keyword / master detection."""
    s = str(text or "").strip()
    if not s:
        return None
    if ":" in s[:48]:
        head, _body = s.split(":", 1)
        hit = _canon_label(head.strip())
        if hit:
            return hit
    # Free-text cues
    low = _fold(s)
    if re.search(r"\b(?:rigidit\w*\s+general|general\w*\s+rigid|quadro\s+general)", low):
        return "Generale"
    # Keyword map (order: specific before general)
    try:
        from core.ds_da_note_esame import _rileva_distretto_canonico

        hit = _rileva_distretto_canonico(s)
        if hit:
            return _canon_label(hit) or hit
    except Exception:
        pass
    for alias, label in (
        ("arto superiore", "Arto superiore"),
        ("arto inferiore", "Arto inferiore"),
        ("ginocchi", "Ginocchio"),
        ("gomit", "Gomito"),
        ("spall", "Spalla"),
        ("cervical", "Cervicale"),
        ("lombare", "Lombare"),
        ("dorsal", "Dorsale"),
        ("polso", "Polso/mano"),
        (" mano", "Polso/mano"),
        ("braccia", "Arto superiore"),
        ("braccio", "Arto superiore"),
        ("gamba", "Arto inferiore"),
        ("anca", "Anca"),
        ("capo", "Cranio"),
        ("cranio", "Cranio"),
        ("collo", "Cervicale"),
    ):
        if alias in low:
            return label
    return None


def _split_titolo_corpo(line: str) -> Tuple[Optional[str], str]:
    s = _RX_BULLET.sub("", str(line or "").strip()).strip()
    if not s:
        return None, ""
    if ":" in s[:48]:
        head, body = s.split(":", 1)
        head = head.strip()
        body = body.strip()
        if head and _canon_label(head):
            return _canon_label(head), body
        if head and len(head) <= 40 and not re.search(r"\d", head):
            # Keep operator title even if outside alias table.
            return head[0].upper() + head[1:] if head else head, body
    return None, s


def _is_junk_fragment(body: str, *, district: Optional[str] = None) -> bool:
    b = str(body or "").strip().strip(" ,;./")
    if not b:
        return True
    if _RX_EMPTYISH.match(b):
        return True
    if _RX_LOC_STUB.match(b) or _RX_SLASH_LOC_STUB.match(b):
        return True
    # "/ alla mano" variants with leading slash only
    if re.match(r"(?i)^/+\s*(?:alla\s+)?(?:mano|polso)\b", b):
        return True
    # Pure "All Anca" / district echo with nothing else
    stripped = _RX_ALL_DISTRETTO.sub("", b).strip(" ,;.")
    if not stripped:
        return True
    if len(stripped) < 4:
        return True
    # Truncation leftover like "All Anca, rigidità" with ellipsis only after
    if _RX_TRUNC_DOTS.search(b) and len(_RX_WORD.findall(stripped)) <= 1:
        return True
    # District-only echo ("Anca", "Polso/mano")
    if district and _fold(stripped) in {
        _fold(district),
        "anca",
        "cranio",
        "capo",
        "gomito",
        "polso",
        "mano",
        "polso/mano",
    }:
        return True
    return False


def _scrub_body(body: str, *, district: Optional[str] = None) -> str:
    """Drop ASR junk wrappers; keep clinical meat. No invented content."""
    b = str(body or "").strip()
    if not b:
        return ""
    # Strip leading "All Anca," / "all Cranio "
    b = _RX_ALL_DISTRETTO.sub("", b).strip(" ,;:")
    # Leading slash locative noise
    b = re.sub(r"(?i)^/+\s*(?:alla\s+)?(?:mano|polso)\s*[,;:]?\s*", "", b)
    b = re.sub(r"(?i)^(?:polso|mano)\s*/\s*(?:alla\s+)?(?:mano|polso)\s*[,;:]?\s*", "", b)
    # Echo of district at start of body ("Anca sinistra: …" already split; "anca, …")
    if district:
        d = re.escape(_fold(district).split("/")[0])
        b = re.sub(rf"(?i)^(?:il\s+|la\s+|l['\u2019]?)?{d}\b\s*[,;:]?\s*", "", b)
    # Truncation ellipsis / dangling dots first (keep short but valid meat)
    b = _RX_TRUNC_DOTS.sub("", b).strip(" ,;:")
    # Soft ASR coda strip when available — do not wipe short clinical leftovers
    try:
        from core.osservazioni_esame_referto import strip_coda_asr_troncata_o

        cleaned = strip_coda_asr_troncata_o(
            f"{district}: {b}" if district else b
        )
        if cleaned:
            if district and cleaned.lower().startswith(district.lower() + ":"):
                body2 = cleaned.split(":", 1)[1].strip()
            else:
                body2 = cleaned
            body2 = _RX_TRUNC_DOTS.sub("", body2).strip(" ,;.")
            # Prefer coda strip only when it preserves meat or removes clear junk
            if body2 and (len(body2) >= 8 or _is_informative(body2)):
                b = body2
    except Exception:
        pass
    b = re.sub(r"\s{2,}", " ", b).strip(" ,;.")
    if _is_junk_fragment(b, district=district):
        return ""
    return b


def _is_informative(body: str) -> bool:
    b = str(body or "").strip()
    if not b or len(b) < 8:
        return False
    stems = _token_stems(b)
    if not stems:
        return False
    # Need a clinical cue
    if not re.search(
        r"(?i)\b(?:"
        r"limitaz|rigid|mobilit|rom|fless|estens|rotaz|abdu|addu|"
        r"elevaz|dolor|difficolt|ridott|marcata|elast|attivi|passivi|"
        r"blocco|tenuta|ampiezza|movimento"
        r")\w*\b",
        b,
    ):
        # Still keep if reasonably long descriptive fragment
        return len(stems) >= 3 and len(b) >= 24
    return True


def _near_duplicate(a: str, b: str) -> bool:
    if not a or not b:
        return False
    fa, fb = _fold(a), _fold(b)
    if fa == fb:
        return True
    if fa in fb or fb in fa:
        shorter, longer = (fa, fb) if len(fa) <= len(fb) else (fb, fa)
        if len(shorter) >= 18 and shorter in longer:
            return True
    sa, sb = _token_stems(a), _token_stems(b)
    if not sa or not sb:
        return False
    inter = sa & sb
    if not inter:
        return False
    # High overlap of clinical stems → near-dup (paraphrases of same finding)
    ratio = len(inter) / float(min(len(sa), len(sb)))
    if ratio >= 0.55 and len(inter) >= 2:
        return True
    # Same functional nucleus (limitazione / mobilità / movimento + shared sede).
    # Stems are truncated (limitazione→limit, mobilità→mobil, limitato→limitat).
    _FUNC = {
        "limit",
        "limitat",
        "limitaz",
        "mobil",
        "mobilit",
        "moviment",
        "rigid",
        "rom",
    }
    func_a = sa & _FUNC
    func_b = sb & _FUNC
    if func_a and func_b and len(inter) >= 2:
        return True
    # Paraphrase: "limitazione mobilità X" ↔ "movimento X limitato" with same side/sede
    sede = {"gomit", "anc", "capo", "cranio", "spall", "ginocch", "pols", "man", "cervic"}
    if (sa & sede) and (sa & sede) == (sb & sede) and func_a and func_b:
        return True
    return False


def _prefer_body(a: str, b: str) -> str:
    """Keep the more informative phrasing; do not invent."""
    if not a:
        return b
    if not b:
        return a
    if _near_duplicate(a, b):
        # Prefer longer non-truncated; prefer "marcata" / specific modifiers
        score_a = len(a) + (20 if re.search(r"(?i)\bmarcata\b", a) else 0)
        score_a += 10 if re.search(r"(?i)\bestension", a) else 0
        score_b = len(b) + (20 if re.search(r"(?i)\bmarcata\b", b) else 0)
        score_b += 10 if re.search(r"(?i)\bestension", b) else 0
        # Prefer softer connectors ("soprattutto", "in particolare")
        score_a += 5 if re.search(r"(?i)\b(?:soprattutto|in\s+particolare)\b", a) else 0
        score_b += 5 if re.search(r"(?i)\b(?:soprattutto|in\s+particolare)\b", b) else 0
        return a if score_a >= score_b else b
    # Distinct facts: join lightly with "e" / comma — no new clinical claims
    left = a.rstrip(".")
    right = b.rstrip(".")
    # Avoid repeating shared head nouns
    rb = right[0].lower() + right[1:] if right and right[0].isupper() else right
    return f"{left} e {rb}"


def _merge_bodies(bodies: Sequence[str]) -> str:
    kept: List[str] = []
    for raw in bodies:
        b = str(raw or "").strip()
        if not b:
            continue
        merged = False
        for i, k in enumerate(kept):
            if _near_duplicate(b, k):
                kept[i] = _prefer_body(k, b)
                merged = True
                break
        if not merged:
            kept.append(b)
    if not kept:
        return ""
    if len(kept) == 1:
        return kept[0]
    # Cap at 2 clauses for short clinical prose
    head = kept[0].rstrip(".")
    rest = []
    for k in kept[1:3]:
        bit = k.rstrip(".")
        if bit and bit[0].isupper():
            bit = bit[0].lower() + bit[1:]
        rest.append(bit)
    if len(rest) == 1:
        return f"{head}, {rest[0]}"
    return f"{head}, {', '.join(rest[:-1])} e {rest[-1]}"


def _as_sentence(body: str) -> str:
    s = re.sub(r"\s{2,}", " ", str(body or "").strip(" ;,"))
    s = _RX_TRUNC_DOTS.sub("", s).strip(" ,;")
    if not s:
        return ""
    if s[0].islower():
        s = s[0].upper() + s[1:]
    if s[-1] not in ".!?":
        s = s + "."
    return s


def _order_key(label: str, idx: int) -> Tuple[int, int]:
    try:
        return (_DISTRETTO_ORDER.index(label), idx)
    except ValueError:
        return (len(_DISTRETTO_ORDER), idx)


def normalize_limitazioni_prose(text: str) -> str:
    """
    Group limitazioni lines by distretto into one prose block each.

    Returns bullet lines ``- Distretto: prosa.`` (empty string if nothing kept).
    Idempotent on already-grouped input. Does not invent clinical findings.

    Gate anti-nest: demash (gamba/mani/braccia fuori da Cervicale; no
    ``, Arto superiore:`` interno; no doppioni) *prima* del raggruppamento.
    """
    original = str(text or "")
    # Prima spezza nest / mismatch anatomico (stesso motore di polish O).
    try:
        from core.soap_output_polish import compatta_limitazioni_funzionali

        demashed = compatta_limitazioni_funzionali(original)
        if demashed.strip():
            original = demashed
    except Exception:
        pass
    lines = _lines_from_blob(original)
    if not lines:
        return ""

    # Pre-scrub dialogue / ASR speaker lines when available
    try:
        from core.osservazioni_esame_referto import scrub_righe_esame_dialogo

        scrubbed = scrub_righe_esame_dialogo(lines)
        if scrubbed is not None:
            lines = [str(x).strip() for x in scrubbed if str(x).strip()]
    except Exception:
        pass

    buckets: Dict[str, List[str]] = {}
    order: List[str] = []

    for raw in lines:
        titolo, corpo = _split_titolo_corpo(raw)
        label = titolo or _detect_distretto(raw) or _detect_distretto(corpo)
        body = corpo if corpo else _RX_BULLET.sub("", raw).strip()
        # If title was generic and body carries anatomy, re-detect from full line
        if label in (None, "Generale") or (
            titolo and _detect_distretto(corpo) and _detect_distretto(corpo) != label
        ):
            alt = _detect_distretto(corpo) or _detect_distretto(raw)
            if alt and alt != "Generale":
                label = alt
        if not label:
            label = "Generale"

        cleaned = _scrub_body(body, district=label)
        if not cleaned:
            continue
        if label == "Generale" and not _is_informative(cleaned):
            continue
        if not _is_informative(cleaned) and label != "Generale":
            # District-labeled but empty after scrub → drop
            if _is_junk_fragment(cleaned, district=label):
                continue
        if label not in buckets:
            buckets[label] = []
            order.append(label)
        buckets[label].append(cleaned)

    if not buckets:
        return ""

    # Sort: canonical order, stable for unknowns
    ranked = sorted(
        enumerate(order),
        key=lambda it: _order_key(it[1], it[0]),
    )
    out_lines: List[str] = []
    for _, lab in ranked:
        bodies = buckets.get(lab) or []
        merged = _merge_bodies(bodies)
        if not merged:
            continue
        # Drop non-informative Generale after merge
        if lab == "Generale" and not _is_informative(merged):
            continue
        sent = _as_sentence(merged)
        if not sent:
            continue
        out_lines.append(f"- {lab}: {sent}")

    joined = "\n".join(out_lines)
    # Gate finale: merge_bodies non deve ri-introdurre nest fuori sede.
    try:
        from core.soap_output_polish import compatta_limitazioni_funzionali

        again = compatta_limitazioni_funzionali(joined)
        if again.strip():
            return again
    except Exception:
        pass
    return joined


def limitazioni_prose_looks_fragmented(text: str) -> bool:
    """True when limitazioni look like a per-micro-sentence / dup dump."""
    lines = _lines_from_blob(text)
    if len(lines) < 2:
        return False
    labels: List[str] = []
    for ln in lines:
        tit, corpo = _split_titolo_corpo(ln)
        lab = tit or _detect_distretto(ln) or ""
        labels.append(lab)
    # Same district repeated → fragmented
    from collections import Counter

    c = Counter(x for x in labels if x and x != "Generale")
    if any(v >= 2 for v in c.values()):
        return True
    # Many short labeled lines
    short = sum(1 for ln in lines if len(ln) < 70)
    if len(lines) >= 4 and short >= 3:
        return True
    # Junk markers present
    blob = "\n".join(lines)
    if re.search(r"(?i)\bAll\s+(?:Anca|Cranio|Gomito)\b", blob):
        return True
    if re.search(r"(?i)/\s*alla\s+mano", blob):
        return True
    return False


def apply_limitazioni_prose_normalize_on_obj(obj: Dict[str, Any]) -> int:
    """Normalize ``limitazioni_funzionali`` in-place. Returns 1 if changed."""
    if not isinstance(obj, dict):
        return 0
    if obj.get("limitazioni_funzionali_operatore") or obj.get("_user_edited"):
        return 0
    raw = obj.get("limitazioni_funzionali")
    if isinstance(raw, list):
        text = "\n".join(str(x).strip() for x in raw if str(x).strip())
    else:
        text = str(raw or "")
    if not text.strip():
        return 0
    new = normalize_limitazioni_prose(text)
    # Normalize comparison (bullet/whitespace)
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.replace("\r\n", "\n")).strip()

    if _norm(new) == _norm(text):
        return 0
    # Guard: never wipe informative content to empty unless input was junk-only
    if not new.strip() and _is_informative(text):
        return 0
    obj["limitazioni_funzionali"] = new
    logger.info(
        "limitazioni_prose_normalize chars=%s→%s districts=%s",
        len(text),
        len(new),
        new.count("\n") + (1 if new else 0),
    )
    return 1


def apply_limitazioni_prose_normalize_on_soap(soap: Dict[str, Any]) -> int:
    """Normalize Objective limitazioni on a SOAP dict. Returns 1 if changed."""
    if not isinstance(soap, dict):
        return 0
    if soap.get("_objective_user_edited"):
        return 0
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return 0
    try:
        from core.soap_export_sanitize import objective_quality_locked

        if objective_quality_locked(soap, obj):
            return 0
    except Exception:
        if obj.get("limitazioni_funzionali_operatore"):
            return 0
    return apply_limitazioni_prose_normalize_on_obj(obj)
