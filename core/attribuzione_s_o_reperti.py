# -*- coding: utf-8 -*-
"""Attribuzione S vs O: reperti d'esame non vanno in sintomi riferiti / check-in.

Regola generale (ogni colloquio, non solo alluce):
- Voce paziente (S): dolore, fastidio, limitazioni ADL raccontate in prima persona.
- Reperto terapista (O): esame odierno, teaching sul lettino, ROM/deficit misurati,
  etichette diagnostiche dette in seduta («questo si chiama…»).

ASR spesso etichetta male ``[Paziente]`` il monologo del terapista: il detector
guarda il **contenuto**, non il tag speaker.
"""
from __future__ import annotations

import re
from typing import Any, List

# --- Alluce / 1° raggio (caso frequente) -------------------------------------------------
_RX_ALLUCE_RIGIDO_REPERTO = re.compile(
    r"(?i)\b(?:"
    r"rigidit[aà]\s+(?:dell['\u2019]?\s*|all['\u2019]?\s*)?alluce|"
    r"alluce\s+rigid[oa]|"
    r"hallux\s+rigid\w*|"
    r"luce\s+rigid|"  # ASR: «la luce rigido»
    r"deficit\s+(?:di\s+)?estension\w*.{0,40}(?:1[°º.]?\s*raggio|primo\s+raggio|alluce)|"
    r"(?:1[°º.]?\s*raggio|primo\s+raggio).{0,40}(?:alluce|rigid)|"
    r"deficit\s+estensione/rigidit[aà]\s+1[°º.]?\s*raggio"
    r")\b"
)

_RX_PAZIENTE_RIFERISCE_ALLUCE_O = re.compile(
    r"(?i)\b(?:la\s+paziente\s+)?riferisce\s+(?:anche\s+|inoltre\s+)?"
    r"(?:una\s+)?rigidit[aà]\s+(?:dell['\u2019]?\s*|all['\u2019]?\s*)?alluce\b"
)

_RX_DOLORE_ALLUCE_PAZIENTE = re.compile(
    r"(?i)\b(?:"
    r"(?:dolor\w*|fastid\w*|algie)\s+(?:all['\u2019]?\s*|a\s+l['\u2019]?\s*)?alluce|"
    r"alluce\s+(?:dolor\w*|fa\s+male|mi\s+fa\s+male)|"
    r"mi\s+(?:fa\s+male|duole)\s+(?:l['\u2019]?\s*)?alluce"
    r")\b"
)

# --- Esami strumentali riferiti (non O di seduta) ----------------------------------------
_RX_ESAME_STRUMENTALE_RIFERITO = re.compile(
    r"(?i)\b(?:"
    r"(?:dall['\u2019]?\s*)?(?:eco(?:graf\w*)?|rmn?|risonanza|rx|radiograf\w*|tac|tc)\b|"
    r"referto\s+(?:di\s+)?(?:eco|rm|rx)|"
    r"(?:all['\u2019]?\s*)?(?:ecografia|risonanza|radiografia)\s+(?:(?:ha|hanno)\s+)?(?:mostr|evidenz|usc)"
    r")"
)

# --- Marker generali di esame / teaching (coverage multi-distretto) ----------------------
# Jargon O tipico in voci P1 spurie (palpazione, TART, Tc, sticky, scaleni/tono).
# Corpus-general: niente stringhe paziente-specifiche. Holdout utente = colloqui nuovi.
_RX_MARKER_ESAME_O = re.compile(
    r"(?i)\b(?:"
    r"palpazion\w*|"
    r"alla\s+palpazione|"
    r"dolorabilit[aà]\s+alla\s+palpazione|"
    r"tart\b|"
    r"tart\s*[:=]?\s*[0-3]\b|"
    r"tc\s*[:=]?\s*[0-3]\b|"
    r"tissue\s+change|"
    r"sticky\b|"
    r"scalen\w*|"
    r"(?:tono|iperton\w*|ipoton\w*)\s+(?:degli?\s+|dei\s+|del\s+|della\s+)?"
    r"(?:scalen\w*|muscol\w*)|"
    r"tono\s+muscolar\w*|"
    r"tenderness\b|"
    r"trigger\s*point|"
    r"end[\-\s]?feel\b"
    r")\b"
)

_RX_ATTRIBUZIONE_CLINICO = re.compile(
    r"(?i)\b(?:"
    r"(?:il\s+)?terapista\s+(?:rileva|osserva|nota|palpa|evidenzia|valuta|misura)|"
    r"(?:il\s+)?clinico\s+(?:rileva|osserva|nota|ha\s+(?:rilevato|osservato|testato))|"
    r"all['\u2019]esame(?:\s+obiettivo)?|"
    r"all['\u2019]obiettivit[aà]|"
    r"si\s+(?:evidenzia|osserva|nota|rileva)|"
    r"alla\s+palpazione|"
    r"rilevat[aoe]\s+(?:in\s+seduta|oggi|all['\u2019]esame)|"
    r"in\s+seduta\s+(?:si\s+)?(?:evidenzia|rileva|osserva|nota)|"
    r"valutazione\s+(?:del\s+)?(?:clinico|terapista|funzionale)|"
    r"test\s+(?:ortopedic\w*|funzional\w*|di\s+\w+)\s+(?:positiv|negativ|dolor)"
    r")\b"
)

_RX_TEACHING_O = re.compile(
    r"(?i)\b(?:"
    r"questo\s+si\s+chiama|"
    r"si\s+chiama\s+\w+"
    r"|lo\s+devi\s+trattare|"
    r"devi\s+(?:lavorar|trattar|elasticizz)|"
    r"ti\s+faccio\s+vedere|"
    r"mi\s+sono\s+reso\s+conto\s+che\s+tu|"
    r"secondo\s+me\s+(?:qui|qua|c['\u2019]?hai|hai)|"
    r"funzione\s+di\s+spinta|"
    r"limitazione\s+(?:della\s+)?(?:funzione\s+di\s+)?spinta|"
    r"oltre\s+(?:un\s+)?tot\s+non\s+va|"
    r"non\s+va\s+oltre\s+(?:questa|questo)"
    r")\b"
)

# Deficit/ROM/blocco in stile referto (senza «mi fa male»).
_RX_REPERTO_BIOMECCANICO = re.compile(
    r"(?i)\b(?:"
    r"deficit\s+(?:di\s+)?(?:estension\w*|flession\w*|rotazion\w*|abduzion\w*|adduzion\w*)|"
    r"limitazione\s+(?:del\s+)?(?:r\.?o\.?m\.?|range\s+of\s+motion|escursion\w*)|"
    r"(?:r\.?o\.?m\.?|escursione)\s+(?:ridott\w*|limitat\w*|deficit)|"
    r"blocco\s+(?:in\s+)?(?:estension\w*|flession\w*|rotazion\w*)|"
    r"end[\-\s]?feel\b|"
    r"ipomobilit[aà]\s+(?:articolare|segmentaria)|"
    r"rigidit[aà]\s+(?:articolare|segmentaria|diffusa)\s+(?:rilevat|osservat|in\s+seduta)"
    r")\b"
)

# «La paziente riferisce/descrive/lamenta» + reperto tipico O (non un sintomo).
_RX_PAZIENTE_RIFERISCE_REPERTO_O = re.compile(
    r"(?i)\b(?:la\s+paziente\s+|il\s+paziente\s+)?"
    r"(?:riferisce|descrive|lamenta|ha\s+(?:anche\s+)?notato|si\s+[eè]\s+accort[ao])\s+"
    r"(?:anche\s+|inoltre\s+)?"
    r"(?:una\s+|un\s+)?"
    r"(?:"
    r"rigidit[aà]\s+(?:dell['\u2019]?\s*|all['\u2019]?\s*|di\s+|del\s+)?"
    r"(?:alluce|1[°º.]?\s*raggio|primo\s+raggio|anca|ginocchio|spalla|cervical\w*|lomb\w*)|"
    r"(?:l['\u2019]?\s*)?alluce\s+(?:come\s+)?rigido|"
    r"deficit\s+(?:di\s+)?(?:estension\w*|flession\w*|rom)|"
    r"limitazione\s+(?:del\s+)?(?:rom|movimento)\s+(?:rilevat|osservat|in\s+seduta)|"
    r"(?:un\s+)?blocco\s+(?:a\s+livello\s+(?:dell['\u2019]?\s*)?)?(?:anca|articolare|in\s+estension)|"
    r"ridott[ao]\s+capacit[aà]\s+di\s+spinta"
    r")\b"
)

# Alluce «rigido» + spinta: tipico teaching/esame, anche se LLM lo mette in voce paziente.
_RX_ALLUCE_RIGIDO_SPINTA = re.compile(
    r"(?i)\b(?:"
    r"alluce.{0,100}(?:rigido|rigidit).{0,80}(?:spinta|estension)|"
    r"alluce.{0,60}(?:capacit[aà]\s+di\s+spinta|funzione\s+di\s+spinta)|"
    r"(?:descrive|riferisce|lamenta).{0,50}alluce.{0,40}(?:come\s+)?rigido|"
    r"in\s+particolare\s+all['\u2019]?\s*alluce.{0,80}rigido|"
    r"ridott[ao]\s+capacit[aà]\s+di\s+spinta"
    r")\b"
)

# Blocco anca «notato dalla paziente» ma in realtà rilevato in seduta.
_RX_BLOCCO_ANCA_ATTRIBUITO = re.compile(
    r"(?i)\b(?:"
    r"(?:paziente|ha)\s+(?:anche\s+)?(?:notato|riferisce|descritto).{0,60}"
    r"blocco.{0,40}anca|"
    r"blocco\s+(?:a\s+livello\s+(?:dell['\u2019]?\s*)?)?anca.{0,80}"
    r"(?:aggravav|allentat|trattamento|seduta|terapista)|"
    r"(?:l['\u2019]?\s*)?anca\s+(?:destra|sinistra|dx|sx)?\s+(?:[eè]\s+stata\s+)?sbloccat|"
    r"sblocc\w*\s+(?:dell['\u2019]?\s*)?anca|"
    r"allentament\w*\s+(?:della\s+)?catena\s+muscolare|"
    r"atteggiamento\s+difensivo\s+adattativ"
    r")\b"
)

# Voce paziente forte → non classificare come O solo per «rigidità» generica.
_RX_VOCE_PAZIENTE_FORTE = re.compile(
    r"(?i)\b(?:"
    r"mi\s+(?:fa\s+male|duole|sento|sono)|"
    r"non\s+riesco|"
    r"ho\s+(?:un\s+)?(?:dolore|fastidio|tiraggio)|"
    r"quando\s+(?:cammino|salgo|dormo|mi\s+alzo)|"
    r"da\s+(?:aprile|mesi|settimane|giorni)\s+(?:ho|mi)|"
    r"lament[ao]\s+(?:un\s+)?(?:dolore|fastidio|problema)|"
    r"specie\s+di\s+fascite|"
    r"vescicola|vescica\s+(?:sulla\s+)?pianta"
    r")\b"
)

_RX_SPLIT_FRASI = re.compile(r"(?<=[.!?])\s+|\n+")


def e_reperto_alluce_rigido(testo: str) -> bool:
    """True se il testo è rigidità/hallux rigidus da esame, non dolore all'alluce riferito."""
    t = str(testo or "").strip()
    if not t or len(t) < 8:
        return False
    if _RX_PAZIENTE_RIFERISCE_ALLUCE_O.search(t):
        return True
    if _RX_ALLUCE_RIGIDO_SPINTA.search(t):
        return True
    if not _RX_ALLUCE_RIGIDO_REPERTO.search(t):
        return False
    if _RX_DOLORE_ALLUCE_PAZIENTE.search(t) and not _RX_TEACHING_O.search(t):
        return False
    return True


def e_reperto_o_non_voce_paziente(testo: str) -> bool:
    """True se il testo è (o ripete) un reperto/teaching di esame, non un sintomo paziente.

    Copertura generale: alluce, ROM/deficit, «all'esame», teaching ASR, «riferisce rigidità…»
    su distretti tipici; jargon O (palpazione/TART/Tc/sticky/scaleni). Non scatta su
    dolore/ADL in voce paziente senza marker O.

    Holdout utente = colloqui nuovi (no tuning su grezzi di audit noti).
    """
    t = str(testo or "").strip()
    if not t:
        return False

    # 0) Jargon O esplicito (palpazione, TART, Tc, sticky, scaleni/tono) → esame
    if _RX_MARKER_ESAME_O.search(t):
        return True

    # 1) Alluce / hallux (caso noto)
    if e_reperto_alluce_rigido(t):
        return True

    # 1b) Blocco anca attribuito al paziente ma tipico di esame
    if _RX_BLOCCO_ANCA_ATTRIBUITO.search(t):
        return True

    # 2) Attribuzione esplicita al clinico / esame
    if _RX_ATTRIBUZIONE_CLINICO.search(t):
        return True

    # 3) Teaching / istruzione sul lettino
    if _RX_TEACHING_O.search(t):
        # Teaching generico senza contenuto clinico debole: ok se c'è anatomia/reperto
        if re.search(
            r"(?i)\b(?:alluce|hallux|anca|ginocchi|spalla|cervical|lomb|rom|rigid|"
            r"estension|flession|spinta|articol|blocco)\w*",
            t,
        ):
            return True

    # 4) «Paziente riferisce» + reperto tipico O
    if _RX_PAZIENTE_RIFERISCE_REPERTO_O.search(t):
        return True

    # 5) Biomeccanica da referto — ma non se è chiaramente vissuto paziente
    if _RX_REPERTO_BIOMECCANICO.search(t):
        if _RX_VOCE_PAZIENTE_FORTE.search(t) and not _RX_ATTRIBUZIONE_CLINICO.search(t):
            return False
        return True

    return False


def voce_codice_e_reperto_o_esame(codice: Any) -> bool:
    """True se una riga codice (P1 spuria) descrive reperto O, non sintomo paziente.

    Evidence-gated sul blob condizione/motivazione/citazione — corpus-general.
    """
    if not isinstance(codice, dict):
        return False
    blob = " ".join(
        str(codice.get(k) or "")
        for k in (
            "condizione",
            "diagnosis",
            "descrizione",
            "descrizione_codice",
            "motivazione",
            "citazione_colloquio",
        )
    )
    return e_reperto_o_non_voce_paziente(blob)


def rimuovi_reperti_o_da_testo_s(testo: str) -> str:
    """Toglie frasi di reperto O da prosa S, lasciando sintomi paziente."""
    raw = str(testo or "").strip()
    if not raw:
        return ""
    kept: List[str] = []
    for chunk in _RX_SPLIT_FRASI.split(raw):
        c = chunk.strip().lstrip("-•*").strip()
        if len(c) < 8:
            continue
        # Prima depura clausole O inline (mantiene dolore plantare / ADL se presenti)
        c2 = c
        c2 = re.sub(
            r"(?i)(?:,\s*)?in\s+particolare\s+all['\u2019]?\s*alluce\s*,?\s*"
            r"(?:che\s+descrive\s+come\s+rigido(?:\s+e)?(?:\s+con\s+una\s+ridott[ao]\s+"
            r"capacit[aà]\s+di\s+spinta)?[^.]{0,40})?",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i)(?:,\s*)?che\s+descrive\s+come\s+rigido(?:\s+e)?(?:\s+con\s+"
            r"(?:una\s+)?ridott[ao]\s+capacit[aà]\s+di\s+spinta)?",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i)(?:[,;]\s*)?(?:(?:la\s+paziente\s+|il\s+paziente\s+)?"
            r"riferisce\s+(?:inoltre|anche)\s+)?"
            r"rigidit[aà]\s+(?:dell['\u2019]?\s*|all['\u2019]?\s*|di\s+|del\s+)?"
            r"(?:alluce|1[°º.]?\s*raggio|primo\s+raggio|anca|ginocchio|spalla|"
            r"cervical\w*|lomb\w*)[^.]{0,160}",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i)(?:[,;]\s*)?(?:e\s+)?(?:con\s+una\s+)?ridott[ao]\s+capacit[aà]\s+di\s+spinta[^.]{0,40}",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i)(?:[,;]\s*)?(?:che\s+)?limita\s+(?:la\s+sua\s+)?funzione\s+di\s+spinta[^.]{0,80}",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i)(?:[,;]\s*)?(?:la\s+paziente\s+|il\s+paziente\s+)?"
            r"(?:ha\s+(?:anche\s+)?notato|riferisce|descrive)\s+"
            r"(?:anche\s+)?(?:un\s+)?blocco\s+(?:a\s+livello\s+(?:dell['\u2019]?\s*)?)?anca"
            r"[^.]{0,180}",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i),?\s*(?:e\s+)?il\s+terapista\s+(?:rileva|osserva|nota|palpa|evidenzia)\b[^.;]*",
            "",
            c2,
        ).strip(" ,;")
        c2 = re.sub(
            r"(?i),?\s*all['\u2019]esame(?:\s+obiettivo)?\b[^.;]*",
            "",
            c2,
        ).strip(" ,;")
        # Dopo scrub: scarta solo se resta vuoto o ancora solo-O
        if len(c2) < 8 or e_reperto_o_non_voce_paziente(c2):
            continue
        kept.append(c2)
    if not kept:
        return ""
    out = ". ".join(kept)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = re.sub(r"\.\s*\.", ".", out)
    if out and out[-1] not in ".!?":
        out += "."
    try:
        from core.soap_prosa_referto import _taglia_coda_frase_incompleta

        out = _taglia_coda_frase_incompleta(out)
    except Exception:
        pass
    return out


def condizione_e_hallux_rigidus_da_esame(condizione: str) -> bool:
    """True per etichette codice Hallux rigidus / alluce rigido (non dolore alluce)."""
    t = str(condizione or "").strip().lower()
    if not t:
        return False
    if re.search(r"(?i)\bhallux\s+rigid", t):
        return True
    if re.search(r"(?i)\balluce\s+rigid", t):
        return True
    if re.search(r"(?i)\bm20\.?2\b", t):
        return True
    if re.search(r"(?i)\bfa30\.?1\b", t):
        return True
    if e_reperto_alluce_rigido(t):
        return True
    return False


def e_esame_strumentale_riferito(testo: str) -> bool:
    """True se la riga è un referto eco/RM/RX citato, non un reperto O di seduta."""
    t = str(testo or "").strip()
    if not t or len(t) < 6:
        return False
    return bool(_RX_ESAME_STRUMENTALE_RIFERITO.search(t))


def filtra_esami_strumentali_da_lista_o(righe: list) -> list:
    """Toglie da elenchi O (osservazioni/limitazioni) le voci che sono referti riferiti."""
    if not isinstance(righe, list):
        return []
    out = []
    for r in righe:
        s = str(r or "").strip()
        if not s:
            continue
        if e_esame_strumentale_riferito(s) and not e_reperto_alluce_rigido(s):
            continue
        out.append(r)
    return out


def scrub_esami_strumentali_da_objective(soap: dict) -> dict:
    """Sposta fuori da O i referti strumentali riferiti (restano in S / esami)."""
    if not isinstance(soap, dict):
        return soap
    obj = soap.get("objective")
    if not isinstance(obj, dict):
        return soap
    for key in ("osservazioni_esame", "segni_clinici", "limitazioni_funzionali"):
        val = obj.get(key)
        if isinstance(val, list):
            obj[key] = filtra_esami_strumentali_da_lista_o(val)
        elif isinstance(val, str) and val.strip():
            had_newlines = "\n" in val
            parts = re.split(r"(?<=[.!;])\s+|\n+", val)
            kept = [
                p.strip()
                for p in parts
                if p.strip()
                and not (
                    e_esame_strumentale_riferito(p) and not e_reperto_alluce_rigido(p)
                )
            ]
            # Non flattenare «Distretto: …» multilinea in prosa (rompe scrub O / UI).
            districtish = any(
                re.match(r"(?i)^[A-Za-zÀ-ÿ][\wÀ-ÿ /]{1,40}:\s*\S", p) for p in kept
            )
            joiner = "\n" if had_newlines or districtish else " "
            obj[key] = joiner.join(kept).strip()
    soap["objective"] = obj
    return soap


def scrub_leak_o_da_narrativa(testo: str) -> str:
    """Toglie da narrativa/S frasi di reperto O (alluce e altri) attribuite al paziente."""
    raw = str(testo or "")
    if not raw.strip():
        return raw
    lines_out: List[str] = []
    for line in raw.splitlines():
        core = line.strip().lstrip("-•* ").strip()
        if core and e_reperto_o_non_voce_paziente(core):
            continue
        if _RX_PAZIENTE_RIFERISCE_REPERTO_O.search(line) or _RX_PAZIENTE_RIFERISCE_ALLUCE_O.search(
            line
        ):
            line2 = _RX_PAZIENTE_RIFERISCE_REPERTO_O.sub("", line)
            line2 = _RX_PAZIENTE_RIFERISCE_ALLUCE_O.sub("", line2)
            line2 = re.sub(
                r"(?i)(?:[,;]\s*)?(?:che\s+)?limita\s+(?:la\s+sua\s+)?funzione\s+di\s+spinta[^.\n]{0,80}",
                "",
                line2,
            )
            line2 = re.sub(r"[ \t]{2,}", " ", line2).strip(" -•*,;")
            if not line2.strip() or e_reperto_o_non_voce_paziente(line2):
                continue
            line = line2
        lines_out.append(line)
    out = "\n".join(lines_out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip() if raw.strip() == raw else out


# Alias retrocompatibile
scrub_leak_alluce_o_da_narrativa = scrub_leak_o_da_narrativa
