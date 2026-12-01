# -*- coding: utf-8 -*-
"""
Revisore/normalizzatore prosa SOAP (deterministico, corpus-wide, no LLM).

Gira sul path comune post-motori (ogni colloquio): dedupe clausole O,
ripara bullet spezzati mid-frase, toglie doppio naming distretto
(«Ginocchio: Al ginocchio, …» / «Cervicale: la cervicale …»).

Non inventa fatti clinici; non mashuppa APR distinti; non accorcia S
multi-dominio (solo collassa near-dup frasi e spezzature accidentali).
"""

from __future__ import annotations

import copy
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Etichetta «Distretto:» + corpo
_RX_LABELED = re.compile(
    r"^(?P<label>[A-Za-zÀ-ÿ][\wÀ-ÿ /&]{1,48})\s*:\s*(?P<body>.+)$",
    re.DOTALL,
)
_RX_BULLET = re.compile(r"^[-•*]\s+")

# Stem anatomici → varianti corpo tipiche (label / «al X» / «a livello X»)
_DISTRETTO_STEMS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("ginocchio", ("ginocchio", "ginocchia")),
    ("cervicale", ("cervicale", "cervice", "collo")),
    ("spalla", ("spalla", "spalle")),
    ("lombare", ("lombare", "lombi", "schiena")),
    ("dorsale", ("dorsale", "dorso")),
    ("piede", ("piede", "piedi")),
    ("caviglia", ("caviglia", "caviglie")),
    ("anca", ("anca", "anche")),
    ("gomito", ("gomito", "gomiti")),
    ("polso", ("polso", "polsi")),
    ("mano", ("mano", "mani")),
    ("sacro", ("sacro", "bacino")),
    ("atm", ("atm", "mandibola", "mandibolare", "bocca")),
    ("trigemino", ("trigemino", "mandibola")),
    ("arto superiore", ("arto superiore", "braccio", "braccia")),
    ("arto inferiore", ("arto inferiore", "gamba", "gambe")),
)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _strip_bullet(line: str) -> Tuple[bool, str]:
    raw = str(line or "").rstrip()
    m = _RX_BULLET.match(raw.lstrip())
    if m:
        # preserva indent solo se presente a sinistra del bullet
        return True, raw.lstrip()[m.end() :].strip()
    return False, raw.strip()


def _format_bullet(was_bullet: bool, body: str) -> str:
    t = _norm_ws(body)
    if not t:
        return ""
    return f"- {t}" if was_bullet else t


def strip_distretto_doppio_naming(line: str) -> str:
    """
    «Ginocchio: Al ginocchio, valgismo…» → «Ginocchio: valgismo…»
    «Cervicale: la cervicale presenta…» → «Cervicale: presenta…»
    «Lombare: a livello lombare, …» → «Lombare: …»

    Corpus-general: qualsiasi distretto noto; non inventa contenuto.
    """
    was_b, core = _strip_bullet(line)
    if not core:
        return ""
    m = _RX_LABELED.match(core)
    if not m:
        return _format_bullet(was_b, core)
    label = m.group("label").strip()
    body = _norm_ws(m.group("body"))
    if not body:
        return _format_bullet(was_b, f"{label}:")

    label_key = label.lower().strip()
    # stem dal label (prima parola significativa / match tabella)
    stem = ""
    variants: Tuple[str, ...] = ()
    for key, vars_ in _DISTRETTO_STEMS:
        if key in label_key or label_key.startswith(key) or key.startswith(label_key):
            stem = key
            variants = vars_
            break
    if not stem:
        # fallback: prima token del label
        tok = re.split(r"[\s/]+", label_key)[0]
        if len(tok) >= 3:
            stem = tok
            variants = (tok,)

    if stem and variants:
        alt = "|".join(re.escape(v) for v in variants)
        # Prefissi tipici subito dopo «Label:»
        rx = re.compile(
            rf"(?i)^(?:"
            rf"(?:al|alla|allo|ai|alle|del|della|dello|dei|degli|delle|"
            rf"il|la|lo|i|le|un|una|l['\u2019])\s+(?:{alt})\b|"
            rf"a\s+livello\s+(?:{alt})\w*\b|"
            rf"(?:{alt})\b"
            rf")\s*[,:;]?\s*"
        )
        new_body = rx.sub("", body, count=1).strip(" ,;:")
        # Evita lasciare corpo che riparte con virgola / «e »
        new_body = re.sub(r"(?i)^(?:e|ed)\s+", "", new_body).strip(" ,;:")
        if new_body and len(new_body) >= 3:
            body = new_body
            if body[0].islower():
                body = body[0].upper() + body[1:]

    out = f"{label}: {body}" if body else f"{label}:"
    return _format_bullet(was_b, out)


_RX_COLLAPSE_CLAUSOLE = re.compile(
    r"(?i)\b((?:[\w'’àèéìòù]+\s+){2,6}[\w'’àèéìòù]+)\b"
    r"(.{0,80}?)"
    r"(?:,\s*|\s+)(?:con|e|ed)\s+\1\b"
)
_RX_COLLAPSE_DUP_BREVE = re.compile(
    r"(?i)\b(.{12,80}?)([,;]\s*|\s+e\s+|\s+con\s+)(\1)\b"
)
_RX_COLLAPSE_FRASI = re.compile(
    r"(?i)(\b([^.!?]{12,}[.!?])\s*)(\2\s*)+"
)

# Oltre questa soglia le regex anti-duplicati hanno costo quadratico+ e possono
# bloccare il worker per minuti (bug 2026-11-30: salvataggio seduta piantava il gate).
_COLLAPSE_MAX_CHUNK = 4000
_COLLAPSE_MAX_SECONDS = 2.0


def _collapse_clausole_core(t: str, t0: float) -> str:
    prev = None
    for _ in range(3):
        if t == prev:
            break
        if time.monotonic() - t0 > _COLLAPSE_MAX_SECONDS:
            break  # meglio un testo non collassato che un servizio bloccato
        prev = t
        t = _RX_COLLAPSE_CLAUSOLE.sub(r"\1\2", t)
        t = _RX_COLLAPSE_DUP_BREVE.sub(r"\1", t)
        t = _RX_COLLAPSE_FRASI.sub(r"\1", t)
        t = _norm_ws(t)
    return t


def collapse_clausole_ripetute_inline(text: str) -> str:
    """Collassa clausole near-dup nello stesso periodo («… piedi … con … piedi»)."""
    t = _norm_ws(text)
    if not t or len(t) < 24:
        return t
    t0 = time.monotonic()
    if len(t) <= _COLLAPSE_MAX_CHUNK:
        t = _collapse_clausole_core(t, t0)
    else:
        # Input grande: blocchi per frase (costo ~lineare). Un blocco senza
        # terminatori oltre soglia passa invariato: niente collasso, niente blocco.
        periodi = re.split(r"(?<=[.!?])\s+", t)
        chunks, cur = [], ""
        for q in periodi:
            if cur and len(cur) + len(q) + 1 > _COLLAPSE_MAX_CHUNK:
                chunks.append(cur)
                cur = q
            else:
                cur = f"{cur} {q}".strip()
        if cur:
            chunks.append(cur)
        t = _norm_ws(" ".join(
            c if len(c) > _COLLAPSE_MAX_CHUNK else _collapse_clausole_core(c, t0)
            for c in chunks
        ))
    # Punteggiatura orfana dopo collasso
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*\.", ".", t)
    t = re.sub(r"\s{2,}", " ", t)
    return t.strip(" ,;")


def _paren_balance(s: str) -> int:
    return s.count("(") - s.count(")")


def _e_coda_spezzata(prev: str) -> bool:
    """True se ``prev`` sembra interrotto mid-thought (parentesi / prep / es)."""
    t = _norm_ws(prev)
    if not t:
        return False
    if _paren_balance(t) > 0:
        return True
    if re.search(r"(?i)\(\s*es\.?\s*$", t):
        return True
    if re.search(
        r"(?i)(?:^|[\s,;:])(?:con|di|da|su|per|tra|fra|a|in|e|o|es\.?)\s*$",
        t,
    ):
        return True
    if t.endswith((",", ";", ":", "—", "-")):
        return True
    # Aperto tipico senza chiusura di frase
    if not t.endswith((".", "!", "?", ")")) and re.search(
        r"(?i)\b(?:es|ecc|cfr)\.?\s*$", t
    ):
        return True
    return False


def _e_coda_continuazione(nxt: str) -> bool:
    """True se ``nxt`` sembra coda del bullet precedente (non fatto nuovo)."""
    t = _norm_ws(nxt)
    if not t:
        return False
    # Chiusura parentesi / minuscolo / solo coda
    if t.startswith(")"):
        return True
    if _paren_balance(t) < 0:
        return True
    if t[0].islower():
        return True
    # «Lavare i piatti)» / «es. lavare…»
    if re.match(r"(?i)^(?:es\.?\s+)?[a-zàèéìòù]", t) and ")" in t:
        return True
    if re.match(r"(?i)^(?:lavare|camminare|salire|scendere|piegare|sollevare)\b", t):
        # Solo se breve e senza nuovo starter clinico capitalizzato lungo
        if len(t) < 80 and not _RX_LABELED.match(t):
            return True
    return False


def _join_coda(prev: str, nxt: str) -> str:
    a = _norm_ws(prev)
    b = _norm_ws(nxt)
    # «(es» + «Lavare i piatti)» → «(es. lavare i piatti)»
    if re.search(r"(?i)\(\s*es\.?\s*$", a):
        a = re.sub(r"(?i)\(\s*es\.?\s*$", "(es.", a)
        b = b[0].lower() + b[1:] if b and b[0].isupper() else b
        if not a.endswith((" ", ".")):
            # già "(es."
            pass
        if a.endswith("(es."):
            return _norm_ws(f"{a} {b}")
    if a.endswith("(") or re.search(r"\(\s*$", a):
        b = b[0].lower() + b[1:] if b and b[0].isupper() else b
        return _norm_ws(f"{a}{b}" if a.endswith("(") else f"{a} {b}")
    if a.endswith((",", ";", ":")):
        b = b[0].lower() + b[1:] if b and b[0].isupper() else b
        return _norm_ws(f"{a} {b}")
    # prep dangling
    if re.search(r"(?i)\b(?:con|di|da|su|per|a|in|e|o)\s*$", a):
        b = b[0].lower() + b[1:] if b and b[0].isupper() else b
        return _norm_ws(f"{a} {b}")
    return _norm_ws(f"{a} {b}")


def ripara_bullet_spezzati(text: str) -> str:
    """
    Unisce bullet spezzati mid-frase in un solo punto continuo.

    Es. «- Posizioni … (es» + «- Lavare i piatti)» → un bullet.
    Non mashuppa fatti atomici distinti (Vestizione / Ansia restano separati).
    """
    raw = str(text or "").replace("\r\n", "\n")
    if not raw.strip():
        return raw

    lines = raw.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            out.append(line)
            i += 1
            continue
        was_b, core = _strip_bullet(line)
        # Solo liste puntate (o righe che già erano bullet nel blocco)
        if not was_b and not (out and _RX_BULLET.match((out[-1] or "").lstrip())):
            # Prosa libera: applica solo strip naming se etichettata
            out.append(strip_distretto_doppio_naming(line) if ":" in line else line)
            i += 1
            continue

        cur_b, cur = was_b, core
        j = i + 1
        while j < len(lines):
            nxt_raw = lines[j]
            if not nxt_raw.strip():
                # blank: stop merge (nuova sezione)
                break
            nxt_b, nxt = _strip_bullet(nxt_raw)
            if not nxt_b and not cur_b:
                break
            # Merge solo se prev spezzato E nxt è coda
            if _e_coda_spezzata(cur) and _e_coda_continuazione(nxt):
                cur = _join_coda(cur, nxt)
                j += 1
                continue
            break

        fixed = strip_distretto_doppio_naming(
            _format_bullet(True if cur_b or was_b else False, cur)
        )
        # Se il blocco originale usava bullet, mantienili
        if was_b or cur_b:
            _, body = _strip_bullet(fixed)
            fixed = f"- {body}" if body else ""
        if fixed:
            out.append(fixed)
        i = j if j > i + 1 else i + 1

    # Ripara parentesi ancora sbilanciate su singola riga (drop coda aperta stub)
    repaired: List[str] = []
    for ln in out:
        was_b, core = _strip_bullet(ln)
        if not core:
            repaired.append(ln)
            continue
        if _paren_balance(core) > 0:
            # chiudi se sembra esempio troncato senza chiusura
            if re.search(r"(?i)\(\s*es\.?\s+\w", core) and not core.rstrip().endswith(")"):
                core = core.rstrip(" ,;") + ")"
        core = collapse_clausole_ripetute_inline(core)
        core_line = strip_distretto_doppio_naming(
            f"- {core}" if was_b else core
        )
        repaired.append(core_line)
    return "\n".join(repaired).strip()


def _dedupe_near_frasi_prosa(text: str) -> str:
    """Near-dedupe frasi in prosa continua (S descrizione); non shrink multi-dominio."""
    t = _norm_ws(str(text or ""))
    if not t:
        return t
    try:
        from core.soap_extract_quality import _collapse_frasi_ripetute_in_body

        return _collapse_frasi_ripetute_in_body(t)
    except Exception:
        return collapse_clausole_ripetute_inline(t)


def _review_field_text(val: Any, *, bullets: bool = True, prosa: bool = False) -> Any:
    if isinstance(val, list):
        out: List[str] = []
        seen: set[str] = set()
        for x in val:
            if not isinstance(x, str):
                out.append(x)  # type: ignore[arg-type]
                continue
            piece = ripara_bullet_spezzati(x) if bullets else _norm_ws(x)
            piece = strip_distretto_doppio_naming(piece)
            piece = collapse_clausole_ripetute_inline(
                _strip_bullet(piece)[1] if _strip_bullet(piece)[0] else piece
            )
            # re-bullet list items
            was_b, core = _strip_bullet(piece)
            core = strip_distretto_doppio_naming(core if not was_b else f"- {core}")
            _, core2 = _strip_bullet(core)
            key = re.sub(r"\s+", " ", core2.lower())[:180]
            if not core2 or key in seen:
                continue
            seen.add(key)
            out.append(core2)
        return out
    if isinstance(val, str):
        t = val
        if bullets and ("\n" in t or _RX_BULLET.search(t) or t.lstrip().startswith("-")):
            t = ripara_bullet_spezzati(t)
        else:
            # anche monolinea etichettata
            if ":" in t:
                t = strip_distretto_doppio_naming(t)
            t = collapse_clausole_ripetute_inline(t)
        if prosa:
            t = _dedupe_near_frasi_prosa(t)
        # Applica strip naming riga-per-riga anche dopo ripara
        if "\n" in t:
            lines_out = []
            for ln in t.split("\n"):
                if not ln.strip():
                    lines_out.append(ln)
                    continue
                lines_out.append(strip_distretto_doppio_naming(ln))
            t = "\n".join(lines_out)
        else:
            t = strip_distretto_doppio_naming(t)
        return t.strip()
    return val


def _review_objective(obj: Dict[str, Any]) -> None:
    for key in ("limitazioni_funzionali", "segni_clinici", "fattori_rischio"):
        if key in obj and obj.get(key) not in (None, ""):
            obj[key] = _review_field_text(obj.get(key), bullets=True)
    if "osservazioni_esame" in obj:
        obj["osservazioni_esame"] = _review_field_text(
            obj.get("osservazioni_esame"), bullets=True
        )
    # Echo segni ≡ note: se fingerprint uguale, segni resta vista (già stessa prosa
    # ripulita); collassa solo clausole interne. Cross-field drop aggressivo evitata
    # per non rompere UI che mostra entrambe le sezioni.


def _review_subjective(sub: Dict[str, Any], *, skip_descrizione: bool = False) -> None:
    if "storia_clinica" in sub and sub.get("storia_clinica") not in (None, ""):
        sub["storia_clinica"] = _review_field_text(
            sub.get("storia_clinica"), bullets=True
        )
    for key in ("fattori_aggravanti", "fattori_allevianti"):
        if key in sub and sub.get(key) not in (None, ""):
            sub[key] = _review_field_text(sub.get(key), bullets=True)
    if not skip_descrizione and isinstance(sub.get("descrizione_sintomi"), str):
        ds = sub.get("descrizione_sintomi") or ""
        # Preserva paragrafi; ripara bullet se presenti; near-dedupe frasi
        if "\n\n" in ds:
            parti = [_review_field_text(p, bullets=True, prosa=True) for p in re.split(r"\n\s*\n", ds)]
            sub["descrizione_sintomi"] = "\n\n".join(p for p in parti if p)
        else:
            sub["descrizione_sintomi"] = _review_field_text(ds, bullets=True, prosa=True)


def review_soap_prosa(
    soap: Dict[str, Any],
    *,
    inplace: bool = True,
) -> Dict[str, Any]:
    """
    Entry point revisore prosa — ogni colloquio, post-motori / pre-PDF-Smart.

    Idempotente; deterministico; no LLM.
    """
    if not isinstance(soap, dict):
        return {}
    out = soap if inplace else copy.deepcopy(soap)

    skip_s = False
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        skip_s = bool(skip_s_postwriters(out))
    except Exception:
        skip_s = False

    sub = out.get("subjective")
    if isinstance(sub, dict):
        _review_subjective(sub, skip_descrizione=skip_s)
        out["subjective"] = sub

    obj = out.get("objective")
    if isinstance(obj, dict):
        _review_objective(obj)
        out["objective"] = obj

    # A/P: solo ripara bullet spezzati / doppio naming se presenti
    ass = out.get("assessment")
    if isinstance(ass, dict):
        for key in ("ipotesi_diagnostiche", "osservazioni_generiche", "osservazioni_specifiche"):
            if key in ass and ass.get(key) not in (None, "", []):
                ass[key] = _review_field_text(ass.get(key), bullets=True)
        out["assessment"] = ass

    plan = out.get("plan")
    if isinstance(plan, dict):
        for key in (
            "raccomandazioni_immediate",
            "terapie_prescritte",
            "interventi_in_seduta",
            "monitoraggio",
            "esercizi_autocura",
        ):
            if key in plan and plan.get(key) not in (None, "", []):
                plan[key] = _review_field_text(plan.get(key), bullets=True)
        out["plan"] = plan

    return out


# Alias espliciti per test / call-site
ripara_bullet_list_spezzati = ripara_bullet_spezzati
strip_label_distretto_ridondante = strip_distretto_doppio_naming
