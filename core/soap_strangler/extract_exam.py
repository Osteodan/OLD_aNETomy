# -*- coding: utf-8 -*-
"""Detector corpus-general O/A/P da grezzo ASR (window-based, no case hacks).

Famiglie:
  - test / ROM / palpazione / osservazione → O (clinico)
  - imaging/referto citato → O documento (+ needs_review se senza ref)
  - interpretazione/ipotesi → A (spesso needs_review)
  - trattamento fatto oggi vs piano → P
  - ASR anatomico / livelli vertebrali → needs_review, dest=ignore se score incerto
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

# --- O: test / ROM / palpazione / osservazione ---
_RX_TEST = re.compile(
    r"(?i)\b(?:"
    r"test\s+(?:di\s+)?(?:jobe|las[eè]gue|spurling|neer|hawkins|thomas|ober|"
    r"faber|phalen|tinel|empty\s+can|drop\s+arm|yergason|speed|"
    r"apprehension|relocation|slump|patrick)|"
    r"(?:jobe|las[eè]gue|spurling|neer|hawkins)\s+(?:positivo|negativo|pos\.|neg\.)|"
    r"test\s+[a-zàèéìòù]{3,20}\s+(?:positivo|negativo)|"
    r"(?:un\s+)?test\s+(?:positivo|negativo)|"
    r"questo\s+(?:è\s+)?(?:un\s+)?test\s+(?:positivo|negativo)|"
    r"test\s+(?:di\s+)?mobilit[aà]\s+(?:della\s+)?(?:spalla|anca|cervicale|collo)|"
    r"due\s+test\b.{0,40}(?:positiv|negativ)|"
    r"(?:positivo|negativo)\s+(?:al\s+)?test"
    r")\b"
)

_RX_ROM_LIMIT = re.compile(
    r"(?i)\b(?:"
    r"(?:limitazione|limitato|ridotto)\s+(?:del\s+)?(?:rom|range|movimento)|"
    r"rom\s+(?:cervicale|lombare|spalla|anca|ginocchio)?\s*(?:limit|ridott|osserv)|"
    r"movimento\s+(?:del(?:la)?\s+)?(?:testa|collo|capo|spalla|anca|ginocchio)\s+"
    r"(?:molto\s+)?limitat|"
    r"osserv[oa]\s+(?:una\s+)?limitazione|"
    r"limitazione\s+(?:del\s+)?(?:movimento|rom)|"
    r"limitazione\s+rom\s+\w+\s+osservat|"
    r"(?:in\s+seduta|clinico|osserv[oa]|vedo|noto).{0,40}"
    r"(?:rom|movimento|mobilit[aà]).{0,30}(?:limit|ridott)|"
    r"(?:rom|movimento|mobilit[aà]).{0,30}(?:limit|ridott).{0,30}"
    r"(?:in\s+seduta|osservat|clinico)"
    r")"
)

# Gait / osservazione clinico (non sintomo paziente)
_RX_GAIT_OBS = re.compile(
    r"(?i)\b(?:"
    r"(?:osserv[oa]|vedo|noto|in\s+seduta).{0,40}"
    r"(?:deambul|zoppic|andatura|cammina\s+con)|"
    r"(?:deambulazione|andatura)\s+(?:zoppicante|asimmetric\w*|alterat\w*|antalgic\w*)|"
    r"zoppica\s+(?:a\s+)?(?:destr|sinistr|dx|sx)?|"
    r"(?:osserv[oa]|vedo|noto).{0,50}"
    r"(?:spalla\s+pi[uù]\s+alta|cifosi|scoliosi|atteggiament\w*)|"
    r"(?:spalle?\s+(?:ruotat|arrotondat)|spalla\s+rotonda).{0,20}"
    r"(?:osserv|noto|vedo|in\s+seduta|clinico)?"
    r")\b"
)

# Rilievi strutturali tipizzati (postura / ATM / valgismo) — corpus-general ASR
_RX_STRUCT_OBS = re.compile(
    r"(?i)\b(?:"
    r"(?:angolo\s+di\s+)?valgism\w*\s+(?:del\s+)?ginocchio|"
    r"ginocchio\s+\w*\s*valgism\w*|"
    r"rotazione\s+del\s+bacino(?:\s+di\s+\d+\s+grad[oi])?|"
    r"spalla\s+(?:destra|sinistra|dx|sx)\s+pi[uù]\s+alta|"
    r"spalle?\s+(?:ruotat\w*|arrotolat\w*|arrotondat\w*)|"
    r"spalla\s+rotonda|"
    r"cifosi\s+(?:in\s+avanti|anteriore)(?:\s+del){0,2}\s+(?:collo|cervicale)|"
    r"dimensione\s+verticale.{0,80}(?:ridott\w*|deficit)|"
    r"(?:ridott\w*|deficit).{0,40}dimensione\s+verticale|"
    r"(?:mi\s+)?apri\s+la\s+bocca|"
    r"spalancare\s+la\s+bocca|"
    r"apertura\s+(?:massima\s+)?(?:della\s+)?bocca|"
    r"(?:estensione|distensione)\s+(?:del\s+)?ginocchio.{0,40}"
    r"(?:manca\s+ancora|accorciat\w*|non\s+completa)|"
    r"(?:manca\s+ancora|accorciat\w*|non\s+completa).{0,40}"
    r"(?:estensione|ginocchio)|"
    r"allungare\s+(?:il\s+)?ginocchio.{0,30}(?:manca|accorciat|dolore)"
    r")\b"
)

# Manovre d'esame (istruzione clinico → finding, non dominio sintomatico)
_RX_MANEUVER = re.compile(
    r"(?i)\b(?:"
    r"(?:allunga|allungare|stendi|stendere)\s+(?:il|la)\s+"
    r"(?:ginocchio|braccio|gamba|collo)|"
    r"spinge(?:re)?\s+(?:col|con\s+il)\s+(?:piede|braccio|ginocchio)|"
    r"(?:flessione|estensione|abduzione|rotazione)\s+"
    r"(?:resistit\w*|attiva|passiva|doloros\w*)|"
    r"mobilit[aà]\s+(?:attiva|passiva)\s+(?:della\s+)?(?:spalla|anca|cervicale|collo)"
    r")\b"
)

# Contesto clinico (esame) vs narrazione paziente / anamnesi dialogata
_RX_CLINICO_CTX = re.compile(
    r"(?i)\b(?:"
    r"clinico|in\s+seduta|osserv[oa]|vedo|noto|palp|rom\b|test\b|"
    r"positivo|negativo|alla\s+palpazione|tender|tart\b|"
    r"manovra|resistit|allunga|allungare|stendere|spinge|"
    r"valgism|apri\s+la\s+bocca|spalancare|dimensione\s+verticale|"
    r"rotazione\s+del\s+bacino|parametro"
    r")\b"
)

# Tag diarizzazione ASR — non sono dump; vanno strippati prima del giudizio
_RX_DIARIZATION_TAG = re.compile(
    r"\[(?:Paziente|Clinico|Operatore|Indirizzo|Struttura|Terapista)\]"
)

_RX_DIALOGUE_ANAMNESIS = re.compile(
    r"(?i)\b(?:"
    r"da\s+quanto\s+tempo|mi\s+spiega|che\s+succede|"
    r"ci\s+combatto|partiamo|mi\s+dica|come\s+va\b|"
    r"allora\s+intanto|ok\?\s*$"
    r")\b"
)

_RX_PATIENT_SYMPTOM_VOICE = re.compile(
    r"(?i)\b(?:"
    r"riferisce|con\s+dolori|mi\s+fa\s+male|ho\s+dolore|fa\s+male|"
    r"fastidio|parestes|addorment|peggio\s+di\s+notte|dolori\s+alla\s+notte"
    r")\b"
)

_RX_PALP = re.compile(
    r"(?i)\b(?:"
    r"palpazione|palpando|alla\s+palpazione|tender\s+point|punti?\s+tender|"
    r"dolorabilit[aà]\s+(?:alla\s+)?palp|"
    r"tart\s*[tarr]?\s*[:=\s]*\d|tc\s*[:=]\s*\d|"
    r"palpazione\s+\w+\s+tender"
    r")\b"
)

_RX_OBS_MOVE = re.compile(
    r"(?i)\b(?:"
    r"(?:vedo|osserv[oa]|noto)\s+(?:che\s+)?|"
    r"in\s+seduta\s+(?:si\s+)?(?:nota|osserv)|"
    r"allunga\s+(?:il|la)\s+\w+|"
    r"spinge\s+(?:col|con\s+il)\s+"
    r")\b"
)

# --- Imaging / documento ---
_RX_IMAGING = re.compile(
    r"(?i)\b(?:"
    r"(?:risonanza|rm(?:n)?|tac|tc|rx|radiograf\w*|ecografia|eco)\b|"
    r"referto|refert[oa]|secondo\s+(?:la\s+)?(?:rm|tac|rx)"
    r")"
)
_RX_DOC_REF = re.compile(
    r"(?i)\b(?:referto|refert[oa]|secondo\s+(?:il|la)\s+referto|"
    r"dalla\s+(?:rm|tac|rx)|riporta\s+la\s+(?:rm|tac))\b"
)

# --- A: interpretazione ---
_RX_INTERP = re.compile(
    r"(?i)\b(?:"
    r"ipotizz[oa]|sospett[oa]|potrebbe\s+(?:essere|trattarsi)|"
    r"compatibile\s+con|sembrerebbe|possibile\s+componente|"
    r"quadro\s+(?:di|suggestivo)|suggestivo\s+di"
    r")\b"
)

# --- P: treatment done vs plan ---
_RX_TREAT_DONE = re.compile(
    r"(?i)\b(?:"
    r"(?:oggi\s+)?(?:ho\s+)?(?:trattato|lavorato\s+su|manipolat[oa]|mobilizzat[oa])|"
    r"oggi\s+(?:\w+\s+){0,4}(?:ho\s+)?trattat\w*|"
    r"in\s+seduta\s+(?:ho\s+)?(?:fatto|lavorato|trattato)|"
    r"tecniche?\s+(?:di\s+)?(?:mobilizzazione|manipolazione)|"
    r"eseguit[oa]\s+(?:oggi|in\s+seduta)"
    r")\b"
)

_RX_TREAT_PLAN = re.compile(
    r"(?i)\b(?:"
    r"prossima\s+seduta|a\s+domicilio|esercizi?\s+(?:da\s+fare|a\s+casa)|"
    r"rivalutaz\w*|controllo\s+tra|tra\s+\d+\s+(?:settiman|giorn|mes)|"
    r"programma(?:mo|re)?|follow[\s\-]?up|ci\s+rivediamo"
    r")\b"
)

# --- ASR anatomy / vertebral ---
_RX_VERTEBRA_GARBLED = re.compile(
    r"(?i)\b(?:L|C|D|T)\s*([0-9]{1,2})\s*[.\-]?\s*(?:L|C|D|T)?\s*([0-9]{2,})\b"
)
_RX_TORACO_ASR = re.compile(
    r"(?i)\b(?:fascia\s+)?tora[\w]*\s*colomb\w*|fascia\s+tora\b|toraco[\s\-]?colomb"
)

# Farmaci: assume/prende + token; dose esplicita = meno ambiguo
_RX_DRUG_TAKE = re.compile(
    r"(?i)\b(?:prende|assume|assumendo|sta\s+prendendo)\s+"
    r"(?:anche\s+)?(?:il|la|lo|un['a]?)?\s*([A-Za-zÀ-ÿ]{3,24})"
    r"(?:\s+(\d+(?:[.,]\d+)?)\s*(mg|mcg|g|cpr))?"
)

# Token che sembrano ASR non-farmaco (corpus-general, non nomi paziente)
_RX_DRUG_ASR_NOISE = re.compile(
    r"(?i)^(?:bulldog|mugiano|escort|cittadine|labcopsi|formina|me\s*formina)$"
)

_KNOWN_DRUG_STEMS = (
    "euthyrox",
    "eutirox",
    "metformin",
    "tachipirin",
    "ibuprofen",
    "oki",
    "moment",
    "brufen",
    "cortison",
    "prednison",
    "enoxaparin",
    "cardioaspirin",
    "omeprazol",
    "pantoprazol",
)

_RX_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


def _strip_diarization_tags(span: str) -> str:
    """Rimuove tag speaker ASR; non sono segnale di dump."""
    s = _RX_DIARIZATION_TAG.sub(" ", str(span or ""))
    return re.sub(r"\s+", " ", s).strip()


def _looks_like_asr_dump_span(span: str) -> bool:
    s = _strip_diarization_tags(span)
    if not s:
        return False
    if re.search(r"\b\d{1,2}:\d{2}\b", s):
        return True
    if _RX_DIALOGUE_ANAMNESIS.search(s):
        return True
    fillers = len(re.findall(r"(?i)\b(?:allora|quindi|ecco|va\s+bene|ok|mmm)\b", s))
    if fillers >= 3 and len(s) > 100:
        return True
    if len(s) > 160 and s.count(" ") > 35:
        # prosa dialogo troppo lunga per un atomo clinico
        return True
    return False


def _looks_like_patient_symptom_for_o(span: str) -> bool:
    """Sintomi in voce paziente / anamnesi → mai dest=O (anche se matchano ROM)."""
    s = str(span or "")
    if not s:
        return False
    if _RX_DIALOGUE_ANAMNESIS.search(s):
        return True
    # Narrazione sintomo senza marker esame clinico
    if _RX_PATIENT_SYMPTOM_VOICE.search(s) and not _RX_CLINICO_CTX.search(s):
        return True
    # Mix tipico: dolore/notte + limitazione nel pezzo anamnestico
    if re.search(r"(?i)\b(?:dolori?\s+alla\s+notte|da\s+quanto)\b", s):
        if not re.search(r"(?i)\b(?:in\s+seduta|osserv|clinico|palp|test\s+\w+\s+positiv)\b", s):
            return True
    return False


def _compact_o_label(span: str, match: str, *, max_len: int = 110) -> str:
    """Label O compatto intorno al marker clinico — rifiuta dump paragrafo."""
    s = re.sub(r"\s+", " ", str(span or "")).strip()
    m = str(match or "").strip()
    if not s:
        return ""
    if _looks_like_asr_dump_span(s) or _looks_like_patient_symptom_for_o(s):
        return ""
    # Test nominato / esito: etichetta tipizzata corta (no dump dialogo)
    named = re.search(
        r"(?i)\b(?:test\s+(?:di\s+)?(?:jobe|las[eè]gue|spurling|neer|hawkins|"
        r"thomas|ober|faber|phalen|tinel|empty\s+can|drop\s+arm)|"
        r"(?:jobe|las[eè]gue|spurling|neer|hawkins))\b"
        r".{0,20}\b(?:positivo|negativo|pos\.|neg\.)?",
        s,
    )
    if named:
        core = re.sub(r"\s+", " ", named.group(0)).strip(" ,.;:")
        if not re.search(r"(?i)positivo|negativo|pos\.|neg\.", core):
            pol = re.search(r"(?i)\b(?:positivo|negativo)\b", s)
            if pol:
                core = f"{core} {pol.group(0).lower()}"
        anat = _anatomy_near(s)
        if anat and anat.lower() not in core.lower():
            core = f"{core} ({anat})"
        return core[:max_len]
    # «questo è un test positivo» → atomo corto + indizio clinico se attestato
    gen_test = re.search(
        r"(?i)\b(?:questo\s+(?:è\s+)?(?:un\s+)?)?test\s+(?:positivo|negativo)\b",
        s,
    )
    if gen_test:
        pol = "positivo" if re.search(r"(?i)positiv", gen_test.group(0)) else "negativo"
        hint = ""
        # Preferisci impingement se ASR «impeachment/impegiment»; evita «conflitto
        # coloniale» nudo (garble tipico di subacromiale).
        if re.search(r"(?i)\b(?:impingement|impegiment|impeach(?:ment)?)\b", s):
            hint = " — conflitto/impingement"
        elif re.search(r"(?i)\bconflitto\s+colonial\w*\b", s):
            hint = " — conflitto (ASR)"
        else:
            hm = re.search(
                r"(?i)\b(?:conflitto|cuffia|tendinopat\w*|"
                r"radicolop\w*|irritaz\w*)\b",
                s,
            )
            if hm:
                hint = f" — {hm.group(0).lower()}"
        anat = _anatomy_near(s)
        prefix = f"{anat}: " if anat else ""
        return f"{prefix}Test {pol}{hint}"[:max_len]
    # Se lo span è già breve e denso, usalo
    if len(s) <= max_len and _clinically_compact(s, min_hits=1):
        return s
    # Finestra stretta sul match
    idx = s.lower().find(m.lower()) if m else -1
    if idx >= 0:
        lo = max(0, idx - 20)
        hi = min(len(s), idx + len(m) + 40)
        chunk = s[lo:hi].strip(" ,.;:")
        if lo > 0:
            chunk = chunk.lstrip("abcdefghijklmnopqrstuvwxyzàèéìòù ")
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if chunk and not _looks_like_asr_dump_span(chunk) and not _looks_like_patient_symptom_for_o(chunk):
            # taglia filler dialogo residuo a sinistra
            chunk = re.sub(
                r"(?i)^(io\s+vado\s+\w+\s+quindi\s+|quindi\s+|allora\s+)+",
                "",
                chunk,
            ).strip()
            if len(chunk.split()) <= 18:
                return chunk[:max_len]
    # Fallback: prima clausola clinica corta
    for part in re.split(r"[,;]", s):
        part = part.strip()
        if 12 <= len(part) <= max_len and _RX_CLINICO_CTX.search(part):
            if not _looks_like_patient_symptom_for_o(part) and len(part.split()) <= 16:
                return part
    return ""


def extract_exam_treatment_facts(grezzo: str) -> List[ClinicalFact]:
    """Estrae fatti O/A/P/ignore da marker corpus-general sul grezzo."""
    tr = str(grezzo or "")
    if len(tr.strip()) < 20:
        return []
    facts: List[ClinicalFact] = []
    seen: set = set()

    for kind, rx, builder in (
        (FactKind.TEST, _RX_TEST, _build_test),
        (FactKind.LIMITATION, _RX_ROM_LIMIT, _build_rom),
        (FactKind.PALPATION, _RX_PALP, _build_palp),
        (FactKind.FINDING, _RX_STRUCT_OBS, _build_struct_obs),
        (FactKind.FINDING, _RX_GAIT_OBS, _build_gait_obs),
        (FactKind.FINDING, _RX_MANEUVER, _build_maneuver),
        (FactKind.IMAGING, _RX_IMAGING, _build_imaging),
        (FactKind.INTERPRETATION, _RX_INTERP, _build_interp),
        (FactKind.TREATMENT_DONE, _RX_TREAT_DONE, _build_treat_done),
        (FactKind.TREATMENT_PLAN, _RX_TREAT_PLAN, _build_treat_plan),
    ):
        for m in rx.finditer(tr):
            span = _sentence_around(tr, m.start(), m.end())
            if not span or len(span) < 8:
                continue
            if _looks_like_asr_dump_span(span):
                continue
            # Fatti O: mai span di sintomi paziente / dialogo anamnestico
            if kind in (
                FactKind.TEST,
                FactKind.LIMITATION,
                FactKind.PALPATION,
                FactKind.FINDING,
            ) and _looks_like_patient_symptom_for_o(span):
                continue
            key = (kind.value, span[:80].lower())
            if key in seen:
                continue
            seen.add(key)
            fact = builder(span, m.group(0), start=m.start(), end=m.end())
            if fact:
                facts.append(fact)

    # ASR vertebral / fascia → always needs_review, often ignore for O certainty
    for m in _RX_VERTEBRA_GARBLED.finditer(tr):
        quote = m.group(0)
        key = ("asr_vert", quote.lower())
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            ClinicalFact(
                fact_id="",
                kind=FactKind.FINDING,
                section_affinity=SectionAffinity.O,
                label=f"Livello vertebrale ASR non affidabile ({quote})",
                text_norm=f"Livello vertebrale ASR non affidabile ({quote})",
                text_raw=quote,
                source=FactSource.INCERTO,
                dest=FactDest.IGNORE,
                confidence=0.25,
                needs_review=True,
                ambiguity_reason="vertebral_level_asr_garbled",
                evidence=[EvidenceSpan(quote=quote, start=m.start(), end=m.end(), confidence=0.3)],
                extractor="detector_exam",
                must_appear=True,
            )
        )

    for m in _RX_TORACO_ASR.finditer(tr):
        quote = m.group(0)
        key = ("asr_tora", quote.lower())
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            ClinicalFact(
                fact_id="",
                kind=FactKind.PALPATION,
                section_affinity=SectionAffinity.O,
                label="Reperto fascia / regione toraco-lombare (ASR dubbio)",
                text_norm="Reperto fascia / regione toraco-lombare (ASR dubbio)",
                text_raw=quote,
                anatomy_ref="lombare",
                source=FactSource.INCERTO,
                dest=FactDest.O,
                confidence=0.3,
                needs_review=True,
                ambiguity_reason="fascia_toraco_lombare_asr",
                evidence=[EvidenceSpan(quote=quote, start=m.start(), end=m.end(), confidence=0.3)],
                extractor="detector_exam",
                attributes={"o_slot": "segni"},
            )
        )

    # Farmaci: solo noti / ASR-noise / con dose — no filler («qualcosa», «vivo»)
    _DRUG_STOP = {
        "anche",
        "ancora",
        "sempre",
        "solo",
        "poi",
        "dopo",
        "prima",
        "degli",
        "delle",
        "antinfiammatori",
        "fans",
        "farmaci",
        "farmaco",
        "qualcosa",
        "qualche",
        "vivo",
        "vita",
        "cose",
        "cosa",
        "questo",
        "questa",
        "tutto",
        "tutti",
        "sempre",
        "molto",
        "poco",
    }
    for m in _RX_DRUG_TAKE.finditer(tr):
        name = str(m.group(1) or "").strip()
        if not name or name.lower() in _DRUG_STOP:
            continue
        dose = ""
        if m.group(2) and m.group(3):
            dose = f"{m.group(2)} {m.group(3)}"
        name_l = name.lower()
        asr_noise = bool(_RX_DRUG_ASR_NOISE.match(name_l))
        known = any(stem in name_l for stem in _KNOWN_DRUG_STEMS)
        # Scarta token generici non clinici senza dose e senza pattern ASR noto
        if not known and not asr_noise and not dose:
            # Capitalized unknown + nearby «farmaco/prende» → review ASR
            if not name[0].isupper():
                continue
            asr_noise = True
        key = ("drug", name.lower(), dose)
        if key in seen:
            continue
        seen.add(key)
        reasons = []
        if asr_noise or not known:
            reasons.append("drug_name_asr_unclear")
        if not dose:
            reasons.append("drug_dosage_unclear")
        if known and dose:
            reasons = []
        span = _sentence_around(tr, m.start(), m.end())
        if _looks_like_asr_dump_span(span) and not (known or asr_noise):
            continue
        label = f"Terapia farmacologica: {name}" + (f" {dose}" if dose else "")
        # Nome ASR dubbio → solo verifica (dest=ignore), mai Storia certa
        asr_unclear = "drug_name_asr_unclear" in reasons
        certain = bool(known and dose and not asr_noise and not reasons)
        facts.append(
            ClinicalFact(
                fact_id="",
                kind=FactKind.DRUG,
                section_affinity=SectionAffinity.APR,
                label=label,
                text_norm=label,
                text_raw=m.group(0),
                source=(
                    FactSource.PAZIENTE
                    if (known and not asr_noise and not asr_unclear)
                    else FactSource.INCERTO
                ),
                dest=FactDest.IGNORE if asr_unclear else FactDest.S,
                confidence=0.7 if certain else 0.35,
                needs_review=bool(reasons),
                ambiguity_reason=";".join(reasons),
                evidence=[
                    EvidenceSpan(
                        quote=(span[:120] if not _looks_like_asr_dump_span(span) else m.group(0)),
                        start=m.start(),
                        end=m.end(),
                        confidence=0.5,
                    )
                ],
                extractor="detector_exam",
                attributes={"dosage": dose} if dose else {},
                must_appear=not asr_unclear,
            )
        )

    return facts


def _clinically_compact(span: str, *, min_hits: int = 1) -> bool:
    """Rifiuta chunk dialogo lunghi con scarsa densità clinica (corpus-general)."""
    s = re.sub(r"\s+", " ", str(span or "")).strip()
    if not s or len(s) < 8:
        return False
    hits = len(
        re.findall(
            r"(?i)\b(?:"
            r"trattat|mobilizz|manipol|tecnica|cervical|lomb|spalla|ginocch|"
            r"anca|rom|test|palp|ipotizz|sospett|componente|quadro|irritaz|"
            r"infiamma|compenso|mandibol|mastic|deambul|zoppic|andatura|"
            r"manovra|flessione|estensione|abduzione|osserv"
            r")\w*\b",
            s,
        )
    )
    words = max(1, len(s.split()))
    if hits < min_hits:
        return False
    # Dialogo ASR lungo: densità clinica troppo bassa
    if words >= 18 and (hits / words) < 0.12:
        return False
    if len(s) > 140 and hits < 2:
        return False
    return True


def _sentence_around(text: str, start: int, end: int, *, max_len: int = 180) -> str:
    left = text.rfind(".", 0, start)
    left = 0 if left < 0 else left + 1
    right = text.find(".", end)
    if right < 0:
        right = min(len(text), end + 80)
    else:
        right = right + 1
    chunk = text[left:right].strip()
    if len(chunk) > max_len:
        chunk = text[max(0, start - 40) : min(len(text), end + 80)].strip()
    return re.sub(r"\s+", " ", chunk)[:max_len]


def _anatomy_near(span: str) -> str:
    low = span.lower()
    # Ordine: match più specifici prima (ATM/bocca prima di generici)
    for tok, ref in (
        ("dimensione verticale", "mandibola"),
        ("apertura della bocca", "mandibola"),
        ("apri la bocca", "mandibola"),
        ("spalancare la bocca", "mandibola"),
        ("bocca", "mandibola"),
        ("mandibola", "mandibola"),
        ("masticazione", "masticazione"),
        ("bacino", "sacro"),
        ("clavicola", "spalla"),
        ("scapola", "spalla"),
        ("cervicale", "cervicale"),
        ("lombare", "lombare"),
        ("spalla", "spalla"),
        ("ginocchio", "ginocchio"),
        ("anca", "anca"),
        ("gomito", "gomito"),
        ("polso", "polso"),
        ("piede", "piede"),
        ("mano", "mano"),
        ("toracica", "toracica"),
        ("collo", "cervicale"),
    ):
        if tok in low:
            return resolve_anatomy_ref(ref) or ref
    return ""


def _lat_near(span: str) -> Laterality:
    low = span.lower()
    has_r = bool(re.search(r"\b(?:destr[oaie]|\bdx\b|a\s+destra)\b", low))
    has_l = bool(re.search(r"\b(?:sinistr[oaie]|\bsx\b|a\s+sinistra)\b", low))
    if has_r and has_l:
        return Laterality.UNSPECIFIED  # non inventare bilaterale
    if has_r:
        return Laterality.RIGHT
    if has_l:
        return Laterality.LEFT
    return Laterality.UNSPECIFIED


def _build_test(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_patient_symptom_for_o(span) or _looks_like_asr_dump_span(span):
        return None
    label = _compact_o_label(span, match) or span[:110]
    if not label or _looks_like_patient_symptom_for_o(label):
        return None
    anat = _anatomy_near(span) or _anatomy_near(label)
    asr_garble = bool(
        re.search(
            r"(?i)\bconflitto\s+colonial\w*\b|\bimpeach(?:ment)?\b|\bimpegiment\b",
            span,
        )
    )
    return ClinicalFact(
        fact_id="",
        kind=FactKind.TEST,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.55 if asr_garble else 0.7,
        needs_review=asr_garble,
        ambiguity_reason="anatomy_asr_garbled" if asr_garble else None,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.7)],
        extractor="detector_exam",
        attributes={"o_slot": "segni"},
    )


def _build_rom(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_patient_symptom_for_o(span) or _looks_like_asr_dump_span(span):
        return None
    # ROM O richiede contesto clinico (seduta/osservazione/ROM), non solo «limitato» in anamnesi
    if not _RX_CLINICO_CTX.search(span) and not re.search(
        r"(?i)\b(?:in\s+seduta|rom\b|osserv|clinico)\b", span
    ):
        # eccezione: frase corta tipizzata «limitazione del movimento X» senza dialogo
        if len(span.split()) > 14 or _RX_PATIENT_SYMPTOM_VOICE.search(span):
            return None
    label = _compact_o_label(span, match) or ""
    if not label:
        return None
    anat = _anatomy_near(span) or _anatomy_near(label)
    return ClinicalFact(
        fact_id="",
        kind=FactKind.LIMITATION,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.7,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.7)],
        extractor="detector_exam",
        attributes={"o_slot": "limitazioni"},
    )


def _build_palp(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_patient_symptom_for_o(span) or _looks_like_asr_dump_span(span):
        return None
    label = _compact_o_label(span, match) or span[:110]
    if not label or _looks_like_patient_symptom_for_o(label):
        return None
    anat = _anatomy_near(span) or _anatomy_near(label)
    tart_ok = bool(re.search(r"(?i)tart\s*[tarr]?\s*[:=\s]*\d|tc\s*[:=]\s*\d|/\s*3", span))
    needs = not tart_ok and bool(re.search(r"(?i)\btart\b", span))
    return ClinicalFact(
        fact_id="",
        kind=FactKind.PALPATION,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.55 if needs else 0.7,
        needs_review=needs,
        ambiguity_reason="tart_scale_not_explicit" if needs else "",
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.65)],
        extractor="detector_exam",
        attributes={"o_slot": "segni", "structural": tart_ok},
    )


def _typed_struct_label(span: str, match: str) -> Tuple[str, str]:
    """Ritorna (label compatta, anatomy_ref hint) per rilievi strutturali ASR.

    Classifica **prima dal match** (non dallo span intero): uno stesso periodo
    ASR può contenere valgismo+bacino+spalla; ogni hit deve restare atomico.
    """
    s = _strip_diarization_tags(span)
    m = str(match or "")
    # Lateralità: preferisci finestra stretta sul match, poi span
    m_ctx = m
    try:
        idx = s.lower().find(m.lower()) if m else -1
        if idx >= 0:
            m_ctx = s[max(0, idx - 30) : min(len(s), idx + len(m) + 50)]
    except Exception:
        m_ctx = m
    lat = _lat_near(m_ctx) or _lat_near(s)
    side = (
        " destro"
        if lat == Laterality.RIGHT
        else (" sinistro" if lat == Laterality.LEFT else "")
    )
    side_a = (
        " a destra"
        if lat == Laterality.RIGHT
        else (" a sinistra" if lat == Laterality.LEFT else "")
    )

    # --- priorità sul match tipizzato ---
    if re.search(r"(?i)rotazione\s+del\s+bacino", m):
        gradi = re.search(r"(?i)(\d+)\s+grad[oi]", m + " " + m_ctx)
        gtxt = f" di {gradi.group(1)} gradi" if gradi else ""
        return f"Rotazione del bacino{gtxt}{side_a}".strip(), "sacro"

    if re.search(r"(?i)dimensione\s+verticale", m):
        return f"Riduzione della dimensione verticale{side_a}".strip(), "mandibola"

    if re.search(r"(?i)valgism", m):
        # Lateralità sul ginocchio tipizzato (evita ambiguità «verso sinistra» del bacino
        # nello stesso periodo ASR).
        g_lat = ""
        if re.search(r"(?i)ginocchio\s+sinistr|sinistr\w*\s+ginocchio", m_ctx):
            g_lat = " sinistro"
        elif re.search(r"(?i)ginocchio\s+destr|destr\w*\s+ginocchio", m_ctx):
            g_lat = " destro"
        elif side:
            g_lat = side
        parm = re.search(
            r"(?i)(?:parametro\s+che\s+[eè]\s+|invece\s+di\s+|vs\s+)(\d+)"
            r".{0,40}?(\d+)",
            s,
        )
        extra = f" (parametro {parm.group(1)} vs {parm.group(2)})" if parm else ""
        lab = f"Valgismo ginocchio{g_lat}{extra}".strip()
        return lab, "ginocchio"

    if re.search(
        r"(?i)(?:apri|spalancare|apertura)\s+(?:massima\s+)?(?:la\s+|della\s+)?bocca",
        m,
    ):
        pain = bool(re.search(r"(?i)\b(?:male|dolor|resist)", s))
        bilat = bool(
            re.search(r"(?i)\b(?:tutte\s+e\s+due|bilateral|entrambi)\b", s)
        )
        lab = "Apertura della bocca"
        if pain:
            lab += " dolorosa"
        if bilat:
            lab += " bilateralmente"
        elif side_a:
            lab += side_a
        return lab, "mandibola"

    if re.search(r"(?i)spalla\s+(?:destra|sinistra|dx|sx)\s+pi[uù]\s+alta", m):
        which = "destra" if re.search(r"(?i)destr|dx", m) else "sinistra"
        return f"Spalla {which} più alta", "spalla"

    if re.search(r"(?i)spalle?\s+(?:ruotat|arrotolat|arrotondat)|spalla\s+rotonda", m):
        return "Spalle ruotate/arrotolate (assetto osservato)", "spalla"

    if re.search(r"(?i)cifosi", m):
        return "Cifosi anteriore del collo (blando/osservato)", "cervicale"

    if re.search(
        r"(?i)(?:estensione|distensione|allungare|ginocchio|manca|accorciat)",
        m,
    ) and re.search(r"(?i)ginocchio|estensione|allungare", m + " " + m_ctx):
        return f"Limitazione nella completa estensione del ginocchio{side}".strip(), "ginocchio"

    # Fallback: pattern sullo span solo se il match non era tipizzato
    if re.search(r"(?i)valgism", s):
        return f"Valgismo ginocchio{side}".strip(), "ginocchio"
    lab = _compact_o_label(s, match, max_len=90) or ""
    return lab, _anatomy_near(s)


def _build_struct_obs(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    """Rilievo strutturale tipizzato (valgismo, ATM, assetto) → O, mai HPI puro."""
    if _looks_like_asr_dump_span(span):
        return None
    # HPI puro senza marker esame/strutturale → out
    if _looks_like_patient_symptom_for_o(span) and not re.search(
        r"(?i)\b(?:valgism|bacino|dimensione\s+verticale|apri\s+la\s+bocca|"
        r"spalancare|apertura\s+(?:della\s+)?bocca|parametro|grad[oi])\b",
        span,
    ):
        return None
    label, anat_hint = _typed_struct_label(span, match)
    if not label or len(label.split()) >= 22:
        return None
    if _looks_like_patient_symptom_for_o(label):
        return None
    anat = anat_hint or _anatomy_near(span) or _anatomy_near(label)
    # LIMITATION vs FINDING: estensione incompleta / valgismo → limitazioni slot
    is_lim = bool(
        re.search(
            r"(?i)(?:limitazione|estensione|valgism|apertura\s+(?:della\s+)?bocca)",
            label,
        )
    )
    return ClinicalFact(
        fact_id="",
        kind=FactKind.LIMITATION if is_lim else FactKind.FINDING,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.7,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.7)],
        extractor="detector_exam",
        attributes={
            "o_slot": "limitazioni" if is_lim else "segni",
            "obs": "struct",
        },
    )


def _build_gait_obs(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    """Deambulazione / andatura / assetto osservati — solo con marker clinico."""
    if _looks_like_patient_symptom_for_o(span) or _looks_like_asr_dump_span(span):
        return None
    # Evita piano terapeutico («durante la deambulazione» in elenco esercizi)
    if re.search(
        r"(?i)\b(?:esercizi?|prossima\s+seduta|tecniche?\s+di|programm)\b",
        span,
    ):
        return None
    if not _RX_CLINICO_CTX.search(span) and not re.search(
        r"(?i)\b(?:zoppic|andatura\s+alterat|deambulazione\s+(?:zoppic|asimmetr))\b",
        span,
    ):
        return None
    label = _compact_o_label(span, match, max_len=100) or ""
    if not label:
        # Atom tipizzato da match
        if re.search(r"(?i)zoppic", match + " " + span):
            lat = _lat_near(span)
            side = (
                " a destra"
                if lat == Laterality.RIGHT
                else (" a sinistra" if lat == Laterality.LEFT else "")
            )
            label = f"Deambulazione zoppicante{side}".strip()
        elif re.search(r"(?i)deambul|andatura", match):
            label = "Andatura/deambulazione osservata in esame"
        elif re.search(r"(?i)spalla\s+(?:pi[uù]\s+alta|rotonda)|cifosi|scoliosi", span):
            label = _compact_o_label(span, match, max_len=90) or "Assetto osservato in seduta"
        else:
            return None
    if _looks_like_patient_symptom_for_o(label) or len(label.split()) >= 20:
        return None
    anat = _anatomy_near(span) or _anatomy_near(label)
    return ClinicalFact(
        fact_id="",
        kind=FactKind.FINDING,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.65,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.65)],
        extractor="detector_exam",
        attributes={"o_slot": "segni", "obs": "gait"},
    )


def _build_maneuver(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    """Manovra d'esame (istruzione) → finding O tipizzato, non dump dialogo."""
    if _looks_like_patient_symptom_for_o(span) or _looks_like_asr_dump_span(span):
        return None
    # Richiede contesto esame / istruzione clinico, non narrazione ADL paziente
    if re.search(r"(?i)\b(?:mi\s+fa\s+male|quando\s+(?:cammino|salgo)|a\s+casa)\b", span):
        return None
    # Bare therapist teaching verbs are commands, not findings (851 hybrid O).
    mnorm0 = re.sub(r"\s+", " ", str(match or "")).strip()
    if re.search(
        r"(?i)^(?:e\s+)?(?:stendi|distendi|spingi|allunga)\b",
        mnorm0,
    ) and not re.search(
        r"(?i)\b(?:limit|dolor|rigid|positivit|negativit|evoca)\w*\b",
        span,
    ):
        return None
    label = _compact_o_label(span, match, max_len=90) or ""
    if not label:
        mnorm = mnorm0
        anat = _anatomy_near(span) or _anatomy_near(mnorm)
        if anat:
            label = f"Manovra d'esame: {mnorm[:50]} ({anat})"
        else:
            label = f"Manovra d'esame: {mnorm[:60]}"
    if re.search(
        r"(?i)manovra\s+d['\u2019]?esame\s*:\s*(?:stendi|distendi|spingi|allunga)\b",
        label,
    ):
        return None
    if len(label.split()) >= 18 or _looks_like_patient_symptom_for_o(label):
        return None
    anat = _anatomy_near(span) or _anatomy_near(label)
    # Mobilità attiva/passiva → slot limitazioni se c'è limit/dolor
    slot = "segni"
    if re.search(r"(?i)\b(?:limit|ridott|doloros)\b", span) and re.search(
        r"(?i)\b(?:mobilit|rom|flessione|estensione|abduzione)\b", span
    ):
        slot = "limitazioni"
        kind = FactKind.LIMITATION
    else:
        kind = FactKind.FINDING
    return ClinicalFact(
        fact_id="",
        kind=kind,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=anat,
        laterality=_lat_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.O,
        confidence=0.6,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.6)],
        extractor="detector_exam",
        attributes={"o_slot": slot, "obs": "maneuver"},
    )


def _build_imaging(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    # Evita doppio conteggio path-of-care «ha fatto risonanza» come O imaging
    # se è solo percorso cure paziente senza referto
    if re.search(r"(?i)\b(?:ho\s+fatto|ha\s+fatto|fatto\s+una)\s+(?:rm|risonanza|tac)", span):
        if not _RX_DOC_REF.search(span):
            return None  # path of care → lasciato a S detectors
    if _looks_like_asr_dump_span(span):
        return None
    has_ref = bool(_RX_DOC_REF.search(span))
    # Senza ref chiaro: non creare atomo O da sola menzione imaging (path-of-care / dialogo)
    if not has_ref:
        return None
    # Label compatto: non dump dialogo
    label = re.sub(r"\s+", " ", span).strip()[:120]
    return ClinicalFact(
        fact_id="",
        kind=FactKind.IMAGING,
        section_affinity=SectionAffinity.O,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=_anatomy_near(span),
        source=FactSource.DOCUMENTO,
        dest=FactDest.O,
        confidence=0.65,
        needs_review=False,
        ambiguity_reason="",
        evidence=[EvidenceSpan(quote=span[:120], start=start, end=end, confidence=0.6)],
        extractor="detector_exam",
        attributes={"o_slot": "note", "doc_ref": "referto"},
    )


def _build_interp(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_asr_dump_span(span):
        return None
    # Richiede marker clinico + (anatomia o termine diagnostico); evita filler dialogo
    if not re.search(
        r"(?i)\b(?:ipotizz|sospett|compatibile\s+con|componente|quadro|"
        r"tendinopat|irritaz|infiamma|disfunzion|compenso)\w*\b",
        span,
    ):
        return None
    if not _clinically_compact(span, min_hits=1):
        return None
    label = re.sub(r"\s+", " ", span).strip()[:140]
    return ClinicalFact(
        fact_id="",
        kind=FactKind.INTERPRETATION,
        section_affinity=SectionAffinity.A,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=_anatomy_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.A,
        confidence=0.5,
        needs_review=True,
        ambiguity_reason="interpretation_hypothesis_only",
        evidence=[EvidenceSpan(quote=span[:120], start=start, end=end, confidence=0.5)],
        extractor="detector_exam",
    )


def _build_treat_done(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_asr_dump_span(span):
        return None
    # Atom P eseguito: marker temporale/tecnica + verbo trattamento; niente dialogo lungo
    if not re.search(
        r"(?i)\b(?:oggi|in\s+seduta|tecniche?\s+di)\b",
        span,
    ):
        return None
    if not re.search(
        r"(?i)\b(?:trattato|lavorato|manipolat|mobilizzat|tecniche?)\b",
        span,
    ):
        return None
    # Evita «maltrattata» / rumore ASR non terapeutico
    if re.search(r"(?i)\bmaltrattat", span):
        return None
    # Rumore ASR tipico non terapeutico
    if re.search(r"(?i)\b(?:pur\s+ridendo|poveraccia|maltrattat)\b", span):
        # tieni solo se anatomia + verbo chiari in finestra corta
        anat = _anatomy_near(span)
        if not anat:
            return None
        label = f"Oggi trattato {anat}"
    else:
        words = len(span.split())
        if words >= 18:
            label = _compact_o_label(span, match, max_len=100)
            if not label:
                anat = _anatomy_near(span)
                if anat and re.search(r"(?i)\btrattat", span):
                    label = f"Oggi trattato {anat}"
                else:
                    return None
        else:
            label = re.sub(r"\s+", " ", span).strip()[:120]
    if not label or not _clinically_compact(label, min_hits=1):
        return None
    # Scarta span troncati ASR (iniziano a metà frase)
    if re.match(r"^['\u2019]|^[a-zàèéìòù]{1,3}\b", label.strip()):
        return None
    return ClinicalFact(
        fact_id="",
        kind=FactKind.TREATMENT_DONE,
        section_affinity=SectionAffinity.P,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=_anatomy_near(span) or _anatomy_near(label),
        source=FactSource.CLINICO,
        dest=FactDest.P,
        confidence=0.65,
        evidence=[EvidenceSpan(quote=label[:120], start=start, end=end, confidence=0.65)],
        extractor="detector_exam",
    )


def _build_treat_plan(span: str, match: str, *, start: int, end: int) -> Optional[ClinicalFact]:
    if _looks_like_asr_dump_span(span):
        return None
    # Evita filler «ci rivediamo?» / pagamento senza piano clinico
    if re.search(r"(?i)\b(?:pagare|paga|appuntamento\?|va\s+bene\?)\b", span):
        return None
    if not re.search(
        r"(?i)\b(?:prossima\s+seduta|esercizi?|rivalutaz|controllo\s+tra|"
        r"a\s+domicilio|a\s+casa|follow|settiman|programm)\w*\b",
        span,
    ):
        return None
    label = re.sub(r"\s+", " ", span).strip()[:140]
    return ClinicalFact(
        fact_id="",
        kind=FactKind.TREATMENT_PLAN,
        section_affinity=SectionAffinity.P,
        label=label,
        text_norm=label,
        text_raw=match,
        anatomy_ref=_anatomy_near(span),
        source=FactSource.CLINICO,
        dest=FactDest.P,
        confidence=0.65,
        evidence=[EvidenceSpan(quote=span[:120], start=start, end=end, confidence=0.65)],
        extractor="detector_exam",
    )
