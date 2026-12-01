# -*- coding: utf-8 -*-
"""Pulizia prosa referto: meno tracce ASR, virgolette dialogo, meta «il terapista», sintassi."""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List

# Virgolette che riproducono il colloquio
_RE_QUOTE_BLOCK = re.compile(r"['\"]([^'\"]{4,120})['\"]")

# Meta-narrativa terapista in O/A/S
_RE_TERAPISTA_META = re.compile(
    r"(?i)^\s*(?:[-*•]\s*)?(?:il\s+)?terapista\s+"
    r"(?:osserva|nota|rileva|identifica|descrive|sottolinea|valuta|utilizza|evidenzia)"
    r"(?:\s+che)?\s+(?:che\s+)?(?:il\s+paziente\s+(?:ha|presenta)\s+)?",
)
_RE_TERAPISTA_META_INLINE = re.compile(
    r"(?i)(?:^|[.!?]\s+|;\s*)(?:il\s+)?terapista\s+"
    r"(?:osserva|nota|rileva|identifica|descrive|sottolinea|valuta|evidenzia)"
    r"(?:\s+che)?\s+(?:che\s+)?(?:il\s+paziente\s+(?:ha|presenta)\s+)?"
)
_RE_PROBABILMENTE_ASR = re.compile(
    r"(?i)\b(?:probabilmente|possibile(?:mente)?)\s+(?:sperone|condropatia|spina\s+di\s+viale|crest[ae])\b",
)

_ASR_GARBAGE = (
    r"varkoxia|mugliano|pasta\s+per\s+il\s+prezzo|campo\s+biomedico|"
    r"crest[ae]\s+di\s+\[indirizzo\]|spina\s+di\s+viale|non\s+ce\s+la\s+fa"
)

_RE_PLAN_VERBOSO = re.compile(
    r"(?i)^\s*(?:continuare\s+a\s+lavorare\s+per|accompagnare\s+il\s+paziente\s+per)\s+",
)

# P: «passiva» → «assistita» se il paziente collabora / segue il movimento
_RX_MOBILIZZAZIONE_PASSIVA = re.compile(
    r"(?i)\bmobilizzaz(?:ione|ioni)\s+passiv([ae])\b"
)
_RX_CUE_MOBILIZZAZIONE_ASSISTITA = re.compile(
    r"(?i)\b(?:"
    r"seguir[e]\s+(?:il|i|un|una)\s+moviment\w*|"
    r"ginnastica|"
    r"insieme|"
    r"collabor(?:a|azione|ando)\w*|"
    r"partecip(?:a|azione|ando)\w*|"
    r"paziente\s+(?:segue|esegue|partecip\w*|collabor\w*)|"
    r"con\s+(?:la\s+)?collaborazione|"
    r"guidat[ao]\s+(?:dal|dalla|dal\s+paziente)|"
    r"attivo[- ]?assistit\w*"
    r")"
)
_RX_CUE_MOBILIZZAZIONE_VERA_PASSIVA = re.compile(
    r"(?i)\b(?:"
    r"arto\s+inerte|senza\s+collaborazione|completamente\s+passiv|"
    r"rilassat[oa]\s+complet|passiv[ao]\s+pura|"
    r"terapista\s+(?:muove|mobilita)\s+(?:da\s+solo|l['\u2019]?arto)"
    r")\b"
)

# Dump dialogo / ASR grezzo in A (non giudizio clinico)
_RE_DUMP_ASR = re.compile(
    r"(?i)\b("
    r"non\s+so\s+(?:che|se|cosa)|che\s+cos[eèé]|le\s+mie\s+email|"
    r"sto\s+sacro|percetta|dando\s+l['’]odore|yoga\s+e\s+mentre|"
    r"\[(?:paziente|terapista)\]|terapista\s*:"
    r")\b"
)


def is_dump_asr_in_referto(testo: str) -> bool:
    """True se il blocco sembra dialogo ASR grezzo, non prosa da referto."""
    t = str(testo or "").strip()
    if len(t) < 40:
        return False
    if _RE_DUMP_ASR.search(t):
        return True
    if t.count("?") >= 2 and len(t) > 100:
        return True
    # Molte frasi monche / ripetizioni tipiche ASR
    if re.search(r"(?i)\bdi\s+di\s+\w+", t) and re.search(r"(?i)\bnon\s+[eè]\s+", t):
        return True
    return False


# Congiunzioni / prep orfane a fine clausola (join mid-sentence / scrub).
_RX_DANGLING_CONJ_END = re.compile(
    r"(?i)\s+(?:e|ed|o|od|di|da|con|per|a|in|su|tra|fra)\s*$"
)
_RX_DANGLING_CONJ_BEFORE_PUNCT = re.compile(
    r"(?i)\s+(?:e|ed|o|od|di|da|con|per|a|in|su|tra|fra)\s*([.,;:])(?=\s|$)"
)
_RX_DANGLING_CONJ_SENTENCE_JOIN = re.compile(
    r"(?i)\s+(?:e|ed|o|od|di|da|con|per)\s*\.\s+(?=[A-ZÀÈÉÌÒÙ])"
)


def ripara_congiunzioni_dangling(testo: str) -> str:
    """
    Ripara code tipo «insorgenza di dolore e.» / «dolore e ,» / join «e. Il giorno…».

    Causa tipica: ``_lc_join`` / splice che chiude con punto una clausola già
    terminata da congiunzione dopo uno strip mid-frase.
    """
    t = str(testo or "").strip()
    if not t:
        return ""
    # «… dolore e. Il giorno…» → «… dolore. Il giorno…»
    t = _RX_DANGLING_CONJ_SENTENCE_JOIN.sub(". ", t)
    # «… dolore e.» / «… di ,» a fine pezzo o prima di punteggiatura
    t = _RX_DANGLING_CONJ_BEFORE_PUNCT.sub(r"\1", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    t = re.sub(r"\.\s*\.", ".", t)
    return t.strip()


def _taglia_coda_frase_incompleta(testo: str) -> str:
    """Elimina code mozzate tipiche di token-limit/scrub («… con l'», «… di un»)."""
    t = ripara_congiunzioni_dangling(str(testo or "").strip())
    if len(t) < 24:
        return t
    # Congiunzione nuda a fine testo senza punto ancora: togli la coda
    if _RX_DANGLING_CONJ_END.search(t):
        t = _RX_DANGLING_CONJ_END.sub("", t).rstrip(" ,;")
        if t and t[-1] not in ".!?":
            t += "."
    # Coda che termina con prep/articolo incompleto
    if re.search(
        r"(?i)(?:^|[\s,;:])(?:con|di|da|su|per|tra|fra|a|in|e|o)\s+"
        r"(?:l['\u2019]|un['\u2019]|d['\u2019]|dell['\u2019]|all['\u2019]|"
        r"il|la|lo|gli|le|un|una|del|della|dei|degli|delle|questo|questa|quella)?\s*$",
        t,
    ):
        # Taglia fino all'ultimo terminatore di frase
        cut = max(t.rfind("."), t.rfind("!"), t.rfind("?"))
        if cut >= 20:
            t = t[: cut + 1].strip()
        else:
            t = re.sub(
                r"(?i)(?:[,;:]?\s+)?(?:con|di|da|su|per|tra|fra|a|in|e|o)\s+"
                r"(?:l['\u2019]|un['\u2019]|d['\u2019]|dell['\u2019]|all['\u2019]|"
                r"il|la|lo|gli|le|un|una|del|della|dei|degli|delle)?\s*$",
                "",
                t,
            ).strip(" ,;")
            if t and t[-1] not in ".!?":
                t += "."
    return ripara_congiunzioni_dangling(t)


_RX_DOMINIO_TELEGRAPH = re.compile(
    r"(?i)(?:[-*•]\s*)?(?:riferisce\s+)?"
    r"(cervicale|collo|lombare|schiena|piede|spalla|ginocchio|anca|"
    r"masticazione|mandibolare|mano|dorsale|cefalea)\s*:\s*"
)
# Soft intros — NO «A livello X» (amplifica se il body lo ha già; vietato in canone S).
_DOMAIN_INTRO: Dict[str, str] = {
    "cervicale": "Al collo",
    "collo": "Al collo",
    "lombare": "Alla schiena",
    "schiena": "Alla schiena",
    "piede": "Al piede",
    "spalla": "Alla spalla",
    "ginocchio": "Al ginocchio",
    "anca": "All'anca",
    "masticazione": "Per la masticazione",
    "mandibolare": "Alla mandibola",
    "mano": "Alla mano",
    "dorsale": "Al dorso",
    "cefalea": "Per la cefalea",
}
# Prefissi locativi ridondanti col dominio (body già li porta) → strip prima dell'intro.
_DOMAIN_LOCATIVE_PREFIX: Dict[str, str] = {
    "cervicale": (
        r"(?:a\s+livello\s+(?:della\s+|del\s+)?cervical\w*"
        r"|al\s+collo|alla\s+cervicale)"
    ),
    "collo": (
        r"(?:a\s+livello\s+(?:della\s+|del\s+)?(?:cervical\w*|collo)"
        r"|al\s+collo|alla\s+cervicale)"
    ),
    "lombare": (
        r"(?:a\s+livello\s+(?:della\s+|del\s+)?lombar\w*"
        r"|alla\s+schiena|al\s+lombare)"
    ),
    "schiena": (
        r"(?:a\s+livello\s+(?:della\s+|del\s+)?(?:lombar\w*|schiena)"
        r"|alla\s+schiena)"
    ),
    "piede": r"(?:a\s+livello\s+(?:del\s+)?piede|al\s+piede)",
    "spalla": r"(?:a\s+livello\s+(?:della\s+)?spalla|alla\s+spalla)",
    "ginocchio": r"(?:a\s+livello\s+(?:del\s+)?ginocchio|al\s+ginocchio)",
    "anca": r"(?:a\s+livello\s+(?:dell['\u2019]?|dell[a]?|del\s+)?anca|all['\u2019]?anca)",
    "masticazione": (
        r"(?:a\s+livello\s+(?:della\s+)?(?:masticazione|mandibol\w*)"
        r"|per\s+la\s+masticazione|alla\s+masticazione|alla\s+mandibola)"
    ),
    "mandibolare": (
        r"(?:a\s+livello\s+(?:della\s+)?mandibol\w*|alla\s+mandibola)"
    ),
    "mano": r"(?:a\s+livello\s+(?:della\s+)?mano|alla\s+mano)",
    "dorsale": r"(?:a\s+livello\s+(?:della\s+|del\s+)?dorsal\w*|al\s+dorso)",
    "cefalea": r"(?:a\s+livello\s+(?:della\s+)?cefalea|per\s+la\s+cefalea)",
}
_RX_DUP_A_LIVELLO_ECHO = re.compile(
    r"(?i)\b(a\s+livello\s+[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)
_RX_DUP_ALLA_SEDE_ECHO = re.compile(
    r"(?i)\b((?:al|alla|allo|ai|alle|nel|nella|nello|nei|nelle)\s+"
    r"[a-zàèéìòù][\wàèéìòù\-]*)\s*,\s*\1\b"
)


def collapse_locative_echoes_s(text: str) -> str:
    """Collassa eco «A livello X, a livello X» / «Alla spalla, alla spalla» (N-fold)."""
    t = str(text or "")
    if not t:
        return t
    prev = None
    for _ in range(8):
        if t == prev:
            break
        prev = t
        t = _RX_DUP_A_LIVELLO_ECHO.sub(r"\1", t)
        t = _RX_DUP_ALLA_SEDE_ECHO.sub(r"\1", t)
        t = re.sub(r"\s*,\s*,+", ", ", t)
        t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


def _strip_domain_locative_prefix(dom: str, body: str) -> str:
    """Toglie prefisso locativo ridondante col dominio (anche eco ripetuta)."""
    b = collapse_locative_echoes_s(str(body or "")).strip(" ,;.")
    if not b:
        return ""
    pat = _DOMAIN_LOCATIVE_PREFIX.get(str(dom or "").lower())
    if not pat:
        return b
    # Ripeti strip: «A livello cervicale, a livello cervicale, dolore» → «dolore»
    for _ in range(6):
        nxt = re.sub(rf"(?i)^(?:{pat})\s*,?\s*", "", b).strip(" ,;.")
        if nxt == b:
            break
        b = nxt
    return b


def _ensure_period_clinica(s: str) -> str:
    t = re.sub(r"\s+", " ", str(s or "").strip())
    if not t:
        return ""
    if not t.endswith((".", "!", "?")):
        t += "."
    return t


def _cap_frase_clinica(s: str) -> str:
    t = str(s or "").strip()
    if not t:
        return ""
    if t[0].islower():
        return t[0].upper() + t[1:]
    return t


def _de_mash_dominio_colon(text: str) -> str:
    """
    Trasforma mash «Riferisce cervicale: … Piede: …» / «Cervicale: A livello…»
    in prosa cronologica (niente header telegrafico; niente intro che amplifica).
    """
    t = str(text or "").strip()
    if not t:
        return t
    t = collapse_locative_echoes_s(t)
    matches = list(_RX_DOMINIO_TELEGRAPH.finditer(t))
    if not matches:
        return t
    if len(matches) < 2 and matches[0].start() > 0:
        return t

    frasi: List[str] = []
    pre = t[: matches[0].start()].strip().strip(" ,;.-*")
    pre = re.sub(r"^[-*•.\s]+", "", pre).strip(" ,;.")
    if pre and not re.match(r"(?i)^riferisce\s*$", pre):
        frasi.append(pre)

    for i, m in enumerate(matches):
        dom = str(m.group(1) or "").lower()
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(t)
        body = re.sub(r"\s+", " ", t[start:end].strip()).strip(" ,;.")
        body = _strip_domain_locative_prefix(dom, body)
        if not body:
            continue
        # Primo dominio: body nudo (già clinico); niente «A livello…» ridondante.
        if not frasi and i == 0 and not pre:
            frasi.append(_cap_frase_clinica(body))
            continue
        intro = _DOMAIN_INTRO.get(dom, f"Riguardo a {dom}")
        # Se dopo lo strip il body già apre come l'intro → non duplicare.
        intro_l = intro.lower().rstrip(", ")
        body_cmp = body.lower()
        if body_cmp.startswith(intro_l):
            frasi.append(_cap_frase_clinica(body))
            continue
        body_l = body[0].lower() + body[1:] if body and body[0].isupper() else body
        frasi.append(f"{intro}, {body_l}")

    if not frasi:
        return t
    out = ". ".join(_ensure_period_clinica(f.rstrip(".")) for f in frasi if f)
    out = re.sub(r"\.\s*\.", ".", out).strip()
    out = re.sub(r"(?m)^\s*-\.\s*", "", out)
    out = re.sub(r"\s-\.\s+", " ", out)
    return collapse_locative_echoes_s(out)


def ripara_prosa_descrizione_sintomi(testo: str) -> str:
    """
    Post-process deterministico per ``descrizione_sintomi`` / Sintomi principali:
    spacing, ASR (l. → la, di.tranquillità), frammenti spezzati, dedup fastidio/dolore,
    de-mash etichette dominio inline (Cervicale:, Piede:).
    """
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    t = testo.replace("\r\n", "\n").strip()
    t = ripara_congiunzioni_dangling(t)

    # «Riferisce viene per» → «Viene per» (depura stack motivo)
    t = re.sub(r"(?i)^riferisce\s+viene\s+per\s+", "Viene per ", t)
    t = re.sub(r"(?i)(?<=[.!?])\s+riferisce\s+viene\s+per\s+", " Viene per ", t)

    # ASR: prep+punto attaccato («di.tranquillità»)
    t = re.sub(
        r"(?i)\b(di|da|in|su|per|con|tra|fra|del|della|dello|dei|degli|delle)\."
        r"([a-zàèéìòù])",
        r"\1 \2",
        t,
    )
    # ASR: articolo «l. Equitazione» / «l. equitazione»
    t = re.sub(r"(?i)^l\.\s+([aeiouàèéìòù])", lambda m: "l'" + m.group(1).lower(), t)
    t = re.sub(r"(?i)^l\.\s+([a-zàèéìòù])", lambda m: "la " + m.group(1).lower(), t)
    t = re.sub(
        r"(?i)(?<=[.;!?]) l\.\s+([aeiouàèéìòù])",
        lambda m: " l'" + m.group(1).lower(),
        t,
    )
    t = re.sub(
        r"(?i)(?<=[.;!?]) l\.\s+([a-zàèéìòù])",
        lambda m: " la " + m.group(1).lower(),
        t,
    )
    t = re.sub(
        r"(?i)(?<=[,;]) l\.\s+([aeiouàèéìòù])",
        lambda m: " l'" + m.group(1).lower(),
        t,
    )
    t = re.sub(
        r"(?i)(?<=[,;]) l\.\s+([a-zàèéìòù])",
        lambda m: " la " + m.group(1).lower(),
        t,
    )
    t = re.sub(r"(?i)\bl\.\s+([A-ZÀÈÉÌÒÙ])", lambda m: "la " + m.group(1).lower(), t)
    # Virgolette/apostrofi spurii ASR
    t = re.sub(r"(?i)tranquillit[aà]['\u2019]", "tranquillità", t)
    t = re.sub(r"(?<=[a-zàèéìòù])['\u2019](?=\s|[,.;!?]|$)", "", t)

    # Punto senza spazio («periodo.Successivamente»)
    t = re.sub(r"\.(?=[A-ZÀÈÉÌÒÙa-zàèéìòù])", ". ", t)

    # Frammenti spezzati: «come una. Percezione» / «come un. Sorta»
    t = re.sub(
        r"(?i)\bcome\s+una\.\s+Percezione\b",
        "come una percezione",
        t,
    )
    t = re.sub(
        r"(?i)\b(una|un|il|la|lo|le|i|gli|al|alla|del|della|di|da|in|su|per|con)\.\s+"
        r"([A-ZÀÈÉÌÒÙ][a-zàèéìòù]+)",
        lambda m: f"{m.group(1)} {m.group(2).lower()}",
        t,
    )

    # Dedup stub fastidio/dolore
    t = re.sub(r"(?i)\bfastidio\s+dolore\b", "fastidio", t)
    t = re.sub(r"(?i)\bfastidio\s+dolorabilit[aà]\b", "dolorabilità", t)
    t = re.sub(r"(?i)\bfastidio\s*/\s*fastidio\b", "fastidio", t)
    t = re.sub(
        r"(?i)\b(?:riferisce\s+inoltre|segnala\s+inoltre|riferisce\s+anche)\.\s+"
        r"(?:fastidio|dolore)\b",
        lambda m: m.group(0).replace(". ", " "),
        t,
    )
    t = re.sub(
        r"(?i)\b(?:segnala\s+inoltre|riferisce\s+inoltre|riferisce\s+anche)\.\s*$",
        "",
        t,
    ).strip()
    t = re.sub(r"(?i)\b(?:segnala\s+inoltre|riferisce\s+anche)\.\s+(?=[A-Z])", ". ", t)

    t = re.sub(r"(?i)\bcon\s+decorso\s+di\s+e\b", "con decorso di circa un mese e", t)
    t = re.sub(r"(?i)\bdecorso\s+di\s+e\b", "decorso di circa un mese e", t)

    # De-mash «Dominio: body» inline
    t = _de_mash_dominio_colon(t)

    # Spacing e punteggiatura
    t = re.sub(r"[^\S\n]{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r",\s*,+", ", ", t)
    t = re.sub(r"\.\s*\.", ".", t)
    t = ripara_congiunzioni_dangling(t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t.strip()


def ripara_sintassi_prosa_clinica(testo: str) -> str:
    """
    Ripara sgrammaticature tipiche LLM/ASR in prosa clinica:
    «Nota anche sente…», «Che la gamba…», «unOra», meta terapista,
    periodi spezzati («come. Specie», «tiraggio. Che si accentua»),
    leak lettera SOAP («O Sindrome…»).
    """
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    t = ripara_prosa_descrizione_sintomi(testo.replace("\r\n", "\n").strip())

    # Leak lettera SOAP (O/S/P) senza trattino — es. «O Sindrome del piriforme»
    try:
        from core.soap_step1_invariants import strip_soap_section_prefix_leak

        t = strip_soap_section_prefix_leak(t) or t
    except Exception:
        pass

    # Glue tipici: unOra → un'ora ; postCamminata → post Camminata (solo camel interno)
    t = re.sub(r"(?i)\bunOra\b", "un'ora", t)
    t = re.sub(r"(?<=[a-zàèéìòù])(?=[A-ZÀÈÉÌÒÙ][a-zàèéìòù])", " ", t)

    # VAS spezzati / senza slash: «da. VAS 8 10 a 5 10» → «da VAS 8/10 a 5/10»
    t = re.sub(r"(?i)\bda\.\s*VAS\b", "da VAS", t)
    t = re.sub(
        r"(?i)\bVAS\s*(\d{1,2})\s*[/\-–]?\s*(\d{1,2})\b",
        r"VAS \1/\2",
        t,
    )
    # Coppia «da 8 10 a 5 10» (senza etichetta VAS ripetuta sul secondo valore)
    t = re.sub(
        r"(?i)\b(da|a)\s+(\d{1,2})\s+(\d{1,2})\s+(a)\s+(\d{1,2})\s+(\d{1,2})\b",
        r"\1 \2/\3 \4 \5/\6",
        t,
    )
    # «VAS 8/10 a 5 10» → «VAS 8/10 a 5/10»
    t = re.sub(
        r"(?i)(VAS\s*\d{1,2}/\d{1,2}\s+a\s+)(\d{1,2})\s+(\d{1,2})\b",
        r"\1\2/\3",
        t,
    )

    # Spezzature tipiche PDF/LLM: «di. Tiraggio», «un. Un», «d. Ore», «una.scossa»
    t = re.sub(r"(?i)\bdi\.\s+([A-ZÀÈÉÌÒÙ])", lambda m: "di " + m.group(1).lower(), t)
    t = re.sub(r"(?i)\bun\.\s+Un\b", "un", t)
    t = re.sub(r"(?i)\buna\.\s+Una?\b", "una", t)
    t = re.sub(r"(?i)\bd\.\s*[Oo]re\b", "d'ore", t)
    t = re.sub(r"(?i)\bd\s+[Oo]re\b", "d'ore", t)
    t = re.sub(r"(?i)\buna\.([a-zàèéìòù])", r"una \1", t)
    t = re.sub(r"(?i)\bun\.([a-zàèéìòù])", r"un \1", t)
    # «come se fosse. tirata» (continua minuscola) — non toccare «fosse. Da circa»
    t = re.sub(
        r"(?i:come se fosse)\.\s+(?=[a-zàèéìòù])",
        "come se fosse ",
        t,
    )
    # Metafora ASR tipica (clavicola): punto spurio che tronca «corta»
    t = re.sub(
        r"(?i)(sensazione\s+di\s+tiraggio[^.]{0,80}come se fosse)\.\s+"
        r"(?=(Da\s+circa|Avverte|Inoltre|Segnala))",
        r"\1 corta. ",
        t,
    )
    t = re.sub(r"(?i)\buna,\s+", "una ", t)
    t = re.sub(r"(?i)\bun['\u2019]?\.\s*ora\b", "un'ora", t)

    # Coda mozzata (token limit / scrub): «… gestita, con l'» → taglia all'ultima frase completa
    t = _taglia_coda_frase_incompleta(t)

    # «scossa elettrica. A un dito» → continuità
    t = re.sub(
        r"(?i)(scossa elettrica)\.\s+A\s+(un\s+dito)",
        r"\1 a \2",
        t,
    )

    # Meta terapista (inizio o mid-frase)
    t = re.sub(
        r"(?i)(?:^|(?<=[.!?]\s)|(?<=;\s))(?:il\s+)?terapista\s+"
        r"(?:osserva|nota|rileva|identifica|descrive|sottolinea|valuta|evidenzia|utilizza)"
        r"(?:\s+che)?\s+(?:il\s+paziente\s+(?:ha|presenta)\s+)?",
        "",
        t,
    )

    # «Nota anche sente X» / «Nota anche il paziente percepisce»
    t = re.sub(r"(?i)\bnota\s+anche\s+sente\b", "Riferisce anche", t)
    t = re.sub(
        r"(?i)\bnota\s+anche\s+(?:il\s+paziente\s+)?(?:percepisce|riferisce|avverte)\b",
        "Riferisce anche",
        t,
    )
    t = re.sub(r"(?i)\bnota\s+anche\b", "Riferisce anche", t)

    # Periodo spezzato: «descrive come. Specie» / «come una. Specie» / «come un. Specie»
    t = re.sub(
        r"(?i)\bdescrive\s+come\s+(?:un['\u2019]?a?\s*)?\.\s+Specie\s+di\b",
        "descrive come una specie di",
        t,
    )
    t = re.sub(
        r"(?i)\bcome\s+una\.\s+Specie\s+di\b",
        "come una specie di",
        t,
    )
    t = re.sub(
        r"(?i)\bcome\s+un['\u2019]?\.\s+Specie\s+di\b",
        "come una specie di",
        t,
    )
    t = re.sub(
        r"(?i)\bdescrive\s+come\.\s+Specie\s+di\b",
        "descrive come una specie di",
        t,
    )
    t = re.sub(
        r"(?i)\bcome\.\s+Specie\s+di\b",
        "come una specie di",
        t,
    )
    t = re.sub(
        r"(?i)\bdescrive\s+come\s+(?:un['\u2019]?a?\s*)?\.\s+(?:Una\s+)?sorta\s+di\b",
        "descrive come una sorta di",
        t,
    )
    t = re.sub(
        r"(?i)\bcome\s+una\.\s+(?:Una\s+)?sorta\s+di\b",
        "come una sorta di",
        t,
    )
    t = re.sub(
        r"(?i)\bdescrive\s+come\.\s+(?:Una\s+)?sorta\s+di\b",
        "descrive come una sorta di",
        t,
    )
    t = re.sub(
        r"(?i)\bcome\.\s+(?:Una\s+)?sorta\s+di\b",
        "come una sorta di",
        t,
    )
    # «che descrive come. E presente» PRIMA di togliere il punto dopo «come»
    t = re.sub(
        r"(?i)\.\s+[EÈ]\s+(presente|accentuat\w*|notat\w*|associat\w*|descritt\w*)\b",
        r", ed è \1",
        t,
    )
    t = re.sub(r"(?i)\bdescrive\s+come\.\s+", "descrive come ", t)
    t = re.sub(r"(?i)\bcome\s+una\.\s+(?=[A-ZÀÈÉÌÒÙ])", "come una ", t)
    t = re.sub(r"(?i)\bcome\.\s+(?=[A-ZÀÈÉÌÒÙ])", "come ", t)

    # «sensazione di. Sindrome» / «una. Scossa» → ripristina continuità
    def _glue_prep_punto(m: re.Match) -> str:
        prep = m.group(1)
        nxt = m.group(2)
        return f"{prep} {nxt.lower()}"

    t = re.sub(
        r"(?i)\b(di|come|una|un|del|della|dello|dei|degli|delle|il|la|lo|le|"
        r"i|gli|al|alla|allo|ai|agli|alle)\.\s+([A-ZÀÈÉÌÒÙ][a-zàèéìòù]+)",
        _glue_prep_punto,
        t,
    )
    # Residuo se il punto era già stato tolto: «descrive come E presente»
    t = re.sub(
        r"(?i)\bcome\s+[EÈ]\s+(presente|accentuat\w*|notat\w*|associat\w*|descritt\w*)\b",
        r"come ed è \1",
        t,
    )
    # «una, scossa» / articolo + virgola spurio prima di nome
    t = re.sub(r"(?i)\b(una|un|il|la|lo|le)\s*,\s+(?=[a-zàèéìòù])", r"\1 ", t)

    # Continuazione preposizionale dopo punto spurio (classe generale, non anatomia):
    # «…. Al/Nel/Sul …» che riprende il complemento del periodo precedente.
    # Esclude aperture discorsive tipiche di frase nuova («Alla visita…», «Nel frattempo…»).
    def _glue_prep_continuazione(m: re.Match) -> str:
        prep = (m.group(1) or "").lower()
        nxt = (m.group(2) or "").lower()
        if nxt in {
            "visita",
            "seduta",
            "successiva",
            "frattempo",
            "corso",
            "mentre",
            "momento",
            "fine",
            "mattina",
            "sera",
            "notte",
            "giorno",
            "esame",
            "palpazione",
            "valutazione",
            "controllo",
            "riposo",
            "carico",
            "movimento",
        }:
            return m.group(0)
        return f" {prep} {nxt}"

    t = re.sub(
        r"\.\s+(Al|Alla|Alle|Ai|Agli|Dal|Dalla|Dallo|Dai|Dagli|Dalle|"
        r"Nel|Nella|Nello|Nei|Negli|Nelle|Sul|Sulla|Sullo|Sui|Sugli|Sulle|"
        r"Col|Colla|Coi|Con)\s+"
        r"([A-ZÀÈÉÌÒÙa-zàèéìòù][\w’']*)",
        _glue_prep_continuazione,
        t,
    )

    # Participio/aggettivo spezzato: «tiraggio. Accentuata» / «tiraggio. Intenso»
    t = re.sub(
        r"\.\s+(Accentuat[oaie]|Present[ei]|Peggiorat[oa]|Migliorat[oa]|"
        r"Irradiat[oa]|Associat[oa]|Descritt[oa]|Intens[oaie]|Lieve|"
        r"Marcato|Marcata|Diffuso|Diffusa)\b",
        lambda m: " " + m.group(1).lower()
        if m.group(1).lower().startswith("intens")
        else ", " + m.group(1).lower(),
        t,
    )
    # Qualificatore «intenso» spezzato e poi riattaccato senza virgola
    t = re.sub(
        r"(?i)\b([a-zàèéìòù]{3,})\s+intens([oaie])\b",
        r"\1 intens\2",
        t,
    )

    # «(es. Durante…» → «(es. durante…»
    t = re.sub(r"(?i)\(\s*es\.\s+([A-ZÀÈÉÌÒÙ])", lambda m: "(es. " + m.group(1).lower(), t)

    # Relativa spezzata: «tiraggio. Che si accentua» → «tiraggio, che si accentua»
    t = re.sub(
        r"\.\s+Che\s+(si|viene|peggiora|migliora|persiste|accentua|irradia|"
        r"compaiono|compare|aumenta|diminuisce)\b",
        r", che \1",
        t,
    )
    t = re.sub(
        r"\.\s+che\s+(si|viene|peggiora|migliora|persiste|accentua|irradia|"
        r"compaiono|compare|aumenta|diminuisce)\b",
        r", che \1",
        t,
    )

    # Frasi che iniziano con «Che …» (subordinata dangling) → «Riferisce che …»
    # Solo se resta davvero a inizio periodo dopo le riparazioni sopra.
    def _fix_che_iniziale(m: re.Match) -> str:
        pref = m.group(1) or ""
        rest = m.group(2) or ""
        return f"{pref}Riferisce che {rest}"

    t = re.sub(
        r"(^|[.!?]\s+)[Cc]he\s+((?:la|il|lo|le|i|gli|una?|l['’])\s+\w+)",
        _fix_che_iniziale,
        t,
    )

    # Residui ASR tipici: «Al cinema)» / parentesi orfane
    t = re.sub(r"(?i)\bal\s+cinema\)\s*", "", t)
    t = re.sub(r"(?i)(?<=[.!?]\s)[Aa]l\s+\w{3,12}\)\s+", "", t)
    t = re.sub(r"\s+\)", ")", t)
    t = re.sub(r"\(\s+", "(", t)
    # Hedging meta in S
    t = re.sub(r"(?i),\s*non\s+giudicabile\b", "", t)
    t = re.sub(r"(?i)\s+non\s+giudicabile\b", "", t)
    # Evita «strano e, presente» dopo rimozione hedging
    t = re.sub(r"(?i)\be,\s+presente\b", "e presente", t)
    t = re.sub(r"(?i),\s*,+", ", ", t)

    # Doppio spazio / punteggiatura
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?]){2,}", r"\1", t)
    t = re.sub(r",\s*,+", ", ", t)

    # Maiuscola dopo punto (non dopo abbreviazioni es./ecc./etc./cfr.)
    def _cap_after_punct(m: re.Match) -> str:
        return m.group(1) + m.group(2).upper()

    t = re.sub(
        r"(?<!\bes)(?<!\becc)(?<!\betc)(?<!\bcfr)([.!?]\s+)([a-zàèéìòù])",
        _cap_after_punct,
        t,
    )
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t.strip()


def pulisci_prosa_referto(testo: str) -> str:
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    t = testo.strip()
    if is_dump_asr_in_referto(t):
        return ""

    def _parafrasa_quote(m: re.Match) -> str:
        inner = (m.group(1) or "").strip()
        if not inner:
            return ""
        inner = inner[0].upper() + inner[1:] if len(inner) > 1 else inner.upper()
        if inner.endswith((".", "!", "?")):
            return inner
        return inner + "."

    t = _RE_QUOTE_BLOCK.sub(_parafrasa_quote, t)
    t = ripara_sintassi_prosa_clinica(t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def pulisci_prosa_referto_preserva_paragrafi(testo: str) -> str:
    """Come ``pulisci_prosa_referto`` ma mantiene i doppi a capo tra paragrafi."""
    if not isinstance(testo, str) or not testo.strip():
        return testo if isinstance(testo, str) else ""
    raw = testo.replace("\r\n", "\n").strip()
    if "\n\n" not in raw:
        return pulisci_prosa_referto(raw)
    parti = [pulisci_prosa_referto(p) for p in re.split(r"\n\s*\n", raw)]
    return "\n\n".join(p for p in parti if p and p.strip())


def riscrivi_mobilizzazione_passiva_assistita(voce: str) -> str:
    """
    In P: «Mobilizzazione passiva» → «assistita» se ci sono cue di collaborazione
    (seguire il movimento, ginnastica, insieme, …). Lascia «passiva» solo se
    esplicitamente arto inerte / senza collaborazione.
    """
    t = str(voce or "")
    if not t or not _RX_MOBILIZZAZIONE_PASSIVA.search(t):
        return t
    if _RX_CUE_MOBILIZZAZIONE_VERA_PASSIVA.search(t):
        return t
    if not _RX_CUE_MOBILIZZAZIONE_ASSISTITA.search(t):
        return t

    return _RX_MOBILIZZAZIONE_PASSIVA.sub(
        lambda m: re.sub(
            r"(?i)passiv([ae])$",
            lambda x: f"assistit{x.group(1).lower()}",
            m.group(0),
            count=1,
        ),
        t,
    )


def pulisci_voce_piano(voce: str) -> str:
    if not isinstance(voce, str):
        return ""
    t = voce.strip()
    if not t:
        return ""
    t = pulisci_prosa_referto(t)
    t = _RE_TERAPISTA_META.sub("", t).strip()
    t = re.sub(_RE_PLAN_VERBOSO, "", t).strip()
    t = re.sub(r"(?i)" + _ASR_GARBAGE, "", t).strip()
    t = riscrivi_mobilizzazione_passiva_assistita(t)
    t = re.sub(r"\s{2,}", " ", t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _pulisci_riga_clinica(line: str) -> str:
    t = pulisci_prosa_referto(str(line))
    if not t:
        return ""
    t = _RE_TERAPISTA_META.sub("", t).strip()
    t = ripara_sintassi_prosa_clinica(t)
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t


def _pulisci_lista_o_testo(val: Any) -> Any:
    if isinstance(val, list):
        seen: set[str] = set()
        out: List[str] = []
        for x in val:
            if not isinstance(x, str):
                continue
            c = _pulisci_riga_clinica(x)
            if not c:
                continue
            key = re.sub(r"\s+", " ", c.lower())[:160]
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
        return out
    if isinstance(val, str):
        return _pulisci_riga_clinica(val)
    return val


_RX_TITOLO_BLOCCO_ANAMNESI = re.compile(
    r"(?i)^(?:###\s*)?(?:anamnesi|comorbidit|esami|motivazioni|evoluzione|iter)\b"
)


def _pulisci_blocco_anamnesi(val: Any) -> Any:
    """Pulisce ``storia_clinica`` riga per riga preservando bullet e titoli.

    Un evento APR = un bullet: collassare le righe in un unico paragrafo
    produce mashup («Trauma cranico destro Ha inoltre subito un intervento…»)
    che poi rientrano come atomo unico nel repository anamnestico.
    """
    if not isinstance(val, str) or "\n" not in val:
        return _pulisci_lista_o_testo(val)
    out: List[str] = []
    for raw in val.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        m = re.match(r"^[-*•]\s*(.+)$", line)
        if m:
            body = _pulisci_riga_clinica(m.group(1))
            if body:
                out.append(f"- {body.lstrip('-•* ').strip()}")
            continue
        if _RX_TITOLO_BLOCCO_ANAMNESI.match(line):
            out.append(line)
            continue
        cleaned = _pulisci_riga_clinica(line)
        if cleaned:
            out.append(cleaned)
    return "\n".join(out).strip()


def _pulisci_objective(obj: Dict[str, Any]) -> None:
    for key in ("segni_clinici", "limitazioni_funzionali", "fattori_rischio"):
        if key in obj:
            obj[key] = _pulisci_lista_o_testo(obj.get(key))
    oxe = obj.get("osservazioni_esame")
    if isinstance(oxe, list):
        obj["osservazioni_esame"] = [
            pulisci_prosa_referto(str(x))
            for x in oxe
            if isinstance(x, str) and pulisci_prosa_referto(str(x))
        ]
    elif isinstance(oxe, str):
        obj["osservazioni_esame"] = pulisci_prosa_referto(oxe)


def _pulisci_subjective(sub: Dict[str, Any]) -> None:
    if "storia_clinica" in sub:
        sub["storia_clinica"] = _pulisci_blocco_anamnesi(sub.get("storia_clinica"))
    for key in ("fattori_aggravanti", "fattori_allevianti"):
        if key in sub:
            sub[key] = _pulisci_lista_o_testo(sub.get(key))
    # S: preserva paragrafi; scrub slash-spam / sedi vaghe
    ds = sub.get("descrizione_sintomi")
    if isinstance(ds, str) and ds.strip():
        try:
            ds = pulisci_prosa_referto_preserva_paragrafi(ds)
        except Exception:
            ds = _pulisci_lista_o_testo(ds)
        try:
            from core.soap_s_organizzazione import (
                organizza_descrizione_sintomi,
                raffina_prosa_sintomi_referto,
            )

            ds = organizza_descrizione_sintomi(ds) or ds
            sub["descrizione_sintomi"] = raffina_prosa_sintomi_referto(ds) or ds
        except Exception:
            sub["descrizione_sintomi"] = ds
    elif ds is not None:
        sub["descrizione_sintomi"] = _pulisci_lista_o_testo(ds)
    meds = sub.get("medicazioni_attuali")
    if isinstance(meds, list):
        sub["medicazioni_attuali"] = [
            pulisci_prosa_referto(str(x)) for x in meds if str(x).strip()
        ]


def _pulisci_assessment(ass: Dict[str, Any]) -> None:
    for key in ("ipotesi_diagnostiche", "osservazioni_generiche", "trend_evolutivo"):
        raw = ass.get(key)
        if isinstance(raw, list):
            cleaned = []
            for x in raw:
                c = pulisci_prosa_referto(str(x))
                if c and not is_dump_asr_in_referto(str(x)):
                    cleaned.append(c)
            ass[key] = cleaned
        elif isinstance(raw, str):
            ass[key] = "" if is_dump_asr_in_referto(raw) else pulisci_prosa_referto(raw)
    cat = ass.get("categorizzazione_sintomi")
    if isinstance(cat, dict):
        for ck in ("risolti", "persistenti", "nuovi"):
            if isinstance(cat.get(ck), list):
                cat[ck] = [
                    pulisci_prosa_referto(str(x))
                    for x in cat[ck]
                    if pulisci_prosa_referto(str(x))
                ]
    pc = ass.get("problemi_clinici")
    if isinstance(pc, list):
        for p in pc:
            if isinstance(p, dict) and p.get("descrizione"):
                p["descrizione"] = pulisci_prosa_referto(str(p["descrizione"]))
    # Contesto clinico / Lettura: stessi leak lettera SOAP e prosa spezzata
    vi = ass.get("valutazione_interpretativa")
    if isinstance(vi, dict):
        sint = vi.get("sintesi")
        if isinstance(sint, str) and sint.strip():
            vi["sintesi"] = pulisci_prosa_referto_preserva_paragrafi(sint)
        blocchi = vi.get("sintesi_blocchi")
        if isinstance(blocchi, list):
            nuovi = []
            for b in blocchi:
                if not isinstance(b, dict):
                    continue
                bb = dict(b)
                txt = bb.get("testo")
                if isinstance(txt, str) and txt.strip():
                    bb["testo"] = pulisci_prosa_referto_preserva_paragrafi(txt)
                nuovi.append(bb)
            vi["sintesi_blocchi"] = nuovi


def applica_prosa_referto_soap(soap: Dict[str, Any], *, inplace: bool = False) -> Dict[str, Any]:
    """Pulizia trasversale S/O/A/P per referto più professionale e leggibile."""
    if not isinstance(soap, dict):
        return soap
    if not inplace:
        soap = copy.deepcopy(soap)

    skip_s = False
    try:
        from core.soap_pipeline_b.guards import skip_s_postwriters

        skip_s = skip_s_postwriters(soap)
    except Exception:
        skip_s = False

    sub = soap.get("subjective")
    if isinstance(sub, dict):
        if skip_s:
            # Pipeline B: non organizza/raffina descrizione_sintomi (rompe la prosa compilata).
            ds_keep = sub.get("descrizione_sintomi")
            _pulisci_subjective(sub)
            if ds_keep is not None:
                sub["descrizione_sintomi"] = ds_keep
        else:
            _pulisci_subjective(sub)
        soap["subjective"] = sub

    obj = soap.get("objective")
    if isinstance(obj, dict):
        _pulisci_objective(obj)
        soap["objective"] = obj

    ass = soap.get("assessment")
    if isinstance(ass, dict):
        _pulisci_assessment(ass)
        soap["assessment"] = ass

    try:
        from core.plan_trattamento import normalizza_plan_trattamento

        plan = soap.get("plan")
        if isinstance(plan, dict):
            soap["plan"] = normalizza_plan_trattamento(plan)
    except Exception:
        pass

    try:
        from core.soap_subjective_lint import strip_therapist_voice_from_subjective_dict

        soap = strip_therapist_voice_from_subjective_dict(soap)
    except Exception:
        pass

    return soap
