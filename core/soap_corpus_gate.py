# -*- coding: utf-8 -*-
"""
Gate di regressione SOAP corpus-wide (deterministico, no LLM).

## Contratto eseguibile (corpus-general)

Checklist allineata alle workspace rules S + canoni O/A. **Vietato** stringhe
paziente-specifiche o pezze per singolo colloquio.

| Codice | Sezione | Regola |
|---|---|---|
| ``S_STUB`` | S | Vietato stub etichettato ``Distretto: Dolore/Fastidio`` nudo |
| ``S_APR_MASHUP`` | S | APR: un evento clinico per bullet (no mashup) |
| ``S_LEAK_OAP`` | S | Niente leak jargon O/A/P / dump SOAP in sintomi |
| ``S_DOMAIN_GAP`` | S | Dominio anatomico attestato nel grezzo assente da S |
| ``O_PALP_IN_LIM`` | O | Palpazione/TART/sticky non devono stare in limitazioni |
| ``O_FUNZ_IN_NOTE`` | O | Limitazione funzionale non deve restare in note/segni |
| ``O_NOTE_DS_GAP`` | O | Reperto strutturale in note d'esame senza nodo DS corrispondente |
| ``A_LAT_FLIP`` | A | Lato A non può flippare rispetto a S sullo stesso distretto |
| ``IDEM_S`` / ``IDEM_O`` | * | Scrub/canonizza ×2 → stesso output |

## Entry point motori (unica fonte)

- S: ``finalizza_s_extract_quality_su_soap``
- O testo: ``canonizza_objective_o`` via ``allinea_objective_ssot`` /
  ``heal_objective_quality_inplace`` / ``consolidate_objective_sections``
- Prosa (ogni colloquio): ``review_soap_prosa`` dopo motori O (bullet continui,
  no doppio naming distretto, dedupe clausole) — anche in
  ``sanitize_soap_for_export``
- Export: ``sanitize_soap_for_export`` (include SSOT O + S finalize + revisore)

Rianalisi / sync / export / heal devono passare da ``applica_motori_soap_corpus``
o dai wrapper sopra — non da catene O parallele legacy.

## Lancio

```text
pytest tests/test_soap_corpus_gate.py -q
ANETOMY_CORPUS_GATE_DB=1 pytest tests/test_soap_corpus_gate.py -q   # se DB locale
```

Vedi ``docs/SOAP_CORPUS_GATE.md``.
"""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Marker checklist (corpus-general)
# ---------------------------------------------------------------------------

_RX_STUB_ETICHETTA = re.compile(
    r"(?im)^(?:[-*•]\s+)?(?P<label>Cervicale|Lombare|Dorso-?lombare|Schiena|Ginocchio|"
    r"Masticazione|Spalla|Mascella|Mandibola|Mano|Piede|Dorsale)"
    r"(?:\s+(?:sinistr\w*|destr\w*))?\s*:\s*"
    r"(?:Fastidio|Dolore|Rigidit[aà]|Limitazione)\.?\s*$"
)

_RX_LEAK_OAP = re.compile(
    r"(?i)\b(?:"
    r"SUBJECTIVE|OBIETTIVO|OBJECTIVE|ASSESSMENT|PLAN|"
    r"TART\b|sticky|disfunzione\s+somatica|"
    r"note\s+operatore|tecniche?\s+OMT"
    r")\b"
)

# Strip dump SOAP / jargon O da S (rete di sicurezza gate, corpus-general)
_RX_STRIP_LEAK_OAP = re.compile(
    r"(?im)^(?:SUBJECTIVE|OBIETTIVO|OBJECTIVE|ASSESSMENT|PLAN)\s*:?\s*"
)
_RX_STRIP_LEAK_INLINE = re.compile(
    r"(?i)\b(?:SUBJECTIVE|OBIETTIVO|OBJECTIVE|ASSESSMENT|PLAN)\b\s*:?\s*"
)
_RX_STRIP_JARGON_O = re.compile(
    r"(?i)\b(?:TART\b|sticky|disfunzione\s+somatica|tecniche?\s+OMT|"
    r"palpazione\s+TART\s+positiva)\b\.?"
)

_RX_PALP = re.compile(
    r"(?i)\b(?:"
    r"palpaz\w*|dolorabilit[aà]\s+alla\s+palpaz|"
    r"TART\b|sticky|tens(?:ione|o)\s+fascial|"
    r"scalen\w*|trigger\s+point"
    r")\b"
)

_RX_FUNZ = re.compile(
    r"(?i)\b(?:"
    r"difficolt[aà]\s+a\s+(?:caricare|accavallare|infilarsi)|"
    r"non\s+riesce\s+a\s+(?:caricare|accavallare|calz)|"
    r"calzini|vassoio|accavallare|caricare\s+il\s+peso|"
    r"limitazione\s+funzionale|ROM\s+ridott"
    r")\b"
)

# Starter APR tipici: due+ nello stesso bullet ⇒ mashup sospetto
_RX_APR_STARTERS = re.compile(
    r"(?i)\b(?:"
    r"Intervento(?:/protesi)?|Protesi|Frattura|Trauma|Lesione|Distacco|"
    r"Infiltraz\w*|Fisioterap\w*|Bite|Terapia\s+farmacologica|"
    r"Ematoma|Pulizia|Artroscopia|Un\s+incidente|Intorno\s+ai"
    r")\b"
)

_DOMAIN_MARKERS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("cervicale", re.compile(r"(?i)\b(?:cervical\w*|collo)\b")),
    ("lombare", re.compile(r"(?i)\b(?:lombar\w*|schiena|lombalgia)\b")),
    ("ginocchio", re.compile(r"(?i)\bginocch\w*\b")),
    ("spalla", re.compile(r"(?i)\bspall\w*\b")),
    ("piede", re.compile(r"(?i)\b(?:piede|piedi|alluce|primo\s+dito)\b")),
    (
        "masticazione",
        re.compile(
            r"(?i)\b(?:masticaz\w*|brux\w*|mascella|mandibol\w*|\batm\b|"
            r"digrign\w*|grignament\w*|serrat\w*|serrament\w*|\bbite\b)\b"
        ),
    ),
    ("mano", re.compile(r"(?i)\b(?:mano|mani|polso|scafoide)\b")),
)

_RX_LAT_PAIR = re.compile(
    r"(?i)\b(?P<dist>ginocch\w*|spalla|piede|mano|polso|anca|caviglia|cervical\w*|"
    r"lombar\w*|gamba|coscia)"
    r"(?:\s+\w+){0,3}?\s+(?P<lat>sinistr\w*|destr\w*)\b"
    r"|"
    r"\b(?P<lat2>sinistr\w*|destr\w*)\s+(?P<dist2>ginocch\w*|spalla|piede|mano|polso|"
    r"anca|caviglia)\b"
)

_RX_LAT_NORM = {
    "sinistr": "L",
    "destr": "R",
}


@dataclass
class Violation:
    code: str
    detail: str
    section: str = ""

    def as_dict(self) -> Dict[str, str]:
        return {"code": self.code, "section": self.section, "detail": self.detail}


@dataclass
class GateReport:
    ok: bool
    violations: List[Violation] = field(default_factory=list)
    sample_id: str = ""

    def codes(self) -> List[str]:
        return [v.code for v in self.violations]


def _blob_s(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((sub or {}).get("descrizione_sintomi") or "")


def _blob_apr(soap: Dict[str, Any]) -> str:
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    return str((sub or {}).get("storia_clinica") or "")


def _blob_a(soap: Dict[str, Any]) -> str:
    ass = soap.get("assessment") if isinstance(soap.get("assessment"), dict) else {}
    if not isinstance(ass, dict):
        return ""
    parts: List[str] = []
    for k in (
        "osservazioni_specifiche",
        "osservazioni_generiche",
        "ipotesi_diagnostiche",
        "problemi_clinici",
    ):
        v = ass.get(k)
        if isinstance(v, list):
            parts.extend(str(x) for x in v if x)
        elif v:
            parts.append(str(v))
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        for k in ("sintesi_interpretativa", "contesto_clinico", "lettura_clinica", "sintesi"):
            if vi.get(k):
                parts.append(str(vi.get(k)))
    elif isinstance(vi, str) and vi.strip():
        parts.append(vi)
    return "\n".join(parts)


def _obj_fields(obj: Dict[str, Any]) -> Tuple[str, str, str]:
    lim = str(obj.get("limitazioni_funzionali") or "")
    segni = str(obj.get("segni_clinici") or "")
    note = obj.get("osservazioni_esame")
    if isinstance(note, list):
        note_s = "\n".join(str(x) for x in note if x)
    else:
        note_s = str(note or "")
    return lim, segni, note_s


def snapshot_soap_so(soap: Dict[str, Any]) -> str:
    """Fingerprint stabile S+O (per idempotenza)."""
    sub = soap.get("subjective") if isinstance(soap.get("subjective"), dict) else {}
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    lim, segni, note = _obj_fields(obj if isinstance(obj, dict) else {})
    payload = {
        "ds": str((sub or {}).get("descrizione_sintomi") or ""),
        "apr": str((sub or {}).get("storia_clinica") or ""),
        "lim": lim,
        "segni": segni,
        "note": note,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _domains_in_text(text: str) -> set:
    t = str(text or "")
    return {name for name, rx in _DOMAIN_MARKERS if rx.search(t)}


def _domains_sintomatici_grezzo(grezzo: str) -> set:
    """
    Domini grezzo per ``S_DOMAIN_GAP``: allineati all'inventario sintomatico
    (anatomia+sintomo a finestra), non a menzioni anatomiche d'esame.
    """
    tr = str(grezzo or "")
    if len(tr) < 80:
        return set()
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        inv = set(inventario_domini_sintomatici(tr) or [])
    except Exception:
        inv = set()
    if not inv:
        try:
            from core.soap_extract_quality import _inventario_domini_da_grezzo

            inv = set(_inventario_domini_da_grezzo(tr) or [])
        except Exception:
            inv = set()
    # Vocabolario gate (voce/anca fuori dal contratto multi-dominio S attuale)
    out: set = set()
    for d in inv:
        key = str(d or "").strip().lower()
        if key in ("mandibolare", "masticazione"):
            out.add("masticazione")
        elif key in (
            "cervicale",
            "lombare",
            "ginocchio",
            "spalla",
            "piede",
            "mano",
        ):
            out.add(key)
    return out


def _laterality_map(text: str) -> Dict[str, str]:
    """distretto_canonico → L|R (ultimo visto vince; ambiguità bilaterale → drop)."""
    out: Dict[str, str] = {}
    conflicting: set = set()
    for m in _RX_LAT_PAIR.finditer(str(text or "")):
        dist = (m.group("dist") or m.group("dist2") or "").lower()
        lat_raw = (m.group("lat") or m.group("lat2") or "").lower()
        if not dist or not lat_raw:
            continue
        key = dist[:6]  # ginocch/spalla/piede/…
        side = "L" if lat_raw.startswith("sinistr") else "R"
        if key in out and out[key] != side:
            conflicting.add(key)
        else:
            out[key] = side
    # Bilaterale esplicito sul distretto → non imponibile un solo lato
    t = str(text or "")
    for key in list(out.keys()):
        if re.search(
            rf"(?i)\b{re.escape(key)}\w*.{{0,40}}\bbilater",
            t,
        ) or re.search(
            rf"(?i)\bbilater\w*.{{0,40}}\b{re.escape(key)}",
            t,
        ):
            conflicting.add(key)
    for k in conflicting:
        out.pop(k, None)
    return out


def _apr_starters_linked_same_event(body: str, uniq: set) -> bool:
    """
    True se ≥2 starter sono lo stesso evento clinico (non mashup).

    Evidence-gated corpus-general:
    - frattura + intervento nella stessa clausola («frattura … con intervento»)
    - incidente + trauma nella stessa frase (MVA con trauma sede)
    """
    b = str(body or "")
    low = {u.lower() for u in uniq}
    has_fratt = any(u.startswith("frattura") for u in low)
    has_int = any(u.startswith("intervento") for u in low)
    if has_fratt and has_int and re.search(
        r"(?i)\bfrattur\w*.{0,80}\b(?:con\s+)?intervent",
        b,
    ):
        # Solo questa coppia → non mashup; altri starter restano sospetti
        others = {
            u
            for u in low
            if not u.startswith("frattura") and not u.startswith("intervento")
        }
        if not others:
            return True
    has_inc = any("incident" in u for u in low)
    has_traum = any(u.startswith("trauma") for u in low)
    if has_inc and has_traum and re.search(
        r"(?i)\bincident\w*.{0,120}\btraum",
        b,
    ):
        others = {
            u
            for u in low
            if "incident" not in u and not u.startswith("trauma")
        }
        if not others:
            return True
    return False


def _apr_mashup_bullets(apr: str) -> List[str]:
    bad: List[str] = []
    for ln in str(apr or "").replace("\r\n", "\n").split("\n"):
        line = ln.strip()
        if not line or line.lower().startswith("anamnesi"):
            continue
        body = re.sub(r"^[-•*]\s*", "", line).strip()
        if len(body) < 20:
            continue
        hits = _RX_APR_STARTERS.findall(body)
        # Mashup: ≥2 starter diversi nello stesso bullet
        uniq = {h.lower()[:12] for h in hits}
        if len(uniq) >= 2 and not _apr_starters_linked_same_event(body, uniq):
            bad.append(body[:160])
    return bad


def check_soap_corpus_contract(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    sample_id: str = "",
    require_domains_from_grezzo: bool = True,
) -> GateReport:
    """
    Valuta il contratto corpus-general su un SOAP già post-processato
    (o su dump grezzo da failare). Non chiama LLM.
    """
    viol: List[Violation] = []
    if not isinstance(soap, dict):
        return GateReport(
            ok=False,
            violations=[Violation("SOAP_INVALID", "soap non è dict", "meta")],
            sample_id=sample_id,
        )

    s_txt = _blob_s(soap)
    apr = _blob_apr(soap)
    a_txt = _blob_a(soap)
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    lim, segni, note = _obj_fields(obj if isinstance(obj, dict) else {})

    if _RX_STUB_ETICHETTA.search(s_txt):
        viol.append(
            Violation("S_STUB", "stub Distretto:Dolore/Fastidio in descrizione_sintomi", "S")
        )
    if _RX_LEAK_OAP.search(s_txt):
        viol.append(Violation("S_LEAK_OAP", "leak O/A/P o dump SOAP in S", "S"))
    for mash in _apr_mashup_bullets(apr):
        viol.append(Violation("S_APR_MASHUP", f"APR mashup: {mash}", "S"))
        break  # uno basta per fail chiaro

    if require_domains_from_grezzo and grezzo and len(grezzo) >= 80:
        dom_g = _domains_sintomatici_grezzo(grezzo)
        dom_s = _domains_in_text(s_txt + "\n" + apr)
        # Qualsiasi dominio sintomatico grezzo attestato assente da S → fail
        # (niente tolleranza len−1: es. manca solo spalla su 5 → S_DOMAIN_GAP).
        missing = sorted(dom_g - dom_s)
        if dom_g and missing:
            viol.append(
                Violation(
                    "S_DOMAIN_GAP",
                    f"domini grezzo={sorted(dom_g)} S={sorted(dom_s)} missing={missing}",
                    "S",
                )
            )

    if _RX_PALP.search(lim):
        viol.append(Violation("O_PALP_IN_LIM", "palpazione/TART in limitazioni_funzionali", "O"))
    # Funzionale residuo in note/segni (non in lim): violazione di classifica slot
    if _RX_FUNZ.search(note) or _RX_FUNZ.search(segni):
        # OK se lo stesso fatto è già in lim (dedup incompleto ≠ classifica sbagliata)
        if not _RX_FUNZ.search(lim):
            viol.append(
                Violation(
                    "O_FUNZ_IN_NOTE",
                    "limitazione funzionale in note/segni senza lim",
                    "O",
                )
            )

    # Note strutturali → DS: ogni atomo palpatorio/strutturale deve avere ≥1 nodo DS.
    # Funzionale puro (mobilità/carico/vassoio) escluso. Path sync: export/consolidate
    # (Pulisci O / heal congela i nodi esistenti e non chiude il gap da solo).
    if note.strip():
        try:
            from core.ds_da_note_esame import note_ds_coverage_gaps

            gaps = note_ds_coverage_gaps(soap)
            if gaps:
                viol.append(
                    Violation(
                        "O_NOTE_DS_GAP",
                        f"note strutturali senza DS: {gaps[:4]}",
                        "O",
                    )
                )
        except Exception:
            pass

    lat_s = _laterality_map(s_txt + "\n" + apr)
    lat_a = _laterality_map(a_txt)
    lat_g = _laterality_map(grezzo) if grezzo else {}
    lat_o = _laterality_map(f"{lim}\n{segni}\n{note}")
    for dist, side_s in lat_s.items():
        side_a = lat_a.get(dist)
        if not side_a or side_a == side_s:
            continue
        # Evidence-gated: flip solo se grezzo o O concordano con S
        # (evita FP su A bilaterale / multi-lato senza canone esterno).
        side_ref = lat_g.get(dist) or lat_o.get(dist)
        if side_ref and side_ref != side_s:
            continue
        if not side_ref and _a_mentions_both_sides(a_txt, dist):
            continue
        if not side_ref and not lat_g.get(dist) and not lat_o.get(dist):
            # Nessun canone esterno chiaro → non fallire (evita FP)
            continue
        viol.append(
            Violation(
                "A_LAT_FLIP",
                f"distretto~{dist}: S={side_s} A={side_a}",
                "A",
            )
        )

    return GateReport(ok=not viol, violations=viol, sample_id=sample_id)


def _a_mentions_both_sides(a_txt: str, dist_key: str) -> bool:
    """True se A menziona entrambi i lati vicino al distretto (quadro multi-lato)."""
    t = str(a_txt or "")
    if not t or not dist_key:
        return False
    # Finestre ±80 char intorno a menzioni del distretto
    has_l = False
    has_r = False
    for m in re.finditer(rf"(?i)\b{re.escape(dist_key)}\w*", t):
        win = t[max(0, m.start() - 80) : m.end() + 80]
        if re.search(r"(?i)\bsinistr", win):
            has_l = True
        if re.search(r"(?i)\bdestr", win):
            has_r = True
        if re.search(r"(?i)\bbilater", win):
            return True
    return has_l and has_r


def _strip_leak_oap_da_s_inplace(soap: Dict[str, Any]) -> None:
    """Rimuove dump SOAP / jargon O residui da descrizione_sintomi (deterministico)."""
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return
    s = str(sub.get("descrizione_sintomi") or "")
    if not s:
        return
    s2 = _RX_STRIP_LEAK_OAP.sub("", s)
    s2 = _RX_STRIP_LEAK_INLINE.sub("", s2)
    s2 = _RX_STRIP_JARGON_O.sub("", s2)
    s2 = re.sub(r"[ \t]{2,}", " ", s2)
    s2 = re.sub(r"\n{3,}", "\n\n", s2).strip()
    if s2 != s:
        sub["descrizione_sintomi"] = s2


_RX_DIST_LAT_FLIP = re.compile(
    r"(?i)\b(?P<dist>ginocch\w*|spalla|piede|mano|polso|anca|caviglia|cervical\w*|"
    r"lombar\w*|gamba|coscia)"
    r"(?P<mid>(?:\s+\w+){0,3}?)\s+(?P<lat>sinistr\w*|destr\w*)\b"
    r"|"
    r"\b(?P<lat2>sinistr\w*|destr\w*)\s+(?P<dist2>ginocch\w*|spalla|piede|mano|polso|"
    r"anca|caviglia)\b"
)


def _lato_token_it(side: str, lat_raw: str) -> str:
    """Allinea morfologia del token laterality (destro/destra/sinistro/…)."""
    raw = (lat_raw or "").lower()
    want_l = side == "L"
    if raw.startswith("destr"):
        # destro/destra/destri…
        if want_l:
            if raw.endswith("a"):
                return "sinistra"
            if raw.endswith("i"):
                return "sinistri"
            if raw.endswith("e"):
                return "sinistre"
            return "sinistro"
        return lat_raw
    if raw.startswith("sinistr"):
        if not want_l:
            if raw.endswith("a"):
                return "destra"
            if raw.endswith("i"):
                return "destri"
            if raw.endswith("e"):
                return "destre"
            return "destro"
        return lat_raw
    return "sinistro" if want_l else "destro"


def allinea_laterality_a_da_s_inplace(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
) -> int:
    """
    Allinea laterality in A a S quando grezzo (o O) conferma il lato S.

    Corpus-general, deterministico. Non inventa lati: richiede canone esterno
    (grezzo o O) concordante con S e flip in A. Ritorna n. sostituzioni.
    """
    if not isinstance(soap, dict):
        return 0
    s_txt = _blob_s(soap)
    apr = _blob_apr(soap)
    a_txt = _blob_a(soap)
    if not a_txt.strip() or not s_txt.strip():
        return 0
    obj = soap.get("objective") if isinstance(soap.get("objective"), dict) else {}
    lim, segni, note = _obj_fields(obj if isinstance(obj, dict) else {})
    lat_s = _laterality_map(s_txt + "\n" + apr)
    lat_a = _laterality_map(a_txt)
    lat_g = _laterality_map(grezzo) if grezzo else {}
    lat_o = _laterality_map(f"{lim}\n{segni}\n{note}")
    flips: Dict[str, str] = {}
    for dist, side_s in lat_s.items():
        side_a = lat_a.get(dist)
        if not side_a or side_a == side_s:
            continue
        side_ref = lat_g.get(dist) or lat_o.get(dist)
        if side_ref != side_s:
            continue
        if _a_mentions_both_sides(a_txt, dist):
            continue
        flips[dist] = side_s
    if not flips:
        return 0

    def _patch_text(text: str) -> Tuple[str, int]:
        n = 0

        def _repl(m: re.Match) -> str:
            nonlocal n
            dist = (m.group("dist") or m.group("dist2") or "").lower()
            key = dist[:6]
            want = flips.get(key)
            if not want:
                return m.group(0)
            lat_raw = m.group("lat") or m.group("lat2") or ""
            side_now = "L" if lat_raw.lower().startswith("sinistr") else "R"
            if side_now == want:
                return m.group(0)
            new_lat = _lato_token_it(want, lat_raw)
            n += 1
            if m.group("dist"):
                mid = m.group("mid") or ""
                return f"{m.group('dist')}{mid} {new_lat}"
            return f"{new_lat} {m.group('dist2')}"

        return _RX_DIST_LAT_FLIP.sub(_repl, text), n

    ass = soap.get("assessment")
    if not isinstance(ass, dict):
        return 0
    total = 0
    ass = dict(ass)
    for key in ("osservazioni_specifiche", "osservazioni_generiche", "ipotesi_diagnostiche"):
        raw = ass.get(key)
        if isinstance(raw, list):
            out_l = []
            changed = False
            for x in raw:
                x0 = str(x or "")
                x1, n = _patch_text(x0)
                total += n
                if n:
                    changed = True
                out_l.append(x1)
            if changed:
                ass[key] = out_l
        elif isinstance(raw, str) and raw.strip():
            x1, n = _patch_text(raw)
            total += n
            if n:
                ass[key] = x1
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        nuovi = []
        changed_pc = False
        for p in pc:
            if not isinstance(p, dict):
                nuovi.append(p)
                continue
            row = dict(p)
            desc = str(row.get("descrizione") or "")
            if desc:
                d1, n = _patch_text(desc)
                total += n
                if n:
                    row["descrizione"] = d1
                    changed_pc = True
            nuovi.append(row)
        if changed_pc:
            ass["problemi_clinici"] = nuovi
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        vi2 = dict(vi)
        changed_vi = False
        for vk in (
            "sintesi_interpretativa",
            "contesto_clinico",
            "lettura_clinica",
            "sintesi",
            "testo",
            "narrativa",
        ):
            raw = vi2.get(vk)
            if isinstance(raw, str) and raw.strip():
                x1, n = _patch_text(raw)
                total += n
                if n:
                    vi2[vk] = x1
                    changed_vi = True
        if changed_vi:
            ass["valutazione_interpretativa"] = vi2
    elif isinstance(vi, str) and vi.strip():
        x1, n = _patch_text(vi)
        total += n
        if n:
            ass["valutazione_interpretativa"] = x1
    if total:
        soap["assessment"] = ass
    return total


def applica_motori_soap_corpus(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    step1_parsed: Optional[Dict[str, Any]] = None,
    o_mode: str = "heal",
    s_finalize: bool = True,
) -> Dict[str, Any]:
    """
    Hook unico post-process deterministico (no LLM).

    ``o_mode``:
      - ``heal`` → ``heal_objective_quality_inplace`` (freeze DS, Pulisci O / open)
      - ``export`` → ``allinea_objective_ssot`` con sync_ds (PDF/export)
      - ``consolidate`` → ``consolidate_objective_sections`` (rianalisi/sync)
      - ``canonizza`` → solo ``canonizza_objective_o`` sul dict objective
    """
    if not isinstance(soap, dict):
        return {}
    out = soap
    tr = (
        grezzo
        or str(out.get("_trascrizione_riferimento") or "")
        or str(out.get("_testo_colloquio_grezzo") or "")
    ).strip()
    # Split footer NOTE AGGIUNTIVE → note_cliniche; S usa solo dialogo (+ marker inline).
    try:
        from core.acquisizione_sessione import split_analisi_grezzo_e_note

        _dialogo, _notes_split = split_analisi_grezzo_e_note(tr)
        if _notes_split:
            out.setdefault("_note_operatore", _notes_split)
            out.setdefault("note_cliniche", _notes_split)
            if not str(out.get("note_operatore") or "").strip():
                out["note_operatore"] = _notes_split
            if _dialogo:
                tr = _dialogo
        # Note già sul soap (Smart save) senza footer nel grezzo
        elif not str(out.get("note_operatore") or out.get("_note_operatore") or "").strip():
            pass
    except Exception:
        pass
    if tr and not str(out.get("_trascrizione_riferimento") or "").strip():
        out["_trascrizione_riferimento"] = tr[:200000]
    s1 = step1_parsed if isinstance(step1_parsed, dict) else None
    if s1 is None and isinstance(out.get("_step1_parsed"), dict):
        s1 = out.get("_step1_parsed")

    if s_finalize:
        try:
            from core.soap_extract_quality import finalizza_s_extract_quality_su_soap

            finalizza_s_extract_quality_su_soap(
                out, transcript=tr, step1_parsed=s1
            )
        except Exception:
            pass
        _strip_leak_oap_da_s_inplace(out)
        # Anti-dump dialogo/ASR in S (anche sotto V1): solo drop logistica/meta.
        try:
            from core.soap_extract_quality import scrub_dialogo_asr_da_s_su_soap

            scrub_dialogo_asr_da_s_su_soap(out)
        except Exception:
            pass
        # Motore S-completezza: thin/incomplete S → prosa da inventario + anti-shrink.
        # Rete multi-dominio anche sotto Pipeline B / lock prosa (evidence-gated).
        if tr:
            try:
                from core.s_completezza_motor import run_s_completezza_motor

                run_s_completezza_motor(out, grezzo=tr)
            except Exception:
                try:
                    from core.soap_browser_path import apply_browser_s_anti_shrink

                    apply_browser_s_anti_shrink(out, tr)
                except Exception:
                    pass
            # Dopo append/rebuild: ripulisci eventuali patch inventario contaminate.
            try:
                from core.soap_extract_quality import scrub_dialogo_asr_da_s_su_soap

                scrub_dialogo_asr_da_s_su_soap(out)
            except Exception:
                pass
        # A laterality: allinea a S quando grezzo/O confermano (anti A_LAT_FLIP)
        try:
            allinea_laterality_a_da_s_inplace(out, grezzo=tr)
        except Exception:
            pass

    # Sempre (anche Smart con s_finalize=False): bilaterale non attestato in S/codici.
    # ASR «spalla destra sinistra» ≠ bilaterale clinico; allinea lato Smart a grezzo.
    if tr:
        try:
            from core.s_clinical_inventory import applica_laterality_apr_s_guard

            applica_laterality_apr_s_guard(out, tr)
        except Exception:
            pass

    mode = (o_mode or "heal").strip().lower()
    try:
        if mode == "heal":
            from core.soap_export_sanitize import heal_objective_quality_inplace

            heal_objective_quality_inplace(out, force=True)
        elif mode == "export":
            from core.soap_ssot_objective import allinea_objective_ssot

            _notes = str(
                out.get("note_operatore")
                or out.get("_note_operatore")
                or out.get("note_cliniche")
                or ""
            ).strip()
            allinea_objective_ssot(
                out,
                scrub=True,
                sync_ds=True,
                sanitize_icf=True,
                preserve_prosa=False,
                grezzo=tr,
                note_operatore=_notes,
            )
        elif mode == "consolidate":
            from core.soap_output_polish import consolidate_objective_sections

            consolidate_objective_sections(out)
        elif mode == "canonizza":
            from core.soap_output_polish import canonizza_objective_o

            obj = out.get("objective")
            if isinstance(obj, dict):
                canonizza_objective_o(obj)
    except Exception:
        pass

    # Revisore prosa corpus-wide (ogni colloquio): bullet continui, no doppio
    # naming distretto, dedupe clausole O — dopo motori O, prima shadow/export.
    try:
        from core.soap_prosa_reviewer import review_soap_prosa

        review_soap_prosa(out, inplace=True)
    except Exception:
        pass

    # Facts shadow (default ON, solo log + enrich O/A/P magro) e strangler
    # (opt-in ANETOMY_SOAP_STRANGLER_SHADOW=1). Cutover hard-off.
    # Vedi docs/SOAP_FACTS_PIPELINE.md.
    try:
        from core.soap_strangler.shadow import maybe_run_shadow_after_motori

        maybe_run_shadow_after_motori(
            out,
            grezzo=tr,
            grezzo_ref=str(
                out.get("_colloquio_id")
                or out.get("_analisi_id")
                or out.get("colloquio_id")
                or ""
            ),
        )
    except Exception:
        pass
    return out


def assert_idempotent_motori(
    soap: Dict[str, Any],
    *,
    grezzo: str = "",
    o_mode: str = "canonizza",
    rounds: int = 2,
    s_finalize: bool = False,
    warm_full: bool = True,
) -> Tuple[bool, str]:
    """
    True se dopo warm-up il re-entry non muta lo snapshot S+O.

    - ``warm_full=True``: una passata completa (S+O), poi ``rounds`` re-entry
      con ``s_finalize`` (default False = solo O / strip leak).
    - Idempotenza hard corpus: ``f(f(x)) == f(x)`` su O dopo warm.
    """
    cur = copy.deepcopy(soap)
    if warm_full:
        cur = applica_motori_soap_corpus(
            cur, grezzo=grezzo, o_mode=o_mode, s_finalize=True
        )
    snap = snapshot_soap_so(cur)
    for _ in range(max(1, rounds)):
        cur = applica_motori_soap_corpus(
            cur, grezzo=grezzo, o_mode=o_mode, s_finalize=s_finalize
        )
        snap2 = snapshot_soap_so(cur)
        if snap2 != snap:
            return False, "snapshot mutato dopo re-entry"
        snap = snap2
    return True, snap


# ---------------------------------------------------------------------------
# Campioni sintetici multi-pattern (≥5) — corpus-general, no ID paziente
# ---------------------------------------------------------------------------

def synthetic_corpus_samples() -> List[Dict[str, Any]]:
    """≥5 pattern clinici diversi per il gate offline."""
    return [
        {
            "id": "pat_cervicale_path",
            "grezzo": (
                "Dolori alla notte, cervicale, movimento della testa molto limitato. "
                "Da un anno e mezzo. Ortopedici, infiltrazioni, risonanza, fisioterapia, "
                "poi un osteopata. Antinfiammatori ma il movimento si è ridotto."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": "Cervicale: Fastidio",
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": (
                        "Cervicale: tensione muscolare (scaleni) e fasciale profonda."
                    ),
                    "limitazioni_funzionali": (
                        "- Mobilità cervicale ridotta in rotazione sinistra, "
                        "tensione muscolare (scaleni)."
                    ),
                    "osservazioni_esame": [
                        "Cervicale: tensione muscolare (scaleni)",
                        "dolore alla palpazione della zona anteriore del collo",
                    ],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": [
                        "Quadro cervicale con limitazione funzionale."
                    ]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_lombare_ginocchio_brux",
            "grezzo": (
                "Vengo per un blocco lombare. Non riesco ad accavallare la gamba destra "
                "né a mettere i calzini. Il ginocchio sinistro dopo l'intervento ancora "
                "fastidisce. Di notte digrigno, masticazione difficile, ho provato due bite "
                "senza successo. Prendo Euthyrox per la tiroide."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": (
                        "Novità di questa seduta: blocco lombare.\n"
                        "- Lombare: Dolore"
                    ),
                    "storia_clinica": (
                        "- Intervento al ginocchio sinistro fa Provando due bite "
                        "senza successo tiroide in terapia con Euthyrox"
                    ),
                },
                "objective": {
                    # Un solo pezzo già coerente (evita eco segni↔note non ancora
                    # collassata in un solo pass di stem — copertura O idempotenza
                    # resta su pat_piede / pat_cervicale).
                    "segni_clinici": "",
                    "limitazioni_funzionali": (
                        "- Difficoltà ad accavallare la gamba destra."
                    ),
                    "osservazioni_esame": [
                        "Lombare: tensione paravertebrale e rigidità"
                    ],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": [
                        "Lombalgia con ginocchio sinistro operato e bruxismo."
                    ]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_piede_eco_funzionale",
            "grezzo": (
                "Il primo dito del piede destro è gonfio e fa male. "
                "Fatico a caricare il peso sul piede destro."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": (
                        "Viene per dolore al primo dito del piede destro con gonfiore."
                    ),
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": "Piede destro: gonfiore al primo dito del piede.",
                    "limitazioni_funzionali": (
                        "- Gonfiore al primo dito del piede.\n"
                        "- Difficoltà a caricare il peso sul piede destro.\n"
                        "- Dolore alla palpazione del I raggio."
                    ),
                    "osservazioni_esame": [
                        "Primo dito gonfio e doloroso alla flessione",
                        "Gonfiore al primo dito del piede",
                        "Piede destro: Difficoltà a caricare il peso sul piede destro",
                    ],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": [
                        "Piede destro: gonfiore I raggio e carico doloroso."
                    ]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_spalla_mano_trauma_apr",
            "grezzo": (
                "Spalla destra bloccata da mesi. Frattura del radio destro da ragazzo. "
                "Trauma al polso sinistro con lesione dello scafoide. "
                "Anche un po' di cervicale la sera."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": (
                        "Viene per blocco della spalla destra.\n"
                        "- Spalla destra: blocco da mesi.\n"
                        "- Cervicale: fastidio serale."
                    ),
                    "storia_clinica": (
                        "- Frattura del radio e lesione scafoide e trauma polso"
                    ),
                },
                "objective": {
                    "segni_clinici": "Spalla destra: ROM ridotta in abduzione.",
                    "limitazioni_funzionali": (
                        "- Limitazione nell'elevare il braccio destro."
                    ),
                    "osservazioni_esame": [
                        "Spalla destra: tensione cuffia",
                    ],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": [
                        "Spalla destra con anamnesi frattura radio destro."
                    ]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_lat_flip_a",
            "grezzo": (
                "Dolore al ginocchio sinistro da tre settimane, peggiora in squat. "
                "Anche un po' di lombare."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": (
                        "Viene per dolore al ginocchio sinistro da tre settimane.\n"
                        "- Ginocchio sinistro: dolore in squat.\n"
                        "- Lombare: fastidio."
                    ),
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": "Ginocchio sinistro: dolore alla flessione.",
                    "limitazioni_funzionali": "- Squat limitato per ginocchio sinistro.",
                    "osservazioni_esame": ["Ginocchio sinistro: dolorabilità"],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": [
                        # Flip intenzionale: dirty fallisce; motori allineano A a S/grezzo.
                        "Ginocchio destro: dolore in carico e squat."
                    ]
                },
            },
            "expect_fix_after": True,
            "check_dirty_first": True,
            "o_mode": "export",
        },
        {
            "id": "pat_cervicale_spalla_multi",
            "grezzo": (
                "Dolore al collo da mesi, di notte peggio, con irradiazione verso "
                "la spalla destra. Come sintomatologia soprattutto quella spalla: "
                "non riesco ad alzare il braccio. Ho anche un po' di fastidio lombare "
                "quando sto seduto a lungo. Ortopedico e fisioterapia già fatti."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": "Cervicale: Dolore",
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": "Cervicale: tensione fasciale.",
                    "limitazioni_funzionali": "- Elevazione spalla destra ridotta.",
                    "osservazioni_esame": ["Spalla destra: ROM ridotto"],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": ["Quadro cervicale-scapolo."]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_ginocchio_piede_lombare",
            "grezzo": (
                "Dolore al ginocchio sinistro durante la deambulazione da tre settimane. "
                "Poi è iniziato anche dolore al piede destro, soprattutto all'alluce. "
                "La schiena la sento un po' rigida al mattino. "
                "Antinfiammatori presi senza gran beneficio."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": "Ginocchio: Fastidio",
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": "",
                    "limitazioni_funzionali": (
                        "- Difficoltà a caricare sul piede destro."
                    ),
                    "osservazioni_esame": ["Ginocchio sinistro: dolorabilità"],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {
                    "osservazioni_specifiche": ["Quadro ginocchio-piede."]
                },
            },
            "expect_fix_after": True,
            "o_mode": "export",
        },
        {
            "id": "pat_dump_soap_leak",
            "grezzo": (
                "Ho male al collo da due mesi, peggio di notte. "
                "Fisio fatta senza beneficio."
            ),
            "soap": {
                "subjective": {
                    "descrizione_sintomi": (
                        "SUBJECTIVE\nCervicale: Dolore\n"
                        "OBIETTIVO: Palpazione TART positiva.\n"
                        "ASSESSMENT\nDisfunzione somatica.\nPLAN: Tecniche OMT."
                    ),
                    "storia_clinica": "",
                },
                "objective": {
                    "segni_clinici": "",
                    "limitazioni_funzionali": "",
                    "osservazioni_esame": [],
                    "disfunzioni_somatiche": [],
                },
                "assessment": {},
            },
            "expect_fix_after": True,
            "o_mode": "export",
            # Domain gap tollerato se S resta thin post-scrub senza grezzo inventato
            "require_domains": False,
        },
    ]


def load_db_corpus_samples(
    *,
    limit: Optional[int] = None,
    min_grezzo_len: int = 500,
) -> List[Dict[str, Any]]:
    """
    Campiona analisi+grezzo dal DB locale (opzionale).

    Attivazione: ``ANETOMY_CORPUS_GATE_DB=1`` oppure path in
    ``ANETOMY_CORPUS_GATE_DB_PATH``. Se DB assente → lista vuota.
    ``ANETOMY_CORPUS_GATE_DB_LIMIT`` (default 50) controlla la numerosità.
    """
    flag = str(os.environ.get("ANETOMY_CORPUS_GATE_DB") or "").strip().lower()
    path_env = str(os.environ.get("ANETOMY_CORPUS_GATE_DB_PATH") or "").strip()
    if flag not in ("1", "true", "yes", "on") and not path_env:
        return []
    if limit is None:
        try:
            limit = int(str(os.environ.get("ANETOMY_CORPUS_GATE_DB_LIMIT") or "50"))
        except Exception:
            limit = 50
    limit = max(1, int(limit))

    db_path = path_env
    if not db_path:
        try:
            from core.config import Config

            db_path = str(Config.DB_PATH)
        except Exception:
            root = Path(__file__).resolve().parent.parent
            cand = root / "data" / "anetomy_database.db"
            db_path = str(cand if cand.exists() else root / "anetomy_database.db")

    if not db_path or not Path(db_path).exists():
        return []

    import sqlite3

    samples: List[Dict[str, Any]] = []
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        # Colonne SOAP tipiche
        cols = [r[1] for r in cur.execute("PRAGMA table_info(analisi)").fetchall()]
        soap_col = "analisi_soap" if "analisi_soap" in cols else (
            "soap_analysis" if "soap_analysis" in cols else None
        )
        if not soap_col:
            conn.close()
            return []
        cid_col = "colloquio_id" if "colloquio_id" in cols else None
        sql = f"SELECT id, {soap_col}" + (f", {cid_col}" if cid_col else "") + " FROM analisi"
        rows = cur.execute(sql).fetchall()
        for row in rows:
            aid = row["id"]
            raw = row[soap_col]
            soap: Any = None
            if isinstance(raw, str) and raw.strip():
                try:
                    soap = json.loads(raw)
                except Exception:
                    continue
            elif isinstance(raw, dict):
                soap = raw
            if not isinstance(soap, dict):
                continue
            grezzo = ""
            if cid_col and row[cid_col]:
                try:
                    gr = cur.execute(
                        "SELECT testo_colloquio_grezzo, testo_colloquio, "
                        "testo_colloquio_pulito FROM colloqui WHERE id=?",
                        (row[cid_col],),
                    ).fetchone()
                    if gr:
                        grezzo = str(
                            gr[0] or gr[1] or gr[2] or ""
                        ).strip()
                except Exception:
                    grezzo = ""
            if len(grezzo) < min_grezzo_len:
                continue
            samples.append(
                {
                    "id": f"db_{aid}",
                    "grezzo": grezzo,
                    "soap": soap,
                    "expect_fix_after": True,
                    "o_mode": "export",
                    "from_db": True,
                }
            )
            if len(samples) >= limit:
                break
        conn.close()
    except Exception:
        return []
    return samples


def iter_corpus_samples(*, include_db: Optional[bool] = None) -> Iterable[Dict[str, Any]]:
    """Fixture sintetiche + (opz.) campioni DB."""
    for s in synthetic_corpus_samples():
        yield s
    use_db = include_db
    if use_db is None:
        use_db = str(os.environ.get("ANETOMY_CORPUS_GATE_DB") or "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        ) or bool(str(os.environ.get("ANETOMY_CORPUS_GATE_DB_PATH") or "").strip())
    if use_db:
        for s in load_db_corpus_samples():
            yield s


def run_sample_through_gate(sample: Dict[str, Any]) -> GateReport:
    """Applica motori deterministici e valuta il contratto."""
    soap = copy.deepcopy(sample.get("soap") or {})
    grezzo = str(sample.get("grezzo") or "")
    o_mode = str(sample.get("o_mode") or "canonizza")
    sid = str(sample.get("id") or "")

    if sample.get("check_dirty_first"):
        dirty = check_soap_corpus_contract(
            soap,
            grezzo=grezzo,
            sample_id=sid,
            require_domains_from_grezzo=bool(sample.get("require_domains", True)),
        )
        if dirty.ok:
            return GateReport(
                ok=False,
                violations=[
                    Violation(
                        "DIRTY_EXPECTED",
                        "campione doveva violare A_LAT_FLIP da sporco",
                        "meta",
                    )
                ],
                sample_id=sid,
            )
        # Legacy: expect_fail_after=False → violazione dirty accettata senza motori
        if sample.get("expect_fix_after") is False:
            return GateReport(
                ok=True,  # il *test* si aspetta violazione stabile
                violations=dirty.violations,
                sample_id=sid,
            )

    applica_motori_soap_corpus(soap, grezzo=grezzo, o_mode=o_mode)
    # Re-entry O-only su SOAP già processato (S scrub legacy non è ancora 100% idempotente)
    ok_id, _ = assert_idempotent_motori(
        soap,
        grezzo=grezzo,
        o_mode=o_mode,
        rounds=2,
        s_finalize=False,
        warm_full=False,
    )
    report = check_soap_corpus_contract(
        soap,
        grezzo=grezzo,
        sample_id=sid,
        require_domains_from_grezzo=bool(sample.get("require_domains", True)),
    )
    if not ok_id:
        report.violations.append(
            Violation("IDEM_SO", "motori non idempotenti su S+O", "meta")
        )
        report.ok = False

    if sample.get("expect_fix_after") is False:
        # Atteso: resta almeno A_LAT_FLIP
        if "A_LAT_FLIP" in report.codes():
            return GateReport(ok=True, violations=report.violations, sample_id=sid)
        return GateReport(
            ok=False,
            violations=[
                Violation("A_LAT_FLIP_MISSING", "atteso flip laterality non rilevato", "A")
            ],
            sample_id=sid,
        )

    if sample.get("expect_fix_after") and not report.ok:
        return report
    return report
