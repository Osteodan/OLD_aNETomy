# -*- coding: utf-8 -*-
"""Estrazione fatti S/O/A/P da resoconto clinico narrativo (note o inline).

Secondo canale clinico oltre al colloquio grezzo. Routing corpus-general:
  S ← sintomi / QoL / durata attestati dal terapista nelle note (additivo)
  O ← osservazioni / test / findings (comportamento motorio, mobilizzazione, …)
  A ← ipotesi / correlazioni
  P ← piano / consigli / farmaci-integratori

ASR dubbio → needs_review, nessuna certezza inventata.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from core.soap_strangler.anatomy import resolve_anatomy_ref
from core.soap_strangler.schema import (
    ClinicalFact,
    EvidenceSpan,
    FactDest,
    FactKind,
    FactSource,
    Laterality,
    SectionAffinity,
)

# --- Routing S / O / A / P su prosa di resoconto ---
# Sintomi / QoL riportati dal terapista (voce paziente nelle note) → S
_RX_S = re.compile(
    r"(?i)\b(?:"
    r"nota\s+sintomatolog\w*|"
    r"giramento|vertigin\w*|capogir\w*|"
    r"sensazione\s+di\s+(?:giramento|instabilit\w*|stabilit\w*)|"
    r"qualit[aà]\s+di\s+vita|"
    r"elemento\s+centrale\s+dei\s+sintomi|"
    r"forte\s+disagio|disagio\s+neuro|"
    r"condiziona\s+tutta\s+la\s+(?:sua\s+)?giornata|"
    r"da\s+(?:oramai\s+)?(?:una|un|due|tre|quattro|\d+)\s+"
    r"(?:settiman\w*|giorn\w*|mes\w*)|"
    r"sintomi\s+che\s+riferisce"
    r")\b"
)

_RX_O = re.compile(
    r"(?i)\b(?:"
    r"comportamento\s+motorio|capacit[aà]\s+motoria|"
    r"mobilizzazion\w*|durante\s+la\s+mobilizz|"
    r"angolazioni?\s+del\s+movimento|"
    r"stato\s+posturale|osservat[oaie]|"
    r"presentava\s+(?:un\s+)?dolore\s+nel\s+movimento|"
    r"dolore\s+durante\s+la\s+mobilizz|"
    r"regione\s+(?:del\s+)?(?:ginocchio|spalla|gomito|mascellar)|"
    r"supinazione|immobilità|mobilit[aà]\s+(?:dell|del|della)"
    r")\b"
)

_RX_A = re.compile(
    r"(?i)\b(?:"
    r"probabilmente\s+da\s+riferire|da\s+riferire\s+a|"
    r"correlazione|correlat[oaie]|"
    r"alterazione\s+dell['\u2019]?\s*attivit[aà]\s+muscolare|"
    r"non\s+articolare|sembra\s+migliorat|"
    r"tensioni?\s+cranio|fasciat\w*|precordial\w*|"
    r"attribuisce\s+(?:a|subentrata)|"
    r"subentrata\s+successivamente\s+a|"
    r"in\s+quanto\s+correlat"
    r")\b"
)

_RX_P = re.compile(
    r"(?i)\b(?:"
    r"si\s+chiude\s+la\s+seduta|chiude\s+la\s+seduta|"
    r"consiglio\s+di|consigliat[oaie]\s+(?:di\s+)?"
    r"(?:continuare|interrompere|eseguire|assumere|prendere)|"
    r"(?:tiene|viene|è(?:\s+stato)?)\s+suggerit|"
    r"suggerit\w*\s+(?:di\s+)?(?:assumere|prendere)|"
    r"raccomandat\w*\s+(?:di\s+)?(?:assumere|prendere)|"
    r"continuare\s+con\s+(?:la\s+)?ginnast|"
    r"interrompere\s+(?:ogni\s+tipo\s+)?|"
    r"ginnastica\s+(?:di\s+gruppo|posturale|mirat)|"
    r"esercizi\s+pi[uù]\s+indicat|elasticizzazion\w*|"
    r"recupero\s+articolare|"
    r"integratori?|supplement\w*|"
    r"(?:\d+|una|un|due)\s+compress[ae]|"
    r"\d+\s*cp(?:\s*/\s*die)?|"
    r"cpr(?:\s*/\s*die)?"
    r")\b"
)

# Consiglio terapeutico / farmaco-integratore da note clinico → P
_RX_CLINICO_ADVICE_DRUG = re.compile(
    r"(?i)\b(?:"
    r"(?:tiene|viene|è(?:\s+stato)?)\s+suggerit\w*\s+(?:di\s+)?"
    r"|suggerit\w*\s+(?:di\s+)?"
    r"|consigliat\w*\s+(?:di\s+)?"
    r"|raccomandat\w*\s+(?:di\s+)?"
    r"|consiglio\s+(?:di\s+)?"
    r")?"
    r"(?:assumere|prendere)\s+"
    r"(?:anche\s+)?(?:il|la|lo|un['\u2019]?|una\s+)?"
    r"([A-Za-zÀ-ÿ]{3,28})"
    r"((?:[^.;\n]{0,80})?)"
)

_RX_CLINICO_DOSE = re.compile(
    r"(?i)(?:a\s+)?(?P<nword>una|un|due|\d+)\s+compress[ae]"
    r"(?:\s+al\s+giorno)?"
    r"|(?P<cp>\d+)\s*cp(?:\s*/\s*die)?"
    r"|(?P<cpr>\d+)\s*cpr(?:\s*/\s*die)?"
)

# Stem integratori / supporti frequenti in note (varianti ASR incluse)
_SUPPLEMENT_STEMS = (
    "ashwagandha",
    "aswaganda",
    "aswagandha",
    "ashwaganda",
    "magnesio",
    "melatonina",
    "omega",
    "vitamina",
)

_RX_INERZIA = re.compile(r"(?i)\binerzia\b")

_RX_ADVICE_CUE = re.compile(
    r"(?i)\b(?:"
    r"consiglio|consigliat|suggerit|raccomandat|"
    r"assumere|prendere|integratori?|compress[ae]|\d+\s*cp"
    r")\b"
)

# Token ASR tipici ambigui in resoconti (non inventare certezza)
_RX_ASR_AMBIG = re.compile(
    r"(?i)\b(?:"
    r"studi\b|aggromial\w*|geminal\w*|illimitat\w*|"
    r"cranio\s+fasciat\w*|immobilit[aà]\b|"
    r"tora[\w]*\s*colomb\w*|fascia\s+tora\b"
    r")\b"
)

_RX_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+|(?<=;)\s+")
# Cue di resoconto ASR spesso senza punti — spezza per routing O/A/P
_RX_RESOCONTO_BREAK = re.compile(
    r"(?i)\s+(?="
    r"mentre\b|quindi\s+sicuramente\b|quindi\b|"
    r"per\s+quello\s+che\s+riguarda\b|"
    r"per\s+questo\b|"
    r"anche\s+oggi\b|si\s+chiude\s+la\s+seduta\b|"
    r"probabilmente\s+da\s+riferire\b|"
    r"(?:tiene|viene)\s+suggerit|"
    r"suggerit\w*\s+di\s+assumere|"
    r"consiglio\s+di\s+assumere|"
    r"comunque\s+di\s+avere\b|la\s+paziente\b"
    r")"
)


def _anatomy_near(span: str) -> str:
    low = (span or "").lower()
    for tok in (
        "ginocchio",
        "spalla",
        "gomito",
        "mascellare",
        "mandibola",
        "cervicale",
        "lombare",
        "anca",
        "piede",
        "polso",
        "mano",
        "toracica",
        "collo",
    ):
        if tok in low:
            return resolve_anatomy_ref(tok) or tok
    return ""


def _lat_near(span: str) -> Laterality:
    low = (span or "").lower()
    has_r = bool(re.search(r"\b(?:destr[oaie]|\bdx\b|a\s+destra)\b", low))
    has_l = bool(re.search(r"\b(?:sinistr[oaie]|\bsx\b|a\s+sinistra)\b", low))
    if has_r and has_l:
        return Laterality.UNSPECIFIED
    if has_r:
        return Laterality.RIGHT
    if has_l:
        return Laterality.LEFT
    return Laterality.UNSPECIFIED


def _split_clauses(text: str) -> List[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    parts = _RX_SENT_SPLIT.split(raw)
    out: List[str] = []
    for p in parts:
        p = re.sub(r"\s+", " ", (p or "").strip(" ,;"))
        if len(p) < 12:
            continue
        # Resoconto ASR lungo senza punti: spezza su cue strutturali
        if len(p) > 160:
            subs = _RX_RESOCONTO_BREAK.split(p)
            if len(subs) >= 2:
                for sub in subs:
                    sub = sub.strip(" ,;")
                    if len(sub) >= 12:
                        out.append(sub)
                continue
        out.append(p)
    return out


def _route_clause(clause: str) -> Optional[Tuple[FactKind, FactDest, SectionAffinity]]:
    """Priorità: P (piano) > A (ipotesi) > O (osservazione) > S (sintomi/QoL)."""
    if _RX_P.search(clause):
        return FactKind.TREATMENT_PLAN, FactDest.P, SectionAffinity.P
    if _RX_A.search(clause):
        return FactKind.INTERPRETATION, FactDest.A, SectionAffinity.A
    if _RX_O.search(clause):
        # Mobilizzazione in contesto esame → finding O (non treatment_done
        # se non c'è «oggi trattato / in seduta ho»)
        if re.search(r"(?i)\b(?:oggi\s+(?:ho\s+)?trattat|in\s+seduta\s+ho)\b", clause):
            return FactKind.TREATMENT_DONE, FactDest.P, SectionAffinity.P
        if re.search(r"(?i)\b(?:limit|ridott|angolaz|capacit[aà]\s+motor|rom)\b", clause):
            return FactKind.LIMITATION, FactDest.O, SectionAffinity.O
        return FactKind.FINDING, FactDest.O, SectionAffinity.O
    if _RX_S.search(clause):
        return FactKind.SYMPTOM, FactDest.S, SectionAffinity.S
    return None


_RX_S_GIRAMENTO = re.compile(
    r"(?i)\b(?:giramento|vertigin\w*|capogir\w*)\b"
)
_RX_S_QOL = re.compile(
    r"(?i)\bqualit[aà]\s+di\s+vita\b[^.;\n]{0,40}?"
    r"(?:molto\s+)?(?:ridott\w*|compromess\w*|alterat\w*|scar\w*)?"
    r"|(?:riduce|rende)\w*\s+[^.;\n]{0,40}?qualit[aà]\s+di\s+vita"
)
_RX_S_DURATION = re.compile(
    r"(?i)\bda\s+(?:oramai\s+)?(?P<n>una|un|due|tre|quattro|\d+)\s+"
    r"(?P<u>settiman\w*|giorn\w*|mes\w*)\b"
)
_RX_S_DISAGIO = re.compile(
    r"(?i)\b(?:forte\s+disagio|disagio\s+(?:neuro\w*|marcato)|"
    r"condiziona\s+tutta\s+la\s+(?:sua\s+)?giornata)\b"
)


def _extract_clinico_symptom_atoms(
    text: str,
    *,
    provenance: str,
    source_segment: str,
    body_start: Optional[int],
    body_end: Optional[int],
) -> List[ClinicalFact]:
    """Sintomi / QoL / durata da note terapista → dest=S, source=clinico (additivo)."""
    tr = str(text or "").strip()
    if len(tr) < 12:
        return []

    out: List[ClinicalFact] = []
    seen: set = set()
    has_symptom_ctx = bool(_RX_S.search(tr))

    def _add(
        *,
        kind: FactKind,
        label: str,
        text_raw: str,
        slot: str = "",
        confidence: float = 0.7,
    ) -> None:
        lab = _compact_label(label, max_len=140)
        key = (kind.value, lab[:80].lower())
        if not lab or key in seen:
            return
        seen.add(key)
        attrs = {
            "provenance": provenance,
            "source_segment": source_segment,
            "acquisizione": provenance,
            "note_channel": "S",
        }
        if slot:
            attrs["slot"] = slot
        out.append(
            ClinicalFact(
                fact_id="",
                kind=kind,
                section_affinity=SectionAffinity.S,
                label=lab,
                text_norm=lab,
                text_raw=(text_raw or lab)[:200],
                anatomy_ref=_anatomy_near(tr),
                laterality=_lat_near(text_raw or tr),
                evidence=[
                    EvidenceSpan(
                        quote=lab[:140],
                        start=body_start if isinstance(body_start, int) else None,
                        end=body_end if isinstance(body_end, int) else None,
                        confidence=confidence,
                    )
                ],
                attributes=attrs,
                extractor="clinico_narrative",
                source=FactSource.CLINICO,
                dest=FactDest.S,
                confidence=confidence,
                needs_review=False,
                ambiguity_reason="",
                must_appear=True,
            )
        )

    if _RX_S_GIRAMENTO.search(tr):
        qual = "costante" if re.search(r"(?i)\bcostante\b", tr) else ""
        bit = f" {qual}".rstrip()
        _add(
            kind=FactKind.SYMPTOM,
            label=f"Sensazione di giramento{bit}".strip(),
            text_raw="giramento",
            slot="sintomo",
        )

    if _RX_S_QOL.search(tr) or (
        has_symptom_ctx and re.search(r"(?i)qualit[aà]\s+di\s+vita", tr)
    ):
        _add(
            kind=FactKind.SYMPTOM,
            label="Qualità di vita ridotta",
            text_raw="qualità di vita",
            slot="qol",
        )

    if has_symptom_ctx:
        m_dur = _RX_S_DURATION.search(tr)
        if m_dur:
            nword = (m_dur.group("n") or "").lower()
            nmap = {"una": "1", "un": "1", "due": "2", "tre": "3", "quattro": "4"}
            n = nmap.get(nword, nword)
            unit_raw = (m_dur.group("u") or "").lower()
            if unit_raw.startswith("settiman"):
                unit = "settimane" if n != "1" else "settimana"
            elif unit_raw.startswith("giorn"):
                unit = "giorni" if n != "1" else "giorno"
            else:
                unit = "mesi" if n != "1" else "mese"
            _add(
                kind=FactKind.HPI_SLOT,
                label=f"Durata riferita: da {n} {unit}",
                text_raw=m_dur.group(0),
                slot="durata",
            )

    if _RX_S_DISAGIO.search(tr) and has_symptom_ctx:
        anat = _anatomy_near(tr)
        side = ""
        lat = _lat_near(tr)
        if lat == Laterality.RIGHT:
            side = " a destra"
        elif lat == Laterality.LEFT:
            side = " a sinistra"
        sede = f" ({anat.replace('_', ' ')}{side})" if anat else ""
        _add(
            kind=FactKind.SYMPTOM,
            label=f"Disagio funzionale che condiziona la giornata{sede}".strip(),
            text_raw="disagio",
            slot="impatto",
            confidence=0.65,
        )

    return out


def _compact_label(clause: str, *, max_len: int = 160) -> str:
    s = re.sub(r"\s+", " ", str(clause or "")).strip()
    if len(s) <= max_len:
        return s
    return s[: max_len - 1].rstrip() + "…"


def _normalize_dose_phrase(tail: str) -> Tuple[str, bool]:
    """Ritorna (dose_label, dose_chiara). Non inventa dosi assenti."""
    t = str(tail or "")
    m = _RX_CLINICO_DOSE.search(t)
    if not m:
        return "", False
    if m.group("cp"):
        return f"{m.group('cp')} cp/die", True
    if m.group("cpr"):
        return f"{m.group('cpr')} cpr/die", True
    nword = (m.group("nword") or "").lower()
    nmap = {"una": "1", "un": "1", "due": "2"}
    n = nmap.get(nword, nword)
    if re.search(r"(?i)al\s+giorno", t[m.start() : m.end() + 20]):
        return f"{n} compressa/die", True
    return f"{n} compressa", True


def _is_known_supplement(name: str) -> bool:
    low = (name or "").lower()
    return any(stem in low for stem in _SUPPLEMENT_STEMS)


def _extract_clinico_plan_atoms(
    text: str,
    *,
    provenance: str,
    source_segment: str,
    body_start: Optional[int],
    body_end: Optional[int],
) -> List[ClinicalFact]:
    """Farmaci/integratori/consigli terapeutici da note → dest=P, source=clinico."""
    tr = str(text or "").strip()
    if len(tr) < 12:
        return []

    out: List[ClinicalFact] = []
    seen: set = set()
    has_inerzia = bool(_RX_INERZIA.search(tr))
    advice_ctx = bool(_RX_ADVICE_CUE.search(tr))

    for m in _RX_CLINICO_ADVICE_DRUG.finditer(tr):
        name = str(m.group(1) or "").strip()
        if not name or name.lower() in {
            "anche",
            "ancora",
            "sempre",
            "qualcosa",
            "cura",
            "terapia",
            "farmaco",
            "integratore",
        }:
            continue
        tail = str(m.group(2) or "")
        dose, dose_ok = _normalize_dose_phrase(tail)
        # Evita match spuri senza cue consiglio né dose né stem noto
        pre = tr[max(0, m.start() - 48) : m.start()]
        has_cue = bool(
            _RX_ADVICE_CUE.search(pre + m.group(0)[:40])
            or re.search(r"(?i)\b(?:assumere|prendere)\b", m.group(0))
        )
        known = _is_known_supplement(name)
        if not has_cue and not dose_ok and not known:
            continue

        reasons: List[str] = []
        if not dose_ok:
            reasons.append("drug_dosage_unclear")
        # Variante ASR di integratore noto: surface in P con review, non inventare
        if not known and not dose_ok:
            reasons.append("drug_name_asr_unclear")

        dose_bit = f" {dose}" if dose else ""
        inerzia_bit = " per inerzia" if has_inerzia else ""
        label = _compact_label(
            f"Consiglio: assumere {name}{dose_bit}{inerzia_bit}".strip(),
            max_len=140,
        )
        key = ("drug_plan", name.lower(), dose)
        if key in seen:
            continue
        seen.add(key)

        attrs = {
            "provenance": provenance,
            "source_segment": source_segment,
            "acquisizione": provenance,
            "p_slot": "programmato",
        }
        if dose:
            attrs["dosage"] = dose

        out.append(
            ClinicalFact(
                fact_id="",
                kind=FactKind.DRUG if (known or dose_ok) else FactKind.TREATMENT_PLAN,
                section_affinity=SectionAffinity.P,
                label=label,
                text_norm=label,
                text_raw=m.group(0)[:200],
                evidence=[
                    EvidenceSpan(
                        quote=label[:140],
                        start=body_start if isinstance(body_start, int) else None,
                        end=body_end if isinstance(body_end, int) else None,
                        confidence=0.7 if (dose_ok and not reasons) else 0.5,
                    )
                ],
                attributes=attrs,
                extractor="clinico_narrative",
                source=FactSource.CLINICO,
                dest=FactDest.P,
                confidence=0.7 if (dose_ok and not reasons) else 0.5,
                needs_review=bool(reasons),
                ambiguity_reason=";".join(reasons),
                must_appear=True,
            )
        )

    # Inerzia come consiglio/supporto in P se attestata con cue terapeutico
    # e non già inclusa in un label farmaco sopra
    if has_inerzia and advice_ctx:
        already = any("inerzia" in str(f.label or "").lower() for f in out)
        if not already:
            label = "Consiglio terapeutico: supporto per inerzia"
            out.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.TREATMENT_PLAN,
                    section_affinity=SectionAffinity.P,
                    label=label,
                    text_norm=label,
                    text_raw="inerzia",
                    evidence=[
                        EvidenceSpan(
                            quote="inerzia",
                            start=body_start if isinstance(body_start, int) else None,
                            end=body_end if isinstance(body_end, int) else None,
                            confidence=0.55,
                        )
                    ],
                    attributes={
                        "provenance": provenance,
                        "source_segment": source_segment,
                        "acquisizione": provenance,
                        "p_slot": "programmato",
                    },
                    extractor="clinico_narrative",
                    source=FactSource.CLINICO,
                    dest=FactDest.P,
                    confidence=0.55,
                    needs_review=False,
                    ambiguity_reason="",
                    must_appear=True,
                )
            )

    return out


def _compact_o_observation(clause: str) -> str:
    """Etichetta O corta (≤20 parole) evidence-gated — passa il gate compile_draft."""
    s = re.sub(r"\s+", " ", str(clause or "")).strip()
    anat = _anatomy_near(s)
    lat = _lat_near(s)
    side = (
        " a destra"
        if lat == Laterality.RIGHT
        else (" a sinistra" if lat == Laterality.LEFT else "")
    )
    prefix = f"{anat.replace('_', ' ').title()}{side}: " if anat else ""

    if re.search(r"(?i)comportamento\s+motorio", s):
        return _compact_label(f"{prefix}Comportamento motorio osservato", max_len=90)
    if re.search(r"(?i)capacit[aà]\s+motoria", s):
        qual = "maggiore" if re.search(r"(?i)maggior", s) else "osservata"
        return _compact_label(f"{prefix}Capacità motoria {qual}", max_len=90)
    if re.search(r"(?i)mobilizzazion\w*|durante\s+la\s+mobilizz", s):
        dolor = " con dolore" if re.search(r"(?i)dolor", s) else ""
        return _compact_label(f"{prefix}Mobilizzazione{dolor}", max_len=90)
    if re.search(r"(?i)angolazioni?\s+del\s+movimento", s):
        return _compact_label(f"{prefix}Dolore in alcune angolazioni", max_len=90)
    if re.search(r"(?i)stato\s+posturale", s):
        return _compact_label("Stato posturale migliorato (osservato)", max_len=90)
    if re.search(r"(?i)supinazione", s):
        return _compact_label(f"{prefix}Dolore in supinazione", max_len=90)
    if re.search(r"(?i)presentava\s+(?:un\s+)?dolore\s+nel\s+movimento", s):
        return _compact_label(f"{prefix}Dolore al movimento in seduta", max_len=90)
    # Fallback: prime ~16 parole cliniche
    words = s.split()
    if len(words) > 16:
        s = " ".join(words[:16]).rstrip(",;:") + "…"
    return _compact_label(prefix + s if prefix and not s.lower().startswith(anat[:4]) else s, max_len=110)


def _compact_s_from_note(clause: str) -> str:
    """Etichetta S corta da nota sintomatologica (evidence-gated)."""
    s = re.sub(r"\s+", " ", str(clause or "")).strip()
    if _RX_S_GIRAMENTO.search(s):
        qual = " costante" if re.search(r"(?i)\bcostante\b", s) else ""
        return _compact_label(f"Sensazione di giramento{qual}".strip(), max_len=90)
    if re.search(r"(?i)qualit[aà]\s+di\s+vita", s):
        return _compact_label("Qualità di vita ridotta", max_len=90)
    words = s.split()
    if len(words) > 18:
        s = " ".join(words[:18]).rstrip(",;:") + "…"
    return _compact_label(s, max_len=120)


def extract_clinico_narrative_facts(
    text: str,
    *,
    provenance: str = "inline_clinico",
    source_segment: str = "clinico",
    body_start: Optional[int] = None,
    body_end: Optional[int] = None,
) -> List[ClinicalFact]:
    """
    Estrae fatti clinico narrativi da note o segmento inline.

    - S: sintomi / QoL / durata (additivi su S produzione)
    - O: osservazioni motorie / mobilizzazione / postura
    - A: ipotesi / correlazioni (spesso needs_review)
    - P: chiusura seduta / consigli / piano
    - Token ASR ambigui → needs_review
    """
    tr = str(text or "").strip()
    if len(tr) < 12:
        return []

    facts: List[ClinicalFact] = []
    seen: set = set()

    # Prima: atomi S (sintomi/QoL) e P (farmaci/consigli) — non devono perdersi
    for sf in _extract_clinico_symptom_atoms(
        tr,
        provenance=provenance,
        source_segment=source_segment,
        body_start=body_start,
        body_end=body_end,
    ):
        key = (sf.kind.value, (sf.label or "")[:80].lower())
        if key in seen:
            continue
        seen.add(key)
        facts.append(sf)

    for pf in _extract_clinico_plan_atoms(
        tr,
        provenance=provenance,
        source_segment=source_segment,
        body_start=body_start,
        body_end=body_end,
    ):
        key = (pf.kind.value, (pf.label or "")[:80].lower())
        if key in seen:
            continue
        seen.add(key)
        facts.append(pf)

    plan_blob = " ".join(str(f.label or "").lower() for f in facts if f.dest == FactDest.P)
    s_blob = " ".join(str(f.label or "").lower() for f in facts if f.dest == FactDest.S)

    for clause in _split_clauses(tr):
        routed = _route_clause(clause)
        if not routed:
            continue
        kind, dest, affinity = routed
        # Evita doppio P prolisso se già estratto atomo farmaco/consiglio
        if dest == FactDest.P and plan_blob:
            cl = clause.lower()
            if any(
                tok in cl and tok in plan_blob
                for tok in ("ashwagandha", "aswaganda", "assumere", "compressa", "inerzia")
            ):
                # Clausola già coperta dagli atomi P tipizzati
                if _RX_CLINICO_ADVICE_DRUG.search(clause) or _RX_INERZIA.search(clause):
                    continue
        # Evita doppio S prolisso se atomi sintomo/QoL/durata già estratti
        if dest == FactDest.S and s_blob:
            cl = clause.lower()
            if any(
                tok in cl and tok in s_blob
                for tok in (
                    "giramento",
                    "vertigin",
                    "qualità di vita",
                    "qualita di vita",
                    "durata",
                    "settiman",
                    "disagio",
                )
            ):
                continue
        if dest == FactDest.O:
            label = _compact_o_observation(clause)
        elif dest == FactDest.S:
            label = _compact_s_from_note(clause)
        elif dest == FactDest.P:
            label = _compact_label(clause, max_len=140)
        else:
            label = _compact_label(clause, max_len=140)
        key = (kind.value, label[:80].lower())
        if key in seen:
            continue
        seen.add(key)

        asr_hit = _RX_ASR_AMBIG.search(clause)
        # Interpretazioni sempre in review; O/P restano in bozza come citazione
        # (niente correzione ASR inventata). Token ambigui → fatto verifica a parte.
        needs = kind == FactKind.INTERPRETATION
        amb = "interpretation_hypothesis_only" if needs else ""

        attrs = {
            "provenance": provenance,
            "source_segment": source_segment,
            "acquisizione": provenance,
        }
        if dest == FactDest.O:
            attrs["o_slot"] = "limitazioni" if kind == FactKind.LIMITATION else "segni"
        if dest == FactDest.S:
            attrs["note_channel"] = "S"

        facts.append(
            ClinicalFact(
                fact_id="",
                kind=kind,
                section_affinity=affinity,
                label=label,
                text_norm=label,
                text_raw=clause[:200],
                anatomy_ref=_anatomy_near(clause),
                laterality=_lat_near(clause),
                evidence=[
                    EvidenceSpan(
                        quote=label[:140],
                        start=body_start if isinstance(body_start, int) else None,
                        end=body_end if isinstance(body_end, int) else None,
                        confidence=0.55 if needs else 0.75,
                    )
                ],
                attributes=attrs,
                extractor="clinico_narrative",
                source=FactSource.CLINICO,
                dest=dest,
                confidence=0.45 if needs else 0.75,
                needs_review=needs,
                ambiguity_reason=amb,
                must_appear=True,
            )
        )
        if asr_hit:
            tok = asr_hit.group(0)
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.FINDING,
                    section_affinity=SectionAffinity.O,
                    label=f"Token ASR dubbio in resoconto clinico ({tok})",
                    text_norm=f"Token ASR dubbio in resoconto clinico ({tok})",
                    text_raw=tok,
                    evidence=[
                        EvidenceSpan(
                            quote=tok,
                            start=body_start if isinstance(body_start, int) else None,
                            end=body_end if isinstance(body_end, int) else None,
                            confidence=0.3,
                        )
                    ],
                    attributes={
                        "provenance": provenance,
                        "source_segment": source_segment,
                    },
                    extractor="clinico_narrative",
                    source=FactSource.INCERTO,
                    dest=FactDest.IGNORE,
                    confidence=0.3,
                    needs_review=True,
                    ambiguity_reason="clinico_asr_token_unclear",
                    must_appear=True,
                )
            )

    # Fallback: testo clinico denso senza match → S se sintomatologia, altrimenti O+review
    if not facts and len(tr) >= 40:
        if _RX_S.search(tr):
            label = _compact_s_from_note(tr)
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.SYMPTOM,
                    section_affinity=SectionAffinity.S,
                    label=label,
                    text_norm=label,
                    text_raw=tr[:200],
                    anatomy_ref=_anatomy_near(tr),
                    laterality=_lat_near(tr),
                    evidence=[
                        EvidenceSpan(
                            quote=label[:120],
                            start=body_start if isinstance(body_start, int) else None,
                            end=body_end if isinstance(body_end, int) else None,
                            confidence=0.45,
                        )
                    ],
                    attributes={
                        "provenance": provenance,
                        "source_segment": source_segment,
                        "note_channel": "S",
                    },
                    extractor="clinico_narrative",
                    source=FactSource.CLINICO,
                    dest=FactDest.S,
                    confidence=0.45,
                    needs_review=True,
                    ambiguity_reason="clinico_symptom_unparsed",
                    must_appear=True,
                )
            )
        else:
            dens = len(
                re.findall(
                    r"(?i)\b(?:ginocch|spalla|mobil|motor|postur|dolore|seduta|consiglio)\w*\b",
                    tr,
                )
            )
            if dens >= 3:
                label = _compact_label(tr, max_len=140)
                facts.append(
                    ClinicalFact(
                        fact_id="",
                        kind=FactKind.FINDING,
                        section_affinity=SectionAffinity.O,
                        label=label,
                        text_norm=label,
                        text_raw=tr[:200],
                        anatomy_ref=_anatomy_near(tr),
                        laterality=_lat_near(tr),
                        evidence=[
                            EvidenceSpan(
                                quote=label[:120],
                                start=body_start if isinstance(body_start, int) else None,
                                end=body_end if isinstance(body_end, int) else None,
                                confidence=0.4,
                            )
                        ],
                        attributes={
                            "provenance": provenance,
                            "source_segment": source_segment,
                            "o_slot": "segni",
                        },
                        extractor="clinico_narrative",
                        source=FactSource.CLINICO,
                        dest=FactDest.O,
                        confidence=0.4,
                        needs_review=True,
                        ambiguity_reason="clinico_narrative_unparsed",
                        must_appear=True,
                    )
                )

    return facts


def extract_facts_from_clinico_sources(
    grezzo: str,
    *,
    note_cliniche: str = "",
) -> List[ClinicalFact]:
    """
    Unifica note + segmenti inline/mic → fatti clinico (narrative + exam sul body).
    """
    from core.acquisizione_sessione import collect_clinico_bodies
    from core.soap_strangler.extract_exam import extract_exam_treatment_facts

    out: List[ClinicalFact] = []
    bodies = collect_clinico_bodies(grezzo, note_cliniche=note_cliniche)
    if not bodies:
        return out

    for span in bodies:
        text = str(span.get("text") or "").strip()
        if len(text) < 3:
            continue
        prov = str(span.get("provenance") or "inline_clinico")
        src_seg = str(span.get("source_segment") or "clinico")
        b0 = span.get("body_start")
        b1 = span.get("body_end")

        narr = extract_clinico_narrative_facts(
            text,
            provenance=prov,
            source_segment=src_seg,
            body_start=b0 if isinstance(b0, int) else None,
            body_end=b1 if isinstance(b1, int) else None,
        )
        out.extend(narr)

        # Marker tipizzati (Spurling/ROM/…) anche dentro il body clinico
        try:
            exam = extract_exam_treatment_facts(text)
            for f in exam:
                attrs = dict(f.attributes or {})
                attrs["provenance"] = prov
                attrs["source_segment"] = src_seg
                f.attributes = attrs
                if f.source == FactSource.PAZIENTE:
                    # Nel body clinico non è voce paziente
                    f.source = FactSource.CLINICO
                out.append(f)
        except Exception:
            pass

        # Fallback: body corto exam-like senza match narrativo → finding O
        if not narr and len(text) < 280 and len(text) >= 8:
            # Evita doppio se exam ha già prodotto
            if not any(
                (f.attributes or {}).get("provenance") == prov
                and f.dest == FactDest.O
                for f in out
            ):
                out.append(
                    ClinicalFact(
                        fact_id="",
                        kind=FactKind.FINDING,
                        section_affinity=SectionAffinity.O,
                        label=text[:220],
                        text_norm=text[:220],
                        anatomy_ref=_anatomy_near(text),
                        laterality=_lat_near(text),
                        evidence=[
                            EvidenceSpan(
                                quote=text[:160],
                                start=b0 if isinstance(b0, int) else None,
                                end=b1 if isinstance(b1, int) else None,
                                confidence=0.8,
                            )
                        ],
                        attributes={
                            "source_segment": src_seg,
                            "acquisizione": prov,
                            "provenance": prov,
                            "o_slot": "segni",
                        },
                        extractor="acquisizione_segment",
                        source=FactSource.CLINICO,
                        dest=FactDest.O,
                        confidence=0.8,
                    )
                )

    return out
