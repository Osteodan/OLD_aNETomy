# -*- coding: utf-8 -*-
"""Redistribuzione post-SOAP: ogni fatto nel cassetto giusto (S/O/remota/farmaci).

Non aggiunge regole narrative al prompt: sposta pezzi già generati dall'LLM.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

_RX_PLACEHOLDER_O = re.compile(
    r"(?i)^\s*(?:non\s+descritt[ie]\s+nel\s+colloquio|n/?d|nessun\s+reperto)\s*\.?\s*$"
)

_RX_FARMACO = re.compile(
    r"(?i)\b(?:"
    r"mg\b|mcg\b|cpr|compresse|gocce|bustine|"
    r"assume|in\s+terapia|pillola|contraccettiv|"
    r"brufen|ibuprofen|tachipirin|paracetamol|cardioaspirin|"
    r"eutirox|metformin|statin|ozempic|ramipril|pantorc|arcoxia|"
    r"antidolorific|anti[\-\s]?infiamm"
    r")\b"
)

_RX_COMORB_NON_FARMACO = re.compile(
    r"(?i)\b(?:"
    r"endometr\w*|emicran\w*|cefalea|mal\s+di\s+testa|"
    r"ipertension\w*|diabete\w*|ipercolesterol\w*|ipotiroid\w*"
    r")\b"
)

_RX_REPERTO_O_IN_S = re.compile(
    r"(?i)\b(?:"
    r"alluce\s+rigid\w*|"
    r"rigidit[aà]\s+(?:dell['\u2019]?\s*)?alluce|"
    r"(?:l['\u2019]?\s*)?anca\s+(?:destra|sinistra|dx|sx)?\s+(?:[eè]\s+stata\s+)?sbloccat|"
    r"sblocc\w*\s+(?:dell['\u2019]?\s*)?anca|"
    r"allentament\w*\s+(?:della\s+)?catena|"
    r"atteggiamento\s+difensivo|"
    r"questo\s+si\s+chiama|"
    r"funzione\s+di\s+spinta|"
    r"all['\u2019]?\s*esame|"
    r"alla\s+palpazion\w*|"
    r"palpazion\w*\s+(?:di|del|della|dei|delle)|"
    r"trigger\s+(?:point|punto)?|"
    r"rom\s*(?:-|–|—)?\s*\d|"
    r"grado\s*[123]\b|"
    r"teaching|"
    r"sul\s+lettino|"
    r"in\s+deambulazion\w*\s+(?:si\s+)?osserv"
    r")\b"
)

_RX_EMICRANIA_IN_P1 = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s))"
    r"[^.!?]{0,40}(?:emicran\w*|cefalea|dolore\s+alla\s+testa|mal\s+di\s+testa)[^.!?]{0,120}[.!?]?"
)

_RX_ALLUCE_IN_REMOTA = re.compile(
    r"(?i)\b(?:alluce\s+rigid\w*|hallux\s+rigid\w*|rigidit[aà]\s+(?:dell['\u2019]?\s*)?alluce)\b"
)

# Frammenti spoilt dopo strip alluce / prosa LLM spezzata
_RX_FRAMMENTO_REMOTA_INCOMPLETO = re.compile(
    r"(?i)^\s*(?:"
    r"soffre\s+di\s+(?:destr\w*|sinistr\w*|dx|sx)\b.*|"
    r"soffre\s+di\s*$|"
    r"(?:e\s+)?ha\s+una\s+storia\s+di\s*$|"
    r"(?:e\s+)?ha\s+una\s+storia\s+di\s+non\s+specificat\w*.*|"
    r"non\s+specificat\w*\s+terapie\s+farmacologiche.*"
    r")\s*$"
)

_RX_CLAUSOLA_ALLUCE_O = re.compile(
    r"(?i)\b(?:"
    r"(?:soffre\s+di\s+)?alluce\s+rigid\w*(?:\s+(?:destr\w*|sinistr\w*|dx|sx))?|"
    r"rigidit[aà]\s+(?:dell['\u2019]?\s*)?alluce(?:\s+(?:destr\w*|sinistr\w*|dx|sx))?|"
    r"hallux\s+rigid\w*"
    r")\b"
)


def _e_frammento_remota_incompleto(text: str) -> bool:
    t = re.sub(r"\s+", " ", str(text or "")).strip(" .;")
    if not t:
        return True
    if _RX_FRAMMENTO_REMOTA_INCOMPLETO.match(t):
        return True
    # laterality orfana («di destro», «destr») senza anatomia
    if re.search(r"(?i)\bsoffre\s+di\s+(?:destr|sinistr|dx|sx)\w*\b", t) and not re.search(
        r"(?i)\b(?:ernia|endometr|emicran|frattur|intervent|alluce|anca|piede|ginocchi)\w*",
        t,
    ):
        return True
    if re.search(r"(?i)\bha\s+una\s+storia\s+di\s*$", t):
        return True
    return False


def _e_testo_remota_non_reperto_o(text: str) -> bool:
    """True se il testo è anamnesi/comorbidità, non un reperto d'esame."""
    t = str(text or "").strip()
    if not t:
        return False
    if _RX_COMORB_NON_FARMACO.search(t):
        # alluce+endometriosi mashup → remota, non O
        if _RX_ALLUCE_IN_REMOTA.search(t) and _RX_COMORB_NON_FARMACO.search(t):
            return True
        if not _RX_ALLUCE_IN_REMOTA.search(t) and not _RX_REPERTO_O_IN_S.search(t):
            return True
    if re.search(
        r"(?i)\b(?:intervento\s+chirurgico|ernia\s+inguinal|operat[aoe]\s+per|"
        r"anamnesi|terapie\s+farmacologiche|ha\s+una\s+storia\s+di)\b",
        t,
    ):
        if not _RX_REPERTO_O_IN_S.search(t):
            return True
    return False


def _estrai_solo_clausola_alluce_per_o(line: str) -> Tuple[str, List[str]]:
    """Dalla riga mashup: (resto_remota, [clausole O alluce]). Mai comorbidità in O."""
    p = re.sub(r"\s+", " ", str(line or "")).strip(" .;")
    if not p:
        return "", []
    o_parts: List[str] = []
    for m in _RX_CLAUSOLA_ALLUCE_O.finditer(p):
        clause = re.sub(r"\s+", " ", m.group(0)).strip(" ,;.")
        if not clause:
            continue
        if clause[0].islower():
            clause = clause[0].upper() + clause[1:]
        o_parts.append(clause)
    resto = _RX_CLAUSOLA_ALLUCE_O.sub(" ", p)
    # coda spoilt spesso attaccata all'alluce
    resto = re.sub(
        r"(?i)\b(?:e\s+)?ha\s+una\s+storia\s+di(?:\s+non\s+specificat\w*.*)?",
        " ",
        resto,
    )
    resto = re.sub(
        r"(?i)\bnon\s+specificat\w*\s+terapie\s+farmacologiche.*",
        " ",
        resto,
    )
    resto = re.sub(r"\s{2,}", " ", resto).strip(" .;,")
    resto = re.sub(r"(?i)^(e\s+|,\s*)+", "", resto).strip(" .;,")
    if _e_frammento_remota_incompleto(resto):
        resto = ""
    return resto, o_parts


def _scrub_riga_osservazione_esame(line: str) -> str:
    """Toglie remota/comorbidità da note O etichettate Distretto: …"""
    s = str(line or "").strip()
    if not s:
        return ""
    m = re.match(r"^([^:]{2,40}):\s*(.+)$", s)
    if m:
        titolo, corpo = m.group(1).strip(), m.group(2).strip()
    else:
        titolo, corpo = "", s
    # spezza clausole e scarta remota
    pezzi = [p.strip() for p in re.split(r"[;•]\s*", corpo) if p.strip()]
    kept: List[str] = []
    for p in pezzi:
        p2 = re.sub(r"\s+", " ", p).strip(" .;")
        if re.search(r"(?i)non\s+sono\s+stati\s+descritt|non\s+descritt[ie]\s+nel", p2):
            continue
        # mashup «Endometriosi, Soffre di alluce…» → solo alluce in O
        if _RX_ALLUCE_IN_REMOTA.search(p2) and (
            _RX_COMORB_NON_FARMACO.search(p2)
            or re.search(r"(?i)\bha\s+una\s+storia\s+di\b", p2)
        ):
            _, o_only = _estrai_solo_clausola_alluce_per_o(p2)
            kept.extend(o_only)
            continue
        if _e_testo_remota_non_reperto_o(p2) or _e_frammento_remota_incompleto(p2):
            continue
        kept.append(p2)
    if not kept:
        return ""
    corpo2 = "; ".join(kept)
    if titolo:
        return f"{titolo}: {corpo2}"
    return corpo2


def _split_frasi(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", str(text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def _join_frasi(parts: List[str]) -> str:
    out = ". ".join(p.rstrip(" .;") for p in parts if p.strip())
    out = re.sub(r"\s{2,}", " ", out).strip()
    if out and out[-1] not in ".!?":
        out += "."
    return out


def _lines_bullet(text: str) -> List[str]:
    out: List[str] = []
    for raw in str(text or "").replace("\r\n", "\n").split("\n"):
        ln = raw.strip()
        if not ln:
            continue
        m = re.match(r"^[-•*]\s*(.+)$", ln)
        core = (m.group(1) if m else ln).strip()
        # togli header «Anamnesi patologica e comorbidità:»
        core = re.sub(
            r"(?i)^anamnesi\s+patologica(?:\s+e\s+comorbidit[aà])?\s*:?\s*",
            "",
            core,
        ).strip()
        if core:
            out.append(core)
    if not out and str(text or "").strip():
        blob = re.sub(
            r"(?i)^anamnesi\s+patologica(?:\s+e\s+comorbidit[aà])?\s*:?\s*",
            "",
            str(text).strip(),
        ).strip()
        if blob:
            out.append(blob)
    return out


def _as_bullets(lines: List[str]) -> str:
    cleaned = [re.sub(r"\s+", " ", x).strip(" .;") for x in lines if str(x).strip()]
    # dedup loose
    seen = set()
    uniq: List[str] = []
    for x in cleaned:
        k = x.lower()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(x)
    if not uniq:
        return ""
    return "\n".join(f"- {x}" for x in uniq)


def _is_placeholder_o(val: Any) -> bool:
    if isinstance(val, list):
        if not val:
            return True
        return all(_RX_PLACEHOLDER_O.match(str(x or "")) for x in val)
    s = str(val or "").strip()
    return (not s) or bool(_RX_PLACEHOLDER_O.match(s))


def _pulisci_fattori(text: str) -> str:
    parts = [p.strip() for p in re.split(r"[;•]\s*|\n+", str(text or "")) if p.strip()]
    kept: List[str] = []
    for p in parts:
        if _RX_REPERTO_O_IN_S.search(p):
            continue
        if re.search(r"(?i)\bsblocc\w*\s+(?:dell['\u2019]?\s*)?anca", p):
            continue
        kept.append(p.rstrip(" .;"))
    try:
        from core.soap_extract_quality import scrub_fattori_modulanti_text

        return scrub_fattori_modulanti_text("\n".join(kept)) if kept else ""
    except Exception:
        return "\n".join(f"- {x}" for x in kept)


def _smista_medicazioni(med: str) -> Tuple[str, List[str]]:
    """Restituisce (farmaci_only, comorbidità_da_spostare)."""
    raw = str(med or "").strip()
    if not raw:
        return "", []
    pezzi = [p.strip() for p in re.split(r"[;•\n]+", raw) if p.strip()]
    farmaci: List[str] = []
    comorb: List[str] = []
    for p in pezzi:
        p = re.sub(r"^[-•*]\s*", "", p).strip()
        if _RX_FARMACO.search(p):
            farmaci.append(p)
        elif _RX_COMORB_NON_FARMACO.search(p):
            comorb.append(p)
        else:
            # dubbio: se non sembra farmaco, preferisci comorbidità/altro in storia
            if len(p) >= 8:
                comorb.append(p)
    return ("; ".join(farmaci), comorb)


def _ripulisci_storia_remota(storia: str, extra_comorb: List[str], o_bits: List[str]) -> str:
    lines = _lines_bullet(storia)
    remota: List[str] = []
    for ln in lines:
        # spezza mashup
        try:
            from core.storia_clinica_format import espandi_righe_anamnesi_remota

            pezzi = espandi_righe_anamnesi_remota([ln])
        except Exception:
            pezzi = [ln]
        for p in pezzi:
            p = re.sub(r"(?i)\s*poi\s+risolt[oa]\.?\s*", " ", p).strip(" .;")
            p = re.sub(r"(?i)\s*portando\s+giovamento\.?\s*", " ", p).strip(" .;")
            if _e_frammento_remota_incompleto(p):
                continue
            if _RX_ALLUCE_IN_REMOTA.search(p):
                # Solo la clausola alluce → O; comorbidità restano in remota
                resto, o_only = _estrai_solo_clausola_alluce_per_o(p)
                o_bits.extend(o_only)
                if resto and not _e_frammento_remota_incompleto(resto):
                    # se resto ancora mashup, espandi di nuovo
                    try:
                        from core.storia_clinica_format import espandi_righe_anamnesi_remota

                        for r2 in espandi_righe_anamnesi_remota([resto]):
                            if r2 and not _e_frammento_remota_incompleto(r2):
                                remota.append(r2)
                    except Exception:
                        remota.append(resto)
                continue
            if len(p) >= 8:
                remota.append(p)
    for c in extra_comorb:
        if not c or _e_frammento_remota_incompleto(c):
            continue
        if not any(c.lower() in r.lower() or r.lower() in c.lower() for r in remota):
            remota.append(c)
    remota = [r for r in remota if r and not _e_frammento_remota_incompleto(r)]
    try:
        from core.anamnesi_remota_estrazione import polish_testo_anamnesi_remota_bullets

        return polish_testo_anamnesi_remota_bullets(_as_bullets(remota))
    except Exception:
        return _as_bullets(remota)


def redistribuisci_campi_subjective_objective(soap: Dict[str, Any]) -> Dict[str, Any]:
    """Sposta reperti O fuori da S, comorbidità fuori da medicazioni, remota a bullet."""
    if not isinstance(soap, dict):
        return soap
    sub = soap.get("subjective")
    if not isinstance(sub, dict):
        return soap
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        obj = {}
        soap["objective"] = obj

    o_bits: List[str] = []
    comorb_extra: List[str] = []

    # --- descrizione_sintomi ---
    ds = str(sub.get("descrizione_sintomi") or "").strip()
    # Motivo polish / Pipeline B / V1 lock: do not strip cefalea+cervicale HPI from Motivo.
    _lock_motivo = bool(soap.get("_soap_section_polish_motivo_locked"))
    if not _lock_motivo:
        try:
            from core.soap_pipeline_b.guards import skip_s_postwriters

            _lock_motivo = bool(skip_s_postwriters(soap))
        except Exception:
            _lock_motivo = bool(soap.get("_s_prose_locked"))
    if ds and not _lock_motivo:
        # togli frasi emicrania/cefalea da P1 → comorbidità
        for m in list(_RX_EMICRANIA_IN_P1.finditer(ds)):
            frag = m.group(0).strip()
            if frag:
                comorb_extra.append(re.sub(r"\s+", " ", frag).strip(" ."))
        ds2 = _RX_EMICRANIA_IN_P1.sub(" ", ds)
        ds2 = re.sub(r"\s{2,}", " ", ds2).strip(" .")
        # scrub O leak (modulo esistente) + filtri locali
        try:
            from core.attribuzione_s_o_reperti import rimuovi_reperti_o_da_testo_s

            ds2 = rimuovi_reperti_o_da_testo_s(ds2) or ds2
        except Exception:
            pass
        kept: List[str] = []
        for fr in _split_frasi(ds2):
            if _RX_REPERTO_O_IN_S.search(fr):
                o_bits.append(fr)
                continue
            if re.search(r"(?i)\bemicran|cefalea|mal\s+di\s+testa|dolore\s+alla\s+testa\b", fr):
                comorb_extra.append(fr)
                continue
            kept.append(fr)
        ds2 = _join_frasi(kept)
        try:
            from core.soap_prosa_referto import _taglia_coda_frase_incompleta

            ds2 = _taglia_coda_frase_incompleta(ds2)
        except Exception:
            pass
        sub["descrizione_sintomi"] = ds2

    # --- fattori ---
    for fk in ("fattori_aggravanti", "fattori_allevianti"):
        raw = sub.get(fk)
        if isinstance(raw, str) and raw.strip():
            # pezzi O tolti → o_bits
            for p in re.split(r"[;•]\s*", raw):
                if _RX_REPERTO_O_IN_S.search(p) or re.search(
                    r"(?i)\bsblocc\w*\s+(?:dell['\u2019]?\s*)?anca", p
                ):
                    o_bits.append(p.strip())
            sub[fk] = _pulisci_fattori(raw) or None

    # --- medicazioni ---
    med_raw = str(sub.get("medicazioni_attuali") or "").strip()
    farmaci, comorb_med = _smista_medicazioni(med_raw)
    comorb_extra.extend(comorb_med)
    sub["medicazioni_attuali"] = farmaci or None

    # --- storia ---
    sc = str(sub.get("storia_clinica") or "").strip()
    sc2 = _ripulisci_storia_remota(sc, comorb_extra, o_bits)
    sub["storia_clinica"] = sc2 or None

    # --- riempi O se vuoto / placeholder; mai remota/comorbidità ---
    o_clean = []
    for b in o_bits:
        b = re.sub(r"\s+", " ", str(b or "")).strip(" .;")
        if not b or _RX_PLACEHOLDER_O.match(b):
            continue
        if _e_testo_remota_non_reperto_o(b) or _e_frammento_remota_incompleto(b):
            continue
        # normalizza tono referto (togli «la paziente descrive» su reperti O)
        b = re.sub(
            r"(?i)^(?:la\s+paziente\s+|il\s+paziente\s+)?"
            r"(?:riferisce|descrive|lamenta|percepisce)\s+(?:anche\s+)?",
            "",
            b,
        ).strip()
        if b:
            if b[0].islower():
                b = b[0].upper() + b[1:]
            o_clean.append(b)
    # dedup
    seen_o = set()
    o_uniq: List[str] = []
    for b in o_clean:
        k = b.lower()
        if k in seen_o:
            continue
        seen_o.add(k)
        o_uniq.append(b)

    # Scrub note O già presenti (es. «Alluce: Endometriosi, …»)
    oss_raw = obj.get("osservazioni_esame")
    if isinstance(oss_raw, list) and oss_raw:
        scrubbed_ox: List[str] = []
        for raw in oss_raw:
            cleaned = _scrub_riga_osservazione_esame(str(raw or ""))
            if cleaned:
                scrubbed_ox.append(cleaned)
        obj["osservazioni_esame"] = scrubbed_ox
        oss_raw = scrubbed_ox
    elif isinstance(oss_raw, str) and oss_raw.strip():
        cleaned = _scrub_riga_osservazione_esame(oss_raw)
        obj["osservazioni_esame"] = [cleaned] if cleaned else []
        oss_raw = obj["osservazioni_esame"]

    if o_uniq:
        lim = obj.get("limitazioni_funzionali")
        oss = obj.get("osservazioni_esame")
        if _is_placeholder_o(lim):
            obj["limitazioni_funzionali"] = "\n".join(f"- {x}" for x in o_uniq)
        elif isinstance(lim, str):
            extra = [x for x in o_uniq if x.lower() not in lim.lower()]
            if extra:
                obj["limitazioni_funzionali"] = (lim.rstrip() + "\n" + "\n".join(f"- {x}" for x in extra)).strip()
        if _is_placeholder_o(oss):
            obj["osservazioni_esame"] = list(o_uniq)
        elif isinstance(oss, list):
            low = " ".join(str(x).lower() for x in oss)
            for x in o_uniq:
                if x.lower() not in low:
                    oss.append(x)
            obj["osservazioni_esame"] = oss
        segni = obj.get("segni_clinici")
        if _is_placeholder_o(segni) and o_uniq:
            obj["segni_clinici"] = o_uniq[0]

    soap["subjective"] = sub
    soap["objective"] = obj
    return soap
