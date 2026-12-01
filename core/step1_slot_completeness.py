# -*- coding: utf-8 -*-
"""
Gate completezza slot ``estratto_strutturato`` + recovery mirata da grezzo.

Obiettivo: prima della compilazione SOAP, ogni slot clinicamente segnalato nel
colloquio (sintomi, anamnesi, farmaci, reperti O, piano P, esami) deve avere
almeno una voce nell'array Step 1 — altrimenti la SOAP nasce incompleta.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

# Slot critici per ricostruire SOAP: se grezzo li segnala e restano vuoti
# dopo enrich/recovery → Step1 non è «ok» (non accettare silenziosamente).
CRITICAL_SLOTS_FOR_SOAP: frozenset[str] = frozenset(
    {
        "sintomi_attuali",
        "anamnesi_patologica_remota",
        "reperti_obiettivi_terapista",
    }
)

# Slot → segnale nel grezzo (se match e array vuoto → recovery obbligatoria)
_SLOT_SIGNALS: Tuple[Tuple[str, re.Pattern[str], str], ...] = (
    (
        "sintomi_attuali",
        re.compile(
            r"(?i)\b("
            r"dolor\w*|alg\w*|rigid\w*|limitat\w*|cervical\w*|lombalg\w*|"
            r"fastid\w*|notturn\w*|risvegli\w*|mobilit\w*|capo\b|collo\b|"
            r"accavall\w*|calzin\w*|impossibil\w*|ginocch\w*|lombare|"
            r"spalla|mascell\w*|masticaz\w*|digrign\w*|brux"
            r")"
        ),
        "Sintomi/motivo segnalati nel colloquio ma assenti in sintomi_attuali",
    ),
    (
        "anamnesi_patologica_remota",
        re.compile(
            r"(?i)\b("
            r"frattur\w*|trauma\w*|incident\w*|intervent\w*|protesi|"
            r"operat\w*|artroscop\w*|commozion\w*|epicondilit\w*|"
            r"scafoide|coxartros\w*|"
            # Colloquio 194 / ASR: caduta cavallo, protrusioni, nevrite
            r"cadut\w*|cascat\w*|protrusion\w*|nevrit\w*|neurit\w*|"
            r"cuffia\s+(?:dei\s+)?rotator"
            r")"
        ),
        "Anamnesi traumatica/chirurgica segnalata ma assente in anamnesi remota",
    ),
    (
        "farmaci_comorbidita_fattori_rischio",
        re.compile(
            r"(?i)\b("
            r"cardioaspirin\w*|aspirin\w*|ipertension\w*|"
            r"pressione\s+(?:alta|arterios\w*)|"
            r"colesterol\w*|statin\w*|metformin\w*|diabet\w*|glicem\w*|"
            r"psa\b|ritmonorm|antiaritm\w*|euthyrox|levotiroxin\w*"
            r")"
        ),
        "Farmaci/comorbidità segnalati ma assenti nello slot farmaci",
    ),
    (
        "esami_referti_citati",
        re.compile(
            r"(?i)\b("
            r"tac\b|rmn?\b|risonanz\w*|ecodoppler|rx\b|radiograf\w*|"
            r"ves\b|pcr\b|emocrom\w*|hla|uricem\w*"
            r")"
        ),
        "Esami/referti citati ma assenti in esami_referti_citati",
    ),
    (
        "reperti_obiettivi_terapista",
        re.compile(
            r"(?i)\b("
            r"rom\b|range\s+di\s+moviment\w*|all['\u2019]?esame|"
            r"palpazion\w*|iperton\w*|repert\w*|"
            r"limitazione\s+marcata|severa\s+(?:e\s+)?rigid\w*|"
            r"trigger(?:\s*point)?|"
            r"(?:lato|parte)\s+\w+\s+(?:molto\s+)?tes[oa]|"
            r"abbiamo\s+normalizz\w*|"
            r"contrattur\w+|"
            r"quando\s+tocco|articolazion\w*\s+(?:di\s+)?cervical|"
            r"tendine\s+d['\u2019]?achille|rotazion\w*\s+(?:dell[e']\s*)?anche|"
            r"spinger\w*\s+e\s+distender|attratto\s+lombare|"
            # Esame parlato ASR: resistenza, ATM, equilibrio, lettino
            r"resisti\s+(?:alla\s+)?(?:mia\s+)?pression|"
            r"solleva\s+(?:il\s+)?braccio|apri\s+la\s+bocca|"
            r"romberg|piedi\s+uniti|sul\s+lettino|"
            r"jobe|neer|hawkins|las[eè]gue|spurling"
            r")"
        ),
        "Reperti d'esame segnalati ma assenti in reperti_obiettivi_terapista",
    ),
    (
        "piano_esplicito",
        re.compile(
            r"(?i)\b("
            r"faremo|facciamo|oggi\s+(?:lavor|iniz)\w*|evitare|"
            r"a\s+casa|eserciz\w*\s+domiciliar\w*|sedute|"
            r"prossim[ao]\s+volta|follow[\s-]?up|consiglio|"
            r"non\s+(?:forz|manipol)\w*|thrust|rilascio\s+miofascial\w*|"
            # Follow-up colloquiale / seconda seduta / autocura
            r"tra\s+un\s+mese|tra\s+\d+\s+mes[ei]?|"
            r"seconda\s+seduta|ci\s+aggiorniamo|"
            r"(?:a\s+)?tre\s+settimane|"
            r"meditazion\w*|mindfulness|foodness"
            r")"
        ),
        "Indicazioni di piano segnalate ma assenti in piano_esplicito",
    ),
)

_CATEGORY_TO_ARRAY = {
    "sintomo": "sintomi_attuali",
    "anamnesi_remota": "anamnesi_patologica_remota",
    "trauma": "anamnesi_patologica_remota",
    "intervento": "anamnesi_patologica_remota",
    "farmaco": "farmaci_comorbidita_fattori_rischio",
    "fattore_rischio": "farmaci_comorbidita_fattori_rischio",
    "esame": "esami_referti_citati",
    "funzione": "reperti_obiettivi_terapista",
    "disfunzione_somatica": "reperti_obiettivi_terapista",
    "piano": "piano_esplicito",
}

_RX_O_LINES = (
    (
        re.compile(
            r"(?i).{0,40}\b(?:rom|range\s+di\s+moviment|mobilit[aà])\b.{0,80}"
            r"(?:cervical|capo|collo|limit|rigid)"
        ),
        "Cervicale: limitazione marcata del ROM all'esame",
    ),
    (
        re.compile(
            r"(?i).{0,30}\b(?:rigidit[aà]|iperton)\b.{0,60}"
            r"(?:fascia\s+cervical|scaleni|cervical|sacrale|anca)"
        ),
        "Ipertono/rigidità miofasciale rilevata all'esame",
    ),
    (
        re.compile(
            r"(?i).{0,40}\b(?:palpazion|tenderness|tart)\b.{0,80}"
        ),
        "Reperto palpatorio rilevato in seduta",
    ),
    (
        re.compile(
            r"(?i)\btrigger(?:\s*point)?\b.{0,80}"
            r"(?:ginocch|iliac|iaca|lomb|cervic|glute)"
        ),
        "Trigger point rilevati all'esame in seduta",
    ),
    (
        re.compile(
            r"(?i)\b(?:cranio|occipit|sutur)\w*.{0,100}"
            r"(?:tes[oa]|teso|iperton|normalizz)"
        ),
        "Reperto craniale (tensione/asimmetria) rilevato e trattato in seduta",
    ),
    (
        re.compile(
            r"(?i)\b(?:lato|parte)\s+(?:destro|sinistro|destra|sinistra)\s+"
            r"(?:molto\s+)?tes[oa].{0,60}normalizz"
        ),
        "Ipertono laterale rilevato e normalizzato in seduta",
    ),
)

_RX_P_LINES = (
    (
        re.compile(
            r"(?i)\b(?:evitare|non\s+(?:fare|forzare|eseguire))\b.{0,80}"
            r"(?:thrust|scrosc|manipolaz|trazioni?\s+aggressiv|alta\s+velocità)"
        ),
        "Evitare manipolazioni ad alta velocità / thrust sul tratto cervicale",
    ),
    (
        re.compile(
            r"(?i)\b(?:due|2)\s*[-–/]?\s*(?:tre|3)\s+sedute|"
            r"\b\d\s*[-–]\s*\d\s*sedute|"
            r"prossim[ae]\s+sedute"
        ),
        "Programmate poche sedute a breve termine per valutare la risposta",
    ),
    (
        re.compile(
            r"(?i)\b(?:a\s+casa|domiciliar)\b.{0,100}"
            r"(?:eserciz|anc[ae]|adduttor|apertur)"
        ),
        "Indicazioni di esercizi/autocura domiciliari concordate in seduta",
    ),
    (
        re.compile(
            r"(?i)\b(?:rilascio\s+miofascial|mobilizzaz\w*|desensibilizz)\b.{0,100}"
        ),
        "Trattamento manuale / mobilizzazione eseguiti in seduta",
    ),
    (
        re.compile(
            r"(?i)\b(?:passaggio|alzarsi|dal\s+letto)\b.{0,80}"
            r"(?:fianco|lato)"
        ),
        "Educazione ai trasferimenti posturali (passaggio dal letto dal fianco)",
    ),
    (
        re.compile(
            r"(?i)\b(?:tra\s+un\s+mese|tra\s+\d+\s+mes[ei]?|"
            r"seconda\s+seduta|(?:a\s+)?tre\s+settimane|"
            r"ci\s+aggiorniamo)\b"
        ),
        "Follow-up / rivalutazione concordata (ordine di settimane–mese)",
    ),
    (
        re.compile(
            r"(?i)\b(?:meditazion\w*|mindfulness|foodness|ginnastic\w*)\b.{0,80}"
            r"(?:bene|fare|consigl|attiv)"
        ),
        "Indicazioni di autocura (attività/ginnastica e/o pratiche di rilassamento)",
    ),
)


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:160]


def _array_nonempty(estr: Dict[str, Any], key: str) -> bool:
    raw = estr.get(key)
    if not isinstance(raw, list):
        return False
    return any(str(x).strip() for x in raw)


def _push_line(estr: Dict[str, Any], key: str, line: str, *, seen: Set[str]) -> bool:
    s = re.sub(r"\s+", " ", str(line or "")).strip(" ;,.")
    if not s or len(s) < 8:
        return False
    try:
        from core.motivo_consulto_estrazione import riga_senza_valore_clinico

        if riga_senza_valore_clinico(s):
            return False
    except Exception:
        pass
    if not s[0].isupper():
        s = s[0].upper() + s[1:]
    if not s.endswith((".", "!", "?")):
        s += "."
    k = _norm_key(s)
    if k in seen or any(k[:50] in x or x[:50] in k for x in seen):
        return False
    bucket = estr.setdefault(key, [])
    if not isinstance(bucket, list):
        bucket = []
        estr[key] = bucket
    bucket.append(s)
    seen.add(k)
    return True


def _seen_from_estratto(estr: Dict[str, Any]) -> Set[str]:
    seen: Set[str] = set()
    for v in estr.values():
        if isinstance(v, list):
            for x in v:
                k = _norm_key(str(x))
                if k:
                    seen.add(k)
    return seen


def assess_estratto_slot_completeness(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Valuta slot vuoti rispetto a segnali nel grezzo.

    Ritorna ``{ok, missing: [{slot, reason}], present: [...], signaled: [...]}``.
    """
    estr = (
        (step1_parsed or {}).get("estratto_strutturato")
        if isinstance(step1_parsed, dict)
        else None
    )
    if not isinstance(estr, dict):
        estr = {}
    grezzo = str(
        transcript
        or (step1_parsed or {}).get("_testo_colloquio_grezzo")
        or (step1_parsed or {}).get("testo_colloquio_grezzo")
        or ""
    )
    missing: List[Dict[str, str]] = []
    present: List[str] = []
    signaled: List[str] = []
    o_thin_fn = None
    o_fams_fn = None
    try:
        from core.objective_da_grezzo import (
            conta_famiglie_esame_grezzo,
            estratto_o_thin_vs_grezzo,
        )

        o_thin_fn = estratto_o_thin_vs_grezzo
        o_fams_fn = conta_famiglie_esame_grezzo
    except Exception:
        pass
    for slot, rx, reason in _SLOT_SIGNALS:
        has = _array_nonempty(estr, slot)
        sig = bool(grezzo and rx.search(grezzo))
        slot_reason = reason
        # O: vuoto assoluto → missing critico. Stub/thin con ≥1 reperto → advisory
        # (enrich/polish riparano; non fallire critical_ok solo per thinness).
        o_thin_advisory = False
        if slot == "reperti_obiettivi_terapista" and grezzo and o_thin_fn is not None:
            try:
                if o_thin_fn(estr, grezzo):
                    fams = o_fams_fn(grezzo) if o_fams_fn else set()
                    if sig or fams:
                        sig = True
                    if not has:
                        slot_reason = (
                            "Reperti d'esame segnalati ma assenti in "
                            "reperti_obiettivi_terapista"
                        )
                    else:
                        o_thin_advisory = True
                        slot_reason = (
                            "Reperti d'esame grezzo ricchi ma "
                            "reperti_obiettivi_terapista stub/thin "
                            "(enrich consigliato)"
                        )
            except Exception:
                pass
        if has:
            present.append(slot)
        if sig:
            signaled.append(slot)
        if sig and not has:
            missing.append({"slot": slot, "reason": slot_reason})
        elif o_thin_advisory and sig:
            missing.append({"slot": slot, "reason": slot_reason, "advisory": True})

    # Sintomi «striminziti»: grezzo con ADL/limitazione non coperta dallo slot.
    _rx_adl = re.compile(
        r"(?i)\b(?:accavall\w*|calzin\w*|impossibil\w*|limitazione\s+funzionale)\b"
    )
    if grezzo and _rx_adl.search(grezzo):
        sint_blob = " ".join(
            str(x) for x in (estr.get("sintomi_attuali") or []) if str(x).strip()
        )
        if not _rx_adl.search(sint_blob):
            if not any(m.get("slot") == "sintomi_attuali" for m in missing):
                missing.append(
                    {
                        "slot": "sintomi_attuali",
                        "reason": "Limitazioni funzionali/ADL nel grezzo non in sintomi_attuali",
                    }
                )

    return {
        "ok": not any(not m.get("advisory") for m in missing),
        "critical_ok": not any(
            m.get("slot") in CRITICAL_SLOTS_FOR_SOAP and not m.get("advisory")
            for m in missing
        ),
        "missing": missing,
        "critical_missing": [
            m
            for m in missing
            if m.get("slot") in CRITICAL_SLOTS_FOR_SOAP and not m.get("advisory")
        ],
        "present": present,
        "signaled": signaled,
    }


def _promote_safety_net_facts_into_estratto(
    estr: Dict[str, Any],
    transcript: str,
    *,
    only_slots: Optional[Set[str]] = None,
) -> List[str]:
    """Porta ClinicalFact safety-net negli array estratto (fonte SOAP)."""
    recovered: List[str] = []
    try:
        from core.clinical_pipeline_step1 import merge_safety_net_facts
    except Exception:
        return recovered
    facts = merge_safety_net_facts([], transcript)
    seen = _seen_from_estratto(estr)
    for cf in facts:
        cat = str(getattr(cf, "category", "") or "").strip().lower()
        key = _CATEGORY_TO_ARRAY.get(cat)
        if not key:
            continue
        if only_slots is not None and key not in only_slots:
            continue
        # Non riempire sintomi da reperti generici se già ci sono sintomi
        label = str(getattr(cf, "label", "") or "").strip()
        if _push_line(estr, key, label, seen=seen):
            recovered.append(key)
    return recovered


def _snippet_frase_grezzo(transcript: str, match: re.Match) -> str:
    """Frase grezza intorno al match (preferita al template canned)."""
    t = str(transcript or "")
    if not t or not match:
        return ""
    start = match.start()
    end = match.end()
    left = t.rfind("\n", 0, start)
    if left < 0:
        left = max(0, t.rfind(". ", 0, start))
        if left > 0:
            left += 2
        else:
            left = max(0, start - 40)
    else:
        left += 1
    right_candidates = [t.find(x, end) for x in (". ", ".\n", "\n", ";", "?")]
    right_candidates = [i for i in right_candidates if i >= 0]
    right = min(right_candidates) + 1 if right_candidates else min(len(t), end + 100)
    snip = re.sub(r"\s+", " ", t[left:right].strip(" .;,-"))
    return snip[:420] if len(snip) >= 16 else ""


def _recover_reperti_from_grezzo(estr: Dict[str, Any], transcript: str) -> int:
    seen = _seen_from_estratto(estr)
    n = 0
    # Preferisci estrattore O dedicato (pattern ASR più ricchi)
    try:
        from core.objective_da_grezzo import estrai_reperti_da_grezzo

        for line in estrai_reperti_da_grezzo(transcript):
            if _push_line(estr, "reperti_obiettivi_terapista", line, seen=seen):
                n += 1
        if n:
            return n
    except Exception:
        pass
    low = transcript or ""
    for rx, label in _RX_O_LINES:
        m = rx.search(low)
        if not m:
            continue
        snip = _snippet_frase_grezzo(low, m)
        line = snip or label
        # Preferisci etichetta distretto se lo snippet non la ha già
        if snip and ":" not in snip[:36] and label.startswith("Cervicale:"):
            if re.search(r"(?i)cervical|collo|capo|rom", snip):
                line = f"Cervicale: {snip}"
        if _push_line(estr, "reperti_obiettivi_terapista", line, seen=seen):
            n += 1
    return n


def _recover_piano_from_grezzo(estr: Dict[str, Any], transcript: str) -> int:
    seen = _seen_from_estratto(estr)
    n = 0
    low = transcript or ""
    for rx, label in _RX_P_LINES:
        if rx.search(low) and _push_line(estr, "piano_esplicito", label, seen=seen):
            n += 1
    return n


def recover_estratto_slots_from_grezzo_inplace(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Recovery mirata: riempie solo gli slot segnalati nel grezzo ma vuoti.

    Usa enrich esistenti (motivo/anamnesi) + safety-net facts → array + pattern O/P.
    """
    stats: Dict[str, Any] = {
        "recovered_slots": [],
        "actions": [],
    }
    if not isinstance(step1_parsed, dict):
        return stats
    grezzo = str(
        transcript
        or step1_parsed.get("_testo_colloquio_grezzo")
        or step1_parsed.get("testo_colloquio_grezzo")
        or ""
    ).strip()
    if not grezzo:
        return stats
    if not str(step1_parsed.get("_testo_colloquio_grezzo") or "").strip():
        step1_parsed["_testo_colloquio_grezzo"] = grezzo

    before = assess_estratto_slot_completeness(step1_parsed, transcript=grezzo)
    missing_slots = {m["slot"] for m in before.get("missing") or []}
    if not missing_slots:
        stats["actions"].append("nothing_missing")
        return stats

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    # 1) Enrich motivo / associati / anamnesi già consolidati
    if missing_slots & {
        "sintomi_attuali",
        "storia_recente_problema_attuale",
        "anamnesi_patologica_remota",
        "farmaci_comorbidita_fattori_rischio",
        "esami_referti_citati",
    }:
        try:
            from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

            enrich_step1_da_grezzo_inplace(step1_parsed)
            stats["actions"].append("enrich_step1_da_grezzo")
        except Exception as exc:
            stats["actions"].append(f"enrich_step1_da_grezzo_skip:{exc}")
        try:
            from core.anamnesi_remota_estrazione import (
                arricchisci_estratto_da_transcript_grezzo_inplace,
            )

            arricchisci_estratto_da_transcript_grezzo_inplace(step1_parsed, grezzo)
            stats["actions"].append("arricchisci_anamnesi_grezzo")
        except Exception as exc:
            stats["actions"].append(f"anamnesi_grezzo_skip:{exc}")

    estr = step1_parsed.get("estratto_strutturato") or estr

    # 2) O / P pattern recovery PRIMA del safety-net generico (ASR parlato: trigger, follow-up)
    if "reperti_obiettivi_terapista" in missing_slots:
        n = _recover_reperti_from_grezzo(estr, grezzo)
        if n:
            stats["actions"].append(f"reperti_pattern:{n}")
    if "piano_esplicito" in missing_slots:
        n = _recover_piano_from_grezzo(estr, grezzo)
        if n:
            stats["actions"].append(f"piano_pattern:{n}")

    # 3) Safety-net facts → array (copre farmaci/esami/interventi spesso persi)
    #    Solo slot ancora vuoti, per non sovrascrivere reperti/piano già pattern-matched.
    still_for_net = {s for s in missing_slots if not _array_nonempty(estr, s)}
    promoted: List[str] = []
    if still_for_net:
        promoted = _promote_safety_net_facts_into_estratto(
            estr, grezzo, only_slots=still_for_net
        )
    if promoted:
        stats["actions"].append(f"safety_net_promoted:{sorted(set(promoted))}")

    after = assess_estratto_slot_completeness(step1_parsed, transcript=grezzo)
    still = {m["slot"] for m in after.get("missing") or []}
    stats["recovered_slots"] = sorted(missing_slots - still)
    stats["still_missing"] = sorted(still)
    stats["ok"] = after.get("ok", False)
    step1_parsed["_step1_slot_completeness"] = {
        "before": before,
        "after": after,
        "recovery": {k: stats[k] for k in ("recovered_slots", "actions", "still_missing")},
    }
    return stats


def ensure_step1_slot_completeness_inplace(
    step1_parsed: Dict[str, Any],
    *,
    transcript: str = "",
) -> Dict[str, Any]:
    """
    Gate + recovery: punto unico da chiamare prima di compilare/sync SOAP.

    Ritorna assessment post-recovery (``ok``, ``critical_ok``, ``missing``, …)
    + ``recovery`` stats. ``critical_ok=False`` se sintomi/APR/O restano vuoti
    mentre il grezzo li attesta — non trattare Step1 come successo silenzioso.
    """
    grezzo = str(
        transcript
        or (step1_parsed or {}).get("_testo_colloquio_grezzo")
        or ""
    ).strip()
    # Sempre: inventario S + APR/lateralità da grezzo (anche se gli slot non sono vuoti)
    if grezzo and isinstance(step1_parsed, dict):
        try:
            from core.motivo_consulto_estrazione import enrich_step1_da_grezzo_inplace

            if not str(step1_parsed.get("_testo_colloquio_grezzo") or "").strip():
                step1_parsed["_testo_colloquio_grezzo"] = grezzo
            enrich_step1_da_grezzo_inplace(step1_parsed)
        except Exception:
            pass
    pre = assess_estratto_slot_completeness(step1_parsed, transcript=grezzo)
    recovery: Dict[str, Any] = {}
    if not pre.get("ok"):
        recovery = recover_estratto_slots_from_grezzo_inplace(
            step1_parsed, transcript=grezzo
        )
    post = assess_estratto_slot_completeness(step1_parsed, transcript=grezzo)
    out = dict(post)
    out["recovery"] = recovery
    out["pre_ok"] = pre.get("ok")
    out["pre_critical_ok"] = pre.get("critical_ok")
    if isinstance(step1_parsed, dict):
        step1_parsed["_step1_slot_completeness"] = {
            "ok": bool(out.get("ok")),
            "critical_ok": bool(out.get("critical_ok")),
            "missing": list(out.get("missing") or []),
            "critical_missing": list(out.get("critical_missing") or []),
            "recovery": recovery,
        }
        # Flag esplicito: Step1 non è inventario completo per SOAP
        step1_parsed["_step1_incomplete_for_soap"] = not bool(out.get("critical_ok"))
    return out


def merge_slot_completeness_into_gate(
    gate: Dict[str, Any],
    slot_stats: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Integra gap critici slot nell'output gate Step1.

    Slot non critici (farmaci/esami/piano) → warning.
    Slot critici ancora vuoti con grezzo attestante → error (gate ok=False).
    """
    out = dict(gate or {})
    errors = list(out.get("errors") or [])
    warnings = list(out.get("warnings") or [])
    stats = slot_stats if isinstance(slot_stats, dict) else {}
    for m in stats.get("critical_missing") or []:
        slot = str(m.get("slot") or "")
        reason = str(m.get("reason") or slot)
        msg = f"slot Step1 critico incompleto: {slot} — {reason}"
        if msg not in errors:
            errors.append(msg)
    for m in stats.get("missing") or []:
        slot = str(m.get("slot") or "")
        reason = str(m.get("reason") or slot)
        if m.get("advisory"):
            msg = f"slot Step1 thin (enrich): {slot}"
            if msg not in warnings:
                warnings.append(msg)
            continue
        if slot in CRITICAL_SLOTS_FOR_SOAP:
            continue
        msg = f"slot Step1 incompleto (non critico): {slot}"
        if msg not in warnings:
            warnings.append(msg)
    out["errors"] = errors
    out["warnings"] = warnings
    out["ok"] = len(errors) == 0
    out["slot_completeness"] = {
        "ok": bool(stats.get("ok")),
        "critical_ok": bool(stats.get("critical_ok", True)),
        "missing": list(stats.get("missing") or []),
        "critical_missing": list(stats.get("critical_missing") or []),
    }
    return out
