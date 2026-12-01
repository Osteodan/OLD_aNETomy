# -*- coding: utf-8 -*-
"""
Grezzo DX/SX/bilaterale checklist for Objective (O) — Motivo #76 analogue.

Corpus-general only: inventory from grezzo → first-pass prompt block + post-B
gap-fill on O fields. Never invents laterality; never flips bilaterale→unilateral.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Domain → lemma regex for O laterality inventory (extends S inventory with
# exam-side anatomy: mascella/mandibola, scapola, gamba/braccio).
_O_LAT_DOMAIN_RX: Dict[str, str] = {
    "cervicale": r"(?i)\b(?:collo|cervical\w*)\b",
    "lombare": r"(?i)\b(?:lomb\w*|schiena)\b",
    "spalla": r"(?i)\bspall\w*",
    "scapola": r"(?i)\bscapol\w*",
    "ginocchio": r"(?i)\bginocchi\w*",
    "anca": r"(?i)\banca\b",
    "piede": r"(?i)\b(?:piede|piedi|alluc\w*)\b",
    "mano": r"(?i)\bman[oi]\b",
    "gomito": r"(?i)\bgomit\w*",
    "polso": r"(?i)\bpolsi?\b",
    "caviglia": r"(?i)\bcavigli\w*",
    "gamba": r"(?i)\bgamb[ae]\b",
    "braccio": r"(?i)\bbracc\w*",
    "mascella": r"(?i)\b(?:mascell\w*|mandibol\w*|atm)\b",
}

_O_LAT_LABELS: Dict[str, str] = {
    "cervicale": "Cervicale",
    "lombare": "Lombare",
    "spalla": "Spalla",
    "scapola": "Scapola",
    "ginocchio": "Ginocchio",
    "anca": "Anca",
    "piede": "Piede",
    "mano": "Mano",
    "gomito": "Gomito",
    "polso": "Polso",
    "caviglia": "Caviglia",
    "gamba": "Gamba",
    "braccio": "Braccio",
    "mascella": "Mascella/ATM",
}

_RX_EXAM_CTX = re.compile(
    r"(?i)\b(?:obiettiv\w*|esame|palpaz|rigid|morfolog|compressiv|"
    r"dolorabilit|limitazion|rom\b|cluster|repert|"
    r"asimmetr|deviazion|svirgol|iperton|contrattur|"
    r"mobilità|mobilita|test\b|manovr|libera|libere|buon[ea]|"
    r"doloros\w*|pi[uù]\s+alt|meno\s+mobil|all['\u2019]esame)\b"
)
_RX_APR_CTX = re.compile(
    r"(?i)\b(?:anamnesi|intervent\w*|operat\w*|chirurg|protesi|"
    r"ricostruzion|meniscectom|frattur\w*|trauma\w*|anamnesi)\b"
)
_RX_LAT_ANY = re.compile(
    r"(?i)\b(?:destr[oaie]|sinistr[oaie]|dx|sx|bilateral\w*|entramb\w*|ambedue)\b"
)
_RX_UNILAT = re.compile(r"(?i)\b(?P<s>destr[oaie]|sinistr[oaie]|dx|sx)\b")
_RX_BILAT = re.compile(r"(?i)\b(?:bilateral\w*|entramb\w*|ambedue)\b")

_O_TEXT_KEYS = (
    "segni_clinici",
    "limitazioni_funzionali",
    "osservazioni_esame",
    "note_esame",
    "fattori_rischio",
)


def _norm_lato(tok: str) -> str:
    t = str(tok or "").lower().strip()
    if t.startswith("destr") or t in ("dx",):
        return "destra"
    if t.startswith("sinistr") or t in ("sx", "sn"):
        return "sinistra"
    if t.startswith("bilater") or t.startswith("entramb") or t == "ambedue":
        return "bilaterale"
    return ""


def _agg_lato(domain: str, lato: str) -> str:
    """Feminine/masculine adjective for Italian anatomy labels."""
    want_l = lato == "sinistra"
    fem = domain in (
        "cervicale",
        "spalla",
        "scapola",
        "anca",
        "mano",
        "caviglia",
        "gamba",
        "mascella",
    )
    if lato == "bilaterale":
        return "bilaterale"
    if fem:
        return "sinistra" if want_l else "destra"
    return "sinistro" if want_l else "destro"


def _window_side(tr: str, m: re.Match, *, window: int = 48) -> str:
    a = max(0, m.start() - window)
    b = min(len(tr), m.end() + window)
    win = tr[a:b]
    if _RX_BILAT.search(win):
        return "bilaterale"
    hits = []
    for lm in _RX_UNILAT.finditer(win):
        lat = _norm_lato(lm.group("s") or "")
        if lat in ("destra", "sinistra"):
            hits.append(lat)
    if not hits:
        return ""
    if "destra" in hits and "sinistra" in hits:
        # Explicit both sides without bilaterale word → bilaterale
        if re.search(r"(?i)\b(?:e|ed)\b", win):
            return "bilaterale"
        return ""
    return hits[0]


def _match_is_exam_context(tr: str, m: re.Match) -> bool:
    # Tight window owns APR vs exam near the lemma (avoid next-section spill:
    # «ginocchio destro … Obiettivo:» must stay APR).
    tight = tr[max(0, m.start() - 56) : min(len(tr), m.end() + 40)]
    if _RX_APR_CTX.search(tight):
        return False
    loc = tr[max(0, m.start() - 80) : min(len(tr), m.end() + 80)]
    if _RX_EXAM_CTX.search(loc):
        return True
    # Accept lemma after an «obiettivo»/esame block opener earlier in grezzo.
    head = tr[: m.start()]
    if re.search(r"(?i)\bobiettiv", head[-400:] if len(head) > 400 else head):
        return True
    return False


def inventario_laterality_o_da_grezzo(
    grezzo: str,
    *,
    window: int = 48,
    exam_only: bool = True,
) -> List[Dict[str, str]]:
    """
    Deterministic grezzo → [{domain, lato, label}] for O.

    ``lato`` ∈ {destra, sinistra, bilaterale}. Corpus-general; no colloquio hacks.
    When ``exam_only``, prefer hits in exam/obiettivo context (skip pure APR).
    """
    tr = re.sub(r"\s+", " ", str(grezzo or "")).strip()
    if len(tr) < 40:
        return []

    # Prefer S inventory helpers when available (unilateral + bilaterale).
    try:
        from core.s_clinical_inventory import (
            grezzo_attesta_bilaterale_lemma,
            lato_dominio_unilaterale_da_grezzo,
        )
    except Exception:
        grezzo_attesta_bilaterale_lemma = None  # type: ignore
        lato_dominio_unilaterale_da_grezzo = None  # type: ignore

    out: List[Dict[str, str]] = []
    seen: set = set()
    for domain, rx in _O_LAT_DOMAIN_RX.items():
        lato = ""
        # Bilaterale first (explicit)
        if grezzo_attesta_bilaterale_lemma is not None:
            try:
                if grezzo_attesta_bilaterale_lemma(tr, rx, window=window):
                    lato = "bilaterale"
            except Exception:
                pass
        if not lato and lato_dominio_unilaterale_da_grezzo is not None and domain in (
            "cervicale",
            "lombare",
            "spalla",
            "ginocchio",
            "piede",
            "mano",
            "anca",
        ):
            try:
                lato = lato_dominio_unilaterale_da_grezzo(tr, domain, window=window) or ""
            except Exception:
                lato = ""
        if not lato:
            # Local scan (covers mascella/scapola/gamba/braccio + fallback)
            sides: List[str] = []
            for m in re.finditer(rx, tr, flags=re.I):
                if exam_only and not _match_is_exam_context(tr, m):
                    # Still allow tight lemma+lato if not clearly APR-only
                    loc = tr[max(0, m.start() - 40) : min(len(tr), m.end() + 40)]
                    if _RX_APR_CTX.search(loc):
                        continue
                side = _window_side(tr, m, window=window)
                if side:
                    sides.append(side)
            if "bilaterale" in sides:
                lato = "bilaterale"
            elif sides:
                if all(s == sides[0] for s in sides):
                    lato = sides[0]
                elif "destra" in sides and "sinistra" in sides:
                    lato = "bilaterale"
        if not lato:
            continue
        if exam_only:
            # Drop APR-only (e.g. ginocchio destro meniscectomia) unless also
            # attested in exam context.
            has_exam = False
            for m in re.finditer(rx, tr, flags=re.I):
                if _match_is_exam_context(tr, m) and _window_side(tr, m, window=window):
                    has_exam = True
                    break
            if not has_exam:
                # Allow bilaterale/unilateral from inventory helpers only when
                # lemma appears near exam cue somewhere.
                for m in re.finditer(rx, tr, flags=re.I):
                    if _match_is_exam_context(tr, m):
                        has_exam = True
                        break
            if not has_exam:
                continue
        key = f"{domain}:{lato}"
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "domain": domain,
                "lato": lato,
                "label": _O_LAT_LABELS.get(domain, domain.capitalize()),
            }
        )
    return out


def build_o_laterality_checklist_prompt_block(grezzo: str) -> str:
    """First-pass prompt block: grezzo DX/SX/bilaterale checklist for O."""
    items = inventario_laterality_o_da_grezzo(grezzo, exam_only=True)
    if not items:
        return ""
    labels = []
    for it in items[:12]:
        lab = it["label"]
        lato = it["lato"]
        if lato == "bilaterale":
            labels.append(f"{lab} bilaterale")
        else:
            labels.append(f"{lab} {_agg_lato(it['domain'], lato)}")
    joined = ", ".join(labels)
    return (
        "\nChecklist lateralità O attestata nel trascritto "
        "(DX/SX/bilaterale — preservala sui distretti/reperti d'esame corrispondenti; "
        "non inventare; non convertire bilaterale in unilaterale; "
        f"non omettere se il reperto è in Objective): {joined}.\n"
    )


def _o_blob(obj: Dict[str, Any]) -> str:
    parts: List[str] = []
    for key in _O_TEXT_KEYS:
        raw = obj.get(key)
        if isinstance(raw, str) and raw.strip():
            parts.append(raw)
        elif isinstance(raw, list):
            parts.extend(str(x) for x in raw if str(x or "").strip())
    return "\n".join(parts)


def _domain_present_in_text(text: str, domain: str) -> bool:
    rx = _O_LAT_DOMAIN_RX.get(domain)
    if not rx:
        return False
    return bool(re.search(rx, text or ""))


def _domain_has_lato_in_text(text: str, domain: str, lato: str) -> bool:
    """True if domain lemma appears near the expected laterality marker."""
    rx = _O_LAT_DOMAIN_RX.get(domain)
    if not rx or not text:
        return False
    want = _norm_lato(lato)
    for m in re.finditer(rx, text, flags=re.I):
        win = text[max(0, m.start() - 36) : min(len(text), m.end() + 36)]
        if want == "bilaterale":
            if _RX_BILAT.search(win):
                return True
        else:
            for lm in _RX_UNILAT.finditer(win):
                if _norm_lato(lm.group("s") or "") == want:
                    return True
    return False


def _inject_lato_on_lemma(text: str, domain: str, lato: str) -> Tuple[str, bool]:
    """Attach adjective to first domain lemma lacking laterality nearby."""
    rx = _O_LAT_DOMAIN_RX.get(domain)
    if not rx or not text:
        return text, False
    want = _norm_lato(lato)
    if not want:
        return text, False
    adj = _agg_lato(domain, want)

    def _repl(m: re.Match) -> str:
        start, end = m.start(), m.end()
        win = text[max(0, start - 24) : min(len(text), end + 24)]
        if want == "bilaterale" and _RX_BILAT.search(win):
            return m.group(0)
        if want != "bilaterale":
            for lm in _RX_UNILAT.finditer(win):
                if _norm_lato(lm.group("s") or "") == want:
                    return m.group(0)
                # Discordant unilateral already present — do not flip.
                if _norm_lato(lm.group("s") or "") in ("destra", "sinistra"):
                    return m.group(0)
        lemma = m.group(0)
        # Avoid double attach if next token is already a side word.
        after = text[end : min(len(text), end + 16)]
        if re.match(r"(?i)\s*(?:destr|sinistr|dx|sx|bilater)", after):
            return lemma
        return f"{lemma} {adj}"

    new, n = re.subn(rx, _repl, text, count=1, flags=re.I)
    return new, bool(n) and new != text


def _minimal_exam_line(domain: str, lato: str) -> str:
    lab = _O_LAT_LABELS.get(domain, domain.capitalize())
    adj = _agg_lato(domain, lato)
    if lato == "bilaterale":
        return f"{lab} bilaterale: reperto all'esame."
    return f"{lab} {adj}: reperto all'esame."


def gap_fill_o_laterality_da_grezzo(
    soap: Optional[Dict[str, Any]],
    grezzo: str = "",
) -> Dict[str, Any]:
    """
    Post-B / post-enrich net: attach grezzo-attested DX/SX/bilaterale onto O.

    - Inject lato on existing district mentions missing side.
    - Append minimal exam line for checklist items wholly absent from O
      (exam-context only).
    Sets ``_o_laterality_anchored`` / ``_o_laterality_gapfilled`` when changed.
    """
    out = soap if isinstance(soap, dict) else {}
    g = str(
        grezzo
        or out.get("_trascrizione_riferimento")
        or ""
    ).strip()
    if len(g) < 40:
        return out
    items = inventario_laterality_o_da_grezzo(g, exam_only=True)
    if not items:
        return out

    obj = (
        dict(out.get("objective") or {})
        if isinstance(out.get("objective"), dict)
        else {}
    )
    if not obj:
        return out

    blob0 = _o_blob(obj)
    changed = False
    filled: List[str] = []

    # 1) Inject onto existing mentions
    for key in _O_TEXT_KEYS:
        raw = obj.get(key)
        if isinstance(raw, str) and raw.strip():
            s = raw
            for it in items:
                dom, lato = it["domain"], it["lato"]
                if not _domain_present_in_text(s, dom):
                    continue
                if _domain_has_lato_in_text(s, dom, lato):
                    continue
                s2, ok = _inject_lato_on_lemma(s, dom, lato)
                if ok:
                    s = s2
                    changed = True
                    filled.append(f"{dom}:{lato}:inject:{key}")
            if s != raw:
                obj[key] = s
        elif isinstance(raw, list) and raw:
            new_list: List[Any] = []
            list_changed = False
            for x in raw:
                if not isinstance(x, str) or not x.strip():
                    new_list.append(x)
                    continue
                s = x
                for it in items:
                    dom, lato = it["domain"], it["lato"]
                    if not _domain_present_in_text(s, dom):
                        continue
                    if _domain_has_lato_in_text(s, dom, lato):
                        continue
                    s2, ok = _inject_lato_on_lemma(s, dom, lato)
                    if ok:
                        s = s2
                        changed = True
                        list_changed = True
                        filled.append(f"{dom}:{lato}:inject:{key}")
                new_list.append(s)
            if list_changed:
                obj[key] = new_list

    # 2) Append missing exam-attested districts (Motivo-style gap-fill)
    blob = _o_blob(obj)
    missing_lines: List[str] = []
    for it in items:
        dom, lato = it["domain"], it["lato"]
        if _domain_present_in_text(blob, dom) and _domain_has_lato_in_text(
            blob, dom, lato
        ):
            continue
        if _domain_present_in_text(blob, dom):
            # Present but inject failed (e.g. discordant) — skip append
            continue
        missing_lines.append(_minimal_exam_line(dom, lato))
        filled.append(f"{dom}:{lato}:append")
    if missing_lines:
        # Prefer osservazioni_esame list; else append to segni_clinici string.
        oss = obj.get("osservazioni_esame")
        if isinstance(oss, list):
            obj["osservazioni_esame"] = list(oss) + missing_lines
            changed = True
        elif isinstance(oss, str):
            extra = " ".join(missing_lines)
            obj["osservazioni_esame"] = (oss.strip() + " " + extra).strip()
            changed = True
        else:
            segni = obj.get("segni_clinici")
            if isinstance(segni, list):
                obj["segni_clinici"] = list(segni) + missing_lines
                changed = True
            elif isinstance(segni, str):
                extra = " ".join(missing_lines)
                obj["segni_clinici"] = (segni.strip() + "\n" + extra).strip()
                changed = True
            else:
                obj["osservazioni_esame"] = missing_lines
                changed = True

    if changed:
        out["objective"] = obj
        out["_o_laterality_anchored"] = True
        out["_o_laterality_gapfilled"] = True
        out["_o_laterality_gapfill_items"] = filled[:20]
        # Sanity: blob should now show laterality text for smoke gates
        if not _RX_LAT_ANY.search(_o_blob(obj)):
            # Extremely defensive — should not happen if we appended
            logger.debug("o laterality gap-fill changed but no lat marker in blob")
    return out
