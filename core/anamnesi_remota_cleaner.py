# -*- coding: utf-8 -*-
"""
Post-mapping cleaner for anamnesi remota / patologica / comorbidità.

Deterministic keep/drop/move rules agreed with product (lean remota > polluted).
Does not rewrite clinical prose of kept items. Audit via logging only (no UI).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Explicit remoteness / historical framing (do NOT invent "in passato").
_RX_REMOTE_CUE = re.compile(
    r"(?i)\b("
    r"gi[aà]\s+sofferto|gi[aà]\s+avuto|gi[aà]\s+presentat|"
    r"anni\s+fa|da\s+giovane|da\s+ragazz\w*|da\s+bambin\w*|"
    r"in\s+et[aà]\s+(?:minor|giovan|pediatr|universitar)|et[aà]\s+minore|"
    r"adolescen\w*|minorenne|in\s+passato|pregress\w*|"
    r"periodo\s+universitar\w*|et[aà]\s+universitar\w*|universitar\w*|"
    r"episodio\s+risolt|non\s+pi[uù]\s+present|"
    r"a\s+\d{1,2}\s+anni|circa\s+\d{1,2}\s+anni|"
    r"nel\s+\d{4}|anno\s+\d{4}|"
    r"da\s+(?:molti|vari|alcuni)\s+anni|"
    # EN catalog / History-of framing (APR IT↔EN twins)
    r"history\s+of|\(history\)|prior\s+(?:surgery|fracture|injury|trauma)"
    r")\b"
)

# Episodic / symptom-like items that need remoteness to stay in remota.
_RX_EPISODIC_NEED_REMOTE = re.compile(
    r"(?i)\b("
    r"vertigin\w*|capogir\w*|girament\w*\s+di\s+testa|"
    r"cefale\w*|emicrani\w*|nause\w*\s+acut"
    r")\b"
)

# Imaging / exam listing as the main content → not remota (→ esami).
_RX_IMAGING_TOKEN = re.compile(
    r"(?i)\b("
    r"rmn?|tac|tc\b|rx\b|risonanza(?:\s+magnetica)?|"
    r"ecograf\w*|eco\s+(?:addom|spalla|ginocchio|tendin)|"
    r"radiograf\w*|emg\b|elettromiograf\w*"
    r")\b"
)
_RX_IMAGING_LEAD = re.compile(
    r"(?i)^(?:[-•*]\s*)?"
    r"(?:(?:ha\s+(?:già\s+)?)?(?:eseguit[oa]|fatto|effettuat[oa])\s+)?"
    r"(?:una?\s+|delle?\s+)?"
    r"(?:rmn?|tac|tc|rx|risonanza(?:\s+magnetica)?|ecograf\w*|radiograf\w*)\b"
)
# Disease/surgery anchors that can keep a line even if imaging is mentioned.
_RX_DIAGNOSIS_OR_EVENT = re.compile(
    r"(?i)\b("
    r"frattur\w*|traum\w*|intervent\w*|operat\w*|protes\w*|chirurg\w*|"
    r"artroscop\w*|commozion\w*|ematoma|lussazion\w*|distors\w*|"
    r"diagnosticat\w*|diagnosi\s+di|coxartros\w*|tiroidectom\w*|"
    r"carcinom\w*|neoplas\w*|ernia\s+discale|patologia\s+discale|"
    r"fractur\w*|injur\w*|surger\w*|arthroplast\w*|prosthes\w*|"
    r"concussion|hematoma|haematoma|sprain|detachment"
    r")\b"
)

# Osteopathic / session reasoning outcomes → out of remota.
_RX_OSTEO_SESSION = re.compile(
    r"(?i)\b("
    r"risolt[oaie]\s+a\s+livello\s+osteopatic|"
    r"lavorando\s+su(?:l\w*)?\s+(?:stomaco|fegato|diaframma|viscer\w*)|"
    r"trattamento\s+osteopatic\w*.{0,40}risolt|"
    r"dopo\s+(?:la\s+)?(?:seduta|visita)\s+osteopatic|"
    r"in\s+seduta\s+(?:odierna|di\s+oggi)|"
    r"manovr\w*\s+osteopatic"
    r")\b"
)

# Objective / plan / hypothesis leakage.
_RX_OBJECTIVE_PLAN_HYP = re.compile(
    r"(?i)\b("
    r"all['\u2019]?esame|palpazion\w*|reperto\s+oggettiv|"
    r"\btart\b|disfunzione\s+somatic|"
    r"ipotesi\s+(?:di\s+)?lavoro|da\s+verificare|da\s+confermare|"
    r"monitorare\s+|rivalutare\s+|pianificare\s+|programma\s+terapeut"
    r")\b"
)

# Lifestyle / work / sport unless clearly pathological history.
_RX_LIFESTYLE = re.compile(
    r"(?i)\b("
    r"lavora\s+come|impiegat\w*|ufficio|smart\s*working|"
    r"pratica\s+(?:sport|palestra|corsa|nuoto)|"
    r"va\s+in\s+palestra|attivit[aà]\s+fisica\s+regolare|"
    r"hobby|tempo\s+libero"
    r")\b"
)

# Strong remota baggage (keep without needing extra remoteness cue).
# IT + EN catalog lemmas (corpus-general; prefer keep EN twin for taxonomy dedupe).
_RX_STRONG_REMOTA = re.compile(
    r"(?i)\b("
    r"frattur\w*|traum\w*|intervent\w*|operat\w*|protes\w*|chirurg\w*|"
    r"artroscop\w*|artroplast\w*|meniscectom\w*|commozion\w*|ematoma|"
    r"lussazion\w*|distors\w*|distacco\s+(?:tendin|epifis)|"
    r"coxartros\w*|tiroidectom\w*|carcinom\w*|neoplas\w*|linfom\w*|"
    r"asportazion\w*|miom\w*|fibrom(?:a|i|atosi)\w*|fibroid\w*|"
    r"diagnosticat\w*|diagnosi\s+di|pregress\w*|"
    r"allergi\w*|intolleranz\w*|"
    r"terapia\s+cronica|farmac\w*\s+cronic|"
    r"ipertension\w*|diabete|fibrillaz\w*|ipotiro\w*|"
    r"appendicectom\w*|colecistectom\w*|isterectom\w*|"
    r"ernia\s+(?:discale|inguinale)|protrusion\w*\s+cervical|"
    r"scafoide|epicondilit\w*|osgood|osteocondrit\w*|"
    r"bite|bruxism\w*|digrign\w*|capsulit\w*|nevrit\w*|neurit\w*|"
    r"sinusite\s+cronica|sperone|tendinit\w*|"
    # EN catalog / MMS condition twins (broad APR coverage)
    r"history\s+of|fractur\w*|injur\w*|surger\w*|surgeries|"
    r"arthroplast\w*|arthroscop\w*|prosthes\w*|tendon\w*|concussion|"
    r"hematoma|haematoma|sprain|nasal\s+bone|epiphys\w*|"
    r"protrus\w*|herniat\w*\s+disc|meniscectom\w*|"
    r"humerus|radius|ulna|scaphoid|"
    r"diabetes(?:\s+mellitus)?|hypertension|hypercholesterol\w*|"
    r"osteoarthritis|epicondylit\w*|metformin\w*|myom\w*|fibroid\w*"
    r")\b"
)

# Current / recent course → sintomi / anamnesi prossima.
_RX_CURRENT_COURSE = re.compile(
    r"(?i)\b("
    r"attualment[ei]|in\s+quest[oa]\s+period|"
    r"motivo\s+(?:del\s+)?(?:consulto|visita)|"
    r"da\s+(?:qualche|alcuni|poi)\s+(?:giorn|settiman|mes)\w*|"
    r"da\s+\d+\s+(?:giorn|settiman)\w*|"
    r"al\s+risveglio|peggiorat\w*\s+di\s+recente|"
    r"insorgenza\s+(?:recente|acuta)|"
    r"seduta\s+odierna|oggi\s+riferisce"
    r")\b"
)

_Dest = str  # keep | drop | sintomi | esami | prossima


@dataclass
class RemotaCleanDecision:
    action: str  # keep | drop | move
    dest: str = ""  # sintomi | esami | prossima | ""
    reason: str = ""


@dataclass
class RemotaCleanResult:
    kept: List[str] = field(default_factory=list)
    dropped: List[Tuple[str, str]] = field(default_factory=list)  # (text, reason)
    moved: List[Tuple[str, str, str]] = field(default_factory=list)  # (text, dest, reason)


def _norm(line: str) -> str:
    s = re.sub(r"\s+", " ", str(line or "").strip())
    s = re.sub(r"^[-•*]\s*", "", s).strip(" -•*;,.")
    return s


def has_remote_cue(text: str) -> bool:
    return bool(_RX_REMOTE_CUE.search(_norm(text)))


def is_imaging_only_remota(text: str) -> bool:
    """True when the item is an exam/imaging list, not a remota pathology fact."""
    s = _norm(text)
    if not s or not _RX_IMAGING_TOKEN.search(s):
        return False
    # Lead with imaging / "ha eseguito RM…" → esami.
    if _RX_IMAGING_LEAD.search(s):
        # Keep only if a strong disease/event is the primary claim *beyond* a colon finding.
        # "RM lombare: protrusione…" is still imaging-led → out of remota (lean).
        if re.match(r"(?i)^(?:rmn?|tac|tc|rx|risonanza)", s):
            return True
        if re.search(r"(?i)\b(?:ha\s+eseguit|ha\s+fatto|effettuat)\b", s):
            return True
        return True
    # Mentions imaging but is clearly a diagnosed/surgical event → not imaging-only.
    if _RX_DIAGNOSIS_OR_EVENT.search(s) and not _RX_IMAGING_LEAD.search(s):
        return False
    # Otherwise any bare imaging mention without disease framing → out.
    if not _RX_STRONG_REMOTA.search(s) and not has_remote_cue(s):
        return True
    return False


def classify_anamnesi_remota_item(text: str) -> RemotaCleanDecision:
    """
    Classify one remota/patologica/comorbidità candidate.

    In doubt → drop/move out of remota (lean section).
    """
    s = _norm(text)
    if not s or len(s) < 3:
        return RemotaCleanDecision("drop", reason="empty_or_short")

    # Orphan negation / thin APR stub — lean drop (keep «…, senza intervento» with subject).
    if re.match(
        r"(?i)^(?:(?:senza|nessun)\s+intervento|non\s+operat[oa])\.?$",
        s,
    ):
        return RemotaCleanDecision("drop", reason="orphan_negation_stub")

    # Bare surgery without anatomy/procedure («Ha subito un intervento»).
    try:
        from core.soap_extract_quality import _RX_APR_BARE_SURGERY

        if _RX_APR_BARE_SURGERY.match(s):
            return RemotaCleanDecision("drop", reason="bare_surgery_stub")
    except Exception:
        if re.match(
            r"(?i)^(?:ha\s+subito\s+(?:un\s+)?intervent[oi]"
            r"(?:\s+chirurgic\w*)?|intervent[oi](?:\s+chirurgic\w*)?)\.?$",
            s,
        ):
            return RemotaCleanDecision("drop", reason="bare_surgery_stub")

    # Vague unspecified fractures (844/153-class) — lean drop, no inventiva.
    # Live tip leak: «Fratture pregressa (non specificate)» (singular + parens).
    if re.match(
        r"(?i)^frattur[ae]\s+pregress[aei]?\s*"
        r"[\(\[]?\s*(?:non\s+(?:meglio\s+)?)?specificat\w*\s*[\)\]]?\.?$",
        s,
    ) or re.match(
        r"(?i)^frattur[ae]\s*"
        r"[\(\[]?\s*(?:non\s+(?:meglio\s+)?)?specificat\w*\s*[\)\]]?\.?$",
        s,
    ) or re.match(
        r"(?i)^frattur[ae]\s+pregress[aei]?\s*"
        r"(?:senza\s+(?:sede|localizzazion\w*|distretto)|"
        r"di\s+sede\s+(?:non\s+)?specificat\w*)\.?$",
        s,
    ):
        return RemotaCleanDecision("drop", reason="vague_unspecified_fracture")

    if _RX_OSTEO_SESSION.search(s):
        # Out of remota entirely (not a past pathology fact; not a current symptom).
        return RemotaCleanDecision("drop", reason="osteopathic_session_outcome")

    if _RX_OBJECTIVE_PLAN_HYP.search(s):
        return RemotaCleanDecision("drop", reason="objective_plan_or_hypothesis")

    if is_imaging_only_remota(s):
        return RemotaCleanDecision("move", dest="esami", reason="imaging_or_exam_only")

    if _RX_LIFESTYLE.search(s) and not _RX_STRONG_REMOTA.search(s) and not has_remote_cue(s):
        return RemotaCleanDecision("drop", reason="lifestyle_not_pathology")

    # Episodic symptoms (vertigo…): keep only with explicit remoteness.
    # Drop-only (no append into descrizione_sintomi — avoids polluting S prose).
    if _RX_EPISODIC_NEED_REMOTE.search(s):
        if has_remote_cue(s):
            return RemotaCleanDecision("keep", reason="episodic_with_remote_cue")
        return RemotaCleanDecision(
            "drop", reason="episodic_without_remote_cue"
        )

    if _RX_CURRENT_COURSE.search(s) and not has_remote_cue(s) and not _RX_STRONG_REMOTA.search(
        s
    ):
        return RemotaCleanDecision(
            "drop", reason="current_or_recent_course"
        )

    if _RX_STRONG_REMOTA.search(s) or has_remote_cue(s):
        return RemotaCleanDecision("keep", reason="remote_baggage")

    # EN catalog condition (APR IT↔EN twin) — keep so taxonomy dedupe can prefer it.
    try:
        from core.codici_coerenza_clinica import apr_line_is_en_catalog

        if apr_line_is_en_catalog(s):
            return RemotaCleanDecision("keep", reason="en_catalog_condition")
    except Exception:
        pass

    # Comorbidità / farmaci cronici already framed.
    if re.search(
        r"(?i)\b(?:comorbidit|terapia\s+cronic|in\s+terapia\s+con|assume\s+\w+)\b",
        s,
    ):
        return RemotaCleanDecision("keep", reason="chronic_meds_or_comorbidity")

    # Lean default: do not keep ambiguous items in remota.
    return RemotaCleanDecision("drop", reason="doubt_lean_drop")


def clean_anamnesi_remota_items(
    items: Sequence[str],
    *,
    log_audit: bool = True,
) -> RemotaCleanResult:
    """Filter a list of remota items; does not rewrite kept prose."""
    result = RemotaCleanResult()
    for raw in items or []:
        original = str(raw or "").strip()
        if not original:
            continue
        core = _norm(original)
        dec = classify_anamnesi_remota_item(core)
        if dec.action == "keep":
            # Preserve original bullet/prose shape (no rewrite).
            result.kept.append(original)
        elif dec.action == "move":
            result.moved.append((original, dec.dest or "out", dec.reason))
        else:
            result.dropped.append((original, dec.reason))
    if log_audit and (result.dropped or result.moved):
        for text, reason in result.dropped:
            logger.info(
                "anamnesi_remota_cleaner drop reason=%s text=%s",
                reason,
                text[:180],
            )
        for text, dest, reason in result.moved:
            logger.info(
                "anamnesi_remota_cleaner move dest=%s reason=%s text=%s",
                dest,
                reason,
                text[:180],
            )
    return result


def clean_storia_clinica_apr_text(
    storia: str,
    *,
    log_audit: bool = True,
) -> Tuple[str, RemotaCleanResult]:
    """
    Clean bullet/prose ``storia_clinica`` APR block.

    Headers (Anamnesi patologica… / Comorbidità…) are preserved.
    Moved/dropped items are removed from remota; caller may rehome moves.
    """
    raw = str(storia or "").replace("\r\n", "\n")
    if not raw.strip():
        return raw, RemotaCleanResult()

    header_re = re.compile(
        r"(?i)^(?:#{1,3}\s*)?(?:anamnesi\s+patologica|comorbidit|"
        r"anamnesi\s+remota|storia\s+clinica)\b"
    )
    result = RemotaCleanResult()
    out_lines: List[str] = []

    for line in raw.split("\n"):
        stripped = line.strip()
        if not stripped:
            out_lines.append("")
            continue
        if header_re.search(stripped) and not re.match(r"^[-•*]\s+", stripped):
            out_lines.append(stripped)
            continue
        was_bullet = bool(re.match(r"^[-•*]\s+", stripped))
        core = re.sub(r"^[-•*]\s*", "", stripped).strip()
        dec = classify_anamnesi_remota_item(core)
        if dec.action == "keep":
            out_lines.append(f"- {_norm(core)}" if was_bullet else stripped)
            result.kept.append(stripped)
        elif dec.action == "move":
            result.moved.append((stripped, dec.dest or "out", dec.reason))
        else:
            result.dropped.append((stripped, dec.reason))

    if log_audit and (result.dropped or result.moved):
        for text, reason in result.dropped:
            logger.info(
                "anamnesi_remota_cleaner drop reason=%s text=%s",
                reason,
                text[:180],
            )
        for text, dest, reason in result.moved:
            logger.info(
                "anamnesi_remota_cleaner move dest=%s reason=%s text=%s",
                dest,
                reason,
                text[:180],
            )

    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    return text, result


def apply_moves_to_soap(
    soap: Dict[str, Any],
    result: RemotaCleanResult,
) -> None:
    """Rehome moved items into dedicated fields when possible.

    Drop-only for sintomi/prossima: never append into ``descrizione_sintomi``
    (keeps Sintomi riferiti readable; remota lean filter still removes them).
    Imaging moves may land in esami_* when those keys exist.
    """
    if not isinstance(soap, dict) or not result.moved:
        return
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return

    def _append_blob(key: str, text: str) -> None:
        core = _norm(text)
        if not core:
            return
        cur = str(sub.get(key) or "").replace("\r\n", "\n")
        if core.lower() in cur.lower():
            return
        bullet = f"- {core}"
        sub[key] = (cur.rstrip() + "\n" + bullet).strip() if cur.strip() else bullet

    for text, dest, _reason in result.moved:
        if dest == "esami":
            # Prefer dedicated esami field; else leave dropped from remota only.
            if "esami_referti" in sub or "esami_indagini" in sub:
                key = "esami_referti" if "esami_referti" in sub else "esami_indagini"
                _append_blob(key, text)
            else:
                pass
        elif dest in ("sintomi", "prossima"):
            # Policy: drop-only — do not pollute S prose.
            pass


def apply_moves_to_estratto(
    estr: Dict[str, Any],
    result: RemotaCleanResult,
) -> None:
    if not isinstance(estr, dict) or not result.moved:
        return

    def _append(key: str, text: str) -> None:
        core = _norm(text)
        if not core:
            return
        bucket = estr.setdefault(key, [])
        if not isinstance(bucket, list):
            return
        low = {re.sub(r"\s+", " ", str(x).lower())[:160] for x in bucket}
        if re.sub(r"\s+", " ", core.lower())[:160] in low:
            return
        bucket.append(core)

    for text, dest, _reason in result.moved:
        if dest == "esami":
            _append("esami_referti_citati", text)
        elif dest in ("sintomi", "prossima"):
            # Drop-only: leave out of remota without appending into sintomi lists.
            pass


def clean_anamnesi_remota_on_soap(
    soap: Dict[str, Any],
    *,
    log_audit: bool = True,
) -> int:
    """Clean ``subjective.storia_clinica`` remota; return 1 if changed."""
    if not isinstance(soap, dict):
        return 0
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return 0
    if sub.get("storia_clinica_operatore"):
        return 0
    sc = str(sub.get("storia_clinica") or "")
    if not sc.strip():
        return 0
    new_sc, result = clean_storia_clinica_apr_text(sc, log_audit=log_audit)
    if new_sc != sc:
        sub["storia_clinica"] = new_sc
        apply_moves_to_soap(soap, result)
        return 1
    if result.moved:
        apply_moves_to_soap(soap, result)
    return 0


def clean_anamnesi_remota_on_estratto(
    estr: Dict[str, Any],
    *,
    log_audit: bool = True,
) -> int:
    """Clean Step1 ``anamnesi_patologica_remota`` list; return n removed/moved."""
    if not isinstance(estr, dict):
        return 0
    key = "anamnesi_patologica_remota"
    raw = [str(x).strip() for x in (estr.get(key) or []) if str(x).strip()]
    if not raw:
        return 0
    result = clean_anamnesi_remota_items(raw, log_audit=log_audit)
    n = len(raw) - len(result.kept)
    estr[key] = [_norm(x) for x in result.kept]
    apply_moves_to_estratto(estr, result)
    return max(0, n)


def should_keep_in_anamnesi_remota(text: str) -> bool:
    """True only when the item is clear remota baggage (lean gate)."""
    return classify_anamnesi_remota_item(text).action == "keep"
