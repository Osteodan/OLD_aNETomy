# -*- coding: utf-8 -*-
"""Extractor L0→L1: detector-first (+ interfaccia AI JSON pronta).

Senza chiavi API usa solo ``s_clinical_inventory`` + anamnesi remota.
Nessuna nuova regex paziente-specifica.
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Dict, List, Optional

from core.soap_strangler.anatomy import (
    INVENTORY_DOMAIN_TO_ANATOMY,
    label_it,
    resolve_anatomy_ref,
)
from core.soap_strangler.schema import (
    ClinicalFact,
    EvidenceSpan,
    FactKind,
    FactSet,
    Laterality,
    SectionAffinity,
)


def grezzo_sha1(grezzo: str) -> str:
    return hashlib.sha1(str(grezzo or "").encode("utf-8", errors="ignore")).hexdigest()


def extract_factset(
    grezzo: str,
    *,
    grezzo_ref: str = "",
    ai_facts: Optional[List[Dict[str, Any]]] = None,
    prefer_ai: bool = False,
    note_cliniche: str = "",
) -> FactSet:
    """
    Estrae FactSet da grezzo (+ note cliniche opzionali).

    - Default: detector-first (inventory + APR) sul **dialogo paziente** (unmarked).
    - Note / segmenti ``⟦mic:clinico_o⟧`` / ``⟦clinico⟧`` → fatti ``source=clinico`` O/A/P.
    - Se ``ai_facts`` (JSON già parsato) è passato, li merge come ``extractor=ai_json``.
    - ``prefer_ai``: se True e ci sono ai_facts, detector resta safety-net additivo.
    """
    tr = str(grezzo or "")
    notes = str(note_cliniche or "").strip()
    sha = grezzo_sha1(tr + ("\n" + notes if notes else ""))
    facts: List[ClinicalFact] = []
    mode = "detector_first"

    if prefer_ai and ai_facts:
        mode = "ai_json+detector"
        facts.extend(_facts_from_ai_json(ai_facts))
        facts.extend(
            _facts_from_detectors(
                tr,
                skip_anatomy=set(f.anatomy_ref for f in facts if f.anatomy_ref),
                note_cliniche=notes,
            )
        )
    else:
        facts.extend(_facts_from_detectors(tr, note_cliniche=notes))
        if ai_facts:
            mode = "detector+ai_json"
            facts.extend(_facts_from_ai_json(ai_facts, skip_ids={f.fact_id for f in facts}))

    deduped = _dedupe_facts(facts)
    try:
        from core.soap_strangler.ambiguity import apply_ambiguity_flags

        deduped = apply_ambiguity_flags(deduped, grezzo=tr)
    except Exception:
        pass
    return FactSet(
        grezzo_ref=grezzo_ref or f"sha1:{sha[:12]}",
        grezzo_sha1=sha,
        facts=deduped,
        extractor_mode=mode,
        meta={
            "n_facts": len(deduped),
            "ai_provided": bool(ai_facts),
            "n_needs_review": sum(1 for f in deduped if f.needs_review),
            "has_note_cliniche": bool(notes),
        },
    )


def ai_extract_ready() -> bool:
    """True se l'ambiente sembra avere chiavi per un futuro extract AI."""
    return bool(
        os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
        or os.getenv("ANETOMY_GEMINI_API_KEY")
    )


# ---------------------------------------------------------------------------
# Detector path (riusa inventory / anamnesi — no regex nuove paziente-specifiche)
# ---------------------------------------------------------------------------

def _facts_from_detectors(
    grezzo: str,
    *,
    skip_anatomy: Optional[set] = None,
    note_cliniche: str = "",
) -> List[ClinicalFact]:
    skip = set(skip_anatomy or ())
    facts: List[ClinicalFact] = []
    tr_full = str(grezzo or "")
    notes = str(note_cliniche or "").strip()
    # S: solo dialogo unmarked (senza segmenti clinico / mic)
    try:
        from core.acquisizione_sessione import patient_dialogue_text

        tr = patient_dialogue_text(tr_full) or tr_full
    except Exception:
        tr = tr_full
    if not tr.strip() and not notes and not tr_full.strip():
        return facts
    if not tr.strip():
        tr = tr_full  # fallback: grezzo solo-clinico

    # Domini sintomatici (dialogo paziente)
    domains = set()
    try:
        from core.s_clinical_inventory import inventario_domini_sintomatici

        domains = set(inventario_domini_sintomatici(tr) or [])
    except Exception:
        domains = set()

    # Strutturato (voce HPI per dominio)
    structured: List[Dict[str, object]] = []
    try:
        from core.s_clinical_inventory import inventario_sintomi_strutturato_da_grezzo

        structured = list(inventario_sintomi_strutturato_da_grezzo(tr) or [])
    except Exception:
        structured = []

    by_dom: Dict[str, Dict[str, object]] = {}
    for row in structured:
        dom = str(row.get("dominio") or "").strip().lower()
        if dom:
            by_dom[dom] = row

    # Ordine = prima menzione nel grezzo (motivo dominante), non alfabetico
    def _dom_offset(dom: str) -> int:
        row = by_dom.get(dom) or {}
        off = row.get("offset_grezzo")
        if isinstance(off, int) and off >= 0:
            return off
        anatomy = INVENTORY_DOMAIN_TO_ANATOMY.get(dom) or resolve_anatomy_ref(dom) or dom
        m = re.search(re.escape(str(anatomy)), tr, flags=re.I)
        return m.start() if m else 10**9

    for dom in sorted(domains, key=_dom_offset):
        anatomy = INVENTORY_DOMAIN_TO_ANATOMY.get(dom) or resolve_anatomy_ref(dom)
        if not anatomy or anatomy in skip:
            continue
        row = by_dom.get(dom) or by_dom.get(
            "masticazione" if dom == "mandibolare" else ""
        ) or {}
        voce = str(row.get("voce") or "").strip()
        # Vietato stub inventario («sintomo riferito»): arricchisci da finestra grezzo
        if not voce or _is_stub_voce(voce):
            voce = _symptom_voce_from_window(tr, anatomy) or ""
        if not voce:
            # Atom minimale evidence-gated (anatomia + sintomo nearby), non stub
            voce = _minimal_symptom_atom(tr, anatomy)
        if not voce:
            continue
        lat = _laterality_near_anatomy(tr, anatomy)
        # Voce può avere lato inventato (listing ASR); l'inventario unilaterale vince.
        from core.soap_strangler.layout_text import (
            attach_laterality_once,
            laterality_side_in_text,
        )

        side = laterality_side_in_text(voce)
        # Strip lato: solo token laterality interi (mai mangiare la «a» di «spalla»).
        _rx_strip_lat = re.compile(
            r"(?i)(?:\s+a\s+(?:destra|sinistra)|\s+(?:destr[oaie]|sinistr[oaie])|"
            r"\s+(?:dx|sx))\b"
        )

        def _strip_lat_from_voce(v: str) -> str:
            v2 = _rx_strip_lat.sub("", v)
            v2 = re.sub(r"\s{2,}", " ", v2).strip(" .,")
            if v2 and not v2.endswith((".", "!", "?")):
                v2 += "."
            return v2

        if lat == Laterality.UNSPECIFIED:
            ambig = False
            try:
                from core.s_clinical_inventory import lato_dominio_ambiguo_da_grezzo

                ambig = bool(lato_dominio_ambiguo_da_grezzo(tr, anatomy or dom))
            except Exception:
                ambig = False
            # Solo se dx+sx discordanti sul lemma MSK → togli lato forzato in voce.
            # Escludi mano: lateralità parestesia ha helper dedicato (no strip exam-mix).
            _ambig_strip_ok = (anatomy or dom or "") in {
                "ginocchio",
                "spalla",
                "cervicale",
                "lombare",
                "anca",
                "piede",
            }
            if side == "conflict" or (
                ambig and side in ("right", "left") and _ambig_strip_ok
            ):
                voce = _strip_lat_from_voce(voce)
        elif side == "conflict" or (
            side == "right" and lat == Laterality.LEFT
        ) or (side == "left" and lat == Laterality.RIGHT):
            # Allinea voce al lato inventario evidence-gated
            voce = _strip_lat_from_voce(voce)
            lab_it = label_it(anatomy) or anatomy
            voce = attach_laterality_once(voce, lat, anatomy_label=lab_it)
        elif side is None and lat != Laterality.UNSPECIFIED:
            pass  # compile attacca laterality; non forzare qui
        off = row.get("offset_grezzo")
        if not isinstance(off, int):
            off = _dom_offset(dom) if _dom_offset(dom) < 10**9 else None
        quote = voce[:180]
        facts.append(
            ClinicalFact(
                fact_id="",
                kind=FactKind.SYMPTOM,
                section_affinity=SectionAffinity.S,
                label=voce,
                text_norm=voce,
                anatomy_ref=anatomy,
                laterality=lat,
                evidence=[
                    EvidenceSpan(
                        quote=quote,
                        start=int(off) if isinstance(off, int) else None,
                        confidence=0.75,
                    )
                ],
                attributes={
                    "fase": str(row.get("fase") or ""),
                    "tempo_attestato": str(row.get("tempo_attestato") or ""),
                    "inventory_domain": dom,
                },
                extractor="detector",
                source="paziente",
                dest="S",
                confidence=0.75,
            )
        )
        skip.add(anatomy)

        tempo = str(row.get("tempo_attestato") or "").strip()
        if tempo:
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.HPI_SLOT,
                    section_affinity=SectionAffinity.S,
                    label=f"Durata/onset: {tempo}",
                    text_norm=f"Durata/onset: {tempo}",
                    anatomy_ref=anatomy,
                    laterality=lat,
                    evidence=[EvidenceSpan(quote=tempo, confidence=0.7)],
                    attributes={"slot": "durata", "value": tempo},
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.7,
                )
            )

    # Path of care
    try:
        from core.s_clinical_inventory import path_cura_lines

        for line in path_cura_lines(tr) or []:
            s = str(line).strip()
            if not s:
                continue
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.PATH_OF_CARE,
                    section_affinity=SectionAffinity.S,
                    label=s,
                    text_norm=s,
                    evidence=[EvidenceSpan(quote=s[:160], confidence=0.7)],
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.7,
                )
            )
    except Exception:
        pass

    # APR
    try:
        from core.anamnesi_remota_estrazione import estrai_eventi_anamnesi_remota_da_transcript

        for line in estrai_eventi_anamnesi_remota_da_transcript(tr) or []:
            s = str(line).strip()
            if not s:
                continue
            anatomy = _anatomy_from_apr_line(s)
            lat = _laterality_from_text(s)
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.APR_EVENT,
                    section_affinity=SectionAffinity.APR,
                    label=s,
                    text_norm=s,
                    anatomy_ref=anatomy or "",
                    laterality=lat,
                    evidence=[EvidenceSpan(quote=s[:160], confidence=0.65)],
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.65,
                )
            )
    except Exception:
        pass

    # Attività / sollecitazione
    try:
        from core.s_clinical_inventory import hpi_attivita_sollecitazione_da_grezzo

        act = str(hpi_attivita_sollecitazione_da_grezzo(tr) or "").strip()
        if act:
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.ACTIVITY,
                    section_affinity=SectionAffinity.S,
                    label=act,
                    text_norm=act,
                    evidence=[EvidenceSpan(quote=act[:160], confidence=0.7)],
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.7,
                )
            )
    except Exception:
        pass

    # FANS / antinfiammatori senza recupero (HPI slot, solo se attestato)
    try:
        from core.s_clinical_inventory import _fans_senza_recupero_da_grezzo

        if _fans_senza_recupero_da_grezzo(tr):
            line = (
                "Assunzione di antinfiammatori/FANS senza recupero utile "
                "della mobilità/sintomi"
            )
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.HPI_SLOT,
                    section_affinity=SectionAffinity.S,
                    label=line,
                    text_norm=line,
                    evidence=[EvidenceSpan(quote="antinfiammatori", confidence=0.7)],
                    attributes={"slot": "fans"},
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.7,
                )
            )
    except Exception:
        pass

    # Concomitanti sistemici (vertigini, formicolio, sonno, …) — evidence-gated
    try:
        from core.s_clinical_inventory import inventario_concomitanti_da_grezzo

        conc = inventario_concomitanti_da_grezzo(tr) or {}
        for key, phrase in conc.items():
            lab = str(phrase or "").strip()
            if not lab:
                continue
            facts.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.SYMPTOM,
                    section_affinity=SectionAffinity.S,
                    label=lab,
                    text_norm=lab,
                    evidence=[EvidenceSpan(quote=lab[:160], confidence=0.7)],
                    attributes={
                        "fase": "concomitante",
                        "inventory_concomitante": str(key),
                    },
                    extractor="detector",
                    source="paziente",
                    dest="S",
                    confidence=0.7,
                    must_appear=True,
                )
            )
    except Exception:
        pass

    # HPI slots corpus-general (notte/mattina/progressione/durata finestra)
    # additivi rispetto a tempo_attestato già emesso sopra
    facts.extend(_hpi_slots_corpus(tr, anatomy_refs={f.anatomy_ref for f in facts if f.anatomy_ref}))

    # O / A / P / ASR exam markers sul dialogo unmarked (manovre in seduta)
    try:
        from core.soap_strangler.extract_exam import extract_exam_treatment_facts

        facts.extend(extract_exam_treatment_facts(tr))
    except Exception:
        pass

    # Note + segmenti mic/⟦clinico⟧ → fatti source=clinico destinati O/A/P
    try:
        from core.soap_strangler.extract_clinico_narrative import (
            extract_facts_from_clinico_sources,
        )

        facts.extend(
            extract_facts_from_clinico_sources(tr_full, note_cliniche=notes)
        )
    except Exception:
        # Compat: fallback solo segmenti mic → O
        try:
            facts.extend(_facts_from_clinico_o_segments(tr_full))
        except Exception:
            pass

    return facts


def _facts_from_clinico_o_segments(grezzo: str) -> List[ClinicalFact]:
    """
    Compat: segmenti microfono acceso → destinazione O, source clinico.

    Preferire ``extract_facts_from_clinico_sources`` (narrative O/A/P).
    """
    from core.acquisizione_sessione import SOURCE_CLINICO_O, parse_segment_spans
    from core.soap_strangler.anatomy import resolve_anatomy_ref

    out: List[ClinicalFact] = []
    for span in parse_segment_spans(grezzo):
        if str(span.get("source_segment") or "").lower() != SOURCE_CLINICO_O:
            continue
        text = str(span.get("text") or "").strip()
        if len(text) < 3:
            continue
        chunks = [c.strip() for c in re.split(r"[\n;]+", text) if c and c.strip()]
        if not chunks:
            chunks = [text]
        for chunk in chunks:
            if len(chunk) < 3:
                continue
            anatomy = ""
            try:
                for token in re.findall(r"[A-Za-zÀ-ÿ]{3,}", chunk):
                    ref = resolve_anatomy_ref(token)
                    if ref:
                        anatomy = ref
                        break
            except Exception:
                anatomy = ""
            out.append(
                ClinicalFact(
                    fact_id="",
                    kind=FactKind.FINDING,
                    section_affinity=SectionAffinity.O,
                    label=chunk[:220],
                    text_norm=chunk[:220],
                    anatomy_ref=anatomy or "",
                    laterality=Laterality.UNSPECIFIED,
                    evidence=[
                        EvidenceSpan(
                            quote=chunk[:160],
                            start=span.get("body_start")
                            if isinstance(span.get("body_start"), int)
                            else span.get("start"),
                            end=span.get("body_end")
                            if isinstance(span.get("body_end"), int)
                            else span.get("end"),
                            confidence=0.85,
                        )
                    ],
                    attributes={
                        "source_segment": SOURCE_CLINICO_O,
                        "acquisizione": "mic_on",
                    },
                    extractor="acquisizione_segment",
                    source="clinico",
                    dest="O",
                    confidence=0.85,
                )
            )
    return out


# ---------------------------------------------------------------------------
# HPI slots corpus-general (finestra anatomia, no invent)
# ---------------------------------------------------------------------------

_RX_HPI_NIGHT = re.compile(
    r"(?i)\b(?:di\s+notte|alla\s+notte|notturn[oaie]?|peggio\s+di\s+notte|"
    r"dolori?\s+alla\s+notte|peggior\w*\s+(?:di\s+)?notte)\b"
)
_RX_HPI_MORNING = re.compile(
    r"(?i)\b(?:al\s+risveglio|alla\s+mattina|di\s+mattina|la\s+mattina|"
    r"quando\s+mi\s+svegli|al\s+mattino|svegli\w*\s+la\s+mattina|"
    r"intorbidit\w*)\b"
)
_RX_HPI_WALK_ADL = re.compile(
    r"(?i)\b(?:cammin\w*|a\s+camminare|quando\s+cammino|stanco\s+a\s+cammin|"
    r"mi\s+stanco\s+a\s+cammin)\b"
)
_RX_HPI_PROGRESS = re.compile(
    r"(?i)\b(?:"
    r"peggior[ao]\w*|miglior[ao]\w*|sta\s+peggiorando|sta\s+migliorando|"
    r"sempre\s+pi[uù]\s+(?:a\s+)?ridurs|andato\s+sempre\s+pi[uù]|"
    r"progressiv\w*|si\s+è\s+aggravat"
    r")\b"
)
_RX_HPI_DURATION_EXTRA = re.compile(
    r"(?i)\b(?:"
    # «da quest'estate» / «da questa estate» / «da quell'inverno»
    r"da\s+(?:quest['\u2019]?|quell['\u2019]?|questa\s+|quella\s+)"
    r"(?:estate|inverno|primavera|autunno|natale|pasqua)|"
    r"da\s+(?:circa\s+)?(?:un['\u2019]?\s*)?anno\s+e\s+mezzo|"
    r"da\s+(?:quasi\s+|circa\s+)?(?:\d+|un|una|due|tre|quattro|cinque|"
    r"sei|qualche)\s+(?:giorn\w*|settiman\w*|mes[ei]|ann[oi])|"
    r"quasi\s+(?:un|1)\s+mese"
    r")\b"
)

_ANATOMY_TOKEN_RX = {
    "cervicale": re.compile(r"(?i)\b(?:cervical\w*|\bcoll[oi]\b|\bcapo\b)\b"),
    "lombare": re.compile(r"(?i)\b(?:lomb\w*|dorso[\s\-]?lomb\w*|\bschiena\b)\b"),
    "ginocchio": re.compile(r"(?i)\bginocch\w*\b"),
    "spalla": re.compile(r"(?i)\bspall\w*\b"),
    "masticazione": re.compile(
        r"(?i)\b(?:mastic\w*|mandibol\w*|mascell\w*|brux|digrign)\b"
    ),
    "piede": re.compile(r"(?i)\b(?:pied[ei]|cavigli\w*|alluce)\b"),
    "mano": re.compile(r"(?i)\b(?:man[oi]|polso|dito)\b"),
    "anca": re.compile(r"(?i)\banc[ae]\b"),
}


def _hpi_slots_corpus(grezzo: str, *, anatomy_refs: Optional[set] = None) -> List[ClinicalFact]:
    """Slot HPI evidence-gated: notte, mattina, progressione, durata (finestra)."""
    tr = str(grezzo or "")
    if len(tr) < 40:
        return []
    out: List[ClinicalFact] = []
    seen: set = set()
    refs = set(anatomy_refs or ())
    # Se inventory non ha ancora anatomy, prova marker presenti nel grezzo
    for anat, rx in _ANATOMY_TOKEN_RX.items():
        if anat in refs or rx.search(tr):
            refs.add(anat)

    for anat in sorted(refs):
        rx = _ANATOMY_TOKEN_RX.get(anat)
        if not rx:
            continue
        for mdom in rx.finditer(tr):
            # Finestra ampia su dialogo ASR (HPI spesso a 1–2 frasi di distanza)
            win = tr[max(0, mdom.start() - 100) : min(len(tr), mdom.end() + 160)]
            win = re.sub(r"\s+", " ", win)
            for slot, rx_slot, label_fn in (
                (
                    "notte",
                    _RX_HPI_NIGHT,
                    lambda _m: "peggioramento/dolore notturno",
                ),
                (
                    "mattina",
                    _RX_HPI_MORNING,
                    lambda _m: "sintomi al risveglio / al mattino",
                ),
                (
                    "camminare",
                    _RX_HPI_WALK_ADL,
                    lambda _m: "peggiora con il cammino / stanchezza da cammino",
                ),
                (
                    "progressione",
                    _RX_HPI_PROGRESS,
                    lambda m: (
                        "decorso in peggioramento"
                        if re.search(r"(?i)peggior|ridurs|aggravat", m.group(0))
                        else "decorso in miglioramento"
                        if re.search(r"(?i)miglior", m.group(0))
                        else "decorso/progressione attestata"
                    ),
                ),
                (
                    "durata",
                    _RX_HPI_DURATION_EXTRA,
                    lambda m: f"Durata/onset: {m.group(0).strip().lower()}",
                ),
            ):
                ms = rx_slot.search(win)
                if not ms:
                    continue
                # Evita «migliora in estensione/flessione» (modificatore posto, non decorso)
                if slot == "progressione" and re.search(
                    r"(?i)miglior\w*\s+in\s+(?:estensione|flessione|rotazione|flesso)",
                    win,
                ):
                    if not re.search(
                        r"(?i)(?:sta\s+migliorando|decorso|nel\s+tempo|settiman|mes)",
                        win,
                    ):
                        continue
                # Notte/mattina/camminare: richiede sintomo o aggravamento nella finestra
                if slot in ("notte", "mattina", "camminare") and not re.search(
                    r"(?i)\b(?:dolor\w*|fastid\w*|rigid\w*|parestes\w*|bloc\w*|"
                    r"peggio\w*|svegli\w*|male|stanc\w*|intorbidit\w*|risent\w*)\b",
                    win,
                ):
                    continue
                label = label_fn(ms)
                key = (slot, anat, label.lower()[:60])
                if key in seen:
                    continue
                seen.add(key)
                lat = _laterality_near_anatomy(tr, anat)
                out.append(
                    ClinicalFact(
                        fact_id="",
                        kind=FactKind.HPI_SLOT,
                        section_affinity=SectionAffinity.S,
                        label=label,
                        text_norm=label,
                        anatomy_ref=anat,
                        laterality=lat,
                        evidence=[
                            EvidenceSpan(
                                quote=win[:140],
                                start=mdom.start(),
                                confidence=0.65,
                            )
                        ],
                        attributes={"slot": slot, "value": ms.group(0).strip()},
                        extractor="detector_hpi",
                        source="paziente",
                        dest="S",
                        confidence=0.65,
                    )
                )
            # Cap menzioni anatomiche scansionate (ASR lungo); dedupe via seen
            n_dom_ments = sum(1 for _ in rx.finditer(tr[: mdom.end()]))
            if n_dom_ments >= 12:
                break

    # ADL cammino: spesso in apertura dialogo, lontano dalla menzione anatomica
    if refs and _RX_HPI_WALK_ADL.search(tr):
        if re.search(
            r"(?i)\b(?:dolor\w*|fastid\w*|risent\w*|stanc\w*|peggio\w*|male)\b",
            tr,
        ):
            key = ("camminare", "global", "peggiora con il cammino / stanchezza da cammino")
            if key not in seen:
                seen.add(key)
                out.append(
                    ClinicalFact(
                        fact_id="",
                        kind=FactKind.HPI_SLOT,
                        section_affinity=SectionAffinity.S,
                        label="peggiora con il cammino / stanchezza da cammino",
                        text_norm="peggiora con il cammino / stanchezza da cammino",
                        anatomy_ref="",
                        laterality=Laterality.UNSPECIFIED,
                        evidence=[
                            EvidenceSpan(
                                quote=_RX_HPI_WALK_ADL.search(tr).group(0)[:80],
                                confidence=0.6,
                            )
                        ],
                        attributes={"slot": "camminare", "value": "camminare"},
                        extractor="detector_hpi",
                        source="paziente",
                        dest="S",
                        confidence=0.6,
                    )
                )

    return out


def _is_stub_voce(voce: str) -> bool:
    from core.soap_strangler.layout_text import is_inventory_stub

    return is_inventory_stub(voce)


def _symptom_voce_from_window(grezzo: str, anatomy_ref: str) -> str:
    """Finestra anatomia+sintomo (~80 char) — senza inventare."""
    from core.soap_strangler.anatomy import CANONICAL_ANATOMY

    meta = CANONICAL_ANATOMY.get(anatomy_ref) or {}
    syns = list(meta.get("synonyms") or (anatomy_ref,))
    parts = [re.escape(str(s)) for s in syns[:5] if s]
    if not parts:
        return ""
    token_rx = re.compile(r"(?i)\b(?:%s)\w*\b" % "|".join(parts))
    symptom_rx = re.compile(
        r"(?i)\b(?:dolor\w*|fastid\w*|bloc\w*|limitaz\w*|parestes\w*|"
        r"addorment\w*|rigidit\w*|brux|digrign\w*|masticaz\w*)\b"
    )
    tr = str(grezzo or "")
    best = ""
    for m in token_rx.finditer(tr):
        lo = max(0, m.start() - 50)
        hi = min(len(tr), m.end() + 50)
        window = tr[lo:hi]
        if not symptom_rx.search(window):
            continue
        # frase breve intorno al match
        chunk = re.sub(r"\s+", " ", window).strip()
        if len(chunk) > 160:
            chunk = chunk[:157] + "…"
        if len(chunk) > len(best):
            best = chunk
    return best


def _minimal_symptom_atom(grezzo: str, anatomy_ref: str) -> str:
    """Atom minimo se finestra vuota ma dominio inventory attestato."""
    lab = label_it(anatomy_ref) or anatomy_ref
    # Solo se anatomia compare nel grezzo (evidence gate)
    if not re.search(re.escape(anatomy_ref), grezzo or "", flags=re.I):
        from core.soap_strangler.anatomy import CANONICAL_ANATOMY

        syns = list((CANONICAL_ANATOMY.get(anatomy_ref) or {}).get("synonyms") or ())
        if not any(re.search(re.escape(str(s)), grezzo or "", flags=re.I) for s in syns[:4]):
            return ""
    return f"Riferisce sintomi a livello {lab.lower()}."


def _facts_from_ai_json(
    items: List[Dict[str, Any]],
    *,
    skip_ids: Optional[set] = None,
) -> List[ClinicalFact]:
    """Interfaccia pronta: lista dict già validati/parsati dall'AI."""
    skip = set(skip_ids or ())
    out: List[ClinicalFact] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        try:
            fact = ClinicalFact.from_dict({**raw, "extractor": "ai_json"})
        except Exception:
            continue
        if fact.fact_id in skip:
            continue
        if not fact.label:
            continue
        out.append(fact)
    return out


def _dedupe_facts(facts: List[ClinicalFact]) -> List[ClinicalFact]:
    seen = set()
    out: List[ClinicalFact] = []
    for f in facts:
        key = (f.kind.value, f.anatomy_ref, f.label[:80].lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def _laterality_near_anatomy(text: str, anatomy_ref: str) -> Laterality:
    """Lateralità a finestra usando inventario corpus-general (no invent).

    Preferisce ``lato_dominio_unilaterale_da_grezzo`` / ``_lato_vicino`` che
    scartano listing ASR, imaging/postura e lati di altra anatomia nella finestra.
    """
    from core.soap_strangler.anatomy import CANONICAL_ANATOMY

    tr = str(text or "")
    anat = str(anatomy_ref or "").strip().lower()
    if not tr or not anat:
        return Laterality.UNSPECIFIED

    # Path primario: helper inventario (stesse regole Step1 / scrub).
    # Se il dominio è noto e non c'è lato univoco → unspecified (no fallthrough
    # che reinventa via sinonimi tipo «Colloquio»).
    try:
        from core.s_clinical_inventory import (
            _DOMAIN_LATO_TOKEN_RX,
            lato_dominio_unilaterale_da_grezzo,
        )

        side = lato_dominio_unilaterale_da_grezzo(tr, anat) or ""
        if side == "destra":
            return Laterality.RIGHT
        if side == "sinistra":
            return Laterality.LEFT
        if anat in _DOMAIN_LATO_TOKEN_RX:
            return Laterality.UNSPECIFIED
    except Exception:
        pass

    meta = CANONICAL_ANATOMY.get(anat) or {}
    syns = list(meta.get("synonyms") or (anat,))
    # No «collo\w*» → evita FP «Colloquio»; flex solo su stem anatomici.
    _no_flex = {"collo", "capo", "neck", "mano", "piede", "anca"}
    parts: List[str] = []
    for s in syns[:4]:
        sl = str(s).lower()
        esc = re.escape(str(s))
        parts.append(esc if sl in _no_flex else esc + r"\w*")
    if not parts:
        return Laterality.UNSPECIFIED
    token_rx = r"(?i)\b(?:%s)\b" % "|".join(parts)
    try:
        from core.s_clinical_inventory import _lato_vicino

        # Maschera clausole gait/osservazione intere (incluso lato orfano)
        masked = re.sub(
            r"(?i)(?:(?:osserv\w*|vedo|noto|in\s+seduta).{0,100})?"
            r"(?:zoppic\w*|andatura|deambul\w*)"
            r"(?:\s+\w+){0,6}"
            r"(?:\s+(?:a\s+)?(?:destr\w*|sinistr\w*|\bdx\b|\bsx\b))?",
            " ",
            tr,
        )
        masked = re.sub(
            r"(?i)(?:osserv\w*|in\s+seduta|vedo|noto).{0,40}"
            r"(?:a\s+)?(?:destr\w*|sinistr\w*)\s*\.?",
            " ",
            masked,
        )
        best = _lato_vicino(masked, token_rx, window=60) or ""
    except Exception:
        best = ""
    if best == "destra":
        return Laterality.RIGHT
    if best == "sinistra":
        return Laterality.LEFT
    return Laterality.UNSPECIFIED


def _laterality_from_text(text: str) -> Laterality:
    tl = str(text or "").lower()
    has_r = bool(re.search(r"\b(?:destr[oaie]|\bdx\b|right)\b", tl))
    has_l = bool(re.search(r"\b(?:sinistr[oaie]|\bsx\b|left)\b", tl))
    if has_r and has_l:
        return Laterality.BILATERAL
    if has_r:
        return Laterality.RIGHT
    if has_l:
        return Laterality.LEFT
    return Laterality.UNSPECIFIED


def _anatomy_from_apr_line(line: str) -> Optional[str]:
    low = str(line or "").lower()
    # Ordine: struttura più specifica prima (sopraspinoso→spalla, non polso)
    for candidate in (
        "sopraspinoso",
        "sovraspinoso",
        "cuffia",
        "spalla",
        "ginocchio",
        "anca",
        "cervicale",
        "lombare",
        "polso",
        "scafoide",
        "mano",
        "piede",
        "alluce",
        "gomito",
        "mandibola",
        "tiroide",
    ):
        if candidate in low:
            if candidate == "tiroide":
                return ""
            return resolve_anatomy_ref(candidate)
    return None
